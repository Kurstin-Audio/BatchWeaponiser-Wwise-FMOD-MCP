"""Source-only composition, retaining OLD reference-group permission points.

No permission or bytes cache, new native resources, SDK or write admission.
Only physical SOURCE observations are bracketed by the original outer group.
"""
from contextlib import contextmanager
from contextvars import ContextVar
import os
import threading
import types

from batchweaponiser.fmod import fmod_bounded_source_epoch as sources

_ACTIVE=ContextVar('fmod_private_source_segment',default=None)
_PIN=ContextVar('fmod_private_source_segment_pin',default=None)
_POINT=ContextVar('fmod_original_reference_permission_point',default=None)
_CONTEXTS=(_ACTIVE,_PIN,_POINT)
_CONTEXT_PIN=(_CONTEXTS,)


def require_implementation():
    if (type(_TABLES) is not tuple or len(_TABLES)!=4 or _TABLES is not _TABLE_PIN[0]
            or any(current is not original for current,original in zip(
                (_FUNCTIONS,_GENERATORS,_DEPENDENCIES,_CONTEXTS),_TABLES))):
        raise ValueError('Original source-segment implementation tables changed')
    if (_CONTEXTS is not _CONTEXT_PIN[0] or _ACTIVE is not _CONTEXTS[0]
            or _PIN is not _CONTEXTS[1] or _POINT is not _CONTEXTS[2]):
        raise ValueError('Original source-segment contexts changed')
    for name,function,code in _FUNCTIONS:
        if globals().get(name) is not function or function.__code__ is not code:
            raise ValueError('Original source-segment function changed')
    for wrapper,generator,code,cells in _GENERATORS:
        if (wrapper.__wrapped__ is not generator or generator.__code__ is not code
                or wrapper.__closure__ is not cells or len(cells)!=1
                or type(cells[0]) is not types.CellType or cells[0].cell_contents is not generator):
            raise ValueError('Original source-segment generator changed')
    for owner,name,value,code in _DEPENDENCIES:
        if vars(owner).get(name) is not value or code is not None and value.__code__ is not code:
            raise ValueError('Original source-segment dependency changed')
    sources._verify_reference_fence()


def _bound(binding,epoch):
    require_implementation()
    if (type(binding) is not tuple or len(binding)!=6 or _ACTIVE.get() is not binding
            or _PIN.get() is not binding or binding[1] is not epoch
            or type(epoch) is not sources.SourceEpoch or sources._current() is not epoch
            or binding[3]!=os.getpid() or binding[4]!=threading.get_ident()
            or binding[5] is not threading.current_thread()
            or type(binding[0]) is not sources._ReferenceGroup
            or sources._reference_current() is not binding[0] or epoch.boundary is not binding[2]
            or _POINT.get() is not None and _POINT.get() is not binding):
        raise ValueError('Original live source-segment binding required')
    epoch.require();binding[0]._structure()


def _stop(epoch,error):
    binding=_EPOCH_STOP
    if (type(_STOP_PIN) is tuple and len(_STOP_PIN)==2 and type(binding) is tuple and len(binding)==2
            and type(binding[0]) is types.FunctionType and type(binding[1]) is types.CodeType
            and binding is _STOP_PIN[0] and _EPOCH_TYPE is _STOP_PIN[1]
            and type(epoch) is _EPOCH_TYPE and binding[0].__code__ is binding[1]):binding[0](epoch,error)
    else:error.source_segment_state_uncertain=True
    error.source_segment_failed=True


@contextmanager
def _original_reference_point(binding):
    """The original group's TWO fresh permissions, not another source fence.

    Do not push an ordinary boundary: the old reference group had its own empty
    child stack, so an inner lineage boundary must still schedule its old pair.
    """
    epoch=binding[1];_bound(binding,epoch);stop=_stop;stop_code=stop.__code__
    if _POINT.get() is not None or binding[0].stack:
        raise ValueError('Original reference permission point cannot nest')
    point_var=_POINT;token=point_var.set(binding);primary=None
    try:
        epoch.permission();_bound(binding,epoch)
        yield
    except BaseException as error:
        primary=error
        if stop.__code__ is stop_code:stop(epoch,error)
        else:error.source_segment_state_uncertain=True
        raise
    finally:
        try:
            if primary is None:
                _bound(binding,epoch)
                if _POINT.get() is not binding:raise ValueError('Original reference point changed')
                epoch.permission();_bound(binding,epoch)
        except BaseException as cleanup:
            if stop.__code__ is stop_code:stop(epoch,cleanup)
            else:cleanup.source_segment_state_uncertain=True
            if primary is None:primary=cleanup;raise
            primary.source_reference_point_exit_error=cleanup
        finally:
            try:point_var.reset(token)
            except BaseException as cleanup:
                if stop.__code__ is stop_code:stop(epoch,cleanup)
                cleanup.source_segment_state_uncertain=True
                if primary is None:raise
                primary.source_reference_point_cleanup_error=cleanup


def try_reference_point(epoch):
    """None is unselected, never a cached successful permission."""
    require_implementation();stop=_stop;stop_code=stop.__code__;binding=_ACTIVE.get()
    if binding is None:
        if _PIN.get() is not None or _POINT.get() is not None:
            error=ValueError('Original source-segment context lost');stop(epoch,error);raise error
        return None
    try:
        _bound(binding,epoch)
        if binding[0].stack or _POINT.get() is binding:return None
        return _original_reference_point(binding)
    except BaseException as error:
        if stop.__code__ is stop_code:stop(epoch,error)
        else:error.source_segment_state_uncertain=True
        raise


@contextmanager
def readonly_source_segment():
    require_implementation();stop=_stop;stop_code=stop.__code__;epoch=sources._current()
    if _ACTIVE.get() is not None or _PIN.get() is not None or _POINT.get() is not None:
        error=ValueError('Source segment cannot replay or inherit a context')
        if epoch is not None:stop(epoch,error)
        raise error
    if epoch is None:
        yield;return
    epoch.require()
    if len(epoch._original)==7 or epoch.boundary is not None:
        yield;return
    with sources.readonly_reference_guard() as group:
        binding=(group,epoch,epoch.boundary,os.getpid(),threading.get_ident(),threading.current_thread())
        active_var=_ACTIVE;pin_var=_PIN
        token=active_var.set(binding);pin=pin_var.set(binding);primary=None
        try:
            _bound(binding,epoch)
            yield
        except BaseException as error:
            primary=error
            if stop.__code__ is stop_code:stop(epoch,error)
            else:error.source_segment_state_uncertain=True
            raise
        finally:
            try:
                if primary is None:
                    _bound(binding,epoch)
                    if _POINT.get() is not None:raise ValueError('Original reference point did not close')
            except BaseException as cleanup:
                if stop.__code__ is stop_code:stop(epoch,cleanup)
                else:cleanup.source_segment_state_uncertain=True
                if primary is None:primary=cleanup;raise
                primary.source_segment_exit_error=cleanup
            finally:
                try:
                    active_var.reset(token);pin_var.reset(pin)
                except BaseException as cleanup:
                    if stop.__code__ is stop_code:stop(epoch,cleanup)
                    cleanup.source_segment_state_uncertain=True
                    if primary is None:raise
                    primary.source_segment_cleanup_error=cleanup


_FUNCTIONS=tuple((fn.__name__,fn,fn.__code__) for fn in
    (require_implementation,_bound,_stop,try_reference_point,_original_reference_point,readonly_source_segment))
_GENERATORS=tuple((fn,fn.__wrapped__,fn.__wrapped__.__code__,fn.__closure__)
    for fn in (_original_reference_point,readonly_source_segment))
_DEPENDENCIES=tuple((owner,name,value,getattr(value,'__code__',None)) for owner,name in
    ((sources,'_verify_reference_fence'),(sources,'_current'),(sources,'_reference_current'),
     (sources,'readonly_reference_guard'),(sources,'SourceEpoch'),(sources,'_ReferenceGroup'),
     (os,'getpid'),(threading,'get_ident'),(threading,'current_thread')) for value in (vars(owner)[name],))
_EPOCH_TYPE=sources.SourceEpoch
_EPOCH_STOP=sources.SourceEpoch.stop,sources.SourceEpoch.stop.__code__
_STOP_PIN=(_EPOCH_STOP,_EPOCH_TYPE)
_TABLES=(_FUNCTIONS,_GENERATORS,_DEPENDENCIES,_CONTEXTS)
_TABLE_PIN=(_TABLES,)

# If this module was imported first, the epoch returned while this module was
# partial. Link only NOW, after every fixed function/table has been defined.
if '_SEGMENT_BINDING' not in vars(sources):
    import sys
    sources._install_segment_module(sys.modules[__name__])
