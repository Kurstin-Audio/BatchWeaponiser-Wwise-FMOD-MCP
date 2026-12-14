"""Single synchronous guard's locked state-receipt reads, never SDK authority.

No lifetime/file-stat cache. Only immutable share-READ file handles under pinned
ancestors may reuse bytes until this checkpoint exits. No project/Metadata,
Token or source file enters this pool. Multipart/oversized receipts use the
original complete reader; budgets never increase and no portable fallback.
"""
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
import hashlib
import inspect
import os
from pathlib import Path
import threading
from types import FunctionType, BuiltinFunctionType, CodeType
from batchweaponiser.fmod import fmod_complete_report as reports
from batchweaponiser.fmod.fmod_exclusive_file import _Windows, _cross
from batchweaponiser.fmod.fmod_source_sync import _plain, _root, _stamp, _chain
from batchweaponiser.fmod.fmod_core import retain_failure_details
from batchweaponiser.fmod import fmod_receipt_admission as admission

_ADMISSION_ENTRY=admission.functions,admission.functions.__code__


def _admission_api():
    function,code=_ADMISSION_ENTRY
    if admission.functions is not function or function.__code__ is not code:
        raise ValueError('Original receipt admission entry changed')
    return function()

MAX_FILES=32
MAX_BYTES=64*1024*1024
_active=ContextVar('fmod_original_receipt_checkpoint',default=None)
_readonly_window_route=ContextVar('fmod_private_readonly_receipt_window',default=None)
_READONLY_WINDOW_ROUTE_IDENTITY=(_readonly_window_route,)


def _canonical_api():
    from batchweaponiser.fmod import fmod_canonical_receipt_owner as canonical
    function,code=_CANONICAL_OWNER_ENTRY
    if canonical.functions is not function or function.__code__ is not code:
        raise ValueError('Original fixed canonical owner entry changed')
    return function()


def _canonical_require(pool,receipt):
    from batchweaponiser.fmod.fmod_new_playlist_mode_journal import NewPlaylistModeJournal
    if type(pool.journal) is NewPlaylistModeJournal:return
    kind,require,_,_=_canonical_api()
    if type(pool.journal) is not kind:raise ValueError('Unknown receipt checkpoint journal type')
    require(pool.journal,pool,receipt)


def _capture_implementation_binding(value):
    """Immutable implementation DATA, never a receipt/permission result."""
    kind=type(value)
    if kind is tuple:
        return ('tuple',tuple(_capture_implementation_binding(item) for item in value))
    if kind is FunctionType:return ('function',value,value.__code__)
    if kind in (BuiltinFunctionType,CodeType,type):return ('identity',value)
    if kind in (str,bytes,int,bool,type(None)):return ('literal',kind,value)
    raise ValueError('Original receipt checkpoint lifetime/thread/policy changed: exact literal implementation required without hooks')


def _assert_implementation_binding(value,binding):
    """Fresh full comparison without allocating a second implementation tree."""
    if type(binding) is not tuple or not binding or type(binding[0]) is not str:
        raise ValueError('Original receipt checkpoint lifetime/thread/policy changed: implementation binding required')
    kind=type(value);tag=binding[0]
    if kind is tuple:
        if (tag!='tuple' or len(binding)!=2 or type(binding[1]) is not tuple
                or len(value)!=len(binding[1])):
            raise ValueError('Original receipt checkpoint lifetime/thread/policy changed: implementation structure changed')
        for item,original in zip(value,binding[1]):_assert_implementation_binding(item,original)
    elif kind is FunctionType:
        if tag!='function' or len(binding)!=3 or value is not binding[1] or value.__code__ is not binding[2]:
            raise ValueError('Original receipt checkpoint lifetime/thread/policy changed: function/code implementation changed')
    elif kind in (BuiltinFunctionType,CodeType,type):
        if tag!='identity' or len(binding)!=2 or value is not binding[1]:
            raise ValueError('Original receipt checkpoint lifetime/thread/policy changed: implementation identity changed')
    elif kind in (str,bytes,int,bool,type(None)):
        if tag!='literal' or len(binding)!=3 or binding[1] is not kind or type(binding[2]) is not kind or value!=binding[2]:
            raise ValueError('Original receipt checkpoint lifetime/thread/policy changed: implementation literal changed')
    else:raise ValueError('Original receipt checkpoint lifetime/thread/policy changed: exact literal implementation required without hooks')


def _implementation_binding_api():
    for name,function,code in _IMPLEMENTATION_BINDING_FUNCTIONS:
        if globals().get(name) is not function or function.__code__ is not code:
            raise ValueError('Original receipt checkpoint lifetime/thread/policy changed: implementation comparer changed')
    descriptor=inspect.getattr_static(_ReceiptCheckpoint,'_implementation')
    if (descriptor is not _CHECKPOINT_IMPLEMENTATION_DESCRIPTOR
            or descriptor.__func__.__code__ is not _CHECKPOINT_IMPLEMENTATION_CODE):
        raise ValueError('Original receipt checkpoint lifetime/thread/policy changed: implementation entry changed')
    return _capture_implementation_binding,_assert_implementation_binding


class _ReadStream:
    """Raw owned descriptor; deliberately no finalizer/implicit close retry."""
    def __init__(self,descriptor):
        self.descriptor=descriptor;self.closed=False;self.close_attempted=False;self.partial=[]
    def fileno(self):
        if self.closed:raise ValueError('Original receipt descriptor is closed')
        return self.descriptor
    def read(self,count):
        if type(count) is not int or count<0 or count>MAX_BYTES+1:
            raise ValueError('Original receipt read bound required')
        remaining=count;self.partial=[]
        while remaining:
            block=os.read(self.fileno(),min(remaining,1024*1024))
            if not block:break
            self.partial.append(block);remaining-=len(block)
        result=b''.join(self.partial);self.partial=[];return result
    def close(self):
        if self.closed:return
        if self.close_attempted:raise ValueError('Uncertain receipt descriptor close cannot retry')
        self.close_attempted=True;os.close(self.descriptor);self.closed=True


class _ReceiptCheckpoint:
    def __init__(self,journal,*,_native_namespace=False,_tail_admission=False,_retained_reservation=(0,0)):
        from batchweaponiser.fmod.fmod_new_playlist_mode_journal import NewPlaylistModeJournal
        canonical=type(journal) is not NewPlaylistModeJournal and type(journal) is _canonical_api()[0]
        if (type(journal) is not NewPlaylistModeJournal and not canonical) or journal.failed:
            raise ValueError('Original journal required for a receipt checkpoint')
        if type(_native_namespace) is not bool:raise ValueError('Exact private namespace selection required')
        if type(_tail_admission) is not bool:raise ValueError('Exact private receipt admission selection required')
        if (type(_retained_reservation) is not tuple or len(_retained_reservation)!=2
                or any(type(value) is not int for value in _retained_reservation)
                or not 0<=_retained_reservation[0]<=MAX_FILES
                or not 0<=_retained_reservation[1]<=MAX_BYTES):
            raise ValueError('Exact non-increased private retained reservation required')
        journal._guard();self.journal=journal;self.thread=threading.get_ident();self.stack=ExitStack()
        self.rows={};self.bytes=0;self.closed=False;self.failed=False
        self.policy=(MAX_FILES,MAX_BYTES,reports._JSON_LIMIT);self.directory=None
        self.directory_chain=None;self.resources=[];self.raw_close_errors=[];self.close_attempted=False
        self.report_reads=[];self._report_resources=None
        self._namespace_selection=(_native_namespace,);self._namespace_identity=None
        from batchweaponiser.fmod.fmod_receipt_namespace_identity import verify
        self._namespace_verify=(verify,verify.__code__)
        self._admission_policy=(_admission_api()[0](journal.receipts,MAX_FILES) if _tail_admission else (False,None))
        if canonical and _tail_admission:
            _admission_api()
            entry,code=_CANONICAL_ADMISSION_ENTRY
            if admission.capture_canonical is not entry or entry.__code__ is not code:
                raise ValueError('Original canonical receipt admission changed')
            self._admission_policy=entry(journal.receipts,MAX_FILES)
        self._original_admission_policy=self._admission_policy
        # Capacity only: this grants no file ownership or byte verification.
        # A fixed private composing owner must separately own/verify its body.
        self._retained_reservation=_retained_reservation
        self._original_retained_reservation=_retained_reservation
        entry,code=_IMPLEMENTATION_BINDING_ENTRY
        if _implementation_binding_api is not entry or entry.__code__ is not code:
            raise ValueError('Original receipt checkpoint lifetime/thread/policy changed: implementation binding entry changed')
        capture,_=entry()
        self.implementation=self._implementation()
        self._implementation_binding=capture(self.implementation)
        self._original_implementation=self.implementation

    @staticmethod
    def _implementation():
        from batchweaponiser.fmod.fmod_report_read_resources import _ReportReadResources,_ReportWindows,_ReportKernel
        from batchweaponiser.fmod.fmod_report_namespace import namespace_implementation
        from batchweaponiser.fmod import fmod_receipt_namespace_identity as identity
        entry,code=_NAMESPACE_TABLE_ENTRY
        if namespace_implementation is not entry or entry.__code__ is not code:
            raise ValueError('Original receipt checkpoint lifetime/thread/policy changed: namespace table entry changed')
        # Pin the helper's literal implementation table without invoking its
        # selected native checks on the unchanged default/unpinned path.
        # Capture and EVERY selected verify still enforce its fixed entries.
        return (_ReadStream.read,_ReadStream.close,_ReadStream.fileno,os.read,os.close,
            _Windows.descriptor,_Windows.open,_Windows.close,_chain,_plain,_stamp,reports.read_complete_report,
            reports._read,reports._parse,reports.FORMAT,reports.PART_BYTES,reports.TOTAL_BYTES,
            _ReportReadResources.__init__,_ReportReadResources.require,_ReportReadResources.begin,_ReportReadResources.allow_parts,
            _ReportReadResources._own,_ReportReadResources._open,_ReportReadResources._information,
            _ReportReadResources._close_row,_ReportReadResources._close_rows,_ReportReadResources.directory,
            _ReportReadResources._bytes,_ReportReadResources.read_record,_ReportReadResources.evidence,_ReportReadResources.close,
            _ReportReadResources.prepare_closed_owner_release,
            _ReportWindows,_ReportWindows.__init__,_ReportKernel,_ReportKernel.__init__,_ReportKernel.require,
            _ReportWindows.require_fixed_drive,_ReportWindows.require_kernel,_ReportWindows.close,
            _ReportWindows.open,_ReportWindows.descriptor,
            namespace_implementation,namespace_implementation.__code__,namespace_implementation(),
            _journal_namespace,_journal_namespace.__code__,identity.capture,identity.verify,
            identity.namespace_implementation,identity.namespace_implementation.__code__,identity._ORIGINAL,
            _admission_api,_admission_api.__code__,_ADMISSION_ENTRY,
            _canonical_api,_canonical_api.__code__,_canonical_require,_canonical_require.__code__,
            _CANONICAL_OWNER_ENTRY,_canonical_api(),
            _canonical_journal_store,_canonical_journal_store.__code__,_CANONICAL_JOURNAL_ENTRY,
            _canonical_journal_bound,_canonical_journal_bound.__code__,
            _read_window_receipt,_read_window_receipt.__code__,
            _canonical_journal_scope,_canonical_journal_scope.__code__,
            _canonical_journal_scope.__wrapped__,_canonical_journal_scope.__wrapped__.__code__,
            _read_canonical_journal,_read_canonical_journal.__code__,_CANONICAL_SCOPE_ENTRY,_CANONICAL_READ_ENTRY,
            _CANONICAL_ADMISSION_ENTRY,_canonical_namespace_paths,_canonical_namespace_paths.__code__,
            _CANONICAL_BACKING_EXIT_ENTRY,_CANONICAL_BACKING_EXIT_IDENTITY,
            _main_journal_namespace,_main_journal_namespace.__code__,_MAIN_NAMESPACE_ENTRY,
            _CANONICAL_POOL_GUARD,_CANONICAL_POOL_GUARD_IDENTITY)

    def _own(self,kind,path,value,closer):
        row=dict(kind=kind,path=str(path),resource_value=int(value),closer=closer,
            state='held',close_attempts=0,raw_error=None)
        self.resources.append(row);return row

    def _close_resource(self,row):
        if row['state']!='held' or row['close_attempts']:
            self.failed=True;raise ValueError('Uncertain original receipt resource cannot retry closure')
        row['state']='closure_unknown';row['close_attempts']=1
        try:
            if row['closer']() is not None:raise ValueError('Unknown original receipt close result')
            if row['kind']=='receipt_descriptor' and row.get('stream') is not None and not row['stream'].closed:
                raise ValueError('Receipt close did not confirm the original owned descriptor closed')
        except BaseException as error:
            row['raw_error']=error;self.raw_close_errors.append(error);self.failed=True;raise
        else:row['state']='closed'

    def resource_evidence(self):
        fallback=[value.evidence() for value in self.report_reads]
        return dict(closure_complete=self.closed and all(row['state']=='closed' for row in self.resources)
                and all(value['closure_complete'] for value in fallback),
            resources=[dict(kind=row['kind'],path=row['path'],resource_value=row['resource_value'],
                state=row['state'],close_attempts=row['close_attempts'],
                error=None if row['raw_error'] is None else dict(type=type(row['raw_error']).__name__,message=str(row['raw_error'])))
                for row in self.resources]+[row for value in fallback for row in value['resources']],
            fallback_reads=fallback,
            retained_receipts=[dict(path=key[0],sha256=key[1],bytes=len(row['raw'])) for key,row in self.rows.items()],
            retained_bytes=self.bytes,reserved_retained_files=self._original_retained_reservation[0],
            reserved_retained_bytes=self._original_retained_reservation[1],reservation_is_authority=False,
            authoring_authorized=False,release_authorized=False)

    def _read_fallback(self,receipt):
        from batchweaponiser.fmod.fmod_report_read_resources import _ReportReadResources
        self.guard()
        _canonical_require(self,receipt)
        if self._report_resources is not None:
            self.failed=True;raise ValueError('Original report resource read cannot nest')
        resources=_ReportReadResources(self,receipt);self.report_reads.append(resources)
        self._report_resources=resources;primary=None
        try:
            result=reports.read_complete_report(receipt,_resources=resources)
            resources.result=result;resources.assembly=None;resources.require();return result
        except BaseException as error:
            resources.failed=True;primary=error;raise
        finally:
            try:resources.close()
            except BaseException as cleanup:
                self.failed=True
                if primary is None:
                    cleanup.report_read_resources=resources
                    retain_failure_details(cleanup,private_report_cleanup=resources.evidence());raise
                primary.original_report_cleanup_error=cleanup
                primary.report_read_resources=resources
                retain_failure_details(primary,private_report_cleanup=resources.evidence())
            finally:self._report_resources=None

    def _pin_directory(self,directory):
        from batchweaponiser.fmod.fmod_report_read_resources import _ReportWindows
        before=_chain(directory);api=_ReportWindows();api.require_fixed_drive(directory)
        for parent in (*reversed(directory.parents),directory):
            handle=api.open(parent,directory=True)
            row=self._own('directory',parent,handle,lambda h=handle:api.close(h))
            self.stack.callback(self._close_resource,row)
        if _chain(directory)!=before:raise ValueError('Original receipt directory changed during pin acquisition')
        self.directory=directory;self.directory_chain=before
        if self._namespace_selection==(True,):
            from batchweaponiser.fmod.fmod_receipt_namespace_identity import capture
            self._namespace_identity=capture(self)

    def guard(self):
        if (self.closed or self.failed or self.thread!=threading.get_ident()
                or self.policy!=(MAX_FILES,MAX_BYTES,reports._JSON_LIMIT)
                or type(self._retained_reservation) is not tuple
                or self._retained_reservation is not self._original_retained_reservation):
            self.failed=True
            raise ValueError('Original receipt checkpoint lifetime/thread/policy changed')
        try:
            entry,code=_IMPLEMENTATION_BINDING_ENTRY
            if _implementation_binding_api is not entry or entry.__code__ is not code:
                raise ValueError('Original receipt checkpoint lifetime/thread/policy changed: implementation binding entry changed')
            _,compare=entry()
            if inspect.getattr_static(self,'_implementation') is not _CHECKPOINT_IMPLEMENTATION_DESCRIPTOR:
                raise ValueError('Original receipt checkpoint lifetime/thread/policy changed: implementation entry was shadowed')
            # An unchanged original tuple cannot change structure/literals.
            # Its live functions/codes are ALL checked in the fresh table below.
            # Equal replacement tuples retain the full original comparison.
            if self.implementation is not self._original_implementation:
                compare(self.implementation,self._implementation_binding)
            compare(self._implementation(),self._implementation_binding)
            entry()  # No callbacks/IO above; recheck fixed comparison code before continuation.
        except BaseException:
            self.failed=True;raise
        try:_admission_api()[1](self._admission_policy,self._original_admission_policy,MAX_FILES)
        except BaseException:
            self.failed=True;raise
        self.journal._guard()
        if (self.directory is not None and not _journal_namespace(self.journal)
                and _chain(self.directory)!=self.directory_chain):
            self.failed=True;raise ValueError('Original pinned receipt directory changed')

    def read(self,receipt):
        try:
            self.guard()
            _canonical_require(self,receipt)
            if receipt not in self.journal.receipts:raise ValueError('Only original retained journal receipts may be pooled')
            if (type(receipt) is not dict or set(receipt)!={'path','sha256'}
                    or type(receipt['path']) is not str or type(receipt['sha256']) is not str
                    or not reports.HASH.fullmatch(receipt['sha256'])):
                return self._read_fallback(receipt)
            path=Path(receipt['path'])
            if not path.is_absolute() or '..' in path.parts or path.parent!=self.journal.directory:
                raise ValueError('Receipt checkpoint accepts only original journal files')
            key=(receipt['path'],receipt['sha256'])
            if self._admission_policy[0] and key not in self._admission_policy[1]:
                # Same original journal/root pins as a retained receipt. The
                # cold FILE is still freshly opened/read/hashed by fallback;
                # only its already-owned ancestor proof may be borrowed.
                if self.directory is None:
                    self._pin_directory(_root(str(self.journal.directory)))
                return self._read_fallback(receipt)
            if key in self.rows:
                row=self.rows[key];held=row['stream'];stamp=_stamp(os.fstat(held.fileno()))
                if stamp!=row['stamp'] or _cross(_stamp(_plain(path,directory=False)))!=_cross(stamp):
                    raise ValueError('Original locked receipt identity changed')
                return row['raw']
            size=_plain(path,directory=False).st_size
            if (len(self.rows)+self._retained_reservation[0]>=MAX_FILES
                    or size>min(MAX_BYTES-self.bytes-self._retained_reservation[1],reports._JSON_LIMIT)):
                return self._read_fallback(receipt)
            if self.directory is None:
                directory=_root(str(self.journal.directory))
                self._pin_directory(directory)
            with ExitStack() as pending:
                from batchweaponiser.fmod.fmod_report_read_resources import _ReportWindows
                descriptor=_ReportWindows().descriptor(path,write=False)
                resource=self._own('receipt_descriptor',path,descriptor,lambda:os.close(descriptor))
                pending.callback(self._close_resource,resource)
                held=_ReadStream(descriptor);resource['stream']=held;resource['closer']=lambda:held.close()
                stamp=_stamp(os.fstat(held.fileno()));size=int(stamp[3])
                if size>min(MAX_BYTES-self.bytes-self._retained_reservation[1],reports._JSON_LIMIT):
                    return self._read_fallback(receipt)
                raw=held.read(size+1)
                resource['observed_raw']=raw
                if len(raw)!=size or hashlib.sha256(raw).hexdigest()!=receipt['sha256']:
                    raise ValueError('Complete locked receipt bytes/digest differ')
                if (_stamp(os.fstat(held.fileno()))!=stamp
                        or _cross(_stamp(_plain(path,directory=False)))!=_cross(stamp)):
                    raise ValueError('Locked receipt changed during initial read')
                self.guard();retained=pending.pop_all();self.stack.enter_context(retained)
                self.rows[key]=dict(stream=held,stamp=stamp,raw=raw);self.bytes+=len(raw)
                return raw
        except BaseException as error:
            self.failed=True;error.receipt_checkpoint=self
            retain_failure_details(error,receipt_checkpoint_resources=self.resource_evidence());raise

    def close(self):
        if self.close_attempted:
            if any(row['state']!='closed' for row in self.resources) or any(not value.evidence()['closure_complete'] for value in self.report_reads):
                error=ValueError('Original receipt closure is uncertain; no automatic retry')
                error.receipt_checkpoint=self
                retain_failure_details(error,receipt_checkpoint_resources=self.resource_evidence());raise error
            return
        self.close_attempted=True
        self.closed=True
        primary=None
        try:
            _admission_api()[1](self._admission_policy,self._original_admission_policy,MAX_FILES)
            if self.directory is not None and _chain(self.directory)!=self.directory_chain:
                raise ValueError('Original receipt directory changed before closing')
        except BaseException as error:primary=error
        # The comparison tuple holds its original pool; break only this owned
        # scope-local back-reference, not any resource/failure evidence.
        self._namespace_identity=None
        try:self.stack.close()
        except BaseException as error:
            if primary is not None:
                primary.receipt_resource_close_error=error
            else:primary=error
        if primary is None and (any(row['state']!='closed' for row in self.resources)
                or any(not value.evidence()['closure_complete'] for value in self.report_reads)):
            primary=ValueError('An original receipt resource closure is unknown; no automatic retry')
        if primary is not None:
            self.failed=True;primary.receipt_checkpoint=self
            retain_failure_details(primary,receipt_checkpoint_resources=self.resource_evidence());raise primary
        if not self.failed:
            for row in self.resources:
                row.pop('observed_raw',None)
                if row.get('stream') is not None:row['stream'].partial=[]
            if self.report_reads:
                # Every original close/check above must finish first. Keep all
                # payload/resource diagnostics; only remove closed owner loops.
                before=self.resource_evidence();plans=[]
                try:
                    entry,code=_IMPLEMENTATION_BINDING_ENTRY
                    if _implementation_binding_api is not entry or entry.__code__ is not code:
                        raise ValueError('Original closed report implementation binding changed')
                    _,compare=entry()
                    compare(self._implementation(),self._implementation_binding)
                    for reader in self.report_reads:
                        plans.append(reader.prepare_closed_owner_release(self))
                    self._owner_release_recovery=plans
                    for fields,_,replacement in plans:
                        fields.update(replacement)
                    self._owner_release_recovery=None
                except BaseException as error:
                    self.failed=True;self._owner_release_recovery=plans
                    for fields,original,_ in plans:
                        try:fields.update(original)
                        except BaseException as rollback:
                            self.raw_close_errors.append(rollback)
                            error.closed_report_owner_restore_error=rollback
                    error.receipt_checkpoint=self
                    retain_failure_details(error,receipt_owner_release_failure=dict(
                        state_uncertain=True,authoring_authorized=False,release_authorized=False,
                        resources_before_detach=before))
                    raise
        from batchweaponiser.fmod.fmod_new_playlist_mode_journal import NewPlaylistModeJournal
        if type(self.journal) is not NewPlaylistModeJournal:
            kind,_,_,finish=_canonical_api()
            if type(self.journal) is not kind:raise ValueError('Unknown canonical close owner')
            finish(self.journal,self)
        self.rows.clear();self.bytes=0


_CHECKPOINT_IMPLEMENTATION_DESCRIPTOR=inspect.getattr_static(_ReceiptCheckpoint,'_implementation')
_CHECKPOINT_IMPLEMENTATION_CODE=_CHECKPOINT_IMPLEMENTATION_DESCRIPTOR.__func__.__code__
_IMPLEMENTATION_BINDING_FUNCTIONS=tuple((function.__name__,function,function.__code__) for function in
    (_capture_implementation_binding,_assert_implementation_binding,_implementation_binding_api))
_IMPLEMENTATION_BINDING_ENTRY=(_implementation_binding_api,_implementation_binding_api.__code__)
from batchweaponiser.fmod.fmod_report_namespace import namespace_implementation as _NAMESPACE_TABLE_FUNCTION
_NAMESPACE_TABLE_ENTRY=(_NAMESPACE_TABLE_FUNCTION,_NAMESPACE_TABLE_FUNCTION.__code__)
from batchweaponiser.fmod.fmod_canonical_receipt_owner import functions as _CANONICAL_OWNER_FUNCTION
_CANONICAL_OWNER_ENTRY=(_CANONICAL_OWNER_FUNCTION,_CANONICAL_OWNER_FUNCTION.__code__)
from batchweaponiser.fmod.fmod_new_playlist_mode_journal import NewPlaylistModeJournal as _JOURNAL_TYPE
_CANONICAL_JOURNAL_ENTRY=(_JOURNAL_TYPE._canonical,_JOURNAL_TYPE._canonical.__code__)
from batchweaponiser.fmod.fmod_canonical_receipt_owner import canonical_read_scope as _CANONICAL_SCOPE
from batchweaponiser.fmod.fmod_canonical_receipt_owner import read_canonical_receipt as _CANONICAL_READ
from batchweaponiser.fmod.fmod_canonical_receipt_owner import _composed_backing_guard as _CANONICAL_BACKING_EXIT
_CANONICAL_SCOPE_ENTRY=(_CANONICAL_SCOPE,_CANONICAL_SCOPE.__code__)
_CANONICAL_READ_ENTRY=(_CANONICAL_READ,_CANONICAL_READ.__code__)
_CANONICAL_BACKING_EXIT_ENTRY=(_CANONICAL_BACKING_EXIT,_CANONICAL_BACKING_EXIT.__code__)
_CANONICAL_BACKING_EXIT_IDENTITY=(_CANONICAL_BACKING_EXIT_ENTRY,)
_CANONICAL_ADMISSION_ENTRY=(admission.capture_canonical,admission.capture_canonical.__code__)
_CANONICAL_POOL_GUARD=(_ReceiptCheckpoint.guard,_ReceiptCheckpoint.guard.__code__)
_CANONICAL_POOL_GUARD_IDENTITY=(_CANONICAL_POOL_GUARD,)


def _canonical_journal_store(journal):
    if type(journal) is not _JOURNAL_TYPE:return None
    if '_canonical_store' not in object.__getattribute__(journal,'__dict__'):return None
    function,code=_CANONICAL_JOURNAL_ENTRY
    if (type.__getattribute__(_JOURNAL_TYPE,'__dict__').get('_canonical') is not function
            or function.__code__ is not code):
        raise ValueError('Original canonical journal storage selector changed')
    return function(journal)


def _canonical_journal_bound(journal,store,view,pool,root,index):
    kind,_,_,_=_canonical_api()
    selected=_canonical_journal_store(journal)
    # Establish a read's initial binding here, rather than establishing it in
    # the router and immediately repeating the SAME complete selector here.
    # No permission/source/Metadata check is cached. Later checks still supply
    # all three original objects and reject a changed root/index/store.
    if store is None and root is None and index is None:
        if selected is None:raise ValueError('Original canonical journal required')
        store=selected;root=store.root;index=store.index
    if (selected is not store or type(pool) is not _ReceiptCheckpoint
            or _active.get() is not pool or pool.journal is not view or type(view) is not kind
            or view.original is not store.owner or view.root is not root or store.root is not root
            or store.index is not index or view.index_receipt['sha256']!=index[1]):
        raise ValueError('Original current canonical journal/view/root/index scope required')
    if (type(_CANONICAL_POOL_GUARD_IDENTITY) is not tuple or len(_CANONICAL_POOL_GUARD_IDENTITY)!=1
            or _CANONICAL_POOL_GUARD is not _CANONICAL_POOL_GUARD_IDENTITY[0]):
        raise ValueError('Original canonical pool guard binding required')
    guard,code=_CANONICAL_POOL_GUARD
    if (inspect.getattr_static(_ReceiptCheckpoint,'guard') is not guard or guard.__code__ is not code
            or inspect.getattr_static(pool,'guard') is not guard
            or inspect.getattr_static(view,'_guard') is not vars(kind)['_guard']):
        raise ValueError('Original canonical pool and view guards required without shadowing')
    # The fixed pool guard validates its implementation/admission before
    # invoking this SAME view's full guard. There is no IO or user callback
    # before that invocation. A second immediately preceding view guard only
    # repeats its namespace/descriptor checks; no Token/lease/source/Metadata
    # check is removed. Pin both dispatch targets before using that implication.
    guard(pool)
    return store,root,index


@contextmanager
def _canonical_journal_scope(journal,store,native,tail):
    from batchweaponiser.fmod import fmod_canonical_receipt_owner as canonical
    _canonical_api();scope,code=_CANONICAL_SCOPE_ENTRY
    if canonical.canonical_read_scope is not scope or scope.__code__ is not code:
        raise ValueError('Original fixed canonical scope changed')
    root=store.root;index=store.index
    with scope(store.owner,root,expected_index_sha256=index[1],
            _native_namespace=native,_tail_admission=tail) as view:
        pool=_active.get()
        _canonical_journal_bound(journal,store,view,pool,root,index)
        yield pool
        _canonical_journal_bound(journal,store,view,pool,root,index)


def _read_canonical_journal(journal,receipt,pool):
    if (type(receipt) is not dict or any(type(key) is not str for key in receipt)
            or set(receipt)!={'format','context_sha256','sequence','sha256'}
            or type(receipt['sequence']) is not int
            or any(type(receipt[key]) is not str for key in ('format','context_sha256','sha256'))):
        raise ValueError('Original canonical JSON logical receipt required')
    if pool is None:
        with receipt_checkpoint(journal) as current:
            return _read_canonical_journal(journal,receipt,current)
    if type(pool) is not _ReceiptCheckpoint:
        raise ValueError('Original canonical receipt checkpoint required')
    view=pool.journal
    store,root,index=_canonical_journal_bound(journal,None,view,pool,None,None)
    if receipt not in journal.receipts:
        raise ValueError('Original canonical JSON logical receipt required')
    from batchweaponiser.fmod import fmod_canonical_receipt_owner as canonical
    read,code=_CANONICAL_READ_ENTRY
    if canonical.read_canonical_receipt is not read or read.__code__ is not code:
        raise ValueError('Original canonical logical reader changed')
    sequence=receipt['sequence'];record=root[5][sequence]
    if record[0]=='inline':
        # The complete current store/view/pool guard above already checked the
        # held body AND index. Selecting immutable parsed bytes has no IO or
        # callback: do not recursively run those SAME guards inside the leaf.
        # Keep the complete exit binding below, and never shortcut external IO.
        result=None;selected_view=None
        try:
            from batchweaponiser.fmod import fmod_canonical_receipt_codec as codec
            canonical._api()  # Includes exact Requirements class/descriptors.
            requirements=view._requirements
            if (view._armed is None or view._armed is not view._original_arm
                    or view._armed[0] is not pool
                    or type(requirements) is not codec.Requirements
                    or requirements is not view._original_requirements
                    or type(requirements.inline) is not tuple or type(requirements.external) is not tuple
                    or len(requirements.inline)!=sum(row[0]=='inline' for row in root[5])):
                raise ValueError('Complete original armed inline requirements required')
            body=view._armed[1]['raw']
            if type(body) is not bytes:
                raise ValueError('Original immutable held canonical body required')
            previous=-1
            for item in requirements.inline:
                if (type(item) is not tuple or len(item)!=3 or type(item[0]) is not int
                        or type(item[1]) is not str or type(item[2]) is not memoryview
                        or not previous<item[0]<len(root[5])):
                    raise ValueError('Exact ordered immutable inline requirements required')
                number,stage,data=item;expected=root[5][number];previous=number
                if number==sequence:selected_view=data
                if (data.obj is not body or data.readonly is not True or data.ndim!=1
                        or data.itemsize!=1 or data.format!='B' or data.c_contiguous is not True
                        or expected[0]!='inline' or stage!=expected[2] or data.nbytes!=expected[3]):
                    raise ValueError('Inline requirements differ from the complete current root')
            if selected_view is None or hashlib.sha256(selected_view).hexdigest()!=record[4]:
                raise ValueError('Complete inline record bytes/digest differ')
            result=bytes(selected_view)
        except BaseException as error:
            pool.failed=True;view.failed=True
            error.canonical_receipt_read_view=view
            if type(selected_view) is memoryview:
                error.canonical_inline_view=selected_view
                try:
                    if (selected_view.readonly and type(selected_view.obj) is bytes
                            and selected_view.nbytes<=root[1]):
                        error.canonical_inline_bytes=bytes(selected_view)
                except BaseException as diagnostic:
                    error.canonical_inline_diagnostic_error=diagnostic
            raise
    else:
        result=bytes(read(view,sequence))
    _canonical_journal_bound(journal,store,view,pool,root,index)
    return result


@contextmanager
def receipt_checkpoint(journal,*,_native_namespace=False,_tail_admission=False,_retained_reservation=(0,0)):
    if type(_native_namespace) is not bool:raise ValueError('Exact private namespace selection required')
    if type(_tail_admission) is not bool:raise ValueError('Exact private receipt admission selection required')
    current=_active.get()
    if current is not None:
        current.failed=True
        raise ValueError('Receipt checkpoint cannot nest, reenter or cross journals')
    store=_canonical_journal_store(journal)
    if store is not None:
        if (type(_retained_reservation) is not tuple or _retained_reservation!=(0,0)
                or any(type(value) is not int for value in _retained_reservation)):
            raise ValueError('Canonical journal checkpoint options are not qualified; never silently ignored')
        with _canonical_journal_scope(journal,store,_native_namespace,_tail_admission) as pool:yield pool
        return
    if (type(_retained_reservation) is not tuple or _retained_reservation!=(0,0)
            or any(type(value) is not int for value in _retained_reservation)):
        pool=_ReceiptCheckpoint(journal,_native_namespace=_native_namespace,
            _tail_admission=_tail_admission,_retained_reservation=_retained_reservation)
    else:
        pool=(_ReceiptCheckpoint(journal,_native_namespace=_native_namespace,_tail_admission=True) if _tail_admission
              else _ReceiptCheckpoint(journal,_native_namespace=_native_namespace))
    token=_active.set(pool);primary=None
    try:
        yield pool
        pool.guard()
    except BaseException as error:
        pool.failed=True;error.receipt_checkpoint=pool;primary=error;raise
    finally:
        _active.reset(token)
        try:pool.close()
        except BaseException as secondary:
            pool.failed=True;secondary.receipt_checkpoint=pool
            details=dict(type=type(secondary).__name__,message=str(secondary),state_uncertain=True,
                resources=pool.resource_evidence(),original_error_retained=True,release_authorized=False)
            if primary is None:
                retain_failure_details(secondary,receipt_checkpoint_cleanup_failure=details);raise
            primary.receipt_checkpoint_cleanup_error=secondary
            primary.retained_receipt_checkpoint=pool
            retain_failure_details(primary,receipt_checkpoint_cleanup_failure=details)


def _main_journal_namespace(journal,pool,view):
    """Ancestor identity ONLY, within an already-owned original read batch.

    The caller still executes its entire original journal guard, including
    _canonical() after the contract checks. Never a complete store binding,
    source/Token result, SDK authority, new resource or cross-call cache.
    """
    from batchweaponiser.fmod import fmod_namespace_read_batch as batches
    batch=batches._ACTIVE.get()
    if batch is None:return False  # Component evidence rejects unbatched use.
    from batchweaponiser.fmod import fmod_bounded_source_epoch as sources
    current,code=sources._CURRENT_ENTRY
    if sources._current is not current or current.__code__ is not code:
        raise ValueError('Original main-journal source context required')
    epoch=current()
    if epoch is None:return False
    sources.SourceEpoch.require(epoch)
    if vars(epoch).get('_reference_guards') is not True or epoch.boundary is None:return False
    if epoch.permission.journal is not journal:return False
    from batchweaponiser.fmod import fmod_private_review_fence as fences
    frame=epoch.boundary
    if type(frame) is not dict or type(frame.get('round')) is not fences._SourceReviewRound:
        raise ValueError('Original main-journal source read-only round required')
    source_round=frame['round']
    if fences._PROCESS_FENCE.source_reviewing is not source_round:
        raise ValueError('Current original main-journal write exclusion required')
    fences._SourceReviewRound.require(source_round)
    if (type(batch) is not batches._Batch or type(batch.binding) is not tuple or len(batch.binding)!=6
            or batch.binding is not batch.original_binding or batch.binding[1] is not pool
            or batch.binding[0] is not pool._namespace_identity or batch.closed is not False
            or batch.failed is not False):
        raise ValueError('Original already-owned same-pool namespace batch required')
    from batchweaponiser.fmod import fmod_canonical_receipt_store as canonical
    binding=vars(journal).get('_canonical_store')
    if (type(binding) is not tuple or len(binding)!=3
            or type(binding[0]) is not canonical.CanonicalReceiptStore
            or type(binding[1]) is not FunctionType
            or canonical.require_implementation is not binding[1] or binding[1].__code__ is not binding[2]):
        raise ValueError('Original main-journal canonical namespace binding required')
    binding[1]()
    store=binding[0]
    if view.original is not store.owner:
        raise ValueError('Original main-journal same-store view required')
    if any(type(value) is not type(Path()) for value in (journal.directory,store.directory,view.directory)):
        raise ValueError('Exact main-journal physical directory paths required')
    chains=[]
    for chain in (journal._original_chain,view._original_chain,pool.directory_chain):
        if type(chain) is not list or not chain:
            raise ValueError('Original literal main-journal ancestor list required')
        for row in chain:
            if (type(row) is not tuple or len(row)!=2 or type(row[0]) is not str
                    or type(row[1]) is not tuple or len(row[1])!=4
                    or any(type(value) is not str for value in row[1])):
                raise ValueError('Complete literal main-journal ancestor identities required')
        chains.append(tuple(chain))
    if (journal.directory!=store.directory or journal.directory!=view.directory
            or chains[0]!=chains[1] or chains[0]!=chains[2]
            or store.root is not view.root or store.root is not store._root
            or type(store.index) is not tuple or len(store.index)!=2 or store.index is not store._index
            or type(store.index[1]) is not str or type(view.index_receipt) is not dict
            or type(view.index_receipt.get('sha256')) is not str or view.index_receipt['sha256']!=store.index[1]
            or type(view._armed) is not tuple or len(view._armed)!=4
            or view._armed is not view._original_arm or view._armed[0] is not pool):
        raise ValueError('Complete current main-journal namespace/view/root/index binding required')
    # _journal_namespace below MUST still invoke the fixed original verifier.
    # Every original _canonical(), body/index and permission guard follows;
    # do not recursively duplicate them in this ancestry-only predicate.
    return True


_MAIN_NAMESPACE_ENTRY=(_main_journal_namespace,_main_journal_namespace.__code__)


def _journal_namespace(journal):
    """Opt-in only: no active/same pinned owner means the original full chain.

    A selected comparison failure NEVER returns False or retries a path reader.
    The old path remains mandatory before acquisition and after scope closure.
    """
    pool=_active.get()
    if pool is None:return False
    if type(pool) is not _ReceiptCheckpoint:raise ValueError('Original receipt namespace owner required')
    try:
        if pool.journal is not journal:
            # A canonical view owns the SAME backing journal's original
            # ancestors. The main owner can use only the explicit already-owned
            # read-batch witness; unrelated owners keep the original full walk.
            if type(journal) is not _JOURNAL_TYPE or type(pool.journal) is _JOURNAL_TYPE:return False
            kind,_,_,_=_canonical_api();view=pool.journal
            if type(view) is not kind:return False
            if view.original is not journal:
                binding=_MAIN_NAMESPACE_ENTRY
                if type(binding) is not tuple or len(binding)!=2:
                    raise ValueError('Original main-journal namespace entry required')
                entry,code=binding
                if (_main_journal_namespace is not entry or type(entry) is not FunctionType
                        or entry.__code__ is not code):
                    raise ValueError('Original main-journal namespace entry changed')
                if not entry(journal,pool,view):return False
            elif view._binding[0] is not journal:return False
            if view.directory!=journal.directory or view._original_chain!=journal._original_chain:
                raise ValueError('Canonical backing namespace crosses its original directory chain')
        selection=pool._namespace_selection
        if type(selection) is not tuple or len(selection)!=1 or type(selection[0]) is not bool:
            raise ValueError('Original private namespace selection changed')
        proof=pool._namespace_identity
        if not selection[0]:
            if proof is not None:raise ValueError('Selected namespace cannot become unselected')
            return False
        if pool.directory is None:
            if proof is not None:raise ValueError('Unpinned namespace cannot have comparison evidence')
            return False
        from batchweaponiser.fmod.fmod_receipt_namespace_identity import verify
        entry=pool._namespace_verify
        if (type(entry) is not tuple or len(entry)!=2 or type(verify) is not FunctionType
                or verify is not entry[0] or verify.__code__ is not entry[1]):
            raise ValueError('Original selected namespace verifier changed')
        verify(proof)
        return True
    except BaseException:
        pool.failed=True
        raise


def _canonical_namespace_paths(store):
    """Ancestor evidence only, never Token/source/bytes or write authority.

    The producer's full _guard NEVER calls this route. A readonly binding may
    reuse an already armed original body/index pool's fresh native proof; no
    new handle, cross-scope cache, path adoption or relaxed file budget.
    """
    pool=_active.get()
    if pool is None:return False
    if type(pool) is not _ReceiptCheckpoint:raise ValueError('Original canonical path checkpoint required')
    from batchweaponiser.fmod.fmod_canonical_receipt_store import CanonicalReceiptStore,require_implementation
    require_implementation()
    if type(store) is not CanonicalReceiptStore:raise ValueError('Original canonical path producer required')
    kind,_,_,_=_canonical_api();view=pool.journal
    if type(view) is not kind or view.original is not store.owner:return False
    selection=pool._namespace_selection
    if type(selection) is not tuple or len(selection)!=1 or type(selection[0]) is not bool:
        pool.failed=True;raise ValueError('Original canonical namespace selection changed')
    if not selection[0] or pool.directory is None or view._armed is None:return False
    try:
        if (view.root is not store.root or view.index_receipt['sha256']!=store.index[1]
                or view.directory!=store.directory or pool.directory!=store.directory
                or view._armed[0] is not pool):
            raise ValueError('Current independently bound canonical body and index required')
        guard=vars(kind)['_guard']  # _canonical_api above verified original method/code.
        if type(guard) is not FunctionType or inspect.getattr_static(view,'_guard') is not guard:
            raise ValueError('Original canonical view guard required without shadowing')
        # Its ORIGINAL body performs the same entry namespace check before any
        # IO or user callback, plus held body/index/backing checks. Do not run
        # an immediately preceding duplicate proof. Pin dispatch first; no
        # instance override may substitute a no-op for that implication.
        guard(view)
        chain=tuple(pool.directory_chain);state_chain=store.scope[6]
        if (chain!=store.original[6] or type(state_chain) is not tuple or not state_chain
                or chain[:len(state_chain)]!=state_chain
                or type(store.state.root) is not type(Path())
                or Path(state_chain[-1][0])!=store.state.root
                or store.state.plan_dir(store.owner.contract['creation_plan']['id'])!=store.directory):
            raise ValueError('Complete original native ancestors do not cover canonical state and plan paths')
        # The Store used to repeat its backing namespace immediately after this
        # exit proof. Complete BOTH the fresh native proof and original backing
        # contract here, after body/index IO and ancestor comparison. This exact
        # helper cannot fall back to an unselected ordinary path check.
        from batchweaponiser.fmod import fmod_canonical_receipt_owner as canonical
        if '_guard' in object.__getattribute__(store.owner,'__dict__'):
            raise ValueError('Original backing journal guard cannot be shadowed by an instance callback')
        binding=_CANONICAL_BACKING_EXIT_ENTRY
        if (type(_CANONICAL_BACKING_EXIT_IDENTITY) is not tuple or len(_CANONICAL_BACKING_EXIT_IDENTITY)!=1
                or binding is not _CANONICAL_BACKING_EXIT_IDENTITY[0]
                or type(binding) is not tuple or len(binding)!=2 or type(binding[0]) is not FunctionType):
            raise ValueError('Original canonical backing exit binding changed')
        exit_guard,exit_code=binding
        if canonical._composed_backing_guard is not exit_guard or exit_guard.__code__ is not exit_code:
            raise ValueError('Original canonical backing exit guard changed')
        if exit_guard(view) is not True:
            raise ValueError('Canonical native ancestors changed during binding comparison')
        return True
    except BaseException:
        pool.failed=True;raise


def _read_window_receipt(journal,receipt):
    from batchweaponiser.fmod import fmod_readonly_receipt_window as window
    fixed,code=window._FIXED_ENTRY
    if window._fixed is not fixed or fixed.__code__ is not code:
        raise ValueError('Original readonly receipt implementation required')
    fixed()
    raw=window.try_read(journal,receipt)
    if type(raw) is not bytes:
        raise ValueError('Selected readonly receipt window cannot fall back')
    return raw


def read_original_receipt(journal,receipt):
    pool=_active.get()
    if _readonly_window_route is not _READONLY_WINDOW_ROUTE_IDENTITY[0]:
        raise ValueError('Original readonly receipt routing context required')
    selected_window=_readonly_window_route.get() is not None
    if selected_window and not (type(journal) is _JOURNAL_TYPE
            and '_canonical_store' in object.__getattribute__(journal,'__dict__')):
        return _read_window_receipt(journal,receipt)  # Refuse unknown journals, never legacy fallback.
    # Routing only; the fixed reader establishes and checks the complete
    # canonical binding before reading any record or accepting membership.
    if (type(journal) is _JOURNAL_TYPE
            and '_canonical_store' in object.__getattribute__(journal,'__dict__')):
        if pool is None:
            # Preserve the original standalone selector observation before
            # dispatch; there is no already-owned implementation seal here.
            _canonical_journal_store(journal)
        else:
            # The old selector also checked the live pool implementation via
            # its namespace proof. Keep that dispatch protection BEFORE the
            # reader call, without recursively doing another path observation.
            if type(pool) is not _ReceiptCheckpoint:
                raise ValueError('Original canonical receipt checkpoint required')
            entry,code=_IMPLEMENTATION_BINDING_ENTRY
            if _implementation_binding_api is not entry or entry.__code__ is not code:
                pool.failed=True;raise ValueError('Original receipt implementation entry changed')
            try:
                _,compare=entry()
                if inspect.getattr_static(pool,'_implementation') is not _CHECKPOINT_IMPLEMENTATION_DESCRIPTOR:
                    raise ValueError('Original receipt implementation entry was shadowed')
                if pool.implementation is not pool._original_implementation:
                    compare(pool.implementation,pool._implementation_binding)
                compare(pool._implementation(),pool._implementation_binding)
                entry()
            except BaseException:
                pool.failed=True;raise
        # Preserve EVERY original implementation comparison before dispatch.
        # Only the selected full binding/namespace IO is window-bracketed.
        if selected_window:return _read_window_receipt(journal,receipt)
        return _read_canonical_journal(journal,receipt,pool)
    if pool is None:return reports.read_complete_report(receipt)
    if pool.journal is not journal:raise ValueError('Original receipt checkpoint journal changed')
    return pool.read(receipt)
