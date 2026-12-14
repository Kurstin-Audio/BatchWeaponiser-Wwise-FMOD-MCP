"""Complete callback-free mode owner memory, NEVER authority or SDK evidence."""
from batchweaponiser.fmod.fmod_member_binding_snapshot import _fields, _freeze, _function, _class_functions, memory_compare_functions
from batchweaponiser.fmod.fmod_new_playlist_mode_owner import NewPlaylistModeOwner
from batchweaponiser.fmod.fmod_new_playlist_mode_receiver import NewPlaylistModeReportReceiver
from batchweaponiser.fmod.fmod_new_playlist_mode_coordinator import NewPlaylistModeCoordinator


_REFERENCES=frozenset({'permission','metadata','transport','live_guard','birth','_birth',
    'container','_container','receiver','_receiver','coordinator','_coordinator',
    '_metadata_guard','journal','port','guard'})


def capture_mode_owner_memory(owner):
    """No guard/callback/file reads. Unknown data is never silently excluded."""
    fields=_fields(owner,NewPlaylistModeOwner)
    if fields.get('failed') is not False:raise ValueError('Unfailed original mode owner required')
    refs=[];data=[]
    for value,kind in ((owner,NewPlaylistModeOwner),(fields['receiver'],NewPlaylistModeReportReceiver),
            (fields['coordinator'],NewPlaylistModeCoordinator)):
        current=_fields(value,kind);refs.append(value);row=[]
        for name,item in sorted(current.items()):
            if name in _REFERENCES:part=_function(refs,item)
            elif name=='_original':
                if type(item) is not tuple:raise ValueError('Original mode component tuple required')
                part=tuple(_function(refs,entry) for entry in item)
            else:part=_freeze(item)
            row.append((name,part))
        data.append((_class_functions(refs,value,current),tuple(row)))
    return tuple(refs),tuple(data)


def _mode_reference_data(current,original):
    """Only the small reference-index/method tuples, never opaque equality."""
    kind=type(current)
    if kind is tuple:
        if type(original) is not tuple or len(current)!=len(original):
            raise ValueError('Original complete mode reference/method binding changed')
        for left,right in zip(current,original):_mode_reference_data(left,right)
    elif kind in (str,int):
        if type(original) is not kind or current!=original:
            raise ValueError('Original mode reference/method binding changed')
    else:raise ValueError('Unknown mode reference-index data refused')


def _mode_compare_api():
    for name,function,code in _MODE_COMPARE_IMPL:
        if (globals().get(name) is not function or function.__code__ is not code
                or function.__defaults__ is not None or function.__kwdefaults__ is not None
                or function.__closure__ is not None):
            raise ValueError('Original mode memory comparer implementation changed')
    function,code=_MODE_MEMORY_ENTRY
    if memory_compare_functions is not function or function.__code__ is not code:
        raise ValueError('Original mode literal memory comparison changed')
    for namespace,name,original,original_code in _MODE_TRANSITIVE:
        if namespace.get(name) is not original or original.__code__ is not original_code:
            raise ValueError('Original mode reference helper changed')
    return function()


def compare_mode_owner_memory(owner,original):
    """Full fresh private MEMORY comparison, not authority.

    The initial capture remains unchanged. No replacement observed
    snapshot, file/SDK read, guard, hash or permission result is produced.
    """
    entry,code=_MODE_COMPARE_ENTRY
    if _mode_compare_api is not entry or entry.__code__ is not code:
        raise ValueError('Original mode memory comparison entry changed')
    field_rows,_,compare=entry()
    if (type(original) is not tuple or len(original)!=2 or type(original[0]) is not tuple
            or type(original[1]) is not tuple or len(original[1])!=3):
        raise ValueError('Original complete three-object mode memory required')
    fields=_fields(owner,NewPlaylistModeOwner)
    if fields.get('failed') is not False:raise ValueError('Unfailed original mode owner required')
    refs=[]
    for index,(value,kind) in enumerate(((owner,NewPlaylistModeOwner),
            (fields['receiver'],NewPlaylistModeReportReceiver),(fields['coordinator'],NewPlaylistModeCoordinator))):
        current=_fields(value,kind);refs.append(value);node=original[1][index]
        if type(node) is not tuple or len(node)!=2:
            raise ValueError('Original complete mode component memory required')
        previous=field_rows(current,node[1])
        for name,item in sorted(current.items()):
            if name in _REFERENCES:_mode_reference_data(_function(refs,item),previous[name])
            elif name=='_original':
                if type(item) is not tuple:raise ValueError('Original mode component tuple required')
                _mode_reference_data(tuple(_function(refs,part) for part in item),previous[name])
            else:compare(item,previous[name])  # Every literal occurrence, no second tree.
        _mode_reference_data(_class_functions(refs,value,current),node[0])
    if len(refs)!=len(original[0]) or any(left is not right for left,right in zip(refs,original[0])):
        raise ValueError('Original complete mode opaque references changed')
    entry()  # Recheck fixed implementations after the complete comparison.
    # Deliberately None: no observed binding, successful guard or write grant.


_MODE_MEMORY_ENTRY=(memory_compare_functions,memory_compare_functions.__code__)
_MODE_COMPARE_IMPL=tuple((function.__name__,function,function.__code__) for function in
    (_mode_reference_data,_mode_compare_api,compare_mode_owner_memory,_fields,_function,_class_functions))
_MODE_COMPARE_ENTRY=(_mode_compare_api,_mode_compare_api.__code__)
_MODE_TRANSITIVE=tuple((function.__globals__,name,function.__globals__[name],function.__globals__[name].__code__)
    for function,name in ((_function,'_reference'),(_class_functions,'_function')))
