"""Read-only multi-property and Event-owned graph count postconditions.

Counts describe the normalized graph catalog, not all undocumented SDK children,
trigger exclusivity, playback mode, audibility or authority to modify anything.
"""
from copy import deepcopy
import math
import re

from batchweaponiser.fmod.fmod_scalars import require_complete_graph, scalar_equal
from batchweaponiser.fmod.fmod_namespace_verification import NAMESPACE_COUNT_ENTITIES, namespace_count_request, verify_namespace_counts

GRAPH_COUNT_ENTITIES = frozenset({'Timeline', 'ParameterProxy', 'GroupTrack',
    'SingleSound', 'MultiSound', 'ADSRModulator', 'CommandSound', 'EventSound',
    'SoundScatterer'})
_OWNED = frozenset({'timeline', 'parameters', 'groupTracks', 'masterTrack', 'modules',
    'modulators', 'automators', 'automationCurves', 'automationPoints', 'actionSheets',
    'parameterConditions', 'conditions', 'sounds', 'markerTracks', 'markers'})
VERIFY_EXTENDED_CHECKS = frozenset({'object_properties', 'descendant_counts', 'object_reference', 'soundbank_inclusion', 'playlist_configuration', 'command_configuration', 'event_action'})
REFERENCE_VERIFY_RULES = {
    'audioFile': ({'SingleSound'}, {'AudioFile'}),
    'output': ({'Event'}, {'MixerGroup', 'MixerMaster'}),
    'event': ({'EventSound'}, {'Event', 'Snapshot'}),
    'preset': ({'ParameterProxy'}, {'ParameterPreset', 'GameParameter'}),
}


class FmodVerificationError(ValueError):
    def __init__(self, message, **details):
        super().__init__(message)
        self.details = details


def validate_verify_request(data):
    if data.get('check') == 'event_action':
        from batchweaponiser.fmod.fmod_event_action_verification import validate_event_action_check
        validate_event_action_check(data)
        return
    if data.get('check') == 'command_configuration':
        from batchweaponiser.fmod.fmod_command_verification import validate_command_check
        validate_command_check(data)
        return
    if data.get('check') == 'playlist_configuration':
        from batchweaponiser.fmod.fmod_playlist_verification import validate_playlist_check
        validate_playlist_check(data)
        return
    from batchweaponiser.fmod.fmod_relationship_checks import graph_relationship_check, validate_relationship_check
    if graph_relationship_check(data):
        validate_relationship_check(data)
        return
    check = data.get('check'); expected = data.get('expected')
    if check not in VERIFY_EXTENDED_CHECKS:
        raise ValueError('Unsupported extended FMOD verify check')
    if check == 'object_reference':
        from batchweaponiser.fmod.fmod_plan import is_plan_ref
        if type(data.get('reference')) is not str or data['reference'] not in REFERENCE_VERIFY_RULES:
            raise ValueError('object_reference requires a cataloged ToOne reference')
        if any(type(data.get(key)) is not str or not is_plan_ref(data[key]) for key in ('ref', 'event', 'expected')):
            raise ValueError('object_reference needs exact source, owner Event and expected destination references')
    elif check == 'soundbank_inclusion':
        from batchweaponiser.fmod.fmod_plan import is_plan_ref
        if any(type(data.get(key)) is not str or not is_plan_ref(data[key]) for key in ('ref', 'object_ref')):
            raise ValueError('soundbank_inclusion requires an exact Bank ref and Event object_ref')
        if 'filters' in data or 'expected' in data:
            raise ValueError('FMOD soundbank_inclusion checks direct authoring membership, not Wwise filters or an expected map')
    elif type(expected) is not dict or not expected or len(expected) > 128:
        raise ValueError('Verify expected must be a nonempty bounded object')
    if check == 'object_properties':
        for key, value in expected.items():
            if type(key) is not str or not re.fullmatch('[A-Za-z_][A-Za-z0-9_]{0,63}', key):
                raise ValueError('Verify requires safe scalar property names')
            if value is not None and type(value) not in (str, bool, int, float):
                raise ValueError('Verify properties must be explicit JSON scalars')
            if type(value) in (int, float):
                try: finite = math.isfinite(value)
                except OverflowError: finite = False
                if not finite: raise ValueError('Verify numbers must be finite')
    elif check == 'descendant_counts':
        catalog = NAMESPACE_COUNT_ENTITIES if namespace_count_request(data) else GRAPH_COUNT_ENTITIES
        if any(key not in catalog or type(value) is not int or not 0 <= value <= 10000
               for key, value in expected.items()):
            raise ValueError('descendant_counts requires exact nonnegative counts of cataloged Event graph entities')
        if namespace_count_request(data):
            if set(data) - {'ref', 'check', 'expected', 'max_nodes', 'declared_targets', 'touches_metadata', 'touches_disk'}:
                raise ValueError('Folder counts do not accept filters or other fields')
            if 'max_nodes' in data and (type(data['max_nodes']) is not int or not 1 <= data['max_nodes'] <= 5000):
                raise ValueError('Folder count max_nodes must be an integer in 1..5000')
    if 'max_nodes' in data and (check not in {'descendant_counts', 'object_reference', 'soundbank_inclusion'} or type(data['max_nodes']) is not int or not 1 <= data['max_nodes'] <= 10000):
        raise ValueError('max_nodes is only a bounded 1..10000 graph verification read limit')


def _stable_event(adapter, ref, max_nodes, result):
    graphs = []
    try:
        found = adapter.resolve(ref)
        if not found or found.get('entity') != 'Event':
            raise ValueError('Graph verification requires an exact owner Event')
        for _ in range(2):
            graphs.append(adapter.inspect_event_graph(ref, max_nodes=max_nodes))
        cores = [require_complete_graph(g) for g in graphs]
        if any(g.get('truncated') is not False or g.get('problems') != []
               or type(g.get('graph_version')) is not int for g in graphs):
            raise ValueError('Graph completeness flags must be explicit')
        if (cores[0] != cores[1] or graphs[0]['graph_sha256'] != graphs[1]['graph_sha256']
                or cores[0]['event']['id'] != found['id']):
            raise ValueError('Event graph changed during verification or belongs to another Event')
        core = cores[1]
        roots = [n for n in core['nodes'] if n['id'] == found['id'] and n['entity'] == 'Event']
        if (len(roots) != 1 or roots[0]['path'] != found.get('path')
                or core['event'].get('path') != found.get('path') or adapter.resolve(ref) != found):
            raise ValueError('Exact Event root identity/path is absent or changed')
        return graphs, core, found
    except Exception as exc:
        raise FmodVerificationError(str(exc), **result, observed_graphs=graphs,
            observation_error={'type': type(exc).__name__, 'message': str(exc)}) from exc


def _owned_ids(core, root):
    adjacency = {}; entities = {n['id']: n['entity'] for n in core['nodes']}
    for edge in core['edges']:
        if (edge['relationship'] in _OWNED or (edge['relationship'] == 'sound'
                and entities[edge['source']] == 'SoundScatterer')):
            adjacency.setdefault(edge['source'], []).append(edge['target'])
    owned = {root}; pending = [root]
    while pending:
        for child in adjacency.get(pending.pop(), []):
            if child not in owned:
                owned.add(child); pending.append(child)
    return owned


def _verify_bank(adapter, data, found, result):
    if found.get('entity') != 'Bank':
        raise FmodVerificationError('soundbank_inclusion ref must resolve to a Bank', **result, bank=found)
    graphs, core, event = _stable_event(adapter, data['object_ref'], data.get('max_nodes', 2000), result)
    nodes = {n['id']: n for n in core['nodes']}
    ids = [e['target'] for e in core['edges'] if e['source'] == event['id'] and e['relationship'] == 'banks']
    if len(ids) != len(set(ids)) or any(nodes[i]['entity'] != 'Bank' for i in ids):
        raise FmodVerificationError('Event Bank membership is duplicated or has a non-Bank destination',
            **result, observed_graphs=graphs)
    if found['id'] in ids and nodes[found['id']]['path'] != (found.get('path') or found['id']):
        raise FmodVerificationError('Assigned Bank graph path differs from its resolved identity',
            **result, observed_graphs=graphs, bank=found)
    matched = found['id'] in ids
    result.update(bank=found, event=event, matched=matched, bank_ids=sorted(ids),
        graph_sha256=graphs[1]['graph_sha256'], authoring_membership_only=True,
        build_output_verified=False, playback_semantics_verified=False,
        mismatches=[] if matched else [{'bank_id': found['id'], 'event_id': event['id'], 'reason': 'not_assigned'}])


def _verify_reference(adapter, data, found, result):
    relationship = data['reference']
    source_types, destination_types = REFERENCE_VERIFY_RULES[relationship]
    destination = adapter.resolve(data['expected'])
    if (found.get('entity') not in source_types or not destination
            or destination.get('entity') not in destination_types):
        raise FmodVerificationError('Reference source or expected destination has an unsupported type',
            **result, source=found, expected_destination=destination)
    graphs, core, event = _stable_event(adapter, data['event'], data.get('max_nodes', 2000), result)
    nodes = {n['id']: n for n in core['nodes']}
    source = nodes.get(found['id'])
    try:
        if (not source or source['entity'] != found['entity'] or source['path'] != (found.get('path') or found['id'])
                or found['id'] not in _owned_ids(core, event['id'])):
            raise ValueError('Reference source is not owned by the exact Event graph')
        if relationship == 'output' and found['id'] != event['id']:
            raise ValueError('Output reference requires the owner Event itself')
        if relationship == 'audioFile':
            from batchweaponiser.fmod.fmod_reference_ownership import reference_ownership
            reference_ownership(graphs[1], found['id'])
        links = [e['target'] for e in core['edges'] if e['source'] == found['id'] and e['relationship'] == relationship]
        if len(links) != 1:
            raise ValueError('ToOne reference must have exactly one complete graph edge')
        actual = nodes[links[0]]
        if actual['entity'] not in destination_types:
            raise ValueError('Actual reference destination has an unsupported type')
        if relationship == 'audioFile' and (source.get('audioFileId') != actual['id'] or source.get('audioFile') != actual['path']):
            raise ValueError('Sound audio fields disagree with its reference edge')
        if relationship == 'preset' and source.get('parameterId') != actual['id']:
            raise ValueError('Parameter page projection disagrees with its preset edge')
        if actual['id'] == destination['id'] and (actual['path'] != (destination.get('path') or destination['id'])
                or actual['entity'] != destination['entity']):
            raise ValueError('Reference destination path differs from its resolved identity')
        if adapter.resolve(data['expected']) != destination:
            raise ValueError('Expected reference destination changed during verification')
    except Exception as exc:
        raise FmodVerificationError(str(exc), **result, observed_graphs=graphs,
            source=found, expected_destination=destination,
            observation_error={'type': type(exc).__name__, 'message': str(exc)}) from exc
    result.update(reference=relationship, event=event, expected_destination=destination,
        actual={key: actual[key] for key in ('id', 'entity', 'path')}, graph_sha256=graphs[1]['graph_sha256'],
        playback_semantics_verified=False,
        mismatches=[] if actual['id'] == destination['id'] else [{'reference': relationship,
            'expected_id': destination['id'], 'actual_id': actual['id']}])


def verify_fmod_readonly(adapter, data):
    if data.get('check') == 'event_action':
        from batchweaponiser.fmod.fmod_event_action_verification import verify_event_action
        return verify_event_action(adapter, data)
    if data.get('check') == 'command_configuration':
        from batchweaponiser.fmod.fmod_command_verification import verify_command_configuration
        return verify_command_configuration(adapter, data)
    if data.get('check') == 'playlist_configuration':
        from batchweaponiser.fmod.fmod_playlist_verification import verify_playlist_configuration
        return verify_playlist_configuration(adapter, data)
    from batchweaponiser.fmod.fmod_relationship_checks import graph_relationship_check, verify_relationship_check
    if graph_relationship_check(data):
        return verify_relationship_check(adapter, data)
    validate_verify_request(data)
    if namespace_count_request(data):
        try:
            return verify_namespace_counts(adapter, data)
        except ValueError as exc:
            raise FmodVerificationError(str(exc), **deepcopy(getattr(exc, 'details', {}))) from exc
    ref, check, expected = data['ref'], data['check'], data.get('expected')
    found = adapter.resolve(ref)
    if not isinstance(found, dict) or not found.get('id'):
        raise FmodVerificationError('FMOD verify target does not resolve', ref=ref, check=check)
    result = {'ref': ref, 'check': check, 'expected': deepcopy(expected), 'passed': False}
    if check == 'object_properties':
        before = adapter.describe_object(ref); after = adapter.describe_object(ref)
        for row in (before, after):
            if (not isinstance(row, dict) or row.get('id') != found['id']
                    or not isinstance(row.get('properties'), dict)):
                raise FmodVerificationError('FMOD property evidence is missing or belongs to another object',
                    **result, before=before, after=after)
        mismatches = []
        for prop, wanted in expected.items():
            if prop not in before['properties'] or prop not in after['properties']:
                mismatches.append({'property': prop, 'reason': 'missing', 'expected': wanted})
            elif not scalar_equal(before['properties'][prop], after['properties'][prop]):
                mismatches.append({'property': prop, 'reason': 'changed_during_read',
                    'before': before['properties'][prop], 'after': after['properties'][prop]})
            elif not scalar_equal(after['properties'][prop], wanted):
                mismatches.append({'property': prop, 'reason': 'value_mismatch',
                    'actual': after['properties'][prop], 'expected': wanted})
        result.update(actual={k: deepcopy(after['properties'][k]) for k in expected if k in after['properties']},
                      mismatches=mismatches)
    elif check == 'soundbank_inclusion':
        _verify_bank(adapter, data, found, result)
    elif check == 'object_reference':
        _verify_reference(adapter, data, found, result)
    else:
        if found.get('entity') != 'Event':
            raise FmodVerificationError('descendant_counts currently requires an exact Event, not a folder or referenced object', **result)
        graphs, core, _ = _stable_event(adapter, ref, data.get('max_nodes', 2000), result)
        owned = _owned_ids(core, found['id'])
        members = {entity: sorted(n['id'] for n in core['nodes']
                    if n['entity'] == entity and n['id'] in owned and n['id'] != found['id']) for entity in expected}
        actual = {entity: len(ids) for entity, ids in members.items()}
        result.update(actual=actual, members=members, graph_sha256=graphs[1]['graph_sha256'],
            basis='normalized_event_owned_graph_v2', playback_semantics_verified=False,
            counted_entities=sorted(expected), other_entities_unconstrained=True,
            mismatches=[{'entity': key, 'expected': value, 'actual': actual[key]}
                        for key, value in expected.items() if actual[key] != value])
    if adapter.resolve(ref) != found:
        raise FmodVerificationError('FMOD verify target changed during reads', **result)
    if result['mismatches']:
        raise FmodVerificationError('FMOD verification postconditions do not match', **result)
    result['passed'] = True
    return result
