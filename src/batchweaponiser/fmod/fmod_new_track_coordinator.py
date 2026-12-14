"""Private original placed-root Track journal owner; native admission separate."""
from copy import deepcopy
from contextlib import nullcontext
from batchweaponiser.fmod.fmod_bounded_source_epoch import readonly_source_boundary,readonly_reference_guard
from batchweaponiser.fmod.fmod_event_placement_coordinator import EventPlacementCoordinator
from batchweaponiser.fmod.fmod_new_playlist_mode_permission import NewPlaylistModePermissionGuard
from batchweaponiser.fmod.fmod_event_support_birth import _covered,review_event_track_birth
from batchweaponiser.fmod.fmod_scalars import _json
from batchweaponiser.fmod.fmod_new_track_metadata_io import NewTrackMetadataTracker
from batchweaponiser.fmod.fmod_private_review_fence import _call_private_port
from batchweaponiser.fmod.fmod_lineage_obligations import defer_original_parent,UNHANDLED
from batchweaponiser.fmod import fmod_handoff_receipts as handoff_resources

_HANDOFF_RESOURCE_ENTRY = (handoff_resources.handoff_receipts, handoff_resources.handoff_receipts.__code__)


class NewTrackCoordinator:
    def __init__(self,permission,placement,port,*,live_guard,metadata=None):
        methods=('prepare','accept_intent','create_once')
        if (type(permission) is not NewPlaylistModePermissionGuard or type(placement) is not EventPlacementCoordinator
                or permission.failed or placement.failed or placement.permission is not permission or not callable(live_guard)
                or any(not callable(getattr(port,key,None)) for key in methods)):
            raise ValueError('Original permission/completed placement and fixed Track port required')
        if metadata is not None and (type(metadata) is not NewTrackMetadataTracker or metadata.journal is not permission.journal or metadata.failed):
            raise ValueError('Original Track Metadata tracker/journal required')
        self.permission=permission;self.placement=placement;self.port=port;self.live_guard=live_guard
        self.metadata=metadata;self._metadata_original=metadata
        self._metadata_guard=None if metadata is None else metadata.guard
        self.journal=permission.journal;self._original=(permission,placement,port,live_guard,self.journal)
        self._methods={key:getattr(port,key) for key in methods};self.failed=False;self.attempted=False;self.raw_errors=[]
        self._records=[]
        self._completion=None;self._records_binding=None;self._container_claimant=None
        self.root=placement.require_for_track(permission,self)
        self.report=dict(schema=1,phase='prepared',ok=False,exchanges=[],receipts=[],errors=[],writes_may_have_applied=False,
            state_uncertain=False,native_qualified=False,full_metadata_verified=False,release_authorized=False)

    def _guard(self):
        with readonly_reference_guard():return self._guard_reference()

    def _guard_reference(self):
        permission,placement,port,live_guard,journal=self._original
        def unchanged():
            if (self.failed or self.permission is not permission or self.placement is not placement or self.port is not port
                    or self.live_guard is not live_guard or self.journal is not journal or permission.journal is not journal
                    or self.metadata is not self._metadata_original
                    or (self.metadata is not None and (self.metadata.failed or self.metadata.journal is not journal or self.metadata.guard is not self._metadata_guard))
                    or any(getattr(port,key,None)!=value for key,value in self._methods.items())):
                raise ValueError('Original Track component identity changed or failed')
        unchanged()
        permission()
        if placement.require_for_track(permission,self)!=self.root:raise ValueError('Original placed Event changed')
        if live_guard() is not True:raise ValueError('Original Track live guard unavailable')
        unchanged()
        permission()
        if placement.require_for_track(permission,self)!=self.root:raise ValueError('Original placed Event changed after guard')
        unchanged()

    def _record(self,stage,value):
        original=deepcopy(value);receipt=self.journal.append(stage,original)
        self.journal.verify(receipt,stage=stage,value=original)
        self.report['receipts'].append(deepcopy(receipt))
        self._records.append((stage,deepcopy(receipt),original));return receipt

    def run(self):
        if self.attempted or self.failed:raise ValueError('Track owner cannot replay/continue')
        self.attempted=True
        try:
            contract=self.journal.contract
            op=next(row for row in contract['creation_plan']['operations'] if 'op:'+row['id']==contract['target_roles']['track'])
            if self.metadata is not None:
                self.report['phase']='metadata_prepare';self._guard()
                self._record('metadata_prepare',self.metadata.prepare_birth())
            self.report['phase']='prepare';self._guard()
            prepared=self.port.prepare();self.report['exchanges'].append(dict(stage='prepare',value=deepcopy(prepared)))
            if type(prepared) is not dict or set(prepared)!={'intent','writes_performed'} or prepared['writes_performed'] is not False:
                raise ValueError('Original write-free Track preparation required')
            intent=deepcopy(prepared['intent'])
            if (type(intent) is not dict or set(intent)!={'initialization_sha256','operation_id','event_id','name','before'}
                    or intent['initialization_sha256']!=self.journal.expected or intent['operation_id']!=op['id']
                    or intent['event_id']!=self.root or intent['name']!=op['data']['name'] or intent['before']['schema']!=2):
                raise ValueError('Original placed Event/Track plan intent differs')
            identity,_,rows=_covered(intent['before']);source=contract['source_evidence']['project_identity']
            if (identity['project']!=source['project_path'] or identity['workspace'].lower()!=source['workspace_id']
                    or identity['version'][:3]!=[int(v) for v in source['studio_version'].split('.')]
                    or rows.get(self.root,{}).get('entity')!='Event'):
                raise ValueError('Original Track source/runtime identity differs')
            self.report['phase']='persist_intent';self._guard();receipt=self._record('track_birth_intent',intent)
            self.report['phase']='accept_intent';self._guard();self.journal.verify(receipt,stage='track_birth_intent',value=intent)
            ack=_call_private_port('track_birth_ack',self.port,deepcopy(receipt),deepcopy(intent));self.report['exchanges'].append(dict(stage='accept',value=deepcopy(ack)))
            if type(ack) is not dict or set(ack)!={'accepted','writes_performed'} or ack['accepted'] is not True or ack['writes_performed'] is not False:
                raise ValueError('Original write-free Track ACK required')
            self.report['phase']='create_once';self._guard();self.journal.verify(receipt,stage='track_birth_intent',value=intent)
            if self.metadata is not None:
                self.metadata.imminent_birth();self._guard()
                self.journal.verify(receipt,stage='track_birth_intent',value=intent)
            self.report['writes_may_have_applied']=True
            observed=_call_private_port('track_birth',self.port);self.report['exchanges'].append(dict(stage='create',value=deepcopy(observed)))
            if (type(observed) is not dict or observed.get('completed') is not True or observed.get('failed') is not False
                    or observed.get('attempted') is not True or observed.get('native_qualified') is not False
                    or observed.get('release_authorized') is not False or type(observed.get('observations')) is not list
                    or len(observed['observations'])!=4 or type(observed.get('created_records')) is not list or len(observed['created_records'])!=2):
                raise ValueError('Original complete held Track result required')
            captures=observed['observations']
            if _json(captures[0])!=_json(intent['before']) or _json(captures[1])!=_json(intent['before']) or _json(captures[2])!=_json(captures[3]):
                raise ValueError('Original Track captures differ from prepared/imminent/final evidence')
            records=observed['created_records']
            independent=review_event_track_birth(captures[0],captures[-1],self.root,records[0]['id'],records[1]['id'],intent['name'])
            if records!=independent['created_records']:raise ValueError('Original Track records differ from independent proof')
            if self.metadata is not None:
                self.report['phase']='metadata_observed';self._guard()
                self._record('metadata_observed',self.metadata.observe_birth(self.root,records,intent['name']))
            self.report['phase']='persist_observed';self._guard()
            record=dict(intent_receipt=deepcopy(receipt),observed=deepcopy(observed),independent=independent)
            final=self._record('track_birth_observed',record);self._guard()
            if self.metadata is not None:
                self.report['phase']='metadata_final'
                self._guard()
                metadata_record=self.metadata.final();metadata_receipt=self._record('metadata_final',metadata_record)
                self._guard();self.journal.verify(metadata_receipt,stage='metadata_final',value=metadata_record)
                if _json(self.metadata.final())!=_json(metadata_record):
                    raise ValueError('Original Track Metadata changed after final authority guard')
            self.journal.verify(receipt,stage='track_birth_intent',value=intent);self.journal.verify(final,stage='track_birth_observed',value=record)
            for stage,saved_receipt,saved_value in self._records:
                self.journal.verify(saved_receipt,stage=stage,value=saved_value)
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
            error.new_track_coordinator=self;raise

    def require_for_container(self,permission,claimant):
        context=readonly_source_boundary('handoff')
        if type(context) is nullcontext:return self._require_for_container_original(permission,claimant)
        try:
            with context:
                function, code = _HANDOFF_RESOURCE_ENTRY
                if handoff_resources.handoff_receipts is not function or function.__code__ is not code:
                    raise ValueError('Original structural handoff resource entry changed')
                with function(self):
                    return self._require_for_container_original(permission,claimant)
        except BaseException as error:
            self.failed=True
            if not any(old is error for old in self.raw_errors):self.raw_errors.append(error)
            error.new_track_coordinator=self
            raise

    def _require_for_container_original(self,permission,claimant):
        """Original live completion and receipts; not whole/native authority."""
        deferred=defer_original_parent(self,'track',permission,claimant=claimant)
        if deferred is not UNHANDLED:return deferred
        if (self.failed or permission is not self.permission or claimant is None or not self.attempted
                or self._completion is None or _json(self.report)!=self._completion
                or _json(self._records)!=self._records_binding or self.report['ok'] is not True
                or (self._container_claimant is not None and self._container_claimant is not claimant)):
            raise ValueError('Original completed Track and sole container claimant required')
        try:
            self._guard()
            for stage,receipt,value in self._records:self.journal.verify(receipt,stage=stage,value=value)
            if _json(self.report)!=self._completion or _json(self._records)!=self._records_binding:
                raise ValueError('Original Track completion changed at container handoff')
            records=[value for stage,_,value in self._records if stage=='track_birth_observed']
            if len(records)!=1:raise ValueError('Original unique Track observation required')
            original=records[0];capture=original['observed']['observations'][-1]
            _,_,rows=_covered(capture)
            track=next(row['id'] for row in original['independent']['created_records'] if row['entity']=='GroupTrack')
            timeline=rows[self.root]['relationships']['timeline']['direct']['id']
            self._container_claimant=claimant
            return dict(event_id=self.root,track_id=track,timeline_id=timeline,capture=deepcopy(capture))
        except BaseException:
            self.failed=True;raise
