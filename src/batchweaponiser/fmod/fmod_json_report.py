"""Read a fixed Bridge's complete JSON report without executing/retrying writes.

The caller must authenticate the session/manifest under its original Token and
continuous lease. Digest agreement is transport integrity, not native completion,
filesystem ownership or durable publication. Persist this complete evidence in
the owner's finally path BEFORE digest-acknowledging session close.
"""
from __future__ import annotations

import hashlib
import json
import math
import re

CHUNK_BYTES = 65536
MAX_BYTES = 64 * 1024 * 1024
MAX_VALUES = 16_000_000  # Ten bounded actor states plus diagnostics/error fields.
_HASH = re.compile(r'[0-9a-f]{64}\Z')
_HEX = re.compile(r'(?:[0-9a-f]{2})+\Z')


def read_json_report(manifest, *, fetch, guard, evidence):
    """Retrieve once using trusted read-only fetch(offset) and identity guards.

    A failed attempt retains all acknowledged chunks and the invalid last reply;
    it never executes, closes, retries, deletes or synthesizes a successful report.
    A fresh later read requires the owning host's separate reconciliation decision.
    """
    if type(evidence) is not dict or evidence:
        raise ValueError('JSON report read requires fresh evidence')
    evidence.update(phase='manifest', completed=False, state_uncertain=False,
                    requests=0, received_bytes=0, chunks=[], error=None,
                    native_effects_qualified=False, durable_publication_verified=False)
    try:
        if (type(manifest) is not dict or set(manifest) != {'bytes', 'sha256', 'chunk_bytes'} or
                type(manifest['bytes']) is not int or not 2 <= manifest['bytes'] <= MAX_BYTES or
                type(manifest['chunk_bytes']) is not int or manifest['chunk_bytes'] != CHUNK_BYTES or
                type(manifest['sha256']) is not str or not _HASH.fullmatch(manifest['sha256'])):
            raise ValueError('Invalid full JSON report manifest')
        bound = dict(manifest)
        evidence['manifest'] = dict(bound)
        raw = bytearray()
        for offset in range(0, bound['bytes'], CHUNK_BYTES):
            evidence['phase'] = 'before_read_guard'
            guard()
            evidence['phase'] = 'read_chunk'
            evidence['state_uncertain'] = True
            evidence['requests'] += 1
            reply = fetch(offset)
            evidence['last_reply'] = reply
            expected_size = min(CHUNK_BYTES, bound['bytes'] - offset)
            if (type(reply) is not dict or set(reply) != {'offset', 'hex', 'bytes', 'sha256'} or
                    type(reply['offset']) is not int or reply['offset'] != offset or
                    type(reply['bytes']) is not int or reply['bytes'] != bound['bytes'] or
                    type(reply['sha256']) is not str or reply['sha256'] != bound['sha256'] or
                    type(reply['hex']) is not str or len(reply['hex']) != expected_size * 2 or
                    not _HEX.fullmatch(reply['hex'])):
                raise ValueError('Full JSON report chunk differs from bound manifest/offset')
            # Capture the complete accepted reply before any subsequent wait.
            accepted = dict(reply)
            evidence['chunks'].append(accepted)
            raw.extend(bytes.fromhex(accepted['hex']))
            evidence['received_bytes'] = len(raw)
            evidence['phase'] = 'after_read_guard'
            guard()
            evidence['state_uncertain'] = False
        evidence['phase'] = 'digest'
        observed = hashlib.sha256(raw).hexdigest()
        evidence['observed_sha256'] = observed
        if observed != bound['sha256']:
            raise ValueError('Full JSON report digest mismatch')
        evidence['phase'] = 'strict_json'
        text = raw.decode('utf-8', errors='strict')
        if text.startswith('\ufeff'):
            raise ValueError('JSON report BOM is not permitted')

        def pairs(items):
            result = {}
            for key, value in items:
                if key in result:
                    raise ValueError('Duplicate JSON report object key')
                result[key] = value
            return result

        def constant(value):
            raise ValueError('Nonfinite JSON report constant: ' + value)

        def floating(value):
            result = float(value)
            if not math.isfinite(result) or (result == 0 and value.startswith('-')):
                raise ValueError('Nonfinite/negative-zero JSON report number')
            return result

        def integer(value):
            if value == '-0':
                raise ValueError('Negative-zero JSON report number')
            return int(value)

        value = json.loads(text, object_pairs_hook=pairs, parse_constant=constant,
                           parse_float=floating, parse_int=integer)
        if type(value) is not dict:
            raise ValueError('Full JSON report must be an object')
        work = 0

        def check(item, depth=0):
            nonlocal work
            work += 1
            if work > MAX_VALUES or depth > 100:
                raise ValueError('Full JSON report traversal budget exceeded')
            if type(item) is str:
                item.encode('utf-8', errors='strict')
            elif type(item) is list:
                for child in item:
                    check(child, depth + 1)
            elif type(item) is dict:
                for key, child in item.items():
                    key.encode('utf-8', errors='strict')
                    check(child, depth + 1)

        check(value)
        evidence['phase'] = 'final_guard'
        guard()
        evidence.update(phase='complete', completed=True)
        return value
    except BaseException as exc:
        evidence['error'] = {'type': type(exc).__name__, 'message': str(exc)}
        raise
