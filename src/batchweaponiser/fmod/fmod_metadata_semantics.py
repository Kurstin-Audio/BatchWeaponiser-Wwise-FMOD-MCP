"""Loss-aware Metadata byte/object/field differences, NOT import authorization.

Consumes explicit byte maps supplied by a verified snapshot reader. No XML is
written, no file is opened, no relationship is assigned ownership, and no changed
field (including importer-looking fields) is automatically exempted.
"""
import hashlib
import xml.etree.ElementTree as ET

from batchweaponiser.fmod.fmod_audio_consumers import _guid
from batchweaponiser.fmod.fmod_source_sync import _hash, _key
from batchweaponiser.fmod.fmod_source_sync_authorization import _relative

MAX_CONTENT_BYTES = 16 * 1024**2
MAX_CONTENT_FILES = 10000
MAX_XML_NODES = 200000
MAX_XML_DEPTH = 64


class _Builder(ET.TreeBuilder):
    def __init__(self, budget):
        super().__init__(insert_comments=True, insert_pis=True)
        self.budget = budget
        self.depth = 0

    def _count(self):
        self.budget['nodes'] -= 1
        if self.budget['nodes'] < 0:
            raise ValueError('Metadata XML node budget exceeded')

    def start(self, tag, attrs):
        self._count()
        self.depth += 1
        if self.depth > MAX_XML_DEPTH:
            raise ValueError('Metadata XML depth budget exceeded')
        return super().start(tag, attrs)

    def end(self, tag):
        result = super().end(tag)
        self.depth -= 1
        return result

    def doctype(self, name, pubid, system):
        raise ValueError('Metadata DTD/entity declarations are forbidden')

    def comment(self, text):
        self._count()
        if self.depth == 0:
            raise ValueError('Metadata comments outside the document root are unsupported')
        return super().comment(text)

    def pi(self, target, text):
        self._count()
        if self.depth == 0:
            raise ValueError('Metadata processing instructions outside the root are unsupported')
        return super().pi(target, text)


def _space(value):
    return None if value is None or not value.strip() else value


def _preserve(node, inherited=False):
    mode = node.get('{http://www.w3.org/XML/1998/namespace}space')
    if mode not in (None, 'preserve', 'default'):
        raise ValueError('unsupported Metadata xml:space value')
    return inherited if mode is None else mode == 'preserve'


def _node(node, inherited=False):
    tag = '#comment' if node.tag is ET.Comment else '#processing-instruction' if node.tag is ET.ProcessingInstruction else node.tag
    preserve = _preserve(node, inherited)
    # Whitespace in a value leaf is user data. Only inter-element indentation is
    # normalized, and every raw-byte difference remains separately visible.
    return {'tag': tag, 'attributes': dict(sorted(node.attrib.items())),
            'text': _space(node.text) if len(node) and not preserve else node.text,
            'tail': node.tail if inherited else _space(node.tail), 'children': [_node(child, preserve) for child in node]}


def _inventory(content, *, _reuse=None, _parsed=None):
    result = {'files': {}, 'documents': {}, 'objects': {}, 'problems': []}
    if type(content) is not dict or len(content) > MAX_CONTENT_FILES:
        raise ValueError('Metadata content must be a bounded explicit file map')
    total = 0; names = set()
    for path, data in content.items():
        _relative(path)
        if _key(path) in names:
            raise ValueError('Metadata file path collision')
        names.add(_key(path))
        if type(data) is not bytes:
            raise ValueError('Metadata content must contain exact bytes')
        total += len(data)
        if total > MAX_CONTENT_BYTES:
            raise ValueError('Metadata content byte budget exceeded')
    budget = {'nodes': MAX_XML_NODES}
    for path, data in sorted(content.items()):
        prior = None if _reuse is None else _reuse.get(path)
        if prior is not None:
            original, file_record, document, objects, nodes = prior
            # Only share pure parsing of identical bytes. Count the full
            # original file and node cost again, and fall through to the
            # original parser on a duplicate GUID or insufficient budget.
            if data == original and nodes <= budget['nodes'] and objects.keys().isdisjoint(result['objects']):
                budget['nodes'] -= nodes
                result['files'][path] = file_record
                result['documents'][path] = document
                result['objects'].update(objects)
                continue
        result['files'][path] = {'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
        if not path.lower().endswith('.xml'):
            continue  # Opaque files still participate in the complete byte diff.
        try:
            # Only decode the observed UTF-8 Metadata representation. Do not
            # guess another encoding or let a DTD consult filesystem/network.
            nodes_before = budget['nodes']
            text = data.decode('utf-8-sig')
            parser = ET.XMLParser(target=_Builder(budget))
            root = ET.fromstring(text, parser=parser)
            if root.tag != 'objects' or not root.get('serializationModel'):
                raise ValueError('unsupported Metadata root/serialization model')
            root_preserve = _preserve(root)
            document = {'attributes': dict(sorted(root.attrib.items())), 'text': root.text if root_preserve else _space(root.text),
                        'tail': _space(root.tail), 'order': []}
            pending = {}
            for child in root:
                if child.tag in (ET.Comment, ET.ProcessingInstruction):
                    document['order'].append({'annotation': _node(child, root_preserve)})
                    continue
                if child.tag != 'object':
                    raise ValueError('unsupported Metadata top-level child')
                identifier = _guid(child.get('id'))
                entity = child.get('class')
                if type(entity) is not str or not entity or len(entity) > 32768:
                    raise ValueError('Metadata object class is missing or invalid')
                if identifier in result['objects'] or identifier in pending:
                    raise ValueError('duplicate Metadata object GUID')
                object_preserve = _preserve(child, root_preserve)
                fields = {}; order = []
                for index, field in enumerate(child):
                    if field.tag in ('property', 'relationship'):
                        name = field.get('name')
                        if type(name) is not str or not name or len(name) > 32768:
                            raise ValueError('Metadata field name is missing or invalid')
                        key = field.tag + ':' + name
                    else:
                        key = 'other:' + str(index)  # Unknown nodes are not discarded.
                    if key in fields:
                        raise ValueError('duplicate Metadata object field')
                    fields[key] = _node(field, object_preserve)
                    order.append(key)
                pending[identifier] = {'file': path, 'class': entity,
                    'attributes': dict(sorted(child.attrib.items())), 'fields': fields,
                    'order': order, 'text': child.text if object_preserve else _space(child.text),
                    'tail': child.tail if root_preserve else _space(child.tail)}
                document['order'].append({'object': identifier})
            result['documents'][path] = document
            result['objects'].update(pending)
            if _parsed is not None:
                _parsed[path] = (data, result['files'][path], document, pending, nodes_before - budget['nodes'])
        except (ValueError, ET.ParseError, UnicodeError, LookupError) as exc:
            result['problems'].append({'file': path, 'error': str(exc)})
    return result


def _changes(left, right):
    return [{'key': key, 'before': left.get(key), 'after': right.get(key),
             'before_present': key in left, 'after_present': key in right}
            for key in sorted(left.keys() | right.keys()) if key not in left or key not in right or left[key] != right[key]]


def compare_metadata_content(before, after):
    """Complete differences for supplied byte maps; never a filesystem snapshot.

    No public caller can replace a verified snapshot with this input. A complete
    result proves only parsing/comparison coverage, not importer attribution,
    authoring ownership, safe restoration, or permission to ignore any change.
    """
    return _compare_byte_maps(before, after)[0]


def _compare_byte_maps(before, after):
    """Compare and hand back the inventories of these exact two byte maps."""
    result = {'schema': 1, 'complete': False, 'comparison_sha256': None,
              'file_changes': [], 'document_changes': [], 'added_objects': [],
              'removed_objects': [], 'changed_objects': [], 'problems': [],
              'import_attribution_verified': False, 'authorization_verified': False,
              'executable': False}
    inventories = {}
    parsed = {}
    for label, content in (('before', before), ('after', after)):
        try:
            if label == 'before':
                inventory = _inventory(content, _parsed=parsed)
            else:
                earlier = inventories.get('before')
                inventory = _inventory(content, _reuse=parsed if earlier is not None and not earlier['problems'] else None)
            inventories[label] = inventory
            result['problems'].extend({'side': label, **p} for p in inventory['problems'])
        except (ValueError, TypeError, OverflowError, RecursionError) as exc:
            result['problems'].append({'side': label, 'error': str(exc)})
    if len(inventories) != 2:
        return result, inventories
    left, right = inventories['before'], inventories['after']
    result['file_changes'] = _changes(left['files'], right['files'])
    result['document_changes'] = _changes(left['documents'], right['documents'])
    # Malformed XML is never silently omitted to produce a partial object hash.
    if result['problems']:
        return result, inventories
    for identifier in sorted(left['objects'].keys() | right['objects'].keys()):
        a, b = left['objects'].get(identifier), right['objects'].get(identifier)
        if a is None:
            result['added_objects'].append({'id': identifier, 'object': b})
        elif b is None:
            result['removed_objects'].append({'id': identifier, 'object': a})
        elif a != b:
            result['changed_objects'].append({'id': identifier, 'before_file': a['file'], 'after_file': b['file'],
                'before_class': a['class'], 'after_class': b['class'],
                'field_changes': _changes(a['fields'], b['fields']),
                'structure_changes': _changes({k: v for k, v in a.items() if k != 'fields'},
                                             {k: v for k, v in b.items() if k != 'fields'})})
    result['before_content_sha256'] = _hash(left['files'])
    result['after_content_sha256'] = _hash(right['files'])
    result['complete'] = True
    result['comparison_sha256'] = _hash(result)
    return result, inventories


def _compared_inventory(inventories, side, content):
    # Reproduce the original typed validation error when a malformed or
    # over-budget byte map could not produce an inventory during comparison.
    return inventories[side] if side in inventories else _inventory(content)
