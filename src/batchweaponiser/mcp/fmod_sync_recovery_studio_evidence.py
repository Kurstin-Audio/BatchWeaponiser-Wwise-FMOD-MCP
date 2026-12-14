"""Fixed unchanged-topology evidence for an independently prepared inverse.

No forward guard/Token is relabelled as recovery permission. The actual restore
journal supplies its inverse binding and new Metadata baseline; the host must
provide a separate exact consumer scope for the restore preview/Token. This
initial policy refuses Studio topology changes since the original review. It is
not import/refresh recovery or a public writer.
"""
from copy import deepcopy

from batchweaponiser.fmod.fmod_source_sync import _hash
from batchweaponiser.fmod.fmod_source_sync_backup import verify_sync_backup
from batchweaponiser.fmod.fmod_sync_recovery_guard import verify_sync_recovery_guard
from batchweaponiser.mcp.fmod_sync_studio_evidence import PreparedSyncStudioReader


class PreparedSyncRecoveryStudioReader(PreparedSyncStudioReader):
    def __init__(self, adapter, *, directory, recovery_guard_id,
                 recovery_guard_sha256, consumer_authorization_scope):
        if type(consumer_authorization_scope) is not dict:
            raise ValueError('Recovery Studio evidence requires a separate exact consumer scope')
        self._adapter = adapter
        self._directory = directory
        self._recovery_guard_id = recovery_guard_id
        self._guard_sha256 = recovery_guard_sha256
        self._consumer_scope = deepcopy(consumer_authorization_scope)

    def _bundles(self):
        journal = verify_sync_recovery_guard(self._directory, self._recovery_guard_id, self._guard_sha256)
        body = journal['assessment']
        bundle = verify_sync_backup(self._directory, body['journal_sha256'])
        # This is a read-only observation context from the actual inverse
        # authority, not a forward guard copied with a different binding.
        return bundle, {'binding': body['executor_binding'], 'baseline': journal['baseline'],
                        'recovery_authority': journal}

    def _baseline(self, bundle):
        preview, request = super()._baseline(bundle)
        if self._consumer_scope != request['consumer_authorization_scope']:
            raise ValueError('Recovery consumer scope differs from the reviewed unchanged-topology policy')
        request = deepcopy(request)
        request['consumer_authorization_scope'] = deepcopy(self._consumer_scope)
        return preview, request

    def _check_context(self, context, guard):
        super()._check_context(context, guard)
        if (context.get('recovery_sha256') != _hash(guard['binding'])
                or context.get('recovery_guard') != guard['recovery_authority']):
            raise ValueError('Studio recovery evidence requires the exact independent inverse context')

    def _proof_attributes(self, guard):
        return {'policy': 'unchanged_studio_topology_only_recovery',
                'recovery_guard_id': self._recovery_guard_id,
                'recovery_guard_sha256': self._guard_sha256,
                'recovery_sha256': _hash(guard['binding']),
                'consumer_scope_role': 'independently_supplied_restore_scope'}
