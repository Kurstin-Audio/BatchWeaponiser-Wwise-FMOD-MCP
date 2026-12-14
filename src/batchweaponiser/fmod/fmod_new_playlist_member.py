"""Exact independent member-step deltas. Never SDK ownership or write authority."""
from copy import deepcopy
import math
from batchweaponiser.fmod.fmod_event_support_birth import _covered
from batchweaponiser.fmod.fmod_scalars import _json
from batchweaponiser.fmod.fmod_audio_consumers import _guid

STEPS=frozenset({'create_sound','attach_sound','set_audio','set_name','create_weight',
    'attach_weight','link_weight','set_percentage'})


def review_new_playlist_member_step(before,after,*,step,container_id,sound_id,
        audio_id=None,weight_id=None,name=None,percentage=None):
    if step not in STEPS:raise ValueError('Unknown fixed playlist member step')
    identity,docs,old=_covered(before,playlist=True);now,nowdocs,new=_covered(after,playlist=True)
    function,code=_MEMBER_RECORD_REVIEW
    if _review_playlist_member_records is not function or function.__code__ is not code:
        raise ValueError('Original complete member DATA review changed')
    result=function(identity,docs,old,now,nowdocs,new,step=step,
        container_id=container_id,sound_id=sound_id,audio_id=audio_id,weight_id=weight_id,name=name,percentage=percentage)
    if _review_playlist_member_records is not function or function.__code__ is not code:
        raise ValueError('Original member DATA review changed during verification')
    return result


def _review_playlist_member_records(identity,docs,old,now,nowdocs,new,*,step,container_id,sound_id,
        audio_id=None,weight_id=None,name=None,percentage=None):
    """Literal DATA only. Parsing/provenance remain caller-specific and strict."""
    if step not in STEPS:raise ValueError('Unknown fixed playlist member step')
    if _json(identity)!=_json(now) or docs!=nowdocs:raise ValueError('Member runtime/schema changed')
    ids=[container_id,sound_id]+([audio_id] if audio_id is not None else [])+([weight_id] if weight_id is not None else [])
    if any(_guid(v)!=v for v in ids) or len(set(ids))!=len(ids):raise ValueError('Exact distinct member role GUIDs required')
    expected=deepcopy(old)
    def live(rows,identifier,entity):
        row=rows.get(identifier)
        if not row or row['entity']!=entity or row['isValid'] is not True:raise ValueError('Exact live member role required: '+entity)
        return row
    def literal(identifier,entity):return dict(id=identifier,entity=entity,isValid=True)
    def one(row,key,identifier=None,entity=None):
        wanted=[] if identifier is None else [literal(identifier,entity)]
        if row['relationships'].get(key)!=dict(cardinality='ToOne',destinations=wanted,direct=wanted[0] if wanted else None):
            raise ValueError('Exact member reciprocal relationship required: '+key)
    def set_one(row,key,identifier,entity):
        one(row,key);value=literal(identifier,entity)
        row['relationships'][key]=dict(cardinality='ToOne',destinations=[value],direct=deepcopy(value))
    def append(row,key,identifier,entity):
        relation=row['relationships'].get(key)
        if not relation or relation['cardinality']!='ToMany' or any(v['id']==identifier for v in relation['destinations']):
            raise ValueError('Original unique typed member list required: '+key)
        value=literal(identifier,entity);relation['destinations'].append(value);relation['direct'].append(deepcopy(value))
        if not relation['ordered']:
            relation['destinations'].sort(key=lambda v:v['id']);relation['direct'].sort(key=lambda v:v['id'])
    def scalar(row,key,value):
        prop=row['properties'].get(key)
        if prop is None:raise ValueError('Declared original member property required: '+key)
        prop['value']=value;prop['direct']=value
    parent=live(expected,container_id,'MultiSound')
    def members(rows):
        parent=live(rows,container_id,'MultiSound');sounds=parent['relationships'].get('sounds');weights=parent['relationships'].get('playPercentages')
        if any(not rel or rel['cardinality']!='ToMany' for rel in (sounds,weights)):raise ValueError('Complete typed playlist membership required')
        sound_ids=[v['id'] for v in sounds['destinations']];weight_ids=[v['id'] for v in weights['destinations']]
        if len(set(sound_ids))!=len(sound_ids) or len(set(weight_ids))!=len(weight_ids):raise ValueError('Duplicate playlist membership')
        for identifier,row in rows.items():
            if row['entity'] not in {'SingleSound','PlayPercentage'}:continue
            owner=row['relationships'].get('owner')
            if not owner or owner['cardinality']!='ToOne':raise ValueError('Declared member owner required')
            linked=owner['direct'] is not None and owner['direct']['id']==container_id
            if linked!=(identifier in (sound_ids if row['entity']=='SingleSound' else weight_ids)):
                raise ValueError('Existing playlist membership/owner mismatch')
        for identifier in sound_ids:
            row=live(rows,identifier,'SingleSound');one(row,'owner',container_id,'MultiSound');one(row,'audioTrack');one(row,'parameter')
        for identifier in weight_ids:one(live(rows,identifier,'PlayPercentage'),'owner',container_id,'MultiSound')
    members(old)
    if step in {'create_sound','create_weight'}:
        identifier,entity=(sound_id,'SingleSound') if step=='create_sound' else (weight_id,'PlayPercentage')
        if identifier is None or identifier in old or set(new)-set(old)!={identifier}:
            raise ValueError('Exactly one original new member identity required')
        row=deepcopy(live(new,identifier,entity))
        for key in (('owner','audioTrack','parameter','audioFile','playPercentage') if entity=='SingleSound' else ('owner','sound')):one(row,key)
        expected[identifier]=row
        if entity=='PlayPercentage':
            sound=live(expected,sound_id,'SingleSound');one(sound,'owner',container_id,'MultiSound');one(sound,'playPercentage')
    else:
        sound=live(expected,sound_id,'SingleSound')
        one(sound,'audioTrack');one(sound,'parameter')
        if step=='attach_sound':set_one(sound,'owner',container_id,'MultiSound');append(parent,'sounds',sound_id,'SingleSound')
        else:
            one(sound,'owner',container_id,'MultiSound')
            if step=='set_audio':
                live(expected,audio_id,'AudioFile');set_one(sound,'audioFile',audio_id,'AudioFile')
            elif step=='set_name':
                if type(name) is not str or not name or len(name)>255 or any(c in name for c in '/\\\x00\r\n'):raise ValueError('Exact valid member name required')
                scalar(sound,'name',name)
            else:
                weight=live(expected,weight_id,'PlayPercentage')
                if step=='attach_weight':
                    one(weight,'sound');one(sound,'playPercentage');set_one(weight,'owner',container_id,'MultiSound');append(parent,'playPercentages',weight_id,'PlayPercentage')
                elif step=='link_weight':
                    one(weight,'owner',container_id,'MultiSound');set_one(weight,'sound',sound_id,'SingleSound');set_one(sound,'playPercentage',weight_id,'PlayPercentage')
                else:
                    one(weight,'owner',container_id,'MultiSound');one(weight,'sound',sound_id,'SingleSound');one(sound,'playPercentage',weight_id,'PlayPercentage')
                    if type(percentage) not in (int,float) or not math.isfinite(percentage) or not 0<=percentage<=100:raise ValueError('Exact finite percentage in0..100 required')
                    scalar(weight,'percentage',percentage)
    if _json(new)!=_json(expected):raise ValueError('Unreviewed playlist member step/collateral')
    members(new)
    return dict(schema=1,step=step,covered_member_delta_verified=True,
        created_records=[dict(id=identifier,entity=entity)] if step in {'create_sound','create_weight'} else [],
        causal_ownership_verified=False,native_qualified=False,release_authorized=False)


_MEMBER_RECORD_REVIEW=(_review_playlist_member_records,_review_playlist_member_records.__code__)


def _call_member_record_review(*args,**kwargs):
    function,code=_MEMBER_RECORD_REVIEW
    if _review_playlist_member_records is not function or function.__code__ is not code:
        raise ValueError('Original complete member DATA review changed')
    result=function(*args,**kwargs)
    if _review_playlist_member_records is not function or function.__code__ is not code:
        raise ValueError('Original member DATA review changed during verification')
    return result
