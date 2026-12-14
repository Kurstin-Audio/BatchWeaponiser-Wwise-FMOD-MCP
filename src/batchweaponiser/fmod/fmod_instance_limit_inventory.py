"""Fixed physical Host catalog bounds; integrity is not authoring authority."""
import re
from batchweaponiser.fmod.fmod_json_report import MAX_BYTES

MAX_REPORTS=4  # Single apply, failed end, inverse, failed recovery close.
ID=re.compile(r'[A-Za-z0-9_.-]{1,128}\Z')
HASH=re.compile(r'[0-9a-f]{64}\Z')
FIELDS={'report_id','total_chars','phase','acknowledged','writes_may_have_applied','state_uncertain','native_qualified'}


def validate_instance_limit_inventory(inventory,operation_id):
    if type(operation_id) is not str or not ID.fullmatch(operation_id):
        raise ValueError('Physical inventory needs the original exact operation id')
    minimal={'reports','receipts','native_qualified'}
    full=minimal|{'attempted','failed','recovery_confirmed'}
    if (type(inventory) is not dict or set(inventory) not in (minimal,full)
            or inventory.get('native_qualified') is not False
            or type(inventory.get('reports')) is not list or len(inventory['reports'])>MAX_REPORTS
            or type(inventory.get('receipts')) is not list or len(inventory['receipts'])>MAX_REPORTS
            or any(type(inventory[key]) is not bool for key in full-minimal if key in inventory)):
        raise ValueError('Physical inventory exceeds fixed lifecycle bounds or has an unsupported shape')
    reports={};receipts={}
    for serial,row in enumerate(inventory['reports'],1):
        if (type(row) is not dict or set(row)!=FIELDS
                or type(row['report_id']) is not str
                or row['report_id']!=operation_id+'.'+str(serial)
                or type(row['total_chars']) is not int or not 2<=row['total_chars']<=MAX_BYTES
                or type(row['phase']) is not str or not 1<=len(row['phase'])<=64
                or row['native_qualified'] is not False
                or any(type(row[key]) is not bool for key in ('acknowledged','writes_may_have_applied','state_uncertain'))):
            raise ValueError('Physical inventory report is foreign, gapped, duplicated or unbounded')
        reports[row['report_id']]=row
    for row in inventory['receipts']:
        if (type(row) is not dict or set(row)!={'report_id','total_chars','receiver_sha256'}
                or type(row['report_id']) is not str or row['report_id'] in receipts
                or row['report_id'] not in reports or reports[row['report_id']]['acknowledged'] is not True
                or type(row['total_chars']) is not int or row['total_chars']!=reports[row['report_id']]['total_chars']
                or type(row['receiver_sha256']) is not str or not HASH.fullmatch(row['receiver_sha256'])):
            raise ValueError('Physical immutable receipt is ambiguous or differs from its exact report')
        receipts[row['report_id']]=row
    if set(receipts)!={key for key,row in reports.items() if row['acknowledged']}:
        raise ValueError('Physical ACK flags and receipt membership differ')
    return reports,receipts
