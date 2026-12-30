from __future__ import annotations

import contextlib
from pathlib import Path
from typing import Any

from batchweaponiser.core.adapters import BackendAdapter, get_adapter
from batchweaponiser.core.operation_plan import (
    FILESYSTEM_OPERATION_TYPES,
    OPERATION_SPECS,
    SESSION_OPERATION_TYPES,
    VERIFY_CHECKS,
    Operation,
    OperationPlan,
    OperationResult,
    normalize_plan,
)
from batchweaponiser.wwise.templates import TemplateApplicator
from batchweaponiser.wwise.waapi_core import (
    EVENT_ACTION_TYPES,
    IMPORT_SOUND_TYPES,
    ORIGINALS_SOUND_TYPES,
    MutatingStateUncertainError,
    WaapiError,
    WwiseWaapi,
)


class OperationExecutor:
    def __init__(
        self,
        waapi: WwiseWaapi | None = None,
        templates: TemplateApplicator | None = None,
        *,
        adapter: BackendAdapter | None = None,
    ) -> None:
        self.waapi = waapi or WwiseWaapi()
        self.templates = templates or TemplateApplicator(self.waapi)
        # An explicit adapter wins. Otherwise it is resolved per plan target, so
        # a wwise plan keeps driving the waapi instance injected above rather
        # than a second one from the registry.
        self._adapter = adapter

    def _resolve_adapter(self, plan: OperationPlan) -> BackendAdapter:
        if self._adapter is not None:
            return self._adapter
        target = getattr(plan, "target", None) or "wwise"
        if target == "wwise":
            from batchweaponiser.wwise.waapi_adapter import WaapiBackendAdapter

            return WaapiBackendAdapter(self.waapi)
        return get_adapter(target)

    def validate(self, plan: dict[str, Any] | OperationPlan, check_wwise: bool = True, *, path_binding: dict | None = None) -> dict[str, Any]:
        normalized = normalize_plan(plan)
        normalized.status = "validated"
        adapter = self._resolve_adapter(normalized)
        target = getattr(adapter, "target", normalized.target)
        connected = False
        validation_context: dict[str, Any] = {}
        if check_wwise:
            try:
                if target == "wwise":
                    adapter.connect()
                    connected = True
                else:
                    prepare = getattr(adapter, "prepare_validation", None)
                    if prepare is None:
                        raise RuntimeError("Backend has no live validation probe")
                    validation_context = dict(prepare())
                    connected = bool(validation_context.get("connected"))
            except Exception as exc:
                normalized.warnings.append(
                    adapter.messages.render(
                        "validation_skipped", tool=adapter.tool_name, error=exc
                    )
                )

        planned_paths: set[str] = set()
        projection = None
        if target == 'fmod' and connected and path_binding is None:
            from batchweaponiser.fmod.fmod_validation_projection import projection_for_plan
            projection = projection_for_plan(adapter, normalized)
        for op in normalized.operations:
            if not op.enabled:
                # Disabled ops are intentionally excluded from apply, so they
                # must not fail validation. Preserve any warnings the drafting
                # layer attached (e.g. "no target supplied; disabled until set").
                op.errors.clear()
                op.status = "skipped"
                continue
            op.errors.clear()
            op.warnings.clear()
            self._validate_required_fields(op, adapter)
            if target == "wwise":
                self._validate_local_inputs(op)
            else:
                validate_offline = getattr(adapter, "validate_operation_offline", None)
                if validate_offline is not None:
                    errors, warnings = validate_offline(op, planned_paths)
                    for message in errors:
                        self._add_error(op, message)
                    for message in warnings:
                        if message not in op.warnings:
                            op.warnings.append(message)
            if connected:
                if target == "wwise":
                    self._validate_against_wwise(op, planned_paths)
                else:
                    validate_live = getattr(adapter, "validate_operation_live", None)
                    if validate_live is not None and not op.errors:
                        if path_binding and op.type == 'verify':
                            from batchweaponiser.fmod.fmod_path_postconditions import evaluate_path_postcondition
                            try:
                                evaluate_path_postcondition(path_binding['postcondition_namespace'], op.data)
                                errors, warnings = [], []
                            except ValueError as exc:
                                errors, warnings = [str(exc)], []
                        else:
                            errors, warnings = (projection.validate(op, planned_paths) if projection
                                                else validate_live(op, planned_paths))
                        for message in errors:
                            self._add_error(op, message)
                        for message in warnings:
                            if message not in op.warnings:
                                op.warnings.append(message)
            op.status = "validated" if not op.errors else "failed"
            if not op.errors:
                if target == "wwise":
                    planned_path = self._projected_result_path(op)
                    if planned_path:
                        planned_paths.add(planned_path)
                else:
                    project_refs = getattr(adapter, "projected_result_refs", None)
                    if project_refs is not None:
                        planned_paths.update(project_refs(op))

        if any(op.enabled and op.errors for op in normalized.operations):
            normalized.status = "failed"
        data = normalized.to_dict()
        if projection is not None:
            try:
                data['postcondition_projection'] = projection.report()
            except Exception as exc:
                normalized.status = 'failed'
                data['status'] = 'failed'
                data.setdefault('errors', []).append(str(exc))
                from copy import deepcopy
                data['projection_observation_error'] = {
                    'type': type(exc).__name__, 'message': str(exc),
                    'details': deepcopy(getattr(exc, 'details', {})),
                }
        data["wwise_check_requested"] = check_wwise
        data["wwise_checked"] = connected if target == "wwise" else False
        data["validation_target"] = target
        data["backend_check_requested"] = check_wwise
        data["backend_checked"] = connected
        if validation_context:
            data["validation_context"] = validation_context
        data["apply_ready"] = bool(
            normalized.status == "validated"
            and getattr(adapter, "apply_enabled", True)
            and (not check_wwise or connected)
            and validation_context.get("apply_ready", True)
        )
        return data

    def apply(
        self,
        plan: dict[str, Any] | OperationPlan,
        allow_non_atomic_filesystem: bool = False,
    ) -> dict[str, Any]:
        normalized = normalize_plan(plan)
        adapter = self._resolve_adapter(normalized)
        preflight_results = self._preflight_apply(normalized, adapter)
        non_atomic_result = self._check_non_atomic_filesystem_ops(normalized, allow_non_atomic_filesystem)
        if non_atomic_result:
            preflight_results.append(non_atomic_result)
        session_mix = self._check_session_mixed_ops(normalized)
        if session_mix:
            preflight_results.append(session_mix)
        if preflight_results:
            normalized.status = "failed"
            data = normalized.to_dict()
            data["results"] = [item.to_dict() for item in preflight_results]
            self._add_apply_metadata(
                data,
                writes_applied=False,
                wwise_writes_applied=False,
                filesystem_writes_applied=False,
                partial_filesystem_writes=[],
                rollback_attempted=False,
                rollback_confirmed=False,
                state_uncertain=False,
                verify_failed=False,
            )
            return data

        apply_lock = getattr(self.waapi, "apply_lock", None) or contextlib.nullcontext()
        with apply_lock:
            return self._apply_locked(normalized, adapter)

    @staticmethod
    def _add_apply_metadata(
        data: dict[str, Any],
        *,
        writes_applied: bool,
        wwise_writes_applied: bool,
        filesystem_writes_applied: bool,
        partial_filesystem_writes: list[str],
        rollback_attempted: bool,
        rollback_confirmed: bool,
        state_uncertain: bool,
        verify_failed: bool,
        wwise_state_uncertain: bool = False,
        filesystem_state_uncertain: bool = False,
        rollback_skipped_reason: str = "",
    ) -> None:
        writes_may_have_applied = (
            (wwise_state_uncertain and not rollback_confirmed)
            or filesystem_state_uncertain
        )
        data["writes_applied"] = writes_applied
        data["writes_may_have_applied"] = writes_may_have_applied
        data["wwise_writes_applied"] = wwise_writes_applied
        data["wwise_writes_state"] = "unknown" if wwise_state_uncertain and not rollback_confirmed else ("applied" if wwise_writes_applied else "none")
        data["filesystem_writes_applied"] = filesystem_writes_applied
        data["filesystem_writes_state"] = "partial" if filesystem_state_uncertain else ("applied" if filesystem_writes_applied else "none")
        data["partial_filesystem_writes"] = partial_filesystem_writes
        data["rollback_attempted"] = rollback_attempted
        data["rollback_confirmed"] = rollback_confirmed
        data["rollback_skipped_reason"] = rollback_skipped_reason
        data["rolled_back"] = rollback_confirmed
        data["state_uncertain"] = state_uncertain
        data["wwise_state_uncertain"] = wwise_state_uncertain
        data["filesystem_state_uncertain"] = filesystem_state_uncertain
        data["verify_failed"] = verify_failed

    @staticmethod
    def _check_non_atomic_filesystem_ops(
        plan: OperationPlan,
        allow_non_atomic_filesystem: bool,
    ) -> OperationResult | None:
        enabled = [op for op in plan.operations if op.enabled]
        has_fs = any(op.type in FILESYSTEM_OPERATION_TYPES for op in enabled)
        has_other = any(op.type not in FILESYSTEM_OPERATION_TYPES for op in enabled)
        if not (has_fs and has_other):
            return None
        message = (
            "Plan mixes disk operations (sync_originals, generate_soundbanks, or "
            "convert_external_sources), which are not covered by Wwise undo, with "
            "other operations. Run them as a separate plan for atomicity, or set "
            "allow_non_atomic_filesystem=true."
        )
        if allow_non_atomic_filesystem:
            plan.warnings.append(message)
            return None
        for op in enabled:
            if op.type in FILESYSTEM_OPERATION_TYPES:
                op.status = "failed"
                op.errors.append(message)
                return OperationResult(op.id, False, message)
        return OperationResult("preflight", False, message)

    @staticmethod
    def _check_session_mixed_ops(plan: OperationPlan) -> OperationResult | None:
        enabled = [op for op in plan.operations if op.enabled]
        has_session = any(op.type in SESSION_OPERATION_TYPES for op in enabled)
        has_authoring = any(op.type in OPERATION_SPECS and OPERATION_SPECS[op.type].wwise_mutating for op in enabled)
        has_fs = any(op.type in FILESYSTEM_OPERATION_TYPES for op in enabled)
        if not has_session or not (has_authoring or has_fs):
            return None
        from batchweaponiser.wwise.wwise_apply_authorization import E_SESSION_MIXED

        message = (
            "Plan mixes sound-engine/transport session operations, which are not "
            "project authoring and are not Wwise undo, with authoring or disk operations. "
            "Run them as a separate plan."
        )
        for op in enabled:
            if op.type in SESSION_OPERATION_TYPES:
                op.status = "failed"
                op.errors.append(message)
                op.error_code = E_SESSION_MIXED
                return OperationResult(op.id, False, message, details={"error_code": E_SESSION_MIXED})
        return OperationResult("preflight", False, message, details={"error_code": E_SESSION_MIXED})

    def _apply_locked(self, normalized: OperationPlan, adapter: BackendAdapter) -> dict[str, Any]:
        results: list[OperationResult] = []
        enabled_ops = [op for op in normalized.operations if op.enabled]
        if not enabled_ops:
            for op in normalized.operations:
                op.status = "skipped"
                results.append(OperationResult(op.id, True, "Skipped disabled operation"))
            normalized.status = "applied"
            data = normalized.to_dict()
            data["results"] = [item.to_dict() for item in results]
            self._add_apply_metadata(
                data,
                writes_applied=False,
                wwise_writes_applied=False,
                filesystem_writes_applied=False,
                partial_filesystem_writes=[],
                rollback_attempted=False,
                rollback_confirmed=False,
                state_uncertain=False,
                verify_failed=False,
            )
            return data

        adapter.connect()
        has_authoring_mutating_ops = any(adapter.is_authoring_mutating(op.type) for op in enabled_ops)
        read_only_plan = bool(enabled_ops) and all(adapter.is_read_only(op.type) for op in enabled_ops)
        undo_open = False
        tx = None
        aborted = False
        rollback_attempted = False
        rollback_confirmed = False
        mutating_success = False
        filesystem_writes_applied = False
        partial_filesystem_writes: list[str] = []
        verify_failed = False
        state_uncertain = False
        wwise_state_uncertain = False
        filesystem_state_uncertain = False
        mutating_state_uncertain = False
        rollback_skipped_reason = ""
        created_transports: list[int] = []
        transport_cleanup: list[dict] = []
        self._session_transports = created_transports
        try:
            if has_authoring_mutating_ops:
                tx = adapter.begin_transaction(normalized.id)
                undo_open = True
            for op in normalized.operations:
                if not op.enabled:
                    op.status = "skipped"
                    results.append(OperationResult(op.id, True, "Skipped disabled operation"))
                    continue
                # Once a mutating operation fails, stop writing so we never
                # apply further changes on top of a known-broken state. The
                # whole group is rolled back below.
                if aborted and not read_only_plan:
                    op.status = "skipped"
                    op.warnings.append("Skipped after an earlier operation failed.")
                    results.append(OperationResult(op.id, True, "Skipped after earlier failure"))
                    continue
                try:
                    result = self._apply_one(op, adapter)
                    op.status = "applied" if result.success else "failed"
                    results.append(result)
                    if adapter.is_filesystem(op.type):
                        copied = list((result.details or {}).get("copied") or [])
                        if copied:
                            filesystem_writes_applied = True
                            partial_filesystem_writes.extend(str(item) for item in copied)
                    elif result.success and adapter.is_authoring_mutating(op.type):
                        mutating_success = True
                    if not result.success:
                        if result.message not in op.errors:
                            op.errors.append(result.message)
                        if adapter.is_filesystem(op.type) and partial_filesystem_writes:
                            state_uncertain = True
                            filesystem_state_uncertain = True
                        # A verify op is a read-only assertion: a mismatch must
                        # NOT abort the run or roll back writes that already
                        # succeeded. Only mutating failures trigger rollback.
                        if op.type == "verify":
                            verify_failed = True
                        else:
                            aborted = True
                except MutatingStateUncertainError as exc:
                    op.status = "failed"
                    op.errors.append(str(exc))
                    results.append(OperationResult(op.id, False, str(exc)))
                    aborted = True
                    state_uncertain = True
                    wwise_state_uncertain = True
                    mutating_state_uncertain = True
                except Exception as exc:
                    op.status = "failed"
                    op.errors.append(str(exc))
                    results.append(OperationResult(op.id, False, str(exc)))
                    # An exception (even inside verify, e.g. a failed query) is a
                    # real error and does abort/roll back.
                    aborted = True
            if undo_open:
                # Roll back only for mutating failures, never for verify
                # mismatches: a postcondition check that fails should report,
                # not undo the writes it was checking.
                if aborted:
                    if mutating_state_uncertain:
                        state_uncertain = True
                        rollback_skipped_reason = "mutating_state_uncertain"
                        normalized.warnings.append(
                            adapter.messages.render(
                                "rollback_skipped_uncertain", tool=adapter.tool_name
                            )
                        )
                    else:
                        rollback_attempted = True
                        if adapter.rollback_transaction(tx):
                            rollback_confirmed = True
                        else:
                            state_uncertain = True
                            wwise_state_uncertain = True
                            normalized.warnings.append(
                                adapter.messages.render(
                                    "rollback_unconfirmed", tool=adapter.tool_name
                                )
                            )
                else:
                    try:
                        adapter.commit_transaction(tx)
                    except Exception as exc:
                        state_uncertain = True
                        wwise_state_uncertain = True
                        normalized.warnings.append(
                            adapter.messages.render(
                                "commit_failed", tool=adapter.tool_name, error=exc
                            )
                        )
                        results.append(OperationResult("commit", False, str(exc)))
                undo_open = False
        except Exception:
            if undo_open:
                if not adapter.rollback_transaction(tx):
                    normalized.warnings.append(
                        adapter.messages.render(
                            "rollback_unconfirmed", tool=adapter.tool_name
                        )
                    )
            raise
        finally:
            leave_any = any(
                bool((op.data or {}).get("leave_transport"))
                for op in enabled_ops
                if op.type == "transport_control"
            )
            if created_transports and not leave_any:
                from batchweaponiser.wwise.wwise_transport import cleanup_transports

                try:
                    transport_cleanup = cleanup_transports(self.waapi, created_transports)
                except Exception as exc:
                    transport_cleanup = [{"error": str(exc), "transports": list(created_transports)}]
                    normalized.warnings.append("Transport cleanup failed: " + str(exc))
            elif created_transports and leave_any:
                normalized.warnings.append(
                    "Transports were left in the session by leave_transport=true: "
                    + ", ".join(str(item) for item in created_transports)
                )

        wwise_writes_applied = mutating_success and not rollback_confirmed
        writes_applied = wwise_writes_applied or filesystem_writes_applied
        if rollback_confirmed or state_uncertain:
            normalized.status = "failed"
        elif verify_failed and writes_applied:
            normalized.status = "applied_with_verify_failures"
        elif any(not item.success for item in results):
            normalized.status = "failed"
        else:
            normalized.status = "applied"
        data = normalized.to_dict()
        data["results"] = [item.to_dict() for item in results]
        self._add_apply_metadata(
            data,
            writes_applied=writes_applied,
            wwise_writes_applied=wwise_writes_applied,
            filesystem_writes_applied=filesystem_writes_applied,
            partial_filesystem_writes=partial_filesystem_writes,
            rollback_attempted=rollback_attempted,
            rollback_confirmed=rollback_confirmed,
            state_uncertain=state_uncertain,
            verify_failed=verify_failed,
            wwise_state_uncertain=wwise_state_uncertain,
            filesystem_state_uncertain=filesystem_state_uncertain,
            rollback_skipped_reason=rollback_skipped_reason,
        )
        if transport_cleanup or created_transports:
            data["transport_cleanup"] = transport_cleanup
            data["created_transports"] = list(created_transports)
            data["heard_audio"] = False
            data["transport_acceptance"] = "console_api"
        self._session_transports = []
        return data

    def _preflight_apply(
        self,
        plan: OperationPlan,
        adapter: BackendAdapter | None = None,
    ) -> list[OperationResult]:
        if adapter is not None and getattr(adapter, "apply_enabled", True) is False:
            message = (
                "FMOD Apply is unavailable through the legacy generic executor. "
                "Use apply_fmod_operation_plan so dry-run review, the independent "
                "token and the Metadata snapshot cannot be bypassed."
            )
            return [OperationResult("preflight", False, message)]
        results: list[OperationResult] = []
        for op in plan.operations:
            if not op.enabled:
                continue
            op.errors.clear()
            self._validate_required_fields(op, adapter)
            self._validate_local_inputs(op)
            if op.errors:
                op.status = "failed"
                details = {"error_code": op.error_code} if op.error_code else {}
                results.append(OperationResult(op.id, False, "; ".join(op.errors), details=details))
        return results

    def _validate_required_fields(self, op: Operation, adapter: BackendAdapter | None = None) -> None:
        # The spec table is per-backend: the frozen Wwise suite ties
        # OPERATION_SPECS to both the OperationType literal and the handler names
        # on this class, so a second backend cannot add its own types to it.
        spec = adapter.operation_spec(op.type) if adapter is not None else OPERATION_SPECS.get(op.type)
        if spec is None:
            self._add_error(op, f"Unsupported operation type: {op.type}")
            return
        if adapter is not None and getattr(adapter, "target", "wwise") == "fmod":
            # FMOD's offline validator owns its required-field semantics,
            # including an explicitly empty scoped Event.note value. Running
            # Wwise's generic empty-string rule first incorrectly rejects it.
            # validate() invokes that validator before any live operation check;
            # the generic Apply route is independently disabled for FMOD.
            return
        for field in spec.required:
            if op.type == "create_event" and field == "target" and "actions" in op.data:
                continue
            if field not in op.data or op.data.get(field) in (None, ""):
                self._add_error(op, f"Missing required field: {field}")
        if adapter is None or getattr(adapter, "target", "wwise") == "wwise":
            self._validate_operation_values(op)
        # Verify-specific structural checks do not need a Wwise connection, so
        # enforce them here. This runs in both validate() and apply() preflight,
        # preventing malformed verify ops from "passing" apply without checks.
        if (
            op.type == "verify"
            and not op.errors
            and (adapter is None or getattr(adapter, "target", "wwise") == "wwise")
        ):
            self._validate_verify_fields(op)

    def _validate_operation_values(self, op: Operation) -> None:
        data = op.data
        if op.type == "create_object":
            from batchweaponiser.wwise.wwise_apply_authorization import E_WORK_UNIT_NOT_UNDOABLE
            from batchweaponiser.wwise.wwise_object_scope import is_work_unit_type

            if is_work_unit_type(data.get("object_type")):
                self._add_error(
                    op,
                    "Creating a Work Unit writes a .wwu immediately and cannot be rolled back by the Wwise undo group. "
                    "Use Wwise Project Explorer to create the Work Unit separately.",
                    E_WORK_UNIT_NOT_UNDOABLE,
                )
            properties = data.get("properties")
            if properties is not None and not isinstance(properties, dict):
                self._add_error(op, "create_object properties must be an object")
        elif op.type == "import_audio":
            sound_type = data.get("sound_type", "Sound")
            if sound_type not in IMPORT_SOUND_TYPES:
                self._add_error(op, f"Unsupported sound_type: {sound_type}")
        elif op.type == "create_event":
            if "actions" in data:
                from batchweaponiser.wwise.wwise_event_actions import normalize_event_actions

                try:
                    normalize_event_actions(data)
                except ValueError as exc:
                    self._add_error(op, str(exc))
                return
            action_type = data.get("action_type", "play")
            if action_type not in EVENT_ACTION_TYPES:
                self._add_error(op, f"Unsupported event action_type: {action_type}")
            action_properties = data.get("action_properties")
            if action_properties is not None and not isinstance(action_properties, dict):
                self._add_error(op, "create_event action_properties must be an object")
        elif op.type == "add_to_soundbank":
            object_refs = data.get("object_refs")
            if not isinstance(object_refs, list) or not object_refs or not all(
                isinstance(ref, str) and ref for ref in object_refs
            ):
                self._add_error(op, "object_refs must be a non-empty list of Wwise object references")
            filters = data.get("filters")
            if filters is not None and (
                not isinstance(filters, list)
                or not filters
                or not all(isinstance(item, str) and item for item in filters)
            ):
                self._add_error(op, "filters must be a non-empty list of strings")
        elif op.type == "sync_originals":
            sound_type = data.get("sound_type", "SFX")
            if sound_type not in ORIGINALS_SOUND_TYPES:
                self._add_error(op, f"Unsupported Originals sound_type: {sound_type}")
        elif op.type == "generate_soundbanks":
            from batchweaponiser.wwise.wwise_apply_authorization import (
                E_GENERATE_BANKS_REQUIRED,
                E_GENERATE_LANGUAGE_REQUIRED,
                E_GENERATE_PLATFORM_REQUIRED,
            )

            if not data.get("soundbanks"):
                self._add_error(op, "generate_soundbanks requires an explicit SoundBank list", E_GENERATE_BANKS_REQUIRED)
            if not data.get("platforms"):
                self._add_error(op, "generate_soundbanks requires an explicit platform list", E_GENERATE_PLATFORM_REQUIRED)
            if not data.get("skip_languages") and not data.get("skipLanguages") and not data.get("languages"):
                self._add_error(op, "generate_soundbanks requires languages or skip_languages=true", E_GENERATE_LANGUAGE_REQUIRED)
        elif op.type == "convert_external_sources":
            sources = data.get("sources")
            if not isinstance(sources, list) or not sources:
                self._add_error(op, "convert_external_sources requires a non-empty sources list")
        elif op.type == "copy_object":
            conflict = data.get("on_name_conflict") or data.get("onNameConflict") or "fail"
            if conflict not in {"rename", "replace", "fail"}:
                self._add_error(op, "onNameConflict must be rename, replace, or fail")

    def _validate_local_inputs(self, op: Operation) -> None:
        if op.errors:
            return
        if op.type == "import_audio":
            audio_file = op.data.get("audio_file")
            try:
                exists = Path(audio_file).is_file()
            except (OSError, TypeError, ValueError):
                exists = False
            if not exists:
                self._add_error(op, f"Audio file does not exist: {audio_file}")
        elif op.type == "sync_originals":
            source_folder = op.data.get("source_folder")
            try:
                exists = Path(source_folder).is_dir()
            except (OSError, TypeError, ValueError):
                exists = False
            if not exists:
                self._add_error(op, f"Source folder does not exist: {source_folder}")
        elif op.type == "convert_external_sources":
            from batchweaponiser.wwise.wwise_apply_authorization import WwiseApplyRefused
            from batchweaponiser.wwise.wwise_soundbank_build import admit_convert_external_sources

            try:
                admit_convert_external_sources(op.data)
            except WwiseApplyRefused as exc:
                self._add_error(op, str(exc), exc.error_code)

    def _add_error(self, op: Operation, message: str, error_code: str | None = None) -> None:
        if message not in op.errors:
            op.errors.append(message)
        if error_code:
            op.error_code = error_code

    def _validate_against_wwise(self, op: Operation, planned_paths: set[str] | None = None) -> None:
        planned_paths = planned_paths or set()
        data = op.data
        if op.type in {"set_property", "set_reference"} and "native_previous" in data:
            from batchweaponiser.wwise.native_fields import check_previous
            try:
                check_previous(self.waapi, data)
            except Exception as exc:
                self._add_error(op, str(exc))
        if op.type in {"create_object", "create_event"}:
            parent = data.get("parent") or data.get("event_parent")
            if parent and not self._object_exists_or_planned(parent, planned_paths):
                op.warnings.append(f"Parent does not currently exist: {parent}")
        if op.type in {"set_property", "set_reference", "apply_template", "set_name", "move_object", "verify"}:
            target = data.get("target")
            if target and not self._object_exists_or_planned(target, planned_paths):
                self._add_error(op, f"Target does not exist: {target}")
        if op.type in {
            "generate_soundbanks",
            "copy_object",
            "delete_object",
            "create_game_parameter",
            "create_state_group",
            "create_state",
            "create_switch_group",
            "create_switch",
            "create_switch_container",
            "set_game_parameter_range",
            "set_object_rtpc",
            "set_state_groups",
            "set_state_properties",
            "set_switch_container_group",
            "assign_switch_container",
            "unassign_switch_container",
            "set_runtime_rtpc",
            "reset_runtime_rtpc",
            "set_runtime_state",
            "set_runtime_switch",
            "transport_control",
        }:
            try:
                self._admit_wwise_operation(op)
            except Exception as exc:
                self._add_error(op, str(exc), getattr(exc, "error_code", None))
        if op.type == "move_object":
            new_parent = data.get("new_parent")
            if new_parent and not self._object_exists_or_planned(new_parent, planned_paths):
                self._add_error(op, f"Parent does not exist: {new_parent}")
        # Verify structural fields are validated in _validate_required_fields()
        # so they are enforced without a Wwise connection.
        if op.type == "create_event":
            if "actions" in data:
                from batchweaponiser.wwise.wwise_event_actions import admit_event_actions

                try:
                    admit_event_actions(self.waapi, data)
                except Exception as exc:
                    self._add_error(op, str(exc), getattr(exc, "error_code", None))
            else:
                target = data.get("target")
                if target and not self._object_exists_or_planned(target, planned_paths):
                    op.warnings.append(f"Event target does not currently resolve: {target}")
        if op.type == "apply_template":
            if not self.templates.store.get(data.get("template_name", "")):
                self._add_error(op, f"Template does not exist: {data.get('template_name')}")

    def _object_exists_or_planned(self, object_ref: str, planned_paths: set[str]) -> bool:
        if object_ref in planned_paths:
            return True
        # Query Wwise directly. Unlike resolve_object_id(), do NOT treat a
        # {GUID}-shaped ref as valid just because it looks like an id: an
        # unresolved GUID should not silently pass validation and defer the
        # failure to apply.
        return bool(self.waapi.get_object(object_ref, ["id"]))

    def _projected_result_path(self, op: Operation) -> str | None:
        data = op.data
        if op.type == "create_object":
            return self._child_path(data.get("parent"), data.get("name"))
        if op.type == "create_soundbank":
            return self._child_path(data.get("bank_parent", "\\SoundBanks\\Default Work Unit"), data.get("bank_name"))
        if op.type == "create_event":
            return self._child_path(data.get("event_parent"), data.get("event_name"))
        if op.type == "import_audio":
            audio_file = data.get("audio_file")
            name = data.get("object_name") or (Path(audio_file).stem if audio_file else None)
            return self._child_path(data.get("import_location"), name)
        if op.type == "set_name":
            target = data.get("target")
            new_name = data.get("new_name")
            if isinstance(target, str) and target.startswith("\\") and "\\" in target:
                return self._child_path(target.rsplit("\\", 1)[0], new_name)
        if op.type == "move_object":
            target = data.get("target")
            if isinstance(target, str) and target.startswith("\\") and "\\" in target:
                return self._child_path(data.get("new_parent"), target.rsplit("\\", 1)[1])
        return None

    @staticmethod
    def _child_path(parent: Any, name: Any) -> str | None:
        if not isinstance(parent, str) or not parent.startswith("\\") or not name:
            return None
        return parent.rstrip("\\") + "\\" + str(name)

    def _validate_verify_fields(self, op: Operation) -> None:
        data = op.data
        check = data.get("check")
        if check not in VERIFY_CHECKS:
            self._add_error(op, f"Unsupported verify check: {check}")
            return
        if check in {"object_properties", "descendant_counts"} and not isinstance(data.get("expected"), dict):
            self._add_error(op, "Verify check requires dict field: expected")
        if check == "object_reference":
            if not data.get("reference"):
                self._add_error(op, "Verify object_reference requires field: reference")
            if "expected" not in data:
                self._add_error(op, "Verify object_reference requires field: expected")
        if check == "soundbank_inclusion" and not data.get("object_ref"):
            self._add_error(op, "Verify soundbank_inclusion requires field: object_ref")

    def _apply_one(self, op: Operation, adapter: BackendAdapter | None = None) -> OperationResult:
        spec = adapter.operation_spec(op.type) if adapter is not None else OPERATION_SPECS.get(op.type)
        if spec is None:
            raise WaapiError(f"Unsupported operation type: {op.type}")
        # A backend that carries its own handlers supplies them here; the Wwise
        # backend returns None, leaving this the same self-dispatch it always was.
        owner: Any = self
        if adapter is not None:
            owner = adapter.operation_handlers or self
        method = getattr(owner, spec.apply_method, None)
        if not method:
            raise WaapiError(f"Operation handler is not implemented: {op.type} -> {spec.apply_method}")
        return method(op)

    def _apply_create_object(self, op: Operation) -> OperationResult:
        data = op.data
        created = self.waapi.create_object(
            data["parent"],
            data["object_type"],
            data["name"],
            data.get("on_name_conflict", "merge"),
            data.get("properties"),
        )
        return OperationResult(
            op.id,
            True,
            f"Created {data['object_type']}: {data['name']}",
            created.get("id"),
            created.get("path"),
            created,
        )

    def _apply_import_audio(self, op: Operation) -> OperationResult:
        data = op.data
        imported = self.waapi.import_audio(
            data["audio_file"],
            data["import_location"],
            data.get("object_name"),
            data.get("sound_type", "Sound"),
            data.get("language", "SFX"),
        )
        return OperationResult(
            op.id,
            True,
            f"Imported audio: {data['audio_file']}",
            imported.get("id"),
            imported.get("path"),
            imported,
        )

    def _apply_create_event(self, op: Operation) -> OperationResult:
        data = op.data
        if "actions" in data:
            from batchweaponiser.wwise.wwise_event_actions import apply_event_actions

            created = apply_event_actions(self.waapi, data)
        else:
            created = self.waapi.create_event(
                data["event_name"],
                data["event_parent"],
                data["target"],
                data.get("action_type", "play"),
                data.get("on_name_conflict", "replace"),
                data.get("action_properties"),
            )
        return OperationResult(
            op.id,
            True,
            f"Created event: {data['event_name']}",
            created.get("id"),
            created.get("path"),
            created,
        )

    def _apply_set_property(self, op: Operation) -> OperationResult:
        data = op.data
        from batchweaponiser.wwise.native_fields import check_previous
        check_previous(self.waapi, data)
        result = self.waapi.set_property(data["target"], data["property"], data["value"])
        return OperationResult(op.id, True, f"Set {data['property']} on {data['target']}", details=result)

    def _apply_set_reference(self, op: Operation) -> OperationResult:
        data = op.data
        from batchweaponiser.wwise.native_fields import check_previous
        check_previous(self.waapi, data)
        result = self.waapi.set_reference(data["target"], data["reference"], data["value"])
        return OperationResult(op.id, True, f"Set {data['reference']} on {data['target']}", details=result)

    def _apply_apply_template(self, op: Operation) -> OperationResult:
        data = op.data
        result = self.templates.apply_template(
            data["target"],
            data["template_name"],
            bool(data.get("prefer_snapshot", False)),
        )
        return OperationResult(
            op.id,
            not result.get("errors"),
            f"Applied template {data['template_name']} to {data['target']}",
            object_id=result.get("target"),
            details=result,
        )

    def _apply_create_soundbank(self, op: Operation) -> OperationResult:
        data = op.data
        created = self.waapi.create_soundbank(
            data["bank_name"],
            data.get("bank_parent", "\\SoundBanks\\Default Work Unit"),
            data.get("on_name_conflict", "merge"),
        )
        return OperationResult(
            op.id,
            True,
            f"Created SoundBank: {data['bank_name']}",
            created.get("id"),
            created.get("path"),
            created,
        )

    def _apply_add_to_soundbank(self, op: Operation) -> OperationResult:
        data = op.data
        result = self.waapi.add_to_soundbank(
            data["soundbank"],
            list(data["object_refs"]),
            data.get("filters"),
        )
        return OperationResult(op.id, True, f"Added objects to SoundBank: {data['soundbank']}", details=result)

    def _apply_sync_originals(self, op: Operation) -> OperationResult:
        data = op.data
        result = self.waapi.sync_folder_to_originals(
            data["source_folder"],
            data.get("sound_type", "SFX"),
        )
        return OperationResult(
            op.id,
            not result.get("errors"),
            f"Synced {len(result.get('copied', []))} files to Originals",
            details=result,
        )

    def _apply_set_name(self, op: Operation) -> OperationResult:
        data = op.data
        result = self.waapi.set_name(data["target"], data["new_name"])
        return OperationResult(
            op.id,
            True,
            f"Renamed {data['target']} -> {data['new_name']}",
            details=result,
        )

    def _apply_move_object(self, op: Operation) -> OperationResult:
        data = op.data
        result = self.waapi.move_object(data["target"], data["new_parent"])
        return OperationResult(
            op.id,
            True,
            f"Moved {data['target']} under {data['new_parent']}",
            details=result,
        )

    def _apply_verify(self, op: Operation) -> OperationResult:
        data = op.data
        check = data["check"]
        target = data["target"]
        if check == "object_exists":
            result = self.waapi.verify_object_exists(target)
            success = result["exists"]
        elif check == "object_properties":
            result = self.waapi.verify_object_properties(target, data.get("expected", {}))
            success = result["exists"] and not result["mismatches"]
        elif check == "event_action":
            result = self.waapi.verify_event_action(
                target,
                data.get("expected_action_type"),
                data.get("expected_target"),
                data.get("expected_target_ref"),
                data.get("expected_action_properties"),
            )
            success = not result["mismatches"]
        elif check == "soundbank_inclusion":
            result = self.waapi.verify_soundbank_inclusion(
                target,
                data.get("object_ref", ""),
                data.get("filters"),
            )
            success = result["matched"]
        elif check == "descendant_counts":
            actual = self.waapi.count_descendants_by_type(target)
            target_exists = actual.pop("__target_exists__", True)
            is_voice_available = actual.pop("__is_voice_available__", True)
            expected = data.get("expected", {})
            voice_kinds = {"Sound Voice", "Sound SFX"}
            mismatches = (
                []
                if target_exists
                else [{"type": "object", "expected": "exists", "actual": "missing"}]
            )
            for kind in expected:
                if kind in voice_kinds and not is_voice_available:
                    mismatches.append(
                        {
                            "type": kind,
                            "expected": expected[kind],
                            "actual": "unknown",
                            "note": "@IsVoice unavailable in this Wwise version; cannot verify Voice/SFX split.",
                        }
                    )
                    continue
                if actual.get(kind, 0) != expected[kind]:
                    mismatches.append({"type": kind, "expected": expected[kind], "actual": actual.get(kind, 0)})
            result = {"target": target, "counts": actual, "mismatches": mismatches}
            success = not mismatches
        elif check == "object_reference":
            ref_name = data.get("reference", "")
            expected_value = data.get("expected")
            obj = self.waapi.get_object(target, [f"@{ref_name.lstrip('@')}"]) or {}
            target_exists = bool(obj)
            actual_ref = obj.get(f"@{ref_name.lstrip('@')}")
            actual_name = actual_ref.get("name") if isinstance(actual_ref, dict) else actual_ref
            if not target_exists:
                mismatches = [{"reference": ref_name, "expected": "target exists", "actual": "missing"}]
            elif actual_name == expected_value:
                mismatches = []
            else:
                mismatches = [{"reference": ref_name, "expected": expected_value, "actual": actual_name}]
            result = {
                "target": target,
                "exists": target_exists,
                "reference": ref_name,
                "actual": actual_name,
                "mismatches": mismatches,
            }
            success = not mismatches
        else:
            raise WaapiError(f"Unsupported verify check: {check}")
        message = f"Verify {check} on {target}: {'OK' if success else 'MISMATCH'}"
        return OperationResult(op.id, success, message, details=result)

    def _admit_wwise_operation(self, op: Operation) -> dict[str, Any]:
        from batchweaponiser.wwise.wwise_object_scope import admit_copy_object, snapshot_delete_scope
        from batchweaponiser.wwise.wwise_soundbank_build import (
            admit_generate_soundbanks,
            project_output_layout,
            resolve_existing_soundbank,
        )

        if op.type == "generate_soundbanks":
            identity = self.waapi.get_project_identity()
            layout = project_output_layout(identity.get("raw") or {})
            return admit_generate_soundbanks(
                op.data,
                layout=layout,
                resolve_bank=lambda name: resolve_existing_soundbank(self.waapi, name),
            )
        if op.type == "copy_object":
            return admit_copy_object(self.waapi, op.data)
        if op.type == "delete_object":
            return snapshot_delete_scope(self.waapi, str(op.data.get("object") or ""))
        from batchweaponiser.wwise.wwise_rtpc_state_switch import (
            admit_create_authoring_object,
            admit_runtime_setting,
            admit_set_game_parameter_range,
            admit_set_object_rtpc,
            admit_set_state_groups,
            admit_set_state_properties,
            admit_set_switch_container_group,
            admit_switch_assignment,
        )
        from batchweaponiser.wwise.wwise_transport import admit_transport_control

        create_types = {
            "create_game_parameter": "GameParameter",
            "create_state_group": "StateGroup",
            "create_state": "State",
            "create_switch_group": "SwitchGroup",
            "create_switch": "Switch",
            "create_switch_container": "SwitchContainer",
        }
        if op.type in create_types:
            return admit_create_authoring_object(self.waapi, op.data, object_type=create_types[op.type])
        if op.type == "set_game_parameter_range":
            return admit_set_game_parameter_range(self.waapi, op.data)
        if op.type == "set_object_rtpc":
            return admit_set_object_rtpc(self.waapi, op.data)
        if op.type == "set_state_groups":
            return admit_set_state_groups(self.waapi, op.data)
        if op.type == "set_state_properties":
            return admit_set_state_properties(self.waapi, op.data)
        if op.type == "set_switch_container_group":
            return admit_set_switch_container_group(self.waapi, op.data)
        if op.type == "assign_switch_container":
            return admit_switch_assignment(self.waapi, op.data, remove=False)
        if op.type == "unassign_switch_container":
            return admit_switch_assignment(self.waapi, op.data, remove=True)
        if op.type == "set_runtime_rtpc":
            return admit_runtime_setting(op.data, kind="rtpc", service=self.waapi)
        if op.type == "reset_runtime_rtpc":
            return admit_runtime_setting(op.data, kind="reset_rtpc", service=self.waapi)
        if op.type == "set_runtime_state":
            return admit_runtime_setting(op.data, kind="state", service=self.waapi)
        if op.type == "set_runtime_switch":
            return admit_runtime_setting(op.data, kind="switch", service=self.waapi)
        if op.type == "transport_control":
            return admit_transport_control(self.waapi, op.data)
        return {}

    def _apply_generate_soundbanks(self, op: Operation) -> OperationResult:
        from batchweaponiser.wwise.wwise_apply_authorization import WwiseApplyRefused
        from batchweaponiser.wwise.wwise_soundbank_build import apply_generate_soundbanks

        try:
            admission = self._admit_wwise_operation(op)
            details = apply_generate_soundbanks(self.waapi, admission)
        except WwiseApplyRefused as exc:
            return OperationResult(op.id, False, str(exc), details=exc.to_result())
        written = list(details.get("written_files") or [])
        if details.get("write_to_disk") and written:
            details["copied"] = written
        error = details.get("official_error")
        success = not error
        if error:
            message = "SoundBank generate failed: " + str(error)
        elif written:
            message = "Generated SoundBanks and wrote " + str(len(written)) + " file(s)"
        elif details.get("write_to_disk"):
            message = "SoundBank generate returned with no new disk files"
        else:
            message = "SoundBank generate ran with writeToDisk=false; no disk files were claimed"
        return OperationResult(op.id, success, message, details=details)

    def _apply_convert_external_sources(self, op: Operation) -> OperationResult:
        from batchweaponiser.wwise.wwise_apply_authorization import WwiseApplyRefused
        from batchweaponiser.wwise.wwise_soundbank_build import admit_convert_external_sources, apply_convert_external_sources

        try:
            admission = admit_convert_external_sources(op.data)
            details = apply_convert_external_sources(self.waapi, admission)
        except WwiseApplyRefused as exc:
            return OperationResult(op.id, False, str(exc), details=exc.to_result())
        written = list(details.get("written_files") or [])
        if written:
            details["copied"] = written
        return OperationResult(op.id, True, "Converted external sources", details=details)

    def _apply_copy_object(self, op: Operation) -> OperationResult:
        from batchweaponiser.wwise.wwise_apply_authorization import WwiseApplyRefused
        from batchweaponiser.wwise.wwise_object_scope import apply_copy_object

        try:
            admission = self._admit_wwise_operation(op)
            details = apply_copy_object(self.waapi, admission)
        except WwiseApplyRefused as exc:
            return OperationResult(op.id, False, str(exc), details=exc.to_result())
        copied = details.get("copied") or {}
        return OperationResult(
            op.id,
            True,
            "Copied object",
            copied.get("id"),
            copied.get("path"),
            details,
        )

    def _apply_delete_object(self, op: Operation) -> OperationResult:
        from batchweaponiser.wwise.wwise_apply_authorization import WwiseApplyRefused
        from batchweaponiser.wwise.wwise_object_scope import apply_delete_object

        try:
            admission = self._admit_wwise_operation(op)
            details = apply_delete_object(self.waapi, admission)
            details["first_state"] = {
                "target": admission.get("target"),
                "descendants": admission.get("descendants"),
                "scope_ids": admission.get("scope_ids"),
            }
        except WwiseApplyRefused as exc:
            return OperationResult(op.id, False, str(exc), details=exc.to_result())
        success = bool(details.get("official_delete_confirmed"))
        message = "Deleted object" if success else "Delete returned but official scope still has objects"
        return OperationResult(
            op.id,
            success,
            message,
            details.get("deleted_id"),
            (admission.get("target") or {}).get("path"),
            details,
        )


    def _apply_admitted_authoring(self, op: Operation, applier, message: str) -> OperationResult:
        from batchweaponiser.wwise.wwise_apply_authorization import WwiseApplyRefused

        try:
            admission = self._admit_wwise_operation(op)
            details = applier(self.waapi, admission)
        except WwiseApplyRefused as exc:
            return OperationResult(op.id, False, str(exc), details=exc.to_result())
        official = details.get("official")
        if not isinstance(official, dict):
            official = details.get("container") or details.get("owner") or details.get("target") or {}
        return OperationResult(
            op.id,
            True,
            message,
            official.get("id") or (details.get("created_transports") or [None])[0],
            official.get("path"),
            details,
        )

    def _apply_create_game_parameter(self, op: Operation) -> OperationResult:
        from batchweaponiser.wwise.wwise_rtpc_state_switch import apply_create_authoring_object

        return self._apply_admitted_authoring(op, apply_create_authoring_object, "Created Game Parameter")

    def _apply_create_state_group(self, op: Operation) -> OperationResult:
        from batchweaponiser.wwise.wwise_rtpc_state_switch import apply_create_authoring_object

        return self._apply_admitted_authoring(op, apply_create_authoring_object, "Created State Group")

    def _apply_create_state(self, op: Operation) -> OperationResult:
        from batchweaponiser.wwise.wwise_rtpc_state_switch import apply_create_authoring_object

        return self._apply_admitted_authoring(op, apply_create_authoring_object, "Created State")

    def _apply_create_switch_group(self, op: Operation) -> OperationResult:
        from batchweaponiser.wwise.wwise_rtpc_state_switch import apply_create_authoring_object

        return self._apply_admitted_authoring(op, apply_create_authoring_object, "Created Switch Group")

    def _apply_create_switch(self, op: Operation) -> OperationResult:
        from batchweaponiser.wwise.wwise_rtpc_state_switch import apply_create_authoring_object

        return self._apply_admitted_authoring(op, apply_create_authoring_object, "Created Switch")

    def _apply_create_switch_container(self, op: Operation) -> OperationResult:
        from batchweaponiser.wwise.wwise_rtpc_state_switch import apply_create_authoring_object

        return self._apply_admitted_authoring(op, apply_create_authoring_object, "Created Switch Container")

    def _apply_set_game_parameter_range(self, op: Operation) -> OperationResult:
        from batchweaponiser.wwise.wwise_rtpc_state_switch import apply_set_game_parameter_range

        return self._apply_admitted_authoring(op, apply_set_game_parameter_range, "Set Game Parameter range")

    def _apply_set_object_rtpc(self, op: Operation) -> OperationResult:
        from batchweaponiser.wwise.wwise_rtpc_state_switch import apply_set_object_rtpc

        return self._apply_admitted_authoring(op, apply_set_object_rtpc, "Set object RTPC")

    def _apply_set_state_groups(self, op: Operation) -> OperationResult:
        from batchweaponiser.wwise.wwise_rtpc_state_switch import apply_set_state_groups

        return self._apply_admitted_authoring(op, apply_set_state_groups, "Set State Groups")

    def _apply_set_state_properties(self, op: Operation) -> OperationResult:
        from batchweaponiser.wwise.wwise_rtpc_state_switch import apply_set_state_properties

        return self._apply_admitted_authoring(op, apply_set_state_properties, "Set state properties")

    def _apply_set_switch_container_group(self, op: Operation) -> OperationResult:
        from batchweaponiser.wwise.wwise_rtpc_state_switch import apply_set_switch_container_group

        return self._apply_admitted_authoring(op, apply_set_switch_container_group, "Set Switch Container group")

    def _apply_assign_switch_container(self, op: Operation) -> OperationResult:
        from batchweaponiser.wwise.wwise_rtpc_state_switch import apply_switch_assignment

        return self._apply_admitted_authoring(op, apply_switch_assignment, "Assigned Switch Container child")

    def _apply_unassign_switch_container(self, op: Operation) -> OperationResult:
        from batchweaponiser.wwise.wwise_rtpc_state_switch import apply_switch_assignment

        return self._apply_admitted_authoring(op, apply_switch_assignment, "Removed Switch Container assignment")

    def _apply_runtime_kind(self, op: Operation, kind: str, message: str) -> OperationResult:
        from batchweaponiser.wwise.wwise_apply_authorization import WwiseApplyRefused
        from batchweaponiser.wwise.wwise_rtpc_state_switch import apply_runtime_setting

        try:
            admission = self._admit_wwise_operation(op)
            details = apply_runtime_setting(self.waapi, admission)
        except WwiseApplyRefused as exc:
            return OperationResult(op.id, False, str(exc), details=exc.to_result())
        if not details.get("official_value_readback"):
            return OperationResult(
                op.id,
                True,
                message + "; no official get, first state and recovery are unverified",
                details=details,
            )
        if details.get("contract_complete"):
            return OperationResult(op.id, True, message + "; official get and first-state recovery confirmed", details=details)
        return OperationResult(
            op.id,
            False,
            message + " did not complete official get and first-state recovery",
            details=details,
        )

    def _apply_set_runtime_rtpc(self, op: Operation) -> OperationResult:
        return self._apply_runtime_kind(op, "rtpc", "Set runtime RTPC (session, not authoring)")

    def _apply_reset_runtime_rtpc(self, op: Operation) -> OperationResult:
        return self._apply_runtime_kind(op, "reset_rtpc", "Reset runtime RTPC (session, not authoring)")

    def _apply_set_runtime_state(self, op: Operation) -> OperationResult:
        return self._apply_runtime_kind(op, "state", "Set runtime State (session, not authoring)")

    def _apply_set_runtime_switch(self, op: Operation) -> OperationResult:
        return self._apply_runtime_kind(op, "switch", "Set runtime Switch (session, not authoring)")

    def _apply_transport_control(self, op: Operation) -> OperationResult:
        from batchweaponiser.wwise.wwise_apply_authorization import WwiseApplyRefused
        from batchweaponiser.wwise.wwise_transport import apply_transport_control

        created = getattr(self, "_session_transports", None)
        if created is None:
            created = []
            self._session_transports = created
        try:
            admission = self._admit_wwise_operation(op)
            details = apply_transport_control(self.waapi, admission, created=created)
        except WwiseApplyRefused as exc:
            return OperationResult(op.id, False, str(exc), details=exc.to_result())
        except Exception as exc:
            details = {
                "official_error": str(exc),
                "acceptance": "console_api",
                "heard_audio": False,
                "scope": "session",
                "created_transports": list(created),
            }
            return OperationResult(op.id, False, "Transport Console/API call failed: " + str(exc), details=details)
        return OperationResult(
            op.id,
            True,
            "Transport " + str(details.get("action") or "control") + " (Console/API, not audible acceptance)",
            details.get("transport"),
            details=details,
        )
