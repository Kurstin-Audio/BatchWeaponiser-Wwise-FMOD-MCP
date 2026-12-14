"""Read-only capture of selected typed reference/scalar values into a recipe.

This is a value snapshot, never graph cloning or inferred target authority.
Scalar capture uses the explicit catalog and independently scoped graph-delta
pipeline. The legacy generic property route is never a fallback.
Paired native modes use the existing live-source copy operation; their original
source graph remains mandatory at Apply, not a portable guessed enum snapshot.
"""
from __future__ import annotations

import copy
from typing import Any

from batchweaponiser.fmod.fmod_plan import is_plan_ref, is_operation_ref, is_safe_fmod_name
from batchweaponiser.fmod.fmod_references import REFERENCE_RULES
from batchweaponiser.fmod.fmod_scalars import SCALAR_RULES, read_scalar_snapshot
from batchweaponiser.fmod.fmod_reference_ownership import reference_ownership
from batchweaponiser.fmod.fmod_templates import _digest, expand_fmod_template
from batchweaponiser.fmod.fmod_playlist_modes import MODE_FIELDS, mode_node


def _identity(adapter: Any) -> dict:
    info = adapter.check_connection()
    if not info.connected or info.target != "fmod" or not info.project_path or not info.project_key or not info.tool_version:
        raise ValueError("template capture requires known live FMOD project identity and version")
    return {"project_path": info.project_path, "project_key": info.project_key, "studio_version": info.tool_version}


def _graph(adapter: Any, event: str, max_nodes: int) -> dict:
    graph = adapter.inspect_event_graph(event, max_nodes=max_nodes)
    if (graph.get("found") is not True or graph.get("complete") is not True
            or graph.get("truncated") or graph.get("problems") or graph.get("graph_version") != 2
            or not graph.get("graph_sha256")):
        raise ValueError("template capture requires a complete untruncated Event graph")
    core = {key: graph[key] for key in ("event", "nodes", "edges", "graph_version")}
    if _digest(core) != graph["graph_sha256"]:
        raise ValueError("template capture graph hash does not match its complete content")
    return graph


def capture_fmod_template(adapter: Any, event_ref: str, capture: dict, *, max_nodes: int = 2000) -> dict:
    if type(max_nodes) is not int or not 1 <= max_nodes <= 10000:
        raise ValueError("capture max_nodes must be an integer in 1..10000")
    if (type(capture) is not dict or set(capture) != {"name", "ref", "fields"}
            or not is_safe_fmod_name(capture["name"])
            or not is_plan_ref(capture["ref"]) or is_operation_ref(capture["ref"])
            or not is_plan_ref(event_ref) or is_operation_ref(event_ref)):
        raise ValueError("capture_template requires exact name/ref/fields and an existing Event reference")
    fields = capture["fields"]
    if (type(fields) is not list or not fields or len(fields) > 20
            or any(type(field) is not str for field in fields) or len(set(fields)) != len(fields)):
        raise ValueError("capture fields must be explicit, unique and bounded")
    mode_fields = set(fields) & set(MODE_FIELDS)
    if mode_fields and mode_fields != set(MODE_FIELDS):
        raise ValueError('playlistMode/playbackMode capture requires the complete observed pair')
    unsupported = sorted(set(fields) - (set(REFERENCE_RULES) | set(SCALAR_RULES) | set(MODE_FIELDS)))
    if unsupported:
        raise ValueError("template copy fields are not yet supported (no generic fallback): " + ", ".join(unsupported))
    before_identity = _identity(adapter)
    graph = _graph(adapter, event_ref, max_nodes)
    root = graph["event"]
    owner = adapter.resolve(event_ref) or {}
    if owner.get("entity") != "Event" or owner.get("id") != root.get("id"):
        raise ValueError("template capture owner is not the exact requested Event")
    source = adapter.resolve(capture["ref"]) or {}
    nodes = [row for row in graph["nodes"] if row.get("id") == source.get("id")]
    if (len(nodes) != 1 or not source.get("id") or nodes[0].get("entity") != source.get("entity")
            or nodes[0].get("path") != (source.get("path") or source["id"])):
        raise ValueError("template source is not unique in the exact Event graph")
    captured = []
    scalars = []
    modes = None
    if mode_fields:
        if owner.get('isValid') is not True or source.get('isValid') is not True:
            raise ValueError('playlist mode capture requires literally live source/Event identities')
        values = {field: nodes[0].get('properties', {}).get(field) for field in MODE_FIELDS}
        mode_node(graph, root['id'], source['id'], values)
        modes = copy.deepcopy(values)
    for field in sorted(fields):
        if field in MODE_FIELDS:
            continue  # Paired observed-mode operation, never a generic scalar.
        if field in SCALAR_RULES:
            if field=='isCutoff' and source.get('entity')=='MultiSound':
                from batchweaponiser.fmod.fmod_scalars import require_complete_graph,validate_multi_sound_members
                validate_multi_sound_members(require_complete_graph(graph),source['id'],adapter)
            scalars.append({"field": field, "value": read_scalar_snapshot(graph, source, field)})
            continue
        entity, destinations, _ = REFERENCE_RULES[field]
        if source["entity"] != entity or (field == "output" and source["id"] != root["id"]):
            raise ValueError("template field does not match the source entity or Event")
        if field == "audioFile": reference_ownership(graph, source["id"])
        edges = [edge for edge in graph["edges"] if edge.get("source") == source["id"] and edge.get("relationship") == field]
        if len(edges) != 1:
            raise ValueError("template reference is missing or ambiguous")
        destination = adapter.resolve(edges[0]["target"]) or {}
        leaves = [row for row in graph["nodes"] if row.get("id") == destination.get("id")]
        if (destination.get("id") != edges[0]["target"] or destination.get("entity") not in destinations
                or len(leaves) != 1 or leaves[0].get("entity") != destination["entity"]):
            raise ValueError("template reference destination changed, disappeared or has unsupported type")
        if field == "audioFile" and (nodes[0].get("audioFileId") != destination["id"]
                or nodes[0].get("audioFile") != destination.get("path")):
            raise ValueError("template audio GUID/path evidence is inconsistent")
        captured.append({"field": field, "id": destination["id"], "entity": destination["entity"],
                         "path": destination.get("path")})
    after = _graph(adapter, root["id"], max_nodes)
    source_after = adapter.resolve(capture["ref"]) or {}
    owner_after = adapter.resolve(event_ref) or {}
    if (before_identity != _identity(adapter) or graph["graph_sha256"] != after["graph_sha256"]
            or source_after != source or owner_after != owner):
        raise ValueError("project/source/Event graph changed during template capture")
    parameters = {"target_event": {"type": "ref"}, "target_graph_sha256": {"type": "sha256"}}
    sample = {"target_event": root["id"], "target_graph_sha256": graph["graph_sha256"]}
    if source["entity"] != "Event":
        parameters["target_object"] = {"type": "ref"}
        sample["target_object"] = source["id"]
    operations = []
    for row in captured:
        previous = "previous_" + row["field"]
        parameters[previous] = {"type": "ref"}
        sample[previous] = row["id"]
        operations.append({"id": "copy_" + row["field"], "type": "set_reference", "data": {
            "ref": {"$param": "target_event" if source["entity"] == "Event" else "target_object"},
            "event": {"$param": "target_event"}, "relationship": row["field"], "value": row["id"],
            "expected_current": {"$param": previous}, "expected_event_graph_sha256": {"$param": "target_graph_sha256"}}})
    for row in scalars:
        previous = "previous_" + row["field"]
        kind = SCALAR_RULES[row["field"]][1]
        parameters[previous] = {"type": {"time": "number", "one": "number", "percent": "number"}.get(kind, kind)}
        sample[previous] = row["value"]
        operations.append({"id": "copy_" + row["field"], "type": "set_property", "data": {
            "ref": {"$param": "target_event" if source["entity"] == "Event" else "target_object"},
            "event": {"$param": "target_event"}, "property": row["field"], "value": copy.deepcopy(row["value"]),
            "expected_current": {"$param": previous}, "expected_event_graph_sha256": {"$param": "target_graph_sha256"}}})
    if modes is not None:
        # Structural validation only: a copy cannot target its source. Use an
        # explicitly synthetic unused GUID instead of relaxing that invariant
        # or returning a guessed real target binding to the caller.
        known = {node['id'] for node in graph['nodes']}
        for index in range(len(known) + 1):
            synthetic = '{00000000-0000-0000-0000-' + format(index, '012x') + '}'
            if synthetic not in known:
                sample['target_object'] = synthetic
                break
        parameters['previous_playlist_modes'] = {'type': 'json'}
        sample['previous_playlist_modes'] = copy.deepcopy(modes)
        operations.append({'id': 'copy_playlist_modes', 'type': 'copy_playlist_modes', 'data': {
            'event': {'$param': 'target_event'}, 'container': {'$param': 'target_object'},
            'source_event': root['id'], 'source_container': source['id'],
            'expected_event_graph_sha256': {'$param': 'target_graph_sha256'},
            'expected_source_graph_sha256': graph['graph_sha256'],
            'expected_current': {'$param': 'previous_playlist_modes'}, 'source_values': modes}})
    definition = {"schema": 1, "target": "fmod", "name": capture["name"],
                  "parameters": parameters, "operations": operations}
    # Internal type/structure validation only. No target defaults are returned.
    expanded = expand_fmod_template(definition, sample)
    return {"template_definition": definition, "template_sha256": expanded["template_receipt"]["template_sha256"],
        "capture_evidence": {**before_identity, "event_id": root["id"], "source": copy.deepcopy(source),
            "source_graph_sha256": graph["graph_sha256"], "captured_references": captured,
            **({"captured_properties": scalars} if scalars else {}),
            **({'captured_playlist_modes': copy.deepcopy(modes)} if modes is not None else {})},
        "source_snapshot_included": True, "snapshot_kind": (
            'observed_playlist_modes_and_selected_scalars' if modes is not None and scalars else
            'observed_playlist_modes' if modes is not None else
            "selected_scalar_and_reference_values" if scalars and captured else
            "selected_scalar_values" if scalars else "selected_reference_values"),
        "target_bindings_required": True, "authorization_included": False,
        "graph_clone_supported": False, "scalar_copy_supported": bool(scalars),
        **({'playlist_mode_copy_supported': True, 'live_source_required': True,
            'playback_semantics_verified': False} if modes is not None else {})}


def capture_reference_template(adapter: Any, event_ref: str, capture: dict, *, max_nodes: int = 2000) -> dict:
    """Compatibility helper: its reference-only contract is intentionally stable."""
    if (type(capture) is dict and type(capture.get("fields")) is list
            and any(type(field) is not str or field not in REFERENCE_RULES for field in capture["fields"])):
        raise ValueError("reference capture does not support scalar fields; use capture_fmod_template")
    return capture_fmod_template(adapter, event_ref, capture, max_nodes=max_nodes)
