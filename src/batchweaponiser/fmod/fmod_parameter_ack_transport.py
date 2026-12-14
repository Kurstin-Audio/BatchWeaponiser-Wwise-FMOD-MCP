"""Private fixed parameter RPC and native state receipts, not public authority.

Dispatch/guard MUST be supplied by the original owning host. This does not mint
or consume Token/lease, inspect Metadata or connect to Studio. Tests use a fixed
Node model; no production admission follows from a successful model exchange.
"""
import hashlib
import json
from batchweaponiser.fmod.fmod_source_origin import fixed_parameter_resource
from pathlib import Path
import secrets

from batchweaponiser.fmod.fmod_parameter_definition_runtime import (
    prepare_parameter_definition_runtime,publish_parameter_definition_result,_publication_location,parameter_owned_recovery_source,
    read_parameter_definition_result)
from batchweaponiser.fmod.fmod_parameter_definition_delta import _clone
from batchweaponiser.fmod.fmod_complete_report import write_complete_report,read_complete_report
from batchweaponiser.fmod.fmod_source_sync_backup import _encode
from batchweaponiser.fmod.fmod_source_sync import _root
from batchweaponiser.fmod.fmod_event_reference_journal import _pinned_directory
from batchweaponiser.fmod.fmod_parameter_creation_permission import ParameterCreationPermissionGuard

MAX_RECORD=2*1024*1024
MAX_STATE=64*1024*1024
MAX_DIAGNOSTIC_BYTES=64*1024*1024
MAX_RECORDS=4096
MAX_RPC_BYTES=8*1024*1024
CHUNK=65536


def _source(name):
    raw=fixed_parameter_resource('fmod/fmod_bridge/'+name)
    return raw.decode('utf-8'),hashlib.sha256(raw).hexdigest()


def prepare_parameter_rpc(contract,*,owned_recovery=False):
    if type(owned_recovery) is not bool:raise ValueError('Exact fixed recovery selection required')
    prepared=prepare_parameter_definition_runtime(contract)
    rpc,rpc_hash=_source('parameter_definition_rpc.js');store,store_hash=_source('json_report_store.js')
    opening=dict(session_key=secrets.token_hex(32),contract_sha256=prepared['contract']['contract_sha256'],
        reader_sha256=prepared['reader_sha256'],runtime_sha256=prepared['runtime_sha256'],
        rpc_sha256=rpc_hash,report_store_sha256=store_hash)
    extra={}
    if owned_recovery:
        reader,reader_hash=_source('parameter_object_read.js');recovery,recovery_hash=parameter_owned_recovery_source()
        opening.update(state_reader_sha256=reader_hash,recovery_sha256=recovery_hash)
        extra.update(state_reader_source=reader,recovery_source=recovery)
    return dict(prepared=prepared,opening=opening,rpc_source=rpc,report_store_source=store,**extra,
        authoring_authorized=False,native_qualified=False)


def _parse(raw):
    def pairs(rows):
        value={}
        for key,item in rows:
            if key in value:raise ValueError('Duplicate parameter RPC field')
            value[key]=item
        return value
    return _clone(json.loads(raw.decode('utf-8'),object_pairs_hook=pairs))


class ParameterAckTransport:
    def __init__(self,contract,opening,directory,*,dispatch,guard,permission=None,recovery_scope_guard=None):
        if not callable(dispatch) or not callable(guard):raise ValueError('Original fixed dispatch and guard required')
        candidate=prepare_parameter_rpc(contract,owned_recovery=type(opening) is dict and 'recovery_sha256' in opening)
        expected=candidate['opening'];opening=_clone(opening)
        if (type(opening) is not dict or set(opening)!=set(expected) or type(opening['session_key']) is not str
                or len(opening['session_key'])!=64 or any(c not in '0123456789abcdef' for c in opening['session_key'])
                or any(opening[key]!=expected[key] for key in expected if key!='session_key')):
            raise ValueError('Exact original parameter RPC source/session opening required')
        self.prepared=candidate['prepared'];self.opening=opening;self.dispatch=dispatch;self.guard=guard
        if permission is not None and (type(permission) is not ParameterCreationPermissionGuard
                or _encode(permission.execution['parameter_creation_execution']['contract'])!=_encode(self.prepared['contract'])
                or _root(str(directory))!=permission.directory):
            raise ValueError('Exact original parameter permission/contract/plan directory required')
        self.permission=permission
        enabled='recovery_sha256' in opening
        if (enabled and (permission is None or permission.execution['parameter_creation_execution'].get('owned_recovery') is not True
                or not callable(recovery_scope_guard)) or not enabled and recovery_scope_guard is not None):
            raise ValueError('Recovery requires its original preview-bound Token and independent host scope guard')
        self.recovery_scope_guard=recovery_scope_guard;self._recovery_binding=(enabled,recovery_scope_guard)
        self._binding=(dispatch,guard,_encode(opening),_encode(self.prepared['contract']),permission,self._recovery_binding)
        self.recovery_attempted=False;self.recovery_records=[];self.recovery_result=None;self.recovery_receipt=None
        self.recovery_pending_record=None;self.recovery_failure=None;self.recovery_failure_receipt=None
        self.recovery_diagnostic_chunks=[];self.recovery_diagnostic_bytes=bytearray();self.recovery_diagnostic_manifest=None
        self.recovery_result_wire_hex=None
        self._recovery_scope_busy=False
        self.recovery_writes_may_have_applied=False
        self.failed=False;self.writes_may_have_applied=False;self.exchanges=[];self.records=[]
        self.raw_errors=[]
        self.received_bytes=0;self.persisted_bytes=0;self.result=None;self.result_receipt=None
        self.failure_result=None;self.diagnostic_error=None
        self.retained_result_manifest=None;self.diagnostic_complete=False
        self.diagnostic_chunks=[];self.diagnostic_bytes=bytearray()
        self.failure_receipt=None;self.persistence_error=None
        self.history_reconciliation=None;self.history_reconciliation_error=None
        self.executed=False
        parent=_root(str(directory));project=_publication_location(parent/'initialization.json',self.prepared)
        self.initialization=dict(schema=1,opening=_clone(opening),contract=_clone(self.prepared['contract']))
        initial_bytes=len(_encode(self.initialization))
        if initial_bytes>MAX_STATE:raise ValueError('Parameter initialization exceeds explicit state budget')
        with _pinned_directory(project),_pinned_directory(parent):
            if permission is not None:permission.check_persisted()
            if guard() is not True:raise ValueError('Original parameter host permission required')
            self.directory=parent/('parameter-rpc-'+secrets.token_hex(16));self.directory.mkdir(exist_ok=False)
            self.initial_receipt=write_complete_report(self.directory/'initialization.json',self.initialization)
            self.persisted_bytes=initial_bytes

    def _guard(self):
        dispatch,guard,opening,contract,permission,recovery_binding=self._binding
        if (self.failed or self.dispatch is not dispatch or self.guard is not guard
                or self.permission is not permission
                or self._recovery_binding is not recovery_binding
                or _encode(self.opening)!=opening or _encode(self.prepared['contract'])!=contract):
            raise ValueError('Original parameter transport binding changed or failed')
        if permission is not None:permission.check_persisted()
        if guard() is not True:raise ValueError('Original parameter host authority refused')
        enabled,scope=self._recovery_binding
        if self.recovery_scope_guard is not scope:raise ValueError('Original recovery scope guard changed')
        current=prepare_parameter_rpc(self.prepared['contract'],owned_recovery=enabled)['opening']
        if set(current)!=set(self.opening) or any(current[key]!=self.opening[key] for key in current if key!='session_key'):
            raise ValueError('Original parameter RPC sources changed')
        if read_complete_report(self.initial_receipt)!=_encode(self.initialization):
            raise ValueError('Original parameter initialization bytes changed')
        if (self.failed or self.dispatch is not dispatch or self.guard is not guard or _encode(self.opening)!=opening
                or self.permission is not permission or _encode(self.prepared['contract'])!=contract
                or self._recovery_binding is not recovery_binding or self.recovery_scope_guard is not recovery_binding[1]):
            raise ValueError('Original parameter host changed during guard')
        if permission is not None:permission.check_persisted()

    def _call(self,stage,args=None,*,before_send=None):
        exchange=dict(stage=stage,payload=None,reply=None);self.exchanges.append(exchange)
        try:
            self._guard()
            ordinary=('prepare','next_record','read_record','acknowledge','write_prepared','finish','read_result')
            recovery=('recovery_open','recovery_prepare','recovery_next_record','recovery_read_record',
                'recovery_acknowledge','recovery_delete_prepared','recovery_finish','recovery_read_result')
            recovering=stage in recovery
            if stage not in ordinary and not (self._recovery_binding[0] and recovering):
                raise ValueError('Unknown fixed parameter transport stage')
            if recovering:self._recovery_checkpoint(stage)
            if before_send is not None:before_send()
            self._guard()
            payload={**_clone(self.opening),**_clone(args or {})}
            if recovering and stage!='recovery_read_result':
                if 'creation_proofs' in payload:raise ValueError('Original creation proofs cannot be supplied by callers')
                payload['creation_proofs']=[_clone(row['proof']) for row in self.records]
            exchange['payload']=payload
            if len(_encode(payload))>MAX_RPC_BYTES:raise ValueError('Parameter RPC exceeds explicit bounded request size')
            full_source_boundary=stage in ('write_prepared','finish','recovery_delete_prepared','recovery_finish') and self.permission is not None
            if full_source_boundary:self.permission()
            if stage in ('write_prepared','recovery_delete_prepared'):self.writes_may_have_applied=True
            if stage=='recovery_delete_prepared':self.recovery_writes_may_have_applied=True
            reply=self.dispatch(stage,payload);exchange['reply']=reply
            if full_source_boundary:self.permission()
            self._guard()
            if recovering:self._recovery_checkpoint(stage)
            return _clone(reply)
        except BaseException as error:
            self.failed=True;self.raw_errors.append(error)
            exchange['error']=dict(type=type(error).__name__,message=str(error))
            exchange['raw_error_reply']=getattr(error,'raw_reply',None)
            error.parameter_ack_transport=self
            raise

    def _recovery_checkpoint(self,stage):
        enabled,scope=self._recovery_binding
        if (not enabled or self.recovery_scope_guard is not scope or self.result is None
                or self.result.get('ok') is not True or self.result_receipt is None):
            raise ValueError('Original successful creation and preview-bound recovery scope required')
        restored=read_parameter_definition_result(self.result_receipt,self.prepared['contract'])
        if _encode(restored['result'])!=_encode(self.result):raise ValueError('Original creation result changed before recovery')
        self._verify_all()
        for row in self.recovery_records:self._verify(row)
        self.permission()
        if self._recovery_scope_busy:
            self.failed=True;raise ValueError('Original recovery scope cannot reenter its transport')
        self._recovery_scope_busy=True
        try:
            if scope(stage) is not True:raise ValueError('Original independent recovery consumer/Metadata scope refused')
        finally:self._recovery_scope_busy=False
        self._guard();self.permission()
        self._verify_all()
        for row in self.recovery_records:self._verify(row)

    def _drain_recovery(self):
        while True:
            pending=self._call('recovery_next_record')
            if pending is None:return
            if (type(pending) is not dict or set(pending)!={'sequence','manifest'} or type(pending['sequence']) is not int
                    or pending['sequence']!=len(self.recovery_records) or len(self.records)+len(self.recovery_records)>=MAX_RECORDS):
                raise ValueError('One exact next bounded recovery journal sequence required')
            raw=self._read(pending['manifest'],'recovery_read_record',limit=MAX_RECORD)
            self.recovery_pending_record=dict(raw_hex=raw.hex(),manifest=_clone(pending['manifest']))
            row=_parse(raw)
            if (type(row) is not dict or set(row)!={'sequence','phase','kind','data'}
                    or type(row['sequence']) is not int or row['sequence']!=pending['sequence']
                    or type(row['phase']) is not str or not row['phase'] or type(row['data']) is not dict
                    or row['kind'] not in ('before_delete','delete_entered','delete_returned','delete_readback',
                        'expected_readback','state_restored','unexpected_state','expected_state','incomplete_state','failure')):
                raise ValueError('Complete original recovery journal row required')
            envelope=dict(schema=1,domain='owned_parameter_recovery_v1',opening=_clone(self.opening),
                sequence=row['sequence'],record_sha256=pending['manifest']['sha256'],record_json=raw.decode('utf-8'))
            size=len(_encode(envelope))
            if self.received_bytes+len(raw)>MAX_STATE or self.persisted_bytes+size>MAX_STATE:
                raise ValueError('Recovery exceeds original combined complete state budget')
            receipt=write_complete_report(self.directory/f'recovery-record-{row["sequence"]:04d}.json',envelope)
            proof=dict(sequence=row['sequence'],record_sha256=pending['manifest']['sha256'],receipt=receipt)
            record=dict(proof=proof,envelope=envelope);self.recovery_records.append(record)
            self.received_bytes+=len(raw);self.persisted_bytes+=size
            self._call('recovery_acknowledge',dict(proof=proof),before_send=lambda:self._verify(record))
            self.recovery_pending_record=None

    def recover_owned_pair(self):
        """Original successful session only; not a public rollback authorizer.

        The independent scope callback is mandatory, fixed at construction and
        must supply fresh full consumers/Metadata fences. This transport never
        invents that proof, retries failed creation, or releases the Apply lease.
        """
        if not self._recovery_binding[0]:raise ValueError('Original preview did not enable owned recovery')
        if self.recovery_attempted:raise ValueError('Original owned recovery is single use; replay forbidden')
        self.recovery_attempted=True
        try:
            self._guard();self._recovery_checkpoint('recovery_open')
            self._call('recovery_open')
            for _ in range(4):
                prepared=self._call('recovery_prepare',dict(proofs=[_clone(row['proof']) for row in self.recovery_records]))
                self._drain_recovery()
                proofs=[_clone(row['proof']) for row in self.recovery_records]
                if prepared.get('state')=='final_pending':
                    finished=self._call('recovery_finish',dict(proofs=proofs))
                    raw=self._read(finished['manifest'],'recovery_read_result',limit=MAX_DIAGNOSTIC_BYTES)
                    self.recovery_result_wire_hex=raw.hex()
                    self.recovery_result=_parse(raw)
                    self._validate_recovery_result()
                    self.recovery_receipt=write_complete_report(self.directory/'recovery-result.json',self.recovery_result)
                    self._recovery_checkpoint('recovery_complete')
                    if read_complete_report(self.recovery_receipt)!=_encode(self.recovery_result):raise ValueError('Complete recovery result readback differs')
                    return dict(result=self.recovery_result,receipt=self.recovery_receipt,authoring_authorized=False,
                        native_qualified=False,release_authorized=False)
                if prepared.get('state')!='prepared':raise ValueError('Exact original prepared recovery stage required')
                self._call('recovery_delete_prepared',dict(proofs=proofs));self._drain_recovery()
            raise ValueError('Recovery exceeded fixed original pair stage count')
        except BaseException as error:
            self.failed=True;self.raw_errors.append(error);error.parameter_ack_transport=self
            diagnostic=None;diagnostic_error=None
            try:
                dispatch=self._binding[0]
                dispatch('recovery_abort',{**_clone(self.opening),**dict(reason='Original Python recovery host stopped')})
                manifest=dispatch('recovery_result_manifest',_clone(self.opening))
                self.recovery_diagnostic_manifest=_clone(manifest)
                # Diagnostic DATA uses the same bounded fixed chunk reader,
                # without consulting a revoked live permission or SDK object.
                diagnostic=self._recovery_diagnostic(dispatch,manifest)
            except BaseException as failure:diagnostic_error=dict(type=type(failure).__name__,message=str(failure))
            self.recovery_failure=dict(schema=1,opening=_clone(self.opening),phase='owned_recovery',
                error=dict(type=type(error).__name__,message=str(error)),exchanges=self.exchanges,
                creation_receipt=self.result_receipt,recovery_result=self.recovery_result,diagnostic=diagnostic,
                diagnostic_error=diagnostic_error,pending_record=self.recovery_pending_record,
                diagnostic_manifest=self.recovery_diagnostic_manifest,diagnostic_chunks=self.recovery_diagnostic_chunks,
                diagnostic_received_hex=bytes(self.recovery_diagnostic_bytes).hex(),result_wire_hex=self.recovery_result_wire_hex,
                recovery_proofs=[_clone(row['proof']) for row in self.recovery_records],
                writes_may_have_applied=self.writes_may_have_applied,state_uncertain=True,
                recovery_writes_may_have_applied=self.recovery_writes_may_have_applied,
                authoring_authorized=False,native_qualified=False,release_authorized=False)
            try:self.recovery_failure_receipt=write_complete_report(self.directory/'recovery-failure.json',self.recovery_failure,_bounded_readback=True)
            except BaseException as failure:self.persistence_error=failure
            raise

    def _validate_recovery_result(self):
        value=self.recovery_result
        flags=('ok','writes_may_have_applied','state_uncertain','sealed_parameter_state_restored','metadata_restored',
            'complete_physical_sdk_closure','rollback_authorized','authoring_authorized','native_qualified','release_authorized')
        if (type(value) is not dict or set(value)!=set(flags)|{'phase','error','journal','acknowledged','confirmed_deleted'}
                or any(type(value[name]) is not bool for name in flags) or value['ok'] is not True
                or value['writes_may_have_applied'] is not True or value['sealed_parameter_state_restored'] is not True
                or any(value[name] for name in flags[2:] if name!='sealed_parameter_state_restored')
                or value['phase']!='recovery_final' or value['error'] is not None
                or type(value['acknowledged']) is not int or value['acknowledged']!=len(self.recovery_records)
                or not self.recovery_records or self.recovery_pending_record is not None
                or _encode(value['journal'])!=_encode([json.loads(row['envelope']['record_json']) for row in self.recovery_records])
                or value['journal'][-1]['kind']!='state_restored'):
            raise ValueError('Complete original recovery result/ACKs required; broader qualification refused')
        # These GUIDs only check the received result. Actual deletion ownership
        # stays exclusively in the original JS session's raw references.
        ids=[row['id'] for row in self.result['created']]
        if (type(value['confirmed_deleted']) is not list or len(value['confirmed_deleted'])!=2
                or any(type(key) is not str for key in value['confirmed_deleted'])
                or sorted(value['confirmed_deleted'])!=sorted(ids)):
            raise ValueError('Recovery result differs from the original created pair')

    def _recovery_diagnostic(self,dispatch,manifest):
        # Keep received chunks even on malformed/partial data. The regular
        # result validator is deliberately not called on diagnostic evidence.
        if (type(manifest) is not dict or set(manifest)!={'bytes','sha256','chunk_bytes'}
                or type(manifest['bytes']) is not int or not 0<manifest['bytes']<=MAX_DIAGNOSTIC_BYTES
                or type(manifest['sha256']) is not str or len(manifest['sha256'])!=64
                or any(c not in '0123456789abcdef' for c in manifest['sha256']) or manifest['chunk_bytes']!=CHUNK):
            raise ValueError('Retained recovery result exceeds original diagnostic budget')
        data=bytearray();chunks=[];self.recovery_diagnostic_chunks=chunks;self.recovery_diagnostic_bytes=data
        for offset in range(0,manifest['bytes'],CHUNK):
            row=dispatch('recovery_read_result',{**_clone(self.opening),**dict(sha256=manifest['sha256'],offset=offset)});chunks.append(row)
            if (type(row) is not dict or set(row)!={'offset','hex','bytes','sha256'} or type(row['offset']) is not int
                    or row['offset']!=offset or row['bytes']!=manifest['bytes'] or row['sha256']!=manifest['sha256']
                    or type(row['hex']) is not str or len(row['hex'])!=min(CHUNK,manifest['bytes']-offset)*2
                    or any(c not in '0123456789abcdef' for c in row['hex'])):raise ValueError('Retained recovery chunk differs')
            data.extend(bytes.fromhex(row['hex']))
        if hashlib.sha256(data).hexdigest()!=manifest['sha256']:raise ValueError('Retained recovery digest differs')
        return _parse(bytes(data))

    def _read(self,manifest,stage,*,limit):
        if (type(manifest) is not dict or set(manifest)!={'bytes','sha256','chunk_bytes'}
                or type(manifest['bytes']) is not int or not 0<manifest['bytes']<=limit
                or type(manifest['sha256']) is not str or len(manifest['sha256'])!=64
                or any(c not in '0123456789abcdef' for c in manifest['sha256']) or manifest['chunk_bytes']!=CHUNK):
            raise ValueError('Complete bounded parameter RPC manifest required')
        raw=bytearray()
        for offset in range(0,manifest['bytes'],CHUNK):
            row=self._call(stage,dict(sha256=manifest['sha256'],offset=offset))
            count=min(CHUNK,manifest['bytes']-offset)
            if (type(row) is not dict or set(row)!={'offset','hex','bytes','sha256'}
                    or type(row['offset']) is not int or row['offset']!=offset or row['bytes']!=manifest['bytes']
                    or row['sha256']!=manifest['sha256'] or type(row['hex']) is not str or len(row['hex'])!=count*2
                    or any(c not in '0123456789abcdef' for c in row['hex'])):
                raise ValueError('Complete original parameter RPC chunk required')
            raw.extend(bytes.fromhex(row['hex']))
        if len(raw)!=manifest['bytes'] or hashlib.sha256(raw).hexdigest()!=manifest['sha256']:
            raise ValueError('Full parameter RPC bytes/digest differ')
        return bytes(raw)

    def _verify(self,record):
        if read_complete_report(record['proof']['receipt'])!=_encode(record['envelope']):
            raise ValueError('Original complete parameter record readback differs')

    def _verify_all(self):
        for record in self.records:self._verify(record)

    def _drain(self):
        while True:
            pending=self._call('next_record')
            if pending is None:return
            if (type(pending) is not dict or set(pending)!={'sequence','manifest'}
                    or type(pending['sequence']) is not int or pending['sequence']!=len(self.records)
                    or len(self.records)>=MAX_RECORDS):
                raise ValueError('One exact next parameter journal sequence required')
            raw=self._read(pending['manifest'],'read_record',limit=MAX_RECORD);row=_parse(raw)
            if (type(row) is not dict or set(row)!={'sequence','phase','kind','data'}
                    or type(row['sequence']) is not int or row['sequence']!=pending['sequence']):
                raise ValueError('Complete original parameter journal row required')
            envelope=dict(schema=1,opening=_clone(self.opening),sequence=pending['sequence'],
                record_sha256=pending['manifest']['sha256'],record_json=raw.decode('utf-8'))
            size=len(_encode(envelope))
            if self.received_bytes+len(raw)>MAX_STATE or self.persisted_bytes+size>MAX_STATE:
                raise ValueError('Parameter journal exceeds explicit complete state budget')
            path=self.directory/f'record-{pending["sequence"]:04d}.json'
            receipt=write_complete_report(path,envelope)
            proof=dict(sequence=pending['sequence'],record_sha256=pending['manifest']['sha256'],receipt=receipt)
            record=dict(proof=proof,envelope=envelope);self.records.append(record)
            self.received_bytes+=len(raw);self.persisted_bytes+=size
            self._call('acknowledge',dict(proof=proof),before_send=lambda:self._verify(record))

    def execute(self):
        if self.executed is not False:raise ValueError('Parameter transport is single use; replay forbidden')
        self.executed=True
        try:
            self._call('prepare');self._drain()
            for _ in range(16):
                prepared=self._call('prepare');self._drain()
                proofs=[_clone(record['proof']) for record in self.records]
                if prepared.get('state')=='final_pending':
                    finished=self._call('finish',dict(proofs=proofs),before_send=self._verify_all)
                    self.result=_parse(self._read(finished['manifest'],'read_result',limit=MAX_DIAGNOSTIC_BYTES))
                    publication=publish_parameter_definition_result(self.directory/'result.json',self.prepared['contract'],self.result)
                    self.result_receipt=publication['receipt']
                    return dict(result=self.result,receipt=self.result_receipt,record_count=len(self.records),
                        authoring_authorized=False,native_qualified=False,release_authorized=False)
                if prepared.get('state')!='prepared':raise ValueError('Exact prepared parameter write stage required')
                self._call('write_prepared',dict(proofs=proofs),before_send=self._verify_all);self._drain()
            raise ValueError('Parameter RPC exceeded fixed stage count')
        except BaseException as error:
            self.failed=True;error.parameter_ack_transport=self
            # Diagnostic commands access retained DATA only, not the Studio or
            # a live SDK/session guard. Never retry a write or invent a close.
            try:
                self.dispatch('abort',{**_clone(self.opening),**dict(reason='Python host stopped after a validation or transport failure')})
                manifest=self.dispatch('result_manifest',_clone(self.opening))
                self.retained_result_manifest=_clone(manifest)
                data=self.diagnostic_bytes
                if (type(manifest) is not dict or set(manifest)!={'bytes','sha256','chunk_bytes'}
                        or type(manifest['bytes']) is not int or not 0<manifest['bytes']<=MAX_DIAGNOSTIC_BYTES
                        or type(manifest['sha256']) is not str or len(manifest['sha256'])!=64
                        or any(c not in '0123456789abcdef' for c in manifest['sha256']) or manifest['chunk_bytes']!=CHUNK):
                    raise ValueError('Retained parameter diagnostic is invalid or exceeds its unchanged receive budget')
                for offset in range(0,manifest['bytes'],CHUNK):
                    part=self.dispatch('read_result',{**_clone(self.opening),**dict(sha256=manifest['sha256'],offset=offset)})
                    self.diagnostic_chunks.append(part)
                    if (type(part) is not dict or set(part)!={'offset','hex','bytes','sha256'}
                            or type(part['offset']) is not int or part['offset']!=offset or part['sha256']!=manifest['sha256']
                            or part['bytes']!=manifest['bytes'] or type(part['hex']) is not str
                            or len(part['hex'])!=min(CHUNK,manifest['bytes']-offset)*2
                            or any(c not in '0123456789abcdef' for c in part['hex'])):
                        raise ValueError('Retained parameter diagnostic chunk changed or incomplete')
                    data.extend(bytes.fromhex(part['hex']))
                if hashlib.sha256(data).hexdigest()!=manifest['sha256']:raise ValueError('Retained diagnostic digest differs')
                self.failure_result=_parse(bytes(data))
                self.diagnostic_complete=True
            except BaseException as diagnostic_error:self.diagnostic_error=diagnostic_error
            # Pure recovery diagnostics from the original retained anchors.
            # This does not invoke the failed permission, retry an SDK call,
            # authorize deletion or turn a missing return into "not written".
            try:
                from batchweaponiser.fmod.fmod_parameter_creation_reconciliation import read_parameter_creation_history
                self.history_reconciliation=read_parameter_creation_history(
                    self.prepared['contract'],self.opening,self.initial_receipt,
                    [record['proof'] for record in self.records])
            except BaseException as reconciliation_error:
                self.history_reconciliation_error=reconciliation_error
            try:
                failure=dict(schema=1,opening=_clone(self.opening),initialization=self.initialization,
                    initialization_receipt=self.initial_receipt,
                    record_proofs=[_clone(record['proof']) for record in self.records],exchanges=self.exchanges,
                    result=self.failure_result,error=dict(type=type(error).__name__,message=str(error)),
                    retained_result_manifest=self.retained_result_manifest,diagnostic_complete=self.diagnostic_complete,
                    diagnostic_chunks=self.diagnostic_chunks,diagnostic_received_bytes=len(self.diagnostic_bytes),
                    diagnostic_error=None if self.diagnostic_error is None else dict(
                        type=type(self.diagnostic_error).__name__,message=str(self.diagnostic_error)),
                    history_reconciliation=self.history_reconciliation,
                    history_reconciliation_error=None if self.history_reconciliation_error is None else dict(
                        type=type(self.history_reconciliation_error).__name__,message=str(self.history_reconciliation_error),
                        details=getattr(self.history_reconciliation_error,'details',None)),
                    writes_may_have_applied=self.writes_may_have_applied,
                    state_uncertain=self.writes_may_have_applied or not self.diagnostic_complete,
                    authoring_authorized=False,native_qualified=False,release_authorized=False)
                self.failure_receipt=write_complete_report(self.directory/'failure.json',failure,_bounded_readback=True)
            except BaseException as persistence_error:self.persistence_error=persistence_error
            raise
