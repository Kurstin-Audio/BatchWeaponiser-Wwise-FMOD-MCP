"""Windows-only internal file primitive for the future source-sync executor.

Not an MCP entry point. Caller must supply authenticated scope/Token, verified
backup, project lock, Metadata/Studio consumer guards and durable phase logging.
No os.replace fallback: OPEN_EXISTING locks the original file without truncation,
then verifies its identity/content before rewriting through that same handle.
"""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
from copy import deepcopy
import copyreg
import ctypes
from ctypes import wintypes
import hashlib
import os
from pathlib import Path
from typing import Any, Callable

from batchweaponiser.fmod.fmod_source_sync import MAX_BYTES, _chain, _plain, _read_file, _root, _stamp
from batchweaponiser.fmod.fmod_source_sync_authorization import _relative
from batchweaponiser.fmod.fmod_source_sync_delta import _file, _identity


class ExclusiveWriteError(ValueError):
    def __init__(self, details: dict):
        super().__init__("exclusive file operation failed at " + (details["failure_phase"] or details["phase"]))
        self.details = deepcopy(details)


@contextmanager
def _reported_stack(stack, capture_failure):
    """Preserve a body's control signal before ancillary close can replace it."""
    try:
        yield stack
    except BaseException as exc:
        capture_failure(exc, None)
        raise
    finally:
        try: stack.close()
        except BaseException as exc:
            capture_failure(exc, "close_ancestors")
            raise


class _Information(ctypes.Structure):
    _fields_ = [("attributes", wintypes.DWORD), ("creation", wintypes.FILETIME),
        ("access", wintypes.FILETIME), ("write", wintypes.FILETIME),
        ("volume", wintypes.DWORD), ("size_high", wintypes.DWORD), ("size_low", wintypes.DWORD),
        ("links", wintypes.DWORD), ("index_high", wintypes.DWORD), ("index_low", wintypes.DWORD)]


class _Windows:
    def __init__(self):
        if os.name != "nt":
            raise ValueError("exclusive sync file writes require Windows; no weaker lock fallback")
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
            ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        self.kernel.CreateFileW.restype = wintypes.HANDLE
        self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        self.kernel.CloseHandle.restype = wintypes.BOOL
        self.kernel.GetFileInformationByHandle.argtypes = [wintypes.HANDLE, ctypes.POINTER(_Information)]
        self.kernel.GetFileInformationByHandle.restype = wintypes.BOOL
        self.kernel.GetDriveTypeW.argtypes = [wintypes.LPCWSTR]
        self.kernel.GetDriveTypeW.restype = wintypes.UINT

    def require_fixed_drive(self, path: Path):
        if path.drive.startswith("\\\\") or self.kernel.GetDriveTypeW(path.anchor) != 3:
            raise ValueError("exclusive sync writes require a local fixed drive; network/removable paths are unqualified")

    def close(self, handle):
        if not self.kernel.CloseHandle(handle): raise ctypes.WinError(ctypes.get_last_error())

    def open(self, path: Path, *, directory: bool = False, write: bool = False, create: bool = False):
        # READ_ATTRIBUTES alone does not participate in Windows file sharing
        # checks: a directory could still be renamed while this handle was
        # alive. LIST_DIRECTORY adds data-read access, making share READ/WRITE
        # (without DELETE) actually pin its name/ancestor chain.
        access = 0x81 if directory else 0x80000000 | (0x40000000 if write else 0)
        share = 3 if directory else 0 if write else 1
        flags = 0x00200000 | (0x02000000 if directory else 0x80)
        handle = self.kernel.CreateFileW(str(path), access, share, None, 1 if create else 3, flags, None)
        if handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            info = _Information()
            if not self.kernel.GetFileInformationByHandle(handle, ctypes.byref(info)):
                raise ctypes.WinError(ctypes.get_last_error())
            if (info.attributes & 0x400 or bool(info.attributes & 0x10) != directory
                    or (not directory and info.links != 1)):
                raise ValueError("exclusive handles refuse reparse points, wrong types and hard links")
            return handle
        except BaseException:
            self.close(handle)
            raise

    def descriptor(self, path: Path, *, write: bool, create: bool = False) -> int:
        import msvcrt
        handle = self.open(path, write=write, create=create)
        try:
            return msvcrt.open_osfhandle(handle, os.O_BINARY | os.O_NOINHERIT | (os.O_RDWR if write else os.O_RDONLY))
        except BaseException:
            self.close(handle)
            raise


# copy/deepcopy may populate this standard CPython class cache. Initialize it
# at the owning definition, before any other module can seal the native class;
# a later consumer must not mutate an already captured class just by importing.
# Consumers still bind this exact list and reject replacement/content drift.
_WINDOWS_SLOTNAMES=copyreg._slotnames(_Windows)
if type(_WINDOWS_SLOTNAMES) is not list or _WINDOWS_SLOTNAMES:
    raise ValueError('Original Windows file primitive requires empty slot metadata')


def _path(value: str) -> Path:
    if type(value) is not str:
        raise ValueError("exact absolute file paths are required")
    path = Path(value)
    if not path.is_absolute() or ".." in path.parts or path == Path(path.anchor):
        raise ValueError("file path must be absolute without traversal")
    _relative(path.name)
    parent = _root(str(path.parent))
    if path != parent / path.name:
        raise ValueError("file path resolves through an alias")
    return path


def _cross(identity: list | tuple) -> tuple:
    # Python Windows lstat/fstat ctime can differ. Each API still compares its
    # own complete stamp while reading; identity/size/mtime cross the API boundary.
    return tuple(identity[:5]) + tuple(identity[6:])


def _snapshot(fd: int, limit: int) -> dict:
    before = _stamp(os.fstat(fd))
    if int(before[3]) > limit:
        raise ValueError("locked file exceeds its exact byte bound")
    os.lseek(fd, 0, os.SEEK_SET)
    count = 0; digest = hashlib.sha256()
    while True:
        block = os.read(fd, min(1024 * 1024, limit - count + 1))
        if not block: break
        count += len(block)
        if count > limit: raise ValueError("locked file grew beyond its byte bound")
        digest.update(block)
    if _stamp(os.fstat(fd)) != before or count != int(before[3]):
        raise ValueError("locked file changed while being read")
    return {"size": count, "sha256": digest.hexdigest(), "identity": list(before)}


def _matches(observed: dict, expected: dict) -> bool:
    return (observed["sha256"] == expected["sha256"] and observed["size"] == expected["size"]
            and _cross(observed["identity"]) == _cross(expected["identity"]))


def _rewrite(source_fd: int, target_fd: int, size: int) -> None:
    os.lseek(source_fd, 0, os.SEEK_SET); os.lseek(target_fd, 0, os.SEEK_SET)
    copied = 0
    while copied < size:
        block = os.read(source_fd, min(1024 * 1024, size - copied))
        if not block: raise ValueError("locked input ended prematurely")
        view = memoryview(block)
        while view:
            count = os.write(target_fd, view)
            if count <= 0: raise OSError("target write made no progress")
            view = view[count:]
        copied += len(block)
    os.ftruncate(target_fd, size)
    os.fsync(target_fd)


def write_exclusive_file(source_path: str, target_path: str, expected_source: dict,
                         expected_target: dict | None, *, record_phase: Callable[[dict], None],
                         expected_parent_identity: list[str],
                         backup_path: str | None = None, backup_observation: dict | None = None) -> dict:
    """Forward WAV/AMB create or replacement; never accepts state .bin as audio."""
    return _write_exclusive_file(source_path, target_path, expected_source, expected_target,
        record_phase=record_phase, expected_parent_identity=expected_parent_identity,
        backup_path=backup_path, backup_observation=backup_observation, restoring=False)


def restore_exclusive_replacement(original_backup_path: str, target_path: str,
                                  original_observation: dict, expected_applied: dict, *,
                                  original_backup_observation: dict,
                                  safety_backup_path: str, safety_backup_observation: dict,
                                  expected_parent_identity: list[str],
                                  record_phase: Callable[[dict], None]) -> dict:
    """Internal exact replacement recovery, never removal or a complete rollback.

    Caller authenticates the original journal, applied receipt and independent
    recovery Token/scope. Both old bytes and current-byte safety backup must be
    verified and outside the project before this primitive is invoked. On failure
    it restores the pre-recovery bytes while holding the same exclusive handle.
    No current-disk observation may be substituted for the authenticated receipt.
    """
    original = deepcopy(_file(original_observation))
    applied = deepcopy(_file(expected_applied))
    saved = deepcopy(_file(original_backup_observation))
    if (original["identity"][:3] + original["identity"][6:]
            != applied["identity"][:3] + applied["identity"][6:]):
        raise ValueError("recovery receipt is not the same original file identity/mode/link count")
    if saved["sha256"] != original["sha256"] or saved["size"] != original["size"]:
        raise ValueError("recovery backup does not match the original journal content")
    return _write_exclusive_file(original_backup_path, target_path, saved, applied,
        record_phase=record_phase, expected_parent_identity=expected_parent_identity,
        backup_path=safety_backup_path, backup_observation=safety_backup_observation, restoring=True)


def _write_exclusive_file(source_path: str, target_path: str, expected_source: dict,
                         expected_target: dict | None, *, record_phase: Callable[[dict], None],
                         expected_parent_identity: list[str], backup_path: str | None,
                         backup_observation: dict | None, restoring: bool) -> dict:
    """Stream one exact file under OS sharing locks; no full sync/rollback claim.

    Existing target requires a separately verified immutable backup. If a write
    fails, restore its old bytes through the still-exclusive handle; never reopen
    for automatic recovery after releasing the lock. Failed creations are retained
    with their exact identity for future owning recovery, never blindly deleted.
    """
    result = {"ok": False, "phase": "validate", "target": target_path, "error": None,
        "operation_kind": "restore_replacement" if restoring else "forward_write",
        "failure_phase": None,
        "operation_error": None, "interruption": None, "target_handle_may_be_open": False,
        "writes_may_have_applied": False, "state_uncertain": False,
        "content_restored_under_lock": False, "rollback_confirmed": False,
        "under_lock_observation": None, "after_close_observation": None, "recovery_errors": [],
        "failure_under_lock_observation": None,
        "report_errors": [], "public_apply_supported": False, "studio_verified": False}
    target_fd = None
    target_locked = False
    changed = False
    source = target = None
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
        if phase == "close_ancestors": result["report_errors"].append("ancestor/source/backup close: " + str(exc))
    try:
        api = _Windows()
        if not callable(record_phase): raise ValueError("durable phase recorder is mandatory")
        expected_parent_identity = deepcopy(_identity(expected_parent_identity, directory=True))
        expected_source = deepcopy(_file(expected_source))
        if expected_source["size"] > MAX_BYTES: raise ValueError("source exceeds sync byte bound")
        expected_target = None if expected_target is None else deepcopy(_file(expected_target))
        if expected_target is not None and expected_target["size"] > MAX_BYTES:
            raise ValueError("target exceeds sync byte bound")
        source, target = _path(source_path), _path(target_path)
        if restoring:
            if expected_target is None or source.suffix.lower() != ".bin" or target.suffix.lower() not in {".wav", ".amb"}:
                raise ValueError("replacement recovery requires a state .bin and an existing WAV/AMB")
        elif source.suffix.lower() not in {".wav", ".amb"} or target.suffix.lower() != source.suffix.lower():
            raise ValueError("exclusive sync primitive only accepts same-format WAV/AMB paths")
        backup = None
        if expected_target is None:
            if backup_path is not None or backup_observation is not None:
                raise ValueError("creation cannot use a replacement backup")
        else:
            backup = _path(backup_path)
            backup_observation = deepcopy(_file(backup_observation))
            if (backup_observation["sha256"] != expected_target["sha256"]
                    or backup_observation["size"] != expected_target["size"]):
                raise ValueError("backup does not contain exact previous target bytes")
        paths = [source, target] + ([backup] if backup else [])
        if len(set(paths)) != len(paths): raise ValueError("source/target/backup must be distinct")
        for path in paths: api.require_fixed_drive(path)

        def emit(phase: str, **details):
            result["phase"] = phase
            record_phase({"phase": phase, "target": str(target), **deepcopy(details)})

        with _reported_stack(ExitStack(), capture_failure) as stack:
            ancestors = sorted({parent for path in paths for parent in (path.parent, *path.parent.parents)},
                               key=lambda path: (len(path.parts), str(path)))
            for parent in ancestors:
                before = _chain(parent)
                handle = api.open(parent, directory=True)
                stack.callback(api.close, handle)
                if _chain(parent) != before: raise ValueError("ancestor changed while acquiring directory locks")
            if list(_stamp(_plain(target.parent, directory=True))) != expected_parent_identity:
                raise ValueError("target parent differs from reviewed pre-write identity")
            source_fd = api.descriptor(source, write=False)
            stack.callback(os.close, source_fd)
            source_locked = _snapshot(source_fd, expected_source["size"])
            if not _matches(source_locked, expected_source):
                raise ValueError("source changed before exclusive operation")
            backup_fd = None
            if backup:
                backup_fd = api.descriptor(backup, write=False)
                stack.callback(os.close, backup_fd)
                if not _matches(_snapshot(backup_fd, backup_observation["size"]), backup_observation):
                    raise ValueError("backup changed before exclusive operation")
            emit("open_intent", action="create" if expected_target is None else "replace",
                 expected_source=expected_source, expected_target=expected_target,
                 backup_path=str(backup) if backup else None, backup_observation=backup_observation)
            if list(_stamp(_plain(target.parent, directory=True))) != expected_parent_identity:
                raise ValueError("target parent changed after open intent; no creation or replacement allowed")
            # CREATE_NEW itself changes the filesystem; record the attempt first.
            result["writes_may_have_applied"] = expected_target is None
            target_fd = api.descriptor(target, write=True, create=expected_target is None)
            target_locked = True
            try:
                initial = _snapshot(target_fd, expected_target["size"] if expected_target else 0)
                if expected_target is not None and not _matches(initial, expected_target):
                    raise ValueError("target identity/content changed before exclusive write")
                if expected_target is not None and list(_stamp(_plain(target, directory=False))) != expected_target["identity"]:
                    raise ValueError("target path metadata differs from exact reviewed receipt")
                emit("locked_before", observation=initial)
                if expected_target is None or initial["sha256"] != expected_source["sha256"]:
                    emit("write_intent", before=initial, expected_sha256=expected_source["sha256"],
                         expected_size=expected_source["size"])
                    # Sharing locks do not exclude attribute-only operations.
                    # Recheck after potentially slow durable intent recording.
                    if _snapshot(target_fd, initial["size"]) != initial:
                        raise ValueError("target metadata/identity changed after write intent")
                    if _snapshot(source_fd, expected_source["size"]) != source_locked:
                        raise ValueError("source metadata/identity changed after write intent")
                    result["writes_may_have_applied"] = True
                    changed = True
                    _rewrite(source_fd, target_fd, expected_source["size"])
                result["under_lock_observation"] = _snapshot(target_fd, expected_source["size"])
                if (result["under_lock_observation"]["sha256"] != expected_source["sha256"]
                        or result["under_lock_observation"]["size"] != expected_source["size"]
                        or result["under_lock_observation"]["identity"][:3] + result["under_lock_observation"]["identity"][6:]
                           != initial["identity"][:3] + initial["identity"][6:]):
                    raise ValueError("target readback differs from intended content")
                emit("write_verified_under_lock", observation=result["under_lock_observation"])
            except Exception as operation_error:
                capture_failure(operation_error, None)
                result["failure_phase"] = result["phase"]
                result["operation_error"] = {"type": type(operation_error).__name__, "message": str(operation_error)}
                try:
                    failed = _snapshot(target_fd, max(expected_source["size"], expected_target["size"] if expected_target else 0))
                    result["failure_under_lock_observation"] = failed
                    emit("failure_observed_under_lock", observation=failed)
                except BaseException as exc:
                    capture_failure(exc, None)
                    if not isinstance(exc, Exception): raise
                    result["report_errors"].append("failure observation: " + str(exc))
                if changed and backup_fd is not None:
                    try:
                        try: emit("restore_intent_under_lock")
                        except BaseException as exc:
                            capture_failure(exc, None)
                            if not isinstance(exc, Exception): raise
                            result["report_errors"].append(str(exc))
                        current = _snapshot(target_fd, max(expected_source["size"], expected_target["size"]))
                        if current["identity"][:3] + current["identity"][6:] != initial["identity"][:3] + initial["identity"][6:]:
                            raise ValueError("target identity/mode/link count changed; no recovery writes")
                        if not _matches(_snapshot(backup_fd, backup_observation["size"]), backup_observation):
                            raise ValueError("backup changed before in-lock recovery")
                        _rewrite(backup_fd, target_fd, expected_target["size"])
                        restored = _snapshot(target_fd, expected_target["size"])
                        if restored["sha256"] != expected_target["sha256"]:
                            raise ValueError("in-lock recovery content differs")
                        result["content_restored_under_lock"] = True
                        result["under_lock_observation"] = restored
                        emit("restore_verified_under_lock", observation=restored)
                    except BaseException as exc:
                        capture_failure(exc, None)
                        if not isinstance(exc, Exception): raise
                        result["recovery_errors"].append(str(exc))
                raise
            except BaseException as exc:
                # Record cancellation without entering automatic restoration.
                capture_failure(exc, None)
                raise
            finally:
                # A failed close is reported; never reopen a path to 'repair' it.
                result["phase"] = "close_target"
                try: os.close(target_fd)
                except BaseException as exc:
                    capture_failure(exc, "close_target")
                    result["recovery_errors"].append("target close: " + str(exc))
                    raise
                target_locked = False
            result["phase"] = "readback_after_close"
            after = _read_file(target, {"bytes": expected_source["size"]})
            result["after_close_observation"] = after
            if not _matches(after, result["under_lock_observation"]):
                raise ValueError("target changed after releasing exclusive access; no automatic restore")
            emit("complete", observation=after)
            result.update(ok=True, phase="complete")
    except BaseException as exc:
        capture_failure(exc, None)
        result["state_uncertain"] = result["writes_may_have_applied"] or target_locked
    finally:
        result["target_handle_may_be_open"] = target_locked
        if callable(record_phase):
            try: record_phase({"phase": "final_report", "report": deepcopy(result)})
            except BaseException as exc:
                result["report_errors"].append(str(exc))
                capture_failure(exc, "persist_final_report")
                result.update(ok=False, state_uncertain=result["writes_may_have_applied"] or target_locked)
    if interrupted is not None: raise interrupted from ExclusiveWriteError(result)
    if not result["ok"]: raise ExclusiveWriteError(result)
    return result
