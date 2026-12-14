"""Official object copy/delete admission, first-state scope, and Work Unit limits.

ak.wwise.core.object.copy and ak.wwise.core.object.delete are undoable for
ordinary objects when they run inside a product undo group. Officially, if a
Work Unit is copied or deleted, the operation cannot be undone and the
project will be saved. Those Work Unit cases are refused.

Delete never calls the official API for an object that cannot be resolved
first. The first-state snapshot includes the target and its official
descendants; rollback confirmation must restore that whole scope. Unknown
or unscoped targets are not deleted.
"""

from __future__ import annotations

from typing import Any, Mapping

from batchweaponiser.wwise.wwise_apply_authorization import (
    E_DELETE_SCOPE_UNRESOLVED,
    E_INVALID_ARGUMENT,
    E_TARGET_NOT_FOUND,
    E_WORK_UNIT_NOT_UNDOABLE,
    WwiseApplyRefused,
)

COPY_NAME_CONFLICTS = frozenset({"rename", "replace", "fail"})
_SCOPE_FIELDS = ["id", "name", "type", "path", "parent"]


def _ref(value: Any) -> str:
    return str(value or "").strip()


def resolve_existing(service: Any, object_ref: str, *, label: str = "object") -> dict[str, Any]:
    ref = _ref(object_ref)
    if not ref:
        raise WwiseApplyRefused(
            "A resolved " + label + " is required.",
            E_TARGET_NOT_FOUND,
            object=object_ref,
        )
    obj = service.get_object(ref, list(_SCOPE_FIELDS))
    if not obj or not obj.get("id"):
        raise WwiseApplyRefused(
            "Object not found; official " + label + " will not be called: " + ref,
            E_TARGET_NOT_FOUND,
            object=ref,
        )
    return obj


def is_work_unit_type(object_type: Any) -> bool:
    return str(object_type or "").strip().casefold() == "workunit"


def list_descendants(service: Any, object_id: str) -> list[dict[str, Any]]:
    args = {
        "from": {"id": [object_id]},
        "transform": [{"select": ["descendants"]}],
        "options": {"return": list(_SCOPE_FIELDS)},
    }
    result = service.call("ak.wwise.core.object.get", args) or {}
    items = []
    for item in result.get("return") or []:
        if isinstance(item, Mapping) and item.get("id"):
            items.append(dict(item))
    return items


def snapshot_delete_scope(service: Any, object_ref: str) -> dict[str, Any]:
    target = resolve_existing(service, object_ref, label="delete target")
    if is_work_unit_type(target.get("type")):
        raise WwiseApplyRefused(
            "Deleting a Work Unit officially cannot be undone and saves the project. It is refused.",
            E_WORK_UNIT_NOT_UNDOABLE,
            object=target.get("id"),
            path=target.get("path"),
            type=target.get("type"),
        )
    try:
        descendants = list_descendants(service, str(target["id"]))
    except Exception as exc:
        raise WwiseApplyRefused(
            "Delete scope could not be snapshotted from official descendants: " + str(exc),
            E_DELETE_SCOPE_UNRESOLVED,
            object=target.get("id"),
            path=target.get("path"),
        ) from exc
    ids = {str(target["id"])}
    for item in descendants:
        ids.add(str(item["id"]))
    return {
        "target": dict(target),
        "descendants": descendants,
        "scope_ids": sorted(ids),
        "scope_count": len(ids),
        "work_unit": False,
        "undo_scope": "this_object_and_official_descendants",
        "waapi": "ak.wwise.core.object.delete",
        "args": {
            "object": target["id"],
            "autoCheckOutToSourceControl": False,
        },
    }


def admit_copy_object(service: Any, data: Mapping[str, Any]) -> dict[str, Any]:
    source = resolve_existing(service, _ref(data.get("object") or data.get("source")), label="copy source")
    parent = resolve_existing(service, _ref(data.get("parent")), label="copy parent")
    if is_work_unit_type(source.get("type")):
        raise WwiseApplyRefused(
            "Copying a Work Unit officially cannot be undone and saves the project. It is refused.",
            E_WORK_UNIT_NOT_UNDOABLE,
            object=source.get("id"),
            path=source.get("path"),
            type=source.get("type"),
        )
    conflict = str(data.get("on_name_conflict") or data.get("onNameConflict") or "fail").strip() or "fail"
    if conflict not in COPY_NAME_CONFLICTS:
        raise WwiseApplyRefused(
            "onNameConflict must be one of official values: rename, replace, fail.",
            E_INVALID_ARGUMENT,
            on_name_conflict=conflict,
        )
    return {
        "args": {
            "object": source["id"],
            "parent": parent["id"],
            "onNameConflict": conflict,
            "autoCheckOutToSourceControl": False,
            "autoAddToSourceControl": False,
        },
        "source": dict(source),
        "parent": dict(parent),
        "on_name_conflict": conflict,
        "work_unit": False,
        "undo_scope": "copied_object",
        "waapi": "ak.wwise.core.object.copy",
    }


def apply_copy_object(service: Any, admission: Mapping[str, Any]) -> dict[str, Any]:
    result = service.call("ak.wwise.core.object.copy", dict(admission["args"])) or {}
    copied_id = result.get("id") if isinstance(result, Mapping) else None
    official = service.get_object(str(copied_id), list(_SCOPE_FIELDS)) if copied_id else None
    return {
        "official_result": result,
        "copied": official or (dict(result) if isinstance(result, Mapping) else {}),
        "source": admission.get("source"),
        "parent": admission.get("parent"),
        "waapi": "ak.wwise.core.object.copy",
    }


def apply_delete_object(service: Any, admission: Mapping[str, Any]) -> dict[str, Any]:
    target_id = str((admission.get("target") or {}).get("id") or admission["args"]["object"])
    service.call("ak.wwise.core.object.delete", dict(admission["args"]))
    remaining = []
    for object_id in admission.get("scope_ids") or [target_id]:
        still = service.get_object(str(object_id), list(_SCOPE_FIELDS))
        if still is not None:
            remaining.append(still)
    return {
        "deleted_id": target_id,
        "scope_ids": list(admission.get("scope_ids") or []),
        "first_state": {"target": admission.get("target"), "descendants": admission.get("descendants")},
        "remaining_after_delete": remaining,
        "official_delete_confirmed": not remaining,
        "waapi": "ak.wwise.core.object.delete",
    }


def scope_restored(service: Any, admission: Mapping[str, Any]) -> bool:
    """True only when every first-state id and path is officially present again."""

    wanted = [admission.get("target") or {}] + list(admission.get("descendants") or [])
    if not wanted or not admission.get("scope_ids"):
        return False
    for item in wanted:
        object_id = str(item.get("id") or "")
        path = item.get("path")
        current = service.get_object(object_id, list(_SCOPE_FIELDS)) if object_id else None
        if current is None or current.get("path") != path or current.get("name") != item.get("name"):
            return False
    return True
