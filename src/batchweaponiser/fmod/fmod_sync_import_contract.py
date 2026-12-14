"""Bind new SDK imports to the ORIGINAL complete mixed source-sync review.

Pure preparation, not a Token issuer, filesystem owner or public write path.
Creates must never be pre-copied through the replacement writer. The returned
partition retains replacement/refresh/directory work; import model evidence
cannot certify the enclosing sync or grant deletion/recovery authority.
"""
from copy import deepcopy
import json
import math
from pathlib import Path

from batchweaponiser.fmod.fmod_audio_consumers import _guid
from batchweaponiser.fmod.fmod_audio_import_delta import (
    _reviewed_sync_audio_inputs, _profile_values, compile_audio_replacement_contract,
)
from batchweaponiser.fmod.fmod_audio_reference_graph import normalize_audio_reference_graph
from batchweaponiser.fmod.fmod_audio_tables import normalize_audio_tables
from batchweaponiser.fmod.fmod_source_sync import _hash, _key, MAX_ENTRIES
from batchweaponiser.fmod.fmod_source_sync_authorization import (
    normalize_sync_authorization, _check_fresh_sync_authorization, _relative,
)
from batchweaponiser.fmod.fmod_source_sync_delta import validate_sync_tree

_MANIFEST = ('schema', 'source', 'destination', 'asset_subdir', 'files',
             'ignored_source_files', 'destination_only', 'missing_asset_directories', 'deletions')
_GRAPH = ('schema', 'project_path', 'workspace_id', 'roots', 'nodes', 'problems', 'truncated')
_COMPONENTS = ('consumer_impact', 'reference_impact', 'audio_table_impact', 'audio_file_facts')
MAX_BYTES = 16 * 1024**2


def _relation(destinations=(), *, one=False):
    return {'cardinality': 'ToOne' if one else 'ToMany', 'ordered': False,
            'destinations': list(destinations)}


def _full_census(value, census, nodes):
    if type(value) is not list or len(value) > MAX_ENTRIES:
        raise ValueError('A complete bounded AudioFile census including tombstones is required')
    seen, live = set(), {}
    for row in value:
        if (type(row) is not dict or set(row) != {'id', 'entity', 'isValid', 'assetPath'}
                or row['entity'] != 'AudioFile' or type(row['isValid']) is not bool):
            raise ValueError('Full AudioFile census shape/validity is unknown')
        identifier = _guid(row['id'])
        if identifier != row['id'] or identifier in seen:
            raise ValueError('Full AudioFile census has duplicate/noncanonical GUIDs')
        seen.add(identifier)
        if row['isValid']:
            live[identifier] = _relative(row['assetPath'])
        elif row['assetPath'] is not None or identifier in nodes:
            raise ValueError('AudioFile tombstone must have no live graph node or path')
    if live != {row['id']: row['asset_path'] for row in census['audio_files']}:
        raise ValueError('Full AudioFile census and original live review disagree')
    return sorted(deepcopy(value), key=lambda row: row['id'])


def _review(preview, before_content):
    for side in ('source', 'destination'):
        validate_sync_tree(preview[side])
    if (type(preview.get('schema')) is not int or preview['schema'] != 1
            or _hash({k: preview[k] for k in _MANIFEST}) != preview['manifest_sha256']
            or _hash({k: preview[k] for k in ('manifest_sha256', 'project_identity', 'scan_limits')})
            != preview['preview_sha256']):
        raise ValueError('Original complete sync manifest/identity binding changed')
    # Validate joins too: recomputing a manifest hash cannot make fabricated
    # action/path/hash rows agree with the original complete tree observations.
    required_sources = {p for p in preview['source']['files'] if Path(p).suffix.lower() in {'.wav', '.amb'}}
    seen, targets, missing_dirs = set(), set(), set()
    destination_names = {_key(p): p for p in (*preview['destination']['files'], *preview['destination']['directories'])}
    if preview['asset_subdir']:
        _relative(preview['asset_subdir'])
    for row in preview['files']:
        source_path = _relative(row['source_relative'])
        target = '/'.join(p for p in (preview['asset_subdir'], source_path) if p)
        source = preview['source']['files'].get(source_path)
        if source is None:
            raise ValueError('Original source row is absent from complete trees')
        _relative(target)
        existing = destination_names.get(_key(target))
        if existing is not None and (existing != target or existing in preview['destination']['directories']):
            raise ValueError('Original destination has a physical name/type conflict')
        old = preview['destination']['files'].get(target)
        action = 'create' if old is None else 'identical' if old['sha256'] == source['sha256'] else 'replace'
        if (source_path in seen or source is None or row['destination_relative'] != target
                or row['source_file'] != str(Path(preview['source']['root']) / source_path)
                or row['source_sha256'] != source['sha256'] or row['size'] != source['size']
                or row['destination_sha256'] != (old['sha256'] if old else None)
                or row['action'] != action or row['problems'] != []
                or row['format'] != Path(source_path).suffix.lower()):
            raise ValueError('Original file action/path/hash does not join the complete trees')
        seen.add(source_path)
        targets.add(_key(target))
        parts = target.split('/')[:-1]
        for index in range(1, len(parts) + 1):
            parent = '/'.join(parts[:index])
            existing_parent = destination_names.get(_key(parent))
            if existing_parent is not None and (existing_parent != parent or existing_parent in preview['destination']['files']):
                raise ValueError('Original parent directory has a physical name/type conflict')
            if parent not in preview['destination']['directories']:
                missing_dirs.add(parent)
    if seen != required_sources:
        raise ValueError('Original manifest must cover every source WAV/AMB')
    if (preview['missing_asset_directories'] != sorted(missing_dirs)
            or preview['destination_only'] != [p for p in preview['destination']['files'] if _key(p) not in targets]
            or preview['ignored_source_files'] != [p for p in preview['source']['files'] if p not in required_sources]):
        raise ValueError('Original directory/preservation partition does not join the complete trees')
    census, profiles = _reviewed_sync_audio_inputs(preview, before_content)
    components = preview['dependency_review']['components']
    if set(components) != set(_COMPONENTS) or any(components[k] != _hash(preview[k]) for k in _COMPONENTS):
        raise ValueError('All four original dependency components must be reviewed together')
    if not census['event_dependencies_complete'] or not census['bank_membership_complete']:
        raise ValueError('Complete original Event/Bank dependency review is required')
    impact = preview['reference_impact']
    supplied = impact['evidence']
    refs = normalize_audio_reference_graph(supplied['graph'],
        reader_sha256=supplied['graph']['reader_sha256'], consumer_evidence=census)
    if (not refs['complete'] or refs['problems'] or _hash(refs) != _hash(supplied)
            or impact['preview_sha256'] != preview['preview_sha256']
            or impact['reference_sha256'] != refs['reference_sha256']):
        raise ValueError('Original complete reference graph changed')
    table_impact = preview['audio_table_impact']
    tables = table_impact['evidence']
    rebuilt = normalize_audio_tables(tables, reader_sha256=tables['reader_sha256'])
    if (not rebuilt['census_complete'] or not rebuilt['bank_forward_links_complete']
            or _hash(rebuilt) != _hash(tables)
            or table_impact['preview_sha256'] != preview['preview_sha256']
            or table_impact['audio_tables_sha256'] != tables['audio_tables_sha256']
            or any(tables[k] != census[k] for k in ('project_path', 'workspace_id'))):
        raise ValueError('Original complete AudioTable/Bank evidence changed')
    nodes = {row['id']: row for row in refs['graph']['nodes']}
    expected_entities = {row['id']: row['entity'] for name in ('events', 'event_instruments') for row in census[name]}
    actual_entities = {row['id']: row['entity'] for row in nodes.values()
                       if row['entity'] in {'Event', 'Snapshot', 'EventSound', 'CommandSound', 'SnapshotModule'}}
    if expected_entities != actual_entities:
        raise ValueError('Original graph and typed Event/instrument inventories disagree')
    if tables['tables'] or any(row['entity'] == 'AudioTable' for row in nodes.values()):
        raise ValueError('AudioTable physical dependencies still require a qualified policy')
    banks = {row['id']: row['path'] for row in census['banks']}
    if banks != {row['id']: row['path'] for row in tables['banks']} or banks != {
            row['id']: row['path'] for row in nodes.values() if row['entity'] == 'Bank'}:
        raise ValueError('Original Bank inventories disagree')
    required_profiles = {(side, path) for side in ('source', 'destination')
                         for path in preview[side]['files']
                         if Path(path).suffix.lower() in {'.wav', '.amb'}}
    if set(profiles) != required_profiles:
        raise ValueError('Audio profiles must cover every original WAV/AMB, not a selected subset')
    return census, profiles, refs, nodes


def compile_sync_import_contract(preview, before_content, inputs, *,
                                 source_authorization_scope, import_authorization_scopes,
                                 full_audio_census, registration_policy='sdk_copy_external'):
    """Partition the full original plan and bind every create to a fixed actor.

    Each input names source_relative/root_folder_id/folder_id, in reviewed order.
    Scopes are independently supplied exact actor scopes, in that same order.
    SDK temporary root paths are explicitly reserved in this ordering. Missing
    on-disk directories remain explicit work, not permission to create Studio
    folders. New GUIDs cannot be predicted and are NEVER invented here.
    """
    if type(registration_policy) is not str or registration_policy not in {'sdk_copy_external', 'owned_final_path'}:
        raise ValueError('Explicit qualified registration policy name required')
    owned = registration_policy == 'owned_final_path'
    census, profiles, refs, nodes = _review(preview, before_content)
    source_scope = normalize_sync_authorization(source_authorization_scope)
    receipt = _check_fresh_sync_authorization(preview, source_scope)
    if _hash(receipt) != _hash(preview.get('authorization')):
        raise ValueError('Original independent source scope receipt is missing or changed')
    full_census = _full_census(full_audio_census, census, nodes)
    actor_graph = {k: deepcopy(refs['graph'][k]) for k in _GRAPH}
    # The fixed JS actor accepts only lossless JSON and a joint 4MiB state.
    # Refuse during preparation, not after a future owner consumes a Token.
    def check_json(value):
        if type(value) is float and (not math.isfinite(value) or (value == 0 and math.copysign(1, value) < 0)):
            raise ValueError('Actor state contains a non-lossless JSON number')
        if type(value) is dict:
            for child in value.values():
                check_json(child)
        elif type(value) is list:
            for child in value:
                check_json(child)
    check_json(actor_graph)
    if len(json.dumps({'graph': actor_graph, 'census': full_census}, ensure_ascii=False, allow_nan=False).encode('utf-8')) > 4 * 1024**2:
        raise ValueError('Fixed import actor joint state byte budget exceeded')
    rows = preview['files']
    creates = {row['source_relative']: row for row in rows if row['action'] == 'create'}
    if (type(inputs) is not list or not creates or len(inputs) != len(creates)
            or type(import_authorization_scopes) is not list or len(import_authorization_scopes) != len(inputs)
            or any(type(row) is not dict or set(row) != {'source_relative', 'root_folder_id', 'folder_id'} for row in inputs)
            or any(type(row['source_relative']) is not str for row in inputs)
            or {row['source_relative'] for row in inputs} != set(creates)):
        raise ValueError('Ordered inputs and independent scopes must exactly cover ALL new imports')
    # Even a self-consistent serialized plan is not a live scan or consent proof.
    occupied = {_key(path) for path in (*preview['destination']['files'], *preview['destination']['directories'])}
    occupied.update(_key(row['asset_path']) for row in census['audio_files'])
    occupied.update(_key(path) for path in preview['missing_asset_directories'])
    actors = []
    workspace = census['workspace_id']
    for selected, scope in zip(inputs, import_authorization_scopes):
        row = creates[selected['source_relative']]
        source = str(Path(preview['source']['root']) / row['source_relative'])
        target = _relative(row['destination_relative'])
        basename = _relative(Path(row['source_relative']).name)
        transient = target if owned else basename
        if (row['source_file'] != source or row['format'] != '.wav'
                or not source.lower().endswith('.wav') or target.split('/')[-1] != basename):
            raise ValueError('New import requires the original exact absolute WAV and basename; no rename/AMB')
        if _key(transient) in occupied or _key(target) in occupied:
            raise ValueError('SDK transient/final path conflicts with original or earlier planned state')
        root, folder = _guid(selected['root_folder_id']), _guid(selected['folder_id'])
        if root != selected['root_folder_id'] or folder != selected['folder_id']:
            raise ValueError('Import folder GUID must be canonical')
        registry, parent = nodes.get(root), nodes.get(folder)
        if (not registry or registry['entity'] != 'MasterAssetFolder'
                or nodes[workspace]['relationships'].get('masterAssetFolder') != _relation([root], one=True)
                or registry['relationships'].get('workspace') != _relation([workspace], one=True)
                or registry['relationships'].get('assets', {}).get('cardinality') != 'ToMany'
                or registry['relationships']['assets'].get('ordered') is not False):
            raise ValueError('Exact reciprocal Workspace/master registry is required')
        if any(nodes[a['id']]['relationships'].get('masterAssetFolder') != _relation([root], one=True)
               or a['id'] not in registry['relationships']['assets']['destinations'] for a in census['audio_files']):
            raise ValueError('Every existing AudioFile must retain exact master registry membership')
        directory = target.rpartition('/')[0]
        if directory:
            if (not parent or parent['entity'] != 'EncodableAsset'
                    or parent['properties'].get('assetPath') != directory + '/'
                    or parent['relationships'].get('masterAssetFolder') != _relation([root], one=True)
                    or folder not in registry['relationships']['assets']['destinations']):
                raise ValueError('Exact existing classified Studio AssetFolder is required')
        elif folder != root:
            raise ValueError('Root import must name the master registry')
        profile = profiles[('source', row['source_relative'])]
        values = _profile_values(profile)
        actor = {'schema': 1, 'kind': 'exact_owned_audio_registration' if owned else 'exact_new_audio_import', 'project_path': census['project_path'],
            'workspace_id': workspace, 'source_file': source, 'source_sha256': row['source_sha256'],
            'transient_asset_path': transient, 'asset_path': target, 'root_folder_id': root, 'folder_id': folder,
            'audio_properties': {'assetPath': transient, 'channelCount': int(values['channelCount']),
                'frequencyInKHz': values['frequencyInKHz'], 'length': values['length'],
                'color': 'Default', 'isStreaming': False, 'note': ''},
            'audio_relationships': {'dataReferees': _relation(), 'encodingSettings': _relation(),
                'masterAssetFolder': _relation([root], one=True), 'programmerSounds': _relation(), 'sounds': _relation()}}
        fields = ['source_file', 'source_sha256', 'transient_asset_path', 'asset_path', 'root_folder_id', 'folder_id']
        if owned:
            actor['assets_root'] = preview['destination']['root']
            actor['owned_file'] = str(Path(actor['assets_root'])/target)
            fields += ['assets_root', 'owned_file']
        expected_scope = {'schema': 1, 'project_path': census['project_path'], 'workspace_id': workspace,
            'imports': [{k: actor[k] for k in fields} | {'new_entity': 'AudioFile'}],
            'existing_objects': [{'id': root, 'entity': 'MasterAssetFolder', 'relationships': ['assets']}],
            'related_refs': sorted({root, folder}), 'deletions': []}
        if type(scope) is not dict or _hash(scope) != _hash(expected_scope):
            raise ValueError('Exact independent new-import scope is missing or changed')
        actor['authorization_scope'] = deepcopy(scope)
        actor['contract_sha256'] = _hash(actor)
        actors.append({'source_relative': row['source_relative'], 'source_profile': deepcopy(profile), 'actor': actor})
        occupied.add(_key(target))  # A successful classified move releases ONLY its transient root slot.
    replacements = []
    for row in rows:
        if row['action'] in {'create', 'identical'}:
            continue
        if row['action'] != 'replace':
            raise ValueError('Conflicting/unknown original sync action')
        target = row['destination_relative']
        aliases = [a for a in census['audio_files'] if _key(a['asset_path']) == _key(target)]
        if not aliases or any(a['asset_path'] != target for a in aliases):
            raise ValueError('Every replacement needs exact existing AudioFile aliases')
        affected = {a['id'] for a in aliases}
        if any(r['audio_file_id'] in affected for r in refs['unclassified_references']):
            raise ValueError('Replacement has unknown Studio consumers')
        old_layout = _profile_values(profiles[('destination', target)])
        for alias in aliases:
            properties = nodes[alias['id']]['properties']
            if any(type(properties.get(field)) not in (int, float)
                   or float(properties[field]).hex() != value.hex() for field, value in old_layout.items()):
                raise ValueError('Original live replacement layout disagrees with destination audio facts')
        replacements.extend({'audio_file_id': a['id'], 'asset_path': target,
            'before_audio': profiles[('destination', target)],
            'after_audio': profiles[('source', row['source_relative'])]} for a in aliases)
    replacement = compile_audio_replacement_contract(before_content, replacements)
    result = {'schema': 1, 'kind': 'source_bound_mixed_audio_sync',
        'original_preview_sha256': _hash(preview), 'source_authorization_scope': source_scope,
        'source_authorization_binding_sha256': receipt['binding_sha256'],
        'reference_sha256': refs['reference_sha256'], 'initial_graph': actor_graph,
        'full_audio_census': full_census, 'inputs': deepcopy(inputs),
        'import_authorization_scopes': deepcopy(import_authorization_scopes), 'imports': actors,
        'replacement_contract': replacement,
        'partition': {'sdk_create_files': [deepcopy(r) for r in rows if r['action'] == 'create'],
            'filesystem_replace_files': [deepcopy(r) for r in rows if r['action'] == 'replace'],
            'filesystem_create_directories': deepcopy(preview['missing_asset_directories']),
            'identical_files': [deepcopy(r) for r in rows if r['action'] == 'identical'],
            'preserved_destination_only': deepcopy(preview['destination_only'])},
        'manifest_partition_complete': True, 'source_layout_effects_verified': True,
        'remaining_requirements': ['consumed Token and continuous project lease',
            'exclusive native file ownership and complete Metadata prefix contracts',
            'all replacement aliases ordered refresh under independent field scope',
            'durable causal host, interrupted-prefix recovery and native/public qualification'],
        'authorization_verified': False, 'filesystem_ownership_verified': False,
        'metadata_delta_verified': False, 'full_sync_complete': False,
        'native_effects_qualified': False, 'public_dispatch_supported': False, 'executable': False}
    if owned: result['registration_policy'] = registration_policy
    if len(json.dumps(result, ensure_ascii=True, allow_nan=False).encode('ascii')) > MAX_BYTES:
        raise ValueError('Mixed import contract byte budget exceeded')
    result['contract_sha256'] = _hash(result)
    return result
