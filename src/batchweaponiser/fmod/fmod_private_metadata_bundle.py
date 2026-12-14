"""Independent complete-byte snapshot candidate, NOT authoring authority.

No extraction, compression, project IO, permission cache or default integration.
The original directory snapshot remains untouched. Each bundle reread uses the
original three-pass private reader, including complete membership/identity and
post-close checks. The encoded file itself must fit the existing byte budget.
"""
import hashlib
import struct
from pathlib import Path

from batchweaponiser.fmod.fmod_core import retain_failure_details
from batchweaponiser.fmod.fmod_metadata_semantics import MAX_CONTENT_BYTES, MAX_CONTENT_FILES
from batchweaponiser.fmod.fmod_source_sync import _key
from batchweaponiser.fmod.fmod_source_sync_authorization import _relative
from batchweaponiser.fmod.fmod_private_native_tree import read_private_handle_content
from batchweaponiser.fmod.fmod_new_playlist_mode_journal import NewPlaylistModeJournal

_MAGIC = b'FMODMCP-SNAPSHOT\x01'
_COUNT = struct.Struct('>I')
_ENTRY = struct.Struct('>IQ')
_DIRECTORY = 'event-reference-metadata-bundle-v1'
_FILE = 'snapshot.bin'
_SCHEMA = 'private_metadata_bundle_v1'
_FIELDS = {'schema', 'path', 'bundle_sha256', 'tree_sha256', 'file_count',
           'content_bytes', 'complete_bytes_verified', 'authoring_admitted', 'native_qualified'}


def _names(names):
    seen = set()
    for name in names:
        _relative(name)
        key = _key(name)
        if key in seen:
            raise ValueError('Metadata bundle path collision')
        seen.add(key)
    for key in seen:
        parts = key.split('/')
        if any('/'.join(parts[:index]) in seen for index in range(1, len(parts))):
            raise ValueError('Metadata bundle file/directory collision')


def encode_metadata_bundle(content):
    """Canonical binary encoding; validate all bounds before allocating output."""
    if type(content) is not dict or len(content) > MAX_CONTENT_FILES:
        raise ValueError('Exact bounded Metadata bundle map required')
    _names(content)
    rows = []; size = len(_MAGIC) + _COUNT.size; raw_size = 0
    for name in sorted(content):
        raw = content[name]
        if type(raw) is not bytes:
            raise ValueError('Metadata bundle requires exact bytes')
        path = name.encode('utf-8', errors='strict')
        raw_size += len(raw); size += _ENTRY.size + len(path) + len(raw)
        if raw_size > MAX_CONTENT_BYTES or size > MAX_CONTENT_BYTES:
            raise ValueError('Metadata bundle byte budget exceeded (including framing)')
        rows.append((_ENTRY.pack(len(path), len(raw)), path, raw))
    return b''.join((_MAGIC, _COUNT.pack(len(rows)), *(part for row in rows for part in row)))


def decode_metadata_bundle(raw):
    """Decode all original bytes; no XML normalization or filesystem effects."""
    if type(raw) is not bytes or len(raw) > MAX_CONTENT_BYTES:
        raise ValueError('Exact bounded Metadata bundle bytes required')
    offset = len(_MAGIC) + _COUNT.size
    if len(raw) < offset or not raw.startswith(_MAGIC):
        raise ValueError('Unknown or truncated Metadata bundle header')
    count = _COUNT.unpack_from(raw, len(_MAGIC))[0]
    if count > MAX_CONTENT_FILES:
        raise ValueError('Metadata bundle file budget exceeded')
    result = {}; previous = None
    for _ in range(count):
        if len(raw) - offset < _ENTRY.size:
            raise ValueError('Truncated Metadata bundle entry')
        path_size, data_size = _ENTRY.unpack_from(raw, offset); offset += _ENTRY.size
        if not path_size or path_size > 4 * 32768 or path_size + data_size > len(raw) - offset:
            raise ValueError('Invalid or truncated Metadata bundle lengths')
        name = raw[offset:offset + path_size].decode('utf-8', errors='strict'); offset += path_size
        _relative(name)
        if previous is not None and name <= previous:
            raise ValueError('Metadata bundle entries must be unique and sorted')
        previous = name
        result[name] = raw[offset:offset + data_size]; offset += data_size
    if offset != len(raw):
        raise ValueError('Unexpected trailing Metadata bundle bytes')
    _names(result)
    return result


def _path(journal):
    if type(journal) is not NewPlaylistModeJournal or journal.failed:
        raise ValueError('Original disjoint managed journal required')
    journal._guard()
    if type(journal.directory) is not type(Path()) or not journal.directory.is_absolute():
        raise ValueError('Absolute managed snapshot parent required')
    return journal.directory / _DIRECTORY


def _capture(path):
    tree = {}
    content = read_private_handle_content(path, _tree_evidence=tree)
    if (type(tree) is not dict or not tree or set(content) != {_FILE}
            or tree.get('directories') != [] or set(tree.get('files', {})) != {_FILE}):
        error = ValueError('Exact complete single-file Metadata bundle required')
        error.metadata_bundle_content = content; error.metadata_bundle_tree = tree
        raise error
    return content[_FILE], tree


def write_metadata_bundle(journal, content):
    """Exclusive managed-state candidate. Caller still owns all live gates.

    A receipt is not a project snapshot adoption grant. Never overwrites or
    removes even a failed/partial destination; no production caller selects it.
    """
    path = _path(journal); raw = None; tree = None; observed = None
    try:
        raw = encode_metadata_bundle(content)
        from batchweaponiser.mcp.fmod_event_reference_lifecycle import _snapshot_content
        written = _snapshot_content(path.parent, 'bundle-v1', {_FILE: raw})
        if written != path:
            raise ValueError('Original Metadata bundle destination changed')
        observed, tree = _capture(path)
        if observed != raw or decode_metadata_bundle(observed) != content:
            raise ValueError('Complete Metadata bundle readback differs')
        if _path(journal) != path:
            raise ValueError('Original Metadata bundle journal changed')
        return dict(schema=_SCHEMA, path=str(path), bundle_sha256=hashlib.sha256(raw).hexdigest(),
                    tree_sha256=tree['tree_sha256'], file_count=len(content),
                    content_bytes=sum(map(len, content.values())), complete_bytes_verified=True,
                    authoring_admitted=False, native_qualified=False)
    except BaseException as exc:
        exc.metadata_bundle_raw = raw; exc.metadata_bundle_observed = observed
        if tree is not None or not hasattr(exc, 'metadata_bundle_tree'):
            exc.metadata_bundle_tree = tree
        retain_failure_details(exc, metadata_bundle_failure=dict(path=str(path), phase='write',
            state_writes_may_have_applied=raw is not None, project_writes_performed=False,
            authoring_admitted=False, native_qualified=False))
        raise


def read_metadata_bundle(journal, receipt):
    """Fresh complete read, no fallback/retry or cross-read success cache."""
    path = _path(journal); raw = None; tree = None
    try:
        if (type(receipt) is not dict or set(receipt) != _FIELDS
                or type(receipt['schema']) is not str or receipt['schema'] != _SCHEMA
                or type(receipt['path']) is not str or receipt['path'] != str(path)
                or receipt['complete_bytes_verified'] is not True
                or receipt['authoring_admitted'] is not False or receipt['native_qualified'] is not False
                or type(receipt['file_count']) is not int or not 0 <= receipt['file_count'] <= MAX_CONTENT_FILES
                or type(receipt['content_bytes']) is not int or not 0 <= receipt['content_bytes'] <= MAX_CONTENT_BYTES
                or any(type(receipt[key]) is not str or len(receipt[key]) != 64
                       or any(char not in '0123456789abcdef' for char in receipt[key])
                       for key in ('bundle_sha256', 'tree_sha256'))):
            raise ValueError('Exact private Metadata bundle receipt required (not authority)')
        expected = receipt.copy()
        raw, tree = _capture(path)
        if (hashlib.sha256(raw).hexdigest() != expected['bundle_sha256']
                or tree['tree_sha256'] != expected['tree_sha256']):
            raise ValueError('Original Metadata bundle bytes/identity changed')
        content = decode_metadata_bundle(raw)
        if len(content) != expected['file_count'] or sum(map(len, content.values())) != expected['content_bytes']:
            raise ValueError('Original Metadata bundle logical inventory changed')
        if _path(journal) != path or receipt != expected:
            raise ValueError('Original Metadata bundle journal/receipt changed')
        return content
    except BaseException as exc:
        # Full raw input stays on the original error; do not hex-expand or copy
        # it into another giant JSON graph merely to report a read failure.
        exc.metadata_bundle_raw = raw
        if tree is not None or not hasattr(exc, 'metadata_bundle_tree'):
            exc.metadata_bundle_tree = tree
        retain_failure_details(exc, metadata_bundle_failure=dict(path=str(path), phase='read',
            state_writes_may_have_applied=False, project_writes_performed=False,
            authoring_admitted=False, native_qualified=False))
        raise
