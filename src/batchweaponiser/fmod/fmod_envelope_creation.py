"""Standalone volume envelope contract; never a selector-contract bypass.

An increment on one exact explicitly typed existing owned instrument. No migration, ownership
marker, parameter definition, deletion, retargeting or effective-playback claim.
"""
from __future__ import annotations

from copy import deepcopy
import re
from typing import Any

from batchweaponiser.fmod.fmod_scalars import (ADSR_ENVELOPE_FIELDS, _target_node, _adsr_modulation_binding,
                          _event_sound_target, require_complete_graph, scalar_equal, validate_scalar_value)

ENVELOPE_INSTRUMENT_ENTITIES = frozenset({'SingleSound','MultiSound','EventSound'})


class EnvelopeVerificationError(ValueError):
    def __init__(self, message: str, **details: Any):
        super().__init__(message)
        self.details = details


def standalone_envelope(op: Any) -> bool:
    # Presence must not let a partial guard fall back to legacy selector mode.
    return op.type == 'add_instrument_adsr' and any(field in op.data for field in
        ('event','expected_event_graph_sha256','expected_instrument_entity'))


def validate_envelope_shape(data: dict[str, Any]) -> None:
    from batchweaponiser.fmod.fmod_plan import is_plan_ref, is_operation_ref
    for field in ('event', 'instrument'):
        if not is_plan_ref(data.get(field)) or is_operation_ref(data.get(field)):
            raise ValueError('standalone AHDSR requires an exact existing ' + field)
    digest = data.get('expected_event_graph_sha256')
    if not isinstance(digest, str) or not re.fullmatch('[0-9a-f]{64}', digest):
        raise ValueError('standalone AHDSR requires complete Event graph CAS')
    if data.get('expected_is_cutoff') is not True:
        raise ValueError('standalone AHDSR requires the explicit Cut source true')
    entity = data.get('expected_instrument_entity','SingleSound')
    if type(entity) is not str or entity not in ENVELOPE_INSTRUMENT_ENTITIES:
        raise ValueError('standalone AHDSR expected instrument entity is not supported')
    for field, prop in ADSR_ENVELOPE_FIELDS.items():
        if field not in data:
            raise ValueError('standalone AHDSR binds all eight values; missing ' + field)
        validate_scalar_value(prop, data[field])


def validate_envelope_plan(plan: Any) -> list[Any]:
    enabled = [op for op in plan.operations if op.enabled]
    standalone = [op for op in enabled if standalone_envelope(op)]
    if standalone:
        if len(standalone)!=len(enabled):
            raise ValueError('standalone AHDSR batches cannot mix other operations')
        instruments=set()
        for op in standalone:
            validate_envelope_shape(op.data)
            def ref_key(ref):return ref.lower() if ref.startswith('{') else ref
            instrument=ref_key(op.data['instrument'])
            if instrument in instruments:
                raise ValueError('standalone AHDSR batch requires distinct independent instruments')
            instruments.add(instrument)
    return standalone


def validate_envelope_batch(adapter: Any,plan: Any) -> list[dict[str,Any]]:
    """All originals, unique physical identities and no cross-target coupling."""
    rows=[dict(operation_id=op.id,**validate_envelope_graph(adapter,op.data)) for op in validate_envelope_plan(plan)]
    events=[row['event']['id'] for row in rows];instruments=[row['instrument']['id'] for row in rows]
    if len(instruments)!=len(set(instruments)):
        raise ValueError('standalone AHDSR batch aliases the same physical Event/instrument')
    originals={};closures={}
    for row in rows:
        event_id=row['event']['id'];core=require_complete_graph(row['before_graph'])
        if event_id in originals and originals[event_id]!=row['before_graph']:
            raise ValueError('standalone AHDSR same-Event originals disagree')
        originals[event_id]=deepcopy(row['before_graph'])
        owned={row['instrument']['id']}
        while True:
            more={e['target'] for e in core['edges'] if e['source'] in owned
                and e['relationship'] in {'sounds','modulators','automators'}}
            if more<=owned:break
            owned.update(more)
        if any(owned & previous for previous in closures.values()):
            raise ValueError('standalone AHDSR batch has ancestor/shared mutable instruments')
        closures[row['instrument']['id']]=owned
        other_targets={peer['event']['id'] for peer in rows if peer['event']['id']!=event_id}
        other_targets.update(peer['instrument']['id'] for peer in rows if peer['event']['id']!=event_id)
        if any(node['id'] in other_targets for node in row['before_graph']['nodes']):
            raise ValueError('standalone AHDSR batch has coupled cross-Event mutable targets')
    return rows


class EnvelopeBatchValidation:
    """Precondition receipts only: never synthesize unknown created GUIDs."""
    def __init__(self,adapter: Any,plan: Any):
        self.adapter=adapter;self.plan=deepcopy(plan);self.baseline=None

    def _fresh(self):
        rows=validate_envelope_batch(self.adapter,self.plan)
        if self.baseline is None:self.baseline=deepcopy(rows)
        elif rows!=self.baseline:raise ValueError('standalone AHDSR whole-batch baseline changed during validation')
        return rows

    def validate(self,op: Any,prior_refs: Any):
        try:
            self._fresh()
            errors,warnings=self.adapter.validate_operation_live(op,prior_refs)
            self._fresh()
            return errors,warnings
        except ValueError as exc:return [str(exc)],[]

    def report(self):
        rows=self._fresh()
        return dict(schema=1,execution_performed=False,runtime_verification_required=True,
            envelope_batch=dict(execution_performed=False,mutation_projection=False,runtime_verification_required=True,
                events=[dict(operation_id=row['operation_id'],event=deepcopy(row['event']),instrument=deepcopy(row['instrument']),
                    before_graph=deepcopy(row['before_graph'])) for row in rows],
                creation_postconditions='per_event_receipts_before_and_after_close'))


def _envelope_prefixes(adapter: Any,plan: Any,results: list[dict[str,Any]],baseline: Any):
    """Prove each receipt link from the original contract, not a projected GUID."""
    ops=validate_envelope_plan(plan)
    if (type(baseline) is not list or len(baseline)!=len(ops)
            or {row.get('operation_id') for row in baseline if type(row) is dict}!={op.id for op in ops}):
        raise EnvelopeVerificationError('standalone AHDSR batch lacks complete original graph receipts',
            phase='standalone_envelope_batch_prefix',baseline=deepcopy(baseline))
    originals={row['operation_id']:row for row in baseline};expected={};events={}
    for op in ops:
        original=originals[op.id];graph=original['before_graph'];core=require_complete_graph(graph)
        if (graph['graph_sha256']!=op.data['expected_event_graph_sha256']
                or adapter.resolve(op.data['event'])!=original['event']
                or adapter.resolve(op.data['instrument'])!=original['instrument']
                or core['event']['id']!=original['event']['id']):
            raise ValueError('standalone AHDSR original identity/hash receipt differs from the plan')
        event_id=original['event']['id']
        if event_id in expected and expected[event_id]!=graph:
            raise ValueError('standalone AHDSR same-Event original receipts disagree')
        expected[event_id]=deepcopy(graph);events[event_id]=original['event']
    if (type(results) is not list or len(results)>len(ops)
            or any(r.get('status')!='applied' or r.get('id')!=ops[index].id for index,r in enumerate(results))):
        raise ValueError('standalone AHDSR execution receipts must be the exact ordered applied prefix')
    for index,row in enumerate(results):
        op=ops[index];details=row.get('details') or {};event_id=originals[op.id]['event']['id']
        before=details.get('before_graph');after=details.get('after_graph')
        if before!=expected[event_id]:
            raise ValueError('standalone AHDSR execution receipt does not continue its complete preceding prefix')
        verify_envelope_delta(adapter,op.data,before,after,details)
        expected[event_id]=deepcopy(after)
    return ops,originals,expected,events


def envelope_batch_fences(adapter: Any,plan: Any,results: list[dict[str,Any]],baseline: Any,active_id: str,
                          *,with_active: bool=False):
    """Two full cohort reads; active CAS advances only through actual receipts."""
    graph=None;original=None
    try:
        ops,originals,expected,events=_envelope_prefixes(adapter,plan,results,baseline)
        if len(results)>=len(ops) or ops[len(results)].id!=active_id:
            raise ValueError('standalone AHDSR active operation is not the next reviewed prefix')
        original=originals[active_id];active_event=original['event']['id'];fences=[]
        for attempt in range(2):
            # Re-authenticate independent identities and actual Modulator
            # receipts after any preceding peer reader with SDK side effects.
            _,_,current_expected,_=_envelope_prefixes(adapter,plan,results,baseline)
            if current_expected!=expected:raise ValueError('standalone AHDSR receipt cohort changed')
            for event_id,event in events.items():
                graph=adapter.inspect_event_graph(event_id,max_nodes=10000)
                if require_complete_graph(graph)!=require_complete_graph(expected[event_id]) or graph['graph_sha256']!=expected[event_id]['graph_sha256']:
                    raise ValueError('standalone AHDSR batch peer changed before another creation')
            if attempt==1:
                fences=[dict(ref=event_id,expectedGraph=deepcopy(expected[event_id]))
                    for event_id in events if event_id!=active_event]
        # Pending active target must still be an exact unmodulated Cut source.
        data=deepcopy(ops[len(results)].data);data['expected_event_graph_sha256']=expected[active_event]['graph_sha256']
        proof=validate_envelope_graph(adapter,data)
        if proof['before_graph']!=expected[active_event]:raise ValueError('standalone AHDSR active prefix changed')
        return dict(peer_graphs=fences,active_before_graph=deepcopy(expected[active_event])) if with_active else fences
    except Exception as exc:
        raise EnvelopeVerificationError(str(exc),phase='standalone_envelope_batch_prefix',operation_id=active_id,
            before_graph=deepcopy(original['before_graph']) if original else deepcopy(baseline),after_graph=graph,
            execution_receipts=deepcopy(results),cause_type=type(exc).__name__) from exc


def validate_envelope_graph(adapter: Any, data: dict[str, Any]) -> dict[str, Any]:
    validate_envelope_shape(data)
    graph = adapter.inspect_event_graph(data['event'], max_nodes=10000)
    core = require_complete_graph(graph)
    if graph['graph_sha256'] != data['expected_event_graph_sha256']:
        raise ValueError('standalone AHDSR Event graph changed after preview')
    event, sound = adapter.resolve(data['event']) or {}, adapter.resolve(data['instrument']) or {}
    if (event.get('entity') != 'Event' or event.get('isValid') is not True
            or event.get('id') != core['event']['id'] or event.get('path') != core['event']['path']):
        raise ValueError('standalone AHDSR owner must be the exact valid Event')
    # This dedicated full-graph construction contract may reuse a complete
    # MultiSound-only chain for a leaf. No ancestor or container field grants.
    node = _target_node(core, sound.get('id'), 'volume',
                        allow_nested_edit=sound.get('entity') in {'SingleSound', 'EventSound'})
    if sound.get('entity') != data.get('expected_instrument_entity','SingleSound') or sound.get('isValid') is not True:
        raise ValueError('standalone AHDSR target must match the exact valid reviewed instrument entity')
    for key in ('id', 'entity', 'path'):
        if node.get(key) != sound.get(key):
            raise ValueError('standalone AHDSR target identity differs from complete graph')
    props = node.get('properties', {})
    if props.get('isCutoff') is not True or ('isCutoff' in node and node['isCutoff'] is not True):
        raise ValueError('standalone AHDSR requires an exposed exact true Cut source')
    validate_scalar_value('volume', props.get('volume'), previous=True)
    if 'volume' in node and not scalar_equal(node['volume'], props['volume']):
        raise ValueError('standalone AHDSR owner volume projection disagrees')
    if any(e['source'] == sound['id'] and e['relationship'] in {'modulators', 'automators'} for e in core['edges']):
        raise ValueError('standalone AHDSR refuses existing target modulation; no deletion or migration')
    if node['entity']=='EventSound':
        validate_envelope_event_target(adapter,core,node['id'])
    if node['entity']=='MultiSound':
        from batchweaponiser.fmod.fmod_scalars import validate_multi_sound_members
        validate_multi_sound_members(core,node['id'],adapter)
    return dict(before_graph=graph, event=event, instrument=sound)


def validate_envelope_event_target(adapter: Any,core: dict[str,Any],sound_id: str) -> None:
    node=next(n for n in core['nodes'] if n['id']==sound_id)
    if any(node.get(field) is not None for field in ('audioFile','audioFileId')):
        raise ValueError('standalone EventSound AHDSR refuses contradictory audio-file projections')
    target=_event_sound_target(core,sound_id); live=adapter.resolve(target['id']) or {}
    if live.get('isValid') is not True or any(live.get(key)!=target.get(key) for key in ('id','entity','path')):
        raise ValueError('standalone EventSound AHDSR referenced Event identity/type is not independently valid')


def verify_envelope_delta(adapter: Any, data: dict[str, Any], before: dict[str, Any],
                          after: dict[str, Any], created: dict[str, Any]) -> None:
    left, right = require_complete_graph(before), require_complete_graph(after)
    sound = adapter.resolve(data['instrument']) or {}
    if sound.get('entity')!=data.get('expected_instrument_entity','SingleSound') or sound.get('isValid') is not True:
        raise ValueError('standalone AHDSR live instrument changed type or validity')
    created_id = created.get('id')
    new_object = adapter.resolve(created_id) or {}
    evidence = created.get('ownershipEvidence')
    if (not isinstance(evidence, dict) or evidence.get('newModulatorId') != created_id
            or not isinstance(evidence.get('before'), list) or not isinstance(evidence.get('afterCreation'), list)
            or evidence.get('afterCreation') != evidence.get('afterEnvelope')):
        raise ValueError('standalone AHDSR needs complete matching before/creation/envelope census receipts')
    added = [r for r in evidence['afterCreation'] if r.get('id') == created_id]
    if (len(added) != 1 or added[0].get('isValid') is not True
            or added[0].get('owner') != sound.get('id') or added[0].get('property') != 'volume'
            or any(r.get('id') == created_id for r in evidence['before'])
            or [r for r in evidence['afterCreation'] if r.get('id') != created_id] != evidence['before']):
        raise ValueError('standalone AHDSR census does not prove the sole new owned volume Modulator')
    if (created.get('entity') != 'ADSRModulator' or new_object.get('entity') != 'ADSRModulator'
            or new_object.get('isValid') is not True or new_object.get('id') != created_id):
        raise ValueError('standalone AHDSR receipt needs the exact live new Modulator')
    old_nodes = {n['id']: n for n in left['nodes']}; new_nodes = {n['id']: n for n in right['nodes']}
    if set(new_nodes) - set(old_nodes) != {created_id} or set(old_nodes) - set(new_nodes):
        raise ValueError('standalone AHDSR requires exactly one new graph Modulator and no removals')
    if left['event'] != right['event']:
        raise ValueError('standalone AHDSR changed existing Event fields')
    for id, node in old_nodes.items():
        expected = deepcopy(node)
        if id == sound.get('id'):
            expected['properties']['isCutoff'] = False
            if 'isCutoff' in expected: expected['isCutoff'] = False
        if new_nodes.get(id) != expected:
            raise ValueError('standalone AHDSR undeclared existing node change: ' + id)
    edge_key = lambda e: (e['source'], e['relationship'], e['target'])
    old_edges, new_edges = {edge_key(e) for e in left['edges']}, {edge_key(e) for e in right['edges']}
    expected_edges = {(sound['id'], 'modulators', created_id), (created_id, 'objectBeingModulated', sound['id'])}
    if old_edges - new_edges or new_edges - old_edges != expected_edges:
        raise ValueError('standalone AHDSR graph relationships differ from the exact owned addition')
    binding = _adsr_modulation_binding(right, created_id, 'initialValue')
    if binding['owner']['id'] != sound['id'] or binding['property'] != 'volume':
        raise ValueError('standalone AHDSR new modulation target is not the reviewed instrument volume')
    if sound['entity']=='EventSound':validate_envelope_event_target(adapter,right,sound['id'])
    node = new_nodes[created_id]
    if any(node.get(key) != new_object.get(key) for key in ('id','entity','path')):
        raise ValueError('standalone AHDSR new graph identity differs from independent live resolution')
    for field, prop in ADSR_ENVELOPE_FIELDS.items():
        value = node.get('properties', {}).get(prop)
        validate_scalar_value(prop, value, previous=True)
        if not scalar_equal(value, data[field]) or (prop in node and not scalar_equal(node[prop], value)):
            raise ValueError('standalone AHDSR exact envelope readback differs: ' + field)


def verify_envelope_execution(adapter: Any, plan: Any, results: list[dict[str, Any]], *, phase: str = 'standalone_envelope_after_close',baseline: Any=None) -> list[dict[str, Any]]:
    ops=validate_envelope_plan(plan)
    # A later peer read can invalidate an earlier successful read. Recheck the
    # entire independent cohort; this is bounded CAS, not an SDK transaction.
    if baseline is None:
        # Compatibility for direct internal checks; original hash still binds
        # every same-Event row to the first actual before receipt.
        first={}
        for op,row in zip(ops,results):first.setdefault(op.data['event'],row['details']['before_graph'])
        baseline=[dict(operation_id=op.id,event=adapter.resolve(op.data['event']),instrument=adapter.resolve(op.data['instrument']),
            before_graph=deepcopy(first[op.data['event']])) for op in ops]
    for attempt in range(2 if len(ops)>1 else 1):
        checks = []
        graph=None
        observed_graphs=[]
        verification_stage='observe_original_cohort'
        try:
            # Receipt authentication independently resolves reference leaves.
            # A changed leaf can fail there BEFORE the final graph loop. Retain
            # the full current cohort first; never report a stale receipt as the
            # live after graph, or discard the other Events when one fails.
            observed_events=set()
            for row in baseline:
                original_id=require_complete_graph(row['before_graph'])['event']['id']
                if original_id in observed_events:continue
                observed_events.add(original_id)
                graph=adapter.inspect_event_graph(original_id,max_nodes=10000)
                observed_graphs.append(dict(event=original_id,stage=verification_stage,graph=deepcopy(graph)))
                require_complete_graph(graph)
            verification_stage='authenticate_receipts'
            _,originals,expected,events=_envelope_prefixes(adapter,plan,results,baseline)
            if len(results)!=len(ops):raise ValueError('standalone AHDSR successful operation receipt is missing')
            verification_stage='final_cohort_graph'
            for event_id in events:
                graph=adapter.inspect_event_graph(event_id,max_nodes=10000)
                observed_graphs.append(dict(event=event_id,stage=verification_stage,graph=deepcopy(graph)))
                if require_complete_graph(graph)!=require_complete_graph(expected[event_id]) or graph['graph_sha256']!=expected[event_id]['graph_sha256']:
                    raise ValueError('standalone AHDSR graph changed after verified creation')
            checks=[dict(event=op.data['event'],graph_sha256=expected[originals[op.id]['event']['id']]['graph_sha256'],passed=True) for op in ops]
        except Exception as exc:
            raise EnvelopeVerificationError(str(exc),before_graph=deepcopy(baseline[0]['before_graph']) if baseline else None,
                original_batch=deepcopy(baseline),after_graph=graph,created_receipt=deepcopy(results),
                observed_graphs=observed_graphs,verification_stage=verification_stage,
                cause_detail=deepcopy(getattr(exc,'details',None)),
                cause_type=type(exc).__name__,phase=phase,verification_pass=attempt+1) from exc
    return checks
