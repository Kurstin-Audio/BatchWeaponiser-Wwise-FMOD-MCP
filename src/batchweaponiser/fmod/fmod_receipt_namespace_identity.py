"""Opt-in private namespace comparison. Default journal/pool selection is OFF.

Uses ONLY existing original non-delete directory pins. Native identities and
complete root lookup are read twice on every check; no permission/file result,
new handle, code-scan exemption, fallback or resource-budget increase.
"""
import inspect
import os
from pathlib import Path
import sys
import threading
import types

from batchweaponiser.fmod import fmod_receipt_checkpoint as checkpoint
from batchweaponiser.fmod import fmod_report_namespace as registry
from batchweaponiser.fmod.fmod_new_playlist_mode_journal import NewPlaylistModeJournal
from batchweaponiser.fmod.fmod_private_native_tree import _Api, _directory_chain_identity
from batchweaponiser.fmod.fmod_source_sync import _chain, _plain, _stamp
from batchweaponiser.fmod import fmod_namespace_native_api as native_symbols
from batchweaponiser.fmod import fmod_namespace_read_batch as batches
_NATIVE_TABLE_ENTRY = native_symbols.implementation, native_symbols.implementation.__code__
_BATCH_ROUTE = batches.try_verify, batches.try_verify.__code__
_BATCH_COMPOSED = batches.try_verify_composed, batches.try_verify_composed.__code__
_BATCH_FACTORY = batches.read_batch, batches.read_batch.__code__
_BATCH_FIXED = batches._fixed, batches._fixed.__code__
_BATCH_CONTEXT = batches._ACTIVE


def _fields(value, kind):
    if type(value) is not kind:
        raise ValueError('Exact original namespace owner type required')
    descriptor = inspect.getattr_static(value, '__dict__')
    if type(descriptor) is not types.GetSetDescriptorType:
        raise ValueError('Original namespace storage required without descriptors')
    fields = descriptor.__get__(value, kind)
    if type(fields) is not dict or any(type(key) is not str for key in fields):
        raise ValueError('Original literal namespace fields required')
    return fields


def _journal_fields(journal):
    if type(journal) is NewPlaylistModeJournal:return _fields(journal,NewPlaylistModeJournal)
    kind,_,_,_=checkpoint._canonical_api()
    return _fields(journal,kind)


def _chain_value(value, *, frozen=False):
    if type(value) is not (tuple if frozen else list) or not value:
        raise ValueError('Original complete namespace chain required')
    for row in value:
        if (type(row) is not tuple or len(row) != 2 or type(row[0]) is not str
                or type(row[1]) is not tuple or len(row[1]) != 4
                or any(type(item) is not str for item in row[1])):
            raise ValueError('Original literal namespace chain required')
    return tuple(value)


def _rows(resources, expected, *, captured=None):
    if type(resources) is not list or any(type(row) is not dict for row in resources):
        raise ValueError('Original literal namespace resources required')
    rows = []
    for row in resources:
        if (any(type(key) is not str for key in row) or type(row.get('kind')) is not str
                or row['kind'] not in ('directory', 'receipt_descriptor')):
            raise ValueError('Unknown original namespace resource')
        if row['kind'] == 'directory':
            if (type(row.get('path')) is not str or type(row.get('resource_value')) is not int
                    or type(row.get('state')) is not str or row['state'] != 'held'
                    or type(row.get('close_attempts')) is not int
                    or row['close_attempts'] != 0):
                raise ValueError('Original namespace resource changed')
            rows.append((row, row['resource_value']))
    if len(rows) != len(expected):
        raise ValueError('Complete original directory resources required')
    if captured is not None:
        if type(captured) is not tuple or len(captured) != len(rows):
            raise ValueError('Original complete resource binding required')
        for current, original in zip(rows, captured):
            if (type(original) is not tuple or len(original) != 2 or type(original[1]) is not int
                    or current[0] is not original[0] or current[1] != original[1]):
                raise ValueError('Original namespace resource changed')
    for (row, _), (path, _) in zip(rows, expected):
        if row['path'] != path:
            raise ValueError('Original namespace resource path changed')
    return tuple(rows)


def _same_implementation(left, right):
    kind = type(left)
    if type(right) is not kind:
        return False
    if kind is tuple:
        # This ONE table is repository-built and fully type-validated before
        # its immutable reference is pinned below. Comparing it to itself can
        # never observe different literal/identity leaves. This is NOT a
        # general tuple exemption: fresh tables, equal replacements and every
        # live function/code/default row still take the original full walk.
        pin = _ORIGINAL_LITERAL_PIN
        if (left is right and left is _ORIGINAL and type(pin) is tuple
                and len(pin) == 1 and pin[0] is left):
            return True
        # The canonical dependency table also contains exact function/code
        # pairs. Compare BOTH typed positions by identity, exactly as the
        # recursive leaf path does; no tuple/subtree identity exemption.
        if (len(left) == 2 and len(right) == 2
                and type(left[0]) is types.FunctionType and type(right[0]) is types.FunctionType
                and type(left[1]) is types.CodeType and type(right[1]) is types.CodeType):
            return left[0] is right[0] and left[1] is right[1]
        # Exact complete function/code/None/None row, not a partial comparison.
        # Read both live types and all four positions; identity comparisons must
        # not become structural code equality. Other defaults/kwargs/data keep
        # the original recursive path, including its refusal/short-circuit order.
        if (len(left) == 4 and len(right) == 4
                and type(left[0]) is types.FunctionType and type(right[0]) is types.FunctionType
                and type(left[1]) is types.CodeType and type(right[1]) is types.CodeType
                and left[2] is None and right[2] is None and left[3] is None and right[3] is None):
            return left[0] is right[0] and left[1] is right[1]
        return len(left) == len(right) and all(_same_implementation(a, b) for a, b in zip(left, right))
    if kind in (types.FunctionType, types.BuiltinFunctionType, types.CodeType, type):
        return left is right
    if kind in (str, bytes, int, bool, type(None)):
        return left == right
    raise ValueError('Original literal implementation binding required')


def _scope(state):
    compare, compare_code = _LITERAL_COMPARE
    if _same_implementation is not compare or compare.__code__ is not compare_code:
        raise ValueError('Original namespace implementation comparer changed')
    if type(state) not in (tuple, ReceiptNamespaceIdentity) or len(state) != 9:
        raise ValueError('Original complete namespace binding required')
    pool, journal, directory, expected, rows, thread, thread_object, policy, implementation = state
    fields = _fields(pool, checkpoint._ReceiptCheckpoint)
    jf = _journal_fields(journal)
    expected = _chain_value(expected, frozen=True)
    current_implementation = _POOL_IMPLEMENTATION()
    if (checkpoint._active.get() is not pool or fields.get('closed') is not False
            or fields.get('failed') is not False or fields.get('close_attempted') is not False
            or fields.get('journal') is not journal or jf.get('failed') is not False
            or type(thread) is not int or type(fields.get('thread')) is not int
            or fields['thread'] != thread or thread != threading.get_ident()
            or thread_object is not threading.current_thread()
            or type(directory) is not type(Path()) or type(fields.get('directory')) is not type(Path())
            or fields['directory'] != directory or type(jf.get('directory')) is not type(Path())
            or jf['directory'] != directory
            or type(policy) is not tuple or len(policy) != 3 or any(type(item) is not int for item in policy)
            or not 0 < policy[0] <= 32 or not 0 < policy[1] <= 64 * 1024 * 1024
            or type(fields.get('policy')) is not tuple or len(fields['policy']) != 3
            or any(type(item) is not int for item in fields['policy']) or fields['policy'] != policy
            or fields.get('implementation') is not implementation
            or not compare(implementation, current_implementation)
            or _chain_value(fields.get('directory_chain')) != expected
            or _chain_value(jf.get('_original_chain')) != expected):
        raise ValueError('Original namespace owner/lifetime/policy changed')
    _rows(fields.get('resources'), expected, captured=rows)


def _native(state, api):
    for (_, handle), (_, expected) in zip(state[4], state[3]):
        if _directory_chain_identity(*api.info(handle)) != expected:
            raise ValueError('Original pinned native namespace changed')


def _root(state):
    stamp = _stamp(_plain(state[2], directory=True))
    if stamp[:3] + stamp[6:] != state[3][-1][1]:
        raise ValueError('Fresh complete root lookup differs from original namespace')


def _implementation():
    functions = [_implementation, _verify, _fixed, _fields, _journal_fields, _chain_value, _rows, _scope, _same_implementation,
                 _native, _root, _capture, capture, verify, namespace_implementation, _chain, _plain, _stamp,
                 _directory_chain_identity, registry.namespace_implementation, read_batch]
    for cls, names in ((ReceiptNamespaceIdentity, ('__new__', 'require', '__bool__')),
                       (_Api, ('__init__', 'info', 'query')),
                       (checkpoint._ReceiptCheckpoint, ('_implementation',))):
        for name in names:
            function = inspect.getattr_static(cls, name)
            if type(function) is staticmethod:
                function = function.__func__
            functions.append(function)
    if any(type(function) is not types.FunctionType for function in functions):
        raise ValueError('Fixed namespace functions required without descriptors')
    rows = []
    for function in functions:
        if function.__defaults__ is not None:
            raise ValueError('Original fixed namespace defaults required')
        kw = function.__kwdefaults__
        if kw is not None and (type(kw) is not dict or any(type(key) is not str
                or type(value) not in (str, bytes, int, bool, type(None)) for key, value in kw.items())):
            raise ValueError('Original literal namespace defaults required')
        rows.append((function, function.__code__, None, None if kw is None else tuple(sorted(kw.items()))))
    entry, code = _NATIVE_TABLE_ENTRY
    if native_symbols.implementation is not entry or entry.__code__ is not code:
        raise ValueError('Original namespace native table entry changed')
    return tuple(rows) + entry()


def _verify():
    compare, compare_code = _LITERAL_COMPARE
    if _same_implementation is not compare or compare.__code__ is not compare_code:
        raise ValueError('Original namespace implementation comparer changed')
    if _implementation is not _ORIGINAL[0][0] or _implementation.__code__ is not _ORIGINAL[0][1]:
        raise ValueError('Original namespace implementation changed')
    if not compare(_implementation(), _ORIGINAL):
        raise ValueError('Original namespace implementation changed')


def _fixed():
    if _verify is not _VERIFY or _verify.__code__ is not _VERIFY_CODE:
        raise ValueError('Original namespace implementation changed')
    _VERIFY()


def _capture(pool):
    """Original explicit caller or opted-in pool only; never permission."""
    fixed, code = _FIXED_ENTRY
    if _fixed is not fixed or fixed.__code__ is not code:
        raise ValueError('Original namespace implementation changed')
    fixed()
    if (os.name != 'nt' or sys.implementation.name != 'cpython'
            or sys.version_info[:2] != (3, 12) or sys.byteorder != 'little'):
        raise ValueError('Qualified original Windows namespace required')
    fields = _fields(pool, checkpoint._ReceiptCheckpoint)
    if (checkpoint._active.get() is not pool or fields.get('closed') is not False
            or fields.get('failed') is not False or fields.get('close_attempted') is not False
            or type(fields.get('thread')) is not int or fields['thread'] != threading.get_ident()):
        raise ValueError('Original live namespace context required before path reads')
    expected = _chain_value(fields.get('directory_chain'))
    rows = _rows(fields.get('resources'), expected)
    state = (pool, fields.get('journal'), fields.get('directory'), expected, rows,
             threading.get_ident(), threading.current_thread(), fields.get('policy'), fields.get('implementation'))
    _scope(state)  # Refuse invalid context BEFORE path reads.
    before = _chain(state[2])
    if _chain_value(before) != expected:
        pool.failed = True
        raise ValueError('Original namespace changed before capture')
    result = tuple.__new__(ReceiptNamespaceIdentity, state)
    verify(result)
    if _chain(state[2]) != before:
        pool.failed = True
        raise ValueError('Original namespace changed during capture')
    return result


def capture(pool):
    """Explicit factory; even a caught selected failure poisons the live pool."""
    try:
        fixed, code = _FIXED_ENTRY
        if _fixed is not fixed or fixed.__code__ is not code:
            raise ValueError('Original namespace implementation changed')
        fixed()
        return _capture(pool)
    except BaseException:
        current = checkpoint._active.get()
        if type(current) is checkpoint._ReceiptCheckpoint:
            fields = _POOL_STORAGE.__get__(current, checkpoint._ReceiptCheckpoint)
            if type(fields) is dict:
                fields['failed'] = True
        raise


def verify(value):
    """Fixed explicit entry; result is always None, never a write grant."""
    try:
        fixed, code = _FIXED_ENTRY
        if _fixed is not fixed or fixed.__code__ is not code:
            raise ValueError('Original namespace implementation changed')
        if _BATCH_CONTEXT.get() is None:
            fixed()
            if type(value) is not ReceiptNamespaceIdentity:
                raise ValueError('Original namespace comparison object required')
            _REQUIRE(value)
        else:
            fixed_batch,fixed_code=_BATCH_FIXED
            if batches._fixed is not fixed_batch or fixed_batch.__code__ is not fixed_code:
                raise ValueError('Original namespace batch verifier changed')
            # The fixed composed body audits the COMPLETE namespace and batch
            # implementations before touching scope/path state, and again at
            # the native-call exit. Do not duplicate its admission here.
            function,code=_BATCH_ROUTE
            if batches.try_verify is not function or function.__code__ is not code or batches._ACTIVE is not _BATCH_CONTEXT:
                raise ValueError('Original namespace batch routing changed')
            composed,composed_code=_BATCH_COMPOSED
            if batches.try_verify_composed is not composed or composed.__code__ is not composed_code:
                raise ValueError('Original composed namespace batch routing changed')
            if composed(value) is not True:
                raise ValueError('Selected namespace batch cannot fall back')
    except BaseException:
        current = checkpoint._active.get()
        if type(current) is checkpoint._ReceiptCheckpoint:
            fields = _POOL_STORAGE.__get__(current, checkpoint._ReceiptCheckpoint)
            if type(fields) is dict:
                fields['failed'] = True
        raise


def read_batch(proof,round):
    """Explicit borrowed-fence batch; NEVER a permission or default selection."""
    fixed,code=_FIXED_ENTRY
    if _fixed is not fixed or fixed.__code__ is not code:
        raise ValueError('Original namespace implementation changed')
    fixed()
    fixed_batch,fixed_code=_BATCH_FIXED
    if batches._fixed is not fixed_batch or fixed_batch.__code__ is not fixed_code:
        raise ValueError('Original namespace batch verifier changed')
    fixed_batch()
    function,code=_BATCH_FACTORY
    if batches.read_batch is not function or function.__code__ is not code or batches._ACTIVE is not _BATCH_CONTEXT:
        raise ValueError('Original namespace batch factory changed')
    return function(proof,round)


def namespace_implementation():
    """Fixed implementation pin; calling this never selects a namespace."""
    try:
        fixed, code = _FIXED_ENTRY
        if _fixed is not fixed or fixed.__code__ is not code:
            raise ValueError('Original namespace implementation changed')
        fixed()
        return _ORIGINAL
    except BaseException:
        current = checkpoint._active.get()
        if type(current) is checkpoint._ReceiptCheckpoint:
            fields = _POOL_STORAGE.__get__(current, checkpoint._ReceiptCheckpoint)
            if type(fields) is dict:
                fields['failed'] = True
        raise


class ReceiptNamespaceIdentity(tuple):
    __slots__ = ()

    def __new__(cls, *args):
        raise TypeError('Use the fixed original namespace capture')

    def __bool__(self):
        raise TypeError('Namespace evidence is not permission')

    def require(self):
        try:
            fixed, code = _FIXED_ENTRY
            if _fixed is not fixed or fixed.__code__ is not code:
                raise ValueError('Original namespace implementation changed')
            fixed(); _scope(self)
            api = native_symbols.make_api()
            _native(self, api); _root(self)
            _native(self, api); _root(self)
            _scope(self)
            if _fixed is not fixed or fixed.__code__ is not code:
                raise ValueError('Original namespace implementation changed')
            fixed()
        except BaseException:
            if type(self) is ReceiptNamespaceIdentity and len(self) == 9:
                pool = self[0]
                if type(pool) is checkpoint._ReceiptCheckpoint:
                    object.__getattribute__(pool, '__dict__')['failed'] = True
            raise


_POOL_IMPLEMENTATION = checkpoint._ReceiptCheckpoint._implementation
_POOL_STORAGE = inspect.getattr_static(checkpoint._ReceiptCheckpoint, '__dict__')
_VERIFY, _VERIFY_CODE = _verify, _verify.__code__
_FIXED_ENTRY = _fixed, _fixed.__code__
_REQUIRE = ReceiptNamespaceIdentity.require
_LITERAL_COMPARE = _same_implementation, _same_implementation.__code__
_READ_BATCH_ENTRY = read_batch, read_batch.__code__
_ORIGINAL_LITERAL_PIN = None
_ORIGINAL = _implementation()
# Bootstrap through the ORIGINAL full traversal; no unvalidated value can
# become the single known immutable table. No IO, permission or file data.
if not _same_implementation(_ORIGINAL, _ORIGINAL):
    raise ValueError('Original literal implementation table required')
_ORIGINAL_LITERAL_PIN = (_ORIGINAL,)
