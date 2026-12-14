"""Internal source-sync backup preparation; NEVER mutates source or Assets.

Not exposed as an MCP tool. The future executor must add its single-use token,
Metadata snapshot, Studio consumer proof and project lock before calling this.
Backup integrity is not authority to overwrite a destination or roll it back.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
from typing import Any

from batchweaponiser.fmod.fmod_source_sync import _chain, _plain, _read_file, _root, _stamp, preview_source_sync

_JSON_LIMIT = 64 * 1024**2


class SyncBackupError(ValueError):
    def __init__(self, message: str, details: dict):
        super().__init__(message)
        self.details = deepcopy(details)


def _encode(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("ascii")


def _exclusive_json(path: Path, value: dict) -> str:
    raw = _encode(value)
    if len(raw) > _JSON_LIMIT:
        raise ValueError("sync backup JSON exceeds complete-record budget")
    parents = _chain(path.parent)
    # Exclusive creation also refuses a dangling link or a prior failed attempt.
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    if _chain(path.parent) != parents:
        raise ValueError("sync backup parent identity changed during JSON write")
    observed = _read_file(path, {"bytes": _JSON_LIMIT})
    expected = hashlib.sha256(raw).hexdigest()
    if observed["sha256"] != expected or observed["size"] != len(raw):
        raise ValueError("sync backup JSON readback failed")
    return expected


def _copy_checked(original: Path, backup: Path, expected: dict) -> dict:
    """Copy only to an exclusive state file; compare source path and handle."""
    if _read_file(original, {"bytes": expected["size"]}) != expected:
        raise ValueError("replacement source changed before backup")
    ancestors = (_chain(original.parent), _chain(backup.parent))
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    digest = hashlib.sha256()
    count = 0
    with os.fdopen(os.open(original, flags), "rb") as source:
        opened = _stamp(os.fstat(source.fileno()))
        expected_stamp = tuple(expected["identity"])
        if opened[:5] + opened[6:] != expected_stamp[:5] + expected_stamp[6:]:
            raise ValueError("replacement source identity changed while opening backup input")
        with backup.open("xb") as target:
            while True:
                block = source.read(min(1024 * 1024, expected["size"] - count + 1))
                if not block:
                    break
                count += len(block)
                if count > expected["size"]:
                    raise ValueError("replacement source grew while backing up")
                digest.update(block)
                target.write(block)
            target.flush()
            os.fsync(target.fileno())
        if _stamp(os.fstat(source.fileno())) != opened:
            raise ValueError("replacement source handle changed during backup")
    if (count != expected["size"] or digest.hexdigest() != expected["sha256"]
            or ancestors != (_chain(original.parent), _chain(backup.parent))
            or _read_file(original, {"bytes": expected["size"]}) != expected):
        raise ValueError("replacement source changed during backup")
    observed = _read_file(backup, {"bytes": expected["size"]})
    if observed["sha256"] != expected["sha256"] or observed["size"] != expected["size"]:
        raise ValueError("replacement backup content readback failed")
    return observed


def _state_location(state_directory: str, preview: dict) -> Path:
    # The caller (future owning executor) supplies an already-created tool state
    # directory, not arbitrary project parents created by this helper.
    root = _root(state_directory)
    protected = [Path(preview["source"]["root"]), Path(preview["destination"]["root"]),
                 Path(preview["project_identity"]["project_path"]).parent]
    for other in protected:
        if root == other or root in other.parents or other in root.parents:
            raise ValueError("sync backups must be disjoint from source, Assets and project trees")
    return root


def prepare_sync_backup(adapter: Any, request: dict, authorization_scope: dict,
                        state_directory: str) -> dict:
    """Prepare all replacement bytes and full evidence, solely in tool state.

    Every failure retains partial owned files. Details always distinguish tool
    state writes from project writes, and report failures to persist diagnostics.
    There is no file-replacement, restore, deletion, Save or Build call here.
    """
    report = {"schema": 1, "phase": "validate_preview", "ok": False,
        "directory": None, "backups": [], "journal_sha256": None, "error": None,
        "preview": None,
        "report_errors": [], "project_writes_performed": False, "writes_may_have_applied": False,
        "state_writes_may_have_applied": False, "state_uncertain": False,
        "executable": False, "token_issued": False}
    directory = None
    ownership = None
    preview = None
    try:
        from batchweaponiser.fmod.fmod_source_sync_authorization import normalize_sync_authorization
        # Unlike the read-only preview, backup preparation cannot omit scope.
        request, scope = deepcopy(request), normalize_sync_authorization(authorization_scope)
        preview = preview_source_sync(adapter, request, scope)
        report["preview"] = deepcopy(preview)
        report["phase"] = "allocate_state"
        root = _state_location(state_directory, preview)
        before = _chain(root)
        candidate = root / ("sync-backup-" + secrets.token_hex(24))
        report["attempted_directory"] = str(candidate)
        report["state_writes_may_have_applied"] = True
        try:
            candidate.mkdir(exist_ok=False)
        except FileExistsError:
            report["state_writes_may_have_applied"] = False
            raise
        directory = candidate
        report["directory"] = str(directory)
        report["state_writes_may_have_applied"] = True
        ownership = _chain(directory)
        if _chain(root) != before:
            raise ValueError("sync state root changed during allocation")

        def event(phase: str, **details: Any) -> None:
            report["phase"] = phase
            if _chain(directory) != ownership:
                raise ValueError("sync backup directory ownership changed")
            # One immutable entry per phase rather than replacing an audit log.
            # Full evidence is in intent/journal, not truncated into log messages.
            sequence = len(events)
            entry = {"sequence": sequence, "phase": phase, **details}
            _exclusive_json(directory / (f"log-{sequence:05d}.json"), entry)
            events.append(entry)

        events: list[dict] = []
        event("persist_intent")
        _exclusive_json(directory / "intent.json", {"schema": 1, "preview": preview, "request": request})
        replacements = [row for row in preview["files"] if row["action"] == "replace"]
        for index, row in enumerate(replacements):
            relative = row["destination_relative"]
            name = f"replacement-{index:05d}.bin"
            item = {"destination_relative": relative, "backup_file": name, "verified": False}
            report["backups"].append(item)
            event("backup_file", destination_relative=relative, backup_file=name)
            original = Path(preview["destination"]["root"]) / relative
            observed = _copy_checked(original, directory / name, preview["destination"]["files"][relative])
            item.update(verified=True, observation=observed)
            event("backup_verified", destination_relative=relative, observation=observed)
        event("recheck_live_preview")
        fresh = preview_source_sync(adapter, request, scope)
        if fresh != preview:
            raise ValueError("source-sync evidence changed while preparing backups")
        event("persist_journal")
        journal = {"schema": 1, "preview": preview, "request": request,
                   "backups": deepcopy(report["backups"])}
        report["journal_sha256"] = _exclusive_json(directory / "journal.json", journal)
        event("verify_bundle")
        verify_sync_backup(str(directory), report["journal_sha256"])
        report.update(ok=True, phase="prepared")
    except Exception as exc:
        report["error"] = {"type": type(exc).__name__, "message": str(exc)}
        report["state_uncertain"] = report["state_writes_may_have_applied"]
    finally:
        if directory is not None:
            try:
                if ownership is None or _chain(directory) != ownership:
                    raise ValueError("cannot persist report into a changed/unowned directory")
                _exclusive_json(directory / "report.json", report)
            except Exception as exc:
                report["report_errors"].append({"type": type(exc).__name__, "message": str(exc)})
                report.update(ok=False, state_uncertain=True)
    if not report["ok"]:
        raise SyncBackupError("source-sync backup preparation failed at " + report["phase"], report)
    return report


def _read_json(path: Path, expected_sha256: str) -> dict:
    if type(expected_sha256) is not str or not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
        raise ValueError("exact lowercase journal SHA-256 is required")
    before = _read_file(path, {"bytes": _JSON_LIMIT})
    if before["sha256"] != expected_sha256:
        raise ValueError("backup journal hash differs from the owning receipt")
    # A second, bounded read must match the checked bytes, not only file metadata.
    parents = _chain(path.parent)
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        opened = _stamp(os.fstat(stream.fileno()))
        observed = tuple(before["identity"])
        if opened[:5] + opened[6:] != observed[:5] + observed[6:]:
            raise ValueError("backup journal changed while opening decoder input")
        # Size was authenticated by the first pass and matched against this
        # open handle. Keep a growth sentinel without allocating 64 MiB for
        # every small journal; all identity/hash/ancestor rechecks remain.
        raw = stream.read(min(_JSON_LIMIT, before["size"]) + 1)
        if _stamp(os.fstat(stream.fileno())) != opened:
            raise ValueError("backup journal changed while decoding")
    if (len(raw) != before["size"] or len(raw) > _JSON_LIMIT or hashlib.sha256(raw).hexdigest() != expected_sha256
            or _read_file(path, {"bytes": _JSON_LIMIT}) != before or _chain(path.parent) != parents):
        raise ValueError("backup journal changed during decoding")
    result = json.loads(raw)
    if type(result) is not dict or _encode(result) != raw:
        raise ValueError("backup journal is not canonical JSON")
    return result


def verify_sync_backup(directory: str, expected_journal_sha256: str) -> dict:
    """Re-read immutable journal and every backup; never restore or mint authority."""
    root = _root(directory)
    ancestry = _chain(root)
    journal = _read_json(root / "journal.json", expected_journal_sha256)
    if set(journal) != {"schema", "preview", "request", "backups"} or type(journal["schema"]) is not int or journal["schema"] != 1:
        raise ValueError("invalid sync backup journal schema")
    preview = journal["preview"]
    # Integrity hashes must be supplied by the owning executor, never inferred
    # by loading a damaged journal and hashing the damage as the new authority.
    from batchweaponiser.fmod.fmod_source_sync_authorization import normalize_sync_authorization, _check_fresh_sync_authorization
    authorization = _check_fresh_sync_authorization(preview,
        normalize_sync_authorization(preview["authorization"]["scope"]))
    if authorization != preview["authorization"]:
        raise ValueError("backup journal scope binding differs")
    replacements = [row for row in preview["files"] if row["action"] == "replace"]
    if type(journal["backups"]) is not list or len(journal["backups"]) != len(replacements):
        raise ValueError("backup journal does not cover every replacement")
    for index, (row, backup) in enumerate(zip(replacements, journal["backups"])):
        if (type(backup) is not dict or set(backup) != {"destination_relative", "backup_file", "verified", "observation"}
                or backup["verified"] is not True or backup["destination_relative"] != row["destination_relative"]
                or backup["backup_file"] != f"replacement-{index:05d}.bin"):
            raise ValueError("invalid, incomplete or misdirected replacement backup")
        original = preview["destination"]["files"][row["destination_relative"]]
        observed = _read_file(root / backup["backup_file"], {"bytes": original["size"]})
        if (observed != backup["observation"] or observed["sha256"] != row["destination_sha256"]
                or observed["size"] != original["size"]):
            raise ValueError("backup bytes or identity differ from the verified journal")
    if _chain(root) != ancestry:
        raise ValueError("backup directory identity changed during verification")
    # Earlier backups may change while later files are verified. Check all
    # recorded identities again before returning a usable bundle receipt.
    for item in journal["backups"]:
        if list(_stamp(_plain(root / item["backup_file"], directory=False))) != item["observation"]["identity"]:
            raise ValueError("backup changed before bundle verification completed")
    if _read_file(root / "journal.json", {"bytes": _JSON_LIMIT})["sha256"] != expected_journal_sha256:
        raise ValueError("backup journal changed before bundle verification completed")
    return {"journal_sha256": expected_journal_sha256, "journal": journal,
            "backups_verified": True, "executable": False, "token_issued": False}


def assess_replacement_recovery(directory: str, expected_journal_sha256: str,
                                destination_relative: str, *, applied_identity: list[str] | None) -> dict:
    """Internal per-file assessment, NOT a restore operation or whole rollback.

    applied_identity must come from the future owning writer's durable post-write
    journal. A matching new-content hash alone never proves that this tool wrote
    a file. This helper neither creates such evidence nor accepts an apply token.
    """
    result = {"status": "unreadable", "restore_candidate": False, "content_already_before": False,
              "rollback_confirmed": False, "state_uncertain": True, "executable": False,
              "problems": [], "current": None,
              "limitations": ["Per-file evidence only; whole Assets, Metadata, Studio and session remain unverified",
                              "Applied identity must be authenticated by the owning writer; no automatic restore"]}
    try:
        bundle = verify_sync_backup(directory, expected_journal_sha256)
        preview = bundle["journal"]["preview"]
        rows = [row for row in preview["files"] if row["destination_relative"] == destination_relative and row["action"] == "replace"]
        if len(rows) != 1:
            raise ValueError("recovery target is not an exact backed-up replacement")
        row = rows[0]
        assets = _root(preview["destination"]["root"])
        current = _read_file(assets / destination_relative,
            {"bytes": max(preview["destination"]["files"][destination_relative]["size"], row["size"])})
        result["current"] = current
        if current["sha256"] == row["destination_sha256"]:
            result.update(status="before_content", content_already_before=True)
        elif (current["sha256"] == row["source_sha256"] and type(applied_identity) is list
                and len(applied_identity) == 7 and all(type(item) is str for item in applied_identity)
                and current["identity"] == applied_identity):
            result.update(status="owned_after_candidate", restore_candidate=True)
        else:
            result.update(status="conflict")
            result["problems"].append("current file is not the exact journaled post-write identity/content; no restore allowed")
    except Exception as exc:
        result["problems"].append(str(exc))
    return result
