"""Internal independent restore Token/lease pipeline; not a public MCP tool.

The fixed default reader authenticates the actual independent inverse guard and
requires a separate exact consumer scope. Import/refresh recovery is not qualified;
trusted host test callbacks are not public MCP inputs or real Studio evidence.
"""
from contextlib import ExitStack
from copy import deepcopy
import math
import re
import secrets
import time

from batchweaponiser.fmod.fmod_source_sync import _hash, _root, analyze_source_trees
from batchweaponiser.fmod.fmod_source_sync_backup import _exclusive_json
from batchweaponiser.fmod.fmod_source_sync_delta import _diff
from batchweaponiser.fmod.fmod_source_sync_guard import _pin_state
from batchweaponiser.fmod.fmod_source_sync_recovery import (
    recover_completed_sync_batch, recover_failed_sync_batch,
    recover_interrupted_sync_batch, SyncRecoveryError)
from batchweaponiser.fmod.fmod_interrupted_sync_recovery import INTERRUPTED_SETTLED_PREFIX
from batchweaponiser.fmod.fmod_state import ProjectMutationLease, TokenStore, canonical_plan_hash, scope_digest
from batchweaponiser.fmod.fmod_sync_recovery_assessment import inspect_sync_recovery
from batchweaponiser.fmod.fmod_sync_recovery_guard import SyncRecoveryGuard, verify_sync_recovery_guard
from batchweaponiser.mcp.fmod_sync_lifecycle import _external, _state, bridge_gate, source_manifest
from batchweaponiser.mcp.fmod_lease_completion import verify_consumed_permission, _errors, _exception_graph
from batchweaponiser.mcp.fmod_sync_completion import provisional_report, publish_sync_completion
from batchweaponiser.fmod.fmod_source_sync import _chain


class SyncRecoveryLifecycleError(ValueError):
    def __init__(self, report):
        super().__init__("source-sync restore lifecycle failed at " + (report["failure_phase"] or report["phase"]))
        self.details = deepcopy(report)


def run_prepared_sync_recovery(adapter, *, directory, recovery_guard_id, recovery_guard_sha256,
                               confirm_project_path, read_external_evidence=None,
                               consumer_authorization_scope=None, dry_run=True,
                               ack_no_transaction=False, ack_touches_disk=False, token=None):
    report = {"ok": False, "phase": "validate", "failure_phase": None, "error": None, "plan": None,
        "token": None, "token_spend_attempted": False, "token_consumed": False, "token_consumption_uncertain": False,
        "recovery": None, "last_guard_check": None, "last_assessment": None,
        "report_errors": [], "writes_may_have_applied": False,
        "handoff_current": None, "handoff_diff": None,
        "state_uncertain": False, "public_apply_supported": False, "external_runtime_qualified": False,
        "rollback_confirmed": False, "root_handles_close_pending": False,
        "secondary_errors": [], "handle_close_error": None,
        "report_receipt": None, "report_requires_final_receipt": True, "outcome_finalized": False}
    attempt = secrets.token_hex(16); root = None; owned = False; guard = None; closing = False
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
        if any(type(flag) is not bool for flag in (dry_run, ack_no_transaction, ack_touches_disk)):
            raise ValueError("recovery dry-run and acknowledgements must be booleans")
        if not dry_run and not (ack_no_transaction and ack_touches_disk):
            raise ValueError("source-sync recovery requires both current acknowledgements")
        if read_external_evidence is not None and not callable(read_external_evidence):
            raise ValueError("external recovery-safety evidence reader must be a trusted host callable")
        if read_external_evidence is None and type(consumer_authorization_scope) is not dict:
            raise ValueError("Recovery Studio evidence requires a separate exact consumer scope")
        if read_external_evidence is not None and consumer_authorization_scope is not None:
            raise ValueError("independent recovery consumer scope cannot be ignored by an injected reader")
        if dry_run and token is not None: raise ValueError("a recovery preview cannot consume a supplied token")
        if not dry_run and (type(token) is not str or not re.fullmatch(r"tok_[0-9a-f]{16}", token)):
            raise ValueError("an exact independently minted restore Token is required")
        with ExitStack() as stack:
            root = _root(directory); _pin_state(root, stack); report["root_handles_close_pending"] = True
            journal = verify_sync_recovery_guard(str(root), recovery_guard_id, recovery_guard_sha256)
            body = journal["assessment"]; preview = body["preview"]; identity = preview["project_identity"]
            if type(confirm_project_path) is not str or confirm_project_path != identity["project_path"]:
                raise ValueError("confirm_project_path must exactly equal the recovery project")
            # Only this proven original bundle may receive lifecycle logs. Invalid
            # directories/guards must not gain files merely by being passed here.
            publication_identity = _chain(root)
            owned = True
            state = _state(preview); _pin_state(state.root, stack)
            report["phase"] = "project_lease"
            with ProjectMutationLease(state, stage="restore"):
                try:
                    report["phase"] = "compile_recovery_plan"
                    binding = body["executor_binding"]
                    context = {"stage": "preview" if dry_run else "before_token", "binding": binding,
                        "recovery_sha256": body["recovery_sha256"]}
                    if read_external_evidence is None:
                        from batchweaponiser.mcp.fmod_sync_recovery_studio_evidence import PreparedSyncRecoveryStudioReader
                        read_external_evidence = PreparedSyncRecoveryStudioReader(adapter, directory=str(root),
                            recovery_guard_id=recovery_guard_id, recovery_guard_sha256=recovery_guard_sha256,
                            consumer_authorization_scope=consumer_authorization_scope)
                    guard = SyncRecoveryGuard(adapter, str(root), recovery_guard_id, recovery_guard_sha256)
                    sources = source_manifest(); bridge = bridge_gate(adapter, identity)
                    external = _external(read_external_evidence, binding, {**context, "recovery_guard": journal})

                    def safety(current_context):
                        if source_manifest() != sources: raise ValueError("recovery implementation changed after preview")
                        if bridge_gate(adapter, identity) != bridge: raise ValueError("recovery bridge changed after preview")
                        if _external(read_external_evidence, binding, {**current_context, "recovery_guard": journal}) != external:
                            raise ValueError("external recovery evidence differs from the reviewed plan")
                        return guard(current_context)

                    def initial_state():
                        safety(context)
                        current = inspect_sync_recovery(str(root), body["journal_sha256"], body["batch_report_sha256"],
                            recovery_kind=body["recovery_kind"])
                        report["last_assessment"] = {"phase": report["phase"], "result": deepcopy(current)}
                        if not current["ok"] or current["assessment"] != body or current["assessment_sha256"] != journal["assessment_sha256"]:
                            raise ValueError("recovery assessment is stale or no longer qualified: " + "; ".join(current["problems"]))

                    initial_state()
                    plan = {"id": "sync-restore-" + _hash(binding)[:24], "target": "fmod", "operations": [],
                        "source_sync_recovery": {"schema": 1, "action": "restore_owned_sync_effects", "directory": str(root),
                            "recovery_guard_id": recovery_guard_id, "recovery_guard_sha256": recovery_guard_sha256,
                            "guard": journal, "implementation": sources, "bridge": bridge, "external_evidence": external}}
                    report["plan"] = deepcopy(plan); store = TokenStore(state)
                    if dry_run:
                        report["phase"] = "preview"
                        if ack_no_transaction and ack_touches_disk:
                            report["token"] = store.mint(stage="restore", target="fmod", project_path=identity["project_path"],
                                plan_id=plan["id"], plan=plan, declared_targets=[_hash(binding)],
                                ack_no_transaction=True, ack_touches_disk=True).token_id
                        report["ok"] = True
                    else:
                        report["phase"] = "validate_restore_token"; saved = store.read(token)
                        if (saved.stage != "restore" or saved.target != "fmod" or saved.project_key != state.project_key
                                or saved.project_path != identity["project_path"] or saved.plan_id != plan["id"]
                                or saved.scope_digest != scope_digest([_hash(binding)]) or saved.ack_no_transaction is not True
                                or saved.ack_touches_disk is not True or saved.consumed_at is not None
                                or not math.isfinite(saved.issued_at) or not math.isfinite(saved.expires_at)
                                or saved.expires_at <= saved.issued_at or time.time() >= saved.expires_at
                                or saved.plan_hash != canonical_plan_hash(plan)):
                            raise ValueError("restore Token is stale, spent, unacknowledged or belongs to different safety inputs")
                        initial_state(); report["phase"] = "persist_restore_intent"
                        _exclusive_json(root / ("restore-lifecycle-intent-" + attempt + ".json"), {"token": token, "plan": plan})
                        initial_state(); report["phase"] = "spend_restore_token"
                        report.update(token=token, token_spend_attempted=True)
                        try:
                            spent = store.spend(token, stage="restore", plan=plan, project_path=identity["project_path"])
                            verify_consumed_permission(saved, spent)
                            report["token_consumed"] = True
                        except BaseException:
                            report["token_consumption_uncertain"] = True; raise
                        # Spending can wait: qualify the exact unmodified initial
                        # state again, never silently renew a stale assessment.
                        report["phase"] = "post_spend_recheck"; initial_state()
                        report["phase"] = "execute_recovery"; report["writes_may_have_applied"] = True
                        kwargs = {"check_safety": safety}
                        if body["recovery_kind"] == "failed_settled_prefix":
                            execute = recover_failed_sync_batch; kwargs["assessment_sha256"] = body["failed_assessment_sha256"]
                        elif body["recovery_kind"] == INTERRUPTED_SETTLED_PREFIX:
                            execute = recover_interrupted_sync_batch; kwargs["assessment_sha256"] = body["interrupted_assessment_sha256"]
                        else: execute = recover_completed_sync_batch
                        try: report["recovery"] = execute(str(root), body["journal_sha256"], body["batch_report_sha256"], **kwargs)
                        except BaseException as exc:
                            evidence = next((e.details for e in _exception_graph(exc)
                                             if isinstance(e, SyncRecoveryError)), getattr(exc, "details", None))
                            report["recovery"] = deepcopy(evidence)
                            raise
                        report["writes_may_have_applied"] = report["recovery"]["writes_may_have_applied"]
                        report.update(ok=True, phase="complete")
                except Exception as exc: failure(exc)
                finally:
                    if guard is not None: report["last_guard_check"] = deepcopy(guard.last_check)
                    if owned:
                        try:
                            _exclusive_json(root / ("restore-lifecycle-report-" + attempt + ".json"), provisional_report(report))
                            if report["ok"]:
                                report["phase"] = "verify_restore_handoff"
                                if dry_run: initial_state()
                                else:
                                    safety({**context, "stage": "final_handoff"})
                                    trees = analyze_source_trees(preview["source"]["root"], preview["destination"]["root"],
                                        preview["asset_subdir"], **preview["scan_limits"])
                                    report["handoff_current"] = {side: trees[side] for side in ("source", "destination")}
                                    report["handoff_diff"] = {side: _diff(report["recovery"]["after"][side], trees[side])
                                        for side in ("source", "destination")}
                                    if report["handoff_current"] != report["recovery"]["after"]:
                                        raise ValueError("source/Assets changed during restore lifecycle final report")
                                report["phase"] = "preview" if dry_run else "complete"
                        except Exception as exc:
                            report["report_errors"].append(str(exc)); failure(exc)
                            try: _exclusive_json(root / ("restore-lifecycle-finalization-failure-" + attempt + ".json"), report)
                            except Exception as final_error: report["report_errors"].append(str(final_error))
            closing = True
        report["root_handles_close_pending"] = False
    except BaseException as exc:
        if closing or report['ok']:
            report["state_uncertain"] = True
            report["handle_close_error"] = {"type": type(exc).__name__, "message": str(exc)}
            if report["failure_phase"] is None: report["failure_phase"] = "close_restore_handles"
        failure(exc)
        report['completion_error'] = _errors(exc)
        interrupted = next((e for e in _exception_graph(exc) if not isinstance(e, Exception)), None)
    if owned:
        publish_sync_completion(root, publication_identity, attempt, 'restore-lifecycle', report)
    if interrupted is not None:
        raise interrupted
    if not report["ok"]: raise SyncRecoveryLifecycleError(report)
    return report
