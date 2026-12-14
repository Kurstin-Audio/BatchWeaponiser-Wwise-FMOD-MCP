"""Domain Apply refusal exception, independent of the MCP interface layer.

Public callers should keep importing FmodApplyRefused from
batchweaponiser.mcp.fmod_apply_tools, which re-exports this class.
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any

from batchweaponiser.fmod.fmod_core import FmodOperationError


class FmodApplyRefused(RuntimeError):
    def __init__(self, message: str, **details: Any) -> None:
        super().__init__(message)
        self.details = details


def exception_details(exc: Exception) -> Any:
    """Bridge-aware exception details used when wrapping an Apply refusal."""
    if isinstance(exc, FmodOperationError):
        original = deepcopy(getattr(exc, "details", {}))
        retained = original if isinstance(original, dict) else {"additional_details": original}
        return {
            **retained,
            "bridge_code": exc.code,
            "bridge_function": exc.fn,
            "bridge_detail": deepcopy(exc.detail),
            "bridge_backtrace": deepcopy(exc.backtrace),
        }
    return deepcopy(getattr(exc, "details", {}))
