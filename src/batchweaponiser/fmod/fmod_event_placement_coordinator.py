"""Private placement journal owner; native/Metadata/resource admission separate."""
from copy import deepcopy
from batchweaponiser.fmod.fmod_bounded_source_epoch import readonly_reference_guard
from contextlib import nullcontext
from batchweaponiser.fmod.fmod_bounded_source_epoch import readonly_source_boundary
from batchweaponiser.fmod.fmod_event_birth_coordinator import EventBirthHandoff
from batchweaponiser.fmod.fmod_new_playlist_mode_permission import NewPlaylistModePermissionGuard
from batchweaponiser.fmod.fmod_scalars import _json
from batchweaponiser.fmod.fmod_audio_consumers import _guid
from batchweaponiser.fmod.fmod_private_review_fence import _call_private_port
from batchweaponiser.fmod.fmod_lineage_obligations import defer_original_parent,UNHANDLED
from batchweaponiser.fmod import fmod_handoff_receipts as handoff_resources

_HANDOFF_RESOURCE_ENTRY = (handoff_resources.handoff_receipts, handoff_resources.handoff_receipts.__code__)


class EventPlacementCoordinator:
    def __init__(self,permission,birth,port,*,live_guard,metadata=None):
        methods=('prepare_next','accept_journal','write_prepared')
        if (type(permission) is not NewPlaylistModePermissionGuard or permission.failed
                or type(birth) is not EventBirthHandoff or birth.failed or not callable(live_guard)
                or any(not callable(getattr(port,key,None)) for key in methods)):
            raise ValueError('Original permission/birth and fixed placement port required')
        self.permission=permission;self.birth=birth;self.port=port;self.live_guard=live_guard
        self.journal=permission.journal;self._original=(permission,birth,port,live_guard,self.journal)
        if metadata is not None:
            from batchweaponiser.fmod.fmod_event_placement_metadata_io import EventPlacementMetadataTracker
            if type(metadata) is not EventPlacementMetadataTracker or metadata.failed or metadata.journal is not self.journal:
                raise ValueError('Original typed placement Metadata tracker required')
        self.metadata=metadata;self._metadata=metadata
        self._metadata_guard=None if metadata is None else metadata.guard
        self._methods={key:getattr(port,key) for key in methods};self.failed=False;self.attempted=False;self.raw_errors=[];self._records=[]
        self._completion=None;self._records_binding=None;self._track_claimant=None
        self.report=dict(schema=1,phase='prepared',ok=False,exchanges=[],receipts=[],errors=[],
            writes_may_have_applied=False,state_uncertain=False,release_authorized=False,native_qualified=False,
            public_execution_qualified=False,full_metadata_verified=False)
        birth.require(permission,claimant=self)

    def _guard(self):
        with readonly_reference_guard():return self._guard_reference()

    def _guard_reference(self):
        permission,birth,port,live_guard,journal=self._original
        if (self.failed or self.permission is not permission or self.birth is not birth or self.port is not port
                or self.metadata is not self._metadata or (self.metadata is not None and (self.metadata.failed or self.metadata.journal is not journal
                    or self.metadata.guard is not self._metadata_guard))
                or self.live_guard is not live_guard or self.journal is not journal or permission.journal is not journal
                or any(getattr(port,key,None)!=value for key,value in self._methods.items())):
            raise ValueError('Original placement owner component changed or failed')
        permission();birth.require(permission,claimant=self)
        if live_guard() is not True:raise ValueError('Original placement live guard unavailable')
        permission();birth.require(permission,claimant=self)

    def _record(self,stage,value):
        original=deepcopy(value);receipt=self.journal.append(stage,original)
        self.report['receipts'].append(deepcopy(receipt));self.journal.verify(receipt,stage=stage,value=original)
        self._records.append((stage,deepcopy(receipt),deepcopy(original)))
        return receipt

    def run(self):
        if self.attempted or self.failed:raise ValueError('Placement owner cannot replay or continue')
        self.attempted=True;parent=None;parent_baseline=None
        try:
            contract=self.journal.contract
            op=next(row for row in contract['creation_plan']['operations'] if 'op:'+row['id']==contract['event_ref'])
            root=next(row['id'] for row in self.birth._record['independent']['created_records'] if row['entity']=='Event')
            for sequence,field in enumerate(('name','folder')):
                self.report['phase']='prepare_'+field;self._guard()
                entry=self.port.prepare_next();self.report['exchanges'].append(dict(stage='prepare',value=deepcopy(entry)))
                keys={'initialization_sha256','operation_id','event_id','parent_id','parent_ref','sequence','field','before','after'}
                if (type(entry) is not dict or set(entry)!=keys or entry['initialization_sha256']!=self.journal.expected
                        or entry['operation_id']!=op['id'] or entry['event_id']!=root or type(entry['sequence']) is not int
                        or entry['sequence']!=sequence or entry['field']!=field
                        or entry['parent_ref']!=op['data']['parent_folder']
                        or type(entry['parent_id']) is not str or _guid(entry['parent_id'])!=entry['parent_id']
                        or (sequence==0 and (type(entry['before']) is not str or entry['after']!=op['data']['name']))
                        or (sequence==1 and (entry['parent_id']!=parent or entry['before'] is not None or entry['after']!=parent))):
                    raise ValueError('Placement entry differs from original born Event/plan/field')
                parent=entry['parent_id'];original=deepcopy(entry)
                if self.metadata is not None:self._record('metadata_prepare',self.metadata.prepare(original))
                self.report['phase']='persist_'+field;self._guard()
                receipt=self._record('event_placement_prepared',original)
                self.report['phase']='accept_'+field;self._guard()
                self.journal.verify(receipt,stage='event_placement_prepared',value=original)
                ack=_call_private_port('event_placement_ack',self.port,deepcopy(receipt),deepcopy(original))
                self.report['exchanges'].append(dict(stage='accept',value=deepcopy(ack)))
                if (type(ack) is not dict or set(ack)!={'accepted','writes_performed'}
                        or ack['accepted'] is not True or ack['writes_performed'] is not False):
                    raise ValueError('Original write-free placement ACK required')
                self.report['phase']='write_'+field;self._guard()
                self.journal.verify(receipt,stage='event_placement_prepared',value=original)
                if self.metadata is not None:self.metadata.imminent()
                self.report['writes_may_have_applied']=True
                observed=_call_private_port('event_placement',self.port);self.report['exchanges'].append(dict(stage='write',value=deepcopy(observed)))
                if (type(observed) is not dict or set(observed)!={'field_observed','sequence','entry','observed','parent_before','parent_after'}
                        or observed['field_observed'] is not True or type(observed['sequence']) is not int
                        or observed['sequence']!=sequence+1 or _json(observed['entry'])!=_json(original)
                        or observed['observed']!={'event_id':root,'name':op['data']['name'],'parent_id':None if sequence==0 else parent}
                        or type(observed['parent_before']) is not dict or type(observed['parent_after']) is not dict):
                    raise ValueError('Original placement observation differs')
                before=observed['parent_before'];after=observed['parent_after']
                if (set(before)!={'properties','relationships'} or type(before['properties']) is not dict
                        or type(before['relationships']) is not dict or 'items' not in before['relationships']
                        or (parent_baseline is not None and _json(before)!=_json(parent_baseline))):
                    raise ValueError('Complete original parent baseline required')
                parent_baseline=deepcopy(before);expected=deepcopy(before);items=expected['relationships']['items']
                if (type(items) is not dict or set(items)!={'cardinality','ordered','destinations','direct'}
                        or items['cardinality']!='ToMany' or type(items['ordered']) is not bool
                        or type(items['destinations']) is not list or _json(items['direct'])!=_json(items['destinations'])):
                    raise ValueError('Complete original typed parent items required')
                if sequence==1:
                    literal={'id':root,'entity':'Event','isValid':True}
                    items['destinations'].append(literal);items['direct'].append(deepcopy(literal))
                    if not items['ordered']:
                        items['destinations'].sort(key=lambda row:row['id']);items['direct'].sort(key=lambda row:row['id'])
                if _json(after)!=_json(expected):raise ValueError('Independent parent delta has unreviewed collateral')
                self.report['phase']='observe_'+field;self._guard()
                if self.metadata is not None:self._record('metadata_observed',self.metadata.observe(original))
                self._record('event_placement_observed',dict(entry=original,observed=deepcopy(observed)))
            self.report['phase']='final';self._guard()
            final=self.port.prepare_next();self.report['exchanges'].append(dict(stage='final',value=deepcopy(final)))
            if type(final) is not dict or set(final)!={'completed'} or final['completed'] is not True:
                raise ValueError('Original complete placement result required')
            self._guard()
            if self.metadata is not None:self._record('metadata_final',self.metadata.final())
            for stage,receipt,value in self._records:self.journal.verify(receipt,stage=stage,value=value)
            self.report.update(ok=True,phase='completed_held')
            self._completion=_json(self.report);self._records_binding=_json(self._records)
            return deepcopy(self.report)
        except BaseException as error:
            self.failed=True;self.raw_errors.append(error)
            self.report.update(ok=False,state_uncertain=self.report['writes_may_have_applied'])
            self.report['errors'].append(dict(phase=self.report['phase'],type=type(error).__name__,message=str(error),
                details=getattr(error,'details',None),raw_error_retained=True))
            if not self.journal.failed:
                try:self._record('failure',self.report)
                except BaseException as secondary:
                    self.raw_errors.append(secondary);self.report['errors'].append(dict(phase='failure_publication',
                        type=type(secondary).__name__,message=str(secondary)))
            error.event_placement_coordinator=self;raise

    def require_for_track(self,permission,claimant):
        context=readonly_source_boundary('handoff')
        if type(context) is nullcontext:return self._require_for_track_original(permission,claimant)
        try:
            with context:
                function, code = _HANDOFF_RESOURCE_ENTRY
                if handoff_resources.handoff_receipts is not function or function.__code__ is not code:
                    raise ValueError('Original structural handoff resource entry changed')
                with function(self):
                    return self._require_for_track_original(permission,claimant)
        except BaseException as error:
            self.failed=True
            if not any(old is error for old in self.raw_errors):self.raw_errors.append(error)
            error.event_placement_coordinator=self
            raise

    def _require_for_track_original(self,permission,claimant):
        """Original live placement continuity, NOT native/full Metadata authority."""
        deferred=defer_original_parent(self,'placement',permission,claimant=claimant)
        if deferred is not UNHANDLED:return deferred
        if (self.failed or permission is not self.permission or not self.attempted or self._completion is None
                or _json(self.report)!=self._completion or _json(self._records)!=self._records_binding
                or self.report['ok'] is not True or claimant is None
                or (self._track_claimant is not None and self._track_claimant is not claimant)):
            raise ValueError('Original completed placement/Track claimant required')
        try:
            self._guard()
            for stage,receipt,value in self._records:self.journal.verify(receipt,stage=stage,value=value)
            if _json(self.report)!=self._completion or _json(self._records)!=self._records_binding:
                raise ValueError('Original placement completion changed at Track handoff')
            self._track_claimant=claimant
            return next(row['id'] for row in self.birth._record['independent']['created_records'] if row['entity']=='Event')
        except BaseException:
            self.failed=True;raise
