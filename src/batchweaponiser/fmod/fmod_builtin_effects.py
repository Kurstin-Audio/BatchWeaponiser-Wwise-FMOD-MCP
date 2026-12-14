"""Official 2.03.14 MixerBusEffectChain.addEffect builtin allowlist placement.

Factory: MixerBusEffectChain.addEffect(effectDefinition)
    FMOD Studio User Manual 2.03.14 (2026-05-28), Project.Model.MixerEffect.
    The factory appends a MixerEffect. The scripting reference accepts
    presets, shared effects, and the documented effect-type strings.

This module only admits the official *string* allowlist on this plan's new
Event master track effect chain. EffectPreset, shared MixerEffect objects,
plugin identifiers, parameter writes, insert-at-index, ConvolutionReverb
setIRFromFilePath, and types outside the official published addEffect
string list (including ITEchoEffect, MixerBusFader, MixerBusPanner and
MixerSend) are refused. model.Sidechain is a documented mixer effect.
Live 2.03.14 (2026-11-23 18:40:14 Asia/Shanghai) accepted
effectChain.addEffect("Sidechain"), returned entity Sidechain, and
official deleteObject recovered it. That live-proved string is admitted
here even though the published addEffect string list omitted the name.

Official addEffect text does not name the ToMany relationship or a rollback
API. Membership and "end of the chain" checks use the same observed ordered
`effects` relationship already modeled for MixerBusEffectChain in this tree.
Recovery uses official project.deleteObject(managedObject) on the returned
effect only and checks its Boolean acknowledgement. If membership or the prior chain order cannot be re-proved
after failure, the outcome stays fail-closed and uncertain. Live Studio
admission stays closed.

This path is not add_event_plugin_effect / workspace.createPlugin.
"""
from __future__ import annotations

from typing import Any

from batchweaponiser.fmod.fmod_project_identity import same_bound_project
from batchweaponiser.fmod.fmod_plugin_effects import _inspect_effect_graph

BUILTIN_EFFECT_OPERATION = "add_event_builtin_effect"
# Official 2.03.14 MixerBusEffectChain.addEffect string allowlist, in manual order.
BUILTIN_EFFECT_TYPES = (
    "ThreeEQEffect",
    "ChannelMixEffect",
    "ChorusEffect",
    "CompressorEffect",
    "ConvolutionReverbEffect",
    "DistortionEffect",
    "DelayEffect",
    "FlangerEffect",
    "GainEffect",
    "LimiterEffect",
    "MultibandEqEffect",
    "PitchShifterEffect",
    "SFXReverbEffect",
    "TransceiverEffect",
    "TremoloEffect",
    "HighpassEffect",
    "HighpassSimpleEffect",
    "LowpassEffect",
    "LowpassSimpleEffect",
    "ParamEqEffect",
    "SpatialiserEffect",
    "ObjectSpatialiserEffect",
    "LoudnessMeter",
)
BUILTIN_EFFECT_TYPE_SET = frozenset(BUILTIN_EFFECT_TYPES)
# Live-proved official addEffect string omitted from the published list.
LIVE_PROVED_ADDEFFECT_TYPES = ("Sidechain",)
LIVE_PROVED_ADDEFFECT_TYPE_SET = frozenset(LIVE_PROVED_ADDEFFECT_TYPES)
PUBLIC_BUILTIN_EFFECT_TYPE_SET = BUILTIN_EFFECT_TYPE_SET | LIVE_PROVED_ADDEFFECT_TYPE_SET
OFFICIAL_EXAMPLE_EFFECT_TYPE = "GainEffect"
_ALLOWED_FIELDS = frozenset({"event", "effect_type", "declared_targets", "touches_metadata", "touches_disk"})


def is_official_builtin_effect_type(value: Any) -> bool:
    return isinstance(value, str) and value in PUBLIC_BUILTIN_EFFECT_TYPE_SET


def validate_builtin_effect_fields(data: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    extra = set(data) - _ALLOWED_FIELDS
    if extra:
        errors.append(
            "add_event_builtin_effect has unknown fields; plugin identifiers, "
            "EffectPreset/shared MixerEffect objects, parameter writes, IR paths, "
            "insert index and invented addEffect arguments are not accepted: "
            + ", ".join(sorted(map(str, extra)))
        )
    effect_type = data.get("effect_type")
    if not is_official_builtin_effect_type(effect_type):
        errors.append(
            "effect_type must be an exact official 2.03.14 MixerBusEffectChain.addEffect "
            "string from the closed builtin allowlist; plugin identifiers, "
            "EffectPreset, shared MixerEffect and types outside that list are refused"
        )
    event = data.get("event")
    if not isinstance(event, str) or not event.startswith("op:"):
        errors.append("event must be an exact prior create_event operation, not an existing object")
    return errors


def _destination_ids(node: dict[str, Any], name: str) -> list[str]:
    relation = (node.get("relationships") or {}).get(name) or {}
    values = relation.get("destinations") or []
    ids: list[str] = []
    for item in values:
        if isinstance(item, str) and item:
            ids.append(item)
        elif isinstance(item, dict) and item.get("id"):
            ids.append(str(item["id"]))
        else:
            raise ValueError("builtin effect relationship " + name + " has an unreadable destination")
    return ids


def _one_id(node: dict[str, Any], name: str) -> str | None:
    values = _destination_ids(node, name)
    return values[0] if len(values) == 1 else None


def verify_builtin_effect_readback(adapter, plan, created_refs, operation_results, identity):
    """Confirm the official addEffect result sits at the end of the new Event master chain."""
    result = {"passed": False, "problems": []}
    try:
        ops = [op for op in plan.operations if op.enabled and op.type == BUILTIN_EFFECT_OPERATION]
        if not ops:
            result["passed"] = True
            return result
        for op in ops:
            event_ref = op.data["event"]
            event_id = created_refs.get(event_ref)
            effect_id = created_refs.get("op:" + op.id)
            expected_type = op.data["effect_type"]
            row = next((item for item in operation_results if item.get("id") == op.id), None)
            if not event_id or not effect_id:
                raise ValueError("builtin effect creation refs are missing")
            if not isinstance(row, dict) or not isinstance(row.get("details"), dict):
                raise ValueError("builtin effect receipt is missing")
            details = row["details"]
            if details.get("id") != effect_id or details.get("entity") != expected_type or details.get("isValid") is not True:
                raise ValueError("builtin effect receipt does not match the official addEffect ManagedObject")
            graph = _inspect_effect_graph(adapter, event_id)
            if not isinstance(graph, dict):
                raise ValueError("builtin effect graph is unreadable")
            if graph.get("observed_stable") is False or graph.get("complete") is False:
                raise ValueError("builtin effect graph is incomplete")
            if not same_bound_project(graph.get("project_path") or graph.get("project_file"), graph.get("workspace_id"), identity):
                raise ValueError("builtin effect graph identity disagrees")
            nodes = {str(node["id"]): node for node in graph.get("nodes") or [] if isinstance(node, dict) and node.get("id")}
            event = nodes.get(event_id)
            effect = nodes.get(effect_id)
            if not event or event.get("entity") != "Event":
                raise ValueError("builtin effect Event is missing from the graph")
            if not effect or effect.get("entity") != expected_type or effect.get("isValid") is False:
                raise ValueError("created builtin effect is missing, invalid, or has the wrong entity")
            master_id = _one_id(event, "masterTrack")
            master = nodes.get(master_id) if master_id else None
            if not master:
                raise ValueError("new Event is missing masterTrack")
            mixer_id = _one_id(master, "mixerGroup")
            mixer = nodes.get(mixer_id) if mixer_id else None
            chain_id = _one_id(mixer, "effectChain") if mixer else None
            chain = nodes.get(chain_id) if chain_id else None
            if not chain or chain.get("entity") != "MixerBusEffectChain":
                raise ValueError("master track is missing MixerBusEffectChain")
            relation = (chain.get("relationships") or {}).get("effects") or {}
            if relation.get("cardinality") != "ToMany":
                raise ValueError("master effect chain effects membership is not a ToMany relationship")
            if relation.get("ordered") is not True and relation.get("isOrdered") is not True:
                raise ValueError(
                    "master effect chain order is unreadable; official addEffect placement "
                    "at the end of the chain cannot be proved"
                )
            members = _destination_ids(chain, "effects")
            if effect_id not in members:
                raise ValueError("master effect chain does not contain the new builtin effect")
            later_ids = []
            seen = False
            for later in plan.operations:
                if not later.enabled:
                    continue
                if later.id == op.id:
                    seen = True
                    continue
                if not seen:
                    continue
                if later.type in {BUILTIN_EFFECT_OPERATION, "add_event_plugin_effect"}:
                    later_id = created_refs.get("op:" + later.id)
                    if not later_id:
                        raise ValueError("later this-plan effect creation refs are missing")
                    later_ids.append(later_id)
            suffix = members[members.index(effect_id) + 1:]
            # Official addEffect places the result at the end at creation time.
            # A later this-plan official effect (another addEffect or
            # workspace.createPlugin owner assignment) may legally append after
            # it. An unknown or reordered trailing identity is still a failure.
            if later_ids:
                if suffix != later_ids:
                    raise ValueError(
                        "official addEffect result is not at the end of the master effect chain; "
                        "later this-plan official effects do not match the trailing membership"
                    )
            elif members[-1] != effect_id:
                raise ValueError("official addEffect result is not at the end of the master effect chain")
            owner_values = ((effect.get("relationships") or {}).get("owner") or {}).get("destinations") or []
            if owner_values:
                owner_id = _destination_ids(effect, "owner")
                if owner_id != [chain_id]:
                    raise ValueError("builtin effect owner is present but is not the master effect chain")
        result["passed"] = True
    except Exception as exc:
        result["problems"].append(str(exc))
    return result


def official_apply_live_proved_sidechain_effect(adapter, data, *, expected_identity):
    """Official MixerBusEffectChain.addEffect('Sidechain') on this-plan Event."""
    from batchweaponiser.fmod.fmod_automation_factories import (
        _evaluate_official, _expected_identity, _identity_preamble,
    )

    event_id = data.get("event")
    if not isinstance(event_id, str) or not event_id:
        raise ValueError("live-proved Sidechain addEffect requires this-plan Event id")
    if data.get("effect_type") != "Sidechain":
        raise ValueError("official Sidechain addEffect is limited to effect_type Sidechain")
    expected = _expected_identity(expected_identity)
    expected.update({"event_id": event_id, "effect_type": "Sidechain"})
    script = (
        "(function(){" + _identity_preamble(expected) +
        "var ev=studio.project.lookup(expected.event_id);"
        "if(!ev||!ev.isValid||String(ev.entity)!=='Event') throw new Error('HOST_EVENT_MISMATCH');"
        "var chain=ev.masterTrack&&ev.masterTrack.mixerGroup&&ev.masterTrack.mixerGroup.effectChain;"
        "if(!chain||typeof chain.addEffect!=='function') throw new Error('EFFECT_CHAIN_MISSING');"
        "var before=[]; if(chain.relationships&&chain.relationships.effects){"
        "var dest=chain.relationships.effects.destinations||[];"
        "for(var i=0;i<dest.length;i++){if(dest[i]&&dest[i].id) before.push(String(dest[i].id));}}"
        "var ret=chain.addEffect('Sidechain');"
        "if(!ret||!ret.id) return JSON.stringify({ok:false,error:'addEffect returned no object'});"
        "var created={id:String(ret.id),entity:String(ret.entity||''),isValid:!!ret.isValid};"
        "if(created.entity!=='Sidechain') return JSON.stringify({ok:false,error:'UNEXPECTED_ENTITY',created:created});"
        "var members=[]; var member=false; var last=false;"
        "if(chain.relationships&&chain.relationships.effects){"
        "var after=chain.relationships.effects.destinations||[];"
        "for(var j=0;j<after.length;j++){if(after[j]&&after[j].id){members.push(String(after[j].id));"
        "if(String(after[j].id)===created.id) member=true;}}"
        "if(members.length&&members[members.length-1]===created.id) last=true;}"
        "if(member!==true||last!==true) return JSON.stringify({ok:false,error:'NOT_END_OF_CHAIN',created:created,members:members});"
        "return JSON.stringify({ok:true,created:created,membership:{relationship:'effects',member:true,end_of_chain:true,before:before,after:members},"
        "official_call:'effectChain.addEffect(\"Sidechain\")'});})()"
    )
    payload = _evaluate_official(adapter, script, kind="write")
    created = payload.get("created") if payload.get("ok") is True else None
    if not isinstance(created, dict) or not created.get("id") or created.get("isValid") is not True:
        raise ValueError(payload.get("error") or "official addEffect(Sidechain) did not return a valid object")
    if created.get("entity") != "Sidechain":
        raise ValueError("official addEffect(Sidechain) returned an unexpected entity")
    return {
        "id": created["id"],
        "entity": created["entity"],
        "isValid": True,
        "official_call": payload.get("official_call"),
        "membership": payload.get("membership"),
        "proved_surface": "this_plan_event_master_addEffect_Sidechain",
        "recovery": "official_project_deleteObject_entity",
        "published_addeffect_string_list_omitted": True,
    }


def official_delete_live_proved_sidechain_effects(adapter, created_rows, *, expected_identity, settle_seconds=8.0):
    """Entity-level official project.deleteObject of this-plan Sidechain effects only."""
    import time
    from batchweaponiser.fmod.fmod_automation_factories import (
        _evaluate_official, _expected_identity, _identity_preamble, _lookup_object,
    )

    expected = _expected_identity(expected_identity)
    rows = [
        row for row in (created_rows or [])
        if isinstance(row, dict) and row.get("entity") == "Sidechain" and row.get("id")
    ]
    receipts = []
    all_ok = True
    for row in rows:
        object_id = str(row["id"])
        before = _lookup_object(adapter, object_id)
        script = (
            "(function(){" + _identity_preamble({**expected, "oid": object_id, "entity": "Sidechain"}) +
            "var o=studio.project.lookup(expected.oid);"
            "if(!o) return JSON.stringify({found:false,deleted:false});"
            "if(!o.isValid) return JSON.stringify({found:true,deleted:false,already_invalid:true,isValid:false});"
            "if(String(o.entity)!=='Sidechain') throw new Error('DELETE_ENTITY_MISMATCH');"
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
        while True:
            final_lookup = _lookup_object(adapter, object_id)
            if not final_lookup.get("found") or final_lookup.get("isValid") is False:
                confirmed = True
                break
            if time.time() >= deadline:
                break
            time.sleep(0.25)
        if immediate.get("deleted") is not True and immediate.get("already_invalid") is not True:
            confirmed = False
        receipt = {
            "id": object_id, "entity": "Sidechain", "method": "studio.project.deleteObject",
            "result": "deleted" if confirmed else "unconfirmed", "cascade": False,
            "confirmed": confirmed, "before": before, "immediate": immediate,
            "final_lookup": final_lookup, "in_valid_instances": False,
        }
        if not confirmed:
            all_ok = False
        receipts.append(receipt)
    return {"ok": all_ok, "receipts": receipts, "method": "studio.project.deleteObject", "cascade": False}

