"""Pure planning rules for FMOD operations.

This module deliberately knows nothing about sockets or the live Studio process.
It defines the operation vocabulary MCP-002 drafts and MCP-003 executes through
the dedicated token-gated path. Keeping the table outside the frozen Wwise
``OPERATION_SPECS`` preserves the legacy ``OperationType`` and tool schemas.
"""

from __future__ import annotations

import copy
import json
import math
import re
from typing import Any, Iterable

from batchweaponiser.fmod.fmod_project_mixer import MIXER_PLAN_OPERATIONS, mixer_operations
from batchweaponiser.core.operation_plan import Operation, OperationPlan, OperationSpec, make_plan


FMOD_OPERATION_SPECS: dict[str, OperationSpec] = {
    "set_name": OperationSpec(("ref", "new_name", "expected_namespace_sha256", "expected_preservation_sha256"), "_apply_path_step"),
    "move_object": OperationSpec(("ref", "new_parent", "expected_namespace_sha256", "expected_preservation_sha256"), "_apply_path_step"),
    "import_audio": OperationSpec(("source_file",), "_apply_import_audio"),
    "create_event_folder": OperationSpec(
        ("name", "parent_folder"), "_apply_create_event_folder"
    ),
    "create_event": OperationSpec(("name", "parent_folder"), "_apply_create_event"),
    "add_single_instrument": OperationSpec(
        ("event", "audio_file", "length_seconds"), "_apply_add_single_instrument"
    ),
    "create_bank": OperationSpec(("name", "parent_folder"), "_apply_create_bank"),
    "create_mixer_group": OperationSpec(
        ("name", "output"), "_apply_create_mixer_group"
    ),
    **{name: OperationSpec(fields, "_unqualified_project_mixer_write")
       for name, fields in MIXER_PLAN_OPERATIONS.items()},
    "assign_to_bank": OperationSpec(("event", "bank"), "_apply_assign_to_bank"),
    "route_event_output": OperationSpec(
        ("event", "bus"), "_apply_route_event_output"
    ),
    "set_property": OperationSpec(("ref", "property", "value"), "_apply_set_property"),
    "set_reference": OperationSpec(
        ("ref", "relationship", "value", "expected_current", "event", "expected_event_graph_sha256"),
        "_apply_set_reference",
    ),
    "attach_parameter_preset": OperationSpec(
        ("event", "parameter"), "_apply_attach_parameter_preset"
    ),
    "create_group_track": OperationSpec(
        ("event", "name"), "_apply_create_group_track"
    ),
    "create_timeline_track": OperationSpec(("event", "name"), "_apply_create_timeline_track"),
    "add_timeline_multi_instrument": OperationSpec(
        ("event", "track", "start_seconds", "length_seconds"), "_apply_add_timeline_multi_instrument"
    ),
    "add_timeline_event_instrument": OperationSpec(
        ("event", "track", "target_event", "name", "start_seconds", "length_seconds"), "_apply_add_timeline_event_instrument"
    ),
    "add_timeline_programmer_sound": OperationSpec(
        ("event", "track", "start_seconds", "length_seconds"), "_apply_add_timeline_programmer_sound"
    ),
    "add_event_plugin_effect": OperationSpec(
        ("event", "plugin_identifier"), "_apply_add_event_plugin_effect"
    ),
    "add_event_builtin_effect": OperationSpec(
        ("event", "effect_type"), "_apply_add_event_builtin_effect"
    ),
    "create_return_track": OperationSpec(
        ("event", "name"), "_apply_create_return_track"
    ),
    "create_marker_track": OperationSpec(
        ("event",), "_apply_create_marker_track"
    ),
    "add_named_marker": OperationSpec(
        ("track", "name", "position_seconds"), "_apply_add_named_marker"
    ),
    "add_loop_region": OperationSpec(
        ("track", "name", "position_seconds", "length_seconds"), "_apply_add_loop_region"
    ),
    "add_sustain_point": OperationSpec(
        ("track", "position_seconds"), "_apply_add_sustain_point"
    ),
    "add_transition_marker": OperationSpec(
        ("track", "position_seconds", "destination"), "_apply_add_transition_marker"
    ),
    "add_transition_region": OperationSpec(
        ("track", "position_seconds", "length_seconds", "destination"), "_apply_add_transition_region"
    ),
    "add_project_tag": OperationSpec(
        ("name", "workspace", "expected_namespace_sha256"), "_apply_add_project_tag"
    ),
    "add_playlist_single_sound": OperationSpec(
        ("container", "audio_file", "name"), "_apply_add_playlist_single_sound"
    ),
    "add_command_sound": OperationSpec(
        ("event", "command_type", "name"), "_apply_add_command_sound"
    ),
    "initialize_playlist_weights": OperationSpec(("container", "entries"), "_apply_initialize_playlist_weights"),
    "set_playlist_weights": OperationSpec(("event", "container", "entries", "expected_event_graph_sha256"), "_apply_set_playlist_weights"),
    "copy_playlist_modes": OperationSpec(("event", "container", "source_event", "source_container", "expected_current", "source_values", "expected_event_graph_sha256", "expected_source_graph_sha256"), "_apply_copy_playlist_modes"),
    "add_parameter_single_instrument": OperationSpec(
        ("track", "parameter", "parameter_value", "audio_file"),
        "_apply_add_parameter_single_instrument",
    ),
    "add_instrument_adsr": OperationSpec(
        ("instrument", "attack_ms", "release_ms"), "_apply_add_instrument_adsr"
    ),
    "set_event_max_voices": OperationSpec(
        ("event", "mixer", "value", "expected_current", "expected_event_graph_sha256"),
        "_apply_set_event_max_voices"
    ),
    "verify_parameter_selector": OperationSpec(
        ("event", "parameter", "mappings", "transition"),
        "_apply_verify_parameter_selector",
        wwise_mutating=False,
    ),
    "set_fade_in_curve": OperationSpec(
        ("ref", "event", "length", "expected_event_graph_sha256", "expected_fade_presence"),
        "_apply_set_fade_curve",
    ),
    "set_fade_out_curve": OperationSpec(
        ("ref", "event", "length", "expected_event_graph_sha256", "expected_fade_presence"),
        "_apply_set_fade_curve",
    ),
    "set_this_plan_fade_in_curve": OperationSpec(
        ("ref", "event", "length", "expected_fade_presence"),
        "_apply_this_plan_fade_curve",
    ),
    "set_this_plan_fade_out_curve": OperationSpec(
        ("ref", "event", "length", "expected_fade_presence"),
        "_apply_this_plan_fade_curve",
    ),
    "set_existing_fade_in_curve": OperationSpec(
        ("ref", "event", "length", "expected_fade_presence"),
        "_apply_existing_fixture_fade_curve",
    ),
    "set_existing_fade_out_curve": OperationSpec(
        ("ref", "event", "length", "expected_fade_presence"),
        "_apply_existing_fixture_fade_curve",
    ),
    "set_existing_fixture_fade_in_curve": OperationSpec(
        ("ref", "event", "length", "expected_fade_presence"),
        "_apply_existing_fixture_fade_curve",
    ),
    "set_existing_fixture_fade_out_curve": OperationSpec(
        ("ref", "event", "length", "expected_fade_presence"),
        "_apply_existing_fixture_fade_curve",
    ),
    "set_existing_fade_in_point_properties": OperationSpec(
        ("ref", "event", "start", "end", "expected_fade_presence"),
        "_apply_existing_fade_point_properties",
    ),
    "set_existing_fade_out_point_properties": OperationSpec(
        ("ref", "event", "start", "end", "expected_fade_presence"),
        "_apply_existing_fade_point_properties",
    ),
    "official_delete_this_plan_fade_objects": OperationSpec(
        ("event",),
        "_apply_official_delete_this_plan_fade_objects",
    ),
    "create_parameter_definition": OperationSpec(
        ("parameter_path", "parent_ref", "parent_path", "parent_namespace_sha256"),
        "_apply_create_parameter_definition_unqualified",
    ),
    "add_automation_track": OperationSpec(
        ("event", "track", "automatable", "property_name"),
        "_apply_add_automation_track",
    ),
    "add_automator": OperationSpec(
        ("event", "automatable", "property_name"),
        "_apply_add_automator",
    ),
    "add_automation_curve": OperationSpec(
        ("event", "automator", "parameter"),
        "_apply_add_automation_curve",
    ),
    "add_automation_point": OperationSpec(
        ("event", "curve", "parameter", "position", "value", "property_range_kind", "property_range_max"),
        "_apply_add_automation_point",
    ),
    "add_modulator": OperationSpec(
        ("event", "instrument", "modulator_type", "property_name"),
        "_apply_add_modulator",
    ),
    "bind_sidechain_input": OperationSpec(
        ("event", "modulator", "sidechain"),
        "_apply_bind_sidechain_input",
    ),
    "add_parameter_condition": OperationSpec(
        ("event", "triggerable", "parameter", "min"),
        "_apply_add_parameter_condition",
    ),
    "add_event_game_parameter": OperationSpec(
        ("event", "name", "parameter_type", "min", "max"),
        "_apply_add_event_game_parameter",
    ),
    "verify": OperationSpec(("ref", "check"), "_apply_verify", wwise_mutating=False),
}

FMOD_MUTATING_OPERATION_TYPES = frozenset(FMOD_OPERATION_SPECS) - {
    "verify", "verify_parameter_selector"
}
FMOD_READ_ONLY_OPERATION_TYPES = frozenset({"verify", "verify_parameter_selector"})
FMOD_CREATE_OPERATION_TYPES = frozenset(
    {
        "import_audio",
        "create_event_folder",
        "create_event",
        "add_single_instrument",
        "create_bank",
        "create_mixer_group",
        "create_group_track",
        "create_timeline_track",
        "add_timeline_multi_instrument",
        "add_timeline_event_instrument",
        "add_timeline_programmer_sound",
        "add_event_plugin_effect",
        "add_event_builtin_effect",
        "create_return_track",
        "create_marker_track",
        "add_named_marker",
        "add_loop_region",
        "add_sustain_point",
        "add_transition_marker",
        "add_transition_region",
        "add_project_tag",
        "add_playlist_single_sound",
        "add_command_sound",
        "add_parameter_single_instrument",
        "add_instrument_adsr",
        "create_parameter_definition",
        "add_automation_track",
        "add_automator",
        "add_automation_curve",
        "add_automation_point",
        "add_modulator",
        "add_parameter_condition",
        "add_event_game_parameter",
    }
)
FMOD_VERIFY_CHECKS = frozenset(
    {"object_exists", "object_absent", "property_equals", "relationship_contains", "object_properties", "descendant_counts", "object_reference", "soundbank_inclusion", "playlist_configuration", "command_configuration", "event_action"}
)

#: Object names. Deliberately identical to the bridge's own NAME_FORBIDDEN_RE:
#: two validation layers only help if the inner one is not the weaker one.
#: Measured -- Studio itself accepts every one of these, so neither layer can
#: rely on it. A separator is the dangerous character, because references, the
#: scope guard and the Metadata diff all address objects by typed path.
_NAME_RE = re.compile(r"^(?=.*[^\s])[^/\\\x00-\x1f\x7f]{1,128}$")
_PROPERTY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
# Generic scalar writes must not substitute for independently authorized path
# or typed-reference operations. Keep the bridge's refusal symmetric.
FMOD_COMMAND_PROPERTIES = frozenset({"commandType", "targetValue", "commandTarget", "commandSounds"})
#: Concrete CommandTarget paths this source can address. Studio's CommandTarget
#: is abstract; these are the concrete types the read-side command verifier
#: already supports (Event, Snapshot, GameParameter). A guid is also accepted.
FMOD_COMMAND_TARGET_PREFIXES = ("event:/", "snapshot:/", "parameter:/")
#: Concrete CommandTarget entities already accepted by plan refs and projection.
#: Studio CommandTarget is abstract; live evidence is isOfType("CommandTarget").
FMOD_COMMAND_TARGET_ENTITIES = frozenset({"Event", "Snapshot", "GameParameter"})
FMOD_STRUCTURAL_PROPERTIES = frozenset({
    "name", "folder", "path", "id", "entity", "relationships", "properties",
    "audioFile", "event", "output", "banks",
    "owner", "sound", "sounds", "playPercentage", "playPercentages", "percentage", "playlistMode", "playbackMode",
}) | FMOD_COMMAND_PROPERTIES
_WAV_RE = re.compile(r"(?i)\.wav$")
_ASSET_COMPONENT_FORBIDDEN_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
_WINDOWS_RESERVED_COMPONENT_RE = re.compile(
    r"(?i)^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?$"
)
_OP_REF_RE = re.compile(r"^op:[A-Za-z0-9_.-]{1,128}$")
_OBJECT_REF_RE = re.compile(
    r"^(?:\{[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\}|"
    r"(?:event|snapshot|bank|bus|vca|asset|parameter|effect|tag|profilersession):/[^\r\n\"'`;{}]*)$"
)


def _is_finite_number(value: Any) -> bool:
    """Deliberately identical to ``fmod_command_verification._finite``.

    The writer must not accept a value the independent read-side check would
    refuse; ``bool`` is not a native scalar here.
    """
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def is_safe_fmod_name(value: Any) -> bool:
    """The shared Python/bridge rule for one FMOD object-name component."""
    return isinstance(value, str) and bool(_NAME_RE.fullmatch(value))


def normalize_asset_subdir(value: Any) -> str:
    """Return one portable, relative Assets subdirectory or raise ``ValueError``.

    Backslashes are rejected rather than normalized so a reviewed path has one
    representation on Windows and POSIX hosts.  Windows device names and
    trailing dots/spaces are rejected even on POSIX because Studio may run on a
    different host from the MCP process later.
    """
    if value in (None, ""):
        return ""
    if not isinstance(value, str) or len(value) > 512:
        raise ValueError("asset_subdir must be a relative path of at most 512 characters")
    components = value.split("/")
    if any(
        not component
        or len(component) > 128
        or component in {".", ".."}
        or component[-1] in {".", " "}
        or _ASSET_COMPONENT_FORBIDDEN_RE.search(component)
        or _WINDOWS_RESERVED_COMPONENT_RE.fullmatch(component)
        for component in components
    ):
        raise ValueError(
            "asset_subdir contains an unsafe, reserved, empty, or overlong component"
        )
    return "/".join(components)


def asset_relative_path(source_name: str, asset_subdir: Any = "") -> str:
    """Build the exact portable Assets-relative destination for one WAV."""
    name = str(source_name)
    if (
        not name
        or len(name) > 128
        or name in {".", ".."}
        or name[-1] in {".", " "}
        or _ASSET_COMPONENT_FORBIDDEN_RE.search(name)
        or _WINDOWS_RESERVED_COMPONENT_RE.fullmatch(name)
        or not _WAV_RE.search(name)
    ):
        raise ValueError("source filename is not a portable .wav Assets filename")
    subdir = normalize_asset_subdir(asset_subdir)
    return (subdir + "/" if subdir else "") + name


def is_plan_ref(value: Any) -> bool:
    """A live object ref or a prior operation result (``op:<id>``)."""
    return isinstance(value, str) and bool(
        _OBJECT_REF_RE.fullmatch(value) or _OP_REF_RE.fullmatch(value)
    )


def is_operation_ref(value: Any) -> bool:
    return isinstance(value, str) and bool(_OP_REF_RE.fullmatch(value))


def operation_ref(op_id: str) -> str:
    return "op:" + str(op_id)


def declared_targets_for(op_type: str, data: dict[str, Any]) -> list[str]:
    """Existing containers/objects the Studio-side guard may mutate."""
    if op_type in MIXER_PLAN_OPERATIONS:
        return []  # Preview-only. The effect contract lists references separately.
    if op_type == 'copy_playlist_modes':
        return sorted({data[k] for k in ('event', 'container') if is_plan_ref(data.get(k)) and not is_operation_ref(data[k])})
    if op_type == 'set_playlist_weights':
        refs = [data.get('event'), data.get('container')]
        if type(data.get('entries')) is list:
            refs.extend(row.get(key) for row in data['entries'] if type(row) is dict for key in ('sound', 'weight'))
        return sorted({ref for ref in refs if is_plan_ref(ref) and not is_operation_ref(ref)})
    fields = {
        "import_audio": (),
        "create_event_folder": ("parent_folder",),
        "create_event": ("parent_folder",),
        "add_single_instrument": ("event",),
        "create_bank": ("parent_folder",),
        "create_mixer_group": ("output",),
        "assign_to_bank": ("event",),
        "route_event_output": ("event",),
        "set_property": ("ref",),
        "set_fade_in_curve": ("ref", "event"),
        "set_fade_out_curve": ("ref", "event"),
        "set_this_plan_fade_in_curve": ("ref", "event"),
        "set_this_plan_fade_out_curve": ("ref", "event"),
        "set_existing_fade_in_curve": ("ref", "event"),
        "set_existing_fade_out_curve": ("ref", "event"),
        "set_existing_fade_in_point_properties": ("ref", "event"),
        "set_existing_fade_out_point_properties": ("ref", "event"),
        "set_existing_fixture_fade_in_curve": ("ref", "event"),
        "set_existing_fixture_fade_out_curve": ("ref", "event"),
        "official_delete_this_plan_fade_objects": ("event",),
        "set_name": ("ref",),
        "move_object": ("ref", "new_parent"),
        "set_reference": ("ref", "event"),
        "attach_parameter_preset": ("event",),
        "create_group_track": ("event",),
        "create_timeline_track": ("event",),
        "add_timeline_multi_instrument": ("event", "track"),
        "add_timeline_event_instrument": ("event", "track", "target_event"),
        "add_timeline_programmer_sound": ("event", "track"),
        "add_event_plugin_effect": ("event",),
        "add_event_builtin_effect": ("event",),
        "create_return_track": ("event",),
        "create_marker_track": ("event",),
        "add_named_marker": ("track",),
        "add_loop_region": ("track",),
        "add_sustain_point": ("track",),
        "add_transition_marker": ("track", "destination"),
        "add_transition_region": ("track", "destination"),
        "add_project_tag": ("workspace",),
        "add_playlist_single_sound": ("container",),
        "add_command_sound": ("event", "command_target"),
        "initialize_playlist_weights": ("container",),
        "add_parameter_single_instrument": ("track",),
        "add_parameter_condition": ("event", "triggerable", "parameter"),
        "add_instrument_adsr": ("instrument", "event"),
        "set_event_max_voices": ("event", "mixer"),
        "verify_parameter_selector": (),
        "create_parameter_definition": ("parent_ref", "parameter_path"),
        "add_automation_track": ("event",),
        "add_automator": ("event",),
        "add_automation_curve": ("event",),
        "add_automation_point": ("event", "curve"),
        "add_modulator": ("event",),
        "add_parameter_condition": ("event",),
        "verify": (),
    }.get(op_type, ())
    return sorted(
        {
            str(data[field])
            for field in fields
            if is_plan_ref(data.get(field)) and not is_operation_ref(data.get(field))
        }
    )


def projected_result_ref(op: Operation) -> str | None:
    """Best-effort typed path for a create operation's result.

    EventFolder has no usable ``getPath()`` in Studio, so it intentionally has no
    projected path; later operations refer to it as ``op:<id>`` and Apply will
    substitute the created GUID.
    """
    data = op.data
    if op.type == "create_parameter_definition":
        path = data.get("parameter_path")
        return path if isinstance(path, str) and path.startswith("parameter:/") else None
    if op.type == "add_event_game_parameter":
        name = data.get("name")
        if isinstance(name, str) and is_safe_fmod_name(name) and "/" not in name:
            return "parameter:/" + name
        return None
    name = data.get("name")
    if not isinstance(name, str) or not name:
        return None
    if op.type == "create_event":
        return _child_ref(data.get("parent_folder"), name, "event:/")
    if op.type == "create_bank":
        return _child_ref(data.get("parent_folder"), name, "bank:/")
    if op.type == "create_mixer_group":
        return _child_ref(data.get("output"), name, "bus:/")
    return None


def projected_refs(op: Operation) -> set[str]:
    refs: set[str] = set()
    if op.type in FMOD_CREATE_OPERATION_TYPES or op.type == "attach_parameter_preset":
        refs.add(operation_ref(op.id))
    projected = projected_result_ref(op)
    if projected:
        refs.add(projected)
    return refs


def validate_create_event_fields(data: dict[str, Any]) -> None:
    """A named FMOD Event is not a Wwise Action event or a replacement command."""
    allowed = {"name", "parent_folder", "with_spatializer",
               "declared_targets", "touches_metadata", "touches_disk"}
    extra = set(data) - allowed
    if extra:
        raise ValueError("FMOD create_event has unsupported fields: " + ", ".join(sorted(map(str, extra)))
                         + ". It creates Event structure only; playback actions, targets and replacement are not implemented.")
    if "with_spatializer" in data and type(data["with_spatializer"]) is not bool:
        raise ValueError("with_spatializer must be a boolean")


def normalize_fmod_operations(
    operations: Iterable[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Normalize envelopes and derive safety fields callers may not override."""
    normalized: list[dict[str, Any]] = []
    envelope_fields = {
        "type", "id", "description", "enabled", "status", "data", "warnings", "errors"
    }
    for index, raw in enumerate(operations):
        if not isinstance(raw, dict):
            raise TypeError("FMOD operation at index {0} must be an object".format(index))
        item = copy.deepcopy(raw)
        op_type = str(item.get("type") or "")
        raw_data = item.get("data")
        if raw_data is None:
            data: dict[str, Any] = {}
        elif isinstance(raw_data, dict):
            data = copy.deepcopy(raw_data)
        else:
            raise TypeError("FMOD operation data at index {0} must be an object".format(index))
        for key, value in item.items():
            if key not in envelope_fields:
                data[key] = copy.deepcopy(value)

        if op_type == "create_event":
            validate_create_event_fields(data)

        # Derived values overwrite caller input. They are evidence about this
        # exact operation, not knobs a caller may weaken.
        data["declared_targets"] = declared_targets_for(op_type, data)
        data["touches_metadata"] = op_type in FMOD_MUTATING_OPERATION_TYPES
        data["touches_disk"] = op_type == "import_audio"
        result: dict[str, Any] = {
            "type": op_type,
            "description": item.get("description") or _default_description(op_type, data),
            "data": data,
        }
        for field in ("id", "enabled", "status", "warnings", "errors"):
            if field in item:
                result[field] = copy.deepcopy(item[field])
        normalized.append(result)
    return normalized


def make_fmod_plan(
    request: str,
    operations: Iterable[dict[str, Any]],
    *,
    title: str = "FMOD Studio operation plan",
) -> OperationPlan:
    return make_plan(
        request,
        normalize_fmod_operations(operations),
        title=title,
        target="fmod",
    )


def validate_offline(op: Operation, prior_refs: set[str]) -> tuple[list[str], list[str]]:
    """FMOD-specific structural validation with no filesystem or socket reads."""
    errors: list[str] = []
    warnings: list[str] = []
    spec = FMOD_OPERATION_SPECS.get(op.type)
    if spec is None:
        return ["Unsupported FMOD operation type: " + str(op.type)], warnings

    data = op.data
    if op.type in MIXER_PLAN_OPERATIONS:
        from batchweaponiser.fmod.fmod_project_mixer import validate_mixer_intent

        try:
            validate_mixer_intent(op.type, data)
        except (TypeError, ValueError, OverflowError) as exc:
            errors.append(str(exc))
    from batchweaponiser.fmod.fmod_playlist_modes import is_new_target_mode_copy
    for field in spec.required:
        if (op.type == "set_property" and field == "value" and data.get("property") == "note"
                and data.get("value") == "" and ("event" in data or "expected_event_graph_sha256" in data)):
            continue  # Explicitly reviewed clearing of a scoped Event note.
        if (op.type == "copy_playlist_modes" and field == "expected_event_graph_sha256"
                and is_new_target_mode_copy(data)):
            continue  # New targets have no pre-existing Event graph to bind.
        if field not in data or data.get(field) in (None, ""):
            errors.append("Missing required field: " + field)

    if op.type == 'copy_playlist_modes':
        from batchweaponiser.fmod.fmod_playlist_modes import validate_mode_copy_request
        try:
            validate_mode_copy_request(data, prior_refs=prior_refs)
        except (TypeError, ValueError) as exc:
            errors.append(str(exc))
    if op.type == 'set_playlist_weights':
        from batchweaponiser.fmod.fmod_playlist_edit import validate_weight_edit
        try:
            validate_weight_edit(data)
        except (TypeError, ValueError) as exc:
            errors.append(str(exc))
    if op.type == 'create_parameter_definition':
        from batchweaponiser.fmod.fmod_parameter_definition_plan import validate_parameter_definition_plan_data
        try:
            validate_parameter_definition_plan_data(data)
        except (TypeError, ValueError) as exc:
            errors.append(str(exc))

    if op.type in FMOD_CREATE_OPERATION_TYPES:
        name = data.get("name")
        if name not in (None, "") and (
            not is_safe_fmod_name(name)
        ):
            errors.append("name must be 1-128 characters without slashes or control characters")
    if op.type == "create_event":
        try:
            validate_create_event_fields(data)
        except ValueError as exc:
            errors.append(str(exc))
    if op.type == "import_audio":
        source = data.get("source_file")
        if source not in (None, ""):
            if not isinstance(source, str) or not _is_absolute_path(source):
                errors.append("source_file must be an absolute path")
            elif not _WAV_RE.search(source):
                errors.append("source_file must be a .wav file")
            else:
                try:
                    source_name = source.replace("\\", "/").rsplit("/", 1)[-1]
                    asset_relative_path(source_name, data.get("asset_subdir", ""))
                except ValueError as exc:
                    errors.append(str(exc))
    if op.type in {"add_single_instrument", "add_timeline_multi_instrument", "add_timeline_event_instrument", "add_timeline_programmer_sound"}:
        track_name = data.get("track_name")
        if track_name not in (None, "") and (
            not is_safe_fmod_name(track_name)
        ):
            errors.append("track_name must be 1-128 characters without slashes or control characters")
        for field, allow_zero in (("start_seconds", True), ("length_seconds", False)):
            if field not in data:
                continue
            value = data.get(field)
            try:
                finite = type(value) in (int, float) and math.isfinite(value)
            except OverflowError:
                finite = False
            if (
                not finite
                or (value < 0 if allow_zero else value <= 0)
            ):
                errors.append(
                    field
                    + (" must be a finite non-negative number" if allow_zero else " must be a finite positive number")
                )
    if op.type in {"create_group_track", "create_timeline_track"}:
        name = data.get("name")
        if name not in (None, "") and not is_safe_fmod_name(name):
            errors.append("name must be 1-128 characters without slashes or control characters")
    if op.type == "add_command_sound":
        fields = {"event", "command_type", "name", "command_target", "target_value"}
        if set(data) - fields - {"declared_targets", "touches_metadata", "touches_disk"}:
            errors.append("command sound creation has unknown fields; playback modes, instance selection and implicit properties are not accepted")
        event_ref = data.get("event")
        if is_operation_ref(event_ref):
            errors.append("event must be an existing resolvable object (guid or event: path), not an operation ref; script-created Events have no reachable ActionSheet")
        elif not isinstance(event_ref, str) or not (
            _OBJECT_REF_RE.match(event_ref)
            and (event_ref.startswith("{") or event_ref.startswith("event:/"))
        ):
            errors.append("event must be a guid or event: path of an existing CommandSound-anchored Event")
        command_type = data.get("command_type")
        if not (type(command_type) is int and command_type in (0, 1)):
            errors.append("command_type must be exactly 0 (Start) or 1 (Stop); other enum values are unverified")
        name = data.get("name")
        if name not in (None, "") and not is_safe_fmod_name(name):
            errors.append("name must be 1-128 characters without slashes or control characters")
        if "command_target" in data:
            target_ref = data.get("command_target")
            if is_operation_ref(target_ref):
                errors.append("command_target must be an existing resolvable object, not an operation ref; a command target is reviewed and acknowledged before the plan runs")
            elif not isinstance(target_ref, str) or not (
                _OBJECT_REF_RE.match(target_ref)
                and (target_ref.startswith("{") or any(
                    target_ref.startswith(prefix) for prefix in FMOD_COMMAND_TARGET_PREFIXES))
            ):
                errors.append("command_target must be a guid or an event:/snapshot:/parameter: path of an existing CommandTarget")
        if "target_value" in data:
            if not _is_finite_number(data.get("target_value")):
                errors.append("target_value must be a finite number; it is written as an uninterpreted native scalar, not a decoded action argument")
    if op.type == "add_event_plugin_effect":
        from batchweaponiser.fmod.fmod_plugin_effects import validate_plugin_effect_fields
        errors.extend(validate_plugin_effect_fields(data))
    if op.type == "add_event_builtin_effect":
        from batchweaponiser.fmod.fmod_builtin_effects import validate_builtin_effect_fields
        errors.extend(validate_builtin_effect_fields(data))
    if op.type == "create_return_track":
        from batchweaponiser.fmod.fmod_return_tracks import validate_return_track_fields
        errors.extend(validate_return_track_fields(data))
    if op.type in {"add_automation_track", "add_automator", "add_automation_curve"}:
        from batchweaponiser.fmod.fmod_automation_factories import validate_automation_factory_fields
        errors.extend(validate_automation_factory_fields(op.type, data, prior_refs))
    if op.type == "add_automation_point":
        from batchweaponiser.fmod.fmod_automation_points import validate_automation_point_fields
        errors.extend(validate_automation_point_fields(data, prior_refs))
    if op.type == "add_modulator":
        from batchweaponiser.fmod.fmod_modulator_factories import validate_modulator_factory_fields
        errors.extend(validate_modulator_factory_fields(data, prior_refs))
    if op.type == "bind_sidechain_input":
        from batchweaponiser.fmod.fmod_sidechain_binding import validate_sidechain_input_fields
        errors.extend(validate_sidechain_input_fields(data, prior_refs))
    if op.type == "add_parameter_condition":
        from batchweaponiser.fmod.fmod_parameter_conditions import validate_parameter_condition_fields
        errors.extend(validate_parameter_condition_fields(data, prior_refs))
    if op.type == "add_event_game_parameter":
        from batchweaponiser.fmod.fmod_event_game_parameter import validate_event_game_parameter_fields
        errors.extend(validate_event_game_parameter_fields(data, prior_refs))
    if op.type in {
        "create_marker_track", "add_named_marker", "add_loop_region",
        "add_sustain_point", "add_transition_marker", "add_transition_region",
    }:
        from batchweaponiser.fmod.fmod_marker_tracks import validate_marker_fields
        errors.extend(validate_marker_fields(op.type, data))
    if op.type == "add_project_tag":
        from batchweaponiser.fmod.fmod_project_tags import validate_project_tag_fields
        errors.extend(validate_project_tag_fields(data))
    if op.type in {"create_timeline_track", "add_timeline_multi_instrument", "add_timeline_event_instrument", "add_timeline_programmer_sound", "add_playlist_single_sound", "initialize_playlist_weights"}:
        fields = {"create_timeline_track": {"event", "name"},
                  "add_timeline_multi_instrument": {"event", "track", "start_seconds", "length_seconds"},
                  "add_timeline_event_instrument": {"event", "track", "target_event", "name", "start_seconds", "length_seconds"},
                  "add_timeline_programmer_sound": {"event", "track", "start_seconds", "length_seconds"},
                  "add_playlist_single_sound": {"container", "audio_file", "name"},
                  "initialize_playlist_weights": {"container", "entries"}}[op.type]
        if set(data) - fields - {"declared_targets", "touches_metadata", "touches_disk"}:
            errors.append("container creation has unknown fields; modes, weights, placeholder, key and implicit properties are not accepted")
        for field in {"create_timeline_track": ("event",),
                      "add_timeline_multi_instrument": ("event", "track"),
                      "add_timeline_event_instrument": ("event", "track", "target_event"),
                      "add_timeline_programmer_sound": ("event", "track"),
                      "add_playlist_single_sound": ("container",), "initialize_playlist_weights": ("container",)}[op.type]:
            if not is_operation_ref(data.get(field)):
                errors.append(field + " must be an exact prior creation operation, not an existing object")
    if op.type == "initialize_playlist_weights":
        from batchweaponiser.fmod.fmod_playlist_weights import validate_weight_entries
        try:
            entries = validate_weight_entries(data.get("entries"))
            if any(row["sound"] not in prior_refs for row in entries):
                errors.append("weight entries must reference prior created sounds")
        except ValueError as exc:
            errors.append(str(exc))
    if op.type == "add_parameter_single_instrument":
        value = data.get("parameter_value")
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not isinstance(value, int):
            errors.append("parameter_value must be an integer discrete parameter slot")
        transition = data.get("transition", "cut")
        if transition not in {"cut", "ahdsr"}:
            errors.append("transition must be cut or ahdsr")
    if op.type == "add_instrument_adsr":
        from batchweaponiser.fmod.fmod_envelope_creation import standalone_envelope, validate_envelope_shape
        if standalone_envelope(op):
            try: validate_envelope_shape(data)
            except ValueError as exc: errors.append(str(exc))
        if not is_operation_ref(data.get("instrument")) and data.get("expected_is_cutoff") is not True:
            errors.append("existing instrument ADSR upgrade requires expected_is_cutoff=true")
        timing_keys = {"hold_ms", "decay_ms"} & data.keys()
        if timing_keys and timing_keys != {"hold_ms", "decay_ms"}:
            errors.append("hold_ms and decay_ms must be supplied together")
        for field in ("attack_ms", "release_ms", "initial_db", "peak_db", "sustain_db", "final_db", *sorted(timing_keys)):
            value = data.get(field)
            try:
                finite = type(value) in (int, float) and math.isfinite(value)
            except OverflowError:
                finite = False
            if not finite:
                errors.append(field + " must be a finite number")
            elif field in timing_keys and value < 0:
                errors.append(field + " must be non-negative")
            if finite:
                from batchweaponiser.fmod.fmod_scalars import ADSR_ENVELOPE_FIELDS, validate_scalar_value
                try:
                    validate_scalar_value(ADSR_ENVELOPE_FIELDS[field], value)
                except ValueError as exc:
                    errors.append(field + ": " + str(exc))
        if isinstance(data.get("attack_ms"), (int, float)) and data.get("attack_ms") < 0:
            errors.append("attack_ms must be non-negative")
        if isinstance(data.get("release_ms"), (int, float)) and data.get("release_ms") < 0:
            errors.append("release_ms must be non-negative")
    if op.type == "set_event_max_voices":
        from batchweaponiser.fmod.fmod_instance_limit import validate_instance_limit_request
        required = {"event", "mixer", "value", "expected_current", "expected_event_graph_sha256"}
        if set(data) - required - {"declared_targets", "touches_metadata", "touches_disk"}:
            errors.append("Physical instance limit has unsupported fields")
        try:
            validate_instance_limit_request({key: data[key] for key in required if key in data})
        except ValueError as exc:
            errors.append(str(exc))
    if op.type == "verify_parameter_selector":
        mappings = data.get("mappings")
        if not isinstance(mappings, list) or not mappings:
            errors.append("mappings must be a non-empty list")
        else:
            slots: set[int] = set()
            for index, mapping in enumerate(mappings):
                if not isinstance(mapping, dict):
                    errors.append("mapping at index " + str(index) + " must be an object")
                    continue
                slot = mapping.get("parameter_value")
                if not isinstance(slot, int) or isinstance(slot, bool):
                    errors.append("mapping parameter_value must be an integer")
                elif slot in slots:
                    errors.append("mapping parameter values must be unique: " + str(slot))
                else:
                    slots.add(slot)
            if data.get("transition") not in {"cut", "ahdsr"}:
                errors.append("transition must be cut or ahdsr")
    if op.type in {"set_name", "move_object"}:
        for field in ("expected_namespace_sha256", "expected_preservation_sha256"):
            if not isinstance(data.get(field), str) or not re.fullmatch(r"[0-9a-f]{64}", data[field]):
                errors.append(field + " requires an exact SHA-256 hash")
        for field in (("ref", "new_parent") if op.type == "move_object" else ("ref",)):
            if not is_plan_ref(data.get(field)) or is_operation_ref(data.get(field)):
                errors.append(field + " must identify an existing Event namespace object")
        if op.type == "set_name" and (not is_safe_fmod_name(data.get("new_name")) or data.get("new_name") in {".", ".."}):
            errors.append("new_name must be an exact safe FMOD name")
    if op.type == "set_property":
        from batchweaponiser.fmod.fmod_scalars import is_scoped_scalar, validate_scalar_value
        if data.get("property") in ("start", "length") and not is_scoped_scalar(data):
            errors.append("Timeline edits require exact scoped Event graph authorization")
        if is_scoped_scalar(data):
            for field in ("ref", "event"):
                if not is_plan_ref(data.get(field)) or is_operation_ref(data.get(field)):
                    errors.append("scoped scalar " + field + " must identify an existing object")
            if not isinstance(data.get("expected_event_graph_sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", data["expected_event_graph_sha256"]):
                errors.append("scoped scalar requires an exact SHA-256 Event graph hash")
            for field in ("value", "expected_current"):
                try:
                    validate_scalar_value(data.get("property"), data.get(field), previous=field == "expected_current")
                except (ValueError, TypeError) as exc:
                    errors.append(str(exc))
        prop = data.get("property")
        if isinstance(prop, str) and prop in FMOD_STRUCTURAL_PROPERTIES:
            errors.append("Structural properties require a dedicated authorized operation: " + prop)
        if prop not in (None, "") and (
            not isinstance(prop, str) or not _PROPERTY_RE.fullmatch(prop)
        ):
            errors.append("property is not a safe FMOD property name")
        for field in ("value", "expected_current"):
            if field in data:
                value = data[field]
                if not (type(value) in (str, bool, int, float) or (field == "expected_current" and value is None)):
                    errors.append(field + " must be a scalar; object/array writes require a dedicated operation")
                if type(value) in (int, float):
                    try:
                        if not math.isfinite(value):
                            errors.append(field + " must be finite")
                    except OverflowError:
                        errors.append(field + " exceeds the scalar numeric range")
                try:
                    json.dumps(data[field], ensure_ascii=True, allow_nan=False)
                except (TypeError, ValueError):
                    errors.append(field + " must be a finite JSON value")
    if op.type == "set_reference":
        if data.get("relationship") not in {"audioFile", "output", "event", "commandTarget"}:
            errors.append("set_reference supports only audioFile, output, commandTarget or specialized event references")
        if data.get("relationship") == "event":
            if not isinstance(data.get("expected_reference_contract_sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", data["expected_reference_contract_sha256"]):
                errors.append("EventSound retarget requires an exact reference contract SHA-256")
            if type(data.get("max_nodes")) is not int or not 1 <= data["max_nodes"] <= 10000:
                errors.append("EventSound retarget requires explicit max_nodes in 1..10000")
        if not isinstance(data.get("expected_event_graph_sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", data["expected_event_graph_sha256"]):
            errors.append("set_reference requires an exact SHA-256 Event graph hash")
        for field in ("ref", "event", "value", "expected_current"):
            if not is_plan_ref(data.get(field)) or is_operation_ref(data.get(field)):
                errors.append("set_reference " + field + " must identify an existing object")
    if op.type in {"set_fade_in_curve", "set_fade_out_curve"}:
        from batchweaponiser.fmod.fmod_fade_curves import validate_fade_curve_request
        try:
            validate_fade_curve_request(data, side="in" if op.type == "set_fade_in_curve" else "out")
        except ValueError as exc:
            errors.append(str(exc))
    if op.type in {"set_this_plan_fade_in_curve", "set_this_plan_fade_out_curve"}:
        from batchweaponiser.fmod.fmod_fade_curves import validate_this_plan_fade_request
        try:
            validate_this_plan_fade_request(
                data, side="in" if op.type == "set_this_plan_fade_in_curve" else "out")
        except ValueError as exc:
            errors.append(str(exc))
    if op.type in {"set_existing_fade_in_curve", "set_existing_fade_out_curve", "set_existing_fixture_fade_in_curve", "set_existing_fixture_fade_out_curve"}:
        from batchweaponiser.fmod.fmod_existing_fixture_fade import validate_existing_fixture_fade_request
        try:
            validate_existing_fixture_fade_request(
                data, side="in" if op.type in {"set_existing_fade_in_curve", "set_existing_fixture_fade_in_curve"} else "out")
        except ValueError as exc:
            errors.append(str(exc))
    if op.type in {"set_existing_fade_in_point_properties", "set_existing_fade_out_point_properties"}:
        from batchweaponiser.fmod.fmod_existing_fixture_fade import validate_existing_fade_point_property_request
        try:
            validate_existing_fade_point_property_request(
                data, side="in" if op.type == "set_existing_fade_in_point_properties" else "out")
        except ValueError as exc:
            errors.append(str(exc))
    if op.type == "official_delete_this_plan_fade_objects":
        from batchweaponiser.fmod.fmod_fade_curves import validate_this_plan_fade_official_delete_request
        try:
            validate_this_plan_fade_official_delete_request(data)
        except ValueError as exc:
            errors.append(str(exc))
    if op.type == "assign_to_bank" and ("expected_banks" in data or "expected_event_graph_sha256" in data):
        expected = data.get("expected_banks")
        if not isinstance(expected, list) or any(not is_plan_ref(ref) or is_operation_ref(ref) for ref in expected):
            errors.append("expected_banks must be the complete list of existing Bank references")
        elif len(set(expected)) != len(expected):
            errors.append("expected_banks must not contain duplicates")
        if not isinstance(data.get("expected_event_graph_sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", data["expected_event_graph_sha256"]):
            errors.append("scoped Bank assignment requires an exact SHA-256 Event graph hash")

    for field in _reference_fields(op.type):
        value = data.get(field)
        if value in (None, ""):
            continue
        if not is_plan_ref(value):
            errors.append(
                field + " must be a typed FMOD path, GUID, or prior op:<id> reference"
            )
        elif is_operation_ref(value) and value not in prior_refs:
            errors.append(field + " refers to an operation that has not created an object yet: " + value)

    if op.type == "verify":
        check = data.get("check")
        from batchweaponiser.fmod.fmod_relationship_checks import graph_relationship_check
        graph_membership = graph_relationship_check(data)
        if check in {"object_properties", "descendant_counts", "object_reference", "soundbank_inclusion", "playlist_configuration", "command_configuration", "event_action"} or graph_membership:
            from batchweaponiser.fmod.fmod_verify import validate_verify_request
            try:
                validate_verify_request(data)
            except ValueError as exc:
                errors.append(str(exc))
        if check == 'event_action':
            from batchweaponiser.fmod.fmod_event_action_verification import event_action_refs
            for value in event_action_refs(data):
                if isinstance(value, str) and is_operation_ref(value) and value not in prior_refs:
                    errors.append('event action refers to a future creation: ' + value)
        if check == 'command_configuration':
            from batchweaponiser.fmod.fmod_command_verification import command_check_refs
            for value in command_check_refs(data):
                if isinstance(value, str) and is_operation_ref(value) and value not in prior_refs:
                    errors.append('command check refers to a future creation: ' + value)
        if check == 'playlist_configuration':
            from batchweaponiser.fmod.fmod_playlist_verification import playlist_check_refs
            for value in playlist_check_refs(data):
                if isinstance(value, str) and is_operation_ref(value) and value not in prior_refs:
                    errors.append('playlist check refers to a future creation: ' + value)
        if check in {'object_reference', 'soundbank_inclusion'} or graph_membership:
            for field in (('event', 'expected') if check == 'object_reference' or graph_membership else ('object_ref',)):
                value = data.get(field)
                if isinstance(value, str) and is_operation_ref(value) and value not in prior_refs:
                    errors.append(field + ' refers to an operation that has not created an object yet: ' + value)
        if check not in FMOD_VERIFY_CHECKS:
            errors.append("Unsupported FMOD verify check: " + str(check))
        if check in {"property_equals", "relationship_contains"} and "expected" not in data:
            errors.append("Verify " + str(check) + " requires field: expected")
        if check == "property_equals" and not _PROPERTY_RE.fullmatch(
            str(data.get("property") or "")
        ):
            errors.append("Verify property_equals requires a safe property field")
        if check == "relationship_contains" and not _PROPERTY_RE.fullmatch(
            str(data.get("relationship") or "")
        ):
            errors.append("Verify relationship_contains requires a safe relationship field")

    expected_targets = declared_targets_for(op.type, data)
    if list(data.get("declared_targets") or []) != expected_targets:
        warnings.append("declared_targets was recomputed from the operation")
        data["declared_targets"] = expected_targets
    data["touches_metadata"] = op.type in FMOD_MUTATING_OPERATION_TYPES
    data["touches_disk"] = op.type == "import_audio"
    return errors, warnings


def preview_summary(plan: OperationPlan) -> dict[str, Any]:
    declared: set[str] = set()
    projected: list[str] = []
    mutating = 0
    for op in plan.operations:
        if not op.enabled:
            continue
        declared.update(str(item) for item in op.data.get("declared_targets") or [])
        ref = projected_result_ref(op)
        if ref:
            projected.append(ref)
        if op.type in FMOD_MUTATING_OPERATION_TYPES:
            mutating += 1
    from batchweaponiser.fmod.fmod_automation_factories import (
        has_automation_factory_operation,
        automation_factory_plan_on_proved_surfaces,
    )
    from batchweaponiser.fmod.fmod_modulator_factories import (
        has_modulator_factory_operation,
        modulator_factory_plan_on_proved_surfaces,
    )
    from batchweaponiser.fmod.fmod_sidechain_binding import (
        has_sidechain_input_operation,
        sidechain_input_plan_on_proved_surfaces,
    )
    from batchweaponiser.fmod.fmod_parameter_conditions import (
        has_parameter_condition_operation,
        parameter_condition_plan_on_proved_surfaces,
    )
    from batchweaponiser.fmod.fmod_event_game_parameter import (
        has_event_game_parameter_operation,
        event_local_parameter_plan_on_proved_surfaces,
    )
    from batchweaponiser.fmod.fmod_automation_points import (
        has_automation_point_operation,
        automation_point_public_apply_allowed,
    )
    unproved_automation = (
        has_automation_factory_operation(plan)
        and automation_factory_plan_on_proved_surfaces(plan) is not True
    )
    unproved_automation_point = (
        has_automation_point_operation(plan)
        and automation_point_public_apply_allowed(plan) is not True
    )
    unproved_modulator = (
        has_modulator_factory_operation(plan)
        and modulator_factory_plan_on_proved_surfaces(plan) is not True
    )
    unproved_condition = (
        has_parameter_condition_operation(plan)
        and parameter_condition_plan_on_proved_surfaces(plan) is not True
    )
    unproved_event_local = (
        has_event_game_parameter_operation(plan)
        and event_local_parameter_plan_on_proved_surfaces(plan) is not True
    )
    unproved_sidechain_input = (
        has_sidechain_input_operation(plan)
        and sidechain_input_plan_on_proved_surfaces(plan) is not True
    )
    mixer_candidates = mixer_operations(plan)
    apply_available = not (unproved_automation or unproved_automation_point or unproved_modulator or unproved_sidechain_input or unproved_condition or unproved_event_local or mixer_candidates)
    result = {
        "target": "fmod",
        "declared_targets": sorted(declared),
        "projected_results": projected,
        "mutating_operations": mutating,
        "metadata_policy": "full_snapshot_deep_hash_zero_exemptions",
        "touches_assets": any(
            op.enabled and op.type == "import_audio" for op in plan.operations
        ),
        "touches_banks": False,
        "apply_available": apply_available,
        "generic_apply_available": False,
        "apply_entrypoint": "apply_fmod_operation_plan",
        "requires_independent_token": apply_available,
    }
    if mixer_candidates:
        from batchweaponiser.fmod.fmod_project_mixer import describe_mixer_intent, project_mixer_scope_requirements

        mixer_previews = []
        for op in mixer_candidates:
            try:
                preview = describe_mixer_intent(op.type, op.data)
                preview["required_authorization_scope"] = project_mixer_scope_requirements(op.type, op.data)
            except (TypeError, ValueError, OverflowError) as exc:
                preview = {"problems": [str(exc)], "apply_available": False}
            mixer_previews.append({"operation_id": op.id, "type": op.type, **preview})
        result["project_mixer_previews"] = mixer_previews
    return result


def _reference_fields(op_type: str) -> tuple[str, ...]:
    return {
        "set_playlist_weights": ("event", "container"),
        "copy_playlist_modes": ("event", "container", "source_event", "source_container"),
        "set_name": ("ref",),
        "move_object": ("ref", "new_parent"),
        "import_audio": (),
        "create_event_folder": ("parent_folder",),
        "create_event": ("parent_folder",),
        "add_single_instrument": ("event", "audio_file"),
        "create_bank": ("parent_folder",),
        "create_mixer_group": ("output",),
        "assign_to_bank": ("event", "bank"),
        "route_event_output": ("event", "bus"),
        "set_property": ("ref",),
        "set_fade_in_curve": ("ref", "event"),
        "set_fade_out_curve": ("ref", "event"),
        "set_this_plan_fade_in_curve": ("ref", "event"),
        "set_this_plan_fade_out_curve": ("ref", "event"),
        "set_existing_fade_in_curve": ("ref", "event"),
        "set_existing_fade_out_curve": ("ref", "event"),
        "set_existing_fade_in_point_properties": ("ref", "event"),
        "set_existing_fade_out_point_properties": ("ref", "event"),
        "set_existing_fixture_fade_in_curve": ("ref", "event"),
        "set_existing_fixture_fade_out_curve": ("ref", "event"),
        "official_delete_this_plan_fade_objects": ("event",),
        "set_reference": ("ref", "value", "expected_current", "event"),
        "attach_parameter_preset": ("event", "parameter"),
        "create_group_track": ("event",),
        "create_timeline_track": ("event",),
        "add_timeline_multi_instrument": ("event", "track"),
        "add_timeline_event_instrument": ("event", "track", "target_event"),
        "add_timeline_programmer_sound": ("event", "track"),
        "add_event_plugin_effect": ("event",),
        "add_event_builtin_effect": ("event",),
        "create_return_track": ("event",),
        "create_marker_track": ("event",),
        "add_named_marker": ("track",),
        "add_loop_region": ("track",),
        "add_sustain_point": ("track",),
        "add_transition_marker": ("track", "destination"),
        "add_transition_region": ("track", "destination"),
        "add_project_tag": ("workspace",),
        "add_playlist_single_sound": ("container", "audio_file"),
        "add_command_sound": ("event", "command_target"),
        "initialize_playlist_weights": ("container",),
        "add_parameter_single_instrument": ("track", "parameter", "audio_file"),
        "add_instrument_adsr": ("instrument", "event"),
        "set_event_max_voices": ("event", "mixer"),
        "verify_parameter_selector": ("event", "parameter"),
        "create_parameter_definition": ("parent_ref", "parent_path", "parameter_path"),
        "add_automation_track": ("event",),
        "add_automator": ("event",),
        "add_automation_curve": ("event", "automator"),
        "add_automation_point": ("event", "curve"),
        "add_modulator": ("event", "instrument"),
        "bind_sidechain_input": ("event", "modulator", "sidechain"),
        "add_parameter_condition": ("event", "triggerable", "parameter"),
        "add_event_game_parameter": ("event",),
        "verify": ("ref",),
    }.get(op_type, ())


def reference_fields(op_type: str) -> tuple[str, ...]:
    return _reference_fields(op_type)


def _child_ref(parent: Any, name: str, prefix: str) -> str | None:
    if not isinstance(parent, str) or not parent.startswith(prefix):
        return None
    return parent.rstrip("/") + "/" + name


def _default_description(op_type: str, data: dict[str, Any]) -> str:
    if op_type == "set_property" and data.get("property") == "looping":
        return f"Set instrument/playlist looping toggle to {data.get('value')} on {data.get('ref')}; preserve playCount, isAsync and playback modes; not a guarantee of infinite playback"
    if op_type == "set_property" and data.get("property") in {"triggerProbabilityEnabled", "triggerProbability"}:
        unit = "boolean" if data["property"] == "triggerProbabilityEnabled" else "percentage points (0..100)"
        return f"Set instrument {data['property']} to {data.get('value')} {unit} on {data.get('ref')}; change only this field, not playlist weight or effective playback"
    if op_type == "set_property" and data.get("property") in {"volume", "pitch"}:
        unit = "dB" if data["property"] == "volume" else "semitones"
        return f"Set owned instrument base {data['property']} to {data.get('value')} {unit} on {data.get('ref')}; preserve automation/modulation and references"
    labels = {
        "set_name": "Rename FMOD object {ref} to {new_name}",
        "move_object": "Move FMOD object {ref} to {new_parent}",
        "import_audio": "Import FMOD audio {source_file}",
        "create_event_folder": "Create FMOD event folder {name}",
        "create_event": "Create FMOD event {name}",
        "add_single_instrument": "Add a single instrument to {event}",
        "create_bank": "Create FMOD bank {name}",
        "create_mixer_group": "Create FMOD mixer group {name}",
        "create_mixer_vca": "Preview a project VCA {name} and its bus memberships",
        "create_mixer_return": "Preview a project Return Bus {name} and its output",
        "add_mixer_send": "Preview a project Mixer Send to {return_bus}",
        "create_mixer_snapshot": "Preview a project Snapshot {name} and its explicit volume properties",
        "assign_to_bank": "Add {event} to {bank}, preserving existing memberships",
        "route_event_output": "Route {event} to {bus}",
        "set_property": "Set {property} on {ref}",
        "attach_parameter_preset": "Attach parameter {parameter} to {event}",
        "create_group_track": "Create parameter selector track {name} on {event}",
        "create_timeline_track": "Create container Timeline track {name} on new Event {event}",
        "add_timeline_multi_instrument": "Create MultiSound on new track {track}; playback mode unchanged, not a random-weight contract",
        "add_timeline_event_instrument": "Create EventSound {name} on new track {track} referencing a later new Event or an existing Snapshot {target_event}; Snapshot creation is not supported; separate Token required; no Mixer rerouting or runtime behavior claim",
        "add_timeline_programmer_sound": "Create ProgrammerSound on new track {track} via official GroupTrack.addSound(timeline, ProgrammerSound, start, length); no placeholder, key, name or SoundScatterer contract",
        "add_event_plugin_effect": "Create a plug-in effect on new Event {event} via official workspace.createPlugin(plugin_identifier) and owner=masterTrack.mixerGroup.effectChain; not addEffect, not a plug-in instrument, no parameter writes",
        "add_event_builtin_effect": "Create an official builtin effect on new Event {event} via MixerBusEffectChain.addEffect(effect_type) on masterTrack.mixerGroup.effectChain; string allowlist only, end of chain, no plugin identifiers, no parameter writes",
        "create_return_track": "Create an official Event return track named {name} on new Event {event} via Event.addReturnTrack(name); requires observed ReturnTrack.mixerReturn EventMixerReturn, not project MixerReturn or Wwise Aux",
        "create_marker_track": "Create an official MarkerTrack on new or GUID-authorized Event {event} via Event.addMarkerTrack()",
        "add_named_marker": "Create an official NamedMarker {name} on new MarkerTrack {track} via MarkerTrack.addNamedMarker(name, position)",
        "add_loop_region": "Create an official LoopRegion {name} on new MarkerTrack {track} via MarkerTrack.addRegion(position, length, name, loopMode)",
        "add_sustain_point": "Create an official SustainPoint on new MarkerTrack {track} via MarkerTrack.addSustainPoint(position)",
        "add_transition_marker": "Create an official TransitionMarker on new MarkerTrack {track} via MarkerTrack.addTransitionMarker(position, destination) to a this-plan NamedMarker or LoopRegion",
        "add_transition_region": "Create an official TransitionRegion on new MarkerTrack {track} via MarkerTrack.addTransitionRegion(position, length, destination) to a this-plan NamedMarker or LoopRegion",
        "add_project_tag": "Create a project-level Tag named {name} via official workspace.addTag(name) under bound workspace {workspace}; refuse an existing same-name tag, no Event binding, no invented tag fields",
        "add_playlist_single_sound": "Create new playlist SingleSound {name} in {container} using {audio_file}; no existing sound migration",
        "add_command_sound": "Create CommandSound {name} (command_type {command_type}) on existing CommandSound-anchored Event {event}; factory/mount evidence only, not runtime Start/Stop behavior qualification",
        "initialize_playlist_weights": "Initialize the complete explicit percentage set on new playlist {container}; playback mode unchanged",
        "set_playlist_weights": "Set the complete existing percentage vector on {container}; preserve modes, members and all other graph content",
        "copy_playlist_modes": "Copy both observed native modes from {source_container} to {container}; no enum-name inference or source mutation",
        "add_parameter_single_instrument": "Add parameter sound at {parameter_value} on {track}",
        "add_instrument_adsr": "Add ADSR to {instrument}",
        "set_event_max_voices": "Set physical EventMixerMaster {mixer} maxInstances to {value} for {event}; preserve instanceStealing",
        "verify_parameter_selector": "Verify parameter selector topology on {event}",
        "set_fade_in_curve": "Call official Sound.setFadeInCurve(length, optional curveShape) on existing Sound {ref}; recoverable only from observed absent presence via official length 0; no point format or AHDSR; numeric readback is not officially documented",
        "set_fade_out_curve": "Call official Sound.setFadeOutCurve(length, optional curveShape) on existing Sound {ref}; recoverable only from observed absent presence via official length 0; no point format or AHDSR; numeric readback is not officially documented",
        "set_this_plan_fade_in_curve": "Call official Sound.setFadeInCurve on a same-plan created Sound {ref}; journal FadeCurve/AutomationPoint; length 0 refused; public general apply stays closed",
        "set_this_plan_fade_out_curve": "Call official Sound.setFadeOutCurve on a same-plan created Sound {ref}; journal FadeCurve/AutomationPoint; length 0 refused; public general apply stays closed",
        "set_existing_fade_in_curve": "Call official Sound.setFadeInCurve on a same-plan official Sound {ref} that already has a journaled official fade pre-image; restore by replaying official setFade*; Event delete is cleanup only",
        "set_existing_fade_out_curve": "Call official Sound.setFadeOutCurve on a same-plan official Sound {ref} that already has a journaled official fade pre-image; restore by replaying official setFade*; Event delete is cleanup only",
        "set_existing_fade_in_point_properties": "Write official FadeCurve start/end AutomationPoint properties on existing fade-in of Sound {ref} via ManagedProperty.setValue; restore by writing the first official pre-image properties back; Event is kept",
        "set_existing_fade_out_point_properties": "Write official FadeCurve start/end AutomationPoint properties on existing fade-out of Sound {ref} via ManagedProperty.setValue; restore by writing the first official pre-image properties back; Event is kept",
        "set_existing_fixture_fade_in_curve": "Call official Sound.setFadeInCurve on a same-plan ProgrammerSound {ref} that already has a journaled official fade, capturing an official relationship/point pre-image first; restore by replaying the creating setFade* arguments, not by Event deleteObject or child delete; length 0 and user Events are refused",
        "set_existing_fixture_fade_out_curve": "Call official Sound.setFadeOutCurve on a same-plan ProgrammerSound {ref} that already has a journaled official fade, capturing an official relationship/point pre-image first; restore by replaying the creating setFade* arguments, not by Event deleteObject or child delete; length 0 and user Events are refused",
        "official_delete_this_plan_fade_objects": "Official project.deleteObject on this-plan journaled FadeCurve/AutomationPoint of Event {event} only; Event cascade is fallback, not independent fade recovery",
        "create_parameter_definition": "Create FMOD parameter definition {parameter_path}; plan vocabulary and private coordinator only, not native public Apply qualification",
        "add_automation_track": "Create an official AutomationTrack on this-plan new Event {event} via AudioTrack.addAutomationTrack(automatable, property_name); official example properties only; public apply admitted only for the live-proved master mixer_group volume surface after entity-level deleteObject recovery",
        "add_automator": "Create an official Automator on this-plan new Event {event} via AutomatableObject.addAutomator(property_name); official example properties only; public apply admitted only after scoped entity-level deleteObject recovery",
        "add_automation_curve": "Create an official AutomationCurve on this-plan Automator {automator} via Automator.addAutomationCurve(timeline or official ParameterPreset.parameter); public apply admitted only after scoped entity-level deleteObject recovery",
        "add_automation_point": "Create an official AutomationPoint on this-plan AutomationCurve {curve} via AutomationCurve.addAutomationPoint(position, value) on this-plan master mixer_group bus volume; a GameParameter axis declares official GameParameter.minimum/maximum and execute time re-reads them; a Timeline axis uses official parameters-reference 23.1 (minimum always 0, maximum from official Timeline modules and markers) and does not accept caller-declared parameter_min/parameter_max; volume values must be finite and <= 10 dB; event macros Pitch values on EventMixerMaster must be within official -24 st to 24 st (property_range_kind pitch_st); invented floors, instrument or group-track bus pitch, and fade objects are refused",
        "add_modulator": "Create an official Randomizer, Sidechain or Autopitch modulator on a this-plan Sound or Event mixer master {instrument} via AutomatableObject.addModulator(modulator_type, property_name); official example properties volume/pitch only; LFO refused; ADSR stays on add_instrument_adsr; public apply admitted only for live-proved this-plan MultiSound, SingleSound, ProgrammerSound and EventMixerMaster type-property surfaces after entity-level deleteObject recovery; same-property reuse of an existing modulator is refused",
        "bind_sidechain_input": "Bind this-plan SidechainModulator {modulator} to this-plan model.Sidechain effect {sidechain} via official ManagedRelationship.add on relationships.sidechains; ToMany; not an addModulator argument; existing project Sidechain effects are never bind or delete targets",
        "add_event_game_parameter": "Call official Event.addGameParameter(parameterDefinition) on this-plan Event {event}; live return is a ParameterProxy and a project ParameterPreset at parameter:/{name}; Event delete does not remove the Preset; recover by official deleteObject of this-plan ParameterPreset only",
        "add_parameter_condition": "Create an official ParameterCondition on this-plan Triggerable {triggerable} via Triggerable.addParameterCondition(parameter, min, max); parameter is an official project ParameterPreset path (parameter:/) or this-plan add_event_game_parameter, not an Event.addGameParameter or ParameterProxy attachment and not another Event local parameter; public apply admitted only for the live-proved this-plan LoopRegion, TransitionMarker, TransitionRegion and add_single_instrument SingleSound plus official ParameterPreset lookup surfaces, using official GameParameter.minimum/maximum; SingleSound requires an authorized AudioFile on the existing public factory; labeled, Timeline, inverted, event-state and GameParameter range writes stay refused",
        "verify": "Verify {check} on {ref}",
    }
    template = labels.get(op_type, "FMOD operation " + (op_type or "<missing type>"))
    if op_type == "add_command_sound" and data.get("command_target") is not None:
        # A command never selects one playing instance: Start creates an
        # instance independent of the issuing Event, and Stop/Stop Immediate
        # affect every instance of the target. Say so in the reviewed text.
        template = (
            "Create CommandSound {name} (command_type {command_type}) on existing CommandSound-anchored "
            "Event {event}, targeting {command_target}; the command affects every instance of that target, "
            "never one selected instance; factory/mount/reference evidence only, not runtime Start/Stop "
            "behavior qualification"
        )
    try:
        return template.format(**data)
    except (KeyError, ValueError):
        return template


def _is_absolute_path(value: str) -> bool:
    """Accept native Windows absolute paths and POSIX absolute paths.

    Pure planning stays platform-neutral and performs no filesystem reads. The
    Apply preview resolves the path, checks the file and binds its SHA-256.
    """
    return bool(re.match(r"^[A-Za-z]:[\\/]", value) or value.startswith("/"))
