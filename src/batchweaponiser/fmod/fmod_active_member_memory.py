"""Complete callback-free active member MEMORY, never authority or file proof.

No guard/port/SDK invocation or IO in this component. The composing reader
still owes all live authorizations, original validators, complete receipts,
source/Metadata and known closure; memory is never a successful permission.
"""
import types

from batchweaponiser.fmod.fmod_member_binding_snapshot import (
    _fields, _freeze, _assert_frozen, _function, _class_functions, _methods,
    _metadata, _reference, memory_compare_functions)
from batchweaponiser.fmod.fmod_new_playlist_sound_coordinator import NewPlaylistSoundCoordinator
from batchweaponiser.fmod.fmod_new_playlist_sound_metadata_io import NewPlaylistSoundMetadataTracker

_REFERENCES = frozenset(('permission', 'container', 'port', 'live_guard',
                         'journal', '_metadata_guard'))
_OWNER = NewPlaylistSoundCoordinator
_TRACKER = NewPlaylistSoundMetadataTracker


def _api():
    for name, function, code, defaults, keywords in _IMPLEMENTATIONS:
        if (globals().get(name) is not function or function.__code__ is not code
                or function.__defaults__ is not defaults or function.__kwdefaults__ is not keywords):
            raise ValueError('Original active member memory implementation changed')
    if NewPlaylistSoundCoordinator is not _OWNER or NewPlaylistSoundMetadataTracker is not _TRACKER:
        raise ValueError('Original active member memory classes changed')
    for namespace, name, function, code in _TRANSITIVE:
        if namespace.get(name) is not function or function.__code__ is not code:
            raise ValueError('Original active member memory reference helper changed')
    return memory_compare_functions()


def _reference_data(current, original):
    if type(current) is tuple:
        if type(original) is not tuple or len(current) != len(original):
            raise ValueError('Complete active member reference/layout changed')
        for left, right in zip(current, original):
            _reference_data(left, right)
    elif type(current) in (str, bytes, int, bool, type(None)):
        if type(original) is not type(current) or current != original:
            raise ValueError('Original active member reference/layout changed')
    else:
        raise ValueError('Unknown active member reference-index data')


def _layout(refs, value, fields):
    """Static class members, never descriptor evaluation or opaque equality."""
    if type(type(value)) is not type:
        raise ValueError('Original static member memory classes required')
    rows = []
    for base in type(value).__mro__:
        if base is object:
            break
        members = []
        for name, member in sorted(vars(base).items()):
            if name in fields:
                raise ValueError('Class member shadows active instance data')
            function = member.__func__ if type(member) in (staticmethod, classmethod) else member
            part = (_function(refs, function) if type(function) is types.FunctionType
                    else _reference(refs, member))
            defaults = ((_freeze(function.__defaults__), _freeze(function.__kwdefaults__))
                        if type(function) is types.FunctionType else ())
            members.append((name, part, defaults))
        rows.append((_reference(refs, base), tuple(members)))
    return tuple(rows)


def _member_metadata(refs, value, expected):
    if value is not None and type(value) is not _TRACKER:
        raise ValueError('Exact original member Metadata required')
    layout = ('none',) if value is None else _layout(refs, value, _fields(value, _TRACKER))
    if expected is None:
        return layout, _metadata(refs, value, _literal_format=2)
    if type(expected) is not tuple or len(expected) != 2:
        raise ValueError('Complete original member Metadata memory required')
    _reference_data(layout, expected[0])
    _metadata(refs, value, _literal_format=2, expected=expected[1])


def _walk(owner, original):
    api = _api()
    fields = _fields(owner, _OWNER)
    if (fields.get('failed') is not False or fields.get('_handoff') is not None
            or type(fields.get('_records')) is not list):
        raise ValueError('Unfailed active unpublished member required')
    previous = None if original is None else api[1](fields, original)
    refs = [owner]
    layout = _layout(refs, owner, fields)
    rows = []
    for name, item in sorted(fields.items()):
        old = None if previous is None else previous[name]
        if name in _REFERENCES:
            part = _function(refs, item)
            if previous is not None:
                _reference_data(part, old)
        elif name in ('metadata', '_metadata'):
            part = _member_metadata(refs, item, old)
        elif name == '_prior_metadata' and item is not None:
            if type(item) is not tuple or len(item) != 4:
                raise ValueError('Complete original prior-member Metadata tuple required')
            if previous is None:
                part = (_member_metadata(refs, item[0], None), _freeze(item[1:]))
            else:
                if type(old) is not tuple or len(old) != 2:
                    raise ValueError('Complete prior-member Metadata memory required')
                _member_metadata(refs, item[0], old[0])
                api[2](item[1:], old[1])
        elif name == '_methods':
            part = _methods(refs, fields['port'], item)
            if previous is not None:
                _reference_data(part, old)
        elif name == '_original':
            if type(item) is not tuple or len(item) != 6:
                raise ValueError('Complete original member component tuple required')
            part = tuple(_freeze(value) if index == 5 else _function(refs, value)
                         for index, value in enumerate(item))
            if previous is not None:
                _reference_data(part, old)
        else:
            if previous is None:
                part = _freeze(item)
            else:
                api[2](item, old)
        if previous is None:
            rows.append((name, part))
    methods = (layout, _class_functions(refs, owner, fields))
    if previous is None:
        result = tuple(refs), (methods, tuple(rows))
    else:
        _reference_data(methods, original[1][0])
        if len(refs) != len(original[0]) or any(a is not b for a, b in zip(refs, original[0])):
            raise ValueError('Original active member opaque components changed')
        result = None
    _api()
    return result


def capture_active_member_memory(owner):
    entry, code = _API_ENTRY
    if _api is not entry or entry.__code__ is not code:
        raise ValueError('Original active member memory API changed')
    entry()
    return _walk(owner, None)


def compare_active_member_memory(owner, original):
    entry, code = _API_ENTRY
    if _api is not entry or entry.__code__ is not code:
        raise ValueError('Original active member memory API changed')
    entry()
    if type(original) is not tuple or len(original) != 2 or type(original[0]) is not tuple:
        raise ValueError('Complete original active member binding required')
    _walk(owner, original)
    # Deliberately None: not an observed snapshot or successful permission.


_IMPLEMENTATIONS = tuple((function.__name__, function, function.__code__,
                          function.__defaults__, function.__kwdefaults__) for function in (
    _api, _reference_data, _layout, _member_metadata, _walk,
    capture_active_member_memory, compare_active_member_memory,
    _fields, _freeze, _assert_frozen, _function, _class_functions, _methods,
    _metadata, _reference, memory_compare_functions))
_API_ENTRY = _api, _api.__code__
_TRANSITIVE = tuple((function.__globals__, name, function.__globals__[name],
                     function.__globals__[name].__code__) for function, name in (
    (_function, '_reference'), (_class_functions, '_function'),
    (_metadata, '_fields'), (_metadata, '_function'), (_metadata, '_class_functions'),
    (_metadata, '_reference'), (_metadata, '_literal_functions'), (_methods, '_fields'),
    (_methods, '_reference'), (_methods, '_function')))
