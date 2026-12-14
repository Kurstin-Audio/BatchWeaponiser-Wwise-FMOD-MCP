"""Full tombstone-aware read evidence; never AudioFile creation ownership."""
from copy import deepcopy
import json

from batchweaponiser.fmod.fmod_audio_consumers import _guid, _path
from batchweaponiser.fmod.fmod_source_sync import _hash
from batchweaponiser.fmod.fmod_source_sync_authorization import _digest, _relative

RAW_FIELDS = ('schema', 'project_path', 'workspace_id', 'audio_files', 'problems', 'truncated', 'error')


def normalize_audio_import_census(payload, *, reader_sha256, max_nodes=10000):
    result = {'schema': 1, 'complete': False, 'census_sha256': None, 'reader_sha256': reader_sha256,
        'node_limit': max_nodes, 'project_path': None, 'workspace_id': None, 'audio_files': [],
        'problems': [], 'truncated': False, 'error': None,
        'filesystem_ownership_verified': False, 'authorization_verified': False, 'executable': False}
    try:
        if type(payload) is not dict:
            raise ValueError('Full AudioFile census is not an object')
        # Retain actual partial read/error data before validation. Unknown or
        # malformed evidence never gets a usable hash or absence interpretation.
        for k in ('project_path', 'workspace_id', 'audio_files', 'truncated', 'error'):
            if k in payload:
                result[k] = deepcopy(payload[k])
        if type(payload.get('problems')) is list and all(type(p) is str for p in payload['problems']):
            result['problems'] = list(payload['problems'])
        else:
            raise ValueError('Full AudioFile problems are unreadable')
        if (type(max_nodes) is not int or not 1 <= max_nodes <= 20000 or not _digest(reader_sha256)
                or set(payload) != set(RAW_FIELDS) or type(payload['schema']) is not int or payload['schema'] != 1):
            raise ValueError('Full AudioFile census schema/reader/budget is invalid')
        if len(json.dumps(payload, ensure_ascii=False, allow_nan=False).encode('utf-8')) > 4 * 1024**2:
            raise ValueError('Full AudioFile census byte budget exceeded')
        _path(payload['project_path'])
        if _guid(payload['workspace_id']) != payload['workspace_id']:
            raise ValueError('Full AudioFile workspace GUID is noncanonical')
        if payload['truncated'] is not False or payload['error'] is not None:
            raise ValueError('Full AudioFile read failed or is truncated/unknown')
        rows = result['audio_files']
        if type(rows) is not list or len(rows) > max_nodes:
            raise ValueError('Full AudioFile rows exceed the requested budget or are unreadable')
        seen = set()
        for row in rows:
            if (type(row) is not dict or set(row) != {'id', 'entity', 'isValid', 'assetPath'}
                    or row['entity'] != 'AudioFile' or type(row['isValid']) is not bool):
                raise ValueError('Full AudioFile identity/type/validity is unknown')
            identifier = _guid(row['id'])
            if identifier != row['id'] or identifier in seen:
                raise ValueError('Full AudioFile GUID is duplicate/noncanonical')
            seen.add(identifier)
            if row['isValid']:
                _relative(row['assetPath'])
            elif row['assetPath'] is not None:
                raise ValueError('Tombstone must not expose a live assetPath')
        rows.sort(key=lambda row: row['id'])
        if result['problems']:
            raise ValueError('Full AudioFile census contains read problems')
        result['complete'] = True
        result['census_sha256'] = _hash({k: result[k] for k in
            ('schema', 'project_path', 'workspace_id', 'audio_files', 'reader_sha256', 'node_limit')})
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError) as exc:
        result['problems'].append(str(exc))
    return result
