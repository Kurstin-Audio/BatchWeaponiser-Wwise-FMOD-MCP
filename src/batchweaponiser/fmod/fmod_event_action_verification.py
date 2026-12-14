"""Native Start/Stop authoring checks; never a playback qualification."""
from copy import deepcopy

from batchweaponiser.fmod.fmod_command_verification import (
    command_project_identity, validate_command_check, verify_command_configuration,
)
from batchweaponiser.fmod.fmod_path_preservation import digest
from batchweaponiser.fmod.fmod_verify import FmodVerificationError, _stable_event, _owned_ids

# Derived from paired UI-authored samples.
_ACTION_TYPES = {"start": 0, "stop": 1}
_QUALIFIED_VERSION = (2, 3, 14)


def event_action_refs(data):
    expected = data.get("expected")
    return [data.get("ref"), expected.get("target") if type(expected) is dict else None]


def validate_event_action_check(data):
    if data.get("check") != "event_action" or set(data) - {
        "check", "ref", "expected", "max_nodes", "declared_targets",
        "touches_metadata", "touches_disk"
    }:
        raise ValueError("event_action accepts only exact FMOD action configuration fields")
    expected = data.get("expected")
    if type(expected) is not dict or set(expected) != {"action", "target", "target_value"}:
        raise ValueError("event_action requires explicit action, target and target_value")
    if type(expected["action"]) is not str or expected["action"] not in _ACTION_TYPES:
        raise ValueError("event_action supports only start/stop; Pause/Resume/Break have no admitted native counterpart")
    # Share strict reference, finite-number and read-budget validation.
    validate_command_check(dict(check="command_configuration", ref=data.get("ref"),
        event=data.get("ref"), max_nodes=data.get("max_nodes", 2000),
        expected=dict(target=expected["target"], command_type=_ACTION_TYPES[expected["action"]],
                      target_value=expected["target_value"])))


def verify_event_action(adapter, data):
    validate_event_action_check(data)
    result = dict(check="event_action", ref=data["ref"], expected=deepcopy(data["expected"]),
        passed=False, configuration_sha256=None, action_count=None, observations=[],
        writes_performed=False, playback_semantics_verified=False,
        external_consumers_verified=False, inverse_consumers_verified=False,
        trigger_design_verified=False, basis="exactly_one_owned_native_command_configuration")
    try:
        identity = command_project_identity(adapter, required_version=_QUALIFIED_VERSION)
        graphs, core, owner = _stable_event(adapter, data["ref"], data.get("max_nodes", 2000), result)
        result["observations"] = deepcopy(graphs)
        owned = _owned_ids(core, owner["id"])
        commands = [n for n in core["nodes"] if n["id"] in owned and n["entity"] == "CommandSound"]
        result["action_count"] = len(commands)
        if len(commands) != 1:
            raise ValueError("event_action requires exactly one owned CommandSound")
        action = data["expected"]["action"]
        config = verify_command_configuration(adapter, dict(check="command_configuration",
            ref=commands[0]["id"], event=data["ref"], max_nodes=data.get("max_nodes", 2000),
            expected=dict(target=data["expected"]["target"], command_type=_ACTION_TYPES[action],
                          target_value=data["expected"]["target_value"])), required_version=_QUALIFIED_VERSION)
        result["command_configuration"] = config
        if config["project_identity"] != identity or config["graph_sha256"] != graphs[-1]["graph_sha256"]:
            raise ValueError("Event or project changed between action census and command verification")
        target_id = config["actual"]["target"]
        target = next(n for n in core["nodes"] if n["id"] == target_id)
        if target["entity"] not in {"Event", "Snapshot"}:
            raise ValueError("Start/Stop action target must be an Event or Snapshot")
        result.update(passed=True, action=action, command_id=commands[0]["id"],
            native_command_type=_ACTION_TYPES[action], graph_sha256=config["graph_sha256"],
            project_identity=config["project_identity"],
            enum_evidence="Studio 2.03.14 paired UI-authored Start/Stop samples, 2026-09-21",
            native_instance_behavior="new_independent_instance" if action == "start" else "all_target_instances",
            configuration_sha256=digest(dict(check="event_action", action=action,
                command_configuration_sha256=config["configuration_sha256"], action_count=1)))
        return result
    except Exception as exc:
        if isinstance(exc, FmodVerificationError):
            result["read_failure"] = deepcopy(exc.details)
        raise FmodVerificationError(str(exc), **result) from exc
