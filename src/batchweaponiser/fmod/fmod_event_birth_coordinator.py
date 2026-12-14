"""Protected staged Event birth assembly, not a native/public SDK factory.

Original permission already consumed; no mint/spend/acquire/release here. Port
and live_guard are repository-only composition objects, never MCP JSON inputs.
"""
from copy import deepcopy
from contextlib import nullcontext
from batchweaponiser.fmod.fmod_bounded_source_epoch import readonly_source_boundary
from batchweaponiser.fmod.fmod_new_playlist_mode_permission import NewPlaylistModePermissionGuard
from batchweaponiser.fmod.fmod_event_birth_intent import publish_event_birth_intent,verify_event_birth_intent,verify_event_birth_observation
from batchweaponiser.fmod.fmod_scalars import _json
from batchweaponiser.fmod.fmod_private_review_fence import _call_private_port
from batchweaponiser.fmod.fmod_lineage_obligations import defer_original_parent,UNHANDLED
from batchweaponiser.fmod import fmod_handoff_receipts as handoff_resources

_HANDOFF_RESOURCE_ENTRY = (handoff_resources.handoff_receipts, handoff_resources.handoff_receipts.__code__)


class EventBirthCoordinator:
    def __init__(self,permission,port,*,live_guard,metadata=None):
        methods=('prepare','accept_intent','create_once')
        if (type(permission) is not NewPlaylistModePermissionGuard or permission.failed
                or not callable(live_guard) or any(not callable(getattr(port,name,None)) for name in methods)):
            raise ValueError('Original consumed permission and fixed staged Event port required')
        self.permission=permission;self.port=port;self.live_guard=live_guard;self.journal=permission.journal
        self._original=(permission,port,live_guard,self.journal)
        if metadata is not None:
            from batchweaponiser.fmod.fmod_event_birth_metadata_io import EventBirthMetadataTracker
            if type(metadata) is not EventBirthMetadataTracker or metadata.failed or metadata.journal is not self.journal:
                raise ValueError('Original typed birth Metadata tracker required')
        self.metadata=metadata;self._metadata=metadata;self._metadata_guard=None if metadata is None else metadata.guard
        self._methods={name:getattr(port,name) for name in methods}
        self.attempted=False;self.failed=False;self.raw_errors=[]
        self._intent=None;self._intent_receipt=None;self._observed_record=None;self._observed_receipt=None
        self._completion=None;self._handoff=None
        self.report=dict(schema=1,phase='prepared',ok=False,exchanges=[],receipts=[],errors=[],
            writes_may_have_applied=False,state_uncertain=False,release_authorized=False,
            native_qualified=False,public_execution_qualified=False,full_creation_qualified=False)

    def _guard(self):
        permission,port,live_guard,journal=self._original
        if (self.permission is not permission or self.port is not port or self.live_guard is not live_guard
                or self.metadata is not self._metadata or (self.metadata is not None and (self.metadata.failed or self.metadata.journal is not journal
                    or self.metadata.guard is not self._metadata_guard))
                or self.journal is not journal or permission.journal is not journal or journal.failed
                or any(getattr(port,key,None)!=value for key,value in self._methods.items())):
            raise ValueError('Original Event birth owner/port/guard identity changed')
        permission()
        if live_guard() is not True:raise ValueError('Original live project/creation/Metadata guard unavailable')
        permission();return True

    def _record(self,stage,value):
        original=deepcopy(value);receipt=self.journal.append(stage,original)
        self.report['receipts'].append(deepcopy(receipt))
        self.journal.verify(receipt,stage=stage,value=original)
        return receipt

    def run(self):
        if self.attempted or self.failed:raise ValueError('Original Event birth owner cannot replay or continue')
        self.attempted=True
        try:
            self._guard()
            if self.metadata is not None:self._record('metadata_prepare',self.metadata.prepare_birth())
            self.report['phase']='prepare'
            prepared=self.port.prepare();self.report['exchanges'].append(dict(stage='prepare',value=deepcopy(prepared)))
            if type(prepared) is not dict or set(prepared)!={'intent','writes_performed'} or prepared['writes_performed'] is not False:
                raise ValueError('Original write-free Event birth preparation required')
            intent=deepcopy(prepared['intent']);self.report['phase']='persist_intent';self._guard()
            receipt=publish_event_birth_intent(self.journal,intent);self.report['receipts'].append(deepcopy(receipt))
            self._intent=deepcopy(intent);self._intent_receipt=deepcopy(receipt)
            self.report['phase']='accept_intent';self._guard();verify_event_birth_intent(self.journal,receipt,intent)
            ack=_call_private_port('event_birth_ack',self.port,deepcopy(receipt),deepcopy(intent))
            self.report['exchanges'].append(dict(stage='accept_intent',value=deepcopy(ack)))
            if (type(ack) is not dict or set(ack)!={'accepted','writes_performed'}
                    or ack['accepted'] is not True or ack['writes_performed'] is not False):
                raise ValueError('Original write-free birth intent ACK differs')
            self.report['phase']='imminent';self._guard();verify_event_birth_intent(self.journal,receipt,intent)
            if self.metadata is not None:self.metadata.imminent_birth()
            self.report.update(phase='create_once',writes_may_have_applied=True)
            observed=_call_private_port('event_birth',self.port);self.report['exchanges'].append(dict(stage='create_once',value=deepcopy(observed)))
            self.report['phase']='verify_observation';self._guard()
            independent=verify_event_birth_observation(self.journal,receipt,intent,observed)
            if self.metadata is not None:self._record('metadata_observed',self.metadata.observe_birth(independent['created_records']))
            self.report['phase']='persist_observed'
            record=dict(intent_receipt=deepcopy(receipt),observed=deepcopy(observed),independent=independent)
            observed_receipt=self._record('event_birth_observed',record)
            self._guard();verify_event_birth_intent(self.journal,receipt,intent)
            if self.metadata is not None:self._record('metadata_final',self.metadata.final())
            self.journal.verify(observed_receipt,stage='event_birth_observed',value=record)
            self._observed_record=deepcopy(record);self._observed_receipt=deepcopy(observed_receipt)
            self.report.update(phase='completed_held',ok=True)
            self._completion=_json(self.report)
            return deepcopy(self.report)
        except BaseException as exc:
            self.failed=True;self.raw_errors.append(exc)
            self.report.update(ok=False,state_uncertain=self.report['writes_may_have_applied'])
            self.report['errors'].append(dict(phase=self.report['phase'],type=type(exc).__name__,message=str(exc),
                details=getattr(exc,'details',None),raw_error_retained=True))
            if not self.journal.failed:
                try:self._record('failure',self.report)
                except BaseException as secondary:
                    self.raw_errors.append(secondary)
                    self.report['errors'].append(dict(phase='failure_publication',type=type(secondary).__name__,message=str(secondary)))
            exc.event_birth_coordinator=self;raise

    def original_handoff(self):
        """Original live owner only, never a caller-supplied successful report."""
        if self._handoff is not None:raise ValueError('Original Event birth handoff already issued')
        handoff=EventBirthHandoff(self);self._handoff=handoff;return handoff


class EventBirthHandoff:
    """Original identity/receipt continuity, NOT complete native ownership."""
    def __init__(self,birth):
        if (type(birth) is not EventBirthCoordinator or birth.failed or not birth.attempted
                or birth._completion is None or birth._completion!=_json(birth.report)
                or birth.report['ok'] is not True or birth._observed_receipt is None):
            raise ValueError('Original completed held Event birth owner required')
        self._birth=birth;self._permission=birth.permission;self._journal=birth.journal
        self._completion=birth._completion;self._record=deepcopy(birth._observed_record)
        self._receipt=deepcopy(birth._observed_receipt);self._intent=deepcopy(birth._intent)
        self._intent_receipt=deepcopy(birth._intent_receipt);self._claimant=None
        self.failed=False;self.raw_errors=[]
        self.require(self._permission)

    def require(self,permission,owned=None,*,claimant=None):
        context=readonly_source_boundary('handoff')
        if type(context) is nullcontext:return self._require_original(permission,owned,claimant=claimant)
        try:
            with context:
                function, code = _HANDOFF_RESOURCE_ENTRY
                if handoff_resources.handoff_receipts is not function or function.__code__ is not code:
                    raise ValueError('Original structural handoff resource entry changed')
                with function(self):
                    return self._require_original(permission,owned,claimant=claimant)
        except BaseException as error:
            self.failed=True
            if not any(old is error for old in self.raw_errors):self.raw_errors.append(error)
            error.event_birth_handoff=self
            raise

    def _require_original(self,permission,owned=None,*,claimant=None):
        deferred=defer_original_parent(self,'birth',permission,owned=owned,claimant=claimant)
        if deferred is not UNHANDLED:return deferred
        if self.failed:raise ValueError('Failed original Event handoff cannot continue')
        try:
            birth=self._birth
            if (permission is not self._permission or birth.permission is not permission
                    or birth.journal is not self._journal or permission.journal is not self._journal
                    or birth.failed or birth._completion!=self._completion or _json(birth.report)!=self._completion
                    or _json(birth._observed_record)!=_json(self._record)
                    or _json(birth._observed_receipt)!=_json(self._receipt)
                    or _json(birth._intent)!=_json(self._intent)
                    or _json(birth._intent_receipt)!=_json(self._intent_receipt)):
                raise ValueError('Original completed Event birth/permission/record binding changed')
            birth._guard()
            verify_event_birth_intent(self._journal,self._intent_receipt,self._intent)
            independent=verify_event_birth_observation(self._journal,self._intent_receipt,self._intent,self._record['observed'])
            if _json(independent)!=_json(self._record['independent']):raise ValueError('Original independent birth review changed')
            self._journal.verify(self._receipt,stage='event_birth_observed',value=self._record)
            if owned is not None:
                roles={row['entity']:row['id'] for row in independent['created_records']}
                if (type(owned) is not dict or owned.get('event_ref')!=self._journal.contract['event_ref']
                        or owned.get('event_id')!=roles['Event'] or owned.get('timeline_id')!=roles['Timeline']):
                    raise ValueError('Mode Event/Timeline differs from original Event birth')
            if claimant is not None:
                if self._claimant is not None and self._claimant is not claimant:
                    raise ValueError('Original Event birth handoff already belongs to another mode owner')
                self._claimant=claimant
            return True
        except BaseException as exc:
            self.failed=True;self.raw_errors.append(exc);exc.event_birth_handoff=self;raise
