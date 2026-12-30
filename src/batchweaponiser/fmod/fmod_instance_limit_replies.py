"""Exact private physical replies; a reply is never independent write authority."""
from batchweaponiser.fmod.fmod_instance_limit_inventory import FIELDS,MAX_REPORTS
from batchweaponiser.fmod.fmod_json_report import MAX_BYTES


def session_confirmation(execution,opened):
    contract=execution['instance_limit_execution']['contract']
    return dict(planId=str(execution['id']),sessionOpen=opened,physicalInstanceLimit=dict(
        event=contract['request']['event'],mixer=contract['request']['mixer'],
        contractSha256=contract['contract_sha256']))


def _same(actual,expected):
    if type(actual) is not type(expected):return False
    if type(expected) is dict:
        return set(actual)==set(expected) and all(_same(actual[key],value) for key,value in expected.items())
    if type(expected) is list:
        return len(actual)==len(expected) and all(_same(a,b) for a,b in zip(actual,expected))
    return actual==expected


def _descriptor(value,operation_id,*,forward=False):
    serials=(1,) if forward else range(1,MAX_REPORTS+1)
    if (type(value) is not dict or set(value)!=FIELDS
            or type(value['report_id']) is not str
            or value['report_id'] not in {operation_id+'.'+str(serial) for serial in serials}
            or type(value['total_chars']) is not int or not 2<=value['total_chars']<=MAX_BYTES
            or type(value['phase']) is not str or not 1<=len(value['phase'])<=64
            or value['phase']!=('apply' if forward else 'recover')
            or value['acknowledged'] is not False or value['native_qualified'] is not False
            or any(type(value[key]) is not bool for key in ('writes_may_have_applied','state_uncertain'))):
        raise ValueError('Physical successful reply has an unreadable or foreign report descriptor')


def verify_successful_instance_limit_reply(name,reply,execution):
    """Check complete returned data before the owner proceeds. Never mutate it."""
    if name in ('beginPlan','endPlan'):
        if not _same(reply,session_confirmation(execution,name=='beginPlan')):
            raise ValueError('Physical session confirmation differs from the exact Event/master/contract')
        return
    operation_id=execution['instance_limit_execution']['operation_id']
    if name=='setEventMaxVoices':
        if type(reply) is not dict or set(reply)!={'ok','report'} or reply['ok'] is not True:
            raise ValueError('Physical successful setter reply shape changed')
        _descriptor(reply['report'],operation_id,forward=True)
        return
    if name!='abortPlan' or type(reply) is not dict:
        raise ValueError('Unknown successful physical direct reply')
    if reply.get('sessionClosed') is False:
        expected=dict(planId=str(execution['id']),sessionClosed=False,rollbackConfirmed=False,
            requiresMetadataAndSessionVerification=True,physicalRecovery=dict(ok=True,restored=True,report=None))
        actual={**reply,'physicalRecovery':{**reply['physicalRecovery'],'report':None}} if type(reply.get('physicalRecovery')) is dict else reply
        if not _same(actual,expected):raise ValueError('Physical successful inverse reply shape changed')
        _descriptor(reply['physicalRecovery']['report'],operation_id)
    else:
        expected=dict(planId=str(execution['id']),created=[],deleted=[],restored=[],sessionClosed=True,
            rollbackConfirmed=False,requiresMetadataAndSessionVerification=True,
            physicalRecovery=dict(verified=True,native_qualified=False))
        if not _same(reply,expected):raise ValueError('Physical successful recovery-close reply shape changed')


def planned_successful_replies(execution):
    """Cost-only known shapes. Placeholders must NEVER replace returned data."""
    descriptor=dict(report_id=execution['instance_limit_execution']['operation_id']+'.4',
        total_chars=MAX_BYTES,phase='p'*64,acknowledged=False,writes_may_have_applied=False,
        state_uncertain=False,native_qualified=False)
    inverse=dict(planId=str(execution['id']),physicalRecovery=dict(ok=True,restored=True,report=descriptor),
        sessionClosed=False,rollbackConfirmed=False,requiresMetadataAndSessionVerification=True)
    closed=dict(planId=str(execution['id']),created=[],deleted=[],restored=[],
        physicalRecovery=dict(verified=True,native_qualified=False),sessionClosed=True,
        rollbackConfirmed=False,requiresMetadataAndSessionVerification=True)
    return [session_confirmation(execution,True),dict(ok=True,report=descriptor),
        session_confirmation(execution,False),inverse,closed]
