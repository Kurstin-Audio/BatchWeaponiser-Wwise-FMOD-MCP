"""Dedicated, fail-closed plans for discrete FMOD parameter selectors."""

from __future__ import annotations

import copy
import hashlib
import json
import math
from pathlib import Path
from typing import Any

from batchweaponiser.fmod.fmod_plan import make_fmod_plan, operation_ref, preview_summary
from batchweaponiser.fmod.fmod_authorization import normalize_authorization_scope, validate_authorization_scope
from batchweaponiser.fmod.fmod_scalars import ADSR_ENVELOPE_FIELDS, scalar_equal, validate_scalar_value

SELECTOR_OPERATION_TYPES = frozenset(
    {
        "attach_parameter_preset",
        "create_group_track",
        "add_parameter_single_instrument",
        "add_instrument_adsr",
        "set_event_max_voices",
        "verify_parameter_selector",
    }
)

ALLOWED_PARAMETER_TYPES = frozenset({"UserDiscrete", "UserEnumeration"})
ALLOWED_EXISTING_FIELDS = frozenset({"isCutoff"})


def canonical_sha256(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def validate_selector_semantics(plan: Any) -> None:
    from batchweaponiser.fmod.fmod_playlist_modes import validate_mode_plan
    validate_mode_plan(plan)
    from batchweaponiser.fmod.fmod_container_contract import validate_container_plan
    validate_container_plan(plan)
    from batchweaponiser.fmod.fmod_envelope_creation import standalone_envelope, validate_envelope_plan
    validate_envelope_plan(plan)
    enabled = [op for op in plan.operations if op.enabled]
    selector_ops = [op for op in enabled if op.type in SELECTOR_OPERATION_TYPES and not standalone_envelope(op)]
    contracts = [op for op in enabled if op.type == "verify_parameter_selector"]
    if selector_ops and len(contracts) != 1:
        from batchweaponiser.fmod.fmod_parameter_conditions import has_parameter_condition_operation, parameter_condition_plan_on_proved_surfaces
        attach_only = all(op.type == "attach_parameter_preset" for op in selector_ops)
        if not (
            attach_only
            and not contracts
            and has_parameter_condition_operation(plan)
            and parameter_condition_plan_on_proved_surfaces(plan) is True
        ):
            raise ValueError("parameter-selector plans require exactly one semantic contract")
    if contracts:
        contract = contracts[0]
        data = contract.data
        if data.get('event_instance_limit') is not None or any(op.type=='set_event_max_voices' for op in enabled):
            raise ValueError('Selector instance limit requires the separate physical EventMixerMaster contract; composition is not yet qualified')
        if "track_name" in data:
            from batchweaponiser.fmod.fmod_plan import is_safe_fmod_name
            if not is_safe_fmod_name(data["track_name"]):
                raise ValueError("selector contract requires a safe exact track_name when provided")
        if enabled[-1] is not contract:
            from batchweaponiser.fmod.fmod_parameter_conditions import (
                ADD_PARAMETER_CONDITION_OPERATION,
                parameter_condition_plan_on_proved_surfaces,
            )
            trailing = enabled[enabled.index(contract) + 1:]
            from batchweaponiser.fmod.fmod_modulator_factories import (
                ADD_MODULATOR_OPERATION,
                modulator_factory_plan_on_proved_surfaces,
            )
            allowed_trailing = {ADD_PARAMETER_CONDITION_OPERATION, ADD_MODULATOR_OPERATION}
            proved_conditions = (
                any(op.type == ADD_PARAMETER_CONDITION_OPERATION for op in trailing)
                and parameter_condition_plan_on_proved_surfaces(plan) is True
            ) or not any(op.type == ADD_PARAMETER_CONDITION_OPERATION for op in trailing)
            proved_modulators = (
                any(op.type == ADD_MODULATOR_OPERATION for op in trailing)
                and modulator_factory_plan_on_proved_surfaces(plan) is True
            ) or not any(op.type == ADD_MODULATOR_OPERATION for op in trailing)
            if not (
                trailing
                and all(op.type in allowed_trailing for op in trailing)
                and proved_conditions
                and proved_modulators
            ):
                raise ValueError("selector contract must be the final enabled operation")
        if any(op.type in {"add_single_instrument", "set_property", "set_reference", "create_timeline_track",
                          "add_timeline_multi_instrument", "add_timeline_event_instrument", "add_timeline_programmer_sound", "add_playlist_single_sound", "initialize_playlist_weights"} for op in enabled):
            raise ValueError("Timeline/generic writes cannot satisfy a parameter-selector contract")
        event, parameter = data.get("event"), data.get("parameter")
        mappings = data.get("mappings")
        if not isinstance(mappings, list) or not mappings:
            raise ValueError("selector contract needs complete mappings")
        pairs = []
        for mapping in mappings:
            if (not isinstance(mapping, dict) or type(mapping.get("parameter_value")) is not int
                    or not isinstance(mapping.get("audio_file"), str)):
                raise ValueError("selector mapping needs an integer slot and exact audio reference")
            pairs.append((mapping["parameter_value"], mapping["audio_file"]))
        if len({slot for slot, _ in pairs}) != len(pairs):
            raise ValueError("selector contract contains overlapping slots")
        transition = data.get("transition")
        if transition not in {"cut", "ahdsr"}:
            raise ValueError("selector transition must be cut or ahdsr")
        if not data.get("expected_parameter_sha256"):
            raise ValueError("selector contract requires Parameter CAS hash")
        if not str(event).startswith("op:") and not data.get("expected_event_graph_sha256"):
            raise ValueError("existing selector Event requires graph CAS hash")
        by_type = lambda kind: [op for op in enabled if op.type == kind]
        attachments, tracks = by_type("attach_parameter_preset"), by_type("create_group_track")
        if "track_name" in data and any(op.data.get("name") != data["track_name"] for op in tracks):
            raise ValueError("created track name differs from the reviewed selector contract")
        sounds, envelopes = by_type("add_parameter_single_instrument"), by_type("add_instrument_adsr")
        if sounds:
            if len(attachments) != 1 or len(tracks) != 1:
                raise ValueError("selector requires one parameter attachment and one track")
            if attachments[0].data.get("event") != event or attachments[0].data.get("parameter") != parameter:
                raise ValueError("parameter attachment differs from the selector contract")
            if tracks[0].data.get("event") != event:
                raise ValueError("selector track belongs to a different Event")
            actual = []
            for sound in sounds:
                d = sound.data
                if (d.get("track") != operation_ref(tracks[0].id)
                        or d.get("parameter") != operation_ref(attachments[0].id)
                        or d.get("transition") != transition):
                    raise ValueError("sound track/page/transition differs from the selector contract")
                actual.append((d.get("parameter_value"), d.get("audio_file")))
            if sorted(actual) != sorted(pairs):
                raise ValueError("sound operations differ from the complete selector mapping")
        elif attachments or tracks:
            raise ValueError("selector attachment/track without complete sound mappings")
        if transition == "cut" and envelopes:
            raise ValueError("Cut contract cannot create ADSR modulators")
        if transition == "ahdsr":
            expected_envelope = data.get("envelope")
            if not _envelope_shape(expected_envelope):
                raise ValueError("ADSR contract requires the full explicit envelope")
            for key, value in expected_envelope.items():
                if not _envelope_number(key, value):
                    raise ValueError("ADSR contract envelope values must be finite and times non-negative")
            if (sounds or envelopes) and len(envelopes) != len(mappings):
                raise ValueError("ADSR contract requires one envelope per mapped sound")
            instruments = [op.data.get("instrument") for op in envelopes]
            if len(set(instruments)) != len(instruments):
                raise ValueError("multiple envelopes target the same instrument")
            if sounds and set(instruments) != {operation_ref(op.id) for op in sounds}:
                raise ValueError("ADSR instruments differ from the selector sounds")
            for op in envelopes:
                if ({key for key in ENVELOPE_FIELDS if key in op.data} != set(expected_envelope)
                        or any(not _envelope_number(key, op.data.get(key)) or op.data.get(key) != value
                               for key, value in expected_envelope.items())):
                    raise ValueError("ADSR operation differs from the reviewed envelope")
        for op in by_type("set_event_max_voices"):
            if op.data.get("event") != event or data.get("event_instance_limit") != 1 or op.data.get("value") != 1:
                raise ValueError("Event instance limit differs from the selector contract")
        for kind, field in (("assign_to_bank", "bank"), ("route_event_output", "bus")):
            for op in by_type(kind):
                if op.data.get("event") != event or op.data.get(field) != data.get(field):
                    raise ValueError(field + " assignment differs from the selector contract")
    request = str(getattr(plan, "request", "") or "").lower()
    # Official RandomizerModulator / "randomizer" in a plan title is not a
    # playlist random-mode request.
    request_for_mode = request.replace("randomizermodulator", " ").replace("randomizer", " ")
    from batchweaponiser.fmod.fmod_playlist_weights import validate_playlist_weight_semantics
    configured, containers = validate_playlist_weight_semantics(plan)
    container_ops = any(op.type in {"create_timeline_track", "add_timeline_multi_instrument", "add_timeline_event_instrument", "add_timeline_programmer_sound", "add_playlist_single_sound", "initialize_playlist_weights"} for op in enabled)
    if (container_ops and (any(word in request_for_mode for word in ("random", "shuffle", "随机"))
            or (any(word in request_for_mode for word in ("weight", "权重")) and (not configured or configured != containers)))):
        from batchweaponiser.fmod.fmod_modulator_factories import (
            has_modulator_factory_operation,
            modulator_factory_plan_on_proved_surfaces,
        )
        playlist_mode_ops = any(
            op.type in {"initialize_playlist_weights", "set_playlist_weights", "copy_playlist_modes"}
            for op in enabled
        )
        proved_modulator_without_playlist_mode = (
            has_modulator_factory_operation(plan)
            and modulator_factory_plan_on_proved_surfaces(plan) is True
            and not playlist_mode_ops
        )
        if not proved_modulator_without_playlist_mode:
            raise ValueError("container creation primitives do not yet satisfy a random-mode or weight design contract")
    parameter_intent = any(word in request for word in (
        "parameter", "参数", "分值", "分参数", "cut", "adsr", "ahdsr"
    ))
    if parameter_intent and any(op.type in {"add_single_instrument", "add_timeline_multi_instrument", "add_timeline_event_instrument", "add_timeline_programmer_sound"} for op in enabled):
        from batchweaponiser.fmod.fmod_parameter_conditions import has_parameter_condition_operation, parameter_condition_plan_on_proved_surfaces
        # A live-proved SingleSound condition plan is not a discrete parameter-selector
        # request. The title/request keyword scan must not refuse the existing public
        # add_single_instrument factory when that condition surface is admitted.
        proved_condition_on_admitted_instrument = (
            has_parameter_condition_operation(plan)
            and parameter_condition_plan_on_proved_surfaces(plan) is True
            and any(op.type in {"add_single_instrument", "add_timeline_multi_instrument"} for op in enabled)
            and not any(op.type in {
                "add_timeline_event_instrument",
                "add_timeline_programmer_sound",
            } for op in enabled)
        )
        if not proved_condition_on_admitted_instrument:
            raise ValueError(
                "Timeline add_single_instrument cannot satisfy a parameter-selector request; "
                "use draft_fmod_parameter_selector"
            )


ENVELOPE_FIELDS = ADSR_ENVELOPE_FIELDS

LEGACY_ENVELOPE_FIELDS = frozenset(ENVELOPE_FIELDS) - {"hold_ms", "decay_ms"}


def _envelope_shape(envelope: Any) -> bool:
    # Old six-field contracts retain their exact scope; new drafts always bind
    # all eight values. Never accept one unreviewed optional timing on a write.
    return type(envelope) is dict and set(envelope) in (LEGACY_ENVELOPE_FIELDS, set(ENVELOPE_FIELDS))


def _envelope_number(field: str, value: Any) -> bool:
    try:
        validate_scalar_value(ENVELOPE_FIELDS[field], value)
        return True
    except (KeyError, ValueError):
        return False


def read_selector_parameter(adapter: Any, ref: str) -> dict[str, Any]:
    reader = getattr(adapter, "describe_selector_parameter", adapter.describe_parameter)
    return reader(ref)


def selector_graph_problems(adapter: Any, graph: dict[str, Any], parameter: dict[str, Any],
                            contract: dict[str, Any], *, check_transition: bool = True) -> list[str]:
    """Single semantic oracle for post-write verification and manual idempotency.

    Missing evidence is a failure, not a warning. An exclusive trigger slot does
    not promise that release tails from a previous slot cannot overlap in time.
    """
    problems: list[str] = []
    if not graph.get("found") or not graph.get("complete") or not graph.get("graph_sha256"):
        return ["Event graph is missing or incomplete"]
    if graph.get("graph_version") != 2 or not isinstance(graph.get("edges"), list):
        return ["Event graph lacks versioned ownership/sheet edges"]
    if (not parameter.get("found") or parameter.get("problems")
            or parameter.get("parameter_type") not in ALLOWED_PARAMETER_TYPES
            or not parameter.get("parameter_sha256")):
        return ["Parameter definition is incomplete or unsupported"]
    nodes = graph.get("nodes") or []
    ids = {row.get("id"): row for row in nodes}
    edges = graph["edges"]
    def targets(source: str, relation: str) -> set[str]:
        return {edge["target"] for edge in edges if edge.get("source") == source and edge.get("relationship") == relation}
    proxies = [row for row in nodes if row.get("entity") == "ParameterProxy"]
    tracks = [row for row in nodes if row.get("entity") == "GroupTrack"]
    sounds = [row for row in nodes if row.get("kind") == "sound"]
    if len(proxies) != 1 or proxies[0].get("parameterId") != parameter.get("parameter_id"):
        problems.append("expected one ParameterProxy bound to the exact existing Parameter")
    if len(tracks) != 1:
        problems.append("expected exactly one dedicated GroupTrack")
    else:
        track_id = tracks[0].get("id")
        mixers = targets(track_id, "mixerGroup")
        mixer = ids.get(next(iter(mixers))) if len(mixers) == 1 else None
        props = mixer.get("properties") if type(mixer) is dict else None
        name = props.get("name") if type(props) is dict else None
        if (not mixer or mixer.get("entity") != "EventMixerGroup" or type(name) is not str
                or targets(mixer.get("id"), "groupTrack") != {track_id}
                or ("name" in mixer and mixer["name"] != name)):
            problems.append("dedicated track lacks exact reciprocal mixer/name evidence")
        elif "track_name" in contract and (
                type(contract["track_name"]) is not str or name != contract["track_name"]):
            problems.append("dedicated track name differs from the reviewed contract; no automatic rename")
    if any(row.get("entity") in {"ActionSheet", "Automator"} or "Condition" in str(row.get("entity"))
           or str(row.get("entity", "")).startswith("Automation") for row in nodes):
        problems.append("ActionSheet/condition/automation content makes selector semantics unprovable")
    if any(row.get("entity") != "SingleSound" for row in sounds):
        problems.append("Event contains additional or unsupported sound-producing modules")
    mappings = contract.get("mappings") or []
    if len(sounds) != len(mappings):
        problems.append("SingleSound count differs from the complete mapping")
    by_slot = {}
    for sound in sounds:
        props = sound.get("properties")
        props = props if type(props) is dict else {}
        enabled, chance = props.get("triggerProbabilityEnabled"), props.get("triggerProbability")
        valid_chance = type(chance) in (int, float) and 0 <= chance <= 100
        if type(enabled) is not bool or not valid_chance:
            problems.append("sound lacks typed trigger probability evidence (boolean enabled and 0..100 percent)")
        elif enabled and chance != 100:
            problems.append("probability-triggered sound cannot satisfy unconditional parameter selection")
        if any(field in sound and not scalar_equal(sound[field], props.get(field))
               for field in ("triggerProbabilityEnabled", "triggerProbability")):
            problems.append("sound trigger probability projection disagrees with its properties")
        slot = sound.get("start")
        if type(slot) not in (int, float) or not math.isfinite(slot) or int(slot) != slot or slot in by_slot:
            problems.append("sound has a non-integer or duplicate slot")
            continue
        by_slot[slot] = sound
        if type(sound.get("length")) not in (int, float) or sound["length"] != 1:
            problems.append("sound does not occupy exactly one discrete slot")
        if (sound.get("page") != "parameter" or len(proxies) != 1
                or sound.get("sheetId") != proxies[0].get("id")):
            problems.append("sound is not on the exact ParameterProxy page")
        owners = {edge["source"] for edge in edges if edge.get("relationship") == "modules"
                  and edge.get("target") == sound.get("id")
                  and ids.get(edge.get("source"), {}).get("entity") in {"GroupTrack", "MasterTrack"}}
        owners |= targets(sound.get("id"), "audioTrack")
        if len(tracks) != 1 or owners != {tracks[0].get("id")}:
            problems.append("sound is not owned solely by the dedicated GroupTrack")
    for mapping in mappings:
        sound = by_slot.get(mapping.get("parameter_value"))
        audio = adapter.resolve(mapping.get("audio_file"))
        if not sound or not audio or audio.get("entity") != "AudioFile":
            problems.append("mapping slot/audio could not be resolved")
        elif not (sound.get("audioFileId") == audio["id"]
                  if audio.get("id") and sound.get("audioFileId")
                  else sound.get("audioFile") == mapping.get("audio_file")):
            problems.append("mapped audio differs from the reviewed AudioFile")
    if set(by_slot) != {row.get("parameter_value") for row in mappings}:
        problems.append("parameter slots differ from the complete mapping")
    event = graph.get("event") or {}
    if contract.get("event_instance_limit") is not None:
        problems.append("Selector graph cannot prove a physical EventMixerMaster instance limit; Event.maxVoices is not evidence")
    for field, relationship in (("bank", "banks"), ("bus", "output")):
        if contract.get(field):
            destination = adapter.resolve(contract[field]) or {}
            actual = targets(event.get("id"), relationship)
            if destination.get("id") not in actual:
                problems.append(field + " relationship differs from the contract")
    if not check_transition:
        return problems
    modulators = [row for row in nodes if str(row.get("entity", "")).endswith("Modulator")]
    transition = contract.get("transition")
    if transition == "cut":
        if modulators or any(row.get("isCutoff") is not True for row in sounds):
            problems.append("Cut requires isCutoff=true and no modulators")
    elif transition == "ahdsr":
        envelope = contract.get("envelope") or {}
        if not _envelope_shape(envelope) or any(not _envelope_number(k, v) for k, v in envelope.items()):
            problems.append("ADSR contract lacks exact envelope values")
        if type(envelope) is not dict:
            envelope = {}
        assigned: set[str] = set()
        for sound in sounds:
            automators = targets(sound.get("id"), "automators")
            direct = targets(sound.get("id"), "modulators")
            for automator in automators:
                row = ids.get(automator, {})
                if row.get("propertyName") == "volume" or row.get("property") == "volume":
                    direct |= targets(automator, "modulators")
            mods = [row for row in modulators if row.get("id") in direct]
            if sound.get("isCutoff") is not False or len(mods) != 1 or mods[0].get("entity") != "ADSRModulator":
                problems.append("ADSR requires exactly one volume envelope per non-cutoff sound")
                continue
            mod = mods[0]
            volume_owned = any(mod["id"] in targets(owner, "modulators")
                               and (ids.get(owner, {}).get("propertyName") == "volume" or ids.get(owner, {}).get("property") == "volume")
                               for owner in automators)
            if (not volume_owned and mod.get("nameOfPropertyBeingModulated") != "volume"
                    and mod.get("propertyName") != "volume" and mod.get("property") != "volume"):
                problems.append("ADSR volume attachment is unproven")
            explicit_owner = targets(mod["id"], "objectBeingModulated")
            if explicit_owner != {sound.get("id")} and (explicit_owner or set(envelope) == set(ENVELOPE_FIELDS)):
                problems.append("ADSR refers to a different modulated object")
            if mod["id"] in assigned:
                problems.append("ADSR is shared across sounds")
            assigned.add(mod["id"])
            if any(not _envelope_number(field, mod.get(ENVELOPE_FIELDS[field]))
                   or mod.get(ENVELOPE_FIELDS[field]) != expected
                   for field, expected in envelope.items() if field in ENVELOPE_FIELDS):
                problems.append("ADSR envelope values differ from the contract")
        if assigned != {row.get("id") for row in modulators}:
            problems.append("Event contains unaccounted modulators")
    else:
        problems.append("unknown selector transition")
    return sorted(set(problems))


def _event_conflicts(graph: dict[str, Any]) -> list[str]:
    if not graph or not graph.get("found"):
        return []
    if not graph.get("complete"):
        return ["existing Event graph is incomplete; topology cannot be authorized"]
    nodes = graph.get("nodes") or []
    timeline = [row for row in nodes if row.get("page") == "timeline" and row.get("kind") == "sound"]
    sheets = [row for row in nodes if row.get("entity") == "ActionSheet"]
    sounds = [row for row in nodes if row.get("kind") == "sound"]
    problems: list[str] = []
    if timeline:
        problems.append("existing Event contains Timeline sound modules that would require deletion")
    if sheets:
        problems.append("existing Event contains ActionSheet content, so strict single-sound playback is unprovable")
    if sounds and not graph.get("parameter_selector"):
        problems.append("existing Event contains non-selector sound modules")
    return problems


def verify_selector_existing_delta(adapter: Any, before: dict[str, Any], after: dict[str, Any],
                                   operations: list[Any]) -> None:
    """Protect every observed pre-existing node, not just its Metadata filename.

    Only the selector isCutoff setter may change existing properties. Old
    edges must survive; additions between existing objects are not migrations.
    The semantic oracle separately accounts for the newly created selector.
    """
    if any(not graph.get("complete") or not graph.get("graph_sha256")
           or graph.get("graph_version") != 2 for graph in (before, after)):
        raise ValueError("selector delta requires complete versioned graphs")
    allowed: dict[str, dict[str, Any]] = {}
    for op in operations:
        if not op.enabled:
            continue
        field, ref, value = None, None, None
        if op.type == "set_event_max_voices":
            raise ValueError("Selector instance limit requires the separate physical EventMixerMaster contract; Event.maxVoices is not authority")
        elif op.type == "add_instrument_adsr":
            field, ref, value = "isCutoff", op.data["instrument"], False
        if field and not ref.startswith("op:"):
            target = adapter.resolve(ref) or {}
            if not target.get("id"):
                raise ValueError("selector delta cannot resolve an authorized scalar target")
            allowed.setdefault(target["id"], {})[field] = value
    old = {row["id"]: row for row in before.get("nodes", [])}
    new = {row["id"]: row for row in after.get("nodes", [])}
    for identifier, node in old.items():
        expected = copy.deepcopy(node)
        for field, value in allowed.get(identifier, {}).items():
            expected[field] = value
            if field in expected.get("properties", {}):
                expected["properties"][field] = value
        if new.get(identifier) != expected:
            raise ValueError("undeclared existing selector node change: " + identifier)
    expected_event = copy.deepcopy(before.get("event") or {})
    expected_event.update(allowed.get(expected_event.get("id"), {}))
    if after.get("event") != expected_event:
        raise ValueError("undeclared existing Event scalar change")
    edge_key = lambda row: (row["source"], row["relationship"], row["target"])
    old_edges = {edge_key(row) for row in before.get("edges", [])}
    new_edges = {edge_key(row) for row in after.get("edges", [])}
    if old_edges - new_edges:
        raise ValueError("selector mutation removed existing relationships")
    allowed_extensions = {
        ("Event", "parameters", "ParameterProxy"),
        ("Event", "groupTracks", "GroupTrack"),
        ("ParameterProxy", "modules", "SingleSound"),
        ("SingleSound", "modulators", "ADSRModulator"),
        ("SingleSound", "automators", "Automator"),
        ("Automator", "modulators", "ADSRModulator"),
    }
    for source, relationship, target in new_edges - old_edges:
        if source not in old:
            continue
        extension = (old[source].get("entity"), relationship, new.get(target, {}).get("entity"))
        if target in old or extension not in allowed_extensions:
            raise ValueError("undeclared existing selector relationship change: " + str((source, relationship, target)))


def validate_selector_live(adapter: Any, plan: Any) -> None:
    """Refuse an incompatible existing topology before the first mutation."""
    from batchweaponiser.fmod.fmod_envelope_creation import validate_envelope_plan, validate_envelope_graph,validate_envelope_batch
    standalone=validate_envelope_plan(plan)
    if len(standalone)>1:validate_envelope_batch(adapter,plan)
    else:
        for op in standalone:validate_envelope_graph(adapter,op.data)
    enabled = [op for op in plan.operations if op.enabled]
    contracts = [op for op in enabled if op.type == "verify_parameter_selector"]
    if not contracts:
        return
    contract = contracts[0].data
    event_ref = contract["event"]
    if event_ref.startswith("op:"):
        return  # creation collision and parameter CAS are checked per operation
    graph = adapter.inspect_event_graph(event_ref, max_nodes=10000)
    parameter = read_selector_parameter(adapter, contract["parameter"])
    if not graph.get("complete") or graph.get("graph_sha256") != contract.get("expected_event_graph_sha256"):
        raise ValueError("existing Event graph changed or is incomplete")
    if parameter.get("parameter_sha256") != contract.get("expected_parameter_sha256"):
        raise ValueError("Parameter definition changed or is incomplete")
    creating_sounds = any(op.type == "add_parameter_single_instrument" for op in enabled)
    nodes = graph.get("nodes") or []
    if creating_sounds:
        # Adding another layer would violate the complete selector contract.
        conflicts = [row.get("id") for row in nodes if row.get("kind") == "sound"
                     or row.get("entity") in {"GroupTrack", "ActionSheet"}
                     or "Condition" in str(row.get("entity"))]
        proxies = [row for row in nodes if row.get("entity") == "ParameterProxy"]
        if (conflicts or len(proxies) > 1
                or any(row.get("parameterId") != parameter.get("parameter_id") for row in proxies)):
            raise ValueError("existing content requires a separately authorized migration; conflicting objects: " + str(conflicts))
    else:
        if not any(op.type == "add_instrument_adsr" for op in enabled):
            if any(op.type not in {"set_event_max_voices", "verify_parameter_selector"} for op in enabled):
                raise ValueError("existing selector scalar-only plan contains unrelated operations")
            problems = selector_graph_problems(adapter, graph, parameter,
                {**contract, "event_instance_limit": None})
            if problems:
                raise ValueError("existing selector does not match the reviewed topology: " + "; ".join(problems))
            return
        if contract.get("transition") != "ahdsr":
            raise ValueError("existing selector writes support only exact Cut-to-ADSR upgrade")
        problems = selector_graph_problems(adapter, graph, parameter,
            {**contract, "transition": "cut", "event_instance_limit": None})
        if problems:
            raise ValueError("existing selector is not an exact Cut upgrade source: " + "; ".join(problems))
        sound_ids = {row["id"] for row in nodes if row.get("entity") == "SingleSound"}
        instrument_ids = set()
        for op in enabled:
            if op.type == "add_instrument_adsr":
                target = adapter.resolve(op.data["instrument"]) or {}
                instrument_ids.add(target.get("id"))
        if instrument_ids != sound_ids:
            raise ValueError("ADSR upgrade targets differ from the exact Event sounds")


def draft_parameter_selector_plan(
    adapter: Any,
    *,
    event_path: str,
    parameter_ref: str,
    mappings: list[dict[str, Any]],
    transition: str = "cut",
    event_instance_limit: int | None = None,
    bank: str | None = None,
    bus: str | None = None,
    track_name: str = "MCP Parameter Selector",
    attack_ms: float = 500.0,
    release_ms: float = 500.0,
    hold_ms: float = 0.0,
    decay_ms: float = 0.0,
    initial_db: float = -80.0,
    peak_db: float = 0.0,
    sustain_db: float = 0.0,
    final_db: float = -80.0,
    request: str = "Create an FMOD discrete parameter selector",
) -> dict[str, Any]:
    if not isinstance(event_path, str) or not event_path.startswith("event:/") or event_path == "event:/":
        raise ValueError("event_path must name one exact non-root event:/ path")
    if transition not in {"cut", "ahdsr"}:
        raise ValueError("transition must be cut or ahdsr")
    if event_instance_limit is not None and (type(event_instance_limit) is not int or event_instance_limit != 1):
        raise ValueError("event_instance_limit is either omitted or exactly 1")
    if event_instance_limit is not None:
        raise ValueError("Selector instance limit requires the separate physical EventMixerMaster contract; selector integration is not qualified and Event.maxVoices plans cannot be generated")
    for field, value in (("attack_ms", attack_ms), ("release_ms", release_ms),
                         ("hold_ms", hold_ms), ("decay_ms", decay_ms),
                         ("initial_db", initial_db), ("peak_db", peak_db),
                         ("sustain_db", sustain_db), ("final_db", final_db)):
        if not _envelope_number(field, value):
            raise ValueError(field + " must be finite and within supported AHDSR bounds: 0..60000 ms or -80..10 dB")
    if not mappings:
        raise ValueError("mappings must not be empty")
    if transition == "cut" and (hold_ms != 0 or decay_ms != 0):
        raise ValueError("Hold/Decay timings require transition=ahdsr")
    envelope = {"attack_ms": attack_ms, "release_ms": release_ms, "initial_db": initial_db,
                "hold_ms": hold_ms, "decay_ms": decay_ms,
                "peak_db": peak_db, "sustain_db": sustain_db, "final_db": final_db}

    requested_parameter_ref=parameter_ref
    parameter = read_selector_parameter(adapter, parameter_ref)
    if isinstance(parameter,dict) and parameter.get('entity')=='GameParameter':
        original=copy.deepcopy(parameter)
        if original.get('found') is not True or original.get('problems') or not original.get('parameter_sha256'):
            raise ValueError('Requested GameParameter definition is incomplete or unreadable')
        resolution=adapter.resolve_parameter_preset(parameter_ref)
        if (type(resolution) is not dict or resolution.get('complete') is not True
                or resolution.get('parameter_id')!=original.get('parameter_id') or not resolution.get('preset_ref')):
            raise ValueError('GameParameter could not be mapped to one exact existing Preset')
        parameter_ref=resolution['preset_ref'];parameter=read_selector_parameter(adapter, parameter_ref)
        fields=('parameter_id','parameter_type','minimum','maximum','initial_value','enumeration_labels','is_global')
        again=read_selector_parameter(adapter, requested_parameter_ref)
        if (not parameter or parameter.get('found') is not True or parameter.get('entity')!='ParameterPreset' or parameter.get('id')!=parameter_ref
                or parameter.get('problems') or original.get('problems')
                or type(again) is not dict or again.get('found') is not True or again.get('problems')
                or again.get('parameter_sha256')!=original.get('parameter_sha256')
                or any(parameter.get(key)!=original.get(key) or again.get(key)!=original.get(key) for key in fields)):
            raise ValueError('Resolved Preset definition differs from the requested GameParameter')
    if not parameter or not parameter.get("found"):
        raise ValueError("parameter_ref does not resolve: " + parameter_ref)
    if parameter.get("problems"):
        raise ValueError("parameter definition is not safely readable: " + "; ".join(parameter["problems"]))
    parameter_type = str(parameter.get("parameter_type") or "")
    if parameter_type not in ALLOWED_PARAMETER_TYPES:
        raise ValueError("parameter must be UserDiscrete or UserEnumeration, got " + parameter_type)
    labels = list(parameter.get("enumeration_labels") or [])

    normalized_mappings: list[dict[str, Any]] = []
    slots: set[int] = set()
    audio_refs: set[str] = set()
    import_ops: list[dict[str, Any]] = []
    for index, raw in enumerate(mappings):
        if not isinstance(raw, dict):
            raise ValueError("mapping at index " + str(index) + " must be an object")
        has_value = "value" in raw
        has_label = "label" in raw
        if has_value == has_label:
            raise ValueError("each mapping needs exactly one of value or label")
        if has_label:
            label = str(raw["label"])
            matches = [i for i, item in enumerate(labels) if item == label]
            if len(matches) != 1:
                raise ValueError("parameter label must resolve exactly once: " + label)
            slot = matches[0]
        else:
            slot = raw["value"]
            if not isinstance(slot, int) or isinstance(slot, bool):
                raise ValueError("mapping value must be an integer")
        if slot in slots:
            raise ValueError("mapping values overlap at " + str(slot))
        if parameter_type == "UserEnumeration":
            if not 0 <= slot < len(labels):
                raise ValueError("mapping value is outside the parameter labels")
        else:
            minimum, maximum = parameter.get("minimum"), parameter.get("maximum")
            if type(minimum) not in (int, float) or type(maximum) not in (int, float):
                raise ValueError("discrete parameter range is unknown")
            if not math.isfinite(minimum) or not math.isfinite(maximum) or not minimum <= slot <= maximum:
                raise ValueError("mapping value is outside the discrete parameter range")
        slots.add(slot)
        audio = str(raw.get("audio_ref") or "")
        if not audio:
            raise ValueError("mapping audio_ref is required")
        if Path(audio).is_absolute():
            op_id = "selector_import_" + str(index)
            import_ops.append(
                {
                    "id": op_id,
                    "type": "import_audio",
                    "source_file": audio,
                    "asset_subdir": str(raw.get("asset_subdir") or ""),
                }
            )
            audio_ref = operation_ref(op_id)
        else:
            found = adapter.resolve(audio)
            if not found or found.get("entity") != "AudioFile":
                raise ValueError("audio_ref must resolve to AudioFile: " + audio)
            audio_ref = audio
            audio_refs.add(audio)
        normalized_mappings.append(
            {
                "parameter_value": slot,
                "label": labels[slot] if 0 <= slot < len(labels) else None,
                "audio_file": audio_ref,
            }
        )

    graph = adapter.inspect_event_graph(event_path, max_nodes=2000)
    conflicts = _event_conflicts(graph)
    if conflicts:
        raise ValueError("; ".join(conflicts))

    existing_event = adapter.resolve(event_path)
    if existing_event is not None and graph.get("parameter_selector"):
        contract_view = {"mappings": normalized_mappings, "transition": transition,
                         "envelope": envelope, "event_instance_limit": None,
                         "bank": bank, "bus": bus, "track_name": track_name}
        topology_problems = selector_graph_problems(adapter, graph, parameter, contract_view, check_transition=False)
        if topology_problems:
            raise ValueError("existing selector cannot be safely reused: " + "; ".join(topology_problems))
        nodes = graph.get("nodes") or []
        sounds = sorted(
            [row for row in nodes if row.get("entity") == "SingleSound" and row.get("page") != "timeline"],
            key=lambda row: float(row.get("start") or 0),
        )
        wanted = sorted(normalized_mappings, key=lambda row: row["parameter_value"])
        # The shared oracle above resolves aliases by GUID and verifies actual
        # relationship edges. A second path-string comparison breaks manual
        # topology idempotency for otherwise identical GUID/path inputs.
        cut_exact = not selector_graph_problems(adapter, graph, parameter, {**contract_view, "transition": "cut"})
        ahdsr_exact = not selector_graph_problems(adapter, graph, parameter, {**contract_view, "transition": "ahdsr"})
        if (transition == "cut" and cut_exact) or (transition == "ahdsr" and ahdsr_exact):
            plan = make_fmod_plan(request, [], title="FMOD parameter selector plan")
            result = plan.to_dict()
            result["fmod_preview"] = preview_summary(plan)
            result["parameter_selector_preview"] = {
                "event": event_path, "event_graph_sha256": graph.get("graph_sha256"),
                "parameter": parameter, "mappings": normalized_mappings,
                "transition": transition, "trigger_slots_exclusive": True,
                "release_tails_may_overlap": transition == "ahdsr",
                "event_instance_limit": event_instance_limit,
                "deletions": [], "idempotent": True,
            }
            result["authorization_scope"] = normalize_authorization_scope({"deletions": []})
            return result
        if transition == "cut" and ahdsr_exact:
            raise ValueError("changing an existing ADSR selector to Cut requires deleting modulators")
        scalar_only = (transition == "cut" and cut_exact) or (transition == "ahdsr" and ahdsr_exact)
        if scalar_only or (transition == "ahdsr" and cut_exact):
            operations = list(import_ops)
            existing_objects = []
            create_under = []
            for index, sound in enumerate([] if scalar_only else sounds):
                sound_ref = str(sound["id"])
                existing_objects.append({"ref": sound_ref, "allowed_fields": ["isCutoff"]})
                create_under.append({"ref": sound_ref, "types": ["ADSRModulator"]})
                operations.append({
                    "id": "selector_adsr_" + str(index), "type": "add_instrument_adsr",
                    "instrument": sound_ref, "attack_ms": attack_ms, "release_ms": release_ms,
                    "hold_ms": hold_ms, "decay_ms": decay_ms,
                    "initial_db": initial_db, "peak_db": peak_db, "sustain_db": sustain_db,
                    "final_db": final_db,
                    "expected_is_cutoff": True,
                })
            operations.append({"id": "selector_contract", "type": "verify_parameter_selector",
                "event": event_path, "parameter": parameter_ref, "mappings": copy.deepcopy(wanted),
                "transition": transition, "track_name": track_name,
                "envelope": envelope if transition == "ahdsr" else None, "bank": bank, "bus": bus,
                "event_instance_limit": event_instance_limit,
                "expected_event_graph_sha256": graph.get("graph_sha256"),
                "expected_parameter_sha256": parameter.get("parameter_sha256")})
            scope = normalize_authorization_scope({"existing_objects": existing_objects,
                "create_under": create_under, "audio_refs": sorted(audio_refs), "banks": [],
                "buses": [], "parameters": [parameter_ref], "deletions": []})
            plan = make_fmod_plan(request, operations, title=("FMOD parameter selector instance limit plan"
                if scalar_only else "FMOD parameter selector ADSR upgrade plan"))
            validate_authorization_scope(plan, scope)
            result = plan.to_dict(); result["fmod_preview"] = preview_summary(plan)
            result["authorization_scope"] = scope
            result["parameter_selector_preview"] = {"event": event_path,
                "event_graph_sha256": graph.get("graph_sha256"), "parameter": parameter,
                "mappings": wanted, "transition": transition, "trigger_slots_exclusive": True,
                "release_tails_may_overlap": transition == "ahdsr",
                "event_instance_limit": event_instance_limit,
                "deletions": [], "idempotent": False}
            return result
        raise ValueError("existing selector transition state is not safely recognized")

    operations: list[dict[str, Any]] = list(import_ops)
    event_ref = event_path
    create_under: list[dict[str, Any]] = []
    existing_objects: list[dict[str, Any]] = []
    if existing_event is None:
        components = event_path[len("event:/"):].split("/")
        parent_ref = "event:/"
        for index, component in enumerate(components[:-1]):
            path = "event:/" + "/".join(components[: index + 1])
            if adapter.resolve(path) is not None:
                parent_ref = path
                continue
            op_id = "selector_folder_" + str(index)
            operations.append(
                {"id": op_id, "type": "create_event_folder", "name": component, "parent_folder": parent_ref}
            )
            create_under.append({"ref": parent_ref, "types": ["EventFolder"]})
            parent_ref = operation_ref(op_id)
        event_op_id = "selector_event"
        operations.append(
            {"id": event_op_id, "type": "create_event", "name": components[-1], "parent_folder": parent_ref}
        )
        create_under.append({"ref": parent_ref, "types": ["Event"]})
        event_ref = operation_ref(event_op_id)
    else:
        existing_objects.append({"ref": event_path, "allowed_fields": []})

    attach_id = "selector_parameter"
    operations.append({"id": attach_id, "type": "attach_parameter_preset", "event": event_ref, "parameter": parameter_ref})
    create_under.append({"ref": event_ref, "types": ["ParameterProxy"]})
    track_id = "selector_track"
    operations.append({"id": track_id, "type": "create_group_track", "event": event_ref, "name": track_name})
    create_under.append({"ref": event_ref, "types": ["GroupTrack"]})
    sound_contract: list[dict[str, Any]] = []
    for index, mapping in enumerate(normalized_mappings):
        sound_id = "selector_sound_" + str(index)
        operations.append(
            {
                "id": sound_id,
                "type": "add_parameter_single_instrument",
                "track": operation_ref(track_id),
                "parameter": operation_ref(attach_id),
                "parameter_value": mapping["parameter_value"],
                "audio_file": mapping["audio_file"],
                "transition": transition,
            }
        )
        create_under.append({"ref": operation_ref(track_id), "types": ["SingleSound"]})
        if transition == "ahdsr":
            operations.append(
                {
                    "id": "selector_adsr_" + str(index),
                    "type": "add_instrument_adsr",
                    "instrument": operation_ref(sound_id),
                    "attack_ms": attack_ms,
                    "release_ms": release_ms,
                    "hold_ms": hold_ms,
                    "decay_ms": decay_ms,
                    "initial_db": initial_db,
                    "peak_db": peak_db,
                    "sustain_db": sustain_db,
                    "final_db": final_db,
                }
            )
            create_under.append({"ref": operation_ref(sound_id), "types": ["ADSRModulator"]})
        sound_contract.append(copy.deepcopy(mapping))
    if bank:
        operations.append({"id": "selector_bank", "type": "assign_to_bank", "event": event_ref, "bank": bank})
    if bus:
        operations.append({"id": "selector_bus", "type": "route_event_output", "event": event_ref, "bus": bus})
    operations.append(
        {
            "id": "selector_contract",
            "type": "verify_parameter_selector",
            "event": event_ref,
            "parameter": parameter_ref,
            "mappings": sound_contract,
            "transition": transition,
            "track_name": track_name,
            "envelope": envelope if transition == "ahdsr" else None,
            "bank": bank, "bus": bus,
            "event_instance_limit": event_instance_limit,
            "expected_event_graph_sha256": graph.get("graph_sha256") if graph and graph.get("found") else None,
            "expected_parameter_sha256": parameter.get("parameter_sha256"),
        }
    )

    scope = normalize_authorization_scope(
        {
            "existing_objects": existing_objects,
            "create_under": create_under,
            "audio_refs": sorted(audio_refs),
            "parameters": [parameter_ref],
            "imports": [{"source_file": op["source_file"], "asset_subdir": op["asset_subdir"]} for op in import_ops],
            "banks": [bank] if bank else [],
            "buses": [bus] if bus else [],
            "deletions": [],
        }
    )
    plan = make_fmod_plan(request, operations, title="FMOD parameter selector plan")
    # Validation also proves the draft did not accidentally derive a broader scope.
    validate_authorization_scope(plan, scope)
    result = plan.to_dict()
    result["fmod_preview"] = preview_summary(plan)
    result["parameter_selector_preview"] = {
        "requested_parameter_ref": requested_parameter_ref,
        "resolved_parameter_ref": parameter_ref,
        "event": event_path,
        "event_graph_sha256": graph.get("graph_sha256") if graph else None,
        "parameter": parameter,
        "mappings": normalized_mappings,
        "transition": transition,
        "trigger_slots_exclusive": True,
        "release_tails_may_overlap": transition == "ahdsr",
        "event_instance_limit": event_instance_limit,
        "deletions": [],
    }
    result["authorization_scope"] = scope
    return result
