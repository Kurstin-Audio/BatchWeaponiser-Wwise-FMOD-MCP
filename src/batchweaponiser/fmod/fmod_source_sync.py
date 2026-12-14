"""Read-only full-tree evidence for the source-sync workflow.

Wwise sync_originals recursively copies WAV/AMB, including replacements. This
module inventories that full requirement; it does NOT disguise additive imports
as completed synchronization or expose filesystem mutation before its own gate.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import stat
from typing import Any, Callable
import unicodedata
from concurrent.futures import ThreadPoolExecutor

from batchweaponiser.fmod.fmod_plan import asset_relative_path, normalize_asset_subdir

MAX_ENTRIES = 10000
MAX_BYTES = 8 * 1024**3
DEFAULT_BYTES = 512 * 1024**2
AUDIO_SUFFIXES = frozenset({".wav", ".amb"})


def _hash(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                    ensure_ascii=True, allow_nan=False).encode("ascii")).hexdigest()


def _key(path: str) -> str:
    return unicodedata.normalize("NFC", path).casefold()


def _stamp(value: os.stat_result) -> tuple:
    # String identities retain nanosecond/inode precision in JSON/JavaScript.
    # Directory st_size is storage allocation, not membership: Windows can
    # report 0 then 4096 during a read without any inode/time/member change.
    # Canonicalize only that field. _recheck_tree proves exact member names;
    # directory identity/mode/times/link count and every file byte stay strict.
    size = 0 if stat.S_ISDIR(value.st_mode) else value.st_size
    return tuple(str(item) for item in (value.st_dev, value.st_ino, value.st_mode, size,
            value.st_mtime_ns, value.st_ctime_ns, value.st_nlink))


def _plain(path: Path, *, directory: bool) -> os.stat_result:
    value = path.lstat()
    if (stat.S_ISLNK(value.st_mode) or getattr(value, "st_file_attributes", 0) & 0x400
            or (not stat.S_ISDIR(value.st_mode) if directory else not stat.S_ISREG(value.st_mode))):
        raise ValueError("sync path must be plain, without links/reparse/special files: " + str(path))
    if not directory and value.st_nlink != 1:
        raise ValueError("sync hard-linked files are refused: " + str(path))
    return value


def _chain(path: Path) -> list[tuple[str, tuple]]:
    result = []
    for parent in (*reversed(path.parents), path):
        stamp = _stamp(_plain(parent, directory=True))
        # Ancestors guard path identity, not unrelated sibling directory activity.
        result.append((str(parent), stamp[:3] + stamp[6:]))
    return result


def _plain_file_rows(tree):
    # Compile only the already observed expectation. The native stat still
    # happens independently at every file on every recheck.
    root = tree['root']
    return [(relative, os.path.join(root, *relative.split('/')), tuple(map(int, observed['identity'])))
            for relative,observed in tree['files'].items()]


def _check_plain_file_rows(rows):
    for relative,path,expected in rows:
        value = os.lstat(path)
        observed = (value.st_dev, value.st_ino, value.st_mode, value.st_size, value.st_mtime_ns,
                    value.st_ctime_ns, value.st_nlink)
        if (observed != expected or not stat.S_ISREG(value.st_mode) or value.st_nlink != 1
                or getattr(value,'st_file_attributes',0) & 0x400):
            raise ValueError("sync file changed before manifest completion: " + relative)


def _recheck_tree(tree: dict, *, _held_files=None, _parallel_plain_files=False) -> None:
    if type(_parallel_plain_files) is not bool or _parallel_plain_files and _held_files is not None:
        raise ValueError('Only independent plain path checks may be parallelized')
    if _held_files is not None:
        from batchweaponiser.fmod.fmod_owned_tree_observation import _OwnedTreeFiles
        if type(_held_files) is not _OwnedTreeFiles:
            raise ValueError('Only original typed owned tree capabilities may join reads')
    root = Path(tree["root"])
    for relative, observed in tree["directory_identities"].items():
        if list(_stamp(_plain(root / relative, directory=True))) != observed:
            raise ValueError("sync directory changed before manifest completion: " + relative)
    def recheck_files(items):
        for relative, observed in items:
            if _held_files is not None and _held_files.owns(root / relative):
                _held_files.recheck_file(root / relative, observed)
            elif list(_stamp(_plain(root / relative, directory=False))) != observed["identity"]:
                raise ValueError("sync file changed before manifest completion: " + relative)

    if _parallel_plain_files and len(tree['files']) >= 128:
        rows = _plain_file_rows(tree)
        with ThreadPoolExecutor(max_workers=4) as workers:
            futures = [workers.submit(_check_plain_file_rows, rows[index::4]) for index in range(4)]
            for future in futures:
                future.result()
    else:
        recheck_files(tree['files'].items())
    expected = {relative: set() for relative in tree["directory_identities"]}
    for relative in (*tree["files"], *tree["directories"]):
        parent, _, name = relative.rpartition("/")
        expected[parent].add(name)
    # A late addition can preserve directory timestamps/link count. Re-read
    # every exact child set after checking files, not just recorded members.
    for relative, members in expected.items():
        folder = root / relative
        observed = tree["directory_identities"][relative]
        if list(_stamp(_plain(folder, directory=True))) != observed:
            raise ValueError("sync directory changed before member recheck: " + relative)
        actual = set()
        with os.scandir(folder) as entries:
            for entry in entries:
                if entry.name not in members or entry.name in actual:
                    raise ValueError("sync directory members changed before manifest completion: " + relative)
                actual.add(entry.name)
        if actual != members:
            raise ValueError("sync directory members changed before manifest completion: " + relative)
        if list(_stamp(_plain(folder, directory=True))) != observed:
            raise ValueError("sync directory changed during member recheck: " + relative)
    if _held_files is not None: _held_files.finish(tree)


def _root(value: Any) -> Path:
    if type(value) is not str or not value or "\x00" in value:
        raise ValueError("sync roots must be explicit absolute directory paths")
    path = Path(value)
    if not path.is_absolute() or ".." in path.parts or path == Path(path.anchor):
        raise ValueError("sync roots cannot be relative, traversal or a filesystem root")
    before = _chain(path)
    resolved = path.resolve(strict=True)
    if _chain(path) != before or resolved != path.absolute():
        raise ValueError("sync root changed or resolved through an alias")
    return resolved


def _bounds(max_entries: int, max_bytes: int) -> None:
    if type(max_entries) is not int or not 1 <= max_entries <= MAX_ENTRIES:
        raise ValueError("max_entries must be an integer in 1..10000")
    if type(max_bytes) is not int or not 1 <= max_bytes <= MAX_BYTES:
        raise ValueError("max_bytes must be an integer in 1..8589934592")


def _read_file(path: Path, budget: dict[str, int], *, capture: list[bytes] | None = None,
               observe: Callable[[bytes], None] | None = None) -> dict:
    parents = _chain(path.parent)
    before = _plain(path, directory=False)
    if before.st_size > budget["bytes"]:
        raise ValueError("source-sync byte budget exceeded; no partial manifest is usable")
    digest = hashlib.sha256()
    count = 0
    chunks = [] if capture is not None else None
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags), "rb") as handle:
        opened = os.fstat(handle.fileno())
        # On Windows 3.12 lstat/fstat can expose different ctime semantics.
        # Compare identity/size/mtime across APIs, then each API's full stamp
        # against itself before/after. Do not discard either change check.
        def cross_stamp(value: os.stat_result) -> tuple:
            stamp = _stamp(value)
            return stamp[:5] + stamp[6:]
        if cross_stamp(opened) != cross_stamp(before):
            raise ValueError("sync file identity changed before read: " + str(path))
        while True:
            # Most authenticated reports/source files are tiny. Do not request
            # a 1 MiB buffer for every JSON and again for its EOF check. Keep one
            # byte beyond the observed size/budget to detect growth, not hide it.
            chunk = handle.read(min(1024 * 1024, budget["bytes"] + 1,
                                    before.st_size - count + 1))
            if not chunk:
                break
            budget["bytes"] -= len(chunk)
            count += len(chunk)
            if budget["bytes"] < 0:
                raise ValueError("source-sync byte budget exceeded during read")
            if count > before.st_size:
                raise ValueError("sync file size changed during read: " + str(path))
            digest.update(chunk)
            if observe is not None:
                observe(chunk)
            if chunks is not None:
                chunks.append(chunk)
        if _stamp(os.fstat(handle.fileno())) != _stamp(opened):
            raise ValueError("sync file changed during read: " + str(path))
    if _stamp(_plain(path, directory=False)) != _stamp(before) or _chain(path.parent) != parents or count != before.st_size:
        raise ValueError("sync file or ancestor changed after read: " + str(path))
    if capture is not None:
        capture.append(b"".join(chunks))
    return {"size": count, "sha256": digest.hexdigest(), "identity": list(_stamp(before))}


def _scan(root: Path, budget: dict[str, int], *, _held_files=None) -> dict:
    if _held_files is not None:
        from batchweaponiser.fmod.fmod_owned_tree_observation import _OwnedTreeFiles
        if type(_held_files) is not _OwnedTreeFiles:
            raise ValueError('Only original typed owned tree capabilities may join reads')
        _held_files.begin(root)
    before_chain = _chain(root)
    files: dict[str, dict] = {}
    directories: list[str] = []
    names: dict[str, str] = {}
    observations: dict[str, list] = {"": list(_stamp(_plain(root, directory=True)))}
    if _held_files is not None: _held_files.record_directory('', observations[''])
    queue = [root]
    while queue:
        folder = queue.pop()
        before = _stamp(_plain(folder, directory=True))
        with os.scandir(folder) as entries:
            for entry in entries:
                budget["entries"] -= 1
                if budget["entries"] < 0:
                    raise ValueError("source-sync entry budget exceeded; no truncated write manifest")
                path = folder / entry.name
                relative = path.relative_to(root).as_posix()
                normalized = _key(relative)
                if normalized in names:
                    raise ValueError("sync case/Unicode path collision: " + names[normalized] + " / " + relative)
                names[normalized] = relative
                if _held_files is not None: _held_files.record_attempt(relative)
                if _held_files is not None and _held_files.owns(path):
                    files[relative] = _held_files.read_file(path, budget)
                    _held_files.record_file(relative, files[relative])
                    continue
                mode = path.lstat().st_mode
                if stat.S_ISDIR(mode):
                    item = _plain(path, directory=True)
                    # Validate every destination-capable directory, not just leaves.
                    normalize_asset_subdir(relative)
                    observations[relative] = list(_stamp(item))
                    if _held_files is not None: _held_files.record_directory(relative, observations[relative])
                    directories.append(relative)
                    queue.append(path)
                else:
                    files[relative] = _read_file(path, budget)
                    if _held_files is not None: _held_files.record_file(relative, files[relative])
        if _stamp(_plain(folder, directory=True)) != before:
            raise ValueError("sync directory changed during enumeration: " + str(folder))
    if _chain(root) != before_chain:
        raise ValueError("sync root or ancestor changed during enumeration")
    # A subtree may change after its own scan and before the outer scan finishes.
    result = {"root": str(root), "files": dict(sorted(files.items())), "directories": sorted(directories),
              "directory_identities": dict(sorted(observations.items()))}
    if _held_files is None: _recheck_tree(result)
    else: _recheck_tree(result, _held_files=_held_files)
    return {**result, "tree_sha256": _hash(result)}


def analyze_source_trees(source_root: str, assets_root: str, asset_subdir: str, *,
                         max_entries: int = MAX_ENTRIES, max_bytes: int = DEFAULT_BYTES) -> dict:
    """Inventory all files twice; hashes/decisions are never valid on partial data.

    Bounds apply to both trees per scan (all files, including non-audio). No
    directory is created, and destination-only content is never a delete set.
    """
    _bounds(max_entries, max_bytes)
    if type(asset_subdir) is not str:
        raise ValueError("asset_subdir must be explicit, including an explicit empty root")
    prefix = normalize_asset_subdir(asset_subdir)
    source, target = _root(source_root), _root(assets_root)
    if source == target or source in target.parents or target in source.parents:
        raise ValueError("source and Assets roots must be disjoint")
    roots_before = (_chain(source), _chain(target))
    budget = {"entries": max_entries, "bytes": max_bytes}
    left, right = _scan(source, budget), _scan(target, budget)
    second_budget = {"entries": max_entries, "bytes": max_bytes}
    again_left, again_right = _scan(source, second_budget), _scan(target, second_budget)
    if left != again_left or right != again_right or roots_before != (_chain(source), _chain(target)):
        raise ValueError("source or Assets changed between complete sync scans")
    _recheck_tree(left)
    _recheck_tree(right)
    target_names = {_key(name): name for name in (*right["files"], *right["directories"])}
    mapped: set[str] = set()
    rows, ignored, problems, missing_dirs = [], [], [], set()
    for relative, item in left["files"].items():
        path = Path(relative)
        if path.suffix.lower() not in AUDIO_SUFFIXES:
            ignored.append(relative)
            continue
        # AMB participates in Wwise parity analysis, not an invented FMOD import API.
        checked_name = path.stem + ".wav" if path.suffix.lower() == ".amb" else path.name
        subdir = "/".join(part for part in (prefix, path.parent.as_posix() if path.parent != Path(".") else "") if part)
        asset_relative_path(checked_name, subdir)
        destination = "/".join(part for part in (subdir, path.name) if part)
        key = _key(destination)
        if key in mapped:
            raise ValueError("two source files map to one destination")
        mapped.add(key)
        actual = target_names.get(key)
        conflicts = []
        if actual is not None and actual != destination:
            conflicts.append("destination case/Unicode spelling differs: " + actual)
        if actual in right["directories"]:
            conflicts.append("destination is occupied by a directory")
        parts = destination.split("/")[:-1]
        for index in range(1, len(parts) + 1):
            parent = "/".join(parts[:index]); existing = target_names.get(_key(parent))
            if existing in right["files"]:
                conflicts.append("parent directory is occupied by a file: " + existing)
            elif existing is not None and existing != parent:
                conflicts.append("parent directory spelling differs: " + existing)
            elif existing is None:
                missing_dirs.add(parent)
        previous = right["files"].get(actual) if actual else None
        action = "conflict" if conflicts else "create" if previous is None else "identical" if previous["sha256"] == item["sha256"] else "replace"
        rows.append({"source_relative": relative, "source_file": str(source / relative),
            "destination_relative": destination, "action": action, "source_sha256": item["sha256"],
            "destination_sha256": previous["sha256"] if previous else None, "size": item["size"],
            "format": path.suffix.lower(), "problems": conflicts})
        problems.extend(conflicts)
    destination_only = [name for name in right["files"] if _key(name) not in mapped]
    manifest = {"schema": 1, "source": left, "destination": right, "asset_subdir": prefix,
                "files": rows, "ignored_source_files": ignored, "destination_only": destination_only,
                "missing_asset_directories": sorted(missing_dirs), "deletions": []}
    return {**manifest, "manifest_sha256": _hash(manifest), "complete": True, "truncated": False,
            "problems": problems, "executable": False, "analysis_only": True,
            "write_plan_available": False, "counts": {action: sum(row["action"] == action for row in rows)
                for action in ("create", "replace", "identical", "conflict")},
            "audio_content_validated": False,
            "pending_capabilities": ["write Token binding, Metadata snapshot and pre-write authorization recheck",
                "exclusive creation, checked backups and conflict-aware recovery",
                "Studio AssetFolder/AudioFile identity and dependency preservation",
                "WAV/AMB runtime qualification and complete sync canary"]}


def preview_source_sync(adapter: Any, request: dict, authorization_scope: dict | None = None) -> dict:
    if (type(request) is not dict or not {"source_root", "asset_subdir"} <= set(request)
            or set(request) - {"source_root", "asset_subdir", "max_entries", "max_bytes",
                               "inspect_consumers", "inspect_event_dependencies", "consumer_authorization_scope",
                               "inspect_reference_graph", "inspect_audio_tables", "inspect_audio_files",
                               "official_source_audit_allow_root"}):
        raise ValueError("source_sync requires source_root/asset_subdir and supported optional scan/consumer fields")
    from copy import deepcopy
    request = deepcopy(request)
    if type(request.get("inspect_consumers", False)) is not bool:
        raise ValueError("inspect_consumers must be an explicit boolean")
    if "consumer_authorization_scope" in request and request.get("inspect_consumers") is not True:
        raise ValueError("consumer_authorization_scope requires inspect_consumers=true")
    if type(request.get("inspect_event_dependencies",False)) is not bool:
        raise ValueError("inspect_event_dependencies must be a boolean")
    if request.get("inspect_event_dependencies") is True and request.get("inspect_consumers") is not True:
        raise ValueError("inspect_event_dependencies requires inspect_consumers=true")
    if type(request.get("inspect_reference_graph", False)) is not bool:
        raise ValueError("inspect_reference_graph must be a boolean")
    if request.get("inspect_reference_graph") is True and request.get("inspect_consumers") is not True:
        raise ValueError("inspect_reference_graph requires inspect_consumers=true")
    if type(request.get("inspect_audio_tables", False)) is not bool:
        raise ValueError("inspect_audio_tables must be a boolean")
    if type(request.get("inspect_audio_files", False)) is not bool:
        raise ValueError("inspect_audio_files must be a boolean")
    if "official_source_audit_allow_root" in request:
        if request.get("inspect_audio_tables") is not True:
            raise ValueError("official_source_audit_allow_root requires inspect_audio_tables=true")
        if type(request.get("official_source_audit_allow_root")) is not str:
            raise ValueError("official_source_audit_allow_root must be an explicit string path")
    scope = None
    if authorization_scope is not None:
        from batchweaponiser.fmod.fmod_source_sync_authorization import normalize_sync_authorization
        scope = normalize_sync_authorization(authorization_scope)
    def identity() -> dict:
        info = adapter.check_connection()
        dirty = adapter.is_dirty()
        assets = ((info.details or {}).get("paths") or {}).get("assets_dir")
        workspace = (info.details or {}).get("workspace_id")
        if (not info.connected or info.target != "fmod" or not info.project_path or not info.project_key
                or type(workspace) is not str or not re.fullmatch(r"\{[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\}", workspace)
                or not info.tool_version or not assets or dirty.get("known") is not True or dirty.get("dirty") is not False):
            raise ValueError("source-sync preview requires a known clean saved live FMOD project")
        return {"project_path": info.project_path, "project_key": info.project_key, "workspace_id": workspace,
                "studio_version": info.tool_version, "assets_dir": assets}
    before = identity()
    result = analyze_source_trees(request["source_root"], before["assets_dir"], request["asset_subdir"],
        max_entries=request.get("max_entries", MAX_ENTRIES), max_bytes=request.get("max_bytes", DEFAULT_BYTES))
    if identity() != before:
        raise ValueError("FMOD project changed during source-sync preview")
    # The final adapter call may itself take time. Do not certify evidence that
    # changed while waiting for Studio's identity/clean response.
    for tree in (result["source"], result["destination"]):
        _root(tree["root"])
        _recheck_tree(tree)
    result["project_identity"] = before
    # Distinct identity-bound receipt; the tree digest alone is not a project grant.
    result["scan_limits"] = {"max_entries": request.get("max_entries", MAX_ENTRIES),
                             "max_bytes": request.get("max_bytes", DEFAULT_BYTES)}
    result["preview_sha256"] = _hash({"manifest_sha256": result["manifest_sha256"],
        "project_identity": before, "scan_limits": result["scan_limits"]})
    if type(request.get("official_source_audit_allow_root")) is str:
        result["official_source_audit_allow_root"] = request["official_source_audit_allow_root"]
    if scope is not None:
        from batchweaponiser.fmod.fmod_source_sync_authorization import _check_fresh_sync_authorization
        result["authorization"] = _check_fresh_sync_authorization(result, scope)
    if any(request.get(name) is True for name in ("inspect_consumers", "inspect_audio_tables", "inspect_audio_files")):
        from batchweaponiser.fmod.fmod_audio_consumers import ConsumerInspectionError, inspect_sync_consumer_impact

        first, second = {}, {}
        phase = "first_read"

        def read_components(components, pass_name):
            nonlocal phase
            # Each adapter already validates its own read. Repeat the *whole*
            # requested set: a later reader may wait while an earlier component
            # changes and is saved, without changing project identity or Assets.
            if request.get("inspect_consumers") is True:
                phase = pass_name + ":consumer_impact"
                components["consumer_impact"] = inspect_sync_consumer_impact(adapter, result,
                    authorization_scope=request.get("consumer_authorization_scope"),
                    include_event_dependencies=request.get("inspect_event_dependencies", False))
                if request.get("inspect_reference_graph") is True:
                    from batchweaponiser.fmod.fmod_audio_reference_graph import inspect_sync_reference_impact
                    phase = pass_name + ":reference_impact"
                    components["reference_impact"] = inspect_sync_reference_impact(adapter, result, components["consumer_impact"])
            if request.get("inspect_audio_tables") is True:
                from batchweaponiser.fmod.fmod_audio_tables import inspect_sync_audio_table_impact
                phase = pass_name + ":audio_table_impact"
                components["audio_table_impact"] = inspect_sync_audio_table_impact(adapter, result)
            if request.get("inspect_audio_files") is True:
                from batchweaponiser.fmod.fmod_audio_facts import inspect_sync_audio_facts
                phase = pass_name + ":audio_file_facts"
                components["audio_file_facts"] = inspect_sync_audio_facts(result)

        try:
            read_components(first, "first_read")
            phase = "between_reads_identity"
            if identity() != before:
                raise ValueError("FMOD project changed during consumer impact inspection")
            phase = "second_read"
            read_components(second, "second_read")
            phase = "component_comparison"
            if _hash(first) != _hash(second):
                raise ValueError("Studio dependency evidence changed between complete review passes")
            phase = "final_identity"
            if identity() != before:
                raise ValueError("FMOD project changed during consumer impact inspection")
            # Studio waits cannot leave the source/Assets evidence stale. Deep-read
            # all files again, not only mtime/size or the affected audio subset.
            phase = "final_trees"
            budget = {"entries": result["scan_limits"]["max_entries"], "bytes": result["scan_limits"]["max_bytes"]}
            for tree in (result["source"], result["destination"]):
                if _scan(_root(tree["root"]), budget) != tree:
                    raise ValueError("source or Assets changed during consumer impact inspection")
            for tree in (result["source"], result["destination"]):
                _recheck_tree(tree)
        except Exception as exc:
            # Retain original typed diagnostics, including all >20 problems;
            # also keep completed observations when a later read/guard fails.
            error = exc if isinstance(exc, ConsumerInspectionError) else ConsumerInspectionError(str(exc), {})
            error.details.update(phase=phase, component_observations={"first": deepcopy(first), "second": deepcopy(second)},
                                 dependency_review_sha256=None)
            if error is exc:
                raise
            raise error from exc
        result.update(first)
        review = {"schema": 1, "preview_sha256": result["preview_sha256"], "passes": 2,
                  "components": {name: _hash(value) for name, value in sorted(first.items())}}
        result["dependency_review"] = {**review, "dependency_review_sha256": _hash(review),
            "observed_stable": True, "atomic_snapshot": False, "executable": False,
            "all_studio_consumers_verified": False, "external_consumers_verified": False}
    return result
