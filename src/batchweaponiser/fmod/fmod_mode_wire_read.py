"""Private fixed wire-reader for explicitly selected original mode owners.

No caller-supplied authority, write/ACK/publication or permission/file cache.
An unsupported pre-selection returns UNHANDLED; selected errors never retry.
"""
from copy import deepcopy
import inspect
from types import FunctionType,CodeType,MethodType

from batchweaponiser.fmod import fmod_new_playlist_mode_receiver as receivers
from batchweaponiser.fmod import fmod_new_playlist_mode_transport as transports
from batchweaponiser.fmod import fmod_new_playlist_mode_owner as owners
from batchweaponiser.fmod import fmod_report_read_boundary as boundaries
from batchweaponiser.fmod import fmod_bounded_source_epoch as sources
from batchweaponiser.fmod import fmod_json_report as reports
from batchweaponiser.fmod import fmod_member_binding_snapshot as literals
from batchweaponiser.fmod import fmod_scalars as scalars
from batchweaponiser.fmod.fmod_lineage_obligations import UNHANDLED

_RECEIVER=receivers.NewPlaylistModeReportReceiver
_TRANSPORT=transports.NewPlaylistModeTransport
_OWNER=owners.NewPlaylistModeOwner
_BOUNDARY=boundaries.ReportReadBoundary
_TRANSPORT_ENTRY=transports._CALL_METHOD_ENTRY


def _verify():
    if (receivers.NewPlaylistModeReportReceiver is not _RECEIVER
            or transports.NewPlaylistModeTransport is not _TRANSPORT
            or owners.NewPlaylistModeOwner is not _OWNER
            or boundaries.ReportReadBoundary is not _BOUNDARY
            or transports._CALL_METHOD_ENTRY is not _TRANSPORT_ENTRY
            or _READ_METHOD is not _TRANSPORT.read_report
            or _PINS_METHOD is not _TRANSPORT._pins
            or _FUNCTIONS is not _TABLES[0] or _METHODS is not _TABLES[1]):
        raise ValueError('Original private wire classes/transport entry changed')
    for namespace,name,function,code,defaults,keywords in _FUNCTIONS:
        if (namespace.get(name) is not function or function.__code__ is not code
                or function.__defaults__ is not defaults or function.__kwdefaults__ is not keywords):
            raise ValueError('Original private wire implementation changed')
    for kind,name,function,code in _METHODS:
        if inspect.getattr_static(kind,name) is not function or function.__code__ is not code:
            raise ValueError('Original private wire method changed')


def _fixed():
    entry=_VERIFY_ENTRY
    if (type(entry) is not tuple or len(entry)!=2 or type(entry[0]) is not FunctionType
            or type(entry[1]) is not CodeType or _verify is not entry[0] or entry[0].__code__ is not entry[1]):
        raise ValueError('Original private wire verifier changed')
    entry[0]()


def _creation_guard_permission(guard,journal):
    # Lazy fixed dependency avoids the existing transport/receiver import
    # cycle. The owner module publishes this entry at definition time, not
    # from a first observed caller-supplied callback.
    from batchweaponiser.fmod import fmod_fixed_creation_rpc as creation
    binding=creation._MODE_PERMISSION_ENTRY
    pin=creation._MODE_PERMISSION_PIN
    if (type(pin) is not tuple or len(pin)!=3 or binding is not pin[0]
            or type(binding) is not tuple or len(binding)!=2 or type(binding[0]) is not FunctionType
            or type(binding[1]) is not CodeType or creation.creation_mode_guard_permission is not binding[0]
            or binding[0].__code__ is not binding[1]):
        raise ValueError('Original creation mode permission identity entry changed')
    return binding[0](guard,journal)


def _select(receiver):
    if type(receiver) is not _RECEIVER:
        raise ValueError('Exact original wire receiver required')
    fields=object.__getattribute__(receiver,'__dict__')
    if '_readonly_report_verification' not in fields:return UNHANDLED
    if fields['_readonly_report_verification'] is not True:
        raise ValueError('Explicit original private wire selection required')
    # Unknown/conservative transports keep the existing stricter whole path,
    # before any candidate guard/read/scope is attempted.
    if type(fields.get('transport')) is not _TRANSPORT:return UNHANDLED
    authority=receivers._report_read_authority(receiver)
    if authority is None:return UNHANDLED
    if type(authority) is not tuple or len(authority)!=3:
        raise ValueError('Original private wire owner authority required')
    permission,live_guard,full_guard=authority
    if (type(full_guard) is not MethodType or type(full_guard.__self__) is not _OWNER
            or receiver.transport.guard is not permission and
                _creation_guard_permission(receiver.transport.guard,receiver.journal) is not permission):
        raise ValueError('Same original wire permission/owner required')
    return permission,live_guard,full_guard


def read_mode_wire_report(receiver,binding,evidence):
    """Fixed internal API only. Complete JSON is not an ACK/write grant."""
    # Check the entry before invoking it; a replaced global must not run first.
    fixed,code=_FIXED_ENTRY
    if _fixed is not fixed or fixed.__code__ is not code:
        raise ValueError('Original private wire fixed entry changed')
    fixed()
    if type(evidence) is not dict or evidence:
        raise ValueError('Fresh literal wire evidence required')
    authority=_select(receiver)
    if authority is UNHANDLED:return UNHANDLED
    permission,live_guard,full_guard=authority
    literals._validate_literal(binding)
    if (type(binding) is not dict or set(binding)!={'schema','sequence','stage','initialization_sha256','manifest'}
            or type(binding['schema']) is not int or binding['schema']!=1
            or type(binding['sequence']) is not int or binding['sequence']!=receiver.sequence
            or type(binding['stage']) is not str or binding['stage'] not in ('prepare_next','accept_journal','write_prepared')
            or type(binding['initialization_sha256']) is not str or binding['initialization_sha256']!=receiver.journal.expected):
        raise ValueError('Original fixed wire sequence/stage/initialization required')
    journal,transport,guard,sequence=receiver.journal,receiver.transport,receiver.guard,receiver.sequence
    dispatch=transport.dispatch;opening=deepcopy(transport.opening);transport_guard=transport.guard
    bound=deepcopy(binding);bound_json=scalars._json(bound)
    read_method=_READ_METHOD
    def pins():
        if _fixed is not fixed or fixed.__code__ is not code:
            raise ValueError('Original private wire fixed entry changed')
        fixed()
        _TRANSPORT_ENTRY[0](transport,_TRANSPORT_ENTRY[2],_TRANSPORT_ENTRY[3])
        literals._validate_literal(binding)
        if (receiver.transport is not transport or receiver.journal is not journal or receiver.guard is not guard
                or receiver.sequence!=sequence or receiver.failed or journal.failed
                or transport.guard is not transport_guard or transport.dispatch is not dispatch
                or transport.journal is not journal or transport.opening!=opening or scalars._json(binding)!=bound_json):
            raise ValueError('Original private wire receiver/session/input changed')
        if transport_guard is not permission and _creation_guard_permission(transport_guard,journal) is not permission:
            raise ValueError('Same original creation wire permission required')
        _PINS_METHOD(transport)
    pins()
    if full_guard() is not True:raise ValueError('Original complete wire entry guard refused')
    pins()
    boundary=_BOUNDARY(journal,permission,live_guard)
    def gate():boundary.check();pins()
    def fetch(offset):
        pins();reply=read_method(transport,deepcopy(bound),offset);pins();return reply
    with sources.readonly_source_boundary('receipt'),boundary:
        result=reports.read_json_report(bound['manifest'],fetch=fetch,guard=gate,evidence=evidence)
    pins()
    if full_guard() is not True:raise ValueError('Original complete wire exit guard refused')
    pins()
    return result


_READ_METHOD=_TRANSPORT.read_report
_PINS_METHOD=_TRANSPORT._pins
_VERIFY_ENTRY=(_verify,_verify.__code__)
_FUNCTIONS=tuple((namespace,name,function,function.__code__,function.__defaults__,function.__kwdefaults__)
    for namespace,name in [(globals(),name) for name in ('_verify','_fixed','_creation_guard_permission','_select','read_mode_wire_report')]+
    [(vars(receivers),'_report_read_authority'),(vars(sources),'readonly_source_boundary'),
     (vars(reports),'read_json_report'),(vars(literals),'_validate_literal'),(vars(scalars),'_json')]
    for function in (namespace[name],))
_METHODS=tuple((kind,name,inspect.getattr_static(kind,name),inspect.getattr_static(kind,name).__code__)
    for kind,names in ((_RECEIVER,('_guard',)),(_OWNER,('_guard',)),
        (_BOUNDARY,('__init__','__enter__','check','__exit__')),(_TRANSPORT,('_pins','_guard','_call','read_report')))
    for name in names)
_TABLES=(_FUNCTIONS,_METHODS)
_FIXED_ENTRY=(_fixed,_fixed.__code__)
