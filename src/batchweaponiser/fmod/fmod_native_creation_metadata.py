"""Exact native-birth external appends, never an XML writer or SDK authority.

Only two independently bound optional append sites are considered. All other
bytes still pass the ORIGINAL creation preservation verifier. Native factory
shape, newly created values and causality remain independent admission gates.
"""
from copy import deepcopy

from batchweaponiser.fmod.fmod_audio_consumers import _guid
from batchweaponiser.fmod.fmod_creation_metadata_preservation import _object_spans, verify_creation_metadata_preservation
from batchweaponiser.fmod.fmod_event_placement_metadata import _fields
from batchweaponiser.fmod.fmod_instance_limit_metadata import _inserted_span, _leaf
from batchweaponiser.fmod.fmod_metadata_semantics import _inventory, compare_metadata_content
from batchweaponiser.fmod.fmod_native_birth_contract import ROLES, validate_native_birth_contract
from batchweaponiser.fmod.fmod_source_sync import _hash


class NativeCreationMetadataError(ValueError):
    def __init__(self, message, details):
        super().__init__(message)
        self.details = details


def _members(row, field):
    relation = row['fields'].get('relationship:' + field)
    if relation is None:
        return []
    if (relation['tag'] != 'relationship' or relation['attributes'] != {'name': field}
            or relation['text'] is not None):
        raise ValueError('Unknown native external relationship markup: ' + field)
    result = []
    for child in relation['children']:
        if (child['tag'] != 'destination' or child['attributes'] or child['children']
                or child['tail'] is not None or type(child['text']) is not str
                or _guid(child['text']) != child['text']):
            raise ValueError('Exact native external destination required: ' + field)
        result.append(child['text'])
    if len(set(result)) != len(result):
        raise ValueError('Duplicate native external destination: ' + field)
    return result


def _span(raw, identifier):
    rows = [row for row in _object_spans(raw) if row['id'] == identifier]
    if len(rows) != 1:
        raise ValueError('Unique native external object byte span required')
    return rows[0]


def _prepared(before, roles):
    if 'native_birth' not in roles:
        raise ValueError('Explicit Token-bound native birth contract required')
    contract = validate_native_birth_contract(roles['native_birth'], roles)
    inventory = _inventory(before)
    if inventory['problems'] or not inventory['objects']:
        raise ValueError('Complete native pre-create Metadata inventory required')
    endpoints = {contract[key]['id']: contract[key] for key in ('parent', 'output')}
    sites = []
    for grant in contract['append_scope']:
        endpoint = endpoints[grant['id']]
        row = inventory['objects'].get(grant['id'])
        if not row or row['class'] != endpoint['entity']:
            raise ValueError('Native external endpoint missing or wrong physical class')
        raw = before[row['file']]; span = _span(raw, grant['id'])
        if raw[span['start']:span['end']].rstrip().endswith(b'/>'):
            raise ValueError('Self-closing native endpoint needs a separately proved serializer transition')
        original = _members(row, grant['field'])
        fields = [item for item in _fields(raw, grant['id']) if item['key'] == 'relationship:' + grant['field']]
        if len(fields) > 1:
            raise ValueError('Duplicate native physical append field')
        if fields and raw[fields[0]['start']:fields[0]['end']].rstrip().endswith(b'/>'):
            raise ValueError('Self-closing native append field needs a separately proved serializer transition')
        sites.append(dict(**grant, file=row['file'], original_destinations=original,
            serialized_field_present=bool(fields)))
    binding = dict(schema=1, kind='native_creation_physical_requirements_v1',
        native_birth_sha256=_hash(contract), before_files=inventory['files'], sites=sites,
        executable=False, native_qualified=False, authorization_verified=False)
    binding['metadata_contract_sha256'] = _hash(binding)
    return binding, inventory, contract


def prepare_native_creation_metadata(before, roles):
    """Write-free physical capability check; no omitted field/default inference."""
    return _prepared(before, roles)[0]


def verify_native_creation_metadata(before, after, created_records, roles):
    return _verify_native_creation_metadata(before,after,created_records,roles,created_records,False)


def verify_native_creation_prefix_metadata(before,after,created_records,birth_records,roles):
    """All recorded new objects, with ONLY the original two exact append sites.

    Birth role records must be separately authenticated by the owner. This
    comparison still does not qualify creation properties, causality or scope.
    """
    return _verify_native_creation_metadata(before,after,created_records,roles,birth_records,True)


def _verify_native_creation_metadata(before,after,created_records,roles,birth_records,prefix):
    report = dict(schema=1, kind='native_creation_prefix_physical_delta_v1' if prefix else 'native_creation_physical_delta_v1',
        external_appends_verified=False, unaffected_metadata_preserved=False,
        new_objects_accounted=False, existing_metadata_preserved=False,
        metadata_diff=compare_metadata_content(before, after), raw_file_changes=[],
        appends=[], creation_properties_qualified=False, causal_ownership_verified=False,
        authorization_verified=False, native_qualified=False, public_execution_qualified=False,
        release_authorized=False)
    try:
        for path in sorted(set(before) | set(after)):
            if before.get(path) != after.get(path):
                report['raw_file_changes'].append(dict(path=path,
                    before_hex=before[path].hex() if path in before else None,
                    after_hex=after[path].hex() if path in after else None))
        binding, left, contract = _prepared(before, roles)
        right = _inventory(after)
        if right['problems'] or not report['metadata_diff']['complete']:
            raise ValueError('Complete native post-create physical inventory required')
        if type(birth_records) is not list or len(birth_records) != len(ROLES):
            raise ValueError('Exact ordered twelve candidate role records required')
        if prefix:
            if (type(created_records) is not list or len(created_records)<len(ROLES)
                    or any(type(record) is not dict or set(record)!={'id','entity'} for record in created_records)
                    or any(record not in created_records for record in birth_records)):
                raise ValueError('Complete recorded native prefix must contain every original birth role')
        by_role = {}
        for (role, entity), record in zip(ROLES.items(), birth_records):
            if (type(record) is not dict or set(record) != {'id', 'entity'}
                    or type(record['id']) is not str or _guid(record['id']) != record['id']
                    or record['entity'] != entity or record['id'] in left['objects']
                    or record['id'] in by_role.values()):
                raise ValueError('Native candidate physical role record is old, duplicate or wrong')
            by_role[role] = record['id']
        # Check the two new forward links independently; do not infer reverse
        # serialization from them. Either inverse may remain byte-identical.
        for role, field, endpoint in (('event', 'folder', 'parent'), ('mixer_input', 'output', 'output')):
            row = right['objects'].get(by_role[role])
            if (row is None or _leaf(row, field, 'relationship')[1] != contract[endpoint]['id']
                    or row['fields']['relationship:' + field]['children'][0]['tail'] is not None):
                raise ValueError('Native new forward link differs from the reviewed endpoint')
        normalized = dict(after)
        replacements = {}
        for site in binding['sites']:
            identifier, field = site['id'], site['field']
            old, new = left['objects'][identifier], right['objects'].get(identifier)
            if not new or old['class'] != new['class'] or old['file'] != new['file']:
                raise ValueError('Native external object removed, moved or retyped')
            filename = old['file']; original = before[filename]; current = after[filename]
            a, b = _span(original, identifier), _span(current, identifier)
            original_bytes = original[a['start']:a['end']]
            current_bytes = current[b['start']:b['end']]
            if original_bytes == current_bytes:
                continue
            child = by_role[site['child_role']]
            if child in site['original_destinations'] or _members(new, field) != site['original_destinations'] + [child]:
                raise ValueError('Native external relationship changed beyond one exact append')
            matching = [item for item in _fields(current, identifier) if item['key'] == 'relationship:' + field]
            if len(matching) != 1:
                raise ValueError('One native external append byte field required')
            parsed = matching[0]
            leaf = parsed['children'][-1]
            if current[leaf['value_start']:leaf['value_end']] != child.encode('ascii'):
                raise ValueError('Native appended destination needs exact canonical byte spelling')
            insertion = parsed['children'][-1] if site['serialized_field_present'] else parsed
            _inserted_span(original_bytes, current_bytes,
                insertion['start'] - b['start'], insertion['end'] - b['start'])
            replacements.setdefault(filename, []).append((b['start'], b['end'], original_bytes))
            report['appends'].append(dict(id=identifier, entity=site['entity'], field=field,
                child_role=site['child_role'], child_id=child,
                before=site['original_destinations'], after=_members(new, field)))
        # Pure in-memory proof projection, never written to disk: replace ONLY
        # whole objects already proved to differ by a single exact append.
        # The original strict verifier then accounts for every remaining byte.
        for filename, spans in replacements.items():
            raw = normalized[filename]
            for start, end, original_bytes in sorted(spans, reverse=True):
                raw = raw[:start] + original_bytes + raw[end:]
            normalized[filename] = raw
        proof = verify_creation_metadata_preservation(before, normalized, created_records)
        report.update(external_appends_verified=True, unaffected_metadata_preserved=True,
            new_objects_accounted=proof['new_objects_accounted'],
            existing_metadata_preserved=not report['appends'], physical_contract=binding,
            preservation_proof=proof)
        if prefix:report['native_birth_records']=deepcopy(birth_records)
        return report
    except Exception as error:
        report['error'] = dict(type=type(error).__name__, message=str(error), details=getattr(error, 'details', None))
        raise NativeCreationMetadataError(str(error), deepcopy(report)) from error
