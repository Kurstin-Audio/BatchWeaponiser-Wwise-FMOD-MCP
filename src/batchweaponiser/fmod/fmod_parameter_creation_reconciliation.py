"""Read original parameter journal receipts for recovery diagnostics only.

A durable before_mutation may precede a lost SDK reply; after_mutation precedes
SDK verification. Neither authorizes a retry, deletion, lease release or a claim
about the current project. Caller-supplied receipts are DATA, not crash authority.
No SDK, token, project-file read/write or automatic receipt discovery occurs here.
"""
import hashlib
import math
from pathlib import Path

from batchweaponiser.fmod.fmod_complete_report import read_complete_report
from batchweaponiser.fmod.fmod_parameter_ack_transport import prepare_parameter_rpc, _parse, MAX_RECORD, MAX_STATE, MAX_RECORDS
from batchweaponiser.fmod.fmod_parameter_definition_delta import _clone
from batchweaponiser.fmod.fmod_parameter_definition_runtime import _publication_location
from batchweaponiser.fmod.fmod_source_sync_backup import _encode


class ParameterHistoryError(ValueError):
    def __init__(self, message, details):
        super().__init__(message)
        self.details = details


def _same(left, right):
    return _encode(left) == _encode(right)


def _sdk_continuous(value, expected):
    # JSON.stringify(3.0) is "3". The original continuous-intent contract
    # permits that exact numeric spelling, without coercing bool/string,
    # rounding, epsilon or negative zero. Preserve the raw journal unchanged.
    if (type(value) not in (int, float) or type(expected) not in (int, float)
            or value != expected or not math.isfinite(value)
            or value == 0 and math.copysign(1, value) < 0):
        raise ValueError('Exact finite continuous parameter SDK number required')
    return expected


def _observations(journal):
    completed = []; pending = None; counts = None
    for row in journal:
        kind = row['kind']; data = row['data']
        if kind == 'observation_begin':
            if (pending is not None or set(data) != {'observation', 'namespace', 'counts', 'problem'}
                    or type(data['observation']) is not int or data['observation'] != len(completed)
                    or type(data['namespace']) is not dict or type(data['counts']) is not dict
                    or not (data['problem'] is None or type(data['problem']) is str)):
                raise ValueError('Exact ordered parameter observation header required')
            counts = data['counts']; namespace = _clone(data['namespace'])
            if (set(counts) != {'nodes', 'definitions', 'partial_observations'}
                    or type(counts['nodes']) is not int or not 0 <= counts['nodes'] <= 10000
                    or type(counts['partial_observations']) is not list or len(counts['partial_observations']) > 10000
                    or any(type(n) is not int or not 0 <= n <= 10000 for n in counts['partial_observations'])
                    or counts['definitions'] is not None and
                        (type(counts['definitions']) is not int or not 0 <= counts['definitions'] <= 10000)
                    or 'nodes' in namespace or 'partial_observations' in namespace):
                raise ValueError('Bounded exact parameter observation counts required')
            namespace.update(nodes=[], partial_observations=[[] for _ in counts['partial_observations']])
            pending = dict(phase=row['phase'], namespace=namespace,
                definitions=None if counts['definitions'] is None else [])
            if data['problem'] is not None: pending['problem'] = data['problem']
        elif kind == 'observation_rows':
            if (pending is None or row['phase'] != pending['phase']
                    or set(data) != {'observation', 'field', 'partial_index', 'offset', 'rows'}
                    or type(data['observation']) is not int or data['observation'] != len(completed)):
                raise ValueError('Parameter observation rows lack their exact header')
            field = data['field']
            if field in ('nodes', 'definitions'):
                if data['partial_index'] is not None: raise ValueError('Unexpected observation partial index')
                target = pending['namespace']['nodes'] if field == 'nodes' else pending['definitions']
                limit = counts[field]
            elif field == 'partial_observations':
                index = data['partial_index']
                if type(index) is not int or not 0 <= index < len(counts[field]):
                    raise ValueError('Exact observation partial index required')
                target = pending['namespace'][field][index]; limit = counts[field][index]
            else: raise ValueError('Unknown parameter observation field')
            if (type(target) is not list or type(data['offset']) is not int or data['offset'] != len(target)
                    or type(data['rows']) is not list or not 1 <= len(data['rows']) <= 32
                    or len(target) + len(data['rows']) > limit):
                raise ValueError('Parameter observation rows exceed counts or ordered offsets')
            target.extend(data['rows'])
        elif kind == 'observation_end':
            if (pending is None or row['phase'] != pending['phase']
                    or set(data) != {'observation', 'counts'}
                    or type(data['observation']) is not int or data['observation'] != len(completed)
                    or not _same(counts, data['counts'])
                    or len(pending['namespace']['nodes']) != counts['nodes']
                    or [len(rows) for rows in pending['namespace']['partial_observations']] != counts['partial_observations']
                    or (None if pending['definitions'] is None else len(pending['definitions'])) != counts['definitions']):
                raise ValueError('Parameter observation terminal is incomplete or differs')
            completed.append(pending); pending = None
        elif pending is not None and kind != 'failure':
            raise ValueError('Mutation/baseline cannot interrupt an observation')
    return completed, pending


def _mutations(contract, journal, observations, *, owned_recovery=False):
    intent = contract['intent']; baseline = None; pending = None; mutations = []; final = None
    ranks = {'add_parameter': 0, 'place_preset': 1, 'initial_value': 2, 'is_global': 3}
    rank = -1; failed = False
    # A complete observation's terminal sequence is needed: later observations
    # cannot retroactively justify an earlier baseline/final marker.
    ended = [row['sequence'] for row in journal if row['kind'] == 'observation_end']
    for row in journal:
        kind = row['kind']; data = row['data']; phase = row['phase']
        if failed: raise ValueError('Parameter failure must be the final retained record')
        if kind == 'failure':
            if (set(data) != {'phase', 'error'} or data['phase'] != phase
                    or type(data['error']) is not str or not data['error']):
                raise ValueError('Exact parameter failure record required')
            failed = True
        elif kind == 'baseline':
            prior = [value for i, value in enumerate(observations) if ended[i] < row['sequence']]
            if (baseline is not None or mutations or set(data) != {'snapshot'} or not prior
                    or not _same(data['snapshot'], dict(nodes=prior[-1]['namespace']['nodes'], definitions=prior[-1]['definitions']))
                    or not _same(data['snapshot']['nodes'], contract['baseline']['nodes'])):
                raise ValueError('Original complete pre-mutation baseline required')
            baseline = data['snapshot']
        elif kind == 'before_mutation':
            if baseline is None or pending is not None or final is not None or phase not in ranks or ranks[phase] <= rank:
                raise ValueError('Exact single ordered parameter mutation intent required')
            if not mutations and phase != 'add_parameter':
                raise ValueError('Parameter creation must start with add_parameter')
            if phase == 'add_parameter':
                definition = intent['definition']
                expected = dict(name=intent['name'], type={'UserContinuous': 0, 'UserDiscrete': 1, 'UserEnumeration': 2}[definition['parameter_type']],
                    min=definition['minimum'], max=definition['maximum'])
                if definition['parameter_type'] == 'UserEnumeration': expected['enumerationLabels'] = definition['enumeration_labels']
                comparable = _clone(data)
                if definition['parameter_type'] == 'UserContinuous' and set(comparable) == {'definition'}:
                    for field in ('min', 'max'):
                        comparable['definition'][field] = _sdk_continuous(comparable['definition'][field], expected[field])
                if not _same(comparable, dict(definition=expected)):
                    raise ValueError('Parameter add definition differs from the original request')
            else:
                from batchweaponiser.fmod.fmod_parameter_definition_contract import _guid
                if set(data) != {'id', 'field', 'before', 'after'} or _guid(data['id']) != data['id']:
                    raise ValueError('Exact parameter field mutation data required')
                field, after = {'place_preset': ('folder', intent['parent_ref']),
                    'initial_value': ('initialValue', intent['definition']['initial_value']),
                    'is_global': ('isGlobal', intent['definition']['is_global'])}[phase]
                comparable_after = (_sdk_continuous(data['after'], after)
                    if phase == 'initial_value' and intent['definition']['parameter_type'] == 'UserContinuous'
                    else data['after'])
                if data['field'] != field or not _same(comparable_after, after):
                    raise ValueError('Parameter mutation target value differs from the original request')
                prior = [value for i, value in enumerate(observations) if ended[i] < row['sequence']]
                if not prior: raise ValueError('Field mutation lacks a complete preceding observation')
                snapshot = dict(nodes=prior[-1]['namespace']['nodes'], definitions=prior[-1]['definitions'])
                old_nodes = {value['id']: value for value in baseline['nodes']}
                old_definitions = {value['id']: value for value in baseline['definitions']}
                nodes = {value['id']: value for value in snapshot['nodes']}
                definitions = {value['id']: value for value in snapshot['definitions']}
                if (len(nodes) != len(snapshot['nodes']) or len(definitions) != len(snapshot['definitions'])
                        or len(nodes) != len(old_nodes) + 1 or len(definitions) != len(old_definitions) + 1
                        or not set(old_nodes) <= set(nodes) or not set(old_definitions) <= set(definitions)
                        or any(not _same(nodes[key], value) for key, value in old_nodes.items())
                        or any(not _same(definitions[key], value) for key, value in old_definitions.items())):
                    raise ValueError('Field mutation cannot adopt existing or changed parameter objects')
                preset = nodes[next(iter(set(nodes) - set(old_nodes)))]
                parameter = definitions[next(iter(set(definitions) - set(old_definitions)))]
                old_ids = set(old_nodes) | set(old_definitions)
                if (preset['entity'] != 'ParameterPreset' or preset['parameter_id'] != parameter['id']
                        or parameter['preset_owner'] != preset['id'] or preset['id'] == parameter['id']
                        or preset['id'] in old_ids or parameter['id'] in old_ids):
                    raise ValueError('Exact newly observed parameter pair required')
                target = preset if phase == 'place_preset' else parameter
                before_field = {'place_preset': 'parent_id', 'initial_value': 'initial_value', 'is_global': 'is_global'}[phase]
                if data['id'] != target['id'] or not _same(data['before'], target[before_field]):
                    raise ValueError('Field intent differs from its freshly recorded target/preimage')
            rank = ranks[phase]
            pending = dict(phase=phase, data=_clone(data), before_sequence=row['sequence'], after_sequence=None,
                sdk_return_recorded=False, sdk_verification_proven=False, current_state_proven=False)
            mutations.append(pending)
        elif kind == 'after_mutation':
            if pending is None or phase != pending['phase'] or not _same(data, pending['data']):
                raise ValueError('Parameter SDK return has no exact matching mutation intent')
            pending.update(after_sequence=row['sequence'], sdk_return_recorded=True); pending = None
        elif kind == 'namespace_verified':
            prior = [value for i, value in enumerate(observations) if ended[i] < row['sequence']]
            if (final is not None or baseline is None or pending is not None or not mutations or not prior
                    or set(data) != ({'snapshot','recovery_state'} if owned_recovery else {'snapshot'}) or phase != 'final_census'
                    or not _same(data['snapshot'], dict(nodes=prior[-1]['namespace']['nodes'], definitions=prior[-1]['definitions']))):
                raise ValueError('Exact complete final namespace marker required')
            if owned_recovery:
                seal=data['recovery_state']
                if (type(seal) is not dict or set(seal)!={'objects','documents','build'} or type(seal['objects']) is not list
                        or type(seal['documents']) is not dict or type(seal['build']) is not int or seal['build']<0):
                    raise ValueError('Complete retained recovery seal DATA required, never ownership authority')
            final = data['snapshot']
    return baseline, mutations, pending, final


def read_parameter_creation_history(contract, opening, initialization_receipt, record_proofs):
    """Read every anchored byte; never adopt a directory, infer ACK or authorize recovery.

    An arbitrary prefix is allowed for diagnostics. Its absence of a later row
    cannot prove no dispatch occurred. All records are retained in the result or
    exception details, including partial observations and the offending input.
    """
    details = dict(phase='inputs', journal=[], observations=[], partial_observation=None,
        receipt_prefix_verified=False, state_uncertain=True, writes_may_have_applied=True,
        authoring_authorized=False, rollback_authorized=False, lease_release_authorized=False,
        native_qualified=False, release_authorized=False, sdk_calls_performed=False)
    try:
        prepared = prepare_parameter_rpc(contract,owned_recovery=type(opening) is dict and 'recovery_sha256' in opening)
        original = prepared['prepared']['contract']
        opening = _clone(opening)
        if (type(opening) is not dict or set(opening) != set(prepared['opening'])
                or type(opening['session_key']) is not str or len(opening['session_key']) != 64
                or any(c not in '0123456789abcdef' for c in opening['session_key'])
                or any(opening[k] != prepared['opening'][k] for k in opening if k != 'session_key')):
            raise ValueError('Exact current parameter source/session opening required')
        details['opening'] = opening; details['contract'] = original
        if type(record_proofs) is not list or len(record_proofs) > MAX_RECORDS:
            raise ValueError('Bounded original parameter record proof list required')
        initialization_receipt = _clone(initialization_receipt)
        if (type(initialization_receipt) is not dict or type(initialization_receipt.get('path')) is not str
                or Path(initialization_receipt['path']).name != 'initialization.json'):
            raise ValueError('Original initialization filename required')
        directory = Path(initialization_receipt['path']).parent
        # Reject project paths BEFORE touching any content. A supplied receipt
        # must never be used to read a Metadata/project file then reject it.
        _publication_location(Path(initialization_receipt['path']), prepared['prepared'])
        raw = read_complete_report(initialization_receipt); total = len(raw)
        initialization = _parse(raw); details['initialization'] = initialization
        if total > MAX_STATE: raise ValueError('Parameter history initialization exceeds its unchanged state budget')
        if (type(initialization) is not dict or set(initialization) != {'schema', 'opening', 'contract'}
                or type(initialization['schema']) is not int or initialization['schema'] != 1
                or not _same(initialization['opening'], opening) or not _same(initialization['contract'], original)):
            raise ValueError('Original parameter initialization differs')
        for sequence, supplied in enumerate(record_proofs):
            details['phase'] = f'record_{sequence}'; proof = _clone(supplied)
            if (type(proof) is not dict or set(proof) != {'sequence', 'record_sha256', 'receipt'}
                    or type(proof['sequence']) is not int or proof['sequence'] != sequence
                    or type(proof['receipt']) is not dict
                    or Path(proof['receipt'].get('path', '')) != directory / f'record-{sequence:04d}.json'):
                raise ValueError('Exact original ordered colocated parameter record proof required')
            raw = read_complete_report(proof['receipt']); total += len(raw)
            if total > MAX_STATE: raise ValueError('Parameter history exceeds its unchanged state budget')
            envelope = _parse(raw); details['current_envelope'] = envelope
            if (type(envelope) is not dict or set(envelope) != {'schema', 'opening', 'sequence', 'record_sha256', 'record_json'}
                    or type(envelope['schema']) is not int or envelope['schema'] != 1
                    or type(envelope['sequence']) is not int or envelope['sequence'] != sequence
                    or not _same(envelope['opening'], opening) or envelope['record_sha256'] != proof['record_sha256']
                    or type(envelope['record_json']) is not str):
                raise ValueError('Original parameter record envelope differs')
            record_raw = envelope['record_json'].encode('utf-8')
            if (len(record_raw) > MAX_RECORD or type(proof['record_sha256']) is not str
                    or hashlib.sha256(record_raw).hexdigest() != proof['record_sha256']):
                raise ValueError('Full original parameter record bytes/digest differ')
            row = _parse(record_raw); details['journal'].append(row)
            if (type(row) is not dict or set(row) != {'sequence', 'phase', 'kind', 'data'}
                    or type(row['sequence']) is not int or row['sequence'] != sequence
                    or type(row['phase']) is not str or not row['phase'] or type(row['data']) is not dict
                    or type(row['kind']) is not str or row['kind'] not in ('baseline', 'before_mutation', 'after_mutation',
                        'namespace_verified', 'failure', 'observation_begin', 'observation_rows', 'observation_end')):
                raise ValueError('Exact ordered parameter history record required')
        details['phase'] = 'observation_prefix'
        observations, partial = _observations(details['journal'])
        details.update(observations=observations, partial_observation=partial)
        details['phase'] = 'mutation_pairs'
        baseline, mutations, pending, final = _mutations(original, details['journal'], observations,
            owned_recovery='recovery_sha256' in opening)
        details.update(baseline=baseline, mutations=mutations, pending_mutation=pending,
            final_namespace_recorded=final is not None, recorded_final_snapshot=final,
            receipt_prefix_verified=True, record_count=len(record_proofs), persisted_bytes=total,
            observation_prefix_complete=partial is None, phase='reconciled_prefix',
            journal_terminal_claimed=False, current_project_state_proven=False,
            missing_gates=['original_crash_receipt_anchor', 'fresh_full_sdk_metadata_state',
                'complete_creation_causality', 'owned_recovery_execution'])
        details.pop('current_envelope', None)
        return details
    except (ValueError, TypeError, KeyError, IndexError, OSError) as error:
        raise ParameterHistoryError(str(error), details) from error
