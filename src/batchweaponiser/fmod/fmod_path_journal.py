"""Path-step CAS and conflict-safe recovery evidence for the future executor.

This module never calls Studio, mints tokens, or treats hashes as authorization.
The token/snapshot executor must persist the prepared record BEFORE dispatch and
perform the returned CAS inside the fixed Studio mutation call. A transport
exception is not evidence that a write did not happen.
"""
from __future__ import annotations

import copy
from datetime import datetime, timezone
from pathlib import Path
import secrets
from typing import Any

from batchweaponiser.fmod.fmod_path_authorization import validate_path_authorization
from batchweaponiser.fmod.fmod_path_changes import normalize_namespace, predict_path_change, verify_path_change_delta
from batchweaponiser.fmod.fmod_path_preservation import (
    digest, normalize_preservation_graph, preservation_roots, verify_path_preservation_delta,
)


def _validate_state(namespace: dict[str, Any], graph: dict[str, Any]) -> None:
    ns = normalize_namespace(namespace, reader_sha256=namespace.get("reader_sha256", ""))
    if (not ns["namespace_complete"] or not namespace.get("namespace_sha256")
            or ns["namespace_sha256"] != namespace["namespace_sha256"]):
        raise ValueError("path journal requires an intact complete namespace")
    state = normalize_preservation_graph(graph, reader_sha256=graph.get("reader_sha256", ""),
                                         expected_roots=preservation_roots(namespace))
    if (not state["reachable_complete"] or not graph.get("preservation_sha256")
            or state["preservation_sha256"] != graph["preservation_sha256"]
            or graph.get("project_path") != namespace["project_path"]
            or graph.get("workspace_id") != namespace["workspace_id"]):
        raise ValueError("path journal graph is incomplete or from another project")
    rows = {row["id"]: row for row in graph["nodes"]}
    for row in namespace["nodes"]:
        node = rows[row["id"]]
        if (node["entity"] != row["entity"]
                or (row["entity"] == "Event" and node["path"] != row["path"])
                or (row["entity"] != "MasterEventFolder" and node["properties"].get("name") != row["name"])):
            raise ValueError("path journal namespace/graph disagree")


def _same_state(left_ns: dict[str, Any], left_graph: dict[str, Any],
                right_ns: dict[str, Any], right_graph: dict[str, Any]) -> bool:
    return (left_ns["namespace_sha256"] == right_ns["namespace_sha256"]
            and left_graph["preservation_sha256"] == right_graph["preservation_sha256"])


def prepare_path_journal(namespace: dict[str, Any], graph: dict[str, Any], change: dict[str, Any],
                          authorization_scope: dict[str, Any]) -> dict[str, Any]:
    """Capture a single exact step and its before state, not an executable token."""
    _validate_state(namespace, graph)
    preview, predicted = predict_path_change(namespace, change)
    authorization = validate_path_authorization(namespace, change, authorization_scope)
    if not authorization["authorization_verified"]:
        raise ValueError("path journal is not independently authorized: " + "; ".join(authorization["problems"]))
    # Resolve forward and inverse commands by GUID before any rename can make
    # the original path ambiguous or allow it to identify a replacement object.
    action = preview["action"]
    field = "new_name" if action == "set_name" else "new_parent"
    forward = {"action": action, "ref": preview["target_id"],
               field: preview["new_name"] if action == "set_name" else preview["new_parent_id"]}
    inverse = {"action": action, "ref": preview["target_id"],
               field: preview["expected_name"] if action == "set_name" else preview["expected_parent_id"]}
    record = {"schema": 1, "before_namespace": copy.deepcopy(namespace), "before_graph": copy.deepcopy(graph),
        "forward": forward, "inverse": inverse, "expected_after_namespace": predicted,
        "authorization_scope": authorization["authorization_scope"], "idempotent": preview["idempotent"]}
    record["journal_sha256"] = digest(record)
    return record


def validate_path_journal(record: dict[str, Any]) -> None:
    keys = {"schema", "before_namespace", "before_graph", "forward", "inverse", "expected_after_namespace",
            "authorization_scope", "idempotent", "journal_sha256"}
    if not isinstance(record, dict) or set(record) != keys or record["schema"] != 1:
        raise ValueError("invalid path journal shape")
    unsigned = {key: value for key, value in record.items() if key != "journal_sha256"}
    if digest(unsigned) != record["journal_sha256"]:
        raise ValueError("path journal integrity check failed")
    rebuilt = prepare_path_journal(record["before_namespace"], record["before_graph"],
                                    record["forward"], record["authorization_scope"])
    if rebuilt != record:
        raise ValueError("path journal inverse or predicted state differs from its reviewed intent")


def recheck_path_journal(record: dict[str, Any], namespace: dict[str, Any], graph: dict[str, Any]) -> dict[str, Any]:
    """Compare both fresh inventories; this check must also be atomic at the setter."""
    validate_path_journal(record)
    _validate_state(namespace, graph)
    if not _same_state(record["before_namespace"], record["before_graph"], namespace, graph):
        raise ValueError("path namespace or reachable graph changed immediately before dispatch")
    return {"cas_verified": True, "write_required": not record["idempotent"],
        "journal_sha256": record["journal_sha256"], "change": copy.deepcopy(record["forward"]),
        "expected_namespace_sha256": namespace["namespace_sha256"],
        "expected_preservation_sha256": graph["preservation_sha256"],
        "executable": False, "writes_performed": False}


def assess_path_recovery(record: dict[str, Any], namespace: dict[str, Any] | None,
                         graph: dict[str, Any] | None, *, dispatch_attempted: bool) -> dict[str, Any]:
    """Read back after any outcome, including timeout/after-write exceptions.

    An inverse is offered only when the entire observed state is the precise
    expected result of this step. A third value anywhere refuses recovery. The
    future fixed mutator must recheck the returned expected hashes before the
    inverse setter; this function cannot close that time-of-check race itself.
    """
    validate_path_journal(record)
    if type(dispatch_attempted) is not bool:
        raise ValueError("dispatch_attempted must be an explicit boolean")
    result = {"journal_sha256": record["journal_sha256"], "dispatch_attempted": dispatch_attempted,
        "writes_may_have_applied": dispatch_attempted, "state_uncertain": dispatch_attempted,
        "recovery_available": False, "inverse_command": None, "problems": [],
        "current_namespace": copy.deepcopy(namespace), "current_graph": copy.deepcopy(graph),
        "reachable_content_restored": False, "rollback_confirmed": False,
        "metadata_verified": False, "executable": False}
    try:
        if not isinstance(namespace, dict) or not isinstance(graph, dict):
            raise ValueError("current namespace or reachable graph could not be read")
        _validate_state(namespace, graph)
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        result.update(status="unreadable", state_uncertain=True)
        result["problems"].append(str(exc))
        return result
    if _same_state(record["before_namespace"], record["before_graph"], namespace, graph):
        result.update(status="before_state", reachable_content_restored=True)
        return result  # No restore setter is needed, even if a call was attempted.
    if not dispatch_attempted:
        result.update(status="external_change")
        result["problems"].append("state changed without dispatch; no inverse is authorized")
        return result
    try:
        verify_path_change_delta(record["before_namespace"], namespace, record["forward"])
        verify_path_preservation_delta(record["before_graph"], graph, record["before_namespace"], record["forward"])
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        result.update(status="conflict", state_uncertain=True)
        result["problems"].append(str(exc))
        return result
    result.update(status="expected_after_state", recovery_available=True)
    result["inverse_command"] = {"change": copy.deepcopy(record["inverse"]),
        "expected_namespace_sha256": namespace["namespace_sha256"],
        "expected_preservation_sha256": graph["preservation_sha256"],
        "required_final_namespace_sha256": record["before_namespace"]["namespace_sha256"],
        "required_final_preservation_sha256": record["before_graph"]["preservation_sha256"],
        "journal_sha256": record["journal_sha256"]}
    return result


def verify_path_recovery(record: dict[str, Any], namespace: dict[str, Any], graph: dict[str, Any]) -> dict[str, Any]:
    """Require exact restoration, including ordered parent members. Never repair extras."""
    validate_path_journal(record)
    _validate_state(namespace, graph)
    confirmed = _same_state(record["before_namespace"], record["before_graph"], namespace, graph)
    return {"journal_sha256": record["journal_sha256"],
        "reachable_content_restored": confirmed, "rollback_confirmed": False,
        "state_uncertain": True, "metadata_verified": False, "executable": False,
        "requires_metadata_and_session_verification": True,
        "problems": [] if confirmed else ["inverse did not restore the exact before state; no additional repairs are authorized"],
        "current_namespace": copy.deepcopy(namespace), "current_graph": copy.deepcopy(graph)}


def persist_path_journal(state: Any, plan_id: str, record: dict[str, Any],
                         assessment: dict[str, Any] | None = None) -> Path:
    """Write an immutable full record into the owning tool state, never a project.

    Failure propagates: callers must not dispatch when the before journal could
    not be persisted. These artifacts are evidence, not trusted confirmation
    tokens. Recovery always revalidates the journal and fresh live inventories.
    """
    from batchweaponiser.fmod.fmod_adapter import derive_project_key
    from batchweaponiser.fmod.fmod_state import ProjectState, write_json_atomic

    validate_path_journal(record)
    namespace = record["before_namespace"]
    key = derive_project_key(workspace_id=namespace["workspace_id"], project_file=namespace["project_path"])
    if not isinstance(state, ProjectState) or state.project_key != key:
        raise ValueError("path journal state directory belongs to another project")
    if assessment is not None and assessment.get("journal_sha256") != record["journal_sha256"]:
        raise ValueError("path assessment belongs to another journal")
    # The exclusive directory allocation also prevents replacing an earlier
    # record even if the random suffix collides. Never reuse a failed attempt.
    directory = state.plan_dir(plan_id) / ("path-step-" + secrets.token_hex(12))
    directory.mkdir(parents=True, exist_ok=False)
    target = directory / "journal.json"
    write_json_atomic(target, {"kind": "fmod_path_journal_evidence", "schema": 1,
        "recorded_at": datetime.now(timezone.utc).isoformat(), "journal": record,
        "assessment": assessment})
    return target
