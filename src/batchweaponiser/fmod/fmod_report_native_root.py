"""Fixed fresh root lookup for an already pinned private report namespace.

This is not an ancestor proof, permission or cache. The caller must retain its
initial full chain and query EVERY original ancestor handle before each call.
No file bytes, Token, handles or successful observations are retained here.
"""
import os
from pathlib import Path
import sys
from types import FunctionType

from batchweaponiser.fmod import fmod_source_sync as source
from batchweaponiser.fmod.fmod_source_sync import _plain,_stamp


def require_root(path,expected):
    entry,code=_ENTRY
    if implementation is not entry or entry.__code__ is not code:
        raise ValueError('Original private report root implementation entry changed')
    entry()
    if (os.name!='nt' or sys.implementation.name!='cpython' or sys.version_info[:2]!=(3,12)
            or sys.byteorder!='little' or type(path) is not _PATH
            or not path.is_absolute() or '..' in path.parts
            or type(expected) is not tuple or len(expected)!=4
            or any(type(value) is not str for value in expected)):
        raise ValueError('Exact qualified original private report root required')
    stamp=_stamp(_plain(path,directory=True))
    if stamp[:3]+stamp[6:]!=expected:
        raise ValueError('Fresh report root lookup differs from original pinned namespace')
    entry()


def implementation():
    """Fresh complete code/helper binding only; never a successful lookup."""
    if (_BINDINGS is not _BINDING_PIN[0] or source is not _SOURCE
            or source._plain is not _plain or source._stamp is not _stamp
            or Path is not _PATH_CLASS or type(Path()) is not _PATH):
        raise ValueError('Original private report root helpers changed')
    for name,function,code,defaults,kwdefaults in _BINDINGS:
        if (globals().get(name) is not function or type(function) is not FunctionType
                or function.__code__ is not code or function.__defaults__ is not defaults
                or function.__kwdefaults__ is not kwdefaults):
            raise ValueError('Original private report root code/defaults changed')
    return _BINDINGS


_PATH_CLASS=Path;_PATH=type(Path());_SOURCE=source
_BINDINGS=tuple((function.__name__,function,function.__code__,function.__defaults__,function.__kwdefaults__)
    for function in (implementation,require_root,_plain,_stamp))
_BINDING_PIN=(_BINDINGS,)
_ENTRY=implementation,implementation.__code__
