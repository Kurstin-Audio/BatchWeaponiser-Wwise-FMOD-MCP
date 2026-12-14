"""Independent recovery Metadata snapshots and exact inverse-context guards.

Never edits Metadata or replaces the original forward snapshot. A fresh clean
baseline preserves, but does not approve, changes made since the forward run.
Actual Studio consumer/import attribution remains a separate mandatory gate.
"""
from contextlib import ExitStack
from copy import deepcopy
from pathlib import Path
import re
import secrets

from batchweaponiser.fmod.fmod_failed_sync_recovery import _failed_receipt
from batchweaponiser.fmod.fmod_interrupted_sync_recovery import (
    INTERRUPTED_SETTLED_PREFIX, _interrupted_receipt, binding_saved_from_assessment)
from batchweaponiser.fmod.fmod_replacement_recovery import _completed_receipt
from batchweaponiser.fmod.fmod_source_sync import _hash, _read_file, _root
from batchweaponiser.fmod.fmod_source_sync_backup import _copy_checked, _exclusive_json, _read_json, _state_location, verify_sync_backup
from batchweaponiser.fmod.fmod_source_sync_delta import _diff, validate_sync_tree
from batchweaponiser.fmod.fmod_source_sync_guard import SyncGuardError, _pin_state, read_sync_guard_state, verify_sync_guard
from batchweaponiser.fmod.fmod_source_sync_recovery import recovery_binding
from batchweaponiser.fmod.fmod_sync_recovery_assessment import inspect_sync_recovery


def _prefix(guard_id):
    if type(guard_id) is not str or not re.fullmatch(r"[0-9a-f]{32}", guard_id):
        raise ValueError("exact recovery guard id is mandatory")
    return "restore-guard-" + guard_id


def _prior_delta(forward, current):
    return {"metadata": _diff(forward["metadata"], current["metadata"]),
        "project_file_before": forward["project_file"], "project_file_after": current["project_file"],
        "pending_before": forward["pending"], "pending_after": current["pending"]}


def prepare_sync_recovery_guard(adapter, directory, journal_sha256, batch_report_sha256, *,
                                recovery_kind, forward_guard_sha256):
    """Save a new complete clean Metadata snapshot; no Token or project writes."""
    guard_id = secrets.token_hex(16); prefix = _prefix(guard_id)
    result = {"ok": False, "phase": "validate", "recovery_guard_id": guard_id,
        "guard_sha256": None, "assessment": None, "baseline": None, "prior_changes": None,
        "last_observation": None, "baseline_diff": None, "last_filesystem_assessment": None,
        "snapshots": [], "error": None, "report_errors": [], "project_writes_performed": False,
        "state_writes_may_have_applied": False, "token_issued": False, "public_apply_supported": False}
    root, owned = None, False
    try:
        with ExitStack() as stack:
            root = _root(directory); _pin_state(root, stack)
            assessment = inspect_sync_recovery(str(root), journal_sha256, batch_report_sha256, recovery_kind=recovery_kind)
            if not assessment["ok"]: raise ValueError("; ".join(assessment["problems"]))
            result["assessment"] = assessment
            body = assessment["assessment"]; identity = body["preview"]["project_identity"]
            forward = verify_sync_guard(str(root), forward_guard_sha256, journal_sha256)
            result["phase"] = "read_recovery_baseline"
            baseline = read_sync_guard_state(adapter, identity); result["baseline"] = baseline
            result["prior_changes"] = _prior_delta(forward["baseline"], baseline)
            result["phase"] = "snapshot_intent"; result["state_writes_may_have_applied"] = True
            _exclusive_json(root / (prefix + "-intent.json"), deepcopy(result)); owned = True
            try:
                for index, (relative, observation) in enumerate(baseline["metadata"]["files"].items()):
                    result["phase"] = "snapshot_metadata"
                    item = {"relative": relative, "file": prefix + f"-metadata-{index:05d}.bin", "observation": None}
                    result["snapshots"].append(item)
                    item["observation"] = _copy_checked(Path(baseline["metadata"]["root"]) / relative,
                        root / item["file"], observation)

                def fresh():
                    try: result["last_observation"] = read_sync_guard_state(adapter, identity)
                    except SyncGuardError as exc: result["last_observation"] = exc.details; raise
                    finally:
                        current = result["last_observation"]
                        if current is not None and current.get("metadata") is not None:
                            result["baseline_diff"] = _prior_delta(baseline, current)
                    if result["last_observation"] != baseline:
                        raise ValueError("recovery Metadata/live state changed during preparation")
                    if verify_sync_guard(str(root), forward_guard_sha256, journal_sha256) != forward:
                        raise ValueError("original forward Metadata evidence changed")
                    result["last_filesystem_assessment"] = inspect_sync_recovery(str(root), journal_sha256, batch_report_sha256, recovery_kind=recovery_kind)
                    if result["last_filesystem_assessment"] != assessment:
                        raise ValueError("recovery filesystem assessment changed during preparation")

                fresh(); result["phase"] = "persist_recovery_guard"
                journal = {"schema": 1, "guard_id": guard_id, "assessment": assessment["assessment"],
                    "assessment_sha256": assessment["assessment_sha256"], "forward_guard_sha256": forward_guard_sha256,
                    "baseline": baseline, "prior_changes": result["prior_changes"],
                    "snapshots": result["snapshots"], "metadata_allowances": []}
                result["guard_sha256"] = _exclusive_json(root / (prefix + "-journal.json"), journal)
                verify_sync_recovery_guard(str(root), guard_id, result["guard_sha256"])
                fresh(); result.update(ok=True, phase="prepared")
            except Exception as exc:
                result.update(ok=False, error={"type": type(exc).__name__, "message": str(exc), "details": deepcopy(getattr(exc, "details", None))})
            finally:
                if owned:
                    try:
                        _exclusive_json(root / (prefix + "-report.json"), result)
                        if result["ok"]: fresh()
                    except Exception as exc:
                        result.update(ok=False, error={"type": type(exc).__name__, "message": str(exc), "details": deepcopy(getattr(exc, "details", None))})
                        result["report_errors"].append(str(exc))
                        try: _exclusive_json(root / (prefix + "-finalization-failure.json"), result)
                        except Exception as final_error: result["report_errors"].append(str(final_error))
    except Exception as exc:
        result.update(ok=False, error={"type": type(exc).__name__, "message": str(exc), "details": deepcopy(getattr(exc, "details", None))})
    if not result["ok"]: raise SyncGuardError(result)
    return result


def verify_sync_recovery_guard(directory, guard_id, guard_sha256):
    """Verify immutable evidence; does not require pre-inverse trees after writes."""
    root = _root(directory); prefix = _prefix(guard_id)
    journal = _read_json(root / (prefix + "-journal.json"), guard_sha256)
    if (set(journal) != {"schema", "guard_id", "assessment", "assessment_sha256", "forward_guard_sha256",
            "baseline", "prior_changes", "snapshots", "metadata_allowances"}
            or type(journal["schema"]) is not int or journal["schema"] != 1 or journal["guard_id"] != guard_id
            or journal["metadata_allowances"] != [] or journal["baseline"].get("complete") is not True):
        raise ValueError("invalid recovery guard structure or Metadata allowances")
    body = journal["assessment"]
    if body.get("directory") != str(root) or journal["assessment_sha256"] != _hash(body):
        raise ValueError("recovery assessment identity/hash differs")
    bundle = verify_sync_backup(str(root), body["journal_sha256"]); preview = bundle["journal"]["preview"]
    _state_location(str(root), preview)
    if body.get("preview") != preview or body.get("recovery_kind") not in (
            "completed_batch", "failed_settled_prefix", INTERRUPTED_SETTLED_PREFIX):
        raise ValueError("recovery assessment has a different prepared project/scope")
    failed = body["recovery_kind"] == "failed_settled_prefix"
    interrupted = body["recovery_kind"] == INTERRUPTED_SETTLED_PREFIX
    if interrupted:
        reader = _interrupted_receipt
    elif failed:
        reader = _failed_receipt
    else:
        reader = _completed_receipt
    saved = reader(root, body["journal_sha256"], body["batch_report_sha256"], preview)
    if interrupted:
        assessment = body.get("interrupted_assessment")
        if (type(assessment) is not dict or body.get("interrupted_assessment_sha256") != assessment.get("assessment_sha256")
                or assessment.get("recovery_kind") != INTERRUPTED_SETTLED_PREFIX):
            raise ValueError("interrupted recovery guard is missing its frozen assessment")
        bound = binding_saved_from_assessment(saved, assessment)
        binding = recovery_binding(preview, bound, body["journal_sha256"], body["batch_report_sha256"],
            interrupted_prefix=True, assessment_sha256=body["interrupted_assessment_sha256"])
    else:
        binding = recovery_binding(preview, saved, body["journal_sha256"], body["batch_report_sha256"],
            failed_prefix=failed, assessment_sha256=body["failed_assessment_sha256"])
    if body.get("owning_report") != saved or body.get("executor_binding") != binding or body.get("recovery_sha256") != _hash(binding):
        raise ValueError("recovery guard no longer agrees with original owning receipts")
    forward = verify_sync_guard(str(root), journal["forward_guard_sha256"], body["journal_sha256"])
    baseline = journal["baseline"]
    if (baseline["live_before"]["identity"] != preview["project_identity"]
            or baseline["live_after"] != baseline["live_before"]
            or journal["prior_changes"] != _prior_delta(forward["baseline"], baseline)):
        raise ValueError("recovery baseline hides original project/Metadata changes")
    validate_sync_tree(baseline["metadata"])
    originals = baseline["metadata"]["files"]; seen = set()
    if not originals or len(journal["snapshots"]) != len(originals):
        raise ValueError("incomplete recovery Metadata snapshot")
    for index, item in enumerate(journal["snapshots"]):
        if (set(item) != {"relative", "file", "observation"} or item["relative"] not in originals
                or item["relative"] in seen or item["file"] != prefix + f"-metadata-{index:05d}.bin"):
            raise ValueError("invalid recovery Metadata snapshot entry")
        seen.add(item["relative"]); expected = originals[item["relative"]]
        actual = _read_file(root / item["file"], {"bytes": expected["size"]})
        if actual != item["observation"] or any(actual[key] != expected[key] for key in ("size", "sha256")):
            raise ValueError("recovery Metadata snapshot changed")
    for item in journal["snapshots"]:
        if _read_file(root / item["file"], {"bytes": item["observation"]["size"]}) != item["observation"]:
            raise ValueError("recovery snapshot changed during verification")
    if _read_json(root / (prefix + "-journal.json"), guard_sha256) != journal:
        raise ValueError("recovery guard journal changed during verification")
    return journal


class SyncRecoveryGuard:
    """Checks the actual inverse binding, never relabels it as a forward call."""
    def __init__(self, adapter, directory, guard_id, guard_sha256):
        self.adapter, self.root = adapter, _root(directory)
        self.guard_id, self.guard_sha256 = guard_id, guard_sha256
        self.journal = verify_sync_recovery_guard(directory, guard_id, guard_sha256)
        self.sequence = 0; self.run_id = secrets.token_hex(12); self.last_check = None

    def __call__(self, context):
        result = {"ok": False, "stage": context.get("stage"), "current": None, "metadata_diff": None,
            "pending_changed": None, "fspro_changed": None, "error": None, "report_errors": [], "post_log_verified": False}
        journal = self.journal; body = journal["assessment"]; baseline = journal["baseline"]
        def check():
            if verify_sync_recovery_guard(str(self.root), self.guard_id, self.guard_sha256) != journal:
                raise ValueError("recovery guard evidence changed")
            if context.get("binding") != body["executor_binding"] or context.get("recovery_sha256") != body["recovery_sha256"]:
                raise ValueError("inverse execution differs from independently snapshotted recovery binding")
            try: result["current"] = read_sync_guard_state(self.adapter, body["preview"]["project_identity"])
            except SyncGuardError as exc: result["current"] = exc.details; raise
            finally:
                current = result["current"]
                if current is not None:
                    if current.get("metadata") is not None: result["metadata_diff"] = _diff(baseline["metadata"], current["metadata"])
                    result["pending_changed"] = current.get("pending") != baseline["pending"]
                    result["fspro_changed"] = current.get("project_file") != baseline["project_file"]
            if result["current"] != baseline: raise ValueError("recovery changed unapproved Metadata/fspro/pending state")
        try:
            with ExitStack() as stack:
                _pin_state(self.root, stack)
                name = _prefix(self.guard_id) + f"-check-{self.run_id}-{self.sequence:05d}.json"; self.sequence += 1
                try: check(); result["ok"] = True
                except Exception as exc: result["error"] = {"type": type(exc).__name__, "message": str(exc)}
                try: _exclusive_json(self.root / name, result)
                except Exception as exc: result["ok"] = False; result["report_errors"].append(str(exc))
                if result["ok"]:
                    try: check(); result["post_log_verified"] = True
                    except Exception as exc:
                        result.update(ok=False, error={"type": type(exc).__name__, "message": str(exc)})
                        try: _exclusive_json(self.root / name.replace(".json", "-post-log-failure.json"), result)
                        except Exception as log_error: result["report_errors"].append(str(log_error))
        except Exception as exc: result.update(ok=False, error={"type": type(exc).__name__, "message": str(exc)})
        self.last_check = deepcopy(result)
        if not result["ok"]: raise SyncGuardError(result)
        return True
