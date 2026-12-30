"""Official 2.03.14 Triggerable.addParameterCondition on this-plan new Events.

Official public contract (FMOD Studio User Manual 2.03.14, 2026-05-28,
and https://www.fmod.com/docs/2.03/studio/scripting-api-reference-project-model-triggerable.html):

    Triggerable.addParameterCondition(parameter, min, max)

parameter: model.ParameterPreset or model.GameParameter.
The condition range is specified by min and max. If max is undefined, max is
set to min. For a labeled parameter, max is ignored.

Official examples use loopRegion, singleSound, transitionMarker, and
transitionRegion. The Working with Instruments chapter states that timeline
parameters cannot be used, and each parameter may be used no more than once
on one instrument conditions list.

This factory is not a GameParameter.minimum/maximum property write.
official_parameter_range_write_permitted() stays False for those property
writes and is not used as the gate here.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from batchweaponiser.fmod.fmod_apply_refused import FmodApplyRefused
from batchweaponiser.fmod.fmod_plan import is_operation_ref

ADD_PARAMETER_CONDITION_OPERATION = "add_parameter_condition"
PARAMETER_CONDITION_ENTITY = "ParameterCondition"
TRIGGER_CONDITION_ENTITY = "TriggerCondition"
PARAMETER_CONDITION_FACTORY_RECOVERY_PROVED = False

THIS_PLAN_TRIGGERABLE_OPERATIONS = frozenset({
    "add_loop_region",
    "add_transition_marker",
    "add_transition_region",
    "add_single_instrument",
    "add_parameter_single_instrument",
    "add_timeline_multi_instrument",
})
THIS_PLAN_PARAMETER_OPERATIONS = frozenset({"attach_parameter_preset"})
THIS_PLAN_TRACK_OPERATIONS = frozenset({"create_marker_track", "create_timeline_track", "create_group_track"})

MAX_PARAMETER_CONDITION_OPERATIONS_PER_EVENT = 8
MAX_PARAMETER_CONDITION_OPERATIONS_PER_PLAN = 16

_META_FIELDS = frozenset({"declared_targets", "touches_metadata", "touches_disk"})
_ALLOWED_FIELDS = frozenset({"event", "triggerable", "parameter", "min", "max", "inverted"})
_FORBIDDEN_FIELDS = frozenset({
    "invert", "probability", "trigger_condition_mode",
    "triggerConditionMode", "event_state", "event_condition", "and_or",
    "mode", "fade", "fadein", "fadeout", "position", "value", "points",
    "amount", "timeline",
})



def is_official_parameter_preset_path(value: Any) -> bool:
    """True for a project ParameterPreset path, not an Event-local parameter.

    Official 2.03.14 Triggerable.addParameterCondition(parameter, min, max)
    accepts a model.ParameterPreset or a model.GameParameter. The manual
    examples pass studio.project.lookup("parameter:/..."), which returns a
    ParameterPreset. Event.addGameParameter / ParameterProxy attachment is a
    different official API and is not required for a trigger condition.
    Referencing another Event's local GameParameter or parameter sheet is not
    a legal substitute.
    """
    if type(value) is not str or not value.startswith("parameter:/"):
        return False
    suffix = value[len("parameter:/"):]
    if not suffix:
        return False
    from batchweaponiser.fmod.fmod_plan import is_safe_fmod_name
    return all(
        part not in {".", ".."}
        and is_safe_fmod_name(part)
        and not any(char in "<>:|?*" or 0xD800 <= ord(char) <= 0xDFFF for char in part)
        for part in suffix.split("/")
    )


def official_add_parameter_condition_call(owner_expr: str, parameter_expr: str, min_literal: str, max_literal: str | None = None) -> str:
    if max_literal is None:
        return owner_expr + ".addParameterCondition(" + parameter_expr + ", " + min_literal + ")"
    return owner_expr + ".addParameterCondition(" + parameter_expr + ", " + min_literal + ", " + max_literal + ")"


def official_example_calls() -> tuple[str, ...]:
    lookup_distance = 'studio.project.lookup("parameter:/Distance Parameter")'
    lookup_country = 'studio.project.lookup("parameter:/Current Country")'
    return (
        official_add_parameter_condition_call("loopRegion", lookup_distance, "0", "1000"),
        official_add_parameter_condition_call("singleSound", lookup_country, '"Australia"'),
        official_add_parameter_condition_call("transitionMarker", lookup_country, '"Australia"'),
        official_add_parameter_condition_call("transitionRegion", lookup_country, '"Australia"'),
    )


def has_parameter_condition_operation(plan: Any) -> bool:
    return any(getattr(op, "enabled", True) and getattr(op, "type", None) == ADD_PARAMETER_CONDITION_OPERATION for op in getattr(plan, "operations", []))


def parameter_condition_public_apply_refusal(*, loaded_bridge_sha256: Any = None) -> str:
    del loaded_bridge_sha256
    return (
        "Official addParameterCondition public apply is refused before any write: "
        "project.deleteObject recovery of ParameterCondition is not proved on this source. "
        "Live admission stays closed. Timeline parameters, inverted mode, event-state "
        "conditions, and UI trigger-behavior fields are not official factory arguments "
        "and are not accepted. GameParameter.minimum/maximum property writes stay closed."
    )


def validate_parameter_condition_fields(data: dict[str, Any], prior_refs: set[str] | None = None) -> list[str]:
    errors: list[str] = []
    if type(data) is not dict:
        return ["add_parameter_condition data must be an object"]
    extra = set(data) - _ALLOWED_FIELDS - _META_FIELDS
    forbidden = extra & _FORBIDDEN_FIELDS
    if forbidden:
        errors.append("add_parameter_condition does not accept " + ", ".join(sorted(forbidden)))
    unexpected = extra - _FORBIDDEN_FIELDS
    if unexpected:
        errors.append("add_parameter_condition has unsupported fields: " + ", ".join(sorted(unexpected)))
    event = data.get("event")
    triggerable = data.get("triggerable")
    parameter = data.get("parameter")
    from batchweaponiser.fmod.fmod_marker_tracks import existing_marker_host
    if not (existing_marker_host(event) or is_operation_ref(event)):
        errors.append("add_parameter_condition event must be this plan's create_event or an authorized GUID")
    elif is_operation_ref(event) and prior_refs is not None and event not in prior_refs:
        errors.append("event refers to an operation that has not created an object yet: " + event)
    if not isinstance(triggerable, str) or not is_operation_ref(triggerable):
        errors.append("add_parameter_condition triggerable must be this plan's official example Triggerable")
    elif prior_refs is not None and triggerable not in prior_refs:
        errors.append("triggerable refers to an operation that has not created an object yet: " + triggerable)
    if isinstance(parameter, str) and parameter.strip().lower() == "timeline":
        errors.append("timeline parameters cannot be used for addParameterCondition")
    elif is_official_parameter_preset_path(parameter):
        pass
    elif isinstance(parameter, str) and is_operation_ref(parameter):
        if prior_refs is not None and parameter not in prior_refs:
            errors.append("parameter refers to an operation that has not created an object yet: " + parameter)
    else:
        errors.append(
            "add_parameter_condition parameter must be an official project ParameterPreset path "
            "or this plan's add_event_game_parameter"
        )
    errors.extend(_validate_min_max(data))
    if "inverted" in data and type(data.get("inverted")) is not bool:
        errors.append("add_parameter_condition inverted must be a boolean")
    return errors


def _validate_min_max(data: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if "min" not in data:
        errors.append("add_parameter_condition requires min")
        return errors
    minimum = data["min"]
    if isinstance(minimum, bool):
        errors.append("add_parameter_condition min must be a number or a labeled-parameter string")
        return errors
    if isinstance(minimum, str):
        if not minimum:
            errors.append("labeled add_parameter_condition min must be a non-empty label")
        if "max" in data:
            errors.append("labeled add_parameter_condition ignores max; omit max rather than supply an unused argument")
        return errors
    if type(minimum) not in {int, float}:
        errors.append("add_parameter_condition min must be a number or a labeled-parameter string")
        return errors
    if "max" not in data:
        return errors
    maximum = data["max"]
    if isinstance(maximum, bool) or type(maximum) not in {int, float}:
        errors.append("continuous add_parameter_condition max must be a number")
        return errors
    if minimum > maximum:
        errors.append("add_parameter_condition min must not be greater than max")
    return errors


def validate_parameter_condition_plan(plan: Any) -> list[str]:
    errors: list[str] = []
    ops = [op for op in plan.operations if op.enabled]
    by_id = {"op:" + op.id: op for op in ops}
    factory_ops = [op for op in ops if op.type == ADD_PARAMETER_CONDITION_OPERATION]
    if not factory_ops:
        return errors
    if len(factory_ops) > MAX_PARAMETER_CONDITION_OPERATIONS_PER_PLAN:
        errors.append(
            "plan exceeds the official addParameterCondition budget of "
            + str(MAX_PARAMETER_CONDITION_OPERATIONS_PER_PLAN) + " operations"
        )
    per_event: dict[str, int] = {}
    seen_pairs: set[tuple[str, str]] = set()
    for op in factory_ops:
        event = op.data.get("event")
        per_event[event] = per_event.get(event, 0) + 1
        if per_event[event] > MAX_PARAMETER_CONDITION_OPERATIONS_PER_EVENT:
            errors.append(
                "event " + str(event) + " exceeds the official addParameterCondition "
                "budget of " + str(MAX_PARAMETER_CONDITION_OPERATIONS_PER_EVENT)
            )
        event_op = by_id.get(event)
        from batchweaponiser.fmod.fmod_marker_tracks import existing_marker_host
        if existing_marker_host(event):
            trigger = by_id.get(op.data.get("triggerable"))
            track = by_id.get(trigger.data.get("track")) if trigger else None
            if (not trigger or trigger.type not in {"add_transition_marker", "add_transition_region"}
                    or not track or track.type != "create_marker_track" or track.data.get("event") != event
                    or not is_official_parameter_preset_path(op.data.get("parameter"))):
                errors.append("existing Event conditions require a same-Event new transition and authorized ParameterPreset")
        elif event_op is None or event_op.type != "create_event":
            errors.append("add_parameter_condition event must be this plan's create_event")
            continue
        errors.extend(_validate_plan_owners(op, by_id, event))
        pair = (str(op.data.get("triggerable")), str(op.data.get("parameter")))
        if pair in seen_pairs:
            errors.append("each parameter may be used no more than once on the same Triggerable")
        seen_pairs.add(pair)
    return errors


def _validate_plan_owners(op: Any, by_id: dict[str, Any], event: str) -> list[str]:
    errors: list[str] = []
    triggerable = by_id.get(op.data.get("triggerable"))
    if triggerable is None or triggerable.type not in THIS_PLAN_TRIGGERABLE_OPERATIONS:
        errors.append("add_parameter_condition triggerable must be this plan's official example Triggerable")
    elif _owner_event(triggerable, by_id) != event:
        errors.append("add_parameter_condition triggerable belongs to a different Event")
    parameter = op.data.get("parameter")
    if is_official_parameter_preset_path(parameter):
        pass
    elif isinstance(parameter, str) and is_operation_ref(parameter):
        param_op = by_id.get(parameter)
        from batchweaponiser.fmod.fmod_event_game_parameter import ADD_EVENT_GAME_PARAMETER_OPERATION
        if param_op is None or getattr(param_op, "type", None) != ADD_EVENT_GAME_PARAMETER_OPERATION:
            errors.append(
                "add_parameter_condition parameter must be an official project ParameterPreset path "
                "or this plan's add_event_game_parameter"
            )
        elif param_op.data.get("event") != event:
            errors.append("add_parameter_condition Event-local parameter belongs to a different Event")
    else:
        errors.append(
            "add_parameter_condition parameter must be an official project ParameterPreset path "
            "or this plan's add_event_game_parameter"
        )
    triggerable = by_id.get(op.data.get("triggerable"))
    if triggerable is not None and getattr(triggerable, "type", None) == "add_parameter_single_instrument":
        sheet_param = triggerable.data.get("parameter")
        sheet_path = sheet_param
        if isinstance(sheet_param, str) and is_operation_ref(sheet_param):
            attached = by_id.get(sheet_param)
            if attached is not None and getattr(attached, "type", None) == "attach_parameter_preset":
                sheet_path = attached.data.get("parameter")
        if parameter in {sheet_param, sheet_path}:
            errors.append("each parameter may be used no more than once on the same Triggerable")
    return errors


def _owner_event(owner: Any, by_id: dict[str, Any]) -> Any:
    if "event" in owner.data:
        return owner.data.get("event")
    track = by_id.get(owner.data.get("track"))
    if track is not None and track.type in THIS_PLAN_TRACK_OPERATIONS:
        return track.data.get("event")
    return None


def authorization_parent_and_entity(op: Any) -> tuple[str, str]:
    return op.data.get("triggerable"), PARAMETER_CONDITION_ENTITY


def verify_parameter_condition_readback(graph: dict[str, Any], *, owner_id: str, condition_id: str) -> None:
    """Confirm observed triggerConditions membership; do not invent min/max storage."""
    nodes, edges = _graph_nodes_edges(graph)
    owner = nodes.get(owner_id)
    condition = nodes.get(condition_id)
    if not owner:
        raise ValueError("parameter condition owner is missing from the graph")
    if not condition:
        raise ValueError("parameter condition is missing from the graph")
    entity = condition.get("entity")
    if entity not in {PARAMETER_CONDITION_ENTITY, TRIGGER_CONDITION_ENTITY}:
        raise ValueError("parameter condition entity is not an official condition type")
    members = _related_ids(owner, edges, "triggerConditions")
    if condition_id not in members:
        raise ValueError("parameter condition is not a member of the owner's triggerConditions")


def _graph_nodes_edges(graph: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    if "node_by_id" in graph:
        return graph["node_by_id"], list(graph.get("edges") or [])
    nodes = {node["id"]: node for node in graph.get("nodes") or []}
    return nodes, list(graph.get("edges") or [])


def _related_ids(node: dict[str, Any], edges: list[dict[str, Any]], relationship: str) -> set[str]:
    rels = (node.get("relationships") or {}).get(relationship) or {}
    destinations = rels.get("destinations") or []
    found = {item if isinstance(item, str) else item.get("id") for item in destinations}
    found.discard(None)
    owner_id = node.get("id")
    for edge in edges:
        if edge.get("from") == owner_id and edge.get("relationship") == relationship and edge.get("to"):
            found.add(edge["to"])
    return found


PARAMETER_CONDITION_FACTORY_PROVED_SURFACE_LOOP_PRESET = "this_plan_loop_region_parameter_preset"
PARAMETER_CONDITION_FACTORY_PROVED_SURFACE_TRANSITION_MARKER_PRESET = "this_plan_transition_marker_parameter_preset"
PARAMETER_CONDITION_FACTORY_PROVED_SURFACE_TRANSITION_REGION_PRESET = "this_plan_transition_region_parameter_preset"
PARAMETER_CONDITION_FACTORY_ENTITIES = frozenset({
    PARAMETER_CONDITION_ENTITY, TRIGGER_CONDITION_ENTITY,
})
# Maps this-plan triggerable operations to (surface name, official entity).
# Entity-level deleteObject recovery with GameParameter bounds is scoped to
# LoopRegion, TransitionMarker, TransitionRegion and SingleSound.
# add_single_instrument is the existing public GroupTrack.addSound(..., "SingleSound")
# factory and requires an authorized AudioFile. It is admitted only with an official
# ParameterPreset path and numeric min/max. This does not add an audio-free factory.
PARAMETER_CONDITION_FACTORY_PROVED_SURFACE_SINGLE_SOUND_PRESET = "this_plan_single_sound_parameter_preset"
PARAMETER_CONDITION_FACTORY_PROVED_SURFACE_TRANSITION_MARKER_PRESET_LABELED = "this_plan_transition_marker_parameter_preset_labeled"
PARAMETER_CONDITION_FACTORY_PROVED_SURFACE_TRANSITION_REGION_PRESET_LABELED = "this_plan_transition_region_parameter_preset_labeled"
PARAMETER_CONDITION_FACTORY_PROVED_SURFACE_LOOP_PRESET_LABELED = "this_plan_loop_region_parameter_preset_labeled"
PARAMETER_CONDITION_FACTORY_PROVED_SURFACE_SINGLE_SOUND_PRESET_LABELED = "this_plan_single_sound_parameter_preset_labeled"
PARAMETER_CONDITION_FACTORY_PROVED_SURFACE_MULTI_SOUND_PRESET = "this_plan_multi_sound_parameter_preset"
PARAMETER_CONDITION_FACTORY_PROVED_SURFACE_MULTI_SOUND_PRESET_LABELED = "this_plan_multi_sound_parameter_preset_labeled"
PARAMETER_CONDITION_FACTORY_PROVED_SURFACE_PARAMETER_SHEET_SINGLE_SOUND_PRESET = "this_plan_parameter_sheet_single_sound_parameter_preset"
PARAMETER_CONDITION_FACTORY_PROVED_SURFACE_PARAMETER_SHEET_SINGLE_SOUND_PRESET_LABELED = "this_plan_parameter_sheet_single_sound_parameter_preset_labeled"
PARAMETER_CONDITION_FACTORY_PROVED_TRIGGERABLE_OPERATIONS = {
    "add_loop_region": (PARAMETER_CONDITION_FACTORY_PROVED_SURFACE_LOOP_PRESET, "LoopRegion"),
    "add_transition_marker": (PARAMETER_CONDITION_FACTORY_PROVED_SURFACE_TRANSITION_MARKER_PRESET, "TransitionMarker"),
    "add_transition_region": (PARAMETER_CONDITION_FACTORY_PROVED_SURFACE_TRANSITION_REGION_PRESET, "TransitionRegion"),
    "add_single_instrument": (PARAMETER_CONDITION_FACTORY_PROVED_SURFACE_SINGLE_SOUND_PRESET, "SingleSound"),
    "add_timeline_multi_instrument": (PARAMETER_CONDITION_FACTORY_PROVED_SURFACE_MULTI_SOUND_PRESET, "MultiSound"),
    "add_parameter_single_instrument": (PARAMETER_CONDITION_FACTORY_PROVED_SURFACE_PARAMETER_SHEET_SINGLE_SOUND_PRESET, "SingleSound"),
}
# Labeled public admission is scope-bound to this-plan hosts live-proved
# 2026-11-23 Asia/Shanghai: TransitionMarker, TransitionRegion, LoopRegion,
# SingleSound (synthetic ParitySb2305_tone.wav fixture, not official packaged
# audio), MultiSound, and parameter-sheet SingleSound via
# add_parameter_single_instrument. Numeric add_parameter_single_instrument
# conditions stay unadmitted. Official ParameterCondition.properties.isInverted
# setValue was live-proved on these this-plan conditions.
PARAMETER_CONDITION_FACTORY_PROVED_LABELED_TRIGGERABLE_OPERATIONS = {
    "add_transition_marker": (PARAMETER_CONDITION_FACTORY_PROVED_SURFACE_TRANSITION_MARKER_PRESET_LABELED, "TransitionMarker"),
    "add_transition_region": (PARAMETER_CONDITION_FACTORY_PROVED_SURFACE_TRANSITION_REGION_PRESET_LABELED, "TransitionRegion"),
    "add_loop_region": (PARAMETER_CONDITION_FACTORY_PROVED_SURFACE_LOOP_PRESET_LABELED, "LoopRegion"),
    "add_single_instrument": (PARAMETER_CONDITION_FACTORY_PROVED_SURFACE_SINGLE_SOUND_PRESET_LABELED, "SingleSound"),
    "add_timeline_multi_instrument": (PARAMETER_CONDITION_FACTORY_PROVED_SURFACE_MULTI_SOUND_PRESET_LABELED, "MultiSound"),
    "add_parameter_single_instrument": (PARAMETER_CONDITION_FACTORY_PROVED_SURFACE_PARAMETER_SHEET_SINGLE_SOUND_PRESET_LABELED, "SingleSound"),
}


def proved_parameter_condition_owner_entity(surface: str | None) -> str | None:
    """Official entity for a live-proved public condition surface name."""
    if not surface:
        return None
    for name, entity in PARAMETER_CONDITION_FACTORY_PROVED_TRIGGERABLE_OPERATIONS.values():
        if name == surface:
            return entity
    for name, entity in PARAMETER_CONDITION_FACTORY_PROVED_LABELED_TRIGGERABLE_OPERATIONS.values():
        if name == surface:
            return entity
    from batchweaponiser.fmod.fmod_event_game_parameter import EVENT_LOCAL_CONDITION_FACTORY_PROVED_SURFACE
    if surface == EVENT_LOCAL_CONDITION_FACTORY_PROVED_SURFACE:
        return "LoopRegion"
    return None


def proved_parameter_condition_factory_surface(op: Any, *, plan: Any = None) -> str | None:
    """Return the live-proved official surface name, or None.

    Global PARAMETER_CONDITION_FACTORY_RECOVERY_PROVED stays False. Public
    apply is admitted only for this-plan official-example Triggerables that
    have entity-level deleteObject recovery and a public plan operation, with
    an official project ParameterPreset path. Continuous conditions use numeric
    min/max matching official GameParameter.minimum/maximum. Labeled conditions
    on official-example TransitionMarker and TransitionRegion hosts use the
    official label string, with max omitted in the plan; the live 2.03.14
    instance method has length 3, so execute passes the same official label as
    both min and max. The manual says labeled max is ignored. The two-argument
    form throws in this binding and is not used for execute.

    Timeline parameters, event-state conditions, GameParameter range writes,
    Event-local conditions are admitted only for this-plan LoopRegion plus this-plan
    add_event_game_parameter. inverted may be an official boolean
    ParameterCondition.properties.isInverted setValue after the factory.
    Global PARAMETER_CONDITION_FACTORY_RECOVERY_PROVED stays False.
    """
    typ = getattr(op, "type", None)
    data = getattr(op, "data", None) or {}
    if typ != ADD_PARAMETER_CONDITION_OPERATION:
        return None
    triggerable = data.get("triggerable")
    parameter = data.get("parameter")
    if not isinstance(triggerable, str) or not is_operation_ref(triggerable):
        return None
    labeled = isinstance(data.get("min"), str) and str(data.get("min")).strip() != "" and "max" not in data
    numeric = isinstance(data.get("min"), (int, float)) and isinstance(data.get("max"), (int, float))
    if not labeled and not numeric:
        return None
    if plan is None:
        # Triggerable type is only knowable from the prior operation.
        return None
    from batchweaponiser.fmod.fmod_event_game_parameter import (
        EVENT_LOCAL_CONDITION_FACTORY_PROVED_SURFACE,
        is_this_plan_event_local_parameter_ref,
    )
    event_local = is_this_plan_event_local_parameter_ref(parameter, plan=plan)
    if event_local is True:
        if labeled or not numeric:
            return None
        trigger_op = None
        for item in getattr(plan, "operations", []):
            if getattr(item, "id", None) == triggerable[3:]:
                trigger_op = item
                break
        if getattr(trigger_op, "type", None) != "add_loop_region":
            return None
        return EVENT_LOCAL_CONDITION_FACTORY_PROVED_SURFACE
    if not is_official_parameter_preset_path(parameter):
        return None
    trigger_op = None
    for item in getattr(plan, "operations", []):
        ident = getattr(item, "id", None)
        if ident == triggerable[3:]:
            trigger_op = item
            break
    table = (
        PARAMETER_CONDITION_FACTORY_PROVED_LABELED_TRIGGERABLE_OPERATIONS
        if labeled else
        PARAMETER_CONDITION_FACTORY_PROVED_TRIGGERABLE_OPERATIONS
    )
    row = table.get(getattr(trigger_op, "type", None))
    if row is None:
        return None
    return row[0]


def parameter_condition_plan_on_proved_surfaces(plan: Any) -> bool:
    ops = [
        op for op in getattr(plan, "operations", [])
        if getattr(op, "enabled", True) and getattr(op, "type", None) == ADD_PARAMETER_CONDITION_OPERATION
    ]
    if not ops:
        return False
    return all(proved_parameter_condition_factory_surface(op, plan=plan) is not None for op in ops)


def parameter_condition_public_apply_allowed(plan: Any) -> bool:
    return parameter_condition_plan_on_proved_surfaces(plan) is True


def official_apply_this_plan_loop_region(adapter, data, *, expected_identity, plan_id=None, operation_id=None):
    """Official MarkerTrack.addRegion on a this-plan MarkerTrack.

    Live-proved 2026-11-21 (Asia/Shanghai). The loaded bridge addLoopRegion
    path failed with a non-official argument error; this uses the documented
    MarkerTrack.addRegion(position, length, name, project.regionLoopMode.Looping).
    """
    from batchweaponiser.fmod.fmod_automation_factories import (
        _evaluate_official, _expected_identity, _identity_preamble,
    )

    event_id = data.get("event")
    track_id = data.get("track")
    name = data.get("name")
    position = data.get("position_seconds")
    length = data.get("length_seconds")
    if not isinstance(event_id, str) or not event_id:
        raise ValueError("this-plan addRegion requires the this-plan Event id")
    if not isinstance(track_id, str) or not track_id:
        raise ValueError("this-plan addRegion requires the this-plan MarkerTrack id")
    if not isinstance(name, str) or not name:
        raise ValueError("this-plan addRegion requires a name")
    if not isinstance(position, (int, float)) or not isinstance(length, (int, float)):
        raise ValueError("this-plan addRegion requires numeric position and length")
    expected = _expected_identity(expected_identity)
    expected.update({
        "event_id": event_id,
        "track_id": track_id,
        "name": name,
        "position": float(position),
        "length": float(length),
    })
    script = (
        "(function(){" + _identity_preamble(expected) +
        "var ev=studio.project.lookup(expected.event_id);"
        "if(!ev||!ev.isValid||String(ev.entity)!=='Event') throw new Error('HOST_EVENT_MISMATCH:'+String(expected.event_id||'')+':'+(ev?String(ev.entity)+':'+String(ev.isValid):'null'));"
        "var track=studio.project.lookup(expected.track_id);"
        "if(!track||!track.isValid||String(track.entity)!=='MarkerTrack') throw new Error('MARKER_MISSING');"
        "if(typeof track.addRegion!=='function') throw new Error('ADD_REGION_NOT_A_FUNCTION');"
        "var mode=studio.project.regionLoopMode;"
        "if(!mode||typeof mode.Looping!=='number') throw new Error('OFFICIAL_REGION_LOOP_MODE_LOOPING_UNREADABLE');"
        "var ret=track.addRegion(expected.position, expected.length, expected.name, mode.Looping);"
        "if(!ret||!ret.id) return JSON.stringify({ok:false,error:'addRegion returned no object'});"
        "var created={id:String(ret.id),entity:String(ret.entity||''),isValid:!!ret.isValid,"
        "name:(ret.name===undefined?null:String(ret.name))};"
        "var members=[];var member=false;"
        "if(track.relationships&&track.relationships.markers){"
        "var after=track.relationships.markers.destinations||[];"
        "for(var j=0;j<after.length;j++){if(after[j]&&after[j].id){members.push(String(after[j].id));"
        "if(String(after[j].id)===created.id)member=true;}}}"
        "return JSON.stringify({ok:true,created:created,membership:{owner_id:String(track.id),"
        "owner_entity:String(track.entity||''),relationship:'markers',member:member,members:members},"
        "official_call:'markerTrack.addRegion(position, length, name, studio.project.regionLoopMode.Looping)'});})()"
    )
    payload = _evaluate_official(adapter, script, kind="write")
    created = payload.get("created") if payload.get("ok") is True else None
    if not isinstance(created, dict) or not created.get("id") or created.get("isValid") is not True:
        raise ValueError(payload.get("error") or "official addRegion did not return a valid object")
    if created.get("entity") != "LoopRegion":
        raise ValueError("official addRegion returned an unexpected entity")
    if (payload.get("membership") or {}).get("member") is not True:
        raise ValueError("official addRegion readback did not observe markers membership")
    result = {
        "id": created["id"],
        "entity": created["entity"],
        "name": created.get("name"),
        "isValid": True,
        "official_call": payload.get("official_call"),
        "membership": payload.get("membership"),
        "recovery": "official_project_deleteObject_entity",
    }
    if plan_id:
        result["session_journal"] = journal_this_plan_official_loop_region(
            adapter,
            plan_id=plan_id,
            track_id=track_id,
            loop_region_id=created["id"],
            operation_id=operation_id,
        )
    return result


def journal_this_plan_official_loop_region(adapter, *, plan_id, track_id, loop_region_id, operation_id=None):
    """Declare an official-evaluate LoopRegion in the open plan session.

    Official MarkerTrack.addRegion succeeds outside the loaded addLoopRegion
    path and does not call recordCreated. Transition destinations require
    wasCreated(), so this bounded RPC records the already-live this-plan
    LoopRegion without creating a second object.
    """
    if not isinstance(plan_id, str) or not plan_id:
        raise ValueError("LoopRegion session journal requires the open plan id")
    if not isinstance(track_id, str) or not track_id:
        raise ValueError("LoopRegion session journal requires the this-plan MarkerTrack id")
    if not isinstance(loop_region_id, str) or not loop_region_id:
        raise ValueError("LoopRegion session journal requires the live LoopRegion id")
    if not isinstance(operation_id, str) or not operation_id:
        raise ValueError("LoopRegion session journal requires the reviewed operationId")
    payload = adapter.call_bridge(
        "noteThisPlanOfficialLoopRegion",
        {"planId": plan_id, "track": track_id, "loopRegion": loop_region_id, "operationId": operation_id},
        kind="write",
    )
    if not isinstance(payload, dict) or str(payload.get("id")) != str(loop_region_id):
        raise ValueError("LoopRegion session journal did not return the same live id")
    if payload.get("entity") != "LoopRegion" or payload.get("isValid") is not True:
        raise ValueError("LoopRegion session journal did not confirm a live LoopRegion")
    return payload



def official_set_parameter_condition_inverted(adapter, condition_id, entity, inverted, *, expected_identity):
    """Official ParameterCondition.properties.isInverted.setValue with readback.

    Live-proved 2026-11-23 Asia/Shanghai on this-plan ParameterCondition
    objects: the property is writable, default false, and setValue(true)
    reads back true. This is not an addParameterCondition argument.
    """
    from batchweaponiser.fmod.fmod_automation_factories import _evaluate_official, _expected_identity, _identity_preamble

    if type(inverted) is not bool:
        raise ValueError("official isInverted requires a boolean")
    if not isinstance(condition_id, str) or not condition_id:
        raise ValueError("official isInverted requires the ParameterCondition id")
    expected = _expected_identity(expected_identity)
    expected.update({"oid": condition_id, "entity": entity, "inverted": inverted})
    script = (
        "(function(){" + _identity_preamble(expected) +
        "var o=studio.project.lookup(expected.oid);"
        "if(!o||!o.isValid||String(o.entity)!==expected.entity) throw new Error('CONDITION_MISSING');"
        "if(!o.properties||!o.properties.isInverted||typeof o.properties.isInverted.setValue!=='function')"
        " throw new Error('ISINVERTED_NOT_WRITABLE');"
        "o.properties.isInverted.setValue(expected.inverted);"
        "var after=o.properties.isInverted.value;"
        "if(after!==expected.inverted) throw new Error('ISINVERTED_READBACK_MISMATCH');"
        "return JSON.stringify({ok:true,isInverted:after===true,official_call:'ParameterCondition.properties.isInverted.setValue'});})()"
    )
    payload = _evaluate_official(adapter, script, kind="write")
    if payload.get("ok") is not True or payload.get("isInverted") is not inverted:
        raise ValueError(payload.get("error") or "official isInverted setValue readback failed")
    return payload


def official_apply_proved_parameter_condition(adapter, op, data, *, expected_identity, parameter_path, plan=None):
    """Execute one live-proved official addParameterCondition via identity-guarded evaluate."""
    from batchweaponiser.fmod.fmod_automation_factories import (
        _evaluate_official, _expected_identity, _identity_preamble,
    )

    surface = proved_parameter_condition_factory_surface(op, plan=plan)
    if surface is None:
        raise ValueError("parameter condition surface is not live-proved for public apply")
    # At execute time, data["triggerable"] is the resolved object id, not op:ref.
    # The proved surface (computed from the still-unresolved op + plan) names
    # the official owner entity. Do not re-parse data["triggerable"] as an op ref.
    owner_entity = proved_parameter_condition_owner_entity(surface)
    if not owner_entity:
        raise ValueError("proved addParameterCondition triggerable is not a live-proved public surface")
    event_id = data.get("event")
    owner_id = data.get("triggerable")
    if not isinstance(event_id, str) or not event_id:
        raise ValueError("proved addParameterCondition requires the this-plan Event id")
    if not isinstance(owner_id, str) or not owner_id:
        raise ValueError("proved addParameterCondition requires the this-plan Triggerable id")
    official_path = isinstance(parameter_path, str) and parameter_path.startswith("parameter:/")
    guid = (
        isinstance(parameter_path, str)
        and len(parameter_path) == 38
        and parameter_path[0] == "{"
        and parameter_path[-1] == "}"
    )
    if official_path is not True and guid is not True:
        raise ValueError("proved addParameterCondition requires the official ParameterPreset path or this-plan ParameterPreset id")
    expected = _expected_identity(expected_identity)
    expected.update({
        "event_id": event_id,
        "owner_id": owner_id, "owner_entity": owner_entity,
        "parameter_path": parameter_path,
    })
    from batchweaponiser.fmod.fmod_marker_tracks import existing_marker_host
    existing_host = existing_marker_host(op.data.get("event"))
    expected["existing_host"] = existing_host
    plan_min = data.get("min")
    plan_max = data.get("max")
    labeled = surface in {
        name for name, _entity in PARAMETER_CONDITION_FACTORY_PROVED_LABELED_TRIGGERABLE_OPERATIONS.values()
    }
    if labeled:
        if not isinstance(plan_min, str) or not plan_min.strip() or "max" in data:
            raise ValueError("proved labeled addParameterCondition requires a label min and omitted max")
        expected["label"] = plan_min
        range_js = (
            "var labels=gp.enumerationLabels;"
            "if(!Array.isArray(labels) || labels.indexOf(expected.label)<0)"
            " throw new Error('LABEL_NOT_ON_OFFICIAL_PARAMETER');"
            "var min=expected.label, max=expected.label;"
        )
        call_js = "var ret=owner.addParameterCondition(parameter, min, max);"
        official_call_js = (
            "expected.owner_entity+'.addParameterCondition(studio.project.lookup(parameterPath), label, label)'"
        )
    else:
        range_js = (
            "if(typeof gp.minimum!=='number'||typeof gp.maximum!=='number')"
            " throw new Error('PARAMETER_RANGE_UNREADABLE');"
            "var min=gp.minimum, max=gp.maximum;"
            + (
                "if(min!==" + repr(float(plan_min) if isinstance(plan_min, (int, float)) else "NaN") +
                "||max!==" + repr(float(plan_max) if isinstance(plan_max, (int, float)) else "NaN") +
                ") throw new Error('PLAN_RANGE_DOES_NOT_MATCH_OFFICIAL_PARAMETER_MIN_MAX');"
                if isinstance(plan_min, (int, float)) and isinstance(plan_max, (int, float))
                else "throw new Error('PROVED_CONDITION_REQUIRES_NUMERIC_MIN_MAX_MATCHING_OFFICIAL_PARAMETER');"
            )
        )
        call_js = "var ret=owner.addParameterCondition(parameter, min, max);"
        official_call_js = (
            "expected.owner_entity+'.addParameterCondition(studio.project.lookup(parameterPath), parameter.parameter.minimum, parameter.parameter.maximum)'"
        )
    if existing_host and not labeled:
        # Existing timelines use distinct subranges of one preset for segment changes.
        expected.update(condition_min=plan_min, condition_max=plan_max)
        range_js = (
            "var min=expected.condition_min,max=expected.condition_max;"
            "if(![min,max,gp.minimum,gp.maximum].every(function(v){return typeof v==='number'&&isFinite(v);})"
            "||min>max||min<gp.minimum||max>gp.maximum) throw new Error('TRANSITION_RANGE_OUTSIDE_PARAMETER');"
        )
        official_call_js = "expected.owner_entity+'.addParameterCondition(parameter, min, max)'"
    script = (
        "(function(){" + _identity_preamble(expected) +
        "var ev=studio.project.lookup(expected.event_id);"
        "if(!ev||!ev.isValid||String(ev.entity)!=='Event') throw new Error('HOST_EVENT_MISMATCH:'+String(expected.event_id||'')+':'+(ev?String(ev.entity)+':'+String(ev.isValid):'null'));"
        "var owner=studio.project.lookup(expected.owner_id);"
        "if(!owner||!owner.isValid||String(owner.entity)!==expected.owner_entity) throw new Error('TRIGGERABLE_MISSING:'+String(expected.owner_entity||'')+':'+(owner?String(owner.entity)+':'+String(owner.isValid):'null'));"
        "if(expected.existing_host&&"
        "(!owner.timeline||!ev.timeline||String(owner.timeline.id)!==String(ev.timeline.id)||"
        "!owner.markerTrack||!owner.markerTrack.event||String(owner.markerTrack.event.id)!==String(ev.id)))"
        " throw new Error('TRANSITION_HOST_MISMATCH');"
        "if(typeof owner.addParameterCondition!=='function') throw new Error('ADD_PARAMETER_CONDITION_NOT_A_FUNCTION');"
        "var parameter=studio.project.lookup(expected.parameter_path);"
        "if(!parameter||!parameter.isValid||String(parameter.entity)!=='ParameterPreset')"
        " throw new Error('PARAMETER_MISSING');"
        "var gp=parameter.parameter;"
        "if(!gp||!gp.isValid||String(gp.entity)!=='GameParameter') throw new Error('GAMEPARAMETER_MISSING');"
        + range_js +
        call_js +
        "if(!ret||!ret.id) return JSON.stringify({ok:false,error:'factory returned no object'});"
        "var created={id:String(ret.id),entity:String(ret.entity||''),isValid:!!ret.isValid,"
        "name:(ret.name===undefined?null:String(ret.name))};"
        "var members=[];var member=false;"
        "if(owner.relationships&&owner.relationships.triggerConditions){"
        "var after=owner.relationships.triggerConditions.destinations||[];"
        "for(var j=0;j<after.length;j++){if(after[j]&&after[j].id){members.push(String(after[j].id));"
        "if(String(after[j].id)===created.id)member=true;}}}"
        "return JSON.stringify({ok:true,created:created,membership:{owner_id:String(owner.id),"
        "owner_entity:String(owner.entity||''),relationship:'triggerConditions',member:member,members:members},"
        "parameter:{id:String(parameter.id),entity:String(parameter.entity||''),minimum:min,maximum:max},"
        "official_call:" + official_call_js + "});})()"
    )
    payload = _evaluate_official(adapter, script, kind="write")
    created = payload.get("created") if payload.get("ok") is True else None
    if not isinstance(created, dict) or not created.get("id") or created.get("isValid") is not True:
        raise ValueError(payload.get("error") or "official addParameterCondition did not return a valid object")
    if created.get("entity") not in PARAMETER_CONDITION_FACTORY_ENTITIES:
        raise ValueError("official addParameterCondition returned an unexpected entity")
    if (payload.get("membership") or {}).get("member") is not True:
        raise ValueError("official addParameterCondition readback did not observe triggerConditions membership")
    inverted_payload = None
    if "inverted" in data:
        inverted_payload = official_set_parameter_condition_inverted(
            adapter, created["id"], created["entity"], data["inverted"],
            expected_identity=expected,
        )
    result = {
        "id": created["id"],
        "entity": created["entity"],
        "name": created.get("name"),
        "isValid": True,
        "official_call": payload.get("official_call"),
        "membership": payload.get("membership"),
        "parameter": payload.get("parameter"),
        "proved_surface": surface,
        "recovery": "official_project_deleteObject_entity",
    }
    if inverted_payload is not None:
        result["inverted"] = inverted_payload
    return result


def official_delete_proved_parameter_condition_entities(
    adapter, created_rows, *, expected_identity, settle_seconds=8.0,
):
    """Entity-level official project.deleteObject of this-plan ParameterCondition objects."""
    import time
    from batchweaponiser.fmod.fmod_automation_factories import (
        _evaluate_official, _expected_identity, _identity_preamble,
        _lookup_object, _valid_instance_ids,
    )

    expected = _expected_identity(expected_identity)
    rows = [
        row for row in (created_rows or [])
        if isinstance(row, dict) and row.get("entity") in PARAMETER_CONDITION_FACTORY_ENTITIES and row.get("id")
    ]
    receipts = []
    all_ok = True
    for row in rows:
        object_id = str(row["id"])
        entity = str(row["entity"])
        before = _lookup_object(adapter, object_id)
        script = (
            "(function(){" + _identity_preamble({**expected, "oid": object_id, "entity": entity}) +
            "var o=studio.project.lookup(expected.oid);"
            "if(!o) return JSON.stringify({found:false,deleted:false});"
            "if(!o.isValid) return JSON.stringify({found:true,deleted:false,already_invalid:true,isValid:false});"
            "if(expected.entity && String(o.entity)!==expected.entity) throw new Error('DELETE_ENTITY_MISMATCH');"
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
            "id": object_id, "entity": entity, "method": "studio.project.deleteObject",
            "result": "deleted" if confirmed else "unconfirmed", "cascade": False,
            "confirmed": confirmed, "before": before, "immediate": immediate,
            "final_lookup": final_lookup, "in_valid_instances": in_instances,
        }
        if not confirmed:
            all_ok = False
        receipts.append(receipt)
    return {"ok": all_ok, "receipts": receipts, "method": "studio.project.deleteObject", "cascade": False}



CONDITION_HOST_ABORT_ENTITIES = frozenset({
    "Event", "MarkerTrack", "LoopRegion", "NamedMarker",
    "TransitionMarker", "TransitionRegion", "GroupTrack", "SingleSound",
    "MultiSound", "ParameterProxy",
    PARAMETER_CONDITION_ENTITY, TRIGGER_CONDITION_ENTITY,
})
CONDITION_HOST_EVENT_CASCADE_ENTITIES = frozenset({
    "MarkerTrack", "LoopRegion", "NamedMarker", "TransitionMarker",
    "TransitionRegion", "GroupTrack", "SingleSound",
    "MultiSound", "ParameterProxy",
})


def official_delete_proved_condition_host_events(
    adapter, created_rows, *, expected_identity, settle_seconds=8.0,
):
    """Official project.deleteObject of this-plan host Events after ParameterCondition entity delete.

    Live-proved 2026-11-21 (Asia/Shanghai) as the isolated-recovery host cleanup:
    after entity-level ParameterCondition deleteObject, official Event
    deleteObject restores first state. LoopRegion and MarkerTrack are then
    observed gone as Event cascade, which is not a ParameterCondition
    recovery proof and is not an independent LoopRegion recovery proof.
    """
    import time
    from batchweaponiser.fmod.fmod_automation_factories import (
        _evaluate_official, _expected_identity, _identity_preamble,
        _lookup_object, _valid_instance_ids,
    )

    created = [row for row in (created_rows or []) if isinstance(row, dict) and row.get("id")]
    from batchweaponiser.fmod.fmod_event_game_parameter import EVENT_LOCAL_PARAMETER_ORIGIN
    unexpected = set()
    for row in created:
        entity = str(row.get("entity") or "")
        if entity in CONDITION_HOST_ABORT_ENTITIES:
            continue
        if entity in {"ParameterPreset", "GameParameter"} and row.get("origin") == EVENT_LOCAL_PARAMETER_ORIGIN:
            # Event delete does not remove these. They must already have been
            # independently recovered; they are not unexpected cascade children.
            continue
        unexpected.add(entity or "<missing entity>")
    if unexpected:
        raise ValueError(
            "official condition-host Event delete refuses unexpected created entities: "
            + ", ".join(sorted(unexpected))
        )
    expected = _expected_identity(expected_identity)
    events = [row for row in created if row.get("entity") == "Event"]
    children = [row for row in created if row.get("entity") in CONDITION_HOST_EVENT_CASCADE_ENTITIES]
    receipts = []
    all_ok = True
    for row in events:
        object_id = str(row["id"])
        before = _lookup_object(adapter, object_id)
        script = (
            "(function(){" + _identity_preamble({**expected, "oid": object_id, "entity": "Event"}) +
            "var o=studio.project.lookup(expected.oid);"
            "if(!o) return JSON.stringify({found:false,deleted:false});"
            "if(!o.isValid) return JSON.stringify({found:true,deleted:false,already_invalid:true,isValid:false});"
            "if(String(o.entity)!=='Event') throw new Error('DELETE_ENTITY_MISMATCH');"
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
            inst = _valid_instance_ids(adapter, "Event")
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
            "id": object_id, "entity": "Event", "method": "studio.project.deleteObject",
            "result": "deleted" if confirmed else "unconfirmed", "cascade": False,
            "confirmed": confirmed, "before": before, "immediate": immediate,
            "final_lookup": final_lookup, "in_valid_instances": in_instances,
        }
        if not confirmed:
            all_ok = False
        receipts.append(receipt)
    for row in children:
        object_id = str(row["id"])
        entity = str(row["entity"])
        final_lookup = _lookup_object(adapter, object_id)
        inst = _valid_instance_ids(adapter, entity)
        in_instances = object_id in (inst.get("ids") or [])
        confirmed = (not final_lookup.get("found") or final_lookup.get("isValid") is False) and not in_instances and all_ok
        receipts.append({
            "id": object_id, "entity": entity, "method": "studio.project.deleteObject",
            "result": "event-cascade-observed" if confirmed else "unconfirmed",
            "cascade": True, "confirmed": confirmed, "final_lookup": final_lookup,
            "in_valid_instances": in_instances,
            "note": "observed gone after official this-plan Event deleteObject; not an independent child recovery proof",
        })
        if not confirmed:
            all_ok = False
    return {"ok": all_ok, "receipts": receipts, "method": "studio.project.deleteObject", "cascade": False}




@dataclass
class ParameterConditionApplyContext:
    plan: Any
    expected_identity: dict[str, Any] | None


def refuse_unproved_parameter_condition_apply() -> None:
    raise FmodApplyRefused(
        parameter_condition_public_apply_refusal(),
        phase="parameter_condition_recovery_unproved", confirmation=None,
        public_execution_qualified=False,
        writes_may_have_applied=False, state_uncertain=False,
    )


def apply_parameter_condition_operation(
    adapter: Any, op: Any, data: dict[str, Any], ctx: ParameterConditionApplyContext,
) -> Any:
    """Public Apply evaluate for a live-proved add_parameter_condition operation.

    Unproved surfaces must be refused by the caller before operation-data
    substitution. Official addParameterCondition JS is not rewritten here.
    """
    surface = proved_parameter_condition_factory_surface(op, plan=ctx.plan)
    if surface is None:
        refuse_unproved_parameter_condition_apply()
    try:
        return official_apply_proved_parameter_condition(
            adapter, op, data, expected_identity=ctx.expected_identity,
            parameter_path=data.get("parameter"), plan=ctx.plan,
        )
    except Exception as exc:
        raise FmodApplyRefused(
            str(exc),
            phase="parameter_condition_official_evaluate",
            confirmation=None,
            public_execution_qualified=False,
            writes_may_have_applied=True,
            state_uncertain=True,
        ) from exc
