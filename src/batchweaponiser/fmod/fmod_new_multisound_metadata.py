"""Pure exact container birth bytes. Never writes XML or grants SDK authority."""
from copy import deepcopy
from decimal import Decimal
import math
import re
from batchweaponiser.fmod.fmod_audio_consumers import _guid
from batchweaponiser.fmod.fmod_metadata_semantics import _compare_byte_maps, _compared_inventory
from batchweaponiser.fmod.fmod_creation_metadata_preservation import verify_creation_metadata_preservation
from batchweaponiser.fmod.fmod_event_placement_metadata import _fields
from batchweaponiser.fmod.fmod_instance_limit_metadata import _inserted_span, _leaf


class NewMultiSoundMetadataError(ValueError):
    def __init__(self,message,details):
        super().__init__(message);self.details=details


def _members(row,key):
    field=row['fields'].get('relationship:'+key)
    if field is None:return []
    if field['attributes']!={'name':key} or field['text'] is not None:
        raise ValueError('Exact serialized container membership required: '+key)
    values=[]
    for child in field['children']:
        if (child['tag']!='destination' or child['attributes'] or child['children']
                or child['tail'] is not None or _guid(child['text'])!=child['text']):
            raise ValueError('Exact canonical container destination required')
        values.append(child['text'])
    if len(set(values))!=len(values):raise ValueError('Duplicate container destinations')
    return values


def _restore_append(before,after,identifier,key):
    left=[row for row in _fields(before,identifier) if row['key']=='relationship:'+key]
    right=[row for row in _fields(after,identifier) if row['key']=='relationship:'+key]
    if len(right)!=1 or len(left)>1:raise ValueError('Unique container append byte boundary required')
    field=right[0]
    if left:
        original=left[0];child=field['children'][-1]
        old=before[original['start']:original['end']];new=after[field['start']:field['end']]
        _inserted_span(old,new,child['start']-field['start'],child['end']-field['start'])
        return after[:field['start']]+old+after[field['end']:]
    return after[:field['start']]+after[field['end']:]


def verify_new_multisound_metadata(before,after,event_id,track_id,timeline_id,records,start,length,modes):
    """One recorded MultiSound, two exact inverse appends, all original bytes."""
    difference,inventories=_compare_byte_maps(before,after)
    report=dict(schema=1,container_metadata_delta_verified=False,
        metadata_diff=difference,raw_file_changes=[],
        new_properties_qualified=False,causal_ownership_verified=False,
        native_qualified=False,authorization_verified=False,release_authorized=False)
    try:
        for path in sorted(set(before)|set(after)):
            if before.get(path)!=after.get(path):report['raw_file_changes'].append(dict(path=path,
                before_hex=before[path].hex() if path in before else None,
                after_hex=after[path].hex() if path in after else None))
        if (type(records) is not list or len(records)!=1 or type(records[0]) is not dict
                or set(records[0])!={'id','entity'} or records[0]['entity']!='MultiSound'
                or type(modes) is not dict or set(modes)!={'playlistMode','playbackMode'}):
            raise ValueError('Exact original container record/native mode values required')
        sound_id=records[0]['id'];ids=(event_id,track_id,timeline_id,sound_id)
        if len(set(ids))!=4 or any(_guid(value)!=value for value in ids):
            raise ValueError('Distinct canonical original container identities required')
        values=dict(start=start,length=length,**modes)
        if (any(type(v) not in (int,float) or not math.isfinite(v) for v in values.values()) or start<0 or length<=0):
            raise ValueError('Exact finite original container scalar values required')
        left=_compared_inventory(inventories,'before',before)
        right=_compared_inventory(inventories,'after',after)
        if left['problems'] or right['problems'] or not report['metadata_diff']['complete']:
            raise ValueError('Complete original container Metadata inventories required')
        rows={}
        for identifier,entity in ((event_id,'Event'),(track_id,'GroupTrack'),(timeline_id,'Timeline')):
            old=left['objects'].get(identifier);new=right['objects'].get(identifier)
            if not old or not new or old['class']!=entity or new['class']!=entity or old['file']!=new['file']:
                raise ValueError('Original container support serialization required')
            rows[identifier]=old
        def one(row,key,expected):
            field,text=_leaf(row,key,'relationship')
            if field['children'][0]['tail'] is not None or text!=expected:
                raise ValueError('Serialized container reciprocal link differs: '+key)
        one(rows[event_id],'timeline',timeline_id);one(rows[track_id],'event',event_id);one(rows[timeline_id],'event',event_id)
        if track_id not in _members(rows[event_id],'groupTracks'):
            raise ValueError('Original Event does not contain exact Track')
        if sound_id in left['objects'] or right['objects'].get(sound_id,{}).get('class')!='MultiSound':
            raise ValueError('Exact newly recorded MultiSound required')
        sound=right['objects'][sound_id];one(sound,'audioTrack',track_id);one(sound,'parameter',timeline_id)
        for key in ('sounds','playPercentages','owner','scattererOwner','playPercentage'):
            if _members(sound,key):raise ValueError('New container has unexpected membership/owner: '+key)
        for key,value in values.items():
            field,text=_leaf(sound,key,'property')
            if (field['children'][0]['tail'] is not None or type(text) is not str
                    or not re.fullmatch(r'-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?',text)
                    or Decimal(text)!=Decimal(str(value)) or Decimal(text).is_signed() and Decimal(text)==0):
                raise ValueError('Serialized new container scalar differs: '+key)
        restored=dict(after)
        for identifier in (track_id,timeline_id):
            original=_members(rows[identifier],'modules');changed=_members(right['objects'][identifier],'modules')
            if sound_id in original or changed!=original+[sound_id]:
                raise ValueError('Only exact ordered Track/Timeline module append permitted')
            path=rows[identifier]['file']
            restored[path]=_restore_append(before[path],restored[path],identifier,'modules')
        proof=verify_creation_metadata_preservation(before,restored,records)
        report.update(container_metadata_delta_verified=True,preservation=proof);return report
    except Exception as error:
        report['error']=dict(type=type(error).__name__,message=str(error))
        if hasattr(error,'details'):report['secondary_evidence']=deepcopy(error.details)
        raise NewMultiSoundMetadataError(str(error),deepcopy(report)) from error
