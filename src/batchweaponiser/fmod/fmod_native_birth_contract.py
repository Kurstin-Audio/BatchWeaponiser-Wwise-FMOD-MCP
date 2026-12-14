"""Private native creation requirements, never SDK facts or permission minting.

This binds a reviewed candidate shape and independently supplied external append
grants. It does not exempt existing Metadata bytes, authorize reverse writes,
or assert that a particular Studio factory implements the candidate shape.
"""
import hashlib
import re

from batchweaponiser.fmod.fmod_native_support_observation import _copy, _identity, _json, validate_native_support_observation

ROLES = {
    'event': 'Event', 'timeline': 'Timeline', 'master_track': 'MasterTrack',
    'mixer': 'EventMixer', 'master_bus': 'EventMixerMaster', 'mixer_input': 'MixerInput',
    'automatable_properties': 'EventAutomatableProperties', 'marker_track': 'MarkerTrack',
    'master_effect_chain': 'MixerBusEffectChain', 'master_panner': 'MixerBusPanner',
    'input_effect_chain': 'MixerBusEffectChain', 'input_panner': 'MixerBusPanner',
}
_GUID = re.compile(r'\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}')
_SHA = re.compile(r'[0-9a-f]{64}')
TRACK_ROLES = {'track':'GroupTrack','mixer':'EventMixerGroup',
    'effect_chain':'MixerBusEffectChain','panner':'MixerBusPanner'}
MEMBER_STEPS=('create_sound','attach_sound','set_audio','set_name')
WEIGHT_STEPS=('create_weight','attach_weight','link_weight','set_percentage')


def validate_native_weights_contract(value,roles):
    """Complete explicit new-member vector plus independently declared coupling."""
    import math
    from batchweaponiser.fmod.fmod_playlist_weights import validate_weight_entries
    data=_copy(value);members=validate_native_members_contract(roles.get('native_members'),roles)
    if (type(data) is not dict or set(data)!={'schema','kind','operation_id','container_ref','entries','steps','parent_update','member_updates','deletions'}
            or type(data['schema']) is not int or data['schema']!=1 or data['kind']!='native_playlist_weights_requirements_v1'
            or data['container_ref']!=roles['container_ref'] or data['steps']!=list(WEIGHT_STEPS) or data['deletions']!=[]
            or data['parent_update']!=dict(field='playPercentages',child_entity='PlayPercentage')):
        raise ValueError('Exact native weight vector/steps/coupling requirements required')
    enabled=[op for op in roles['creation_plan']['operations'] if op['enabled'] is True]
    selected=[op for op in enabled if op['id']==data['operation_id']]
    if (len(selected)!=1 or selected[0]['type']!='initialize_playlist_weights' or selected[0]['data']['container']!=roles['container_ref']
            or enabled.index(selected[0])<1 or enabled[enabled.index(selected[0])-1]['id']!=members['operations'][-1]['operation_id']):
        raise ValueError('Exact native weight operation immediately after every declared member required')
    entries=validate_weight_entries(data['entries'])
    if (entries!=selected[0]['data']['entries'] or any(row['percentage']==0 and math.copysign(1,row['percentage'])<0 for row in entries)
            or {row['sound'] for row in entries}!={'op:'+row['operation_id'] for row in members['operations']}
            or data['member_updates']!=[dict(sound=row['sound'],field='playPercentage') for row in entries]
            or not any(row['ref']==roles['container_ref'] and 'PlayPercentage' in row['types'] for row in roles['creation_scope']['create_under'])):
        raise ValueError('Complete independently authorized native weights/member links required')
    return data


def validate_native_members_contract(value,roles):
    """Exact ordered existing-audio resolution, not an audio-write permission."""
    data=_copy(value)
    validate_native_container_contract(roles.get('native_container'),roles)
    if (type(data) is not dict or set(data)!={'schema','kind','container_ref','operations','deletions'}
            or type(data['schema']) is not int or data['schema']!=1 or data['kind']!='native_playlist_members_requirements_v1'
            or data['container_ref']!=roles['container_ref'] or data['deletions']!=[]
            or type(data['operations']) is not list or not 1<=len(data['operations'])<=500):
        raise ValueError('Exact bounded native member requirements required')
    enabled=[op for op in roles['creation_plan']['operations'] if op['enabled'] is True]
    selected=[op for op in enabled if op['type']=='add_playlist_single_sound' and op['data']['container']==roles['container_ref']]
    if len(selected)!=len(data['operations']):raise ValueError('Every exact enabled native member must be declared')
    if len({op['data']['name'] for op in selected})!=len(selected):raise ValueError('Native member names must be unique')
    position=next(i for i,op in enumerate(enabled) if 'op:'+op['id']==roles['container_ref'])
    if enabled[position+1:position+1+len(selected)]!=selected:
        raise ValueError('Native members must follow this container in exact plan order')
    for row,op in zip(data['operations'],selected):
        audio=row.get('audio') if type(row) is dict else None
        if (type(row) is not dict or set(row)!={'operation_id','audio','steps'} or row['operation_id']!=op['id']
                or row['steps']!=list(MEMBER_STEPS) or type(audio) is not dict or set(audio)!={'ref','id','entity'}
                or audio['ref']!=op['data']['audio_file'] or audio['entity']!='AudioFile'
                or type(audio['id']) is not str or not _GUID.fullmatch(audio['id'])
                or audio['ref'] not in roles['creation_scope']['audio_refs']):
            raise ValueError('Exact independently allowed existing native member audio/steps required')
    if not any(r['ref']==roles['container_ref'] and 'SingleSound' in r['types'] for r in roles['creation_scope']['create_under']):
        raise ValueError('Independent native member creation grant required')
    return data


def validate_native_container_contract(value, roles):
    """Exact own Track/Timeline creation; no inferred user-object authority."""
    data=_copy(value)
    expected=dict(schema=1,kind='native_container_creation_requirements_v1',event_ref=roles['event_ref'],
        track_ref=roles['target_roles']['track'],container_ref=roles['container_ref'],
        candidate_roles={'container':'MultiSound'},parent_updates=[
            dict(role='track',field='modules',child_role='container'),
            dict(role='timeline',field='modules',child_role='container')],deletions=[])
    if type(data) is not dict or data!=expected or type(data['schema']) is not int:
        raise ValueError('Exact native container roles/parent updates and empty deletion contract required')
    validate_native_track_contract(roles.get('native_track'),roles)
    if roles['native_birth']['profile']!='native_playlist':
        raise ValueError('Native container requires full playlist observation from original Event preflight')
    ops=[op for op in roles['creation_plan']['operations'] if 'op:'+op['id']==data['container_ref']]
    if (len(ops)!=1 or ops[0]['enabled'] is not True or ops[0]['type']!='add_timeline_multi_instrument'
            or ops[0]['data']['event']!=data['event_ref'] or ops[0]['data']['track']!=data['track_ref']
            or not any(row['ref']==data['track_ref'] and 'MultiSound' in row['types'] for row in roles['creation_scope']['create_under'])):
        raise ValueError('Exact independently authorized native container operation required')
    return data


def validate_native_track_contract(value, roles):
    """Exact planned new Track under this plan's native Event, not a GUID grant."""
    data=_copy(value)
    keys={'schema','kind','event_ref','track_ref','candidate_roles','output_role','parent_updates','deletions'}
    if (type(data) is not dict or set(data)!=keys or type(data['schema']) is not int or data['schema']!=1
            or data['kind']!='native_track_creation_requirements_v1' or data['event_ref']!=roles['event_ref']
            or data['track_ref']!=roles['target_roles']['track'] or data['candidate_roles']!=TRACK_ROLES
            or data['output_role']!='master_bus' or data['deletions']!=[]
            or data['parent_updates']!=[dict(role='event',field='groupTracks',child_role='track'),
                dict(role='master_bus',field='input',child_role='mixer')]):
        raise ValueError('Exact native Track roles/output/independent parent updates required')
    birth=validate_native_birth_contract(roles.get('native_birth'),roles)
    if birth['profile'] not in ('native_creation','native_playlist'):raise ValueError('Full native parent Event contract required for Track')
    ops=[op for op in roles['creation_plan']['operations'] if 'op:'+op['id']==data['track_ref'] and op['enabled'] is True]
    if (len(ops)!=1 or ops[0]['type']!='create_timeline_track' or ops[0]['data']['event']!=data['event_ref']
            or not any(row['ref']==data['event_ref'] and 'GroupTrack' in row['types'] for row in roles['creation_scope']['create_under'])):
        raise ValueError('Exact enabled native Track operation and independent creation grant required')
    return data


def native_event_preflight_digest(before, *, expected_identity, profile='native_event'):
    """Full validated semantic view; wrapper-reference diagnostics are not CAS.

    Documents, all three object reads, explicit unavailable defaults, coverage
    and independent runtime identity remain bound. No writable hash is issued.
    """
    if profile not in ('native_event', 'native_creation','native_playlist'):
        raise ValueError('Fixed complete native preflight profile required')
    data = validate_native_support_observation(before, expected_identity=expected_identity,
        profile=profile)['observations']
    view = {key: data[key] for key in ('passes', 'terminal_objects', 'coverage',
        'default_metadata_complete', 'unavailable_default_observations')}
    view['runtime_identity'] = _identity(_copy(expected_identity))
    return hashlib.sha256(_json(view).encode('ascii')).hexdigest()


def validate_native_birth_contract(value, roles):
    """Validate a Token-bound requirement; live SDK/Metadata proof is separate."""
    data = _copy(value)
    keys = {'schema', 'kind', 'profile', 'event_ref', 'candidate_roles', 'before_sha256',
        'runtime_identity', 'parent', 'output', 'append_scope', 'deletions'}
    if (type(data) is not dict or set(data) != keys or type(data['schema']) is not int
            or data['schema'] != 1 or data['kind'] != 'native_event_creation_requirements_v1'
            or data['profile'] not in ('native_event', 'native_creation','native_playlist') or data['candidate_roles'] != ROLES
            or data['event_ref'] != roles['event_ref'] or type(data['before_sha256']) is not str
            or not _SHA.fullmatch(data['before_sha256']) or data['deletions'] != []):
        raise ValueError('Exact native Event candidate, preflight and empty deletion contract required')
    identity = _identity(data['runtime_identity'])
    source = roles['source_evidence']['project_identity']
    version = re.fullmatch(r'(\d+)\.(\d+)\.(\d+)', source['studio_version'])
    if (identity['project'] != source['project_path']
            or identity['workspace'].lower() != source['workspace_id'].lower()
            or version is None or identity['version'][:3] != [int(n) for n in version.groups()]):
        raise ValueError('Native requirements differ from the reviewed source runtime')
    ops = [op for op in roles['creation_plan']['operations']
        if 'op:' + op['id'] == data['event_ref'] and op['enabled'] is True]
    if len(ops) != 1 or ops[0]['type'] != 'create_event':
        raise ValueError('One exact enabled Event operation required for native requirements')
    parent, output = data['parent'], data['output']
    for endpoint in (parent, output):
        if (type(endpoint) is not dict or set(endpoint) != {'ref', 'id', 'entity'}
                or type(endpoint['ref']) is not str or not endpoint['ref']
                or type(endpoint['id']) is not str or not _GUID.fullmatch(endpoint['id'])):
            raise ValueError('Exact independently resolved native external endpoint required')
    if (parent['ref'] != ops[0]['data']['parent_folder']
            or parent['ref'].startswith('op:')
            or parent['entity'] not in ('EventFolder', 'MasterEventFolder')
            or output['entity'] != 'MixerMaster' or parent['id'] == output['id']
            or not (parent['ref'].startswith('event:/') or parent['ref'] == parent['id'])
            or output['ref'] not in ('bus:/', output['id'])):
        raise ValueError('Exact existing native folder and root output endpoints required')
    scope = roles['creation_scope']
    if (not any(row['ref'] == parent['ref'] and 'Event' in row['types'] for row in scope['create_under'])
            or output['ref'] not in scope['buses']):
        raise ValueError('Native folder creation and output need independent common scope grants')
    # These are requested append capabilities, NOT inferred SDK inverse fields.
    # A writer must still prove exact native semantics and full physical delta.
    expected = [dict(id=parent['id'], entity=parent['entity'], field='items', child_role='event'),
        dict(id=output['id'], entity=output['entity'], field='input', child_role='mixer_input')]
    grants = data['append_scope']
    if (type(grants) is not list or len(grants) != 2
            or any(type(row) is not dict for row in grants)
            or sorted((_json(row) for row in grants)) != sorted(_json(row) for row in expected)):
        raise ValueError('Independent exact folder.items and root output.input append scope required')
    data['append_scope'] = expected
    return data
