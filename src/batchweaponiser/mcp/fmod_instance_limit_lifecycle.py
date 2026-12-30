"""Internal physical cap Token/lease coordinator; no public dispatch yet.

Fixed trusted implementation only. No arbitrary callbacks, JS, Save/Build or
metadata restore. Original evidence never enters canonical plan hashes.
"""
from copy import deepcopy
from contextlib import ExitStack, contextmanager
from pathlib import Path
import secrets
import time

from batchweaponiser.fmod.fmod_adapter import derive_project_key
from batchweaponiser.fmod.fmod_instance_limit_graph import normalize_event_physical_state
from batchweaponiser.fmod.fmod_instance_limit_metadata import verify_instance_limit_metadata
from batchweaponiser.fmod.fmod_instance_limit_receiver import receive_instance_limit_report,verified_instance_limit_ack_receipt,verified_instance_limit_published_receipt
from batchweaponiser.fmod.fmod_json_report import MAX_BYTES
from batchweaponiser.fmod.fmod_instance_limit_inventory import validate_instance_limit_inventory
from batchweaponiser.fmod.fmod_instance_limit_owner_trace import empty_owner_trace,record_owner_trace,verify_owner_trace
from batchweaponiser.fmod.fmod_instance_limit_replies import verify_successful_instance_limit_reply
from batchweaponiser.fmod.fmod_instance_limit_settlement import verify_physical_settlement
from batchweaponiser.fmod.fmod_complete_report import write_complete_report
from batchweaponiser.fmod.fmod_scalars import graph_core
from batchweaponiser.fmod.fmod_source_manifest import packaged_source_manifest
from batchweaponiser.fmod.fmod_source_sync import _hash, _root, _plain
from batchweaponiser.fmod.fmod_source_sync_backup import _encode, _exclusive_json
from batchweaponiser.fmod.fmod_state import ProjectState, TokenStore, canonical_plan_hash, scope_digest
from batchweaponiser.fmod.fmod_event_reference_journal import _pinned_directory
from batchweaponiser.mcp.fmod_event_reference_lifecycle import _NativeLease, _layers, _snapshot_content, _append_result_log
from batchweaponiser.mcp.fmod_lease_completion import consume_registered_token, run_with_lease_report
from batchweaponiser.mcp import fmod_apply_tools as apply


def _require_bounded_native_transport(adapter):
    from batchweaponiser.fmod.fmod_adapter import FmodBackendAdapter
    from batchweaponiser.fmod.fmod_core import FmodStudioTcp
    from batchweaponiser.fmod.fmod_instance_limit_resources import BoundedInstanceLimitClient
    # Existing test SDK models are NOT native qualification. Real raw TCP may
    # never silently enter this private chain without explicit bounded setup.
    if (isinstance(adapter,FmodBackendAdapter)
            and isinstance(adapter.client,(FmodStudioTcp,BoundedInstanceLimitClient))
            and (type(adapter) is not FmodBackendAdapter or type(adapter.client) is not BoundedInstanceLimitClient)):
        raise apply.FmodApplyRefused('Private native instance-limit execution requires an explicit bounded transport',
            phase='physical_resource_transport')


def _resource_primary(adapter,error=None):
    from batchweaponiser.fmod.fmod_instance_limit_resources import BoundedInstanceLimitClient,InstanceLimitResourceExceeded
    client=getattr(adapter,'_client',None)
    if type(client) is BoundedInstanceLimitClient and client.breach is not None:return client.breach
    if isinstance(error,InstanceLimitResourceExceeded):return error
    return None


def _retain_resource_failure(adapter,result,parent,error=None):
    """State-only evidence. Never clears uncertainty or grants SDK recovery."""
    primary=_resource_primary(adapter,error)
    if primary is None:return result.get('sdk_dispatch_forbidden') is True
    result.update(ok=False,rollback_confirmed=False,state_uncertain=True,outcome_finalized=False,
        sdk_dispatch_forbidden=True,sdk_response_complete=False)
    if result.get('sdk_resource_persistence_attempted') is True:return True
    result['sdk_resource_persistence_attempted']=True
    result['sdk_resource_failure']=dict(phase=result.get('phase'),type=type(primary).__name__,
        message=str(primary),details=apply._exception_details(primary))
    from batchweaponiser.fmod.fmod_instance_limit_resources import persist_instance_limit_receive_failure
    try:
        path=parent/('physical_resource_failure_'+str(result['token'])+'_'+secrets.token_hex(16)+'.json')
        result['sdk_resource_failure_receipt']=persist_instance_limit_receive_failure(primary,path)
    except BaseException as failure:
        result.setdefault('audit_errors',[]).append(dict(phase='resource_failure_publication',
            type=type(failure).__name__,message=str(failure),details=apply._exception_details(failure)))
        if not isinstance(failure,Exception):raise
    return True


def _state_root(state,identity):
    if not isinstance(state,ProjectState) or state.project_key!=derive_project_key(identity['workspace_id'],identity['project_file']):
        raise apply.FmodApplyRefused('Physical state must belong to the exact original project')
    root=_root(str(state.root));project=_root(str(Path(identity['project_file']).parent))
    if root==project or root in project.parents or project in root.parents:
        raise apply.FmodApplyRefused('Physical state must be disjoint from the project')
    return root


def _location(state,execution,identity):
    root=_state_root(state,identity)
    directory=state.plan_dir(str(execution['id']))
    if directory==root or root not in directory.parents:raise apply.FmodApplyRefused('Physical plan state escaped its project root')
    return _root(str(directory))


def _budget(execution,evidence,directory,log_path):
    from batchweaponiser.fmod.fmod_instance_limit_resources import require_instance_limit_resource_contract
    try:require_instance_limit_resource_contract(execution.get('instance_limit_execution',{}).get('resource_contract'))
    except ValueError as invalid:
        raise apply.FmodApplyRefused(str(invalid),phase='physical_resource_binding') from invalid
    from batchweaponiser.fmod.fmod_instance_limit_resources import controlled_instance_limit_rpc_budget
    rpc_capacity=controlled_instance_limit_rpc_budget()
    if not rpc_capacity['controlled_cycle_fits']:
        raise apply.FmodApplyRefused('Private controlled SDK call count exceeds its source-bound dispatch ceiling',
            phase='physical_rpc_capacity',rpc_capacity=rpc_capacity)
    from batchweaponiser.fmod.fmod_instance_limit_capacity import planned_instance_limit_capacity
    model=planned_instance_limit_capacity(execution['instance_limit_execution']['contract'],evidence['state'])
    if not model['known_states_fit']:
        raise apply.FmodApplyRefused('Complete planned physical report exceeds transport/parser capacity',
            phase='physical_planned_capacity',report_capacity=model)
    if not model['receiver_capacity']['known_receiver_evidence_fit']:
        raise apply.FmodApplyRefused('Complete planned receiver evidence exceeds final record capacity',
            phase='physical_receiver_capacity',report_capacity=model)
    if not model['owner_receiver_capacity']['known_receiver_copies_fit']:
        raise apply.FmodApplyRefused('Complete planned owner receiver array exceeds final record capacity',
            phase='physical_owner_receiver_capacity',report_capacity=model)
    if not model['owner_state_capacity']['known_components_fit']:
        raise apply.FmodApplyRefused('Complete planned receiver and physical state components exceed final record capacity',
            phase='physical_owner_state_capacity',report_capacity=model)
    from batchweaponiser.fmod.fmod_instance_limit_metadata_capacity import planned_metadata_capacity
    binding=execution['instance_limit_execution']
    metadata=planned_metadata_capacity(binding['contract'],evidence['state'],evidence['metadata_content'],
        binding['metadata_contract'],binding['saved_metadata_directories'])
    # Existing observations list framing overcounts the second standalone
    # Metadata list slightly; retain this conservative cost, never omit rows.
    key_cost=len(_encode({'final_metadata':None}))-len(_encode(None))-2+1
    combined=(model['owner_state_capacity']['known_components_ascii_bound']
        +metadata['known_metadata_array_ascii_bound']+metadata['known_final_metadata_ascii_bound']+key_cost)
    limit=model['owner_state_capacity']['complete_record_limit']
    model.update(model='planned_physical_states_v5',metadata_capacity=metadata,
        owner_metadata_capacity=dict(known_components_ascii_bound=combined,complete_record_limit=limit,
            known_components_fit=combined<=limit,complete_owner_trace_bounded=False,
            unknown_sdk_and_metadata_failures_bounded=False,complete_storage_bounded=False,
            native_qualified=False,public_execution_qualified=False))
    if not model['owner_metadata_capacity']['known_components_fit']:
        raise apply.FmodApplyRefused('Complete planned Metadata and owner components exceed final record capacity',
            phase='physical_owner_metadata_capacity',report_capacity=model)
    from batchweaponiser.fmod.fmod_instance_limit_settle_capacity import planned_settle_capacity
    try:
        settle=planned_settle_capacity(evidence['settlement_identity'],evidence['dirty_state'],
            evidence['metadata_content'],binding['metadata_contract']['source_file'])
    except ValueError as invalid:
        raise apply.FmodApplyRefused(str(invalid),phase='physical_settle_capacity',
            dirty_state=deepcopy(evidence['dirty_state']),report_capacity=model) from invalid
    settled_total=combined+settle['known_settle_array_ascii_bound']
    model.update(model='planned_physical_states_v6',settle_capacity=settle,
        owner_settle_capacity=dict(known_components_ascii_bound=settled_total,complete_record_limit=limit,
            known_components_fit=settled_total<=limit,complete_owner_trace_bounded=False,
            unknown_sdk_and_settle_failures_bounded=False,complete_storage_bounded=False,
            native_qualified=False,public_execution_qualified=False))
    if not model['owner_settle_capacity']['known_components_fit']:
        raise apply.FmodApplyRefused('Complete planned settle and owner components exceed final record capacity',
            phase='physical_owner_settle_capacity',report_capacity=model)
    from batchweaponiser.fmod.fmod_instance_limit_execution_capacity import planned_execution_record_capacity
    records=planned_execution_record_capacity(execution,directory)
    record_total=settled_total+records['known_components_ascii_bound']
    model.update(model='planned_physical_states_v8',execution_records_capacity=records,
        owner_execution_capacity=dict(known_components_ascii_bound=record_total,complete_record_limit=limit,
            known_components_fit=record_total<=limit,complete_owner_trace_bounded=False,
            replies_and_failures_bounded=False,complete_storage_bounded=False,
            native_qualified=False,public_execution_qualified=False))
    if not model['owner_execution_capacity']['known_components_fit']:
        raise apply.FmodApplyRefused('Complete planned execution records and owner components exceed final record capacity',
            phase='physical_owner_execution_capacity',report_capacity=model)
    from batchweaponiser.fmod.fmod_instance_limit_publication_capacity import planned_publication_capacity
    publication=planned_publication_capacity(execution,record_total,model['owner_receiver_capacity'],
        directory,log_path,evidence['metadata_content'],evidence['settlement_identity'])
    model.update(model='planned_physical_states_v9',publication_capacity=publication)
    if not publication['known_phase_file_fits']:
        raise apply.FmodApplyRefused('Complete planned owner phase file exceeds record capacity',
            phase='physical_phase_publication_capacity',report_capacity=model)
    if not publication['known_success_report_fits']:
        raise apply.FmodApplyRefused('Complete planned owner publication exceeds final record capacity',
            phase='physical_owner_publication_capacity',report_capacity=model)
    # Admission for the known controlled cycle, not native/failure qualification.
    # Never clip a graph or drop observations to fit. Exceptional native-report
    # capacity and reconciliation must still pass before public dispatch.
    if len(_encode({'execution':execution,'original_state':evidence['state']}))*32>MAX_BYTES:
        raise apply.FmodApplyRefused('Complete physical lifecycle evidence exceeds its conservative report admission budget')
    model['rpc_capacity']=rpc_capacity
    return model


def preview_instance_limit(adapter,state,execution,identity,*,ack_no_transaction=False,ack_metadata_changes=False):
    _require_bounded_native_transport(adapter)
    if any(type(flag) is not bool for flag in (ack_no_transaction,ack_metadata_changes)):
        raise apply.FmodApplyRefused('Physical preview acknowledgements must be explicit booleans')
    execution=deepcopy(execution);identity=deepcopy(identity)
    root=_state_root(state,identity)
    state.plan_dir(str(execution['id']))  # validate reserved/unsafe IDs before lease allocation
    with (_pinned_directory(root),_pinned_directory(_root(str(state.snapshots_dir))),
          _pinned_directory(_root(str(state.tokens_dir))),_pinned_directory(_root(str(state.log_dir))),
          _NativeLease(state,stage='apply')):
        refreshed,evidence=apply._instance_limit_execution_plan(adapter,apply._normalized_plan(execution),execution['authorization_scope'],identity)
        if canonical_plan_hash(refreshed)!=canonical_plan_hash(execution):
            raise apply.FmodApplyRefused('Physical preview changed before token mint')
        capacity=_budget(execution,evidence,state.plan_dir(str(execution['id'])),state.log_dir/'apply.jsonl')
        directory=state.plan_dir(str(execution['id']))
        if not directory.exists():directory.mkdir(exist_ok=False)
        directory=_location(state,execution,identity)
        with _pinned_directory(directory):
            receipt={'path':str(directory/('physical_preview_'+secrets.token_hex(16)+'.json'))}
            receipt['sha256']=_exclusive_json(Path(receipt['path']),execution)
            confirmation=None
            if ack_no_transaction and ack_metadata_changes:
                token=TokenStore(state).mint(stage='apply',target='fmod',project_path=identity['project_file'],
                    plan_id=str(execution['id']),plan=execution,declared_targets=execution['declared_targets'],
                    ack_no_transaction=True,ack_touches_disk=True)
                confirmation={'token':token.token_id,'stage':token.stage,'expires_at':token.expires_at,'plan_hash':token.plan_hash}
    return dict(ok=True,dry_run=True,plan=execution,preview_receipt=receipt,confirmation=confirmation,
        runtime_qualified=False,public_execution_qualified=False,project_writes_performed=False,
        report_capacity=capacity)


def run_instance_limit(adapter,state,execution,identity,*,token):
    _require_bounded_native_transport(adapter)
    execution=deepcopy(execution);identity=deepcopy(identity)
    parent=_location(state,execution,identity)
    registered={}
    def trace(result):
        proof=verify_owner_trace(result);result['owner_trace_verification']=proof
        if not proof['within_limits']:
            result.update(ok=False,rollback_confirmed=False,state_uncertain=True,outcome_finalized=False)
            result.setdefault('audit_errors',[]).append({'phase':'owner_trace','details':proof})
    def operation(outcome):
        registered['outcome']=outcome
        with (_pinned_directory(parent),_pinned_directory(_root(str(state.tokens_dir))),
              _pinned_directory(_root(str(state.log_dir)))):
            return _perform(adapter,state,execution,identity,token,parent,outcome)
    def publish(current,result):
        # Outside native lease. Never overwrite a previous success-shaped result.
        result.update(report_requires_final_receipt=True,outcome_finalized=False)
        receipt=None
        try:
            _retain_resource_failure(adapter,result,parent)
            trace(result)
            with _pinned_directory(_location(state,current,identity)),_pinned_directory(_root(str(state.log_dir))):
                _append_result_log(state,result)
                path=parent/('physical_result_'+str(result['token'])+'_'+secrets.token_hex(16)+'.json')
                result['report_path']=str(path)
                receipt=write_complete_report(path,{'plan':current,'result':result})
            if not result['state_uncertain']:
                registered['outcome']['verify_handoff']()
                trace(result)
                if not result['owner_trace_verification']['within_limits']:
                    raise ValueError('Physical final handoff trace exceeded its fixed owner bound')
                result['handoff_verified']=True
                # Handoff adds complete graph/Metadata observations. The first
                # immutable report is only provisional; never return its receipt
                # as if it contained the newly verified evidence.
                with _pinned_directory(_location(state,current,identity)),_pinned_directory(_root(str(state.log_dir))):
                    result['previous_report']=receipt
                    final=parent/('physical_handoff_result_'+str(result['token'])+'_'+secrets.token_hex(16)+'.json')
                    result['report_path']=str(final)
                    receipt=write_complete_report(final,{'plan':current,'result':result})
                    _append_result_log(state,result)
            result['report_receipt']=receipt;result['outcome_finalized']=not result['state_uncertain']
        except BaseException as exc:
            _retain_resource_failure(adapter,result,parent,exc)
            trace(result)
            result['publication_failure']={'attempted_path':result.get('report_path'),'last_verified_receipt':receipt}
            result.setdefault('audit_errors',[]).append({'phase':'final_publication','type':type(exc).__name__,
                'message':str(exc),'details':apply._exception_details(exc)})
            result.update(ok=False,rollback_confirmed=False,state_uncertain=True,outcome_finalized=False,
                report_may_be_stale='report_path' in result)
            result['report_receipt']=None
            try:
                with _pinned_directory(_location(state,current,identity)),_pinned_directory(_root(str(state.log_dir))):
                    result['previous_report']=receipt or {'path':result.get('report_path'),'verified':False}
                    failure=parent/('physical_failure_'+str(result['token'])+'_'+secrets.token_hex(16)+'.json')
                    result.update(report_path=str(failure),report_may_be_stale=False)
                    result['report_receipt']=write_complete_report(failure,{'plan':current,'result':result})
            except BaseException as amendment:
                result['audit_errors'].append({'phase':'failure_amendment','type':type(amendment).__name__,
                    'message':str(amendment),'details':apply._exception_details(amendment)})
                result['report_may_be_stale']=True
            if not isinstance(exc,Exception):raise
    class Lease:
        def __enter__(self):
            self.stack=ExitStack()
            try:
                for path in (state.root,state.snapshots_dir,state.tokens_dir,state.log_dir):
                    self.stack.enter_context(_pinned_directory(_root(str(path))))
                return self.stack.enter_context(_NativeLease(state,stage='apply'))
            except BaseException:
                self.stack.close();raise
        def __exit__(self,*args):return self.stack.__exit__(*args)
    # All native ancestors/lease contexts finish before the final publication.
    return run_with_lease_report(Lease(),operation,publish)


def _perform(adapter,state,execution,identity,token,parent,outcome):
    binding=execution['instance_limit_execution'];contract=binding['contract'];plan_id=str(execution['id'])
    plan_hash=canonical_plan_hash(execution);store=TokenStore(state)
    _plain(store._path(token),directory=False);recorded=store.read(token)
    if (recorded.token_id!=token or recorded.stage!='apply' or recorded.target!='fmod'
            or recorded.project_key!=state.project_key or state.project_key!=identity['project_key']
            or apply._path_key(recorded.project_path)!=apply._path_key(identity['project_file'])
            or recorded.plan_id!=plan_id or recorded.plan_hash!=plan_hash
            or recorded.scope_digest!=scope_digest(execution['declared_targets'])
            or recorded.ack_no_transaction is not True or recorded.ack_touches_disk is not True
            or recorded.consumed_at is not None or time.time()>=recorded.expires_at):
        raise apply.FmodApplyRefused('Physical execution requires its fresh exact acknowledged Apply token')
    refreshed,evidence=apply._instance_limit_execution_plan(adapter,apply._normalized_plan(execution),execution['authorization_scope'],identity)
    if canonical_plan_hash(refreshed)!=plan_hash:raise apply.FmodApplyRefused('Physical plan/source/identity/graph/Metadata changed before spend')
    _budget(execution,evidence,parent,state.log_dir/'apply.jsonl')
    before=evidence['metadata_content'];original=evidence['state']
    snapshot=_snapshot_content(parent,token,before)
    refreshed,post_snapshot=apply._instance_limit_execution_plan(adapter,apply._normalized_plan(execution),execution['authorization_scope'],identity)
    if canonical_plan_hash(refreshed)!=plan_hash:
        raise apply.FmodApplyRefused('Physical inputs changed during full snapshot; token remains unconsumed')
    _budget(execution,post_snapshot,parent,state.log_dir/'apply.jsonl')
    key=_hash({'token_id':token,'nonce':recorded.nonce,'plan_hash':plan_hash})
    args=dict(planId=plan_id,planHash=plan_hash,instanceLimitSessionKey=key,contractSha256=contract['contract_sha256'])
    result=dict(ok=False,dry_run=False,plan_id=plan_id,token=token,phase='before_spend',snapshot=str(snapshot),
        token_consumed=False,token_consumption_attempted=False,writes_may_have_applied=False,state_uncertain=True,
        rollback_confirmed=False,observations=[],bridge_calls=[],reports=[],phases=[],error=None,recovery_error=None,
        audit_errors=[],native_qualified=False,public_execution_qualified=False,authoring_attempted=False,
        serializer_settled=False,owner_trace_counts=empty_owner_trace())
    outcome.update(plan=execution,result=result)
    ack_receipt_leases=ExitStack()
    def publication_guard(directory):
        if directory!=parent/'physical-reports':
            raise ValueError('Physical receipt publication escaped its original plan directory')
        ack_receipt_leases.enter_context(_pinned_directory(_root(str(directory))))
        return dict(directory_path=str(directory),directory_held=True,native_qualified=False)
    @contextmanager
    def receipt_guard(path,expected_bytes):
        # Owner lifetime, not just one ACK call: keep original receipt/ancestors
        # locked through inverse/session close and all finally diagnostics.
        pin=ack_receipt_leases.enter_context(verified_instance_limit_published_receipt(
            state,plan_id=plan_id,path=path,expected_bytes=expected_bytes))
        yield pin
    def phase(name,details=None):
        record_owner_trace(result['owner_trace_counts'],'phase_attempts')
        result['phase']=name
        record={'phase':name,'plan_hash':plan_hash,'session_key':key,'evidence':details}
        path=parent/('physical_phase_'+token+'_'+str(len(result['phases']))+'.json')
        try:digest=_exclusive_json(path,record)
        except BaseException:
            result['phase_persistence_failed']=True;raise
        result['phases'].append({'phase':name,'path':str(path),'sha256':digest})
        record_owner_trace(result['owner_trace_counts'],'phase_records')
    def hello(opened):
        if _resource_primary(adapter) is not None:raise _resource_primary(adapter)
        apply._live_identity(adapter,expected=identity,allow_open_session=opened,allow_dirty=opened or result['authoring_attempted'])
        h=adapter.call_bridge('hello',{'client':'batchweaponiser-physical-execution','instanceLimitSessionKey':key},kind='read')
        native=contract['project_identity'];s=h.get('sessionBinding') if type(h) is dict else None
        if (type(h) is not dict or h.get('sessionOpen') is not opened or h.get('sourceFile')!=binding['source_file']
                or h.get('sourceLoad')!=binding['source_load'] or h.get('project',{}).get('filePath')!=native['project_path']
                or h.get('project',{}).get('workspaceId')!=native['workspace_id'] or h.get('applicationPath')!=native['application_path']
                or h.get('studio',{}).get('text')!=native['studio_version'] or h.get('studio',{}).get('buildNumber')!=native['build_number']
                or packaged_source_manifest()!=binding['sources']):
            raise ValueError('Original physical literal source/project/session identity changed')
        if opened and (type(s) is not dict or any(s.get(field)!=value for field,value in
                dict(planId=plan_id,planHash=plan_hash,kind='physical_instance_limit',instanceLimitSessionKey=key,
                    instanceLimitContractSha256=contract['contract_sha256'],instanceLimitOperationId=binding['operation_id'],
                    projectFile=native['project_path'],workspaceId=native['workspace_id']).items())):
            raise ValueError('Physical original Token session ownership is unproven')
        return h
    def graph(which):
        if _resource_primary(adapter) is not None:raise _resource_primary(adapter)
        record_owner_trace(result['owner_trace_counts'],'physical_reads')
        observed=adapter.inspect_event_physical_state(contract['request']['event'],max_objects=10000)
        result['observations'].append({'physical_state':deepcopy(observed)})
        checked=normalize_event_physical_state(observed.get('observations'),ref=contract['request']['event'],
            reader_sha256=observed.get('reader_sha256'),max_objects=10000)
        if (not checked['complete'] or checked['physical_state_sha256']!=observed.get('physical_state_sha256')
                or checked['project_identity']!=contract['project_identity'] or checked['source_sha256']!=contract['physical_source_sha256']
                or graph_core(checked['graph'])!=contract[which]['graph']
                or checked['census']['observations']['passes']['first']!=contract[which]['census']):
            raise ValueError('Physical whole graph/census/source differs from the exact '+which+' state')
    def observe(which,opened):
        record_owner_trace(result['owner_trace_counts'],'observes')
        if result['authoring_attempted'] and not result['serializer_settled']:
            settled=apply._settled_post_write_observation(adapter,metadata_dir=Path(identity['metadata_dir']),
                unsaved_metadata_dir=Path(identity['unsaved_metadata_dir']),expected_identity=identity,allow_open_session=opened,
                max_samples=binding['resource_contract']['settle_sample_limit'])
            result['observations'].append({'serializer_settle':settled})
            record_owner_trace(result['owner_trace_counts'],'settle_records')
            if (type(settled.get('samples')) is not int
                    or settled['samples']>binding['resource_contract']['settle_sample_limit']):
                raise ValueError('Private settlement exceeded its exact resource-bound sample ceiling')
            verify_physical_settlement(settled,identity=identity,before_content=before,
                source_file=binding['metadata_contract']['source_file'],minimum_samples=apply._POST_WRITE_STABLE_SAMPLES)
            result['serializer_settled']=True
        hello(opened);graph(which)
        saved,pending,dirs,saved_dirs=_layers(identity['project_file'])
        checked=verify_instance_limit_metadata(contract,original,binding['metadata_contract'],before,saved,pending,
            restoring=which=='before',allow_restored_pending=which=='before' and result['authoring_attempted'])
        result['observations'].append({'metadata':checked,'pending_directories':dirs,'saved_directories':saved_dirs})
        record_owner_trace(result['owner_trace_counts'],'metadata_records')
        expected_dirs=sorted({p.as_posix() for name in pending for p in Path(name).parents if p!=Path('.')})
        if saved_dirs!=binding['saved_metadata_directories'] or dirs!=expected_dirs:
            raise ValueError('Physical saved/pending Metadata directory topology changed')
        graph(which);hello(opened)
    def call(name,extra=None):
        if _resource_primary(adapter) is not None:raise _resource_primary(adapter)
        record_owner_trace(result['owner_trace_counts'],'direct_calls')
        if name in ('setEventMaxVoices','abortPlan'):result['serializer_settled']=False
        row={'function':name,'arguments':{**args,**(extra or {})},'reply':None};result['bridge_calls'].append(row)
        try:row['reply']=adapter.call_bridge(name,row['arguments'],kind='apply')
        except BaseException as exc:
            row['error']={'message':str(exc),'details':apply._exception_details(exc)};raise
        verify_successful_instance_limit_reply(name,row['reply'],execution)
        return row['reply']
    def receive(descriptor,which):
        if _resource_primary(adapter) is not None:raise _resource_primary(adapter)
        record_owner_trace(result['owner_trace_counts'],'ack_receives')
        receipt={};result['reports'].append(receipt)
        # Root/state/lease are already pinned; cached reads have exact original
        # native key. Current identity/model/Metadata is required only for ACK.
        def acknowledge_guard():
            if which is not None:observe(which,True)
            else:
                try:observe('expected_after',True)
                except Exception:observe('before',True)
        try:
            return receive_instance_limit_report(adapter,state,plan_id=plan_id,plan_hash=plan_hash,contract=contract,
                descriptor=descriptor,session_key=key,guard=lambda:_location(state,execution,identity),
                ack_guard=acknowledge_guard,evidence=receipt,receipt_guard=receipt_guard,
                publication_guard=publication_guard)
        except Exception as receive_error:
            if _retain_resource_failure(adapter,result,parent,receive_error):raise
            if receipt.get('ack_sent') is True and receipt.get('ack_confirmed') is False and receipt.get('durable_verified') is True:
                try:
                    cached=adapter.call_bridge('inspectInstanceLimitReports',args,kind='read')
                    receipt['reconciliation_inventory']=deepcopy(cached)
                    proof=ack_receipt_leases.enter_context(verified_instance_limit_ack_receipt(state,
                        plan_id=plan_id,plan_hash=plan_hash,contract=contract,session_key=key,inventory=cached,evidence=receipt))
                    acknowledge_guard();phase('ack_reconciliation_intent',proof)
                    acknowledge_guard()
                    fresh=adapter.call_bridge('inspectInstanceLimitReports',args,kind='read')
                    if fresh!=cached:raise ValueError('Original native ACK receipt changed during reconciliation')
                    phase('ack_reconciled',proof)
                    # Keep ORIGINAL receipt/ancestors pinned through native
                    # recovery/close. Finally release failures revoke success.
                    receipt.update(ack_reconciled=True,reconciliation_proof=proof)
                    return dict(report=receipt['report'],report_path=receipt['report_path'],
                        text_sha256=receipt['text_sha256'],acknowledged=True,native_qualified=False)
                except Exception as error:
                    _retain_resource_failure(adapter,result,parent,error)
                    receipt['reconciliation_error']={'type':type(error).__name__,'message':str(error),
                        'details':apply._exception_details(error)}
            raise
    def handoff():observe('expected_after' if result['ok'] else 'before',False)
    outcome['verify_handoff']=handoff
    try:
        consume_registered_token(store,recorded,result,stage='apply',plan=execution,project_path=identity['project_file'])
        phase('begin_intent');observe('before',False)
        call('beginPlan',dict(declaredTargets=execution['declared_targets'],authorizationScope=execution['authorization_scope'],
            instanceLimitContract=contract,instanceLimitOperationId=binding['operation_id']))
        phase('begin_observed');observe('before',True)
        phase('setter_intent');observe('before',True)
        result.update(authoring_attempted=True,writes_may_have_applied=True)
        reply=call('setEventMaxVoices',dict(operationId=binding['operation_id'],event=contract['request']['event'],
            mixer=contract['request']['mixer'],value=contract['request']['value'],expectedCurrent=contract['request']['expected_current']))
        if type(reply) is not dict or reply.get('ok') is not True or type(reply.get('report')) is not dict:
            raise ValueError('Physical setter reply is not its complete report descriptor')
        receive(reply['report'],'expected_after');phase('forward_verified');observe('expected_after',True)
        phase('close_intent');observe('expected_after',True)
        closed=call('endPlan')
        if type(closed) is not dict or closed.get('planId')!=plan_id:raise ValueError('Physical close acknowledgement is malformed')
        observe('expected_after',False);phase('closed_verified')
        result.update(ok=True,state_uncertain=False,phase='execution_verified')
        result['project_writes_performed']=not contract['no_op']
    except BaseException as exc:
        result['error']={'phase':result['phase'],'type':type(exc).__name__,'message':str(exc),'details':apply._exception_details(exc)}
        result.update(ok=False,state_uncertain=True)
        resource_blocked=_retain_resource_failure(adapter,result,parent,exc)
        # Recovery is deliberately owned/exact and one-attempt. A failed read/
        # journal/ACK never implies a missing or safe-to-close session.
        try:
            if resource_blocked:raise ValueError('Resource breach forbids all SDK recovery, ACK, inverse and session close')
            # Fixed cache inventory is keyed to the original Token. A typed SDK
            # error may hide a valid report pointer in its original reply; do
            # not guess IDs or let current authoring identity discard evidence.
            cached=adapter.call_bridge('inspectInstanceLimitReports',args,kind='read')
            result['cached_report_inventory']=deepcopy(cached)
            validate_instance_limit_inventory(cached,binding['operation_id'])
            for descriptor in cached['reports']:
                if type(descriptor) is not dict or type(descriptor.get('acknowledged')) is not bool:
                    raise ValueError('Original physical report descriptor is malformed')
                uncertain_ids={row['descriptor']['report_id'] for row in result['reports']
                    if row.get('ack_sent') is True and row.get('ack_confirmed') is not True and row.get('ack_reconciled') is not True}
                if descriptor['acknowledged'] is False and descriptor.get('report_id') not in uncertain_ids:receive(descriptor,None)
            if any(row.get('ack_sent') is True and row.get('ack_confirmed') is not True
                    and row.get('ack_reconciled') is not True for row in result['reports']):
                raise ValueError('Original report ACK is uncertain; cache flags alone cannot authorize inverse or close')
            hello(True)
            if result.get('phase_persistence_failed'):
                raise ValueError('Durable phase failure forbids further native mutation')
            try:observe('expected_after',True)
            except Exception:observe('before',True)
            phase('inverse_intent')
            inverse=call('abortPlan')
            if (type(inverse) is not dict or inverse.get('sessionClosed') is not False
                    or type(inverse.get('physicalRecovery')) is not dict or inverse['physicalRecovery'].get('ok') is not True
                    or inverse['physicalRecovery'].get('restored') is not True):
                raise ValueError('Physical inverse was not acknowledged; no retry or close')
            receive(inverse['physicalRecovery']['report'],'before');observe('before',True)
            phase('recovery_close_intent')
            closed=call('abortPlan')
            if type(closed) is not dict or closed.get('planId')!=plan_id:raise ValueError('Physical recovery close is malformed')
            observe('before',False);phase('restoration_verified')
            result.update(rollback_confirmed=True,state_uncertain=False)
        except BaseException as recovery:
            _retain_resource_failure(adapter,result,parent,recovery)
            result['recovery_error']={'type':type(recovery).__name__,'message':str(recovery),'details':apply._exception_details(recovery)}
        if not isinstance(exc,Exception):raise
    finally:
        # Failed inverse/close can create a NEW native error report after the
        # recovery inventory was received. Persist it without ACK or any further
        # mutation, including when current project/model guards no longer pass.
        resource_blocked=_retain_resource_failure(adapter,result,parent)
        if result['state_uncertain'] and not resource_blocked:
            try:
                cached=adapter.call_bridge('inspectInstanceLimitReports',args,kind='read')
                result['final_cached_report_inventory']=deepcopy(cached)
                validate_instance_limit_inventory(cached,binding['operation_id'])
                durable={row['descriptor']['report_id'] for row in result['reports']
                    if row.get('durable_verified') is True}
                for descriptor in cached['reports']:
                    if type(descriptor) is not dict or type(descriptor.get('acknowledged')) is not bool:
                        raise ValueError('Final physical report descriptor is malformed')
                    if descriptor['acknowledged'] is False and descriptor.get('report_id') not in durable:
                        record_owner_trace(result['owner_trace_counts'],'diagnostic_receives')
                        receipt={};result['reports'].append(receipt)
                        receive_instance_limit_report(adapter,state,plan_id=plan_id,plan_hash=plan_hash,contract=contract,
                            descriptor=descriptor,session_key=key,guard=lambda:_location(state,execution,identity),
                            evidence=receipt,acknowledge=False,receipt_guard=receipt_guard,
                            publication_guard=publication_guard)
            except BaseException as error:
                _retain_resource_failure(adapter,result,parent,error)
                result['audit_errors'].append({'phase':'final_cached_reports','type':type(error).__name__,
                    'message':str(error),'details':apply._exception_details(error)})
        # Complete semantic diffs remain available even if every native guard is
        # now broken. Never omit them because recovery/report delivery failed.
        try:
            from batchweaponiser.fmod.fmod_metadata_semantics import compare_metadata_content
            saved,pending,dirs,saved_dirs=_layers(identity['project_file'])
            result['final_metadata']={'saved_diff':compare_metadata_content(before,saved),
                'pending_diff':compare_metadata_content({k:before[k] for k in pending if k in before},pending),
                'pending_directories':dirs,'saved_directories':saved_dirs}
        except BaseException as error:
            result['audit_errors'].append({'phase':'final_metadata','message':str(error),'details':apply._exception_details(error)})
            result.update(ok=False,rollback_confirmed=False,state_uncertain=True)
        try:ack_receipt_leases.close()
        except BaseException as error:
            result['audit_errors'].append({'phase':'ack_receipt_release','type':type(error).__name__,
                'message':str(error),'details':apply._exception_details(error)})
            result.update(ok=False,rollback_confirmed=False,state_uncertain=True)
    return result
