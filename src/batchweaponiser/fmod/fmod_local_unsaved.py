"""Identity-bound local dirty predicate for restricted Studio Script Servers.

Read only; no snapshots, writes, permission changes or Studio system calls.
This preserves the existing .unsaved/Metadata predicate, not a claim that disk
is an atomic snapshot of every in-memory edit. All write gates still apply.
"""
from __future__ import annotations

from contextlib import ExitStack
import stat
import time
from pathlib import Path
import re
import xml.etree.ElementTree as ET

from batchweaponiser.fmod.fmod_exclusive_file import _Windows
from batchweaponiser.fmod.fmod_metadata_semantics import _Builder
from batchweaponiser.fmod.fmod_source_sync import _chain, _hash, _plain, _read_file, _root, _stamp


def _identity(info):
    details = info.details or {}
    if info.connected is not True or details.get("os") != "win":
        raise ValueError("Local dirty evidence requires connected Windows Studio.")
    result = {"project_path": info.project_path, "workspace_id": details.get("workspace_id"),
              "studio_version": info.tool_version, "application_path": details.get("application_path"),
              "build_number": details.get("build_number")}
    if any(type(result[k]) is not str or not result[k] for k in
           ("project_path", "workspace_id", "studio_version", "application_path")):
        raise ValueError("Live project identity is incomplete.")
    if not re.fullmatch(r"\{[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\}", result["workspace_id"]):
        raise ValueError("Live workspace identity is invalid.")
    if type(result["build_number"]) is not int or result["build_number"] <= 0:
        raise ValueError("Live Studio build identity is unknown.")
    path = Path(result["project_path"])
    if not path.is_absolute() or path.suffix.lower() != ".fspro" or ".." in path.parts:
        raise ValueError("Live project must be an exact absolute fspro path.")
    return result


def _pending(project, api, stack, pinned):
    """Inspect direct entries, as readDir did; any entry makes it dirty.

    Only a FileNotFoundError after checking every existing parent proves an
    absent component. No exists()/is_dir() error suppression, recursive scan,
    filtering, byte truncation or special treatment of unknown file names.
    """
    chain = _chain(project)
    directories = []
    path = project
    for name in (".unsaved", "Metadata"):
        path = path / name
        try:
            value = path.lstat()
        except FileNotFoundError:
            if _chain(project) != chain:
                raise ValueError("Project path changed while checking missing pending Metadata.")
            return {"exists": False, "missing": str(path), "parents": directories, "entries": []}
        _plain(path, directory=True)
        if str(path) not in pinned:
            handle = api.open(path, directory=True)
            stack.callback(api.close, handle)
            pinned.add(str(path))
        if _stamp(_plain(path, directory=True)) != _stamp(value):
            raise ValueError("Pending directory changed before read.")
        directories.append((str(path), list(_stamp(value))))
    before = _stamp(_plain(path, directory=True))
    entries = []
    for entry in path.iterdir():
        if len(entries) >= 10000:
            raise ValueError("Pending directory exceeds inspection bound; state is unknown.")
        entries.append(entry.name)
    if _stamp(_plain(path, directory=True)) != before or _chain(project) != chain:
        raise ValueError("Pending directory changed while reading.")
    return {"exists": True, "parents": directories, "entries": sorted(entries)}


# Bounded settle only. Stamps stay in the comparison; identity and saved
# project/workspace bytes stay strict. Semantic/content drift is never settled.
_PENDING_STABLE_ATTEMPTS = 8
_PENDING_STABLE_PAUSE_SECONDS = 0.05
_PENDING_CONTENT_FILE_BOUND = 10000
_PENDING_CONTENT_BYTE_BOUND = 16 * 1024 * 1024


def _collect_plain_files(root, budget):
    files = {}
    directories = [root]
    seen = 0
    while directories:
        current = directories.pop()
        before = _stamp(_plain(current, directory=True))
        for entry in current.iterdir():
            seen += 1
            if seen > _PENDING_CONTENT_FILE_BOUND:
                raise ValueError("Pending content exceeds inspection bound; state is unknown.")
            child = current / entry.name
            value = child.lstat()
            if stat.S_ISDIR(value.st_mode):
                _plain(child, directory=True)
                directories.append(child)
            elif stat.S_ISREG(value.st_mode):
                _plain(child, directory=False)
                remaining = budget["bytes"] - budget["used"]
                if remaining <= 0:
                    raise ValueError("Pending content exceeds byte bound; state is unknown.")
                record = _read_file(child, {"bytes": remaining})
                budget["used"] += record["size"]
                files[child.relative_to(root).as_posix()] = {
                    "sha256": record["sha256"], "size": record["size"]
                }
            else:
                raise ValueError("Pending entry is not a plain file or directory: " + str(child))
        if _stamp(_plain(current, directory=True)) != before:
            raise ValueError("Pending directory changed while hashing content.")
    return files


def _pending_content(project, pending):
    """Hash pending Metadata members and .unsaved sibling files. Dirty stays entry-based."""
    if not pending.get("exists"):
        return {"exists": False, "missing": pending.get("missing"), "files": {}, "unsaved_siblings": {}}
    budget = {"bytes": _PENDING_CONTENT_BYTE_BOUND, "used": 0}
    metadata = project / ".unsaved" / "Metadata"
    files = {}
    for name in pending["entries"]:
        child = metadata / name
        value = child.lstat()
        if stat.S_ISDIR(value.st_mode):
            _plain(child, directory=True)
            nested = _collect_plain_files(child, budget)
            for relative, record in nested.items():
                files[name + "/" + relative] = record
        elif stat.S_ISREG(value.st_mode):
            _plain(child, directory=False)
            remaining = budget["bytes"] - budget["used"]
            if remaining <= 0:
                raise ValueError("Pending content exceeds byte bound; state is unknown.")
            record = _read_file(child, {"bytes": remaining})
            budget["used"] += record["size"]
            files[name] = {"sha256": record["sha256"], "size": record["size"]}
        else:
            raise ValueError("Pending entry is not a plain file or directory: " + str(child))
    siblings = {}
    unsaved = project / ".unsaved"
    before = _stamp(_plain(unsaved, directory=True))
    names = []
    for entry in unsaved.iterdir():
        names.append(entry.name)
        if entry.name == "Metadata":
            continue
        child = unsaved / entry.name
        value = child.lstat()
        if stat.S_ISDIR(value.st_mode):
            _plain(child, directory=True)
            nested = _collect_plain_files(child, budget)
            for relative, record in nested.items():
                siblings[entry.name + "/" + relative] = record
        elif stat.S_ISREG(value.st_mode):
            _plain(child, directory=False)
            remaining = budget["bytes"] - budget["used"]
            if remaining <= 0:
                raise ValueError("Pending content exceeds byte bound; state is unknown.")
            record = _read_file(child, {"bytes": remaining})
            budget["used"] += record["size"]
            siblings[entry.name] = {"sha256": record["sha256"], "size": record["size"]}
        else:
            raise ValueError("Pending unsaved sibling is not a plain file or directory: " + str(child))
    if _stamp(_plain(unsaved, directory=True)) != before:
        raise ValueError("Pending unsaved directory changed while hashing content.")
    return {"exists": True, "files": dict(sorted(files.items())),
            "unsaved_siblings": dict(sorted(siblings.items())),
            "unsaved_entries": sorted(names)}


def _pending_semantics(pending, content):
    return {
        "exists": pending.get("exists"),
        "missing": pending.get("missing"),
        "entries": list(pending.get("entries") or []),
        "files": content.get("files") or {},
        "unsaved_siblings": content.get("unsaved_siblings") or {},
        "unsaved_entries": list(content.get("unsaved_entries") or []),
    }


def _saved_unchanged(project_file, workspace, evidence):
    if (_read_file(project_file, {"bytes": 16 * 1024**2}) != evidence["project_file"]
            or _read_file(workspace, {"bytes": 16 * 1024**2}) != evidence["workspace_file"]):
        raise ValueError("Saved project or Workspace changed during live identity read.")


def read_local_unsaved(adapter):
    result = {"known": False, "dirty": None, "pending_files": None,
              "method": "identity_bound_local_metadata", "evidence": {}}
    evidence = result["evidence"]
    try:
        with adapter.client.local_read_session() as connection, ExitStack() as stack:
            evidence["connection"] = connection
            before = evidence["live_before"] = _identity(adapter.check_connection())
            project_file = Path(before["project_path"])
            project = _root(str(project_file.parent))
            api = _Windows()  # No unqualified platform/network-drive fallback.
            pinned = set()
            for path in (*reversed(project.parents), project, project / "Metadata"):
                api.require_fixed_drive(path)
                original = _chain(path)
                handle = api.open(path, directory=True)
                stack.callback(api.close, handle)
                pinned.add(str(path))
                if _chain(path) != original:
                    raise ValueError("Project directory changed while pinning read paths.")
            workspace = project / "Metadata" / "Workspace.xml"
            capture = []
            evidence["project_file"] = _read_file(project_file, {"bytes": 16 * 1024**2})
            if evidence["project_file"]["size"] == 0:
                raise ValueError("Saved project file is empty.")
            evidence["workspace_file"] = _read_file(workspace, {"bytes": 16 * 1024**2}, capture=capture)
            parser = ET.XMLParser(target=_Builder({"nodes": 200000}))
            root = ET.fromstring(capture[0].decode("utf-8-sig"), parser=parser)
            objects = root.findall("object")
            if (root.tag != "objects" or not root.get("serializationModel")
                    or len(objects) != 1 or objects[0].get("class") != "Workspace"
                    or objects[0].get("id", "").lower() != before["workspace_id"].lower()):
                raise ValueError("Saved Workspace GUID does not uniquely match live Studio.")
            result["unsaved_metadata_dir"] = (project / ".unsaved" / "Metadata").as_posix()
            first = evidence["pending_before"] = _pending(project, api, stack, pinned)
            first_content = evidence["pending_content_before"] = _pending_content(project, first)
            first_semantics = _pending_semantics(first, first_content)
            after = evidence["live_after"] = _identity(adapter.check_connection())
            if before != after:
                raise ValueError("Live Studio identity changed during pending Metadata inspection.")
            _saved_unchanged(project_file, workspace, evidence)
            previous, previous_content = first, first_content
            second = second_content = None
            for attempt in range(1, _PENDING_STABLE_ATTEMPTS):
                current = _pending(project, api, stack, pinned)
                current_content = _pending_content(project, current)
                later_identity = _identity(adapter.check_connection())
                if before != later_identity:
                    raise ValueError("Live Studio identity changed during pending Metadata inspection.")
                _saved_unchanged(project_file, workspace, evidence)
                if _pending_semantics(current, current_content) != first_semantics:
                    raise ValueError("Pending Metadata changed between observations.")
                if current == previous and current_content == previous_content:
                    second, second_content = current, current_content
                    evidence["pending_stable_observations"] = attempt + 1
                    break
                previous, previous_content = current, current_content
                if attempt + 1 < _PENDING_STABLE_ATTEMPTS:
                    time.sleep(_PENDING_STABLE_PAUSE_SECONDS)
            if second is None:
                raise ValueError("Pending Metadata directory stamps did not stabilize within the observation bound.")
            evidence["pending_after"] = second
            evidence["pending_content_after"] = second_content
        # Connection/handle context exits can fail too; never publish known early.
        result.update(known=True, dirty=bool(second["entries"]), pending_files=second["entries"],
                      evidence_sha256=_hash(evidence))
    except Exception as exc:
        result["reason"] = str(exc)
        result["error_type"] = type(exc).__name__
    return result
