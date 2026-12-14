"""Exact new-mode serialized prefixes; pure comparison, never XML writing.

Use explicit observed existing source spellings, not numeric enum-name/default
inference. Original creator/journal/snapshot authentication belongs to the owner.
Consistent hashes/JSON do not prove real native creation or write permission.
"""
from copy import deepcopy
import re
from batchweaponiser.fmod.fmod_audio_consumers import _guid
from batchweaponiser.fmod.fmod_metadata_semantics import _compare_byte_maps,_compared_inventory
from batchweaponiser.fmod.fmod_instance_limit_metadata import _object_span,_inserted_span,_leaf
from batchweaponiser.fmod.fmod_new_playlist_modes import new_playlist_mode_role_digest
from batchweaponiser.fmod.fmod_playlist_modes import MODE_FIELDS
from batchweaponiser.fmod.fmod_source_sync import _hash


class NewPlaylistModeMetadataError(ValueError):
    def __init__(self,message,details):
        super().__init__(message);self.details=details


def _value_span(raw,identifier,field):
    if field not in MODE_FIELDS:raise ValueError('Only exact mode properties may be compared')
    a,b=_object_span(raw,identifier)
    pattern=rb'<property\s+name\s*=\s*([\x22\x27])'+field.encode('ascii')+rb'\1\s*>\s*<value>([^<]*)</value>\s*</property>'
    matches=list(re.finditer(pattern,raw[a:b]))
    if len(matches)!=1:raise ValueError('Mode property byte spelling is ambiguous or unsupported')
    row=matches[0]
    return a+row.start(),a+row.end(),a+row.start(2),a+row.end(2)


def _complete(parsed):
    if parsed['problems'] or not parsed['objects']:raise ValueError('Complete parseable Metadata prefix required')
    return parsed


def prepare_new_playlist_mode_metadata(contract,owned,before,journal):
    """Bind actual original creation/pending journal data; never synthesize GUIDs."""
    return _prepare_mode_metadata(contract,owned,before,journal)


def _prepare_mode_metadata(contract,owned,before,journal,inventories=None):
    if new_playlist_mode_role_digest(contract)!=contract['initialization_sha256']:
        raise ValueError('Original mode contract changed')
    if (type(owned) is not dict or owned.get('causal_original') is not True or owned.get('entity')!='MultiSound'
            or owned.get('event_ref')!=contract['event_ref'] or owned.get('container_ref')!=contract['container_ref']
            or owned.get('track_ref')!=contract['target_roles']['track']):
        raise ValueError('Original causal new target roles required')
    ids=[owned[key] for key in ('event_id','track_id','timeline_id','container_id')]
    if len(set(ids))!=4 or any(_guid(identifier)!=identifier for identifier in ids):
        raise ValueError('Distinct canonical original new target identities required')
    if (type(journal) is not dict or journal.get('initialization_sha256')!=contract['initialization_sha256']
            or type(journal.get('sequence')) is not int or not 0<=journal['sequence']<2
            or journal.get('field')!=MODE_FIELDS[journal['sequence']]
            or journal.get('event_id')!=owned['event_id'] or journal.get('container_id')!=owned['container_id']
            or journal.get('attempted') is not False or journal.get('completed') is not False
            or type(journal.get('before')) is not int or not 0<=journal['before']<=2147483647
            or type(journal.get('written')) is not int
            or journal['written']!=contract['source_evidence']['reviewed']['source_values'][journal['field']]
            or journal['before']==journal['written']):
        raise ValueError('Exact original changed-field pending journal required; no default/no-op inference')
    inventory=_complete(_compared_inventory(inventories or {},'before',before))
    field=journal['field'];source_id=contract['source_evidence']['reviewed']['source_container']
    if source_id in ids:raise ValueError('Existing mode source cannot be this new target or parent')
    source=inventory['objects'].get(source_id);target=inventory['objects'].get(owned['container_id'])
    if not source or not target or source['class']!='MultiSound' or target['class']!='MultiSound':
        raise ValueError('Complete original Metadata must include exact source/new MultiSound')
    if inventory['objects'].get(contract['source_evidence']['reviewed']['source_event'],{}).get('class')!='Event':
        raise ValueError('Original source Event Metadata is missing or has changed type')
    if inventory['documents'][source['file']]['attributes']['serializationModel']!=inventory['documents'][target['file']]['attributes']['serializationModel']:
        raise ValueError('Source/target serialization models differ; enum spellings cannot be inferred across models')
    for key,entity in (('event_id','Event'),('track_id','GroupTrack'),('timeline_id','Timeline')):
        if inventory['objects'].get(owned[key],{}).get('class')!=entity:
            raise ValueError('Original Metadata lacks a new parent identity/type')
    # No enum-name table: only literal source field bytes are copied/proved.
    _,text=_leaf(source,field,'property')
    if type(text) is not str or not text:raise ValueError('Existing source mode must have an explicit nonempty serialized value')
    span=_value_span(before[source['file']],source_id,field)
    literal=before[source['file']][span[2]:span[3]]
    present='property:'+field in target['fields'];old_span=None
    if present:
        _,old_text=_leaf(target,field,'property')
        if old_text==text:raise ValueError('Different runtime modes have identical serialized spelling; original baseline is unproven')
        old_span=_value_span(before[target['file']],owned['container_id'],field)
    result=dict(schema=1,kind='new_playlist_mode_metadata_prefix',initialization_sha256=contract['initialization_sha256'],
        owned_target=deepcopy(owned),pending_journal=deepcopy(journal),before_files=deepcopy(inventory['files']),
        source_id=source_id,source_file=source['file'],target_file=target['file'],field=field,
        source_literal_hex=literal.hex(),source_serialized_text=text,target_field_present=present,
        old_span=list(old_span) if old_span else None,
        enum_meanings_inferred=False,authorization_verified=False,native_qualified=False,executable=False)
    result['contract_sha256']=_hash(result);return result


def verify_new_playlist_mode_metadata(template,contract,owned,before,after,journal):
    """Complete byte conservation including opaque files and XML formatting."""
    report=dict(schema=1,metadata_prefix_verified=False,native_qualified=False,authorization_verified=False,
        executable=False,phase='compare',metadata_diff=None,raw_file_changes=[])
    try:
        diff,inventories=_compare_byte_maps(before,after);report['metadata_diff']=diff
        for path in sorted(set(before)|set(after)):
            if before.get(path)!=after.get(path):
                report['raw_file_changes'].append(dict(path=path,
                    before_hex=before[path].hex() if path in before else None,
                    after_hex=after[path].hex() if path in after else None))
        report['phase']='original_binding'
        expected=_prepare_mode_metadata(contract,owned,before,journal,inventories)
        if template!=expected:raise ValueError('Original Metadata template/preimage changed')
        if not diff['complete']:raise ValueError('After Metadata is incomplete or unparseable')
        if set(before)!=set(after):raise ValueError('Mode field stage cannot add/remove Metadata files')
        filename=template['target_file'];identifier=owned['container_id'];field=template['field']
        inventory=_complete(inventories['after']);target=inventory['objects'].get(identifier)
        if not target or target['file']!=filename or target['class']!='MultiSound':
            raise ValueError('Original new target Metadata identity/type/path changed')
        _,actual_text=_leaf(target,field,'property')
        if actual_text!=template['source_serialized_text']:
            raise ValueError('Parsed actual target property differs from original source; comments/byte matches are not field proof')
        span=_value_span(after[filename],identifier,field)
        report['phase']='exact_field_bytes'
        literal=bytes.fromhex(template['source_literal_hex'])
        if after[filename][span[2]:span[3]]!=literal:
            raise ValueError('Target serialized value differs from explicit original source spelling')
        if template['target_field_present']:
            old=template['old_span'];predicted=before[filename][:old[2]]+literal+before[filename][old[3]:]
            if after[filename]!=predicted:raise ValueError('Mode field replacement changed unrelated bytes')
        else:
            _inserted_span(before[filename],after[filename],span[0],span[1])
        if any(after[path]!=before[path] for path in before if path!=filename):
            raise ValueError('Mode stage changed another Metadata file')
        report.update(phase='complete',metadata_prefix_verified=True);return report
    except BaseException as exc:
        report['error']=dict(type=type(exc).__name__,message=str(exc))
        if not isinstance(exc,Exception):
            exc.mode_metadata_report=report;raise
        raise NewPlaylistModeMetadataError(str(exc),report) from exc
