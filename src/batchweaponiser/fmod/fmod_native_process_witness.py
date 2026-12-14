"""Private read-only Windows connection-owner evidence, not release authority.

Capture BEFORE dispatch from the actual connected loopback socket. Preserve the
original kernel process handle, not a PID to reopen after an unknown result.
Exit proves this process ended ONLY: helpers/services, authoring outcome, crash
recovery, file release and production/native qualification need other evidence.
No terminate, reconnect, SDK dispatch, timeout inference or JSON reconstruction.
"""
from copy import deepcopy
import ctypes
from ctypes import wintypes
import ipaddress
import os
from pathlib import Path
import socket
import threading


class _Row4(ctypes.Structure):
    _fields_ = [(k, wintypes.DWORD) for k in
        ('state', 'local_address', 'local_port', 'remote_address', 'remote_port', 'pid')]


class _Row6(ctypes.Structure):
    _fields_ = [('local_address', ctypes.c_ubyte * 16), ('local_scope', wintypes.DWORD),
        ('local_port', wintypes.DWORD), ('remote_address', ctypes.c_ubyte * 16),
        ('remote_scope', wintypes.DWORD), ('remote_port', wintypes.DWORD),
        ('state', wintypes.DWORD), ('pid', wintypes.DWORD)]


class _Table4(ctypes.Structure):
    _fields_ = [('count', wintypes.DWORD), ('rows', _Row4 * 1)]


class _Table6(ctypes.Structure):
    _fields_ = [('count', wintypes.DWORD), ('rows', _Row6 * 1)]


def _address(value):
    address = ipaddress.ip_address(value)
    address = getattr(address, 'ipv4_mapped', None) or address
    if not address.is_loopback:
        raise ValueError('Native process witness requires actual loopback endpoints')
    return str(address)


def _endpoint(value):
    if (not isinstance(value, tuple) or len(value) not in (2, 4)
            or type(value[1]) is not int or not 1 <= value[1] <= 65535
            or (len(value) == 4 and value[2:] != (0, 0))):
        raise ValueError('Exact unscoped loopback socket endpoint required')
    return [_address(value[0]), value[1]]


def _connection(sock):
    if not isinstance(sock, socket.socket) or sock.type != socket.SOCK_STREAM or sock.fileno() < 0:
        raise ValueError('An actual live TCP socket is required, not endpoint/PID data')
    if sock.family not in (socket.AF_INET, socket.AF_INET6):
        raise ValueError('IPv4/IPv6 TCP connection required')
    return {'family': int(sock.family), 'descriptor': sock.fileno(),
        'client': _endpoint(sock.getsockname()), 'server': _endpoint(sock.getpeername())}


def _decode_table(raw, family):
    """Strict Windows table decoder; no truncated or guessed rows."""
    cls = _Row4 if family == socket.AF_INET else _Row6 if family == socket.AF_INET6 else None
    if cls is None or not isinstance(raw, bytes) or len(raw) < 4:
        raise ValueError('Invalid native TCP table')
    table = _Table4 if family == socket.AF_INET else _Table6
    offset = table.rows.offset
    count = int.from_bytes(raw[:4], 'little'); size = ctypes.sizeof(cls)
    if count > 100000 or offset + count * size != len(raw):
        raise ValueError('Incomplete/oversized native TCP owner table')
    rows = []
    for index in range(count):
        row = cls.from_buffer_copy(raw[offset + index * size:offset + (index + 1) * size])
        # Port is a network-order unsigned short stored in a DWORD.
        if row.local_port > 65535 or row.remote_port > 65535:
            raise ValueError('Invalid native TCP port representation')
        if family == socket.AF_INET:
            local = ipaddress.ip_address(int(row.local_address).to_bytes(4, 'little'))
            remote = ipaddress.ip_address(int(row.remote_address).to_bytes(4, 'little'))
            scopes = [0, 0]
        else:
            local = ipaddress.ip_address(bytes(row.local_address)); remote = ipaddress.ip_address(bytes(row.remote_address))
            scopes = [int(row.local_scope), int(row.remote_scope)]
        local = getattr(local, 'ipv4_mapped', None) or local
        remote = getattr(remote, 'ipv4_mapped', None) or remote
        rows.append({'family': int(family), 'state': int(row.state), 'pid': int(row.pid),
            'local': [str(local), socket.ntohs(row.local_port)],
            'remote': [str(remote), socket.ntohs(row.remote_port)], 'scopes': scopes})
    return rows


class _Windows:
    def __init__(self):
        if os.name != 'nt':
            raise ValueError('Native process witness requires Windows; no PID/socket fallback')
        self.kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        self.ip = ctypes.WinDLL('iphlpapi', use_last_error=True)
        specs = {
            'OpenProcess': ([wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE),
            'CloseHandle': ([wintypes.HANDLE], wintypes.BOOL),
            'WaitForSingleObject': ([wintypes.HANDLE, wintypes.DWORD], wintypes.DWORD),
            'GetProcessId': ([wintypes.HANDLE], wintypes.DWORD),
            'GetProcessTimes': ([wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4, wintypes.BOOL),
            'QueryFullProcessImageNameW': ([wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                ctypes.POINTER(wintypes.DWORD)], wintypes.BOOL),
            'GetExitCodeProcess': ([wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)], wintypes.BOOL)}
        for name, (args, result) in specs.items():
            fn = getattr(self.kernel, name); fn.argtypes = args; fn.restype = result
        self.ip.GetExtendedTcpTable.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD),
            wintypes.BOOL, wintypes.ULONG, ctypes.c_int, wintypes.ULONG]
        self.ip.GetExtendedTcpTable.restype = wintypes.DWORD

    def rows(self):
        result = []
        for family in (socket.AF_INET, socket.AF_INET6):
            size = wintypes.DWORD(0)
            # OWNER_PID_ALL=5; OS may resize between observations, never truncate.
            for _ in range(5):
                if size.value > 8 * 1024 ** 2:
                    raise ValueError('Native TCP table exceeds complete-read budget')
                buffer = ctypes.create_string_buffer(size.value) if size.value else None
                status = self.ip.GetExtendedTcpTable(buffer, ctypes.byref(size), False, family, 5, 0)
                if status == 122:
                    continue
                if status != 0:
                    raise ctypes.WinError(status)
                if buffer is None or size.value > len(buffer):
                    raise ValueError('Native TCP table size changed without a resize result')
                # pdwSize is an estimated allocation size, not an exact record
                # length. dwNumEntries + native ABI offset/stride describe ALL
                # valid rows; unused allocation bytes are not additional rows.
                if size.value < 4:
                    raise ValueError('Native TCP owner table header is incomplete')
                count = int.from_bytes(buffer[:4], 'little')
                table = _Table4 if family == socket.AF_INET else _Table6
                cls = _Row4 if family == socket.AF_INET else _Row6
                used = table.rows.offset + count * ctypes.sizeof(cls)
                if count > 100000 or used > size.value:
                    raise ValueError('Native TCP owner table records are incomplete')
                result.extend(_decode_table(bytes(buffer[:used]), family)); break
            else:
                raise ValueError('Native TCP owner table did not settle for a complete read')
        return result

    def open(self, pid):
        # SYNCHRONIZE + QUERY_LIMITED_INFORMATION only; no terminate/VM rights.
        handle = self.kernel.OpenProcess(0x100000 | 0x1000, False, pid)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        return handle

    def close(self, handle):
        if not self.kernel.CloseHandle(handle):
            raise ctypes.WinError(ctypes.get_last_error())

    def key(self, handle):
        pid = self.kernel.GetProcessId(handle)
        creation, exit_time, kernel, user = (wintypes.FILETIME() for _ in range(4))
        if not pid or not self.kernel.GetProcessTimes(handle, ctypes.byref(creation),
                ctypes.byref(exit_time), ctypes.byref(kernel), ctypes.byref(user)):
            raise ctypes.WinError(ctypes.get_last_error())
        return {'pid': int(pid), 'creation_filetime': (creation.dwHighDateTime << 32) | creation.dwLowDateTime}

    def identity(self, handle):
        key = self.key(handle)
        length = wintypes.DWORD(32768); buffer = ctypes.create_unicode_buffer(length.value)
        if not self.kernel.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(length)):
            raise ctypes.WinError(ctypes.get_last_error())
        return key | {'image_path': buffer.value}

    def signaled(self, handle):
        result = self.kernel.WaitForSingleObject(handle, 0)  # never a blocking wait
        if result == 0:
            return True
        if result == 258:
            return False
        if result == 0xffffffff:
            raise ctypes.WinError(ctypes.get_last_error())
        raise ValueError('Unexpected native process wait result')

    def exit_code(self, handle):
        code = wintypes.DWORD()
        if not self.kernel.GetExitCodeProcess(handle, ctypes.byref(code)):
            raise ctypes.WinError(ctypes.get_last_error())
        return int(code.value)


def _owner(rows, connection):
    matches = [r for r in rows if r['state'] == 5 and r['local'] == connection['server']
        and r['remote'] == connection['client'] and r['scopes'] == [0, 0]]
    if len(matches) != 1 or type(matches[0]['pid']) is not int or matches[0]['pid'] <= 0:
        raise ValueError('Exact established server connection owner is missing or ambiguous')
    return deepcopy(matches[0])


def _image(value):
    if type(value) is not str or not Path(value).is_absolute() or '\x00' in value:
        raise ValueError('Exact runtime-discovered absolute application image required')
    # Win32 case/separator normalization only, not resolution to a new process.
    return os.path.normcase(os.path.normpath(value))


class ConnectedProcessWitness:
    """Original read-only handle; its detached JSON can NEVER recreate authority."""
    def __init__(self, api, handle, identity, connection, row):
        self._api, self._handle = api, handle
        self._lock = threading.RLock()
        self._original = {'schema': 1, 'kind': 'original_connected_process',
            'process': deepcopy(identity), 'connection': deepcopy(connection), 'owner_row': deepcopy(row)}

    @property
    def original(self):
        with self._lock:
            if self._handle is None:
                raise ValueError('Original process witness handle was closed')
            return deepcopy(self._original)

    def observe(self):
        with self._lock:
            if self._handle is None:
                raise ValueError('Cannot reopen/reconstruct a closed native process witness')
            # Query the ORIGINAL handle; PID absence/reuse is irrelevant.
            key = self._api.key(self._handle)
            if key != {k: self._original['process'][k] for k in ('pid', 'creation_filetime')}:
                raise ValueError('Original native process handle identity changed')
            # Image path was bound twice while alive. Windows may refuse that
            # query after exit; the SAME retained kernel handle plus creation
            # identity remain valid, so never reopen the PID or substitute a
            # currently running image to work around a post-exit query error.
            ended = self._api.signaled(self._handle)
            return {'original': deepcopy(self._original), 'original_process_ended': ended,
                'exit_code': self._api.exit_code(self._handle) if ended else None,
                'proof_scope': 'original_process_only', 'helpers_services_qualified': False,
                'native_effects_qualified': False, 'release_authorized': False}

    def require_original_connection(self, sock):
        with self._lock:
            if self._handle is None or self._api.signaled(self._handle):
                raise ValueError('Original connected process is not running')
            before = _connection(sock)
            if before != self._original['connection'] or _owner(self._api.rows(), before) != self._original['owner_row']:
                raise ValueError('Different/reconnected native socket cannot adopt the witness')
            if (self._api.identity(self._handle) != self._original['process']
                    or self._api.signaled(self._handle) or _connection(sock) != before):
                raise ValueError('Native connection/process changed during its readback')
            return deepcopy(self._original)

    def close(self):
        with self._lock:
            if self._handle is not None:
                self._api.close(self._handle); self._handle = None


def capture_connected_process(sock, *, expected_image_path):
    """Fixed coordinator use before SDK; never accepts a PID or terminal report."""
    expected = _image(expected_image_path); api = _Windows(); connection = _connection(sock)
    row = _owner(api.rows(), connection); handle = api.open(row['pid'])
    try:
        identity = api.identity(handle)
        if identity['pid'] != row['pid'] or _image(identity['image_path']) != expected or api.signaled(handle):
            raise ValueError('Socket owner is not the runtime-discovered running application')
        if (_connection(sock) != connection or _owner(api.rows(), connection) != row
                or api.identity(handle) != identity or api.signaled(handle)):
            raise ValueError('Socket/process identity changed while capturing its original handle')
        return ConnectedProcessWitness(api, handle, identity, connection, row)
    except BaseException:
        api.close(handle)
        raise
