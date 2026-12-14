"""Fixed structural handoff read resources, never validity or write authority.

No permission result, record or file is cached. Every original body still runs.
Birth/Placement/Track only acquire when no pool exists: existing nested-reader behavior
is unchanged. Container retains its original authenticated borrowing contract.
Newly owned canonical scopes borrow the fixed read-only namespace batch only
for this handoff body; native entry/exit and all original authority checks stay.
"""
from contextlib import contextmanager


@contextmanager
def _scope(subject):
    from batchweaponiser.fmod.fmod_event_birth_coordinator import EventBirthHandoff
    from batchweaponiser.fmod.fmod_event_placement_coordinator import EventPlacementCoordinator
    from batchweaponiser.fmod.fmod_new_track_coordinator import NewTrackCoordinator
    from batchweaponiser.fmod.fmod_new_multisound_coordinator import NewMultiSoundHandoff
    kind = type(subject)
    if kind is EventBirthHandoff:
        field, diagnostic = '_journal', 'birth_handoff_receipt_failure'
    elif kind is EventPlacementCoordinator:
        field, diagnostic = 'journal', 'placement_handoff_receipt_failure'
    elif kind is NewTrackCoordinator:
        field, diagnostic = 'journal', 'track_handoff_receipt_failure'
    elif kind is NewMultiSoundHandoff:
        field, diagnostic = '_journal', 'container_handoff_receipt_failure'
    else:
        raise ValueError('Exact original structural handoff subject required')
    from batchweaponiser.fmod import fmod_bounded_source_epoch as sources
    current, code = sources._CURRENT_ENTRY
    if sources._current is not current or current.__code__ is not code:
        raise ValueError('Original source context entry changed')
    epoch = current()
    if epoch is None:
        yield None
        return
    if type(epoch) is not sources.SourceEpoch:
        raise ValueError('Exact original source epoch required')
    epoch.require()
    if vars(epoch).get('_reference_guards') is not True:
        yield None
        return
    journal = vars(subject)[field]
    if subject.failed or journal is not epoch.permission.journal:
        raise ValueError('Original healthy structural handoff/journal required')
    from batchweaponiser.fmod import fmod_new_playlist_mode_permission as permissions
    select, select_code = permissions._STORAGE_ENTRY
    if permissions._receipt_storage is not select or select.__code__ is not select_code:
        raise ValueError('Original receipt storage selection entry changed')
    if select(journal, epoch.permission.execution) is None:
        yield None
        return
    from batchweaponiser.fmod import fmod_receipt_checkpoint as receipts
    pool = receipts._active.get()
    if pool is not None:
        if type(pool) is not receipts._ReceiptCheckpoint:
            raise ValueError('Exact original handoff receipt checkpoint required')
        if kind is not NewMultiSoundHandoff:
            # No new resource is acquired/borrowed by these three consumers.
            # Their unchanged original readers authenticate the existing pool
            # on every actual receipt read, as before this optimization.
            yield None
            return
        try:
            store = receipts._canonical_journal_store(journal)
            receipts._canonical_journal_bound(journal, store, pool.journal, pool, store.root, store.index)
            yield pool
            receipts._canonical_journal_bound(journal, store, pool.journal, pool, store.root, store.index)
        except BaseException:
            pool.failed = True
            raise
        return
    with receipts.receipt_checkpoint(journal, _native_namespace=True, _tail_admission=True) as pool:
        from batchweaponiser.fmod import fmod_private_review_fence as fence
        from batchweaponiser.fmod import fmod_receipt_namespace_identity as namespace
        review_entry, batch_entry = fence._LINEAGE_REVIEW_ENTRY, namespace._READ_BATCH_ENTRY
        if (type(review_entry) is not tuple or len(review_entry) != 2
                or type(batch_entry) is not tuple or len(batch_entry) != 2):
            raise ValueError('Original handoff namespace batch entries required')
        review, review_code = review_entry
        factory, factory_code = batch_entry
        if (fence.private_lineage_review is not review or review.__code__ is not review_code
                or namespace.read_batch is not factory or factory.__code__ is not factory_code):
            raise ValueError('Original handoff namespace batch entries changed')
        with review() as round:
            with factory(pool._namespace_identity, round) as batch:
                yield pool
        if not batch.complete or batch.state_uncertain:
            raise ValueError('Complete original handoff namespace batch required')
    resources = pool.resource_evidence()
    if pool.failed or not resources['closure_complete']:
        label = 'container' if kind is NewMultiSoundHandoff else 'structural'
        error = ValueError('Complete original ' + label + ' handoff receipt closure required')
        error.receipt_checkpoint = pool
        from batchweaponiser.fmod.fmod_core import retain_failure_details
        retain_failure_details(error, **{diagnostic: dict(phase='receipt_close', resources=resources,
            state_uncertain=True, authoring_authorized=False, release_authorized=False,
            original_resources_retained=True)})
        raise error


_SCOPE = (_scope, _scope.__code__, _scope.__wrapped__, _scope.__wrapped__.__code__)


def handoff_receipts(subject):
    function, code, body, body_code = _SCOPE
    if (_scope is not function or function.__code__ is not code
            or function.__wrapped__ is not body or body.__code__ is not body_code
            or type(function.__closure__) is not tuple or len(function.__closure__) != 1
            or function.__closure__[0].cell_contents is not body):
        raise ValueError('Original structural handoff resource implementation changed')
    return function(subject)


