"""Unselected bounded Metadata IO experiment. No permission/SDK/write cache.

Main thread owns every original directory and post-close check. Each worker
executes the ORIGINAL native Capture.file with its own API/descriptor state.
Only its read/debit is serialized against one original global byte budget.
"""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import threading

from batchweaponiser.fmod import fmod_private_native_tree as native
from batchweaponiser.fmod import fmod_source_sync as fs
from batchweaponiser.fmod.fmod_core import retain_failure_details

MAX_WORKERS=4
_NATIVE_API=native._Api


def _verify():
    # Fresh lookups on EVERY check, source-level unrolled to avoid repeated
    # dynamic globals/getattr dispatch. No cached success, files or authority.
    # The AST regression requires exact coverage/order of the original _FIXED.
    (f0, c0, f1, c1, f2, c2, f3, c3, f4, c4, f5, c5, f6, c6, f7, c7, f8, c8, f9, c9, f10, c10, f11, c11, f12, c12, f13, c13, f14, c14, f15, c15, f16, c16, f17, c17, f18, c18, f19, c19, f20, c20, f21, c21, f22, c22, f23, c23, f24, c24, f25, c25, f26, c26, f27, c27, f28, c28, f29, c29, f30, c30, f31, c31, f32, c32, f33, c33) = _FLAT
    try:
        if _verify is not f0 or f0.__code__ is not c0:
            raise ValueError('Fixed private Metadata batch implementation changed: _verify')
        if _call_verify is not f1 or f1.__code__ is not c1:
            raise ValueError('Fixed private Metadata batch implementation changed: _call_verify')
        if _file is not f2 or f2.__code__ is not c2:
            raise ValueError('Fixed private Metadata batch implementation changed: _file')
        if _group is not f3 or f3.__code__ is not c3:
            raise ValueError('Fixed private Metadata batch implementation changed: _group')
        if read_batch_metadata is not f4 or f4.__code__ is not c4:
            raise ValueError('Fixed private Metadata batch implementation changed: read_batch_metadata')
        if _Session.__init__ is not f5 or f5.__code__ is not c5:
            raise ValueError('Fixed private Metadata batch implementation changed: __init__')
        if _Session.check is not f6 or f6.__code__ is not c6:
            raise ValueError('Fixed private Metadata batch implementation changed: check')
        if _Session.fail is not f7 or f7.__code__ is not c7:
            raise ValueError('Fixed private Metadata batch implementation changed: fail')
        if _Session.pins is not f8 or f8.__code__ is not c8:
            raise ValueError('Fixed private Metadata batch implementation changed: pins')
        if _Session.enter is not f9 or f9.__code__ is not c9:
            raise ValueError('Fixed private Metadata batch implementation changed: enter')
        if _Session.api_owner is not f10 or f10.__code__ is not c10:
            raise ValueError('Fixed private Metadata batch implementation changed: api_owner')
        if _Session.read is not f11 or f11.__code__ is not c11:
            raise ValueError('Fixed private Metadata batch implementation changed: read')
        if _Session.leave is not f12 or f12.__code__ is not c12:
            raise ValueError('Fixed private Metadata batch implementation changed: leave')
        if _Session.release_closed_owner is not f13 or f13.__code__ is not c13:
            raise ValueError('Fixed private Metadata batch implementation changed: release_closed_owner')
        if _Session.evidence is not f14 or f14.__code__ is not c14:
            raise ValueError('Fixed private Metadata batch implementation changed: evidence')
        if _WorkerApi.__init__ is not f15 or f15.__code__ is not c15:
            raise ValueError('Fixed private Metadata batch implementation changed: __init__')
        if _WorkerApi.__bool__ is not f16 or f16.__code__ is not c16:
            raise ValueError('Fixed private Metadata batch implementation changed: __bool__')
        if _WorkerApi.require is not f17 or f17.__code__ is not c17:
            raise ValueError('Fixed private Metadata batch implementation changed: require')
        if _WorkerApi.begin is not f18 or f18.__code__ is not c18:
            raise ValueError('Fixed private Metadata batch implementation changed: begin')
        if _WorkerApi.get is not f19 or f19.__code__ is not c19:
            raise ValueError('Fixed private Metadata batch implementation changed: get')
        if _WorkerApi.end is not f20 or f20.__code__ is not c20:
            raise ValueError('Fixed private Metadata batch implementation changed: end')
        if _WorkerApi.close is not f21 or f21.__code__ is not c21:
            raise ValueError('Fixed private Metadata batch implementation changed: close')
        if _WorkerApi.evidence is not f22 or f22.__code__ is not c22:
            raise ValueError('Fixed private Metadata batch implementation changed: evidence')
        if _Worker.__init__ is not f23 or f23.__code__ is not c23:
            raise ValueError('Fixed private Metadata batch implementation changed: __init__')
        if _Worker._make_api is not f24 or f24.__code__ is not c24:
            raise ValueError('Fixed private Metadata batch implementation changed: _make_api')
        if _Worker._implementation is not f25 or f25.__code__ is not c25:
            raise ValueError('Fixed private Metadata batch implementation changed: _implementation')
        if _Worker.guard is not f26 or f26.__code__ is not c26:
            raise ValueError('Fixed private Metadata batch implementation changed: guard')
        if _Worker.read_block is not f27 or f27.__code__ is not c27:
            raise ValueError('Fixed private Metadata batch implementation changed: read_block')
        if _BatchCapture.__init__ is not f28 or f28.__code__ is not c28:
            raise ValueError('Fixed private Metadata batch implementation changed: __init__')
        if _BatchCapture._implementation is not f29 or f29.__code__ is not c29:
            raise ValueError('Fixed private Metadata batch implementation changed: _implementation')
        if _BatchCapture.guard is not f30 or f30.__code__ is not c30:
            raise ValueError('Fixed private Metadata batch implementation changed: guard')
        if _BatchCapture.close is not f31 or f31.__code__ is not c31:
            raise ValueError('Fixed private Metadata batch implementation changed: close')
        if _BatchCapture.batch is not f32 or f32.__code__ is not c32:
            raise ValueError('Fixed private Metadata batch implementation changed: batch')
        if _BatchCapture.directory is not f33 or f33.__code__ is not c33:
            raise ValueError('Fixed private Metadata batch implementation changed: directory')
    except (AttributeError, NameError):
        # Rare missing attributes retain the ORIGINAL named fail-closed path.
        for owner,name,function,code in _FIXED:
            current=globals().get(name) if owner is None else getattr(owner,name,None)
            if current is not function or function.__code__ is not code:
                raise ValueError('Fixed private Metadata batch implementation changed: '+name)
        raise ValueError('Fixed private Metadata batch implementation lookup changed')
    if MAX_WORKERS!=4 or native.MAX_RESOURCES!=32 or native._Api is not _NATIVE_API:
        raise ValueError('Original global Metadata resource bound required')


def _call_verify():
    function,code=_ORIGINAL_VERIFY
    if _verify is not function or function.__code__ is not code:
        raise ValueError('Fixed private Metadata verifier changed')
    function()


class _Session:
    def __init__(self,owner):
        self.owner=owner;self.lock=threading.RLock();self.pid=os.getpid()
        self.remaining=owner.bytes;self.initial=owner.bytes;self.debit=0
        self.primary=None;self.errors=[];self.active=set();self.peak=0
        self.in_batch=False;self.unknown_workers=False;self.tickets=()
        self.binding=None;self.tasks=[];self.threads={};self.joined=True;self.read_unknown=False
        self.api_owners={};self.api_contexts=[]
        self.api_selection=owner._api_selection[0];self.released=False
        self.coordinator_active=False;self.coordinator_groups=0
        self.namespace=owner.namespace
        outer=None if self.namespace is None else self.namespace.owner
        self.outer_binding=None if outer is None else (outer,tuple((row,row['handle']) for row in outer.resources))

    def check(self):
        _call_verify()
        if self.released:raise ValueError('Completed Metadata execution graph cannot be reused')
        if (type(self.coordinator_active) is not bool or self.coordinator_active
                and (self.namespace is None or threading.current_thread() is not self.owner.thread_object)):
            raise ValueError('Original Metadata coordinator group changed')
        selected=self.owner._api_selection
        if (selected is not self.owner._original_api_selection or type(selected) is not tuple
                or len(selected)!=1 or type(selected[0]) is not bool or selected[0] is not self.api_selection):
            raise ValueError('Original explicit worker API selection changed')
        if (self.pid!=os.getpid() or self.remaining+self.debit!=self.initial
                or self.remaining<0 or len(self.active)>MAX_WORKERS):
            raise ValueError('Private Metadata process/byte/resource account changed')
        if self.primary is not None:raise ValueError('Prior Metadata worker failed') from self.primary

    def fail(self,error):
        with self.lock:
            if self.primary is None:self.primary=error
            elif self.primary is not error:self.errors.append(error)

    def pins(self):
        # Never invoke a main-thread Capture.guard from a worker. The immutable
        # tickets are a lifetime binding, not a cached filesystem observation.
        if (not self.in_batch or self.unknown_workers or self.binding is None
                or self.binding!=(self.owner,self.tickets,self.owner.active)
                or not self.tickets or len(self.tickets)!=self.owner.active
                or len([row for row in self.owner.resources if row['state']=='held'])!=self.owner.active):
            raise ValueError('Original directory tickets are no longer held')
        if self.owner.namespace is not self.namespace:
            raise ValueError('Original Metadata outer namespace changed')
        if self.namespace is None:return 0
        outer,rows=self.outer_binding
        if (self.namespace.owner is not outer or self.namespace.closed or outer.active!=len(rows)
                or len(outer.resources)!=len(rows)
                or any(current is not row or row['handle']!=handle or row['state']!='held'
                    for current,(row,handle) in zip(outer.resources,rows))):
            raise ValueError('Original outer namespace pins are no longer held')
        return outer.active

    def enter(self,path):
        with self.lock:
            self.check();outer=self.pins()
            if outer+self.owner.active+len(self.active)+1>32 or len(self.active)>=MAX_WORKERS:
                raise ValueError('Global directory/file resource limit exceeded')
            context=self.api_owner()
            if context is not None and context.active is not None:raise ValueError('Worker API file cannot reenter')
            thread=threading.current_thread()
            if self.coordinator_active and thread is not self.owner.thread_object:
                raise ValueError('Foreign thread cannot enter Metadata coordinator group')
            row=dict(path=str(path),capture=None,closed_evidence=None,complete=False)
            self.tasks.append(row);self.active.add(id(row))
            self.peak=max(self.peak,outer+self.owner.active+len(self.active))
            if not self.coordinator_active:self.threads[id(thread)]=thread
            if context is not None:context.begin(row)
            return row

    def api_owner(self):
        if not self.owner._api_selection[0]:return None
        value=self.api_owners.get(threading.current_thread())
        if type(value) is not _WorkerApi:raise ValueError('Original worker API context required')
        value.require(self);return value

    def read(self,capture,row,size,file_size,count):
        # One global EOF/+1 account, not one extra byte per concurrent worker.
        # Like the original reader, a failed read has an unknown outcome.
        with self.lock:
            self.check();self.pins()
            if count==0 and file_size>self.remaining:
                error=ValueError('Original Metadata file exceeds remaining byte budget before read')
                self.fail(error);raise error
            try:raw=os.read(row['descriptor'],min(size,self.remaining+1))
            except BaseException as error:self.read_unknown=True;self.fail(error);raise
            if type(raw) is not bytes:
                self.read_unknown=True;raise ValueError('Exact Metadata bytes required')
            self.remaining-=len(raw);self.debit+=len(raw)
            if self.remaining<0:
                # The original file routine retains these last received bytes
                # before reporting its own budget error. Do not discard them.
                if capture.keep_content:row['partial'].append(raw)
                error=ValueError('Original global Metadata byte budget exceeded')
                self.fail(error);raise error
            return raw

    def leave(self,row):
        with self.lock:
            capture=row['capture']
            if capture is None or not capture.active and all(item['state']=='closed' for item in capture.resources):
                self.active.remove(id(row))
                if self.owner._api_selection[0]:self.api_owner().end(row)
            # Unknown acquisition/transfer/close retains its global reservation.

    def release_closed_owner(self):
        # Success ONLY, after run() performed all original post-close checks.
        # Keep complete immutable bytes/diagnostics; discard no evidence. This
        # just breaks closed execution back-references, avoiding GC-dependent
        # retention of all captured Metadata and per-file diagnostic graphs.
        with self.lock:
            self.check();owner=self.owner;owner.guard()
            if (not owner.attempted or owner.failed or owner.active
                    or any(row['state']!='closed' for row in owner.resources)
                    or self.in_batch or self.coordinator_active or self.unknown_workers or self.active or self.read_unknown
                    or not self.joined or self.api_owners
                    or any(thread.is_alive() for thread in self.threads.values())
                    or any(not row['complete'] or row['capture'] is not None for row in self.tasks)
                    or any(value.session is not self or not value.closed or not value.close_attempted
                        or value.active is not None or value.api is not None or value.binding is not None
                        for value in self.api_contexts)):
                raise ValueError('Only fully checked and closed Metadata execution graphs may be released')
            self.released=True  # Poison reuse BEFORE breaking any reference.
            self.owner=None;self.binding=None
            for value in self.api_contexts:value.session=None

    def evidence(self):
        return dict(complete=False,physical_bytes_read=self.debit,remaining_bytes=self.remaining,
            peak_resources=self.peak,outstanding_reservations=len(self.active),
            threads_joined=self.joined and not self.unknown_workers,
            state_uncertain=bool(self.active or self.unknown_workers or self.read_unknown
                or any(not value.closed for value in self.api_contexts)),
            worker_api_reuse=self.api_selection,execution_graph_released=self.released,
            coordinator_groups=self.coordinator_groups,coordinator_active=self.coordinator_active,
            api_contexts=[value.evidence() for value in self.api_contexts],
            tasks=[dict(path=row['path'],complete=row['complete'],
                capture=row['closed_evidence'] if row['capture'] is None else row['capture'].evidence()) for row in self.tasks],
            errors=[dict(type=type(error).__name__,message=str(error)) for error in self.errors],
            authoring_authorized=False,native_qualified=False,release_authorized=False)


class _WorkerApi:
    """Thread/group-local DLL bindings ONLY. No file/permission/native result."""
    def __init__(self,session):
        _call_verify();session.check();session.pins()
        if session.owner.implementation!=_BatchCapture._implementation():
            raise ValueError('Original native API implementation changed before construction')
        self.session=session;self.pid=os.getpid();self.thread=threading.current_thread()
        self.active=None;self.closed=False;self.close_attempted=False;self.files=0
        self.api=(native._MetadataApi() if session.namespace is not None else _NATIVE_API())
        self.binding=(self.api,self.api.windows,self.api.kernel)

    def __bool__(self):raise TypeError('Worker API bindings are not authority')

    def require(self,session):
        _call_verify()
        if (self.session is not session or self.pid!=os.getpid() or self.thread is not threading.current_thread()
                or self.closed or self.close_attempted
                or type(self.api) is not (native._MetadataApi if session.namespace is not None else _NATIVE_API)
                or self.api is not self.binding[0] or self.api.windows is not self.binding[1]
                or self.api.kernel is not self.binding[2] or self.api.windows.kernel is not self.binding[2]
                or set(vars(self.api))!={'windows','kernel'}):
            raise ValueError('Original worker API owner/thread/lifetime/bindings changed')

    def begin(self,row):
        self.require(self.session)
        if self.active is not None:raise ValueError('Worker API cannot nest file captures')
        self.active=row

    def get(self,session):
        self.require(session)
        if self.active is None:raise ValueError('Worker API needs its original current file')
        return self.api

    def end(self,row):
        self.require(self.session)
        if self.active is not row:raise ValueError('Original worker API file binding changed')
        self.active=None;self.files+=1

    def close(self):
        self.require(self.session);self.close_attempted=True
        if self.active is not None:raise ValueError('Worker file closure unknown; API evidence retained')
        self.closed=True;self.api=None;self.binding=None

    def evidence(self):
        return dict(files=self.files,closed=self.closed,close_attempted=self.close_attempted,
            active_file=None if self.active is None else self.active['path'],
            bindings_released=self.api is None,authority_cached=False,file_results_cached=False)


class _Worker(native._Capture):
    def __init__(self,owner,session):
        self.session=session;self.api_owner=session.api_owner();self._original_api_owner=self.api_owner
        super().__init__(owner.root,owner.entries,session.initial,owner.keep_content)

    def _make_api(self):
        return super()._make_api() if self.api_owner is None else self.api_owner.get(self.session)

    @staticmethod
    def _implementation():return native._Capture._implementation()+_IMPLEMENTATION

    def guard(self):
        _call_verify()
        if self.api_owner is not self._original_api_owner:raise ValueError('Original worker API binding changed')
        if self.api_owner is not None:self.api_owner.require(self.session)
        return super().guard()

    def read_block(self,row,size,file_size,count):return self.session.read(self,row,size,file_size,count)


_Worker._api_factory_binding=(_Worker._make_api,_Worker._make_api.__code__)


def _file(session,path,entry,volume):
    task=session.enter(path);capture=None;primary=None
    try:
        capture=_Worker(session.owner,session);task['capture']=capture
        # No scan/run here: original parent pins belong to the main traversal.
        capture.file(path,entry,volume)
        with session.lock:session.check();session.pins()
        task['complete']=True
        return capture.files,capture.content
    except BaseException as error:primary=error;session.fail(error);raise
    finally:
        try:
            session.leave(task)
            if task['complete']:
                # Only this file's fresh capture. Never accumulate a worker's
                # previous file bytes/resources into every later diagnostic.
                task['closed_evidence']=capture.evidence();task['capture']=None
        except BaseException as cleanup:
            task['complete']=False;session.fail(cleanup)
            if primary is None:raise
            primary.metadata_worker_cleanup_error=cleanup


def _group(session,jobs):
    """At most four bounded Futures; every file still has a NEW capture."""
    owner=None;primary=None;files={};content={};thread=threading.current_thread()
    try:
        owner=_WorkerApi(session)
        with session.lock:
            session.check();session.pins()
            if thread in session.api_owners:raise ValueError('Worker API group cannot reenter')
            session.api_owners[thread]=owner;session.api_contexts.append(owner)
        for path,entry,volume in jobs:
            observed,raw=_file(session,path,entry,volume);files.update(observed);content.update(raw)
        return files,content
    except BaseException as error:primary=error;session.fail(error);raise
    finally:
        if owner is not None:
            try:owner.close()
            except BaseException as cleanup:
                session.fail(cleanup)
                if primary is None:raise
                primary.metadata_worker_api_cleanup_error=cleanup
            finally:
                if owner.closed:
                    with session.lock:
                        if session.api_owners.get(thread) is owner:session.api_owners.pop(thread)


class _BatchCapture(native._Capture):
    def __init__(self,root,max_entries,max_bytes,keep,*,_reuse_worker_api=False,namespace=None):
        if type(_reuse_worker_api) is not bool:raise ValueError('Exact private worker API selection required')
        if namespace is not None and (type(namespace) is not native._ContentRound or namespace.owner._path_scope is not None):
            raise ValueError('Only original unscoped content namespace may own this batch')
        self._api_selection=(_reuse_worker_api,);self._original_api_selection=self._api_selection
        if namespace is None:super().__init__(root,max_entries,max_bytes,keep)
        else:super().__init__(root,max_entries,max_bytes,keep,namespace=namespace)
        self.session=_Session(self)

    @staticmethod
    def _implementation():return native._Capture._implementation()+_IMPLEMENTATION

    def guard(self):
        _call_verify();return super().guard()

    def close(self,row):
        session=self.session
        if (self.pid!=os.getpid() or self.thread!=threading.get_ident()
                or self.thread_object is not threading.current_thread()):
            error=ValueError('Only original Metadata owner may close directory pins');session.fail(error);raise error
        if session.in_batch or session.unknown_workers or session.active or session.api_owners:
            error=ValueError('Metadata worker closure unknown; directory pins retained');session.fail(error);raise error
        return super().close(row)

    def batch(self,jobs):
        if not jobs:return
        self.guard();session=self.session
        with session.lock:
            session.check()
            tickets=[]
            for row in self.resources:
                if row['state']=='closed':continue
                if row['state']!='held' or row['kind']!='directory':
                    raise ValueError('All original directory resources must stay held')
                identity,basic=self.api.info(row['handle'])
                fields=fs._stamp(fs._plain(Path(row['path']),directory=True))
                if native._directory_chain_identity(identity,basic)!=fields[:3]+fields[6:]:
                    raise ValueError('Original directory path/native ticket differs')
                tickets.append((row['handle'],identity,fields[:3]+fields[6:]))
            outer=0 if self.namespace is None else self.namespace.owner.active
            workers=min(MAX_WORKERS,32-self.active-outer)
            if workers<1:raise ValueError('Original global Metadata resources exhausted')
            session.tickets=tuple(tickets);session.binding=(self,session.tickets,self.active)
            session.in_batch=True;session.joined=False
        executor=None;joined=False
        try:
            if self.namespace is not None and len(jobs)<=MAX_WORKERS:
                # Same per-file _Worker/capture/diagnostics and shared debit,
                # no executor/owned worker thread for a bounded tiny group.
                session.coordinator_active=True;session.coordinator_groups+=1
                try:
                    files,content=_group(session,tuple(jobs));self.files.update(files);self.content.update(content)
                finally:
                    session.coordinator_active=False;joined=True
            else:
                executor=ThreadPoolExecutor(max_workers=workers,thread_name_prefix='fmod-metadata-batch')
                # Bound pending Futures as well as native handles. Full per-file
                # diagnostics remain, but no unbounded queued execution graph.
                batches=([tuple(jobs[index::workers]) for index in range(min(workers,len(jobs)))]
                         if self._api_selection[0] else None)
                for start in (range(1) if batches is not None else range(0,len(jobs),workers)):
                    futures=[]
                    if batches is not None:
                        for group in batches:futures.append(executor.submit(_group,session,group))
                    else:
                        for path,entry,volume in jobs[start:start+workers]:
                            futures.append(executor.submit(_file,session,path,entry,volume))
                    for future in futures:
                        try:
                            files,content=future.result();self.files.update(files);self.content.update(content)
                        except BaseException as error:session.fail(error)
                    if session.primary is not None:break
        except BaseException as error:session.fail(error)
        finally:
            if executor is not None:
                try:
                    if executor.shutdown(wait=True,cancel_futures=True) is not None:raise ValueError('Unknown Metadata shutdown result')
                    joined=True
                except BaseException as error:session.fail(error)
            session.joined=joined
            if not joined or any(thread.is_alive() for thread in session.threads.values()):
                session.unknown_workers=True
            if joined and not session.unknown_workers:session.in_batch=False
        if session.primary is not None:raise session.primary
        session.check()
        if session.active or session.unknown_workers or session.api_owners:
            raise ValueError('Complete Metadata worker closure required')
        for handle,expected,fields in session.tickets:
            identity,basic=self.api.info(handle)
            if identity!=expected or native._directory_chain_identity(identity,basic)!=fields:
                raise ValueError('Original directory pin changed across Metadata batch')
        self.bytes=session.remaining;self.guard()

    def directory(self,path,expected=None,volume=None):
        self.guard();before=fs._stamp(fs._plain(path,directory=True));row=self.open(path,True);primary=None
        try:
            identity,basic=self.api.info(row['handle'])
            if (not basic[6] or identity in self.directory_ids
                    or expected is not None and identity!=(volume,expected[-1])):
                raise ValueError('Original Metadata directory identity/cycle differs')
            self.directory_ids.add(identity);self.directories[self.relative(path)]=list(before)
            budget={'entries':self.entries};children=self.api.listing(row['handle'],budget);self.entries=budget['entries'];jobs=[]
            for name,entry in sorted(children.items()):
                child=path/name;relative=self.relative(child);key=fs._key(relative)
                if key in self.names:raise ValueError('Original Metadata case/Unicode collision')
                self.names.add(key)
                if entry[3]&0x10:
                    self.batch(jobs);jobs=[];fs.normalize_asset_subdir(relative);self.directory(child,entry,identity[0])
                else:jobs.append((child,entry,identity[0]))
            self.batch(jobs)
            after=self.api.listing(row['handle'],{'entries':native.MAX_CONTENT_FILES})
            def members(values):return {name:(entry[3]&0x10,entry[-1]) for name,entry in values.items()}
            if (members(after)!=members(children) or self.api.info(row['handle'])!=(identity,basic)
                    or fs._stamp(fs._plain(path,directory=True))!=before):
                raise ValueError('Original Metadata directory changed during complete capture')
        except BaseException as error:primary=error;raise
        finally:
            try:self.close(row)
            except BaseException as cleanup:
                if primary is None:raise
                primary.metadata_batch_directory_cleanup_error=cleanup


def read_batch_metadata(directory,*,max_entries=native.MAX_CONTENT_FILES,
                        max_bytes=native.MAX_CONTENT_BYTES,capture_content=True,evidence=None,_reuse_worker_api=False):
    """ONE fresh pass only. Unselected; no change to three-pass/outer callers."""
    if evidence is None:evidence={}
    if type(evidence) is not dict or evidence:raise ValueError('Empty caller diagnostic dict required')
    capture=None
    evidence.update(complete=False,default_reader_modified=False,authoring_authorized=False,
        native_qualified=False,release_authorized=False)
    try:
        _call_verify()
        if (type(max_entries) is not int or not 1<=max_entries<=native.MAX_CONTENT_FILES
                or type(max_bytes) is not int or not 1<=max_bytes<=native.MAX_CONTENT_BYTES
                or type(capture_content) is not bool or type(_reuse_worker_api) is not bool
                or type(directory) not in (str,type(Path()))):
            raise ValueError('Original literal Metadata bounds/root required')
        path=Path(directory);native._Windows().require_fixed_drive(path)
        capture=(_BatchCapture(fs._root(str(path)),max_entries,max_bytes,capture_content,_reuse_worker_api=True)
                 if _reuse_worker_api else _BatchCapture(fs._root(str(path)),max_entries,max_bytes,capture_content))
        result=capture.run();_call_verify();capture.session.release_closed_owner()
        evidence.update(capture.session.evidence(),complete=True)
        result['peak_resources']=max(result['peak_resources'],capture.session.peak)
        return result
    except BaseException as error:
        error.metadata_batch_capture=capture
        try:
            evidence['complete']=False
            if capture is not None:evidence.update(capture.session.evidence())
            retain_failure_details(error,metadata_batch_failure=evidence)
        except BaseException as diagnostic:error.metadata_batch_diagnostic_error=diagnostic
        raise


_FIXED=tuple((None,name,globals()[name],globals()[name].__code__) for name in
    ('_verify','_call_verify','_file','_group','read_batch_metadata'))+tuple(
    (cls,name,value,value.__code__) for cls in (_Session,_WorkerApi,_Worker,_BatchCapture)
    for name,descriptor in vars(cls).items()
    for value in (descriptor.__func__ if isinstance(descriptor,staticmethod) else descriptor,)
    if callable(value) and hasattr(value,'__code__'))
_IMPLEMENTATION=tuple((function,code) for _,_,function,code in _FIXED)
_FLAT=tuple(value for _,_,function,code in _FIXED for value in (function,code))
_ORIGINAL_VERIFY=(_verify,_verify.__code__)


_CONTENT_CLASS_BINDING=(_BatchCapture,_BatchCapture.__init__,_BatchCapture.__init__.__code__,_call_verify,_call_verify.__code__)


def content_capture_class():
    """Fixed private constructor identity, never a caller callback/factory."""
    cls,initialize,code,verify,verify_code=_CONTENT_CLASS_BINDING
    if (_BatchCapture is not cls or type.__getattribute__(cls,'__dict__').get('__init__') is not initialize or initialize.__code__ is not code
            or _call_verify is not verify or verify.__code__ is not verify_code):
        raise ValueError('Original content batch constructor changed')
    verify()
    return cls


_CONTENT_TYPE_ENTRY=(content_capture_class,content_capture_class.__code__)
