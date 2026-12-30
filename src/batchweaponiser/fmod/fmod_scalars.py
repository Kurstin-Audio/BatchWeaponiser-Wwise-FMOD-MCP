"""Explicit scalar catalog and whole observed Event-graph CAS/delta checks.

This does not infer ownership of external consumers or authorize migration. An
unset/null value is deliberately not a restorable scalar in this scoped mode.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
from typing import Any


SCALAR_RULES = {
    "note": ("Event", "string"),
    "maxVoices": ("Event", "one"),
    "start": ("SingleSound", "time"),
    "length": ("SingleSound", "duration"),
    "isCutoff": ("SingleSound", "boolean"),
    "looping": ("SingleSound", "boolean"),
    # Authoring base values: dB and semitones, not Engine linear multipliers.
    "volume": ("SingleSound", "number"),
    "pitch": ("SingleSound", "number"),
    "triggerProbabilityEnabled": ("SingleSound", "boolean"),
    "triggerProbability": ("SingleSound", "percent"),
    "attackTime": ("ADSRModulator", "time"),
    "releaseTime": ("ADSRModulator", "time"),
    "holdTime": ("ADSRModulator", "time"),
    "decayTime": ("ADSRModulator", "time"),
    "initialValue": ("ADSRModulator", "number"),
    "peakValue": ("ADSRModulator", "number"),
    "sustainValue": ("ADSRModulator", "number"),
    "finalValue": ("ADSRModulator", "number"),
}

# Keep each rule's primary entity stable for existing catalog consumers. Only
# these sheet fields extend to a sheet-level MultiSound, never all Sounds.
SHEET_SCALARS = frozenset({"volume", "pitch", "triggerProbabilityEnabled", "triggerProbability", "looping"})
SCALAR_ENTITIES = {prop: frozenset({rule[0]}) for prop, rule in SCALAR_RULES.items()}
SCALAR_ENTITIES.update({prop: frozenset({"SingleSound", "MultiSound"}) for prop in SHEET_SCALARS})
# Event Instrument volume/pitch, Cut, loop toggle and chance are individually
# qualified sheet fields. This does not inherit playlist-child or nested
# placement, modes, voice/instance caps, or ownership of the referenced Event,
# and is not effective playback proof.
EVENT_SOUND_BASE_SCALARS = frozenset({'volume', 'pitch'})
EVENT_SOUND_INSTRUMENT_TOGGLES = frozenset({
    'looping', 'triggerProbabilityEnabled', 'triggerProbability',
})
SCALAR_ENTITIES.update({prop: SCALAR_ENTITIES[prop] | {'EventSound'} for prop in EVENT_SOUND_BASE_SCALARS})
SCALAR_ENTITIES.update({prop: SCALAR_ENTITIES[prop] | {'EventSound'} for prop in EVENT_SOUND_INSTRUMENT_TOGGLES})
SCALAR_ENTITIES['isCutoff'] = frozenset({'SingleSound', 'EventSound', 'MultiSound'})
OWNERSHIP_RELATIONSHIPS = frozenset({'timeline', 'parameters', 'groupTracks', 'masterTrack', 'modules',
    'modulators', 'automators', 'automationCurves', 'automationPoints', 'actionSheets',
    'parameterConditions', 'conditions', 'sounds', 'markerTracks', 'markers'})
ADSR_LEVEL_FIELDS = frozenset({'initialValue', 'peakValue', 'sustainValue', 'finalValue'})
# Explicit supported authoring policy, not discovery of native SDK extrema.
# Both originals and requested values must be restorable within this policy.
ADSR_VALUE_BOUNDS = {prop: (-80, 10) if prop in ADSR_LEVEL_FIELDS else (0, 60000)
                     for prop, (entity, _) in SCALAR_RULES.items() if entity == 'ADSRModulator'}
ADSR_ENVELOPE_FIELDS = {
    'attack_ms': 'attackTime', 'release_ms': 'releaseTime',
    'hold_ms': 'holdTime', 'decay_ms': 'decayTime',
    'initial_db': 'initialValue', 'peak_db': 'peakValue',
    'sustain_db': 'sustainValue', 'final_db': 'finalValue',
}


def is_scoped_scalar(data: dict[str, Any]) -> bool:
    # Presence, not truthiness: a partial/empty guard must never downgrade.
    return "event" in data or "expected_event_graph_sha256" in data


def scalar_equal(left: Any, right: Any) -> bool:
    if type(left) in (int, float) and type(right) in (int, float):
        return left == right  # JavaScript has one numeric scalar type, not bool.
    return type(left) is type(right) and left == right


def validate_scalar_value(prop: str, value: Any, *, previous: bool = False) -> None:
    rule = SCALAR_RULES.get(prop)
    if rule is None:
        raise ValueError("scoped scalar field is not in the entity-specific catalog")
    kind = rule[1]
    if kind == "string":
        valid = type(value) is str
    elif kind == "boolean":
        valid = type(value) is bool
    else:
        try:
            valid = type(value) in (int, float) and math.isfinite(value)
        except OverflowError:
            valid = False
        if valid and kind == "time":
            valid = value >= 0
        if valid and kind == "duration":
            valid = value > 0
        if valid and kind == "percent":
            valid = 0 <= value <= 100
        if valid and kind == "one":
            valid = value == int(value) and (value >= 0 if previous else value == 1)
        if valid and prop in ADSR_VALUE_BOUNDS:
            low, high = ADSR_VALUE_BOUNDS[prop]
            if not low <= value <= high:
                raise ValueError(f'scoped scalar {prop} is outside supported AHDSR bounds [{low}, {high}]')
    if not valid:
        raise ValueError("scoped scalar " + prop + " requires " + kind + "; null/unset values are refused")


def graph_core(graph: dict[str, Any]) -> dict[str, Any]:
    return {"event": graph["event"], "graph_version": 2,
            "nodes": sorted(graph["nodes"], key=lambda row: (row["entity"], row["path"], row["id"])),
            "edges": sorted(graph["edges"], key=lambda row: (row["source"], row["relationship"], row["target"]))}


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)


def playlist_sound_order(core: dict[str, Any], target_id: str) -> list[str]:
    """Keep observed direct array order; sorted edges cannot reconstruct it."""
    rows=[n for n in core['nodes'] if n['id']==target_id]
    if len(rows)!=1 or rows[0]['entity']!='MultiSound':
        raise ValueError('Playlist order requires one exact MultiSound')
    order=rows[0].get('playlist_sound_ids')
    children=[e['target'] for e in core['edges'] if (e['source'],e['relationship'])==(target_id,'sounds')]
    if (type(order) is not list or any(type(id) is not str or not id for id in order)
            or len(order)!=len(set(order)) or len(children)!=len(set(children))
            or sorted(order)!=sorted(children)):
        raise ValueError('MultiSound ordered membership is missing, unreadable or contradicts its graph')
    return list(order)


def require_complete_graph(graph: dict[str, Any]) -> dict[str, Any]:
    if (graph.get("found") is not True or graph.get("complete") is not True
            or graph.get("truncated") or graph.get("problems") or graph.get("graph_version") != 2):
        raise ValueError("scoped scalar needs a complete problem-free Event graph")
    try:
        core = graph_core(graph)
        digest = hashlib.sha256(_json(core).encode("utf-8")).hexdigest()
        ids = [node["id"] for node in core["nodes"]]
        if len(ids) != len(set(ids)) or not all(isinstance(id, str) and id for id in ids):
            raise ValueError("Event graph has missing or duplicate node identities")
        if any(edge["source"] not in ids or edge["target"] not in ids for edge in core["edges"]):
            raise ValueError("Event graph contains dangling edges")
        for node in core['nodes']:
            if node['entity']=='MultiSound':playlist_sound_order(core,node['id'])
        if digest != graph.get("graph_sha256"):
            raise ValueError("Event graph hash does not match its full content")
    except (KeyError, TypeError) as exc:
        raise ValueError("malformed Event graph") from exc
    return core


def _target_node(core: dict[str, Any], target_id: str, prop: str, *, allow_nested_edit: bool = False) -> dict[str, Any]:
    rule = SCALAR_RULES.get(prop)
    rows = [node for node in core["nodes"] if node["id"] == target_id]
    if not rule or len(rows) != 1 or rows[0]["entity"] not in SCALAR_ENTITIES[prop]:
        raise ValueError("scoped scalar target is absent or has an unsupported entity")
    if rule[0] == "Event" and core["event"].get("id") != target_id:
        raise ValueError("scalar target is not the exact owner Event")
    # Referenced leaves (e.g. objectBeingModulated) are NOT owned descendants.
    owned = {core["event"]["id"]}
    ownership = OWNERSHIP_RELATIONSHIPS
    while True:
        more = {edge["target"] for edge in core["edges"]
                if edge["source"] in owned and edge["relationship"] in ownership}
        if more <= owned:
            break
        owned.update(more)
    if target_id not in owned:
        raise ValueError("scoped scalar target is not an owned Event descendant")
    event_cut = rows[0]['entity'] == 'EventSound' and prop == 'isCutoff'
    multi_cut = rows[0]['entity'] == 'MultiSound' and prop == 'isCutoff'
    if prop in {"start", "length"}:
        _require_sheet_instrument_placement(core, target_id)
        nodes = {row["id"]:row for row in core["nodes"]}
        outgoing = [edge for edge in core["edges"] if edge["source"] == target_id]
        sheet = next(edge["target"] for edge in outgoing if edge["relationship"] == "parameter")
        audio = [nodes[e["target"]] for e in outgoing if e["relationship"] == "audioFile"]
        if (nodes[sheet]["entity"] != "Timeline" or len(audio) != 1 or audio[0]["entity"] != "AudioFile"
                or any(e["relationship"] in {"fadeInCurve", "fadeOutCurve"} for e in outgoing)):
            raise ValueError("Timing requires a direct Timeline SingleSound with one AudioFile and no fades")
        for key in ("start", "length"):
            validate_scalar_value(key, rows[0]["properties"].get(key), previous=True)
    if prop in SHEET_SCALARS or event_cut or multi_cut:
        if ((prop in {'volume', 'pitch'} or event_cut) and rows[0]['entity'] in {'SingleSound', 'EventSound'}
                and any((edge['source'], edge['relationship']) == (target_id, 'owner') for edge in core['edges'])):
            # Edit/capture and the dedicated full-graph leaf envelope contract
            # can opt into a complete MultiSound-only chain. Other fields and
            # container construction keep their separate boundaries.
            from batchweaponiser.fmod.fmod_reference_ownership import _reference_ownership_core
            chain = _reference_ownership_core(core, target_id)
            nested = (allow_nested_edit and (prop in {'volume','pitch'} or event_cut) and len(chain)>=2
                and all(row['entity']=='MultiSound' for row in chain[1:])
                and all(row.get('relationship')=='sounds' for row in chain[:-1]))
            if (chain[0]['entity'] != rows[0]['entity'] or not nested and
                    (len(chain)!=2 or chain[0]['relationship']!='sounds' or chain[1]['entity']!='MultiSound')):
                raise ValueError('Playlist scalar requires exact reciprocal MultiSound ancestry; unsupported placement')
        else:
            _require_sheet_instrument_placement(core, target_id)
    if multi_cut:
        validate_multi_sound_members(core,target_id)
    if rows[0]['entity'] == 'EventSound':
        _event_sound_target(core, target_id)
    if rule[0] == "ADSRModulator":
        owners = [edge["source"] for edge in core["edges"]
                  if edge["target"] == target_id and edge["relationship"] == "modulators"]
        affected = [edge["target"] for edge in core["edges"]
                    if edge["source"] == target_id and edge["relationship"] == "objectBeingModulated"]
        if len(owners) != 1 or affected != owners or owners[0] not in owned:
            raise ValueError("ADSR must affect its single reciprocal owned Event descendant")
        _adsr_modulation_binding(core, target_id, prop)
    node = rows[0]
    props = node.get("properties")
    if not isinstance(props, dict) or prop not in props:
        raise ValueError("scoped scalar property is not exposed in the complete graph")
    validate_scalar_value(prop, props[prop], previous=True)
    if prop in node and not scalar_equal(node[prop], props[prop]):
        raise ValueError("scalar property and graph projection disagree")
    if prop == "maxVoices" and not scalar_equal(core["event"].get(prop), props[prop]):
        raise ValueError("scalar Event summary and property disagree")
    return node


def _adsr_modulation_binding(core: dict[str, Any], target_id: str, prop: str) -> dict[str, Any]:
    """Pin named modulation, ancestry and owned reference design, not permission.

    Numeric fields are intentionally not identity: independent scalar journals
    must still reverse their own ordered writes. Full graph postconditions cover
    unrelated values; reference/member changes must never receive old envelopes.
    """
    nodes = {node['id']: node for node in core['nodes']}
    node = nodes[target_id]
    owners = [e['source'] for e in core['edges'] if e['target'] == target_id and e['relationship'] == 'modulators']
    affected = [e['target'] for e in core['edges'] if e['source'] == target_id and e['relationship'] == 'objectBeingModulated']
    if len(owners) != 1 or affected != owners or node['entity'] != 'ADSRModulator':
        raise ValueError('ADSR modulation needs one reciprocal exact owner')
    props = node.get('properties', {})
    name = node.get('nameOfPropertyBeingModulated', props.get('nameOfPropertyBeingModulated'))
    if (type(name) is not str or not name or len(name) > 256
            or ('nameOfPropertyBeingModulated' in props and props['nameOfPropertyBeingModulated'] != name)):
        raise ValueError('ADSR modulation property is missing, unreadable or contradictory')
    if prop in ADSR_LEVEL_FIELDS and name != 'volume':
        raise ValueError('dB ADSR levels require an exact volume modulation; other units cannot be copied as dB')
    owner = nodes[owners[0]]; owner_props = owner.get('properties', {})
    owner_value = owner_props.get(name)
    try: numeric = type(owner_value) in (int, float) and math.isfinite(owner_value)
    except OverflowError: numeric = False
    if not numeric or (name in owner and not scalar_equal(owner[name], owner_value)):
        raise ValueError('ADSR named modulation requires an exposed finite numeric owner property')
    ancestors = {owners[0]}
    while True:
        more = {e['source'] for e in core['edges'] if e['target'] in ancestors
                and e['relationship'] in OWNERSHIP_RELATIONSHIPS}
        if more <= ancestors: break
        ancestors.update(more)
    if core['event']['id'] not in ancestors:
        raise ValueError('ADSR modulation owner has no exact Event ownership ancestry')
    def identity(id):
        return {key: nodes[id][key] for key in ('id', 'entity', 'path')}
    design_owned = {owners[0]}
    design_relationships = OWNERSHIP_RELATIONSHIPS | {'playPercentages', 'playPercentage', 'sound'}
    while True:
        more = {e['target'] for e in core['edges'] if e['source'] in design_owned
                and e['relationship'] in design_relationships}
        if more <= design_owned: break
        design_owned.update(more)
    reference_edges = [dict(e) for e in core['edges'] if e['source'] in design_owned]
    reference_nodes = design_owned | {e['target'] for e in reference_edges}
    return dict(event_id=core['event']['id'], modulator=identity(target_id), owner=identity(owners[0]),
        property=name, ancestry_nodes=sorted([identity(id) for id in ancestors], key=lambda row: row['id']),
        ancestry_edges=sorted([dict(e) for e in core['edges'] if e['source'] in ancestors and e['target'] in ancestors
            and e['relationship'] in OWNERSHIP_RELATIONSHIPS], key=lambda row: (row['source'], row['relationship'], row['target'])),
        owner_reference_nodes=sorted([identity(id) for id in reference_nodes], key=lambda row: row['id']),
        owner_reference_edges=sorted(reference_edges,key=lambda row: (row['source'],row['relationship'],row['target'])),
        playlist_orders=[dict(id=id,playlist_sound_ids=playlist_sound_order(core,id))
            for id in sorted(ancestors | design_owned) if nodes[id]['entity']=='MultiSound'])


def _require_sheet_instrument_placement(core: dict[str, Any], target_id: str) -> None:
    """Qualify sheet instruments, not playlist children or inferred containers."""
    nodes = {row["id"]: row for row in core["nodes"]}
    edges = core["edges"]
    def targets(source: str, field: str) -> list[str]:
        return [edge["target"] for edge in edges if edge["source"] == source and edge["relationship"] == field]
    tracks, sheets = targets(target_id, "audioTrack"), targets(target_id, "parameter")
    if len(tracks) != 1 or len(sheets) != 1:
        raise ValueError("sheet scalar needs one explicit audioTrack and parameter sheet")
    track, sheet = tracks[0], sheets[0]
    if nodes[track]["entity"] != "GroupTrack" or nodes[sheet]["entity"] not in {"Timeline", "ParameterProxy"}:
        raise ValueError("sheet scalar requires a GroupTrack and Timeline/ParameterProxy")
    root = core["event"]["id"]
    field = "timeline" if nodes[sheet]["entity"] == "Timeline" else "parameters"
    if targets(root, "groupTracks").count(track) != 1 or targets(root, field).count(sheet) != 1:
        raise ValueError("instrument track and sheet must belong to the exact Event")
    if targets(track, "event") != [root] or targets(sheet, "event") != [root]:
        raise ValueError("instrument track and sheet need reciprocal exact Event ownership")
    if targets(target_id, "owner") or targets(target_id, "scattererOwner"):
        raise ValueError("sheet scalar refuses playlist-owned or scatterer-owned instruments")
    parents = [edge["source"] for edge in edges if edge["target"] == target_id
               and edge["relationship"] in {"modules", "sounds", "sound"}]
    if sorted(parents) != sorted([track, sheet]) or any(
        edge["target"] == target_id and edge["relationship"] == "sounds" for edge in edges
    ):
        raise ValueError("instrument needs unique reciprocal track/sheet membership, not a playlist or shared placement")


def _event_sound_target(core: dict[str, Any], target_id: str) -> dict[str, Any]:
    targets = [edge['target'] for edge in core['edges']
               if (edge['source'], edge['relationship']) == (target_id, 'event')]
    nodes = {node['id']: node for node in core['nodes']}
    if (len(targets) != 1 or targets[0] == core['event']['id']
            or nodes[targets[0]]['entity'] != 'Event' or any(edge['source'] == target_id
                and edge['relationship'] == 'audioFile' for edge in core['edges'])):
        raise ValueError('EventSound base scalar requires one explicit distinct Event target; not Snapshot or a guessed reference')
    return nodes[targets[0]]


def validate_multi_sound_members(core: dict[str,Any],target_id: str,adapter: Any=None) -> None:
    """Direct typed member proof, never ownership or edits of referenced Events."""
    from batchweaponiser.fmod.fmod_reference_ownership import _reference_ownership_core
    nodes={n['id']:n for n in core['nodes']}
    playlist_sound_order(core,target_id)
    children=[e['target'] for e in core['edges'] if (e['source'],e['relationship'])==(target_id,'sounds')]
    child_weights=[]
    for child in children:
        if nodes[child]['entity'] not in {'SingleSound','EventSound'}:
            raise ValueError('MultiSound control requires direct typed audio/Event children, not nested/action structures')
        chain=_reference_ownership_core(core,child)
        if len(chain)!=2 or chain[1]['id']!=target_id:
            raise ValueError('MultiSound child membership/weights are not exact reciprocal ownership')
        node=_target_node(core,child,'volume')
        child_weights.extend(e['target'] for e in core['edges'] if (e['source'],e['relationship'])==(child,'playPercentage'))
        if node['entity']=='SingleSound':
            audio=[e['target'] for e in core['edges'] if (e['source'],e['relationship'])==(child,'audioFile')]
            if len(audio)>1 or (audio and nodes[audio[0]]['entity']!='AudioFile'):
                raise ValueError('MultiSound SingleSound child has an ambiguous or untyped audio reference')
            destination=nodes[audio[0]] if audio else None
            for field,expected in (('audioFileId',destination['id'] if destination else None),
                                   ('audioFile',destination['path'] if destination else None)):
                if field in node and node[field]!=expected:
                    raise ValueError('MultiSound SingleSound audio projections disagree')
            if adapter is not None and destination:
                live=adapter.resolve(destination['id']) or {}
                if live.get('isValid') is not True or any(live.get(k)!=destination.get(k) for k in ('id','entity','path')):
                    raise ValueError('MultiSound audio reference identity/type is not independently valid')
        if adapter is not None:
            live=adapter.resolve(child) or {}
            if live.get('isValid') is not True or any(live.get(k)!=node.get(k) for k in ('id','entity','path')):
                raise ValueError('MultiSound child identity is not independently live')
        if node['entity']=='EventSound':
            if any(node.get(field) is not None for field in ('audioFile','audioFileId')):
                raise ValueError('MultiSound EventSound child has contradictory audio projections')
            destination=_event_sound_target(core,child)
            if adapter is not None:
                live=adapter.resolve(destination['id']) or {}
                if live.get('isValid') is not True or any(live.get(k)!=destination.get(k) for k in ('id','entity','path')):
                    raise ValueError('MultiSound referenced Event identity/type is not independently valid')
    parent_weights=[e['target'] for e in core['edges'] if (e['source'],e['relationship'])==(target_id,'playPercentages')]
    if sorted(parent_weights)!=sorted(child_weights) or len(parent_weights)!=len(set(parent_weights)):
        raise ValueError('MultiSound weight census differs from exact direct member weights')
    for weight in parent_weights:
        row=nodes[weight];percentage=row.get('properties',{}).get('percentage')
        try:finite=type(percentage) in (int,float) and math.isfinite(percentage)
        except OverflowError:finite=False
        if not finite or not 0<=percentage<=100:
            raise ValueError('MultiSound weight must expose a finite percentage in 0..100')
        if 'percentage' in row and not scalar_equal(row['percentage'],percentage):
            raise ValueError('MultiSound weight projections disagree')
        if adapter is not None:
            live=adapter.resolve(weight) or {}
            if live.get('isValid') is not True or any(live.get(k)!=row.get(k) for k in ('id','entity','path')):
                raise ValueError('MultiSound weight identity is not independently live')


def validate_scalar_graph(adapter: Any, data: dict[str, Any]) -> dict[str, Any]:
    graph = adapter.inspect_event_graph(data["event"], max_nodes=10000)
    core = require_complete_graph(graph)
    if graph["graph_sha256"] != data.get("expected_event_graph_sha256"):
        raise ValueError("scalar Event graph changed after preview")
    event, target = adapter.resolve(data["event"]) or {}, adapter.resolve(data["ref"]) or {}
    if event.get("entity") != "Event" or event.get("id") != core["event"].get("id"):
        raise ValueError("scalar owner is not the exact existing Event")
    prop = data["property"]
    node = _target_node(core, target.get("id"), prop, allow_nested_edit=True)
    if prop in {"start", "length"}:
        props = dict(node["properties"], **{prop: data["value"]})
        validate_scalar_value(prop, data["value"])
        if props["start"] + props["length"] > 2147483.647:
            raise ValueError("Timeline end exceeds the signed millisecond range")
    if target.get("entity") != node["entity"] or (target.get("path") or target.get("id")) != node["path"]:
        raise ValueError("scalar target identity changed during graph inspection")
    if node['entity'] == 'EventSound':
        destination = _event_sound_target(core, node['id'])
        live = adapter.resolve(destination['id']) or {}
        if (live.get('isValid') is not True or live.get('id') != destination['id']
                or live.get('entity') != 'Event' or (live.get('path') or live.get('id')) != destination['path']):
            raise ValueError('EventSound target identity differs from its complete graph')
    if node['entity']=='MultiSound' and prop=='isCutoff':
        validate_multi_sound_members(core,node['id'],adapter)
    if node['entity'] == 'ADSRModulator':
        binding = _adsr_modulation_binding(core, node['id'], prop)
        destination = binding['owner']; live = adapter.resolve(destination['id']) or {}
        if (live.get('isValid') is not True or live.get('id') != destination['id']
                or live.get('entity') != destination['entity'] or (live.get('path') or live.get('id')) != destination['path']):
            raise ValueError('ADSR modulation owner identity differs from its complete graph')
    validate_scalar_value(prop, data.get("value"))
    validate_scalar_value(prop, data.get("expected_current"), previous=True)
    if not scalar_equal(node["properties"][prop], data["expected_current"]):
        raise ValueError("scalar current value changed after preview")
    return {"graph": graph, "target": target, "event": event}


def read_scalar_snapshot(graph: dict[str, Any], source: dict[str, Any], prop: str) -> Any:
    """Capture only a cataloged owned scalar that this pipeline can copy back.

    This returns a value, not authority. In particular a source maxVoices other
    than 1 cannot be converted into an implicitly supported target write.
    """
    node = _target_node(require_complete_graph(graph), source.get("id"), prop, allow_nested_edit=True)
    if (source.get("entity") != node["entity"]
            or (source.get("path") or source.get("id")) != node["path"]):
        raise ValueError("scalar snapshot source identity differs from its graph node")
    value = node["properties"][prop]
    validate_scalar_value(prop, value)
    return copy.deepcopy(value)


def verify_scalar_delta(before: dict[str, Any], after: dict[str, Any], *, target_id: str,
                        prop: str, previous: Any, value: Any) -> None:
    expected = copy.deepcopy(require_complete_graph(before))
    actual = require_complete_graph(after)
    first, last = (_target_node(core, target_id, prop, allow_nested_edit=True) for core in (expected,actual))
    validate_scalar_value(prop, value)
    if not scalar_equal(first["properties"][prop], previous) or not scalar_equal(last["properties"][prop], value):
        raise ValueError("scalar graph delta does not match the requested before/after values")
    # Use the verified runtime numeric representation (1 vs 1.0), never coerce bool.
    verified = last["properties"][prop]
    first["properties"][prop] = verified
    if prop in first:
        first[prop] = verified
    if prop == "maxVoices":
        expected["event"][prop] = verified
    if _json(expected) != _json(actual):
        raise ValueError("scalar edit changed unreviewed Event graph content")


from dataclasses import dataclass
from typing import Any, MutableMapping

from batchweaponiser.fmod.fmod_apply_refused import FmodApplyRefused, exception_details


@dataclass
class ScalarApplyContext:
    plan_id: str
    reference_graphs: MutableMapping[str, dict[str, Any]]
    scoped: bool


def refuse_unscoped_multisound_cutoff(adapter: Any, data: dict[str, Any]) -> None:
    """Refuse MultiSound Cut that is not on the scoped complete-graph path."""
    if not is_scoped_scalar(data) and (adapter.resolve(data.get("ref")) or {}).get("entity") == "MultiSound":
        raise FmodApplyRefused(
            "MultiSound Cut requires the scoped complete-graph pipeline",
            writes_may_have_applied=False,
        )


def apply_scoped_scalar_property(adapter: Any, op: Any, data: dict[str, Any], ctx: ScalarApplyContext) -> Any:
    if not ctx.scoped or not is_scoped_scalar(data):
        raise FmodApplyRefused("Scoped scalar writes require independent scope and Event graph CAS")
    cache = ctx.reference_graphs
    event_id = (adapter.resolve(data["event"]) or {}).get("id")
    entry = cache.get(event_id)
    draft_hash = data["expected_event_graph_sha256"]
    if entry and entry["draft_hash"] != draft_hash:
        raise FmodApplyRefused("Scalar batch has inconsistent initial Event graph hashes")
    live_data = {**data, "expected_event_graph_sha256": entry["expected_hash"] if entry else draft_hash}
    try:
        check = validate_scalar_graph(adapter, live_data)
    except ValueError as exc:
        raise FmodApplyRefused(str(exc)) from exc
    before = check["graph"]
    details, after = None, None
    try:
        details = adapter.call_bridge("setProperty", {
            "planId": ctx.plan_id, "operationId": op.id, "ref": check["target"]["id"],
            "event": event_id, "property": data["property"], "value": data["value"],
            "expectedCurrent": data["expected_current"], "beforeGraph": before,
        }, kind="write")
        after = adapter.inspect_event_graph(str(event_id), max_nodes=10000)
        verify_scalar_delta(before, after, target_id=check["target"]["id"],
                            prop=data["property"], previous=data["expected_current"], value=data["value"])
    except Exception as exc:
        raise FmodApplyRefused(str(exc), before_graph=before, after_graph=after,
                               bridge_result=details, cause_details=exception_details(exc)) from exc
    cache[event_id] = {"draft_hash": draft_hash, "expected_hash": after["graph_sha256"],
        "bank_ids": sorted(edge["target"] for edge in after["edges"] if edge["source"] == event_id and edge["relationship"] == "banks")}
    semantics = ({"scalar_semantics": {"unit": "dB" if data["property"] == "volume" else "semitones",
        "base_value_only": True, "effective_playback_value_verified": False}}
        if data["property"] in {"volume", "pitch"} else {})
    if data["property"] in {"triggerProbabilityEnabled", "triggerProbability"}:
        semantics = {"scalar_semantics": {
            "unit": "boolean" if data["property"] == "triggerProbabilityEnabled" else "percentage points",
            "base_value_only": True, "effective_playback_value_verified": False,
            "playlist_weight": False, "implicit_companion_field_change": False}}
    if data["property"] == "looping":
        semantics = {"scalar_semantics": {
            "unit": "boolean", "loop_kind": "playlist" if check["target"]["entity"] == "MultiSound" else "instrument",
            "effective_playback_value_verified": False, "implicit_companion_field_change": False,
            "preserved_fields": ["playCount", "isAsync", "playlistMode", "playbackMode"],
            "infinite_playback_verified": False}}
    if data["property"] == "isCutoff" and check["target"]["entity"] in {"EventSound","MultiSound"}:
        semantics = {"scalar_semantics": {
            "unit": "boolean", "control": "event_instrument_cut" if check["target"]["entity"]=="EventSound" else "multi_instrument_cut",
            "effective_playback_value_verified": False, "dependencies_verified": False,
            "strict_single_sound_verified": False, "implicit_companion_field_change": False}}
    if check["target"]["entity"] == "ADSRModulator":
        modulation = _adsr_modulation_binding(require_complete_graph(before), check["target"]["id"], data["property"])
        semantics = {"scalar_semantics": {
            "unit": "dB" if data["property"] in ADSR_LEVEL_FIELDS else "milliseconds",
            "modulation_property": modulation["property"], "modulation_owner": modulation["owner"],
            "effective_playback_value_verified": False, "implicit_companion_field_change": False}}
    return {**details, **semantics, "before_graph": before, "after_graph": after, "graph_delta_verified": True}
