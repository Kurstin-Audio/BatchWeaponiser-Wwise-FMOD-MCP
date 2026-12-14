"""Private source-owned RPC DATA history; never a receipt or permission.

No external serialization import, filesystem, SDK, recovery or authorization.
The caller keeps original live request/reply snapshots through every guard.
Only successful rows may be encoded. Legacy reads materialize a real list.
"""
import inspect
import os
import threading

from batchweaponiser.fmod.fmod_creation_owned_frames import OwnedFrames, MAX_BYTES


class _Entry:
    def __init__(self, row):
        self.row = row
        self.store = None
        self.attempted_store = None


class CreationExchangeHistory:
    def __init__(self, owner):
        self._owner = (owner, os.getpid(), threading.current_thread())
        self._entries = self._pin = ()
        self.used = 0
        self.failed = False
        self.failure = None

    def check_owner(self, owner, diagnostic=False):
        if (CreationExchangeHistory is not _HISTORY_CLASS or _Entry is not _ENTRY_CLASS
                or OwnedFrames is not _FRAME_CLASS or _METHODS is not _METHODS_PIN):
            raise ValueError('Original RPC history implementation changed')
        if (type(self) is not _HISTORY_CLASS or type(self._owner) is not tuple or len(self._owner) != 3
                or self._owner[0] is not owner or self._owner[1] != os.getpid()
                or self._owner[2] is not threading.current_thread()
                or self._entries is not self._pin or type(self._entries) is not tuple
                or type(self.used) is not int or not 0 <= self.used <= MAX_BYTES):
            raise ValueError('Original same-RPC history custody required')
        for kind, name, function, code, defaults, keywords in _METHODS:
            if (inspect.getattr_static(kind, name) is not function or function.__code__ is not code
                    or function.__defaults__ is not defaults or function.__kwdefaults__ is not keywords
                    or kind is _HISTORY_CLASS and inspect.getattr_static(self, name) is not function):
                raise ValueError('Original RPC history implementation changed')
        if self.failed and not diagnostic:
            raise ValueError('Failed RPC history cannot continue')

    def _poison(self, error, phase, row):
        self.failed = True
        self.failure = dict(error=error, phase=phase, original_row=row,
                            native_qualified=False, release_authorized=False)

    def append(self, owner, row):
        self.check_owner(owner)
        if type(row) is not dict or type(row.get('command')) is not str or 'reply' not in row:
            raise ValueError('Original live RPC row required')
        if any(entry.row is row for entry in self._entries):
            raise ValueError('Original RPC row already recorded')
        self._entries = self._pin = self._entries + (_Entry(row),)

    def complete(self, owner, row):
        try:
            self.check_owner(owner)
            entries = [entry for entry in self._entries if entry.row is row]
            if len(entries) != 1 or 'request' not in row:
                raise ValueError('Same complete original RPC row required')
            entry = entries[0]
            store = OwnedFrames()
            entry.attempted_store = store
            store.append(row)
            if self.used + store.used > MAX_BYTES:
                raise ValueError('Full RPC history exceeds original retained budget')
            entry.store = store
            self.used += store.used
            entry.row = None
            entry.attempted_store = None
        except BaseException as error:
            self._poison(error, 'complete', row)
            raise

    def rows(self, owner, diagnostic=False):
        self.check_owner(owner, diagnostic)
        root = self._entries
        for entry in root:
            row = None
            try:
                self.check_owner(owner, diagnostic)
                if self._entries is not root or type(entry) is not _ENTRY_CLASS:
                    raise ValueError('Original complete RPC history changed during read')
                row = self._read(entry)
            except BaseException as error:
                self._poison(error, 'read', row)
                raise
            yield row

    def _read(self, entry):
        if type(entry) is not _ENTRY_CLASS:
            raise ValueError('Original RPC history entry required')
        if entry.row is not None:
            return entry.row
        if type(entry.store) is not _FRAME_CLASS:
            raise ValueError('Original RPC history frame implementation required')
        for kind, name, function, _, _, _ in _METHODS:
            if kind is _FRAME_CLASS and inspect.getattr_static(entry.store, name) is not function:
                raise ValueError('Original RPC history frame implementation changed')
        return OwnedFrames.item(entry.store, 0)

    def last(self, owner):
        self.check_owner(owner, diagnostic=True)
        if not self._entries:
            raise ValueError('Original last RPC row required')
        entry = self._entries[-1]
        if type(entry) is not _ENTRY_CLASS:
            raise ValueError('Original last RPC history entry required')
        if entry.row is None:
            try:
                entry.row = self._read(entry)
            except BaseException as error:
                self._poison(error, 'last', None)
                raise
        return entry.row

    def legacy(self, owner):
        # A real mutable list, not detached dictionaries behind a list proxy.
        # The RPC permanently retains it after this explicit compatibility read.
        return list(self.rows(owner, diagnostic=True))


_HISTORY_CLASS = CreationExchangeHistory
_ENTRY_CLASS = _Entry
_FRAME_CLASS = OwnedFrames
_METHODS = tuple((kind, name, function, function.__code__, function.__defaults__, function.__kwdefaults__)
                 for kind in (CreationExchangeHistory, _Entry, OwnedFrames)
                 for name, function in vars(kind).items() if inspect.isfunction(function))
_METHODS_PIN = _METHODS
