from __future__ import annotations

from pathlib import PureWindowsPath
from typing import Any

from batchweaponiser.core.operation_plan import Operation, OperationPlan


def split_wwise_path(path: str) -> tuple[str, str]:
    clean = path.rstrip("\\")
    if "\\" not in clean.strip("\\"):
        return "\\", clean.strip("\\")
    parent, name = clean.rsplit("\\", 1)
    return parent or "\\", name


def create_folder_operation(path: str) -> Operation:
    parent, name = split_wwise_path(path)
    return Operation(
        type="create_object",
        description=f"Ensure folder exists: {path}",
        data={
            "parent": parent,
            "object_type": "Folder",
            "name": name,
            "on_name_conflict": "merge",
        },
    )


def route_events_plan(
    request: str,
    event_names: list[str],
    default_parent: str,
    target_map: dict[str, str] | None = None,
    explicit_routes: list[dict[str, Any]] | None = None,
    prefix_routes: list[dict[str, Any]] | None = None,
    create_events: bool = True,
) -> OperationPlan:
    """Build event folder/event operations from explicit and prefix route rules.

    explicit_routes example:
      {"events": ["Stop_VO_Guide"], "parent": "\\Events\\Test\\VO_Guide_Shop"}

    prefix_routes example:
      {"prefix": "Play_VO_Guide_", "parent": "\\Events\\Test\\VO_Guide",
       "group_index": 0}
    """

    target_map = target_map or {}
    explicit_routes = explicit_routes or []
    prefix_routes = prefix_routes or []
    operations: list[Operation] = []
    folders: set[str] = set()
    unknown: list[str] = []

    def ensure_folder(path: str) -> None:
        if path not in folders:
            folders.add(path)
            operations.append(create_folder_operation(path))

    for event_name in event_names:
        parent = _match_explicit(event_name, explicit_routes)
        if not parent:
            parent = _match_prefix(event_name, prefix_routes)
        if not parent:
            parent = default_parent
        if not parent:
            unknown.append(event_name)
            continue

        ensure_folder(parent)
        if create_events:
            target = target_map.get(event_name, "")
            operations.append(
                Operation(
                    type="create_event",
                    description=f"Create event {event_name} under {parent}",
                    enabled=bool(target),
                    data={
                        "event_name": event_name,
                        "event_parent": parent,
                        "target": target,
                        "action_type": _infer_action_type(event_name),
                        "on_name_conflict": "replace",
                    },
                    warnings=[] if target else ["No target supplied; disabled until target is set."],
                )
            )

    plan = OperationPlan(
        title="Wwise event routing plan",
        request=request,
        operations=operations,
    )
    if unknown:
        plan.warnings.append(
            "Unrouted events: " + ", ".join(unknown)
        )
    return plan


def _match_explicit(event_name: str, routes: list[dict[str, Any]]) -> str | None:
    for route in routes:
        names = set(route.get("events") or route.get("event_names") or [])
        if event_name in names:
            return route.get("parent") or route.get("target_parent")
    return None


def _match_prefix(event_name: str, routes: list[dict[str, Any]]) -> str | None:
    for route in routes:
        prefix = route.get("prefix", "")
        if not prefix or not event_name.startswith(prefix):
            continue
        base_parent = route.get("parent") or route.get("target_parent")
        if not base_parent:
            continue
        rest = event_name[len(prefix) :]
        tokens = [part for part in rest.split("_") if part]
        group_index = int(route.get("group_index", 0))
        if tokens and 0 <= group_index < len(tokens):
            clean_parent = base_parent.rstrip("\\")
            return f"{clean_parent}\\{tokens[group_index]}"
        return base_parent
    return None


def _infer_action_type(event_name: str) -> str:
    return "stop" if event_name.lower().startswith("stop_") else "play"


def draft_operations_from_files(
    request: str,
    audio_files: list[str],
    import_location: str,
    event_parent: str | None = None,
    event_name_template: str | None = None,
) -> OperationPlan:
    operations: list[Operation] = []
    for file in audio_files:
        name = PureWindowsPath(file).stem
        operations.append(
            Operation(
                type="import_audio",
                description=f"Import {file}",
                data={
                    "audio_file": file,
                    "import_location": import_location,
                    "object_name": name,
                    "sound_type": "Sound",
                },
            )
        )
        if event_parent and event_name_template:
            event_name = event_name_template.format(name=name)
            operations.append(
                Operation(
                    type="create_event",
                    description=f"Create event {event_name}",
                    data={
                        "event_name": event_name,
                        "event_parent": event_parent,
                        "target": f"{import_location}\\{name}",
                        "action_type": "play",
                    },
                )
            )
    return OperationPlan(title="Wwise audio import plan", request=request, operations=operations)
