"""Official 2.03.14 workspace.addTag project-level tag creation.

Factory: studio.project.workspace.addTag(name)
    FMOD Studio User Manual 2.03.14 (2026-05-28), Project.Workspace.
    The factory returns a tag, reusing an existing tag with the same name.

The official glossary heading is "Tag": a label that can be attached to
events, snapshots, and scenes in the GUI. Official scripting documents no
Event/Snapshot/Scene attachment method, tag folder parent, or tag:/ path
write. This module therefore creates a project-level tag only and does not
invent binding fields or path schemes.

Because official addTag is a project-wide name namespace (get-or-create),
this public path requires an independent authorization_scope and Token, a
reviewed expected_namespace_sha256 CAS of the official Tag census, and a
double-pass identity read. A name already present is refused before the
factory is called, so this operation never claims ownership of a pre-existing
tag and never deletes one on recovery.

Census uses official Entity.findInstances on project.model.Tag, using the
glossary/API type name "Tag". If model.Tag is
absent, the path fails closed rather than inventing another catalog key.
Recovery uses official project.deleteObject on a tag proved to be newly
created in this plan only. Live Studio admission stays closed.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from batchweaponiser.fmod.fmod_plan import is_safe_fmod_name
from batchweaponiser.fmod.fmod_project_identity import same_bound_project

TAG_OPERATION = "add_project_tag"
TAG_ENTITY = "Tag"
TAG_NAMESPACE_KIND = "fmod-tag-namespace-v1"
_GUID_RE = re.compile(
    r"^\{[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\}$"
)
_ALLOWED_FIELDS = frozenset({
    "name", "workspace", "expected_namespace_sha256",
    "declared_targets", "touches_metadata", "touches_disk",
})


def is_workspace_guid(value: Any) -> bool:
    return isinstance(value, str) and _GUID_RE.fullmatch(value) is not None


def is_namespace_sha256(value: Any) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def normalize_tag_rows(tags: Any) -> list[dict[str, Any]]:
    if not isinstance(tags, list):
        raise ValueError("tag census tags must be an array")
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in tags:
        if not isinstance(item, dict):
            raise ValueError("tag census row is unreadable")
        identifier = item.get("id")
        name = item.get("name")
        entity = item.get("entity")
        valid = item.get("isValid")
        if not is_workspace_guid(identifier) or not isinstance(name, str) or not name:
            raise ValueError("tag census row is missing official id or name")
        if entity != TAG_ENTITY or valid is not True:
            raise ValueError("tag census may only include live official Tag objects")
        key = identifier.lower()
        if key in seen:
            raise ValueError("tag census contains a duplicate identity")
        seen.add(key)
        rows.append({"id": key, "entity": TAG_ENTITY, "name": name, "isValid": True})
    rows.sort(key=lambda row: row["id"])
    names = [row["name"] for row in rows]
    if len(names) != len(set(names)):
        raise ValueError("tag census contains a duplicate official name")
    return rows


def tag_namespace_digest(project_path: Any, workspace_id: Any, tags: Any) -> str:
    if not isinstance(project_path, str) or not project_path:
        raise ValueError("tag census is missing project_path")
    if not is_workspace_guid(workspace_id):
        raise ValueError("tag census is missing workspace id")
    payload = {
        "kind": TAG_NAMESPACE_KIND,
        "project_path": project_path,
        "workspace_id": str(workspace_id).lower(),
        "tags": normalize_tag_rows(tags),
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(encoded.encode("ascii")).hexdigest()


def validate_project_tag_fields(data: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    extra = set(data) - _ALLOWED_FIELDS
    if extra:
        errors.append(
            "add_project_tag has unknown fields; Event/Snapshot binding, tag "
            "folders, tag:/ path writes and invented properties are not accepted: "
            + ", ".join(sorted(map(str, extra)))
        )
    name = data.get("name")
    if not is_safe_fmod_name(name) or name in {".", ".."}:
        errors.append(
            "name must be a 1-128 character official addTag name without path "
            "separators, control characters, or whitespace-only values"
        )
    if not is_workspace_guid(data.get("workspace")):
        errors.append("workspace must be the bound project's workspace GUID, not an Event or invented path")
    if not is_namespace_sha256(data.get("expected_namespace_sha256")):
        errors.append(
            "expected_namespace_sha256 must be the reviewed 64-character SHA-256 "
            "of the official live Tag namespace census"
        )
    return errors


def read_tag_namespace(adapter, identity):
    inspect = getattr(adapter, "inspect_tag_namespace", None)
    if inspect is None:
        raise ValueError("tag namespace inspect is unavailable")
    graph = inspect()
    if not isinstance(graph, dict):
        raise ValueError("tag namespace census is unreadable")
    if graph.get("complete") is not True or graph.get("observed_stable") is False:
        raise ValueError("tag namespace census is incomplete")
    project_path = graph.get("project_path") or graph.get("project_file")
    workspace_id = graph.get("workspace_id")
    if not same_bound_project(project_path, workspace_id, identity):
        raise ValueError("tag namespace census identity disagrees")
    digest = tag_namespace_digest(project_path, workspace_id, graph.get("tags"))
    return {
        "project_path": project_path,
        "workspace_id": str(workspace_id).lower(),
        "tags": normalize_tag_rows(graph.get("tags")),
        "namespace_sha256": digest,
    }


def double_pass_tag_namespace(adapter, identity, expected_sha256=None):
    first = read_tag_namespace(adapter, identity)
    second = read_tag_namespace(adapter, identity)
    if first != second:
        raise ValueError("tag namespace changed during double-pass identity read")
    if expected_sha256 is not None and first["namespace_sha256"] != expected_sha256:
        raise ValueError("live tag namespace does not match the reviewed CAS snapshot")
    return second


def verify_project_tag_readback(adapter, plan, created_refs, operation_results, identity, before_namespace=None):
    """Confirm the official addTag result is a new live Tag in the reviewed namespace."""
    result = {"passed": False, "problems": []}
    try:
        ops = [op for op in plan.operations if op.enabled and op.type == TAG_OPERATION]
        if not ops:
            result["passed"] = True
            return result
        after = double_pass_tag_namespace(adapter, identity)
        for op in ops:
            tag_id = created_refs.get("op:" + op.id)
            workspace = op.data["workspace"]
            name = op.data["name"]
            row = next((item for item in operation_results if item.get("id") == op.id), None)
            if not tag_id:
                raise ValueError("project tag creation refs are missing")
            if not isinstance(row, dict) or not isinstance(row.get("details"), dict):
                raise ValueError("project tag receipt is missing")
            details = row["details"]
            if details.get("id") != tag_id or details.get("entity") != TAG_ENTITY or details.get("isValid") is not True:
                raise ValueError("project tag receipt does not match the official addTag ManagedObject")
            if str(details.get("name")) != name:
                raise ValueError("project tag receipt name does not match the official addTag argument")
            if str(workspace).lower() != after["workspace_id"]:
                raise ValueError("project tag workspace is not the bound workspace")
            after_ids = {item["id"] for item in after["tags"]}
            if tag_id.lower() not in after_ids:
                raise ValueError("official addTag result is missing from the live Tag census")
            match = next(item for item in after["tags"] if item["id"] == tag_id.lower())
            if match["name"] != name:
                raise ValueError("live Tag name differs from the official addTag argument")
            if before_namespace is not None:
                before_ids = {item["id"] for item in before_namespace["tags"]}
                if tag_id.lower() in before_ids:
                    raise ValueError("official addTag returned a pre-existing tag; this path does not adopt existing tags")
                if after_ids != before_ids | {tag_id.lower()}:
                    raise ValueError("tag namespace delta is not exactly the new official Tag")
                if any(item["name"] == name for item in before_namespace["tags"]):
                    raise ValueError("reviewed before census already contained the official addTag name")
        result["passed"] = True
        result["after_namespace"] = after
    except Exception as exc:
        result["problems"].append(str(exc))
    return result


TAG_NAMESPACE_MAX_TAGS = 10000
_TAG_AUDIT_FORBIDDEN = frozenset({
    "token", "token_id", "apply_token", "confirmation", "modeGraphSessionKey",
    "session_key", "authorization_scope",
})


def audit_tag_namespace(adapter, identity, *, max_tags=TAG_NAMESPACE_MAX_TAGS,
                        expected_namespace_sha256=None, **extra):
    """Public read-only Tag namespace audit from official inspectTagNamespace.

    Double-pass, identity-bound, budgeted, and hashed with the existing
    official census digest. It never issues or accepts a write token and
    does not invent Event/Snapshot bindings.
    """
    forbidden = _TAG_AUDIT_FORBIDDEN & set(extra)
    if extra:
        raise ValueError(
            "tag namespace audit does not accept write tokens or unknown fields: "
            + ", ".join(sorted(map(str, extra)))
        )
    if type(max_tags) is not int or not 1 <= max_tags <= TAG_NAMESPACE_MAX_TAGS:
        raise ValueError("tag namespace max_tags must be an integer in 1..10000")
    if expected_namespace_sha256 is not None and not is_namespace_sha256(expected_namespace_sha256):
        raise ValueError("expected_namespace_sha256 must be the reviewed 64-character SHA-256")
    observed = double_pass_tag_namespace(adapter, identity, expected_namespace_sha256)
    if len(observed["tags"]) > max_tags:
        raise ValueError("tag namespace census exceeds the requested budget")
    return {
        "kind": TAG_NAMESPACE_KIND,
        "schema": 1,
        "complete": True,
        "observed_stable": True,
        "project_path": observed["project_path"],
        "workspace_id": observed["workspace_id"],
        "tags": observed["tags"],
        "tag_count": len(observed["tags"]),
        "namespace_sha256": observed["namespace_sha256"],
        "max_tags": max_tags,
        "event_bindings_invented": False,
    }
