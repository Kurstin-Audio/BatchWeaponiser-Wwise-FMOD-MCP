"""Exact new-weight byte deltas; no XML writer, ownership or Token authority."""
from copy import deepcopy
from decimal import Decimal
import math
import re
from batchweaponiser.fmod.fmod_audio_consumers import _guid
from batchweaponiser.fmod.fmod_metadata_semantics import _compare_byte_maps, _compared_inventory
from batchweaponiser.fmod.fmod_creation_metadata_preservation import verify_creation_metadata_preservation
from batchweaponiser.fmod.fmod_instance_limit_metadata import _leaf
from batchweaponiser.fmod.fmod_new_multisound_metadata import _members,_restore_append
from batchweaponiser.fmod.fmod_new_playlist_sound_metadata import _restore_leaf


class NewPlaylistWeightMetadataError(ValueError):
    def __init__(self,message,details):super().__init__(message);self.details=details


def verify_new_playlist_weight_metadata(before,after,*,step,container_id,sound_id,weight_id,percentage):
    difference,inventories=_compare_byte_maps(before,after)
    report=dict(schema=1,weight_metadata_delta_verified=False,metadata_diff=difference,
        raw_file_changes=[],new_properties_qualified=False,causal_ownership_verified=False,native_qualified=False,release_authorized=False)
    try:
        for path in sorted(set(before)|set(after)):
            if before.get(path)!=after.get(path):report['raw_file_changes'].append(dict(path=path,before_hex=before[path].hex() if path in before else None,after_hex=after[path].hex() if path in after else None))
        if step not in {'create_weight','attach_weight','link_weight','set_percentage'}:raise ValueError('Exact fixed weight Metadata step required')
        ids=(container_id,sound_id,weight_id)
        if len(set(ids))!=3 or any(_guid(v)!=v for v in ids):raise ValueError('Distinct canonical weight roles required')
        if type(percentage) not in (int,float) or not math.isfinite(percentage) or not 0<=percentage<=100 or percentage==0 and math.copysign(1,percentage)<0:
            raise ValueError('Exact finite nonnegative percentage in0..100 required')
        left=_compared_inventory(inventories,'before',before)
        right=_compared_inventory(inventories,'after',after)
        if left['problems'] or right['problems'] or not report['metadata_diff']['complete']:raise ValueError('Complete weight Metadata inventories required')
        def row(rows,identifier,entity):
            value=rows['objects'].get(identifier)
            if not value or value['class']!=entity:raise ValueError('Exact serialized weight role required: '+entity)
            return value
        def one(value,key,expected):
            if _members(value,key)!=([] if expected is None else [expected]):raise ValueError('Exact serialized reciprocal weight relation differs: '+key)
        def census(rows):
            parent=row(rows,container_id,'MultiSound');sounds=_members(parent,'sounds');weights=_members(parent,'playPercentages')
            if sound_id not in sounds:raise ValueError('Original sound membership missing')
            for identifier in sounds:
                member=row(rows,identifier,'SingleSound');one(member,'owner',container_id)
                for key in ('audioTrack','parameter'):one(member,key,None)
                linked=_members(member,'playPercentage')
                if len(linked)>1:raise ValueError('Ambiguous sound weight')
                if linked:
                    weight=row(rows,linked[0],'PlayPercentage');one(weight,'owner',container_id);one(weight,'sound',identifier)
                    if linked[0] not in weights:raise ValueError('Sound weight absent from container')
            for identifier in weights:
                weight=row(rows,identifier,'PlayPercentage');one(weight,'owner',container_id)
                targets=_members(weight,'sound')
                if len(targets)>1:raise ValueError('Ambiguous weight sound')
                if targets:
                    if targets[0] not in sounds:raise ValueError('Weight targets foreign sound')
                    one(row(rows,targets[0],'SingleSound'),'playPercentage',identifier)
            for identifier,value in rows['objects'].items():
                if value['class'] in {'SingleSound','PlayPercentage'}:
                    linked=_members(value,'owner')==[container_id]
                    if linked!=(identifier in (sounds if value['class']=='SingleSound' else weights)):raise ValueError('Hidden or missing reciprocal owner membership')
            return parent
        parent=census(left);census(right)
        old_sound=row(left,sound_id,'SingleSound');sound=row(right,sound_id,'SingleSound');weight=row(right,weight_id,'PlayPercentage')
        if old_sound['file']!=sound['file'] or parent['file']!=row(right,container_id,'MultiSound')['file']:raise ValueError('Original weight support moved serialization')
        if step=='create_weight':
            if weight_id in left['objects']:raise ValueError('Weight GUID already existed')
            one(weight,'owner',None);one(weight,'sound',None);one(old_sound,'playPercentage',None)
            proof=verify_creation_metadata_preservation(before,after,[dict(id=weight_id,entity='PlayPercentage')])
        else:
            if set(before)!=set(after) or set(left['objects'])!=set(right['objects']):raise ValueError('Weight setter changed object/file membership')
            old=row(left,weight_id,'PlayPercentage')
            if old['file']!=weight['file']:raise ValueError('Weight serialization moved')
            restored=dict(after)
            def restore(identifier,key):
                path=left['objects'][identifier]['file'];restored[path]=_restore_leaf(before[path],restored[path],identifier,key)
            if step=='attach_weight':
                one(old,'owner',None);one(weight,'owner',container_id);one(old,'sound',None);one(weight,'sound',None)
                one(old_sound,'playPercentage',None);one(sound,'playPercentage',None)
                original=_members(parent,'playPercentages');changed=_members(right['objects'][container_id],'playPercentages')
                if weight_id in original or changed!=original+[weight_id]:raise ValueError('Exact weight membership append required')
                restore(weight_id,'relationship:owner');path=parent['file']
                restored[path]=_restore_append(before[path],restored[path],container_id,'playPercentages')
            elif step=='link_weight':
                one(old,'owner',container_id);one(weight,'owner',container_id);one(old,'sound',None);one(weight,'sound',sound_id)
                one(old_sound,'playPercentage',None);one(sound,'playPercentage',weight_id)
                restore(weight_id,'relationship:sound');restore(sound_id,'relationship:playPercentage')
            else:
                one(old,'owner',container_id);one(old,'sound',sound_id);one(old_sound,'playPercentage',weight_id)
                field,text=_leaf(weight,'percentage','property')
                if (field['children'][0]['tail'] is not None or type(text) is not str or
                        not re.fullmatch(r'-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?',text) or
                        Decimal(text)!=Decimal(str(percentage)) or Decimal(text).is_signed() and Decimal(text)==0):
                    raise ValueError('Exact serialized percentage differs')
                restore(weight_id,'property:percentage')
            if restored!=before:raise ValueError('Weight step changed unrelated original bytes')
            proof=dict(existing_metadata_preserved=True)
        report.update(weight_metadata_delta_verified=True,preservation=proof);return report
    except Exception as error:
        report['error']=dict(type=type(error).__name__,message=str(error))
        if hasattr(error,'details'):report['secondary_evidence']=deepcopy(error.details)
        raise NewPlaylistWeightMetadataError(str(error),deepcopy(report)) from error
