"""Specialized EventSound planning and validation; no generic reference fallback.

Use the existing FMOD authorization_scope parameter, with the dedicated exact
schema-1 Event reference grant. No shared OperationType or Wwise API changes.
Public dispatch uses the dedicated journal/Token/Metadata/session executor;
this read-only module does not mint tokens or call setters. Dispatch support
does not assert production or runtime qualification for every deployment.
"""
from copy import deepcopy
from pathlib import Path

from batchweaponiser.fmod.fmod_event_reference_contract import _checked_contract, normalize_event_reference_authorization, prepare_event_reference_contract
from batchweaponiser.fmod.fmod_event_reference_preview import preview_event_reference_change, _identity
from batchweaponiser.fmod.fmod_event_reference_metadata import prepare_event_reference_metadata, read_event_reference_metadata_content
from batchweaponiser.fmod.fmod_event_reference_journal import event_reference_source_manifest
from batchweaponiser.fmod.fmod_plan import make_fmod_plan, validate_offline, normalize_fmod_operations
from batchweaponiser.core.operation_plan import normalize_plan
from batchweaponiser.fmod.fmod_source_sync import _hash


def has_event_reference_operation(plan):
    return any(op.enabled and op.type == 'set_reference' and op.data.get('relationship') == 'event'
               for op in plan.operations)


def draft_event_reference_operation_plan(contract):
    core = _checked_contract(contract)
    refs = core['resolved']
    data = {'id': 'event_reference', 'type': 'set_reference', 'relationship': 'event',
        'event': refs['owner']['id'], 'ref': refs['instrument']['id'],
        'value': refs['destination']['id'], 'expected_current': refs['previous']['id'],
        'expected_event_graph_sha256': _hash(core['before']['graphs'][refs['owner']['id']]),
        'expected_reference_contract_sha256': contract['contract_sha256'],
        'max_nodes': core['request']['max_nodes']}
    # Preserve the original request spellings: they are bound by the contract
    # hash too. Replacing path input with GUID changes that reviewed request.
    data.update(event=core['request']['event'], **core['request']['change'])
    plan = make_fmod_plan('Retarget the explicitly authorized existing EventSound', [data]).to_dict()
    plan['authorization_scope'] = deepcopy(core['authorization_scope'])
    plan['apply_supported'] = False
    plan['required_write_gates'] = ['independent acknowledged live Apply preview and one-use token',
                                  'exact project, scope, graph, Metadata and source revalidation']
    return plan


def validate_event_reference_operation_plan(plan, authorization_scope, adapter=None):
    if plan.target != 'fmod' or not has_event_reference_operation(plan):
        raise ValueError('A dedicated FMOD EventSound retarget plan is required')
    normalized = plan.to_dict()
    normalized['operations'] = normalize_fmod_operations(normalized['operations'])
    plan = normalize_plan(normalized)
    enabled = [op for op in plan.operations if op.enabled]
    if len(enabled) != 1:
        raise ValueError('EventSound retarget requires exactly one isolated operation; no mixed writes')
    op = enabled[0]
    allowed = {'ref', 'relationship', 'value', 'expected_current', 'event', 'expected_event_graph_sha256',
               'expected_reference_contract_sha256', 'max_nodes', 'declared_targets',
               'touches_metadata', 'touches_disk'}
    if set(op.data) - allowed:
        raise ValueError('Unsupported EventSound retarget operation fields')
    errors, warnings = validate_offline(op, set())
    if errors:
        raise ValueError('; '.join(errors))
    scope = normalize_event_reference_authorization(authorization_scope)
    result = deepcopy(plan.to_dict())
    for row in result['operations']:
        row.update(status='validated' if row.get('enabled', True) else 'skipped', errors=[],
                   warnings=list(warnings) if row.get('enabled', True) else [])
    result.update(status='validated', errors=[], authorization_scope=scope,
        event_reference_live_validation_required=adapter is None, authorization_verified=False,
        apply_supported=False, confirmation=None,
        required_write_gates=['independent acknowledged live Apply preview and one-use token',
                             'exact project, scope, graph, Metadata and source revalidation'])
    if adapter is None:
        return result
    report = preview_event_reference_change(adapter, op.data['event'],
        {key: op.data[key] for key in ('ref', 'value', 'expected_current')}, max_nodes=op.data['max_nodes'])
    contract = prepare_event_reference_contract(report, scope)
    owner = contract['resolved']['owner']['id']
    if (contract['contract_sha256'] != op.data['expected_reference_contract_sha256']
            or _hash(contract['before']['graphs'][owner]) != op.data['expected_event_graph_sha256']):
        raise ValueError('EventSound retarget graph or full reference contract changed after drafting')
    dirty = adapter.is_dirty()
    if dirty.get('known') is not True or dirty.get('dirty') is not False:
        raise ValueError('EventSound writable-plan validation requires a known clean project')
    identity = contract['project_identity']
    metadata_root = Path(identity['project_path']).parent / 'Metadata'
    before = read_event_reference_metadata_content(metadata_root)
    metadata = prepare_event_reference_metadata(contract, before)
    sources = event_reference_source_manifest()
    # Cross-component consistency: changes while reading source/files may not
    # silently update the originally reviewed engine baseline.
    again = preview_event_reference_change(adapter, op.data['event'],
        {key: op.data[key] for key in ('ref', 'value', 'expected_current')}, max_nodes=op.data['max_nodes'])
    current = prepare_event_reference_contract(again, scope)
    dirty_after = adapter.is_dirty()
    if (current != contract or _identity(adapter.check_connection()) != identity
            or dirty_after.get('known') is not True or dirty_after.get('dirty') is not False
            or read_event_reference_metadata_content(metadata_root) != before
            or event_reference_source_manifest() != sources):
        raise ValueError('EventSound project, Metadata or source changed during plan binding')
    binding = {'contract': contract, 'metadata_contract': metadata, 'sources': sources,
        'declared_guids': sorted({row['id'] for row in contract['resolved'].values()}),
        'runtime_qualified': False, 'dispatch_supported': True}
    binding['binding_sha256'] = _hash(binding)
    result.update(authorization_verified=True, event_reference_execution=binding, apply_supported=True)
    return result
