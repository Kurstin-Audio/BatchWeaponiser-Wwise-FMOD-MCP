"""Private format 2 immutable memory data. Never permission/file evidence.

Every mutable occurrence is visited freshly, in legacy order. Only immutable
leaf wrappers are omitted; bool/float remain tagged to preserve exact types.
No memoization, cross-call cache, IO, source check or SDK dispatch.
"""
import math

FORMAT=2


def capture(value,stack=None):
    kind=type(value)
    if value is None or kind is str or kind is bytes or kind is int:return value
    if kind is bool:return ('bool',True) if value else ('bool',False)
    if kind is float:
        if not math.isfinite(value):raise ValueError('Finite complete binding data required')
        return ('float',repr(value))
    if kind is not dict and kind is not list and kind is not tuple:
        raise ValueError('Unknown/custom mutable binding data refused without hooks')
    stack=set() if stack is None else stack
    if id(value) in stack:raise ValueError('Cyclic binding data refused')
    stack.add(id(value))
    try:
        if kind is dict:
            if any(type(key) is not str for key in value):raise ValueError('Literal binding field names required')
            return ('dict',tuple([(key,capture(value[key],stack)) for key in sorted(value)]))
        return (kind.__name__,tuple([capture(child,stack) for child in value]))
    finally:stack.remove(id(value))


def assert_unchanged(value,frozen,stack=None):
    kind=type(value)
    if value is None or kind is str or kind is bytes or kind is int:
        if type(frozen) is not kind or value!=frozen:raise ValueError('Original literal value/type changed')
        return
    if type(frozen) is not tuple or len(frozen)!=2 or type(frozen[0]) is not str:
        raise ValueError('Original literal binding format changed')
    tag=frozen[0]
    if kind is bool:
        if tag!='bool' or type(frozen[1]) is not bool or value!=frozen[1]:
            raise ValueError('Original literal value/type changed')
        return
    if kind is float:
        if (not math.isfinite(value) or tag!='float' or type(frozen[1]) is not str
                or repr(value)!=frozen[1]):raise ValueError('Original finite literal float changed')
        return
    if kind is not dict and kind is not list and kind is not tuple:
        raise ValueError('Unknown/custom mutable binding data refused without hooks')
    if tag!=kind.__name__ or type(frozen[1]) is not tuple or len(value)!=len(frozen[1]):
        raise ValueError('Original literal structure changed')
    stack=set() if stack is None else stack
    if id(value) in stack:raise ValueError('Cyclic binding data refused')
    stack.add(id(value))
    try:
        if kind is dict:
            if any(type(key) is not str for key in value):raise ValueError('Literal binding field names required')
            for key,row in zip(sorted(value),frozen[1]):
                if type(row) is not tuple or len(row)!=2 or type(row[0]) is not str or key!=row[0]:
                    raise ValueError('Original literal field set changed')
                assert_unchanged(value[key],row[1],stack)
        else:
            for child,original in zip(value,frozen[1]):assert_unchanged(child,original,stack)
    finally:stack.remove(id(value))


def functions():
    """Exact fixed implementation only; no codec supplied by a caller."""
    if type(FORMAT) is not int or FORMAT!=2 or math.isfinite is not _FINITE:
        raise ValueError('Original compact literal format changed')
    for name,function,code,defaults in _ORIGINAL:
        if (globals()[name] is not function or function.__code__ is not code
                or function.__defaults__ is not defaults or function.__kwdefaults__ is not None
                or function.__closure__ is not None
                or type(function.__dict__) is not dict or len(function.__dict__)!=0
                or type(function.__annotations__) is not dict or len(function.__annotations__)!=0):
            raise ValueError('Original compact literal implementation changed')
    return capture,assert_unchanged


_FINITE=math.isfinite
_ORIGINAL=tuple((function.__name__,function,function.__code__,function.__defaults__)
    for function in (capture,assert_unchanged,functions))
