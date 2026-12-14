"""Explicit private immutable MEMORY encoding; never permission/file data.

Every mutable occurrence is fully cloned without hooks before marshal sees it.
Version 2 avoids reference/alias encoding; large bytes remain complete immutable
side values. No decoding, external serialized input, IO or authority cache.
Not selected by the original lineage/default member issuer.
"""
import marshal
import math

FORMAT=3
MARSHAL_VERSION=2
SIDE_BYTES_MIN=1024


def _clone(value,path,raw_bytes,stack):
    kind=type(value)
    if value is None or kind is str or kind is bool or kind is int:return value
    if kind is bytes:
        if len(value)>SIDE_BYTES_MIN:raw_bytes.append((path,value));return None
        return value
    if kind is float:
        if not math.isfinite(value):raise ValueError('Finite complete binary literal required')
        return value
    if kind is not dict and kind is not list and kind is not tuple:
        raise ValueError('Exact binary literal types required without hooks')
    if id(value) in stack:raise ValueError('Cyclic binary literal refused')
    stack.add(id(value))
    try:
        if kind is dict:
            if any(type(key) is not str for key in value):raise ValueError('Exact binary literal keys required')
            return {key:_clone(value[key],path+(key,),raw_bytes,stack) for key in sorted(value)}
        values=[_clone(item,path+(index,),raw_bytes,stack) for index,item in enumerate(value)]
        return tuple(values) if kind is tuple else values
    finally:stack.remove(id(value))


def _frozen(value):
    if (type(value) is not tuple or len(value)!=2 or type(value[0]) is not bytes
            or type(value[1]) is not tuple):
        raise ValueError('Original complete binary memory binding required')
    for row in value[1]:
        if (type(row) is not tuple or len(row)!=2 or type(row[0]) is not tuple
                or any(type(part) not in (str,int) for part in row[0])
                or type(row[1]) is not bytes or len(row[1])<=SIDE_BYTES_MIN):
            raise ValueError('Original exact binary memory side values required')


def capture(value):
    entry,code=_FUNCTIONS_ENTRY
    if functions is not entry or entry.__code__ is not code:
        raise ValueError('Original binary literal entry changed')
    entry();raw_bytes=[];plain=_clone(value,(),raw_bytes,set())
    encoded=marshal.dumps(plain,MARSHAL_VERSION)
    result=encoded,tuple(raw_bytes)
    entry();return result


def assert_unchanged(value,frozen):
    entry,code=_FUNCTIONS_ENTRY
    if functions is not entry or entry.__code__ is not code:
        raise ValueError('Original binary literal entry changed')
    entry();_frozen(frozen)
    if capture(value)!=frozen:raise ValueError('Complete binary literal changed')
    entry()


def functions():
    if (type(FORMAT) is not int or FORMAT!=3 or type(MARSHAL_VERSION) is not int or MARSHAL_VERSION!=2
            or type(SIDE_BYTES_MIN) is not int or SIDE_BYTES_MIN!=1024
            or marshal.dumps is not _ENCODER or math.isfinite is not _FINITE):
        raise ValueError('Original binary literal implementation changed')
    for name,function,code in _ORIGINAL:
        if (globals()[name] is not function or function.__code__ is not code
                or function.__defaults__ is not None or function.__kwdefaults__ is not None
                or function.__closure__ is not None
                or type(function.__dict__) is not dict or function.__dict__
                or type(function.__annotations__) is not dict or function.__annotations__):
            raise ValueError('Original binary literal implementation changed')
    return capture,assert_unchanged


_ENCODER=marshal.dumps
_FINITE=math.isfinite
_ORIGINAL=tuple((function.__name__,function,function.__code__) for function in
               (_clone,_frozen,capture,assert_unchanged,functions))
_FUNCTIONS_ENTRY=functions,functions.__code__
