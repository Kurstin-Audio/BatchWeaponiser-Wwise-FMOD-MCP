"""Private Windows complete-tree IO, selected only by the private mode reader.

No sampling, cross-call cache, SDK, writes, weaker portable fallback, or authority.
File identity is joined to the owning directory's native enumeration. Full path
and FD stamps, complete bytes, membership and post-close original rechecks remain.
"""
import ctypes
from ctypes import wintypes
import hashlib
import os
from pathlib import Path
import struct
import sys
import threading
import inspect
import types
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor

from batchweaponiser.fmod import fmod_source_sync as fs
from batchweaponiser.fmod.fmod_exclusive_file import _Windows, _cross
from batchweaponiser.fmod.fmod_metadata_semantics import MAX_CONTENT_FILES, MAX_CONTENT_BYTES
from batchweaponiser.fmod.fmod_core import retain_failure_details
from batchweaponiser.fmod import fmod_metadata_native_symbols as metadata_symbols
from batchweaponiser.fmod import fmod_metadata_path_scope as path_scopes

_METADATA_REQUIRE = (metadata_symbols.require, metadata_symbols.require.__code__)
_PATH_API = tuple((name, getattr(path_scopes, name), getattr(path_scopes, name).__code__)
    for name in ('implementation', 'checked', 'bind', 'chain', 'root', 'resources', 'register', 'directory'))
_PATH_API_IDENTITY = (_PATH_API,)
_PATH_SCOPE_MODULE = (path_scopes,)


def _path_call(name, *args):
    if _PATH_API is not _PATH_API_IDENTITY[0]: raise ValueError('Original private path API table changed')
    if path_scopes is not _PATH_SCOPE_MODULE[0] or type(path_scopes) is not types.ModuleType:
        raise ValueError('Original private path module changed')
    fields = types.ModuleType.__getattribute__(path_scopes, '__dict__')
    key, check, code = _PATH_API[0]
    if key != 'implementation' or fields.get(key) is not check or check.__code__ is not code:
        raise ValueError('Original private path implementation entry changed')
    check()
    for key, function, code in _PATH_API:
        if key == name:
            if fields.get(key) is not function or function.__code__ is not code:
                raise ValueError('Original private path API changed')
            return function(*args)
    raise ValueError('Unknown private path API')


def _path_root(value, scope):
    if scope is None: return fs._root(value)
    function, code = _PATH_CALL_ENTRY
    if _path_call is not function or function.__code__ is not code: raise ValueError('Original private path entry changed')
    return function('root', scope, value)


def _path_chain(path, scope):
    if scope is None: return fs._chain(path)
    function, code = _PATH_CALL_ENTRY
    if _path_call is not function or function.__code__ is not code: raise ValueError('Original private path entry changed')
    return function('chain', scope, path)


_PATH_CALL_ENTRY = (_path_call, _path_call.__code__)


def _require_metadata_symbols(kernel):
    function, code = _METADATA_REQUIRE
    if metadata_symbols.require is not function or function.__code__ is not code:
        raise ValueError('Original private Metadata native verifier changed')
    function(kernel)


def _batch_capture_type(binding=None):
    from batchweaponiser.fmod import fmod_private_metadata_batch as batch
    entry=batch._CONTENT_TYPE_ENTRY;root=batch._CONTENT_CLASS_BINDING
    if binding is not None and (type(binding) is not tuple or len(binding)!=3
            or entry is not binding[1] or root is not binding[2]):
        raise ValueError('Original content batch roots changed')
    function,code=entry
    if batch.content_capture_class is not function or function.__code__ is not code:
        raise ValueError('Original private content batch entry changed')
    cls=function()
    if binding is None:return (cls,entry,root)
    if cls is not binding[0]:raise ValueError('Original content batch class changed')
    return cls

MAX_RESOURCES=32
_BUFFER_BYTES=64*1024


def _directory_chain_identity(identity,basic):
    """CPython 3.12 Windows directory stat identity, no timestamp elision change.

    Matches fs._chain's dev/inode/mode/nlink. Name/reparse ownership is proved
    by original path-to-handle joins, non-delete pins, and fresh root lookup.
    All original full path checks still run after every pin has closed.
    """
    if sys.implementation.name!='cpython' or sys.version_info[:2]!=(3,12) or sys.byteorder!='little':
        raise ValueError('Handle-chain proof requires the qualified CPython 3.12 Windows stat mapping')
    if not basic[6] or basic[3]&0x400 or not basic[3]&0x10 or basic[5]<1:
        raise ValueError('Unknown native namespace directory identity')
    mode=0o40000|0o111|(0o444 if basic[3]&1 else 0o666)
    return tuple(str(value) for value in (identity[0],int.from_bytes(identity[1],'little'),mode,basic[5]))


class _Basic(ctypes.Structure):
    _fields_=[('creation',ctypes.c_int64),('access',ctypes.c_int64),
        ('write',ctypes.c_int64),('change',ctypes.c_int64),('attributes',wintypes.DWORD)]


class _Standard(ctypes.Structure):
    _fields_=[('allocation',ctypes.c_int64),('size',ctypes.c_int64),('links',wintypes.DWORD),
        ('deleted',ctypes.c_ubyte),('directory',ctypes.c_ubyte)]


class _Id(ctypes.Structure):
    _fields_=[('volume',ctypes.c_uint64),('identifier',ctypes.c_ubyte*16)]


class _IoStatus(ctypes.Structure):
    _fields_=[('status_or_pointer',ctypes.c_void_p),('returned_bytes',ctypes.c_size_t)]


class _FileAllPrefix(ctypes.Structure):
    _fields_=[('basic',_Basic),('standard',_Standard)]


def _saved_file_symbols():
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    ntdll=ctypes.WinDLL('ntdll')
    rows=(
        (kernel['ReadFile'],(wintypes.HANDLE,ctypes.c_void_p,wintypes.DWORD,
                              ctypes.POINTER(wintypes.DWORD),ctypes.c_void_p),wintypes.BOOL),
        (ntdll['NtQueryInformationFile'],(wintypes.HANDLE,ctypes.POINTER(_IoStatus),
                                         ctypes.c_void_p,wintypes.ULONG,wintypes.ULONG),wintypes.LONG),
    )
    for function,args,result in rows:
        function.argtypes=list(args);function.restype=result
    return rows


_SAVED_FILE_SYMBOLS=_saved_file_symbols() if os.name=='nt' else ()
_ORIGINAL_SAVED_FILE_SYMBOLS=(_SAVED_FILE_SYMBOLS,)


class _SavedHandle:
    """Synchronous input from the same handle checked for identity and EOF."""

    def __init__(self):
        self.thread=threading.current_thread()
        self.information=ctypes.create_string_buffer(128*1024)
        self.status=_IoStatus()

    def symbol(self,index):
        if (self.thread is not threading.current_thread()
                or _SAVED_FILE_SYMBOLS is not _ORIGINAL_SAVED_FILE_SYMBOLS[0]):
            raise ValueError('Original saved Metadata worker binding changed')
        function,args,result=_SAVED_FILE_SYMBOLS[index]
        if tuple(function.argtypes)!=args or function.restype is not result:
            raise ValueError('Original saved Metadata native signature changed')
        return function

    def info(self,api,handle):
        identity=api.query(handle,18,_Id())
        # FileAllInformation combines the same FileBasic / FileStandard
        # fields. FileIdInfo is still a separate full 128-bit query.
        self.status.returned_bytes=0
        result=self.symbol(1)(handle,ctypes.byref(self.status),self.information,len(self.information),18)
        if result!=0 or not ctypes.sizeof(_FileAllPrefix)<=self.status.returned_bytes<=len(self.information):
            # The original complete and checked queries remain available for
            # volumes that cannot return FileAllInformation.
            if result in (-1073741821,-1073741637):  # INVALID_INFO_CLASS / NOT_SUPPORTED
                return api.info(handle)
            raise ValueError('Saved Metadata native information was incomplete: '+str(result))
        head=_FileAllPrefix.from_buffer(self.information)
        basic,standard=head.basic,head.standard
        if basic.attributes&0x400 or standard.deleted:
            raise ValueError('Reparse/delete-pending saved Metadata refused')
        return (int(identity.volume),bytes(identity.identifier)),(
            basic.creation,basic.write,basic.change,int(basic.attributes),0 if standard.directory else standard.size,
            int(standard.links),bool(standard.directory))

    def read(self,handle,size):
        result=wintypes.DWORD()
        data=ctypes.create_string_buffer(size)
        if not self.symbol(0)(handle,data,size,ctypes.byref(result),None):
            raise ctypes.WinError(ctypes.get_last_error())
        if result.value>size:
            raise ValueError('Saved Metadata read exceeded its original byte reservation')
        return data.raw[:result.value]

    @staticmethod
    def match_path(identity,basic,path_stamp):
        volume,inode,mode,size,mtime,_,links=map(int,path_stamp)
        native_mode=0o100000|(0o444 if basic[3]&1 else 0o666)
        native_mtime=(basic[1]-116444736000000000)*100
        return ((volume,inode)==(identity[0],int.from_bytes(identity[1],'little'))
                and (mode,size,mtime,links)==(native_mode,basic[4],native_mtime,basic[5]))


def _entries(raw):
    """FILE_ID_EXTD_DIR_INFO, byte offsets/UTF-16 units, not Python len(text)."""
    if type(raw) is not bytes or len(raw)!=_BUFFER_BYTES:raise ValueError('Exact native directory buffer required')
    result=[];offset=0
    while True:
        if offset+88>len(raw):raise ValueError('Incomplete native directory record')
        step,_index,creation,_access,write,change,size,_allocation,attributes,length,_ea,_tag=struct.unpack_from('<IIqqqqqqIIII',raw,offset)
        end=offset+88+length
        if not length or length%2 or end>len(raw):raise ValueError('Incomplete native UTF-16 filename')
        name=raw[offset+88:end].decode('utf-16-le',errors='surrogatepass')
        if name not in ('.','..'):
            if any(char in name for char in ('\x00','/','\\',':')) or name in ('','.', '..'):
                raise ValueError('Native entry is not one exact child name')
            identifier=raw[offset+72:offset+88]
            if not any(identifier) or attributes&0x400:raise ValueError('Unknown/reparse native entry refused')
            result.append((name,(creation,write,change,attributes,size,identifier)))
        if step==0:return result
        if step%8 or step<88+length or offset+step+88>len(raw):raise ValueError('Unknown native directory continuation')
        offset+=step


class _Api:
    def __init__(self):
        self.windows=_Windows();self.kernel=self.windows.kernel
        self.kernel.GetFileInformationByHandleEx.argtypes=[wintypes.HANDLE,ctypes.c_int,ctypes.c_void_p,wintypes.DWORD]
        self.kernel.GetFileInformationByHandleEx.restype=wintypes.BOOL

    def query(self,handle,kind,value):
        if not self.kernel.GetFileInformationByHandleEx(handle,kind,ctypes.byref(value),ctypes.sizeof(value)):
            raise ctypes.WinError(ctypes.get_last_error())
        return value

    def info(self,handle):
        identity=self.query(handle,18,_Id());basic=self.query(handle,0,_Basic());standard=self.query(handle,1,_Standard())
        if basic.attributes&0x400 or standard.deleted:raise ValueError('Reparse/delete-pending native object refused')
        return (int(identity.volume),bytes(identity.identifier)),(
            basic.creation,basic.write,basic.change,int(basic.attributes),0 if standard.directory else standard.size,
            int(standard.links),bool(standard.directory))

    def listing(self,handle,budget):
        result={};first=True;calls=0
        while True:
            calls+=1
            if calls>MAX_CONTENT_FILES+2:raise ValueError('Native enumeration did not terminate')
            buffer=ctypes.create_string_buffer(_BUFFER_BYTES)
            okay=self.listing_query(handle,20 if first else 19,buffer)
            if not okay:
                error=ctypes.get_last_error()
                if error==18:return result  # Only ERROR_NO_MORE_FILES proves completion.
                raise ctypes.WinError(error)
            rows=_entries(buffer.raw)
            if not rows and not first:raise ValueError('Native enumeration did not progress')
            first=False
            for name,row in rows:
                budget['entries']-=1
                if budget['entries']<0 or name in result:raise ValueError('Native member budget/uniqueness changed')
                result[name]=row

    def listing_query(self,handle,kind,buffer):
        return self.kernel.GetFileInformationByHandleEx(handle,kind,buffer,_BUFFER_BYTES)

    def file(self,path):
        # Preserve original Metadata reader sharing: Studio may serialize/replace
        # files. This is NOT a source immutability pin or a write capability.
        handle=self.kernel.CreateFileW(str(path),0x80000000,7,None,3,0x00200000|0x08000000,None)
        if handle==ctypes.c_void_p(-1).value:raise ctypes.WinError(ctypes.get_last_error())
        return handle


class _MetadataApi(_Api):
    """Same parsers and physical calls, fixed private symbols at every use."""
    def __init__(self):
        self.windows=metadata_symbols.MetadataWindows();self.kernel=self.windows.kernel
        _require_metadata_symbols(self.kernel)

    def query(self,handle,kind,value):
        _require_metadata_symbols(self.kernel)
        return _Api.query(self,handle,kind,value)

    def listing_query(self,handle,kind,buffer):
        _require_metadata_symbols(self.kernel)
        return _Api.listing_query(self,handle,kind,buffer)

    def file(self,path):
        _require_metadata_symbols(self.kernel)
        return _Api.file(self,path)


class NativeTreeReadError(ValueError):
    pass


class _Capture:
    def __init__(self,root,max_entries,max_bytes,keep_content=True,namespace=None,_path_scope=None,
                 *,_parallel_saved=False):
        if _path_scope is not None: _path_call('bind', _path_scope)
        if (type(_parallel_saved) is not bool or _parallel_saved and
                (_path_scope is None or namespace is not None or root != _path_scope.root/'Metadata'
                 or keep_content is not True)):
            raise ValueError('Parallel capture requires the original scoped saved Metadata layer')
        factory=inspect.getattr_static(type(self),'_api_factory_binding')
        if (type(factory) is not tuple or len(factory)!=2 or type(factory[0]) is not types.FunctionType
                or inspect.getattr_static(self,'_make_api') is not factory[0] or factory[0].__code__ is not factory[1]):
            raise ValueError('Original fixed native API factory required')
        self.root=root;self.entries=max_entries;self.bytes=max_bytes;self.api=factory[0](self)
        self.namespace=namespace;self._original_namespace=namespace
        self._path_scope=_path_scope;self._original_path_scope=_path_scope
        self._saved_selection=(_parallel_saved,);self._original_saved_selection=self._saved_selection
        self._saved_workers=None
        self.keep_content=keep_content;self._original_keep=keep_content
        self.pid=os.getpid();self.thread=threading.get_ident();self.thread_object=threading.current_thread()
        self.resources=[];self.active=0;self.peak=0;self.attempted=False;self.failed=False
        self.raw_errors=[];self.files={};self.content={};self.directories={};self.names=set()
        self.directory_ids=set();self.chain=None;self.implementation=self._implementation()
        if _path_scope is not None: _path_call('register', _path_scope, self)

    @staticmethod
    def _implementation():
        import msvcrt
        transfer=msvcrt.open_osfhandle
        return tuple((function,function.__code__) for function in
            (_entries,_directory_chain_identity,_require_metadata_symbols,_batch_capture_type,_path_call,_path_root,_path_chain,
             metadata_symbols.require,metadata_symbols.MetadataWindows.__init__,metadata_symbols.MetadataWindows.check,
             metadata_symbols.MetadataWindows.require_fixed_drive,metadata_symbols.MetadataWindows.open,
             metadata_symbols.MetadataWindows.close,_MetadataApi.__init__,_MetadataApi.query,
             _MetadataApi.listing_query,_MetadataApi.file,
             _Api.__init__,_Api.query,_Api.info,_Api.listing,_Api.listing_query,_Api.file,
             _Capture.__init__,_Capture._make_api,_Capture.guard,_Capture.open,
             _Capture.close,_Capture.file,_Capture.read_block,_Capture.directory,_Capture.relative,_Capture.run,_Capture.evidence,_Capture._implementation,
             _Capture.saved_files,_Capture.recheck_complete,_saved_worker,
             ThreadPoolExecutor.submit,ThreadPoolExecutor.shutdown,
             _SavedHandle.__init__,_SavedHandle.symbol,_SavedHandle.info,_SavedHandle.read,_SavedHandle.match_path,
             _ContentRound.__init__,_ContentRound.pin,_ContentRound.check,_ContentRound.close,_ContentRound.run,
             _Windows.open,_Windows.close,_Windows.require_fixed_drive,fs._root,fs._plain,fs._chain,fs._stamp,
             fs._recheck_tree,fs._hash,fs._key,fs.normalize_asset_subdir,_cross))+(os.read,os.close,os.fstat,
             MAX_RESOURCES,MAX_CONTENT_FILES,MAX_CONTENT_BYTES,_BUFFER_BYTES,ThreadPoolExecutor,
             id(_SAVED_FILE_SYMBOLS),id(_ORIGINAL_SAVED_FILE_SYMBOLS),
             (transfer,getattr(transfer,'__code__',None)),
             ('metadata_symbol_roots',id(metadata_symbols._KERNEL),id(metadata_symbols._ROOTS),
              id(metadata_symbols._ROOTS_IDENTITY),id(metadata_symbols._FUNCTIONS),
              id(metadata_symbols._FUNCTIONS_IDENTITY),id(metadata_symbols._CLASS_FIELDS),
              id(metadata_symbols._CLASS_FIELDS_IDENTITY),id(_METADATA_REQUIRE)),
             ('metadata_path_api',id(_PATH_API),id(_PATH_API_IDENTITY),id(_PATH_SCOPE_MODULE),id(_PATH_CALL_ENTRY)))

    def guard(self):
        if (self.failed or self.pid!=os.getpid() or self.thread!=threading.get_ident()
                or self.thread_object is not threading.current_thread() or self.implementation!=self._implementation()
                or self.keep_content is not self._original_keep or self.namespace is not self._original_namespace
                or self._path_scope is not self._original_path_scope
                or self._saved_selection is not self._original_saved_selection
                or 'relative' in self.__dict__ or '_make_api' in self.__dict__):
            self.failed=True;raise ValueError('Native read process/thread/implementation changed')
        if self.namespace is not None:
            if type(self.namespace) is not _ContentRound or self.namespace.owner is self:
                raise ValueError('Only the owning complete-content namespace round may join')
            if self.namespace.owner._path_scope is not self._path_scope:
                raise ValueError('Mixed Metadata path scopes cannot join')
            self.namespace.owner.guard()

    def _make_api(self):
        # No per-capture DLL/CFuncPtr cycles. Only symbols are process-shared;
        # every resource, byte pass, ownership check and close stays per read.
        return _MetadataApi()

    def open(self,path,directory):
        self.guard()
        outer=0 if self.namespace is None else self.namespace.owner.active
        extra=0 if self._path_scope is None else _path_call('resources',self._path_scope)
        if self.active+outer+extra>=MAX_RESOURCES:raise ValueError('Native read resource bound exceeded')
        row=dict(path=str(path),kind='directory' if directory else 'file',handle=None,descriptor=None,
            descriptor_state='not_started',state='opening',close_attempts=0,error=None,
            partial=[],read_bytes=0,read_sha256=None)
        self.resources.append(row);self.active+=1;self.peak=max(self.peak,self.active)
        # An interrupted allocation remains explicitly uncertain, not forgotten.
        row['handle']=self.api.windows.open(path,directory=True) if directory else self.api.file(path)
        row['state']='held';return row

    def relative(self,path):
        # Pure key construction only. Source may specialize this without
        # replacing ANY path/handle/byte/membership validation below.
        # Traversal constructs exact children from the already-validated root.
        # Avoid Path.relative_to rebuilding/comparing every ancestor for each
        # key. Non-exact lexical prefixes retain the original pathlib behavior
        # (including Windows case rules); this is NEVER an identity proof.
        if type(path) is type(Path()) and type(self.root) is type(path):
            parts=path.parts;prefix=self.root.parts;size=len(prefix)
            if parts[:size]==prefix:return '/'.join(parts[size:])
        return '' if path==self.root else path.relative_to(self.root).as_posix()

    def close(self,row):
        if row['close_attempts'] or row['state'] not in ('held','opening'):
            raise ValueError('Unknown native close cannot retry')
        if row['kind']=='directory':
            if self._saved_workers is not None:
                self.failed=True
                raise ValueError('Unresolved saved Metadata workers retain ancestor directory pins')
            # Acquisition order is parent-before-child. A failed/unknown child
            # close must not silently discard the parent's namespace pin.
            position=next((index for index,value in enumerate(self.resources) if value is row),None)
            if position is None or any(value['state']!='closed' for value in self.resources[position+1:]):
                error=ValueError('Unresolved native child resources retain ancestor directory pins')
                self.failed=True;self.raw_errors.append(error)
                raise error  # No physical close attempt; original held row remains.
        row.update(close_attempts=1,state='closure_unknown')
        try:
            if row['handle'] is None:raise ValueError('Native acquisition outcome unknown')
            if row['descriptor_state']!='not_started':
                # A signal/exception can arrive AFTER CRT accepted the handle
                # but BEFORE its descriptor was assigned. Never raw-close that
                # possibly transferred handle or invent successful closure.
                if type(row['descriptor']) is not int or row['descriptor']<0:
                    row['descriptor_state']='transfer_unknown'
                    raise ValueError('Native descriptor ownership transfer outcome unknown')
                row['descriptor_state']='closure_unknown'
                result=os.close(row['descriptor'])
                if result is None:row['descriptor_state']='closed'
            else:
                if row['descriptor'] is not None:raise ValueError('Unexpected native descriptor ownership')
                result=self.api.windows.close(row['handle'])
            if result is not None:raise ValueError('Unknown native close result')
        except BaseException as error:
            row['error']=error;self.raw_errors.append(error);self.failed=True;raise
        else:row['state']='closed';self.active-=1

    def read_block(self,row,size,file_size,count):
        """Original physical read; private candidates may share a global debit."""
        return os.read(row['descriptor'],size)

    def file(self,path,expected,volume,*,_saved_handle=None):
        self.guard();before=fs._stamp(fs._plain(path,directory=False));row=self.open(path,False)
        import msvcrt
        primary=None
        try:
            if _saved_handle is not None and type(_saved_handle) is not _SavedHandle:
                raise ValueError('Exact saved Metadata same-handle reader required')
            def info():
                return self.api.info(row['handle']) if _saved_handle is None else _saved_handle.info(self.api,row['handle'])
            identity,basic=info()
            # Directory enumeration can contain older timestamps/sizes. It
            # proves WHICH object to open, not that its cached fields are live.
            # Fresh path/FD stamps and direct handle information below/after
            # the complete read check ALL metadata, independently of that cache.
            if (identity!=(volume,expected[-1])
                    or basic[5]!=1 or basic[6] or basic[4]>self.bytes):
                raise ValueError('Opened file differs from exact enumerated native object/budget')
            if _saved_handle is None:
                row['descriptor_state']='transfer_started'
                row['descriptor']=msvcrt.open_osfhandle(row['handle'],os.O_RDONLY|os.O_BINARY|os.O_NOINHERIT)
                if type(row['descriptor']) is not int or row['descriptor']<0:
                    raise ValueError('Native descriptor transfer returned an unknown result')
                row['descriptor_state']='owned'
                opened=fs._stamp(os.fstat(row['descriptor']))
                if _cross(opened)!=_cross(before):raise ValueError('Path/descriptor native file identity differs')
            elif not _saved_handle.match_path(identity,basic,before):
                raise ValueError('Saved Metadata path and native handle differ')
            count=0;digest=hashlib.sha256()
            while True:
                size=min(1024*1024,basic[4]-count+1)
                block=(self.read_block(row,size,basic[4],count) if _saved_handle is None else
                       _saved_handle.read(row['handle'],size))
                if not block:break
                if self.keep_content:row['partial'].append(block)
                count+=len(block);self.bytes-=len(block);digest.update(block)
                row['read_bytes']=count;row['read_sha256']=digest.hexdigest()
                if count>basic[4] or self.bytes<0:raise ValueError('Native file grew beyond complete read bound')
            if (count!=basic[4] or info()!=(identity,basic)
                    or _saved_handle is None and fs._stamp(os.fstat(row['descriptor']))!=opened):
                raise ValueError('Native file changed during full byte read')
            relative=self.relative(path)
            self.files[relative]=dict(size=count,sha256=digest.hexdigest(),identity=list(before))
            if self.keep_content:self.content[relative]=b''.join(row['partial'])
            row['partial']=[]
        except BaseException as error:primary=error;raise
        finally:
            try:self.close(row)
            except BaseException as cleanup:
                if primary is None:raise
                primary.native_file_cleanup_error=cleanup
        if fs._stamp(fs._plain(path,directory=False))!=before:raise ValueError('Native file changed after descriptor close')

    def saved_files(self, jobs, volume):
        if not jobs:
            return
        self.guard()
        # The original parent pins remain owned by this thread. The whole
        # group reserves at most four independent file slots. Reserve each
        # enumerated byte length plus its overflow sentinel before starting
        # threads, so concurrent reads cannot exceed the original byte bound.
        available = MAX_RESOURCES - self.active - _path_call('resources', self._path_scope)
        reserved = sum(entry[4] + 1 for _,entry in jobs)
        workers = min(4, available)
        if len(jobs)<128 or workers<2 or reserved>self.bytes or any(entry[4]<0 for _,entry in jobs):
            for path,entry in jobs:
                self.file(path,entry,volume)
            return
        if self._saved_workers is not None:
            raise ValueError('Saved Metadata worker ownership cannot nest')
        groups = [jobs[index::workers] for index in range(workers)]
        children = [None] * workers
        primary = None
        joined = False
        pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix='fmod-saved-metadata')
        self._saved_workers = children
        self.peak=max(self.peak,self.active+workers)
        try:
            futures = [pool.submit(_saved_worker,self.root,group,volume,children,i)
                       for i,group in enumerate(groups)]
            for future in futures:
                try:
                    future.result()
                except BaseException as error:
                    if primary is None: primary = error
                    else: self.raw_errors.append(error)
        except BaseException as error:
            if primary is None: primary = error
            else: self.raw_errors.append(error)
        finally:
            try:
                joined = pool.shutdown(wait=True,cancel_futures=True) is None
            except BaseException as error:
                if primary is None: primary = error
                else: self.raw_errors.append(error)
        if not joined or any(child is not None and (child.active or any(
                row['state']!='closed' for row in child.resources)) for child in children):
            raise primary or ValueError('Saved Metadata worker or file closure uncertain')
        self._saved_workers = None
        for child in children:
            if child is None: continue
            self.resources.extend(child.resources)
            self.files.update(child.files)
            self.content.update(child.content)
        if primary is not None:
            raise primary
        if sum(len(child.files) for child in children if child is not None)!=len(jobs):
            raise ValueError('Complete saved Metadata worker results required')
        self.bytes-=sum(entry[4] for _,entry in jobs)
        self.guard()
        _path_call('checked',self._path_scope)

    def directory(self,path,expected=None,volume=None):
        self.guard();before=fs._stamp(fs._plain(path,directory=True));row=self.open(path,True)
        primary=None
        try:
            identity,basic=self.api.info(row['handle'])
            if (not basic[6] or identity in self.directory_ids or
                    (expected is not None and identity!=(volume,expected[-1]))):
                raise ValueError('Directory ownership/cycle/native identity differs: '+repr(dict(
                    expected=(volume,expected),observed=(identity,basic),seen=identity in self.directory_ids)))
            self.directory_ids.add(identity)
            relative=self.relative(path)
            self.directories[relative]=list(before)
            budget={'entries':self.entries};children=self.api.listing(row['handle'],budget);self.entries=budget['entries']
            jobs=[]
            for name,entry in sorted(children.items()):
                child=path/name;relative=self.relative(child);key=fs._key(relative)
                if key in self.names:raise ValueError('Native tree case/Unicode collision')
                self.names.add(key)
                if entry[3]&0x10:
                    if jobs:
                        self.saved_files(jobs,identity[0]);jobs=[]
                    fs.normalize_asset_subdir(relative);self.directory(child,entry,identity[0])
                elif self._saved_selection[0]:jobs.append((child,entry))
                else:self.file(child,entry,identity[0])
            if jobs:self.saved_files(jobs,identity[0])
            after=self.api.listing(row['handle'],{'entries':MAX_CONTENT_FILES})
            def membership(values):return {name:(entry[3]&0x10,entry[-1]) for name,entry in values.items()}
            if (membership(after)!=membership(children)
                    or self.api.info(row['handle'])!=(identity,basic)
                    or fs._stamp(fs._plain(path,directory=True))!=before):
                raise ValueError('Native directory changed during complete capture')
        except BaseException as error:primary=error;raise
        finally:
            try:self.close(row)
            except BaseException as cleanup:
                if primary is None:raise
                primary.native_directory_cleanup_error=cleanup

    def evidence(self):
        return dict(complete=False,peak_resources=self.peak,remaining_resources=self.active,
            state_uncertain=bool(self._saved_workers is not None or self.active or any(row['state']!='closed' for row in self.resources)),
            **({} if self._saved_workers is None else {'saved_worker_evidence': [
                None if child is None else child.evidence() for child in self._saved_workers]}),
            resources=[dict(path=row['path'],kind=row['kind'],handle=row['handle'],descriptor=row['descriptor'],
                descriptor_state=row['descriptor_state'],
                state=row['state'],close_attempts=row['close_attempts'],
                error=None if row['error'] is None else dict(type=type(row['error']).__name__,message=str(row['error'])),
                namespace_identity=None if 'namespace_identity' not in row else dict(
                    volume=str(row['namespace_identity'][0]),file_id_hex=row['namespace_identity'][1].hex()),
                raw_bytes_retained=self.keep_content,read_bytes=row['read_bytes'],read_sha256=row['read_sha256'],
                partial_hex=b''.join(row['partial']).hex()) for row in self.resources],
            observed_content_hex={path:raw.hex() for path,raw in self.content.items()},
            authoring_authorized=False,native_qualified=False,release_authorized=False)

    def recheck_complete(self,tree):
        if self._saved_selection[0]:
            fs._recheck_tree(tree,_parallel_plain_files=True)
        else:
            fs._recheck_tree(tree)

    def run(self):
        if self.attempted:raise ValueError('Native tree capture cannot replay')
        self.attempted=True;primary=None
        try:
            if self.namespace is None:
                self.chain=_path_chain(self.root,self._path_scope)
                parents=tuple(reversed(self.root.parents))
                if self._path_scope is not None:
                    parents=tuple(path for path in parents if self._path_scope.root in path.parents)
                for path in parents:self.open(path,True)
            else:self.namespace.check(self.root)
            self.directory(self.root)
        except BaseException as error:primary=error
        finally:
            for row in reversed(self.resources):
                if row['close_attempts']:continue
                try:self.close(row)
                except BaseException as cleanup:
                    if primary is None:primary=cleanup
                    elif cleanup is not primary:self.raw_errors.append(cleanup)
        try:
            if primary is not None:raise primary
            self.guard()
            if self.active or any(row['state']!='closed' for row in self.resources):raise ValueError('Incomplete native resource closure')
            tree=dict(root=str(self.root),files=dict(sorted(self.files.items())),
                directories=sorted(path for path in self.directories if path),
                directory_identities=dict(sorted(self.directories.items())))
            # Original complete path/membership recheck AFTER ALL native closes.
            # Late additions and close-callback mutations are not exempt.
            self.recheck_complete(tree)
            if self.namespace is not None:self.namespace.check(self.root)
            elif _path_root(str(self.root),self._path_scope)!=self.root or _path_chain(self.root,self._path_scope)!=self.chain:
                raise ValueError('Native root namespace changed after closure')
            return dict(tree={**tree,'tree_sha256':fs._hash(tree)},content=dict(self.content) if self.keep_content else None,
                peak_resources=self.peak,authoring_authorized=False,native_qualified=False,
                release_authorized=False,usable_for_apply=False)
        except BaseException as error:
            self.failed=True
            if all(value is not error for value in self.raw_errors):self.raw_errors.insert(0,error)
            error.native_tree_capture=self
            try:
                error.native_tree_failure=self.evidence()
                retain_failure_details(error,native_tree_failure=error.native_tree_failure)
            except BaseException as diagnostic:
                self.raw_errors.append(diagnostic);error.native_tree_diagnostic_error=diagnostic
            raise


def _saved_worker(root, group, volume, children, index):
    owner = _Capture(root, MAX_CONTENT_FILES, MAX_CONTENT_BYTES)
    children[index] = owner
    reader = _SavedHandle()
    for path,entry in group:
        owner.bytes=entry[4]
        if path.suffix.lower() in {'.xml','.bin'}:
            owner.file(path,entry,volume,_saved_handle=reader)
        else:
            owner.file(path,entry,volume)
        if owner.bytes!=0:
            raise ValueError('Saved Metadata file length changed from original native enumeration')


def read_private_native_tree(directory,*,max_entries=MAX_CONTENT_FILES,max_bytes=MAX_CONTENT_BYTES,
                             capture_content=True,_path_scope=None,_parallel_saved=False):
    """One complete scan only; caller still needs all original multi-pass checks."""
    if (type(max_entries) is not int or not 1<=max_entries<=MAX_CONTENT_FILES
            or type(max_bytes) is not int or not 1<=max_bytes<=MAX_CONTENT_BYTES or type(capture_content) is not bool):
        raise ValueError('Existing complete Metadata bounds required')
    kind=type(directory)
    if kind is not str and kind is not type(Path()):raise ValueError('Literal original root path required')
    path=Path(directory)
    if type(_parallel_saved) is not bool or _parallel_saved and _path_scope is None:
        raise ValueError('Parallel saved capture requires the original Metadata path scope')
    metadata_symbols.MetadataWindows().require_fixed_drive(path)
    root=_path_root(str(path),_path_scope)
    options={'_parallel_saved': True} if _parallel_saved else {}
    capture=(_Capture(root,max_entries,max_bytes,capture_content) if _path_scope is None else
        _Capture(root,max_entries,max_bytes,capture_content,_path_scope=_path_scope,**options))
    return capture.run()


def read_private_native_content(directory,*,_tree_evidence=None):
    """Same three complete byte/hash passes as the original content reader.

    Only middle-pass bytes are retained, like the original. No cross-call cache
    or reduced file/byte/hash/membership checks. Not integrated with any caller.
    """
    if _tree_evidence is not None and (type(_tree_evidence) is not dict or _tree_evidence):
        raise ValueError('Exact empty content tree evidence destination required')
    first=read_private_native_tree(directory,capture_content=False)
    captured=read_private_native_tree(directory)
    last=read_private_native_tree(directory,capture_content=False)
    if first['tree']!=captured['tree'] or first['tree']!=last['tree']:
        error=ValueError('Complete native Metadata changed across original three passes')
        retain_failure_details(error,native_content_failure=dict(complete=False,
            passes=[first['tree'],captured['tree'],last['tree']],
            captured_hex={path:raw.hex() for path,raw in captured['content'].items()},
            authoring_authorized=False,native_qualified=False,release_authorized=False))
        raise error
    if _tree_evidence is not None:
        if _tree_evidence:raise ValueError('Original empty content tree evidence destination changed')
        _tree_evidence.update(deepcopy(captured['tree']))
    return captured['content']


class _ContentRound:
    """One three-pass read; not an authority cache or reusable capability.

    Original full namespace validation at entry/after ALL closes, and fresh
    complete path-chain stamps at each scan boundary. Non-delete native pins
    cover every ancestor/root between those boundaries. Per-file/directory
    checks, three full byte reads, and each post-scan original tree recheck stay.
    """
    def __init__(self,root,*,handle_chain=False,_path_scope=None,_batch_files=False,_tree_evidence=None):
        if type(handle_chain) is not bool:raise ValueError('Literal private namespace proof policy required')
        if _tree_evidence is not None and (type(_tree_evidence) is not dict or _tree_evidence):
            raise ValueError('Exact empty content tree evidence destination required')
        self.tree_evidence=_tree_evidence;self._original_tree_evidence=_tree_evidence
        if type(_batch_files) is not bool or _batch_files and _path_scope is not None:
            raise ValueError('Exact unscoped private batch selection required')
        self.batch_files=_batch_files;self._original_batch_files=_batch_files
        self.batch_binding=_batch_capture_type() if _batch_files else None
        self._original_batch_binding=self.batch_binding
        self.capture_class=self.batch_binding[0] if _batch_files else _Capture
        self.root=root
        self.owner=(_Capture(root,MAX_CONTENT_FILES,MAX_CONTENT_BYTES,False) if _path_scope is None else
            _Capture(root,MAX_CONTENT_FILES,MAX_CONTENT_BYTES,False,_path_scope=_path_scope))
        self.handle_chain=handle_chain;self._original_handle_chain=handle_chain
        self.chain=None;self.attempted=False;self.closed=False;self.children=()

    def pin(self,path):
        before=fs._plain(path,directory=True)
        row=self.owner.open(path,True)
        identity,basic=self.owner.api.info(row['handle'])
        # This proof is usable only when Python's full path identity and native
        # FILE_ID_INFO agree exactly on this volume. An unsupported/truncated
        # representation fails closed, never a guessed low-64-bit match.
        expected=(int(before.st_dev),int(before.st_ino).to_bytes(16,'little'))
        after=fs._stamp(fs._plain(path,directory=True));stamp=fs._stamp(before)
        if (identity!=expected or not basic[6] or after[:3]+after[6:]!=stamp[:3]+stamp[6:]):
            raise ValueError('Pinned namespace handle does not own the original path identity')
        row['namespace_identity']=identity

    def check(self,root):
        self.owner.guard()
        if (self.tree_evidence is not self._original_tree_evidence
                or self.tree_evidence is not None and (type(self.tree_evidence) is not dict or self.tree_evidence)):
            raise ValueError('Original empty content tree evidence destination changed')
        scope=self.owner._path_scope
        prefix=[] if scope is None else _path_call('chain',scope,scope.root)
        expected_resources=len(self.root.parents)+1-len(prefix)
        if (self.closed or root!=self.root or self.chain is None or self.handle_chain is not self._original_handle_chain
                or self.batch_files is not self._original_batch_files
                or self.batch_binding is not self._original_batch_binding
                or self.capture_class is not (_batch_capture_type(self.batch_binding) if self.batch_files else _Capture)
                or any(row['state']!='held' for row in self.owner.resources)
                or len(self.owner.resources)!=expected_resources):
            raise ValueError('Complete-content pinned namespace changed')
        if not self.handle_chain and fs._chain(root)!=self.chain:
            raise ValueError('Complete-content pinned namespace changed')
        observed=list(prefix)
        for row in self.owner.resources:
            identity,basic=self.owner.api.info(row['handle'])
            if identity!=row['namespace_identity'] or not basic[6]:
                raise ValueError('Complete-content native namespace handle changed')
            if self.handle_chain:observed.append((row['path'],_directory_chain_identity(identity,basic)))
        if self.handle_chain:
            # Existing handles deny rename/delete for EVERY ancestor. Re-query
            # all original identity/mode/link fields, not a cached permission.
            # Fresh root path identity also rejects a changed drive namespace.
            path=fs._stamp(fs._plain(root,directory=True))
            if observed!=self.chain or (str(root),path[:3]+path[6:])!=self.chain[-1]:
                raise ValueError('Original complete handle/path namespace chain changed')

    def close(self):
        cls=_batch_capture_type(self.batch_binding) if self.batch_files else _Capture
        if (self.batch_files is not self._original_batch_files or self.batch_binding is not self._original_batch_binding
                or self.capture_class is not cls
                or type(self.children) is not tuple or len(self.children)>3
                or any(type(child) is not cls or child.namespace is not self or child.active
                    or any(row['state']!='closed' for row in child.resources) for child in self.children)):
            error=ValueError('Unresolved content child resources retain namespace ancestor pins')
            self.owner.failed=True;self.owner.raw_errors.append(error)
            raise error
        self.closed=True;primary=None
        for row in reversed(self.owner.resources):
            if row['close_attempts']:continue
            try:self.owner.close(row)
            except BaseException as error:
                if primary is None:primary=error
        if primary is not None:raise primary

    def run(self):
        if self.attempted:raise ValueError('Complete-content namespace round cannot replay')
        self.attempted=True;primary=None;passes=[]
        try:
            self.chain=_path_chain(self.root,self.owner._path_scope)
            scope=self.owner._path_scope
            paths=(*reversed(self.root.parents),self.root)
            if scope is not None:
                # The same exact outer proof already denies rename/delete of
                # these ancestors. Pin only the suffix; check() still queries
                # EVERY original field for the complete combined chain.
                paths=tuple(path for path in paths if scope.root in path.parents)
            for path in paths:self.pin(path)
            self.check(self.root)
            for keep in (False,True,False):
                if self.batch_files:
                    capture=self.capture_class(self.root,MAX_CONTENT_FILES,MAX_CONTENT_BYTES,keep,
                        namespace=self,_reuse_worker_api=True)
                else:capture=(_Capture(self.root,MAX_CONTENT_FILES,MAX_CONTENT_BYTES,keep,namespace=self)
                    if self.owner._path_scope is None else _Capture(self.root,MAX_CONTENT_FILES,MAX_CONTENT_BYTES,
                        keep,namespace=self,_path_scope=self.owner._path_scope))
                self.children+=(capture,)  # Register BEFORE run can fail/lose a close outcome.
                if self.batch_files:
                    try:
                        passes.append(capture.run())
                        capture.session.release_closed_owner()
                    except BaseException as error:
                        error.metadata_batch_capture=capture
                        try:retain_failure_details(error,metadata_batch_failure=capture.session.evidence())
                        except BaseException as diagnostic:error.metadata_batch_diagnostic_error=diagnostic
                        raise
                else:passes.append(capture.run())
            if passes[0]['tree']!=passes[1]['tree'] or passes[0]['tree']!=passes[2]['tree']:
                raise ValueError('Complete pinned Metadata changed across original three passes')
            self.check(self.root)
        except BaseException as error:primary=error
        finally:
            try:self.close()
            except BaseException as error:
                if primary is None:primary=error
                else:primary.native_content_cleanup_error=error
        try:
            if primary is not None:raise primary
            self.owner.guard()
            if self.owner.active or any(row['state']!='closed' for row in self.owner.resources):
                raise ValueError('Complete-content namespace closure uncertain')
            # No success may escape a close callback or a namespace mutation.
            fs._recheck_tree(passes[-1]['tree'])
            if (_path_root(str(self.root),self.owner._path_scope)!=self.root
                    or _path_chain(self.root,self.owner._path_scope)!=self.chain):
                raise ValueError('Complete-content namespace changed after final close')
            if (self.batch_files is not self._original_batch_files or self.batch_binding is not self._original_batch_binding
                    or self.capture_class is not (_batch_capture_type(self.batch_binding) if self.batch_files else _Capture)):
                raise ValueError('Complete-content capture selection changed after final close')
            if (self.tree_evidence is not self._original_tree_evidence
                    or self.tree_evidence is not None and (type(self.tree_evidence) is not dict or self.tree_evidence)):
                raise ValueError('Original empty content tree evidence destination changed after close')
            if self.tree_evidence is not None:
                # Same observed tree as the returned middle-pass bytes, AFTER
                # all three trees agree and all original late/close checks.
                # Copy mutable containers; no cross-call observation cache.
                self.tree_evidence.update(deepcopy(passes[1]['tree']))
            self.children=()  # All resources/late checks succeeded; no GC-dependent child cycle.
            return passes[1]['content']
        except BaseException as error:
            error.native_content_round=self
            if all(value is not error for value in self.owner.raw_errors):self.owner.raw_errors.insert(0,error)
            try:
                retain_failure_details(error,native_content_round_failure=dict(
                    complete=False,state_uncertain=bool(self.owner.active or any(child.active for child in self.children)),
                    namespace=self.owner.evidence(),
                    passes=[row['tree'] for row in passes],
                    captured_hex={} if len(passes)<2 else {path:raw.hex() for path,raw in passes[1]['content'].items()},
                    authoring_authorized=False,native_qualified=False,release_authorized=False))
            except BaseException as diagnostic:
                self.owner.raw_errors.append(diagnostic);error.native_content_round_diagnostic_error=diagnostic
            raise


def read_private_pinned_content(directory,*,_tree_evidence=None):
    """Private mode content IO; no shared reader or authority-check replacement."""
    if type(directory) is not str and type(directory) is not type(Path()):
        raise ValueError('Literal original root path required')
    if _tree_evidence is not None and (type(_tree_evidence) is not dict or _tree_evidence):
        raise ValueError('Exact empty content tree evidence destination required')
    path=Path(directory);metadata_symbols.MetadataWindows().require_fixed_drive(path)
    return (_ContentRound(fs._root(str(path))) if _tree_evidence is None else
        _ContentRound(fs._root(str(path)),_tree_evidence=_tree_evidence)).run()


def read_private_handle_content(directory,*,_path_scope=None,_batch_files=False,_tree_evidence=None):
    """Explicit candidate only: held native chain instead of repeated path walk.

    Same three full byte passes, original post-scan and post-ALL-close rechecks,
    no permission cache, portable fallback, source integration or authority.
    """
    if type(_batch_files) is not bool or _batch_files and _path_scope is not None:
        raise ValueError('Exact unscoped private batch selection required')
    if _tree_evidence is not None and (type(_tree_evidence) is not dict or _tree_evidence):
        raise ValueError('Exact empty content tree evidence destination required')
    if type(directory) is not str and type(directory) is not type(Path()):
        raise ValueError('Literal original root path required')
    path=Path(directory);metadata_symbols.MetadataWindows().require_fixed_drive(path)
    root=_path_root(str(path),_path_scope)
    options={}
    if _batch_files:options['_batch_files']=True
    if _path_scope is not None:options['_path_scope']=_path_scope
    if _tree_evidence is not None:options['_tree_evidence']=_tree_evidence
    round=_ContentRound(root,handle_chain=True,**options)
    return round.run()


_Capture._api_factory_binding=(_Capture._make_api,_Capture._make_api.__code__)
