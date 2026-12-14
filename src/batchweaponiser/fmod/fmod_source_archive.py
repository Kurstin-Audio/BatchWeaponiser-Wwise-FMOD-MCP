"""Private fixed ZIP source DATA and fresh reads, never permission or a loader.

Distinct from per-file native source evidence. No caller script, extraction,
source/permission cache, SDK or default SourceEpoch selection is provided.
"""
from contextlib import contextmanager
import hashlib
import io
import os
from pathlib import Path
import stat
import struct
import sys
import unicodedata
import zipfile

ROOTS=frozenset(('batchweaponiser', 'batchweaponiser/core', 'batchweaponiser/wwise', 'batchweaponiser/fmod', 'batchweaponiser/mcp'))
MAX_BYTES=64*1024*1024
MAX_FILES=1000
MAX_ENTRIES=10000
RESOURCE='batchweaponiser/mcp/widget.html'
LOCAL=struct.Struct('<4s5H3I2H')
END=struct.Struct('<4s4H2IH')


def _name(name):
    if type(name) is not str or not name or any(c in name for c in ('\\',':','\x00')):
        raise ValueError('Exact archive member name required')
    parts=name.split('/')
    if any(part in ('','.','..') for part in parts) or parts[0] not in ROOTS:
        raise ValueError('Member escaped exact source roots')
    return parts


def parse_archive(raw,member=None):
    """Complete bounded STORED format; no execution, extraction or authority."""
    _require()
    if member is not None:_name(member)
    if type(raw) is not bytes or not END.size<=len(raw)<=MAX_BYTES:
        raise ValueError('Bounded complete literal archive bytes required')
    end=END.unpack(raw[-END.size:])
    if (end[0]!=b'PK\x05\x06' or end[1:3]!=(0,0) or end[3]!=end[4]
            or not 2<=end[3]<=MAX_ENTRIES+2 or end[7]!=0
            or end[6]+end[5]!=len(raw)-END.size):
        raise ValueError('Exact single-disk complete archive required')
    names=set();aliases=set();directories=set();sources={};resources={};total=0;position=0;central=0;selected=None
    with zipfile.ZipFile(io.BytesIO(raw),'r',allowZip64=False) as archive:
        entries=archive.infolist()
        if len(entries)!=end[3] or archive.comment or archive.start_dir!=end[6]:
            raise ValueError('Complete original central directory required')
        if [info.filename for info in entries]!=sorted(info.filename for info in entries):
            raise ValueError('Canonical member order required')
        for info in entries:
            directory=info.is_dir();name=info.filename[:-1] if directory else info.filename
            parts=_name(name);alias=unicodedata.normalize('NFC',name).casefold()
            mode=info.external_attr>>16
            if (name in names or alias in aliases or info.extra or info.comment or info.create_system!=3
                    or info.flag_bits & ~0x800 or info.compress_type!=zipfile.ZIP_STORED
                    or info.compress_size!=info.file_size or info.header_offset!=position
                    or (stat.S_IFMT(mode)!=(stat.S_IFDIR if directory else stat.S_IFREG))):
                raise ValueError('Duplicate/alias/unsupported member or physical extent')
            names.add(name);aliases.add(alias)
            if len(parts)>1 and '/'.join(parts[:-1]) not in directories:
                raise ValueError('Exact preceding directory parent required')
            if len(parts)==1 and not directory:raise ValueError('Package root must be a directory')
            local=LOCAL.unpack_from(raw,position)
            encoded=info.filename.encode('utf-8' if info.flag_bits & 0x800 else 'ascii')
            if (local[0]!=b'PK\x03\x04' or local[2]!=info.flag_bits or local[3]!=zipfile.ZIP_STORED
                    or local[6:9]!=(info.CRC,info.file_size,info.file_size)
                    or local[9:]!=(len(encoded),0)
                    or raw[position+LOCAL.size:position+LOCAL.size+len(encoded)]!=encoded):
                raise ValueError('Local/central complete member metadata differs')
            position+=LOCAL.size+len(encoded)+info.file_size
            central+=46+len(encoded)
            total+=info.file_size
            if position>end[6] or total>MAX_BYTES:raise ValueError('Original archive byte budget exceeded')
            if directory:
                if info.file_size:raise ValueError('Directory contains hidden payload')
                directories.add(name)
            else:
                code=Path(name).suffix.casefold() in ('.py','.js')
                if not code and name!=RESOURCE:raise ValueError('Unqualified data or compiled code in archive')
                if code and len(sources)>=MAX_FILES:raise ValueError('Original source file budget exceeded')
                # Exact STORED extent was checked against BOTH headers above.
                payload=memoryview(raw)[position-info.file_size:position]
                if zipfile.crc32(payload)!=info.CRC:
                    raise zipfile.BadZipFile("Bad CRC-32 for file %r" % info.filename)
                if len(payload)!=info.file_size:raise ValueError('Incomplete member bytes')
                (sources if code else resources)[name]=hashlib.sha256(payload).hexdigest()
                if name==member:selected=bytes(payload)
        if (position!=end[6] or central!=end[5] or not ROOTS<=directories
                or any(root+'/__init__.py' not in sources for root in ROOTS)):
            raise ValueError('Incomplete source roots or hidden/trailing archive data')
    _require()
    if member is not None and selected is None:raise ValueError('Fixed resource absent from complete artifact')
    return dict(source_manifest=sources,resource_manifest=resources,directories=tuple(sorted(directories)),
                entries=len(entries),payload_bytes=total),selected


def _stamp(value):
    return (value.st_dev,value.st_ino,value.st_mode,value.st_size,
            value.st_mtime_ns,value.st_ctime_ns,value.st_nlink)


def _path(path):
    if type(path) is not type(Path()) or not path.is_absolute() or '..' in path.parts:
        raise ValueError('Exact absolute artifact path required')
    if path.resolve(strict=True)!=path:raise ValueError('Artifact path alias refused')
    for parent in (*reversed(path.parents),path):
        value=parent.lstat()
        if stat.S_ISLNK(value.st_mode) or getattr(value,'st_file_attributes',0)&0x400:
            raise ValueError('Linked archive or ancestor refused')
        if parent==path:
            if not stat.S_ISREG(value.st_mode) or value.st_nlink!=1:
                raise ValueError('Plain single-link archive required')
        elif not stat.S_ISDIR(value.st_mode):raise ValueError('Plain archive parent required')
    return _stamp(path.lstat())


def read_archive(path,expected_sha256=None,member=None):
    _require()
    if expected_sha256 is not None and (type(expected_sha256) is not str or len(expected_sha256)!=64 or any(c not in '0123456789abcdef' for c in expected_sha256)):
        raise ValueError('Independent exact artifact SHA256 required')
    observed=[]
    for _ in range(2):
        before=_path(path)
        if before[3]>MAX_BYTES:raise ValueError('Original physical artifact byte budget exceeded')
        with path.open('rb',buffering=0) as stream:
            opened=_stamp(os.fstat(stream.fileno()))
            # Same qualified path/FD join as the existing source reader. Each
            # complete path and FD stamp is still checked against ITSELF later.
            if opened[:5]+opened[6:]!=before[:5]+before[6:]:raise ValueError('Artifact path/FD mismatch')
            chunks=[];count=0;digest=hashlib.sha256()
            while True:
                value=stream.read(min(1024*1024,before[3]-count+1))
                if type(value) is not bytes:raise ValueError('Literal artifact bytes required')
                if not value:break
                count+=len(value)
                if count>before[3] or count>MAX_BYTES:raise ValueError('Artifact grew during full read')
                digest.update(value);chunks.append(value)
            if count!=before[3] or _stamp(os.fstat(stream.fileno()))!=opened:
                raise ValueError('Artifact changed during full read')
        _require()
        actual=digest.hexdigest()
        if _path(path)!=before or expected_sha256 is not None and actual!=expected_sha256:
            raise ValueError('Artifact changed or differs from independent SHA')
        catalog,selected=parse_archive(b''.join(chunks),member)
        observed.append((before,catalog,actual,selected))
    if observed[0]!=observed[1] or _path(path)!=observed[-1][0]:
        raise ValueError('Artifact differs across complete passes')
    _require()
    return observed[-1]


@contextmanager
def pin_archive(path):
    """Original native API pins; never an authoring capability."""
    _require()
    from batchweaponiser.fmod import fmod_metadata_native_symbols as symbols
    from batchweaponiser.fmod import fmod_source_sync as fs
    before=_path(path);parents=fs._chain(path.parent);api=symbols.MetadataWindows();api.require_fixed_drive(path)
    paths=(*reversed(path.parents),path)
    # Reserve four slots for transient child/archive resource readers. This
    # is a conservative experiment limit, NOT a larger production IO budget.
    if len(paths)>28:raise ValueError('Original global pin/read resource budget exceeded')
    rows=[];evidence=dict(complete=False,closed=False,state_uncertain=False,resource_limit=32,peak=0,
        reserved_read_slots=4,pin_limit=28,authoring_authorized=False,loaded_code_authorized=False,resources=rows)
    primary=None
    try:
        for value in paths:
            row=dict(path=str(value),state='opening',handle=None);rows.append(row)
            evidence['peak']=max(evidence['peak'],len(rows))
            row['handle']=api.open(value,directory=value!=path);row['state']='held'
        if _path(path)!=before or fs._chain(path.parent)!=parents:raise ValueError('Archive path changed while pinning')
        yield evidence
        if _path(path)!=before or fs._chain(path.parent)!=parents:raise ValueError('Archive changed under origin pins')
        evidence['complete']=True
    except BaseException as error:primary=error;raise
    finally:
        for row in reversed(rows):
            if row['handle'] is None:
                evidence['complete']=False;evidence['state_uncertain']=True
                if primary is not None:primary.source_archive_retained_pins=evidence
                break  # An interrupted open is not proof of no live resource.
            try:
                if api.close(row['handle']) is not None:raise ValueError('Unknown source pin close result')
                row['state']='closed'
            except BaseException as error:
                row['state']='closure_unknown';evidence['complete']=False
                evidence['state_uncertain']=True
                if primary is None:primary=error
                else:primary.source_archive_close_error=error
                primary.source_archive_retained_pins=evidence
                break  # Unknown child closure cannot release its parent pins.
        evidence['closed']=all(row['state']=='closed' for row in rows)
        if primary is not None and sys.exception() is None:raise primary


def _require():
    if (type(ROOTS) is not frozenset or ROOTS is not _CONSTANTS[0]
            or type(MAX_BYTES) is not int or MAX_BYTES!=64*1024*1024
            or type(MAX_FILES) is not int or MAX_FILES!=1000
            or type(MAX_ENTRIES) is not int or MAX_ENTRIES!=10000
            or RESOURCE!=_CONSTANTS[1] or LOCAL is not _CONSTANTS[2] or END is not _CONSTANTS[3]
            or _FIXED is not _FIXED_ROOT[0]):
        raise ValueError('Original private source archive format/limits required')
    for name,function,code,defaults,keywords,closure,wrapped,wrapped_code in _FIXED:
        if (globals().get(name) is not function or function.__code__ is not code
                or function.__defaults__ is not defaults or function.__kwdefaults__ is not keywords
                or function.__closure__ is not closure or getattr(function,'__wrapped__',None) is not wrapped
                or wrapped is not None and wrapped.__code__ is not wrapped_code):
            raise ValueError('Original private source archive implementation required')


_CONSTANTS=(ROOTS,RESOURCE,LOCAL,END)
_FIXED=tuple((name,function,function.__code__,function.__defaults__,function.__kwdefaults__,function.__closure__,
    getattr(function,'__wrapped__',None),getattr(getattr(function,'__wrapped__',None),'__code__',None))
    for name in ('_name','parse_archive','_stamp','_path','read_archive','pin_archive','_require')
    for function in (globals()[name],))
_FIXED_ROOT=(_FIXED,)
