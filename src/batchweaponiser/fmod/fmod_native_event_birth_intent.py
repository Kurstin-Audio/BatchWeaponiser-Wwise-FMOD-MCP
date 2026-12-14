"""Schema5 durable birth DATA, never raw SDK ownership or permission.

Uses the original journal stages/bytes/readback. Legacy birth validators remain
strict and do not adopt this separate native observation format.
"""
import re

from batchweaponiser.fmod.fmod_native_support_observation import (
    _copy, _json, validate_native_support_observation, review_native_event_support_birth_data,
    review_native_event_creation_data)
from batchweaponiser.fmod.fmod_new_playlist_mode_journal import NewPlaylistModeJournal


def _original(journal, intent, expected_identity):
    if type(journal) is not NewPlaylistModeJournal or journal.failed:
        raise ValueError('Original healthy journal required for native birth DATA')
    journal._guard()
    full=journal.contract.get('native_birth')
    if full is not None and full.get('profile') not in ('native_creation','native_playlist'):
        raise ValueError('Full native birth requirements cannot use the legacy six-core intent path')
    original=_copy(intent)
    expected=_copy(expected_identity)
    if (type(original) is not dict or set(original)!={'initialization_sha256','operation_id','before'}
            or original['initialization_sha256']!=journal.expected
            or type(original['operation_id']) is not str
            or 'op:'+original['operation_id']!=journal.contract['event_ref']):
        raise ValueError('Exact native Event operation and consumed initialization binding required')
    reviewed=validate_native_support_observation(original['before'],expected_identity=expected,
        profile=full['profile'] if full is not None else 'event')
    if full is not None:
        from batchweaponiser.fmod.fmod_native_birth_contract import validate_native_birth_contract,native_event_preflight_digest
        bound=validate_native_birth_contract(full,journal.contract)
        if (bound['runtime_identity']!=expected or native_event_preflight_digest(original['before'],
                expected_identity=expected,profile=bound['profile'])!=bound['before_sha256']):
            raise ValueError('Full native birth preflight differs from consumed Token')
    if 'native_mode' in journal.contract:
        from batchweaponiser.fmod.fmod_native_mode_contract import verify_native_mode_preflight
        verify_native_mode_preflight(journal.contract,original['before'],expected_identity=expected)
    identity=reviewed['observations']['identity_observations'][0]['identity']
    source=journal.contract['source_evidence']['project_identity']
    version=re.fullmatch(r'(\d+)\.(\d+)\.(\d+)',source['studio_version'])
    if (identity['project']!=source['project_path'] or identity['workspace'].lower()!=source['workspace_id']
            or version is None or identity['version'][:3]!=[int(value) for value in version.groups()]):
        raise ValueError('Native runtime differs from bound project/workspace/version')
    journal._guard()
    return original,expected


def _unchanged(intent, expected_identity, original, expected):
    if _json(_copy(intent))!=_json(original) or _json(_copy(expected_identity))!=_json(expected):
        raise ValueError('Native birth intent/independent identity changed during verification')


def publish_native_event_birth_intent(journal, intent, *, expected_identity):
    original,expected=_original(journal,intent,expected_identity)
    receipt=journal.append('event_birth_intent',original)
    verify_native_event_birth_intent(journal,receipt,original,expected_identity=expected)
    _unchanged(intent,expected_identity,original,expected)
    return receipt


def verify_native_event_birth_intent(journal, receipt, intent, *, expected_identity):
    original,expected=_original(journal,intent,expected_identity)
    journal.verify(receipt,stage='event_birth_intent',value=original)
    _unchanged(intent,expected_identity,original,expected)
    return True


def _stable_view(frame):
    # Matches the fixed host's imminent CAS. Diagnostic JS reference equality is
    # not an SDK identity; every frame is independently validated in full first.
    return {key:frame[key] for key in ('passes','terminal_objects','coverage',
        'identity_observations','identity_observation_encoding',
        'default_metadata_complete','unavailable_default_observations')}


def verify_native_event_birth_observation(journal, receipt, intent, observed, *, expected_identity):
    original,expected=_original(journal,intent,expected_identity)
    verify_native_event_birth_intent(journal,receipt,original,expected_identity=expected)
    data=_copy(observed)
    full='native_birth' in journal.contract
    positive={'attempted','factory_return_observed','writes_may_have_applied',
        'original_factory_call_recorded','independent_data_review_required','project_state_uncertain'}
    negative={'failed','state_uncertain','causal_creation_verified','authorization_verified',
        'metadata_verified','whole_project_census_verified','rollback_authorized','release_authorized',
        'native_qualified','public_execution_qualified'}
    fields={'schema','kind','phase','returned_identity','before','after','intent','accepted',
        'partial_captures','state_uncertainty_scope','write_hash'}|positive|negative
    if full:fields|={'factory_return_identity','creation_steps','factory_censuses'}
    if (type(data) is not dict or set(data)!=fields or type(data['schema']) is not int or data['schema']!=(2 if full else 1)
            or data['kind']!=('native-event-creation-observation-v1' if full else 'native-factory-observation-v1') or data['phase']!='observed'
            or data['state_uncertainty_scope']!=('native-creation-observation-only' if full else 'factory-observation-only') or data['write_hash'] is not None
            or any(data[key] is not True for key in positive)
            or any(data[key] is not False for key in negative)):
        raise ValueError('Exact complete non-authorizing native factory result required')
    if (_json(data['accepted'])!=_json(_copy(receipt)) or _json(data['intent'])!=_json(original)
            or _json(data['before'])!=_json(original['before'])):
        raise ValueError('Native result differs from independently retained intent/receipt')
    captures=data['partial_captures']
    if type(captures) is not list or len(captures)!=3:
        raise ValueError('Complete prepare/imminent/after native frames required')
    for frame in captures:
        validate_native_support_observation(frame,expected_identity=expected,profile=journal.contract['native_birth']['profile'] if full else 'event')
    if (_json(captures[0])!=_json(data['before']) or _json(captures[2])!=_json(data['after'])
            or _json(_stable_view(captures[0]))!=_json(_stable_view(captures[1]))):
        raise ValueError('Native prepare/imminent/after frames differ from held result')
    if full:
        from batchweaponiser.fmod.fmod_native_support_observation import _object
        factory=_object(data['factory_return_identity'])
        steps=data['creation_steps']
        if (factory['id']!=data['returned_identity']['id'] or factory['entity']!='Event'
                or type(steps) is not list or len(steps)!=3
                or any(type(row) is not dict or set(row)!={'phase','attempted','completed'}
                    or row['phase']!=phase or row['attempted'] is not True or row['completed'] is not True
                    for row,phase in zip(steps,('factory','name','folder')))):
            raise ValueError('Full native creation original return and complete step trace required')
        censuses=data['factory_censuses']
        old_events={row['id']:{key:row[key] for key in ('id','entity','isValid')}
            for row in data['before']['passes'][0]['objects'] if row['entity']=='Event'}
        if type(censuses) is not list or len(censuses)!=2:
            raise ValueError('Both complete current-project Event field preflights required')
        for census,phase in zip(censuses,('name','folder')):
            if (type(census) is not dict or set(census)!={'phase','objects','read_complete','return_present'}
                    or census['phase']!=phase or census['read_complete'] is not True or census['return_present'] is not True
                    or type(census['objects']) is not list or len(census['objects'])>10000):
                raise ValueError('Exact complete current-project Event field census required')
            rows=[_object(row) for row in census['objects']];ids=[row['id'] for row in rows]
            if (ids!=sorted(set(ids)) or any(row['entity']!='Event' for row in rows)
                    or set(ids)!=set(old_events)|{factory['id']}):
                raise ValueError('Field preflight Event identities differ from original prefix and new return')
            observed_rows={row['id']:row for row in rows}
            if any(observed_rows[identifier]!=row for identifier,row in old_events.items()):
                raise ValueError('An existing Event identity changed before a field write')
            if phase=='name' and observed_rows[factory['id']]!=factory:
                raise ValueError('First field census differs from original factory return')
        independent=review_native_event_creation_data(data['before'],data['after'],
            returned_identity=data['returned_identity'],expected_identity=expected,roles=journal.contract)
    else:
        independent=review_native_event_support_birth_data(data['before'],data['after'],
            returned_identity=data['returned_identity'],expected_identity=expected)
    verify_native_event_birth_intent(journal,receipt,original,expected_identity=expected)
    _unchanged(intent,expected_identity,original,expected)
    if _json(_copy(observed))!=_json(data):
        raise ValueError('Native factory result changed during independent verification')
    return independent
