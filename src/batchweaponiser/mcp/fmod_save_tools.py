"""Token-gated FMOD project Save pipeline.

Save is a separate human decision from Apply and Build. A preview binds the
exact live project plus the complete persisted and pending Metadata states to a
short-lived Save token. The write path snapshots both trees, rechecks every
bound fact, spends the token once, and invokes the adapter's parameter-free,
repository-owned ``studio.project.save()`` expression. Every post-token path
persists a full result and append-only log.

If the identity-bound dirty observation is unknown or malformed, including a
transient missing ".unsaved/metadataFileMapping.data.tmp" while Studio is
still writing its mapping file, this product path fail-closes and does not
retry. A caller may wait until dirty is a well-formed observation and invoke
run_fmod_save again; that wait/retry is not a product guarantee and must not
be implied by Apply success. Parameter-definition Apply also does not persist
tombstone Save itself.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from pathlib import Path
from typing import Any
from batchweaponiser.mcp.fmod_lease_completion import consume_registered_token, run_with_lease_report
from batchweaponiser.fmod.fmod_adapter import fixed_project_write_binding

from batchweaponiser.fmod.fmod_state import (
    ProjectMutationBusy,
    ProjectMutationLease,
    ProjectState,
    StateError,
    TokenStore,
    canonical_plan_hash,
    diff_fingerprints,
    fingerprint_tree,
    snapshot_metadata,
    write_json_atomic,
)
from batchweaponiser.mcp.fmod_apply_tools import (
    FmodApplyRefused,
    _confirm_path,
    _exception_details,
    _live_dirty_state,
    _live_identity,
)


class FmodSaveRefused(RuntimeError):
    def __init__(self, message: str, **details: Any) -> None:
        super().__init__(message)
        self.details = details


_SAVE_LOCK = threading.RLock()
_STAGE = "save"
_PLAN_ID = "save_fmod_project"


def run_fmod_save(
    adapter: Any,
    *,
    confirm_project_path: str,
    dry_run: bool = True,
    ack_persist_unsaved_changes: bool = False,
    token: str | None = None,
) -> dict[str, Any]:
    with _SAVE_LOCK:
        identity = _identity(adapter)
        try:
            _confirm_path(confirm_project_path, identity["project_file"])
        except FmodApplyRefused as exc:
            raise FmodSaveRefused(str(exc), **exc.details) from exc
        dirty = _require_pending_changes(adapter)
        plan, before_metadata, before_unsaved = _save_plan(identity, dirty)
        state = ProjectState.for_key(identity["project_key"]).ensure()
        state.record_project(
            workspace_id=identity["workspace_id"],
            project_file=identity["project_file"],
            project_name=Path(identity["project_file"]).stem,
            studio_version=identity["studio_version"],
        )
        if dry_run:
            return _preview(
                state,
                plan,
                identity,
                ack=ack_persist_unsaved_changes,
            )
        try:
            return run_with_lease_report(
                ProjectMutationLease(state, stage=_STAGE),
                lambda outcome: _perform(adapter, state, plan, identity, before_metadata,
                                         before_unsaved, token=token, outcome=outcome),
                lambda current, result: _persist_result(state, current, result),
            )
        except ProjectMutationBusy as exc:
            raise FmodSaveRefused(str(exc)) from exc


def _identity(adapter: Any, expected: dict[str, Any] | None = None) -> dict[str, Any]:
    try:
        # Save may run while the unique loaded project bridge lags the current
        # packaged source. Upgrade refuses unsaved Metadata, so requiring a
        # byte-identical packaged copy here deadlocks the official Save-then-upgrade
        # path. Apply remains closed in that state.
        identity = _live_identity(
            adapter,
            expected=expected,
            allow_dirty=True,
            allow_pending_packaged_upgrade=True,
        )
    except FmodApplyRefused as exc:
        raise FmodSaveRefused(str(exc), **exc.details) from exc
    unsaved = str(identity.get("unsaved_metadata_dir") or "")
    if not unsaved:
        unsaved = str(Path(identity["project_file"]).parent / ".unsaved" / "Metadata")
    identity["unsaved_metadata_dir"] = unsaved
    return identity


def _require_pending_changes(adapter: Any) -> dict[str, Any]:
    try:
        dirty = _live_dirty_state(adapter)
    except FmodApplyRefused as exc:
        raise FmodSaveRefused(str(exc), **exc.details) from exc
    if not dirty.get("dirty"):
        raise FmodSaveRefused("FMOD has no unsaved Metadata changes; Save is refused.")
    return dirty


def _save_plan(
    identity: dict[str, Any],
    dirty: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    metadata = fingerprint_tree(identity["metadata_dir"], patterns=("**/*",), deep=True)
    unsaved = fingerprint_tree(
        identity["unsaved_metadata_dir"], patterns=("**/*",), deep=True
    )
    if unsaved["count"] < 1:
        raise FmodSaveRefused(
            "Studio reports dirty but .unsaved/Metadata has no files; Save is refused."
        )
    plan: dict[str, Any] = {
        "id": _PLAN_ID,
        "target": "fmod",
        "action": "save",
        "fixed_write_binding": fixed_project_write_binding("save", identity),
        "runtime_identity": {
            "project_file": identity["project_file"],
            "project_key": identity["project_key"],
            "workspace_id": identity["workspace_id"],
            "studio_version": identity["studio_version"],
            "version_tuple": list(identity["version_tuple"]),
            "bridge_version": identity["bridge_version"],
            "bridge_schema": identity["bridge_schema"],
            "bridge_source_sha256": identity["bridge_source_sha256"],
        },
        "metadata_before": _fingerprint_summary(metadata),
        "pending_unsaved": {
            **_fingerprint_summary(unsaved),
            "files": sorted((unsaved.get("files") or {}).keys()),
            "reported_pending_files": sorted(
                str(item) for item in (dirty.get("pending_files") or [])
            ),
        },
        "safety": {
            "separate_save_token_required": True,
            "persisted_metadata_snapshot_required": True,
            "pending_metadata_snapshot_required": True,
            "deep_hash_required": True,
            "identity_rechecks_required": True,
            "zero_metadata_exemptions": True,
            "build_not_included": True,
            "auto_export_not_included": True,
        },
    }
    plan["plan_hash"] = canonical_plan_hash(plan)
    return plan, metadata, unsaved


def _fingerprint_summary(value: dict[str, Any]) -> dict[str, Any]:
    stable = [
        {
            "rel": rel,
            "size": record.get("size"),
            "sha256": record.get("sha256"),
        }
        for rel, record in sorted((value.get("files") or {}).items())
    ]
    digest = hashlib.sha256(
        json.dumps(stable, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode(
            "utf-8"
        )
    ).hexdigest()
    return {
        "root": value.get("root"),
        "exists": bool(value.get("exists")),
        "count": int(value.get("count") or 0),
        "bytes": sum(int(item["size"] or 0) for item in stable),
        "content_sha256": digest,
    }


def _preview(
    state: ProjectState,
    plan: dict[str, Any],
    identity: dict[str, Any],
    *,
    ack: bool,
) -> dict[str, Any]:
    directory = state.tool_plan_dir(_PLAN_ID)
    directory.mkdir(parents=True, exist_ok=True)
    _write_json(directory / "save_plan.json", plan)
    confirmation = None
    if ack:
        minted = TokenStore(state).mint(
            stage=_STAGE,
            target="fmod",
            project_path=identity["project_file"],
            plan_id=_PLAN_ID,
            plan=plan,
            ack_touches_disk=True,
        )
        confirmation = {
            "token": minted.token_id,
            "stage": minted.stage,
            "expires_at": minted.expires_at,
            "plan_hash": minted.plan_hash,
        }
    return {
        "ok": True,
        "dry_run": True,
        "plan": plan,
        "confirmation": confirmation,
        "required_acknowledgements": {
            "ack_persist_unsaved_changes": ack,
        },
        "next_step": (
            "Review the exact pending files and identity, then call with "
            "dry_run=False and this one-time Save token."
            if confirmation
            else "Preview again with ack_persist_unsaved_changes=true to mint a Save token."
        ),
    }


def _perform(
    adapter: Any,
    state: ProjectState,
    plan: dict[str, Any],
    initial_identity: dict[str, Any],
    initial_metadata: dict[str, Any],
    initial_unsaved: dict[str, Any],
    *,
    token: str | None,
    outcome: dict[str, Any],
) -> dict[str, Any]:
    if not token:
        raise FmodSaveRefused("A Save token is required. Run the dry-run first.")
    store = TokenStore(state)
    try:
        recorded = store.read(token)
    except StateError as exc:
        raise FmodSaveRefused(str(exc)) from exc
    if recorded.stage != _STAGE or recorded.target != "fmod":
        raise FmodSaveRefused("This token is not an FMOD Save token.")
    if recorded.consumed_at is not None:
        raise FmodSaveRefused("Save token was already spent at " + str(recorded.consumed_at) + ".")
    if time.time() >= recorded.expires_at:
        raise FmodSaveRefused("Save token expired; run the dry-run again.")
    if recorded.plan_id != _PLAN_ID or not recorded.ack_touches_disk:
        raise FmodSaveRefused("The token lacks the reviewed Save acknowledgement.")
    if canonical_plan_hash(plan) != recorded.plan_hash:
        raise FmodSaveRefused("Pending Metadata or live identity changed after preview.")

    snapshot_root = state.tool_plan_dir(_PLAN_ID) / ("before_" + token)
    metadata_snapshot = snapshot_metadata(
        initial_identity["metadata_dir"], snapshot_root / "Metadata"
    )
    unsaved_snapshot = snapshot_metadata(
        initial_identity["unsaved_metadata_dir"], snapshot_root / "UnsavedMetadata"
    )
    _verify_snapshot(initial_metadata, snapshot_root / "Metadata")
    _verify_snapshot(initial_unsaved, snapshot_root / "UnsavedMetadata")

    identity = _identity(adapter, expected=initial_identity)
    dirty = _require_pending_changes(adapter)
    current_plan, before_metadata, before_unsaved = _save_plan(identity, dirty)
    if canonical_plan_hash(current_plan) != recorded.plan_hash:
        raise FmodSaveRefused("Pending Metadata or live identity changed before token spend.")
    result: dict[str, Any] = {
        "ok": False,
        "dry_run": False,
        "plan_id": _PLAN_ID,
        "token": token,
        "phase": "before_token_spend",
        "snapshots": {
            "metadata": metadata_snapshot,
            "pending_unsaved": unsaved_snapshot,
        },
        "save_result": None,
        "saved": False,
        "writes_applied": False,
        "writes_may_have_applied": False,
        "state_uncertain": False,
        "postconditions_satisfied": False,
        "change_report": None,
        "authoring_state_after": None,
        "error": None,
    }
    outcome.update(plan=current_plan, result=result)
    spent = consume_registered_token(store, recorded, result, stage=_STAGE,
                                     plan=current_plan, project_path=identity["project_file"])
    caught: Exception | None = None
    try:
        _identity(adapter, expected=initial_identity)
        result["phase"] = "save_project"
        result["writes_may_have_applied"] = True
        save_result = adapter.save_project_fixed(expected_identity=initial_identity,
            expected_script_sha256=current_plan["fixed_write_binding"]["script_sha256"])
        result["save_result"] = save_result
        _confirm_saved_identity(save_result, initial_identity)
        result["writes_applied"] = True
    except Exception as exc:
        caught = exc
        result["error"] = {"type": type(exc).__name__, "message": str(exc)}
    finally:
        result["phase"] = "final_verification"
        try:
            final_identity = _identity(adapter, expected=initial_identity)
            after_metadata = fingerprint_tree(
                final_identity["metadata_dir"], patterns=("**/*",), deep=True
            )
            after_unsaved = fingerprint_tree(
                final_identity["unsaved_metadata_dir"], patterns=("**/*",), deep=True
            )
            metadata_diff = diff_fingerprints(before_metadata, after_metadata)
            unsaved_diff = diff_fingerprints(before_unsaved, after_unsaved)
            expected = set((before_unsaved.get("files") or {}).keys())
            unexpected = sorted(set(metadata_diff["changed"]) - expected)
            # Retain complete file evidence even if the subsequent independent
            # dirty read is missing or malformed. Neither bytes nor a failed
            # reader may stand in for a positively observed clean model.
            result["change_report"] = {
                "metadata_diff": metadata_diff,
                "pending_unsaved_diff": unsaved_diff,
                "expected_from_pending": sorted(expected),
                "unexpected_metadata_changes": unexpected,
                "clean": False,
            }
            dirty_after = _live_dirty_state(adapter)
            known = True
            clean = dirty_after["dirty"] is False and after_unsaved["count"] == 0
            result["authoring_state_after"] = {
                "known": known,
                "dirty": dirty_after.get("dirty"),
                "pending_count": after_unsaved["count"],
                "session_open": False,
                "project_file": final_identity["project_file"],
                "workspace_id": final_identity["workspace_id"],
            }
            result["change_report"]["clean"] = clean and not unexpected
            if metadata_diff["changed"] or unsaved_diff["changed"]:
                result["writes_applied"] = True
            result["postconditions_satisfied"] = bool(clean and not unexpected)
            result["saved"] = bool(caught is None and clean and not unexpected)
            result["state_uncertain"] = bool(not known or not clean or unexpected)
            if known:
                result["writes_may_have_applied"] = False
        except Exception as verify_exc:
            result["verification_error"] = {
                "type": type(verify_exc).__name__,
                "message": str(verify_exc),
                "details": _exception_details(verify_exc),
            }
            result["state_uncertain"] = True
        result["ok"] = bool(result["saved"] and not result["state_uncertain"])
        result["phase"] = "complete" if result["ok"] else "failed"
    return result


def _verify_snapshot(before: dict[str, Any], directory: Path) -> None:
    copied = fingerprint_tree(directory, patterns=("**/*",), deep=True)
    if not diff_fingerprints(before, copied)["identical"]:
        raise FmodSaveRefused("Metadata snapshot verification failed; token was not spent.")


def _confirm_saved_identity(result: Any, expected: dict[str, Any]) -> None:
    if not isinstance(result, dict):
        raise FmodSaveRefused("FMOD Save returned an unexpected result.")
    if _path_key(result.get("filePath")) != _path_key(expected["project_file"]):
        raise FmodSaveRefused("FMOD switched projects during Save (filePath mismatch).")
    if str(result.get("workspaceId") or "") != expected["workspace_id"]:
        raise FmodSaveRefused("FMOD switched projects during Save (workspace mismatch).")


def _path_key(value: Any) -> str:
    return str(value or "").replace("\\", "/").casefold().rstrip("/")


def _persist_result(
    state: ProjectState, plan: dict[str, Any], result: dict[str, Any]
) -> None:
    audit_errors: list[str] = []
    try:
        state.log_dir.mkdir(parents=True, exist_ok=True)
        log = state.log_dir / "save.jsonl"
        line = json.dumps(
            {
                "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "plan_id": plan["id"],
                "token": result["token"],
                "ok": result["ok"],
                "saved": result["saved"],
                "phase": result["phase"],
                "state_uncertain": result["state_uncertain"],
                "error": result.get("error"),
                "completion_error": result.get("completion_error"),
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        with log.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(line + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        result["save_log"] = log.as_posix()
    except Exception as exc:
        audit_errors.append("save log: " + str(exc))
    if audit_errors:
        result["audit_errors"] = audit_errors
        result["ok"] = False
        result["state_uncertain"] = True
    try:
        report = state.tool_plan_dir(_PLAN_ID) / ("save_result_" + result["token"] + ".json")
        result["report_path"] = report.as_posix()
        _write_json(report, {"plan": plan, "result": result})
    except Exception as exc:
        audit_errors.append("result report: " + str(exc))
        result["audit_errors"] = audit_errors
        result["ok"] = False
        result["state_uncertain"] = True


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    write_json_atomic(path, payload)
