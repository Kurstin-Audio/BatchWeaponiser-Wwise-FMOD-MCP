"""Planned-state physical report footprint, NOT unknown/native admission.

Keep all values. No clipping, arbitrary pointers or public execution authority.
This checks whether the known expected states can already exceed transport/parser
limits. Unexpected SDK/cause/drift/Metadata/owner traces remain separate bounds.
"""
from copy import deepcopy
from batchweaponiser.fmod.fmod_source_sync_backup import _encode
from batchweaponiser.fmod.fmod_json_report import MAX_BYTES,MAX_VALUES,CHUNK_BYTES
from batchweaponiser.fmod.fmod_complete_report import TOTAL_BYTES
from batchweaponiser.fmod.fmod_instance_limit_owner_trace import owner_trace_limits

OBSERVATIONS=46
PHASES=64  # Above the fixed controlled stage/fence sequence, not user input.
FRAME_OVERHEAD=512  # Fixed field names, operation id<=128 and numeric reserve32.
RECEIVER_OVERHEAD=2*1024*1024  # Fixed metadata, one qualified Windows receipt path.


def _values(value):
    if type(value) is dict:return 1+sum(_values(child) for child in value.values())
    if type(value) is list:return 1+sum(_values(child) for child in value)
    return 1


def _measure(value):
    # JS emits decimal at 1e-6..1e21 where Python may use shorter exponent text.
    # Reserve32 ASCII bytes per finite numeric value; never assume encoders agree.
    def padding(item):
        if type(item) is dict:return sum(padding(child) for child in item.values())
        if type(item) is list:return sum(padding(child) for child in item)
        if type(item) in (int,float):return max(0,32-len(_encode(item)))
        return 0
    return len(_encode(value))+padding(value)


def planned_receiver_capacity(wire_bytes,decoded_bytes,decoded_values,*,chunk_chars=CHUNK_BYTES):
    """Known successful receiver layout; not arbitrary error/owner evidence.

    Wire must be represented by a conservative ASCII bound, not just UTF-8 length.
    Includes original fragments and strict parser's hex copies WITHOUT clipping.
    Does not assert how many receiver attempts the full owner may retain.
    """
    if (any(type(value) is not int or value<2 for value in (wire_bytes,decoded_bytes,decoded_values))
            or type(chunk_chars) is not int or not 2<=chunk_chars<=CHUNK_BYTES):
        raise ValueError('Receiver footprint needs integer complete byte/value bounds and chunk2..65536')
    # Native UTF-16 end boundaries may shorten a chunk by one surrogate unit.
    chunks=(wire_bytes+chunk_chars-2)//(chunk_chars-1)
    parse_chunks=(wire_bytes+CHUNK_BYTES-1)//CHUNK_BYTES
    native_bytes=2*wire_bytes+chunks*FRAME_OVERHEAD  # JSON quotes/backslashes.
    parser_bytes=2*wire_bytes+parse_chunks*FRAME_OVERHEAD  # Complete hex data.
    duplicate_last=6*chunk_chars+2*CHUNK_BYTES+2*FRAME_OVERHEAD
    evidence_bytes=native_bytes+parser_bytes+decoded_bytes+duplicate_last+RECEIVER_OVERHEAD
    compact_receipt=2*wire_bytes+decoded_bytes+RECEIVER_OVERHEAD
    # Existing receiver uses indented JSON. Depth<=100 in the wire parser, with
    # a few alias/receipt wrappers;512/value includes opening/closing whitespace.
    pretty_receipt=compact_receipt+512*(decoded_values+128)
    return dict(native_chunk_limit=chunks,parser_chunk_limit=parse_chunks,
        native_chunks_ascii_bound=native_bytes,parser_chunks_ascii_bound=parser_bytes,
        duplicate_last_chunks_ascii_bound=duplicate_last,
        decoded_report_ascii_bound=decoded_bytes,receiver_auxiliary_ascii_bound=RECEIVER_OVERHEAD,
        receiver_evidence_ascii_bound=evidence_bytes,durable_receipt_ascii_bound=pretty_receipt,
        complete_record_limit=TOTAL_BYTES,known_receiver_evidence_fit=evidence_bytes<=TOTAL_BYTES,
        complete_owner_trace_bounded=False,unknown_receiver_failures_bounded=False)


def planned_owner_receiver_capacity(receiver):
    """Retained receiver ARRAY only, not the whole owner report/storage budget.

    The owner count is fixed by its source; callers cannot choose a smaller
    scenario. Known receipt files are separate from compact final evidence.
    Unknown errors, owner graphs/Metadata and publication overhead are NOT
    bounded here. This subtotal can refuse admission, never qualify success.
    """
    fields=('receiver_evidence_ascii_bound','durable_receipt_ascii_bound')
    if type(receiver) is not dict or any(type(receiver.get(key)) is not int or receiver[key]<2 for key in fields):
        raise ValueError('Owner receiver subtotal requires complete integer component bounds')
    limits=owner_trace_limits();attempts=limits['receives']
    # Exact compact JSON list framing plus every complete per-attempt record.
    array=2+attempts*receiver['receiver_evidence_ascii_bound']+attempts-1
    return dict(receiver_attempt_limit=attempts,owner_trace_limits=limits,
        receiver_array_ascii_bound=array,
        known_receipt_files_ascii_bound=attempts*receiver['durable_receipt_ascii_bound'],
        complete_record_limit=TOTAL_BYTES,known_receiver_copies_fit=array<=TOTAL_BYTES,
        complete_owner_trace_bounded=False,unknown_receiver_failures_bounded=False,
        complete_storage_bounded=False,native_qualified=False,public_execution_qualified=False)


def planned_owner_state_capacity(state,receiver):
    """Known receiver + complete physical-state components, not all evidence.

    Same literal read request/identity/nonce width and same data except the
    authorized integer maxInstances change and fixed-width hashes. _measure
    reserves numeric spelling, so known expected-after cannot grow the row.
    Unreadable/changed SDK outputs and other observation kinds are not bounded.
    """
    if (type(state) is not dict or state.get('complete') is not True
            or type(state.get('observations')) is not dict
            or type(receiver) is not dict or type(receiver.get('receiver_array_ascii_bound')) is not int
            or receiver['receiver_array_ascii_bound']<2):
        raise ValueError('Known owner states require complete original evidence and receiver array bound')
    records=owner_trace_limits()['physical_reads']
    row=_measure({'physical_state':state})
    array=2+records*row+records-1
    # Compact wrapper with two lists; their original framing is already counted.
    framing=len(_encode({'reports':[],'observations':[]}))-4
    components=receiver['receiver_array_ascii_bound']+array+framing
    return dict(physical_record_limit=records,physical_record_ascii_bound=row,
        physical_array_ascii_bound=array,component_wrapper_ascii_bytes=framing,
        known_components_ascii_bound=components,complete_record_limit=TOTAL_BYTES,
        known_components_fit=components<=TOTAL_BYTES,complete_owner_trace_bounded=False,
        unknown_sdk_and_drift_bounded=False,metadata_and_other_observations_bounded=False,
        complete_storage_bounded=False,native_qualified=False,public_execution_qualified=False)


def planned_instance_limit_capacity(contract,state):
    """Conservative ASCII model for unchanged BEFORE/expected AFTER only.

    Native JSON UTF-8 is bounded by this ASCII encoding for the same values;
    this does NOT bound values changed by an unexpected SDK side effect.
    """
    if (type(contract) is not dict or type(state) is not dict or state.get('complete') is not True
            or type(state.get('observations')) is not dict):
        raise ValueError('Planned capacity requires the complete original physical state')
    census=state['observations']['census']
    snapshots=[]
    for key in ('before','expected_after'):
        expected=contract[key];raw=deepcopy(census)
        # Runtime retains both full census passes and all identity/nonce evidence.
        raw['passes']['first']=deepcopy(expected['census'])
        raw['passes']['second']=deepcopy(expected['census'])
        snapshots.append(dict(identity=deepcopy(contract['project_identity']),
            graph=deepcopy(expected['graph']),graph_after=deepcopy(expected['graph']),
            census=raw,source_sha256=deepcopy(contract['physical_source_sha256'])))
    rows=[dict(stage='s'*64,value=snapshot) for snapshot in snapshots]
    row_bytes=max(_measure(row) for row in rows)
    row_values=max(_values(row) for row in rows)
    array_bytes=2+OBSERVATIONS*row_bytes+OBSERVATIONS-1
    journal=dict(kind='physical_instance_limit',operation_id='o'*128,
        id=contract['request']['mixer'],event=contract['request']['event'],property='maxInstances',
        before=contract['request']['expected_current'],written=contract['request']['value'],
        instance_stealing_raw=contract['owner']['instance_stealing_raw'],contract_sha256=contract['contract_sha256'])
    result=dict(restored=True,inverse_applied=True,changed=True,journal=journal,
        observation=max((contract['before'],contract['expected_after']),key=_measure),native_qualified=False)
    detail=dict(phase='p'*64,phases=['p'*64]*PHASES,journal=journal,
        before=contract['before'],expected_after=contract['expected_after'],
        contract_sha256=contract['contract_sha256'],writes_may_have_applied=True,state_uncertain=True,
        cause_type=None,cause_code=None,cause_message='',cause_detail=None)
    record=dict(schema=2,operation_id='o'*128,contract_sha256=contract['contract_sha256'],
        session_key='a'*64,stage='recovered_close',result=result,
        error=dict(message='',code=None,detail=detail),error_observations_alias=True,
        state=dict(attempted=True,completed=True,recovered=True,phase='p'*64,journal=journal,
            writes_may_have_applied=True,state_uncertain=True,observations=[],native_qualified=False))
    wire_bytes=_measure(record)-2+array_bytes
    wire_values=_values(record)+OBSERVATIONS*row_values
    # Receiver reconstructs the identical original history in error.detail.
    decoded_bytes=wire_bytes+len(b',"observations":')+array_bytes
    decoded_values=wire_values+1+OBSERVATIONS*row_values
    receiver=planned_receiver_capacity(wire_bytes,decoded_bytes,decoded_values)
    owner_receivers=planned_owner_receiver_capacity(receiver)
    return dict(model='planned_physical_states_v4',observation_limit=OBSERVATIONS,
        largest_observation_ascii_bytes=row_bytes,wire_ascii_bytes=wire_bytes,
        decoded_ascii_bytes=decoded_bytes,wire_values=wire_values,decoded_values=decoded_values,
        wire_limit=MAX_BYTES,parser_values_limit=MAX_VALUES,
        known_states_fit=wire_bytes<=MAX_BYTES and wire_values<=MAX_VALUES,
        receiver_capacity=receiver,
        owner_receiver_capacity=owner_receivers,
        owner_state_capacity=planned_owner_state_capacity(state,owner_receivers),
        unknown_sdk_and_drift_bounded=False,metadata_and_owner_trace_bounded=False,
        native_qualified=False,public_execution_qualified=False)
