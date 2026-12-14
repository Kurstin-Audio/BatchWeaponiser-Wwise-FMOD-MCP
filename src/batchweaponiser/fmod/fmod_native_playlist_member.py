"""Native19 complete observations, sharing only pure member delta mathematics."""
from batchweaponiser.fmod import fmod_new_playlist_member as rules
from batchweaponiser.fmod.fmod_native_birth_contract import validate_native_members_contract,MEMBER_STEPS
from batchweaponiser.fmod.fmod_native_support_observation import _copy,_json,_object,validate_native_support_observation

_REVIEW=(rules._call_member_record_review,rules._call_member_record_review.__code__)


def review_native_playlist_member_step(before,after,*,entry,returned_identity,container_id,expected_identity,roles):
    contract=validate_native_members_contract(roles.get('native_members'),roles)
    intent=_copy(entry);returned=_object(_copy(returned_identity))
    required={'initialization_sha256','operation_id','sequence','step','container_id','sound_id','audio_id',
        'audio_ref','name','parent_observed_receipt','before'}
    if type(intent) is not dict or set(intent)!=required or intent['initialization_sha256']!=roles['initialization_sha256']:
        raise ValueError('Exact native member intent binding required')
    spec=next((row for row in contract['operations'] if row['operation_id']==intent['operation_id']),None)
    op=next((op for op in roles['creation_plan']['operations'] if op['id']==intent['operation_id']),None)
    sequence=intent['sequence']
    if (spec is None or op is None or type(sequence) is not int or not 0<=sequence<4 or intent['step']!=MEMBER_STEPS[sequence]
            or intent['container_id']!=container_id or intent['audio_id']!=spec['audio']['id'] or intent['audio_ref']!=spec['audio']['ref']
            or intent['name']!=op['data']['name'] or returned['entity']!='SingleSound' or returned['isValid'] is not True
            or (intent['sound_id'] is not None if sequence==0 else intent['sound_id']!=returned['id'])
            or _json(intent['before'])!=_json(_copy(before))):
        raise ValueError('Exact ordered native member role/audio/step required')
    first=validate_native_support_observation(before,expected_identity=expected_identity,profile='native_playlist')
    last=validate_native_support_observation(after,expected_identity=expected_identity,profile='native_playlist')
    a,b=(item['observations']['passes'][0] for item in (first,last))
    old={row['id']:row for row in a['objects']};now={row['id']:row for row in b['objects']}
    fn,code=_REVIEW
    if rules._call_member_record_review is not fn or fn.__code__ is not code:raise ValueError('Original shared member DATA entry changed')
    result=fn(first['observations']['identity_observations'][0]['identity'],a['documents'],old,
        last['observations']['identity_observations'][0]['identity'],b['documents'],now,
        step=intent['step'],container_id=container_id,sound_id=returned['id'],audio_id=spec['audio']['id'],name=intent['name'])
    permitted=set()
    if sequence>=1:permitted.add(('owner',container_id))
    if sequence>=2:permitted.add(('audioFile',spec['audio']['id']))
    external={(key,target['id']) for key,relation in now[returned['id']]['relationships'].items()
        for target in relation['destinations']}
    if external!=permitted:raise ValueError('Unreviewed native member external relationship')
    if rules._call_member_record_review is not fn or fn.__code__ is not code:raise ValueError('Shared member DATA entry changed during review')
    result.update(kind='native-playlist-member-step-data-v1',operation_id=op['id'],sequence=sequence,
        before_observation_data_sha256=first['observation_data_sha256'],after_observation_data_sha256=last['observation_data_sha256'],
        write_hash=None,authorization_verified=False,metadata_verified=False,public_execution_qualified=False)
    return result
