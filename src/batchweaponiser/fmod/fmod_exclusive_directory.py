"""Internal Windows single-directory primitive; not a public sync executor.

Caller supplies authenticated scope/Token, project/Metadata guards and durable
logging. Creation returns the owning handle atomically. Failure recovery uses
only that handle, only while held, and never recursively removes contents.
"""
from __future__ import annotations

from contextlib import ExitStack
from copy import deepcopy
import ctypes
from ctypes import wintypes
import os
from typing import Callable

from batchweaponiser.fmod.fmod_exclusive_file import _Information, _Windows, _path, _reported_stack
from batchweaponiser.fmod.fmod_source_sync import _chain, _plain, _stamp
from batchweaponiser.fmod.fmod_source_sync_delta import _identity


class ExclusiveDirectoryError(ValueError):
    def __init__(self, details: dict):
        super().__init__("exclusive directory operation failed at " + (details["failure_phase"] or details["phase"]))
        self.details = deepcopy(details)


class _UnicodeString(ctypes.Structure):
    _fields_ = [("length", wintypes.USHORT), ("maximum_length", wintypes.USHORT),
                ("buffer", wintypes.LPWSTR)]


class _ObjectAttributes(ctypes.Structure):
    _fields_ = [("length", wintypes.ULONG), ("root", wintypes.HANDLE),
                ("name", ctypes.POINTER(_UnicodeString)), ("attributes", wintypes.ULONG),
                ("security", ctypes.c_void_p), ("quality", ctypes.c_void_p)]


class _IoStatus(ctypes.Structure):
    # The first native union is pointer-sized (NTSTATUS / PVOID).
    _fields_ = [("status_or_pointer", ctypes.c_void_p), ("information", ctypes.c_size_t)]


class _DirectoryWindows(_Windows):
    def __init__(self):
        super().__init__()
        self.native = ctypes.WinDLL("ntdll", use_last_error=True)
        self.native.NtCreateFile.argtypes = [ctypes.POINTER(wintypes.HANDLE), wintypes.ULONG,
            ctypes.POINTER(_ObjectAttributes), ctypes.POINTER(_IoStatus), ctypes.c_void_p,
            wintypes.ULONG, wintypes.ULONG, wintypes.ULONG, wintypes.ULONG, ctypes.c_void_p, wintypes.ULONG]
        self.native.NtCreateFile.restype = ctypes.c_int32
        self.native.RtlNtStatusToDosError.argtypes = [ctypes.c_int32]
        self.native.RtlNtStatusToDosError.restype = wintypes.ULONG
        self.kernel.SetFileInformationByHandle.argtypes = [wintypes.HANDLE, ctypes.c_int,
            ctypes.c_void_p, wintypes.DWORD]
        self.kernel.SetFileInformationByHandle.restype = wintypes.BOOL

    def create_directory(self, parent_handle, name):
        # Constants from Windows SDK winternl.h. FILE_CREATE (2), NOT OPEN_IF.
        buffer = ctypes.create_unicode_buffer(name)
        size = len(name.encode("utf-16-le"))
        if size + 2 > 65535: raise ValueError("directory component exceeds UNICODE_STRING bound")
        string = _UnicodeString(size, size + 2, ctypes.cast(buffer, wintypes.LPWSTR))
        attributes = _ObjectAttributes(ctypes.sizeof(_ObjectAttributes), parent_handle,
            ctypes.pointer(string), 0x40, None, None)  # OBJ_CASE_INSENSITIVE
        handle = wintypes.HANDLE(); status = _IoStatus()
        code = self.native.NtCreateFile(ctypes.byref(handle), 0x10000 | 0x100000 | 0x80,
            ctypes.byref(attributes), ctypes.byref(status), None, 0x10, 3, 2, 0x01 | 0x20, None, 0)
        # DELETE | SYNCHRONIZE | READ_ATTRIBUTES; share READ/WRITE but not DELETE;
        # DIRECTORY_FILE | SYNCHRONOUS_IO_NONALERT. No delete-on-close default.
        if code < 0: raise ctypes.WinError(self.native.RtlNtStatusToDosError(code))
        return handle.value

    def mark_empty_directory_for_removal(self, handle):
        # FILE_DISPOSITION_INFO contains BOOLEAN (one byte), not Win32 BOOL.
        delete = ctypes.c_ubyte(1)
        if not self.kernel.SetFileInformationByHandle(handle, 4, ctypes.byref(delete), ctypes.sizeof(delete)):
            raise ctypes.WinError(ctypes.get_last_error())

    def observe(self, handle, path):
        info = _Information()
        if not self.kernel.GetFileInformationByHandle(handle, ctypes.byref(info)):
            raise ctypes.WinError(ctypes.get_last_error())
        if info.attributes & 0x400 or not info.attributes & 0x10:
            raise ValueError("owned directory has unexpected type/reparse attributes")
        # The handle prevents rename/deletion. Do not treat the legacy 64-bit
        # BY_HANDLE_FILE_INFORMATION file index as a universal file identity.
        return list(_stamp(_plain(path, directory=True)))


def _require_empty(path):
    with os.scandir(path) as children:
        if next(children, None) is not None:
            raise ValueError("owned directory contains content; preserve it without recursive cleanup")


def create_exclusive_directory(target_path: str, *, expected_parent_identity: list[str],
                               record_phase: Callable[[dict], None]) -> dict:
    """Create one missing leaf under an existing pinned parent, not a mkdir tree.

    An error before handle release may remove this exact newly-created empty
    directory. After release there is no path-based automatic recovery. Parent
    timestamps are not restored; even an empty removal is NOT full rollback.
    """
    result = {"ok": False, "phase": "validate", "target": target_path, "error": None,
        "failure_phase": None, "operation_error": None, "interruption": None, "writes_may_have_applied": False,
        "state_uncertain": False, "target_handle_may_be_open": False,
        "created_identity": None, "after_close_identity": None,
        "removal_marked_under_lock": False, "owned_directory_absent_after_close": False,
        "recovery_errors": [], "report_errors": [], "rollback_confirmed": False,
        "public_apply_supported": False, "studio_verified": False}
    handle = None
    interrupted = None
    def capture_failure(exc, phase):
        nonlocal interrupted
        if exc is None: return
        phase = phase or result["phase"]
        result["ok"] = False
        if result["failure_phase"] is None: result["failure_phase"] = phase
        if result["error"] is None:
            result["error"] = {"type": type(exc).__name__, "message": str(exc)}
        if not isinstance(exc, Exception) and interrupted is None:
            interrupted = exc
            result["interruption"] = {"phase": phase, "type": type(exc).__name__, "message": str(exc)}
        if phase == "close_ancestors": result["report_errors"].append("ancestor close: " + str(exc))
    try:
        api = _DirectoryWindows()
        if not callable(record_phase): raise ValueError("durable phase recorder is mandatory")
        expected_parent_identity = deepcopy(_identity(expected_parent_identity, directory=True))
        target = _path(target_path)
        api.require_fixed_drive(target)

        def emit(phase, **details):
            result["phase"] = phase
            record_phase({"phase": phase, "target": str(target), **deepcopy(details)})

        with _reported_stack(ExitStack(), capture_failure) as stack:
            parent_handle = None
            for parent in reversed((target.parent, *target.parent.parents)):
                before = _chain(parent)
                pinned = api.open(parent, directory=True)
                stack.callback(api.close, pinned)
                if _chain(parent) != before: raise ValueError("ancestor changed while pinning parent")
                parent_handle = pinned
            if list(_stamp(_plain(target.parent, directory=True))) != expected_parent_identity:
                raise ValueError("parent differs from reviewed pre-write identity")
            emit("create_intent", expected_parent_identity=expected_parent_identity)
            if list(_stamp(_plain(target.parent, directory=True))) != expected_parent_identity:
                raise ValueError("parent changed after intent; no directory creation allowed")
            result["phase"] = "create_directory"
            result["writes_may_have_applied"] = True
            handle = api.create_directory(parent_handle, target.name)
            try:
                result["phase"] = "observe_created_directory"
                result["created_identity"] = api.observe(handle, target)
                _require_empty(target)
                emit("created_under_lock", identity=result["created_identity"])
                if api.observe(handle, target) != result["created_identity"]:
                    raise ValueError("new directory metadata changed while recording creation")
                _require_empty(target)
            except Exception as exc:
                capture_failure(exc, None)
                result["failure_phase"] = result["phase"]
                result["operation_error"] = {"type": type(exc).__name__, "message": str(exc)}
                try:
                    try: emit("remove_empty_intent_under_lock")
                    except BaseException as log_error:
                        capture_failure(log_error, None)
                        if not isinstance(log_error, Exception): raise
                        result["report_errors"].append(str(log_error))
                    api.observe(handle, target)
                    _require_empty(target)
                    # Empty check alone is not the safety boundary: the kernel
                    # disposition request refuses a concurrently populated dir.
                    api.mark_empty_directory_for_removal(handle)
                    result["removal_marked_under_lock"] = True
                    emit("removal_marked_under_lock")
                except BaseException as recovery_error:
                    capture_failure(recovery_error, None)
                    if not isinstance(recovery_error, Exception): raise
                    result["recovery_errors"].append(str(recovery_error))
                raise
            except BaseException as exc:
                # Record cancellation without entering automatic removal.
                capture_failure(exc, None)
                raise
            finally:
                result["phase"] = "close_target"
                try: api.close(handle)
                except BaseException as exc:
                    capture_failure(exc, "close_target")
                    result["recovery_errors"].append("target close: " + str(exc))
                    raise
                handle = None
                if result["removal_marked_under_lock"]:
                    try: target.lstat()
                    except FileNotFoundError: result["owned_directory_absent_after_close"] = True
                    except Exception as exc: result["recovery_errors"].append(str(exc))
                    else: result["recovery_errors"].append("path remains after owned-handle closure; no path-based deletion")
            result["phase"] = "readback_after_close"
            result["after_close_identity"] = list(_stamp(_plain(target, directory=True)))
            if result["after_close_identity"] != result["created_identity"]:
                raise ValueError("directory changed after handle release; no automatic path recovery")
            _require_empty(target)
            emit("complete", identity=result["after_close_identity"])
            result.update(ok=True, phase="complete")
    except BaseException as exc:
        capture_failure(exc, None)
        result["state_uncertain"] = result["writes_may_have_applied"] or handle is not None
    finally:
        result["target_handle_may_be_open"] = handle is not None
        if callable(record_phase):
            try: record_phase({"phase": "final_report", "report": deepcopy(result)})
            except BaseException as exc:
                result["report_errors"].append(str(exc))
                capture_failure(exc, "persist_final_report")
                result.update(ok=False, state_uncertain=result["writes_may_have_applied"] or handle is not None)
    if interrupted is not None: raise interrupted from ExclusiveDirectoryError(result)
    if not result["ok"]: raise ExclusiveDirectoryError(result)
    return result
