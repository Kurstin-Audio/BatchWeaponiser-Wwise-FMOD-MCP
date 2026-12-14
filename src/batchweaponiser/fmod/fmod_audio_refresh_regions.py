"""Typed stable region evidence, not a refresh plan or routing qualification."""
from copy import deepcopy
import math

from batchweaponiser.fmod.fmod_audio_consumers import _guid, normalize_audio_consumers
from batchweaponiser.fmod.fmod_source_sync import _hash
from batchweaponiser.fmod.fmod_source_sync_authorization import _digest

NUMERIC = {'start', 'length', 'derivedStartPoint', 'derivedEndPoint', 'startOffset', 'timelockedOffset', 'pitch'}
FLAGS = {'isAsync', 'isCutoff', 'looping'}
RELATIONS = {'audioFile', 'audioTrack', 'owner', 'parameter'}


def normalize_refresh_regions(payload, *, reader_sha256, census_reader_sha256, assets_root):
    result = deepcopy(payload) if type(payload) is dict else {}
    problems = result.get('problems')
    problems = list(problems) if type(problems) is list and all(type(x) is str for x in problems) else ['invalid problems array']
    result.update(complete=False, regions_sha256=None, reader_sha256=reader_sha256,
        routing_verified=False, refresh_effects_verified=False, executable=False)
    try:
        if (type(result.get('schema')) is not int or result['schema'] != 1
                or result.get('truncated') is not False or not _digest(reader_sha256)):
            raise ValueError('invalid refresh-region envelope or reader')
        census = normalize_audio_consumers(result.get('census'), reader_sha256=census_reader_sha256, assets_root=assets_root)
        result['census'] = census
        if not census['single_sound_consumers_complete'] or census.get('schema') != 1:
            raise ValueError('incomplete region consumer census')
        if any(result.get(key) != census.get(key) for key in ('project_path', 'workspace_id')):
            raise ValueError('region/census project identity mismatch')
        regions = result.get('regions')
        if type(regions) is not list or len(regions) > 20000:
            raise ValueError('unbounded region list')
        sounds = {row['id']: row['audio_file_id'] for row in census['sounds']}
        seen = set()
        for row in regions:
            if type(row) is not dict or set(row) != {'id', 'fields', 'relationships'}:
                raise ValueError('invalid region shape')
            identifier = _guid(row['id'])
            if identifier in seen or identifier not in sounds: raise ValueError('duplicate/unknown region')
            seen.add(identifier)
            fields = row['fields']; links = row['relationships']
            if type(fields) is not dict or set(fields) != NUMERIC | FLAGS:
                raise ValueError('missing/unknown region field')
            if any(type(fields[k]) not in (int, float) or not math.isfinite(fields[k]) for k in NUMERIC):
                raise ValueError('nonfinite/untyped region numeric field')
            if any(type(fields[k]) is not bool for k in FLAGS): raise ValueError('untyped region flag')
            if type(links) is not dict or set(links) != RELATIONS: raise ValueError('missing region relationship')
            for ref in links.values():
                if ref is not None:
                    if type(ref) is not dict or set(ref) != {'id', 'entity'}: raise ValueError('invalid region reference')
                    _guid(ref['id'])
                    if type(ref['entity']) is not str or not ref['entity'] or len(ref['entity']) > 128:
                        raise ValueError('unknown region reference type')
            audio = links['audioFile']
            if (audio['id'] if audio else None) != sounds[identifier] or (audio and audio['entity'] != 'AudioFile'):
                raise ValueError('region AudioFile differs from census')
        if seen != set(sounds): raise ValueError('missing census region')
        result['regions'] = sorted(regions, key=lambda row: row['id'])
    except (ValueError, TypeError, KeyError, OverflowError) as exc:
        problems.append(str(exc))
    result['problems'] = sorted(set(problems))
    if not result['problems']:
        result['complete'] = True
        result['regions_sha256'] = _hash(result)
    return result
