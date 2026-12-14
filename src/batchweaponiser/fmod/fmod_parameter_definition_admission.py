"""Scope-bound public admission for official create_parameter_definition.

Production bind_restricted_parameter_native_host stays refuse-only and
LIVE_STUDIO_ADMISSION_OPEN stays the fixed closed constant. This module does
not flip that constant. For an exclusive official create_parameter_definition
plan on an adapter that already exposes call_bridge, public Apply may bind
the existing mcp_bridge live official-call transport, open a plan session,
and recover the owned pair by official studio.project.deleteObject of the
ParameterPreset (which tombs the GameParameter as well).

Claimed created IDs never authorize a Metadata write or a hidden delete.
Official recovery uses only studio.project.lookup and deleteObject on the
exact receipted ParameterPreset id, then lookup of both receipted ids.
"""
from __future__ import annotations

from batchweaponiser.fmod.fmod_automation_factories import (
    _evaluate_official,
    _expected_identity,
    _identity_preamble,
    _lookup_object,
)
from batchweaponiser.fmod.fmod_parameter_native_host import (
    LIVE_STUDIO_ADMISSION_OPEN,
    RestrictedParameterNativeHost,
    _honest_bind_flags,
)

PARAMETER_DEFINITION_PUBLIC_SURFACE_UNADMITTED = (
    "restricted_addGameParameter_adapter_unadmitted"
)
PARAMETER_DEFINITION_PUBLIC_SURFACE_PROVED_LIVE = (
    "official_20314_workspace_addGameParameter_live_bridge"
)
PARAMETER_DEFINITION_OWNED_ENTITIES = ("ParameterPreset", "GameParameter")


def parameter_definition_public_apply_allowed(adapter) -> bool:
    """True only when the adapter already has the live Bridge official-call port.

    This is not a grant of native_qualified or authoring_authorized, and it
    does not consult LIVE_STUDIO_ADMISSION_OPEN as permission. Adapters
    without call_bridge, including public Apply unit doubles, stay unadmitted.
    """
    if LIVE_STUDIO_ADMISSION_OPEN is not False:
        return False
    return adapter is not None and callable(getattr(adapter, "call_bridge", None))


def writing_aware_parameter_live_guard(adapter, expected, writes):
    """Identity recheck that stays clean before the first write, then allows dirty.

    After beginPlan the official session is open and addGameParameter leaves
    unsaved Metadata. Subsequent checkpoints must recheck identity, but must
    not treat that expected dirty/open-session window as a refusal.
    """
    from batchweaponiser.mcp import fmod_apply_tools as apply

    def guard():
        applied = writes.get("applied") is True
        apply._live_identity(
            adapter,
            expected=expected,
            allow_dirty=applied,
            allow_open_session=applied,
        )
        if applied is not True:
            dirty = apply._live_dirty_state(adapter)
            if dirty.get("dirty") is True:
                raise ValueError(
                    "FMOD has unsaved Metadata changes; parameter Apply is refused"
                )
        return True

    return guard


def bind_proved_live_parameter_native_host(adapter, prepared, identity, *, live_guard, plan_id):
    """Bind the existing live Bridge official-call transport for this plan only."""
    if parameter_definition_public_apply_allowed(adapter) is not True:
        raise ValueError("proved live parameter transport requires adapter.call_bridge")
    if LIVE_STUDIO_ADMISSION_OPEN is not False:
        raise ValueError("Live Studio admission cannot be opened from this host")
    if type(plan_id) is not str or not plan_id:
        raise ValueError("proved live parameter transport requires the open planId")
    host = RestrictedParameterNativeHost.open_live_bridge_transport(
        adapter, prepared, identity, plan_id=plan_id)
    flags = _honest_bind_flags("live_bridge_transport")
    flags.update(
        dispatch=host.dispatch,
        live_guard=live_guard,
        recovery_scope_guard=None,
        owned_recovery=False,
        state_adapter=None,
        catalog=None,
        complete_owned_recovery=False,
        close=host.close,
        parameter_native_host=host,
        parameter_definition_public_surface=PARAMETER_DEFINITION_PUBLIC_SURFACE_PROVED_LIVE,
    )
    return flags


def begin_parameter_definition_plan_session(adapter, execution, *, plan_hash):
    if type(plan_hash) is not str or not plan_hash:
        raise ValueError("beginPlan requires the spent token plan hash")
    declared = execution.get("declared_targets")
    if type(declared) is not list:
        raise ValueError("beginPlan requires declared_targets")
    scope = execution.get("authorization_scope")
    if type(scope) is not dict:
        raise ValueError("beginPlan requires independent authorization_scope")
    plan_id = execution.get("id")
    if type(plan_id) is not str or not plan_id:
        raise ValueError("beginPlan requires the original plan id")
    return adapter.call_bridge(
        "beginPlan",
        {
            "planId": plan_id,
            "planHash": plan_hash,
            "declaredTargets": declared,
            "authorizationScope": scope,
        },
        kind="write",
    )


def close_parameter_definition_plan_session(adapter, *, abort, plan_id):
    command = "abortPlan" if abort is True else "endPlan"
    payload = {}
    if type(plan_id) is str and plan_id:
        payload["planId"] = plan_id
    return adapter.call_bridge(command, payload, kind="write")


def created_parameter_definition_roles(created):
    """Return distinct ParameterPreset/GameParameter ids from a result receipt."""
    if type(created) is not list or len(created) != 2:
        raise ValueError("Exactly one new Preset/Definition pair required")
    roles = {}
    for claim in created:
        if type(claim) is not dict:
            raise ValueError("Exact distinct parameter creation roles required")
        entity = claim.get("entity")
        object_id = claim.get("id")
        if entity not in PARAMETER_DEFINITION_OWNED_ENTITIES or entity in roles:
            raise ValueError("Exact distinct parameter creation roles required")
        if type(object_id) is not str or not object_id:
            raise ValueError("Created parameter GUID is missing")
        roles[entity] = object_id
    if len(set(roles.values())) != 2:
        raise ValueError("Created parameter GUIDs must be distinct")
    return roles


def official_delete_parameter_definition_pair(
    adapter, created, *, expected_identity, settle_seconds=8.0,
):
    """Official 2.03.14 recovery: deleteObject(ParameterPreset) tombs both objects.

    Does not call findInstances, does not write Metadata, and does not delete
    the GameParameter first (official deleteObject of the GameParameter is
    false and leaves both objects live).
    """
    import time

    expected = _expected_identity(expected_identity)
    roles = created_parameter_definition_roles(created)
    preset_id = roles["ParameterPreset"]
    game_parameter_id = roles["GameParameter"]
    before = {
        "ParameterPreset": _lookup_object(adapter, preset_id),
        "GameParameter": _lookup_object(adapter, game_parameter_id),
    }
    preset_before = before["ParameterPreset"]
    if preset_before.get("found") is not True or preset_before.get("isValid") is not True:
        raise ValueError("ParameterPreset is not a live official object for deleteObject")
    if (
        preset_before.get("entity") not in (None, "", "ParameterPreset")
        and preset_before.get("entity") != "ParameterPreset"
    ):
        raise ValueError("deleteObject target is not a ParameterPreset")
    script = (
        "(function(){" + _identity_preamble({
            **expected, "oid": preset_id, "entity": "ParameterPreset",
            "gameParameterId": game_parameter_id,
        }) +
        "var o=studio.project.lookup(expected.oid);"
        "var gp=studio.project.lookup(expected.gameParameterId);"
        "if(!o) return JSON.stringify({found:false,deleted:false});"
        "if(!o.isValid) return JSON.stringify({found:true,deleted:false,already_invalid:true,isValid:false});"
        "if(String(o.entity)!=='ParameterPreset') throw new Error('DELETE_ENTITY_MISMATCH');"
        "var deleted=studio.project.deleteObject(o);"
        "var after=studio.project.lookup(expected.oid);"
        "var gpAfter=studio.project.lookup(expected.gameParameterId);"
        "var valid=false;try{valid=!!(after&&after.isValid);}catch(e1){valid=false;}"
        "var gpValid=false;try{gpValid=!!(gpAfter&&gpAfter.isValid);}catch(e2){gpValid=false;}"
        "return JSON.stringify({found:true,deleted:!!deleted,method:'studio.project.deleteObject',"
        "targetEntity:'ParameterPreset',lookup_after_found:!!after,isValid:valid,"
        "game_parameter_before_found:!!(gp&&gp.isValid),"
        "game_parameter_after_found:!!gpAfter,game_parameter_isValid:gpValid});})()"
    )
    immediate = _evaluate_official(adapter, script, kind="write")
    deadline = time.time() + max(0.0, float(settle_seconds))
    confirmed = False
    final = {
        "ParameterPreset": _lookup_object(adapter, preset_id),
        "GameParameter": _lookup_object(adapter, game_parameter_id),
    }
    while True:
        final = {
            "ParameterPreset": _lookup_object(adapter, preset_id),
            "GameParameter": _lookup_object(adapter, game_parameter_id),
        }
        preset_gone = (
            final["ParameterPreset"].get("found") is not True
            or final["ParameterPreset"].get("isValid") is False
        )
        game_parameter_gone = (
            final["GameParameter"].get("found") is not True
            or final["GameParameter"].get("isValid") is False
        )
        if preset_gone and game_parameter_gone and immediate.get("deleted") is True:
            confirmed = True
            break
        if time.time() >= deadline:
            break
        time.sleep(0.25)
    if immediate.get("deleted") is not True:
        confirmed = False
    receipt = {
        "id": preset_id,
        "entity": "ParameterPreset",
        "paired_game_parameter_id": game_parameter_id,
        "method": "studio.project.deleteObject",
        "result": "deleted" if confirmed else "unconfirmed",
        "cascade": False,
        "confirmed": confirmed,
        "both_objects_gone": confirmed,
        "before": before,
        "immediate": immediate,
        "final_lookup": final,
    }
    return {
        "ok": confirmed is True,
        "receipts": [receipt],
        "method": "studio.project.deleteObject",
        "target_entity": "ParameterPreset",
        "cascade": False,
        "created_deletion_confirmed": confirmed is True,
        "both_objects_gone": confirmed is True,
    }