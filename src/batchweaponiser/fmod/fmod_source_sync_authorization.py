"""Independent, exact grants for source-sync analysis. Never issues a token.

Only the live preview entry point checks these against freshly collected trees.
A caller-provided manifest, even with a self-consistent hash, is not evidence.
"""
from __future__ import annotations

from copy import deepcopy
import re
from typing import Any

from batchweaponiser.fmod.fmod_plan import normalize_asset_subdir
from batchweaponiser.fmod.fmod_source_sync import MAX_ENTRIES, _hash

_FIELDS = {"schema", "preview_sha256", "project_path", "workspace_id", "source_root",
           "assets_root", "asset_subdir", "files", "create_directories", "deletions"}
_FILE_FIELDS = {"source_relative", "destination_relative", "action",
                "source_sha256", "destination_sha256"}


def _digest(value: Any) -> bool:
    return type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _relative(value: Any) -> str:
    if (type(value) is not str or not value or len(value) > 32768
            or normalize_asset_subdir(value) != value):
        raise ValueError("sync grants require exact nonempty portable relative paths")
    return value


def normalize_sync_authorization(value: Any) -> dict:
    """Copy and validate caller authority without deriving or expanding grants."""
    if type(value) is not dict or set(value) != _FIELDS:
        raise ValueError("source_sync_authorization_scope requires the exact schema 1 fields")
    if type(value["schema"]) is not int or value["schema"] != 1 or not _digest(value["preview_sha256"]):
        raise ValueError("sync authorization requires schema 1 and exact preview_sha256")
    for field in ("project_path", "workspace_id", "source_root", "assets_root", "asset_subdir"):
        item = value[field]
        if type(item) is not str or len(item) > 32768 or "\x00" in item or (not item and field != "asset_subdir"):
            raise ValueError("sync authorization requires explicit identity/root/prefix strings")
    for field in ("files", "create_directories", "deletions"):
        if type(value[field]) is not list or len(value[field]) > MAX_ENTRIES:
            raise ValueError("sync authorization lists must be bounded")
    if value["deletions"]:
        raise ValueError("source-sync deletions are never authorized")
    files, sources, destinations = [], set(), set()
    for item in value["files"]:
        if type(item) is not dict or set(item) != _FILE_FIELDS:
            raise ValueError("sync file grants require exact source/destination/action/hash fields")
        source, destination = _relative(item["source_relative"]), _relative(item["destination_relative"])
        if source in sources or destination in destinations:
            raise ValueError("duplicate sync file grants are refused")
        sources.add(source); destinations.add(destination)
        action = item["action"]
        if type(action) is not str or action not in {"create", "replace"}:
            raise ValueError("sync file grants must be create or replace, never identical/conflict")
        if (not _digest(item["source_sha256"]) or
                (item["destination_sha256"] is not None if action == "create" else not _digest(item["destination_sha256"]))):
            raise ValueError("sync grant hashes must bind new content and exact previous content/absence")
        files.append(deepcopy(item))
    directories = [_relative(item) for item in value["create_directories"]]
    if len(set(directories)) != len(directories):
        raise ValueError("duplicate directory grants are refused")
    result = deepcopy(value)
    result["files"] = sorted(files, key=lambda item: (item["destination_relative"], item["source_relative"]))
    result["create_directories"] = sorted(directories)
    return result


def _check_fresh_sync_authorization(preview: dict, scope: dict) -> dict:
    """Internal: preview must originate in this invocation's live scan, not input."""
    if (preview["complete"] is not True or preview["truncated"] is not False
            or preview["problems"] or preview["deletions"]):
        raise ValueError("sync authorization cannot accept incomplete or conflicting evidence")
    expected = {"preview_sha256": preview["preview_sha256"],
        "project_path": preview["project_identity"]["project_path"],
        "workspace_id": preview["project_identity"]["workspace_id"],
        "source_root": preview["source"]["root"], "assets_root": preview["destination"]["root"],
        "asset_subdir": preview["asset_subdir"]}
    for field, value in expected.items():
        if scope[field] != value:
            raise ValueError("stale or mismatched sync authorization: " + field)
    required = sorted(({field: row[field] for field in _FILE_FIELDS}
        for row in preview["files"] if row["action"] in {"create", "replace"}),
        key=lambda item: (item["destination_relative"], item["source_relative"]))
    if scope["files"] != required:
        raise ValueError("sync file grants must exactly cover all create/replace rows; no missing or extra grants")
    if scope["create_directories"] != sorted(preview["missing_asset_directories"]):
        raise ValueError("sync directory grants must exactly cover every missing directory; no inherited grants")
    scope_hash = _hash(scope)
    return {"scope": deepcopy(scope), "scope_sha256": scope_hash,
        "binding_sha256": _hash({"schema": 1, "scope_sha256": scope_hash,
            "preview_sha256": preview["preview_sha256"], "manifest_sha256": preview["manifest_sha256"],
            "project_identity": preview["project_identity"]}),
        "coverage_complete": True, "executable": False, "token_issued": False,
        "limitations": ["No Metadata or Studio dependency proof; no write token or filesystem execution",
                        "Caller scope validation is not independent proof of human consent"]}
