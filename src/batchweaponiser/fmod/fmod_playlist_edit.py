"""Complete-vector editing of existing playlist weights; no mode inference."""
from copy import deepcopy
import hashlib
import math
import re

from batchweaponiser.fmod.fmod_apply_refused import FmodApplyRefused
from batchweaponiser.fmod.fmod_path_preservation import GUID
from batchweaponiser.fmod.fmod_scalars import require_complete_graph, graph_core, _json, scalar_equal, _require_sheet_instrument_placement, _event_sound_target


def validate_weight_edit(data):
    required = {'event', 'container', 'entries', 'expected_event_graph_sha256'}
    if not required <= set(data) or set(data) - required - {'declared_targets', 'touches_metadata', 'touches_disk'}:
        raise ValueError('weight edit requires only Event, container, full entries and graph SHA-256')
    for field in ('event', 'container'):
        if type(data[field]) is not str or not GUID.fullmatch(data[field]) or data[field] != data[field].lower():
            raise ValueError('weight edit requires existing exact GUIDs')
    if type(data['expected_event_graph_sha256']) is not str or not re.fullmatch('[0-9a-f]{64}', data['expected_event_graph_sha256']):
        raise ValueError('weight edit requires an exact Event graph SHA-256')
    entries = data['entries']
    if type(entries) is not list or not 1 <= len(entries) <= 500:
        raise ValueError('weight edit requires 1..500 complete entries')
    sounds, weights, total = set(), set(), 0.0
    for row in entries:
        if type(row) is not dict or set(row) != {'sound', 'weight', 'expected_current', 'percentage'}:
            raise ValueError('weight edit entries require sound, weight, expected_current and percentage')
        for field, seen in [('sound', sounds), ('weight', weights)]:
            ref = row[field]
            if type(ref) is not str or not GUID.fullmatch(ref) or ref != ref.lower() or ref.lower() in seen:
                raise ValueError('weight edit requires unique existing sound and weight GUIDs')
            seen.add(ref.lower())
        for field in ('expected_current', 'percentage'):
            value = row[field]
            try:
                valid = type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 100
            except OverflowError:
                valid = False
            if not valid: raise ValueError('weight edit percentages must be finite numbers in 0..100')
        total += float(row['percentage'])
    if total != 100.0:
        raise ValueError('complete explicit playlist percentages must sum exactly to 100')
    if sounds & weights or (sounds | weights) & {data['event'].lower(), data['container'].lower()}:
        raise ValueError('weight edit identities must be distinct')


def weight_graph_targets(graph, data, *, check_values=True):
    """Require exclusive reciprocal top-level placement, never reachable ownership."""
    core = require_complete_graph(graph)
    if any(n['id'] != n['id'].lower() for n in core['nodes']):
        raise ValueError('weight graph requires canonical identities on both sides')
    nodes = {n['id'].lower(): n for n in core['nodes']}
    if len(nodes) != len(core['nodes']): raise ValueError('weight graph has aliased identities')
    event, container = data['event'].lower(), data['container'].lower()
    if core['event']['id'].lower() != event or nodes.get(event, {}).get('entity') != 'Event': raise ValueError('weight owner Event differs')
    if nodes.get(container, {}).get('entity') != 'MultiSound': raise ValueError('weight container must be MultiSound')
    _require_sheet_instrument_placement(core, nodes[container]['id'])
    edges = [(e['source'].lower(), e['relationship'], e['target'].lower()) for e in core['edges']]
    if len(edges) != len(set(edges)): raise ValueError('weight graph has duplicate edges')
    def links(source, relationship): return [t for s, r, t in edges if (s, r) == (source, relationship)]
    rows = data['entries']
    if (set(links(container, 'sounds')) != {r['sound'].lower() for r in rows}
            or set(links(container, 'playPercentages')) != {r['weight'].lower() for r in rows}):
        raise ValueError('weight edit must cover every playlist sound and existing weight')
    for row in rows:
        sound, weight = row['sound'].lower(), row['weight'].lower()
        if nodes.get(sound, {}).get('entity') not in {'SingleSound', 'EventSound'} or nodes.get(weight, {}).get('entity') != 'PlayPercentage':
            raise ValueError('weight edit requires SingleSound/EventSound and PlayPercentage entities')
        if nodes[sound]['entity'] == 'EventSound':
            _event_sound_target(core, sound)
            if links(sound, 'audioFile'):
                raise ValueError('EventSound weight entry has a conflicting audio target')
        if (links(sound, 'owner') != [container] or links(sound, 'playPercentage') != [weight]
                or links(weight, 'owner') != [container] or links(weight, 'sound') != [sound]
                or links(sound, 'audioTrack') or links(sound, 'parameter') or links(sound, 'scattererOwner')):
            raise ValueError('weight and sound reciprocal placement differs')
        sound_parents = [(s, r) for s, r, t in edges if t == sound and r in {'sounds', 'modules', 'sound'}
                         and nodes[s]['entity'] != 'AudioFile']
        if sorted(sound_parents) != sorted([(container, 'sounds'), (weight, 'sound')]):
            raise ValueError('weight edit refuses shared or coupled sound placement')
        weight_parents = [(s, r) for s, r, t in edges if t == weight and r in {'playPercentages', 'playPercentage'}]
        if sorted(weight_parents) != sorted([(container, 'playPercentages'), (sound, 'playPercentage')]):
            raise ValueError('weight edit refuses shared weights')
        props = nodes[weight].get('properties', {})
        if 'percentage' not in props: raise ValueError('weight percentage is unreadable')
        value = props['percentage']
        try:
            valid = type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 100
        except OverflowError:
            valid = False
        if not valid or (check_values and not scalar_equal(value, row['expected_current'])):
            raise ValueError('weight percentage changed or is unreadable')
        if 'percentage' in nodes[weight] and not scalar_equal(nodes[weight]['percentage'], value):
            raise ValueError('weight graph projections disagree')
    return nodes


def validate_weight_graph(adapter, data):
    validate_weight_edit(data)
    graph = adapter.inspect_event_graph(data['event'], max_nodes=10000)
    if graph.get('graph_sha256') != data['expected_event_graph_sha256']:
        raise ValueError('weight Event graph changed after preview')
    nodes = weight_graph_targets(graph, data)
    core = require_complete_graph(graph)
    references = {row['sound']: _event_sound_target(core, row['sound'])['id']
                  for row in data['entries'] if nodes[row['sound']]['entity'] == 'EventSound'}
    for ref in [data['event'], data['container'], *[r[k] for r in data['entries'] for k in ('sound', 'weight')], *references.values()]:
        found = adapter.resolve(ref) or {}; node = nodes.get(ref.lower(), {})
        if (found.get('isValid') is not True or found.get('id') != node.get('id') or found.get('entity') != node.get('entity')
                or (found.get('path') or found.get('id')) != node.get('path')):
            raise ValueError('weight identity changed during graph inspection')
    return {'graph': graph, 'event': data['event'], 'container': data['container'],
            'event_reference_targets': references, 'event_reference_dependencies_verified': False}


def project_weights(graph, data):
    weight_graph_targets(graph, data)
    result = deepcopy(graph)
    wanted = {r['weight'].lower(): r['percentage'] for r in data['entries']}
    for node in result['nodes']:
        if node['id'].lower() in wanted:
            value = wanted[node['id'].lower()]
            node['properties']['percentage'] = value
            if 'percentage' in node: node['percentage'] = value
    result['graph_sha256'] = hashlib.sha256(_json(graph_core(result)).encode()).hexdigest()
    return result


def verify_weight_delta(before, after, data):
    expected = project_weights(before, data)
    weight_graph_targets(after, data, check_values=False)
    actual = deepcopy(require_complete_graph(after))
    # JS has one numeric type: normalize only the authorized percentage slots.
    expected_nodes = {n['id'].lower(): n for n in expected['nodes']}
    for node in actual['nodes']:
        for row in data['entries']:
            if node['id'].lower() == row['weight'].lower():
                if not scalar_equal(node['properties']['percentage'], row['percentage']):
                    raise ValueError('weight write differs from the complete requested vector')
                node['properties']['percentage'] = expected_nodes[node['id'].lower()]['properties']['percentage']
                if 'percentage' in node: node['percentage'] = row['percentage']
    if _json(require_complete_graph(expected)) != _json(actual):
        raise ValueError('weight edit changed unreviewed Event graph content')


def verify_weight_execution(adapter, plan, graphs):
    events = sorted({op.data['event'] for op in plan.operations if op.enabled and op.type == 'set_playlist_weights'})
    observations = []
    for event in events:
        graph = adapter.inspect_event_graph(event, max_nodes=10000)
        require_complete_graph(graph)
        expected = graphs.get(event, {}).get('expected_hash')
        observations.append(dict(event=event, expected=expected, observed=graph))
        if not expected or graph['graph_sha256'] != expected:
            raise FmodApplyRefused('Final weight Event graph changed', weight_graph_observations=observations)
    return observations
