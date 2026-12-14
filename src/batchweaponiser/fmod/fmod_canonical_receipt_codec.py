"""Private append-only canonical receipt candidate. Pure data, NO authority.

Inline records have NO canonical v1 mirror. An independently retained current
root anchors the entire body and ordered index. Historical roots are not disk
adoption/recovery permits. External records still require original full v1 IO.
Not selected by any MCP tool, journal, checkpoint or SDK execution path.
"""
import hashlib
import re
import struct
import sys
from typing import NamedTuple

from batchweaponiser.fmod.fmod_complete_report import FORMAT as V1_FORMAT,TOTAL_BYTES,_parse
from batchweaponiser.fmod.fmod_source_sync_backup import _encode
from batchweaponiser.fmod.fmod_new_playlist_mode_journal import STAGES
from batchweaponiser.fmod.fmod_member_binding_snapshot import _validate_literal
from batchweaponiser.fmod import fmod_closed_json_decoder as _unique_json

_UNIQUE_ENTRY=(_unique_json.unique_functions,_unique_json.unique_functions.__code__)

FORMAT='physical_canonical_receipts_v2_candidate'
MAGIC=b'FMOD-CANONICAL-RECEIPTS\x00\x02'
HEADER=struct.Struct('>4sQBHQQ32s32s')
COMMIT=struct.Struct('>4sQQ32s')
MAX_BYTES=64*1024*1024
HASH=re.compile(r'[0-9a-f]{64}\Z')
FIELDS=frozenset(('schema','kind','sequence','stage','initialization_sha256','project_identity',
    'evidence','authoring_authorized','native_qualified','public_execution_qualified'))


class RetainedCapacityError(ValueError):
    """Only a capacity refusal, never a semantic/IO failure fallback signal."""


class Requirements(NamedTuple):
    inline:tuple
    external:tuple

    def __bool__(self):raise TypeError('Canonical data is not authority or verified external IO')


def _hash(value):
    if type(value) is not str or HASH.fullmatch(value) is None:
        raise ValueError('Exact independent canonical digest required')


def _stage(value):
    if type(value) is not str or value not in STAGES:
        raise ValueError('Exact original canonical stage required')
    return value.encode('ascii')


def _record(raw,index,stage):
    if type(raw) is not bytes or not 0<len(raw)<=TOTAL_BYTES:
        raise ValueError('Complete original immutable JSON required')
    if type(_UNIQUE_ENTRY) is not tuple or len(_UNIQUE_ENTRY)!=2:
        raise ValueError('Original canonical unique JSON entry required')
    entry,code=_UNIQUE_ENTRY
    if _unique_json.unique_functions is not entry or entry.__code__ is not code:
        raise ValueError('Original canonical unique JSON entry changed')
    decoder=entry()
    if decoder is None:
        value=_parse(raw);_validate_literal(value)
    else:
        # Original native scanner constructs only closed builtin types, refuses
        # duplicate keys at every object and finite-checks every float before
        # insertion. Do not rewalk that SAME freshly constructed tree. Full
        # outer record semantics, bytes/digests, IO and guards remain unchanged.
        value=decoder(raw)
    if (type(value) is not dict or set(value)!=FIELDS or type(value['schema']) is not int
            or value['schema']!=1 or value['kind']!='new_playlist_mode_journal'
            or type(value['sequence']) is not int or value['sequence']!=index
            or type(value['stage']) is not str or value['stage']!=stage
            or type(value['project_identity']) is not dict
            or any(value[key] is not False for key in
                ('authoring_authorized','native_qualified','public_execution_qualified'))):
        raise ValueError('Exact original non-authorizing canonical record required')
    _hash(value['initialization_sha256'])
    return hashlib.sha256(_encode((value['initialization_sha256'],value['project_identity']))).hexdigest()


def _external(reference,index,size,sha):
    if (type(reference) is not tuple or len(reference)!=3
            or type(reference[0]) is not str or reference[0]!=f'new-mode-{index:04d}.json'):
        raise ValueError('Exact original same-journal v1 locator required')
    _hash(reference[1])
    if reference[2] is None:
        if size>MAX_BYTES or reference[1]!=sha:
            raise ValueError('Complete original single v1 anchor required')
    elif type(reference[2]) is not str or reference[2]!=V1_FORMAT or not MAX_BYTES<size<=TOTAL_BYTES:
        raise ValueError('Complete original multipart v1 anchor required')


def empty(*,limit=MAX_BYTES):
    if type(limit) is not int or not len(MAGIC)<limit<=MAX_BYTES:
        raise ValueError('Exact non-increased canonical retained limit required')
    root=(FORMAT,limit,len(MAGIC),hashlib.sha256(MAGIC).hexdigest(),None,())
    if len(MAGIC)+len(_encode(root))>limit:
        raise ValueError('Canonical body plus independent index exceeds retained bound')
    return MAGIC,root


def retained_bytes(root):
    _expected(root)
    return root[2]+len(_encode(root))


def _expected(root):
    if (type(root) is not tuple or len(root)!=6 or type(root[0]) is not str or root[0]!=FORMAT
            or any(type(root[index]) is not int for index in (1,2))
            or not len(MAGIC)<=root[2]<=root[1]<=MAX_BYTES or type(root[5]) is not tuple
            or len(root[5])>root[2]//(HEADER.size+COMMIT.size)):
        raise ValueError('Exact independently retained canonical root required')
    _hash(root[3])
    if root[5]:_hash(root[4])
    elif root[4] is not None:raise ValueError('Empty canonical log cannot adopt context')
    offset=len(MAGIC)
    for index,row in enumerate(root[5]):
        if (type(row) is not tuple or len(row)!=10 or type(row[0]) is not str
                or row[0] not in ('inline','external')
                or any(type(row[position]) is not int for position in (1,3,5,6))
                or row[1]!=index or not 0<row[3]<=TOTAL_BYTES or row[5]!=offset or row[6]<=0):
            raise ValueError('Complete ordered canonical index required')
        label=_stage(row[2]);_hash(row[4]);_hash(row[7]);_hash(row[8])
        if row[0]=='inline':
            if row[9] is not None or row[6]!=row[3] or row[7]!=row[4]:
                raise ValueError('Inline canonical data cannot use a v1 mirror')
        else:
            _external(row[9],index,row[3],row[4])
            metadata=_encode(row[9])
            if row[6]!=len(metadata) or row[7]!=hashlib.sha256(metadata).hexdigest():
                raise ValueError('Complete external canonical locator required')
        offset+=HEADER.size+len(label)+row[6]+COMMIT.size
        if offset>root[2]:raise ValueError('Canonical index exceeds its committed body')
    if offset!=root[2] or root[2]+len(_encode(root))>root[1]:
        raise ValueError('Canonical body/index extent or retained bound differs')


def inspect(body,root):
    _expected(root)
    if (type(body) is not bytes or len(body)!=root[2] or not body.startswith(MAGIC)
            or hashlib.sha256(body).hexdigest()!=root[3]):
        raise ValueError('Full canonical body differs from independent current root')
    previous=hashlib.sha256(MAGIC).digest();inline=[];external=[];view=memoryview(body)
    for row in root[5]:
        kind,index,stage,size,sha,offset,count,stored_sha,commit_sha,reference=row
        marker,number,tag,stage_size,logical_size,stored_size,parent,digest=HEADER.unpack_from(body,offset)
        label=_stage(stage);start=offset+HEADER.size+len(label);end=start+count
        if (marker!=b'REC2' or number!=index or tag!=(0 if kind=='inline' else 1)
                or stage_size!=len(label) or logical_size!=size or stored_size!=count
                or parent!=previous or digest.hex()!=sha or body[offset+HEADER.size:start]!=label):
            raise ValueError('Original canonical frame header/chain differs')
        data=view[start:end];footer=view[end:end+COMMIT.size]
        marker,number,committed,frame_sha=COMMIT.unpack(footer)
        if (marker!=b'END2' or number!=index or committed!=end+COMMIT.size
                or hashlib.sha256(view[offset:end]).digest()!=frame_sha
                or hashlib.sha256(data).hexdigest()!=stored_sha
                or hashlib.sha256(view[offset:committed]).hexdigest()!=commit_sha):
            raise ValueError('Complete canonical frame/commit/digest differs')
        if kind=='inline':
            if _record(bytes(data),index,stage)!=root[4]:
                raise ValueError('Canonical logical context differs')
            inline.append((index,stage,data))
        else:
            if data!=_encode(reference):raise ValueError('Canonical external metadata differs')
            external.append((index,stage,size,sha,reference))
        previous=bytes.fromhex(commit_sha)
    return Requirements(tuple(inline),tuple(external))


def prepare_append(body,root,stage,raw,*,external=None):
    """Segment+new root DATA only. Caller still owes CAS, fsync and readback."""
    inspect(body,root);label=_stage(stage);index=len(root[5])
    if type(raw) is not bytes or not 0<len(raw)<=TOTAL_BYTES:
        raise ValueError('Complete original immutable JSON required')
    if external is None and len(body)+HEADER.size+len(label)+len(raw)+COMMIT.size>root[1]:
        # Refuse BEFORE parsing/copying an oversized inline frame. The caller
        # must explicitly publish/verify the original external representation.
        raise RetainedCapacityError('Inline canonical append exceeds retained bound; original external publication required')
    context=_record(raw,index,stage)
    if root[4] is not None and context!=root[4]:raise ValueError('Canonical append crosses journal context')
    sha=hashlib.sha256(raw).hexdigest()
    if external is None:kind='inline';stored=raw
    else:
        _external(external,index,len(raw),sha);kind='external';stored=_encode(external)
    parent=hashlib.sha256(MAGIC).digest() if not root[5] else bytes.fromhex(root[5][-1][8])
    frame=HEADER.pack(b'REC2',index,0 if kind=='inline' else 1,len(label),len(raw),len(stored),parent,bytes.fromhex(sha))+label+stored
    end=len(body)+len(frame)+COMMIT.size
    segment=frame+COMMIT.pack(b'END2',index,end,hashlib.sha256(frame).digest())
    row=(kind,index,stage,len(raw),sha,len(body),len(stored),hashlib.sha256(stored).hexdigest(),
         hashlib.sha256(segment).hexdigest(),external)
    digest=hashlib.sha256(body);digest.update(segment)
    expected=(FORMAT,root[1],end,digest.hexdigest(),context,root[5]+(row,))
    if end+len(_encode(expected))>root[1]:
        raise RetainedCapacityError('Canonical body plus full index exceeds retained bound')
    _expected(expected)
    return segment,expected


def verify_external(root,index,raw,reference):
    """No callback, authority, external success bit or payload retention."""
    _expected(root)
    if type(index) is not int or not 0<=index<len(root[5]):raise ValueError('Exact external canonical sequence required')
    row=root[5][index]
    _external(reference,index,row[3],row[4])
    if (row[0]!='external' or reference!=row[9] or type(raw) is not bytes or len(raw)!=row[3]
            or hashlib.sha256(raw).hexdigest()!=row[4] or _record(raw,index,row[2])!=root[4]):
        raise ValueError('Original complete external canonical record differs')


def functions():
    """Fixed pure-data entry table for a future owned native consumer.

    No permission cache or claim of protection against arbitrary Python code.
    Source/plan/Token validation remains the outer caller's responsibility.
    """
    if _FUNCTIONS is not _FUNCTIONS_IDENTITY[0] or sys.modules.get(__name__) is not _SELF:
        raise ValueError('Original canonical data function table required')
    fields=vars(_SELF)
    for name,function,code,defaults,kwdefaults,kwrows in _FUNCTIONS:
        if (fields.get(name) is not function or function.__code__ is not code
                or function.__defaults__ is not defaults or function.__kwdefaults__ is not kwdefaults):
            raise ValueError('Original canonical function/code/defaults required')
        if kwdefaults is not None and (type(kwdefaults) is not dict or len(kwdefaults)!=len(kwrows)
                or any(type(key) is not str for key in kwdefaults)
                or any(kwdefaults.get(key) is not value for key,value in kwrows)):
            raise ValueError('Original canonical keyword defaults required')
    for name,value in _GLOBALS:
        if fields.get(name) is not value:raise ValueError('Original canonical data dependency required')
    if hashlib.sha256 is not _SHA256:
        raise ValueError('Original canonical hash function required')
    for cls,bases,original in ((Requirements,(tuple,),_REQUIREMENT_FIELDS),
                              (RetainedCapacityError,(ValueError,),_CAPACITY_FIELDS)):
        current=type.__getattribute__(cls,'__dict__')
        if (type(cls) is not type or type.__getattribute__(cls,'__bases__')!=bases
                or len(current)!=len(original)
                or any(current.get(key) is not value for key,value in original)):
            raise ValueError('Original canonical class descriptors required')
    for function,code,defaults,kwdefaults in _CLASS_FUNCTIONS:
        if (function.__code__ is not code or function.__defaults__ is not defaults
                or function.__kwdefaults__ is not kwdefaults):
            raise ValueError('Original canonical generated class code required')
    return empty,retained_bytes,inspect,prepare_append,verify_external


_SELF=sys.modules[__name__]
_FUNCTIONS=tuple((name,function,function.__code__,function.__defaults__,function.__kwdefaults__,
                  () if function.__kwdefaults__ is None else tuple(function.__kwdefaults__.items()))
    for name in ('_hash','_stage','_record','_external','empty','retained_bytes','_expected',
                 'inspect','prepare_append','verify_external','functions','_parse','_encode','_validate_literal')
    for function in (globals()[name],))
_FUNCTIONS_IDENTITY=(_FUNCTIONS,)
_GLOBALS=tuple((name,globals()[name]) for name in ('FORMAT','MAGIC','HEADER','COMMIT','MAX_BYTES','HASH','FIELDS',
    'Requirements','RetainedCapacityError','V1_FORMAT','TOTAL_BYTES','STAGES','hashlib','struct','re','sys',
    '_unique_json','_UNIQUE_ENTRY'))
_SHA256=hashlib.sha256
_REQUIREMENT_FIELDS=tuple(vars(Requirements).items())
_CAPACITY_FIELDS=tuple(vars(RetainedCapacityError).items())
from types import FunctionType
_CLASS_FUNCTIONS=tuple((function,function.__code__,function.__defaults__,function.__kwdefaults__)
    for cls in (Requirements,RetainedCapacityError) for value in vars(cls).values()
    for function in ((value.__func__ if type(value) in (staticmethod,classmethod) else value),)
    if type(function) is FunctionType)
