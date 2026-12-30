"""One graph-bound edit per token. Targets and grants come from separate inputs."""
import hashlib
import json
import math
import re
import time
from pathlib import Path
from xml.etree import ElementTree as ET

from batchweaponiser.fmod.fmod_core import OFFICIAL_UNFRAMED_EVAL_MAX_WIRE_BYTES
from batchweaponiser.fmod.fmod_install import read_bridge_source
from batchweaponiser.fmod.fmod_scalars import require_complete_graph
from batchweaponiser.fmod.fmod_state import (
    ProjectMutationLease, ProjectState, TokenStore, canonical_plan_hash, diff_fingerprints,
    snapshot_metadata, write_json_atomic,
)
from .fmod_apply_tools import _confirm_path, _live_identity, _persist_result
from .fmod_lease_completion import consume_registered_token, run_with_lease_report
from .fmod_save_tools import _fingerprint_summary, _verify_snapshot
from .fmod_stage_pairs import _guids, _require, _tree

ADD = "add_parameter_event_instrument"
COMMAND = "set_command_enabled"
KINDS = (ADD, COMMAND)
PLAN = "existing_fmod_event_edit"


def has_edits(ops):
    return isinstance(ops, list) and any(isinstance(o, dict) and o.get("type") in KINDS for o in ops)


def is_edit(plan):
    return isinstance(plan, dict) and (plan.get("id") == PLAN or has_edits(plan.get("operations")))


def _number(value):
    return type(value) in (int, float) and abs(value) <= 1e30 and math.isfinite(value)


def draft_edit(request, operations):
    _require(has_edits(operations) and len(operations) == 1 and type(request) is str, "One isolated edit required")
    op = operations[0]
    fields = {"type", "event", "expected_event_graph_sha256"}
    if "id" in op:
        _require(type(op["id"]) is str and re.fullmatch(r"[\w.-]{1,128}", op["id"]), "Invalid operation id")
        fields.add("id")
    digest = op.get("expected_event_graph_sha256")
    _require(type(digest) is str and re.fullmatch("[0-9a-f]{64}", digest), "Exact Event graph SHA-256 required")
    if op["type"] == ADD:
        ids = ["event", "track", "parameter", "target_event"]
        fields.update(ids + ["parameter_value"])
        _require(type(op.get("parameter_value")) is int and 0 <= op["parameter_value"] <= 2147483647,
                 "An explicit discrete slot is required")
    else:
        ids = ["event", "command", "target_parameter"]
        fields.update(ids + ["expected_target_value", "expected_probability", "expected_enabled_flag", "enabled"])
        _require(type(op.get("enabled")) is bool and type(op.get("expected_enabled_flag")) is bool
                 and _number(op.get("expected_target_value")), "Command target, state and value required")
        if op["enabled"]:
            fields.update(["restore_probability", "restore_enabled_flag"])
            _require(op["expected_enabled_flag"] and op.get("expected_probability") == 0
                     and type(op.get("restore_enabled_flag")) is bool, "Only restore an explicitly disabled command")
        for name in ("expected_probability", "restore_probability"):
            if name in fields:
                _require(_number(op.get(name)) and 0 <= op[name] <= 100, "Expected a percentage in 0..100")
        _require(not op.get("restore_enabled_flag", op["expected_enabled_flag"])
                 or op.get("restore_probability", op["expected_probability"]) > 0, "Already disabled")
    _require(set(op) == fields, "Missing or unknown fields for existing Event edit")
    _guids([op[k] for k in ids])
    return dict(id=PLAN, target="fmod", request=request, operations=operations, status="draft")


def _script():
    bridge = read_bridge_source().text
    read = bridge[bridge.index("    function readEventGraph("):bridge.index("    B.inspectEventGraph =")]
    review = bridge[bridge.index("    function canonicalJson("):bridge.index("    B.inspectReviewedEventGraph =")]
    edit = Path(__file__).parents[1] / "fmod/fmod_bridge/existing_event_edit.js"
    playlist = bridge[bridge.index("    function scalarPlaylistOrder("):bridge.index("    function validateMultiSoundMembers(")]
    fixed = edit.read_text("utf8")
    _require(hashlib.sha256(fixed.encode()).hexdigest() == "d0e962e9306555e2b545dfc3faa1f0998f59dd6bbf4979c8b0105e8a60b17fdd",
             "Unreviewed existing Event writer")
    return ("var BridgeError=Error;var scalarCanonical=canonicalJson;\n" + read + review + playlist
            + fixed)


def _fixed(adapter, identity, op, script, expected=None):
    args = dict(project=identity["project_file"], workspace=identity["workspace_id"],
                operation=op, apply=expected is not None, expected=expected)
    wire = "(function(){\n" + script + "\nreturn existingEventEdit(" + json.dumps(args, allow_nan=False) + ");})()"
    _require(len((wire+"\n").encode()) <= OFFICIAL_UNFRAMED_EVAL_MAX_WIRE_BYTES, "Edit exceeds Studio request budget")
    value = adapter.client.evaluate(wire, kind="read" if expected is None else "apply").json()
    _require(type(value) is dict and value.get("target") == op.get("target_event", op.get("target_parameter")),
             "Wrong target in fixed reply")
    return value


def _graph(adapter, event):
    graph = adapter.inspect_event_graph(event, max_nodes=10000)
    require_complete_graph(graph)
    _require(graph["event"]["id"] == event, "Wrong Event")
    return graph


def _review(adapter, identity, draft):
    op = draft["operations"][0]
    before = _tree(identity["metadata_dir"])
    _require(not _tree(identity["unsaved_metadata_dir"])["files"], "Pending Metadata")
    graph = _graph(adapter, op["event"])
    _require(graph["graph_sha256"] == op["expected_event_graph_sha256"], "Stale Event graph")
    script = _script()
    model = _fixed(adapter, identity, op, script)
    scope = {key: val for key, val in op.items() if key != "id"}
    return dict(draft, identity=identity, required_scope=scope, model=model,
                metadata=_fingerprint_summary(before), script_sha256=hashlib.sha256(script.encode()).hexdigest()), before


def _parse(plan):
    _require(plan == draft_edit(plan["request"], plan["operations"]), "Supply the original draft")
    return plan["operations"][0]


def validate_edit(plan, adapter, scope):
    _parse(plan)
    if adapter is None:
        return dict(plan, status="validated", apply_ready=False, live_checked=False)
    review, _ = _review(adapter, _live_identity(adapter), plan)
    _require(scope is None or canonical_plan_hash(scope) == canonical_plan_hash(review["required_scope"])
             and scope == review["required_scope"], "Exact independent edit scope required")
    return dict(review, status="validated", live_checked=True, apply_ready=scope is not None)


def _verify_pending(saved, pending, op, receipt):
    """Remove only the authorized delta from the parsed copies and compare the rest."""
    def load(path):
        root = ET.parse(path).getroot()
        rows = {row.get("id"): row for row in root}
        _require(root.tag == "objects" and len(rows) == len(root) and None not in rows
                 and rows[op["event"]].get("class") == "Event", "Invalid Event document")
        return root.attrib, rows

    header, old = load(saved)
    new_header, new = load(pending)
    _require(header == new_header, "Event document header changed")
    if op["type"] == ADD:
        created = receipt["created"]
        _guids([created])
        sound = new.pop(created)
        _require(sound.get("class") == "EventSound"
                 and sound.findtext("relationship[@name='event']/destination") == op["target_event"]
                 and float(sound.findtext("property[@name='start']/value") or 0) == op["parameter_value"]
                 and sound.findtext("property[@name='isCutoff']/value") == "true"
                 # Studio omits the default unit length. Live readback also checks it.
                 and float(sound.findtext("property[@name='length']/value", "1")) == 1, "Wrong EventSound XML")
        for key in ("track", "parameter"):
            rel = new[op[key]].find("relationship[@name='modules']")
            links = [item for item in rel.findall("destination") if item.text == created]
            _require(len(links) == 1, "Missing or duplicate placement")
            rel.remove(links[0])
    else:
        for rows, probability, enabled in (
            (old, op["expected_probability"], op["expected_enabled_flag"]),
            (new, op.get("restore_probability", 0), op.get("restore_enabled_flag", True)),
        ):
            command = rows[op["command"]]
            _require(command.get("class") == "CommandSound"
                     and command.findtext("relationship[@name='commandTarget']/destination") == op["target_parameter"]
                     and float(command.findtext("property[@name='targetValue']/value") or 0) == op["expected_target_value"]
                     and command.findtext("property[@name='commandType']/value") == "3", "Wrong command XML")
            for field, expected, default in (("triggerProbability", probability, "100"),
                                             ("triggerProbabilityEnabled", enabled, "false")):
                props = command.findall("property[@name='" + field + "']")
                _require(len(props) <= 1, "Duplicate probability field")
                raw = props[0].findtext("value") if props else default
                _require(raw == str(expected).lower() if type(expected) is bool else float(raw) == expected,
                         "Command probability XML mismatch")
                if props:
                    command.remove(props[0])

    def canonical(rows):
        return {key: ET.canonicalize(ET.tostring(node, encoding="unicode"), strip_text=True)
                for key, node in rows.items()}
    _require(canonical(old) == canonical(new), "Unexpected secondary Event XML changes")


def apply_edit(adapter, draft, confirmed, scope, dry_run, ack_metadata, ack_no_transaction, token):
    op = _parse(draft)
    _require(all(type(x) is bool for x in (dry_run, ack_metadata, ack_no_transaction)), "Boolean flags required")
    ack = ack_metadata and ack_no_transaction
    _require(dry_run or (ack and type(token) is str and token), "Both acknowledgements and Apply token required")
    identity = _live_identity(adapter)
    project = identity["project_file"]
    _confirm_path(confirmed, project)
    plan, before = _review(adapter, identity, draft)
    _require(scope == plan["required_scope"] and canonical_plan_hash(scope) == canonical_plan_hash(plan["required_scope"]),
             "Exact independent edit scope required")
    state = ProjectState.for_key(identity["project_key"]).ensure()
    store = TokenStore(state)
    targets = [op[k] for k in ("event", "command", "track", "parameter", "target_event", "target_parameter") if k in op]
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
            script = _script()
            _require(hashlib.sha256(script.encode()).hexdigest() == plan["script_sha256"]
                     and diff_fingerprints(before, _tree(identity["metadata_dir"]))["identical"],
                     "Source or project changed during claim")
            result.update(phase="dispatch", writes_may_have_applied=True)
            receipt = _fixed(adapter, identity, op, script, plan["model"])
            result.update(phase="readback", receipt=receipt)
            _live_identity(adapter, expected=identity, allow_dirty=True)
            after = _graph(adapter, op["event"])
            _require(receipt.get("after") == after["graph_sha256"] != op["expected_event_graph_sha256"],
                     "Graph readback differs")
            expected = {"Event/" + op["event"] + ".xml"}
            for _ in range(40):
                files = set(_tree(identity["unsaved_metadata_dir"])["files"])
                if files:
                    break
                time.sleep(0.05)
            _require(files == expected, "Unexpected pending Metadata")
            key = next(iter(expected))
            pending = _tree(identity["unsaved_metadata_dir"])
            _verify_pending(folder / "Metadata" / key, Path(identity["unsaved_metadata_dir"]) / key, op, receipt)
            _live_identity(adapter, expected=identity, allow_dirty=True)
            _require(diff_fingerprints(pending, _tree(identity["unsaved_metadata_dir"]))["identical"],
                     "Pending Metadata changed during verification")
        finally:
            result["metadata_diff"] = diff_fingerprints(before, _tree(identity["metadata_dir"]))
            result["observed_pending"] = sorted(_tree(identity["unsaved_metadata_dir"])["files"])
        _require(result["metadata_diff"]["identical"] and set(result["observed_pending"]) == expected,
                 "Unexpected project delta")
        result.update(ok=True, phase="verified_pending", state_uncertain=False)
        return result

    return run_with_lease_report(ProjectMutationLease(state, stage="apply"), perform,
                                 lambda p, r: _persist_result(state, p, r))
