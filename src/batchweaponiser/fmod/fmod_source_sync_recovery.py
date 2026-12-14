"""Internal completed, settled-failure and interrupted-prefix inverses.

This is not a public MCP tool and does not invent digests from crash leftovers.
The trusted owner must enforce an independent recovery Token/lease and live
project/Metadata/consumer guards. No permissive callback default is provided.
Interrupted inverses retain unqualified in-flight residuals; no implicit replay.
"""
from contextlib import ExitStack
from copy import deepcopy
import os
from pathlib import Path
import re

from batchweaponiser.fmod.fmod_exclusive_file import ExclusiveWriteError, _Windows, restore_exclusive_replacement
from batchweaponiser.fmod.fmod_owned_removal import OwnedRemovalError, remove_owned_creation
from batchweaponiser.fmod.fmod_replacement_recovery import _completed_receipt
from batchweaponiser.fmod.fmod_failed_sync_recovery import _failed_assessment, _failed_receipt
from batchweaponiser.fmod.fmod_interrupted_sync_recovery import (
    INTERRUPTED_SETTLED_PREFIX, _interrupted_assessment, _interrupted_receipt,
    binding_saved_from_assessment, classify_in_flight_residuals, collect_residual_paths)
from batchweaponiser.fmod.fmod_source_sync import _chain, _hash, _read_file, _root, analyze_source_trees
from batchweaponiser.fmod.fmod_source_sync_backup import _copy_checked, _exclusive_json, _read_json, _state_location, verify_sync_backup
from batchweaponiser.fmod.fmod_source_sync_delta import _diff, _parent, compare_sync_tree_delta
from batchweaponiser.fmod.fmod_sync_recovery_delta import verify_original_content_and_layout, verify_reverse_step


class SyncRecoveryError(ValueError):
    def __init__(self, details):
        super().__init__("source-sync recovery failed at " + (details["failure_phase"] or details["phase"]))
        self.details = deepcopy(details)


def recovery_binding(preview, saved, journal_sha256, batch_report_sha256, *,
                     failed_prefix=False, interrupted_prefix=False, assessment_sha256=None):
    """Exact executor contract, shared with independent recovery preparation."""
    if failed_prefix and interrupted_prefix:
        raise ValueError("failed-prefix and interrupted-prefix recovery are distinct operations")
    prefix = failed_prefix or interrupted_prefix
    selected = saved["recovery_selected_steps"] if prefix else saved["steps"]
    binding = {"journal_sha256": journal_sha256, "batch_report_sha256": batch_report_sha256,
        "project_identity": preview["project_identity"], "steps": list(reversed(selected)),
        "file_writes": saved["file_writes"], "directory_writes": saved["directory_writes"],
        "authorization_binding_sha256": preview["authorization"]["binding_sha256"]}
    if failed_prefix:
        binding.update(recovery_kind="failed_settled_prefix", assessment_sha256=assessment_sha256,
            unexecuted_original_steps=saved["unexecuted_original_steps"], original_failure_phase=saved["failure_phase"])
    elif interrupted_prefix:
        binding.update(recovery_kind=INTERRUPTED_SETTLED_PREFIX, assessment_sha256=assessment_sha256,
            unexecuted_original_steps=saved["unexecuted_original_steps"],
            retained_settled_steps=saved.get("retained_settled_steps", []),
            residual_paths=saved.get("residual_paths", []),
            original_failure_phase=saved["failure_phase"], in_flight=saved["in_flight"])
    return deepcopy(binding)


def recover_completed_sync_batch(directory, journal_sha256, batch_report_sha256, *, check_safety):
    """Restore replacements and remove authenticated creations in strict reverse.

    Refuses partial/failed forward batches, previous single-item recoveries and
    any previous batch-recovery attempt. Guards receive the complete immutable
    binding/receipts and current step. Only literal True approves a stage.
    """
    return _recover_sync_batch(directory, journal_sha256, batch_report_sha256, check_safety=check_safety)


def recover_failed_sync_batch(directory, journal_sha256, batch_report_sha256, *, assessment_sha256, check_safety):
    """Explicit failed-prefix inverse; never a fallback from completed recovery.

    Requires the read-only assessment's exact fresh-state digest and a separately
    bound recovery Token/lease/actual lifecycle guards from the trusted owner.
    Does not resume the original synchronization or an interrupted inverse.
    """
    return _recover_sync_batch(directory, journal_sha256, batch_report_sha256, check_safety=check_safety,
        failed_prefix=True, assessment_sha256=assessment_sha256)


def recover_interrupted_sync_batch(directory, journal_sha256, batch_report_sha256, *, assessment_sha256, check_safety):
    """Explicit in-flight prefix inverse; never a fallback from settled recovery.

    Inverts only hash-authenticated completed prior steps that would not destroy
    unqualified in-flight residuals. Requires the interrupted assessment digest
    and a separately bound restore Token/lease. Does not invent receipts, delete
    destination-only files, or claim Studio/Metadata qualification.
    """
    return _recover_sync_batch(directory, journal_sha256, batch_report_sha256, check_safety=check_safety,
        interrupted_prefix=True, assessment_sha256=assessment_sha256)


def _recover_sync_batch(directory, journal_sha256, batch_report_sha256, *, check_safety,
                        failed_prefix=False, interrupted_prefix=False, assessment_sha256=None):
    report = {"schema": 1, "ok": False, "phase": "validate", "failure_phase": None,
        "directory": directory, "journal_sha256": journal_sha256, "batch_report_sha256": batch_report_sha256,
        "binding": None, "steps": [], "current_step": None, "step_results": [], "safety_backups": {},
        "before": None, "after": None, "full_diff": None, "original_diff": None,
        "error": None, "failure_details": None, "primitive_failure": None, "diagnostic_error": None,
        "report_errors": [], "event_hashes": {}, "writes_may_have_applied": False,
        "state_writes_may_have_applied": False, "state_uncertain": False, "claim_acquired": False,
        "handle_closure_pending": True, "handle_close_error": None, "rollback_confirmed": False,
        "public_apply_supported": False, "studio_verified": False, "metadata_verified": False,
        "original_content_and_layout_restored": False, "only_declared_filesystem_delta_verified": False,
        "recovery_kind": (INTERRUPTED_SETTLED_PREFIX if interrupted_prefix
            else "failed_settled_prefix" if failed_prefix else "completed_batch"),
        "failed_assessment": None, "interrupted_assessment": None,
        "unexecuted_original_steps": [], "retained_settled_steps": [],
        "in_flight_residual_retained": False}
    stack, root, owned, preview, current = ExitStack(), None, False, None, None
    prefix, sequence = "sync-recovery", 0
    interrupted = None
    def remember_signal(exc):
        nonlocal interrupted
        if not isinstance(exc, Exception) and interrupted is None:
            interrupted = exc
    try:
        try:
            api = _Windows()
            if not callable(check_safety): raise ValueError("trusted recovery lifecycle callback is mandatory")
            if failed_prefix and interrupted_prefix:
                raise ValueError("failed-prefix and interrupted-prefix recovery are distinct operations")
            if (failed_prefix or interrupted_prefix) and (
                    type(assessment_sha256) is not str or not re.fullmatch(r"[0-9a-f]{64}", assessment_sha256)):
                raise ValueError("the exact prefix assessment digest is mandatory")
            root = _root(directory); bundle = verify_sync_backup(str(root), journal_sha256)
            preview = bundle["journal"]["preview"]; _state_location(str(root), preview)
            parents = {parent for path in (root, Path(preview["source"]["root"]), Path(preview["destination"]["root"]))
                       for parent in (path, *path.parents)}
            for parent in sorted(parents, key=lambda p: (len(p.parts), str(p))):
                api.require_fixed_drive(parent); before = _chain(parent)
                pinned = api.open(parent, directory=True); stack.callback(api.close, pinned)
                if _chain(parent) != before: raise ValueError("recovery ancestor changed while pinning roots")
            # Shared with forward and single-item recovery: the held descriptor
            # excludes a live owner even though its report precedes handle close.
            claim = api.descriptor(root / "batch.claim", write=True); stack.callback(os.close, claim)
            if interrupted_prefix:
                read_receipt = _interrupted_receipt
            elif failed_prefix:
                read_receipt = _failed_receipt
            else:
                read_receipt = _completed_receipt
            saved = read_receipt(root, journal_sha256, batch_report_sha256, preview)
            if any(p.name.casefold().startswith((prefix, "replacement-recovery-")) for p in root.iterdir()):
                raise ValueError("prior recovery artifacts require explicit reconciliation, not replay")
            selected = saved["recovery_selected_steps"] if failed_prefix else (
                saved["ledger_settled_steps"] if interrupted_prefix else saved["steps"])
            # Interrupted inverse uses assessment-selected steps after residual classification.
            report["unexecuted_original_steps"] = deepcopy(saved.get("unexecuted_original_steps", []))
            if not interrupted_prefix:
                report["steps"] = deepcopy(list(reversed(selected)))
                binding = recovery_binding(preview, saved, journal_sha256, batch_report_sha256,
                    failed_prefix=failed_prefix, assessment_sha256=assessment_sha256)
                report["binding"] = deepcopy(binding); report["recovery_sha256"] = _hash(binding)

            def observe():
                fresh = analyze_source_trees(preview["source"]["root"], preview["destination"]["root"],
                    preview["asset_subdir"], **preview["scan_limits"])
                return {side: fresh[side] for side in ("source", "destination")}

            def record(phase, **values):
                nonlocal sequence
                report["phase"] = phase
                name = prefix + f"-event-{sequence:05d}.json"
                entry = {"sequence": sequence, "phase": phase, "recovery_sha256": report["recovery_sha256"], **deepcopy(values)}
                sequence += 1; report["event_hashes"][name] = _exclusive_json(root / name, entry)

            def guard(stage, step=None, primitive=None):
                report["phase"] = stage
                if check_safety(deepcopy({"stage": stage, "step": step, "primitive": primitive,
                        "binding": binding, "recovery_sha256": report["recovery_sha256"],
                        "preview": preview, "current": current, "step_results": report["step_results"]})) is not True:
                    raise ValueError("recovery lifecycle did not explicitly approve " + stage)

            def evidence():
                if verify_sync_backup(str(root), journal_sha256) != bundle:
                    raise ValueError("original backup bundle changed")
                if read_receipt(root, journal_sha256, batch_report_sha256, preview) != saved:
                    raise ValueError("owning batch evidence changed")
                if any(p.name.casefold().startswith("replacement-recovery-") for p in root.iterdir()):
                    raise ValueError("conflicting single-item recovery evidence appeared")
                for name, digest in report["event_hashes"].items(): _read_json(root / name, digest)
                for item in report["safety_backups"].values():
                    if _read_file(Path(item["path"]), {"bytes": item["observation"]["size"]}) != item["observation"]:
                        raise ValueError("recovery safety backup changed")

            def stable():
                if observe() != current: raise ValueError("source/Assets changed during recovery guard or persistence wait")

            if interrupted_prefix:
                current = observe()
                assessment = _interrupted_assessment(preview, saved, current, journal_sha256, batch_report_sha256)
                report["interrupted_assessment"] = deepcopy(assessment)
                if assessment["assessment_sha256"] != assessment_sha256:
                    raise ValueError("interrupted-prefix assessment is stale or belongs to different evidence")
                bound = binding_saved_from_assessment(saved, assessment)
                report["steps"] = deepcopy(list(reversed(bound["recovery_selected_steps"])))
                report["retained_settled_steps"] = deepcopy(assessment["retained_settled_steps"])
                report["in_flight_residual_retained"] = bool(assessment["residual_paths"])
                binding = recovery_binding(preview, bound, journal_sha256, batch_report_sha256,
                    interrupted_prefix=True, assessment_sha256=assessment_sha256)
                report["binding"] = deepcopy(binding); report["recovery_sha256"] = _hash(binding)

            guard("before_recovery")
            current = observe(); report["before"] = deepcopy(current)
            if interrupted_prefix:
                assessment = _interrupted_assessment(preview, saved, current, journal_sha256, batch_report_sha256)
                report["interrupted_assessment"] = deepcopy(assessment)
                if assessment["assessment_sha256"] != assessment_sha256:
                    raise ValueError("interrupted-prefix assessment is stale or belongs to different evidence")
            else:
                outcome = compare_sync_tree_delta(preview, current["source"], current["destination"],
                    file_writes=saved["file_writes"], directory_writes=saved["directory_writes"], require_complete=not failed_prefix)
                if not outcome["filesystem_delta_verified"]: raise ValueError("owning batch filesystem state no longer matches")
                if failed_prefix:
                    assessment = _failed_assessment(preview, saved, current, journal_sha256, batch_report_sha256)
                    report["failed_assessment"] = deepcopy(assessment)
                    if assessment["assessment_sha256"] != assessment_sha256:
                        raise ValueError("failed-prefix assessment is stale or belongs to different evidence")
                else:
                    terminal = saved["last_outcome"]
                    if current != {"source": terminal["current_source"], "destination": terminal["current_assets"]}:
                        raise ValueError("current trees differ from the exact durable completed outcome")
            evidence()
            report["phase"] = "claim_recovery"; report["state_writes_may_have_applied"] = True
            recovery_claim = api.descriptor(root / (prefix + ".claim"), write=True, create=True)
            stack.callback(os.close, recovery_claim); owned = report["claim_acquired"] = True
            os.fsync(recovery_claim); record("recovery_intent", binding=binding, before=current)
            # Back up every current file before the first inverse, including
            # creations that will be removed. Never copy audio into the repo.
            for step in report["steps"]:
                if step["action"] == "create_directory": continue
                report["current_step"] = deepcopy(step); guard("before_backup", step)
                evidence(); stable(); report["phase"] = "backup_current"
                relative = step["destination_relative"]
                backup_path = root / (prefix + f"-current-{step['index']:05d}.bin")
                observation = _copy_checked(Path(preview["destination"]["root"]) / relative,
                    backup_path, saved["file_writes"][relative])
                report["safety_backups"][relative] = {"path": str(backup_path), "observation": observation}
                record("current_backup_verified", step=step, backup=report["safety_backups"][relative])
            guard("before_inverse_batch"); evidence(); stable()
            original_backups = {item["destination_relative"]: item for item in bundle["journal"]["backups"]}
            for step in report["steps"]:
                report["current_step"] = deepcopy(step)
                record("inverse_intent", step=step, before=current)
                guard("before_inverse", step); evidence(); stable()
                relative, action = step["destination_relative"], step["action"]
                target = Path(preview["destination"]["root"]) / relative

                def primitive_record(entry):
                    record("primitive_phase", step=step, entry=entry)
                    if entry["phase"] in {"open_intent", "write_intent", "remove_open_intent", "remove_intent_under_lock"}:
                        guard("before_primitive_inverse", step, entry); evidence()
                        # Before opening the target a full deep scan is possible.
                        # Under its exclusive handle, target CAS is primitive-owned;
                        # full unrelated-tree drift is checked before the next step.
                        if entry["phase"] in {"open_intent", "remove_open_intent"}: stable()

                kwargs = {"record_phase": primitive_record,
                    "expected_parent_identity": current["destination"]["directory_identities"][relative.rpartition("/")[0]]}
                report["phase"] = "execute_inverse"; report["writes_may_have_applied"] = True
                try:
                    if action == "replace":
                        backup, safety = original_backups[relative], report["safety_backups"][relative]
                        result = restore_exclusive_replacement(str(root / backup["backup_file"]), str(target),
                            preview["destination"]["files"][relative], saved["file_writes"][relative],
                            original_backup_observation=backup["observation"], safety_backup_path=safety["path"],
                            safety_backup_observation=safety["observation"], **kwargs)
                    else:
                        is_directory = action == "create_directory"
                        if not is_directory:
                            safety = report["safety_backups"][relative]
                            kwargs.update(safety_backup_path=safety["path"], safety_backup_observation=safety["observation"])
                        result = remove_owned_creation(str(target), saved["directory_writes"][relative] if is_directory
                            else saved["file_writes"][relative]["identity"],
                            current["destination"]["directory_identities"][relative] if is_directory
                            else saved["file_writes"][relative], directory=is_directory, **kwargs)
                except BaseException as exc:
                    evidence = exc.__cause__ if isinstance(exc.__cause__, (OwnedRemovalError, ExclusiveWriteError)) else exc
                    report["primitive_failure"] = deepcopy(getattr(evidence, "details", None)); raise
                report["step_results"].append({"step": deepcopy(step), "result": deepcopy(result), "verified": False})
                record("inverse_result", step=step, result=result)
                guard("after_inverse", step); evidence()
                report["phase"] = "verify_inverse"; after = observe(); report["after"] = deepcopy(after)
                diff = verify_reverse_step(current, after, step, result, preview["destination"])
                report["step_results"][-1].update(verified=True, diff=diff)
                current = after; record("inverse_verified", step=step, after=after, diff=diff)
                evidence(); stable()
            report["current_step"] = None; guard("after_recovery"); evidence(); stable()
            if interrupted_prefix:
                inverted = {step["destination_relative"] for step in report["steps"]}
                remaining_files = {key: value for key, value in saved["file_writes"].items() if key not in inverted}
                remaining_dirs = {key: value for key, value in saved["directory_writes"].items() if key not in inverted}
                outcome = compare_sync_tree_delta(preview, current["source"], current["destination"],
                    file_writes=remaining_files, directory_writes=remaining_dirs, require_complete=False)
                in_flight_relative = saved["in_flight"]["step"]["destination_relative"]
                inverse_parents = {_parent(name) for name in inverted}
                allowed, refused = classify_in_flight_residuals(
                    outcome["problems"], in_flight_relative, extra_metadata_paths=inverse_parents)
                if refused:
                    raise ValueError("interrupted inverse left unexpected tree changes: " + "; ".join(refused))
                residuals = collect_residual_paths(preview, allowed, in_flight_relative)
                if residuals != list(report["interrupted_assessment"]["residual_paths"]):
                    raise ValueError("in-flight residuals changed during interrupted inverse")
                layout_restored = not residuals and not remaining_files and not remaining_dirs
                report["in_flight_residual_retained"] = bool(residuals)
                if layout_restored:
                    verify_original_content_and_layout(
                        {side: preview[side] for side in ("source", "destination")}, current)
            else:
                verify_original_content_and_layout({side: preview[side] for side in ("source", "destination")}, current)
                layout_restored = True
            report["after"] = deepcopy(current)
            report["full_diff"] = {side: _diff(report["before"][side], current[side]) for side in ("source", "destination")}
            report["original_diff"] = {side: _diff(preview[side], current[side]) for side in ("source", "destination")}
            record("recovery_verified", after=current, full_diff=report["full_diff"], original_diff=report["original_diff"])
            evidence(); stable()
            report.update(ok=True, phase="complete", original_content_and_layout_restored=layout_restored,
                only_declared_filesystem_delta_verified=True,
                state_uncertain=report["state_uncertain"] or (interrupted_prefix and not layout_restored))
        except BaseException as exc:
            remember_signal(exc)
            report["ok"] = False
            report["failure_phase"] = report["phase"]
            report["error"] = {"type": type(exc).__name__, "message": str(exc)}
            report["failure_details"] = deepcopy(getattr(exc, "details", None))
            report["state_uncertain"] = report["writes_may_have_applied"]
            if report["before"] is not None:
                try:
                    report["after"] = observe()
                    report["full_diff"] = {side: _diff(report["before"][side], report["after"][side]) for side in ("source", "destination")}
                    report["original_diff"] = {side: _diff(preview[side], report["after"][side]) for side in ("source", "destination")}
                except BaseException as diagnostic:
                    remember_signal(diagnostic)
                    report["diagnostic_error"] = str(diagnostic)
        finally:
            if owned:
                try:
                    report["persisted_report_sha256"] = _exclusive_json(root / (prefix + "-report.json"), deepcopy(report))
                    if report["ok"]:
                        report["phase"] = "verify_final_handoff"
                        # The final report write can wait too. Its pre-close
                        # snapshot alone is not a successful returned receipt.
                        evidence(); stable(); report["phase"] = "complete"
                except BaseException as exc:
                    remember_signal(exc)
                    report["report_errors"].append(str(exc))
                    if report["failure_phase"] is None:
                        report["failure_phase"] = ("verify_final_handoff" if report["phase"] == "verify_final_handoff" else "persist_final_report")
                    if report["error"] is None:
                        report["error"] = {"type": type(exc).__name__, "message": str(exc)}
                    report.update(ok=False, state_uncertain=report["state_uncertain"] or report["writes_may_have_applied"])
                    if report["failure_phase"] == "verify_final_handoff":
                        report.update(original_content_and_layout_restored=False, only_declared_filesystem_delta_verified=False)
                        try:
                            report["after"] = observe()
                            report["full_diff"] = {side: _diff(report["before"][side], report["after"][side]) for side in ("source", "destination")}
                            report["original_diff"] = {side: _diff(preview[side], report["after"][side]) for side in ("source", "destination")}
                        except BaseException as diagnostic:
                            remember_signal(diagnostic)
                            report["diagnostic_error"] = str(diagnostic)
                        try:
                            report["finalization_failure_sha256"] = _exclusive_json(root / (prefix + "-finalization-failure.json"), deepcopy(report))
                        except BaseException as failure_log:
                            remember_signal(failure_log)
                            report["report_errors"].append(str(failure_log))
    finally:
        try: stack.close(); report["handle_closure_pending"] = False
        except BaseException as exc:
            remember_signal(exc)
            report["handle_close_error"] = str(exc)
            if report["failure_phase"] is None: report["failure_phase"] = "close_recovery_handles"
            if report["error"] is None:
                report["error"] = {"type": type(exc).__name__, "message": str(exc)}
            report.update(ok=False, state_uncertain=True)
    if interrupted is not None:
        # Do not turn cancellation into a normal return or a generic ValueError.
        # Finalized inverse effects remain available to the owning lifecycle.
        raise interrupted from SyncRecoveryError(report)
    if not report["ok"]: raise SyncRecoveryError(report)
    return report
