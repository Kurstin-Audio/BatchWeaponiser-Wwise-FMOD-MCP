"""Complete canonical journal MEMORY only; no IO, guard or SDK admission.

Unknown objects are never treated as an opaque success bit. Only this Store's
specific backing/state/thread identities are references; their complete logical
fields are captured separately. Pure immutable tuples are validated recursively
once per capture, then identity-bound without copying overlapping root history.
"""
import math
from pathlib import Path
import types

from batchweaponiser.fmod.fmod_member_binding_snapshot import _fields,_function,_reference,_class_functions
from batchweaponiser.fmod.fmod_new_playlist_mode_journal import NewPlaylistModeJournal
from batchweaponiser.fmod.fmod_state import ProjectState

_PATH_TYPE=type(Path())
_PATH_BINDING=(Path,_PATH_TYPE)
_PATH_BINDING_IDENTITY=(_PATH_BINDING,)


def _immutable(value,memo):
    kind=type(value)
    if value is None or kind in (str,bytes,bool,int):return True
    if kind is float:return math.isfinite(value)
    if kind is not tuple:return False
    key=id(value)
    if key in memo:return memo[key]
    # A pure Python tuple-only graph cannot cycle; mutable bridges are rejected.
    result=all(_immutable(child,memo) for child in value);memo[key]=result
    return result


def _value(value,refs,known,memo,stack,*,integer_keys=False):
    kind=type(value)
    for label,original in known:
        if value is original:return ('known',label,_reference(refs,value))
    if kind in (types.FunctionType,types.CodeType):return ('implementation',_function(refs,value))
    if kind is _PATH_TYPE:return ('path',value.parts)
    if value is None:return ('none',)
    if kind is bytes:return ('immutable_bytes',_reference(refs,value))
    if kind in (str,bool,int):return (kind.__name__,value)
    if kind is float:
        if not math.isfinite(value):raise ValueError('Finite canonical memory required')
        return ('float',repr(value))
    if kind is tuple and _immutable(value,memo):
        return ('immutable_tuple',_reference(refs,value))
    if kind not in (tuple,list,dict):raise ValueError('Unknown canonical Store memory object refused')
    if id(value) in stack:raise ValueError('Cyclic canonical Store memory refused')
    stack.add(id(value))
    try:
        if kind is dict:
            expected=int if integer_keys else str
            if any(type(key) is not expected for key in value):raise ValueError('Exact canonical memory field keys required')
            return ('integer_dict' if integer_keys else 'dict',tuple(
                (key,_value(value[key],refs,known,memo,stack)) for key in sorted(value)))
        return (kind.__name__,tuple(_value(child,refs,known,memo,stack) for child in value))
    finally:stack.remove(id(value))


def _state_fields(state):
    if type(state) is not ProjectState:raise ValueError('Exact canonical ProjectState required')
    fields=type.__getattribute__(ProjectState,'__dict__');result={}
    if fields.get('__slots__')!=('project_key','root'):raise ValueError('Original canonical state slots required')
    for name in ('project_key','root'):
        descriptor=fields.get(name)
        if type(descriptor) is not types.MemberDescriptorType:
            raise ValueError('Original canonical state slot descriptors required without hooks')
        result[name]=descriptor.__get__(state,ProjectState)
    return result


def capture(binding,refs):
    """Append ALL fixed references to the original journal's existing ref list."""
    functions()
    from batchweaponiser.fmod.fmod_canonical_receipt_store import CanonicalReceiptStore
    if (type(binding) is not tuple or len(binding)!=3 or type(binding[0]) is not CanonicalReceiptStore
            or type(binding[1]) is not types.FunctionType or type(binding[2]) is not types.CodeType):
        raise ValueError('Exact canonical journal memory binding required')
    store=binding[0];fields=_fields(store,CanonicalReceiptStore)
    owner=fields.get('owner');state=fields.get('state');thread=fields.get('thread_object')
    if type(owner) is not NewPlaylistModeJournal:raise ValueError('Exact canonical backing journal required')
    backing=_fields(owner,NewPlaylistModeJournal)
    if '_canonical_store' in backing:raise ValueError('Nested canonical backing refused')
    # Failed state is still represented, never admitted as a successful seal.
    if (fields.get('failed') is not False or fields.get('state_uncertain') is not False
            or type(fields.get('errors')) is not list or fields['errors']
            or backing.get('failed') is not False
            or type(backing.get('raw_errors')) is not list or backing['raw_errors']):
        raise ValueError('Failed canonical Store cannot form a healthy memory binding')
    import threading
    if thread is not threading.current_thread():raise ValueError('Original canonical owner thread required')
    state_fields=_state_fields(state)
    known=(('store',store),('backing',owner),('state',state),('thread',thread))
    memo={};stack=set()
    def data(mapping,*,store_fields=False):
        return tuple((name,_value(value,refs,known,memo,stack,
            integer_keys=store_fields and name=='_owned')) for name,value in sorted(mapping.items()))
    result=(('binding',tuple(_function(refs,item) for item in binding)),
        ('store_methods',_class_functions(refs,store,fields)),('store_fields',data(fields,store_fields=True)),
        ('backing_methods',_class_functions(refs,owner,backing)),('backing_fields',data(backing)),
        ('state_methods',_class_functions(refs,state,{})),('state_fields',data(state_fields)))
    functions();return result


def functions():
    if (_PATH_BINDING is not _PATH_BINDING_IDENTITY[0]
            or Path is not _PATH_BINDING[0] or _PATH_TYPE is not _PATH_BINDING[1]):
        raise ValueError('Original exact canonical memory path type required')
    for name,function,code,defaults,kwdefaults,kwrows in _FUNCTIONS:
        if (globals().get(name) is not function or function.__code__ is not code
                or function.__defaults__ is not defaults or function.__kwdefaults__ is not kwdefaults):
            raise ValueError('Original canonical memory implementation required')
        if kwdefaults is not None and (type(kwdefaults) is not dict or len(kwdefaults)!=len(kwrows)
                or any(type(key) is not str for key in kwdefaults)
                or any(kwdefaults.get(key) is not value for key,value in kwrows)):
            raise ValueError('Original canonical memory keyword defaults required')
    return capture


_FUNCTIONS=tuple((function.__name__,function,function.__code__,function.__defaults__,function.__kwdefaults__,
    () if function.__kwdefaults__ is None else tuple(function.__kwdefaults__.items())) for function in
    (_immutable,_value,_state_fields,capture,functions,_fields,_function,_reference,_class_functions))
