"""Apply handlers for the playlist mode-copy and weight-vector family.

These handlers own the write, receipt check, graph-delta verification and
pre-close verification for ``copy_playlist_modes`` and ``set_playlist_weights``.
Authorization, token spend, snapshot restore and abort remain in the Apply
pipeline. This module does not import the MCP interface layer.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, MutableMapping

from batchweaponiser.fmod.fmod_apply_refused import FmodApplyRefused, exception_details
from batchweaponiser.fmod.fmod_playlist_edit import validate_weight_graph, verify_weight_delta, verify_weight_execution
from batchweaponiser.fmod.fmod_playlist_mode_graph_transfer import call_copy_playlist_modes
from batchweaponiser.fmod.fmod_playlist_modes import (
    is_new_target_mode_copy,
    validate_applied_new_target_mode_graphs,
    validate_mode_graphs,
    verify_mode_delta,
    verify_mode_execution,
)
from batchweaponiser.fmod.fmod_scalars import _json, scalar_equal


PLAYLIST_APPLY_TYPES = frozenset({"copy_playlist_modes", "set_playlist_weights"})


@dataclass
class PlaylistApplyContext:
    plan_id: str
    created_refs: Mapping[str, str]
    reference_graphs: MutableMapping[str, dict[str, Any]]
    scoped: bool


def apply_playlist_operation(adapter: Any, op: Any, data: dict[str, Any], ctx: PlaylistApplyContext) -> Any:
    if op.type == "copy_playlist_modes":
        return apply_copy_playlist_modes(adapter, op, data, ctx)
    if op.type == "set_playlist_weights":
        return apply_set_playlist_weights(adapter, op, data, ctx)
    raise FmodApplyRefused("unsupported playlist Apply operation: " + str(op.type))


def apply_copy_playlist_modes(adapter: Any, op: Any, data: dict[str, Any], ctx: PlaylistApplyContext) -> Any:
    if not ctx.scoped: raise FmodApplyRefused('Mode copying requires independent authorization_scope')
    cache = ctx.reference_graphs
    live_data = dict(data)
    new_target = is_new_target_mode_copy(op.data)
    if new_target:
        if 'expected_event_graph_sha256' in live_data:
            raise FmodApplyRefused('new-target mode copy cannot bind a pre-existing target Event graph hash')
        source_entry = cache.get(data['source_event'])
        if source_entry:
            if source_entry['draft_hash'] != data['expected_source_graph_sha256']:
                raise FmodApplyRefused('Mode copy has inconsistent original graph hashes')
            live_data['expected_source_graph_sha256'] = source_entry['expected_hash']
        try:
            before = validate_applied_new_target_mode_graphs(
                adapter, live_data, created_ids=ctx.created_refs.values())
        except (ValueError, KeyError, TypeError) as exc:
            raise FmodApplyRefused(str(exc)) from exc
    else:
        for event_key, hash_key in [('event', 'expected_event_graph_sha256'), ('source_event', 'expected_source_graph_sha256')]:
            entry = cache.get(data[event_key])
            if entry:
                if entry['draft_hash'] != data[hash_key]: raise FmodApplyRefused('Mode copy has inconsistent original graph hashes')
                live_data[hash_key] = entry['expected_hash']
        try:
            before = validate_mode_graphs(adapter, live_data)
        except (ValueError, KeyError, TypeError) as exc:
            raise FmodApplyRefused(str(exc)) from exc
    details, after, source_after = None, None, None
    try:
        details = call_copy_playlist_modes(adapter, dict(planId=ctx.plan_id, operationId=op.id,
            event=data['event'], container=data['container'], sourceEvent=data['source_event'],
            sourceContainer=data['source_container'], expectedCurrent=data['expected_current'], sourceValues=data['source_values'],
            beforeGraph=before['target_graph'], sourceGraph=before['source_graph']), kind='write')
        after = adapter.inspect_event_graph(data['event'], max_nodes=10000)
        source_after = after if data['event'] == data['source_event'] else adapter.inspect_event_graph(data['source_event'], max_nodes=10000)
        verify_mode_delta(before['target_graph'], after, live_data)
        verify_mode_delta(before['source_graph'], source_after, live_data)
        expected = dict(container=data['container'], sourceContainer=data['source_container'],
            values=data['source_values'], changed=data['expected_current'] != data['source_values'])
        if _json(details) != _json(expected): raise ValueError('Mode copy receipt differs from reviewed values')
    except Exception as exc:
        raise FmodApplyRefused(str(exc), before_graph=before['target_graph'], source_graph=before['source_graph'],
            after_graph=after, source_after_graph=source_after, bridge_result=details, cause_details=exception_details(exc)) from exc
    for event_key, hash_key, graph in [('event', 'expected_event_graph_sha256', after),
            ('source_event', 'expected_source_graph_sha256', source_after)]:
        draft = data.get(hash_key) or before['target_graph']['graph_sha256']
        cache[data[event_key]] = dict(draft_hash=draft, expected_hash=graph['graph_sha256'],
            bank_ids=sorted(e['target'] for e in graph['edges'] if e['source'] == data[event_key] and e['relationship'] == 'banks'))
    graph_transfer = dict(getattr(details, 'graph_transfer', None) or {})
    if any(key in graph_transfer for key in ('modeGraphSessionKey', 'session_key', 'token', 'apply_token')):
        raise FmodApplyRefused('Public mode-graph transfer receipt must not include replayable tokens')
    return {**details, 'before_graph': before['target_graph'], 'source_graph': before['source_graph'],
        'after_graph': after, 'source_after_graph': source_after, 'graph_delta_verified': True,
        'playback_semantics_verified': False, 'new_target': new_target,
        'graph_transfer': graph_transfer}


def apply_set_playlist_weights(adapter: Any, op: Any, data: dict[str, Any], ctx: PlaylistApplyContext) -> Any:
    if not ctx.scoped:
        raise FmodApplyRefused('Existing weights require independent authorization_scope')
    cache = ctx.reference_graphs
    event_id = data['event']; entry = cache.get(event_id)
    draft_hash = data['expected_event_graph_sha256']
    if entry and entry['draft_hash'] != draft_hash:
        raise FmodApplyRefused('Weight batch has inconsistent original graph hashes')
    live_data = {**data, 'expected_event_graph_sha256': entry['expected_hash'] if entry else draft_hash}
    try:
        before = validate_weight_graph(adapter, live_data)['graph']
    except (ValueError, KeyError, TypeError) as exc:
        raise FmodApplyRefused(str(exc)) from exc
    details, after = None, None
    try:
        details = adapter.call_bridge('setPlaylistWeights', dict(planId=ctx.plan_id, operationId=op.id,
            event=event_id, container=data['container'], entries=data['entries'], beforeGraph=before), kind='write')
        after = adapter.inspect_event_graph(event_id, max_nodes=10000)
        verify_weight_delta(before, after, live_data)
        expected_changed = any(not scalar_equal(row['expected_current'], row['percentage']) for row in data['entries'])
        if (type(details) is not dict or details.get('container') != data['container']
                or details.get('entries') != data['entries'] or type(details.get('changed')) is not bool
                or details['changed'] != expected_changed):
            raise ValueError('weight receipt differs from the reviewed complete vector')
    except Exception as exc:
        raise FmodApplyRefused(str(exc), before_graph=before, after_graph=after,
            bridge_result=details, cause_details=exception_details(exc)) from exc
    cache[event_id] = dict(draft_hash=draft_hash, expected_hash=after['graph_sha256'],
        bank_ids=sorted(e['target'] for e in after['edges'] if e['source'] == event_id and e['relationship'] == 'banks'))
    return {**details, 'before_graph': before, 'after_graph': after, 'graph_delta_verified': True,
        'playback_semantics_verified': False, 'event_reference_dependencies_verified': False}


def verify_playlist_family_before_close(
    adapter: Any,
    plan: Any,
    reference_graphs: Any,
    created_refs: Any,
    result: MutableMapping[str, Any],
) -> None:
    """Run pre-close graph verification for playlist family operations.

    Sets the same result phase and field names as the previous inlined
    pipeline. Does not close the session, abort, or spend the token.
    """
    if any(op.enabled and op.type == "set_playlist_weights" for op in plan.operations):
        result["phase"] = "verify_weights_before_close"
        result["weight_graph_before_close"] = verify_weight_execution(adapter, plan, reference_graphs)
    if any(op.enabled and op.type == "copy_playlist_modes" for op in plan.operations):
        result["phase"] = "verify_modes_before_close"
        result["mode_graph_before_close"] = verify_mode_execution(adapter, plan, reference_graphs, created_refs)
