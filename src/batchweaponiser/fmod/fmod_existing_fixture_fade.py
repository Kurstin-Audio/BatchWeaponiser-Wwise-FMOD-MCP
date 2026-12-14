"""Existing-fade modify/restore via official two-point setFade* geometry replay.

Admission is by verifiable qualifications, not by the word "fixture": official
Sound entity type, this-plan Event/Sound refs, official owner/point identity at
capture, and a canonical official two-point setFade* image that can be inverted
to length and curveShape from AutomationPoint properties. Isolated this-plan
objects are the validation vehicle. This surface does not touch user Events,
and it must not treat Event deleteObject as the recovery of a fade modification.

Official 2.03 contracts used here (manual + entity.document + controlled
fixture replay, 2026-11-22):
- Sound.setFadeInCurve / setFadeOutCurve(length, optional curveShape)
- Sound.start / Sound.length, Sound.fadeInCurve / fadeOutCurve
- FadeCurve.startPoint / endPoint / fadeInOwner / fadeOutOwner / relatedModule
- AutomationPoint.position, value, curveShape, isSCurve and the start/end owner
  relationships

FadeCurve still has no official length or curveShape property. Live official
grids proved that the canonical setFade* image can be inverted without a
creating journal: length is abs(end.position-start.position), official shape is
startPoint.curveShape, endPoint.curveShape is 0, fade-in starts at Sound.start
with values 0 then 1, fade-out ends at Sound.start+Sound.length with values 1
then 0, and isSCurve is false. Restore replays those derived arguments with
explicit curveShape. Object ids may change after setFade*; restore is proved
by official relationships and point property values while the Event is valid.

Whether the original setFade* call omitted curveShape is not uniquely
recoverable when the official default equals an explicit value (observed at
lengths 0.5, 1.0, and 1.5 versus explicit -1). Geometry restore uses the
numeric startPoint.curveShape, which is sufficient for homomorphism.

Out-of-image official fields stay refused: isSCurve true, end.curveShape not 0,
values or positions outside the canonical image, and any custom geometry.
Official FadeCurve members can be completely enumerated: entity.relationships
is the named official relationship schema, instance destinations are read
through ManagedObject.relationships, and AutomationPoint.findInstances({
searchContext}) is confined to a Sound or Event (live 2.03.14 evidence:
searchContext on a FadeCurve is not a tight child filter and can also
return sibling fade points in the same Event). Completeness is the
owner-bound set startPointOwner/endPointOwner == FadeCurve.id, which must
equal exactly the official startPoint and endPoint ids. Start/end readback
alone does not prove the curve has only two official points. If the census
is incomplete, throws, or finds extra owner-bound or unknown members, the
write is refused. There is still no official rebuild, add, copy, clone, or
serialize API for extra fade points. Length 0 is not a restore. Child
deleteObject is forbidden (crash 149). Timeline/pitch add-points are not
implemented here.
"""
from __future__ import annotations

import json
import struct
from typing import Any

from batchweaponiser.fmod.fmod_automation_factories import _evaluate_official, _expected_identity, _identity_preamble
from batchweaponiser.fmod.fmod_fade_curves import (
    FADE_METHODS,
    FADE_RELATIONSHIPS,
    official_curve_shape_is_legal,
    official_recover_this_plan_fade_by_event_delete,
    proved_this_plan_fade_surface,
    validate_this_plan_fade_request,
)

EXISTING_FIXTURE_FADE_SETFADE_RESTORE_PROVED = False
EXISTING_FIXTURE_FADE_IN_PROGRAMMERSOUND_SETFADE = (
    "existing_fixture_programmer_sound_fade_in_official_setfade_restore"
)
EXISTING_FIXTURE_FADE_OUT_PROGRAMMERSOUND_SETFADE = (
    "existing_fixture_programmer_sound_fade_out_official_setfade_restore"
)
# Official 2.03.14 Project.Model.Sound types. setFadeInCurve / setFadeOutCurve
# are Sound extension methods. FadeCurve is a ManagedObject, not an AutomationCurve.
OFFICIAL_FADE_SOUND_ENTITIES = frozenset({
    "CommandSound",
    "EventSound",
    "MultiSound",
    "PluginSound",
    "ProgrammerSound",
    "SilenceSound",
    "SingleSound",
    "Sound",
    "SoundScatterer",
})
# Only this-plan create operations whose official entity is a Sound are used
# as the creating identity. Public apply companions stay limited to the
# live-proved ProgrammerSound path.
THIS_PLAN_SOUND_CREATE_TO_ENTITY = {
    "add_timeline_programmer_sound": "ProgrammerSound",
}
EXISTING_FADE_MODIFY_TYPES = {
    "set_existing_fade_in_curve": "in",
    "set_existing_fade_out_curve": "out",
    # Compatibility aliases; admission does not depend on the "fixture" name.
    "set_existing_fixture_fade_in_curve": "in",
    "set_existing_fixture_fade_out_curve": "out",
}
EXISTING_FADE_POINT_PROPERTY_TYPES = {
    "set_existing_fade_in_point_properties": "in",
    "set_existing_fade_out_point_properties": "out",
}
EXISTING_FIXTURE_FADE_OPERATIONS = {**EXISTING_FADE_MODIFY_TYPES, **EXISTING_FADE_POINT_PROPERTY_TYPES}
JOURNALED_EXISTING_FADE_SETFADE_RESTORE_PROVED = False
# Scope-bound only. These constants are not a global grant, and the False
# value is not a missing-user-authorization gate. Mechanical admission is
# decided by official two-point qualifications, owners, first pre-image,
# range, and a scoped token that names the exact objects.
CANONICAL_OFFICIAL_SETFADE_POINT_RESTORE_PROVED = False
OUT_OF_PLAN_EXISTING_FADE_WRITE_AUTHORIZED = False
MECHANICAL_EXISTING_FADE_IN_PROGRAMMERSOUND_SETFADE = (
    "mechanical_existing_programmer_sound_fade_in_official_setfade_restore"
)
MECHANICAL_EXISTING_FADE_OUT_PROGRAMMERSOUND_SETFADE = (
    "mechanical_existing_programmer_sound_fade_out_official_setfade_restore"
)
CANONICAL_POINT_NEARLY = 1e-9
THIS_PLAN_FADE_OPERATIONS = {
    "set_this_plan_fade_in_curve": "in",
    "set_this_plan_fade_out_curve": "out",
}
OFFICIAL_POINT_PROPERTIES = ("position", "value", "curveShape", "isSCurve")
PREIMAGE_POINT_BUDGET = 4
OFFICIAL_FADECURVE_RELATIONSHIP_NAMES = frozenset({
    "startPoint",
    "endPoint",
    "fadeInOwner",
    "fadeOutOwner",
    "relatedModule",
})
OFFICIAL_FADECURVE_POINT_RELATIONSHIP_NAMES = frozenset({"startPoint", "endPoint"})
FADE_POINT_CENSUS_BUDGET = 64


class ExistingFixtureFadeRefused(ValueError):
    """A legally refused existing-fixture fade capture, modify, or restore."""

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.details = details or {}


def _finite_number(value: Any, label: str, *, allow_negative: bool) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(label + " must be a finite number")
    number = float(value)
    if number != number or number in (float("inf"), float("-inf")):
        raise ValueError(label + " must be a finite number")
    if not allow_negative and number < 0:
        raise ValueError(label + " must be a non-negative finite number")
    return number


def _guid(value: Any) -> str:
    text = str(value or "").strip()
    if not (text.startswith("{") and text.endswith("}") and len(text) >= 38):
        raise ExistingFixtureFadeRefused("existing-fixture fade requires an official object id")
    return text


def validate_existing_fixture_fade_request(data: dict[str, Any], *, side: str) -> dict[str, Any]:
    if side not in {"in", "out"}:
        raise ValueError("fade side must be in or out")
    if type(data) is not dict:
        raise ValueError("existing-fixture fade request must be an object")
    allowed = {
        "ref", "event", "length", "curve_shape", "expected_fade_presence",
        "id", "type", "declared_targets", "touches_metadata", "touches_disk", "enabled",
    }
    unknown = set(data) - allowed
    unofficial = unknown & {
        "points", "curve", "curve_points", "fade_points", "coordinates", "values",
        "automation_points", "duplicate_points",
    }
    if unofficial:
        raise ValueError(
            "Official 2.03 fade curves use length and optional curveShape only; "
            "point/coordinate payloads are refused: " + ", ".join(sorted(unofficial))
        )
    if unknown:
        raise ValueError("unsupported existing-fixture fade fields: " + ", ".join(sorted(unknown)))
    if not data.get("ref") or not data.get("event"):
        raise ValueError("existing-fixture fade requires ref and event")
    length = _finite_number(data.get("length"), "length", allow_negative=False)
    if length == 0:
        raise ValueError("existing-fixture fade modify/restore refuses official length 0")
    shape = None
    omitted = "curve_shape" not in data
    if not omitted:
        shape = _finite_number(data["curve_shape"], "curve_shape", allow_negative=True)
        if not official_curve_shape_is_legal(shape):
            raise ValueError("official curveShape must be a finite number when provided")
    if data.get("expected_fade_presence") != "present":
        raise ValueError("existing-fixture fade modify requires expected_fade_presence present")
    return {
        "side": side,
        "relationship": FADE_RELATIONSHIPS[side],
        "method": FADE_METHODS[side],
        "length": length,
        "curve_shape": shape,
        "curve_shape_omitted": omitted,
        "expected_fade_presence": "present",
        "recovery_kind": "official_setfade_preimage_replay",
        "event_delete_is_recovery": False,
        "complete_object_identity_recovery": False,
    }


def _same_ref(left: Any, right: Any) -> bool:
    return str(left or "") == str(right or "") and bool(left) and bool(right)


def official_fade_sound_entity(entity: Any) -> str | None:
    name = str(entity or "")
    return name if name in OFFICIAL_FADE_SOUND_ENTITIES else None


def official_custom_fade_geometry_rebuild_supported() -> dict[str, Any]:
    """Custom point geometry has official readback, but no official rebuild API."""
    return {
        "official_readback_point_properties": True,
        "official_point_properties": list(OFFICIAL_POINT_PROPERTIES),
        "official_rebuild_custom_geometry": False,
        "supported": False,
        "fade_curve_is_automation_curve": False,
        "official_restore_path": "official_setfade_preimage_replay",
        "missing_official_interfaces": [
            "FadeCurve official document() has no length or curveShape property",
            "FadeCurve superEntities are [ManagedObject], not AutomationCurve, so AutomationCurve.addAutomationPoint is not an official FadeCurve writer",
            "Sound.setFadeInCurve/setFadeOutCurve take only length and optional curveShape and replace the curve; they do not accept point geometry",
        ],
        "reason": (
            "AutomationPoint position, value, curveShape, and isSCurve are officially readable. "
            "A canonical two-point official setFade* image can be inverted to length and "
            "startPoint.curveShape and replayed. Custom or user-edited geometry outside that "
            "image has no official rebuild, copy, clone, or serialize API."
        ),
    }



def official_managedobject_copy_clone_serialize_supported() -> dict[str, Any]:
    """Official 2.03.14 Project, Workspace, and ManagedObject pages have no copy API."""
    return {
        "supported": False,
        "official_project_copy": False,
        "official_managedobject_clone": False,
        "official_managedobject_duplicate": False,
        "official_managedobject_serialize": False,
        "official_fade_curve_copy": False,
        "reason": (
            "The official 2.03.14 scripting pages for project, ManagedObject, and workspace "
            "document create, deleteObject, lookup, save, dump, properties, and relationships; "
            "they do not document copy, clone, duplicate, or serialize of a FadeCurve or its points."
        ),
    }


def _nearly(left: Any, right: Any, eps: float = CANONICAL_POINT_NEARLY) -> bool:
    try:
        return abs(float(left) - float(right)) <= eps
    except (TypeError, ValueError):
        return left == right


def official_fade_geometry_from_preimage(preimage: dict[str, Any]) -> dict[str, Any]:
    points = _structural_points(preimage)
    geom = {"start": {}, "end": {}}
    for role, key in (("startPoint", "start"), ("endPoint", "end")):
        point = points[role]
        geom[key] = {name: point[name] for name in OFFICIAL_POINT_PROPERTIES}
    return geom


def official_sound_extent_from_preimage(preimage: dict[str, Any]) -> dict[str, Any] | None:
    sound = preimage.get("sound") if isinstance(preimage, dict) else None
    if not isinstance(sound, dict):
        return None
    try:
        start = float(sound["start"])
        length = float(sound["length"])
    except (KeyError, TypeError, ValueError):
        return None
    if start != start or length != length or length <= 0:
        return None
    return {"start": start, "length": length, "entity": sound.get("entity")}


def derive_canonical_setfade_from_official_points(
    geometry: dict[str, Any],
    *,
    sound_start: float,
    sound_length: float,
) -> dict[str, Any]:
    """Invert a canonical official two-point setFade* image. No journal required.

    Live official grids on 2.03.14 (2026-11-22) proved: length is the official
    point span; curveShape is startPoint.curveShape; endPoint.curveShape is 0;
    fade-in is aligned to Sound.start with values 0 then 1; fade-out is aligned
    to Sound.start+Sound.length with values 1 then 0; isSCurve is false.
    """
    if not isinstance(geometry, dict):
        return {"ok": False, "reason": "official fade geometry is missing"}
    start = geometry.get("start") if isinstance(geometry.get("start"), dict) else None
    end = geometry.get("end") if isinstance(geometry.get("end"), dict) else None
    if start is None or end is None:
        return {"ok": False, "reason": "official fade geometry requires start and end points"}
    try:
        start_pos = float(start["position"])
        end_pos = float(end["position"])
        start_value = float(start["value"])
        end_value = float(end["value"])
        start_shape = float(start["curveShape"])
        end_shape = float(end["curveShape"])
        sound_start = float(sound_start)
        sound_length = float(sound_length)
    except (KeyError, TypeError, ValueError):
        return {"ok": False, "reason": "official point or Sound extent properties are not numeric"}
    if sound_length <= 0:
        return {"ok": False, "reason": "official Sound.length is not a legal setFade domain"}
    if start.get("isSCurve") is True or end.get("isSCurve") is True:
        return {
            "ok": False,
            "irreversible_field": "isSCurve",
            "reason": "isSCurve true is outside the observed official setFade image",
        }
    if not _nearly(end_shape, 0):
        return {
            "ok": False,
            "irreversible_field": "endPoint.curveShape",
            "end_curve_shape": end_shape,
            "reason": "endPoint.curveShape is not 0; official setFade leaves the end shape at 0",
        }
    length = abs(end_pos - start_pos)
    if length <= 0 or length - sound_length > CANONICAL_POINT_NEARLY:
        return {
            "ok": False,
            "irreversible_field": "position",
            "length": length,
            "reason": "official point span is not a legal setFade length for this Sound.length",
        }
    fade_in = (
        _nearly(start_value, 0)
        and _nearly(end_value, 1)
        and _nearly(start_pos, sound_start)
    )
    fade_out = (
        _nearly(start_value, 1)
        and _nearly(end_value, 0)
        and _nearly(end_pos, sound_start + sound_length)
    )
    if fade_in == fade_out:
        field = "value" if not (fade_in or fade_out) and not (
            (_nearly(start_value, 0) and _nearly(end_value, 1))
            or (_nearly(start_value, 1) and _nearly(end_value, 0))
        ) else "position"
        return {
            "ok": False,
            "irreversible_field": field,
            "reason": (
                "official point positions or values are not the canonical setFade image "
                "for this Sound.start and Sound.length"
            ),
        }
    return {
        "ok": True,
        "side": "in" if fade_in else "out",
        "length": length,
        "curve_shape": start_shape,
        "curve_shape_omitted": False,
        "restore_from_official_points": True,
        "journal_required": False,
    }


def canonical_official_point_restore_eligibility(
    preimage: dict[str, Any],
    *,
    side: str | None = None,
    sound_start: float | None = None,
    sound_length: float | None = None,
) -> dict[str, Any]:
    """Qualification for canonical official-point restore. Not a user-Event write grant."""
    extent = official_sound_extent_from_preimage(preimage) or {}
    if sound_start is None:
        sound_start = extent.get("start")
    if sound_length is None:
        sound_length = extent.get("length")
    if sound_start is None or sound_length is None:
        return {"ok": False, "reason": "official Sound.start and Sound.length are required to invert setFade geometry"}
    try:
        geometry = official_fade_geometry_from_preimage(preimage)
    except ExistingFixtureFadeRefused as exc:
        return {"ok": False, "reason": str(exc)}
    derived = derive_canonical_setfade_from_official_points(
        geometry, sound_start=sound_start, sound_length=sound_length,
    )
    if derived.get("ok") is not True:
        return derived
    if side is not None and derived.get("side") != side:
        return {
            "ok": False,
            "irreversible_field": "position",
            "reason": "derived setFade side does not match the requested fade relationship",
        }
    sound = preimage.get("sound") if isinstance(preimage, dict) else None
    entity = official_fade_sound_entity((sound or {}).get("entity"))
    if entity is None:
        return {"ok": False, "reason": "official fade Sound entity is not a documented setFade host"}
    census = official_preimage_point_census(preimage)
    if census.get("ok") is not True:
        return {
            "ok": False,
            "blockage": census.get("blockage") or "incomplete_official_point_census",
            "reason": census.get("reason") or "official fade point census is incomplete",
            "point_census": census,
        }
    return {
        **derived,
        "ok": True,
        "sound_entity": entity,
        "sound_start": float(sound_start),
        "sound_length": float(sound_length),
        "out_of_plan_write_authorized": OUT_OF_PLAN_EXISTING_FADE_WRITE_AUTHORIZED,
        "admission": "canonical_official_setfade_points",
        "point_census": census,
        "exactly_two_official_points": True,
    }


def official_js_fade_sound_entity_guard() -> str:
    names = ",".join(json.dumps(name) for name in sorted(OFFICIAL_FADE_SOUND_ENTITIES))
    return (
        "var officialFadeSounds=[" + names + "];"
        "if(!snd||!snd.isValid||officialFadeSounds.indexOf(String(snd.entity))<0) "
        "throw new Error('FADE_SOUND_MISSING');"
    )


def journaled_existing_fade_qualifications(op, plan=None) -> dict[str, Any] | None:
    """Return verifiable admission facts, or None. Not gated on the word fixture."""
    typ = getattr(op, "type", None)
    side = EXISTING_FADE_MODIFY_TYPES.get(typ) or EXISTING_FADE_POINT_PROPERTY_TYPES.get(typ)
    if side is None or plan is None:
        return None
    try:
        if typ in EXISTING_FADE_POINT_PROPERTY_TYPES:
            request = validate_existing_fade_point_property_request(getattr(op, "data", None) or {}, side=side)
        else:
            request = validate_existing_fixture_fade_request(getattr(op, "data", None) or {}, side=side)
    except ValueError:
        return None
    data = getattr(op, "data", None) or {}
    from batchweaponiser.fmod.fmod_fade_curves import _operation_ref_id
    from batchweaponiser.fmod.fmod_plan import is_operation_ref
    if not is_operation_ref(data.get("ref")) or not is_operation_ref(data.get("event")):
        return None
    ops = {item.id: item for item in (getattr(plan, "operations", None) or []) if getattr(item, "id", None)}
    sound_op = ops.get(_operation_ref_id(data.get("ref")) or "")
    event_op = ops.get(_operation_ref_id(data.get("event")) or "")
    if event_op is None or getattr(event_op, "type", None) != "create_event":
        return None
    sound_entity = THIS_PLAN_SOUND_CREATE_TO_ENTITY.get(getattr(sound_op, "type", None) if sound_op is not None else None)
    if official_fade_sound_entity(sound_entity) is None:
        return None
    if typ in EXISTING_FADE_POINT_PROPERTY_TYPES:
        return {
            **request,
            "sound_entity": sound_entity,
            "this_plan_event_ref": True,
            "this_plan_sound_ref": True,
            "journaled_official_setfade_preimage": False,
            "journal_required": False,
            "custom_geometry_rebuild": False,
            "event_delete_is_recovery": False,
            "admission": "official_two_point_property_writeback",
            "recovery_kind": "official_point_property_writeback",
        }
    found_source = False
    qualified: dict[str, Any] | None = None
    for prior in getattr(plan, "operations", []) or []:
        if prior is op:
            break
        prior_side = THIS_PLAN_FADE_OPERATIONS.get(getattr(prior, "type", None))
        if prior_side != side:
            continue
        prior_data = getattr(prior, "data", None) or {}
        if not _same_ref(prior_data.get("ref"), data.get("ref")):
            continue
        if not _same_ref(prior_data.get("event"), data.get("event")):
            continue
        if proved_this_plan_fade_surface(prior, plan=plan) is None:
            return None
        try:
            source = validate_this_plan_fade_request(prior_data, side=side)
        except ValueError:
            return None
        if source.get("length_zero_used") is True or float(source["length"]) <= 0:
            return None
        sound_length = (getattr(sound_op, "data", None) or {}).get("length_seconds") if sound_op is not None else None
        try:
            sound_length = float(sound_length)
        except (TypeError, ValueError):
            return None
        if sound_length <= 0 or float(source["length"]) > sound_length or float(request["length"]) > sound_length:
            return None
        found_source = True
        qualified = {
            **request,
            "sound_entity": sound_entity,
            "source_length": source["length"],
            "source_curve_shape": source.get("curve_shape"),
            "source_curve_shape_omitted": source.get("curve_shape_omitted") is True,
            "official_sound_length": sound_length,
            "this_plan_event_ref": True,
            "this_plan_sound_ref": True,
            "journaled_official_setfade_preimage": True,
            "custom_geometry_rebuild": False,
            "event_delete_is_recovery": False,
            "admission": "journaled_official_setfade_preimage",
        }
    if not found_source or qualified is None:
        return None
    return qualified


def _existing_objects_fields(authorization_scope) -> dict[str, set[str]]:
    if not isinstance(authorization_scope, dict):
        return {}
    rows = authorization_scope.get("existing_objects") or []
    fields: dict[str, set[str]] = {}
    for row in rows:
        if not isinstance(row, dict) or not row.get("ref"):
            continue
        fields.setdefault(str(row["ref"]), set()).update(str(item) for item in (row.get("allowed_fields") or []))
    return fields


def official_existing_object_id(value: Any) -> str | None:
    """An official object id, not a same-plan operation reference."""
    from batchweaponiser.fmod.fmod_plan import is_operation_ref, is_plan_ref
    if is_operation_ref(value) or not is_plan_ref(value):
        return None
    try:
        return _guid(value)
    except ExistingFixtureFadeRefused:
        return None


def mechanical_existing_fade_qualifications(
    op, plan=None, authorization_scope=None,
) -> dict[str, Any] | None:
    """Admit by official two-point qualifications and a scoped token, not plan names.

    Offline admission checks official ids, request shape, and (when supplied)
    authorization_scope.existing_objects. Live apply still captures the official
    first pre-image and refuses non-canonical geometry, owner drift, read
    failure, or identity mismatch. The False global write flag is not a gate.
    """
    typ = getattr(op, "type", None)
    side = EXISTING_FADE_MODIFY_TYPES.get(typ) or EXISTING_FADE_POINT_PROPERTY_TYPES.get(typ)
    if side is None:
        return None
    try:
        if typ in EXISTING_FADE_POINT_PROPERTY_TYPES:
            request = validate_existing_fade_point_property_request(getattr(op, "data", None) or {}, side=side)
        else:
            request = validate_existing_fixture_fade_request(getattr(op, "data", None) or {}, side=side)
    except ValueError:
        return None
    data = getattr(op, "data", None) or {}
    sound_id = official_existing_object_id(data.get("ref"))
    event_id = official_existing_object_id(data.get("event"))
    if sound_id is None or event_id is None:
        return None
    qualified = {
        **request,
        "event_id": event_id,
        "sound_id": sound_id,
        "this_plan_event_ref": False,
        "this_plan_sound_ref": False,
        "journaled_official_setfade_preimage": False,
        "journal_required": False,
        "canonical_official_points": True,
        "custom_geometry_rebuild": False,
        "event_delete_is_recovery": False,
        "out_of_plan_write_authorized": OUT_OF_PLAN_EXISTING_FADE_WRITE_AUTHORIZED,
        "admission": "canonical_official_setfade_points_scoped",
        "scoped_existing_objects": None,
    }
    if authorization_scope is not None:
        fields = _existing_objects_fields(authorization_scope)
        relationship = request["relationship"]
        if relationship not in fields.get(str(data.get("ref") or ""), set()):
            return None
        if str(data.get("event") or "") not in fields:
            return None
        qualified["scoped_existing_objects"] = True
    return qualified


def official_extra_fade_points_rebuild_supported() -> dict[str, Any]:
    """Official FadeCurve point members can be enumerated; extra points cannot be rebuilt."""
    return {
        "supported": False,
        "official_start_end_readback": True,
        "official_complete_member_enumeration": True,
        "official_midpoint_reader": True,
        "official_rebuild_extra_points": False,
        "official_midpoint_writer": False,
        "findInstances_searchContext_on_FadeCurve_is_tight_child_filter": False,
        "reason": (
            "Official 2.03.14 FadeCurve entity.relationships is a named map of the "
            "complete official relationship schema (startPoint, endPoint, fadeInOwner, "
            "fadeOutOwner, relatedModule). Only startPoint and endPoint are "
            "ToOne AutomationPoint members. AutomationPoint.findInstances({searchContext}) "
            "is official and bounded to a Sound or Event, but searchContext on a "
            "FadeCurve is not a tight child filter and can return sibling fade points. "
            "The complete official point set is the findInstances result owner-bound "
            "by startPointOwner/endPointOwner to that FadeCurve, and it must equal "
            "exactly those two official destinations. There is no official ToMany "
            "point collection, addAutomationPoint, copy, clone, or serialize API "
            "that can rebuild extra fade points."
        ),
    }


def official_js_fade_point_census() -> str:
    """Bounded official member and point census. Never calls findInstances without searchContext."""
    return (
        "function censusOwnKeys(obj,budget){var keys=[];if(!obj||typeof obj!=='object')return keys;"
        "for(var k in obj){if(Object.prototype.hasOwnProperty.call(obj,k))keys.push(String(k));if(keys.length>=budget)break;}"
        "keys.sort();return keys;}"
        "function censusSchemaRels(entity){var rels=entity&&entity.relationships;"
        "var relType=(rels===null||rels===undefined)?String(rels):typeof rels;"
        "if(!rels||typeof rels!=='object')return {ok:false,reason:'ENTITY_RELATIONSHIPS_UNREADABLE',relType:relType,keys:[],items:[]};"
        "var keys=censusOwnKeys(rels,32);var items=[];"
        "for(var i=0;i<keys.length;i++){var rel=rels[keys[i]];"
        "items.push({name:keys[i],"
        "cardinality:(rel&&rel.cardinality!==undefined)?String(rel.cardinality):null,"
        "destinationType:(rel&&rel.destinationType!==undefined)?String(rel.destinationType):null});}"
        "return {ok:true,relType:relType,keys:keys,items:items};}"
        "function censusParseDocumentNames(doc){var names=[],re=/relationship name:\\s*([^,\\n]+)/g,m,guard=0;"
        "if(typeof doc!=='string')return names;while((m=re.exec(doc))&&guard++<32){names.push(String(m[1]).trim());}return names;}"
        "function censusDest(d){if(!d)return null;return {id:d.id?String(d.id):null,entity:d.entity?String(d.entity):null,isValid:!!d.isValid};}"
        "function censusInstanceRel(obj,name){var map=obj&&obj.relationships;var rel=map?map[name]:null;"
        "if(!rel)return {name:name,present:false,cardinality:null,dest_count:0,destinations:[]};"
        "var dests=rel.destinations||[];var out=[];var max=typeof dests.length==='number'?Math.min(dests.length,16):0;"
        "for(var j=0;j<max;j++)out.push(censusDest(dests[j]));"
        "return {name:name,present:true,cardinality:(rel.cardinality!==undefined&&rel.cardinality!==null)?String(rel.cardinality):null,"
        "dest_count:typeof dests.length==='number'?dests.length:out.length,destinations:out};}"
        "function censusFindPoints(ctx){try{if(!ctx||ctx.isValid===false)return {ok:false,reason:'CONTEXT_INVALID',count:0,points:[],thrown:null};"
        "var arr=studio.project.model.AutomationPoint.findInstances({searchContext:ctx});"
        "if(!arr||typeof arr.length!=='number')return {ok:false,reason:'FINDINSTANCES_NOT_ARRAY',count:0,points:[],thrown:null};"
        "if(arr.length>" + str(FADE_POINT_CENSUS_BUDGET) + ")return {ok:false,reason:'FINDINSTANCES_OVER_BUDGET',count:arr.length,points:[],thrown:null};"
        "var points=[];for(var i=0;i<arr.length;i++){var p=arr[i];"
        "points.push({id:p&&p.id?String(p.id):null,entity:p?String(p.entity||''):null,isValid:!!(p&&p.isValid),"
        "startPointOwner:p&&p.startPointOwner&&p.startPointOwner.isValid?String(p.startPointOwner.id):null,"
        "endPointOwner:p&&p.endPointOwner&&p.endPointOwner.isValid?String(p.endPointOwner.id):null,"
        "automationCurve:p&&p.automationCurve&&p.automationCurve.isValid?String(p.automationCurve.id):null});}"
        "return {ok:true,reason:null,count:points.length,points:points,thrown:null,searchContext_kind:'sound'};}"
        "catch(e){return {ok:false,reason:'FINDINSTANCES_THROWN',count:0,points:[],thrown:String(e),searchContext_kind:'sound'};}}"
        "var fadeEntity=studio.project.model.FadeCurve;"
        "var schemaRels=censusSchemaRels(fadeEntity);"
        "var documentNames=censusParseDocumentNames(typeof fadeEntity.document==='function'?String(fadeEntity.document()):'');"
        "var censusNames=[],censusSeen={};var ci;"
        "for(ci=0;ci<(schemaRels.keys||[]).length;ci++){var sk=schemaRels.keys[ci];if(sk&&!censusSeen[sk]){censusSeen[sk]=true;censusNames.push(sk);}}"
        "for(ci=0;ci<documentNames.length;ci++){if(documentNames[ci]&&!censusSeen[documentNames[ci]]){censusSeen[documentNames[ci]]=true;censusNames.push(documentNames[ci]);}}"
        "var officialNames=['startPoint','endPoint','fadeInOwner','fadeOutOwner','relatedModule'];"
        "for(ci=0;ci<officialNames.length;ci++){if(!censusSeen[officialNames[ci]]){censusSeen[officialNames[ci]]=true;censusNames.push(officialNames[ci]);}}"
        "var instanceRels=[];for(ci=0;ci<censusNames.length;ci++)instanceRels.push(censusInstanceRel(rel,censusNames[ci]));"
        "var findResult=censusFindPoints(sound);"
        "var pointCensus={ok:true,schema_ok:!!schemaRels.ok,schema_keys:schemaRels.keys||[],schema_items:schemaRels.items||[],"
        "document_relationship_names:documentNames,instance_relationships:instanceRels,"
        "findInstances:findResult,unbounded_findInstances:false,searchContext_kind:'sound'};"
    )


def complete_official_two_point_census(
    census: dict[str, Any] | None,
    *,
    fade_id: str,
    start_id: str,
    end_id: str,
) -> dict[str, Any]:
    """Admit only when official members are completely enumerated as exactly two points.

    Start/end readback alone is not sufficient. Journal and authorization scope
    cannot stand in for this census.
    """
    if not isinstance(census, dict):
        return {
            "ok": False,
            "blockage": "incomplete_official_point_census",
            "reason": (
                "official complete point census is required; start/end readback "
                "alone does not prove the FadeCurve has only two official points"
            ),
        }
    schema_keys = {str(name) for name in (census.get("schema_keys") or []) if name}
    document_names = {str(name) for name in (census.get("document_relationship_names") or []) if name}
    unknown_members = sorted((schema_keys | document_names) - OFFICIAL_FADECURVE_RELATIONSHIP_NAMES)
    missing_members = sorted(OFFICIAL_FADECURVE_RELATIONSHIP_NAMES - (schema_keys & document_names if document_names and schema_keys else schema_keys or document_names))
    if census.get("schema_ok") is False or not schema_keys or not document_names:
        return {
            "ok": False,
            "blockage": "incomplete_official_point_census",
            "reason": "official FadeCurve entity.relationships or document() members could not be read completely",
            "unknown_members": unknown_members,
            "missing_members": missing_members,
        }
    if unknown_members:
        return {
            "ok": False,
            "blockage": "unknown_official_fade_members",
            "reason": "FadeCurve official relationship schema contains unknown members: " + ", ".join(unknown_members),
            "unknown_members": unknown_members,
        }
    if schema_keys != OFFICIAL_FADECURVE_RELATIONSHIP_NAMES or document_names != OFFICIAL_FADECURVE_RELATIONSHIP_NAMES:
        return {
            "ok": False,
            "blockage": "incomplete_official_point_census",
            "reason": "official FadeCurve relationship schema does not match the complete documented member set",
            "schema_keys": sorted(schema_keys),
            "document_relationship_names": sorted(document_names),
            "missing_members": missing_members,
        }
    point_rel_ids: dict[str, list[str]] = {}
    extra_point_rels = []
    for rel in census.get("instance_relationships") or []:
        if not isinstance(rel, dict):
            continue
        name = str(rel.get("name") or "")
        dests = [d for d in (rel.get("destinations") or []) if isinstance(d, dict)]
        point_dests = [str(d.get("id") or "") for d in dests if d.get("entity") == "AutomationPoint" and d.get("id")]
        if name in OFFICIAL_FADECURVE_POINT_RELATIONSHIP_NAMES:
            if rel.get("cardinality") not in (None, "ToOne") or rel.get("dest_count") != 1 or len(point_dests) != 1:
                return {
                    "ok": False,
                    "blockage": "incomplete_official_point_census",
                    "reason": "official FadeCurve " + name + " must be a single ToOne AutomationPoint",
                    "relationship": rel,
                }
            point_rel_ids[name] = point_dests
        elif point_dests:
            extra_point_rels.append(name)
    if extra_point_rels:
        return {
            "ok": False,
            "blockage": "unknown_official_fade_members",
            "reason": "official FadeCurve relationships other than startPoint/endPoint carried AutomationPoint destinations: " + ", ".join(extra_point_rels),
            "unknown_members": extra_point_rels,
        }
    if set(point_rel_ids) != OFFICIAL_FADECURVE_POINT_RELATIONSHIP_NAMES:
        return {
            "ok": False,
            "blockage": "incomplete_official_point_census",
            "reason": "official startPoint and endPoint destinations were not completely readable",
            "point_relationships": point_rel_ids,
        }
    official_ids = {point_rel_ids["startPoint"][0], point_rel_ids["endPoint"][0]}
    if official_ids != {str(start_id), str(end_id)} or len(official_ids) != 2:
        return {
            "ok": False,
            "blockage": "incomplete_official_point_census",
            "reason": "official startPoint/endPoint destinations do not match the captured endpoints or are not distinct",
            "official_ids": sorted(official_ids),
            "expected_ids": [str(start_id), str(end_id)],
        }
    found = census.get("findInstances") if isinstance(census.get("findInstances"), dict) else {}
    if census.get("unbounded_findInstances") is True:
        return {
            "ok": False,
            "blockage": "incomplete_official_point_census",
            "reason": "unbounded AutomationPoint.findInstances is refused",
        }
    if found.get("ok") is not True or found.get("thrown") or (found.get("count") or 0) > FADE_POINT_CENSUS_BUDGET:
        return {
            "ok": False,
            "blockage": "incomplete_official_point_census",
            "reason": "official AutomationPoint.findInstances({searchContext}) did not complete a bounded Event/Sound census",
            "findInstances": {k: found.get(k) for k in ("ok", "reason", "count", "thrown", "searchContext_kind")},
        }
    owner_bound = []
    for point in found.get("points") or []:
        if not isinstance(point, dict) or not point.get("id"):
            continue
        if str(point.get("startPointOwner") or "") == str(fade_id) or str(point.get("endPointOwner") or "") == str(fade_id):
            owner_bound.append(str(point["id"]))
    owner_set = set(owner_bound)
    extras = sorted(owner_set - official_ids)
    missing = sorted(official_ids - owner_set)
    if extras:
        return {
            "ok": False,
            "blockage": "extra_official_fade_points",
            "reason": "official owner-bound AutomationPoint census found more than the two start/end points",
            "owner_bound_ids": sorted(owner_set),
            "official_ids": sorted(official_ids),
            "extra_ids": extras,
        }
    if missing or len(owner_set) != 2:
        return {
            "ok": False,
            "blockage": "incomplete_official_point_census",
            "reason": "official owner-bound AutomationPoint census did not include both startPoint and endPoint",
            "owner_bound_ids": sorted(owner_set),
            "official_ids": sorted(official_ids),
            "missing_ids": missing,
        }
    return {
        "ok": True,
        "blockage": None,
        "exactly_two_official_points": True,
        "unknown_members": [],
        "owner_bound_ids": sorted(owner_set),
        "official_ids": sorted(official_ids),
        "findInstances_count": found.get("count"),
        "searchContext_kind": found.get("searchContext_kind") or census.get("searchContext_kind"),
    }


def _census_ids_from_preimage(preimage: dict[str, Any]) -> dict[str, str] | None:
    curve = preimage.get("curve") if isinstance(preimage, dict) else None
    if not isinstance(curve, dict):
        return None
    start = curve.get("startPoint") if isinstance(curve.get("startPoint"), dict) else {}
    end = curve.get("endPoint") if isinstance(curve.get("endPoint"), dict) else {}
    fade_id = str(curve.get("id") or "")
    start_id = str(start.get("id") or "")
    end_id = str(end.get("id") or "")
    if not (fade_id and start_id and end_id):
        return None
    return {"fade_id": fade_id, "start_id": start_id, "end_id": end_id}


def official_preimage_point_census(preimage: dict[str, Any]) -> dict[str, Any]:
    ids = _census_ids_from_preimage(preimage) if isinstance(preimage, dict) else None
    if ids is None:
        return {
            "ok": False,
            "blockage": "incomplete_official_point_census",
            "reason": "official fade pre-image is missing FadeCurve or start/end identities needed for a complete census",
        }
    return complete_official_two_point_census(
        preimage.get("point_census") if isinstance(preimage, dict) else None,
        fade_id=ids["fade_id"],
        start_id=ids["start_id"],
        end_id=ids["end_id"],
    )


def retain_first_official_existing_fade_preimage(existing_created, new_rows):
    """Later writes must not replace the first official pre-image for a sound/side."""
    first: dict[tuple[str, str], dict[str, Any]] = {}
    for row in existing_created or []:
        if not isinstance(row, dict) or not isinstance(row.get("existing_fixture_preimage"), dict):
            continue
        key = (str(row.get("restore_sound_id") or ""), str(row.get("restore_side") or ""))
        if key[0] and key[1] and key not in first:
            first[key] = row["existing_fixture_preimage"]
    retained = []
    for row in new_rows or []:
        if not isinstance(row, dict):
            continue
        key = (str(row.get("restore_sound_id") or ""), str(row.get("restore_side") or ""))
        if key in first and isinstance(row.get("existing_fixture_preimage"), dict):
            row = {
                **row,
                "existing_fixture_preimage": first[key],
                "first_preimage_retained": True,
            }
        retained.append(row)
    return retained


def first_preimage_conflicts(retained: dict[str, Any], proposed: dict[str, Any]) -> bool:
    try:
        return official_point_properties_match(retained, proposed) is not True
    except ExistingFixtureFadeRefused:
        return True


def proved_existing_fixture_fade_surface(op, plan=None, authorization_scope=None) -> str | None:
    """Admit journaled same-plan or mechanical scoped official-id existing fades."""
    typ = getattr(op, "type", None)
    qualified = journaled_existing_fade_qualifications(op, plan)
    if qualified is None:
        qualified = mechanical_existing_fade_qualifications(
            op, plan=plan, authorization_scope=authorization_scope,
        )
        if qualified is None:
            return None
        if typ in EXISTING_FADE_POINT_PROPERTY_TYPES:
            return (
                "mechanical_existing_fade_"
                + str(qualified["side"])
                + "_official_point_property_writeback"
            )
        if qualified["side"] == "in":
            return MECHANICAL_EXISTING_FADE_IN_PROGRAMMERSOUND_SETFADE
        return MECHANICAL_EXISTING_FADE_OUT_PROGRAMMERSOUND_SETFADE
    if typ in EXISTING_FADE_POINT_PROPERTY_TYPES:
        return (
            "journaled_existing_"
            + str(qualified.get("sound_entity") or "sound").lower()
            + "_fade_"
            + str(qualified["side"])
            + "_official_point_property_writeback"
        )
    if qualified["sound_entity"] == "ProgrammerSound" and qualified["side"] == "in":
        return EXISTING_FIXTURE_FADE_IN_PROGRAMMERSOUND_SETFADE
    if qualified["sound_entity"] == "ProgrammerSound" and qualified["side"] == "out":
        return EXISTING_FIXTURE_FADE_OUT_PROGRAMMERSOUND_SETFADE
    return (
        "journaled_existing_"
        + str(qualified["sound_entity"]).lower()
        + "_fade_"
        + str(qualified["side"])
        + "_official_setfade_restore"
    )


def proved_journaled_existing_fade_surface(op, plan=None) -> str | None:
    if journaled_existing_fade_qualifications(op, plan) is None:
        return None
    return proved_existing_fixture_fade_surface(op, plan)


def existing_fade_is_mechanical(op, plan=None, authorization_scope=None) -> bool:
    return mechanical_existing_fade_qualifications(
        op, plan=plan, authorization_scope=authorization_scope,
    ) is not None


def existing_fixture_fade_public_apply_allowed(plan, authorization_scope=None) -> bool:
    ops = [op for op in (getattr(plan, "operations", None) or []) if getattr(op, "enabled", True)]
    if not ops:
        return False
    saw = False
    for op in ops:
        typ = getattr(op, "type", None)
        if typ in EXISTING_FIXTURE_FADE_OPERATIONS:
            if proved_existing_fixture_fade_surface(op, plan=plan, authorization_scope=authorization_scope) is None:
                return False
            saw = True
        if typ == "official_delete_this_plan_fade_objects":
            return False
        if typ in {"set_fade_in_curve", "set_fade_out_curve"}:
            return False
    fade_types = [getattr(op, "type", None) for op in ops if getattr(op, "type", None) in EXISTING_FIXTURE_FADE_OPERATIONS]
    has_setfade = any(typ in EXISTING_FADE_MODIFY_TYPES for typ in fade_types)
    has_point_properties = any(typ in EXISTING_FADE_POINT_PROPERTY_TYPES for typ in fade_types)
    if has_setfade and has_point_properties:
        return False
    return saw


def existing_fade_point_property_public_apply_allowed(plan, authorization_scope=None) -> bool:
    """True when every existing-fade op is an official two-point property write, not setFade modify."""
    if existing_fixture_fade_public_apply_allowed(plan, authorization_scope=authorization_scope) is not True:
        return False
    ops = [op for op in (getattr(plan, "operations", None) or []) if getattr(op, "enabled", True)]
    fade_ops = [op for op in ops if getattr(op, "type", None) in EXISTING_FIXTURE_FADE_OPERATIONS]
    if not fade_ops:
        return False
    return all(getattr(op, "type", None) in EXISTING_FADE_POINT_PROPERTY_TYPES for op in fade_ops)


def mechanical_existing_fade_public_apply_allowed(plan, authorization_scope=None) -> bool:
    """True when every existing-fade op is mechanical (official ids), not same-plan journaled."""
    if existing_fixture_fade_public_apply_allowed(plan, authorization_scope=authorization_scope) is not True:
        return False
    ops = [op for op in (getattr(plan, "operations", None) or []) if getattr(op, "enabled", True)]
    mechanical = [
        op for op in ops if getattr(op, "type", None) in EXISTING_FIXTURE_FADE_OPERATIONS
    ]
    if not mechanical:
        return False
    return all(existing_fade_is_mechanical(op, plan=plan, authorization_scope=authorization_scope) for op in mechanical)


def existing_fixture_fade_public_write_refusal(reason: str | None = None) -> str:
    return reason or (
        "existing fade modify is admitted only with verifiable mechanical qualifications: "
        "official Event and Sound identity, a readable official first pre-image whose "
        "two-point geometry inverts to a canonical setFade image, owners, length > 0 "
        "within official Sound.length, and a scoped token naming those objects; Event "
        "deleteObject is not the recovery; length 0, child delete, custom point "
        "geometry, owner drift, identity mismatch, and unscope object ids are refused"
    )


def _point_snapshot(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict) or not raw.get("id"):
        return None
    if raw.get("isValid") is not True:
        return None
    snap = {
        "id": str(raw["id"]),
        "entity": raw.get("entity") or "AutomationPoint",
        "isValid": True,
    }
    for name in OFFICIAL_POINT_PROPERTIES:
        if name not in raw:
            raise ExistingFixtureFadeRefused(
                "official AutomationPoint pre-image missing " + name,
                {"point": raw},
            )
        snap[name] = raw[name]
    return snap


def _structural_points(preimage: dict[str, Any]) -> dict[str, dict[str, Any]]:
    curve = preimage.get("curve") if isinstance(preimage, dict) else None
    if not isinstance(curve, dict):
        raise ExistingFixtureFadeRefused("official fade pre-image missing FadeCurve")
    start = _point_snapshot(curve.get("startPoint"))
    end = _point_snapshot(curve.get("endPoint"))
    if start is None or end is None:
        raise ExistingFixtureFadeRefused("official fade pre-image requires live startPoint and endPoint")
    return {"startPoint": start, "endPoint": end}


def _official_point_property_equal(left: Any, right: Any) -> bool:
    """Official AutomationPoint numeric properties are stored at 32-bit float precision."""
    if type(left) is bool or type(right) is bool:
        return left is True and right is True or left is False and right is False
    try:
        packed_left = struct.unpack("f", struct.pack("f", float(left)))[0]
        packed_right = struct.unpack("f", struct.pack("f", float(right)))[0]
    except (TypeError, ValueError, OverflowError):
        return False
    return packed_left == packed_right


def official_point_properties_match(expected: dict[str, Any], observed: dict[str, Any]) -> bool:
    """Compare official AutomationPoint properties. Identities may change after setFade*."""
    try:
        left = _structural_points(expected)
        right = _structural_points(observed)
    except ExistingFixtureFadeRefused:
        return False
    for role in ("startPoint", "endPoint"):
        for name in OFFICIAL_POINT_PROPERTIES:
            if not _official_point_property_equal(left[role][name], right[role][name]):
                return False
    return True


def official_requested_point_properties_match(start: dict[str, Any], end: dict[str, Any], observed: dict[str, Any]) -> bool:
    """Compare a requested official start/end property set to a captured pre-image. IDs are not required on the request."""
    try:
        right = _structural_points(observed)
    except ExistingFixtureFadeRefused:
        return False
    left = {"startPoint": start, "endPoint": end}
    for role in ("startPoint", "endPoint"):
        point = left[role]
        if type(point) is not dict:
            return False
        for name in OFFICIAL_POINT_PROPERTIES:
            if name not in point or not _official_point_property_equal(point[name], right[role][name]):
                return False
    return True


def capture_official_fade_preimage(adapter, *, sound_id: str, side: str, expected_identity: dict[str, Any]) -> dict[str, Any]:
    """Bounded official relationship and point-property read. No graph walk."""
    if side not in FADE_RELATIONSHIPS:
        raise ExistingFixtureFadeRefused("fade side must be in or out")
    sound_id = _guid(sound_id)
    relationship = FADE_RELATIONSHIPS[side]
    script = (
        "(function(){"
        "var sound=studio.project.lookup(" + json.dumps(sound_id) + ");"
        "if(!sound||!sound.isValid) return JSON.stringify({ok:false,reason:'SOUND_INVALID'});"
        "var rel=sound." + relationship + ";"
        "function pt(p){if(!p) return null;"
        "return {id:String(p.id||''),entity:String(p.entity||''),isValid:!!p.isValid,"
        "position:p.position,value:p.value,curveShape:p.curveShape,isSCurve:!!p.isSCurve,"
        "startPointOwner:p.startPointOwner&&p.startPointOwner.isValid?String(p.startPointOwner.id):null,"
        "endPointOwner:p.endPointOwner&&p.endPointOwner.isValid?String(p.endPointOwner.id):null};}"
        "if(!rel||!rel.isValid) return JSON.stringify({ok:false,reason:'CURVE_ABSENT'});"
        "var start=pt(rel.startPoint), end=pt(rel.endPoint);"
        + official_js_fade_point_census()
        + "return JSON.stringify({ok:true,sound:{id:String(sound.id),entity:String(sound.entity||''),isValid:true,start:sound.start,length:sound.length},"
        "relationship:" + json.dumps(relationship) + ","
        "curve:{id:String(rel.id||''),entity:String(rel.entity||''),isValid:!!rel.isValid,"
        "fadeInOwner:rel.fadeInOwner&&rel.fadeInOwner.isValid?String(rel.fadeInOwner.id):null,"
        "fadeOutOwner:rel.fadeOutOwner&&rel.fadeOutOwner.isValid?String(rel.fadeOutOwner.id):null,"
        "relatedModule:rel.relatedModule&&rel.relatedModule.isValid?String(rel.relatedModule.id):null,"
        "startPoint:start,endPoint:end},point_census:pointCensus});}())"
    )
    payload = _evaluate_official(adapter, script, kind="read")
    if not isinstance(payload, dict) or payload.get("ok") is not True:
        raise ExistingFixtureFadeRefused(
            "official fade pre-image could not be read",
            {"payload": payload, "sound_id": sound_id, "side": side},
        )
    points = _structural_points(payload)
    if len(points) > PREIMAGE_POINT_BUDGET:
        raise ExistingFixtureFadeRefused("official fade pre-image exceeded the point budget")
    curve = payload["curve"]
    owner_field = "fadeInOwner" if side == "in" else "fadeOutOwner"
    if curve.get(owner_field) != sound_id:
        raise ExistingFixtureFadeRefused(
            "official FadeCurve owner relationship does not match the fixture Sound",
            {"payload": payload, "expected_owner": sound_id, "owner_field": owner_field},
        )
    for role, point in points.items():
        owner_key = "startPointOwner" if role == "startPoint" else "endPointOwner"
        raw = curve.get(role) or {}
        if str(raw.get(owner_key) or "") != str(curve.get("id") or ""):
            raise ExistingFixtureFadeRefused(
                "official AutomationPoint owner relationship does not match the FadeCurve",
                {"point": raw, "curve_id": curve.get("id")},
            )
    payload["expected_identity"] = {
        "project_path": (expected_identity or {}).get("project_path"),
        "workspace_id": (expected_identity or {}).get("workspace_id"),
    }
    payload["side"] = side
    payload["walk_used"] = False
    payload["unbounded_findInstances"] = False
    payload["findInstances_used"] = True
    payload["findInstances_searchContext"] = "sound"
    census = official_preimage_point_census(payload)
    payload["point_census_ok"] = census.get("ok") is True
    payload["point_census_result"] = census
    if census.get("ok") is not True:
        raise ExistingFixtureFadeRefused(
            census.get("reason") or "official fade point census is incomplete",
            {"payload": payload, "point_census": census, "blockage": census.get("blockage")},
        )
    payload["numeric_length_shape_official"] = False
    return payload


def confirm_existing_fade_restore(
    *,
    event_lookup: dict[str, Any] | None,
    preimage: dict[str, Any],
    restored: dict[str, Any],
    fade_child_delete_used: bool,
    event_delete_used: bool,
) -> dict[str, Any]:
    event_live = (
        isinstance(event_lookup, dict)
        and event_lookup.get("found") is True
        and event_lookup.get("isValid") is not False
        and event_lookup.get("entity") == "Event"
    )
    points_match = official_point_properties_match(preimage, restored)
    pre_census = official_preimage_point_census(preimage)
    restored_census = official_preimage_point_census(restored)
    census_ok = pre_census.get("ok") is True and restored_census.get("ok") is True
    ok = (
        event_live is True
        and points_match is True
        and census_ok is True
        and fade_child_delete_used is False
        and event_delete_used is False
        and restored.get("ok") is True
    )
    return {
        "ok": ok,
        "restore_confirmed": ok,
        "event_still_live": event_live,
        "official_point_properties_match": points_match,
        "official_complete_point_census": census_ok,
        "preimage_point_census": pre_census,
        "restored_point_census": restored_census,
        "fade_child_deleteObject_used": fade_child_delete_used,
        "event_delete_used_as_recovery": event_delete_used,
        "recovery_kind": "official_setfade_preimage_replay",
    }


def official_restore_existing_fixture_fade_by_setfade(
    adapter,
    *,
    event_id: str,
    sound_id: str,
    side: str,
    preimage: dict[str, Any],
    source_length: float,
    source_curve_shape: float | None,
    source_curve_shape_omitted: bool,
    expected_identity: dict[str, Any],
) -> dict[str, Any]:
    """Replay official setFade* from inverted official points. Journal is not required.

    source_length / source_curve_shape are accepted for compatibility but are
    not used when official points invert to a canonical setFade image.
    """
    event_id = _guid(event_id)
    sound_id = _guid(sound_id)
    eligibility = canonical_official_point_restore_eligibility(preimage, side=side)
    if eligibility.get("ok") is not True:
        raise ExistingFixtureFadeRefused(
            eligibility.get("reason") or "official fade points are not a canonical setFade image",
            {"eligibility": eligibility, "preimage": preimage},
        )
    derived_length = float(eligibility["length"])
    derived_shape = float(eligibility["curve_shape"])
    if derived_length <= 0:
        raise ExistingFixtureFadeRefused("existing-fixture restore refuses official length 0")
    method = FADE_METHODS[side]
    script = (
        "(function(){"
        "var ev=studio.project.lookup(" + json.dumps(event_id) + ");"
        "var snd=studio.project.lookup(" + json.dumps(sound_id) + ");"
        "if(!ev||!ev.isValid||ev.entity!=='Event') return JSON.stringify({ok:false,reason:'EVENT_INVALID'});"
        + official_js_fade_sound_entity_guard().replace(
            "throw new Error('FADE_SOUND_MISSING');",
            "return JSON.stringify({ok:false,reason:'SOUND_INVALID'});",
        )
        + "if(typeof snd." + method + "!=='function') return JSON.stringify({ok:false,reason:'SET_FADE_METHOD_MISSING'});"
        "snd." + method + "(" + json.dumps(derived_length) + "," + json.dumps(derived_shape) + ");"
        "return JSON.stringify({ok:true,event:{id:String(ev.id),entity:'Event',isValid:!!ev.isValid},method:" + json.dumps(method) + "});"
        "})()"
    )
    result = _evaluate_official(adapter, script, kind="write")
    if not isinstance(result, dict) or result.get("ok") is not True:
        raise ExistingFixtureFadeRefused(
            "official setFade* pre-image replay did not succeed",
            {"result": result, "event_id": event_id, "sound_id": sound_id, "side": side},
        )
    restored = capture_official_fade_preimage(
        adapter, sound_id=sound_id, side=side, expected_identity=expected_identity,
    )
    lookup = {
        "found": True,
        "isValid": True,
        "entity": "Event",
        "id": event_id,
    }
    # Prefer live lookup when the official replay returned event validity.
    ev = result.get("event") if isinstance(result.get("event"), dict) else {}
    if ev:
        lookup = {
            "found": True,
            "isValid": ev.get("isValid") is True,
            "entity": ev.get("entity") or "Event",
            "id": ev.get("id") or event_id,
        }
    confirmation = confirm_existing_fade_restore(
        event_lookup=lookup,
        preimage=preimage,
        restored=restored,
        fade_child_delete_used=False,
        event_delete_used=False,
    )
    if confirmation["ok"] is not True:
        raise ExistingFixtureFadeRefused(
            "official setFade* pre-image replay did not restore official fade relationships and point properties",
            {"confirmation": confirmation, "preimage": preimage, "restored": restored},
        )
    return {
        "ok": True,
        "restore_confirmed": True,
        "event_still_live": True,
        "fade_child_deleteObject_used": False,
        "event_delete_used": False,
        "event_delete_used_as_recovery": False,
        "recovery_kind": "official_setfade_preimage_replay",
        "method": method,
        "source_length": derived_length,
        "source_curve_shape": derived_shape,
        "source_curve_shape_omitted": False,
        "restore_from_official_points": True,
        "journal_required": False,
        "derived": eligibility,
        "preimage": preimage,
        "restored": restored,
        "confirmation": confirmation,
    }


def official_apply_existing_fixture_fade_curve(
    adapter,
    *,
    event_id: str,
    sound_id: str,
    length: float,
    expected_identity: dict[str, Any],
    side: str,
    curve_shape_omitted: bool,
    curve_shape: float | None,
    source_length: float,
    source_curve_shape: float | None,
    source_curve_shape_omitted: bool,
) -> dict[str, Any]:
    """Capture the official pre-image, then modify with official setFade*. Restore is separate."""
    if float(length) <= 0:
        raise ExistingFixtureFadeRefused("existing-fixture fade modify refuses official length 0")
    preimage = capture_official_fade_preimage(
        adapter, sound_id=sound_id, side=side, expected_identity=expected_identity,
    )
    eligibility = canonical_official_point_restore_eligibility(preimage, side=side)
    if eligibility.get("ok") is not True:
        raise ExistingFixtureFadeRefused(
            eligibility.get("reason") or "existing fade is not a canonical official setFade image and cannot be restored",
            {"eligibility": eligibility, "preimage": preimage},
        )
    preimage = {
        **preimage,
        "source_length": float(eligibility["length"]),
        "source_curve_shape": float(eligibility["curve_shape"]),
        "source_curve_shape_omitted": False,
        "restore_from_official_points": True,
        "journal_required": False,
        "derived": eligibility,
    }
    event_id = _guid(event_id)
    sound_id = _guid(sound_id)
    method = FADE_METHODS[side]
    expected = _expected_identity(expected_identity)
    call = method + "(" + json.dumps(float(length))
    if curve_shape_omitted is not True:
        call += ", " + json.dumps(float(curve_shape))
    call += ")"
    script = (
        "(function(){" + _identity_preamble({**expected, "oid": sound_id, "entity": "ProgrammerSound", "event_id": event_id}) +
        "var ev=studio.project.lookup(" + json.dumps(event_id) + ");"
        "var snd=studio.project.lookup(expected.oid);"
        "if(!ev||!ev.isValid||String(ev.entity)!=='Event') throw new Error('FADE_EVENT_MISSING');"
        + official_js_fade_sound_entity_guard() +
        "if(typeof snd." + method + "!=='function') throw new Error('SET_FADE_METHOD_MISSING');"
        "var soundLength=snd.length;"
        "if(typeof soundLength!=='number'||!isFinite(soundLength)||soundLength<=0) throw new Error('SOUND_LENGTH_UNREADABLE');"
        "if(" + json.dumps(float(length)) + ">soundLength) throw new Error('FADE_LENGTH_EXCEEDS_SOUND_LENGTH');"
        "snd." + call + ";"
        "return JSON.stringify({ok:true,method:" + json.dumps(method) + ",length:" + json.dumps(float(length)) +
        ",eventId:String(ev.id),soundId:String(snd.id)});})()"
    )
    result = _evaluate_official(adapter, script, kind="write")
    if not isinstance(result, dict) or result.get("ok") is not True:
        raise ExistingFixtureFadeRefused(
            "official setFade* modify of the existing fixture fade did not succeed",
            {"result": result, "event_id": event_id, "sound_id": sound_id, "side": side},
        )
    after = capture_official_fade_preimage(
        adapter, sound_id=sound_id, side=side, expected_identity=expected_identity,
    )
    if official_point_properties_match(preimage, after):
        raise ExistingFixtureFadeRefused(
            "official setFade* modify did not change official fade point properties from the pre-image",
            {"preimage": preimage, "after": after},
        )
    created = [
        {
            "id": (after.get("curve") or {}).get("id"),
            "entity": "FadeCurve",
            "this_plan_fade": True,
            "existing_fixture_fade": True,
            "existing_fixture_preimage": preimage,
            "restore_event_id": event_id,
            "restore_sound_id": sound_id,
            "restore_side": side,
            "isValid": True,
        }
    ]
    for role in ("startPoint", "endPoint"):
        point = ((after.get("curve") or {}).get(role) or {})
        if point.get("id"):
            created.append({
                "id": point["id"],
                "entity": "AutomationPoint",
                "this_plan_fade": True,
                "existing_fixture_fade": True,
                "isValid": True,
            })
    return {
        **(result if isinstance(result, dict) else {"bridge": result}),
        "ok": True,
        "existing_fixture_fade": True,
        "general_fade_apply_supported": False,
        "event_delete_used_as_recovery": False,
        "recovery_kind": "official_setfade_preimage_replay",
        "recovery_scope": (
            EXISTING_FIXTURE_FADE_IN_PROGRAMMERSOUND_SETFADE
            if side == "in" else EXISTING_FIXTURE_FADE_OUT_PROGRAMMERSOUND_SETFADE
        ),
        "preimage": preimage,
        "after": after,
        "created": created,
    }


def official_cleanup_existing_fixture_event_after_restore(
    adapter,
    *,
    event_id: str,
    journaled_fade_object_ids,
    expected_identity: dict[str, Any],
) -> dict[str, Any]:
    """Delete only the this-plan fixture Event after restore has already been proved."""
    return official_recover_this_plan_fade_by_event_delete(
        adapter, event_id=event_id,
        journaled_fade_object_ids=journaled_fade_object_ids,
        expected_identity=expected_identity,
    )


def existing_fixture_preimage_from_created(created) -> dict[str, Any] | None:
    rows = first_existing_fade_preimage_rows(created)
    return rows[0] if rows else None

def first_existing_fade_preimage_rows(created) -> list[dict[str, Any]]:
    """First official pre-image row for each sound/side, in capture order."""
    first: dict[tuple[str, str], dict[str, Any]] = {}
    rows: list[dict[str, Any]] = []
    for row in created or []:
        if not isinstance(row, dict) or not isinstance(row.get("existing_fixture_preimage"), dict):
            continue
        key = (str(row.get("restore_sound_id") or ""), str(row.get("restore_side") or ""))
        if key[0] and key[1] and key not in first:
            first[key] = row
            rows.append(row)
    return rows

def validate_existing_fade_point_property_request(data: dict[str, Any], *, side: str) -> dict[str, Any]:
    """Official two-endpoint ManagedProperty payload. Not a setFade or mid-point API."""
    if side not in {"in", "out"}:
        raise ValueError("fade side must be in or out")
    if type(data) is not dict:
        raise ValueError("existing fade point-property request must be an object")
    allowed = {
        "ref", "event", "start", "end", "expected_fade_presence",
        "id", "type", "declared_targets", "touches_metadata", "touches_disk", "enabled",
    }
    unknown = set(data) - allowed
    unofficial = unknown & {
        "points", "curve", "curve_points", "fade_points", "coordinates", "values",
        "automation_points", "duplicate_points", "length", "curve_shape", "parent",
    }
    if unofficial:
        raise ValueError(
            "official fade point-property writes accept only start/end official AutomationPoint "
            "properties; refused fields: " + ", ".join(sorted(unofficial))
        )
    if unknown:
        raise ValueError("unsupported existing fade point-property fields: " + ", ".join(sorted(unknown)))
    if not data.get("ref") or not data.get("event"):
        raise ValueError("existing fade point-property write requires ref and event")
    if data.get("expected_fade_presence") != "present":
        raise ValueError("existing fade point-property write requires expected_fade_presence present")
    points = {}
    for role in ("start", "end"):
        raw = data.get(role)
        if type(raw) is not dict:
            raise ValueError("official fade " + role + " point properties must be an object")
        extra_keys = set(raw) - set(OFFICIAL_POINT_PROPERTIES)
        if extra_keys:
            raise ValueError(
                "official AutomationPoint properties are position, value, curveShape, and isSCurve; "
                "refused: " + ", ".join(sorted(extra_keys))
            )
        missing = [name for name in OFFICIAL_POINT_PROPERTIES if name not in raw]
        if missing:
            raise ValueError("official fade " + role + " point is missing " + ", ".join(missing))
        is_s = raw["isSCurve"]
        if type(is_s) is not bool:
            raise ValueError("official isSCurve must be a boolean")
        points[role] = {
            "position": _finite_number(raw["position"], role + ".position", allow_negative=True),
            "value": _finite_number(raw["value"], role + ".value", allow_negative=True),
            "curveShape": _finite_number(raw["curveShape"], role + ".curveShape", allow_negative=True),
            "isSCurve": is_s,
        }
    return {
        "side": side,
        "relationship": FADE_RELATIONSHIPS[side],
        "start": points["start"],
        "end": points["end"],
        "expected_fade_presence": "present",
        "recovery_kind": "official_point_property_writeback",
        "event_delete_is_recovery": False,
        "complete_object_identity_recovery": False,
    }


def official_js_write_fade_point_properties(start: dict[str, Any], end: dict[str, Any]) -> str:
    """Official ManagedProperty.setValue on FadeCurve start/end only. No deleteObject."""
    def literal(point: dict[str, Any]) -> str:
        return (
            "{"
            "position:" + json.dumps(float(point["position"])) + ","
            "value:" + json.dumps(float(point["value"])) + ","
            "curveShape:" + json.dumps(float(point["curveShape"])) + ","
            "isSCurve:" + json.dumps(bool(point["isSCurve"])) +
            "}"
        )
    return (
        "function writeOfficialPoint(p, props){"
        "if(!p||!p.isValid) return {ok:false,reason:'POINT_INVALID'};"
        "var names=['position','value','curveShape','isSCurve'];"
        "var results=[];"
        "for(var i=0;i<names.length;i++){"
        "var name=names[i];"
        "var prop=p.properties&&p.properties[name];"
        "if(!prop||typeof prop.setValue!=='function') return {ok:false,reason:'SETVALUE_MISSING',name:name};"
        "var ret; try{ret=prop.setValue(props[name]);}catch(e){return {ok:false,reason:'SETVALUE_THROWN',name:name,thrown:String(e)};}"
        "if(ret!==true) return {ok:false,reason:'SETVALUE_RETURNED_FALSE',name:name,returned:ret,after:p[name]};"
        "results.push({name:name,setValue_returned:ret,after:p[name]});"
        "}"
        "return {ok:true,results:results};}"
        "var startWrite=writeOfficialPoint(rel.startPoint, " + literal(start) + ");"
        "if(!startWrite.ok) return JSON.stringify({ok:false,reason:startWrite.reason||'START_WRITE_FAILED',startWrite:startWrite});"
        "var endWrite=writeOfficialPoint(rel.endPoint, " + literal(end) + ");"
        "if(!endWrite.ok) return JSON.stringify({ok:false,reason:endWrite.reason||'END_WRITE_FAILED',endWrite:endWrite});"
    )


def official_point_property_restore_eligibility(preimage: dict[str, Any], *, side: str | None = None) -> dict[str, Any]:
    """Two official endpoints with a complete census can be restored by setValue. No setFade image required."""
    if not isinstance(preimage, dict) or preimage.get("ok") is not True:
        return {"ok": False, "reason": "official fade pre-image is missing"}
    census = official_preimage_point_census(preimage)
    if census.get("ok") is not True:
        return {
            "ok": False,
            "blockage": census.get("blockage") or "incomplete_official_point_census",
            "reason": census.get("reason") or "official fade point census is incomplete",
            "point_census": census,
        }
    try:
        geometry = official_fade_geometry_from_preimage(preimage)
    except ExistingFixtureFadeRefused as exc:
        return {"ok": False, "reason": str(exc)}
    for role in ("start", "end"):
        point = geometry.get(role) if isinstance(geometry.get(role), dict) else None
        if point is None:
            return {"ok": False, "reason": "official fade geometry requires start and end points"}
        try:
            _finite_number(point["position"], role + ".position", allow_negative=True)
            _finite_number(point["value"], role + ".value", allow_negative=True)
            _finite_number(point["curveShape"], role + ".curveShape", allow_negative=True)
        except (KeyError, TypeError, ValueError) as exc:
            return {"ok": False, "reason": "official " + role + " point properties are not readable: " + str(exc)}
        if type(point.get("isSCurve")) is not bool:
            return {"ok": False, "reason": "official " + role + ".isSCurve must be a boolean"}
    sound = preimage.get("sound") if isinstance(preimage.get("sound"), dict) else {}
    entity = official_fade_sound_entity(sound.get("entity"))
    if entity is None:
        return {"ok": False, "reason": "official fade Sound entity is not a documented setFade host"}
    if side is not None:
        expected = FADE_RELATIONSHIPS[side]
        if preimage.get("relationship") and preimage.get("relationship") != expected:
            return {"ok": False, "reason": "official fade relationship does not match the requested side"}
        if preimage.get("side") and preimage.get("side") != side:
            return {"ok": False, "reason": "official fade side does not match the requested side"}
    return {
        "ok": True,
        "admission": "official_two_point_property_writeback",
        "recovery_kind": "official_point_property_writeback",
        "sound_entity": entity,
        "start": {name: geometry["start"][name] for name in OFFICIAL_POINT_PROPERTIES},
        "end": {name: geometry["end"][name] for name in OFFICIAL_POINT_PROPERTIES},
        "point_census": census,
        "exactly_two_official_points": True,
        "setfade_image_required": False,
    }


def official_restore_existing_fade_by_official_point_properties(
    adapter,
    *,
    event_id: str,
    sound_id: str,
    side: str,
    preimage: dict[str, Any],
    expected_identity: dict[str, Any],
) -> dict[str, Any]:
    """Restore official start/end properties with ManagedProperty.setValue. No setFade, no child delete."""
    event_id = _guid(event_id)
    sound_id = _guid(sound_id)
    eligibility = official_point_property_restore_eligibility(preimage, side=side)
    if eligibility.get("ok") is not True:
        raise ExistingFixtureFadeRefused(
            eligibility.get("reason") or "official fade point properties cannot be restored",
            {"eligibility": eligibility, "preimage": preimage},
        )
    relationship = FADE_RELATIONSHIPS[side]
    script = (
        "(function(){"
        "var ev=studio.project.lookup(" + json.dumps(event_id) + ");"
        "var snd=studio.project.lookup(" + json.dumps(sound_id) + ");"
        "if(!ev||!ev.isValid||ev.entity!=='Event') return JSON.stringify({ok:false,reason:'EVENT_INVALID'});"
        + official_js_fade_sound_entity_guard().replace(
            "throw new Error('FADE_SOUND_MISSING');",
            "return JSON.stringify({ok:false,reason:'SOUND_INVALID'});",
        )
        + "var rel=snd." + relationship + ";"
        "if(!rel||!rel.isValid) return JSON.stringify({ok:false,reason:'CURVE_ABSENT'});"
        + official_js_write_fade_point_properties(eligibility["start"], eligibility["end"])
        + "return JSON.stringify({ok:true,event:{id:String(ev.id),entity:'Event',isValid:!!ev.isValid},method:'ManagedProperty.setValue'});"
        "})()"
    )
    result = _evaluate_official(adapter, script, kind="write")
    if not isinstance(result, dict) or result.get("ok") is not True:
        raise ExistingFixtureFadeRefused(
            "official AutomationPoint ManagedProperty.setValue restore did not succeed",
            {"result": result, "event_id": event_id, "sound_id": sound_id, "side": side},
        )
    restored = capture_official_fade_preimage(
        adapter, sound_id=sound_id, side=side, expected_identity=expected_identity,
    )
    lookup = {"found": True, "isValid": True, "entity": "Event", "id": event_id}
    ev = result.get("event") if isinstance(result.get("event"), dict) else {}
    if ev:
        lookup = {
            "found": True,
            "isValid": ev.get("isValid") is True,
            "entity": ev.get("entity") or "Event",
            "id": ev.get("id") or event_id,
        }
    confirmation = confirm_existing_fade_restore(
        event_lookup=lookup,
        preimage=preimage,
        restored=restored,
        fade_child_delete_used=False,
        event_delete_used=False,
    )
    if confirmation["ok"] is not True:
        raise ExistingFixtureFadeRefused(
            "official point-property writeback did not restore official fade point properties and census",
            {"confirmation": confirmation, "preimage": preimage, "restored": restored},
        )
    return {
        "ok": True,
        "restore_confirmed": True,
        "event_still_live": True,
        "fade_child_deleteObject_used": False,
        "event_delete_used": False,
        "event_delete_used_as_recovery": False,
        "recovery_kind": "official_point_property_writeback",
        "method": "ManagedProperty.setValue",
        "restore_from_official_points": True,
        "journal_required": False,
        "derived": eligibility,
        "preimage": preimage,
        "restored": restored,
        "confirmation": confirmation,
    }


def official_apply_existing_fade_point_properties(
    adapter,
    *,
    event_id: str,
    sound_id: str,
    side: str,
    start: dict[str, Any],
    end: dict[str, Any],
    expected_identity: dict[str, Any],
) -> dict[str, Any]:
    """Write official start/end properties, then capture after-image. Restore is setValue writeback."""
    event_id = _guid(event_id)
    sound_id = _guid(sound_id)
    if side not in FADE_RELATIONSHIPS:
        raise ExistingFixtureFadeRefused("fade side must be in or out")
    relationship = FADE_RELATIONSHIPS[side]
    preimage = capture_official_fade_preimage(
        adapter, sound_id=sound_id, side=side, expected_identity=expected_identity,
    )
    eligibility = official_point_property_restore_eligibility(preimage, side=side)
    if eligibility.get("ok") is not True:
        raise ExistingFixtureFadeRefused(
            eligibility.get("reason") or "official fade is not eligible for point-property writes",
            {"eligibility": eligibility, "preimage": preimage},
        )
    script = (
        "(function(){"
        "var ev=studio.project.lookup(" + json.dumps(event_id) + ");"
        "var snd=studio.project.lookup(" + json.dumps(sound_id) + ");"
        "if(!ev||!ev.isValid||ev.entity!=='Event') return JSON.stringify({ok:false,reason:'EVENT_INVALID'});"
        + official_js_fade_sound_entity_guard().replace(
            "throw new Error('FADE_SOUND_MISSING');",
            "return JSON.stringify({ok:false,reason:'SOUND_INVALID'});",
        )
        + "var rel=snd." + relationship + ";"
        "if(!rel||!rel.isValid) return JSON.stringify({ok:false,reason:'CURVE_ABSENT'});"
        + official_js_write_fade_point_properties(start, end)
        + "return JSON.stringify({ok:true,event:{id:String(ev.id),entity:'Event',isValid:!!ev.isValid},method:'ManagedProperty.setValue'});"
        "})()"
    )
    result = _evaluate_official(adapter, script, kind="write")
    if not isinstance(result, dict) or result.get("ok") is not True:
        raise ExistingFixtureFadeRefused(
            "official AutomationPoint ManagedProperty.setValue modify did not succeed",
            {"result": result, "event_id": event_id, "sound_id": sound_id, "side": side},
        )
    after = capture_official_fade_preimage(
        adapter, sound_id=sound_id, side=side, expected_identity=expected_identity,
    )
    after_census = official_preimage_point_census(after)
    if after_census.get("ok") is not True:
        raise ExistingFixtureFadeRefused(
            after_census.get("reason") or "official fade point census after property write is incomplete",
            {"after": after, "point_census": after_census},
        )
    if official_point_properties_match(preimage, after):
        raise ExistingFixtureFadeRefused(
            "official point-property write did not change official fade point properties from the pre-image",
            {"preimage": preimage, "after": after},
        )
    if not official_requested_point_properties_match(start, end, after):
        raise ExistingFixtureFadeRefused(
            "official point-property write did not read back the requested official properties",
            {"requested": {"start": start, "end": end}, "after": after},
        )
    created = [
        {
            "id": (after.get("curve") or {}).get("id"),
            "entity": "FadeCurve",
            "this_plan_fade": True,
            "existing_fixture_fade": True,
            "existing_fixture_preimage": preimage,
            "restore_event_id": event_id,
            "restore_sound_id": sound_id,
            "restore_side": side,
            "recovery_kind": "official_point_property_writeback",
            "isValid": True,
        }
    ]
    for role in ("startPoint", "endPoint"):
        point = ((after.get("curve") or {}).get(role) or {})
        if point.get("id"):
            created.append({
                "id": point["id"],
                "entity": "AutomationPoint",
                "this_plan_fade": True,
                "existing_fixture_fade": True,
                "isValid": True,
            })
    return {
        **(result if isinstance(result, dict) else {"bridge": result}),
        "ok": True,
        "existing_fixture_fade": True,
        "event_delete_used_as_recovery": False,
        "recovery_kind": "official_point_property_writeback",
        "method": "ManagedProperty.setValue",
        "preimage": preimage,
        "after": after,
        "created": created,
    }
