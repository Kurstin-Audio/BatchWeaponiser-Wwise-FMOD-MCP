"""Pure Track birth byte proof. Never writes XML or grants SDK authority."""
from copy import deepcopy
from batchweaponiser.fmod.fmod_audio_consumers import _guid
from batchweaponiser.fmod.fmod_metadata_semantics import _compare_byte_maps, _compared_inventory
from batchweaponiser.fmod.fmod_creation_metadata_preservation import verify_creation_metadata_preservation
from batchweaponiser.fmod.fmod_event_placement_metadata import _fields
from batchweaponiser.fmod.fmod_instance_limit_metadata import _inserted_span, _leaf


class NewTrackMetadataError(ValueError):
    def __init__(self, message, details):
        super().__init__(message); self.details = details


def _members(row):
    field = row['fields'].get('relationship:groupTracks')
    if field is None:
        return []
    if field['attributes'] != {'name': 'groupTracks'} or field['text'] is not None:
        raise ValueError('Exact serialized Event groupTracks required')
    values = []
    for child in field['children']:
        if (child['tag'] != 'destination' or child['attributes'] or child['children']
                or child['tail'] is not None or _guid(child['text']) != child['text']):
            raise ValueError('Exact canonical Track destination required')
        values.append(child['text'])
    if len(set(values)) != len(values):
        raise ValueError('Duplicate original Track destinations')
    return values


def verify_new_track_metadata(before, after, event_id, created_records, name):
    """Exactly two recorded new objects and one root append, all old bytes.

    Serialized forward/reverse links are required explicitly here; missing
    links never mean defaults. Unknown new properties remain unqualified.
    """
    difference, inventories = _compare_byte_maps(before, after)
    report = dict(schema=1, track_metadata_delta_verified=False,
        metadata_diff=difference, raw_file_changes=[],
        new_properties_qualified=False, causal_ownership_verified=False,
        native_qualified=False, authorization_verified=False, release_authorized=False)
    try:
        for path in sorted(set(before) | set(after)):
            if before.get(path) != after.get(path):
                report['raw_file_changes'].append(dict(path=path,
                    before_hex=before[path].hex() if path in before else None,
                    after_hex=after[path].hex() if path in after else None))
        if (type(created_records) is not list or len(created_records) != 2
                or any(type(row) is not dict or set(row) != {'id', 'entity'} for row in created_records)
                or [row['entity'] for row in created_records] != ['GroupTrack', 'EventMixerGroup']
                or type(name) is not str or not name or _guid(event_id) != event_id):
            raise ValueError('Exact original Event/Track/mixer records and name required')
        track_id, mixer_id = [row['id'] for row in created_records]
        if any(_guid(identifier) != identifier for identifier in (track_id, mixer_id)) or len({event_id, track_id, mixer_id}) != 3:
            raise ValueError('Canonical distinct Track identities required')
        left = _compared_inventory(inventories, 'before', before)
        right = _compared_inventory(inventories, 'after', after)
        if left['problems'] or right['problems'] or not report['metadata_diff']['complete']:
            raise ValueError('Complete Track Metadata inventories required')
        root, changed = left['objects'].get(event_id), right['objects'].get(event_id)
        if (not root or not changed or root['class'] != 'Event' or changed['class'] != 'Event'
                or root['file'] != changed['file']):
            raise ValueError('Original Event serialization required')
        original = _members(root)
        if track_id in original or _members(changed) != original + [track_id]:
            raise ValueError('Only exact ordered Event Track append permitted')
        for identifier, entity in ((track_id, 'GroupTrack'), (mixer_id, 'EventMixerGroup')):
            if identifier in left['objects'] or right['objects'].get(identifier, {}).get('class') != entity:
                raise ValueError('Original newly created Track class required')
        track, mixer = right['objects'][track_id], right['objects'][mixer_id]
        for row, field, expected, tag in ((track, 'event', event_id, 'relationship'),
                (track, 'mixerGroup', mixer_id, 'relationship'),
                (mixer, 'groupTrack', track_id, 'relationship'), (mixer, 'name', name, 'property')):
            node, value = _leaf(row, field, tag)
            if node['children'][0]['tail'] is not None or value != expected:
                raise ValueError('Track serialized reciprocal link/name differs: ' + field)
        path = root['file']; old_raw, new_raw = before[path], after[path]
        old_fields = [row for row in _fields(old_raw, event_id) if row['key'] == 'relationship:groupTracks']
        new_fields = [row for row in _fields(new_raw, event_id) if row['key'] == 'relationship:groupTracks']
        if len(new_fields) != 1 or len(old_fields) > 1:
            raise ValueError('Unique Track append byte boundary required')
        new_field = new_fields[0]
        if old_fields:
            old_field = old_fields[0]; child = new_field['children'][-1]
            old_bytes = old_raw[old_field['start']:old_field['end']]
            new_bytes = new_raw[new_field['start']:new_field['end']]
            _inserted_span(old_bytes, new_bytes, child['start'] - new_field['start'], child['end'] - new_field['start'])
            restored = new_raw[:new_field['start']] + old_bytes + new_raw[new_field['end']:]
        else:
            # Strip the exact parsed field only; surrounding original bytes
            # and all newly inserted object blocks are still independently checked.
            restored = new_raw[:new_field['start']] + new_raw[new_field['end']:]
        conserved = dict(after); conserved[path] = restored
        proof = verify_creation_metadata_preservation(before, conserved, created_records)
        report.update(track_metadata_delta_verified=True, preservation=proof)
        return report
    except Exception as error:
        report['error'] = dict(type=type(error).__name__, message=str(error))
        if hasattr(error, 'details'):
            report['secondary_evidence'] = deepcopy(error.details)
        raise NewTrackMetadataError(str(error), deepcopy(report)) from error
