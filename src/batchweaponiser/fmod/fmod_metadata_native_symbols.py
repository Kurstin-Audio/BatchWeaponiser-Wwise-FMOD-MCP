"""Private Metadata Win32 symbols only; never handles, bytes or authority.

The shared Windows loader is untouched. A single process table avoids ctypes
DLL/CFuncPtr cycles per complete read. Every use rechecks the actual bindings.
"""
import ctypes
from ctypes import wintypes
import os

from batchweaponiser.fmod.fmod_exclusive_file import _Windows, _Information


class _Kernel:
    def __init__(self):
        self.library = ctypes.WinDLL('kernel32', use_last_error=True)
        signatures = (
            ('CreateFileW', (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE), wintypes.HANDLE),
            ('CloseHandle', (wintypes.HANDLE,), wintypes.BOOL),
            ('GetFileInformationByHandle', (wintypes.HANDLE, ctypes.POINTER(_Information)), wintypes.BOOL),
            ('GetDriveTypeW', (wintypes.LPCWSTR,), wintypes.UINT),
            ('GetFileInformationByHandleEx', (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD), wintypes.BOOL),
        )
        rows = []
        for name, arguments, result in signatures:
            function = self.library[name]
            function.argtypes = list(arguments); function.restype = result
            setattr(self, name, function)
            rows.append((name, function, arguments, result, function._flags_))
        self.bindings = tuple(rows)


_KERNEL = _Kernel() if os.name == 'nt' else None
_ROOTS = (_KERNEL, None if _KERNEL is None else _KERNEL.library,
          None if _KERNEL is None else _KERNEL.bindings)
_ROOTS_IDENTITY = (_ROOTS,)


def require(kernel):
    # Static own storage: replaced descriptors must not execute. No successful
    # result survives this call, and ALL signatures are read again each time.
    if (type(_ROOTS) is not tuple or _ROOTS is not _ROOTS_IDENTITY[0]
            or kernel is not _KERNEL or kernel is not _ROOTS[0]
            or type(kernel) is not _ORIGINAL_KERNEL_TYPE):
        raise ValueError('Original private Metadata native symbol root changed')
    fields = object.__getattribute__(kernel, '__dict__')
    if fields.get('library') is not _ROOTS[1] or fields.get('bindings') is not _ROOTS[2]:
        raise ValueError('Original private Metadata native symbol storage changed')
    for name, function, arguments, result, flags in _ROOTS[2]:
        if (fields.get(name) is not function or tuple(function.argtypes) != arguments
                or function.restype is not result or function._flags_ != flags):
            raise ValueError('Original private Metadata native symbol binding changed')
    if _FUNCTIONS is not _FUNCTIONS_IDENTITY[0]:
        raise ValueError('Original private Metadata implementation table changed')
    for owner, name, function, code in _FUNCTIONS:
        if type.__getattribute__(owner, '__dict__').get(name) is not function or function.__code__ is not code:
            raise ValueError('Original private Metadata Windows delegate changed')
    if (MetadataWindows is not _ORIGINAL_WINDOWS_TYPE or type(MetadataWindows) is not type
            or _Kernel is not _ORIGINAL_KERNEL_TYPE or type(_Kernel) is not type):
        raise ValueError('Original private Metadata native class changed')
    if _CLASS_FIELDS is not _CLASS_FIELDS_IDENTITY[0]:
        raise ValueError('Original private Metadata native class storage changed')
    for owner, names in _CLASS_FIELDS:
        fields = type.__getattribute__(owner, '__dict__')
        if fields.keys() != names:
            raise ValueError('Original private Metadata native class storage changed')
        bases = type.__getattribute__(owner, '__bases__')
        expected_base = _Windows if owner is MetadataWindows else object
        if len(bases) != 1 or bases[0] is not expected_base:
            raise ValueError('Original private Metadata native bases changed')
        if any(name in fields for name in ('__new__', '__getattribute__', '__getattr__', '__setattr__', '__delattr__', 'kernel')):
            raise ValueError('Original private Metadata native class storage changed')


class MetadataWindows(_Windows):
    def __init__(self):
        if os.name != 'nt': raise ValueError('Original Windows Metadata symbols required')
        require(_KERNEL)
        self.kernel = _KERNEL
        # Like the original _Capture implementation table, capture the actual
        # shared delegates at acquisition. Do not change the shared loader or
        # bypass its fault paths. A later change must fail even during close.
        self.delegates = tuple((name, getattr(_Windows, name), getattr(_Windows, name).__code__)
            for name in ('require_fixed_drive', 'open', 'close'))
        self.original_delegates = self.delegates

    def check(self):
        require(self.kernel)
        if self.delegates is not self.original_delegates:
            raise ValueError('Private Metadata Windows delegates changed')
        for name, function, code in self.delegates:
            if type.__getattribute__(_Windows, '__dict__').get(name) is not function or function.__code__ is not code:
                raise ValueError('Private Metadata Windows delegates changed')

    def require_fixed_drive(self, path):
        self.check()
        return _Windows.require_fixed_drive(self, path)

    def open(self, path, *, directory=False, write=False, create=False):
        if write is not False or create is not False:
            raise ValueError('Private Metadata symbols are read-only')
        self.check()
        return _Windows.open(self, path, directory=directory, write=False, create=False)

    def close(self, handle):
        self.check()
        return _Windows.close(self, handle)


_ORIGINAL_KERNEL_TYPE = _Kernel
_ORIGINAL_WINDOWS_TYPE = MetadataWindows
_FUNCTIONS = tuple((owner, name, getattr(owner, name), getattr(owner, name).__code__)
    for owner, names in ((MetadataWindows, ('__init__', 'check', 'require_fixed_drive', 'open', 'close')),)
    for name in names)
_FUNCTIONS_IDENTITY = (_FUNCTIONS,)
_CLASS_FIELDS = tuple((owner, frozenset(type.__getattribute__(owner, '__dict__')))
    for owner in (MetadataWindows, _Kernel))
_CLASS_FIELDS_IDENTITY = (_CLASS_FIELDS,)
