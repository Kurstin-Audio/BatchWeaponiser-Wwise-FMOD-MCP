"""Internal ordered filesystem executor, not a public FMOD synchronization tool.

Trusted caller MUST enforce single-use Token/project lock, Metadata and Studio
consumer guards through check_safety. This callback is not model-supplied code.
No automatic batch rollback/resume: completed effects and partial failures are
retained for separately authenticated, conflict-aware recovery.
"""
from __future__ import annotations

from contextlib import ExitStack
from copy import deepcopy
import os
from pathlib import Path
from typing import Callable

from batchweaponiser.fmod.fmod_exclusive_directory import ExclusiveDirectoryError, create_exclusive_directory
from batchweaponiser.fmod.fmod_exclusive_file import ExclusiveWriteError, _Windows, write_exclusive_file
from batchweaponiser.fmod.fmod_source_sync import _chain, _hash, _recheck_tree, _root, analyze_source_trees
from batchweaponiser.fmod.fmod_source_sync_backup import _exclusive_json, _read_json, _state_location, verify_sync_backup
from batchweaponiser.fmod.fmod_source_sync_delta import compare_sync_tree_delta


class SyncExecutionError(ValueError):
    def __init__(self, details):
        super().__init__("source-sync batch failed at " + (details["failure_phase"] or details["phase"]))
        self.details = deepcopy(details)


def _steps(preview):
    scope = preview["authorization"]["scope"]
    # Scope is independently validated, never inferred from current disk state.
    result = [{"action": "create_directory", "destination_relative": name}
        for name in sorted(scope["create_directories"], key=lambda name: (name.count("/"), name))]
    result.extend(deepcopy(sorted(scope["files"], key=lambda row: row["destination_relative"])))
    return [{"index": index, **step} for index, step in enumerate(result)]


def execute_sync_filesystem_batch(directory: str, journal_sha256: str, *,
                                   check_safety: Callable[[dict], bool]) -> dict:
    """Execute a hash-pinned prepared bundle once, with whole-tree prefix checks.

    check_safety receives isolated evidence before the batch and every step, and
    after every step/batch; it must explicitly return True, or execution stops.
    Its acceptance is NOT reported as Studio qualification. Caller must supply
    actual guards, not a permissive stub, before using any real project.
    """
    report = {"schema": 1, "ok": False, "phase": "validate", "failure_phase": None,
        "directory": directory, "journal_sha256": journal_sha256, "error": None,
        "steps": [], "step_results": [], "current_step": None, "file_writes": {}, "directory_writes": {},
        "last_outcome": None, "diagnostic_outcome": None, "diagnostic_error": None,
        "primitive_failure": None, "safety_failure": None, "report_errors": [], "writes_may_have_applied": False,
        "state_writes_may_have_applied": False, "state_uncertain": False,
        "claim_acquired": False, "rollback_confirmed": False,
        "public_apply_supported": False, "studio_verified": False, "metadata_verified": False,
        "full_sync_filesystem_postcondition_verified": False, "event_count": 0,
        "handle_closure_pending": True, "handle_close_error": None, "event_hashes": {}}
    preview = None
    root = None
    owned = False
    sequence = 0
    interrupted = None
    def remember_signal(exc):
        nonlocal interrupted
        if not isinstance(exc, Exception) and interrupted is None:
            interrupted = exc
    # Final report must be attempted while state-directory handles remain held.
    stack = ExitStack()
    try:
        try:
            api = _Windows()
            if not callable(check_safety): raise ValueError("trusted lifecycle safety callback is mandatory")
            root = _root(directory)
            bundle = verify_sync_backup(str(root), journal_sha256)
            preview = deepcopy(bundle["journal"]["preview"])
            _state_location(str(root), preview)
            report["steps"] = _steps(preview)
            binding = {"journal_sha256": journal_sha256, "steps": report["steps"],
                "authorization_binding_sha256": preview["authorization"]["binding_sha256"],
                "project_identity": preview["project_identity"]}
            report["execution_sha256"] = _hash(binding)
            source, assets = Path(preview["source"]["root"]), Path(preview["destination"]["root"])
            # Pin state and both roots (not all children) throughout the batch.
            parents = {parent for path in (root, source, assets) for parent in (path, *path.parents)}
            for parent in sorted(parents, key=lambda path: (len(path.parts), str(path))):
                api.require_fixed_drive(parent)
                before = _chain(parent)
                pinned = api.open(parent, directory=True)
                stack.callback(api.close, pinned)
                if _chain(parent) != before: raise ValueError("batch ancestor changed while acquiring handles")
            if verify_sync_backup(str(root), journal_sha256) != bundle:
                raise ValueError("backup bundle changed while pinning roots")

            def guard(stage, step=None, primitive=None):
                report["phase"] = stage
                context = {"stage": stage, "step": step, "binding": binding,
                    "execution_sha256": report["execution_sha256"], "preview": preview,
                    "file_writes": report["file_writes"], "directory_writes": report["directory_writes"],
                    "primitive": primitive}
                try:
                    accepted = check_safety(deepcopy(context))
                except BaseException as exc:
                    report["safety_failure"] = deepcopy(getattr(exc, "details", None))
                    raise
                if accepted is not True:
                    raise ValueError("lifecycle safety callback did not explicitly approve " + stage)

            def observe(*, complete=False):
                fresh = analyze_source_trees(str(source), str(assets), preview["asset_subdir"], **preview["scan_limits"])
                return compare_sync_tree_delta(preview, fresh["source"], fresh["destination"],
                    file_writes=report["file_writes"], directory_writes=report["directory_writes"], require_complete=complete)

            def record(phase, **details):
                nonlocal sequence
                report["phase"] = phase
                entry = {"sequence": sequence, "phase": phase, "execution_sha256": report["execution_sha256"], **deepcopy(details)}
                # Increment even on failed persistence; never overwrite/reuse a
                # partial record or someone else's pre-existing file.
                name = f"batch-event-{sequence:05d}.json"; sequence += 1
                report["event_hashes"][name] = _exclusive_json(root / name, entry)
                report["event_count"] = sequence

            def verify_events():
                for name, digest in report["event_hashes"].items():
                    _read_json(root / name, digest)

            def require_outcome(complete=False):
                result = observe(complete=complete)
                report["last_outcome"] = result
                if not result["filesystem_delta_verified"]:
                    raise ValueError("source-sync whole-tree postcondition failed: " + "; ".join(result["problems"]))
                return result

            guard("before_batch")
            require_outcome()
            if any(path.name.startswith("batch") for path in root.iterdir()):
                raise ValueError("prepared bundle contains prior batch artifacts; no replay/resume or overwrite")
            # Permanent exclusive sentinel: the same prepared bundle cannot be
            # replayed or implicitly resumed, including after process death.
            report["phase"] = "claim_batch"
            report["state_writes_may_have_applied"] = True
            claim = api.descriptor(root / "batch.claim", write=True, create=True)
            stack.callback(os.close, claim)
            owned = report["claim_acquired"] = True
            os.fsync(claim)
            record("batch_intent", binding=binding)
            for step in report["steps"]:
                report["current_step"] = deepcopy(step)
                record("step_intent", step=step)
                guard("before_step", step)
                verify_events()
                report["phase"] = "verify_backup_before_step"
                if verify_sync_backup(str(root), journal_sha256) != bundle:
                    raise ValueError("backup bundle changed before step")
                current = require_outcome()
                record("step_precondition", step=step, outcome=current)
                # Logging or lifecycle checks may have waited: recheck both
                # trees after them, not merely the immediately written file.
                _recheck_tree(current["current_source"])
                _recheck_tree(current["current_assets"])
                relative = step["destination_relative"]
                target = assets / relative
                parent = relative.rpartition("/")[0]

                def primitive_record(entry):
                    record("primitive_phase", step=step, entry=entry)
                    if entry["phase"] in {"create_intent", "open_intent", "write_intent"}:
                        guard("before_primitive_write", step, entry)

                kwargs = {"record_phase": primitive_record,
                    "expected_parent_identity": current["current_assets"]["directory_identities"][parent]}
                report["phase"] = "execute_step"
                # Unknown primitive exceptions must not claim zero effects.
                report["writes_may_have_applied"] = True
                try:
                    if step["action"] == "create_directory":
                        result = create_exclusive_directory(str(target), **kwargs)
                        report["directory_writes"][relative] = deepcopy(result["after_close_identity"])
                    else:
                        if step["action"] == "replace":
                            saved = next(item for item in bundle["journal"]["backups"] if item["destination_relative"] == relative)
                            kwargs.update(backup_path=str(root / saved["backup_file"]), backup_observation=saved["observation"])
                        result = write_exclusive_file(str(source / step["source_relative"]), str(target),
                            preview["source"]["files"][step["source_relative"]],
                            current["current_assets"]["files"].get(relative), **kwargs)
                        report["file_writes"][relative] = deepcopy(result["after_close_observation"])
                except BaseException as exc:
                    evidence = exc.__cause__ if isinstance(exc.__cause__, (ExclusiveWriteError, ExclusiveDirectoryError)) else exc
                    report["primitive_failure"] = deepcopy(getattr(evidence, "details", None))
                    raise
                report["step_results"].append({"step": deepcopy(step), "result": deepcopy(result)})
                record("step_result", step=step, result=result)
                guard("after_step", step)
                report["phase"] = "verify_step"
                current = require_outcome()
                record("step_verified", step=step, outcome=current)
            guard("after_batch")
            report["phase"] = "verify_final"
            verify_events()
            if verify_sync_backup(str(root), journal_sha256) != bundle:
                raise ValueError("backup bundle changed before final verification")
            final = require_outcome(complete=True)
            record("batch_verified", outcome=final)
            verify_events()
            _recheck_tree(final["current_source"])
            _recheck_tree(final["current_assets"])
            report.update(ok=True, phase="complete", full_sync_filesystem_postcondition_verified=True)
        except BaseException as exc:
            remember_signal(exc)
            report["ok"] = False
            report["failure_phase"] = report["phase"]
            if report["safety_failure"] is None:
                report["safety_failure"] = deepcopy(getattr(exc, "details", None))
            report["error"] = {"type": type(exc).__name__, "message": str(exc)}
            report["state_uncertain"] = report["writes_may_have_applied"]
            # Use the initially verified in-memory preview for diagnostics, even
            # if the backup journal was subsequently damaged. Never trust a new
            # hash over damaged evidence, or invent a successful writer receipt.
            if preview is not None:
                try:
                    fresh = analyze_source_trees(preview["source"]["root"], preview["destination"]["root"],
                        preview["asset_subdir"], **preview["scan_limits"])
                    report["diagnostic_outcome"] = compare_sync_tree_delta(preview, fresh["source"], fresh["destination"],
                        file_writes=report["file_writes"], directory_writes=report["directory_writes"], require_complete=False)
                except BaseException as diagnostic_error:
                    remember_signal(diagnostic_error)
                    report["diagnostic_error"] = {"type": type(diagnostic_error).__name__, "message": str(diagnostic_error)}
        finally:
            if owned:
                try:
                    # Return the digest of the actual durable pre-close report.
                    # Recovery must receive this owning receipt, not hash a
                    # possibly changed report to manufacture new authority.
                    report["persisted_report_sha256"] = _exclusive_json(root / "batch-report.json", deepcopy(report))
                except BaseException as exc:
                    remember_signal(exc)
                    report["report_errors"].append({"type": type(exc).__name__, "message": str(exc)})
                    if report["failure_phase"] is None: report["failure_phase"] = "persist_final_report"
                    if report["error"] is None:
                        report["error"] = {"type": type(exc).__name__, "message": str(exc)}
                    report.update(ok=False, state_uncertain=report["writes_may_have_applied"])
    finally:
        # The on-disk report explicitly precedes root-handle closure. If closure
        # itself fails, return the full error instead of trying to write into a
        # now-unpinned path or letting a generic exception hide prior effects.
        try:
            stack.close()
            report["handle_closure_pending"] = False
        except BaseException as exc:
            remember_signal(exc)
            report["handle_close_error"] = {"type": type(exc).__name__, "message": str(exc)}
            if report["failure_phase"] is None: report["failure_phase"] = "close_batch_handles"
            if report["error"] is None:
                report["error"] = {"type": type(exc).__name__, "message": str(exc)}
            report.update(ok=False, state_uncertain=True)
    if interrupted is not None:
        # Preserve cancellation/exit semantics and the exact signal instance.
        # The cause carries finalized evidence even when a signal disallows
        # attaching arbitrary attributes or report publication was interrupted.
        raise interrupted from SyncExecutionError(report)
    if not report["ok"]: raise SyncExecutionError(report)
    return report
