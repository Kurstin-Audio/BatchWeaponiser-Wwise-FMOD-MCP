"""Read-only EventSound retargeting contract. Never dispatches a write or token.

Event search contexts are not ownership: both a reciprocal instrument graph and
the independent project reference census must agree. Commands are conservatively
included in cycle/impact analysis without guessing their playback semantics.
"""
from copy import deepcopy

from batchweaponiser.fmod.fmod_audio_consumers import normalize_audio_consumers, _guid
from batchweaponiser.fmod.fmod_event_dependencies import MAX_LINKS
from batchweaponiser.fmod.fmod_plan import is_plan_ref, is_operation_ref
from batchweaponiser.fmod.fmod_reference_ownership import reference_ownership
from batchweaponiser.fmod.fmod_scalars import require_complete_graph
from batchweaponiser.fmod.fmod_source_sync import _hash
from batchweaponiser.fmod.fmod_eventsound_event_targets import eventsound_event_target_entity, EVENTSOUND_EVENT_TARGET_ENTITIES


def _identity(info):
    details = info.details or {}
    identity = {"project_path": info.project_path, "workspace_id": details.get("workspace_id"),
                "tool_version": info.tool_version, "application_path": details.get("application_path"),
                "build_number": details.get("build_number")}
    if not info.connected or info.target != "fmod" or not all(identity.values()):
        raise ValueError("Event reference preview requires a known live project identity")
    _guid(identity["workspace_id"])
    return identity


def _census(adapter, identity, cap):
    observed = adapter.inspect_audio_consumers(max_nodes=cap, include_event_dependencies=True)
    if (type(observed) is not dict or observed.get("truncated") is not False or observed.get("problems")
            or any(observed.get(key) is not True for key in
                   ("single_sound_consumers_complete", "event_dependencies_complete", "bank_membership_complete"))):
        raise ValueError("Event reference census did not report complete problem-free coverage")
    evidence = normalize_audio_consumers(observed, reader_sha256=observed.get("reader_sha256"),
                                         assets_root=observed.get("assets_root"))
    if (evidence.get("schema") != 2 or evidence.get("problems")
            or not evidence.get("event_dependencies_complete") or not evidence.get("bank_membership_complete")
            or not evidence.get("consumer_sha256") or evidence["consumer_sha256"] != observed.get("consumer_sha256")
            or any(evidence.get(key) != identity[key] for key in ("project_path", "workspace_id"))):
        raise ValueError("Event reference census is incomplete, inconsistent or belongs to another project")
    return evidence


def _closure(seed, edges, *, reverse=False):
    adjacency = {}
    for edge in edges:
        a, b = edge["source_event_id"], edge["target_event_id"]
        if reverse:
            a, b = b, a
        adjacency.setdefault(a, set()).add(b)
    seen, pending, spent = set(), [seed], 0
    while pending:
        current = pending.pop()
        if current in seen:
            continue
        seen.add(current)
        children = adjacency.get(current, set()) - seen
        spent += len(children) + 1
        if spent > MAX_LINKS:
            raise ValueError("Event reference reachability exceeds evidence budget")
        pending.extend(sorted(children, reverse=True))
    return sorted(seen)


def _cycle(seed, edges):
    """Iterative DFS: bounded, no Python recursion limit or exponential paths."""
    adjacency = {}
    for edge in edges:
        adjacency.setdefault(edge["source_event_id"], set()).add(edge["target_event_id"])
    done, positions, path = set(), {seed: 0}, [seed]
    stack = [iter(sorted(adjacency.get(seed, ())))]
    spent = 0
    while stack:
        spent += 1
        if spent > MAX_LINKS:
            raise ValueError("Event reference cycle analysis exceeds evidence budget")
        current = next(stack[-1], None)
        if current is None:
            stack.pop(); done.add(path[-1]); del positions[path.pop()]
        elif current in positions:
            return path[positions[current]:] + [current]
        elif current not in done:
            positions[current] = len(path); path.append(current)
            stack.append(iter(sorted(adjacency.get(current, ()))))
    return []


def preview_event_reference_change(adapter, event_ref, change, *, max_nodes=2000):
    """Double-read exact owner/old/new graphs plus the complete known census.

    The optional tool branch returns read evidence and proposed field/inverse
    changes, not an OperationPlan. Dedicated independent scope, same-call Bridge
    CAS, mutation journal and real setter qualification remain separate gates.
    """
    if type(max_nodes) is not int or not 1 <= max_nodes <= 10000:
        raise ValueError("Event reference max_nodes must be an integer in 1..10000")
    if type(change) is not dict or set(change) != {"ref", "value", "expected_current"}:
        raise ValueError("event_reference_change requires only ref, value and expected_current")
    for ref in [event_ref, *change.values()]:
        if not is_plan_ref(ref) or is_operation_ref(ref):
            raise ValueError("Event reference preview requires exact existing GUIDs or paths")
    result = {"complete": False, "change_valid": False, "preview_sha256": None,
              "request": {"event": event_ref, "change": deepcopy(change), "max_nodes": max_nodes},
              "executable": False, "write_supported": False, "authorization_verified": False,
              "external_consumers_verified": False, "all_studio_consumers_verified": False,
              "bank_build_impact_verified": False, "problems": [], "observations": [],
              "required_write_gates": ["independent source/target/affected-consumer authorization",
                  "token-bound graph and dependency CAS", "Bridge setter and inverse journal",
                  "real Test setter/recovery qualification"]}
    try:
        identity = _identity(adapter.check_connection())
        result["project_identity"] = identity
        refs = {"owner": event_ref, "instrument": change["ref"],
                "previous": change["expected_current"], "destination": change["value"]}
        def resolve_all():
            resolved = {}
            for key, ref in refs.items():
                item = adapter.resolve(ref) or {}
                entity = item.get("entity")
                if key == "instrument":
                    if entity != "EventSound":
                        raise ValueError("Event reference instrument has an unsupported or missing entity")
                elif key == "owner":
                    if entity != "Event":
                        raise ValueError("Event reference owner has an unsupported or missing entity")
                else:
                    eventsound_event_target_entity(entity, item.get("path") or item.get("id"), item.get("id"))
                _guid(item.get("id"))
                path = item.get("path") or item["id"]
                if type(path) is not str or not path:
                    raise ValueError("Event reference path is unreadable")
                resolved[key] = {"id": item["id"], "path": path, "entity": item["entity"]}
            return resolved
        resolved = resolve_all()
        owner, instrument, previous, destination = (resolved[k]["id"] for k in refs)
        result["resolved"] = resolved
        for _ in range(2):
            observation = {"graphs": {}, "census": None}
            result["observations"].append(observation)
            node_count = 0
            for identifier in sorted({owner, previous, destination}):
                graph = adapter.inspect_event_graph(identifier, max_nodes=max_nodes)
                observation["graphs"][identifier] = graph
                core = require_complete_graph(graph)
                node_count += len(core["nodes"])
                if node_count > max_nodes:
                    raise ValueError("Combined owner/old/new Event graphs exceed max_nodes")
                event_rows = [n for n in core["nodes"] if n["id"] == identifier]
                expected_entity = next(r["entity"] for r in resolved.values() if r["id"] == identifier)
                if expected_entity not in (EVENTSOUND_EVENT_TARGET_ENTITIES | {"Event"}):
                    raise ValueError("Event graph root has an unsupported entity")
                if core["event"].get("id") != identifier or len(event_rows) != 1 or event_rows[0]["entity"] != expected_entity:
                    raise ValueError("Event graph root identity differs from the resolved Event or Snapshot")
                expected_path = next(r["path"] for r in resolved.values() if r["id"] == identifier)
                if core["event"].get("path") != expected_path or event_rows[0]["path"] != expected_path:
                    raise ValueError("Event graph root path differs from the resolved Event or Snapshot")
            observation["census"] = _census(adapter, identity, max_nodes)
            if _identity(adapter.check_connection()) != identity or resolve_all() != resolved:
                raise ValueError("Project or resolved references changed during inspection")
        first, second = result["observations"]
        if ({k: g["graph_sha256"] for k, g in first["graphs"].items()} !=
                {k: g["graph_sha256"] for k, g in second["graphs"].items()}
                or first["census"]["consumer_sha256"] != second["census"]["consumer_sha256"]):
            raise ValueError("Event graph or dependency census changed between observations")
        graph, evidence = second["graphs"][owner], second["census"]
        rows = [n for n in graph["nodes"] if n["id"] == instrument]
        if len(rows) != 1 or any(rows[0].get(k) != resolved["instrument"][k] for k in ("entity", "path")):
            raise ValueError("EventSound source identity differs from the owner graph")
        chain = reference_ownership(graph, instrument)
        current = [e["target"] for e in graph["edges"] if e["source"] == instrument and e["relationship"] == "event"]
        if current != [previous]:
            raise ValueError("EventSound.event graph differs from expected_current")
        events = {e["id"]: e for e in evidence["events"]}
        for key in ("owner", "previous", "destination"):
            item = resolved[key]
            if item["id"] not in events or any(events[item["id"]][k] != item[k] for k in ("entity", "path")):
                raise ValueError("Event identity disagrees with the complete census")
        if evidence["instrument_event_contexts"].get(instrument) != [owner]:
            raise ValueError("EventSound lacks an unambiguous matching census owner context")
        edge_rows = [e for e in evidence["event_dependency_edges"] if e["instrument_id"] == instrument]
        expected_edge = {"source_event_id": owner, "target_event_id": previous,
                         "instrument_id": instrument, "relationship": "event", "entity": "EventSound"}
        if edge_rows != [expected_edge]:
            raise ValueError("EventSound reference graph and dependency census disagree")
        projected = deepcopy(evidence["event_dependency_edges"])
        next(e for e in projected if e["instrument_id"] == instrument)["target_event_id"] = destination
        cycle = _cycle(owner, projected)
        affected = _closure(owner, evidence["event_dependency_edges"], reverse=True)
        no_op = previous == destination
        result.update(complete=True, change_valid=not cycle, no_op=no_op, ownership=chain,
                      cycle=cycle, affected_event_ids=affected,
                      affected_bank_ids=sorted({b for e in affected for b in events[e]["bank_ids"]}),
                      destination_dependency_ids=_closure(destination, projected),
                      field_changes=[] if no_op else [{"id": instrument, "field": "event", "before": previous, "after": destination}],
                      inverse_changes=[] if no_op else [{"id": previous, "field": "references", "remove": [instrument], "add": []},
                                                       {"id": destination, "field": "references", "remove": [], "add": [instrument]}],
                      deletions=[])
        if cycle:
            result["problems"].append("Proposed reference has a reachable cycle (including conservative command dependencies)")
        else:
            result["preview_sha256"] = _hash({"identity": identity, "resolved": resolved, "change": change,
                "graphs": {k: g["graph_sha256"] for k, g in first["graphs"].items()},
                "consumer_sha256": evidence["consumer_sha256"], "ownership": chain,
                "field_changes": result["field_changes"], "inverse_changes": result["inverse_changes"],
                "affected_event_ids": affected, "affected_bank_ids": result["affected_bank_ids"]})
    except Exception as exc:
        result.update(complete=False, change_valid=False, preview_sha256=None)
        result["problems"].append(str(exc))
        result["error_type"] = type(exc).__name__
    return result
