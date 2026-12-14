"""Process-local private dispatch exclusion, NEVER authoring/SDK admission.

No Token/file/lease/SDK operations. A returned synchronous dispatch is NOT proof
of SDK completion. Its original owner must still verify all effects/receipts.
This fence is not cross-process protection or a boundary against arbitrary
Python code; fixed repository dispatch points must explicitly participate.
"""
import os
import threading
import inspect
import sys
from types import ModuleType


SITES=frozenset({'event_birth','event_placement','track_birth','container_birth',
    'playlist_member','playlist_mode','mode_transport_write','mode_journal_ack','mode_report_ack',
    'event_birth_ack','event_placement_ack','track_birth_ack','container_birth_ack',
    'playlist_member_ack','playlist_mode_ack','playlist_weight','playlist_weight_ack'})

_PORT_METHODS={
    'event_birth':'create_once','track_birth':'create_once','container_birth':'create_once',
    'event_placement':'write_prepared','playlist_member':'write_prepared','playlist_mode':'write_prepared',
    'event_birth_ack':'accept_intent','track_birth_ack':'accept_intent','container_birth_ack':'accept_intent',
    'event_placement_ack':'accept_journal','playlist_member_ack':'accept_journal','playlist_mode_ack':'accept_journal',
    'playlist_weight':'write_prepared','playlist_weight_ack':'accept_journal'}


class PrivateFenceStopped(ValueError):
    """Fresh later refusal, with the complete original failure still retained."""
    def __init__(self,message,original,*,uncertain):
        super().__init__(message);self.original_failure=original
        self.details=dict(phase='private_review_fence',prior_failure_retained=True,
            bookkeeping_uncertain=uncertain,authoring_authorized=False,release_authorized=False)


class _ReviewRound:
    def __init__(self,fence):
        self.fence=fence;self.thread=threading.get_ident();self.thread_object=threading.current_thread();self.closed=False
        self.poison=None;self.raw_errors=[];self.counts={};self.total=0
        self.first_interference=None;self.last_interference=None

    def __bool__(self):raise TypeError('A read-review fence is not permission')

    def _refuse(self,kind,site):
        row=dict(kind=kind,site=site,thread=threading.get_ident())
        key=(kind,site);self.counts[key]=self.counts.get(key,0)+1;self.total+=1
        if self.first_interference is None:self.first_interference=row
        self.last_interference=row
        error=ValueError('Private read review refused '+kind+' at '+site)
        # Retain the first actual control error, not an ever-growing traceback
        # chain of the same re-raised object for repeated swallowed attempts.
        if self.poison is None:self.poison=error;self.raw_errors.append(error)
        return error

    def require(self):
        self.fence._identity()  # Refuse a fork BEFORE acquiring an inherited lock.
        with self.fence.lock:
            self.fence._identity()
            current=self.fence.reviewing
            if current is not None and current is not self:
                raise current._refuse('cross_round','review')
            if (self.closed or self.fence.reviewing is not self
                    or self.thread!=threading.get_ident() or self.thread_object is not threading.current_thread()):
                raise self._refuse('invalid_lifetime','review')
            if self.poison is not None:
                raise PrivateFenceStopped('Private review already refused; no continuation',
                    self.poison,uncertain=False) from self.poison
        # Deliberately None, never a permission/cached success result.

    def evidence(self):
        self.fence._process_identity()  # Diagnostics remain available if broken.
        def observed(atomic):
            return dict(closed=self.closed,bookkeeping_uncertain=self.fence.broken is not None,
                evidence_atomic=atomic,interference_count=self.total,
                aggregate_counts=[dict(kind=kind,site=site,count=count)
                    for (kind,site),count in sorted(self.counts.items())],
                first_interference=None if self.first_interference is None else dict(self.first_interference),
                last_interference=None if self.last_interference is None else dict(self.last_interference),
                event_records_are_aggregate=True,individual_attempt_traces_retained=False,
                authoring_authorized=False,sdk_completion_verified=False,release_authorized=False)
        # Failed bookkeeping has already stopped all new entrants. Retain all
        # available diagnostics without retrying an unavailable cleanup lock;
        # explicitly do NOT claim an atomic/complete resource observation.
        if self.fence.broken is not None:return observed(False)
        with self.fence.lock:return observed(True)


class _PrivateReviewFence:
    def __init__(self):
        self.pid=os.getpid();self.lock=threading.RLock();self.reviewing=None
        self.source_reviewing=None;self.writers={};self.broken=None;self.raw_errors=[]

    def _process_identity(self):
        if self.pid!=os.getpid():raise ValueError('Private fence cannot inherit a different process identity')

    def _identity(self):
        self._process_identity()
        if self.broken is not None:
            raise PrivateFenceStopped('Prior private closure is uncertain; no automatic recovery or dispatch',
                self.broken,uncertain=True) from self.broken

    def _attach(self,error,round):
        try:error.private_review_fence=round
        except BaseException as attachment:
            # Do not replace a KeyboardInterrupt/SystemExit/control exception.
            round.raw_errors.append(attachment)

    def review(self):return _ReviewContext(self)

    def review_is_idle(self):
        """Selection hint only; review entry ALWAYS rechecks under its lock."""
        self._identity()
        with self.lock:
            self._identity()
            return self.reviewing is None and not self.writers

    def _begin_review(self):
        self._identity()
        with self.lock:
            self._identity()
            if self.reviewing is not None:
                raise self.reviewing._refuse('reentry','review')
            if self.source_reviewing is not None:
                source=self.source_reviewing
                if source.thread!=threading.get_ident() or source.thread_object is not threading.current_thread():
                    raise source._refuse('cross_thread','review')
                source.require()
            if self.writers:raise ValueError('Private review cannot enter during an in-flight dispatch')
            round=_ReviewRound(self);self.reviewing=round
        return round

    def _end_review(self,round,primary):
        cleanup=None
        try:
            if primary is not None:
                if all(primary is not old for old in round.raw_errors):round.raw_errors.append(primary)
                self._attach(primary,round)
            if self.pid!=os.getpid():cleanup=ValueError('Private review closure process is uncertain')
            else:
                with self.lock:
                    if self.broken is not None:cleanup=self.broken
                    elif (self.reviewing is not round or round.thread!=threading.get_ident()
                            or round.thread_object is not threading.current_thread()):
                        cleanup=ValueError('Private review closure identity is uncertain')
                    else:self.reviewing=None
        except BaseException as unexpected:cleanup=unexpected
        round.closed=True
        if cleanup is not None:
            self.broken=cleanup;self.raw_errors.append(cleanup);round.raw_errors.append(cleanup)
            if primary is None:self._attach(cleanup,round);raise cleanup
            try:primary.private_review_cleanup_error=cleanup
            except BaseException as attachment:round.raw_errors.append(attachment)
        elif primary is None and round.poison is not None:
            self._attach(round.poison,round);raise round.poison
        return False  # VM propagates the original exception, no traceback reset.

    def dispatch(self,site):return _DispatchContext(self,site)

    def _context_reuse(self,site):
        self._identity()
        with self.lock:
            self._identity()
            if self.reviewing is not None:raise self.reviewing._refuse('context_reuse',site)
            if self.source_reviewing is not None:raise self.source_reviewing._refuse('context_reuse',site)
        raise ValueError('Private exclusion context cannot replay')

    def check_dispatch(self,site):
        """Prohibition only; does NOT track an in-flight call or grant a write."""
        self._identity()
        with self.lock:
            self._identity();self._allowed_dispatch(site)

    def _allowed_dispatch(self,site):
        if self.source_reviewing is not None:
            source_error=self.source_reviewing._refuse('dispatch',site if type(site) is str else 'invalid_site')
            if self.reviewing is not None:
                raise self.reviewing._refuse('dispatch',site if type(site) is str else 'invalid_site')
            raise source_error
        if type(site) is not str or site not in SITES:
            if self.reviewing is not None:raise self.reviewing._refuse('invalid_site','dispatch')
            raise ValueError('Fixed private dispatch site required')
        if self.reviewing is not None:raise self.reviewing._refuse('dispatch',site)

    def _begin_dispatch(self,site):
        # Fixed names only: no user string/path enters the process registry.
        marker=object();thread=threading.get_ident();thread_object=threading.current_thread()
        self._identity()
        with self.lock:
            self._identity();self._allowed_dispatch(site)
            self.writers[marker]=(thread,thread_object,site)
        return marker,thread,thread_object

    def _end_dispatch(self,marker,thread,thread_object,site,primary):
        error=None
        try:
            if self.pid!=os.getpid():error=ValueError('Private dispatch closure process is uncertain')
            else:
                with self.lock:
                    original=self.writers.get(marker)
                    shape=(type(original) is tuple and len(original)==3 and type(original[0]) is int
                        and type(original[2]) is str and type(thread) is int and type(site) is str)
                    if self.broken is not None:error=self.broken
                    elif (not shape or original[0]!=thread or original[1] is not thread_object or original[2]!=site
                            or threading.get_ident()!=thread or threading.current_thread() is not thread_object):
                        error=ValueError('Private dispatch closure identity is uncertain')
                    else:del self.writers[marker]
        except BaseException as unexpected:error=unexpected
        if error is not None:
            self.broken=error;self.raw_errors.append(error)
            if primary is None:raise error
            try:primary.private_dispatch_cleanup_error=error
            except BaseException as attachment:self.raw_errors.append(attachment)
        return False

    def source_review(self):return _SourceReviewContext(self)

    def _creation_entry(self,name):
        module=sys.modules.get(__package__+'.fmod_creation_read_reservation')
        if type(module) is not ModuleType:raise ValueError('Original creation reservation module missing')
        fields=vars(module);entries=fields.get('_FENCE_BINDINGS');pin=fields.get('_FENCE_BINDINGS_PIN')
        if type(entries) is not tuple or type(pin) is not tuple or len(pin)!=1 or pin[0] is not entries:
            raise ValueError('Original creation reservation entries changed')
        for key,function,code in entries:
            if fields.get(key) is not function or function.__code__ is not code:
                raise ValueError('Original creation reservation entry changed')
        for key,function,code in entries:
            if key==name:return function
        raise ValueError('Fixed creation reservation entry required')

    def _begin_source_review(self):
        self._identity()
        with self.lock:
            self._identity()
            if self.source_reviewing is not None:raise self.source_reviewing._refuse('reentry','source_review')
            reservation_proof=None
            if self.writers:
                module=sys.modules.get(__package__+'.fmod_creation_read_reservation')
                if module is None:raise ValueError('Source review cannot enter during an in-flight dispatch')
                try:reservation_proof=self._creation_entry('source_reservation_proof')(self)
                except ValueError as refused:
                    raise ValueError('Source review cannot enter during an in-flight dispatch') from refused
            if self.reviewing is not None and (self.reviewing.thread!=threading.get_ident()
                    or self.reviewing.thread_object is not threading.current_thread()):
                raise self.reviewing._refuse('cross_thread','source_review')
            round=_SourceReviewRound(self);round.creation_reservations=reservation_proof
            round._creation_reservation_origin=(reservation_proof,)
            round._creation_origin_pin=round._creation_reservation_origin;self.source_reviewing=round
        return round

    def _end_source_review(self,round,primary):
        cleanup=None
        try:
            if primary is not None:
                if all(primary is not old for old in round.raw_errors):round.raw_errors.append(primary)
                try:primary.private_source_review_fence=round
                except BaseException as attachment:round.raw_errors.append(attachment)
            if self.pid!=os.getpid():cleanup=ValueError('Source review closure process is uncertain')
            else:
                with self.lock:
                    if self.broken is not None:cleanup=self.broken
                    elif (self.source_reviewing is not round or round.thread!=threading.get_ident()
                            or round.thread_object is not threading.current_thread()):
                        cleanup=ValueError('Source review closure identity is uncertain')
                    else:
                        reservation_proof=round._reserved_proof()
                        if reservation_proof is not None:
                            module=sys.modules.get(__package__+'.fmod_creation_read_reservation')
                            if module is None:raise ValueError('Original creation reservation module missing')
                            refusal=primary if primary is not None else round.poison
                            if refusal is not None:
                                self._creation_entry('stop_source_reservation')(reservation_proof,refusal)
                            self._creation_entry('verify_source_reservation')(self,reservation_proof,healthy=False)
                        self.source_reviewing=None
        except BaseException as unexpected:cleanup=unexpected
        round.closed=True
        if cleanup is not None:
            self.broken=cleanup;self.raw_errors.append(cleanup);round.raw_errors.append(cleanup)
            if primary is None:
                cleanup.private_source_review_fence=round;raise cleanup
            try:primary.private_source_review_cleanup_error=cleanup
            except BaseException as attachment:round.raw_errors.append(attachment)
        elif primary is None and round.poison is not None:
            round.poison.private_source_review_fence=round;raise round.poison
        return False


class _SourceReviewRound(_ReviewRound):
    def __init__(self,fence):
        _ReviewRound.__init__(self,fence);self.creation_reservations=None
        self._creation_reservation_origin=(None,);self._creation_origin_pin=self._creation_reservation_origin

    def _reserved_proof(self):
        original=self._creation_reservation_origin
        if (original is not self._creation_origin_pin or type(original) is not tuple or len(original)!=1
                or self.creation_reservations is not original[0]):
            error=self._refuse('invalid_reservation','source_review')
            if type(original) is tuple and len(original)==1 and original[0] is not None:
                self.fence._creation_entry('stop_source_reservation')(original[0],error)
            raise error
        return original[0]

    def require(self):
        self.fence._identity()
        with self.fence.lock:
            self.fence._identity()
            current=self.fence.source_reviewing
            if current is not None and current is not self:
                raise current._refuse('cross_round','source_review')
            if (self.closed or self.fence.source_reviewing is not self
                    or self.thread!=threading.get_ident() or self.thread_object is not threading.current_thread()):
                raise self._refuse('invalid_lifetime','source_review')
            if self.poison is not None:
                raise PrivateFenceStopped('Source review already refused; no continuation',self.poison,uncertain=False) from self.poison
            reservation_proof=self._reserved_proof()
            if reservation_proof is not None:
                module=sys.modules.get(__package__+'.fmod_creation_read_reservation')
                if module is None:raise ValueError('Original creation reservation module missing')
                self.fence._creation_entry('verify_source_reservation')(self.fence,reservation_proof,healthy=True)


class _SourceReviewContext:
    def __init__(self,fence):self.fence=fence;self.round=None;self.closed=False;self.attempted=False
    def __bool__(self):raise TypeError('A source read-review context is not permission')
    def __enter__(self):
        if self.attempted:self.fence._context_reuse('source_review')
        self.attempted=True;self.round=self.fence._begin_source_review();return self.round
    def __exit__(self,kind,error,traceback):
        if self.round is None or self.closed:raise ValueError('Source review context cannot close/replay')
        self.closed=True;return self.fence._end_source_review(self.round,error)


class _ReviewContext:
    """Explicit lifetime: no generator/finalizer or implicit cleanup on GC."""
    def __init__(self,fence):self.fence=fence;self.round=None;self.closed=False;self.attempted=False
    def __bool__(self):raise TypeError('A read-review context is not permission')
    def __enter__(self):
        if self.attempted:self.fence._context_reuse('review')
        self.attempted=True
        self.round=self.fence._begin_review();return self.round
    def __exit__(self,kind,error,traceback):
        if self.round is None or self.closed:raise ValueError('Private review context cannot close/replay')
        self.closed=True;return self.fence._end_review(self.round,error)


class _DispatchContext:
    def __init__(self,fence,site):
        self.fence=fence;self.site=site;self.marker=None;self.thread=None;self.thread_object=None
        self.closed=False;self.attempted=False
    def __bool__(self):raise TypeError('Private dispatch exclusion is not permission')
    def __enter__(self):
        if self.attempted:self.fence._context_reuse('dispatch')
        self.attempted=True
        self.marker,self.thread,self.thread_object=self.fence._begin_dispatch(self.site)
        # No result/True permission. The original dispatch gate remains required.
    def __exit__(self,kind,error,traceback):
        if self.marker is None or self.closed:raise ValueError('Private dispatch context cannot close/replay')
        self.closed=True;return self.fence._end_dispatch(self.marker,self.thread,self.thread_object,self.site,error)


_PROCESS_FENCE=_PrivateReviewFence()


def private_lineage_review():return _PROCESS_FENCE.review()


# Published at definition time by the owning module. Consumers must not import
# the receipt/codec graph merely to pin this entry, or trust a first-call value.
_LINEAGE_REVIEW_ENTRY = private_lineage_review, private_lineage_review.__code__


def private_source_review():return _PROCESS_FENCE.source_review()


def private_review_is_idle():return _PROCESS_FENCE.review_is_idle()


def private_sdk_dispatch(site):return _PROCESS_FENCE.dispatch(site)


def require_private_dispatch_allowed(site):return _PROCESS_FENCE.check_dispatch(site)


def _call_private_port(site,port,*args):
    """Fixed private call sites, never arbitrary method/JavaScript admission.

    The exact mode receiver/transport pair gates physical RPC AFTER its guards.
    Exact creation ports retain their original outer writer as a classified
    reservation. Only their actual guard phase may borrow it for SOURCE reads;
    unknown ports conservatively remain inside the old dispatch exclusion.
    """
    require_private_dispatch_allowed(site)
    method=_PORT_METHODS.get(site)
    if method is None:raise ValueError('Fixed original private port site required')
    if site in ('playlist_mode','playlist_mode_ack'):
        # Coordinator imports both before constructing a permission preimage.
        from batchweaponiser.fmod.fmod_new_playlist_mode_receiver import NewPlaylistModeReportReceiver,_FENCE_RECEIVER_METHODS
        from batchweaponiser.fmod.fmod_new_playlist_mode_transport import NewPlaylistModeTransport,_FENCE_TRANSPORT_METHODS
        if type(port) is NewPlaylistModeReportReceiver and type(port.transport) is NewPlaylistModeTransport:
            fixed=all(inspect.getattr_static(value,name) is function and function.__code__ is code
                for value,entries in ((port,_FENCE_RECEIVER_METHODS),(port.transport,_FENCE_TRANSPORT_METHODS))
                for name,function,code in entries)
            if fixed:return getattr(port,method)(*args)
    creation=sys.modules.get(__package__+'.fmod_fixed_creation_rpc')
    if creation is not None and type(port) is vars(creation).get('_CreationPort'):
        from batchweaponiser.fmod import fmod_creation_read_reservation
        creation_port_reservation=_PROCESS_FENCE._creation_entry('creation_port_reservation')
        with creation_port_reservation(_PROCESS_FENCE,site,port):return getattr(port,method)(*args)
    with private_sdk_dispatch(site):return getattr(port,method)(*args)
