"""In-process Wwise apply preview tokens and stable refusal codes.

A public write goes through apply_operation_plan. The default is a dry-run
preview that mints a one-time token bound to the live project path and the
canonical plan content. A later write must echo that project path and spend
the same unused, unexpired token. Editing the plan, pointing at a different
project, replaying a spent token, or waiting until expiry all fail closed
with a stable error_code.

The token store is process-local. It is not a cross-process lock and does
not survive MCP process exit. The existing apply_lock remains an in-process
RLock on each WwiseWaapi / MCP process; this module does not widen that.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping

# 15 minutes matches the established FMOD apply confirmation window, so a
# reviewed Wwise preview does not silently live forever.
WWISE_APPLY_TOKEN_TTL_SECONDS = 15 * 60
WWISE_APPLY_TOKEN_STAGE = "apply"
WWISE_APPLY_TOKEN_TARGET = "wwise"
WWISE_APPLY_LOCK_SCOPE = "in-process"

# Plan fields that validation or preview metadata may rewrite. They must not
# invalidate a token; editing an operation's content must.
_VOLATILE_PLAN_FIELDS = frozenset(
    {
        "status",
        "created_at",
        "summary",
        "warnings",
        "errors",
        "plan_hash",
        "ok",
        "dry_run",
        "confirmation",
        "results",
        "token",
        "error",
        "error_code",
        "saved",
        "save_error",
        "writes_applied",
        "writes_may_have_applied",
        "wwise_writes_applied",
        "wwise_writes_state",
        "filesystem_writes_applied",
        "filesystem_writes_state",
        "partial_filesystem_writes",
        "rollback_attempted",
        "rollback_confirmed",
        "rollback_skipped_reason",
        "rolled_back",
        "state_uncertain",
        "wwise_state_uncertain",
        "filesystem_state_uncertain",
        "verify_failed",
        "next_step",
        "project_path",
        "project_name",
        "apply_lock_scope",
        "required_acknowledgements",
    }
)
_VOLATILE_OP_FIELDS = frozenset({"status", "warnings", "errors"})

# Stable public codes. New codes can be added; existing names stay.
E_TOKEN_REQUIRED = "E_TOKEN_REQUIRED"
E_TOKEN_INVALID = "E_TOKEN_INVALID"
E_TOKEN_SPENT = "E_TOKEN_SPENT"
E_TOKEN_EXPIRED = "E_TOKEN_EXPIRED"
E_TOKEN_STAGE_MISMATCH = "E_TOKEN_STAGE_MISMATCH"
E_TOKEN_PLAN_MISMATCH = "E_TOKEN_PLAN_MISMATCH"
E_TOKEN_PLAN_CHANGED = "E_TOKEN_PLAN_CHANGED"
E_TOKEN_PROJECT_MISMATCH = "E_TOKEN_PROJECT_MISMATCH"
E_CONFIRM_PROJECT_PATH_REQUIRED = "E_CONFIRM_PROJECT_PATH_REQUIRED"
E_PROJECT_MISMATCH = "E_PROJECT_MISMATCH"
E_PROJECT_IDENTITY_UNAVAILABLE = "E_PROJECT_IDENTITY_UNAVAILABLE"
E_APPLY_EXCEPTION = "E_APPLY_EXCEPTION"
E_APPLY_FAILED = "E_APPLY_FAILED"
E_ROLLBACK_CONFIRMED = "E_ROLLBACK_CONFIRMED"
E_ROLLBACK_UNCONFIRMED = "E_ROLLBACK_UNCONFIRMED"
E_ROLLBACK_SKIPPED_UNCERTAIN = "E_ROLLBACK_SKIPPED_UNCERTAIN"
E_FILESYSTEM_LEFTOVERS = "E_FILESYSTEM_LEFTOVERS"
E_VERIFY_FAILED = "E_VERIFY_FAILED"
E_SAVE_FAILED = "E_SAVE_FAILED"
E_TARGET_NOT_FOUND = "E_TARGET_NOT_FOUND"
E_WORK_UNIT_NOT_UNDOABLE = "E_WORK_UNIT_NOT_UNDOABLE"
E_DELETE_SCOPE_UNRESOLVED = "E_DELETE_SCOPE_UNRESOLVED"
E_BANK_NOT_FOUND = "E_BANK_NOT_FOUND"
E_GENERATE_BANKS_REQUIRED = "E_GENERATE_BANKS_REQUIRED"
E_GENERATE_PLATFORM_REQUIRED = "E_GENERATE_PLATFORM_REQUIRED"
E_GENERATE_LANGUAGE_REQUIRED = "E_GENERATE_LANGUAGE_REQUIRED"
E_CLEAR_CACHE_NOT_ACKED = "E_CLEAR_CACHE_NOT_ACKED"
E_CONVERT_SOURCE_MISSING = "E_CONVERT_SOURCE_MISSING"
E_INVALID_ARGUMENT = "E_INVALID_ARGUMENT"
E_OUTPUT_OVERWRITE_NOT_ACKED = "E_OUTPUT_OVERWRITE_NOT_ACKED"
E_QUERY_REQUIRED = "E_QUERY_REQUIRED"
E_QUERY_BUDGET_REQUIRED = "E_QUERY_BUDGET_REQUIRED"
E_TRANSPORT_NOT_FOUND = "E_TRANSPORT_NOT_FOUND"
E_RUNTIME_NOT_AUTHORING = "E_RUNTIME_NOT_AUTHORING"
E_SESSION_MIXED = "E_SESSION_MIXED"
E_QUERY_UNBOUNDED_SEARCH = "E_QUERY_UNBOUNDED_SEARCH"
E_WAAPI_TIMEOUT = "E_WAAPI_TIMEOUT"


WWISE_APPLY_ERROR_CODES = frozenset(
    {
        E_TOKEN_REQUIRED,
        E_TOKEN_INVALID,
        E_TOKEN_SPENT,
        E_TOKEN_EXPIRED,
        E_TOKEN_STAGE_MISMATCH,
        E_TOKEN_PLAN_MISMATCH,
        E_TOKEN_PLAN_CHANGED,
        E_TOKEN_PROJECT_MISMATCH,
        E_CONFIRM_PROJECT_PATH_REQUIRED,
        E_PROJECT_MISMATCH,
        E_PROJECT_IDENTITY_UNAVAILABLE,
        E_APPLY_EXCEPTION,
        E_APPLY_FAILED,
        E_ROLLBACK_CONFIRMED,
        E_ROLLBACK_UNCONFIRMED,
        E_ROLLBACK_SKIPPED_UNCERTAIN,
        E_FILESYSTEM_LEFTOVERS,
        E_VERIFY_FAILED,
        E_SAVE_FAILED,
        E_TARGET_NOT_FOUND,
        E_WORK_UNIT_NOT_UNDOABLE,
        E_DELETE_SCOPE_UNRESOLVED,
        E_BANK_NOT_FOUND,
        E_GENERATE_BANKS_REQUIRED,
        E_GENERATE_PLATFORM_REQUIRED,
        E_GENERATE_LANGUAGE_REQUIRED,
        E_CLEAR_CACHE_NOT_ACKED,
        E_CONVERT_SOURCE_MISSING,
        E_INVALID_ARGUMENT,
        E_OUTPUT_OVERWRITE_NOT_ACKED,
        E_QUERY_REQUIRED,
        E_QUERY_BUDGET_REQUIRED,
        E_TRANSPORT_NOT_FOUND,
        E_RUNTIME_NOT_AUTHORING,
        E_SESSION_MIXED,
        E_QUERY_UNBOUNDED_SEARCH,
        E_WAAPI_TIMEOUT,
    }
)

_WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:/")


class WwiseApplyRefused(RuntimeError):
    """A public apply/preview was refused before any new Wwise write."""

    def __init__(self, message: str, error_code: str, **details: Any) -> None:
        if error_code not in WWISE_APPLY_ERROR_CODES:
            raise ValueError("Unknown Wwise apply error_code: " + error_code)
        super().__init__(message)
        self.error_code = error_code
        self.details = {"error_code": error_code, **details}

    def to_result(self, *, dry_run: bool | None = None) -> dict[str, Any]:
        data = {
            "ok": False,
            "error": str(self),
            "error_code": self.error_code,
            "writes_applied": False,
            "writes_may_have_applied": False,
            "wwise_writes_applied": False,
            "wwise_writes_state": "none",
            "filesystem_writes_applied": False,
            "filesystem_writes_state": "none",
            "partial_filesystem_writes": [],
            "rollback_attempted": False,
            "rollback_confirmed": False,
            "rollback_skipped_reason": "",
            "rolled_back": False,
            "state_uncertain": False,
            "wwise_state_uncertain": False,
            "filesystem_state_uncertain": False,
            "verify_failed": False,
            "saved": False,
            "apply_lock_scope": WWISE_APPLY_LOCK_SCOPE,
        }
        if dry_run is not None:
            data["dry_run"] = dry_run
        data.update(self.details)
        data["error_code"] = self.error_code
        data["ok"] = False
        data["writes_applied"] = False
        return data


def normalize_project_path(path: str) -> str:
    """Compare Windows and WAAPI paths without treating slash or case as a change."""

    text = str(path or "").strip().replace("\\", "/")
    while "//" in text:
        text = text.replace("//", "/")
    if len(text) > 3 and text.endswith("/"):
        text = text[:-1]
    if _WINDOWS_DRIVE_RE.match(text):
        text = text[0].upper() + ":" + text[2:]
        return text.lower()
    return text


def canonical_wwise_plan_hash(plan: Mapping[str, Any]) -> str:
    """Hash of plan content, ignoring receipt and validation rewrites."""

    reduced: dict[str, Any] = {
        key: value for key, value in plan.items() if key not in _VOLATILE_PLAN_FIELDS
    }
    operations = []
    for op in plan.get("operations") or []:
        if isinstance(op, Mapping):
            operations.append(
                {key: value for key, value in op.items() if key not in _VOLATILE_OP_FIELDS}
            )
        else:
            operations.append(op)
    reduced["operations"] = operations
    blob = json.dumps(reduced, sort_keys=True, ensure_ascii=True, separators=(",", ":"), default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def first_stable_operation_error(result: Mapping[str, Any]) -> str | None:
    """Return a per-operation admission/apply code when no wider outcome applies."""

    records = list(result.get("results") or []) + list(result.get("operations") or [])
    for item in records:
        if not isinstance(item, Mapping):
            continue
        details = item.get("details") if isinstance(item.get("details"), Mapping) else {}
        for code in (item.get("error_code"), details.get("error_code")):
            if code in WWISE_APPLY_ERROR_CODES:
                return str(code)
    return None


def classify_wwise_apply_outcome(result: Mapping[str, Any]) -> str | None:
    """Stable code for a finished public apply. Does not invent success codes."""

    if result.get("waapi_timed_out") or result.get("error_code") == E_WAAPI_TIMEOUT:
        return E_WAAPI_TIMEOUT
    leftovers = list(result.get("partial_filesystem_writes") or [])
    filesystem_uncertain = bool(result.get("filesystem_state_uncertain"))
    if filesystem_uncertain or (
        leftovers
        and (
            result.get("rollback_attempted")
            or result.get("rollback_confirmed")
            or result.get("status") == "failed"
        )
    ):
        # Disk copies are not covered by Wwise undo. A successful generate or
        # convert lists written files without being leftovers; leftovers are
        # files that remain after a failed or rolled-back plan.
        return E_FILESYSTEM_LEFTOVERS
    if result.get("save_error"):
        return E_SAVE_FAILED
    if result.get("rollback_skipped_reason") or (
        result.get("state_uncertain") and not result.get("rollback_attempted")
    ):
        return E_ROLLBACK_SKIPPED_UNCERTAIN
    if result.get("rollback_attempted") and not result.get("rollback_confirmed"):
        return E_ROLLBACK_UNCONFIRMED
    admission = first_stable_operation_error(result)
    writes = bool(result.get("writes_applied") or result.get("writes_may_have_applied"))
    if result.get("rollback_confirmed"):
        # An empty undo group can be "confirmed" after an admission refusal.
        # That is not a restored write; keep the refusal code.
        if admission and not writes:
            return admission
        return E_ROLLBACK_CONFIRMED
    status = str(result.get("status") or "")
    if result.get("verify_failed") and status == "applied_with_verify_failures":
        return E_VERIFY_FAILED
    if status == "failed" or result.get("ok") is False:
        if admission:
            return admission
        return E_APPLY_FAILED
    return None


@dataclass(slots=True)
class WwiseApplyToken:
    token_id: str
    stage: str
    target: str
    project_path: str
    plan_id: str
    plan_hash: str
    issued_at: float
    expires_at: float
    consumed_at: float | None = None
    nonce: str = ""

    def to_public_confirmation(self) -> dict[str, Any]:
        return {
            "token": self.token_id,
            "stage": self.stage,
            "expires_at": self.expires_at,
            "plan_id": self.plan_id,
            "plan_hash": self.plan_hash,
            "project_path": self.project_path,
            "apply_lock_scope": WWISE_APPLY_LOCK_SCOPE,
        }


class WwiseApplyTokenStore:
    """Process-local one-time tokens. Not shared across MCP processes."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._tokens: dict[str, WwiseApplyToken] = {}

    def reset(self) -> None:
        with self._lock:
            self._tokens.clear()

    def mint(
        self,
        *,
        project_path: str,
        plan_id: str,
        plan: Mapping[str, Any],
        now: float | None = None,
        ttl_seconds: int = WWISE_APPLY_TOKEN_TTL_SECONDS,
    ) -> WwiseApplyToken:
        live_path = str(project_path or "").strip()
        if not live_path:
            raise WwiseApplyRefused(
                "A Wwise apply token cannot be minted without a live project path.",
                E_PROJECT_IDENTITY_UNAVAILABLE,
            )
        moment = time.time() if now is None else now
        token = WwiseApplyToken(
            token_id="wtok_" + secrets.token_hex(16),
            stage=WWISE_APPLY_TOKEN_STAGE,
            target=WWISE_APPLY_TOKEN_TARGET,
            project_path=live_path,
            plan_id=str(plan_id),
            plan_hash=canonical_wwise_plan_hash(plan),
            issued_at=moment,
            expires_at=moment + int(ttl_seconds),
            nonce=secrets.token_hex(8),
        )
        with self._lock:
            self._tokens[token.token_id] = token
        return token

    def read(self, token_id: str) -> WwiseApplyToken:
        if not token_id:
            raise WwiseApplyRefused(
                "An Apply token is required. Run apply_operation_plan with dry_run=true first.",
                E_TOKEN_REQUIRED,
            )
        with self._lock:
            token = self._tokens.get(token_id)
        if token is None:
            raise WwiseApplyRefused(
                "No such Wwise Apply token: " + token_id,
                E_TOKEN_INVALID,
                token=token_id,
            )
        return token

    def spend(
        self,
        token_id: str,
        *,
        plan: Mapping[str, Any],
        plan_id: str,
        project_path: str,
        confirm_project_path: str,
        now: float | None = None,
    ) -> WwiseApplyToken:
        if not str(confirm_project_path or "").strip():
            raise WwiseApplyRefused(
                "confirm_project_path is required to spend a Wwise Apply token and must match the live project.",
                E_CONFIRM_PROJECT_PATH_REQUIRED,
            )
        moment = time.time() if now is None else now
        with self._lock:
            token = self._tokens.get(token_id or "")
            if token is None:
                raise WwiseApplyRefused(
                    "An Apply token is required. Run apply_operation_plan with dry_run=true first."
                    if not token_id
                    else "No such Wwise Apply token: " + token_id,
                    E_TOKEN_REQUIRED if not token_id else E_TOKEN_INVALID,
                    token=token_id or None,
                )
            if token.stage != WWISE_APPLY_TOKEN_STAGE or token.target != WWISE_APPLY_TOKEN_TARGET:
                raise WwiseApplyRefused(
                    "This token is not a Wwise Apply token.",
                    E_TOKEN_STAGE_MISMATCH,
                    token=token.token_id,
                    stage=token.stage,
                    target=token.target,
                )
            if token.consumed_at is not None:
                raise WwiseApplyRefused(
                    "Apply token was already spent at " + str(token.consumed_at) + ".",
                    E_TOKEN_SPENT,
                    token=token.token_id,
                    consumed_at=token.consumed_at,
                )
            if moment >= token.expires_at:
                raise WwiseApplyRefused(
                    "Apply token expired; run the dry-run again.",
                    E_TOKEN_EXPIRED,
                    token=token.token_id,
                    expires_at=token.expires_at,
                )
            if token.plan_id != str(plan_id):
                raise WwiseApplyRefused(
                    "This Apply token belongs to a different plan.",
                    E_TOKEN_PLAN_MISMATCH,
                    token=token.token_id,
                    token_plan_id=token.plan_id,
                    plan_id=str(plan_id),
                )
            current_hash = canonical_wwise_plan_hash(plan)
            if current_hash != token.plan_hash:
                raise WwiseApplyRefused(
                    "The plan changed after preview; run the dry-run again.",
                    E_TOKEN_PLAN_CHANGED,
                    token=token.token_id,
                    token_plan_hash=token.plan_hash,
                    plan_hash=current_hash,
                )
            token_key = normalize_project_path(token.project_path)
            live_key = normalize_project_path(project_path)
            confirm_key = normalize_project_path(confirm_project_path)
            if not live_key or token_key != live_key:
                raise WwiseApplyRefused(
                    "This Apply token belongs to a different Wwise project than the one currently open.",
                    E_TOKEN_PROJECT_MISMATCH,
                    token=token.token_id,
                    token_project_path=token.project_path,
                    project_path=project_path,
                )
            if confirm_key != live_key:
                raise WwiseApplyRefused(
                    "confirm_project_path does not match the live Wwise project path.",
                    E_PROJECT_MISMATCH,
                    confirm_project_path=confirm_project_path,
                    project_path=project_path,
                )
            token.consumed_at = moment
            return token


_STORE = WwiseApplyTokenStore()


def get_wwise_apply_token_store() -> WwiseApplyTokenStore:
    return _STORE


def reset_wwise_apply_tokens() -> None:
    _STORE.reset()


def require_confirm_matches_live(confirm_project_path: str, live_project_path: str) -> None:
    if not str(confirm_project_path or "").strip():
        return
    if normalize_project_path(confirm_project_path) != normalize_project_path(live_project_path):
        raise WwiseApplyRefused(
            "confirm_project_path does not match the live Wwise project path.",
            E_PROJECT_MISMATCH,
            confirm_project_path=confirm_project_path,
            project_path=live_project_path,
        )


def preview_wwise_apply(
    *,
    plan: Mapping[str, Any],
    plan_id: str,
    identity: Mapping[str, Any],
    service: Any,
    confirm_project_path: str = "",
    now: float | None = None,
) -> dict[str, Any]:
    live_path = str(identity.get("project_path") or "").strip()
    if not live_path:
        raise WwiseApplyRefused(
            "The open Wwise project path is unavailable; no Apply token was issued.",
            E_PROJECT_IDENTITY_UNAVAILABLE,
        )
    require_confirm_matches_live(confirm_project_path, live_path)
    plan_data = dict(plan)
    plan_hash = canonical_wwise_plan_hash(plan)
    plan_data["plan_hash"] = plan_hash
    result = {
        "ok": True,
        "dry_run": True,
        "writes_applied": False,
        "writes_may_have_applied": False,
        "wwise_writes_applied": False,
        "wwise_writes_state": "none",
        "filesystem_writes_applied": False,
        "filesystem_writes_state": "none",
        "partial_filesystem_writes": [],
        "rollback_attempted": False,
        "rollback_confirmed": False,
        "rollback_skipped_reason": "",
        "rolled_back": False,
        "state_uncertain": False,
        "wwise_state_uncertain": False,
        "filesystem_state_uncertain": False,
        "verify_failed": False,
        "saved": False,
        "plan": plan_data,
        "plan_id": plan_id,
        "plan_hash": plan_hash,
        "project_path": live_path,
        "project_name": str(identity.get("project_name") or ""),
        "apply_lock_scope": WWISE_APPLY_LOCK_SCOPE,
    }
    from batchweaponiser.wwise.wwise_plan_preview import attach_wwise_operation_previews

    attach_wwise_operation_previews(result, service, plan, identity)
    if not result["ok"]:
        return result
    minted = _STORE.mint(project_path=live_path, plan_id=plan_id, plan=plan, now=now)
    result["confirmation"] = minted.to_public_confirmation()
    result["next_step"] = (
        "Review the plan and live project identity, then call apply_operation_plan "
        "again with dry_run=false, confirm_project_path equal to the live project "
        "path, and this one-time token. The token is stored in-process only and "
        "is not a cross-process lock."
    )
    return result


def spend_wwise_apply_token(
    *,
    token: str | None,
    plan: Mapping[str, Any],
    plan_id: str,
    identity: Mapping[str, Any],
    confirm_project_path: str,
    now: float | None = None,
) -> WwiseApplyToken:
    live_path = str(identity.get("project_path") or "").strip()
    if not live_path:
        raise WwiseApplyRefused(
            "The open Wwise project path is unavailable; the token was not spent.",
            E_PROJECT_IDENTITY_UNAVAILABLE,
        )
    return _STORE.spend(
        token or "",
        plan=plan,
        plan_id=plan_id,
        project_path=live_path,
        confirm_project_path=confirm_project_path,
        now=now,
    )


def resolve_wwise_project_identity(service: Any) -> dict[str, Any]:
    """Read official project identity, or refuse with a stable code."""

    try:
        if hasattr(service, "get_project_identity"):
            identity = service.get_project_identity()
        else:
            if hasattr(service, "ensure_connected"):
                service.ensure_connected()
            project = {}
            if hasattr(service, "try_call"):
                project = service.try_call("ak.wwise.core.getProjectInfo") or {}
            elif hasattr(service, "call"):
                project = service.call("ak.wwise.core.getProjectInfo") or {}
            if not isinstance(project, dict):
                project = {}
            identity = {
                "project_path": str(project.get("path") or ""),
                "project_name": str(project.get("name") or ""),
                "raw": project,
            }
    except WwiseApplyRefused:
        raise
    except Exception as exc:
        raise WwiseApplyRefused(
            "The open Wwise project path is unavailable from ak.wwise.core.getProjectInfo: "
            + str(exc),
            E_PROJECT_IDENTITY_UNAVAILABLE,
        ) from exc
    if not isinstance(identity, Mapping) or not str(identity.get("project_path") or "").strip():
        raise WwiseApplyRefused(
            "The open Wwise project path is unavailable from ak.wwise.core.getProjectInfo.",
            E_PROJECT_IDENTITY_UNAVAILABLE,
        )
    return {
        "project_path": str(identity["project_path"]),
        "project_name": str(identity.get("project_name") or ""),
        "raw": identity.get("raw") if isinstance(identity.get("raw"), Mapping) else {},
    }


# Imported by tests that want to mint without going through the public tool.
__all__ = [
    "E_APPLY_EXCEPTION",
    "E_APPLY_FAILED",
    "E_CONFIRM_PROJECT_PATH_REQUIRED",
    "E_FILESYSTEM_LEFTOVERS",
    "E_PROJECT_IDENTITY_UNAVAILABLE",
    "E_PROJECT_MISMATCH",
    "E_ROLLBACK_CONFIRMED",
    "E_ROLLBACK_SKIPPED_UNCERTAIN",
    "E_ROLLBACK_UNCONFIRMED",
    "E_SAVE_FAILED",
    "E_TARGET_NOT_FOUND",
    "E_WORK_UNIT_NOT_UNDOABLE",
    "E_DELETE_SCOPE_UNRESOLVED",
    "E_BANK_NOT_FOUND",
    "E_GENERATE_BANKS_REQUIRED",
    "E_GENERATE_PLATFORM_REQUIRED",
    "E_GENERATE_LANGUAGE_REQUIRED",
    "E_CLEAR_CACHE_NOT_ACKED",
    "E_CONVERT_SOURCE_MISSING",
    "E_INVALID_ARGUMENT",
    "E_TOKEN_EXPIRED",
    "E_TOKEN_INVALID",
    "E_TOKEN_PLAN_CHANGED",
    "E_TOKEN_PLAN_MISMATCH",
    "E_TOKEN_PROJECT_MISMATCH",
    "E_TOKEN_REQUIRED",
    "E_TOKEN_SPENT",
    "E_TOKEN_STAGE_MISMATCH",
    "E_VERIFY_FAILED",
    "E_SESSION_MIXED",
    "E_RUNTIME_NOT_AUTHORING",
    "E_TRANSPORT_NOT_FOUND",
    "E_QUERY_BUDGET_REQUIRED",
    "E_QUERY_REQUIRED",
    "E_OUTPUT_OVERWRITE_NOT_ACKED",
    "E_WAAPI_TIMEOUT",
    "E_QUERY_UNBOUNDED_SEARCH",
    "WWISE_APPLY_ERROR_CODES",
    "WWISE_APPLY_LOCK_SCOPE",
    "WWISE_APPLY_TOKEN_STAGE",
    "WWISE_APPLY_TOKEN_TTL_SECONDS",
    "WwiseApplyRefused",
    "WwiseApplyToken",
    "WwiseApplyTokenStore",
    "canonical_wwise_plan_hash",
    "classify_wwise_apply_outcome",
    "get_wwise_apply_token_store",
    "normalize_project_path",
    "preview_wwise_apply",
    "require_confirm_matches_live",
    "reset_wwise_apply_tokens",
    "resolve_wwise_project_identity",
    "spend_wwise_apply_token",
]
