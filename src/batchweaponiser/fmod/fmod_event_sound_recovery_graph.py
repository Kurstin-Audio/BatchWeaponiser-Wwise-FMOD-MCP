"""Typed diagnostic graph, deliberately incompatible with writable graph schema."""
from copy import deepcopy

from batchweaponiser.fmod.fmod_audio_consumers import _guid
from batchweaponiser.fmod.fmod_path_preservation import normalize_preservation_graph
from batchweaponiser.fmod.fmod_source_sync import _hash

SCHEMA = 'event_sound_recovery_diagnostic_v1'


def normalize_event_sound_recovery_graph(payload, *, sound_id, reader_sha256, expected_roots):
    result = deepcopy(payload) if type(payload) is dict else {}
    result.update(diagnostic_complete=False, diagnostic_sha256=None,
                  reader_sha256=reader_sha256, executable=False, authorization_verified=False)
    # Never forward a caller-supplied normal graph digest or readiness claim.
    for key in ('preservation_sha256', 'graph_sha256', 'reachable_complete', 'ready'):
        result.pop(key, None)
    problems = result.get('problems')
    if type(problems) is not list or any(type(p) is not str for p in problems):
        problems = ['diagnostic problems are missing or malformed']
    else:
        problems = list(problems)
    try:
        _guid(sound_id)
        if result.get('schema') != SCHEMA or result.get('candidate_id') != sound_id:
            raise ValueError('diagnostic schema or exact candidate identity differs')
        rows = result.get('nodes')
        if type(rows) is not list or not rows or len(rows) > 20000:
            raise ValueError('diagnostic nodes are missing or exceed the bound')
        validity = {}
        for row in rows:
            if type(row) is not dict or type(row.get('isValid')) is not bool:
                raise ValueError('diagnostic object validity must be an explicit boolean')
            identifier = _guid(row.get('id'))
            if identifier in validity:
                raise ValueError('duplicate diagnostic object identity')
            validity[identifier] = row['isValid']
            if identifier == sound_id:
                if row['entity'] != 'EventSound' or row['isValid'] is not False:
                    raise ValueError('candidate must be the exact invalid EventSound')
            elif row['isValid'] is not True:
                raise ValueError('another reachable object is invalid')
        if sound_id not in validity:
            raise ValueError('candidate is missing from the complete diagnostic graph')
        # Reuse typed map/edge/budget/reachability checks internally, then discard
        # the normal digest. Invalid nodes never leave this module as normal rows.
        projected = deepcopy(result)
        projected['schema'] = 1
        projected['problems'] = problems
        for row in projected['nodes']:
            del row['isValid']
        normalized = normalize_preservation_graph(projected, reader_sha256=reader_sha256,
                                                  expected_roots=expected_roots)
        problems = normalized['problems']
        if not normalized['reachable_complete']:
            raise ValueError('diagnostic graph cannot be fully normalized')
        result['roots'] = normalized['roots']
        result['nodes'] = [{**row, 'isValid': validity[row['id']]} for row in normalized['nodes']]
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        problems.append(str(exc))
    result['problems'] = sorted(set(problems))
    result['diagnostic_complete'] = not result['problems']
    if result['diagnostic_complete']:
        result['diagnostic_sha256'] = _hash({key: result[key] for key in
            ('schema', 'candidate_id', 'project_path', 'workspace_id', 'roots', 'nodes', 'reader_sha256')})
    return result
