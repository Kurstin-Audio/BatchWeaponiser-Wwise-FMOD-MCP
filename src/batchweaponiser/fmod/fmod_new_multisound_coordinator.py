"""Private durable original Track to container owner, not public/native admission."""
from copy import deepcopy
from contextlib import nullcontext,contextmanager
from batchweaponiser.fmod.fmod_bounded_source_epoch import readonly_source_boundary,readonly_reference_guard
from batchweaponiser.fmod.fmod_new_track_coordinator import NewTrackCoordinator
from batchweaponiser.fmod.fmod_new_playlist_mode_permission import NewPlaylistModePermissionGuard
from batchweaponiser.fmod.fmod_new_multisound_birth import review_new_multisound_birth
from batchweaponiser.fmod.fmod_event_support_birth import _covered, COVERAGE
from batchweaponiser.fmod.fmod_scalars import _json
from batchweaponiser.fmod.fmod_new_multisound_metadata_io import NewMultiSoundMetadataTracker
from batchweaponiser.fmod.fmod_private_review_fence import _call_private_port
from batchweaponiser.fmod.fmod_lineage_obligations import defer_original_parent,UNHANDLED
from batchweaponiser.fmod import fmod_handoff_receipts as handoff_resources

_HANDOFF_RESOURCE_ENTRY = (handoff_resources.handoff_receipts, handoff_resources.handoff_receipts.__code__)


class NewMultiSoundCoordinator:
    def __init__(self,permission,track,port,*,live_guard,metadata=None):
        methods=('prepare','accept_intent','create_once')
        if (type(permission) is not NewPlaylistModePermissionGuard or type(track) is not NewTrackCoordinator
                or permission.failed or track.failed or track.permission is not permission or not callable(live_guard)
                or any(not callable(getattr(port,key,None)) for key in methods)):
            raise ValueError('Original permission/completed Track and fixed container port required')
        if metadata is not None and (type(metadata) is not NewMultiSoundMetadataTracker or metadata.failed or metadata.journal is not permission.journal):
            raise ValueError('Original container Metadata tracker/journal required')
        self.permission=permission;self.track=track;self.port=port;self.live_guard=live_guard
        self.metadata=metadata;self._metadata_original=metadata
        self._metadata_guard=None if metadata is None else metadata.guard
        self.journal=permission.journal;self._original=(permission,track,port,live_guard,self.journal)
        self._methods={key:getattr(port,key) for key in methods};self.failed=False;self.attempted=False;self.raw_errors=[]
        self._records=[];self.roles=track.require_for_container(permission,self);self._roles=_json(self.roles)
        self._completion=None;self._records_binding=None;self._handoff=None
        self.report=dict(schema=1,phase='prepared',ok=False,exchanges=[],receipts=[],errors=[],writes_may_have_applied=False,
            state_uncertain=False,native_qualified=False,full_metadata_verified=False,release_authorized=False)

    def _guard(self):
        with readonly_reference_guard():return self._guard_reference()

    def _guard_reference(self):
        permission,track,port,live_guard,journal=self._original
        def unchanged():
            if (self.failed or self.permission is not permission or self.track is not track or self.port is not port
                    or self.live_guard is not live_guard or self.journal is not journal or permission.journal is not journal
                    or self.metadata is not self._metadata_original
                    or (self.metadata is not None and (self.metadata.failed or self.metadata.journal is not journal or self.metadata.guard is not self._metadata_guard))
                    or _json(self.roles)!=self._roles or any(getattr(port,key,None)!=value for key,value in self._methods.items())):
                raise ValueError('Original container component/role identity changed or failed')
        unchanged();permission()
        if _json(track.require_for_container(permission,self))!=self._roles:raise ValueError('Original Track handoff changed')
        if live_guard() is not True:raise ValueError('Original container live guard unavailable')
        unchanged();permission()
        if _json(track.require_for_container(permission,self))!=self._roles:raise ValueError('Original Track handoff changed after guard')
        unchanged()

    def _record(self,stage,value):
        original=deepcopy(value);receipt=self.journal.append(stage,original)
        self.journal.verify(receipt,stage=stage,value=original)
        self.report['receipts'].append(deepcopy(receipt))
        self._records.append((stage,deepcopy(receipt),original));return receipt

    def run(self):
        if self.attempted or self.failed:raise ValueError('Container owner cannot replay/continue')
        self.attempted=True
        try:
            contract=self.journal.contract
            matches=[row for row in contract['creation_plan']['operations'] if 'op:'+row['id']==contract['container_ref']]
            if len(matches)!=1:raise ValueError('Exact original container operation required')
            op=matches[0];data=op['data']
            if (op['type']!='add_timeline_multi_instrument' or op['enabled'] is not True
                    or data['event']!=contract['event_ref'] or data['track']!=contract['target_roles']['track']):
                raise ValueError('Exact planned new container roles required')
            if self.metadata is not None:
                self.report['phase']='metadata_prepare';self._guard()
                self._record('metadata_prepare',self.metadata.prepare_birth())
            self.report['phase']='prepare';self._guard()
            prepared=self.port.prepare();self.report['exchanges'].append(dict(stage='prepare',value=deepcopy(prepared)))
            if type(prepared) is not dict or set(prepared)!={'intent','writes_performed'} or prepared['writes_performed'] is not False:
                raise ValueError('Original write-free container preparation required')
            intent=deepcopy(prepared['intent'])
            expected=dict(initialization_sha256=self.journal.expected,operation_id=op['id'],
                event_id=self.roles['event_id'],track_id=self.roles['track_id'],timeline_id=self.roles['timeline_id'],
                start_seconds=data['start_seconds'],length_seconds=data['length_seconds'])
            if (type(intent) is not dict or set(intent)!=set(expected)|{'before'}
                    or _json({key:intent[key] for key in expected})!=_json(expected)):
                raise ValueError('Original container plan/placement intent differs')
            identity,docs,rows=_covered(intent['before'],container=True)
            previous,old_docs,old_rows=_covered(self.roles['capture'])
            filtered={key:value for key,value in rows.items() if value['entity'] in COVERAGE}
            if (_json(identity)!=_json(previous) or _json(filtered)!=_json(old_rows)
                    or any(docs.get(key)!=value for key,value in old_docs.items())):
                raise ValueError('Original completed Track prefix differs from container intent')
            self.report['phase']='persist_intent';self._guard();receipt=self._record('container_birth_intent',intent)
            self.report['phase']='accept_intent';self._guard();self.journal.verify(receipt,stage='container_birth_intent',value=intent)
            ack=_call_private_port('container_birth_ack',self.port,deepcopy(receipt),deepcopy(intent));self.report['exchanges'].append(dict(stage='accept',value=deepcopy(ack)))
            if type(ack) is not dict or set(ack)!={'accepted','writes_performed'} or ack['accepted'] is not True or ack['writes_performed'] is not False:
                raise ValueError('Original write-free container ACK required')
            self.report['phase']='create_once';self._guard();self.journal.verify(receipt,stage='container_birth_intent',value=intent)
            if self.metadata is not None:
                self.metadata.imminent_birth();self._guard()
                self.journal.verify(receipt,stage='container_birth_intent',value=intent)
            self.report['writes_may_have_applied']=True
            observed=_call_private_port('container_birth',self.port);self.report['exchanges'].append(dict(stage='create',value=deepcopy(observed)))
            if (type(observed) is not dict or observed.get('completed') is not True or observed.get('failed') is not False
                    or observed.get('attempted') is not True or observed.get('native_qualified') is not False
                    or observed.get('release_authorized') is not False or type(observed.get('observations')) is not list
                    or len(observed['observations'])!=4 or type(observed.get('created_records')) is not list or len(observed['created_records'])!=1):
                raise ValueError('Original complete held container result required')
            captures=observed['observations']
            if _json(captures[0])!=_json(intent['before']) or _json(captures[1])!=_json(intent['before']) or _json(captures[2])!=_json(captures[3]):
                raise ValueError('Original container captures differ from prepared/imminent/final evidence')
            independent=review_new_multisound_birth(captures[0],captures[-1],self.roles['event_id'],self.roles['track_id'],
                self.roles['timeline_id'],observed['created_records'][0]['id'],data['start_seconds'],data['length_seconds'])
            if observed['created_records']!=independent['created_records']:raise ValueError('Original container records differ from independent proof')
            if self.metadata is not None:
                self.report['phase']='metadata_observed';self._guard()
                self._record('metadata_observed',self.metadata.observe_birth(self.roles['event_id'],self.roles['track_id'],self.roles['timeline_id'],
                    independent['created_records'],data['start_seconds'],data['length_seconds'],independent['original_modes']))
            self.report['phase']='persist_observed';self._guard()
            record=dict(intent_receipt=deepcopy(receipt),observed=deepcopy(observed),independent=independent)
            self._record('container_birth_observed',record);self._guard()
            if self.metadata is not None:
                self.report['phase']='metadata_final';self._guard()
                metadata_record=self.metadata.final();self._record('metadata_final',metadata_record)
                self._guard()
                if _json(self.metadata.final())!=_json(metadata_record):
                    raise ValueError('Original container Metadata changed after final authority guard')
            for stage,saved_receipt,saved_value in self._records:self.journal.verify(saved_receipt,stage=stage,value=saved_value)
            self.report.update(ok=True,phase='completed_held')
            self._completion=_json(self.report);self._records_binding=_json(self._records)
            return deepcopy(self.report)
        except BaseException as error:
            self.failed=True;self.raw_errors.append(error);self.report.update(ok=False,state_uncertain=self.report['writes_may_have_applied'])
            self.report['errors'].append(dict(phase=self.report['phase'],type=type(error).__name__,message=str(error),details=getattr(error,'details',None)))
            if not self.journal.failed:
                try:self._record('failure',self.report)
                except BaseException as secondary:
                    self.raw_errors.append(secondary);self.report['errors'].append(dict(phase='failure_publication',type=type(secondary).__name__,message=str(secondary)))
            error.new_multisound_coordinator=self;raise

    def original_handoff(self):
        if self._handoff is not None:raise ValueError('Original container handoff already issued')
        value=NewMultiSoundHandoff(self);self._handoff=value;return value


@contextmanager
def _container_handoff_receipts(handoff):
    """Keep the original exact-container entry; shared resources only."""
    if type(handoff) is not NewMultiSoundHandoff:
        raise ValueError('Exact original container handoff required')
    function, code = _HANDOFF_RESOURCE_ENTRY
    if handoff_resources.handoff_receipts is not function or function.__code__ is not code:
        raise ValueError('Original structural handoff resource entry changed')
    with function(handoff) as pool:
        yield pool


class NewMultiSoundHandoff:
    """Original creation lineage/baseline continuity, not whole native authority."""
    def __init__(self,owner):
        if (type(owner) is not NewMultiSoundCoordinator or owner.failed or not owner.attempted
                or owner._completion is None or _json(owner.report)!=owner._completion
                or owner.report['ok'] is not True or _json(owner._records)!=owner._records_binding):
            raise ValueError('Original completed held container owner required')
        self._owner=owner;self._permission=owner.permission;self._journal=owner.journal
        self._completion=owner._completion;self._records=deepcopy(owner._records)
        self._roles=deepcopy(owner.roles);self._claimant=None;self._mode_metadata=None;self._baseline=None
        self.failed=False;self.raw_errors=[]
        self.require(self._permission)

    def owned(self,permission):
        self.require(permission)
        record=next(value for stage,_,value in self._records if stage=='container_birth_observed')
        return dict(event_ref=self._journal.contract['event_ref'],track_ref=self._journal.contract['target_roles']['track'],
            container_ref=self._journal.contract['container_ref'],event_id=self._roles['event_id'],track_id=self._roles['track_id'],
            timeline_id=self._roles['timeline_id'],container_id=record['independent']['created_records'][0]['id'],
            entity='MultiSound',causal_original=True)

    def require(self,permission,owned=None,*,claimant=None,metadata=None):
        context=readonly_source_boundary('handoff')
        if type(context) is nullcontext:return self._require_original(permission,owned,claimant=claimant,metadata=metadata)
        try:
            with context,_container_handoff_receipts(self):
                return self._require_original(permission,owned,claimant=claimant,metadata=metadata)
        except BaseException as error:
            self.failed=True
            if not any(old is error for old in self.raw_errors):self.raw_errors.append(error)
            error.new_multisound_handoff=self
            raise

    def _require_original(self,permission,owned=None,*,claimant=None,metadata=None):
        deferred=defer_original_parent(self,'container',permission,owned=owned,claimant=claimant,metadata=metadata)
        if deferred is not UNHANDLED:return deferred
        if self.failed:raise ValueError('Failed original container handoff cannot continue')
        try:
            owner=self._owner
            if (permission is not self._permission or owner.permission is not permission or owner.journal is not self._journal
                    or permission.journal is not self._journal or owner.failed or owner._completion!=self._completion
                    or _json(owner.report)!=self._completion or _json(owner._records)!=_json(self._records)
                    or _json(owner.roles)!=_json(self._roles)):
                raise ValueError('Original completed container/permission/record binding changed')
            owner._guard()
            for stage,receipt,value in self._records:self._journal.verify(receipt,stage=stage,value=value)
            records=[value for stage,_,value in self._records if stage=='container_birth_observed']
            if len(records)!=1:raise ValueError('Unique original container observation required')
            record=records[0];captures=record['observed']['observations'];data=next(row['data'] for row in
                self._journal.contract['creation_plan']['operations'] if 'op:'+row['id']==self._journal.contract['container_ref'])
            sound=record['independent']['created_records'][0]['id']
            review=review_new_multisound_birth(captures[0],captures[-1],self._roles['event_id'],self._roles['track_id'],
                self._roles['timeline_id'],sound,data['start_seconds'],data['length_seconds'])
            if _json(review)!=_json(record['independent']):raise ValueError('Original independent container proof changed')
            expected=dict(event_ref=self._journal.contract['event_ref'],track_ref=self._journal.contract['target_roles']['track'],
                container_ref=self._journal.contract['container_ref'],event_id=self._roles['event_id'],track_id=self._roles['track_id'],
                timeline_id=self._roles['timeline_id'],container_id=sound,entity='MultiSound',causal_original=True)
            if owned is not None and _json(owned)!=_json(expected):raise ValueError('Mode roles differ from original created container')
            if metadata is not None:
                from batchweaponiser.fmod.fmod_new_playlist_mode_metadata_io import NewPlaylistModeMetadataTracker
                previous=owner.metadata
                if (type(metadata) is not NewPlaylistModeMetadataTracker or metadata.failed or metadata.journal is not self._journal
                        or type(previous) is not NewMultiSoundMetadataTracker or previous.failed or not previous.observed
                        or previous.journal is not self._journal or metadata._snapshot!=previous._snapshot):
                    raise ValueError('Original container to mode Metadata lineage required')
                keys=('saved','pending','merged','saved_directories','pending_directories','project_file_observation','project_identity')
                if any(metadata.baseline[key]!=previous.expected[key] for key in keys):
                    raise ValueError('Mode Metadata baseline differs from original container completion')
                if self._mode_metadata is None:
                    self._mode_metadata=metadata;self._baseline=deepcopy(metadata.baseline)
                if metadata is not self._mode_metadata or metadata.baseline!=self._baseline:
                    raise ValueError('Original mode Metadata baseline identity changed')
            if claimant is not None:
                if self._claimant is not None and self._claimant is not claimant:
                    raise ValueError('Original container handoff already belongs to another mode owner')
                self._claimant=claimant
            if _json(owner.report)!=self._completion or _json(owner._records)!=_json(self._records):
                raise ValueError('Original container completion changed at final handoff')
            return True
        except BaseException as error:
            self.failed=True;self.raw_errors.append(error);error.new_multisound_handoff=self;raise
