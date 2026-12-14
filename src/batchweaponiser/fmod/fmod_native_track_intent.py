"""Original journal-bound native Track intent/result, not SDK ownership."""
from batchweaponiser.fmod.fmod_native_birth_contract import validate_native_track_contract
from batchweaponiser.fmod.fmod_native_support_observation import _copy, _json, validate_native_support_observation
from batchweaponiser.fmod.fmod_native_track_creation import review_native_track_creation_data
from batchweaponiser.fmod.fmod_native_event_birth_intent import verify_native_event_birth_observation, _stable_view
from batchweaponiser.fmod.fmod_new_playlist_mode_journal import NewPlaylistModeJournal


def _original(journal, intent, parent_record, parent_receipt, expected_identity):
    if type(journal) is not NewPlaylistModeJournal or journal.failed:
        raise ValueError('Original healthy journal required for native Track')
    journal._guard()
    contract = validate_native_track_contract(journal.contract.get('native_track'), journal.contract)
    original, parent, receipt, expected = map(_copy, (intent, parent_record, parent_receipt, expected_identity))
    if type(parent) is not dict or set(parent) != {'intent_receipt', 'observed', 'independent'}:
        raise ValueError('Original completed native Event record required for Track')
    journal.verify(receipt, stage='event_birth_observed', value=parent)
    reviewed = verify_native_event_birth_observation(journal, parent['intent_receipt'], parent['observed']['intent'],
        parent['observed'], expected_identity=expected)
    if _json(reviewed) != _json(parent['independent']):
        raise ValueError('Original native parent independent review changed')
    operation = next(op for op in journal.contract['creation_plan']['operations'] if 'op:'+op['id'] == contract['track_ref'])
    if (type(original) is not dict or set(original) != {'initialization_sha256', 'operation_id', 'event_id',
                'name', 'parent_observed_receipt', 'before'}
            or original['initialization_sha256'] != journal.expected or original['operation_id'] != operation['id']
            or original['event_id'] != reviewed['created_records'][0]['id'] or original['name'] != operation['data']['name']
            or _json(original['parent_observed_receipt']) != _json(receipt)):
        raise ValueError('Exact native Track operation/parent receipt binding required')
    validate_native_support_observation(original['before'], expected_identity=expected, profile=journal.contract['native_birth']['profile'])
    if _json(_stable_view(original['before'])) != _json(_stable_view(parent['observed']['after'])):
        raise ValueError('Native Track before graph differs from original completed parent')
    journal._guard()
    return original, parent, receipt, expected


def publish_native_track_intent(journal, intent, *, parent_record, parent_receipt, expected_identity):
    original, _, _, _ = _original(journal, intent, parent_record, parent_receipt, expected_identity)
    receipt = journal.append('track_birth_intent', original)
    verify_native_track_intent(journal, receipt, intent, parent_record=parent_record,
        parent_receipt=parent_receipt, expected_identity=expected_identity)
    return receipt


def verify_native_track_intent(journal, receipt, intent, *, parent_record, parent_receipt, expected_identity):
    original, parent, parent_saved, expected = _original(journal, intent, parent_record, parent_receipt, expected_identity)
    journal.verify(receipt, stage='track_birth_intent', value=original)
    if any(_json(_copy(actual)) != _json(bound) for actual, bound in (
            (intent, original), (parent_record, parent), (parent_receipt, parent_saved), (expected_identity, expected))):
        raise ValueError('Native Track intent/parent changed during verification')
    return True


def verify_native_track_observation(journal, receipt, intent, observed, *, parent_record, parent_receipt, expected_identity):
    verify_native_track_intent(journal, receipt, intent, parent_record=parent_record,
        parent_receipt=parent_receipt, expected_identity=expected_identity)
    original, data = _copy(intent), _copy(observed)
    positive = {'attempted', 'writes_may_have_applied'}
    negative = {'failed', 'state_uncertain', 'causal_creation_verified', 'authorization_verified', 'metadata_verified',
        'rollback_authorized', 'native_qualified', 'public_execution_qualified', 'release_authorized'}
    keys = {'schema', 'kind', 'phase', 'returned_identity', 'before', 'after', 'intent', 'accepted', 'partial_captures', 'write_hash'} | positive | negative
    if (type(data) is not dict or set(data) != keys or type(data['schema']) is not int or data['schema'] != 1
            or data['kind'] != 'native-track-creation-observation-v1' or data['phase'] != 'observed'
            or data['write_hash'] is not None or any(data[key] is not True for key in positive)
            or any(data[key] is not False for key in negative)
            or _json(data['intent']) != _json(original) or _json(data['accepted']) != _json(_copy(receipt))
            or _json(data['before']) != _json(original['before'])):
        raise ValueError('Exact complete non-authorizing native Track result required')
    captures = data['partial_captures']
    if type(captures) is not list or len(captures) != 3:
        raise ValueError('All native Track prepare/imminent/after frames required')
    for frame in captures:
        validate_native_support_observation(frame, expected_identity=expected_identity, profile=journal.contract['native_birth']['profile'])
    if (_json(captures[0]) != _json(data['before']) or _json(captures[-1]) != _json(data['after'])
            or _json(_stable_view(captures[0])) != _json(_stable_view(captures[1]))):
        raise ValueError('Native Track imminent CAS/result captures differ')
    independent = review_native_track_creation_data(data['before'], data['after'], returned_identity=data['returned_identity'],
        parent_observation=parent_record['observed'], expected_identity=expected_identity, roles=journal.contract)
    verify_native_track_intent(journal, receipt, intent, parent_record=parent_record,
        parent_receipt=parent_receipt, expected_identity=expected_identity)
    if _json(_copy(observed)) != _json(data):
        raise ValueError('Native Track result changed during verification')
    return independent
