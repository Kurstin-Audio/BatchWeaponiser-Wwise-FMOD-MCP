"""Ephemeral immutable DATA index, never receipt/permission/owner evidence.

Every lookup decodes a fresh whole row from the same immutable canonical root.
No decoded result, IO, permission, successful guard or source observation is
cached. Consumers must independently retain the original binding and keep all
of their original context, authority and physical receipt checks.
"""
from batchweaponiser.fmod import fmod_published_json_evidence as data
from batchweaponiser.fmod.fmod_scalars import _json

MAX_ROWS = 10000
MAX_TEXT = 64 * 1024 * 1024


class IndexedRows:
    __slots__ = ('_data', '_root', '_offsets', '_original')
    def __new__(cls):
        raise TypeError('Only the fixed DATA index builder creates an index')
    def __setattr__(self, name, value):
        raise TypeError('Indexed DATA is immutable')
    def __bool__(self):
        raise TypeError('Indexed DATA is not permission or provenance')
    def __init_subclass__(cls, **kwargs):
        raise TypeError('Indexed DATA cannot be subclassed')


def _api():
    for name, function, code, defaults, keywords in _DATA:
        if (vars(data).get(name) is not function or function.__code__ is not code
                or function.__defaults__ is not defaults or function.__kwdefaults__ is not keywords):
            raise ValueError('Original published DATA dependency changed')
    return data.functions()


def _verify():
    if (type(_ROOT_PIN) is not tuple or len(_ROOT_PIN) != 1
            or type(_ROOTS) is not tuple or _ROOTS is not _ROOT_PIN[0]
            or _DATA is not _ROOTS[0] or _METHODS is not _ROOTS[1] or _JSON is not _ROOTS[2]
            or _NAMESPACE is not _ROOTS[3] or _CLASS is not _ROOTS[4] or _FUNCTION_PIN is not _ROOTS[5]):
        raise ValueError('Original DATA index dependency roots required')
    if (IndexedRows is not _CLASS or type(_CLASS) is not type
            or type(MAX_ROWS) is not int or type(MAX_TEXT) is not int
            or MAX_ROWS != 10000 or MAX_TEXT != 64 * 1024 * 1024):
        raise ValueError('Fixed DATA index class/limits required')
    bases = type.__getattribute__(_CLASS, '__bases__')
    if len(bases) != 1 or bases[0] is not object:
        raise ValueError('Original DATA index base changed')
    fields = vars(_CLASS)
    if len(fields) != len(_NAMESPACE) or any(fields.get(name) is not value for name, value in _NAMESPACE):
        raise ValueError('Original DATA index storage changed')
    if _FUNCTIONS is not _FUNCTION_PIN[0]:
        raise ValueError('Original DATA index implementation table changed')
    for name, function, code, defaults, keywords in _FUNCTIONS:
        if (globals().get(name) is not function or function.__code__ is not code
                or function.__defaults__ is not defaults or function.__kwdefaults__ is not keywords
                or function.__closure__ is not None or type(function.__dict__) is not dict or function.__dict__
                or type(function.__annotations__) is not dict or function.__annotations__):
            raise ValueError('Original DATA index implementation changed')
    for function, code, defaults, keywords in _METHODS:
        if (function.__code__ is not code or function.__defaults__ is not defaults
                or function.__kwdefaults__ is not keywords or function.__closure__ is not None
                or type(function.__dict__) is not dict or function.__dict__
                or type(function.__annotations__) is not dict or function.__annotations__):
            raise ValueError('Original DATA index class implementation changed')
    if _json is not _JSON[0] or _json.__code__ is not _JSON[1]:
        raise ValueError('Original canonical JSON entry changed')
    return _api()


def _check(value, binding):
    if type(value) is not _CLASS or type(binding) is not tuple or len(binding) != 3:
        raise ValueError('Exact indexed DATA and independently retained binding required')
    original = object.__getattribute__(value, '_original')
    stored = object.__getattribute__(value, '_data')
    root = object.__getattribute__(value, '_root')
    offsets = object.__getattribute__(value, '_offsets')
    if (binding is not original or stored is not binding[0] or root is not binding[1]
            or offsets is not binding[2] or _api()[1](stored) is not root
            or type(offsets) is not tuple or len(offsets) > MAX_ROWS):
        raise ValueError('Original DATA index/root/binding changed')
    text = root[1]
    if not 2 <= len(text) <= MAX_TEXT or not text.isascii() or text[0] != '[' or text[-1] != ']':
        raise ValueError('Original bounded canonical DATA array required')
    cursor = 1
    paths = []
    for index, row in enumerate(offsets):
        if (type(row) is not tuple or len(row) != 3 or type(row[0]) is not int
                or type(row[1]) is not int or row[0] != cursor or not cursor < row[1] < len(text)
                or text[row[1]] != (']' if index == len(offsets)-1 else ',') or type(row[2]) is not tuple):
            raise ValueError('Complete original DATA row boundaries required')
        for path in row[2]:
            if type(path) is not tuple or any(type(part) not in (str, int) for part in path):
                raise ValueError('Complete immutable DATA tuple paths required')
            paths.append((index,) + path)
        cursor = row[1] + 1
    if (cursor != (len(text) if offsets else len(text)-1) or tuple(paths) != root[2]):
        raise ValueError('Original DATA extent/tuple paths changed')
    return stored, root, offsets


def build(stored):
    api = _verify()
    root = api[1](stored)
    rows = api[2](stored)
    _verify()
    if type(rows) is not list or len(rows) > MAX_ROWS or len(root[1]) > MAX_TEXT:
        raise ValueError('Bounded top-level published DATA list required')
    offsets = []
    cursor = 1
    for index, row in enumerate(rows):
        _verify()
        encoded = _json(row)
        end = cursor + len(encoded)
        if root[1][cursor:end] != encoded:
            raise ValueError('Indexed row differs from complete canonical DATA')
        paths = tuple(path[1:] for path in root[2] if path and type(path[0]) is int and path[0] == index)
        offsets.append((cursor, end, paths))
        cursor = end + 1
    offsets = tuple(offsets)
    value = object.__new__(_CLASS)
    for name, item in zip(_CLASS.__slots__, (stored, root, offsets, (stored, root, offsets))):
        object.__setattr__(value, name, item)
    _check(value, object.__getattribute__(value, '_original'))
    if api[1](stored) is not root:
        raise ValueError('Published DATA changed during index construction')
    _verify()
    return value


def snapshot(value):
    _verify()
    if type(value) is not _CLASS:
        raise ValueError('Exact indexed DATA required')
    binding = object.__getattribute__(value, '_original')
    _check(value, binding)
    _verify()
    return binding


def replay(value, index, binding):
    _verify()
    before = _check(value, binding)
    if type(index) is not int or not 0 <= index < len(before[2]):
        raise ValueError('Exact in-range DATA row index required')
    start, end, paths = before[2][index]
    # The slice is the complete originally indexed row, not a prefix/sample.
    # Both functions are pinned dependencies and use a fresh original scanner.
    decoded = data._decode_plain(before[1][1][start:end])
    _verify()  # A decoder-return hook must not replace the next callee.
    result = data._restore(decoded, paths)
    after = _check(value, binding)
    if any(left is not right for left, right in zip(before, after)):
        raise ValueError('Original DATA index changed during fresh decode')
    _verify()
    return result


def functions():
    _verify()
    return build, snapshot, replay


_CLASS = IndexedRows
_NAMESPACE = tuple(vars(_CLASS).items())
_METHODS = tuple((function, function.__code__, function.__defaults__, function.__kwdefaults__)
                 for name in ('__new__', '__setattr__', '__bool__', '__init_subclass__')
                 for function in (getattr(_CLASS, name).__func__ if name == '__init_subclass__'
                                  else getattr(_CLASS, name),))
_DATA = tuple((name, function, function.__code__, function.__defaults__, function.__kwdefaults__)
              for name in ('functions', '_decode_plain', '_restore') for function in (getattr(data, name),))
_JSON = (_json, _json.__code__)
_FUNCTIONS = tuple((function.__name__, function, function.__code__, function.__defaults__, function.__kwdefaults__)
                   for function in (_api, _verify, _check, build, snapshot, replay, functions))
_FUNCTION_PIN = (_FUNCTIONS,)
_ROOTS = (_DATA, _METHODS, _JSON, _NAMESPACE, _CLASS, _FUNCTION_PIN)
_ROOT_PIN = (_ROOTS,)
