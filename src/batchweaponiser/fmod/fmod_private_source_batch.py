"""Private physical source reader: original traversal, bounded source batches.

Directory resources remain owned/checked/closed on their original main thread.
Workers only query immutable read-only handle tickets through their OWN API.
Never permission, an SDK callback, a loader, or a cached source result.
"""
from concurrent.futures import ThreadPoolExecutor
import copyreg
import hashlib
import os
from pathlib import Path
import threading

from batchweaponiser.fmod import fmod_private_native_tree as native
from batchweaponiser.fmod import fmod_private_source_manifest as source
from batchweaponiser.fmod import fmod_source_manifest as policy
from batchweaponiser.fmod import fmod_source_sync as fs
from batchweaponiser.fmod.fmod_core import retain_failure_details
LIMITS=(policy.MAX_SOURCE_FILES,policy.MAX_SOURCE_ENTRIES,policy.MAX_SOURCE_BYTES)
MAX_RESOURCES=32
MAX_WORKERS=4

class ReadStopped(ValueError):
    pass


class _Epoch:
    def __init__(self,workers,max_slots,evidence):
        if not 1<=workers<=MAX_WORKERS or workers*max_slots>MAX_RESOURCES:raise ValueError('Original global resource bound required')
        self.lock=threading.RLock();self.pid=os.getpid();self.remaining=LIMITS[2]
        self.primary=None;self.errors=[];self.threads={};self.workers=workers;self.max_slots=max_slots
        self.active=0;self.peak=0;self.rows=[];self.evidence=evidence
        self._byte_account=(LIMITS[2],0);self._reservations=frozenset()
        evidence.update(complete=False,workers=workers,max_task_slots=max_slots,resource_limit=MAX_RESOURCES,
            threads_joined=False,resources_unknown=False)

    def check(self):
        _call_verify()
        if os.getpid()!=self.pid:raise ValueError('Source epoch process changed')
        if (self.remaining!=self._byte_account[0] or self.remaining+ self._byte_account[1]!=LIMITS[2]
                or self.active!=len(self._reservations) or not 0<=self.active<=MAX_WORKERS):
            error=ValueError('Private source control account changed');self.fail(error);raise error
        if self.primary is not None:raise ReadStopped('Prior source task failed; no continuation') from self.primary

    def fail(self,error):
        with self.lock:
            if self.primary is None:self.primary=error
            elif error is not self.primary:self.errors.append(error)

    def enter(self,path,slots):
        with self.lock:
            self.check()
            if slots>self.max_slots or self.active+slots>MAX_RESOURCES:raise ValueError('Source global resource reservation exceeded')
            self.active+=slots;self.peak=max(self.peak,self.active)
            thread=threading.current_thread();self.threads[id(thread)]=thread
            row=dict(path=str(path),slots=slots,bytes_read=0,file_state='not_opened',phase='parents',complete=False)
            self.rows.append(row);self._reservations=self._reservations|{id(row)};return row

    def read(self,stream,size,file_remaining,row):
        # Serialize just the actual bytes/debit. Other file metadata/IO may run
        # concurrently; no N-workers amplification of the original +1 probe.
        with self.lock:
            self.check()
            try:raw=stream.read(min(size,self.remaining+1))
            except BaseException as error:
                self.evidence['read_outcome_unknown']=True;self.fail(error);raise
            if type(raw) is not bytes:
                self.evidence['read_outcome_unknown']=True
                error=ValueError('Exact physical source bytes required');self.fail(error);raise error
            # Independent accounting is not derived from mutable diagnostics.
            self.remaining-=len(raw);row['bytes_read']+=len(raw)
            self._byte_account=(self.remaining,self._byte_account[1]+len(raw))
            if self.remaining<0 or len(raw)>file_remaining:
                error=ValueError('Original global/file source byte budget exceeded');self.fail(error);raise error
            return raw

    def leave(self,row,closed):
        with self.lock:
            if id(row) not in self._reservations:
                error=ValueError('Unknown or already released source reservation');self.fail(error);raise error
            if closed:
                self._reservations=self._reservations-{id(row)};self.active=len(self._reservations)
            else:self.evidence['resources_unknown']=True

    def summary(self):
        with self.lock:
            self.evidence.update(reserved_peak=self.peak,outstanding_reservations=self.active,
                physical_bytes_read=LIMITS[2]-self.remaining,tasks=list(self.rows),
                errors=[dict(type=type(error).__name__,message=str(error)) for error in self.errors])




class _Session(_Epoch):
    def __init__(self,evidence):
        super().__init__(MAX_WORKERS,1,evidence);self.parent_count=0;self.tickets=()
        self.local=threading.local();self.unknown_workers=False;self.total_peak=0;self.batches=[]
        self.in_batch=False;self.ticket_binding=None;self._binding=None
        # Empty task set is known closed, not an attempted/unknown shutdown.
        # Set false immediately BEFORE attempting each executor construction.
        evidence['threads_joined']=True

    def enter(self,path,slots=1):
        with self.lock:
            self.check()
            if self.parent_count+self.active+1>MAX_RESOURCES:raise ValueError('Global parents/files resource bound exceeded')
            row=super().enter(path,1);self.total_peak=max(self.total_peak,self.parent_count+self.active);return row

    def api(self):
        # Same physical queries, with existing read-only symbol verification
        # at every use. Do not build DLL/CFuncPtr reference cycles per worker.
        # This shares no file handle, source bytes or permission observation.
        if not hasattr(self.local,'api'):self.local.api=native._MetadataApi()
        return self.local.api

    def pins(self,api):
        # This is a lifetime check, NOT a cached filesystem observation. The
        # original main-thread directory traversal keeps every ancestor locked
        # continuously, joins path/native fields before dispatch, queries these
        # pins again after join, and still performs ALL original directory and
        # post-ALL-close checks. Workers never close/query a Capture object.
        with self.lock:
            self.check()
            if (not self.in_batch or self.unknown_workers or not self.tickets
                    or self.tickets is not self.ticket_binding or len(self.tickets)!=self.parent_count):
                raise ValueError('Live original directory ticket lifetime required')
            binding=self._binding
            if (type(binding) is not tuple or len(binding)!=3 or binding[1] is not self.tickets
                    or binding[2]!=self.parent_count or binding[0].session is not self
                    or binding[0]._batch_binding is not binding or binding[0].active!=self.parent_count):
                error=ValueError('Original directory ticket binding changed');self.fail(error);raise error


def _file(session,path,entry,volume):
    import msvcrt
    _call_verify()
    row=session.enter(path);stream=None;primary=None;result=None
    try:
        api=session.api();session.pins(api);before=fs._stamp(fs._plain(path,directory=False))
        row.update(phase='open',file_state='opening_unknown')
        stream=open(path,'rb',buffering=0);row['file_state']='held'
        opened=fs._stamp(os.fstat(stream.fileno()));handle=msvcrt.get_osfhandle(stream.fileno())
        identity,basic=api.info(handle)
        if (identity!=(volume,entry[-1]) or basic[5]!=1 or basic[6]
                or basic[4]!=int(before[3]) or opened[:5]+opened[6:]!=before[:5]+before[6:]):
            raise ValueError('Original path/FD/enumerated native file identity differs')
        with session.lock:
            session.check()
            if basic[4]>session.remaining:raise ValueError('Original source file exceeds remaining byte budget')
        count=0;digest=hashlib.sha256();row['phase']='bytes'
        while True:
            raw=session.read(stream,min(1024*1024,basic[4]-count+1),basic[4]-count,row)
            if not raw:break
            count+=len(raw);digest.update(raw)
        if (count!=basic[4] or api.info(handle)!=(identity,basic)
                or fs._stamp(os.fstat(stream.fileno()))!=opened):raise ValueError('Full original file metadata changed')
        result=dict(size=count,sha256=digest.hexdigest(),identity=list(before))
        session.pins(api)
    except BaseException as error:primary=error;session.fail(error)
    finally:
        if stream is not None:
            row['file_state']='closure_unknown'
            try:
                if stream.close() is not None or stream.closed is not True:raise ValueError('Unknown file close result')
                row['file_state']='closed'
            except BaseException as error:
                session.fail(error)
                if primary is None:primary=error
        session.leave(row,row['file_state'] in ('not_opened','closed'))
    if primary is not None:raise primary
    try:
        session.pins(api)
        if fs._stamp(fs._plain(path,directory=False))!=before:raise ValueError('Source changed after physical file close')
        row.update(phase='complete',complete=True,file_observation=result,
            native_identity=dict(volume=str(identity[0]),file_id_hex=identity[1].hex()))
        return result
    except BaseException as error:session.fail(error);raise


class _BatchCapture(source._SourceCapture):
    def __init__(self,root,budget,session):
        self.session=session;self._batch_binding=None;super().__init__(root,budget)

    @staticmethod
    def _implementation():
        return source._SourceCapture._implementation()+tuple((fn,fn.__code__) for fn in (
            _BatchCapture.__init__,_BatchCapture._implementation,_BatchCapture.close,_BatchCapture.directory,
            _BatchCapture.batch,_file,_Session.enter,_Session.api,_Session.pins,_verify,_call_verify))

    def close(self,row):
        # An interrupted join is NOT proof workers stopped using these handles.
        # Keep original pins and diagnostics, never close them out from under IO.
        if (self.pid!=os.getpid() or self.thread!=threading.get_ident()
                or self.thread_object is not threading.current_thread()):
            error=ValueError('Only original directory owner may close pins');self.session.fail(error);raise error
        if self.session.unknown_workers or self.session.in_batch:
            error=ValueError('Source workers not proven joined; directory pins retained');self.session.fail(error);raise error
        return super().close(row)

    def batch(self,jobs):
        if not jobs:return
        self.guard();session=self.session
        if self.source_count+len(jobs)>self.source_limit:raise ValueError('Original source file budget exceeded')
        with session.lock:
            session.check()
            if session.active:raise ValueError('Previous file batch has unclosed resources')
            session.parent_count=self.active;workers=min(MAX_WORKERS,MAX_RESOURCES-self.active)
            if workers<1:raise ValueError('Original directory/file resource budget exhausted')
            tickets=[]
            for row in self.resources:
                if row['state']!='held':continue
                if row['kind']!='directory':raise ValueError('Only original live directory resources may issue read tickets')
                identity,basic=self.api.info(row['handle']);path=Path(row['path'])
                stamp=fs._stamp(fs._plain(path,directory=True));fields=stamp[:3]+stamp[6:]
                if native._directory_chain_identity(identity,basic)!=fields:raise ValueError('Directory path/native ticket join differs')
                tickets.append((row['handle'],identity,fields))
            if len(tickets)!=self.active:raise ValueError('All original parent handles must stay live')
            session.tickets=tuple(tickets);session.ticket_binding=session.tickets;session.in_batch=True
            self._batch_binding=(self,session.tickets,self.active);session._binding=self._batch_binding
        self.source_count+=len(jobs);record=dict(workers=workers,parents=self.active,jobs=len(jobs),joined=False)
        session.batches.append(record);executor=None;futures=[];joined=False
        try:
            session.evidence['threads_joined']=False
            executor=ThreadPoolExecutor(max_workers=workers,thread_name_prefix='fmod-source-batch')
            futures=[(path,executor.submit(_file,session,path,entry,volume)) for path,entry,volume in jobs]
            for path,future in futures:
                try:self.files[self.relative(path)]=future.result()
                except BaseException as error:session.fail(error)
        except BaseException as error:session.fail(error)
        finally:
            if executor is not None:
                try:
                    if executor.shutdown(wait=True,cancel_futures=True) is not None:raise ValueError('Unknown worker shutdown result')
                    joined=True
                except BaseException as error:session.fail(error)
            record['joined']=joined
            if not joined:
                session.unknown_workers=True;session.evidence['resources_unknown']=True
            if joined and any(thread.is_alive() for thread in session.threads.values()):
                session.unknown_workers=True;session.fail(ValueError('Source worker still alive after shutdown'))
            if joined and not session.unknown_workers:session.in_batch=False
            session.summary();session.evidence.update(total_resource_peak=session.total_peak,batches=session.batches,
                threads_joined=not session.unknown_workers)
        if session.primary is not None:raise session.primary
        _call_verify()
        if session.active or any(not future.done() for _,future in futures):raise ValueError('Full source batch closure required')
        for handle,expected,fields in session.tickets:
            identity,basic=self.api.info(handle)
            if identity!=expected or native._directory_chain_identity(identity,basic)!=fields:
                raise ValueError('Original directory pin changed across file batch')
        self.bytes=session.remaining;self.guard()

    def directory(self,path,expected=None,volume=None):
        self.guard();before=fs._stamp(fs._plain(path,directory=True));row=self.open(path,True);primary=None
        try:
            identity,basic=self.api.info(row['handle'])
            if (not basic[6] or identity in self.directory_ids or expected is not None and identity!=(volume,expected[-1])):
                raise ValueError('Original directory identity/cycle differs')
            self.directory_ids.add(identity);relative=self.relative(path);self.directories[relative]=list(before)
            budget={'entries':self.entries};children=self.api.listing(row['handle'],budget);self.entries=budget['entries'];jobs=[]
            for name,entry in sorted(children.items()):
                child=path/name;relative=self.relative(child);key=fs._key(relative)
                if key in self.names:raise ValueError('Original case/Unicode collision')
                self.names.add(key)
                if entry[3]&0x10:
                    self.batch(jobs);jobs=[];fs.normalize_asset_subdir(relative);self.directory(child,entry,identity[0])
                elif child.suffix.casefold() in ('.py','.js'):jobs.append((child,entry,identity[0]))
                else:self.file(child,entry,identity[0])
            self.batch(jobs)
            after=self.api.listing(row['handle'],{'entries':native.MAX_CONTENT_FILES})
            def membership(values):return {name:(entry[3]&0x10,entry[-1]) for name,entry in values.items()}
            if (membership(after)!=membership(children) or self.api.info(row['handle'])!=(identity,basic)
                    or fs._stamp(fs._plain(path,directory=True))!=before):raise ValueError('Original full directory changed')
        except BaseException as error:primary=error;raise
        finally:
            try:self.close(row)
            except BaseException as cleanup:
                if primary is None:raise
                primary.batch_directory_cleanup_error=cleanup


def read_batch_source(*,evidence=None):
    """Two fresh complete byte passes. Never permission or cached source."""
    if evidence is None:evidence={}
    if type(evidence) is not dict or evidence:raise ValueError('Empty caller diagnostic dict required')
    evidence.update(complete=False,manifest_available=False,phase='roots',passes=[],
        limits=dict(files=LIMITS[0],entries=LIMITS[1],bytes=LIMITS[2]),
        source_contents_returned=False,authority_cached=False,release_authorized=False,
        authoring_authorized=False,native_qualified=False,default_reader_modified=False)
    try:
        # Entry cannot delegate through a rebound verifier name.
        function,code=_ORIGINAL_VERIFY
        if function.__code__ is not code:raise ValueError('Fixed private source verifier changed')
        function()
        roots=policy._package_roots()
        if (type(roots) is not dict or set(roots)!={'batchweaponiser'}
                or LIMITS!=(policy.MAX_SOURCE_FILES,policy.MAX_SOURCE_ENTRIES,policy.MAX_SOURCE_BYTES)):
            raise ValueError('Original exact source roots/limits required')
        roots={label:fs._root(str(root)) for label,root in roots.items()}
        for root in roots.values():native.metadata_symbols.MetadataWindows().require_fixed_drive(root)
        chains={label:fs._chain(root) for label,root in roots.items()};passes=[]
        for phase in (1,2):
            evidence['phase']='physical_pass_'+str(phase)
            record={'captures':{}};evidence['passes'].append(record);session=_Session(record)
            budget=dict(files=LIMITS[0],entries=LIMITS[1],bytes=LIMITS[2]);trees={};manifest={}
            for label,root in sorted(roots.items()):
                capture=None;primary=None
                try:
                    capture=_BatchCapture(root,budget,session);tree=capture.run()['tree'];trees[label]=tree
                except BaseException as error:primary=error;raise
                finally:
                    try:
                        session.summary()
                        if capture is not None:
                            record['captures'][label]=capture.evidence()
                            if capture.active:
                                record['resources_unknown']=True
                                record['retained_parent_resources']=record['captures'][label]
                    except BaseException as diagnostic:
                        record['resources_unknown']=True
                        record['capture_diagnostic_failure']=dict(type=type(diagnostic).__name__,message=str(diagnostic))
                        if primary is None:raise
                        primary.source_batch_capture_diagnostic_error=diagnostic
                budget.update(files=budget['files']-capture.source_count,entries=capture.entries,bytes=session.remaining)
                manifest.update({label+'/'+name:value['sha256'] for name,value in tree['files'].items()
                    if Path(name).suffix.casefold() in ('.py','.js')})
            for label,tree in trees.items():
                fs._recheck_tree(tree)
                if fs._chain(roots[label])!=chains[label]:raise ValueError('Original phase root chain changed')
            policy.require_layout(manifest)
            if not manifest or any(not any(name.startswith(label+'/') for name in manifest) for label in roots):
                raise ValueError('Both full source package manifests required')
            record['complete']=True;passes.append((trees,dict(sorted(manifest.items()))))
        if passes[0]!=passes[1]:raise ValueError('Source changed across two full byte passes')
        evidence['phase']='final_roots'
        if policy._package_roots()!=roots:raise ValueError('Source package roots rebound')
        for label,tree in passes[-1][0].items():
            fs._recheck_tree(tree)
            if fs._root(str(roots[label]))!=roots[label] or fs._chain(roots[label])!=chains[label]:raise ValueError('Original final namespace changed')
        _call_verify()
        evidence.update(complete=True,manifest_available=True,phase='complete');return passes[-1][-1]
    except BaseException as error:
        evidence['state_uncertain']=any(row.get('resources_unknown') or row.get('read_outcome_unknown')
            or not row.get('threads_joined',True) for row in evidence['passes'])
        try:error.source_batch_failure=evidence
        except BaseException as attachment:evidence['error_attachment_failure']=type(attachment).__name__
        try:retain_failure_details(error,private_source_manifest_failure=evidence)
        except BaseException as diagnostic:error.private_source_manifest_diagnostic_error=diagnostic
        raise


# Definition identities are not cached observations or permission. These
# include every fixed worker/control method, not just main Capture methods.
def _verify():
    if (type(_CLASS_BINDINGS) is not tuple or _CLASS_BINDINGS is not _CLASS_BINDING_ROOT[0]
            or type(_FIXED) is not tuple or _FIXED is not _FIXED_ROOT[0]):
        raise ValueError('Fixed private source batch binding table changed')
    for name,cls,names,bases,slots in _CLASS_BINDINGS:
        if globals().get(name) is not cls or type(cls) is not type:
            raise ValueError('Fixed private source batch class changed: '+name)
        fields=type.__getattribute__(cls,'__dict__')
        if (tuple(fields)!=names or type.__getattribute__(cls,'__bases__')!=bases
                or fields.get('__slotnames__') is not slots or type(slots) is not list or slots):
            raise ValueError('Fixed private source batch class storage changed: '+name)
    for owner,name,function,code in _FIXED:
        # Every class row names an OWN member. Static own storage must be read
        # before invoking descriptors or permitting an inherited shadow.
        current=globals().get(name) if owner is None else type.__getattribute__(owner,'__dict__').get(name)
        if type(current) is staticmethod:current=current.__func__
        if current is not function or function.__code__ is not code:
            raise ValueError('Fixed private source batch implementation changed: '+name)
    if (LIMITS!=_ORIGINAL_LIMITS or MAX_RESOURCES!=32 or MAX_WORKERS!=4
            or LIMITS!=(policy.MAX_SOURCE_FILES,policy.MAX_SOURCE_ENTRIES,policy.MAX_SOURCE_BYTES)):
        raise ValueError('Original private source batch limits changed')


def _call_verify():
    function,code=_ORIGINAL_VERIFY
    if _verify is not function or function.__code__ is not code:
        raise ValueError('Fixed private source verifier changed')
    function()


_ORIGINAL_LIMITS=LIMITS
# Initialize Python's ordinary deepcopy metadata before freezing class shape;
# these classes have no slots. No instance/control/permission field is added.
for _cls in (_Epoch,_Session,_BatchCapture):copyreg._slotnames(_cls)
_CLASS_BINDINGS=tuple((name,globals()[name],tuple(vars(globals()[name])),
    type.__getattribute__(globals()[name],'__bases__'),vars(globals()[name])['__slotnames__'])
    for name in ('_Epoch','_Session','_BatchCapture'))
_CLASS_BINDING_ROOT=(_CLASS_BINDINGS,)
_FIXED=tuple((None,name,globals()[name],globals()[name].__code__) for name in
    ('_verify','_call_verify','_file','read_batch_source'))+tuple(
    (cls,name,value,value.__code__) for cls in (_Epoch,_Session,_BatchCapture)
    for name,descriptor in vars(cls).items()
    for value in (descriptor.__func__ if isinstance(descriptor,staticmethod) else descriptor,)
    if callable(value) and hasattr(value,'__code__'))
_FIXED_ROOT=(_FIXED,)
_ORIGINAL_VERIFY=(_verify,_verify.__code__)
