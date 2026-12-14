"""Path-plan evidence binding shared by validation and the token Apply pipeline."""
from __future__ import annotations

import copy
import json
from typing import Any

from batchweaponiser.fmod.fmod_path_changes import draft_path_change, draft_path_change_batch, verify_path_change_delta, predict_path_change
from batchweaponiser.fmod.fmod_path_authorization import validate_path_authorization
from batchweaponiser.fmod.fmod_path_journal import prepare_path_journal, validate_path_journal, verify_path_recovery
from batchweaponiser.fmod.fmod_path_preservation import verify_path_preservation_delta

PATH_OPERATIONS = frozenset({"set_name", "move_object"})


class PathEvidenceError(ValueError):
    def __init__(self, message: str, **details: Any):
        super().__init__(message)
        self.details = details


def path_operation(plan: Any, scope: dict[str, Any] | None):
    enabled = [op for op in plan.operations if op.enabled]
    paths = [op for op in enabled if op.type in PATH_OPERATIONS]
    if not paths:
        if scope is not None:
            raise ValueError("path_authorization_scope requires a path operation")
        return None
    from batchweaponiser.fmod.fmod_path_postconditions import supported_path_check
    trailing = False
    for op in enabled:
        if op.type in PATH_OPERATIONS and not trailing:
            continue
        if op.type == 'verify' and supported_path_check(op.data):
            trailing = True
            continue
        raise ValueError("path Apply requires path-only writes followed by supported read-only checks; mixed writes are forbidden")
    if len(enabled) > 200:
        raise ValueError('path Apply requires at most 200 path steps and trailing checks')
    if len({op.id for op in enabled}) != len(enabled):
        raise ValueError("path operation IDs must be unique")
    if not isinstance(scope, dict):
        raise ValueError("path operations require independent path_authorization_scope")
    return paths[0]


def read_path_state(adapter: Any) -> tuple[dict, dict]:
    namespace = None
    try:
        namespace = adapter.inspect_event_namespace(max_nodes=5000)
        graph = adapter.inspect_path_preservation(namespace, max_nodes=20000)
        return namespace, graph
    except Exception as exc:
        raise PathEvidenceError(str(exc), phase="path_read", current_namespace=namespace,
            reader_error=getattr(exc, "details", {})) from exc


def bind_path_execution(adapter: Any, plan: Any, scope: dict | None, *, external_review: bool = False) -> dict | None:
    op = path_operation(plan, scope)
    if op is None:
        if external_review:
            raise ValueError("external path acknowledgement requires a path operation")
        return None
    if type(external_review) is not bool:
        raise ValueError("ack_external_path_changes must be a boolean")
    namespace, graph = read_path_state(adapter)
    operations = [item for item in plan.operations if item.enabled and item.type in PATH_OPERATIONS]
    changes = []
    for item in operations:
        if (not namespace.get("namespace_sha256") or namespace["namespace_sha256"] != item.data.get("expected_namespace_sha256")
                or not graph.get("preservation_sha256") or graph["preservation_sha256"] != item.data.get("expected_preservation_sha256")):
            raise ValueError("every path step must bind the same reviewed initial namespace and reachable graph")
        field = "new_name" if item.type == "set_name" else "new_parent"
        changes.append({"action": item.type, "ref": item.data["ref"], field: item.data[field]})
    batch = draft_path_change_batch(namespace, changes)
    authorization = validate_path_authorization(namespace, {"action": "batch", "changes": changes}, scope)
    if not authorization["authorization_verified"]:
        raise ValueError("path batch exceeds initial authority: " + "; ".join(authorization["problems"]))
    scope = authorization["authorization_scope"]
    steps = []
    for item, preview in zip(operations, batch["steps"]):
        field = "new_name" if item.type == "set_name" else "new_parent"
        command = {"action": item.type, "ref": preview["target_id"],
            field: preview["new_name"] if field == "new_name" else preview["new_parent_id"]}
        steps.append({"operation_id": item.id, "forward": command,
            "expected_namespace_sha256": preview["expected_namespace_sha256"],
            "expected_after_namespace_sha256": preview["expected_after_namespace_sha256"]})
    journal = prepare_path_journal(namespace, graph, steps[0]["forward"], scope)
    from batchweaponiser.fmod.fmod_core import MAX_REPLY_BYTES
    # Leave room for the full before/current graph and partial read evidence in
    # the bridge envelope. Refuse before a token, never truncate writable proof.
    if len(json.dumps(journal, ensure_ascii=True, allow_nan=False).encode("ascii")) * len(steps) > MAX_REPLY_BYTES // 4:
        raise ValueError("path journal exceeds the bounded transport budget; chunked evidence transport is not yet supported")
    preview = draft_path_change(namespace, changes[0]) if len(steps) == 1 else batch
    declared = set()
    for step in batch["steps"]:
        if not step["idempotent"]:
            declared.update(row["id"] for row in step["path_changes"])
            if step["expected_parent_id"] != step["new_parent_id"]:
                declared.update((step["expected_parent_id"], step["new_parent_id"]))
    result = {"operation_id": op.id, "journal": journal, "preview": preview,
            "steps": steps,
            "declared_guids": sorted(declared), "ack_external_path_changes": external_review,
            "external_consumers_verified": False, "runtime_qualified": False}
    checks = [item for item in plan.operations if item.enabled and item.type == 'verify']
    if checks:
        from batchweaponiser.fmod.fmod_path_postconditions import evaluate_path_postcondition
        predicted = namespace
        for step in steps:
            _, predicted = predict_path_change(predicted, step['forward'])
        result['postcondition_namespace'] = predicted
        result['postconditions'] = [{'operation_id': item.id,
            'result': evaluate_path_postcondition(predicted, item.data),
            'runtime_verification_required': True} for item in checks]
    return result


def rebase_path_step(binding: dict, index: int, previous_result: dict, namespace: dict, graph: dict) -> dict:
    """Refresh state CAS only after the preceding exact delta was verified.

    Every grant and command remains pinned to initial GUIDs; no new authority
    is inferred from a renamed path or a moved ancestor.
    """
    if type(index) is not int or not 1 <= index < len(binding["steps"]):
        raise ValueError("invalid path continuation index")
    if (previous_result.get("reachable_graph_delta_verified") is not True
            or previous_result.get("current_namespace") != namespace
            or previous_result.get("current_graph") != graph
            or namespace.get("namespace_sha256") != binding["steps"][index]["expected_namespace_sha256"]):
        raise ValueError("path state changed after the preceding verified step")
    scope = copy.deepcopy(binding["journal"]["authorization_scope"])
    scope["namespace_sha256"] = namespace["namespace_sha256"]
    step = binding["steps"][index]
    journal = prepare_path_journal(namespace, graph, step["forward"], scope)
    if journal["expected_after_namespace"]["namespace_sha256"] != step["expected_after_namespace_sha256"]:
        raise ValueError("rebased path step differs from the token-bound sequence")
    return {"operation_id": step["operation_id"], "journal": journal}


def path_validation_plan(plan: Any, binding: dict | None):
    """Validate existing objects by pinned GUID, not a future intermediate path."""
    if binding is None:
        return plan
    result = copy.deepcopy(plan)
    commands = {step["operation_id"]: step["forward"] for step in binding["steps"]}
    for op in result.operations:
        if op.enabled and op.type in PATH_OPERATIONS:
            op.data["ref"] = commands[op.id]["ref"]
            if op.type == "move_object":
                op.data["new_parent"] = commands[op.id]["new_parent"]
    return result


def verify_path_execution(adapter: Any, binding: dict, *, recovered: bool = False) -> dict:
    journal = binding["journal"]
    validate_path_journal(journal)
    namespace, graph = read_path_state(adapter)
    if recovered:
        return verify_path_recovery(journal, namespace, graph)
    try:
        verify_path_change_delta(journal["before_namespace"], namespace, journal["forward"])
        verify_path_preservation_delta(journal["before_graph"], graph, journal["before_namespace"], journal["forward"])
    except ValueError as exc:
        raise PathEvidenceError(str(exc), phase="path_delta", before_namespace=journal["before_namespace"],
            before_graph=journal["before_graph"], current_namespace=namespace, current_graph=graph) from exc
    return {"reachable_graph_delta_verified": True, "current_namespace": namespace, "current_graph": graph,
            "changed": not journal["idempotent"], "external_consumers_verified": False}
