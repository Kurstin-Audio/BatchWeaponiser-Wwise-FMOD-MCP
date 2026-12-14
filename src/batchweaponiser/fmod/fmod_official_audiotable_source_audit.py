"""Bounded read-only AudioTable source-directory and keys.txt audit.

This is not SourceSync apply or recovery, not official-package membership
verification, and not external game-callback qualification.

Official 2.03.14 Dialogue and Localization 13.1, plus the revision-history
note that keys.txt is comma-separated, is the documented contract. Encoding,
quoting, comments, blank lines, whitespace, duplicate keys, path-versus-basename
filename fields, case sensitivity, and cross-locale key equality are not
documented and stay unknown. File facts may still be reported.

Reads are confined to an explicit allow_root. Official package audio and
official keys.txt are refused. Host environment variables are never expanded
to pull an external path into the sandbox.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import stat
from typing import Any, Mapping

from batchweaponiser.fmod.fmod_official_property_read import _PARSER_MARK, _as_mapping
from batchweaponiser.fmod.fmod_source_sync import _chain

FILE_ATTRIBUTE_REPARSE_POINT = 0x400
MAX_FILES = 5000
MAX_BYTES = 1_000_000
MAX_KEYS_BYTES = 256_000
MAX_DEPTH = 16
OFFICIAL_EXAMPLE_LINE = re.compile(r"^([^,\r\n]+),([^,\r\n]+)$")
_ENV_TOKEN_RE = re.compile(r"%[^%\\/]+%|\$\{[^}]+\}|\$[A-Za-z_][A-Za-z0-9_]*")
WRITE_REFUSAL = (
    "Official AudioTable physical source audit is read-only and confined to an "
    "explicit allow_root. It does not expand host environment variables, does "
    "not follow reparse points or junctions out of the allow_root, does not "
    "read official package audio or official keys.txt, and does not open "
    "SourceSync apply or recovery. Observed file facts are not a complete "
    "FMOD keys.txt grammar or bank-membership proof."
)
OFFICIAL_FORMAT_CONTRACT = {
    "keys_txt_filename": "keys.txt",
    "location": "each AudioTable source directory; each locale source directory when localized",
    "delimiter": "comma, as in the official example and revision-history 'commas separated' note",
    "official_example_lines": ("Greetings,hello01.wav", "Farewell,goodbye01.wav"),
    "if_keys_txt_present": "With keys.txt present, unlisted audio is not included in the built bank",
    "if_keys_txt_absent": "The default key for an audio file is the filename minus the filename extension",
    "localized_suffix": "localized tables append the locale code to the source directory",
    "include_sub_directories": "when checked, Studio searches recursively; otherwise only the directory itself",
    "undocumented": (
        "encoding",
        "byte-order mark",
        "quoting",
        "comments",
        "blank lines",
        "whitespace around fields",
        "more than one comma per line",
        "duplicate keys or filenames",
        "path versus basename in the filename field",
        "case sensitivity",
        "cross-locale key-set consistency",
        "which filename extensions are official audio files",
    ),
}
# These directory names are reserved for vendor example packages at any install
# location. An additional trusted exclusion may protect a differently named copy.
_OFFICIAL_PACKAGE_DIRECTORY_NAMES = frozenset({"examples", "official-examples-copy"})


def official_keys_txt_format_contract() -> dict[str, Any]:
    return {
        _PARSER_MARK: True,
        "writes_permitted": False,
        "official_scripting_locale_list_api_documented": False,
        "contract": dict(OFFICIAL_FORMAT_CONTRACT),
    }


def official_audiotable_source_audit_writes_permitted() -> bool:
    return False


def unperformed_official_audiotable_source_audit(reason: str | None = None) -> dict[str, Any]:
    return {
        _PARSER_MARK: True,
        "performed": False,
        "writes_permitted": False,
        "executable": False,
        "excludes_official_audiotables": False,
        "official_package_audio_scanned": False,
        "keys_txt_read": False,
        "source_directory_members_enumerated": False,
        "physical_path_dependencies_verified": False,
        "locale_and_keys_txt_verified": False,
        "all_studio_consumers_verified": False,
        "external_consumers_verified": False,
        "problems": [reason or "no explicit allow_root; official package and other directories are not scanned"],
        "reasons": [WRITE_REFUSAL],
    }


def _nt():
    return __import__("ntpath")


def _env_tokens(value: str) -> list[str]:
    return _ENV_TOKEN_RE.findall(value)


def _norm(path: str) -> str:
    return _nt().normpath(path)


def _normcase(path: str) -> str:
    return _nt().normcase(_norm(path))


def _under(path: str, root: str) -> bool:
    try:
        common = _nt().commonpath([_normcase(path), _normcase(root)])
    except ValueError:
        return False
    return common == _normcase(root)


def _is_reparse(info: os.stat_result) -> bool:
    attrs = int(getattr(info, "st_file_attributes", 0) or 0)
    if attrs & FILE_ATTRIBUTE_REPARSE_POINT:
        return True
    return stat.S_ISLNK(info.st_mode)


def _identity(value: os.stat_result) -> tuple[int, int, int]:
    return (int(getattr(value, "st_dev", 0)), int(getattr(value, "st_ino", 0)), int(getattr(value, "st_size", 0)))


def _dir_identity(value: os.stat_result) -> tuple[int, int]:
    """Directory identity for TOCTOU checks. Size is omitted because it can change on some volumes."""
    return (int(getattr(value, "st_dev", 0)), int(getattr(value, "st_ino", 0)))


def _illegal_windows_path(path: str) -> str | None:
    if type(path) is not str or not path or len(path) > 32768:
        return "path is missing or unbounded"
    if any(ord(c) < 32 for c in path):
        return "path contains control characters"
    if _env_tokens(path) or path.startswith("~"):
        return "path contains unverified environment or home expansion"
    if path.startswith(("\\\\.\\", "\\\\?\\", "//./", "//?/")):
        return "device or extended namespace path is not admitted"
    if path.startswith(("\\\\", "//")):
        return "UNC path is not admitted"
    drive, tail = _nt().splitdrive(path)
    if not drive or not re.fullmatch(r"[A-Za-z]:", drive):
        return "path is not an explicit local drive path"
    if not tail.startswith(("\\", "/")):
        return "drive-relative path is not admitted"
    if ":" in tail:
        return "alternate data stream or unexpected colon is not admitted"
    device = re.compile(r"(?i)^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?$")
    short = re.compile(r"(?i)^[^\\/]{1,8}~[0-9]+(?:\.[^\\/]{0,3})?$")
    for part in re.split(r"[\\/]", tail):
        if part in {".", ".."}:
            return "path traversal is not admitted"
        if not part:
            continue
        if part.endswith((" ", ".")):
            return "Windows trailing-dot or trailing-space alias is not admitted"
        if device.fullmatch(part):
            return "Windows device name path is not admitted"
        if short.fullmatch(part):
            return "Windows 8.3 short-name alias is not admitted"
    return None


def _refuse_official_package(path: str, extra_roots: tuple[str, ...] | list[str] | None = None) -> str | None:
    parts = _normcase(path).split(_nt().sep)
    if _OFFICIAL_PACKAGE_DIRECTORY_NAMES.intersection(parts) or any(
        _under(path, root) for root in extra_roots or ()
    ):
        return "refused official package audio or official keys.txt path: " + _norm(path)
    return None


def validate_allow_root(allow_root: Any, *, extra_official_roots: Any = None) -> dict[str, Any]:
    if type(allow_root) is not str:
        return {"ok": False, "problems": ["allow_root must be an explicit string path"]}
    problem = _illegal_windows_path(allow_root)
    if problem:
        return {"ok": False, "problems": [problem]}
    package = _refuse_official_package(allow_root, extra_official_roots)
    if package:
        return {"ok": False, "problems": [package]}
    try:
        _chain(Path(_norm(allow_root)))
        info = os.lstat(allow_root)
    except (OSError, ValueError) as exc:
        return {"ok": False, "problems": ["allow_root is unreadable: " + str(exc)]}
    if _is_reparse(info):
        return {"ok": False, "problems": ["allow_root is a reparse point, junction, or symlink; fail closed"]}
    if not stat.S_ISDIR(info.st_mode):
        return {"ok": False, "problems": ["allow_root is not a directory"]}
    return {"ok": True, "path": _norm(allow_root), "problems": [], "identity": _identity(info)}


def _open_flags() -> int:
    flags = os.O_RDONLY
    if hasattr(os, "O_BINARY"):
        flags |= os.O_BINARY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    return flags


def read_confined_file(
    path: str,
    *,
    allow_root: str,
    budget: int,
    extra_official_roots: tuple[str, ...] | list[str] | None = None,
) -> dict[str, Any]:
    """Read a regular file after and before confinement checks. Never follows reparse points."""
    problems: list[str] = []
    illegal = _illegal_windows_path(path)
    if illegal:
        return {"ok": False, "problems": [illegal], "bytes": b"", "path": path}
    if not _under(path, allow_root):
        return {"ok": False, "problems": ["path is outside the explicit allow_root"], "bytes": b"", "path": path}
    package = _refuse_official_package(path, extra_official_roots)
    if package:
        return {"ok": False, "problems": [package], "bytes": b"", "path": path}
    try:
        parents = _chain(Path(_norm(path)).parent)
        before = os.lstat(path)
    except (OSError, ValueError) as exc:
        return {"ok": False, "problems": ["lstat failed: " + str(exc)], "bytes": b"", "path": path}
    if _is_reparse(before):
        return {"ok": False, "problems": ["refused to follow a reparse point, junction, or symlink"], "bytes": b"", "path": path}
    if not stat.S_ISREG(before.st_mode):
        return {"ok": False, "problems": ["path is not a regular file"], "bytes": b"", "path": path}
    if before.st_nlink != 1:
        return {"ok": False, "problems": ["hard-linked keys.txt is refused"], "bytes": b"", "path": path}
    if before.st_size > budget:
        return {"ok": False, "problems": ["file exceeds the read budget"], "bytes": b"", "path": path}
    fd = None
    try:
        fd = os.open(path, _open_flags())
        mid = os.fstat(fd)
        if _chain(Path(_norm(path)).parent) != parents or mid.st_nlink != 1:
            problems.append("file ancestry changed or the file became hard-linked")
        if _identity(mid)[:2] != _identity(before)[:2] or mid.st_size != before.st_size:
            problems.append("file identity changed between lstat and open")
        if _is_reparse(mid) or not stat.S_ISREG(mid.st_mode):
            problems.append("opened handle is not a regular non-reparse file")
        if mid.st_size > budget:
            problems.append("file exceeds the read budget after open")
        if problems:
            return {"ok": False, "problems": problems, "bytes": b"", "path": path}
        data = os.read(fd, mid.st_size + 1)
        if len(data) != mid.st_size:
            return {"ok": False, "problems": ["read size disagreed with the opened file size"], "bytes": b"", "path": path}
        after_fd = os.fstat(fd)
        if _identity(after_fd) != _identity(mid) or after_fd.st_nlink != 1:
            return {"ok": False, "problems": ["file identity changed during the read"], "bytes": b"", "path": path}
    except (OSError, ValueError) as exc:
        return {"ok": False, "problems": ["open or read failed: " + str(exc)], "bytes": b"", "path": path}
    finally:
        if fd is not None:
            os.close(fd)
    try:
        after = os.lstat(path)
        if _chain(Path(_norm(path)).parent) != parents or after.st_nlink != 1:
            raise ValueError("file ancestry changed or the file became hard-linked")
    except (OSError, ValueError) as exc:
        return {"ok": False, "problems": ["post-read lstat failed: " + str(exc)], "bytes": b"", "path": path}
    if _identity(after) != _identity(before) or not _under(path, allow_root):
        return {"ok": False, "problems": ["path or identity changed after the read"], "bytes": b"", "path": path}
    return {
        "ok": True,
        "problems": [],
        "path": _norm(path),
        "bytes": data,
        "sha256": hashlib.sha256(data).hexdigest(),
        "size": len(data),
        "identity": _identity(before),
    }


def _list_confined_directory(
    path: str,
    *,
    allow_root: str,
    recursive: bool,
    depth: int,
    counters: dict[str, int],
    extra_official_roots: tuple[str, ...] | list[str] | None,
) -> dict[str, Any]:
    if depth > MAX_DEPTH:
        return {"ok": False, "problems": ["directory recursion exceeded the depth budget"], "entries": []}
    illegal = _illegal_windows_path(path)
    if illegal:
        return {"ok": False, "problems": [illegal], "entries": []}
    if not _under(path, allow_root) and _normcase(path) != _normcase(allow_root):
        return {"ok": False, "problems": ["directory is outside the explicit allow_root"], "entries": []}
    package = _refuse_official_package(path, extra_official_roots)
    if package:
        return {"ok": False, "problems": [package], "entries": []}
    try:
        chain = _chain(Path(_norm(path)))
        info = os.lstat(path)
    except (OSError, ValueError) as exc:
        return {"ok": False, "problems": ["directory lstat failed: " + str(exc)], "entries": [], "missing": True}
    if _is_reparse(info):
        return {"ok": False, "problems": ["refused to follow a directory reparse point, junction, or symlink"], "entries": []}
    if not stat.S_ISDIR(info.st_mode):
        return {"ok": False, "problems": ["path is not a directory"], "entries": []}
    try:
        names = list(os.listdir(path))
    except OSError as exc:
        return {"ok": False, "problems": ["listdir failed: " + str(exc)], "entries": []}
    try:
        after = os.lstat(path)
        if _chain(Path(_norm(path))) != chain:
            raise ValueError("directory ancestry changed during listing")
    except (OSError, ValueError) as exc:
        return {"ok": False, "problems": ["directory lstat after listdir failed: " + str(exc)], "entries": []}
    if _is_reparse(after) or _dir_identity(info) != _dir_identity(after):
        return {"ok": False, "problems": ["directory identity changed during listing; fail closed"], "entries": []}
    names.sort()
    entries: list[dict[str, Any]] = []
    problems: list[str] = []
    counters.setdefault("bytes", 0)
    for name in names:
        if counters["files"] >= MAX_FILES:
            problems.append("directory listing exceeded the file budget")
            break
        if counters["bytes"] > MAX_BYTES:
            problems.append("directory listing exceeded the byte budget")
            break
        child = _nt().join(path, name)
        child_illegal = _illegal_windows_path(child)
        if child_illegal:
            problems.append("listed child " + child_illegal + ": " + name)
            continue
        if not _under(child, allow_root):
            problems.append("listed child escaped the explicit allow_root")
            continue
        if _refuse_official_package(child, extra_official_roots):
            problems.append("listed child is in an official package path and was not opened")
            continue
        try:
            child_info = os.lstat(child)
        except OSError as exc:
            problems.append("child lstat failed: " + str(exc))
            continue
        if _is_reparse(child_info):
            problems.append("refused to follow a reparse point, junction, or symlink: " + name)
            continue
        size = int(child_info.st_size) if stat.S_ISREG(child_info.st_mode) else 0
        if counters["bytes"] + size > MAX_BYTES:
            problems.append("directory listing exceeded the byte budget")
            break
        counters["files"] += 1
        counters["bytes"] += size
        row = {
            "name": name,
            "path": _norm(child),
            "is_dir": stat.S_ISDIR(child_info.st_mode),
            "is_file": stat.S_ISREG(child_info.st_mode),
            "size": size,
            "identity": _identity(child_info),
        }
        if row["is_dir"] and recursive:
            nested = _list_confined_directory(
                child, allow_root=allow_root, recursive=True, depth=depth + 1,
                counters=counters, extra_official_roots=extra_official_roots,
            )
            row["children"] = nested.get("entries") or []
            problems.extend(nested.get("problems") or [])
            if nested.get("ok") is not True:
                row["ok"] = False
        entries.append(row)
    try:
        if _chain(Path(_norm(path))) != chain:
            raise ValueError("directory ancestry changed during inspection")
    except (OSError, ValueError) as exc:
        return {"ok": False, "problems": [str(exc)], "entries": []}
    return {"ok": not problems, "problems": problems, "entries": entries, "missing": False, "identity": _identity(info)}


def observe_keys_txt_bytes(data: bytes) -> dict[str, Any]:
    """Report provable file facts. Do not invent official keys.txt grammar."""
    observed: dict[str, Any] = {
        "official_encoding_known": False,
        "official_grammar_known": False,
        "bom": None,
        "observed_decode": None,
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "line_count": 0,
        "official_example_shaped_lines": [],
        "unspecified_line_shapes": 0,
        "duplicate_keys_among_example_shaped_lines": [],
        "duplicate_filenames_among_example_shaped_lines": [],
        "fields_have_whitespace": False,
    }
    payload = data
    if data.startswith(b"\xef\xbb\xbf"):
        observed["bom"] = "utf-8"
        payload = data[3:]
    elif data.startswith(b"\xff\xfe"):
        observed["bom"] = "utf-16-le"
        payload = data[2:]
    elif data.startswith(b"\xfe\xff"):
        observed["bom"] = "utf-16-be"
        payload = data[2:]
    text = None
    if observed["bom"] == "utf-16-le":
        try:
            text = payload.decode("utf-16-le")
            observed["observed_decode"] = "utf-16-le"
        except UnicodeDecodeError:
            observed["observed_decode"] = None
    elif observed["bom"] == "utf-16-be":
        try:
            text = payload.decode("utf-16-be")
            observed["observed_decode"] = "utf-16-be"
        except UnicodeDecodeError:
            observed["observed_decode"] = None
    else:
        try:
            text = payload.decode("utf-8")
            observed["observed_decode"] = "utf-8"
        except UnicodeDecodeError:
            observed["observed_decode"] = None
    if text is None:
        return observed
    lines = text.splitlines()
    observed["line_count"] = len(lines)
    keys: list[str] = []
    files: list[str] = []
    seen_keys: set[str] = set()
    seen_files: set[str] = set()
    for line in lines:
        match = OFFICIAL_EXAMPLE_LINE.fullmatch(line)
        if not match:
            observed["unspecified_line_shapes"] += 1
            continue
        key, filename = match.group(1), match.group(2)
        if key.strip() != key or filename.strip() != filename or " " in key or " " in filename:
            observed["fields_have_whitespace"] = True
        row = {"key": key, "filename": filename}
        observed["official_example_shaped_lines"].append(row)
        if key in seen_keys and key not in observed["duplicate_keys_among_example_shaped_lines"]:
            observed["duplicate_keys_among_example_shaped_lines"].append(key)
        if filename in seen_files and filename not in observed["duplicate_filenames_among_example_shaped_lines"]:
            observed["duplicate_filenames_among_example_shaped_lines"].append(filename)
        seen_keys.add(key)
        seen_files.add(filename)
        keys.append(key)
        files.append(filename)
    observed["example_shaped_key_set"] = sorted(set(keys))
    observed["example_shaped_filename_set"] = sorted(set(files))
    return observed


def read_official_audiotable_source_tree(
    *,
    allow_root: str,
    source_directories: list[dict[str, Any]],
    extra_official_roots: Any = None,
) -> dict[str, Any]:
    """Bounded confined reader for synthetic allow_root trees only."""
    allowed = validate_allow_root(allow_root, extra_official_roots=extra_official_roots)
    receipt: dict[str, Any] = {
        _PARSER_MARK: True,
        "allow_root": _norm(allow_root) if type(allow_root) is str else allow_root,
        "ok": False,
        "directories": [],
        "problems": list(allowed.get("problems") or []),
    }
    if allowed.get("ok") is not True:
        return receipt
    if type(source_directories) is not list or len(source_directories) > MAX_FILES:
        receipt["problems"].append("source directory list is missing or unbounded")
        return receipt
    if not source_directories:
        receipt["problems"].append("no source directories were supplied; physical audit is incomplete")
        return receipt
    counters = {"files": 0, "bytes": 0}
    for item in source_directories:
        row = _as_mapping(item) or {}
        path = row.get("path")
        recursive = row.get("include_sub_directories") is True
        locale = row.get("locale_code") if type(row.get("locale_code")) is str else None
        if type(path) is not str:
            receipt["problems"].append("source directory path is missing")
            continue
        listing = _list_confined_directory(
            path, allow_root=allowed["path"], recursive=recursive, depth=0,
            counters=counters, extra_official_roots=extra_official_roots,
        )
        keys_path = _nt().join(path, "keys.txt")
        keys_exists = False
        keys_receipt = None
        if listing.get("ok") is True:
            keys_problem = _refuse_official_package(keys_path, extra_official_roots)
            if keys_problem:
                receipt["problems"].append(keys_problem)
            else:
                try:
                    keys_stat = os.lstat(keys_path)
                    keys_exists = stat.S_ISREG(keys_stat.st_mode) and not _is_reparse(keys_stat)
                except OSError:
                    pass
        if keys_exists:
            if counters["bytes"] >= MAX_BYTES:
                receipt["problems"].append("keys.txt read exceeded the byte budget")
                continue
            keys_receipt = read_confined_file(
                keys_path, allow_root=allowed["path"], budget=MAX_KEYS_BYTES,
                extra_official_roots=extra_official_roots,
            )
            if keys_receipt.get("size"):
                counters["bytes"] += int(keys_receipt["size"])
                if counters["bytes"] > MAX_BYTES:
                    receipt["problems"].append("keys.txt read exceeded the byte budget")
            if keys_receipt.get("ok") is True:
                keys_receipt["observation"] = observe_keys_txt_bytes(keys_receipt["bytes"])
                keys_receipt = {k: v for k, v in keys_receipt.items() if k != "bytes"}
            else:
                keys_receipt = {k: v for k, v in keys_receipt.items() if k != "bytes"}
                receipt["problems"].extend(keys_receipt.get("problems") or [])
        directory = {
            "path": _norm(path),
            "locale_code": locale,
            "include_sub_directories": recursive,
            "listing": {k: v for k, v in listing.items() if k != "ok"} | {"ok": listing.get("ok") is True},
            "keys_txt_exists": keys_exists,
            "keys_txt": keys_receipt,
            "missing": listing.get("missing") is True,
        }
        receipt["directories"].append(directory)
        receipt["problems"].extend(listing.get("problems") or [])
    receipt["ok"] = not receipt["problems"]
    receipt["problems"] = sorted(set(receipt["problems"]))
    return receipt


def qualify_official_audiotable_physical_source_audit(
    *,
    allow_root: Any,
    source_directories: Any,
    first_receipt: Any = None,
    second_receipt: Any = None,
    identity: Mapping[str, Any] | None = None,
    second_identity: Mapping[str, Any] | None = None,
    extra_official_roots: Any = None,
    perform_read: bool = True,
) -> dict[str, Any]:
    """Qualify a confined two-read source-tree audit. Never a write or official-package grant."""
    problems: list[str] = []
    if identity is not None or second_identity is not None:
        first_id = _as_mapping(identity) or {}
        second_id = _as_mapping(second_identity if second_identity is not None else identity) or {}
        if first_id.get("project_path") != second_id.get("project_path") or first_id.get("workspace_id") != second_id.get("workspace_id"):
            problems.append("project identity is missing or changed during official source-directory reads")
        if first_id.get("allow_root") is not None and first_id.get("allow_root") != second_id.get("allow_root"):
            problems.append("allow_root changed during official source-directory reads")
    allowed = validate_allow_root(allow_root, extra_official_roots=extra_official_roots) if type(allow_root) is str and perform_read else {"ok": type(allow_root) is str, "problems": [] if type(allow_root) is str else ["allow_root must be an explicit string path"]}
    problems.extend(allowed.get("problems") or [])
    if type(source_directories) is not list:
        problems.append("source directory list is missing")
        source_directories = []
    elif not source_directories:
        problems.append("no source directories were supplied; physical audit is incomplete")
    official_hit = None
    for item in source_directories:
        path = (_as_mapping(item) or {}).get("path")
        if type(path) is str:
            official_hit = official_hit or _refuse_official_package(path, extra_official_roots)
            illegal = _illegal_windows_path(path)
            if illegal:
                problems.append(illegal)
            elif type(allow_root) is str and not _under(path, allow_root) and _normcase(path) != _normcase(allow_root):
                problems.append("requested source directory is outside the explicit allow_root")
    if official_hit:
        problems.append(official_hit)
        return {
            _PARSER_MARK: True,
            "performed": False,
            "writes_permitted": False,
            "executable": False,
            "excludes_official_audiotables": False,
            "official_package_audio_scanned": False,
            "keys_txt_read": False,
            "source_directory_members_enumerated": False,
            "physical_path_dependencies_verified": False,
            "locale_and_keys_txt_verified": False,
            "all_studio_consumers_verified": False,
            "external_consumers_verified": False,
            "problems": sorted(set(problems)),
            "reasons": [WRITE_REFUSAL],
            "contract": official_keys_txt_format_contract()["contract"],
        }
    first = first_receipt
    second = second_receipt
    if perform_read and allowed.get("ok") is True and official_hit is None and type(allow_root) is str and source_directories:
        if first is None:
            first = read_official_audiotable_source_tree(allow_root=allow_root, source_directories=source_directories, extra_official_roots=extra_official_roots)
        if second is None:
            second = read_official_audiotable_source_tree(allow_root=allow_root, source_directories=source_directories, extra_official_roots=extra_official_roots)
    if first is None or second is None:
        problems.append("official source-tree receipts are missing")
    else:
        def stripped(receipt: Any) -> Any:
            return receipt
        if json.dumps(first, sort_keys=True, default=str) != json.dumps(second, sort_keys=True, default=str):
            problems.append("official source-tree census changed between official read passes")
        problems.extend((first or {}).get("problems") or [])
        problems.extend((second or {}).get("problems") or [])

    directories = list((first or {}).get("directories") or [])
    keys_read = any(row.get("keys_txt_exists") and (row.get("keys_txt") or {}).get("ok") is True for row in directories)
    enumerated = bool(directories) and all(row.get("missing") is not True for row in directories)
    missing_locales = [row.get("locale_code") or row.get("path") for row in directories if row.get("missing") is True]
    if missing_locales:
        problems.append("source or locale directories are missing: " + ",".join(str(item) for item in missing_locales))
        enumerated = False

    locale_key_sets = []
    for row in directories:
        observation = ((row.get("keys_txt") or {}).get("observation")) or {}
        if row.get("keys_txt_exists") and observation:
            locale_key_sets.append((row.get("locale_code"), observation.get("example_shaped_key_set") or []))
    cross_locale_equal = None
    if len(locale_key_sets) >= 2:
        first_set = locale_key_sets[0][1]
        cross_locale_equal = all(item[1] == first_set for item in locale_key_sets)
        # Official docs do not require equality; this is a file fact only.

    problems = sorted(set(problems))
    confined = bool(source_directories) and not any(
        "outside the explicit allow_root" in problem
        or "escaped" in problem
        or "reparse" in problem
        or "official package" in problem
        or "environment" in problem
        or "UNC" in problem
        or "device" in problem
        or "drive-relative" in problem
        or "alias" in problem
        or "alternate data stream" in problem
        or "ancestry changed" in problem
        or "hard-link" in problem
        or "traversal" in problem
        or "byte budget" in problem
        or "identity changed" in problem
        for problem in problems
    )
    return {
        _PARSER_MARK: True,
        "performed": first is not None and second is not None and bool(source_directories),
        "writes_permitted": False,
        "executable": False,
        "excludes_official_audiotables": False,
        "allow_root_confined": confined and official_hit is None,
        "official_package_audio_scanned": False,
        "keys_txt_read": keys_read and official_hit is None,
        "source_directory_members_enumerated": enumerated and confined and official_hit is None,
        "physical_path_dependencies_verified": False,
        "locale_and_keys_txt_verified": False,
        "official_keys_txt_grammar_known": False,
        "official_keys_txt_encoding_known": False,
        "cross_locale_example_shaped_key_sets_equal": cross_locale_equal,
        "all_studio_consumers_verified": False,
        "external_consumers_verified": False,
        "directories": directories,
        "problems": problems,
        "reasons": [
            WRITE_REFUSAL,
            "Documented keys.txt facts are limited to the official comma-separated example and the rule that unlisted files are omitted when keys.txt is present. Other syntax is unknown.",
        ],
        "contract": official_keys_txt_format_contract()["contract"],
    }
