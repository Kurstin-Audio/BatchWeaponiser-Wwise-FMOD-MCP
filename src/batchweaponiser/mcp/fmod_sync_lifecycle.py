"""Internal prepared source-sync Token/lease orchestration; NOT registered as MCP.

The default Studio reader is fixed and bound to the authenticated prepared
snapshot. Internal host tests can inject a reader, never model-provided code.
Import/refresh attribution remains unqualified; no public write route is provided.
"""
from contextlib import ExitStack
from copy import deepcopy
import math
from pathlib import Path
import re
import secrets
import time

import batchweaponiser
from batchweaponiser.mcp.fmod_lease_completion import verify_consumed_permission, _errors, _exception_graph
from batchweaponiser.mcp.fmod_sync_completion import provisional_report, publish_sync_completion
from batchweaponiser.fmod.fmod_source_sync import _chain
from batchweaponiser.fmod.fmod_adapter import MIN_TOOL_VERSION, MAX_TOOL_VERSION, derive_project_key
from batchweaponiser.fmod.fmod_install import read_bridge_source, paths_agree
from batchweaponiser.fmod.fmod_event_reference_execution import validate_event_reference_source
from batchweaponiser.fmod.fmod_source_sync import _hash, _read_file, _root, analyze_source_trees
from batchweaponiser.fmod.fmod_source_sync_backup import _encode, _exclusive_json, _state_location, verify_sync_backup
from batchweaponiser.fmod.fmod_source_sync_delta import _diff, inspect_sync_filesystem_outcome
from batchweaponiser.fmod.fmod_source_sync_execution import execute_sync_filesystem_batch, SyncExecutionError
from batchweaponiser.fmod.fmod_source_sync_guard import SyncLifecycleGuard, _pin_state, verify_sync_guard
from batchweaponiser.fmod.fmod_state import ProjectState, ProjectMutationLease, TokenStore, canonical_plan_hash, scope_digest
from batchweaponiser.mcp.fmod_bridge_tools import inspect_bridge_status


class SyncLifecycleError(ValueError):
    def __init__(self, report):
        super().__init__("prepared sync lifecycle failed at " + (report["failure_phase"] or report["phase"]))
        self.details = deepcopy(report)


class BridgeIntegrityRefused(ValueError):
    """A failed independent source recheck must retain both observations."""
    def __init__(self, reasons, *, status, source, hello, confirmed_hello=None):
        super().__init__("bridge is not the unique managed packaged source: " + "; ".join(reasons))
        self.details = deepcopy({"phase": "bridge_source_recheck", "reasons": reasons,
                                 "status": status, "source": source.to_dict(), "hello": hello,
                                 "confirmed_hello": confirmed_hello})


def source_manifest():
    """Use the same complete source identity as the EventSound journal."""
    from batchweaponiser.fmod.fmod_source_manifest import packaged_source_manifest
    return packaged_source_manifest()


def _info_identity(info):
    return {"project_path": info.project_path, "project_key": info.project_key,
        "workspace_id": (info.details or {}).get("workspace_id"), "studio_version": info.tool_version,
        "assets_dir": ((info.details or {}).get("paths") or {}).get("assets_dir")}


# Preserve the internal import used by existing recovery callers and tests.
from batchweaponiser.fmod.fmod_version import studio_version_evidence as _version_evidence


def _closed_sync_handshake(hello, source, target):
    """Source provenance never grants session, project or disk authority."""
    if (type(hello) is not dict
            or not {'sessionOpen', 'openPlanId', 'bridgeVersion', 'apiSchema', 'sourceFile'} <= set(hello)
            or hello['sessionOpen'] is not False or hello['openPlanId'] is not None
            or hello['bridgeVersion'] != source.version or type(hello['apiSchema']) is not int
            or hello['apiSchema'] != source.api_schema):
        raise ValueError('bridge handshake/session is unknown, open, stale or mismatched')
    validate_event_reference_source(hello['sourceFile'], hello.get('sourceLoad'))
    if hello['sourceFile'] is not None and not paths_agree(hello['sourceFile'], target):
        raise ValueError('native bridge source path does not match the unique managed file')


def bridge_gate(adapter, expected_identity):
    info = adapter.check_connection()
    version = tuple(info.version_tuple)
    if (info.connected is not True or info.target != "fmod" or _info_identity(info) != expected_identity
            or len(version) != 3 or any(type(n) is not int or n < 0 for n in version)
            or not (MIN_TOOL_VERSION <= version < MAX_TOOL_VERSION)):
        raise ValueError("sync requires the exact live project and a known supported Studio version")
    version_evidence = _version_evidence(info)
    hello = deepcopy(adapter.bridge_hello(client="batchweaponiser-sync"))
    status = inspect_bridge_status(adapter)
    source = read_bridge_source()
    reasons = []
    if status.get("ready") is not True:
        reasons.append("bridge_not_ready_or_unknown")
    if status.get("packaged_sha256") != source.sha256:
        reasons.append("packaged_source_changed_or_unknown")
    if status.get("problems") != []:
        reasons.append("bridge_integrity_problems_or_unknown")
    if reasons:
        raise BridgeIntegrityRefused(reasons, status=status, source=source, hello=hello)
    copies = status.get("copies")
    if not isinstance(copies, list) or len(copies) != 2 or {row.get("scope") for row in copies} != {"project", "user"}:
        raise ValueError("both bridge scopes must be completely inspected")
    if any(type(row.get("file_present")) is not bool or row.get("error") or row.get("stray_bridge_copies") != [] for row in copies):
        raise ValueError("bridge scope contains an unknown or conflicting copy")
    present = [row for row in copies if row["file_present"]]
    if len(present) != 1: raise ValueError("exactly one managed bridge copy is required")
    target = present[0]["target_path"]
    after = None
    try:
        _closed_sync_handshake(hello, source, target)
        if _read_file(Path(target), {"bytes": 16 * 1024**2})["sha256"] != source.sha256:
            raise ValueError("managed bridge bytes changed after integrity inspection")
        after = deepcopy(adapter.bridge_hello(client="batchweaponiser-sync"))
        _closed_sync_handshake(after, source, target)
        if any(after.get(key) != hello.get(key) for key in
                ("sessionOpen", "openPlanId", "bridgeVersion", "apiSchema", "sourceFile", "sourceLoad")):
            raise ValueError("bridge handshake or loading provenance changed during integrity inspection")
        if (read_bridge_source().sha256 != source.sha256
                or _read_file(Path(target), {"bytes": 16 * 1024**2})["sha256"] != source.sha256):
            raise ValueError("packaged or managed bridge bytes changed during final handshake")
    except Exception as exc:
        raise BridgeIntegrityRefused([str(exc)], status=status, source=source, hello=hello,
                                     confirmed_hello=after) from exc
    confirmed = adapter.check_connection()
    if (confirmed.connected is not True or _info_identity(confirmed) != expected_identity
            or tuple(confirmed.version_tuple) != version or _version_evidence(confirmed) != version_evidence):
        raise ValueError("project changed while inspecting bridge")
    return {"version_tuple": list(version), "bridge_version": source.version, "bridge_schema": source.api_schema,
        "bridge_sha256": source.sha256, "source_file": target, "copies": deepcopy(copies),
        "reported_source_file": hello['sourceFile'], "source_load": deepcopy(hello.get('sourceLoad')),
        "studio_version_evidence": version_evidence}


def _state(preview):
    identity = preview["project_identity"]
    if identity["project_key"] != derive_project_key(identity["workspace_id"], identity["project_path"]):
        raise ValueError("project state key does not match workspace plus project path")
    state = ProjectState.for_key(identity["project_key"])
    root = state.root
    if not root.is_absolute() or ".." in root.parts: raise ValueError("tool state root must be absolute without traversal")
    for protected in (Path(identity["project_path"]).parent, Path(preview["source"]["root"]), Path(preview["destination"]["root"])):
        if root == protected or root in protected.parents or protected in root.parents:
            raise ValueError("token/lease state must be disjoint from the project and source trees")
    ancestor = root
    while True:
        try: ancestor.lstat(); break
        except FileNotFoundError: ancestor = ancestor.parent
    _root(str(ancestor))
    state.ensure()
    _state_location(str(root), preview)
    return state


def _external(reader, binding, context):
    value = reader(deepcopy({"binding": binding, **context}))
    if (type(value) is not dict or set(value) != {"complete", "binding_sha256", "evidence"}
            or value["complete"] is not True or value["binding_sha256"] != _hash(binding)
            or type(value["evidence"]) is not dict or not value["evidence"]
            or len(_encode(value)) > 16 * 1024**2):
        raise ValueError("external safety requires complete, bounded, exact-binding evidence from its trusted reader")
    return deepcopy(value)


def run_prepared_source_sync(adapter, *, directory, journal_sha256, guard_sha256,
                             confirm_project_path, read_external_evidence=None,
                             dry_run=True, ack_no_transaction=False, ack_touches_disk=False, token=None):
    """Internal preview/spend path. No Save, Build, rollback or bridge installation.

    Prepared byte/Metadata snapshots are mandatory. The fixed default reader
    permits no Studio topology/Metadata changes; this is not import/refresh Go.
    """
    report = {"ok": False, "phase": "validate", "failure_phase": None, "error": None, "plan": None, "token": None,
        "token_spend_attempted": False, "token_consumed": False, "token_consumption_uncertain": False,
        "batch": None, "report_errors": [], "writes_may_have_applied": False, "state_uncertain": False,
        "public_apply_supported": False, "external_runtime_qualified": False,
        "root_handles_close_pending": False, "last_guard_check": None,
        "handoff_current": None, "handoff_diff": None, "handoff_verified": False,
        "secondary_errors": [], "handle_close_error": None,
        "report_receipt": None, "report_requires_final_receipt": True, "outcome_finalized": False}
    root = None; pinned = False; report_write_authorized = False; guard = None; closing = False
    attempt = secrets.token_hex(16)
    publication_identity = None; interrupted = None

    def failure(exc):
        if report["failure_phase"] is None: report["failure_phase"] = report["phase"]
        error = {"type": type(exc).__name__, "message": str(exc), "details": deepcopy(getattr(exc, "details", None))}
        if report["error"] is None: report["error"] = error
        else: report["secondary_errors"].append({"phase": report["phase"], **error})
        report.update(ok=False,
            state_uncertain=report["state_uncertain"] or report["writes_may_have_applied"] or report["token_consumption_uncertain"])
        if guard is not None: report["last_guard_check"] = deepcopy(guard.last_check)

    try:
        with ExitStack() as stack:
            if any(type(flag) is not bool for flag in (dry_run, ack_no_transaction, ack_touches_disk)):
                raise ValueError("sync dry-run and acknowledgements must be booleans")
            if not dry_run and not (ack_no_transaction and ack_touches_disk):
                raise ValueError("source-sync execution requires both current acknowledgements")
            if read_external_evidence is not None and not callable(read_external_evidence):
                raise ValueError("external-safety evidence reader must be a trusted host callable")
            if not dry_run and (type(token) is not str or not re.fullmatch(r"tok_[0-9a-f]{16}", token)):
                raise ValueError("an exact source-sync confirmation token is required")
            if dry_run and token is not None: raise ValueError("preview does not consume a supplied token")
            root = _root(directory); _pin_state(root, stack); pinned = True
            report["root_handles_close_pending"] = True
            try:
                bundle = verify_sync_backup(str(root), journal_sha256)
                _state_location(str(root), bundle["journal"]["preview"])
                publication_identity = _chain(root)
                report_write_authorized = True
                journal = verify_sync_guard(str(root), guard_sha256, journal_sha256)
                preview, binding = bundle["journal"]["preview"], journal["binding"]
                identity = preview["project_identity"]
                if type(confirm_project_path) is not str or confirm_project_path != identity["project_path"]:
                    raise ValueError("confirm_project_path must exactly equal the reviewed live project")
                state = _state(preview); _pin_state(state.root, stack)
                report["phase"] = "project_lease"
                # Retain the lease through lifecycle reporting and post-log checks.
                stack.enter_context(ProjectMutationLease(state, stage="apply"))
                report["phase"] = "compile_live_plan"
                if read_external_evidence is None:
                    from batchweaponiser.mcp.fmod_sync_studio_evidence import PreparedSyncStudioReader
                    read_external_evidence = PreparedSyncStudioReader(adapter, directory=str(root),
                        journal_sha256=journal_sha256, guard_sha256=guard_sha256)
                guard = SyncLifecycleGuard(adapter, str(root), guard_sha256, journal_sha256)
                context = {"stage": "preview" if dry_run else "before_token", "binding": binding, "execution_sha256": _hash(binding)}
                sources = source_manifest()
                bridge = bridge_gate(adapter, identity)
                external = _external(read_external_evidence, binding, context)
                guard(context)
                observed = inspect_sync_filesystem_outcome(str(root), journal_sha256, file_writes={}, directory_writes={}, require_complete=False)
                if not observed["filesystem_delta_verified"] or any(path.name.startswith("batch") for path in root.iterdir()):
                    raise ValueError("prepared source-sync state changed or batch was already attempted")
                plan = {"id": "sync-" + _hash(binding)[:24], "target": "fmod", "operations": [],
                    "source_sync": {"schema": 1, "action": "prepared_filesystem_sync", "directory": str(root),
                        "binding": binding, "guard_sha256": guard_sha256,
                        "implementation": sources, "bridge": bridge, "external_evidence": external}}
                report["plan"] = plan
                store = TokenStore(state)

                def safety(current_context):
                    if source_manifest() != sources: raise ValueError("implementation source changed after preview")
                    if bridge_gate(adapter, identity) != bridge: raise ValueError("bridge state differs from preview")
                    if _external(read_external_evidence, binding, current_context) != external:
                        raise ValueError("external safety evidence differs from the reviewed plan")
                    return guard(current_context)

                safety(context)
                if dry_run:
                    report["phase"] = "preview"
                    if ack_no_transaction and ack_touches_disk:
                        minted = store.mint(stage="apply", target="fmod", project_path=identity["project_path"],
                            plan_id=plan["id"], plan=plan, declared_targets=[_hash(binding)],
                            ack_no_transaction=True, ack_touches_disk=True)
                        report["token"] = minted.token_id
                    report["ok"] = True
                else:
                    report["phase"] = "validate_token"
                    saved = store.read(token)
                    if (saved.target != "fmod" or saved.stage != "apply" or saved.project_key != state.project_key
                            or saved.project_path != identity["project_path"] or saved.plan_id != plan["id"]
                            or saved.scope_digest != scope_digest([_hash(binding)])
                            or saved.ack_no_transaction is not True or saved.ack_touches_disk is not True
                            or saved.consumed_at is not None or not math.isfinite(saved.expires_at)
                            or not math.isfinite(saved.issued_at) or saved.expires_at <= saved.issued_at
                            or time.time() >= saved.expires_at or saved.plan_hash != canonical_plan_hash(plan)):
                        raise ValueError("source-sync token is stale, spent, unacknowledged or bound to different safety inputs")
                    safety(context)
                    report["phase"] = "persist_spend_intent"
                    _exclusive_json(root / ("lifecycle-intent-" + attempt + ".json"), {"token": token, "plan": plan})
                    safety(context)
                    report["phase"] = "spend_token"
                    report["token"] = token; report["token_spend_attempted"] = True
                    try:
                        spent = store.spend(token, stage="apply", plan=plan, project_path=identity["project_path"])
                        verify_consumed_permission(saved, spent)
                        report["token_consumed"] = True
                    except BaseException:
                        report["token_consumption_uncertain"] = True
                        raise
                    report["phase"] = "execute_batch"
                    report["writes_may_have_applied"] = True
                    try:
                        report["batch"] = execute_sync_filesystem_batch(str(root), journal_sha256, check_safety=safety)
                    except BaseException as exc:
                        # Control signals are re-raised by the batch after its
                        # handles close; its typed cause holds finalized effects.
                        evidence = next((e.details for e in _exception_graph(exc)
                                         if isinstance(e, SyncExecutionError)), getattr(exc, "details", None))
                        report["batch"] = deepcopy(evidence)
                        raise
                    report["writes_may_have_applied"] = report["batch"]["writes_may_have_applied"]
                    report.update(ok=True, phase="complete")
            except Exception as exc:
                failure(exc)
            finally:
                if guard is not None: report["last_guard_check"] = deepcopy(guard.last_check)
                if pinned and report_write_authorized:
                    try:
                        if report["ok"]: report["phase"] = "persist_lifecycle_report"
                        _exclusive_json(root / ("lifecycle-report-" + attempt + ".json"), provisional_report(report))
                        if report["ok"]:
                            report["phase"] = "verify_sync_handoff"
                            # A successful batch is not authority after an outer
                            # report write has waited. Check real guard state and
                            # both full trees while still holding the project lease.
                            safety({**context, "stage": "final_handoff", "step": None, "primitive": None,
                                "preview": preview,
                                "file_writes": {} if dry_run else report["batch"]["file_writes"],
                                "directory_writes": {} if dry_run else report["batch"]["directory_writes"]})
                            trees = analyze_source_trees(preview["source"]["root"], preview["destination"]["root"],
                                preview["asset_subdir"], **preview["scan_limits"])
                            baseline = (preview if dry_run else {
                                "source": report["batch"]["last_outcome"]["current_source"],
                                "destination": report["batch"]["last_outcome"]["current_assets"]})
                            report["handoff_current"] = {side: trees[side] for side in ("source", "destination")}
                            report["handoff_diff"] = {side: _diff(baseline[side], trees[side])
                                for side in ("source", "destination")}
                            if any(baseline[side] != trees[side] for side in ("source", "destination")):
                                raise ValueError("source/Assets changed during sync lifecycle final report")
                            if dry_run and any(path.name.startswith("batch") for path in root.iterdir()):
                                raise ValueError("prepared bundle was claimed during preview final report")
                            report.update(handoff_verified=True, phase="preview" if dry_run else "complete")
                            report["last_guard_check"] = deepcopy(guard.last_check)
                    except Exception as exc:
                        report["report_errors"].append(str(exc))
                        failure(exc)
                        try: _exclusive_json(root / ("lifecycle-finalization-failure-" + attempt + ".json"), report)
                        except Exception as final_error: report["report_errors"].append(str(final_error))
            closing = True
        report["root_handles_close_pending"] = False
    except BaseException as exc:
        if closing or report['ok']:
            report["state_uncertain"] = True
            report["handle_close_error"] = {"type": type(exc).__name__, "message": str(exc)}
            if report["failure_phase"] is None: report["failure_phase"] = "close_root_handles"
        failure(exc)
        report['completion_error'] = _errors(exc)
        interrupted = next((e for e in _exception_graph(exc) if not isinstance(e, Exception)), None)
    if report_write_authorized:
        publish_sync_completion(root, publication_identity, attempt, 'lifecycle', report)
    if interrupted is not None:
        raise interrupted
    if not report["ok"]: raise SyncLifecycleError(report)
    return report
