from __future__ import annotations

import argparse
import contextlib
import functools
import json
import os
import threading
from importlib import resources
from pathlib import Path
from typing import Any, Literal

import anyio
from pydantic import StrictBool
from mcp.server import CacheHint, MCPServer
from mcp_types import ToolAnnotations

from batchweaponiser.mcp.protocol import LocalMCPServer

from batchweaponiser.core.executor import OperationExecutor
from batchweaponiser.fmod.fmod_plan import make_fmod_plan, preview_summary
from batchweaponiser.core.operation_plan import make_plan, normalize_plan
from batchweaponiser.wwise.routing import (
    draft_operations_from_files,
    route_events_plan,
)
from batchweaponiser.wwise.templates import AudioTemplateStore, TemplateApplicator
from batchweaponiser.wwise.waapi_core import WaapiError, WwiseWaapi

TEMPLATE_URI = "ui://widget/batchweaponiser-change-plan.html"
RESOURCE_MIME_TYPE = "text/html;profile=mcp-app"

waapi: WwiseWaapi | None = None
template_store: AudioTemplateStore | None = None
template_applicator: TemplateApplicator | None = None
executor: OperationExecutor | None = None
_services_lock = threading.RLock()
_preset_lock = threading.RLock()


def _fmod_unclassified_failure(exc: Exception, *, dry_run: bool, stage: str) -> dict[str, Any]:
    """An unexpected execution error cannot establish absence of side effects."""
    details = getattr(exc, "details", None)
    # Only typed pipeline refusals can certify a no-write execution failure.
    # Preserve attached evidence without allowing it to downgrade this envelope.
    uncertain = dry_run is not True or (isinstance(details, dict) and bool(
        details.get("state_uncertain") or details.get("writes_may_have_applied")))
    return {"ok": False, "error": str(exc), "state_uncertain": uncertain,
            "writes_may_have_applied": uncertain, "retry_safe": False,
            "phase": "public_" + stage + "_unclassified_failure",
            **({"details": details} if details is not None else {})}


def get_waapi() -> WwiseWaapi:
    global waapi
    with _services_lock:
        if waapi is None:
            waapi = WwiseWaapi()
        return waapi


def get_template_store() -> AudioTemplateStore:
    global template_store
    with _services_lock:
        if template_store is None:
            template_store = AudioTemplateStore()
        return template_store


def get_template_applicator() -> TemplateApplicator:
    global template_applicator
    with _services_lock:
        if template_applicator is None:
            template_applicator = TemplateApplicator(get_waapi(), get_template_store())
        return template_applicator



def _bound_audit_identity(adapter) -> dict[str, Any]:
    info = adapter.check_connection()
    details = getattr(info, "details", None) or {}
    if not getattr(info, "connected", False):
        raise ValueError("audit requires a connected Studio identity")
    identity = {
        "project_file": getattr(info, "project_path", None) or details.get("project_file"),
        "workspace_id": details.get("workspace_id"),
        "studio_version": getattr(info, "tool_version", None),
    }
    if not identity["project_file"] or not identity["workspace_id"]:
        raise ValueError("audit identity is incomplete")
    return identity


def get_fmod_adapter():
    """The FMOD adapter, constructed on first use and never connected here."""
    from batchweaponiser.core.adapters import get_adapter

    return get_adapter("fmod")


def get_executor() -> OperationExecutor:
    global executor
    with _services_lock:
        if executor is None:
            executor = OperationExecutor(get_waapi(), get_template_applicator())
        return executor


def reset_services() -> None:
    shutdown_services()


def shutdown_services() -> None:
    global waapi, template_store, template_applicator, executor
    with _services_lock:
        service = waapi
        waapi = None
        template_store = None
        template_applicator = None
        executor = None
    from batchweaponiser.wwise.wwise_apply_authorization import reset_wwise_apply_tokens

    reset_wwise_apply_tokens()
    if service is not None:
        try:
            service.disconnect()
        except Exception:
            pass


@contextlib.asynccontextmanager
async def server_lifespan(_: MCPServer):
    try:
        yield None
    finally:
        shutdown_services()


def ok(**data: Any) -> dict[str, Any]:
    return {"ok": True, **data}


def error(exc: Exception) -> dict[str, Any]:
    return {"ok": False, "error": str(exc)}


def failed_plan(exc: Exception, request: str = "", title: str = "BatchWeaponiser operation plan") -> dict[str, Any]:
    plan = make_plan(request, [], title)
    plan.status = "failed"
    plan.errors.append(str(exc))
    data = plan.to_dict()
    data["ok"] = False
    return data


def failed_apply_result(exc: Exception, plan: dict[str, Any] | None = None) -> dict[str, Any]:
    try:
        data = normalize_plan(plan or {}).to_dict()
    except Exception:
        data = make_plan("", [], "BatchWeaponiser operation plan").to_dict()
    data["status"] = "failed"
    data.setdefault("errors", []).append(str(exc))
    data["results"] = []
    data["writes_applied"] = False
    data["writes_may_have_applied"] = False
    data["wwise_writes_applied"] = False
    data["wwise_writes_state"] = "none"
    data["filesystem_writes_applied"] = False
    data["filesystem_writes_state"] = "none"
    data["partial_filesystem_writes"] = []
    data["rollback_attempted"] = False
    data["rollback_confirmed"] = False
    data["rollback_skipped_reason"] = ""
    data["rolled_back"] = False
    data["state_uncertain"] = False
    data["wwise_state_uncertain"] = False
    data["filesystem_state_uncertain"] = False
    data["verify_failed"] = False
    data["saved"] = False
    data["ok"] = False
    return data


def refuse_non_wwise_apply_operation_plan(target: str, *, dry_run: bool) -> dict[str, Any]:
    """Refuse a generic Apply for any plan this Wwise entry does not support.

    This is a product boundary: the entry must not reach a backend, spend a
    Wwise token, or attach Wwise lock/write fields to a non-Wwise refusal.
    """
    from batchweaponiser.wwise.wwise_apply_authorization import E_INVALID_ARGUMENT

    if target == "fmod":
        message = (
            "apply_operation_plan accepts only target='wwise'. "
            "FMOD writes must use apply_fmod_operation_plan so dry-run review, "
            "the independent token and the Metadata snapshot cannot be bypassed."
        )
    else:
        message = (
            "apply_operation_plan accepts only target='wwise'. "
            "Unsupported target %s is not executed. "
            "Use apply_fmod_operation_plan for FMOD plans."
            % repr(target)
        )
    return {
        "ok": False,
        "status": "failed",
        "error": message,
        "error_code": E_INVALID_ARGUMENT,
        "errors": [message],
        "target": target,
        "dry_run": bool(dry_run),
        "token_spent": False,
        "writes_applied": False,
        "writes_may_have_applied": False,
        "saved": False,
    }


mcp = LocalMCPServer(
    "BatchWeaponiser",
    version="1.0.0rc5",
    instructions=(
        "Use this when the user wants to preview or apply changes to an audio "
        "authoring project: Wwise over WAAPI, or FMOD Studio over its scripting "
        "terminal. Always draft or validate an operation plan before calling "
        "apply_operation_plan. Do not apply destructive changes unless the user "
        "explicitly asks to apply. Plans carry a target field that selects the "
        "backend and defaults to wwise. FMOD support can draft, preview and "
        "validate private FMOD operations. FMOD writes are accepted only by the "
        "dedicated dry-run/token/snapshot apply_fmod_operation_plan path; the "
        "legacy generic Apply remains hard-disabled for FMOD."
    ),
    lifespan=server_lifespan,
    cache_hints={
        method: CacheHint(ttl_ms=0, scope="private")
        for method in (
            "tools/list", "resources/list", "resources/read",
            "resources/templates/list", "prompts/list",
        )
    },
)


def threaded_tool(**tool_options: Any):
    """Keep blocking work off the loop; cancellation must not abandon safety cleanup."""

    def decorator(function: Any) -> Any:
        @functools.wraps(function)
        async def invoke(*args: Any, **kwargs: Any) -> Any:
            return await anyio.to_thread.run_sync(functools.partial(function, *args, **kwargs))

        mcp.tool(**tool_options)(invoke)
        return function

    return decorator


@mcp.resource(
    TEMPLATE_URI,
    name="BatchWeaponiser change plan",
    title="BatchWeaponiser Change Plan",
    description="Interactive preview for Wwise operation plans.",
    mime_type=RESOURCE_MIME_TYPE,
)
def change_plan_widget() -> str:
    return resources.files("batchweaponiser.mcp").joinpath("widget.html").read_text(encoding="utf-8")


@threaded_tool(
    title="Get Wwise status",
    description="Use this when you need to check whether Wwise WAAPI is reachable and which version is open.",
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def wwise_status() -> dict[str, Any]:
    try:
        from batchweaponiser.wwise.wwise_apply_authorization import (
            E_PROJECT_IDENTITY_UNAVAILABLE,
            WWISE_APPLY_LOCK_SCOPE,
            resolve_wwise_project_identity,
        )

        service = get_waapi()
        with service.apply_lock:
            info = service.connect() or {}
            project_path = ""
            project_name = ""
            identity_error = ""
            identity_error_code = ""
            try:
                identity = resolve_wwise_project_identity(service)
                project_path = identity["project_path"]
                project_name = identity.get("project_name") or ""
            except Exception as identity_exc:
                identity_error = str(identity_exc)
                identity_error_code = getattr(
                    identity_exc, "error_code", E_PROJECT_IDENTITY_UNAVAILABLE
                )
                identity = None
        version = info.get("version", {}) if isinstance(info, dict) else {}
        layout = {}
        if identity is not None:
            from batchweaponiser.wwise.wwise_query import official_platforms_and_languages

            layout = official_platforms_and_languages(identity)
        return ok(
            connected=True,
            display_name=version.get("displayName"),
            year=version.get("year"),
            project_path=project_path,
            project_name=project_name,
            identity_error=identity_error or None,
            identity_error_code=identity_error_code or None,
            apply_lock_scope=WWISE_APPLY_LOCK_SCOPE,
            platforms=layout.get("platforms") or [],
            languages=layout.get("languages") or [],
            currentPlatformId=layout.get("currentPlatformId"),
            currentLanguageId=layout.get("currentLanguageId"),
            referenceLanguageId=layout.get("referenceLanguageId"),
            project_info_source=layout.get("source"),
            raw=info,
        )
    except Exception as exc:
        return {
            "ok": False,
            "connected": False,
            "error": str(exc),
            "apply_lock_scope": "in-process",
        }


@threaded_tool(
    title="Inspect Wwise object tree",
    description="Use this when you need to inspect a Wwise path and its children before drafting changes.",
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def inspect_object_tree(object_path: str, depth: int = 1, max_nodes: int = 200) -> dict[str, Any]:
    try:
        service = get_waapi()
        node_limit = max(1, min(max_nodes, 2000))
        budget = {"remaining": node_limit, "truncated": False}

        def walk(path: str, remaining: int) -> dict[str, Any]:
            if budget["remaining"] <= 0:
                budget["truncated"] = True
                return {"path": path, "truncated": True}
            budget["remaining"] -= 1
            obj = service.get_object(path) or {"path": path, "missing": True}
            if remaining <= 0 or obj.get("missing"):
                return obj
            children = service.get_children(path)
            child_nodes: list[dict[str, Any]] = []
            for child in children:
                child_path = child.get("path")
                if not child_path:
                    continue
                if budget["remaining"] <= 0:
                    budget["truncated"] = True
                    break
                child_nodes.append(walk(child_path, remaining - 1))
            obj["children"] = child_nodes
            return obj

        with service.apply_lock:
            service.connect()
            tree = walk(object_path, max(0, min(depth, 4)))
            return ok(tree=tree, truncated=budget["truncated"], max_nodes=node_limit)
    except Exception as exc:
        return error(exc)


@threaded_tool(
    title="Query Wwise objects",
    description=(
        'Query Wwise by GUID with from_clause={"id":["{GUID}"]}, by exact object path '
        'with from_clause={"path":["..."]}, or by type using waql=\'$ from type Sound where name = "Click"\'. '
        'Use $ from type SoundBank to list banks. For properties request fields like "@Volume". '
        "Provide waql or a from clause, not both. "
        "from queries are bounded with the official transform range. A raw WAQL string "
        "has no official server-side limit in the same call, so results are sliced to "
        "the limit and marked truncated; that is a return cap, not a proven WAQL cost cap. "
        "Default limit 50, maximum 200."
    ),
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def query_wwise_objects(
    waql: str = "",
    from_clause: dict[str, Any] | None = None,
    transform: list[dict[str, Any]] | None = None,
    limit: int = 50,
    return_fields: list[str] | None = None,
) -> dict[str, Any]:
    from batchweaponiser.wwise.wwise_apply_authorization import WwiseApplyRefused
    from batchweaponiser.wwise.wwise_query import admit_wwise_query, apply_wwise_query

    try:
        service = get_waapi()
        admission = admit_wwise_query(
            {
                "waql": waql,
                "from": from_clause,
                "transform": transform or [],
                "limit": limit,
                "return_fields": return_fields,
            }
        )
        with service.apply_lock:
            return ok(**apply_wwise_query(service, admission))
    except WwiseApplyRefused as exc:
        return exc.to_result(dry_run=True)
    except Exception as exc:
        return error(exc)


@threaded_tool(
    title="List audio templates",
    description="Use this when you need saved BatchWeaponiser audio template names and source paths.",
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def list_audio_templates() -> dict[str, Any]:
    try:
        store = get_template_store()
        return ok(templates=store.list_templates(), warnings=list(store.load_warnings))
    except Exception as exc:
        return error(exc)


@threaded_tool(
    title="Save audio template",
    description="Use this when you need to save a Wwise object path as an audio template, optionally with a 2019-compatible snapshot.",
    annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=True),
    structured_output=True,
)
def save_audio_template(
    name: str,
    source_path: str,
    description: str = "",
    include_snapshot: bool = True,
) -> dict[str, Any]:
    try:
        service = get_waapi()
        with service.apply_lock:
            service.connect()
            applicator = get_template_applicator()
            store = get_template_store()
            snapshot = applicator.create_snapshot(source_path) if include_snapshot else None
            template = store.save(name, source_path, description, snapshot)
        return ok(template=template)
    except Exception as exc:
        return error(exc)


@threaded_tool(
    title="Discover native object fields and edit recipes",
    description="Omit refs for offline capabilities, examples and advanced plan inputs. Supply 1–100 "
                "object paths or IDs for live values and relationships. Optional fields select native names "
                "without @. Observed fields may be read-only. Use draft_native_edits next.",
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def inspect_native_objects(target: Literal["wwise", "fmod"], refs: list[str] | None = None,
                           fields: list[str] | None = None) -> dict[str, Any]:
    try:
        from . import native_edits
        service = None if refs is None else (get_waapi() if target == "wwise" else get_fmod_adapter())
        return ok(**native_edits.inspect(target, refs, fields, service))
    except Exception as exc:
        return error(exc)


@threaded_tool(
    title="Draft native object edits in batches",
    description="Read-only. Supply edits [{refs:[id,...], changes:{field:value,...}}] or "
                "[{create:type,parent:path,name:text}]. Wwise supports native fields, name, parent and "
                "optional references:[field]. FMOD uses Event refs by default. Add event:ownerGUID for "
                "instrument timeline or graph edits. Use inspect_native_objects for examples. Returns one "
                "Wwise plan or independent FMOD plans. Validate each before separate approval and Apply.",
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def draft_native_edits(target: Literal["wwise", "fmod"], request: str,
                       edits: list[dict[str, Any]]) -> dict[str, Any]:
    try:
        from . import native_edits
        service = get_waapi() if target == "wwise" else get_fmod_adapter()
        return ok(**native_edits.draft(target, request, edits, service))
    except Exception as exc:
        return error(exc)


@threaded_tool(
    title="Draft operation plan",
    description=(
        "Draft Wwise changes, including building/generating existing SoundBanks. For a Windows SFX "
        'Bank build, pass operations=[{"type":"generate_soundbanks","soundbanks":["MyBank"],'
        '"platforms":["Windows"],"skip_languages":true,"write_to_disk":true}]. '
        "Use exact existing Bank and platform names. Validate with validate_operation_plan, "
        "then use apply_operation_plan dry-run to review the output scope before authorized execution. "
        "Also accepts explicit edit operations or event/audio routing inputs."
    ),
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def draft_operation_plan(
    request: str,
    operations: list[dict[str, Any]] | None = None,
    event_names: list[str] | None = None,
    default_event_parent: str = "",
    target_map: dict[str, str] | None = None,
    explicit_routes: list[dict[str, Any]] | None = None,
    prefix_routes: list[dict[str, Any]] | None = None,
    audio_files: list[str] | None = None,
    import_location: str = "",
    event_parent: str = "",
    event_name_template: str = "",
) -> dict[str, Any]:
    try:
        if operations:
            plan = make_plan(request, operations)
        elif event_names:
            plan = route_events_plan(
                request,
                event_names,
                default_event_parent,
                target_map=target_map,
                explicit_routes=explicit_routes,
                prefix_routes=prefix_routes,
                create_events=True,
            )
        elif audio_files and import_location:
            plan = draft_operations_from_files(
                request,
                audio_files,
                import_location,
                event_parent=event_parent or None,
                event_name_template=event_name_template or None,
            )
        else:
            plan = make_plan(request, [])
            plan.warnings.append("No operations, event_names, or audio_files were supplied.")
        return plan.to_dict()
    except Exception as exc:
        return failed_plan(exc, request)


@threaded_tool(
    title="Preview property changes",
    description="Use this when the user asks to change Wwise properties such as Volume, Pitch, LPF, HPF, or Weight.",
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def preview_set_properties(request: str, changes: list[dict[str, Any]]) -> dict[str, Any]:
    title = "Wwise property change plan"
    try:
        operations = [
            {
                "type": "set_property",
                "description": f"Set {item.get('property')} on {item.get('target')}",
                "target": item.get("target"),
                "property": item.get("property"),
                "value": item.get("value"),
            }
            for item in changes
        ]
        return make_plan(request, operations, title).to_dict()
    except Exception as exc:
        return failed_plan(exc, request, title)


@threaded_tool(
    title="Preview random weights",
    description="Use this when the user asks to set Random Container child probability or percent weights.",
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def preview_set_random_weights(request: str, weights: list[dict[str, Any]]) -> dict[str, Any]:
    title = "Wwise random weight plan"
    try:
        operations = [
            {
                "type": "set_property",
                "description": f"Set random weight {item.get('weight')} on {item.get('target')}",
                "target": item.get("target"),
                "property": "Weight",
                "value": item.get("weight"),
            }
            for item in weights
        ]
        return make_plan(request, operations, title).to_dict()
    except Exception as exc:
        return failed_plan(exc, request, title)


@threaded_tool(
    title="Preview hierarchy creation",
    description="Use this when the user asks to create Wwise folders or hierarchy objects.",
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def preview_create_hierarchy(request: str, objects: list[dict[str, Any]]) -> dict[str, Any]:
    title = "Wwise hierarchy creation plan"
    try:
        operations = [
            {
                "type": "create_object",
                "description": f"Create {item.get('object_type', 'Folder')}: {item.get('name')}",
                "parent": item.get("parent"),
                "object_type": item.get("object_type", "Folder"),
                "name": item.get("name"),
                "on_name_conflict": item.get("on_name_conflict", "merge"),
                "properties": item.get("properties"),
            }
            for item in objects
        ]
        return make_plan(request, operations, title).to_dict()
    except Exception as exc:
        return failed_plan(exc, request, title)


@threaded_tool(
    title="Preview event creation",
    description="Use this when the user asks to create Wwise events and event actions.",
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def preview_create_events(request: str, events: list[dict[str, Any]]) -> dict[str, Any]:
    title = "Wwise event creation plan"
    try:
        operations = []
        for item in events:
            operation = {
                "type": "create_event",
                "description": f"Create event {item.get('event_name') or item.get('name')}",
                "event_name": item.get("event_name") or item.get("name"),
                "event_parent": item.get("event_parent") or item.get("parent"),
            }
            if "actions" in item:
                operation["actions"] = item["actions"]
                for key in ("target", "action_type", "action_properties", "on_name_conflict", "onNameConflict"):
                    if key in item:
                        operation[key] = item[key]
            else:
                operation.update(
                    target=item.get("target"),
                    action_type=item.get("action_type", "play"),
                    on_name_conflict=item.get("on_name_conflict", "replace"),
                    action_properties=item.get("action_properties"),
                )
            operations.append(operation)
        return make_plan(request, operations, title).to_dict()
    except Exception as exc:
        return failed_plan(exc, request, title)


@threaded_tool(
    title="Preview template application",
    description="Use this when the user asks to apply BatchWeaponiser audio templates to Wwise objects.",
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def preview_apply_template(
    request: str,
    template_name: str,
    targets: list[str],
    prefer_snapshot: bool = False,
) -> dict[str, Any]:
    title = "Wwise template application plan"
    try:
        operations = [
            {
                "type": "apply_template",
                "description": f"Apply template {template_name} to {target}",
                "target": target,
                "template_name": template_name,
                "prefer_snapshot": prefer_snapshot,
            }
            for target in targets
        ]
        return make_plan(request, operations, title).to_dict()
    except Exception as exc:
        return failed_plan(exc, request, title)


@threaded_tool(
    title="Preview SoundBank changes",
    description=("Preview creating a Wwise SoundBank and adding objects to it. "
                 "For building or generating an existing Bank, use draft_operation_plan "
                 "with the generate_soundbanks operation."),
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def preview_soundbank_changes(
    request: str,
    bank_name: str,
    object_refs: list[str],
    bank_parent: str = "\\SoundBanks\\Default Work Unit",
) -> dict[str, Any]:
    title = "Wwise SoundBank plan"
    try:
        bank_path = f"{bank_parent.rstrip(chr(92))}\\{bank_name}"
        operations: list[dict[str, Any]] = [
            {
                "type": "create_soundbank",
                "description": f"Create SoundBank {bank_name}",
                "bank_name": bank_name,
                "bank_parent": bank_parent,
            },
            {
                "type": "add_to_soundbank",
                "description": f"Add {len(object_refs)} objects to {bank_name}",
                "soundbank": bank_path,
                "object_refs": object_refs,
            },
        ]
        return make_plan(request, operations, title).to_dict()
    except Exception as exc:
        return failed_plan(exc, request, title)


@threaded_tool(
    title="Preview Originals sync",
    description="Use this when the user asks to mirror a local folder into the Wwise Originals folder.",
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def preview_sync_originals(request: str, source_folder: str, sound_type: str = "SFX") -> dict[str, Any]:
    title = "Wwise Originals sync plan"
    try:
        return make_plan(
            request,
            [
                {
                    "type": "sync_originals",
                    "description": f"Sync {source_folder} to Originals/{sound_type}",
                    "source_folder": source_folder,
                    "sound_type": sound_type,
                }
            ],
            title,
        ).to_dict()
    except Exception as exc:
        return failed_plan(exc, request, title)


@threaded_tool(
    title="Validate operation plan",
    description="Use this after drafting a plan to check required fields and Wwise paths before rendering or applying.",
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def validate_operation_plan(plan: dict[str, Any], check_wwise: bool = True) -> dict[str, Any]:
    try:
        target = normalize_plan(plan).target
        if check_wwise and target == "wwise":
            service = get_waapi()
            with service.apply_lock:
                return get_executor().validate(plan, check_wwise)
        return get_executor().validate(plan, check_wwise)
    except Exception as exc:
        return failed_apply_result(exc, plan)


@threaded_tool(
    title="Draft FMOD operation plan",
    description=(
        "Use this to turn explicit private FMOD operations into a pure preview. "
        "Use one add_parameter_event_instrument with event, track, parameter (existing page), "
        "target_event, integer parameter_value and expected_event_graph_sha256. For set_command_enabled, "
        "supply event, command, target_parameter, expected_target_value, expected_probability, "
        "expected_enabled_flag, enabled and expected_event_graph_sha256. To restore, include "
        "restore_probability and restore_enabled_flag. Use lowercase GUIDs. Live validation shows required_scope. "
        "Edit a direct Timeline SingleSound start or length in seconds using scoped set_property. "
        "For an existing Event, pass one edit_event with event GUID and changes (name, note, "
        "volume/pitch on master, folder/output GUID, banks as the complete desired GUID list). "
        "With instrument GUID use volume, pitch, start, length, looping, isCutoff or triggerProbability "
        "and triggerProbabilityEnabled. To delete the whole Event pass delete_event and event GUID. "
        "Review the current path, before/after and inbound references with live validation. "
        "Isolated nest_stage_pairs takes event and stage_parameter GUIDs. KeyOff resets "
        "that local stage to 0. Optional phase_parameter selects legacy two-parameter mode. "
        "It replaces one charge/hit pair per track with a nested, one-instance stage "
        "and a nested timed hit. Validate live, then independently authorize the exact "
        "event and ordered replace_sounds GUID list via authorization_scope. "
        "Optional template_definition/template_bindings expand a data-only recipe; "
        "or use template_name with expected_template_sha256 to pin a stored revision. "
        "pass operations=[] in that mode. Recipes never include permissions or tokens. "
        "Optional template_bindings_batch instead of template_bindings expands the same inline or "
        "hash-pinned stored recipe into 1..100 independent review plans. The outer batch is not executable; "
        "each child needs fresh live validation, its own scope and one-use Apply token. "
        "Do not automatically apply the list or reuse tokens/graph evidence across items. "
        "Standalone add_instrument_adsr targets one independently reviewed exact existing "
          "owned instrument: supply event, instrument, expected_event_graph_sha256, expected_is_cutoff=true "
          "and explicit expected_instrument_entity for MultiSound or EventSound (absent means SingleSound). "
          "Sheet SingleSound/EventSound and exact leaf SingleSound/EventSound through a reciprocal MultiSound-only "
          "ancestry to Timeline/ParameterProxy are supported, plus sheet-level MultiSound with direct typed "
          "audio/Event children. EventSound requires one exact live distinct Event target; exposed Cut/volume is required. "
          "Members, weights, modes and referenced Events are preserved, not owned or edited. Supply "
        "all eight attack_ms/hold_ms/decay_ms/release_ms/initial_db/peak_db/sustain_db/final_db values. "
        "Supported bounds are 0..60000 ms and -80..10 dB. Requires independent exact-parent ADSRModulator "
        "creation and instrument isCutoff grants plus empty deletion scope. No existing modulation "
        "replacement, selector-contract bypass or native playback qualification. Independent pure standalone AHDSR batches "
        "may target the same Event or distinct independent Events: each distinct instrument needs its own exact field/creation "
        "grants and complete original graph; actual created-GUID prefix receipts and peer graphs are rechecked. Ancestor/shared "
        "mutable targets, coupled cross-Event targets and mixed operation families are refused; ancestor fields are preserved. "
        "New-only container primitives are create_timeline_track, add_timeline_multi_instrument, "
        "add_timeline_programmer_sound and "
        "add_timeline_event_instrument (new owner/track/target Events, forward-only references, no Mixer rerouting; "
        "new-only scoped authoring through token-gated Apply, without runtime playback qualification), plus "
        "add_playlist_single_sound. add_timeline_programmer_sound uses official GroupTrack.addSound"
        "(timeline, ProgrammerSound, start, length) only; it does not accept placeholder, key, name "
        "or SoundScatterer fields. add_event_plugin_effect uses official workspace.createPlugin"
        "(plugin_identifier) and places a plug-in effect by setting owner to the new Event's "
        "masterTrack.mixerGroup.effectChain; it does not call addEffect, create a plug-in instrument, "
        "or write plugin parameters. add_event_builtin_effect uses official MixerBusEffectChain.addEffect"
        "(effect_type) on the new Event's masterTrack.mixerGroup.effectChain with the closed 2.03.14 "
        "builtin type-string allowlist only; it adds the official returned effect at the end of the chain, "
        "does not accept plugin identifiers, EffectPreset or shared MixerEffect objects, and does not write "
        "effect parameters or invent insertion order. create_return_track uses official Event.addReturnTrack(name) "
        "on this plan's new Event and requires the observed ReturnTrack.mixerReturn EventMixerReturn whose name "
        "matches the official argument; it does not invent project MixerReturn, MixerSend or Wwise Aux. "
        "create_marker_track, add_named_marker, add_loop_region, add_sustain_point, "
        "add_transition_marker and add_transition_region use official Event.addMarkerTrack() and "
        "MarkerTrack.addNamedMarker/addRegion/addSustainPoint/addTransitionMarker/addTransitionRegion "
        "on a new Event or an existing Event GUID listed in existing_objects and create_under "
        "with MarkerTrack permission. Tracks, markers and destinations must be new in this plan. "
        "Existing Event conditions require a new transition and an authorized parameter:/ preset. "
        "Positions must be finite and at least 0, lengths positive, "
        "loopMode the official project.regionLoopMode enum, and transition destinations a this-plan "
        "NamedMarker or LoopRegion. They do not invent automation point ranges or Wwise Switch containers. "
        "add_automation_track, add_automator and add_automation_curve use official "
        "AudioTrack.addAutomationTrack, AutomatableObject.addAutomator and "
        "Automator.addAutomationCurve on this plan's new Event only, with the official "
        "example property subset volume/pitch/gain on mixer_group, this-plan Sound or "
        "this-plan GainEffect, and a same-Event Timeline curve axis. "
        "AutomationCurve.addAutomationPoint, fade objects, invented automatable "
        "properties and GameParameter axes are not accepted. Public Apply admits "
        "only the live-proved this-plan Event master mixer_group volume "
        "AutomationTrack/Automator and this-plan Timeline AutomationCurve surfaces, "
        "after official project.deleteObject entity recovery; an empty curve or "
        "parent Event cascade is not a recovery proof. Unproved official-example "
        "surfaces stay refused before any write. "
        "add_modulator uses official AutomatableObject.addModulator(modulator_type, "
        "property_name) on this plan's new Event Sound only, with official types "
        "RandomizerModulator, SidechainModulator or AutopitchModulator and the official "
        "example properties volume or pitch. LFOModulator is not in the official "
        "allowlist and is refused. ADSR stays on add_instrument_adsr; UI modulator "
        "labels and ranges are not official factory arguments and are not accepted. "
        "Public Apply admits only live-proved this-plan MultiSound, SingleSound, "
        "ProgrammerSound and EventMixerMaster type-property surfaces after official "
        "project.deleteObject entity recovery; same-property reuse of an existing "
        "modulator is refused; unproved owners or pairs stay refused before any write. "
        "bind_sidechain_input uses official ManagedRelationship.add on this-plan "
        "SidechainModulator.relationships.sidechains to a this-plan model.Sidechain "
        "effect; existing project Sidechain effects are never bind or delete targets. "
        "add_parameter_condition uses official Triggerable.addParameterCondition("
        "parameter, min, max) on new Events or new transitions of explicitly scoped existing Events, with official example "
        "owners LoopRegion, TransitionMarker, TransitionRegion, SingleSound, or a "
        "parameter-sheet SingleSound, and an official project ParameterPreset path "
        "(parameter:/). Event.addGameParameter / ParameterProxy attachment is a "
        "different official API and is not the condition parameter; another Event's "
        "local GameParameter is not a legal substitute. "
        "min and max specify the condition range; omitted max means max is set to min. "
        "Labeled conditions take one non-empty label and omit max. Public Apply admits "
        "live-proved this-plan LoopRegion, TransitionMarker, TransitionRegion, "
        "SingleSound, MultiSound, and labeled parameter-sheet SingleSound surfaces, "
        "with official ParameterPreset lookup, after official project.deleteObject "
        "entity recovery. SingleSound uses the existing public factory and an authorized "
        "or clearly labeled synthetic test AudioFile. Optional inverted is official "
        "ParameterCondition.properties.isInverted.setValue after the factory, with "
        "readback. Timeline parameters, event-state conditions, UI trigger-behavior "
        "fields, numeric add_parameter_single_instrument conditions, and Event-local "
        "GameParameter creation stay refused. This is not a GameParameter.minimum/maximum "
        "property write. "
        "add_project_tag uses official workspace.addTag(name) "
        "to create one new project-level Tag under the bound workspace, with a reviewed Tag-namespace CAS; "
        "it refuses a name that already exists rather than adopting the official get-or-create return, and "
        "it does not attach the tag to Events, Snapshots or scenes. They require independent exact-parent/type/audio scope and prior "
        "creation op references all the way to a new Event. No existing sound reparenting, random-mode "
        "selection or weight editing is implemented by these primitives; do not present defaults as those designs. "
        "initialize_playlist_weights separately initializes every new playlist entry's explicit percentage "
        "using PlayPercentage creation permission under that new MultiSound. Supply the complete entries "
        "list of sound creation refs and percentages summing exactly to 100. It preserves playback modes, "
        "does not edit existing weights, and does not yet establish a random/shuffle playback contract. "
        "set_playlist_weights edits a complete existing percentage vector: exact Event/container/sound/weight GUIDs, "
        "expected_current for every entry, total 100 and expected_event_graph_sha256. Each weight needs an independent percentage field grant; "
        "members and modes are preserved. Existing weight plans cannot mix other write families. "
        "Entries may be existing SingleSound or EventSound; EventSound must retain one exact distinct live Event target, "
        "never Snapshot/self/conflicting audio. Target identity and reciprocal weight evidence are bound; "
        "this edits stored percentages only, not references, effective probabilities or transitive dependency safety. "
        "add_command_sound creates one CommandSound on an existing Event that carries a "
        "CommandSound-anchored action track (the UI-authored shape). Supply event (guid or event: path "
        "of an existing Event with at least one existing CommandSound), command_type (only the "
        "evidence-backed 0=Start or 1=Stop) and a safe name. It rides the dedicated token-gated apply "
        "with independent create_under scope binding the command Event; script-created Events have no "
        "reachable ActionSheet, so they are rejected. Optionally supply command_target (guid or an "
        "event:/snapshot:/parameter: path of an existing CommandTarget, never an operation ref) and "
        "target_value (a finite native Double written literally, with no enum or argument decoding; "
        "absent means the factory default 0). Naming a target is an independent permission: it also "
        "edits the target's inverse commandSounds, and a command always affects every instance of that "
        "target, so authorization_scope.command_targets must list the ref with "
        "instance_impact=all_target_event_instances. A single-instance Start/Stop is refused, not "
        "reinterpreted. The operation records factory/mount/reference evidence "
        "only: no runtime Start/Stop behavior qualification, no Save/Build. "
        "verify check=event_action checks exactly one owned Start/Stop CommandSound on an Event: "
        "supply ref (Event), expected={action: start or stop, target, target_value}. "
        "The enum evidence is limited to Studio 2.03.14; other versions and Pause/Resume/Break are refused. "
        "This verifies authoring configuration, not trigger design or playback. Start creates an independent "
        "instance; Stop affects all target instances. It grants no write permission. "
        "verify check=command_configuration checks an owned CommandSound's exact target, native command_type "
        "integer and target_value in one stable Event graph; it does not interpret Start/Stop enums, "
        "qualify playback, inspect inverse consumers or permit command writes. "
        "verify check=playlist_configuration independently checks a complete ordered typed playlist: "
        "supply ref (MultiSound), event (owner), expected={playlist_mode,playback_mode,entries}. "
        "Each entry is exactly {sound,audio_file,percentage} for SingleSound/AudioFile or "
        "{sound,event_ref,percentage} for EventSound/Event; keys are exclusive and target inverses are checked. "
        "Modes are exact native integers, not inferred enum meanings; percentage=null requires no weight object. "
        "Every entry is required in order; references can name prior creations. Stable full reads verify "
        "configuration only, not random/no-repeat behavior, Event dependency safety, audibility or built Banks. "
        "Read-only verify also accepts object_properties with an exact expected scalar map, and descendant_counts "
        "with expected Event-owned normalized graph counts for Timeline/ParameterProxy/GroupTrack/SingleSound/MultiSound/ADSRModulator/CommandSound/EventSound/SoundScatterer. "
        "Counts include nested owned instruments, deduplicate track/sheet placements and exclude referenced target contents; they do not verify playback behavior. "
        "Counts require a complete stable graph (optional max_nodes 1..10000, default 2000), exclude shared references, "
        "and do not prove playback semantics. Folder roots instead accept expected Event/EventFolder counts "
        "from the complete stable Event namespace (max_nodes 1..5000); these include nested Events, exclude "
        "the root, reject mixed instrument counts, and do not cover arbitrary authoring classes. "
        "object_reference checks one exact cataloged reference (audioFile/output/event/preset): supply ref, "
        "owner event, reference and expected destination GUID/path, with optional max_nodes. It uses complete "
        "stable Event graphs and exact GUID identity, not display-name or sampled membership matching; "
        "a preset expectation names the actual stored definition, not an inferred parameter alias. "
        "soundbank_inclusion takes ref (Bank) and object_ref (Event), proving direct authoring assignment "
        "from a complete stable graph; it rejects Wwise filters and does not prove built Bank contents. "
        "create_event accepts only name, parent_folder and optional boolean with_spatializer, "
        "plus derived safety fields. It creates structure, not a Wwise action: action_type, target, "
        "action_properties and replacement options are unsupported and rejected rather than ignored. "
        "Play/Stop/Pause/Resume/Break semantics are not inferred from event names. "
        "New scalar edits should use scoped set_property with exact ref/event, property, value, "
        "expected_current and expected_event_graph_sha256; Apply requires an independent field/owner scope. "
        "The scoped catalog covers Event.note/maxVoices(1 only), SingleSound/MultiSound/EventSound.isCutoff, SingleSound/MultiSound/EventSound volume and pitch, "
        "and ADSRModulator.attackTime/releaseTime/holdTime/decayTime in milliseconds plus "
        "initialValue/peakValue/sustainValue/finalValue. "
        "However, maxVoices is not native-qualified as an Event instance limiter; never infer Mixer authority "
        "or silently map Event grants to a physical Mixer field. Keep this native promotion gate explicit. "
        "SingleSound/MultiSound triggerProbabilityEnabled (boolean) and triggerProbability (0..100 percentage points). "
        "Sheet-level SingleSound/MultiSound looping is a boolean instrument/playlist toggle; it preserves playCount, isAsync and playback modes, never promises infinite playback. "
        "Probability fields require the same sheet placement; copying chance never toggles enabled implicitly. "
        "Chance is a base trigger probability, not playlist weight or a guarantee of effective playback. "
        "SingleSound/MultiSound/EventSound volume is base dB and pitch is base semitones, "
        "not Engine linear multipliers or effective playback values. Base edits require unique reciprocal "
        "GroupTrack and Timeline/ParameterProxy placement. SingleSound/EventSound base volume/pitch also support exact leaves "
        "through reciprocal MultiSound-only ancestry to a sheet, with observed order/weight identities and full graph CAS; "
        "ancestor modes, weights and fields are preserved. Scatterer ancestry and ActionSheet/shared placement are not qualified. "
        "EventSound base edits require one distinct live Event target and preserve its reference/target; "
        "EventSound Cut uses the same exact placement/target/weight guards and requires an exposed boolean isCutoff; "
        "MultiSound Cut additionally requires one exact sheet placement and direct typed SingleSound/EventSound members, "
        "complete reciprocal weight census and a full-design before/after restore journal. For MultiSound Cut, nested/action/shared structures "
        "and legacy generic MultiSound Cut are refused, not migrated. No referenced Event ownership or mode changes. "
        "These edits do not enable loop/probability/cap fields, Snapshot targets or runtime/dependency qualification. "
        "All unselected fields, automation, modulation, audio and trigger structure must remain unchanged; "
        "ADSR timing requires a readable exact named modulation property; dB levels require volume modulation. "
        "Its original reciprocal target/property/owned ancestry are journal-bound; changed design refuses restoration. "
        "Typed audioFile replacement requires a reciprocal sheet or nested MultiSound/Scatterer ownership chain; "
        "a referenced leaf is not an owned target. Reference writes compare the full reviewed graph at the bridge, "
        "and recovery refuses migrated instruments or a changed MixerInput. "
        "do not fall back to legacy scalar writes for unsupported fields or missing graph evidence. "
        "Optional source_sync={source_root,asset_subdir,max_entries?,max_bytes?,inspect_consumers?,inspect_event_dependencies?,inspect_reference_graph?,inspect_audio_tables?,inspect_audio_files?,consumer_authorization_scope?} with operations=[] "
        "instead performs read-only source/Assets SHA-256 diff analysis against the live clean project. "
        "It returns create/replace/identical/conflict evidence, not an executable sync plan or token. "
        "inspect_consumers=true adds fixed AudioFile/SingleSound inverse census and Event search contexts, "
        "with optional independent exact consumer grants; it does not prove external usage or enable writes. "
        "inspect_event_dependencies=true additionally binds EventSound/CommandSound references, their "
        "transitive Event reachability and potential Bank membership impact with schema-2 grants, not build prediction. "
        "inspect_audio_tables=true reads AudioTable sources/Bank assignments and reports conservative lexical "
        "directory overlaps; it does not expand environment variables or certify aliases/recursion/locales/external paths. "
        "inspect_audio_files=true adds streamed, hash-bound RIFF PCM/float frame/rate/channel facts for "
        "manifested WAV/AMB in both trees; unknown containers/codecs fail without a facts hash. "
        "These are header/layout observations, not sample decoding, channel interpretation or Studio import qualification. "
        "Optional source_sync_authorization_scope checks independent exact file/directory grants "
        "against a fresh live scan; never derive grants from differences without user authorization. "
        "It performs no Studio or filesystem writes and cannot enable Apply. "
        "Optional template_event_routes={event_names,name_parameter,parent_parameter,event_bindings,"
        "common_bindings?,default_parent?,explicit_routes?,prefix_routes?} routes an inline or saved "
        "recipe into independent child plans instead of manual bindings. "
        "A recipe may pin event_routing={name_parameter,parent_parameter,"
        "default_parent?,explicit_routes?,prefix_routes?}; then template_event_routes accepts only "
        "event_names,event_bindings,common_bindings? and cannot override the saved rules. "
        "Manual single/batch bindings must also match pinned destinations. explicit_routes use "
        "{events,parent}; prefix_routes use {prefix,parent,group_index?}, splitting the exact suffix "
        "on underscores only when group_index is explicit. Explicit rules precede prefixes and "
        "default_parent; ambiguity fails. Names and event:/ parents are exact, case-sensitive; "
        "one create_event in the recipe must use the declared name/ref parameters. "
        "No automatic folders, Stop/Play inference, existing-event moves, or batch Apply."
    ),
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def draft_fmod_operation_plan(
    request: str,
    operations: list[dict[str, Any]],
    template_definition: dict[str, Any] | None = None,
    template_bindings: dict[str, Any] | None = None,
    template_name: str | None = None,
    expected_template_sha256: str | None = None,
    source_sync: dict[str, Any] | None = None,
    source_sync_authorization_scope: dict[str, Any] | None = None,
    template_bindings_batch: list[dict[str, Any]] | None = None,
    template_event_routes: dict[str, Any] | None = None,
) -> dict[str, Any]:
    try:
        from . import fmod_event_changes
        if fmod_event_changes.accepts(operations):
            if any(x is not None for x in (template_definition, template_bindings, template_name,
                    expected_template_sha256, source_sync, source_sync_authorization_scope,
                    template_bindings_batch, template_event_routes)):
                raise ValueError("Use one raw Event change without templates or source sync")
            return fmod_event_changes.draft(request, operations)
        from .fmod_stage_pairs import draft_pairs, has_pairs
        from .fmod_existing_edits import has_edits, draft_edit
        if has_edits(operations) or has_pairs(operations):
            if any(x is not None for x in (template_definition, template_bindings, template_name,
                    expected_template_sha256, source_sync, source_sync_authorization_scope,
                    template_bindings_batch, template_event_routes)):
                raise ValueError("nest_stage_pairs requires one isolated raw operation")
            if has_edits(operations):
                return draft_edit(request, operations)
            return draft_pairs(request, operations)
        if source_sync is not None:
            if operations or any(value is not None for value in (template_definition, template_bindings, template_name, expected_template_sha256, template_bindings_batch, template_event_routes)):
                raise ValueError("source_sync analysis cannot be mixed with raw operations or templates")
            from batchweaponiser.fmod.fmod_source_sync import preview_source_sync
            preview = preview_source_sync(get_fmod_adapter(), source_sync, source_sync_authorization_scope)
            data = make_fmod_plan(request, []).to_dict()
            data["source_sync_preview"] = preview
            data["apply_supported"] = False
            return data
        if source_sync_authorization_scope is not None:
            raise ValueError("source_sync_authorization_scope requires isolated source_sync analysis")
        if template_bindings_batch is not None and template_bindings is not None:
            raise ValueError("template_bindings and template_bindings_batch are mutually exclusive")
        if template_event_routes is not None and any(value is not None for value in (template_bindings, template_bindings_batch)):
            raise ValueError("template_event_routes cannot be mixed with manual template bindings")
        receipt = None
        routing_receipt = None
        if template_name is not None:
            if template_definition is not None or operations:
                raise ValueError("Stored template cannot be mixed with an inline recipe or raw operations")
            from batchweaponiser.fmod.fmod_template_store import FmodTemplateStore
            template_definition = FmodTemplateStore().get(template_name, expected_template_sha256)["definition"]
        elif expected_template_sha256 is not None:
            raise ValueError("expected_template_sha256 requires template_name")
        if template_definition is not None:
            if operations:
                raise ValueError("Template expansion cannot be mixed with raw operations")
            if template_event_routes is not None:
                from batchweaponiser.fmod.fmod_event_routing import route_template_bindings
                routed = route_template_bindings(template_definition, template_event_routes)
                template_bindings_batch = routed["bindings_batch"]
                routing_receipt = routed["routing_receipt"]
            if template_bindings_batch is not None:
                from batchweaponiser.fmod.fmod_templates import expand_fmod_template_batch
                batch = expand_fmod_template_batch(template_definition, template_bindings_batch)
                children = []
                for instance in batch.pop("instances"):
                    child = make_fmod_plan(request, instance["operations"])
                    from batchweaponiser.fmod.fmod_parameter_selector import validate_selector_semantics
                    try:
                        validate_selector_semantics(child)
                    except ValueError as exc:
                        raise ValueError(f"template batch item {instance['index']}: {exc}") from exc
                    child_data = child.to_dict()
                    child_data["fmod_preview"] = preview_summary(child)
                    child_data["template_receipt"] = instance["template_receipt"]
                    children.append({"index": instance["index"], "plan": child_data})
                data = make_fmod_plan(request, []).to_dict()
                data["template_batch_preview"] = {**batch, "items": children}
                if routing_receipt is not None:
                    data["template_batch_preview"]["routing_receipt"] = routing_receipt
                data["apply_supported"] = False
                data["warnings"].append("Template batch is review-only; validate and authorize each child independently. Shared targets require fresh before-state evidence.")
                return data
            from batchweaponiser.fmod.fmod_templates import expand_fmod_template
            expanded = expand_fmod_template(template_definition, template_bindings)
            operations = expanded["operations"]
            receipt = expanded["template_receipt"]
        elif template_bindings is not None or template_bindings_batch is not None or template_event_routes is not None:
            raise ValueError("template_bindings requires template_definition")
        plan = make_fmod_plan(request, operations)
        # Command behavior can affect all target instances, not only the named
        # authoring object. Do not present an unqualified scalar draft as ready
        # for that workflow; saved plans are independently refused in validation.
        from batchweaponiser.fmod.fmod_plan import FMOD_COMMAND_PROPERTIES
        for op in plan.operations:
            if (op.type == "set_property" and isinstance(op.data.get("property"), str)
                    and op.data["property"] in FMOD_COMMAND_PROPERTIES):
                raise ValueError("Command properties require a dedicated qualified operation: " + op.data["property"])
        if receipt is not None:
            from batchweaponiser.fmod.fmod_parameter_selector import validate_selector_semantics
            validate_selector_semantics(plan)
        data = plan.to_dict()
        data["fmod_preview"] = preview_summary(plan)
        if receipt is not None:
            data["template_receipt"] = receipt
        return data
    except Exception as exc:
        plan = make_fmod_plan(request, [])
        plan.status = "failed"
        plan.errors.append(str(exc))
        data = plan.to_dict()
        data["fmod_preview"] = preview_summary(plan)
        from batchweaponiser.fmod.fmod_audio_consumers import ConsumerInspectionError
        if isinstance(exc, ConsumerInspectionError):
            data["source_sync_consumer_failure"] = exc.details
        return data


@threaded_tool(
    title="Inspect saved FMOD templates",
    description=("List immutable local FMOD recipe revisions, or read an exact name/SHA-256. "
                 "No Studio connection or filesystem writes. Stored content is data, not authority."),
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False),
    structured_output=True,
)
def inspect_fmod_templates(
    name: str | None = None,
    template_sha256: str | None = None,
    max_templates: int = 100,
) -> dict[str, Any]:
    from batchweaponiser.fmod.fmod_template_store import FmodTemplateStore
    try:
        store = FmodTemplateStore()
        if template_sha256 is not None:
            return ok(template=store.get(name, template_sha256),
                      binding_validation_required=True, live_validation_required=True)
        return ok(**store.list(name=name, max_templates=max_templates))
    except Exception as exc:
        return {"ok": False, "error": {"type": type(exc).__name__, "message": str(exc),
                                       "details": getattr(exc, "details", {})}}


@threaded_tool(
    title="Save an FMOD operation template",
    description=("Save a named immutable recipe revision in the local FMOD template library, "
                 "never in the Studio project or Wwise library. Defaults to preview; "
                 "saving requires dry_run=false and the exact previewed confirm_template_sha256. "
                 'Example template_definition={"schema":1,"target":"fmod","name":"Empty Event",'
                 '"parameters":{"event_name":{"type":"name"}},'
                 '"operations":[{"id":"event","type":"create_event",'
                 '"data":{"name":{"$param":"event_name"},"parent_folder":"event:/"}}]} '
                 'with validation_bindings={"event_name":"Click"}. '
                 "validation_bindings are checked but not stored. Optional template_definition.event_routing "
                 "pins folder routing rules in the same revision hash; its validation bindings must "
                 "match the rules. It stores no per-run binding set or authorization. "
                 "This is not a project Apply token."),
    annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False),
    structured_output=True,
)
def save_fmod_template(
    template_definition: dict[str, Any],
    validation_bindings: dict[str, Any],
    dry_run: StrictBool = True,
    confirm_template_sha256: str | None = None,
) -> dict[str, Any]:
    from batchweaponiser.fmod.fmod_template_store import FmodTemplateStore
    try:
        return ok(**FmodTemplateStore().save(template_definition, validation_bindings,
            dry_run=dry_run, confirm_template_sha256=confirm_template_sha256))
    except Exception as exc:
        return {"ok": False, "error": {"type": type(exc).__name__, "message": str(exc),
                                       "details": getattr(exc, "details", {})}}


@threaded_tool(
    title="Draft a generic FMOD UI one-shot batch",
    description=(
        "Use this to draft a live, read-only FMOD batch from absolute WAV files. "
        "It creates only explicitly named Event/Instrument/Bank/routing structure, "
        "accepts one reviewed, pre-existing FMOD AssetFolder per WAV or safely derives "
        "that destination below one explicit source_asset_root. Use event:/ for the root, "
        "bank:/Master for the existing Master Bank and bus:/ for the root bus. It marks owned events "
        "for exact idempotency, and refuses same-name unowned objects."
    ),
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def draft_ui_oneshot_batch(
    audio_files: list[str],
    feature_names: list[str],
    target_event_folder: str,
    bank: str,
    bus: str,
    asset_subdirs: list[str] | None = None,
    source_asset_root: str | None = None,
    naming_template: str = "ui_{feature}",
    event_properties: dict[str, Any] | None = None,
    request: str = "Import a generic FMOD UI one-shot batch",
) -> dict[str, Any]:
    from batchweaponiser.fmod.fmod_ui_batch import draft_ui_oneshot_batch_plan

    try:
        return draft_ui_oneshot_batch_plan(
            get_fmod_adapter(),
            audio_files=audio_files,
            feature_names=feature_names,
            target_event_folder=target_event_folder,
            bank=bank,
            bus=bus,
            asset_subdirs=asset_subdirs,
            source_asset_root=source_asset_root,
            naming_template=naming_template,
            event_properties=event_properties,
            request=request,
        )
    except Exception as exc:
        plan = make_fmod_plan(request, [])
        plan.status = "failed"
        plan.errors.append(str(exc))
        data = plan.to_dict()
        data["fmod_preview"] = preview_summary(plan)
        data["ui_oneshot_preview"] = {
            "items": [],
            "planned": 0,
            "skipped": 0,
            "enabled_operations": 0,
            "ownership_policy": "exact_marker_or_conflict",
        }
        return data


@threaded_tool(
    title="Draft grouped FMOD UI one-shot batches",
    description=(
        "Use this to draft several explicitly classified UI one-shot groups as one "
        "live, read-only FMOD plan. Each group has id, audio_files, feature_names, "
        "asset_subdirs, target_event_folder, bank and bus. Use an empty string in asset_subdirs "
        "for a WAV at the Assets root and event:/ to place events in the event root. "
        "Groups at the event root must still use distinct event and asset paths. "
        "the helper creates only explicitly named EventFolders, Events and Banks, "
        "and rejects cross-group path conflicts."
    ),
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def draft_grouped_ui_oneshot_batch(
    groups: list[dict[str, Any]],
    request: str = "Import grouped FMOD UI one-shot batches",
) -> dict[str, Any]:
    from batchweaponiser.fmod.fmod_ui_batch import draft_grouped_ui_oneshot_batch_plan

    try:
        return draft_grouped_ui_oneshot_batch_plan(
            get_fmod_adapter(), groups=groups, request=request
        )
    except Exception as exc:
        plan = make_fmod_plan(request, [])
        plan.status = "failed"
        plan.errors.append(str(exc))
        data = plan.to_dict()
        data["fmod_preview"] = preview_summary(plan)
        data["ui_oneshot_preview"] = {
            "groups": [],
            "items": [],
            "planned": 0,
            "skipped": 0,
            "enabled_operations": 0,
            "ownership_policy": "exact_marker_or_conflict",
        }
        return data


@threaded_tool(
    title="Draft an FMOD parameter selector",
    description=(
        "Use this for discrete or labeled parameter-driven playback. It creates "
        "sounds on a ParameterProxy page, never on the Timeline, and returns an "
        'authorization_scope to carry with the plan through validation and Apply preview. '
        'For a hard switch use transition="cut", parameter_ref="parameter:/MyParameter", '
        'and mappings=[{"value":0,"audio_ref":"asset:/Click.wav"}]. Use label in place of value for a labeled slot. '
        "AHDSR binds all eight envelope values, including "
        "hold_ms/decay_ms (default 0 ms); attack/release default 500 ms. "
        "It refuses destructive migration. event_instance_limit must currently be omitted: "
        "physical EventMixerMaster composition is not qualified; Event.maxVoices is not evidence."
    ),
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def draft_fmod_parameter_selector(
    event_path: str,
    parameter_ref: str,
    mappings: list[dict[str, Any]],
    transition: str = "cut",
    event_instance_limit: int | None = None,
    bank: str | None = None,
    bus: str | None = None,
    track_name: str = "MCP Parameter Selector",
    attack_ms: float = 500.0,
    release_ms: float = 500.0,
    initial_db: float = -80.0,
    peak_db: float = 0.0,
    sustain_db: float = 0.0,
    final_db: float = -80.0,
    request: str = "Create an FMOD discrete parameter selector",
    hold_ms: float = 0.0,
    decay_ms: float = 0.0,
) -> dict[str, Any]:
    from batchweaponiser.fmod.fmod_parameter_selector import draft_parameter_selector_plan

    try:
        return draft_parameter_selector_plan(
            get_fmod_adapter(), event_path=event_path, parameter_ref=parameter_ref,
            mappings=mappings, transition=transition,
            event_instance_limit=event_instance_limit, bank=bank, bus=bus,
            track_name=track_name, attack_ms=attack_ms, release_ms=release_ms,
            initial_db=initial_db, peak_db=peak_db, sustain_db=sustain_db,
            final_db=final_db, request=request,
            hold_ms=hold_ms, decay_ms=decay_ms,
        )
    except Exception as exc:
        plan = make_fmod_plan(request, [])
        plan.status = "failed"
        plan.errors.append(str(exc))
        data = plan.to_dict()
        data["fmod_preview"] = preview_summary(plan)
        data["authorization_scope"] = None
        return data


@threaded_tool(
    title="Validate FMOD operation plan",
    description=(
        "For nest_stage_pairs, live validation lists sounds to replace. "
        "Authorization is exactly {event, replace_sounds} and is required at Apply. "
        "Use this after drafting an FMOD plan. Offline checks are always run; "
        "check_fmod optionally resolves live objects and reads clean/bridge state. "
        "This tool never opens a plan session or writes to Studio."
        " Isolated EventSound retarget plans use authorization_scope with the dedicated "
        "schema-1 source/owner/target/affected grants and exact Metadata validation; "
        "validation never issues a token; execution requires a separate acknowledged Apply preview."
    ),
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def validate_fmod_operation_plan(
    plan: dict[str, Any],
    check_fmod: bool = True,
    authorization_scope: dict[str, Any] | None = None,
    path_authorization_scope: dict[str, Any] | None = None,
) -> dict[str, Any]:
    try:
        from .fmod_existing_edits import is_edit, validate_edit
        if is_edit(plan):
            if path_authorization_scope is not None:
                raise ValueError("Existing Event edits do not accept path permissions")
            return validate_edit(plan, get_fmod_adapter() if check_fmod else None, authorization_scope)
        from . import fmod_event_changes
        if fmod_event_changes.matches(plan):
            if path_authorization_scope is not None:
                raise ValueError("Use only the Event change scope")
            return fmod_event_changes.validate(plan, get_fmod_adapter() if check_fmod else None,
                                               authorization_scope)
        from .fmod_stage_pairs import is_pairs_plan, validate_pairs
        if is_pairs_plan(plan):
            if path_authorization_scope is not None:
                raise ValueError("Stage conversion does not accept path permissions")
            return validate_pairs(plan, get_fmod_adapter() if check_fmod else None, authorization_scope)
        from batchweaponiser.fmod.fmod_parameter_selector import (
            validate_authorization_scope, validate_selector_semantics, validate_selector_live,
        )

        supplied = normalize_plan(plan)
        if supplied.target != "fmod":
            raise ValueError("validate_fmod_operation_plan requires target='fmod'.")
        from batchweaponiser.fmod.fmod_instance_limit_plan import has_instance_limit,bind_instance_limit_plan,has_legacy_instance_scalar
        if has_legacy_instance_scalar(supplied):
            raise ValueError("Legacy instance scalar plans cannot grant physical maxInstances/instanceStealing authority; use exact EventMixerMaster contract")
        if has_instance_limit(supplied):
            if path_authorization_scope is not None:
                raise ValueError("Physical instance and path scopes cannot be mixed")
            bound=bind_instance_limit_plan(supplied,authorization_scope,get_fmod_adapter() if check_fmod else None)
            data=supplied.to_dict();data.update(status='validated',errors=[],warnings=[],
                authorization_scope=bound['authorization_scope'],instance_limit_execution=bound,
                fmod_preview=preview_summary(supplied),public_execution_qualified=False,
                apply_supported=check_fmod,live_validation_required=bound['live_validation_required'])
            return data
        from batchweaponiser.fmod.fmod_event_reference_plan import has_event_reference_operation, validate_event_reference_operation_plan
        if has_event_reference_operation(supplied):
            if path_authorization_scope is not None:
                raise ValueError("EventSound and path scopes cannot be mixed")
            return validate_event_reference_operation_plan(supplied, authorization_scope,
                get_fmod_adapter() if check_fmod else None)
        from batchweaponiser.fmod.fmod_project_mixer import bind_project_mixer_write, mixer_operations
        mixer_binding = None
        if authorization_scope is not None and mixer_operations(supplied):
            if path_authorization_scope is not None:
                raise ValueError("Project mixer and path scopes cannot be mixed")
            mixer_binding = bind_project_mixer_write(supplied, authorization_scope,
                                                    get_fmod_adapter() if check_fmod else None)
        validate_selector_semantics(supplied)
        scope = (mixer_binding["authorization_scope"] if mixer_binding is not None
                 else validate_authorization_scope(supplied, authorization_scope))
        from batchweaponiser.fmod.fmod_path_execution import bind_path_execution, path_operation
        path_op = path_operation(supplied, path_authorization_scope)
        if path_op and scope is not None:
            raise ValueError("Path and selector/reference scopes cannot be mixed")
        path_binding = bind_path_execution(get_fmod_adapter(), supplied, path_authorization_scope) if check_fmod and path_op else None
        if check_fmod:
            validate_selector_live(get_fmod_adapter(), supplied)
        from batchweaponiser.fmod.fmod_path_execution import path_validation_plan
        result = get_executor().validate(path_validation_plan(supplied, path_binding), check_fmod,
            **({'path_binding': path_binding} if path_binding and path_binding.get('postconditions') else {}))
        result["fmod_preview"] = preview_summary(normalize_plan(result))
        if "project_mixer_previews" in result["fmod_preview"]:
            from batchweaponiser.mcp.fmod_project_mixer_apply import QUALIFIED, STUDIO

            mixer_identity = (mixer_binding or {}).get("identity") or {}
            studio_version = mixer_identity.get("studio_version", "")
            supported = bool(
                (mixer_binding or {}).get("operation") in QUALIFIED
                and result.get("status") == "validated"
                and studio_version.startswith("Version " + ".".join((str(STUDIO[0]), f"{STUDIO[1]:02d}", f"{STUDIO[2]:02d}")))
                and studio_version.endswith(f"Build #{STUDIO[3]}")
            )
            result.update(apply_ready=False, apply_supported=supported, public_execution_qualified=supported)
            if supported:
                result["fmod_preview"]["apply_available"] = True
                result["fmod_preview"]["requires_independent_token"] = True
        if mixer_binding is not None:
            result["project_mixer_binding"] = mixer_binding
        if scope is not None:
            result["authorization_scope"] = scope
        if path_op:
            result["path_execution"] = path_binding
            result["path_live_validation_required"] = not check_fmod
            result["path_runtime_qualified"] = False
        return result
    except Exception as exc:
        try:
            failed = normalize_plan(plan)
            failed.target = "fmod"
        except Exception:
            failed = make_fmod_plan("", [])
        failed.status = "failed"
        if str(exc) not in failed.errors:
            failed.errors.append(str(exc))
        data = failed.to_dict()
        data["fmod_preview"] = preview_summary(failed)
        if getattr(exc, "details", None) is not None:
            data["validation_details"] = exc.details
        return data


@threaded_tool(
    title="Preview or apply an FMOD operation plan",
    description=(
        "For edit_event and delete_event show required_scope to the user, including inbound references. "
        "After confirmation pass that exact authorization_scope, both acknowledgements, and the original "
        "draft to mint a one-use token in dry-run. Apply with the same inputs plus token and dry_run=false. "
        "Save remains a separate operation. "
        "For isolated nest_stage_pairs, review the live replacement scope and supply "
        "authorization_scope={event, replace_sounds}. One instance per new stage, no Save. "
        "Use this only for target='fmod'. Use set_event_max_voices alone with an exact existing Event and "
        "EventMixerMaster scope, current value, full graph hash and target 1, 2 or 4; "
        "legacy Event.maxVoices/scalar plans never imply EventMixerMaster authority. "
        "It defaults to dry-run, validates the "
        "live saved/clean project, and mints a one-time Apply token only after "
        "both risk acknowledgements. The non-dry-run path snapshots all Metadata, "
        "rechecks identity and dirty state, then invokes only bridge whitelist calls. "
        "Ordered path-only set_name/move_object batches require separate path_authorization_scope "
        "and explicit ack_external_path_changes; never infer that acknowledgement "
        "or modify external consumers. Trailing object_exists/object_absent or Event/EventFolder count checks use complete "
        "Event namespaces and do not grant more writes. Path support is a source-only unqualified candidate."
        " Isolated EventSound retargets require independent source/owner/target/affected authorization_scope "
        "and initialized managed project state. An acknowledged dry-run mints a one-use token; "
        "abort_after_successful_readback, if set on both preview and spend, aborts the still-open plan after proven readback instead of endPlan. "
        "execution uses the shared graph/Metadata/session journal and verified inverse. Restored original "
        "pending XML is explicitly reported and may still require an independent Save. No mixed operations, "
        "automatic Save/Build or implicit permission for consumers."
    ),
    annotations=ToolAnnotations(
        readOnlyHint=False,
        destructiveHint=True,
        idempotentHint=False,
        openWorldHint=True,
    ),
    structured_output=True,
)
def apply_fmod_operation_plan(
    plan: dict[str, Any],
    confirm_project_path: str,
    dry_run: StrictBool = True,
    ack_no_transaction: StrictBool = False,
    ack_metadata_changes: StrictBool = False,
    token: str | None = None,
    authorization_scope: dict[str, Any] | None = None,
    path_authorization_scope: dict[str, Any] | None = None,
    ack_external_path_changes: StrictBool = False,
    abort_after_successful_readback: StrictBool = False,
) -> dict[str, Any]:
    from batchweaponiser.mcp.fmod_apply_tools import FmodApplyRefused, run_fmod_apply

    try:
        from .fmod_existing_edits import is_edit, apply_edit
        if is_edit(plan):
            if path_authorization_scope is not None or ack_external_path_changes or abort_after_successful_readback:
                raise ValueError("Existing Event edits do not accept path permissions or test abort")
            return apply_edit(get_fmod_adapter(), plan, confirm_project_path, authorization_scope,
                              dry_run, ack_metadata_changes, ack_no_transaction, token)
        from . import fmod_event_changes
        if fmod_event_changes.matches(plan):
            if path_authorization_scope is not None or ack_external_path_changes or abort_after_successful_readback:
                raise ValueError("Event changes do not accept unrelated path permissions or test abort")
            return fmod_event_changes.apply_change(get_fmod_adapter(), plan, confirm_project_path,
                authorization_scope, dry_run, ack_metadata_changes, ack_no_transaction, token)
        from .fmod_stage_pairs import is_pairs_plan, apply_pairs
        if is_pairs_plan(plan):
            if path_authorization_scope is not None or ack_external_path_changes or abort_after_successful_readback:
                raise ValueError("Stage conversion does not accept path permissions or test abort")
            return apply_pairs(get_fmod_adapter(), plan, confirm_project_path, authorization_scope,
                               dry_run, ack_metadata_changes, ack_no_transaction, token)
        return run_fmod_apply(
            get_fmod_adapter(),
            plan=plan,
            confirm_project_path=confirm_project_path,
            dry_run=dry_run,
            ack_no_transaction=ack_no_transaction,
            ack_metadata_changes=ack_metadata_changes,
            token=token,
            authorization_scope=authorization_scope,
            path_authorization_scope=path_authorization_scope,
            ack_external_path_changes=ack_external_path_changes,
            abort_after_successful_readback=abort_after_successful_readback,
        )
    except FmodApplyRefused as exc:
        return {"ok": False, "error": str(exc), **exc.details}
    except Exception as exc:
        return _fmod_unclassified_failure(exc, dry_run=dry_run, stage="apply")


@threaded_tool(
    title="Prepare an FMOD source-sync filesystem bundle",
    description=(
        "Use this to allocate a tool-owned backup and identity guard for a reviewed "
        "FMOD Assets filesystem sync. It requires the live project path, exact file "
        "grants, and an independent consumer scope, and always performs the complete "
        "dependency review. This writes only under the tool state directory, never "
        "the project tree, and does not mint a token, import, refresh, Save, or Build. "
        "The returned directory and hashes are the only inputs the apply tool will accept."
    ),
    annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True),
    structured_output=True,
)
def prepare_fmod_source_sync(
    source_root: str,
    asset_subdir: str,
    confirm_project_path: str,
    authorization_scope: dict[str, Any],
    consumer_authorization_scope: dict[str, Any],
    max_entries: int | None = None,
    max_bytes: int | None = None,
) -> dict[str, Any]:
    from batchweaponiser.mcp.fmod_source_sync_tools import (
        prepare_public_source_sync,
        public_source_sync_failure,
    )

    try:
        return prepare_public_source_sync(
            get_fmod_adapter(),
            source_root=source_root,
            asset_subdir=asset_subdir,
            confirm_project_path=confirm_project_path,
            authorization_scope=authorization_scope,
            consumer_authorization_scope=consumer_authorization_scope,
            max_entries=max_entries,
            max_bytes=max_bytes,
        )
    except Exception as exc:
        return public_source_sync_failure(exc, dry_run=True, stage="source_sync_prepare")


@threaded_tool(
    title="Preview or apply a prepared FMOD source-sync filesystem batch",
    description=(
        "Use this only after prepare_fmod_source_sync. It defaults to dry-run, mints a "
        "one-time Token when both current acknowledgements are given, and spends that "
        "Token to copy reviewed source files into the prepared Assets tree. That "
        "filesystem copy is the public tool's actual capability; public_apply_supported "
        "stays false because this is not Studio import, refresh, Save, Build, authoring "
        "or native/runtime Go. It accepts only a tool-owned bundle directory plus exact "
        "journal and guard hashes, never a host callback, qualification switch, or "
        "arbitrary disk root."
    ),
    annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=True),
    structured_output=True,
)
def apply_fmod_source_sync(
    directory: str,
    journal_sha256: str,
    guard_sha256: str,
    confirm_project_path: str,
    dry_run: StrictBool = True,
    ack_no_transaction: StrictBool = False,
    ack_touches_disk: StrictBool = False,
    token: str | None = None,
) -> dict[str, Any]:
    from batchweaponiser.mcp.fmod_source_sync_tools import (
        apply_public_source_sync,
        public_source_sync_failure,
    )

    try:
        return apply_public_source_sync(
            get_fmod_adapter(),
            directory=directory,
            journal_sha256=journal_sha256,
            guard_sha256=guard_sha256,
            confirm_project_path=confirm_project_path,
            dry_run=dry_run,
            ack_no_transaction=ack_no_transaction,
            ack_touches_disk=ack_touches_disk,
            token=token,
        )
    except Exception as exc:
        return public_source_sync_failure(exc, dry_run=dry_run, stage="source_sync_apply")


@threaded_tool(
    title="Prepare independent FMOD source-sync recovery",
    description=(
        "Use this after a completed, failed-settled, or interrupted-settled prepared "
        "filesystem batch. It requires an explicit recovery_kind, the owning journal, "
        "batch report and forward guard hashes, and writes only a new independent "
        "restore guard into the same tool-owned bundle. It does not mint a Token or "
        "write the project tree."
    ),
    annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True),
    structured_output=True,
)
def prepare_fmod_source_sync_recovery(
    directory: str,
    journal_sha256: str,
    batch_report_sha256: str,
    recovery_kind: str,
    forward_guard_sha256: str,
    confirm_project_path: str,
) -> dict[str, Any]:
    from batchweaponiser.mcp.fmod_source_sync_tools import (
        prepare_public_source_sync_recovery,
        public_source_sync_failure,
    )

    try:
        return prepare_public_source_sync_recovery(
            get_fmod_adapter(),
            directory=directory,
            journal_sha256=journal_sha256,
            batch_report_sha256=batch_report_sha256,
            recovery_kind=recovery_kind,
            forward_guard_sha256=forward_guard_sha256,
            confirm_project_path=confirm_project_path,
        )
    except Exception as exc:
        return public_source_sync_failure(exc, dry_run=True, stage="source_sync_recovery_prepare")


@threaded_tool(
    title="Preview or apply independent FMOD source-sync recovery",
    description=(
        "Use this only after prepare_fmod_source_sync_recovery. It defaults to dry-run, "
        "mints a one-time restore Token when both current acknowledgements are given, "
        "and spends that Token to invert the reviewed filesystem batch. That filesystem "
        "restore is the public tool's actual capability; public_apply_supported stays "
        "false because this is not Studio import, refresh, authoring or native/runtime "
        "Go. It requires the independent consumer scope again, accepts only the "
        "tool-owned bundle and recovery guard identities, and never takes a host "
        "callback or qualification switch."
    ),
    annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=True),
    structured_output=True,
)
def apply_fmod_source_sync_recovery(
    directory: str,
    recovery_guard_id: str,
    recovery_guard_sha256: str,
    confirm_project_path: str,
    consumer_authorization_scope: dict[str, Any],
    dry_run: StrictBool = True,
    ack_no_transaction: StrictBool = False,
    ack_touches_disk: StrictBool = False,
    token: str | None = None,
) -> dict[str, Any]:
    from batchweaponiser.mcp.fmod_source_sync_tools import (
        apply_public_source_sync_recovery,
        public_source_sync_failure,
    )

    try:
        return apply_public_source_sync_recovery(
            get_fmod_adapter(),
            directory=directory,
            recovery_guard_id=recovery_guard_id,
            recovery_guard_sha256=recovery_guard_sha256,
            confirm_project_path=confirm_project_path,
            consumer_authorization_scope=consumer_authorization_scope,
            dry_run=dry_run,
            ack_no_transaction=ack_no_transaction,
            ack_touches_disk=ack_touches_disk,
            token=token,
        )
    except Exception as exc:
        return public_source_sync_failure(exc, dry_run=dry_run, stage="source_sync_recovery_apply")


@threaded_tool(
    title="Prepare a this-plan FMOD Studio import/refresh/Bank bundle",
    description=(
        "Use this after a reviewed synthetic or authorized WAV pair when you need the "
        "bounded official Studio SourceSync chain (importAudioFile, this-plan Event "
        "consumer, official project.create Bank bind, and refreshAudio). It reuses the "
        "existing tool-owned SourceSync state parent and copies actual fixture bytes and "
        "hashes into a disjoint studio-sync-backup bundle. It does not replace the "
        "filesystem copy/restore tools, does not import, refresh, Save, or Build, and "
        "does not claim tree-wide import_refresh_qualified or unknown external consumers. "
        "Live refreshAudio exists on Studio 2.03.14; published scripting Asset pages omit it. "
        "Asset byte changes are not Studio-undoable."
    ),
    annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True),
    structured_output=True,
)
def prepare_fmod_source_sync_studio(
    source_file: str,
    replacement_file: str,
    expected_source_sha256: str,
    expected_replacement_sha256: str,
    confirm_project_path: str,
) -> dict[str, Any]:
    from batchweaponiser.mcp.fmod_source_sync_studio_tools import (
        prepare_public_studio_source_sync,
        public_studio_source_sync_failure,
    )

    try:
        return prepare_public_studio_source_sync(
            get_fmod_adapter(),
            source_file=source_file,
            replacement_file=replacement_file,
            expected_source_sha256=expected_source_sha256,
            expected_replacement_sha256=expected_replacement_sha256,
            confirm_project_path=confirm_project_path,
        )
    except Exception as exc:
        return public_studio_source_sync_failure(exc, dry_run=True, stage="prepare")


@threaded_tool(
    title="Preview or apply the this-plan FMOD Studio import/refresh/Bank chain",
    description=(
        "Use this only after prepare_fmod_source_sync_studio. It defaults to dry-run and "
        "mints a one-time Token. Spending that Token imports the prepared source snapshot "
        "with official importAudioFile, creates a this-plan Event consumer, binds an official "
        "project.create Bank, then replaces bytes from the prepared replacement snapshot and "
        "calls live AudioFile.refreshAudio. Because public consumer apply refuses unsaved Metadata, this spend also persists the official import through run_fmod_save after ack_persist_unsaved_changes. Unknown global consumers stay unverified. Recovery "
        "is official deleteObject plus snapshot restore or unlink, never Studio undo. "
        "import_refresh_qualified stays false."
    ),
    annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=True),
    structured_output=True,
)
def apply_fmod_source_sync_studio(
    directory: str,
    journal_sha256: str,
    confirm_project_path: str,
    dry_run: StrictBool = True,
    ack_no_transaction: StrictBool = False,
    ack_touches_disk: StrictBool = False,
    ack_metadata_changes: StrictBool = False,
    ack_persist_unsaved_changes: StrictBool = False,
    token: str | None = None,
    event_name: str | None = None,
) -> dict[str, Any]:
    from batchweaponiser.mcp.fmod_source_sync_studio_tools import (
        preview_or_apply_public_studio_source_sync,
        public_studio_source_sync_failure,
    )

    try:
        return preview_or_apply_public_studio_source_sync(
            get_fmod_adapter(),
            directory=directory,
            journal_sha256=journal_sha256,
            confirm_project_path=confirm_project_path,
            dry_run=dry_run,
            ack_no_transaction=ack_no_transaction,
            ack_touches_disk=ack_touches_disk,
            ack_metadata_changes=ack_metadata_changes,
            ack_persist_unsaved_changes=ack_persist_unsaved_changes,
            token=token,
            event_name=event_name,
        )
    except Exception as exc:
        return public_studio_source_sync_failure(exc, dry_run=dry_run, stage="apply")


@threaded_tool(
    title="Prepare or apply this-plan Studio SourceSync recovery",
    description=(
        "Use this after apply_fmod_source_sync_studio, including partial failure. Prepare "
        "mints an independent recovery Token for the exact this-plan Event, Bank and AudioFile "
        "receipts. Apply spends that Token with official studio.project.deleteObject and, if the "
        "imported fixture file remains, unlinks only that this-plan asset or restores the source "
        "byte snapshot. It never claims Studio undo."
    ),
    annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=True),
    structured_output=True,
)
def apply_fmod_source_sync_studio_recovery(
    directory: str,
    journal_sha256: str,
    execution_report_sha256: str,
    confirm_project_path: str,
    dry_run: StrictBool = True,
    ack_no_transaction: StrictBool = False,
    ack_touches_disk: StrictBool = False,
    token: str | None = None,
    prepare_only: StrictBool = False,
) -> dict[str, Any]:
    from batchweaponiser.mcp.fmod_source_sync_studio_tools import (
        apply_public_studio_source_sync_recovery,
        prepare_public_studio_source_sync_recovery,
        public_studio_source_sync_failure,
    )

    try:
        if prepare_only is True or (dry_run is True and token is None and ack_no_transaction is not True):
            return prepare_public_studio_source_sync_recovery(
                get_fmod_adapter(),
                directory=directory,
                journal_sha256=journal_sha256,
                execution_report_sha256=execution_report_sha256,
                confirm_project_path=confirm_project_path,
            )
        return apply_public_studio_source_sync_recovery(
            get_fmod_adapter(),
            directory=directory,
            journal_sha256=journal_sha256,
            execution_report_sha256=execution_report_sha256,
            confirm_project_path=confirm_project_path,
            dry_run=dry_run,
            ack_no_transaction=ack_no_transaction,
            ack_touches_disk=ack_touches_disk,
            token=token,
        )
    except Exception as exc:
        return public_studio_source_sync_failure(exc, dry_run=dry_run, stage="recovery")


@threaded_tool(
    title="Preview or save the FMOD project",
    description=(
        "Use this only after a separate human decision to persist the open FMOD "
        "project's exact pending Metadata. It defaults to dry-run, binds a "
        "one-time Save token to the live identity and deep-hashed pending files, "
        "and never builds Banks or invokes project menu actions."
    ),
    annotations=ToolAnnotations(
        readOnlyHint=False,
        destructiveHint=True,
        idempotentHint=True,
        openWorldHint=True,
    ),
    structured_output=True,
)
def save_fmod_project(
    confirm_project_path: str,
    dry_run: StrictBool = True,
    ack_persist_unsaved_changes: StrictBool = False,
    token: str | None = None,
) -> dict[str, Any]:
    from batchweaponiser.mcp.fmod_save_tools import FmodSaveRefused, run_fmod_save

    try:
        return run_fmod_save(
            get_fmod_adapter(),
            confirm_project_path=confirm_project_path,
            dry_run=dry_run,
            ack_persist_unsaved_changes=ack_persist_unsaved_changes,
            token=token,
        )
    except FmodSaveRefused as exc:
        return {"ok": False, "saved": False, "error": str(exc), **exc.details}
    except Exception as exc:
        return {"saved": False, **_fmod_unclassified_failure(exc, dry_run=dry_run, stage="save")}


@threaded_tool(
    title="Preview or build FMOD Banks",
    description=(
        "Use this only after an independent decision to build exact FMOD Banks/platforms. "
        "It defaults to dry-run, resolves every live platform output directory, snapshots "
        "Metadata and existing .bank files, fingerprints .bank.meta without restoring it, "
        "and invokes only the official studio.project.build API—not project menu actions."
    ),
    annotations=ToolAnnotations(
        readOnlyHint=False,
        destructiveHint=True,
        idempotentHint=False,
        openWorldHint=True,
    ),
    structured_output=True,
)
def build_fmod_banks(
    confirm_project_path: str,
    banks: list[str] | None = None,
    platforms: list[str] | None = None,
    dry_run: StrictBool = True,
    ack_bank_outputs: StrictBool = False,
    token: str | None = None,
) -> dict[str, Any]:
    from batchweaponiser.mcp.fmod_build_tools import FmodBuildRefused, run_fmod_build

    try:
        return run_fmod_build(
            get_fmod_adapter(),
            confirm_project_path=confirm_project_path,
            banks=banks,
            platforms=platforms,
            dry_run=dry_run,
            ack_bank_outputs=ack_bank_outputs,
            token=token,
        )
    except FmodBuildRefused as exc:
        return {"ok": False, "built": False, "error": str(exc), **exc.details}
    except Exception as exc:
        return {"built": False, **_fmod_unclassified_failure(exc, dry_run=dry_run, stage="build")}


@threaded_tool(
    title="Preview or restore one FMOD Bank snapshot",
    description=(
        "Use this with an exact build_fmod_banks result path and a separate human decision. "
        "It restores only .bank files owned by that report, refuses outputs changed since Build, "
        "never modifies .bank.meta, and requires an independent one-time Restore token."
    ),
    annotations=ToolAnnotations(
        readOnlyHint=False,
        destructiveHint=True,
        idempotentHint=False,
        openWorldHint=True,
    ),
    structured_output=True,
)
def restore_fmod_bank_snapshot(
    confirm_project_path: str,
    build_report_path: str,
    dry_run: StrictBool = True,
    ack_restore_bank_outputs: StrictBool = False,
    token: str | None = None,
) -> dict[str, Any]:
    from batchweaponiser.mcp.fmod_restore_tools import (
        FmodRestoreRefused,
        run_fmod_restore,
    )

    try:
        return run_fmod_restore(
            get_fmod_adapter(),
            confirm_project_path=confirm_project_path,
            build_report_path=build_report_path,
            dry_run=dry_run,
            ack_restore_bank_outputs=ack_restore_bank_outputs,
            token=token,
        )
    except FmodRestoreRefused as exc:
        return {"ok": False, "restored": False, "error": str(exc), **exc.details}
    except Exception as exc:
        return {"restored": False, **_fmod_unclassified_failure(exc, dry_run=dry_run, stage="restore")}


@threaded_tool(
    title="Render operation plan",
    description="Use this after drafting or validating a plan to display the interactive BatchWeaponiser widget.",
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    meta={
        "ui": {"resourceUri": TEMPLATE_URI},
        "openai/outputTemplate": TEMPLATE_URI,
        "openai/toolInvocation/invoking": "Rendering BatchWeaponiser plan...",
        "openai/toolInvocation/invoked": "BatchWeaponiser plan ready.",
    },
    structured_output=True,
)
def render_operation_plan(plan: dict[str, Any]) -> dict[str, Any]:
    try:
        return plan
    except Exception as exc:
        return failed_apply_result(exc, plan)


@threaded_tool(
    title="Apply operation plan",
    description=(
        "Preview or apply a Wwise operation plan. Defaults to dry_run=true: no writes, "
        "and a one-time token bound to the live project path and plan is minted. "
        "A write requires dry_run=false, confirm_project_path equal to the live project "
        "path, and that unused unexpired token. Tokens are stored in-process only and "
        "are not a cross-process lock. Applied changes are NOT saved to disk unless "
        "save_project is true or you call save_wwise_project."
    ),
    annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=True),
    structured_output=True,
)
def apply_operation_plan(
    plan: dict[str, Any],
    confirm_project_path: str = "",
    dry_run: StrictBool = True,
    token: str | None = None,
    save_project: bool = False,
    allow_non_atomic_filesystem: bool = False,
) -> dict[str, Any]:
    from batchweaponiser.wwise.wwise_apply_authorization import (
        E_APPLY_EXCEPTION,
        E_SAVE_FAILED,
        WWISE_APPLY_LOCK_SCOPE,
        WwiseApplyRefused,
        classify_wwise_apply_outcome,
        preview_wwise_apply,
        resolve_wwise_project_identity,
        spend_wwise_apply_token,
    )

    try:
        normalized = normalize_plan(plan)
        target = normalized.target
    except Exception as exc:
        data = failed_apply_result(exc, plan)
        data["error_code"] = E_APPLY_EXCEPTION
        data["dry_run"] = bool(dry_run)
        return data
    if target != "wwise":
        return refuse_non_wwise_apply_operation_plan(target, dry_run=bool(dry_run))

    service = get_waapi()
    with (getattr(service, "apply_lock", None) or contextlib.nullcontext()):
        try:
            identity = resolve_wwise_project_identity(service)
            plan_data = normalized.to_dict()
            if dry_run:
                return preview_wwise_apply(
                    plan=plan_data,
                    plan_id=normalized.id,
                    identity=identity,
                    confirm_project_path=confirm_project_path,
                    service=service,
                )
            spent = spend_wwise_apply_token(
                token=token,
                plan=plan_data,
                plan_id=normalized.id,
                identity=identity,
                confirm_project_path=confirm_project_path,
            )
        except WwiseApplyRefused as exc:
            return exc.to_result(dry_run=bool(dry_run))
        except Exception as exc:
            from batchweaponiser.wwise.wwise_apply_authorization import E_WAAPI_TIMEOUT
            data = failed_apply_result(exc, plan)
            timed_out = isinstance(exc, TimeoutError) or "timed out" in str(exc).lower()
            data["error_code"] = E_WAAPI_TIMEOUT if timed_out else E_APPLY_EXCEPTION
            data["dry_run"] = bool(dry_run)
            data["token_spent"] = False
            data["waapi_timed_out"] = timed_out
            data["wamp_may_be_wedged"] = timed_out
            data["official_http_may_still_work"] = timed_out
            # No write grant was spent. Do not treat this as a spent-token
            # replay, but do not immediately reuse a hung WAMP session.
            data["retry_safe"] = not timed_out
            data["retry_token_safe"] = True
            data["retry_same_wamp_session_safe"] = False if timed_out else True
            data["state_uncertain"] = False
            data["writes_may_have_applied"] = False
            return data
        try:
            result = get_executor().apply(plan, allow_non_atomic_filesystem=allow_non_atomic_filesystem)
        except Exception as exc:
            from batchweaponiser.wwise.wwise_apply_authorization import E_WAAPI_TIMEOUT
            data = failed_apply_result(exc, plan)
            timed_out = isinstance(exc, TimeoutError) or "timed out" in str(exc).lower()
            data["error_code"] = E_WAAPI_TIMEOUT if timed_out else E_APPLY_EXCEPTION
            data["dry_run"] = False
            data["token"] = spent.token_id
            data["token_spent"] = True
            data["plan_hash"] = spent.plan_hash
            data["project_path"] = identity["project_path"]
            data["waapi_timed_out"] = timed_out
            data["wamp_may_be_wedged"] = timed_out
            data["official_http_may_still_work"] = timed_out
            data["retry_safe"] = False
            data["retry_token_safe"] = False
            data["retry_same_wamp_session_safe"] = False
            data["state_uncertain"] = True
            data["writes_may_have_applied"] = True
            return data
        result["saved"] = False
        result["dry_run"] = False
        result["token"] = spent.token_id
        result["plan_id"] = normalized.id
        result["plan_hash"] = spent.plan_hash
        result["project_path"] = identity["project_path"]
        result["project_name"] = identity.get("project_name") or ""
        result["apply_lock_scope"] = WWISE_APPLY_LOCK_SCOPE
        wwise_writes_applied = result.get("wwise_writes_applied", result.get("writes_applied"))
        if (
            save_project
            and service is not None
            and wwise_writes_applied
            and not result.get("rolled_back")
            and not result.get("state_uncertain")
        ):
            try:
                service.call("ak.wwise.core.project.save")
                result["saved"] = True
            except Exception as exc:
                # The plan is already applied in-memory in Wwise. Surface the save
                # failure as data, not a protocol error, so the caller still learns
                # that changes exist but were NOT persisted to disk.
                result["save_error"] = str(exc)
        code = classify_wwise_apply_outcome(result)
        if code:
            result["error_code"] = code
            if code == E_SAVE_FAILED:
                result["ok"] = result.get("ok", True)
        elif result.get("status") in {"applied", "applied_with_verify_failures"} or result.get("ok") is True:
            result.setdefault("ok", True)
        else:
            result.setdefault("ok", result.get("status") == "applied")
        return result


@threaded_tool(
    title="Save Wwise project",
    description="Use this to persist applied Wwise changes to disk. Applied operation plans are not saved automatically.",
    annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=True),
    structured_output=True,
)
def save_wwise_project() -> dict[str, Any]:
    try:
        service = get_waapi()
        with service.apply_lock:
            service.connect()
            service.call("ak.wwise.core.project.save")
        return ok(saved=True)
    except Exception as exc:
        return {"ok": False, "saved": False, "error": str(exc)}


@threaded_tool(
    title="Save routing preset",
    description="Use this when a user wants to reuse event routing rules such as special Shop event folders.",
    annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False),
    structured_output=True,
)
def save_routing_preset(name: str, preset: dict[str, Any]) -> dict[str, Any]:
    try:
        safe_name = _safe_preset_name(name)
        with _preset_lock:
            directory = _preset_dir()
            directory.mkdir(parents=True, exist_ok=True)
            path = directory / f"{safe_name}.json"
            tmp_path = directory / f".{safe_name}.json.tmp"
            try:
                tmp_path.write_text(json.dumps(preset, indent=2, ensure_ascii=False), encoding="utf-8")
                tmp_path.replace(path)
            finally:
                if tmp_path.exists():
                    try:
                        tmp_path.unlink()
                    except OSError:
                        pass
        return ok(name=safe_name, path=str(path), preset=preset)
    except Exception as exc:
        return error(exc)


@threaded_tool(
    title="Load routing preset",
    description="Use this when a user wants to reuse saved explicit and prefix event routing rules.",
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False),
    structured_output=True,
)
def load_routing_preset(name: str) -> dict[str, Any]:
    try:
        safe_name = _safe_preset_name(name)
        with _preset_lock:
            path = _preset_dir() / f"{safe_name}.json"
            if not path.exists():
                raise WaapiError(f"Routing preset does not exist: {safe_name}")
            preset = json.loads(path.read_text(encoding="utf-8"))
        return ok(name=safe_name, path=str(path), preset=preset)
    except Exception as exc:
        return error(exc)


def _preset_dir() -> Path:
    return Path.home() / ".batchweaponiser" / "routing_presets"


def _safe_preset_name(name: str) -> str:
    # Prevent path traversal: only keep the final path component and reject
    # anything that isn't a plain preset name.
    safe = Path(name).name
    if not safe or safe in {".", ".."} or safe != name:
        raise WaapiError(f"Invalid routing preset name: {name!r}")
    return safe




# ---------------------------------------------------------------------------
# FMOD Studio, read-only.
#
# These talk to FMOD Studio's scripting terminal on 127.0.0.1:3663. They are
# read-only in the strong sense: no tool here creates, deletes, saves or builds
# anything, and every object reference is validated before it reaches the wire.
# ---------------------------------------------------------------------------


@threaded_tool(
    title="Get FMOD Studio status",
    description=(
        "Use this when you need to check whether FMOD Studio is reachable, which "
        "project it has open, its version, whether the project has unsaved edits, "
        "and whether the MCP bridge is loaded."
    ),
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def fmod_status(deep: bool = False) -> dict[str, Any]:
    try:
        adapter = get_fmod_adapter()
        info = adapter.check_connection(deep=deep).to_dict()
        # A disconnected tool is a normal answer here, not an error: this is the
        # tool a user calls precisely to find out.
        if info["connected"]:
            info["unsaved_state"] = adapter.is_dirty()
        return ok(**info)
    except Exception as exc:
        return {"ok": False, "connected": False, "error": str(exc)}


@threaded_tool(
    title="Find an FMOD object",
    description=(
        "Use this when you need to look up one FMOD object by GUID or by typed "
        "path such as event:/folder/name or bus:/. Returns null when it does not "
        "exist."
    ),
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def find_fmod_object(ref: str) -> dict[str, Any]:
    try:
        found = get_fmod_adapter().resolve(ref)
        return ok(ref=ref, found=found is not None, object=found)
    except Exception as exc:
        return error(exc)


@threaded_tool(
    title="Count FMOD project objects",
    description=(
        "Use this when you need the size of an FMOD project by object type. Each "
        "entry reports two counts: exact, meaning objects of exactly that type, "
        "and derived, which also includes subtypes. The gap can be large and "
        "matters -- MixerGroup measured 44 exact against 797 derived, because the "
        "derived set includes every event's internal mixer objects. Entries marked "
        "unknown are entity types this Studio version does not have."
    ),
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def list_fmod_inventory(entities: list[str] | None = None) -> dict[str, Any]:
    default = [
        "Event",
        "EventFolder",
        "Bank",
        "BankFolder",
        "AudioFile",
        "Asset",
        "ParameterPreset",
        "Snapshot",
        "MixerGroup",
        "MixerVCA",
    ]
    try:
        adapter = get_fmod_adapter()
        wanted = entities if entities else default
        detail = {name: adapter.count_instances_detail(name) for name in wanted}
        return ok(
            counts={
                name: {"exact": item["exact"], "derived": item["derived"]}
                for name, item in detail.items()
                if item["known"]
            },
            unknown=sorted(name for name, item in detail.items() if not item["known"]),
        )
    except Exception as exc:
        return error(exc)


@threaded_tool(
    title="Get FMOD unsaved state",
    description=(
        "Use this before any write to check whether the open FMOD project has "
        "unsaved authoring edits. The project is dirty when .unsaved/Metadata "
        "holds anything; the directory is read from inside Studio so that a "
        "disagreement with the local filesystem exposes a wrong-project mistake."
    ),
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def get_fmod_unsaved_state() -> dict[str, Any]:
    try:
        return ok(**get_fmod_adapter().is_dirty())
    except Exception as exc:
        return error(exc)


@threaded_tool(
    title="List FMOD project conventions",
    description=(
        "Use this when you need to see what the open FMOD project has registered: "
        "its Scripts menu items and the functions its scripts attached to "
        "studio.project. These are listed so a human can run them, and are never "
        "invoked by this server. Both lists also include built-in entries."
    ),
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def list_fmod_project_conventions() -> dict[str, Any]:
    try:
        return ok(**get_fmod_adapter().project_conventions())
    except Exception as exc:
        return error(exc)


@threaded_tool(
    title="Check the FMOD MCP bridge",
    description=(
        "Use this when you need to know whether the reviewed MCP bridge script is "
        "loaded in the open FMOD project, whether it matches the version this "
        "server ships, and whether a plan session is still open in it. Reports the "
        "loaded version and the installed file's hash separately, because they can "
        "disagree: a file can be installed and not yet loaded, or loaded and since "
        "replaced on disk."
    ),
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def check_fmod_bridge() -> dict[str, Any]:
    from batchweaponiser.mcp.fmod_bridge_tools import inspect_bridge_status

    try:
        return inspect_bridge_status(get_fmod_adapter())
    except Exception as exc:
        return error(exc)


@threaded_tool(
    title="List FMOD operation support",
    description=(
        "Use this before drafting an FMOD plan to see which operation types the "
        "FMOD backend can plan, which it can execute, and which capabilities it "
        "declares. MCP-003 operations execute only through the dedicated token-gated tool."
        " create_event means Event structure, not Wwise Play/Stop/Pause/Resume/Break Actions. "
        "CommandSound commandType/targetValue and commandTarget/commandSounds are not generic "
        "property writes; command authoring needs its own qualified semantics and scope."
    ),
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False),
    structured_output=True,
)
def list_fmod_operation_types() -> dict[str, Any]:
    try:
        adapter = get_fmod_adapter()
        return ok(
            target="fmod",
            plannable=sorted(set(adapter.plannable_operations) | {"edit_event", "delete_event", "nest_stage_pairs", "add_parameter_event_instrument", "set_command_enabled"}),
            supported=sorted(set(adapter.supported_operations) | {"edit_event", "delete_event", "nest_stage_pairs", "add_parameter_event_instrument", "set_command_enabled"}),
            unsupported=sorted(adapter.unsupported_operations),
            capabilities=sorted(item.value for item in adapter.capabilities),
            note=(
                "FMOD operations execute only through apply_fmod_operation_plan, "
                "which requires dry-run review, an independent token and a Metadata snapshot. "
                "The legacy generic Apply remains disabled to prevent bypass. "
                "FMOD has no undo group, so a rollback there can never be "
                "reported as confirmed."
            ),
        )
    except Exception as exc:
        return error(exc)




@threaded_tool(
    title="Resolve FMOD bank output directories",
    description=(
        "Use this when you need to know where FMOD Studio actually writes built "
        "banks, per platform. Never assume the project's own Build folder: a "
        "platform's subDirectory can point anywhere, including straight into a "
        "game repository outside the project."
    ),
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def resolve_fmod_bank_output_dirs() -> dict[str, Any]:
    try:
        return ok(**get_fmod_adapter().bank_output_dirs())
    except Exception as exc:
        return error(exc)


@threaded_tool(
    title="Inspect an FMOD folder tree",
    description=(
        "Use this when you need the shape of an FMOD folder subtree before "
        "drafting changes. Bounded by both depth (0-4) and node count, and "
        "reports whether it truncated. For root event:/, include_namespace reads "
        "the complete bounded Event namespace. Optional path_change accepts "
        "{action:set_name,ref,new_name} or {action:move_object,ref,new_parent} "
        "or {action:batch,changes:[...]} with ordered rename/move steps, "
        "and returns a read-only transitive path-impact preview, not an executable "
        "OperationPlan or write authorization. Optional path_authorization_scope "
        "checks independent exact field, path-transition and parent-member "
        "permissions without enabling writes. include_path_preservation additionally "
        "captures every reachable declared relationship and its order, bounded by "
        "preservation_max_nodes (1-20000). External consumers remain unverified."
    ),
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def inspect_fmod_tree(root: str = "event:/", depth: int = 1, max_nodes: int = 200,
                      include_namespace: bool = False, path_change: dict[str, Any] | None = None,
                      path_authorization_scope: dict[str, Any] | None = None,
                      include_path_preservation: bool = False, preservation_max_nodes: int = 10000) -> dict[str, Any]:
    try:
        if path_authorization_scope is not None and path_change is None:
            raise ValueError("path_authorization_scope requires an explicit path_change")
        if include_path_preservation and path_change is None:
            raise ValueError("include_path_preservation requires an explicit path_change")
        if (include_namespace or path_change is not None) and root != "event:/":
            raise ValueError("path-impact inspection requires the entire event:/ namespace")
        adapter = get_fmod_adapter()
        result = adapter.inspect_tree(root, depth=depth, max_nodes=max_nodes)
        if include_namespace or path_change is not None:
            namespace = adapter.inspect_event_namespace(max_nodes=max_nodes)
            result["path_edit_namespace"] = namespace
            if path_change is not None:
                from batchweaponiser.fmod.fmod_path_changes import draft_path_change
                result["path_change_preview"] = draft_path_change(namespace, path_change)
                if path_authorization_scope is not None:
                    from batchweaponiser.fmod.fmod_path_authorization import validate_path_authorization
                    result["path_authorization"] = validate_path_authorization(
                        namespace, path_change, path_authorization_scope)
                if include_path_preservation:
                    result["path_preservation_graph"] = adapter.inspect_path_preservation(
                        namespace, max_nodes=preservation_max_nodes)
        return ok(**result)
    except Exception as exc:
        return error(exc)


@threaded_tool(
    title="Describe an FMOD object",
    description=(
        "Use this when you need one FMOD object's properties and relationship "
        "destinations, for example to see an event's mixer routing or which bank "
        "it belongs to."
    ),
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def describe_fmod_object(ref: str) -> dict[str, Any]:
    try:
        found = get_fmod_adapter().describe_object(ref)
        return ok(ref=ref, found=found is not None, object=found)
    except Exception as exc:
        return error(exc)


@threaded_tool(
    title="Inspect an FMOD Event semantic graph",
    description=(
        "Use this before parameter-driven edits. It returns a stable bounded graph "
        "and only supplies graph_sha256 when the complete topology was read. "
        "Optional capture_template={name,ref,fields} snapshots explicit audioFile/output and cataloged "
        "scalar fields; paired playlistMode + playbackMode additionally generate existing copy_playlist_modes, "
        "binding the exact live source MultiSound/Event and original source graph SHA-256. Both modes are required, "
        "never guessed enum names or generic setters. Changing/removing the captured source invalidates the recipe; "
        "target identity/current pair/full graph and independent field grants remain required. This observes native "
        "values, not playback semantics, and may combine with separately qualified scalar capture. Scalar fields include "
        "Event.note/maxVoices(1 only), SingleSound/MultiSound/EventSound.isCutoff, SingleSound/MultiSound/EventSound volume/pitch, or ADSRModulator.attackTime, releaseTime, "
        "holdTime, decayTime, initialValue, peakValue, sustainValue, finalValue into a recipe. "
        "However, maxVoices is not native-qualified as an Event instance limiter; never infer Mixer authority "
        "or silently map Event grants to a physical Mixer field. "
        "Sheet-level SingleSound/MultiSound looping is a boolean instrument/playlist toggle, preserving playCount, isAsync and playback modes, not proving infinite playback. "
        "SingleSound/MultiSound triggerProbabilityEnabled and triggerProbability can also be captured separately "
        "as boolean and 0..100 percentage points on the same qualified sheet placement, never playlist weight. "
        "Copying chance never toggles enabled; automation/modulation remains unchanged. "
        "ADSR fields require a single reciprocal owned modulation target; time values are milliseconds. "
        "SingleSound/MultiSound/EventSound volume/pitch capture means base dB/semitones, not effective playback; unique reciprocal "
        "GroupTrack and Timeline/ParameterProxy placement is required; SingleSound/EventSound base volume/pitch may also use exact leaves "
        "through reciprocal MultiSound-only ancestry to a sheet, binding each observed order/weight identity and full graph CAS. "
        "All ancestor fields, modes and weights are preserved; Scatterer ancestry and ActionSheet/shared placement are refused. "
        "EventSound Cut capture/copy additionally requires its exposed boolean and the same exact placement/live Event-target guards; "
        "MultiSound Cut capture/copy requires exact sheet placement, direct typed members and complete reciprocal weight census; "
        "it does not grant nested MultiSound Cut, container ownership or member modification. "
        "ADSR timing is milliseconds on an exact readable named modulation; level capture/copy requires volume (dB), "
        "never treating pitch or unknown-property levels as dB. Original target/property/ancestry bind recovery. "
        "Unknown fields or unreadable/null values fail the entire capture; no legacy fallback. "
        "Capture never writes Studio/library files, clones a graph or grants target permissions. "
        "audioFile capture also requires reciprocal sheet or nested MultiSound/Scatterer ownership, not mere graph reachability. "
        "Optional inspect_playlists=true instead returns double-read MultiSound/Scatterer reachable "
        "playlist evidence: raw properties, declared relationships, and order when declared. "
        "It may reach other Events through references; it proves neither ownership nor weight semantics. "
        "playlist_sha256 is read evidence only, never a writable graph_sha256. "
        "Optional event_reference_change={ref,value,expected_current} previews an existing EventSound's "
        "Event target swap using reciprocal ownership, two reads of owner/old/new graphs and a complete "
        "known EventSound/CommandSound dependency census. Reports cycles, affected callers/Banks and inverse "
        "references; preview alone grants no authorization and produces no executable plan. Inspection never invokes an EventSound setter. "
        "With an event-reference preview only, event_reference_authorization_scope checks an independent "
        "schema-1 exact GUID grant for source/owner, source event field, inverse Event references, old/new targets "
        "and affected event/Bank sets; it returns a bound forward/recovery contract and operation_plan for "
        "specialized validation and Apply preview using that same authorization_scope. Inspection itself never issues a token. "
        "Optional inspect_official_markers=true, default false, attaches a write-free "
        "official_marker_audit for the referenced Event. read_qualified / qualified_for_event "
        "cover only the official marker census read; writes_permitted and recovery stay closed. "
        "Default false keeps existing graph inspect responses compatible and does not change "
        "graph_sha256. Inspection never writes or issues a token. "
        "Playlist inspection, template capture, official marker census and event-reference "
        "preview are mutually exclusive."
    ),
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def inspect_fmod_event_graph(ref: str, max_nodes: int = 2000,
                           capture_template: dict[str, Any] | None = None,
                           inspect_playlists: bool = False,
                           inspect_official_markers: bool = False,
                           event_reference_change: dict[str, Any] | None = None,
                           event_reference_authorization_scope: dict[str, Any] | None = None) -> dict[str, Any]:
    try:
        if type(inspect_playlists) is not bool:
            raise ValueError("inspect_playlists must be a boolean")
        if type(inspect_official_markers) is not bool:
            raise ValueError("inspect_official_markers must be a boolean")
        if event_reference_authorization_scope is not None and event_reference_change is None:
            raise ValueError("event-reference authority requires an explicit event-reference preview")
        if event_reference_change is not None:
            if inspect_playlists or capture_template is not None or inspect_official_markers:
                raise ValueError("event-reference preview cannot be combined with capture, playlists, or official marker census")
            from batchweaponiser.fmod.fmod_event_reference_preview import preview_event_reference_change
            report = preview_event_reference_change(get_fmod_adapter(), ref, event_reference_change, max_nodes=max_nodes)
            if event_reference_authorization_scope is not None:
                from batchweaponiser.fmod.fmod_event_reference_contract import prepare_event_reference_contract
                contract = prepare_event_reference_contract(report, event_reference_authorization_scope)
                report.update(authorization_verified=True, event_reference_contract=contract)
                from batchweaponiser.fmod.fmod_event_reference_plan import draft_event_reference_operation_plan
                report['operation_plan'] = draft_event_reference_operation_plan(contract)
                report['required_write_gates'][0] = 'same-call runtime scope enforcement and external-coupling review'
            return ok(**report)
        if inspect_playlists:
            if capture_template is not None or inspect_official_markers:
                raise ValueError("playlist inspection cannot be combined with template capture or official marker census")
            return ok(**get_fmod_adapter().inspect_event_playlists(ref, max_nodes=max_nodes))
        if capture_template is not None:
            if inspect_official_markers:
                raise ValueError("template capture cannot be combined with official marker census")
            from batchweaponiser.fmod.fmod_template_capture import capture_fmod_template
            return ok(**capture_fmod_template(get_fmod_adapter(), ref, capture_template, max_nodes=max_nodes))
        return ok(**get_fmod_adapter().inspect_event_graph(ref, max_nodes=max_nodes, inspect_official_markers=inspect_official_markers))
    except Exception as exc:
        return error(exc)



@threaded_tool(
    title="Inspect the FMOD Tag namespace",
    description=(
        "Use this to review the official project.model.Tag.findInstances census "
        "before add_project_tag. It double-reads the official inspectTagNamespace "
        "result, binds the live project path and workspace, and returns the "
        "reviewed namespace_sha256. It never writes, never issues a token, and "
        "does not invent Event, Snapshot, or tag:/ bindings. Optional "
        "expected_namespace_sha256 confirms the reviewed CAS and is refused on mismatch."
    ),
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def inspect_fmod_tag_namespace(max_tags: int = 10000,
                               expected_namespace_sha256: str | None = None) -> dict[str, Any]:
    try:
        from batchweaponiser.fmod.fmod_project_tags import audit_tag_namespace
        adapter = get_fmod_adapter()
        return ok(**audit_tag_namespace(
            adapter, _bound_audit_identity(adapter),
            max_tags=max_tags,
            expected_namespace_sha256=expected_namespace_sha256,
        ))
    except Exception as exc:
        return error(exc)


@threaded_tool(
    title="Inspect FMOD fade presence",
    description=(
        "Use this to review whether official fadeInCurve/fadeOutCurve relationships "
        "are absent or present on Sounds of one Event. It double-reads a complete "
        "Event graph and reports only presence and readability. It never invents "
        "numeric length, curveShape, or point values. An existing unreadable curve "
        "is refused. Optional expected_event_graph_sha256 confirms the reviewed CAS "
        "and is refused on mismatch. Inspection never writes or issues a token."
    ),
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def inspect_fmod_fade_presence(event: str, ref: str | None = None, max_nodes: int = 2000,
                               expected_event_graph_sha256: str | None = None) -> dict[str, Any]:
    try:
        from batchweaponiser.fmod.fmod_fade_curves import audit_fade_presence
        adapter = get_fmod_adapter()
        _bound_audit_identity(adapter)
        return ok(**audit_fade_presence(
            adapter, event, sound_ref=ref, max_nodes=max_nodes,
            expected_event_graph_sha256=expected_event_graph_sha256,
        ))
    except Exception as exc:
        return error(exc)


@threaded_tool(
    title="Inspect official FMOD SourceSync audits",
    description=(
        "Use this to review the official AudioTable, ProgrammerSound, and Workspace "
        "Locale schema, ManagedProperty, and relationship two-read on the live project. "
        "It binds trusted project path and workspace identity before and after, stays "
        "inside the measured 64KiB request/output and aggregate two-read budgets, and "
        "never walks Assets, reads file audio or keys.txt, supplies allow_root, writes "
        "tool state, or mints or spends a token. Physical source qualification stays "
        "unperformed. This is not write or recovery qualification, and it is not "
        "prepare_fmod_source_sync. Optional confirm_project_path must exactly equal "
        "the live project if supplied."
    ),
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def inspect_fmod_source_sync_official_audit(confirm_project_path: str | None = None) -> dict[str, Any]:
    try:
        from batchweaponiser.fmod.fmod_source_sync_official_audit import inspect_source_sync_official_audit
        adapter = get_fmod_adapter()
        _bound_audit_identity(adapter)
        return inspect_source_sync_official_audit(adapter, confirm_project_path=confirm_project_path)
    except Exception as exc:
        return error(exc)


@threaded_tool(
    title="Describe an FMOD parameter",
    description=(
        "Use this to resolve an existing ParameterPreset/GameParameter, including "
        "official studio.project.parameterType names, ranges and enumeration labels. "
        "It double-reads the live definition when available and attaches "
        "official_property_audit. read_qualified covers only official definition-property "
        "reads; writes_permitted, write_scope and recovery_scope stay closed. It is not a "
        "write grant, token, or CAS spend. Official enum member 0 is User, not "
        "UserContinuous. Labeled ranges follow the documented last-index rule unless the "
        "bound project identity evidences the official Examples stored-maximum convention. "
        "An unbound stored-maximum range stays partial/unknown and is not read-qualified. "
        "It never creates parameters."
    ),
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def describe_fmod_parameter(ref: str, max_consumers: int = 500) -> dict[str, Any]:
    try:
        return ok(**get_fmod_adapter().describe_parameter(ref, max_consumers=max_consumers))
    except Exception as exc:
        return error(exc)


@threaded_tool(
    title="Get the FMOD event-to-bank map",
    description=(
        "Use this when you need to know which bank each FMOD event is assigned "
        "to, read live from the project rather than from a generated events.json "
        "so it cannot be stale. The unassigned list is for review, not a defect "
        "count: nested events are referenced by their parent and need no bank of "
        "their own."
    ),
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def get_fmod_event_bank_map(limit: int = 5000) -> dict[str, Any]:
    try:
        return ok(**get_fmod_adapter().event_bank_map(limit=limit))
    except Exception as exc:
        return error(exc)


@threaded_tool(
    title="List FMOD events",
    description="Use this when you need the FMOD project's events with their paths.",
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def list_fmod_events(limit: int = 200, offset: int = 0, include_derived: bool = False) -> dict[str, Any]:
    try:
        return ok(
            **get_fmod_adapter().list_instances(
                "Event", limit=limit, offset=offset, include_derived=include_derived
            )
        )
    except Exception as exc:
        return error(exc)


@threaded_tool(
    title="List FMOD banks",
    description="Use this when you need the FMOD project's banks with their paths.",
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def list_fmod_banks(limit: int = 200, offset: int = 0, include_derived: bool = False) -> dict[str, Any]:
    try:
        return ok(
            **get_fmod_adapter().list_instances(
                "Bank", limit=limit, offset=offset, include_derived=include_derived
            )
        )
    except Exception as exc:
        return error(exc)


@threaded_tool(
    title="List FMOD parameters",
    description=(
        "Use this when you need the FMOD project's parameter presets, which are "
        "the project-scoped parameters events can reference."
    ),
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def list_fmod_parameters(limit: int = 200, offset: int = 0, include_derived: bool = False) -> dict[str, Any]:
    try:
        return ok(
            **get_fmod_adapter().list_instances(
                "ParameterPreset", limit=limit, offset=offset, include_derived=include_derived
            )
        )
    except Exception as exc:
        return error(exc)


@threaded_tool(
    title="List FMOD mixer buses",
    description=(
        "Use this when you need the FMOD project's mixer buses, for example to "
        "pick a routing target. Lists mixer groups of exactly that type by "
        "default: including derived types would add every event's internal mixer "
        "objects, which are not buses."
    ),
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    structured_output=True,
)
def list_fmod_buses(limit: int = 200, offset: int = 0, include_derived: bool = False) -> dict[str, Any]:
    try:
        return ok(
            **get_fmod_adapter().list_instances(
                "MixerGroup", limit=limit, offset=offset, include_derived=include_derived
            )
        )
    except Exception as exc:
        return error(exc)


# ---------------------------------------------------------------------------
# FMOD Studio bridge installation.
#
# The only tools in this server that write to an FMOD project's folder, and they
# write exactly one file: the reviewed bridge script. Each is a preview by
# default; the write needs a single-use token minted by that preview, and the
# caller has to echo the project path so a token can never be spent on a
# different project than the one it was reviewed against.
# ---------------------------------------------------------------------------

_BRIDGE_SCOPE_NOTE = (
    "scope='project' installs into <project>/Scripts, which a team sharing the "
    "project also gets. scope='user' installs into the per-user FMOD Scripts "
    "folder instead, which serves every project on this machine and writes "
    "nothing inside the project tree."
)


def _bridge_tool(action: str, **kwargs: Any) -> dict[str, Any]:
    from batchweaponiser.mcp.fmod_bridge_tools import (
        BridgeActionRefused,
        run_bridge_action,
    )

    try:
        return run_bridge_action(get_fmod_adapter(), action=action, **kwargs)
    except BridgeActionRefused as exc:
        return {"ok": False, "action": action, "refused": True, "error": str(exc), **exc.detail}
    except Exception as exc:
        return {"ok": False, "action": action, "refused": False, "error": str(exc)}


@threaded_tool(
    title="Install the FMOD MCP bridge",
    description=(
        "Use this to install the reviewed MCP bridge script into an FMOD project, "
        "which is what FMOD write support needs. Previews by default: call it with "
        "dry_run=True to get a report naming the one file it would write, every "
        "script already in the folder, any name or global collisions, and a "
        "single-use token. Then call it again with dry_run=False and that token. "
        "It never overwrites an existing file with different content -- use "
        "upgrade_fmod_bridge for that. " + _BRIDGE_SCOPE_NOTE
    ),
    annotations=ToolAnnotations(
        readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=True
    ),
    structured_output=True,
)
def install_fmod_bridge(
    confirm_project_path: str,
    scope: str = "project",
    dry_run: StrictBool = True,
    token: str | None = None,
) -> dict[str, Any]:
    return _bridge_tool(
        "install",
        confirm_project_path=confirm_project_path,
        scope=scope,
        dry_run=dry_run,
        token=token,
    )


@threaded_tool(
    title="Upgrade the FMOD MCP bridge",
    description=(
        "Use this to replace an already-installed MCP bridge script with the "
        "version packaged in this server, and to reload it. The old file is copied "
        "into the tool's state directory before it is replaced. When disk bytes "
        "and the live bridge match, stop at already_installed (no token or write). "
        "An unchanged file can still be reloaded to repair a stale runtime. "
        "Previews by default, same token flow as install."
    ),
    annotations=ToolAnnotations(
        readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=True
    ),
    structured_output=True,
)
def upgrade_fmod_bridge(
    confirm_project_path: str,
    scope: str = "project",
    dry_run: StrictBool = True,
    token: str | None = None,
) -> dict[str, Any]:
    return _bridge_tool(
        "upgrade",
        confirm_project_path=confirm_project_path,
        scope=scope,
        dry_run=dry_run,
        token=token,
    )


@threaded_tool(
    title="Uninstall the FMOD MCP bridge",
    description=(
        "Use this to remove the MCP bridge script from an FMOD project and unload "
        "it from the running Studio session. The file is copied into the tool's "
        "state directory first, so an edited copy is recoverable. Refuses while a "
        "plan session is open in the bridge. Previews by default, same token flow."
    ),
    annotations=ToolAnnotations(
        readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=True
    ),
    structured_output=True,
)
def uninstall_fmod_bridge(
    confirm_project_path: str,
    scope: str = "project",
    dry_run: StrictBool = True,
    token: str | None = None,
) -> dict[str, Any]:
    return _bridge_tool(
        "uninstall",
        confirm_project_path=confirm_project_path,
        scope=scope,
        dry_run=dry_run,
        token=token,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the BatchWeaponiser MCP server.")
    parser.add_argument(
        "--transport",
        choices=["stdio", "sse", "streamable-http"],
        default=os.environ.get("BATCHWEAPONISER_MCP_TRANSPORT", "stdio"),
    )
    args = parser.parse_args()
    try:
        if args.transport == "stdio":
            mcp.run("stdio")
        else:
            mcp.run(
                args.transport,
                host=os.environ.get("BATCHWEAPONISER_MCP_HOST", "127.0.0.1"),
                port=int(os.environ.get("BATCHWEAPONISER_MCP_PORT", "8000")),
            )
    finally:
        shutdown_services()


if __name__ == "__main__":
    main()
