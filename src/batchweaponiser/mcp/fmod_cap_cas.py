"""Single native CAS for physical contracts too large for a beginPlan TCP frame."""
import hashlib
import json
from pathlib import Path
import secrets
import time

from batchweaponiser.fmod.fmod_core import OFFICIAL_UNFRAMED_EVAL_MAX_WIRE_BYTES
from batchweaponiser.fmod.fmod_install import read_bridge_source
from batchweaponiser.fmod.fmod_instance_limit_graph import _bundle_source
from batchweaponiser.fmod.fmod_instance_limit_metadata import verify_instance_limit_metadata
from batchweaponiser.fmod.fmod_instance_limit_transaction import build_instance_limit_state_contract
from batchweaponiser.fmod.fmod_source_manifest import packaged_source_manifest
from batchweaponiser.fmod.fmod_state import TokenStore, canonical_plan_hash, write_json_atomic
from .fmod_event_reference_lifecycle import _NativeLease, _layers, _snapshot_content
from .fmod_lease_completion import consume_registered_token, run_with_lease_report
from .fmod_stage_pairs import _require
from . import fmod_apply_tools as apply


def _script():
    source = read_bridge_source().text
    sha = source[source.index("    function sha256Utf8("):source.index("    function reviewLiveEventGraph(")]
    body = (Path(__file__).parents[1]/"fmod/fmod_bridge/physical_cap_cas.js").read_text("utf8")
    _require(hashlib.sha256(body.encode()).hexdigest() ==
             "2e78079292351274658d03d67d372e4a5e5256958478e4aa8a89b90af4a7c6ba", "Unexpected physical writer")
    return _bundle_source().decode() + "\n" + sha + body


def _call(adapter, contract, observed, script, *, write):
    raw = observed["transport_receipts"][-1]["value"]
    owner = contract["owner"]
    identity = contract["project_identity"]
    digest = hashlib.sha256(raw.encode()).hexdigest()
    data = dict(project=identity["project_path"], workspace=identity["workspace_id"],
                event=owner["event"], mixer=owner["mixer"], stealing=owner["instance_stealing_raw"],
                before=owner["current"], value=contract["request"]["value"], apply=write,
                nonce=observed["observations"]["probe_nonce"], digest=digest, challenge=secrets.token_hex(16))
    wire = "(function(){\n" + script + "\nreturn physicalCapCAS(" + json.dumps(data) + ");})()"
    _require(len(wire.encode()) + 1 <= OFFICIAL_UNFRAMED_EVAL_MAX_WIRE_BYTES, "Physical request too large")
    receipt = adapter.client.evaluate(wire, kind="apply" if write else "read").json()
    _require(receipt.get("digest") == digest and (receipt.get("challenge") == data["challenge"]
             if write else receipt.get("ready") is True), "Unbound physical receipt")
    return receipt


def run_cap_cas(adapter, state, execution, identity, evidence, dry_run, token, ack_no_transaction, ack_metadata):
    _require(all(type(v) is bool for v in (dry_run, ack_no_transaction, ack_metadata)), "Boolean flags required")
    store = TokenStore(state)
    from .fmod_instance_limit_lifecycle import _location
    project = identity["project_file"]
    from .fmod_instance_limit_lifecycle import _state_root
    _state_root(state, identity)
    parent = state.plan_dir(execution["id"])
    if dry_run and not parent.exists():
        parent.mkdir(exist_ok=False)
    _require(_location(state, execution, identity) == parent, "Physical state location changed")
    detail = execution["instance_limit_execution"]
    contract = detail["contract"]
    source = _script()
    plan = dict(execution, physical_cas_sha256=hashlib.sha256(source.encode()).hexdigest())
    plan["plan_hash"] = canonical_plan_hash(plan)
    _require(len(json.dumps(plan, ensure_ascii=True)) <= 8*1024*1024, "Physical CAS plan too large")
    _call(adapter, contract, evidence["state"], source, write=False)
    if dry_run:
        result = dict(ok=True, dry_run=True, plan=plan, public_execution_qualified=False)
        if ack_no_transaction and ack_metadata:
            issued = store.mint(stage="apply", target="fmod", project_path=project, plan_id=plan["id"],
                                plan=plan, declared_targets=plan["declared_targets"],
                                ack_no_transaction=True, ack_touches_disk=True)
            result["confirmation"] = dict(token=issued.token_id, expires_at=issued.expires_at)
        return result

    def perform(outcome):
        recorded = store.read(token)
        _require(recorded.stage == "apply" and recorded.target == "fmod" and recorded.plan_id == plan["id"]
                 and recorded.ack_no_transaction and recorded.ack_touches_disk and ack_metadata and ack_no_transaction
                 and recorded.consumed_at is None and recorded.expires_at > time.time()
                 and recorded.plan_hash == canonical_plan_hash(plan), "Stale physical token")
        original = evidence["metadata_content"]
        snapshot = _snapshot_content(parent, recorded.token_id, original)
        write_json_atomic(parent/("cap_plan_"+recorded.token_id+".json"), plan)
        result = dict(ok=False, dry_run=False, token=token, plan_id=plan["id"], saved=False, phase="claim",
                      snapshot=str(snapshot), state_uncertain=True, rollback_confirmed=False,
                      writes_may_have_applied=False)
        outcome.update(plan=plan, result=result)
        apply._live_identity(adapter, expected=identity)
        current = adapter.inspect_event_physical_state(contract["owner"]["event"], max_objects=10000)
        _require(build_instance_limit_state_contract(contract["request"],contract["authorization_scope"],current)
                 == contract, "Physical contract changed during snapshot")
        saved, pending, dirs, saved_dirs = _layers(project)
        _require(not dirs and not pending and saved == original and saved_dirs == detail["saved_metadata_directories"]
                 and packaged_source_manifest() == detail["sources"] and _script() == source,
                 "Physical metadata or sources changed")
        consume_registered_token(store, recorded, result, stage="apply", plan=plan, project_path=project)
        apply._live_identity(adapter, expected=identity)
        result.update(phase="dispatch", writes_may_have_applied=True)
        receipt = _call(adapter, contract, current, source, write=True)
        result.update(phase="readback", receipt=receipt)
        apply._live_identity(adapter, expected=identity, allow_dirty=True)
        after = adapter.inspect_event_physical_state(contract["owner"]["event"], max_objects=10000)
        result["physical_state_sha256"] = after.get("physical_state_sha256")
        _require(after["complete"] and after["project_identity"] == contract["project_identity"],
                 "Incomplete independent physical read")
        success = receipt.get("ok") is True
        expected = contract["expected_after" if success else "before"]
        _require(after["graph"]["graph_sha256"] == contract["after_event_graph_sha256" if success
                 else "before_event_graph_sha256"] and after["observations"]["census"]["passes"]["first"]
                 == expected["census"], "Independent physical delta differs")
        for _ in range(40):
            saved, pending, dirs, saved_dirs = _layers(project)
            if pending or not success:
                break
            time.sleep(0.05)
        _require(saved_dirs == detail["saved_metadata_directories"] and set(dirs) <= {"Event"},
                 "Unexpected physical directory changes")
        result["metadata"] = verify_instance_limit_metadata(contract, current, detail["metadata_contract"],
            original, saved, pending, restoring=not success, allow_restored_pending=not success)
        apply._live_identity(adapter, expected=identity, allow_dirty=True)
        _require(_layers(project) == (saved,pending,dirs,saved_dirs) and packaged_source_manifest()==detail["sources"],
                 "Physical files changed during readback")
        result.update(ok=success, phase="verified_pending" if success else "verified_original",
                      state_uncertain=False, rollback_confirmed=not success and receipt.get("restored") is True)
        return result

    return run_with_lease_report(_NativeLease(state, stage="apply"), perform,
                                 lambda p, r: apply._persist_result(state, p, r))
