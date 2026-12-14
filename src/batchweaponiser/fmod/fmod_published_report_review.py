"""Fixed private published-report reader for explicitly selected original owners.

No caller-supplied authority, SDK/ACK/publication or cross-call byte cache.
Only the original bounded locked receipt pool may retain bytes within one call.
UNHANDLED is pre-selection only; a selected failure must never retry legacy IO.
"""
from copy import deepcopy
from contextlib import contextmanager
import inspect
from types import FunctionType,CodeType

from batchweaponiser.fmod import fmod_mode_wire_read as wire
from batchweaponiser.fmod import fmod_new_playlist_mode_journal as journals
from batchweaponiser.fmod import fmod_new_playlist_mode_receiver as receivers
from batchweaponiser.fmod import fmod_new_playlist_mode_receipts as receipt_checks
from batchweaponiser.fmod import fmod_member_binding_snapshot as literals
from batchweaponiser.fmod import fmod_bounded_source_epoch as sources
from batchweaponiser.fmod import fmod_report_read_boundary as boundaries
from batchweaponiser.fmod import fmod_scalars as scalars
from batchweaponiser.fmod import fmod_receipt_checkpoint as receipts
from batchweaponiser.fmod import fmod_receipt_namespace_identity as namespace
from batchweaponiser.fmod.fmod_core import retain_failure_details
from batchweaponiser.fmod.fmod_lineage_obligations import UNHANDLED

_JOURNAL=journals.NewPlaylistModeJournal
_ERROR=receivers.NewPlaylistModeReportError
_BOUNDARY=boundaries.ReportReadBoundary


def _verify():
    if (_FUNCTIONS is not _TABLES[0] or _METHODS is not _TABLES[1]
            or _JOURNAL_METHODS is not _TABLES[2]
            or _CONTEXTS is not _TABLES[3]
            or journals.NewPlaylistModeJournal is not _JOURNAL
            or receivers.NewPlaylistModeReportError is not _ERROR
            or boundaries.ReportReadBoundary is not _BOUNDARY):
        raise ValueError('Original published review classes/tables changed')
    for namespace,name,function,code,defaults,keywords in _FUNCTIONS:
        if (namespace.get(name) is not function or function.__code__ is not code
                or function.__defaults__ is not defaults or function.__kwdefaults__ is not keywords):
            raise ValueError('Original published review implementation changed')
    for kind,name,function,code,defaults,keywords in _METHODS:
        if (inspect.getattr_static(kind,name) is not function or function.__code__ is not code
                or function.__defaults__ is not defaults or function.__kwdefaults__ is not keywords):
            raise ValueError('Original published review method changed')
    for function,code,body,body_code,defaults,keywords,items in _CONTEXTS:
        if (function.__code__ is not code or function.__wrapped__ is not body or body.__code__ is not body_code
                or type(function.__closure__) is not tuple or len(function.__closure__)!=1
                or function.__closure__[0].cell_contents is not body
                or body.__defaults__ is not defaults or body.__kwdefaults__ is not keywords
                or keywords is not None and (type(keywords) is not dict or len(keywords)!=len(items)
                    or any(type(key) is not str for key in keywords)
                    or any(key not in keywords or keywords[key] is not value for key,value in items))):
            raise ValueError('Original published receipt context changed')
    wire._fixed()  # Original receiver/owner/transport/selection bindings.


def _fixed():
    entry=_VERIFY_ENTRY
    if (type(entry) is not tuple or len(entry)!=2 or type(entry[0]) is not FunctionType
            or type(entry[1]) is not CodeType or _verify is not entry[0] or entry[0].__code__ is not entry[1]):
        raise ValueError('Original published review verifier changed')
    entry[0]()


def _inputs(receiver,binding,receipt,evidence):
    for value in (binding,receipt,evidence):literals._validate_literal(value)
    if (type(binding) is not dict or set(binding)!={'schema','sequence','stage','initialization_sha256','manifest'}
            or type(binding['schema']) is not int or binding['schema']!=1
            or type(binding['sequence']) is not int or binding['sequence']!=receiver.sequence
            or not 0<=binding['sequence']<7
            or binding['stage'] not in ('prepare_next','accept_journal','write_prepared')
            or binding['initialization_sha256']!=receiver.journal.expected
            or type(receipt) is not dict or type(evidence) is not dict
            or set(evidence)!={'binding','read','report'} or type(evidence['read']) is not dict
            or evidence['read'].get('completed') is not True
            or scalars._json(evidence['binding'])!=scalars._json(binding)
            or scalars._json(evidence['read'].get('manifest'))!=scalars._json(binding['manifest'])):
        raise ValueError('Original complete published inputs required')
    report=evidence['report']
    if (type(report) is not dict or set(report)!={'schema','sequence','stage','initialization_sha256','ok','result',
                'error','release_authorized','native_qualified','public_execution_qualified'}
            or type(report['schema']) is not int or report['schema']!=1
            or type(report['sequence']) is not int or report['sequence']!=binding['sequence']
            or report['stage']!=binding['stage'] or report['initialization_sha256']!=binding['initialization_sha256']
            or type(report['ok']) is not bool
            or any(report[key] is not False for key in ('release_authorized','native_qualified','public_execution_qualified'))
            or report['ok'] and (report['error'] is not None or type(report['result']) is not dict)
            or not report['ok'] and (report['result'] is not None or type(report['error']) is not dict)):
        raise ValueError('Original complete published report envelope required')


def _retain_scope_failure(error,journal,pool,epoch):
    """Retain the actual scope; never retry an uncertain close or release."""
    resources=None;retained=None;uncertain=True
    try:
        fixed,code=_FIXED_ENTRY
        if _fixed is not fixed or fixed.__code__ is not code:
            raise ValueError('Original published failure observer changed')
        fixed()
        if type(pool) is receipts._ReceiptCheckpoint:
            resources=receipts._ReceiptCheckpoint.resource_evidence(pool)
            uncertain=resources['closure_complete'] is not True
            retained=sum(row['state']!='closed' for row in resources['resources'])
    except BaseException as diagnostic:error.published_receipt_resource_observation_error=diagnostic
    error.published_receipt_scope=dict(phase='read_or_close',resources=resources,
        resource_state_uncertain=uncertain,state_uncertain=uncertain,
        retained_native_resources=retained,authoring_authorized=False,release_authorized=False)
    error.published_receipt_checkpoint=pool
    try:
        fixed,code=_FIXED_ENTRY
        if _fixed is not fixed or fixed.__code__ is not code:
            raise ValueError('Original published failure details observer changed')
        fixed()
        retain_failure_details(error,published_receipt_scope=deepcopy(error.published_receipt_scope))
    except BaseException as diagnostic:error.published_receipt_details_error=diagnostic
    if not uncertain:return
    # Do not let receiver failure publication perform a new canonical source
    # scan while this scope still owns unknown resources. Original bytes and
    # failed resources stay on the error; no success, ACK or close is inferred.
    journal.failed=True
    try:
        fixed,code=_FIXED_ENTRY
        if _fixed is not fixed or fixed.__code__ is not code:
            raise ValueError('Original published source refusal observer changed')
        fixed()
        if epoch is not None:
            sources.SourceEpoch._forbid_physical_with_retained_receipts(epoch,error,retained)
    except BaseException as diagnostic:
        # Failure-only fallback on the original epoch captured BEFORE IO. No
        # method dispatch, cleanup retry or success may follow damaged seals.
        if epoch is not None:
            epoch.failed=True;epoch.permission.failed=True
            if epoch._physical_refusal is None:epoch._physical_refusal=(error,retained,'receipt')
        error.published_receipt_source_refusal_error=diagnostic


@contextmanager
def _receipt_scope_body(journal,receipt,boundary):
    fixed,code=_FIXED_ENTRY
    if _fixed is not fixed or fixed.__code__ is not code:
        raise ValueError('Original published receipt scope entry changed')
    fixed();pool=None;epoch=sources._current()
    retain=_retain_scope_failure;retain_code=retain.__code__
    try:
        with receipts.receipt_checkpoint(journal,_native_namespace=True,_tail_admission=True) as pool:
            # Legacy pools acquire native ancestors on their first real read;
            # canonical pools already hold their independently bound body/index.
            # Use the ORIGINAL complete reader, never manufacture a proof.
            receipts.read_original_receipt(journal,receipt)
            with namespace.read_batch(pool._namespace_identity,boundary.round):
                yield pool
        if pool.failed or pool.resource_evidence()['closure_complete'] is not True:
            raise ValueError('Complete published receipt resource closure required')
    except BaseException as error:
        if pool is None:pool=vars(error).get('receipt_checkpoint')
        if retain.__code__ is retain_code:retain(error,journal,pool,epoch)
        else:
            journal.failed=True
            if epoch is not None:
                epoch.failed=True;epoch.permission.failed=True
                if epoch._physical_refusal is None:epoch._physical_refusal=(error,None,'receipt')
            error.published_receipt_checkpoint=pool
            error.published_receipt_retention_error='Original failure observer code changed; resource state uncertain'
        raise


def _receipt_scope(journal,receipt,boundary):
    fixed,code=_FIXED_ENTRY
    if _fixed is not fixed or fixed.__code__ is not code:
        raise ValueError('Original published receipt scope entry changed')
    fixed()
    return _receipt_scope_body(journal,receipt,boundary)


def review_published_mode_report(receiver,binding,receipt,evidence):
    entry=_FIXED_ENTRY
    if (type(entry) is not tuple or len(entry)!=2 or type(entry[0]) is not FunctionType
            or type(entry[1]) is not CodeType or _fixed is not entry[0] or entry[0].__code__ is not entry[1]):
        raise ValueError('Original published review entry changed')
    fixed,code=entry
    fixed()
    authority=wire._select(receiver)
    if authority is UNHANDLED:return UNHANDLED
    permission,live_guard,full_guard=authority
    _inputs(receiver,binding,receipt,evidence)
    original_json=scalars._json(evidence);bound_json=scalars._json(binding);receipt_json=scalars._json(receipt)
    journal=receiver.journal;transport=receiver.transport;guard=receiver.guard;sequence=receiver.sequence
    transport_guard=transport.guard
    def pins():
        if _fixed is not fixed or fixed.__code__ is not code:
            raise ValueError('Original published review entry changed')
        fixed()
        for name,function,original_code in _JOURNAL_METHODS:
            if inspect.getattr_static(journal,name) is not function or function.__code__ is not original_code:
                raise ValueError('Original published journal method changed')
        if (receiver.failed or journal.failed or receiver.transport is not transport or receiver.journal is not journal
                or receiver.guard is not guard or receiver.sequence!=sequence
                or transport.guard is not transport_guard or transport.journal is not journal):
            raise ValueError('Original published owner/session changed')
        if transport_guard is not permission and wire._creation_guard_permission(transport_guard,journal) is not permission:
            raise ValueError('Same original creation published permission required')
        wire._TRANSPORT_ENTRY[0](transport,wire._TRANSPORT_ENTRY[2],wire._TRANSPORT_ENTRY[3])
        wire._PINS_METHOD(transport)
        for value in (binding,receipt):literals._validate_literal(value)
        if scalars._json(binding)!=bound_json or scalars._json(receipt)!=receipt_json:
            raise ValueError('Original published binding/receipt changed')
    def unchanged():
        literals._validate_literal(evidence)
        if scalars._json(evidence)!=original_json:raise ValueError('Original complete published evidence changed')
    pins()
    if full_guard() is not True:raise ValueError('Original complete published entry guard refused')
    pins();unchanged()
    boundary=_BOUNDARY(journal,permission,live_guard)
    def gate():
        pins();boundary.check();pins();return True
    remote_failure=None;proof=None
    with sources.readonly_source_boundary('receipt'),boundary,_receipt_scope(journal,receipt,boundary):
        journal.verify(receipt,stage='transport_report',value=evidence);gate();unchanged()
        if evidence['report']['ok'] is not True:remote_failure=deepcopy(evidence['report'])
        else:
            journal.verify(receipt,stage='transport_report',value=evidence);gate();unchanged()
            proof=receipt_checks.verify_new_playlist_mode_report_receipt(journal,binding,receipt,evidence,guard=gate)
    pins()
    if full_guard() is not True:raise ValueError('Original complete published exit guard refused')
    pins();unchanged()
    if remote_failure is not None:
        raise _ERROR('Original mode runtime failed; no report ACK or continuation',remote_failure)
    return proof


_VERIFY_ENTRY=(_verify,_verify.__code__)
_FIXED_ENTRY=(_fixed,_fixed.__code__)
_FUNCTIONS=tuple((namespace,name,function,function.__code__,function.__defaults__,function.__kwdefaults__)
    for namespace,name in [(globals(),name) for name in ('_verify','_fixed','_inputs','_retain_scope_failure',
        '_receipt_scope_body','_receipt_scope','review_published_mode_report','retain_failure_details')]+
    [(vars(wire),'_fixed'),(vars(wire),'_select'),(vars(literals),'_validate_literal'),
     (vars(scalars),'_json'),(vars(sources),'readonly_source_boundary'),
     (vars(sources),'_current'),(vars(receipts),'receipt_checkpoint'),
     (vars(receipts),'read_original_receipt'),(vars(namespace),'read_batch'),
     (vars(receipt_checks),'verify_new_playlist_mode_report_receipt')]
    for function in (namespace[name],))
_METHODS=tuple((kind,name,function,function.__code__,function.__defaults__,function.__kwdefaults__)
    for kind,names in ((_JOURNAL,('verify','_guard')),(_ERROR,('__init__',)),
        (_BOUNDARY,('__init__','__enter__','check','__exit__')),
        (receipts._ReceiptCheckpoint,('resource_evidence',)),
        (sources.SourceEpoch,('_forbid_physical_with_retained_receipts',))) for name in names
    for function in (inspect.getattr_static(kind,name),))
_JOURNAL_METHODS=tuple((name,getattr(_JOURNAL,name),getattr(_JOURNAL,name).__code__) for name in ('verify','_guard'))
_CONTEXTS=tuple((fn,fn.__code__,fn.__wrapped__,fn.__wrapped__.__code__,fn.__wrapped__.__defaults__,
    fn.__wrapped__.__kwdefaults__,() if fn.__wrapped__.__kwdefaults__ is None else tuple(fn.__wrapped__.__kwdefaults__.items()))
    for fn in (_receipt_scope_body,receipts.receipt_checkpoint))
_TABLES=(_FUNCTIONS,_METHODS,_JOURNAL_METHODS,_CONTEXTS)
