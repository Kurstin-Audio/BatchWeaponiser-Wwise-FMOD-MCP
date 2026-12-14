"""Official AutomationCurve.addAutomationPoint on a proved volume surface.

The FMOD Studio 2.03.14 scripting reference requires each point to fit
both its parameter domain and the automated property's domain. The curve
and property description objects expose no general range reader.
GameParameter.minimum and GameParameter.maximum supply a parameter domain.
For Timeline, the lower bound is zero and the upper bound follows the
latest marker or instrument endpoint. The snapshot blending reference
supplies the bus-volume range for the Event master mixer group.

For a GameParameter axis the caller must declare that official min/max,
and execute time re-reads GameParameter.minimum/maximum and refuses any
mismatch. For a Timeline axis the caller does not declare a substitute
range; execute time recomputes the official 23.1 extent and refuses a
position outside [0, official maximum]. Guessed floors such as -80, and
any volume value above 10 dB, are refused. Finite values less than or
equal to 10 dB are inside the documented (-infinity, 10] range. Official
-infinity is not admitted until a documented script representation exists.
Instrument and bus pitch stay refused until an official numeric range is
bound to the concrete ManagedObject property; the event-macros range of
-24 st to 24 st is not copied onto those properties.

Recovery uses official project.deleteObject on the this-plan
AutomationPoint (and the already-proved factory entities), not Event
cascade and not fade object deletion. Public Apply stays closed on this
surface until that entity-level recovery is live-proved.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Any

from batchweaponiser.fmod.fmod_apply_refused import FmodApplyRefused
from batchweaponiser.fmod.fmod_parameter_conditions import is_official_parameter_preset_path
from batchweaponiser.fmod.fmod_plan import is_operation_ref

ADD_AUTOMATION_POINT_OPERATION = "add_automation_point"
AUTOMATION_POINT_ENTITY = "AutomationPoint"

# mixing.html 2.03.14 blending-snapshot table. Not an invented UI guess.
OFFICIAL_VOLUME_PROPERTY_KIND = "volume_db"
OFFICIAL_VOLUME_PROPERTY_MAX_DB = 10.0
OFFICIAL_VOLUME_PROPERTY_SOURCE = (
    "FMOD Studio User Manual 2.03.14 mixing.html: "
    "snapshot blending table, bus-volume bounds (-infinity to 10 dB)"
)

AUTOMATION_POINT_RECOVERY_PROVED = False
AUTOMATION_POINT_PROVED_SURFACE_MASTER_MIXER_VOLUME_GAMEPARAMETER = (
    "master_mixer_group_volume_gameparameter"
)
AUTOMATION_POINT_PROVED_SURFACE_MASTER_MIXER_VOLUME_TIMELINE = (
    "master_mixer_group_volume_timeline"
)
AUTOMATION_POINT_PROVED_SURFACE_MASTER_MIXER_PITCH_GAMEPARAMETER = (
    "master_mixer_group_pitch_gameparameter"
)
AUTOMATION_POINT_PROVED_SURFACE_MASTER_MIXER_PITCH_TIMELINE = (
    "master_mixer_group_pitch_timeline"
)
TIMELINE_AUTOMATION_POINT_SURFACES = frozenset({
    AUTOMATION_POINT_PROVED_SURFACE_MASTER_MIXER_VOLUME_TIMELINE,
    AUTOMATION_POINT_PROVED_SURFACE_MASTER_MIXER_PITCH_TIMELINE,
})
OFFICIAL_EVENT_MACROS_PITCH_KIND = "pitch_st"
OFFICIAL_EVENT_MACROS_PITCH_MIN_ST = -24.0
OFFICIAL_EVENT_MACROS_PITCH_MAX_ST = 24.0
OFFICIAL_EVENT_MACROS_PITCH_SOURCE = (
    "FMOD Studio User Manual 2.03.14 event-macro-controls-reference.html 19.3 Pitch: "
    "event macros pitch bounds (-24 to 24 semitones); the Explosion "
    "example's RandomizerModulator identifies EventMixerMaster.pitch."
)
PARAMETER_TIMELINE = "timeline"
OFFICIAL_TIMELINE_MINIMUM = 0.0
OFFICIAL_TIMELINE_RANGE_SOURCE = (
    "FMOD Studio User Manual 2.03.14 parameters-reference.html 23.1 "
    "Timeline bounds run from zero to the latest marker or instrument endpoint."
)
TIMELINE_CONTENT_BUDGET = 64

_META_FIELDS = frozenset({"declared_targets", "touches_metadata", "touches_disk"})
_POINT_FIELDS = frozenset({
    "event", "curve", "parameter", "position", "value",
    "parameter_min", "parameter_max", "property_range_kind",
    "property_range_min", "property_range_max",
})
_FORBIDDEN_FIELDS = frozenset({
    "points", "range", "start", "end", "position_seconds", "timeline",
    "fade", "fadeInCurve", "fadeOutCurve", "length", "curveShape", "isSCurve",
})


def automation_point_recovery_proved() -> bool:
    return AUTOMATION_POINT_RECOVERY_PROVED is True


def has_automation_point_operation(plan: Any) -> bool:
    return any(
        getattr(op, "enabled", True)
        and getattr(op, "type", None) == ADD_AUTOMATION_POINT_OPERATION
        for op in getattr(plan, "operations", [])
    )


def official_add_automation_point_call(curve_expr: str, position_literal: str, value_literal: str) -> str:
    if not curve_expr or not all(ch.isalnum() or ch == "_" for ch in curve_expr):
        raise ValueError("curve expression is not a safe identifier")
    return curve_expr + ".addAutomationPoint(" + position_literal + ", " + value_literal + ")"


def official_volume_value_admitted(value: Any) -> bool:
    if type(value) is bool or type(value) not in (int, float):
        return False
    try:
        if not math.isfinite(value):
            return False
    except OverflowError:
        return False
    return float(value) <= OFFICIAL_VOLUME_PROPERTY_MAX_DB


def official_event_macros_pitch_value_admitted(value: Any) -> bool:
    if type(value) is bool or type(value) not in (int, float):
        return False
    try:
        if not math.isfinite(value):
            return False
    except OverflowError:
        return False
    return OFFICIAL_EVENT_MACROS_PITCH_MIN_ST <= float(value) <= OFFICIAL_EVENT_MACROS_PITCH_MAX_ST


def official_point_property_contract(data: dict[str, Any]) -> dict[str, Any]:
    kind = data.get("property_range_kind")
    if kind == OFFICIAL_EVENT_MACROS_PITCH_KIND:
        return {
            "kind": kind,
            "minimum": OFFICIAL_EVENT_MACROS_PITCH_MIN_ST,
            "maximum": OFFICIAL_EVENT_MACROS_PITCH_MAX_ST,
            "source": OFFICIAL_EVENT_MACROS_PITCH_SOURCE,
            "admitted": official_event_macros_pitch_value_admitted(data.get("value")),
        }
    if kind == OFFICIAL_VOLUME_PROPERTY_KIND:
        return {
            "kind": kind,
            "minimum": None,
            "maximum": OFFICIAL_VOLUME_PROPERTY_MAX_DB,
            "source": OFFICIAL_VOLUME_PROPERTY_SOURCE,
            "admitted": official_volume_value_admitted(data.get("value")),
        }
    return {"kind": kind, "minimum": None, "maximum": None, "source": None, "admitted": False}


def official_js_property_value_guard() -> str:
    return (
        "if(typeof expected.value!=='number'||!isFinite(expected.value))"
        " throw new Error('VALUE_NOT_FINITE');"
        "if(expected.property_kind==='pitch_st'&&(expected.value<expected.official_value_min||expected.value>expected.official_value_max))"
        " throw new Error('VALUE_OUTSIDE_OFFICIAL_EVENT_MACROS_PITCH_RANGE');"
        "if(expected.property_kind==='volume_db'&&expected.value>expected.official_value_max)"
        " throw new Error('VALUE_OUTSIDE_OFFICIAL_VOLUME_RANGE');"
    )


def validate_automation_point_fields(data: dict[str, Any], prior_refs: set[str] | None = None) -> list[str]:
    if type(data) is not dict:
        return ["add_automation_point request must be an object"]
    errors: list[str] = []
    prior = prior_refs if prior_refs is not None else set()
    extra = set(data) - _POINT_FIELDS - _META_FIELDS
    forbidden = extra & _FORBIDDEN_FIELDS
    if forbidden:
        errors.append(
            "add_automation_point does not accept unofficial or fade fields: "
            + ", ".join(sorted(map(str, forbidden)))
        )
    other = extra - _FORBIDDEN_FIELDS
    if other:
        errors.append(
            "add_automation_point has unknown fields: "
            + ", ".join(sorted(map(str, other)))
        )
    event = data.get("event")
    if not isinstance(event, str) or not is_operation_ref(event):
        errors.append("event must be an exact prior create_event operation, not an existing object")
    elif event not in prior:
        errors.append("event refers to an operation that has not created an object yet: " + event)
    curve = data.get("curve")
    if not isinstance(curve, str) or not is_operation_ref(curve):
        errors.append("curve must be an exact prior add_automation_curve operation")
    elif curve not in prior:
        errors.append("curve refers to an operation that has not created an object yet: " + curve)
    parameter = data.get("parameter")
    timeline_axis = parameter == PARAMETER_TIMELINE
    if timeline_axis:
        if "parameter_min" in data or "parameter_max" in data:
            errors.append(
                "Timeline add_automation_point does not accept caller-declared "
                "parameter_min/parameter_max; official range is parameters-reference "
                "23.1 (minimum always 0, maximum from official Timeline modules and markers)"
            )
    elif not is_official_parameter_preset_path(parameter):
        errors.append(
            "parameter must be timeline or an official ParameterPreset path (parameter:/); "
            "invented axes are not accepted"
        )
    kind = data.get("property_range_kind")
    pitch_property = kind == OFFICIAL_EVENT_MACROS_PITCH_KIND
    numeric_labels = ["position", "value", "property_range_max"]
    if pitch_property:
        numeric_labels = ["property_range_min", *numeric_labels]
    if not timeline_axis:
        numeric_labels = ["parameter_min", "parameter_max", *numeric_labels]
    for label in numeric_labels:
        raw = data.get(label)
        if type(raw) is bool or type(raw) not in (int, float):
            errors.append(label + " must be a finite number declared by the caller")
            continue
        try:
            if not math.isfinite(raw):
                errors.append(label + " must be a finite number, not infinity")
                continue
        except OverflowError:
            errors.append(label + " must be a finite number, not infinity")
            continue
    pos = data.get("position")
    if timeline_axis and type(pos) in (int, float) and type(pos) is not bool:
        try:
            if math.isfinite(pos) and float(pos) < OFFICIAL_TIMELINE_MINIMUM:
                errors.append("Timeline position must be at least the official Timeline minimum of 0")
        except OverflowError:
            errors.append("position must be a finite number, not infinity")
    if (not timeline_axis) and type(data.get("parameter_min")) in (int, float) and type(data.get("parameter_max")) in (int, float):
        if type(data.get("parameter_min")) is not bool and type(data.get("parameter_max")) is not bool:
            if float(data["parameter_min"]) > float(data["parameter_max"]):
                errors.append("parameter_min must be less than or equal to parameter_max")
            if type(pos) in (int, float) and type(pos) is not bool and math.isfinite(pos):
                if float(pos) < float(data["parameter_min"]) or float(pos) > float(data["parameter_max"]):
                    errors.append("position must lie within the caller-declared official GameParameter range")
    if kind == OFFICIAL_EVENT_MACROS_PITCH_KIND:
        raw_min = data.get("property_range_min")
        raw_max = data.get("property_range_max")
        if type(raw_min) not in (int, float) or type(raw_min) is bool or not math.isfinite(raw_min) or float(raw_min) != OFFICIAL_EVENT_MACROS_PITCH_MIN_ST:
            errors.append(
                "property_range_min must equal the official event macros Pitch minimum of -24 st"
            )
        if type(raw_max) not in (int, float) or type(raw_max) is bool or not math.isfinite(raw_max) or float(raw_max) != OFFICIAL_EVENT_MACROS_PITCH_MAX_ST:
            errors.append(
                "property_range_max must equal the official event macros Pitch maximum of 24 st"
            )
        value = data.get("value")
        if type(value) in (int, float) and type(value) is not bool:
            if not official_event_macros_pitch_value_admitted(value):
                errors.append(
                    "value must be a finite number within the official event macros Pitch "
                    "range of -24 st to 24 st; this range is not copied onto instrument or bus pitch"
                )
    elif kind == OFFICIAL_VOLUME_PROPERTY_KIND:
        if "property_range_min" in data:
            errors.append(
                "volume add_automation_point does not accept property_range_min; "
                "official Volume minimum is -infinity and no floor is invented"
            )
        raw_max = data.get("property_range_max")
        if type(raw_max) in (int, float) and type(raw_max) is not bool:
            try:
                if math.isfinite(raw_max) and float(raw_max) != OFFICIAL_VOLUME_PROPERTY_MAX_DB:
                    errors.append(
                        "property_range_max must equal the official Volume property max of 10 dB"
                    )
            except OverflowError:
                errors.append("property_range_max must equal the official Volume property max of 10 dB")
        value = data.get("value")
        if type(value) in (int, float) and type(value) is not bool:
            if not official_volume_value_admitted(value):
                errors.append(
                    "value must be a finite number less than or equal to the official "
                    "Volume property max of 10 dB; no unofficial minimum is invented"
                )
    else:
        errors.append(
            "property_range_kind must be volume_db (official Volume -infinity to 10 dB) "
            "or pitch_st (official event macros Pitch -24 st to 24 st on EventMixerMaster)"
        )
    return errors


def validate_automation_point_plan(plan: Any) -> list[str]:
    by_id = {("op:" + op.id): op for op in getattr(plan, "operations", [])}
    errors: list[str] = []
    for op in getattr(plan, "operations", []):
        if not getattr(op, "enabled", True) or op.type != ADD_AUTOMATION_POINT_OPERATION:
            continue
        curve = by_id.get(op.data.get("curve"))
        if curve is None or curve.type != "add_automation_curve":
            errors.append("add_automation_point curve must be this plan's add_automation_curve")
            continue
        if curve.data.get("event") != op.data.get("event"):
            errors.append("add_automation_point curve belongs to a different Event")
        if curve.data.get("parameter") != op.data.get("parameter"):
            errors.append(
                "add_automation_point parameter must match the curve's official parameter"
            )
    return errors


def proved_automation_point_surface(op: Any, *, plan: Any = None) -> str | None:
    """Scoped admission name for the live-proved GameParameter bus-volume surface.

    AUTOMATION_POINT_RECOVERY_PROVED stays False. Only this case is admitted:
    this-plan Event master mixer_group volume (EventMixerMaster / bus volume)
    plus an official ParameterPreset axis, with the caller-declared range
    matching official GameParameter minimum/maximum and volume_db max 10 dB.
    """
    if getattr(op, "type", None) != ADD_AUTOMATION_POINT_OPERATION:
        return None
    data = getattr(op, "data", None) or {}
    timeline_axis = data.get("parameter") == PARAMETER_TIMELINE
    if not timeline_axis and not is_official_parameter_preset_path(data.get("parameter")):
        return None
    kind = data.get("property_range_kind")
    if kind == OFFICIAL_VOLUME_PROPERTY_KIND:
        surface = (
            AUTOMATION_POINT_PROVED_SURFACE_MASTER_MIXER_VOLUME_TIMELINE
            if timeline_axis
            else AUTOMATION_POINT_PROVED_SURFACE_MASTER_MIXER_VOLUME_GAMEPARAMETER
        )
        factory_need = None  # filled after import
    elif kind == OFFICIAL_EVENT_MACROS_PITCH_KIND:
        surface = (
            AUTOMATION_POINT_PROVED_SURFACE_MASTER_MIXER_PITCH_TIMELINE
            if timeline_axis
            else AUTOMATION_POINT_PROVED_SURFACE_MASTER_MIXER_PITCH_GAMEPARAMETER
        )
        factory_need = None
    else:
        return None
    if plan is None:
        return surface
    from batchweaponiser.fmod.fmod_automation_factories import (
        ADD_AUTOMATION_CURVE_OPERATION,
        ADD_AUTOMATOR_OPERATION,
        AUTOMATION_FACTORY_PROVED_SURFACE_MASTER_MIXER_GROUP_PITCH,
        AUTOMATION_FACTORY_PROVED_SURFACE_MASTER_MIXER_GROUP_VOLUME,
        proved_automation_factory_surface,
    )
    factory_need = (
        AUTOMATION_FACTORY_PROVED_SURFACE_MASTER_MIXER_GROUP_PITCH
        if kind == OFFICIAL_EVENT_MACROS_PITCH_KIND
        else AUTOMATION_FACTORY_PROVED_SURFACE_MASTER_MIXER_GROUP_VOLUME
    )
    curve = None
    for item in getattr(plan, "operations", []):
        if ("op:" + item.id) == data.get("curve") and item.type == ADD_AUTOMATION_CURVE_OPERATION:
            curve = item
            break
    if curve is None:
        return None
    if curve.data.get("parameter") != data.get("parameter"):
        return None
    owner = None
    for item in getattr(plan, "operations", []):
        if ("op:" + item.id) == curve.data.get("automator") and item.type == ADD_AUTOMATOR_OPERATION:
            owner = item
            break
    if owner is None:
        return None
    if proved_automation_factory_surface(owner, plan=plan) != factory_need:
        return None
    return surface


def automation_point_public_apply_allowed(plan: Any) -> bool:
    ops = [
        op for op in getattr(plan, "operations", [])
        if getattr(op, "enabled", True) and op.type == ADD_AUTOMATION_POINT_OPERATION
    ]
    if not ops:
        return False
    return all(proved_automation_point_surface(op, plan=plan) is not None for op in ops)


def automation_point_public_apply_refusal(*, loaded_bridge_sha256: Any = None) -> str:
    del loaded_bridge_sha256
    return (
        "Official addAutomationPoint public apply is refused before any write: "
        "entity-level project.deleteObject recovery is not proved for this "
        "proved EventMixerMaster volume or event macros Pitch surface. Invented "
        "property ranges, caller-declared Timeline ranges, instrument or "
        "group-track bus pitch, and fade object deletion are not accepted."
    )


def verify_automation_point_readback(created: dict[str, Any], *, position: float, value: float) -> None:
    if created.get("entity") != AUTOMATION_POINT_ENTITY or created.get("isValid") is not True:
        raise ValueError("automation point readback is not a live AutomationPoint")
    if "position" in created and float(created["position"]) != float(position):
        raise ValueError("automation point position readback does not match the official write")
    if "value" in created and float(created["value"]) != float(value):
        raise ValueError("automation point value readback does not match the official write")



def official_timeline_extent_from_census(payload: dict[str, Any]) -> dict[str, Any]:
    """Invert official 23.1 Timeline range from a bounded modules/markers census."""
    if not isinstance(payload, dict) or payload.get("ok") is not True:
        return {"ok": False, "reason": (payload or {}).get("reason") or "official Timeline census is missing"}
    if payload.get("unbounded_findInstances") is True:
        return {"ok": False, "reason": "official Timeline census must not use unbounded findInstances"}
    try:
        modules_length = int(payload.get("modules_length"))
        markers_length = int(payload.get("markers_length"))
    except (TypeError, ValueError):
        return {"ok": False, "reason": "official Timeline census lengths are unreadable"}
    if modules_length > TIMELINE_CONTENT_BUDGET or markers_length > TIMELINE_CONTENT_BUDGET:
        return {"ok": False, "reason": "official Timeline census exceeded the content budget"}
    modules = payload.get("modules")
    markers = payload.get("markers")
    if type(modules) is not list or type(markers) is not list:
        return {"ok": False, "reason": "official Timeline census is incomplete"}
    if len(modules) != modules_length or len(markers) != markers_length:
        return {"ok": False, "reason": "official Timeline census is incomplete"}
    rightmost = OFFICIAL_TIMELINE_MINIMUM
    for item in modules:
        if type(item) is not dict:
            return {"ok": False, "reason": "official Timeline module census is incomplete"}
        try:
            start = float(item["start"])
            length = float(item["length"])
        except (KeyError, TypeError, ValueError):
            return {"ok": False, "reason": "official Timeline module start/length are unreadable"}
        if not math.isfinite(start) or not math.isfinite(length):
            return {"ok": False, "reason": "official Timeline module start/length are unreadable"}
        rightmost = max(rightmost, start + length)
    for item in markers:
        if type(item) is not dict:
            return {"ok": False, "reason": "official Timeline marker census is incomplete"}
        try:
            position = float(item["position"])
        except (KeyError, TypeError, ValueError):
            return {"ok": False, "reason": "official Timeline marker position is unreadable"}
        if not math.isfinite(position):
            return {"ok": False, "reason": "official Timeline marker position is unreadable"}
        extent = position
        if "length" in item and item.get("length") is not None:
            try:
                length = float(item["length"])
            except (TypeError, ValueError):
                return {"ok": False, "reason": "official Timeline region length is unreadable"}
            if not math.isfinite(length):
                return {"ok": False, "reason": "official Timeline region length is unreadable"}
            extent = position + length
        rightmost = max(rightmost, extent)
    return {
        "ok": True,
        "official_minimum": OFFICIAL_TIMELINE_MINIMUM,
        "official_maximum": rightmost,
        "official_source": OFFICIAL_TIMELINE_RANGE_SOURCE,
        "modules_length": modules_length,
        "markers_length": markers_length,
        "unbounded_findInstances": False,
    }


def official_js_timeline_extent() -> str:
    """Bounded official Timeline.modules and Timeline.markers extent. No findInstances, no dump."""
    budget = str(TIMELINE_CONTENT_BUDGET)
    return (
        "function officialTimelineExtent(timeline){"
        "var budget=" + budget + ";"
        "if(!timeline||!timeline.isValid||String(timeline.entity)!=='Timeline')"
        " return {ok:false,reason:'TIMELINE_MISSING'};"
        "var mods=timeline.modules, marks=timeline.markers;"
        "var mlen=(mods&&typeof mods.length==='number')?mods.length:0;"
        "var klen=(marks&&typeof marks.length==='number')?marks.length:0;"
        "if(mlen>budget||klen>budget)"
        " return {ok:false,reason:'TIMELINE_CONTENT_BUDGET_EXCEEDED',modules_length:mlen,markers_length:klen,unbounded_findInstances:false};"
        "var modules=[], markers=[], i;"
        "for(i=0;i<mlen;i++){"
        "var m=mods[i];"
        "if(!m||!m.isValid) return {ok:false,reason:'INCOMPLETE_OFFICIAL_TIMELINE_CENSUS',modules_length:mlen,markers_length:klen,unbounded_findInstances:false};"
        "if(typeof m.start!=='number'||typeof m.length!=='number'||!isFinite(m.start)||!isFinite(m.length))"
        " return {ok:false,reason:'INCOMPLETE_OFFICIAL_TIMELINE_CENSUS',modules_length:mlen,markers_length:klen,unbounded_findInstances:false};"
        "modules.push({id:String(m.id||''),entity:String(m.entity||''),start:m.start,length:m.length,extent:m.start+m.length});"
        "}"
        "for(i=0;i<klen;i++){"
        "var k=marks[i];"
        "if(!k||!k.isValid||typeof k.position!=='number'||!isFinite(k.position))"
        " return {ok:false,reason:'INCOMPLETE_OFFICIAL_TIMELINE_CENSUS',modules_length:mlen,markers_length:klen,unbounded_findInstances:false};"
        "var extent=k.position, length=null;"
        "if(k.length!==undefined&&k.length!==null){"
        "if(typeof k.length!=='number'||!isFinite(k.length))"
        " return {ok:false,reason:'INCOMPLETE_OFFICIAL_TIMELINE_CENSUS',modules_length:mlen,markers_length:klen,unbounded_findInstances:false};"
        "length=k.length; extent=k.position+k.length;"
        "}"
        "markers.push({id:String(k.id||''),entity:String(k.entity||''),position:k.position,length:length,extent:extent});"
        "}"
        "return {ok:true,modules_length:mlen,markers_length:klen,modules:modules,markers:markers,unbounded_findInstances:false};}"
    )


def official_apply_timeline_automation_point(adapter, op, data, *, expected_identity):
    """Official addAutomationPoint on event.timeline, range-checked from official 23.1 content."""
    from batchweaponiser.fmod.fmod_automation_factories import (
        _evaluate_official, _expected_identity, _identity_preamble,
    )

    event_id = data.get("event")
    curve_id = data.get("curve")
    if not isinstance(event_id, str) or not event_id:
        raise ValueError("add_automation_point requires the this-plan Event id")
    if not isinstance(curve_id, str) or not curve_id:
        raise ValueError("add_automation_point requires the this-plan AutomationCurve id")
    if data.get("parameter") != PARAMETER_TIMELINE:
        raise ValueError("timeline add_automation_point requires parameter timeline")
    position = data.get("position")
    value = data.get("value")
    contract = official_point_property_contract(data)
    if contract.get("admitted") is not True:
        raise ValueError("value is outside the official property range")
    if type(position) is bool or type(position) not in (int, float) or not math.isfinite(position):
        raise ValueError("position must be a finite number")
    if float(position) < OFFICIAL_TIMELINE_MINIMUM:
        raise ValueError("Timeline position must be at least the official Timeline minimum of 0")
    expected = _expected_identity(expected_identity)
    expected.update({
        "event_id": event_id,
        "curve_id": curve_id,
        "position": float(position),
        "value": float(value),
        "timeline_min": OFFICIAL_TIMELINE_MINIMUM,
        "content_budget": TIMELINE_CONTENT_BUDGET,
        "property_kind": contract["kind"],
        "official_value_min": contract["minimum"],
        "official_value_max": contract["maximum"],
    })
    script = (
        "(function(){" + _identity_preamble(expected) +
        official_js_timeline_extent() +
        "var ev=studio.project.lookup(expected.event_id);"
        "if(!ev||!ev.isValid||String(ev.entity)!=='Event') throw new Error('HOST_EVENT_MISMATCH');"
        "var timeline=ev.timeline;"
        "var census=officialTimelineExtent(timeline);"
        "if(!census||census.ok!==true) return JSON.stringify({ok:false,error:census&&census.reason||'TIMELINE_EXTENT_UNREADABLE',census:census});"
        "var rightmost=0, i;"
        "for(i=0;i<(census.modules||[]).length;i++){ if(census.modules[i].extent>rightmost) rightmost=census.modules[i].extent; }"
        "for(i=0;i<(census.markers||[]).length;i++){ if(census.markers[i].extent>rightmost) rightmost=census.markers[i].extent; }"
        "if(rightmost<expected.timeline_min) rightmost=expected.timeline_min;"
        "if(expected.position<expected.timeline_min||expected.position>rightmost)"
        " return JSON.stringify({ok:false,error:'POSITION_OUTSIDE_OFFICIAL_TIMELINE_RANGE',census:census,position:expected.position,official_minimum:expected.timeline_min,official_maximum:rightmost});"
        "var curve=studio.project.lookup(expected.curve_id);"
        "if(!curve||!curve.isValid||String(curve.entity)!=='AutomationCurve')"
        " throw new Error('CURVE_MISSING');"
        "if(typeof curve.addAutomationPoint!=='function') throw new Error('ADD_AUTOMATION_POINT_NOT_A_FUNCTION');"
        ) + official_js_property_value_guard() + (
        "var ret=curve.addAutomationPoint(expected.position, expected.value);"
        "if(!ret||!ret.id) return JSON.stringify({ok:false,error:'factory returned no object',census:census,official_minimum:expected.timeline_min,official_maximum:rightmost});"
        "var created={id:String(ret.id),entity:String(ret.entity||''),isValid:!!ret.isValid,"
        "position:(ret.position===undefined?null:ret.position),"
        "value:(ret.value===undefined?null:ret.value)};"
        "return JSON.stringify({ok:true,created:created,census:census,"
        "official_minimum:expected.timeline_min,official_maximum:rightmost,"
        "official_call:'curve.addAutomationPoint(position, value)',"
        "official_volume_max_db:10,unbounded_findInstances:false});})()"
    )
    payload = _evaluate_official(adapter, script, kind="write")
    if not isinstance(payload, dict) or payload.get("ok") is not True:
        error = payload.get("error") if isinstance(payload, dict) else "official Timeline addAutomationPoint did not succeed"
        if isinstance(payload, dict) and payload.get("error") == "POSITION_OUTSIDE_OFFICIAL_TIMELINE_RANGE":
            error = (
                "POSITION_OUTSIDE_OFFICIAL_TIMELINE_RANGE: position "
                + str(payload.get("position"))
                + " is outside official Timeline range ["
                + str(payload.get("official_minimum"))
                + ", "
                + str(payload.get("official_maximum"))
                + "]"
            )
        raise ValueError(error)
    extent = official_timeline_extent_from_census(payload.get("census") or {})
    if extent.get("ok") is not True:
        raise ValueError(extent.get("reason") or "official Timeline extent could not be recomputed")
    official_max = payload.get("official_maximum")
    if official_max != extent["official_maximum"]:
        raise ValueError("official Timeline maximum readback does not match the census extent")
    if float(position) < extent["official_minimum"] or float(position) > extent["official_maximum"]:
        raise ValueError("position is outside the official Timeline range")
    created = payload.get("created")
    if not isinstance(created, dict) or not created.get("id") or created.get("isValid") is not True:
        raise ValueError("official addAutomationPoint did not return a valid object")
    if created.get("entity") != AUTOMATION_POINT_ENTITY:
        raise ValueError("official addAutomationPoint returned an unexpected entity")
    verify_automation_point_readback(created, position=float(position), value=float(value))
    return {
        "id": created["id"],
        "entity": created["entity"],
        "isValid": True,
        "position": created.get("position"),
        "value": created.get("value"),
        "official_call": payload.get("official_call"),
        "official_timeline_range": {
            "minimum": extent["official_minimum"],
            "maximum": extent["official_maximum"],
            "source": OFFICIAL_TIMELINE_RANGE_SOURCE,
        },
        "official_volume_property_source": OFFICIAL_VOLUME_PROPERTY_SOURCE,
        "recovery": "official_project_deleteObject_entity",
        "unbounded_findInstances": False,
    }


def official_apply_automation_point(adapter, op, data, *, expected_identity, parameter_path):
    """Identity-guarded official evaluate of addAutomationPoint. Not public admission."""
    from batchweaponiser.fmod.fmod_automation_factories import (
        _evaluate_official, _expected_identity, _identity_preamble,
        _relationship_members_js,
    )

    event_id = data.get("event")
    curve_id = data.get("curve")
    if not isinstance(event_id, str) or not event_id:
        raise ValueError("add_automation_point requires the this-plan Event id")
    if not isinstance(curve_id, str) or not curve_id:
        raise ValueError("add_automation_point requires the this-plan AutomationCurve id")
    if not is_official_parameter_preset_path(parameter_path):
        raise ValueError("add_automation_point requires an official ParameterPreset path")
    position = data.get("position")
    value = data.get("value")
    parameter_min = data.get("parameter_min")
    parameter_max = data.get("parameter_max")
    contract = official_point_property_contract(data)
    if contract.get("admitted") is not True:
        raise ValueError("value is outside the official property range")
    if type(position) is bool or type(position) not in (int, float) or not math.isfinite(position):
        raise ValueError("position must be a finite number")
    if type(parameter_min) is bool or type(parameter_min) not in (int, float):
        raise ValueError("parameter_min must be a finite number")
    if type(parameter_max) is bool or type(parameter_max) not in (int, float):
        raise ValueError("parameter_max must be a finite number")
    expected = _expected_identity(expected_identity)
    expected.update({
        "event_id": event_id,
        "curve_id": curve_id,
        "parameter_path": parameter_path,
        "position": float(position),
        "value": float(value),
        "parameter_min": float(parameter_min),
        "parameter_max": float(parameter_max),
        "property_kind": contract["kind"],
        "official_value_min": contract["minimum"],
        "official_value_max": contract["maximum"],
    })
    script = (
        "(function(){" + _identity_preamble(expected) +
        "var ev=studio.project.lookup(expected.event_id);"
        "if(!ev||!ev.isValid||String(ev.entity)!=='Event') throw new Error('HOST_EVENT_MISMATCH');"
        "var curve=studio.project.lookup(expected.curve_id);"
        "if(!curve||!curve.isValid||String(curve.entity)!=='AutomationCurve')"
        " throw new Error('CURVE_MISSING');"
        "if(typeof curve.addAutomationPoint!=='function') throw new Error('ADD_AUTOMATION_POINT_NOT_A_FUNCTION');"
        "var parameter=studio.project.lookup(expected.parameter_path);"
        "if(!parameter||!parameter.isValid||String(parameter.entity)!=='ParameterPreset')"
        " throw new Error('PARAMETER_MISSING');"
        "var gp=parameter.parameter;"
        "if(!gp||typeof gp.minimum!=='number'||typeof gp.maximum!=='number')"
        " throw new Error('PARAMETER_RANGE_UNREADABLE');"
        "if(gp.minimum!==expected.parameter_min||gp.maximum!==expected.parameter_max)"
        " throw new Error('PLAN_RANGE_DOES_NOT_MATCH_OFFICIAL_PARAMETER_MIN_MAX');"
        "if(expected.position<gp.minimum||expected.position>gp.maximum)"
        " throw new Error('POSITION_OUTSIDE_OFFICIAL_PARAMETER_RANGE');"
        ) + official_js_property_value_guard() + (
        "var ret=curve.addAutomationPoint(expected.position, expected.value);"
        "if(!ret||!ret.id) return JSON.stringify({ok:false,error:'factory returned no object'});"
        "var created={id:String(ret.id),entity:String(ret.entity||''),isValid:!!ret.isValid,"
        "position:(ret.position===undefined?null:ret.position),"
        "value:(ret.value===undefined?null:ret.value)};"
        "return JSON.stringify({ok:true,created:created,"
        "parameter:{id:String(parameter.id),entity:String(parameter.entity||''),"
        "minimum:gp.minimum,maximum:gp.maximum},"
        "official_call:'curve.addAutomationPoint(position, value)',"
        "official_volume_max_db:10});})()"
    )
    payload = _evaluate_official(adapter, script, kind="write")
    created = payload.get("created") if payload.get("ok") is True else None
    if not isinstance(created, dict) or not created.get("id") or created.get("isValid") is not True:
        raise ValueError(payload.get("error") or "official addAutomationPoint did not return a valid object")
    if created.get("entity") != AUTOMATION_POINT_ENTITY:
        raise ValueError("official addAutomationPoint returned an unexpected entity")
    verify_automation_point_readback(created, position=float(position), value=float(value))
    official_min = (payload.get("parameter") or {}).get("minimum")
    official_max = (payload.get("parameter") or {}).get("maximum")
    if official_min != float(parameter_min) or official_max != float(parameter_max):
        raise ValueError("official GameParameter range readback does not match the declared contract")
    return {
        "id": created["id"],
        "entity": created["entity"],
        "isValid": True,
        "position": created.get("position"),
        "value": created.get("value"),
        "official_call": payload.get("official_call"),
        "parameter": payload.get("parameter"),
        "official_volume_property_source": OFFICIAL_VOLUME_PROPERTY_SOURCE,
        "recovery": "official_project_deleteObject_entity",
    }


def official_delete_automation_point_entities(adapter, created, *, expected_identity, settle_seconds=2.0):
    """Entity-level official project.deleteObject of this-plan AutomationPoints."""
    from batchweaponiser.fmod.fmod_automation_factories import official_delete_proved_automation_factory_entities

    return official_delete_proved_automation_factory_entities(
        adapter, created, expected_identity=expected_identity, settle_seconds=settle_seconds,
    )


def official_apply_gameparameter_automation_curve(adapter, op, data, *, expected_identity, parameter_path):
    """Official Automator.addAutomationCurve(GameParameter) via ParameterPreset.parameter."""
    from batchweaponiser.fmod.fmod_automation_factories import (
        AUTOMATION_CURVE_ENTITY, _evaluate_official, _expected_identity,
        _identity_preamble, _relationship_members_js,
    )

    event_id = data.get("event")
    automator_id = data.get("automator")
    if not isinstance(event_id, str) or not event_id:
        raise ValueError("add_automation_curve requires the this-plan Event id")
    if not isinstance(automator_id, str) or not automator_id:
        raise ValueError("add_automation_curve requires the this-plan Automator id")
    if not is_official_parameter_preset_path(parameter_path):
        raise ValueError("GameParameter-axis add_automation_curve requires an official ParameterPreset path")
    expected = _expected_identity(expected_identity)
    expected.update({
        "event_id": event_id,
        "automator_id": automator_id,
        "parameter_path": parameter_path,
        "action": "add_automation_curve_gameparameter",
    })
    script = (
        "(function(){" + _identity_preamble(expected) +
        "var ev=studio.project.lookup(expected.event_id);"
        "if(!ev||!ev.isValid||String(ev.entity)!=='Event') throw new Error('HOST_EVENT_MISMATCH');"
        "var masterTrack=ev.masterTrack, mixerGroup=masterTrack?masterTrack.mixerGroup:null;"
        "if(!masterTrack||!masterTrack.isValid||!mixerGroup||!mixerGroup.isValid)"
        " throw new Error('HOST_STRUCTURE_MISSING');"
        "var automator=studio.project.lookup(expected.automator_id);"
        "if(!automator||!automator.isValid||String(automator.entity)!=='Automator')"
        " throw new Error('AUTOMATOR_MISSING');"
        "var owned=" + _relationship_members_js("mixerGroup", "automators") + ";"
        "var isOwned=false;for(var i=0;i<owned.length;i++){if(owned[i]===expected.automator_id)isOwned=true;}"
        "if(!isOwned) throw new Error('AUTOMATOR_NOT_ON_THIS_PLAN_EVENT');"
        "if(typeof automator.addAutomationCurve!=='function') throw new Error('ADD_AUTOMATION_CURVE_NOT_A_FUNCTION');"
        "var parameter=studio.project.lookup(expected.parameter_path);"
        "if(!parameter||!parameter.isValid||String(parameter.entity)!=='ParameterPreset')"
        " throw new Error('PARAMETER_MISSING');"
        "var gp=parameter.parameter;"
        "if(!gp||!gp.isValid) throw new Error('GAMEPARAMETER_MISSING');"
        "var ret=automator.addAutomationCurve(gp);"
        "if(!ret||!ret.id) return JSON.stringify({ok:false,error:'factory returned no object'});"
        "var created={id:String(ret.id),entity:String(ret.entity||''),isValid:!!ret.isValid};"
        "var members=" + _relationship_members_js("automator", "automationCurves") + ";"
        "var member=false;for(var j=0;j<members.length;j++){if(members[j]===created.id)member=true;}"
        "return JSON.stringify({ok:true,created:created,membership:{owner_id:String(automator.id),"
        "owner_entity:String(automator.entity||''),relationship:'automationCurves',member:member,members:members},"
        "parameter:{id:String(parameter.id),gameparameter_id:String(gp.id),"
        "minimum:(typeof gp.minimum==='number'?gp.minimum:null),"
        "maximum:(typeof gp.maximum==='number'?gp.maximum:null)},"
        "official_call:'automator.addAutomationCurve(parameter.parameter)'});})()"
    )
    payload = _evaluate_official(adapter, script, kind="write")
    created = payload.get("created") if payload.get("ok") is True else None
    if not isinstance(created, dict) or not created.get("id") or created.get("isValid") is not True:
        raise ValueError(payload.get("error") or "official GameParameter addAutomationCurve did not return a valid object")
    if created.get("entity") != AUTOMATION_CURVE_ENTITY:
        raise ValueError("official GameParameter addAutomationCurve returned an unexpected entity")
    membership = payload.get("membership") or {}
    if membership.get("member") is not True:
        raise ValueError("official GameParameter addAutomationCurve readback did not observe expected membership")
    return {
        "id": created["id"],
        "entity": created["entity"],
        "isValid": True,
        "official_call": payload.get("official_call"),
        "membership": membership,
        "parameter": payload.get("parameter"),
        "recovery": "official_project_deleteObject_entity",
        "axis": "gameparameter",
    }



@dataclass
class AutomationPointApplyContext:
    plan: Any
    expected_identity: dict[str, Any] | None


def refuse_unproved_automation_point_apply() -> None:
    raise FmodApplyRefused(
        automation_point_public_apply_refusal(),
        phase="automation_point_recovery_unproved", confirmation=None,
        public_execution_qualified=False,
        writes_may_have_applied=False, state_uncertain=False,
    )


def apply_automation_point_operation(
    adapter: Any, op: Any, data: dict[str, Any], ctx: AutomationPointApplyContext,
) -> Any:
    """Public Apply evaluate for a live-proved add_automation_point operation.

    Unproved surfaces must be refused by the caller before operation-data
    substitution. Official addAutomationPoint JS is not rewritten here.
    """
    surface = proved_automation_point_surface(op, plan=ctx.plan)
    if surface is None:
        refuse_unproved_automation_point_apply()
    try:
        if surface in TIMELINE_AUTOMATION_POINT_SURFACES:
            return official_apply_timeline_automation_point(
                adapter, op, data, expected_identity=ctx.expected_identity,
            )
        return official_apply_automation_point(
            adapter, op, data, expected_identity=ctx.expected_identity,
            parameter_path=data.get("parameter"),
        )
    except Exception as exc:
        raise FmodApplyRefused(
            str(exc),
            phase="automation_point_official_evaluate",
            confirmation=None,
            public_execution_qualified=False,
            writes_may_have_applied=True,
            state_uncertain=True,
        ) from exc
