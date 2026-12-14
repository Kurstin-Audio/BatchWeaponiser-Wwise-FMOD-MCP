"""Fixed private report-read resources. Not a permission or a general IO hook.

The shared parser stays authoritative for every byte/manifest/digest check.
Only the original active receipt checkpoint can own this channel. No finalizer,
close retry, descriptor ownership transfer or authority/result cache.
"""
from contextlib import contextmanager
from copy import deepcopy
import ctypes
from ctypes import wintypes
import hashlib
import os
from pathlib import Path
import re
import threading

from batchweaponiser.fmod.fmod_exclusive_file import _Windows, _Information
from batchweaponiser.fmod.fmod_source_sync import _chain, _plain
from batchweaponiser.fmod.fmod_core import retain_failure_details


class _ReportKernel:
    """Fixed process-local Win32 symbols, never handles or authority results.

    Subscription creates the SAME native function pointer without storing it on
    the DLL. CPython CFuncPtr also self-references even without that cache, so
    construct this ONE symbol table, not a new set for every resource row. No
    handle, path, bytes, Token, permission result or resource state lives here.
    No finalizer/gc.collect(), flags change or shared loader modification.
    """
    def __init__(self):
        self.library=ctypes.WinDLL('kernel32',use_last_error=True)
        signatures=(
            ('CreateFileW',[wintypes.LPCWSTR,wintypes.DWORD,wintypes.DWORD,
                ctypes.c_void_p,wintypes.DWORD,wintypes.DWORD,wintypes.HANDLE],wintypes.HANDLE),
            ('CloseHandle',[wintypes.HANDLE],wintypes.BOOL),
            ('GetFileInformationByHandle',[wintypes.HANDLE,ctypes.POINTER(_Information)],wintypes.BOOL),
            ('GetDriveTypeW',[wintypes.LPCWSTR],wintypes.UINT),
            ('ReadFile',[wintypes.HANDLE,ctypes.c_void_p,wintypes.DWORD,
                ctypes.POINTER(wintypes.DWORD),ctypes.c_void_p],wintypes.BOOL))
        for name,arguments,result in signatures:
            function=self.library[name]
            function.argtypes=arguments;function.restype=result
            setattr(self,name,function)
        self._bindings=tuple((name,getattr(self,name),tuple(arguments),result,getattr(self,name)._flags_)
                             for name,arguments,result in signatures)

    def require(self):
        if (self is not _REPORT_KERNEL_BINDING[0] or self.library is not _REPORT_KERNEL_BINDING[1]
                or self._bindings is not _REPORT_KERNEL_BINDING[2]):
            raise ValueError('Original private report native symbol table changed')
        for name,function,arguments,result,flags in self._bindings:
            if (getattr(self,name) is not function or tuple(function.argtypes)!=arguments
                    or function.restype is not result or function._flags_!=flags):
                raise ValueError('Original private report native symbol binding changed')


_REPORT_KERNEL=_ReportKernel() if os.name=='nt' else None
_REPORT_KERNEL_IDENTITY=(_REPORT_KERNEL,)
_REPORT_KERNEL_BINDING=(_REPORT_KERNEL,_REPORT_KERNEL.library,_REPORT_KERNEL._bindings) if os.name=='nt' else None


class _ReportWindows(_Windows):
    def __init__(self):
        if os.name!='nt':
            raise ValueError('exclusive sync file writes require Windows; no weaker lock fallback')
        if _REPORT_KERNEL is not _REPORT_KERNEL_IDENTITY[0]:
            raise ValueError('Original private report native symbol table changed')
        _REPORT_KERNEL.require()
        self.kernel=_REPORT_KERNEL

    def require_kernel(self):
        if self.kernel is not _REPORT_KERNEL_IDENTITY[0] or self.kernel is not _REPORT_KERNEL:
            raise ValueError('Original private report native symbol table changed')
        self.kernel.require()
        return self.kernel

    def close(self,handle):
        # A shared immutable symbol table must still be checked at EACH native
        # use, especially cleanup after another operation failed. An altered
        # CloseHandle must never turn an unknown resource into a closed row.
        self.require_kernel()
        return _Windows.close(self,handle)

    def open(self,path,*,directory=False,write=False,create=False):
        if write is not False or create is not False:
            raise ValueError('Private report native handles are read-only')
        self.require_kernel()
        return _Windows.open(self,path,directory=directory,write=False,create=False)

    def descriptor(self,path,*,write,create=False):
        if write is not False or create is not False:
            raise ValueError('Private report native handles are read-only')
        self.require_kernel()
        return _Windows.descriptor(self,path,write=False,create=False)


class _ReportReadResources:
    def __init__(self,owner,receipt):
        from batchweaponiser.fmod.fmod_report_namespace import namespace_implementation
        self.owner=owner;self.receipt=deepcopy(receipt);self.original_receipt=deepcopy(receipt)
        self.thread=threading.get_ident();self.entered=False;self.closed=False;self.failed=False
        self._original=(owner,self.thread)
        self.reading=False;self.resources=[];self.raw_errors=[];self.parts=None
        self.last_raw=None;self.assembly=None;self.result=None
        self.borrowed_namespaces=[];self._namespace_functions=namespace_implementation()
        self._closed_owner_namespace=None

    def require(self):
        from batchweaponiser.fmod.fmod_receipt_checkpoint import _ReceiptCheckpoint, _active
        if (self.owner is not self._original[0] or self.thread!=self._original[1]
                or type(self.owner) is not _ReceiptCheckpoint or _active.get() is not self.owner
                or self.owner._report_resources is not self or self.closed or self.failed
                or self.thread!=threading.get_ident() or self.receipt!=self.original_receipt
                or self.receipt not in self.owner.journal.receipts):
            self.failed=True;raise ValueError('Original private report resource owner/thread/lifetime changed')
        from batchweaponiser.fmod.fmod_receipt_checkpoint import _canonical_require
        _canonical_require(self.owner,self.receipt)
        self.owner.guard()

    def begin(self,receipt):
        self.require()
        if self.entered or receipt!=self.receipt:
            self.failed=True;raise ValueError('Private report resource channel cannot reenter or change receipt')
        self.entered=True

    def allow_parts(self,directory,names):
        self.require();parent=Path(self.receipt['path']).parent
        if (not self.entered or self.parts is not None or directory.parent!=parent
                or not re.fullmatch(r'physical-parts-[0-9a-f]{32}',directory.name)):
            self.failed=True;raise ValueError('Only original report multipart directory may be tracked')
        self.parts=(directory,frozenset(names))

    def _own(self,api,path,handle,directory):
        row=dict(kind='report_directory' if directory else 'report_file',path=str(path),
            resource_value=int(handle),state='held',close_attempts=0,raw_error=None,
            api=api,partial=[],observed_raw=None,closer=lambda:api.close(handle))
        self.resources.append(row);return row

    def _information(self,row,*,directory):
        info=_Information();api=row['api']
        if not api.require_kernel().GetFileInformationByHandle(row['resource_value'],ctypes.byref(info)):
            raise ctypes.WinError(ctypes.get_last_error())
        if (info.attributes&0x400 or bool(info.attributes&0x10)!=directory
                or not directory and info.links!=1):
            raise ValueError('Tracked report resource refuses reparse/wrong type/hard links')
        return (info.volume,info.index_high,info.index_low,info.attributes,info.links,
            info.size_high,info.size_low,info.creation.dwHighDateTime,info.creation.dwLowDateTime,
            info.write.dwHighDateTime,info.write.dwLowDateTime)

    def _open(self,path,*,directory):
        self.require();api=_ReportWindows();api.require_fixed_drive(path)
        # Same flags/sharing as _Windows.open, but register the ORIGINAL handle
        # before fallible information validation. No fdopen/osfhandle transfer.
        handle=api.require_kernel().CreateFileW(str(path),0x81 if directory else 0x80000000,
            3 if directory else 1,None,3,0x00200000|(0x02000000 if directory else 0x80),None)
        if handle==ctypes.c_void_p(-1).value or handle is None:
            raise ctypes.WinError(ctypes.get_last_error())
        row=self._own(api,path,handle,directory)
        row['identity']=self._information(row,directory=directory)
        return row

    def _close_row(self,row):
        if row['state']!='held':return  # NEVER retry a closed/uncertain handle.
        row['close_attempts']=1;row['state']='closure_unknown'
        try:
            if row['closer']() is not None:raise ValueError('Unknown tracked report close result')
        except BaseException as error:
            row['raw_error']=error;self.raw_errors.append(error);self.failed=True;raise
        row['state']='closed'
        if not self.failed:row['partial']=[];row['observed_raw']=None

    def _close_rows(self,rows,primary=None):
        errors=[]
        for row in reversed(rows):
            try:self._close_row(row)
            except BaseException as error:errors.append(error)
        if errors:
            if primary is None:raise errors[0]
            primary.original_report_resource_close_errors=errors
            retain_failure_details(primary,private_report_cleanup=self.evidence())

    @contextmanager
    def directory(self,path):
        self.require();parent=Path(self.receipt['path']).parent
        if not self.entered or path!=parent and (self.parts is None or path!=self.parts[0]):
            self.failed=True;raise ValueError('Tracked directory is outside original report')
        from batchweaponiser.fmod.fmod_report_namespace import namespace_eligible, borrowed_directory
        if namespace_eligible(self,path):
            with borrowed_directory(self,path):yield
            return
        before=_chain(path);start=len(self.resources);primary=None
        try:
            for item in (*reversed(path.parents),path):self._open(item,directory=True)
            if _chain(path)!=before:raise ValueError('Tracked report directory changed during acquisition')
            yield
            if _chain(path)!=before:raise ValueError('Tracked report directory changed while pinned')
        except BaseException as error:
            self.failed=True;primary=error;raise
        finally:self._close_rows(self.resources[start:],primary)

    def _bytes(self,row,count):
        from batchweaponiser.fmod import fmod_complete_report as reports
        if type(count) is not int or not 0<=count<=reports._JSON_LIMIT+1:
            raise ValueError('Original complete report read bound required')
        api=row['api']
        remaining=count
        while remaining:
            bound=min(remaining,1024*1024);buffer=ctypes.create_string_buffer(bound);observed=wintypes.DWORD()
            success=api.require_kernel().ReadFile(row['resource_value'],buffer,bound,ctypes.byref(observed),None)
            error=ctypes.get_last_error()
            if observed.value>bound:raise ValueError('Native report returned an invalid byte count')
            if observed.value:row['partial'].append(buffer.raw[:observed.value]);remaining-=observed.value
            if not success:raise ctypes.WinError(error)
            if not observed.value:break
        return b''.join(row['partial'])

    def read_record(self,path,digest):
        from batchweaponiser.fmod import fmod_complete_report as reports
        self.require()
        allowed=path==Path(self.receipt['path']) or (self.parts is not None
            and path.parent==self.parts[0] and path.name in self.parts[1])
        if not self.entered or not allowed or self.reading:
            self.failed=True;raise ValueError('Only original non-reentrant report record reads allowed')
        self.reading=True;start=len(self.resources);primary=None
        try:
            _plain(path,directory=False);row=self._open(path,directory=False)
            size=(row['identity'][5]<<32)|row['identity'][6]
            raw=self._bytes(row,min(size,reports._JSON_LIMIT)+1)
            row['observed_raw']=raw;self.last_raw=raw
            if len(raw)!=size or len(raw)>reports._JSON_LIMIT or hashlib.sha256(raw).hexdigest()!=digest:
                raise ValueError('Complete report record bytes/digest differ')
            if self._information(row,directory=False)!=row['identity']:
                raise ValueError('Tracked report file changed during complete read')
            self.require();return raw
        except BaseException as error:
            self.failed=True;primary=error;raise
        finally:
            self.reading=False;self._close_rows(self.resources[start:],primary)

    def evidence(self):
        from batchweaponiser.fmod.fmod_report_namespace import namespace_evidence
        return dict(closure_complete=self.closed and all(row['state']=='closed' for row in self.resources),
            resources=[dict(kind=row['kind'],path=row['path'],resource_value=row['resource_value'],state=row['state'],
                close_attempts=row['close_attempts'],observed_bytes=sum(map(len,row['partial'])),
                error=None if row['raw_error'] is None else dict(type=type(row['raw_error']).__name__,message=str(row['raw_error'])))
                for row in self.resources],
            last_record_bytes=0 if self.last_raw is None else len(self.last_raw),
            assembled_bytes=0 if self.assembly is None else len(self.assembly),
            result_bytes=0 if self.result is None else len(self.result),
            failed=self.failed,authoring_authorized=False,release_authorized=False,
            **namespace_evidence(self))

    def close(self):
        if self.closed:
            if any(row['state']!='closed' for row in self.resources):
                raise ValueError('Private report closure unknown; no automatic retry')
            return
        self.closed=True;self._close_rows(self.resources)
        if any(row['state']!='closed' for row in self.resources):
            self.failed=True;raise ValueError('Private report closure unknown; no automatic retry')
        if not self.failed:self.last_raw=None;self.assembly=None;self.result=None

    def prepare_closed_owner_release(self,owner):
        """Prepare historical evidence only; do not mutate any owner reference.

        Called by the ORIGINAL pool after all original resources closed and
        context reset. Failure/unknown paths never detach. This grants nothing.
        """
        from batchweaponiser.fmod.fmod_receipt_checkpoint import _ReceiptCheckpoint,_active
        from batchweaponiser.fmod.fmod_report_namespace import namespace_evidence
        if (type(self) is not _ReportReadResources or type(owner) is not _ReceiptCheckpoint
                or self.owner is not owner or self._original!=(owner,self.thread)
                or self.thread!=threading.get_ident() or _active.get() is owner
                or owner.failed or not owner.closed or not owner.close_attempted
                or owner._report_resources is not None or self not in owner.report_reads
                or not self.entered or not self.closed or self.failed or self.reading
                or self._closed_owner_namespace is not None
                or any(row['state']!='closed' for row in self.resources)):
            raise ValueError('Only successful original closed report owners may detach')
        snapshot=namespace_evidence(self)
        if snapshot['borrowed_owner_closure_verified'] is not True:
            raise ValueError('Complete original owner closure evidence required')
        fields=object.__getattribute__(self,'__dict__')
        if type(fields) is not dict:raise ValueError('Original literal report fields required')
        original={key:fields[key] for key in ('owner','_original','_closed_owner_namespace')}
        replacement=dict(owner=None,_original=(None,self.thread),_closed_owner_namespace=snapshot)
        return fields,original,replacement
