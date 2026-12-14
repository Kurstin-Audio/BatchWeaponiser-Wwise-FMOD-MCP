"""First-class official authoring workflows for RTPC, State, and Switch.

These are not generic create_object / set_property wrappers. Authoring uses
ak.wwise.core.object.create with official types and parents,
ak.wwise.core.gameParameter.setRange, ak.wwise.core.object.set (@RTPC),
ak.wwise.core.object.setStateGroups / setStateProperties,
ak.wwise.core.object.setReference (SwitchGroupOrStateGroup,
DefaultSwitchOrState), and ak.wwise.core.switchContainer assignments.

No dedicated official customStates setter was found in this WAAPI set. Writing customStates is unimplemented; that is not a claim that Wwise officially does not support it.

Official curveShape values come from waapi_definitions.json. Runtime
sound-engine calls are a different contract: they are not project authoring,
are not Wwise undo, and do not persist as object first-state. RTPC runtime
values have no official getRTPCValue readback in this WAAPI set; State and
Switch runtime values can be read back with getState / getSwitch.
"""

from __future__ import annotations

from typing import Any, Mapping

from batchweaponiser.wwise.wwise_apply_authorization import (
    E_INVALID_ARGUMENT,
    E_RUNTIME_NOT_AUTHORING,
    E_TARGET_NOT_FOUND,
    WwiseApplyRefused,
)
from batchweaponiser.wwise.wwise_object_scope import resolve_existing

CURVE_SHAPES = frozenset({
    "Constant",
    "Linear",
    "Log3",
    "Log2",
    "Log1",
    "InvertedSCurve",
    "SCurve",
    "Exp1",
    "Exp2",
    "Exp3",
})
RANGE_CURVE_UPDATES = frozenset({"stretch", "preserveX"})
SWITCH_GROUP_REF = "SwitchGroupOrStateGroup"
SWITCH_DEFAULT_REF = "DefaultSwitchOrState"
DEFAULT_PARENTS = {
    "GameParameter": r"\Game Parameters\Default Work Unit",
    "StateGroup": r"\States\Default Work Unit",
    "SwitchGroup": r"\Switches\Default Work Unit",
    "SwitchContainer": r"\Containers\Default Work Unit",
}
CREATE_TYPES = frozenset(DEFAULT_PARENTS) | {"State", "Switch"}
RTPC_READ_FIELDS = ["id", "name", "type", "path", "@RTPC"]
RANGE_READ_FIELDS = ["id", "name", "type", "path", "@Min", "@Max", "Min", "Max"]
STATE_READ_FIELDS = ["id", "name", "type", "path", "stateGroups", "stateProperties", "customStates"]
SWITCH_REF_FIELDS = ["id", "name", "type", "path", "@" + SWITCH_GROUP_REF, "@" + SWITCH_DEFAULT_REF]


def _points(value: Any) -> list[dict[str, Any]]:
    points: list[dict[str, Any]] = []
    for item in value or []:
        if not isinstance(item, Mapping):
            continue
        if "x" not in item or "y" not in item:
            raise WwiseApplyRefused("Each RTPC curve point needs official x and y.", E_INVALID_ARGUMENT)
        shape = str(item.get("shape") or "Linear")
        if shape not in CURVE_SHAPES:
            raise WwiseApplyRefused(
                "Unsupported official curveShape: " + shape,
                E_INVALID_ARGUMENT,
                shape=shape,
                official_curve_shapes=sorted(CURVE_SHAPES),
            )
        points.append({"x": item["x"], "y": item["y"], "shape": shape})
    if len(points) < 2:
        raise WwiseApplyRefused("An official RTPC curve needs at least two points.", E_INVALID_ARGUMENT)
    return points


def _parent_id(parent: Any) -> str:
    if isinstance(parent, list):
        parent = parent[0] if parent else None
    if isinstance(parent, Mapping):
        return str(parent.get("id") or "")
    return str(parent or "").strip()


def _assignments_list(raw: Any) -> list[dict[str, Any]]:
    if isinstance(raw, list):
        items = raw
    elif isinstance(raw, Mapping):
        items = raw.get("return") or raw.get("assignments") or []
    else:
        items = []
    return [dict(item) for item in items if isinstance(item, Mapping)]


def _require_type(obj: Mapping[str, Any], allowed: set[str], *, label: str) -> None:
    actual = str(obj.get("type") or "")
    if actual not in allowed:
        raise WwiseApplyRefused(
            label + " requires official type " + " or ".join(sorted(allowed)) + ", not " + (actual or "unknown") + ".",
            E_INVALID_ARGUMENT,
            type=actual,
        )


def _resolve_parent(service: Any, data: Mapping[str, Any], object_type: str) -> dict[str, Any]:
    explicit = str(data.get("parent") or "").strip()
    default = DEFAULT_PARENTS.get(object_type)
    ref = explicit or default or ""
    if not ref:
        raise WwiseApplyRefused(
            "Creating a " + object_type + " requires an official parent.",
            E_TARGET_NOT_FOUND,
            object_type=object_type,
        )
    return resolve_existing(service, ref, label=object_type + " parent")


def _conflict(data: Mapping[str, Any]) -> str:
    value = str(data.get("on_name_conflict") or data.get("onNameConflict") or "fail")
    if value not in {"fail", "rename", "replace", "merge"}:
        raise WwiseApplyRefused("onNameConflict must be fail, rename, replace, or merge.", E_INVALID_ARGUMENT)
    return value


def admit_create_authoring_object(service: Any, data: Mapping[str, Any], *, object_type: str) -> dict[str, Any]:
    if object_type not in CREATE_TYPES:
        raise WwiseApplyRefused("Unsupported official authoring type: " + object_type, E_INVALID_ARGUMENT)
    name = str(data.get("name") or "").strip()
    if not name:
        raise WwiseApplyRefused("A name is required to create a " + object_type + ".", E_INVALID_ARGUMENT)
    parent = _resolve_parent(service, data, object_type)
    children = [str(item).strip() for item in (data.get("states") or data.get("switches") or []) if str(item).strip()]
    if children and object_type not in {"StateGroup", "SwitchGroup"}:
        raise WwiseApplyRefused("Child state/switch names are only valid on a group.", E_INVALID_ARGUMENT)
    child_type = "State" if object_type == "StateGroup" else ("Switch" if object_type == "SwitchGroup" else "")
    return {
        "object_type": object_type,
        "name": name,
        "parent": dict(parent),
        "on_name_conflict": _conflict(data),
        "children": children,
        "child_type": child_type,
        "min": data.get("min"),
        "max": data.get("max"),
        "on_curve_update": str(data.get("on_curve_update") or data.get("onCurveUpdate") or "stretch"),
        "initial_value": data.get("initial_value") if data.get("initial_value") is not None else data.get("InitialValue"),
        "waapi": "ak.wwise.core.object.create",
        "scope": "authoring",
    }


def apply_create_authoring_object(service: Any, admission: Mapping[str, Any]) -> dict[str, Any]:
    created = service.create_object(
        admission["parent"]["id"],
        str(admission["object_type"]),
        str(admission["name"]),
        admission["on_name_conflict"],
    )
    official = service.get_object(str(created["id"]), ["id", "name", "type", "path", "parent"]) or dict(created)
    children = []
    for child_name in admission.get("children") or []:
        child = service.create_object(
            official["id"],
            str(admission["child_type"]),
            child_name,
            admission["on_name_conflict"],
        )
        children.append(service.get_object(str(child["id"]), ["id", "name", "type", "path", "parent"]) or dict(child))
    range_result = None
    if admission.get("object_type") == "GameParameter" and admission.get("min") is not None and admission.get("max") is not None:
        update = str(admission.get("on_curve_update") or "stretch")
        if update not in RANGE_CURVE_UPDATES:
            raise WwiseApplyRefused("onCurveUpdate must be official stretch or preserveX.", E_INVALID_ARGUMENT)
        service.call(
            "ak.wwise.core.gameParameter.setRange",
            {"object": official["id"], "min": float(admission["min"]), "max": float(admission["max"]), "onCurveUpdate": update},
        )
        range_result = service.get_object(str(official["id"]), RANGE_READ_FIELDS)
    if admission.get("object_type") == "GameParameter" and admission.get("initial_value") is not None:
        service.call(
            "ak.wwise.core.object.setProperty",
            {"object": official["id"], "property": "InitialValue", "value": admission["initial_value"]},
        )
        official = service.get_object(str(official["id"]), RANGE_READ_FIELDS + ["@InitialValue"]) or official
    return {
        "official": official,
        "children": children,
        "range": range_result,
        "waapi": "ak.wwise.core.object.create",
        "scope": "authoring",
    }


def admit_set_game_parameter_range(service: Any, data: Mapping[str, Any]) -> dict[str, Any]:
    target = resolve_existing(service, str(data.get("object") or data.get("game_parameter") or ""), label="Game Parameter")
    _require_type(target, {"GameParameter"}, label="set_game_parameter_range")
    try:
        minimum = float(data.get("min"))
        maximum = float(data.get("max"))
    except (TypeError, ValueError) as exc:
        raise WwiseApplyRefused("min and max must be numbers.", E_INVALID_ARGUMENT) from exc
    update = str(data.get("on_curve_update") or data.get("onCurveUpdate") or "").strip()
    if update not in RANGE_CURVE_UPDATES:
        raise WwiseApplyRefused(
            "onCurveUpdate must be official stretch or preserveX.",
            E_INVALID_ARGUMENT,
            on_curve_update=update,
        )
    first = service.get_object(str(target["id"]), RANGE_READ_FIELDS) or dict(target)
    return {
        "args": {"object": target["id"], "min": minimum, "max": maximum, "onCurveUpdate": update},
        "target": dict(target),
        "first_state": first,
        "waapi": "ak.wwise.core.gameParameter.setRange",
        "scope": "authoring",
        "undo_scope": "game_parameter_range_and_dependent_curves",
    }


def apply_set_game_parameter_range(service: Any, admission: Mapping[str, Any]) -> dict[str, Any]:
    service.call("ak.wwise.core.gameParameter.setRange", dict(admission["args"]))
    official = service.get_object(str(admission["args"]["object"]), RANGE_READ_FIELDS)
    return {
        "official": official,
        "first_state": admission.get("first_state"),
        "waapi": "ak.wwise.core.gameParameter.setRange",
        "scope": "authoring",
    }


def admit_set_object_rtpc(service: Any, data: Mapping[str, Any]) -> dict[str, Any]:
    owner = resolve_existing(service, str(data.get("object") or data.get("target") or ""), label="RTPC owner")
    property_name = str(data.get("property") or data.get("property_name") or data.get("PropertyName") or "").strip()
    if not property_name:
        raise WwiseApplyRefused("set_object_rtpc requires an official property name.", E_INVALID_ARGUMENT)
    control = data.get("control_input") or data.get("ControlInput") or data.get("game_parameter")
    if isinstance(control, Mapping):
        control_arg = dict(control)
    else:
        existing = resolve_existing(service, str(control or ""), label="RTPC ControlInput")
        control_arg = existing["id"]
    points = _points(data.get("points") or data.get("curve") or data.get("curve_points"))
    first = service.get_object(str(owner["id"]), RTPC_READ_FIELDS) or dict(owner)
    return {
        "args": {
            "objects": [
                {
                    "object": owner["id"],
                    "@RTPC": [
                        {
                            "type": "RTPC",
                            "name": str(data.get("name") or ""),
                            "@PropertyName": property_name,
                            "@ControlInput": control_arg,
                            "@Curve": {"type": "Curve", "points": points},
                        }
                    ],
                }
            ]
        },
        "owner": dict(owner),
        "first_state": first,
        "waapi": "ak.wwise.core.object.set",
        "scope": "authoring",
        "undo_scope": "object_rtpc_list",
    }


def apply_set_object_rtpc(service: Any, admission: Mapping[str, Any]) -> dict[str, Any]:
    result = service.call("ak.wwise.core.object.set", dict(admission["args"])) or {}
    official = service.get_object(str((admission.get("owner") or {}).get("id") or ""), RTPC_READ_FIELDS)
    return {
        "official_result": result,
        "official": official,
        "first_state": admission.get("first_state"),
        "waapi": "ak.wwise.core.object.set",
        "scope": "authoring",
        "accessor": "@RTPC",
    }


def admit_set_state_groups(service: Any, data: Mapping[str, Any]) -> dict[str, Any]:
    owner = resolve_existing(service, str(data.get("object") or data.get("target") or ""), label="state-group owner")
    raw_groups = data.get("state_groups") if "state_groups" in data else data.get("stateGroups")
    if raw_groups is None:
        raise WwiseApplyRefused("set_state_groups requires official state_groups, which may be an empty list.", E_INVALID_ARGUMENT)
    if isinstance(raw_groups, (str, Mapping)):
        raw_groups = [raw_groups]
    groups = []
    for item in raw_groups:
        ref = item if isinstance(item, str) else str((item or {}).get("id") or (item or {}).get("path") or "")
        resolved = resolve_existing(service, ref, label="State Group")
        _require_type(resolved, {"StateGroup"}, label="set_state_groups")
        groups.append(resolved)
    first = service.get_object(str(owner["id"]), STATE_READ_FIELDS) or dict(owner)
    return {
        "args": {"object": owner["id"], "stateGroups": [item["id"] for item in groups]},
        "owner": dict(owner),
        "groups": groups,
        "first_state": first,
        "waapi": "ak.wwise.core.object.setStateGroups",
        "scope": "authoring",
        "note": "Official setStateGroups replaces any previously associated State Groups.",
    }


def apply_set_state_groups(service: Any, admission: Mapping[str, Any]) -> dict[str, Any]:
    service.call("ak.wwise.core.object.setStateGroups", dict(admission["args"]))
    official = service.get_object(str(admission["args"]["object"]), STATE_READ_FIELDS)
    return {"official": official, "groups": admission.get("groups"), "first_state": admission.get("first_state"), "waapi": "ak.wwise.core.object.setStateGroups", "scope": "authoring"}


def admit_set_state_properties(service: Any, data: Mapping[str, Any]) -> dict[str, Any]:
    owner = resolve_existing(service, str(data.get("object") or data.get("target") or ""), label="state-property owner")
    raw = data.get("state_properties") or data.get("stateProperties") or []
    if isinstance(raw, str):
        raw = [raw]
    names = [str(item).strip() for item in raw if str(item or "").strip()]
    if not names:
        raise WwiseApplyRefused("set_state_properties requires official property names.", E_INVALID_ARGUMENT)
    first = service.get_object(str(owner["id"]), STATE_READ_FIELDS) or dict(owner)
    return {
        "args": {"object": owner["id"], "stateProperties": names},
        "owner": dict(owner),
        "first_state": first,
        "waapi": "ak.wwise.core.object.setStateProperties",
        "scope": "authoring",
        "note": "Official setStateProperties replaces any previous state properties, including defaults.",
    }


def apply_set_state_properties(service: Any, admission: Mapping[str, Any]) -> dict[str, Any]:
    service.call("ak.wwise.core.object.setStateProperties", dict(admission["args"]))
    official = service.get_object(str(admission["args"]["object"]), STATE_READ_FIELDS)
    return {"official": official, "state_properties": admission["args"]["stateProperties"], "first_state": admission.get("first_state"), "waapi": "ak.wwise.core.object.setStateProperties", "scope": "authoring"}


def admit_set_switch_container_group(service: Any, data: Mapping[str, Any]) -> dict[str, Any]:
    container = resolve_existing(service, str(data.get("object") or data.get("switch_container") or ""), label="Switch Container")
    _require_type(container, {"SwitchContainer"}, label="set_switch_container_group")
    group = resolve_existing(service, str(data.get("group") or data.get("switch_group") or data.get("state_group") or ""), label="Switch or State Group")
    _require_type(group, {"SwitchGroup", "StateGroup"}, label="set_switch_container_group")
    default_ref = data.get("default") or data.get("default_switch") or data.get("default_state")
    first = service.get_object(str(container["id"]), SWITCH_REF_FIELDS) or dict(container)
    refs = {SWITCH_GROUP_REF: group}
    if default_ref:
        refs[SWITCH_DEFAULT_REF] = resolve_existing(service, str(default_ref), label="default Switch or State")
    return {
        "container": dict(container),
        "references": {key: dict(value) for key, value in refs.items()},
        "first_state": first,
        "waapi": "ak.wwise.core.object.setReference",
        "scope": "authoring",
    }


def apply_set_switch_container_group(service: Any, admission: Mapping[str, Any]) -> dict[str, Any]:
    container_id = str((admission.get("container") or {}).get("id") or "")
    official_refs = {}
    for name, obj in (admission.get("references") or {}).items():
        service.call(
            "ak.wwise.core.object.setReference",
            {"object": container_id, "reference": name, "value": obj["id"]},
        )
        official_refs[name] = obj
    official = service.get_object(container_id, SWITCH_REF_FIELDS)
    return {
        "official": official,
        "references": official_refs,
        "first_state": admission.get("first_state"),
        "waapi": "ak.wwise.core.object.setReference",
        "scope": "authoring",
    }


def admit_switch_assignment(service: Any, data: Mapping[str, Any], *, remove: bool = False) -> dict[str, Any]:
    child = resolve_existing(service, str(data.get("child") or data.get("object") or ""), label="Switch Container child")
    state = resolve_existing(service, str(data.get("state_or_switch") or data.get("state") or data.get("switch") or ""), label="State or Switch")
    container_ref = str(data.get("switch_container") or data.get("container") or "").strip()
    if container_ref:
        container = resolve_existing(service, container_ref, label="Switch Container")
    else:
        detailed = service.get_object(str(child["id"]), ["id", "name", "type", "path", "parent"]) or child
        parent = detailed.get("parent")
        container_id = _parent_id(parent)
        if not container_id:
            raise WwiseApplyRefused("The child has no official parent Switch Container.", E_TARGET_NOT_FOUND)
        container = resolve_existing(service, str(container_id), label="Switch Container")
    _require_type(container, {"SwitchContainer"}, label="Switch Container assignment")
    first = service.call("ak.wwise.core.switchContainer.getAssignments", {"id": container["id"]}) or {}
    return {
        "args": {"child": child["id"], "stateOrSwitch": state["id"]},
        "child": dict(child),
        "state_or_switch": dict(state),
        "container": dict(container),
        "container_id": str(container["id"]),
        "first_state": _assignments_list(first),
        "waapi": "ak.wwise.core.switchContainer.removeAssignment" if remove else "ak.wwise.core.switchContainer.addAssignment",
        "scope": "authoring",
    }


def apply_switch_assignment(service: Any, admission: Mapping[str, Any]) -> dict[str, Any]:
    service.call(str(admission["waapi"]), dict(admission["args"]))
    raw = service.call("ak.wwise.core.switchContainer.getAssignments", {"id": admission["container_id"]}) or {}
    container = admission.get("container") or {"id": admission.get("container_id")}
    return {
        "official": dict(container),
        "assignments": _assignments_list(raw),
        "first_state": admission.get("first_state"),
        "waapi": admission.get("waapi"),
        "scope": "authoring",
        "container": container,
    }



def _is_guid(value: str) -> bool:
    text = str(value or '').strip()
    return text.startswith('{') and text.endswith('}') and len(text) >= 38


def _is_path(value: str) -> bool:
    return str(value or '').startswith(chr(92))


def _is_unique_name(value: str) -> bool:
    import re
    return bool(re.fullmatch(r'[A-Za-z_]+[A-Za-z_0-9()]*', str(value or '')))


def _is_short_id(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return 0 <= value <= 0xFFFFFFFF
    text = str(value or '').strip()
    if not text:
        return False
    try:
        number = int(text, 0) if text.lower().startswith('0x') else int(text)
    except ValueError:
        return False
    return 0 <= number <= 0xFFFFFFFF


def _as_short_id(value: Any) -> int:
    if isinstance(value, int) and not isinstance(value, bool):
        return int(value)
    text = str(value or '').strip()
    return int(text, 0) if text.lower().startswith('0x') else int(text)


def _resolve_short_id(service: Any, short_id: int, object_type: str) -> dict[str, Any] | None:
    """Resolve a Short ID to an official object for get* objectArg.

    Official getState/getSwitch use objectArg (GUID, unique qualified name, or
    path). Live Console rejected Global:<shortId> as unknown for StateGroup and
    SwitchGroup. This lookup uses a bounded official from ofType + range query,
    not from search. If the object is not in that window, return None.
    """
    if service is None or not object_type:
        return None
    raw = service.call(
        'ak.wwise.core.object.get',
        {
            'from': {'ofType': [object_type]},
            'transform': [{'range': [0, 201]}],
            'options': {'return': ['id', 'name', 'path', 'shortId', 'type']},
        },
    ) or {}
    rows = [item for item in (raw.get('return') or []) if isinstance(item, dict)]
    matches = []
    for item in rows:
        if item.get('shortId') is None:
            continue
        try:
            if int(item['shortId']) == int(short_id):
                matches.append(item)
        except (TypeError, ValueError):
            continue
    if len(matches) == 1 and matches[0].get('id'):
        return matches[0]
    return None


def _resolve_unique_name(service: Any, name: str, object_type: str) -> dict[str, Any] | None:
    """Resolve an official unique name for get* objectArg.

    Official uniqueQualifiedName is type:name for types with globally unique
    names, or Global:shortId. This lookup uses a bounded official from ofType
    plus range query, not from search. If the name is missing or not unique in
    that window, return None rather than guessing.
    """
    text = str(name or '').strip()
    if service is None or not object_type or not text:
        return None
    raw = service.call(
        'ak.wwise.core.object.get',
        {
            'from': {'ofType': [object_type]},
            'transform': [{'range': [0, 201]}],
            'options': {'return': ['id', 'name', 'path', 'shortId', 'type']},
        },
    ) or {}
    rows = [item for item in (raw.get('return') or []) if isinstance(item, dict)]
    matches = [item for item in rows if str(item.get('name') or '') == text]
    if len(matches) == 1 and matches[0].get('id'):
        return matches[0]
    return None


def _argument_form(value: Any) -> str:
    if _is_guid(str(value or '').strip()):
        return 'guid'
    if _is_short_id(value):
        return 'short_id'
    if _is_path(str(value or '')):
        return 'path'
    if ':' in str(value or ''):
        return 'unique_qualified_name'
    if _is_unique_name(str(value or '').strip()):
        return 'unique_name'
    return 'unknown'


def _sound_engine_and_readback(value: Any, *, qualified_type: str, service: Any | None = None, label: str = 'object', need_object_arg_readback: bool = True) -> tuple[Any, str, str]:
    """Split official set vs get argument forms.

    set* uses soundEngineObjectArg: unique name, GUID, or Short ID.
    get* uses objectArg: GUID, unique qualified name, or path.
    A Short ID is a uint32, not a unique name; official uniqueQualifiedName
    may use Global:shortId.
    """
    if value is None or str(value).strip() == '':
        return '', '', 'unknown'
    if _is_short_id(value) and not _is_guid(str(value).strip()) and not _is_unique_name(str(value).strip()):
        short_id = _as_short_id(value)
        if not need_object_arg_readback:
            return short_id, '', 'short_id'
        resolved = _resolve_short_id(service, short_id, qualified_type)
        if resolved and resolved.get('id'):
            return short_id, str(resolved['id']), 'short_id'
        raise WwiseApplyRefused(
            'Short ID is official for sound-engine set APIs, but official getState/getSwitch objectArg does not accept Global:<shortId> for this type. Provide a GUID, path, or unique qualified name, or ensure the object is visible in a bounded ofType query so the product can resolve a GUID for official get.',
            E_INVALID_ARGUMENT,
            value=short_id,
            object_type=qualified_type,
        )
    text = str(value or '').strip()
    form = _argument_form(text)
    if service is not None and (_is_path(text) or _is_guid(text) or ':' in text):
        obj = service.get_object(text, ['id', 'name', 'path', 'shortId'])
        if obj and obj.get('id'):
            guid = str(obj['id'])
            return guid, guid, 'guid'
    if _is_guid(text):
        return text, text, 'guid'
    if _is_path(text):
        raise WwiseApplyRefused(
            'A path cannot be sent to sound-engine set APIs; provide a name, GUID, or Short ID, or resolve the object first.',
            E_INVALID_ARGUMENT,
            value=text,
        )
    if ':' in text:
        name = text.split(':', 1)[1]
        if _is_short_id(name) and not _is_unique_name(name):
            short_id = _as_short_id(name)
            resolved = _resolve_short_id(service, short_id, qualified_type)
            if resolved and resolved.get('id'):
                return short_id, str(resolved['id']), 'short_id'
            raise WwiseApplyRefused(
                'Short ID is official for sound-engine set APIs, but official getState/getSwitch objectArg does not accept Global:<shortId> for this type.',
                E_INVALID_ARGUMENT,
                value=short_id,
                object_type=qualified_type,
            )
        if not _is_unique_name(name):
            raise WwiseApplyRefused('Invalid official unique name derived from uniqueQualifiedName.', E_INVALID_ARGUMENT, value=text)
        return name, text, 'unique_name'
    if not _is_unique_name(text):
        raise WwiseApplyRefused('Runtime set arguments must be an official unique name, GUID, or Short ID.', E_INVALID_ARGUMENT, value=text)
    readback = qualified_type + ':' + text
    if need_object_arg_readback and service is not None:
        resolved = _resolve_unique_name(service, text, qualified_type)
        if resolved and resolved.get('id'):
            readback = str(resolved['id'])
    return text, readback, 'unique_name'


def _runtime_object(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, Mapping):
        return None
    obj = raw
    nested = raw.get('return')
    if 'id' not in obj and 'name' not in obj and isinstance(nested, Mapping):
        obj = nested
    if not (obj.get('id') or obj.get('name') or obj.get('shortId') is not None):
        return None
    out = {}
    if obj.get('id'):
        out['id'] = obj.get('id')
    if obj.get('name'):
        out['name'] = obj.get('name')
    if obj.get('shortId') is not None:
        out['shortId'] = obj.get('shortId')
    if obj.get('path'):
        out['path'] = obj.get('path')
    return out


def _same_runtime_object(first: Mapping[str, Any] | None, later: Mapping[str, Any] | None) -> bool:
    if not first or not later:
        return False
    if first.get('id') and later.get('id'):
        return str(first['id']).lower() == str(later['id']).lower()
    if first.get('shortId') is not None and later.get('shortId') is not None:
        return int(first['shortId']) == int(later['shortId'])
    if first.get('name') and later.get('name'):
        return str(first['name']) == str(later['name'])
    return False


def _expected_runtime_object(value: Any, object_type: str, service: Any | None) -> dict[str, Any] | None:
    if _is_guid(str(value or '').strip()):
        return {'id': str(value).strip()}
    if _is_short_id(value) and service is not None:
        return _resolve_short_id(service, _as_short_id(value), object_type)
    text = str(value or '').strip()
    if _is_unique_name(text) and service is not None:
        return _resolve_unique_name(service, text, object_type)
    if _is_unique_name(text):
        return {'name': text}
    return None


def _matches_requested_state(readback: Mapping[str, Any] | None, requested: Any, expected: Mapping[str, Any] | None = None) -> bool:
    if not readback:
        return False
    if expected:
        if expected.get('id') and readback.get('id') and str(expected['id']).lower() == str(readback['id']).lower():
            return True
        if expected.get('name') and readback.get('name') and str(expected['name']) == str(readback['name']):
            return True
        if expected.get('shortId') is not None and readback.get('shortId') is not None:
            try:
                if int(expected['shortId']) == int(readback['shortId']):
                    return True
            except (TypeError, ValueError):
                pass
    if _is_guid(str(requested or '').strip()) and readback.get('id'):
        return str(readback['id']).lower() == str(requested).strip().lower()
    if _is_short_id(requested) and readback.get('shortId') is not None:
        return int(readback['shortId']) == _as_short_id(requested)
    if readback.get('name') and not _is_guid(str(requested or '').strip()) and not _is_short_id(requested):
        text = str(requested or '').strip()
        name = text.split(':', 1)[1] if ':' in text else text
        return str(readback['name']) == name
    if readback.get('id') and str(requested or '').strip() and not _is_short_id(requested):
        return str(readback['id']).lower() == str(requested).strip().lower()
    return False


def _restore_set_args(admission: Mapping[str, Any], first_state: Mapping[str, Any]) -> dict[str, Any] | None:
    current = first_state.get('id') or first_state.get('name')
    if current in (None, ''):
        return None
    args = dict(admission.get('args') or {})
    if admission.get('readback') == 'ak.soundengine.getState':
        args['state'] = current
        return args
    if admission.get('readback') == 'ak.soundengine.getSwitch':
        args['switchState'] = current
        return args
    return None


def admit_runtime_setting(data: Mapping[str, Any], *, kind: str, service: Any | None = None) -> dict[str, Any]:
    leave_runtime = data.get('leave_runtime') is True
    if kind == 'rtpc':
        raw = data.get('rtpc') if data.get('rtpc') not in (None, '') else (data.get('game_parameter') or data.get('object'))
        rtpc, _rtpc_get, form = _sound_engine_and_readback(raw, qualified_type='GameParameter', service=service, label='RTPC', need_object_arg_readback=False)
        if not rtpc and rtpc != 0 or data.get('value') is None:
            if raw in (None, '') or data.get('value') is None:
                raise WwiseApplyRefused('Runtime RTPC requires rtpc and value.', E_INVALID_ARGUMENT)
        args: dict[str, Any] = {'rtpc': rtpc, 'value': data.get('value')}
        if data.get('game_object') is not None:
            args['gameObject'] = data.get('game_object')
        return {
            'args': args,
            'waapi': 'ak.soundengine.setRTPCValue',
            'scope': 'runtime',
            'undo_scope': 'none',
            'official_value_readback': False,
            'first_state_available': False,
            'recovery': 'unavailable_no_official_get',
            'set_argument_form': form,
            'leave_runtime': leave_runtime,
            'note': 'Runtime RTPC is not project authoring and has no official getRTPCValue in this WAAPI set. The product does not invent a value readback or claim first-state recovery. setRTPCValue uses soundEngineObjectArg (name, GUID, or Short ID).',
        }
    if kind == 'reset_rtpc':
        raw = data.get('rtpc') if data.get('rtpc') not in (None, '') else (data.get('game_parameter') or data.get('object'))
        rtpc, _rtpc_get, form = _sound_engine_and_readback(raw, qualified_type='GameParameter', service=service, label='RTPC', need_object_arg_readback=False)
        if not rtpc and rtpc != 0:
            raise WwiseApplyRefused('Runtime RTPC reset requires rtpc.', E_INVALID_ARGUMENT)
        args = {'rtpc': rtpc}
        if data.get('game_object') is not None:
            args['gameObject'] = data.get('game_object')
        return {
            'args': args,
            'waapi': 'ak.soundengine.resetRTPCValue',
            'scope': 'runtime',
            'undo_scope': 'none',
            'official_value_readback': False,
            'first_state_available': False,
            'recovery': 'unavailable_no_official_get',
            'set_argument_form': form,
            'leave_runtime': leave_runtime,
            'note': 'Runtime RTPC reset has no official getRTPCValue. resetRTPCValue is accepted as a session call only; first state and recovery are unverified and must not be claimed complete.',
        }
    if kind == 'state':
        group, group_get, group_form = _sound_engine_and_readback(data.get('state_group') if data.get('state_group') not in (None, '') else data.get('stateGroup'), qualified_type='StateGroup', service=service, label='State Group')
        state, _state_get, state_form = _sound_engine_and_readback(data.get('state'), qualified_type='State', service=service, label='State')
        expected_readback = _expected_runtime_object(data.get('state'), 'State', service)
        if (not group and group != 0) or (not state and state != 0):
            raise WwiseApplyRefused('Runtime state requires state_group and state as official soundEngineObjectArg (name, GUID, or Short ID).', E_INVALID_ARGUMENT)
        return {
            'args': {'stateGroup': group, 'state': state},
            'readback_args': {'stateGroup': group_get},
            'waapi': 'ak.soundengine.setState',
            'scope': 'runtime',
            'undo_scope': 'none',
            'readback': 'ak.soundengine.getState',
            'official_value_readback': True,
            'set_argument_form': {'state_group': group_form, 'state': state_form},
            'expected_readback': expected_readback,
            'leave_runtime': leave_runtime,
            'note': 'Official getState may lag briefly after setState and uses objectArg (GUID, unique qualified name, or path), not the setState soundEngineObjectArg form. This is a sound-engine session setting, not project authoring or Wwise undo. Unless leave_runtime is true, the product restores the official first get and confirms it.',
        }
    if kind == 'switch':
        group, group_get, group_form = _sound_engine_and_readback(data.get('switch_group') if data.get('switch_group') not in (None, '') else data.get('switchGroup'), qualified_type='SwitchGroup', service=service, label='Switch Group')
        switch, _switch_get, switch_form = _sound_engine_and_readback(data.get('switch') if data.get('switch') not in (None, '') else data.get('switchState'), qualified_type='Switch', service=service, label='Switch')
        expected_readback = _expected_runtime_object(data.get('switch') if data.get('switch') not in (None, '') else data.get('switchState'), 'Switch', service)
        if (not group and group != 0) or (not switch and switch != 0):
            raise WwiseApplyRefused('Runtime switch requires switch_group and switch as official soundEngineObjectArg (name, GUID, or Short ID).', E_INVALID_ARGUMENT)
        args = {'switchGroup': group, 'switchState': switch}
        readback_args = {'switchGroup': group_get}
        if data.get('game_object') is not None:
            args['gameObject'] = data.get('game_object')
            readback_args['gameObject'] = data.get('game_object')
        return {
            'args': args,
            'readback_args': readback_args,
            'waapi': 'ak.soundengine.setSwitch',
            'scope': 'runtime',
            'undo_scope': 'none',
            'readback': 'ak.soundengine.getSwitch',
            'official_value_readback': True,
            'set_argument_form': {'switch_group': group_form, 'switch': switch_form},
            'expected_readback': expected_readback,
            'leave_runtime': leave_runtime,
            'note': 'This is a sound-engine session setting, not project authoring, and is not Wwise undo. getSwitch uses objectArg; setSwitch uses soundEngineObjectArg. Unless leave_runtime is true, the product restores the official first get and confirms it.',
        }
    raise WwiseApplyRefused('Unknown runtime setting kind.', E_RUNTIME_NOT_AUTHORING, kind=kind)




RUNTIME_GET_POLL_TIMEOUT_SEC = 0.1
RUNTIME_GET_POLL_STEP_SEC = 0.01


def _poll_runtime_readback(
    service: Any,
    get_uri: str,
    get_args: Mapping[str, Any],
    accept,
    *,
    timeout_sec: float = RUNTIME_GET_POLL_TIMEOUT_SEC,
    step_sec: float = RUNTIME_GET_POLL_STEP_SEC,
) -> tuple[Any, dict[str, Any] | None, int]:
    """Poll official getState/getSwitch until accept() or a short timeout.

    Official documentation says getState may lag after setState by no more
    than 10ms. Live Console readback at 0ms was still the previous value and
    became current at 10ms; a single 10ms sleep raced. This bounded poll
    stays within 100ms and does not invent a get API.
    """
    import time

    raw = service.call(get_uri, dict(get_args))
    obj = _runtime_object(raw)
    attempts = 1
    deadline = time.monotonic() + timeout_sec
    while not accept(obj, raw) and time.monotonic() < deadline:
        time.sleep(step_sec)
        raw = service.call(get_uri, dict(get_args))
        obj = _runtime_object(raw)
        attempts += 1
    return raw, obj, attempts


def _unset_restore_args(admission: Mapping[str, Any], args: Mapping[str, Any]) -> dict[str, Any] | None:
    """Restore an officially empty first get to the built-in None state when it exists."""
    restore_args = dict(args)
    if admission.get("readback") == "ak.soundengine.getState":
        restore_args["state"] = "None"
        return restore_args
    return None


def apply_runtime_setting(service: Any, admission: Mapping[str, Any]) -> dict[str, Any]:
    import time

    details: dict[str, Any] = {
        'waapi': admission.get('waapi'),
        'scope': 'runtime',
        'undo_scope': 'none',
        'official_value_readback': bool(admission.get('official_value_readback')),
        'set_argument_form': admission.get('set_argument_form'),
        'note': admission.get('note'),
        'acceptance': 'console_api',
        'heard_audio': False,
        'leave_runtime': bool(admission.get('leave_runtime')),
        'first_state_available': False,
        'recovery_confirmed': False,
        'recovery': admission.get('recovery') or 'not_attempted',
    }
    args = dict(admission.get('args') or {})
    get_args = dict(admission.get('readback_args') or {})
    registered_game_object = False
    if str(admission.get('waapi') or '') in {'ak.soundengine.setSwitch', 'ak.soundengine.getSwitch', 'ak.soundengine.setRTPCValue', 'ak.soundengine.resetRTPCValue'} and args.get('gameObject') is None and admission.get('readback') == 'ak.soundengine.getSwitch':
        args['gameObject'] = DEFAULT_RUNTIME_GAME_OBJECT
        get_args['gameObject'] = DEFAULT_RUNTIME_GAME_OBJECT
    if args.get('gameObject') is not None:
        try:
            service.call(
                'ak.soundengine.registerGameObj',
                {'gameObject': args['gameObject'], 'name': DEFAULT_RUNTIME_GAME_OBJECT_NAME},
            )
            registered_game_object = True
            details['game_object'] = args['gameObject']
        except Exception as exc:
            details['game_object_register_error'] = str(exc)

    def _unregister() -> None:
        if not registered_game_object or admission.get('leave_runtime') is True:
            return
        try:
            service.call('ak.soundengine.unregisterGameObj', {'gameObject': args['gameObject']})
        except Exception as exc:
            details['game_object_unregister_error'] = str(exc)

    try:
        if not admission.get('official_value_readback'):
            service.call(str(admission['waapi']), args)
            details['first_state'] = None
            details['official_readback'] = None
            details['recovery'] = 'unavailable_no_official_get'
            details['recovery_confirmed'] = False
            details['contract_complete'] = False
            return details

        get_uri = str(admission['readback'])
        first_raw = service.call(get_uri, get_args)
        first = _runtime_object(first_raw)
        details['first_state'] = first
        details['first_state_official'] = first_raw
        # An official empty return on a new State Group is a successful get of
        # an unset value, not a missing object. Live Console returned {return:{}}
        # for GUID, path, and uniqueQualifiedName before the first setState.
        details['first_state_available'] = True
        details['first_state_unset'] = first is None
        requested = (admission.get('args') or {}).get('state')
        if admission.get('readback') == 'ak.soundengine.getSwitch':
            requested = (admission.get('args') or {}).get('switchState')

        def _restore_if_needed() -> None:
            if admission.get('leave_runtime') is True:
                details['recovery'] = 'left_in_session'
                details['recovery_confirmed'] = False
                return
            if first:
                restore_args = _restore_set_args({**admission, 'args': args}, first)
                def _restored(obj, raw):
                    return _same_runtime_object(first, obj)
            else:
                restore_args = _unset_restore_args(admission, args)
                def _restored(obj, raw):
                    return bool(obj) and str(obj.get('name') or '') == 'None'
            if not restore_args:
                details['recovery'] = 'first_state_unusable'
                details['recovery_confirmed'] = False
                return
            details['restore_args'] = restore_args
            service.call(str(admission['waapi']), restore_args)
            confirmed_raw, confirmed, attempts = _poll_runtime_readback(service, get_uri, get_args, _restored)
            details['restore_poll_attempts'] = attempts
            details['restored_readback'] = confirmed
            details['restored_official'] = confirmed_raw
            details['recovery_confirmed'] = bool(_restored(confirmed, confirmed_raw))
            details['recovery'] = 'restored' if details['recovery_confirmed'] else 'restore_unconfirmed'

        service.call(str(admission['waapi']), args)
        after_raw, after, attempts = _poll_runtime_readback(
            service,
            get_uri,
            get_args,
            lambda obj, raw: _matches_requested_state(obj, requested, admission.get('expected_readback')),
        )
        details['readback_poll_attempts'] = attempts
        details['official_readback'] = after
        details['official_readback_raw'] = after_raw
        details['set_confirmed'] = _matches_requested_state(after, requested, admission.get('expected_readback'))
        _restore_if_needed()
        details['contract_complete'] = bool(details.get('set_confirmed')) and (
            details.get('recovery') == 'left_in_session' or bool(details.get('recovery_confirmed'))
        )
        return details
    except Exception:
        try:
            if '_restore_if_needed' in locals():
                _restore_if_needed()
        except Exception as restore_exc:
            details['restore_error'] = str(restore_exc)
            if not details.get('recovery'):
                details['recovery'] = 'restore_failed'
        raise
    finally:
        _unregister()



DEFAULT_RUNTIME_GAME_OBJECT = 1464681296
DEFAULT_RUNTIME_GAME_OBJECT_NAME = 'WwiseMcpRuntimeGO'

CUSTOM_STATES_SETTER_STATUS = 'unimplemented'
CUSTOM_STATES_SETTER_NOTE = (
    'No dedicated official customStates setter was found in this WAAPI set. '
    'The product leaves writing customStates unimplemented. That is not a claim that Wwise officially does not support it.'
)
