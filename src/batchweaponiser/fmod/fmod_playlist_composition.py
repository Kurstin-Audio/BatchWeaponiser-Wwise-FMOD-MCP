"""Actual whole-cohort observations for the explicit existing-edit composition."""
from copy import deepcopy

from batchweaponiser.fmod.fmod_playlist_modes import PLAYLIST_EDIT_TYPES, playlist_scalar_composition
from batchweaponiser.fmod.fmod_scalars import require_complete_graph


def reviewed_playlist_scalar_baselines(baselines):
    """Original observed graphs, never projected prefixes or extra permission.

    This map is part of validation in the hashed execution plan. Keep enough
    transport headroom for the remaining beginPlan identity and scope fields.
    Oversize evidence is refused intact, never silently dropped/truncated.
    """
    from batchweaponiser.fmod.fmod_core import MAX_REPLY_BYTES
    from batchweaponiser.fmod.fmod_path_preservation import GUID
    from batchweaponiser.fmod.fmod_scalars import _json
    if type(baselines) is not dict or not baselines:
        raise ValueError('Scalar/playlist composition requires all original Event baselines')
    result = {}
    for event, graph in sorted(baselines.items()):
        core = require_complete_graph(graph)
        roots = [node for node in core['nodes'] if node['id'] == event]
        if (type(event) is not str or not GUID.fullmatch(event) or event != event.lower()
                or core['event']['id'] != event or len(roots) != 1
                or roots[0]['entity'] != 'Event' or roots[0]['path'] != core['event']['path']):
            raise ValueError('Scalar/playlist baseline needs an exact canonical Event identity')
        result[event] = deepcopy(graph)
    size = len(_json(result).encode('ascii')); limit = MAX_REPLY_BYTES // 4
    if size > limit:
        error = ValueError('Scalar/playlist cohort exceeds the supported write transport budget')
        error.details = dict(phase='playlist_scalar_transport_budget', bytes=size, limit=limit,
                             playlist_scalar_baselines=result)
        raise error
    return result


def verify_playlist_scalar_execution(adapter, plan, graphs, *, phase):
    if not playlist_scalar_composition(plan):
        return []
    events = set(graphs); observations = []; failed = not bool(events)
    for op in plan.operations:
        if not op.enabled or op.type not in PLAYLIST_EDIT_TYPES | {'set_property'}:
            continue
        for key in ('event', 'source_event'):
            if key in op.data:
                row = dict(event_reference=op.data[key], phase='identity'); observations.append(row)
                try:
                    identity = adapter.resolve(op.data[key]) or {}; row['identity'] = deepcopy(identity)
                    original = graphs.get(identity.get('id'), {})
                    original_hash = op.data['expected_source_graph_sha256' if key=='source_event' else 'expected_event_graph_sha256']
                    if (identity.get('entity') != 'Event' or identity.get('isValid') is not True
                            or original.get('draft_hash') != original_hash):
                        failed = True
                except Exception as exc:
                    row['error'] = dict(type=type(exc).__name__, message=str(exc),
                                        details=deepcopy(getattr(exc, 'details', {})))
                    failed = True
    # A later peer read cannot make an earlier one the only final receipt.
    for pass_number in (1, 2):
        for event in sorted(events):
            row = dict(event=event, round=pass_number, expected=graphs.get(event, {}).get('expected_hash'))
            observations.append(row)
            try:
                graph = adapter.inspect_event_graph(event, max_nodes=10000)
                row['observed'] = deepcopy(graph); core = require_complete_graph(graph)
                identity = adapter.resolve(event) or {}
                if (identity.get('isValid') is not True or identity.get('entity') != 'Event'
                        or identity.get('id') != event or core['event']['id'] != event
                        or core['event']['path'] != (identity.get('path') or event)
                        or not row['expected'] or row['expected'] != graph['graph_sha256']):
                    failed = True
            except Exception as exc:
                row['error'] = dict(type=type(exc).__name__, message=str(exc),
                                    details=deepcopy(getattr(exc, 'details', {})))
                failed = True
    if failed:
        error = ValueError('Actual scalar/playlist cohort changed or could not be verified')
        error.details = dict(phase=phase, composition_graph_observations=observations)
        raise error
    return observations
