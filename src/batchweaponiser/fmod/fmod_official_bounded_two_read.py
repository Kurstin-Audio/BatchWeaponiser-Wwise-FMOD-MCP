"""Shared bounds for official Script Server two-read receipts.

A single unframed evaluate is still capped at the measured 64KiB request and
64KiB output. Two consistent passes may be composed, but the aggregate is not
unbounded just because each piece fit. Future sharding, if required, must
also stay inside these aggregate and node budgets and fail closed.
"""
from __future__ import annotations

from typing import Any, Mapping

OFFICIAL_BOUNDED_OUTPUT_BYTES = 65536
OFFICIAL_BOUNDED_AGGREGATE_OUTPUT_BYTES = 131072
OFFICIAL_BOUNDED_NODE_COUNT = 20000
OFFICIAL_TWO_READ_UNOBTAINED = "official schema, instance, or relationship two-read was not obtained live"


def utf8_size(value: Any) -> int:
    if type(value) is str:
        return len(value.encode("utf-8"))
    if type(value) is bytes:
        return len(value)
    return 0


def request_wire_bytes(script: str) -> int:
    return len((script + "\n").encode("utf-8"))


def reply_exceeds_output_bound(raw: Any) -> bool:
    return type(raw) is not str or utf8_size(raw) > OFFICIAL_BOUNDED_OUTPUT_BYTES


def aggregate_exceeds_output_bound(*parts: Any) -> bool:
    return sum(utf8_size(part) for part in parts) > OFFICIAL_BOUNDED_AGGREGATE_OUTPUT_BYTES


def instance_count(*groups: Any) -> int:
    total = 0
    for group in groups:
        if type(group) is list:
            total += len(group)
        elif isinstance(group, Mapping):
            total += len(group)
    return total


def instance_count_exceeds_node_bound(*groups: Any) -> bool:
    return instance_count(*groups) > OFFICIAL_BOUNDED_NODE_COUNT


def connection_identity(info: Any) -> tuple[Any, ...]:
    details = getattr(info, "details", None) or {}
    return (
        getattr(info, "connected", None),
        getattr(info, "target", None),
        getattr(info, "project_path", None),
        getattr(info, "project_key", None),
        getattr(info, "tool_version", None),
        details.get("workspace_id"),
    )


def live_identity_map(info: Any) -> dict[str, Any]:
    details = getattr(info, "details", None) or {}
    return {
        "project_path": getattr(info, "project_path", None),
        "workspace_id": details.get("workspace_id"),
    }
