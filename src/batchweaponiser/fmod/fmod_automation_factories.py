"""Official 2.03.14 automation factories on this-plan new Events.

The FMOD Studio 2.03.14 scripting reference describes three factories.
The audio track owns the automation track, the automatable object owns the
automator, and the automator owns the curve. This implementation only uses
string property names.

  This batch originally bound only the same this-plan Event's Timeline.
  A GameParameter axis is accepted as an official ParameterPreset path
  (parameter:/) whose GameParameter is passed to addAutomationCurve, as in
  the official example automator.addAutomationCurve(rpmParameter.parameter).
  Public Apply for that axis stays closed until entity-level recovery is
  live-proved together with addAutomationPoint.

addAutomationPoint is implemented in fmod_automation_points.py as a
separate operation on the official GameParameter + bus-volume subset.

Out of scope, and refused when present as fields or operation types:

- Invented Timeline ranges (caller-declared length or GameParameter-style
  min/max used as a substitute for official parameters-reference 23.1).
  Official Timeline addAutomationPoint lives in fmod_automation_points.py
  and recomputes the official extent from Timeline.modules and Timeline.markers.
- FadeCurve, fadeInCurve, fadeOutCurve, and any fade write/delete path.
- Invented automatable property enumerations beyond the official examples
  volume, pitch, and gain, each only on the official example owner kind.
- Pretending recovery via an empty AutomationCurve or parent Event cascade.

Observed official / live relationship names used for fixture readback
(not invented membership): AutomatableObject.automators -> Automator,
Automator.automationCurves -> AutomationCurve, and MasterTrack.automationTracks
-> AutomationTrack (live-observed 2026-11-21 Asia/Shanghai on official 2.03.14).

Recovery: AUTOMATION_FACTORY_RECOVERY_PROVED stays False as a global flag.
Official project.deleteObject of AutomationTrack, Automator, and
AutomationCurve was live-proved only on the this-plan Event master
mixer_group volume and this-plan Timeline curve surfaces. Public Apply may
admit those proved surfaces through an official evaluate executor and
entity-level abort registration. Event cascade or an empty curve is not a
recovery proof. GainEffect, Sound, GameParameter axes, addAutomationPoint,
and fade objects stay refused. LIVE_STUDIO_ADMISSION_OPEN stays closed.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any

from batchweaponiser.fmod.fmod_apply_refused import FmodApplyRefused
from batchweaponiser.fmod.fmod_plan import is_operation_ref

ADD_AUTOMATION_TRACK_OPERATION = "add_automation_track"
ADD_AUTOMATOR_OPERATION = "add_automator"
ADD_AUTOMATION_CURVE_OPERATION = "add_automation_curve"
AUTOMATION_FACTORY_OPERATIONS = frozenset({
    ADD_AUTOMATION_TRACK_OPERATION,
    ADD_AUTOMATOR_OPERATION,
    ADD_AUTOMATION_CURVE_OPERATION,
})
AUTOMATION_TRACK_ENTITY = "AutomationTrack"
AUTOMATOR_ENTITY = "Automator"
AUTOMATION_CURVE_ENTITY = "AutomationCurve"
AUTOMATION_POINT_ENTITY = "AutomationPoint"
AUTOMATION_FACTORY_ENTITIES = frozenset({
    AUTOMATION_TRACK_ENTITY, AUTOMATOR_ENTITY, AUTOMATION_CURVE_ENTITY,
})
# AutomationPoint is not a factory entity, but shares the same official
# entity-level project.deleteObject recovery path after the 2026-11-21 proof.
AUTOMATION_RECOVERY_ENTITIES = AUTOMATION_FACTORY_ENTITIES | {AUTOMATION_POINT_ENTITY}

# Official example property names only. Not an exhaustive automatable list.
OFFICIAL_EXAMPLE_PROPERTY_NAMES = frozenset({"volume", "pitch", "gain"})
MIXER_GROUP_PROPERTIES = frozenset({"volume"})
# EventMixerMaster only (event.masterTrack.mixerGroup / event.mixer.masterBus).
# Official Examples Explosion comments this object's pitch as
# "the pitch property of the event macros". Group-track buses stay volume-only.
MASTER_MIXER_GROUP_PROPERTIES = frozenset({"volume", "pitch"})
SOUND_PROPERTIES = frozenset({"volume", "pitch"})
GAIN_EFFECT_PROPERTIES = frozenset({"gain"})
TRACK_MASTER = "master"
AUTOMATABLE_MIXER_GROUP = "mixer_group"
PARAMETER_TIMELINE = "timeline"
GAIN_EFFECT_TYPE = "GainEffect"

THIS_PLAN_SOUND_OPERATIONS = frozenset({
    "add_single_instrument",
    "add_timeline_multi_instrument",
    "add_timeline_programmer_sound",
    "add_timeline_event_instrument",
    "add_playlist_single_sound",
    "add_parameter_single_instrument",
})
THIS_PLAN_TRACK_OPERATIONS = frozenset({
    "create_timeline_track",
    "create_group_track",
})
# addAutomationTrack requires the Sound to be of that AudioTrack. Only
# this-plan sounds that name the same track are a provable ownership subset.
THIS_PLAN_TRACK_OWNED_SOUND_OPERATIONS = frozenset({
    "add_timeline_multi_instrument",
    "add_timeline_programmer_sound",
    "add_timeline_event_instrument",
})

MAX_AUTOMATION_FACTORY_OPERATIONS_PER_EVENT = 8
MAX_AUTOMATION_FACTORY_OPERATIONS_PER_PLAN = 16

# Global flag stays False: unproved official-example surfaces must not be
# admitted by flipping one constant. Scoped surfaces are listed below.
AUTOMATION_FACTORY_RECOVERY_PROVED = False
AUTOMATION_FACTORY_PROVED_SURFACE_MASTER_MIXER_GROUP_VOLUME = "master_mixer_group_volume"
AUTOMATION_FACTORY_PROVED_SURFACE_MASTER_MIXER_GROUP_PITCH = "master_mixer_group_pitch"
MASTER_MIXER_GROUP_FACTORY_SURFACES = frozenset({
    AUTOMATION_FACTORY_PROVED_SURFACE_MASTER_MIXER_GROUP_VOLUME,
    AUTOMATION_FACTORY_PROVED_SURFACE_MASTER_MIXER_GROUP_PITCH,
})
AUTOMATION_FACTORY_PROVED_SURFACE_TIMELINE_CURVE = "this_plan_event_timeline"
AUTOMATION_FACTORY_PROVED_SURFACE_GAMEPARAMETER_CURVE = (
    "master_mixer_group_volume_gameparameter_curve"
)

_META_FIELDS = frozenset({"declared_targets", "touches_metadata", "touches_disk"})
_TRACK_FIELDS = frozenset({"event", "track", "automatable", "property_name"})
_AUTOMATOR_FIELDS = frozenset({"event", "automatable", "property_name", "track"})
_CURVE_FIELDS = frozenset({"event", "automator", "parameter"})
_FADE_TOKENS = (
    "fade", "fadein", "fadeout", "fadeincurve", "fadeoutcurve", "fadecurve",
)
_FORBIDDEN_POINT_FIELDS = frozenset({
    "position", "value", "points", "min", "max", "range", "start", "end",
    "position_seconds", "automation_point", "add_automation_point",
})


def automation_factory_recovery_proved() -> bool:
    return AUTOMATION_FACTORY_RECOVERY_PROVED is True


def has_automation_factory_operation(plan: Any) -> bool:
    return any(
        getattr(op, "enabled", True) and getattr(op, "type", None) in AUTOMATION_FACTORY_OPERATIONS
        for op in getattr(plan, "operations", [])
    )


def automation_factory_public_apply_refusal(*, loaded_bridge_sha256: Any = None) -> str:
    del loaded_bridge_sha256
    return (
        "Official automation factory public apply is refused before any write: "
        "project.deleteObject recovery is not proved for this automation factory "
        "surface. An empty AutomationCurve or parent Event cascade is not a "
        "recovery proof. Live admission stays closed for unproved surfaces; "
        "addAutomationPoint, fade objects, and invented automatable properties "
        "are not accepted."
    )


def official_add_automation_track_call(track_expr: str, automatable_expr: str, property_name: str) -> str:
    """Official AudioTrack.addAutomationTrack call text; not executed live."""
    _require_safe_identifier(track_expr, "track expression")
    _require_safe_identifier(automatable_expr, "automatable expression")
    if property_name not in OFFICIAL_EXAMPLE_PROPERTY_NAMES:
        raise ValueError("property_name is outside the official example subset")
    return f'{track_expr}.addAutomationTrack({automatable_expr}, "{property_name}")'


def official_add_automator_call(owner_expr: str, property_name: str) -> str:
    """Official AutomatableObject.addAutomator string-form call text; not executed live."""
    _require_safe_identifier(owner_expr, "owner expression")
    if property_name not in OFFICIAL_EXAMPLE_PROPERTY_NAMES:
        raise ValueError("property_name is outside the official example subset")
    return f'{owner_expr}.addAutomator("{property_name}")'


def official_add_automation_curve_call(automator_expr: str, parameter_expr: str) -> str:
    """Official Automator.addAutomationCurve call text; not executed live."""
    _require_safe_identifier(automator_expr, "automator expression")
    _require_safe_identifier(parameter_expr, "parameter expression")
    return f"{automator_expr}.addAutomationCurve({parameter_expr})"


def official_example_calls() -> dict[str, str]:
    """Exact official-manual example call texts used as the provable subset."""
    return {
        "master_volume_automation_track": official_add_automation_track_call(
            "masterTrack", "masterTrack.mixerGroup", "volume"),
        "gain_effect_automation_track": official_add_automation_track_call(
            "masterTrack", "gainEffect", "gain"),
        "sound_volume_automator": official_add_automator_call("sound", "volume"),
        "sound_pitch_automator": official_add_automator_call("sound", "pitch"),
        "mixer_group_volume_automator": official_add_automator_call("mixerGroup", "volume"),
        "gain_effect_automator": official_add_automator_call("gainEffect", "gain"),
        "timeline_automation_curve": official_add_automation_curve_call(
            "automator", "event.timeline"),
    }


def validate_automation_factory_fields(op_type: str, data: dict[str, Any], prior_refs: set[str] | None = None) -> list[str]:
    if op_type == ADD_AUTOMATION_TRACK_OPERATION:
        allowed = _TRACK_FIELDS
    elif op_type == ADD_AUTOMATOR_OPERATION:
        allowed = _AUTOMATOR_FIELDS
    elif op_type == ADD_AUTOMATION_CURVE_OPERATION:
        allowed = _CURVE_FIELDS
    else:
        return ["unsupported automation factory operation: " + str(op_type)]
    errors: list[str] = []
    prior = prior_refs if prior_refs is not None else set()
    extra = set(data) - allowed - _META_FIELDS
    if extra:
        errors.append(
            op_type + " has unknown fields; addAutomationPoint, fade, ranges, "
            "and invented factory arguments are not accepted: "
            + ", ".join(sorted(map(str, extra)))
        )
    if extra & _FORBIDDEN_POINT_FIELDS or "add_automation_point" in extra:
        errors.append(op_type + " must not carry addAutomationPoint or range fields")
    for key in data:
        if _looks_like_fade(key) or _looks_like_fade(data.get(key)):
            errors.append(op_type + " must not touch fade objects or fade fields")
            break
    event = data.get("event")
    if not isinstance(event, str) or not is_operation_ref(event):
        errors.append("event must be an exact prior create_event operation, not an existing object")
    elif event not in prior:
        errors.append("event refers to an operation that has not created an object yet: " + event)

    if op_type in {ADD_AUTOMATION_TRACK_OPERATION, ADD_AUTOMATOR_OPERATION}:
        errors.extend(_validate_track_and_automatable(op_type, data, prior))
        property_name = data.get("property_name")
        if property_name not in OFFICIAL_EXAMPLE_PROPERTY_NAMES:
            errors.append(
                "property_name must be one of the official examples volume, pitch, or gain"
            )
        else:
            kind = _automatable_kind(data.get("automatable"))
            allowed_props = _properties_for_kind(kind)
            if kind and property_name not in allowed_props:
                errors.append(
                    "property_name " + str(property_name)
                    + " is not an official example on this automatable kind"
                )
            if (
                data.get("automatable") == AUTOMATABLE_MIXER_GROUP
                and property_name == "pitch"
                and data.get("track") not in {None, TRACK_MASTER}
            ):
                errors.append(
                    "mixer_group pitch is only the official EventMixerMaster "
                    "(event macros Pitch) on the Event master track, not a group-track bus"
                )
        if op_type == ADD_AUTOMATOR_OPERATION:
            if data.get("automatable") == AUTOMATABLE_MIXER_GROUP and "track" not in data:
                errors.append("track is required to locate the official mixerGroup of the AudioTrack")
            if data.get("automatable") != AUTOMATABLE_MIXER_GROUP and "track" in data:
                errors.append("track is only accepted when automatable is mixer_group")
        if op_type == ADD_AUTOMATION_TRACK_OPERATION and "track" not in data:
            errors.append("track must be master or a prior this-plan AudioTrack operation")

    if op_type == ADD_AUTOMATION_CURVE_OPERATION:
        automator = data.get("automator")
        if not isinstance(automator, str) or not is_operation_ref(automator):
            errors.append("automator must be an exact prior add_automator operation")
        elif automator not in prior:
            errors.append("automator refers to an operation that has not created an object yet: " + automator)
        parameter = data.get("parameter")
        if parameter == PARAMETER_TIMELINE:
            pass
        else:
            from batchweaponiser.fmod.fmod_parameter_conditions import is_official_parameter_preset_path
            if not is_official_parameter_preset_path(parameter):
                errors.append(
                    "parameter must be timeline of the same this-plan Event "
                    "or an official ParameterPreset path (parameter:/); "
                    "invented axes are not accepted"
                )
    return errors


def validate_automation_factory_plan(plan: Any) -> list[str]:
    """Plan-level ownership, type, citation, and budget checks."""
    errors: list[str] = []
    ops = [op for op in plan.operations if op.enabled]
    by_id = {"op:" + op.id: op for op in ops}
    factory_ops = [op for op in ops if op.type in AUTOMATION_FACTORY_OPERATIONS]
    if not factory_ops:
        return errors
    if len(factory_ops) > MAX_AUTOMATION_FACTORY_OPERATIONS_PER_PLAN:
        errors.append(
            "plan exceeds the official automation factory budget of "
            + str(MAX_AUTOMATION_FACTORY_OPERATIONS_PER_PLAN) + " operations"
        )
    per_event: dict[str, int] = {}
    for op in factory_ops:
        event = op.data.get("event")
        per_event[event] = per_event.get(event, 0) + 1
        if per_event[event] > MAX_AUTOMATION_FACTORY_OPERATIONS_PER_EVENT:
            errors.append(
                "event " + str(event) + " exceeds the official automation factory "
                "budget of " + str(MAX_AUTOMATION_FACTORY_OPERATIONS_PER_EVENT)
            )
        event_op = by_id.get(event)
        if event_op is None or event_op.type != "create_event":
            errors.append(op.type + " event must be this plan's create_event")
            continue
        if op.type in {ADD_AUTOMATION_TRACK_OPERATION, ADD_AUTOMATOR_OPERATION}:
            errors.extend(_validate_plan_owner(op, by_id))
        if op.type == ADD_AUTOMATION_CURVE_OPERATION:
            automator = by_id.get(op.data.get("automator"))
            if automator is None or automator.type != ADD_AUTOMATOR_OPERATION:
                errors.append("add_automation_curve automator must be this plan's add_automator")
            elif automator.data.get("event") != event:
                errors.append("add_automation_curve automator belongs to a different Event")
    return errors


def authorization_parent_and_entity(op: Any) -> tuple[str, str]:
    """create_under parent ref and created entity for one factory operation."""
    data = op.data
    if op.type == ADD_AUTOMATION_TRACK_OPERATION:
        return data.get("event"), AUTOMATION_TRACK_ENTITY
    if op.type == ADD_AUTOMATION_CURVE_OPERATION:
        return data.get("automator"), AUTOMATION_CURVE_ENTITY
    if op.type == ADD_AUTOMATOR_OPERATION:
        automatable = data.get("automatable")
        if automatable == AUTOMATABLE_MIXER_GROUP:
            return data.get("event"), AUTOMATOR_ENTITY
        if isinstance(automatable, str) and is_operation_ref(automatable):
            return automatable, AUTOMATOR_ENTITY
        return data.get("event"), AUTOMATOR_ENTITY
    raise ValueError("unsupported automation factory operation")


def verify_automator_readback(graph: dict[str, Any], *, owner_id: str, automator_id: str) -> None:
    """Confirm observed automators membership; does not invent property storage."""
    nodes, edges = _graph_nodes_edges(graph)
    owner = nodes.get(owner_id)
    automator = nodes.get(automator_id)
    if not owner:
        raise ValueError("automator owner is missing from the graph")
    if not automator or automator.get("entity") != AUTOMATOR_ENTITY or automator.get("isValid") is False:
        raise ValueError("created Automator is missing, invalid, or has the wrong entity")
    members = _destination_ids(owner, "automators", edges)
    if automator_id not in members:
        raise ValueError("owner.automators does not contain the new Automator")


def verify_automation_curve_readback(graph: dict[str, Any], *, automator_id: str, curve_id: str) -> None:
    """Confirm observed automationCurves membership.

    Curve-to-Timeline relationship names are not claimed here; that binding
    stays pending official or live evidence.
    """
    nodes, edges = _graph_nodes_edges(graph)
    automator = nodes.get(automator_id)
    curve = nodes.get(curve_id)
    if not automator or automator.get("entity") != AUTOMATOR_ENTITY:
        raise ValueError("automator is missing from the graph")
    if not curve or curve.get("entity") != AUTOMATION_CURVE_ENTITY or curve.get("isValid") is False:
        raise ValueError("created AutomationCurve is missing, invalid, or has the wrong entity")
    members = _destination_ids(automator, "automationCurves", edges)
    if curve_id not in members:
        raise ValueError("Automator.automationCurves does not contain the new AutomationCurve")


def verify_automation_track_membership_readback(graph: dict[str, Any], *, track_id: str, automation_track_id: str) -> None:
    """Confirm observed MasterTrack/AudioTrack.automationTracks membership."""
    nodes, edges = _graph_nodes_edges(graph)
    track = nodes.get(track_id)
    created = nodes.get(automation_track_id)
    if not track or track.get("entity") not in {"MasterTrack", "AudioTrack", "GroupTrack"}:
        raise ValueError("automation track owner is missing from the graph or is not an AudioTrack")
    if not created or created.get("entity") != AUTOMATION_TRACK_ENTITY or created.get("isValid") is False:
        raise ValueError("created AutomationTrack is missing, invalid, or has the wrong entity")
    members = _destination_ids(track, "automationTracks", edges)
    if automation_track_id not in members:
        raise ValueError("track.automationTracks does not contain the new AutomationTrack")


def _require_safe_identifier(value: str, label: str) -> None:
    if not isinstance(value, str) or not value or any(ch in value for ch in "\r\n;{}\"'`"):
        raise ValueError(label + " is not a safe official call expression")


def _looks_like_fade(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    compact = value.replace("_", "").replace("-", "").lower()
    return any(token in compact for token in _FADE_TOKENS)


def _validate_track_and_automatable(op_type: str, data: dict[str, Any], prior: set[str]) -> list[str]:
    errors: list[str] = []
    track = data.get("track")
    if track is not None:
        if track != TRACK_MASTER and (not isinstance(track, str) or not is_operation_ref(track)):
            errors.append("track must be master or a prior this-plan AudioTrack operation")
        elif is_operation_ref(track) and track not in prior:
            errors.append("track refers to an operation that has not created an object yet: " + track)
    automatable = data.get("automatable")
    if automatable != AUTOMATABLE_MIXER_GROUP and (
        not isinstance(automatable, str) or not is_operation_ref(automatable)
    ):
        errors.append(
            "automatable must be mixer_group or a prior this-plan Sound or "
            "GainEffect operation, not an existing object"
        )
    elif is_operation_ref(automatable) and automatable not in prior:
        errors.append("automatable refers to an operation that has not created an object yet: " + automatable)
    return errors


def _automatable_kind(automatable: Any) -> str | None:
    if automatable == AUTOMATABLE_MIXER_GROUP:
        return "mixer_group"
    if isinstance(automatable, str) and is_operation_ref(automatable):
        return "plan_object"
    return None


def _properties_for_kind(kind: str | None) -> frozenset[str]:
    if kind == "mixer_group":
        return MASTER_MIXER_GROUP_PROPERTIES
    if kind == "gain_effect":
        return GAIN_EFFECT_PROPERTIES
    if kind == "sound":
        return SOUND_PROPERTIES
    # plan_object property legality is resolved at plan level once the
    # referenced operation type is known. Field validation only rejects
    # names outside the official example set.
    return OFFICIAL_EXAMPLE_PROPERTY_NAMES


def _validate_plan_owner(op: Any, by_id: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    data = op.data
    event = data.get("event")
    track = data.get("track")
    if track is not None and track != TRACK_MASTER:
        track_op = by_id.get(track)
        if track_op is None or track_op.type not in THIS_PLAN_TRACK_OPERATIONS:
            errors.append(op.type + " track must be this plan's GroupTrack or timeline track")
        elif track_op.data.get("event") != event:
            errors.append(op.type + " track belongs to a different Event")
    automatable = data.get("automatable")
    if automatable == AUTOMATABLE_MIXER_GROUP:
        if op.type == ADD_AUTOMATION_TRACK_OPERATION and track is None:
            errors.append("add_automation_track mixer_group requires a track")
        property_name = data.get("property_name")
        track = data.get("track")
        if property_name == "pitch":
            if op.type == ADD_AUTOMATION_TRACK_OPERATION and track != TRACK_MASTER:
                errors.append(
                    "mixer_group pitch is only the official EventMixerMaster "
                    "(event macros Pitch) on the Event master track, not a group-track bus"
                )
            elif op.type == ADD_AUTOMATOR_OPERATION and track not in {None, TRACK_MASTER}:
                errors.append(
                    "mixer_group pitch is only the official EventMixerMaster "
                    "(event macros Pitch) on the Event master track, not a group-track bus"
                )
        elif property_name not in MIXER_GROUP_PROPERTIES:
            errors.append("mixer_group only accepts official example property volume, or pitch on the Event master track")
        return errors
    owner = by_id.get(automatable)
    if owner is None:
        errors.append(op.type + " automatable must be this plan's Sound or GainEffect")
        return errors
    if owner.data.get("event") != event and not _playlist_sound_on_event(owner, by_id, event):
        errors.append(op.type + " automatable belongs to a different Event")
    if owner.type == "add_event_builtin_effect":
        if owner.data.get("effect_type") != GAIN_EFFECT_TYPE:
            errors.append("effect automatable is only proved for official example GainEffect")
        if data.get("property_name") not in GAIN_EFFECT_PROPERTIES:
            errors.append("GainEffect only accepts official example property gain")
        if op.type == ADD_AUTOMATION_TRACK_OPERATION and track != TRACK_MASTER:
            errors.append("GainEffect addAutomationTrack is only proved on the Event master track")
        return errors
    if owner.type in THIS_PLAN_SOUND_OPERATIONS:
        if data.get("property_name") not in SOUND_PROPERTIES:
            errors.append("Sound only accepts official example properties volume or pitch")
        if op.type == ADD_AUTOMATION_TRACK_OPERATION:
            if owner.type not in THIS_PLAN_TRACK_OWNED_SOUND_OPERATIONS:
                errors.append(
                    "add_automation_track on a Sound requires a this-plan "
                    "timeline instrument that names the same AudioTrack"
                )
            elif owner.data.get("track") != track or track == TRACK_MASTER:
                errors.append("add_automation_track Sound is not proved to belong to that AudioTrack")
        return errors
    errors.append(op.type + " automatable must be mixer_group, a this-plan Sound, or a this-plan GainEffect")
    return errors


def _playlist_sound_on_event(owner: Any, by_id: dict[str, Any], event: str) -> bool:
    if owner.type != "add_playlist_single_sound":
        return False
    container = by_id.get(owner.data.get("container"))
    return container is not None and container.data.get("event") == event


def _graph_nodes_edges(graph: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    if "node_by_id" in graph:
        nodes = dict(graph["node_by_id"])
    else:
        nodes = {row["id"]: row for row in graph.get("nodes") or [] if isinstance(row, dict) and row.get("id")}
    edges = list(graph.get("edges") or [])
    return nodes, edges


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
            raise ValueError("automation relationship " + name + " has an unreadable destination")
    return ids

def proved_automation_factory_surface(op: Any, *, plan: Any = None) -> str | None:
    """Return the live-proved official surface name, or None.

    Global AUTOMATION_FACTORY_RECOVERY_PROVED stays False. Only these
    official 2.03.14 this-plan surfaces were entity-level deleteObject
    verified on the following surfaces:

    - add_automator on the Event master mixer_group property volume
    - add_automation_track on the Event master track for mixer_group volume
    - add_automation_curve on that proved Automator with this Event timeline
    - add_automation_curve on that proved Automator with an official
      ParameterPreset GameParameter axis

    Event cascade, empty curves, GainEffect, and Sound are not this proof.
    """
    typ = getattr(op, "type", None)
    data = getattr(op, "data", None) or {}
    if typ == ADD_AUTOMATOR_OPERATION:
        if (
            data.get("automatable") == AUTOMATABLE_MIXER_GROUP
            and data.get("property_name") in MASTER_MIXER_GROUP_PROPERTIES
            and data.get("track") in {None, TRACK_MASTER}
        ):
            if data.get("property_name") == "pitch":
                return AUTOMATION_FACTORY_PROVED_SURFACE_MASTER_MIXER_GROUP_PITCH
            return AUTOMATION_FACTORY_PROVED_SURFACE_MASTER_MIXER_GROUP_VOLUME
        return None
    if typ == ADD_AUTOMATION_TRACK_OPERATION:
        if (
            data.get("track") == TRACK_MASTER
            and data.get("automatable") == AUTOMATABLE_MIXER_GROUP
            and data.get("property_name") in MASTER_MIXER_GROUP_PROPERTIES
        ):
            if data.get("property_name") == "pitch":
                return AUTOMATION_FACTORY_PROVED_SURFACE_MASTER_MIXER_GROUP_PITCH
            return AUTOMATION_FACTORY_PROVED_SURFACE_MASTER_MIXER_GROUP_VOLUME
        return None
    if typ != ADD_AUTOMATION_CURVE_OPERATION:
        return None
    parameter = data.get("parameter")
    if parameter == PARAMETER_TIMELINE:
        curve_surface = AUTOMATION_FACTORY_PROVED_SURFACE_TIMELINE_CURVE
    else:
        from batchweaponiser.fmod.fmod_parameter_conditions import is_official_parameter_preset_path
        if not is_official_parameter_preset_path(parameter):
            return None
        curve_surface = AUTOMATION_FACTORY_PROVED_SURFACE_GAMEPARAMETER_CURVE
    if plan is None:
        # Field-level axis only. Execute-time ownership still requires
        # the Automator to belong to the same this-plan Event mixer group.
        return curve_surface
    owner = _plan_operation(plan, data.get("automator"))
    if getattr(owner, "type", None) != ADD_AUTOMATOR_OPERATION:
        return None
    if proved_automation_factory_surface(owner, plan=plan) not in MASTER_MIXER_GROUP_FACTORY_SURFACES:
        return None
    return curve_surface


def automation_factory_plan_on_proved_surfaces(plan: Any) -> bool:
    """True only when every enabled automation factory op is on a proved surface."""
    ops = [
        op for op in getattr(plan, "operations", [])
        if getattr(op, "enabled", True) and getattr(op, "type", None) in AUTOMATION_FACTORY_OPERATIONS
    ]
    if not ops:
        return False
    return all(proved_automation_factory_surface(op, plan=plan) is not None for op in ops)


def automation_factory_public_apply_allowed(plan: Any) -> bool:
    """Scoped public Apply admission. Not a global production gate."""
    return automation_factory_plan_on_proved_surfaces(plan) is True


def _plan_operation(plan: Any, ref: Any) -> Any | None:
    if not isinstance(ref, str) or not ref:
        return None
    op_id = ref[3:] if is_operation_ref(ref) else ref
    for op in getattr(plan, "operations", []):
        if getattr(op, "id", None) == op_id:
            return op
    return None


def _identity_preamble(expected):
    return (
        "var expected=" + json.dumps(expected, ensure_ascii=True) + ";"
        r"var windowsPath=/^[A-Za-z]:[\\/]/.test(expected.project_file)||/^\\\\[^\\]/.test(expected.project_file);"
        r"function projectKey(v){var p=String(v||'');return windowsPath?p.replace(/\\/g,'/').toLowerCase().replace(/\/+$/,''):p;}"
        "var livePath=String(studio.project.filePath||'');"
        "var workspace=studio.project.workspace;"
        "var liveWorkspace=workspace?String(workspace.id||''):'';"
        "if(!livePath||!liveWorkspace||projectKey(livePath)!==projectKey(expected.project_file)"
        "||liveWorkspace.toLowerCase()!==expected.workspace_id.toLowerCase())"
        "{throw new Error('FMOD_FIXED_WRITE_IDENTITY_MISMATCH');}"
    )


def _relationship_members_js(owner_expr, name):
    return (
        "(function(owner,name){var hits=[];if(!owner||!owner.relationships)return hits;"
        "var rel=owner.relationships[name];if(!rel)return hits;var ds=rel.destinations||[];"
        "for(var i=0;i<ds.length;i++){if(ds[i]&&ds[i].id)hits.push(String(ds[i].id));}return hits;})("
        + owner_expr + "," + json.dumps(name) + ")"
    )


def official_evaluate_transport_available(adapter):
    """True when official evaluate can be used without inventing a transport."""
    evaluate = getattr(adapter, "evaluate_official", None)
    if callable(evaluate):
        return True
    client = getattr(adapter, "_client", None)
    ev = getattr(client, "evaluate", None) if client is not None else None
    return callable(ev)


def _evaluate_official(adapter, script, *, kind):
    evaluate = getattr(adapter, "evaluate_official", None)
    if callable(evaluate):
        reply = evaluate(script, kind=kind)
    else:
        client = getattr(adapter, "_client", None)
        ev = getattr(client, "evaluate", None) if client is not None else None
        if not callable(ev):
            raise ValueError("official FMOD evaluate transport is unavailable")
        reply = ev(script, kind=kind)
    if hasattr(reply, "json") and callable(reply.json):
        payload = reply.json()
    else:
        payload = reply
    if not isinstance(payload, dict):
        raise ValueError("official automation factory reply is missing or unreadable")
    return payload


def _expected_identity(identity):
    if not isinstance(identity, dict):
        raise ValueError("expected live project identity is required for official factory writes")
    project_file = identity.get("project_file") or identity.get("project_path")
    workspace_id = identity.get("workspace_id")
    if not isinstance(project_file, str) or not project_file:
        raise ValueError("expected project_file is required for official factory writes")
    if not isinstance(workspace_id, str) or not workspace_id:
        raise ValueError("expected workspace_id is required for official factory writes")
    return {"project_file": project_file, "workspace_id": workspace_id}


def official_apply_proved_automation_factory(adapter, op, data, *, expected_identity):
    """Execute one live-proved official factory call via identity-guarded evaluate.

    This is not a new bridge write shell and not a global admission flip.
    """
    typ = getattr(op, "type", None)
    if typ == ADD_AUTOMATION_CURVE_OPERATION:
        surface = proved_automation_factory_surface(op, plan=None)
    else:
        surface = proved_automation_factory_surface(op)
    if surface is None:
        raise ValueError("automation factory surface is not live-proved for public apply")
    if surface == AUTOMATION_FACTORY_PROVED_SURFACE_GAMEPARAMETER_CURVE:
        raise ValueError(
            "GameParameter-axis add_automation_curve must use "
            "official_apply_gameparameter_automation_curve"
        )
    event_id = data.get("event")
    if not isinstance(event_id, str) or not event_id:
        raise ValueError("proved automation factory requires the this-plan Event id")
    expected = _expected_identity(expected_identity)
    expected.update({"event_id": event_id, "action": typ})
    if typ == ADD_AUTOMATION_CURVE_OPERATION:
        automator_id = data.get("automator")
        if not isinstance(automator_id, str) or not automator_id:
            raise ValueError("add_automation_curve requires the this-plan Automator id")
        expected["automator_id"] = automator_id
        call_js = "automator.addAutomationCurve(ev.timeline)"
        membership_rel = "automationCurves"
        membership_owner = "automator"
        entity = AUTOMATION_CURVE_ENTITY
    elif typ == ADD_AUTOMATOR_OPERATION:
        call_js = 'mixerGroup.addAutomator("volume")'
        membership_rel = "automators"
        membership_owner = "mixerGroup"
        entity = AUTOMATOR_ENTITY
    elif typ == ADD_AUTOMATION_TRACK_OPERATION:
        call_js = 'masterTrack.addAutomationTrack(masterTrack.mixerGroup, "volume")'
        membership_rel = "automationTracks"
        membership_owner = "masterTrack"
        entity = AUTOMATION_TRACK_ENTITY
    else:
        raise ValueError("unsupported automation factory operation")
    script = (
        "(function(){" + _identity_preamble(expected) +
        "var ev=studio.project.lookup(expected.event_id);"
        "if(!ev||!ev.isValid||String(ev.entity)!=='Event') throw new Error('HOST_EVENT_MISMATCH');"
        "var masterTrack=ev.masterTrack, mixerGroup=masterTrack?masterTrack.mixerGroup:null, timeline=ev.timeline;"
        "if(!masterTrack||!masterTrack.isValid||!mixerGroup||!mixerGroup.isValid||!timeline||!timeline.isValid)"
        " throw new Error('HOST_STRUCTURE_MISSING');"
        "var automator=null;"
        "if(expected.action==='add_automation_curve'){"
        "automator=studio.project.lookup(expected.automator_id);"
        "if(!automator||!automator.isValid||String(automator.entity)!=='Automator')"
        " throw new Error('AUTOMATOR_MISSING');"
        "var owned=" + _relationship_members_js("mixerGroup", "automators") + ";"
        "var isOwned=false;for(var i=0;i<owned.length;i++){if(owned[i]===expected.automator_id)isOwned=true;}"
        "if(!isOwned) throw new Error('AUTOMATOR_NOT_ON_THIS_PLAN_EVENT');"
        "}"
        "var ret=" + call_js + ";"
        "if(!ret||!ret.id) return JSON.stringify({ok:false,error:'factory returned no object'});"
        "var created={id:String(ret.id),entity:String(ret.entity||''),isValid:!!ret.isValid,"
        "name:(ret.name===undefined?null:String(ret.name)),"
        "path:(typeof ret.getPath==='function'?String(ret.getPath()):null)};"
        "var owner=null;if(" + json.dumps(membership_owner) + "==='mixerGroup')owner=mixerGroup;"
        "else if(" + json.dumps(membership_owner) + "==='masterTrack')owner=masterTrack;"
        "else owner=automator;"
        "var members=" + _relationship_members_js("owner", membership_rel) + ";"
        "var member=false;for(var j=0;j<members.length;j++){if(members[j]===created.id)member=true;}"
        "return JSON.stringify({ok:true,created:created,membership:{owner_id:owner?String(owner.id):null,"
        "owner_entity:owner?String(owner.entity||''):null,relationship:" + json.dumps(membership_rel) + ","
        "member:member,members:members},official_call:" + json.dumps(call_js) + "});})()"
    )
    payload = _evaluate_official(adapter, script, kind="write")
    created = payload.get("created") if payload.get("ok") is True else None
    if not isinstance(created, dict) or not created.get("id") or created.get("isValid") is not True:
        raise ValueError(payload.get("error") or "official automation factory did not return a valid object")
    if created.get("entity") != entity:
        raise ValueError("official automation factory returned an unexpected entity")
    membership = payload.get("membership") or {}
    if membership.get("member") is not True:
        raise ValueError("official automation factory readback did not observe expected membership")
    return {
        "id": created["id"],
        "entity": created["entity"],
        "name": created.get("name"),
        "path": created.get("path"),
        "isValid": True,
        "official_call": payload.get("official_call"),
        "membership": membership,
        "proved_surface": surface,
        "recovery": "official_project_deleteObject_entity",
    }


def _lookup_object(adapter, object_id):
    script = (
        "(function(){var o=studio.project.lookup(" + json.dumps(object_id) + ");"
        "if(!o) return JSON.stringify({found:false,id:" + json.dumps(object_id) + "});"
        "return JSON.stringify({found:true,id:String(o.id),entity:String(o.entity||''),isValid:!!o.isValid});})()"
    )
    return _evaluate_official(adapter, script, kind="read")


def _valid_instance_ids(adapter, entity):
    script = (
        "(function(){var e=studio.project.model[" + json.dumps(entity) + "];"
        "if(!e) return JSON.stringify({known:false,ids:[]});"
        "var raw=e.findInstances({includeDerivedTypes:false});var ids=[];"
        "for(var i=0;i<raw.length;i++){try{if(raw[i].isValid)ids.push(String(raw[i].id));}catch(err){}}"
        "return JSON.stringify({known:true,ids:ids,count:ids.length});})()"
    )
    return _evaluate_official(adapter, script, kind="read")


def official_delete_proved_automation_factory_entities(
    adapter, created_rows, *, expected_identity, settle_seconds=8.0,
):
    """Entity-level official project.deleteObject of this-plan factory objects.

    Event cascade is not accepted as confirmation.
    """
    expected = _expected_identity(expected_identity)
    rows = [
        row for row in (created_rows or [])
        if isinstance(row, dict) and row.get("entity") in AUTOMATION_RECOVERY_ENTITIES and row.get("id")
    ]
    order = {
        AUTOMATION_POINT_ENTITY: 0,
        AUTOMATION_CURVE_ENTITY: 1,
        AUTOMATOR_ENTITY: 2,
        AUTOMATION_TRACK_ENTITY: 3,
    }
    rows = sorted(rows, key=lambda row: order.get(str(row.get("entity")), 9))
    receipts = []
    all_ok = True
    for row in rows:
        object_id = str(row["id"])
        entity = str(row["entity"])
        before = _lookup_object(adapter, object_id)
        script = (
            "(function(){" + _identity_preamble({**expected, "oid": object_id}) +
            "var o=studio.project.lookup(expected.oid);"
            "if(!o) return JSON.stringify({found:false,deleted:false});"
            "if(!o.isValid) return JSON.stringify({found:true,deleted:false,already_invalid:true,isValid:false});"
            "studio.project.deleteObject(o);"
            "var after=studio.project.lookup(expected.oid);"
            "var valid=false;try{valid=!!(after&&after.isValid);}catch(e1){valid=false;}"
            "return JSON.stringify({found:true,deleted:true,method:'studio.project.deleteObject',"
            "lookup_after_found:!!after,isValid:valid});})()"
        )
        immediate = _evaluate_official(adapter, script, kind="write")
        deadline = time.time() + max(0.0, float(settle_seconds))
        confirmed = False
        final_lookup = immediate
        in_instances = True
        while True:
            final_lookup = _lookup_object(adapter, object_id)
            inst = _valid_instance_ids(adapter, entity)
            in_instances = object_id in (inst.get("ids") or [])
            if (not final_lookup.get("found") or final_lookup.get("isValid") is False) and not in_instances:
                confirmed = True
                break
            if time.time() >= deadline:
                break
            time.sleep(0.25)
        if immediate.get("deleted") is not True and immediate.get("already_invalid") is not True:
            confirmed = False
        receipt = {
            "id": object_id,
            "entity": entity,
            "method": "studio.project.deleteObject",
            "result": "deleted" if confirmed else "unconfirmed",
            "cascade": False,
            "confirmed": confirmed,
            "before": before,
            "immediate": immediate,
            "final_lookup": final_lookup,
            "in_valid_instances": in_instances,
        }
        if not confirmed:
            all_ok = False
        receipts.append(receipt)
    return {"ok": all_ok, "receipts": receipts, "method": "studio.project.deleteObject", "cascade": False}



@dataclass
class AutomationFactoryApplyContext:
    plan: Any
    expected_identity: dict[str, Any] | None


def refuse_unproved_automation_factory_apply() -> None:
    raise FmodApplyRefused(
        automation_factory_public_apply_refusal(),
        phase="automation_factory_recovery_unproved", confirmation=None,
        public_execution_qualified=False,
        writes_may_have_applied=False, state_uncertain=False,
    )


def apply_automation_factory_operation(
    adapter: Any, op: Any, data: dict[str, Any], ctx: AutomationFactoryApplyContext,
) -> Any:
    """Public Apply evaluate for a live-proved automation factory operation.

    Unproved surfaces must be refused by the caller before operation-data
    substitution. Official factory JS and recovery identity guards stay in
    official_apply_proved_automation_factory and are not rewritten here.
    """
    surface = proved_automation_factory_surface(op, plan=ctx.plan)
    if surface is None:
        refuse_unproved_automation_factory_apply()
    try:
        from batchweaponiser.fmod.fmod_automation_points import official_apply_gameparameter_automation_curve

        if surface == AUTOMATION_FACTORY_PROVED_SURFACE_GAMEPARAMETER_CURVE:
            return official_apply_gameparameter_automation_curve(
                adapter, op, data, expected_identity=ctx.expected_identity,
                parameter_path=data.get("parameter"),
            )
        return official_apply_proved_automation_factory(
            adapter, op, data, expected_identity=ctx.expected_identity,
        )
    except Exception as exc:
        raise FmodApplyRefused(
            str(exc),
            phase="automation_factory_official_evaluate",
            confirmation=None,
            public_execution_qualified=False,
            writes_may_have_applied=True,
            state_uncertain=True,
        ) from exc
