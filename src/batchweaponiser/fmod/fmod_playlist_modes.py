"""Copy live observed native playlist modes; no numeric-to-name inference."""
from copy import deepcopy
import hashlib
import re

from batchweaponiser.fmod.fmod_path_preservation import GUID
from batchweaponiser.fmod.fmod_scalars import require_complete_graph, graph_core, _json
from batchweaponiser.fmod.fmod_reference_ownership import reference_ownership

MODE_FIELDS = ('playlistMode', 'playbackMode')
PLAYLIST_EDIT_TYPES = frozenset({'copy_playlist_modes', 'set_playlist_weights'})


def playlist_edit_operation(op):
    from batchweaponiser.fmod.fmod_scalars import is_scoped_scalar
    return op.type in PLAYLIST_EDIT_TYPES or op.type == 'set_property' and is_scoped_scalar(op.data)


def playlist_scalar_composition(plan):
    from batchweaponiser.fmod.fmod_scalars import is_scoped_scalar
    enabled = [op for op in plan.operations if op.enabled]
    return (any(op.type in PLAYLIST_EDIT_TYPES for op in enabled)
            and any(op.type == 'set_property' and is_scoped_scalar(op.data) for op in enabled))


def _values(value):
    if (type(value) is not dict or set(value) != set(MODE_FIELDS)
            or any(type(value[k]) is not int or not 0 <= value[k] <= 2147483647 for k in MODE_FIELDS)):
        raise ValueError('mode copy requires both exact native nonnegative integer enum values')



def is_new_target_mode_copy(data):
    """True when the public copy targets a planned new Event/MultiSound via op: refs."""
    from batchweaponiser.fmod.fmod_plan import is_operation_ref
    return type(data) is dict and (
        is_operation_ref(data.get('event')) or is_operation_ref(data.get('container')))


def validate_new_target_mode_copy(data, prior_refs=None, plan=None):
    """Structural new-target contract: op: identities, existing source, no pre-existing target graph."""
    from batchweaponiser.fmod.fmod_plan import is_operation_ref
    required = {'event', 'container', 'source_event', 'source_container',
                'expected_current', 'source_values', 'expected_source_graph_sha256'}
    if type(data) is not dict or not required <= set(data):
        raise ValueError(
            'new-target mode copy requires prior op: Event/container, existing source identities, source hash and reviewed values')
    extra = set(data) - required - {'declared_targets', 'touches_metadata', 'touches_disk'}
    if extra:
        raise ValueError('new-target mode copy has unreviewed fields: ' + ', '.join(sorted(extra)))
    if 'expected_event_graph_sha256' in data:
        raise ValueError('new-target mode copy cannot bind a pre-existing target Event graph hash')
    if not is_operation_ref(data['event']) or not is_operation_ref(data['container']):
        raise ValueError('new-target mode copy event and container must both be prior op: references')
    if data['event'] == data['container']:
        raise ValueError('mode copy Event and MultiSound must be distinct')
    for field in ('source_event', 'source_container'):
        if type(data[field]) is not str or not GUID.fullmatch(data[field]) or data[field] != data[field].lower():
            raise ValueError('new-target mode copy source references must be exact existing canonical GUIDs')
    if data['source_container'] == data['source_event'] or data['container'] in {data['source_container'], data['source_event']} or data['event'] in {data['source_container'], data['source_event']}:
        raise ValueError('mode copy source and target containers must be distinct')
    if (type(data['expected_source_graph_sha256']) is not str
            or not re.fullmatch('[0-9a-f]{64}', data['expected_source_graph_sha256'])):
        raise ValueError('new-target mode copy needs the complete reviewed source Event graph hash')
    _values(data['expected_current'])
    _values(data['source_values'])
    if prior_refs is not None:
        for field in ('event', 'container'):
            if data[field] not in prior_refs:
                raise ValueError(field + ' refers to an operation that has not created an object yet: ' + data[field])
    if plan is not None:
        _validate_new_target_mode_copy_roles(data, plan)


def _validate_new_target_mode_copy_roles(data, plan):
    by_id = {op.id: op for op in plan.operations}
    def require_op(ref, expected_type, label):
        op = by_id.get(ref[3:] if isinstance(ref, str) and ref.startswith('op:') else None)
        if op is None or not op.enabled:
            raise ValueError(label + ' is not an enabled operation in this plan: ' + str(ref))
        if op.type != expected_type:
            raise ValueError(label + ' must be this plan\'s ' + expected_type + ': ' + ref)
        return op
    event_op = require_op(data['event'], 'create_event', 'mode copy event')
    container_op = require_op(data['container'], 'add_timeline_multi_instrument', 'mode copy container')
    if container_op.data.get('event') != data['event']:
        raise ValueError('mode copy container is not the MultiSound of the referenced new Event')
    ids = [op.id for op in plan.operations]
    if ids.index(event_op.id) > ids.index(container_op.id):
        raise ValueError('mode copy Event must be created before its MultiSound')


def validate_mode_copy_request(data, prior_refs=None, plan=None):
    if is_new_target_mode_copy(data):
        validate_new_target_mode_copy(data, prior_refs=prior_refs, plan=plan)
    else:
        validate_mode_copy(data)


def validate_mode_source_graphs(adapter, data):
    """Live source-only CAS used when the target Event does not exist yet, or has just been created."""
    if type(data.get('expected_source_graph_sha256')) is not str or not re.fullmatch('[0-9a-f]{64}', data['expected_source_graph_sha256']):
        raise ValueError('mode copy needs the complete reviewed source Event graph hash')
    if type(data.get('source_event')) is not str or not GUID.fullmatch(data['source_event']) or data['source_event'] != data['source_event'].lower():
        raise ValueError('mode copy source references must be exact existing canonical GUIDs')
    if type(data.get('source_container')) is not str or not GUID.fullmatch(data['source_container']) or data['source_container'] != data['source_container'].lower():
        raise ValueError('mode copy source references must be exact existing canonical GUIDs')
    if data['source_event'] == data['source_container']:
        raise ValueError('mode copy source Event and MultiSound must be distinct')
    _values(data['source_values'])
    source = adapter.inspect_event_graph(data['source_event'], max_nodes=10000)
    if source.get('graph_sha256') != data['expected_source_graph_sha256']:
        raise ValueError('mode copy source Event changed after preview')
    mode_node(source, data['source_event'], data['source_container'], data['source_values'])
    for ref in (data['source_event'], data['source_container']):
        found = adapter.resolve(ref) or {}
        observed = next(n for n in source['nodes'] if n['id'] == ref)
        if (found.get('isValid') is not True or found.get('id') != ref or found.get('entity') != observed['entity']
                or (found.get('path') or ref) != observed['path']):
            raise ValueError('mode copy live source identity differs from its graph')
    return dict(source_graph=source)


def validate_applied_new_target_mode_graphs(adapter, data, *, created_ids):
    """Post-creation live check: birth modes, this-plan identities, and current source evidence."""
    if 'expected_event_graph_sha256' in data:
        raise ValueError('new-target mode copy cannot bind a pre-existing target Event graph hash')
    created = {str(value).lower() for value in created_ids}
    event, container = data['event'], data['container']
    if type(event) is not str or not GUID.fullmatch(event) or event != event.lower():
        raise ValueError('new-target mode copy requires the created Event GUID')
    if type(container) is not str or not GUID.fullmatch(container) or container != container.lower():
        raise ValueError('new-target mode copy requires the created MultiSound GUID')
    if event not in created or container not in created:
        raise ValueError('new mode target must be this plan\'s created Event/MultiSound')
    if event in {data['source_event'], data['source_container']} or container in {data['source_event'], data['source_container']}:
        raise ValueError('created target reuses a reviewed source identity')
    source = validate_mode_source_graphs(adapter, data)
    source_ids = {n['id'] for n in source['source_graph']['nodes']}
    if event in source_ids or container in source_ids:
        raise ValueError('claimed new target already exists in the source Event graph')
    target = adapter.inspect_event_graph(event, max_nodes=10000)
    target_node = mode_node(target, event, container, data['expected_current'])
    for ref, node in ((event, next(n for n in target['nodes'] if n['id'] == event)), (container, target_node)):
        found = adapter.resolve(ref) or {}
        # New MultiSounds often have no getPath(); treat a missing path as the canonical id.
        if (found.get('isValid') is not True or found.get('id') != ref or found.get('entity') != node['entity']
                or (found.get('path') or ref) != (node.get('path') or ref)):
            raise ValueError('new mode target live identity differs from its graph')
    return dict(target_graph=target, source_graph=source['source_graph'])


def validate_mode_copy(data):
    required = {'event', 'container', 'source_event', 'source_container', 'expected_event_graph_sha256',
                'expected_source_graph_sha256', 'expected_current', 'source_values'}
    if (type(data) is not dict or not required <= set(data)
            or set(data) - required - {'declared_targets', 'touches_metadata', 'touches_disk'}):
        raise ValueError('mode copy requires exact source/target identities, values and both graph hashes')
    for field in ('event', 'container', 'source_event', 'source_container'):
        if type(data[field]) is not str or not GUID.fullmatch(data[field]) or data[field] != data[field].lower():
            raise ValueError('mode copy references must be exact existing canonical GUIDs')
    if data['container'] == data['source_container'] or {data['container'], data['source_container']} & {data['event'], data['source_event']}:
        raise ValueError('mode copy source and target containers must be distinct')
    for field in ('expected_event_graph_sha256', 'expected_source_graph_sha256'):
        if type(data[field]) is not str or not re.fullmatch('[0-9a-f]{64}', data[field]):
            raise ValueError('mode copy needs complete source and target Event graph hashes')
    _values(data['expected_current']); _values(data['source_values'])


def mode_node(graph, event_id, container, values):
    core = require_complete_graph(graph)
    if core['event']['id'] != event_id or any(n['id'] != n['id'].lower() for n in core['nodes']):
        raise ValueError('mode copy graph has a different Event or noncanonical identities')
    nodes = {n['id']: n for n in core['nodes']}
    edges = [(e['source'], e['relationship'], e['target']) for e in core['edges']]
    if len(edges) != len(set(edges)) or nodes.get(event_id, {}).get('entity') != 'Event':
        raise ValueError('mode copy graph has duplicate links or a non-Event owner')
    node = nodes.get(container, {})
    if node.get('entity') != 'MultiSound': raise ValueError('mode copy needs an existing MultiSound')
    reference_ownership(graph, container)
    observed = {k: node.get('properties', {}).get(k) for k in MODE_FIELDS}
    _values(observed)
    if observed != values or any(k in node and (type(node[k]) is not int or node[k] != observed[k]) for k in MODE_FIELDS):
        raise ValueError('mode copy reviewed values changed or graph projections disagree')
    return node


def validate_mode_graphs(adapter, data):
    validate_mode_copy(data)
    target = adapter.inspect_event_graph(data['event'], max_nodes=10000)
    source = target if data['event'] == data['source_event'] else adapter.inspect_event_graph(data['source_event'], max_nodes=10000)
    if target.get('graph_sha256') != data['expected_event_graph_sha256'] or source.get('graph_sha256') != data['expected_source_graph_sha256']:
        raise ValueError('mode copy source or target Event changed after preview')
    target_node = mode_node(target, data['event'], data['container'], data['expected_current'])
    source_node = mode_node(source, data['source_event'], data['source_container'], data['source_values'])
    for graph, event, container, node in [(target, data['event'], data['container'], target_node),
                                        (source, data['source_event'], data['source_container'], source_node)]:
        for ref in (event, container):
            found = adapter.resolve(ref) or {}; observed = next(n for n in graph['nodes'] if n['id'] == ref)
            if (found.get('isValid') is not True or found.get('id') != ref or found.get('entity') != observed['entity']
                    or (found.get('path') or ref) != observed['path']):
                raise ValueError('mode copy live identity differs from its graph')
    return dict(target_graph=target, source_graph=source)


def new_playlist_mode_source_digest(evidence):
    """Recompute source evidence content; a claimed hash cannot bind altered graphs."""
    reviewed=evidence['reviewed'];_values(reviewed['source_values'])
    mode_node(evidence['original_graph'],reviewed['source_event'],reviewed['source_container'],reviewed['source_values'])
    bound={key:evidence[key] for key in ('schema','kind','reviewed','project_identity','source_bindings')}
    bound['original_graph_core']=require_complete_graph(evidence['original_graph'])
    return hashlib.sha256(_json(bound).encode()).hexdigest()


def capture_new_playlist_mode_source(adapter, data):
    """Source evidence for future initialization; never target/write authority.

    Reuse observed paired native values, not semantic names or new-object
    defaults. Exact creation roles, field scope, journal and prefix conservation
    belong to the still-unimplemented new-container executor.
    """
    reviewed=deepcopy(data);observations=[];identities=[]
    try:
        required={'source_event','source_container','source_values','expected_source_graph_sha256'}
        if type(reviewed) is not dict or set(reviewed)!=required:
            raise ValueError('New playlist source requires exact source refs, paired values and full graph hash')
        for field in ('source_event','source_container'):
            if (type(reviewed[field]) is not str or not GUID.fullmatch(reviewed[field])
                    or reviewed[field]!=reviewed[field].lower()):
                raise ValueError('New playlist source requires exact existing canonical GUIDs')
        if reviewed['source_event']==reviewed['source_container']:
            raise ValueError('Source Event and MultiSound must be distinct')
        if (type(reviewed['expected_source_graph_sha256']) is not str
                or not re.fullmatch('[0-9a-f]{64}',reviewed['expected_source_graph_sha256'])):
            raise ValueError('New playlist source requires the complete reviewed Event graph hash')
        _values(reviewed['source_values'])
        def identity():
            info=adapter.check_connection();workspace=(info.details or {}).get('workspace_id')
            if (info.connected is not True or info.target!='fmod'
                    or type(info.project_path) is not str or not info.project_path
                    or not (info.project_path.startswith('/') or re.match(r'^[A-Za-z]:[\\/]',info.project_path)
                            or info.project_path.startswith('\\\\'))
                    or type(info.project_key) is not str or not info.project_key
                    or type(info.tool_version) is not str or not info.tool_version
                    or type(workspace) is not str or not GUID.fullmatch(workspace)):
                raise ValueError('New playlist source requires complete live project identity')
            observed=dict(project_path=info.project_path,project_key=info.project_key,
                workspace_id=workspace.lower(),studio_version=info.tool_version)
            identities.append(deepcopy(observed))
            if observed!=identities[0]:raise ValueError('Project identity changed during playlist source capture')
            return observed
        bindings={}
        for _ in range(2):
            identity()
            graph=adapter.inspect_event_graph(reviewed['source_event'],max_nodes=10000)
            observations.append(deepcopy(graph))  # Keep delivered evidence before completeness/CAS checks.
            core=require_complete_graph(graph)
            if graph['graph_sha256']!=reviewed['expected_source_graph_sha256']:
                raise ValueError('New playlist source graph changed after review')
            mode_node(graph,reviewed['source_event'],reviewed['source_container'],reviewed['source_values'])
            for ref in (reviewed['source_event'],reviewed['source_container']):
                found=adapter.resolve(ref);node=next(n for n in core['nodes'] if n['id']==ref)
                if (type(found) is not dict or found.get('isValid') is not True
                        or found.get('id')!=ref or found.get('entity')!=node['entity']
                        or (found.get('path') or ref)!=node['path'] or adapter.resolve(ref)!=found):
                    raise ValueError('New playlist source identity differs from its original graph')
                stable={key:deepcopy(found.get(key)) for key in ('id','entity','path','isValid')}
                if ref in bindings and bindings[ref]!=stable:
                    raise ValueError('New playlist source identity changed during capture')
                bindings[ref]=stable
            identity()
        if _json(data)!=_json(reviewed):raise ValueError('Reviewed playlist source request changed during capture')
        evidence=dict(schema=1,kind='new_playlist_mode_source',reviewed=reviewed,
            project_identity=deepcopy(identities[0]),source_bindings=bindings,
            original_graph=deepcopy(observations[0]),source_only=True,
            execution_performed=False,creation_roles_verified=False,authorization_included=False,
            target_initialization_implemented=False,native_enum_meanings_verified=False,
            native_qualified=False,public_execution_qualified=False)
        evidence['source_sha256']=new_playlist_mode_source_digest(evidence)
        return evidence
    except BaseException as exc:
        from batchweaponiser.fmod.fmod_core import retain_failure_details
        retain_failure_details(exc,playlist_mode_source_failure=dict(source_request=reviewed,
            observed_graphs=observations,observed_identities=identities,
            execution_performed=False,authorization_included=False))
        raise


def project_mode_graph(graph, data):
    require_complete_graph(graph)
    result = deepcopy(graph)
    if result['event']['id'] == data['event']:
        node = mode_node(result, data['event'], data['container'], data['expected_current'])
        for key in MODE_FIELDS:
            node['properties'][key] = data['source_values'][key]
            if key in node: node[key] = data['source_values'][key]
    result['graph_sha256'] = hashlib.sha256(_json(graph_core(result)).encode()).hexdigest()
    return result


def verify_mode_delta(before, after, data):
    expected = project_mode_graph(before, data)
    if _json(require_complete_graph(expected)) != _json(require_complete_graph(after)):
        raise ValueError('mode copy changed unreviewed graph content or did not copy exact source values')
    if after['event']['id'] == data['event']:
        mode_node(after, data['event'], data['container'], data['source_values'])
    if after['event']['id'] == data['source_event']:
        mode_node(after, data['source_event'], data['source_container'], data['source_values'])


def validate_mode_plan(plan):
    from batchweaponiser.fmod.fmod_plan import FMOD_MUTATING_OPERATION_TYPES, projected_refs
    from batchweaponiser.fmod.fmod_new_playlist_modes import PREFIX_TYPES
    enabled = [op for op in plan.operations if op.enabled]
    copies = [op for op in enabled if op.type == 'copy_playlist_modes']
    if not copies:
        return
    new_copies = [op for op in copies if is_new_target_mode_copy(op.data)]
    existing_copies = [op for op in copies if not is_new_target_mode_copy(op.data)]
    if new_copies and existing_copies:
        raise ValueError('cannot mix new-target and existing-object mode copies in one plan')
    if existing_copies:
        if any(op.type in FMOD_MUTATING_OPERATION_TYPES and not playlist_edit_operation(op) for op in enabled):
            raise ValueError('mode copy plans cannot mix other write families')
        return
    allowed = PREFIX_TYPES | {'copy_playlist_modes'}
    if any(op.type in FMOD_MUTATING_OPERATION_TYPES and op.type not in allowed for op in enabled):
        raise ValueError('new-target mode copy plans cannot mix other write families')
    prior = set()
    for op in enabled:
        if op.type == 'copy_playlist_modes':
            validate_new_target_mode_copy(op.data, prior_refs=prior, plan=plan)
        prior.update(projected_refs(op))


def _live_resolve(adapter, ref):
    found = adapter.resolve(ref)
    if found is None:
        return None
    if found.get('isValid') is True:
        return found
    return None


def _incomplete_inspect_record(observed):
    return bool(isinstance(observed, dict) and observed.get('complete') is not True)


def _complete_live_graph(observed):
    return bool(
        isinstance(observed, dict)
        and observed.get('found') is True
        and observed.get('complete') is True
        and not observed.get('truncated')
        and not observed.get('problems')
        and observed.get('graph_sha256')
    )


def prove_created_mode_target_absent(adapter, event_id, *, container_id=None):
    """Prove a this-plan Event is no longer live after a requested abort.

    Absence is ``resolve`` reporting no live object (``isValid`` is not true).
    A complete live Event graph is a change refusal. An incomplete inspect-by-id
    walk, including an unsaved tombstone, is recorded and is not treated as
    absence or as success. Pre-close graph hashes are not accepted as the
    post-abort CAS.
    """
    row = dict(event=event_id, expected=None, after_abort=True, absence_required=True)
    live = _live_resolve(adapter, event_id)
    row['resolve_live'] = live
    if live is not None:
        raise ValueError('created mode target Event is still live after abort')
    observed = None
    try:
        observed = adapter.inspect_event_graph(event_id, max_nodes=10000)
    except Exception as exc:
        row['inspect_error'] = dict(type=type(exc).__name__, message=str(exc))
    row['observed'] = observed
    if _complete_live_graph(observed):
        raise ValueError('created mode target Event still has a complete live graph after abort')
    if _incomplete_inspect_record(observed):
        row['incomplete_inspect_not_absence'] = True
    if container_id:
        container_live = _live_resolve(adapter, container_id)
        row['container_resolve_live'] = container_live
        if container_live is not None:
            raise ValueError('created mode target MultiSound is still live after abort')
    row['absent'] = True
    return row


def verify_mode_execution(adapter, plan, graphs, created_refs=None, *, after_abort=False):
    created_refs = created_refs or {}
    def resolved(value):
        if isinstance(value, str) and value.startswith('op:'):
            if value not in created_refs:
                raise ValueError('mode close cannot resolve ' + value)
            return created_refs[value]
        return value
    copies = [op for op in plan.operations if op.enabled and op.type == 'copy_playlist_modes']
    created_ids = {str(value).lower() for value in created_refs.values()}
    observations = []
    failed = False

    def observe_live(event, expected_hash, *, mode_checks, expected_field='expected_hash'):
        row = dict(event=event, expected=expected_hash, after_abort=after_abort,
                   expected_field=expected_field)
        observations.append(row)
        try:
            observed = adapter.inspect_event_graph(event, max_nodes=10000)
            row['observed'] = observed
            require_complete_graph(observed)
            if not expected_hash or expected_hash != observed['graph_sha256']:
                raise ValueError('mode Event graph hash changed')
            for container, values in mode_checks:
                mode_node(observed, event, resolved(container), values)
            row['mode_identity_verified'] = True
        except Exception as exc:
            row['error'] = dict(type=type(exc).__name__, message=str(exc))
            return True
        return False

    def created_target(op):
        event_ref = op.data.get('event')
        event = resolved(event_ref)
        return (
            (isinstance(event_ref, str) and event_ref.startswith('op:'))
            or is_new_target_mode_copy(op.data)
            or str(event).lower() in created_ids
        )

    if after_abort:
        seen_sources = set()
        for op in copies:
            event = resolved(op.data['event'])
            source = resolved(op.data['source_event'])
            if created_target(op):
                try:
                    observations.append(prove_created_mode_target_absent(
                        adapter, event, container_id=resolved(op.data.get('container'))))
                except Exception as exc:
                    row = dict(event=event, expected=None, after_abort=True, absence_required=True,
                               error=dict(type=type(exc).__name__, message=str(exc)))
                    details = getattr(exc, 'details', None)
                    if isinstance(details, dict):
                        row.update(details)
                    observations.append(row)
                    failed = True
            else:
                entry = graphs.get(event, {})
                expected = entry.get('draft_hash')
                failed |= observe_live(
                    event, expected,
                    mode_checks=[(op.data['container'], op.data['expected_current'])],
                    expected_field='draft_hash')
            if source not in seen_sources:
                seen_sources.add(source)
                entry = graphs.get(source, {})
                expected = entry.get('draft_hash') or entry.get('expected_hash')
                failed |= observe_live(
                    source, expected,
                    mode_checks=[(op.data['source_container'], op.data['source_values'])],
                    expected_field='draft_hash' if entry.get('draft_hash') else 'expected_hash')
    else:
        checks = {}
        for op in copies:
            event = resolved(op.data['event'])
            source = resolved(op.data['source_event'])
            checks.setdefault(event, []).append((op.data['container'], op.data['source_values']))
            checks.setdefault(source, []).append((op.data['source_container'], op.data['source_values']))
        for event in sorted(checks):
            expected = graphs.get(event, {}).get('expected_hash')
            failed |= observe_live(event, expected, mode_checks=checks[event])

    if failed:
        error = ValueError('Final source/target mode graph changed or could not be verified')
        error.details = dict(mode_graph_observations=observations)
        raise error
    return observations
