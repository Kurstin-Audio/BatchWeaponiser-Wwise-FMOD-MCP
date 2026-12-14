"""Read-only trailing path checks over a complete, content-verified namespace."""
from copy import deepcopy
import re

from batchweaponiser.fmod.fmod_path_changes import normalize_namespace
from batchweaponiser.fmod.fmod_plan import is_safe_fmod_name

PATH_CHECKS = frozenset({'object_exists', 'object_absent'})


def supported_path_check(data):
    from batchweaponiser.fmod.fmod_namespace_verification import namespace_count_request
    return data.get('check') in PATH_CHECKS or namespace_count_request(data)


class PathPostconditionError(ValueError):
    def __init__(self, message, **details):
        super().__init__(message)
        self.details = details


def evaluate_path_postcondition(namespace, data):
    from batchweaponiser.fmod.fmod_namespace_verification import namespace_count_request, evaluate_namespace_counts
    if isinstance(data, dict) and namespace_count_request(data):
        return evaluate_namespace_counts(namespace, data)
    if not isinstance(namespace, dict) or not isinstance(data, dict):
        raise PathPostconditionError('Path postcondition requires namespace and request objects')
    observed = normalize_namespace(namespace, reader_sha256=namespace.get('reader_sha256', ''))
    if (namespace.get('namespace_complete') is not True or namespace.get('truncated') is not False
            or not observed['namespace_complete'] or not namespace.get('namespace_sha256')
            or observed['namespace_sha256'] != namespace['namespace_sha256']):
        raise PathPostconditionError('Path postcondition requires an intact complete namespace',
                                     observed_namespace=deepcopy(namespace))
    try:
        matched = match_namespace_path(observed['nodes'], data)
    except PathPostconditionError as exc:
        raise PathPostconditionError(str(exc), **exc.details,
                                     observed_namespace=deepcopy(namespace)) from exc
    ref, check = data['ref'], data['check']
    exists = bool(matched)
    result = {'ref': ref, 'check': check, 'exists': exists, 'matched': deepcopy(matched),
        'namespace_sha256': observed['namespace_sha256'], 'passed': exists if check == 'object_exists' else not exists,
        'writes_performed': False, 'external_consumers_verified': False,
        'verification_basis': 'complete_event_namespace'}
    if not result['passed']:
        raise PathPostconditionError('Path postcondition does not match the namespace', verification=result,
                                     observed_namespace=deepcopy(namespace))
    return result


def match_namespace_path(rows, data, *, symbolic=False):
    """Match already verified rows; symbolic IDs are for creation preview only.

    This helper neither verifies namespace integrity nor emits a usable hash.
    Callers must establish those prerequisites before using its matches.
    """
    ref, check = data.get('ref'), data.get('check')
    if (check not in PATH_CHECKS or not isinstance(ref, str)
            or set(data) - {'ref', 'check', 'declared_targets', 'touches_metadata', 'touches_disk'}):
        raise PathPostconditionError('Unsupported path postcondition')
    if ref.startswith('event:/'):
        segments = ref[len('event:/'):].split('/') if ref != 'event:/' else []
        if any(not is_safe_fmod_name(part) or part in {'.', '..'} for part in segments):
            raise PathPostconditionError('Path postcondition requires a canonical Event path')
        matched = [n for n in rows if n['path'] == ref]
        # Exact new spelling can be proven, but a case-only alias is not proof
        # that Studio or an external consumer no longer resolves an old path.
        aliases = [n for n in rows if n['path'].casefold() == ref.casefold()]
        if not matched and aliases:
            raise PathPostconditionError('Case-only path alias is not proof of existence or absence',
                                         aliases=deepcopy(aliases))
    elif symbolic and ref.startswith('op:'):
        matched = [n for n in rows if n['id'] == ref]
        if len(matched) != 1:
            raise PathPostconditionError('Symbolic path check requires a preceding namespace creation')
    elif re.fullmatch(r'\{[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}\}', ref):
        matched = [n for n in rows if n['id'].lower() == ref.lower()]
        if not matched:
            raise PathPostconditionError('Unknown GUID is not proof of absence outside the Event namespace')
    else:
        raise PathPostconditionError('Path postconditions only cover Event/EventFolder paths or known namespace GUIDs')
    if len(matched) > 1:
        raise PathPostconditionError('Path check requires an unambiguous namespace identity')
    return matched
