"""Same-checkpoint namespace proof; no receipt/Token/authority cache.

Only borrow existing original journal directory handles. The original report
reader keeps all file bytes, identity, digest, bounds and closure ownership.
"""
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
import os
import sys

from batchweaponiser.fmod.fmod_source_sync import _chain
from batchweaponiser.fmod.fmod_private_native_tree import _Api, _directory_chain_identity
from batchweaponiser.fmod import fmod_namespace_native_api as native_symbols
from batchweaponiser.fmod import fmod_report_native_root as native_root
_NATIVE_TABLE_ENTRY = native_symbols.implementation, native_symbols.implementation.__code__
_ROOT_TABLE_ENTRY = native_root.implementation, native_root.implementation.__code__


def namespace_implementation():
    root,root_code=_ROOT_TABLE_ENTRY
    if native_root.implementation is not root or root.__code__ is not root_code:
        raise ValueError('Original private report root table entry changed')
    entry, code = _NATIVE_TABLE_ENTRY
    if native_symbols.implementation is not entry or entry.__code__ is not code:
        raise ValueError('Original borrowed namespace native table entry changed')
    return tuple((function,function.__code__) for function in
        (namespace_implementation,namespace_eligible,_check_namespace,
         borrowed_directory.__wrapped__,namespace_evidence,_Api.__init__,_Api.info,
         _Api.query,_directory_chain_identity,_chain)) + entry() + root()


def namespace_eligible(reader,path):
    return (os.name=='nt' and path==Path(reader.receipt['path']).parent
        and reader.owner.directory==path and sys.implementation.name=='cpython'
        and sys.version_info[:2]==(3,12) and sys.byteorder=='little')


def _check_namespace(reader,path,expected):
    from batchweaponiser.fmod.fmod_report_read_resources import _ReportReadResources
    reader.require()
    if (type(reader) is not _ReportReadResources
            or namespace_implementation()!=reader._namespace_functions):
        raise ValueError('Original borrowed namespace implementation changed')
    owner=reader.owner
    if (path!=owner.directory or owner.directory_chain!=expected or owner.close_attempted
            or owner.closed or owner.failed):
        raise ValueError('Original checkpoint namespace lifetime changed')
    rows=[row for row in owner.resources if row['kind']=='directory']
    if len(rows)!=len(expected):raise ValueError('Complete original namespace resources required')
    proof=dict(path=str(path),checks=[],complete=False,borrowed=True,owned_by_reader=False)
    reader.borrowed_namespaces.append(proof);api=native_symbols.make_api()
    for row,(original_path,original_identity) in zip(rows,expected):
        if (row['path']!=original_path or row['state']!='held' or row['close_attempts']!=0
                or type(row['resource_value']) is not int):
            raise ValueError('Original namespace resource changed or closed')
        identity,basic=api.info(row['resource_value'])
        proof['checks'].append(dict(path=original_path,handle=row['resource_value'],
            volume=identity[0],file_id_hex=identity[1].hex(),attributes=basic[3],links=basic[5]))
        if _directory_chain_identity(identity,basic)!=original_identity:
            raise ValueError('Borrowed native namespace differs from original full path identity')
    # Reader.require() above freshly verifies the original selected proof and
    # pool policy. Only its already-qualified private native route may use the
    # native ancestors just queried plus a fresh root. Legacy route unchanged;
    # the outer borrowed_directory still starts with the full original chain.
    if owner._namespace_identity is not None:
        native_root.require_root(path,expected[-1][1])
        proof['comparison']='fresh_native_ancestors_and_root'
    elif _chain(path)!=expected:raise ValueError('Original namespace changed after handle queries')
    reader.require();proof['complete']=True


@contextmanager
def borrowed_directory(reader,path):
    # Original entry/acquisition-equivalent/exit path checks, plus live native
    # 128-bit file ID, volume, mode and links for every held original ancestor.
    before=_chain(path)
    try:
        _check_namespace(reader,path,before)
        yield
        _check_namespace(reader,path,before)
    except BaseException:
        reader.failed=True;raise  # Never reopen a selected failed namespace.


def namespace_evidence(reader):
    if reader._closed_owner_namespace is not None:
        if (not reader.closed or reader.owner is not None
                or reader._original!=(None,reader.thread)):
            raise ValueError('Detached historical report namespace changed')
        return deepcopy(reader._closed_owner_namespace)
    from batchweaponiser.fmod.fmod_receipt_checkpoint import _ReceiptCheckpoint
    owner=reader.owner
    original=(type(reader._original) is tuple and len(reader._original)==2
        and owner is reader._original[0] and type(owner) is _ReceiptCheckpoint)
    # Never dereference a rejected owner or replace the original failure.
    return dict(borrowed_namespaces=deepcopy(reader.borrowed_namespaces),
        borrowed_owner_closure_verified=(original and owner.closed is True and
            all(row['state']=='closed' for row in owner.resources if row['kind']=='directory')))
