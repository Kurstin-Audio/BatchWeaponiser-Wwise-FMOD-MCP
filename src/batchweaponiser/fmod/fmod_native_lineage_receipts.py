"""One fixed native-mode readonly lineage body, not authority or a receipt cache.

Every original RPC/Token/lease check and journal.verify still runs. Acquire an
existing canonical checkpoint only when idle, under the matching explicit source
epoch. Existing pools and in-flight writers keep their ORIGINAL read path.
"""
from contextlib import contextmanager


@contextmanager
def _scope(port,rpc):
    from batchweaponiser.fmod import fmod_fixed_creation_rpc as creation
    if type(port) is not creation._CreationPort or type(rpc) is not creation.FixedPlaylistCreationRpc:
        raise ValueError('Exact original native mode port/RPC required')
    from batchweaponiser.fmod import fmod_bounded_source_epoch as sources
    current,code=sources._CURRENT_ENTRY
    if sources._current is not current or current.__code__ is not code:
        raise ValueError('Original native lineage source entry changed')
    epoch=current()
    if epoch is None:
        yield None;return
    if type(epoch) is not sources.SourceEpoch:raise ValueError('Exact original native lineage source epoch required')
    epoch.require()
    if vars(epoch).get('_reference_guards') is not True:
        yield None;return
    creation._fixed(port,creation._CreationPort,creation._PORT_METHODS)
    original=object.__getattribute__(port,'_original')
    if (type(original) is not tuple or len(original)!=3 or original[0] is not rpc
            or type(port.kind) is not str or port.kind!='native_mode' or port.kind!=original[1]
            or port.rpc is not rpc or port.operation_id is not original[2]):
        raise ValueError('Original native mode lineage port binding changed')
    # PURE identity check, not _CreationPort._pins/_require_rpc: the caller's
    # original full permission schedule must not be called again or omitted.
    permission,journal,_,_=creation.FixedPlaylistCreationRpc._pins(rpc)
    if epoch.permission is not permission or permission.journal is not journal:
        raise ValueError('Same original native lineage source permission required')
    from batchweaponiser.fmod import fmod_receipt_checkpoint as receipts
    if receipts._active.get() is not None:
        # Do not acquire, borrow or prevalidate another caller's pool. All
        # unchanged original reads authenticate it at their old checkpoints.
        yield None;return
    from batchweaponiser.fmod import fmod_private_review_fence as fences
    if not fences.private_review_is_idle():
        # Never park, waive or reinterpret an in-flight writer reservation.
        yield None;return
    from batchweaponiser.fmod import fmod_new_playlist_mode_permission as permissions
    select,select_code=permissions._STORAGE_ENTRY
    if permissions._receipt_storage is not select or select.__code__ is not select_code:
        raise ValueError('Original native lineage storage selector changed')
    if select(journal,permission.execution) is None:
        yield None;return
    try:
        with receipts.receipt_checkpoint(journal,_native_namespace=True,_tail_admission=True) as pool:
            from batchweaponiser.fmod import fmod_receipt_namespace_identity as namespace
            review,review_code=fences._LINEAGE_REVIEW_ENTRY
            batch_factory,batch_code=namespace._READ_BATCH_ENTRY
            if (fences.private_lineage_review is not review or review.__code__ is not review_code
                    or namespace.read_batch is not batch_factory or batch_factory.__code__ is not batch_code):
                raise ValueError('Original native lineage readonly namespace entries changed')
            with review() as round:
                with batch_factory(pool._namespace_identity,round) as batch:
                    yield pool
            if not batch.complete or batch.state_uncertain:
                raise ValueError('Complete original native lineage namespace batch required')
        resources=pool.resource_evidence()
        if pool.failed or not resources['closure_complete']:
            error=ValueError('Complete original native lineage receipt closure required')
            error.receipt_checkpoint=pool
            from batchweaponiser.fmod.fmod_core import retain_failure_details
            retain_failure_details(error,native_lineage_receipt_failure=dict(
                phase='receipt_close',resources=resources,state_uncertain=True,
                authoring_authorized=False,release_authorized=False,original_resources_retained=True))
            raise error
    except BaseException as error:
        # A caller may catch BOTH the original interference and scope-exit
        # failure. Close resources first, then poison this consumed lifetime;
        # successful cleanup is never permission to renew the same RPC/Token.
        rpc.failed=True
        rpc.state_uncertain=rpc.state_uncertain or rpc.writes_may_have_applied
        if not any(value is error for value in rpc.raw_errors):rpc.raw_errors.append(error)
        sources.SourceEpoch.stop(epoch,error)
        raise


_SCOPE=(_scope,_scope.__code__,_scope.__wrapped__,_scope.__wrapped__.__code__)


def native_lineage_receipts(port,rpc):
    function,code,body,body_code=_SCOPE
    if (_scope is not function or function.__code__ is not code
            or function.__wrapped__ is not body or body.__code__ is not body_code
            or type(function.__closure__) is not tuple or len(function.__closure__)!=1
            or function.__closure__[0].cell_contents is not body):
        raise ValueError('Original native lineage resource implementation changed')
    return function(port,rpc)


@contextmanager
def _verification_scope(port,rpc):
    """One fixed completion check; never retain a view across checks or ACKs.

    Idle calls keep the original lineage dispatch exclusion. A pending writer
    keeps its original reservation and dispatch rules: only the same owned
    checkpoint used by standalone reads is grouped here, without a namespace
    batch or any writer waiver. Every original live receipt comparison runs.
    """
    from batchweaponiser.fmod import fmod_fixed_creation_rpc as creation
    if type(port) is not creation._CreationPort or type(rpc) is not creation.FixedPlaylistCreationRpc:
        raise ValueError('Exact original native completion port/RPC required')
    from batchweaponiser.fmod import fmod_bounded_source_epoch as sources
    current,code=sources._CURRENT_ENTRY
    if sources._current is not current or current.__code__ is not code:
        raise ValueError('Original native completion source entry changed')
    epoch=current()
    if epoch is None:
        yield None;return
    if type(epoch) is not sources.SourceEpoch:
        raise ValueError('Exact original native completion source epoch required')
    epoch.require()
    if vars(epoch).get('_reference_guards') is not True:
        yield None;return
    creation._fixed(port,creation._CreationPort,creation._PORT_METHODS)
    original=object.__getattribute__(port,'_original')
    if (type(original) is not tuple or len(original)!=3 or original[0] is not rpc
            or port.rpc is not rpc or type(port.kind) is not str or port.kind!='native_mode'
            or port.kind!=original[1] or port.operation_id is not original[2]):
        raise ValueError('Original native completion port binding changed')
    permission,journal,_,_=creation.FixedPlaylistCreationRpc._pins(rpc)
    if epoch.permission is not permission or permission.journal is not journal:
        raise ValueError('Same original native completion permission required')
    from batchweaponiser.fmod import fmod_receipt_checkpoint as receipts
    if receipts._active.get() is not None:
        yield None;return  # All unchanged reads authenticate the existing pool.
    from batchweaponiser.fmod import fmod_new_playlist_mode_permission as permissions
    select,select_code=permissions._STORAGE_ENTRY
    if permissions._receipt_storage is not select or select.__code__ is not select_code:
        raise ValueError('Original native completion storage selector changed')
    store=select(journal,permission.execution)
    if store is None:
        yield None;return
    from batchweaponiser.fmod import fmod_canonical_receipt_codec as codec
    root=store.root
    retained=codec.functions()[1](root)  # Complete original typed root check.
    external=[row for row in root[5] if row[0]=='external']
    # Capacity DATA only, before any pool acquisition. Chunked external files
    # keep the original per-read route; no hidden extra file/byte allowance.
    if (any(row[9][2] is not None for row in external)
            or len(external)+2>receipts.MAX_FILES
            or retained+sum(row[3] for row in external)>receipts.MAX_BYTES):
        yield None;return
    try:
        factory,factory_code=_LINEAGE_ENTRY
        if native_lineage_receipts is not factory or factory.__code__ is not factory_code:
            raise ValueError('Original native completion lineage factory changed')
        with factory(port,rpc) as held:
            if held is not None or receipts._active.get() is not None:
                yield held
            else:
                # The original lineage scope declined dispatch exclusion.
                # Do not change its decision, park writers or borrow resources.
                if store.root is not root:
                    raise ValueError('Native completion canonical root changed before acquisition')
                with receipts.receipt_checkpoint(journal,_tail_admission=True) as owned:
                    yield owned
                if owned.failed or not owned.resource_evidence()['closure_complete']:
                    raise ValueError('Complete original native completion receipt closure required')
    except BaseException as error:
        rpc.failed=True
        rpc.state_uncertain=rpc.state_uncertain or rpc.writes_may_have_applied
        if not any(value is error for value in rpc.raw_errors):rpc.raw_errors.append(error)
        sources.SourceEpoch.stop(epoch,error)
        raise


_LINEAGE_ENTRY=(native_lineage_receipts,native_lineage_receipts.__code__)
_VERIFICATION_SCOPE=(_verification_scope,_verification_scope.__code__,
    _verification_scope.__wrapped__,_verification_scope.__wrapped__.__code__)


def native_mode_verification_receipts(port,rpc):
    function,code,body,body_code=_VERIFICATION_SCOPE
    if (_verification_scope is not function or function.__code__ is not code
            or function.__wrapped__ is not body or body.__code__ is not body_code
            or type(function.__closure__) is not tuple or len(function.__closure__)!=1
            or function.__closure__[0].cell_contents is not body):
        raise ValueError('Original native completion resource implementation changed')
    return function(port,rpc)
