"""Ordered, fail-on-conflict Action Event creation through WAAPI."""

import re
from math import isfinite
from typing import Any

from batchweaponiser.wwise.waapi_core import EVENT_ACTION_TYPES, WaapiError
from batchweaponiser.wwise.wwise_object_scope import resolve_existing

_GUID = re.compile(r"\{[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\}", re.IGNORECASE)


def normalize_event_actions(data: dict[str, Any]) -> list[dict[str, Any]]:
    if {"target", "action_type", "action_properties"} & data.keys():
        raise ValueError("actions cannot be combined with single-action fields")
    if data.get("on_name_conflict", "fail") != "fail" or data.get("onNameConflict", "fail") != "fail":
        raise ValueError("Multi-action Event creation requires on_name_conflict=fail")
    for field in ("event_name", "event_parent"):
        value = data.get(field)
        if not isinstance(value, str) or not value.strip() or value != value.strip():
            raise ValueError(f"Multi-action Event requires an exact {field}")
    if not _GUID.fullmatch(data["event_parent"]):
        raise ValueError("Multi-action Event requires an existing Event parent GUID")
    if any(c in data["event_name"] for c in "\\/\r\n\x00"):
        raise ValueError("Multi-action Event name must be a single path component")
    actions = data["actions"]
    if not isinstance(actions, list) or not actions:
        raise ValueError("actions must be a non-empty ordered list")
    normalized = []
    for index, action in enumerate(actions, 1):
        if not isinstance(action, dict) or action.keys() - {"action_type", "target", "action_properties"}:
            raise ValueError(f"Action {index} must contain only action_type, target and optional action_properties")
        kind, target = action.get("action_type"), action.get("target")
        if not isinstance(kind, str) or kind not in EVENT_ACTION_TYPES:
            raise ValueError(f"Action {index} has unsupported action_type: {kind}")
        if not isinstance(target, str) or not _GUID.fullmatch(target):
            raise ValueError(f"Action {index} requires an existing target GUID")
        properties = action.get("action_properties", {})
        if not isinstance(properties, dict):
            raise ValueError(f"Action {index} action_properties must be an object")
        fields = {}
        names = {"actiontype", "target"}
        for key, value in properties.items():
            if not isinstance(key, str) or not re.fullmatch(r"@?[A-Za-z][A-Za-z0-9_]*", key):
                raise ValueError(f"Action {index} has an invalid property name")
            name = key.removeprefix("@")
            if name.casefold() in names:
                raise ValueError(f"Action {index} has a reserved or duplicate property: {name}")
            if type(value) not in (bool, str, int, float) or (isinstance(value, float) and not isfinite(value)):
                raise ValueError(f"Action {index} property {name} must be a finite scalar")
            names.add(name.casefold())
            fields["@" + name] = value
        normalized.append({"action_type": kind, "target": target, "properties": fields})
    return normalized


def admit_event_actions(service: Any, data: dict[str, Any]) -> dict[str, Any]:
    actions = normalize_event_actions(data)
    parent = resolve_existing(service, data["event_parent"], label="Event parent")
    path = str(parent.get("path") or "")
    if (str(parent["id"]).casefold() != data["event_parent"].casefold()
            or parent.get("type") not in {"WorkUnit", "Folder"} or not path.casefold().startswith("\\events\\")):
        raise WaapiError("Multi-action Event parent must be an existing Events Work Unit or folder")
    event_path = path + "\\" + data["event_name"]
    if service.get_object(event_path, ["id"]):
        raise WaapiError(f"Event name is already occupied: {event_path}")
    children = []
    for index, action in enumerate(actions, 1):
        target = resolve_existing(service, action["target"], label="Action target")
        if str(target["id"]).casefold() != action["target"].casefold():
            raise WaapiError(f"Action {index} target GUID did not resolve exactly")
        children.append({"type": "Action", "name": f"Action_{index}", "@Target": target["id"],
                         "@ActionType": EVENT_ACTION_TYPES[action["action_type"]], **action["properties"]})
    return {"waapi": "ak.wwise.core.object.create", "event_path": event_path, "actions": children,
            "args": {"parent": parent["id"], "type": "Event", "name": data["event_name"],
                     "onNameConflict": "fail", "autoAddToSourceControl": False, "children": children}}


def apply_event_actions(service: Any, data: dict[str, Any]) -> dict[str, Any]:
    admission = admit_event_actions(service, data)
    expected = admission["actions"]
    result = service.call(admission["waapi"], admission["args"]) or {}
    event = service.get_object(result["id"], ["id", "type", "path", "parent"]) if result.get("id") else None
    if (not event or event.get("id") != result["id"] or event.get("type") != "Event"
            or event.get("path") != admission["event_path"]
            or (event.get("parent") or {}).get("id") != admission["args"]["parent"]):
        raise WaapiError("Created Event identity or parent could not be confirmed")
    fields = sorted({key for action in expected for key in action if key.startswith("@")})
    readback = service.call("ak.wwise.core.object.get", {
        "from": {"id": [event["id"]]}, "transform": [{"select": ["children"]}],
        "options": {"return": ["id", "type", *fields]},
    }) or {}
    rows = readback.get("return") or []
    child_ids = [row.get("id") for row in result.get("children", [])]
    if (len(rows) != len(expected) or len(child_ids) != len(rows) or not all(child_ids)
            or len(set(child_ids)) != len(rows) or [row.get("id") for row in rows] != child_ids):
        raise WaapiError("Created Action count or order did not match the requested Event")
    for index, (actual, action) in enumerate(zip(rows, expected), 1):
        if (actual.get("type") != "Action" or (actual.get("@Target") or {}).get("id") != action["@Target"]
                or any(actual.get(key) != value for key, value in action.items()
                       if key.startswith("@") and key != "@Target")):
            raise WaapiError(f"Created Action {index} failed target, type or property readback")
    return {**event, "actions": rows}
