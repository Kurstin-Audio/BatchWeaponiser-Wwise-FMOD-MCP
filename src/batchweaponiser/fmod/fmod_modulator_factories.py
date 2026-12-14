"""Official 2.03.14 AutomatableObject.addModulator on this-plan new Events.

Factory, FMOD Studio User Manual 2.03.14 (2026-05-28),
Project.Model.AutomatableObject:

    AutomatableObject.addModulator(modulatorType, propertyName)

The factory returns a Modulator for the named property. Its documented
types are RandomizerModulator, ADSRModulator, SidechainModulator and
AutopitchModulator.

This operation implements the official factory for RandomizerModulator,
SidechainModulator, and AutopitchModulator only. ADSRModulator stays on the
existing add_instrument_adsr path; this module does not re-offer ADSR or
copy envelope fields onto other types. LFOModulator is a documented type
but is not in the official addModulator allowlist and is refused. Seek and
spectral sidechain modulators appear in the UI modulator reference only and
are not official factory types.

Property names are the official addModulator example subset volume and
pitch. UI modulator-reference labels (amount, depth, rate, range, sidechain
input, and similar) are not factory arguments and are not accepted.
Sidechain input binding is not an official addModulator argument. Official
ManagedRelationship.add on SidechainModulator.relationships.sidechains is
implemented as bind_sidechain_input, not invented as a factory field.

This source admits only live-proved this-plan owners: MultiSound,
SingleSound (including parameter-sheet and playlist SingleSound), 
ProgrammerSound, EventSound, and EventMixerMaster (mixerGroup), each with
the exact type-property pairs that were official-delete proved. Other
AutomatableObject kinds are not invented from the base class alone. Official
same-property addModulator can return an existing modulator; public apply
requires a new id whose entity matches the requested type.
Observed official Examples / container-graph relationship name used for
fixture readback: AutomatableObject.modulators -> Modulator (entity is the
concrete official type). Property-storage field names are not claimed.

Recovery: MODULATOR_FACTORY_RECOVERY_PROVED is False. Official
project.deleteObject of these modulator types has not been live-proved on
this source. Public apply must refuse before any write. Live Studio
admission stays closed. This is a plan operation, not a public MCP tool
expansion, and not a working-bridge upgrade.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from batchweaponiser.fmod.fmod_apply_refused import FmodApplyRefused
from batchweaponiser.fmod.fmod_plan import is_operation_ref

ADD_MODULATOR_OPERATION = "add_modulator"
RANDOMIZER_MODULATOR = "RandomizerModulator"
SIDECHAIN_MODULATOR = "SidechainModulator"
AUTOPITCH_MODULATOR = "AutopitchModulator"
ADSR_MODULATOR = "ADSRModulator"
LFO_MODULATOR = "LFOModulator"
OFFICIAL_FACTORY_TYPES = frozenset({
    RANDOMIZER_MODULATOR, SIDECHAIN_MODULATOR, AUTOPITCH_MODULATOR,
})
# Official allowlist includes ADSR, but that type stays on add_instrument_adsr.
OFFICIAL_ADDMODULATOR_ALLOWLIST = OFFICIAL_FACTORY_TYPES | {ADSR_MODULATOR}
OFFICIAL_EXAMPLE_PROPERTY_NAMES = frozenset({"volume", "pitch"})

THIS_PLAN_SOUND_OPERATIONS = frozenset({
    "add_single_instrument",
    "add_timeline_multi_instrument",
    "add_timeline_programmer_sound",
    "add_timeline_event_instrument",
    "add_playlist_single_sound",
    "add_parameter_single_instrument",
})

MAX_MODULATOR_FACTORY_OPERATIONS_PER_EVENT = 8
MAX_MODULATOR_FACTORY_OPERATIONS_PER_PLAN = 16

MODULATOR_FACTORY_RECOVERY_PROVED = False

_META_FIELDS = frozenset({"declared_targets", "touches_metadata", "touches_disk"})
_ALLOWED_FIELDS = frozenset({"event", "instrument", "modulator_type", "property_name"})
_FADE_TOKENS = (
    "fade", "fadein", "fadeout", "fadeincurve", "fadeoutcurve", "fadecurve",
)
_FORBIDDEN_UI_OR_RANGE_FIELDS = frozenset({
    "amount", "min", "max", "range", "depth", "rate", "phase", "shape",
    "direction", "polarity", "frequency", "sidechain", "sidechain_input",
    "input", "parameter", "attack_ms", "hold_ms", "decay_ms", "release_ms",
    "initial_db", "peak_db", "sustain_db", "final_db", "points", "position",
    "value",
})


def modulator_factory_recovery_proved() -> bool:
    return MODULATOR_FACTORY_RECOVERY_PROVED is True


def has_modulator_factory_operation(plan: Any) -> bool:
    return any(
        getattr(op, "enabled", True) and getattr(op, "type", None) == ADD_MODULATOR_OPERATION
        for op in getattr(plan, "operations", [])
    )


def modulator_factory_public_apply_refusal(*, loaded_bridge_sha256: Any = None) -> str:
    del loaded_bridge_sha256
    return (
        "Official addModulator public apply is refused before any write: "
        "project.deleteObject recovery of RandomizerModulator, SidechainModulator, "
        "and AutopitchModulator is not proved on this source. Live admission stays "
        "closed. LFOModulator is not in the official addModulator allowlist. "
        "UI modulator-reference labels, property ranges, and sidechain input "
        "bindings are not official factory arguments and are not accepted. "
        "ADSR remains on add_instrument_adsr."
    )


def official_add_modulator_call(owner_expr: str, modulator_type: str, property_name: str) -> str:
    """Official AutomatableObject.addModulator string-form call text; not executed live."""
    _require_safe_identifier(owner_expr, "owner expression")
    if modulator_type not in OFFICIAL_ADDMODULATOR_ALLOWLIST:
        raise ValueError("modulator_type is outside the official addModulator allowlist")
    if property_name not in OFFICIAL_EXAMPLE_PROPERTY_NAMES:
        raise ValueError("property_name is outside the official example subset")
    return f'{owner_expr}.addModulator("{modulator_type}", "{property_name}")'


def official_example_calls() -> dict[str, str]:
    """Official-manual example call texts, plus allowlisted types using the same property subset."""
    return {
        "sound_volume_randomizer": official_add_modulator_call(
            "sound", RANDOMIZER_MODULATOR, "volume"),
        "sound_pitch_adsr_manual_example": official_add_modulator_call(
            "sound", ADSR_MODULATOR, "pitch"),
        "sound_pitch_autopitch": official_add_modulator_call(
            "sound", AUTOPITCH_MODULATOR, "pitch"),
        "sound_volume_sidechain": official_add_modulator_call(
            "sound", SIDECHAIN_MODULATOR, "volume"),
    }


def validate_modulator_factory_fields(data: dict[str, Any], prior_refs: set[str] | None = None) -> list[str]:
    errors: list[str] = []
    prior = prior_refs if prior_refs is not None else set()
    extra = set(data) - _ALLOWED_FIELDS - _META_FIELDS
    if extra:
        errors.append(
            "add_modulator has unknown fields; UI modulator labels, ranges, "
            "sidechain inputs, LFO, and invented factory arguments are not accepted: "
            + ", ".join(sorted(map(str, extra)))
        )
    if extra & _FORBIDDEN_UI_OR_RANGE_FIELDS:
        errors.append("add_modulator must not carry UI, range, envelope, or sidechain-input fields")
    for key, value in data.items():
        if _looks_like_fade(key) or _looks_like_fade(value):
            errors.append("add_modulator must not touch fade objects or fade fields")
            break
    event = data.get("event")
    if not isinstance(event, str) or not is_operation_ref(event):
        errors.append("event must be an exact prior create_event operation, not an existing object")
    elif event not in prior:
        errors.append("event refers to an operation that has not created an object yet: " + event)
    instrument = data.get("instrument")
    if not isinstance(instrument, str) or not is_operation_ref(instrument):
        errors.append("instrument must be an exact prior this-plan Sound operation, not an existing object")
    elif instrument not in prior:
        errors.append("instrument refers to an operation that has not created an object yet: " + instrument)
    modulator_type = data.get("modulator_type")
    if modulator_type == LFO_MODULATOR:
        errors.append(
            "LFOModulator is a documented type but is not in the official "
            "addModulator allowlist and is not accepted"
        )
    elif modulator_type == ADSR_MODULATOR:
        errors.append(
            "ADSRModulator stays on add_instrument_adsr; add_modulator does not "
            "re-offer ADSR or copy envelope fields onto this factory"
        )
    elif modulator_type not in OFFICIAL_FACTORY_TYPES:
        errors.append(
            "modulator_type must be RandomizerModulator, SidechainModulator, "
            "or AutopitchModulator"
        )
    property_name = data.get("property_name")
    if property_name not in OFFICIAL_EXAMPLE_PROPERTY_NAMES:
        errors.append("property_name must be one of the official addModulator examples volume or pitch")
    return errors


def validate_modulator_factory_plan(plan: Any) -> list[str]:
    errors: list[str] = []
    ops = [op for op in plan.operations if op.enabled]
    by_id = {"op:" + op.id: op for op in ops}
    factory_ops = [op for op in ops if op.type == ADD_MODULATOR_OPERATION]
    if not factory_ops:
        return errors
    if len(factory_ops) > MAX_MODULATOR_FACTORY_OPERATIONS_PER_PLAN:
        errors.append(
            "plan exceeds the official addModulator budget of "
            + str(MAX_MODULATOR_FACTORY_OPERATIONS_PER_PLAN) + " operations"
        )
    per_event: dict[str, int] = {}
    for op in factory_ops:
        event = op.data.get("event")
        per_event[event] = per_event.get(event, 0) + 1
        if per_event[event] > MAX_MODULATOR_FACTORY_OPERATIONS_PER_EVENT:
            errors.append(
                "event " + str(event) + " exceeds the official addModulator "
                "budget of " + str(MAX_MODULATOR_FACTORY_OPERATIONS_PER_EVENT)
            )
        event_op = by_id.get(event)
        if event_op is None or event_op.type != "create_event":
            errors.append("add_modulator event must be this plan's create_event")
            continue
        instrument = by_id.get(op.data.get("instrument"))
        if instrument is not None and instrument.type == "create_event" and "op:" + instrument.id == event:
            pass
        elif instrument is None or instrument.type not in THIS_PLAN_SOUND_OPERATIONS:
            errors.append("add_modulator instrument must be this plan's Sound or this plan's Event mixer master")
        elif instrument.data.get("event") != event and not _playlist_sound_on_event(instrument, by_id, event) and not _parameter_sheet_sound_on_event(instrument, by_id, event):
            errors.append("add_modulator instrument belongs to a different Event")
    return errors


def authorization_parent_and_entity(op: Any) -> tuple[str, str]:
    return op.data.get("instrument"), op.data.get("modulator_type")


def verify_modulator_readback(graph: dict[str, Any], *, owner_id: str, modulator_id: str, modulator_type: str) -> None:
    """Confirm observed modulators membership and official concrete entity."""
    if modulator_type not in OFFICIAL_FACTORY_TYPES:
        raise ValueError("modulator_type is outside the implemented official factory subset")
    nodes, edges = _graph_nodes_edges(graph)
    owner = nodes.get(owner_id)
    modulator = nodes.get(modulator_id)
    if not owner:
        raise ValueError("modulator owner is missing from the graph")
    if not modulator or modulator.get("entity") != modulator_type or modulator.get("isValid") is False:
        raise ValueError("created modulator is missing, invalid, or has the wrong entity")
    members = _destination_ids(owner, "modulators", edges)
    if modulator_id not in members:
        raise ValueError("owner.modulators does not contain the new modulator")


def _require_safe_identifier(value: str, label: str) -> None:
    if not isinstance(value, str) or not value or any(ch in value for ch in "\r\n;{}\"'`"):
        raise ValueError(label + " is not a safe official call expression")


def _looks_like_fade(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    compact = value.replace("_", "").replace("-", "").lower()
    return any(token in compact for token in _FADE_TOKENS)


def _parameter_sheet_sound_on_event(owner: Any, by_id: dict[str, Any], event: str) -> bool:
    if owner.type != "add_parameter_single_instrument":
        return False
    track = by_id.get(owner.data.get("track"))
    return track is not None and track.data.get("event") == event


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
            raise ValueError("modulator relationship " + name + " has an unreadable destination")
    return ids


MODULATOR_FACTORY_PROVED_SURFACE_THIS_PLAN_MULTISOUND = "this_plan_timeline_multi_sound"
MODULATOR_FACTORY_PROVED_PAIRS = frozenset({
    (RANDOMIZER_MODULATOR, "volume"),
    (SIDECHAIN_MODULATOR, "volume"),
    (AUTOPITCH_MODULATOR, "pitch"),
})
MODULATOR_FACTORY_ENTITIES = frozenset({
    RANDOMIZER_MODULATOR, SIDECHAIN_MODULATOR, AUTOPITCH_MODULATOR,
})
MODULATOR_FACTORY_PROVED_SURFACES = {
    "this_plan_timeline_multi_sound": {
        "owner_operation": "add_timeline_multi_instrument",
        "owner_entity": "MultiSound",
        "instrument_is_event_mixer": False,
        "pairs": MODULATOR_FACTORY_PROVED_PAIRS,
    },
    "this_plan_single_sound": {
        "owner_operation": "add_single_instrument",
        "owner_entity": "SingleSound",
        "instrument_is_event_mixer": False,
        "pairs": frozenset({
            (RANDOMIZER_MODULATOR, "volume"),
            (RANDOMIZER_MODULATOR, "pitch"),
            (SIDECHAIN_MODULATOR, "volume"),
            (SIDECHAIN_MODULATOR, "pitch"),
            (AUTOPITCH_MODULATOR, "volume"),
            (AUTOPITCH_MODULATOR, "pitch"),
        }),
    },
    "this_plan_programmer_sound": {
        "owner_operation": "add_timeline_programmer_sound",
        "owner_entity": "ProgrammerSound",
        "instrument_is_event_mixer": False,
        "pairs": frozenset({
            (RANDOMIZER_MODULATOR, "volume"),
            (SIDECHAIN_MODULATOR, "volume"),
            (AUTOPITCH_MODULATOR, "pitch"),
        }),
    },
    "this_plan_event_mixer_master": {
        "owner_operation": "create_event",
        "owner_entity": "EventMixerMaster",
        "instrument_is_event_mixer": True,
        "pairs": frozenset({
            (RANDOMIZER_MODULATOR, "volume"),
            (RANDOMIZER_MODULATOR, "pitch"),
            (SIDECHAIN_MODULATOR, "volume"),
            (SIDECHAIN_MODULATOR, "pitch"),
            (AUTOPITCH_MODULATOR, "volume"),
            (AUTOPITCH_MODULATOR, "pitch"),
        }),
    },
    "this_plan_parameter_sheet_single_sound": {
        "owner_operation": "add_parameter_single_instrument",
        "owner_entity": "SingleSound",
        "instrument_is_event_mixer": False,
        "pairs": frozenset({
            (RANDOMIZER_MODULATOR, "volume"),
            (AUTOPITCH_MODULATOR, "pitch"),
        }),
    },
    "this_plan_playlist_single_sound": {
        "owner_operation": "add_playlist_single_sound",
        "owner_entity": "SingleSound",
        "instrument_is_event_mixer": False,
        "pairs": frozenset({
            (RANDOMIZER_MODULATOR, "volume"),
            (AUTOPITCH_MODULATOR, "pitch"),
        }),
    },
    "this_plan_event_sound": {
        "owner_operation": "add_timeline_event_instrument",
        "owner_entity": "EventSound",
        "instrument_is_event_mixer": False,
        "pairs": frozenset({
            (RANDOMIZER_MODULATOR, "volume"),
            (RANDOMIZER_MODULATOR, "pitch"),
            (SIDECHAIN_MODULATOR, "volume"),
            (SIDECHAIN_MODULATOR, "pitch"),
            (AUTOPITCH_MODULATOR, "volume"),
            (AUTOPITCH_MODULATOR, "pitch"),
        }),
    },
}


def proved_modulator_factory_surface(op: Any, *, plan: Any = None) -> str | None:
    """Return the live-proved official surface name, or None.

    Global MODULATOR_FACTORY_RECOVERY_PROVED stays False. Public apply is
    scope-bound to the surfaces below, each with official addModulator,
    membership readback, and independent project.deleteObject evidence:

    - this-plan MultiSound: Randomizer volume, Sidechain volume, Autopitch
      pitch (2026-11-21)
    - this-plan SingleSound: those three pairs plus Randomizer pitch,
      Autopitch volume, and Sidechain pitch (2026-11-23 18:40 and 18:41
      Asia/Shanghai)
    - this-plan ProgrammerSound: Randomizer volume, Autopitch pitch
      (2026-11-23 18:41:55 Asia/Shanghai) and Sidechain volume
      (2026-11-23 19:40:12 Asia/Shanghai)
    - this-plan EventMixerMaster via mixerGroup.addModulator: Randomizer
      volume (2026-11-23 18:40:14 Asia/Shanghai) plus Autopitch volume,
      Randomizer pitch, Sidechain volume, Autopitch pitch and Sidechain
      pitch (2026-11-23 19:40:12 Asia/Shanghai)
    - this-plan parameter-sheet SingleSound: Randomizer volume and
      Autopitch pitch (2026-11-23 19:40:12 Asia/Shanghai)
    - this-plan playlist SingleSound: Randomizer volume and Autopitch
      pitch (2026-11-23 19:51:28 Asia/Shanghai)
    - this-plan EventSound: all six official volume/pitch pairs of
      Randomizer, Sidechain and Autopitch (2026-11-23 19:58:50
      Asia/Shanghai). Public EventSound host requires the Event
      namespace reader to accept SnapshotModule as a derived EventSound
      consumer already present in official Examples.

    LFO, ADSR, unlisted owners, and unlisted type-property pairs are not
    this proof. Event cascade is not this proof.
    """
    typ = getattr(op, "type", None)
    data = getattr(op, "data", None) or {}
    if typ != ADD_MODULATOR_OPERATION:
        return None
    pair = (data.get("modulator_type"), data.get("property_name"))
    instrument = data.get("instrument")
    if not isinstance(instrument, str) or not is_operation_ref(instrument):
        return None
    if plan is None:
        if pair in MODULATOR_FACTORY_PROVED_PAIRS:
            return MODULATOR_FACTORY_PROVED_SURFACE_THIS_PLAN_MULTISOUND
        return None
    owner = None
    op_id = instrument[3:]
    for item in getattr(plan, "operations", []):
        if getattr(item, "id", None) == op_id:
            owner = item
            break
    event = data.get("event")
    for name, surface in MODULATOR_FACTORY_PROVED_SURFACES.items():
        if pair not in surface["pairs"]:
            continue
        if surface["instrument_is_event_mixer"]:
            if getattr(owner, "type", None) == "create_event" and "op:" + getattr(owner, "id", "") == event:
                return name
            continue
        if getattr(owner, "type", None) != surface["owner_operation"]:
            continue
        by_id = {("op:" + item.id): item for item in getattr(plan, "operations", []) if getattr(item, "id", None)}
        if getattr(owner, "data", {}).get("event") != event and not _playlist_sound_on_event(owner, by_id, event) and not _parameter_sheet_sound_on_event(owner, by_id, event):
            continue
        return name
    return None


def modulator_factory_plan_on_proved_surfaces(plan: Any) -> bool:
    ops = [
        op for op in getattr(plan, "operations", [])
        if getattr(op, "enabled", True) and getattr(op, "type", None) == ADD_MODULATOR_OPERATION
    ]
    if not ops:
        return False
    if not all(proved_modulator_factory_surface(op, plan=plan) is not None for op in ops):
        return False
    seen=set()
    for op in ops:
        key=( (getattr(op, 'data', None) or {}).get('instrument'),
              (getattr(op, 'data', None) or {}).get('property_name') )
        if key in seen:
            # Official addModulator of SidechainModulator on volume, after a live
            # RandomizerModulator already occupied that property, returned the existing
            # Randomizer (same id) and did not create a second member. Same-property
            # Randomizer+Sidechain therefore stays refused on this official factory.
            return False
        seen.add(key)
    return True


def modulator_factory_public_apply_allowed(plan: Any) -> bool:
    return modulator_factory_plan_on_proved_surfaces(plan) is True


def official_apply_proved_modulator_factory(adapter, op, data, *, expected_identity, plan=None):
    """Execute one live-proved official addModulator via identity-guarded evaluate."""
    from batchweaponiser.fmod.fmod_automation_factories import (
        _evaluate_official, _expected_identity, _identity_preamble,
    )

    surface_name = proved_modulator_factory_surface(op, plan=plan)
    surface = MODULATOR_FACTORY_PROVED_SURFACES.get(surface_name or "")
    if surface is None:
        raise ValueError("modulator factory surface is not live-proved for public apply")
    event_id = data.get("event")
    sound_id = data.get("instrument")
    modulator_type = data.get("modulator_type")
    property_name = data.get("property_name")
    owner_entity = surface["owner_entity"]
    mixer_master = surface["instrument_is_event_mixer"] is True
    if not isinstance(event_id, str) or not event_id:
        raise ValueError("proved addModulator requires the this-plan Event id")
    if not isinstance(sound_id, str) or not sound_id:
        raise ValueError("proved addModulator requires the this-plan owner id")
    if mixer_master and sound_id != event_id:
        raise ValueError("EventMixerMaster addModulator instrument must be this plan's Event id")
    expected = _expected_identity(expected_identity)
    expected.update({
        "event_id": event_id,
        "sound_id": sound_id,
        "modulator_type": modulator_type,
        "property_name": property_name,
        "owner_entity": owner_entity,
        "mixer_master": "1" if mixer_master else "0",
    })
    official_call_js = (
        "'sound.addModulator(\"' + expected.modulator_type + '\", \"' + expected.property_name + '\")'"
    )
    script = (
        "(function(){" + _identity_preamble(expected) +
        "var ev=studio.project.lookup(expected.event_id);"
        "if(!ev||!ev.isValid||String(ev.entity)!=='Event') throw new Error('HOST_EVENT_MISMATCH');"
        "var sound=null;"
        "if(expected.mixer_master==='1'){"
        "if(expected.sound_id!==expected.event_id) throw new Error('MIXER_MASTER_OWNER_MISMATCH');"
        "sound=ev.masterTrack&&ev.masterTrack.mixerGroup;"
        "}else{sound=studio.project.lookup(expected.sound_id);}"
        "if(!sound||!sound.isValid||String(sound.entity)!==expected.owner_entity) throw new Error('OWNER_MISSING');"
        "if(typeof sound.addModulator!=='function') throw new Error('ADD_MODULATOR_NOT_A_FUNCTION');"
        "var before=[]; if(sound.relationships&&sound.relationships.modulators){"
        "var dest=sound.relationships.modulators.destinations||[];"
        "for(var i=0;i<dest.length;i++){if(dest[i]&&dest[i].id) before.push(String(dest[i].id));}}"
        "var ret=sound.addModulator(expected.modulator_type, expected.property_name);"
        "if(!ret||!ret.id) return JSON.stringify({ok:false,error:'factory returned no object'});"
        "var created={id:String(ret.id),entity:String(ret.entity||''),isValid:!!ret.isValid,"
        "name:(ret.name===undefined?null:String(ret.name))};"
        "if(created.entity!==expected.modulator_type) return JSON.stringify({ok:false,error:'EXISTING_OR_WRONG_TYPE',created:created,before:before});"
        "for(var b=0;b<before.length;b++){if(before[b]===created.id) return JSON.stringify({ok:false,error:'EXISTING_MODULATOR_REUSED',created:created,before:before});}"
        "var members=[];var member=false;"
        "if(sound.relationships&&sound.relationships.modulators){"
        "var after=sound.relationships.modulators.destinations||[];"
        "for(var j=0;j<after.length;j++){if(after[j]&&after[j].id){members.push(String(after[j].id));"
        "if(String(after[j].id)===created.id)member=true;}}}"
        "return JSON.stringify({ok:true,created:created,membership:{owner_id:String(sound.id),"
        "owner_entity:String(sound.entity||''),relationship:'modulators',member:member,members:members},"
        "official_call:" + official_call_js + "});})()"
    )
    payload = _evaluate_official(adapter, script, kind="write")
    created = payload.get("created") if payload.get("ok") is True else None
    if not isinstance(created, dict) or not created.get("id") or created.get("isValid") is not True:
        raise ValueError(payload.get("error") or "official addModulator did not return a valid object")
    if created.get("entity") != modulator_type:
        raise ValueError("official addModulator returned an unexpected entity")
    if (payload.get("membership") or {}).get("member") is not True:
        raise ValueError("official addModulator readback did not observe modulators membership")
    return {
        "id": created["id"],
        "entity": created["entity"],
        "name": created.get("name"),
        "isValid": True,
        "official_call": payload.get("official_call"),
        "membership": payload.get("membership"),
        "proved_surface": surface_name,
        "recovery": "official_project_deleteObject_entity",
    }

def official_delete_proved_modulator_factory_entities(
    adapter, created_rows, *, expected_identity, settle_seconds=8.0,
):
    """Entity-level official project.deleteObject of this-plan modulator objects."""
    import time
    from batchweaponiser.fmod.fmod_automation_factories import (
        _evaluate_official, _expected_identity, _identity_preamble,
        _lookup_object, _valid_instance_ids,
    )

    expected = _expected_identity(expected_identity)
    rows = [
        row for row in (created_rows or [])
        if isinstance(row, dict) and row.get("entity") in MODULATOR_FACTORY_ENTITIES and row.get("id")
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



@dataclass
class ModulatorFactoryApplyContext:
    plan: Any
    expected_identity: dict[str, Any] | None


def refuse_unproved_modulator_factory_apply() -> None:
    raise FmodApplyRefused(
        modulator_factory_public_apply_refusal(),
        phase="modulator_factory_recovery_unproved", confirmation=None,
        public_execution_qualified=False,
        writes_may_have_applied=False, state_uncertain=False,
    )


def apply_modulator_factory_operation(
    adapter: Any, op: Any, data: dict[str, Any], ctx: ModulatorFactoryApplyContext,
) -> Any:
    """Public Apply evaluate for a live-proved add_modulator operation.

    Unproved surfaces must be refused by the caller before operation-data
    substitution. Official addModulator JS is not rewritten here.
    """
    surface = proved_modulator_factory_surface(op, plan=ctx.plan)
    if surface is None:
        refuse_unproved_modulator_factory_apply()
    try:
        return official_apply_proved_modulator_factory(
            adapter, op, data, expected_identity=ctx.expected_identity, plan=ctx.plan,
        )
    except Exception as exc:
        raise FmodApplyRefused(
            str(exc),
            phase="modulator_factory_official_evaluate",
            confirmation=None,
            public_execution_qualified=False,
            writes_may_have_applied=True,
            state_uncertain=True,
        ) from exc
