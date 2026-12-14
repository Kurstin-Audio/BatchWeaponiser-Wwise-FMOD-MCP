"""Fixed Studio evidence for the prepared filesystem stage, not full sync Go.

The owning backup/guard journals supply the baseline and independent consumer
scope. Every call re-reads typed dependencies through fixed adapter readers.
No model-provided graph, callback, importer attribution or dirty-state allowance
is accepted here. Import/refresh completion remains a separate missing stage.
"""
from copy import deepcopy

from batchweaponiser.fmod.fmod_audio_consumers import inspect_sync_consumer_impact
from batchweaponiser.fmod.fmod_audio_reference_graph import inspect_sync_reference_impact
from batchweaponiser.fmod.fmod_audio_tables import inspect_sync_audio_table_impact
from batchweaponiser.fmod.fmod_source_sync import _hash
from batchweaponiser.fmod.fmod_source_sync_authorization import _check_fresh_sync_authorization
from batchweaponiser.fmod.fmod_source_sync_backup import _encode, verify_sync_backup
from batchweaponiser.fmod.fmod_source_sync_guard import read_sync_guard_state, verify_sync_guard


class SyncStudioEvidenceRefused(ValueError):
    def __init__(self, message, details):
        super().__init__(message)
        self.details = deepcopy(details)


class PreparedSyncStudioReader:
    """Host-only reader; construct from authenticated state, never preview JSON.

    This qualifies only unchanged observed Studio topology during filesystem
    execution. A watcher/import/refresh edit is refused, not reclassified as an
    expected collateral change. The public source-sync write gate stays closed.
    """
    def __init__(self, adapter, *, directory, journal_sha256, guard_sha256):
        self._adapter = adapter
        self._directory = directory
        self._journal_sha256 = journal_sha256
        self._guard_sha256 = guard_sha256

    def _bundles(self):
        bundle = verify_sync_backup(self._directory, self._journal_sha256)
        guard = verify_sync_guard(self._directory, self._guard_sha256, self._journal_sha256)
        return bundle, guard

    def _check_context(self, context, guard):
        if type(context) is not dict or context.get('binding') != guard['binding']:
            raise ValueError('Studio evidence context differs from the owning guard binding')

    def _proof_attributes(self, guard):
        return {'policy': 'unchanged_studio_topology_only', 'guard_sha256': self._guard_sha256}

    @staticmethod
    def _baseline(bundle):
        preview, request = bundle['journal']['preview'], bundle['journal']['request']
        for field in ('inspect_consumers', 'inspect_event_dependencies',
                      'inspect_reference_graph', 'inspect_audio_tables', 'inspect_audio_files'):
            if request.get(field) is not True:
                raise ValueError('Studio sync guard requires complete review: ' + field)
        if type(request.get('consumer_authorization_scope')) is not dict:
            raise ValueError('Studio sync guard requires independent exact consumer scope')
        authorization = preview.get('authorization') or {}
        if _check_fresh_sync_authorization(preview, authorization.get('scope')) != authorization:
            raise ValueError('Filesystem scope differs from the owning preview')
        names = ('consumer_impact', 'reference_impact', 'audio_table_impact', 'audio_file_facts')
        if any(type(preview.get(name)) is not dict for name in names):
            raise ValueError('Studio sync guard lacks complete dependency components')
        review = preview.get('dependency_review') or {}
        binding = {'schema': 1, 'preview_sha256': preview['preview_sha256'], 'passes': 2,
                   'components': {name: _hash(preview[name]) for name in names}}
        if (review != {**binding, 'dependency_review_sha256': _hash(binding),
                       'observed_stable': True, 'atomic_snapshot': False, 'executable': False,
                       'all_studio_consumers_verified': False, 'external_consumers_verified': False}):
            raise ValueError('Dependency review differs from its owning two-pass binding')
        facts = preview['audio_file_facts']
        if (facts.get('complete') is not True or facts.get('problems') != []
                or facts.get('preview_sha256') != preview['preview_sha256']
                or facts.get('audio_facts_sha256') != _hash({k: v for k, v in facts.items() if k != 'audio_facts_sha256'})):
            raise ValueError('Audio file facts are incomplete or stale')
        return preview, request

    def _components(self, preview, request, observations, pass_name):
        result = observations[pass_name]
        result['consumer_impact'] = inspect_sync_consumer_impact(self._adapter, preview,
            authorization_scope=request['consumer_authorization_scope'], include_event_dependencies=True)
        if (result['consumer_impact']['authorization_verified'] is not True
                or result['consumer_impact']['event_dependencies_complete'] is not True
                or result['consumer_impact']['bank_membership_complete'] is not True):
            raise ValueError('Consumer and transitive Event/Bank grants are incomplete')
        result['reference_impact'] = inspect_sync_reference_impact(self._adapter, preview, result['consumer_impact'])
        census = result['consumer_impact']['evidence']
        nodes = result['reference_impact']['evidence']['graph']['nodes']
        for name, entities in (('events', {'Event', 'Snapshot'}), ('banks', {'Bank'}),
                               ('event_instruments', {'EventSound', 'CommandSound', 'SnapshotModule'})):
            if ({row['id'] for row in census[name]}
                    != {node['id'] for node in nodes if node['entity'] in entities}):
                raise ValueError('Reachable graph and typed ' + name + ' inventories disagree')
        if any(row['role'] == 'unknown' for row in result['reference_impact']['affected_reference_roles']):
            raise ValueError('Affected AudioFile has unclassified Studio references')
        result['audio_table_impact'] = inspect_sync_audio_table_impact(self._adapter, preview)
        bank_census = result['consumer_impact']['evidence']['banks']
        table_banks = result['audio_table_impact']['evidence']['banks']
        if ({row['id']: row['path'] for row in bank_census}
                != {row['id']: row['path'] for row in table_banks}):
            raise ValueError('AudioTable and consumer Bank inventories disagree')
        # Lexical non-overlap is not physical alias/locale/CSV disjointness.
        # Until that policy is qualified, any AudioTable blocks this stage.
        tables = result['audio_table_impact']['evidence']['tables']
        graph_tables = [node for node in result['reference_impact']['evidence']['graph']['nodes']
                        if node['entity'] == 'AudioTable']
        if tables or graph_tables:
            raise ValueError('AudioTable physical/path dependencies require separate qualification')
        expected = {name: preview[name] for name in result}
        if result != expected:
            raise ValueError('Studio dependencies differ from the reviewed pre-write state')
        return result

    def __call__(self, context):
        details = {'phase': 'authenticate', 'complete': False, 'binding_sha256': None,
                   'observations': {'first': {}, 'second': {}}, 'states': {},
                   'import_attribution_verified': False, 'external_runtime_qualified': False,
                   'public_apply_supported': False, 'writes_performed': False}
        try:
            bundle, guard = self._bundles()
            self._check_context(context, guard)
            preview, request = self._baseline(bundle)
            identity = preview['project_identity']

            def state(name):
                observed = read_sync_guard_state(self._adapter, identity)
                details['states'][name] = observed
                if observed != guard['baseline']:
                    raise ValueError('Studio/Metadata differs from the owning clean snapshot')

            details['phase'] = 'state_before'
            state('before')
            details['phase'] = 'first_dependencies'
            first = self._components(preview, request, details['observations'], 'first')
            details['phase'] = 'state_between'
            state('between')
            details['phase'] = 'second_dependencies'
            second = self._components(preview, request, details['observations'], 'second')
            if first != second:
                raise ValueError('Studio dependencies changed between full review passes')
            details['phase'] = 'state_after'
            state('after')
            details['phase'] = 'authenticate_handoff'
            if self._bundles() != (bundle, guard):
                raise ValueError('Owning sync/guard evidence changed during Studio observation')
            # Recheck after potentially slow authentication, not only before it.
            state('handoff')
            value = {'complete': True, 'binding_sha256': _hash(guard['binding']), 'evidence': {
                'schema': 1, **self._proof_attributes(guard),
                'preview_sha256': preview['preview_sha256'],
                'consumer_scope': deepcopy(request['consumer_authorization_scope']),
                'components': deepcopy(first), 'audio_facts_sha256': preview['audio_file_facts']['audio_facts_sha256'],
                'import_attribution_verified': False, 'external_runtime_qualified': False,
                'public_apply_supported': False}}
            if len(_encode(value)) > 16 * 1024**2:
                raise ValueError('Complete Studio evidence exceeds lifecycle budget')
            return value
        except Exception as exc:
            details['error'] = {'type': type(exc).__name__, 'message': str(exc),
                                'details': deepcopy(getattr(exc, 'details', None))}
            raise SyncStudioEvidenceRefused(str(exc), details) from exc
