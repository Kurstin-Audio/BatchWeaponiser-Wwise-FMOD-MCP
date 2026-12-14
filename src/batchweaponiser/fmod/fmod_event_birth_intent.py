"""Complete original Event birth intent records, not SDK permission or ownership."""
from copy import deepcopy
import re
from batchweaponiser.fmod.fmod_event_support_birth import _covered
from batchweaponiser.fmod.fmod_new_playlist_mode_journal import NewPlaylistModeJournal
from batchweaponiser.fmod.fmod_scalars import _json


def _original(journal,intent):
    if type(journal) is not NewPlaylistModeJournal or journal.failed:
        raise ValueError('Original mode journal required for Event birth intent')
    if 'native_mode' in journal.contract:
        raise ValueError('Native mode source preflight cannot use legacy raw Event intent')
    if (type(intent) is not dict or set(intent)!={'initialization_sha256','operation_id','before'}
            or intent['initialization_sha256']!=journal.expected
            or 'op:'+str(intent['operation_id'])!=journal.contract['event_ref']):
        raise ValueError('Exact original target Event operation and initialization binding required')
    identity,_,_=_covered(intent['before']);source=journal.contract['source_evidence']['project_identity']
    version=re.fullmatch(r'(\d+)\.(\d+)\.(\d+)',source['studio_version'])
    if (identity['project']!=source['project_path'] or identity['workspace'].lower()!=source['workspace_id']
            or version is None or identity['version'][:3]!=[int(value) for value in version.groups()]):
        raise ValueError('Original project/workspace/version differs from bound creation source')
    journal._guard();return deepcopy(intent)


def publish_event_birth_intent(journal,intent):
    """Exclusive complete pre-create publication/readback, never SDK dispatch."""
    original=_original(journal,intent)
    receipt=journal.append('event_birth_intent',original)
    verify_event_birth_intent(journal,receipt,original)
    if _json(intent)!=_json(original):raise ValueError('Original Event birth intent changed during publication')
    return receipt


def verify_event_birth_intent(journal,receipt,intent):
    """Original independently retained record, not a guessed on-disk adoption."""
    original=_original(journal,intent)
    journal.verify(receipt,stage='event_birth_intent',value=original)
    if _json(intent)!=_json(original):raise ValueError('Original Event birth intent changed during verification')
    return True


def verify_event_birth_observation(journal,receipt,intent,observed):
    """Independent complete review of original held result, not native admission."""
    verify_event_birth_intent(journal,receipt,intent)
    if (type(observed) is not dict or observed.get('phase')!='completed_held'
            or any(observed.get(key) is not True for key in ('prepared','attempted','completed','covered_original_return_pinned','writes_may_have_applied'))
            or any(observed.get(key) is not False for key in ('failed','state_uncertain','whole_project_census_verified',
                'rollback_authorized','release_authorized','native_qualified','public_execution_qualified'))
            or _json(observed.get('accepted'))!=_json(receipt)):
        raise ValueError('Original complete held Event birth result required')
    identity=observed.get('returned_identity')
    if (type(identity) is not dict or set(identity)!={'id','entity','isValid'}
            or identity['entity']!='Event' or identity['isValid'] is not True):
        raise ValueError('Original literal returned Event identity required')
    review=observed.get('review')
    if type(review) is not dict or type(review.get('observations')) is not dict:
        raise ValueError('Original complete support observations required')
    evidence=review['observations']
    if (set(evidence)!={'before','after','returned_id'} or evidence['returned_id']!=identity['id']
            or _json(evidence['before'])!=_json(intent['before'])):
        raise ValueError('Original support review does not match persisted pre-create intent')
    from batchweaponiser.fmod.fmod_event_support_birth import review_event_support_birth
    independent=review_event_support_birth(evidence['before'],evidence['after'],identity['id'])
    if _json(review)!=_json({key:value for key,value in independent.items() if key!='review_sha256'}):
        raise ValueError('JS support result differs from independent full Python review')
    captures=observed.get('captures')
    if (type(captures) is not list or len(captures)!=3
            or any(type(row) is not dict or set(row)!={'evidence','snapshot_complete'} or row['snapshot_complete'] is not True for row in captures)
            or _json(captures[0]['evidence'])!=_json(intent['before'])
            or _json(captures[1]['evidence'])!=_json(intent['before'])
            or _json(captures[2]['evidence'])!=_json(evidence['after'])):
        raise ValueError('Original prepare/imminent/after captures disagree with complete intent/result')
    verify_event_birth_intent(journal,receipt,intent)
    return independent
