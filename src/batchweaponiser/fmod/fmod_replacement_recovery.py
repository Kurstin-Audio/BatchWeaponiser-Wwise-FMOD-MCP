"""Internal single-replacement recovery after a completed source-sync batch.

No public MCP entry point. The owning lifecycle must supply a separately bound
recovery Token/lease and actual Studio/Metadata/external guards. This is not
batch reverse/crash recovery and never removes files or directories.
"""
from contextlib import ExitStack
from copy import deepcopy
import os
from pathlib import Path

from batchweaponiser.fmod.fmod_exclusive_file import ExclusiveWriteError, _Windows, restore_exclusive_replacement
from batchweaponiser.fmod.fmod_source_sync import _chain, _hash, _recheck_tree, _root, analyze_source_trees
from batchweaponiser.fmod.fmod_source_sync_backup import _copy_checked, _exclusive_json, _read_json, _state_location, verify_sync_backup
from batchweaponiser.fmod.fmod_source_sync_delta import _diff, compare_sync_tree_delta


class ReplacementRecoveryError(ValueError):
    def __init__(self, details):
        super().__init__("replacement recovery failed at " + (details["failure_phase"] or details["phase"]))
        self.details = deepcopy(details)


def _completed_receipt(root, journal_hash, report_hash, preview):
    # Completed and failed recovery must authenticate the same exact trace.
    from batchweaponiser.fmod.fmod_failed_sync_recovery import _settled_receipt
    return _settled_receipt(root, journal_hash, report_hash, preview, failed=False)


def recover_sync_replacement(directory, journal_sha256, batch_report_sha256,
                             destination_relative, *, check_safety):
    """Restore one exact original replacement, preserving a verified redo backup.

    check_safety is trusted lifecycle code, not model-supplied JavaScript or a
    boolean acknowledgement. It must bind this recovery operation independently
    to the project/lease/Token/Metadata and all potentially affected consumers.
    """
    report = {"schema": 1, "ok": False, "phase": "validate", "failure_phase": None,
        "error": None, "failure_details": None, "directory": directory, "journal_sha256": journal_sha256,
        "batch_report_sha256": batch_report_sha256, "destination_relative": destination_relative,
        "binding": None, "safety_backup": None, "primitive": None, "primitive_failure": None,
        "before": None, "after": None, "full_diff": None, "diagnostic_error": None,
        "event_hashes": {}, "report_errors": [], "writes_may_have_applied": False,
        "state_writes_may_have_applied": False, "state_uncertain": False,
        "replacement_content_restored": False, "only_declared_filesystem_delta_verified": False,
        "rollback_confirmed": False, "studio_verified": False, "metadata_verified": False,
        "public_apply_supported": False, "handle_closure_pending": True, "handle_close_error": None,
        "interruption": None}
    stack, root, owned, preview = ExitStack(), None, False, None
    sequence = 0
    interrupted = None
    def remember_signal(exc, phase):
        nonlocal interrupted
        if not isinstance(exc, Exception) and interrupted is None:
            interrupted = exc
            report["interruption"] = {"phase": phase, "type": type(exc).__name__, "message": str(exc)}
    try:
        try:
            api = _Windows()
            if not callable(check_safety): raise ValueError("trusted recovery lifecycle callback is mandatory")
            root = _root(directory)
            bundle = verify_sync_backup(str(root), journal_sha256)
            preview = bundle["journal"]["preview"]
            _state_location(str(root), preview)
            parents = {parent for path in (root, Path(preview["source"]["root"]), Path(preview["destination"]["root"]))
                       for parent in (path, *path.parents)}
            for parent in sorted(parents, key=lambda p: (len(p.parts), str(p))):
                api.require_fixed_drive(parent)
                before = _chain(parent)
                handle = api.open(parent, directory=True); stack.callback(api.close, handle)
                if _chain(parent) != before: raise ValueError("recovery ancestor changed while acquiring handles")
            # The durable report precedes batch-handle closure. This exclusive
            # open also proves the original batch no longer holds its claim.
            claim = api.descriptor(root / "batch.claim", write=True); stack.callback(os.close, claim)
            saved = _completed_receipt(root, journal_sha256, batch_report_sha256, preview)
            if any(p.name.casefold().startswith("sync-recovery") for p in root.iterdir()):
                raise ValueError("batch recovery evidence exists; single-item recovery cannot bypass it")
            rows = [r for r in bundle["journal"]["backups"] if r["destination_relative"] == destination_relative]
            if len(rows) != 1: raise ValueError("only an exact original replacement can be recovered")
            backup = rows[0]
            target = Path(preview["destination"]["root"]) / destination_relative
            original = preview["destination"]["files"][destination_relative]
            applied = saved["file_writes"][destination_relative]
            binding = {"journal_sha256": journal_sha256, "batch_report_sha256": batch_report_sha256,
                "project_identity": preview["project_identity"], "destination_relative": destination_relative,
                "original": original, "applied": applied, "backup": backup}
            report["binding"] = deepcopy(binding)
            report["recovery_sha256"] = _hash(binding)
            prefix = "replacement-recovery-" + _hash({"target": destination_relative})

            def record(phase, **values):
                nonlocal sequence
                report["phase"] = phase
                event = {"sequence": sequence, "phase": phase, "recovery_sha256": report["recovery_sha256"], **deepcopy(values)}
                name = prefix + f"-{sequence:05d}.json"; sequence += 1
                report["event_hashes"][name] = _exclusive_json(root / name, event)

            def guard(phase):
                report["phase"] = phase
                if check_safety(deepcopy({"stage": phase, "binding": binding,
                    "recovery_sha256": report["recovery_sha256"], "before": report["before"]})) is not True:
                    raise ValueError("recovery lifecycle did not explicitly approve " + phase)

            def observe():
                return analyze_source_trees(preview["source"]["root"], preview["destination"]["root"],
                    preview["asset_subdir"], **preview["scan_limits"])

            def recheck_evidence():
                if verify_sync_backup(str(root), journal_sha256) != bundle:
                    raise ValueError("original backup bundle changed")
                if _completed_receipt(root, journal_sha256, batch_report_sha256, preview) != saved:
                    raise ValueError("owning batch receipt changed")
                for name, digest in report["event_hashes"].items(): _read_json(root / name, digest)

            guard("before_recovery")
            report["before"] = observe()
            outcome = compare_sync_tree_delta(preview, report["before"]["source"], report["before"]["destination"],
                file_writes=saved["file_writes"], directory_writes=saved["directory_writes"])
            if not outcome["filesystem_delta_verified"]: raise ValueError("completed batch filesystem state no longer matches")
            if any(p.name.casefold().startswith(prefix) for p in root.iterdir()):
                raise ValueError("prior recovery evidence exists; no replay or implicit crash resume")
            report["phase"] = "claim_recovery"; report["state_writes_may_have_applied"] = True
            recovery_claim = api.descriptor(root / (prefix + ".claim"), write=True, create=True)
            stack.callback(os.close, recovery_claim); owned = True; os.fsync(recovery_claim)
            record("recovery_intent", binding=binding, before=report["before"])
            report["phase"] = "backup_current"
            safety_path = root / (prefix + "-current.bin")
            safety = _copy_checked(target, safety_path, applied)
            report["safety_backup"] = {"path": str(safety_path), "observation": safety}
            record("current_backup_verified", backup=report["safety_backup"])
            guard("before_restore")
            recheck_evidence()
            if observe() != report["before"]:
                raise ValueError("source/Assets content changed after recovery preparation or guard wait")
            _recheck_tree(report["before"]["source"]); _recheck_tree(report["before"]["destination"])

            def primitive_record(entry):
                record("primitive_phase", entry=entry)
                if entry["phase"] in {"open_intent", "write_intent"}:
                    guard("before_primitive_restore")
                    # While the file is exclusively open, whole-tree readers
                    # cannot reopen it. The primitive owns the final file CAS;
                    # the lifecycle callback owns Studio/Metadata guards.

            report["phase"] = "restore_replacement"; report["writes_may_have_applied"] = True
            try:
                report["primitive"] = restore_exclusive_replacement(str(root / backup["backup_file"]), str(target),
                    original, applied, original_backup_observation=backup["observation"],
                    safety_backup_path=str(safety_path), safety_backup_observation=safety,
                    expected_parent_identity=report["before"]["destination"]["directory_identities"][destination_relative.rpartition("/")[0]],
                    record_phase=primitive_record)
            except BaseException as exc:
                evidence = exc.__cause__ if isinstance(exc.__cause__, ExclusiveWriteError) else exc
                report["primitive_failure"] = deepcopy(getattr(evidence, "details", None)); raise
            guard("after_restore")
            recheck_evidence()
            report["after"] = observe()
            report["full_diff"] = {side: _diff(report["before"][side], report["after"][side]) for side in ("source", "destination")}
            wanted = deepcopy(report["before"]["destination"])
            actual = report["after"]["destination"]["files"][destination_relative]
            if actual != report["primitive"]["after_close_observation"]:
                raise ValueError("target changed after primitive recovery")
            wanted["files"][destination_relative] = actual
            wanted["tree_sha256"] = _hash({k: v for k, v in wanted.items() if k != "tree_sha256"})
            if report["after"]["source"] != report["before"]["source"] or report["after"]["destination"] != wanted:
                raise ValueError("recovery changed or raced with undeclared filesystem state")
            record("replacement_verified", after=report["after"], full_diff=report["full_diff"])
            recheck_evidence()
            if observe() != report["after"]:
                raise ValueError("source/Assets content changed during final evidence persistence")
            _recheck_tree(report["after"]["source"]); _recheck_tree(report["after"]["destination"])
            report.update(ok=True, phase="complete", replacement_content_restored=True,
                          only_declared_filesystem_delta_verified=True)
        except BaseException as exc:
            remember_signal(exc, report["phase"])
            report["ok"] = False
            report["failure_phase"] = report["phase"]
            report["error"] = {"type": type(exc).__name__, "message": str(exc)}
            report["failure_details"] = deepcopy(getattr(exc, "details", None))
            report["state_uncertain"] = report["writes_may_have_applied"]
            if preview is not None and report["before"] is not None:
                try:
                    report["after"] = observe()
                    report["full_diff"] = {side: _diff(report["before"][side], report["after"][side]) for side in ("source", "destination")}
                except BaseException as diagnostic:
                    remember_signal(diagnostic, "diagnostic_readback")
                    report["diagnostic_error"] = str(diagnostic)
        finally:
            if owned:
                handoff_started = False
                try:
                    report["persisted_report_sha256"] = _exclusive_json(root / (prefix + "-report.json"), deepcopy(report))
                    if report["ok"]:
                        handoff_started = True
                        # Publication may block. Requalify safety and the exact
                        # observed trees before handing a successful receipt back.
                        try: guard("after_restore")
                        finally: report["phase"] = "verify_final_handoff"
                        recheck_evidence()
                        if observe() != report["after"]:
                            raise ValueError("source/Assets changed during final recovery report publication")
                        _recheck_tree(report["after"]["source"]); _recheck_tree(report["after"]["destination"])
                        report["phase"] = "complete"
                except BaseException as exc:
                    failed_phase = "verify_final_handoff" if handoff_started else "persist_final_report"
                    remember_signal(exc, failed_phase)
                    report["report_errors"].append(str(exc))
                    if report["failure_phase"] is None: report["failure_phase"] = failed_phase
                    if report["error"] is None: report["error"] = {"type": type(exc).__name__, "message": str(exc)}
                    report.update(ok=False, state_uncertain=report["writes_may_have_applied"],
                        replacement_content_restored=False, only_declared_filesystem_delta_verified=False)
                    if handoff_started:
                        try:
                            report["after"] = observe()
                            report["full_diff"] = {side: _diff(report["before"][side], report["after"][side])
                                for side in ("source", "destination")}
                        except BaseException as diagnostic:
                            remember_signal(diagnostic, "diagnostic_readback")
                            report["diagnostic_error"] = str(diagnostic)
                        try:
                            report["finalization_failure_sha256"] = _exclusive_json(
                                root / (prefix + "-finalization-failure.json"), deepcopy(report))
                        except BaseException as failure_log:
                            remember_signal(failure_log, "persist_finalization_failure")
                            report["report_errors"].append(str(failure_log))
    finally:
        try:
            stack.close(); report["handle_closure_pending"] = False
        except BaseException as exc:
            remember_signal(exc, "close_recovery_handles")
            if report["failure_phase"] is None: report["failure_phase"] = "close_recovery_handles"
            if report["error"] is None: report["error"] = {"type": type(exc).__name__, "message": str(exc)}
            report["handle_close_error"] = str(exc)
            report.update(ok=False, state_uncertain=True, replacement_content_restored=False,
                only_declared_filesystem_delta_verified=False)
    if interrupted is not None: raise interrupted from ReplacementRecoveryError(report)
    if not report["ok"]: raise ReplacementRecoveryError(report)
    return report
