"""Private data read using ALREADY HELD receipt ancestor pins.

Only the exact bound permission read scope selects it; no new lock, permission/
bytes cache, SDK or write authority.
The tokens directory and both revocable leaves stay outside the borrowed pins.
Only a same-pool active original namespace batch may provide covered ancestors.
"""
import hashlib
import os
from pathlib import Path
import re
from types import ModuleType
from contextvars import ContextVar

from batchweaponiser.fmod import fmod_source_sync as fs
from batchweaponiser.fmod import fmod_receipt_namespace_identity as namespace
from batchweaponiser.fmod import fmod_namespace_read_batch as batches
from batchweaponiser.fmod import fmod_bounded_source_epoch as sources
from batchweaponiser.fmod import fmod_receipt_checkpoint as checkpoints

LIMIT = 1024 * 1024
_VERIFY = namespace.verify, namespace.verify.__code__
_PROOF = namespace.ReceiptNamespaceIdentity
_BATCH = batches._Batch
_ACTIVE = batches._ACTIVE
_CURRENT = sources._current, sources._current.__code__
_MAIN_NAMESPACE = checkpoints._main_journal_namespace, checkpoints._main_journal_namespace.__code__
_CANONICAL_API = checkpoints._canonical_api, checkpoints._canonical_api.__code__
# Diagnostics/rollback may ONLY force the complete legacy reader. False never
# enables a missing scope or grants authority; no bytes/result are stored here.
_LEGACY_ONLY = ContextVar('fmod_private_legacy_permission_files_only', default=False)
_DEPS = tuple((module, name, function, getattr(function, '__code__', None),
               getattr(function, '__defaults__', None), getattr(function, '__kwdefaults__', None))
        for module, name, function in
        ((fs, '_plain', fs._plain), (fs, '_stamp', fs._stamp),
         (os, 'open', os.open), (os, 'fdopen', os.fdopen), (os, 'fstat', os.fstat),
         (hashlib, 'sha256', hashlib.sha256),
         (sources, '_current', sources._current),
         (checkpoints, '_main_journal_namespace', checkpoints._main_journal_namespace),
         (checkpoints, '_canonical_api', checkpoints._canonical_api)))
_DEPENDENCIES_PIN = (_DEPS, _VERIFY, _PROOF, _BATCH, _ACTIVE, _CURRENT, _MAIN_NAMESPACE, _CANONICAL_API, _LEGACY_ONLY)


def _fixed():
    if (type(_FUNCTIONS_PIN) is not tuple or len(_FUNCTIONS_PIN) != 1
            or _FUNCTIONS is not _FUNCTIONS_PIN[0] or type(LIMIT) is not int or LIMIT != 1024 * 1024
            or type(_DEPENDENCIES_PIN) is not tuple or len(_DEPENDENCIES_PIN) != 9
            or any(current is not expected for current, expected in zip(
                (_DEPS, _VERIFY, _PROOF, _BATCH, _ACTIVE, _CURRENT, _MAIN_NAMESPACE, _CANONICAL_API, _LEGACY_ONLY), _DEPENDENCIES_PIN))):
        raise ValueError('Original private authority reader implementation/limit changed')
    for name, function, code in _FUNCTIONS:
        if (globals().get(name) is not function or function.__code__ is not code
                or function.__defaults__ is not None or function.__kwdefaults__ is not None):
            raise ValueError('Original private authority reader implementation changed')
    for module, name, function, code, defaults, kwdefaults in _DEPS:
        if (type(module) is not ModuleType
                or ModuleType.__getattribute__(module, '__dict__').get(name) is not function
                or code is not None and (function.__code__ is not code
                    or function.__defaults__ is not defaults or function.__kwdefaults__ is not kwdefaults)):
            raise ValueError('Original private authority reader dependency changed')
    function, code = _VERIFY
    if (namespace.verify is not function or function.__code__ is not code
            or namespace.ReceiptNamespaceIdentity is not _PROOF
            or batches._Batch is not _BATCH or batches._ACTIVE is not _ACTIVE):
        raise ValueError('Original borrowed namespace entry changed')


def _checked_chain(path, proof, round):
    _fixed()
    if type(path) is not type(Path()) or not path.is_absolute() or '..' in path.parts:
        raise ValueError('Exact absolute private authority path required')
    if (path.parent.name != 'tokens' or not re.fullmatch(r'tok_[0-9a-f]{16}\.(?:json|claim)', path.name)
            or type(proof) is not _PROOF or len(proof) != 9):
        raise ValueError('Exact original revocable Token/claim path and proof required')
    batch = _ACTIVE.get()
    if type(batch) is not _BATCH:
        raise ValueError('Original active read-only namespace batch required')
    # The fixed original verifier checks the COMPLETE batch/fence/scope and
    # both fresh roots, not a saved True result or a caller-supplied namespace.
    _VERIFY[0](proof)
    binding = batch.original_binding
    if (batch.binding is not binding or binding[0] is not proof or binding[2] is not round
            or _ACTIVE.get() is not batch):
        raise ValueError('Original same-round authority namespace required')
    directory = proof[2]
    if (type(directory) is not type(path) or directory.parent.name != 'snapshots'
            or directory.parent.parent != path.parent.parent):
        raise ValueError('Authority files must be exact siblings of the original plan namespace')
    parents = (*reversed(path.parent.parents), path.parent)
    covered = proof[3][:len(parents) - 1]
    if (len(covered) != len(parents) - 1
            or any(row[0] != str(parent) for row, parent in zip(covered, parents[:-1]))):
        raise ValueError('Original pins do not cover the complete authority ancestor prefix')
    # Never pin/cache the tokens directory: external rename/delete is a valid
    # withdrawal. Every call freshly observes its identity/mode/link count.
    stamp = fs._stamp(fs._plain(path.parent, directory=True))
    result = list(covered) + [(str(path.parent), stamp[:3] + stamp[6:])]
    _fixed()
    return result


def _read_leaf(path, proof, round, chunks):
    """Complete DATA only; an owning permission must still compare its preimage.

    No runtime selection/fallback exists here. Acquisition and final closure
    remain with the original pool; it performs its original full post-pin path
    checks. The leaf's before/after path/FD stamps and bytes match _read_file.
    """
    _fixed()
    parents = _checked_chain(path, proof, round)
    before = fs._plain(path, directory=False)
    if before.st_size > LIMIT:
        raise ValueError('Private authority file exceeds original 1MiB limit')
    digest = hashlib.sha256()
    count = 0
    remaining = LIMIT
    flags = os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0)
    with os.fdopen(os.open(path, flags), 'rb') as handle:
        opened = os.fstat(handle.fileno())
        old_stamp, opened_stamp = fs._stamp(before), fs._stamp(opened)
        if old_stamp[:5] + old_stamp[6:] != opened_stamp[:5] + opened_stamp[6:]:
            raise ValueError('Private authority leaf identity changed before read')
        while True:
            chunk = handle.read(min(LIMIT, remaining + 1, before.st_size - count + 1))
            if not chunk:
                break
            remaining -= len(chunk)
            count += len(chunk)
            chunks.append(chunk)  # Retain even the bounded growth-detection byte.
            if remaining < 0 or count > before.st_size:
                raise ValueError('Private authority file grew beyond its complete preimage')
            digest.update(chunk)
        if fs._stamp(os.fstat(handle.fileno())) != opened_stamp:
            raise ValueError('Private authority leaf changed during read')
    if (fs._stamp(fs._plain(path, directory=False)) != old_stamp
            or _checked_chain(path, proof, round) != parents or count != before.st_size):
        raise ValueError('Private authority file or ancestor changed after read')
    _fixed()
    return dict(path=str(path), observation=dict(size=count, sha256=digest.hexdigest(),
        identity=list(old_stamp)), bytes=b''.join(chunks))


def read_revocable_authority_file(path, proof, round):
    """Return complete data; retain received bytes on refusal, never permission."""
    chunks = []
    try:
        entry, code = _FIXED_ENTRY
        if _fixed is not entry or entry.__code__ is not code:
            raise ValueError('Original private authority verifier entry changed')
        entry()
        return _read_leaf(path, proof, round, chunks)
    except BaseException as error:
        raw = b''.join(chunks)
        error.revocable_authority_read = dict(complete=False, received_bytes=len(raw),
            raw_hex=raw.hex(), authoring_authorized=False, native_qualified=False)
        raise


def read_permission_files(guard):
    """None means genuinely unselected; selected errors NEVER retry legacy IO.

    The ORIGINAL same-journal DATA predicate checks complete canonical
    view/root/index and the current source/SDK prohibition. It is no permission
    result. Both Token files are still freshly read and compared by the owner.
    """
    entry, code = _FIXED_ENTRY
    if _fixed is not entry or entry.__code__ is not code:
        raise ValueError('Original private authority verifier entry changed')
    entry()
    legacy_only = _LEGACY_ONLY.get()
    if type(legacy_only) is not bool:
        raise ValueError('Exact private legacy-read selection required')
    if legacy_only:
        return None
    batch = _ACTIVE.get()
    if batch is None:
        return None
    epoch = _CURRENT[0]()
    if epoch is None:
        return None
    fields = object.__getattribute__(epoch, '__dict__')
    if fields.get('permission') is not guard or fields.get('_reference_guards') is not True:
        return None
    if type(batch) is not _BATCH:
        raise ValueError('Original permission namespace batch required')
    pool = checkpoints._active.get()
    if type(pool) is not checkpoints._ReceiptCheckpoint:
        raise ValueError('Original same-pool permission namespace required')
    owner = object.__getattribute__(guard, '__dict__')
    journal = owner['journal']
    if pool.directory is None or pool.directory != journal.directory:
        return None
    view = pool.journal
    if view is not journal:
        kind, _, _, _ = _CANONICAL_API[0]()
        if type(view) is not kind:
            return None
        if _MAIN_NAMESPACE[0](journal, pool, view) is not True:
            return None
    proof = pool._namespace_identity
    binding = batch.original_binding
    if (type(binding) is not tuple or len(binding) != 6 or batch.binding is not binding
            or binding[0] is not proof or binding[1] is not pool):
        raise ValueError('Original permission batch/proof binding changed')
    paths = owner['_paths']
    if (type(paths) is not tuple or len(paths) != 2
            or any(type(path) is not type(Path()) for path in paths)
            or paths[0].name != guard.spent.token_id + '.json'
            or paths[1].name != guard.spent.token_id + '.claim'):
        raise ValueError('Original complete Token/claim path pair required')
    result = [read_revocable_authority_file(path, proof, binding[2]) for path in paths]
    _fixed()
    if (_ACTIVE.get() is not batch or batch.binding is not binding or pool.journal is not view
            or view is not journal and _MAIN_NAMESPACE[0](journal, pool, view) is not True):
        raise ValueError('Original permission read scope changed before return')
    return result


_FUNCTIONS = tuple((function.__name__, function, function.__code__) for function in
                   (_fixed, _checked_chain, _read_leaf, read_revocable_authority_file, read_permission_files))
_FUNCTIONS_PIN = (_FUNCTIONS,)
_FIXED_ENTRY = (_fixed, _fixed.__code__)
_PERMISSION_FILES_ENTRY = (read_permission_files, read_permission_files.__code__)
