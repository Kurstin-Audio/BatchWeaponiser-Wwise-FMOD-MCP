"""Official 2.03.14 SidechainModulator input binding on this-plan objects.

The FMOD Studio 2.03.14 reference describes an external Sidechain as the
signal input to SidechainModulator. The binding appends to a ToMany
ManagedRelationship through its add method.

Live 2.03.14 (2026-11-23 18:41:55 Asia/Shanghai) proved, on a this-plan Event:

    SidechainModulator.relationships.sidechains.add(Sidechain)

cardinality ToMany; readback destinations contain the this-plan Sidechain
effect id. MixerBusEffectChain.addEffect("Sidechain") returned entity
Sidechain even though the published addEffect string list omitted that name.
Recovery is official deleteObject of the this-plan SidechainModulator and
the this-plan Sidechain effect, then the Event. Existing project Sidechain
effects are never bind or delete targets.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from batchweaponiser.fmod.fmod_apply_refused import FmodApplyRefused
from batchweaponiser.fmod.fmod_plan import is_operation_ref

BIND_SIDECHAIN_INPUT_OPERATION = "bind_sidechain_input"
SIDECHAIN_INPUT_RELATIONSHIP = "sidechains"
SIDECHAIN_EFFECT_ENTITY = "Sidechain"
SIDECHAIN_MODULATOR = "SidechainModulator"
SIDECHAIN_INPUT_FACTORY_RECOVERY_PROVED = False
SIDECHAIN_INPUT_FACTORY_PROVED_SURFACE = "this_plan_sidechain_modulator_sidechains_add"


def has_sidechain_input_operation(plan: Any) -> bool:
    return any(
        getattr(op, "enabled", True) and getattr(op, "type", None) == BIND_SIDECHAIN_INPUT_OPERATION
        for op in getattr(plan, "operations", [])
    )


def validate_sidechain_input_fields(data: dict[str, Any], prior_refs: set[str] | None = None) -> list[str]:
    errors: list[str] = []
    if type(data) is not dict:
        return ["bind_sidechain_input data must be an object"]
    allowed = {"event", "modulator", "sidechain", "declared_targets", "touches_metadata", "touches_disk"}
    extra = set(data) - allowed
    if extra:
        errors.append("bind_sidechain_input has unsupported fields: " + ", ".join(sorted(map(str, extra))))
    for field in ("event", "modulator", "sidechain"):
        value = data.get(field)
        if not isinstance(value, str) or not is_operation_ref(value):
            errors.append("bind_sidechain_input " + field + " must be this plan's operation reference")
        elif prior_refs is not None and value not in prior_refs:
            errors.append(field + " refers to an operation that has not created an object yet: " + value)
    return errors


def validate_sidechain_input_plan(plan: Any) -> list[str]:
    errors: list[str] = []
    ops = [op for op in getattr(plan, "operations", []) if getattr(op, "enabled", True)]
    by_id = {"op:" + op.id: op for op in ops}
    for op in ops:
        if getattr(op, "type", None) != BIND_SIDECHAIN_INPUT_OPERATION:
            continue
        data = getattr(op, "data", None) or {}
        event = data.get("event")
        event_op = by_id.get(event)
        if event_op is None or getattr(event_op, "type", None) != "create_event":
            errors.append("bind_sidechain_input event must be this plan's create_event")
            continue
        mod_op = by_id.get(data.get("modulator"))
        if (
            mod_op is None
            or getattr(mod_op, "type", None) != "add_modulator"
            or (getattr(mod_op, "data", None) or {}).get("modulator_type") != SIDECHAIN_MODULATOR
            or (getattr(mod_op, "data", None) or {}).get("event") != event
        ):
            errors.append("bind_sidechain_input modulator must be this Event's this-plan SidechainModulator")
        sc_op = by_id.get(data.get("sidechain"))
        if (
            sc_op is None
            or getattr(sc_op, "type", None) != "add_event_builtin_effect"
            or (getattr(sc_op, "data", None) or {}).get("effect_type") != SIDECHAIN_EFFECT_ENTITY
            or (getattr(sc_op, "data", None) or {}).get("event") != event
        ):
            errors.append("bind_sidechain_input sidechain must be this Event's this-plan addEffect Sidechain")
    return errors


def proved_sidechain_input_surface(op: Any, *, plan: Any = None) -> str | None:
    if getattr(op, "type", None) != BIND_SIDECHAIN_INPUT_OPERATION:
        return None
    data = getattr(op, "data", None) or {}
    if validate_sidechain_input_fields(data):
        return None
    if plan is None:
        return None
    if validate_sidechain_input_plan(plan):
        return None
    return SIDECHAIN_INPUT_FACTORY_PROVED_SURFACE


def sidechain_input_plan_on_proved_surfaces(plan: Any) -> bool:
    ops = [
        op for op in getattr(plan, "operations", [])
        if getattr(op, "enabled", True) and getattr(op, "type", None) == BIND_SIDECHAIN_INPUT_OPERATION
    ]
    if not ops:
        return False
    return all(proved_sidechain_input_surface(op, plan=plan) is not None for op in ops)


def sidechain_input_public_apply_allowed(plan: Any) -> bool:
    return sidechain_input_plan_on_proved_surfaces(plan) is True


def sidechain_input_public_apply_refusal() -> str:
    return (
        "Official SidechainModulator input binding public apply is refused before any write: "
        "this-plan relationships.sidechains.add recovery is not proved on this surface. "
        "Existing project Sidechain effects are never bind or delete targets. "
        "LFO is not an official addModulator type and is not invented."
    )


def official_apply_this_plan_sidechain_input(adapter, data, *, expected_identity):
    """Official SidechainModulator.relationships.sidechains.add(Sidechain)."""
    from batchweaponiser.fmod.fmod_automation_factories import (
        _evaluate_official, _expected_identity, _identity_preamble,
    )

    event_id = data.get("event")
    modulator_id = data.get("modulator")
    sidechain_id = data.get("sidechain")
    if not all(isinstance(value, str) and value for value in (event_id, modulator_id, sidechain_id)):
        raise ValueError("proved sidechain input binding requires this-plan Event, SidechainModulator and Sidechain ids")
    expected = _expected_identity(expected_identity)
    expected.update({"event_id": event_id, "modulator_id": modulator_id, "sidechain_id": sidechain_id})
    script = (
        "(function(){" + _identity_preamble(expected) +
        "var ev=studio.project.lookup(expected.event_id);"
        "if(!ev||!ev.isValid||String(ev.entity)!=='Event') throw new Error('HOST_EVENT_MISMATCH');"
        "var mod=studio.project.lookup(expected.modulator_id);"
        "if(!mod||!mod.isValid||String(mod.entity)!=='SidechainModulator') throw new Error('MODULATOR_MISSING');"
        "var sc=studio.project.lookup(expected.sidechain_id);"
        "if(!sc||!sc.isValid||String(sc.entity)!=='Sidechain') throw new Error('SIDECHAIN_MISSING');"
        "var rel=mod.relationships&&mod.relationships.sidechains;"
        "if(!rel||typeof rel.add!=='function') throw new Error('SIDECHAINS_ADD_NOT_A_FUNCTION');"
        "if(String(rel.cardinality||'')!=='ToMany') throw new Error('SIDECHAINS_NOT_TOMANY');"
        "rel.add(sc);"
        "var after=[]; var ds=rel.destinations||[]; var member=false;"
        "for(var j=0;j<ds.length;j++){if(ds[j]&&ds[j].id){after.push({id:String(ds[j].id),entity:String(ds[j].entity||''),isValid:!!ds[j].isValid});"
        "if(String(ds[j].id)===String(sc.id)) member=true;}}"
        "if(member!==true) return JSON.stringify({ok:false,error:'SIDECHAIN_NOT_A_MEMBER',sidechains:after});"
        "return JSON.stringify({ok:true,membership:{relationship:'sidechains',cardinality:'ToMany',member:true,members:after,"
        "modulator_id:String(mod.id),sidechain_id:String(sc.id)},"
        "official_call:'SidechainModulator.relationships.sidechains.add(Sidechain)',"
        "proved_surface:'this_plan_sidechain_modulator_sidechains_add'});})()"
    )
    payload = _evaluate_official(adapter, script, kind="write")
    if payload.get("ok") is not True:
        raise ValueError(payload.get("error") or "official sidechains.add did not bind the this-plan Sidechain")
    return {
        "ok": True,
        "bound": True,
        "modulator_id": modulator_id,
        "bound_sidechain_id": sidechain_id,
        "membership": payload.get("membership"),
        "official_call": payload.get("official_call"),
        "proved_surface": SIDECHAIN_INPUT_FACTORY_PROVED_SURFACE,
        "recovery": "official_project_deleteObject_this_plan_modulator_and_sidechain_effect_then_event",
        "changed": True,
    }


@dataclass
class SidechainInputApplyContext:
    plan: Any
    expected_identity: dict[str, Any] | None


def refuse_unproved_sidechain_input_apply() -> None:
    raise FmodApplyRefused(
        sidechain_input_public_apply_refusal(),
        phase="sidechain_input_recovery_unproved", confirmation=None,
        public_execution_qualified=False,
        writes_may_have_applied=False, state_uncertain=False,
    )


def apply_sidechain_input_operation(
    adapter: Any, op: Any, data: dict[str, Any], ctx: SidechainInputApplyContext,
) -> Any:
    """Public Apply evaluate for a live-proved bind_sidechain_input operation.

    Unproved surfaces must be refused by the caller before operation-data
    substitution. Official sidechains.add JS is not rewritten here.
    """
    surface = proved_sidechain_input_surface(op, plan=ctx.plan)
    if surface is None:
        refuse_unproved_sidechain_input_apply()
    try:
        return official_apply_this_plan_sidechain_input(
            adapter, data, expected_identity=ctx.expected_identity,
        )
    except Exception as exc:
        raise FmodApplyRefused(
            str(exc),
            phase="sidechain_input_official_evaluate",
            confirmation=None,
            public_execution_qualified=False,
            writes_may_have_applied=True,
            state_uncertain=True,
        ) from exc
