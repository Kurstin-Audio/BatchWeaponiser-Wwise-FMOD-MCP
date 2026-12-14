"""Fixed private receive contract. No changes to generic TCP or public writes."""
from copy import deepcopy
from contextlib import contextmanager
from pathlib import Path
from batchweaponiser.fmod.fmod_core import FmodStudioTcp,FmodProtocolError,BRIDGE_GLOBAL,MAX_REPLY_BYTES,retain_failure_details
from batchweaponiser.fmod.fmod_json_report import MAX_BYTES
from batchweaponiser.fmod.fmod_source_sync_backup import _encode

SMALL_RPC_BYTES=1024*1024
FULL_RPC_BYTES=MAX_REPLY_BYTES
TOTAL_RECEIVE_BYTES=MAX_BYTES
RECV_BYTES=65536
SETTLE_SAMPLE_LIMIT=31  # Private ceiling: initial sample plus3s/0.1s polling.
RPC_DISPATCH_LIMIT=65536  # New private count fence; existing byte limits unchanged.
SMALL_FUNCTIONS=('beginPlan','setEventMaxVoices','endPlan','abortPlan','hello',
    'readInstanceLimitReport','ackInstanceLimitReport','inspectInstanceLimitReports')


def instance_limit_resource_contract():
    return dict(schema=1,small_rpc_bytes=SMALL_RPC_BYTES,full_read_rpc_bytes=FULL_RPC_BYTES,
        total_receive_bytes=TOTAL_RECEIVE_BYTES,recv_chunk_bytes=RECV_BYTES,settle_sample_limit=SETTLE_SAMPLE_LIMIT,
        small_functions=list(SMALL_FUNCTIONS),
        rpc_dispatch_limit=RPC_DISPATCH_LIMIT,
        exhausted_receive_budget_refuses_dispatch=True,
        overflow_received_bytes_retained=True,overflow_response_complete=False,
        ordinary_evaluation_failure_retained=True,
        failure_detail_snapshot_fail_closed=True,
        sticky_breach_forbids_sdk=True,transport_replays=False,
        transport_reconnects=False,
        original_socket_identity_required=True,
        generic_tcp_changed=False,persistence_requires_verified_receipt=True,
        token_integration_qualified=False,native_qualified=False,public_execution_qualified=False)


def require_instance_limit_resource_contract(value):
    """Exact private constant, including types; not a caller-configurable limit."""
    from batchweaponiser.fmod.fmod_source_sync_backup import _encode
    expected=instance_limit_resource_contract()
    if type(value) is not dict or _encode(value)!=_encode(expected):
        raise ValueError('Private instance-limit resource contract changed or is missing')
    return expected


def controlled_instance_limit_rpc_budget():
    """Fixed source call ceiling only, never live evidence or byte admission.

    Identity<=15: ordinary11 plus optional fixed runtime fallback's four
    independent calls (two identity and two descriptor observations).
    Physical<=5: before info, two payload reads and two after-info probes.
    Preparation<=60: three identities, two physical reads, two hello, dirty.
    """
    from batchweaponiser.fmod.fmod_instance_limit_owner_trace import owner_trace_limits
    from batchweaponiser.fmod.fmod_json_report import MAX_BYTES as report_units,CHUNK_BYTES
    counts=owner_trace_limits();identity=15;dirty=3;physical=5
    per_observe=2*(identity+1)+2*physical+SETTLE_SAMPLE_LIMIT*(identity+dirty)
    preparation=4*(3*identity+2*physical+2+dirty)
    chunks=(report_units+CHUNK_BYTES-2)//(CHUNK_BYTES-1)
    reports=counts['receives']*chunks
    catalog=2+2*counts['ack_receives']
    total=preparation+counts['observes']*per_observe+reports+counts['direct_calls']+counts['ack_receives']+catalog
    return dict(identity_rpc_limit=identity,dirty_rpc_limit=dirty,physical_rpc_limit=physical,
        preparation_pass_limit=4,preparation_rpc_bound=preparation,
        observe_rpc_bound=per_observe,observe_limit=counts['observes'],
        report_chunk_rpc_bound=chunks,report_receiver_limit=counts['receives'],
        direct_rpc_limit=counts['direct_calls'],ack_rpc_limit=counts['ack_receives'],catalog_rpc_limit=catalog,
        controlled_rpc_bound=total,rpc_dispatch_limit=RPC_DISPATCH_LIMIT,
        controlled_cycle_fits=total<=RPC_DISPATCH_LIMIT,unknown_byte_and_failure_bodies_bounded=False,
        whole_storage_qualified=False,native_qualified=False,public_execution_qualified=False)


def prepare_bounded_instance_limit_adapter(adapter,execution):
    """Explicit trusted native composition; no connect, discovery or authoring.

    Does not qualify receive/storage admission or permit public execution.
    Modeled/unknown adapters have no native fallback through this factory.
    """
    from batchweaponiser.fmod.fmod_adapter import FmodBackendAdapter
    if type(adapter) is not FmodBackendAdapter or type(adapter.client) is not FmodStudioTcp:
        raise ValueError('Exact native adapter and TCP client required for bounded composition')
    require_instance_limit_resource_contract(execution.get('instance_limit_execution',{}).get('resource_contract'))
    if not adapter.client.connected:
        raise FmodProtocolError('Original connected native socket required; factory never reconnects')
    return FmodBackendAdapter(client=BoundedInstanceLimitClient(adapter.client))


class InstanceLimitResourceExceeded(FmodProtocolError):
    """Received prefix is complete as evidence, NOT a complete SDK response."""


def persist_instance_limit_receive_failure(error, path):
    """Exclusive complete evidence publication, not ACK/recovery authority.

    The fixed owner must provide its disjoint, allocated and leased plan path.
    Ancestors are pinned using the existing Windows-only native implementation.
    Disk failure cannot make unread SDK bytes available or imply rollback.
    """
    if type(error) is not InstanceLimitResourceExceeded:
        raise ValueError('Original private resource failure required')
    details=deepcopy(getattr(error,'details',{}))
    resource=details.get('instance_limit_resource',{})
    if (resource.get('response_complete') is not False
            or resource.get('state_uncertain') is not True
            or 'received_hex' not in resource):
        raise ValueError('Primary received-byte failure required, not a sticky follow-up')
    path=Path(path)
    if not path.is_absolute():raise ValueError('Absolute allocated owner report path required')
    from batchweaponiser.fmod.fmod_event_reference_journal import _pinned_directory
    from batchweaponiser.fmod.fmod_source_sync import _root
    from batchweaponiser.fmod.fmod_complete_report import write_complete_report
    try:
        with _pinned_directory(_root(str(path.parent))):
            return write_complete_report(path,dict(schema=1,kind='instance_limit_receive_failure',
                response_complete=False,state_uncertain=True,sdk_dispatch_forbidden=True,
                type=type(error).__name__,message=str(error),details=details,
                native_qualified=False,public_execution_qualified=False))
    except BaseException as failure:
        # Primary bytes stay in memory even if no final durable receipt exists.
        retain_failure_details(error,resource_publication_failure=dict(path=str(path),
            type=type(failure).__name__,message=str(failure),durable_verified=False,
            state_uncertain=True,sdk_dispatch_forbidden=True))
        raise


class _ReceiveSocket:
    def __init__(self,original,owner,limit,pending):
        self.original=original;self.owner=owner;self.limit=limit
        self.initial_pending=bytes(pending);self.received=bytearray()
    def __getattr__(self,name):return getattr(self.original,name)
    def _verify(self):
        self.owner._require_open_contract(received=self)
        size=len(self.initial_pending)+len(self.received)
        if size>self.limit or self.owner.received_bytes>self.owner._contract['total_receive_bytes']:
            error=InstanceLimitResourceExceeded('Private physical SDK receive contract exceeded; response is incomplete')
            retain_failure_details(error,instance_limit_resource=dict(contract=deepcopy(self.owner._contract),
                response_complete=False,state_uncertain=True,rpc_limit=self.limit,rpc_received_bytes=size,
                total_received_bytes=self.owner.received_bytes,initial_unattributed_hex=self.initial_pending.hex(),
                received_hex=bytes(self.received).hex(),sdk_dispatch_forbidden=True))
            self.owner.breach=error
            raise error
    def recv(self,size):
        # Store entire delivered bytes BEFORE refusing; never return a trimmed
        # record or invent a terminator. Per-call overshoot <=one recv chunk.
        chunk=self.original.recv(min(size,self.owner._contract['recv_chunk_bytes']))
        self.received.extend(chunk);self.owner.received_bytes+=len(chunk)
        self._verify()
        return chunk


class BoundedInstanceLimitClient:
    """Internal fixed owner only. No arbitrary/public configurable thresholds.

    Connection/banner setup stays with the existing client. RPCs require its
    already-connected socket. No reconnect/replay occurs inside a bounded RPC.
    Only explicit connection/evaluation/OS-witness APIs are exposed. No generic
    delegation can bypass the sticky fence through _evaluate_once or _open.
    State/Token/Metadata/SDK-model authority and durable spooling are separate.
    """
    def __init__(self,original):
        if type(original) is not FmodStudioTcp:
            raise ValueError('Private native receive contract requires the exact trusted TCP implementation')
        self.original=original;self.received_bytes=0;self.breach=None;self.dispatch_attempts=0
        self._original_socket=original._sock
        self._contract=deepcopy(instance_limit_resource_contract())
        self._contract_json=_encode(self._contract)
    def _require_open_contract(self,*,received=None):
        if self.breach is not None:
            error=InstanceLimitResourceExceeded('Private receive contract already breached; SDK calls are forbidden')
            retain_failure_details(error,instance_limit_resource=dict(contract=deepcopy(self._contract),
                response_complete=False,state_uncertain=True,total_received_bytes=self.received_bytes,
                sdk_dispatch_forbidden=True,primary_breach_retained=True))
            raise error
        try:
            observed=instance_limit_resource_contract()
            matches=_encode(observed)==self._contract_json and _encode(self._contract)==self._contract_json
        except Exception as invalid:
            observed=dict(unreadable=True,type=type(invalid).__name__,message=str(invalid))
            matches=False
        if not matches:
            error=InstanceLimitResourceExceeded('Private runtime resource binding changed; all SDK calls are forbidden')
            retain_failure_details(error,instance_limit_resource=dict(contract=deepcopy(self._contract),
                bound_contract_json=self._contract_json.decode('ascii'),observed_contract=deepcopy(observed),
                response_complete=False,state_uncertain=True,total_received_bytes=self.received_bytes,
                stage='receive' if received is not None else 'before_dispatch',
                initial_unattributed_hex=(received.initial_pending if received is not None else bytes(self.original._pending)).hex(),
                received_hex=bytes(received.received).hex() if received is not None else '',
                sdk_dispatch_forbidden=True))
            self.breach=error
            raise error
    def _require_original_socket(self,stage):
        # Caller holds the original RLock through guard and delegation. A new
        # socket on the same TCP object is NOT the original bounded connection.
        if self.original._sock is not None and self.original._sock is self._original_socket:
            return
        reason='original_connection_missing' if self.original._sock is None else 'original_connection_replaced'
        error=InstanceLimitResourceExceeded('Original private SDK socket lost or replaced; connection adoption is forbidden')
        retain_failure_details(error,instance_limit_resource=dict(contract=deepcopy(self._contract),
            reason=reason,stage=stage,response_complete=False,state_uncertain=True,
            dispatch_attempts=self.dispatch_attempts,total_received_bytes=self.received_bytes,
            initial_unattributed_hex=bytes(self.original._pending).hex(),received_hex='',sdk_dispatch_forbidden=True))
        self.breach=error;raise error
    @property
    def connected(self):return self.original.connected
    @property
    def banner(self):return self.original.banner
    @property
    def peer(self):return self.original.peer
    def close(self):return self.original.close()  # Socket disposal, NOT Studio session close.
    def capture_native_process_witness(self,*,expected_image_path):
        with self.original._lock:
            self._require_open_contract();self._require_original_socket('before_capture_witness')
            result=self.original.capture_native_process_witness(expected_image_path=expected_image_path)
            self._require_original_socket('after_capture_witness')
            return result
    def require_native_process_witness(self,witness):
        with self.original._lock:
            self._require_open_contract();self._require_original_socket('before_require_witness')
            result=self.original.require_native_process_witness(witness)
            self._require_original_socket('after_require_witness')
            return result
    @contextmanager
    def local_read_session(self):
        # Explicit guarded pin, not generic delegation. Refuse a missing socket
        # before the ordinary pin implementation could connect on our behalf.
        with self.original._lock:
            self._require_open_contract()
            self._require_original_socket('before_local_read')
            try:
                with self.original.local_read_session() as pin:
                    yield pin
            finally:
                self._require_open_contract()
                self._require_original_socket('after_local_read')
    def connect(self):
        # Hold the same lock as original close/connect. Otherwise another caller
        # could dispose the socket between this guard and generic delegation.
        with self.original._lock:
            self._require_open_contract()
            self._require_original_socket('before_connect')
            return self.original.connect()
    def evaluate(self,javascript,*,kind='read'):
        self._require_open_contract()
        base=self.original
        with base._lock:
            self._require_open_contract()
            self._require_original_socket('before_dispatch')
            limit=self._contract['small_rpc_bytes'] if any(javascript.startswith(BRIDGE_GLOBAL+'.'+name+'(') for name in self._contract['small_functions']) else self._contract['full_read_rpc_bytes']
            original_socket=base._sock
            held=_ReceiveSocket(original_socket,self,limit,base._pending)
            try:
                held._verify()  # Old buffered bytes cannot bypass the fence.
                if self.received_bytes>=self._contract['total_receive_bytes']:
                    error=InstanceLimitResourceExceeded('Private SDK receive budget exhausted; no further SDK send permitted')
                    retain_failure_details(error,instance_limit_resource=dict(contract=deepcopy(self._contract),
                        reason='total_receive_budget_exhausted',stage='before_dispatch',response_complete=False,state_uncertain=True,
                        dispatch_attempts=self.dispatch_attempts,total_received_bytes=self.received_bytes,
                        initial_unattributed_hex=bytes(base._pending).hex(),received_hex='',sdk_dispatch_forbidden=True))
                    self.breach=error;raise error
                if self.dispatch_attempts>=self._contract['rpc_dispatch_limit']:
                    error=InstanceLimitResourceExceeded('Private SDK dispatch count exceeded; no further SDK send permitted')
                    retain_failure_details(error,instance_limit_resource=dict(contract=deepcopy(self._contract),
                        reason='rpc_dispatch_limit',stage='before_dispatch',response_complete=False,state_uncertain=True,
                        dispatch_attempts=self.dispatch_attempts,total_received_bytes=self.received_bytes,
                        initial_unattributed_hex=bytes(base._pending).hex(),received_hex='',sdk_dispatch_forbidden=True))
                    self.breach=error;raise error
                base._sock=held
                self.dispatch_attempts+=1  # Count once BEFORE send; failures never replay.
                # Direct once-only evaluation intentionally avoids the generic
                # read retry; successful connections are restored at handoff.
                return base._evaluate_once(javascript,kind)
            except BaseException as failure:
                if self.breach is None:
                    # The generic reader may already have disposed its buffer.
                    # Our capture retains ALL delivered bytes and the initial
                    # unattributed prefix independently of that disposal.
                    primary=InstanceLimitResourceExceeded('Private SDK evaluation failed; response is unverified and further dispatch is forbidden')
                    resource=dict(contract=deepcopy(self._contract),reason='evaluation_failure',stage='dispatch',
                        response_complete=False,state_uncertain=True,sdk_dispatch_forbidden=True,
                        dispatch_attempts=self.dispatch_attempts,total_received_bytes=self.received_bytes,
                        rpc_limit=limit,rpc_received_bytes=len(held.initial_pending)+len(held.received),
                        initial_unattributed_hex=held.initial_pending.hex(),received_hex=bytes(held.received).hex(),
                        original_failure=dict(type=type(failure).__name__,message=str(failure),
                            details=getattr(failure,'details',None),details_snapshot_complete=False))
                    retain_failure_details(primary,instance_limit_resource=resource)
                    primary.original_failure=failure  # Raw object retained if its detail cannot be snapshotted.
                    self.breach=primary
                    try:
                        resource['original_failure']['details']=deepcopy(resource['original_failure']['details'])
                    except BaseException as detail_failure:
                        # Original raw detail remains retained and explicitly
                        # incomplete, never replaced with invented empty data.
                        resource['original_failure']['details_snapshot_failure']=dict(
                            type=type(detail_failure).__name__,message=str(detail_failure))
                    else:
                        resource['original_failure']['details_snapshot_complete']=True
                    retain_failure_details(failure,instance_limit_resource=resource)
                # Preserve original exception identity, including cancellation.
                # The sticky primary is independently available to the owner.
                try:
                    base.close()
                except BaseException as disposal_failure:
                    # Socket disposal is not successful Studio session close.
                    # A second failure must never replace the original SDK
                    # exception/control signal or discard its received bytes.
                    self.breach.socket_disposal_failure=disposal_failure
                    evidence=dict(type=type(disposal_failure).__name__,message=str(disposal_failure),
                        raw_error_retained=True,socket_disposed_verified=False,
                        state_uncertain=True,sdk_dispatch_forbidden=True)
                    retain_failure_details(self.breach,socket_disposal_failure=evidence)
                    retain_failure_details(failure,socket_disposal_failure=evidence)
                raise
            finally:
                if base._sock is held:base._sock=original_socket
