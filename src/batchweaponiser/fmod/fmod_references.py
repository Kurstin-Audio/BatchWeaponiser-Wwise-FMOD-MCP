"""Typed FMOD reference edits, leaf binding, and exact graph-delta verification.

Unlike arbitrary set_property, reference edits never assign strings/null to a
ManagedObject relationship. Supported links are AudioFile, output Bus, and an
existing CommandSound commandTarget retarget. First CommandSound creation is
a separate official-factory gap and is not provided here.

Public Apply write, receipt, graph-delta verification and the in-batch draft
hash cache for ``set_reference`` and scoped existing-event ``assign_to_bank``
live here. Authorization, token spend, snapshot restore and abort remain in
the Apply pipeline. This module does not import the MCP interface layer.
"""
from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import dataclass
from typing import Any, MutableMapping

from batchweaponiser.fmod.fmod_apply_refused import FmodApplyRefused, exception_details
from batchweaponiser.fmod.fmod_plan import FMOD_COMMAND_TARGET_ENTITIES
from batchweaponiser.fmod.fmod_scalars import _json, require_complete_graph
from batchweaponiser.fmod.fmod_reference_ownership import reference_ownership


REFERENCE_RULES = {
    "audioFile": ("SingleSound", frozenset({"AudioFile"}), "audio_refs"),
    "output": ("Event", frozenset({"MixerGroup", "MixerMaster"}), "buses"),
    # Concrete destinations already accepted by add_command_sound / projection.
    # Live Studio type evidence is isOfType("CommandTarget"); this frozenset is
    # not a newly invented entity list.
    "commandTarget": ("CommandSound", FMOD_COMMAND_TARGET_ENTITIES, "command_targets"),
}


def is_command_target(adapter: Any, obj: dict[str, Any]) -> bool:
    """Live CommandTarget gate. Prefer adapter.is_of_type when present."""
    if type(obj) is not dict or not obj.get("id") or type(obj.get("entity")) is not str:
        return False
    predicate = getattr(adapter, "is_of_type", None)
    if callable(predicate):
        try:
            return predicate(obj, "CommandTarget") is True
        except Exception:
            return False
    return obj.get("entity") in FMOD_COMMAND_TARGET_ENTITIES


def validate_bank_assignment_graph(adapter: Any, data: dict[str, Any]) -> dict[str, Any]:
    graph = adapter.inspect_event_graph(data["event"], max_nodes=10000)
    if (not graph.get("complete") or not graph.get("graph_sha256") or graph.get("graph_version") != 2
            or graph["graph_sha256"] != data.get("expected_event_graph_sha256")):
        raise ValueError("Bank assignment Event graph is incomplete or changed after preview")
    require_complete_graph(graph)
    event = adapter.resolve(data["event"]) or {}
    bank = adapter.resolve(data["bank"]) or {}
    if (event.get("entity") != "Event" or event.get("id") != (graph.get("event") or {}).get("id")
            or event.get('path') != graph['event'].get('path')
            or bank.get("entity") != "Bank" or not bank.get("id")):
        raise ValueError("Bank assignment needs the exact existing Event and Bank")
    expected_refs = data.get("expected_banks")
    if not isinstance(expected_refs, list):
        raise ValueError("Bank assignment requires the complete expected_banks list")
    expected = []
    for ref in expected_refs:
        resolved = adapter.resolve(ref) or {}
        if resolved.get("entity") != "Bank" or not resolved.get("id"):
            raise ValueError("expected_banks contains an unreadable or non-Bank reference")
        expected.append(resolved["id"])
    actual = [edge["target"] for edge in graph.get("edges", [])
              if edge.get("source") == event["id"] and edge.get("relationship") == "banks"]
    if len(set(expected)) != len(expected) or len(set(actual)) != len(actual) or sorted(actual) != sorted(expected):
        raise ValueError("Event Bank membership differs from the complete expected set")
    return {"graph": graph, "event": event, "bank": bank, "expected_ids": sorted(expected)}


def verify_bank_assignment_delta(before: dict[str, Any], after: dict[str, Any], *, event_id: str, bank_id: str) -> None:
    for graph in (before, after):
        if not graph.get("complete") or not graph.get("graph_sha256") or graph.get("graph_version") != 2:
            raise ValueError("Bank assignment delta cannot be proven from an incomplete graph")
        require_complete_graph(graph)
    expected = copy.deepcopy(before)
    new_edge = {"source": event_id, "relationship": "banks", "target": bank_id}
    if new_edge not in expected["edges"]:
        expected["edges"].append(new_edge)
    if not any(row.get("id") == bank_id and row.get("entity") == "Bank" for row in after["nodes"]):
        raise ValueError("assigned Bank leaf is missing from the resulting graph")
    def content(graph: dict[str, Any]) -> str:
        nodes = []
        for row in graph["nodes"]:
            if row.get("id") == bank_id:
                if row.get("entity") != "Bank":
                    raise ValueError("assigned Bank leaf changed entity")
            else:
                nodes.append(row)
        return json.dumps({"event": graph["event"], "nodes": sorted(nodes, key=lambda row: row["id"]),
            "edges": sorted(graph["edges"], key=lambda row: (row["source"],row["relationship"],row["target"]))},
            sort_keys=True, separators=(",", ":"), allow_nan=False)
    if content(expected) != content(after):
        raise ValueError("Bank assignment changed unreviewed Event graph content")


def validate_reference_graph(adapter: Any, data: dict[str, Any]) -> dict[str, Any]:
    graph = adapter.inspect_event_graph(data["event"], max_nodes=10000)
    if (not graph.get("complete") or not graph.get("graph_sha256")
            or graph.get("graph_sha256") != data.get("expected_event_graph_sha256")):
        raise ValueError("reference edit Event graph is incomplete or changed after preview")
    require_complete_graph(graph)
    event = adapter.resolve(data["event"]) or {}
    if event.get("entity") != "Event" or event.get("id") != graph["event"].get("id"):
        raise ValueError("reference owner is not the exact existing Event")
    target = adapter.resolve(data["ref"]) or {}
    destination = adapter.resolve(data["value"]) or {}
    previous = adapter.resolve(data["expected_current"]) or {}
    relationship = data["relationship"]
    rule = REFERENCE_RULES.get(relationship)
    if relationship == "commandTarget":
        if (not rule or target.get("entity") != rule[0]
                or not is_command_target(adapter, destination)
                or not is_command_target(adapter, previous)):
            raise ValueError("reference edit has an unsupported source or destination type")
    elif not rule or target.get("entity") != rule[0] or destination.get("entity") not in rule[1] or previous.get("entity") not in rule[1]:
        raise ValueError("reference edit has an unsupported source or destination type")
    rows = [node for node in graph["nodes"] if node["id"] == target.get("id")]
    if len(rows) != 1 or rows[0]["entity"] != target["entity"] or rows[0]["path"] != (target.get("path") or target["id"]):
        raise ValueError("reference source identity differs from the reviewed graph")
    root = graph.get("event") or {}
    if relationship == "output":
        if target.get("id") != root.get("id"):
            raise ValueError("output reference edit target is not the exact authorized Event")
    elif relationship == "commandTarget":
        if not any(row.get("id") == target.get("id") and row.get("entity") == "CommandSound" for row in graph.get("nodes", [])):
            raise ValueError("reference edit CommandSound is outside the authorized Event")
        if destination.get("id") == root.get("id") or previous.get("id") == root.get("id"):
            raise ValueError("commandTarget must not be the command's own owning Event")
    elif not any(row.get("id") == target.get("id") and row.get("entity") == "SingleSound" for row in graph.get("nodes", [])):
        raise ValueError("reference edit instrument is outside the authorized Event")
    if relationship == "audioFile":
        reference_ownership(graph, target["id"])
        if rows[0].get("audioFileId") != previous.get("id") or rows[0].get("audioFile") != (previous.get("path") or previous.get("id")):
            raise ValueError("reference current value and audio projection disagree")
    current = [edge.get("target") for edge in graph.get("edges", [])
               if edge.get("source") == target.get("id") and edge.get("relationship") == relationship]
    if current != [previous.get("id")] or not previous.get("id"):
        raise ValueError("reference current value is unreadable or changed after preview")
    return {"graph": graph, "target": target, "previous": previous, "destination": destination}


def verify_reference_delta(before: dict[str, Any], after: dict[str, Any], *,
                           target_id: str, relationship: str, previous_id: str,
                           destination_id: str, destination_path: str) -> None:
    """Prove that every owned node/edge changed only by the requested link.

    Referenced AudioFile/Bus leaf nodes may enter/leave this Event's read graph;
    they are not mutation targets. Metadata classification independently refuses
    writes to those referenced objects.
    """
    for graph in (before, after):
        if not graph.get("complete") or not graph.get("graph_sha256") or graph.get("graph_version") != 2:
            raise ValueError("reference delta cannot be proven with an incomplete Event graph")
        require_complete_graph(graph)
        if relationship == "audioFile": reference_ownership(graph, target_id)
    expected = copy.deepcopy(before)
    rows = [row for row in expected["nodes"] if row.get("id") == target_id]
    if len(rows) != 1:
        raise ValueError("reference target is not unique in the Event graph")
    if relationship == "audioFile":
        rows[0]["audioFile"] = destination_path
        rows[0]["audioFileId"] = destination_id
    elif relationship not in {"output", "commandTarget"}:
        raise ValueError("unsupported reference delta")
    links = [edge for edge in expected["edges"]
             if edge.get("source") == target_id and edge.get("relationship") == relationship]
    if len(links) != 1 or links[0].get("target") != previous_id:
        raise ValueError("reference edge did not match the before state")
    links[0]["target"] = destination_id
    _, target_entities, _ = REFERENCE_RULES[relationship]
    def content(graph: dict[str, Any]) -> str:
        nodes = []
        for row in graph["nodes"]:
            if row.get("id") in {previous_id, destination_id}:
                if row.get("entity") not in target_entities:
                    raise ValueError("reference leaf changed to an unexpected entity")
                continue
            nodes.append(row)
        return json.dumps({"event": graph["event"],
            "nodes": sorted(nodes, key=lambda row: row["id"]),
            "edges": sorted(graph["edges"], key=lambda row: (row["source"],row["relationship"],row["target"]))},
            sort_keys=True, separators=(",", ":"), allow_nan=False)
    if content(expected) != content(after):
        raise ValueError("reference edit changed unreviewed Event graph content")



@dataclass
class ReferenceApplyContext:
    plan_id: str
    reference_graphs: MutableMapping[str, dict[str, Any]]
    reference_leaves: dict[str, dict[str, Any]] | None
    scoped: bool


def confirm_bound_leaf(adapter: Any, bindings: dict | None, destination: str) -> dict | None:
    if bindings is None:
        return None
    expected = bindings.get(destination)
    observed = adapter.inspect_reference_leaf(destination)
    identity = adapter.resolve(destination)
    if (expected is None or _json(expected.get('identity')) != _json(identity)
            or expected.get('node_sha256') != hashlib.sha256(_json(observed).encode()).hexdigest()):
        raise FmodApplyRefused('Reference destination leaf changed since the token-bound projection.',
            expected_reference_leaf=expected, observed_reference_leaf=observed,
            observed_reference_identity=identity)
    return observed


def apply_set_reference(adapter: Any, op: Any, data: dict[str, Any], ctx: ReferenceApplyContext) -> Any:
    if not ctx.scoped:
        raise FmodApplyRefused("Reference writes require independent authorization_scope")
    cache = ctx.reference_graphs
    event = adapter.resolve(data["event"]) or {}
    event_id = event.get("id")
    entry = cache.get(event_id)
    draft_hash = data["expected_event_graph_sha256"]
    if entry and entry["draft_hash"] != draft_hash:
        raise FmodApplyRefused("Reference batch has inconsistent initial Event graph hashes")
    live_data = {**data, "expected_event_graph_sha256": entry["expected_hash"] if entry else draft_hash}
    try:
        check = validate_reference_graph(adapter, live_data)
    except ValueError as exc:
        raise FmodApplyRefused(str(exc)) from exc
    before = check["graph"]
    def confirm_destination_leaf():
        return confirm_bound_leaf(adapter, ctx.reference_leaves, check['destination']['id'])
    destination_leaf = confirm_destination_leaf()
    details, after = None, None
    try:
        details = adapter.call_bridge("setReference", {
            "planId": ctx.plan_id, "operationId": op.id, "ref": check["target"]["id"],
            "event": event_id, "relationship": data["relationship"],
            "value": check["destination"]["id"], "expectedCurrent": check["previous"]["id"],
            "beforeGraph": before,
            **({'referenceLeaf': destination_leaf} if destination_leaf is not None else {}),
        }, kind="write")
        confirm_destination_leaf()
        after = adapter.inspect_event_graph(str(event_id), max_nodes=10000)
        verify_reference_delta(before, after, target_id=check["target"]["id"],
            relationship=data["relationship"], previous_id=check["previous"]["id"],
            destination_id=check["destination"]["id"],
            destination_path=check["destination"].get("path") or check["destination"]["id"])
    except Exception as exc:
        failed_read_error = None
        if after is None:
            try:
                after = adapter.inspect_event_graph(str(event_id), max_nodes=10000)
            except Exception as read_exc:
                failed_read_error = {"type": type(read_exc).__name__, "message": str(read_exc)}
        raise FmodApplyRefused(str(exc), before_graph=before, after_graph=after,
                               bridge_result=details, cause_details=exception_details(exc),
                               failure_graph_read_error=failed_read_error) from exc
    cache[event_id] = {"draft_hash": draft_hash, "expected_hash": after["graph_sha256"],
        "bank_ids": sorted(edge["target"] for edge in after["edges"] if edge["source"]==event_id and edge["relationship"]=="banks")}
    return {**details, "before_graph": before, "after_graph": after,
            "graph_delta_verified": True}


def apply_assign_to_bank(adapter: Any, op: Any, data: dict[str, Any], ctx: ReferenceApplyContext) -> Any:
    cache = ctx.reference_graphs
    event = adapter.resolve(data["event"]) or {}
    event_id = event.get("id")
    entry = cache.get(event_id)
    draft_hash = data.get("expected_event_graph_sha256")
    if entry and entry["draft_hash"] != draft_hash:
        raise FmodApplyRefused("Bank batch has inconsistent initial Event graph hashes")
    live_data = {**data, "expected_event_graph_sha256": entry["expected_hash"] if entry else draft_hash}
    if entry:
        live_data["expected_banks"] = entry["bank_ids"]
    try:
        check = validate_bank_assignment_graph(adapter, live_data)
    except ValueError as exc:
        raise FmodApplyRefused(str(exc)) from exc
    before = check["graph"]
    bank_leaf = confirm_bound_leaf(adapter, ctx.reference_leaves, check['bank']['id'])
    details, after = None, None
    try:
        details = adapter.call_bridge("assignToBank", {"planId":ctx.plan_id,"operationId":op.id,
            "event":event_id,"bank":check["bank"]["id"],"expectedBanks":check["expected_ids"],
            'beforeGraph': before, **({'bankLeaf': bank_leaf} if bank_leaf is not None else {})},kind="write")
        confirm_bound_leaf(adapter, ctx.reference_leaves, check['bank']['id'])
        after = adapter.inspect_event_graph(str(event_id),max_nodes=10000)
        verify_bank_assignment_delta(before,after,event_id=event_id,bank_id=check["bank"]["id"])
    except Exception as exc:
        read_error = None
        if after is None:
            try: after = adapter.inspect_event_graph(str(event_id), max_nodes=10000)
            except Exception as read_exc: read_error = {'type': type(read_exc).__name__, 'message': str(read_exc)}
        raise FmodApplyRefused(str(exc),before_graph=before,after_graph=after,bridge_result=details,
            cause_details=exception_details(exc), failure_graph_read_error=read_error) from exc
    cache[event_id] = {"draft_hash":draft_hash,"expected_hash":after["graph_sha256"],
        "bank_ids":sorted(edge["target"] for edge in after["edges"] if edge["source"]==event_id and edge["relationship"]=="banks")}
    return {**details,"before_graph":before,"after_graph":after,"graph_delta_verified":True}
