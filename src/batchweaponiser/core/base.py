"""Backend-agnostic contract shared by the Wwise and FMOD authoring backends.

The executor historically talked to :class:`~batchweaponiser.wwise.waapi_core.WwiseWaapi`
directly. A second authoring tool (FMOD Studio, driven over its scripting TCP
port) has weaker guarantees than WAAPI: there is no undo-group equivalent, and
save and build are separate explicit steps. Rather than teaching the executor
about either tool, each backend declares what it can do and the executor refuses
anything undeclared.

Nothing here is Wwise- or FMOD-specific; see ``waapi_adapter`` and
``fmod_adapter`` for the concrete backends.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Literal, Protocol, runtime_checkable

Target = Literal["wwise", "fmod"]


class Capability(str, Enum):
    """What a backend can guarantee.

    The executor must never assume a capability. In particular
    ``NATIVE_TRANSACTION`` is what makes "roll the whole plan back" honest; a
    backend without it can only delete the objects it created and report
    precisely what changed.
    """

    #: Backend groups a plan into one undoable unit that can be cancelled
    #: wholesale (WAAPI undo groups). Absent for FMOD.
    NATIVE_TRANSACTION = "native_transaction"
    #: The committed transaction carries a human-readable label.
    UNDO_LABEL = "undo_label"
    #: Rollback relies on a content snapshot taken by us, not on the tool.
    SNAPSHOT_ROLLBACK = "snapshot_rollback"
    #: Writes stay in memory until an explicit save step.
    EXPLICIT_SAVE = "explicit_save"
    #: Backend can produce runtime artifacts (banks) as a separate step.
    EXPLICIT_BUILD = "explicit_build"
    #: Backend can prove "no edits are pending" before we write.
    DIRTY_STATE_GUARD = "dirty_state_guard"
    #: Objects addressable by a project path.
    PATH_LOOKUP = "path_lookup"
    #: Objects addressable by a stable GUID.
    GUID_LOOKUP = "guid_lookup"
    #: We can diff the whole project store and detect changes outside the plan.
    OUT_OF_SCOPE_DETECT = "out_of_scope_detect"
    #: Backend distinguishes "write definitely landed" from "unknown".
    STATE_UNCERTAINTY_REPORTING = "state_uncertainty_reporting"


class AdapterError(RuntimeError):
    """Base class for adapter-level failures."""


class CapabilityUnsupported(AdapterError):
    """Raised when a caller asks a backend for something it never declared."""

    def __init__(self, target: str, capability: Capability) -> None:
        super().__init__(
            f"Backend '{target}' does not declare capability '{capability.value}'."
        )
        self.target = target
        self.capability = capability


class UnknownTarget(AdapterError):
    """Raised for a plan target with no registered adapter."""


@dataclass(frozen=True, slots=True)
class BackendInfo:
    """Connection and identity snapshot, safe to return from a status tool.

    ``connected`` false is a normal answer, not an error: the status tool is the
    thing a user calls precisely when they suspect the tool is not running.
    """

    target: Target
    connected: bool
    tool_name: str
    tool_version: str = ""
    #: Comparable version, e.g. ``(2, 3, 6)`` for FMOD or ``(2023,)`` for Wwise.
    version_tuple: tuple[int, ...] = ()
    project_name: str = ""
    project_path: str = ""
    #: Stable per-project key used to namespace snapshots and presets.
    project_key: str = ""
    capabilities: frozenset[Capability] = frozenset()
    supported_operations: frozenset[str] = frozenset()
    unsupported_operations: frozenset[str] = frozenset()
    #: Which execution path answered, e.g. ``waapi`` or ``fmod-bridge-1.0.0``.
    executor_id: str = ""
    warnings: tuple[str, ...] = ()
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "target": self.target,
            "connected": self.connected,
            "tool_name": self.tool_name,
            "tool_version": self.tool_version,
            "version_tuple": list(self.version_tuple),
            "project_name": self.project_name,
            "project_path": self.project_path,
            "project_key": self.project_key,
            "capabilities": sorted(item.value for item in self.capabilities),
            "supported_operations": sorted(self.supported_operations),
            "unsupported_operations": sorted(self.unsupported_operations),
            "executor_id": self.executor_id,
            "warnings": list(self.warnings),
            "details": dict(self.details),
        }


@dataclass(frozen=True, slots=True)
class BackendMessages:
    """User-facing text on the shared apply path.

    These live on the adapter because the executor is shared: a warning that
    tells an FMOD user to "undo manually in Wwise" is worse than no warning.
    Each backend supplies wording that names its own tool and its own real
    recovery step -- FMOD has no undo history to send anyone to.
    """

    #: "{tool} validation skipped: {error}" -- emitted when a validate() run
    #: could not reach the backend and fell back to offline checks.
    validation_skipped: str = "{tool} validation skipped: {error}"
    #: Rollback was attempted and the backend did not confirm it.
    rollback_unconfirmed: str = (
        "Changes could not be rolled back automatically; partial changes may "
        "remain. Inspect {tool} and undo manually."
    )
    #: Commit itself failed, so the final state is unknown.
    commit_failed: str = (
        "Changes could not be committed cleanly; operation state is uncertain. "
        "Inspect {tool} before continuing: {error}"
    )
    #: A mutating call returned an uncertain result, so rollback was not even
    #: attempted -- claiming a rollback here would be a lie.
    rollback_skipped_uncertain: str = (
        "A mutating call returned an uncertain result; rollback cannot be "
        "confirmed automatically. Inspect {tool} and undo manually if needed."
    )

    def render(self, key: str, *, tool: str, error: object = "") -> str:
        template = getattr(self, key)
        return template.format(tool=tool, error=error)


@dataclass(slots=True)
class TransactionHandle:
    """Per-plan write scope.

    ``kind`` records how rollback would actually work, so an apply result can
    say why it could or could not undo itself:

    - ``undo_group``: the backend owns a cancellable group.
    - ``snapshot``: we hold a content snapshot; rollback deletes what we created
      and, failing that, restores files.
    - ``none``: no rollback mechanism at all.
    """

    plan_id: str
    kind: Literal["undo_group", "snapshot", "none"]
    label: str = ""
    #: Paths/GUIDs the plan is permitted to touch.
    declared_targets: tuple[str, ...] = ()
    #: Objects this transaction created, in creation order.
    created_object_ids: list[str] = field(default_factory=list)
    #: Where a snapshot backend put its "before" copy.
    snapshot_dir: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


@runtime_checkable
class BackendAdapter(Protocol):
    """Contract every authoring backend implements.

    Construction must not connect. Connecting on import or on construction would
    make a Wwise-only or FMOD-only machine unable to even list tools.
    """

    target: Target

    # -- identity / health -------------------------------------------------
    def info(self) -> BackendInfo:
        """Cached-or-cheap identity snapshot; must not raise when disconnected."""

    def check_connection(self, *, deep: bool = False) -> BackendInfo:
        """Actively probe the backend; must not raise when disconnected."""

    def connect(self) -> Any:
        """Open a connection, raising on failure.

        Distinct from :meth:`check_connection` on purpose: a status probe wants a
        "not connected" answer, but ``apply`` wants the error.
        """

    # -- operation handlers ------------------------------------------------
    @property
    def operation_handlers(self) -> object | None:
        """Object carrying this backend's ``_apply_*`` handlers.

        ``None`` means "the executor's own handlers", which is how the Wwise
        path stays byte-identical to its pre-split dispatch.
        """

    @property
    def tool_name(self) -> str:
        """Human-readable backend name, used in user-facing warnings."""

    @property
    def messages(self) -> BackendMessages:
        """Wording for the shared apply path."""

    # -- capability / schema ----------------------------------------------
    @property
    def capabilities(self) -> frozenset[Capability]: ...

    @property
    def supported_operations(self) -> frozenset[str]: ...

    def has_capability(self, capability: Capability) -> bool: ...

    def require_capability(self, capability: Capability) -> None:
        """Raise :class:`CapabilityUnsupported` unless the capability is declared."""

    def operation_spec(self, op_type: str) -> Any | None:
        """This backend's spec for the op type, or None if it does not support it.

        The spec table is per-backend rather than global: the frozen Wwise suite
        ties OPERATION_SPECS to both the OperationType literal and the handler
        names present on the executor, so FMOD-only operation types cannot be
        added to it.
        """

    def required_fields(self, op_type: str) -> tuple[str, ...]:
        """Required ``Operation.data`` keys for this op type on this backend."""

    def is_authoring_mutating(self, op_type: str) -> bool:
        """True when the op changes authoring state (as opposed to disk or reads)."""

    def is_filesystem(self, op_type: str) -> bool:
        """True when the op writes outside the authoring tool's undo coverage."""

    def is_read_only(self, op_type: str) -> bool:
        """True when the op neither changes authoring state nor writes to disk."""

    # -- transaction -------------------------------------------------------
    def begin_transaction(self, plan_id: str, declared_targets: tuple[str, ...] = ()) -> TransactionHandle: ...

    def commit_transaction(self, tx: TransactionHandle) -> None: ...

    def rollback_transaction(self, tx: TransactionHandle) -> bool:
        """Return True only when rollback is *confirmed*, never optimistically."""
