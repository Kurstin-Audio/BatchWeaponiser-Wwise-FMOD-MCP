"""Independent, exact permissions for path workflows; no mutation or token minting.

The caller supplies scope separately from the requested change. Folder permission
never expands to descendants and final-state equality never hides intermediate
path transitions. This is one gate, not proof of complete dependency coverage.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from batchweaponiser.fmod.fmod_path_changes import draft_path_change
from batchweaponiser.fmod.fmod_plan import is_safe_fmod_name


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
        separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()


def validate_path_authorization(snapshot: dict[str, Any], change: dict[str, Any],
                                scope: dict[str, Any]) -> dict[str, Any]:
    """Recompile trusted snapshot evidence; never accept caller-supplied previews."""
    preview = draft_path_change(snapshot, change)
    keys = {"namespace_sha256", "existing_objects", "path_transitions", "memberships", "deletions"}
    if not isinstance(scope, dict) or set(scope) != keys:
        raise ValueError("path_authorization_scope requires exactly " + ", ".join(sorted(keys)))
    if scope["namespace_sha256"] != snapshot["namespace_sha256"]:
        raise ValueError("path authorization namespace changed after review")
    if scope["deletions"] != []:
        raise ValueError("path authorization deletions must be an empty array")

    nodes = {row["id"]: row for row in snapshot["nodes"]}

    def resolve(ref: Any) -> str:
        if not isinstance(ref, str):
            raise ValueError("path authorization requires exact existing GUIDs or paths")
        matches = [row for row in nodes.values() if ref in (row["id"], row["path"])]
        if len(matches) != 1:
            raise ValueError("path authorization reference is missing or ambiguous: " + ref)
        return matches[0]["id"]

    def rows(key: str, fields: set[str], limit: int) -> list[dict[str, Any]]:
        value = scope[key]
        if not isinstance(value, list) or len(value) > limit:
            raise ValueError(key + " must be a bounded array")
        if any(not isinstance(row, dict) or set(row) != fields for row in value):
            raise ValueError(key + " entries require exactly " + ", ".join(sorted(fields)))
        return value

    allowed_fields: dict[str, set[str]] = {}
    for row in rows("existing_objects", {"ref", "allowed_fields"}, 5000):
        identifier = resolve(row["ref"])
        fields = row["allowed_fields"]
        if (not isinstance(fields, list) or not fields
                or any(not isinstance(field, str) or field not in {"name", "folder"} for field in fields)):
            raise ValueError("path fields must explicitly whitelist name or folder")
        if nodes[identifier]["entity"] == "MasterEventFolder":
            raise ValueError("the namespace root cannot receive mutable field permissions")
        allowed_fields.setdefault(identifier, set()).update(fields)

    transitions: set[tuple[str, str, str]] = set()
    for row in rows("path_transitions", {"ref", "before", "after"}, 10000):
        identifier = resolve(row["ref"])
        for field in ("before", "after"):
            path = row[field]
            if (not isinstance(path, str) or not path.startswith("event:/") or path == "event:/"
                    or any(part in {"", ".", ".."} or not is_safe_fmod_name(part)
                           for part in path[7:].split("/"))):
                raise ValueError("path permissions require exact before/after Event namespace paths")
        transitions.add((identifier, row["before"], row["after"]))

    memberships: set[tuple[str, str, str]] = set()
    for row in rows("memberships", {"parent", "child", "action"}, 400):
        parent, child = resolve(row["parent"]), resolve(row["child"])
        action = row["action"]
        if not isinstance(action, str) or action not in {"add", "remove"}:
            raise ValueError("membership action must be add or remove, never replace")
        if (nodes[parent]["entity"] not in {"MasterEventFolder", "EventFolder"}
                or nodes[child]["entity"] not in {"Event", "EventFolder"}
                or nodes[child]["containment"] != "folder" or parent == child):
            raise ValueError("membership permission requires an exact folder and browser child")
        memberships.add((parent, child, action))

    missing: list[str] = []
    steps = preview["steps"] if preview["kind"] == "fmod_path_impact_batch_preview" else [preview]
    for index, step in enumerate(steps, 1):
        if step["idempotent"]:
            continue
        identifier = step["target_id"]
        field = "name" if step["action"] == "set_name" else "folder"
        if field not in allowed_fields.get(identifier, set()):
            missing.append(f"step {index}: {identifier}.{field}")
        for row in step["path_changes"]:
            if (row["id"], row["before"], row["after"]) not in transitions:
                missing.append(f"step {index}: path {row['id']} {row['before']} -> {row['after']}")
        if step["expected_parent_id"] != step["new_parent_id"]:
            for parent, action in ((step["expected_parent_id"], "remove"), (step["new_parent_id"], "add")):
                if (parent, identifier, action) not in memberships:
                    missing.append(f"step {index}: {action} child {identifier} in parent {parent}")

    canonical = {"namespace_sha256": scope["namespace_sha256"], "deletions": [],
        "existing_objects": [{"ref": ref, "allowed_fields": sorted(fields)}
                             for ref, fields in sorted(allowed_fields.items())],
        "path_transitions": [{"ref": ref, "before": before, "after": after}
                             for ref, before, after in sorted(transitions)],
        "memberships": [{"parent": parent, "child": child, "action": action}
                        for parent, child, action in sorted(memberships)]}
    # Even a passing check is neither a token nor evidence of external safety.
    return {"authorization_verified": not missing, "problems": missing,
        "authorization_scope": canonical, "authorization_sha256": _digest(canonical),
        "review_sha256": _digest({"scope": canonical, "preview": preview}),
        "executable": False, "writes_performed": False,
        "authoring_graph_verified": False, "external_consumers_verified": False,
        "remaining_gates": ["Complete affected authoring graphs and dependencies",
                            "Explicit external coupling review",
                            "Token-bound execution and recovery journal", "Real Test canary"]}
