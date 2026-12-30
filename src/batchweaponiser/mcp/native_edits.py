"""Compile declarative batches to the existing backend plans. No execution or grants."""
import json
import re
from contextlib import nullcontext

from batchweaponiser.core.operation_plan import OPERATION_SPECS, make_plan
from batchweaponiser.fmod.fmod_authorization import CREATE_RULES
from batchweaponiser.fmod.fmod_instance_limit import validate_instance_limit_graph
from batchweaponiser.fmod.fmod_plan import FMOD_OPERATION_SPECS, make_fmod_plan, validate_offline
from batchweaponiser.fmod.fmod_references import REFERENCE_RULES, validate_reference_graph
from batchweaponiser.fmod.fmod_scalars import (
    SCALAR_ENTITIES, SCALAR_RULES, require_complete_graph, validate_scalar_graph,
)
from batchweaponiser.wwise import native_fields
from . import fmod_event_changes as event_changes, fmod_existing_edits as existing
from .fmod_stage_pairs import _guids

CREATE = {kind: (op, parent) for op, (parent, kind) in CREATE_RULES.items()
          if op in {"create_event", "create_event_folder", "create_bank", "create_mixer_group"}}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def name(value):
    require(type(value) is str and value and value.strip() == value, "Expected nonempty text")
    return value


def refs_list(refs):
    require(type(refs) is list and 1 <= len(refs) <= 100, "Supply 1–100 refs")
    return [name(ref) for ref in refs]


def catalog(target):
    require(target in ("wwise", "fmod"), "Choose wwise or fmod")
    fmod = target == "fmod"
    suffix = "fmod_operation_plan" if fmod else "operation_plan"
    specs = FMOD_OPERATION_SPECS if fmod else OPERATION_SPECS
    result = dict(target=target, validate="validate_" + suffix, apply="apply_" + suffix,
                  advanced_draft="draft_" + suffix,
                  advanced_required_inputs={k: list(v.required) for k, v in specs.items()},
                  notice="Observed fields and operation signatures do not guarantee write support. "
                         "Validate each original plan live before independent authorization.",
                  examples=[dict(refs=["<id>"], changes={"volume" if fmod else "Volume": -3}),
                            dict(create="Event" if fmod else "Sound", parent="event:/" if fmod else "<id>",
                                 name="Shot")])
    if fmod:
        result.update(create=list(CREATE), event=sorted(event_changes.EVENT_FIELDS),
                      instrument=sorted(event_changes.INSTRUMENT_FIELDS), maxInstances=[1, 2, 4],
                      graph_scalars={k: dict(entities=sorted(v), kind=SCALAR_RULES[k][1])
                                     for k, v in SCALAR_ENTITIES.items() if k != "maxVoices"},
                      graph_references={k: v[0] for k, v in REFERENCE_RULES.items()})
        result["examples"].extend([
            dict(event="<event>", refs=["<instrument>"], changes=dict(start=0.1, length=1.2)),
            dict(event="<event>", refs=["<modulator>"], changes=dict(attackTime=20)),
            dict(refs=["<event>"], changes=dict(maxInstances=2)),
            dict(refs=["<command>"], event="<event>", changes=dict(commandEnabled=False)),
            dict(refs=["<track>"], event="<event>", changes=dict(
                parameterInstrument=dict(parameter="<proxy>", target_event="<event>", parameter_value=0)))])
        result["restore_command"] = dict(commandEnabled=True, restore_probability=100,
                                         restore_enabled_flag=False)
    else:
        result.update(structural=["name", "parent"], fields="Use native names without @")
        result["examples"].append(dict(refs=["<id>"], changes=dict(OutputBus="<bus>"),
                                       references=["OutputBus"]))
    return result


def inspect(target, refs, fields, service):
    result = catalog(target)
    if refs is None:
        require(fields is None, "fields requires refs")
        return result
    objects = []
    refs_list(refs)
    if fields is not None:
        refs_list(fields)
    if target == "wwise":
        with service.apply_lock:
            service.connect()
            objects = [native_fields.inspect(service, ref, fields) for ref in refs]
    else:
        for ref in refs:
            obj = service.describe_object(ref, destination_guids=True)
            require(obj and obj.get("isValid") and obj.get("id"), f"Invalid FMOD object: {ref}")
            obj = dict(obj)
            if fields is not None:
                missing = set(fields) - obj["properties"].keys() - obj["relationships"].keys()
                require(not missing, f"Unknown fields: {sorted(missing)}")
                for group in ("properties", "relationships"):
                    obj[group] = {k: v for k, v in obj[group].items() if k in fields}
            objects.append(obj)
    return dict(target=target, objects=objects, notice=result["notice"])


def wwise_ops(service, ref, changes, references):
    fields = [k for k in changes if k not in ("name", "parent")]
    row = native_fields.inspect(service, ref, fields) if fields else dict(object=native_fields.resolve(service, ref))
    target = row["object"]["id"]
    require(set(references) <= set(fields), "references must name changed native fields")
    for key in fields:
        require(key in row["values"], f"Cannot bind unreadable field {key}")
        old = row["values"][key]
        kind = row["inferred_kinds"].get(key)
        value = changes[key]
        if key in references or kind == "reference":
            require(kind != "property" or (isinstance(old, str) and old.startswith("{") and old.endswith("}")),
                    f"{key} is a property")
            destination = native_fields.resolve(service, name(value))["id"]
            yield dict(type="set_reference", target=target, reference=key,
                       value=destination, native_previous=old)
        else:
            require(kind == "property" and type(value) in (int, float, str, bool),
                    f"{key} needs a scalar value or explicit references")
            require(type(value) == type(old) or {type(old), type(value)} <= {int, float},
                    f"{key} must match the observed scalar type")
            yield dict(type="set_property", target=target, property=key, value=value, native_previous=old)
    if "name" in changes:
        label = name(changes["name"])
        require(re.fullmatch(r"[^/\\\x00-\x1f]+", label), "Use a single object name")
        yield dict(type="set_name", target=target, new_name=label)
    if "parent" in changes:
        parent = native_fields.resolve(service, name(changes["parent"]))["id"]
        yield dict(type="move_object", target=target, new_parent=parent)


def fmod_id(adapter, ref):
    if ref.startswith("{"):
        _guids([ref])
        return ref
    obj = adapter.resolve(ref)
    require(obj and obj.get("id"), f"Unknown FMOD object: {ref}")
    _guids([obj["id"]])
    return obj["id"]


def existing_op(adapter, ref, event, changes):
    graph = existing._graph(adapter, event)
    common = dict(event=event, expected_event_graph_sha256=graph["graph_sha256"])
    if "parameterInstrument" in changes:
        params = changes["parameterInstrument"]
        require(len(changes) == 1 and type(params) is dict and
                set(params) == {"parameter", "target_event", "parameter_value"},
                "Specify only parameter, target_event and parameter_value")
        return dict(type=existing.ADD, track=ref, **params, **common)
    enabled = changes["commandEnabled"]
    restore = {"restore_probability", "restore_enabled_flag"} if enabled else set()
    require(set(changes) == restore | {"commandEnabled"},
            "Restoring requires explicit restore_probability and restore_enabled_flag")
    commands = [n for n in graph["nodes"] if n["id"] == ref and n["entity"] == "CommandSound"]
    targets = [e["target"] for e in graph["edges"]
               if e["source"] == ref and e["relationship"] == "commandTarget"]
    require(len(commands) == len(targets) == 1, "Expected one command and target in this Event")
    props = commands[0]["properties"]
    return dict(type=existing.COMMAND, command=ref, target_parameter=targets[0],
                expected_target_value=props["targetValue"], expected_probability=props["triggerProbability"],
                expected_enabled_flag=props["triggerProbabilityEnabled"], enabled=enabled,
                **{k: changes[k] for k in restore}, **common)


def fmod_op(adapter, ref, event, changes):
    ref = fmod_id(adapter, ref)
    if set(changes) == {"maxInstances"}:
        require(event is None, "Use the Event as ref for maxInstances")
        state = adapter.inspect_event_physical_state(ref, max_objects=10000)
        require(state.get("complete"), "Incomplete physical Event evidence")
        owner = state["census"]["owner"]
        data = dict(event=ref, mixer=owner["mixer"], value=changes["maxInstances"],
                    expected_current=owner["current"], expected_event_graph_sha256=state["graph"]["graph_sha256"])
        validate_instance_limit_graph(state["graph"], data)
        return dict(type="set_event_max_voices", **data)
    if event is None:
        return dict(type="edit_event", event=ref, changes=changes)
    event = fmod_id(adapter, name(event))
    if "commandEnabled" in changes or "parameterInstrument" in changes:
        return existing_op(adapter, ref, event, changes)
    if set(changes) <= event_changes.INSTRUMENT_FIELDS:
        return dict(type="edit_event", event=event, instrument=ref, changes=changes)
    require(len(changes) == 1, "Only one graph field per plan")
    key, value = next(iter(changes.items()))
    require(key in REFERENCE_RULES or key in SCALAR_RULES and key != "maxVoices",
            f"Unsupported graph field {key}")
    graph = adapter.inspect_event_graph(event, max_nodes=10000)
    core = require_complete_graph(graph)
    data = dict(event=event, ref=ref, value=value, expected_event_graph_sha256=graph["graph_sha256"])
    if key in REFERENCE_RULES:
        previous = [e["target"] for e in core["edges"] if e["source"] == ref and e["relationship"] == key]
        require(len(previous) == 1, "Need one current relationship destination")
        data.update(relationship=key, expected_current=previous[0], value=fmod_id(adapter, name(value)))
        validate_reference_graph(adapter, data)
        return dict(type="set_reference", **data)
    nodes = [node for node in core["nodes"] if node["id"] == ref]
    require(len(nodes) == 1 and key in nodes[0]["properties"], "Missing scalar on owner graph")
    data.update(property=key, expected_current=nodes[0]["properties"][key])
    validate_scalar_graph(adapter, data)
    return dict(type="set_property", **data)


def creation(target, item):
    require(set(item) == {"create", "parent", "name"}, "Creation needs only create, parent, name")
    kind, parent, label = (name(item[k]) for k in ("create", "parent", "name"))
    require(re.fullmatch(r"[^/\\\x00-\x1f]+", label), "Use a single object name")
    if target == "wwise":
        require(re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", kind), "Invalid object type")
        return dict(type="create_object", object_type=kind, parent=parent, name=label,
                    on_name_conflict="fail")
    require(kind in CREATE, f"Unsupported FMOD creation: {kind}")
    op, field = CREATE[kind]
    return {"type": op, "name": label, field: parent}


def fmod_plan(request, op):
    if existing.has_edits([op]):
        return existing.draft_edit(request, [op])
    if event_changes.accepts([op]):
        return event_changes.draft(request, [op])
    plan = make_fmod_plan(request, [op])
    errors, _ = validate_offline(plan.operations[0], set())
    require(not errors, "; ".join(errors))
    return plan.to_dict()


def review_fields(op):
    """Explain what must be reviewed. Never populate authorization_scope."""
    kind = op["type"]
    if kind in CREATE_RULES:
        field, entity = CREATE_RULES[kind]
        return dict(review="create_under", parent=op[field], entity=entity)
    if kind == "set_event_max_voices":
        return dict(review="existing_objects", owner=op["event"], object=op["mixer"], field="maxInstances")
    if kind in ("set_property", "set_reference"):
        row = dict(review="existing_objects", owner=op["event"], object=op["ref"],
                   field=op.get("property") or op.get("relationship"))
        if kind == "set_reference":
            row.update(destination_scope=REFERENCE_RULES[op["relationship"]][2], destination=op["value"])
            if op["relationship"] == "commandTarget":
                row.update(previous=op["expected_current"], impact="all_target_event_instances")
        return row
    return dict(review="required_scope from live validation", owner=op["event"])


def draft(target, request, edits, service):
    routes = catalog(target)
    name(request)
    require(type(edits) is list and 1 <= len(edits) <= 100, "Supply 1–100 edits")
    json.dumps(edits, allow_nan=False)
    wwise = target == "wwise"
    operations = []
    seen = set()
    with service.apply_lock if wwise else nullcontext():
        if wwise and any("create" not in item for item in edits):
            service.connect()
        for index, item in enumerate(edits):
            try:
                require(type(item) is dict, "Expected edit object")
                if "create" in item:
                    op = creation(target, item)
                    identity = ("create", op["type"], item["parent"], item["name"])
                    require(identity not in seen, "Duplicate creation")
                    require(len(seen) < 100, "Maximum 100 targets")
                    seen.add(identity)
                    operations.append(op)
                    continue
                extra = "references" if wwise else "event"
                require({"refs", "changes"} <= item.keys() <= {"refs", "changes", extra},
                        f"Use refs, changes and optional {extra}")
                changes = item["changes"]
                require(type(changes) is dict and 1 <= len(changes) <= 100, "Supply 1–100 changes")
                if "event" in item:
                    name(item["event"])
                refs = refs_list(item["refs"])
                require(len(seen) + len(refs) <= 100, "Maximum 100 targets")
                for ref in refs:
                    if wwise:
                        references = item.get("references", [])
                        require(type(references) is list, "Expected references list")
                        ops = list(wwise_ops(service, ref, changes, references))
                        identity = ops[0]["target"]
                    else:
                        op = fmod_op(service, ref, item.get("event"), changes)
                        identity = (op.get("instrument") or op.get("ref") or op.get("command")
                                    or op.get("track") or op["event"])
                        ops = [op]
                    require(identity not in seen, "Combine changes for the same object or draft separately")
                    seen.add(identity)
                    operations.extend(ops)
            except Exception as exc:
                raise ValueError(f"edits[{index}]: {exc}") from exc
    plans = ([make_plan(request, operations).to_dict()] if wwise else
             [fmod_plan(request, op) for op in operations])
    return dict(target=target, plans=plans, validate=routes["validate"], apply=routes["apply"],
                review_by_plan=[] if wwise else [review_fields(op) for op in operations],
                status="draft", authorized=False, atomic=False,
                next_step="Validate each plan live. Review scope separately. Re-draft after related changes.")
