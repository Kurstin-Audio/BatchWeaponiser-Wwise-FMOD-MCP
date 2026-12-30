"""Complete known-success publication cost, not fault/disk-space authority."""
import json
from pathlib import Path
from batchweaponiser.fmod.fmod_instance_limit_capacity import _measure
from batchweaponiser.fmod.fmod_instance_limit_owner_trace import owner_trace_limits
from batchweaponiser.fmod.fmod_complete_report import TOTAL_BYTES,PART_BYTES,FORMAT
from batchweaponiser.fmod.fmod_source_sync_backup import _JSON_LIMIT
from batchweaponiser.fmod.fmod_source_sync_backup import _encode
from batchweaponiser.fmod.fmod_json_report import MAX_BYTES


def publication_storage_bound(raw_bound):
    """Serialized records only. No payload allocation, write or space reservation."""
    if type(raw_bound) is not int or raw_bound<2:raise ValueError('Publication cost requires a complete integer byte bound')
    if raw_bound<=_JSON_LIMIT:return dict(part_count_bound=0,serialized_bytes_bound=raw_bound)
    count=(raw_bound+PART_BYTES-1)//PART_BYTES
    width=max(4,len(str(count-1)))
    anchor=_measure(dict(name='part-'+'9'*width+'.json',sha256='0'*64))
    manifest=_measure(dict(format=FORMAT,directory='physical-parts-'+'0'*32,
        bytes=raw_bound,sha256='0'*64,parts=[]))+count*(anchor+1)
    frame=_measure(dict(offset=raw_bound,bytes=PART_BYTES,sha256='0'*64,hex=''))
    return dict(part_count_bound=count,serialized_bytes_bound=2*raw_bound+count*frame+manifest)


def planned_publication_capacity(execution,components,receivers,directory,log_path,content,identity):
    """Only measurements escape; projections never qualify SDK/Metadata data."""
    if (type(execution) is not dict or type(components) is not int or components<2
            or type(receivers) is not dict or type(receivers.get('known_receipt_files_ascii_bound')) is not int
            or receivers['known_receipt_files_ascii_bound']<2 or type(content) is not dict
            or any(type(name) is not str or type(data) is not bytes for name,data in content.items())
            or type(identity) is not dict or any(type(identity.get(key)) is not str for key in ('project_key','project_file'))
            or not Path(directory).is_absolute() or not Path(log_path).is_absolute()):
        raise ValueError('Publication budget requires complete original plan/components/bytes and exact absolute state paths')
    parent=Path(directory);token='tok_'+'0'*16;limits=owner_trace_limits()
    counts={key:value for key,value in limits.items() if key!='receives'}
    proof=dict(counts=counts,limits=limits,within_limits=False,problems=[],
        byte_admission_qualified=False,native_qualified=False,public_execution_qualified=False)
    receipt=dict(path=str(parent/('physical_result_'+token+'_'+'0'*32+'.json')),sha256='0'*64,format=FORMAT)
    # False is the longer Boolean spelling. Arrays/components are accounted
    # separately; their empty framing is intentionally overcounted, never trimmed.
    result=dict(ok=False,dry_run=False,plan_id=str(execution['id']),token=token,
        phase='execution_verified',snapshot=str(parent/('event-reference-metadata-'+token)),
        token_consumed=False,token_consumption_attempted=False,writes_may_have_applied=False,
        state_uncertain=False,rollback_confirmed=False,observations=[],bridge_calls=[],reports=[],phases=[],
        error=None,recovery_error=None,audit_errors=[],native_qualified=False,public_execution_qualified=False,
        authoring_attempted=False,serializer_settled=False,owner_trace_counts=counts,owner_trace_verification=proof,
        project_writes_performed=False,project_lease_closed=False,report_requires_final_receipt=False,
        outcome_finalized=False,apply_log=str(log_path),previous_report=receipt,handoff_verified=False,
        report_path=str(parent/('physical_handoff_result_'+token+'_'+'0'*32+'.json')),final_metadata={})
    outer=_measure(dict(plan=execution,result=result));body=outer+components
    ack_proof=dict(report_id=execution['instance_limit_execution']['operation_id']+'.4',total_chars=MAX_BYTES,
        text_sha256='0'*64,receipt_path=str(parent/'physical-reports'/('0'*32+'.json')),receipt_sha256='0'*64)
    phase=_measure(dict(phase='ack_reconciliation_intent',plan_hash='0'*64,session_key='0'*64,evidence=ack_proof))
    phase_files=limits['phase_records']*phase
    publications=publication_storage_bound(body)
    # Two immutable successful publications: provisional, then updated handoff.
    reports=2*publications['serialized_bytes_bound']
    log_value={key:result[key] for key in ('plan_id','token','phase','ok','state_uncertain','error','report_requires_final_receipt')}
    logs=2*(len(json.dumps(log_value,ensure_ascii=True,allow_nan=False).encode('ascii'))+1)
    snapshot=sum(map(len,content.values()));preview=_measure(execution)
    permission=dict(token_id=token,stage='apply',target='fmod',project_key=identity['project_key'],
        project_path=identity['project_file'],plan_id=str(execution['id']),plan_hash='0'*64,scope_digest='0'*64,
        ack_no_transaction=False,ack_touches_disk=False,issued_at=0.0,expires_at=0.0,consumed_at=0.0,nonce='0'*16)
    # Actual Token JSON is indented UTF-8; ASCII escaping overbounds Unicode.
    numeric_padding=_measure(permission)-len(_encode(permission))
    token_bytes=len(json.dumps(permission,ensure_ascii=True,indent=2,sort_keys=True).encode('ascii'))+numeric_padding
    # Mint/spend versions also cover an old/new temporary-file coexistence.
    token_files=2*token_bytes;lock_markers=2  # Project lease and state-write lock.
    total=snapshot+preview+phase_files+reports+receivers['known_receipt_files_ascii_bound']+logs+token_files+lock_markers
    return dict(known_outer_ascii_bound=outer,known_success_report_ascii_bound=body,
        complete_record_limit=TOTAL_BYTES,known_success_report_fits=body<=TOTAL_BYTES,
        phase_record_limit=limits['phase_records'],known_phase_file_ascii_bound=phase,
        phase_file_limit=_JSON_LIMIT,known_phase_file_fits=phase<=_JSON_LIMIT,
        known_phase_files_serialized_bytes_bound=phase_files,
        successful_publication_limit=2,publication_storage=publications,
        known_result_publications_serialized_bytes_bound=reports,
        known_receiver_receipts_serialized_bytes_bound=receivers['known_receipt_files_ascii_bound'],
        known_snapshot_content_bytes=snapshot,known_preview_record_ascii_bound=preview,
        known_success_log_ascii_bound=logs,known_serialized_state_bytes_bound=total,
        known_token_record_ascii_bound=token_bytes,known_token_versions_serialized_bytes_bound=token_files,
        known_lock_marker_bytes=lock_markers,
        projection_used_as_live_evidence=False,unknown_failures_bounded=False,
        filesystem_overhead_or_reservation_qualified=False,complete_storage_bounded=False,
        native_qualified=False,public_execution_qualified=False)
