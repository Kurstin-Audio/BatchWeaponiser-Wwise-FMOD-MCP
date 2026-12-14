"""Fresh independent EventSound observations for the owning Apply pipeline.

Only fixed read methods are called. Persistent journals and Bridge replies are
not substituted for current evidence; public mutation dispatch remains gated.
"""
from copy import deepcopy
from types import SimpleNamespace
import re

from batchweaponiser.fmod.fmod_event_reference_contract import _checked_contract, _snapshot, verify_event_reference_transition
from batchweaponiser.fmod.fmod_event_reference_preview import _census, _identity
from batchweaponiser.fmod.fmod_scalars import require_complete_graph
from batchweaponiser.fmod.fmod_source_sync import _hash


class EventReferenceEvidenceError(ValueError):
    def __init__(self, message, **details):
        super().__init__(message)
        self.details = deepcopy(details)


def event_reference_session_arguments(plan_id, plan_hash, session_key):
    """Bound JSON for every session mutation, including end and abort.

    The owning Token pipeline must allocate a fresh key for each execution and
    persist/bind it before begin. This nonce is provenance, not a security secret
    or permission to dispatch. No model-supplied enable/qualification flag.
    """
    from batchweaponiser.fmod.fmod_state import _require_safe_id
    _require_safe_id(plan_id, 'plan id')
    for value in (plan_hash, session_key):
        if type(value) is not str or not re.fullmatch(r'[0-9a-f]{64}', value):
            raise ValueError('Event reference session requires exact plan hash and execution key')
    return {'planId': plan_id, 'planHash': plan_hash, 'eventReferenceSessionKey': session_key}


def validate_event_reference_source(source_file, source_load):
    """Bind native file loading or the fixed loader's full-byte receipt.

    This is provenance, not authority. The owning lifecycle still checks the
    unique installed file, packaged bytes, project identity and mutation token.
    Old socket-loaded bridges without a receipt must be upgraded, not guessed.
    """
    from batchweaponiser.fmod.fmod_install import read_bridge_source
    if type(source_file) is str and source_file and source_load is None:
        return
    source = read_bridge_source()
    if (source_file is not None or type(source_load) is not dict
            or set(source_load) != {'protocol', 'sha256', 'bytes', 'nonce'}
            or type(source_load.get('protocol')) is not int or source_load['protocol'] != 1
            or source_load.get('sha256') != source.sha256
            or type(source_load.get('bytes')) is not int or source_load['bytes'] != len(source.raw)
            or type(source_load.get('nonce')) is not str
            or not re.fullmatch(r'[0-9a-f]{32}', source_load['nonce'])):
        raise ValueError('Exact native source file or verified fixed-loader provenance required')


def read_event_reference_session(adapter, contract, *, plan_id, plan_hash, session_key,
                                 source_file, expect_open, source_load=None):
    """Prove closed or the exact owned session with two independent hello reads.

    A missing field, changed project, unrelated session, protocol/network error
    or lost begin reply is never inferred closed/owned. Even successful evidence
    is sequential: Bridge requirePlan rechecks the key/hash at each mutation.
    Caller still needs unique installed-source, Metadata and Token/lease guards.
    """
    from batchweaponiser.fmod.fmod_install import read_bridge_source
    details = {'phase': 'validate_session', 'hellos': [], 'identities': [],
               'session_verified': False, 'dispatch_permitted': False, 'rollback_confirmed': False}
    try:
        contract = deepcopy(contract)
        core = _checked_contract(contract)
        args = event_reference_session_arguments(plan_id, plan_hash, session_key)
        if type(expect_open) is not bool:
            raise ValueError('Boolean session expectation required')
        validate_event_reference_source(source_file, source_load)
        source = read_bridge_source()
        expected_identity = core['project_identity']
        binding = {**args, 'projectFile': expected_identity['project_path'],
                   'workspaceId': expected_identity['workspace_id'], 'kind': 'event_reference',
                   'eventReferenceContractSha256': contract['contract_sha256'],
                   'recoverySessionKey': None, 'recoveryContractSha256': None}
        for index in range(2):
            details['phase'] = f'session_identity_before_{index}'
            identity = _identity(adapter.check_connection())
            details['identities'].append(identity)
            if identity != expected_identity:
                raise ValueError('Event reference session project identity changed')
            details['phase'] = f'session_hello_{index}'
            hello = adapter.bridge_hello(client='batchweaponiser-mcp-event-reference')
            details['hellos'].append(deepcopy(hello))
            if (type(hello) is not dict or type(hello.get('sessionOpen')) is not bool
                    or hello['sessionOpen'] is not expect_open
                    or hello.get('bridgeVersion') != source.version
                    or type(hello.get('apiSchema')) is not int or hello['apiSchema'] != source.api_schema
                    or hello.get('sourceFile') != source_file
                    or 'sourceFile' not in hello or hello.get('sourceLoad') != source_load
                    or hello.get('project') != {'filePath': expected_identity['project_path'],
                                               'workspaceId': expected_identity['workspace_id']}
                    or hello.get('applicationPath') != expected_identity['application_path']
                    or type(hello.get('studio')) is not dict
                    or hello['studio'].get('text') != expected_identity['tool_version']
                    or hello['studio'].get('buildNumber') != expected_identity['build_number']
                    or 'openPlanId' not in hello or 'sessionBinding' not in hello
                    or hello['openPlanId'] != (plan_id if expect_open else None)
                    or hello['sessionBinding'] != (binding if expect_open else None)):
                raise ValueError('Bridge did not prove the exact expected Event reference session')
            details['phase'] = f'session_identity_after_{index}'
            identity = _identity(adapter.check_connection())
            details['identities'].append(identity)
            if identity != expected_identity:
                raise ValueError('Event reference session identity changed after hello')
        details.update(phase='session_verified', session_verified=True, session_open=expect_open,
                       binding=binding if expect_open else None, atomic_observation=False)
        return details
    except Exception as exc:
        raise EventReferenceEvidenceError(str(exc), **details, reader_error=getattr(exc, 'details', {}),
                                         state_uncertain=True, error_type=type(exc).__name__) from exc


def read_event_reference_execution(adapter, contract):
    """Double-read all three pinned roots and the full known reference census.

    Re-resolve original GUIDs AND paths each round. Retain both partial rounds on
    failure; no failure can produce a writable state hash or an empty-success
    observation. This is stable sequential evidence, not an atomic Studio read.
    """
    details = {"phase": "validate_contract", "observations": [], "identities": [],
               "resolved": [], "raw_censuses": [], "state_sha256": None, "dispatch_permitted": False}
    try:
        contract = deepcopy(contract)
        core = _checked_contract(contract)
        cap = core['request']['max_nodes']
        identity = core['project_identity']
        expected = core['resolved']
        def check_identity():
            current = _identity(adapter.check_connection())
            details['identities'].append(deepcopy(current))
            if current != identity:
                raise ValueError("Event reference project identity changed")
        def check_refs():
            resolved = {}
            details['resolved'].append(resolved)
            for name, row in expected.items():
                resolved[name] = {}
                for field in ('id', 'path'):
                    item = adapter.resolve(row[field]) or {}
                    actual = {'id': item.get('id'), 'entity': item.get('entity'),
                              'path': item.get('path') or item.get('id')}
                    resolved[name][field] = actual
                    if actual != row:
                        raise ValueError("Event reference resolved GUID/path changed: " + name)
        states = []
        for round_index in range(2):
            details['phase'] = f'identity_before_{round_index}'
            check_identity(); check_refs()
            observation = {'graphs': {}, 'census': None}
            details['observations'].append(observation)
            count = 0
            for identifier in sorted(core['before']['graphs']):
                details['phase'] = f'graph_{round_index}_{identifier}'
                graph = adapter.inspect_event_graph(identifier, max_nodes=cap)
                observation['graphs'][identifier] = deepcopy(graph)
                count += len(require_complete_graph(graph)['nodes'])
                if count > cap:
                    raise ValueError("Combined Event reference graph exceeds the bound contract budget")
            details['phase'] = f'census_{round_index}'
            raw = adapter.inspect_audio_consumers(max_nodes=cap, include_event_dependencies=True)
            details['raw_censuses'].append(deepcopy(raw))
            # Keep malformed responses too; normalization failures must not hide
            # the available raw evidence or silently report an empty census.
            captured = SimpleNamespace(inspect_audio_consumers=lambda **kwargs: raw)
            observation['census'] = _census(captured, identity, cap)
            details['phase'] = f'identity_after_{round_index}'
            check_refs(); check_identity()
            states.append(_snapshot(observation, identity, core['before']['graphs']))
        details['phase'] = 'compare_rounds'
        if _hash(states[0]) != _hash(states[1]):
            raise ValueError("Event reference graph/census changed between execution observations")
        return {'observation': deepcopy(details['observations'][-1]),
                'state_sha256': _hash(states[-1]), 'evidence': details,
                'dispatch_permitted': False, 'atomic_observation': False}
    except Exception as exc:
        raise EventReferenceEvidenceError(str(exc), **details,
            reader_error=getattr(exc, 'details', {}), error_type=type(exc).__name__) from exc


def verify_event_reference_execution(adapter, contract, *, restoring=False):
    """Independently prove the exact forward or inverse observed graph delta.

    Neither a verified delta nor a restoration comparison proves full Metadata,
    external consumers or session closure. Never return overall rollback success.
    """
    if type(restoring) is not bool:
        raise ValueError("restoring must be a boolean")
    read = read_event_reference_execution(adapter, contract)
    try:
        result = verify_event_reference_transition(contract, read['observation'], restoring=restoring)
    except Exception as exc:
        raise EventReferenceEvidenceError(str(exc), phase='verify_transition',
            observation=read['observation'], evidence=read['evidence'],
            dispatch_permitted=False, state_uncertain=True) from exc
    return {**result, 'observation': read['observation'], 'evidence': read['evidence'],
            'metadata_verified': False, 'session_verified': False,
            'rollback_confirmed': False, 'dispatch_permitted': False}
