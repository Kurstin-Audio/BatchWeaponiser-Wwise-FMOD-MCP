"""Original product RPC + journal + physical Metadata for a native Track.

Only a completed same-permission native Event owner is admitted. No raw legacy
ownership conversion, public execution, rollback or lease release is provided.
"""
from copy import deepcopy

from batchweaponiser.fmod.fmod_event_birth_coordinator import EventBirthCoordinator
from batchweaponiser.fmod.fmod_native_event_birth_coordinator import NativeEventBirthCoordinator
from batchweaponiser.fmod.fmod_new_track_metadata_io import NewTrackMetadataTracker
from batchweaponiser.fmod.fmod_native_support_observation import _copy, _json
from batchweaponiser.fmod.fmod_native_track_intent import (
    publish_native_track_intent, verify_native_track_intent, verify_native_track_observation)
from batchweaponiser.fmod.fmod_private_review_fence import _call_private_port


class NativeTrackCreationCoordinator(EventBirthCoordinator):
    def __init__(self, permission, parent, port, *, live_guard, metadata, expected_identity):
        if (type(parent) is not NativeEventBirthCoordinator or parent.failed or not parent.report['ok']
                or parent.permission is not permission or parent._observed_record is None
                or parent._completion != _json(parent.report)
                or type(metadata) is not NewTrackMetadataTracker or metadata.failed or metadata.journal is not permission.journal):
            raise ValueError('Original completed native Event and original Track Metadata tracker required')
        super().__init__(permission, port, live_guard=live_guard)
        self.metadata = self._metadata = metadata
        self._metadata_guard = metadata.guard
        self.parent = self._parent = parent
        self.expected_identity = _copy(expected_identity)
        self._identity_binding = _json(self.expected_identity)
        self._parent_record = _copy(parent._observed_record)
        self._parent_receipt = _copy(parent._observed_receipt)
        self._parent_binding = _json((dict(record=self._parent_record, receipt=self._parent_receipt)))
        records = self._parent_record['independent']['created_records']
        self._native_parent = dict(event_id=records[0]['id'], output_id=records[4]['id'])
        self.report.update(kind='native_track_creation_owner', metadata_matched=False, authorization_verified=False)

    def _guard(self):
        def unchanged():
            parent = self._parent
            if (self.parent is not parent or parent.failed or parent.permission is not self.permission
                    or parent.metadata is not parent._metadata or parent.metadata.failed or parent.metadata.guard is not parent._metadata_guard
                    or parent.journal is not self.journal or not parent.report['ok']
                    or parent._completion != _json(parent.report)
                    or _json(self.expected_identity) != self._identity_binding
                    or _json(dict(record=self._parent_record,receipt=self._parent_receipt)) != self._parent_binding
                    or _json(dict(record=parent._observed_record,receipt=parent._observed_receipt)) != self._parent_binding
                    or self._native_parent != dict(event_id=self._parent_record['independent']['created_records'][0]['id'],
                        output_id=self._parent_record['independent']['created_records'][4]['id'])):
                raise ValueError('Original native Track parent/identity/lineage changed')
        unchanged(); super()._guard(); unchanged(); return True

    def original_handoff(self):
        raise ValueError('Native Track cannot be adopted by legacy raw container ownership')

    def run(self):
        if self.attempted or self.failed:
            raise ValueError('Native Track owner cannot replay/continue')
        self.attempted = True
        try:
            from batchweaponiser.fmod.fmod_bounded_source_epoch import _current, SourceEpoch
            epoch = _current()
            if not self.metadata._joint_selection() or type(epoch) is not SourceEpoch or epoch.permission is not self.permission:
                raise ValueError('Native Track needs original joint sampling and matching source epoch')
            kwargs = dict(parent_record=self._parent_record,parent_receipt=self._parent_receipt,expected_identity=self.expected_identity)
            self._guard(); self.report['phase'] = 'metadata_prepare'
            self._record('metadata_prepare', self.metadata.prepare_birth(native_parent=deepcopy(self._native_parent)))
            self.report['phase'] = 'prepare'; self._guard()
            prepared = self.port.prepare(); self.report['exchanges'].append(dict(stage='prepare',value=deepcopy(prepared)))
            if type(prepared) is not dict or set(prepared) != {'intent','writes_performed'} or prepared['writes_performed'] is not False:
                raise ValueError('Exact write-free native Track prepare required')
            intent = _copy(prepared['intent']); self.report['phase'] = 'persist_intent'; self._guard()
            receipt = publish_native_track_intent(self.journal,intent,**kwargs)
            self.report['receipts'].append(deepcopy(receipt)); self._intent=intent; self._intent_receipt=deepcopy(receipt)
            self.report['phase']='accept_intent'; self._guard(); verify_native_track_intent(self.journal,receipt,intent,**kwargs)
            ack=_call_private_port('track_birth_ack',self.port,deepcopy(receipt),deepcopy(intent))
            self.report['exchanges'].append(dict(stage='accept_intent',value=deepcopy(ack)))
            if type(ack) is not dict or set(ack)!={'accepted','writes_performed'} or ack['accepted'] is not True or ack['writes_performed'] is not False:
                raise ValueError('Exact write-free native Track ACK required')
            self.report['phase']='imminent'; self._guard(); verify_native_track_intent(self.journal,receipt,intent,**kwargs)
            self.metadata.imminent_birth(); self._guard()
            self.report.update(phase='create_once',writes_may_have_applied=True)
            observed=_call_private_port('track_birth',self.port)
            self.report['exchanges'].append(dict(stage='create_once',value=deepcopy(observed)))
            self.report['phase']='verify_observation'; self._guard()
            independent=verify_native_track_observation(self.journal,receipt,intent,observed,**kwargs)
            self.report['phase']='metadata_observed'
            self._record('metadata_observed',self.metadata.observe_birth(intent['event_id'],independent['created_records'],
                intent['name'],native_parent=deepcopy(self._native_parent)))
            self.report['phase']='persist_observed'; self._guard()
            record=dict(intent_receipt=deepcopy(receipt),observed=deepcopy(observed),independent=independent)
            final=self._record('track_birth_observed',record)
            self.report['phase']='metadata_final'; self._guard()
            metadata_final=self.metadata.final(); metadata_receipt=self._record('metadata_final',metadata_final)
            self.journal.verify(final,stage='track_birth_observed',value=record)
            self.report['phase']='acknowledge_held_track'; self._guard()
            held=_call_private_port('track_birth_ack',self.port,deepcopy(final),dict(kind='native_track_completion',
                observed_receipt=deepcopy(final),observed_record=deepcopy(record),
                metadata_receipt=deepcopy(metadata_receipt),metadata_final=deepcopy(metadata_final)))
            self.report['exchanges'].append(dict(stage='acknowledge_held_track',value=deepcopy(held)))
            if (type(held) is not dict or set(held)!={'accepted','writes_performed','track_held'}
                    or held['accepted'] is not True or held['writes_performed'] is not False or held['track_held'] is not True):
                raise ValueError('Exact native Track held completion ACK required')
            self._guard(); self.journal.verify(final,stage='track_birth_observed',value=record)
            self.journal.verify(metadata_receipt,stage='metadata_final',value=metadata_final)
            self._observed_record=deepcopy(record); self._observed_receipt=deepcopy(final)
            self.report.update(ok=True,phase='native_track_data_held',metadata_matched=True)
            self._completion=_json(self.report); return deepcopy(self.report)
        except BaseException as error:
            self.failed=True; self.raw_errors.append(error)
            rpc=getattr(error,'creation_rpc',None)
            self.report.update(ok=False,state_uncertain=self.report['writes_may_have_applied'] or getattr(rpc,'state_uncertain',False) is True)
            self.report['errors'].append(dict(phase=self.report['phase'],type=type(error).__name__,message=str(error),
                details=getattr(error,'details',None),raw_error_retained=True))
            if not self.journal.failed:
                try:self._record('failure',self.report)
                except BaseException as secondary:self.raw_errors.append(secondary)
            error.native_track_coordinator=self; raise

    def run_source_observed(self):
        # Same fixed epoch lifecycle/error retention as the original native
        # Event owner, explicitly admitted by exact type, never a general hook.
        return NativeEventBirthCoordinator.run_source_observed(self)
