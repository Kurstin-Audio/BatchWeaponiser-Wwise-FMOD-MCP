"""Adapter registry.

Adapters are constructed lazily and cached per target. This matters for two
reasons: importing the package must not require a backend's client library to be
installed, and constructing an adapter must not open a connection.
"""

from __future__ import annotations

import threading

from batchweaponiser.core.base import (
    AdapterError,
    BackendAdapter,
    BackendInfo,
    Capability,
    CapabilityUnsupported,
    Target,
    TransactionHandle,
    UnknownTarget,
)

__all__ = [
    "AdapterError",
    "BackendAdapter",
    "BackendInfo",
    "Capability",
    "CapabilityUnsupported",
    "Target",
    "TransactionHandle",
    "UnknownTarget",
    "get_adapter",
    "reset_adapters",
    "known_targets",
]

_LOCK = threading.RLock()
_ADAPTERS: dict[str, BackendAdapter] = {}


def known_targets() -> tuple[str, ...]:
    return ("wwise", "fmod")


def get_adapter(target: str | None = None) -> BackendAdapter:
    """Return the cached adapter for ``target``, constructing it on first use.

    ``target`` defaults to ``"wwise"`` so that every plan and preset predating
    the multi-backend split keeps resolving to the backend it was written for.
    """

    resolved = target or "wwise"
    if resolved not in known_targets():
        raise UnknownTarget(
            f"Unknown plan target '{resolved}'. Known targets: {', '.join(known_targets())}."
        )
    with _LOCK:
        adapter = _ADAPTERS.get(resolved)
        if adapter is None:
            adapter = _construct(resolved)
            _ADAPTERS[resolved] = adapter
        return adapter


def reset_adapters() -> None:
    """Drop cached adapters. Used by tests and by server service teardown."""
    with _LOCK:
        _ADAPTERS.clear()


def _construct(target: str) -> BackendAdapter:
    # Imported inside the function so that a missing client library for one
    # backend cannot break the other.
    if target == "wwise":
        from batchweaponiser.wwise.waapi_adapter import WaapiBackendAdapter

        return WaapiBackendAdapter()
    if target == "fmod":
        from batchweaponiser.fmod.fmod_adapter import FmodBackendAdapter

        return FmodBackendAdapter()
    raise UnknownTarget(f"No adapter constructor for target '{target}'.")
