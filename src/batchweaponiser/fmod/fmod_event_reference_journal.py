"""Durable EventSound execution evidence, not an Apply or recovery permission.

The owning Token pipeline must anchor receipts outside this record, take its
project lease and enforce live identity/dirty/Metadata guards before dispatch.
This module only writes into an already allocated tool plan directory. It never
calls Studio, consumes a Token, edits Metadata or infers success from phase names.
"""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
from copy import deepcopy
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import secrets

from batchweaponiser.fmod.fmod_adapter import derive_project_key
from batchweaponiser.fmod.fmod_event_reference_contract import _checked_contract
from batchweaponiser.fmod.fmod_source_sync import _chain, _hash, _root, _scan
from batchweaponiser.fmod.fmod_source_sync_backup import _encode, _exclusive_json, _read_json
from batchweaponiser.fmod.fmod_state import ProjectState, _require_safe_id

MAX_RECORD_BYTES = 16 * 1024**2
MAX_PHASES = 100
PHASES = frozenset({"begin_intent", "begin_observed", "apply_intent", "apply_observed",
    "forward_verification", "end_intent", "end_observed", "failure",
    "recovery_assessment", "abort_intent", "abort_observed", "restoration_verification",
    "metadata_verification", "session_verification", "final_report",
    "transfer_close_intent", "transfer_close_observed", "staging_verification"})


class EventReferenceJournalError(ValueError):
    def __init__(self, message, **details):
        super().__init__(message)
        self.details = deepcopy(details)


def _digest(value):
    if type(value) is not str or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ValueError("Event reference journal requires an independently bound SHA-256")
    return value


def _record_size(value):
    if len(_encode(value)) > MAX_RECORD_BYTES:
        raise ValueError("Event reference evidence exceeds the complete-record budget; never truncate")


def event_reference_source_manifest():
    """Bind all packaged Python/JS, including validators and transport, not one JS.

    Local files are trusted implementation inputs, never sent as arbitrary JS.
    Failure or a changing file yields no usable manifest.
    """
    from batchweaponiser.fmod.fmod_source_manifest import packaged_source_manifest
    return packaged_source_manifest()


def _snapshot(path):
    root = _root(str(path))
    def scan():
        return _scan(root, {"entries": 10000, "bytes": 512 * 1024**2})
    first, second = scan(), scan()
    if not first["files"] or first != second:
        raise ValueError("Metadata snapshot is empty or changed during full verification")
    return first


def _location(state, plan_id, contract):
    _checked_contract(contract)
    _require_safe_id(plan_id, "plan id")
    identity = contract["project_identity"]
    key = derive_project_key(identity["workspace_id"], identity["project_path"])
    if not isinstance(state, ProjectState) or state.project_key != key:
        raise ValueError("Event reference journal state belongs to another project")
    root = _root(str(state.root))
    directory = _root(str(state.plan_dir(plan_id)))
    # Check the live project's real parent too. Lexical disjointness alone can
    # put state inside the authoring tree through a project junction/alias.
    project = _root(str(Path(identity["project_path"]).parent))
    if (directory == root or root not in directory.parents
            or project == root or project in root.parents or root in project.parents):
        raise ValueError("Event reference journal must be in a disjoint tool plan directory")
    return directory


@contextmanager
def _pinned_directory(directory):
    # Windows locks each ancestor against rename/delete and rejects reparse
    # points. Do not claim a portable write qualification using weaker checks.
    from batchweaponiser.fmod.fmod_exclusive_file import _Windows
    before = _chain(directory)
    api = _Windows()
    api.require_fixed_drive(directory)
    with ExitStack() as stack:
        for parent in (*reversed(directory.parents), directory):
            handle = api.open(parent, directory=True)
            stack.callback(api.close, handle)
        if _chain(directory) != before:
            raise ValueError("Journal directory changed while acquiring handles")
        yield
        if _chain(directory) != before:
            raise ValueError("Journal directory changed while pinned")


def prepare_event_reference_journal(state, plan_id, operation_id, contract, *,
                                    execution_sha256, metadata_snapshot):
    """Persist complete before/expected-after and snapshot binding before begin.

    Return an external anchor for the owning execution report. Retain partial
    artifacts after errors; never retry into or overwrite a previous attempt.
    Windows-only durable creation, with fsync and complete byte readback.
    """
    details = {"phase": "validate", "directory": None, "state_writes_may_have_applied": False,
        "project_writes_performed": False, "dispatch_permitted": False}
    try:
        contract = deepcopy(contract)
        _require_safe_id(operation_id, "operation id")
        _digest(execution_sha256)
        directory = _location(state, plan_id, contract)
        snapshot_path = _root(str(metadata_snapshot))
        if directory not in snapshot_path.parents:
            raise ValueError("Metadata snapshot must be under the same allocated plan directory")
        metadata = _snapshot(snapshot_path)
        sources = event_reference_source_manifest()
        record = {"schema": 1, "kind": "fmod_event_reference_before",
            "plan_id": plan_id, "operation_id": operation_id,
            "execution_sha256": execution_sha256, "contract": contract,
            "metadata_snapshot": metadata, "sources": sources,
            "recorded_at": datetime.now(timezone.utc).isoformat()}
        _record_size(record)
        candidate = directory / ("event-reference-" + secrets.token_hex(16))
        details.update(phase="allocate", directory=str(candidate))
        with _pinned_directory(directory):
            details["state_writes_may_have_applied"] = True
            candidate.mkdir(exist_ok=False)
            with _pinned_directory(candidate):
                details["phase"] = "persist_before"
                digest = _exclusive_json(candidate / "before.json", record)
                if _read_json(candidate / "before.json", digest) != record:
                    raise ValueError("Journal write readback differs")
                details["phase"] = "recheck_inputs"
                if _snapshot(snapshot_path) != metadata or event_reference_source_manifest() != sources:
                    raise ValueError("Journal snapshot or implementation changed during persistence")
        return {"directory": str(candidate), "before_sha256": digest,
            "tail_sha256": digest, "sequence": 0, "plan_id": plan_id,
            "operation_id": operation_id, "execution_sha256": execution_sha256,
            "contract_sha256": contract["contract_sha256"]}
    except Exception as exc:
        raise EventReferenceJournalError(str(exc), **details, error_type=type(exc).__name__) from exc


def read_event_reference_journal(state, receipt, *, expected_execution_sha256,
                                 expected_contract_sha256, verify_inputs=True):
    """Authenticate against an external receipt; never guess the newest tail.

    Missing/extra/partial phase files fail. A receipt is integrity evidence, not
    a Token or a signature against a malicious same-user state editor. Disabling
    input revalidation is for diagnostics only and grants no dispatch permission.
    """
    receipt = deepcopy(receipt)
    keys = {"directory", "before_sha256", "tail_sha256", "sequence", "plan_id",
            "operation_id", "execution_sha256", "contract_sha256"}
    if (type(receipt) is not dict or set(receipt) != keys
            or type(receipt["sequence"]) is not int or not 0 <= receipt["sequence"] <= MAX_PHASES
            or type(verify_inputs) is not bool):
        raise ValueError("Invalid Event reference journal receipt")
    for key in ("before_sha256", "tail_sha256", "execution_sha256", "contract_sha256"):
        _digest(receipt[key])
    if (receipt["execution_sha256"] != _digest(expected_execution_sha256)
            or receipt["contract_sha256"] != _digest(expected_contract_sha256)):
        raise ValueError("Journal belongs to a different independently bound execution or contract")
    _require_safe_id(receipt["plan_id"], "plan id")
    _require_safe_id(receipt["operation_id"], "operation id")
    directory = _root(receipt["directory"])
    if (not re.fullmatch(r"event-reference-[0-9a-f]{32}", directory.name)
            or directory.parent != state.plan_dir(receipt["plan_id"]).absolute()):
        raise ValueError("Journal receipt points outside the owning plan")
    record = _read_json(directory / "before.json", receipt["before_sha256"])
    if (set(record) != {"schema", "kind", "plan_id", "operation_id", "execution_sha256", "contract",
                        "metadata_snapshot", "sources", "recorded_at"}
            or type(record["schema"]) is not int or record["schema"] != 1
            or record["kind"] != "fmod_event_reference_before"
            or any(record[k] != receipt[k] for k in ("plan_id", "operation_id", "execution_sha256"))
            or record["contract"]["contract_sha256"] != receipt["contract_sha256"]):
        raise ValueError("Event reference journal before record binding differs")
    _record_size(record)
    parent = _location(state, receipt["plan_id"], record["contract"])
    snapshot_path = Path(record["metadata_snapshot"]["root"])
    if parent not in snapshot_path.parents:
        raise ValueError("Journal snapshot escapes the owning plan")
    previous, phases = receipt["tail_sha256"], []
    for seq in range(receipt["sequence"], 0, -1):
        row = _read_json(directory / f"phase-{seq:04d}.json", previous)
        _record_size(row)
        if (set(row) != {"schema", "kind", "sequence", "before_sha256", "previous_sha256",
                        "phase", "evidence", "recorded_at"}
                or type(row["schema"]) is not int or row["schema"] != 1
                or type(row["sequence"]) is not int or row["sequence"] != seq
                or row["kind"] != "fmod_event_reference_phase"
                or row["before_sha256"] != receipt["before_sha256"]
                or row["phase"] not in PHASES or type(row["evidence"]) is not dict):
            raise ValueError("Invalid Event reference phase chain")
        previous = _digest(row["previous_sha256"])
        phases.append(row)
    if previous != receipt["before_sha256"]:
        raise ValueError("Event reference phase chain has another origin")
    expected_names = {"before.json", *(f"phase-{n:04d}.json" for n in range(1, receipt["sequence"] + 1))}
    if {p.name for p in directory.iterdir()} != expected_names:
        raise ValueError("Missing, unanchored or partial Event reference journal artifacts")
    if verify_inputs and (event_reference_source_manifest() != record["sources"]
                          or _snapshot(snapshot_path) != record["metadata_snapshot"]):
        raise ValueError("Journal implementation or Metadata snapshot changed")
    return {"before": record, "phases": list(reversed(phases)),
        "inputs_verified": verify_inputs, "dispatch_permitted": False, "rollback_confirmed": False}


def append_event_reference_phase(state, receipt, phase, evidence, *,
                                 expected_execution_sha256, expected_contract_sha256):
    """Append and read back one full evidence record before the next action.

    A write-intent phase proves only that a call might have been attempted. An
    interrupted caller must inspect live state; this log never authorizes replay.
    All phase names, including final_report, remain evidence rather than proof.
    """
    details = {"phase": "validate_append", "directory": None,
        "state_writes_may_have_applied": False, "project_writes_performed": False,
        "dispatch_permitted": False}
    try:
        receipt, evidence = deepcopy(receipt), deepcopy(evidence)
        if phase not in PHASES or type(evidence) is not dict:
            raise ValueError("An explicit supported phase and complete evidence dictionary are required")
        if type(receipt.get("sequence")) is not int or receipt["sequence"] >= MAX_PHASES:
            raise ValueError("Event reference journal phase budget exceeded")
        kwargs = {"expected_execution_sha256": expected_execution_sha256,
                  "expected_contract_sha256": expected_contract_sha256}
        directory = _root(receipt["directory"])
        details["directory"] = str(directory)
        with _pinned_directory(directory):
            read_event_reference_journal(state, receipt, **kwargs)
            seq = receipt["sequence"] + 1
            row = {"schema": 1, "kind": "fmod_event_reference_phase", "sequence": seq,
                "before_sha256": receipt["before_sha256"], "previous_sha256": receipt["tail_sha256"],
                "phase": phase, "evidence": evidence, "recorded_at": datetime.now(timezone.utc).isoformat()}
            _record_size(row)
            details.update(phase="persist_phase", state_writes_may_have_applied=True)
            digest = _exclusive_json(directory / f"phase-{seq:04d}.json", row)
            after = {**receipt, "sequence": seq, "tail_sha256": digest}
            details["phase"] = "verify_phase"
            read_event_reference_journal(state, after, **kwargs)
        return after
    except Exception as exc:
        raise EventReferenceJournalError(str(exc), **details, error_type=type(exc).__name__) from exc
