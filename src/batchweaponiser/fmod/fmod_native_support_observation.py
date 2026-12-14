"""Independent schema5 observation DATA review. Never ownership or permission.

No Studio/filesystem/Token call, writable graph hash, default inference or
conversion to the legacy creator's raw evidence. All returned DATA is detached.
"""
import hashlib
import json
import math
from pathlib import PurePosixPath, PureWindowsPath
import re
from collections import Counter

from batchweaponiser.fmod.fmod_event_support_birth import COVERAGE, CONTAINER_COVERAGE, PLAYLIST_COVERAGE

NATIVE_EVENT_COVERAGE=COVERAGE|{'EventAutomatableProperties','MarkerTrack','MixerBusEffectChain','MixerBusPanner'}
NATIVE_CREATION_COVERAGE=NATIVE_EVENT_COVERAGE|{'EventFolder','MasterEventFolder','MixerMaster'}
NATIVE_PLAYLIST_COVERAGE=NATIVE_CREATION_COVERAGE|{'MultiSound','PlayPercentage','SingleSound','AudioFile'}
_PROFILES = {'event': COVERAGE, 'container': CONTAINER_COVERAGE, 'playlist': PLAYLIST_COVERAGE,
    'native_event':NATIVE_EVENT_COVERAGE,'native_creation':NATIVE_CREATION_COVERAGE,
    'native_playlist':NATIVE_PLAYLIST_COVERAGE}
_FLAGS = frozenset(('writes_performed', 'causal_creation_verified', 'whole_project_census_verified',
    'native_authoring_qualified', 'native_qualified', 'public_execution_qualified',
    'release_authorized', 'rollback_authorized'))
_ROOT = frozenset(('schema', 'mode', 'complete', 'coverage', 'passes', 'identity_observations',
    'problems', 'identity_policy', 'reference_observations', 'write_hash',
    'identity_observation_encoding', 'identity_observation_count', 'terminal_objects',
    'default_metadata_complete', 'unavailable_default_observations')) | _FLAGS
_PHASES = frozenset(('destination_lookup', 'relationship_map_host', 'property_map_host',
    'property_descriptor_host', 'property_map_host_after', 'census_lookup',
    'between_passes', 'final_pass', 'final_lookup'))
_GUID = re.compile(r'^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$')
_MAX_BYTES = 64 * 1024 * 1024


def _json(value):
    return json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True, separators=(',', ':'))


def _units(value):
    """The fixed JS producer's string budget counts UTF-16 code units."""
    return len(value.encode('utf-16-le')) // 2


def _copy(value):
    work = [0, 0]
    active = set()
    def visit(item, depth):
        work[0] += 1
        if depth > 64 or work[0] > 2000000:
            raise ValueError('Bounded complete native observation DATA required')
        kind = type(item)
        if item is None or kind is bool:
            return
        if kind is str:
            work[1] += len(item)
            if work[1] > _MAX_BYTES:
                raise ValueError('Native observation DATA exceeds byte budget')
            item.encode('utf-8')
            return
        if kind in (int, float):
            try:
                finite = math.isfinite(item)
            except OverflowError:
                finite = False
            if not finite or kind is float and item == 0 and math.copysign(1, item) < 0:
                raise ValueError('Finite non-negative-zero native literals required')
            return
        if kind not in (dict, list) or id(item) in active:
            raise ValueError('Exact acyclic native JSON DATA required without hooks')
        active.add(id(item))
        try:
            if kind is dict:
                for key, child in item.items():
                    if type(key) is not str:
                        raise ValueError('Exact native observation field names required')
                    visit(key, depth + 1)
                    visit(child, depth + 1)
            else:
                for child in item:
                    visit(child, depth + 1)
        finally:
            active.remove(id(item))
    visit(value, 0)
    encoded = _json(value).encode('ascii')
    if len(encoded) > _MAX_BYTES:
        raise ValueError('Native observation encoded DATA exceeds byte budget')
    return json.loads(encoded)


def _identity(row):
    if (type(row) is not dict or set(row) != {'project', 'workspace', 'application', 'version'}
            or any(type(row.get(key)) is not str or not row[key] or '\x00' in row[key]
                   for key in ('project', 'workspace', 'application'))
            or not _GUID.fullmatch(row['workspace'].lower())
            or not row['project'].lower().endswith('.fspro')
            or _units(row['application']) > 2048
            or type(row['version']) is not list or len(row['version']) != 4
            or any(type(n) is not int or not 0 <= n <= 2**53-1 for n in row['version'])):
        raise ValueError('Exact saved native runtime identity required')
    for field in ('project', 'application'):
        if not (PureWindowsPath(row[field]).is_absolute() or PurePosixPath(row[field]).is_absolute()):
            raise ValueError('Absolute native runtime identity paths required')
    return row


def _object(row):
    if (type(row) is not dict or set(row) != {'id', 'entity', 'isValid'}
            or type(row['id']) is not str or not _GUID.fullmatch(row['id'])
            or type(row['entity']) is not str or not row['entity'] or type(row['isValid']) is not bool):
        raise ValueError('Exact canonical native object identity required')
    return row


def _literal(value):
    if value is None or type(value) in (str, bool, int, float):
        return
    raise ValueError('Native property literal is unknown')


def _js_type(value):
    if value is None:
        return 'object'
    return 'boolean' if type(value) is bool else 'string' if type(value) is str else 'number'


def _objects(rows, coverage):
    if type(rows) is not list or len(rows) > 10000:
        raise ValueError('Complete bounded native object census required')
    records = {}
    unavailable = []
    property_count = 0
    for row in rows:
        if type(row) is not dict or set(row) != {'id', 'entity', 'isValid', 'properties', 'relationships'}:
            raise ValueError('Complete native object fields required')
        ref = _object({key: row[key] for key in ('id', 'entity', 'isValid')})
        if ref['id'] in records or ref['entity'] not in coverage:
            raise ValueError('Duplicate or uncovered native census identity')
        records[ref['id']] = row
        if type(row['properties']) is not dict or type(row['relationships']) is not dict:
            raise ValueError('Complete native property/relationship maps required')
        if len(row['properties']) > 1000 or len(row['relationships']) > 1000:
            raise ValueError('Native metadata map exceeds original bound')
        if not row['isValid'] and (row['properties'] or row['relationships']):
            raise ValueError('Invalid prior identity cannot claim live metadata')
        for name, prop in row['properties'].items():
            property_count += 1
            if not name or name in ('parent', 'dump', 'toString') or type(prop) is not dict:
                raise ValueError('Complete native property descriptor required')
            absent = prop.get('default_value_type') == 'undefined'
            keys = {'data_type', 'default_value_type', 'value', 'direct'} | (set() if absent else {'default_value'})
            if set(prop) != keys:
                raise ValueError('Native default absence/value fields disagree')
            for key in ('data_type', 'value', 'direct'):
                _literal(prop[key])
            if _json(prop['value']) != _json(prop['direct']):
                raise ValueError('Native property direct/value differs')
            if absent:
                unavailable.append((row['id'], name))
            else:
                _literal(prop['default_value'])
                if prop['default_value_type'] != _js_type(prop['default_value']):
                    raise ValueError('Native default literal type differs')
        for name, relation in row['relationships'].items():
            if not name or name in ('parent', 'dump', 'toString') or type(relation) is not dict:
                raise ValueError('Native relationship declaration is unknown')
            kind = relation.get('cardinality')
            keys = {'cardinality', 'destinations', 'direct'} | ({'ordered'} if kind == 'ToMany' else set())
            values = relation.get('destinations')
            if kind not in ('ToOne', 'ToMany') or set(relation) != keys or type(values) is not list or len(values) > 10000:
                raise ValueError('Native relationship cardinality/shape is unknown')
            ids = [_object(item)['id'] for item in values]
            if len(ids) != len(set(ids)):
                raise ValueError('Native relationship destination duplicated')
            if kind == 'ToOne':
                if len(values) > 1 or _json(relation['direct']) != _json(values[0] if values else None):
                    raise ValueError('Native ToOne direct differs')
            else:
                direct = relation['direct']
                if (type(relation['ordered']) is not bool or type(direct) is not list
                        or _json(direct) != _json(values)
                        or not relation['ordered'] and ids != sorted(ids)):
                    raise ValueError('Native ToMany ordering/direct differs')
    if [row['id'] for row in rows] != sorted(records):
        raise ValueError('Canonical native census ordering required')
    for row in rows:
        for relation in row['relationships'].values():
            for target in relation['destinations']:
                if target['entity'] in coverage:
                    found = records.get(target['id'])
                    if found is None or target != {key: found[key] for key in ('id', 'entity', 'isValid')}:
                        raise ValueError('Native covered destination disagrees with complete census')
    return records, unavailable, property_count


def validate_native_support_observation(payload, *, expected_identity, profile='event'):
    """Validate complete readonly DATA against independently supplied identity.

    The result is not an executable plan, creation proof, Token or writable hash.
    Legacy creator validators deliberately continue to reject schema5.
    """
    if type(profile) is not str or profile not in _PROFILES:
        raise ValueError('Exact native observation coverage profile required')
    expected = _identity(_copy(expected_identity))
    data = _copy(payload)
    if (type(data) is not dict or set(data) != _ROOT or type(data['schema']) is not int or data['schema'] != 5
            or data['mode'] != 'readonly-native-event-support' or data['identity_policy'] != 'native_observation_v1'
            or data['complete'] is not True or data['problems'] != [] or data['write_hash'] is not None
            or any(data[key] is not False for key in _FLAGS)):
        raise ValueError('Exact complete non-authorizing native observation required')
    coverage = _PROFILES[profile]
    if (type(data['coverage']) is not list or len(data['coverage']) != len(coverage)
            or any(type(name) is not str for name in data['coverage']) or set(data['coverage']) != coverage):
        raise ValueError('Exact complete native coverage required')
    runs = data['identity_observations']
    if (data['identity_observation_encoding'] != 'rle-v1' or type(runs) is not list or len(runs) != 1
            or type(data['identity_observation_count']) is not int or not 0 < data['identity_observation_count'] <= 2**53-1):
        raise ValueError('Complete lossless native runtime observations required')
    count = 0
    for run in runs:
        if (type(run) is not dict or set(run) != {'count', 'identity'}
                or type(run['count']) is not int or not 0 < run['count'] <= 2**53-1
                or _identity(run['identity']) != expected):
            raise ValueError('Native observation runtime identity differs')
        count += run['count']
    if count != data['identity_observation_count']:
        raise ValueError('Native identity observation count differs')
    passes = data['passes']
    if type(passes) is not list or len(passes) != 2 or _json(passes[0]) != _json(passes[1]):
        raise ValueError('Two complete stable native passes required')
    for item in passes:
        if (type(item) is not dict or set(item) != {'documents', 'objects'} or type(item['documents']) is not dict
                or set(item['documents']) != coverage or any(type(s) is not str or not s or _units(s) > 65536 for s in item['documents'].values())):
            raise ValueError('Complete declared native model documents required')
    if sum(_units(s) for item in passes for s in item['documents'].values()) > 524288:
        raise ValueError('Native model documents exceed original aggregate bound')
    records, unavailable, props = _objects(passes[0]['objects'], coverage)
    if _json(data['terminal_objects']) != _json(passes[1]['objects']):
        raise ValueError('Complete terminal native object reread differs')
    if (type(data['unavailable_default_observations']) is not int
            or data['unavailable_default_observations'] != 3 * len(unavailable)
            or type(data['default_metadata_complete']) is not bool
            or data['default_metadata_complete'] is not (not unavailable) or 3 * props > 20000):
        raise ValueError('Complete native default/property observations differ')
    references = data['reference_observations']
    if type(references) is not list or len(references) > 40000 or records and not references:
        raise ValueError('Complete bounded native reference observations required')
    wanted = Counter()
    targets = {}
    for identifier, row in records.items():
        for phase, amount in (('census_lookup', 2), ('between_passes', 1), ('final_pass', 1), ('final_lookup', 1)):
            wanted[phase, identifier] += amount
        if row['isValid']:
            for phase in ('property_map_host', 'property_map_host_after', 'relationship_map_host'):
                wanted[phase, identifier] += 3
            if row['properties']:
                wanted['property_descriptor_host', identifier] += 3 * len(row['properties'])
            for relation in row['relationships'].values():
                for target in relation['destinations']:
                    prior = targets.setdefault(target['id'], target)
                    if prior != target:
                        raise ValueError('Native destination declarations disagree')
                    wanted['destination_lookup', target['id']] += 6
    seen = Counter()
    for ref in references:
        if (type(ref) is not dict or set(ref) != {'phase', 'id', 'left', 'right', 'native_identity_matches', 'reference_equal'}
                or ref['phase'] not in _PHASES or _object(ref['left']) != _object(ref['right'])
                or ref['id'] != ref['left']['id'] or ref['native_identity_matches'] is not True
                or type(ref['reference_equal']) is not bool):
            raise ValueError('Native reference identity evidence differs')
        expected_target = targets.get(ref['id']) if ref['phase'] == 'destination_lookup' else records.get(ref['id'])
        if expected_target is None or ref['left'] != {key: expected_target[key] for key in ('id', 'entity', 'isValid')}:
            raise ValueError('Native reference is outside its observed census/relationships')
        seen[ref['phase'], ref['id']] += 1
    if seen != wanted:
        raise ValueError('Native reference observation phases are incomplete or duplicated')
    texts = [value for row in records.values() for prop in row['properties'].values()
             for key, value in prop.items() if key != 'default_value_type' and type(value) is str]
    if any(_units(value) > 65536 for value in texts) or 3 * sum(map(_units, texts)) > 524288:
        raise ValueError('Native property text exceeds original complete bound')
    encoded = _json(data).encode('ascii')
    return dict(schema=1, native_observation_data_verified=True, observations=data,
        observation_data_sha256=hashlib.sha256(encoded).hexdigest(), object_count=len(records),
        unavailable_defaults=[dict(id=identifier, property=name) for identifier, name in unavailable],
        write_hash=None, causal_creation_verified=False, authorization_verified=False,
        rollback_authorized=False, native_qualified=False, public_execution_qualified=False,
        release_authorized=False, project_file_state_verified=False, metadata_verified=False,
        source_code_verified=False, original_factory_return_verified=False)


def review_native_event_support_birth_data(before, after, *, returned_identity, expected_identity):
    """Review the covered six-object native DATA delta, never claim its cause.

    A supplied return GUID/triple is not proof it came from any SDK factory.
    Actual factory provenance, intent/receipt, scope, Metadata and live state
    must be established separately before any creator can consume this DATA.
    """
    return _review_native_birth(before,after,returned_identity=returned_identity,expected_identity=expected_identity,full=False)


def review_native_event_creation_closure_data(before,after,*,returned_identity,expected_identity):
    """Fixed twelve-role candidate DATA, not a claim of native factory defaults.

    One MarkerTrack and the six additional roles are the explicit candidate
    shape, not an inference that every Studio build creates exactly twelve.
    Unknown/external coupling still requires independent physical scope proof.
    """
    return _review_native_birth(before,after,returned_identity=returned_identity,expected_identity=expected_identity,full=True)


def review_native_event_creation_data(before,after,*,returned_identity,expected_identity,roles):
    """Fixed candidate plus exact external DATA deltas; not SDK causality."""
    from batchweaponiser.fmod.fmod_native_birth_contract import validate_native_birth_contract, native_event_preflight_digest
    contract=validate_native_birth_contract(roles.get('native_birth'),roles)
    if (contract['profile'] not in ('native_creation','native_playlist') or contract['runtime_identity']!=expected_identity
            or native_event_preflight_digest(before,expected_identity=expected_identity,profile=contract['profile'])!=contract['before_sha256']):
        raise ValueError('Exact full native creation preflight/runtime contract required')
    return _review_native_birth(before,after,returned_identity=returned_identity,
        expected_identity=expected_identity,full=True,creation=(contract,roles))


def _review_native_birth(before,after,*,returned_identity,expected_identity,full,creation=None):
    profile=creation[0]['profile'] if creation is not None else 'native_event' if full else 'event'
    original = validate_native_support_observation(before, expected_identity=expected_identity,profile=profile)
    current = validate_native_support_observation(after, expected_identity=expected_identity,profile=profile)
    returned = _object(_copy(returned_identity))
    if returned['entity'] != 'Event' or returned['isValid'] is not True:
        raise ValueError('Supplied native return observation must describe a live Event')
    first = original['observations']['passes'][0]
    last = current['observations']['passes'][0]
    if first['documents'] != last['documents']:
        raise ValueError('Native model documents changed across observed birth')
    old = {row['id']: row for row in first['objects']}
    new = {row['id']: row for row in last['objects']}
    identifier = returned['id']
    if identifier in old:
        raise ValueError('Supplied native return already existed before observed birth')
    if creation is None:
        for key, row in old.items():
            if key not in new or _json(row) != _json(new[key]):
                raise ValueError('Existing native covered object changed or disappeared')
    root = new.get(identifier)
    if root is None or returned != {key: root[key] for key in ('id', 'entity', 'isValid')}:
        raise ValueError('Supplied native return differs from the observed new Event')

    def one(source, field, entity):
        relation = source['relationships'].get(field)
        if not relation or relation['cardinality'] != 'ToOne' or len(relation['destinations']) != 1:
            raise ValueError('Required native support ToOne missing: '+field)
        target = relation['destinations'][0]
        row = new.get(target['id'])
        if (row is None or row['entity'] != entity or row['isValid'] is not True
                or target != {key: row[key] for key in ('id', 'entity', 'isValid')}):
            raise ValueError('Native support destination disagrees with census: '+field)
        return row

    timeline = one(root, 'timeline', 'Timeline')
    track = one(root, 'masterTrack', 'MasterTrack')
    mixer = one(root, 'mixer', 'EventMixer')
    input_node = one(root, 'mixerInput', 'MixerInput')
    master = one(track, 'mixerGroup', 'EventMixerMaster')
    if one(mixer, 'masterBus', 'EventMixerMaster')['id'] != master['id']:
        raise ValueError('Native EventMixer and MasterTrack master buses differ')
    for row in (timeline, track, mixer, input_node):
        if one(row, 'event', 'Event')['id'] != identifier:
            raise ValueError('Native support object belongs to another Event')
    if (one(master, 'groupTrack', 'MasterTrack')['id'] != track['id']
            or one(master, 'mixer', 'EventMixer')['id'] != mixer['id']):
        raise ValueError('Native master bus reciprocal ownership differs')
    selected = [root, timeline, track, mixer, master, input_node]
    if full:
        auto=one(root,'automatableProperties','EventAutomatableProperties')
        marker_relation=root['relationships'].get('markerTracks')
        if (not marker_relation or marker_relation['cardinality']!='ToMany'
                or len(marker_relation['destinations'])!=1):
            raise ValueError('Exact candidate single MarkerTrack role required; no guessed factory default')
        marker_target=marker_relation['destinations'][0]
        marker=new.get(marker_target['id'])
        if (not marker or marker['entity']!='MarkerTrack' or marker['isValid'] is not True
                or marker_target!={key:marker[key] for key in ('id','entity','isValid')}):
            raise ValueError('Native MarkerTrack role differs from complete census')
        master_chain=one(master,'effectChain','MixerBusEffectChain')
        master_panner=one(master,'panner','MixerBusPanner')
        input_chain=one(input_node,'effectChain','MixerBusEffectChain')
        input_panner=one(input_node,'panner','MixerBusPanner')
        # Forward reachability is not reciprocal ownership. In particular,
        # swapping two freshly created Bus supports stays inside the covered
        # GUID set, so an external-link check alone cannot detect it.
        for child,field,parent in ((auto,'event',root),(marker,'event',root),
                (master_chain,'bus',master),(master_panner,'bus',master),
                (input_chain,'bus',input_node),(input_panner,'bus',input_node)):
            if one(child,field,parent['entity'])['id']!=parent['id']:
                raise ValueError('Native support reciprocal owner differs: '+field)
        selected.extend([auto,marker,master_chain,master_panner,input_chain,input_panner])
    ids = [row['id'] for row in selected]
    if len(set(ids)) != (12 if full else 6) or set(new)-set(old) != set(ids):
        raise ValueError('Native covered birth includes extra/missing/reused support identities')
    appends=[]
    if creation is not None:
        contract,roles=creation
        for key in ('parent','output'):
            endpoint=contract[key];row=old.get(endpoint['id'])
            if not row or row['entity']!=endpoint['entity'] or row['isValid'] is not True:
                raise ValueError('Exact live pre-existing native endpoint required')
        if (one(root,'folder',contract['parent']['entity'])['id']!=contract['parent']['id']
                or one(input_node,'output',contract['output']['entity'])['id']!=contract['output']['id']):
            raise ValueError('Native created forward links differ from reviewed endpoints')
        operation=next(op for op in roles['creation_plan']['operations'] if 'op:'+op['id']==roles['event_ref'])
        name=root['properties'].get('name')
        if not name or name['value']!=operation['data']['name']:
            raise ValueError('Native Event name differs from exact creation plan')
        targets={contract['parent']['id']:('items',root),contract['output']['id']:('input',input_node)}
        for key,row in old.items():
            observed_row=new.get(key)
            if observed_row is None:raise ValueError('Existing native object disappeared')
            if _json(row)==_json(observed_row):continue
            if key not in targets:raise ValueError('Native creation changed another existing object')
            field,child=targets[key];left=row['relationships'].get(field);right=observed_row['relationships'].get(field)
            if (not left or not right or left['cardinality']!='ToMany'
                    or child['id'] in [target['id'] for target in left['destinations']]):
                raise ValueError('Native external append needs an exact existing ToMany slot')
            expected=_copy(row)
            link={k:child[k] for k in ('id','entity','isValid')}
            for representation in ('destinations','direct'):
                expected['relationships'][field][representation].append(_copy(link))
                if not left['ordered']:expected['relationships'][field][representation].sort(key=lambda row:row['id'])
            if _json(expected)!=_json(observed_row):raise ValueError('Native external append changed other fields/order/metadata')
            appends.append(dict(id=key,field=field,child_id=child['id']))
    report=dict(schema=1, kind='native-event-creation-closure-data-v1' if full else 'native-covered-event-birth-data-v1', covered_birth_delta_verified=True,
        created_records=[{key: row[key] for key in ('id', 'entity')} for row in selected],
        before_observation_data_sha256=original['observation_data_sha256'],
        after_observation_data_sha256=current['observation_data_sha256'], returned_identity=returned,
        write_hash=None, original_factory_return_verified=False, causal_creation_verified=False,
        authorization_verified=False, metadata_verified=False, project_file_state_verified=False,
        whole_project_census_verified=False, rollback_authorized=False, native_qualified=False,
        public_execution_qualified=False, release_authorized=False)
    if full:
        prior_refs={}
        for row in old.values():
            prior_refs[row['id']]={key:row[key] for key in ('id','entity','isValid')}
            for relation in row['relationships'].values():
                for target in relation['destinations']:prior_refs[target['id']]=target
        external=[]
        for row in selected:
            for field,relation in sorted(row['relationships'].items()):
                for target in relation['destinations']:
                    if target['id'] not in ids:
                        external.append(dict(source_id=row['id'],field=field,target=_copy(target),
                            observed_before=prior_refs.get(target['id'])==target))
        report.update(external_links=external,external_links_authorized=False,
            candidate_role_shape_verified=True,native_factory_shape_verified=False,
            problems=[dict(kind='external_reference_requires_independent_scope',**link) for link in external])
        if creation is not None:
            contract,_=creation
            permitted={(root['id'],'folder',contract['parent']['id']),
                (input_node['id'],'output',contract['output']['id'])}
            if {(link['source_id'],link['field'],link['target']['id']) for link in external}!=permitted:
                raise ValueError('Unreviewed or missing native creation external link')
            report.update(kind='native-event-created-data-v1',external_append_data_verified=True,
                observed_external_appends=appends,problems=[])
    return report
