"""Exact Event-graph membership checks, independent of sampled object details."""
from copy import deepcopy


RELATIONSHIP_RULES = {
    'banks': ({'Event'}, {'Bank'}),
    'groupTracks': ({'Event'}, {'GroupTrack'}),
    'parameters': ({'Event'}, {'ParameterProxy'}),
    'modules': ({'GroupTrack', 'Timeline', 'ParameterProxy'},
                {'SingleSound', 'MultiSound', 'EventSound', 'SoundScatterer'}),
    'sounds': ({'MultiSound'}, {'SingleSound', 'MultiSound', 'EventSound', 'SoundScatterer'}),
    'modulators': ({'SingleSound','MultiSound','EventSound'}, {'ADSRModulator'}),
}


def graph_relationship_check(data):
    # Presence prevents malformed new-mode requests from falling back to samples.
    return data.get('check') == 'relationship_contains' and 'event' in data


def validate_relationship_check(data):
    from batchweaponiser.fmod.fmod_plan import is_plan_ref
    from batchweaponiser.fmod.fmod_verify import REFERENCE_VERIFY_RULES
    if not graph_relationship_check(data):
        raise ValueError('Graph relationship check requires an explicit owner Event')
    if any(type(data.get(k)) is not str or not is_plan_ref(data[k]) for k in ('ref', 'event', 'expected')):
        raise ValueError('Graph relationship check requires exact source/Event/destination references')
    if (type(data.get('relationship')) is not str or
            data['relationship'] not in (RELATIONSHIP_RULES.keys() | REFERENCE_VERIFY_RULES.keys())):
        raise ValueError('Relationship is not in the complete Event-graph verification catalog')
    if set(data) - {'ref', 'check', 'event', 'relationship', 'expected', 'max_nodes',
                    'declared_targets', 'touches_metadata', 'touches_disk'}:
        raise ValueError('Graph relationship checks do not accept filters or ignored fields')
    limit = data.get('max_nodes', 2000)
    if type(limit) is not int or not 1 <= limit <= 10000:
        raise ValueError('Graph relationship max_nodes must be an integer in 1..10000')


def verify_relationship_check(adapter, data):
    from batchweaponiser.fmod.fmod_verify import (FmodVerificationError, REFERENCE_VERIFY_RULES,
                             verify_fmod_readonly, _stable_event, _owned_ids)
    validate_relationship_check(data)
    relationship = data['relationship']
    if relationship in REFERENCE_VERIFY_RULES:
        request = {**data, 'check': 'object_reference', 'reference': relationship}
        request.pop('relationship')
        result = verify_fmod_readonly(adapter, request)
        result.update(check='relationship_contains', relationship=relationship,
                      basis='complete_event_graph_to_one', sampled=False, writes_performed=False,
                      external_consumers_verified=False, build_output_verified=False)
        return result
    result = {'ref': data['ref'], 'event': data['event'], 'check': data['check'],
        'relationship': relationship, 'expected': data['expected'], 'passed': False,
        'sampled': False, 'basis': 'complete_event_graph_membership',
        'writes_performed': False, 'external_consumers_verified': False,
        'playback_semantics_verified': False, 'build_output_verified': False}
    graphs = []
    try:
        source = adapter.resolve(data['ref']); destination = adapter.resolve(data['expected'])
        source_types, destination_types = RELATIONSHIP_RULES[relationship]
        if (not source or source.get('entity') not in source_types or not destination
                or destination.get('entity') not in destination_types):
            raise ValueError('Relationship source/destination is missing or has the wrong type')
        graphs, core, event = _stable_event(adapter, data['event'], data.get('max_nodes', 2000), result)
        nodes = {n['id']: n for n in core['nodes']}
        if source['id'] not in _owned_ids(core, event['id']):
            raise ValueError('Relationship source is outside the exact owner Event')
        for identity in (source, destination):
            row = nodes.get(identity['id'])
            if (not row or row['entity'] != identity['entity']
                    or row['path'] != (identity.get('path') or identity['id'])):
                raise ValueError('Resolved relationship identity differs from the complete graph')
        members = [e['target'] for e in core['edges']
                   if e['source'] == source['id'] and e['relationship'] == relationship]
        if len(members) != len(set(members)) or any(nodes[i]['entity'] not in destination_types for i in members):
            raise ValueError('Relationship has duplicate or unsupported destination evidence')
        if relationship=='modulators':
            for member in members:
                owners=[e['target'] for e in core['edges']
                    if e['source']==member and e['relationship']=='objectBeingModulated']
                if owners!=[source['id']]:
                    raise ValueError('ADSR modulator reciprocal owner is missing, ambiguous or outside the exact instrument')
        result.update(source=source, destination=destination, member_ids=sorted(members),
                      graph_sha256=graphs[1]['graph_sha256'])
        if destination['id'] not in members:
            raise ValueError('Complete graph relationship does not contain the expected destination')
        if adapter.resolve(data['ref']) != source or adapter.resolve(data['expected']) != destination:
            raise ValueError('Relationship identity changed during verification')
        result['passed'] = True
        return result
    except Exception as exc:
        # _stable_event can fail before its return tuple is assigned. Preserve
        # its full observations at this public boundary as well as the nested
        # cause; do not publish an empty top-level graph list after real reads.
        if not graphs and isinstance(exc, FmodVerificationError):
            graphs = exc.details.get('observed_graphs', [])
        raise FmodVerificationError(str(exc), **result, observed_graphs=deepcopy(graphs),
            observation_error={'type': type(exc).__name__, 'message': str(exc),
                               'details': deepcopy(getattr(exc, 'details', {}))}) from exc
