"""Private complete-reader overlay for ordered weight and mode-copy plans.

Predictions are not native results, permission, or runtime graph-delta evidence.
Never replace a complete reachable playlist with the cataloged scalar graph.
"""
from copy import deepcopy

from batchweaponiser.fmod.fmod_path_preservation import GUID, digest
from batchweaponiser.fmod.fmod_playlists import normalize_playlist_graph
from batchweaponiser.fmod.fmod_scalars import scalar_equal, SCALAR_ENTITIES


class PlaylistValidationProjection:
    def __init__(self, owner):
        self.owner = owner
        self.identity = None
        self.baselines = {}

    def eligible(self):
        kinds = {step.get('kind') for step in self.owner.steps} - {'projected_verification'}
        return (not self.owner.unknown and bool(kinds)
                and kinds <= {'playlist_weights_projection', 'playlist_modes_projection', 'scalar_projection'})

    def _identity(self):
        info = self.owner.adapter.check_connection()
        workspace = (info.details or {}).get('workspace_id')
        if (info.connected is not True or info.target != 'fmod'
                or type(info.project_path) is not str or not info.project_path
                or type(workspace) is not str or not GUID.fullmatch(workspace)
                or type(info.tool_version) is not str or not info.tool_version):
            raise ValueError('Playlist projection requires a complete live project identity')
        observed = (info.project_path, workspace.lower(), info.tool_version)
        if self.identity is None:
            self.identity = observed
        elif self.identity != observed:
            raise ValueError('Live project changed during playlist projection')
        return observed

    def _read(self, event_id, max_nodes):
        self._identity()
        observed = self.owner.adapter.inspect_event_playlists(event_id, max_nodes=max_nodes)
        self._identity()
        try:
            raw = observed['graph']
            normalized = normalize_playlist_graph(raw, reader_sha256=raw['reader_sha256'], ref=event_id)
            project = observed['project_identity']
            if (type(project) is not dict or set(project) != {
                    'connected', 'target', 'project_path', 'project_key', 'studio_version', 'workspace_id'}
                    or project['connected'] is not True or project['target'] != 'fmod'
                    or type(project['project_key']) is not str or not project['project_key']
                    or (project['project_path'], project['workspace_id'].lower(), project['studio_version']) != self.identity
                    or (raw['project_path'], raw['workspace_id'].lower()) != self.identity[:2]):
                raise ValueError('Complete playlist baseline belongs to another project')
            bound_hash = digest(dict(observation_sha256=normalized['playlist_sha256'], project_identity=project))
            if (observed.get('complete') is not True or observed.get('observed_stable') is not True
                    or observed.get('problems') != [] or not normalized['complete']
                    or bound_hash != observed.get('playlist_sha256')
                    or len(normalized['graph']['nodes']) > max_nodes):
                raise ValueError('Complete playlist baseline is unreadable or exceeds the reviewed limit')
            cached = self.baselines.get(event_id)
            if cached and cached['observation']['playlist_sha256'] != bound_hash:
                raise ValueError('Complete playlist baseline changed during ordered validation')
            if cached is None:
                self.baselines[event_id] = dict(observation=deepcopy(observed), max_nodes=max_nodes)
            return normalized, deepcopy(project)
        except Exception as exc:
            exc.details = {'observation': deepcopy(observed),
                'original_details': deepcopy(getattr(exc, 'details', None))}
            raise

    def inspect(self, ref, *, max_nodes):
        if (not self.owner.unknown
                and all(step.get('kind') == 'projected_verification' for step in self.owner.steps)):
            return self.owner.adapter.inspect_event_playlists(ref, max_nodes=max_nodes)
        if not self.eligible():
            raise ValueError('Cannot project playlist after unmodeled mutation families')
        found = self.owner.adapter.resolve(ref) or {}
        event_id = found.get('id')
        if event_id not in self.owner.events:
            raise ValueError('Playlist postcondition must use the exact projected owner Event')
        entry = self.owner._fresh(event_id)
        normalized, project = self._read(event_id, max_nodes)
        raw = deepcopy(normalized['graph'])
        nodes = {node['id']: node for node in raw['nodes']}
        original = {node['id']: node for node in entry['before']['nodes']}
        # Each projected field retains its own exact entity and original value;
        # permission and full runtime delta checks remain in their writers.
        fields = {'percentage': frozenset({'PlayPercentage'}), 'playlistMode': frozenset({'MultiSound'}),
                  'playbackMode': frozenset({'MultiSound'})}
        fields.update({field: SCALAR_ENTITIES[field] for (_,field), change in self.owner.fields.items()
                       if change['event_id'] == event_id and field in SCALAR_ENTITIES})
        # The copy source may not be edited, but its reviewed fields are still
        # evidence. Never accept contradictory stable snapshots just because
        # the target's projected values can satisfy a postcondition.
        for identifier, baseline in original.items():
            for field, entities in fields.items():
                if baseline['entity'] not in entities or field not in baseline.get('properties', {}):
                    continue
                node = nodes.get(identifier)
                if (not node or node['entity'] != baseline['entity']
                        or (node['path'] or identifier) != baseline['path']
                        or field not in node['properties']
                        or not scalar_equal(node['properties'][field], baseline['properties'][field])):
                    error = ValueError('Complete reader and reviewed playlist baseline disagree')
                    error.details = dict(phase='playlist_baseline_consistency', object_id=identifier, field=field,
                        complete_playlist_observation=deepcopy(self.baselines[event_id]['observation']),
                        original_event_graph=deepcopy(entry['before']))
                    raise error
        for (identifier, field), change in self.owner.fields.items():
            if change['event_id'] != event_id:
                continue
            node, baseline = nodes.get(identifier), original.get(identifier)
            if (field not in fields or not node or not baseline
                    or node['entity'] not in fields[field] or node['entity'] != baseline['entity']
                    or (node['path'] or identifier) != baseline['path']
                    or field not in node['properties'] or field not in baseline['properties']
                    or not scalar_equal(node['properties'][field], baseline['properties'][field])):
                raise ValueError('Complete reader and original playlist edit graph disagree')
            node['properties'][field] = deepcopy(change['value'])
        projected = normalize_playlist_graph(raw, reader_sha256=raw['reader_sha256'], ref=event_id)
        if not projected['complete'] or projected['problems']:
            raise ValueError('Projected complete playlist configuration is invalid')
        projected.update(project_identity=project, observed_stable=True, projection_only=True)
        projected['playlist_sha256'] = digest(dict(
            observation_sha256=projected['playlist_sha256'], project_identity=project))
        return projected

    def report(self):
        for event_id, cached in list(self.baselines.items()):
            self.owner._fresh(event_id)
            self._read(event_id, cached['max_nodes'])
        return {event_id: dict(before_playlist_sha256=cached['observation']['playlist_sha256'],
                    project_identity=deepcopy(cached['observation']['project_identity']),
                    max_nodes=cached['max_nodes'], runtime_verification_required=True)
                for event_id, cached in sorted(self.baselines.items())}
