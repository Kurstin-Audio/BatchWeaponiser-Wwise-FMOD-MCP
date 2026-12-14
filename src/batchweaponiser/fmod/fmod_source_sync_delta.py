"""Whole-tree source-sync postconditions; no mutation or Studio safety claim.

The owning executor must authenticate the before journal and post-write receipts.
Content that happens to match a desired file is not evidence of tool ownership.
"""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path, PurePosixPath
import re
import stat
from typing import Any

from batchweaponiser.fmod.fmod_source_sync import MAX_ENTRIES, _hash, _key, analyze_source_trees
from batchweaponiser.fmod.fmod_source_sync_authorization import _relative, _check_fresh_sync_authorization, normalize_sync_authorization


def _identity(value: Any, *, directory: bool) -> list[str]:
    if (type(value) is not list or len(value) != 7
            or any(type(item) is not str or not re.fullmatch(r"-?(?:0|[1-9][0-9]*)", item) for item in value)):
        raise ValueError("sync identity must contain seven exact decimal strings")
    values = [int(item) for item in value]
    if (any(values[index] < 0 for index in (0, 1, 2, 3, 6)) or values[6] < 1
            or not (stat.S_ISDIR(values[2]) if directory else stat.S_ISREG(values[2]))
            or (not directory and values[6] != 1)):
        raise ValueError("sync identity has invalid type, size or link count")
    return value


def _file(value: Any) -> dict:
    if (type(value) is not dict or set(value) != {"size", "sha256", "identity"}
            or type(value["size"]) is not int or value["size"] < 0
            or type(value["sha256"]) is not str or not re.fullmatch(r"[0-9a-f]{64}", value["sha256"])):
        raise ValueError("invalid sync file observation")
    identity = _identity(value["identity"], directory=False)
    if int(identity[3]) != value["size"]:
        raise ValueError("sync identity and file size disagree")
    return value


def _parent(relative: str) -> str:
    value = PurePosixPath(relative).parent.as_posix()
    return "" if value == "." else value


def validate_sync_tree(tree: Any) -> None:
    if (type(tree) is not dict or set(tree) != {"root", "files", "directories", "directory_identities", "tree_sha256"}
            or type(tree["root"]) is not str or not Path(tree["root"]).is_absolute()
            or ".." in Path(tree["root"]).parts or Path(tree["root"]) == Path(Path(tree["root"]).anchor)
            or type(tree["files"]) is not dict or type(tree["directories"]) is not list
            or type(tree["directory_identities"]) is not dict
            or len(tree["files"]) + len(tree["directories"]) > MAX_ENTRIES):
        raise ValueError("sync delta requires complete bounded tree observations")
    dirs = tree["directories"]
    names = [_relative(name) for name in [*tree["files"], *dirs]]
    if len(set(map(_key, names))) != len(names) or dirs != sorted(dirs):
        raise ValueError("sync delta tree has ambiguous or noncanonical paths")
    if set(tree["directory_identities"]) != {"", *dirs}:
        raise ValueError("sync delta tree is missing directory identities")
    for name in names:
        if _parent(name) not in tree["directory_identities"]:
            raise ValueError("sync delta tree is missing a parent directory")
    for value in tree["files"].values(): _file(value)
    for value in tree["directory_identities"].values(): _identity(value, directory=True)
    if _hash({key: value for key, value in tree.items() if key != "tree_sha256"}) != tree["tree_sha256"]:
        raise ValueError("sync delta tree content hash mismatch")


def _diff(before: dict, after: dict) -> dict:
    result = {}
    for kind in ("files", "directory_identities"):
        left, right = before[kind], after[kind]
        result[kind] = {"added": {key: deepcopy(right[key]) for key in sorted(right.keys() - left.keys())},
            "removed": {key: deepcopy(left[key]) for key in sorted(left.keys() - right.keys())},
            "changed": {key: {"before": deepcopy(left[key]), "after": deepcopy(right[key])}
                        for key in sorted(left.keys() & right.keys()) if left[key] != right[key]}}
    return result


def compare_sync_tree_delta(preview: dict, current_source: dict, current_assets: dict, *,
                            file_writes: dict, directory_writes: dict, require_complete: bool = True) -> dict:
    """Check a full or explicitly partial execution prefix against exact receipts.

    File receipts are stable post-write observations; directory receipts pin
    identity/mode, not creation-time timestamps that change as children arrive.
    Receipt keys must be within the independent original scope, even in partial
    mode. Unwritten or identical files must remain bit-for-bit AND identity-equal.
    """
    if type(require_complete) is not bool or type(file_writes) is not dict or type(directory_writes) is not dict:
        raise ValueError("sync delta requires explicit bounded receipt maps and boolean completion mode")
    if len(file_writes) + len(directory_writes) > MAX_ENTRIES:
        raise ValueError("sync delta receipt budget exceeded")
    for tree in (preview["source"], preview["destination"], current_source, current_assets):
        validate_sync_tree(tree)
    authorization = _check_fresh_sync_authorization(preview,
        normalize_sync_authorization(preview["authorization"]["scope"]))
    if authorization != preview["authorization"]:
        raise ValueError("sync delta before-state authority receipt differs")
    scope = authorization["scope"]
    planned = {row["destination_relative"]: row for row in scope["files"]}
    planned_dirs = set(scope["create_directories"])
    # Validate observations before considering any supplied grant as completed.
    for relative, observation in file_writes.items(): _relative(relative); _file(observation)
    for relative, identity in directory_writes.items(): _relative(relative); _identity(identity, directory=True)
    before = preview["destination"]
    problems: list[str] = []
    if current_source != preview["source"]:
        problems.append("source tree changed; source files are never writable")
    if current_assets["root"] != before["root"]:
        problems.append("Assets root changed")
    unexpected_files = set(file_writes) - set(planned)
    unexpected_dirs = set(directory_writes) - planned_dirs
    for name in sorted(unexpected_files): problems.append("ungranted file receipt: " + name)
    for name in sorted(unexpected_dirs): problems.append("ungranted directory receipt: " + name)
    written = set(file_writes) & set(planned)
    created_dirs = set(directory_writes) & planned_dirs
    missing_files, missing_dirs = set(planned) - written, planned_dirs - created_dirs
    if require_complete:
        for name in sorted(missing_files): problems.append("planned file write not completed: " + name)
        for name in sorted(missing_dirs): problems.append("planned directory creation not completed: " + name)
    expected_files = set(before["files"]) | {name for name in written if planned[name]["action"] == "create"}
    actual_files = current_assets["files"]
    for name in sorted(set(actual_files) - expected_files): problems.append("unexpected Assets file: " + name)
    for name in sorted(expected_files - set(actual_files)): problems.append("missing Assets file: " + name)
    sizes = {row["destination_relative"]: row["size"] for row in preview["files"]}
    for name in sorted(expected_files & set(actual_files)):
        actual = actual_files[name]
        if name not in written:
            if actual != before["files"][name]: problems.append("unwritten file content/identity changed: " + name)
            continue
        grant, receipt = planned[name], file_writes[name]
        if (receipt["sha256"] != grant["source_sha256"] or receipt["size"] != sizes[name]
                or actual != receipt):
            problems.append("written file differs from authorized content or owned receipt: " + name)
        if grant["action"] == "replace" and actual["identity"][2] != before["files"][name]["identity"][2]:
            problems.append("replacement changed existing file mode: " + name)
    expected_dirs = {"", *before["directories"], *created_dirs}
    actual_dirs = current_assets["directory_identities"]
    for name in sorted(set(actual_dirs) - expected_dirs): problems.append("unexpected Assets directory: " + name)
    for name in sorted(expected_dirs - set(actual_dirs)): problems.append("missing Assets directory: " + name)
    # Only immediate parents of actually journaled file/directory operations may
    # have structural size/mtime/ctime changes. Never exempt every ancestor.
    touched_parents = {_parent(name) for name in written | created_dirs}
    for name in sorted(expected_dirs & set(actual_dirs)):
        actual = actual_dirs[name]
        if name in created_dirs:
            receipt = directory_writes[name]
            if actual[:3] != receipt[:3]: problems.append("created directory identity/mode changed: " + name)
            additions = sum(_parent(child) == name for child in created_dirs)
            if int(actual[6]) not in {int(receipt[6]), int(receipt[6]) + additions}:
                problems.append("created directory link count changed unexpectedly: " + name)
        else:
            old = before["directory_identities"][name]
            if name not in touched_parents:
                if actual != old: problems.append("untouched directory metadata changed: " + name)
            else:
                if actual[:3] != old[:3]: problems.append("existing directory identity/mode changed: " + name)
                # POSIX link counts can grow by one per direct new subdirectory;
                # Windows commonly holds them constant. No other drift is valid.
                additions = sum(_parent(child) == name for child in created_dirs)
                if int(actual[6]) not in {int(old[6]), int(old[6]) + additions}:
                    problems.append("existing directory link count changed unexpectedly: " + name)
    diff = {"source": _diff(preview["source"], current_source), "assets": _diff(before, current_assets)}
    complete = not missing_files and not missing_dirs
    verified = not problems
    result = {"schema": 1, "filesystem_delta_verified": verified,
        "full_sync_filesystem_postcondition_verified": verified and complete,
        "require_complete": require_complete, "pending_files": sorted(missing_files),
        "pending_directories": sorted(missing_dirs), "problems": problems, "diff": diff,
        "current_source": deepcopy(current_source), "current_assets": deepcopy(current_assets),
        "file_writes": deepcopy(file_writes), "directory_writes": deepcopy(directory_writes),
        "authorization_binding_sha256": authorization["binding_sha256"],
        "rollback_confirmed": False, "studio_verified": False, "metadata_verified": False,
        "executable": False, "verified_sha256": None}
    if verified: result["verified_sha256"] = _hash(result)
    return result


def inspect_sync_filesystem_outcome(directory: str, journal_sha256: str, *, file_writes: dict,
                                    directory_writes: dict, require_complete: bool = True) -> dict:
    """Read fresh complete trees using a pinned verified backup journal.

    No Studio read/clean claim is made here: a post-write Studio project may be
    dirty, and its identity/Metadata must be inspected separately by the executor.
    """
    from batchweaponiser.fmod.fmod_source_sync_backup import verify_sync_backup
    bundle = verify_sync_backup(directory, journal_sha256)
    before = bundle["journal"]["preview"]
    observed = analyze_source_trees(before["source"]["root"], before["destination"]["root"],
        before["asset_subdir"], **before["scan_limits"])
    return compare_sync_tree_delta(before, observed["source"], observed["destination"],
        file_writes=file_writes, directory_writes=directory_writes, require_complete=require_complete)
