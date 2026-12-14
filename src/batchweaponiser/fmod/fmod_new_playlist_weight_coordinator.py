"""Original held permission/member→weight composition; not native admission."""
from copy import deepcopy
from batchweaponiser.fmod.fmod_bounded_source_epoch import readonly_reference_guard,readonly_prewrite_source_review
import math
from batchweaponiser.fmod.fmod_new_playlist_mode_permission import NewPlaylistModePermissionGuard
from batchweaponiser.fmod.fmod_new_playlist_sound_coordinator import NewPlaylistSoundHandoff
from batchweaponiser.fmod.fmod_new_playlist_member import review_new_playlist_member_step
from batchweaponiser.fmod.fmod_scalars import _json
from batchweaponiser.fmod.fmod_new_playlist_weight_metadata_io import NewPlaylistWeightMetadataTracker
from batchweaponiser.fmod.fmod_new_playlist_sound_metadata_io import NewPlaylistSoundMetadataTracker
from batchweaponiser.fmod.fmod_private_review_fence import _call_private_port
from batchweaponiser.fmod.fmod_lineage_obligations import defer_original_parent,UNHANDLED


def _prepare_field_write(owner,receipt,entry,step):
    """Original write-free suffix; close SOURCE-only grouping before SDK IO."""
    function,code=_SOURCE_REVIEW_ENTRY
    if readonly_prewrite_source_review is not function or function.__code__ is not code:
        raise ValueError('Original weight pre-write source review changed')
    with function():
        owner.report['phase']='write_'+step;owner._guard()
        owner.journal.verify(receipt,stage='playlist_weight_prepared',value=entry)
        if owner.metadata is not None:
            owner.metadata.imminent_step();owner._guard()
            owner.journal.verify(receipt,stage='playlist_weight_prepared',value=entry)


_SOURCE_REVIEW_ENTRY=readonly_prewrite_source_review,readonly_prewrite_source_review.__code__
_FIELD_PREPARATION_ENTRY=_prepare_field_write,_prepare_field_write.__code__


def weight_entries(contract,operation_id,members):
    operations=contract['creation_plan']['operations'];matches=[v for v in operations if v['id']==operation_id]
    if len(matches)!=1 or not members or len(members)>500:raise ValueError('Exact weight operation/original members required')
    op=matches[0];data=op['data'];enabled=[v for v in operations if v['enabled'] is True];position=enabled.index(op)
    scope=contract['creation_scope']
    if (op['type']!='initialize_playlist_weights' or op['enabled'] is not True or position<1 or enabled[position-1]['id']!=members[-1]['operation_id']
            or data['container']!=contract['container_ref'] or scope['deletions'] or
            not any(v['ref']==data['container'] and 'PlayPercentage' in v['types'] for v in scope['create_under'])):
        raise ValueError('Original immediate weight operation and independent grant required')
    entries=data.get('entries');lookup={'op:'+v['operation_id']:v['sound_id'] for v in members}
    if len(lookup)!=len(members) or len(set(lookup.values()))!=len(members) or type(entries) is not list or len(entries)!=len(members):
        raise ValueError('Complete unique original weight member vector required')
    result=[];seen=set();total=0
    for entry in entries:
        if type(entry) is not dict or set(entry)!={'sound','percentage'}:raise ValueError('Exact weight entry shape required')
        ref=entry['sound'];percentage=entry['percentage']
        if type(ref) is not str or ref not in lookup or ref in seen or type(percentage) not in (int,float) or not math.isfinite(percentage) or not 0<=percentage<=100 or percentage==0 and math.copysign(1,percentage)<0:
            raise ValueError('Unique original member and finite percentage required')
        # JS JSON emits exact integral Numbers without a fractional suffix.
        # Normalize DERIVED intent only, after every original numeric guard;
        # do not round/clamp fractions or rewrite the bound contract/Token.
        if type(percentage) is float and percentage.is_integer():percentage=int(percentage)
        seen.add(ref);total+=percentage;result.append(dict(sound_ref=ref,sound_id=lookup[ref],percentage=percentage))
    if total!=100:raise ValueError('Complete explicit weight percentages must sum100')
    return result


class NewPlaylistWeightCoordinator:
    def __init__(self,permission,member,port,operation_id,*,live_guard,metadata=None,_readonly_report_verification=False):
        if type(_readonly_report_verification) is not bool:
            raise ValueError('Exact private weight read-only selection required')
        methods=('prepare_next','accept_journal','write_prepared','read_current')
        if (type(permission) is not NewPlaylistModePermissionGuard or type(member) is not NewPlaylistSoundHandoff or
                permission.failed or member.failed or not callable(live_guard) or any(not callable(getattr(port,k,None)) for k in methods)):
            raise ValueError('Original consumed permission/member and fixed weight port required')
        self.permission=permission;self.member=member;self.port=port;self.operation_id=operation_id;self.live_guard=live_guard;self.journal=permission.journal
        self.failed=False;self.attempted=False;self.raw_errors=[];self._records=[];self.previous=None;self.weights=[]
        self._completion=None;self._records_binding=None;self._handoff=None
        if _readonly_report_verification:self._readonly_report_verification=True
        self.owned=member.owned(permission);self.members=member.members(permission)
        self.entries=weight_entries(self.journal.contract,operation_id,self.members)
        if metadata is not None and (type(metadata) is not NewPlaylistWeightMetadataTracker or metadata.failed or metadata.journal is not self.journal):
            raise ValueError('Original typed weight Metadata tracker/journal required')
        self.metadata=metadata;self._metadata=metadata;self._metadata_guard=None if metadata is None else metadata.guard;self._prior_metadata=None
        if metadata is not None:
            previous=member._owner.metadata
            keys=('saved','pending','merged','saved_directories','pending_directories','project_file_observation','project_identity')
            if (type(previous) is not NewPlaylistSoundMetadataTracker or previous.failed or previous.member_sequence!=4 or previous.member_pending is not None or metadata._snapshot!=previous._snapshot or
                    any(metadata.baseline[k]!=previous.expected[k] for k in keys)):
                raise ValueError('Original member-to-weight Metadata snapshot/baseline required')
            self._prior_metadata=(previous,deepcopy(previous.expected),deepcopy(metadata.baseline),deepcopy(metadata._snapshot))
        self._original=(permission,member,port,operation_id,live_guard,self.journal)
        self._methods={k:getattr(port,k) for k in methods};self._bindings=_json((self.owned,self.members,self.entries))
        self.report=dict(schema=1,ok=False,phase='prepared',steps=[],receipts=[],errors=[],writes_may_have_applied=False,state_uncertain=False,
            native_qualified=False,full_metadata_verified=False,release_authorized=False)
        member.require(permission,self.owned,claimant=self);self._guard()

    def _guard(self):
        try:
            deferred=defer_original_parent(self,'weight_owner',self.permission)
            if deferred is not UNHANDLED:return deferred
            select,code=_WEIGHT_AUTO_REVIEW_IMPLEMENTATION
            if _try_bound_weight_review is not select or select.__code__ is not code:
                raise ValueError('Original weight review selection changed')
            reviewed=select(self)
            if reviewed is not UNHANDLED:return reviewed
            import inspect
            reference,reference_code=_WEIGHT_REFERENCE_IMPLEMENTATION
            if (inspect.getattr_static(self,'_guard_reference') is not reference
                    or reference.__code__ is not reference_code):
                raise ValueError('Original weight reference guard changed')
            return reference(self)
        except BaseException as error:
            self.failed=True
            if not any(value is error for value in self.raw_errors):self.raw_errors.append(error)
            fields=object.__getattribute__(self,'__dict__');member=fields.get('member')
            if type(member) is NewPlaylistSoundHandoff:
                held=object.__getattribute__(member,'__dict__')
                if held.get('_claimant') is self:
                    held['failed']=True;errors=held.get('raw_errors')
                    if type(errors) is list and all(value is not error for value in errors):errors.append(error)
            error.new_playlist_weight_coordinator=self;raise

    def _guard_reference(self):
        """Original recursive reference; selected contexts NEVER retry here."""
        from batchweaponiser.fmod.fmod_receipt_checkpoint import receipt_checkpoint
        entered=False
        try:
            if getattr(self,'_guard_active',False):raise ValueError('Original weight guard cannot reenter')
            self._guard_active=True;entered=True
            # Completed owners do not dispatch. Their read-only ancestry may
            # run under the mode owner's existing checkpoint; do not open a
            # nested pool. Full semantic/live checks still execute each time.
            # No delayed source verification: every original permission check
            # still performs its complete source/Token/lease read.
            if self._completion is not None:return self._guard_original()
            with receipt_checkpoint(self._original[5]):return self._guard_original()
        except BaseException as error:
            self.failed=True
            if not any(value is error for value in self.raw_errors):self.raw_errors.append(error)
            error.new_playlist_weight_coordinator=self;raise
        finally:
            if entered:self._guard_active=False

    def _guard_original(self):
        with readonly_reference_guard():return self._guard_reference_body()

    def _guard_reference_body(self):
        permission,member,port,operation_id,live_guard,journal=self._original
        def pins():
            if (self.failed or self.permission is not permission or self.member is not member or self.port is not port or self.operation_id!=operation_id or
                    self.live_guard is not live_guard or self.journal is not journal or permission.journal is not journal or
                    self.metadata is not self._metadata or self.metadata is not None and (self.metadata.failed or self.metadata.journal is not journal or self.metadata.guard is not self._metadata_guard) or
                    any(getattr(port,k)!=v for k,v in self._methods.items()) or _json((self.owned,self.members,self.entries))!=self._bindings):
                raise ValueError('Original weight coordinator components changed')
            if member.members(permission)!=self.members or weight_entries(journal.contract,operation_id,self.members)!=self.entries:
                raise ValueError('Original weight member/plan lineage changed')
            if self._prior_metadata is not None:
                previous,expected,baseline,snapshot=self._prior_metadata
                if (member._owner.metadata is not previous or previous.failed or previous.expected!=expected or previous._snapshot!=snapshot or self.metadata.baseline!=baseline or self.metadata._snapshot!=snapshot):
                    raise ValueError('Original member-to-weight Metadata lineage changed')
        pins();permission();member.require(permission,self.owned,claimant=self)
        if live_guard() is not True:raise ValueError('Original live weight authority unavailable')
        pins();permission();member.require(permission,self.owned,claimant=self);pins();return True

    def _record(self,stage,value):
        original=deepcopy(value);receipt=self.journal.append(stage,original);self.journal.verify(receipt,stage=stage,value=original)
        self._records.append((stage,deepcopy(receipt),original));self.report['receipts'].append(deepcopy(receipt));return receipt

    def run(self):
        if self.attempted or self.failed:raise ValueError('Original weight owner cannot replay/continue')
        self.attempted=True
        try:
            for sequence in range(len(self.entries)*4):
                item=self.entries[sequence//4];phase=sequence%4;step=('create_weight','attach_weight','link_weight','set_percentage')[phase]
                self.report['phase']='prepare_'+step;self._guard();prepared=self.port.prepare_next()
                if type(prepared) is not dict or set(prepared)!={'stage','entry','writes_performed'} or prepared['stage']!='awaiting_journal' or prepared['writes_performed'] is not False:
                    raise ValueError('Original write-free weight preparation required')
                entry=deepcopy(prepared['entry']);expected=dict(initialization_sha256=self.journal.expected,operation_id=self.operation_id,sequence=sequence,
                    entry_index=sequence//4,step=step,container_id=self.owned['container_id'],sound_id=item['sound_id'],sound_ref=item['sound_ref'],
                    weight_id=None if phase==0 else self.weights[-1],percentage=item['percentage'])
                if type(entry) is not dict or set(entry)!=set(expected)|{'before'} or type(entry['sequence']) is not int or type(entry['entry_index']) is not int or any(_json(entry[k])!=_json(v) for k,v in expected.items()):
                    raise ValueError('Weight intent differs from exact original plan')
                prior=self.member._owner.previous if self.previous is None else self.previous
                if _json(entry['before'])!=_json(prior):raise ValueError('Original weight graph prefix discontinuity')
                if self.metadata is not None:
                    self.report['phase']='metadata_prepare_'+step;self._guard()
                    self._record('metadata_prepare',self.metadata.prepare_step(step,self.owned['container_id'],item['sound_id'],expected['weight_id'],item['percentage']))
                self.report['phase']='persist_'+step;receipt=self._record('playlist_weight_prepared',entry);self._guard()
                self.journal.verify(receipt,stage='playlist_weight_prepared',value=entry)
                ack=_call_private_port('playlist_weight_ack',self.port,deepcopy(receipt),deepcopy(entry))
                if type(ack) is not dict or set(ack)!={'accepted','writes_performed'} or ack['accepted'] is not True or ack['writes_performed'] is not False:raise ValueError('Original weight journal ACK required')
                prepare,prepare_code=_FIELD_PREPARATION_ENTRY
                if _prepare_field_write is not prepare or prepare.__code__ is not prepare_code:
                    raise ValueError('Original weight pre-write sequence changed')
                prepare(self,receipt,entry,step)
                self.report['writes_may_have_applied']=True
                observed=_call_private_port('playlist_weight',self.port)
                if type(observed) is not dict or set(observed)!={'entry','before','after','created_records','native_qualified'} or observed['native_qualified'] is not False or _json(observed['entry'])!=_json(entry) or _json(observed['before'])!=_json(entry['before']):
                    raise ValueError('Original complete weight observation required')
                if phase==0:
                    records=observed['created_records']
                    if type(records) is not list or len(records)!=1 or set(records[0])!={'id','entity'} or records[0]['entity']!='PlayPercentage':raise ValueError('One original weight creation record required')
                    self.weights.append(records[0]['id'])
                proof=review_new_playlist_member_step(observed['before'],observed['after'],step=step,container_id=self.owned['container_id'],sound_id=item['sound_id'],weight_id=self.weights[-1],percentage=item['percentage'])
                if observed['created_records']!=proof['created_records']:raise ValueError('Original weight records differ from independent proof')
                if self.metadata is not None:
                    self.report['phase']='metadata_observe_'+step;self._guard()
                    self._record('metadata_observed',self.metadata.observe_step(self.weights[-1]))
                self.previous=deepcopy(observed['after']);self.report['steps'].append(step)
                self._record('playlist_weight_observed',dict(receipt=receipt,observed=observed,independent=proof));self._guard()
            self.report['phase']='final';self._guard();final=self.port.prepare_next()
            observed=[value['observed'] for stage,_,value in self._records if stage=='playlist_weight_observed']
            if (type(final) is not dict or set(final)!={'stage','state'} or final['stage']!='completed_held' or type(final['state']) is not dict or final['state'].get('completed') is not True or
                    final['state'].get('failed') is not False or type(final['state'].get('sequence')) is not int or final['state']['sequence']!=len(self.entries)*4 or _json(final['state'].get('records'))!=_json(observed)):
                raise ValueError('Original completed held weight state/records required')
            if _json(self.port.read_current())!=_json(self.previous):raise ValueError('Original final weights changed')
            final_metadata=None
            if self.metadata is not None:
                final_metadata=self.metadata.final(len(self.entries));self._record('metadata_final',final_metadata);self._guard()
                if _json(self.metadata.final(len(self.entries)))!=_json(final_metadata):raise ValueError('Weight Metadata changed after final authority')
            self._record('playlist_weight_held',dict(final=final,weights=self.weights,after=self.previous));self._guard()
            if _json(self.port.read_current())!=_json(self.previous):raise ValueError('Weights changed after final publication')
            if self.metadata is not None and _json(self.metadata.final(len(self.entries)))!=_json(final_metadata):raise ValueError('Weight Metadata changed during publication')
            for stage,receipt,value in self._records:self.journal.verify(receipt,stage=stage,value=value)
            self.report.update(ok=True,phase='completed_held')
            self._completion=_json(self.report);self._records_binding=_json(self._records);return deepcopy(self.report)
        except BaseException as error:
            self.failed=True;self.raw_errors.append(error);self.report.update(ok=False,state_uncertain=self.report['writes_may_have_applied'])
            self.report['errors'].append(dict(phase=self.report['phase'],type=type(error).__name__,message=str(error),details=getattr(error,'details',None)))
            if not self.journal.failed:
                try:self._record('failure',self.report)
                except BaseException as secondary:self.raw_errors.append(secondary);self.report['errors'].append(dict(phase='failure_publication',type=type(secondary).__name__,message=str(secondary)))
            error.new_playlist_weight_coordinator=self;raise

    def original_handoff(self,*,_published_records=False):
        if type(_published_records) is not bool:raise ValueError('Exact private weight publication selection required')
        if self._handoff is not None:raise ValueError('Original weight handoff already issued')
        from batchweaponiser.fmod.fmod_new_playlist_weight_handoff import NewPlaylistWeightHandoff
        if _published_records:
            try:value=NewPlaylistWeightHandoff(self,_published_records=True)
            except BaseException as error:
                self.failed=True
                if not any(value is error for value in self.raw_errors):self.raw_errors.append(error)
                error.new_playlist_weight_coordinator=self;raise
        else:value=NewPlaylistWeightHandoff(self)
        self._handoff=value;return value


def _try_bound_weight_review(owner):
    """Eligible bound private guard only, not a new claim or write admission."""
    from batchweaponiser.fmod.fmod_lineage_obligations import ACTIVE
    if ACTIVE.get() is not None:return UNHANDLED
    if type(owner) is not NewPlaylistWeightCoordinator:return UNHANDLED
    from batchweaponiser.fmod.fmod_member_binding_snapshot import _fields
    fields=_fields(owner,NewPlaylistWeightCoordinator)
    selected_namespace='_readonly_report_verification' in fields
    if selected_namespace and fields['_readonly_report_verification'] is not True:
        raise ValueError('Exact original private weight read-only selection required')
    member=fields.get('member');permission=fields.get('permission');metadata=fields.get('metadata')
    if (fields.get('failed') is not False or fields.get('_guard_active',False) is not False
            or type(member) is not NewPlaylistSoundHandoff
            or type(permission) is not NewPlaylistModePermissionGuard
            or permission.failed or fields.get('journal') is not permission.journal
            or metadata is not None and (type(metadata) is not NewPlaylistWeightMetadataTracker
                or metadata.failed or metadata.journal is not permission.journal)):
        return UNHANDLED
    held=_fields(member,NewPlaylistSoundHandoff)
    if (held.get('failed') is not False or held.get('_claimant') is not owner
            or held.get('_permission') is not permission or held.get('_journal') is not permission.journal):
        return UNHANDLED
    from batchweaponiser.fmod.fmod_receipt_checkpoint import _active
    if _active.get() is not None:return UNHANDLED
    from batchweaponiser.fmod.fmod_private_review_fence import private_review_is_idle
    idle=private_review_is_idle()
    if type(idle) is not bool:raise ValueError('Original private weight review availability must be known')
    if not idle:return UNHANDLED
    from batchweaponiser.fmod.fmod_original_lineage_round import review_original_weight_owner
    options=(dict(_binary_members=True,_tail_admission=True,_compact_weights=True,_namespace_batch=True,_compact_prefix=True)
             if selected_namespace else {})
    from batchweaponiser.fmod.fmod_new_playlist_mode_journal import NewPlaylistModeJournal
    selected_window=(selected_namespace and type(permission.journal) is NewPlaylistModeJournal
        and '_canonical_store' in object.__getattribute__(permission.journal,'__dict__'))
    if selected_window:options['_receipt_read_window']=True
    evidence={};result=review_original_weight_owner(owner,evidence=evidence,**options)
    if (result is not evidence or result.get('complete') is not True
            or type(result.get('receipt_resources')) is not dict or result['receipt_resources'].get('closure_complete') is not True
            or any(result.get(key) is not False for key in ('authoring_authorized','native_qualified',
                'public_execution_qualified','release_authorized','new_claims_acquired'))):
        raise ValueError('Original weight read review/closed resources required; never authoring permission')
    if selected_namespace:
        batch=result.get('namespace_batch')
        if (result.get('tail_receipt_admission') is not True
                or type(result.get('member_memory_format')) is not int or result['member_memory_format']!=3
                or type(result.get('weight_memory_format')) is not int or result['weight_memory_format']!=2
                or type(result.get('prefix_memory_format')) is not int or result['prefix_memory_format']!=2
                or type(batch) is not dict or batch.get('complete') is not True
                or batch.get('state_uncertain') is not False or type(batch.get('checks')) is not int
                or batch['checks']<1 or batch.get('authoring_authorized') is not False):
            raise ValueError('Original complete weight read formats/namespace closure required')
    if selected_window:
        window=result.get('readonly_receipt_window')
        if (type(window) is not dict or any(type(key) is not str for key in window)
                or set(window)!={'complete','reads','authoring_authorized'}
                or window['complete'] is not True or type(window['reads']) is not int
                or window['reads']<=0 or window['authoring_authorized'] is not False):
            raise ValueError('Original complete closed receipt window required; no selected fallback')
    return True


_WEIGHT_AUTO_REVIEW_IMPLEMENTATION=(_try_bound_weight_review,_try_bound_weight_review.__code__)
_WEIGHT_REFERENCE_IMPLEMENTATION=(NewPlaylistWeightCoordinator._guard_reference,NewPlaylistWeightCoordinator._guard_reference.__code__)
