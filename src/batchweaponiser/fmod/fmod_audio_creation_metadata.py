"""Exact new-AudioFile pending Metadata prefixes, never creation authority.

Pure comparisons only: no file/SDK calls, XML writes, Token, deletion or Save.
The owning host authenticates original preparation and actual fixed SDK stage
receipts. Self-consistent JSON/hashes cannot prove a real SDK call or ownership.
Unknown serialization fails closed; this candidate is NOT native qualification.
"""
from copy import deepcopy
import json
import math

from batchweaponiser.fmod.fmod_audio_consumers import _guid
from batchweaponiser.fmod.fmod_audio_import_delta import _verified_inventory, _value_field, _number, _profile_values
from batchweaponiser.fmod.fmod_metadata_semantics import _inventory, compare_metadata_content
from batchweaponiser.fmod.fmod_owned_audio_registration import _json
from batchweaponiser.fmod.fmod_source_sync import _hash, _key, MAX_ENTRIES
from batchweaponiser.fmod.fmod_sync_import_contract import _relation

PROPERTIES = ('assetPath', 'frequencyInKHz', 'channelCount', 'length')
REPORT_FIELDS = {'ok', 'phase', 'attempted', 'move_attempted', 'returned_id',
    'model_creation_verified', 'created_audio_id', 'observations', 'error', 'diagnostic_error',
    'writes_may_have_applied', 'state_uncertain', 'rollback_confirmed',
    'filesystem_ownership_verified', 'metadata_delta_verified', 'native_effects_qualified',
    'public_dispatch_supported'}


def _bound(value, key='contract_sha256'):
    if type(value) is not dict or value.get(key) != _hash({k: v for k, v in value.items() if k != key}):
        raise ValueError('Original contract hash changed')


def _state(graph, census):
    """Sort only unordered inventories, never discard an unknown field."""
    result = _json({'graph': graph, 'census': census})
    # JS numbers are binary64: 8 and 8.0 are the same observation. Never coerce
    # booleans, negative zero or integers that lose precision at the SDK edge.
    def numbers(value):
        if type(value) in (int, float):
            binary = float(value)
            if not math.isfinite(binary) or (binary == 0 and math.copysign(1, binary) < 0):
                raise ValueError('SDK receipt contains non-lossless numeric data')
            if type(value) is int and int(binary) != value:
                raise ValueError('SDK receipt integer loses binary64 precision')
            return int(binary) if binary.is_integer() else binary
        if type(value) is list: return [numbers(v) for v in value]
        if type(value) is dict: return {k: numbers(v) for k, v in value.items()}
        return value
    result = numbers(result)
    if len(json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode('utf-8')) > 4194304:
        raise ValueError('SDK receipt state exceeds fixed actor byte budget')
    g = result['graph']
    # Official path_preservation_read.js since 164f270 returns a complete-page
    # envelope (page, page_count, total_nodes, start_index). Import runtime and
    # mcp_bridge already accept that official envelope and compare the core
    # graph only. inspect_owned_import_state reads the same reader directly, so
    # this receipt normalizer must use the same complete-first-page rule.
    _envelope = ('page', 'page_count', 'start_index', 'total_nodes')
    present = [key for key in _envelope if type(g) is dict and key in g]
    if present:
        nodes = g.get('nodes') if type(g) is dict else None
        def _exact_int(value):
            return type(value) is int and not isinstance(value, bool)
        if (type(g) is not dict or len(present) != 4
                or not all(_exact_int(g[key]) for key in _envelope)
                or g['page'] != 0 or g['page_count'] != 1 or g['start_index'] != 0
                or type(nodes) is not list or len(nodes) > 20000
                or g['total_nodes'] < 0 or g['total_nodes'] != len(nodes)):
            raise ValueError('SDK receipt graph page envelope is not a complete first page')
        for key in _envelope:
            del g[key]
    if type(g) is not dict or set(g) != {'schema', 'project_path', 'workspace_id', 'roots', 'nodes', 'problems', 'truncated'}:
        raise ValueError('SDK receipt graph shape changed')
    if type(g['schema']) is not int or g['schema'] != 1 or g['truncated'] is not False or g['problems'] != []:
        raise ValueError('SDK receipt graph is incomplete')
    if any(type(rows) is not list or len(rows) > 20000 for rows in (g['roots'], g['nodes'], result['census'])):
        raise ValueError('SDK receipt roots/nodes/census require bounded arrays')
    for identifier in g['roots']:
        if _guid(identifier) != identifier: raise ValueError('Noncanonical SDK graph root')
    for node in g['nodes']:
        if (type(node) is not dict or set(node) != {'id', 'entity', 'path', 'properties', 'relationships'}
                or type(node['properties']) is not dict or type(node['relationships']) is not dict
                or _guid(node['id']) != node['id']):
            raise ValueError('SDK graph node shape is unknown')
        for relation in node['relationships'].values():
            if (type(relation) is not dict or set(relation) != {'cardinality', 'ordered', 'destinations'}
                    or relation['cardinality'] not in ('ToOne', 'ToMany') or type(relation['ordered']) is not bool
                    or type(relation['destinations']) is not list or len(relation['destinations']) > 20000):
                raise ValueError('SDK graph relationship shape is unknown')
            for identifier in relation['destinations']:
                if _guid(identifier) != identifier: raise ValueError('Noncanonical SDK graph destination')
            if relation['ordered'] is False: relation['destinations'].sort()
    for row in result['census']:
        if (type(row) is not dict or set(row) != {'id', 'entity', 'isValid', 'assetPath'}
                or _guid(row['id']) != row['id'] or row['entity'] != 'AudioFile' or type(row['isValid']) is not bool):
            raise ValueError('SDK full census row shape is unknown')
    g['roots'].sort(); g['nodes'].sort(key=lambda n: n['id'])
    result['census'].sort(key=lambda row: row['id'])
    return result


def compile_import_metadata_template(before_content, mixed_contract):
    """Bind a fixed fail-closed XML shape to the ORIGINAL complete mixed plan.

    Existing XML is not a default-field exemption: every new object must have the
    literal known shape below. Native new-object serialization needs separate Test
    qualification. Original default/existing fields are never rewritten here.
    """
    _bound(mixed_contract)
    if (mixed_contract.get('kind') != 'source_bound_mixed_audio_sync'
            or mixed_contract.get('registration_policy') != 'owned_final_path'):
        raise ValueError('Exact original owned-final-path mixed contract required')
    before = _verified_inventory(before_content)
    if mixed_contract['replacement_contract']['before_content_sha256'] != _hash(before['files']):
        raise ValueError('Creation template differs from original Metadata binding')
    models = {doc['attributes'].get('serializationModel') for doc in before['documents'].values()}
    if len(models) != 1 or not next(iter(models)):
        raise ValueError('Original Metadata serialization model is unknown or inconsistent')
    actors = mixed_contract['imports']
    if type(actors) is not list or len(actors) > MAX_ENTRIES:
        raise ValueError('Bounded original SDK create partition required')
    templates = []
    for row in actors:
        actor = row['actor']; _bound(actor)
        if actor['kind'] != 'exact_owned_audio_registration':
            raise ValueError('Creation Metadata does not upgrade an external-copy actor')
        values = _profile_values(row['source_profile'])
        props = {'assetPath': actor['asset_path'], 'channelCount': int(values['channelCount']),
            'frequencyInKHz': values['frequencyInKHz'], 'length': values['length'],
            'color': 'Default', 'isStreaming': False, 'note': ''}
        links = {k: _relation() for k in ('dataReferees', 'encodingSettings', 'programmerSounds', 'sounds')}
        links['masterAssetFolder'] = _relation([actor['root_folder_id']], one=True)
        if _hash(actor['audio_properties']) != _hash(props) or actor['audio_relationships'] != links:
            raise ValueError('New AudioFile defaults/layout differ from source-derived literal template')
        if actor['transient_asset_path'] != actor['asset_path']:
            raise ValueError('Owned registration must already use its exact final path')
        if any(actor[k] != mixed_contract['initial_graph'][k] for k in ('project_path', 'workspace_id')):
            raise ValueError('Creation actor belongs to another project')
        templates.append({'actor': deepcopy(actor), 'source_relative': row['source_relative'],
            'numeric_binary64': {k: values[k].hex() for k in ('frequencyInKHz', 'channelCount', 'length')}})
    result = {'schema': 1, 'kind': 'exact_new_audio_metadata_template',
        'mixed_contract_sha256': mixed_contract['contract_sha256'],
        'before_content_sha256': _hash(before['files']), 'serialization_model': next(iter(models)),
        'xml_declaration': '<?xml version="1.0" encoding="UTF-8"?>',
        'initial_state': _state(mixed_contract['initial_graph'], mixed_contract['full_audio_census']),
        'imports': templates, 'serialization_shape': 'audio_four_properties_master_asset_folder_v1',
        'runtime_qualified': False, 'authorization_verified': False, 'executable': False}
    result['contract_sha256'] = _hash(result)
    return result


def compile_import_metadata_prefix(before_content, mixed_contract, template, receipts, *, expected_template_sha256):
    """Recheck returned GUID and every ordered graph/census observation.

Receipt hashes are HOST bindings, not proof of receipt authenticity. The real
consumed-Token/lease executor must persist/authenticate the original SDK return.
Never derive a GUID from pending XML, diagnostic observations or a boolean.
"""
    rebuilt = compile_import_metadata_template(before_content, mixed_contract)
    if _hash(template) != _hash(rebuilt) or rebuilt['contract_sha256'] != expected_template_sha256:
        raise ValueError('Creation template differs from original pre-write binding')
    if type(receipts) is not list or len(receipts) > len(rebuilt['imports']):
        raise ValueError('Ordered SDK registration prefix required')
    before = _verified_inventory(before_content)
    state = deepcopy(rebuilt['initial_state']); creations = []
    known = set(before['objects']) | {n['id'] for n in state['graph']['nodes']} | {n['id'] for n in state['census']}
    names = {_key(name) for name in before['files']}
    digests = []
    for index, receipt in enumerate(receipts):
        if type(receipt) is not dict or set(receipt) != {'actor_sha256', 'report_sha256', 'report'}:
            raise ValueError('Exact authenticated SDK stage receipt required')
        stage = rebuilt['imports'][index]; actor = stage['actor']; report = receipt['report']
        if receipt['actor_sha256'] != actor['contract_sha256'] or receipt['report_sha256'] != _hash(report):
            raise ValueError('SDK stage receipt differs from original ordered actor/report binding')
        if type(report) is not dict or set(report) != REPORT_FIELDS:
            raise ValueError('Fixed successful SDK report shape is unknown')
        true_fields = ('ok', 'attempted', 'model_creation_verified', 'writes_may_have_applied')
        false_fields = ('move_attempted', 'state_uncertain', 'rollback_confirmed',
            'filesystem_ownership_verified', 'metadata_delta_verified', 'native_effects_qualified', 'public_dispatch_supported')
        if (any(report[k] is not True for k in true_fields) or any(report[k] is not False for k in false_fields)
                or report['phase'] != 'complete' or report['error'] is not None or report['diagnostic_error'] is not None):
            raise ValueError('SDK stage is failed, uncertain, incomplete or claims unqualified authority')
        identifier = _guid(report['returned_id'])
        if identifier != report['returned_id'] or report['created_audio_id'] != identifier or identifier in known:
            raise ValueError('SDK returned/created GUID is absent, reused, tombstoned or disagrees')
        path = 'AudioFile/' + identifier + '.xml'
        if _key(path) in names: raise ValueError('SDK creation Metadata file collides with original inventory')
        known.add(identifier); names.add(_key(path))
        after = deepcopy(state)
        registry = next(n for n in after['graph']['nodes'] if n['id'] == actor['root_folder_id'])
        registry['relationships']['assets']['destinations'].append(identifier)
        after['graph']['nodes'].append({'id': identifier, 'entity': 'AudioFile', 'path': None,
            'properties': deepcopy(actor['audio_properties']), 'relationships': deepcopy(actor['audio_relationships'])})
        after['census'].append({'id': identifier, 'entity': 'AudioFile', 'isValid': True, 'assetPath': actor['asset_path']})
        after = _state(after['graph'], after['census'])
        observations = report['observations']
        if type(observations) is not dict or set(observations) != {'before', 'before_sdk', 'after_import', 'final', 'handoff'}:
            raise ValueError('SDK registration lacks the complete fixed observation sequence')
        for label, wanted in (('before', state), ('before_sdk', state), ('after_import', after), ('final', after), ('handoff', after)):
            pair = observations[label]
            if type(pair) is not dict or set(pair) != {'first', 'second'}:
                raise ValueError('SDK observation pair is incomplete: ' + label)
            for side in ('first', 'second'):
                observed = pair[side]
                if type(observed) is not dict or set(observed) != {'graph', 'census'} or _hash(_state(**observed)) != _hash(wanted):
                    raise ValueError('SDK graph/census differs from exact source template at ' + label + '/' + side)
        creations.append({'id': identifier, 'file': path, 'actor_sha256': actor['contract_sha256'],
            'asset_path': actor['asset_path'], 'root_folder_id': actor['root_folder_id'],
            'numeric_binary64': deepcopy(stage['numeric_binary64'])})
        state = after; digests.append(receipt['report_sha256'])
    result = {'schema': 1, 'kind': 'exact_new_audio_metadata_prefix',
        'template_sha256': rebuilt['contract_sha256'], 'receipts': deepcopy(receipts),
        'receipt_sha256s': digests, 'creations': creations, 'final_state': state,
        'import_partition_complete': len(receipts) == len(rebuilt['imports']),
        'runtime_qualified': False, 'authorization_verified': False, 'filesystem_ownership_verified': False,
        'full_sync_complete': False, 'executable': False}
    result['contract_sha256'] = _hash(result)
    return result


def _leaf(tag, text):
    return {'tag': tag, 'attributes': {}, 'text': text, 'tail': None, 'children': []}


def _expected_object(creation, actual):
    fields = {}
    for name in PROPERTIES:
        if name == 'assetPath': text = creation['asset_path']
        else:
            text = _value_field(actual, name)['text']
            if _number(text, name).hex() != creation['numeric_binary64'][name]:
                raise ValueError('Created AudioFile numeric leaf differs from source: ' + name)
        fields['property:' + name] = {'tag': 'property', 'attributes': {'name': name}, 'text': None,
            'tail': None, 'children': [_leaf('value', text)]}
    fields['relationship:masterAssetFolder'] = {'tag': 'relationship', 'attributes': {'name': 'masterAssetFolder'},
        'text': None, 'tail': None, 'children': [_leaf('destination', creation['root_folder_id'])]}
    return {'file': creation['file'], 'class': 'AudioFile',
        'attributes': {'class': 'AudioFile', 'id': creation['id']}, 'fields': fields,
        'order': ['property:' + name for name in PROPERTIES] + ['relationship:masterAssetFolder'],
        'text': None, 'tail': None}


def verify_import_metadata_pending(before_content, saved_content, pending_content, mixed_contract,
        template, prefix, *, expected_template_sha256, expected_prefix_sha256):
    """ALL saved bytes and effective XML/opaque content; no file-level exemption."""
    result = {'complete': False, 'matches_expected_pending_delta': False, 'delta_sha256': None,
        'saved_diff': None, 'effective_diff': None, 'pending_files': [], 'problems': [],
        'runtime_qualified': False, 'authorization_verified': False, 'import_attribution_verified': False,
        'filesystem_ownership_verified': False, 'full_sync_complete': False, 'executable': False}
    try:
        # Compute complete diagnostics even when a receipt/template is rejected.
        result['saved_diff'] = compare_metadata_content(before_content, saved_content)
        effective = dict(saved_content); effective.update(pending_content)
        result['effective_diff'] = compare_metadata_content(before_content, effective)
        current = compile_import_metadata_prefix(before_content, mixed_contract, template, prefix['receipts'],
            expected_template_sha256=expected_template_sha256)
        if _hash(current) != _hash(prefix) or current['contract_sha256'] != expected_prefix_sha256:
            raise ValueError('Creation prefix differs from original SDK receipt binding')
        before = _verified_inventory(before_content); after = _verified_inventory(effective)
        pending = _inventory(pending_content)
        if pending['problems'] or not result['saved_diff']['complete'] or not result['effective_diff']['complete']:
            raise ValueError('Metadata comparison is incomplete')
        result['pending_files'] = sorted(pending['files'])
        wanted_files = {row['file'] for row in current['creations']}
        if set(pending['files']) != wanted_files:
            result['problems'].append({'kind': 'pending_file_set_mismatch',
                'unexpected': sorted(set(pending['files'])-wanted_files), 'missing': sorted(wanted_files-set(pending['files']))})
        if result['saved_diff']['file_changes']:
            result['problems'].append({'kind': 'saved_metadata_changed_without_save_authority'})
        wanted_objects = deepcopy(before['objects']); wanted_documents = deepcopy(before['documents'])
        for row in current['creations']:
            try:
                raw = pending_content.get(row['file'])
                if raw is not None and not raw.startswith(template['xml_declaration'].encode('ascii')):
                    result['problems'].append({'kind': 'new_audio_prolog_mismatch', 'file': row['file']})
                wanted_objects[row['id']] = _expected_object(row, after['objects'][row['id']])
                wanted_documents[row['file']] = {'attributes': {'serializationModel': template['serialization_model']},
                    'text': None, 'tail': None, 'order': [{'object': row['id']}]}
            except (KeyError, ValueError, TypeError) as exc:
                result['problems'].append({'kind': 'new_audio_shape_mismatch', 'id': row['id'], 'error': str(exc)})
        for identifier in sorted(wanted_objects.keys() | after['objects'].keys()):
            if wanted_objects.get(identifier) != after['objects'].get(identifier):
                result['problems'].append({'kind': 'unexpected_object_delta', 'id': identifier})
        for path in sorted(wanted_documents.keys() | after['documents'].keys()):
            if wanted_documents.get(path) != after['documents'].get(path):
                result['problems'].append({'kind': 'unexpected_document_delta', 'file': path})
        for change in result['effective_diff']['file_changes']:
            if change['key'] not in wanted_files or change['before_present'] or not change['after_present']:
                result['problems'].append({'kind': 'unexpected_file_delta', 'file': change['key']})
        result['complete'] = True
        result['matches_expected_pending_delta'] = not result['problems']
        if not result['problems']: result['delta_sha256'] = _hash(result)
    except (ValueError, KeyError, TypeError, OverflowError, RecursionError, StopIteration) as exc:
        result['problems'].append({'kind': 'invalid_evidence', 'error': str(exc)})
    return result
