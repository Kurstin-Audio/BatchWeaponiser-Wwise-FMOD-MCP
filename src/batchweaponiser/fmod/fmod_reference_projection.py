"""Pure projection of already-supported references using observed leaf evidence."""
from copy import deepcopy
import hashlib

from batchweaponiser.fmod.fmod_references import REFERENCE_RULES, verify_reference_delta, verify_bank_assignment_delta
from batchweaponiser.fmod.fmod_scalars import require_complete_graph, graph_core, _json


def project_bank_assignment(evidence, bank_node):
    before = evidence['graph']; bank = evidence['bank']; event = evidence['event']
    require_complete_graph(before)
    if (bank_node.get('id') != bank['id'] or bank_node.get('entity') != 'Bank'
            or bank_node.get('path') != (bank.get('path') or bank['id'])):
        raise ValueError('Observed Bank leaf differs from the exact destination')
    after = deepcopy(before)
    present = [n for n in after['nodes'] if n['id'] == bank['id']]
    if present and _json(present[0]) != _json(bank_node):
        raise ValueError('Bank leaf differs between independent and Event graph reads')
    if not present: after['nodes'].append(deepcopy(bank_node))
    edge = {'source': event['id'], 'relationship': 'banks', 'target': bank['id']}
    if edge not in after['edges']: after['edges'].append(edge)
    after['graph_sha256'] = hashlib.sha256(_json(graph_core(after)).encode()).hexdigest()
    verify_bank_assignment_delta(before, after, event_id=event['id'], bank_id=bank['id'])
    return after


def project_reference_graph(evidence, relationship, destination_node):
    before = evidence['graph']
    require_complete_graph(before)
    target = evidence['target']['id']
    previous = evidence['previous']['id']
    destination = evidence['destination']
    leaf = deepcopy(destination_node)
    if (leaf.get('id') != destination['id'] or leaf.get('entity') not in REFERENCE_RULES[relationship][1]
            or leaf.get('entity') != destination['entity']
            or leaf.get('path') != (destination.get('path') or destination['id'])):
        raise ValueError('Observed reference leaf differs from the exact destination')
    # Output annotation is Event-graph context, not a property of the shared Bus.
    if relationship == 'output':
        leaf['relation'] = 'output'
    after = deepcopy(before)
    present = [n for n in after['nodes'] if n['id'] == leaf['id']]
    if present:
        observed, wanted = deepcopy(present[0]), deepcopy(leaf)
        if relationship == 'output':
            observed.pop('relation', None); wanted.pop('relation', None)
        if _json(observed) != _json(wanted):
            raise ValueError('Destination leaf differs between independent and Event graph reads')
        if relationship == 'output': present[0]['relation'] = 'output'
    if not present:
        after['nodes'].append(leaf)
    links = [e for e in after['edges'] if e['source'] == target and e['relationship'] == relationship]
    if len(links) != 1 or links[0]['target'] != previous:
        raise ValueError('Projected reference does not match its preceding state')
    links[0]['target'] = leaf['id']
    if relationship == 'audioFile':
        node = next(n for n in after['nodes'] if n['id'] == target)
        node['audioFileId'] = leaf['id']
        node['audioFile'] = leaf['path']
    # Drop only the no-longer-reachable reference observation, not a Studio object.
    if previous != leaf['id'] and not any(previous in (e['source'], e['target']) for e in after['edges']):
        after['nodes'] = [n for n in after['nodes'] if n['id'] != previous]
    elif relationship == 'output' and previous != leaf['id']:
        for node in after['nodes']:
            if node['id'] == previous: node.pop('relation', None)
    after['graph_sha256'] = hashlib.sha256(_json(graph_core(after)).encode()).hexdigest()
    verify_reference_delta(before, after, target_id=target, relationship=relationship,
        previous_id=previous, destination_id=leaf['id'], destination_path=leaf['path'])
    return after
