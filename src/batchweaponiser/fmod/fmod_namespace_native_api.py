"""Private fixed readonly INFO symbols for existing pinned namespaces.

No handle/path/identity/result cache or resource ownership. The original info
parser still executes all three native queries for every supplied held handle.
"""
import ctypes
from ctypes import wintypes
import os
from types import ModuleType

from batchweaponiser.fmod import fmod_private_native_tree as native


class _InfoKernel:
    def __init__(self):
        self.library = ctypes.WinDLL('kernel32', use_last_error=True)
        self.GetFileInformationByHandleEx = self.library['GetFileInformationByHandleEx']
        self.GetFileInformationByHandleEx.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        self.GetFileInformationByHandleEx.restype = wintypes.BOOL
        function = self.GetFileInformationByHandleEx
        self.binding = (function, tuple(function.argtypes), function.restype, function._flags_)

    def require(self):
        if (type(_SYMBOL_ROOTS) is not tuple or _SYMBOL_ROOTS is not _SYMBOL_ROOTS_IDENTITY[0]
                or type(self) is not _KERNEL_TYPE or self is not _SYMBOL_ROOTS[0] or self is not _ORIGINAL_KERNEL
                or self.library is not _SYMBOL_ROOTS[1] or self.library is not _KERNEL_LIBRARY
                or self.binding is not _SYMBOL_ROOTS[2] or self.binding is not _KERNEL_BINDING):
            raise ValueError('Original readonly namespace native table changed')
        function, arguments, result, flags = self.binding
        if (self.GetFileInformationByHandleEx is not function or tuple(function.argtypes) != arguments
                or function.restype is not result or function._flags_ != flags):
            raise ValueError('Original readonly namespace native signature changed')


_KERNEL = _InfoKernel() if os.name == 'nt' else None
_ORIGINAL_KERNEL = _KERNEL
_KERNEL_LIBRARY = _KERNEL.library if _KERNEL is not None else None
_KERNEL_BINDING = _KERNEL.binding if _KERNEL is not None else None
_SYMBOL_ROOTS = (_KERNEL, _KERNEL_LIBRARY, _KERNEL_BINDING)
_SYMBOL_ROOTS_IDENTITY = (_SYMBOL_ROOTS,)
_ORIGINAL_INFO = native._Api.info
_ORIGINAL_QUERY = native._Api.query


def _require_functions():
    if _FUNCTIONS is not _FUNCTIONS_IDENTITY[0]:
        raise ValueError('Original readonly namespace native implementation table changed')
    previous_owner = None
    for owner, name, function, code in _FUNCTIONS:
        # Static own dictionaries: a substituted descriptor never executes.
        # A module/class own dictionary cannot be reassigned by Python. Keep
        # only this call's LIVE mapping for adjacent entries of the same owner;
        # still check its type and read EVERY current member/code on each row.
        # No member value, permission or successful check is cached.
        if type(owner) is ModuleType:
            if owner is not previous_owner:
                current_fields = ModuleType.__getattribute__(owner, '__dict__')
        elif type(owner) is type:
            if owner is not previous_owner:
                current_fields = type.__getattribute__(owner, '__dict__')
        else:
            raise ValueError('Original readonly namespace native implementation owner changed')
        current = current_fields.get(name)
        previous_owner = owner
        if current is not function or function.__code__ is not code:
            raise ValueError('Original readonly namespace native implementation changed')
    if _ORIGINAL_INFO is not _FUNCTIONS[-2][2] or _ORIGINAL_QUERY is not _FUNCTIONS[-1][2]:
        raise ValueError('Original readonly namespace native delegates changed')
    if (NamespaceInfoApi is not _API_TYPE or type(NamespaceInfoApi) is not type
            or _InfoKernel is not _KERNEL_TYPE or type(_InfoKernel) is not type):
        raise ValueError('Original readonly namespace native API type changed')
    for cls in (NamespaceInfoApi, _InfoKernel):
        fields = type.__getattribute__(cls, '__dict__')
        bases = type.__getattribute__(cls, '__bases__')
        # Same ordered/short-circuited checks, no generator on this hot path.
        # Do not enumerate arbitrary keys or call foreign descriptors.
        if (len(bases) != 1 or bases[0] is not object
                or '__new__' in fields or '__getattribute__' in fields or '__getattr__' in fields
                or '__setattr__' in fields or '__delattr__' in fields or 'kernel' in fields):
            raise ValueError('Original readonly namespace native class storage changed')


class NamespaceInfoApi:
    """Only info/query, deliberately no file/open/listing/close/windows API."""
    def __init__(self):
        _require_functions()
        if os.name != 'nt' or _KERNEL is not _ORIGINAL_KERNEL or _KERNEL is None:
            raise ValueError('Original Windows readonly namespace symbols required')
        _InfoKernel.require(_KERNEL)
        self.kernel = _KERNEL

    def info(self, handle):
        _require_functions()
        return _ORIGINAL_INFO(self, handle)

    def query(self, handle, kind, value):
        _require_functions()
        if self.kernel is not _ORIGINAL_KERNEL or self.kernel is not _KERNEL:
            raise ValueError('Original readonly namespace native receiver changed')
        _InfoKernel.require(self.kernel)
        if (type(handle) is not int or type(kind) is not int
                or not ((kind == 18 and type(value) is native._Id)
                        or (kind == 0 and type(value) is native._Basic)
                        or (kind == 1 and type(value) is native._Standard))):
            raise ValueError('Only original readonly identity/basic/standard queries allowed')
        return _ORIGINAL_QUERY(self, handle, kind, value)


def implementation():
    _require_functions()
    if os.name == 'nt':
        _InfoKernel.require(_KERNEL)
    elif any(value is not None for value in (_KERNEL, _ORIGINAL_KERNEL, _KERNEL_LIBRARY, _KERNEL_BINDING)):
        raise ValueError('Unqualified platform cannot retain native namespace symbols')
    return tuple((function, code) for _, _, function, code in _FUNCTIONS) + (
        ('readonly_info_symbol_roots', id(_KERNEL), id(_ORIGINAL_KERNEL),
         id(_KERNEL_LIBRARY), id(_KERNEL_BINDING), id(_SYMBOL_ROOTS)),)


def make_api():
    _require_functions()
    return NamespaceInfoApi()


import sys as _sys
_SELF = _sys.modules[__name__]
_API_TYPE = NamespaceInfoApi
_KERNEL_TYPE = _InfoKernel
_FUNCTIONS = tuple((owner, name, getattr(owner, name), getattr(owner, name).__code__)
    for owner, names in ((_SELF, ('_require_functions', 'implementation', 'make_api')),
        (_InfoKernel, ('__init__', 'require')), (NamespaceInfoApi, ('__init__', 'info', 'query')),
        (native._Api, ('info', 'query'))) for name in names)
_FUNCTIONS_IDENTITY = (_FUNCTIONS,)
