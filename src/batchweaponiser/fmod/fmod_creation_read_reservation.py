"""Classify exact creation ports WITHOUT dropping their old writer markers.

Only the actual same-RPC guard phase may borrow its own classified marker for
SOURCE reads. Physical callbacks, unknown writers and ordinary lineage reviews
retain the old exclusion. No Token, lease, plan, SDK or source result is cached.
"""
from contextlib import nullcontext
import os
import threading
from types import FunctionType

from batchweaponiser.fmod import fmod_private_review_fence as fences
from batchweaponiser.fmod import fmod_creation_guard_phase as phases
from batchweaponiser.fmod import fmod_creation_reservation_identity as identities

_RECORDS = {}
_RECORDS_PIN = _RECORDS
_IDENTITY_ENTRY = identities.inspect_creation_dispatch_identity
_IDENTITY_CODE = _IDENTITY_ENTRY.__code__
_PHASE_ENTRY = phases.current_creation_guard_phase
_PHASE_CODE = _PHASE_ENTRY.__code__


def _implementation():
    if (_RECORDS is not _RECORDS_PIN or _Reservation is not _RESERVATION_TYPE
            or identities.inspect_creation_dispatch_identity is not _IDENTITY_ENTRY
            or _IDENTITY_ENTRY.__code__ is not _IDENTITY_CODE
            or phases.current_creation_guard_phase is not _PHASE_ENTRY or _PHASE_ENTRY.__code__ is not _PHASE_CODE):
        raise ValueError('Original creation reservation implementation changed')
    for name, function, code in _FUNCTIONS:
        if globals().get(name) is not function or function.__code__ is not code:
            raise ValueError('Original creation reservation entry changed')
    for name, function, code in _METHODS:
        if vars(_Reservation).get(name) is not function or function.__code__ is not code:
            raise ValueError('Original creation reservation lifetime changed')


class _Reservation:
    def __init__(self, fence, site, port):
        _implementation()
        self.identity = _IDENTITY_ENTRY(site, port)
        if self.identity is None:raise ValueError('Exact fixed creation port required')
        binding = object.__getattribute__(self.identity, '_binding')
        self.rpc = binding[1]
        self.fence = fence
        self.context = fences._DispatchContext(fence, site)
        self.record = None

    def __enter__(self):
        _implementation();self.identity.verify()
        self.context.__enter__()
        try:
            with self.fence.lock:
                self.fence._identity()
                marker = self.context.marker
                row = self.fence.writers[marker]
                self.record = (self, self.identity, self.rpc, self.context, row,
                               os.getpid(), threading.get_ident(), threading.current_thread())
                if marker in _RECORDS:raise ValueError('Creation reservation cannot replay')
                _RECORDS[marker] = self.record
        except BaseException as error:
            self.context.__exit__(type(error), error, error.__traceback__)
            raise
        return None

    def __exit__(self, kind, error, traceback):
        primary = error
        try:
            _implementation()
            with self.fence.lock:
                if (self.fence.source_reviewing is not None or self.record is None
                        or _RECORDS.get(self.context.marker) is not self.record
                        or self.fence.writers.get(self.context.marker) is not self.record[4]):
                    raise ValueError('Creation reservation closure is uncertain')
            self.context.__exit__(kind, error, traceback)
            with self.fence.lock:
                if self.context.marker in self.fence.writers:
                    raise ValueError('Original creation writer did not close')
                del _RECORDS[self.context.marker]
                self.record = None  # Break self -> record -> self ONLY after known original closure.
        except BaseException as cleanup:
            if self.fence.broken is None:self.fence.broken = cleanup
            self.fence.raw_errors.append(cleanup)
            if primary is None:raise
            primary.creation_reservation_cleanup_error = cleanup
        return False


def creation_port_reservation(fence, site, port):
    _implementation()
    return _Reservation(fence, site, port)


def source_reservation_proof(fence):
    """Called under the original fence lock; raises for ANY unknown writer."""
    _implementation();fence._identity()
    if not fence.writers:raise ValueError('Original creation reservation required')
    observed = [];rpc = None
    for marker, row in fence.writers.items():
        record = _RECORDS.get(marker)
        if (type(record) is not tuple or len(record) != 8 or type(record[0]) is not _Reservation
                or record[0].record is not record or record[0].fence is not fence
                or record[0].identity is not record[1] or record[0].rpc is not record[2]
                or record[0].context is not record[3] or type(record[3]) is not fences._DispatchContext
                or record[3].marker is not marker or record[3].closed or record[4] is not row
                or record[3].fence is not fence or record[3].attempted is not True
                or record[3].thread != threading.get_ident() or record[3].thread_object is not threading.current_thread()
                or type(row) is not tuple or len(row) != 3 or type(row[0]) is not int
                or type(row[2]) is not str or row[0] != threading.get_ident()
                or row[1] is not threading.current_thread() or record[3].site != row[2]
                or record[5] != os.getpid() or record[6] != threading.get_ident()
                or record[7] is not threading.current_thread() or rpc is not None and record[2] is not rpc):
            raise ValueError('Source review cannot borrow physical, unknown or foreign dispatch')
        record[1].verify();rpc = record[2]
        observed.append((marker, record, row))
    phase = _PHASE_ENTRY(rpc)
    if phase is None:raise ValueError('Source review requires actual same-RPC guard phase')
    return phase, tuple(observed)


def verify_source_reservation(fence, proof, *, healthy):
    _implementation()
    if type(proof) is not tuple or len(proof) != 2 or type(proof[1]) is not tuple:
        raise ValueError('Original source reservation proof required')
    phase, rows = proof
    if type(phase) is not phases._Phase:raise ValueError('Original fixed guard phase required')
    # Failure closure verifies lifetime/bookkeeping, not healthy authority.
    # A revoked Token must still allow known source handles to close safely.
    phase.verify() if healthy else phase.check_lifetime()
    if len(rows) != len(fence.writers):raise ValueError('Source reservation writer set changed')
    for marker, record, row in rows:
        if (_RECORDS.get(marker) is not record or fence.writers.get(marker) is not row
                or record[0].record is not record or record[3].closed
                or record[3].marker is not marker or record[3].fence is not fence):
            raise ValueError('Source reservation identity changed')
    if healthy:
        current = source_reservation_proof(fence)
        if (current[0] is not phase or len(current[1]) != len(rows)
                or any(any(a is not b for a, b in zip(left, right)) for left, right in zip(current[1], rows))):
            raise ValueError('Original live source reservation changed')
    return None


def stop_source_reservation(proof, error):
    _implementation()
    if type(proof) is not tuple or len(proof) != 2 or type(proof[0]) is not phases._Phase:
        raise ValueError('Original failed source reservation required')
    phase = proof[0];phase.check_lifetime()
    if phase.failure is None:phase.failure = error


def creation_guard_sources(rpc):
    """Source-only grouping around the original guard; never a physical call."""
    _implementation()
    phase = _PHASE_ENTRY(rpc)
    if phase is None:raise ValueError('Actual fixed creation guard phase required')
    from batchweaponiser.fmod import fmod_bounded_source_epoch as sources
    verify, code = sources._VERIFY_ENTRY
    if sources._verify is not verify or verify.__code__ is not code:
        raise ValueError('Original source verifier entry changed')
    verify()
    epoch = sources._current()
    if epoch is None or len(epoch._original) == 7:return nullcontext()
    if epoch.permission is not rpc.permission:raise ValueError('Same original guard/source permission required')
    # An existing source segment owns its own original reference-point
    # schedule. Do not reenter that segment or remove any of its checks.
    if epoch.boundary is not None:return nullcontext()
    fence = fences._PROCESS_FENCE
    with fence.lock:
        fence._identity()
        if fence.writers:
            # An unclassified/physical outer writer keeps the OLD full checks.
            # A selection hint cannot authorize entry; source entry rechecks.
            try:source_reservation_proof(fence)
            except ValueError:return nullcontext()
    return sources.readonly_prewrite_source_review()


_FUNCTIONS = tuple((name, value, value.__code__) for name, value in tuple(globals().items())
                   if type(value) is FunctionType and value.__module__ == __name__)
_METHODS = tuple((name, value, value.__code__) for name, value in vars(_Reservation).items()
                 if type(value) is FunctionType)
_RESERVATION_TYPE = _Reservation
_FENCE_BINDINGS = tuple((function.__name__, function, function.__code__) for function in
    (creation_port_reservation, source_reservation_proof, verify_source_reservation, stop_source_reservation))
_FENCE_BINDINGS_PIN = (_FENCE_BINDINGS,)
_GUARD_SOURCE_ENTRY = creation_guard_sources, creation_guard_sources.__code__
