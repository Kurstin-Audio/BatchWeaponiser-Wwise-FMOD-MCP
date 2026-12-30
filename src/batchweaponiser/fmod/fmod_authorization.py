"""Independent per-operation permissions for scoped FMOD plans.

Permissions are never inferred from declared_targets, read references, or an
ancestor. The reviewed plan supplies values; this document supplies authority.
"""
from __future__ import annotations

from typing import Any

from batchweaponiser.fmod.fmod_builtin_effects import BUILTIN_EFFECT_TYPE_SET, PUBLIC_BUILTIN_EFFECT_TYPE_SET, is_official_builtin_effect_type
from batchweaponiser.fmod.fmod_plan import (
    FMOD_CREATE_OPERATION_TYPES, is_plan_ref, normalize_asset_subdir,
)
from batchweaponiser.fmod.fmod_scalars import SCALAR_RULES, is_scoped_scalar

SCOPED_OPERATIONS = frozenset({
    "attach_parameter_preset", "create_group_track", "add_parameter_single_instrument",
    "add_instrument_adsr", "set_event_max_voices", "verify_parameter_selector", "set_reference",
    "create_timeline_track", "add_timeline_multi_instrument", "add_timeline_programmer_sound", "add_event_plugin_effect", "add_event_builtin_effect", "create_return_track", "create_marker_track", "add_named_marker", "add_loop_region", "add_sustain_point", "add_transition_marker", "add_transition_region", "add_project_tag", "add_playlist_single_sound",
    "initialize_playlist_weights",
    "set_playlist_weights",
    "copy_playlist_modes",
    "add_timeline_event_instrument",
    "add_command_sound",
    "add_automation_track",
    "add_automator",
    "add_automation_curve",
    "add_automation_point",
    "add_modulator",
    "bind_sidechain_input",
    "add_parameter_condition",
    "add_event_game_parameter",
    "set_fade_in_curve",
    "set_fade_out_curve",
    "set_this_plan_fade_in_curve",
    "set_this_plan_fade_out_curve",
    "set_existing_fade_in_curve",
    "set_existing_fade_out_curve",
    "set_existing_fixture_fade_in_curve",
    "set_existing_fixture_fade_out_curve",
    "set_existing_fade_in_point_properties",
    "set_existing_fade_out_point_properties",
    "official_delete_this_plan_fade_objects",
})
CREATE_RULES = {
    "create_event_folder": ("parent_folder", "EventFolder"),
    "create_event": ("parent_folder", "Event"),
    "create_bank": ("parent_folder", "Bank"),
    "create_mixer_group": ("output", "MixerGroup"),
    "attach_parameter_preset": ("event", "ParameterProxy"),
    "create_group_track": ("event", "GroupTrack"),
    "create_timeline_track": ("event", "GroupTrack"),
    "add_timeline_multi_instrument": ("track", "MultiSound"),
    "add_timeline_event_instrument": ("track", "EventSound"),
    "add_timeline_programmer_sound": ("track", "ProgrammerSound"),
    "add_event_plugin_effect": ("event", "PluginEffect"),
    "create_return_track": ("event", "ReturnTrack"),
    "create_marker_track": ("event", "MarkerTrack"),
    "add_named_marker": ("track", "NamedMarker"),
    "add_loop_region": ("track", "LoopRegion"),
    "add_sustain_point": ("track", "SustainPoint"),
    "add_transition_marker": ("track", "TransitionMarker"),
    "add_transition_region": ("track", "TransitionRegion"),
    "add_project_tag": ("workspace", "Tag"),
    "add_single_instrument": ("event", "SingleSound"),
    "add_playlist_single_sound": ("container", "SingleSound"),
    "initialize_playlist_weights": ("container", "PlayPercentage"),
    "add_parameter_single_instrument": ("track", "SingleSound"),
    "add_instrument_adsr": ("instrument", "ADSRModulator"),
    "add_command_sound": ("event", "CommandSound"),
    "add_automation_track": ("event", "AutomationTrack"),
    "add_automator": ("event", "Automator"),
    "add_automation_curve": ("automator", "AutomationCurve"),
    "add_automation_point": ("curve", "AutomationPoint"),
}
FIELDS = frozenset({"audioFile", "output", "commandTarget", "banks", "percentage", "playlistMode", "playbackMode", "maxInstances", "fadeInCurve", "fadeOutCurve", *SCALAR_RULES})
#: The only accepted command instance-impact acknowledgement. FMOD's documented
#: Command Instrument starts an instance independent of the issuing Event, and
#: Stop/Stop Immediate affect every instance of the target -- not a selected
#: one. A reviewer therefore acknowledges the whole-target impact by name; a
#: single-instance request is refused rather than reinterpreted.
COMMAND_TARGET_INSTANCE_IMPACT = "all_target_event_instances"


def _array(value: Any, label: str) -> list:
    if not isinstance(value, list):
        raise ValueError(label + " must be an array")
    return value


def _ref(value: Any) -> str:
    if not is_plan_ref(value):
        raise ValueError("authorization_scope requires exact typed paths, GUIDs or operation references")
    return value


def normalize_authorization_scope(value: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("scoped FMOD plans require authorization_scope")
    keys = {"existing_objects", "create_under", "audio_refs", "parameters", "imports", "banks", "buses", "deletions", "command_targets", "snapshot_targets"}
    if set(value) - keys:
        raise ValueError("authorization_scope has unknown fields")
    if _array(value.get("deletions", []), "deletions"):
        raise ValueError("authorization_scope deletions must be empty")
    result: dict[str, Any] = {"deletions": []}
    for key, field, choices in (
        ("existing_objects", "allowed_fields", FIELDS),
        ("create_under", "types", {rule[1] for rule in CREATE_RULES.values()} | set(PUBLIC_BUILTIN_EFFECT_TYPE_SET) | {"AutomationTrack", "Automator", "AutomationCurve", "AutomationPoint", "RandomizerModulator", "SidechainModulator", "AutopitchModulator", "ParameterCondition", "ParameterProxy", "ParameterPreset", "GameParameter"}),
    ):
        rows: dict[str, set[str]] = {}
        for row in _array(value.get(key, []), key):
            if not isinstance(row, dict) or set(row) != {"ref", field}:
                raise ValueError(key + " entries require only ref and " + field)
            ref = _ref(row["ref"])
            supplied = _array(row[field], field)
            if any(not isinstance(item, str) or item not in choices for item in supplied):
                raise ValueError("authorization_scope contains a non-whitelisted " + field)
            if field == "types" and not supplied:
                raise ValueError("create_under types must not be empty")
            rows.setdefault(ref, set()).update(supplied)
        result[key] = [{"ref": ref, field: sorted(fields)} for ref, fields in sorted(rows.items())]
    for key in ("audio_refs", "parameters", "banks", "buses", "snapshot_targets"):
        result[key] = sorted({_ref(ref) for ref in _array(value.get(key, []), key)})
    targets: set[str] = set()
    for row in _array(value.get("command_targets", []), "command_targets"):
        if not isinstance(row, dict) or set(row) != {"ref", "instance_impact"}:
            raise ValueError("command_targets entries require only ref and instance_impact")
        if row["instance_impact"] != COMMAND_TARGET_INSTANCE_IMPACT:
            raise ValueError(
                "command_targets instance_impact must be exactly '" + COMMAND_TARGET_INSTANCE_IMPACT
                + "'; a command cannot stop or start one selected instance of the target"
            )
        targets.add(_ref(row["ref"]))
    result["command_targets"] = [
        {"ref": ref, "instance_impact": COMMAND_TARGET_INSTANCE_IMPACT} for ref in sorted(targets)
    ]
    imports: set[tuple[str, str]] = set()
    for row in _array(value.get("imports", []), "imports"):
        if not isinstance(row, dict) or set(row) != {"source_file", "asset_subdir"}:
            raise ValueError("imports require exact source_file and asset_subdir")
        source = row["source_file"]
        if not isinstance(source, str) or not source:
            raise ValueError("imports source_file must be a nonempty string")
        imports.add((source, normalize_asset_subdir(row["asset_subdir"])))
    result["imports"] = [{"source_file": source, "asset_subdir": subdir} for source, subdir in sorted(imports)]
    return result


def validate_authorization_scope(plan: Any, authorization_scope: dict[str, Any] | None) -> dict[str, Any] | None:
    enabled = [op for op in plan.operations if op.enabled]
    enhanced_bank = any(op.type == "assign_to_bank" and ("expected_banks" in op.data or "expected_event_graph_sha256" in op.data) for op in enabled)
    enhanced_scalar = any(op.type == "set_property" and is_scoped_scalar(op.data) for op in enabled)
    if authorization_scope is None and not enhanced_bank and not enhanced_scalar and not any(op.type in SCOPED_OPERATIONS for op in enabled):
        return None  # Legacy plans retain their existing token/snapshot pipeline.
    scope = normalize_authorization_scope(authorization_scope)
    from batchweaponiser.fmod.fmod_playlist_weights import validate_playlist_weight_semantics
    validate_playlist_weight_semantics(plan)
    from batchweaponiser.fmod.fmod_playlist_modes import validate_mode_plan
    validate_mode_plan(plan)
    from batchweaponiser.fmod.fmod_automation_factories import (
        AUTOMATION_FACTORY_OPERATIONS, validate_automation_factory_plan,
        authorization_parent_and_entity,
    )
    from batchweaponiser.fmod.fmod_automation_points import (
        ADD_AUTOMATION_POINT_OPERATION, validate_automation_point_plan,
    )
    automation_plan_errors = validate_automation_factory_plan(plan)
    if automation_plan_errors:
        raise ValueError("operation permissions exceed authorization_scope: " + automation_plan_errors[0])
    automation_point_plan_errors = validate_automation_point_plan(plan)
    if automation_point_plan_errors:
        raise ValueError("operation permissions exceed authorization_scope: " + automation_point_plan_errors[0])
    from batchweaponiser.fmod.fmod_modulator_factories import (
        ADD_MODULATOR_OPERATION, validate_modulator_factory_plan,
        authorization_parent_and_entity as modulator_parent_and_entity,
    )
    modulator_plan_errors = validate_modulator_factory_plan(plan)
    if modulator_plan_errors:
        raise ValueError("operation permissions exceed authorization_scope: " + modulator_plan_errors[0])
    from batchweaponiser.fmod.fmod_parameter_conditions import (
        ADD_PARAMETER_CONDITION_OPERATION, validate_parameter_condition_plan,
        authorization_parent_and_entity as parameter_condition_parent_and_entity,
    )
    from batchweaponiser.fmod.fmod_event_game_parameter import (
        ADD_EVENT_GAME_PARAMETER_OPERATION,
        MASTER_PARAMETER_FOLDER_PATH,
        validate_event_game_parameter_plan,
    )
    parameter_condition_plan_errors = validate_parameter_condition_plan(plan)
    if parameter_condition_plan_errors:
        raise ValueError("operation permissions exceed authorization_scope: " + parameter_condition_plan_errors[0])
    event_local_plan_errors = validate_event_game_parameter_plan(plan)
    if event_local_plan_errors:
        raise ValueError("operation permissions exceed authorization_scope: " + event_local_plan_errors[0])
    from batchweaponiser.fmod.fmod_sidechain_binding import (
        BIND_SIDECHAIN_INPUT_OPERATION,
        validate_sidechain_input_plan,
    )
    sidechain_input_plan_errors = validate_sidechain_input_plan(plan)
    if sidechain_input_plan_errors:
        raise ValueError("operation permissions exceed authorization_scope: " + sidechain_input_plan_errors[0])
    from batchweaponiser.fmod.fmod_marker_tracks import existing_marker_host
    creates = {row["ref"]: set(row["types"]) for row in scope["create_under"]}
    fields = {row["ref"]: set(row["allowed_fields"]) for row in scope["existing_objects"]}
    imports = {(row["source_file"], row["asset_subdir"]) for row in scope["imports"]}
    command_targets = {row["ref"] for row in scope["command_targets"]}
    results: dict[str, str] = {}
    result_data: dict[str, dict[str, Any]] = {}
    result_order: dict[str, int] = {}
    seen: set[str] = set()

    def permitted(condition: bool, message: str) -> None:
        if not condition:
            raise ValueError("operation permissions exceed authorization_scope: " + message)

    def audio(ref: str) -> None:
        permitted(ref in scope["audio_refs"] or results.get(ref) == "import_audio", "audio " + str(ref))

    for op in enabled:
        if op.id in seen:
            raise ValueError("duplicate operation id: " + op.id)
        seen.add(op.id)
        d = op.data
        if op.type == "add_event_builtin_effect":
            parent, entity = d.get("event"), d.get("effect_type")
            permitted(is_official_builtin_effect_type(entity),
                      "create unlisted builtin effect " + str(entity))
            permitted(entity in creates.get(parent, set()), "create " + str(entity) + " under " + str(parent))
            if isinstance(parent, str) and parent.startswith("op:"):
                permitted(parent in results, "forward or disabled parent " + parent)
        elif op.type in AUTOMATION_FACTORY_OPERATIONS:
            parent, entity = authorization_parent_and_entity(op)
            permitted(entity in creates.get(parent, set()), "create " + entity + " under " + str(parent))
            if isinstance(parent, str) and parent.startswith("op:"):
                permitted(parent in results, "forward or disabled parent " + parent)
        elif op.type == ADD_AUTOMATION_POINT_OPERATION:
            parent, entity = d.get("curve"), "AutomationPoint"
            permitted(entity in creates.get(parent, set()), "create " + entity + " under " + str(parent))
            if isinstance(parent, str) and parent.startswith("op:"):
                permitted(parent in results, "forward or disabled parent " + parent)
        elif op.type == ADD_MODULATOR_OPERATION:
            parent, entity = modulator_parent_and_entity(op)
            permitted(entity in creates.get(parent, set()), "create " + str(entity) + " under " + str(parent))
            if isinstance(parent, str) and parent.startswith("op:"):
                permitted(parent in results, "forward or disabled parent " + parent)
        elif op.type == ADD_PARAMETER_CONDITION_OPERATION:
            parent, entity = parameter_condition_parent_and_entity(op)
            permitted(entity in creates.get(parent, set()), "create " + str(entity) + " under " + str(parent))
            if isinstance(parent, str) and parent.startswith("op:"):
                permitted(parent in results, "forward or disabled parent " + parent)
        elif op.type == ADD_EVENT_GAME_PARAMETER_OPERATION:
            event_ref = d.get("event")
            permitted("ParameterProxy" in creates.get(event_ref, set()), "create ParameterProxy under " + str(event_ref))
            permitted(
                "ParameterPreset" in creates.get(MASTER_PARAMETER_FOLDER_PATH, set()),
                "create ParameterPreset under " + MASTER_PARAMETER_FOLDER_PATH,
            )
            permitted(
                "GameParameter" in creates.get(MASTER_PARAMETER_FOLDER_PATH, set()),
                "create GameParameter under " + MASTER_PARAMETER_FOLDER_PATH,
            )
            if isinstance(event_ref, str) and event_ref.startswith("op:"):
                permitted(event_ref in results, "forward or disabled parent " + event_ref)
        elif op.type in CREATE_RULES:
            parent_field, entity = CREATE_RULES[op.type]
            parent = d.get(parent_field)
            permitted(entity in creates.get(parent, set()), "create " + entity + " under " + str(parent))
            if isinstance(parent, str) and parent.startswith("op:"):
                permitted(parent in results, "forward or disabled parent " + parent)
        if op.type == "import_audio":
            permitted((d.get("source_file"), normalize_asset_subdir(d.get("asset_subdir", ""))) in imports, "unreviewed import destination")
        elif op.type == "attach_parameter_preset":
            permitted(d.get("parameter") in scope["parameters"], "parameter attachment")
        elif op.type == "create_timeline_track":
            permitted(results.get(d.get("event")) == "create_event", "container track needs this plan's new Event")
        elif op.type == "add_timeline_multi_instrument":
            permitted(results.get(d.get("event")) == "create_event", "MultiSound needs this plan's new Event")
            permitted(results.get(d.get("track")) == "create_timeline_track"
                      and result_data[d["track"]].get("event") == d.get("event"),
                      "MultiSound track belongs to a different or unreviewed Event")
        elif op.type == "add_timeline_event_instrument":
            owner, target, track = d.get("event"), d.get("target_event"), d.get("track")
            permitted(results.get(owner) == "create_event",
                      "EventSound needs this plan's new owner Event")
            permitted(results.get(track) == "create_timeline_track" and result_data[track].get("event") == owner,
                      "EventSound track belongs to a different or unreviewed Event")
            permitted(target != owner, "EventSound cannot reference its own owner Event")
            if results.get(target) == "create_event":
                permitted(result_order[target] > result_order[owner],
                          "EventSound target must have been created later than its owner; self/backward references are not supported")
            else:
                permitted(target in scope["snapshot_targets"],
                          "EventSound existing Snapshot target is not acknowledged in snapshot_targets")
        elif op.type == "add_timeline_programmer_sound":
            permitted(results.get(d.get("event")) == "create_event", "ProgrammerSound needs this plan's new Event")
            permitted(results.get(d.get("track")) == "create_timeline_track"
                      and result_data[d["track"]].get("event") == d.get("event"),
                      "ProgrammerSound track belongs to a different or unreviewed Event")
        elif op.type == "add_event_plugin_effect":
            permitted(results.get(d.get("event")) == "create_event", "PluginEffect needs this plan's new Event")
        elif op.type == "add_event_builtin_effect":
            permitted(results.get(d.get("event")) == "create_event", "builtin effect needs this plan's new Event")
        elif op.type == "create_return_track":
            permitted(results.get(d.get("event")) == "create_event", "return track needs this plan's new Event")
        elif op.type in AUTOMATION_FACTORY_OPERATIONS:
            permitted(results.get(d.get("event")) == "create_event", "automation factory needs this plan's new Event")
            if op.type == "add_automator" and isinstance(d.get("automatable"), str) and d.get("automatable").startswith("op:"):
                permitted(d.get("automatable") in results, "automator owner must be a prior this-plan object")
            if op.type == "add_automation_curve":
                permitted(results.get(d.get("automator")) == "add_automator",
                          "automation curve needs this plan's new Automator")
        elif op.type == ADD_AUTOMATION_POINT_OPERATION:
            permitted(results.get(d.get("event")) == "create_event", "addAutomationPoint needs this plan's new Event")
            permitted(results.get(d.get("curve")) == "add_automation_curve",
                      "addAutomationPoint curve must be this plan's new AutomationCurve")
        elif op.type == ADD_MODULATOR_OPERATION:
            permitted(results.get(d.get("event")) == "create_event", "addModulator needs this plan's new Event")
            permitted(
                results.get(d.get("instrument")) in {
                    "add_single_instrument", "add_timeline_multi_instrument",
                    "add_timeline_programmer_sound", "add_timeline_event_instrument",
                    "add_playlist_single_sound", "add_parameter_single_instrument",
                } or (
                    results.get(d.get("instrument")) == "create_event"
                    and d.get("instrument") == d.get("event")
                ),
                "addModulator instrument must be this plan's Sound or this plan's Event mixer master",
            )
        elif op.type == BIND_SIDECHAIN_INPUT_OPERATION:
            permitted(results.get(d.get("event")) == "create_event", "sidechain input binding needs this plan's new Event")
            permitted(results.get(d.get("modulator")) == "add_modulator", "sidechain input binding needs this plan's SidechainModulator")
            permitted(results.get(d.get("sidechain")) == "add_event_builtin_effect", "sidechain input binding needs this plan's Sidechain effect")
        elif op.type == ADD_PARAMETER_CONDITION_OPERATION:
            host = d.get("event")
            permitted(results.get(host) == "create_event" or (
                existing_marker_host(host) and host in fields and "MarkerTrack" in creates.get(host, set())
            ), "addParameterCondition needs this plan's new Event or an explicitly authorized Event GUID")
            permitted(
                results.get(d.get("triggerable")) in {
                    "add_loop_region", "add_transition_marker", "add_transition_region",
                    "add_single_instrument", "add_parameter_single_instrument",
                    "add_timeline_multi_instrument",
                },
                "addParameterCondition triggerable must be this plan's official example type",
            )
            from batchweaponiser.fmod.fmod_parameter_conditions import is_official_parameter_preset_path
            from batchweaponiser.fmod.fmod_event_game_parameter import is_this_plan_event_local_parameter_ref
            parameter = d.get("parameter")
            if is_this_plan_event_local_parameter_ref(parameter, plan=plan):
                permitted(
                    results.get(parameter) == ADD_EVENT_GAME_PARAMETER_OPERATION
                    and result_data[parameter].get("event") == d.get("event"),
                    "addParameterCondition Event-local parameter must be this Event's add_event_game_parameter",
                )
            else:
                permitted(
                    is_official_parameter_preset_path(parameter)
                    and parameter in scope["parameters"],
                    "addParameterCondition parameter must be an authorized official ParameterPreset path",
                )
        elif op.type == ADD_EVENT_GAME_PARAMETER_OPERATION:
            permitted(results.get(d.get("event")) == "create_event", "Event.addGameParameter needs this plan's new Event")
        elif op.type == "create_marker_track":
            host = d.get("event")
            permitted(results.get(host) == "create_event" or (
                existing_marker_host(host) and host in fields and "MarkerTrack" in creates.get(host, set())
            ), "marker track needs this plan's new Event or an explicitly authorized Event GUID")
        elif op.type in {"add_named_marker", "add_loop_region", "add_sustain_point", "add_transition_marker", "add_transition_region"}:
            permitted(results.get(d.get("track")) == "create_marker_track", "marker needs this plan's new MarkerTrack")
            if op.type in {"add_transition_marker", "add_transition_region"}:
                permitted(results.get(d.get("destination")) in {"add_named_marker", "add_loop_region"},
                          "transition destination must be this plan's new NamedMarker or LoopRegion")
                source = result_data[d["track"]]["event"]
                destination_track = result_data[result_data[d["destination"]]["track"]]
                permitted(destination_track.get("event") == source, "transition destination belongs to another Event")
        elif op.type == "add_project_tag":
            permitted(results.get(d.get("workspace")) != "create_event", "project tag cannot use an Event as its workspace")
            permitted(not str(d.get("workspace") or "").startswith("op:"), "project tag workspace must be the bound existing workspace")
        elif op.type == "add_single_instrument":
            audio(d.get("audio_file"))
            permitted(results.get(d.get("event")) == "create_event", "single instrument needs this plan's new Event")
        elif op.type == "add_playlist_single_sound":
            permitted(results.get(d.get("container")) == "add_timeline_multi_instrument", "playlist needs this plan's new MultiSound")
            audio(d.get("audio_file"))
        elif op.type == "initialize_playlist_weights":
            permitted(results.get(d.get("container")) == "add_timeline_multi_instrument", "weights need this plan's new MultiSound")
            for row in d["entries"]:
                permitted(results.get(row["sound"]) == "add_playlist_single_sound"
                          and result_data[row["sound"]].get("container") == d["container"], "weight entry parent or creation type")
        elif op.type == "copy_playlist_modes":
            from batchweaponiser.fmod.fmod_playlist_modes import (
                is_new_target_mode_copy, validate_mode_copy, validate_new_target_mode_copy)
            if is_new_target_mode_copy(d):
                validate_new_target_mode_copy(d, plan=plan)
                permitted(results.get(d.get("event")) == "create_event",
                          "new mode copy Event must be this plan's create_event")
                permitted(results.get(d.get("container")) == "add_timeline_multi_instrument"
                          and result_data[d["container"]].get("event") == d.get("event"),
                          "new mode copy container must be this plan's MultiSound on that Event")
                permitted(d["event"] in fields, "new mode copy owner Event")
                permitted(fields.get(d["container"], set()) == {"playlistMode", "playbackMode"},
                          "new mode copy target fields")
                permitted(d["source_event"] not in fields or fields[d["source_event"]] == set(),
                          "source Event cannot receive mode write grants")
                permitted(not fields.get(d["source_container"], set()),
                          "source container cannot receive mode write grants")
            else:
                validate_mode_copy(d)
                permitted(d["event"] in fields, "mode copy owner Event")
                permitted({"playlistMode", "playbackMode"} <= fields.get(d["container"], set()),
                          "mode copy target fields")
        elif op.type == "set_playlist_weights":
            from batchweaponiser.fmod.fmod_playlist_edit import validate_weight_edit
            validate_weight_edit(d)
            permitted(d['event'] in fields and d['container'] in fields, 'weight owner Event and container')
            for row in d['entries']:
                permitted('percentage' in fields.get(row['weight'], set()), 'existing weight percentage field')
        elif op.type == "add_command_sound":
            # The target is optional; naming one is an independent permission,
            # never inherited from the command Event's creation grant.
            if "command_target" in d:
                permitted(d.get("command_target") in command_targets,
                          "command target " + str(d.get("command_target"))
                          + " is not acknowledged with whole-target-instance impact")
        elif op.type == "add_parameter_single_instrument":
            audio(d.get("audio_file"))
            permitted(results.get(d.get("parameter")) == "attach_parameter_preset", "unreviewed parameter page")
        elif op.type == "add_instrument_adsr":
            ref = d.get("instrument")
            permitted(results.get(ref) == "add_parameter_single_instrument" or "isCutoff" in fields.get(ref, set()), "instrument isCutoff")
            from batchweaponiser.fmod.fmod_envelope_creation import standalone_envelope, validate_envelope_shape
            if standalone_envelope(op):
                validate_envelope_shape(d)
                permitted(d['event'] in fields and ref in fields, 'standalone envelope exact existing Event/instrument')
        elif op.type == "set_event_max_voices":
            from batchweaponiser.fmod.fmod_instance_limit import require_instance_limit_scope
            required={'event','mixer','value','expected_current','expected_event_graph_sha256'}
            permitted(required<=set(d), 'exact physical Event/master/full graph request; legacy Event grants cannot migrate')
            require_instance_limit_scope({key:d[key] for key in required},scope)
        elif op.type == "set_property":
            permitted(is_scoped_scalar(d) and bool(d.get("expected_event_graph_sha256"))
                      and "expected_current" in d, "scalar graph and value CAS state")
            permitted(d.get("property") in SCALAR_RULES and d.get("property") in fields.get(d.get("ref"), set()), "scalar field")
            permitted(d.get("event") in fields, "scalar owner Event")
        elif op.type in {"set_fade_in_curve", "set_fade_out_curve"}:
            from batchweaponiser.fmod.fmod_fade_curves import fade_relationship, validate_fade_curve_request
            validate_fade_curve_request(d, side="in" if op.type == "set_fade_in_curve" else "out")
            relationship = fade_relationship(op.type)
            permitted(bool(d.get("expected_event_graph_sha256")) and d.get("expected_fade_presence") == "absent",
                      "fade curve graph CAS and officially recoverable absent presence")
            permitted(relationship in fields.get(d.get("ref"), set()), "fade relationship field")
            permitted(d.get("event") in fields, "fade owner Event")
        elif op.type in {"set_this_plan_fade_in_curve", "set_this_plan_fade_out_curve"}:
            from batchweaponiser.fmod.fmod_fade_curves import validate_this_plan_fade_request
            from batchweaponiser.fmod.fmod_plan import is_operation_ref
            validate_this_plan_fade_request(
                d, side="in" if op.type == "set_this_plan_fade_in_curve" else "out")
            permitted(is_operation_ref(d.get("ref")) and is_operation_ref(d.get("event")),
                      "this-plan fade requires same-plan created Event and Sound")
        elif op.type in {"set_existing_fade_in_curve", "set_existing_fade_out_curve", "set_existing_fixture_fade_in_curve", "set_existing_fixture_fade_out_curve"}:
            from batchweaponiser.fmod.fmod_existing_fixture_fade import (
                EXISTING_FADE_MODIFY_TYPES,
                official_existing_object_id,
                validate_existing_fixture_fade_request,
            )
            from batchweaponiser.fmod.fmod_plan import is_operation_ref
            request = validate_existing_fixture_fade_request(
                d, side=EXISTING_FADE_MODIFY_TYPES[op.type])
            if is_operation_ref(d.get("ref")) and is_operation_ref(d.get("event")):
                permitted(True, "same-plan existing fade refs")
            elif official_existing_object_id(d.get("ref")) and official_existing_object_id(d.get("event")):
                permitted(
                    request["relationship"] in fields.get(d.get("ref"), set()),
                    "existing fade relationship field is not in authorization_scope.existing_objects",
                )
                permitted(
                    d.get("event") in fields,
                    "existing fade owner Event is not in authorization_scope.existing_objects",
                )
            else:
                permitted(False, "existing fade requires this-plan operation refs or scoped official object ids")
        elif op.type in {"set_existing_fade_in_point_properties", "set_existing_fade_out_point_properties"}:
            from batchweaponiser.fmod.fmod_existing_fixture_fade import (
                EXISTING_FADE_POINT_PROPERTY_TYPES,
                official_existing_object_id,
                validate_existing_fade_point_property_request,
            )
            from batchweaponiser.fmod.fmod_plan import is_operation_ref
            request = validate_existing_fade_point_property_request(
                d, side=EXISTING_FADE_POINT_PROPERTY_TYPES[op.type])
            if is_operation_ref(d.get("ref")) and is_operation_ref(d.get("event")):
                permitted(True, "same-plan existing fade point-property refs")
            elif official_existing_object_id(d.get("ref")) and official_existing_object_id(d.get("event")):
                permitted(
                    request["relationship"] in fields.get(d.get("ref"), set()),
                    "existing fade relationship field is not in authorization_scope.existing_objects",
                )
                permitted(
                    d.get("event") in fields,
                    "existing fade owner Event is not in authorization_scope.existing_objects",
                )
            else:
                permitted(False, "existing fade requires this-plan operation refs or scoped official object ids")
        elif op.type == "official_delete_this_plan_fade_objects":
            from batchweaponiser.fmod.fmod_fade_curves import validate_this_plan_fade_official_delete_request
            from batchweaponiser.fmod.fmod_plan import is_operation_ref
            validate_this_plan_fade_official_delete_request(d)
            permitted(is_operation_ref(d.get("event")),
                      "this-plan fade official delete requires a same-plan created Event")
        elif op.type == "set_reference":
            relationship = d.get("relationship")
            permitted(relationship in {"audioFile", "output", "commandTarget"} and relationship in fields.get(d.get("ref"), set()), "reference field")
            permitted(d.get("event") in fields, "reference owner Event")
            if relationship == "commandTarget":
                permitted(d.get("value") in command_targets,
                          "command target destination " + str(d.get("value"))
                          + " is not acknowledged with whole-target-instance impact")
                permitted(d.get("expected_current") in command_targets,
                          "command target previous " + str(d.get("expected_current"))
                          + " is not acknowledged with whole-target-instance impact")
            else:
                permitted(d.get("value") in scope["audio_refs" if relationship == "audioFile" else "buses"], "reference destination")
        elif op.type in {"assign_to_bank", "route_event_output"}:
            created_event = results.get(d.get("event")) == "create_event"
            if op.type == "assign_to_bank" and not created_event:
                permitted("banks" in fields.get(d.get("event"), set()), "existing Event banks field")
                permitted(isinstance(d.get("expected_banks"), list) and bool(d.get("expected_event_graph_sha256")), "Bank assignment CAS state")
            else:
                permitted(created_event, "existing Event relationship change")
            key, field = ("banks", "bank") if op.type == "assign_to_bank" else ("buses", "bus")
            permitted(d.get(field) in scope[key], "unreviewed " + field)
        elif op.type == "verify_parameter_selector":
            permitted(d.get("parameter") in scope["parameters"], "contract parameter")
            for mapping in d.get("mappings", []):
                audio(mapping.get("audio_file"))
        elif op.type not in CREATE_RULES and op.type != "verify":
            permitted(False, "unsupported scoped operation " + op.type)
        if op.type in FMOD_CREATE_OPERATION_TYPES or op.type == "attach_parameter_preset":
            results["op:" + op.id] = op.type
            result_data["op:" + op.id] = d
            result_order["op:" + op.id] = len(result_order)
    return scope
