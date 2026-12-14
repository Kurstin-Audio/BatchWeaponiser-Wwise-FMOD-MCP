"""Read-only command configuration, not an enum map or runtime action proof."""
from copy import deepcopy
import math

from batchweaponiser.fmod.fmod_path_preservation import GUID, digest
from batchweaponiser.fmod.fmod_scalars import scalar_equal


def command_check_refs(data):
    expected = data.get('expected')
    return [data.get('ref'), data.get('event'),
            expected.get('target') if type(expected) is dict else None]


def _finite(value):
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def command_project_identity(adapter, *, required_version=None):
    """Require the same explicit live identity for census and configuration."""
    info = adapter.check_connection()
    workspace = (info.details or {}).get('workspace_id')
    if (info.connected is not True or info.target != 'fmod'
            or type(info.project_path) is not str or not info.project_path
            or type(info.tool_version) is not str or not info.tool_version
            or type(workspace) is not str or not GUID.fullmatch(workspace)):
        raise ValueError('command verification requires readable live project/workspace/version')
    identity = dict(project_path=info.project_path, workspace_id=workspace, studio_version=info.tool_version)
    if required_version is not None:
        from batchweaponiser.fmod.fmod_version import studio_version_evidence
        evidence = studio_version_evidence(info)
        if tuple(info.version_tuple) != required_version:
            raise ValueError('Start/Stop enum evidence is qualified only for Studio 2.03.14')
        identity.update(version_tuple=list(info.version_tuple), studio_version_evidence=evidence)
    return identity


def validate_command_check(data):
    from batchweaponiser.fmod.fmod_plan import is_plan_ref
    if data.get('check') != 'command_configuration' or set(data) - {
        'check', 'ref', 'event', 'expected', 'max_nodes',
        'declared_targets', 'touches_metadata', 'touches_disk'}:
        raise ValueError('command_configuration accepts only exact configuration fields')
    if any(type(ref) is not str or not is_plan_ref(ref) for ref in command_check_refs(data)):
        raise ValueError('command_configuration requires exact command, Event and target references')
    expected = data.get('expected')
    if type(expected) is not dict or set(expected) != {'target', 'command_type', 'target_value'}:
        raise ValueError('command_configuration requires target, native command_type and target_value')
    if type(expected['command_type']) is not int or not 0 <= expected['command_type'] <= 2147483647:
        raise ValueError('command_type must be an explicit native integer, not an action name')
    if not _finite(expected['target_value']):
        raise ValueError('target_value must be an explicit finite number')
    cap = data.get('max_nodes', 2000)
    if type(cap) is not int or not 1 <= cap <= 10000:
        raise ValueError('command max_nodes must be an integer in 1..10000')


def verify_command_configuration(adapter, data, *, required_version=None):
    from batchweaponiser.fmod.fmod_verify import FmodVerificationError, _stable_event, _owned_ids
    validate_command_check(data)
    result = dict(check='command_configuration', ref=data['ref'], event=data['event'],
        expected=deepcopy(data['expected']), passed=False, configuration_sha256=None,
        observations=[], mismatches=[], writes_performed=False,
        playback_semantics_verified=False, command_enum_meaning_verified=False,
        inverse_consumers_verified=False, external_consumers_verified=False,
        other_properties_unconstrained=True, basis='same_stable_event_graph_command_configuration')
    try:
        before = command_project_identity(adapter, required_version=required_version)
        bindings = {}
        for ref in command_check_refs(data):
            row = adapter.resolve(ref)
            if (type(row) is not dict or row.get('isValid') is not True
                    or type(row.get('id')) is not str or not GUID.fullmatch(row['id'])):
                raise ValueError('command reference is not a live GUID: ' + ref)
            bindings[ref] = deepcopy(row)
        source, owner, target = [bindings[ref] for ref in command_check_refs(data)]
        if source.get('entity') != 'CommandSound' or owner.get('entity') != 'Event':
            raise ValueError('command configuration requires a CommandSound and exact owner Event')
        if target.get('entity') not in {'Event', 'Snapshot', 'GameParameter'}:
            raise ValueError('command target concrete type is not yet supported by this verifier')
        graphs, core, event = _stable_event(adapter, data['event'], data.get('max_nodes', 2000), result)
        result['observations'] = deepcopy(graphs)
        if event != owner:
            raise ValueError('command owner identity changed')
        nodes = {node['id']: node for node in core['nodes']}
        for row in (source, target):
            node = nodes.get(row['id'])
            if (node is None or node['entity'] != row['entity']
                    or node['path'] != (row.get('path') or row['id'])):
                raise ValueError('command reference identity is absent or differs from its graph')
        if source['id'] not in _owned_ids(core, owner['id']):
            raise ValueError('command is not an owned descendant of the exact Event')
        edges = [e['target'] for e in core['edges'] if e['source'] == source['id']
                 and e['relationship'] == 'commandTarget']
        if len(edges) != 1:
            raise ValueError('command target must have exactly one complete graph edge')
        props = nodes[source['id']]['properties']
        command_type, value = props.get('commandType'), props.get('targetValue')
        if type(command_type) is not int or not 0 <= command_type <= 2147483647 or not _finite(value):
            raise ValueError('command native scalar evidence is missing or malformed')
        actual = dict(target=edges[0], command_type=command_type, target_value=value)
        expected = {**data['expected'], 'target': target['id']}
        result.update(actual=actual, resolved_expected=expected,
                      graph_sha256=graphs[-1]['graph_sha256'], project_identity=before)
        result['mismatches'] = [dict(field=k, expected=expected[k], actual=actual[k])
                                for k in expected if not scalar_equal(expected[k], actual[k])]
        for ref, row in bindings.items():
            if adapter.resolve(ref) != row:
                raise ValueError('command reference changed during verification')
        if command_project_identity(adapter, required_version=required_version) != before:
            raise ValueError('command project identity changed during verification')
        if result['mismatches']:
            raise ValueError('command configuration differs from the reviewed values')
        result['configuration_sha256'] = digest(dict(project_identity=before,
            graph_sha256=result['graph_sha256'], command_id=source['id'], expected=expected, actual=actual))
        result['passed'] = True
        return result
    except Exception as exc:
        if isinstance(exc, FmodVerificationError):
            result['read_failure'] = deepcopy(exc.details)
        raise FmodVerificationError(str(exc), **result) from exc
