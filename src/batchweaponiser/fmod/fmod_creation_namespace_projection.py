"""Symbolic creation path/count checks, not a future Studio graph or write grant."""
from copy import deepcopy
import re

from batchweaponiser.fmod.fmod_namespace_verification import _verified_namespace, evaluate_namespace_counts
from batchweaponiser.fmod.fmod_plan import is_safe_fmod_name

CREATIONS = frozenset({'create_event_folder', 'create_event'})


def _bounded_namespace(payload):
    observed = _verified_namespace(payload)
    if (any(len(observed[key]) > 5000 for key in ('nodes', 'model_events', 'known_consumers'))
            or sum(len(row['event_references']) for row in observed['known_consumers']) > 5000 * 32):
        raise ValueError('Creation namespace exceeds the complete read limit')
    if len({n['id'].casefold() for n in observed['nodes']}) != len(observed['nodes']):
        raise ValueError('Namespace contains case-aliased GUIDs')
    return observed


def creation_path_check(data, creation_refs):
    from batchweaponiser.fmod.fmod_path_postconditions import PATH_CHECKS
    ref = data.get('ref')
    return (data.get('check') in PATH_CHECKS and isinstance(ref, str)
            and (ref.startswith('event:/') or ref in creation_refs))


def verify_creation_path_readback(adapter, data, expected):
    """Use actual full censuses and GUIDs; never reuse a predicted namespace."""
    from batchweaponiser.fmod.fmod_path_postconditions import evaluate_path_postcondition, PathPostconditionError
    observations = []
    try:
        for _ in range(2):
            observations.append(_bounded_namespace(adapter.inspect_event_namespace(max_nodes=5000)))
        if observations[0]['namespace_sha256'] != observations[1]['namespace_sha256']:
            raise ValueError('Namespace or project changed during creation path readback')
        result = evaluate_path_postcondition(observations[1], data)
        keys = ('id', 'entity', 'name', 'path', 'parent_id', 'containment')
        actual = [{key: row[key] for key in keys} for row in result['matched']]
        reviewed = [{key: row[key] for key in keys} for row in expected['matched']]
        if (data['ref'] != expected['ref'] or data['check'] != expected['check']
                or expected['passed'] is not True or actual != reviewed):
            raise ValueError('Actual creation path identity differs from the reviewed step')
        if any(observations[1][key] != expected[key] for key in ('project_path', 'workspace_id')):
            raise ValueError('Creation path readback belongs to another project')
        result['creation_identity_verified'] = True
        return result
    except Exception as exc:
        raise PathPostconditionError(str(exc), observations=deepcopy(observations),
            expected=deepcopy(expected), observation_error={'type': type(exc).__name__,
            'message': str(exc), 'details': deepcopy(getattr(exc, 'details', {}))}) from exc


def verify_creation_count_readback(adapter, data, expected):
    """Bind actual counted members/root to the reviewed creation step and receipts."""
    from batchweaponiser.fmod.fmod_namespace_verification import NamespaceVerificationError
    observations = []
    try:
        for _ in range(2):
            observations.append(_bounded_namespace(adapter.inspect_event_namespace(
                max_nodes=data.get('max_nodes', 2000))))
        if observations[0]['namespace_sha256'] != observations[1]['namespace_sha256']:
            raise ValueError('Namespace or project changed during creation count readback')
        result = evaluate_namespace_counts(observations[1], data)
        if (expected['passed'] is not True or data['ref'] != expected['ref']
                or data['expected'] != expected['expected']
                or data.get('max_nodes', 2000) != expected['max_nodes']):
            raise ValueError('Creation count request differs from the reviewed step')
        if any(result[key] != expected[key] for key in ('project_path', 'workspace_id', 'root')):
            raise ValueError('Creation count root or project differs from the reviewed step')
        reviewed_members = {entity: sorted(ids) for entity, ids in expected['member_refs'].items()}
        if result['members'] != reviewed_members:
            raise ValueError('Actual creation count members differ from the reviewed step')
        ids = {identifier for members in result['members'].values() for identifier in members}
        actual_rows = sorted((n for n in observations[1]['nodes'] if n['id'] in ids), key=lambda n: n['id'])
        if actual_rows != sorted(expected['member_rows'], key=lambda n: n['id']):
            raise ValueError('Actual counted member paths or parents differ from the reviewed step')
        result['creation_identity_verified'] = True
        return result
    except Exception as exc:
        raise NamespaceVerificationError(str(exc), observations=deepcopy(observations),
            expected=deepcopy(expected), observation_error={'type': type(exc).__name__,
            'message': str(exc), 'details': deepcopy(getattr(exc, 'details', {}))}) from exc


class CreationNamespaceProjection:
    def __init__(self, adapter):
        self.adapter = adapter
        self.before = None
        self.created = []
        self.steps = []
        self.unknown = []

    def _fresh(self):
        observed = _bounded_namespace(self.adapter.inspect_event_namespace(max_nodes=5000))
        if self.before is None:
            self.before = deepcopy(observed)
            # Establish an independently repeated baseline, not a single reply.
            self._fresh()
        elif self.before['namespace_sha256'] != observed['namespace_sha256']:
            raise ValueError('Live namespace changed during creation projection')
        return observed

    def _resolve(self, ref):
        rows = self.before['nodes'] + self.created
        is_guid = isinstance(ref, str) and re.fullmatch(r'\{[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}\}', ref)
        matches = [row for row in rows if row['path'] == ref or row['id'] == ref
                   or (is_guid and row['id'].lower() == ref.lower())]
        if len(matches) != 1:
            raise ValueError('Creation projection requires an exact unambiguous parent/ref: ' + str(ref))
        return matches[0]

    def add(self, op):
        self._fresh()
        if self.unknown:
            raise ValueError('Cannot project namespace creation after operations: ' + ', '.join(self.unknown))
        parent = self._resolve(op.data['parent_folder'])
        if parent['entity'] not in {'EventFolder', 'MasterEventFolder'}:
            raise ValueError('Creation projection parent must be an exact folder')
        name = op.data['name']
        if not is_safe_fmod_name(name) or name in {'.', '..'}:
            raise ValueError('Creation projection requires an exact safe name')
        path = parent['path'] + ('' if parent['entity'] == 'MasterEventFolder' else '/') + name
        if any(row['path'].casefold() == path.casefold() for row in self.before['nodes'] + self.created):
            raise ValueError('Projected creation collides with an existing or planned path: ' + path)
        identifier = 'op:' + op.id
        if any(row['id'] == identifier for row in self.created):
            raise ValueError('Duplicate creation operation identity')
        row = {'id': identifier, 'path': path, 'name': name, 'parent_id': parent['id'],
               'entity': 'Event' if op.type == 'create_event' else 'EventFolder', 'containment': 'folder'}
        self.created.append(row)
        self.steps.append({'operation_id': op.id, 'kind': 'symbolic_namespace_creation',
                           'created': deepcopy(row), 'runtime_guid_unknown': True})

    def verify(self, op):
        from batchweaponiser.fmod.fmod_verify import validate_verify_request
        validate_verify_request(op.data)
        self._fresh()
        if self.unknown:
            raise ValueError('Cannot project folder counts after operations: ' + ', '.join(self.unknown))
        # Apply the complete public request/budget checks against an existing root
        # and its actual counts. Never manufacture a hash for symbolic op IDs.
        data = deepcopy(op.data)
        data['ref'] = self.before['root_id']
        data['expected'] = {entity: sum(n['entity'] == entity for n in self.before['nodes'])
                            for entity in op.data['expected']}
        evaluate_namespace_counts(self.before, data)
        limit = op.data.get('max_nodes', 2000)
        if (len(self.before['nodes']) + len(self.created) > limit
                or len(self.before['model_events']) + sum(n['entity'] == 'Event' for n in self.created) > limit):
            raise ValueError('Projected namespace exceeds the reviewed count limit')
        root = self._resolve(op.data['ref'])
        if root['entity'] not in {'MasterEventFolder', 'EventFolder'}:
            raise ValueError('Projected folder counts require an exact folder')
        rows = self.before['nodes'] + self.created
        descendants = set()
        pending = [root['id']]
        while pending:
            parent = pending.pop()
            for row in rows:
                if row['parent_id'] == parent and row['id'] not in descendants:
                    descendants.add(row['id'])
                    pending.append(row['id'])
        members = {entity: sorted(n['id'] for n in rows if n['id'] in descendants and n['entity'] == entity)
                   for entity in op.data['expected']}
        actual = {entity: len(ids) for entity, ids in members.items()}
        result = {'operation_id': op.id, 'kind': 'symbolic_namespace_count', 'ref': op.data['ref'],
                  'actual': actual, 'expected': deepcopy(op.data['expected']), 'member_refs': members,
                  'root': deepcopy(root), 'max_nodes': limit,
                  'project_path': self.before['project_path'], 'workspace_id': self.before['workspace_id'],
                  'member_rows': deepcopy(sorted((n for n in rows if n['id'] in descendants
                      and n['entity'] in members), key=lambda n: n['id'])),
                  'passed': actual == op.data['expected'], 'runtime_verification_required': True}
        self.steps.append(result)
        if not result['passed']:
            raise ValueError('Projected folder count postconditions do not match')

    def verify_path(self, op):
        from batchweaponiser.fmod.fmod_path_postconditions import match_namespace_path
        self._fresh()
        if self.unknown:
            raise ValueError('Cannot project creation path checks after operations: ' + ', '.join(self.unknown))
        rows = self.before['nodes'] + self.created
        if len(rows) > 5000:
            raise ValueError('Projected namespace exceeds the path check limit')
        matched = match_namespace_path(rows, op.data, symbolic=True)
        exists = bool(matched)
        result = {'operation_id': op.id, 'kind': 'symbolic_namespace_path',
                  'ref': op.data['ref'], 'check': op.data['check'], 'exists': exists,
                  'matched': deepcopy(matched), 'project_path': self.before['project_path'],
                  'workspace_id': self.before['workspace_id'],
                  'passed': exists if op.data['check'] == 'object_exists' else not exists,
                  'runtime_verification_required': True}
        self.steps.append(result)
        if not result['passed']:
            raise ValueError('Projected creation path postcondition does not match')

    def report(self):
        if self.before is not None:
            self._fresh()
        return {'basis': 'symbolic_creation_namespace', 'baseline': deepcopy(self.before),
                'created': deepcopy(self.created), 'steps': deepcopy(self.steps),
                'unprojected_operations': list(self.unknown), 'runtime_verification_required': True,
                'writes_performed': False, 'predicted_runtime_guids': False}
