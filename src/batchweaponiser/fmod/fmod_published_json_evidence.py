"""Private immutable JSON DATA, never provenance/permission or guard success.

Not connected to an owner or default route. A future consumer must separately
bind its original owner/journal/completion and keep every semantic/disk check.
Only publication traverses mutable input; no mutable input is retained. This
is not a sandbox against arbitrary Python changes to the interpreter/stdlib.
"""
import inspect
import json
import math
from batchweaponiser.fmod import fmod_closed_json_decoder as closed_json

FORMAT=1
_CLOSED_ENTRY=closed_json.functions,closed_json.functions.__code__


def _decode_plain(text):
    if type(_CLOSED_ENTRY) is not tuple or len(_CLOSED_ENTRY)!=2:raise ValueError('Fixed JSON construction API required')
    function,code=_CLOSED_ENTRY
    if closed_json.functions is not function or function.__code__ is not code:
        raise ValueError('Fixed JSON construction API changed')
    decoder=function()
    if decoder is None:
        value=json.loads(text);_plain(value,set());return value
    # Selected native failures never retry the legacy path. The closed C
    # constructor validates every float and cannot construct a custom type or
    # cycle; original tuple-path restoration and root/code exit seals remain.
    return decoder(text)


class PublishedJsonEvidence:
    __slots__=('_root','_original_root')

    def __new__(cls):raise TypeError('Only the fixed JSON evidence publisher creates data')
    def __setattr__(self,name,value):raise TypeError('Published JSON evidence is immutable')
    def __bool__(self):raise TypeError('Published JSON evidence is not permission')
    def __init_subclass__(cls,**kwargs):raise TypeError('Published JSON evidence cannot be subclassed')


def _clone(value,path,tuples,stack):
    kind=type(value)
    if value is None or kind is str or kind is bool or kind is int:return value
    if kind is float:
        if not math.isfinite(value):raise ValueError('Finite complete JSON evidence required')
        return value
    if kind is not dict and kind is not list and kind is not tuple:
        raise ValueError('Exact JSON evidence types required without hooks')
    if id(value) in stack:raise ValueError('Cyclic JSON evidence refused')
    stack.add(id(value))
    try:
        if kind is dict:
            if any(type(key) is not str for key in value):raise ValueError('Exact JSON evidence keys required')
            return {key:_clone(value[key],path+(key,),tuples,stack) for key in sorted(value)}
        if kind is tuple:tuples.append(path)
        return [_clone(child,path+(index,),tuples,stack) for index,child in enumerate(value)]
    finally:stack.remove(id(value))


def _plain(value,stack):
    kind=type(value)
    if value is None or kind is str or kind is bool or kind is int:return
    if kind is float:
        if not math.isfinite(value):raise ValueError('Finite decoded JSON evidence required')
        return
    if kind is not dict and kind is not list:raise ValueError('Plain decoded JSON evidence required')
    if id(value) in stack:raise ValueError('Cyclic decoded JSON evidence refused')
    stack.add(id(value))
    try:
        if kind is dict:
            if any(type(key) is not str for key in value):raise ValueError('Plain decoded JSON keys required')
            for key in sorted(value):_plain(value[key],stack)
        else:
            for child in value:_plain(child,stack)
    finally:stack.remove(id(value))


def _root_data(root):
    if (type(root) is not tuple or len(root)!=3 or type(root[0]) is not int or root[0]!=1
            or type(root[1]) is not str or type(root[2]) is not tuple):
        raise ValueError('Complete immutable published JSON root required')
    seen=set()
    for path in root[2]:
        if type(path) is not tuple or any(type(part) not in (str,int) or type(part) is int and part<0 for part in path):
            raise ValueError('Exact immutable published tuple paths required')
        if path in seen:raise ValueError('Duplicate published tuple path')
        seen.add(path)
    return root


def _root(value,original):
    if type(value) is not _CLASS:raise ValueError('Exact published JSON data required')
    try:
        root=object.__getattribute__(value,'_root');prior=object.__getattribute__(value,'_original_root')
    except AttributeError as error:raise ValueError('Published JSON storage is incomplete') from error
    prior=_root_data(prior)
    if not original and root is not prior:raise ValueError('Published JSON root changed')
    return prior


def _restore(value,paths):
    for path in reversed(paths):
        if not path:
            if type(value) is not list:raise ValueError('Published tuple root must be an array')
            value=tuple(value);continue
        parent=value
        for part in path[:-1]:
            if type(parent) is dict and type(part) is str and part in parent:parent=parent[part]
            elif type(parent) is list and type(part) is int and 0<=part<len(parent):parent=parent[part]
            else:raise ValueError('Published tuple path escaped evidence')
        key=path[-1]
        if type(parent) is dict and type(key) is str and key in parent:pass
        elif type(parent) is list and type(key) is int and 0<=key<len(parent):pass
        else:raise ValueError('Unknown published tuple target')
        if type(parent[key]) is not list:raise ValueError('Published tuple target must be an array')
        parent[key]=tuple(parent[key])
    return value


def seal(value):
    if type(_ENTRY) is not tuple or len(_ENTRY)!=2:raise ValueError('Fixed publication API required')
    entry,code=_ENTRY
    if functions is not entry or entry.__code__ is not code:raise ValueError('Fixed publication API changed')
    entry();paths=[];plain=_clone(value,(),paths,set())
    text=json.dumps(plain,ensure_ascii=True,sort_keys=True,separators=(',',':'),allow_nan=False)
    root=(FORMAT,text,tuple(paths));_root_data(root)
    result=object.__new__(_CLASS)
    object.__setattr__(result,'_root',root);object.__setattr__(result,'_original_root',root)
    entry();return result


def snapshot(value):
    if type(_ENTRY) is not tuple or len(_ENTRY)!=2:raise ValueError('Fixed publication API required')
    entry,code=_ENTRY
    if functions is not entry or entry.__code__ is not code:raise ValueError('Fixed publication API changed')
    entry();root=_root(value,False);entry();return root


def replay(value):
    if type(_ENTRY) is not tuple or len(_ENTRY)!=2:raise ValueError('Fixed publication API required')
    entry,code=_ENTRY
    if functions is not entry or entry.__code__ is not code:raise ValueError('Fixed publication API changed')
    entry();root=_root(value,False);plain=_decode_plain(root[1])
    result=_restore(plain,root[2])
    if _root(value,False) is not root:raise ValueError('Published JSON changed during replay')
    entry();return result


def diagnostic(value):
    if type(_ENTRY) is not tuple or len(_ENTRY)!=2:raise ValueError('Fixed publication API required')
    entry,code=_ENTRY
    if functions is not entry or entry.__code__ is not code:raise ValueError('Fixed publication API changed')
    entry();root=_root(value,True);current=object.__getattribute__(value,'_root')
    result=dict(format=root[0],canonical_json=root[1],tuple_paths=root[2],complete=True,
        current_root_matches_original=current is root,provenance_verified=False,
        authoring_authorized=False,native_qualified=False,release_authorized=False)
    entry();return result


def functions():
    if PublishedJsonEvidence is not _CLASS or type(FORMAT) is not int or FORMAT!=1 or math.isfinite is not _FINITE:
        raise ValueError('Fixed publication class/format changed')
    namespace=vars(_CLASS)
    if (_CLASS.__bases__ is not _BASES or len(namespace)!=len(_NAMESPACE)
            or any(namespace.get(name) is not item for name,item in _NAMESPACE)):
        raise ValueError('Fixed publication storage protocol changed')
    for name,function,code,defaults in _ORIGINAL:
        if (globals().get(name) is not function or function.__code__ is not code
                or function.__defaults__ is not defaults or function.__kwdefaults__ is not None
                or function.__closure__ is not None or type(function.__dict__) is not dict or function.__dict__
                or type(function.__annotations__) is not dict or function.__annotations__):
            raise ValueError('Fixed publication implementation changed')
    for name,function,code,defaults,keywords in _CODECS:
        current=getattr(json,name,None)
        if current is not function or function.__code__ is not code or function.__defaults__ is not defaults:
            raise ValueError('Fixed publication codec changed')
        actual=function.__kwdefaults__
        if keywords is None:
            if actual is not None:raise ValueError('Fixed publication codec defaults changed')
        elif (type(actual) is not dict or any(type(key) is not str for key in actual)
                or tuple(sorted(actual))!=tuple(key for key,_ in keywords)
                or any(actual[key] is not item for key,item in keywords)):
            raise ValueError('Fixed publication codec defaults changed')
    for descriptor,function,code,defaults,keywords in _METHODS:
        if (function.__code__ is not code or function.__defaults__ is not defaults
                or function.__kwdefaults__ is not keywords or function.__closure__ is not None
                or type(function.__dict__) is not dict or function.__dict__
                or type(function.__annotations__) is not dict or function.__annotations__):
            raise ValueError('Fixed publication class method changed')
    return seal,snapshot,replay,diagnostic


_CLASS=PublishedJsonEvidence
_BASES=_CLASS.__bases__
_NAMESPACE=tuple(vars(_CLASS).items())
_FINITE=math.isfinite
_ORIGINAL=tuple((fn.__name__,fn,fn.__code__,fn.__defaults__) for fn in
    (_decode_plain,_clone,_plain,_root_data,_root,_restore,seal,snapshot,replay,diagnostic,functions))
_CODECS=tuple((name,fn,fn.__code__,fn.__defaults__,None if fn.__kwdefaults__ is None
    else tuple(sorted(fn.__kwdefaults__.items()))) for name in ('dumps','loads') for fn in (getattr(json,name),))
_METHODS=tuple((descriptor,fn,fn.__code__,fn.__defaults__,fn.__kwdefaults__)
    for _,descriptor in _NAMESPACE
    for fn in (descriptor.__func__ if isinstance(descriptor,(staticmethod,classmethod)) else descriptor,)
    if inspect.isfunction(fn))
_ENTRY=functions,functions.__code__
