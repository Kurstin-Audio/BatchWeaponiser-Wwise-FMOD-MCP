"""Original journal-bound native container intent/result and parent lineage."""
from batchweaponiser.fmod.fmod_native_birth_contract import validate_native_container_contract
from batchweaponiser.fmod.fmod_native_support_observation import _copy,_json,validate_native_support_observation
from batchweaponiser.fmod.fmod_native_event_birth_intent import _stable_view
from batchweaponiser.fmod.fmod_native_track_intent import verify_native_track_observation
from batchweaponiser.fmod.fmod_native_container_creation import review_native_container_creation_data
from batchweaponiser.fmod.fmod_new_playlist_mode_journal import NewPlaylistModeJournal


def _original(journal,intent,*,parent_record,parent_receipt,event_record,event_receipt,expected_identity):
    if type(journal) is not NewPlaylistModeJournal or journal.failed:
        raise ValueError('Original healthy native container journal required')
    journal._guard();bound=validate_native_container_contract(journal.contract.get('native_container'),journal.contract)
    original,parent=_copy(intent),_copy(parent_record)
    if type(parent) is not dict or set(parent)!={'intent_receipt','observed','independent'}:
        raise ValueError('Exact completed native Track record required')
    journal.verify(parent_receipt,stage='track_birth_observed',value=parent)
    independent=verify_native_track_observation(journal,parent['intent_receipt'],parent['observed']['intent'],parent['observed'],
        parent_record=event_record,parent_receipt=event_receipt,expected_identity=expected_identity)
    if _json(independent)!=_json(parent['independent']):raise ValueError('Native container parent independent review changed')
    op=next(op for op in journal.contract['creation_plan']['operations'] if 'op:'+op['id']==bound['container_ref'])
    timeline_id=event_record['independent']['created_records'][1]['id']
    if (type(original) is not dict or set(original)!={'initialization_sha256','operation_id','event_id','track_id','timeline_id',
                'start_seconds','length_seconds','parent_observed_receipt','before'}
            or original['initialization_sha256']!=journal.expected or original['operation_id']!=op['id']
            or original['event_id']!=independent['parent_event_id'] or original['track_id']!=independent['created_records'][0]['id']
            or original['timeline_id']!=timeline_id or _json(original['parent_observed_receipt'])!=_json(_copy(parent_receipt))
            or any(type(original[key]) not in (int,float) or original[key]!=op['data'][key] for key in ('start_seconds','length_seconds'))):
        raise ValueError('Exact native container operation/placement/parent receipt binding required')
    validate_native_support_observation(original['before'],expected_identity=expected_identity,profile='native_playlist')
    if _json(_stable_view(original['before']))!=_json(_stable_view(parent['observed']['after'])):
        raise ValueError('Native container before differs from original completed Track')
    journal._guard();return original


def publish_native_container_intent(journal,intent,**lineage):
    original=_original(journal,intent,**lineage);receipt=journal.append('container_birth_intent',original)
    verify_native_container_intent(journal,receipt,intent,**lineage);return receipt


def verify_native_container_intent(journal,receipt,intent,**lineage):
    retained=_copy(lineage);original=_original(journal,intent,**lineage)
    journal.verify(receipt,stage='container_birth_intent',value=original)
    if _json(_copy(intent))!=_json(original) or _json(_copy(lineage))!=_json(retained):
        raise ValueError('Native container intent/lineage changed during verification')
    return True


def verify_native_container_observation(journal,receipt,intent,observed,**lineage):
    retained=_copy(lineage)
    verify_native_container_intent(journal,receipt,intent,**lineage)
    original,data=_copy(intent),_copy(observed)
    positive={'attempted','writes_may_have_applied'}
    negative={'failed','state_uncertain','causal_creation_verified','authorization_verified','metadata_verified',
        'rollback_authorized','native_qualified','public_execution_qualified','release_authorized'}
    keys={'schema','kind','phase','returned_identity','before','after','intent','accepted','partial_captures','write_hash'}|positive|negative
    if (type(data) is not dict or set(data)!=keys or type(data['schema']) is not int or data['schema']!=1
            or data['kind']!='native-container-creation-observation-v1' or data['phase']!='observed' or data['write_hash'] is not None
            or any(data[key] is not True for key in positive) or any(data[key] is not False for key in negative)
            or _json(data['intent'])!=_json(original) or _json(data['accepted'])!=_json(_copy(receipt))
            or _json(data['before'])!=_json(original['before'])):
        raise ValueError('Exact complete non-authorizing native container result required')
    captures=data['partial_captures']
    if type(captures) is not list or len(captures)!=3:raise ValueError('All native container prepare/imminent/after frames required')
    for frame in captures:validate_native_support_observation(frame,expected_identity=lineage['expected_identity'],profile='native_playlist')
    if (_json(captures[0])!=_json(data['before']) or _json(captures[-1])!=_json(data['after'])
            or _json(_stable_view(captures[0]))!=_json(_stable_view(captures[1]))):
        raise ValueError('Native container imminent CAS/result differs')
    independent=review_native_container_creation_data(data['before'],data['after'],returned_identity=data['returned_identity'],
        parent_track_observation=lineage['parent_record']['observed'],parent_event_observation=lineage['event_record']['observed'],
        expected_identity=lineage['expected_identity'],roles=journal.contract)
    verify_native_container_intent(journal,receipt,intent,**lineage)
    if _json(_copy(observed))!=_json(data) or _json(_copy(lineage))!=_json(retained):
        raise ValueError('Native container result/lineage changed during verification')
    return independent
