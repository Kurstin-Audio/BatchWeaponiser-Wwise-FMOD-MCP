"""Token-gated FMOD Bank build and artifact reporting.

Build is a separate human decision from Apply and Save. This module invokes
only ``studio.project.build`` through the adapter's reviewed expression, snapshots
Metadata, backs up existing ``.bank`` files, fingerprints ``.bank.meta`` without
ever restoring it, and persists a report on every post-token path.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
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
    sha256_file,
    snapshot_metadata,
    write_json_atomic,
)
from batchweaponiser.mcp.fmod_apply_tools import _confirm_path, _live_identity, _path_key


class FmodBuildRefused(RuntimeError):
    def __init__(self, message: str, **details: Any) -> None:
        super().__init__(message)
        self.details = details


_BUILD_LOCK = threading.RLock()
_PLAN_ID = "build_fmod_banks"
_STAGE = "build"
_NAME_RE = re.compile(r"^[^/\\\r\n\x00\"'`;{}]{1,128}$")
_BANK_PATTERNS = ("**/*.bank", "**/*.bank.meta")


def run_fmod_build(
    adapter: Any,
    *,
    confirm_project_path: str,
    banks: list[str] | None = None,
    platforms: list[str] | None = None,
    dry_run: bool = True,
    ack_bank_outputs: bool = False,
    token: str | None = None,
) -> dict[str, Any]:
    with _BUILD_LOCK:
        identity = _live_identity(adapter)
        _confirm_path(confirm_project_path, identity["project_file"])
        clean_banks = _names(banks, "bank")
        clean_platforms = _names(platforms, "platform")
        plan = _build_plan(adapter, identity, clean_banks, clean_platforms)
        state = ProjectState.for_key(identity["project_key"]).ensure()
        state.record_project(
            workspace_id=identity["workspace_id"],
            project_file=identity["project_file"],
            project_name=Path(identity["project_file"]).stem,
            studio_version=identity["studio_version"],
        )
        if dry_run:
            return _preview(state, plan, identity, ack_bank_outputs=ack_bank_outputs)
        try:
            return run_with_lease_report(
                ProjectMutationLease(state, stage=_STAGE),
                lambda outcome: _perform(adapter, state, plan, identity, token=token, outcome=outcome),
                lambda current, result: _persist_result(state, current, result),
            )
        except ProjectMutationBusy as exc:
            raise FmodBuildRefused(str(exc)) from exc


def _build_plan(
    adapter: Any,
    identity: dict[str, Any],
    banks: list[str],
    platforms: list[str],
) -> dict[str, Any]:
    for bank in banks:
        found = adapter.resolve("bank:/" + bank)
        if not found or found.get("entity") != "Bank":
            raise FmodBuildRefused("Requested Bank does not resolve: bank:/" + bank)
    outputs = adapter.bank_output_dirs()
    if not outputs.get("known"):
        raise FmodBuildRefused(
            "FMOD Bank output directories are unknown: " + str(outputs.get("reason"))
        )
    available = {str(item.get("platform")): item for item in outputs.get("platforms") or []}
    selected_names = platforms or sorted(available)
    missing = sorted(set(selected_names) - set(available))
    if missing:
        raise FmodBuildRefused("Requested FMOD platforms do not exist.", missing_platforms=missing)
    selected: list[dict[str, Any]] = []
    seen_dirs: set[str] = set()
    fingerprints: dict[str, dict[str, Any]] = {}
    for name in selected_names:
        item = dict(available[name])
        root = Path(str(item.get("output_dir") or ""))
        if not root.is_absolute() or root == Path(root.anchor):
            raise FmodBuildRefused("Unsafe FMOD Bank output directory: " + str(root))
        key = _path_key(root)
        fingerprint = fingerprints.get(key)
        if fingerprint is None:
            fingerprint = _fingerprint_output(root)
            fingerprints[key] = fingerprint
        item["fingerprint"] = _summary(fingerprint)
        item["exists"] = root.is_dir()
        if key not in seen_dirs:
            selected.append(item)
            seen_dirs.add(key)
    metadata = fingerprint_tree(Path(identity["metadata_dir"]), patterns=("**/*",), deep=True)
    snapshot_bytes = sum(
        int(entry.get("size") or 0)
        for item in selected
        for rel, entry in (
            fingerprints[_path_key(item["output_dir"])].get("files") or {}
        ).items()
        if rel.lower().endswith(".bank") and not rel.lower().endswith(".bank.meta")
    )
    plan = {
        "id": _PLAN_ID,
        "target": "fmod",
        "action": "build",
        "fixed_write_binding": fixed_project_write_binding("build", identity, banks=banks or None, platforms=platforms or None),
        "banks": banks,
        "platforms": platforms,
        "build_scope": "selected" if banks or platforms else "all_banks_all_platforms",
        "runtime_identity": _identity_binding(identity),
        "metadata_before": _summary(metadata),
        "outputs": selected,
        "snapshot_bytes_required": snapshot_bytes,
        "safety": {
            "official_project_build_only": True,
            "project_menu_actions_forbidden": True,
            "metadata_full_snapshot_deep_hash": True,
            "bank_outputs_sha256_fingerprint": True,
            "bank_files_backed_up_before_token": True,
            "bank_meta_fingerprinted_never_restored": True,
            "restore_requires_independent_token": True,
        },
    }
    plan["plan_hash"] = canonical_plan_hash(plan)
    return plan


def _preview(
    state: ProjectState,
    plan: dict[str, Any],
    identity: dict[str, Any],
    *,
    ack_bank_outputs: bool,
) -> dict[str, Any]:
    plan_dir = state.tool_plan_dir(_PLAN_ID)
    plan_dir.mkdir(parents=True, exist_ok=True)
    _write_json(plan_dir / "build_plan.json", plan)
    confirmation = None
    if ack_bank_outputs:
        minted = TokenStore(state).mint(
            stage=_STAGE,
            target="fmod",
            project_path=identity["project_file"],
            plan_id=_PLAN_ID,
            plan=plan,
            declared_targets=[str(item["output_dir"]) for item in plan["outputs"]],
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
        "required_acknowledgements": {"ack_bank_outputs": ack_bank_outputs},
        "next_step": (
            "Review exact Banks, platforms, resolved output directories and snapshot size; then call again with dry_run=False and this token."
            if confirmation
            else "Preview again with ack_bank_outputs=true to mint an independent Build token."
        ),
    }


def _perform(
    adapter: Any,
    state: ProjectState,
    plan: dict[str, Any],
    initial_identity: dict[str, Any],
    *,
    token: str | None,
    outcome: dict[str, Any],
) -> dict[str, Any]:
    if not token:
        raise FmodBuildRefused("A Build token is required. Run the dry-run first.")
    store = TokenStore(state)
    try:
        recorded = store.read(token)
    except StateError as exc:
        raise FmodBuildRefused(str(exc)) from exc
    if recorded.stage != _STAGE or recorded.target != "fmod":
        raise FmodBuildRefused("This token is not an FMOD Build token.")
    if recorded.consumed_at is not None:
        raise FmodBuildRefused("Build token was already spent at " + str(recorded.consumed_at) + ".")
    if time.time() >= recorded.expires_at:
        raise FmodBuildRefused("Build token expired; run the dry-run again.")
    if (
        recorded.project_key != initial_identity["project_key"]
        or _path_key(recorded.project_path) != _path_key(initial_identity["project_file"])
        or recorded.plan_id != _PLAN_ID
        or canonical_plan_hash(plan) != recorded.plan_hash
    ):
        raise FmodBuildRefused("The Build plan, project, or output state changed after preview.")

    identity = _live_identity(adapter, expected=initial_identity)
    metadata_before = fingerprint_tree(Path(identity["metadata_dir"]), patterns=("**/*",), deep=True)
    snapshot_root = state.tool_plan_dir(_PLAN_ID) / ("before_" + token)
    metadata_snapshot = snapshot_metadata(
        identity["metadata_dir"], snapshot_root / "Metadata"
    )
    _verify_deep_snapshot(metadata_before, snapshot_root / "Metadata")
    bank_snapshot = _snapshot_bank_outputs(plan["outputs"], snapshot_root / "Banks", state)

    identity = _live_identity(adapter, expected=initial_identity)
    current = _build_plan(adapter, identity, list(plan["banks"]), list(plan["platforms"]))
    if canonical_plan_hash(current) != recorded.plan_hash:
        raise FmodBuildRefused("The Build inputs or output directories changed before token spend.")
    before_outputs = {}
    for item in current["outputs"]:
        key = _path_key(item["output_dir"])
        before_outputs[key] = _fingerprint_output(Path(item["output_dir"]))
        if _summary(before_outputs[key]) != item["fingerprint"]:
            raise FmodBuildRefused('Bank outputs changed before token consumption.')
    result: dict[str, Any] = {
        "ok": False,
        "built": False,
        "dry_run": False,
        "plan_id": _PLAN_ID,
        "plan": current,
        "token": token,
        "phase": "before_token_spend",
        "metadata_snapshot": metadata_snapshot,
        "bank_snapshot": bank_snapshot,
        "build_result": None,
        "metadata_diff": None,
        "output_diffs": [],
        "output_preimages": before_outputs,
        "pre_dispatch_output_diffs": [],
        "pre_dispatch_metadata_diff": None,
        "output_observation_errors": [],
        "unexpected": [],
        "writes_may_have_applied": False,
        "state_uncertain": False,
        "error": None,
    }
    outcome.update(plan=current, result=result)
    spent = consume_registered_token(store, recorded, result, stage=_STAGE,
                                     plan=current, project_path=identity["project_file"])
    caught: Exception | None = None
    try:
        result["phase"] = "observe_outputs_before_build"
        for item in current["outputs"]:
            key = _path_key(item["output_dir"])
            immediate = _fingerprint_output(Path(item["output_dir"]))
            result["pre_dispatch_output_diffs"].append({
                "platform": item["platform"], "output_dir": str(item["output_dir"]),
                "diff": diff_fingerprints(before_outputs[key], immediate),
            })
            if _summary(immediate) != item["fingerprint"]:
                raise FmodBuildRefused('Bank outputs changed after token consumption; Build was not dispatched.')
        _live_identity(adapter, expected=identity)
        result["phase"] = "observe_metadata_before_build"
        result["pre_dispatch_metadata_diff"] = diff_fingerprints(
            metadata_before,
            fingerprint_tree(Path(identity["metadata_dir"]), patterns=("**/*",), deep=True),
        )
        if not result["pre_dispatch_metadata_diff"]["identical"]:
            raise FmodBuildRefused('Metadata changed after token consumption; Build was not dispatched.')
        result["phase"] = "build"
        result["writes_may_have_applied"] = True
        payload = adapter.build_project_fixed(
            expected_identity=initial_identity,
            expected_script_sha256=current["fixed_write_binding"]["script_sha256"],
            banks=list(current["banks"]) or None,
            platforms=list(current["platforms"]) or None,
        )
        result["build_result"] = payload
        _confirm_build_identity(payload, identity)
        if not payload.get("success"):
            raise FmodBuildRefused("FMOD project.build returned false.")
        result["built"] = True
    except Exception as exc:
        caught = exc
        result["error"] = {"type": type(exc).__name__, "message": str(exc), "phase": result["phase"]}
    finally:
        result["phase"] = "final_verification"
        try:
            final_identity = _live_identity(adapter, expected=initial_identity)
            metadata_after = fingerprint_tree(
                Path(final_identity["metadata_dir"]), patterns=("**/*",), deep=True
            )
            result["metadata_diff"] = diff_fingerprints(metadata_before, metadata_after)
            unexpected: list[dict[str, Any]] = []
            output_diffs: list[dict[str, Any]] = []
            result["output_diffs"] = output_diffs
            result["unexpected"] = unexpected
            for item in current["outputs"]:
                root = Path(item["output_dir"])
                key = _path_key(root)
                try:
                    after = _fingerprint_output(root)
                except Exception as observation_error:
                    failure = {"platform": item["platform"], "output_dir": str(root),
                               "type": type(observation_error).__name__, "message": str(observation_error)}
                    result["output_observation_errors"].append(failure)
                    output_diffs.append({"platform": item["platform"], "output_dir": str(root),
                                         "observation_complete": False, "error": failure})
                    continue
                diff = diff_fingerprints(before_outputs[key], after)
                classification = _classify_output_diff(diff, current["banks"])
                output_diffs.append(
                    {
                        "platform": item["platform"],
                        "output_dir": str(root),
                        "before": _summary(before_outputs[key]),
                        "after": _summary(after),
                        "diff": diff,
                        "classification": classification,
                    }
                )
                unexpected.extend(
                    {"platform": item["platform"], "path": rel}
                    for rel in classification["unexpected"]
                )
            if not result["metadata_diff"]["identical"]:
                unexpected.extend(
                    {"platform": "Metadata", "path": rel}
                    for rel in result["metadata_diff"]["changed"]
                )
            result["output_diffs"] = output_diffs
            result["unexpected"] = unexpected
            result["state_uncertain"] = bool(unexpected or caught is not None or result["output_observation_errors"])
            result["ok"] = bool(result["built"] and not result["state_uncertain"])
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


def _snapshot_bank_outputs(
    outputs: list[dict[str, Any]], target: Path, state: ProjectState
) -> dict[str, Any]:
    target.mkdir(parents=True, exist_ok=False)
    files: list[dict[str, Any]] = []
    total = 0
    for index, item in enumerate(outputs):
        root = Path(item["output_dir"])
        if not root.is_dir():
            continue
        for source in sorted(root.rglob("*.bank")):
            if not source.is_file():
                continue
            rel = source.relative_to(root)
            destination = target / ("output_" + str(index)) / rel
            destination.parent.mkdir(parents=True, exist_ok=True)
            total += source.stat().st_size
            files.append(
                {
                    "output_index": index,
                    "output_dir": str(root),
                    "relative_path": rel.as_posix(),
                    "source_sha256": sha256_file(source),
                    "snapshot_file": str(destination),
                }
            )
    free = shutil.disk_usage(state.root).free
    required = total + 64 * 1024 * 1024
    if free < required:
        raise FmodBuildRefused(
            "Insufficient free space for a verified Bank snapshot.",
            required_bytes=required,
            free_bytes=free,
        )
    for entry in files:
        source = Path(entry["output_dir"]) / entry["relative_path"]
        destination = Path(entry["snapshot_file"])
        shutil.copy2(source, destination)
        copied = sha256_file(destination)
        if copied != entry["source_sha256"]:
            raise FmodBuildRefused("Bank snapshot verification failed: " + str(source))
        entry["snapshot_sha256"] = copied
    manifest = {
        "root": str(target),
        "bytes": total,
        "free_bytes_before": free,
        "required_bytes": required,
        "files": files,
        "bank_meta_restorable": False,
    }
    _write_json(target / "manifest.json", manifest)
    return manifest


def _fingerprint_output(root: Path) -> dict[str, Any]:
    return fingerprint_tree(root, patterns=_BANK_PATTERNS, deep=True)


def _summary(value: dict[str, Any]) -> dict[str, Any]:
    raw = json.dumps(
        {"policy": value.get("policy"), "files": value.get("files") or {}},
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    )
    return {
        "root": value.get("root"),
        "policy": value.get("policy"),
        "count": len(value.get("files") or {}),
        "digest": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
    }


def _classify_output_diff(diff: dict[str, Any], banks: list[str]) -> dict[str, Any]:
    changed = set(diff.get("changed") or [])
    if not banks:
        expected = {rel for rel in changed if rel.lower().endswith(".bank")}
    else:
        names = {bank.casefold() + ".bank" for bank in banks}
        names.update({"master.bank", "master.strings.bank"})
        expected = {
            rel
            for rel in changed
            if rel.casefold() in names and rel.lower().endswith(".bank")
        }
    unexpected = sorted(changed - expected)
    return {
        "clean": not unexpected,
        "expected": sorted(expected),
        "unexpected": unexpected,
    }


def _verify_deep_snapshot(before: dict[str, Any], directory: Path) -> None:
    copied = fingerprint_tree(directory, patterns=("**/*",), deep=True)
    if not diff_fingerprints(before, copied)["identical"]:
        raise FmodBuildRefused("Metadata snapshot verification failed; token was not spent.")


def _confirm_build_identity(payload: Any, expected: dict[str, Any]) -> None:
    if not isinstance(payload, dict):
        raise FmodBuildRefused("FMOD Build returned an invalid identity payload.")
    if (
        _path_key(payload.get("filePath")) != _path_key(expected["project_file"])
        or str(payload.get("workspaceId") or "") != expected["workspace_id"]
    ):
        raise FmodBuildRefused("FMOD switched projects while Build was running.")


def _identity_binding(identity: dict[str, Any]) -> dict[str, Any]:
    return {
        key: identity[key]
        for key in (
            "project_file",
            "project_key",
            "workspace_id",
            "studio_version",
            "version_tuple",
            "bridge_version",
            "bridge_schema",
            "bridge_source_sha256",
        )
    }


def _names(values: list[str] | None, label: str) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for raw in values or []:
        value = str(raw)
        if label == "bank" and value.startswith("bank:/"):
            value = value[len("bank:/") :]
        if not _NAME_RE.fullmatch(value):
            raise FmodBuildRefused("Unsafe FMOD " + label + " name: " + repr(raw))
        key = value.casefold()
        if key not in seen:
            seen.add(key)
            result.append(value)
    return result


def _persist_result(
    state: ProjectState, plan: dict[str, Any], result: dict[str, Any]
) -> None:
    plan_dir = state.tool_plan_dir(_PLAN_ID)
    report = plan_dir / ("build_result_" + str(result.get("token") or "unknown") + ".json")
    log = state.log_dir / "build.jsonl"
    result["report_path"] = str(report)
    result["build_log"] = str(log)
    audit_errors: list[str] = []
    log_written = False
    try:
        _append_build_log(log, plan, result, report)
        log_written = True
    except Exception as exc:
        audit_errors.append("build log: " + str(exc))
        _mark_audit_uncertain(result, audit_errors)
    try:
        _write_json(report, result)
    except Exception as exc:
        audit_errors.append("result report: " + str(exc))
        _mark_audit_uncertain(result, audit_errors)
        if log_written:
            try:
                _append_build_log(log, plan, result, report, audit_update=True)
            except Exception as log_exc:
                audit_errors.append("build audit update: " + str(log_exc))
                _mark_audit_uncertain(result, audit_errors)


def _mark_audit_uncertain(result: dict[str, Any], errors: list[str]) -> None:
    result["audit_errors"] = list(errors)
    result["ok"] = False
    result["state_uncertain"] = True


def _append_build_log(
    log: Path,
    plan: dict[str, Any],
    result: dict[str, Any],
    report: Path,
    *,
    audit_update: bool = False,
) -> None:
    entry = {
        "at": time.time(),
        "plan_id": _PLAN_ID,
        "plan_hash": plan.get("plan_hash"),
        "token": result.get("token"),
        "ok": result.get("ok"),
        "built": result.get("built"),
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


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    write_json_atomic(path, payload)
