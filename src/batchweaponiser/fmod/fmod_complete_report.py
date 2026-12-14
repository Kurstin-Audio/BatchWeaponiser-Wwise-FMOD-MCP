"""Internal complete immutable state report publication, not authoring authority.

Existing 64MiB JSON-record limit stays unchanged. Larger original JSON is stored
losslessly in bounded verified records and a final manifest. Partial files are
retained as diagnostics, never adopted as a successful report. Windows-only
native path/file qualification; no project writes, deletion or portable fallback.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets

from batchweaponiser.fmod.fmod_source_sync import _root,_plain,_chain,_read_file
from batchweaponiser.fmod.fmod_source_sync_backup import _encode,_exclusive_json,_JSON_LIMIT
from batchweaponiser.fmod.fmod_event_reference_journal import _pinned_directory
from batchweaponiser.fmod.fmod_exclusive_file import _Windows
from batchweaponiser.fmod import fmod_record_semantics as _record_semantics

_CANONICAL_API=(_record_semantics.functions,_record_semantics.functions.__code__)

FORMAT='physical_complete_json_v1'
PART_BYTES=4*1024*1024
TOTAL_BYTES=256*1024*1024  # Explicit internal state limit, NOT native admission.
HASH=re.compile(r'[0-9a-f]{64}\Z')


class CompleteReportError(ValueError):
    def __init__(self,message,details):
        super().__init__(message);self.details=details


def _read(path,sha256):
    _plain(path,directory=False)
    with os.fdopen(_Windows().descriptor(path,write=False),'rb') as held:
        # The Windows share-READ handle denies concurrent write/delete. Read
        # the actual held size plus the overflow sentinel, not a 64MiB buffer
        # for every tiny receipt. Limits/full bytes/digest checks unchanged.
        size=os.fstat(held.fileno()).st_size
        raw=held.read(min(size,_JSON_LIMIT)+1)
        if len(raw)!=size or len(raw)>_JSON_LIMIT or hashlib.sha256(raw).hexdigest()!=sha256:
            raise ValueError('Complete report record bytes/digest differ')
    return raw


def _parse(raw):
    def pairs(rows):
        value={}
        for key,item in rows:
            if key in value:raise ValueError('Complete report record has duplicate keys')
            value[key]=item
        return value
    def nonfinite(value):raise ValueError('Complete report record contains nonfinite JSON')
    return json.loads(raw.decode('ascii'),object_pairs_hook=pairs,parse_constant=nonfinite)


def read_complete_report(receipt, *, _resources=None, _expected_bytes=None):
    """Exact anchored original JSON bytes; no guessed latest report or adoption."""
    if _expected_bytes is not None and (type(_expected_bytes) is not bytes or _resources is not None):
        raise ValueError('Private complete readback comparison requires exact bytes and its original owned read')
    if (type(receipt) is not dict or set(receipt) not in ({'path','sha256'},{'path','sha256','format'})
            or type(receipt.get('sha256')) is not str or not HASH.fullmatch(receipt['sha256'])
            or type(receipt.get('path')) is not str):raise ValueError('Complete report receipt is unreadable')
    path=Path(receipt['path'])
    if not path.is_absolute() or '..' in path.parts:raise ValueError('Complete report path must be exact absolute')
    if _resources is not None:
        from batchweaponiser.fmod.fmod_report_read_resources import _ReportReadResources
        if type(_resources) is not _ReportReadResources:
            raise ValueError('Only the original private report resource channel is accepted')
        _resources.begin(receipt)
    parent=_root(str(path.parent))
    with _pinned_directory(parent) if _resources is None else _resources.directory(parent):
        raw=_read(path,receipt['sha256']) if _resources is None else _resources.read_record(path,receipt['sha256'])
        if 'format' not in receipt:return raw if _expected_bytes is None else raw==_expected_bytes
        if receipt['format']!=FORMAT:raise ValueError('Unknown complete report format')
        manifest=_parse(raw)
        if (type(manifest) is not dict or set(manifest)!={'format','directory','bytes','sha256','parts'}
                or manifest['format']!=FORMAT or type(manifest['bytes']) is not int
                or not _JSON_LIMIT<manifest['bytes']<=TOTAL_BYTES
                or type(manifest['sha256']) is not str or not HASH.fullmatch(manifest['sha256'])
                or type(manifest['directory']) is not str or not re.fullmatch(r'physical-parts-[0-9a-f]{32}',manifest['directory'])
                or type(manifest['parts']) is not list or len(manifest['parts'])!=(manifest['bytes']+PART_BYTES-1)//PART_BYTES):
            raise ValueError('Complete report manifest is invalid')
        directory=parent/manifest['directory']
        data=bytearray() if _expected_bytes is None else None
        received=0;digest=hashlib.sha256() if data is None else None
        differs=False if data is not None else len(_expected_bytes)!=manifest['bytes']
        if _resources is not None:
            _resources.assembly=data
            _resources.allow_parts(directory,{f'part-{i:04d}.json' for i in range(len(manifest['parts']))})
        with _pinned_directory(_root(str(directory))) if _resources is None else _resources.directory(_root(str(directory))):
            expected={f'part-{i:04d}.json' for i in range(len(manifest['parts']))}
            if {p.name for p in directory.iterdir()}!=expected:raise ValueError('Complete report parts membership differs')
            for i,row in enumerate(manifest['parts']):
                if (type(row) is not dict or set(row)!={'name','sha256'} or row['name']!=f'part-{i:04d}.json'
                        or type(row['sha256']) is not str or not HASH.fullmatch(row['sha256'])):
                    raise ValueError('Complete report part anchor is invalid')
                raw_part=(_read(directory/row['name'],row['sha256']) if _resources is None
                    else _resources.read_record(directory/row['name'],row['sha256']))
                part=_parse(raw_part)
                offset=len(data) if data is not None else received
                count=min(PART_BYTES,manifest['bytes']-offset)
                if (type(part) is not dict or set(part)!={'offset','bytes','sha256','hex'}
                        or type(part['offset']) is not int or part['offset']!=offset
                        or type(part['bytes']) is not int or part['bytes']!=count or type(part['hex']) is not str
                        or len(part['hex'])!=count*2 or not re.fullmatch(r'[0-9a-f]+',part['hex'])
                        or type(part['sha256']) is not str or not HASH.fullmatch(part['sha256'])):
                    raise ValueError('Complete report part shape/offset/size is invalid')
                block=bytes.fromhex(part['hex'])
                if hashlib.sha256(block).hexdigest()!=part['sha256']:raise ValueError('Complete report part payload digest differs')
                if data is not None:data.extend(block)
                else:
                    # Read, authenticate and compare EVERY part even after an
                    # earlier mismatch; no aggregate bytearray/bytes copy.
                    digest.update(block)
                    if _expected_bytes[received:received+len(block)]!=block:differs=True
                received+=len(block)
            if {p.name for p in directory.iterdir()}!=expected:raise ValueError('Complete report parts changed at handoff')
        if data is not None:
            if len(data)!=manifest['bytes'] or hashlib.sha256(data).hexdigest()!=manifest['sha256']:
                raise ValueError('Complete original report total/digest differs')
            return bytes(data)
        if received!=manifest['bytes'] or digest.hexdigest()!=manifest['sha256']:
            raise ValueError('Complete original report total/digest differs')
        return not differs


def _same_encoded_value(raw,value):
    """Same complete canonical bytes, without flattening a second JSON copy."""
    if type(raw) is not bytes:raise ValueError('Exact immutable complete report bytes required')
    if type(_CANONICAL_API) is not tuple or len(_CANONICAL_API)!=2:
        raise ValueError('Original complete report comparison entry required')
    entry,code=_CANONICAL_API
    if _record_semantics.functions is not entry or entry.__code__ is not code:
        raise ValueError('Original complete report comparison entry changed')
    entry();primary=None
    try:return not _record_semantics._canonical_differs(raw,value)
    except BaseException as error:primary=error;raise
    finally:
        try:
            if _record_semantics.functions is not entry or entry.__code__ is not code:
                raise ValueError('Original complete report comparison entry changed')
            entry()
        except BaseException as verification:
            if primary is None:raise
            primary.complete_report_comparison_exit_error=verification


def _exclusive_encoded_json(path,raw):
    """Same exclusive/fsync/ancestor/full-readback policy as _exclusive_json.

    Only bytes already produced by THIS report's original _encode may enter.
    No shared writer/reader, budget, file identity or permission policy changes.
    """
    if type(raw) is not bytes or len(raw)>_JSON_LIMIT:
        raise ValueError('Complete report exceeds original single-record budget')
    parents=_chain(path.parent)
    with path.open('xb') as stream:
        stream.write(raw);stream.flush();os.fsync(stream.fileno())
    if _chain(path.parent)!=parents:
        raise ValueError('Complete report parent identity changed during JSON write')
    observed=_read_file(path,{'bytes':_JSON_LIMIT});expected=hashlib.sha256(raw).hexdigest()
    if observed['sha256']!=expected or observed['size']!=len(raw):
        raise ValueError('Complete report JSON readback failed')
    return expected


def write_complete_report(path,value,*,_bounded_readback=False):
    """Exclusive state-only publication; final manifest follows full part writes."""
    path=Path(path);details={'phase':'validate','path':str(path),'directory':None,'parts':[],
        'complete':False,'state_writes_may_have_applied':False}
    try:
        if type(_bounded_readback) is not bool:raise ValueError('Exact private report readback selection required')
        if not path.is_absolute() or '..' in path.parts:raise ValueError('Complete report needs an exact absolute path')
        parent=_root(str(path.parent));raw=_encode(value)
        if len(raw)>TOTAL_BYTES:raise ValueError('Complete report exceeds its explicit total state budget')
        with _pinned_directory(parent):
            if path.exists() or path.is_symlink():raise ValueError('Complete report destination already exists')
            details['state_writes_may_have_applied']=True
            if len(raw)<=_JSON_LIMIT:
                details['phase']='publish_single'
                if _bounded_readback:
                    receipt={'path':str(path),'sha256':_exclusive_encoded_json(path,raw)}
                    # The old second _encode also exposed input changes between
                    # capture and publication. Keep a full live canonical check,
                    # including the tail; immutable raw alone is not that check.
                    if not _same_encoded_value(raw,value):
                        raise ValueError('Complete report value changed during publication')
                else:receipt={'path':str(path),'sha256':_exclusive_json(path,value)}
            else:
                directory=parent/('physical-parts-'+secrets.token_hex(16));details['directory']=str(directory)
                details['phase']='allocate_parts';directory.mkdir(exist_ok=False)
                parts=[]
                with _pinned_directory(directory):
                    for offset in range(0,len(raw),PART_BYTES):
                        block=raw[offset:offset+PART_BYTES];name=f'part-{len(parts):04d}.json'
                        details['phase']='publish_part'
                        anchor={'name':name,'sha256':_exclusive_json(directory/name,dict(offset=offset,
                            bytes=len(block),sha256=hashlib.sha256(block).hexdigest(),hex=block.hex()))}
                        parts.append(anchor);details['parts'].append(anchor)
                    details['phase']='publish_manifest'
                    manifest=dict(format=FORMAT,directory=directory.name,bytes=len(raw),
                        sha256=hashlib.sha256(raw).hexdigest(),parts=parts)
                    receipt={'path':str(path),'sha256':_exclusive_json(path,manifest),'format':FORMAT}
            details['phase']='full_readback'
            if _bounded_readback:
                matches=read_complete_report(receipt,_expected_bytes=raw) is True
            else:matches=read_complete_report(receipt)==raw
            if not matches:raise ValueError('Complete report full readback differs from ORIGINAL bytes')
            details['complete']=True
            return receipt
    except BaseException as error:
        details.update(complete=False,error_type=type(error).__name__,error=str(error))
        if not isinstance(error,Exception):
            original=getattr(error,'details',None)
            error.details={'complete_report':details,'original_details':original}
            raise
        raise CompleteReportError(str(error),details) from error
