"""Authenticated failed-prefix assessment, not a crash/log-repair mechanism.

A caller-owned failure-report digest is mandatory. Never discover an expected
digest by hashing whatever report happens to be on disk after process death.
"""
from contextlib import ExitStack
from copy import deepcopy
import os
from pathlib import Path

from batchweaponiser.fmod.fmod_exclusive_file import _Windows
from batchweaponiser.fmod.fmod_source_sync import _chain, _hash, _root, analyze_source_trees
from batchweaponiser.fmod.fmod_source_sync_backup import _read_json, _state_location, verify_sync_backup
from batchweaponiser.fmod.fmod_source_sync_delta import _file, _identity, compare_sync_tree_delta
from batchweaponiser.fmod.fmod_source_sync_execution import _steps


_SAFE_FAILURE_PHASES = frozenset({"before_step", "verify_backup_before_step", "step_precondition",
    "after_step", "verify_step", "step_verified", "after_batch", "verify_final", "batch_verified"})


def _failed_receipt(root, journal_hash, report_hash, preview):
    """Prove an ordered, settled prefix without reclassifying failure as success."""
    return _settled_receipt(root, journal_hash, report_hash, preview, failed=True)


def _settled_receipt(root, journal_hash, report_hash, preview, *, failed):
    """Same exact trace rules for completed and failed-prefix restoration."""
    saved = _read_json(root / "batch-report.json", report_hash)
    expected_ok = not failed
    steps = _steps(preview)
    binding = {"journal_sha256": journal_hash, "steps": steps,
        "authorization_binding_sha256": preview["authorization"]["binding_sha256"],
        "project_identity": preview["project_identity"]}
    if (type(saved.get("schema")) is not int or saved["schema"] != 1
            or saved.get("ok") is not expected_ok or saved.get("claim_acquired") is not True
            or type(saved.get("state_uncertain")) is not bool
            or (not failed and saved["state_uncertain"] is not False)
            or saved.get("full_sync_filesystem_postcondition_verified") is not expected_ok
            or saved.get("directory") != str(root) or saved.get("journal_sha256") != journal_hash
            or saved.get("execution_sha256") != _hash(binding) or saved.get("steps") != steps
            or (failed and (saved.get("failure_phase") not in _SAFE_FAILURE_PHASES
                or type(saved.get("error")) is not dict or type(saved["error"].get("message")) is not str))
            or (not failed and (saved.get("failure_phase") is not None or saved.get("error") is not None
                or saved.get("phase") != "complete"))
            or saved.get("primitive_failure") is not None or saved.get("handle_close_error") is not None
            or saved.get("report_errors") != []):
        raise ValueError("failed batch is missing a settled, authenticated failure boundary")
    rows, hashes = saved.get("step_results"), saved.get("event_hashes")
    if type(rows) is not list or len(rows) > len(steps) or type(hashes) is not dict or not hashes:
        raise ValueError("failed batch has no complete bounded prefix ledger")
    expected_names = {f"batch-event-{i:05d}.json" for i in range(len(hashes))}
    if set(hashes) != expected_names or type(saved.get("event_count")) is not int or saved["event_count"] != len(hashes):
        raise ValueError("failed batch has missing or partial event records")
    actual_names = [p.name.casefold() for p in root.iterdir() if p.name.casefold().startswith("batch-event-")]
    if set(actual_names) != expected_names or len(actual_names) != len(expected_names):
        raise ValueError("unmanifested or aliased failed-batch event evidence must not be ignored")
    files, directories, recorded = {}, {}, []
    active, stage, final_primitive = None, "initial", None
    primitive_sequence, primitive_index = [], 0

    def exact_step(event):
        if active is None or _hash(event.get("step")) != _hash(active): raise ValueError("settled event names a different step")

    def check_outcome(event, complete=False):
        observed = event.get("outcome")
        if type(observed) is not dict: raise ValueError("prefix event is missing its complete tree outcome")
        calculated = compare_sync_tree_delta(preview, observed["current_source"], observed["current_assets"],
            file_writes=files, directory_writes=directories, require_complete=complete)
        if not calculated["filesystem_delta_verified"] or calculated != observed:
            raise ValueError("failed-prefix recorded tree outcome contradicts its owned receipts")

    for index in range(len(hashes)):
        name = f"batch-event-{index:05d}.json"; event = _read_json(root / name, hashes[name])
        if type(event.get("sequence")) is not int or event["sequence"] != index or event.get("execution_sha256") != _hash(binding):
            raise ValueError("failed-prefix event identity differs")
        phase = event.get("phase")
        if index == 0:
            if phase != "batch_intent" or event.get("binding") != binding:
                raise ValueError("failed-prefix intent is not the original independent scope")
            stage = "between"; continue
        if phase == "step_intent":
            if stage not in {"between", "verified"} or len(recorded) >= len(steps):
                raise ValueError("failed-prefix step order is invalid")
            active = steps[len(recorded)]; exact_step(event)
            stage, final_primitive = "intent", None
            primitive_index = 0
            if active["action"] == "create_directory":
                primitive_sequence = ["create_intent", "created_under_lock", "complete", "final_report"]
            else:
                primitive_sequence = ["open_intent", "locked_before"]
                if active["action"] == "create" or active["source_sha256"] != active["destination_sha256"]:
                    primitive_sequence.append("write_intent")
                primitive_sequence.extend(["write_verified_under_lock", "complete", "final_report"])
        elif phase == "step_precondition":
            exact_step(event)
            if stage != "intent": raise ValueError("failed-prefix precondition is out of order")
            check_outcome(event); stage = "precondition"
        elif phase == "primitive_phase":
            exact_step(event)
            if stage not in {"precondition", "primitive"} or final_primitive is not None:
                raise ValueError("failed-prefix primitive events are out of order")
            entry = event.get("entry")
            if type(entry) is not dict or type(entry.get("phase")) is not str:
                raise ValueError("failed-prefix primitive event is invalid")
            if primitive_index >= len(primitive_sequence) or entry["phase"] != primitive_sequence[primitive_index]:
                raise ValueError("failed-prefix primitive trace is incomplete or out of order")
            if entry["phase"] != "final_report" and entry.get("target") != str(
                    Path(preview["destination"]["root"]) / active["destination_relative"]):
                raise ValueError("failed-prefix primitive trace targets a different path")
            primitive_index += 1
            if entry["phase"] == "final_report": final_primitive = entry.get("report")
            stage = "primitive"
        elif phase == "step_result":
            exact_step(event); result = event.get("result")
            if (stage != "primitive" or primitive_index != len(primitive_sequence)
                    or type(result) is not dict or result != final_primitive
                    or result.get("ok") is not True or result.get("state_uncertain") is not False
                    or result.get("target_handle_may_be_open") is not False or result.get("report_errors") != []
                    or result.get("target") != str(Path(preview["destination"]["root"]) / active["destination_relative"])):
                raise ValueError("failed-prefix write has no matching successful closed-handle receipt")
            if active["action"] == "create_directory":
                value = _identity(result.get("after_close_identity"), directory=True)
                if value != result.get("created_identity"): raise ValueError("directory creation identity differs")
                directories[active["destination_relative"]] = deepcopy(value)
            else:
                value = _file(result.get("after_close_observation"))
                if result.get("operation_kind") != "forward_write": raise ValueError("failed-prefix file receipt is not a forward write")
                if active["action"] == "replace":
                    original = preview["destination"]["files"][active["destination_relative"]]["identity"]
                    if value["identity"][:3] + value["identity"][6:] != original[:3] + original[6:]:
                        raise ValueError("failed-prefix replacement does not retain the original file identity/mode/link")
                files[active["destination_relative"]] = deepcopy(value)
            recorded.append({"step": deepcopy(active), "result": deepcopy(result)}); stage = "result"
        elif phase == "step_verified":
            exact_step(event)
            if stage != "result": raise ValueError("failed-prefix verification has no successful result")
            check_outcome(event); stage = "verified"
        elif phase == "batch_verified":
            if len(recorded) != len(steps) or stage not in {"between", "verified"}:
                raise ValueError("failed batch terminal record skips steps")
            check_outcome(event, complete=True); stage = "terminal"
        else: raise ValueError("unknown failed-prefix event phase")
    if stage == "primitive": raise ValueError("in-flight primitive cannot be adopted as a settled prefix")
    expected_stage = {"before_step": "intent", "verify_backup_before_step": "intent", "step_precondition": "precondition",
        "after_step": "result", "verify_step": "result", "step_verified": "verified", "batch_verified": "terminal"}
    failure = saved["failure_phase"]
    if not failed:
        if stage != "terminal" or len(recorded) != len(steps) or event.get("outcome") != saved.get("last_outcome"):
            raise ValueError("completed batch lacks an exact durable full terminal outcome")
    elif failure in {"after_batch", "verify_final"}:
        if stage not in {"between", "verified"} or len(recorded) != len(steps):
            raise ValueError("failed batch claims a terminal phase before its steps settled")
    elif expected_stage[failure] != stage:
        raise ValueError("failure phase contradicts the durable prefix boundary")
    if (_hash(recorded) != _hash(rows) or _hash(files) != _hash(saved.get("file_writes"))
            or _hash(directories) != _hash(saved.get("directory_writes")) or _hash(saved.get("current_step")) != _hash(active)):
        raise ValueError("failed-prefix summary contradicts its ordered event ledger")
    selected = [row["step"] for row in recorded]
    if selected != steps[:len(selected)]: raise ValueError("failed batch is not a contiguous completed prefix")
    if not failed: return saved
    # Additional derived fields are never written into the original failed report.
    return {**saved, "recovery_selected_steps": deepcopy(selected),
        "unexecuted_original_steps": deepcopy(steps[len(selected):]), "ledger_boundary": stage}


def _failed_assessment(preview, saved, current, journal_hash, report_hash):
    outcome = compare_sync_tree_delta(preview, current["source"], current["destination"],
        file_writes=saved["file_writes"], directory_writes=saved["directory_writes"], require_complete=False)
    if not outcome["filesystem_delta_verified"]:
        raise ValueError("current trees do not match the authenticated failed prefix: " + "; ".join(outcome["problems"]))
    value = {"schema": 1, "recovery_kind": "failed_settled_prefix", "journal_sha256": journal_hash,
        "batch_report_sha256": report_hash, "project_identity": preview["project_identity"],
        "authorization_binding_sha256": preview["authorization"]["binding_sha256"],
        "original_failure_phase": saved["failure_phase"], "original_failure": saved["error"],
        "original_failure_details": {key: deepcopy(saved.get(key)) for key in
            ("state_uncertain", "safety_failure", "diagnostic_outcome", "diagnostic_error", "last_outcome")},
        "ledger_boundary": saved["ledger_boundary"], "selected_steps": saved["recovery_selected_steps"],
        "unexecuted_original_steps": saved["unexecuted_original_steps"], "current": current,
        "outcome": outcome, "rollback_confirmed": False, "studio_verified": False, "metadata_verified": False,
        "public_apply_supported": False, "token_issued": False}
    return {**deepcopy(value), "assessment_sha256": _hash(value)}


def assess_failed_sync_batch(directory, journal_sha256, batch_report_sha256):
    """Read-only candidate + exact fresh-state hash, not authority to restore.

    A completed report must use the completed-batch workflow. Missing/corrupt
    reports, incomplete logs, in-flight writes and previous recovery attempts
    remain unqualified; no hashes are invented from unknown crash artifacts.
    """
    result = {"ok": False, "candidate": False, "assessment_sha256": None, "assessment": None, "failure_report": None,
        "problems": [], "writes_may_have_applied": False, "state_writes_may_have_applied": False,
        "public_apply_supported": False, "token_issued": False}
    try:
        with ExitStack() as stack:
            api = _Windows(); root = _root(directory)
            bundle = verify_sync_backup(str(root), journal_sha256); preview = bundle["journal"]["preview"]
            _state_location(str(root), preview)
            parents = {parent for path in (root, Path(preview["source"]["root"]), Path(preview["destination"]["root"]))
                       for parent in (path, *path.parents)}
            for parent in sorted(parents, key=lambda p: (len(p.parts), str(p))):
                api.require_fixed_drive(parent); before = _chain(parent)
                pinned = api.open(parent, directory=True); stack.callback(api.close, pinned)
                if _chain(parent) != before: raise ValueError("failed assessment ancestor changed")
            fd = api.descriptor(root / "batch.claim", write=True); stack.callback(os.close, fd)
            # Preserve the entire hash-authenticated failure for diagnosis even
            # when its boundary is unsafe to recover. It is evidence, not a grant.
            result["failure_report"] = _read_json(root / "batch-report.json", batch_report_sha256)
            if any(p.name.casefold().startswith(("sync-recovery", "replacement-recovery-")) for p in root.iterdir()):
                raise ValueError("prior recovery artifacts require separate reconciliation")
            saved = _failed_receipt(root, journal_sha256, batch_report_sha256, preview)
            def observe():
                trees = analyze_source_trees(preview["source"]["root"], preview["destination"]["root"],
                    preview["asset_subdir"], **preview["scan_limits"])
                return {side: trees[side] for side in ("source", "destination")}
            current = observe()
            assessment = _failed_assessment(preview, saved, current, journal_sha256, batch_report_sha256)
            if (verify_sync_backup(str(root), journal_sha256) != bundle
                    or _failed_receipt(root, journal_sha256, batch_report_sha256, preview) != saved
                    or observe() != current):
                raise ValueError("failed assessment evidence changed before handoff")
            result.update(ok=True, candidate=True, assessment_sha256=assessment["assessment_sha256"], assessment=assessment)
    except Exception as exc:
        result.update(ok=False, candidate=False, assessment_sha256=None, assessment=None)
        result["problems"].append(str(exc) or type(exc).__name__)
    return result
