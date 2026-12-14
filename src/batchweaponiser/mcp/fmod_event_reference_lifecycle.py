"""Shared EventSound Token/session lifecycle, never a standalone public tool.

The public Apply route and explicit Test drill share preview/mint and execution.
Source tests use a simulated adapter and temporary state. Public routing does
not replace per-deployment qualification or independent project authorization.
"""
from contextlib import ExitStack
from copy import deepcopy
from pathlib import Path
import os
import secrets
import time

from batchweaponiser.fmod.fmod_event_reference_contract import assess_event_reference_recovery
from batchweaponiser.fmod.fmod_event_reference_execution import (
    event_reference_session_arguments, read_event_reference_execution,
    read_event_reference_session, verify_event_reference_execution,
)
from batchweaponiser.fmod.fmod_event_reference_journal import (
    _location, _pinned_directory, append_event_reference_phase,
    event_reference_source_manifest, prepare_event_reference_journal,
)
from batchweaponiser.fmod.fmod_event_reference_metadata import (
    read_event_reference_metadata_content, verify_event_reference_metadata,
)
from batchweaponiser.fmod.fmod_exclusive_file import _Windows
from batchweaponiser.fmod.fmod_local_unsaved import _pending
from batchweaponiser.fmod.fmod_metadata_semantics import compare_metadata_content
from batchweaponiser.fmod.fmod_json_transfer import transfer_json_object
from batchweaponiser.fmod.fmod_source_sync import _hash, _root, _scan, _plain
from batchweaponiser.fmod.fmod_source_sync_backup import _exclusive_json
from batchweaponiser.fmod.fmod_state import ProjectMutationBusy, ProjectMutationLease, TokenStore, canonical_plan_hash, scope_digest
from batchweaponiser.mcp import fmod_apply_tools as apply


def _native_state_stream(path):
    try:
        _plain(path, directory=False); missing = False
    except FileNotFoundError:
        missing = True
    # CREATE_NEW/OPEN_EXISTING without truncation, no reparse traversal, one
    # link, exclusive sharing. Never follow a raced alias to an unrelated file.
    return os.fdopen(_Windows().descriptor(path, write=True, create=missing), 'r+b')


class _NativeLease(ProjectMutationLease):
    def _open_handle(self):
        try:
            return _native_state_stream(self.path)
        except OSError as exc:
            if getattr(exc, 'winerror', None) in {32, 33, 80, 183}:
                raise ProjectMutationBusy('Another process owns or is allocating the project lease') from exc
            raise


def _append_result_log(state, result):
    import json
    path = state.log_dir/'apply.jsonl'
    line = json.dumps({k:result.get(k) for k in
        ('plan_id','token','phase','ok','state_uncertain','error','report_requires_final_receipt')}, ensure_ascii=True, allow_nan=False) + '\n'
    with _native_state_stream(path) as stream:
        stream.seek(0, os.SEEK_END); stream.write(line.encode('ascii')); stream.flush(); os.fsync(stream.fileno())
    result['apply_log'] = str(path)


def _persist_result(state, execution, result):
    try:
        _append_result_log(state, result)
    except Exception as exc:
        result['audit_errors'].append({'phase':'result_log','message':str(exc)})
        result.update(ok=False, rollback_confirmed=False, state_uncertain=True, outcome_finalized=False)
    path = state.plan_dir(str(execution['id']))/('apply_result_' + result['token'] + '.json')
    result['report_path'] = str(path)
    try:
        digest = _exclusive_json(path, {'plan':execution, 'result':result})
        return {'path':str(path), 'sha256':digest}
    except Exception as exc:
        result['audit_errors'].append({'phase':'result_report','message':str(exc)})
        result.update(ok=False, rollback_confirmed=False, state_uncertain=True, outcome_finalized=False)
    return None


def _persist_finalization_failure(state, execution, result, publication):
    """One immutable failure amendment; never overwrite a possibly stale report.

    A failed-storage path may only return complete in-memory evidence. This
    fallback performs no Studio call, retry, cleanup, session adoption or unlock.
    Even if its own close fails, its bytes cannot claim successful completion.
    """
    parent = _location(state, str(execution['id']), execution['event_reference_execution']['contract'])
    path = parent/('apply_result_' + result['token'] + '_finalization_failure.json')
    result['previous_report'] = publication or {'path':result.get('report_path'), 'verified':False}
    result.update(ok=False, rollback_confirmed=False, state_uncertain=True, outcome_finalized=False,
                  report_path=str(path), report_may_be_stale=False)
    with _pinned_directory(parent), _pinned_directory(_root(str(state.log_dir))):
        try:
            _append_result_log(state, result)
        except Exception as exc:
            result['audit_errors'].append({'phase':'failure_result_log','message':str(exc)})
        digest = _exclusive_json(path, {'plan':execution, 'result':result})
    return {'path':str(path), 'sha256':digest}


def _layers(project_file):
    """Complete saved/pending bytes; missing only after pinned parent checks."""
    project = _root(str(Path(project_file).parent))
    def scan(path): return _scan(path, {'entries':10000, 'bytes':16 * 1024**2})
    with _pinned_directory(project), ExitStack() as stack:
        api = _Windows(); pinned = set()
        first = _pending(project, api, stack, pinned)
        saved_scan = scan(project/'Metadata')
        saved = read_event_reference_metadata_content(project/'Metadata')
        pending, pending_scan = {}, None
        if first['exists']:
            path = project/'.unsaved/Metadata'
            pending_scan = scan(path)
            pending = read_event_reference_metadata_content(path)
            if scan(path) != pending_scan:
                raise ValueError('Pending Metadata changed during full capture')
        if (_pending(project, api, stack, pinned) != first
                or read_event_reference_metadata_content(project/'Metadata') != saved
                or scan(project/'Metadata') != saved_scan):
            raise ValueError('Saved/pending Metadata changed between full observations')
        directories = [] if pending_scan is None else pending_scan['directories']
    return saved, pending, directories, saved_scan['directories']


def _snapshot_content(parent, token_id, content):
    """Exclusive verified byte snapshot under an already checked tool plan."""
    destination = parent/('event-reference-metadata-' + token_id)
    with _pinned_directory(parent):
        destination.mkdir(exist_ok=False)
        with _pinned_directory(destination):
            for relative, raw in sorted(content.items()):
                target = destination/relative
                if (not relative or Path(relative).is_absolute() or '..' in Path(relative).parts
                        or destination not in target.parents or type(raw) is not bytes):
                    raise ValueError('Invalid snapshot-relative byte input')
                target.parent.mkdir(parents=True, exist_ok=True)
                with _pinned_directory(target.parent):
                    fd = _Windows().descriptor(target, write=True, create=True)
                    with os.fdopen(fd, 'wb') as stream:
                        stream.write(raw); stream.flush(); os.fsync(stream.fileno())
            if read_event_reference_metadata_content(destination) != content:
                raise ValueError('Complete Metadata snapshot byte readback differs')
    return destination


def preview_prepared_event_reference(adapter, state, execution, identity, *,
                                     ack_no_transaction=False, ack_metadata_changes=False):
    """Durable preview/token stage shared by public Apply and the Test canary.

    Reuses the execution binding consumed by this module, not a second plan
    format. A supported route is not a production-qualification claim.
    State must already exist (normally allocated by bridge installation).
    Never create a caller-selected state tree or overwrite an earlier preview.
    """
    if any(type(flag) is not bool for flag in (ack_no_transaction, ack_metadata_changes)):
        raise apply.FmodApplyRefused('EventSound preview acknowledgements must be booleans')
    execution, identity = deepcopy(execution), deepcopy(identity)
    contract = execution['event_reference_execution']['contract']
    root = _root(str(state.root)); project = _root(str(Path(identity['project_file']).parent))
    if (state.project_key != identity['project_key'] or root == project
            or root in project.parents or project in root.parents):
        raise apply.FmodApplyRefused('EventSound preview state must be disjoint and project-bound')
    confirmation = None; receipt = None
    with (_pinned_directory(root), _pinned_directory(_root(str(state.snapshots_dir))),
          _pinned_directory(_root(str(state.tokens_dir))), _pinned_directory(_root(str(state.log_dir))),
          _NativeLease(state, stage='apply')):
        apply._live_identity(adapter, expected=identity)
        refreshed, _ = apply._event_reference_execution_plan(adapter, apply._normalized_plan(execution),
                                                            execution['authorization_scope'], identity)
        if canonical_plan_hash(refreshed) != canonical_plan_hash(execution):
            raise apply.FmodApplyRefused('EventSound preview binding changed before token mint')
        directory = state.plan_dir(str(execution['id']))
        if not directory.exists():
            directory.mkdir(exist_ok=False)
        directory = _location(state, str(execution['id']), contract)
        with _pinned_directory(directory):
            path = directory / ('event_reference_preview_' + secrets.token_hex(16) + '.json')
            receipt = {'path': str(path), 'sha256': _exclusive_json(path, execution)}
            if ack_no_transaction and ack_metadata_changes:
                minted = TokenStore(state).mint(stage='apply', target='fmod',
                    project_path=identity['project_file'], plan_id=str(execution['id']), plan=execution,
                    declared_targets=execution['declared_targets'], ack_no_transaction=True, ack_touches_disk=True)
                confirmation = {key: getattr(minted, key) for key in ('stage', 'expires_at', 'plan_hash')}
                confirmation['token'] = minted.token_id
    return {'ok': True, 'dry_run': True, 'plan': execution, 'preview_receipt': receipt,
            'confirmation': confirmation, 'runtime_qualified': False, 'public_dispatch_supported': True,
            'project_writes_performed': False, 'state_writes_performed': True,
            'next_step': 'Review this exact preview, then explicitly run the separate Apply stage with its one-use token.'
                         if confirmation else 'No token issued; explicit transaction and Metadata acknowledgements are required.'}


def run_prepared_event_reference(adapter, state, execution, initial_identity, *, token):
    """Consume one existing bound Apply token under the common project lease.

    Public dispatch and Test qualification share this coordinator. No callbacks,
    arbitrary JS, feature flag, Save/Build, deletes or direct XML restore.
    Every Bridge call is one-attempt and requires current session provenance.
    """
    execution, identity = deepcopy(execution), deepcopy(initial_identity)
    binding = execution['event_reference_execution']; contract = binding['contract']
    # Validate disjoint plain state BEFORE even allocating the lease file.
    parent = _location(state, str(execution['id']), contract)
    outcome = {}; interrupted = None
    try:
        with (_pinned_directory(parent), _pinned_directory(state.root),
              _pinned_directory(_root(str(state.tokens_dir))), _pinned_directory(_root(str(state.log_dir))),
              _NativeLease(state, stage='apply')):
            try:
                _plain(state.log_dir/'apply.jsonl', directory=False)
            except FileNotFoundError:
                pass
            _perform(adapter, state, execution, identity, token, parent, outcome)
            outcome['body_returned'] = True
        outcome['result'].update(workflow_contexts_closed=True,
                                 outcome_finalized=not outcome['result']['state_uncertain'])
    except BaseException as exc:
        if 'result' not in outcome:
            raise  # No token-consumption attempt; preserve admission errors.
        result = outcome['result']
        phase = 'workflow_context_exit' if outcome.get('body_returned') else 'workflow_body'
        result['completion_error'] = {'phase':phase, 'execution_phase':result['phase'], 'errors':_exception_chain(exc)}
        result['execution_verified_before_exit'] = result['ok']
        result['restoration_verified_before_exit'] = result['rollback_confirmed']
        result.update(phase=phase, ok=False, rollback_confirmed=False, state_uncertain=True,
                      workflow_contexts_closed=False, outcome_finalized=False)
        if not isinstance(exc, Exception):
            interrupted = exc
    finally:
        if 'result' in outcome:
            result = outcome['result']
            publication = None; needs_failure_report = False
            try:
                # All authoring/lease contexts have exited. Revalidate/pin only
                # report destinations; no Studio observation or mutation here.
                report_parent = _location(state, str(execution['id']), contract)
                with _pinned_directory(report_parent), _pinned_directory(_root(str(state.log_dir))):
                    publication = _persist_result(state, execution, result)
                    needs_failure_report = publication is None
            except BaseException as exc:
                result['audit_errors'].append({'phase':'report_context', 'errors':_exception_chain(exc)})
                result.update(phase='report_context', ok=False, rollback_confirmed=False, state_uncertain=True,
                              outcome_finalized=False, report_may_be_stale='report_path' in result)
                needs_failure_report = True
                if not isinstance(exc, Exception) and interrupted is None:
                    interrupted = exc
            if (publication is not None and not needs_failure_report and interrupted is None
                    and not result['state_uncertain']):
                try:
                    # Report I/O and all context exits may take time. The final
                    # receipt must not bless an earlier graph/Metadata snapshot.
                    # This trusted closure only observes; it never repairs drift.
                    outcome['verify_handoff']()
                except BaseException as exc:
                    result['handoff_error'] = {'phase':'post_publication_verification',
                        'errors':_exception_chain(exc), 'details':apply._exception_details(exc)}
                    if result['error'] is None:
                        result['error'] = {'phase':'post_publication_verification',
                            'message':str(exc), 'details':apply._exception_details(exc)}
                    result.update(phase='post_publication_verification', ok=False,
                        rollback_confirmed=False, staging_closed_without_writes=False,
                        state_uncertain=True, outcome_finalized=False)
                    needs_failure_report = True
                    if not isinstance(exc, Exception):
                        interrupted = exc
            if needs_failure_report:
                previous_publication = publication; publication = None
                try:
                    publication = _persist_finalization_failure(state, execution, result, previous_publication)
                except BaseException as exc:
                    result['audit_errors'].append({'phase':'failure_report_context', 'errors':_exception_chain(exc)})
                    result.update(ok=False, rollback_confirmed=False, state_uncertain=True,
                                  outcome_finalized=False, report_may_be_stale=True)
                    if not isinstance(exc, Exception) and interrupted is None:
                        interrupted = exc
            # This external receipt is produced only after report guards exit.
            # It cannot be embedded in the bytes it hashes. Stored reports and
            # log lines alone are not terminal-success authority.
            result['report_receipt'] = publication
    if interrupted is not None:
        raise interrupted
    return outcome['result']


def _exception_chain(exc):
    """Keep every chained exit failure, not only the last __exit__ exception."""
    rows = []; seen = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        rows.append({'type':type(exc).__name__, 'message':str(exc), 'details':apply._exception_details(exc)})
        exc = exc.__cause__ if exc.__cause__ is not None else exc.__context__
    return rows


def _perform(adapter, state, execution, identity, token, parent, outcome):
    binding = execution['event_reference_execution']; contract = binding['contract']
    plan_id = str(execution['id']); plan_hash = canonical_plan_hash(execution)
    store = TokenStore(state)
    _plain(store._path(token), directory=False)
    recorded = store.read(token)
    if (recorded.token_id != token or recorded.stage != 'apply' or recorded.target != 'fmod'
            or recorded.project_key != state.project_key or state.project_key != identity['project_key']
            or apply._path_key(recorded.project_path) != apply._path_key(identity['project_file'])
            or recorded.plan_id != plan_id or recorded.plan_hash != plan_hash
            or recorded.scope_digest != scope_digest(execution['declared_targets'])
            or recorded.ack_no_transaction is not True or recorded.ack_touches_disk is not True
            or recorded.consumed_at is not None or time.time() >= recorded.expires_at):
        raise apply.FmodApplyRefused('EventSound requires a fresh exact acknowledged FMOD Apply token')
    apply._live_identity(adapter, expected=identity)
    refreshed, _ = apply._event_reference_execution_plan(adapter, apply._normalized_plan(execution),
                                                       execution['authorization_scope'], identity)
    if canonical_plan_hash(refreshed) != plan_hash:
        raise apply.FmodApplyRefused('EventSound plan/authority/graph/Metadata/source changed before token spend')
    args = event_reference_session_arguments(plan_id, plan_hash,
        _hash({'token_id':recorded.token_id, 'nonce':recorded.nonce, 'plan_hash':plan_hash}))
    session_args = dict(plan_id=plan_id, plan_hash=plan_hash, session_key=args['eventReferenceSessionKey'],
                        source_file=execution['event_reference_source_file'],
                        source_load=execution['event_reference_source_load'])
    read_event_reference_session(adapter, contract, **session_args, expect_open=False)
    before, pending, directories, saved_dirs = _layers(identity['project_file'])
    if pending or directories or saved_dirs != execution['event_reference_metadata_directories']:
        raise apply.FmodApplyRefused('EventSound snapshot requires empty pending Metadata')
    verify_event_reference_metadata(contract, binding['metadata_contract'], before, before, {}, restoring=True)
    snapshot = _snapshot_content(parent, token, before)
    result = {'ok':False, 'dry_run':False, 'plan_id':plan_id, 'token':token, 'phase':'before_token_spend',
        'token_consumed':False, 'token_consumption_attempted':False, 'snapshot':str(snapshot),
        'session_arguments':args, 'journal_receipt':None, 'observations':[], 'bridge_calls':[],
        'error':None, 'recovery_error':None, 'audit_errors':[], 'writes_may_have_applied':False,
        'state_uncertain':True, 'rollback_confirmed':False, 'runtime_qualified':False,
        'transfer':{}, 'authoring_attempted':False, 'staging_closed_without_writes':False,
        'workflow_contexts_closed':False, 'outcome_finalized':False, 'report_requires_final_receipt':True}
    outcome['result'] = result
    receipt = None
    operation_id = next(op.id for op in apply._normalized_plan(execution).operations if op.enabled)

    def append(phase, evidence):
        nonlocal receipt
        result['phase'] = phase
        receipt = append_event_reference_phase(state, receipt, phase, evidence,
            expected_execution_sha256=plan_hash, expected_contract_sha256=contract['contract_sha256'])
        result['journal_receipt'] = deepcopy(receipt)

    def guard(expect_open, *, dirty):
        apply._live_identity(adapter, expected=identity, allow_open_session=expect_open, allow_dirty=dirty)
        dirty_state = adapter.is_dirty()
        if (dirty_state.get('known') is not True or type(dirty_state.get('dirty')) is not bool
                or (not dirty and dirty_state['dirty'])):
            raise ValueError('EventSound requires a known boolean dirty state at every execution boundary')
        if event_reference_source_manifest() != binding['sources']:
            raise ValueError('Packaged implementation changed during EventSound execution')
        return read_event_reference_session(adapter, contract, **session_args, expect_open=expect_open)

    def metadata(*, restoring):
        saved, current, current_dirs, saved_dirs = _layers(identity['project_file'])
        observation = {'saved_diff':compare_metadata_content(before, saved),
                       'pending_diff':compare_metadata_content(
                           {k:before[k] for k in current if k in before}, current),
                       'pending_directories':current_dirs,
                       'saved_directory_diff':{
                           'added':sorted(set(saved_dirs) - set(execution['event_reference_metadata_directories'])),
                           'removed':sorted(set(execution['event_reference_metadata_directories']) - set(saved_dirs))}}
        result['observations'].append({'metadata':observation})
        if saved_dirs != execution['event_reference_metadata_directories']:
            raise ValueError('Saved Metadata directory topology changed outside the plan')
        checked = verify_event_reference_metadata(contract, binding['metadata_contract'], before,
            saved, current, restoring=restoring,
            allow_restored_pending=restoring and result['authoring_attempted'])
        expected_dirs = sorted({p.as_posix() for name in current for p in Path(name).parents if p != Path('.')})
        if current_dirs != expected_dirs or (restoring and current_dirs and not result['authoring_attempted']):
            raise ValueError('Unexpected pending Metadata directory topology')
        return checked

    def observe(*, restoring, expect_open):
        # Studio can retain dirty XML after reversing an in-memory setter.
        # Only post-attempt verification may inspect it; metadata() still admits
        # solely the exact original bytes of the authorized source file.
        allow_dirty = not restoring or result['authoring_attempted']
        guard(expect_open, dirty=allow_dirty)
        graph = verify_event_reference_execution(adapter, contract, restoring=restoring)
        result['observations'].append({'graph':graph})
        files = metadata(restoring=restoring)
        # Disk reads/slow journal operations must not hide a subsequent model drift.
        again = verify_event_reference_execution(adapter, contract, restoring=restoring)
        result['observations'].append({'graph':again})
        guard(expect_open, dirty=allow_dirty)
        return {'graph':again, 'metadata':files}

    def call(name, extra=None):
        row = {'function':name, 'arguments':{**args, **(extra or {})}, 'reply':None}
        result['bridge_calls'].append(row)
        result['phase'] = 'call_' + name
        result['writes_may_have_applied'] = True
        try:
            row['reply'] = adapter.call_bridge(name, row['arguments'], kind='apply')
        except Exception as exc:
            row['error'] = {'message':str(exc), 'details':apply._exception_details(exc)}
            raise
        return row['reply']

    def verify_handoff():
        count = len(result['observations'])
        # Failed reads retain all partial observations for the immutable failure
        # amendment. Successful identical observations need not duplicate the
        # report's graphs; the external receipt is withheld until this returns.
        observe(restoring=not result['ok'], expect_open=False)
        del result['observations'][count:]
    outcome['verify_handoff'] = verify_handoff

    try:
        result['token_consumption_attempted'] = True
        spent = store.spend(token, stage='apply', plan=execution, project_path=identity['project_file'])
        result['token_consumed'] = True
        expected_token = recorded.to_dict(); expected_token['consumed_at'] = spent.consumed_at
        if spent.to_dict() != expected_token:
            raise ValueError('EventSound token changed between admission and atomic consumption')
        result['phase'] = 'persist_before'
        receipt = prepare_event_reference_journal(state, plan_id, operation_id, contract,
                                                   execution_sha256=plan_hash, metadata_snapshot=snapshot)
        result['journal_receipt'] = deepcopy(receipt)
        observe(restoring=True, expect_open=False)
        append('begin_intent', {'session_arguments':args, 'source_file':session_args['source_file']})
        guard(False, dirty=False)
        transfer_open = False
        def transfer_guard():
            guard(transfer_open, dirty=False)
            saved_now, pending_now, pending_dirs, saved_dirs = _layers(identity['project_file'])
            if (saved_now != before or pending_now or pending_dirs or
                    saved_dirs != execution['event_reference_metadata_directories']):
                metadata(restoring=True)  # Preserve full observed diffs on failure.
                raise ValueError('Metadata changed during reference transfer')
        def transfer_dispatch(operation, payload):
            nonlocal transfer_open
            if operation == 'begin':
                reply = call('beginEventReferenceTransfer', {'transfer':payload,
                    'projectFile':identity['project_file'], 'workspaceId':identity['workspace_id'],
                    'contractSha256':contract['contract_sha256']})
                transfer_open = True
                return reply
            return call('transferEventReference', {'operation':operation, 'chunk':payload,
                        'contractSha256':contract['contract_sha256']})
        reply = transfer_json_object({'authorization':execution['authorization_scope'],
            'contract':contract, 'declaredTargets':sorted(set(execution['declared_targets']))},
            dispatch=transfer_dispatch, guard=transfer_guard, evidence=result['transfer'])
        owned = guard(True, dirty=False)
        append('begin_observed', {'reply':reply, 'session':owned, 'transfer':result['transfer']})
        # A structurally identical operation does not dispatch an instrument setter.
        observe(restoring=True, expect_open=True)
        append('apply_intent', {'operation_id':operation_id, 'contract_sha256':contract['contract_sha256']})
        guard(True, dirty=False)
        result['authoring_attempted'] = True
        reply = call('applyEventReference', {'operationId':operation_id, 'contractSha256':contract['contract_sha256']})
        if type(reply) is not dict or type(reply.get('changed')) is not bool or reply['changed'] is contract['no_op']:
            raise ValueError('Malformed or unexpected EventSound write reply')
        append('apply_observed', {'reply':reply})
        checked = observe(restoring=False, expect_open=True)
        append('forward_verification', checked)
        append('end_intent', {'session_arguments':args})
        observe(restoring=False, expect_open=True)
        reply = call('endPlan')
        if (type(reply) is not dict or reply.get('planId') != plan_id
                or reply.get('eventReferenceVerification') != {'verified':True, 'contract_sha256':contract['contract_sha256']}):
            raise ValueError('Malformed EventSound end reply; not proof of closure')
        append('end_observed', {'reply':reply})
        checked = observe(restoring=False, expect_open=False)
        append('session_verification', checked)
        result.update(ok=True, state_uncertain=False)
    except Exception as exc:
        result['error'] = {'phase':result['phase'], 'message':str(exc), 'details':apply._exception_details(exc)}
        try:
            if receipt is None or not result['writes_may_have_applied']:
                raise ValueError('No proven dispatched session; no recovery call is permitted')
            append('failure', result['error'])
            # No end/abort retry. Only an exact still-open owned session can be recovered.
            guard(True, dirty=True)
            live = read_event_reference_execution(adapter, contract)
            assessment = assess_event_reference_recovery(contract, live['observation'])
            result['observations'].append({'recovery_graph':live, 'assessment':assessment})
            if assessment['state'] not in {'before', 'expected_after'}:
                raise ValueError('EventSound recovery refuses a third or unknown state')
            metadata(restoring=assessment['state'] == 'before')
            append('recovery_assessment', {'observation':live, 'assessment':assessment})
            if not result['authoring_attempted']:
                if assessment['state'] != 'before':
                    raise ValueError('Unwritten reference staging cannot adopt a changed graph')
                append('transfer_close_intent', {'session_arguments':args})
                observe(restoring=True, expect_open=True)
                reply = call('transferEventReference', {'operation':'close', 'contractSha256':contract['contract_sha256']})
                append('transfer_close_observed', {'reply':reply})
                if (type(reply) is not dict or set(reply) != {'planId','sessionClosed','rollbackConfirmed'}
                        or reply['planId'] != plan_id or reply['sessionClosed'] is not True
                        or reply['rollbackConfirmed'] is not False):
                    raise ValueError('Reference staging close did not return the exact non-rollback receipt')
                checked = observe(restoring=True, expect_open=False)
                append('staging_verification', checked)
                result.update(staging_closed_without_writes=True, writes_may_have_applied=False, state_uncertain=False)
            else:
                append('abort_intent', {'session_arguments':args})
                observe(restoring=assessment['state'] == 'before', expect_open=True)
                reply = call('abortPlan')
                append('abort_observed', {'reply':reply})
                if (type(reply) is not dict or reply.get('planId') != plan_id or reply.get('sessionClosed') is not True
                        or type(reply.get('eventReferenceRecovery')) is not dict
                        or reply['eventReferenceRecovery'].get('restored') is not True):
                    raise ValueError('EventSound recovery response did not prove restoration')
                checked = observe(restoring=True, expect_open=False)
                append('restoration_verification', checked)
                result.update(rollback_confirmed=True, state_uncertain=False)
        except Exception as recovery_error:
            result['recovery_error'] = {'phase':result['phase'], 'message':str(recovery_error),
                                      'details':apply._exception_details(recovery_error)}
    finally:
        # Complete evidence survives every post-consumption path, including a
        # partial token claim, unknown write reply or failed durable phase append.
        if not result['ok'] and result['error'] is None:
            result['error'] = {'phase':result['phase'], 'message':'Execution interrupted before a verified outcome'}
        try:
            result['final_metadata'] = metadata(restoring=result['rollback_confirmed'] or not result['writes_may_have_applied'])
        except Exception as exc:
            result['final_metadata_error'] = {'message':str(exc), 'details':apply._exception_details(exc)}
            result.update(ok=False, state_uncertain=True)
        try:
            if receipt is not None:
                # This record predates releasing the project lease/handles.
                # It is complete execution evidence, never a final success.
                provisional = deepcopy(result)
                provisional.update(execution_verified=result['ok'], restoration_verified=result['rollback_confirmed'],
                                   ok=False, rollback_confirmed=False, state_uncertain=True)
                append('final_report', {'result':provisional})
        except Exception as exc:
            result.update(ok=False, state_uncertain=True)
            result['audit_errors'].append({'phase':'final_journal', 'message':str(exc),
                                           'details':apply._exception_details(exc)})
    return result
