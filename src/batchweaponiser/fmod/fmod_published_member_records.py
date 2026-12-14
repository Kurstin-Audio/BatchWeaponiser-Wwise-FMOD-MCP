"""Explicit completed Member DATA candidate, never authority/receipt proof.

Old mutable and handoff-only formats stay unchanged. No default route selects
this module. Consumers must keep ALL original live
permission, stage semantics, Metadata and independent physical receipt checks.
"""
import inspect
from batchweaponiser.fmod import fmod_published_json_evidence as data
from batchweaponiser.fmod import fmod_compact_literal_binding as literal
from batchweaponiser.fmod import fmod_indexed_json_rows as indexed
from batchweaponiser.fmod.fmod_completed_member_records import _fields
from batchweaponiser.fmod.fmod_scalars import _json


class PublishedMemberRecords:
    __slots__=('_owner','_handoff','_permission','_journal','_completion','_binding',
        '_operation_id','_sound_id','_data','_root','_original_data','_original_root','_report_binding')
    def __new__(cls):raise TypeError('Only the fixed completed member publisher creates data')
    def __setattr__(self,name,value):raise TypeError('Published member records are immutable')
    def __bool__(self):raise TypeError('Published member data is not permission')
    def __init_subclass__(cls,**kwargs):raise TypeError('Published member data cannot be subclassed')


def _data_api():
    function,code=_DATA_ENTRY
    if data.functions is not function or function.__code__ is not code:
        raise ValueError('Original member publication data API changed')
    return function()


def _compare_api():
    function,code=_COMPARE_ENTRY
    if literal.functions is not function or function.__code__ is not code:
        raise ValueError('Original member typed comparison API changed')
    return function()


def _index_api():
    function,code=_INDEX_ENTRY
    if indexed.functions is not function or function.__code__ is not code:
        raise ValueError('Original member indexed DATA API changed')
    return function()


def _entry():
    function,code=_ENTRY
    if functions is not function or function.__code__ is not code:
        raise ValueError('Fixed published member API changed')
    return function()


def _context(handoff):
    from batchweaponiser.fmod.fmod_new_playlist_sound_coordinator import NewPlaylistSoundCoordinator,NewPlaylistSoundHandoff
    from batchweaponiser.fmod.fmod_new_playlist_mode_permission import NewPlaylistModePermissionGuard
    from batchweaponiser.fmod.fmod_new_playlist_mode_journal import NewPlaylistModeJournal
    held=_fields(handoff,NewPlaylistSoundHandoff);owner=held['_owner'];current=_fields(owner,NewPlaylistSoundCoordinator)
    permission=current.get('permission');journal=current.get('journal');original=current.get('_original')
    if type(permission) is not NewPlaylistModePermissionGuard or type(journal) is not NewPlaylistModeJournal:
        raise ValueError('Exact original member permission/journal context required')
    authority=_fields(permission,NewPlaylistModePermissionGuard);storage=_fields(journal,NewPlaylistModeJournal)
    if (held.get('failed') is not False or current.get('failed') is not False or current.get('attempted') is not True
            or authority.get('failed') is not False or storage.get('failed') is not False
            or authority.get('journal') is not journal or held.get('_permission') is not permission
            or held.get('_journal') is not journal or type(current.get('_completion')) is not str
            or type(current.get('_records_binding')) is not str or type(held.get('_completion')) is not str
            or held['_completion']!=current['_completion'] or type(current.get('operation_id')) is not str
            or type(current.get('sound_id')) is not str or type(held.get('_sound_id')) is not str
            or current['sound_id']!=held['_sound_id'] or type(current.get('report')) is not dict
            or current['report'].get('ok') is not True or current['report'].get('phase')!='completed_held'
            or current.get('_handoff') is not None and current['_handoff'] is not handoff
            or type(original) is not tuple or len(original)!=6
            or any(original[index] is not current.get(name) for index,name in
                ((0,'permission'),(1,'container'),(2,'port'),(3,'live_guard'),(4,'journal')))
            or type(original[5]) is not str or original[5]!=current['operation_id']):
        raise ValueError('Original completed member pair/context required')
    return held,current,owner


def _rows(value):
    if type(value) is not list:raise ValueError('Complete original member record list required')
    for row in value:
        if (type(row) is not tuple or len(row)!=3 or type(row[0]) is not str
                or type(row[1]) is not dict or type(row[2]) is not dict):
            raise ValueError('Complete typed member stage/receipt/value required')
    return value


def _headers(journal,rows):
    from batchweaponiser.fmod.fmod_new_playlist_mode_journal import NewPlaylistModeJournal
    headers=_fields(journal,NewPlaylistModeJournal).get('receipts')
    if type(headers) is not list:raise ValueError('Original member journal header list required')
    _data_api()[0](headers)  # Complete exact JSON types, no custom hooks.
    if any(receipt not in headers for _,receipt,_ in rows):
        raise ValueError('Published member receipts are not original journal members')


def _packet(handoff):
    held,current,owner=_context(handoff);value=current.get('_records')
    if type(value) is not _CLASS or held.get('_records') is not value:
        raise ValueError('Both sides must retain the same published member packet')
    slots={name:object.__getattribute__(value,name) for name in _CLASS.__slots__}
    if (slots['_owner'] is not owner or slots['_handoff'] is not handoff
            or slots['_permission'] is not current['permission'] or slots['_journal'] is not current['journal']
            or type(slots['_completion']) is not str or slots['_completion']!=current['_completion']
            or type(slots['_binding']) is not str or slots['_binding']!=current['_records_binding']
            or type(slots['_operation_id']) is not str or slots['_operation_id']!=current['operation_id']
            or type(slots['_sound_id']) is not str or slots['_sound_id']!=current['sound_id']
            or slots['_data'] is not slots['_original_data'] or slots['_root'] is not slots['_original_root']
            or _data_api()[1](slots['_data']) is not slots['_root'] or slots['_root'][1]!=slots['_binding']):
        raise ValueError('Original published member data/context binding changed')
    _compare_api()[1](current['report'],slots['_report_binding'])
    return value,slots['_data'],slots['_root']


def _commit(current,held,value,original):
    # No IO/authority or rollback. Any interrupted two-field publication is
    # sticky invalid and retains the original data and prepared immutable copy.
    try:
        current['_records']=value
        held['_records']=value
    except BaseException as error:
        current['failed']=True;held['failed']=True
        for fields in (current,held):
            errors=fields.get('raw_errors')
            if type(errors) is list and all(item is not error for item in errors):errors.append(error)
        error.member_publication_original_records=original
        error.member_publication_prepared_packet=value
        raise


def publish(handoff):
    _entry();held,current,owner=_context(handoff)
    if current.get('_handoff') is not None or held.get('_records') is not None:
        raise ValueError('Exact unissued member publication placeholder required')
    original=_rows(current.get('_records'));report=current['report']
    before=(original,report,current['_completion'],current['_records_binding'])
    api=_data_api();stored=api[0](original);root=api[1](stored);replayed=_rows(api[2](stored))
    report_data=api[0](report);report_view=api[2](report_data)
    capture,compare=_compare_api();record_binding=capture(replayed);report_binding=capture(report_view)
    compare(original,record_binding);compare(report,report_binding)
    if (root[1]!=before[3] or api[1](report_data)[1]!=before[2]
            or sum(stage=='playlist_sound_observed' for stage,_,_ in replayed)!=4
            or sum(stage=='playlist_sound_held' for stage,_,_ in replayed)!=1
            or not replayed or replayed[-1][0]!='playlist_sound_held'):
        raise ValueError('Published member data differs from original complete record/report values')
    _headers(current['journal'],replayed)
    after_held,after_current,after_owner=_context(handoff)
    if (after_held is not held or after_current is not current or after_owner is not owner
            or current['_records'] is not original or current['report'] is not report
            or current['_completion']!=before[2] or current['_records_binding']!=before[3]):
        raise ValueError('Member context changed during complete publication preparation')
    compare(original,record_binding);compare(report,report_binding)
    _headers(current['journal'],replayed)
    value=object.__new__(_CLASS)
    values=(owner,handoff,current['permission'],current['journal'],before[2],before[3],
        current['operation_id'],current['sound_id'],stored,root,stored,root,report_binding)
    for name,item in zip(_CLASS.__slots__,values):object.__setattr__(value,name,item)
    _entry()  # All fallible preparation precedes either field replacement.
    _commit(current,held,value,original)
    return value


def memory(value):
    _entry()
    from batchweaponiser.fmod.fmod_new_playlist_sound_coordinator import NewPlaylistSoundCoordinator
    if type(value) is NewPlaylistSoundCoordinator:
        current=_fields(value,NewPlaylistSoundCoordinator);packet=current.get('_records')
        if type(packet) is not _CLASS or object.__getattribute__(packet,'_owner') is not value:
            raise ValueError('Published records belong to another original member owner')
        value=object.__getattribute__(packet,'_handoff')
    result=_packet(value);_entry();return result


def canonical(handoff):
    _entry();_,_,root=_packet(handoff);_entry();return root[1]


def view(handoff):
    _entry();before=_packet(handoff);result=_rows(_data_api()[2](before[1]));after=_packet(handoff)
    if any(left is not right for left,right in zip(before,after)):
        raise ValueError('Published member pair changed during complete replay')
    _entry();return result


def make_index(handoff):
    """One replay-local DATA index; no owner field or permission is cached."""
    _entry();before=_packet(handoff)
    # Eligibility only, not an error fallback. Large previously supported DATA
    # keeps the complete legacy route; the index cannot impose a new limit on it.
    if (len(before[2][1])>64*1024*1024
            or sum(len(path)==1 and type(path[0]) is int for path in before[2][2])>10000):
        _entry();return None
    build,snapshot,_=_index_api();value=build(before[1]);_entry();binding=snapshot(value)
    _entry()
    after=_packet(handoff)
    if (any(left is not right for left,right in zip(before,after))
            or binding[0] is not before[1] or binding[1] is not before[2]):
        raise ValueError('Published member pair changed during DATA indexing')
    _entry();return value,binding


def indexed_row(handoff,index,binding,number):
    """Fresh complete row, with all original packet/context checks retained."""
    _entry();before=_packet(handoff);_,snapshot,replay=_index_api()
    if (snapshot(index) is not binding or binding[0] is not before[1]
            or binding[1] is not before[2]):
        raise ValueError('Indexed DATA belongs to another original member packet')
    _entry();result=replay(index,number,binding);_entry()
    _rows([result])
    after=_packet(handoff)
    if any(left is not right for left,right in zip(before,after)):
        raise ValueError('Published member pair changed during indexed replay')
    _entry();return result


def diagnostic(value):
    _entry()
    if type(value) is not _CLASS:raise ValueError('Exact published member packet required for diagnostic')
    stored=object.__getattribute__(value,'_original_data');root=object.__getattribute__(value,'_original_root')
    result=_data_api()[3](stored)
    result.update(packet_root_matches_original=object.__getattribute__(value,'_root') is root,
        packet_data_matches_original=object.__getattribute__(value,'_data') is stored,
        packet_original_matches_data=result['canonical_json']==root[1] and result['tuple_paths']==root[2])
    _entry();return result


def functions():
    if PublishedMemberRecords is not _CLASS or _CLASS.__bases__ is not _BASES:
        raise ValueError('Original published member storage type changed')
    namespace=vars(_CLASS)
    if len(namespace)!=len(_NAMESPACE) or any(namespace.get(name) is not item for name,item in _NAMESPACE):
        raise ValueError('Original published member storage protocol changed')
    for name,function,code in _ORIGINAL:
        if (globals().get(name) is not function or function.__code__ is not code
                or function.__defaults__ is not None or function.__kwdefaults__ is not None
                or function.__closure__ is not None or type(function.__dict__) is not dict or function.__dict__
                or type(function.__annotations__) is not dict or function.__annotations__):
            raise ValueError('Original published member implementation changed')
    for function,code,defaults,keywords in _METHODS:
        if (function.__code__ is not code or function.__defaults__ is not defaults or function.__kwdefaults__ is not keywords
                or function.__closure__ is not None or type(function.__dict__) is not dict or function.__dict__
                or type(function.__annotations__) is not dict or function.__annotations__):
            raise ValueError('Original published member class implementation changed')
    for name,function,code,defaults,keywords in _LITERAL:
        if (globals().get(name) is not function or function.__code__ is not code
                or function.__defaults__ is not defaults or function.__kwdefaults__ is not keywords
                or function.__globals__.get(name) is not function):
            raise ValueError('Original member literal comparison implementation changed')
    _data_api();_compare_api();_index_api()
    return publish,memory,canonical,view,diagnostic,make_index,indexed_row


_CLASS=PublishedMemberRecords
_BASES=_CLASS.__bases__
_NAMESPACE=tuple(vars(_CLASS).items())
_DATA_ENTRY=data.functions,data.functions.__code__
_COMPARE_ENTRY=literal.functions,literal.functions.__code__
_INDEX_ENTRY=indexed.functions,indexed.functions.__code__
_ORIGINAL=tuple((fn.__name__,fn,fn.__code__) for fn in
    (_data_api,_compare_api,_index_api,_entry,_context,_rows,_headers,_packet,_commit,publish,memory,canonical,view,make_index,indexed_row,diagnostic,functions))
_METHODS=tuple((fn,fn.__code__,fn.__defaults__,fn.__kwdefaults__)
    for _,descriptor in _NAMESPACE
    for fn in (descriptor.__func__ if isinstance(descriptor,(staticmethod,classmethod)) else descriptor,)
    if inspect.isfunction(fn))
_LITERAL=tuple((fn.__name__,fn,fn.__code__,fn.__defaults__,fn.__kwdefaults__) for fn in (_fields,_json))
_ENTRY=functions,functions.__code__
