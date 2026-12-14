"""Private callback-free MEMORY bindings, never permission or file evidence.

Does not call require/guard, read a file, access an SDK object, issue a writable
hash, or authorize dispatch. The existing recursive execution path is unchanged.
An original owner must still verify complete receipts, live authority, Metadata
and source and enforce a write-free review before any future linear dispatch.
"""
from dataclasses import dataclass
import inspect
import math
import types

from batchweaponiser.fmod.fmod_new_playlist_sound_coordinator import NewPlaylistSoundCoordinator, NewPlaylistSoundHandoff
from batchweaponiser.fmod.fmod_new_multisound_coordinator import NewMultiSoundHandoff
from batchweaponiser.fmod.fmod_new_playlist_sound_metadata_io import NewPlaylistSoundMetadataTracker
from batchweaponiser.fmod.fmod_new_playlist_mode_metadata_io import NewPlaylistModeMetadataTracker
from batchweaponiser.fmod.fmod_scalars import _json
from batchweaponiser.fmod import fmod_compact_literal_binding as _compact
from batchweaponiser.fmod import fmod_completed_member_records as _completed_records
from batchweaponiser.fmod import fmod_published_member_records as _published_records
from batchweaponiser.fmod import fmod_binary_literal_binding as _binary

_COMPACT_FUNCTIONS=(_compact.functions,_compact.functions.__code__)
_RECORD_FUNCTIONS=(_completed_records.functions,_completed_records.functions.__code__)
_SEALED_RECORDS_CLASS=_completed_records.CompletedMemberRecords
_PUBLISHED_RECORDS_CLASS=_published_records.PublishedMemberRecords
_PUBLISHED_FUNCTIONS=(_published_records.functions,_published_records.functions.__code__)
_BINARY_LITERAL_FORMAT=object()
_BINARY_MODE_PIN=_BINARY_LITERAL_FORMAT
_BINARY_FUNCTIONS=(_binary.functions,_binary.functions.__code__)


def _binary_literal_functions():
    function,code=_BINARY_FUNCTIONS
    if (_BINARY_LITERAL_FORMAT is not _BINARY_MODE_PIN
            or _binary.functions is not function or function.__code__ is not code):
        raise ValueError('Original binary memory binding implementation changed')
    return function()


_BINARY_LITERAL_ENTRY=(_binary_literal_functions,_binary_literal_functions.__code__)


def _binary_functions_checked():
    function,code=_BINARY_LITERAL_ENTRY
    if _binary_literal_functions is not function or function.__code__ is not code:
        raise ValueError('Original binary literal entry changed')
    return function()


_BINARY_CHECKED_ENTRY=(_binary_functions_checked,_binary_functions_checked.__code__)


def _records_api():
    function,code=_RECORD_FUNCTIONS
    if _completed_records.functions is not function or function.__code__ is not code:
        raise ValueError('Original completed-member record snapshot implementation changed')
    return function()


_RECORD_ENTRY=(_records_api,_records_api.__code__)


def _published_api():
    function,code=_PUBLISHED_FUNCTIONS
    if _published_records.functions is not function or function.__code__ is not code:
        raise ValueError('Original published-member memory implementation changed')
    return function()


_PUBLISHED_ENTRY=(_published_api,_published_api.__code__)


def _literal_functions(format):
    if type(format) is not int:raise ValueError('Known private literal format required')
    if format==1:return _freeze,_assert_frozen  # Legacy contract stays exact.
    if format!=2:raise ValueError('Known private literal format required')
    function,code=_COMPACT_FUNCTIONS
    if _compact.functions is not function or function.__code__ is not code:
        raise ValueError('Original compact literal implementation changed')
    return function()


def _fields(value, expected):
    if type(value) is not expected:
        raise ValueError('Exact original binding object type required')
    descriptor = inspect.getattr_static(value, '__dict__')
    if type(descriptor) is not types.GetSetDescriptorType:
        raise ValueError('Callback-free original instance storage required')
    fields = descriptor.__get__(value, expected)
    if type(fields) is not dict or any(type(key) is not str for key in fields):
        raise ValueError('Literal original instance fields required')
    return fields


def _freeze(value, stack=None):
    """All data, including bytes, immutable and type-tagged; no user hooks."""
    kind = type(value)
    if value is None:return ('none',)
    if kind is str or kind is bytes or kind is bool or kind is int:return (kind.__name__, value)
    if kind is float:
        if not math.isfinite(value):raise ValueError('Finite complete binding data required')
        return ('float', repr(value))
    if kind is not dict and kind is not list and kind is not tuple:
        raise ValueError('Unknown/custom mutable binding data refused without hooks')
    stack = set() if stack is None else stack
    if id(value) in stack:raise ValueError('Cyclic binding data refused')
    stack.add(id(value))
    try:
        if kind is dict:
            if any(type(key) is not str for key in value):raise ValueError('Literal binding field names required')
            return ('dict', tuple([(key, _freeze(value[key], stack)) for key in sorted(value)]))
        return (kind.__name__, tuple([_freeze(child, stack) for child in value]))
    finally:stack.remove(id(value))


def _reference(refs, value):
    refs.append(value)
    return ('reference', len(refs) - 1)


def _validate_literal(value, stack=None):
    """Previous pre-JSON type/cycle check, without building discarded values.

    This is NOT a snapshot: the full immutable payload is still collected at
    its original post-check location. No memoization or skipped descendants.
    """
    kind=type(value)
    if value is None or kind is str or kind is bytes or kind is bool or kind is int:return
    if kind is float:
        if not math.isfinite(value):raise ValueError('Finite complete binding data required')
        return
    if kind is not dict and kind is not list and kind is not tuple:
        raise ValueError('Unknown/custom mutable binding data refused without hooks')
    stack=set() if stack is None else stack
    if id(value) in stack:raise ValueError('Cyclic binding data refused')
    stack.add(id(value))
    try:
        if kind is dict:
            if any(type(key) is not str for key in value):raise ValueError('Literal binding field names required')
            for key in sorted(value):_validate_literal(value[key],stack)
        else:
            for child in value:_validate_literal(child,stack)
    finally:stack.remove(id(value))


def _assert_frozen(value, frozen, stack=None):
    """Fresh full literal comparison; no second tree or permission result."""
    if type(frozen) is not tuple or len(frozen) not in (1,2) or type(frozen[0]) is not str:
        raise ValueError('Original literal binding format changed')
    kind=type(value);tag=frozen[0]
    if value is None:
        if frozen!=('none',):raise ValueError('Original literal value changed')
        return
    if kind is str or kind is bytes or kind is bool or kind is int:
        if len(frozen)!=2 or tag!=kind.__name__ or type(frozen[1]) is not kind or value!=frozen[1]:
            raise ValueError('Original literal value/type changed')
        return
    if kind is float:
        if (not math.isfinite(value) or len(frozen)!=2 or tag!='float'
                or type(frozen[1]) is not str or repr(value)!=frozen[1]):
            raise ValueError('Original finite literal float changed')
        return
    if kind is not dict and kind is not list and kind is not tuple:
        raise ValueError('Unknown/custom mutable binding data refused without hooks')
    if len(frozen)!=2 or tag!=kind.__name__ or type(frozen[1]) is not tuple or len(value)!=len(frozen[1]):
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
                _assert_frozen(value[key],row[1],stack)
        else:
            for child,original in zip(value,frozen[1]):_assert_frozen(child,original,stack)
    finally:stack.remove(id(value))


def _memory_field_rows(fields, rows):
    """Small complete field index into ORIGINAL immutable memory, not authority."""
    if type(rows) is not tuple or len(rows)!=len(fields):
        raise ValueError('Original complete memory field set required')
    result={}
    for name,row in zip(sorted(fields),rows):
        if (type(row) is not tuple or len(row)!=2 or type(row[0]) is not str
                or row[0]!=name or type(row[1]) is not tuple):
            raise ValueError('Original complete memory field binding required')
        result[name]=row[1]
    return result


def _memory_binding_fields(fields, binding):
    if (type(binding) is not tuple or len(binding)!=2 or type(binding[0]) is not tuple
            or type(binding[1]) is not tuple or len(binding[1])!=2):
        raise ValueError('Original complete memory binding required')
    return _memory_field_rows(fields,binding[1][1])


def _memory_literal(value, frozen):
    # Every occurrence is freshly compared. Returning an already immutable
    # literal after a complete successful comparison does not cache a result.
    _assert_frozen(value,frozen)
    return frozen


def memory_compare_functions():
    """Fixed private literal comparison entry; never a permission/cache grant."""
    current=(_memory_field_rows,_memory_binding_fields,_memory_literal,_freeze,_assert_frozen,
             memory_compare_functions)
    if len(current)!=len(_MEMORY_COMPARE):raise ValueError('Original memory comparison changed')
    for function,(original,code,defaults,kwdefaults) in zip(current,_MEMORY_COMPARE):
        if (function is not original or original.__code__ is not code
                or original.__defaults__ is not defaults or original.__kwdefaults__ is not kwdefaults):
            raise ValueError('Original memory comparison changed')
    return _memory_field_rows,_memory_binding_fields,_memory_literal


_MEMORY_COMPARE=tuple((function,function.__code__,function.__defaults__,function.__kwdefaults__) for function in
    (_memory_field_rows,_memory_binding_fields,_memory_literal,_freeze,_assert_frozen,memory_compare_functions))


def _function(refs, value):
    if type(value) is types.MethodType:
        function = value.__func__
        if type(function) is not types.FunctionType:raise ValueError('Original Python method required')
        return ('method', _reference(refs, value), _reference(refs, value.__self__),
            _reference(refs, function), _reference(refs, function.__code__))
    if type(value) is types.FunctionType:
        return ('function', _reference(refs, value), _reference(refs, value.__code__))
    return _reference(refs, value)  # Opaque identity ONLY, never evaluated/admitted.


def _class_functions(refs, value, fields):
    result = []
    for base in type(value).__mro__:
        if base is object:break
        for name, member in sorted(vars(base).items()):
            if type(member) is types.FunctionType:
                if name in fields:raise ValueError('Original class method was shadowed')
                result.append((name, _function(refs, member)))
    return tuple(result)


def _methods(refs, port, methods, *, required=('prepare_next', 'accept_journal', 'write_prepared', 'read_current')):
    if (type(required) is not tuple or any(type(name) is not str for name in required)
            or required not in (('prepare_next', 'accept_journal', 'write_prepared', 'read_current'),
                                ('prepare', 'accept_intent', 'create_once'),
                                ('prepare_next', 'accept_journal', 'write_prepared'))):
        raise ValueError('Fixed original method-map schema required')
    if (type(methods) is not dict or any(type(name) is not str for name in methods)
            or set(methods) != set(required)):
        raise ValueError('Complete fixed member port method map required')
    if type(type(port)) is not type:
        raise ValueError('Dynamic port metaclasses cannot establish a static binding')
    if inspect.getattr_static(port, '__getattribute__') is not object.__getattribute__:
        raise ValueError('Dynamic port lookup cannot establish a static binding')
    instance = _fields(port, type(port))
    result = []
    for name, expected in sorted(methods.items()):
        raw = inspect.getattr_static(port, name)  # NEVER descriptor.__get__ here.
        origin = 'instance' if name in instance else 'class'
        if name in instance:
            # A class function and the SAME function stored on an instance have
            # different call binding. Do not lose descriptor provenance.
            matches = (raw is instance[name] and raw is expected
                and type(expected) in (types.FunctionType, types.MethodType))
        elif type(raw) is types.FunctionType:
            matches = type(expected) is types.MethodType and expected.__func__ is raw and expected.__self__ is port
        elif type(raw) is staticmethod:
            matches = expected is raw.__func__
        elif type(raw) is classmethod:
            matches = (type(expected) is types.MethodType and expected.__func__ is raw.__func__
                and expected.__self__ is type(port))
        else:matches = False
        if not matches:raise ValueError('Original port method/descriptor changed or unknown')
        result.append((name, origin, _reference(refs, raw), _function(refs, expected)))
    return (_reference(refs, type(port)), tuple(result))


def _metadata(refs, value, *, _literal_format=1, expected=None):
    freeze,matcher=(_binary_functions_checked() if _literal_format is _BINARY_LITERAL_FORMAT
                    else _literal_functions(_literal_format))
    if expected is not None and _literal_format!=2 and _literal_format is not _BINARY_LITERAL_FORMAT:
        raise ValueError('Direct Metadata comparison requires explicit format 2')
    if value is None:
        if expected is not None and (type(expected) is not tuple or len(expected)!=1
                or type(expected[0]) is not str or expected[0]!='none'):
            raise ValueError('Original Metadata component changed')
        return ('none',) if expected is None else None
    if type(value) not in (NewPlaylistSoundMetadataTracker, NewPlaylistModeMetadataTracker):
        raise ValueError('Unknown Metadata binding type')
    fields = _fields(value, type(value))
    if fields.get('failed') is not False:raise ValueError('Failed Metadata binding')
    result = []
    if expected is not None:
        if (type(expected) is not tuple or len(expected)!=3
                or type(expected[0]) is not tuple or len(expected[0])!=2
                or type(expected[0][0]) is not str or expected[0][0]!='reference'
                or type(expected[0][1]) is not int
                or type(expected[1]) is not tuple or type(expected[2]) is not tuple):
            raise ValueError('Original complete Metadata binding required')
        original=expected[2]
        if (any(type(row) is not tuple or len(row)!=2 or type(row[0]) is not str for row in original)
                or tuple(sorted(fields))!=tuple(name for name,_ in original)):
            raise ValueError('Original complete Metadata field set changed')
        previous=dict(original)
    for name, item in sorted(fields.items()):
        if name in {'journal', 'guard'}:
            part = _function(refs, item)
            if expected is not None and part!=previous[name]:
                raise ValueError('Original Metadata reference changed')
        elif expected is not None:
            matcher(item,previous[name]);continue
        else:part = freeze(item)
        if expected is None:result.append((name, part))
    reference,methods=_reference(refs,value),_class_functions(refs,value,fields)
    if expected is not None:
        if reference!=expected[0] or methods!=expected[1]:
            raise ValueError('Original Metadata identity/methods changed')
        return None  # Full fresh comparison, never a replacement snapshot.
    return reference,methods,tuple(result)


def _member(handoff, *, expected=None, _literal_format=1):
    freeze,matcher=(_binary_functions_checked() if _literal_format is _BINARY_LITERAL_FORMAT
                    else _literal_functions(_literal_format))
    freeze_code=freeze.__code__;matcher_code=matcher.__code__
    def implementations():
        entry,entry_code=_RECORD_ENTRY
        if _records_api is not entry or entry.__code__ is not entry_code:
            raise ValueError('Original completed-member record snapshot entry changed')
        entry,entry_code=_PUBLISHED_ENTRY
        if _published_api is not entry or entry.__code__ is not entry_code:
            raise ValueError('Original published-member memory entry changed')
        if _literal_format is _BINARY_LITERAL_FORMAT:
            function,code=_BINARY_CHECKED_ENTRY
            if _binary_functions_checked is not function or function.__code__ is not code:
                raise ValueError('Original binary literal checked entry changed')
            observed_freeze,observed_matcher=function()
        else:observed_freeze,observed_matcher=_literal_functions(_literal_format)
        if (observed_freeze is not freeze or freeze.__code__ is not freeze_code
                or observed_matcher is not matcher or matcher.__code__ is not matcher_code):
            raise ValueError('Original literal comparer changed during member checks')
    implementations()
    fields = _fields(handoff, NewPlaylistSoundHandoff)
    owner = fields['_owner'];current = _fields(owner, NewPlaylistSoundCoordinator)
    permission, journal = fields['_permission'], fields['_journal']
    published=type(current.get('_records')) is _PUBLISHED_RECORDS_CLASS or type(fields.get('_records')) is _PUBLISHED_RECORDS_CLASS
    if published:_published_api()[1](handoff)  # DATA identities only; never authority/receipt proof.
    # Keep the original pre-JSON checks AND the post-check observation order.
    # The old _freeze result here was discarded, never used as a comparison.
    for name in ('report','sound_id','_completion','_records','_records_binding','owned','_owned','operation_id'):
        if name=='_records' and published:continue
        _validate_literal(current[name])
    for name in ('_sound_id','_completion','_records','_owned'):
        if name=='_records' and published:continue
        elif name=='_records' and type(fields[name]) is _SEALED_RECORDS_CLASS:_records_api()[3](handoff)
        else:_validate_literal(fields[name])
    if type(current['report']) is not dict or type(current['owned']) is not dict:
        raise ValueError('Literal complete member report and roles required')
    if (fields['failed'] is not False or current['failed'] is not False or current['attempted'] is not True
            or current['permission'] is not permission or current['journal'] is not journal
            or current['report'].get('ok') is not True or current['sound_id'] != fields['_sound_id']):
        raise ValueError('Original completed member binding unavailable')
    # Validate all data BEFORE JSON comparison so no dict/list subclass encoder
    # hook can execute. This is a memory consistency check, not a proof replay.
    if (current['_completion'] != fields['_completion'] or _json(current['report']) != fields['_completion']
            or (_published_api()[2](handoff) if published else _json(current['_records'])) != current['_records_binding']
            or (_published_api()[2](handoff) if published else _records_api()[1](handoff) if type(fields['_records']) is _SEALED_RECORDS_CLASS
                else _json(fields['_records'])) != current['_records_binding']
            or _json(current['owned']) != current['_owned'] or _json(current['owned']) != _json(fields['_owned'])):
        raise ValueError('Original complete member data binding changed')
    original = current['_original']
    if (type(original) is not tuple or len(original) != 6
            or any(left is not right for left, right in zip(original[:5],
                (permission, current['container'], current['port'], current['live_guard'], journal)))
            or type(original[5]) is not str or original[5] != current['operation_id']):
        raise ValueError('Original member component tuple changed')
    if current['metadata'] is not current['_metadata']:
        raise ValueError('Original member Metadata identity changed')
    if current['metadata'] is not None:
        meta = _fields(current['metadata'], NewPlaylistSoundMetadataTracker)
        if (meta['journal'] is not journal or meta['failed'] is not False
                or meta['guard'] is not current['_metadata_guard']
                or type(meta['member_sequence']) is not int or meta['member_sequence'] != 4
                or meta['member_pending'] is not None):
            raise ValueError('Original complete member Metadata binding required')
    refs = [handoff, owner]
    payload = [('handoff_methods', _class_functions(refs, handoff, fields)),
        ('owner_methods', _class_functions(refs, owner, current))]
    if expected is not None:
        implementations()
        original_refs,original_payload=expected
        if tuple(payload)!=original_payload[:2]:raise ValueError('Original member methods changed')
    for index,(label, source) in enumerate((('handoff', fields), ('owner', current)),2):
        data = []
        if expected is not None:
            old_label,old_fields=original_payload[index]
            if old_label!=label or tuple(sorted(source))!=tuple(name for name,_ in old_fields):
                raise ValueError('Original complete member field set changed')
            previous=dict(old_fields)
        for name, item in sorted(source.items()):
            if name=='_records' and published:
                packet,stored,root=_published_api()[1](handoff)
                part=('published_member_records_v1',_reference(refs,packet),_reference(refs,stored),_reference(refs,root))
            elif label=='handoff' and name=='_records' and type(item) is _SEALED_RECORDS_CLASS:
                sealed,root=_records_api()[3](handoff)
                part=('sealed_member_records_v1',_reference(refs,sealed),_reference(refs,root))
            elif label == 'owner' and name == '_methods':part = _methods(refs, current['port'], item)
            elif label == 'owner' and name == '_original':part = tuple(_function(refs, v) for v in item)
            elif label == 'owner' and name == '_prior_metadata' and item is not None:
                if type(item) is not tuple or len(item) != 4:raise ValueError('Original prior Metadata tuple required')
                if expected is not None and (_literal_format==2 or _literal_format is _BINARY_LITERAL_FORMAT):
                    old=previous[name]
                    if type(old) is not tuple or len(old)!=2:raise ValueError('Original prior Metadata binding changed')
                    if type(old[0]) is not tuple:raise ValueError('Original prior Metadata component changed')
                    if _metadata(refs,item[0],_literal_format=_literal_format,expected=old[0]) is not None:
                        raise ValueError('Metadata comparison cannot mint a snapshot')
                    matcher(item[1:],old[1]);continue
                part = (_metadata(refs,item[0],_literal_format=_literal_format),freeze(item[1:]))
            elif name in {'metadata', '_metadata', '_mode_metadata'}:
                if expected is not None and (_literal_format==2 or _literal_format is _BINARY_LITERAL_FORMAT):
                    old=previous[name]
                    if type(old) is not tuple:raise ValueError('Original Metadata binding changed')
                    if _metadata(refs,item,_literal_format=_literal_format,expected=old) is not None:
                        raise ValueError('Metadata comparison cannot mint a snapshot')
                    continue
                part = _metadata(refs,item,_literal_format=_literal_format)
            elif name in {'_owner', '_permission', '_journal', '_claimant', 'permission', 'journal',
                    'container', 'port', 'live_guard', '_metadata_guard', '_handoff'}:part = _function(refs, item)
            else:
                if expected is not None:
                    matcher(item,previous[name]);continue
                part = freeze(item)
            if expected is None:data.append((name, part))
            elif part!=previous[name]:raise ValueError('Original complete member component changed')
        if expected is None:payload.append((label, tuple(data)))
    implementations()
    if expected is not None:
        if len(refs)!=len(original_refs) or any(a is not b for a,b in zip(refs,original_refs)):
            raise ValueError('Original complete member references changed')
        return current['container'],None,None,permission,journal  # No observed snapshot/authority is minted.
    return current['container'], tuple(refs), tuple(payload), permission, journal


@dataclass(frozen=True, eq=False, repr=False)
class CompletedMemberBindings:
    _tail: object
    _root: object
    _nodes: tuple
    _producer: object
    _producer_code: object
    _reader: object
    _reader_code: object
    _matcher: object
    _matcher_code: object

    def __bool__(self):
        raise TypeError('Memory bindings are not permission')

    def summary(self):
        return dict(member_count=len(self._nodes), complete_memory_snapshot=True,
            ancestry_verified=False, receipt_files_verified=False, permission_verified=False,
            authoring_authorized=False, native_qualified=False, public_execution_qualified=False)

    def assert_unchanged(self):
        def implementations():
            if (capture_completed_member_bindings is not self._producer or self._producer.__code__ is not self._producer_code
                    or _member is not self._reader or self._reader.__code__ is not self._reader_code
                    or _assert_frozen is not self._matcher or self._matcher.__code__ is not self._matcher_code):
                raise ValueError('Original member binding producer/comparer changed')
        implementations();current=self._tail;seen=set();context=None
        if not 1<=len(self._nodes)<=500:raise ValueError('Original bounded member ancestry required')
        for original in self._nodes:
            if type(current) is not NewPlaylistSoundHandoff or id(current) in seen:
                raise ValueError('Original member ancestry changed')
            seen.add(id(current))
            current,refs,data,permission,journal=self._reader(current,expected=original)
            if refs is not None or data is not None:raise ValueError('A comparison cannot mint a fresh snapshot')
            if context is None:context=(permission,journal)
            elif permission is not context[0] or journal is not context[1]:
                raise ValueError('Member ancestry crossed original permission/journal context')
        if current is not self._root or type(current) is not NewMultiSoundHandoff:
            raise ValueError('Original member ancestry changed')
        boundary=_fields(current,NewMultiSoundHandoff)
        if (boundary.get('_permission') is not context[0] or boundary.get('_journal') is not context[1]
                or boundary.get('failed') is not False):
            raise ValueError('Original container boundary context changed')
        implementations()
        # Deliberately returns None: NOT a guard returning authoring permission.


def capture_completed_member_bindings(tail):
    current = tail;nodes = [];seen = set();context = None
    while type(current) is NewPlaylistSoundHandoff:
        if id(current) in seen or len(nodes) >= 500:
            raise ValueError('Cyclic or excessive member ancestry')
        seen.add(id(current));current, refs, data, permission, journal = _member(current)
        if context is None:context = (permission, journal)
        elif permission is not context[0] or journal is not context[1]:
            raise ValueError('Member ancestry crossed original permission/journal context')
        nodes.append((refs, data))
    if not nodes or type(current) is not NewMultiSoundHandoff:
        raise ValueError('Original nonempty member chain and container boundary required')
    boundary = _fields(current, NewMultiSoundHandoff)
    if (boundary.get('_permission') is not context[0] or boundary.get('_journal') is not context[1]
            or boundary.get('failed') is not False):
        raise ValueError('Original container boundary context changed')
    # The returned boundary MUST still undergo its original independent review.
    return CompletedMemberBindings(tail, current, tuple(nodes),
        capture_completed_member_bindings, capture_completed_member_bindings.__code__,
        _member,_member.__code__,_assert_frozen,_assert_frozen.__code__)


def _member_v2(handoff, *, expected=None):
    if (_require_compact_api is not _COMPACT_API[0][0]
            or _require_compact_api.__code__ is not _COMPACT_API[0][1]):
        raise ValueError('Original compact member binding implementation changed')
    _require_compact_api()
    result=_member(handoff,expected=expected,_literal_format=2)
    _require_compact_api()
    return result


@dataclass(frozen=True,eq=False,repr=False)
class CompactCompletedMemberBindings(CompletedMemberBindings):
    """Explicit format 2 only. Existing default/legacy issuer is unchanged."""
    def summary(self):
        return dict(member_count=len(self._nodes),complete_memory_snapshot=True,binding_format=2,
            ancestry_verified=False,receipt_files_verified=False,permission_verified=False,
            authoring_authorized=False,native_qualified=False,public_execution_qualified=False)

    def assert_unchanged(self):
        def implementations():
            if (_require_compact_api is not _COMPACT_API[0][0]
                    or _require_compact_api.__code__ is not _COMPACT_API[0][1]):
                raise ValueError('Original compact member binding implementation changed')
            _require_compact_api()
            if (type(self) is not CompactCompletedMemberBindings
                    or self._producer is not capture_completed_compact_member_bindings
                    or self._producer.__code__ is not self._producer_code
                    or self._reader is not _member_v2 or self._reader.__code__ is not self._reader_code
                    or self._matcher is not _compact.assert_unchanged
                    or self._matcher.__code__ is not self._matcher_code):
                raise ValueError('Original compact member binding producer/comparer changed')
        implementations();current=self._tail;seen=set();context=None
        if not 1<=len(self._nodes)<=500:raise ValueError('Original bounded member ancestry required')
        for original in self._nodes:
            if type(current) is not NewPlaylistSoundHandoff or id(current) in seen:
                raise ValueError('Original member ancestry changed')
            seen.add(id(current))
            current,refs,data,permission,journal=self._reader(current,expected=original)
            if refs is not None or data is not None:raise ValueError('A comparison cannot mint a fresh snapshot')
            if context is None:context=(permission,journal)
            elif permission is not context[0] or journal is not context[1]:
                raise ValueError('Member ancestry crossed original permission/journal context')
        if current is not self._root or type(current) is not NewMultiSoundHandoff:
            raise ValueError('Original member ancestry changed')
        boundary=_fields(current,NewMultiSoundHandoff)
        if (boundary.get('_permission') is not context[0] or boundary.get('_journal') is not context[1]
                or boundary.get('failed') is not False):
            raise ValueError('Original container boundary context changed')
        implementations()


def capture_completed_compact_member_bindings(tail):
    if (_require_compact_api is not _COMPACT_API[0][0]
            or _require_compact_api.__code__ is not _COMPACT_API[0][1]):
        raise ValueError('Original compact member binding implementation changed')
    _require_compact_api();current=tail;nodes=[];seen=set();context=None
    while type(current) is NewPlaylistSoundHandoff:
        if id(current) in seen or len(nodes)>=500:raise ValueError('Cyclic or excessive member ancestry')
        seen.add(id(current));current,refs,data,permission,journal=_member_v2(current)
        if context is None:context=(permission,journal)
        elif permission is not context[0] or journal is not context[1]:
            raise ValueError('Member ancestry crossed original permission/journal context')
        nodes.append((refs,data))
    if not nodes or type(current) is not NewMultiSoundHandoff:
        raise ValueError('Original nonempty member chain and container boundary required')
    boundary=_fields(current,NewMultiSoundHandoff)
    if (boundary.get('_permission') is not context[0] or boundary.get('_journal') is not context[1]
            or boundary.get('failed') is not False):
        raise ValueError('Original container boundary context changed')
    _require_compact_api()
    return CompactCompletedMemberBindings(tail,current,tuple(nodes),
        capture_completed_compact_member_bindings,capture_completed_compact_member_bindings.__code__,
        _member_v2,_member_v2.__code__,_compact.assert_unchanged,_compact.assert_unchanged.__code__)


def _require_compact_api():
    current=(_require_compact_api,_literal_functions,_member,_metadata,_member_v2,
        capture_completed_compact_member_bindings,CompactCompletedMemberBindings.summary,
        CompactCompletedMemberBindings.assert_unchanged,CompletedMemberBindings.__bool__)
    if len(_COMPACT_API)!=len(current):
        raise ValueError('Original compact member binding implementation changed')
    for function,(original,code,defaults,kwdefaults) in zip(current,_COMPACT_API):
        if function is not original:
            raise ValueError('Original compact member binding implementation changed')
        kw=function.__kwdefaults__
        if kw is not None and (type(kw) is not dict or any(type(key) is not str
                or value is not None and type(value) is not int for key,value in kw.items())):
            raise ValueError('Original compact member binding defaults changed')
        if (function is not original or function.__code__ is not code
                or function.__defaults__ is not defaults
                or (None if kw is None else tuple(sorted(kw.items())))!=kwdefaults
                or function.__closure__ is not None
                or type(function.__dict__) is not dict or len(function.__dict__)!=0
                or type(function.__annotations__) is not dict or len(function.__annotations__)!=0):
            raise ValueError('Original compact member binding implementation changed')
    _literal_functions(2)


_COMPACT_API=tuple((function,function.__code__,function.__defaults__,
    None if function.__kwdefaults__ is None else tuple(sorted(function.__kwdefaults__.items()))) for function in
    (_require_compact_api,_literal_functions,_member,_metadata,_member_v2,
     capture_completed_compact_member_bindings,CompactCompletedMemberBindings.summary,
     CompactCompletedMemberBindings.assert_unchanged,CompletedMemberBindings.__bool__))


def _member_binary(handoff,*,expected=None):
    entry,code=_BINARY_API[0][:2]
    if _require_binary_api is not entry or entry.__code__ is not code:
        raise ValueError('Original binary member API changed')
    entry()
    result=_member(handoff,expected=expected,_literal_format=_BINARY_LITERAL_FORMAT)
    entry();return result


@dataclass(frozen=True,eq=False,repr=False)
class BinaryCompletedMemberBindings(CompletedMemberBindings):
    """Explicit MEMORY-only issuer. Original lineage/default stays format 2."""
    def summary(self):
        return dict(member_count=len(self._nodes),complete_memory_snapshot=True,binding_format=3,
            ancestry_verified=False,receipt_files_verified=False,permission_verified=False,
            authoring_authorized=False,native_qualified=False,public_execution_qualified=False)

    def assert_unchanged(self):
        entry,code=_BINARY_API[0][:2]
        if _require_binary_api is not entry or entry.__code__ is not code:
            raise ValueError('Original binary member API changed')
        entry()
        if (type(self) is not BinaryCompletedMemberBindings
                or self._producer is not capture_completed_binary_member_bindings
                or self._producer.__code__ is not self._producer_code
                or self._reader is not _member_binary or self._reader.__code__ is not self._reader_code
                or self._matcher is not _binary.assert_unchanged or self._matcher.__code__ is not self._matcher_code):
            raise ValueError('Original binary member producer/comparer changed')
        current=self._tail;seen=set();context=None
        if type(self._nodes) is not tuple or not 1<=len(self._nodes)<=500:
            raise ValueError('Original bounded binary member ancestry required')
        for original in self._nodes:
            if (type(original) is not tuple or len(original)!=2 or type(original[0]) is not tuple
                    or type(original[1]) is not tuple):
                raise ValueError('Original exact binary member node binding required')
            _validate_literal(original[1])
            if type(current) is not NewPlaylistSoundHandoff or id(current) in seen:
                raise ValueError('Original member ancestry changed')
            seen.add(id(current))
            current,refs,data,permission,journal=self._reader(current,expected=original)
            if refs is not None or data is not None:raise ValueError('Comparison cannot mint a fresh snapshot')
            if context is None:context=(permission,journal)
            elif permission is not context[0] or journal is not context[1]:
                raise ValueError('Member ancestry crossed original permission/journal context')
        if current is not self._root or type(current) is not NewMultiSoundHandoff:
            raise ValueError('Original member ancestry changed')
        boundary=_fields(current,NewMultiSoundHandoff)
        if (boundary.get('_permission') is not context[0] or boundary.get('_journal') is not context[1]
                or boundary.get('failed') is not False):
            raise ValueError('Original container boundary context changed')
        entry()


def capture_completed_binary_member_bindings(tail):
    entry,code=_BINARY_API[0][:2]
    if _require_binary_api is not entry or entry.__code__ is not code:
        raise ValueError('Original binary member API changed')
    entry();current=tail;nodes=[];seen=set();context=None
    while type(current) is NewPlaylistSoundHandoff:
        if id(current) in seen or len(nodes)>=500:raise ValueError('Cyclic or excessive member ancestry')
        seen.add(id(current));current,refs,data,permission,journal=_member_binary(current)
        if context is None:context=(permission,journal)
        elif permission is not context[0] or journal is not context[1]:
            raise ValueError('Member ancestry crossed original permission/journal context')
        nodes.append((refs,data))
    if not nodes or type(current) is not NewMultiSoundHandoff:
        raise ValueError('Original nonempty member chain and container boundary required')
    boundary=_fields(current,NewMultiSoundHandoff)
    if (boundary.get('_permission') is not context[0] or boundary.get('_journal') is not context[1]
            or boundary.get('failed') is not False):
        raise ValueError('Original container boundary context changed')
    entry()
    return BinaryCompletedMemberBindings(tail,current,tuple(nodes),
        capture_completed_binary_member_bindings,capture_completed_binary_member_bindings.__code__,
        _member_binary,_member_binary.__code__,_binary.assert_unchanged,_binary.assert_unchanged.__code__)


def _require_binary_api():
    if (CompletedMemberBindings is not _BINARY_CLASSES[0][0]
            or BinaryCompletedMemberBindings is not _BINARY_CLASSES[1][0]):
        raise ValueError('Original binary member classes changed')
    for cls,fields in _BINARY_CLASSES:
        namespace=vars(cls)
        if (len(namespace)!=len(fields) or any(namespace.get(name) is not value for name,value in fields)
                or inspect.getattr_static(cls,'__getattribute__') is not object.__getattribute__
                or inspect.getattr_static(cls,'__getattr__',None) is not None):
            raise ValueError('Original binary member storage changed')
    current=(_require_binary_api,_binary_literal_functions,_binary_functions_checked,_member,_metadata,
        _member_binary,capture_completed_binary_member_bindings,inspect.getattr_static(BinaryCompletedMemberBindings,'summary'),
        inspect.getattr_static(BinaryCompletedMemberBindings,'assert_unchanged'),inspect.getattr_static(CompletedMemberBindings,'__bool__'),
        _validate_literal)
    if type(_BINARY_API) is not tuple or len(current)!=len(_BINARY_API):
        raise ValueError('Original complete binary member API required')
    for function,(original,code,defaults,keywords) in zip(current,_BINARY_API):
        if type(function) is not types.FunctionType or function is not original:
            raise ValueError('Original binary member implementation changed')
        kw=function.__kwdefaults__
        if kw is not None and (type(kw) is not dict or any(type(key) is not str
                or value is not None and type(value) is not int for key,value in kw.items())):
            raise ValueError('Original binary member defaults changed')
        if (function is not original or function.__code__ is not code or function.__defaults__ is not defaults
                or (None if kw is None else tuple(sorted(kw.items())))!=keywords
                or function.__closure__ is not None or type(function.__dict__) is not dict or function.__dict__
                or type(function.__annotations__) is not dict or function.__annotations__):
            raise ValueError('Original binary member implementation changed')
    function,code=_BINARY_CHECKED_ENTRY
    if _binary_functions_checked is not function or function.__code__ is not code:
        raise ValueError('Original binary literal checked entry changed')
    function()


_BINARY_API=tuple((function,function.__code__,function.__defaults__,
    None if function.__kwdefaults__ is None else tuple(sorted(function.__kwdefaults__.items()))) for function in
    (_require_binary_api,_binary_literal_functions,_binary_functions_checked,_member,_metadata,
     _member_binary,capture_completed_binary_member_bindings,BinaryCompletedMemberBindings.summary,
     BinaryCompletedMemberBindings.assert_unchanged,CompletedMemberBindings.__bool__,_validate_literal))
_BINARY_CLASSES=tuple((cls,tuple(vars(cls).items())) for cls in
                     (CompletedMemberBindings,BinaryCompletedMemberBindings))
