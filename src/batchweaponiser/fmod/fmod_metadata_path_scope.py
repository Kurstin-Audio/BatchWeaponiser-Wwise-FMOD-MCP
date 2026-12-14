"""Explicit private Metadata ancestor proof. No default selection or authority.

All callers still perform their original full reads/hashes and live guards.
Only the exact project's already-held directory pins may satisfy chain checks.
No ContextVar, dynamic compilation, shared-reader replacement or write API.
"""
import os
from pathlib import Path
import sys
import threading
from types import ModuleType

from batchweaponiser.fmod import fmod_source_sync as fs
from batchweaponiser.fmod.fmod_core import retain_failure_details
_MISSING = object()


def implementation():
    if _ROWS is not _ROWS_IDENTITY[0] or _LAYOUT is not _LAYOUT_IDENTITY[0]:
        raise ValueError('Original Metadata path scope implementation table changed')
    for owner, name, function, code in _ROWS:
        fields = (ModuleType.__getattribute__(owner, '__dict__') if type(owner) is ModuleType
                  else type.__getattribute__(owner, '__dict__'))
        if fields.get(name) is not function or function.__code__ is not code:
            raise ValueError('Original Metadata path scope implementation changed')
    for owner, expected in _LAYOUT:
        fields = type.__getattribute__(owner, '__dict__')
        if len(fields) != len(expected) or any(fields.get(name, _MISSING) is not value for name, value in expected):
            raise ValueError('Original Metadata path scope class storage changed')
    return tuple((function, code) for _, _, function, code in _ROWS) + (
        ('metadata_path_scope_roots', id(_ROWS), id(_ROWS_IDENTITY), id(_LAYOUT), id(_LAYOUT_IDENTITY)),)


def checked(scope):
    scope = bind(scope)
    scope.check()
    return scope


def bind(scope):
    implementation()
    if type(scope) is not MetadataPathScope:
        raise ValueError('Exact original Metadata path scope required')
    scope.check_binding()
    return scope


def chain(scope, path):
    scope = checked(scope)
    if type(path) is not type(scope.root) or (path != scope.root and scope.root not in path.parents) or '..' in path.parts:
        scope.failed = True
        raise ValueError('Metadata path is outside its exact project scope')
    result = list(scope.round.chain)
    for child in (*reversed(path.parents), path):
        if child == scope.root or scope.root not in child.parents: continue
        stamp = fs._stamp(fs._plain(child, directory=True))
        result.append((str(child), stamp[:3] + stamp[6:]))
    return result


def root(scope, value):
    bind(scope)
    if type(value) is not str or not value or '\x00' in value:
        scope.failed = True; raise ValueError('Literal scoped Metadata path required')
    path = Path(value)
    if not path.is_absolute() or '..' in path.parts or path == Path(path.anchor):
        scope.failed = True; raise ValueError('Absolute non-root Metadata path required')
    before = chain(scope, path)
    resolved = path.resolve(strict=True)
    if chain(scope, path) != before or resolved != path.absolute():
        scope.failed = True; raise ValueError('Scoped Metadata path changed or resolved through alias')
    return resolved


def resources(scope):
    # Resource accounting needs current ownership, not another filesystem scan.
    # Every actual chain proof above still executes all original native queries.
    implementation()
    if type(scope) is not MetadataPathScope: raise ValueError('Exact Metadata path scope required')
    scope.check_binding()
    return len(scope.bindings) + 2  # unchanged _pending owns at most two handles


def register(scope, capture):
    bind(scope)
    from batchweaponiser.fmod.fmod_private_native_tree import _Capture
    if type(capture) is not _Capture or len(scope.captures) >= 64:
        scope.failed = True; raise ValueError('Original bounded Metadata captures required')
    if capture.root not in (scope.root / 'Metadata', scope.root / '.unsaved/Metadata'):
        scope.failed = True; raise ValueError('Only the two exact Metadata layer roots may join')
    scope.captures.append(capture)


def directory(scope, path):
    bind(scope)
    if type(path) is not type(scope.root) or path != scope.root:
        scope.failed = True; raise ValueError('Only exact held project directory pins may be borrowed')
    return _DirectoryPins(scope, path)


class _DirectoryPins:
    __slots__ = ('scope', 'path', 'before', 'depth', 'entered')
    def __init__(self, scope, path):
        self.scope = scope; self.path = path; self.before = None; self.depth = None; self.entered = False

    def __enter__(self):
        if self.entered: raise ValueError('Directory pin borrower cannot replay')
        self.entered = True
        self.before = chain(self.scope, self.path)
        if chain(self.scope, self.path) != self.before: raise ValueError('Original acquisition boundary changed')
        self.scope.depth += 1; self.depth = self.scope.depth

    def __exit__(self, kind, primary, traceback):
        try:
            if self.scope.depth != self.depth or chain(self.scope, self.path) != self.before:
                raise ValueError('Original borrowed directory boundary changed')
            self.scope.depth -= 1
        except BaseException as error:
            self.scope.failed = True
            if primary is None: raise
            primary.metadata_directory_exit_error = error


class MetadataPathScope:
    __slots__ = ('tracker', 'journal', 'root', 'snapshot', 'round', 'anchor', 'bindings',
        'captures', 'state', 'failed', 'pins_closed', 'depth', 'claimed', 'close_binding', 'raw_errors')

    def __init__(self, tracker, *, _joint_settlement=False):
        implementation()
        from batchweaponiser.fmod.fmod_new_playlist_mode_metadata_io import NewPlaylistModeMetadataTracker
        from batchweaponiser.fmod.fmod_new_playlist_mode_journal import NewPlaylistModeJournal
        from batchweaponiser.fmod import fmod_private_native_tree as native
        if type(_joint_settlement) is not bool:
            raise ValueError('Explicit private joint scope selection required')
        if _joint_settlement:
            from batchweaponiser.fmod.fmod_settlement_capture import _tracker_predicate
            _tracker_predicate(tracker)
        if (os.name != 'nt' or sys.implementation.name != 'cpython' or sys.version_info[:2] != (3, 12)
                or sys.byteorder != 'little' or not _joint_settlement and type(tracker) is not NewPlaylistModeMetadataTracker):
            raise ValueError('Qualified original private Metadata tracker required')
        journal = object.__getattribute__(tracker, '__dict__')['journal']
        if type(journal) is not NewPlaylistModeJournal: raise ValueError('Original mode journal required')
        journal._guard()
        value = journal.contract['source_evidence']['project_identity']['project_path']
        snapshot = object.__getattribute__(tracker, '__dict__')['_snapshot']['path']
        if type(value) is not str or type(snapshot) is not str:
            raise ValueError('Literal project and original saved snapshot paths required')
        project = fs._root(str(Path(value).parent)); saved = Path(snapshot)
        if (not saved.is_absolute() or '..' in saved.parts or saved == project
                or project in saved.parents or saved in project.parents):
            raise ValueError('Original saved snapshot must remain disjoint from project')
        self.tracker = tracker; self.journal = journal; self.root = project; self.snapshot = saved
        self.anchor = (tracker, journal, project, saved, os.getpid(), threading.get_ident(), threading.current_thread(),
            journal.contract, value, snapshot, type(tracker))
        self.round = native._ContentRound(project, handle_chain=True)
        self.close_binding = (native._ContentRound.close, native._ContentRound.close.__code__,
            native._Capture.close, native._Capture.close.__code__, self.round)
        self.bindings = (); self.captures = []; self.state = 'new'; self.failed = False
        self.pins_closed = False; self.depth = 0; self.claimed = False; self.raw_errors = []

    def check_binding(self):
        original = self.anchor
        if (self.state != 'held' or self.failed or type(original) is not tuple or len(original) != 11
                or self.tracker is not original[0] or self.journal is not original[1]
                or type(self.tracker) is not original[10]
                or type(self.root) is not type(original[2]) or self.root != original[2]
                or type(self.snapshot) is not type(original[3]) or self.snapshot != original[3]
                or os.getpid() != original[4] or threading.get_ident() != original[5]
                or threading.current_thread() is not original[6] or self.journal.contract is not original[7]
                or self.journal.contract['source_evidence']['project_identity']['project_path'] != original[8]
                or object.__getattribute__(self.tracker, '__dict__')['_snapshot']['path'] != original[9]
                or self.round is not self.close_binding[4]):
            self.failed = True; raise ValueError('Metadata path scope identity/thread/lifetime changed')
        rows = self.round.owner.resources
        if (len(rows) != len(self.bindings) or len(rows) != len(self.root.parents) + 1
                or any(row is not expected or type(row['handle']) is not int or row['handle'] != handle
                    or row['state'] != 'held' or row['close_attempts'] != 0
                    for row, (expected, handle) in zip(rows, self.bindings))):
            self.failed = True; raise ValueError('Original Metadata ancestor ownership changed')

    def check(self):
        self.check_binding()
        self.round.check(self.root)

    def claim(self, tracker):
        bind(self)
        if tracker is not self.tracker or self.claimed:
            self.failed = True; raise ValueError('Metadata scope requires one exact tracker read')
        self.claimed = True

    def __enter__(self):
        implementation()
        if self.state != 'new': raise ValueError('Metadata path scope cannot replay')
        self.state = 'pinning'
        try:
            self.round.chain = fs._chain(self.root)
            for path in (*reversed(self.root.parents), self.root): self.round.pin(path)
            self.bindings = tuple((row, row['handle']) for row in self.round.owner.resources)
            if len(self.bindings) + 2 >= 32: raise ValueError('Original total resource budget exhausted')
            self.state = 'held'; checked(self)
            return self
        except BaseException as primary:
            self.failed = True
            self._close(primary)
            raise

    def _retain(self, error):
        if all(value is not error for value in self.raw_errors): self.raw_errors.append(error)
        error.metadata_path_scope = self
        try:
            retain_failure_details(error, metadata_path_scope_failure=dict(state=self.state,
                pins_closed=self.pins_closed, complete=False, state_uncertain=True,
                ancestor_resources=self.round.owner.evidence(), project_writes_performed=False,
                authoring_authorized=False, release_authorized=False))
        except BaseException as secondary: error.metadata_path_scope_report_error = secondary

    def _close(self, primary):
        if self.state in ('releasing', 'released', 'closed'):
            raise ValueError('Unknown or repeated Metadata scope closure')
        self.state = 'releasing'
        from batchweaponiser.fmod import fmod_private_native_tree as native
        try:
            implementation()
            close, code, capture_close, capture_code, round = self.close_binding
            if (native._ContentRound.close is not close or close.__code__ is not code
                    or native._Capture.close is not capture_close or capture_close.__code__ is not capture_code
                    or self.round is not round):
                raise ValueError('Original Metadata scope close implementation changed')
            if any(capture.active or any(row['state'] != 'closed' for row in capture.resources)
                   for capture in self.captures):
                raise ValueError('Unknown child Metadata resources retain ancestor pins')
            close(round)
            if self.round.owner.active or any(row['state'] != 'closed' for row in self.round.owner.resources):
                raise ValueError('Ancestor resource closure uncertain')
            self.pins_closed = True
        except BaseException as error:
            self.failed = True
            if primary is None: primary = error
            else: primary.metadata_scope_cleanup_error = error
        try:
            if fs._root(str(self.root)) != self.root or fs._chain(self.root) != self.round.chain:
                raise ValueError('Original full path changed after Metadata scope close')
        except BaseException as error:
            self.failed = True
            if primary is None: primary = error
            else: primary.metadata_scope_post_close_error = error
        self.state = 'released'
        if primary is not None:
            self.failed = True; self._retain(primary); raise primary
        self.captures.clear()  # successful closed children must not retain cycles

    def release_project(self):
        checked(self)
        if not self.claimed or self.depth:
            self.failed = True; raise ValueError('Metadata project scope still has live directory borrowers')
        self._close(None)

    def __exit__(self, kind, primary, traceback):
        if self.state == 'closed': raise ValueError('Metadata path scope exit cannot replay')
        if self.state != 'released':
            try:
                checked(self)
            except BaseException as error:
                self.failed = True
                if primary is None: primary = error
                else: primary.metadata_scope_exit_error = error
            try:
                self._close(primary)
            finally: self.state = 'closed'
        else:
            try:
                implementation(); self.round.owner.guard()
                if not self.pins_closed or self.failed or self.depth:
                    raise ValueError('Released Metadata scope is not a successful closure')
            except BaseException as error:
                self.failed = True
                if primary is None: primary = error
                else: primary.metadata_scope_exit_error = error
            self.state = 'closed'
        if primary is not None:
            self.failed = True; self._retain(primary); raise primary


_SELF = sys.modules[__name__]
_ROWS = tuple((owner, name, getattr(owner, name), getattr(owner, name).__code__)
    for owner, names in ((_SELF, ('implementation', 'checked', 'bind', 'chain', 'root', 'resources', 'register', 'directory')),
        (MetadataPathScope, ('__init__', 'check_binding', 'check', 'claim', '__enter__', '_retain', '_close',
            'release_project', '__exit__')),
        (_DirectoryPins, ('__init__', '__enter__', '__exit__')),
        (fs, ('_root', '_chain', '_plain', '_stamp'))) for name in names)
_ROWS_IDENTITY = (_ROWS,)
_LAYOUT = tuple((owner, tuple(type.__getattribute__(owner, '__dict__').items())) for owner in (MetadataPathScope, _DirectoryPins))
_LAYOUT_IDENTITY = (_LAYOUT,)
