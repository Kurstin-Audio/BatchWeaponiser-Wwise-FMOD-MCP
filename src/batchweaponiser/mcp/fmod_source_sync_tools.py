"""Public MCP entry points for prepared FMOD source-sync execute/recovery.

These tools expose the existing Token/lease coordinator and independent restore
lifecycle. They do not accept host callables, native qualification switches,
arbitrary JavaScript, or arbitrary disk roots. The filesystem stage can be
previewed and spent after acknowledgements; import, refresh, Save, Build,
authoring and native/runtime qualification stay closed and are reported false.
"""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import re
from typing import Any

from batchweaponiser.fmod.fmod_interrupted_sync_recovery import INTERRUPTED_SETTLED_PREFIX
from batchweaponiser.fmod.fmod_source_sync import _root
from batchweaponiser.fmod.fmod_source_sync_backup import (
    SyncBackupError,
    prepare_sync_backup,
    verify_sync_backup,
)
from batchweaponiser.fmod.fmod_source_sync_guard import SyncGuardError, prepare_sync_guard
from batchweaponiser.fmod.fmod_state import ProjectState, state_root
from batchweaponiser.fmod.fmod_sync_recovery_guard import prepare_sync_recovery_guard
from batchweaponiser.mcp.fmod_sync_lifecycle import SyncLifecycleError, run_prepared_source_sync
from batchweaponiser.mcp.fmod_sync_recovery_lifecycle import (
    SyncRecoveryLifecycleError,
    run_prepared_sync_recovery,
)

SOURCE_SYNC_STATE_NAME = "source-sync-state"
_BUNDLE_NAME = re.compile(r"sync-backup-[0-9a-f]{48}$")
_RECOVERY_KINDS = frozenset({
    "completed_batch",
    "failed_settled_prefix",
    INTERRUPTED_SETTLED_PREFIX,
})
# Qualification for full Studio sync Go (import/refresh/native) stays closed.
# Public tools may still dispatch the reviewed filesystem copy/restore stage.
_CLOSED_FLAGS = {
    "public_apply_supported": False,
    "external_runtime_qualified": False,
    "native_effects_qualified": False,
    "authoring_authorized": False,
    "import_refresh_qualified": False,
}
_PUBLIC_SURFACE = "filesystem_only"
_HASH = re.compile(r"[0-9a-f]{64}$")


class PublicSourceSyncRefused(ValueError):
    def __init__(self, message, details=None):
        super().__init__(message)
        self.details = deepcopy(details) if isinstance(details, dict) else {}


def _require_bool(value, name):
    if type(value) is not bool:
        raise ValueError(name + " must be a boolean")
    return value


def _require_text(value, name):
    if type(value) is not str or not value:
        raise ValueError(name + " must be a non-empty string")
    return value


def _require_scope(value, name):
    if type(value) is not dict:
        raise ValueError(name + " must be an object")
    return value


def _live_identity(adapter, confirm_project_path):
    info = adapter.check_connection()
    path = _require_text(confirm_project_path, "confirm_project_path")
    if info.project_path != path:
        raise ValueError("confirm_project_path must exactly equal the reviewed live project")
    return info


def _require_hash(value, name):
    if type(value) is not str or _HASH.fullmatch(value) is None:
        raise ValueError("exact lowercase " + name + " is required")
    return value


def _existing_real_ancestor(path):
    cursor = path
    while True:
        if cursor.exists():
            return _root(str(cursor))
        if cursor.parent == cursor:
            raise ValueError("source-sync state has no existing ancestor")
        cursor = cursor.parent


def _state_parent(project_key, *, create):
    """Return the tool-owned bundle parent only after refusing aliased roots.

    Existing ancestors are verified with `_root` before any mkdir, so a
    junction or symlink in the state tree cannot receive writes first and be
    rejected afterwards.
    """
    state = ProjectState.for_key(project_key)
    raw_root = state_root()
    if not raw_root.is_absolute() or ".." in raw_root.parts or raw_root == Path(raw_root.anchor):
        raise ValueError("tool state root must be an absolute, non-root directory")
    parent = state.root / SOURCE_SYNC_STATE_NAME
    if parent.exists():
        return _root(str(parent))
    if not create:
        raise ValueError("source-sync directory must be a tool-owned prepared bundle")
    ancestor = _existing_real_ancestor(parent)
    state.ensure()
    parent.mkdir(parents=True, exist_ok=True)
    resolved = _root(str(parent))
    if ancestor not in resolved.parents:
        raise ValueError("source-sync state resolved outside its verified ancestor")
    return resolved


def _owned_bundle(adapter, directory, confirm_project_path, journal_sha256=None):
    info = _live_identity(adapter, confirm_project_path)
    root = _root(_require_text(directory, "directory"))
    parent = _state_parent(info.project_key, create=False)
    if root.parent != parent or _BUNDLE_NAME.fullmatch(root.name) is None:
        raise ValueError("source-sync directory must be a tool-owned prepared bundle")
    if journal_sha256 is not None:
        bundle = verify_sync_backup(str(root), _require_hash(journal_sha256, "journal_sha256"))
        identity = bundle["journal"]["preview"]["project_identity"]
        if (identity.get("project_path") != info.project_path
                or identity.get("project_key") != info.project_key):
            raise ValueError("prepared bundle identity differs from the reviewed live project")
    return root, info


def _closed(payload):
    data = deepcopy(payload)
    data.update(_CLOSED_FLAGS)
    data["public_source_sync_surface"] = _PUBLIC_SURFACE
    return data


def _request(source_root, asset_subdir, consumer_authorization_scope, max_entries, max_bytes):
    if type(asset_subdir) is not str:
        raise ValueError("asset_subdir must be a string")
    request = {
        "source_root": _require_text(source_root, "source_root"),
        "asset_subdir": asset_subdir,
        "inspect_consumers": True,
        "inspect_event_dependencies": True,
        "inspect_reference_graph": True,
        "inspect_audio_tables": True,
        "inspect_audio_files": True,
        "consumer_authorization_scope": _require_scope(
            consumer_authorization_scope, "consumer_authorization_scope"),
    }
    if max_entries is not None:
        if type(max_entries) is not int:
            raise ValueError("max_entries must be an integer")
        request["max_entries"] = max_entries
    if max_bytes is not None:
        if type(max_bytes) is not int:
            raise ValueError("max_bytes must be an integer")
        request["max_bytes"] = max_bytes
    return request


def prepare_public_source_sync(adapter, *, source_root, asset_subdir, confirm_project_path,
                               authorization_scope, consumer_authorization_scope,
                               max_entries=None, max_bytes=None):
    """Allocate a tool-owned backup/guard bundle. Does not write the project tree."""
    info = _live_identity(adapter, confirm_project_path)
    request = _request(source_root, asset_subdir, consumer_authorization_scope, max_entries, max_bytes)
    parent = _state_parent(info.project_key, create=True)
    prepared = prepare_sync_backup(adapter, request, _require_scope(authorization_scope, "authorization_scope"),
                                   str(parent))
    guarded = prepare_sync_guard(adapter, prepared["directory"], prepared["journal_sha256"])
    return _closed({
        "ok": True,
        "phase": "prepared",
        "directory": prepared["directory"],
        "journal_sha256": prepared["journal_sha256"],
        "guard_sha256": guarded["guard_sha256"],
        "confirm_project_path": info.project_path,
        "preview": prepared["preview"],
        "project_writes_performed": False,
        "token_issued": False,
        "executable": False,
    })


def apply_public_source_sync(adapter, *, directory, journal_sha256, guard_sha256,
                             confirm_project_path, dry_run=True, ack_no_transaction=False,
                             ack_touches_disk=False, token=None):
    """Preview or spend the prepared filesystem batch through the existing lifecycle."""
    root, _info = _owned_bundle(adapter, directory, confirm_project_path, journal_sha256)
    _require_hash(guard_sha256, "guard_sha256")
    # Never pass a host evidence reader or qualification switch; the lifecycle
    # uses its fixed PreparedSyncStudioReader.
    report = run_prepared_source_sync(
        adapter,
        directory=str(root),
        journal_sha256=journal_sha256,
        guard_sha256=guard_sha256,
        confirm_project_path=confirm_project_path,
        dry_run=_require_bool(dry_run, "dry_run"),
        ack_no_transaction=_require_bool(ack_no_transaction, "ack_no_transaction"),
        ack_touches_disk=_require_bool(ack_touches_disk, "ack_touches_disk"),
        token=token,
    )
    return _closed(report)


def prepare_public_source_sync_recovery(adapter, *, directory, journal_sha256, batch_report_sha256,
                                        recovery_kind, forward_guard_sha256, confirm_project_path):
    """Inspect an explicit recovery kind and persist an independent restore guard."""
    root, _info = _owned_bundle(adapter, directory, confirm_project_path, journal_sha256)
    _require_hash(batch_report_sha256, "batch_report_sha256")
    _require_hash(forward_guard_sha256, "forward_guard_sha256")
    if recovery_kind not in _RECOVERY_KINDS:
        raise ValueError("an explicit supported recovery_kind is mandatory")
    prepared = prepare_sync_recovery_guard(
        adapter, str(root), journal_sha256, batch_report_sha256,
        recovery_kind=recovery_kind, forward_guard_sha256=forward_guard_sha256)
    return _closed({
        "ok": True,
        "phase": "prepared",
        "directory": str(root),
        "journal_sha256": journal_sha256,
        "batch_report_sha256": batch_report_sha256,
        "recovery_kind": recovery_kind,
        "forward_guard_sha256": forward_guard_sha256,
        "recovery_guard_id": prepared["recovery_guard_id"],
        "recovery_guard_sha256": prepared["guard_sha256"],
        "confirm_project_path": confirm_project_path,
        "assessment": prepared["assessment"],
        "project_writes_performed": False,
        "token_issued": False,
    })


def apply_public_source_sync_recovery(adapter, *, directory, recovery_guard_id, recovery_guard_sha256,
                                      confirm_project_path, consumer_authorization_scope,
                                      dry_run=True, ack_no_transaction=False, ack_touches_disk=False,
                                      token=None):
    """Preview or spend an independently minted restore Token through the existing lifecycle."""
    root, _info = _owned_bundle(adapter, directory, confirm_project_path)
    _require_hash(recovery_guard_sha256, "recovery_guard_sha256")
    # Never pass a host evidence reader or qualification switch; the lifecycle
    # uses its fixed PreparedSyncRecoveryStudioReader once the consumer scope is supplied.
    report = run_prepared_sync_recovery(
        adapter,
        directory=str(root),
        recovery_guard_id=recovery_guard_id,
        recovery_guard_sha256=recovery_guard_sha256,
        confirm_project_path=confirm_project_path,
        consumer_authorization_scope=_require_scope(
            consumer_authorization_scope, "consumer_authorization_scope"),
        dry_run=_require_bool(dry_run, "dry_run"),
        ack_no_transaction=_require_bool(ack_no_transaction, "ack_no_transaction"),
        ack_touches_disk=_require_bool(ack_touches_disk, "ack_touches_disk"),
        token=token,
    )
    return _closed(report)


def _failure_error(exc):
    return {"type": type(exc).__name__, "message": str(exc)}


def public_source_sync_failure(exc, *, dry_run, stage):
    details = deepcopy(getattr(exc, "details", None))
    if isinstance(details, dict):
        details = _closed(details) if "ok" in details or "phase" in details else {
            **details, **_CLOSED_FLAGS, "public_source_sync_surface": _PUBLIC_SURFACE}
    if isinstance(exc, (SyncLifecycleError, SyncRecoveryLifecycleError)) and isinstance(details, dict):
        report = _closed(details)
        report["ok"] = False
        if type(report.get("error")) is not dict:
            report["error"] = {**_failure_error(exc), "details": None}
        return report
    payload = {"ok": False, "error": str(exc), "phase": "public_" + stage,
               **_CLOSED_FLAGS, "public_source_sync_surface": _PUBLIC_SURFACE}
    if isinstance(details, dict):
        payload["details"] = details
    if isinstance(exc, (PublicSourceSyncRefused, SyncBackupError, SyncGuardError, ValueError)):
        return payload
    uncertain = dry_run is not True or (isinstance(details, dict) and bool(
        details.get("state_uncertain") or details.get("writes_may_have_applied")))
    payload.update(state_uncertain=uncertain, writes_may_have_applied=uncertain, retry_safe=False,
                   phase="public_" + stage + "_unclassified_failure")
    return payload
