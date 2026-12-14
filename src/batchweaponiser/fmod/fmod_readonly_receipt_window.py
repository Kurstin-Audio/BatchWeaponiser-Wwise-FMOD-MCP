"""Private OFF-default inline DATA window. Never permission or SDK admission.

Original complete binding/hash guards run at both ends. Each read still hashes
the entire original inline span. No new bytes/handles, Token or cross-round cache.
Only an explicit original readonly round may select this DATA path.
"""
from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
import inspect
import threading

from batchweaponiser.fmod import fmod_canonical_terminal_batch as terminal
from batchweaponiser.fmod import fmod_canonical_receipt_codec as codec
from batchweaponiser.fmod import fmod_canonical_receipt_owner as canonical
from batchweaponiser.fmod import fmod_receipt_checkpoint as receipts
from batchweaponiser.fmod import fmod_namespace_read_batch as batches
from batchweaponiser.fmod import fmod_private_review_fence as fences
from batchweaponiser.fmod.fmod_journal_memory_binding import capture_journal_memory as _journal_memory
from batchweaponiser.fmod.fmod_journal_memory_binding import compare_journal_memory
from batchweaponiser.fmod.fmod_lineage_obligations import UNHANDLED
from batchweaponiser.fmod.fmod_scalars import _json

_ACTIVE=receipts._readonly_window_route
_ACTIVE_IDENTITY=(_ACTIVE,)
_ROUND_TYPE=fences._ReviewRound
_REQUIRE=_ROUND_TYPE.require


class Window:
    __slots__=('binding','original_binding','memory','closed','failed','error','reads','__weakref__')
    def __bool__(self):raise TypeError('Inline window DATA is not permission')


def _fixed():
    if Window is not _CLASS:raise ValueError('Original candidate class required')
    if (type(_TABLES) is not tuple or len(_TABLES)!=7
            or any(value is not original for value,original in zip(
                (_FUNCTIONS,_DEPENDENCIES,_CLASS_FIELDS,_ACTIVE_IDENTITY,_BOOL_ENTRY,_GENERATOR_ENTRY,_SLOTS),_TABLES))):
        raise ValueError('Original candidate implementation/context tables required')
    if (_ACTIVE is not _ACTIVE_IDENTITY[0] or receipts._readonly_window_route is not _ACTIVE):
        raise ValueError('Original candidate context required')
    fields=type.__getattribute__(Window,'__dict__')
    if (len(fields)!=len(_CLASS_FIELDS) or any(type(name) is not str for name in fields)
            or any(fields.get(name) is not value for name,value in _CLASS_FIELDS)):
        raise ValueError('Original candidate descriptors required')
    if inspect.getattr_static(Window,'__bool__') is not _BOOL_ENTRY[0] or _BOOL_ENTRY[0].__code__ is not _BOOL_ENTRY[1]:
        raise ValueError('Candidate DATA must not become permission')
    if open_window.__wrapped__ is not _GENERATOR_ENTRY[0] or _GENERATOR_ENTRY[0].__code__ is not _GENERATOR_ENTRY[1]:
        raise ValueError('Original candidate lifetime implementation required')
    for namespace,name,function,code in _FUNCTIONS:
        if namespace.get(name) is not function or function.__code__ is not code:
            raise ValueError('Original candidate implementation required')
    for module,name,function,code in _DEPENDENCIES:
        if vars(module).get(name) is not function or (code is not None and function.__code__ is not code):
            raise ValueError('Original candidate dependency required')


def _slot_get(window,name):
    for key,descriptor in _SLOTS:
        if key==name:return descriptor.__get__(window,_CLASS)
    raise ValueError('Unknown candidate bookkeeping slot')


def _slot_set(window,name,value):
    for key,descriptor in _SLOTS:
        if key==name:descriptor.__set__(window,value);return
    raise ValueError('Unknown candidate bookkeeping slot')


def _poison(window,error):
    _slot_set(window,'failed',True)
    if _slot_get(window,'error') is None:_slot_set(window,'error',error)
    binding=_slot_get(window,'binding')
    if binding is not None:
        journal,pool,view,_,_,_,_,_,_,_,round=binding
        pool.failed=True;view.failed=True;journal.failed=True
        try:
            round.fence._identity()  # Never acquire an inherited fork lock.
            with round.fence.lock:
                if round.poison is None:round.poison=error
                if all(error is not old for old in round.raw_errors):round.raw_errors.append(error)
        except BaseException as secondary:
            error.readonly_window_bookkeeping_error=secondary
            error.readonly_window_bookkeeping_uncertain=True
    error.readonly_receipt_window=window


def _alive(window):
    function,code=_FIXED_ENTRY
    if _fixed is not function or function.__code__ is not code:
        raise ValueError('Original candidate verifier required')
    function()
    if type(window) is not _CLASS or window.closed is not False or window.failed is not False:
        raise ValueError('Original live candidate window required')
    canonical._api()  # Original Requirements descriptor/code checks, no IO.
    if window.binding is not window.original_binding:
        raise ValueError('Original candidate binding identity required')
    journal,pool,view,store,root,index,arm,requirements,rows,expected,round=window.binding
    if type(round) is not _ROUND_TYPE or inspect.getattr_static(round,'require') is not _REQUIRE:
        raise ValueError('Original candidate review round implementation required')
    batch=batches._ACTIVE.get()
    if type(batch) is not batches._CLASS:
        raise ValueError('Original candidate namespace batch required')
    batches._fixed()  # Original slot descriptors AND fence methods, no IO.
    binding=batch.binding
    if (type(binding) is not tuple or len(binding)!=6 or binding is not batch.original_binding
            or batch.closed is not False or batch.failed is not False):
        raise ValueError('Original candidate namespace batch identity required')
    _,bound_pool=batches._lifetime_state(batch)
    if bound_pool is not pool:raise ValueError('Original candidate namespace pool required')
    if (_ACTIVE.get() is not window or receipts._active.get() is not pool or pool.closed is not False or pool.failed is not False or pool.journal is not view
            or fences._PROCESS_FENCE.reviewing is not round
            or binding[1] is not pool or binding[2] is not round
            or view.failed is not False or view.closed is not False or journal.failed is not False or store.failed is not False
            or store.root is not root or store.index is not index or view.root is not root
            or view._armed is not arm or view._original_arm is not arm
            or view._requirements is not requirements or view._original_requirements is not requirements
            or requirements.inline is not rows or arm[0] is not pool
            or type(arm[1]['raw']) is not bytes):
        raise ValueError('Original owned candidate lifetime/root/arm required')
    return window.binding


@contextmanager
def open_window(journal,expected):
    function,code=_FIXED_ENTRY
    if _fixed is not function or function.__code__ is not code:
        raise ValueError('Original candidate verifier required')
    function();window=None;primary=None;token=None
    current=_ACTIVE.get()
    if current is not None:
        error=ValueError('Candidate windows must not nest')
        if type(current) is _CLASS:_poison(current,error)
        raise error
    try:
        result=terminal.verify_inline_terminal(journal,expected)
        if result is UNHANDLED:raise ValueError('Candidate requires complete inline history')
        if result.get('complete') is not True:raise ValueError('Complete original entry verification required')
        pool=receipts._active.get();view=pool.journal
        store,root,index=receipts._canonical_journal_bound(journal,None,view,pool,None,None)
        round=fences._PROCESS_FENCE.reviewing
        window=Window();window.closed=False;window.failed=False;window.error=None;window.reads=0
        arm=view._armed;requirements=view._requirements
        window.binding=(journal,pool,view,store,root,index,arm,requirements,requirements.inline,expected,round)
        window.original_binding=window.binding
        window.memory=_journal_memory(journal)
        token=_ACTIVE.set(window)
        _alive(window)
        yield window
    except BaseException as error:
        primary=error
        if window is not None:_poison(window,error)
        raise
    finally:
        if window is not None:
            try:
                if _slot_get(window,'error') is not None:raise _slot_get(window,'error')
                binding=_alive(window)
                compare_journal_memory(journal,window.memory)
                result=terminal.verify_inline_terminal(journal,expected)
                if result is UNHANDLED or result.get('complete') is not True:
                    raise ValueError('Complete original exit verification required')
                receipts._canonical_journal_bound(journal,binding[3],binding[2],binding[1],binding[4],binding[5])
                compare_journal_memory(journal,window.memory)
                _alive(window)
            except BaseException as error:
                _poison(window,error)
                if primary is None:raise
                if error is not primary:primary.readonly_window_cleanup_error=error
            finally:
                _slot_set(window,'closed',True)
                if token is not None:_ACTIVE.reset(token)
                if _slot_get(window,'failed') is False:
                    for name in ('binding','original_binding','memory'):_slot_set(window,name,None)


def read_payload(window,receipt):
    """DATA only. The whole window may still fail at its original exit guard."""
    selected=None
    try:
        function,code=_FIXED_ENTRY
        if _fixed is not function or function.__code__ is not code:
            raise ValueError('Original candidate verifier required')
        function()  # Pin _alive before dispatch, not from inside a replaced function.
        journal,pool,view,store,root,index,arm,requirements,rows,expected,round=_alive(window)
        if (type(receipt) is not dict or any(type(key) is not str for key in receipt)
                or set(receipt)!={'format','context_sha256','sequence','sha256'}
                or type(receipt['sequence']) is not int
                or any(type(receipt[key]) is not str for key in ('format','context_sha256','sha256'))):
            raise ValueError('Exact original logical receipt required')
        sequence=receipt['sequence']
        if not 0<=sequence<len(expected) or _json(receipt)!=expected[sequence]:
            raise ValueError('Receipt is outside the original complete history')
        if (type(requirements) is not codec.Requirements or type(rows) is not tuple
                or type(requirements.external) is not tuple or requirements.external
                or len(rows)!=len(root[5]) or len(rows)!=len(expected)):
            raise ValueError('Complete original inline requirements required')
        body=arm[1]['raw']
        for number,item in enumerate(rows):
            record=root[5][number]
            if (type(item) is not tuple or len(item)!=3 or type(item[0]) is not int or item[0]!=number
                    or type(item[1]) is not str or item[1]!=record[2] or record[0]!='inline'
                    or type(item[2]) is not memoryview):
                raise ValueError('Complete ordered original inline span required')
            data=item[2]
            if (data.obj is not body or not data.readonly or data.ndim!=1 or data.itemsize!=1
                    or data.format!='B' or not data.c_contiguous or data.nbytes!=record[3]):
                raise ValueError('Original immutable complete body span required')
            if number==sequence:selected=data
        if selected is None or hashlib.sha256(selected).hexdigest()!=root[5][sequence][4]:
            raise ValueError('Complete original inline digest required')
        raw=bytes(selected);_alive(window);window.reads+=1
        return raw
    except BaseException as error:
        if type(window) is _CLASS and _slot_get(window,'closed') is False:
            if type(selected) is memoryview:
                try:
                    if selected.readonly and type(selected.obj) is bytes:error.readonly_window_bytes=bytes(selected)
                except BaseException as secondary:error.readonly_window_bytes_error=secondary
            _poison(window,error)
        raise


def try_read(journal,receipt):
    """Only routing DATA; unselected reads retain their entire original path."""
    function,code=_FIXED_ENTRY
    if _fixed is not function or function.__code__ is not code:
        raise ValueError('Original readonly window implementation required')
    function()
    window=_ACTIVE.get()
    if window is None:return UNHANDLED
    if type(window) is not _CLASS:
        raise ValueError('Original readonly window context required')
    binding=_slot_get(window,'original_binding')
    if type(binding) is not tuple or len(binding)!=11 or binding[0] is not journal:
        error=ValueError('Receipt is outside the original readonly journal')
        _poison(window,error);raise error
    return read_payload(window,receipt)


_CLASS=Window
_CLASS_FIELDS=tuple(vars(Window).items())
_SLOTS=tuple((name,vars(Window)[name]) for name in Window.__slots__ if name!='__weakref__')
_BOOL_ENTRY=(Window.__bool__,Window.__bool__.__code__)
_GENERATOR_ENTRY=(open_window.__wrapped__,open_window.__wrapped__.__code__)
_FIXED_ENTRY=(_fixed,_fixed.__code__)
_FUNCTIONS=tuple((globals(),name,function,function.__code__) for name in
    ('_fixed','_slot_get','_slot_set','_poison','_alive','open_window','read_payload','try_read','_journal_memory','compare_journal_memory','_json','_REQUIRE')
    for function in (globals()[name],))
_DEPENDENCIES=tuple((module,name,function,getattr(function,'__code__',None)) for module,name in (
    (terminal,'verify_inline_terminal'),(receipts,'_canonical_journal_bound'),(canonical,'_api'),
    (batches,'_fixed'),(batches,'_lifetime_state'),(fences,'_ReviewRound'),(_ROUND_TYPE,'require'),
    (hashlib,'sha256'),(threading,'get_ident'),(threading,'current_thread'))
    for function in (vars(module)[name],))
_TABLES=(_FUNCTIONS,_DEPENDENCIES,_CLASS_FIELDS,_ACTIVE_IDENTITY,_BOOL_ENTRY,_GENERATOR_ENTRY,_SLOTS)
