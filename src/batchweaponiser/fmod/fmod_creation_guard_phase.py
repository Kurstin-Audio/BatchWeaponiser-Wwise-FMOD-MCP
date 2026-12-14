"""Actual fixed-RPC guard/callback lifetimes, never write/source admission.

Only the original RPC method frames enter these phases. This module does not
classify fence writers, authorize source borrowing, or attest callback purity.
The original permission, receipt and SDK fences still perform every check.
"""
from contextvars import ContextVar
import os
import sys
import threading
from types import FunctionType

from batchweaponiser.fmod import fmod_creation_reservation_identity as identity
from batchweaponiser.fmod import fmod_fixed_creation_rpc as creation

_ACTIVE = ContextVar('fmod_fixed_creation_actual_phase', default=None)
_ACTIVE_PIN = _ACTIVE
_RPC = creation.FixedPlaylistCreationRpc
_RPC_TABLE = creation._RPC_METHODS
_SNAPSHOT = identity._RPC_SNAPSHOT_ENTRY
_SEAL = object()


def _implementation():
    if (_ACTIVE is not _ACTIVE_PIN or _Phase is not _PHASE_PIN
            or _SNAPSHOT is not _SNAPSHOT_PIN or creation.FixedPlaylistCreationRpc is not _RPC
            or creation._RPC_METHODS is not _RPC_TABLE
            or identity._RPC_SNAPSHOT_ENTRY is not _SNAPSHOT
            or identity._rpc_snapshot is not _SNAPSHOT[0] or _SNAPSHOT[0].__code__ is not _SNAPSHOT[1]):
        raise ValueError('Original creation-phase implementation changed')
    for name, function, code in _FUNCTIONS:
        if globals().get(name) is not function or function.__code__ is not code:
            raise ValueError('Original creation-phase entry changed')
    for name, function, code in _METHODS:
        if vars(_Phase).get(name) is not function or function.__code__ is not code:
            raise ValueError('Original creation-phase lifetime changed')


def _snapshot(rpc):
    _implementation()
    return _SNAPSHOT[0](rpc)


def _refuse(active, message):
    error = ValueError(message)
    if active is not None and type(active) is _Phase and active.failure is None:
        active.failure = error
    return error


class _Phase:
    def __init__(self, rpc, kind, seal):
        if seal is not _SEAL:
            raise ValueError('Only an original fixed RPC frame may construct a phase')
        self.rpc = rpc
        self.kind = kind
        self.binding = _snapshot(rpc)
        self.origin = (rpc, kind, self.binding, os.getpid(), threading.get_ident(), threading.current_thread())
        self._origin_pin = self.origin
        self.attempted = False
        self.closed = False
        self.failure = None
        self.token = None

    def __bool__(self):raise TypeError('RPC phase is not permission')

    def __enter__(self):
        _implementation()
        caller = sys._getframe(1)
        expected = dict((name, code) for name, _, code, _ in _RPC_TABLE)[self.kind]
        if (caller.f_code is not expected or caller.f_locals.get('self') is not self.rpc
                or self.attempted or self.closed):
            raise _refuse(_ACTIVE.get(), 'Original active RPC frame required; no replay')
        self.attempted = True
        active = _ACTIVE.get()
        if active is not None:
            raise _refuse(active, 'Creation guard/callback phases cannot reenter or overlap')
        if _snapshot(self.rpc) is not self.binding:
            raise ValueError('Original creation-phase binding changed')
        self.token = _ACTIVE.set(self)
        return self

    def check_lifetime(self):
        _implementation()
        origin = self.origin
        if (origin is not self._origin_pin or type(origin) is not tuple or len(origin) != 6
                or self.rpc is not origin[0] or type(self.kind) is not str
                or self.kind != origin[1] or self.binding is not origin[2]
                or origin[3] != os.getpid() or origin[4] != threading.get_ident()
                or origin[5] is not threading.current_thread() or self.attempted is not True
                or self.closed is not False or _ACTIVE.get() is not self):
            raise ValueError('Original live creation-phase identity required')
        return None

    def verify(self):
        self.check_lifetime()
        if self.failure is not None:
            raise ValueError('Creation phase already refused') from self.failure
        if _snapshot(self.rpc) is not self.binding:
            raise ValueError('Original creation-phase binding changed')
        return None

    def __exit__(self, kind, error, traceback):
        cleanup = None
        try:
            self.verify()
        except BaseException as observed:
            cleanup = observed
        finally:
            # Reset the actual original ContextVar, even if its module name
            # was replaced. A failed verification never leaves a usable phase.
            self.closed = True
            if self.token is not None:
                try:_ACTIVE_PIN.reset(self.token)
                except BaseException as observed:
                    if cleanup is None:cleanup = observed
                    else:cleanup.creation_phase_reset_error = observed
        if cleanup is not None:
            if error is None:raise cleanup
            error.creation_phase_cleanup_error = cleanup
        return False  # Preserve the original SDK/control exception identity.

    @property
    def source_window_authorized(self):return False

    @property
    def authoring_authorized(self):return False


def _make(rpc, kind, frame):
    _implementation()
    expected = dict((name, code) for name, _, code, _ in _RPC_TABLE)[kind]
    if frame.f_code is not expected or frame.f_locals.get('self') is not rpc:
        raise _refuse(_ACTIVE.get(), 'Only original fixed RPC implementation may enter a phase')
    return _Phase(rpc, kind, _SEAL)


def creation_guard_phase(rpc):
    return _make(rpc, '_guard', sys._getframe(1))


def creation_callback_phase(rpc):
    return _make(rpc, '_call', sys._getframe(1))


def current_creation_guard_phase(rpc):
    """None outside the exact original guard; a phase is NOT authorization."""
    _implementation()
    active = _ACTIVE.get()
    if active is None:return None
    if type(active) is not _Phase:raise ValueError('Unknown creation-phase context')
    active.verify()
    if active.kind != '_guard' or active.rpc is not rpc:
        raise _refuse(active, 'Same original RPC guard required, never a physical callback')
    return active


_FUNCTIONS = tuple((name, value, value.__code__) for name, value in tuple(globals().items())
                   if type(value) is FunctionType)
_METHODS = tuple((name, value, value.__code__) for name, value in vars(_Phase).items()
                 if type(value) is FunctionType)
_PHASE_PIN = _Phase
_SNAPSHOT_PIN = _SNAPSHOT
_GUARD_ENTRY = creation_guard_phase, creation_guard_phase.__code__
_CALLBACK_ENTRY = creation_callback_phase, creation_callback_phase.__code__
