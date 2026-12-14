"""Immutable named FMOD recipe revisions, isolated from Wwise and projects.

A name never means 'latest'. Reads pin an exact definition hash; saving another
revision cannot silently change a previously reviewed draft. No bindings, grants,
tokens, project snapshots or audio are persisted by this store.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
from typing import Any

from batchweaponiser.fmod.fmod_state import state_root
from batchweaponiser.fmod.fmod_plan import is_safe_fmod_name
from batchweaponiser.fmod.fmod_templates import _bounded_json, _digest, _encode, expand_fmod_template

_SHA = re.compile(r"^[0-9a-f]{64}$")
_FILE = re.compile(r"^[0-9a-f]{64}-[0-9a-f]{64}\.json$")
_LIMIT = 1024 * 1024 + 4096


class TemplateStoreError(ValueError):
    """Storage failed; details report whether a publish may already have happened."""
    def __init__(self, message: str, **details: Any):
        super().__init__(message)
        self.details = details


def _plain(path: Path, *, directory: bool) -> os.stat_result:
    info = path.lstat()
    if (stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400
            or not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode))):
        raise TemplateStoreError("Template storage refuses links, reparse points and non-plain entries", path=str(path))
    return info


def _identity(info: os.stat_result) -> tuple:
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _pairs(rows: list[tuple[str, Any]]) -> dict:
    result: dict = {}
    for key, value in rows:
        if key in result:
            raise TemplateStoreError("Duplicate JSON key in saved template")
        result[key] = value
    return result


class FmodTemplateStore:
    def __init__(self, root: str | Path | None = None):
        # Construction/listing/preview do not create directories.
        self.root = Path(root if root is not None else state_root() / "fmod_templates_v1").absolute()

    def _root_check(self, *, create: bool = False) -> bool:
        for entry in reversed([self.root, *self.root.parents]):
            try:
                _plain(entry, directory=True)
            except FileNotFoundError:
                if not create:
                    return False
                try:
                    entry.mkdir()
                except FileExistsError:
                    pass
                _plain(entry, directory=True)
        return True

    def _path(self, name: str, sha256: str) -> Path:
        if not is_safe_fmod_name(name) or type(sha256) is not str or not _SHA.fullmatch(sha256):
            raise TemplateStoreError("Exact template name and lowercase SHA-256 are required")
        key = hashlib.sha256(name.encode("utf-8")).hexdigest()
        return self.root / (key + "-" + sha256 + ".json")

    def _read(self, path: Path) -> dict:
        if path.parent != self.root or not _FILE.fullmatch(path.name):
            raise TemplateStoreError("Invalid template revision filename")
        if not self._root_check():
            raise FileNotFoundError(path)
        before = _plain(path, directory=False)
        if before.st_size > _LIMIT:
            raise TemplateStoreError("Saved template exceeds byte budget")
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(path, flags)
        with os.fdopen(descriptor, "rb") as handle:
            opened = os.fstat(handle.fileno())
            if _identity(before) != _identity(opened) or not stat.S_ISREG(opened.st_mode):
                raise TemplateStoreError("Saved template changed during open")
            raw = handle.read(_LIMIT + 1)
            after = os.fstat(handle.fileno())
        self._root_check()
        if len(raw) > _LIMIT or _identity(before) != _identity(after) or _identity(before) != _identity(_plain(path, directory=False)):
            raise TemplateStoreError("Saved template changed during read")
        try:
            record = json.loads(raw, object_pairs_hook=_pairs)
            if type(record) is not dict or set(record) != {"schema", "definition", "template_sha256"} or type(record["schema"]) is not int or record["schema"] != 1:
                raise ValueError("invalid saved template envelope")
            definition = record["definition"]
            _bounded_json(definition)
            if (type(definition) is not dict or record["template_sha256"] != _digest(definition)
                    or self._path(definition.get("name"), record["template_sha256"]) != path):
                raise ValueError("saved template identity/hash mismatch")
            # Canonical bytes prevent alternate encodings or ignored trailing data.
            if raw != _encode(record):
                raise ValueError("saved template is not canonical JSON")
            return record
        except (ValueError, TypeError, KeyError, RecursionError) as exc:
            raise TemplateStoreError("Invalid saved template: " + str(exc), path=str(path)) from exc

    def get(self, name: str, template_sha256: str) -> dict:
        return self._read(self._path(name, template_sha256))

    def list(self, *, name: str | None = None, max_templates: int = 100) -> dict:
        if type(max_templates) is not int or not 1 <= max_templates <= 500:
            raise TemplateStoreError("max_templates must be 1..500")
        if name is not None and not is_safe_fmod_name(name):
            raise TemplateStoreError("Invalid template name")
        if not self._root_check():
            return {"templates": [], "complete": True, "truncated": False, "problems": []}
        rows, problems = [], []
        prefix = hashlib.sha256(name.encode("utf-8")).hexdigest() + "-" if name is not None else None
        inspected = 0
        truncated = False
        # Bound enumeration too, not only returned results. Unknown files are
        # reported, never removed, renamed, imported or followed.
        with os.scandir(self.root) as entries:
            for entry in entries:
                inspected += 1
                if inspected > 5000:
                    truncated = True
                    break
                if not _FILE.fullmatch(entry.name):
                    problems.append({"file": entry.name, "error": "unrecognized template-store entry"})
                    if len(problems) >= max_templates:
                        truncated = True
                        break
                    continue
                if prefix is not None and not entry.name.startswith(prefix):
                    continue
                if len(rows) >= max_templates:
                    truncated = True
                    break
                try:
                    record = self._read(Path(entry.path))
                    rows.append({"name": record["definition"]["name"],
                        "template_sha256": record["template_sha256"], "path": entry.path})
                except (OSError, ValueError) as exc:
                    problems.append({"file": entry.name, "error": str(exc)})
                    if len(problems) >= max_templates:
                        truncated = True
                        break
        rows.sort(key=lambda row: (row["name"], row["template_sha256"]))
        return {"templates": rows, "complete": not truncated and not problems,
                "truncated": truncated, "problems": problems}

    def save(self, definition: dict, validation_bindings: dict, *, dry_run: bool = True,
             confirm_template_sha256: str | None = None) -> dict:
        if type(dry_run) is not bool:
            raise TemplateStoreError("dry_run must be boolean")
        expanded = expand_fmod_template(definition, validation_bindings)
        definition = expanded["template_receipt"]["definition"]
        sha256 = expanded["template_receipt"]["template_sha256"]
        path = self._path(definition["name"], sha256)
        record = {"schema": 1, "definition": definition, "template_sha256": sha256}
        self._root_check()
        existing = False
        try:
            existing = self._read(path) == record
        except FileNotFoundError:
            pass
        result = {"name": definition["name"], "template_sha256": sha256,
                  "path": str(path), "definition": definition, "dry_run": dry_run,
                  "changed": False, "already_present": existing, "state_uncertain": False,
                  "project_writes": False, "bindings_persisted": False}
        if dry_run:
            return result
        if confirm_template_sha256 != sha256:
            raise TemplateStoreError("Saving requires the exact previewed template SHA-256")
        if existing:
            return result
        temp = None
        published = False
        publish_attempted = False
        temp_identity = None
        phase = "prepare_directory"
        try:
            self._root_check(create=True)
            root_before = _plain(self.root, directory=True)
            temp = self.root / (".pending-" + secrets.token_hex(24))
            phase = "write_staging"
            with temp.open("xb") as handle:
                info = os.fstat(handle.fileno())
                temp_identity = (info.st_dev, info.st_ino)
                handle.write(_encode(record))
                handle.flush()
                os.fsync(handle.fileno())
            self._root_check()
            root_now = _plain(self.root, directory=True)
            if (root_before.st_dev, root_before.st_ino) != (root_now.st_dev, root_now.st_ino):
                raise TemplateStoreError("Template directory changed before publication")
            try:
                # Atomic no-replace publication on both NTFS and POSIX. Filesystems
                # without hard-link support fail; never fall back to overwriting.
                phase = "publish"
                publish_attempted = True
                os.link(temp, path, follow_symlinks=False)
                published = True
            except FileExistsError:
                if self._read(path) != record:
                    raise TemplateStoreError("Conflicting immutable template revision")
            phase = "readback"
            if self._read(path) != record:
                raise TemplateStoreError("Published template readback differs")
            result["changed"] = published
            result["already_present"] = not published
            return result
        except Exception as exc:
            raise TemplateStoreError(str(exc), path=str(path),
                phase=phase, writes_may_have_applied=publish_attempted, state_uncertain=publish_attempted,
                temporary_path=str(temp) if temp is not None else None) from exc
        finally:
            # Only our exclusively-created staging name; never remove a revision.
            if temp is not None and temp_identity is not None:
                try:
                    self._root_check()
                    info = _plain(temp, directory=False)
                    if (info.st_dev, info.st_ino) != temp_identity:
                        raise TemplateStoreError("Template staging identity changed; not removed")
                    temp.unlink()
                except FileNotFoundError:
                    pass
                except (OSError, ValueError) as exc:
                    raise TemplateStoreError("Template staging cleanup failed", path=str(path),
                        phase="cleanup", temporary_path=str(temp), writes_may_have_applied=publish_attempted,
                        state_uncertain=True) from exc
