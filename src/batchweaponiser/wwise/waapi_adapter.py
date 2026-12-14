"""Wwise backend adapter.

This is a delegation shell over :class:`~batchweaponiser.wwise.waapi_core.WwiseWaapi`
and the existing ``OPERATION_SPECS`` table. It deliberately adds no behaviour:
every method forwards, and the spec table is read by reference rather than
copied, so the Wwise path cannot drift from the table the executor already uses.
"""

from __future__ import annotations

from typing import Any

from batchweaponiser.core.operation_plan import (
    FILESYSTEM_OPERATION_TYPES,
    OPERATION_SPECS,
    READ_ONLY_OPERATION_TYPES,
    SESSION_OPERATION_TYPES,
    WWISE_MUTATING_OPERATION_TYPES,
)
from batchweaponiser.wwise.waapi_core import WwiseWaapi
from batchweaponiser.core.base import (
    BackendInfo,
    BackendMessages,
    Capability,
    CapabilityUnsupported,
    TransactionHandle,
)

WAAPI_CAPABILITIES = frozenset(
    {
        Capability.NATIVE_TRANSACTION,
        Capability.UNDO_LABEL,
        Capability.EXPLICIT_SAVE,
        Capability.PATH_LOOKUP,
        Capability.GUID_LOOKUP,
        Capability.STATE_UNCERTAINTY_REPORTING,
        Capability.EXPLICIT_BUILD,
    }
)
"""What WAAPI actually guarantees.

``EXPLICIT_BUILD`` is official SoundBank generate / external-source convert,
which write disk output and are not Wwise undo. Still absent:
``SNAPSHOT_ROLLBACK`` and ``OUT_OF_SCOPE_DETECT`` (undo groups remain the
authoring rollback mechanism), and ``DIRTY_STATE_GUARD`` (WAAPI does not
report pending unsaved edits).
"""


WAAPI_MESSAGES = BackendMessages(
    validation_skipped="{tool} validation skipped: {error}",
    rollback_unconfirmed=(
        "Undo group could not be cancelled automatically; partial changes may "
        "remain. Undo manually in {tool}."
    ),
    commit_failed=(
        "Undo group could not be ended cleanly; operation state is uncertain. "
        "Inspect {tool} before continuing: {error}"
    ),
    rollback_skipped_uncertain=(
        "Mutating WAAPI call returned an uncertain result; rollback cannot be "
        "confirmed automatically. Inspect {tool} and undo manually if needed."
    ),
)
"""Wording that names the real mechanism and the real recovery step.

Kept close to the pre-split text so an operator who has seen these warnings
before still recognises them.
"""


class WaapiBackendAdapter:
    """Adapts ``WwiseWaapi`` to the :class:`~.base.BackendAdapter` contract."""

    target = "wwise"

    def __init__(self, backend: WwiseWaapi | None = None) -> None:
        # Constructed lazily and never connected here: importing or constructing
        # an adapter must work on a machine with no Wwise.
        self._backend = backend if backend is not None else WwiseWaapi()

    @property
    def backend(self) -> WwiseWaapi:
        """The raw WAAPI wrapper, for operation handlers that still call it."""
        return self._backend

    @property
    def tool_name(self) -> str:
        return "Wwise"

    @property
    def messages(self) -> BackendMessages:
        return WAAPI_MESSAGES

    @property
    def apply_lock(self) -> Any:
        """In-process RLock for mutating plans on this adapter/process only.

        This is not a cross-process lock and does not reject a second Wwise
        or MCP instance. The executor reads this.
        """
        return getattr(self._backend, "apply_lock", None)

    # -- identity / health -------------------------------------------------

    def info(self) -> BackendInfo:
        connected = bool(getattr(self._backend, "connected", False))
        return self._describe(connected=connected)

    def check_connection(self, *, deep: bool = False) -> BackendInfo:
        warnings: tuple[str, ...] = ()
        raw: dict[str, Any] = {}
        version_tuple: tuple[int, ...] = ()
        version_text = ""
        project_name = ""
        project_path = ""
        try:
            raw = self._backend.connect() or {}
            connected = True
        except Exception as exc:
            # A disconnected tool is an expected answer for a status probe, not
            # an error to propagate: this is what the user calls to find out.
            return self._describe(connected=False, warnings=(str(exc),))

        version = raw.get("version") or {}
        display = version.get("displayName") or ""
        year = version.get("year")
        if isinstance(year, int) and year:
            version_tuple = (year,)
        version_text = str(display or year or "")

        if deep:
            project = self._backend.try_call("ak.wwise.core.getProjectInfo") or {}
            project_name = str(project.get("name") or "")
            project_path = str(project.get("path") or "")
            raw = {**raw, "project": project}

        return self._describe(
            connected=connected,
            tool_version=version_text,
            version_tuple=version_tuple,
            project_name=project_name,
            project_path=project_path,
            warnings=warnings,
            details=raw,
        )

    def connect(self) -> Any:
        """Forwarded verbatim so ``apply`` still sees WAAPI's own error text."""
        return self._backend.connect()

    # -- operation handlers ------------------------------------------------

    @property
    def operation_handlers(self) -> object | None:
        """``None`` keeps the executor dispatching to its own ``_apply_*``.

        The Wwise handlers were already on the executor before the backend split
        and are left there, so this path is byte-identical to its pre-split form.
        """
        return None

    def _describe(
        self,
        *,
        connected: bool,
        tool_version: str = "",
        version_tuple: tuple[int, ...] = (),
        project_name: str = "",
        project_path: str = "",
        warnings: tuple[str, ...] = (),
        details: dict[str, Any] | None = None,
    ) -> BackendInfo:
        return BackendInfo(
            target="wwise",
            connected=connected,
            tool_name="Wwise",
            tool_version=tool_version,
            version_tuple=version_tuple,
            project_name=project_name,
            project_path=project_path,
            project_key=project_name or "",
            capabilities=self.capabilities,
            supported_operations=self.supported_operations,
            unsupported_operations=frozenset(),
            executor_id="waapi",
            warnings=warnings,
            details=details or {},
        )

    # -- capability / schema ----------------------------------------------

    @property
    def capabilities(self) -> frozenset[Capability]:
        return WAAPI_CAPABILITIES

    @property
    def supported_operations(self) -> frozenset[str]:
        # By reference to the shared table, so this can never disagree with the
        # executor's own dispatch.
        return frozenset(OPERATION_SPECS)

    def has_capability(self, capability: Capability) -> bool:
        return capability in self.capabilities

    def require_capability(self, capability: Capability) -> None:
        if not self.has_capability(capability):
            raise CapabilityUnsupported(self.target, capability)

    def operation_spec(self, op_type: str):
        # By reference to the shared table rather than a copy, so this cannot
        # disagree with the executor's own handler dispatch.
        return OPERATION_SPECS.get(op_type)

    def required_fields(self, op_type: str) -> tuple[str, ...]:
        spec = OPERATION_SPECS.get(op_type)
        return spec.required if spec is not None else ()

    def is_authoring_mutating(self, op_type: str) -> bool:
        return op_type in WWISE_MUTATING_OPERATION_TYPES

    def is_filesystem(self, op_type: str) -> bool:
        return op_type in FILESYSTEM_OPERATION_TYPES

    def is_read_only(self, op_type: str) -> bool:
        return op_type in READ_ONLY_OPERATION_TYPES

    def is_session(self, op_type: str) -> bool:
        return op_type in SESSION_OPERATION_TYPES

    # -- transaction -------------------------------------------------------

    def begin_transaction(
        self,
        plan_id: str,
        declared_targets: tuple[str, ...] = (),
    ) -> TransactionHandle:
        self._backend.begin_undo_group()
        return TransactionHandle(
            plan_id=plan_id,
            kind="undo_group",
            # Reproduced character-for-character: this string is what a user
            # sees in Wwise's undo history and what they search for.
            label=f"BatchWeaponiser {plan_id}",
            declared_targets=tuple(declared_targets),
        )

    def commit_transaction(self, tx: TransactionHandle) -> None:
        self._backend.end_undo_group(tx.label)

    def rollback_transaction(self, tx: TransactionHandle) -> bool:
        """True only when official Wwise state is proven restored.

        ``cancel_undo_group`` must pass cancelGroup undo=true and confirm the
        journal; a bare cancel API success is not confirmation.
        """
        return bool(self._backend.cancel_undo_group())
