"""Original persisted report proof, not SDK permission or native completion."""
from copy import deepcopy
import inspect
from types import FunctionType,MethodType
from batchweaponiser.fmod.fmod_new_playlist_mode_journal import NewPlaylistModeJournal
from batchweaponiser.fmod.fmod_json_report import read_json_report
from batchweaponiser.fmod.fmod_scalars import _json
from batchweaponiser.fmod.fmod_report_read_boundary import ReportReadBoundary

_READ_BOUNDARY_ENTRY=(ReportReadBoundary,ReportReadBoundary.__init__,ReportReadBoundary.__init__.__code__)


def verify_new_playlist_mode_report_receipt(journal,binding,receipt,evidence,*,guard,
                                           _readonly_authority=None):
    """Verify original complete disk record and reconstruct its exact wire bytes.

    No report adoption, new publication, ACK, replay, project call or release.
    The same original journal receipt must remain valid before and after decode.
    """
    if type(journal) is not NewPlaylistModeJournal or journal.failed or not callable(guard):
        raise ValueError('Original mode journal and owning guard required')
    if _readonly_authority is not None:
        if type(_readonly_authority) is not tuple or len(_readonly_authority)!=2:
            raise ValueError('Explicit original read-only report authority required')
        from batchweaponiser.fmod import fmod_report_read_boundary as read_boundary
        kind,initializer,code=_READ_BOUNDARY_ENTRY
        if (read_boundary.ReportReadBoundary is not kind
                or inspect.getattr_static(kind,'__init__') is not initializer or initializer.__code__ is not code):
            raise ValueError('Original private report boundary constructor changed')
        boundary=kind(journal,*_readonly_authority)
        callback=guard.__call__ if guard is _readonly_authority[0] else guard
        if type(callback) is MethodType and type(callback.__func__) is FunctionType:
            full_function=callback.__func__;full_owner=callback.__self__
            full_name=full_function.__name__
            if inspect.getattr_static(full_owner,full_name) is not full_function:
                raise ValueError('Original full report owner method required')
        elif type(callback) is FunctionType:
            full_function=callback;full_owner=None;full_name=None
        else:raise ValueError('Original full report callback required')
        full_code=full_function.__code__
    original=deepcopy(evidence);bound=deepcopy(binding)
    if (type(original) is not dict or set(original)!={'binding','read','report'}
            or _json(original['binding'])!=_json(bound)
            or type(bound) is not dict
            or set(bound)!={'schema','sequence','stage','initialization_sha256','manifest'}
            or type(bound['schema']) is not int or bound['schema']!=1
            or type(bound['sequence']) is not int or not 0<=bound['sequence']<7
            or bound['stage'] not in {'prepare_next','accept_journal','write_prepared'}
            or bound['initialization_sha256']!=journal.expected
            or type(original['read']) is not dict or original['read'].get('completed') is not True
            or _json(original['read'].get('manifest'))!=_json(bound['manifest'])):
        raise ValueError('Original complete mode receipt binding is unavailable')
    # These are this call's independent private baselines, not live authority
    # or a receipt cache. Encode them once; EVERY original gate still encodes
    # the complete live inputs below, after its original authority callback.
    original_json=_json(original);bound_json=_json(bound)
    def unchanged():
        if _json(evidence)!=original_json or _json(binding)!=bound_json:
            raise ValueError('Original mode receipt input changed during verification')
    def gate():
        if _readonly_authority is not None:
            if (full_function.__code__ is not full_code or full_owner is not None
                    and inspect.getattr_static(full_owner,full_name) is not full_function):
                raise ValueError('Original full report callback implementation changed')
        if guard() is not True:raise ValueError('Original mode receipt authority guard unavailable')
        unchanged()
    gate()
    journal.verify(receipt,stage='transport_report',value=original)
    chunks=original['read'].get('chunks')
    if type(chunks) is not list:raise ValueError('Complete original received chunks required')
    index=0;verification={}
    def fetch(offset):
        nonlocal index
        if index>=len(chunks):raise ValueError('Original persisted report chunk missing')
        chunk=deepcopy(chunks[index]);index+=1
        if type(chunk) is not dict or chunk.get('offset')!=offset:
            raise ValueError('Original persisted report chunk ordering changed')
        return chunk
    try:
        if _readonly_authority is None:
            parsed=read_json_report(bound['manifest'],fetch=fetch,guard=gate,evidence=verification)
        else:
            from batchweaponiser.fmod.fmod_bounded_source_epoch import readonly_source_boundary
            def chunk_gate():
                boundary.check()
                unchanged()
            with readonly_source_boundary('receipt'),boundary:
                parsed=read_json_report(bound['manifest'],fetch=fetch,guard=chunk_gate,evidence=verification)
    except BaseException as error:
        error.private_mode_receipt_read=verification
        raise
    if index!=len(chunks) or _json(parsed)!=_json(original['report']):
        raise ValueError('Original persisted wire report differs from decoded evidence')
    keys={'schema','sequence','stage','initialization_sha256','ok','result','error',
          'release_authorized','native_qualified','public_execution_qualified'}
    if (set(parsed)!=keys or type(parsed['schema']) is not int or parsed['schema']!=1
            or type(parsed['sequence']) is not int or parsed['sequence']!=bound['sequence']
            or parsed['stage']!=bound['stage'] or parsed['initialization_sha256']!=journal.expected
            or parsed['ok'] is not True or parsed['error'] is not None or type(parsed['result']) is not dict
            or any(parsed[key] is not False for key in
                ('release_authorized','native_qualified','public_execution_qualified'))):
        raise ValueError('Only exact successful original report can qualify a receipt ACK')
    gate()
    journal.verify(receipt,stage='transport_report',value=original)
    return dict(complete_wire_verified=True,durable_original_verified=True,
        sequence=bound['sequence'],stage=bound['stage'],initialization_sha256=journal.expected,
        report_sha256=bound['manifest']['sha256'],receipt=deepcopy(receipt),
        release_authorized=False,native_qualified=False,public_execution_qualified=False)
