"""Explicit, preview-bound edits and deletion of an existing FMOD Event."""
import hashlib
import json
import math
import re
import time
from pathlib import Path
from xml.etree import ElementTree as ET

from batchweaponiser.fmod.fmod_core import OFFICIAL_UNFRAMED_EVAL_MAX_WIRE_BYTES
from batchweaponiser.fmod.fmod_state import (
    ProjectMutationLease, ProjectState, TokenStore, canonical_plan_hash, diff_fingerprints,
    snapshot_metadata, write_json_atomic,
)
from .fmod_apply_tools import (
    _POST_WRITE_STABLE_SAMPLES, _confirm_path, _live_identity, _persist_result,
    _settled_post_write_observation,
)
from .fmod_lease_completion import consume_registered_token, run_with_lease_report
from .fmod_save_tools import _fingerprint_summary, _verify_snapshot
from .fmod_stage_pairs import _guids, _require, _tree

PLAN = "confirmed_fmod_event_change"
KINDS = ("edit_event", "delete_event")
EVENT_FIELDS = {"name", "note", "volume", "pitch", "output", "folder", "banks"}
INSTRUMENT_FIELDS = {"volume", "pitch", "start", "length", "looping", "isCutoff",
                     "triggerProbability", "triggerProbabilityEnabled"}
SCRIPT_HASH = 'bd9c4e4459e08d1d7cc1988535b3f13181a9fd79ee0f03595d71c6339b16a859'


def accepts(operations):
    return isinstance(operations, list) and any(isinstance(op, dict) and op.get("type") in KINDS
                                                for op in operations)


def matches(plan):
    return isinstance(plan, dict) and (plan.get("id") == PLAN or accepts(plan.get("operations")))


def check_changes(changes, instrument):
    allowed = INSTRUMENT_FIELDS if instrument else EVENT_FIELDS
    _require(type(changes) is dict and changes and set(changes) <= allowed, "Unsupported or empty changes")
    for key, value in changes.items():
        if key in {"output", "folder"}:
            _guids([value])
        elif key == "banks":
            _require(type(value) is list, "banks is the full desired list of Bank GUIDs")
            _guids(value)
        elif key == "name":
            _require(type(value) is str and value.strip() == value and re.fullmatch(r"[^/\\\x00-\x1f]+", value),
                     "Event name must be a single nonempty path segment")
        elif key == "note":
            _require(type(value) is str, "Expected a text note")
        elif key in {"looping", "isCutoff", "triggerProbabilityEnabled"}:
            _require(type(value) is bool, "Expected a boolean")
        else:
            _require(type(value) in (int, float) and math.isfinite(value), "Expected a finite number")
            if key == "length":
                _require(value > 0, "Length must be positive")
            if key == "start":
                _require(value >= 0, "Negative start")
            if key == "triggerProbability":
                _require(0 <= value <= 100, "Expected percentage")


def draft(request, operations):
    _require(type(request) is str and accepts(operations) and len(operations) == 1,
             "Use one Event per confirmation and group field changes in changes")
    op = operations[0]
    fields = {"event", "type"}
    if "id" in op:
        _require(type(op["id"]) is str and re.fullmatch(r"[\w.-]{1,128}", op["id"]), "Invalid id")
        fields.add("id")
    _guids([op.get("event")])
    if op["type"] == "edit_event":
        if "instrument" in op:
            _guids([op["event"], op["instrument"]])
            fields.add("instrument")
        fields.add("changes")
        check_changes(op.get("changes"), "instrument" in op)
    _require(set(op) == fields, "Unexpected Event operation fields")
    return dict(id=PLAN, target="fmod", request=request, operations=operations, status="draft")


def _fixed(adapter, identity, op, expected=None):
    path = Path(__file__).parents[1] / "fmod/fmod_bridge/event_changes.js"
    script = path.read_text(encoding="utf8")
    _require(hashlib.sha256(script.encode()).hexdigest() == SCRIPT_HASH, "Event writer changed")
    args = dict(operation=op, project=identity["project_file"], workspace=identity["workspace_id"],
                mode="preview" if expected is None else "apply", expected=expected)
    wire = script.strip() + "(" + json.dumps(args, allow_nan=False, separators=(",", ":")) + ")"
    _require(len(wire.encode()) + 1 <= OFFICIAL_UNFRAMED_EVAL_MAX_WIRE_BYTES, "Request too large")
    result = adapter.client.evaluate(wire, kind="read" if expected is None else "apply").json()
    _require(isinstance(result, dict), "Malformed Studio result")
    return result


def _references(metadata, key, before):
    """Index serialized inbound relationships, including references to owned subobjects."""
    root = ET.parse(metadata / key).getroot()
    objects = {row.attrib["id"]: row.attrib["class"] for row in root.findall("object")}
    _require(objects.get(Path(key).stem) == "Event", "Wrong saved Event identity")
    references = []
    needles = {item.lower().encode() for item in objects}
    for filename in sorted(before["files"]):
        if filename == key or not filename.endswith(".xml"):
            continue
        data = (metadata / filename).read_bytes()
        if not needles.intersection(re.findall(rb"\{[a-f0-9-]{36}\}", data.lower())):
            continue
        for row in ET.fromstring(data).findall("object"):
            for link in row.findall("relationship"):
                for dest in link.findall("destination"):
                    if (dest.text or "").lower().encode() in needles:
                        references.append(dict(file=filename, source=row.get("id"), field=link.get("name"),
                                               target=dest.text))
    return references, objects


def _review(adapter, identity, plan):
    _require(plan == draft(plan["request"], plan["operations"]), "Supply the original draft")
    op = plan["operations"][0]
    metadata = Path(identity["metadata_dir"])
    before = _tree(metadata)
    key = "Event/" + op["event"] + ".xml"
    _require(key in before["files"], "Expected a saved Event in this project")
    _require(not _tree(identity["unsaved_metadata_dir"])["files"], "Save or revert pending changes first")
    model = _fixed(adapter, identity, op)
    _require(model["event"]["id"] == op["event"] and model["target"] == op.get("instrument", op["event"]),
             "Wrong live target")
    impact, owned = [], {}
    if op["type"] == "delete_event":
        impact, owned = _references(metadata, key, before)
    scope = dict(operation=op, preview=model, inbound=impact, owned_objects=owned,
                 metadata=_fingerprint_summary(before))
    return dict(plan, identity=identity, required_scope=scope, model=model, inbound=impact,
                metadata=_fingerprint_summary(before), script_sha256=SCRIPT_HASH), before


def validate(plan, adapter, scope):
    _require(plan == draft(plan["request"], plan["operations"]), "Supply the original draft")
    if adapter is None:
        return dict(plan, status="validated", apply_ready=False, live_checked=False)
    review, _ = _review(adapter, _live_identity(adapter), plan)
    _require(scope is None or (scope == review["required_scope"] and
                                canonical_plan_hash(scope) == canonical_plan_hash(review["required_scope"])),
             "Review the current changes and affected references again")
    return dict(review, status="validated", live_checked=True, apply_ready=scope is not None)


def _verify(adapter, identity, plan, receipt):
    op = plan["operations"][0]
    model = plan["model"]
    if op["type"] == "delete_event":
        _require(receipt == {"deleted": op["event"], "path": model["event"]["path"]},
                 "Wrong deletion receipt")
        for ref in (op["event"], model["event"]["path"]):
            _require(adapter.resolve(ref) is None, "Deleted Event still resolves")
    else:
        observed = _fixed(adapter, identity, op)
        _require(observed == receipt and observed["event"]["id"] == op["event"]
                 and observed["target"] == model["target"], "Unstable Event readback")
        for key, expected in model["after"].items():
            actual = observed["before"][key]
            match = (math.isclose(actual, expected, rel_tol=0, abs_tol=1e-5)
                     if type(expected) in (int, float) and type(actual) in (int, float)
                     else actual == expected)
            _require(match, "Unexpected readback for " + key)
    allowed = {"Event/" + op["event"] + ".xml"} | {row["file"] for row in plan["inbound"]}
    pending = set(_tree(identity["unsaved_metadata_dir"])["files"])
    _require(pending <= allowed, "Unexpected secondary changes. Inspect the snapshot before saving.")
    return sorted(pending)


def apply_change(adapter, draft, confirmed, scope, dry_run, ack_metadata, ack_no_transaction, token):
    _require(matches(draft), "Expected a confirmed Event change")
    _require(not dry_run or token is None, "Do not send a token during preview")
    op = draft["operations"][0]
    _require(all(type(x) is bool for x in (dry_run, ack_metadata, ack_no_transaction)), "Boolean flags required")
    ack = ack_metadata and ack_no_transaction
    _require(dry_run or (ack and type(token) is str and token), "Both acknowledgements and Apply token required")
    identity = _live_identity(adapter)
    project = identity["project_file"]
    _confirm_path(confirmed, project)
    plan, before = _review(adapter, identity, draft)
    if dry_run and not ack and scope is None:
        return dict(ok=True, dry_run=True, plan=plan, required_scope=plan["required_scope"])
    _require(scope == plan["required_scope"] and canonical_plan_hash(scope) == canonical_plan_hash(plan["required_scope"]),
             "Exact independent edit scope required")
    state = ProjectState.for_key(identity["project_key"]).ensure()
    store = TokenStore(state)
    targets = [op["event"]]
    if "instrument" in op:
        targets.append(op["instrument"])
    changes = op.get("changes", {})
    targets.extend(changes[key] for key in ("folder", "output") if key in changes)
    targets.extend(changes.get("banks", []))
    if dry_run:
        result = dict(ok=True, dry_run=True, plan=plan)
        if ack:
            issued = store.mint(stage="apply", target="fmod", project_path=project, plan_id=PLAN, plan=plan,
                                declared_targets=targets, ack_no_transaction=True, ack_touches_disk=True)
            result["confirmation"] = dict(token=issued.token_id, expires_at=issued.expires_at)
        return result

    def perform(outcome):
        recorded = store.read(token)
        _require(recorded.plan_id == PLAN and recorded.target == "fmod" and recorded.stage == "apply"
                 and recorded.ack_no_transaction and recorded.ack_touches_disk and recorded.consumed_at is None
                 and recorded.expires_at > time.time() and recorded.plan_hash == canonical_plan_hash(plan),
                 "Stale or invalid edit token")
        folder = state.plan_dir(PLAN) / ("before_" + recorded.token_id)
        snapshot_metadata(identity["metadata_dir"], folder / "Metadata")
        _verify_snapshot(before, folder / "Metadata")
        write_json_atomic(folder / "plan.json", plan)
        refreshed, _ = _review(adapter, _live_identity(adapter, expected=identity), draft)
        _require(refreshed == plan, "Edit changed before dispatch")
        result = dict(ok=False, saved=False, dry_run=False, token=token, phase="claim", snapshot=str(folder),
                      state_uncertain=True, rollback_confirmed=False, writes_may_have_applied=False)
        outcome.update(plan=plan, result=result)
        consume_registered_token(store, recorded, result, stage="apply", plan=plan, project_path=project)
        try:
            _live_identity(adapter, expected=identity)
            _require(diff_fingerprints(before, _tree(identity["metadata_dir"]))["identical"],
                     "Metadata changed during claim")
            result.update(phase="dispatch", writes_may_have_applied=True)
            receipt = _fixed(adapter, identity, op, plan["model"])
            result.update(phase="readback", receipt=receipt)
            _live_identity(adapter, expected=identity, allow_dirty=True)
            # Studio can acknowledge an edit before publishing its pending XML.
            observation = _settled_post_write_observation(
                adapter, metadata_dir=Path(identity["metadata_dir"]),
                unsaved_metadata_dir=Path(identity["unsaved_metadata_dir"]),
                expected_identity=identity,
            )
            result["settlement"] = {k: observation[k] for k in ("samples", "stable_samples")}
            _require(observation["stable_samples"] >= _POST_WRITE_STABLE_SAMPLES,
                     "Event Metadata did not settle")
            settled = observation["pending_unsaved"]
            pending = _verify(adapter, identity, plan, receipt)
            if op["type"] == "edit_event" and plan["model"]["before"] != plan["model"]["after"]:
                _require("Event/" + op["event"] + ".xml" in pending,
                         "Changed Event has no pending Metadata")
            _live_identity(adapter, expected=identity, allow_dirty=True)
        finally:
            result["metadata_diff"] = diff_fingerprints(before, _tree(identity["metadata_dir"]))
            final_pending = _tree(identity["unsaved_metadata_dir"])
            result["observed_pending"] = sorted(final_pending["files"])
        _require(result["metadata_diff"]["identical"] and result["observed_pending"] == pending
                 and diff_fingerprints(settled, final_pending)["identical"],
                 "Unexpected project delta")
        result.update(ok=True, phase="verified_pending", state_uncertain=False)
        return result

    return run_with_lease_report(ProjectMutationLease(state, stage="apply"), perform,
                                 lambda p, r: _persist_result(state, p, r))
