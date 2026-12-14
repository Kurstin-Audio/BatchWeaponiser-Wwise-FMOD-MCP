"""Explicit private source observations; NEVER cached authority or SDK admission.

Only the existing bounded Windows reader is selected. The original permission
method still reads Token/claim/lease/plan at every call. Provisional source data
exists only while a process-wide source write exclusion is actually held.
"""
from contextvars import ContextVar
from copy import deepcopy
import inspect
import json
import os
import re
import threading
import types
from batchweaponiser.fmod import fmod_private_source_batch as batch
from batchweaponiser.fmod import fmod_private_review_fence as fences
from batchweaponiser.fmod import fmod_source_observation_audit as source_audit
from batchweaponiser.fmod import fmod_source_origin as source_origin
from batchweaponiser.fmod.fmod_core import retain_failure_details

_ACTIVE=ContextVar('fmod_explicit_bounded_source_epoch',default=None)
_ACTIVE_PIN=_ACTIVE
_REFERENCE_ACTIVE=ContextVar('fmod_explicit_reference_source_group',default=None)
_REFERENCE_PIN=_REFERENCE_ACTIVE
_READER=batch.read_batch_source
_READER_CODE=_READER.__code__
_PURPOSES=frozenset(('metadata','lineage','receipt','handoff'))
_AUDIT_CLASS=source_audit.SourceObservationAudit
_ORIGIN_READ_ENTRY=source_origin.read_execution_sources,source_origin.read_execution_sources.__code__


def _archive_sources(permission):
    function,code=_ORIGIN_READ_ENTRY
    if source_origin.read_execution_sources is not function or function.__code__ is not code:
        raise ValueError('Original private execution source entry changed')
    execution=permission.execution['new_playlist_mode_execution']
    if 'source_origin' in execution and type(execution['source_origin']) is not dict:
        raise ValueError('Exact independent archive source preimage required')
    return function(execution.get('source_origin'))


def _current():
    if _ACTIVE is not _ACTIVE_PIN:raise ValueError('Original source context variable changed')
    value=_ACTIVE.get()
    if value is not None and type(value) is not SourceEpoch:
        raise ValueError('Unknown active source epoch')
    return value


def _reference_current():
    if _REFERENCE_ACTIVE is not _REFERENCE_PIN:raise ValueError('Original reference source context changed')
    value=_REFERENCE_PIN.get()
    if value is not None and type(value) is not _ReferenceGroup:
        raise ValueError('Unknown reference source group')
    return value


def _verify():
    binding=_SEGMENT_BINDING
    if binding is not _SEGMENT_BINDING_PIN[0] or type(binding) is not tuple or len(binding)!=7:
        raise ValueError('Original source-segment routing changed')
    module=binding[0]
    if type(module) is not types.ModuleType:raise ValueError('Original source-segment module required')
    for name,function,code in zip(('require_implementation','readonly_source_segment','try_reference_point'),
            binding[1::2],binding[2::2]):
        if vars(module).get(name) is not function or function.__code__ is not code:
            raise ValueError('Original source-segment entry changed')
    if source_audit.SourceObservationAudit is not _AUDIT_CLASS or source_audit.MAX_ROW_BYTES!=64*1024*1024:
        raise ValueError('Original private source diagnostic implementation/limit changed')
    if type(_FUNCTIONS) is not tuple or type(_METHODS) is not tuple:
        raise ValueError('Original source implementation tables required')
    for entry in _FUNCTIONS:
        if type(entry) is not tuple or len(entry)!=4:raise ValueError('Original source function row required')
        name,function,code,defaults=entry
        if type(name) is not str or type(function) is not types.FunctionType:
            raise ValueError('Original source function required')
        if (globals().get(name) is not function or function.__code__ is not code
                or function.__defaults__ is not defaults or function.__kwdefaults__ is not None):
            raise ValueError('Original source epoch implementation changed')
    for entry in _METHODS:
        if type(entry) is not tuple or len(entry)!=5:raise ValueError('Original source method row required')
        kind,name,function,code,defaults=entry
        if ((kind is not SourceEpoch and kind is not _Boundary and kind is not _ReferenceGroup and kind is not _AUDIT_CLASS) or type(name) is not str
                or type(function) is not types.FunctionType):raise ValueError('Original source method required')
        # For an ordinary class's OWN member, generic static lookup returns
        # exactly this mapping entry. Read it fresh for every row, without
        # descriptors or an MRO walk. Missing/inherited members and nonstandard
        # metaclasses retain the original lookup/refusal semantics. This caches
        # neither a member nor a successful implementation/permission check.
        fields=type.__getattribute__(kind,'__dict__') if type(kind) is type else None
        current=fields[name] if fields is not None and name in fields else inspect.getattr_static(kind,name)
        if (current is not function or function.__code__ is not code
                or function.__defaults__ is not defaults or function.__kwdefaults__ is not None):
            raise ValueError('Original source epoch method changed')
    if (batch.read_batch_source is not _READER or _READER.__code__ is not _READER_CODE
            or batch.MAX_RESOURCES!=32 or batch.LIMITS!=_LIMITS):
        raise ValueError('Original bounded source reader/limits changed')


def _guard_identity(permission):
    from batchweaponiser.fmod import fmod_new_playlist_mode_permission as guards
    if (guards.NewPlaylistModePermissionGuard is not guards._SOURCE_EPOCH_PERMISSION_CLASS
            or type(permission) is not guards._SOURCE_EPOCH_PERMISSION_CLASS):
        raise ValueError('Exact original source permission required')
    methods=guards._SOURCE_EPOCH_PERMISSION_METHODS
    if type(methods) is not tuple or len(methods)!=3:raise ValueError('Original source permission table required')
    for entry in methods:
        if type(entry) is not tuple or len(entry)!=3:raise ValueError('Original source permission method required')
        name,function,code=entry
        if type(name) is not str or type(function) is not types.FunctionType:
            raise ValueError('Original source permission method required')
        if inspect.getattr_static(permission,name) is not function or function.__code__ is not code:
            raise ValueError('Original source permission implementation changed')
    if guards.packaged_source_manifest is not _READER:
        raise ValueError('Explicit source epoch requires the original bounded reader; no fallback')


def _physical_identity(evidence,manifest):
    if evidence.get('source_domain')=='fmod-source-archive/v1':
        origin=evidence.get('origin',{});resources=origin.get('native_resource_evidence',{})
        if (evidence.get('complete') is not True or evidence.get('manifest_available') is not True
                or origin.get('domain')!='fmod-source-archive/v1' or origin.get('source_manifest')!=manifest
                or resources.get('complete') is not True or resources.get('closed') is not True
                or resources.get('state_uncertain') is not False
                or type(resources.get('peak')) is not int or type(resources.get('reserved_read_slots')) is not int
                or resources['peak']+resources['reserved_read_slots']>32 or resources.get('resource_limit')!=32):
            raise ValueError('Complete independently bound native archive source observation required')
        return {'source_domain':'fmod-source-archive/v1','origin':deepcopy(origin)}
    if (type(evidence) is not dict or evidence.get('complete') is not True
            or evidence.get('manifest_available') is not True or len(evidence.get('passes',()))!=2):
        raise ValueError('Two complete source passes required')
    observed=[]
    for record in evidence['passes']:
        if (record.get('complete') is not True or record.get('threads_joined') is not True
                or record.get('resources_unknown') or record.get('outstanding_reservations')!=0
                or record.get('total_resource_peak',33)>32):
            raise ValueError('Known closed bounded source pass required')
        rows={}
        for task in record['tasks']:
            if task.get('complete') is not True or task.get('file_state')!='closed':
                raise ValueError('Every source file must be completely read and closed')
            path=task['path'];file=task['file_observation'];native=task['native_identity']
            if path in rows or type(file) is not dict or set(file)!={'size','sha256','identity'}:
                raise ValueError('Complete unique source identity required')
            rows[path]=deepcopy((file,native))
        if len(rows)!=len(manifest):raise ValueError('Complete source identity catalog required')
        if any(capture.get('remaining_resources')!=0 or any(row['state']!='closed' for row in capture['resources'])
                for capture in record['captures'].values()):
            raise ValueError('All source directory resources must be closed')
        observed.append(rows)
    if observed[0]!=observed[1]:raise ValueError('Source identity differs across full passes')
    return observed[-1]


class SourceEpoch:
    def __init__(self,permission,_reference_guards=False):
        if type(_reference_guards) is not bool:raise ValueError('Exact private reference guard selection required')
        verify,code=_VERIFY_ENTRY
        if _verify is not verify or verify.__code__ is not code:raise ValueError('Original source verifier entry changed')
        verify();_guard_identity(permission)
        expected=permission.execution['new_playlist_mode_execution']['source_manifest']
        if (type(expected) is not dict or not expected or any(type(key) is not str or type(value) is not str
                or not re.fullmatch('[0-9a-f]{64}',value) for key,value in expected.items())):
            raise ValueError('Complete independently bound source manifest required')
        self.permission=permission;self.expected=json.dumps(expected,sort_keys=True,separators=(',',':'))
        self.pid=os.getpid();self.thread=threading.get_ident();self.thread_object=threading.current_thread()
        provider=batch.policy._package_roots
        if type(provider) is not types.FunctionType:raise ValueError('Original source root provider required')
        self._original=(permission,self.expected,self.pid,self.thread,self.thread_object,provider,provider.__code__)
        if _reference_guards:
            self._original+=(True,)
            self._reference_guards=True
        self.failed=False;self.closed=False;self.complete=False;self.attempted=False;self.raw_errors=[]
        self.audit=_AUDIT_CLASS();self.boundaries=[];self.boundary=None;self.identity=None;self.token=None
        self._identity_pin=None
        self.physical_attempts=0
        self._physical_refusal=None

    def __bool__(self):raise TypeError('Source observations are not permission')

    def require(self):
        return self._structure(False)

    def _structure(self,diagnostic):
        verify,code=_VERIFY_ENTRY
        if _verify is not verify or verify.__code__ is not code:raise ValueError('Original source verifier entry changed')
        verify();_guard_identity(self.permission)
        original=self._original
        if (type(diagnostic) is not bool or type(original) is not tuple or len(original) not in (7,8)
                or len(original)==8 and original[7] is not True
                or ('_reference_guards' in vars(self)) is not (len(original)==8)
                or len(original)==8 and self._reference_guards is not original[7]
                or self.closed is not False or not diagnostic and (self.failed is not False or self.permission.failed)
                or _current() is not self or self.permission is not original[0]
                or type(self.expected) is not str or type(original[1]) is not str or self.expected!=original[1]
                or type(self.pid) is not int or type(self.thread) is not int
                or self.pid!=original[2] or self.thread!=original[3] or self.thread_object is not original[4]
                or self.pid!=os.getpid() or self.thread!=threading.get_ident()
                or self.thread_object is not threading.current_thread()):
            raise ValueError('Original source epoch/thread/lifetime changed')
        if self.identity is not self._identity_pin:raise ValueError('Original source identity binding changed')
        if type(self.audit) is not _AUDIT_CLASS:raise ValueError('Original source diagnostic owner changed')
        if (batch.policy._package_roots is not original[5] or type(original[5]) is not types.FunctionType
                or original[5].__code__ is not original[6]):raise ValueError('Original source root provider changed')

    def stop(self,error):
        self.failed=True;self.permission.failed=True
        if not any(value is error for value in self.raw_errors):self.raw_errors.append(error)
        if not any(value is error for value in self.permission.raw_errors):self.permission.raw_errors.append(error)
        try:
            error.bounded_source_epoch=self
            retain_failure_details(error,bounded_source_epoch_failure=self.evidence())
        except BaseException as diagnostic:self.raw_errors.append(diagnostic)

    def _forbid_physical_with_retained_metadata(self,error,retained_native_resources):
        """Failure-only refusal, never a substitute for successful verification.

        Unknown Metadata closure keeps ancestor handles. A diagnostic source
        pass cannot independently spend another full native resource budget.
        No clear/retry API: this epoch/permission stays failed and incomplete.
        """
        self._structure(True)
        if not isinstance(error,BaseException) or type(retained_native_resources) is not int or retained_native_resources<0:
            raise ValueError('Original failure and retained native resource count required')
        if self._physical_refusal is None:self._physical_refusal=(error,retained_native_resources)
        self.stop(error)

    def _forbid_physical_with_retained_receipts(self,error,retained_native_resources):
        """Failure-only resource refusal; None means the count is unknown.

        Receipt closure uncertainty must not be relabelled as Metadata, nor
        followed by a diagnostic source pass spending another native budget.
        This cannot clear a prior refusal or turn failed authority healthy.
        """
        self._structure(True)
        if (not isinstance(error,BaseException) or retained_native_resources is not None
                and (type(retained_native_resources) is not int or retained_native_resources<0)):
            raise ValueError('Original failure and exact or unknown retained receipt count required')
        if self._physical_refusal is None:self._physical_refusal=(error,retained_native_resources,'receipt')
        self.stop(error)

    def __enter__(self):
        current,code=_CURRENT_ENTRY
        if _current is not current or current.__code__ is not code:raise ValueError('Original source context entry changed')
        if self.attempted or current() is not None:raise ValueError('Source epochs cannot replay or nest')
        self.attempted=True;self.token=_ACTIVE.set(self)
        try:self.require();self.permission();return self
        except BaseException as error:
            self.stop(error);self.closed=True;_ACTIVE.reset(self.token);raise

    def __exit__(self,kind,error,traceback):
        primary=error
        try:
            if error is not None:self.stop(error)
            else:
                self.require()
                if self.boundary is not None:raise ValueError('Source boundary outlived its original owner')
                self.permission();self.require();self.complete=True
        except BaseException as cleanup:
            self.stop(cleanup)
            if error is None:primary=cleanup;raise
            error.bounded_source_epoch_exit_error=cleanup
        finally:
            self.closed=True
            try:
                if _ACTIVE is not _ACTIVE_PIN or _ACTIVE_PIN.get() is not self:
                    raise ValueError('Original source context changed before closure')
                _ACTIVE_PIN.reset(self.token)
            except BaseException as cleanup:
                self.stop(cleanup)
                if primary is None:primary=cleanup;raise
                primary.bounded_source_context_cleanup_error=cleanup
            finally:
                if primary is not None:self.stop(primary)
        return False

    def physical(self,diagnostic=False):
        self._structure(diagnostic);evidence={};manifest=None;primary=None
        self.physical_attempts+=1
        try:
            if self._physical_refusal is not None:
                refusal=self._physical_refusal
                if type(refusal) is not tuple or len(refusal) not in (2,3):
                    raise ValueError('Original retained-resource refusal required')
                original,retained=refusal[:2]
                if len(refusal)==3:
                    if refusal[2] not in ('receipt','source_archive'):raise ValueError('Original retained resource refusal required')
                    evidence.update(complete=False,phase='retained_'+refusal[2]+'_resource_refusal',
                        source_io_performed=False,retained_native_resources=retained,
                        retained_resource_count_known=retained is not None,native_resource_limit=32,
                        original_error_retained=True,authoring_authorized=False,release_authorized=False)
                    raise ValueError('Physical source IO refused while '+refusal[2]+' resource closure is uncertain') from original
                evidence.update(complete=False,phase='retained_metadata_resource_refusal',
                    source_io_performed=False,retained_native_resources=retained,native_resource_limit=32,
                    original_error_retained=True,authoring_authorized=False,release_authorized=False)
                raise ValueError('Physical source IO refused while Metadata resource closure is uncertain') from original
            selected=_archive_sources(self.permission)
            if selected is None:manifest=_READER(evidence=evidence)
            else:manifest,_,observed=selected;evidence.update(observed)
            identity=_physical_identity(evidence,manifest)
            if manifest!=json.loads(self.expected):raise ValueError('Original bound source contents changed')
            identity_text=json.dumps(identity,sort_keys=True,separators=(',',':'))
            if not (self.identity is None and len(self.audit)==0) and identity_text!=self.identity:
                raise ValueError('Original source file/namespace identity changed between observations')
            self._structure(diagnostic)
            if self.identity is None:self.identity=identity_text;self._identity_pin=identity_text
            return manifest
        except BaseException as error:
            primary=error
            observation=getattr(error,'source_archive_observation',None)
            if type(observation) is dict:evidence['source_archive_failure']=deepcopy(observation)
            retained=getattr(error,'source_archive_retained_pins',None)
            if type(retained) is dict and retained.get('state_uncertain') is True:
                evidence['retained_source_archive_resources']=deepcopy(retained)
                if self._physical_refusal is None:self._physical_refusal=(error,None,'source_archive')
            raise
        finally:
            row=dict(manifest=manifest,reader_evidence=evidence,diagnostic_after_failure=diagnostic)
            try:self.audit.append(row)
            except BaseException as recording:
                self.failed=True;self.permission.failed=True
                if primary is not None and not any(old is primary for old in self.raw_errors):self.raw_errors.append(primary)
                self.raw_errors.append(recording)
                recording.original_source_observation=row
                if primary is None:raise
                primary.source_observation_recording_error=recording

    def evidence(self):
        # Lossless ordered JSON runs, not expanded/deep-copied full history.
        result=dict(schema=1,complete=self.complete and self.closed and not self.failed,
            reference_guards_enabled=vars(self).get('_reference_guards') is True,
            failed=self.failed,closed=self.closed,state_uncertain=self.failed,
            source_manifest=json.loads(self.expected),
            source_identity_json=self.identity,
            physical_observations=self.audit.encoded(),
            read_only_boundaries=deepcopy(self.boundaries),
            errors=[dict(type=type(error).__name__,message=str(error)) for error in self.raw_errors],
            authoring_authorized=False,native_qualified=False,release_authorized=False)
        if self._physical_refusal is not None:
            tagged=len(self._physical_refusal)==3
            resource=self._physical_refusal[2] if tagged else 'metadata'
            result['physical_io_refusal']=dict(kind='retained_'+resource+'_resources',
                retained_native_resources=self._physical_refusal[1],source_verification_complete=False,
                authoring_authorized=False,release_authorized=False)
            if tagged:result['physical_io_refusal']['retained_resource_count_known']=self._physical_refusal[1] is not None
        return result


class _Boundary:
    def __init__(self,epoch,purpose):
        self.epoch=epoch;self.purpose=purpose;self.parent=None;self.frame=None
        self.context=None;self.attempted=False;self.closed=False;self.logical=False
        self._reference_group=None

    def __bool__(self):raise TypeError('A source boundary is not permission')

    def __enter__(self):
        epoch=self.epoch;entered=False
        try:
            epoch.require()
            if self.attempted or type(self.purpose) is not str or self.purpose not in _PURPOSES:
                raise ValueError('Fixed unused source boundary required')
            self.attempted=True;self.parent=epoch.boundary
            if self.parent is None:
                self.context=fences.private_source_review();round=self.context.__enter__();entered=True
                self.frame=dict(purposes=[self.purpose],round=round,verifying=True,provisional_reads=0,
                    logical_depth=0,complete=False,source_verification_pending=True,project_writes_permitted=False)
                epoch.boundary=self.frame;epoch.permission();self.frame['verifying']=False
            else:
                self.frame=self.parent
                group=_reference_current()
                if group is not None:
                    self._reference_group=group
                    self.logical=group.push(self)
                else:self.logical=self.purpose!='handoff' and self.frame['logical_depth']==0
                self.frame['round'].require()
                if self.purpose not in self.frame['purposes']:self.frame['purposes'].append(self.purpose)
                if self.logical:epoch.permission()
            if self.purpose!='handoff':self.frame['logical_depth']+=1
            return types.MappingProxyType(self.frame)
        except BaseException as error:
            epoch.stop(error)
            if self._reference_group is not None:
                try:self._reference_group.pop(self)
                except BaseException as cleanup:error.reference_group_entry_cleanup_error=cleanup
            if entered:
                self.context.__exit__(type(error),error,error.__traceback__);epoch.boundary=self.parent
            raise

    def __exit__(self,kind,error,traceback):
        epoch=self.epoch;primary=error;attempts=epoch.physical_attempts
        try:
            if self.closed or epoch.boundary is not self.frame:raise ValueError('Original source boundary lifetime changed')
            if self._reference_group is not None:self._reference_group._structure()
            self.closed=True
            epoch.require()
            if self.purpose!='handoff':self.frame['logical_depth']-=1
            if self.parent is None:
                self.frame['verifying']=True;epoch.permission();epoch.require()
                self.frame['round'].require()
                if primary is None:self.frame['complete']=True;self.frame['source_verification_pending']=False
            elif self.logical:epoch.permission()
        except BaseException as cleanup:
            if primary is not None:epoch.stop(primary)
            else:epoch.stop(cleanup)
            if self.parent is None and epoch.physical_attempts==attempts:
                try:epoch.physical(diagnostic=True)
                except BaseException as diagnostic:
                    cleanup.bounded_source_diagnostic_exit_error=diagnostic
                    epoch.raw_errors.append(diagnostic)
            epoch.stop(cleanup)
            if primary is None:primary=cleanup;raise
            primary.bounded_source_boundary_exit_error=cleanup
        finally:
            if primary is not None:epoch.stop(primary)
            if self._reference_group is not None:
                try:self._reference_group.pop(self)
                except BaseException as cleanup:
                    epoch.stop(cleanup)
                    if primary is None:raise
                    primary.reference_group_child_cleanup_error=cleanup
            if self.parent is None:
                try:
                    if self.context is not None:self.context.__exit__(type(primary) if primary else None,primary,traceback)
                except BaseException as cleanup:
                    epoch.stop(cleanup);self.frame['complete']=False;self.frame['source_verification_pending']=True
                    if primary is None:raise
                    primary.bounded_source_boundary_close_error=cleanup
                finally:
                    epoch.boundary=self.parent
                    if self.frame is not None:
                        epoch.boundaries.append({key:deepcopy(value) for key,value in self.frame.items() if key!='round'})
        return False


class _ReferenceGroup:
    """Explicit source-only grouping, NEVER permission or a guard result.

    The old root/logical permission schedule is independently simulated for
    every child boundary. Only physical SOURCE observations are coalesced.
    No consumer is selected by constructing/importing this private helper.
    """
    def __init__(self,epoch):
        if type(epoch) is not SourceEpoch:raise ValueError('Original source epoch required')
        epoch.require()
        self.epoch=epoch;self.context=None;self.frame=None;self.token=None
        self._binding=(epoch,epoch.permission,None,None,None,None)
        self._binding_pin=self._binding
        self.stack=();self._stack_pin=self.stack
        self.attempted=False;self.closed=False;self.failed=False;self.complete=False
        self.state_uncertain=False;self.raw_errors=[]

    def __bool__(self):raise TypeError('Reference source grouping is not permission')

    def _structure(self,diagnostic=False):
        function,code=_REFERENCE_VERIFY_ENTRY
        if _verify_reference_fence is not function or function.__code__ is not code:
            raise ValueError('Original reference source verifier changed')
        function()
        binding=self._binding
        if (binding is not self._binding_pin or type(binding) is not tuple or len(binding)!=6
                or self.epoch is not binding[0] or type(self.epoch) is not SourceEpoch
                or self.epoch.permission is not binding[1] or self.context is not binding[2]
                or self.frame is not binding[3] or self.stack is not self._stack_pin
                or type(self.stack) is not tuple or self.closed is not False
                or type(self.attempted) is not bool or type(self.failed) is not bool
                or self.complete is not False or not diagnostic and self.failed is not False):
            raise ValueError('Original reference group binding/lifetime changed')
        self.epoch._structure(diagnostic)
        if self.context is not None:
            if type(self.context) is not _Boundary:raise ValueError('Original reference source context type changed')
            context=object.__getattribute__(self.context,'__dict__')
            if type(binding[4]) is not fences._SourceReviewContext or type(binding[5]) is not fences._SourceReviewRound:
                raise ValueError('Original reference source fence types changed')
            source_context=object.__getattribute__(binding[4],'__dict__')
            source_round=object.__getattribute__(binding[5],'__dict__')
            if (type(self.context) is not _Boundary or self.epoch.boundary is not self.frame
                    or context.get('epoch') is not self.epoch or context.get('frame') is not self.frame
                    or context.get('parent') is not None or context.get('closed') is not False
                    or context.get('context') is not binding[4] or self.frame.get('round') is not binding[5]
                    or source_context.get('round') is not binding[5] or source_context.get('closed') is not False
                    or source_context.get('fence') is not _REFERENCE_PROCESS or source_context.get('attempted') is not True
                    or source_round.get('fence') is not _REFERENCE_PROCESS or source_round.get('closed') is not False
                    or type(source_round.get('thread')) is not int or source_round['thread']!=self.epoch.thread
                    or source_round.get('thread_object') is not self.epoch.thread_object
                    or _REFERENCE_PROCESS.source_reviewing is not binding[5]):
                raise ValueError('Original reference source boundary changed')
        if self.token is not None and _reference_current() is not self:
            raise ValueError('Original reference group context changed')
        for row in self.stack:
            if (type(row) is not tuple or len(row)!=3 or type(row[0]) is not _Boundary
                    or type(row[1]) is not str or type(row[2]) is not bool
                    or row[0].epoch is not self.epoch or row[0].frame is not self.frame
                    or type(row[0].purpose) is not str or row[0].purpose!=row[1] or row[0]._reference_group is not self
                    or row[0].logical is not row[2]):
                raise ValueError('Original reference group child stack changed')
        if not diagnostic and self.frame is not None:self.frame['round'].require()

    def stop(self,error):
        self.failed=True;self.complete=False
        if all(error is not old for old in self.raw_errors):self.raw_errors.append(error)
        self._binding_pin[0].stop(error)

    def __enter__(self):
        entered=False;was_open=self.token is not None and self.closed is False
        try:
            self._structure()
            if self.attempted or _reference_current() is not None or self.epoch.boundary is not None:
                raise ValueError('Reference grouping requires its own unused source lifetime')
            self.attempted=True
            context=readonly_source_boundary('lineage')
            context.__enter__();entered=True
            self.context=context;self.frame=self.epoch.boundary
            self._binding=(self.epoch,self.epoch.permission,context,self.frame,context.context,context.context.round)
            self._binding_pin=self._binding
            self.token=_REFERENCE_PIN.set(self)
            self._structure();return self
        except BaseException as error:
            self.stop(error)
            if was_open:raise  # Preserve the original owner's cleanup lifetime.
            if entered:
                try:context.__exit__(type(error),error,error.__traceback__)
                except BaseException as cleanup:error.reference_group_entry_cleanup_error=cleanup
            if self.token is not None and _reference_current() is self:_REFERENCE_PIN.reset(self.token)
            self.closed=True;raise

    def push(self,boundary):
        self._structure()
        if self.token is None or self.context is None or self.frame is None:
            raise ValueError('Active original reference group required')
        if (type(boundary) is not _Boundary or boundary.epoch is not self.epoch
                or boundary.parent is not self.frame or boundary.frame is not self.frame
                or boundary._reference_group is not self or boundary.closed is not False or boundary.attempted is not True):
            raise ValueError('Original reference group child required')
        # Exactly the old standalone-root / nested-logical rule, independent
        # of the additional outer group's own logical_depth and permissions.
        scheduled=not self.stack or boundary.purpose!='handoff' and all(row[1]=='handoff' for row in self.stack)
        self.stack=self.stack+((boundary,boundary.purpose,scheduled),);self._stack_pin=self.stack
        return scheduled

    def pop(self,boundary):
        self._structure(True)  # Bookkeeping after failure is NEVER authority.
        if self.token is None or self.context is None or self.frame is None:
            raise ValueError('Active original reference group required')
        if not self.stack or self.stack[-1][0] is not boundary:
            raise ValueError('Original reference group requires LIFO child closure')
        self.stack=self.stack[:-1];self._stack_pin=self.stack

    def __exit__(self,kind,error,traceback):
        primary=error if error is not None else (self.raw_errors[0] if self.raw_errors else None)
        if primary is None and self._binding_pin[0].failed and self._binding_pin[0].raw_errors:
            primary=self._binding_pin[0].raw_errors[0]
        safe=False
        try:
            self._structure(True);safe=True
            if self.stack or self.frame.get('logical_depth')!=1:
                self.state_uncertain=True
                raise ValueError('Reference source group has unfinished children')
            self._structure()
        except BaseException as failure:
            if primary is None:primary=failure
            elif failure is not primary:primary.reference_group_live_exit_error=failure
        if primary is not None:self.stop(primary)
        try:
            if safe:self.context.__exit__(type(primary) if primary is not None else None,primary,traceback)
            else:self.state_uncertain=True  # Never invoke changed/foreign cleanup.
        except BaseException as cleanup:
            if primary is None:primary=cleanup
            elif cleanup is not primary:primary.reference_group_source_exit_error=cleanup
            self.stop(cleanup)
        finally:
            self.closed=True
            try:
                if _reference_current() is not self:raise ValueError('Reference context closure uncertain')
                _REFERENCE_PIN.reset(self.token)
            except BaseException as cleanup:
                self.state_uncertain=True
                if primary is None:primary=cleanup
                else:primary.reference_group_context_exit_error=cleanup
                self.stop(cleanup)
        if primary is not None:
            if error is None:raise primary
        else:self.complete=True
        return False


def _verify_reference_fence():
    verify,code=_VERIFY_ENTRY
    if _verify is not verify or verify.__code__ is not code:raise ValueError('Original source verifier changed')
    verify()
    if fences._PROCESS_FENCE is not _REFERENCE_PROCESS:
        raise ValueError('Original reference source process fence changed')
    for name,cls,fields in _REFERENCE_FENCE_CLASSES:
        current=vars(cls)
        if vars(fences).get(name) is not cls or tuple(current)!=tuple(key for key,_,_ in fields):
            raise ValueError('Original reference source fence class changed')
        for key,value,code in fields:
            if current[key] is not value or code is not None and value.__code__ is not code:
                raise ValueError('Original reference source fence code changed')
    function,code=_REFERENCE_FACTORY
    if fences.private_source_review is not function or function.__code__ is not code:
        raise ValueError('Original reference source fence factory changed')


def readonly_reference_sources():
    """Explicit private source coalescing only; no owner/guard auto-selection."""
    function,code=_REFERENCE_VERIFY_ENTRY
    if _verify_reference_fence is not function or function.__code__ is not code:
        raise ValueError('Original reference source verifier changed')
    function()
    epoch=_current()
    if epoch is None:raise ValueError('Explicit original source epoch required')
    return _ReferenceGroup(epoch)


def permission_source_observation(permission,_reference_guards=False):
    verify,code=_VERIFY_ENTRY
    if _verify is not verify or verify.__code__ is not code:raise ValueError('Original source verifier entry changed')
    verify();return SourceEpoch(permission,_reference_guards)


def readonly_reference_guard():
    """Explicit original read guards only; never wraps run/SDK dispatch.

    Nested guards already covered by the original source fence retain their
    original boundary scheduling. No group is created in the legacy route.
    """
    from contextlib import nullcontext
    verify,code=_VERIFY_ENTRY
    if _verify is not verify or verify.__code__ is not code:raise ValueError('Original source verifier entry changed')
    verify();epoch=_current()
    if epoch is None:return nullcontext()
    try:
        epoch.require()
        if len(epoch._original)==7:return nullcontext()
        if epoch.boundary is not None:
            point=_SEGMENT_BINDING[5](epoch)
            return nullcontext() if point is None else point
        return readonly_reference_sources()
    except BaseException as error:
        epoch.stop(error)
        raise


def readonly_prewrite_source_review():
    """Private source-only segment; original reference points are preserved."""
    verify,code=_VERIFY_ENTRY
    if _verify is not verify or verify.__code__ is not code:raise ValueError('Original source verifier entry changed')
    verify();_SEGMENT_BINDING[1]()
    return _SEGMENT_BINDING[3]()


def readonly_source_boundary(purpose):
    current,code=_CURRENT_ENTRY
    if _current is not current or current.__code__ is not code:raise ValueError('Original source context entry changed')
    epoch=current()
    if epoch is None:
        from contextlib import nullcontext
        return nullcontext()
    verify,code=_VERIFY_ENTRY
    if _verify is not verify or verify.__code__ is not code:raise ValueError('Original source verifier entry changed')
    verify();return _Boundary(epoch,purpose)


def read_permission_sources(permission,reader,row):
    current,code=_CURRENT_ENTRY
    if _current is not current or current.__code__ is not code:raise ValueError('Original source context entry changed')
    epoch=current()
    if epoch is None:
        selected=_archive_sources(permission)
        if selected is None:return reader()  # EXACT original directory call shape.
        _guard_identity(permission)
        if reader is not _READER or type(row) is not dict:
            raise ValueError('Original archive source guard/reader/observation required')
        row['source_origin']=selected[1];return selected[0]
    try:
        verify,code=_VERIFY_ENTRY
        if _verify is not verify or verify.__code__ is not code:raise ValueError('Original source verifier entry changed')
        verify();epoch.require()
        if permission is not epoch.permission or reader is not _READER or type(row) is not dict:
            raise ValueError('Original source guard/reader/observation required')
        frame=epoch.boundary;pending=frame is not None and not frame['verifying']
        row.update(source_verification_pending=pending,
            source_observation='provisional_read_only_entry' if pending else 'fresh_full_manifest',project_writes_permitted=False)
        if pending:
            frame['round'].require();frame['provisional_reads']+=1
            return json.loads(epoch.expected)
        return epoch.physical()
    except BaseException as error:epoch.stop(error);raise


def _install_segment_module(module):
    """One definition-time link, supporting either private import order."""
    import sys
    if '_SEGMENT_BINDING' in globals():raise ValueError('Source segment cannot rebind')
    name=__package__+'.fmod_readonly_source_segment'
    if (type(module) is not types.ModuleType or vars(module).get('__name__')!=name
            or sys.modules.get(name) is not module):
        raise ValueError('Original source-segment module required at definition')
    rows=[]
    for key in ('require_implementation','readonly_source_segment','try_reference_point'):
        function=vars(module).get(key)
        if type(function) is not types.FunctionType:
            raise ValueError('Fixed repository source-segment definitions required')
        if key=='readonly_source_segment':
            # @contextmanager's wrapper belongs to contextlib, not this module.
            # Qualify only that exact stdlib wrapper plus its original local
            # generator/closure, rather than relaxing all function globals.
            from contextlib import contextmanager
            generator=function.__dict__.get('__wrapped__');cells=function.__closure__
            if type(generator) is not types.FunctionType or generator.__globals__ is not vars(module):
                raise ValueError('Original repository source-segment generator required')
            expected=contextmanager(generator)
            if (function.__code__ is not expected.__code__ or function.__globals__ is not expected.__globals__
                    or type(cells) is not tuple or len(cells)!=1 or type(cells[0]) is not types.CellType
                    or cells[0].cell_contents is not generator):
                raise ValueError('Original stdlib source-segment wrapper required')
        elif function.__globals__ is not vars(module):
            raise ValueError('Fixed repository source-segment globals required')
        rows.extend((function,function.__code__))
    globals()['_SEGMENT_BINDING']=(module,*rows)
    globals()['_SEGMENT_BINDING_PIN']=(_SEGMENT_BINDING,)


_LIMITS=batch.LIMITS
_FUNCTIONS=tuple((fn.__name__,fn,fn.__code__,fn.__defaults__) for fn in
    (_current,_reference_current,_verify,_guard_identity,_physical_identity,_archive_sources,permission_source_observation,
     readonly_source_boundary,read_permission_sources,_verify_reference_fence,readonly_reference_sources,readonly_reference_guard,
     readonly_prewrite_source_review,_install_segment_module))
_METHODS=tuple((kind,name,fn,fn.__code__,fn.__defaults__) for kind in (SourceEpoch,_Boundary,_ReferenceGroup,_AUDIT_CLASS)
    for name,fn in vars(kind).items() if inspect.isfunction(fn))
_VERIFY_ENTRY=_verify,_verify.__code__
_CURRENT_ENTRY=_current,_current.__code__
_REFERENCE_PROCESS=fences._PROCESS_FENCE
_REFERENCE_FACTORY=fences.private_source_review,fences.private_source_review.__code__
_REFERENCE_VERIFY_ENTRY=_verify_reference_fence,_verify_reference_fence.__code__
_REFERENCE_FENCE_CLASSES=tuple((name,cls,tuple((key,value,value.__code__ if inspect.isfunction(value) else None)
    for key,value in vars(cls).items())) for name,cls in
    (('_SourceReviewContext',fences._SourceReviewContext),('_SourceReviewRound',fences._SourceReviewRound),
     ('_ReviewRound',fences._ReviewRound),('_PrivateReviewFence',fences._PrivateReviewFence)))

# All source classes/functions above exist before this cyclic private module
# binds them. No first-observed callback, IO or permission is acquired here.
from batchweaponiser.fmod import fmod_readonly_source_segment as _segment_module
if 'require_implementation' in vars(_segment_module) and '_SEGMENT_BINDING' not in globals():
    _install_segment_module(_segment_module)
