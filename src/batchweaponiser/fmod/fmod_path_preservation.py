"""Canonical reachable-graph evidence and exact rename/move delta validation.

All declared relationships are retained, including their ordering/cardinality.
Reachability is deliberately not represented as authoring ownership or proof
that external path consumers have been reviewed.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from typing import Any

from batchweaponiser.fmod.fmod_path_changes import predict_path_change

GUID = re.compile(r"\{[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}\}")


def digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
        separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()


def normalize_preservation_graph(payload: dict[str, Any], *, reader_sha256: str,
                                 expected_roots: list[str]) -> dict[str, Any]:
    result = copy.deepcopy(payload)
    result["reader_sha256"] = reader_sha256
    problems = list(result.get("problems") or [])
    result["preservation_sha256"] = None
    try:
        if (result.get("schema") != 1 or not isinstance(result.get("project_path"), str)
                or not result["project_path"] or not GUID.fullmatch(str(result.get("workspace_id")))
                or not re.fullmatch(r"[0-9a-f]{64}", reader_sha256)):
            raise ValueError("preservation graph identity/schema is missing")
        roots = result.get("roots")
        if (not isinstance(roots, list) or not roots or len(set(roots)) != len(roots)
                or sorted(roots) != sorted(expected_roots)):
            raise ValueError("preservation roots differ from the exact requested inventory")
        nodes = result.get("nodes")
        if not isinstance(nodes, list) or not nodes or len(nodes) > 20000:
            raise ValueError("preservation nodes must be a nonempty bounded array")
        ids = {row["id"]: row for row in nodes}
        if len(ids) != len(nodes) or any(root not in ids for root in roots):
            raise ValueError("preservation graph has duplicate IDs or missing roots")
        def scalar(value: Any) -> bool:
            return value is None or type(value) in (str, bool, int) or (type(value) is float and math.isfinite(value))
        optional_unset = {
            "MasterEventFolder": ["name"],
            "Workspace": ["builtBanksEncryptionKey", "builtBanksOutputDirectory"],
            "WorkspaceChangelist": ["filesOnHold", "filesExplicitlyLocked"],
            "ProjectSettings": ["openWindows", "windowLayout"],
            "SnapshotList": ["name"],
            "SingleSound": ["name"],
            "MasterAssetFolder": ["dawProjectSourceDirectory", "assetPath", "assetDirectory"],
            "MasterTagFolder": ["name"],
            "EventSound": ["name"],
            "CommandSound": ["name"],
            "GameParameter": ["enumerationLabels", "initialValue"]
        }
        binary_bytes = 0
        def binary(value: Any) -> bool:
            nonlocal binary_bytes
            if (type(value) is not dict or set(value) != {"$type", "hex"}
                    or value["$type"] != "ArrayBuffer" or type(value["hex"]) is not str
                    or len(value["hex"]) > 131072 or not re.fullmatch(r"(?:[0-9a-f]{2})*", value["hex"])):
                return False
            binary_bytes += len(value["hex"]) // 2
            if binary_bytes > 500000:
                raise ValueError("preservation binary property budget exceeded")
            return True
        for row in nodes:
            if set(row) != {"id", "entity", "path", "properties", "relationships"}:
                raise ValueError("unexpected preservation node shape")
            if (not GUID.fullmatch(str(row["id"])) or not isinstance(row["entity"], str) or not row["entity"]
                    or (row["path"] is not None and not isinstance(row["path"], str))):
                raise ValueError("invalid preservation node identity")
            props, relations = row["properties"], row["relationships"]
            if not isinstance(props, dict) or not isinstance(relations, dict):
                raise ValueError("preservation maps are unreadable")
            for key, value in props.items():
                if (not isinstance(key, str) or not key or not (scalar(value) or binary(value)
                        or ((key == "note" or key in optional_unset.get(row["entity"], ())) and value == {"$type": "Undefined"})
                        or (isinstance(value, list) and len(value) <= 4096 and all(scalar(v) for v in value)))):
                    raise ValueError("unsupported preservation property")
            for key, relation in relations.items():
                if (not isinstance(key, str) or not key or not isinstance(relation, dict)
                        or set(relation) != {"cardinality", "ordered", "destinations"}
                        or relation["cardinality"] not in {"ToOne", "ToMany"}
                        or type(relation["ordered"]) is not bool or not isinstance(relation["destinations"], list)):
                    raise ValueError("unreadable preservation relationship contract")
                ds = relation["destinations"]
                if (len(set(ds)) != len(ds) or any(ref not in ids for ref in ds)
                        or (relation["cardinality"] == "ToOne" and len(ds) > 1)):
                    raise ValueError("preservation relationship has duplicate or missing destinations")
                if not relation["ordered"]:
                    ds.sort()
        reachable, pending = set(), list(roots)
        while pending:
            identifier = pending.pop()
            if identifier in reachable:
                continue
            reachable.add(identifier)
            pending.extend(ref for rel in ids[identifier]["relationships"].values() for ref in rel["destinations"])
        if reachable != set(ids):
            raise ValueError("preservation graph contains unreachable or wrong-root nodes")
        result["roots"] = sorted(roots)
        result["nodes"] = sorted(nodes, key=lambda row: row["id"])
        if type(result.get("truncated")) is not bool or result["truncated"]:
            raise ValueError("preservation graph is truncated or its completeness is unknown")
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        problems.append(str(exc))
    result["problems"] = sorted(set(problems))
    result["reachable_complete"] = not problems
    result["external_consumers_verified"] = False
    result["executable"] = False
    if not problems:
        result["preservation_sha256"] = digest({key: result[key] for key in
            ("schema", "project_path", "workspace_id", "reader_sha256", "roots", "nodes")})
    return result


MAX_PRESERVATION_PAGES = 32


def assemble_preservation_pages(read_page):
    """Join consistent snapshot pages of one finished walk.

    Pages may not drop edges, skip indexes, change identity, or mark a
    truncated walk complete. Callers still run two full assemblies and
    normalize the concatenated inventory.
    """
    first = read_page(0)
    if type(first) is not dict:
        raise ValueError("preservation read returned no structured evidence")
    payload = dict(first)
    if "page_count" not in payload and "page" not in payload and "start_index" not in payload:
        return payload
    page_count = payload.get("page_count", 1)
    total_nodes = payload.get("total_nodes")
    if (type(page_count) is not int or page_count < 1 or page_count > MAX_PRESERVATION_PAGES
            or payload.get("page") not in (0, None)
            or payload.get("start_index") not in (0, None)
            or (total_nodes is not None and (type(total_nodes) is not int or total_nodes < 0 or total_nodes > 20000))):
        raise ValueError("preservation page inventory is unreadable")
    if payload.get("truncated") is True or payload.get("problems"):
        return payload
    nodes = list(payload.get("nodes") or [])
    identity = {key: payload.get(key) for key in ("schema", "project_path", "workspace_id", "roots",
                                                  "page_count", "total_nodes")}
    for index in range(1, page_count):
        page = read_page(index)
        if type(page) is not dict:
            raise ValueError("preservation page returned no structured evidence")
        if any(page.get(key) != identity[key] for key in identity):
            raise ValueError("preservation pages disagree about the same walk")
        if page.get("page") != index:
            raise ValueError("preservation page index is out of order")
        if page.get("start_index") != len(nodes):
            raise ValueError("preservation pages have a gap or overlap")
        if page.get("truncated") is True or page.get("problems"):
            raise ValueError("preservation page is truncated or incomplete")
        chunk = page.get("nodes")
        if type(chunk) is not list:
            raise ValueError("preservation page nodes are unreadable")
        nodes.extend(chunk)
        if len(nodes) > 20000:
            raise ValueError("preservation nodes must be a nonempty bounded array")
    if total_nodes is not None and len(nodes) != total_nodes:
        raise ValueError("assembled preservation pages disagree with total_nodes")
    payload["nodes"] = nodes
    payload["page"] = 0
    payload["start_index"] = 0
    payload["page_count"] = 1
    payload["total_nodes"] = len(nodes)
    payload["truncated"] = False
    return payload


def preservation_roots(namespace: dict[str, Any]) -> list[str]:

    """Namespace objects plus observed consumers; these are read roots, not grants."""
    return sorted({row["id"] for row in namespace["nodes"]}
                  | {row["id"] for row in namespace["known_consumers"]})


def verify_path_preservation_delta(before: dict[str, Any], after: dict[str, Any],
                                   namespace: dict[str, Any], change: dict[str, Any]) -> dict[str, Any]:
    """Verify one step's entire reachable graph. Batches must read after each step."""
    preview, _ = predict_path_change(namespace, change)
    roots = preservation_roots(namespace)
    for graph in (before, after):
        verified = normalize_preservation_graph(graph, reader_sha256=graph.get("reader_sha256", ""), expected_roots=roots)
        if (not verified["reachable_complete"] or not graph.get("preservation_sha256")
                or verified["preservation_sha256"] != graph["preservation_sha256"]
                or graph.get("project_path") != namespace["project_path"]
                or graph.get("workspace_id") != namespace["workspace_id"]):
            raise ValueError("preservation evidence is incomplete, changed, or from another project")
    expected = copy.deepcopy(before)
    rows = {row["id"]: row for row in expected["nodes"]}
    observed = {row["id"]: row for row in after["nodes"]}
    for node in namespace["nodes"]:
        row = rows[node["id"]]
        if (row["entity"] != node["entity"] or (node["entity"] == "Event" and row["path"] != node["path"])
                or (node["entity"] != "MasterEventFolder" and row["properties"].get("name") != node["name"])):
            raise ValueError("preservation graph disagrees with namespace identity/path")
    for transition in preview["path_changes"]:
        row = rows[transition["id"]]
        if row["path"] == transition["before"]:
            row["path"] = transition["after"]
    target = rows[preview["target_id"]]
    if not preview["idempotent"] and preview["action"] == "set_name":
        if target["properties"].get("name") != preview["expected_name"]:
            raise ValueError("rename requires an exact before-name property")
        target["properties"]["name"] = preview["new_name"]
    if not preview["idempotent"] and preview["action"] == "move_object":
        source, destination = preview["expected_parent_id"], preview["new_parent_id"]
        relation = target["relationships"].get("folder", {})
        if relation.get("cardinality") != "ToOne" or relation.get("destinations") != [source]:
            raise ValueError("move requires an exact folder relationship")
        relation["destinations"] = [destination]
        for parent, remove in ((source, True), (destination, False)):
            items = rows[parent]["relationships"].get("items", {})
            ds = items.get("destinations")
            if items.get("cardinality") != "ToMany" or not isinstance(ds, list):
                raise ValueError("move requires complete parent items relationships")
            identifier = preview["target_id"]
            if remove:
                if ds.count(identifier) != 1:
                    raise ValueError("move source does not contain exactly the target")
                ds.remove(identifier)
            else:
                if identifier in ds:
                    raise ValueError("move destination already contains target")
                actual = observed.get(parent, {}).get("relationships", {}).get("items", {}).get("destinations", [])
                if actual.count(identifier) != 1:
                    raise ValueError("move destination did not gain exactly the target")
                # Authorize only this browser membership insertion; preserve all
                # pre-existing siblings' relative order. Never exempt sound order.
                ds.insert(actual.index(identifier), identifier)
    predicted = normalize_preservation_graph(expected, reader_sha256=before["reader_sha256"], expected_roots=roots)
    if not predicted["reachable_complete"] or predicted["preservation_sha256"] != after["preservation_sha256"]:
        raise ValueError("path change altered unreviewed reachable graph content")
    return {"reachable_graph_delta_verified": True, "preservation_sha256": after["preservation_sha256"],
            "external_consumers_verified": False, "executable": False}
