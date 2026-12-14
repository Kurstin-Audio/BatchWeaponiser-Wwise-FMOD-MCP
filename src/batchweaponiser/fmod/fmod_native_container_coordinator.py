"""Native Event→Track→MultiSound product owner, not public/native admission."""
from copy import deepcopy

from batchweaponiser.fmod.fmod_event_birth_coordinator import EventBirthCoordinator
from batchweaponiser.fmod.fmod_native_event_birth_coordinator import NativeEventBirthCoordinator
from batchweaponiser.fmod.fmod_native_track_coordinator import NativeTrackCreationCoordinator
from batchweaponiser.fmod.fmod_new_multisound_metadata_io import NewMultiSoundMetadataTracker
from batchweaponiser.fmod.fmod_native_container_intent import (
    publish_native_container_intent,verify_native_container_intent,verify_native_container_observation)
from batchweaponiser.fmod.fmod_native_support_observation import _copy,_json
from batchweaponiser.fmod.fmod_private_review_fence import _call_private_port


class NativeContainerCreationCoordinator(EventBirthCoordinator):
    def __init__(self,permission,parent,port,*,live_guard,metadata,expected_identity):
        if (type(parent) is not NativeTrackCreationCoordinator or parent.failed or not parent.report['ok']
                or parent.permission is not permission or parent._completion!=_json(parent.report)
                or type(metadata) is not NewMultiSoundMetadataTracker or metadata.failed or metadata.journal is not permission.journal):
            raise ValueError('Original completed native Track and exact container Metadata tracker required')
        super().__init__(permission,port,live_guard=live_guard)
        self.metadata=self._metadata=metadata;self._metadata_guard=metadata.guard
        self.parent=self._parent=parent;self.expected_identity=_copy(expected_identity)
        self._identity_binding=_json(self.expected_identity)
        self._lineage=dict(parent_record=_copy(parent._observed_record),parent_receipt=_copy(parent._observed_receipt),
            event_record=_copy(parent._parent_record),event_receipt=_copy(parent._parent_receipt),expected_identity=self.expected_identity)
        self._lineage_binding=_json(self._lineage)
        self.report.update(kind='native_container_creation_owner',metadata_matched=False,authorization_verified=False)

    def _guard(self):
        def unchanged():
            p=self._parent
            actual=dict(parent_record=p._observed_record,parent_receipt=p._observed_receipt,
                event_record=p._parent_record,event_receipt=p._parent_receipt,expected_identity=self.expected_identity)
            if (self.parent is not p or p.failed or not p.report['ok'] or p.permission is not self.permission or p.journal is not self.journal
                    or p._completion!=_json(p.report) or p.metadata is not p._metadata or p.metadata.failed or p.metadata.guard is not p._metadata_guard
                    or _json(self.expected_identity)!=self._identity_binding or _json(self._lineage)!=self._lineage_binding
                    or _json(actual)!=self._lineage_binding):
                raise ValueError('Original native container parent/identity/lineage changed')
        unchanged();super()._guard();unchanged();return True

    def original_handoff(self):
        raise ValueError('Native container cannot be adopted by legacy raw member ownership')

    def run(self):
        if self.attempted or self.failed:raise ValueError('Native container owner cannot replay/continue')
        self.attempted=True
        try:
            from batchweaponiser.fmod.fmod_bounded_source_epoch import _current,SourceEpoch
            epoch=_current()
            if not self.metadata._joint_selection() or type(epoch) is not SourceEpoch or epoch.permission is not self.permission:
                raise ValueError('Native container needs original joint sampling and matching source epoch')
            parent=self._lineage['parent_record']['independent'];event=self._lineage['event_record']['independent']
            physical=dict(event_id=parent['parent_event_id'],track_id=parent['created_records'][0]['id'],timeline_id=event['created_records'][1]['id'])
            self.report['phase']='metadata_prepare';self._guard()
            self._record('metadata_prepare',self.metadata.prepare_birth(native_parent=physical))
            self.report['phase']='prepare';self._guard();prepared=self.port.prepare()
            self.report['exchanges'].append(dict(stage='prepare',value=deepcopy(prepared)))
            if type(prepared) is not dict or set(prepared)!={'intent','writes_performed'} or prepared['writes_performed'] is not False:
                raise ValueError('Exact write-free native container preparation required')
            intent=_copy(prepared['intent']);self.report['phase']='persist_intent';self._guard()
            receipt=publish_native_container_intent(self.journal,intent,**self._lineage)
            self.report['receipts'].append(deepcopy(receipt));self._intent=intent;self._intent_receipt=deepcopy(receipt)
            self.report['phase']='accept_intent';self._guard();verify_native_container_intent(self.journal,receipt,intent,**self._lineage)
            ack=_call_private_port('container_birth_ack',self.port,deepcopy(receipt),deepcopy(intent))
            self.report['exchanges'].append(dict(stage='accept_intent',value=deepcopy(ack)))
            if type(ack) is not dict or set(ack)!={'accepted','writes_performed'} or ack['accepted'] is not True or ack['writes_performed'] is not False:
                raise ValueError('Exact write-free native container ACK required')
            self.report['phase']='imminent';self._guard();verify_native_container_intent(self.journal,receipt,intent,**self._lineage)
            self.metadata.imminent_birth();self._guard();self.report.update(phase='create_once',writes_may_have_applied=True)
            observed=_call_private_port('container_birth',self.port)
            self.report['exchanges'].append(dict(stage='create_once',value=deepcopy(observed)))
            self.report['phase']='verify_observation';self._guard()
            independent=verify_native_container_observation(self.journal,receipt,intent,observed,**self._lineage)
            self.report['phase']='metadata_observed'
            self._record('metadata_observed',self.metadata.observe_birth(independent['event_id'],independent['track_id'],independent['timeline_id'],
                independent['created_records'],intent['start_seconds'],intent['length_seconds'],independent['original_modes']))
            record=dict(intent_receipt=deepcopy(receipt),observed=deepcopy(observed),independent=independent)
            self.report['phase']='persist_observed';self._guard();final=self._record('container_birth_observed',record)
            self.report['phase']='metadata_final';self._guard();metadata_final=self.metadata.final()
            metadata_receipt=self._record('metadata_final',metadata_final)
            self.journal.verify(final,stage='container_birth_observed',value=record)
            self.report['phase']='acknowledge_held_container';self._guard()
            held=_call_private_port('container_birth_ack',self.port,deepcopy(final),dict(kind='native_container_completion',
                observed_receipt=deepcopy(final),observed_record=deepcopy(record),metadata_receipt=deepcopy(metadata_receipt),metadata_final=deepcopy(metadata_final)))
            self.report['exchanges'].append(dict(stage='acknowledge_held_container',value=deepcopy(held)))
            if (type(held) is not dict or set(held)!={'accepted','writes_performed','container_held'}
                    or held['accepted'] is not True or held['writes_performed'] is not False or held['container_held'] is not True):
                raise ValueError('Exact native container held completion ACK required')
            self._guard();self.journal.verify(final,stage='container_birth_observed',value=record)
            self.journal.verify(metadata_receipt,stage='metadata_final',value=metadata_final)
            self._observed_record=deepcopy(record);self._observed_receipt=deepcopy(final)
            self.report.update(ok=True,phase='native_container_data_held',metadata_matched=True)
            self._completion=_json(self.report);return deepcopy(self.report)
        except BaseException as error:
            self.failed=True;self.raw_errors.append(error);rpc=getattr(error,'creation_rpc',None)
            self.report.update(ok=False,state_uncertain=self.report['writes_may_have_applied'] or getattr(rpc,'state_uncertain',False) is True)
            self.report['errors'].append(dict(phase=self.report['phase'],type=type(error).__name__,message=str(error),
                details=getattr(error,'details',None),raw_error_retained=True))
            if not self.journal.failed:
                try:self._record('failure',self.report)
                except BaseException as secondary:self.raw_errors.append(secondary)
            error.native_container_coordinator=self;raise

    def run_source_observed(self):
        return NativeEventBirthCoordinator.run_source_observed(self)
