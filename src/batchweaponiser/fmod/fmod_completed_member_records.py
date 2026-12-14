"""Explicit private immutable handoff records; never authoring authority.

The coordinator's ORIGINAL mutable records remain independently checked. Only
its handoff copy may use this representation after completion. Every proof
replay still restores all records and rereads original journal receipts.
"""
import inspect
import json
import math
import types

from batchweaponiser.fmod.fmod_scalars import _json


class CompletedMemberRecords:
    __slots__ = ('_handoff', '_owner', '_permission', '_journal', '_completion', '_operation_id', '_root', '_original_root')

    def __new__(cls):
        raise TypeError('Only the fixed completed-member sealer may issue records')

    def __setattr__(self, name, value):
        raise TypeError('Completed member records are immutable')

    def __bool__(self):
        raise TypeError('Completed records are not permission')


def _fields(value, kind):
    if type(value) is not kind:raise ValueError('Exact original member type required')
    descriptor = inspect.getattr_static(value, '__dict__')
    if type(descriptor) is not types.GetSetDescriptorType:
        raise ValueError('Original member storage required without callbacks')
    fields = descriptor.__get__(value, kind)
    if type(fields) is not dict or any(type(key) is not str for key in fields):
        raise ValueError('Original complete literal member fields required')
    return fields


def _context(handoff):
    from batchweaponiser.fmod.fmod_new_playlist_sound_coordinator import NewPlaylistSoundCoordinator, NewPlaylistSoundHandoff
    fields = _fields(handoff, NewPlaylistSoundHandoff)
    owner = fields['_owner'];current = _fields(owner, NewPlaylistSoundCoordinator)
    if (fields.get('failed') is not False or current.get('failed') is not False
            or current.get('attempted') is not True or type(current.get('_completion')) is not str
            or type(current.get('_records_binding')) is not str
            or type(fields.get('_completion')) is not str or type(fields.get('_sound_id')) is not str
            or type(current.get('sound_id')) is not str
            or type(current.get('operation_id')) is not str
            or type(current.get('report')) is not dict or current['report'].get('ok') is not True
            or fields.get('_permission') is not current.get('permission')
            or fields.get('_journal') is not current.get('journal')
            or fields.get('_completion') != current['_completion']
            or fields.get('_sound_id') != current.get('sound_id')
            or current.get('_handoff') is not None and current['_handoff'] is not handoff):
        raise ValueError('Original completed member/permission/journal context required')
    return fields, current, owner


def _paths(value, path, paths, stack):
    kind = type(value)
    if value is None or kind is str or kind is bool or kind is int:return
    if kind is float:
        if not math.isfinite(value):raise ValueError('Finite complete member JSON required')
        return
    if kind is not dict and kind is not list and kind is not tuple:
        raise ValueError('Member JSON cannot adopt bytes or custom values')
    if id(value) in stack:raise ValueError('Cyclic member JSON refused')
    stack.add(id(value))
    try:
        if kind is dict:
            if any(type(key) is not str for key in value):raise ValueError('Literal member JSON keys required')
            for key in sorted(value):_paths(value[key], path + (key,), paths, stack)
        else:
            if kind is tuple:paths.append(path)
            for index, child in enumerate(value):_paths(child, path + (index,), paths, stack)
    finally:stack.remove(id(value))


def _root_data(root):
    if type(root) is not tuple or len(root) != 2 or type(root[0]) is not str or type(root[1]) is not tuple:
        raise ValueError('Complete immutable completed-record root required')
    for path in root[1]:
        if type(path) is not tuple or any(type(part) not in (str, int) for part in path):
            raise ValueError('Complete immutable tuple paths required')
    return root


def _root(value):
    if type(value) is not CompletedMemberRecords:raise ValueError('Exact original completed records required')
    if value._root is not value._original_root:
        raise ValueError('Original immutable completed-record root changed')
    return _root_data(value._root)


def _check(handoff):
    fields, current, owner = _context(handoff)
    value = fields['_records'];root = _root(value)
    if (value._handoff is not handoff or value._owner is not owner
            or value._permission is not fields['_permission'] or value._journal is not fields['_journal']
            or type(value._completion) is not str or value._completion != fields['_completion']
            or type(value._operation_id) is not str or value._operation_id != current['operation_id']
            or root[0] != current['_records_binding']):
        raise ValueError('Completed records belong to another original member')
    return value, root


def seal(handoff):
    functions()
    fields, current, owner = _context(handoff)
    records = fields['_records'];original = current['_records']
    if type(records) is not list or type(original) is not list:
        raise ValueError('Original mutable member records required at the seal point')
    paths = [];other_paths = []
    _paths(records, (), paths, set());_paths(original, (), other_paths, set())
    _paths(current['report'], (), [], set())
    for row in records:
        if (type(row) is not tuple or len(row) != 3 or type(row[0]) is not str
                or type(row[1]) is not dict or type(row[2]) is not dict):
            raise ValueError('Complete original stage/receipt/evidence tuples required')
    if (paths != other_paths or _json(records) != current['_records_binding']
            or _json(original) != current['_records_binding'] or _json(current['report']) != current['_completion']):
        raise ValueError('Complete typed member records differ from their original completion')
    if sum(row[0] == 'playlist_sound_observed' for row in records) != 4:
        raise ValueError('Four original member observations required before sealing')
    root = (current['_records_binding'], tuple(paths))
    value = object.__new__(CompletedMemberRecords)
    for name, item in (('_handoff', handoff), ('_owner', owner), ('_permission', fields['_permission']),
                       ('_journal', fields['_journal']), ('_completion', fields['_completion']),
                       ('_operation_id', current['operation_id']),
                       ('_root', root), ('_original_root', root)):
        object.__setattr__(value, name, item)
    functions()
    return value


def canonical(handoff):
    functions();_, root = _check(handoff);functions()
    return root[0]


def _restore(value, paths):
    seen = set()
    for path in paths:
        if path in seen:raise ValueError('Duplicate original tuple path')
        seen.add(path)
    for path in sorted(paths, key=len, reverse=True):
        if not path:
            if type(value) is not list:raise ValueError('Original tuple root must be an array')
            value = tuple(value);continue
        parent = value
        for part in path[:-1]:
            if type(parent) is dict and type(part) is str and part in parent:parent = parent[part]
            elif type(parent) is list and type(part) is int and 0 <= part < len(parent):parent = parent[part]
            else:raise ValueError('Original tuple path escaped member records')
        key = path[-1]
        if type(parent) is dict and type(key) is str and key in parent:pass
        elif type(parent) is list and type(key) is int and 0 <= key < len(parent):pass
        else:raise ValueError('Unknown original tuple target')
        if type(parent[key]) is not list:raise ValueError('Original tuple target must be an array')
        parent[key] = tuple(parent[key])
    return value


def view(handoff):
    functions();value, root = _check(handoff)
    restored = json.loads(root[0])
    _paths(restored, (), [], set())  # Full plain-type/finite checks; never custom decoder values.
    result = _restore(restored, root[1])
    if type(result) is not list:raise ValueError('Complete original member record list required')
    after_value, after_root = _check(handoff)
    if after_value is not value or after_root is not root:
        raise ValueError('Original records changed during complete restore')
    functions();return result


def snapshot(handoff):
    functions();value, root = _check(handoff);functions()
    return value, root  # Exact immutable identities only; NOT data/authority memoization.


def evidence(value):
    """Full original data remains available AFTER failure, never permission."""
    functions()
    if type(value) is not CompletedMemberRecords:raise ValueError('Exact original completed records required')
    root = _root_data(value._original_root);unchanged = value._root is root
    if type(value._operation_id) is not str:raise ValueError('Original member operation identity required')
    functions()
    return dict(canonical_records=root[0],tuple_paths=root[1],complete=True,
                operation_id=value._operation_id,
                current_root_matches_original=unchanged,
                authoring_authorized=False,native_qualified=False,release_authorized=False)


def functions():
    entry, code = _ORIGINAL[-1]
    if functions is not entry or functions.__code__ is not code:
        raise ValueError('Original completed-record implementation changed')
    namespace = vars(_CLASS)
    # Slot descriptors alone do not fix their lookup protocol: a later class
    # __getattribute__/__getattr__ could run before the first slot is read.
    # Inspect the class namespace without touching any record instance first.
    if (_CLASS.__bases__ is not _CLASS_BASES or len(namespace) != len(_CLASS_NAMESPACE)
            or any(namespace.get(name) is not value for name, value in _CLASS_NAMESPACE)):
        raise ValueError('Original completed-record storage protocol changed')
    if (CompletedMemberRecords is not _CLASS or math.isfinite is not _FINITE
            or _json is not _JSON[0] or _json.__code__ is not _JSON[1]
            or json.loads is not _JSON[2] or json.loads.__code__ is not _JSON[3]
            or any(vars(_CLASS).get(name) is not descriptor for name, descriptor in _SLOTS)):
        raise ValueError('Original completed-record storage/codec changed')
    for function, defaults, keywords in _JSON_DEFAULTS:
        current_keywords=function.__kwdefaults__
        if function.__defaults__ is not defaults:
            raise ValueError('Original completed-record codec defaults changed')
        if keywords is None:
            if current_keywords is not None:raise ValueError('Original completed-record codec defaults changed')
        elif (type(current_keywords) is not dict or any(type(key) is not str for key in current_keywords)
                or tuple(sorted(current_keywords)) != tuple(key for key,_ in keywords)
                or any(current_keywords[key] is not value for key,value in keywords)):
            raise ValueError('Original completed-record codec defaults changed')
    current = (CompletedMemberRecords.__new__,CompletedMemberRecords.__setattr__,CompletedMemberRecords.__bool__,
               _fields,_context,_paths,_root_data,_root,_check,seal,canonical,_restore,view,snapshot,evidence,functions)
    for function, (original, original_code) in zip(current, _ORIGINAL):
        if (function is not original or function.__code__ is not original_code
                or function.__defaults__ is not None or function.__kwdefaults__ is not None):
            raise ValueError('Original completed-record implementation changed')
    return seal, canonical, view, snapshot, evidence


_CLASS = CompletedMemberRecords
_CLASS_BASES = _CLASS.__bases__
_CLASS_NAMESPACE = tuple(vars(_CLASS).items())
_FINITE = math.isfinite
_JSON = (_json, _json.__code__, json.loads, json.loads.__code__)
_JSON_DEFAULTS=tuple((function,function.__defaults__,
    None if function.__kwdefaults__ is None else tuple(sorted(function.__kwdefaults__.items())))
    for function in (_json,json.loads))
_SLOTS = tuple((name, vars(_CLASS)[name]) for name in _CLASS.__slots__)
_ORIGINAL = tuple((function,function.__code__) for function in (
    CompletedMemberRecords.__new__,CompletedMemberRecords.__setattr__,CompletedMemberRecords.__bool__,
    _fields,_context,_paths,_root_data,_root,_check,seal,canonical,_restore,view,snapshot,evidence,functions))
