"""Read-only Wwise preflight and official admission before token issuance."""

from __future__ import annotations

from typing import Any, Mapping

from batchweaponiser.core.operation_plan import FILESYSTEM_OPERATION_TYPES, WWISE_MUTATING_OPERATION_TYPES, Operation, OperationPlan
from batchweaponiser.wwise.wwise_apply_authorization import E_INVALID_ARGUMENT, WwiseApplyRefused
from batchweaponiser.wwise.wwise_object_scope import admit_copy_object, snapshot_delete_scope
from batchweaponiser.wwise.wwise_soundbank_build import admit_convert_external_sources, admit_generate_soundbanks, project_output_layout, resolve_existing_soundbank


_PREVIEW_TYPES = {
    "generate_soundbanks",
    "convert_external_sources",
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
}


def _operations(plan: Any) -> list[Any]:
    if isinstance(plan, OperationPlan):
        return list(plan.operations)
    if isinstance(plan, Mapping):
        return list(plan.get("operations") or [])
    return []


def _op_mapping(op: Any) -> dict[str, Any]:
    if isinstance(op, Mapping):
        return dict(op)
    data = dict(getattr(op, "data", None) or {})
    return {
        **data,
        "id": getattr(op, "id", ""),
        "type": getattr(op, "type", ""),
    }


def preview_one_wwise_operation(service: Any, op: Mapping[str, Any], *, layout: Mapping[str, Any]) -> dict[str, Any]:
    op_type = str(op.get("type") or "")
    preview: dict[str, Any] = {
        "id": op.get("id"),
        "type": op_type,
        "ok": True,
    }
    try:
        if op_type == "generate_soundbanks":
            admission = admit_generate_soundbanks(
                op,
                layout=layout,
                resolve_bank=lambda name: resolve_existing_soundbank(service, name),
            )
        elif op_type == "convert_external_sources":
            admission = admit_convert_external_sources(op)
        elif op_type == "copy_object":
            admission = admit_copy_object(service, op)
        elif op_type == "delete_object":
            admission = snapshot_delete_scope(service, str(op.get("object") or ""))
        elif op_type == "create_event":
            from batchweaponiser.wwise.wwise_event_actions import admit_event_actions

            admission = admit_event_actions(service, dict(op))
        else:
            from batchweaponiser.core.executor import OperationExecutor

            helper = object.__new__(OperationExecutor)
            helper.waapi = service
            admission = helper._admit_wwise_operation(Operation(id=str(op.get("id") or "preview"), type=op_type, data=dict(op)))
            if not admission:
                return preview
        preview["admission"] = {
            key: value
            for key, value in admission.items()
            if key != "args"
        }
        preview["waapi"] = admission.get("waapi")
        preview["not_undoable"] = bool(admission.get("not_undoable"))
        preview["undo_scope"] = admission.get("undo_scope")
    except WwiseApplyRefused as exc:
        preview["ok"] = False
        preview["error"] = str(exc)
        preview["error_code"] = exc.error_code
        preview.update({k: v for k, v in exc.details.items() if k != "error_code"})
    except Exception as exc:
        preview["ok"] = False
        preview["error"] = str(exc)
        preview["error_code"] = "E_APPLY_EXCEPTION"
    return preview


def mixed_filesystem_plan_warning(plan: Any) -> str | None:
    types = []
    for op in _operations(plan):
        mapping = _op_mapping(op)
        types.append(str(mapping.get("type") or ""))
    has_fs = any(item in FILESYSTEM_OPERATION_TYPES for item in types)
    has_mut = any(item in WWISE_MUTATING_OPERATION_TYPES for item in types)
    if has_fs and has_mut:
        return (
            "Plan mixes disk operations (sync_originals, generate_soundbanks, or "
            "convert_external_sources), which are not covered by Wwise undo, with "
            "other operations. Run them as a separate plan for atomicity, or set "
            "allow_non_atomic_filesystem=true."
        )
    return None


def attach_wwise_operation_previews(
    result: dict[str, Any],
    service: Any,
    plan: Any,
    identity: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Attach preflight results without changing the original plan or hash."""
    from batchweaponiser.core.executor import OperationExecutor

    plan_data = plan.to_dict() if isinstance(plan, OperationPlan) else plan
    checked_plan = OperationPlan.from_dict(plan_data)
    OperationExecutor(service)._preflight_apply(checked_plan)
    layout = project_output_layout((identity or {}).get("raw") or {})
    previews = []
    for op in checked_plan.operations:
        if not op.enabled:
            continue
        if op.errors:
            previews.append({
                "id": op.id,
                "type": op.type,
                "ok": False,
                "error": "; ".join(op.errors),
                "error_code": op.error_code or E_INVALID_ARGUMENT,
            })
        elif op.type in _PREVIEW_TYPES or (op.type == "create_event" and "actions" in op.data):
            previews.append(preview_one_wwise_operation(service, _op_mapping(op), layout=layout))
    result["operation_previews"] = previews
    warning = mixed_filesystem_plan_warning(plan)
    if warning:
        result["mixed_filesystem_warning"] = warning
    refused = [item for item in previews if item.get("ok") is False]
    if refused:
        result["ok"] = False
        result["preview_admission_refused"] = True
        result["writes_applied"] = False
        result["writes_may_have_applied"] = False
        if not result.get("error_code"):
            result["error_code"] = refused[0].get("error_code")
        if not result.get("error"):
            result["error"] = refused[0].get("error")
    return result
