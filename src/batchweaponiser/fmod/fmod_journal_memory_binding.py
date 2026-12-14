"""Complete fresh journal MEMORY comparison, never receipt IO or authority.

The original lineage capture format stays unchanged. This entry compares all
live fields with that retained capture without allocating another frozen tree.
"""
from pathlib import Path
from types import FunctionType, CodeType

from batchweaponiser.fmod.fmod_new_playlist_mode_journal import NewPlaylistModeJournal
from batchweaponiser.fmod.fmod_member_binding_snapshot import _fields, _function, _class_functions, _freeze, memory_compare_functions
from batchweaponiser.fmod import fmod_canonical_journal_memory as canonical_memory

_CANONICAL_MEMORY_ENTRY=(canonical_memory.functions,canonical_memory.functions.__code__)


def capture_canonical_memory(value,refs):
    function,code=_CANONICAL_MEMORY_ENTRY
    if canonical_memory.functions is not function or function.__code__ is not code:
        raise ValueError('Original canonical memory entry changed')
    return function()(value,refs)


def capture_journal_memory(journal):
    """Original complete lineage format, shared by the fixed readonly window.

    No IO, permission or successful-validation cache. Keep every field and
    opaque reference from the original lineage capture, including backing state.
    """
    entry,code=_ENTRY
    if _api is not entry or entry.__code__ is not code:
        raise ValueError('Original journal memory capture entry changed')
    entry()
    fields=_fields(journal,NewPlaylistModeJournal);refs=[journal];data=[]
    for name,value in sorted(fields.items()):
        if name=='_canonical_store':
            part=capture_canonical_memory(value,refs)
        elif name in ('_original_digest_function','_original_json_function'):
            part=_function(refs,value)
        elif name=='_original_ascii_comparison':
            if (type(value) is not tuple or len(value)!=2
                    or type(value[0]) is not FunctionType or type(value[1]) is not CodeType):
                raise ValueError('Original journal ASCII function/code binding required')
            part=tuple(_function(refs,item) for item in value)
        elif name=='_original_namespace_entry':
            if type(value) is not tuple or len(value)!=2:
                raise ValueError('Original journal namespace function/code binding required')
            part=tuple(_function(refs,item) for item in value)
        elif name=='directory':
            if type(value) is not type(Path()):raise ValueError('Literal original journal directory required')
            part=('path',value.parts)
        else:
            part=_freeze(value)
        data.append((name,part))
    methods=_class_functions(refs,journal,fields)
    entry()
    return tuple(refs),(methods,tuple(data))


def _reference_data(current, original):
    kind=type(current)
    if kind is tuple:
        if type(original) is not tuple or len(current)!=len(original):
            raise ValueError('Original complete journal reference binding changed')
        for left,right in zip(current,original):_reference_data(left,right)
    elif kind is str or kind is int:
        if type(original) is not kind or current!=original:
            raise ValueError('Original complete journal reference binding changed')
    else:raise ValueError('Unknown journal reference-index data refused')


def _api():
    # _freeze has the original optional recursion stack. Do not relax the
    # no-default rule for every other implementation to admit this helper.
    binding=_FREEZE_ENTRY
    if (binding is not _FREEZE_ENTRY_IDENTITY[0] or _freeze is not binding[0]
            or _freeze.__code__ is not binding[1] or _freeze.__defaults__ is not binding[2]
            or _freeze.__kwdefaults__ is not None or _freeze.__closure__ is not None):
        raise ValueError('Original complete journal freeze implementation/defaults changed')
    for name,function,code in _IMPLEMENTATIONS:
        if (globals().get(name) is not function or function.__code__ is not code
                or function.__defaults__ is not None or function.__kwdefaults__ is not None
                or function.__closure__ is not None):
            raise ValueError('Original journal memory comparison implementation changed')
    memory_entry,code=_MEMORY_ENTRY
    if memory_compare_functions is not memory_entry or memory_entry.__code__ is not code:
        raise ValueError('Original journal literal memory comparison changed')
    for namespace,name,function,code in _TRANSITIVE:
        if namespace.get(name) is not function or function.__code__ is not code:
            raise ValueError('Original journal reference helper changed')
    return memory_entry()


def compare_journal_memory(journal, original):
    """No callbacks/files/guards; None is not a successful permission result."""
    entry,code=_ENTRY
    if _api is not entry or entry.__code__ is not code:
        raise ValueError('Original journal memory comparison entry changed')
    _,field_rows,compare=entry()
    fields=_fields(journal,NewPlaylistModeJournal)
    previous=field_rows(fields,original)
    refs=[journal]
    for name,value in sorted(fields.items()):
        if name=='_canonical_store':
            current=capture_canonical_memory(value,refs)
            if current!=previous[name]:raise ValueError('Original complete canonical journal memory changed')
        elif name in ('_original_digest_function','_original_json_function'):
            _reference_data(_function(refs,value),previous[name])
        elif name in ('_original_ascii_comparison','_original_namespace_entry'):
            if type(value) is not tuple or len(value)!=2:
                raise ValueError('Original journal function/code binding required')
            if name=='_original_ascii_comparison' and (
                    type(value[0]) is not FunctionType or type(value[1]) is not CodeType):
                raise ValueError('Original journal ASCII function/code binding required')
            _reference_data(tuple(_function(refs,item) for item in value),previous[name])
        elif name=='directory':
            if type(value) is not type(Path()):raise ValueError('Literal original journal directory required')
            _reference_data(('path',value.parts),previous[name])
        else:compare(value,previous[name])
    _reference_data(_class_functions(refs,journal,fields),original[1][0])
    if len(refs)!=len(original[0]) or any(left is not right for left,right in zip(refs,original[0])):
        raise ValueError('Original complete journal opaque references changed')
    entry()  # Changes during comparison cannot turn into a successful seal.


_MEMORY_ENTRY=(memory_compare_functions,memory_compare_functions.__code__)
_IMPLEMENTATIONS=tuple((function.__name__,function,function.__code__) for function in
    (_reference_data,_api,compare_journal_memory,capture_canonical_memory,capture_journal_memory,
     _fields,_function,_class_functions))
_FREEZE_ENTRY=(_freeze,_freeze.__code__,_freeze.__defaults__)
_FREEZE_ENTRY_IDENTITY=(_FREEZE_ENTRY,)
_ENTRY=(_api,_api.__code__)
_TRANSITIVE=tuple((function.__globals__,name,function.__globals__[name],function.__globals__[name].__code__)
    for function,name in ((_function,'_reference'),(_class_functions,'_function')))
