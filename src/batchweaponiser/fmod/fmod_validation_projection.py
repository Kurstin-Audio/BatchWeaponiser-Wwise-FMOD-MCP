"""Read-only ordered projection for cataloged scalar and reference plans.

This is neither execution nor permission. Unknown preceding mutations block
dependent existing-object postconditions; they never become an unchanged model.
Every original baseline is rechecked from the live adapter before overlaying it.
"""
from copy import copy, deepcopy
import hashlib

from batchweaponiser.fmod.fmod_plan import FMOD_MUTATING_OPERATION_TYPES
from batchweaponiser.fmod.fmod_scalars import is_scoped_scalar, require_complete_graph, validate_scalar_graph, graph_core, _json
from batchweaponiser.fmod.fmod_verify import verify_fmod_readonly
from batchweaponiser.fmod.fmod_references import REFERENCE_RULES, validate_reference_graph, validate_bank_assignment_graph
from batchweaponiser.fmod.fmod_reference_projection import project_reference_graph, project_bank_assignment
from batchweaponiser.fmod.fmod_relationship_checks import graph_relationship_check

_CHECKS = {'property_equals', 'object_properties', 'descendant_counts', 'object_reference', 'soundbank_inclusion', 'playlist_configuration', 'command_configuration', 'event_action'}


def _projectable(op):
    return ((op.type == 'set_property' and is_scoped_scalar(op.data))
            or op.type == 'set_playlist_weights'
            or op.type == 'copy_playlist_modes'
            or (op.type == 'set_reference' and op.data.get('relationship') in REFERENCE_RULES)
            or (op.type == 'assign_to_bank' and 'expected_banks' in op.data
                and not str(op.data.get('event', '')).startswith('op:')))


def projection_for_plan(adapter, plan):
    inner=_operation_projection_for_plan(adapter,plan)
    from batchweaponiser.fmod.fmod_creation_reservations import RULES,CreationReservationProjection
    if sum(op.enabled and op.type in RULES for op in plan.operations)>1:
        return CreationReservationProjection(adapter,inner)
    return inner


def _operation_projection_for_plan(adapter, plan):
    from batchweaponiser.fmod.fmod_playlist_modes import playlist_scalar_composition
    composed = playlist_scalar_composition(plan)
    from batchweaponiser.fmod.fmod_envelope_creation import standalone_envelope,EnvelopeBatchValidation
    if sum(op.enabled and standalone_envelope(op) for op in plan.operations)>1:
        return EnvelopeBatchValidation(adapter,plan)
    from batchweaponiser.fmod.fmod_namespace_verification import namespace_count_request
    from batchweaponiser.fmod.fmod_creation_namespace_projection import CREATIONS, creation_path_check
    creation_refs = {'op:' + op.id for op in plan.operations if op.enabled and op.type in CREATIONS}
    namespace_creations = (bool(creation_refs)
                           and any(op.enabled and op.type == 'verify' and
                                   (namespace_count_request(op.data) or creation_path_check(op.data, creation_refs))
                                   for op in plan.operations))
    if namespace_creations:
        return ScalarValidationProjection(adapter, namespace_creations=creation_refs)
    mutated = False; modeled = False
    for op in plan.operations:
        if not op.enabled: continue
        if _projectable(op) and modeled:
            return ScalarValidationProjection(adapter, playlist_scalar_composed=composed)
        if (op.type == 'verify' and (op.data.get('check') in _CHECKS or graph_relationship_check(op.data)) and mutated
                and (op.data['check'] != 'property_equals' or modeled
                     or str(op.data.get('ref','')).startswith('op:'))):
            return ScalarValidationProjection(adapter, playlist_scalar_composed=composed)
        mutated |= op.type in FMOD_MUTATING_OPERATION_TYPES
        modeled |= _projectable(op)
    return None


class ScalarValidationProjection:
    def __init__(self, adapter, *, namespace_creations=False, playlist_scalar_composed=False):
        self.adapter = adapter
        self.events = {}; self.fields = {}; self.steps = []; self.unknown = []; self.leaves = {}
        from batchweaponiser.fmod.fmod_creation_namespace_projection import CreationNamespaceProjection
        self.namespace = CreationNamespaceProjection(adapter) if namespace_creations else None
        self.creation_refs = namespace_creations or set()
        self.playlist_scalar_composed = playlist_scalar_composed
        # Private validation view only. Do not modify the live adapter's methods
        # or pass this view to an executor, bridge caller or tool registration.
        self.view = copy(adapter)
        self.view.resolve = self.resolve
        self.view.describe_object = self.describe_object
        self.view.inspect_event_graph = self.inspect_event_graph
        from batchweaponiser.fmod.fmod_playlist_projection import PlaylistValidationProjection
        self.playlists = PlaylistValidationProjection(self)
        self.view.inspect_event_playlists = self.playlists.inspect
        from batchweaponiser.fmod.fmod_created_bank_projection import CreatedBankMembershipProjection
        self.created_banks = CreatedBankMembershipProjection(adapter)
        from batchweaponiser.fmod.fmod_created_reference_projection import CreatedReferenceProjection
        self.created_references = CreatedReferenceProjection(adapter)

    def resolve(self, ref):
        return self.adapter.resolve(ref)

    def _leaf(self, destination):
        ref = destination['id']
        node = self.adapter.inspect_reference_leaf(ref)
        identity = self.adapter.resolve(ref)
        if (identity != destination or node.get('id') != ref
                or node.get('entity') != destination['entity']
                or node.get('path') != (destination.get('path') or ref)):
            raise ValueError('Reference destination identity changed during projection')
        evidence = {'identity': deepcopy(identity), 'node': deepcopy(node)}
        if ref in self.leaves and _json(self.leaves[ref]) != _json(evidence):
            raise ValueError('Reference destination leaf changed during ordered validation')
        self.leaves[ref] = evidence
        return node

    def _fresh(self, event_id):
        entry = self.events[event_id]
        live = self.adapter.inspect_event_graph(entry['ref'], max_nodes=10000)
        if (require_complete_graph(live) != require_complete_graph(entry['before'])
                or live['graph_sha256'] != entry['before']['graph_sha256']):
            raise ValueError('Live Event baseline changed during ordered validation')
        found = self.adapter.resolve(entry['ref'])
        if found != entry['identity']:
            raise ValueError('Live Event identity changed during ordered validation')
        for leaf in list(self.leaves.values()):
            self._leaf(leaf['identity'])
        return entry

    def inspect_event_graph(self, ref, *, max_nodes):
        found = self.adapter.resolve(ref) or {}
        if found.get('id') not in self.events:
            return self.adapter.inspect_event_graph(ref, max_nodes=max_nodes)
        entry = self._fresh(found['id'])
        if len(entry['expected']['nodes']) > max_nodes:
            raise ValueError('Projected Event graph exceeds the requested read limit')
        return deepcopy(entry['expected'])

    def describe_object(self, ref):
        row = self.adapter.describe_object(ref)
        if not isinstance(row, dict): return row
        row = deepcopy(row)
        for (identifier, prop), change in self.fields.items():
            if identifier == row.get('id'):
                entry = self._fresh(change['event_id'])
                baseline = next(n for n in entry['before']['nodes'] if n['id'] == identifier)
                from batchweaponiser.fmod.fmod_scalars import scalar_equal
                if prop not in row.get('properties', {}) or not scalar_equal(row['properties'][prop], baseline['properties'][prop]):
                    raise ValueError('Described scalar differs from the original Event baseline')
                row['properties'][prop] = deepcopy(change['value'])
        return row

    def validate(self, op, prior_refs):
        if self.created_references.handles(op):
            errors,warnings=self.adapter.validate_operation_live(op,prior_refs)
            if errors:return errors,warnings
            try:self.created_references.validate(op)
            except (ValueError,KeyError) as exc:return [str(exc)],warnings
            self.created_banks.observe(op)
            if op.type in FMOD_MUTATING_OPERATION_TYPES:self.unknown.append(op.id)
            return [],warnings
        if self.created_banks.handles(op):
            errors,warnings=self.adapter.validate_operation_live(op,prior_refs)
            if errors:return errors,warnings
            try:
                self.created_banks.validate(op)
                self.created_references.observe(op)
            except (ValueError,KeyError) as exc:return [str(exc)],warnings
            if op.type in FMOD_MUTATING_OPERATION_TYPES:self.unknown.append(op.id)
            return [],warnings
        if self.namespace is not None:
            from batchweaponiser.fmod.fmod_creation_namespace_projection import CREATIONS, creation_path_check
            from batchweaponiser.fmod.fmod_namespace_verification import namespace_count_request
            try:
                if op.type in CREATIONS:
                    errors, warnings = self.adapter.validate_operation_live(op, prior_refs)
                    if not errors:
                        self.namespace.add(op)
                        self.created_banks.observe(op)
                        self.created_references.observe(op)
                        self.unknown.append(op.id)
                    return errors, warnings
                if op.type == 'verify' and namespace_count_request(op.data):
                    self.namespace.verify(op)
                    return [], []
                if op.type == 'verify' and creation_path_check(op.data, self.creation_refs):
                    self.namespace.verify_path(op)
                    return [], []
                # These fixed operations do not author Event/EventFolder browser
                # entries or paths. This symbolic exemption applies only to
                # namespace projection, never runtime graph/Metadata checks.
                namespace_preserving = op.type in {
                    'import_audio', 'create_bank', 'create_mixer_group',
                    'assign_to_bank', 'route_event_output',
                    'create_timeline_track', 'add_timeline_multi_instrument',
                    'add_timeline_event_instrument', 'add_timeline_programmer_sound', 'add_playlist_single_sound',
                    'initialize_playlist_weights',
                    'add_command_sound',
                    'copy_playlist_modes',
                }
                if op.type in FMOD_MUTATING_OPERATION_TYPES and not namespace_preserving:
                    self.namespace.unknown.append(op.id)
            except (ValueError, KeyError) as exc:
                return [str(exc)], []
        if op.type == 'verify' and (op.data.get('check') in _CHECKS or graph_relationship_check(op.data)):
            deferred_fields = {'object_reference': ('ref', 'event', 'expected'),
                              'relationship_contains': ('ref', 'event', 'expected'),
                              'soundbank_inclusion': ('ref', 'object_ref')}.get(op.data.get('check'), ('ref',))
            refs = [op.data.get(field, '') for field in deferred_fields]
            if op.data.get('check') == 'event_action':
                from batchweaponiser.fmod.fmod_event_action_verification import event_action_refs
                refs = event_action_refs(op.data)
            if op.data.get('check') == 'command_configuration':
                from batchweaponiser.fmod.fmod_command_verification import command_check_refs
                refs = command_check_refs(op.data)
            if op.data.get('check') == 'playlist_configuration':
                from batchweaponiser.fmod.fmod_playlist_verification import playlist_check_refs
                refs = playlist_check_refs(op.data)
                # Use an independently complete baseline, never the cataloged
                # graph or stale pre-write values, for weight or mode-copy plans.
                if any(step.get('kind') != 'projected_verification' for step in self.steps) or self.unknown:
                    if not self.playlists.eligible() and not any(str(ref).startswith('op:') for ref in refs):
                        return ['Cannot project existing playlist configuration after preceding mutations'], []
            if any(str(ref).startswith('op:') for ref in refs):
                return self.adapter.validate_operation_live(op, prior_refs)
            if self.unknown:
                return ['Cannot project this existing-object postcondition after operations: ' + ', '.join(self.unknown)], []
            data = deepcopy(op.data)
            if data['check'] == 'property_equals':
                data.update(check='object_properties', expected={data['property']: data['expected']})
            try:
                result = verify_fmod_readonly(self.view, data)
                self.steps.append({'operation_id': op.id, 'kind': 'projected_verification',
                    'result': result, 'runtime_verification_required': True})
                return [], []
            except ValueError as exc:
                self.steps.append({'operation_id': op.id, 'kind': 'projection_failure',
                    'message': str(exc), 'details': deepcopy(getattr(exc, 'details', {}))})
                return [str(exc)], []
        from batchweaponiser.fmod.fmod_playlist_modes import is_new_target_mode_copy, validate_mode_source_graphs
        if op.type == 'copy_playlist_modes' and is_new_target_mode_copy(op.data):
            errors, warnings = self.adapter.validate_operation_live(op, prior_refs)
            if errors:
                return errors, warnings
            try:
                evidence = validate_mode_source_graphs(self.view, op.data)
            except (ValueError, KeyError, TypeError) as exc:
                return [str(exc)], []
            self.steps.append({
                'operation_id': op.id,
                'kind': 'new_target_mode_copy_source_projection',
                'source_event': op.data['source_event'],
                'source_container': op.data['source_container'],
                'expected_source_graph_sha256': evidence['source_graph']['graph_sha256'],
                'source_values': dict(op.data['source_values']),
                'expected_current': dict(op.data['expected_current']),
                'runtime_birth_verification_required': True,
                'playback_semantics_verified': False,
            })
            return [], warnings
        if _projectable(op) and not self.unknown:
            try:
                found = self.adapter.resolve(op.data['event']) or {}
                event_id = found.get('id')
                if not event_id: raise ValueError('Projected operation Event does not resolve')
                if event_id not in self.events:
                    graph = self.adapter.inspect_event_graph(op.data['event'], max_nodes=10000)
                    require_complete_graph(graph)
                    self.events[event_id] = {'ref': op.data['event'], 'identity': deepcopy(found),
                        'before': deepcopy(graph), 'expected': deepcopy(graph)}
                entry = self._fresh(event_id)
                if entry['before']['graph_sha256'] != op.data['expected_event_graph_sha256']:
                    raise ValueError('Every projected operation must bind the same original Event graph')
                projected = deepcopy(op)
                projected.data['expected_event_graph_sha256'] = entry['expected']['graph_sha256']
                if op.type == 'copy_playlist_modes':
                    source_ref = op.data['source_event']
                    source_id = (self.adapter.resolve(source_ref) or {}).get('id')
                    if not source_id: raise ValueError('Mode copy source Event does not resolve')
                    if source_id not in self.events:
                        graph = self.adapter.inspect_event_graph(source_ref, max_nodes=10000)
                        require_complete_graph(graph)
                        self.events[source_id] = dict(ref=source_ref, identity=deepcopy(self.adapter.resolve(source_ref)),
                            before=deepcopy(graph), expected=deepcopy(graph))
                    source_entry = self._fresh(source_id)
                    if source_entry['before']['graph_sha256'] != op.data['expected_source_graph_sha256']:
                        raise ValueError('Mode copy must bind the original source Event graph')
                    projected.data['expected_source_graph_sha256'] = source_entry['expected']['graph_sha256']
                if op.type == 'assign_to_bank':
                    # Every authored expected_banks set binds the original live
                    # Event, matching the existing Apply batch-cache contract.
                    validate_bank_assignment_graph(self.adapter, op.data)
                    projected.data['expected_banks'] = sorted(e['target'] for e in entry['expected']['edges']
                        if e['source'] == event_id and e['relationship'] == 'banks')
                errors, warnings = self.view.validate_operation_live(projected, prior_refs)
                if errors: return errors, warnings
                if op.type == 'copy_playlist_modes':
                    from batchweaponiser.fmod.fmod_playlist_modes import validate_mode_graphs, project_mode_graph, MODE_FIELDS
                    evidence = validate_mode_graphs(self.view, projected.data)
                    entry['expected'] = project_mode_graph(evidence['target_graph'], projected.data)
                    for field in MODE_FIELDS:
                        self.fields[(op.data['container'], field)] = dict(event_id=event_id, value=op.data['source_values'][field])
                    self.steps.append(dict(operation_id=op.id, kind='playlist_modes_projection', event_id=event_id,
                        source_event=source_id, values=deepcopy(op.data['source_values']),
                        expected_graph_sha256=entry['expected']['graph_sha256']))
                    return [], warnings
                if op.type == 'set_playlist_weights':
                    from batchweaponiser.fmod.fmod_playlist_edit import validate_weight_graph, project_weights
                    evidence = validate_weight_graph(self.view, projected.data)
                    after = project_weights(evidence['graph'], projected.data)
                    entry['expected'] = after
                    for row in op.data['entries']:
                        self.fields[(row['weight'], 'percentage')] = dict(event_id=event_id, value=row['percentage'])
                    self.steps.append(dict(operation_id=op.id, kind='playlist_weights_projection', event_id=event_id,
                        entries=deepcopy(op.data['entries']), expected_graph_sha256=after['graph_sha256']))
                    return [], warnings
                if op.type == 'assign_to_bank':
                    evidence = validate_bank_assignment_graph(self.view, projected.data)
                    after = project_bank_assignment(evidence, self._leaf(evidence['bank']))
                    entry['expected'] = after
                    self.steps.append({'operation_id': op.id, 'kind': 'bank_projection',
                        'event_id': event_id, 'bank_id': evidence['bank']['id'],
                        'before': evidence['expected_ids'],
                        'after': sorted(e['target'] for e in after['edges']
                            if e['source'] == event_id and e['relationship'] == 'banks'),
                        'expected_graph_sha256': after['graph_sha256']})
                    return [], warnings
                if op.type == 'set_reference':
                    evidence = validate_reference_graph(self.view, projected.data)
                    leaf = self._leaf(evidence['destination'])
                    after = project_reference_graph(evidence, op.data['relationship'], leaf)
                    entry['expected'] = after
                    self.steps.append({'operation_id': op.id, 'kind': 'reference_projection',
                        'event_id': event_id, 'target_id': evidence['target']['id'],
                        'relationship': op.data['relationship'], 'before': evidence['previous']['id'],
                        'after': evidence['destination']['id'], 'expected_graph_sha256': after['graph_sha256']})
                    return [], warnings
                evidence = validate_scalar_graph(self.view, projected.data)
                target = evidence['target']['id']; prop = op.data['property']; value = op.data['value']
                after = deepcopy(entry['expected'])
                node = next(n for n in after['nodes'] if n['id'] == target)
                node['properties'][prop] = deepcopy(value)
                if prop in node: node[prop] = deepcopy(value)
                if prop == 'maxVoices': after['event'][prop] = value
                after['graph_sha256'] = hashlib.sha256(_json(graph_core(after)).encode()).hexdigest()
                entry['expected'] = after
                self.fields[(target, prop)] = {'event_id': event_id, 'value': deepcopy(value)}
                self.steps.append({'operation_id': op.id, 'kind': 'scalar_projection', 'event_id': event_id,
                    'target_id': target, 'property': prop, 'before': op.data['expected_current'],
                    'after': deepcopy(value), 'expected_graph_sha256': after['graph_sha256']})
                return [], warnings
            except (ValueError, KeyError) as exc:
                return [str(exc)], []
        errors, warnings = self.adapter.validate_operation_live(op, prior_refs)
        if not errors:
            try:
                self.created_banks.observe(op)
                self.created_references.observe(op)
            except ValueError as exc:return [str(exc)],warnings
        if not errors and op.type in FMOD_MUTATING_OPERATION_TYPES:
            self.unknown.append(op.id)
        return errors, warnings

    def report(self):
        for event_id in self.events: self._fresh(event_id)
        result = {'schema': 1, 'execution_performed': False, 'runtime_verification_required': True,
            'events': {key: {'before_graph_sha256': value['before']['graph_sha256'],
                             'expected_graph_sha256': value['expected']['graph_sha256']}
                       for key, value in sorted(self.events.items())},
            'steps': deepcopy(self.steps), 'unprojected_operations': list(self.unknown),
            'reference_leaves': {ref: {'identity': deepcopy(row['identity']),
                'node_sha256': hashlib.sha256(_json(row['node']).encode()).hexdigest()}
                for ref, row in sorted(self.leaves.items())}}
        if self.namespace is not None:
            result['creation_namespace'] = self.namespace.report()
        if self.created_banks.steps:
            result['created_bank_membership'] = self.created_banks.report()
        if self.created_references.steps or self.created_references.membership.steps:
            result['created_references'] = self.created_references.report()
        if self.playlists.baselines:
            result['playlist_baselines'] = self.playlists.report()
        if self.playlist_scalar_composed:
            from batchweaponiser.fmod.fmod_playlist_composition import reviewed_playlist_scalar_baselines
            result['playlist_scalar_baselines'] = reviewed_playlist_scalar_baselines(
                {key: value['before'] for key, value in self.events.items()})
        return result
