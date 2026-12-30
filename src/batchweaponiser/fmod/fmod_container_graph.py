"""Classified Event container graph for close verification.

Path-preservation inventory follows every declared relationship, including
Event.mixerInput.output / the Event.output alias into the project MixerMaster
at bus:/. That walk serializes sibling Events, mixer effect chains, Workspace
objects and the rest of the project, then fails with a serialized graph budget
error. Close verification must not use that reader, must not raise the budget
to hide the walk, and must not drop rollback proof.

Edge classes used by the bounded Event graph reader (readEventGraph) and by
the Python projection of a declared-relationship inventory:

Ownership — follow the destination and review its owned contents:
  Event.timeline, parameters, groupTracks, returnTracks, masterTrack, modules,
  modulators, automators, automationCurves, automationPoints, actionSheets,
  parameterConditions, conditions, sounds, playPercentages, markerTracks,
  markers; MultiSound.sounds / playPercentages; SoundScatterer.sound;
  MarkerTrack.markers; Timeline.markers / modules; Transition*.destination;
  NamedMarker.markerTrack / NamedMarker.timeline (placement inside the Event);
  Sound.fadeInCurve / fadeOutCurve created by official setFadeInCurve /
  setFadeOutCurve; FadeCurve.startPoint / endPoint / automationPoints.

Reference — record the destination as a leaf; do not traverse its contents:
  EventSound.event, CommandSound.commandTarget, *.parameter, *.audioTrack,
  *.preset, *.audioFile, Event.banks, Event.folder, Event.references,
  *Sound.triggerConditions (SingleSound and EventSound can include a
  ParameterCondition with its GameParameter; other subtypes are not a qualified
  writable condition graph and must fail close),
  ADSRModulator.objectBeingModulated, GroupTrack.event, Timeline.event,
  GroupTrack.mixerGroup <-> EventMixerGroup.groupTrack (name evidence only;
  effectChain/panner are not claimed traversed), ReturnTrack.mixerReturn
  (EventMixerReturn name evidence only), owner / scattererOwner /
  playPercentage placement links.

Cross-edge boundary — record identity, never enqueue the destination's
relationships:
  Event.output (authoring path: Event.mixerInput.output) -> project
  MixerMaster (path bus:/). The MixerMaster node is a boundary leaf: no
  outgoing edges, no other Events' mixer inputs.

Boundary leaf entities: MixerMaster, AudioFile, Bank, EventFolder,
MasterEventFolder, MixerGroup, and Event/Snapshot nodes reached only as
EventSound.event references.

Official Event factory side effects on a this-plan new Event (not plan
property, must be observed; never treated as created by later track ops):
  - exactly one MasterTrack via Event.masterTrack
  - exactly one official default MarkerTrack with no markers, in addition
    to any planned MarkerTracks from create_marker_track
  - Event.output to a live MixerMaster whose path is bus:/
  The factory does not create a default ReturnTrack or GroupTrack.

This module never invents SDK APIs and does not grant deletion.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from batchweaponiser.fmod.fmod_path_preservation import GUID
from batchweaponiser.fmod.fmod_project_identity import same_bound_project

OWNERSHIP_FIELDS = frozenset({
    "timeline", "parameters", "groupTracks", "returnTracks", "masterTrack",
    "modules", "modulators", "automators", "automationCurves", "automationPoints",
    "actionSheets", "parameterConditions", "conditions", "sounds",
    "playPercentages", "markerTracks", "markers", "markerTrack", "destination", "sound",
    "fadeInCurve", "fadeOutCurve", "startPoint", "endPoint",
})
REFERENCE_FIELDS = frozenset({
    "parameter", "audioTrack", "preset", "audioFile", "banks",
    "objectBeingModulated", "references", "folder", "event", "commandTarget",
    "mixerGroup", "groupTrack", "mixerReturn", "owner", "scattererOwner",
    "playPercentage", "triggerConditions",
})
CROSS_FIELDS = frozenset({"output"})
BOUNDARY_LEAF_ENTITIES = frozenset({
    "MixerMaster", "AudioFile", "Bank", "EventFolder", "MasterEventFolder",
    "MixerGroup",
})
PROJECT_WIDE_ENTITIES = frozenset({
    "Workspace", "WorkspaceChangelist", "Locale", "Platform", "Mixer",
    "MasterAssetFolder", "MasterBankFolder", "MasterEffectPresetFolder",
    "MasterParameterPresetFolder", "MasterSandboxFolder", "MasterTagFolder",
    "ProfilerSessionFolder",
})
FIELD_CLASS = {field: "ownership" for field in OWNERSHIP_FIELDS}
FIELD_CLASS.update({field: "reference" for field in REFERENCE_FIELDS})
FIELD_CLASS.update({field: "cross" for field in CROSS_FIELDS})

_LIVE_BACKEND = ("batchweaponiser.fmod.fmod_adapter", "FmodBackendAdapter")


def classify_field(field: str, entity: str | None = None) -> str | None:
    if field == "sound":
        return "ownership" if entity == "SoundScatterer" else "reference"
    return FIELD_CLASS.get(field)


def destinations_from_edges(edges: list[dict[str, Any]], source: str, field: str) -> list[str]:
    return [edge["target"] for edge in edges
            if edge.get("source") == source and edge.get("relationship") == field]


def destinations_from_node(node: dict[str, Any], field: str, *, edges: list[dict[str, Any]] | None = None) -> list[str]:
    relations = node.get("relationships")
    if isinstance(relations, dict) and field in relations:
        rel = relations[field]
        if not isinstance(rel, dict) or rel.get("cardinality") not in {"ToOne", "ToMany"}:
            raise ValueError("container relationship cardinality differs: " + field)
        values = rel.get("destinations")
        if not isinstance(values, list):
            raise ValueError("container relationship destinations are unreadable: " + field)
        result = []
        for item in values:
            if item is None:
                continue
            if type(item) is not str or not GUID.fullmatch(item):
                raise ValueError("container relationship has a non-GUID destination: " + field)
            result.append(item)
        return result
    if edges is not None:
        return destinations_from_edges(edges, str(node.get("id") or ""), field)
    return []


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _node_identity(row: dict[str, Any]) -> dict[str, Any]:
    properties = dict(row.get("properties") or {})
    name = row.get("name")
    if name is None:
        name = properties.get("name")
    return {
        "id": row.get("id"),
        "entity": row.get("entity"),
        "path": row.get("path"),
        "name": name,
        "properties": properties,
        "playlist_sound_ids": row.get("playlist_sound_ids"),
        "start": row.get("start", properties.get("start")),
        "length": row.get("length", properties.get("length")),
    }


def event_graph_from_declared_nodes(raw: dict[str, Any], *, expected_root: str) -> dict[str, Any]:
    """Project a declared-relationship inventory onto the container boundary.

    Boundary leaves are retained as identities. Their outgoing relationships
    are not followed and are not copied into the classified edge list.
    """
    problems: list[str] = []
    if type(raw) is not dict:
        raise ValueError("container graph inventory is unreadable")
    if raw.get("truncated") is True:
        raise ValueError("container graph read is incomplete or changed")
    if raw.get("problems"):
        raise ValueError("container graph read is incomplete or changed")
    nodes_in = raw.get("nodes") or []
    if not isinstance(nodes_in, list) or not nodes_in:
        raise ValueError("container graph inventory has no nodes")
    by_id: dict[str, dict[str, Any]] = {}
    for row in nodes_in:
        if type(row) is not dict or type(row.get("id")) is not str or not GUID.fullmatch(row["id"]):
            raise ValueError("container graph inventory has an invalid node identity")
        if row["id"] in by_id:
            raise ValueError("container graph inventory has duplicate IDs")
        by_id[row["id"]] = row
    root_id = expected_root
    if root_id not in by_id:
        matches = [row for row in nodes_in if row.get("path") == expected_root or row.get("id") == expected_root]
        if len(matches) != 1:
            raise ValueError("container graph root does not match the requested Event")
        root_id = matches[0]["id"]
    root = by_id[root_id]
    if root.get("entity") not in {"Event", "Snapshot"}:
        raise ValueError("container graph root is not an Event")

    owned: dict[str, dict[str, Any]] = {root_id: root}
    leaves: dict[str, dict[str, Any]] = {}
    edges: list[dict[str, Any]] = []
    pending = [root_id]

    def include_leaf(identifier: str) -> None:
        if identifier in owned or identifier in leaves:
            return
        node = by_id.get(identifier)
        if node is None:
            raise ValueError("container relationship has a missing destination")
        leaves[identifier] = node

    def enqueue_owned(identifier: str) -> None:
        if identifier in owned:
            return
        node = by_id.get(identifier)
        if node is None:
            raise ValueError("container relationship has a missing destination")
        if node.get("entity") in BOUNDARY_LEAF_ENTITIES or node.get("entity") in PROJECT_WIDE_ENTITIES:
            leaves[identifier] = node
            return
        owned[identifier] = node
        pending.append(identifier)

    while pending:
        current_id = pending.pop(0)
        current = owned[current_id]
        relations = current.get("relationships") or {}
        if not isinstance(relations, dict):
            raise ValueError("container graph relationships are unreadable")
        entity = current.get("entity")
        # Synthesize Event.output from mixerInput.output without walking MixerInput.
        if entity == "Event" and "output" not in relations:
            mixer_input_rel = relations.get("mixerInput")
            if isinstance(mixer_input_rel, dict):
                mixer_ids = [item for item in (mixer_input_rel.get("destinations") or []) if item]
                if len(mixer_ids) == 1 and mixer_ids[0] in by_id:
                    output_rel = (by_id[mixer_ids[0]].get("relationships") or {}).get("output")
                    if isinstance(output_rel, dict):
                        for dest in output_rel.get("destinations") or []:
                            if dest:
                                edges.append({"source": current_id, "relationship": "output",
                                              "target": dest, "edge_class": "cross"})
                                include_leaf(dest)
        for field, rel in relations.items():
            if field in {"mixer", "mixerInput"}:
                continue
            kind = classify_field(field, entity)
            if kind is None:
                continue
            if not isinstance(rel, dict):
                raise ValueError("unreadable container relationship: " + field)
            dests = [item for item in (rel.get("destinations") or []) if item]
            for dest in dests:
                if type(dest) is not str or not GUID.fullmatch(dest):
                    raise ValueError("container relationship has a non-GUID destination: " + field)
                edges.append({"source": current_id, "relationship": field, "target": dest, "edge_class": kind})
                if kind == "ownership" and (by_id.get(dest) or {}).get("entity") not in BOUNDARY_LEAF_ENTITIES:
                    enqueue_owned(dest)
                else:
                    include_leaf(dest)

    # Reference/cross leaves keep classified edges whose destinations are already
    # in the reviewed set (EventMixerGroup.groupTrack reciprocity). Outgoing
    # project edges such as MixerMaster.input are not copied and not followed.
    for leaf_id, leaf in list(leaves.items()):
        relations = leaf.get("relationships") or {}
        if not isinstance(relations, dict):
            continue
        for field, rel in relations.items():
            kind = classify_field(field, leaf.get("entity"))
            if kind is None or not isinstance(rel, dict):
                continue
            for dest in [item for item in (rel.get("destinations") or []) if item]:
                if dest in owned or dest in leaves:
                    edges.append({"source": leaf_id, "relationship": field, "target": dest, "edge_class": kind})

    included = dict(owned)
    included.update(leaves)
    contracts = {}
    ordered = {}
    for identifier, row in included.items():
        relations = row.get("relationships") or {}
        if not isinstance(relations, dict):
            continue
        for field, rel in relations.items():
            if classify_field(field, row.get("entity")) is None or not isinstance(rel, dict):
                continue
            dests = [item for item in (rel.get("destinations") or []) if item]
            contracts[(identifier, field)] = {
                "cardinality": rel.get("cardinality"),
                "ordered": bool(rel.get("ordered")),
            }
            ordered[(identifier, field)] = dests
    # Event.output synthesized from mixerInput.output has no native Event.output contract.
    for edge in edges:
        key = (edge["source"], edge["relationship"])
        if key not in contracts:
            contracts[key] = {"cardinality": "ToOne" if edge["relationship"] in CROSS_FIELDS | {"mixerGroup", "mixerReturn", "groupTrack", "event"} else "ToMany",
                              "ordered": False}
            ordered.setdefault(key, [edge["target"]])
        elif edge["target"] not in ordered[key]:
            ordered[key].append(edge["target"])

    nodes = [_node_identity(owned[i] if i in owned else leaves[i]) for i in set(owned) | set(leaves)]
    # Preserve first-seen authoring order; sorted edges remain only for hashing.
    unique = []
    seen = set()
    for e in edges:
        key = (e["source"], e["relationship"], e["target"])
        if key in seen:
            continue
        seen.add(key)
        unique.append({"source": e["source"], "relationship": e["relationship"], "target": e["target"]})
    clean_edges = unique
    nodes.sort(key=lambda row: (str(row.get("entity") or ""), str(row.get("path") or ""), str(row["id"])))
    graph = {
        "event": {"id": root["id"], "path": root.get("path"),
                  "maxVoices": (root.get("properties") or {}).get("maxVoices")},
        "nodes": nodes, "edges": clean_edges, "graph_version": 2,
    }
    try:
        digest = hashlib.sha256(_canonical(graph).encode("utf-8")).hexdigest()
        complete = True
    except (TypeError, ValueError):
        digest = None
        complete = False
        problems.append("Event graph content is not finite JSON evidence")
    result = {
        "found": True, "ref": root_id, "event": graph["event"], "nodes": nodes,
        "edges": clean_edges, "edge_classes": {e["relationship"]: e["edge_class"] for e in edges},
        "complete": complete and not problems, "truncated": False, "graph_version": 2,
        "problems": problems, "graph_sha256": digest if complete and not problems else None,
        "coverage": "classified-ownership-reference-and-cross-edges",
        "path_preservation_reachability": False,
        "project_path": raw.get("project_path") or raw.get("project_file"),
        "project_file": raw.get("project_file") or raw.get("project_path"),
        "workspace_id": raw.get("workspace_id"),
        "observed_stable": complete and not problems,
        "relationship_contracts": {"%s:%s" % (sid, field): value for (sid, field), value in contracts.items()},
        "ordered_relationships": {"%s:%s" % (sid, field): value for (sid, field), value in ordered.items()},
    }
    boundary_problems = classify_boundary_problems(result, root_id)
    if boundary_problems:
        result["problems"] = sorted(set(result["problems"]) | set(boundary_problems))
        result["complete"] = False
        result["graph_sha256"] = None
        result["observed_stable"] = False
    return result


def classify_boundary_problems(graph: dict[str, Any], root_id: str) -> list[str]:
    problems: list[str] = []
    nodes = {row["id"]: row for row in graph.get("nodes") or [] if type(row) is dict and type(row.get("id")) is str}
    edges = list(graph.get("edges") or [])
    incoming: dict[str, list[dict[str, Any]]] = {identifier: [] for identifier in nodes}
    outgoing: dict[str, list[dict[str, Any]]] = {identifier: [] for identifier in nodes}
    for edge in edges:
        if type(edge) is not dict:
            problems.append("Event graph edge evidence is missing or unreadable")
            continue
        if edge.get("source") not in nodes or edge.get("target") not in nodes:
            problems.append("Event graph contains dangling edge identities")
            continue
        outgoing[edge["source"]].append(edge)
        incoming[edge["target"]].append(edge)
        if classify_field(str(edge.get("relationship") or "")) is None:
            problems.append("unclassified container relationship: " + str(edge.get("relationship")))
    for row in nodes.values():
        entity = row.get("entity")
        if entity in PROJECT_WIDE_ENTITIES:
            problems.append("container graph crossed the project boundary via " + str(entity))
        if entity == "MixerMaster":
            if row.get("path") not in (None, "bus:/"):
                problems.append("project MixerMaster path is not bus:/")
            if outgoing.get(row["id"]):
                problems.append("project MixerMaster outgoing edges cross the Event boundary")
    foreign_events = []
    for row in nodes.values():
        if row.get("entity") not in {"Event", "Snapshot"} or row["id"] == root_id:
            continue
        links = incoming.get(row["id"]) or []
        allowed = links and all(
            edge.get("relationship") in {"event", "references"}
            and nodes.get(edge["source"], {}).get("entity") in {"EventSound", "Event", "Snapshot"}
            for edge in links)
        if not allowed:
            foreign_events.append(row["id"])
    if foreign_events:
        problems.append("container graph includes Events reached by crossing a reference or mixer boundary")
    return problems


def inspect_is_live_backend(adapter: Any) -> bool:
    cls = type(adapter)
    return (getattr(cls, "__module__", ""), getattr(cls, "__name__", "")) == _LIVE_BACKEND


def _call_reader(reader: Any, event_id: str) -> Any:
    try:
        return reader(event_id, max_nodes=10000)
    except TypeError:
        try:
            return reader(event_id)
        except TypeError:
            return reader(ref=event_id)


def _same_graph(first: dict[str, Any], second: dict[str, Any]) -> bool:
    if first.get("graph_sha256") and first.get("graph_sha256") == second.get("graph_sha256"):
        return True
    keys = ("nodes", "edges", "event", "complete", "truncated")
    return _canonical({k: first.get(k) for k in keys}) == _canonical({k: second.get(k) for k in keys})


def attach_event_graph_index(graph: dict[str, Any]) -> dict[str, Any]:
    result = dict(graph)
    result["node_by_id"] = {row["id"]: row for row in graph.get("nodes") or []
                            if type(row) is dict and type(row.get("id")) is str}
    return result


def read_bounded_container_graph(adapter: Any, event_id: str, identity: dict[str, Any] | None = None,
                                 *, reads: int = 2, check_identity: bool = True) -> dict[str, Any]:
    """Read one Event using the bounded classified graph, never path preservation.

    Live FmodBackendAdapter always has inspect_event_graph /
    inspect_container_graph and must not fall back to inspect_event_playlists.
    Test doubles that only stub the playlist reader are projected onto the
    same ownership / reference / cross boundary, and a truncated inventory
    is still a failure.
    """
    if reads < 1 or reads > 2:
        raise ValueError("container graph reads must be 1 or 2")
    live = inspect_is_live_backend(adapter)
    reader = getattr(adapter, "inspect_container_graph", None)
    source = "inspect_container_graph"
    if not callable(reader):
        reader = getattr(adapter, "inspect_event_graph", None)
        source = "inspect_event_graph"
    projected = False
    if not callable(reader):
        if live or hasattr(adapter, "_read_graph_payload"):
            raise ValueError(
                "container close verification requires the bounded Event graph reader, "
                "not path-preservation reachability"
            )
        playlists = getattr(adapter, "inspect_event_playlists", None)
        if not callable(playlists):
            raise ValueError("container close verification requires the bounded Event graph reader")
        source = "projected-inspect_event_playlists"
        projected = True

        def reader(ref, *, max_nodes=10000):  # noqa: ARG001
            obs = _call_reader(playlists, ref)
            if not isinstance(obs, dict):
                raise ValueError("container graph read is incomplete or changed")
            if obs.get("truncated") is True or obs.get("complete") is False or obs.get("observed_stable") is False:
                raise ValueError("container graph read is incomplete or changed")
            raw = obs.get("graph") if isinstance(obs.get("graph"), dict) and "nodes" in obs["graph"] else obs
            if raw.get("truncated") is True or (raw.get("problems") or []):
                raise ValueError("container graph read is incomplete or changed")
            root = event_id if GUID.fullmatch(str(event_id)) else ref
            graph = event_graph_from_declared_nodes(raw, expected_root=root)
            for key in ("project_path", "project_file", "workspace_id"):
                if not graph.get(key):
                    graph[key] = obs.get(key) or raw.get(key)
            graph["source_observation"] = obs
            return graph

    observations = [_call_reader(reader, event_id)]
    if reads == 2:
        observations.append(_call_reader(reader, event_id))
    first, last = observations[0], observations[-1]
    if not isinstance(first, dict) or not isinstance(last, dict):
        raise ValueError("container graph read is incomplete or changed")
    if first.get("found") is False or last.get("found") is False:
        raise ValueError("container graph read is incomplete or changed")
    if (first.get("complete") is not True or last.get("complete") is not True
            or first.get("truncated") is True or last.get("truncated") is True
            or first.get("problems") or last.get("problems")):
        raise ValueError("container graph read is incomplete or changed")
    if not _same_graph(first, last):
        raise ValueError("container graph read is incomplete or changed")
    graph = attach_event_graph_index(last)
    graph["reader"] = source
    graph["path_preservation_reachability"] = False
    graph["projected_from_playlists"] = projected
    graph["observed_stable"] = True
    check = getattr(adapter, "check_connection", None)
    if callable(check):
        info = check()
        project_path = getattr(info, "project_path", None)
        if project_path is None and isinstance(info, dict):
            project_path = info.get("project_path")
        details = getattr(info, "details", None)
        if details is None and isinstance(info, dict):
            details = info.get("details")
        workspace = (details or {}).get("workspace_id") if isinstance(details, dict) else None
        if project_path:
            graph.setdefault("project_path", project_path)
            graph.setdefault("project_file", project_path)
        if workspace:
            graph.setdefault("workspace_id", workspace)
    path = graph.get("project_path") or graph.get("project_file")
    workspace_id = graph.get("workspace_id")
    if check_identity and identity is not None and (path or workspace_id):
        if not same_bound_project(path, workspace_id, identity):
            raise ValueError("container graph hash, identity or completeness disagrees")
    boundary = classify_boundary_problems(graph, (graph.get("event") or {}).get("id") or event_id)
    if boundary:
        raise ValueError(boundary[0])
    return graph


def planned_event_refs(plan) -> set[str]:
    refs: set[str] = set()
    for op in plan.operations:
        if not op.enabled:
            continue
        data = op.data or {}
        if op.type in {
            "create_timeline_track", "create_group_track", "create_return_track",
            "create_marker_track", "add_single_instrument", "attach_parameter_preset",
            "add_parameter_single_instrument", "add_timeline_event_instrument",
            "add_timeline_multi_instrument", "add_timeline_programmer_sound",
            "add_named_marker", "add_loop_region", "add_sustain_point",
            "add_transition_marker", "add_transition_region",
            "add_automation_track", "add_automator", "add_automation_curve",
            "add_modulator",
            "add_parameter_condition",
        }:
            if data.get("event"):
                refs.add(data["event"])
        if op.type == "add_timeline_event_instrument" and data.get("target_event"):
            refs.add(data["target_event"])
    return refs


def this_plan_created_events(plan) -> set[str]:
    return {"op:" + op.id for op in plan.operations if op.enabled and op.type == "create_event"}


def require_official_event_factory_side_effects(graph: dict[str, Any], root_id: str,
                                                planned_marker_ids: set[str]) -> dict[str, Any]:
    """Prove official new-Event defaults without claiming them as plan property."""
    nodes = graph["node_by_id"] if "node_by_id" in graph else {row["id"]: row for row in graph["nodes"]}
    edges = graph["edges"]
    event = nodes[root_id]
    master = destinations_from_node(event, "masterTrack", edges=edges)
    if len(master) != 1 or nodes.get(master[0], {}).get("entity") != "MasterTrack":
        raise ValueError("this-plan new Event is missing its official default MasterTrack")
    marker_ids = destinations_from_node(event, "markerTracks", edges=edges)
    unplanned = [identifier for identifier in marker_ids if identifier not in planned_marker_ids]
    if len(unplanned) != 1:
        raise ValueError("this-plan new Event must keep exactly one official default MarkerTrack")
    default_id = unplanned[0]
    default = nodes.get(default_id)
    if not default or default.get("entity") != "MarkerTrack":
        raise ValueError("official default MarkerTrack is missing or has the wrong entity")
    if destinations_from_node(default, "markers", edges=edges):
        raise ValueError("official default MarkerTrack is not empty")
    outputs = destinations_from_node(event, "output", edges=edges)
    if len(outputs) != 1:
        raise ValueError("this-plan new Event is missing its Event.output cross-edge to MixerMaster")
    output = nodes.get(outputs[0])
    if not output or output.get("entity") != "MixerMaster" or output.get("path") != "bus:/":
        raise ValueError("Event.output must be the project MixerMaster at bus:/")
    if destinations_from_edges(edges, outputs[0], "input") or destinations_from_edges(edges, outputs[0], "mixer"):
        raise ValueError("project MixerMaster outgoing edges cross the Event boundary")
    return {
        "master_track": master[0],
        "default_marker_tracks": [default_id],
        "output": {"id": outputs[0], "entity": "MixerMaster", "path": "bus:/", "edge_class": "cross"},
    }
