from __future__ import annotations

import copy
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Literal

OperationType = Literal[
    "create_object",
    "import_audio",
    "create_event",
    "set_property",
    "set_reference",
    "apply_template",
    "create_soundbank",
    "add_to_soundbank",
    "sync_originals",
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
    "set_name",
    "move_object",
    "verify",
]

#: Authoring backend a plan is written against. Defaults to ``"wwise"``
#: everywhere so plans, presets and fixtures predating the multi-backend split
#: keep resolving to the backend they were written for.
Target = Literal["wwise", "fmod"]
DEFAULT_TARGET: Target = "wwise"


@dataclass(frozen=True, slots=True)
class OperationSpec:
    required: tuple[str, ...]
    apply_method: str
    wwise_mutating: bool = True
    filesystem: bool = False
    session: bool = False


OPERATION_SPECS: dict[str, OperationSpec] = {
    "create_object": OperationSpec(("parent", "object_type", "name"), "_apply_create_object"),
    "import_audio": OperationSpec(("audio_file", "import_location"), "_apply_import_audio"),
    "create_event": OperationSpec(("event_name", "event_parent", "target"), "_apply_create_event"),
    "set_property": OperationSpec(("target", "property", "value"), "_apply_set_property"),
    "set_reference": OperationSpec(("target", "reference", "value"), "_apply_set_reference"),
    "apply_template": OperationSpec(("target", "template_name"), "_apply_apply_template"),
    "create_soundbank": OperationSpec(("bank_name",), "_apply_create_soundbank"),
    "add_to_soundbank": OperationSpec(("soundbank", "object_refs"), "_apply_add_to_soundbank"),
    "sync_originals": OperationSpec(("source_folder",), "_apply_sync_originals", wwise_mutating=False, filesystem=True),
    "generate_soundbanks": OperationSpec(("soundbanks", "platforms"), "_apply_generate_soundbanks", wwise_mutating=False, filesystem=True),
    "convert_external_sources": OperationSpec(("sources",), "_apply_convert_external_sources", wwise_mutating=False, filesystem=True),
    "copy_object": OperationSpec(("object", "parent"), "_apply_copy_object"),
    "delete_object": OperationSpec(("object",), "_apply_delete_object"),
    "create_game_parameter": OperationSpec(("name",), "_apply_create_game_parameter"),
    "create_state_group": OperationSpec(("name",), "_apply_create_state_group"),
    "create_state": OperationSpec(("name", "parent"), "_apply_create_state"),
    "create_switch_group": OperationSpec(("name",), "_apply_create_switch_group"),
    "create_switch": OperationSpec(("name", "parent"), "_apply_create_switch"),
    "create_switch_container": OperationSpec(("name",), "_apply_create_switch_container"),
    "set_game_parameter_range": OperationSpec(("object", "min", "max"), "_apply_set_game_parameter_range"),
    "set_object_rtpc": OperationSpec(("object",), "_apply_set_object_rtpc"),
    "set_state_groups": OperationSpec(("object",), "_apply_set_state_groups"),
    "set_state_properties": OperationSpec(("object", "state_properties"), "_apply_set_state_properties"),
    "set_switch_container_group": OperationSpec(("object", "group"), "_apply_set_switch_container_group"),
    "assign_switch_container": OperationSpec(("child", "state_or_switch"), "_apply_assign_switch_container"),
    "unassign_switch_container": OperationSpec(("child", "state_or_switch"), "_apply_unassign_switch_container"),
    "set_runtime_rtpc": OperationSpec(("rtpc", "value"), "_apply_set_runtime_rtpc", wwise_mutating=False, session=True),
    "reset_runtime_rtpc": OperationSpec(("rtpc",), "_apply_reset_runtime_rtpc", wwise_mutating=False, session=True),
    "set_runtime_state": OperationSpec(("state_group", "state"), "_apply_set_runtime_state", wwise_mutating=False, session=True),
    "set_runtime_switch": OperationSpec(("switch_group", "switch"), "_apply_set_runtime_switch", wwise_mutating=False, session=True),
    "transport_control": OperationSpec(("action",), "_apply_transport_control", wwise_mutating=False, session=True),
    "set_name": OperationSpec(("target", "new_name"), "_apply_set_name"),
    "move_object": OperationSpec(("target", "new_parent"), "_apply_move_object"),
    "verify": OperationSpec(("target", "check"), "_apply_verify", wwise_mutating=False),
}

READ_ONLY_OPERATION_TYPES = {name for name, spec in OPERATION_SPECS.items() if not spec.wwise_mutating and not spec.filesystem and not spec.session}
WWISE_MUTATING_OPERATION_TYPES = {name for name, spec in OPERATION_SPECS.items() if spec.wwise_mutating}
FILESYSTEM_OPERATION_TYPES = {name for name, spec in OPERATION_SPECS.items() if spec.filesystem}
SESSION_OPERATION_TYPES = {name for name, spec in OPERATION_SPECS.items() if spec.session}
MUTATING_OPERATION_TYPES = WWISE_MUTATING_OPERATION_TYPES | FILESYSTEM_OPERATION_TYPES | SESSION_OPERATION_TYPES

VERIFY_CHECKS = {
    "object_exists",
    "object_properties",
    "event_action",
    "soundbank_inclusion",
    "descendant_counts",
    "object_reference",
}


@dataclass(slots=True)
class Operation:
    """A single previewable Wwise change.

    The schema is intentionally permissive because Codex will generate operations
    from natural language, then validation normalizes and reports missing fields.
    """

    type: OperationType
    id: str = field(default_factory=lambda: f"op_{uuid.uuid4().hex[:10]}")
    description: str = ""
    enabled: bool = True
    status: Literal["pending", "validated", "applied", "failed", "skipped"] = "pending"
    data: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    error_code: str | None = None

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "Operation":
        data = copy.deepcopy(value)
        op_type = data.pop("type")
        known = {
            "id",
            "description",
            "enabled",
            "status",
            "data",
            "warnings",
            "errors",
            "error_code",
        }
        kwargs = {key: data.pop(key) for key in list(data.keys()) if key in known}
        raw_payload = kwargs.pop("data", {})
        if raw_payload is None:
            payload: dict[str, Any] = {}
        elif isinstance(raw_payload, dict):
            payload = dict(raw_payload)
        else:
            raise TypeError("Operation data must be an object")
        for field_name in ("warnings", "errors"):
            if field_name not in kwargs:
                continue
            raw_messages = kwargs[field_name]
            if raw_messages is None:
                kwargs[field_name] = []
            elif isinstance(raw_messages, list):
                kwargs[field_name] = list(raw_messages)
            else:
                raise TypeError(f"Operation {field_name} must be a list")
        payload.update(data)
        return cls(type=op_type, data=payload, **kwargs)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "type": self.type,
            "description": self.description,
            "enabled": self.enabled,
            "status": self.status,
            "data": copy.deepcopy(self.data),
            "warnings": list(self.warnings),
            "errors": list(self.errors),
            **({"error_code": self.error_code} if self.error_code else {}),
        }


@dataclass(slots=True)
class OperationPlan:
    id: str = field(default_factory=lambda: f"plan_{uuid.uuid4().hex[:12]}")
    title: str = "BatchWeaponiser operation plan"
    request: str = ""
    created_at: str = field(default_factory=lambda: time.strftime("%Y-%m-%d %H:%M:%S"))
    status: Literal["draft", "validated", "applied", "applied_with_verify_failures", "failed"] = "draft"
    target: Target = DEFAULT_TARGET
    operations: list[Operation] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "OperationPlan":
        operations = [Operation.from_dict(op) for op in value.get("operations", [])]
        return cls(
            id=value.get("id") or f"plan_{uuid.uuid4().hex[:12]}",
            title=value.get("title") or "BatchWeaponiser operation plan",
            request=value.get("request", ""),
            created_at=value.get("created_at") or time.strftime("%Y-%m-%d %H:%M:%S"),
            status=value.get("status", "draft"),
            target=value.get("target") or DEFAULT_TARGET,
            operations=operations,
            warnings=list(value.get("warnings", [])),
            errors=list(value.get("errors", [])),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "request": self.request,
            "created_at": self.created_at,
            "status": self.status,
            "target": self.target,
            "operations": [op.to_dict() for op in self.operations],
            "warnings": list(self.warnings),
            "errors": list(self.errors),
            "summary": self.summary(),
        }

    def summary(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for op in self.operations:
            counts[op.type] = counts.get(op.type, 0) + 1
        return {
            "total": len(self.operations),
            "enabled": sum(1 for op in self.operations if op.enabled),
            "disabled": sum(1 for op in self.operations if not op.enabled),
            **counts,
        }


@dataclass(slots=True)
class OperationResult:
    operation_id: str
    success: bool
    message: str
    object_id: str | None = None
    object_path: str | None = None
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "operation_id": self.operation_id,
            "success": self.success,
            "message": self.message,
            "object_id": self.object_id,
            "object_path": self.object_path,
            "details": copy.deepcopy(self.details),
        }


def normalize_plan(plan: dict[str, Any] | OperationPlan) -> OperationPlan:
    if isinstance(plan, OperationPlan):
        return plan
    return OperationPlan.from_dict(plan)


def make_plan(
    request: str,
    operations: list[dict[str, Any]] | list[Operation],
    title: str = "BatchWeaponiser operation plan",
    target: Target = DEFAULT_TARGET,
) -> OperationPlan:
    normalized = [
        op if isinstance(op, Operation) else Operation.from_dict(op)
        for op in operations
    ]
    return OperationPlan(title=title, request=request, target=target, operations=normalized)
