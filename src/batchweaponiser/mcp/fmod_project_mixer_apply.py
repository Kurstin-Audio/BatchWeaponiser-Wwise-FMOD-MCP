"""Isolated project-mixer branch of the public FMOD Apply lifecycle."""
from __future__ import annotations

import hashlib
import json
import os
import stat
import time
from pathlib import Path

from batchweaponiser.fmod.fmod_core import OFFICIAL_UNFRAMED_EVAL_MAX_WIRE_BYTES
from batchweaponiser.fmod.fmod_metadata_semantics import MAX_CONTENT_BYTES, MAX_CONTENT_FILES
from batchweaponiser.fmod.fmod_project_mixer import (
    bind_project_mixer_write, describe_mixer_intent, verify_project_mixer_inverse_edges,
)
from batchweaponiser.fmod.fmod_project_mixer_metadata import (
    classify_project_mixer_recovery_residue, verify_project_mixer_metadata,
    verify_project_mixer_recovery_preimage,
)
from batchweaponiser.fmod.fmod_state import (
    ProjectMutationLease, ProjectState, StateError, TokenStore, canonical_plan_hash, write_json_atomic,
)

from batchweaponiser.mcp.fmod_lease_completion import consume_registered_token, run_with_lease_report

STUDIO = (2, 3, 9, 155646)
QUALIFIED = frozenset({"create_mixer_vca", "create_mixer_return", "add_mixer_send", "create_mixer_snapshot"})
BRIDGE_SOURCES = Path(__file__).resolve().parents[1] / "fmod/fmod_bridge"


def _test_failure(identity: dict, operation: str) -> str | None:
    """Test entry points may inject a fixed failure. MCP inputs never reach this."""
    return None


def _hash(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _files(root: Path, *, missing=False) -> dict[str, bytes]:
    def checked(path):
        info = path.lstat()
        if path.is_symlink() or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("Linked mixer evidence path: " + str(path))
        return info

    if missing and not root.exists() and not root.is_symlink():
        return {}
    if not stat.S_ISDIR(checked(root).st_mode):
        raise ValueError("Mixer evidence root is not a directory")
    result = {}
    size = 0
    def read_error(exc):
        raise exc
    for folder, dirs, files in os.walk(root, onerror=read_error, followlinks=False):
        for name in dirs:
            checked(Path(folder) / name)
        for name in files:
            path = Path(folder) / name
            info = checked(path)
            if (not stat.S_ISREG(info.st_mode) or len(result) >= MAX_CONTENT_FILES
                    or size + info.st_size > MAX_CONTENT_BYTES):
                raise ValueError("Mixer Metadata evidence exceeds its supported scope")
            with path.open("rb") as handle:
                data = handle.read(MAX_CONTENT_BYTES - size + 1)
            size += len(data)
            if size > MAX_CONTENT_BYTES:
                raise ValueError("Mixer Metadata evidence exceeded its byte limit")
            result[path.relative_to(root).as_posix()] = data
    return result


def _digests(files: dict[str, bytes]) -> dict[str, str]:
    return {rel: _hash(data) for rel, data in sorted(files.items())}


def _check_claim(store: TokenStore, spent) -> None:
    current = store.read(spent.token_id)
    claim = store._claim_path(spent.token_id).read_bytes().decode("ascii")
    if (current.to_dict() != spent.to_dict() or spent.consumed_at is None
            or claim != str(spent.consumed_at) or time.time() >= spent.expires_at):
        raise ValueError("Project mixer one-use permission is missing, changed or expired")


def _snapshot(root: Path, files: dict[str, bytes]) -> None:
    root.mkdir()
    for name, value in files.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as handle:
            handle.write(value)
            handle.flush()
            os.fsync(handle.fileno())


def _sources(binding: dict) -> tuple[bytes, bytes]:
    runtime = (BRIDGE_SOURCES / "project_mixer_runtime.js").read_bytes()
    host = (BRIDGE_SOURCES / "project_mixer_apply_host.js").read_bytes()
    if _hash(runtime) != binding["runtime_source_sha256"]:
        raise ValueError("Project mixer factory source changed")
    return runtime, host


def _expression(binding: dict, identity: dict, sources: tuple[bytes, bytes], action: str, proof=None, fault=None) -> str:
    observations = {}
    for ref, row in binding["observations"].items():
        relationships = {}
        for name, rel in row["relationships"].items():
            if rel["count"] != len(rel["destinations"]):
                raise ValueError(f"Incomplete mixer relationship: {ref}.{name}")
            relationships[name] = rel["destinations"]
        observations[ref] = {"id": row["id"], "entity": row["entity"], "name": row["name"],
                             "volume": row["properties"].get("volume"), "relationships": relationships}
    native_binding = {**binding, "observations": observations}
    intent = describe_mixer_intent(binding["operation"], binding["data"])
    literals = json.dumps([native_binding, STUDIO, identity["unsaved_metadata_dir"], intent, action, proof, fault],
                          ensure_ascii=True, separators=(",", ":"))
    expression = ("(function(){" + "\n".join(source.decode("utf-8") for source in sources)
                  + "\nreturn JSON.stringify(runProjectMixerApply.apply(null," + literals + "));})()")
    if len(expression.encode("utf-8")) + 2 > OFFICIAL_UNFRAMED_EVAL_MAX_WIRE_BYTES:
        raise ValueError("Exact mixer execution exceeds the existing Studio wire budget")
    return expression


def _settled(adapter, identity: dict) -> tuple[dict, dict]:
    from batchweaponiser.mcp.fmod_apply_tools import _live_identity

    deadline = time.monotonic() + 3
    sample = None
    stable = 0
    while time.monotonic() < deadline:
        _live_identity(adapter, expected=identity, allow_dirty=True)
        current = (_files(Path(identity["metadata_dir"])), _files(Path(identity["unsaved_metadata_dir"]), missing=True))
        stable = stable + 1 if sample == current else 1
        if stable >= 3 and time.monotonic() <= deadline:
            return current
        sample = current
        time.sleep(0.04)
    raise ValueError("Mixer Metadata did not provide three stable samples within three seconds")


def _prepare(adapter, normalized, scope, identity, abort):
    from batchweaponiser.mcp.fmod_apply_tools import _live_identity

    binding = bind_project_mixer_write(normalized, scope, adapter)
    fault = _test_failure(identity, binding["operation"])
    if fault not in (None, "after_add:slaves", "after_set:output", "after_set:owner", "after_set:snapshot"):
        raise ValueError("Unrecognized internal qualification fault")
    sources = _sources(binding)
    expression = _expression(binding, identity, sources, "create", fault=fault)
    files = _files(Path(identity["metadata_dir"]))
    if _files(Path(identity["unsaved_metadata_dir"]), missing=True):
        raise ValueError("Mixer Apply requires empty pending Metadata")
    _live_identity(adapter, expected=identity)
    plan = {
        "id": normalized.id, "target": "fmod", "action": "project_mixer_apply",
        "binding": binding, "declared_targets": [item["ref"] for item in binding["authorization_scope"]["existing_objects"]],
        "runtime_identity": identity, "metadata_before": _digests(files),
        "project_sha256": _hash(Path(identity["project_file"]).read_bytes()),
        "host_sha256": _hash(sources[1]), "wire_sha256": _hash(expression.encode("utf-8")),
        "abort_after_successful_readback": abort, "internal_qualification_fault": fault,
    }
    return plan, sources, expression, files


def run_project_mixer_apply(adapter, normalized, operation: str, *, confirmed: str, scope, dry_run: bool,
                            ack: bool, ack_metadata: bool, token: str | None, abort: bool) -> dict:
    from batchweaponiser.mcp.fmod_apply_tools import FmodApplyRefused, _confirm_path, _live_identity, _persist_result, _preview

    if operation not in QUALIFIED:
        raise FmodApplyRefused("Project mixer operation is preview-only until native recovery is qualified.",
                              phase="project_mixer_recovery_unproved", confirmation=None,
                              writes_may_have_applied=False, state_uncertain=False)
    if scope is None:
        raise ValueError("Project mixer Apply requires an exact independent authorization_scope")
    bind_project_mixer_write(normalized, scope)
    identity = _live_identity(adapter)
    _confirm_path(confirmed, identity["project_file"])
    if (os.name != "nt" or tuple(identity["version_tuple"]) != STUDIO[:3]
            or not identity["studio_version"].endswith("Build #155646") or not Path(identity["project_file"]).is_absolute()):
        raise ValueError("Project mixer Apply is qualified for the tested Windows Studio build 2.03.09/155646")
    state = ProjectState.for_key(identity["project_key"])
    if dry_run:
        plan, _, _, _ = _prepare(adapter, normalized, scope, identity, abort)
        return _preview(state, plan, identity, ack_no_transaction=ack, ack_metadata_changes=ack_metadata)
    if not token:
        raise FmodApplyRefused("An independent project mixer Apply token is required")
    store = TokenStore(state)

    def perform(outcome):
        current, sources, expression, before = _prepare(adapter, normalized, scope, identity, abort)
        try:
            recorded = store.read(token)
        except StateError as exc:
            raise FmodApplyRefused(str(exc)) from exc
        if (recorded.target != "fmod" or recorded.stage != "apply" or recorded.plan_id != normalized.id
                or recorded.project_key != state.project_key or recorded.consumed_at is not None
                or not recorded.ack_no_transaction or not recorded.ack_touches_disk
                or recorded.plan_hash != canonical_plan_hash(current)):
            raise FmodApplyRefused("Project mixer plan, identity, permission or token changed after preview")
        _confirm_path(recorded.project_path, identity["project_file"])
        journal = state.plan_dir(normalized.id) / ("mixer_" + token)
        journal.mkdir()
        _snapshot(journal / "before", before)
        if _files(journal / "before") != before or _files(Path(identity["metadata_dir"])) != before:
            raise ValueError("Project mixer full preimage did not match the durable snapshot")
        _live_identity(adapter, expected=identity)
        result = {"ok": False, "dry_run": False, "phase": "reviewed", "plan_id": normalized.id,
                  "token": token, "state_uncertain": False, "writes_may_have_applied": False,
                  "content_rollback_confirmed": False, "rollback_confirmed": False, "journal_path": journal.as_posix()}
        outcome.update(plan=current, result=result)
        spent = consume_registered_token(store, recorded, result, stage="apply", plan=current, project_path=identity["project_file"])
        write_json_atomic(journal / "before_dispatch.json", {"wire_sha256": current["wire_sha256"], "permission": spent.to_dict()})
        _execute(adapter, identity, current, before, sources, expression, journal, result, store, spent)
        return result

    return run_with_lease_report(ProjectMutationLease(state, stage="apply"), perform,
                                 lambda plan, result: _persist_result(state, plan, result))


def _error(exc: Exception) -> dict:
    return {"message": str(exc), "type": type(exc).__name__}


def _execute(adapter, identity, current, before, sources, expression, journal, result, store, spent):
    from batchweaponiser.mcp.fmod_apply_tools import _live_identity

    binding = current["binding"]
    result["phase"] = "check_native_dispatch"
    try:
        _check_claim(store, spent)
        if _sources(binding) != sources:
            raise ValueError("Fixed mixer runtime changed before dispatch")
        result.update(phase="native_create", writes_may_have_applied=True, state_uncertain=True)
        native = adapter._client.evaluate(expression, kind="write").json()
        write_json_atomic(journal / "native_create.json", native)
        result["native_create"] = native
        proof = native.get("proof")
        saved, pending = _settled(adapter, identity)
        _snapshot(journal / "after_create_saved", saved)
        _snapshot(journal / "after_create_pending", pending)
        result["observed_after_create"] = {"saved": _digests(saved), "pending": _digests(pending)}
        if saved != before or _hash(Path(identity["project_file"]).read_bytes()) != current["project_sha256"]:
            raise ValueError("Saved project changed during mixer Apply")
        if native.get("writes_attempted") is False and not pending:
            result.update(writes_may_have_applied=False, state_uncertain=False)
            raise ValueError(native.get("error") or "Mixer native write was not attempted")
        if type(proof) is not dict:
            raise ValueError("No trustworthy causal mixer birth receipt. Recovery is refused.")
        try:
            if native.get("ok") is not True:
                raise ValueError(native.get("error") or "Native mixer creation failed")
            after = {ref: adapter.describe_mixer_object(old["id"]) for ref, old in binding["observations"].items()}
            verify_project_mixer_inverse_edges(binding, after, proof["root"], proof["volume_properties"])
            result["change_report"] = verify_project_mixer_metadata(binding, before, saved, pending, proof["root"],
                                                                   proof["children"], proof["volume_properties"])
            _live_identity(adapter, expected=identity, allow_dirty=True)
            if not current["abort_after_successful_readback"]:
                result.update(ok=True, phase="complete", writes_may_have_applied=False, writes_applied=True,
                              state_uncertain=False)
                return
            raise ValueError("Requested abort after successful mixer readback")
        except Exception as exc:
            result["error"] = _error(exc)

        result["phase"] = "review_owned_recovery"
        preimage = verify_project_mixer_recovery_preimage(binding, before, pending, proof)
        reverse = _expression(binding, identity, sources, "recover", proof=proof)
        write_json_atomic(journal / "before_recovery.json", {"preimage": preimage, "proof": proof,
                                                            "wire_sha256": _hash(reverse.encode("utf8"))})
        _live_identity(adapter, expected=identity, allow_dirty=True)
        _check_claim(store, spent)
        if (_sources(binding) != sources or _files(Path(identity["metadata_dir"])) != before
                or _files(Path(identity["unsaved_metadata_dir"]), missing=True) != pending):
            raise ValueError("Project mixer recovery preimage, permission or source changed before deletion")
        result["phase"] = "native_recover"
        recovered = adapter._client.evaluate(reverse, kind="write").json()
        write_json_atomic(journal / "native_recovery.json", recovered)
        result["native_recovery"] = recovered
        final_saved, residue = _settled(adapter, identity)
        _snapshot(journal / "after_recovery_saved", final_saved)
        _snapshot(journal / "after_recovery_pending", residue)
        result["observed_after_recovery"] = {"saved": _digests(final_saved), "pending": _digests(residue)}
        result["recovery_residue"] = classify_project_mixer_recovery_residue(before, residue, proof["census_delta"])
        restored = (recovered.get("ok") is True and recovered.get("deletes") == [proof["root"]]
                    and recovered.get("owned_absent") == sorted(proof["census_delta"])
                    and final_saved == before and not result["recovery_residue"]["unexpected"]
                    and _hash(Path(identity["project_file"]).read_bytes()) == current["project_sha256"])
        if restored:
            for ref, row in binding["observations"].items():
                if adapter.describe_mixer_object(row["id"]) != row:
                    raise ValueError(f"Existing mixer object did not restore: {ref}")
            _live_identity(adapter, expected=identity, allow_dirty=bool(residue))
        result.update(phase="recovered" if restored else "recovery_unproved", state_uncertain=not restored,
                      writes_may_have_applied=not restored, content_rollback_confirmed=restored,
                      rollback_confirmed=restored and not residue)
    except Exception as exc:
        result["recovery_error" if "error" in result else "error"] = _error(exc)
        if result["writes_may_have_applied"]:
            try:
                saved, pending = _settled(adapter, identity)
                _snapshot(journal / "failure_saved", saved)
                _snapshot(journal / "failure_pending", pending)
                result["observed_on_failure"] = {"saved": _digests(saved), "pending": _digests(pending)}
            except Exception as observation_error:
                result["failure_observation_error"] = _error(observation_error)
