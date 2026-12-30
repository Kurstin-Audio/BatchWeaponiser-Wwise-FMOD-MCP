"""Fixed owner's complete request/phase-receipt subtotal, not arbitrary replies."""
from pathlib import Path
from batchweaponiser.fmod.fmod_instance_limit_capacity import _measure
from batchweaponiser.fmod.fmod_instance_limit_owner_trace import owner_trace_limits
from batchweaponiser.fmod.fmod_instance_limit_replies import planned_successful_replies
from batchweaponiser.fmod.fmod_complete_report import TOTAL_BYTES


def planned_execution_record_capacity(execution,directory):
    """Preserve exact plan/scope/contract arguments; no native reply synthesis.

    Unknown replies/error/cause/log/storage are separate unfinished components. This
    partial cost may refuse admission, never qualify execution or persistence.
    """
    if type(execution) is not dict or 'instance_limit_execution' not in execution or not Path(directory).is_absolute():
        raise ValueError('Execution record cost requires the original bound plan and absolute state directory')
    binding=execution['instance_limit_execution'];contract=binding['contract'];limits=owner_trace_limits()
    base=dict(planId=str(execution['id']),planHash='0'*64,instanceLimitSessionKey='0'*64,contractSha256=contract['contract_sha256'])
    begin={**base,'declaredTargets':execution['declared_targets'],'authorizationScope':execution['authorization_scope'],
        'instanceLimitContract':contract,'instanceLimitOperationId':binding['operation_id']}
    setter={**base,'operationId':binding['operation_id'],'event':contract['request']['event'],'mixer':contract['request']['mixer']}
    setter.update(value=contract['request']['value'],expectedCurrent=contract['request']['expected_current'])
    rows=[dict(function=name,arguments=args) for name,args in
        (('beginPlan',begin),('setEventMaxVoices',setter),('endPlan',base),('abortPlan',base),('abortPlan',base))]
    requests=2+sum(_measure(row) for row in rows)+len(rows)-1
    calls=[{**row,'reply':reply} for row,reply in zip(rows,planned_successful_replies(execution))]
    complete_calls=2+sum(_measure(row) for row in calls)+len(calls)-1
    # Native TokenStore is tok_ plus16 hex characters; phase serial<=20.
    phase=dict(phase='ack_reconciliation_intent',path=str(Path(directory)/('physical_phase_tok_'+'0'*16+'_20.json')),sha256='0'*64)
    phases=2+limits['phase_records']*_measure(phase)+limits['phase_records']-1
    return dict(direct_call_limit=limits['direct_calls'],phase_attempt_limit=limits['phase_attempts'],
        phase_record_limit=limits['phase_records'],known_request_records_ascii_bound=requests,
        known_success_reply_ascii_bound=complete_calls-requests,
        known_direct_call_records_ascii_bound=complete_calls,
        known_phase_receipts_ascii_bound=phases,known_components_ascii_bound=complete_calls+phases,
        complete_record_limit=TOTAL_BYTES,known_components_fit=complete_calls+phases<=TOTAL_BYTES,
        known_successful_replies_bounded=True,
        replies_and_failures_bounded=False,complete_owner_trace_bounded=False,complete_storage_bounded=False,
        native_qualified=False,public_execution_qualified=False)
