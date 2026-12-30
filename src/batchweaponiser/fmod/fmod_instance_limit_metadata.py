"""Exact physical maxInstances serialized delta; never an XML writer or Token.

The owner supplies a complete authenticated saved byte map and original fixed
physical state. Omitted properties do NOT imply a default value: the observed
runtime contract supplies the original raw value. Permit one exact value edit
or one property insertion, conserving every other byte in every file.
"""
from copy import deepcopy
import hashlib
import re

from batchweaponiser.fmod.fmod_instance_limit_transaction import build_instance_limit_state_contract
from batchweaponiser.fmod.fmod_metadata_semantics import _inventory, compare_metadata_content
from batchweaponiser.fmod.fmod_source_sync import _hash


class InstanceLimitMetadataError(ValueError):
    def __init__(self,message,**details):
        super().__init__(message)
        self.details=deepcopy(details)


def _complete(content):
    value=_inventory(content)
    if value['problems'] or not value['objects']:
        raise ValueError('Physical Metadata must be complete, nonempty and parseable')
    return value


def _leaf(row,name,tag):
    field=row['fields'].get(tag+':'+name)
    child_tag='value' if tag=='property' else 'destination'
    if (not field or field['tag']!=tag or field['attributes']!={'name':name}
            or field['text'] is not None or len(field['children'])!=1):
        raise ValueError('Physical Metadata field shape is not exact: '+name)
    child=field['children'][0]
    if child['tag']!=child_tag or child['attributes'] or child['children']:
        raise ValueError('Physical Metadata leaf is not exact: '+name)
    return field,child['text']


def _property(row,name,value):
    field,text=_leaf(row,name,'property')
    if type(text) is not str or text!=str(value):
        raise ValueError('Saved physical property differs from the literal runtime raw value: '+name)
    return field


def _object_span(raw,identifier):
    header=rb'<object\s+[^>]*\bid\s*=\s*([\x22\x27])'+re.escape(identifier.encode('ascii'))+rb'\1[^>]*>'
    starts=list(re.finditer(header,raw,re.IGNORECASE))
    if len(starts)!=1:
        raise ValueError('Physical serialized object cannot be located uniquely')
    a=starts[0].end();b=raw.find(b'</object>',a)
    if b<0:raise ValueError('Physical serialized object is incomplete')
    return a,b


def _value_span(raw,identifier,literal):
    a,b=_object_span(raw,identifier)
    expression=rb'<property\s+name\s*=\s*([\x22\x27])maxInstances\1\s*>\s*<value>([^<]*)</value>\s*</property>'
    matches=list(re.finditer(expression,raw[a:b]))
    if len(matches)!=1 or matches[0].group(2)!=literal.encode('ascii'):
        raise ValueError('Physical maxInstances byte spelling is ambiguous or unsupported')
    match=matches[0]
    return a+match.start(),a+match.end(),a+match.start(2),a+match.end(2)


def _matching_prefix(a,b):
    low=0;high=min(len(a),len(b))
    while low<high:
        middle=(low+high+1)//2
        if a[:middle]==b[:middle]:low=middle
        else:high=middle-1
    return low


def _inserted_span(before,after,field_start,field_end):
    """One contiguous insertion covering the whole parsed field, without search.

    Common prefix/suffix bounds avoid quadratic enumeration of whitespace
    positions. Removing the located field plus its indentation must recreate
    the complete original bytes, not a whitespace-normalized XML projection.
    """
    size=len(after)-len(before)
    if size<=0:raise ValueError('Omitted physical field requires a strict insertion')
    prefix=_matching_prefix(before,after)
    suffix=_matching_prefix(before[::-1],after[::-1])
    start=max(0,len(before)-suffix,field_end-size)
    maximum=min(len(before),prefix,field_start)
    if start>maximum:raise ValueError('Physical field insertion changed unrelated bytes')
    end=start+size
    if (after[:start]+after[end:]!=before
            or after[start:field_start].strip() or after[field_end:end].strip()):
        raise ValueError('Physical field insertion is not byte-conserving')
    return start,end


def _prepare(contract,state,content):
    if type(contract) is not dict:
        raise ValueError('Physical Metadata requires the original fixed-state contract')
    rebuilt=build_instance_limit_state_contract(contract.get('request'),contract.get('authorization_scope'),state)
    if rebuilt!=contract:
        raise ValueError('Physical Metadata contract differs from its complete original fixed state')
    source=_complete(content);owner=contract['owner'];objects=source['objects']
    persisted_links={'Event':('mixer','masterTrack'),'Snapshot':('mixer','masterTrack'),
        'MasterTrack':('mixerGroup',),'EventMixer':('masterBus',),'EventMixerMaster':('mixer',)}
    for record in contract['before']['census']['nodes']:
        row=objects.get(record['id'])
        if not row or row['class']!=record['entity']:
            raise ValueError('Complete saved Metadata is missing a censused physical object')
        for name in persisted_links[record['entity']]:
            _,text=_leaf(row,name,'relationship')
            if type(text) is not str or text.lower()!=record['relationships'][name]:
                raise ValueError('Saved censused physical link differs from the runtime contract')
        for name,value in record['properties'].items():
            if 'property:'+name in row['fields']:_property(row,name,value)
    roles={'event':'Event','mixer':'EventMixerMaster','master_track':'MasterTrack','event_mixer':'EventMixer'}
    rows={}
    for role,entity in roles.items():
        row=objects.get(owner[role])
        if not row or row['class']!=entity:
            raise ValueError('Saved physical owner role missing or wrong: '+role)
        rows[role]=row
    filename=rows['event']['file']
    if any(row['file']!=filename for row in rows.values()):
        raise ValueError('Saved physical owner roles must belong to the same exact Event serialization')
    # Native saved XML exposes these forward links. Reverse runtime links are
    # separately proved by the complete fixed graph/census, never invented here.
    links=(('event','masterTrack','master_track'),('event','mixer','event_mixer'),
        ('master_track','mixerGroup','mixer'),('event_mixer','masterBus','mixer'),('mixer','mixer','event_mixer'))
    for role,name,destination in links:
        _,text=_leaf(rows[role],name,'relationship')
        if type(text) is not str or text.lower()!=owner[destination]:
            raise ValueError('Saved physical owner link differs from the live contract: '+name)
    master=rows['mixer'];present='property:maxInstances' in master['fields']
    if present:
        _property(master,'maxInstances',owner['current'])
        _value_span(content[filename],owner['mixer'],str(owner['current']))
    else:
        _object_span(content[filename],owner['mixer'])
    if 'property:instanceStealing' in master['fields']:
        _property(master,'instanceStealing',owner['instance_stealing_raw'])
    binding=dict(schema=1,instance_limit_contract_sha256=contract['contract_sha256'],
        physical_state_sha256=contract['physical_state_sha256'],before_files=source['files'],
        source_file=filename,owner_event_id=owner['event'],master_id=owner['mixer'],
        original_raw_value=owner['current'],new_raw_value=contract['request']['value'],serialized_field_present=present,
        no_op=contract['no_op'],saved_metadata_must_remain_identical=True,other_pending_files_allowed=False)
    binding['metadata_contract_sha256']=_hash(binding)
    return binding,source


def prepare_instance_limit_metadata(contract,state,before_content):
    try:return _prepare(contract,state,before_content)[0]
    except Exception as exc:
        raise InstanceLimitMetadataError(str(exc),phase='compile_physical_metadata_contract',
            comparison=compare_metadata_content(before_content,before_content),
            cause_type=type(exc).__name__,cause_details=getattr(exc,'details',None),
            metadata_delta_verified=False,executable=False) from exc


def verify_instance_limit_metadata(contract,state,binding,before_content,saved_content,pending_content,
                                   *,restoring=False,allow_restored_pending=False):
    baseline={key:before_content[key] for key in pending_content if key in before_content} if type(pending_content) is dict and type(before_content) is dict else {}
    details=dict(phase='verify_physical_metadata',metadata_delta_verified=False,executable=False,
        rollback_confirmed=False,saved_diff=compare_metadata_content(before_content,saved_content),
        pending_diff=compare_metadata_content(baseline,pending_content))
    try:
        if type(restoring) is not bool or type(allow_restored_pending) is not bool or (allow_restored_pending and not restoring):
            raise ValueError('Physical Metadata restoration flags must be explicit and phase-bound')
        rebuilt,before=_prepare(contract,state,before_content)
        if rebuilt!=binding:raise ValueError('Physical Metadata binding changed or cannot be reproduced')
        pending=_inventory(pending_content)
        if pending['problems']:raise ValueError('Pending physical Metadata is malformed')
        if saved_content!=before_content:raise ValueError('Saved Metadata changed during a no-Save physical operation')
        filename=binding['source_file']
        if restoring or binding['no_op']:
            if pending_content and (not allow_restored_pending or binding['no_op'] or pending_content!={filename:before_content[filename]}):
                raise ValueError('Physical restoration/no-op needs empty pending or explicitly admitted exact original source')
            details.update(metadata_delta_verified=True,restoring=restoring,
                restored_pending_metadata=bool(restoring and pending_content),metadata_contract_sha256=binding['metadata_contract_sha256'])
            return details
        if set(pending_content)!={filename}:raise ValueError('Physical pending layer must contain only the authorized Event file')
        overlay=dict(before_content);overlay[filename]=pending_content[filename]
        after=_complete(overlay);master_id=binding['master_id'];row=after['objects'].get(master_id)
        if not row or row['class']!='EventMixerMaster':raise ValueError('Physical master changed or disappeared')
        target=str(binding['new_raw_value'])
        field=_property(row,'maxInstances',binding['new_raw_value'])
        old=before['objects'][master_id];expected=deepcopy(before['objects'])
        if binding['serialized_field_present']:
            expected[master_id]['fields']['property:maxInstances']['children'][0]['text']=target
        else:
            order=[key for key in row['order'] if key!='property:maxInstances']
            if order!=old['order']:raise ValueError('Physical field insertion reordered existing fields')
            expected[master_id]['fields']['property:maxInstances']=deepcopy(field)
            expected[master_id]['order']=deepcopy(row['order'])
        if after['objects']!=expected or after['documents']!=before['documents']:
            raise ValueError('Physical Metadata changed other objects/fields/order/annotations')
        raw_before=before_content[filename];raw_after=pending_content[filename]
        a,b,c,d=_value_span(raw_after,master_id,target)
        if binding['serialized_field_present']:
            x,y,z,w=_value_span(raw_before,master_id,str(binding['original_raw_value']))
            if raw_after!=raw_before[:z]+target.encode('ascii')+raw_before[w:]:
                raise ValueError('Physical value edit changed unrelated bytes')
            span=dict(start=z,end=w,before=str(binding['original_raw_value']),after=target)
        else:
            start,end=_inserted_span(raw_before,raw_after,a,b)
            span=dict(start=start,end=end,inserted_sha256=hashlib.sha256(raw_after[start:end]).hexdigest())
        details.update(metadata_delta_verified=True,metadata_contract_sha256=binding['metadata_contract_sha256'],
            serialized_field_present=binding['serialized_field_present'],serialized_delta_span=span,restoring=False,
            restored_pending_metadata=False)
        return details
    except Exception as exc:
        raise InstanceLimitMetadataError(str(exc),**details,state_uncertain=True,
            cause_type=type(exc).__name__,cause_details=getattr(exc,'details',None)) from exc
