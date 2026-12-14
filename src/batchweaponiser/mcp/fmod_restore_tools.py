"""Independent-token restoration of Bank files created by one Build report.

Only ``.bank`` files named by the selected report are restored. Sidecars such as
``.bank.meta`` are fingerprinted but never modified. Any output change after the
Build report makes the restore preview stale and refuses the token before spend.
"""

from __future__ import annotations

import json
import os
import shutil
import threading
import time
from pathlib import Path
from typing import Any
from batchweaponiser.mcp.fmod_lease_completion import consume_registered_token, run_with_lease_report

from batchweaponiser.fmod.fmod_state import (
    ProjectMutationBusy,
    ProjectMutationLease,
    ProjectState,
    StateError,
    TokenStore,
    canonical_plan_hash,
    diff_fingerprints,
    fingerprint_tree,
    sha256_file,
    snapshot_metadata,
)
from batchweaponiser.mcp.fmod_apply_tools import _confirm_path, _live_identity, _path_key
from batchweaponiser.mcp.fmod_build_tools import (
    _PLAN_ID as BUILD_PLAN_ID,
    _fingerprint_output,
    _snapshot_bank_outputs,
    _summary,
    _verify_deep_snapshot,
    _write_json,
)


class FmodRestoreRefused(RuntimeError):
    def __init__(self, message: str, **details: Any) -> None:
        super().__init__(message)
        self.details = details


_RESTORE_LOCK = threading.RLock()
_STAGE = "restore"


def run_fmod_restore(
    adapter: Any,
    *,
    confirm_project_path: str,
    build_report_path: str,
    dry_run: bool = True,
    ack_restore_bank_outputs: bool = False,
    token: str | None = None,
) -> dict[str, Any]:
    with _RESTORE_LOCK:
        identity = _live_identity(adapter)
        _confirm_path(confirm_project_path, identity["project_file"])
        state = ProjectState.for_key(identity["project_key"]).ensure()
        report_path = _trusted_report_path(state, build_report_path)
        plan = _restore_plan(identity, report_path)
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
                ack_restore_bank_outputs=ack_restore_bank_outputs,
            )
        try:
            return run_with_lease_report(
                ProjectMutationLease(state, stage=_STAGE),
                lambda outcome: _perform(adapter, state, plan, identity, report_path=report_path,
                                         token=token, outcome=outcome),
                lambda current, result: _persist_result(state, current, result),
            )
        except ProjectMutationBusy as exc:
            raise FmodRestoreRefused(str(exc)) from exc


def _trusted_report_path(state: ProjectState, value: str) -> Path:
    path = Path(value).resolve(strict=True)
    trusted = state.tool_plan_dir(BUILD_PLAN_ID).resolve()
    try:
        path.relative_to(trusted)
    except ValueError as exc:
        raise FmodRestoreRefused(
            "build_report_path must be a report produced by this project's Build state directory."
        ) from exc
    if not path.name.startswith("build_result_") or path.suffix.lower() != ".json":
        raise FmodRestoreRefused("build_report_path is not a Build result JSON file.")
    return path


def _restore_plan(identity: dict[str, Any], report_path: Path) -> dict[str, Any]:
    report = json.loads(report_path.read_text(encoding="utf-8"))
    if (
        not isinstance(report, dict)
        or not report.get("built")
        or not report.get("ok")
        or report.get("state_uncertain")
    ):
        raise FmodRestoreRefused(
            "The selected Build report is not a successful, certain Bank build."
        )
    snapshot = report.get("bank_snapshot") or {}
    files = snapshot.get("files") or []
    if not isinstance(files, list):
        raise FmodRestoreRefused("The Build report has no valid Bank snapshot manifest.")
    build_plan = report.get("plan") or {}
    if not isinstance(build_plan, dict) or not build_plan:
        raise FmodRestoreRefused("The Build report has no embedded immutable plan.")
    binding = build_plan.get("runtime_identity") or {}
    if (
        _path_key(binding.get("project_file")) != _path_key(identity["project_file"])
        or str(binding.get("project_key") or "") != identity["project_key"]
        or str(binding.get("workspace_id") or "") != identity["workspace_id"]
    ):
        raise FmodRestoreRefused("The Build report belongs to a different FMOD project.")

    diffs = report.get("output_diffs") or []
    after_by_root = {_path_key(item.get("output_dir")): item for item in diffs}
    actions: list[dict[str, Any]] = []
    roots: dict[str, dict[str, Any]] = {}
    for entry in files:
        root = Path(str(entry.get("output_dir") or "")).resolve()
        rel = str(entry.get("relative_path") or "")
        snapshot_file = Path(str(entry.get("snapshot_file") or "")).resolve(strict=True)
        if not rel.lower().endswith(".bank") or rel.lower().endswith(".bank.meta"):
            raise FmodRestoreRefused("A snapshot entry is not a restorable .bank file: " + rel)
        target = (root / rel).resolve()
        try:
            target.relative_to(root)
        except ValueError as exc:
            raise FmodRestoreRefused("A Bank snapshot entry escapes its output directory.") from exc
        expected_snapshot = str(entry.get("snapshot_sha256") or "")
        if sha256_file(snapshot_file) != expected_snapshot:
            raise FmodRestoreRefused("A Bank snapshot file failed SHA-256 verification: " + str(snapshot_file))
        build_diff = after_by_root.get(_path_key(root)) or {}
        removed_by_build = set((build_diff.get("diff") or {}).get("removed") or [])
        if target.is_file():
            action = "replace"
            target_sha256 = sha256_file(target)
        elif rel in removed_by_build:
            action = "create_missing"
            target_sha256 = None
        else:
            raise FmodRestoreRefused(
                "A built Bank target disappeared after the recorded Build: " + str(target)
            )
        actions.append(
            {
                "action": action,
                "output_dir": str(root),
                "relative_path": rel,
                "target": str(target),
                "target_sha256_before_restore": target_sha256,
                "snapshot_file": str(snapshot_file),
                "snapshot_sha256": expected_snapshot,
            }
        )
        roots[_path_key(root)] = {"output_dir": str(root)}

    for item in diffs:
        root = Path(str(item.get("output_dir") or "")).resolve()
        key = _path_key(root)
        current = _fingerprint_output(root)
        expected_after = item.get("after") or {}
        if _summary(current).get("digest") != expected_after.get("digest"):
            raise FmodRestoreRefused(
                "A Bank output directory changed after the Build report; refusing to overwrite newer work.",
                output_dir=str(root),
            )
        roots[key] = {
            "output_dir": str(root),
            "before": item.get("before"),
            "after": expected_after,
        }
        for rel in (item.get("diff") or {}).get("added") or []:
            if not rel.lower().endswith(".bank") or rel.lower().endswith(".bank.meta"):
                continue
            target = (root / rel).resolve()
            try:
                target.relative_to(root)
            except ValueError as exc:
                raise FmodRestoreRefused("A built Bank path escapes its output directory.") from exc
            if target.is_file():
                actions.append(
                    {
                        "action": "remove_added",
                        "output_dir": str(root),
                        "relative_path": rel,
                        "target": str(target),
                        "target_sha256_before_restore": sha256_file(target),
                    }
                )
    plan_id = "restore_" + str(report.get("token") or "unknown")
    plan = {
        "id": plan_id,
        "target": "fmod",
        "action": "restore",
        "build_report_path": str(report_path),
        "build_report_sha256": sha256_file(report_path),
        "runtime_identity": {
            key: identity[key]
            for key in ("project_file", "project_key", "workspace_id", "studio_version")
        },
        "actions": actions,
        "outputs": list(roots.values()),
        "safety": {
            "independent_restore_token": True,
            "only_report_owned_bank_files": True,
            "bank_meta_never_modified": True,
            "current_output_digest_must_equal_build_after": True,
            "restored_output_digest_must_equal_build_before": True,
        },
    }
    plan["plan_hash"] = canonical_plan_hash(plan)
    return plan


def _preview(
    state: ProjectState,
    plan: dict[str, Any],
    identity: dict[str, Any],
    *,
    ack_restore_bank_outputs: bool,
) -> dict[str, Any]:
    plan_dir = state.plan_dir(plan["id"])
    plan_dir.mkdir(parents=True, exist_ok=True)
    _write_json(plan_dir / "restore_plan.json", plan)
    confirmation = None
    if ack_restore_bank_outputs:
        minted = TokenStore(state).mint(
            stage=_STAGE,
            target="fmod",
            project_path=identity["project_file"],
            plan_id=plan["id"],
            plan=plan,
            declared_targets=[str(item["target"]) for item in plan["actions"]],
            ack_no_transaction=True,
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
            "ack_restore_bank_outputs": ack_restore_bank_outputs
        },
    }


def _perform(
    adapter: Any,
    state: ProjectState,
    plan: dict[str, Any],
    initial_identity: dict[str, Any],
    *,
    report_path: Path,
    token: str | None,
    outcome: dict[str, Any],
) -> dict[str, Any]:
    if not token:
        raise FmodRestoreRefused("A Restore token is required. Run the dry-run first.")
    store = TokenStore(state)
    try:
        recorded = store.read(token)
    except StateError as exc:
        raise FmodRestoreRefused(str(exc)) from exc
    if recorded.stage != _STAGE or recorded.target != "fmod":
        raise FmodRestoreRefused("This token is not an FMOD Restore token.")
    if recorded.consumed_at is not None:
        raise FmodRestoreRefused("Restore token was already spent at " + str(recorded.consumed_at) + ".")
    if time.time() >= recorded.expires_at:
        raise FmodRestoreRefused("Restore token expired; preview again.")
    if canonical_plan_hash(plan) != recorded.plan_hash:
        raise FmodRestoreRefused("The Restore plan changed after preview.")

    identity = _live_identity(adapter, expected=initial_identity)
    current = _restore_plan(identity, report_path)
    if canonical_plan_hash(current) != recorded.plan_hash:
        raise FmodRestoreRefused("Bank outputs or snapshots changed before Restore token spend.")
    for action in current["actions"]:
        if action["action"] not in {"replace", "create_missing"}:
            continue
        temporary = _restore_temp_path(Path(action["target"]), token)
        if temporary.exists():
            raise FmodRestoreRefused(
                "A Restore temporary path is already occupied; refusing to overwrite it: "
                + str(temporary)
            )
    metadata_before = fingerprint_tree(Path(identity["metadata_dir"]), patterns=("**/*",), deep=True)
    snapshot_root = state.plan_dir(plan["id"]) / ("before_" + token)
    metadata_snapshot = snapshot_metadata(identity["metadata_dir"], snapshot_root / "Metadata")
    _verify_deep_snapshot(metadata_before, snapshot_root / "Metadata")
    current_bank_snapshot = _snapshot_bank_outputs(
        [
            {"output_dir": item["output_dir"], "platform": "restore-preimage"}
            for item in current["outputs"]
        ],
        snapshot_root / "Banks",
        state,
    )
    identity = _live_identity(adapter, expected=initial_identity)
    current = _restore_plan(identity, report_path)
    result: dict[str, Any] = {
        "ok": False,
        "restored": False,
        "dry_run": False,
        "token": token,
        "plan_id": current["id"],
        "phase": "before_token_spend",
        "metadata_snapshot": metadata_snapshot,
        "restore_preimage_snapshot": current_bank_snapshot,
        "actions": [],
        "output_verification": [],
        "state_uncertain": False,
        "writes_may_have_applied": False,
        "error": None,
    }
    outcome.update(plan=current, result=result)
    spent = consume_registered_token(store, recorded, result, stage=_STAGE,
                                     plan=current, project_path=identity["project_file"])
    caught: Exception | None = None
    try:
        result["phase"] = "restore"
        result["writes_may_have_applied"] = True
        for action in current["actions"]:
            target = Path(action["target"])
            if action["action"] == "create_missing":
                if target.exists():
                    raise FmodRestoreRefused(
                        "A missing Bank target appeared immediately before restore: " + str(target)
                    )
            elif (
                not target.is_file()
                or sha256_file(target) != action["target_sha256_before_restore"]
            ):
                raise FmodRestoreRefused(
                    "A Bank target changed immediately before restore: " + str(target)
                )
            if action["action"] == "replace":
                source = Path(action["snapshot_file"])
                _atomic_restore_copy(
                    source, target, action["snapshot_sha256"], spent.token_id
                )
            elif action["action"] == "create_missing":
                source = Path(action["snapshot_file"])
                _atomic_restore_copy(
                    source, target, action["snapshot_sha256"], spent.token_id
                )
            elif action["action"] == "remove_added":
                target.unlink()
            else:
                raise FmodRestoreRefused("Unknown restore action: " + str(action["action"]))
            result["actions"].append({**action, "status": "applied"})
        result["restored"] = True
    except Exception as exc:
        caught = exc
        result["error"] = {"type": type(exc).__name__, "message": str(exc)}
    finally:
        result["phase"] = "final_verification"
        try:
            final_identity = _live_identity(adapter, expected=initial_identity)
            metadata_after = fingerprint_tree(
                Path(final_identity["metadata_dir"]), patterns=("**/*",), deep=True
            )
            metadata_diff = diff_fingerprints(metadata_before, metadata_after)
            verified: list[dict[str, Any]] = []
            all_outputs_match = True
            for output in current["outputs"]:
                after = _summary(_fingerprint_output(Path(output["output_dir"])))
                expected = output.get("before") or {}
                matches = after.get("digest") == expected.get("digest")
                verified.append(
                    {"output_dir": output["output_dir"], "matches_build_before": matches, "after": after, "expected": expected}
                )
                all_outputs_match = all_outputs_match and matches
            result["metadata_diff"] = metadata_diff
            result["output_verification"] = verified
            result["state_uncertain"] = bool(
                caught is not None or not metadata_diff["identical"] or not all_outputs_match
            )
            result["ok"] = bool(result["restored"] and not result["state_uncertain"])
            if result["ok"]:
                result["writes_may_have_applied"] = False
        except Exception as verify_exc:
            result["verification_error"] = {
                "type": type(verify_exc).__name__,
                "message": str(verify_exc),
            }
            result["state_uncertain"] = True
        result["phase"] = "complete" if result["ok"] else "failed"
    return result


def _atomic_restore_copy(
    source: Path, target: Path, expected_sha256: str, token: str
) -> None:
    """Copy through an exclusively-created, token-specific file.

    A fixed temporary name could overwrite an unrelated file left beside the
    Bank output.  This helper refuses such a collision and only removes a
    temporary file when its content still matches the exact snapshot we wrote.
    """
    temporary = _restore_temp_path(target, token)
    created = False
    try:
        with source.open("rb") as input_stream, temporary.open("xb") as output_stream:
            created = True
            shutil.copyfileobj(input_stream, output_stream)
            output_stream.flush()
            os.fsync(output_stream.fileno())
        shutil.copystat(source, temporary)
        if sha256_file(temporary) != expected_sha256:
            raise FmodRestoreRefused(
                "A temporary restored Bank failed SHA-256 verification."
            )
        os.replace(temporary, target)
        created = False
    finally:
        if created and temporary.is_file():
            try:
                if sha256_file(temporary) == expected_sha256:
                    temporary.unlink()
            except OSError:
                pass


def _restore_temp_path(target: Path, token: str) -> Path:
    return target.with_name(target.name + ".fmod-mcp-restore-" + token + ".tmp")


def _persist_result(state: ProjectState, plan: dict[str, Any], result: dict[str, Any]) -> None:
    plan_dir = state.plan_dir(plan["id"])
    report = plan_dir / ("restore_result_" + str(result.get("token") or "unknown") + ".json")
    log = state.log_dir / "restore.jsonl"
    result["report_path"] = str(report)
    result["restore_log"] = str(log)
    audit_errors: list[str] = []
    log_written = False
    try:
        _append_restore_log(log, plan, result, report)
        log_written = True
    except Exception as exc:
        audit_errors.append("restore log: " + str(exc))
        _mark_audit_uncertain(result, audit_errors)
    try:
        _write_json(report, result)
    except Exception as exc:
        audit_errors.append("result report: " + str(exc))
        _mark_audit_uncertain(result, audit_errors)
        if log_written:
            try:
                _append_restore_log(log, plan, result, report, audit_update=True)
            except Exception as log_exc:
                audit_errors.append("restore audit update: " + str(log_exc))
                _mark_audit_uncertain(result, audit_errors)


def _mark_audit_uncertain(result: dict[str, Any], errors: list[str]) -> None:
    result["audit_errors"] = list(errors)
    result["ok"] = False
    result["state_uncertain"] = True


def _append_restore_log(
    log: Path,
    plan: dict[str, Any],
    result: dict[str, Any],
    report: Path,
    *,
    audit_update: bool = False,
) -> None:
    entry = {
        "at": time.time(),
        "plan_id": plan["id"],
        "plan_hash": plan.get("plan_hash"),
        "token": result.get("token"),
        "ok": result.get("ok"),
        "restored": result.get("restored"),
        "state_uncertain": result.get("state_uncertain"),
        "report_path": str(report),
        "audit_update": audit_update,
        "audit_errors": result.get("audit_errors") or [],
        "completion_error": result.get("completion_error"),
    }
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
