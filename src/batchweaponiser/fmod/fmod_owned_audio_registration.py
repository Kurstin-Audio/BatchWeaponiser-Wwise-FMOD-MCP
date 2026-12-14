"""Windows causal creation held across trusted audio registration and its guards.

PRIVATE primitive, not a Token host or an MCP/Studio entry point. The owning
coordinator must authenticate the ORIGINAL source plan, independent grants,
consumed Token, continuous project lease and complete graph/Metadata prefixes
in check_authority. register_audio must be a fixed repository SDK actor, never
model-supplied code. Only CREATE_NEW confers file identity; existing/matching
bytes are never adopted. No implicit copy fallback, move, retry or removal.
"""
from contextlib import ExitStack
from copy import deepcopy
import ctypes
import json
import os
import re

from batchweaponiser.fmod.fmod_exclusive_file import _Windows, _Information, _path, _snapshot, _matches, _rewrite
from batchweaponiser.fmod.fmod_source_sync import MAX_BYTES, _chain, _plain, _read_file, _stamp
from batchweaponiser.fmod.fmod_source_sync_delta import _file, _identity


class OwnedAudioRegistrationError(ValueError):
    def __init__(self, details):
        super().__init__('Owned audio registration failed at ' + (details['failure_phase'] or details['phase']))
        self.details = deepcopy(details)


def _create_read_shared(api, target):
    """No existing-file open, no sharing write/delete, no close/reopen gap.

    A reader must itself share the creator's write access. SDK incompatibility
    fails closed: no retry with a weaker share mask. Attribute-only races remain
    possible and are separately CAS-checked, as with the original primitives.
    """
    import msvcrt
    handle = api.kernel.CreateFileW(str(target), 0xc0000000, 1, None, 1, 0x00200080, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        info = _Information()
        if not api.kernel.GetFileInformationByHandle(handle, ctypes.byref(info)):
            raise ctypes.WinError(ctypes.get_last_error())
        if info.attributes & (0x400 | 0x10) or info.links != 1:
            raise ValueError('New registration file has an unsafe type/reparse/link count')
        return msvcrt.open_osfhandle(handle, os.O_BINARY | os.O_NOINHERIT | os.O_RDWR)
    except BaseException as original:
        try: api.close(handle)
        except BaseException as closing:
            # No descriptor/validated identity was returned. A lost close ack
            # must not become a false 'no handle' report, or erase cancellation.
            original._owned_creation_handle_uncertain = True
            closing._owned_creation_handle_uncertain = True
            if isinstance(original, Exception) and not isinstance(closing, Exception):
                raise closing from original
            raise original from closing
        raise


def _json(value, *, aggregate=False):
    """Do not let serialization silently erase keys or coerce non-JSON data."""
    work = 0
    def check(item, depth):
        nonlocal work
        work += 1
        if depth > 40 or (not aggregate and work > 500000):
            raise ValueError('Registration evidence traversal budget exceeded')
        if item is None or type(item) in (bool, str, int, float): return
        if type(item) is list:
            for child in item: check(child, depth + 1)
        elif type(item) is dict and all(type(key) is str for key in item):
            for child in item.values(): check(child, depth + 1)
        else: raise ValueError('Registration evidence must be lossless JSON')
    check(value, 0)
    text = json.dumps(value, ensure_ascii=True, allow_nan=False)
    if not aggregate and len(text) > 16 * 1024**2:
        raise ValueError('Registration evidence byte budget exceeded')
    return json.loads(text)


def create_and_register_owned_audio(source_path, target_path, expected_source, *,
        expected_parent_identity, binding, record_phase, check_authority, register_audio):
    """Create exact WAV bytes and retain the ORIGINAL handle across registration.

    check_authority and register_audio are trusted coordinator callbacks, not
    user inputs or proof of their own authenticity. This primitive proves only
    causal file creation/byte conservation under Windows sharing semantics.
    Callback success NEVER sets studio/Metadata/native/public qualification.
    All failed creations are retained, including zero-byte/partial files.
    """
    result = {'schema': 1, 'operation_kind': 'owned_audio_registration', 'ok': False,
        'phase': 'validate', 'failure_phase': None, 'error': None, 'errors': [],
        'interruption': None, 'binding': None, 'source': source_path, 'target': target_path,
        'creation_returned': False, 'creation_observation': None,
        'under_lock_observation': None, 'after_close_observation': None,
        'registration_attempted': False, 'registration_result': None,
        'target_handle_may_be_open': False, 'pin_handles_may_be_open': False, 'handle_closure_pending': True,
        'writes_may_have_applied': False, 'state_uncertain': False,
        'rollback_confirmed': False, 'studio_verified': False,
        'metadata_delta_verified': False, 'native_effects_qualified': False,
        'public_dispatch_supported': False, 'report_errors': []}
    interrupted = None; target_fd = None; stack = ExitStack(); source_fd = None
    source = target = None; stable = None; pins = {}; parent = None
    source_locked = None; parent_members = None

    def failure(exc, phase=None):
        nonlocal interrupted
        phase = phase or result['phase']
        error = {'phase': phase, 'type': type(exc).__name__, 'message': str(exc),
                 'details': deepcopy(getattr(exc, 'details', None))}
        pending = [exc]; seen = {id(exc)}; causes = []
        while pending:
            current = pending.pop()
            for relation, cause in (('cause', current.__cause__), ('context', current.__context__)):
                if cause is not None and id(cause) not in seen:
                    seen.add(id(cause)); pending.append(cause)
                    causes.append({'relation': relation, 'type': type(cause).__name__, 'message': str(cause),
                                   'details': deepcopy(getattr(cause, 'details', None))})
        if causes: error['causes'] = causes
        if any(getattr(e, '_owned_creation_handle_uncertain', False) is True for e in (exc, exc.__cause__)):
            result['target_handle_may_be_open'] = True
        result['errors'].append(error)
        if result['error'] is None:
            result['error'] = deepcopy(error); result['failure_phase'] = phase
        if not isinstance(exc, Exception) and interrupted is None:
            interrupted = exc; result['interruption'] = deepcopy(error)
        result['ok'] = False
        result['state_uncertain'] = result['writes_may_have_applied']

    def cas():
        if source_fd is not None and _snapshot(source_fd, expected_source['size']) != source_locked:
            raise ValueError('Original source changed while registration was waiting')
        if source is not None:
            actual = _read_file(source, {'bytes': expected_source['size']})
            if actual != expected_source: raise ValueError('Original source path differs from its held handle')
        for path, identity in pins.items():
            if _chain(path) != identity: raise ValueError('Pinned registration ancestor changed')
        if target_fd is not None and stable is not None:
            observed = _snapshot(target_fd, expected_source['size'])
            if observed != stable or not _matches(_read_file(target, {'bytes': expected_source['size']}), stable):
                raise ValueError('Owned registration file changed while awaiting a callback')
        if parent is not None and list(_stamp(_plain(target.parent, directory=True))) != parent:
            raise ValueError('Registration parent changed while awaiting a callback')
        if parent_members is not None and {entry.name for entry in target.parent.iterdir()} != parent_members:
            raise ValueError('Registration parent members changed while awaiting a callback')

    def context():
        return {'binding': deepcopy(binding), 'source_file': str(source), 'source_observation': deepcopy(expected_source),
            'owned_file': str(target), 'creation_observation': deepcopy(result['creation_observation']),
            'under_lock_observation': deepcopy(stable), 'target_handle_held': target_fd is not None}

    def guard(phase):
        cas()
        if check_authority(phase, context()) is not True:
            raise ValueError('Original consumed registration authority is unavailable at ' + phase)
        cas()

    def emit(phase, **data):
        result['phase'] = phase
        record_phase({'phase': phase, **deepcopy(data)})
        guard(phase + '_after_record')

    def close_pin(close, handle):
        # ExitStack must still close every remaining pin, without replacing a
        # prior control signal or hiding multiple independent close failures.
        try: close(handle)
        except BaseException as exc:
            result['pin_handles_may_be_open'] = True
            failure(exc, 'close_pin')
            result['state_uncertain'] = True

    try:
        if not all(callable(fn) for fn in (record_phase, check_authority, register_audio)):
            raise ValueError('Trusted durable recorder, authority guard and fixed registration actor required')
        binding = _json(binding)
        if (type(binding) is not dict or set(binding) != {'schema', 'plan_sha256', 'scope_sha256', 'project_path', 'workspace_id'}
                or type(binding['schema']) is not int or binding['schema'] != 1
                or any(type(binding[k]) is not str or not re.fullmatch('[0-9a-f]{64}', binding[k]) for k in ('plan_sha256', 'scope_sha256'))
                or type(binding['project_path']) is not str or not binding['project_path']
                or type(binding['workspace_id']) is not str or not re.fullmatch(r'\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}', binding['workspace_id'])):
            raise ValueError('Exact original plan/scope/project binding required')
        result['binding'] = deepcopy(binding)
        expected_source = deepcopy(_file(expected_source))
        expected_parent_identity = deepcopy(_identity(expected_parent_identity, directory=True))
        if expected_source['size'] > MAX_BYTES: raise ValueError('Source exceeds exact byte bound')
        source, target = _path(source_path), _path(target_path)
        if source == target or source.suffix.lower() != '.wav' or target.name != source.name:
            raise ValueError('Distinct exact same-name WAV source/owned target required')
        api = _Windows()
        for path in (source, target): api.require_fixed_drive(path)
        for path in sorted({parent for p in (source, target) for parent in (p.parent, *p.parent.parents)},
                           key=lambda p: (len(p.parts), str(p))):
            identity = _chain(path); handle = api.open(path, directory=True)
            stack.callback(close_pin, api.close, handle)
            if _chain(path) != identity: raise ValueError('Registration ancestor changed during pinning')
            pins[path] = identity
        source_fd = api.descriptor(source, write=False); stack.callback(close_pin, os.close, source_fd)
        source_locked = _snapshot(source_fd, expected_source['size'])
        if not _matches(source_locked, expected_source): raise ValueError('Original held source differs from reviewed source')
        parent = expected_parent_identity
        parent_members = {entry.name for entry in target.parent.iterdir()}
        guard('before_create')
        emit('create_intent', source=expected_source, target=str(target), binding=binding)
        result['phase'] = 'create_new'; result['writes_may_have_applied'] = True
        target_fd = _create_read_shared(api, target)
        result['creation_returned'] = True; result['target_handle_may_be_open'] = True
        result['creation_observation'] = _snapshot(target_fd, 0)
        parent = list(_stamp(_plain(target.parent, directory=True)))
        parent_members = parent_members | {target.name}
        stable = deepcopy(result['creation_observation'])
        emit('created_under_lock', observation=stable)
        emit('write_intent', source=expected_source, before=stable)
        _rewrite(source_fd, target_fd, expected_source['size'])
        # First path read closes its reader while the causal creator stays held.
        # Windows can publish its own pending write/change-time at that handoff;
        # establish the strict same-handle baseline only after that transition.
        written_path = _read_file(target, {'bytes': expected_source['size']})
        stable = _snapshot(target_fd, expected_source['size'])
        if not _matches(written_path, stable):
            raise ValueError('Owned file path/creator disagree after the completed write')
        result['under_lock_observation'] = deepcopy(stable)
        if (stable['size'] != expected_source['size'] or stable['sha256'] != expected_source['sha256']
                or stable['identity'][:3] + stable['identity'][6:] != result['creation_observation']['identity'][:3] + result['creation_observation']['identity'][6:]):
            raise ValueError('Owned file does not match causal creation/source bytes')
        emit('registration_intent', context=context())
        guard('before_registration')
        result['phase'] = 'register_audio'; result['registration_attempted'] = True
        # Fixed actor observations each enforce their own state budgets. Their
        # aggregate is complete evidence, not another single bounded input;
        # the coordinator persists it via the existing lossless fragment codec.
        result['registration_result'] = _json(register_audio(context()), aggregate=True)
        if type(result['registration_result']) is not dict or result['registration_result'].get('ok') is not True:
            raise ValueError('Fixed registration actor did not prove its own successful result')
        emit('registration_result', result=result['registration_result'], observation=stable)
        guard('handoff_under_lock')
        result['phase'] = 'candidate_report'
        # This immutable receipt explicitly does not claim successful closure.
        record_phase({'phase': 'candidate_report', 'report': deepcopy(result)})
        guard('candidate_report_after_record')
    except BaseException as exc:
        failure(exc)
    finally:
        if result['error'] is not None:
            if target_fd is not None:
                try: result['failure_under_lock_observation'] = _snapshot(target_fd, expected_source['size'])
                except BaseException as exc: failure(exc, 'failure_readback')
            if callable(record_phase):
                try: record_phase({'phase': 'failure_report_under_lock', 'report': deepcopy(result)})
                except BaseException as exc:
                    result['report_errors'].append(str(exc)); failure(exc, 'persist_failure_report')
        if target_fd is not None:
            try: os.close(target_fd)
            except BaseException as exc: failure(exc, 'close_target')
            else: target_fd = None; result['target_handle_may_be_open'] = False
        if result['error'] is None:
            try:
                result['phase'] = 'after_close'
                result['after_close_observation'] = _read_file(target, {'bytes': expected_source['size']})
                if not _matches(result['after_close_observation'], stable):
                    raise ValueError('Causally owned file changed after releasing its handle')
                guard('after_close')
            except BaseException as exc: failure(exc)
        # Root/source pins remain held until outcome persistence and its wait.
        if callable(record_phase):
            try:
                record_phase({'phase': 'closure_report', 'report': deepcopy(result)})
                if result['error'] is None:
                    guard('closure_report_after_record')
                    result['post_closure_observation'] = _read_file(target, {'bytes': expected_source['size']})
                    if not _matches(result['post_closure_observation'], stable):
                        raise ValueError('Owned file changed during closure report')
            except BaseException as exc:
                result['report_errors'].append(str(exc)); failure(exc, 'persist_closure_report')
        try: stack.close()
        except BaseException as exc: failure(exc, 'close_ancestors')
        result['handle_closure_pending'] = result['target_handle_may_be_open'] or result['pin_handles_may_be_open']
        if result['error'] is not None and callable(record_phase):
            # This callback belongs to the coordinator's independently pinned
            # STATE directory, not a reopened target/source/project path. It
            # must preserve late persistence/close failures, even when the
            # earlier candidate/closure receipt was already written.
            try: record_phase({'phase': 'completion_failure', 'report': deepcopy(result)})
            except BaseException as exc:
                result['report_errors'].append(str(exc)); failure(exc, 'persist_completion_failure')
    if result['error'] is None: result.update(ok=True, phase='complete')
    if interrupted is not None: raise interrupted from OwnedAudioRegistrationError(result)
    if not result['ok']: raise OwnedAudioRegistrationError(result)
    return result
