"""Private completed records DATA with original pair binding; not authority.

The original semantic proof and disk-receipt loops are not replaced here.
Only an explicit completed handoff constructor publishes this representation.
"""
import inspect
from batchweaponiser.fmod import fmod_published_json_evidence as data
from batchweaponiser.fmod import fmod_compact_literal_binding as literal
from batchweaponiser.fmod.fmod_member_binding_snapshot import _fields,_validate_literal


class CompletedWeightRecords:
    __slots__=('_owner','_handoff','_permission','_journal','_completion','_binding','_data','_root')
    def __new__(cls):raise TypeError('Only the fixed completed weight publisher creates records')
    def __setattr__(self,name,value):raise TypeError('Completed weight records are immutable')
    def __bool__(self):raise TypeError('Completed weight records are not permission')


def _context(handoff):
    from batchweaponiser.fmod.fmod_new_playlist_weight_handoff import NewPlaylistWeightHandoff
    from batchweaponiser.fmod.fmod_new_playlist_weight_coordinator import NewPlaylistWeightCoordinator
    from batchweaponiser.fmod.fmod_new_playlist_mode_permission import NewPlaylistModePermissionGuard
    from batchweaponiser.fmod.fmod_new_playlist_mode_journal import NewPlaylistModeJournal
    held=_fields(handoff,NewPlaylistWeightHandoff);owner=held['_owner'];current=_fields(owner,NewPlaylistWeightCoordinator)
    permission=current.get('permission');journal=current.get('journal');original=current.get('_original')
    if type(permission) is not NewPlaylistModePermissionGuard or type(journal) is not NewPlaylistModeJournal:
        raise ValueError('Exact original weight permission/journal required')
    authority=_fields(permission,NewPlaylistModePermissionGuard);storage=_fields(journal,NewPlaylistModeJournal)
    if (held.get('failed') is not False or current.get('failed') is not False or current.get('attempted') is not True
            or type(current.get('_completion')) is not str or type(current.get('_records_binding')) is not str
            or type(held.get('_completion')) is not str or held['_completion']!=current['_completion']
            or authority.get('failed') is not False or storage.get('failed') is not False or authority.get('journal') is not journal
            or held.get('_permission') is not permission or held.get('_journal') is not journal
            or current.get('_handoff') is not None and current['_handoff'] is not handoff
            or type(original) is not tuple or len(original)!=6
            or any(original[index] is not current.get(name) for index,name in
                ((0,'permission'),(1,'member'),(2,'port'),(4,'live_guard'),(5,'journal')))
            or type(original[3]) is not str or type(current.get('operation_id')) is not str
            or original[3]!=current['operation_id']):
        raise ValueError('Original completed weight pair/context required')
    return held,current,owner


def _data_api():
    if type(_DATA_ENTRY) is not tuple or len(_DATA_ENTRY)!=2:raise ValueError('Original publication data API changed')
    function,code=_DATA_ENTRY
    if data.functions is not function or function.__code__ is not code:raise ValueError('Original publication data API changed')
    return function()


def _compare_api():
    if type(_COMPARE_ENTRY) is not tuple or len(_COMPARE_ENTRY)!=2:raise ValueError('Original typed comparison API changed')
    function,code=_COMPARE_ENTRY
    if literal.functions is not function or function.__code__ is not code:raise ValueError('Original typed comparison API changed')
    return function()


def _rows(value):
    if type(value) is not list:raise ValueError('Complete original weight record list required')
    for row in value:
        if (type(row) is not tuple or len(row)!=3 or type(row[0]) is not str
                or type(row[1]) is not dict or type(row[2]) is not dict):
            raise ValueError('Complete typed weight stage/receipt/value required')
    return value


def _packet(handoff):
    held,current,owner=_context(handoff);value=current.get('_records')
    if type(value) is not _CLASS or held.get('_records') is not value:
        raise ValueError('Both sides must hold the same published weight records')
    values=tuple(object.__getattribute__(value,name) for name in _CLASS.__slots__)
    parent,issued,permission,journal,completion,binding,stored,root=values
    if (parent is not owner or issued is not handoff or permission is not current['permission']
            or journal is not current['journal'] or type(completion) is not str or completion!=current['_completion']
            or type(binding) is not str or binding!=current['_records_binding']
            or _data_api()[1](stored) is not root or root[1]!=binding):
        raise ValueError('Original published weight completion/data binding changed')
    return value,stored,root


def publish(handoff):
    if type(_ENTRY) is not tuple or len(_ENTRY)!=2:raise ValueError('Fixed completed weight API required')
    entry,code=_ENTRY
    if functions is not entry or entry.__code__ is not code:raise ValueError('Fixed completed weight API changed')
    entry();held,current,owner=_context(handoff)
    if current.get('_handoff') is not None:raise ValueError('Cannot republish an issued weight handoff')
    original=current.get('_records');_rows(original)
    if held.get('_records') is not None:raise ValueError('Unissued publication placeholder required')
    before=(original,current.get('report'),current['_completion'],current['_records_binding'])
    api=_data_api();stored=api[0](original);root=api[1](stored);replayed=_rows(api[2](stored))
    report=api[0](before[1]);report_root=api[1](report);report_view=api[2](report)
    capture,compare=_compare_api()
    expected=capture(replayed);compare(original,expected);del expected
    expected=capture(report_view);compare(before[1],expected);del expected
    entries=current.get('entries');weights=current.get('weights')
    if (root[1]!=before[3] or type(report_view) is not dict or report_view.get('ok') is not True
            or report_root[1]!=before[2] or report_view.get('phase')!='completed_held'
            or type(entries) is not list or not entries or len(entries)>500
            or type(weights) is not list or len(weights)!=len(entries)
            or sum(stage=='playlist_weight_observed' for stage,_,_ in replayed)!=4*len(entries)
            or sum(stage=='playlist_weight_held' for stage,_,_ in replayed)!=1
            or not replayed or replayed[-1][0]!='playlist_weight_held'):
        raise ValueError('Published records/report differ from original typed completion')
    headers=object.__getattribute__(current['journal'],'__dict__').get('receipts')
    _validate_literal(headers)
    if type(headers) is not list or any(receipt not in headers for _,receipt,_ in replayed):
        raise ValueError('Published weight receipts are not original journal members')
    after_held,after_current,after_owner=_context(handoff)
    if (after_held is not held or after_current is not current or after_owner is not owner
            or current['_records'] is not original or current['report'] is not before[1]
            or current['_completion']!=before[2] or current['_records_binding']!=before[3]):
        raise ValueError('Weight context changed during publication')
    value=object.__new__(_CLASS)
    for name,item in zip(_CLASS.__slots__,(owner,handoff,current['permission'],current['journal'],before[2],before[3],stored,root)):
        object.__setattr__(value,name,item)
    entry()  # All fallible preparation/verification is before either field changes.
    current['_records']=value;held['_records']=value
    return value


def memory(handoff):
    if type(_ENTRY) is not tuple or len(_ENTRY)!=2:raise ValueError('Fixed completed weight API required')
    entry,code=_ENTRY
    if functions is not entry or entry.__code__ is not code:raise ValueError('Fixed completed weight API changed')
    entry()
    from batchweaponiser.fmod.fmod_new_playlist_weight_coordinator import NewPlaylistWeightCoordinator
    if type(handoff) is NewPlaylistWeightCoordinator:
        owner=handoff;current=_fields(owner,NewPlaylistWeightCoordinator);value=current.get('_records')
        if type(value) is not _CLASS or object.__getattribute__(value,'_owner') is not owner:
            raise ValueError('Published records belong to another weight owner')
        handoff=object.__getattribute__(value,'_handoff')
    value,stored,root=_packet(handoff);entry();return value,stored,root


def canonical(handoff):
    if type(_ENTRY) is not tuple or len(_ENTRY)!=2:raise ValueError('Fixed completed weight API required')
    entry,code=_ENTRY
    if functions is not entry or entry.__code__ is not code:raise ValueError('Fixed completed weight API changed')
    entry();_,_,root=_packet(handoff);entry();return root[1]


def view(handoff):
    if type(_ENTRY) is not tuple or len(_ENTRY)!=2:raise ValueError('Fixed completed weight API required')
    entry,code=_ENTRY
    if functions is not entry or entry.__code__ is not code:raise ValueError('Fixed completed weight API changed')
    entry();before=_packet(handoff);result=_rows(_data_api()[2](before[1]));after=_packet(handoff)
    if any(left is not right for left,right in zip(before,after)):
        raise ValueError('Published weight pair changed during replay')
    entry();return result


def functions():
    if CompletedWeightRecords is not _CLASS or _CLASS.__bases__ is not _BASES:
        raise ValueError('Original completed weight storage type changed')
    namespace=vars(_CLASS)
    if len(namespace)!=len(_NAMESPACE) or any(namespace.get(name) is not item for name,item in _NAMESPACE):
        raise ValueError('Original completed weight storage protocol changed')
    for name,function,code in _ORIGINAL:
        if (globals().get(name) is not function or function.__code__ is not code
                or function.__defaults__ is not None or function.__kwdefaults__ is not None
                or function.__closure__ is not None or type(function.__dict__) is not dict or function.__dict__
                or type(function.__annotations__) is not dict or function.__annotations__):
            raise ValueError('Original completed weight implementation changed')
    for descriptor,function,code in _METHODS:
        if (function.__code__ is not code or function.__defaults__ is not None or function.__kwdefaults__ is not None
                or function.__closure__ is not None or type(function.__dict__) is not dict or function.__dict__
                or type(function.__annotations__) is not dict or function.__annotations__):
            raise ValueError('Original completed weight class method changed')
    for name,function,code,defaults,keywords in _LITERAL:
        if (globals().get(name) is not function or function.__code__ is not code
                or function.__defaults__ is not defaults or function.__kwdefaults__ is not keywords
                or function.__globals__.get(name) is not function):
            raise ValueError('Original completed weight literal implementation changed')
    _data_api();_compare_api()
    return publish,memory,canonical,view


_CLASS=CompletedWeightRecords
_BASES=_CLASS.__bases__
_NAMESPACE=tuple(vars(_CLASS).items())
_DATA_ENTRY=data.functions,data.functions.__code__
_COMPARE_ENTRY=literal.functions,literal.functions.__code__
_ORIGINAL=tuple((fn.__name__,fn,fn.__code__) for fn in (_context,_data_api,_compare_api,_rows,_packet,publish,memory,canonical,view,functions))
_METHODS=tuple((descriptor,fn,fn.__code__) for _,descriptor in _NAMESPACE
    for fn in (descriptor.__func__ if isinstance(descriptor,(staticmethod,classmethod)) else descriptor,)
    if inspect.isfunction(fn))
_LITERAL=tuple((fn.__name__,fn,fn.__code__,fn.__defaults__,fn.__kwdefaults__) for fn in (_fields,_validate_literal))
_ENTRY=functions,functions.__code__
