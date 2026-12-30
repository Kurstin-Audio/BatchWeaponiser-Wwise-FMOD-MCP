"""Narrow, two-phase conversion of timeline charge/hit pairs to nested stages."""

import re
import time
from pathlib import Path
from xml.etree import ElementTree as ET

from batchweaponiser.fmod.fmod_state import (
    ProjectMutationLease, ProjectState, TokenStore, canonical_plan_hash, diff_fingerprints,
    fingerprint_tree, snapshot_metadata, write_json_atomic,
)
from .fmod_apply_tools import _confirm_path, _live_identity, _persist_result
from .fmod_lease_completion import consume_registered_token, run_with_lease_report
from .fmod_save_tools import _fingerprint_summary, _verify_snapshot

_PLAN = "nest_fmod_stage_pairs"
_GUID = re.compile(r"\{[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\}")


def _require(value, message):
    if not value:
        raise ValueError(message)


def _guids(ids):
    _require(all(isinstance(x, str) and _GUID.fullmatch(x) for x in ids)
             and len(set(ids)) == len(ids), "Expected distinct lowercase FMOD GUIDs")


def _tree(path):
    return fingerprint_tree(path, patterns=("**/*",), deep=True)


def _scope(metadata, event, model):
    """Refuse unknown serialized features rather than dropping their mix."""
    doc = ET.parse(Path(metadata) / "Event" / (event + ".xml")).getroot()
    rows = doc.findall("object")
    objects = {row.get("id"): row for row in rows}
    _require(len(objects) == len(rows) and objects[event].get("class") == "Event",
             "Invalid saved event")
    pairs = model["pairs"]
    _require(1 <= len(pairs) <= 16 and model["event"] == event, "Invalid stage inventory")
    replacing = []
    for i, pair in enumerate(pairs, 1):
        track = objects[pair["track"]]
        _require(pair["stage"] == i and track.get("class") == "GroupTrack", "Stage order changed")
        ids = [x.text for x in track.findall("relationship[@name='modules']/destination")]
        _require(ids == [pair["charge"]["id"], pair["hit"]["id"]], "Saved track changed")
        for role in ("charge", "hit"):
            item = pair[role]
            obj = objects[item["id"]]
            props = {x.get("name") for x in obj.findall("property")}
            links = {x.get("name") for x in obj.findall("relationship")}
            allowed = {"audioFile", "triggerConditions"}
            if role == "charge":
                allowed.add("modulators")
                fields = {"isAsync", "isCutoff", "length", "volume"}
                mod = objects[obj.findtext("relationship[@name='modulators']/destination")]
                _require(mod.findtext("property[@name='nameOfPropertyBeingModulated']/value") == "volume"
                         and not mod.findall("relationship"), "Expected volume envelope")
            else:
                fields = {"start", "length", "volume"}
                if "fade" in item:
                    allowed.add("fadeOutCurve")
            _require(obj.get("class") == "SingleSound" and props <= fields and links == allowed
                     and obj.findtext("relationship[@name='audioFile']/destination") == item["audio"],
                     "Unsupported sound properties or routing")
            replacing.append(item["id"])
    _guids(replacing)
    _require(set(replacing) == {x.get("id") for x in rows if x.get("class") == "SingleSound"},
             "Unreviewed instruments")
    return replacing


def _preview(adapter, identity, event, stage, phase):
    before = _tree(identity["metadata_dir"])
    model = adapter.stage_pairs_fixed(identity, event, stage, phase)
    replacing = _scope(identity["metadata_dir"], event, model)
    plan = {
        "id": _PLAN, "target": "fmod", "action": "replace_timeline_pairs",
        "identity": identity, "script_sha256": adapter.STAGE_PAIRS_SHA256,
        "stage_parameter": stage, "phase_parameter": phase,
        "keyoff": {"parameter": phase or stage, "value": 2 if phase else 0},
        "model": model, "replace_sounds": replacing,
        "create_nested_events": len(replacing), "max_instances_per_stage": 1,
        "stealing": "None", "metadata": _fingerprint_summary(before),
    }
    return plan, before


def _readback(identity, plan, receipt, before):
    owner = plan["model"]["event"]
    created = receipt["created"]
    _require(isinstance(created, list) and len(created) == plan["create_nested_events"]
             and receipt["event"] == owner, "Unexpected creation count or owner")
    _guids([owner, receipt["command"], *created])
    files = {"Event/" + x + ".xml" for x in [owner, *created]}
    _require(not ((files - {"Event/" + owner + ".xml"}) & set(before["files"])),
             "Creation would overwrite an existing event")
    pending = Path(identity["unsaved_metadata_dir"])
    # Studio serializes pending objects asynchronously. Observe only, never retry a write.
    for _ in range(40):
        current = _tree(pending)
        actual = set(current["files"])
        _require(actual <= files, "Unexpected pending Metadata: " + str(actual - files))
        if actual == files:
            break
        time.sleep(0.05)
    _require(actual == files, "Incomplete pending Metadata")

    gate = plan["keyoff"]["parameter"]
    release = plan["keyoff"]["value"]

    def link(node, name):
        return node.findtext("relationship[@name='" + name + "']/destination")

    def prop(node, name):
        return node.findtext("property[@name='" + name + "']/value")

    def references(doc):
        return [(float(prop(n, "start") or 0), link(n, "event"))
                for n in doc.findall("object[@class='EventSound']")]

    for index, guid in enumerate([owner, *created]):
        doc = ET.parse(pending / "Event" / (guid + ".xml")).getroot()
        root = doc.find("object")
        _require(root.get("id") == guid and root.get("class") == "Event", "Wrong event receipt")
        if not index:
            cmd = doc.find("object[@class='CommandSound']")
            _require(cmd.get("id") == receipt["command"] and prop(cmd, "commandType") == "3"
                     and float(prop(cmd, "targetValue") or 0) == release and link(cmd, "commandTarget") == gate
                     and link(doc.find("object[@class='ParameterProxy']"), "preset") == plan["stage_parameter"]
                     and sorted(references(doc)) == list(enumerate(created[::2], 1))
                     and not doc.findall("object[@class='SingleSound']"), "Selector or release command mismatch")
            continue
        limit = index % 2 == 1
        parent = owner if limit else created[index - 2]
        _require(root.findtext("relationship[@name='folder']/destination") == parent,
                 "Unexpected nesting")
        if limit:
            proxy = doc.find("object[@class='ParameterProxy']")
            _require(link(proxy, "preset") == gate
                     and references(doc) == [(release, created[index])], "Hit routing mismatch")
            controls = doc.find("object[@class='EventAutomatableProperties']")
            _require(controls.findtext("property[@name='maxVoices']/value") == "1"
                     and controls.findtext("property[@name='voiceStealing']/value") == "3",
                     "Stage limit mismatch")
        sound = doc.find("object[@class='SingleSound']")
        item = plan["model"]["pairs"][(index - 1) // 2]["charge" if limit else "hit"]
        _require(link(sound, "audioFile") == item["audio"]
                 and abs(float(prop(sound, "volume") or 0) - item["gain"]) < 1e-5, "Mix or source changed")
        if limit and not plan["phase_parameter"]:
            _require(float(prop(sound, "start") or 0) == (index + 1) // 2, "Charge stage mismatch")
        if not limit:
            _require(abs(float(prop(sound, "length")) - item["length"]) < 1e-6
                     and bool(link(sound, "fadeOutCurve")) == ("fade" in item), "Hit trim or fade changed")
    _require(diff_fingerprints(current, _tree(pending))["identical"], "Pending files changed")
    return sorted(files)


def has_pairs(operations):
    return isinstance(operations, list) and any(
        isinstance(op, dict) and op.get("type") == "nest_stage_pairs" for op in operations
    )


def is_pairs_plan(plan):
    return plan.get("id") == _PLAN or has_pairs(plan.get("operations"))


def draft_pairs(request, operations):
    _require(isinstance(operations, list) and len(operations) == 1 and has_pairs(operations),
             "One isolated nest_stage_pairs operation required")
    op = operations[0]
    required = {"type", "event", "stage_parameter"}
    _require(set(op) in (required, required | {"phase_parameter"}),
             "Expected event, stage_parameter and optional phase_parameter")
    _guids([v for k, v in op.items() if k != "type"])
    return dict(id=_PLAN, target="fmod", status="draft", request=request, operations=operations)


def _parse(plan):
    draft = draft_pairs(plan["request"], plan["operations"])
    _require(plan == draft, "Use the unmodified draft for validation and Apply")
    op = draft["operations"][0]
    return op["event"], op["stage_parameter"], op.get("phase_parameter")


def validate_pairs(plan, adapter, scope):
    event, stage, phase = _parse(plan)
    if adapter is None:
        return dict(plan, status="validated", live_checked=False, apply_ready=False)
    preview, _ = _preview(adapter, _live_identity(adapter), event, stage, phase)
    permitted = {"event": event, "replace_sounds": preview["replace_sounds"]}
    _require(scope is None or scope == permitted, "Replacement scope does not match")
    return dict(plan, status="validated", live_checked=True, review=preview,
                required_scope=permitted, apply_ready=scope == permitted)


def apply_pairs(adapter, draft, confirm_project_path, scope, dry_run, ack_replace_sounds,
                ack_no_transaction, token):
    event, stage, phase = _parse(draft)
    _require(type(dry_run) is bool, "dry_run must be boolean")
    acknowledged = ack_replace_sounds is True and ack_no_transaction is True
    _require(dry_run or (acknowledged and token), "Both acknowledgments and an Apply token required")
    identity = _live_identity(adapter)
    project = identity["project_file"]
    _confirm_path(confirm_project_path, project)
    state = ProjectState.for_key(identity["project_key"]).ensure()
    store = TokenStore(state)
    plan, before = _preview(adapter, identity, event, stage, phase)
    _require(scope == {"event": event, "replace_sounds": plan["replace_sounds"]},
             "Independent event and exact ordered replace_sounds scope required")
    plan["request"] = draft["request"]
    if dry_run:
        reply = {"ok": True, "dry_run": True, "plan": plan}
        if acknowledged:
            issued = store.mint(stage="apply", target="fmod", project_path=project,
                                plan_id=_PLAN, plan=plan, declared_targets=[event, *plan["replace_sounds"]],
                                ack_no_transaction=True, ack_touches_disk=True)
            reply["confirmation"] = {"token": issued.token_id, "expires_at": issued.expires_at}
        return reply

    def apply(outcome):
        recorded = store.read(token)
        _require(recorded.plan_id == _PLAN and recorded.target == "fmod" and recorded.stage == "apply"
                 and recorded.ack_no_transaction and recorded.ack_touches_disk
                 and recorded.consumed_at is None and recorded.expires_at > time.time()
                 and recorded.plan_hash == canonical_plan_hash(plan), "Invalid or stale stage-pair token")
        folder = state.plan_dir(_PLAN) / ("before_" + token)
        snapshot_metadata(identity["metadata_dir"], folder / "Metadata")
        _verify_snapshot(before, folder / "Metadata")
        current = _live_identity(adapter, expected=identity)
        refreshed, _ = _preview(adapter, current, event, stage, phase)
        refreshed["request"] = draft["request"]
        _require(refreshed == plan, "Stage pair or Metadata changed before dispatch")
        write_json_atomic(folder / "plan.json", plan)
        result = dict(ok=False, saved=False, dry_run=False, token=token, phase="claim",
                      snapshot=str(folder), state_uncertain=True, rollback_confirmed=False,
                      writes_may_have_applied=False)
        outcome.update(plan=plan, result=result)
        consume_registered_token(store, recorded, result, stage="apply", plan=plan, project_path=project)
        try:
            _live_identity(adapter, expected=identity)
            _require(diff_fingerprints(before, _tree(identity["metadata_dir"]))["identical"],
                     "Metadata changed during token claim")
            result.update(phase="dispatch", writes_may_have_applied=True)
            receipt = adapter.stage_pairs_fixed(identity, event, stage, phase, expected=plan["model"])
            result.update(phase="readback", receipt=receipt)
            result["pending"] = _readback(identity, plan, receipt, before)
            _live_identity(adapter, expected=identity, allow_dirty=True)
        finally:
            result["metadata_diff"] = diff_fingerprints(before, _tree(identity["metadata_dir"]))
            result["observed_pending"] = sorted(_tree(identity["unsaved_metadata_dir"])["files"])
        _require(result["metadata_diff"]["identical"] and result["observed_pending"] == result["pending"],
                 "Unexpected project changes; inspect snapshot before saving")
        result.update(ok=True, state_uncertain=False, phase="verified_pending")
        return result

    return run_with_lease_report(ProjectMutationLease(state, stage="apply"), apply,
                                 lambda p, r: _persist_result(state, p, r))
