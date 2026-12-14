"""Private native factory DATA + original Token/journal/Metadata assembly.

No raw-creator adoption, native provenance grant, public dispatch or lease
release. A managed native session/provenance handoff remains a separate gate.
"""
from copy import deepcopy

from batchweaponiser.fmod.fmod_event_birth_coordinator import EventBirthCoordinator
from batchweaponiser.fmod.fmod_event_birth_metadata_io import EventBirthMetadataTracker
from batchweaponiser.fmod.fmod_native_support_observation import _copy, _json
from batchweaponiser.fmod.fmod_native_event_birth_intent import (
    publish_native_event_birth_intent, verify_native_event_birth_intent,
    verify_native_event_birth_observation)
from batchweaponiser.fmod.fmod_private_review_fence import _call_private_port


class NativeEventBirthCoordinator(EventBirthCoordinator):
    def __init__(self,permission,port,*,live_guard,metadata,expected_identity):
        if type(metadata) is not EventBirthMetadataTracker:
            raise ValueError('Native factory assembly requires the original complete Metadata tracker')
        super().__init__(permission,port,live_guard=live_guard,metadata=metadata)
        self.expected_identity=_copy(expected_identity)
        self._native_identity=_json(self.expected_identity)
        self.report.update(kind='native_event_birth_data_owner',native_factory_provenance_verified=False,
            metadata_matched=False,authorization_verified=False)

    def _guard(self):
        if _json(_copy(self.expected_identity))!=self._native_identity:
            raise ValueError('Independently retained native runtime identity changed')
        super()._guard()
        if _json(_copy(self.expected_identity))!=self._native_identity:
            raise ValueError('Native runtime binding changed during live guard')
        return True

    def original_handoff(self):
        raise ValueError('Native DATA is not a raw/managed factory provenance handoff')

    def run(self):
        if self.attempted or self.failed:
            raise ValueError('Native Event birth owner cannot replay or continue')
        self.attempted=True
        try:
            if 'native_birth' in self.journal.contract:
                from batchweaponiser.fmod.fmod_bounded_source_epoch import _current,SourceEpoch
                epoch=_current()
                if (not self.metadata._joint_selection() or type(epoch) is not SourceEpoch
                        or epoch.permission is not self.permission):
                    raise ValueError('Full native creation requires original joint sampling and explicit matching source epoch')
            self._guard()
            self._record('metadata_prepare',self.metadata.prepare_birth())
            self.report['phase']='prepare'
            prepared=self.port.prepare()
            self.report['exchanges'].append(dict(stage='prepare',value=deepcopy(prepared)))
            if (type(prepared) is not dict or set(prepared)!={'intent','writes_performed'}
                    or prepared['writes_performed'] is not False):
                raise ValueError('Original write-free native birth preparation required')
            intent=_copy(prepared['intent']);self.report['phase']='persist_intent';self._guard()
            receipt=publish_native_event_birth_intent(self.journal,intent,expected_identity=self.expected_identity)
            self.report['receipts'].append(deepcopy(receipt))
            self._intent=deepcopy(intent);self._intent_receipt=deepcopy(receipt)
            self.report['phase']='accept_intent';self._guard()
            verify_native_event_birth_intent(self.journal,receipt,intent,expected_identity=self.expected_identity)
            ack=_call_private_port('event_birth_ack',self.port,deepcopy(receipt),deepcopy(intent))
            self.report['exchanges'].append(dict(stage='accept_intent',value=deepcopy(ack)))
            if (type(ack) is not dict or set(ack)!={'accepted','writes_performed'}
                    or ack['accepted'] is not True or ack['writes_performed'] is not False):
                raise ValueError('Original typed write-free native intent ACK required')
            self.report['phase']='imminent';self._guard()
            verify_native_event_birth_intent(self.journal,receipt,intent,expected_identity=self.expected_identity)
            self.metadata.imminent_birth()
            self.report.update(phase='create_once',writes_may_have_applied=True)
            observed=_call_private_port('event_birth',self.port)
            self.report['exchanges'].append(dict(stage='create_once',value=deepcopy(observed)))
            self.report['phase']='verify_observation';self._guard()
            independent=verify_native_event_birth_observation(self.journal,receipt,intent,observed,
                expected_identity=self.expected_identity)
            self._record('metadata_observed',self.metadata.observe_birth(independent['created_records']))
            self.report['phase']='persist_observed'
            record=dict(intent_receipt=deepcopy(receipt),observed=deepcopy(observed),independent=independent)
            observed_receipt=self._record('event_birth_observed',record)
            self._guard()
            verify_native_event_birth_intent(self.journal,receipt,intent,expected_identity=self.expected_identity)
            metadata_final=self.metadata.final()
            metadata_receipt=self._record('metadata_final',metadata_final)
            self.journal.verify(observed_receipt,stage='event_birth_observed',value=record)
            self.report['phase']='acknowledge_held_birth';self._guard()
            completion=dict(kind='native_birth_completion',observed_receipt=deepcopy(observed_receipt),
                observed_record=deepcopy(record),metadata_receipt=deepcopy(metadata_receipt),metadata_final=deepcopy(metadata_final))
            held=_call_private_port('event_birth_ack',self.port,deepcopy(observed_receipt),completion)
            self.report['exchanges'].append(dict(stage='acknowledge_held_birth',value=deepcopy(held)))
            if (type(held) is not dict or set(held)!={'accepted','writes_performed','birth_held'}
                    or held['accepted'] is not True or held['writes_performed'] is not False or held['birth_held'] is not True):
                raise ValueError('Original typed native held-birth ACK required')
            self._guard()
            self.journal.verify(observed_receipt,stage='event_birth_observed',value=record)
            self.journal.verify(metadata_receipt,stage='metadata_final',value=metadata_final)
            self._observed_record=deepcopy(record);self._observed_receipt=deepcopy(observed_receipt)
            self.report.update(phase='native_birth_data_held',ok=True,metadata_matched=True)
            self._completion=_json(self.report)
            return deepcopy(self.report)
        except BaseException as error:
            self.failed=True;self.raw_errors.append(error)
            rpc=getattr(error,'creation_rpc',None)
            self.report.update(ok=False,state_uncertain=self.report['writes_may_have_applied']
                or getattr(rpc,'state_uncertain',False) is True)
            self.report['errors'].append(dict(phase=self.report['phase'],type=type(error).__name__,
                message=str(error),details=getattr(error,'details',None),raw_error_retained=True))
            if not self.journal.failed:
                try:self._record('failure',self.report)
                except BaseException as secondary:
                    self.raw_errors.append(secondary)
                    self.report['errors'].append(dict(phase='failure_publication',type=type(secondary).__name__,message=str(secondary)))
            error.native_event_birth_coordinator=self
            raise

    def run_source_observed(self):
        """Explicit original source epoch; no permission/settlement relaxation.

        The original staged body still performs every authority check. Only
        existing fixed readonly boundaries group physical source observations.
        Source evidence is published AFTER known epoch closure, never assumed.
        """
        from batchweaponiser.fmod.fmod_bounded_source_epoch import permission_source_observation
        from batchweaponiser.fmod.fmod_native_track_coordinator import NativeTrackCreationCoordinator
        from batchweaponiser.fmod.fmod_native_container_coordinator import NativeContainerCreationCoordinator
        from batchweaponiser.fmod.fmod_native_member_coordinator import NativePlaylistMemberCoordinator
        from batchweaponiser.fmod.fmod_native_weight_coordinator import NativePlaylistWeightCoordinator
        from batchweaponiser.fmod.fmod_native_mode_coordinator import NativePlaylistModeCoordinator
        if type(self) not in (NativeEventBirthCoordinator,NativeTrackCreationCoordinator,NativeContainerCreationCoordinator,NativePlaylistMemberCoordinator,NativePlaylistWeightCoordinator,NativePlaylistModeCoordinator) or self.attempted or self.failed:
            raise ValueError('Exact unused native creation owner required')
        epoch=None
        try:
            with permission_source_observation(self.permission,True) as epoch:
                self.run()
            evidence=epoch.evidence()
            if evidence['complete'] is not True:
                raise ValueError('Complete closed native creation source observation required')
            self.report['creation_source_observation']=evidence
            self._record('creation_source_observation',evidence)
            self._guard();self._completion=_json(self.report)
            return deepcopy(self.report)
        except BaseException as error:
            self.failed=True
            if all(previous is not error for previous in self.raw_errors):self.raw_errors.append(error)
            self.report.update(ok=False,state_uncertain=self.report['writes_may_have_applied']
                or self.report.get('state_uncertain',False))
            if epoch is not None:
                source_evidence=epoch.evidence()
                self.report['creation_source_observation']=source_evidence
                self.report['state_uncertain']=self.report['state_uncertain'] or source_evidence['state_uncertain']
            self.report['errors'].append(dict(phase='native_source_observation',type=type(error).__name__,
                message=str(error),details=getattr(error,'details',None)))
            if (not self.journal.failed and not self.report.get('creation_source_observation',{}).get('physical_io_refusal')):
                try:self._record('source_observation_failure',self.report)
                except BaseException as secondary:
                    self.raw_errors.append(secondary)
                    self.report['errors'].append(dict(phase='native_source_failure_publication',
                        type=type(secondary).__name__,message=str(secondary)))
            error.native_event_birth_coordinator=self
            raise
