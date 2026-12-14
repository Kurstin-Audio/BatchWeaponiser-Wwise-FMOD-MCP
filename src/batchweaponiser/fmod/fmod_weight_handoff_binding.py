"""Complete issued-weight MEMORY bindings, never file/permission evidence."""
from batchweaponiser.fmod.fmod_member_binding_snapshot import _fields,_freeze,_function,_class_functions,_validate_literal,memory_compare_functions
from batchweaponiser.fmod.fmod_weight_owner_binding import _tracker
from batchweaponiser.fmod.fmod_new_playlist_weight_coordinator import NewPlaylistWeightCoordinator
from batchweaponiser.fmod.fmod_new_playlist_weight_handoff import NewPlaylistWeightHandoff
from batchweaponiser.fmod.fmod_new_playlist_mode_metadata_io import NewPlaylistModeMetadataTracker
from batchweaponiser.fmod.fmod_scalars import _json
from batchweaponiser.fmod import fmod_completed_weight_records as published

_PUBLISHED_ENTRY=published.functions,published.functions.__code__
_PUBLISHED_CLASS=published.CompletedWeightRecords

_TRACKER_IMPL=(_tracker,_tracker.__code__)
_COMPARE_ENTRY=(memory_compare_functions,memory_compare_functions.__code__)


def capture_weight_handoff_memory(handoff,*,_expected=None):
    """Issued identity and every literal/opaque field; no guard or lookup."""
    fields=_fields(handoff,NewPlaylistWeightHandoff)
    owner=fields['_owner'];current=_fields(owner,NewPlaylistWeightCoordinator)
    selected=type(fields['_records']) is _PUBLISHED_CLASS or type(current['_records']) is _PUBLISHED_CLASS
    api=None;packet=None
    if selected:
        if type(_PUBLISHED_ENTRY) is not tuple or len(_PUBLISHED_ENTRY)!=2:
            raise ValueError('Original completed weight records API changed')
        entry,entry_code=_PUBLISHED_ENTRY
        if published.functions is not entry or entry.__code__ is not entry_code:
            raise ValueError('Original completed weight records API changed')
        api=entry();packet=api[1](handoff)
    for name in ('_records','_owned','_entries','_weights','_completion'):
        if name!='_records' or not selected:_validate_literal(fields[name])
    for name in ('report','_records','_records_binding','owned','entries','weights','_completion'):
        if name!='_records' or not selected:_validate_literal(current[name])
    if (fields.get('failed') is not False or current.get('failed') is not False
            or current.get('_handoff') is not handoff or current.get('attempted') is not True
            or current.get('_completion') is None or fields.get('_completion')!=current['_completion']
            or fields.get('_permission') is not current.get('permission')
            or fields.get('_journal') is not current.get('journal')):
        raise ValueError('Original issued completed weight handoff required')
    tracker,code=_TRACKER_IMPL
    if _tracker is not tracker or tracker.__code__ is not code:
        raise ValueError('Original weight handoff tracker binding changed')
    if (_json(current['report'])!=current['_completion'] or current['report'].get('ok') is not True
            or (api[2](handoff) if selected else _json(current['_records']))!=current['_records_binding']
            or (api[2](handoff) if selected else _json(fields['_records']))!=current['_records_binding']
            or any(_json(fields[left])!=_json(current[right]) for left,right in
                (('_owned','owned'),('_entries','entries'),('_weights','weights')))):
        raise ValueError('Original complete weight handoff memory changed')
    if _expected is not None:
        function,code=_COMPARE_ENTRY
        if memory_compare_functions is not function or function.__code__ is not code:
            raise ValueError('Original weight handoff comparison changed')
        _,rows,compare=function();expected=rows(fields,_expected)
    refs=[handoff,owner];data=[]
    for name,item in sorted(fields.items()):
        if name in ('_owner','_permission','_journal','_claimant'):part=_function(refs,item)
        elif name=='_mode_metadata':part=_tracker(refs,item,NewPlaylistModeMetadataTracker,
            _expected=None if _expected is None else expected[name])
        elif name=='_records' and selected:
            record,stored,root=packet
            part=('published_weight_records',_function(refs,record),_function(refs,stored),_freeze(root))
        else:part=_freeze(item) if _expected is None else compare(item,expected[name])
        data.append((name,part))
    methods=_class_functions(refs,handoff,fields)
    if _expected is not None:
        if memory_compare_functions is not function or function.__code__ is not code:
            raise ValueError('Original weight handoff comparison changed')
        function()
    return tuple(refs),(methods,tuple(data))
