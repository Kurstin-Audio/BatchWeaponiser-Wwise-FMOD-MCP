"""Fail-closed orchestration for the FMOD bridge lifecycle.

Installing the bridge is the first FMOD path that changes a
user-visible project folder. This module therefore treats install, upgrade and
uninstall as real writes: live identity and dirty-state checks, a Metadata
snapshot, a single-use token, late compare-and-swap checks, complete diffs and a
durable result even when a post-token step fails.
"""

from __future__ import annotations

import json
import hashlib
import threading
import time
from copy import deepcopy
from pathlib import Path
from typing import Any
from batchweaponiser.mcp.fmod_lease_completion import consume_registered_token, run_with_lease_report

from batchweaponiser.fmod.fmod_adapter import MAX_TOOL_VERSION, MIN_TOOL_VERSION
from batchweaponiser.fmod.fmod_core import (
    FmodBridgeMissing, FmodError, FmodEvalError, FmodProtocolError, timeout_for,
)
from batchweaponiser.fmod.fmod_bridge_runtime import BRIDGE_RUNTIME_READ_JS
from batchweaponiser.fmod.fmod_bridge_transfer import transfer_policy
from batchweaponiser.fmod.fmod_install import (
    BRIDGE_FILENAME,
    InstallError,
    append_install_log,
    backup_file,
    backups_dir,
    build_plan,
    build_clear_script,
    check_handshake,
    clear_loaded_bridge,
    drift_against_disk,
    load_bridge_source,
    paths_agree,
    reconcile_loaded_bridge,
    plan_id_for,
    read_bridge_source,
    read_install_log,
    remove_bridge_file,
    scan_scripts_dir,
    scripts_dir_for,
    sha256_of,
    state_for,
    write_bridge_file,
)
from batchweaponiser.fmod.fmod_state import (
    ProjectMutationBusy,
    ProjectMutationLease,
    StateError,
    TokenStore,
    canonical_plan_hash,
    diff_fingerprints,
    fingerprint_tree,
    snapshot_metadata,
)

STAGE = "install_bridge"
_BRIDGE_ACTION_LOCK = threading.RLock()


class BridgeActionRefused(RuntimeError):
    """A precondition failed before the confirmation token was consumed."""

    def __init__(self, message: str, **detail: Any) -> None:
        super().__init__(message)
        self.detail = detail


def _live_identity(
    adapter: Any,
    *,
    expected: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Read and validate the live project, including fail-closed dirty state."""
    info = adapter.check_connection()
    if info.connected is not True:
        raise BridgeActionRefused(
            "FMOD Studio is not reachable, so there is no project to change. "
            + (info.warnings[0] if info.warnings else ""),
            connected=False,
        )
    if not info.project_path:
        raise BridgeActionRefused(
            "This FMOD project has never been saved. Save it first: snapshots, "
            "identity binding and the install log all require a project path.",
            project_saved=False,
        )

    version_tuple = tuple(getattr(info, "version_tuple", ()) or ())
    if not version_tuple or not (MIN_TOOL_VERSION <= version_tuple < MAX_TOOL_VERSION):
        raise BridgeActionRefused(
            "FMOD Studio version is unknown or outside the supported range, so "
            "bridge writes are withheld.",
            version_tuple=list(version_tuple),
        )

    paths = dict(info.details.get("paths") or {})
    metadata_dir = str(paths.get("metadata_dir") or "")
    if not metadata_dir or not Path(metadata_dir).is_dir():
        raise BridgeActionRefused(
            "The live project's Metadata directory cannot be read, so a complete "
            "snapshot and change proof are impossible.",
            metadata_dir=metadata_dir,
        )

    dirty = adapter.is_dirty()
    if (type(dirty) is not dict or dirty.get("known") is not True
            or type(dirty.get("dirty")) is not bool):
        raise BridgeActionRefused(
            "The .unsaved/Metadata state is unknown; refusing to treat an error as clean.",
            dirty_state=dirty,
        )
    if dirty["dirty"]:
        raise BridgeActionRefused(
            "The project has unsaved Metadata edits. Save or discard them before "
            "changing the bridge.",
            dirty_state=dirty,
        )

    # ``is_dirty`` asks Studio to read .unsaved/Metadata and therefore has its
    # own socket round trip. Re-read identity immediately afterwards so a project
    # switch during that check cannot combine project A's identity with project
    # B's dirty state.
    confirmed = adapter.check_connection()
    confirmed_workspace = str(confirmed.details.get("workspace_id") or "")
    if (
        confirmed.connected is not True
        or not confirmed.project_path
        or not paths_agree(str(confirmed.project_path), str(info.project_path))
        or str(confirmed.project_key) != str(info.project_key)
        or confirmed_workspace != str(info.details.get("workspace_id") or "")
        or list(tuple(getattr(confirmed, "version_tuple", ()) or ()))
        != list(version_tuple)
    ):
        raise BridgeActionRefused(
            "FMOD changed identity while the dirty-state guard was being read. "
            "Refusing the mixed snapshot; preview again.",
            first_project=str(info.project_path),
            confirmed_project=str(confirmed.project_path or ""),
        )
    info = confirmed

    identity = {
        "project_file": str(info.project_path),
        "project_key": str(info.project_key),
        "workspace_id": str(info.details.get("workspace_id") or ""),
        "studio_version": str(info.tool_version),
        "version_tuple": list(version_tuple),
        "paths": paths,
        "dirty_state": dirty,
        "warnings": list(info.warnings),
    }
    if expected is not None:
        mismatches: list[str] = []
        if not paths_agree(identity["project_file"], expected["project_file"]):
            mismatches.append("project path")
        if identity["workspace_id"] != expected["workspace_id"]:
            mismatches.append("workspace id")
        if identity["project_key"] != expected["project_key"]:
            mismatches.append("project key")
        if identity["version_tuple"] != expected["version_tuple"]:
            mismatches.append("Studio version")
        if not paths_agree(
            str(identity["paths"].get("metadata_dir") or ""),
            str(expected["paths"].get("metadata_dir") or ""),
        ):
            mismatches.append("Metadata path")
        if mismatches:
            raise BridgeActionRefused(
                "FMOD switched projects during the bridge action (changed "
                + ", ".join(mismatches)
                + "). No further Studio call will be sent.",
                expected_identity=expected,
                live_identity=identity,
            )
    return identity


def _hello_status(adapter: Any, *, allow_observation: bool = False) -> dict[str, Any]:
    """Keep an explicit distinction between missing, loaded and broken."""
    try:
        return {"state": "loaded", "hello": adapter.bridge_hello(), "reason": ""}
    except FmodBridgeMissing as exc:
        return {"state": "missing", "hello": None, "reason": str(exc)}
    except FmodProtocolError as exc:
        return {"state": "protocol_error", "hello": None, "reason": str(exc)}
    except FmodEvalError as exc:
        status = {"state": "evaluation_error", "hello": None, "reason": str(exc)}
        reader = getattr(adapter, "inspect_bridge_runtime", None)
        if allow_observation and str(exc) == "Error: Operation not permitted." and callable(reader):
            try:
                observed = reader()
                if type(observed) is not dict or observed.get("observationOnly") is not True:
                    raise FmodProtocolError("Invalid bridge runtime observation.")
                return {**status, "state": "observed", "observation": observed}
            except Exception as read_error:
                status["observation_error"] = {"type": type(read_error).__name__, "message": str(read_error)}
        return status
    except FmodError as exc:
        return {"state": "connection_error", "hello": None, "reason": str(exc)}


def _refuse_if_session_open(status: dict[str, Any]) -> None:
    if status.get("state") == "missing":
        return
    hello = status.get("hello") or status.get("observation") or {}
    if (status.get("state") not in ("loaded", "observed") or type(hello.get("sessionOpen")) is not bool
            or (hello.get("sessionOpen") is False and hello.get("openPlanId") is not None)):
        raise BridgeActionRefused(
            "The bridge session state is unknown; refusing to replace or unload it. "
            + str(status.get("reason") or "Handshake did not report a boolean sessionOpen."),
            handshake_status=status,
        )
    if hello.get("sessionOpen"):
        raise BridgeActionRefused(
            "The loaded bridge has plan " + str(hello.get("openPlanId"))
            + " still open. Replacing it would strand objects that plan created. "
            "Close it with endPlan or abortPlan first.",
            open_plan_id=hello.get("openPlanId"),
        )


def _build_live_plan(
    *,
    action: str,
    scope: str,
    source: Any,
    identity: dict[str, Any],
    filename: str,
    loaded: dict[str, Any],
) -> dict[str, Any]:
    plan = build_plan(
        action=action,
        scope=scope,
        source=source,
        project_file=identity["project_file"],
        workspace_id=identity["workspace_id"],
        project_key=identity["project_key"],
        filename=filename,
        loaded_bridge=loaded,
    )
    plan["safety"] = {
        "dirty_state_required": True,
        "metadata_snapshot_required": True,
        "metadata_deep_hash_required": True,
        "identity_rechecks_required": True,
        "scope_scan": ["project", "user"],
    }
    plan["runtime_identity"] = {
        "studio_version": identity["studio_version"],
        "version_tuple": list(identity["version_tuple"]),
        "metadata_dir": str(identity["paths"].get("metadata_dir") or ""),
        "dirty_state": identity["dirty_state"],
    }
    plan["loaded_bridge_binding"] = loaded
    clear_script = build_clear_script({"project_file": identity["project_file"],
        "workspace_id": identity["workspace_id"], "loaded": loaded})
    plan["clear_script_sha256"] = hashlib.sha256(clear_script.encode("utf-8")).hexdigest()
    plan["runtime_read_script_sha256"] = hashlib.sha256(BRIDGE_RUNTIME_READ_JS.encode("utf-8")).hexdigest()
    if action != "uninstall":
        plan["source_transfer"] = transfer_policy()
    plan["plan_hash"] = canonical_plan_hash(plan)
    return plan


def _loaded_summary(status: dict[str, Any]) -> dict[str, Any]:
    hello = status.get("hello") or status.get("observation") or {}
    return {
        "state": status.get("state"),
        "reason": status.get("reason"),
        "handshake_available": status.get("state") == "loaded",
        "observation_available": status.get("state") == "observed",
        "observation_error": status.get("observation_error"),
        "loaded_version": hello.get("bridgeVersion"),
        "loaded_api_schema": hello.get("apiSchema"),
        "reported_source_file": hello.get("sourceFile"),
        "session_open": (
            hello["sessionOpen"] if type(hello.get("sessionOpen")) is bool else None
        ),
        "open_plan_id": hello.get("openPlanId"),
    }


def _runtime_guard(adapter, identity, *, expected=None, target_path=None):
    status = _hello_status(adapter, allow_observation=True)
    _refuse_if_session_open(status)
    if status["state"] == "observed":
        observed = status["observation"]
        bound = observed.get("runtimeIdentity") or {}
        for key in ("project_file", "workspace_id", "studio_version", "version_tuple"):
            actual = list(identity[key]) if key == "version_tuple" else identity[key]
            if bound.get(key) != actual:
                raise BridgeActionRefused("Observed bridge runtime belongs to a different or unknown live project.")
        if target_path is not None and (
            not observed.get("sourceFile") or not paths_agree(observed["sourceFile"], target_path)
        ):
            raise BridgeActionRefused("Observed legacy bridge source does not match the exact lifecycle target.")
    summary = _loaded_summary(status)
    if expected is not None and summary != expected:
        raise BridgeActionRefused("Loaded bridge/session changed since preview; no implicit rebinding.",
                                  expected_bridge=expected, observed_bridge=summary)
    return summary


def _fingerprints(plan: dict[str, Any], identity: dict[str, Any]) -> dict[str, Any]:
    metadata_dir = str((identity.get("paths") or {}).get("metadata_dir") or "")
    if not metadata_dir or not Path(metadata_dir).is_dir():
        raise BridgeActionRefused(
            "Metadata disappeared before verification; refusing to continue.",
            metadata_dir=metadata_dir,
        )
    return {
        "scripts": fingerprint_tree(plan["scripts_dir"], patterns=("**/*",), deep=True),
        "metadata": fingerprint_tree(metadata_dir, patterns=("**/*",), deep=True),
    }


def _verify_only_the_target_changed(
    before: dict[str, Any],
    after: dict[str, Any],
    plan: dict[str, Any],
) -> dict[str, Any]:
    report: dict[str, Any] = {"clean": True, "findings": []}
    expected = Path(plan["target_path"]).name
    scripts = diff_fingerprints(before["scripts"], after["scripts"])
    unexpected = [rel for rel in scripts["changed"] if rel != expected]
    report["scripts_diff"] = scripts
    report["scripts_unexpected"] = unexpected
    if unexpected:
        report["clean"] = False
        report["findings"].append(
            "Files other than " + expected + " changed in Scripts: "
            + ", ".join(unexpected)
        )

    metadata = diff_fingerprints(before["metadata"], after["metadata"])
    report["metadata_diff"] = metadata
    if not metadata["identical"]:
        report["clean"] = False
        report["findings"].append(
            str(len(metadata["changed"])) + " Metadata file(s) changed during "
            "the bridge action; no Metadata file is exempt."
        )
    return report


def run_bridge_action(
    adapter: Any,
    *,
    action: str,
    confirm_project_path: str,
    scope: str = "project",
    dry_run: bool = True,
    token: str | None = None,
    filename: str = BRIDGE_FILENAME,
) -> dict[str, Any]:
    with _BRIDGE_ACTION_LOCK:
        identity = _live_identity(adapter)
        live_path = identity["project_file"]
        if not confirm_project_path:
            raise BridgeActionRefused(
                "Pass confirm_project_path with the exact project path. FMOD "
                "currently has " + live_path + " open.",
                live_project_path=live_path,
            )
        if not paths_agree(confirm_project_path, live_path):
            raise BridgeActionRefused(
                "confirm_project_path does not name the project FMOD Studio has open. "
                "You said " + confirm_project_path + "; Studio has " + live_path + ".",
                confirmed=confirm_project_path,
                live_project_path=live_path,
            )

        source = read_bridge_source()
        try:
            state = state_for(identity["project_key"])
        except InstallError as exc:
            raise BridgeActionRefused(str(exc)) from exc
        state.record_project(
            workspace_id=identity["workspace_id"],
            project_file=live_path,
            project_name=Path(live_path).stem,
            studio_version=identity["studio_version"],
        )

        loaded = _runtime_guard(adapter, identity)
        plan = _build_live_plan(
            action=action,
            scope=scope,
            source=source,
            identity=identity,
            filename=filename,
            loaded=loaded,
        )
        plan_id = plan_id_for(plan)
        _runtime_guard(adapter, identity, expected=loaded, target_path=plan["target_path"])

        if dry_run:
            return _dry_run_report(
                state=state,
                plan=plan,
                plan_id=plan_id,
                identity=identity,
                loaded=loaded,
            )
        try:
            return run_with_lease_report(
                ProjectMutationLease(state, stage=STAGE),
                lambda outcome: _perform(
                    adapter=adapter,
                    state=state,
                    plan=plan,
                    plan_id=plan_id,
                    initial_identity=identity,
                    loaded=loaded,
                    source=source,
                    token=token,
                    outcome=outcome,
                ),
                lambda current, result: _persist_result(state, current, result),
            )
        except ProjectMutationBusy as exc:
            raise BridgeActionRefused(str(exc)) from exc


def _dry_run_report(
    *,
    state: Any,
    plan: dict[str, Any],
    plan_id: str,
    identity: dict[str, Any],
    loaded: dict[str, Any],
) -> dict[str, Any]:
    token_data: dict[str, Any] | None = None
    if plan["verdict"] == "ready":
        state.plan_dir(plan_id).mkdir(parents=True, exist_ok=True)
        (state.plan_dir(plan_id) / "install_plan.json").write_text(
            _pretty(plan), encoding="utf-8"
        )
        minted = TokenStore(state).mint(
            stage=STAGE,
            target="fmod",
            project_path=identity["project_file"],
            plan_id=plan_id,
            plan=plan,
            declared_targets=tuple(plan["writes"]) or tuple(plan["deletes"]),
            ack_touches_disk=True,
        )
        token_data = {
            "token": minted.token_id,
            "stage": minted.stage,
            "expires_at": minted.expires_at,
            "plan_hash": minted.plan_hash,
        }
    return {
        "ok": True,
        "dry_run": True,
        "plan": plan,
        "plan_id": plan_id,
        "loaded_bridge": loaded,
        "confirmation": token_data,
        "will_verify_metadata_unchanged": token_data is not None,
        "will_snapshot_metadata": token_data is not None,
        "recent_installs": read_install_log(state, limit=10),
        "next_step": (
            "Review plan.writes, plan.deletes, both scope scans and the project "
            "identity; then call again with dry_run=False and the token."
            if token_data
            else "Bridge is up to date. No write or reload needed."
            if plan["action"] == "upgrade" and plan["verdict"] == "already_installed"
            else "Nothing to do or the plan was refused; inspect verdict and refusals."
        ),
    }


def _is_unreachable_identity_error(exc: Exception) -> bool:
    detail = getattr(exc, "detail", None)
    if type(detail) is dict and detail.get("connected") is False:
        return True
    text = str(exc).lower()
    return "not reachable" in text or "deadline" in text or "busy, mid-build" in text


def timeout_after_source_commit(load: dict[str, Any] | None) -> float | None:
    """Wait budget after a delivered official commit with no receipt.

    begin/append already completed. Official eval of the assembled source may
    still be running, so this uses the commit deadline rather than reconcile.
    """
    if (load or {}).get("commit_request_delivered") is True:
        return timeout_for("commit")
    return None


def wait_for_reachable_studio(adapter, *, expected=None, timeout=None, interval=0.25) -> dict[str, Any]:
    """Close a stale socket and wait for a fresh identity read. Never replays a transfer."""
    closer = getattr(getattr(adapter, "client", None), "close", None)
    closed = False
    if callable(closer):
        closer()
        closed = True
    timeout = timeout_for("reconcile") if timeout is None else timeout
    started = time.monotonic()
    attempts: list[dict[str, Any]] = []
    while True:
        try:
            identity = _live_identity(adapter, expected=expected)
            attempts.append({"reachable": True})
            return {
                "reachable": True,
                "stale_socket_closed": closed,
                "identity": {
                    "project_file": identity.get("project_file"),
                    "workspace_id": identity.get("workspace_id"),
                    "studio_version": identity.get("studio_version"),
                },
                "attempts": attempts,
                "elapsed_ms": round((time.monotonic() - started) * 1000, 1),
                "transfer_replayed": False,
            }
        except BridgeActionRefused as exc:
            row = {"reachable": False, "message": str(exc)}
            attempts.append(row)
            if not _is_unreachable_identity_error(exc):
                return {
                    "reachable": False,
                    "stale_socket_closed": closed,
                    "identity_error": {"type": type(exc).__name__, "message": str(exc),
                                       "detail": deepcopy(getattr(exc, "detail", None))},
                    "attempts": attempts,
                    "elapsed_ms": round((time.monotonic() - started) * 1000, 1),
                    "transfer_replayed": False,
                    "stop_reason": "identity",
                }
            if time.monotonic() - started >= timeout:
                return {
                    "reachable": False,
                    "stale_socket_closed": closed,
                    "attempts": attempts,
                    "elapsed_ms": round((time.monotonic() - started) * 1000, 1),
                    "transfer_replayed": False,
                    "stop_reason": "timeout",
                }
            time.sleep(interval)


def _perform(
    *,
    adapter: Any,
    state: Any,
    plan: dict[str, Any],
    plan_id: str,
    initial_identity: dict[str, Any],
    loaded: dict[str, Any],
    source: Any,
    token: str | None,
    outcome: dict[str, Any],
) -> dict[str, Any]:
    action = plan["action"]
    if plan["verdict"] != "ready":
        raise BridgeActionRefused(
            "This " + action + " cannot proceed: "
            + ("; ".join(plan["refusals"]) if plan["refusals"] else plan["verdict"]),
            verdict=plan["verdict"],
            refusals=plan["refusals"],
        )
    if not token:
        raise BridgeActionRefused(
            "A confirmation token is required. Preview first and review the plan."
        )

    store = TokenStore(state)
    try:
        recorded = store.read(token)
    except StateError as exc:
        raise BridgeActionRefused(str(exc)) from exc
    if recorded.stage != STAGE or recorded.target != "fmod":
        raise BridgeActionRefused(
            "This confirmation token belongs to a different target or stage."
        )
    if recorded.consumed_at is not None:
        raise BridgeActionRefused(
            "Confirmation token was already spent at "
            + str(recorded.consumed_at)
            + "."
        )
    if time.time() >= recorded.expires_at:
        raise BridgeActionRefused(
            "Confirmation token expired; preview again to mint a new one."
        )
    if (
        recorded.project_key != initial_identity["project_key"]
        or not paths_agree(recorded.project_path, initial_identity["project_file"])
    ):
        raise BridgeActionRefused(
            "This confirmation token belongs to a different FMOD project."
        )
    if canonical_plan_hash(plan) != recorded.plan_hash:
        stored = _read_stored_plan(state, recorded.plan_id)
        drift = drift_against_disk(stored) if stored else []
        raise BridgeActionRefused(
            "The Scripts scopes or loaded bridge runtime are not in the state this token was minted for. "
            "Preview again." + (" Changes: " + "; ".join(drift) if drift else ""),
            drift=drift,
        )

    identity = _live_identity(adapter, expected=initial_identity)
    before = _fingerprints(plan, identity)
    snapshot_dir = state.plan_dir(plan_id) / ("metadata_before_" + token)
    try:
        snapshot = snapshot_metadata(identity["paths"]["metadata_dir"], snapshot_dir)
    except StateError as exc:
        raise BridgeActionRefused(str(exc)) from exc
    snapshot_fingerprint = fingerprint_tree(
        snapshot_dir, patterns=("**/*",), deep=True
    )
    snapshot_verification = diff_fingerprints(
        before["metadata"], snapshot_fingerprint
    )
    snapshot["fingerprint"] = snapshot_fingerprint
    snapshot["verification"] = snapshot_verification
    if not snapshot_verification["identical"]:
        raise BridgeActionRefused(
            "The Metadata safety snapshot does not match its source; no token "
            "was consumed and no bridge file was changed.",
            snapshot_drift=snapshot_verification,
        )
    after_snapshot = _fingerprints(plan, identity)
    snapshot_drift = diff_fingerprints(before["metadata"], after_snapshot["metadata"])
    if not snapshot_drift["identical"]:
        raise BridgeActionRefused(
            "Metadata changed while its safety snapshot was being taken; no token "
            "was consumed and no bridge file was changed.",
            metadata_drift=snapshot_drift,
        )
    before = after_snapshot

    current_plan = _build_live_plan(
        action=action,
        scope=plan["scope"],
        source=source,
        identity=identity,
        filename=plan["filename"],
        loaded=_runtime_guard(adapter, identity, expected=loaded, target_path=plan["target_path"]),
    )
    if canonical_plan_hash(current_plan) != recorded.plan_hash:
        raise BridgeActionRefused(
            "A Scripts scope changed after preview; the token remains unspent. "
            "Run the dry run again.",
            drift=drift_against_disk(plan),
        )
    identity = _live_identity(adapter, expected=initial_identity)
    result: dict[str, Any] = {
        "ok": False,
        "dry_run": False,
        "action": action,
        "token": token,
        "plan_id": plan_id,
        "phase": "before_token_spend",
        "snapshot": snapshot,
        "backup": None,
        "write": None,
        "delete": None,
        "clear": None,
        "load": None,
        "handshake": None,
        "change_report": None,
        "error": None,
        "writes_may_have_applied": False,
        "state_uncertain": False,
        "loaded_bridge_before": loaded,
        "live_identity_after": None,
        "remaining_bridge_copies": list(
            current_plan["collisions"].get("cross_scope_bridge_copies") or []
        ),
    }
    outcome.update(plan=current_plan, result=result)
    spent = consume_registered_token(store, recorded, result, stage=STAGE,
                                     plan=current_plan, project_path=identity["project_file"])
    caught: Exception | None = None
    try:
        result["phase"] = "post_token_guard"
        identity = _live_identity(adapter, expected=initial_identity)
        _runtime_guard(adapter, identity, expected=loaded, target_path=current_plan["target_path"])
        if current_plan["target_exists"]:
            result["phase"] = "backup"
            result["backup"] = backup_file(
                current_plan["target_path"], backups_dir(state), label=action
            )
            if not result["backup"].get("backed_up") or (
                result["backup"].get("sha256") != current_plan["target_sha256"]
            ):
                raise InstallError("The bridge backup does not match the planned target.")

        identity = _live_identity(adapter, expected=initial_identity)
        _runtime_guard(adapter, identity, expected=loaded, target_path=current_plan["target_path"])
        result["phase"] = "filesystem_mutation"
        result["writes_may_have_applied"] = True
        if action == "uninstall":
            result["delete"] = remove_bridge_file(current_plan)
        else:
            result["write"] = write_bridge_file(current_plan, source)

        identity = _live_identity(adapter, expected=initial_identity)
        _runtime_guard(adapter, identity, expected=loaded, target_path=current_plan["target_path"])
        result["phase"] = "studio_reload"
        result["clear"] = _clear(adapter, identity=identity, loaded=loaded)
        if result["clear"].get("cleared") is not True or result["clear"].get("aliasCleared") is not True:
            raise InstallError("Bridge clear refused or was not confirmed; no replacement source will be sent.")
        if action != "uninstall":
            result["load"] = load_bridge_source(
                adapter.client, source, identity=initial_identity,
                verify_safety=lambda: _live_identity(adapter, expected=initial_identity),
                expected_policy=current_plan["source_transfer"],
            )
            if result["load"].get("state_uncertain") is not False:
                result["state_uncertain"] = True

        load = result.get("load") or {}
        # Official reload/eval can block the current TCP socket. Close it and
        # wait for a fresh identity read before handshake/postcondition.
        # This wait never replays the transfer and never paints a late hello
        # as a successful spend. A delivered commit without a receipt may still
        # be evaluating; use the commit budget, not the short reconcile window.
        result["phase"] = "reconnect_wait"
        reconnect_timeout = timeout_after_source_commit(load)
        result["reconnect"] = wait_for_reachable_studio(
            adapter, expected=initial_identity, timeout=reconnect_timeout,
        )
        result["phase"] = "handshake"
        if action == "uninstall":
            result["handshake"] = _verify_gone(adapter)
        else:
            result["handshake"] = _verify_installed(adapter, current_plan, source)
            if (result["handshake"] or {}).get("ok") is not True and not (result.get("reconnect") or {}).get("reachable"):
                result["reconnect"] = wait_for_reachable_studio(
                    adapter, expected=initial_identity, timeout=reconnect_timeout,
                )
                if (result["reconnect"] or {}).get("reachable"):
                    result["handshake"] = _verify_installed(adapter, current_plan, source)
            result["reconcile"] = reconcile_loaded_bridge(
                adapter,
                source,
                expected_identity=initial_identity,
                expected_nonce=load.get("nonce"),
                expected_path=current_plan["target_path"],
            )
        result["phase"] = "postcondition"
        try:
            result["live_identity_after"] = _live_identity(
                adapter, expected=initial_identity
            )
        except BridgeActionRefused as exc:
            if _is_unreachable_identity_error(exc):
                result["reconnect_postcondition"] = wait_for_reachable_studio(
                    adapter, expected=initial_identity, timeout=reconnect_timeout,
                )
                if (result["reconnect_postcondition"] or {}).get("reachable"):
                    result["live_identity_after"] = _live_identity(
                        adapter, expected=initial_identity
                    )
                else:
                    raise
            else:
                raise
    except Exception as exc:
        caught = exc
        result["error"] = {"type": type(exc).__name__, "message": str(exc), "phase": result["phase"],
                           "detail": deepcopy(getattr(exc, "detail", None))}
    finally:
        result["phase"] = "final_verification"
        try:
            after = _fingerprints(current_plan, initial_identity)
            result["change_report"] = _verify_only_the_target_changed(
                before, after, current_plan
            )
        except Exception as exc:
            result["state_uncertain"] = True
            result["verification_error"] = {
                "type": type(exc).__name__,
                "message": str(exc),
            }
        if caught is not None and result["writes_may_have_applied"]:
            result["state_uncertain"] = True
        if result.get("change_report") and not result["change_report"].get("clean"):
            result["state_uncertain"] = True

        result["ok"] = bool(
            caught is None
            and not result["state_uncertain"]
            and (action == "uninstall" or (result.get("load") or {}).get("loaded") is True)
            and result.get("change_report")
            and result["change_report"].get("clean")
            and (result.get("handshake") or {}).get("ok")
        )
        result["phase"] = "complete" if result["ok"] else "failed"
    return result


def _persist_result(state: Any, current_plan: dict[str, Any], result: dict[str, Any]) -> None:
    action, plan_id, token = result['action'], result['plan_id'], result['token']
    record = {
        "action": action,
        "scope": current_plan["scope"],
        "target_path": current_plan["target_path"],
        "filename": current_plan["filename"],
        "source_sha256": current_plan["source_sha256"],
        "source_version": current_plan["source_version"],
        "previous_sha256": current_plan["target_sha256"] or None,
        "token": token,
        "plan_id": plan_id,
        "plan_hash": canonical_plan_hash(current_plan),
        "project_file": current_plan["project"]["project_file"],
        "ok": result["ok"],
        "phase": result["phase"],
        "writes_may_have_applied": result["writes_may_have_applied"],
        "state_uncertain": result["state_uncertain"],
        "error": result.get("error"),
        "completion_error": result.get("completion_error"),
        "backup_path": (result.get("backup") or {}).get("path"),
    }
    audit_errors: list[str] = list(result.get('audit_errors') or [])
    try:
        result["install_log"] = append_install_log(state, record).as_posix()
    except Exception as exc:
        audit_errors.append("install log: " + str(exc))
    if audit_errors:
        result["audit_errors"] = list(audit_errors)
        result["ok"] = False
        result["state_uncertain"] = True
    try:
        result["report_path"] = (state.plan_dir(plan_id) / (action + '_' + token + '_report.json')).as_posix()
        _write_report(state, plan_id, action, token, {"plan": current_plan, "result": result})
    except Exception as exc:
        audit_errors.append("result report: " + str(exc))
    if audit_errors:
        result["audit_errors"] = list(audit_errors)
        result["ok"] = False
        result["state_uncertain"] = True


def _clear(adapter: Any, *, identity, loaded) -> dict[str, Any]:
    try:
        return clear_loaded_bridge(adapter.client, expected={"project_file": identity["project_file"],
            "workspace_id": identity["workspace_id"], "loaded": loaded})
    except FmodError as exc:
        return {"cleared": False, "error": str(exc)}


def _verify_installed(adapter: Any, plan: dict[str, Any], source: Any) -> dict[str, Any]:
    target = Path(plan["target_path"])
    disk = sha256_of(target) if target.is_file() else ""
    status = _hello_status(adapter)
    if status["state"] != "loaded":
        return {
            "ok": False,
            "state": status["state"],
            "reason": status["reason"],
            "disk_sha256": disk,
            "file_matches_source": disk == source.sha256,
            "problems": ["The bridge did not provide a valid handshake."],
            "remediation": (
                "The file matches the packaged source; reopen the project to load it."
                if disk == source.sha256
                else "Preview again because the installed file is not the packaged source."
            ),
        }
    return check_handshake(
        status["hello"],
        source,
        expected_path=plan["target_path"],
        disk_sha256=disk,
    )


def _verify_gone(adapter: Any) -> dict[str, Any]:
    status = _hello_status(adapter)
    if status["state"] == "missing":
        return {"ok": True, "loaded": False, "state": "missing", "problems": []}
    if status["state"] != "loaded":
        return {
            "ok": False,
            "loaded": None,
            "state": status["state"],
            "problems": [
                "The bridge could not be proven absent: " + str(status["reason"])
            ],
        }
    hello = status["hello"] or {}
    return {
        "ok": False,
        "loaded": True,
        "state": "loaded",
        "loaded_version": hello.get("bridgeVersion"),
        "reported_source_file": hello.get("sourceFile"),
        "problems": [
            "A bridge is still answering after uninstall"
            + (
                ", from " + str(hello.get("sourceFile"))
                if hello.get("sourceFile")
                else ""
            )
            + "."
        ],
    }


def inspect_bridge_status(adapter: Any) -> dict[str, Any]:
    """Read both install scopes and the live handshake without changing state."""
    source = read_bridge_source()
    info = adapter.check_connection()
    if not info.connected:
        raise BridgeActionRefused(
            "FMOD Studio is not reachable. " + (info.warnings[0] if info.warnings else "")
        )
    project_file = str(info.project_path or "")
    status = _hello_status(adapter, allow_observation=True)
    copy_rows: list[dict[str, Any]] = []
    problems: list[str] = []
    managed_paths: list[str] = []
    bridge_script_count = 0

    for scope in ("project", "user"):
        try:
            directory = scripts_dir_for(scope, project_file)
            target = directory / BRIDGE_FILENAME
            scripts = scan_scripts_dir(directory)
            strays = [
                item.name
                for item in scripts
                if item.name.casefold() != BRIDGE_FILENAME.casefold()
                and item.mentions_bridge_global
            ]
            present = target.is_file()
            disk_sha = sha256_of(target) if present else ""
            if present:
                managed_paths.append(target.as_posix())
                bridge_script_count += 1
            bridge_script_count += len(strays)
            row = {
                "scope": scope,
                "scripts_dir": directory.as_posix(),
                "target_path": target.as_posix(),
                "file_present": present,
                "sha256": disk_sha,
                "matches_source": bool(disk_sha) and disk_sha == source.sha256,
                "stray_bridge_copies": strays,
                "error": "",
            }
            copy_rows.append(row)
            if present and disk_sha != source.sha256:
                problems.append(scope + " bridge file does not match the packaged source.")
            if strays:
                problems.append(scope + " scope contains stray bridge copies: " + ", ".join(strays))
        except InstallError as exc:
            copy_rows.append(
                {
                    "scope": scope,
                    "scripts_dir": "",
                    "target_path": "",
                    "file_present": False,
                    "sha256": "",
                    "matches_source": False,
                    "stray_bridge_copies": [],
                    "error": str(exc),
                }
            )
            problems.append(scope + " scope could not be inspected: " + str(exc))

    installed = bool(managed_paths)
    loaded = status["state"] in ("loaded", "observed")
    hello = status.get("hello") or {}
    handshake_ok = False
    if status["state"] == "loaded":
        expected = managed_paths[0] if len(managed_paths) == 1 else ""
        disk = sha256_of(Path(expected)) if expected else ""
        handshake = check_handshake(
            hello,
            source,
            expected_path=expected,
            disk_sha256=disk,
        )
        handshake_ok = bool(handshake["ok"])
        problems.extend(handshake["problems"])
    else:
        handshake = {
            "ok": False,
            "state": status["state"],
            "reason": status["reason"],
            "problems": ["Live bridge handshake failed (" + str(status["state"]) + "): " + str(status["reason"])],
        }
        if status["state"] != "missing":
            problems.extend(handshake["problems"])

    if loaded and not installed:
        problems.append("A bridge is loaded, but no managed bridge file exists on disk.")
    if bridge_script_count > 1:
        problems.append("More than one bridge script exists across project/user scopes.")
    if installed and not loaded and status["state"] == "missing":
        # Otherwise this state reports ready False with an empty problems list,
        # which tells an operator that something is wrong and nothing about what.
        # It is the normal state right after an uninstall of a second copy, or
        # before a project has been reopened.
        problems.append(
            "The bridge file is installed but nothing is loaded in this Studio "
            "session. Reopen the project, or run upgrade_fmod_bridge to load it "
            "over the socket."
        )
    if not installed and not loaded:
        problems.append(
            "No bridge is installed in either scope, so FMOD writes are unavailable. "
            "Run install_fmod_bridge."
        )
    ready = bool(
        loaded
        and installed
        and len(managed_paths) == 1
        and bridge_script_count == 1
        and handshake_ok
        and not problems
    )
    return {
        "ok": True,
        "installed": installed,
        "loaded": loaded,
        "ready": ready,
        "copies": copy_rows,
        "active": _loaded_summary(status),
        "handshake": handshake,
        "packaged_version": source.version,
        "packaged_api_schema": source.api_schema,
        "packaged_sha256": source.sha256,
        "problems": problems,
        "remediation": (
            None
            if ready
            else "Keep exactly one current bridge file, then install or upgrade it "
            "through the token-gated tool."
        ),
    }


def _read_stored_plan(state: Any, plan_id: str) -> dict[str, Any] | None:
    path = state.plan_dir(plan_id) / "install_plan.json"
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write_report(
    state: Any,
    plan_id: str,
    action: str,
    token: str,
    payload: dict[str, Any],
) -> Path:
    directory = state.plan_dir(plan_id)
    directory.mkdir(parents=True, exist_ok=True)
    unique = directory / (action + "_" + token + "_report.json")
    unique.write_text(_pretty(payload), encoding="utf-8")
    (directory / (action + "_report.json")).write_text(
        _pretty(payload), encoding="utf-8"
    )
    return unique


def _pretty(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)
