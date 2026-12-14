"""Complete callback-free private weight memory, NEVER permission or proof."""
from batchweaponiser.fmod.fmod_member_binding_snapshot import _fields,_freeze,_function,_class_functions,_methods,memory_compare_functions
from batchweaponiser.fmod.fmod_new_playlist_weight_coordinator import NewPlaylistWeightCoordinator
from batchweaponiser.fmod.fmod_new_playlist_weight_metadata_io import NewPlaylistWeightMetadataTracker
from batchweaponiser.fmod.fmod_new_playlist_sound_metadata_io import NewPlaylistSoundMetadataTracker
from batchweaponiser.fmod import fmod_compact_literal_binding as compact
from batchweaponiser.fmod import fmod_completed_weight_records as published

_PUBLISHED_ENTRY=published.functions,published.functions.__code__
_PUBLISHED_CLASS=published.CompletedWeightRecords


_COMPARE_ENTRY=(memory_compare_functions,memory_compare_functions.__code__)
_COMPACT_ENTRY=(compact.functions,compact.functions.__code__)
_COMPACT_FORMAT='compact_weight_memory_v2'


def _compact_api():
    function,code=_COMPACT_ENTRY
    if (compact.functions is not function or function.__code__ is not code
            or type(_COMPACT_FORMAT) is not str or _COMPACT_FORMAT!='compact_weight_memory_v2'):
        raise ValueError('Original compact weight memory entry changed')
    for name,original,original_code in _COMPACT_HELPERS:
        if (globals()[name] is not original or original.__code__ is not original_code
                or original.__defaults__ is not None or original.__kwdefaults__ is not None
                or original.__closure__ is not None or type(original.__dict__) is not dict or original.__dict__
                or type(original.__annotations__) is not dict or original.__annotations__):
            raise ValueError('Original compact weight memory helper changed')
    return function()


def _compact_compare(value,frozen):
    if type(_COMPACT_API_ENTRY) is not tuple or len(_COMPACT_API_ENTRY)!=2:
        raise ValueError('Original compact weight memory dispatch changed')
    entry,code=_COMPACT_API_ENTRY
    if _compact_api is not entry or entry.__code__ is not code:
        raise ValueError('Original compact weight memory dispatch changed')
    entry()[1](value,frozen)
    return frozen  # Full fresh compare, no discarded second frozen tree.


def _compact_expected(expected):
    if (type(expected) is not tuple or len(expected)!=2 or type(expected[0]) is not tuple
            or type(expected[1]) is not tuple or len(expected[1])!=2
            or type(expected[1][0]) is not str or expected[1][0]!=_COMPACT_FORMAT):
        raise ValueError('Exact compact weight memory format required')
    data=expected[1][1]
    if type(data) is not tuple or len(data)!=2:
        raise ValueError('Complete compact weight memory root required')
    _compact_frozen(data[0])
    return expected[0],expected[1][1]


def _compact_frozen(value):
    if value is None or type(value) in (str,bytes,bool,int):return
    if type(value) is not tuple:raise ValueError('Immutable compact weight memory required')
    for item in value:_compact_frozen(item)


def _compact_rows(fields,rows):
    if type(rows) is not tuple or len(rows)!=len(fields):
        raise ValueError('Complete compact weight memory field set required')
    result={}
    for name,row in zip(sorted(fields),rows):
        if type(row) is not tuple or len(row)!=2 or type(row[0]) is not str or row[0]!=name:
            raise ValueError('Complete compact weight memory field required')
        _compact_frozen(row[1]);result[name]=row[1]
    return result


_COMPACT_HELPERS=tuple((function.__name__,function,function.__code__) for function in
    (_compact_api,_compact_compare,_compact_expected,_compact_frozen,_compact_rows))
_COMPACT_API_ENTRY=_compact_api,_compact_api.__code__


def _tracker(refs,value,kind,*,_expected=None,_compact_literals=False):
    if type(_compact_literals) is not bool:raise ValueError('Exact private weight memory selection required')
    if _compact_literals:
        if type(_COMPACT_API_ENTRY) is not tuple or len(_COMPACT_API_ENTRY)!=2:
            raise ValueError('Original compact weight memory dispatch changed')
        entry,entry_code=_COMPACT_API_ENTRY
        if _compact_api is not entry or entry.__code__ is not entry_code:
            raise ValueError('Original compact weight memory dispatch changed')
        capture=entry()[0]
    else:capture=_freeze
    if value is None:return ('none',)
    fields=_fields(value,kind)
    if fields.get('failed') is not False:raise ValueError('Unfailed original weight Metadata required')
    if _expected is not None:
        if type(_expected) is not tuple or len(_expected)!=2:
            raise ValueError('Original complete weight Metadata binding required')
        function,code=_COMPARE_ENTRY
        if memory_compare_functions is not function or function.__code__ is not code:
            raise ValueError('Original weight Metadata comparison changed')
        rows,_,compare=function()
        expected=(_compact_rows(fields,_expected[1]) if _compact_literals else rows(fields,_expected[1]))
        if _compact_literals:compare=_compact_compare
    refs.append(value);row=[]
    for name,item in sorted(fields.items()):
        part=(_function(refs,item) if name in ('journal','guard') else
              capture(item) if _expected is None else compare(item,expected[name]))
        row.append((name,part))
    methods=_class_functions(refs,value,fields)
    if _expected is not None:
        if memory_compare_functions is not function or function.__code__ is not code:
            raise ValueError('Original weight Metadata comparison changed')
        function()
    if _compact_literals:entry()
    return methods,tuple(row)


_TRACKER_IMPL=(_tracker,_tracker.__code__)


def capture_weight_owner_memory(owner,*,_expected=None,_compact_literals=False):
    """Every literal field, tracker byte and original method identity; no IO."""
    if type(_compact_literals) is not bool:raise ValueError('Exact private weight memory selection required')
    if _compact_literals:
        if type(_COMPACT_API_ENTRY) is not tuple or len(_COMPACT_API_ENTRY)!=2:
            raise ValueError('Original compact weight memory dispatch changed')
        entry,entry_code=_COMPACT_API_ENTRY
        if _compact_api is not entry or entry.__code__ is not entry_code:
            raise ValueError('Original compact weight memory dispatch changed')
        capture=entry()[0]
    else:capture=_freeze
    if _compact_literals and _expected is not None:_expected=_compact_expected(_expected)
    fields=_fields(owner,NewPlaylistWeightCoordinator)
    tracker,code=_TRACKER_IMPL
    if _tracker is not tracker or tracker.__code__ is not code:
        raise ValueError('Original weight tracker binding implementation changed')
    if fields.get('failed') is not False or '_guard_active' in fields and fields['_guard_active'] is not False:
        raise ValueError('Unfailed idle original weight owner required')
    if _expected is not None:
        function,code=_COMPARE_ENTRY
        if memory_compare_functions is not function or function.__code__ is not code:
            raise ValueError('Original weight memory comparison changed')
        _,rows,compare=function()
        expected=(_compact_rows(fields,_expected[1][1]) if _compact_literals else rows(fields,_expected))
        if _compact_literals:compare=_compact_compare
    refs=[owner];data=[]
    for name,item in sorted(fields.items()):
        if name in ('permission','member','port','live_guard','journal','_metadata_guard','_handoff'):
            part=_function(refs,item)
        elif name in ('metadata','_metadata'):
            part=_tracker(refs,item,NewPlaylistWeightMetadataTracker,
                _expected=None if _expected is None else expected[name],_compact_literals=_compact_literals)
        elif name=='_prior_metadata' and item is not None:
            if type(item) is not tuple or len(item)!=4:raise ValueError('Original prior Metadata tuple required')
            old=None if _expected is None else expected[name]
            if old is not None and (type(old) is not tuple or len(old)!=2):
                raise ValueError('Original complete prior weight Metadata binding required')
            part=(_tracker(refs,item[0],NewPlaylistSoundMetadataTracker,_expected=None if old is None else old[0],
                           _compact_literals=_compact_literals),
                  capture(item[1:]) if old is None else compare(item[1:],old[1]))
        elif name=='_methods':part=_methods(refs,fields['port'],item)
        elif name=='_records' and type(item) is _PUBLISHED_CLASS:
            if type(_PUBLISHED_ENTRY) is not tuple or len(_PUBLISHED_ENTRY)!=2:
                raise ValueError('Original completed weight records API changed')
            published_entry,published_code=_PUBLISHED_ENTRY
            if published.functions is not published_entry or published_entry.__code__ is not published_code:
                raise ValueError('Original completed weight records API changed')
            packet,stored,root=published_entry()[1](owner)
            part=('published_weight_records',_function(refs,packet),_function(refs,stored),capture(root))
        elif name=='_original':
            if type(item) is not tuple or len(item)!=6:raise ValueError('Original weight component tuple required')
            old=None if _expected is None else expected[name]
            if old is not None and (type(old) is not tuple or len(old)!=6):
                raise ValueError('Original complete weight component binding required')
            part=tuple((capture(value) if old is None else compare(value,old[index])) if index==3
                else _function(refs,value) for index,value in enumerate(item))
        else:part=capture(item) if _expected is None else compare(item,expected[name])
        data.append((name,part))
    methods=_class_functions(refs,owner,fields)
    if _expected is not None:
        if memory_compare_functions is not function or function.__code__ is not code:
            raise ValueError('Original weight memory comparison changed')
        function()
    result=methods,tuple(data)
    if _compact_literals:
        entry();result=_COMPACT_FORMAT,result
    return tuple(refs),result
