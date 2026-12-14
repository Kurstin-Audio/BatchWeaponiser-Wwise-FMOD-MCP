"""Internal Windows removal of an authenticated owned creation, never a tree.

The batch recovery caller must prove this path was absent before its CREATE_NEW,
bind the resulting receipt to an independent recovery Token and provide guards.
Matching bytes alone are not ownership. No public MCP deletion endpoint exists.
"""
from contextlib import ExitStack
from copy import deepcopy
import ctypes
from ctypes import wintypes
import os

from batchweaponiser.fmod.fmod_exclusive_directory import _require_empty
from batchweaponiser.fmod.fmod_exclusive_file import _Information, _Windows, _matches, _path, _snapshot
from batchweaponiser.fmod.fmod_source_sync import MAX_BYTES, _chain, _plain, _stamp
from batchweaponiser.fmod.fmod_source_sync_delta import _file, _identity


class OwnedRemovalError(ValueError):
    def __init__(self, details):
        super().__init__("owned creation removal failed at " + (details["failure_phase"] or details["phase"]))
        self.details = deepcopy(details)


class _RemovalWindows(_Windows):
    def __init__(self):
        super().__init__()
        self.kernel.SetFileInformationByHandle.argtypes = [wintypes.HANDLE, ctypes.c_int,
            ctypes.c_void_p, wintypes.DWORD]
        self.kernel.SetFileInformationByHandle.restype = wintypes.BOOL

    def open_removal(self, path, directory):
        # OPEN_EXISTING + DELETE; NOT DELETE_ON_CLOSE. No mutation until every
        # check and the durable intent have succeeded on this exact handle.
        handle = self.kernel.CreateFileW(str(path), 0x10000 | (0x80 if directory else 0x80000000),
            3 if directory else 0, None, 3, 0x00200000 | (0x02000000 if directory else 0x80), None)
        if handle == ctypes.c_void_p(-1).value: raise ctypes.WinError(ctypes.get_last_error())
        try:
            self.check_type(handle, directory)
            return handle
        except BaseException:
            self.close(handle); raise

    def check_type(self, handle, directory):
        info = _Information()
        if not self.kernel.GetFileInformationByHandle(handle, ctypes.byref(info)):
            raise ctypes.WinError(ctypes.get_last_error())
        if info.attributes & 0x400 or bool(info.attributes & 0x10) != directory or (not directory and info.links != 1):
            raise ValueError("owned removal refuses aliases, wrong types and hard links")

    def mark_removal(self, handle):
        # FILE_DISPOSITION_INFO uses a one-byte BOOLEAN. The kernel rejects a
        # non-empty directory, even if a child arrived after our empty check.
        value = ctypes.c_ubyte(1)
        if not self.kernel.SetFileInformationByHandle(handle, 4, ctypes.byref(value), ctypes.sizeof(value)):
            raise ctypes.WinError(ctypes.get_last_error())


def remove_owned_creation(target_path, created_identity, expected_current, *, directory,
                          expected_parent_identity, record_phase,
                          safety_backup_path=None, safety_backup_observation=None):
    """Remove one owned WAV/AMB or empty directory; never recursively delete.

    created_identity is authenticated by the caller from the original CREATE_NEW
    receipt. expected_current is independently projected by that same recovery
    batch (directory timestamps may have changed as its children were removed).
    Files require a verified byte-for-byte safety backup. No retry/rollback after
    handle release; a new object at the path is preserved and reported uncertain.
    Cancellation preserves its original signal with a finalized typed report;
    it does not authorize another removal or reverse an already marked handle.
    """
    report = {"ok": False, "phase": "validate", "failure_phase": None, "target": target_path,
        "directory": directory, "error": None, "failure_details": None, "before_under_lock": None,
        "removal_marked_under_lock": False, "owned_path_absent_after_close": False,
        "writes_may_have_applied": False, "state_uncertain": False, "target_handle_may_be_open": False,
        "close_error": None, "report_errors": [], "rollback_confirmed": False,
        "public_apply_supported": False, "studio_verified": False}
    stack, handle, descriptor = ExitStack(), None, None
    interrupted = None
    def capture_failure(exc, phase):
        nonlocal interrupted
        if not isinstance(exc, Exception) and interrupted is None:
            interrupted = exc
        report["ok"] = False
        if report["failure_phase"] is None: report["failure_phase"] = phase
        if report["error"] is None:
            report["error"] = {"type": type(exc).__name__, "message": str(exc)}
            report["failure_details"] = deepcopy(getattr(exc, "details", None))
    try:
        try:
            if type(directory) is not bool or not callable(record_phase):
                raise ValueError("exact creation kind and durable recorder are mandatory")
            created = deepcopy(_identity(created_identity, directory=directory))
            expected = deepcopy(_identity(expected_current, directory=True) if directory else _file(expected_current))
            identity = expected if directory else expected["identity"]
            if created[:3] != identity[:3] or (not directory and created[6:] != identity[6:]):
                raise ValueError("current receipt does not retain the original created identity/mode")
            parent = deepcopy(_identity(expected_parent_identity, directory=True))
            target = _path(target_path); api = _RemovalWindows(); api.require_fixed_drive(target)
            backup = None
            if directory:
                if safety_backup_path is not None or safety_backup_observation is not None:
                    raise ValueError("empty directory removal has no file backup")
            else:
                if target.suffix.lower() not in {".wav", ".amb"} or expected["size"] > MAX_BYTES:
                    raise ValueError("owned file removal only supports bounded WAV/AMB creations")
                backup = _path(safety_backup_path)
                if backup == target: raise ValueError("safety backup must be a separate file")
                backup_expected = deepcopy(_file(safety_backup_observation))
                if backup_expected["size"] != expected["size"] or backup_expected["sha256"] != expected["sha256"]:
                    raise ValueError("safety backup must preserve the exact owned bytes")
                api.require_fixed_drive(backup)
            ancestors = {p for path in [target] + ([backup] if backup else []) for p in (path.parent, *path.parent.parents)}
            for ancestor in sorted(ancestors, key=lambda p: (len(p.parts), str(p))):
                before = _chain(ancestor)
                pinned = api.open(ancestor, directory=True); stack.callback(api.close, pinned)
                if _chain(ancestor) != before: raise ValueError("removal ancestor changed while pinning")

            def emit(phase, **values):
                report["phase"] = phase
                record_phase({"phase": phase, "target": str(target), "directory": directory, **deepcopy(values)})

            def check_parent():
                if list(_stamp(_plain(target.parent, directory=True))) != parent:
                    raise ValueError("parent no longer matches the reviewed removal state")

            check_parent()
            backup_fd = backup_locked = None
            if backup:
                backup_fd = api.descriptor(backup, write=False); stack.callback(os.close, backup_fd)
                backup_locked = _snapshot(backup_fd, backup_expected["size"])
                if not _matches(backup_locked, backup_expected): raise ValueError("safety backup changed before removal")
            emit("remove_open_intent", created_identity=created, expected_current=expected)
            check_parent()
            handle = api.open_removal(target, directory)
            if not directory:
                import msvcrt
                # Transfer ownership to the CRT fd; close exactly once below.
                descriptor = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY | os.O_NOINHERIT)
            def observe():
                api.check_type(handle, directory)
                stamp = list(_stamp(_plain(target, directory=directory)))
                if stamp != identity: raise ValueError("path metadata no longer matches the exact owned receipt")
                if directory:
                    _require_empty(target)
                    return stamp
                value = _snapshot(descriptor, expected["size"])
                if not _matches(value, expected): raise ValueError("owned file content or identity changed")
                return value
            initial = observe(); report["before_under_lock"] = deepcopy(initial)
            emit("remove_intent_under_lock", observation=initial)
            check_parent()
            if observe() != initial: raise ValueError("owned creation changed during durable removal intent")
            if backup_fd is not None and _snapshot(backup_fd, backup_expected["size"]) != backup_locked:
                raise ValueError("safety backup changed during removal intent")
            report["phase"] = "mark_removal"
            report["writes_may_have_applied"] = True
            api.mark_removal(handle)
            report["removal_marked_under_lock"] = True
            emit("removal_marked_under_lock")
        except BaseException as exc:
            capture_failure(exc, report["phase"])
        finally:
            if handle is not None:
                try:
                    if descriptor is not None: os.close(descriptor)
                    else: api.close(handle)
                    handle = descriptor = None
                except BaseException as exc:
                    report["close_error"] = str(exc)
                    capture_failure(exc, "close_target")
            if report["removal_marked_under_lock"] and handle is None:
                try:
                    target.lstat()
                except FileNotFoundError:
                    report["owned_path_absent_after_close"] = True
                except BaseException as exc:
                    report["report_errors"].append("absence check: " + str(exc))
                    capture_failure(exc, "verify_absence")
                else:
                    report["report_errors"].append("path exists after removal; preserve it without a path-based retry")
            if report["failure_phase"] is None and report["owned_path_absent_after_close"]:
                report.update(ok=True, phase="complete")
            elif report["failure_phase"] is None:
                report["failure_phase"] = "verify_absence"
    finally:
        try: stack.close()
        except BaseException as exc:
            report["report_errors"].append("ancestor/backup close: " + str(exc))
            report.update(ok=False, state_uncertain=True)
            capture_failure(exc, "close_ancestors")
        report["target_handle_may_be_open"] = handle is not None
        if not report["ok"]:
            report["state_uncertain"] = report["state_uncertain"] or report["writes_may_have_applied"] or handle is not None
        if callable(record_phase):
            try: record_phase({"phase": "final_report", "report": deepcopy(report)})
            except BaseException as exc:
                report["report_errors"].append(str(exc))
                report.update(ok=False, state_uncertain=(report["state_uncertain"]
                    or report["writes_may_have_applied"] or handle is not None))
                capture_failure(exc, "persist_final_report")
    if interrupted is not None: raise interrupted from OwnedRemovalError(report)
    if not report["ok"]: raise OwnedRemovalError(report)
    return report
