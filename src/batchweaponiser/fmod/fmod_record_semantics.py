"""Private complete JSON/semantic comparison, NEVER authoring authority.

Parse every token and compare every value without retaining a decoded record.
Only independently owned exact JSON literals use this candidate. Unsupported
depth, large leaf, custom type or syntax goes through the ORIGINAL comparison.
These fallback thresholds do not reject data or change any product limit.
Fixed implementation dependencies are rechecked at both comparison boundaries.
"""
import types
import json
import math
import re

from batchweaponiser.fmod.fmod_ascii_record_compare import _ascii_record_differs
from batchweaponiser.fmod.fmod_scalars import _json

_NUMBER=re.compile(rb'-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?')
_MISSING=object()


class _Unsupported(Exception):pass


def legacy_matches(raw,expected):
    record=json.loads(raw.decode('ascii'))
    return not (_ascii_record_differs(raw,_json(expected)) or record!=expected)


def _plain(value,stack=None,depth=0):
    if depth>64:return False
    kind=type(value)
    if value is None or kind in (str,int,bool):return True
    if kind is float:return math.isfinite(value)
    if kind not in (list,dict):return False
    stack=set() if stack is None else stack
    if id(value) in stack:return False
    stack.add(id(value))
    try:
        if kind is dict:
            for key,item in value.items():
                if type(key) is not str or not _plain(item,stack,depth+1):return False
        else:
            for item in value:
                if not _plain(item,stack,depth+1):return False
        return True
    finally:stack.remove(id(value))


class _Parser:
    def __init__(self,raw):self.raw=raw;self.index=0

    def space(self):
        while self.index<len(self.raw) and self.raw[self.index] in b' \t\n\r':self.index+=1

    def take(self,byte):
        self.space()
        if self.index>=len(self.raw) or self.raw[self.index]!=byte:raise _Unsupported()
        self.index+=1

    def string(self):
        start=self.index
        if start>=len(self.raw) or self.raw[start]!=34:raise _Unsupported()
        end=start
        while True:
            end=self.raw.find(b'"',end+1)
            if end<0 or end-start>1024*1024:raise _Unsupported()
            back=end-1
            while back>start and self.raw[back]==92:back-=1
            if (end-1-back)%2==0:break
        self.index=end+1
        # Original stdlib string escape, control-character and surrogate
        # semantics, one bounded leaf at a time, not a full-record decode.
        return json.loads(self.raw[start:self.index].decode('ascii'))

    def value(self,expected,depth=0):
        if depth>64:raise _Unsupported()
        self.space()
        if self.index>=len(self.raw):raise _Unsupported()
        char=self.raw[self.index]
        if char==123:
            self.index+=1;self.space();seen=set();same=type(expected) is dict
            if self.index<len(self.raw) and self.raw[self.index]==125:
                self.index+=1;return same and len(expected)==0
            while True:
                self.space();key=self.string()
                # Preserve original last-key-wins behaviour through fallback,
                # including distinct source keys normalised by surrogate decode.
                if key in seen:raise _Unsupported()
                seen.add(key);self.take(58)
                wanted=expected.get(key,_MISSING) if type(expected) is dict else _MISSING
                item_same=self.value(wanted,depth+1);same=item_same and same
                self.space()
                if self.index>=len(self.raw):raise _Unsupported()
                close=self.raw[self.index];self.index+=1
                if close==125:return same and len(seen)==len(expected)
                if close!=44:raise _Unsupported()
        if char==91:
            self.index+=1;self.space();count=0;same=type(expected) is list
            if self.index<len(self.raw) and self.raw[self.index]==93:
                self.index+=1;return same and len(expected)==0
            while True:
                wanted=expected[count] if type(expected) is list and count<len(expected) else _MISSING
                item_same=self.value(wanted,depth+1);same=item_same and same;count+=1
                self.space()
                if self.index>=len(self.raw):raise _Unsupported()
                close=self.raw[self.index];self.index+=1
                if close==93:return same and count==len(expected)
                if close!=44:raise _Unsupported()
        if char==34:actual=self.string()
        elif self.raw.startswith(b'true',self.index):self.index+=4;actual=True
        elif self.raw.startswith(b'false',self.index):self.index+=5;actual=False
        elif self.raw.startswith(b'null',self.index):self.index+=4;actual=None
        else:
            number=_NUMBER.match(self.raw,self.index)
            if number is None:raise _Unsupported()
            self.index=number.end();actual=json.loads(number.group().decode('ascii'))
        return expected is not _MISSING and actual==expected

    def complete(self,expected):
        same=self.value(expected);self.space()
        if self.index!=len(self.raw):raise _Unsupported()
        return same


def _canonical_differs(raw,expected):
    encoder=json.JSONEncoder(sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False)
    offset=0;differs=False
    for text in encoder.iterencode(expected):
        for start in range(0,len(text),64*1024):
            block=text[start:start+64*1024].encode('ascii')
            if raw[offset:offset+len(block)]!=block:differs=True
            offset+=len(block)
    return differs or offset!=len(raw)


def _same_plain(left,right,depth=0):
    """Original value equality only within the closed builtin JSON domain.

    Never dispatch equality on a dynamically introduced custom object. Such
    data must use a freshly parsed ORIGINAL record, not the snapshot's possibly
    different bool/int/float representation or Python object identity.
    """
    if depth>64:raise _Unsupported()
    kind=type(right)
    if (right is not None and kind not in (str,int,bool,float,list,dict)
            or kind is float and not math.isfinite(right)):
        raise _Unsupported()
    if type(left) is dict:
        if kind is not dict or len(left)!=len(right):return False
        count=0
        for key,value in right.items():
            if type(key) is not str:raise _Unsupported()
            if key not in left or not _same_plain(left[key],value,depth+1):return False
            count+=1
        return count==len(left)
    if type(left) is list:
        if kind is not list or len(left)!=len(right):return False
        count=0
        for previous,current in zip(left,right):
            if not _same_plain(previous,current,depth+1):return False
            count+=1
        return count==len(left)==len(right)
    if kind in (dict,list):return False
    return left==right


def _matches_record(raw,expected):
    if type(raw) is not bytes or not raw.isascii() or not _plain(expected):
        return legacy_matches(raw,expected)
    # A small container-only clone retains immutable large strings by reference.
    # It is never an authority snapshot. Closed-literal equality observes live
    # data again; unsupported late types use the original full comparison.
    try:snapshot=_clone_plain(expected)
    except (_Unsupported,RuntimeError,KeyError,IndexError):return legacy_matches(raw,expected)
    if not _plain(snapshot):return legacy_matches(raw,expected)
    try:same=_Parser(raw).complete(snapshot)
    except (_Unsupported,ValueError,RecursionError):return legacy_matches(raw,expected)
    if not _plain(expected):return legacy_matches(raw,expected)
    if _canonical_differs(raw,expected):return False
    if not _plain(expected):return legacy_matches(raw,expected)
    if not same:return False
    try:return _same_plain(snapshot,expected)
    except (_Unsupported,RuntimeError,KeyError,IndexError):return legacy_matches(raw,expected)



def _clone_plain(value,memo=None,depth=0):
    """Container-only owned clone; no user hooks or stdlib dispatch table."""
    if depth>64:raise _Unsupported()
    kind=type(value)
    if value is None or kind in (str,int,bool):return value
    if kind is float:
        if not math.isfinite(value):raise _Unsupported()
        return value
    if kind not in (list,dict):raise _Unsupported()
    memo={} if memo is None else memo
    key=id(value)
    if key in memo:return memo[key]
    result={} if kind is dict else [];memo[key]=result
    if kind is dict:
        for name,item in value.items():
            if type(name) is not str:raise _Unsupported()
            result[name]=_clone_plain(item,memo,depth+1)
    else:
        for item in value:result.append(_clone_plain(item,memo,depth+1))
    return result


def _map_state(value):
    if value is None:return None
    if type(value) is not dict:raise ValueError('Exact implementation keyword mapping required')
    return value,tuple(value.items())


def _same_map(value,state):
    if state is None:return value is None
    original,items=state
    return (value is original and type(value) is dict and len(value)==len(items)
            and all(type(key) is str for key in value)
            and all(value.get(key,_ABSENT) is item for key,item in items))


def _function_state(function):
    return (function,function.__code__,function.__defaults__,_map_state(function.__kwdefaults__),function.__closure__)


def _require_function(state):
    function,code,defaults,keywords,closure=state
    if (function.__code__ is not code or function.__defaults__ is not defaults
            or not _same_map(function.__kwdefaults__,keywords) or function.__closure__ is not closure):
        raise ValueError('Original record semantic function/code/defaults changed')


def _api():
    if _REGISTRY is not _REGISTRY_PIN:raise ValueError('Original record semantic registry changed')
    own,classes,functions,dependencies,decoder,constants=_REGISTRY
    # Validate every local callable before invoking even a validation helper.
    for name,function,state in own:
        if globals().get(name) is not function:raise ValueError('Original record semantic entry changed')
        if (function.__code__ is not state[1] or function.__defaults__ is not state[2]
                or function.__closure__ is not state[4]):
            raise ValueError('Original record semantic implementation changed')
    for name,function,state in own:
        _require_function(state)
    for cls,fields,bases in classes:
        current=type.__getattribute__(cls,'__dict__')
        if (type.__getattribute__(cls,'__bases__') is not bases or tuple(current)!=tuple(name for name,_ in fields)
                or any(current[name] is not value for name,value in fields)):
            raise ValueError('Original record semantic class/descriptor changed')
    for state in functions:_require_function(state)
    for namespace,name,value in dependencies:
        if namespace.get(name,_ABSENT) is not value:
            raise ValueError('Original record semantic dependency changed')
    instance,fields,memo=decoder
    if json._default_decoder is not instance:raise ValueError('Original JSON decoder changed')
    current=object.__getattribute__(instance,'__dict__')
    if (type(current) is not dict or tuple(current)!=tuple(name for name,_ in fields)
            or any(current[name] is not value for name,value in fields)
            or type(memo) is not dict or len(memo)!=0):
        raise ValueError('Original JSON decoder configuration changed')
    if not _same_map(json.decoder._CONSTANTS,constants):
        raise ValueError('Original JSON constant semantics changed')


def _checked_api():
    if _API_ENTRY is not _API_PIN:raise ValueError('Original record semantic API binding changed')
    function,code=_API_ENTRY
    if _api is not function or function.__code__ is not code:
        raise ValueError('Original record semantic API changed')
    function()


def matches_record(raw,expected):
    """Full parse/bytes/live semantics, never a successful SDK permission."""
    if _checked_api is not _CHECK_ENTRY[0] or _checked_api.__code__ is not _CHECK_ENTRY[1]:
        raise ValueError('Original record semantic checker changed')
    _checked_api();primary=None
    try:return _matches_record(raw,expected)
    except BaseException as error:
        primary=error;raise
    finally:
        try:
            if _checked_api is not _CHECK_ENTRY[0] or _checked_api.__code__ is not _CHECK_ENTRY[1]:
                raise ValueError('Original record semantic checker changed')
            _checked_api()
        except BaseException as changed:
            if primary is None:raise
            try:primary.record_semantic_implementation_error=changed
            except BaseException:pass  # The original control failure must not be replaced.


def functions():
    if _checked_api is not _CHECK_ENTRY[0] or _checked_api.__code__ is not _CHECK_ENTRY[1]:
        raise ValueError('Original record semantic checker changed')
    _checked_api()
    return matches_record


# Fixed implementation REFERENCES, not permission, data or filesystem caches.
_ABSENT=object()
_API_ENTRY=(_api,_api.__code__);_API_PIN=_API_ENTRY
_CHECK_ENTRY=(_checked_api,_checked_api.__code__)
_OWN_FUNCTIONS=tuple(function for function in (
    legacy_matches,_plain,_canonical_differs,_same_plain,_matches_record,_clone_plain,
    _map_state,_same_map,_function_state,_require_function,_api,_checked_api,matches_record,functions))
_CLASSES=(_Parser,_Unsupported,json.JSONEncoder,json.JSONDecoder,json.JSONDecodeError)
_CLASS_STATES=tuple((cls,tuple(vars(cls).items()),cls.__bases__) for cls in _CLASSES)
_EXTERNAL_FUNCTIONS=tuple(function for function in (
    _ascii_record_differs,_json,json.loads,json.dumps,json.encoder._make_iterencode,
    json.decoder.JSONObject,json.decoder.JSONArray)
    if type(function) is types.FunctionType)
_METHOD_FUNCTIONS=tuple(value for cls in _CLASSES for value in vars(cls).values()
    if type(value) is types.FunctionType)
_ALL_FUNCTIONS=_OWN_FUNCTIONS+_EXTERNAL_FUNCTIONS+_METHOD_FUNCTIONS


def _global_names(code):
    names=set(code.co_names)
    for value in code.co_consts:
        if type(value) is types.CodeType:names.update(_global_names(value))
    return names


_META_NAMES=frozenset({'_REGISTRY','_REGISTRY_PIN','_API_ENTRY','_API_PIN','_CHECK_ENTRY','_ABSENT'})
_DEPENDENCIES=tuple((function.__globals__,name,function.__globals__.get(name,_ABSENT))
    for function in _ALL_FUNCTIONS if function not in (_api,_checked_api)
    for name in sorted(_global_names(function.__code__)) if name not in _META_NAMES)
# co_names alone pins module REFERENCES, not attributes reached through them.
# In particular an empty JSON object never calls loads, but must still reject
# a changed decoder before accepting any record.
_REFERENCED_NAMES=set().union(*(_global_names(function.__code__) for function in _ALL_FUNCTIONS))
_DEPENDENCIES+=tuple((vars(module),name,vars(module).get(name,_ABSENT))
    for module in (json,json.encoder,json.decoder,math)
    for name in sorted(_REFERENCED_NAMES) if name not in _META_NAMES)
_DECODER=json._default_decoder
_REGISTRY=(tuple((function.__name__,function,_function_state(function)) for function in _OWN_FUNCTIONS),
    _CLASS_STATES,tuple(_function_state(function) for function in _ALL_FUNCTIONS),_DEPENDENCIES,
    (_DECODER,tuple(vars(_DECODER).items()),_DECODER.memo),_map_state(json.decoder._CONSTANTS))
_REGISTRY_PIN=_REGISTRY
