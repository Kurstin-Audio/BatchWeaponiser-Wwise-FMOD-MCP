"""Read-only, explicit-mode preparation for independent restore authorization.

This is not a public tool, a Token issuer or Studio proof.
Interrupted in-flight prefixes are a dedicated explicit kind, not automatic cleanup.
"""
from contextlib import ExitStack
from copy import deepcopy
import os
from pathlib import Path

from batchweaponiser.fmod.fmod_exclusive_file import _Windows
from batchweaponiser.fmod.fmod_failed_sync_recovery import _failed_assessment, _failed_receipt
from batchweaponiser.fmod.fmod_interrupted_sync_recovery import (
    INTERRUPTED_SETTLED_PREFIX, _interrupted_assessment, _interrupted_receipt,
    binding_saved_from_assessment)
from batchweaponiser.fmod.fmod_replacement_recovery import _completed_receipt
from batchweaponiser.fmod.fmod_source_sync import _chain, _hash, _root, analyze_source_trees
from batchweaponiser.fmod.fmod_source_sync_backup import _read_json, _state_location, verify_sync_backup
from batchweaponiser.fmod.fmod_source_sync_delta import compare_sync_tree_delta
from batchweaponiser.fmod.fmod_source_sync_recovery import recovery_binding


def inspect_sync_recovery(directory, journal_sha256, batch_report_sha256, *, recovery_kind):
    result = {"ok": False, "assessment": None, "assessment_sha256": None,
        "current": None, "outcome": None,
        "owning_report": None, "problems": [], "writes_may_have_applied": False,
        "token_issued": False, "public_apply_supported": False}
    try:
        if recovery_kind not in ("completed_batch", "failed_settled_prefix", INTERRUPTED_SETTLED_PREFIX):
            raise ValueError("an explicit supported recovery_kind is mandatory")
        failed = recovery_kind == "failed_settled_prefix"
        interrupted = recovery_kind == INTERRUPTED_SETTLED_PREFIX
        with ExitStack() as stack:
            root = _root(directory); bundle = verify_sync_backup(str(root), journal_sha256)
            preview = bundle["journal"]["preview"]; _state_location(str(root), preview)
            api = _Windows()
            parents = {parent for path in (root, Path(preview["source"]["root"]), Path(preview["destination"]["root"]))
                       for parent in (path, *path.parents)}
            for parent in sorted(parents, key=lambda p: (len(p.parts), str(p))):
                api.require_fixed_drive(parent); before = _chain(parent)
                handle = api.open(parent, directory=True); stack.callback(api.close, handle)
                if _chain(parent) != before: raise ValueError("recovery assessment ancestor changed")
            fd = api.descriptor(root / "batch.claim", write=True); stack.callback(os.close, fd)
            result["owning_report"] = _read_json(root / "batch-report.json", batch_report_sha256)

            def no_recovery():
                if any(p.name.casefold().startswith(("sync-recovery", "replacement-recovery-")) for p in root.iterdir()):
                    raise ValueError("prior recovery evidence needs separate reconciliation")

            def observe():
                trees = analyze_source_trees(preview["source"]["root"], preview["destination"]["root"],
                    preview["asset_subdir"], **preview["scan_limits"])
                return {side: trees[side] for side in ("source", "destination")}

            no_recovery()
            if interrupted:
                reader = _interrupted_receipt
            elif failed:
                reader = _failed_receipt
            else:
                reader = _completed_receipt
            saved = reader(root, journal_sha256, batch_report_sha256, preview)
            current = observe()
            result["current"] = deepcopy(current)
            failed_sha = None
            interrupted_assessment = None
            interrupted_sha = None
            bound = saved
            if interrupted:
                interrupted_assessment = _interrupted_assessment(
                    preview, saved, current, journal_sha256, batch_report_sha256)
                interrupted_sha = interrupted_assessment["assessment_sha256"]
                outcome = interrupted_assessment["outcome"]
                bound = binding_saved_from_assessment(saved, interrupted_assessment)
            else:
                outcome = compare_sync_tree_delta(preview, current["source"], current["destination"],
                    file_writes=saved["file_writes"], directory_writes=saved["directory_writes"], require_complete=not failed)
                result["outcome"] = deepcopy(outcome)
                if not outcome["filesystem_delta_verified"]:
                    raise ValueError("current trees differ from the owning batch receipts: " + "; ".join(outcome["problems"]))
                if failed:
                    failed_sha = _failed_assessment(preview, saved, current, journal_sha256, batch_report_sha256)["assessment_sha256"]
                elif current != {"source": saved["last_outcome"]["current_source"], "destination": saved["last_outcome"]["current_assets"]}:
                    raise ValueError("current trees differ from the exact completed outcome")
            result["outcome"] = deepcopy(outcome)
            binding = recovery_binding(preview, bound, journal_sha256, batch_report_sha256,
                failed_prefix=failed, interrupted_prefix=interrupted, assessment_sha256=interrupted_sha or failed_sha)
            body = {"schema": 1, "recovery_kind": recovery_kind, "directory": str(root),
                "journal_sha256": journal_sha256, "batch_report_sha256": batch_report_sha256,
                "preview": preview, "owning_report": saved, "current": current, "outcome": outcome,
                "executor_binding": binding, "recovery_sha256": _hash(binding),
                "failed_assessment_sha256": failed_sha,
                "interrupted_assessment": deepcopy(interrupted_assessment),
                "interrupted_assessment_sha256": interrupted_sha,
                "rollback_confirmed": False,
                "studio_verified": False, "metadata_verified": False, "public_apply_supported": False}
            if (verify_sync_backup(str(root), journal_sha256) != bundle
                    or reader(root, journal_sha256, batch_report_sha256, preview) != saved):
                raise ValueError("recovery assessment changed during handoff")
            latest = observe(); result["current"] = deepcopy(latest)
            if latest != current:
                result["outcome"] = compare_sync_tree_delta(preview, latest["source"], latest["destination"],
                    file_writes=saved["file_writes"], directory_writes=saved["directory_writes"], require_complete=not failed and not interrupted)
                raise ValueError("recovery filesystem changed during assessment handoff")
            no_recovery()
            result.update(ok=True, assessment=deepcopy(body), assessment_sha256=_hash(body))
    except Exception as exc:
        result.update(ok=False, assessment=None, assessment_sha256=None)
        result["problems"].append(str(exc) or type(exc).__name__)
    return result
