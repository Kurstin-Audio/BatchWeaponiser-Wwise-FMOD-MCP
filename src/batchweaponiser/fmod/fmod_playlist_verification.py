"""Exact playlist configuration postconditions; never infer native enum meanings."""
from copy import deepcopy
import math
import re

from batchweaponiser.fmod.fmod_path_preservation import GUID, digest
from batchweaponiser.fmod.fmod_playlists import normalize_playlist_graph


def playlist_check_refs(data):
    refs = [data.get('ref'), data.get('event')]
    expected = data.get('expected')
    if type(expected) is dict and type(expected.get('entries')) is list:
        for entry in expected['entries']:
            if type(entry) is dict:
                refs.extend((entry.get('sound'), entry.get('audio_file') if 'audio_file' in entry else entry.get('event_ref')))
    return refs


def validate_playlist_check(data):
    from batchweaponiser.fmod.fmod_plan import is_plan_ref
    if data.get('check') != 'playlist_configuration' or set(data) - {
        'ref', 'event', 'check', 'expected', 'max_nodes',
        'declared_targets', 'touches_metadata', 'touches_disk'}:
        raise ValueError('playlist_configuration requires only exact configuration fields')
    if any(type(ref) is not str or not is_plan_ref(ref) for ref in playlist_check_refs(data)):
        raise ValueError('playlist_configuration requires exact object references')
    expected = data.get('expected')
    if type(expected) is not dict or set(expected) != {'playlist_mode', 'playback_mode', 'entries'}:
        raise ValueError('playlist_configuration requires modes and the complete entries vector')
    for field in ('playlist_mode', 'playback_mode'):
        if type(expected[field]) is not int or not 0 <= expected[field] <= 2147483647:
            raise ValueError('playlist modes must be explicit native integers, not semantic names')
    entries = expected['entries']
    if type(entries) is not list or not 1 <= len(entries) <= 500:
        raise ValueError('playlist_configuration requires 1..500 complete entries')
    seen = set()
    for entry in entries:
        if type(entry) is not dict or set(entry) not in (
                {'sound', 'audio_file', 'percentage'}, {'sound', 'event_ref', 'percentage'}):
            raise ValueError('playlist entry requires sound, percentage (or null) and exactly one audio_file or event_ref')
        key = entry['sound'].lower() if GUID.fullmatch(entry['sound']) else entry['sound']
        if key in seen:
            raise ValueError('playlist_configuration has duplicate sounds')
        seen.add(key)
        value = entry['percentage']
        try:
            valid = value is None or (type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 100)
        except OverflowError:
            valid = False
        if not valid:
            raise ValueError('playlist percentage must be null or finite in 0..100')
    limit = data.get('max_nodes', 2000)
    if type(limit) is not int or not 1 <= limit <= 10000:
        raise ValueError('playlist max_nodes must be an integer in 1..10000')


def verify_playlist_configuration(adapter, data):
    from batchweaponiser.fmod.fmod_verify import FmodVerificationError
    validate_playlist_check(data)
    result = dict(check='playlist_configuration', ref=data['ref'], event=data['event'],
                  expected=deepcopy(data['expected']), passed=False, observations=[],
                  writes_performed=False, playback_semantics_verified=False,
                  event_reference_dependencies_verified=False,
                  external_consumers_verified=False, build_output_verified=False,
                  basis='complete_reachable_playlist_configuration', other_properties_unconstrained=True)
    try:
        def identity():
            info = adapter.check_connection()
            workspace = (info.details or {}).get('workspace_id')
            if (info.connected is not True or info.target != 'fmod'
                    or type(info.project_path) is not str or not info.project_path
                    or type(workspace) is not str or not GUID.fullmatch(workspace) or not info.tool_version):
                raise ValueError('playlist verification requires a live exact project identity')
            return (info.project_path, workspace.lower(), info.tool_version)

        before = identity()
        # Only the original live identity can establish Windows spelling
        # aliases. A forward-slash //root, relative path or POSIX backslash
        # does not prove Windows semantics, even on a Windows client host.
        windows_path = bool(re.match(r'^[A-Za-z]:[\\/]|^\\\\[^\\]', before[0]))
        def path_key(path):
            if type(path) is not str or not path:
                raise ValueError('playlist project path is unreadable')
            return path.replace('\\', '/').lower() if windows_path else path
        def same_identity(candidate):
            return path_key(candidate[0]) == path_key(before[0]) and candidate[1:] == before[1:]
        bindings = {}
        def resolve(ref, entity):
            found = adapter.resolve(ref)
            if (type(found) is not dict or found.get('entity') != entity or found.get('isValid') is not True
                    or type(found.get('id')) is not str or not GUID.fullmatch(found['id'])):
                raise ValueError('playlist reference is not a live ' + entity + ': ' + ref)
            if ref in bindings and bindings[ref] != found:
                raise ValueError('playlist reference changed during verification')
            bindings[ref] = deepcopy(found)
            return found['id'].lower()

        event_id = resolve(data['event'], 'Event')
        target_id = resolve(data['ref'], 'MultiSound')
        expected = deepcopy(data['expected'])
        for entry in expected['entries']:
            is_audio = 'audio_file' in entry
            entry['sound'] = resolve(entry['sound'], 'SingleSound' if is_audio else 'EventSound')
            field = 'audio_file' if is_audio else 'event_ref'
            entry[field] = resolve(entry[field], 'AudioFile' if is_audio else 'Event')
        if len({e['sound'] for e in expected['entries']}) != len(expected['entries']):
            raise ValueError('playlist references alias the same sound')
        graphs = []
        for _ in range(2):
            observed = adapter.inspect_event_playlists(event_id, max_nodes=data.get('max_nodes', 2000))
            result['observations'].append(deepcopy(observed))
            raw = observed['graph']
            verified = normalize_playlist_graph(raw, reader_sha256=raw['reader_sha256'], ref=event_id)
            project = observed.get('project_identity')
            if (type(project) is not dict or set(project) != {'connected', 'target', 'project_path', 'project_key', 'studio_version', 'workspace_id'}
                    or project['connected'] is not True or project['target'] != 'fmod'
                    or type(project['project_key']) is not str or not project['project_key']
                    or not same_identity((project['project_path'], project['workspace_id'].lower(), project['studio_version']))):
                raise ValueError('playlist reader project identity is missing or changed')
            # The adapter wraps the normalized graph hash in project/version
            # identity. Comparing that envelope to a bare graph hash is wrong.
            bound_hash = digest({'observation_sha256': verified['playlist_sha256'], 'project_identity': project})
            if (observed.get('complete') is not True or observed.get('observed_stable') is not True
                    or observed.get('problems') != [] or not verified['complete']
                    or bound_hash != observed.get('playlist_sha256')
                    or path_key(raw['project_path']) != path_key(before[0])
                    or raw['workspace_id'].lower() != before[1]):
                raise ValueError('playlist graph is incomplete, changed or belongs to another project')
            verified['playlist_sha256'] = bound_hash
            graphs.append(verified)
        if graphs[0]['playlist_sha256'] != graphs[1]['playlist_sha256']:
            raise ValueError('playlist graph changed between independent reads')
        graph = graphs[1]
        nodes = {n['id'].lower(): n for n in graph['graph']['nodes']}
        for found in bindings.values():
            node = nodes.get(found['id'].lower())
            if (not node or node['entity'] != found['entity']
                    or (node['path'] != found.get('path') and not (node['entity'] == 'AudioFile' and node['path'] is None))):
                raise ValueError('playlist resolved identity differs from the complete graph')

        def link(identifier, field, many=False):
            row = nodes[identifier]['relationships'][field]
            if row['cardinality'] != ('ToMany' if many else 'ToOne'):
                raise ValueError('playlist ownership cardinality differs: ' + field)
            return [v.lower() for v in row['destinations']]

        def unique_placement(identifier, expected_links):
            incoming = []
            for source, node in nodes.items():
                for field in ('sounds', 'sound', 'modules'):
                    # PlayPercentage.sound is a weighting reference, not a
                    # container placement; normalization already checks it.
                    if field == 'sound' and node['entity'] == 'PlayPercentage':
                        continue
                    relation = node['relationships'].get(field)
                    if relation and identifier in [v.lower() for v in relation['destinations']]:
                        # AudioFile.sounds is the audioFile inverse, not a
                        # playlist owner. Keep its reciprocal check explicit.
                        if field == 'sounds' and node['entity'] == 'AudioFile':
                            if link(identifier, 'audioFile') != [source]:
                                raise ValueError('playlist AudioFile inverse disagrees')
                            continue
                        incoming.append((source, field))
            if sorted(incoming) != sorted(expected_links):
                raise ValueError('playlist has shared or conflicting incoming placement')

        # Reachable referenced Events are not ownership. Follow only reciprocal
        # container placement, ending at this exact Event's track and sheet.
        current = target_id; seen = set()
        while True:
            if current in seen or len(seen) >= 64:
                raise ValueError('playlist ownership is cyclic or too deep')
            seen.add(current)
            owner = link(current, 'owner')
            scatterer = link(current, 'scattererOwner') if nodes[current]['entity'] == 'MultiSound' else []
            tracks, sheets = link(current, 'audioTrack'), link(current, 'parameter')
            if owner or scatterer:
                if tracks or sheets or (owner and scatterer):
                    raise ValueError('playlist has conflicting ownership')
                parent = (owner or scatterer)[0]
                field = 'sounds' if owner else 'sound'
                if (nodes[parent]['entity'] != ('MultiSound' if owner else 'SoundScatterer')
                        or link(parent, field, bool(owner)).count(current) != 1):
                    raise ValueError('playlist owner is not reciprocal')
                unique_placement(current, [(parent, field)])
                current = parent
                continue
            if len(tracks) != 1 or len(sheets) != 1:
                raise ValueError('playlist needs one track and sheet')
            track, sheet = tracks[0], sheets[0]
            if (nodes[track]['entity'] != 'GroupTrack' or nodes[sheet]['entity'] not in {'Timeline', 'ParameterProxy'}
                    or link(track, 'event') != [event_id] or link(sheet, 'event') != [event_id]
                    or track not in link(event_id, 'groupTracks', True)
                    or sheet not in link(event_id, 'timeline' if nodes[sheet]['entity'] == 'Timeline' else 'parameters', nodes[sheet]['entity'] != 'Timeline')
                    or current not in link(track, 'modules', True) or current not in link(sheet, 'modules', True)):
                raise ValueError('playlist is not owned by the exact Event')
            unique_placement(current, [(track, 'modules'), (sheet, 'modules')])
            break
        container = next(c for c in graph['containers'] if c['id'].lower() == target_id)
        if container['ordered'] is not True:
            raise ValueError('playlist order is unknown; cannot prove the reviewed sequence')
        link(target_id, 'playPercentages', True)  # Missing is not an empty weight set.
        props = container['playlist_properties']
        actual = {'playlist_mode': props.get('playlistMode'), 'playback_mode': props.get('playbackMode'), 'entries': []}
        if any(type(actual[k]) is not int for k in ('playlist_mode', 'playback_mode')):
            raise ValueError('playlist native mode evidence is unreadable')
        for entry in container['entries']:
            child = entry['id'].lower()
            if (entry['entity'] not in {'SingleSound', 'EventSound'}
                    or link(child, 'audioTrack') or link(child, 'parameter')):
                raise ValueError('playlist entry is not an exclusively owned SingleSound or EventSound')
            unique_placement(child, [(target_id, 'sounds')])
            weight = entry['play_percentage']
            if link(child, 'playPercentage') != ([] if weight is None else [weight['id'].lower()]):
                raise ValueError('playlist weight presence is not explicitly confirmed')
            is_audio = entry['entity'] == 'SingleSound'
            field, inverse = ('audioFile', 'sounds') if is_audio else ('event', 'references')
            destinations = link(child, field)
            if len(destinations) != 1:
                raise ValueError('playlist entry requires one exact ' + field)
            destination = destinations[0]
            if (nodes[destination]['entity'] != ('AudioFile' if is_audio else 'Event')
                    or link(destination, inverse, True).count(child) != 1):
                raise ValueError('playlist target inverse membership is missing or inconsistent')
            # references is a dependency inverse, never container placement.
            # Check other reachable Events without claiming a global census or
            # safe playback/cycle/bank dependencies outside this observation.
            if not is_audio:
                for identifier, node in nodes.items():
                    relation = node['relationships'].get('references')
                    if (node['entity'] == 'Event' and identifier != destination and relation
                            and child in [v.lower() for v in relation['destinations']]):
                        raise ValueError('playlist Event inverse disagrees with its exact target')
            other = nodes[child]['relationships'].get('event' if is_audio else 'audioFile')
            if other and other['destinations']:
                raise ValueError('playlist entry has conflicting typed target relationships')
            percentage = None if weight is None else weight['properties']['percentage']
            if weight is not None and (type(percentage) not in (int, float) or not math.isfinite(percentage) or not 0 <= percentage <= 100):
                raise ValueError('playlist percentage evidence is unreadable')
            actual['entries'].append(dict(sound=child, percentage=percentage,
                **{('audio_file' if is_audio else 'event_ref'): destination}))
        result.update(actual=actual, resolved_expected=expected, playlist_sha256=graph['playlist_sha256'])
        for ref, found in bindings.items():
            if adapter.resolve(ref) != found:
                raise ValueError('playlist reference changed during verification')
        if not same_identity(identity()):
            raise ValueError('playlist project identity changed during verification')
        if actual != expected:
            raise ValueError('playlist configuration differs from the complete reviewed vector')
        result['passed'] = True
        return result
    except Exception as exc:
        result['observation_error'] = dict(type=type(exc).__name__, message=str(exc),
            details=deepcopy(getattr(exc, 'details', None)))
        raise FmodVerificationError(str(exc), **result) from exc
