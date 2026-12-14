"""Cross-checked region/routing state, not predicted refresh side effects."""
from batchweaponiser.fmod.fmod_audio_refresh_regions import normalize_refresh_regions, NUMERIC
from batchweaponiser.fmod.fmod_audio_reference_graph import normalize_audio_reference_graph
from batchweaponiser.fmod.fmod_source_sync import _hash


def normalize_refresh_routing(regions, references):
    result = {'complete': False, 'routing_sha256': None, 'regions': None, 'references': None,
        'tracks': [], 'buses': [], 'problems': [], 'enum_semantics_verified': False,
        'refresh_effects_verified': False, 'authorization_verified': False, 'executable': False}
    try:
        if (regions.get('complete') is not True or references.get('complete') is not True
                or regions.get('problems') != [] or references.get('problems') != []):
            raise ValueError('outer region/reference observation was refused')
        census = regions['census']
        checked = normalize_refresh_regions(regions, reader_sha256=regions.get('reader_sha256'),
            census_reader_sha256=census.get('reader_sha256'), assets_root=census.get('assets_root'))
        result['regions'] = checked
        if not checked['complete'] or checked['regions_sha256'] != regions.get('regions_sha256'):
            raise ValueError('region evidence is incomplete or changed')
        graph = references['graph']
        verified = normalize_audio_reference_graph(graph, reader_sha256=graph.get('reader_sha256'), consumer_evidence=checked['census'])
        result['references'] = verified
        if not verified['complete'] or verified['reference_sha256'] != references.get('reference_sha256'):
            raise ValueError('routing graph is incomplete or changed')
        nodes = {row['id']: row for row in verified['graph']['nodes']}
        def one(node, key, *, required=True):
            link = node['relationships'].get(key)
            if not link or link['cardinality'] != 'ToOne' or (required and len(link['destinations']) != 1):
                raise ValueError('missing routing ToOne: ' + node['id'] + '.' + key)
            return nodes[link['destinations'][0]] if link['destinations'] else None
        for region in checked['regions']:
            node = nodes[region['id']]
            for key, value in region['fields'].items():
                actual = node['properties'].get(key)
                typed = type(actual) in (int, float) if key in NUMERIC else type(actual) is bool
                if not typed or actual != value: raise ValueError('region field differs from graph: ' + region['id'] + '.' + key)
            for key, expected in region['relationships'].items():
                target = one(node, key, required=False)
                if (None if target is None else {'id': target['id'], 'entity': target['entity']}) != expected:
                    raise ValueError('region placement differs from graph: ' + region['id'] + '.' + key)
                if target is not None and ((key == 'audioTrack' and target['entity'] not in {'GroupTrack', 'MasterTrack'})
                        or (key == 'owner' and target['entity'] not in {'MultiSound', 'SoundScatterer'})):
                    raise ValueError('unsupported region routing owner type')
        # Snapshot ALL reachable buses, not only direct consumers. Upstream
        # automatic-format changes may propagate beyond a single Event track.
        bus_types = {'EventMixerGroup', 'EventMixerMaster', 'MixerInput', 'MixerGroup', 'MixerMaster', 'MixerReturn'}
        buses = {key: row for key, row in nodes.items() if row['entity'] in bus_types or 'overridingInputFormat' in row['properties']
                 or 'panner' in row['relationships'] or 'effectChain' in row['relationships']}
        outputs = {}
        for key, bus in sorted(buses.items()):
            input_format = bus['properties'].get('overridingInputFormat')
            if type(input_format) is not int: raise ValueError('unknown bus input format: ' + key)
            panner, chain = one(bus, 'panner'), one(bus, 'effectChain')
            if panner['entity'] != 'MixerBusPanner' or chain['entity'] != 'MixerBusEffectChain':
                raise ValueError('unknown routing panner/effect chain type')
            if one(panner, 'bus')['id'] != key or one(chain, 'bus')['id'] != key:
                raise ValueError('routing component inverse differs from bus')
            output_format = panner['properties'].get('overridingOutputFormat')
            if type(output_format) is not int: raise ValueError('unknown panner output format')
            output = one(bus, 'output', required=False)
            if output is not None and output['id'] not in buses: raise ValueError('bus output is not a verified bus')
            outputs[key] = output['id'] if output else None
            result['buses'].append({'id': key, 'entity': bus['entity'], 'input_format_raw': input_format,
                'output_format_raw': output_format, 'panner_id': panner['id'], 'effect_chain_id': chain['id'], 'output_id': outputs[key]})
        settled = set()
        for key in outputs:
            active = set(); cursor = key
            while cursor is not None and cursor not in settled:
                if cursor in active: raise ValueError('cyclic bus output routing')
                active.add(cursor); cursor = outputs[cursor]
            settled.update(active)
        for key, track in sorted(nodes.items()):
            if track['entity'] not in {'GroupTrack', 'MasterTrack'}: continue
            mixer = one(track, 'mixerGroup')
            expected_type = 'EventMixerGroup' if track['entity'] == 'GroupTrack' else 'EventMixerMaster'
            if mixer['id'] not in buses or mixer['entity'] != expected_type or one(mixer, 'groupTrack')['id'] != key:
                raise ValueError('track/mixer group inverse or type mismatch')
            event = one(track, 'event')
            if event['entity'] not in {'Event', 'Snapshot'}: raise ValueError('unknown track event')
            result['tracks'].append({'id': key, 'event_id': event['id'], 'mixer_id': mixer['id']})
        result['complete'] = True
        result['routing_sha256'] = _hash(result)
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
        result['problems'].append(str(exc))
    return result
