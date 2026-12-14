"""Complete immutable sync diagnostics, without increasing per-record budgets.

Only the owning lifecycle supplies a pinned, authorized state path. This codec
confers no project-write permission and never cleans up or overwrites a file.
Large JSON is split losslessly; its final manifest is published last. Partial
fragments after failure are diagnostics, never a completed report.
"""
from copy import deepcopy
import hashlib
import json
from pathlib import Path

from batchweaponiser.fmod import fmod_source_sync_backup as storage
from batchweaponiser.fmod.fmod_source_sync import _chain


_FORMAT = 'fmod_sync_complete_json_v1'
_FRAGMENT_BYTES = 4 * 1024**2


class SyncReportError(ValueError):
    def __init__(self, details):
        super().__init__('Complete sync report could not be published')
        self.details = deepcopy(details)


def read_complete_json(path, digest):
    """Read and reauthenticate all exact fragments of an owned report."""
    path = Path(path); parents = _chain(path.parent)
    index = storage._read_json(path, digest)
    if type(index) is not dict or index.get('format') != _FORMAT:
        return index
    if (set(index) != {'format', 'record', 'fragments'} or type(index['record']) is not dict
            or set(index['record']) != {'name', 'sha256', 'bytes'}
            or index['record']['name'] != path.name or type(index['record']['bytes']) is not int
            or index['record']['bytes'] <= storage._JSON_LIMIT
            or type(index['fragments']) is not list or not index['fragments']):
        raise ValueError('Complete report manifest is malformed')
    parts = []; receipts = []; offset = 0
    for number, receipt in enumerate(index['fragments']):
        name = path.stem + '-fragment-' + str(number).zfill(5) + '.json'
        if (type(receipt) is not dict or set(receipt) != {'name', 'sha256', 'offset', 'bytes'}
                or receipt['name'] != name or type(receipt['offset']) is not int or receipt['offset'] != offset
                or type(receipt['bytes']) is not int or receipt['bytes'] <= 0):
            raise ValueError('Complete report fragment receipt is malformed')
        fragment = storage._read_json(path.parent/name, receipt['sha256'])
        if (type(fragment) is not dict or set(fragment) != {'format', 'record_sha256', 'index', 'offset', 'data'}
                or fragment['format'] != _FORMAT or fragment['record_sha256'] != index['record']['sha256']
                or type(fragment['index']) is not int or fragment['index'] != number
                or type(fragment['offset']) is not int or fragment['offset'] != offset
                or type(fragment['data']) is not str):
            raise ValueError('Complete report fragment identity differs')
        data = fragment['data'].encode('ascii')
        if len(data) != receipt['bytes']: raise ValueError('Complete report fragment length differs')
        parts.append(data); offset += len(data); receipts.append((receipt, fragment))
    raw = b''.join(parts)
    if offset != index['record']['bytes'] or hashlib.sha256(raw).hexdigest() != index['record']['sha256']:
        raise ValueError('Complete report content digest differs')
    value = json.loads(raw)
    if storage._encode(value) != raw: raise ValueError('Complete report is not canonical JSON')
    for receipt, fragment in receipts:
        if storage._read_json(path.parent/receipt['name'], receipt['sha256']) != fragment:
            raise ValueError('Complete report fragment changed during read')
    if storage._read_json(path, digest) != index or _chain(path.parent) != parents:
        raise ValueError('Complete report changed during read')
    return value


def write_complete_json(path, value, *, write_record=None):
    """Preserve every byte; keep the existing exclusive JSON size cap intact."""
    path = Path(path); write = storage._exclusive_json if write_record is None else write_record
    raw = storage._encode(value)
    if len(raw) <= storage._JSON_LIMIT: return write(path, value)
    parents = _chain(path.parent); expected = hashlib.sha256(raw).hexdigest()
    fragment_bytes = min(_FRAGMENT_BYTES, (storage._JSON_LIMIT - 1024)//2)
    if fragment_bytes <= 0: raise ValueError('Complete report fragment budget is insufficient')
    evidence = {'record_path': str(path), 'record_sha256': expected, 'record_bytes': len(raw),
                'fragments': [], 'fragment_write_intent': None, 'complete': False,
                'manifest_write_attempted': False, 'manifest_receipt': None}
    try:
        for offset in range(0, len(raw), fragment_bytes):
            number = len(evidence['fragments']); data = raw[offset:offset+fragment_bytes]
            name = path.stem + '-fragment-' + str(number).zfill(5) + '.json'
            payload = {'format': _FORMAT, 'record_sha256': expected, 'index': number,
                       'offset': offset, 'data': data.decode('ascii')}
            evidence['fragment_write_intent'] = {'name': name, 'offset': offset, 'bytes': len(data),
                                                'sha256': hashlib.sha256(storage._encode(payload)).hexdigest()}
            digest = write(path.parent/name, payload)
            evidence['fragments'].append({'name': name, 'sha256': digest, 'offset': offset, 'bytes': len(data)})
            evidence['fragment_write_intent'] = None
            if _chain(path.parent) != parents: raise ValueError('Complete report directory changed')
        index = {'format': _FORMAT, 'record': {'name': path.name, 'sha256': expected, 'bytes': len(raw)},
                 'fragments': deepcopy(evidence['fragments'])}
        evidence['manifest_write_attempted'] = True
        digest = write(path, index)
        evidence['manifest_receipt'] = {'path': str(path), 'sha256': digest}
        if storage._encode(read_complete_json(path, digest)) != raw or _chain(path.parent) != parents:
            raise ValueError('Complete report failed its full readback')
        return digest
    except BaseException as exc:
        evidence['error'] = {'type': type(exc).__name__, 'message': str(exc)}
        if not isinstance(exc, Exception): raise exc from SyncReportError(evidence)
        raise SyncReportError(evidence) from exc
