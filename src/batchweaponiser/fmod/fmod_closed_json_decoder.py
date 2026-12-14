"""Fixed closed JSON DATA construction, never permission or provenance.

CPython3.12's original native scanner constructs only builtin JSON types. No
object hooks; exact builtin integer parsing and a fixed finite-float callback.
Fresh scanner/memo on EVERY call, complete text consumption, no result cache.
Unsupported platforms return None BEFORE selection; selected failures propagate.
Not a sandbox against arbitrary interpreter/native-extension modification.
"""
import math
import sys
import types
try:
    import _json
except ImportError:
    _json=None


def _finite(text):
    if type(text) is not str:raise ValueError('Literal JSON number required')
    value=_FLOAT(text)
    if not _FINITE(value):raise ValueError('Finite decoded JSON evidence required')
    return value


def _constant(text):raise ValueError('Nonfinite JSON constants refused')


def _verify():
    if (type(_ROOT_PIN) is not tuple or len(_ROOT_PIN)!=1 or type(_ROOTS) is not tuple
            or _ROOTS is not _ROOT_PIN[0] or type(_FUNCTION_PIN) is not tuple or len(_FUNCTION_PIN)!=1
            or type(_FUNCTIONS) is not tuple or _FUNCTIONS is not _FUNCTION_PIN[0]
            or type(_PLATFORM) is not tuple or len(_PLATFORM)!=2 or type(_PLATFORM[0]) is not str
            or type(_PLATFORM[1]) is not tuple
            or _PLATFORM!= (sys.implementation.name,sys.version_info[:2])
            or type(_QUALIFIED) is not bool or _QUALIFIED is not _ROOTS[5]):
        raise ValueError('Original closed JSON implementation roots required')
    for current,expected in zip((_SCANNER,_CONTEXT,_FLOAT,_INT,_FINITE),_ROOTS[:5]):
        if current is not expected:raise ValueError('Original closed JSON primitive changed')
    if types.SimpleNamespace is not _CONTEXT or math.isfinite is not _FINITE:
        raise ValueError('Original closed JSON context/numeric primitive changed')
    if _QUALIFIED:
        if type(_json) is not types.ModuleType or vars(_json).get('make_scanner') is not _SCANNER:
            raise ValueError('Original native JSON scanner changed')
        fields=vars(_SCANNER)
        if _SCANNER.__bases__ is not _BASES or tuple(fields)!=tuple(name for name,_ in _NAMESPACE):
            raise ValueError('Original native JSON scanner protocol changed')
        for name,member in _NAMESPACE:
            if fields[name] is not member:raise ValueError('Original native JSON scanner member changed')
    for name,function,code in _FUNCTIONS:
        if (globals().get(name) is not function or function.__code__ is not code
                or function.__defaults__ is not None or function.__kwdefaults__ is not None
                or function.__closure__ is not None or type(function.__dict__) is not dict or function.__dict__
                or type(function.__annotations__) is not dict or function.__annotations__):
            raise ValueError('Original fixed closed JSON implementation changed')


def functions():
    if type(_ENTRY) is not tuple or len(_ENTRY)!=2:raise ValueError('Original closed JSON entry required')
    verify,code=_ENTRY
    if _verify is not verify or verify.__code__ is not code:raise ValueError('Original closed JSON verifier changed')
    verify();return decode if _QUALIFIED else None


def decode(text):
    if type(_ENTRY) is not tuple or len(_ENTRY)!=2:raise ValueError('Original closed JSON entry required')
    verify,code=_ENTRY
    if _verify is not verify or verify.__code__ is not code:raise ValueError('Original closed JSON verifier changed')
    verify()
    if not _QUALIFIED or type(text) is not str:raise ValueError('Qualified exact immutable JSON string required')
    context=_CONTEXT(strict=True,object_hook=None,object_pairs_hook=None,
        parse_float=_finite,parse_int=_INT,parse_constant=_constant)
    scanner=_SCANNER(context)
    if (type(scanner) is not _SCANNER or scanner.strict is not True
            or scanner.object_hook is not None or scanner.object_pairs_hook is not None
            or scanner.parse_float is not _finite or scanner.parse_int is not _INT
            or scanner.parse_constant is not _constant):
        raise ValueError('Exact closed JSON scanner configuration required')
    index=0
    while index<len(text) and text[index] in ' \t\n\r':index+=1
    try:value,end=scanner(text,index)
    except StopIteration as error:raise ValueError('Complete JSON value required') from error
    while end<len(text) and text[end] in ' \t\n\r':end+=1
    if end!=len(text):raise ValueError('Trailing data after complete JSON value')
    verify();return value


def _unique_pairs(rows):
    value={}
    for key,item in rows:
        if key in value:raise ValueError('Complete report record has duplicate keys')
        value[key]=item
    return value


def unique_functions():
    """Separate duplicate-refusing ASCII DATA decoder; old API unchanged."""
    if type(_ENTRY) is not tuple or len(_ENTRY)!=2:raise ValueError('Original closed JSON entry required')
    verify,code=_ENTRY
    if _verify is not verify or verify.__code__ is not code:raise ValueError('Original closed JSON verifier changed')
    verify()
    return decode_unique_ascii if _QUALIFIED else None


def decode_unique_ascii(raw):
    """Construction proves closed finite types AND uniqueness at every object.

    Fresh scanner/memo on every call; no file/result/permission cache. ASCII,
    complete consumption and all numeric failures retain the old record policy.
    """
    if type(_ENTRY) is not tuple or len(_ENTRY)!=2:raise ValueError('Original closed JSON entry required')
    verify,code=_ENTRY
    if _verify is not verify or verify.__code__ is not code:raise ValueError('Original closed JSON verifier changed')
    verify()
    if not _QUALIFIED:raise ValueError('Qualified unique JSON construction required')
    if type(raw) is not bytes:raise ValueError('Exact immutable ASCII record required')
    text=raw.decode('ascii')
    context=_CONTEXT(strict=True,object_hook=None,object_pairs_hook=_unique_pairs,
        parse_float=_finite,parse_int=_INT,parse_constant=_constant)
    scanner=_SCANNER(context)
    if (type(scanner) is not _SCANNER or scanner.strict is not True
            or scanner.object_hook is not None or scanner.object_pairs_hook is not _unique_pairs
            or scanner.parse_float is not _finite or scanner.parse_int is not _INT
            or scanner.parse_constant is not _constant):
        raise ValueError('Exact unique JSON scanner configuration required')
    index=0
    while index<len(text) and text[index] in ' \t\n\r':index+=1
    try:value,end=scanner(text,index)
    except StopIteration as error:raise ValueError('Complete JSON value required') from error
    while end<len(text) and text[end] in ' \t\n\r':end+=1
    if end!=len(text):raise ValueError('Trailing data after complete JSON value')
    verify();return value


_PLATFORM=(sys.implementation.name,sys.version_info[:2])
_QUALIFIED=_PLATFORM==('cpython',(3,12)) and _json is not None
_SCANNER=_json.make_scanner if _QUALIFIED else None
_CONTEXT=types.SimpleNamespace;_FLOAT=float;_INT=int;_FINITE=math.isfinite
_BASES=_SCANNER.__bases__ if _QUALIFIED else None
_NAMESPACE=tuple(vars(_SCANNER).items()) if _QUALIFIED else ()
_ROOTS=(_SCANNER,_CONTEXT,_FLOAT,_INT,_FINITE,_QUALIFIED);_ROOT_PIN=(_ROOTS,)
_FUNCTIONS=tuple((function.__name__,function,function.__code__) for function in
    (_finite,_constant,_verify,functions,decode,_unique_pairs,unique_functions,decode_unique_ascii))
_FUNCTION_PIN=(_FUNCTIONS,);_ENTRY=_verify,_verify.__code__
