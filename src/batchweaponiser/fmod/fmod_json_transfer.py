"""Private JSON-only transport primitive; grants no authoring permission.

The owner provides fixed dispatch/identity guards under a consumed token and
lease, and persists this mutable evidence in its finally report. No retry,
automatic abort or authoring call is performed on failure (including cancel).
The receiving lifecycle must not execute operations at commit.
"""
from __future__ import annotations

import hashlib
import json
import secrets

CHUNK_BYTES = 512
MAX_BYTES = 4 * 1024 * 1024


def transfer_json_object(value, *, dispatch, guard, evidence):
    """Stage one bounded data object; return the verified commit acknowledgement.

    dispatch accepts (operation, payload); it is a trusted host callback, never
    part of JSON data. A fresh evidence dictionary is required for each attempt.
    Any uncertainty stops dispatch immediately, leaving session cleanup to its
    independently identity-verified lifecycle owner.
    """
    return _transfer_json_object(value, dispatch=dispatch, guard=guard,
                                 evidence=evidence, max_bytes=MAX_BYTES)


def _transfer_json_object(value, *, dispatch, guard, evidence, max_bytes):
    """Shared private DATA implementation; fixed callers choose their budget.

    Not a tool option, authority or dispatch permission. The legacy caller keeps
    its original 4 MiB bound; recovery's separate wrapper is not public authoring.
    """
    if type(evidence) is not dict or evidence:
        raise ValueError('JSON transfer requires fresh evidence; retry forbidden')
    evidence.update(phase='serialize', completed=False, state_uncertain=False,
                    dispatches=0, acknowledged_bytes=0, error=None)
    try:
        if type(value) is not dict:
            raise ValueError('JSON transfer requires an object')
        # Exact builtin JSON values only: avoid coercing non-string dict keys,
        # custom mappings/encoders, NaN, and recursive containers.
        active = set()

        def check(item, depth=0):
            if depth > 100:
                raise ValueError('JSON transfer nesting exceeds 100')
            if type(item) in (dict, list):
                if id(item) in active:
                    raise ValueError('JSON transfer contains a cycle')
                active.add(id(item))
                if type(item) is dict:
                    if any(type(key) is not str for key in item):
                        raise ValueError('JSON object keys must be strings')
                    children = item.values()
                else:
                    children = item
                for child in children:
                    check(child, depth + 1)
                active.remove(id(item))
            elif type(item) not in (str, int, float, bool, type(None)):
                raise ValueError('Unsupported JSON value')

        check(value)
        raw = json.dumps(value, ensure_ascii=True, allow_nan=False,
                         sort_keys=True, separators=(',', ':')).encode('ascii')
        if len(raw) > max_bytes:
            raise ValueError('JSON transfer exceeds byte budget')
        manifest = {'nonce': secrets.token_hex(32), 'bytes': len(raw),
                    'sha256': hashlib.sha256(raw).hexdigest()}
        evidence['manifest'] = dict(manifest)

        def call(operation, payload, expected_received):
            evidence['phase'] = operation + '_guard'
            guard()
            evidence['phase'] = operation + '_dispatch'
            evidence['state_uncertain'] = True
            evidence['dispatches'] += 1
            receipt = dispatch(operation, payload)
            evidence['last_receipt'] = receipt
            expected = {'nonce': manifest['nonce'], 'received': expected_received,
                        'sha256': manifest['sha256']}
            if (type(receipt) is not dict or receipt != expected or
                    type(receipt.get('received')) is not int):
                raise ValueError('JSON transfer acknowledgement differs')
            evidence['acknowledged_bytes'] = expected_received
            evidence['phase'] = operation + '_after_guard'
            guard()
            evidence['state_uncertain'] = False
            return receipt

        call('begin', dict(manifest), 0)
        for offset in range(0, len(raw), CHUNK_BYTES):
            chunk = raw[offset:offset + CHUNK_BYTES]
            call('append', {'nonce': manifest['nonce'], 'offset': offset,
                            'hex': chunk.hex()}, offset + len(chunk))
        receipt = call('commit', {'nonce': manifest['nonce']}, len(raw))
        evidence.update(phase='complete', completed=True)
        return receipt
    except BaseException as exc:
        error = {'type': type(exc).__name__}
        try:
            error['message'] = str(exc)
        except BaseException as formatting:
            # Formatting is evidence, not a replacement for the original lost
            # acknowledgement/cancellation. Do not stringify the second failure.
            error.update(message='Unprintable JSON transfer exception',
                         message_available=False,
                         format_error_type=type(formatting).__name__)
        evidence['error'] = error
        raise
