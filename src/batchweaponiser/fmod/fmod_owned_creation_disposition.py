"""Private same-CREATE_NEW-handle withdrawal, NOT native/Token qualification.

This distinct candidate requests DELETE access, but STILL shares only READ.
Readers must share READ|WRITE|DELETE. Never retrofit/adopt an old creation or
weaken sharing to make an SDK reader work. Fixed owning host callbacks must
authenticate original Apply/fresh Restore permission, whole Metadata/Assets,
native terminal proof and durable original receipts. No public entry point.
Unknown outcomes retain strong references and actual source/ancestor handles;
process exit releases OS locks and is NOT crash continuity or recovery proof.
"""
from contextlib import ExitStack
from copy import deepcopy
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import re
import secrets
import threading

from batchweaponiser.fmod.fmod_exclusive_file import _Windows, _Information, _path, _snapshot, _matches, _rewrite, _cross
from batchweaponiser.fmod.fmod_owned_audio_registration import _json
from batchweaponiser.fmod.fmod_source_sync import _chain, _plain, _read_file, _stamp, _hash, MAX_BYTES
from batchweaponiser.fmod.fmod_source_sync_delta import _file, _identity
from batchweaponiser.fmod.fmod_sync_report import read_complete_json

_retained = {}  # No GC/TTL/forced cleanup of uncertain native resources.


class _Disposition(ctypes.Structure):
    _fields_ = [('delete_file', ctypes.c_ubyte)]


class _Standard(ctypes.Structure):
    _fields_ = [('allocation', ctypes.c_longlong), ('end', ctypes.c_longlong),
        ('links', wintypes.DWORD), ('delete_pending', ctypes.c_ubyte), ('directory', ctypes.c_ubyte)]


class OwnedDispositionError(ValueError):
    def __init__(self, report):
        super().__init__('Original owned disposition failed at ' + (report['failure_phase'] or report['phase']))
        self.details = deepcopy(report)


class OwnedCreationDisposition:
    """Factory-only causal resource, no supplied descriptor or existing-file open."""
    def __init__(self):
        raise ValueError('Use causal CREATE_NEW factory; existing handles cannot be adopted')

    @classmethod
    def create(cls, source_path, target_path, expected_source, *, expected_parent_identity,
               binding, authority, record):
        value = object.__new__(cls)
        value._thread = threading.get_ident(); value._stack = ExitStack()
        value._fd = None; value._source_fd = None; value._pins = {}; value._stable = None
        value._path_read_handle = None
        value._source_stable = None; value._pending = False; value._attempted = False
        value._failed = False; value._disposed = False; value._released = False
        value._authority = authority; value._record = record; value.raw_errors = []
        value._report = {'id': secrets.token_hex(32), 'phase': 'validate', 'failure_phase': None, 'ok': False,
            'errors': [], 'receipts': [], 'evidence_complete': True, 'creation_returned': False,
            'disposition_attempted': False, 'disposition_returned': False,
            'close_attempted': False, 'target_closed': False, 'file_removed_verified': False,
            'path_reader_may_be_open': False,
            'pins_held': True, 'writes_may_have_applied': False, 'state_uncertain': False,
            'native_effects_qualified': False, 'full_recovery_complete': False,
            'protection_release_authorized': False}
        _retained[value._report['id']] = value
        try:
            if not callable(authority) or not callable(record):
                raise ValueError('Fixed original authority and durable recorder required')
            value._binding = _json(binding)
            if (set(value._binding) != {'execution_sha256', 'project_path', 'workspace_id'}
                    or not re.fullmatch('[0-9a-f]{64}', value._binding['execution_sha256'])
                    or not Path(value._binding['project_path']).is_absolute()
                    or not re.fullmatch(r'\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}', value._binding['workspace_id'])):
                raise ValueError('Exact original execution/project binding required')
            value._source, value._target = _path(source_path), _path(target_path)
            if (value._source == value._target or value._source.name != value._target.name
                    or value._source.suffix.lower() not in ('.wav', '.amb')):
                raise ValueError('Distinct exact same-name audio paths required')
            value._expected_source = deepcopy(_file(expected_source))
            if value._expected_source['size'] > MAX_BYTES: raise ValueError('Original byte budget exceeded')
            value._parent = deepcopy(_identity(expected_parent_identity, directory=True))
            value._members_before = {p.name for p in value._target.parent.iterdir()}
            value._members = set(value._members_before)
            value._api = _Windows()
            for path in (value._source, value._target): value._api.require_fixed_drive(path)
            for path in sorted({p for f in (value._source, value._target) for p in (f.parent, *f.parent.parents)}, key=lambda p: len(p.parts)):
                observation = _chain(path); handle = value._api.open(path, directory=True)
                value._stack.callback(value._api.close, handle)
                if _chain(path) != observation: raise ValueError('Original ancestor changed during pinning')
                value._pins[path] = observation
            value._source_fd = value._api.descriptor(value._source, write=False)
            value._stack.callback(os.close, value._source_fd)
            value._source_stable = _snapshot(value._source_fd, value._expected_source['size'])
            if not _matches(value._source_stable, value._expected_source): raise ValueError('Original source differs')
            value._check_creation(); value._emit('create_intent', {'binding': value._binding, 'target': target_path})
            value._check_creation()
            import msvcrt
            value._report.update(phase='create_new', writes_may_have_applied=True)
            handle = value._api.kernel.CreateFileW(str(value._target), 0xc0010000, 1, None, 1, 0x00200080, None)
            if handle == ctypes.c_void_p(-1).value: raise ctypes.WinError(ctypes.get_last_error())
            # Retain raw original handle if descriptor conversion fails; never reopen.
            value._unconverted_handle = handle
            value._fd = msvcrt.open_osfhandle(handle, os.O_BINARY | os.O_NOINHERIT | os.O_RDWR)
            value._unconverted_handle = None
            value._report['creation_returned'] = True
            info = _Information()
            if not value._api.kernel.GetFileInformationByHandle(handle, ctypes.byref(info)):
                raise ctypes.WinError(ctypes.get_last_error())
            if info.attributes & (0x400 | 0x10) or info.links != 1: raise ValueError('Unsafe original creation')
            value._birth = _snapshot(value._fd, 0)
            value._members.add(value._target.name)
            value._parent = list(_stamp(_plain(value._target.parent, directory=True)))
            value._stable = deepcopy(value._birth)
            value._check_creation(); value._check(); value._emit('write_intent', {'birth': value._birth, 'source': value._expected_source})
            value._check_creation(); value._check()
            _rewrite(value._source_fd, value._fd, value._expected_source['size'])
            value._own_write_handoff()
            value._stable = _snapshot(value._fd, value._expected_source['size'])
            if (value._stable['size'] != value._expected_source['size']
                    or value._stable['sha256'] != value._expected_source['sha256']
                    or value._stable['identity'][:3] + value._stable['identity'][6:] != value._birth['identity'][:3] + value._birth['identity'][6:]):
                raise ValueError('Created bytes/identity differ from original source/birth')
            value._check_creation(); value._check(); value._emit('created_held', value.review())
            value._check_creation(); value._check(); value._report.update(ok=True, phase='held_creation')
            return value
        except BaseException as exc:
            value._failure(exc)
            value._publish_failure()
            exc.owned_disposition = value
            raise exc from OwnedDispositionError(value.inspect())

    def _own_write_handoff(self):
        """Publish own pending change-time before the strict held baseline.

        Creator share remains READ only. This separate compatible reader must
        share READ|WRITE|DELETE because the original creator owns DELETE access.
        Unknown reader close retains its raw handle; never close/reopen creator.
        """
        self._report['phase'] = 'post_write_reader_handoff'
        handle = self._api.kernel.CreateFileW(str(self._target), 0x80000000, 7, None, 3, 0x00200080, None)
        if handle == ctypes.c_void_p(-1).value: raise ctypes.WinError(ctypes.get_last_error())
        self._path_read_handle = handle; self._report['path_reader_may_be_open'] = True
        primary = None
        try:
            import msvcrt
            reader, creator = _Information(), _Information()
            for raw, info in ((handle, reader), (msvcrt.get_osfhandle(self._fd), creator)):
                if not self._api.kernel.GetFileInformationByHandle(raw, ctypes.byref(info)):
                    raise ctypes.WinError(ctypes.get_last_error())
            if (reader.attributes & (0x400 | 0x10) or reader.links != 1
                    or (reader.volume, reader.index_high, reader.index_low)
                    != (creator.volume, creator.index_high, creator.index_low)):
                raise ValueError('Post-write path reader differs from original causal creator')
        except BaseException as exc:
            primary = exc
            raise
        finally:
            try:
                self._api.close(handle)
            except BaseException as secondary:
                if primary is None:
                    raise
                # Keep the original read/identity/control failure as the caller's
                # exception, and retain unknown close evidence and raw handle.
                self._failure(secondary)
            else:
                self._path_read_handle = None; self._report['path_reader_may_be_open'] = False

    def _thread_check(self):
        if threading.get_ident() != self._thread: raise ValueError('Only original owning thread may use causal descriptor')

    def _source_check(self):
        self._thread_check()
        if _snapshot(self._source_fd, self._expected_source['size']) != self._source_stable:
            raise ValueError('Original source handle changed')
        if _read_file(self._source, {'bytes': self._expected_source['size']}) != self._expected_source:
            raise ValueError('Original source path changed')
        for path, expected in self._pins.items():
            if _chain(path) != expected: raise ValueError('Original pinned ancestor changed')
        if list(_stamp(_plain(self._target.parent, directory=True))) != self._parent:
            raise ValueError('Original parent changed while awaiting callback')
        if {p.name for p in self._target.parent.iterdir()} != self._members:
            raise ValueError('Complete original parent member set changed')

    def _check_creation(self):
        self._source_check()
        if self._authority() is not True: raise ValueError('Original creation authority unavailable')
        self._source_check()

    def _check(self):
        self._source_check()
        current = _snapshot(self._fd, self._expected_source['size'])
        if current != self._stable:
            exc = ValueError('Original created descriptor changed')
            exc.details = {'expected': deepcopy(self._stable), 'observed': current}
            raise exc
        if not self._pending:
            if _cross(_stamp(_plain(self._target, directory=False))) != _cross(self._stable['identity']):
                raise ValueError('Created path no longer identifies original descriptor')

    def _emit(self, phase, payload):
        self._report['phase'] = phase
        data = _json({'phase': phase, 'resource_id': self._report['id'], 'payload': payload}, aggregate=True)
        receipt = self._record(phase, deepcopy(data))
        if (type(receipt) is not dict or set(receipt) != {'path', 'sha256'}
                or read_complete_json(Path(receipt['path']), receipt['sha256']) != data):
            raise ValueError('Complete original durable disposition receipt failed readback')
        self._report['receipts'].append(deepcopy(receipt))

    def review(self):
        self._thread_check()
        if self._failed or self._attempted or self._released: raise ValueError('Original creation cannot be reviewed/replayed')
        self._check()
        return {'kind': 'same_handle_owned_withdrawal', 'resource_id': self._report['id'],
            'binding': deepcopy(self._binding), 'source': str(self._source), 'target': str(self._target),
            'birth': deepcopy(self._birth), 'original_held_file': deepcopy(self._stable),
            'access': 'READ_WRITE_DELETE', 'share': 'READ_ONLY', 'scope': {'delete_created_file': str(self._target)}}

    def inspect(self):
        return deepcopy(self._report)

    def _observe_for_tree(self, binding):
        """Private original-capability read; never accepts a descriptor/disk birth.

        The host still must compare ALL other tree entries to its authenticated
        original prefix. This does not acquire its Token or Metadata authority.
        A predicted delete-pending prefix is intermediate, NOT a writable tree.
        """
        self._thread_check()
        if (type(self) is not OwnedCreationDisposition
                or _retained.get(self._report['id']) is not self
                or _json(binding) != self._binding or self._failed or self._released):
            raise ValueError('Exact live original owned tree capability required')
        if self._disposed:
            if (self._fd is not None or not self._attempted or not self._pending
                    or not self._report['target_closed']):
                raise ValueError('Original closed withdrawal prefix is unqualified')
            self._source_check()
            try: self._target.lstat()
            except FileNotFoundError: pass
            else: raise ValueError('A closed original path reappeared; never adopt it')
            file = None; state = 'closed_absent'
        else:
            if self._fd is None: raise ValueError('Original created descriptor unavailable')
            self._check()
            file = deepcopy(self._stable)
            state = 'delete_pending' if self._pending else 'held'
        return {'resource_id': self._report['id'], 'binding': deepcopy(self._binding),
            'target': str(self._target), 'birth': deepcopy(self._birth),
            'original_held_file': deepcopy(self._stable), 'state': state, 'file': file}

    def _failure(self, exc):
        self._failed = True; self.raw_errors.append(exc)
        if self._report['failure_phase'] is None: self._report['failure_phase'] = self._report['phase']
        row = {'phase': self._report['phase'], 'type': type(exc).__name__, 'raw_error_retained': True}
        try:
            row.update(message=str(exc), details=_json(deepcopy(getattr(exc, 'details', {})), aggregate=True))
        except BaseException as codec:
            self.raw_errors.append(codec); row['capture_failure_type'] = type(codec).__name__
            self._report['evidence_complete'] = False
        self._report['errors'].append(row)
        self._report.update(ok=False, state_uncertain=self._report['writes_may_have_applied'])

    def _publish_failure(self):
        # Diagnostic publication cannot renew authoring or unwind protection.
        if callable(self._record):
            try: self._emit('disposition_failure', self.inspect())
            except BaseException as secondary: self._failure(secondary)

    def withdraw(self, review, *, restore_authority, verify_state):
        """Exactly one same-handle mark/close; fresh fixed host authority required.

        Host verification must include ALL Metadata/other Assets at every phase;
        after mark it must observe this own file through the original descriptor,
        not reopen a delete-pending path. This does not qualify that host itself.
        """
        try:
            self._thread_check()
            if not callable(restore_authority) or not callable(verify_state) or review != self.review():
                raise ValueError('Exact original creation review and fixed independent Restore callbacks required')
            frozen = deepcopy(review)
            def guard(phase):
                self._check()
                if restore_authority() is not True or verify_state(phase, deepcopy(frozen)) is not True:
                    raise ValueError('Fresh Restore authority/full independent state unavailable')
                self._check()
                if restore_authority() is not True: raise ValueError('Restore authority changed during state read')
            guard('before_mark'); self._emit('withdraw_intent', frozen); guard('before_mark')
            self._attempted = True; self._report.update(phase='mark_original_handle', disposition_attempted=True)
            import msvcrt
            function = self._api.kernel.SetFileInformationByHandle
            function.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
            function.restype = wintypes.BOOL
            data = _Disposition(1)
            if not function(msvcrt.get_osfhandle(self._fd), 4, ctypes.byref(data), ctypes.sizeof(data)):
                raise ctypes.WinError(ctypes.get_last_error())
            self._pending = True; self._report['disposition_returned'] = True
            # Explicit predicted OWN deletion transition, not a new disk baseline:
            # this Windows form changes the original descriptor link count1->0.
            # ALL bytes/identity/mode/timestamps remain exact. Other forms refuse.
            query = self._api.kernel.GetFileInformationByHandleEx
            query.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
            query.restype = wintypes.BOOL
            pending = _Standard()
            if not query(msvcrt.get_osfhandle(self._fd), 1, ctypes.byref(pending), ctypes.sizeof(pending)):
                raise ctypes.WinError(ctypes.get_last_error())
            if pending.delete_pending != 1 or pending.directory != 0 or pending.links != 0 or self._stable['identity'][-1] != '1':
                raise ValueError('Original native delete-pending prefix is unqualified')
            expected = deepcopy(self._stable); expected['identity'][-1] = '0'
            self._stable = expected
            self._check(); self._emit('marked_pending', {'review': frozen, 'expected_original_handle': expected,
                'delete_pending': True, 'native_links': 0}); guard('after_mark')
            self._emit('close_intent', frozen); guard('before_close')
            self._report.update(phase='close_original_handle', close_attempted=True)
            os.close(self._fd)  # Never delete by path/reopen/retry, even on uncertain close.
            self._fd = None; self._disposed = True; self._report['target_closed'] = True
            try: self._target.lstat()
            except FileNotFoundError: pass
            else: raise ValueError('Original file removal unconfirmed; unknown reader/replacement retained')
            if {p.name for p in self._target.parent.iterdir()} != self._members_before:
                raise ValueError('Unexpected full parent members after original withdrawal')
            self._members = set(self._members_before)
            self._parent = list(_stamp(_plain(self._target.parent, directory=True)))
            self._source_check()
            if restore_authority() is not True or verify_state('after_close', deepcopy(frozen)) is not True:
                raise ValueError('Complete physical/Metadata withdrawal state unconfirmed')
            self._emit('withdrawal_observed', frozen)
            self._source_check()
            if restore_authority() is not True or verify_state('after_publication', deepcopy(frozen)) is not True:
                raise ValueError('Restore authority/full state changed during publication')
            self._source_check()
            if restore_authority() is not True: raise ValueError('Restore authority changed during final state read')
            self._report.update(phase='withdrawn_held', ok=True, file_removed_verified=True, state_uncertain=False)
            return self.inspect()
        except BaseException as exc:
            self._failure(exc)
            self._publish_failure()
            raise exc from OwnedDispositionError(self.inspect())

    def release_verified(self, *, authority, verify_state):
        """Fixed owner's proven completion ONLY; never force-close a failed resource."""
        self._thread_check()
        if (self._failed or self._released or (self._attempted and not self._report['file_removed_verified'])
                or not callable(authority) or not callable(verify_state)):
            raise ValueError('Failed/unknown resource has no implicit release')
        try:
            if self._disposed: self._source_check()
            else: self._check()
            self._emit('release_intent', self.inspect())
            if authority() is not True or verify_state('release_before', self.inspect()) is not True:
                raise ValueError('Independent owner completion unavailable')
            if self._disposed: self._source_check()
            else: self._check()
            if authority() is not True:
                raise ValueError('Independent owner completion changed during state read')
            if self._fd is not None:
                self._report.update(phase='release_close_original', close_attempted=True)
                os.close(self._fd); self._fd = None; self._report['target_closed'] = True
            self._report['phase'] = 'release_other_pins'; self._stack.close()
            self._released = True; self._report['pins_held'] = False
            if authority() is not True or verify_state('release_after', self.inspect()) is not True:
                raise ValueError('Independent full state after resource release unavailable')
            self._report.update(phase='released', ok=True)
            self._emit('release_observed', self.inspect())
            if authority() is not True or verify_state('release_publication', self.inspect()) is not True:
                raise ValueError('Independent full state changed during release publication')
            if authority() is not True:
                raise ValueError('Independent authority changed during final release state read')
            self._report['phase'] = 'released'
            _retained.pop(self._report['id'], None)
            return self.inspect()
        except BaseException as exc:
            self._failure(exc)
            self._publish_failure()
            raise exc from OwnedDispositionError(self.inspect())
