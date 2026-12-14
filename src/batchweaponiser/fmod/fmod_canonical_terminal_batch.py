"""Private explicit inline terminal-history verification; NEVER authority.

Only the original already-armed canonical body/index and borrowed readonly
round are accepted. All immutable inline bytes are hashed, in original order.
No callback, new resource, authority cache or partial/external success.
"""
import hashlib

from batchweaponiser.fmod import fmod_receipt_checkpoint as receipts
from batchweaponiser.fmod import fmod_canonical_receipt_owner as canonical
from batchweaponiser.fmod import fmod_canonical_receipt_codec as codec
from batchweaponiser.fmod import fmod_namespace_read_batch as batches
from batchweaponiser.fmod import fmod_private_review_fence as fences
from batchweaponiser.fmod.fmod_new_playlist_mode_journal import NewPlaylistModeJournal
from batchweaponiser.fmod.fmod_lineage_obligations import UNHANDLED
from batchweaponiser.fmod.fmod_scalars import _json


def _fixed():
    if _FUNCTIONS is not _FUNCTIONS_IDENTITY[0]:
        raise ValueError('Original terminal batch implementation table changed')
    for module,name,function,code in _FUNCTIONS:
        if vars(module).get(name) is not function or function.__code__ is not code:
            raise ValueError('Original terminal batch implementation changed')
    if hashlib.sha256 is not _SHA:
        raise ValueError('Original complete terminal digest required')


def verify_inline_terminal(journal,expected_json):
    """Full history verification only; result is never authoring permission."""
    fixed,fixed_code=_FIXED_ENTRY
    if _fixed is not fixed or fixed.__code__ is not fixed_code:
        raise ValueError('Original terminal batch verifier changed')
    fixed();sha=_SHA;json_function,json_code=_JSON_ENTRY
    if type(journal) is not NewPlaylistModeJournal:
        raise ValueError('Original terminal journal required')
    if '_canonical_store' not in vars(journal):return UNHANDLED
    pool=receipts._active.get();batch=batches._ACTIVE.get()
    if (type(pool) is not receipts._ReceiptCheckpoint or type(batch) is not batches._CLASS
            or type(batch.binding) is not tuple or len(batch.binding)!=6
            or batch.binding is not batch.original_binding or batch.binding[1] is not pool
            or batch.binding[2] is not fences._PROCESS_FENCE.reviewing
            or batch.closed or batch.failed or pool.closed or pool.failed):
        raise ValueError('Original owned readonly terminal batch required')
    view=pool.journal;selected=False;phase='entry';count=0;data=None
    try:
        store,root,index=receipts._canonical_journal_bound(journal,None,view,pool,None,None)
        if _fixed is not fixed or fixed.__code__ is not fixed_code:
            raise ValueError('Original terminal batch verifier changed')
        fixed()
        if any(record[0]=='external' for record in root[5]):return UNHANDLED
        selected=True;phase='complete_inputs'
        if (type(expected_json) is not tuple or any(type(row) is not str for row in expected_json)
                or type(journal.receipts) is not list or len(expected_json)!=len(journal.receipts)
                or len(expected_json)!=len(root[5])):
            raise ValueError('Complete original terminal receipt history required')
        canonical._api()
        requirements=view._requirements
        if (view._armed is None or view._armed is not view._original_arm or view._armed[0] is not pool
                or type(requirements) is not codec.Requirements or requirements is not view._original_requirements
                or type(requirements.inline) is not tuple or type(requirements.external) is not tuple
                or requirements.external or len(requirements.inline)!=len(expected_json)):
            raise ValueError('Complete original inline terminal requirements required')
        body=view._armed[1]['raw']
        if type(body) is not bytes:raise ValueError('Original immutable terminal body required')
        ordered=sha();total=0;phase='full_inline_bytes'
        for number,(encoded,item,receipt,record) in enumerate(zip(expected_json,requirements.inline,journal.receipts,root[5],strict=True)):
            if _json is not json_function or json_function.__code__ is not json_code:
                raise ValueError('Original terminal receipt encoding changed')
            if (type(item) is not tuple or len(item)!=3 or type(item[0]) is not int or item[0]!=number
                    or type(item[1]) is not str or item[1]!=record[2] or type(item[2]) is not memoryview
                    or record[0]!='inline' or record[1]!=number):
                raise ValueError('Exact ordered complete inline terminal history required')
            if (type(receipt) is not dict or any(type(key) is not str for key in receipt)
                    or set(receipt)!={'format','context_sha256','sequence','sha256'}
                    or type(receipt['sequence']) is not int or receipt['sequence']!=number
                    or any(type(receipt[key]) is not str for key in ('format','context_sha256','sha256'))
                    or receipt['format']!=codec.FORMAT or receipt['context_sha256']!=store.context
                    or receipt['sha256']!=record[4] or json_function(receipt)!=encoded):
                raise ValueError('Original terminal receipt/root binding changed')
            data=item[2]
            if (data.obj is not body or not data.readonly or data.ndim!=1 or data.itemsize!=1
                    or data.format!='B' or not data.c_contiguous or data.nbytes!=record[3]):
                raise ValueError('Complete original immutable terminal span required')
            digest=sha(data).hexdigest()
            if digest!=record[4]:raise ValueError('Complete terminal bytes/digest differ')
            ordered.update(bytes.fromhex(digest));total+=data.nbytes;count+=1
        phase='exit'
        if _fixed is not fixed or fixed.__code__ is not fixed_code:
            raise ValueError('Original terminal batch verifier changed')
        fixed()
        receipts._canonical_journal_bound(journal,store,view,pool,root,index)
        if tuple(_json(row) for row in journal.receipts)!=expected_json:
            raise ValueError('Terminal history changed during full verification')
        return dict(complete=True,records=count,hashed_bytes=total,ordered_sha256=ordered.hexdigest(),
            authoring_authorized=False,native_qualified=False,release_authorized=False)
    except BaseException as error:
        pool.failed=True;view.failed=True;journal.failed=True
        error.canonical_terminal_batch=dict(selected=selected,phase=phase,verified_records=count,
            complete=False,original_error_retained=True,release_authorized=False)
        error.canonical_terminal_pool=pool;error.canonical_terminal_span=data
        raise


import sys as _sys
_SELF=_sys.modules[__name__]
_SHA=hashlib.sha256
_FIXED_ENTRY=(_fixed,_fixed.__code__)
_JSON_ENTRY=(_json,_json.__code__)
_FUNCTIONS=tuple((module,name,function,function.__code__) for module,name in (
    (_SELF,'_fixed'),(_SELF,'verify_inline_terminal'),(receipts,'_canonical_journal_bound'),
    (canonical,'_api'),(_SELF,'_json')) for function in (vars(module)[name],))
_FUNCTIONS_IDENTITY=(_FUNCTIONS,)
