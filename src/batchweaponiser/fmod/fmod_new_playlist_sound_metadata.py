"""Exact member serialized deltas; never writes Metadata or grants ownership."""
from copy import deepcopy
from batchweaponiser.fmod.fmod_audio_consumers import _guid
from batchweaponiser.fmod.fmod_metadata_semantics import _compare_byte_maps, _compared_inventory
from batchweaponiser.fmod.fmod_creation_metadata_preservation import verify_creation_metadata_preservation
from batchweaponiser.fmod.fmod_event_placement_metadata import _fields
from batchweaponiser.fmod.fmod_instance_limit_metadata import _leaf
from batchweaponiser.fmod.fmod_new_multisound_metadata import _members,_restore_append


class NewPlaylistSoundMetadataError(ValueError):
    def __init__(self,message,details):super().__init__(message);self.details=details


def _restore_leaf(before,after,identifier,key):
    left=[v for v in _fields(before,identifier) if v['key']==key]
    right=[v for v in _fields(after,identifier) if v['key']==key]
    if len(left)>1 or len(right)!=1:raise ValueError('Unique member field byte boundary required')
    field=right[0]
    if not left:return after[:field['start']]+after[field['end']:]
    original=left[0]
    if original['children'] and len(original['children'])!=1 or len(field['children'])!=1:
        raise ValueError('Exact member leaf byte boundary required')
    if not original['children']:
        return after[:field['start']]+before[original['start']:original['end']]+after[field['end']:]
    a=original['children'][0];b=field['children'][0]
    if before[original['start']:a['value_start']]!=after[field['start']:b['value_start']] or before[a['value_end']:original['end']]!=after[b['value_end']:field['end']]:
        raise ValueError('Member field markup changed beyond leaf value')
    return after[:b['value_start']]+before[a['value_start']:a['value_end']]+after[b['value_end']:]


def verify_new_playlist_sound_metadata(before,after,*,step,container_id,sound_id,audio_id,name):
    difference,inventories=_compare_byte_maps(before,after)
    report=dict(schema=1,member_metadata_delta_verified=False,metadata_diff=difference,
        raw_file_changes=[],new_properties_qualified=False,causal_ownership_verified=False,native_qualified=False,release_authorized=False)
    try:
        for path in sorted(set(before)|set(after)):
            if before.get(path)!=after.get(path):report['raw_file_changes'].append(dict(path=path,before_hex=before[path].hex() if path in before else None,after_hex=after[path].hex() if path in after else None))
        if step not in {'create_sound','attach_sound','set_audio','set_name'}:raise ValueError('Exact fixed member Metadata step required')
        ids=(container_id,sound_id,audio_id)
        if len(set(ids))!=3 or any(_guid(v)!=v for v in ids):raise ValueError('Distinct canonical member Metadata GUIDs required')
        left=_compared_inventory(inventories,'before',before)
        right=_compared_inventory(inventories,'after',after)
        if left['problems'] or right['problems'] or not report['metadata_diff']['complete']:raise ValueError('Complete member Metadata inventory required')
        def row(rows,identifier,entity):
            value=rows['objects'].get(identifier)
            if not value or value['class']!=entity:raise ValueError('Exact serialized member role required: '+entity)
            return value
        parent=row(left,container_id,'MultiSound');sound=row(right,sound_id,'SingleSound');row(left,audio_id,'AudioFile')
        def empty(value,key):
            if _members(value,key):raise ValueError('Unexpected original member relationship: '+key)
        for key in ('audioTrack','parameter','playPercentage'):empty(sound,key)
        restored=dict(after)
        if step=='create_sound':
            if sound_id in left['objects']:raise ValueError('Original member GUID already existed')
            empty(sound,'owner');empty(sound,'audioFile')
            proof=verify_creation_metadata_preservation(before,after,[dict(id=sound_id,entity='SingleSound')])
        else:
            if set(before)!=set(after) or set(left['objects'])!=set(right['objects']):raise ValueError('Member setter changed object/file membership')
            old=row(left,sound_id,'SingleSound')
            if old['file']!=sound['file'] or parent['file']!=row(right,container_id,'MultiSound')['file']:raise ValueError('Member object serialization moved')
            def exact_one(value,key,expected):
                field,text=_leaf(value,key,'relationship')
                if field['children'][0]['tail'] is not None or text!=expected:raise ValueError('Exact serialized member relation differs: '+key)
            path=old['file']
            if step=='attach_sound':
                empty(old,'owner');exact_one(sound,'owner',container_id)
                original=_members(parent,'sounds');changed=_members(right['objects'][container_id],'sounds')
                if sound_id in original or changed!=original+[sound_id]:raise ValueError('Exact original container member append required')
                restored[path]=_restore_leaf(before[path],restored[path],sound_id,'relationship:owner')
                p=parent['file'];restored[p]=_restore_append(before[p],restored[p],container_id,'sounds')
            else:
                exact_one(old,'owner',container_id);exact_one(sound,'owner',container_id)
                if sound_id not in _members(parent,'sounds'):raise ValueError('Original reciprocal sound membership missing')
                if step=='set_audio':empty(old,'audioFile');exact_one(sound,'audioFile',audio_id);key='relationship:audioFile'
                else:
                    if type(name) is not str or not name:raise ValueError('Exact member name required')
                    field,text=_leaf(sound,'name','property')
                    if text!=name or field['children'][0]['tail'] is not None:raise ValueError('Serialized member name differs')
                    key='property:name'
                restored[path]=_restore_leaf(before[path],restored[path],sound_id,key)
            if restored!=before:raise ValueError('Member step changed unrelated original bytes')
            proof=dict(existing_metadata_preserved=True)
        report.update(member_metadata_delta_verified=True,preservation=proof);return report
    except Exception as error:
        report['error']=dict(type=type(error).__name__,message=str(error))
        if hasattr(error,'details'):report['secondary_evidence']=deepcopy(error.details)
        raise NewPlaylistSoundMetadataError(str(error),deepcopy(report)) from error
