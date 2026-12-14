"""Read-only compiler for the transitive impact of Event rename/move.

This is preparatory evidence, not a writable OperationPlan. Runtime mutation,
full dependency coverage and conflict-safe recovery are separate release gates.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
from typing import Any

from batchweaponiser.fmod.fmod_plan import is_safe_fmod_name

_GUID = re.compile(r"\{[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}\}")


def _hash(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
        separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()


def normalize_namespace(payload: dict[str, Any], *, reader_sha256: str) -> dict[str, Any]:
    """Do not let a partial, cyclic or internally inconsistent tree mint a hash."""
    result = copy.deepcopy(payload)
    problems = list(result.get("problems") or [])
    result["reader_sha256"] = reader_sha256
    nodes = result.get("nodes")
    if not isinstance(nodes, list):
        problems.append("namespace nodes are unreadable")
        nodes = []
    try:
        if not re.fullmatch(r"[0-9a-f]{64}", str(reader_sha256)):
            raise ValueError("namespace reader identity is missing")
        ids = {row["id"]: row for row in nodes}
        if len(ids) != len(nodes):
            raise ValueError("duplicate namespace GUID")
        root = ids.get(result.get("root_id"))
        if (not root or root.get("entity") != "MasterEventFolder" or root.get("parent_id") is not None
                or root.get("path") != "event:/" or root.get("containment") != "root"):
            raise ValueError("namespace root is missing or inconsistent")
        paths: set[str] = set()
        for row in nodes:
            if not _GUID.fullmatch(str(row["id"])):
                raise ValueError("namespace object has no exact GUID")
            if row["entity"] not in {"MasterEventFolder", "EventFolder", "Event"}:
                raise ValueError("unsupported namespace entity")
            if row["path"].casefold() in paths:
                raise ValueError("ambiguous namespace paths")
            paths.add(row["path"].casefold())
            if row is root:
                continue
            if row["entity"] == "MasterEventFolder":
                raise ValueError("namespace has an additional root")
            parent = ids.get(row["parent_id"])
            parent_types = {"Event"} if row.get("containment") == "nested_path" else {"EventFolder", "MasterEventFolder"}
            if (row.get("containment") not in {"folder", "nested_path"} or not parent or parent["entity"] not in parent_types
                    or (row["containment"] == "nested_path" and row["entity"] != "Event")):
                raise ValueError("namespace parent is missing or not a folder")
            if not is_safe_fmod_name(row["name"]) or row["name"] in {".", ".."}:
                raise ValueError("unsafe namespace name")
            expected = parent["path"] + ("" if parent is root else "/") + row["name"]
            if row["path"] != expected:
                raise ValueError("namespace path disagrees with parent/name")
            visited = {row["id"]}
            while parent is not root:
                if parent["id"] in visited:
                    raise ValueError("namespace cycle")
                visited.add(parent["id"])
                parent = ids[parent["parent_id"]]
        if (result.get("schema") != 2 or not result.get("project_path")
                or not _GUID.fullmatch(str(result.get("workspace_id")))):
            raise ValueError("namespace schema or project identity is missing")
        census = result.get("model_events")
        if not isinstance(census, list):
            raise ValueError("Event model census is missing")
        census_ids = set()
        for row in census:
            event = ids.get(row["id"])
            if row["id"] in census_ids or not event or event["entity"] != "Event":
                raise ValueError("Event model census is duplicated or absent from the namespace")
            if (row["name"] != event["name"] or row["path"] != event["path"]
                    or type(row.get("in_browser")) is not bool
                    or row["in_browser"] != (event["containment"] == "folder")):
                raise ValueError("Event model census disagrees with namespace name/path/containment")
            census_ids.add(row["id"])
        if census_ids != {row["id"] for row in nodes if row["entity"] == "Event"}:
            raise ValueError("Event model census omits namespace Events")
        consumers = result.get("known_consumers")
        if not isinstance(consumers, list):
            raise ValueError("known consumer inventory is missing")
        if result.get("consumer_coverage") != ["EventSound", "CommandSound"]:
            raise ValueError("consumer coverage contract is missing")
        # Official model.EventSound references a model.Event or snapshot. The
        # namespace reader enumerates EventSound with includeDerivedTypes:true,
        # which also returns SnapshotModule. Coverage stays EventSound/CommandSound;
        # SnapshotModule is the documented derived Event/snapshot instrument, not
        # a new guessed consumer kind. Its event relationship may target Snapshot
        # rather than Event, so event_references can be empty.
        derived_event_sound_consumers = {"SnapshotModule"}
        allowed_consumers = set(result["consumer_coverage"]) | derived_event_sound_consumers
        seen_consumers: set[str] = set()
        for consumer in consumers:
            if not _GUID.fullmatch(str(consumer.get("id"))):
                raise ValueError("consumer has no exact GUID")
            if consumer["id"] in seen_consumers:
                raise ValueError("duplicate consumer GUID")
            seen_consumers.add(consumer["id"])
            if consumer["entity"] not in allowed_consumers:
                raise ValueError("unknown consumer entity")
            links = consumer["event_references"]
            if not isinstance(links, list):
                raise ValueError("consumer links are unreadable")
            for link in links:
                if (not isinstance(link.get("relationship"), str) or not link["relationship"]
                        or not _GUID.fullmatch(str(link.get("target_id")))):
                    raise ValueError("consumer link is malformed")
            consumer["event_references"] = sorted(links, key=lambda row: (row["relationship"],row["target_id"]))
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        problems.append(str(exc))
    result["nodes"] = sorted(nodes, key=lambda row: str(row.get("id")) if isinstance(row, dict) else "")
    result["known_consumers"] = sorted(result.get("known_consumers") or [],
        key=lambda row: str(row.get("id")) if isinstance(row, dict) else "")
    result["model_events"] = sorted(result.get("model_events") or [],
        key=lambda row: str(row.get("id")) if isinstance(row, dict) else "")
    if result.get("truncated"):
        problems.append("namespace/consumer inventory was truncated")
    result["problems"] = sorted(set(problems))
    result["namespace_complete"] = not problems
    result["path_writes_supported"] = False
    result["path_impact_complete"] = False
    result["namespace_sha256"] = None if problems else _hash({key:result[key] for key in (
        "schema", "project_path", "workspace_id", "root_id", "nodes", "model_events",
        "known_consumers", "consumer_coverage", "reader_sha256")})
    return result


def draft_path_change(snapshot: dict[str, Any], change: dict[str, Any]) -> dict[str, Any]:
    """Compile an exact rename OR move without mutating a caller's snapshot."""
    if isinstance(change, dict) and change.get("action") == "batch":
        if set(change) != {"action", "changes"}:
            raise ValueError("batch path change requires only action and changes")
        return draft_path_change_batch(snapshot, change["changes"])
    verified = normalize_namespace(snapshot, reader_sha256=snapshot.get("reader_sha256", ""))
    if (not verified["namespace_complete"] or not snapshot.get("namespace_sha256")
            or verified["namespace_sha256"] != snapshot["namespace_sha256"]):
        raise ValueError("path impact requires an intact complete namespace snapshot")
    if not isinstance(change, dict) or change.get("action") not in {"set_name", "move_object"}:
        raise ValueError("path change action must be set_name or move_object")
    field = "new_name" if change["action"] == "set_name" else "new_parent"
    if set(change) != {"action", "ref", field}:
        raise ValueError("path change requires only action, ref and " + field)
    nodes = snapshot["nodes"]
    by_id = {row["id"]: row for row in nodes}
    def resolve(ref: Any) -> dict[str, Any]:
        matches = [row for row in nodes if row["id"] == ref or row["path"] == ref]
        if len(matches) != 1:
            raise ValueError("path-change reference is absent or ambiguous: " + str(ref))
        return matches[0]
    target = resolve(change["ref"])
    if target["entity"] not in {"Event", "EventFolder"}:
        raise ValueError("only exact Event/EventFolder targets may be renamed or moved")
    if target["containment"] == "nested_path" and field == "new_parent":
        raise ValueError("moving a nested Event requires its actual authoring ownership relationship, not a folder assignment")
    descendants = {target["id"]}
    for row in sorted(nodes, key=lambda row: len(row["path"])):
        if row["parent_id"] in descendants:
            descendants.add(row["id"])
    previous_parent = by_id[target["parent_id"]]
    parent = previous_parent if field == "new_name" else resolve(change[field])
    parent_types = {"Event"} if target["containment"] == "nested_path" else {"EventFolder", "MasterEventFolder"}
    if parent["entity"] not in parent_types or parent["id"] in descendants:
        raise ValueError("move destination is not a folder or would create a cycle")
    name = change[field] if field == "new_name" else target["name"]
    if not is_safe_fmod_name(name) or name in {".", ".."}:
        raise ValueError("new_name must be an exact safe FMOD name")
    new_path = parent["path"] + ("" if parent["entity"] == "MasterEventFolder" else "/") + name
    changes = []
    for identifier in descendants:
        row = by_id[identifier]
        after = new_path + row["path"][len(target["path"]):]
        if any(other["id"] not in descendants and other["path"].casefold() == after.casefold() for other in nodes):
            raise ValueError("path change collides with an existing object: " + after)
        if row["path"] != after:
            changes.append({"id":identifier,"entity":row["entity"],"before":row["path"],"after":after})
    changes.sort(key=lambda row: (row["before"],row["id"]))
    event_ids = {row["id"] for row in changes if row["entity"] == "Event"}
    consumers = []
    for consumer in snapshot["known_consumers"]:
        references = [row for row in consumer["event_references"] if row["target_id"] in event_ids]
        if references:
            consumers.append({**consumer,"event_references":references})
    return {"kind":"fmod_path_impact_preview", "action":change["action"], "target_id":target["id"],
        "expected_name":target["name"],"new_name":name,"expected_parent_id":previous_parent["id"],
        "new_parent_id":parent["id"],"expected_namespace_sha256":snapshot["namespace_sha256"],
        "path_changes":changes,"known_consumers":consumers,"deletions":[],"idempotent":not changes,
        "executable":False,"path_impact_complete":False,"blocking_requirements":[
            "Independent authorization for every affected GUID/path and exact parent membership",
            "Full Event graphs, nested Event paths and internal dependency preservation checks",
            "Explicit review of external path consumers; no Unity/Auto Export edits are implied",
            "Token-bound write CAS, collision recheck, recovery journal and real Test canary"],
        "writes_performed":False}


def predict_path_change(snapshot: dict[str, Any], change: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Predict only the namespace delta; never equate this with audio-graph safety."""
    if change.get("action") not in {"set_name", "move_object"}:
        raise ValueError("namespace prediction requires one rename or move")
    preview = draft_path_change(snapshot, change)
    expected = copy.deepcopy(snapshot)
    paths = {row["id"]:row["after"] for row in preview["path_changes"]}
    for row in expected["nodes"]:
        if row["id"] in paths:
            row["path"] = paths[row["id"]]
        if row["id"] == preview["target_id"]:
            row["name"] = preview["new_name"]
            row["parent_id"] = preview["new_parent_id"]
    for row in expected["model_events"]:
        if row["id"] in paths:
            row["path"] = paths[row["id"]]
        if row["id"] == preview["target_id"]:
            row["name"] = preview["new_name"]
    predicted = normalize_namespace(expected, reader_sha256=expected["reader_sha256"])
    if not predicted["namespace_complete"]:
        raise ValueError("predicted namespace is inconsistent: " + "; ".join(predicted["problems"]))
    return preview, predicted


def verify_path_change_delta(before: dict[str, Any], after: dict[str, Any], change: dict[str, Any]) -> dict[str, Any]:
    """Compare all namespace rows, census and known references, not just the target."""
    preview, expected = predict_path_change(before, change)
    observed = normalize_namespace(after, reader_sha256=after.get("reader_sha256", ""))
    if (not observed["namespace_complete"] or observed["namespace_sha256"] != after.get("namespace_sha256")
            or observed["namespace_sha256"] != expected["namespace_sha256"]):
        raise ValueError("path change affected unreviewed namespace content or supplied incomplete evidence")
    return {"namespace_delta_verified":True,"expected_namespace_sha256":expected["namespace_sha256"],
        "path_changes":preview["path_changes"],"authoring_graph_verified":False,"external_consumers_verified":False}


def draft_path_change_batch(snapshot: dict[str, Any], changes: list[dict[str, Any]]) -> dict[str, Any]:
    """Ordered batch planning uses each preceding predicted namespace, not stale paths."""
    if not isinstance(changes, list) or not 1 <= len(changes) <= 200:
        raise ValueError("path batch requires 1..200 explicit changes")
    state = snapshot
    steps = []
    total = 0
    for index, change in enumerate(changes):
        if not isinstance(change, dict):
            raise ValueError("path batch entries must be objects")
        try:
            preview, predicted = predict_path_change(state, change)
        except ValueError as exc:
            raise ValueError("path batch step " + str(index + 1) + ": " + str(exc)) from exc
        total += len(preview["path_changes"])
        if total > 10000:
            raise ValueError("path batch exceeds 10000 explicit path transitions")
        steps.append({**preview,"index":index+1,"expected_after_namespace_sha256":predicted["namespace_sha256"]})
        state = predicted
    final_nodes = {row["id"]:row for row in state["nodes"]}
    final_changes = [{"id":row["id"],"before":row["path"],"after":final_nodes[row["id"]]["path"]}
                     for row in snapshot["nodes"] if row["path"] != final_nodes[row["id"]]["path"]]
    return {"kind":"fmod_path_impact_batch_preview","steps":steps,"final_path_changes":final_changes,
        "initial_namespace_sha256":snapshot["namespace_sha256"],"final_namespace_sha256":state["namespace_sha256"],
        "has_intermediate_changes":any(not step["idempotent"] for step in steps),
        "executable":False,"path_impact_complete":False,"writes_performed":False,"deletions":[]}
