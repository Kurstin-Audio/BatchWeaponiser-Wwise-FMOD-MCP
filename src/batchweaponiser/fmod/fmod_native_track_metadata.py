"""Exact native Track physical delta, never an XML writer or permission grant."""
from copy import deepcopy

from batchweaponiser.fmod.fmod_audio_consumers import _guid
from batchweaponiser.fmod.fmod_creation_metadata_preservation import verify_creation_metadata_preservation
from batchweaponiser.fmod.fmod_event_placement_metadata import _fields
from batchweaponiser.fmod.fmod_instance_limit_metadata import _inserted_span, _leaf
from batchweaponiser.fmod.fmod_metadata_semantics import _inventory, compare_metadata_content
from batchweaponiser.fmod.fmod_native_birth_contract import TRACK_ROLES, validate_native_track_contract
from batchweaponiser.fmod.fmod_native_creation_metadata import _members, _span


class NativeTrackMetadataError(ValueError):
    def __init__(self, message, details):
        super().__init__(message)
        self.details = details


def prepare_native_track_metadata(before, roles, *, event_id, output_id):
    """Before-SDK physical capability; caller must prove original parent lineage."""
    validate_native_track_contract(roles.get('native_track'), roles)
    if (type(event_id) is not str or type(output_id) is not str or event_id == output_id
            or _guid(event_id) != event_id or _guid(output_id) != output_id):
        raise ValueError('Exact distinct original native parent/output IDs required')
    inventory = _inventory(before)
    if inventory['problems']:
        raise ValueError('Complete native Track pre-create Metadata inventory required')
    sites = []
    for identifier, entity, field, role in ((event_id, 'Event', 'groupTracks', 'track'),
            (output_id, 'EventMixerMaster', 'input', 'mixer')):
        row = inventory['objects'].get(identifier)
        if not row or row['class'] != entity:
            raise ValueError('Native Track original parent/output serialization missing')
        raw = before[row['file']]; span = _span(raw, identifier)
        fields = [item for item in _fields(raw, identifier) if item['key'] == 'relationship:'+field]
        if len(fields) > 1:
            raise ValueError('Unique native Track physical append field required')
        if (raw[span['start']:span['end']].rstrip().endswith(b'/>')
                or fields and raw[fields[0]['start']:fields[0]['end']].rstrip().endswith(b'/>')):
            raise ValueError('Self-closing native Track transition is not qualified')
        sites.append(dict(id=identifier, entity=entity, field=field, child_role=role,
            file=row['file'], original_destinations=_members(row, field), serialized_field_present=bool(fields)))
    return dict(schema=1, kind='native_track_physical_requirements_v1', sites=sites,
        executable=False, native_qualified=False, authorization_verified=False)


def verify_native_track_metadata(before, after, records, roles, *, event_id, output_id):
    report = dict(schema=1, kind='native_track_physical_delta_v1', track_metadata_delta_verified=False,
        metadata_diff=compare_metadata_content(before, after), raw_file_changes=[], appends=[],
        new_properties_qualified=False, causal_ownership_verified=False, authorization_verified=False,
        native_qualified=False, public_execution_qualified=False, release_authorized=False)
    try:
        for path in sorted(set(before) | set(after)):
            if before.get(path) != after.get(path):
                report['raw_file_changes'].append(dict(path=path,
                    before_hex=before[path].hex() if path in before else None,
                    after_hex=after[path].hex() if path in after else None))
        binding = prepare_native_track_metadata(before, roles, event_id=event_id, output_id=output_id)
        left, right = _inventory(before), _inventory(after)
        if right['problems'] or not report['metadata_diff']['complete']:
            raise ValueError('Complete native Track post-create physical inventory required')
        if (type(records) is not list or len(records) != 4
                or any(type(row) is not dict or set(row) != {'id', 'entity'} for row in records)
                or [row['entity'] for row in records] != list(TRACK_ROLES.values())):
            raise ValueError('Four ordered original native Track role records required')
        ids = dict(zip(TRACK_ROLES, [row['id'] for row in records]))
        if (any(type(identifier) is not str or _guid(identifier) != identifier for identifier in ids.values())
                or len(set(ids.values()) | {event_id, output_id}) != 6):
            raise ValueError('Distinct canonical native Track role identities required')
        for row in records:
            if row['id'] in left['objects'] or right['objects'].get(row['id'], {}).get('class') != row['entity']:
                raise ValueError('Native Track role is not an exact new physical class')
        track, mixer = right['objects'][ids['track']], right['objects'][ids['mixer']]
        for row, field, expected in ((track, 'event', event_id), (track, 'mixerGroup', ids['mixer']),
                (mixer, 'groupTrack', ids['track']), (mixer, 'effectChain', ids['effect_chain']),
                (mixer, 'panner', ids['panner']), (mixer, 'output', output_id)):
            node, value = _leaf(row, field, 'relationship')
            if value != expected or node['children'][0]['tail'] is not None:
                raise ValueError('Exact native Track physical forward link differs: '+field)
        operation = next(op for op in roles['creation_plan']['operations'] if 'op:'+op['id'] == roles['native_track']['track_ref'])
        node, value = _leaf(mixer, 'name', 'property')
        if value != operation['data']['name'] or node['children'][0]['tail'] is not None:
            raise ValueError('Native Track physical name differs from plan')
        normalized = dict(after); replacements = {}
        for site in binding['sites']:
            identifier, field = site['id'], site['field']
            old, new = left['objects'][identifier], right['objects'].get(identifier)
            if not new or new['class'] != site['entity'] or old['file'] != new['file']:
                raise ValueError('Native Track parent/output removed, moved or retyped')
            filename = old['file']; original, current = before[filename], after[filename]
            a, b = _span(original, identifier), _span(current, identifier)
            old_bytes, new_bytes = original[a['start']:a['end']], current[b['start']:b['end']]
            if old_bytes == new_bytes:
                # Forward ownership is always proved above. An inverse may
                # remain unpersisted; it is not invented or silently rewritten.
                continue
            child = ids[site['child_role']]
            if child in site['original_destinations'] or _members(new, field) != site['original_destinations']+[child]:
                raise ValueError('Native Track parent/output differs beyond exact append')
            fields = [item for item in _fields(current, identifier) if item['key'] == 'relationship:'+field]
            if len(fields) != 1:
                raise ValueError('Unique native Track append byte field required')
            parsed = fields[0]; leaf = parsed['children'][-1]
            if current[leaf['value_start']:leaf['value_end']] != child.encode('ascii'):
                raise ValueError('Native Track destination needs exact canonical bytes')
            insertion = leaf if site['serialized_field_present'] else parsed
            _inserted_span(old_bytes, new_bytes, insertion['start']-b['start'], insertion['end']-b['start'])
            replacements.setdefault(filename, []).append((b['start'], b['end'], old_bytes))
            report['appends'].append(dict(id=identifier, field=field, child_id=child))
        for filename, spans in replacements.items():
            raw = normalized[filename]
            for start, end, original in sorted(spans, reverse=True):
                raw = raw[:start]+original+raw[end:]
            normalized[filename] = raw
        preservation = verify_creation_metadata_preservation(before, normalized, records)
        report.update(track_metadata_delta_verified=True, physical_contract=binding, preservation=preservation)
        return report
    except Exception as error:
        report['error'] = dict(type=type(error).__name__, message=str(error), details=getattr(error, 'details', None))
        raise NativeTrackMetadataError(str(error), deepcopy(report)) from error
