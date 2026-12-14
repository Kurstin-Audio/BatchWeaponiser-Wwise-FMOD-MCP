"""Complete Event namespace counts; not instrument, playback or deletion proof."""
from copy import deepcopy
import re

from batchweaponiser.fmod.fmod_path_changes import normalize_namespace

NAMESPACE_COUNT_ENTITIES = frozenset({'Event', 'EventFolder'})


class NamespaceVerificationError(ValueError):
    def __init__(self, message, **details):
        super().__init__(message)
        self.details = details


def namespace_count_request(data):
    expected = data.get('expected')
    return (data.get('check') == 'descendant_counts' and type(expected) is dict
            and bool(expected) and set(expected) <= NAMESPACE_COUNT_ENTITIES)


def _verified_namespace(payload):
    if type(payload) is not dict:
        raise NamespaceVerificationError('Namespace evidence must be an object')
    verified = normalize_namespace(payload, reader_sha256=payload.get('reader_sha256', ''))
    if (payload.get('namespace_complete') is not True or payload.get('truncated') is not False
            or payload.get('problems') != [] or type(payload.get('schema')) is not int
            or not verified['namespace_complete'] or not payload.get('namespace_sha256')
            or verified['namespace_sha256'] != payload['namespace_sha256']):
        raise NamespaceVerificationError('Folder counts require a complete intact namespace',
                                         observed_namespace=deepcopy(payload))
    return verified


def evaluate_namespace_counts(namespace, data):
    if (not namespace_count_request(data)
            or set(data) - {'ref', 'check', 'expected', 'max_nodes', 'declared_targets', 'touches_metadata', 'touches_disk'}
            or any(type(value) is not int or not 0 <= value <= 10000 for value in data['expected'].values())):
        raise NamespaceVerificationError('Folder counts require only exact Event/EventFolder counts')
    limit = data.get('max_nodes', 2000)
    if type(limit) is not int or not 1 <= limit <= 5000:
        raise NamespaceVerificationError('Folder count max_nodes must be an integer in 1..5000')
    observed = _verified_namespace(namespace)
    link_count = sum(len(row['event_references']) for row in observed['known_consumers'])
    if (any(len(observed[key]) > limit for key in ('nodes', 'model_events', 'known_consumers'))
            or link_count > limit * 32):
        raise NamespaceVerificationError('Complete namespace exceeds the reviewed count limit',
                                         observed_namespace=deepcopy(namespace))
    ref = data.get('ref')
    if type(ref) is not str:
        raise NamespaceVerificationError('Folder count ref must be an exact path or GUID')
    if re.fullmatch(r'\{[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}\}', ref):
        roots = [row for row in observed['nodes'] if row['id'].lower() == ref.lower()]
    elif ref.startswith('event:/'):
        roots = [row for row in observed['nodes'] if row['path'] == ref]
    else:
        roots = []
    if len(roots) != 1 or roots[0]['entity'] not in {'EventFolder', 'MasterEventFolder'}:
        raise NamespaceVerificationError('Folder counts require an exact EventFolder or MasterEventFolder',
                                         ref=ref, observed_namespace=deepcopy(namespace))
    root = roots[0]
    children = {}
    for row in observed['nodes']:
        children.setdefault(row['parent_id'], []).append(row['id'])
    descendants = set(); pending = [root['id']]
    while pending:
        for identifier in children.get(pending.pop(), []):
            if identifier not in descendants:
                descendants.add(identifier); pending.append(identifier)
    expected = data['expected']
    members = {entity: sorted(row['id'] for row in observed['nodes']
               if row['id'] in descendants and row['entity'] == entity) for entity in sorted(expected)}
    actual = {entity: len(ids) for entity, ids in members.items()}
    mismatches = [{'entity': key, 'expected': value, 'actual': actual[key]}
                  for key, value in sorted(expected.items()) if actual[key] != value]
    result = {'ref': ref, 'check': 'descendant_counts', 'expected': deepcopy(expected),
        'actual': actual, 'members': members, 'root': deepcopy(root), 'mismatches': mismatches,
        'passed': not mismatches, 'namespace_sha256': observed['namespace_sha256'],
        'project_path': observed['project_path'], 'workspace_id': observed['workspace_id'],
        'basis': 'complete_event_namespace_v2', 'root_excluded': True, 'nested_events_included': True,
        'counted_entities': sorted(expected), 'other_entities_unconstrained': True,
        'playback_semantics_verified': False, 'external_consumers_verified': False, 'writes_performed': False}
    if mismatches:
        raise NamespaceVerificationError('Folder count postconditions do not match',
                                         verification=result, observed_namespace=deepcopy(namespace))
    return result


def verify_namespace_counts(adapter, data):
    observations = []
    try:
        for _ in range(2):
            observations.append(adapter.inspect_event_namespace(max_nodes=data.get('max_nodes', 2000)))
        verified = [_verified_namespace(row) for row in observations]
        if verified[0]['namespace_sha256'] != verified[1]['namespace_sha256']:
            raise NamespaceVerificationError('Namespace or project changed during folder count verification')
        return evaluate_namespace_counts(observations[1], data)
    except Exception as exc:
        raise NamespaceVerificationError(str(exc), observed_namespaces=deepcopy(observations),
            observation_error={'type': type(exc).__name__, 'message': str(exc),
                               'details': deepcopy(getattr(exc, 'details', {}))}) from exc
