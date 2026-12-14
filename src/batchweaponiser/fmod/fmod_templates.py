"""Data-only reusable FMOD recipes; expansion is not authorization or execution.

Bindings replace whole data values, never keys, operation IDs/types, or code.
The expanded operations go through the ordinary offline/live/Token pipeline.
There is no filesystem, Studio connection, template inheritance or implicit grant.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from pathlib import PurePosixPath, PureWindowsPath
from typing import Any

from batchweaponiser.fmod.fmod_plan import (FMOD_OPERATION_SPECS, FMOD_CREATE_OPERATION_TYPES,
    is_safe_fmod_name, is_plan_ref, is_operation_ref, normalize_asset_subdir,
    asset_relative_path, make_fmod_plan, validate_offline)

_IDENTIFIER = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,63}$")
_HASH = re.compile(r"^[0-9a-f]{64}$")
_KINDS = frozenset({"string", "name", "ref", "wav", "asset_subdir", "sha256",
                    "number", "integer", "boolean", "json"})
_FORBIDDEN_KEYS = frozenset({"authorization_scope", "path_authorization_scope",
    "token", "confirmation", "declared_targets", "touches_metadata", "touches_disk",
    "ack_external_path_changes", "ack_no_transaction", "ack_metadata_changes"})


def _bounded_json(value: Any) -> None:
    count = 0
    active: set[int] = set()

    def visit(item: Any, depth: int) -> None:
        nonlocal count
        count += 1
        if depth > 24 or count > 20000:
            raise ValueError("template JSON exceeds depth/node budget")
        if type(item) in (dict, list):
            if id(item) in active:
                raise ValueError("cyclic template JSON")
            active.add(id(item))
            if type(item) is dict:
                for key, child in item.items():
                    if type(key) is not str or len(key) > 256 or key in _FORBIDDEN_KEYS:
                        raise ValueError("template keys cannot carry safety evidence or authority")
                    visit(child, depth + 1)
            else:
                for child in item:
                    visit(child, depth + 1)
            active.remove(id(item))
        elif type(item) is str:
            if len(item) > 65536:
                raise ValueError("template string exceeds budget")
        elif type(item) in (float, int):
            try:
                if not math.isfinite(item):
                    raise ValueError("template numbers must be finite")
            except OverflowError as exc:
                raise ValueError("template number exceeds budget") from exc
        elif item is not None and type(item) is not bool:
            raise ValueError("template values must be plain JSON")

    visit(value, 0)
    if len(_encode(value)) > 1024 * 1024:
        raise ValueError("template JSON exceeds byte budget")


def _encode(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                     ensure_ascii=True, allow_nan=False).encode("ascii")


def _digest(value: Any) -> str:
    return hashlib.sha256(_encode(value)).hexdigest()


def _check_binding(name: str, spec: dict, value: Any) -> None:
    kind = spec["type"]
    valid = True
    if kind in {"string", "name", "ref", "wav", "asset_subdir", "sha256"}:
        valid = type(value) is str
        if valid and kind == "name":
            valid = is_safe_fmod_name(value)
        elif valid and kind == "ref":
            # A recipe input cannot alias a not-yet-created operation result.
            valid = is_plan_ref(value) and not is_operation_ref(value)
        elif valid and kind == "sha256":
            valid = bool(_HASH.fullmatch(value))
        elif valid and kind == "wav":
            valid = (PureWindowsPath(value).is_absolute() or PurePosixPath(value).is_absolute())
            if valid:
                asset_relative_path(value.replace("\\", "/").rsplit("/", 1)[-1])
        elif valid and kind == "asset_subdir":
            normalize_asset_subdir(value)
    elif kind == "boolean":
        valid = type(value) is bool
    elif kind == "integer":
        valid = type(value) is int
    elif kind == "number":
        valid = type(value) in (int, float)
    if not valid:
        raise ValueError(f"binding {name!r} does not match {kind}")
    if "choices" in spec and not any(type(value) is type(choice) and value == choice for choice in spec["choices"]):
        raise ValueError(f"binding {name!r} is outside its exact choices")


def expand_fmod_template(definition: dict, bindings: dict) -> dict:
    """Expand schema 1 into explicit operations and a deterministic review receipt.

    All parameters are mandatory. All steps stay enabled and ordered; structural
    errors fail the entire expansion. An ordinary plan still needs fresh live
    evidence, separate scope, user acknowledgements and one-time tokens.
    """
    _bounded_json(definition)
    _bounded_json(bindings)
    required = {"schema", "target", "name", "parameters", "operations"}
    if type(definition) is not dict or not required <= set(definition) <= required | {"event_routing"}:
        raise ValueError("template requires schema, target, name, parameters, operations and optional event_routing")
    if type(definition["schema"]) is not int or definition["schema"] != 1 or definition["target"] != "fmod":
        raise ValueError("template must be FMOD schema 1")
    if not is_safe_fmod_name(definition["name"]):
        raise ValueError("template name is invalid")
    parameters = definition["parameters"]
    if type(parameters) is not dict or len(parameters) > 200 or type(bindings) is not dict or set(parameters) != set(bindings):
        raise ValueError("template requires exactly all declared bindings (at most 200)")
    for name, spec in parameters.items():
        if not _IDENTIFIER.fullmatch(name) or type(spec) is not dict or not {"type"} <= set(spec) <= {"type", "choices"}:
            raise ValueError("invalid template parameter declaration")
        if type(spec["type"]) is not str or spec["type"] not in _KINDS:
            raise ValueError("unknown template parameter type")
        if "choices" in spec:
            if type(spec["choices"]) is not list or not 1 <= len(spec["choices"]) <= 200:
                raise ValueError("parameter choices must be a nonempty bounded list")
            for choice in spec["choices"]:
                _check_binding(name, {"type": spec["type"]}, choice)
        _check_binding(name, spec, bindings[name])
    raw_ops = definition["operations"]
    if type(raw_ops) is not list or not 1 <= len(raw_ops) <= 200:
        raise ValueError("template requires 1..200 explicit operations")
    if 'event_routing' in definition:
        from batchweaponiser.fmod.fmod_event_routing import validate_profile_bindings
        validate_profile_bindings(definition, [bindings])
    used: set[str] = set()

    def replace(item: Any) -> Any:
        if type(item) is dict:
            if "$param" in item:
                name = item["$param"]
                if set(item) != {"$param"} or type(name) is not str or name not in parameters:
                    raise ValueError("invalid whole-value template parameter")
                used.add(name)
                # Never recursively evaluate a supplied JSON binding.
                return copy.deepcopy(bindings[name])
            if any(key.startswith("$") for key in item):
                raise ValueError("template directives other than whole-value $param are forbidden")
            return {key: replace(value) for key, value in item.items()}
        if type(item) is list:
            return [replace(value) for value in item]
        return item

    operations = []
    seen: set[str] = set()
    for raw in raw_ops:
        if type(raw) is not dict or not {"id", "type", "data"} <= set(raw) <= {"id", "type", "data", "description"}:
            raise ValueError("template steps require literal id/type/data and optional description")
        if (type(raw["id"]) is not str or not _IDENTIFIER.fullmatch(raw["id"]) or raw["id"] in seen
                or type(raw["type"]) is not str or raw["type"] not in FMOD_OPERATION_SPECS
                or type(raw["data"]) is not dict
                or ("description" in raw and type(raw["description"]) is not str)):
            raise ValueError("invalid, duplicate or unsupported template operation")
        seen.add(raw["id"])
        operations.append({**raw, "data": replace(raw["data"])})
    if used != set(parameters):
        raise ValueError("every declared template parameter must be used")
    _bounded_json(operations)
    # Bound JSON values cannot smuggle late directives into a future expansion.
    def no_directives(item: Any) -> None:
        if type(item) is dict:
            if any(key.startswith("$") for key in item):
                raise ValueError("unresolved template directive in expanded data")
            for child in item.values(): no_directives(child)
        elif type(item) is list:
            for child in item: no_directives(child)
    no_directives(operations)
    plan = make_fmod_plan("template structural validation", operations)
    prior: set[str] = set()
    for op in plan.operations:
        errors, _ = validate_offline(op, prior)
        if errors:
            raise ValueError(f"template operation {op.id}: " + "; ".join(errors))
        if op.type in FMOD_CREATE_OPERATION_TYPES:
            prior.add("op:" + op.id)
    from batchweaponiser.fmod.fmod_parameter_selector import validate_selector_semantics
    validate_selector_semantics(plan)
    return {"operations": copy.deepcopy(operations), "template_receipt": {
        "schema": 1, "definition": copy.deepcopy(definition),
        "bindings": copy.deepcopy(bindings), "template_sha256": _digest(definition),
        "bindings_sha256": _digest(bindings), "expanded_operations_sha256": _digest(operations),
        "authorization_included": False, "live_validation_required": True,
        "source_snapshot_included": False,
    }}


def expand_fmod_template_batch(definition: dict, bindings_batch: list[dict]) -> dict:
    """Expand one exact recipe into independent plans, never an implicit Apply loop.

    Do not concatenate operations: IDs, selector contracts, before-state hashes
    and authorizations belong to each individual plan. In particular, two rows
    touching the same Event need fresh live validation before each later Apply.
    The entire preview fails if any binding fails; no valid-prefix execution.
    """
    if type(bindings_batch) is not list or not 1 <= len(bindings_batch) <= 100:
        raise ValueError("template batch requires 1..100 explicit binding objects")
    _bounded_json(bindings_batch)
    _bounded_json(definition)
    # Bound the expanded aggregate, not only each small source input. This also
    # prevents a small batch request from amplifying a large recipe unboundedly.
    instances = []
    operation_count = 0
    encoded_bytes = 0
    for index, bindings in enumerate(bindings_batch):
        try:
            expanded = expand_fmod_template(definition, bindings)
        except (ValueError, TypeError, KeyError) as exc:
            raise ValueError(f"template batch item {index}: {exc}") from exc
        operation_count += len(expanded["operations"])
        encoded_bytes += len(_encode(expanded))
        if operation_count > 2000 or encoded_bytes > 4 * 1024 * 1024:
            raise ValueError("template batch expanded operation/byte budget exceeded")
        instances.append({"index": index, **expanded})
    if 'event_routing' in definition:
        from batchweaponiser.fmod.fmod_event_routing import validate_profile_bindings
        validate_profile_bindings(definition, bindings_batch)
    return {"schema": 1, "template_sha256": _digest(definition),
        "bindings_batch_sha256": _digest(bindings_batch),
        "expanded_batch_sha256": _digest(instances), "instances": instances,
        "instance_count": len(instances), "operation_count": operation_count,
        "authorization_included": False, "live_validation_required": True,
        "independent_plans": True, "atomic_batch": False,
        "automatic_apply_supported": False}
