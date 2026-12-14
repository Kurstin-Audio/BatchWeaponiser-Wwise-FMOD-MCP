"""Type-level parameter consumer scope from SDK catalog descriptors.

The catalog names which entity types can reference the fixed four-class
parameter census. It does not read instances, promote a one-pass document,
evaluate default or required expressions, or authorize a write. Creation and
restoration proofs both require observed property data types to match.
"""
import hashlib
import json
import re


_IDENTIFIER = re.compile(r'[A-Za-z_][A-Za-z0-9_]*\Z')
_HEX64 = re.compile(r'[0-9a-f]{64}\Z')
_KEYS = frozenset((
    'schema', 'grammar', 'entities', 'entity_count', 'format_validated',
    'acquisition_verified', 'document_sha256', 'descriptors_sha256',
    'object_census_complete', 'authoring_authorized', 'native_qualified', 'write_hash',
    'runtime', 'reader_sha256'))
_ENTITY_KEYS = frozenset(('name', 'super_entities', 'is_abstract', 'is_global',
    'is_singleton', 'properties', 'relationships'))
_PROPERTY_KEYS = frozenset(('name', 'data_type', 'default_value_text'))
_RELATION_KEYS = frozenset(('name', 'cardinality', 'destination_type', 'required_expression_text'))


class CatalogConsumerScopeError(ValueError):
    def __init__(self, message, details=None):
        super().__init__(message)
        self.details = {} if details is None else details


def _canonical(value):
    try:
        encoded = json.dumps(value, sort_keys=True, ensure_ascii=True,
            separators=(',', ':'), allow_nan=False).encode('ascii')
    except (TypeError, ValueError, UnicodeEncodeError) as error:
        raise CatalogConsumerScopeError('Catalog consumer scope is not canonical JSON') from error
    return encoded


def _digest(value):
    return hashlib.sha256(_canonical(value)).hexdigest()


def _reject_authority(catalog):
    if (catalog.get('object_census_complete') is not False
            or catalog.get('authoring_authorized') is not False
            or catalog.get('native_qualified') is not False
            or catalog.get('write_hash') is not None):
        raise CatalogConsumerScopeError('Catalog descriptors cannot grant census or write authority')


def _validated_catalog(catalog):
    from batchweaponiser.fmod.fmod_sdk_catalog_format import _DATA_TYPES
    if type(catalog) is not dict or set(catalog) - _KEYS or not _KEYS - {'runtime', 'reader_sha256'} <= set(catalog):
        raise CatalogConsumerScopeError('Exact parsed SDK catalog descriptors required')
    if (type(catalog['schema']) is not int or catalog['schema'] != 1
            or catalog['grammar'] != 'model_document_descriptors_v1'
            or catalog['format_validated'] is not True
            or type(catalog['acquisition_verified']) is not bool
            or type(catalog['document_sha256']) is not str or not _HEX64.fullmatch(catalog['document_sha256'])
            or type(catalog['descriptors_sha256']) is not str or not _HEX64.fullmatch(catalog['descriptors_sha256'])
            or type(catalog['entity_count']) is not int):
        raise CatalogConsumerScopeError('Validated model-document descriptor header required')
    _reject_authority(catalog)
    verified = catalog['acquisition_verified']
    if verified:
        reader = catalog.get('reader_sha256')
        runtime = catalog.get('runtime')
        if (type(reader) is not str or not _HEX64.fullmatch(reader) or type(runtime) is not dict
                or not runtime or any(type(key) is not str for key in runtime)):
            raise CatalogConsumerScopeError('Verified catalog requires the original runtime binding')
    elif 'runtime' in catalog or 'reader_sha256' in catalog:
        raise CatalogConsumerScopeError('Unverified catalog cannot carry a runtime binding')
    entities = catalog['entities']
    if type(entities) is not list or entities == [] or len(entities) != catalog['entity_count'] or len(entities) > 10000:
        raise CatalogConsumerScopeError('Bounded nonempty catalog entity list required')
    if [row.get('name') for row in entities] != sorted(row.get('name') for row in entities):
        raise CatalogConsumerScopeError('Catalog entities must stay in descriptor order')
    rows = {}
    for row in entities:
        if type(row) is not dict or set(row) != _ENTITY_KEYS or type(row['name']) is not str or not _IDENTIFIER.fullmatch(row['name']):
            raise CatalogConsumerScopeError('Exact catalog entity descriptor required')
        if row['name'] in rows:
            raise CatalogConsumerScopeError('Duplicate catalog entity')
        if any(type(row[key]) is not bool for key in ('is_abstract', 'is_global', 'is_singleton')):
            raise CatalogConsumerScopeError('Exact catalog entity flags required')
        parents = row['super_entities']
        if (type(parents) is not list or parents != sorted(parents) or len(parents) != len(set(parents))
                or any(type(name) is not str or not _IDENTIFIER.fullmatch(name) for name in parents)):
            raise CatalogConsumerScopeError('Exact sorted catalog inheritance required')
        for kind, expected, fields in (
                ('properties', _PROPERTY_KEYS, ('data_type',)),
                ('relationships', _RELATION_KEYS, ('destination_type', 'cardinality'))):
            members = row[kind]
            if type(members) is not list or len(members) > 10000:
                raise CatalogConsumerScopeError('Bounded catalog member list required')
            if [member.get('name') for member in members] != sorted(member.get('name') for member in members):
                raise CatalogConsumerScopeError('Catalog members must stay in descriptor order')
            seen = set()
            for member in members:
                if type(member) is not dict or set(member) != expected or type(member['name']) is not str:
                    raise CatalogConsumerScopeError('Exact catalog member descriptor required')
                if member['name'] in seen or not _IDENTIFIER.fullmatch(member['name']):
                    raise CatalogConsumerScopeError('Duplicate or invalid catalog member name')
                seen.add(member['name'])
                if kind == 'properties' and member['data_type'] not in _DATA_TYPES:
                    raise CatalogConsumerScopeError('Unknown catalog property data type')
                if kind == 'relationships' and member['cardinality'] not in ('ToOne', 'ToMany'):
                    raise CatalogConsumerScopeError('Unknown catalog relationship cardinality')
                if any(type(member[field]) is not str or not member[field] for field in fields):
                    raise CatalogConsumerScopeError('Catalog member type fields must be nonempty text')
                if kind == 'properties' and type(member['default_value_text']) is not str:
                    raise CatalogConsumerScopeError('Catalog default values remain unexecuted text')
                if kind == 'relationships' and (
                        type(member['required_expression_text']) is not str or member['required_expression_text'] == ''):
                    raise CatalogConsumerScopeError('Catalog required expressions remain nonempty unexecuted text')
        if {member['name'] for member in row['relationships']} & {member['name'] for member in row['properties']}:
            raise CatalogConsumerScopeError('Catalog property and relationship names collide')
        rows[row['name']] = row
    for row in rows.values():
        refs = row['super_entities'] + [member['destination_type'] for member in row['relationships']]
        if any(name not in rows for name in refs):
            raise CatalogConsumerScopeError('Unresolved catalog entity reference')
    if _digest(entities) != catalog['descriptors_sha256']:
        raise CatalogConsumerScopeError('Catalog descriptor digest does not match the entities')
    return rows, verified


def _prepare(entities):
    from batchweaponiser.fmod.fmod_parameter_state import COVERAGE
    ancestors = {}
    properties = {}
    relationships = {}
    pending = [(name, False) for name in entities]
    active = set()
    while pending:
        name, exiting = pending.pop()
        if exiting:
            active.remove(name)
            found = set()
            merged_properties = {}
            merged_relationships = {}
            for parent in entities[name]['super_entities']:
                found.add(parent)
                found.update(ancestors[parent])
                for member_name, descriptor in properties[parent].items():
                    current = merged_properties.get(member_name)
                    if current is not None and current != descriptor:
                        raise CatalogConsumerScopeError('Ambiguous inherited catalog property: ' + member_name)
                    merged_properties[member_name] = descriptor
                for member_name, descriptor in relationships[parent].items():
                    current = merged_relationships.get(member_name)
                    if current is not None and current != descriptor:
                        raise CatalogConsumerScopeError('Ambiguous inherited catalog relationship: ' + member_name)
                    merged_relationships[member_name] = descriptor
            for descriptor in entities[name]['properties']:
                merged_properties[descriptor['name']] = descriptor
            for descriptor in entities[name]['relationships']:
                merged_relationships[descriptor['name']] = descriptor
            if set(merged_properties) & set(merged_relationships):
                raise CatalogConsumerScopeError('Inherited catalog property and relationship names collide')
            ancestors[name] = found
            properties[name] = merged_properties
            relationships[name] = merged_relationships
        elif name in ancestors:
            continue
        elif name in active:
            raise CatalogConsumerScopeError('Cyclic model inheritance')
        else:
            active.add(name)
            pending.append((name, True))
            pending.extend((parent, False) for parent in reversed(entities[name]['super_entities']))
    missing = [name for name in COVERAGE if name not in entities or entities[name]['is_abstract'] is not False]
    if missing:
        raise CatalogConsumerScopeError('Concrete fixed parameter coverage types must exist in the catalog')
    family = set(COVERAGE)
    for name, parents in ancestors.items():
        if parents & family:
            family.add(name)
    holder_bases = set()
    for name in COVERAGE:
        holder_bases.update(ancestors[name])
    return ancestors, properties, relationships, family, holder_bases


def _edges(entities, relationships, family, holder_bases):
    direct = []
    holders = []
    direct_types = set()
    holder_types = set()
    for name in sorted(entities):
        own = {row['name'] for row in entities[name]['relationships']}
        for member_name in sorted(relationships[name]):
            descriptor = relationships[name][member_name]
            edge = dict(entity=name, relationship=member_name,
                destination_type=descriptor['destination_type'], inherited=member_name not in own,
                cardinality=descriptor['cardinality'])
            if descriptor['destination_type'] in family:
                direct.append(edge)
                direct_types.add(name)
            elif descriptor['destination_type'] in holder_bases:
                holders.append(edge)
                holder_types.add(name)
    return direct, holders, direct_types, holder_types


def prove_catalog_consumer_scope(catalog, *, metadata_claims=None):
    """Return the type scope. Instance coverage and write authority stay closed."""
    catalog = json.loads(_canonical(catalog))
    entities, verified = _validated_catalog(catalog)
    ancestors, _properties, relationships, family, holder_bases = _prepare(entities)
    direct, holders, direct_types, holder_types = _edges(entities, relationships, family, holder_bases)
    named = []
    supplied = metadata_claims is not None
    if supplied:
        if type(metadata_claims) is not list or len(metadata_claims) > 10000:
            raise CatalogConsumerScopeError('Bounded metadata claim list required')
        seen = set()
        for claim in metadata_claims:
            if type(claim) is not dict or set(claim) != {'id', 'entity'}:
                raise CatalogConsumerScopeError('Exact metadata entity claims required')
            from batchweaponiser.fmod.fmod_parameter_definition_contract import _guid
            if _guid(claim['id']) != claim['id'] or claim['id'] in seen or claim['entity'] not in entities:
                raise CatalogConsumerScopeError('Metadata claims must be unique catalog entities')
            seen.add(claim['id'])
            named.append(claim['entity'])
    from batchweaponiser.fmod.fmod_parameter_state import COVERAGE
    uncovered = sorted(direct_types - set(COVERAGE))
    proof = dict(schema=1, profile='sdk_catalog_consumer_scope_v1',
        descriptors_sha256=catalog['descriptors_sha256'], document_sha256=catalog['document_sha256'],
        acquisition_verified=verified, reader_sha256=catalog.get('reader_sha256') if verified else None,
        runtime_sha256=_digest(catalog['runtime']) if verified else None,
        parameter_coverage=list(COVERAGE), parameter_family=sorted(family),
        direct_consumer_types=sorted(direct_types), direct_consumer_edges=direct,
        possible_holder_types=sorted(holder_types), possible_holder_edges=holders,
        uncovered_direct_consumer_types=uncovered, class_census_types=list(COVERAGE),
        metadata_claims_supplied=supplied, metadata_named_types=sorted(set(named)),
        transitive_consumer_closure=False, required_expressions_executed=False,
        default_values_executed=False, object_census_complete=False,
        consumer_instances_verified=False, whole_sdk_closure_verified=False,
        authoring_authorized=False, native_qualified=False, release_authorized=False, write_hash=None)
    # A metadata GUID names one persisted object. It does not census that type.
    if any(name in set(COVERAGE) for name in uncovered) or proof['consumer_instances_verified'] is not False:
        raise CatalogConsumerScopeError('Consumer scope classified a censused type as uncovered')
    proof['scope_sha256'] = _digest({key: value for key, value in proof.items() if key != 'scope_sha256'})
    return proof


def _assignable(observed, declared, ancestors):
    return observed == declared or declared in ancestors.get(observed, ())


def bind_observed_consumer_scope(catalog, objects, *, metadata_claims=None, bind_properties=True):
    """Match observed edges to descriptors without claiming the other instances."""
    if type(bind_properties) is not bool:
        raise CatalogConsumerScopeError('Property descriptor binding must be explicitly selected')
    proof = prove_catalog_consumer_scope(catalog, metadata_claims=metadata_claims)
    from batchweaponiser.fmod.fmod_parameter_metadata_semantics import _relationship, _sdk_data
    objects = _sdk_data(objects)
    entities, _verified = _validated_catalog(json.loads(_canonical(catalog)))
    ancestors, properties, relationships, _family, _holder_bases = _prepare(entities)
    if type(objects) is not list or len(objects) > 10000:
        raise CatalogConsumerScopeError('Bounded observed SDK object list required')
    seen = set()
    unchecked = []
    bound_types = set()
    observed_types = set()
    for row in objects:
        if (type(row) is not dict or set(row) != {'id', 'entity', 'isValid', 'properties', 'relationships'}
                or row['isValid'] is not True or type(row['entity']) is not str or row['entity'] not in entities):
            raise CatalogConsumerScopeError('Observed object must be a concrete catalog entity')
        from batchweaponiser.fmod.fmod_parameter_definition_contract import _guid
        if _guid(row['id']) != row['id'] or row['id'] in seen:
            raise CatalogConsumerScopeError('Observed consumer identities must be unique')
        seen.add(row['id'])
        observed_types.add(row['entity'])
        effective = relationships[row['entity']]
        links = row['relationships']
        if type(links) is not dict or set(links) != set(effective):
            raise CatalogConsumerScopeError('Observed relationships differ from the catalog: ' + row['entity'])
        for name, descriptor in effective.items():
            _relationship(links[name])
            if links[name]['cardinality'] != descriptor['cardinality']:
                raise CatalogConsumerScopeError('Observed relationship cardinality differs from the catalog')
            for destination in links[name]['destinations']:
                if destination['entity'] not in entities or not _assignable(
                        destination['entity'], descriptor['destination_type'], ancestors):
                    raise CatalogConsumerScopeError('Observed destination is outside the catalog relationship type')
        fields = row['properties']
        if type(fields) is not dict:
            raise CatalogConsumerScopeError('Observed properties must be a descriptor map')
        if bind_properties:
            if set(fields) != set(properties[row['entity']]):
                raise CatalogConsumerScopeError('Observed properties differ from the catalog: ' + row['entity'])
            for name, prop in fields.items():
                declared = properties[row['entity']][name]['data_type']
                # Only the canonical field counts. A parallel dataType/type alias
                # cannot satisfy or override the catalog data type.
                if type(prop) is not dict or any(key in prop for key in ('dataType', 'datatype', 'type')):
                    raise CatalogConsumerScopeError('Property data type alias cannot replace data_type')
                if type(prop.get('data_type')) is not str or prop['data_type'] != declared:
                    raise CatalogConsumerScopeError(
                        'Observed property data type differs from the catalog: ' + row['entity'] + '.' + name)
                bound_types.add((row['entity'], name, declared))
        else:
            for name, prop in sorted(fields.items()):
                if type(name) is not str or type(prop) is not dict:
                    raise CatalogConsumerScopeError('Observed property descriptor must stay literal')
                unchecked.append(dict(entity=row['entity'], property=name))
    binding = dict(scope=proof, relationship_descriptors_bound=True,
        property_descriptors_bound=bind_properties, property_data_types_bound=bind_properties,
        properties_checked=bind_properties, descriptor_binding_complete=bind_properties,
        unchecked_properties=unchecked,
        bound_property_types=[dict(entity=entity, property=name, data_type=data_type)
            for entity, name, data_type in sorted(bound_types)],
        observed_entities=sorted(observed_types),
        observed_direct_consumer_types=sorted(observed_types & set(proof['direct_consumer_types'])),
        consumer_instances_verified=False, object_census_complete=False,
        whole_sdk_closure_verified=False, authoring_authorized=False,
        native_qualified=False, release_authorized=False, write_hash=None)
    return binding



def _bound_type_set(rows):
    return {(row['entity'], row['property'], row['data_type']) for row in rows}


def _created_delta_property_types_allowed(before_types, after_types, created):
    """Existing bound types must stay; after may add catalog types of created entities."""
    if type(created) is not list:
        return False
    before = _bound_type_set(before_types)
    after = _bound_type_set(after_types)
    created_entities = {row['entity'] for row in created if type(row) is dict and type(row.get('entity')) is str}
    added = after - before
    return before <= after and all(entity in created_entities for entity, _name, _type in added)


def prove_persistent_consumer_scope(contract, before_layers, after_layers, before_capture, after_capture,
        before_parameter_report, after_parameter_report, created, catalog, *, metadata_claims=None):
    """Bind a persistent delta to catalog relationship and property data types.

    Runtime ``data_type`` must equal the catalog ``data_type`` exactly. Default
    text is not executed or compared. Matching types do not census instances
    or authorize a write.
    """
    from batchweaponiser.fmod.fmod_metadata_object_reader import verify_persistent_parameter_delta
    details = dict(phase='persistent_delta', consumer_instances_verified=False,
        object_census_complete=False, property_data_types_bound=False, property_descriptors_bound=False,
        descriptor_binding_complete=False, authoring_authorized=False, native_qualified=False,
        release_authorized=False, write_hash=None)
    try:
        delta = verify_persistent_parameter_delta(contract, before_layers, after_layers, before_capture,
            after_capture, before_parameter_report, after_parameter_report, created)
        details['phase'] = 'catalog_property_binding'
        before = bind_observed_consumer_scope(catalog, delta['before_sdk_objects'],
            metadata_claims=metadata_claims, bind_properties=True)
        after = bind_observed_consumer_scope(catalog, delta['after_sdk_objects'],
            metadata_claims=metadata_claims, bind_properties=True)
        if (before['scope']['scope_sha256'] != after['scope']['scope_sha256']
                or before['scope']['acquisition_verified'] is not after['scope']['acquisition_verified']
                or before['property_data_types_bound'] is not True or after['property_data_types_bound'] is not True
                or before['unchecked_properties'] or after['unchecked_properties']
                or not _created_delta_property_types_allowed(before['bound_property_types'],
                    after['bound_property_types'], created)):
            raise CatalogConsumerScopeError('Persistent property data types do not match the catalog on both sides')
        if delta.get('persistent_sdk_delta_verified') is not True or delta.get('whole_sdk_closure_verified') is not False:
            raise CatalogConsumerScopeError('Persistent delta is not an unqualified covered comparison')
        details.update(phase='catalog_scope_bound', scope=before['scope'], before_binding=before, after_binding=after,
            persistent_sdk_delta_verified=True, property_descriptors_bound=True, property_data_types_bound=True,
            descriptor_binding_complete=True, relationship_descriptors_bound=True,
            acquisition_verified=before['scope']['acquisition_verified'],
            bound_property_types=after['bound_property_types'])
        if any(details[key] is not False for key in (
                'consumer_instances_verified', 'object_census_complete', 'authoring_authorized',
                'native_qualified', 'release_authorized')) or details['write_hash'] is not None:
            raise CatalogConsumerScopeError('Property binding cannot grant instance or write authority')
        return details
    except CatalogConsumerScopeError as error:
        error.details = {**details, **error.details, 'error': str(error)}
        raise
    except (ValueError, TypeError, KeyError, IndexError) as error:
        details['underlying'] = getattr(error, 'details', None)
        raise CatalogConsumerScopeError(str(error), details) from error


def prove_restored_consumer_scope(contract, before_layers, after_layers, before_capture, after_capture,
        before_parameter_report, after_parameter_report, created, catalog, *, metadata_claims=None):
    """Bind exact covered restoration to catalog property data types.

    Equal objects are not enough: both sides must use the catalog data type.
    A match does not census other instances or authorize rollback or a write.
    """
    from batchweaponiser.fmod.fmod_metadata_object_reader import verify_persistent_parameter_restoration
    details = dict(phase='persistent_restoration', consumer_instances_verified=False,
        object_census_complete=False, property_data_types_bound=False, property_descriptors_bound=False,
        descriptor_binding_complete=False, covered_sdk_restored=False, state_uncertain=True,
        authoring_authorized=False, native_qualified=False, rollback_authorized=False,
        release_authorized=False, write_hash=None)
    try:
        restored = verify_persistent_parameter_restoration(contract, before_layers, after_layers, before_capture,
            after_capture, before_parameter_report, after_parameter_report, created)
        details['phase'] = 'catalog_property_binding'
        before = bind_observed_consumer_scope(catalog, restored['before_sdk_objects'],
            metadata_claims=metadata_claims, bind_properties=True)
        after = bind_observed_consumer_scope(catalog, restored['after_sdk_objects'],
            metadata_claims=metadata_claims, bind_properties=True)
        if (before['scope']['scope_sha256'] != after['scope']['scope_sha256']
                or before['scope']['acquisition_verified'] is not after['scope']['acquisition_verified']
                or before['bound_property_types'] != after['bound_property_types']
                or before['property_data_types_bound'] is not True or after['property_data_types_bound'] is not True
                or before['unchecked_properties'] or after['unchecked_properties']):
            raise CatalogConsumerScopeError('Restored property data types do not match the catalog on both sides')
        if (restored.get('covered_sdk_restored') is not True or restored.get('whole_sdk_closure_verified') is not False
                or restored.get('rollback_authorized') is not False or restored.get('authoring_authorized') is not False
                or restored.get('native_qualified') is not False or restored.get('release_authorized') is not False):
            raise CatalogConsumerScopeError('Covered restoration is not an unqualified exact comparison')
        details.update(phase='catalog_scope_bound', scope=before['scope'], before_binding=before, after_binding=after,
            covered_sdk_restored=True, state_uncertain=False, property_descriptors_bound=True,
            property_data_types_bound=True, descriptor_binding_complete=True, relationship_descriptors_bound=True,
            acquisition_verified=before['scope']['acquisition_verified'],
            bound_property_types=before['bound_property_types'])
        if any(details[key] is not False for key in (
                'consumer_instances_verified', 'object_census_complete', 'authoring_authorized',
                'native_qualified', 'rollback_authorized', 'release_authorized')) or details['write_hash'] is not None:
            raise CatalogConsumerScopeError('Property binding cannot grant instance, rollback or write authority')
        return details
    except CatalogConsumerScopeError as error:
        error.details = {**details, **error.details, 'error': str(error)}
        raise
    except (ValueError, TypeError, KeyError, IndexError) as error:
        details['underlying'] = getattr(error, 'details', None)
        raise CatalogConsumerScopeError(str(error), details) from error
