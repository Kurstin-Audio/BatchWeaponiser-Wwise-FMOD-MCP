"""Official 2.03.14 Event.addReturnTrack placement on this-plan new Events.

Factory: Event.addReturnTrack(name)
    FMOD Studio User Manual 2.03.14 (2026-05-28), Project.Model.Event.
    The factory names and returns a new event return track.

The returned track provides a destination for signals within its event.
Observed factory behavior and official
Examples metadata persists Event.returnTracks -> ReturnTrack.mixerReturn ->
EventMixerReturn (name on EventMixerReturn). This path requires that observed
pair after the official factory returns. It does not invent project-level
MixerReturn, MixerSend, EffectPreset, or Wwise Aux/Motion containers.

Recovery is official project.deleteObject on the returned ReturnTrack. Child
mixer objects are observed and journaled when present; if deletion of the
track cannot be proved to remove the observed EventMixerReturn, the outcome
stays fail-closed. Live Studio admission stays closed. This is not
route_event_output and not a public-tool expansion.
"""
from __future__ import annotations

from typing import Any

from batchweaponiser.fmod.fmod_plan import is_operation_ref, is_safe_fmod_name
from batchweaponiser.fmod.fmod_project_identity import same_bound_project

RETURN_TRACK_OPERATION = "create_return_track"
RETURN_TRACK_ENTITY = "ReturnTrack"
EVENT_MIXER_RETURN_ENTITY = "EventMixerReturn"
_ALLOWED_FIELDS = frozenset({"event", "name", "declared_targets", "touches_metadata", "touches_disk"})


def validate_return_track_fields(data: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    extra = set(data) - _ALLOWED_FIELDS
    if extra:
        errors.append(
            "create_return_track has unknown fields; MixerSend, project MixerReturn, "
            "effect chains, outputs and invented addReturnTrack arguments are not accepted: "
            + ", ".join(sorted(map(str, extra)))
        )
    event = data.get("event")
    if not isinstance(event, str) or not is_operation_ref(event):
        errors.append("event must be an exact prior create_event operation, not an existing object")
    name = data.get("name")
    if not is_safe_fmod_name(name):
        errors.append("name must be 1-128 characters without slashes or control characters")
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
            raise ValueError("return track relationship " + name + " has an unreadable destination")
    return ids


def _one_id(node: dict[str, Any], name: str, edges: list[dict[str, Any]] | None = None) -> str | None:
    values = _destination_ids(node, name, edges)
    return values[0] if len(values) == 1 else None


def verify_return_track_readback(adapter, plan, created_refs, operation_results, identity):
    """Confirm official addReturnTrack produced ReturnTrack plus EventMixerReturn."""
    result = {"passed": False, "problems": []}
    try:
        ops = [op for op in plan.operations if op.enabled and op.type == RETURN_TRACK_OPERATION]
        if not ops:
            result["passed"] = True
            return result
        from batchweaponiser.fmod.fmod_container_graph import read_bounded_container_graph
        for op in ops:
            event_ref = op.data["event"]
            event_id = created_refs.get(event_ref)
            track_id = created_refs.get("op:" + op.id)
            expected_name = op.data["name"]
            row = next((item for item in operation_results if item.get("id") == op.id), None)
            if not event_id or not track_id:
                raise ValueError("return track creation refs are missing")
            if not isinstance(row, dict) or not isinstance(row.get("details"), dict):
                raise ValueError("return track receipt is missing")
            details = row["details"]
            if details.get("id") != track_id or details.get("entity") != RETURN_TRACK_ENTITY or details.get("isValid") is not True:
                raise ValueError("return track receipt does not match the official addReturnTrack ManagedObject")
            graph = read_bounded_container_graph(adapter, event_id, identity, reads=2)
            nodes = dict(graph["node_by_id"])
            edges = graph["edges"]
            event = nodes.get(event_id)
            track = nodes.get(track_id)
            if not event or event.get("entity") != "Event":
                raise ValueError("return track Event is missing from the graph")
            if not track or track.get("entity") != RETURN_TRACK_ENTITY or track.get("isValid") is False:
                raise ValueError("created ReturnTrack is missing, invalid, or has the wrong entity")
            members = _destination_ids(event, "returnTracks", edges)
            if track_id not in members:
                raise ValueError("Event.returnTracks does not contain the new ReturnTrack")
            mixer_id = _one_id(track, "mixerReturn", edges)
            mixer = nodes.get(mixer_id) if mixer_id else None
            if not mixer or mixer.get("entity") != EVENT_MIXER_RETURN_ENTITY or mixer.get("isValid") is False:
                raise ValueError("official addReturnTrack result is missing a valid EventMixerReturn via mixerReturn")
            mixer_name = (mixer.get("properties") or {}).get("name")
            if mixer_name != expected_name:
                raise ValueError("EventMixerReturn name does not match the official addReturnTrack argument")
        result["passed"] = True
    except Exception as exc:
        result["problems"].append(str(exc))
    return result
