"""Original private member journal composition; not Metadata/native admission."""
from copy import deepcopy
from contextlib import nullcontext
from batchweaponiser.fmod.fmod_bounded_source_epoch import readonly_source_boundary,readonly_reference_guard,readonly_prewrite_source_review
from batchweaponiser.fmod.fmod_new_playlist_mode_permission import NewPlaylistModePermissionGuard
from batchweaponiser.fmod.fmod_new_multisound_coordinator import NewMultiSoundHandoff
from batchweaponiser.fmod.fmod_new_playlist_member import review_new_playlist_member_step
from batchweaponiser.fmod.fmod_event_support_birth import _covered
from batchweaponiser.fmod.fmod_scalars import _json
from batchweaponiser.fmod.fmod_new_playlist_sound_metadata_io import NewPlaylistSoundMetadataTracker
from batchweaponiser.fmod.fmod_private_review_fence import _call_private_port
from batchweaponiser.fmod.fmod_lineage_obligations import defer_original_parent,original_member_vector_binding,UNHANDLED
from batchweaponiser.fmod import fmod_completed_member_records as _completed_records
from batchweaponiser.fmod import fmod_published_member_records as _published_records
from batchweaponiser.fmod.fmod_core import retain_failure_details

_SEALED_RECORDS_CLASS=_completed_records.CompletedMemberRecords
_RECORDS_API=(_completed_records.functions,_completed_records.functions.__code__)
_PUBLISHED_RECORDS_CLASS=_published_records.PublishedMemberRecords
_PUBLISHED_RECORDS_API=(_published_records.functions,_published_records.functions.__code__)


def _prepare_field_write(owner,receipt,entry,step):
    """Original write-free suffix; never encompass ACK or SDK dispatch."""
    function,code=_SOURCE_REVIEW_ENTRY
    if readonly_prewrite_source_review is not function or function.__code__ is not code:
        raise ValueError('Original member pre-write source review changed')
    with function():
        owner.report['phase']='write_'+step;owner._guard()
        owner.journal.verify(receipt,stage='playlist_sound_prepared',value=entry)
        if owner.metadata is not None:
            owner.metadata.imminent_step();owner._guard()
            owner.journal.verify(receipt,stage='playlist_sound_prepared',value=entry)


_SOURCE_REVIEW_ENTRY=readonly_prewrite_source_review,readonly_prewrite_source_review.__code__
_FIELD_PREPARATION_ENTRY=_prepare_field_write,_prepare_field_write.__code__


def _records_api():
    function,code=_RECORDS_API
    if _completed_records.functions is not function or function.__code__ is not code:
        raise ValueError('Original completed-member records implementation changed')
    return function()


def _published_records_api():
    function,code=_PUBLISHED_RECORDS_API
    if _published_records.functions is not function or function.__code__ is not code:
        raise ValueError('Original published-member records implementation changed')
    return function()


def _owner_records_json(handoff):
    if type(handoff._owner._records) is _PUBLISHED_RECORDS_CLASS or type(handoff._records) is _PUBLISHED_RECORDS_CLASS:
        return _published_records_api()[2](handoff)
    return _json(handoff._owner._records)


def _handoff_records_view(handoff):
    if type(handoff._records) is _PUBLISHED_RECORDS_CLASS:return _published_records_api()[3](handoff)
    if type(handoff._records) is not _SEALED_RECORDS_CLASS:return handoff._records
    return _records_api()[2](handoff)


def _handoff_records_json(handoff):
    if type(handoff._records) is _PUBLISHED_RECORDS_CLASS:return _published_records_api()[2](handoff)
    if type(handoff._records) is not _SEALED_RECORDS_CLASS:return _json(handoff._records)
    return _records_api()[1](handoff)


_MEMBER_RECORD_IMPLEMENTATIONS=tuple((function,function.__code__) for function in
    (_records_api,_published_records_api,_owner_records_json,_handoff_records_view,_handoff_records_json))


def _require_member_component_pins(owner,original):
    """Original local component/Metadata pins only; no ancestry/permission."""
    permission,container,port,live_guard,journal,operation_id=original
    if (owner.failed or owner.permission is not permission or owner.container is not container or owner.port is not port
            or owner.live_guard is not live_guard or owner.journal is not journal or permission.journal is not journal
            or owner.operation_id!=operation_id or _json(owner.owned)!=owner._owned
            or owner.metadata is not owner._metadata or owner.metadata is not None and (owner.metadata.failed or owner.metadata.journal is not journal or owner.metadata.guard is not owner._metadata_guard)
            or any(getattr(port,key,None)!=value for key,value in owner._methods.items())):
        raise ValueError('Original member coordinator components changed')
    if owner._prior_metadata is not None:
        previous,expected,baseline,snapshot=owner._prior_metadata
        if (owner.container._owner.metadata is not previous or previous.failed or previous.expected!=expected
                or previous._snapshot!=snapshot or owner.metadata.baseline!=baseline or owner.metadata._snapshot!=snapshot):
            raise ValueError('Original prior-member Metadata lineage changed')


# Definition-time identities, not a successful authority/result cache. Capture
# at module load, NOT from a possibly replaced helper at the next guard entry.
_MEMBER_COMPONENT_IMPLEMENTATION=(_require_member_component_pins,_require_member_component_pins.__code__)


class NewPlaylistSoundCoordinator:
    def __init__(self,permission,container,port,operation_id,*,live_guard,metadata=None):
        methods=('prepare_next','accept_journal','write_prepared','read_current')
        if (type(permission) is not NewPlaylistModePermissionGuard or type(container) not in (NewMultiSoundHandoff,NewPlaylistSoundHandoff)
                or permission.failed or container.failed or not callable(live_guard)
                or any(not callable(getattr(port,key,None)) for key in methods)):
            raise ValueError('Original consumed permission/container and fixed member port required')
        if metadata is not None and (type(metadata) is not NewPlaylistSoundMetadataTracker or metadata.failed or metadata.journal is not permission.journal):
            raise ValueError('Original member Metadata tracker/journal required')
        self.metadata=metadata;self._metadata=metadata;self._metadata_guard=None if metadata is None else metadata.guard
        self.permission=permission;self.container=container;self.port=port;self.live_guard=live_guard
        self.journal=permission.journal;self.operation_id=operation_id;self.failed=False;self.attempted=False;self.raw_errors=[]
        self._original=(permission,container,port,live_guard,self.journal,operation_id)
        self._methods={key:getattr(port,key) for key in methods};self._records=[];self.sound_id=None;self.previous=None
        self._completion=None;self._records_binding=None;self._handoff=None
        self.owned=container.owned(permission);self._owned=_json(self.owned)
        self._prior_metadata=None
        if type(container) is NewPlaylistSoundHandoff and metadata is not None:
            previous=container._owner.metadata
            keys=('saved','pending','merged','saved_directories','pending_directories','project_file_observation','project_identity')
            if type(previous) is not NewPlaylistSoundMetadataTracker or previous.failed or previous.member_sequence!=4 or metadata._snapshot!=previous._snapshot or any(metadata.baseline[key]!=previous.expected[key] for key in keys):
                raise ValueError('Original prior-member Metadata snapshot/baseline lineage required')
            self._prior_metadata=(previous,deepcopy(previous.expected),deepcopy(metadata.baseline),deepcopy(metadata._snapshot))
        self.report=dict(schema=1,ok=False,phase='prepared',steps=[],receipts=[],errors=[],
            writes_may_have_applied=False,state_uncertain=False,native_qualified=False,
            full_metadata_verified=False,release_authorized=False)
        container.require(permission,self.owned,claimant=self);self._guard()

    def _guard(self):
        fields=None;parent=None;entered=False;had_active=False
        try:
            from batchweaponiser.fmod.fmod_member_binding_snapshot import _fields
            fields=_fields(self,NewPlaylistSoundCoordinator);parent=fields.get('container')
            if fields.get('failed') is not False:
                raise ValueError('Failed original member guard cannot resume')
            had_active='_guard_active' in fields
            if fields.get('_guard_active',False) is not False:
                raise ValueError('Original member guard cannot reenter or use unknown active state')
            fields['_guard_active']=True;entered=True
            with readonly_reference_guard():
                select,code=_ACTIVE_MEMBER_AUTO_REVIEW_IMPLEMENTATION
                if _try_active_member_review is not select or select.__code__ is not code:
                    raise ValueError('Original active member review selection changed')
                reviewed=select(self)
                if reviewed is not UNHANDLED:
                    if reviewed is not True or fields.get('failed') is not False or fields.get('_guard_active') is not True:
                        raise ValueError('Original member read result or guard state changed')
                    return reviewed
                import inspect
                reference,code=_ACTIVE_MEMBER_REFERENCE_IMPLEMENTATION
                if (inspect.getattr_static(self,'_guard_reference') is not reference
                        or reference.__code__ is not code):
                    raise ValueError('Original member reference implementation changed')
                result=reference(self)
                if result is not True or fields.get('failed') is not False or fields.get('_guard_active') is not True:
                    raise ValueError('Original member reference result or guard state changed')
                return result
        except BaseException as error:
            if fields is not None:
                fields['failed']=True;errors=fields.get('raw_errors')
                if type(errors) is list and all(old is not error for old in errors):errors.append(error)
                try:
                    if type(parent) in (NewMultiSoundHandoff,NewPlaylistSoundHandoff):
                        held=_fields(parent,type(parent))
                        if held.get('_claimant') is self:
                            held['failed']=True;errors=held.get('raw_errors')
                            if type(errors) is list and all(old is not error for old in errors):errors.append(error)
                except BaseException as diagnostic:
                    error.member_guard_poison_error=diagnostic
            error.new_playlist_sound_coordinator=self
            raise
        finally:
            if entered:
                if had_active:fields['_guard_active']=False
                else:fields.pop('_guard_active',None)

    def _guard_reference(self):
        original=self._original
        permission,container,port,live_guard,journal,operation_id=original
        check,check_code=_MEMBER_COMPONENT_IMPLEMENTATION
        def pins():
            if _require_member_component_pins is not check or check.__code__ is not check_code:
                raise ValueError('Original member local component implementation changed')
            check(self,original)
        pins();permission();container.require(permission,self.owned,claimant=self)
        if live_guard() is not True:raise ValueError('Original member live authority unavailable')
        pins();permission();container.require(permission,self.owned,claimant=self);pins();return True

    def _record(self,stage,value):
        original=deepcopy(value);receipt=self.journal.append(stage,original)
        self.journal.verify(receipt,stage=stage,value=original)
        self._records.append((stage,deepcopy(receipt),original));self.report['receipts'].append(deepcopy(receipt));return receipt

    def run(self):
        if self.attempted or self.failed:raise ValueError('Original member owner cannot replay/continue')
        self.attempted=True
        try:
            matches=[op for op in self.journal.contract['creation_plan']['operations'] if op['id']==self.operation_id]
            if len(matches)!=1 or matches[0]['type']!='add_playlist_single_sound' or matches[0]['enabled'] is not True:
                raise ValueError('Exact enabled original member operation required')
            data=matches[0]['data'];scope=self.journal.contract['creation_scope']
            enabled=[op for op in self.journal.contract['creation_plan']['operations'] if op['enabled']]
            position=enabled.index(matches[0]);previous_id=self.container._owner.operation_id if type(self.container) is NewPlaylistSoundHandoff else self.owned['container_ref'][3:]
            if position<1 or enabled[position-1]['id']!=previous_id:raise ValueError('Member must immediately follow original container/member operation')
            if (data['container']!=self.owned['container_ref'] or data['audio_file'] not in scope['audio_refs']
                    or scope['deletions'] or not any(row['ref']==data['container'] and 'SingleSound' in row['types'] for row in scope['create_under'])):
                raise ValueError('Exact original member creation/audio grant required')
            for sequence,step in enumerate(('create_sound','attach_sound','set_audio','set_name')):
                self.report['phase']='prepare_'+step;self._guard();prepared=self.port.prepare_next()
                if type(prepared) is not dict or set(prepared)!={'stage','entry','writes_performed'} or prepared['stage']!='awaiting_journal' or prepared['writes_performed'] is not False:
                    raise ValueError('Original write-free member preparation required')
                entry=deepcopy(prepared['entry']);keys={'initialization_sha256','operation_id','sequence','step','container_id','sound_id','audio_id','audio_ref','name','before'}
                if type(entry) is not dict or set(entry)!=keys or type(entry['sequence']) is not int or entry['sequence']!=sequence:
                    raise ValueError('Exact member journal envelope required')
                expected=dict(initialization_sha256=self.journal.expected,operation_id=self.operation_id,step=step,
                    container_id=self.owned['container_id'],sound_id=self.sound_id,name=data['name'],audio_ref=data['audio_file'])
                if any(entry[key]!=value for key,value in expected.items()):raise ValueError('Member prepared intent differs from original plan')
                _,_,rows=_covered(entry['before'],playlist=True)
                audio=rows.get(entry['audio_id'])
                if not audio or audio['entity']!='AudioFile' or audio['isValid'] is not True:raise ValueError('Original member live audio required')
                if self.report['steps'] and entry['audio_id']!=self._audio_id:raise ValueError('Original resolved member audio changed')
                self._audio_id=entry['audio_id']
                if self.previous is not None and _json(entry['before'])!=_json(self.previous):raise ValueError('Original member prefix discontinuity')
                if sequence==0:
                    prior_member=type(self.container) is NewPlaylistSoundHandoff
                    capture=self.container._owner.previous if prior_member else next(value['observed']['observations'][-1] for stage,_,value in self.container._records if stage=='container_birth_observed')
                    _,documents,old=_covered(capture,playlist=prior_member,container=not prior_member);identity,full_docs,_=_covered(entry['before'],playlist=True)
                    old_identity=capture['identity_observations'][0]
                    if _json(identity)!=_json(old_identity) or any(full_docs.get(key)!=value for key,value in documents.items()) or any(_json(rows.get(key))!=_json(value) for key,value in old.items()) or {key for key,row in rows.items() if row['entity'] in capture['coverage']}!=set(old):
                        raise ValueError('Original container prefix differs from member baseline')
                if self.metadata is not None:
                    self.report['phase']='metadata_prepare_'+step;self._guard()
                    self._record('metadata_prepare',self.metadata.prepare_step(step,self.owned['container_id'],self.sound_id,entry['audio_id'],data['name']))
                self.report['phase']='persist_'+step;receipt=self._record('playlist_sound_prepared',entry);self._guard()
                self.journal.verify(receipt,stage='playlist_sound_prepared',value=entry)
                ack=_call_private_port('playlist_member_ack',self.port,deepcopy(receipt),deepcopy(entry))
                if type(ack) is not dict or set(ack)!={'accepted','writes_performed'} or ack['accepted'] is not True or ack['writes_performed'] is not False:raise ValueError('Original member journal ACK required')
                prepare,prepare_code=_FIELD_PREPARATION_ENTRY
                if _prepare_field_write is not prepare or prepare.__code__ is not prepare_code:
                    raise ValueError('Original member pre-write sequence changed')
                prepare(self,receipt,entry,step)
                self.report['writes_may_have_applied']=True;observed=_call_private_port('playlist_member',self.port)
                if type(observed) is not dict or set(observed)!={'entry','before','after','created_records','native_qualified'} or observed['native_qualified'] is not False or _json(observed['entry'])!=_json(entry) or _json(observed['before'])!=_json(entry['before']):
                    raise ValueError('Original complete member observation required')
                if sequence==0:
                    records=observed['created_records']
                    if type(records) is not list or len(records)!=1 or records[0].get('entity')!='SingleSound':raise ValueError('One original created sound required')
                    self.sound_id=records[0]['id']
                proof=review_new_playlist_member_step(observed['before'],observed['after'],step=step,
                    container_id=self.owned['container_id'],sound_id=self.sound_id,audio_id=entry['audio_id'],name=data['name'])
                if observed['created_records']!=proof['created_records']:raise ValueError('Original member creation records differ from independent proof')
                if self.metadata is not None:
                    self.report['phase']='metadata_observe_'+step;self._guard()
                    self._record('metadata_observed',self.metadata.observe_step(self.sound_id))
                self.previous=deepcopy(observed['after']);self.report['phase']='observe_'+step
                self._record('playlist_sound_observed',dict(receipt=receipt,observed=observed,independent=proof));self.report['steps'].append(step);self._guard()
            final=self.port.prepare_next()
            if type(final) is not dict or set(final)!={'stage','state'} or type(final['state']) is not dict or final['stage']!='completed_held' or final['state'].get('completed') is not True or final['state'].get('failed') is not False or type(final['state'].get('sequence')) is not int or final['state']['sequence']!=4:
                raise ValueError('Original complete held member final state required')
            observed=[value['observed'] for stage,_,value in self._records if stage=='playlist_sound_observed']
            if _json(final['state'].get('records'))!=_json(observed):raise ValueError('Final member records differ from original observed steps')
            self.report['phase']='final';self._guard()
            metadata_final=None
            if self.metadata is not None:
                metadata_final=self.metadata.final();self._record('metadata_final',metadata_final);self._guard()
                if _json(self.metadata.final())!=_json(metadata_final):raise ValueError('Member Metadata changed after final authority guard')
            if _json(self.port.read_current())!=_json(self.previous):raise ValueError('Original member changed at final owner guard')
            self._record('playlist_sound_held',dict(final=final,sound_id=self.sound_id,after=self.previous));self._guard()
            if _json(self.port.read_current())!=_json(self.previous):raise ValueError('Original member changed during final publication')
            if self.metadata is not None and _json(self.metadata.final())!=_json(metadata_final):raise ValueError('Member Metadata changed during final report publication')
            for stage,receipt,value in self._records:self.journal.verify(receipt,stage=stage,value=value)
            self.report.update(ok=True,phase='completed_held')
            self._completion=_json(self.report);self._records_binding=_json(self._records);return deepcopy(self.report)
        except BaseException as error:
            self.failed=True;self.raw_errors.append(error);self.report.update(ok=False,state_uncertain=self.report['writes_may_have_applied'])
            self.report['errors'].append(dict(phase=self.report['phase'],type=type(error).__name__,message=str(error),details=getattr(error,'details',None)))
            if not self.journal.failed:
                try:self._record('failure',self.report)
                except BaseException as secondary:self.raw_errors.append(secondary);self.report['errors'].append(dict(phase='failure_publication',type=type(secondary).__name__,message=str(secondary)))
            error.new_playlist_sound_coordinator=self;raise

    def original_handoff(self,*,_sealed_records=False,_published_records=False):
        if type(_sealed_records) is not bool or type(_published_records) is not bool or _sealed_records and _published_records:
            raise ValueError('Exact exclusive private completed-record selection required')
        if self._handoff is not None:raise ValueError('Original member handoff already issued')
        if _published_records:
            try:value=NewPlaylistSoundHandoff(self,_published_records=True)
            except BaseException as error:
                self.failed=True
                if not any(old is error for old in self.raw_errors):self.raw_errors.append(error)
                error.new_playlist_sound_coordinator=self;raise
        else:value=NewPlaylistSoundHandoff(self,_sealed_records=True) if _sealed_records else NewPlaylistSoundHandoff(self)
        self._handoff=value;return value


def _review_completed_member_steps(handoff):
    """One member's full receipt/proof replay; NOT ancestry or permission.

    Deliberately does not invoke owner._guard/parent.require, claim a handoff,
    perform an SDK call, or authorize writing. The original caller must keep
    BOTH surrounding authority guards and its final completion checks.
    """
    owner=handoff._owner
    indexed=(_published_records_api()[5](handoff)
             if type(handoff._records) is _PUBLISHED_RECORDS_CLASS else None)
    for stage,receipt,value in _handoff_records_view(handoff):handoff._journal.verify(receipt,stage=stage,value=value)
    positions=[(number,v['observed']) for number,(stage,_,v) in enumerate(_handoff_records_view(handoff))
               if stage=='playlist_sound_observed']
    observed=[record for _,record in positions]
    if len(observed)!=4:raise ValueError('All four original member step observations required')
    if _json(owner.previous)!=_json(observed[-1]['after']):raise ValueError('Original final member capture changed')
    for index,record in enumerate(observed):
        entry=record['entry']
        if index and _json(record['before'])!=_json(observed[index-1]['after']):raise ValueError('Original member captures discontinuous')
        proof=review_new_playlist_member_step(record['before'],record['after'],step=entry['step'],
            container_id=handoff._owned['container_id'],sound_id=owner.sound_id,audio_id=entry['audio_id'],name=entry['name'])
        if indexed is None:
            value=next(v for stage,_,v in _handoff_records_view(handoff) if stage=='playlist_sound_observed' and v['observed']==record)
        else:
            # Preserve the original first-equal lookup, including duplicates.
            number=next(number for number,original in positions if original==record)
            stage,_,value=_published_records_api()[6](handoff,*indexed,number)
            if stage!='playlist_sound_observed' or value['observed']!=record:
                raise ValueError('Original member indexed observation changed')
        if _json(value['independent'])!=_json(proof):raise ValueError('Original member proof changed')
    return observed


_MEMBER_REPLAY_IMPLEMENTATION=(_review_completed_member_steps,_review_completed_member_steps.__code__)


class NewPlaylistSoundHandoff:
    """Original member-to-mode lineage, never caller JSON/native ownership."""
    def __init__(self,owner,*,_sealed_records=False,_published_records=False):
        if type(_sealed_records) is not bool or type(_published_records) is not bool or _sealed_records and _published_records:
            raise ValueError('Exact exclusive private completed-record selection required')
        if type(owner) is not NewPlaylistSoundCoordinator or owner.failed or not owner.attempted or owner._completion is None:
            raise ValueError('Original completed member coordinator required')
        self._owner=owner;self._permission=owner.permission;self._journal=owner.journal
        if not _published_records and type(owner._records) is _PUBLISHED_RECORDS_CLASS:
            raise ValueError('Published original member cannot be reissued as legacy records')
        self._completion=owner._completion;self._records=None if _published_records else deepcopy(owner._records);self._owned=deepcopy(owner.owned)
        self._sound_id=owner.sound_id
        self._claimant=None;self._mode_metadata=None;self._baseline=None;self.failed=False;self.raw_errors=[]
        if _sealed_records:self._records=_records_api()[0](self)
        if _published_records:
            try:
                entry,code=_MEMBER_RECORD_IMPLEMENTATIONS[1]
                if _published_records_api is not entry or entry.__code__ is not code:
                    raise ValueError('Original published-member constructor entry changed')
                entry()[0](self)
            except BaseException as error:
                self.failed=True;owner.failed=True
                for errors in (self.raw_errors,owner.raw_errors):
                    if not any(old is error for old in errors):errors.append(error)
                error.new_playlist_sound_handoff=self;error.new_playlist_sound_coordinator=owner
                detail=dict(phase='private_record_publication',original_records_json=owner._records_binding,
                    original_completion_json=owner._completion,owner_stopped=True,
                    project_writes_performed_by_publication=False,writes_may_have_applied=True,
                    state_uncertain=True,authoring_authorized=False,release_authorized=False)
                error.member_record_publication_failure=detail
                try:retain_failure_details(error,member_record_publication_failure=detail)
                except BaseException as secondary:self.raw_errors.append(secondary)
                raise
        self.require(owner.permission)

    def owned(self,permission):
        self.require(permission);return deepcopy(self._owned)

    def members(self,permission):
        """Complete ordered original members, not caller/lookup adoption.

        Bound the walk before the original require calls, which validate the
        entire ancestry freshly on both sides of collecting the literal data.
        The walk itself is not authority and never skips those require calls.
        """
        from batchweaponiser.fmod.fmod_member_binding_snapshot import capture_completed_compact_member_bindings as capture_completed_member_bindings
        entry,code=_MEMBER_VECTOR_BINDING_ENTRY
        if original_member_vector_binding is not entry or entry.__code__ is not code:
            raise ValueError('Original member vector binding entry changed')
        binding=entry(self,permission)
        if binding is UNHANDLED:binding=capture_completed_member_bindings(self)
        self.require(permission);binding.assert_unchanged()
        value=[dict(operation_id=refs[1].operation_id,sound_id=refs[1].sound_id)
            for refs,_ in reversed(binding._nodes)]
        self.require(permission);binding.assert_unchanged()
        if (len({v['operation_id'] for v in value})!=len(value)
                or len({v['sound_id'] for v in value})!=len(value)):
            raise ValueError('Original member lineage duplicated')
        return value

    def require(self,permission,owned=None,*,claimant=None,metadata=None):
        context=readonly_source_boundary('handoff')
        if type(context) is nullcontext:return self._require_original(permission,owned,claimant=claimant,metadata=metadata)
        try:
            with context:
                return self._require_original(permission,owned,claimant=claimant,metadata=metadata)
        except BaseException as error:
            self.failed=True
            if not any(old is error for old in self.raw_errors):self.raw_errors.append(error)
            error.new_playlist_sound_handoff=self
            raise

    def _require_original(self,permission,owned=None,*,claimant=None,metadata=None):
        deferred=defer_original_parent(self,'member',permission,owned=owned,claimant=claimant,metadata=metadata)
        if deferred is not UNHANDLED:return deferred
        if self.failed:raise ValueError('Failed original member handoff cannot continue')
        try:
            automatic,automatic_code=_MEMBER_AUTO_REVIEW_IMPLEMENTATION
            if _try_completed_member_review is not automatic or automatic.__code__ is not automatic_code:
                raise ValueError('Original completed-member review selection changed')
            reviewed=automatic(self,permission,owned=owned,claimant=claimant,metadata=metadata)
            if reviewed is not UNHANDLED:return reviewed
            # Pin the extracted implementation before any authority callback.
            # A callback cannot replace it to turn a receipt/proof check into
            # a no-op. This is not a cache of any prior verification result.
            replay,replay_code=_MEMBER_REPLAY_IMPLEMENTATION
            def replay_binding():
                if _review_completed_member_steps is not replay or replay.__code__ is not replay_code:
                    raise ValueError('Original member local replay implementation changed')
                for current,(function,code) in zip((_records_api,_published_records_api,_owner_records_json,_handoff_records_view,_handoff_records_json),_MEMBER_RECORD_IMPLEMENTATIONS):
                    if current is not function or function.__code__ is not code:
                        raise ValueError('Original completed-member record entry changed')
            replay_binding()
            owner=self._owner
            if (permission is not self._permission or owner.permission is not permission or owner.journal is not self._journal
                    or owner.failed or owner._completion!=self._completion or _json(owner.report)!=self._completion
                    or _owner_records_json(self)!=owner._records_binding or _handoff_records_json(self)!=owner._records_binding
                    or owner.report['ok'] is not True or _json(owner.owned)!=_json(self._owned)
                    or owner.sound_id!=self._sound_id):
                raise ValueError('Original member completion/permission changed')
            owner._guard()
            replay_binding();observed=replay(self);replay_binding()
            if owned is not None and _json(owned)!=_json(self._owned):raise ValueError('Mode roles differ from original member container')
            if metadata is not None:
                from batchweaponiser.fmod.fmod_new_playlist_mode_metadata_io import NewPlaylistModeMetadataTracker
                previous=owner.metadata
                if type(previous) is not NewPlaylistSoundMetadataTracker or previous.failed or previous.member_sequence!=4 or previous.member_pending is not None or type(metadata) is not NewPlaylistModeMetadataTracker or metadata.failed or metadata.journal is not self._journal or previous.journal is not self._journal or metadata._snapshot!=previous._snapshot:
                    raise ValueError('Original member-to-mode Metadata lineage required')
                keys=('saved','pending','merged','saved_directories','pending_directories','project_file_observation','project_identity')
                if any(metadata.baseline[key]!=previous.expected[key] for key in keys):raise ValueError('Mode baseline differs from original member prefix')
                if self._mode_metadata is None:self._mode_metadata=metadata;self._baseline=deepcopy(metadata.baseline)
                if self._mode_metadata is not metadata or metadata.baseline!=self._baseline:raise ValueError('Original mode Metadata identity changed')
            if claimant is not None:
                if self._claimant is not None and self._claimant is not claimant:raise ValueError('Original member handoff already claimed')
                self._claimant=claimant
            owner._guard()
            replay_binding()
            if (_json(owner.report)!=self._completion or _owner_records_json(self)!=_handoff_records_json(self)
                    or _json(owner.previous)!=_json(observed[-1]['after']) or owner.sound_id!=self._sound_id):
                raise ValueError('Original member completion changed after authority')
            return True
        except BaseException as error:
            self.failed=True
            if all(error is not old for old in self.raw_errors):self.raw_errors.append(error)
            try:
                # Rejection may precede record initialization. Optional failure
                # evidence must never replace the original control exception.
                fields=object.__getattribute__(self,'__dict__')
                stored=fields.get('_records') if type(fields) is dict else None
                if type(stored) in (_SEALED_RECORDS_CLASS,_PUBLISHED_RECORDS_CLASS):
                    evidence=(_published_records_api()[4](stored) if type(stored) is _PUBLISHED_RECORDS_CLASS
                        else _records_api()[4](stored))
                    prior=getattr(error,'details',None)
                    previous=prior.get('completed_member_record_chain') if type(prior) is dict else None
                    chain=list(previous) if type(previous) is list else []
                    if previous is not None and type(previous) is not list:
                        retain_failure_details(error,prior_completed_member_record_chain=previous)
                    chain.append(evidence)
                    retain_failure_details(error,completed_member_records=evidence,completed_member_record_chain=chain)
            except BaseException as secondary:
                if all(secondary is not old for old in self.raw_errors):self.raw_errors.append(secondary)
                try:
                    retain_failure_details(error,completed_member_records_evidence_error=dict(
                        type=type(secondary).__name__,message=str(secondary),complete=False,authoring_authorized=False))
                except BaseException as diagnostic:
                    if all(diagnostic is not old for old in self.raw_errors):self.raw_errors.append(diagnostic)
                    error.completed_member_records_reporting_error=diagnostic
            error.new_playlist_sound_handoff=self;raise


def _try_completed_member_review(handoff,permission,*,owned,claimant,metadata):
    """Use the private read round only for already-issued/bound components.

    An ineligible legacy context still performs ALL original recursive checks.
    Once selected, ANY failure propagates; never retry/fall back after failure.
    No new claim, Metadata binding, caller flag, SDK call or write admission.
    """
    from batchweaponiser.fmod.fmod_lineage_obligations import ACTIVE
    if ACTIVE.get() is not None:return UNHANDLED  # The original LOCAL body, not another round.
    if type(handoff) is not NewPlaylistSoundHandoff or type(permission) is not NewPlaylistModePermissionGuard:
        return UNHANDLED
    fields=object.__getattribute__(handoff,'__dict__')
    if type(fields) is not dict:raise ValueError('Original literal member storage required')
    owner=fields.get('_owner')
    if type(owner) is not NewPlaylistSoundCoordinator:return UNHANDLED
    current=object.__getattribute__(owner,'__dict__')
    if type(current) is not dict:raise ValueError('Original literal member owner storage required')
    if (current.get('_handoff') is not handoff or fields.get('failed') is not False
            or current.get('failed') is not False or fields.get('_permission') is not permission
            or current.get('permission') is not permission or current.get('journal') is not fields.get('_journal')):
        return UNHANDLED
    if claimant is not None and fields.get('_claimant') is not claimant:return UNHANDLED
    if metadata is not None and fields.get('_mode_metadata') is not metadata:return UNHANDLED
    from batchweaponiser.fmod.fmod_receipt_checkpoint import _active
    if _active.get() is not None:return UNHANDLED  # Its original owner must close that pool.
    from batchweaponiser.fmod.fmod_private_review_fence import private_review_is_idle
    idle=private_review_is_idle()
    if type(idle) is not bool:raise ValueError('Original private review availability must be known')
    if not idle:return UNHANDLED  # Preserve the original in-flight guard boundary.
    from batchweaponiser.fmod.fmod_original_lineage_round import review_original_lineage
    evidence={}
    result=review_original_lineage(handoff,permission,evidence=evidence,owned=owned,claimant=claimant,metadata=metadata)
    if (result is not evidence or result.get('complete') is not True
            or type(result.get('receipt_resources')) is not dict or result['receipt_resources'].get('closure_complete') is not True
            or any(result.get(key) is not False for key in ('authoring_authorized','native_qualified',
                'public_execution_qualified','release_authorized','new_claims_acquired'))):
        raise ValueError('Original completed read review/closed resources required; never authoring permission')
    return True  # Original handoff-validity contract ONLY, not permission to write.


_MEMBER_AUTO_REVIEW_IMPLEMENTATION=(_try_completed_member_review,_try_completed_member_review.__code__)


def _try_active_member_review(owner):
    """Exact bound default guard selection, never a new claim/write admission.

    Only an active owner and its already-issued, already-claimed canonical
    parent qualify. Existing receipt/review/lineage scopes retain their own
    original owner; no borrowing, rebinding or fallback after selection.
    """
    from batchweaponiser.fmod.fmod_lineage_obligations import ACTIVE
    if ACTIVE.get() is not None:return UNHANDLED
    if type(owner) is not NewPlaylistSoundCoordinator:return UNHANDLED
    from batchweaponiser.fmod.fmod_member_binding_snapshot import _fields
    fields=_fields(owner,NewPlaylistSoundCoordinator)
    permission=fields.get('permission');parent=fields.get('container')
    if (fields.get('failed') is not False or fields.get('_handoff') is not None
            or type(fields.get('_records')) is not list
            or type(permission) is not NewPlaylistModePermissionGuard
            or type(parent) not in (NewMultiSoundHandoff,NewPlaylistSoundHandoff)):
        return UNHANDLED
    permission_fields=_fields(permission,NewPlaylistModePermissionGuard)
    journal=permission_fields.get('journal')
    if permission_fields.get('failed') is not False or fields.get('journal') is not journal:
        return UNHANDLED
    held=_fields(parent,type(parent))
    if (held.get('failed') is not False or held.get('_claimant') is not owner
            or held.get('_permission') is not permission or held.get('_journal') is not journal):
        return UNHANDLED
    from batchweaponiser.fmod.fmod_new_playlist_mode_journal import NewPlaylistModeJournal
    if (type(journal) is not NewPlaylistModeJournal
            or '_canonical_store' not in _fields(journal,NewPlaylistModeJournal)):
        return UNHANDLED  # Legacy contexts retain the complete original route.
    from batchweaponiser.fmod.fmod_receipt_checkpoint import _active
    if _active.get() is not None:return UNHANDLED
    from batchweaponiser.fmod.fmod_private_review_fence import private_review_is_idle
    idle=private_review_is_idle()
    if type(idle) is not bool:raise ValueError('Original active member review availability must be known')
    if not idle:return UNHANDLED
    from batchweaponiser.fmod import fmod_original_lineage_round as lineage
    entry=lineage._ACTIVE_MEMBER_REVIEW_ENTRY
    if type(entry) is not tuple or len(entry)!=2:
        raise ValueError('Original active member read entry required')
    function,code=entry
    import types
    if (type(function) is not types.FunctionType or type(code) is not types.CodeType
            or lineage.review_original_active_member is not function or function.__code__ is not code):
        raise ValueError('Original active member read entry changed')
    evidence={};result=function(owner,evidence=evidence)
    if (result is not evidence or result.get('complete') is not True
            or type(result.get('receipt_resources')) is not dict
            or result['receipt_resources'].get('closure_complete') is not True
            or any(result.get(key) is not False for key in ('authoring_authorized','native_qualified',
                'public_execution_qualified','release_authorized','new_claims_acquired'))):
        raise ValueError('Original active member read review/closed resources required; never authoring permission')
    return True


_ACTIVE_MEMBER_AUTO_REVIEW_IMPLEMENTATION=(_try_active_member_review,_try_active_member_review.__code__)
_ACTIVE_MEMBER_REFERENCE_IMPLEMENTATION=(NewPlaylistSoundCoordinator._guard_reference,
                                        NewPlaylistSoundCoordinator._guard_reference.__code__)
_MEMBER_VECTOR_BINDING_ENTRY=(original_member_vector_binding,original_member_vector_binding.__code__)
