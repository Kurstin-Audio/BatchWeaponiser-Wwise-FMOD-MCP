"""Private source-owned canonical state journal candidate. NOT SDK authority.

Fresh original journal/plan only. No adoption, migration, truncation, replace,
rollback, SDK, Token consumption or authoring operation. Current body AND index
are authoritative here; inline records never create canonical v1 mirrors.
An independent exact ProjectState, initialization digest and packaged-source
manifest are mandatory. This store is not selected by any MCP execution path.
"""
import hashlib
import base64
import os
from pathlib import Path
import threading
import copyreg
from types import FunctionType

from batchweaponiser.fmod import fmod_canonical_receipt_codec as codec
from batchweaponiser.fmod.fmod_complete_report import read_complete_report,write_complete_report
from batchweaponiser.fmod.fmod_event_reference_journal import _pinned_directory
from batchweaponiser.fmod.fmod_exclusive_file import _Windows,_cross
from batchweaponiser.fmod.fmod_source_sync import _chain,_plain,_root,_stamp
from batchweaponiser.fmod.fmod_source_sync_backup import _encode
from batchweaponiser.fmod.fmod_member_binding_snapshot import _validate_literal
from batchweaponiser.fmod.fmod_new_playlist_mode_journal import NewPlaylistModeJournal
from batchweaponiser.fmod.fmod_state import ProjectState
if os.name=='nt':
    # Existing original two-fresh-pass reader, also used by the permission
    # pipeline. No source/authority cache; the actual writer keeps both fresh
    # source boundaries. Argument-only preflight is not write admission.
    from batchweaponiser.fmod.fmod_private_source_batch import read_batch_source as packaged_source_manifest
else:
    from batchweaponiser.fmod.fmod_source_manifest import packaged_source_manifest
from batchweaponiser.fmod.fmod_adapter import derive_project_key
from batchweaponiser.fmod.fmod_canonical_receipt_owner import canonical_read_scope,read_canonical_receipt,functions as canonical_read_functions
from batchweaponiser.fmod.fmod_receipt_checkpoint import _ReceiptCheckpoint,_ReadStream,_canonical_namespace_paths
from batchweaponiser.fmod.fmod_report_read_resources import _ReportReadResources
from batchweaponiser.fmod import fmod_exclusive_file as exclusive
from batchweaponiser.fmod import fmod_event_reference_journal as reference_journal
from batchweaponiser.fmod import fmod_source_origin as source_origin

_CODEC_ENTRY=codec.functions,codec.functions.__code__
_SOURCE_ENTRY=packaged_source_manifest,packaged_source_manifest.__code__
_ORIGIN_SOURCE_ENTRY=source_origin.read_execution_sources,source_origin.read_execution_sources.__code__


def _api():
    function,code=_CODEC_ENTRY
    if codec.functions is not function or function.__code__ is not code:
        raise ValueError('Original canonical codec entry required')
    return function()


class CanonicalReceiptStore:
    def __init__(self,owner,*,state,expected_initialization_sha256,expected_sources,limit=codec.MAX_BYTES,
                 expected_source_origin=None):
        require_implementation()
        if (type(owner) is not NewPlaylistModeJournal or owner.failed is not False
                or type(owner.raw_errors) is not list or owner.raw_errors or owner.receipts or owner.serial):
            raise ValueError('Fresh original journal required; no v1 adoption')
        if type(state) is not ProjectState or type(expected_initialization_sha256) is not str:
            raise ValueError('Independent exact canonical state and initialization digest required')
        if type(expected_sources) is not dict:
            raise ValueError('Independent complete packaged source manifest required')
        _validate_literal(expected_sources)
        directory=_root(str(owner.directory));state_root=_root(str(state.root))
        identity=owner.contract['source_evidence']['project_identity'];project=_root(str(Path(identity['project_path']).parent))
        key=derive_project_key(identity['workspace_id'],identity['project_path'])
        plan_id=owner.contract['creation_plan']['id']
        if (state.project_key!=key or owner.expected!=expected_initialization_sha256
                or project==state_root or project in state_root.parents or state_root in project.parents
                or directory!=state.plan_dir(plan_id) or state_root not in directory.parents
                or directory!=_root(str(state.plan_dir(plan_id)))):
            raise ValueError('Canonical store state/project/plan/initialization binding differs')
        self.state=state;self.source_bytes=_encode(expected_sources)
        self.scope=(state,state.root,state.project_key,directory,expected_initialization_sha256,
                    self.source_bytes,tuple(_chain(state_root)))
        if expected_source_origin is not None:
            _validate_literal(expected_source_origin)
            if type(expected_source_origin) is not dict:raise ValueError('Exact independent archive source preimage required')
            self.scope+=(_encode(expected_source_origin),)
        self._original_scope=self.scope
        self._source_guard()
        if any(path.name.casefold().startswith(('new-mode-','canonical-test-')) for path in directory.iterdir()):
            raise ValueError('Fresh canonical storage only; prior files cannot be adopted')
        _Windows().require_fixed_drive(directory)
        self.owner=owner;self.directory=directory;self.path=directory/'canonical-test-body.bin'
        self.thread=threading.get_ident();self.thread_object=threading.current_thread()
        self.root=_api()[0](limit=limit)[1];self._root=self.root;self.index=None
        self._index=None
        self.context=hashlib.sha256(_encode((owner.expected,owner.contract['source_evidence']['project_identity']))).hexdigest()
        self.original=(owner,directory,self.path,self.thread,self.thread_object,self.context,tuple(_chain(directory)))
        self.failed=False;self.state_uncertain=False;self.errors=[];self.operations=[];self.attempts=0
        self._owned={}
        self._write(None,None,False)

    def __bool__(self):raise TypeError('Canonical state journal is not authoring authority')

    def _source_guard(self):
        if len(self.scope)==8:
            function,code=_ORIGIN_SOURCE_ENTRY
            if source_origin.read_execution_sources is not function or function.__code__ is not code:
                raise ValueError('Original canonical source-origin entry changed')
            from json import loads
            observed=function(loads(self.scope[7]))
            if observed is None or _encode(observed[0])!=self.scope[5]:
                raise ValueError('Canonical store independent archive source changed')
            return
        function,code=_SOURCE_ENTRY
        if packaged_source_manifest is not function or function.__code__ is not code:
            raise ValueError('Original packaged source manifest entry changed')
        if _encode(function())!=self.scope[5]:
            raise ValueError('Canonical store packaged source identity changed')

    def _guard(self):
        try:self._guard_current()
        except BaseException as error:
            self._poison(error)
            error.canonical_temp_log=self
            raise

    def _poison(self,error):
        health=(self.failed,self.state_uncertain)
        if health[0] is not False or health[1] is not False:
            error.canonical_health_before_failure=health
        malformed_health=any(type(flag) is not bool for flag in health)
        self.failed=True
        if malformed_health:self.state_uncertain=True
        retained=getattr(error,'source_archive_retained_pins',None)
        if type(retained) is dict and retained.get('state_uncertain') is True:
            self.state_uncertain=True
        if type(self.errors) is list:
            if all(old is not error for old in self.errors):self.errors.append(error)
        else:
            # Do not iterate, replace or invoke a damaged foreign container.
            # Retain it by identity on the original error, never mask that
            # error with a secondary append/iteration exception.
            error.canonical_invalid_error_container=self.errors
            self.state_uncertain=True
        # The fresh backing journal is exclusive to this store. A failed
        # producer must also prevent new/held views treating its old root as
        # healthy continuation. Do not clear/adopt any failed backing state.
        owner=self.original[0]
        owner.failed=True
        if type(owner.raw_errors) is list and all(old is not error for old in owner.raw_errors):
            owner.raw_errors.append(error)

    def _guard_current(self):
        require_implementation()
        _api()
        self._source_guard()
        self._binding_guard()

    def _binding_state(self):
        """Complete original mutable prefix; fixed callers pin code first."""
        if (self.scope is not self._original_scope or type(self.scope) is not tuple or len(self.scope) not in (7,8)
                or len(self.scope)==8 and type(self.scope[7]) is not bytes
                or type(self.state) is not ProjectState or self.state is not self.scope[0]
                or self.state.root is not self.scope[1] or self.state.project_key!=self.scope[2]
                or self.directory is not self.scope[3] or self.owner.expected!=self.scope[4]
                or self.source_bytes is not self.scope[5]):
            raise ValueError('Independent canonical state/project/plan/source binding changed')
        if (self.failed is not False or self.state_uncertain is not False
                or type(self.errors) is not list or self.errors
                or self.owner is not self.original[0] or self.directory is not self.original[1]
                or self.path is not self.original[2] or self.thread!=self.original[3]
                or self.thread_object is not self.original[4] or self.context!=self.original[5]
                or self.root is not self._root or self.index is not self._index or threading.get_ident()!=self.thread
                or threading.current_thread() is not self.thread_object or self.owner.failed is not False
                or type(self.owner.raw_errors) is not list or self.owner.raw_errors
                or self.owner.receipts or self.owner.serial):
            raise ValueError('Original fresh canonical owner/thread/root changed')
    def _binding_guard(self,*,_held_namespace=False):
        """Fresh complete state and namespace; no permission/path cache.

        Standalone observations join overlapping state/plan paths into the SAME
        complete ancestor chain. Both fresh passes surround the original backing
        guard; constructor-bound canonical strings and every ancestor identity
        are checked, not merely the final directory or a borrowed success bit.
        The already-held native namespace route remains unchanged.
        """
        require_implementation();_api()
        if type(_held_namespace) is not bool:raise ValueError('Exact private readonly namespace selection required')
        CanonicalReceiptStore._binding_state(self)
        held=_canonical_namespace_paths(self) if _held_namespace else False
        if not held:
            root=self.state.root;directory=self.directory;path_type=type(Path())
            if (type(root) is not path_type or type(directory) is not path_type
                    or not root.is_absolute() or not directory.is_absolute()
                    or '..' in root.parts or '..' in directory.parts
                    or root==Path(root.anchor) or directory==Path(directory.anchor)):
                raise ValueError('Exact original canonical non-root paths required')
            root_chain=self.scope[6];directory_chain=self.original[6]
            for chain in (root_chain,directory_chain):
                if type(chain) is not tuple or not chain:
                    raise ValueError('Complete original ancestor chain required')
                for row in chain:
                    if (type(row) is not tuple or len(row)!=2 or type(row[0]) is not str
                            or type(row[1]) is not tuple or len(row[1])!=4
                            or any(type(part) is not str for part in row[1])):
                        raise ValueError('Exact original ancestor path and physical identity required')
            if (directory_chain[:len(root_chain)]!=root_chain
                    or root!=Path(root_chain[-1][0]) or directory!=Path(directory_chain[-1][0])
                    or self.state.plan_dir(self.owner.contract['creation_plan']['id'])!=directory):
                raise ValueError('Original complete state/plan path coverage changed')
            first=tuple(_chain(directory))
            if first!=directory_chain:raise ValueError('Complete entry ancestor identity changed')
            if '_guard' in object.__getattribute__(self.owner,'__dict__'):
                raise ValueError('Original backing journal guard cannot be shadowed by an instance callback')
            NewPlaylistModeJournal._guard(self.owner)
            require_implementation();_api()
            CanonicalReceiptStore._binding_state(self)
            if self.state.root is not root or self.directory is not directory:
                raise ValueError('Original captured state/plan paths changed')
            if tuple(_chain(directory))!=first:
                raise ValueError('Complete exit ancestor identity changed')

    def check_binding(self):
        """Sticky fixed binding check; actual writes still use full _guard."""
        try:self._binding_guard(_held_namespace=True)
        except BaseException as error:
            self._poison(error);error.canonical_temp_log=self;raise

    def _open(self,operation,path,*,write,create=False):
        require_implementation()
        row=dict(path=str(path),value=None,state='acquiring',close_attempts=0,partial=[],observed=None)
        operation['resources'].append(row)
        slot=[None,0];self._owned.setdefault(operation['number'],[]).append((row,slot))
        if create:operation['state_writes_may_have_applied']=True
        try:slot[0]=_Windows().descriptor(path,write=write,create=create);row['value']=slot[0]
        except BaseException:
            row['state']='acquisition_uncertain';self.state_uncertain=True;raise
        row['state']='held';return row

    def _close(self,row,slot):
        require_implementation()
        if slot[0] is None:return
        if slot[1]:
            if row['state']!='closed':raise ValueError('Unknown canonical close cannot retry')
            return
        slot[1]=1;row['close_attempts']=1;row['state']='closure_unknown'
        try:os.close(slot[0])
        except BaseException:self.state_uncertain=True;raise
        row['state']='closed'

    def _read(self,row,limit):
        require_implementation()
        before=_stamp(os.fstat(row['value']));size=int(before[3])
        if size>limit:raise ValueError('Canonical file exceeds exact read bound')
        path=Path(row['path'])
        if _cross(_stamp(_plain(path,directory=False)))!=_cross(before):
            raise ValueError('Canonical path/handle identity differs')
        os.lseek(row['value'],0,os.SEEK_SET);row['partial']=[];remaining=size+1
        while remaining:
            block=os.read(row['value'],min(remaining,1024*1024))
            if not block:break
            row['partial'].append(block);remaining-=len(block)
        raw=b''.join(row['partial']);row['observed']=raw
        if len(raw)!=size or _stamp(os.fstat(row['value']))!=before:
            raise ValueError('Complete canonical held bytes changed')
        return raw

    def _write_all(self,row,data,operation):
        require_implementation()
        operation['state_writes_may_have_applied']=True
        for offset in range(0,len(data),1024*1024):
            view=memoryview(data)[offset:offset+1024*1024]
            while view:
                count=os.write(row['value'],view)
                if type(count) is not int or not 0<count<=len(view):raise OSError('Canonical append made invalid progress')
                operation['written_bytes']+=count;view=view[count:]

    def _current_index(self,operation):
        if self.index is None:raise ValueError('Original independently committed index required')
        path,sha=self.index;row=self._open(operation,path,write=False)
        raw=self._read(row,self.root[1])
        if raw!=_encode(self.root) or hashlib.sha256(raw).hexdigest()!=sha:
            raise ValueError('Canonical current index CAS differs')
        return row

    def append(self,stage,evidence,*,external=False):
        if type(external) is not bool:raise ValueError('Exact canonical external selection required')
        return self._append(stage,evidence,external)

    def append_auto(self,stage,evidence):
        """Leave anchor/index headroom; never fallback after semantic/IO failure."""
        return self._append(stage,evidence,None)

    def _append(self,stage,evidence,external):
        # Check only fixed dispatch and supplied literal data here: no path IO,
        # plan/root data reads or successful authority/source observation.
        # _write MUST independently run its complete original guard before
        # reading context, constructing a record or touching state on disk.
        if type(self) is not _STORE_TYPE:
            raise ValueError('Exact original canonical producer required')
        try:
            require_implementation();_api()
            fields=object.__getattribute__(self,'__dict__')
            if (type(fields) is not dict or any(type(key) is not str for key in fields)
                    or any(name in fields for name in ('_write','_guard','_guard_current','_source_guard','_binding_guard'))):
                raise ValueError('Original canonical publication dispatch cannot be shadowed')
        except BaseException as error:
            self._poison(error);error.canonical_temp_log=self;raise
        _validate_literal(evidence);codec._stage(stage)
        self._write(stage,evidence,external)
        row=self.root[5][-1]
        return (codec.FORMAT,self.context,row[1],row[4])  # Logical ID, never old body/index path authority.

    def _write(self,stage,value,external):
        self._guard()
        if stage is not None:
            # stage=None alone denotes initial body creation. Null evidence is
            # still an ordinary append, never an initializer or replay route.
            value=dict(schema=1,kind='new_playlist_mode_journal',sequence=len(self.root[5]),stage=stage,
                initialization_sha256=self.owner.expected,
                project_identity=self.owner.contract['source_evidence']['project_identity'],evidence=value,
                authoring_authorized=False,native_qualified=False,public_execution_qualified=False)
        operation=dict(number=self.attempts,phase='pin_ancestors',before_root=self.root,
            proposed_root=None,resources=[],scope_state='acquiring',scope_close_attempts=0,
            state_writes_may_have_applied=False,written_bytes=0,preimage=None,segment=None,postimage=None)
        self.attempts+=1;self.operations.append(operation);primary=None;scope=None;next_root=None;next_index=None
        try:
            scope=_pinned_directory(self.directory);scope.__enter__();operation['scope_state']='held'
            operation['phase']='open_body'
            if value is not None:self._current_index(operation)
            body_row=self._open(operation,self.path,write=True,create=value is None)
            before=self._read(body_row,self.root[1]);operation['preimage']=before
            if value is None:
                if before:raise ValueError('New canonical body must be empty')
                segment=codec.MAGIC;next_root=self.root
            else:
                operation['phase']='preimage_cas';_api()[2](before,self.root)
                raw=_encode(value)
                if codec._record(raw,len(self.root[5]),stage)!=self.context:
                    raise ValueError('Canonical record is outside original owner context')
                reference=None
                prepared=None
                if external is None:
                    try:
                        prepared=_api()[3](before,self.root,stage,raw)
                        # Automatic inline occupancy must not consume the room
                        # needed by later ORIGINAL external anchors and index
                        # growth. Use the existing complete v1 representation
                        # earlier; NEVER compact/adopt old data or raise bounds.
                        # Explicit append(external=False) retains its old rule.
                        if _api()[1](prepared[1])>self.root[1]//2:
                            prepared=None;external=True
                    except codec.RetainedCapacityError:
                        # This is a pure-data capacity probe, BEFORE external
                        # publication or any append. No broad exception retry.
                        external=True
                if external:
                    # Capacity probe DATA only, never published/adopted root.
                    # The actual external anchor is obtained by full original IO.
                    probe=(f'new-mode-{len(self.root[5]):04d}.json',
                        hashlib.sha256(raw).hexdigest() if len(raw)<=codec.MAX_BYTES else '0'*64,
                        None if len(raw)<=codec.MAX_BYTES else codec.V1_FORMAT)
                    _api()[3](before,self.root,stage,raw,external=probe)
                    operation['phase']='publish_external'
                    path=self.directory/f'new-mode-{len(self.root[5]):04d}.json'
                    operation['state_writes_may_have_applied']=True
                    operation['external_expected_bytes']=raw
                    operation['external_readback_incomplete']=True
                    receipt=write_complete_report(path,value,_bounded_readback=True)
                    operation['external_receipt']=receipt
                    if read_complete_report(receipt)!=raw:raise ValueError('Original complete external readback differs')
                    reference=(path.name,receipt['sha256'],receipt.get('format'))
                    operation['external_readback_incomplete']=False
                segment,next_root=(_api()[3](before,self.root,stage,raw,external=reference)
                    if prepared is None else prepared)
            operation['proposed_root']=next_root;operation['segment']=segment
            operation['phase']='append_segment';os.lseek(body_row['value'],len(before),os.SEEK_SET)
            self._write_all(body_row,segment,operation)
            operation['phase']='fsync_body';os.fsync(body_row['value'])
            operation['phase']='body_readback';after=self._read(body_row,next_root[1]);operation['postimage']=after
            _api()[2](after,next_root)
            operation['phase']='publish_index'
            index_path=self.directory/f'canonical-test-index-{len(next_root[5]):04d}.json'
            operation['proposed_index_path']=str(index_path)
            index_row=self._open(operation,index_path,write=True,create=True)
            index_bytes=_encode(next_root);self._write_all(index_row,index_bytes,operation)
            operation['phase']='fsync_index';os.fsync(index_row['value'])
            operation['phase']='index_readback'
            if self._read(index_row,next_root[1])!=index_bytes:raise ValueError('Complete independent index readback differs')
            next_index=(index_path,hashlib.sha256(index_bytes).hexdigest())
        except BaseException as error:primary=error
        finally:
            primary=self._finish(operation,scope,primary)
        if primary is None:
            operation['phase']='final_owner_guard'
            try:self._guard()
            except BaseException as error:primary=error
        if primary is not None:
            if operation['state_writes_may_have_applied']:self.state_uncertain=True
            self._failure(operation,primary)
            raise primary
        self.root=next_root;self._root=next_root;self.index=next_index;self._index=next_index
        operation['phase']='committed'
        # Successful bytes already have durable body/index readback; do not
        # accumulate a second complete history in diagnostic block lists.
        operation['preimage']=operation['segment']=operation['postimage']=None
        operation['external_expected_bytes']=None
        for row in operation['resources']:row['partial']=[];row['observed']=None

    def _finish(self,operation,scope,primary):
        for row,slot in reversed(self._owned.get(operation['number'],())):
            try:self._close(row,slot)
            except BaseException as error:
                operation.setdefault('close_errors',[]).append(error)
                if primary is None:primary=error
                else:primary.canonical_close_errors=operation['close_errors']
        if scope is not None and operation['scope_state']=='held':
            operation['scope_close_attempts']=1;operation['scope_state']='closure_unknown'
            try:scope.__exit__(None if primary is None else type(primary),primary,None)
            except BaseException as error:
                operation['scope_error']=error
                self.state_uncertain=True
                if primary is None:primary=error
                else:primary.canonical_scope_close_error=error
            else:operation['scope_state']='closed'
        elif operation['scope_state']=='acquiring':self.state_uncertain=True
        return primary

    def read(self,index):
        self._guard()
        if type(index) is not int or not 0<=index<len(self.root[5]):raise ValueError('Exact canonical sequence required')
        operation=dict(number=self.attempts,phase='read',before_root=self.root,resources=[],scope_state='not_acquired',scope_close_attempts=0,
            state_writes_may_have_applied=False,written_bytes=0,read_payloads=[])
        self.attempts+=1;self.operations.append(operation);pool=None;view=None
        try:
            canonical_read_functions()
            with canonical_read_scope(self.owner,self.root,expected_index_sha256=self.index[1]) as view:
                pool=view._armed[0]
                # References to the ORIGINAL two cached buffers, not a second
                # cache, mirror, reservation or independently opened handle.
                operation['read_payloads'].extend(row['raw'] for row in pool.rows.values())
                result=bytes(read_canonical_receipt(view,index))
                operation['read_payloads'].append(result)
                self._guard()
            operation['read_resources']=pool.resource_evidence()
            if not operation['read_resources']['closure_complete'] or view.failed:
                raise ValueError('Canonical original read closure is not complete')
        except BaseException as error:
            if pool is None:
                candidate=object.__getattribute__(error,'__dict__').get('receipt_checkpoint')
                if type(candidate) is _ReceiptCheckpoint:pool=candidate
            try:
                if type(pool) is not _ReceiptCheckpoint:
                    self.state_uncertain=True
                else:self._retain_read_failure(operation,pool)
            except BaseException as diagnostic:
                self.state_uncertain=True;operation['read_capture_error']=diagnostic
                error.canonical_read_capture_error=diagnostic
            self._failure(operation,error);raise
        operation['read_payloads']=[]
        operation['phase']='read_complete'
        return result

    def _retain_read_failure(self,operation,pool):
        """Diagnostics only; original pool has already attempted each close.

        Keep every received block (including a partial multipart assembly), not
        just lengths or a 20-item summary. Unknown close is NEVER retried here.
        """
        kind=canonical_read_functions()[0]
        if (type(pool.journal) is not kind or pool.journal.original is not self.original[0]
                or pool.journal.root is not operation['before_root']):
            raise ValueError('Original failed canonical read scope required; no foreign diagnostics adoption')
        operation['read_resources']=_ReceiptCheckpoint.resource_evidence(pool)
        if not operation['read_resources']['closure_complete']:self.state_uncertain=True
        def retain(data):
            if data is None:return
            if type(data) is bytearray:data=bytes(data)
            if type(data) is not bytes:raise ValueError('Original complete read payload required')
            operation['read_payloads'].append(data)
        for row in pool.rows.values():retain(row['raw'])
        for row in pool.resources:
            retain(row.get('observed_raw'))
            stream=row.get('stream')
            if stream is not None:
                if type(stream) is not _ReadStream:raise ValueError('Original failed read stream required')
                for data in stream.partial:retain(data)
        for reader in pool.report_reads:
            if type(reader) is not _ReportReadResources:raise ValueError('Original report resource owner required')
            retain(reader.last_raw);retain(reader.assembly);retain(reader.result)
            for row in reader.resources:
                retain(row.get('observed_raw'))
                for data in row['partial']:retain(data)

    def verify(self,receipt,*,stage,value):
        """Exact complete logical record comparison, never an SDK permission.

        A tuple supplied by a caller is NOT adopted: all four fields must match
        this independently owned, live committed root before any logical read.
        """
        operation=dict(number=self.attempts,phase='verify_logical',before_root=self.root,
            resources=[],scope_state='not_acquired',scope_close_attempts=0,
            state_writes_may_have_applied=False,written_bytes=0,preimage=None,postimage=None)
        self.attempts+=1;self.operations.append(operation)
        try:
            self._guard();_validate_literal(value);codec._stage(stage)
            if (type(receipt) is not tuple or len(receipt)!=4 or type(receipt[2]) is not int
                    or any(type(receipt[index]) is not str for index in (0,1,3))
                    or not 0<=receipt[2]<len(self.root[5])):
                raise ValueError('Exact original canonical logical receipt required')
            index=receipt[2];row=self.root[5][index]
            if receipt!=(codec.FORMAT,self.context,index,row[4]) or row[2]!=stage:
                raise ValueError('Canonical logical receipt is outside the committed root/stage')
            expected=dict(schema=1,kind='new_playlist_mode_journal',sequence=index,stage=stage,
                initialization_sha256=self.owner.expected,
                project_identity=self.owner.contract['source_evidence']['project_identity'],evidence=value,
                authoring_authorized=False,native_qualified=False,public_execution_qualified=False)
            operation['preimage']=_encode(expected)
            operation['postimage']=self.read(index)
            if operation['postimage']!=operation['preimage']:
                raise ValueError('Complete canonical record differs from requested evidence')
            self._guard();operation['phase']='verified'
            operation['preimage']=operation['postimage']=None
            return True
        except BaseException as error:
            self._failure(operation,error)
            raise

    def _failure(self,operation,primary):
        self._poison(primary)
        operation['error']=primary;primary.canonical_temp_log=self
        try:
            require_implementation()
            directory=self.original[1]
            if _root(str(directory))!=directory or tuple(_chain(directory))!=self.original[6]:
                raise ValueError('Original failure evidence directory changed')
            payloads={}
            def retain(data):
                if data is None:return None
                if type(data) is not bytes:raise ValueError('Exact complete failure bytes required')
                key=f'{len(data)}-{hashlib.sha256(data).hexdigest()}'
                if key not in payloads:
                    payloads[key]=dict(bytes=len(data),sha256=hashlib.sha256(data).hexdigest(),
                        base64=base64.b64encode(data).decode('ascii'))
                return key
            rows=[]
            for row,slot in self._owned.get(operation['number'],()):
                rows.append(dict(path=row['path'],state=row['state'],close_attempts=slot[1],
                    resource_value=slot[0],partial_lengths=list(map(len,row['partial'])),
                    received=retain(b''.join(row['partial'])),observed=retain(row['observed'])))
            pending=[primary,*operation.get('close_errors',())]
            if operation.get('scope_error') is not None:pending.append(operation['scope_error'])
            if operation.get('read_capture_error') is not None:pending.append(operation['read_capture_error'])
            errors=[];seen=set()
            while pending:
                error=pending.pop()
                if id(error) in seen:continue
                seen.add(id(error));fields=object.__getattribute__(error,'__dict__')
                details=fields.get('details');_validate_literal(details)
                cause=error.__cause__;context=error.__context__
                errors.append(dict(identity=id(error),type=type(error).__name__,message=str(error),details=details,
                    cause=None if cause is None else id(cause),context=None if context is None else id(context)))
                if cause is not None:pending.append(cause)
                if context is not None:pending.append(context)
            report=dict(kind='canonical_temp_failure',phase=operation['phase'],
                complete_failure_evidence=('read_capture_error' not in operation
                    and not operation.get('external_readback_incomplete',False)),operation=operation['number'],
                independently_bound_initialization_sha256=self.scope[4],
                independently_bound_source_manifest_sha256=hashlib.sha256(self.scope[5]).hexdigest(),
                state_writes_may_have_applied=operation['state_writes_may_have_applied'],
                state_uncertain=self.state_uncertain,committed_records=len(self.root[5]),
                error=dict(type=type(primary).__name__,message=str(primary)),resources=rows,
                scope_state=operation['scope_state'],scope_close_attempts=operation['scope_close_attempts'],
                before_root=retain(_encode(operation.get('before_root',self.root))),
                proposed_root=None if operation.get('proposed_root') is None else retain(_encode(operation['proposed_root'])),
                preimage=retain(operation.get('preimage')),segment=retain(operation.get('segment')),
                postimage=retain(operation.get('postimage')),read_body=retain(operation.get('body')),
                external=retain(operation.get('external')),payloads=payloads,
                external_expected=retain(operation.get('external_expected_bytes')),
                external_readback_incomplete=operation.get('external_readback_incomplete',False),
                read_resources=operation.get('read_resources'),
                read_capture_error=None if operation.get('read_capture_error') is None else
                    dict(type=type(operation['read_capture_error']).__name__,message=str(operation['read_capture_error'])),
                complete_read_payloads=[retain(data) for data in operation.get('read_payloads',())],
                external_receipt=operation.get('external_receipt'),proposed_index_path=operation.get('proposed_index_path'),
                errors=errors,
                close_errors=[dict(type=type(error).__name__,message=str(error)) for error in operation.get('close_errors',())],
                authoring_authorized=False,production_qualified=False,release_authorized=False)
            # Complete bounded original report publication; no truncation or
            # raised limit. Failure keeps ALL original in-memory byte evidence.
            operation['failure_report']=write_complete_report(
                directory/f'canonical-test-failure-{operation["number"]:04d}.json',report,_bounded_readback=True)
        except BaseException as diagnostic:
            self.state_uncertain=True;operation['failure_report_error']=diagnostic
            primary.canonical_failure_report_error=diagnostic

    def evidence(self):
        return dict(failed=self.failed,state_uncertain=self.state_uncertain,
            committed_records=len(self.root[5]),retained_body_and_index_bytes=_api()[1](self.root),
            operations=[dict(number=op['number'],phase=op['phase'],
                state_writes_may_have_applied=op['state_writes_may_have_applied'],written_bytes=op['written_bytes'],
                scope_state=op['scope_state'],scope_close_attempts=op['scope_close_attempts'],
                read_resources=op.get('read_resources'),
                failure_report_persisted='failure_report' in op,
                failure_report_incomplete='failure_report_error' in op,
                resources=[dict(path=row['path'],state=row['state'],close_attempts=slot[1],
                    partial_bytes=sum(map(len,row['partial']))) for row,slot in self._owned.get(op['number'],())])
                for op in self.operations],
            authoring_authorized=False,production_qualified=False,token_lease_qualified=False,
            durable_failure_reporting_qualified=False,fixed_native_implementation_qualified=False)


def require_implementation():
    """Static call-boundary seal, not a sandbox against arbitrary Python code.

    Reject foreign descriptors before evaluation. Original unsealed TEMP fault
    tests remain separate: rejection here is not proof that an OS fault ran.
    """
    if CanonicalReceiptStore is not _STORE_TYPE or type(CanonicalReceiptStore) is not type:
        raise ValueError('Original canonical producer type required')
    for (cls,rows,bases),(slot_class,expected_slots) in zip(_CLASSES,_SLOT_LAYOUTS):
        if cls is not slot_class:raise ValueError('Original canonical class slot layout binding required')
        fields=type.__getattribute__(cls,'__dict__')
        if (type.__getattribute__(cls,'__bases__')!=bases or len(fields)!=len(rows)
                or any(fields.get(name) is not value for name,value in rows)):
            raise ValueError('Original canonical producer/native class fields required')
        slotnames=fields.get('__slotnames__')
        if type(slotnames) is not list or tuple(slotnames)!=expected_slots:
            raise ValueError('Original declared canonical class slot metadata required')
    for name,value in _ALIASES:
        if globals().get(name) is not value:
            raise ValueError('Original canonical producer dependency required')
    for owner,name,value in _CALLS:
        if vars(owner).get(name) is not value:
            raise ValueError('Original canonical producer native dispatch required')
    for function,code,defaults,kwdefaults,kwrows in _FUNCTIONS:
        if (function.__code__ is not code or function.__defaults__ is not defaults
                or function.__kwdefaults__ is not kwdefaults):
            raise ValueError('Original canonical producer function/code/defaults required')
        if kwdefaults is not None and (type(kwdefaults) is not dict or len(kwdefaults)!=len(kwrows)
                or any(type(key) is not str for key in kwdefaults)
                or any(kwdefaults.get(key) is not value for key,value in kwrows)):
            raise ValueError('Original canonical producer keyword defaults required')
    if _pinned_directory.__wrapped__ is not _PIN_WRAPPED:
        raise ValueError('Original canonical producer directory pin required')


_STORE_TYPE=CanonicalReceiptStore
_SLOT_LAYOUTS=((CanonicalReceiptStore,()),(_Windows,()),
    (ProjectState,('project_key','root')),(NewPlaylistModeJournal,()))
_SEALED_TYPES=tuple(cls for cls,slots in _SLOT_LAYOUTS)
# copy/deepcopy legitimately populates this CPython class cache lazily. Create
# it BEFORE sealing, rather than accepting new fields or ignoring later drift.
for _sealed_type,_declared_slots in _SLOT_LAYOUTS:
    _slot_metadata=copyreg._slotnames(_sealed_type)
    if type(_slot_metadata) is not list or tuple(_slot_metadata)!=_declared_slots:
        raise ValueError('Canonical sealed classes require original declared slot metadata')
_CLASSES=tuple((cls,tuple(vars(cls).items()),type.__getattribute__(cls,'__bases__'))
               for cls in _SEALED_TYPES)
_ALIASES=tuple((name,globals()[name]) for name in (
    'CanonicalReceiptStore','require_implementation','_api','_Windows','_cross','_pinned_directory',
    '_chain','_plain','_root','_stamp','_encode','_validate_literal','ProjectState','NewPlaylistModeJournal',
    'derive_project_key','packaged_source_manifest','read_complete_report','write_complete_report',
    'canonical_read_scope','read_canonical_receipt','canonical_read_functions',
    '_ReceiptCheckpoint','_ReadStream','_ReportReadResources','_canonical_namespace_paths',
    'os','hashlib','threading','Path','base64','codec','exclusive','reference_journal','source_origin'))
_CALLS=tuple((owner,name,vars(owner)[name]) for owner,names in (
    (os,('read','write','close','lseek','fstat','fsync')),
    (threading,('get_ident','current_thread')),(hashlib,('sha256',)),
    (exclusive,('_Windows','_Information','_chain','_plain','_stamp','ctypes','os')),
    (exclusive.ctypes,('WinDLL','get_last_error','WinError','byref','c_void_p')),
    (reference_journal,('_pinned_directory',)),
) for name in names if hasattr(owner,name))
_PIN_WRAPPED=_pinned_directory.__wrapped__
_FUNCTIONS=tuple((value,value.__code__,value.__defaults__,value.__kwdefaults__,
                  () if value.__kwdefaults__ is None else tuple(value.__kwdefaults__.items()))
                 for value in (*[value for _,value in _ALIASES],
                               *[value for _,_,value in _CALLS],_PIN_WRAPPED,
                               *[value for _,rows,_ in _CLASSES for _,value in rows])
                 if type(value) is FunctionType)
