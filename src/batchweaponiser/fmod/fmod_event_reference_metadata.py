"""Exact serialized EventSound.event delta, without writing XML or granting Apply.

Only the destination text of the authorized EventSound relationship may differ.
Full byte conservation is stronger than declaring the containing Event GUID:
other fields, objects, whitespace, annotations and opaque files are not exempt.
"""
from copy import deepcopy
import re

from batchweaponiser.fmod.fmod_event_reference_contract import _checked_contract
from batchweaponiser.fmod.fmod_metadata_semantics import _inventory, compare_metadata_content
from batchweaponiser.fmod.fmod_source_sync import _hash


def read_event_reference_metadata_content(directory):
    """Read every saved snapshot file with full tree/byte/identity rechecks.

    Returned bytes are internal inputs, never a public JSON report or a write
    path. The directory must already exist and be plain and absolute.
    """
    from batchweaponiser.fmod.fmod_source_sync import _root, _scan, _read_file
    from batchweaponiser.fmod.fmod_metadata_semantics import MAX_CONTENT_BYTES, MAX_CONTENT_FILES
    root = _root(str(directory))
    def scan():
        return _scan(root, {'entries': MAX_CONTENT_FILES, 'bytes': MAX_CONTENT_BYTES})
    before = scan()
    content = {}
    budget = {'bytes': MAX_CONTENT_BYTES}
    for relative, expected in before['files'].items():
        chunks = []
        actual = _read_file(root / relative, budget, capture=chunks)
        if actual != expected:
            raise ValueError('Saved Metadata changed while reading full byte evidence')
        content[relative] = b''.join(chunks)
    if scan() != before:
        raise ValueError('Saved Metadata tree changed during complete byte capture')
    return content


class EventReferenceMetadataError(ValueError):
    def __init__(self, message, **details):
        super().__init__(message)
        self.details = deepcopy(details)


def _complete(content):
    result = _inventory(content)
    if result['problems'] or not result['objects']:
        raise ValueError('Event reference Metadata must be complete, nonempty and parseable')
    return result


def _destination(source, identifier):
    row = source['objects'].get(identifier)
    if not row or row['class'] != 'EventSound':
        raise ValueError('Authorized EventSound is missing from saved Metadata')
    node = row['fields'].get('relationship:event')
    if (not node or node['attributes'] != {'name': 'event'} or len(node['children']) != 1
            or node['children'][0]['tag'] != 'destination' or node['children'][0]['attributes']
            or node['children'][0]['children']):
        raise ValueError('EventSound.event serialization is not one exact destination')
    from batchweaponiser.fmod.fmod_audio_consumers import _guid
    return row, node, _guid(node['children'][0]['text'])


def _project(contract, content):
    core = _checked_contract(contract)
    before = _complete(content)
    refs = core['resolved']
    sound = refs['instrument']['id']; owner = refs['owner']['id']
    old = refs['previous']['id']; new = refs['destination']['id']
    for ref in (owner, old, new):
        row = before['objects'].get(ref)
        if not row or row['class'] != 'Event':
            raise ValueError('A bound Event definition is missing from saved Metadata')
    source, relationship, current = _destination(before, sound)
    if source['file'] != before['objects'][owner]['file'] or current != old:
        raise ValueError('Saved EventSound file ownership or current destination differs from the live contract')
    filename = source['file']
    raw = content[filename]
    projected = dict(content)
    span = None
    if not core['no_op']:
        # This deliberately accepts only an observed serialization spelling.
        # Regex is a locator, NOT the safety validator: reparse below proves
        # that exactly the intended semantic node changed, even with comments,
        # CDATA, alternate attributes or misleading text around the locator.
        header = rb'<object\s+[^>]*\bid\s*=\s*([\x22\x27])' + re.escape(sound.encode('ascii')) + rb'\1[^>]*>'
        starts = list(re.finditer(header, raw, re.IGNORECASE))
        if len(starts) != 1:
            raise ValueError('Cannot uniquely locate the serialized EventSound object without rewriting XML')
        start = starts[0].end(); end = raw.find(b'</object>', start)
        if end < 0:
            raise ValueError('Cannot locate the complete EventSound serialization')
        expression = rb'<relationship\s+name\s*=\s*([\x22\x27])event\1\s*>\s*<destination>([^<]*)</destination>\s*</relationship>'
        matches = list(re.finditer(expression, raw[start:end]))
        if len(matches) != 1:
            raise ValueError('EventSound.event byte representation is unsupported or ambiguous')
        match = matches[0]
        old_text = relationship['children'][0]['text']
        if match.group(2) != old_text.encode('ascii'):
            raise ValueError('Serialized destination contains unsupported entity encoding or mixed content')
        a, b = start + match.start(2), start + match.end(2)
        projected[filename] = raw[:a] + new.encode('ascii') + raw[b:]
        span = {'start': a, 'end': b, 'before': old_text, 'after': new}
    after = _complete(projected)
    expected_objects = deepcopy(before['objects'])
    if not core['no_op']:
        expected_objects[sound]['fields']['relationship:event']['children'][0]['text'] = new
    if after['objects'] != expected_objects or after['documents'] != before['documents']:
        raise ValueError('Byte locator did not change only the authorized EventSound.event destination')
    binding = {'schema': 1, 'event_reference_contract_sha256': contract['contract_sha256'],
        'before_files': before['files'], 'expected_after_files': after['files'],
        'source_file': filename, 'source_id': sound, 'owner_event_id': owner,
        'previous_event_id': old, 'destination_event_id': new,
        'no_op': core['no_op'], 'destination_text_span': span,
        'saved_metadata_must_remain_identical': True, 'other_pending_files_allowed': False}
    binding['metadata_contract_sha256'] = _hash(binding)
    return binding, projected


def prepare_event_reference_metadata(contract, before_content):
    """Compile a byte-exact pending-file contract from authenticated saved bytes.

    The owning pipeline, not an MCP caller's JSON, must supply a complete fresh
    filesystem snapshot. No inverse relationship serialization is assumed: only
    the source EventSound destination is an allowed persistent edit in this
    candidate. A different actual serializer effect must be reviewed separately.
    """
    try:
        return _project(deepcopy(contract), before_content)[0]
    except Exception as exc:
        raise EventReferenceMetadataError(str(exc), phase='compile_metadata_contract',
            comparison=compare_metadata_content(before_content, before_content),
            metadata_delta_verified=False, executable=False) from exc


def verify_event_reference_metadata(contract, binding, before_content, saved_content,
                                   pending_content, *, restoring=False, allow_restored_pending=False):
    """Require unchanged saved bytes and only the exact planned pending XML.

    Pending Metadata is a separate sparse serialization layer, NOT an untrusted
    replacement for the saved snapshot. Restoration/no-op requires it empty.
    Return complete per-file/object/field differences even for rejected states.
    """
    details = {'phase': 'verify_metadata', 'metadata_delta_verified': False,
        'saved_diff': compare_metadata_content(before_content, saved_content),
        'pending_diff': None, 'executable': False, 'rollback_confirmed': False}
    try:
        if type(restoring) is not bool:
            raise ValueError('restoring must be a boolean')
        if type(allow_restored_pending) is not bool or (allow_restored_pending and not restoring):
            raise ValueError('Restored pending admission requires explicit restoration verification')
        rebuilt, projected = _project(contract, before_content)
        if _hash(rebuilt) != _hash(binding):
            raise ValueError('Event reference Metadata binding changed or cannot be reproduced')
        # Parse/check the sparse layer independently; duplicates/DTD/budgets or
        # invalid byte values cannot be hidden by an overlay operation.
        pending = _inventory(pending_content)
        baseline = {key: before_content[key] for key in pending_content if key in before_content}
        details['pending_diff'] = compare_metadata_content(baseline, pending_content)
        if pending['problems']:
            raise ValueError('Pending Metadata is malformed')
        if saved_content != before_content:
            raise ValueError('Saved Metadata changed during a no-Save Event reference operation')
        if restoring or binding['no_op']:
            if pending_content:
                expected_restored = {binding['source_file']: before_content[binding['source_file']]}
                if (not allow_restored_pending or binding['no_op'] or pending_content != expected_restored):
                    raise ValueError('Restoration requires empty pending Metadata or the exact restored source bytes')
        else:
            expected = {binding['source_file']: projected[binding['source_file']]}
            if pending_content != expected:
                raise ValueError('Pending Metadata differs from the exact EventSound destination byte change')
        details.update(metadata_delta_verified=True,
            metadata_contract_sha256=binding['metadata_contract_sha256'], restoring=restoring,
            restored_pending_metadata=bool(restoring and pending_content))
        return details
    except Exception as exc:
        raise EventReferenceMetadataError(str(exc), **details, state_uncertain=True) from exc
