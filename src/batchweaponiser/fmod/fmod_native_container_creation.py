"""Independent complete native MultiSound DATA delta; never SDK ownership."""
import math

from batchweaponiser.fmod.fmod_native_birth_contract import validate_native_container_contract
from batchweaponiser.fmod.fmod_native_support_observation import _copy,_json,_object,validate_native_support_observation
from batchweaponiser.fmod.fmod_native_track_creation import review_native_track_creation_data
from batchweaponiser.fmod.fmod_native_event_birth_intent import _stable_view


def review_native_container_creation_data(before,after,*,returned_identity,parent_track_observation,
        parent_event_observation,expected_identity,roles):
    bound=validate_native_container_contract(roles.get('native_container'),roles)
    parent=_copy(parent_track_observation)
    parent_review=review_native_track_creation_data(parent['before'],parent['after'],returned_identity=parent['returned_identity'],
        parent_observation=parent_event_observation,expected_identity=expected_identity,roles=roles)
    original=validate_native_support_observation(before,expected_identity=expected_identity,profile='native_playlist')
    current=validate_native_support_observation(after,expected_identity=expected_identity,profile='native_playlist')
    if _json(_stable_view(original['observations']))!=_json(_stable_view(parent['after'])):
        raise ValueError('Native container before differs from completed Track')
    first,last=(item['observations']['passes'][0] for item in (original,current))
    old={row['id']:row for row in first['objects']};now={row['id']:row for row in last['objects']}
    returned=_object(_copy(returned_identity));identifier=returned['id']
    if (first['documents']!=last['documents'] or returned['entity']!='MultiSound' or returned['isValid'] is not True
            or identifier in old or set(now)-set(old)!={identifier}):
        raise ValueError('Exactly one new live native MultiSound and unchanged schema required')
    sound=now.get(identifier)
    if sound is None or returned!={key:sound[key] for key in ('id','entity','isValid')}:
        raise ValueError('Native MultiSound return differs from complete census')
    event_id=parent_review['parent_event_id'];track_id=parent_review['created_records'][0]['id']
    event=old[event_id];relation=event['relationships'].get('timeline')
    if not relation or relation['cardinality']!='ToOne' or len(relation['destinations'])!=1:
        raise ValueError('Original Event timeline unavailable for container')
    timeline_id=relation['destinations'][0]['id']
    def one(row,field,target,entity):
        literal=dict(id=target,entity=entity,isValid=True)
        if row['relationships'].get(field)!=dict(cardinality='ToOne',destinations=[literal],direct=literal):
            raise ValueError('Exact native container link differs: '+field)
    one(old[track_id],'event',event_id,'Event');one(old[timeline_id],'event',event_id,'Event')
    one(sound,'audioTrack',track_id,'GroupTrack');one(sound,'parameter',timeline_id,'Timeline')
    for key in ('owner','scattererOwner','playPercentage'):
        if sound['relationships'].get(key)!=dict(cardinality='ToOne',destinations=[],direct=None):
            raise ValueError('New native container has nonempty owner/weight')
    for key in ('sounds','playPercentages'):
        rel=sound['relationships'].get(key)
        if not rel or rel['cardinality']!='ToMany' or rel['destinations'] or rel['direct']:
            raise ValueError('Native container membership must start empty')
    operation=next(op for op in roles['creation_plan']['operations'] if 'op:'+op['id']==bound['container_ref'])
    modes={}
    for key in ('start','length','playlistMode','playbackMode'):
        prop=sound['properties'].get(key);value=prop and prop['value']
        if type(value) not in (int,float) or not math.isfinite(value):
            raise ValueError('Exact finite native container scalar required: '+key)
        if key in ('start','length'):
            expected=operation['data'][key+'_seconds']
            if type(expected) not in (int,float) or value!=expected or key=='start' and value<0 or key=='length' and value<=0:
                raise ValueError('Native container placement differs from plan')
        else:modes[key]=value
    literal=dict(returned);appends=[]
    for key,row in old.items():
        expected=_copy(row)
        if key in (track_id,timeline_id):
            rel=expected['relationships'].get('modules')
            if not rel or rel['cardinality']!='ToMany' or any(t['id']==identifier for t in rel['destinations']):
                raise ValueError('Exact native Track/Timeline module append slot required')
            for representation in ('destinations','direct'):
                rel[representation].append(_copy(literal))
                if not rel['ordered']:rel[representation].sort(key=lambda t:t['id'])
            appends.append(dict(id=key,field='modules',child_id=identifier))
        if key not in now or _json(now[key])!=_json(expected):
            raise ValueError('Unreviewed native container old object change')
    external={(field,target['id']) for field,rel in sound['relationships'].items() for target in rel['destinations']}
    if external!={('audioTrack',track_id),('parameter',timeline_id)}:
        raise ValueError('Unreviewed native container external link')
    return dict(schema=1,kind='native-container-created-data-v1',covered_birth_delta_verified=True,
        created_records=[dict(id=identifier,entity='MultiSound')],original_modes=modes,
        event_id=event_id,track_id=track_id,timeline_id=timeline_id,observed_parent_appends=appends,
        before_observation_data_sha256=original['observation_data_sha256'],after_observation_data_sha256=current['observation_data_sha256'],
        write_hash=None,original_factory_return_verified=False,causal_creation_verified=False,authorization_verified=False,
        metadata_verified=False,native_qualified=False,public_execution_qualified=False,rollback_authorized=False,release_authorized=False)
