"""Independent covered container delta, not original SDK ownership or admission."""
from copy import deepcopy
from batchweaponiser.fmod.fmod_event_support_birth import _covered
from batchweaponiser.fmod.fmod_scalars import _json
from batchweaponiser.fmod.fmod_audio_consumers import _guid


def review_new_multisound_birth(before,after,event_id,track_id,timeline_id,sound_id,start,length):
    identity,docs,old=_covered(before,container=True);now,nowdocs,new=_covered(after,container=True)
    if _json(identity)!=_json(now) or docs!=nowdocs or set(new)-set(old)!={sound_id} or _guid(sound_id)!=sound_id:
        raise ValueError('Original container identity/schema and one new MultiSound required')
    sound=new.get(sound_id)
    if not sound or sound['entity']!='MultiSound' or sound['isValid'] is not True:
        raise ValueError('Exact live new MultiSound required')
    roles=((event_id,'Event'),(track_id,'GroupTrack'),(timeline_id,'Timeline'))
    if len({event_id,track_id,timeline_id,sound_id})!=4:
        raise ValueError('Distinct original container support roles required')
    for identifier,entity in roles:
        if old.get(identifier,{}).get('entity')!=entity or old[identifier]['isValid'] is not True:
            raise ValueError('Original live container support role missing')
    def one(row,key,identifier,entity):
        literal={'id':identifier,'entity':entity,'isValid':True};relation=row['relationships'].get(key)
        if relation!={'cardinality':'ToOne','destinations':[literal],'direct':literal}:
            raise ValueError('Exact container reciprocal link differs: '+key)
    one(old[event_id],'timeline',timeline_id,'Timeline');one(old[track_id],'event',event_id,'Event')
    one(old[timeline_id],'event',event_id,'Event')
    literal={'id':sound_id,'entity':'MultiSound','isValid':True}
    for identifier,row in old.items():
        expected=deepcopy(row)
        if identifier in (track_id,timeline_id):
            relation=expected['relationships'].get('modules')
            if not relation or relation['cardinality']!='ToMany':
                raise ValueError('Original typed Track/Timeline modules required')
            relation['destinations'].append(literal);relation['direct'].append(deepcopy(literal))
            if not relation['ordered']:
                relation['destinations'].sort(key=lambda row:row['id']);relation['direct'].sort(key=lambda row:row['id'])
        if _json(new.get(identifier))!=_json(expected):
            raise ValueError('Unreviewed existing container prefix collateral')
    one(sound,'audioTrack',track_id,'GroupTrack');one(sound,'parameter',timeline_id,'Timeline')
    for key in ('owner','scattererOwner','playPercentage'):
        if sound['relationships'].get(key)!={'cardinality':'ToOne','destinations':[],'direct':None}:
            raise ValueError('New top-level container has an unexpected owner/weight')
    for key in ('sounds','playPercentages'):
        relation=sound['relationships'].get(key)
        if (not relation or relation['cardinality']!='ToMany' or relation['destinations'] or relation['direct']):
            raise ValueError('New container must have empty playlist membership')
    for key,value in (('start',start),('length',length)):
        prop=sound['properties'].get(key)
        if type(value) not in (int,float) or not prop or prop['value']!=value or prop['direct']!=value:
            raise ValueError('New container position differs: '+key)
    import math
    if not math.isfinite(start) or start<0 or not math.isfinite(length) or length<=0:
        raise ValueError('Exact finite container position required')
    for key in ('playlistMode','playbackMode'):
        prop=sound['properties'].get(key)
        if not prop or type(prop['value']) not in (int,float) or not math.isfinite(prop['value']):
            raise ValueError('New container native mode value unreadable')
    return dict(schema=1,covered_container_delta_verified=True,created_records=[{'id':sound_id,'entity':'MultiSound'}],
        original_modes={key:sound['properties'][key]['value'] for key in ('playlistMode','playbackMode')},
        causal_ownership_verified=False,native_qualified=False,release_authorized=False)
