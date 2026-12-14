"""Offline parsing of the observed Model.document grammar, never SDK authority.

Defaults and required expressions are documentation strings, not executable
expressions. A syntactically valid catalog does not prove an acquisition was
complete, stable, or that instances/consumers have been inspected.
"""
import hashlib
import json
import re


MAX_TEXT_UNITS = 524288
_IDENTIFIER = r'[A-Za-z_][A-Za-z0-9_]*'
_HEADER = re.compile(
    rf'({_IDENTIFIER}): superEntities: \[({_IDENTIFIER}(?:,{_IDENTIFIER})*|)\], '
    r'isAbstract: (true|false), isGlobal: (true|false), isSingleton: (true|false)')
_PROPERTY = re.compile(
    rf'  - property name: ({_IDENTIFIER}), dataType: ({_IDENTIFIER}), defaultValue: (.*)')
_RELATIONSHIP = re.compile(
    rf'  - relationship name: ({_IDENTIFIER}), cardinality: (ToOne|ToMany), '
    rf'destinationType: ({_IDENTIFIER}), isRequired: (.+)')
_DATA_TYPES = frozenset(('Bool', 'ByteArray', 'Color', 'Double', 'Enum', 'Flags',
    'Float', 'Guid', 'Int', 'String', 'StringList', 'UInt', 'Utf8', 'Variant'))


def parse_sdk_catalog_document(document):
    """Return canonical descriptors from text only; reject every unparsed line.

    The separate raw digest preserves order/whitespace changes. The normalized
    digest is only for comparison of descriptors, never an Apply CAS hash.
    """
    if type(document) is not str or not document:
        raise ValueError('Nonempty primitive model document required')
    if len(document) > MAX_TEXT_UNITS:
        raise ValueError('Offline model document text budget exceeded')
    encoded = document.encode('utf-16-le')  # Reject unpaired surrogates.
    if len(encoded) // 2 > MAX_TEXT_UNITS:
        raise ValueError('Offline model document text budget exceeded')
    text = document.replace('\r\n', '\n')
    if any(ord(char) < 32 and char != '\n' for char in text):
        raise ValueError('Unsupported model document control character')
    if not text.endswith('\n'):
        raise ValueError('Model document must end at a full line boundary')
    entities = {}
    current = None
    members = set()
    for number, line in enumerate(text[:-1].split('\n'), 1):
        header = _HEADER.fullmatch(line)
        if header:
            name, bases, abstract, global_, singleton = header.groups()
            if name in entities:
                raise ValueError(f'Duplicate model entity at line {number}')
            parents = bases.split(',') if bases else []
            if len(parents) != len(set(parents)):
                raise ValueError(f'Duplicate model super entity at line {number}')
            current = dict(name=name, super_entities=sorted(parents),
                is_abstract=abstract == 'true', is_global=global_ == 'true',
                is_singleton=singleton == 'true', properties=[], relationships=[])
            entities[name] = current
            members = set()
            continue
        prop = _PROPERTY.fullmatch(line)
        relation = _RELATIONSHIP.fullmatch(line)
        if current is None or not (prop or relation):
            raise ValueError(f'Unsupported model document line {number}')
        match = prop or relation
        name = match.group(1)
        if name in members:
            raise ValueError(f'Duplicate model member at line {number}')
        members.add(name)
        if prop:
            _, data_type, default = prop.groups()
            if data_type not in _DATA_TYPES:
                raise ValueError(f'Unknown model data type at line {number}')
            current['properties'].append(dict(name=name, data_type=data_type,
                default_value_text=default))
        else:
            _, cardinality, destination, required = relation.groups()
            current['relationships'].append(dict(name=name, cardinality=cardinality,
                destination_type=destination, required_expression_text=required))

    for entity in entities.values():
        references = entity['super_entities'] + [r['destination_type'] for r in entity['relationships']]
        if any(name not in entities for name in references):
            raise ValueError('Unresolved model entity reference')
        entity['properties'].sort(key=lambda row: row['name'])
        entity['relationships'].sort(key=lambda row: row['name'])

    # Iterative traversal keeps adversarially deep inheritance within Python's
    # stack budget. Relationship cycles are valid; inheritance cycles are not.
    done = set()
    for root in entities:
        active = set()
        pending = [(root, False)]
        while pending:
            name, exiting = pending.pop()
            if exiting:
                active.remove(name)
                done.add(name)
            elif name in active:
                raise ValueError('Cyclic model inheritance')
            elif name not in done:
                active.add(name)
                pending.append((name, True))
                pending.extend((parent, False) for parent in entities[name]['super_entities'])

    rows = [entities[name] for name in sorted(entities)]
    canonical = json.dumps(rows, sort_keys=True, ensure_ascii=True,
        separators=(',', ':'), allow_nan=False).encode('ascii')
    return dict(schema=1, grammar='model_document_descriptors_v1', entities=rows,
        entity_count=len(rows), format_validated=True, acquisition_verified=False,
        document_sha256=hashlib.sha256(document.encode('utf-8')).hexdigest(),
        descriptors_sha256=hashlib.sha256(canonical).hexdigest(),
        object_census_complete=False, authoring_authorized=False,
        native_qualified=False, write_hash=None)


def parse_stable_sdk_catalog(value, prepared):
    """Require the original two-read validator before describing a catalog."""
    from batchweaponiser.fmod.fmod_sdk_catalog import validate_sdk_catalog_report
    captured = validate_sdk_catalog_report(value, prepared)
    parsed = parse_sdk_catalog_document(captured['document'])
    return {**parsed, 'acquisition_verified': True,
        'runtime': captured['runtime'], 'reader_sha256': captured['reader_sha256']}
