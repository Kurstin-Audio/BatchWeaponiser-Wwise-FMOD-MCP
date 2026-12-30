"""Official 2.03.14 Event.addMarkerTrack and MarkerTrack logic factories.

FMOD Studio 2.03.14 documents these Event and MarkerTrack factories.
Event.addMarkerTrack creates the owning track. addNamedMarker, addRegion,
and addSustainPoint create NamedMarker, LoopRegion, and SustainPoint.
The loop mode enum has values None=0, Looping=1, and Magnet=2. Its default
is Looping. Both transition factories target a NamedMarker or LoopRegion.

Timeline positions must be finite numbers at or above zero. Region lengths
must be positive. The upper extent follows existing content, and these
factories expose no separate upper placement bound. Automation points and
conditions on arbitrary parameters use separate range admission.

Observed official Examples metadata (read-only) persists
Event.markerTracks, Timeline.markers, and marker relationships
markerTrack, timeline, and (for transitions) destination. Those
observed memberships are required for readback. Implicit companions
such as transitionTimeline or quantizationInterval are not invented
as required factory results.

Marker objects must be new. An existing Event requires an explicit GUID grant.
"""
from __future__ import annotations

from math import isfinite
from typing import Any

from batchweaponiser.fmod.fmod_plan import is_operation_ref, is_safe_fmod_name, is_plan_ref
from batchweaponiser.fmod.fmod_project_identity import same_bound_project

CREATE_MARKER_TRACK = "create_marker_track"
ADD_NAMED_MARKER = "add_named_marker"
ADD_LOOP_REGION = "add_loop_region"
ADD_SUSTAIN_POINT = "add_sustain_point"
ADD_TRANSITION_MARKER = "add_transition_marker"
ADD_TRANSITION_REGION = "add_transition_region"
MARKER_OPERATIONS = frozenset({
    CREATE_MARKER_TRACK, ADD_NAMED_MARKER, ADD_LOOP_REGION,
    ADD_SUSTAIN_POINT, ADD_TRANSITION_MARKER, ADD_TRANSITION_REGION,
})
DESTINATION_OPERATIONS = frozenset({ADD_NAMED_MARKER, ADD_LOOP_REGION})
DESTINATION_ENTITIES = frozenset({"NamedMarker", "LoopRegion"})
REGION_LOOP_MODES = {"None": 0, "Looping": 1, "Magnet": 2}
REGION_LOOP_MODE_VALUES = frozenset(REGION_LOOP_MODES.values())

_COMMON = frozenset({"declared_targets", "touches_metadata", "touches_disk"})
_ALLOWED = {
    CREATE_MARKER_TRACK: frozenset({"event"}) | _COMMON,
    ADD_NAMED_MARKER: frozenset({"track", "name", "position_seconds"}) | _COMMON,
    ADD_LOOP_REGION: frozenset({"track", "name", "position_seconds", "length_seconds", "loop_mode"}) | _COMMON,
    ADD_SUSTAIN_POINT: frozenset({"track", "position_seconds"}) | _COMMON,
    ADD_TRANSITION_MARKER: frozenset({"track", "position_seconds", "destination"}) | _COMMON,
    ADD_TRANSITION_REGION: frozenset({"track", "position_seconds", "length_seconds", "destination"}) | _COMMON,
}


def official_timeline_position(value: Any, *, field: str = "position_seconds") -> list[str]:
    """Refuse non-finite or negative positions; official timeline minimum is 0."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        return [field + " must be a finite official numerical position"]
    if value < 0:
        return [field + " must be at least 0; official timeline minimum value is always 0"]
    return []


def official_region_length(value: Any, *, field: str = "length_seconds") -> list[str]:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        return [field + " must be a finite official numerical length"]
    if value <= 0:
        return [field + " must be a positive official numerical length"]
    return []


def official_loop_mode(value: Any) -> tuple[int | None, list[str]]:
    if value is None:
        return None, []
    if isinstance(value, bool):
        return None, ["loop_mode must be an official project.regionLoopMode name or integer"]
    if isinstance(value, int) and value in REGION_LOOP_MODE_VALUES:
        return value, []
    if isinstance(value, str) and value in REGION_LOOP_MODES:
        return REGION_LOOP_MODES[value], []
    return None, ["loop_mode must be official project.regionLoopMode None, Looping, or Magnet (0, 1, or 2)"]


def existing_marker_host(ref: Any) -> bool:
    return is_plan_ref(ref) and ref.startswith("{")


def validate_marker_fields(op_type: str, data: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    allowed = _ALLOWED[op_type]
    extra = set(data) - allowed
    if extra:
        errors.append(op_type + " has unknown fields: " + ", ".join(sorted(map(str, extra))))
    if op_type == CREATE_MARKER_TRACK:
        event = data.get("event")
        if not (is_operation_ref(event) or existing_marker_host(event)):
            errors.append("event must be a prior create_event operation or an authorized Event GUID")
        return errors
    track = data.get("track")
    if not isinstance(track, str) or not is_operation_ref(track):
        errors.append("track must be an exact prior create_marker_track operation")
    if op_type in {ADD_NAMED_MARKER, ADD_LOOP_REGION}:
        if not is_safe_fmod_name(data.get("name")):
            errors.append("name must be 1-128 characters without slashes or control characters")
    if op_type in {ADD_NAMED_MARKER, ADD_LOOP_REGION, ADD_SUSTAIN_POINT, ADD_TRANSITION_MARKER, ADD_TRANSITION_REGION}:
        errors.extend(official_timeline_position(data.get("position_seconds")))
    if op_type in {ADD_LOOP_REGION, ADD_TRANSITION_REGION}:
        errors.extend(official_region_length(data.get("length_seconds")))
    if op_type == ADD_LOOP_REGION:
        _, mode_errors = official_loop_mode(data.get("loop_mode"))
        errors.extend(mode_errors)
    if op_type in {ADD_TRANSITION_MARKER, ADD_TRANSITION_REGION}:
        destination = data.get("destination")
        if not isinstance(destination, str) or not is_operation_ref(destination):
            errors.append("destination must be an exact prior add_named_marker or add_loop_region operation")
    return errors


def _destination_ids(node: dict[str, Any], name: str, edges: list[dict[str, Any]] | None = None) -> list[str]:
    relation = (node.get("relationships") or {}).get(name) or {}
    values = relation.get("destinations")
    if values is None and edges is not None:
        values = [edge.get("target") for edge in edges
                  if edge.get("source") == node.get("id") and edge.get("relationship") == name]
    values = values or []
    ids: list[str] = []
    for item in values:
        if isinstance(item, str) and item:
            ids.append(item)
        elif isinstance(item, dict) and item.get("id"):
            ids.append(str(item["id"]))
        else:
            raise ValueError("marker relationship " + name + " has an unreadable destination")
    return ids


def _one_id(node: dict[str, Any], name: str, edges: list[dict[str, Any]] | None = None) -> str | None:
    values = _destination_ids(node, name, edges)
    return values[0] if len(values) == 1 else None


def _same_number(actual: Any, expected: Any, label: str) -> None:
    if isinstance(actual, bool) or not isinstance(actual, (int, float)) or not isfinite(actual):
        raise ValueError(label + " is missing or not a finite official numerical value")
    if float(actual) != float(expected):
        raise ValueError(label + " does not match the official factory argument")


def _host_digest(graph, event_id, tracks=(), markers=(), conditions=()):
    """Exclude only receipted additions to the two existing parent memberships."""
    from batchweaponiser.fmod.fmod_path_preservation import digest

    nodes = graph["node_by_id"]
    event = nodes.get(event_id, {})
    timeline = _one_id(event, "timeline", graph["edges"])
    if (event.get("entity") != "Event" or nodes.get(timeline, {}).get("entity") != "Timeline"
            or _one_id(nodes[timeline], "event", graph["edges"]) != event_id):
        raise ValueError("Existing marker host must be a live Event with its own Timeline")
    new_ids = set(tracks) | set(markers) | set(conditions)
    additions = {(event_id, "markerTracks", item) for item in tracks}
    additions.update((timeline, "markers", item) for item in markers)
    edges = [(e["source"], e["relationship"], e["target"]) for e in graph["edges"]
             if e["source"] not in new_ids]
    if not additions.issubset(edges):
        raise ValueError("Marker parent membership incomplete")
    return digest({"nodes": {key: value for key, value in nodes.items() if key not in new_ids},
                   "relations": [edge for edge in edges if edge not in additions]})


def bind_marker_hosts(adapter, plan, identity):
    from batchweaponiser.fmod.fmod_container_graph import read_bounded_container_graph

    hosts = {op.data["event"] for op in plan.operations if op.enabled and op.type == CREATE_MARKER_TRACK
             and existing_marker_host(op.data.get("event"))}
    return {host: _host_digest(read_bounded_container_graph(adapter, host, identity), host)
            for host in sorted(hosts)}


def verify_marker_readback(adapter, plan, created_refs, operation_results, identity, *, hosts=None):
    """Confirm official marker factories and observed memberships."""
    result = {"passed": False, "problems": []}
    try:
        ops = [op for op in plan.operations if op.enabled and op.type in MARKER_OPERATIONS]
        if not ops:
            result["passed"] = True
            return result
        from batchweaponiser.fmod.fmod_container_graph import read_bounded_container_graph
        graphs = {}
        def graph_for(event_id: str):
            if event_id not in graphs:
                graphs[event_id] = read_bounded_container_graph(adapter, event_id, identity, reads=2)
            return graphs[event_id]

        def receipt(op, entity):
            created_id = created_refs.get("op:" + op.id)
            row = next((item for item in operation_results if item.get("id") == op.id), None)
            if not created_id:
                raise ValueError(op.type + " creation refs are missing")
            if not isinstance(row, dict) or not isinstance(row.get("details"), dict):
                raise ValueError(op.type + " receipt is missing")
            details = row["details"]
            if details.get("id") != created_id or details.get("entity") != entity or details.get("isValid") is not True:
                raise ValueError(op.type + " receipt does not match the official factory ManagedObject")
            return created_id

        def load(event_ref):
            event_id = event_ref if existing_marker_host(event_ref) else created_refs.get(event_ref)
            if not event_id:
                raise ValueError("marker Event ref is missing")
            graph = graph_for(event_id)
            nodes = dict(graph["node_by_id"])
            edges = graph["edges"]
            event = nodes.get(event_id)
            if not event or event.get("entity") != "Event":
                raise ValueError("marker Event is missing from the graph")
            timeline_id = _one_id(event, "timeline", edges)
            timeline = nodes.get(timeline_id) if timeline_id else None
            if not timeline or timeline.get("entity") != "Timeline":
                raise ValueError("new Event is missing its Timeline")
            return event_id, nodes, event, timeline, edges

        for op in ops:
            if op.type == CREATE_MARKER_TRACK:
                event_id, nodes, event, timeline, edges = load(op.data["event"])
                track_id = receipt(op, "MarkerTrack")
                track = nodes.get(track_id)
                if not track or track.get("entity") != "MarkerTrack" or track.get("isValid") is False:
                    raise ValueError("created MarkerTrack is missing, invalid, or has the wrong entity")
                if track_id not in _destination_ids(event, "markerTracks", edges):
                    raise ValueError("Event.markerTracks does not contain the new MarkerTrack")
                continue

            track_id = created_refs.get(op.data["track"])
            if not track_id:
                raise ValueError("marker track ref is missing")
            # Host Event is the parent of the this-plan marker track.
            event_ref = None
            for prior in plan.operations:
                if prior.id == op.data["track"].removeprefix("op:") and prior.type == CREATE_MARKER_TRACK:
                    event_ref = prior.data["event"]
                    break
            if not event_ref:
                raise ValueError("marker track is not a prior create_marker_track operation")
            event_id, nodes, event, timeline, edges = load(event_ref)
            track = nodes.get(track_id)
            if not track or track.get("entity") != "MarkerTrack":
                raise ValueError("marker track is missing from the graph")

            entity = {
                ADD_NAMED_MARKER: "NamedMarker",
                ADD_LOOP_REGION: "LoopRegion",
                ADD_SUSTAIN_POINT: "SustainPoint",
                ADD_TRANSITION_MARKER: "TransitionMarker",
                ADD_TRANSITION_REGION: "TransitionRegion",
            }[op.type]
            marker_id = receipt(op, entity)
            marker = nodes.get(marker_id)
            if not marker or marker.get("entity") != entity or marker.get("isValid") is False:
                raise ValueError("created " + entity + " is missing, invalid, or has the wrong entity")
            if marker_id not in _destination_ids(timeline, "markers", edges):
                raise ValueError("Timeline.markers does not contain the new " + entity)
            if _one_id(marker, "markerTrack", edges) != track_id:
                raise ValueError(entity + ".markerTrack is not the this-plan MarkerTrack")
            if _one_id(marker, "timeline", edges) != timeline["id"]:
                raise ValueError(entity + ".timeline is not the new Event Timeline")
            props = marker.get("properties") or {}
            if op.type in {ADD_NAMED_MARKER, ADD_LOOP_REGION, ADD_SUSTAIN_POINT, ADD_TRANSITION_MARKER, ADD_TRANSITION_REGION}:
                _same_number(props.get("position") if "position" in props else marker.get("position"),
                             op.data["position_seconds"], entity + " position")
            if op.type in {ADD_NAMED_MARKER, ADD_LOOP_REGION}:
                name = props.get("name") if "name" in props else marker.get("name")
                if name != op.data["name"]:
                    raise ValueError(entity + " name does not match the official factory argument")
            if op.type in {ADD_LOOP_REGION, ADD_TRANSITION_REGION}:
                _same_number(props.get("length") if "length" in props else marker.get("length"),
                             op.data["length_seconds"], entity + " length")
            if op.type == ADD_LOOP_REGION:
                mode, _ = official_loop_mode(op.data.get("loop_mode"))
                expected = REGION_LOOP_MODES["Looping"] if mode is None else mode
                actual = props.get("loopMode") if "loopMode" in props else marker.get("loopMode")
                if actual is not None and actual != expected:
                    raise ValueError("LoopRegion loopMode does not match the official project.regionLoopMode argument")
            if op.type in {ADD_TRANSITION_MARKER, ADD_TRANSITION_REGION}:
                dest_id = created_refs.get(op.data["destination"])
                if not dest_id or _one_id(marker, "destination", edges) != dest_id:
                    raise ValueError(entity + ".destination is not the reviewed NamedMarker or LoopRegion")
                dest = nodes.get(dest_id)
                if not dest or dest.get("entity") not in DESTINATION_ENTITIES:
                    raise ValueError(entity + " destination entity is not NamedMarker or LoopRegion")
        for host, baseline in (hosts or {}).items():
            tracks = {"op:" + op.id for op in ops if op.type == CREATE_MARKER_TRACK and op.data["event"] == host}
            markers = {"op:" + op.id for op in ops if op.data.get("track") in tracks}
            conditions = {"op:" + op.id for op in plan.operations if op.enabled
                          and op.type == "add_parameter_condition" and op.data.get("triggerable") in markers}
            if baseline != _host_digest(graph_for(host), host, [created_refs[r] for r in tracks],
                                        [created_refs[r] for r in markers], [created_refs[r] for r in conditions]):
                raise ValueError("Existing Event content changed outside the authorized marker additions")
        result["passed"] = True
    except Exception as exc:
        result["problems"].append(str(exc))
    return result


def bind_loop_region_event_from_prior_marker_track(op, data, plan, created_refs):
    """Fill data['event'] after substitution for official MarkerTrack.addRegion.

    The official addRegion path requires a this-plan Event id. Plans often
    name only the marker track as op:<id>. This helper reads that original
    track ref, finds the prior create_marker_track, and copies its event
    through created_refs. It does not overwrite an event already present,
    does not invent a refusal, and does not call a backend.
    """
    if data.get("event"):
        return data
    track_ref = (getattr(op, "data", None) or {}).get("track")
    if isinstance(track_ref, str) and track_ref.startswith("op:") and plan is not None:
        for prior in getattr(plan, "operations", []):
            if getattr(prior, "id", None) == track_ref[3:] and getattr(prior, "type", None) == "create_marker_track":
                event_ref = (getattr(prior, "data", None) or {}).get("event")
                if isinstance(event_ref, str):
                    data["event"] = created_refs.get(event_ref, event_ref)
                break
    return data
