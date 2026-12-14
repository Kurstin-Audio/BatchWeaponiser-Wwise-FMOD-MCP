"""Bounded official Wwise queries (WAQL or from/transform).

ak.wwise.core.object.get accepts either a WAQL string or a deprecated
from+transform query. Official transform range [start, end] is a result
window (the official example [0, 100] is the first 100 items). That window
is not a proven server-side query-cost cap: an expensive from clause can
still run before the window is applied.

Raw WAQL cannot officially attach transform in the same call, so a WAQL
result is sliced to the product return budget and marked truncated when
more rows were returned. That budget is a return cap, not a proven
server-side WAQL cost cap.

Default product safety therefore also refuses official from search / WAQL
from search, which has no proven cost cap and previously hung a WAMP
session. Callers may pass ack_unbounded_search=true to admit the official
search form, but the product still applies the WAAPI call timeout. A
timeout is not a successful query and must not be retried as a replay of
a spent apply token.
"""

from __future__ import annotations

import re
from typing import Any, Mapping

from batchweaponiser.wwise.wwise_apply_authorization import (
    E_INVALID_ARGUMENT,
    E_QUERY_BUDGET_REQUIRED,
    E_QUERY_REQUIRED,
    E_QUERY_UNBOUNDED_SEARCH,
    WwiseApplyRefused,
)

DEFAULT_QUERY_LIMIT = 50
MAX_QUERY_LIMIT = 200
DEFAULT_RETURN_FIELDS = ["id", "name", "type", "path"]
_FROM_SEARCH_RE = re.compile(r"\bfrom\s+search\b", re.IGNORECASE)


def _limit_value(data: Mapping[str, Any]) -> int:
    raw = data.get("limit")
    if raw is None:
        return DEFAULT_QUERY_LIMIT
    try:
        limit = int(raw)
    except (TypeError, ValueError) as exc:
        raise WwiseApplyRefused("Query limit must be an integer.", E_QUERY_BUDGET_REQUIRED) from exc
    if limit < 1 or limit > MAX_QUERY_LIMIT:
        raise WwiseApplyRefused(
            "Query limit must be between 1 and " + str(MAX_QUERY_LIMIT) + ".",
            E_QUERY_BUDGET_REQUIRED,
            limit=limit,
            max_limit=MAX_QUERY_LIMIT,
        )
    return limit


def _return_fields(data: Mapping[str, Any]) -> list[str]:
    fields = data.get("return_fields") or data.get("return") or list(DEFAULT_RETURN_FIELDS)
    if isinstance(fields, str):
        fields = [fields]
    cleaned = [str(item).strip() for item in fields if str(item or "").strip()]
    return cleaned or list(DEFAULT_RETURN_FIELDS)


def _is_unbounded_search(waql: str, from_clause: Any) -> bool:
    if waql and _FROM_SEARCH_RE.search(waql):
        return True
    if isinstance(from_clause, Mapping) and "search" in from_clause:
        return True
    return False


def admit_wwise_query(data: Mapping[str, Any]) -> dict[str, Any]:
    waql = str(data.get("waql") or "").strip()
    from_clause = data.get("from")
    if waql and from_clause:
        raise WwiseApplyRefused(
            "A query may use official waql or from, not both.",
            E_INVALID_ARGUMENT,
        )
    if not waql and not from_clause:
        raise WwiseApplyRefused(
            "A bounded query requires official waql or from.",
            E_QUERY_REQUIRED,
        )
    if _is_unbounded_search(waql, from_clause) and data.get("ack_unbounded_search") is not True:
        raise WwiseApplyRefused(
            "Official from search / WAQL from search has no proven query-cost cap and is refused by default. "
            "A return limit is not a server-side cost cap. Pass ack_unbounded_search=true only if you accept the official search form under the WAAPI call timeout.",
            E_QUERY_UNBOUNDED_SEARCH,
        )
    limit = _limit_value(data)
    transform = list(data.get("transform") or [])
    if any(isinstance(item, Mapping) and "range" in item for item in transform):
        raise WwiseApplyRefused(
            "Provide limit; the product applies the official transform range result window.",
            E_QUERY_BUDGET_REQUIRED,
        )
    args: dict[str, Any] = {"options": {"return": _return_fields(data)}}
    bound = "return_slice"
    official_result_window = False
    if from_clause:
        if not isinstance(from_clause, Mapping):
            raise WwiseApplyRefused("from must be an official object.get from clause.", E_INVALID_ARGUMENT)
        transform = list(transform)
        transform.append({"range": [0, limit + 1]})  # official [0,100] example is the first 100; +1 detects truncation
        args["from"] = dict(from_clause)
        if transform:
            args["transform"] = transform
        bound = "official_transform_range"
        official_result_window = True
    else:
        args["waql"] = waql
    return {
        "args": args,
        "limit": limit,
        "bound": bound,
        "official_result_window": official_result_window,
        "waapi": "ak.wwise.core.object.get",
        "waql_server_cost_capped": False,
        "note": (
            "Official transform range is a result window, not a proven query-cost cap. "
            "Raw WAQL is return-sliced only."
        ),
    }


def apply_wwise_query(service: Any, admission: Mapping[str, Any]) -> dict[str, Any]:
    raw = service.call("ak.wwise.core.object.get", dict(admission["args"])) or {}
    rows = [dict(item) for item in raw.get("return") or [] if isinstance(item, Mapping)]
    limit = int(admission["limit"])
    truncated = len(rows) > limit
    return {
        "objects": rows[:limit],
        "returned": min(len(rows), limit),
        "official_returned": len(rows),
        "limit": limit,
        "truncated": truncated,
        "bound": admission.get("bound"),
        "official_result_window": admission.get("official_result_window"),
        "waql_server_cost_capped": False,
        "note": admission.get("note"),
        "waapi": "ak.wwise.core.object.get",
    }


def official_platforms_and_languages(identity: Mapping[str, Any] | None) -> dict[str, Any]:
    from batchweaponiser.wwise.wwise_soundbank_build import project_output_layout

    layout = project_output_layout((identity or {}).get("raw") or identity or {})
    return {
        "project_path": layout.get("project_path"),
        "platforms": layout.get("platforms") or [],
        "languages": layout.get("languages") or [],
        "currentPlatformId": layout.get("currentPlatformId"),
        "currentLanguageId": layout.get("currentLanguageId"),
        "referenceLanguageId": layout.get("referenceLanguageId"),
        "source": "ak.wwise.core.getProjectInfo",
    }
