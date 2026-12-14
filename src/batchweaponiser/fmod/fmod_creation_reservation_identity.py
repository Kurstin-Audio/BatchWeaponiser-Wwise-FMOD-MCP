"""Private fixed-port identity snapshot, NEVER authority or a reservation.

No Token/file/lease/SourceEpoch/SDK calls. Consumers must independently perform
all original live checks. The fixed reservation consumes this identity only;
it does not authorize a guard phase, SOURCE window or physical callback.
It binds trusted repository objects, not arbitrary Python adversaries or JSON.
"""
import inspect
import json
import os
import re
import threading
from types import FunctionType

from batchweaponiser.fmod import fmod_fixed_creation_rpc as creation
from batchweaponiser.fmod.fmod_new_playlist_mode_permission import NewPlaylistModePermissionGuard
from batchweaponiser.fmod.fmod_new_playlist_mode_journal import NewPlaylistModeJournal

_PORT = creation._CreationPort
_RPC = creation.FixedPlaylistCreationRpc
_SEAL = object()
_SITES = (('birth', 'event_birth'), ('placement', 'event_placement'), ('track', 'track_birth'),
          ('container', 'container_birth'), ('member', 'playlist_member'), ('weights', 'playlist_weight'),
          ('native_mode', 'playlist_mode'))


def _capture(function, rows, seen):
    if id(function) in seen:return
    if type(function) is not FunctionType:raise TypeError('Original Python function required')
    seen.add(id(function))
    cells = function.__closure__
    contents = None if cells is None else tuple(cell.cell_contents for cell in cells)
    wrapped = vars(function).get('__wrapped__')
    rows.append((function, function.__code__, function.__defaults__, function.__kwdefaults__, cells, contents, wrapped))
    for value in (() if contents is None else contents) + (() if wrapped is None else (wrapped,)):
        if type(value) is FunctionType:_capture(value, rows, seen)


def _implementation():
    if (creation._CreationPort is not _PORT or creation.FixedPlaylistCreationRpc is not _RPC
            or creation._RPC_METHODS is not _RPC_TABLE or creation._PORT_METHODS is not _PORT_TABLE):
        raise ValueError('Original reservation identity classes/tables changed')
    for kind, name, function in _METHODS:
        if inspect.getattr_static(kind, name) is not function:
            raise ValueError('Original reservation method changed')
    for function, code, defaults, keywords, cells, contents, wrapped in _FUNCTIONS:
        if (function.__code__ is not code or function.__defaults__ is not defaults
                or function.__kwdefaults__ is not keywords or function.__closure__ is not cells
                or vars(function).get('__wrapped__') is not wrapped
                or cells is not None and any(cell.cell_contents is not value for cell, value in zip(cells, contents))):
            raise ValueError('Original reservation function/code/closure changed')


def _fields(value):
    fields = object.__getattribute__(value, '__dict__')
    if type(fields) is not dict or any(type(key) is not str for key in fields):
        raise ValueError('Plain original instance fields required')
    return fields


def _snapshot(site, port):
    _implementation()
    if type(site) is not str:raise ValueError('Exact fixed reservation site required')
    if type(port) is not _PORT:return None  # Unknown ports retain conservative existing behavior.
    for kind, name, function in _METHODS:
        value = port if kind is _PORT else None
        if value is not None and inspect.getattr_static(value, name) is not function:
            raise ValueError('Original port instance method changed')
    fields = _fields(port);original = fields.get('_original')
    if type(original) is not tuple or len(original) != 3 or type(original[0]) is not _RPC:
        raise ValueError('Original fixed port/RPC binding required')
    rpc, kind, operation = original
    current_kind = fields.get('kind');current_operation = fields.get('operation_id')
    if (type(kind) is not str or type(current_kind) is not str
            or operation is not None and type(operation) is not str
            or current_operation is not None and type(current_operation) is not str
            or fields.get('rpc') is not rpc or current_kind != kind or current_operation != operation):
        raise ValueError('Original fixed port phase changed')
    prefix = dict(_SITES).get(kind)
    if prefix is None or site not in (prefix, prefix+'_ack'):
        raise ValueError('Same exact port phase and dispatch site required')
    if kind in ('member', 'weights'):
        if type(operation) is not str or re.fullmatch('[A-Za-z0-9_.-]{1,128}', operation) is None:
            raise ValueError('Exact original member operation required')
    elif operation is not None:raise ValueError('Unexpected operation on fixed prefix port')
    binding = _rpc_snapshot(rpc)
    return port, rpc, site, original, binding, binding[5], binding[6]


def _rpc_snapshot(rpc):
    """Pure RPC identity, also used before an actual guard/callback phase."""
    _implementation()
    if type(rpc) is not _RPC:
        raise ValueError('Original fixed RPC required')
    for method_kind, name, function in _METHODS:
        if method_kind is _RPC and inspect.getattr_static(rpc, name) is not function:
            raise ValueError('Original RPC instance method changed')
    values = _fields(rpc);binding = values.get('_original')
    if type(binding) is not tuple or len(binding) != 7:
        raise ValueError('Original RPC session binding required')
    permission, journal, opening, dispatch, live, pid, thread = binding
    if type(permission) is not NewPlaylistModePermissionGuard or type(journal) is not NewPlaylistModeJournal:
        raise ValueError('Original consumed permission/journal identity required')
    permission_fields = _fields(permission);journal_fields = _fields(journal)
    if (values.get('permission') is not permission or values.get('journal') is not journal
            or permission_fields.get('journal') is not journal or permission_fields.get('failed') is not False
            or journal_fields.get('failed') is not False
            or values.get('dispatch') is not dispatch or values.get('live_guard') is not live
            or values.get('failed') is not False or type(values.get('busy')) is not bool
            or type(pid) is not int or pid != os.getpid() or thread is not threading.current_thread()):
        raise ValueError('Original RPC owner/thread/session changed or failed')
    current = values.get('opening')
    if (type(current) is not dict or any(type(key) is not str for key in current)
            or set(current) != {'planId','planHash','creationSessionKey','initializationSha256'}
            or any(type(value) is not str for value in current.values())
            or type(opening) is not str
            or json.dumps(current, ensure_ascii=True, sort_keys=True, separators=(',', ':'), allow_nan=False) != opening):
        raise ValueError('Original RPC opening changed')
    return binding


class CreationDispatchIdentity:
    """Recheckable identity only; no freshness/guard-phase/SDK-completion claim."""
    __slots__ = ('_binding',)

    def __init__(self, binding, seal):
        if seal is not _SEAL:raise ValueError('Only fixed identity inspection may construct this value')
        object.__setattr__(self, '_binding', binding)

    def __setattr__(self, name, value):raise TypeError('Fixed identity snapshots are immutable')
    def __bool__(self):raise TypeError('Identity is not authorization')

    def verify(self):
        binding = object.__getattribute__(self, '_binding')
        current = _snapshot(binding[2], binding[0])
        if (current is None or any(current[index] is not binding[index] for index in (0, 1, 3, 4, 6))
                or current[2] != binding[2] or current[5] != binding[5]):
            raise ValueError('Original reservation identity snapshot changed')
        return None

    @property
    def authoring_authorized(self):return False

    @property
    def source_window_authorized(self):return False


def inspect_creation_dispatch_identity(site, port):
    """No callback/permission is invoked; unsupported ports return None."""
    binding = _snapshot(site, port)
    return None if binding is None else CreationDispatchIdentity(binding, _SEAL)


_RPC_SNAPSHOT_ENTRY = _rpc_snapshot, _rpc_snapshot.__code__


_RPC_TABLE = creation._RPC_METHODS
_PORT_TABLE = creation._PORT_METHODS
_METHODS = tuple((kind, name, value) for kind in (_PORT, _RPC)
                 for name, value in vars(kind).items() if type(value) is FunctionType)
_rows = [];_seen = set()
for _kind, _name, _function in _METHODS:_capture(_function, _rows, _seen)
_FUNCTIONS = tuple(_rows)
del _rows, _seen, _kind, _name, _function
