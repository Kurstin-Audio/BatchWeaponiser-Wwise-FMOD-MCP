"""Independent authority and exact forward/recovery contract for EventSound.

This compiler is a prerequisite, not a dispatch path. It never calls a setter,
mints a token, or infers authority from a plan/preview. Observed graph equality
is not proof of unknown Studio/Unity consumers or real setter qualification.
"""
from copy import deepcopy
import json
from types import SimpleNamespace

from batchweaponiser.fmod.fmod_audio_consumers import _guid, normalize_audio_consumers
from batchweaponiser.fmod.fmod_event_reference_preview import preview_event_reference_change
from batchweaponiser.fmod.fmod_scalars import graph_core, require_complete_graph
from batchweaponiser.fmod.fmod_source_sync import _hash
from batchweaponiser.fmod.fmod_eventsound_event_targets import eventsound_event_target_entity

MAX_ROWS = 20000
MAX_CONTRACT_BYTES = 4 * 1024 * 1024


def _bounded(value):
    if len(json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')) > MAX_CONTRACT_BYTES:
        raise ValueError("Event reference contract evidence exceeds its byte budget; truncation is forbidden")


def _ids(value):
    if type(value) is not list or len(value) > MAX_ROWS:
        raise ValueError("Event reference authority requires bounded explicit GUID arrays")
    identifiers = [_guid(item) for item in value]
    if len(set(identifiers)) != len(identifiers):
        raise ValueError("Event reference authority contains duplicate GUIDs")
    return sorted(identifiers)


def normalize_event_reference_authorization(scope):
    keys = {"schema", "project_path", "workspace_id", "source", "owner_event", "existing_objects",
            "event_refs", "affected_event_ids", "affected_bank_ids", "deletions"}
    if type(scope) is not dict or set(scope) != keys or type(scope['schema']) is not int or scope['schema'] != 1:
        raise ValueError("Event reference authority needs the exact schema-1 fields")
    if type(scope['project_path']) is not str or not scope['project_path'] or '\0' in scope['project_path']:
        raise ValueError("Event reference authority requires the exact project path")
    result = {k: scope[k] for k in ("schema", "project_path")}
    for key in ("workspace_id", "source", "owner_event"):
        result[key] = _guid(scope[key])
    for key in ("event_refs", "affected_event_ids", "affected_bank_ids", "deletions"):
        result[key] = _ids(scope[key])
    if result['deletions']:
        raise ValueError("Event reference authority cannot permit deletions")
    rows = scope['existing_objects']
    if type(rows) is not list or len(rows) > MAX_ROWS:
        raise ValueError("Event reference authority requires bounded existing_objects")
    fields = {}
    for row in rows:
        if type(row) is not dict or set(row) != {'ref', 'allowed_fields'}:
            raise ValueError("Event reference field authority needs ref and allowed_fields only")
        ref = _guid(row['ref']); supplied = row['allowed_fields']
        if (ref in fields or type(supplied) is not list or len(supplied) > 2
                or any(type(f) is not str or f not in {'event', 'references'} for f in supplied)
                or len(set(supplied)) != len(supplied)):
            raise ValueError("Event reference field authority is duplicate or unsupported")
        fields[ref] = sorted(supplied)
    result['existing_objects'] = [{'ref': ref, 'allowed_fields': fields[ref]} for ref in sorted(fields)]
    return result


def _snapshot(observation, identity, roots):
    if type(observation) is not dict or set(observation) != {'graphs', 'census'}:
        raise ValueError("Event reference observation requires complete graphs and census")
    if type(observation['graphs']) is not dict or set(observation['graphs']) != set(roots):
        raise ValueError("Event reference observation roots differ from the exact contract")
    graphs = {}
    for identifier, graph in observation['graphs'].items():
        core = require_complete_graph(graph)
        if core['event'].get('id') != identifier:
            raise ValueError("Event reference observation root changed")
        graphs[identifier] = deepcopy(core)
    evidence = observation['census']
    if (type(evidence) is not dict or evidence.get('schema') != 2 or evidence.get('truncated') is not False
            or evidence.get('problems') or any(evidence.get(k) is not True for k in
                ('single_sound_consumers_complete', 'event_dependencies_complete', 'bank_membership_complete'))):
        raise ValueError("Event reference observation census is incomplete")
    census = normalize_audio_consumers(evidence, reader_sha256=evidence.get('reader_sha256'), assets_root=evidence.get('assets_root'))
    if (not census.get('consumer_sha256') or census['consumer_sha256'] != evidence.get('consumer_sha256')
            or any(census.get(k) != identity[k] for k in ('project_path', 'workspace_id'))):
        raise ValueError("Event reference observation census hash or project identity changed")
    return {'graphs': graphs, 'census': census}


def _frozen_preview(snapshot, identity, resolved, request):
    graphs = {key: {**deepcopy(core), 'found': True, 'complete': True, 'truncated': False,
                    'problems': [], 'graph_sha256': _hash(core)} for key, core in snapshot['graphs'].items()}
    refs = {'owner': request['event'], 'instrument': request['change']['ref'],
            'previous': request['change']['expected_current'], 'destination': request['change']['value']}
    objects = {}
    for key, row in resolved.items():
        for ref in (row['id'], row['path'], refs[key]):
            if ref in objects and objects[ref] != row:
                raise ValueError("Event reference preview has ambiguous resolved identities")
            objects[ref] = row
    frozen = SimpleNamespace(
        check_connection=lambda: SimpleNamespace(connected=True, target='fmod', project_path=identity['project_path'],
            tool_version=identity['tool_version'], details={k: identity[k] for k in ('workspace_id', 'application_path', 'build_number')}),
        resolve=lambda ref: deepcopy(objects.get(ref)),
        inspect_event_graph=lambda ref, **kwargs: deepcopy(graphs[ref]),
        inspect_audio_consumers=lambda **kwargs: deepcopy(snapshot['census']))
    return preview_event_reference_change(frozen, request['event'], request['change'], max_nodes=request['max_nodes'])


def _verified_preview(report):
    if (type(report) is not dict or report.get('complete') is not True or report.get('change_valid') is not True
            or report.get('problems') or not report.get('preview_sha256')):
        raise ValueError("Event reference contract requires a valid complete internal preview")
    identity, resolved, request = report['project_identity'], report['resolved'], report['request']
    roots = {resolved[k]['id'] for k in ('owner', 'previous', 'destination')}
    observations = report['observations']
    if type(observations) is not list or len(observations) != 2:
        raise ValueError("Event reference contract requires two full observations")
    first, second = [_snapshot(o, identity, roots) for o in observations]
    if _hash(first) != _hash(second):
        raise ValueError("Event reference contract observations differ")
    # Recompute semantics, including ownership, impact and cycles; a matching
    # caller-supplied hash/true flag alone does not qualify a contract.
    checked = _frozen_preview(first, identity, resolved, request)
    keys = ('preview_sha256', 'complete', 'change_valid', 'no_op', 'ownership', 'field_changes', 'inverse_changes',
            'affected_event_ids', 'affected_bank_ids', 'destination_dependency_ids', 'deletions', 'resolved', 'cycle')
    if not checked['complete'] or any(_hash(checked.get(k)) != _hash(report.get(k)) for k in keys):
        raise ValueError("Event reference preview semantics or bindings cannot be reproduced")
    return first


def _authorize(report, scope):
    identity, resolved = report['project_identity'], report['resolved']
    if any(scope[k] != identity[k] for k in ('project_path', 'workspace_id')):
        raise ValueError("Event reference authority is for a different project")
    if scope['source'] != resolved['instrument']['id'] or scope['owner_event'] != resolved['owner']['id']:
        raise ValueError("Event reference authority source/owner differs from the preview")
    fields = {r['ref']: set(r['allowed_fields']) for r in scope['existing_objects']}
    if 'event' not in fields.get(scope['source'], set()):
        raise ValueError("EventSound.event lacks independent field permission")
    for key in ('previous', 'destination'):
        identifier = resolved[key]['id']
        if identifier not in scope['event_refs']:
            raise ValueError("Event reference target use lacks independent permission")
    for change in report['inverse_changes']:
        if 'references' not in fields.get(change['id'], set()):
            raise ValueError("Inverse Event.references change lacks independent permission")
    for key in ('affected_event_ids', 'affected_bank_ids'):
        if not set(report[key]) <= set(scope[key]):
            raise ValueError("Event reference known impact exceeds independent " + key)


def _project_after(before, report):
    after = deepcopy(before)
    if report['no_op']:
        return after
    source, owner, previous, destination = [report['resolved'][k]['id'] for k in ('instrument', 'owner', 'previous', 'destination')]
    graph = after['graphs'][owner]
    edges = [e for e in graph['edges'] if e['source'] == source and e['relationship'] == 'event']
    if len(edges) != 1 or edges[0]['target'] != previous:
        raise ValueError("Event reference source edge no longer matches the contract")
    edges[0]['target'] = destination
    nodes = {n['id']: n for n in graph['nodes']}
    target_node = next(n for n in before['graphs'][destination]['nodes'] if n['id'] == destination)
    eventsound_event_target_entity(target_node.get("entity"), target_node.get("path"), destination)
    if destination in nodes and nodes[destination] != target_node:
        raise ValueError("Event reference target leaf differs from its independently read Event or Snapshot")
    if destination not in nodes:
        graph['nodes'].append(deepcopy(target_node))
    if previous != owner:
        if any(e['source'] == previous for e in graph['edges']):
            raise ValueError("Referenced Event is traversed as contents; exact leaf delta is not qualified")
        if not any(e['target'] == previous for e in graph['edges']):
            graph['nodes'] = [n for n in graph['nodes'] if n['id'] != previous]
    after['graphs'][owner] = graph_core(graph)
    census = after['census']
    instrument = next(i for i in census['event_instruments'] if i['id'] == source)
    relation = instrument['relationships']['event']
    previous_entity = report['resolved']['previous']['entity']
    destination_entity = report['resolved']['destination']['entity']
    eventsound_event_target_entity(previous_entity, report['resolved']['previous'].get('path'), previous)
    eventsound_event_target_entity(destination_entity, report['resolved']['destination'].get('path'), destination)
    if relation['destinations'] != [{'id': previous, 'entity': previous_entity}]:
        raise ValueError("EventSound.event census destination differs from contract")
    relation['destinations'] = [{'id': destination, 'entity': destination_entity}]
    instrument['event_references'] = [{'relationship': 'event', 'target_id': destination}]
    events = {e['id']: e for e in census['events']}
    if events[previous]['reference_ids'].count(source) != 1 or source in events[destination]['reference_ids']:
        raise ValueError("Inverse Event reference membership differs from contract")
    events[previous]['reference_ids'].remove(source)
    events[destination]['reference_ids'].append(source)
    after['census'] = normalize_audio_consumers(census, reader_sha256=census['reader_sha256'], assets_root=census['assets_root'])
    if not after['census'].get('consumer_sha256') or after['census']['problems']:
        raise ValueError("Projected Event reference census is inconsistent")
    return after


def prepare_event_reference_contract(report, authorization_scope):
    """Pure compiler over a freshly generated internal preview, never a token."""
    _bounded(report)
    _bounded(authorization_scope)
    before = _verified_preview(report)
    scope = normalize_event_reference_authorization(authorization_scope)
    _authorize(report, scope)
    expected_after = _project_after(before, report)
    contract = {'schema': 1, 'project_identity': deepcopy(report['project_identity']),
        'request': deepcopy(report['request']), 'resolved': deepcopy(report['resolved']),
        'preview_sha256': report['preview_sha256'], 'authorization_scope': scope,
        'authorization_sha256': _hash(scope), 'before': before, 'expected_after': expected_after,
        'before_sha256': _hash(before), 'expected_after_sha256': _hash(expected_after),
        'field_changes': deepcopy(report['field_changes']), 'inverse_changes': deepcopy(report['inverse_changes']),
        'no_op': report['no_op'], 'dispatch_supported': False}
    contract['contract_sha256'] = _hash(contract)
    _bounded(contract)
    return contract


def _checked_contract(contract):
    _bounded(contract)
    core = deepcopy(contract)
    digest = core.pop('contract_sha256', None)
    if (not digest or digest != _hash(core) or type(core.get('schema')) is not int or core.get('schema') != 1
            or _hash(core['authorization_scope']) != core['authorization_sha256']
            or _hash(core['before']) != core['before_sha256']
            or _hash(core['expected_after']) != core['expected_after_sha256']):
        raise ValueError("Event reference contract content changed")
    report = _frozen_preview(core['before'], core['project_identity'], core['resolved'], core['request'])
    rebuilt = prepare_event_reference_contract(report, core['authorization_scope'])
    if rebuilt != contract:
        raise ValueError("Event reference contract projection or permissions cannot be reproduced")
    return core


def verify_event_reference_transition(contract, observation, *, restoring=False):
    """Require every observed graph/census item, not only the chosen field."""
    if type(restoring) is not bool:
        raise ValueError("restoring must be a boolean")
    core = _checked_contract(contract)
    actual = _snapshot(observation, core['project_identity'], core['before']['graphs'])
    expected = core['before'] if restoring else core['expected_after']
    if _hash(actual) != _hash(expected):
        raise ValueError("Event reference transition changed unreviewed graph/census content")
    return {'verified': True, 'restoring': restoring, 'state_sha256': _hash(actual)}


def assess_event_reference_recovery(contract, observation):
    """Pure classification only. A third state never authorizes an inverse write."""
    core = _checked_contract(contract)
    try:
        actual = _snapshot(observation, core['project_identity'], core['before']['graphs'])
        digest = _hash(actual)
    except Exception as exc:
        return {'state': 'unknown', 'inverse_eligible': False, 'state_uncertain': True, 'reason': str(exc)}
    if digest == core['before_sha256']:
        return {'state': 'before', 'inverse_eligible': False, 'state_uncertain': False}
    if digest == core['expected_after_sha256']:
        return {'state': 'expected_after', 'inverse_eligible': True, 'state_uncertain': False,
                'dispatch_supported': False}
    return {'state': 'conflict', 'inverse_eligible': False, 'state_uncertain': True,
            'reason': 'Current graph/census is neither the exact before nor expected-after state'}
