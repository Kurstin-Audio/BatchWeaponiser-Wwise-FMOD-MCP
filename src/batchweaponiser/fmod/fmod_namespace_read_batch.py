"""Explicit same-pool read batching under an ALREADY OWNED SDK prohibition.

No permission/bytes cache, new handles, fence ownership or authoring grant.
Full native namespace verification brackets every batch. The original reader
must still close its fence/pool and perform its final authority/memory seals.
"""
import os
import threading
from contextvars import ContextVar
from types import FunctionType

from batchweaponiser.fmod import fmod_private_review_fence as fence

_ACTIVE=ContextVar('fmod_private_namespace_read_batch',default=None)
_PROCESS=fence._PROCESS_FENCE
_ROUND=fence._ReviewRound


def _fixed():
    for name,function,code in _FUNCTIONS:
        if (globals().get(name) is not function or function.__code__ is not code
                or function.__defaults__ is not None or function.__kwdefaults__ is not None):
            raise ValueError('Original namespace batch entry changed')
    if _Batch is not _CLASS or tuple(vars(_CLASS))!=_SHAPE:
        raise ValueError('Original namespace batch class changed')
    for name,member,code in _MEMBERS:
        if vars(_CLASS)[name] is not member or code is not None and member.__code__ is not code:
            raise ValueError('Original namespace batch member changed')
    if fence._PROCESS_FENCE is not _PROCESS:
        raise ValueError('Original namespace batch process fence changed')
    for name,cls,shape,members in _FENCE_CLASSES:
        if vars(fence).get(name) is not cls or tuple(vars(cls))!=shape:
            raise ValueError('Original namespace batch fence class changed')
        for key,member,code in members:
            if vars(cls)[key] is not member or code is not None and member.__code__ is not code:
                raise ValueError('Original namespace batch fence code changed')


def _lifetime(batch):
    _fixed()
    return _lifetime_state(batch)


def _lifetime_state(batch):
    """Complete original lifetime check, inside a fixed implementation envelope."""
    if batch.binding is not batch.original_binding:
        raise ValueError('Original namespace batch binding changed')
    proof,pool,round,pid,thread,thread_object=batch.binding
    if (os.getpid()!=pid or threading.get_ident()!=thread or threading.current_thread() is not thread_object
            or type(round) is not _ROUND):
        raise ValueError('Original namespace batch lifetime changed')
    rf=object.__getattribute__(round,'__dict__')
    if (rf.get('fence') is not _PROCESS or rf.get('closed') is not False
            or type(rf.get('thread')) is not int or rf['thread']!=thread
            or rf.get('thread_object') is not thread_object or _PROCESS.reviewing is not round):
        raise ValueError('Original namespace batch borrowed fence changed')
    round.require()
    return proof,pool


def _stop(batch,error):
    batch.failed=True
    if batch.error is None:batch.error=error
    object.__getattribute__(batch.original_binding[1],'__dict__')['failed']=True


class _Batch:
    __slots__=('binding','original_binding','attempted','closed','failed','error','token','checks','complete','state_uncertain')

    def __init__(self,proof,round):
        from batchweaponiser.fmod import fmod_receipt_namespace_identity as namespace
        from batchweaponiser.fmod import fmod_receipt_checkpoint as receipts
        _fixed()
        if type(proof) is not namespace.ReceiptNamespaceIdentity or len(proof)!=9 or type(proof[0]) is not receipts._ReceiptCheckpoint:
            raise ValueError('Original live namespace proof required')
        self.binding=(proof,proof[0],round,os.getpid(),threading.get_ident(),threading.current_thread())
        self.original_binding=self.binding
        self.attempted=False;self.closed=False;self.failed=False;self.error=None;self.token=None
        self.checks=0;self.complete=False;self.state_uncertain=False

    def __bool__(self):raise TypeError('Namespace batch is not permission')

    def __enter__(self):
        from batchweaponiser.fmod import fmod_receipt_namespace_identity as namespace
        try:
            function,code=_FIXED_ENTRY
            if _fixed is not function or function.__code__ is not code:
                raise ValueError('Original namespace batch verifier changed')
            function()
            if self.attempted or self.closed:raise ValueError('Namespace batch cannot replay')
            self.attempted=True
            proof,_=_lifetime(self)
            if _ACTIVE.get() is not None:raise ValueError('Namespace batch cannot nest or cross pools')
            namespace.verify(proof)  # Original full native check before selection.
            _lifetime(self)
            self.token=_ACTIVE.set(self)
            return self
        except BaseException as error:
            _STOP(self,error);self.closed=True;raise

    def check(self,value):
        from batchweaponiser.fmod import fmod_receipt_namespace_identity as namespace
        try:
            proof,_=_lifetime(self)
            if self.closed or self.failed or self.token is None or _ACTIVE.get() is not self or value is not proof:
                raise ValueError('Original active namespace batch/proof required')
            namespace._fixed();namespace._scope(proof)
            namespace._root(proof);namespace._root(proof)
            namespace._scope(proof);namespace._fixed()
            _lifetime(self);self.checks+=1
        except BaseException as error:_STOP(self,error);raise

    def __exit__(self,kind,error,traceback):
        from batchweaponiser.fmod import fmod_receipt_namespace_identity as namespace
        primary=error if error is not None else self.error
        try:
            function,code=_FIXED_ENTRY
            if _fixed is not function or function.__code__ is not code:
                raise ValueError('Original namespace batch verifier changed')
            function()
            proof,_=_lifetime(self)
            if self.closed or self.token is None or _ACTIVE.get() is not self:
                raise ValueError('Original namespace batch closure required')
            # Bypass only the routing entry, NEVER the original implementation.
            namespace._REQUIRE(proof)
            _lifetime(self)
        except BaseException as verification:
            if primary is None:primary=verification
            elif verification is not primary:primary.namespace_batch_exit_error=verification
        finally:
            self.closed=True
            if self.token is not None:
                try:
                    if _ACTIVE.get() is not self:raise ValueError('Namespace batch context closure uncertain')
                    _ACTIVE.reset(self.token)
                except BaseException as cleanup:
                    self.state_uncertain=True
                    if primary is None:primary=cleanup
                    else:primary.namespace_batch_cleanup_error=cleanup
        if primary is not None:
            _STOP(self,primary)
            if error is None:raise primary
        else:self.complete=True
        return False


def read_batch(proof,round):
    """Explicit private factory; caller owns original fence and receipt pool."""
    _fixed()
    return _CLASS(proof,round)


def try_verify(value):
    """False means unselected; selected failures NEVER fall back to old data."""
    _fixed()
    batch=_ACTIVE.get()
    if batch is None:return False
    if type(batch) is not _CLASS:raise ValueError('Original namespace batch context required')
    _CHECK(batch,value)
    return True


def try_verify_composed(value):
    """One complete implementation envelope per IO side, never permission.

    The legacy entry/method remain independently usable. This composition
    retains both fresh roots, both full scopes and both borrowed-round checks;
    only immediately repeated pure implementation admission is consolidated.
    """
    from batchweaponiser.fmod import fmod_receipt_namespace_identity as namespace
    batch_fixed,batch_code=_FIXED_ENTRY
    if _fixed is not batch_fixed or batch_fixed.__code__ is not batch_code:
        raise ValueError('Original namespace batch verifier changed')
    batch_fixed()
    fixed,code=namespace._FIXED_ENTRY
    if namespace._fixed is not fixed or fixed.__code__ is not code:
        raise ValueError('Original namespace implementation changed')
    fixed()
    batch=_ACTIVE.get()
    if batch is None:return False
    if type(batch) is not _CLASS:raise ValueError('Original namespace batch context required')
    try:
        proof,_=_lifetime_state(batch)
        if (batch.closed or batch.failed or batch.token is None or _ACTIVE.get() is not batch
                or value is not proof or type(value) is not namespace.ReceiptNamespaceIdentity):
            raise ValueError('Original active namespace batch/proof required')
        namespace._scope(proof)
        namespace._root(proof);namespace._root(proof)
        # Native path calls are the interference boundary. Recheck all live
        # implementations BEFORE invoking any exit observer or round method.
        if namespace._fixed is not fixed or fixed.__code__ is not code:
            raise ValueError('Original namespace implementation changed')
        fixed()
        if _fixed is not batch_fixed or batch_fixed.__code__ is not batch_code:
            raise ValueError('Original namespace batch verifier changed')
        batch_fixed()
        namespace._scope(proof)
        _lifetime_state(batch);batch.checks+=1
    except BaseException as error:_STOP(batch,error);raise
    return True


_CLASS=_Batch;_SHAPE=tuple(vars(_CLASS))
_MEMBERS=tuple((name,value,value.__code__ if type(value) is FunctionType else None) for name,value in vars(_CLASS).items())
_STOP=_stop;_CHECK=_Batch.check
_FIXED_ENTRY=_fixed,_fixed.__code__
_FUNCTIONS=tuple((fn.__name__,fn,fn.__code__) for fn in
    (_fixed,_lifetime,_lifetime_state,_stop,read_batch,try_verify,try_verify_composed))
_FENCE_CLASSES=tuple((name,cls,tuple(vars(cls)),tuple(
    (key,value,value.__code__ if type(value) is FunctionType else None) for key,value in vars(cls).items()))
    for name,cls in (('_ReviewRound',_ROUND),('_PrivateReviewFence',type(_PROCESS))))
