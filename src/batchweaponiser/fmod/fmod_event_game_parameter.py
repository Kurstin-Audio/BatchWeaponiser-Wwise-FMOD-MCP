"""Official 2.03.14 Event.addGameParameter on a this-plan Event.

Official public contract (FMOD Studio User Manual 2.03.14, 2026-05-28):

    Event.addGameParameter(parameterDefinition)

parameterDefinition is a model.ParameterPreset, a model.GameParameter, or a
parameterDefinition object: name, type, min, max, and enumerationLabels
(UserEnumeration only). This module admits only a this-plan definition object
with official project.parameterType.User, plus finite min/max.

Live 2.03.14 (2026-11-23 Asia/Shanghai) returned a ParameterProxy, and also
created a ParameterPreset at parameter:/name whose GameParameter.isGlobal is
false. Official Event deleteObject does not remove that ParameterPreset.
Recovery is official studio.project.deleteObject of the this-plan
ParameterPreset only, which tombs the GameParameter pair; then Event
deleteObject. Existing project parameters are never delete targets.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from batchweaponiser.fmod.fmod_apply_refused import FmodApplyRefused
from batchweaponiser.fmod.fmod_plan import is_operation_ref, is_safe_fmod_name

ADD_EVENT_GAME_PARAMETER_OPERATION = "add_event_game_parameter"
EVENT_LOCAL_PARAMETER_ORIGIN = "this_plan_event_addGameParameter"
EVENT_LOCAL_PARAMETER_FACTORY_RECOVERY_PROVED = False
EVENT_LOCAL_PARAMETER_FACTORY_PROVED_SURFACE = "this_plan_event_addGameParameter_user_continuous"
EVENT_LOCAL_CONDITION_FACTORY_PROVED_SURFACE = "this_plan_loop_region_event_local_gameparameter"
OFFICIAL_EVENT_LOCAL_PARAMETER_TYPE = "User"
OFFICIAL_EVENT_LOCAL_PARAMETER_TYPE_CODE = 0
MASTER_PARAMETER_FOLDER_PATH = "parameter:/"


def has_event_game_parameter_operation(plan: Any) -> bool:
    return any(
        getattr(op, "enabled", True) and getattr(op, "type", None) == ADD_EVENT_GAME_PARAMETER_OPERATION
        for op in getattr(plan, "operations", [])
    )


def event_local_parameter_plan_on_proved_surfaces(plan: Any) -> bool:
    ops = [
        op for op in getattr(plan, "operations", [])
        if getattr(op, "enabled", True) and getattr(op, "type", None) == ADD_EVENT_GAME_PARAMETER_OPERATION
    ]
    if not ops:
        return False
    return all(proved_event_game_parameter_factory_surface(op, plan=plan) is not None for op in ops)


def event_local_parameter_public_apply_allowed(plan: Any) -> bool:
    return event_local_parameter_plan_on_proved_surfaces(plan) is True


def event_local_parameter_public_apply_refusal() -> str:
    return (
        "Official Event.addGameParameter public apply is refused before any write: "
        "this-plan ParameterPreset deleteObject recovery is not proved on this surface. "
        "Event delete does not remove the created ParameterPreset. Existing project "
        "parameters are never delete targets."
    )



def validate_event_game_parameter_plan(plan: Any) -> list[str]:
    errors: list[str] = []
    ops = [op for op in getattr(plan, "operations", []) if getattr(op, "enabled", True)]
    by_id = {"op:" + op.id: op for op in ops}
    factory = [op for op in ops if getattr(op, "type", None) == ADD_EVENT_GAME_PARAMETER_OPERATION]
    names: list[str] = []
    for op in factory:
        data = getattr(op, "data", None) or {}
        event = data.get("event")
        event_op = by_id.get(event)
        if event_op is None or getattr(event_op, "type", None) != "create_event":
            errors.append("add_event_game_parameter event must be this plan's create_event")
        name = data.get("name")
        if isinstance(name, str):
            if name in names:
                errors.append("add_event_game_parameter name must be unique in this plan: " + name)
            names.append(name)
    return errors


def event_local_parameter_path(name: Any) -> str | None:
    if not isinstance(name, str) or not is_safe_fmod_name(name) or "/" in name:
        return None
    return MASTER_PARAMETER_FOLDER_PATH + name


def validate_event_game_parameter_fields(data: dict[str, Any], prior_refs: set[str] | None = None) -> list[str]:
    errors: list[str] = []
    if type(data) is not dict:
        return ["add_event_game_parameter data must be an object"]
    allowed = {"event", "name", "parameter_type", "min", "max", "declared_targets", "touches_metadata", "touches_disk"}
    forbidden = {
        "is_global", "isGlobal", "enumeration_labels", "enumerationLabels",
        "initial", "initial_value", "parent", "parent_ref", "parameter_path",
    }
    extra = set(data) - allowed
    bad = extra & forbidden
    if bad:
        errors.append("add_event_game_parameter does not accept " + ", ".join(sorted(bad)))
    unexpected = extra - forbidden
    if unexpected:
        errors.append("add_event_game_parameter has unsupported fields: " + ", ".join(sorted(unexpected)))
    event = data.get("event")
    if not isinstance(event, str) or not is_operation_ref(event):
        errors.append("add_event_game_parameter event must be this plan's create_event")
    elif prior_refs is not None and event not in prior_refs:
        errors.append("event refers to an operation that has not created an object yet: " + event)
    name = data.get("name")
    if not isinstance(name, str) or not is_safe_fmod_name(name) or "/" in name:
        errors.append("add_event_game_parameter name must be a safe FMOD name without slashes")
    if data.get("parameter_type") != OFFICIAL_EVENT_LOCAL_PARAMETER_TYPE:
        errors.append("add_event_game_parameter parameter_type must be official User")
    for field in ("min", "max"):
        value = data.get(field)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            errors.append("add_event_game_parameter " + field + " must be a finite number")
        else:
            try:
                finite = (value == value) and abs(value) != float("inf")
            except OverflowError:
                finite = False
            if not finite:
                errors.append("add_event_game_parameter " + field + " must be a finite number")
    if (
        isinstance(data.get("min"), (int, float)) and not isinstance(data.get("min"), bool)
        and isinstance(data.get("max"), (int, float)) and not isinstance(data.get("max"), bool)
        and data["min"] > data["max"]
    ):
        errors.append("add_event_game_parameter min must not be greater than max")
    return errors


def proved_event_game_parameter_factory_surface(op: Any, *, plan: Any = None) -> str | None:
    typ = getattr(op, "type", None)
    data = getattr(op, "data", None) or {}
    if typ != ADD_EVENT_GAME_PARAMETER_OPERATION:
        return None
    if validate_event_game_parameter_fields(data) :
        return None
    event = data.get("event")
    if not isinstance(event, str) or not is_operation_ref(event):
        return None
    if plan is not None:
        event_op = None
        for item in getattr(plan, "operations", []):
            if getattr(item, "id", None) == event[3:]:
                event_op = item
                break
        if event_op is None or getattr(event_op, "type", None) != "create_event":
            return None
    return EVENT_LOCAL_PARAMETER_FACTORY_PROVED_SURFACE


def is_this_plan_event_local_parameter_ref(parameter: Any, *, plan: Any) -> bool:
    if not isinstance(parameter, str) or not is_operation_ref(parameter) or plan is None:
        return False
    ident = parameter[3:]
    for item in getattr(plan, "operations", []):
        if getattr(item, "enabled", True) and getattr(item, "id", None) == ident:
            return proved_event_game_parameter_factory_surface(item, plan=plan) is not None
    return False


def event_local_parameter_op_for_ref(parameter: Any, *, plan: Any):
    if not isinstance(parameter, str) or not is_operation_ref(parameter) or plan is None:
        return None
    ident = parameter[3:]
    for item in getattr(plan, "operations", []):
        if getattr(item, "enabled", True) and getattr(item, "id", None) == ident:
            return item
    return None


def this_plan_event_local_preset_rows(created_rows) -> list[dict[str, Any]]:
    rows = []
    for row in created_rows or []:
        if not isinstance(row, dict) or row.get("entity") != "ParameterPreset" or not row.get("id"):
            continue
        if row.get("origin") == EVENT_LOCAL_PARAMETER_ORIGIN:
            rows.append(row)
    return rows


def official_apply_this_plan_event_game_parameter(adapter, data, *, expected_identity, plan_id=None, operation_id=None):
    """Official Event.addGameParameter(parameterDefinition) on a this-plan Event."""
    from batchweaponiser.fmod.fmod_automation_factories import (
        _evaluate_official, _expected_identity, _identity_preamble,
    )

    event_id = data.get("event")
    name = data.get("name")
    path = event_local_parameter_path(name)
    if not isinstance(event_id, str) or not event_id:
        raise ValueError("proved Event.addGameParameter requires the this-plan Event id")
    if not path:
        raise ValueError("proved Event.addGameParameter requires a safe parameter name")
    minimum = data.get("min")
    maximum = data.get("max")
    expected = _expected_identity(expected_identity)
    expected.update({
        "event_id": event_id,
        "local_name": name,
        "parameter_path": path,
        "min": minimum,
        "max": maximum,
        "type_code": OFFICIAL_EVENT_LOCAL_PARAMETER_TYPE_CODE,
    })
    script = (
        "(function(){" + _identity_preamble(expected) +
        "var ev=studio.project.lookup(expected.event_id);"
        "if(!ev||!ev.isValid||String(ev.entity)!=='Event') throw new Error('HOST_EVENT_MISMATCH');"
        "if(typeof ev.addGameParameter!=='function') throw new Error('ADD_GAMEPARAMETER_NOT_A_FUNCTION');"
        "var existing=studio.project.lookup(expected.parameter_path);"
        "if(existing&&existing.isValid) return JSON.stringify({ok:false,error:'PARAMETER_PATH_ALREADY_EXISTS',"
        "existing:{id:String(existing.id),entity:String(existing.entity||'')}});"
        "var def={name:expected.local_name,type:studio.project.parameterType.User,min:expected.min,max:expected.max};"
        "var ret=ev.addGameParameter(def);"
        "if(!ret||!ret.id) return JSON.stringify({ok:false,error:'addGameParameter returned no object'});"
        "var preset=studio.project.lookup(expected.parameter_path);"
        "if(!preset||!preset.isValid||String(preset.entity)!=='ParameterPreset')"
        " return JSON.stringify({ok:false,error:'EVENT_LOCAL_PRESET_NOT_FOUND',"
        "returned:{id:String(ret.id),entity:String(ret.entity||'')}});"
        "var gp=preset.parameter;"
        "if(!gp||!gp.isValid||String(gp.entity)!=='GameParameter')"
        " return JSON.stringify({ok:false,error:'EVENT_LOCAL_GAMEPARAMETER_MISSING'});"
        "if(gp.isGlobal!==false) return JSON.stringify({ok:false,error:'EVENT_LOCAL_PARAMETER_IS_NOT_LOCAL',"
        "isGlobal:gp.isGlobal});"
        "return JSON.stringify({ok:true,"
        "proxy:{id:String(ret.id),entity:String(ret.entity||''),isValid:!!ret.isValid},"
        "preset:{id:String(preset.id),entity:String(preset.entity||''),isValid:!!preset.isValid,path:expected.parameter_path},"
        "gameParameter:{id:String(gp.id),entity:String(gp.entity||''),isValid:!!gp.isValid,isGlobal:false,"
        "parameterType:gp.parameterType,minimum:gp.minimum,maximum:gp.maximum},"
        "official_call:'Event.addGameParameter_parameterDefinition'});})()"
    )
    payload = _evaluate_official(adapter, script, kind="write")
    if payload.get("ok") is not True:
        raise ValueError(payload.get("error") or "official Event.addGameParameter did not return a valid local parameter")
    proxy = payload.get("proxy") or {}
    preset = payload.get("preset") or {}
    gp = payload.get("gameParameter") or {}
    if proxy.get("entity") != "ParameterProxy" or proxy.get("isValid") is not True:
        raise ValueError("official Event.addGameParameter did not return a ParameterProxy")
    if preset.get("entity") != "ParameterPreset" or preset.get("isValid") is not True or not preset.get("id"):
        raise ValueError("official Event.addGameParameter did not create a ParameterPreset at the official path")
    if gp.get("entity") != "GameParameter" or gp.get("isValid") is not True or gp.get("isGlobal") is not False:
        raise ValueError("official Event.addGameParameter did not create a local GameParameter")
    origin = {
        "origin": EVENT_LOCAL_PARAMETER_ORIGIN,
        "operation_id": operation_id,
        "plan_id": plan_id,
        "event_id": event_id,
        "parameter_path": path,
    }
    created = [
        {**origin, "id": proxy["id"], "entity": "ParameterProxy", "isValid": True},
        {**origin, "id": preset["id"], "entity": "ParameterPreset", "isValid": True, "path": path,
         "paired_game_parameter_id": gp["id"], "paired_proxy_id": proxy["id"]},
        {**origin, "id": gp["id"], "entity": "GameParameter", "isValid": True, "isGlobal": False,
         "paired_parameter_preset_id": preset["id"]},
    ]
    return {
        "id": preset["id"],
        "entity": "ParameterPreset",
        "path": path,
        "isValid": True,
        "official_call": payload.get("official_call"),
        "created": created,
        "proved_surface": EVENT_LOCAL_PARAMETER_FACTORY_PROVED_SURFACE,
        "recovery": "official_project_deleteObject_this_plan_parameter_preset_then_event",
        "event_delete_does_not_remove_preset": True,
    }


def official_delete_this_plan_event_local_parameter_presets(
    adapter, created_rows, *, expected_identity, settle_seconds=8.0,
):
    """Independent official deleteObject of this-plan Event.addGameParameter ParameterPresets only."""
    from batchweaponiser.fmod.fmod_automation_factories import _lookup_object
    from batchweaponiser.fmod.fmod_parameter_definition_admission import official_delete_parameter_definition_pair

    unexpected = []
    for row in created_rows or []:
        if not isinstance(row, dict) or row.get("entity") != "ParameterPreset" or not row.get("id"):
            continue
        if row.get("origin") != EVENT_LOCAL_PARAMETER_ORIGIN:
            unexpected.append(row)
    if unexpected:
        return {
            "ok": False,
            "receipts": [],
            "method": "studio.project.deleteObject",
            "cascade": False,
            "error": "refuses to delete a ParameterPreset that is not this plan's Event.addGameParameter result",
            "unexpected": [{"id": row.get("id"), "origin": row.get("origin")} for row in unexpected],
        }
    presets = this_plan_event_local_preset_rows(created_rows)
    if not presets:
        return {"ok": True, "receipts": [], "method": "studio.project.deleteObject", "cascade": False, "skipped": True}
    receipts = []
    all_ok = True
    for preset in presets:
        gp_id = preset.get("paired_game_parameter_id")
        if not gp_id:
            for row in created_rows or []:
                if (
                    isinstance(row, dict)
                    and row.get("entity") == "GameParameter"
                    and row.get("origin") == EVENT_LOCAL_PARAMETER_ORIGIN
                    and row.get("paired_parameter_preset_id") == preset.get("id")
                ):
                    gp_id = row.get("id")
                    break
        if not gp_id:
            all_ok = False
            receipts.append({
                "id": preset.get("id"), "entity": "ParameterPreset",
                "method": "studio.project.deleteObject", "result": "unconfirmed",
                "cascade": False, "confirmed": False, "error": "missing paired GameParameter id",
            })
            continue
        pair = official_delete_parameter_definition_pair(
            adapter,
            [
                {"id": preset["id"], "entity": "ParameterPreset"},
                {"id": gp_id, "entity": "GameParameter"},
            ],
            expected_identity=expected_identity,
            settle_seconds=settle_seconds,
        )
        path = preset.get("path")
        path_after = None
        if isinstance(path, str) and path.startswith("parameter:/"):
            path_after = _lookup_object(adapter, path)
        preset_receipt = dict((pair.get("receipts") or [{}])[0])
        preset_receipt.update({
            "path": path,
            "path_after": path_after,
            "origin": EVENT_LOCAL_PARAMETER_ORIGIN,
        })
        if path_after and path_after.get("found") is True and path_after.get("isValid") is True:
            preset_receipt["confirmed"] = False
            preset_receipt["result"] = "unconfirmed"
            pair["ok"] = False
        gp_final = (preset_receipt.get("final_lookup") or {}).get("GameParameter") or {}
        gp_receipt = {
            "id": gp_id,
            "entity": "GameParameter",
            "method": "studio.project.deleteObject",
            "result": "tombstoned-by-parameter-preset-delete" if pair.get("ok") is True else "unconfirmed",
            "cascade": False,
            "confirmed": pair.get("ok") is True,
            "in_valid_instances": False,
            "final_lookup": gp_final,
            "paired_parameter_preset_id": preset["id"],
            "origin": EVENT_LOCAL_PARAMETER_ORIGIN,
        }
        if pair.get("ok") is not True:
            all_ok = False
        receipts.append(preset_receipt)
        receipts.append(gp_receipt)
    return {
        "ok": all_ok,
        "receipts": receipts,
        "method": "studio.project.deleteObject",
        "cascade": False,
        "target_entity": "ParameterPreset",
    }


@dataclass
class EventGameParameterApplyContext:
    plan: Any
    expected_identity: dict[str, Any] | None
    plan_id: str
    operation_id: Any


def refuse_unproved_event_game_parameter_apply() -> None:
    raise FmodApplyRefused(
        event_local_parameter_public_apply_refusal(),
        phase="event_local_parameter_recovery_unproved", confirmation=None,
        public_execution_qualified=False,
        writes_may_have_applied=False, state_uncertain=False,
    )


def apply_event_game_parameter_operation(
    adapter: Any, op: Any, data: dict[str, Any], ctx: EventGameParameterApplyContext,
) -> Any:
    """Public Apply evaluate for a live-proved add_event_game_parameter operation.

    Unproved surfaces must be refused by the caller before operation-data
    substitution. Official Event.addGameParameter JS is not rewritten here.
    """
    surface = proved_event_game_parameter_factory_surface(op, plan=ctx.plan)
    if surface is None:
        refuse_unproved_event_game_parameter_apply()
    try:
        return official_apply_this_plan_event_game_parameter(
            adapter, data, expected_identity=ctx.expected_identity,
            plan_id=ctx.plan_id, operation_id=ctx.operation_id,
        )
    except Exception as exc:
        raise FmodApplyRefused(
            str(exc),
            phase="event_local_parameter_official_evaluate",
            confirmation=None,
            public_execution_qualified=False,
            writes_may_have_applied=True,
            state_uncertain=True,
        ) from exc
