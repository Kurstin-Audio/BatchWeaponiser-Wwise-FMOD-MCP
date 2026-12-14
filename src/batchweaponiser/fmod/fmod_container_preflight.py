"""Read-only baseline for new EventSound creation; reachability is not authority."""
from __future__ import annotations

from copy import deepcopy

from batchweaponiser.fmod.fmod_path_changes import normalize_namespace
from batchweaponiser.fmod.fmod_path_preservation import normalize_preservation_graph, preservation_roots
from batchweaponiser.fmod.fmod_container_contract import bind_container_audio
from batchweaponiser.fmod.fmod_project_identity import same_bound_project


class ContainerPreflightRefused(ValueError):
    def __init__(self, message, observations):
        super().__init__(message)
        self.details = {'phase': 'container_graph_preflight', 'observations': observations,
                        'writes_may_have_applied': False}


def bind_event_sound_baseline(adapter, plan, identity):
    """Reject existing incomplete graphs before preview and again before spend.

    New Events attach to the existing namespace and shared backlinks. Read the
    same all-relationship closure needed by final verification, without granting
    permission to change any of its existing nodes. Older operations are unchanged.
    """
    if not any(op.enabled and op.type == 'add_timeline_event_instrument' for op in plan.operations):
        return None
    observations = []
    summaries = []
    def same_project(value):
        return same_bound_project(value['project_path'], value['workspace_id'], identity)
    try:
        for _ in range(2):
            observations.append({'namespace': None, 'graph': None})
            # Use the adapter's own namespace limit (distinct from graph cap).
            # Truncation is a refusal, never a reason to request an invalid cap.
            raw_ns = adapter.inspect_event_namespace()
            observations[-1]['namespace'] = raw_ns
            ns = normalize_namespace(raw_ns, reader_sha256=raw_ns['reader_sha256'])
            if (ns.get('namespace_complete') is not True or not ns.get('namespace_sha256')
                    or ns['namespace_sha256'] != raw_ns.get('namespace_sha256') or not same_project(ns)):
                raise ValueError('existing Event namespace is incomplete, changed or belongs to another project')
            audio_bindings = bind_container_audio(adapter, plan)
            audio_ids = sorted(set(audio_bindings.values()))
            raw = adapter.inspect_path_preservation(ns, max_nodes=10000,
                **({'include_audio_guids': audio_ids} if audio_ids else {}))
            observations[-1]['graph'] = raw
            roots = preservation_roots(ns)
            if audio_ids:
                roots = sorted(set(roots) | set(audio_ids))
            graph = normalize_preservation_graph(raw, reader_sha256=raw['reader_sha256'], expected_roots=roots)
            if (graph.get('reachable_complete') is not True or not graph.get('preservation_sha256')
                    or graph['preservation_sha256'] != raw.get('preservation_sha256') or not same_project(graph)):
                raise ValueError('existing reachable graph is incomplete or invalid; no creation token may be issued')
            summaries.append({'namespace_sha256': ns['namespace_sha256'],
                              'graph_sha256': graph['preservation_sha256'],
                              'namespace_reader_sha256': ns['reader_sha256'],
                              'graph_reader_sha256': graph['reader_sha256'],
                              'audio_bindings': audio_bindings,
                              'roots': roots, 'node_count': len(graph['nodes']),
                              'namespace_nodes': deepcopy(ns['nodes']),
                              'relationship_nodes': sorted([
                                  {key: deepcopy(node.get(key)) for key in ('id', 'entity', 'relationships')}
                                  for node in graph['nodes']], key=lambda node: node['id']),
                              'existing_objects': sorted([
                                  {key: deepcopy(node.get(key)) for key in ('id', 'entity', 'path', 'properties')}
                                  for node in graph['nodes']], key=lambda node: node['id'])})
        if summaries[0] != summaries[1]:
            raise ValueError('existing reachable content changed between complete preflight reads')
    except Exception as exc:
        raise ContainerPreflightRefused(str(exc), observations) from exc
    return {'schema': 1, 'project_file': identity['project_file'], 'workspace_id': identity['workspace_id'],
            **summaries[0], 'complete': True, 'observed_stable': True,
            'coverage': 'existing-namespace-all-declared-reachable-relationships',
            'existing_write_authority': False, 'external_consumers_verified': False}


def verify_existing_event_sound_objects(adapter, plan, identity, before, *, created_refs=None):
    """Protect existing content and, with creation receipts, exact relationship deltas.

    A complete new graph is necessary but not sufficient: every old node must
    still exist with identical entity, path and normalized properties. No field
    exemption is inferred from reachability or newly-created descendants.
    Scalar-only callers are explicitly reported as relationships_verified=False;
    creation coordinators must supply created_refs to enforce both invariants.
    """
    result = {'passed': False, 'coverage': 'existing-object-identity-path-properties',
              'relationships_verified': False, 'changes': [], 'problems': [], 'after': None}
    try:
        if (type(before) is not dict or before.get('complete') is not True
                or type(before.get('existing_objects')) is not list or not before['existing_objects']):
            raise ValueError('Missing complete pre-write object baseline; preview again')
        after = bind_event_sound_baseline(adapter, plan, identity)
        result['after'] = after
        if (after is None or any(before[key] != after[key] for key in
                ('project_file', 'workspace_id', 'namespace_reader_sha256', 'graph_reader_sha256', 'audio_bindings'))):
            raise ValueError('Existing-object read identity or reader changed')
        old = {node['id']: node for node in before['existing_objects']}
        new = {node['id']: node for node in after['existing_objects']}
        if len(old) != len(before['existing_objects']):
            raise ValueError('Duplicate existing-object baseline identity')
        for identifier, expected in sorted(old.items()):
            observed = new.get(identifier)
            if observed != expected:
                result['changes'].append({'id': identifier, 'before': expected, 'after': observed})
        if result['changes']:
            raise ValueError('Pre-existing object identity, path or properties changed during creation')
        if created_refs is not None:
            from batchweaponiser.fmod.fmod_creation_relationships import verify_creation_relationships
            result['relationships'] = verify_creation_relationships(plan,
                before['relationship_nodes'], after['relationship_nodes'], before['namespace_nodes'],
                created_refs, before['audio_bindings'])
            if not result['relationships']['passed']:
                raise ValueError('Pre-existing relationship delta exceeded the creation contract')
            result['relationships_verified'] = True
        result['passed'] = True
    except Exception as exc:
        result['problems'].append(str(exc))
        result['read_failure'] = getattr(exc, 'details', None)
    return result
