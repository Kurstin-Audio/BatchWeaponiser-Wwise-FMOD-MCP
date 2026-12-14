"""Independent native19 weight-step DATA, not SDK ownership or permission."""
from batchweaponiser.fmod import fmod_new_playlist_member as rules
from batchweaponiser.fmod.fmod_native_birth_contract import validate_native_weights_contract,WEIGHT_STEPS
from batchweaponiser.fmod.fmod_native_support_observation import _copy,_json,_object,validate_native_support_observation

_REVIEW=rules._call_member_record_review,rules._call_member_record_review.__code__


def review_native_playlist_weight_step(before,after,*,entry,returned_identity,container_id,members,expected_identity,roles):
    contract=validate_native_weights_contract(roles.get('native_weights'),roles)
    original=_copy(entry);returned=_object(_copy(returned_identity));vector=_copy(members)
    fields={'initialization_sha256','operation_id','sequence','entry_index','step','container_id','sound_id','sound_ref',
        'weight_id','percentage','parent_observed_receipt','before'}
    if (type(original) is not dict or set(original)!=fields or original['initialization_sha256']!=roles['initialization_sha256']
            or original['operation_id']!=contract['operation_id'] or type(original['sequence']) is not int
            or not 0<=original['sequence']<len(contract['entries'])*4 or type(original['entry_index']) is not int
            or original['entry_index']!=original['sequence']//4 or original['step']!=WEIGHT_STEPS[original['sequence']%4]
            or original['container_id']!=container_id or returned['entity']!='PlayPercentage' or returned['isValid'] is not True):
        raise ValueError('Exact native weight operation/ordered step binding required')
    if (type(vector) is not list or len(vector)!=len(contract['entries'])
            or any(type(row) is not dict or set(row)!={'operation_id','sound_id'} for row in vector)
            or len({row['operation_id'] for row in vector})!=len(vector) or len({row['sound_id'] for row in vector})!=len(vector)
            or [row['operation_id'] for row in vector]!=[row['operation_id'] for row in roles['native_members']['operations']]):
        raise ValueError('Complete original native member vector required')
    desired=contract['entries'][original['entry_index']]
    sound=next((row for row in vector if 'op:'+row['operation_id']==desired['sound']),None)
    if (sound is None or original['sound_id']!=sound['sound_id'] or original['sound_ref']!=desired['sound']
            or type(original['percentage']) not in (int,float) or original['percentage']!=desired['percentage']
            or (original['weight_id'] is not None if original['sequence']%4==0 else original['weight_id']!=returned['id'])
            or _json(original['before'])!=_json(_copy(before))):
        raise ValueError('Native weight intent differs from original member/value')
    first=validate_native_support_observation(before,expected_identity=expected_identity,profile='native_playlist')
    last=validate_native_support_observation(after,expected_identity=expected_identity,profile='native_playlist')
    a,b=(item['observations']['passes'][0] for item in (first,last))
    old={row['id']:row for row in a['objects']};now={row['id']:row for row in b['objects']}
    function,code=_REVIEW
    if rules._call_member_record_review is not function or function.__code__ is not code:raise ValueError('Original weight DATA entry changed')
    proof=function(first['observations']['identity_observations'][0]['identity'],a['documents'],old,
        last['observations']['identity_observations'][0]['identity'],b['documents'],now,
        step=original['step'],container_id=container_id,sound_id=sound['sound_id'],weight_id=returned['id'],percentage=desired['percentage'])
    allowed=set();phase=original['sequence']%4
    if phase>=1:allowed.add(('owner',container_id))
    if phase>=2:allowed.add(('sound',sound['sound_id']))
    links={(key,target['id']) for key,relation in now[returned['id']]['relationships'].items() for target in relation['destinations']}
    if links!=allowed:raise ValueError('Unreviewed native weight external reference')
    if rules._call_member_record_review is not function or function.__code__ is not code:raise ValueError('Weight DATA entry changed during review')
    proof.update(kind='native-playlist-weight-step-data-v1',operation_id=contract['operation_id'],sequence=original['sequence'],
        before_observation_data_sha256=first['observation_data_sha256'],after_observation_data_sha256=last['observation_data_sha256'],
        write_hash=None,authorization_verified=False,metadata_verified=False,public_execution_qualified=False)
    return proof
