"""Classify public find_fmod_object results without mistaking omitted isValid for death.

The public MCP tool ``find_fmod_object`` returns::

    {"ok": True, "ref": ..., "found": bool, "object": dict | None}

``isValid`` lives on ``object`` when an object is returned. The adapter's
``resolve`` already hides default-path tombstones, so ``found is True``
means a live object was resolved. A missing top-level ``isValid`` — the
shape recorded in public read-only logs 127 and 140 — is not evidence
that MixerMaster ``bus:/`` or any other found object is dead.

Callers that only inspect ``payload["isValid"]`` on the tool result will
false-negative live objects. Use this classifier instead.
"""
from __future__ import annotations

from typing import Any, Mapping

LIVE = "live"
ABSENT = "absent"
TOMBSTONE = "tombstone"
UNKNOWN = "unknown"
ERROR = "error"


def _as_mapping(value: Any) -> Mapping[str, Any] | None:
    if isinstance(value, Mapping):
        return value
    return None


def _object_validity(obj: Mapping[str, Any] | None) -> bool | None:
    if obj is None:
        return None
    if "isValid" not in obj:
        return None
    value = obj.get("isValid")
    if value is True:
        return True
    if value is False:
        return False
    return None


def classify_fmod_find_result(payload: Any) -> dict[str, Any]:
    """Return presence for a public find tool result or a raw resolve dict.

    The result always includes ``presence``, ``is_live``, ``is_absent``,
    and ``reason``. ``presence`` is one of live, absent, tombstone,
    unknown, or error.
    """
    data = _as_mapping(payload)
    if data is None:
        return {
            "presence": UNKNOWN,
            "is_live": False,
            "is_absent": False,
            "reason": "non-mapping",
        }
    if data.get("ok") is False or data.get("isError") is True:
        return {
            "presence": ERROR,
            "is_live": False,
            "is_absent": False,
            "reason": "tool-error",
        }

    # Raw adapter.resolve / Studio lookup dict (no public "found" key).
    if "found" not in data and ("entity" in data or "id" in data or "path" in data):
        validity = _object_validity(data)
        if validity is True:
            return {"presence": LIVE, "is_live": True, "is_absent": False, "reason": "raw-live"}
        if validity is False:
            return {"presence": TOMBSTONE, "is_live": False, "is_absent": False, "reason": "raw-tombstone"}
        return {"presence": UNKNOWN, "is_live": False, "is_absent": False, "reason": "raw-validity-unknown"}

    if "found" not in data:
        return {"presence": UNKNOWN, "is_live": False, "is_absent": False, "reason": "missing-found"}

    found = data.get("found")
    if found is False:
        return {"presence": ABSENT, "is_live": False, "is_absent": True, "reason": "found-false"}
    if found is not True:
        return {"presence": UNKNOWN, "is_live": False, "is_absent": False, "reason": "found-not-boolean"}

    obj = _as_mapping(data.get("object"))
    object_validity = _object_validity(obj)
    if object_validity is False:
        return {"presence": TOMBSTONE, "is_live": False, "is_absent": False, "reason": "object-isvalid-false"}
    if object_validity is True:
        return {"presence": LIVE, "is_live": True, "is_absent": False, "reason": "object-isvalid-true"}

    # Public default find already filtered tombstones. Top-level isValid may
    # be omitted (logs 127/140) or null; that is not death. An explicit
    # top-level isValid False would be inconsistent with found=True on the
    # default path and is not treated as live.
    top_valid = data.get("isValid") if "isValid" in data else None
    if top_valid is False:
        return {"presence": TOMBSTONE, "is_live": False, "is_absent": False, "reason": "top-level-isvalid-false"}
    return {"presence": LIVE, "is_live": True, "is_absent": False, "reason": "found-true-isvalid-omitted"}


def public_object_is_live(payload: Any) -> bool:
    return classify_fmod_find_result(payload)["is_live"] is True


def public_object_is_absent(payload: Any) -> bool:
    return classify_fmod_find_result(payload)["is_absent"] is True
