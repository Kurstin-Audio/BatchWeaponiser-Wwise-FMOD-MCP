"""Independent native Track DATA review; no SDK ownership or write admission."""
from batchweaponiser.fmod.fmod_native_birth_contract import TRACK_ROLES, validate_native_track_contract
from batchweaponiser.fmod.fmod_native_support_observation import (
    _copy, _json, _object, validate_native_support_observation,
    review_native_event_creation_data)


def review_native_track_creation_data(before, after, *, returned_identity,
                                     parent_observation, expected_identity, roles):
    """Prove the exact four-role delta after this plan's reviewed parent birth.

    Parent provenance, original journal receipts and physical Metadata are
    separate mandatory owner checks. A matching JSON record grants no access.
    """
    bound = validate_native_track_contract(roles.get('native_track'), roles)
    parent = _copy(parent_observation)
    parent_review = review_native_event_creation_data(parent['before'], parent['after'],
        returned_identity=parent['returned_identity'], expected_identity=expected_identity, roles=roles)
    profile=roles['native_birth']['profile']
    original = validate_native_support_observation(before, expected_identity=expected_identity, profile=profile)
    current = validate_native_support_observation(after, expected_identity=expected_identity, profile=profile)
    # Reference-equality diagnostics are not object ownership or semantic CAS.
    from batchweaponiser.fmod.fmod_native_event_birth_intent import _stable_view
    if _json(_stable_view(original['observations'])) != _json(_stable_view(parent['after'])):
        raise ValueError('Track parent graph differs from completed native birth')
    first, last = (item['observations']['passes'][0] for item in (original, current))
    if first['documents'] != last['documents']:
        raise ValueError('Native Track model documents changed')
    old = {row['id']: row for row in first['objects']}
    now = {row['id']: row for row in last['objects']}
    returned = _object(_copy(returned_identity))
    if returned['entity'] != 'GroupTrack' or returned['isValid'] is not True or returned['id'] in old:
        raise ValueError('Original native Track return must be a new live GroupTrack')
    track = now.get(returned['id'])
    if track is None or returned != {key: track[key] for key in ('id', 'entity', 'isValid')}:
        raise ValueError('Track return differs from complete current census')

    def one(row, field, entity):
        relation = row['relationships'].get(field)
        targets = relation and relation['destinations']
        target = now.get(targets[0]['id']) if targets and len(targets) == 1 else None
        if (not relation or relation['cardinality'] != 'ToOne' or target is None
                or target['entity'] != entity or target['isValid'] is not True
                or targets[0] != {key: target[key] for key in ('id', 'entity', 'isValid')}):
            raise ValueError('Exact native Track support required: '+field)
        return target

    root_id = parent_review['created_records'][0]['id']
    master_id = parent_review['created_records'][4]['id']
    mixer = one(track, 'mixerGroup', 'EventMixerGroup')
    chain = one(mixer, 'effectChain', 'MixerBusEffectChain')
    panner = one(mixer, 'panner', 'MixerBusPanner')
    selected = [track, mixer, chain, panner]
    ids = [row['id'] for row in selected]
    if (len(set(ids)) != 4 or set(now)-set(old) != set(ids)
            or one(track, 'event', 'Event')['id'] != root_id
            or one(mixer, 'groupTrack', 'GroupTrack')['id'] != track['id']
            or one(mixer, 'output', 'EventMixerMaster')['id'] != master_id
            or one(chain, 'bus', 'EventMixerGroup')['id'] != mixer['id']
            or one(panner, 'bus', 'EventMixerGroup')['id'] != mixer['id']):
        raise ValueError('Native Track ownership/output or exact four-role closure differs')
    operation = next(op for op in roles['creation_plan']['operations'] if 'op:'+op['id'] == bound['track_ref'])
    if mixer['properties'].get('name', {}).get('value') != operation['data']['name']:
        raise ValueError('Native Track mixer name differs from planned name')
    appends = []
    sites = {root_id: ('groupTracks', track), master_id: ('input', mixer)}
    for identifier, previous in old.items():
        found = now.get(identifier)
        if found is None:
            raise ValueError('Existing native object disappeared during Track birth')
        if _json(previous) == _json(found):
            if identifier == root_id:
                raise ValueError('Native Track missing Event.groupTracks append')
            continue
        if identifier not in sites:
            raise ValueError('Native Track changed an unrelated existing object')
        field, child = sites[identifier]
        relation = previous['relationships'].get(field)
        if (not relation or relation['cardinality'] != 'ToMany'
                or any(row['id'] == child['id'] for row in relation['destinations'])):
            raise ValueError('Exact independent native Track append slot required')
        expected = _copy(previous)
        link = {key: child[key] for key in ('id', 'entity', 'isValid')}
        for representation in ('destinations', 'direct'):
            expected['relationships'][field][representation].append(_copy(link))
            if not relation['ordered']:
                expected['relationships'][field][representation].sort(key=lambda row: row['id'])
        if _json(expected) != _json(found):
            raise ValueError('Native Track append changed other fields/order/metadata')
        appends.append(dict(id=identifier, field=field, child_id=child['id']))
    permitted = {(track['id'], 'event', root_id), (mixer['id'], 'output', master_id)}
    external = set()
    for row in selected:
        for field, relation in row['relationships'].items():
            for target in relation['destinations']:
                if target['id'] not in ids:
                    external.add((row['id'], field, target['id']))
    if external != permitted:
        raise ValueError('Unreviewed native Track external reference')
    return dict(schema=1, kind='native-track-created-data-v1', covered_birth_delta_verified=True,
        candidate_role_shape_verified=True, parent_event_id=root_id, output_id=master_id,
        created_records=[dict(id=row['id'], entity=row['entity']) for row in selected],
        observed_parent_appends=appends, returned_identity=returned,
        before_observation_data_sha256=original['observation_data_sha256'],
        after_observation_data_sha256=current['observation_data_sha256'],
        write_hash=None, original_factory_return_verified=False, causal_creation_verified=False,
        authorization_verified=False, metadata_verified=False, native_qualified=False,
        public_execution_qualified=False, rollback_authorized=False, release_authorized=False,
        problems=[])
