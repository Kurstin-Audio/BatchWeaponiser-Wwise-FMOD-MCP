"""Project mixer operation vocabulary and its unpublished write contract.

The model documents describe required links. They do not establish native
factory side effects or persisted Metadata ownership. This module exposes the
planned edits for review while the public execution gate remains closed.
"""
from __future__ import annotations

import copy
import hashlib
import math
from pathlib import Path
import re
from typing import Any


MIXER_PLAN_OPERATIONS = {
    "create_mixer_vca": ("name", "mixer", "members"),
    "create_mixer_return": ("name", "output"),
    "add_mixer_send": ("source_bus", "effect_chain", "return_bus", "level_db"),
    "create_mixer_snapshot": ("name", "mixer", "folder"),
}
_BOOKKEEPING = frozenset({"declared_targets", "touches_metadata", "touches_disk"})
_GUID = re.compile(r"\{[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\}", re.I)
_BUS_TYPES = frozenset({"MixerGroup", "MixerReturn"})
_OUTPUT_TYPES = frozenset({"MixerGroup", "MixerMaster"})


def mixer_operations(plan: Any) -> list:
    return [op for op in plan.operations if op.enabled and op.type in MIXER_PLAN_OPERATIONS]


def mixer_refs(operation_type: str, data: dict) -> list[str]:
    refs = [data.get(key) for key in MIXER_PLAN_OPERATIONS[operation_type] if key not in {"name", "level_db", "members"}]
    if operation_type == "create_mixer_vca" and isinstance(data.get("members"), list):
        refs.extend(data["members"])
    return [value for value in refs if isinstance(value, str)]


def validate_mixer_intent(operation_type: str, data: dict) -> None:
    from batchweaponiser.fmod.fmod_plan import is_safe_fmod_name

    fields = set(MIXER_PLAN_OPERATIONS[operation_type])
    optional = {"volume_overrides"} if operation_type == "create_mixer_snapshot" else set()
    supplied = set(data) - _BOOKKEEPING
    if not fields <= supplied <= fields | optional:
        raise ValueError(operation_type + " requires exactly: " + ", ".join(sorted(fields)))
    if "name" in fields and not is_safe_fmod_name(data["name"]):
        raise ValueError("Project mixer name must be a valid single FMOD path component")
    if "members" in fields and (
        not isinstance(data["members"], list)
        or any(not isinstance(ref, str) or not _GUID.fullmatch(ref) for ref in data["members"])
        or len({ref.lower() for ref in data["members"]}) != len(data["members"])
    ):
        raise ValueError("VCA members must be an array of distinct existing Bus GUIDs")
    refs = mixer_refs(operation_type, data)
    if any(not _GUID.fullmatch(ref) for ref in refs) or any(
        not isinstance(data[key], str) for key in fields - {"name", "level_db", "members"}
    ):
        raise ValueError("Project mixer references must be exact existing GUIDs")
    if len({ref.lower() for ref in refs}) != len(refs):
        raise ValueError("Distinct project mixer roles cannot refer to the same GUID")
    if "level_db" in fields:
        level = data["level_db"]
        if type(level) not in (int, float) or not math.isfinite(level):
            raise ValueError("Mixer Send level_db must be a finite number")
    if "volume_overrides" in data:
        overrides = data["volume_overrides"]
        if not isinstance(overrides, list) or any(
            not isinstance(row, dict) or set(row) != {"target", "volume_db"}
            or not isinstance(row["target"], str) or not _GUID.fullmatch(row["target"])
            or type(row["volume_db"]) not in (int, float) or not math.isfinite(row["volume_db"])
            for row in overrides
        ):
            raise ValueError("Snapshot volume_overrides require exact target GUIDs and finite volume_db values")
        if len({row["target"].lower() for row in overrides}) != len(overrides):
            raise ValueError("Snapshot volume overrides cannot repeat a target GUID")


def describe_mixer_intent(operation_type: str, data: dict) -> dict:
    """Describe exact writes and required inverse edges without live writes."""
    validate_mixer_intent(operation_type, data)

    def edge(ref, entities, relationship):
        return {"ref": ref, "entity_types": sorted(entities), "relationship": relationship}

    overrides = []
    if operation_type == "create_mixer_vca":
        entity = "MixerVCA"
        links = {"mixer": data["mixer"], "slaves": data["members"]}
        existing = [edge(data["mixer"], {"Mixer"}, "vca")]
        existing.extend(edge(ref, _BUS_TYPES, "masters") for ref in data["members"])
        children = {}
    elif operation_type == "create_mixer_return":
        entity = "MixerReturn"
        links = {"output": data["output"]}
        existing = [edge(data["output"], _OUTPUT_TYPES, "input")]
        children = {"effectChain": "MixerBusEffectChain", "panner": "MixerBusPanner"}
    elif operation_type == "add_mixer_send":
        entity = "MixerSend"
        links = {"owner": data["effect_chain"], "mixerReturn": data["return_bus"]}
        existing = [edge(data["effect_chain"], {"MixerBusEffectChain"}, "effects"),
                    edge(data["return_bus"], {"MixerReturn"}, "input")]
        children = {}
    else:
        entity = "Snapshot"
        links = {"mixer": data["mixer"], "folder": data["folder"]}
        existing = [edge(data["mixer"], {"Mixer"}, "snapshots"),
                    edge(data["folder"], {"SnapshotGroup", "SnapshotList"}, "items")]
        children = {"automatableProperties": "EventAutomatableProperties", "timeline": "Timeline",
                    "snapshotMasterTrack": "SnapshotMasterTrack"}
        for row in data.get("volume_overrides", []):
            existing.append(edge(row["target"], _BUS_TYPES | _OUTPUT_TYPES | {"MixerVCA"}, "snapshotProperties"))
            overrides.append({"entity": "SnapshotProperty", "automatableObject": row["target"],
                              "propertyName": "volume", "value": row["volume_db"]})

    return {
        "entity": entity,
        "properties": {"level": data["level_db"]} if entity == "MixerSend" else {"name": data["name"]},
        "relationships": links,
        "existing_relationship_changes": existing,
        "required_factory_children": children,
        "required_factory_collections": {"markerTracks": "MarkerTrack"} if entity == "Snapshot" else {},
        "read_dependencies": [data["source_bus"]] if entity == "MixerSend" else [],
        "requires_routing_cycle_check": entity == "MixerSend",
        "requires_ordered_chain_readback": entity == "MixerSend",
        "requires_empty_snapshot_readback": entity == "Snapshot" and not overrides,
        "snapshot_volume_overrides": overrides,
        "metadata_exemptions": [],
        "apply_available": False,
    }


def validate_mixer_reference_types(adapter: Any, operation_type: str, data: dict) -> dict:
    preview = describe_mixer_intent(operation_type, data)
    checks = list(preview["existing_relationship_changes"])
    if operation_type == "add_mixer_send":
        checks.append({"ref": data["source_bus"], "entity_types": sorted(_BUS_TYPES)})
    for check in checks:
        ref = check["ref"]
        obj = adapter.resolve(ref)
        if (not isinstance(obj, dict) or str(obj.get("id", "")).lower() != ref.lower()
                or obj.get("isValid") is not True or obj.get("entity") not in check["entity_types"]):
            raise ValueError(f"Project mixer ref {ref} must resolve to a live {' or '.join(check['entity_types'])}")
    if operation_type == "add_mixer_send":
        _check_send_routing(adapter, data)
    elif operation_type in {"create_mixer_snapshot", "create_mixer_vca"}:
        _check_mixer_ownership(adapter, operation_type, data)
    return preview


def project_mixer_scope_requirements(operation_type: str, data: dict) -> dict:
    """Return the existing inverse edges and the exact factory root grant."""
    preview = describe_mixer_intent(operation_type, data)
    parent_field = {
        "create_mixer_vca": "mixer",
        "create_mixer_return": "output",
        "add_mixer_send": "effect_chain",
        "create_mixer_snapshot": "folder",
    }[operation_type]
    fields: dict[str, set[str]] = {}
    for change in preview["existing_relationship_changes"]:
        fields.setdefault(change["ref"].lower(), set()).add(change["relationship"])
    factory_types = {
        preview["entity"], *preview["required_factory_children"].values(),
        *preview["required_factory_collections"].values(),
        *(row["entity"] for row in preview["snapshot_volume_overrides"]),
    }
    if operation_type == "create_mixer_return":
        factory_types.add("MixerBusFader")
    return {
        "schema": 1,
        "existing_objects": [{"ref": ref, "allowed_fields": sorted(names)} for ref, names in sorted(fields.items())],
        "create_under": [{"ref": data[parent_field].lower(), "types": sorted(factory_types)}],
        "deletions": [],
    }


def _mixer_scope_rows(rows: Any, field: str) -> list[dict]:
    if type(rows) is not list:
        raise ValueError("Project mixer authorization_scope must contain explicit arrays")
    result = {}
    for row in rows:
        if (type(row) is not dict or set(row) != {"ref", field}
                or type(row["ref"]) is not str or not _GUID.fullmatch(row["ref"])
                or type(row[field]) is not list or not row[field]
                or any(type(value) is not str for value in row[field])
                or len(set(row[field])) != len(row[field])):
            raise ValueError("Project mixer authorization_scope requires exact GUIDs and distinct " + field)
        ref = row["ref"].lower()
        if ref in result:
            raise ValueError("Project mixer authorization_scope repeats an existing GUID")
        result[ref] = sorted(row[field])
    return [{"ref": ref, field: values} for ref, values in sorted(result.items())]


def bind_project_mixer_write(plan: Any, scope: Any, adapter: Any = None) -> dict:
    """Bind a single approved write to its full reviewed live read dependencies."""
    from batchweaponiser.fmod.fmod_source_sync import _hash

    enabled = [op for op in plan.operations if op.enabled]
    if len(enabled) != 1 or enabled[0].type not in MIXER_PLAN_OPERATIONS:
        raise ValueError("Project mixer write authorization requires one isolated mixer operation")
    op = enabled[0]
    expected = project_mixer_scope_requirements(op.type, op.data)
    if (type(scope) is not dict or set(scope) != set(expected) or type(scope["schema"]) is not int
            or scope["schema"] != 1 or type(scope["deletions"]) is not list or scope["deletions"]):
        raise ValueError("Project mixer authorization_scope requires schema 1 and an explicit empty deletions list")
    actual = {
        "schema": 1,
        "existing_objects": _mixer_scope_rows(scope["existing_objects"], "allowed_fields"),
        "create_under": _mixer_scope_rows(scope["create_under"], "types"),
        "deletions": [],
    }
    if actual != expected:
        raise ValueError("Project mixer authorization_scope must exactly match the factory and existing relationships")

    observations: dict[str, dict] = {}
    identity = None
    source_file = Path(__file__).resolve().parent / "fmod_bridge/project_mixer_runtime.js"
    runtime_source_sha256 = hashlib.sha256(source_file.read_bytes()).hexdigest()
    if adapter is not None:
        identity = copy.deepcopy(adapter.project_mixer_read_identity())
        if (type(identity) is not dict or set(identity) != {"project_file", "workspace_id", "studio_version", "project_key"}
                or any(type(value) is not str or not value for value in identity.values())
                or not _GUID.fullmatch(identity["workspace_id"])):
            raise ValueError("Project mixer write binding could not establish the exact project identity")
        read_object = getattr(adapter, "describe_mixer_object", adapter.describe_object)

        class ReadCapture:
            def resolve(self, ref):
                return self.describe_object(ref)

            def describe_object(self, ref):
                key = ref.lower()
                if key not in observations:
                    row = read_object(ref)
                    if (type(row) is not dict or row.get("isValid") is not True
                            or type(row.get("id")) is not str or not _GUID.fullmatch(row["id"])
                            or (_GUID.fullmatch(ref) and row["id"].lower() != key)
                            or type(row.get("entity")) is not str
                            or type(row.get("relationships")) is not dict
                            or type(row.get("properties")) is not dict):
                        raise ValueError(f"Could not bind live project mixer object {ref}")
                    observations[key] = copy.deepcopy(row)
                return observations[key]

        capture = ReadCapture()
        validate_mixer_reference_types(capture, op.type, op.data)
        # Existing inverse membership is part of the CAS even if it was not
        # needed to establish reachability. Its ordering is kept verbatim.
        for row in expected["existing_objects"]:
            obj = capture.describe_object(row["ref"])
            for field in row["allowed_fields"]:
                detail = obj["relationships"].get(field)
                values = detail.get("destinations") if type(detail) is dict else None
                if (type(values) is not list or type(detail.get("count")) is not int
                        or detail["count"] != len(values)
                        or any(type(value) is not str or not _GUID.fullmatch(value) for value in values)
                        or len({value.lower() for value in values}) != len(values)):
                    raise ValueError(f"Could not bind complete inverse relationship {row['ref']}.{field}")
        if "name" in op.data:
            parent = expected["create_under"][0]["ref"]
            sibling_field, sibling_types = {
                "create_mixer_vca": ("vca", {"MixerVCA"}),
                "create_mixer_return": ("input", {"MixerGroup", "MixerReturn"}),
                "create_mixer_snapshot": ("items", {"Snapshot", "SnapshotGroup"}),
            }[op.type]
            siblings = capture.describe_object(parent)["relationships"][sibling_field]["destinations"]
            for ref in siblings:
                sibling = capture.describe_object(ref)
                if sibling["entity"] not in sibling_types:
                    continue
                name = sibling.get("name")
                if type(name) is not str or not name:
                    raise ValueError("Project mixer sibling name could not be read")
                if name.casefold() == op.data["name"].casefold():
                    raise ValueError("Project mixer name already exists under the exact authorized parent")
        if adapter.project_mixer_read_identity() != identity:
            raise ValueError("Project changed during mixer write binding")
        if hashlib.sha256(source_file.read_bytes()).hexdigest() != runtime_source_sha256:
            raise ValueError("Fixed project mixer source changed during binding")

    bound = {
        "operation_id": op.id,
        "operation": op.type,
        "data": copy.deepcopy({key: value for key, value in op.data.items() if key not in _BOOKKEEPING}),
        "authorization_scope": actual,
        "identity": identity,
        "runtime_source_sha256": runtime_source_sha256,
        "live_validation_required": adapter is None,
        "observations": observations,
        "public_execution_qualified": False,
    }
    return {**bound, "binding_sha256": _hash(bound)}


def verify_project_mixer_inverse_edges(binding: dict, after: dict, created_root: str,
                                      snapshot_properties: dict[str, str]) -> None:
    """Check complete native inverse readback against the authorized preimage.

    All incoming after rows must come from the same trusted Studio reader.
    SnapshotProperty GUIDs come from the owned allocation receipt, not lookup
    by name. This check alone supplies neither Metadata proof nor write access.
    """
    if binding["live_validation_required"] or not _GUID.fullmatch(created_root):
        raise ValueError("Mixer readback requires a live preimage and an owned factory GUID")
    requested_targets = {row["target"].lower() for row in binding["data"].get("volume_overrides", [])}
    if (set(snapshot_properties) != requested_targets
            or any(type(guid) is not str or not _GUID.fullmatch(guid) for guid in snapshot_properties.values())):
        raise ValueError("Snapshot property allocation differs from the reviewed targets")
    created_root = created_root.lower()
    baseline = binding["observations"]
    new_ids = {created_root, *(guid.lower() for guid in snapshot_properties.values())}
    if len(new_ids) != 1 + len(snapshot_properties) or new_ids & {
        row["id"].lower() for row in baseline.values()
    }:
        raise ValueError("Mixer receipt does not identify distinct newly created GUIDs")
    if set(after) != set(baseline):
        raise ValueError("Mixer readback does not cover the exact observed dependencies")

    grants = {row["ref"]: row["allowed_fields"] for row in binding["authorization_scope"]["existing_objects"]}
    for ref, old in baseline.items():
        expected = copy.deepcopy(old)
        for field in grants.get(ref, []):
            detail = expected["relationships"][field]
            added = snapshot_properties[ref] if field == "snapshotProperties" else created_root
            detail["count"] += 1
            detail["destinations"].append(added.lower())
            # Routing effects are order-sensitive. Other inverse memberships
            # must preserve all original objects but have no insertion order.
            if field != "effects":
                actual = (after.get(ref) or {}).get("relationships", {}).get(field)
                if type(actual) is dict and type(actual.get("destinations")) is list:
                    observed = actual["destinations"]
                    if all(type(value) is str for value in observed) and sorted(observed) == sorted(detail["destinations"]):
                        detail["destinations"] = observed
        if after[ref] != expected:
            raise ValueError(f"Unauthorized project mixer change or incomplete readback for {ref}")


def _mixer_graph_reader(adapter: Any):
    cache: dict[str, dict] = {}

    def read(ref: str) -> dict:
        if ref not in cache:
            if len(cache) >= 2000:
                raise ValueError("Mixer routing inspection reached its object limit")
            row = adapter.describe_object(ref)
            if (not isinstance(row, dict) or row.get("isValid") is not True
                    or not isinstance(row.get("id"), str) or not _GUID.fullmatch(row["id"])
                    or (_GUID.fullmatch(ref) and row["id"].lower() != ref.lower())):
                raise ValueError(f"Mixer routing object could not be read completely: {ref}")
            cache[ref] = row
        return cache[ref]

    def destinations(row: dict, name: str, *, exactly_one: bool = False) -> list[dict]:
        detail = (row.get("relationships") or {}).get(name)
        values = detail.get("destinations") if isinstance(detail, dict) else None
        if (not isinstance(values, list) or type(detail.get("count")) is not int or detail["count"] != len(values)
                or (exactly_one and len(values) != 1) or any(not isinstance(ref, str) or not ref for ref in values)):
            raise ValueError(f"Mixer routing relationship {row['id']}.{name} is unavailable or truncated")
        return [read(ref) for ref in values]

    return read, destinations


def _check_mixer_ownership(adapter: Any, operation_type: str, data: dict) -> None:
    read, destinations = _mixer_graph_reader(adapter)
    mixer_id = data["mixer"].lower()

    def under_mixer(node: dict, relationship: str, expected_types: frozenset[str], root_type: str) -> dict:
        visited = set()
        while node.get("entity") != root_type:
            object_id = node["id"].lower()
            if node.get("entity") not in expected_types or object_id in visited:
                raise ValueError(f"Could not establish same-mixer ownership through {relationship}")
            visited.add(object_id)
            node, = destinations(node, relationship, exactly_one=True)
        owner, = destinations(node, "mixer", exactly_one=True)
        if owner["id"].lower() != mixer_id:
            raise ValueError("Project mixer object belongs to a different mixer")
        return node

    if operation_type == "create_mixer_vca":
        for ref in data["members"]:
            under_mixer(read(ref), "output", _BUS_TYPES, "MixerMaster")
        return
    root = under_mixer(read(data["folder"]), "folder", frozenset({"SnapshotGroup"}), "SnapshotList")
    canonical_root, = destinations(read(data["mixer"]), "snapshotList", exactly_one=True)
    if canonical_root["id"].lower() != root["id"].lower():
        raise ValueError("Snapshot folder is outside the mixer's official SnapshotList")
    for override in data.get("volume_overrides", []):
        target = read(override["target"])
        if type((target.get("properties") or {}).get("volume")) not in (int, float):
            raise ValueError("Snapshot target does not expose a numeric volume property")
        if target["entity"] == "MixerVCA":
            owner, = destinations(target, "mixer", exactly_one=True)
            if owner["id"].lower() != mixer_id:
                raise ValueError("Snapshot VCA target belongs to a different mixer")
        else:
            under_mixer(target, "output", _BUS_TYPES, "MixerMaster")


def _check_send_routing(adapter: Any, data: dict) -> None:
    """Fail closed when the known return-to-source graph is incomplete."""
    read, destinations = _mixer_graph_reader(adapter)

    def effect_chain(bus: dict) -> dict:
        chain, = destinations(bus, "effectChain", exactly_one=True)
        if chain.get("entity") != "MixerBusEffectChain":
            raise ValueError("Mixer bus effect chain has the wrong entity")
        owner, = destinations(chain, "bus", exactly_one=True)
        if owner["id"].lower() != bus["id"].lower():
            raise ValueError("Mixer effect chain is not owned by the declared source bus")
        return chain

    source_id = data["source_bus"].lower()
    source = read(data["source_bus"])
    source_chain = effect_chain(source)
    if source_chain["id"].lower() != data["effect_chain"].lower():
        raise ValueError("Mixer Send effect chain is not the declared source bus's effect chain")
    destinations(source_chain, "effects")

    source_output = source
    source_ancestors = set()
    while source_output["entity"] != "MixerMaster":
        ancestor = source_output["id"].lower()
        if source_output["entity"] not in _BUS_TYPES or ancestor in source_ancestors:
            raise ValueError("Could not establish a unique master for the Mixer Send source")
        source_ancestors.add(ancestor)
        source_output, = destinations(source_output, "output", exactly_one=True)
    source_master = source_output["id"].lower()

    pending = [read(data["return_bus"])]
    seen: set[str] = set()
    while pending:
        bus = pending.pop()
        bus_id = bus["id"].lower()
        if bus_id == source_id:
            raise ValueError("Mixer Send would create a routing cycle back to its source bus")
        if bus_id in seen:
            continue
        seen.add(bus_id)
        entity = bus.get("entity")
        if entity not in _BUS_TYPES | _OUTPUT_TYPES:
            raise ValueError("Mixer routing left the project-level mixer bus graph")
        if entity == "MixerMaster":
            if bus_id != source_master:
                raise ValueError("Mixer Send routes into a different project MixerMaster")
        else:
            pending.extend(destinations(bus, "output", exactly_one=True))
        for effect in destinations(effect_chain(bus), "effects"):
            if effect.get("entity") == "MixerSend":
                target, = destinations(effect, "mixerReturn", exactly_one=True)
                if target.get("entity") != "MixerReturn":
                    raise ValueError("Existing Mixer Send targets an unexpected entity")
                pending.append(target)
