"""Final readback of planned new container fields, not playback/ownership proof."""
from __future__ import annotations

import math

from batchweaponiser.fmod.fmod_path_preservation import GUID, digest, normalize_preservation_graph
from batchweaponiser.fmod.fmod_project_identity import same_bound_project


def _guid(value):
    if type(value) is not str or not GUID.fullmatch(value):
        raise ValueError('container contract requires exact GUIDs')
    return value.lower()


def bind_container_audio(adapter, plan):
    bindings = {}
    for op in plan.operations:
        if not op.enabled or op.type != 'add_playlist_single_sound':
            continue
        ref = op.data['audio_file']
        if ref.startswith('op:'):
            continue  # The separately authorized importer supplies its new GUID.
        found = adapter.resolve(ref)
        if not found or found.get('entity') != 'AudioFile' or found.get('isValid') is not True:
            raise ValueError('playlist audio is not a live AudioFile: ' + ref)
        bindings[ref] = _guid(found.get('id'))
    return bindings


def validate_container_plan(plan):
    """Reject predictable mixed-page failures before issuing a write token."""
    enabled = [op for op in plan.operations if op.enabled]
    if any(op.type == 'add_timeline_event_instrument' for op in enabled):
        from batchweaponiser.fmod.fmod_creation_relationships import ENTITIES
        from batchweaponiser.fmod.fmod_modulator_factories import ADD_MODULATOR_OPERATION, modulator_factory_plan_on_proved_surfaces
        unsupported = [op.id for op in enabled if op.type not in ENTITIES and op.type != 'verify'
                       and op.type != ADD_MODULATOR_OPERATION]
        if unsupported:
            raise ValueError('EventSound creation relationship projection does not support mixed operations: '
                             + ', '.join(unsupported))
        if any(op.type == ADD_MODULATOR_OPERATION for op in enabled) and modulator_factory_plan_on_proved_surfaces(plan) is not True:
            raise ValueError('EventSound creation relationship projection does not support mixed operations: '
                             + ', '.join(op.id for op in enabled if op.type == ADD_MODULATOR_OPERATION))
    events = {op.data['event'] for op in enabled if op.type == 'create_timeline_track'}
    for op in enabled:
        if op.type == 'add_timeline_event_instrument':
            events.update((op.data.get('event'), op.data.get('target_event')))
    for op in enabled:
        if (op.type in {'create_group_track', 'add_single_instrument', 'attach_parameter_preset', 'add_parameter_single_instrument'}
                and op.data.get('event') in events):
            raise ValueError('dedicated container Events cannot mix other track/page creation contracts')

def verify_container_readback(adapter, plan, created_refs, operation_results, audio_bindings, identity):
    result = {'passed': False, 'events': [], 'problems': [],
              'coverage': 'classified-ownership-reference-and-cross-edges',
              'playback_semantics_verified': False, 'external_consumers_verified': False,
              'path_preservation_reachability': False, 'factory_side_effects': {}}
    ops = [op for op in plan.operations if op.enabled]
    tracks = [op for op in ops if op.type == 'create_timeline_track']
    event_sounds = [op for op in ops if op.type == 'add_timeline_event_instrument']
    returns = [op for op in ops if op.type == 'create_return_track']
    marker_tracks = [op for op in ops if op.type == 'create_marker_track']
    marker_objects = [op for op in ops if op.type in {
        'add_named_marker', 'add_loop_region', 'add_sustain_point',
        'add_transition_marker', 'add_transition_region'}]
    if not tracks and not event_sounds and not returns and not marker_tracks and not marker_objects:
        result['passed'] = True
        return result
    rows = {row['id']: row for row in operation_results}

    def ref(value):
        return _guid(created_refs[value] if value.startswith('op:') else value)

    try:
        from batchweaponiser.fmod.fmod_container_graph import (
            destinations_from_node, read_bounded_container_graph,
            require_official_event_factory_side_effects, this_plan_created_events,
        )
        if len({_guid(v) for v in created_refs.values()}) != len(created_refs):
            raise ValueError('creation results reuse a GUID across operations')
        event_refs = {op.data['event'] for op in tracks}
        for op in event_sounds:
            event_refs.update((op.data['event'], op.data['target_event']))
        for op in returns + marker_tracks:
            event_refs.add(op.data['event'])
        if not event_refs:
            # Marker objects inherit the host Event from their this-plan track.
            for track_op in marker_tracks:
                event_refs.add(track_op.data['event'])
        if not event_refs:
            result['problems'].append('container close verification has no Event root')
            return result
        new_events = this_plan_created_events(plan)
        observed_nodes = {}
        event_graphs = {}
        for event_ref in sorted(event_refs):
            event_id = ref(event_ref)
            graph = read_bounded_container_graph(adapter, event_id, identity, reads=2, check_identity=False)
            event_graphs[event_id] = graph
            original_obs = graph.get('source_observation')
            result['events'].append({'event': event_id, 'observation': original_obs or {
                'complete': True, 'observed_stable': True, 'truncated': False,
                'reader': graph.get('reader'), 'graph_sha256': graph.get('graph_sha256'),
                'coverage': graph.get('coverage'),
                'path_preservation_reachability': False,
                'node_count': len(graph['nodes']), 'edge_count': len(graph['edges']),
                'graph': {'nodes': graph['nodes'], 'edges': graph['edges'],
                          'event': graph.get('event'), 'graph_sha256': graph.get('graph_sha256')},
            }})
            path = graph.get('project_path') or graph.get('project_file')
            workspace_id = graph.get('workspace_id')
            if identity is not None and (path or workspace_id):
                if not same_bound_project(path, workspace_id, identity):
                    raise ValueError('container graph hash, identity or completeness disagrees')
            # A playlist/path-preservation inventory is never used for membership
            # walks, but a supplied inventory hash still has to be self-consistent
            # so a caller cannot mutate evidence after a complete read.
            if graph.get('projected_from_playlists') and original_obs:
                supplied = original_obs.get('graph') if isinstance(original_obs.get('graph'), dict) else None
                claimed = (supplied or {}).get('preservation_sha256')
                if claimed:
                    from batchweaponiser.fmod.fmod_path_preservation import normalize_preservation_graph
                    checked = normalize_preservation_graph(
                        supplied, reader_sha256=supplied.get('reader_sha256') or original_obs.get('reader_sha256') or '',
                        expected_roots=supplied.get('roots') or [event_id])
                    if checked.get('preservation_sha256') != claimed or not checked.get('reachable_complete'):
                        raise ValueError('container graph hash, identity or completeness disagrees')
            nodes = graph['node_by_id']
            edges = graph['edges']
            if event_sounds:
                for identifier, value in nodes.items():
                    fingerprint = digest({'id': value.get('id'), 'entity': value.get('entity'),
                                          'path': value.get('path'), 'properties': value.get('properties')})
                    if identifier in observed_nodes and observed_nodes[identifier] != fingerprint:
                        raise ValueError('EventSound reachable content changed between Event root reads: ' + identifier)
                    observed_nodes[identifier] = fingerprint

            def node(identifier, entity):
                n = nodes[identifier]
                if n['entity'] != entity:
                    raise ValueError('container graph has the wrong entity: ' + identifier)
                return n

            def relationship_contract(n, field):
                return (graph.get('relationship_contracts') or {}).get('%s:%s' % (n['id'], field)) or {}

            def relation(n, field):
                key = '%s:%s' % (n['id'], field)
                ordered = (graph.get('ordered_relationships') or {}).get(key)
                if isinstance(ordered, list):
                    values = list(ordered)
                elif n.get('entity') == 'MultiSound' and field == 'sounds' and n.get('playlist_sound_ids'):
                    values = list(n['playlist_sound_ids'])
                else:
                    values = destinations_from_node(n, field, edges=edges)
                return [_guid(v) for v in values]

            def one(n, field, expected):
                meta = relationship_contract(n, field)
                if meta.get('cardinality') not in (None, 'ToOne'):
                    raise ValueError('container relationship cardinality differs: ' + field)
                actual = relation(n, field)
                if actual != ([] if expected is None else [_guid(expected) if expected else expected]):
                    raise ValueError('container relationship differs: ' + field)

            def many(n, field, expected):
                meta = relationship_contract(n, field)
                if meta.get('cardinality') not in (None, 'ToMany'):
                    raise ValueError('container relationship cardinality differs: ' + field)
                actual = relation(n, field)
                wanted = [_guid(v) for v in expected]
                if (set(actual) != set(wanted)
                        or (meta.get('ordered') and actual != wanted)):
                    raise ValueError('container membership differs: ' + field)

            def prop(n, field, expected):
                actual = (n.get('properties') or {}).get(field, n.get(field))
                if (type(actual) is bool or type(actual) not in (type(expected), int, float)
                        or actual != expected):
                    raise ValueError('container property differs: ' + field)

            event = node(event_id, 'Event')
            if event_sounds:
                many(event, 'references', [ref('op:' + op.id) for op in event_sounds if op.data['target_event'] == event_ref])
            event_tracks = [op for op in tracks if op.data['event'] == event_ref]
            event_returns = [op for op in returns if op.data['event'] == event_ref]
            event_marker_tracks = [op for op in marker_tracks if op.data['event'] == event_ref]
            if event_tracks:
                many(event, 'groupTracks', [ref('op:' + op.id) for op in event_tracks])
            elif event_ref in new_events and relation(event, 'groupTracks'):
                raise ValueError('this-plan new Event has an unplanned GroupTrack')
            if event_returns:
                many(event, 'returnTracks', [ref('op:' + op.id) for op in event_returns])
            elif event_ref in new_events and relation(event, 'returnTracks'):
                raise ValueError('this-plan new Event has an unplanned ReturnTrack')
            timeline_ids = relation(event, 'timeline')
            if len(timeline_ids) != 1:
                raise ValueError('container Event needs one Timeline')
            timeline = node(timeline_ids[0], 'Timeline'); one(timeline, 'event', event_id)
            planned_marker_ids = {ref('op:' + op.id) for op in event_marker_tracks}
            if event_ref in new_events:
                result['factory_side_effects'][event_id] = require_official_event_factory_side_effects(
                    graph, event_id, planned_marker_ids)
            if planned_marker_ids:
                actual_markers = relation(event, 'markerTracks')
                if not planned_marker_ids.issubset(set(actual_markers)):
                    raise ValueError('container membership differs: markerTracks')
            for track_op in event_tracks:
                track_id = ref('op:' + track_op.id); track = node(track_id, 'GroupTrack')
                one(track, 'event', event_id)
                mixer_ids = relation(track, 'mixerGroup')
                if len(mixer_ids) != 1:
                    raise ValueError('track needs one exact mixer group')
                mixer = node(mixer_ids[0], 'EventMixerGroup')
                one(mixer, 'groupTrack', track_id)
                prop(mixer, 'name', track_op.data['name'])
                multis = [op for op in ops if op.type == 'add_timeline_multi_instrument' and op.data['track'] == 'op:' + track_op.id]
                instruments = [op for op in event_sounds if op.data['track'] == 'op:' + track_op.id]
                programmers = [op for op in ops if op.type == 'add_timeline_programmer_sound' and op.data['track'] == 'op:' + track_op.id]
                modules = [op for op in ops if op in multis or op in instruments or op in programmers]
                module_ids = [ref('op:' + op.id) for op in modules]
                many(track, 'modules', module_ids)
                for sound_op in instruments:
                    sound_id = ref('op:' + sound_op.id); sound = node(sound_id, 'EventSound')
                    target_id = ref(sound_op.data['target_event']); target = node(target_id, 'Event')
                    one(sound, 'audioTrack', track_id); one(sound, 'parameter', timeline_ids[0])
                    one(sound, 'event', target_id); one(sound, 'owner', None); one(sound, 'playPercentage', None)
                    many(sound, 'parameters', []); many(sound, 'triggerConditions', [])
                    # Target Event.references is proved on the target's own bounded
                    # root read. The owner graph records the target as a reference
                    # leaf and must not require its outgoing edges.
                    prop(sound, 'name', sound_op.data['name'])
                    prop(sound, 'start', sound_op.data['start_seconds']); prop(sound, 'length', sound_op.data['length_seconds'])
                for sound_op in programmers:
                    sound_id = ref('op:' + sound_op.id); sound = node(sound_id, 'ProgrammerSound')
                    one(sound, 'audioTrack', track_id); one(sound, 'parameter', timeline_ids[0])
                    one(sound, 'owner', None)
                    prop(sound, 'start', sound_op.data['start_seconds']); prop(sound, 'length', sound_op.data['length_seconds'])
                for multi_op in multis:
                    multi_ref = 'op:' + multi_op.id; multi_id = ref(multi_ref); multi = node(multi_id, 'MultiSound')
                    one(multi, 'audioTrack', track_id); one(multi, 'parameter', timeline_ids[0])
                    one(multi, 'owner', None); one(multi, 'scattererOwner', None)
                    prop(multi, 'start', multi_op.data['start_seconds']); prop(multi, 'length', multi_op.data['length_seconds'])
                    for field in ('playlistMode', 'playbackMode'):
                        value = (multi.get('properties') or {}).get(field, multi.get(field))
                        if type(value) not in (int, float) or not math.isfinite(value):
                            raise ValueError('container mode is unreadable, not a known playback enum')
                    children = [op for op in ops if op.type == 'add_playlist_single_sound' and op.data['container'] == multi_ref]
                    many(multi, 'sounds', [ref('op:' + op.id) for op in children])
                    weights = [op for op in ops if op.type == 'initialize_playlist_weights' and op.data['container'] == multi_ref]
                    weight_map = {}
                    if weights:
                        if len(weights) != 1:
                            raise ValueError('duplicate weight initialization contract')
                        contract = weights[0]
                        from batchweaponiser.fmod.fmod_playlist_weights import validate_weight_receipt
                        data = {'container': multi_id, 'entries': [dict(sound=ref(e['sound']), percentage=e['percentage']) for e in contract.data['entries']]}
                        receipt = rows[contract.id]['details']
                        validate_weight_receipt(data, receipt, prior_created_ids=created_refs.values())
                        weight_map = {_guid(e['sound']): e for e in receipt['entries']}
                    many(multi, 'playPercentages', [_guid(e['weight']) for e in weight_map.values()])
                    for child_op in children:
                        child_id = ref('op:' + child_op.id); child = node(child_id, 'SingleSound')
                        prop(child, 'name', child_op.data['name']); one(child, 'owner', multi_id)
                        audio_ref = child_op.data['audio_file']
                        audio_id = ref(audio_ref) if audio_ref.startswith('op:') else _guid(audio_bindings[audio_ref])
                        node(audio_id, 'AudioFile'); one(child, 'audioFile', audio_id)
                        one(child, 'audioTrack', None); one(child, 'parameter', None)
                        weight = weight_map.get(child_id)
                        one(child, 'playPercentage', _guid(weight['weight']) if weight else None)
                        if weight:
                            w = node(_guid(weight['weight']), 'PlayPercentage')
                            one(w, 'owner', multi_id); one(w, 'sound', child_id); prop(w, 'percentage', weight['percentage'])
            for return_op in event_returns:
                track_id = ref('op:' + return_op.id); track = node(track_id, 'ReturnTrack')
                mixer_ids = relation(track, 'mixerReturn')
                if len(mixer_ids) != 1:
                    raise ValueError('return track needs one exact EventMixerReturn')
                mixer = node(mixer_ids[0], 'EventMixerReturn')
                prop(mixer, 'name', return_op.data['name'])
            for marker_op in event_marker_tracks:
                track_id = ref('op:' + marker_op.id); track = node(track_id, 'MarkerTrack')
                if event_ref in new_events:
                    default_ids = set(result['factory_side_effects'][event_id]['default_marker_tracks'])
                    if track_id in default_ids:
                        raise ValueError('official default MarkerTrack must not be treated as a planned create_marker_track result')
                children = [op for op in marker_objects if op.data.get('track') == 'op:' + marker_op.id]
                child_ids = [ref('op:' + op.id) for op in children]
                if child_ids:
                    actual = relation(track, 'markers')
                    if not set(child_ids).issubset(set(actual)):
                        raise ValueError('container membership differs: markers')
                for child_op in children:
                    entity = {
                        'add_named_marker': 'NamedMarker', 'add_loop_region': 'LoopRegion',
                        'add_sustain_point': 'SustainPoint', 'add_transition_marker': 'TransitionMarker',
                        'add_transition_region': 'TransitionRegion',
                    }[child_op.type]
                    child_id = ref('op:' + child_op.id); child = node(child_id, entity)
                    one(child, 'markerTrack', track_id)
                    one(child, 'timeline', timeline_ids[0])
                    if child_id not in relation(timeline, 'markers'):
                        raise ValueError('container membership differs: Timeline.markers')
                    if child_op.type in {'add_named_marker', 'add_loop_region'}:
                        prop(child, 'name', child_op.data['name'])
                    if 'position_seconds' in child_op.data:
                        prop(child, 'position', child_op.data['position_seconds'])
                    if 'length_seconds' in child_op.data:
                        prop(child, 'length', child_op.data['length_seconds'])
            # Existing marker hosts retain their modules, bound independently by the preview digest.
            if event_ref in new_events or not event_marker_tracks:
                many(timeline, 'modules', [ref('op:' + op.id) for op in ops
                    if op.type in {'add_timeline_multi_instrument', 'add_timeline_event_instrument', 'add_timeline_programmer_sound'} and op.data['event'] == event_ref])
        from batchweaponiser.fmod.fmod_fade_curves import verify_this_plan_fade_journal_in_container_graphs
        verify_this_plan_fade_journal_in_container_graphs(
            plan=plan, created_refs=created_refs, operation_results=operation_results,
            event_graphs=event_graphs,
        )
        result['passed'] = True
    except Exception as exc:
        result['problems'].append(str(exc))
    return result

