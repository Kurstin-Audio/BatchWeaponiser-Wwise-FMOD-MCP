"""Explicit interrupted-prefix reconciliation for SourceSync.

This is not automatic cleanup, not settled-prefix recovery, and not a public
MCP tool. A caller-owned batch-report digest is mandatory; digests are never
invented from leftover crash files. Only hash-authenticated completed prior
steps may be inverted, and only when that inverse would not destroy
unqualified in-flight residuals. Incomplete or contradictory evidence, live
foreign claims, and already-settled failures (which must use
failed_settled_prefix) are refused. Studio/Metadata/native qualification and
public Apply remain closed.
"""
from contextlib import ExitStack
from copy import deepcopy
from pathlib import Path, PurePosixPath
import os

from batchweaponiser.fmod.fmod_exclusive_file import _Windows
from batchweaponiser.fmod.fmod_failed_sync_recovery import _SAFE_FAILURE_PHASES
from batchweaponiser.fmod.fmod_source_sync import _chain, _hash, _root, analyze_source_trees
from batchweaponiser.fmod.fmod_source_sync_backup import _read_json, _state_location, verify_sync_backup
from batchweaponiser.fmod.fmod_source_sync_delta import _file, _identity, compare_sync_tree_delta
from batchweaponiser.fmod.fmod_source_sync_execution import _steps


INTERRUPTED_SETTLED_PREFIX = "interrupted_settled_prefix"
_INTERRUPTED_FAILURE_PHASES = frozenset({
    "execute_step", "primitive_phase", "before_primitive_write",
})
_RESIDUAL_PROBLEM_KINDS = (
    "unexpected Assets directory: ",
    "unexpected Assets file: ",
    "unwritten file content/identity changed: ",
    "untouched directory metadata changed: ",
    "existing directory link count changed unexpectedly: ",
    "created directory link count changed unexpectedly: ",
)


def _parent(relative):
    value = PurePosixPath(relative).parent.as_posix()
    return "" if value == "." else value


def _is_self_or_descendant(name, root):
    return bool(root) and (name == root or name.startswith(root + "/"))


def _residual_kind(problem):
    for prefix in _RESIDUAL_PROBLEM_KINDS:
        if problem.startswith(prefix):
            return prefix, problem[len(prefix):]
    return None, problem


def classify_in_flight_residuals(problems, in_flight_relative, extra_metadata_paths=()):
    """Allow only differences at the in-flight path, its immediate parent, or
    explicit inverse-parent metadata paths after a selected step is removed.
    """
    allowed, refused = [], []
    parent = _parent(in_flight_relative) if in_flight_relative else None
    allowed_meta = {path for path in (parent, in_flight_relative, *extra_metadata_paths) if path is not None}
    for problem in problems:
        kind, name = _residual_kind(problem)
        if kind is None:
            refused.append(problem)
            continue
        if kind.startswith("unexpected Assets") or kind.startswith("unwritten file"):
            if in_flight_relative and _is_self_or_descendant(name, in_flight_relative):
                allowed.append(problem)
            else:
                refused.append(problem)
        elif name in allowed_meta:
            allowed.append(problem)
        else:
            refused.append(problem)
    return allowed, refused


def residual_paths_from_problems(problems, in_flight_relative):
    paths = []
    for problem in problems:
        kind, name = _residual_kind(problem)
        if kind and (kind.startswith("unexpected Assets") or kind.startswith("unwritten file")):
            if _is_self_or_descendant(name, in_flight_relative):
                paths.append(name)
    return paths


def collect_residual_paths(preview, problems, in_flight_relative):
    residuals = residual_paths_from_problems(problems, in_flight_relative)
    before = preview["destination"]
    existed_before = (in_flight_relative in before["files"]
                      or in_flight_relative in before["directory_identities"])
    observed = Path(preview["destination"]["root"]) / in_flight_relative
    if observed.exists() and not existed_before and in_flight_relative not in residuals:
        residuals = [in_flight_relative, *residuals]
    return residuals


def safe_inverse_steps(settled_steps, residual_paths):
    """Do not invert a completed ancestor that would delete an in-flight residual."""
    selected, retained = [], []
    for step in settled_steps:
        relative = step["destination_relative"]
        if any(_is_self_or_descendant(path, relative) for path in residual_paths):
            retained.append(deepcopy(step))
        else:
            selected.append(deepcopy(step))
    return selected, retained


def _interrupted_receipt(root, journal_hash, report_hash, preview):
    """Prove a completed prefix plus an unqualified in-flight tail.

    Never reclassifies the in-flight primitive as a settled receipt, and never
    treats a already-settled safe failure as this kind.
    """
    saved = _read_json(root / "batch-report.json", report_hash)
    steps = _steps(preview)
    binding = {"journal_sha256": journal_hash, "steps": steps,
        "authorization_binding_sha256": preview["authorization"]["binding_sha256"],
        "project_identity": preview["project_identity"]}
    failure = saved.get("failure_phase")
    if (type(saved.get("schema")) is not int or saved["schema"] != 1
            or saved.get("ok") is not False or saved.get("claim_acquired") is not True
            or type(saved.get("state_uncertain")) is not bool
            or saved.get("full_sync_filesystem_postcondition_verified") is not False
            or saved.get("directory") != str(root) or saved.get("journal_sha256") != journal_hash
            or saved.get("execution_sha256") != _hash(binding) or saved.get("steps") != steps
            or failure in _SAFE_FAILURE_PHASES or failure not in _INTERRUPTED_FAILURE_PHASES
            or type(saved.get("error")) is not dict or type(saved["error"].get("message")) is not str):
        raise ValueError("interrupted batch is missing an authenticated in-flight failure boundary")
    rows, hashes = saved.get("step_results"), saved.get("event_hashes")
    if type(rows) is not list or len(rows) > len(steps) or type(hashes) is not dict or not hashes:
        raise ValueError("interrupted batch has no complete bounded event ledger")
    expected_names = {f"batch-event-{i:05d}.json" for i in range(len(hashes))}
    if set(hashes) != expected_names or type(saved.get("event_count")) is not int or saved["event_count"] != len(hashes):
        raise ValueError("interrupted batch has missing or partial event records")
    actual_names = [p.name.casefold() for p in root.iterdir() if p.name.casefold().startswith("batch-event-")]
    if set(actual_names) != expected_names or len(actual_names) != len(expected_names):
        raise ValueError("unmanifested or aliased interrupted-batch event evidence must not be ignored")
    files, directories, recorded = {}, {}, []
    active, stage, final_primitive = None, "initial", None
    primitive_sequence, primitive_index = [], 0
    event = None

    def exact_step(event):
        if active is None or _hash(event.get("step")) != _hash(active):
            raise ValueError("interrupted event names a different step")

    def check_outcome(event, complete=False):
        observed = event.get("outcome")
        if type(observed) is not dict:
            raise ValueError("interrupted event is missing its complete tree outcome")
        calculated = compare_sync_tree_delta(preview, observed["current_source"], observed["current_assets"],
            file_writes=files, directory_writes=directories, require_complete=complete)
        if not calculated["filesystem_delta_verified"] or calculated != observed:
            raise ValueError("interrupted recorded tree outcome contradicts its owned receipts")

    for index in range(len(hashes)):
        name = f"batch-event-{index:05d}.json"
        event = _read_json(root / name, hashes[name])
        if type(event.get("sequence")) is not int or event["sequence"] != index or event.get("execution_sha256") != _hash(binding):
            raise ValueError("interrupted event identity differs")
        phase = event.get("phase")
        if index == 0:
            if phase != "batch_intent" or event.get("binding") != binding:
                raise ValueError("interrupted intent is not the original independent scope")
            stage = "between"
            continue
        if phase == "step_intent":
            if stage not in {"between", "verified"} or len(recorded) >= len(steps):
                raise ValueError("interrupted step order is invalid")
            active = steps[len(recorded)]
            exact_step(event)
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
            if stage != "intent":
                raise ValueError("interrupted precondition is out of order")
            check_outcome(event)
            stage = "precondition"
        elif phase == "primitive_phase":
            exact_step(event)
            if stage not in {"precondition", "primitive"} or final_primitive is not None:
                raise ValueError("interrupted primitive events are out of order")
            entry = event.get("entry")
            if type(entry) is not dict or type(entry.get("phase")) is not str:
                raise ValueError("interrupted primitive event is invalid")
            # A failed primitive may emit an early final_report after only the
            # intent event. That terminates the in-flight step; it is not a
            # successful closed-handle receipt and must not be adopted.
            early_failure = (entry["phase"] == "final_report"
                             and (primitive_index >= len(primitive_sequence)
                                  or primitive_sequence[primitive_index] != "final_report"))
            if not early_failure and (
                    primitive_index >= len(primitive_sequence)
                    or entry["phase"] != primitive_sequence[primitive_index]):
                raise ValueError("interrupted primitive trace is incomplete or out of order")
            if entry["phase"] != "final_report" and entry.get("target") != str(
                    Path(preview["destination"]["root"]) / active["destination_relative"]):
                raise ValueError("interrupted primitive trace targets a different path")
            if early_failure:
                if final_primitive is not None or (type(entry.get("report")) is dict and entry["report"].get("ok") is True):
                    raise ValueError("interrupted primitive failure cannot be adopted as a successful receipt")
                final_primitive = entry.get("report")
                stage = "primitive"
                continue
            primitive_index += 1
            if entry["phase"] == "final_report":
                final_primitive = entry.get("report")
            stage = "primitive"
        elif phase == "step_result":
            exact_step(event)
            result = event.get("result")
            if (stage != "primitive" or primitive_index != len(primitive_sequence)
                    or type(result) is not dict or result != final_primitive
                    or result.get("ok") is not True or result.get("state_uncertain") is not False
                    or result.get("target_handle_may_be_open") is not False or result.get("report_errors") != []
                    or result.get("target") != str(Path(preview["destination"]["root"]) / active["destination_relative"])):
                raise ValueError("interrupted write has no matching successful closed-handle receipt")
            if active["action"] == "create_directory":
                value = _identity(result.get("after_close_identity"), directory=True)
                if value != result.get("created_identity"):
                    raise ValueError("directory creation identity differs")
                directories[active["destination_relative"]] = deepcopy(value)
            else:
                value = _file(result.get("after_close_observation"))
                if result.get("operation_kind") != "forward_write":
                    raise ValueError("interrupted file receipt is not a forward write")
                if active["action"] == "replace":
                    original = preview["destination"]["files"][active["destination_relative"]]["identity"]
                    if value["identity"][:3] + value["identity"][6:] != original[:3] + original[6:]:
                        raise ValueError("interrupted replacement does not retain the original file identity/mode/link")
                files[active["destination_relative"]] = deepcopy(value)
            recorded.append({"step": deepcopy(active), "result": deepcopy(result)})
            stage = "result"
        elif phase == "step_verified":
            exact_step(event)
            if stage != "result":
                raise ValueError("interrupted verification has no successful result")
            check_outcome(event)
            stage = "verified"
        elif phase == "batch_verified":
            raise ValueError("an in-flight interrupted prefix cannot include a full-batch terminal receipt")
        else:
            raise ValueError("unknown interrupted event phase")
    if stage not in {"intent", "precondition", "primitive"}:
        raise ValueError("this report is not an in-flight interrupted prefix")
    if stage == "intent" and failure != "before_primitive_write":
        # A step_intent without primitive work is only accepted when the
        # primitive guard itself is the recorded failure. Other pre-write
        # refusals are settled prefixes.
        if failure != "execute_step":
            raise ValueError("failure phase contradicts the in-flight ledger boundary")
    if stage == "precondition" and failure not in {"execute_step", "before_primitive_write", "primitive_phase"}:
        raise ValueError("failure phase contradicts the in-flight ledger boundary")
    if stage == "primitive" and failure not in {"execute_step", "before_primitive_write", "primitive_phase"}:
        raise ValueError("failure phase contradicts the in-flight ledger boundary")
    if active is None:
        raise ValueError("interrupted ledger has no in-flight step")
    in_flight_relative = active["destination_relative"]
    extra_files = set(saved.get("file_writes") or {}) - set(files)
    extra_dirs = set(saved.get("directory_writes") or {}) - set(directories)
    missing_files = set(files) - set(saved.get("file_writes") or {})
    missing_dirs = set(directories) - set(saved.get("directory_writes") or {})
    if missing_files or missing_dirs:
        raise ValueError("interrupted report is missing ledger-authenticated write receipts")
    unexpected = (extra_files | extra_dirs) - {in_flight_relative}
    if unexpected:
        raise ValueError("interrupted report claims unreceipted writes outside the in-flight step")
    if _hash(recorded) != _hash(rows) or _hash(saved.get("current_step")) != _hash(active):
        raise ValueError("interrupted summary contradicts its ordered event ledger")
    settled = [row["step"] for row in recorded]
    if settled != steps[:len(settled)]:
        raise ValueError("interrupted batch is not a contiguous completed prefix")
    in_flight = {
        "step": deepcopy(active),
        "ledger_boundary": stage,
        "failure_phase": failure,
        "primitive_index": primitive_index,
        "primitive_sequence": list(primitive_sequence),
        "primitive_complete": (primitive_index == len(primitive_sequence)
            and type(final_primitive) is dict and final_primitive.get("ok") is True),
        "writes_may_have_applied": saved.get("writes_may_have_applied") is True,
        "primitive_failure": deepcopy(saved.get("primitive_failure")),
        "unqualified": True,
    }
    return {**saved, "ledger_settled_steps": deepcopy(settled),
        "unexecuted_original_steps": deepcopy(steps[len(settled):]),
        "ledger_boundary": stage, "in_flight": in_flight,
        "file_writes": deepcopy(files), "directory_writes": deepcopy(directories)}


def _interrupted_assessment(preview, saved, current, journal_hash, report_hash):
    outcome = compare_sync_tree_delta(preview, current["source"], current["destination"],
        file_writes=saved["file_writes"], directory_writes=saved["directory_writes"], require_complete=False)
    in_flight_relative = saved["in_flight"]["step"]["destination_relative"]
    allowed, refused = classify_in_flight_residuals(outcome["problems"], in_flight_relative)
    if refused:
        raise ValueError("current trees have changes outside the in-flight residual: " + "; ".join(refused))
    residuals = collect_residual_paths(preview, allowed, in_flight_relative)
    selected, retained = safe_inverse_steps(saved["ledger_settled_steps"], residuals)
    # filesystem_delta_verified is false whenever residuals exist; the dedicated
    # residual list is the authorized explanation, not a hidden exemption.
    value = {"schema": 1, "recovery_kind": INTERRUPTED_SETTLED_PREFIX, "journal_sha256": journal_hash,
        "batch_report_sha256": report_hash, "project_identity": preview["project_identity"],
        "authorization_binding_sha256": preview["authorization"]["binding_sha256"],
        "original_failure_phase": saved["failure_phase"], "original_failure": saved["error"],
        "original_failure_details": {key: deepcopy(saved.get(key)) for key in
            ("state_uncertain", "safety_failure", "diagnostic_outcome", "diagnostic_error",
             "last_outcome", "primitive_failure", "handle_close_error", "report_errors")},
        "ledger_boundary": saved["ledger_boundary"], "in_flight": deepcopy(saved["in_flight"]),
        "authenticated_settled_steps": deepcopy(saved["ledger_settled_steps"]),
        "selected_steps": selected, "retained_settled_steps": retained,
        "unexecuted_original_steps": deepcopy(saved["unexecuted_original_steps"]),
        "residual_paths": list(residuals), "residual_problems": list(allowed),
        "current": current, "outcome": outcome,
        "rollback_confirmed": False, "studio_verified": False, "metadata_verified": False,
        "public_apply_supported": False, "token_issued": False,
        "in_flight_residual_retained": bool(residuals)}
    return {**deepcopy(value), "assessment_sha256": _hash(value)}


def assess_interrupted_sync_batch(directory, journal_sha256, batch_report_sha256):
    """Read-only candidate + exact fresh-state hash, not authority to restore.

    Missing/corrupt reports, settled-only failures, incomplete logs and previous
    recovery attempts remain unqualified; no hashes are invented from unknown
    crash artifacts. In-flight residuals are recorded, never adopted as receipts.
    """
    result = {"ok": False, "candidate": False, "assessment_sha256": None, "assessment": None,
        "failure_report": None, "problems": [], "writes_may_have_applied": False,
        "state_writes_may_have_applied": False, "public_apply_supported": False, "token_issued": False}
    try:
        with ExitStack() as stack:
            api = _Windows()
            root = _root(directory)
            bundle = verify_sync_backup(str(root), journal_sha256)
            preview = bundle["journal"]["preview"]
            _state_location(str(root), preview)
            parents = {parent for path in (root, Path(preview["source"]["root"]), Path(preview["destination"]["root"]))
                       for parent in (path, *path.parents)}
            for parent in sorted(parents, key=lambda p: (len(p.parts), str(p))):
                api.require_fixed_drive(parent)
                before = _chain(parent)
                pinned = api.open(parent, directory=True)
                stack.callback(api.close, pinned)
                if _chain(parent) != before:
                    raise ValueError("interrupted assessment ancestor changed")
            fd = api.descriptor(root / "batch.claim", write=True)
            stack.callback(os.close, fd)
            result["failure_report"] = _read_json(root / "batch-report.json", batch_report_sha256)
            if any(p.name.casefold().startswith(("sync-recovery", "replacement-recovery-")) for p in root.iterdir()):
                raise ValueError("prior recovery artifacts require separate reconciliation")
            saved = _interrupted_receipt(root, journal_sha256, batch_report_sha256, preview)

            def observe():
                trees = analyze_source_trees(preview["source"]["root"], preview["destination"]["root"],
                    preview["asset_subdir"], **preview["scan_limits"])
                return {side: trees[side] for side in ("source", "destination")}

            current = observe()
            assessment = _interrupted_assessment(preview, saved, current, journal_sha256, batch_report_sha256)
            if (verify_sync_backup(str(root), journal_sha256) != bundle
                    or _interrupted_receipt(root, journal_sha256, batch_report_sha256, preview) != saved
                    or observe() != current):
                raise ValueError("interrupted assessment evidence changed before handoff")
            result.update(ok=True, candidate=True, assessment_sha256=assessment["assessment_sha256"],
                assessment=assessment, writes_may_have_applied=saved.get("writes_may_have_applied") is True)
    except Exception as exc:
        result.update(ok=False, candidate=False, assessment_sha256=None, assessment=None)
        result["problems"].append(str(exc) or type(exc).__name__)
    return result


def binding_saved_from_assessment(saved, assessment):
    """Attach assessment-selected inverse steps without rewriting the report."""
    return {**saved,
        "recovery_selected_steps": deepcopy(assessment["selected_steps"]),
        "retained_settled_steps": deepcopy(assessment["retained_settled_steps"]),
        "unexecuted_original_steps": deepcopy(assessment["unexecuted_original_steps"]),
        "in_flight": deepcopy(assessment["in_flight"]),
        "residual_paths": deepcopy(assessment["residual_paths"])}
