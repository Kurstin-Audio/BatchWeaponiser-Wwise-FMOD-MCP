"""Official Wwise Transport session lifecycle.

ak.wwise.core.transport.create / executeAction / getState / getList / destroy
are session controls, not project authoring and not Wwise undo. Official
action values are play, stop, pause, playStop, and playDirectly. Omitting
transport on executeAction officially acts on every transport; the product
never omits it unless the caller explicitly requests stop_all.

These functions are restricted to userInterface and commandLine, so WwiseConsole
WAAPI is an official Console/API surface. That is not audible acceptance: a
transport state of playing or stopped is the official API contract only and does not mean sound was heard.
"""

from __future__ import annotations

from typing import Any, Mapping

from batchweaponiser.wwise.wwise_apply_authorization import (
    E_INVALID_ARGUMENT,
    E_TARGET_NOT_FOUND,
    E_TRANSPORT_NOT_FOUND,
    WwiseApplyRefused,
)
from batchweaponiser.wwise.wwise_object_scope import resolve_existing

TRANSPORT_ACTIONS = frozenset({"play", "stop", "pause", "playStop", "playDirectly"})
SESSION_ACTIONS = frozenset({"create", "prepare", "destroy", "get_state", "get_list"}) | TRANSPORT_ACTIONS
AUDIBLE_DISCLAIMER = (
    "Console/API transport state is not audible acceptance. "
    "Official transport functions are allowed on commandLine and userInterface. "
    "A playing or stopped official getState is the API contract only; "
    "it does not mean sound was heard, and a stopped readback after play is not proof of audio output."
)


def _uint32(value: Any, *, label: str) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise WwiseApplyRefused(label + " must be an official uint32 transport id.", E_TRANSPORT_NOT_FOUND) from exc
    if number < 0:
        raise WwiseApplyRefused(label + " must be an official uint32 transport id.", E_TRANSPORT_NOT_FOUND, transport=number)
    return number


def admit_transport_control(service: Any, data: Mapping[str, Any]) -> dict[str, Any]:
    action = str(data.get("action") or "").strip()
    if action not in SESSION_ACTIONS:
        raise WwiseApplyRefused(
            "transport_control action must be an official transport action or create/prepare/destroy/get_state/get_list.",
            E_INVALID_ARGUMENT,
            action=action,
        )
    stop_all = data.get("stop_all") is True
    leave = data.get("leave_transport") is True
    admission: dict[str, Any] = {
        "action": action,
        "stop_all": stop_all,
        "leave_transport": leave,
        "scope": "session",
        "undo_scope": "none",
        "acceptance": "console_api",
        "heard_audio": False,
        "note": AUDIBLE_DISCLAIMER,
        "waapi": "ak.wwise.core.transport.executeAction" if action in TRANSPORT_ACTIONS else "ak.wwise.core.transport." + action.replace("get_state", "getState").replace("get_list", "getList"),
    }
    object_ref = str(data.get("object") or data.get("target") or "").strip()
    if object_ref:
        admission["object"] = resolve_existing(service, object_ref, label="transport object")
    transport = data.get("transport")
    if transport is not None and transport != "":
        admission["transport"] = _uint32(transport, label="transport")
    if action in {"create", "prepare"} and "object" not in admission:
        raise WwiseApplyRefused("create/prepare requires an official Wwise object.", E_TARGET_NOT_FOUND)
    if action in TRANSPORT_ACTIONS:
        if stop_all and action != "stop":
            raise WwiseApplyRefused("stop_all is only valid with official action stop.", E_INVALID_ARGUMENT)
        if not stop_all and "transport" not in admission and "object" not in admission:
            raise WwiseApplyRefused(
                "A transport id or object is required. Omitting transport officially stops every transport.",
                E_TRANSPORT_NOT_FOUND,
            )
    if action == "destroy" and "transport" not in admission:
        raise WwiseApplyRefused("destroy requires an official transport id.", E_TRANSPORT_NOT_FOUND)
    if action == "get_state" and "transport" not in admission:
        raise WwiseApplyRefused("get_state requires an official transport id.", E_TRANSPORT_NOT_FOUND)
    if data.get("game_object") is not None:
        admission["game_object"] = data.get("game_object")
    return admission



TRANSPORT_GET_POLL_TIMEOUT_SEC = 0.5
TRANSPORT_GET_POLL_STEP_SEC = 0.02
EXPECTED_TRANSPORT_STATE = {
    "play": "playing",
    "playDirectly": "playing",
    "stop": "stopped",
    "pause": "paused",
}


def _poll_transport_state(service: Any, transport_id: int, expected: str | None) -> dict[str, Any]:
    """Poll official transport getState after executeAction.

    Live Console play became playing immediately, but stop still read back
    playing on the first get. Official states are playing, stopped, and paused.
    """
    import time

    raw = service.call("ak.wwise.core.transport.getState", {"transport": transport_id}) or {}
    state = raw.get("state")
    attempts = 1
    if expected:
        deadline = time.monotonic() + TRANSPORT_GET_POLL_TIMEOUT_SEC
        while state != expected and time.monotonic() < deadline:
            time.sleep(TRANSPORT_GET_POLL_STEP_SEC)
            raw = service.call("ak.wwise.core.transport.getState", {"transport": transport_id}) or {}
            state = raw.get("state")
            attempts += 1
    return {"transport": transport_id, "state": state, "official": raw, "state_poll_attempts": attempts}

def _get_state(service: Any, transport_id: int) -> dict[str, Any]:
    try:
        raw = service.call("ak.wwise.core.transport.getState", {"transport": transport_id}) or {}
    except Exception as exc:
        return {"transport": transport_id, "state_error": str(exc)}
    return {"transport": transport_id, "state": raw.get("state"), "official": raw}


def _get_list(service: Any) -> list[dict[str, Any]]:
    raw = service.call("ak.wwise.core.transport.getList") or {}
    return [dict(item) for item in raw.get("list") or [] if isinstance(item, Mapping)]


def cleanup_transports(service: Any, transport_ids: list[int]) -> list[dict[str, Any]]:
    """Stop and destroy only the listed transports; never omit transport to stop all."""

    reports = []
    for transport_id in list(dict.fromkeys(int(item) for item in transport_ids)):
        report: dict[str, Any] = {"transport": transport_id}
        try:
            service.call("ak.wwise.core.transport.executeAction", {"action": "stop", "transport": transport_id})
            report["stopped"] = True
        except Exception as exc:
            report["stopped"] = False
            report["stop_error"] = str(exc)
        try:
            service.call("ak.wwise.core.transport.destroy", {"transport": transport_id})
            report["destroyed"] = True
        except Exception as exc:
            report["destroyed"] = False
            report["destroy_error"] = str(exc)
        reports.append(report)
    return reports


def apply_transport_control(service: Any, admission: Mapping[str, Any], *, created: list[int] | None = None) -> dict[str, Any]:
    action = str(admission.get("action") or "")
    created = created if created is not None else []
    details: dict[str, Any] = {
        "scope": "session",
        "undo_scope": "none",
        "acceptance": "console_api",
        "heard_audio": False,
        "note": AUDIBLE_DISCLAIMER,
        "action": action,
        "created_transports": [],
    }
    try:
        if action == "get_list":
            details["list"] = _get_list(service)
            details["waapi"] = "ak.wwise.core.transport.getList"
            return details
        if action == "prepare":
            service.call("ak.wwise.core.transport.prepare", {"object": admission["object"]["id"]})
            details["waapi"] = "ak.wwise.core.transport.prepare"
            details["object"] = admission.get("object")
            return details
        transport_id = admission.get("transport")
        if action == "create" or (action in TRANSPORT_ACTIONS and transport_id is None and not admission.get("stop_all")):
            args: dict[str, Any] = {"object": admission["object"]["id"]}
            if "game_object" in admission:
                args["gameObject"] = admission["game_object"]
            raw = service.call("ak.wwise.core.transport.create", args) or {}
            transport_id = raw.get("transport")
            if transport_id is None:
                raise WwiseApplyRefused("Official transport.create returned no transport id.", E_TRANSPORT_NOT_FOUND, official=raw)
            transport_id = _uint32(transport_id, label="transport")
            created.append(transport_id)
            details["created_transports"].append(transport_id)
            details["transport"] = transport_id
            details["waapi"] = "ak.wwise.core.transport.create"
            if action == "create":
                details.update(_get_state(service, transport_id))
                return details
        if action in TRANSPORT_ACTIONS:
            args = {"action": action}
            if admission.get("stop_all") and action == "stop":
                details["stop_all"] = True
                details["note"] = AUDIBLE_DISCLAIMER + " Official executeAction without transport stops every transport."
            else:
                if transport_id is None:
                    raise WwiseApplyRefused("A transport id is required for this action.", E_TRANSPORT_NOT_FOUND)
                args["transport"] = int(transport_id)
            service.call("ak.wwise.core.transport.executeAction", args)
            details["waapi"] = "ak.wwise.core.transport.executeAction"
            details["execute_args"] = {key: value for key, value in args.items()}
            if "transport" in args:
                expected = EXPECTED_TRANSPORT_STATE.get(action)
                details.update(_poll_transport_state(service, int(args["transport"]), expected))
            return details
        if action == "get_state":
            details.update(_get_state(service, int(admission["transport"])))
            details["waapi"] = "ak.wwise.core.transport.getState"
            return details
        if action == "destroy":
            transport_id = int(admission["transport"])
            try:
                service.call("ak.wwise.core.transport.executeAction", {"action": "stop", "transport": transport_id})
            except Exception as exc:
                details["stop_error"] = str(exc)
            service.call("ak.wwise.core.transport.destroy", {"transport": transport_id})
            details["transport"] = transport_id
            details["destroyed"] = True
            details["waapi"] = "ak.wwise.core.transport.destroy"
            if transport_id in created:
                created.remove(transport_id)
            return details
        raise WwiseApplyRefused("Unsupported transport action.", E_INVALID_ARGUMENT, action=action)
    except WwiseApplyRefused:
        raise
    except Exception as exc:
        details["official_error"] = str(exc)
        details["acceptance"] = "console_api"
        details["heard_audio"] = False
        raise
