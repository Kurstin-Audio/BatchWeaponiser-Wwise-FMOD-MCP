"""Original native mode product assembly; no raw adoption or public admission."""
from copy import deepcopy

from batchweaponiser.fmod.fmod_event_birth_coordinator import EventBirthCoordinator
from batchweaponiser.fmod.fmod_native_event_birth_coordinator import NativeEventBirthCoordinator
from batchweaponiser.fmod.fmod_native_member_coordinator import NativePlaylistMemberCoordinator
from batchweaponiser.fmod.fmod_native_weight_coordinator import NativePlaylistWeightCoordinator
from batchweaponiser.fmod.fmod_new_playlist_mode_metadata_io import NewPlaylistModeMetadataTracker
from batchweaponiser.fmod.fmod_native_support_observation import _copy,_json
from batchweaponiser.fmod.fmod_native_mode_contract import validate_native_mode_contract
from batchweaponiser.fmod.fmod_native_playlist_mode import review_native_mode_intent,review_native_mode_step,review_native_mode_completion
from batchweaponiser.fmod.fmod_native_event_birth_intent import _stable_view
from batchweaponiser.fmod.fmod_private_review_fence import _call_private_port

_METADATA_KEYS=('saved','pending','merged','saved_directories','pending_directories',
    'project_file_observation','project_identity')


class NativePlaylistModeCoordinator(EventBirthCoordinator):
    def __init__(self,permission,parent,port,*,live_guard,metadata,expected_identity):
        if (type(parent) not in (NativePlaylistMemberCoordinator,NativePlaylistWeightCoordinator) or parent.failed
                or parent.permission is not permission or parent.report.get('ok') is not True
                or parent._completion!=_json(parent.report) or parent.port._pins() is not port._pins()
                or type(metadata) is not NewPlaylistModeMetadataTracker or metadata.failed
                or metadata.journal is not permission.journal):
            raise ValueError('Original completed same-RPC native mode parent and exact Metadata tracker required')
        super().__init__(permission,port,live_guard=live_guard)
        self.metadata=self._metadata=metadata;self._metadata_guard=metadata.guard
        self._methods.update({name:getattr(port,name) for name in ('prepare_next','accept_journal','write_prepared','read_current','native_mode_lineage')})
        spec=validate_native_mode_contract(self.journal.contract.get('native_mode'),self.journal.contract)
        if (spec['parent_stage']=='weights_held')!=(type(parent) is NativePlaylistWeightCoordinator):
            raise ValueError('Native mode parent stage differs from the bound contract')
        self.parent=self._parent=parent;self.expected_identity=_copy(expected_identity)
        self._identity_binding=_json(self.expected_identity)
        if _json(self.expected_identity)!=_json(self.journal.contract['native_birth']['runtime_identity']):
            raise ValueError('Exact original native mode runtime identity required')
        self._lineage=port.native_mode_lineage();self._lineage_binding=_json(self._lineage)
        if (_json(parent._observed_record)!=_json(self._lineage['parent_record'])
                or _json(parent._observed_receipt)!=_json(self._lineage['parent_receipt'])):
            raise ValueError('Original native mode owner/transport parent differs')
        self.owned=_copy(self._lineage['owned']);self._owned_binding=_json(self.owned)
        expected_owned=dict(**self.owned,event_ref=self.journal.contract['event_ref'],container_ref=self.journal.contract['container_ref'],
            track_ref=self.journal.contract['target_roles']['track'],entity='MultiSound',causal_original=True)
        if (metadata.owned!=expected_owned or metadata._snapshot!=parent.metadata._snapshot
                or any(metadata.baseline[k]!=parent.metadata.expected[k] for k in _METADATA_KEYS)):
            raise ValueError('Original native mode roles, saved snapshot and Metadata prefix required')
        self._metadata_owned=_json(expected_owned)
        self._parent_metadata_binding=deepcopy({k:parent.metadata.expected[k] for k in _METADATA_KEYS})
        self.previous=_copy(self._lineage['parent_frame']);self._steps=[]
        # This is a continuation of an already written creation prefix. Keep
        # that fact through late SourceEpoch failures even when BOTH setters
        # are no-ops; fields/SDK counters separately prove this phase's writes.
        self.report.update(kind='native_playlist_mode_owner',fields=[],metadata_matched=False,authorization_verified=False,
            writes_may_have_applied=parent.report['writes_may_have_applied'])

    def _guard(self):
        def unchanged():
            p=self._parent
            if (self.parent is not p or p.failed or p.permission is not self.permission or p.journal is not self.journal
                    or p.report.get('ok') is not True or p._completion!=_json(p.report)
                    or p.metadata is not p._metadata or p.metadata.failed or p.metadata.guard is not p._metadata_guard
                    or _json(self.expected_identity)!=self._identity_binding or _json(self._lineage)!=self._lineage_binding
                    or _json(self.owned)!=self._owned_binding or _json(self.metadata.owned)!=self._metadata_owned
                    or _json(p._observed_record)!=_json(self._lineage['parent_record'])
                    or _json(p._observed_receipt)!=_json(self._lineage['parent_receipt'])):
                raise ValueError('Original native mode owner/parent/roles changed')
        unchanged();super()._guard();unchanged();return True

    def _verify_parent(self):
        if (_json(self.port.native_mode_lineage())!=self._lineage_binding
                or {k:self._parent.metadata.expected[k] for k in _METADATA_KEYS}!=self._parent_metadata_binding):
            raise ValueError('Original native mode physical/SDK ancestry changed')

    def original_handoff(self):raise ValueError('Native mode cannot enter legacy raw ownership')

    def run(self):
        if self.attempted or self.failed:raise ValueError('Native mode owner cannot replay/continue')
        self.attempted=True
        try:
            from batchweaponiser.fmod.fmod_bounded_source_epoch import _current,SourceEpoch
            epoch=_current()
            if not self.metadata._joint_selection() or type(epoch) is not SourceEpoch or epoch.permission is not self.permission:
                raise ValueError('Native mode requires original joint sampling and matching source epoch')
            self._guard();self._verify_parent()
            self.metadata.bind_native_creation_preservation(self._lineage['created_records'],self._lineage['birth_records'])
            creation=dict(records=deepcopy(self.metadata._creation_records),proof=deepcopy(self.metadata.creation_preservation),
                before_evidence=deepcopy(self.metadata.baseline['evidence']))
            self._creation_record=creation;self._creation_receipt=deepcopy(self.metadata._creation_receipt)
            last=-1;final=None
            for _ in range(3):
                self.report['phase']='prepare';self._guard();self._verify_parent()
                prepared=self.port.prepare_next();self.report['exchanges'].append(dict(stage='prepare',value=deepcopy(prepared)))
                if type(prepared) is not dict:raise ValueError('Exact native mode preparation required')
                if prepared.get('stage')=='completed_held':
                    state=prepared.get('state')
                    if (set(prepared)!={'stage','state'} or type(state) is not dict
                            or set(state)!={'sequence','completed','failed','skipped_fields'}
                            or type(state['sequence']) is not int or state['sequence']!=2
                            or state['completed'] is not True or state['failed'] is not False):
                        raise ValueError('Exact completed native mode state required')
                    final=deepcopy(state);break
                if (set(prepared)!={'stage','entry','writes_performed'} or prepared['stage']!='awaiting_journal'
                        or prepared['writes_performed'] is not False):
                    raise ValueError('Exact write-free native mode field preparation required')
                entry=_copy(prepared['entry']);sequence=entry.get('sequence')
                if (type(sequence) is not int or not last<sequence<2 or entry.get('owned')!=self.owned
                        or entry.get('initialization_sha256')!=self.journal.expected
                        or entry.get('field')!=('playlistMode','playbackMode')[sequence]
                        or type(entry.get('before_value')) is not int or type(entry.get('written')) is not int
                        or entry['written']!=self.journal.contract['native_mode']['source_binding']['source_values'][entry['field']]
                        or _json(entry.get('parent_observed_receipt'))!=_json(self._lineage['parent_receipt'])
                        or _json(_stable_view(entry['before']))!=_json(_stable_view(self.previous))):
                    raise ValueError('Native mode intent differs from original roles/source/ordered prefix')
                last=sequence
                review_native_mode_intent(entry,roles=self.journal.contract,owned=self.owned,
                    parent_receipt=self._lineage['parent_receipt'],previous=self.previous,expected_identity=self.expected_identity)
                meta_entry=dict(initialization_sha256=self.journal.expected,sequence=sequence,field=entry['field'],
                    event_id=self.owned['event_id'],container_id=self.owned['container_id'],before=entry['before_value'],
                    written=entry['written'],attempted=False,completed=False)
                self.report['phase']='metadata_prepare';self._record('metadata_prepare',self.metadata.prepare(meta_entry))
                self.report['phase']='persist_field';self._guard();receipt=self._record('journal_prepare',entry)
                self._verify_parent();ack=_call_private_port('playlist_mode_ack',self.port,deepcopy(receipt),deepcopy(entry))
                if type(ack) is not dict or set(ack)!={'accepted','writes_performed'} or ack['accepted'] is not True or ack['writes_performed'] is not False:
                    raise ValueError('Exact native mode field ACK required')
                self.report['exchanges'].append(dict(stage='accept',value=deepcopy(ack)))
                self.report['phase']='imminent';self._guard();self._verify_parent()
                self.journal.verify(receipt,stage='journal_prepare',value=entry);self.metadata.imminent();self._guard()
                self.report.update(phase='write',writes_may_have_applied=True)
                observed=_call_private_port('playlist_mode',self.port)
                self.report['exchanges'].append(dict(stage='write',value=deepcopy(observed)));self._guard()
                proof=review_native_mode_step(observed,entry,receipt,roles=self.journal.contract,owned=self.owned,expected_identity=self.expected_identity)
                written=deepcopy(meta_entry);written.update(attempted=True,completed=True)
                self._record('metadata_observed',self.metadata.observe(written))
                record=dict(receipt=deepcopy(receipt),observed=deepcopy(observed),independent=proof)
                saved=self._record('field_observed',record);self._steps.append(dict(**record,observed_receipt=saved))
                self.report['fields'].append(entry['field']);self.previous=_copy(observed['after'])
            if final is None:raise ValueError('Native mode did not complete its exact two-field sequence')
            self.report['phase']='complete';self._guard();self._verify_parent();current=self.port.read_current()
            proof=review_native_mode_completion([row['observed'] for row in self._steps],final['skipped_fields'],current,
                parent_frame=self._lineage['parent_frame'],parent_receipt=self._lineage['parent_receipt'],roles=self.journal.contract,
                owned=self.owned,expected_identity=self.expected_identity)
            metadata_final=self.metadata.final();metadata_receipt=self._record('metadata_final',metadata_final)
            record=dict(steps=deepcopy(self._steps),skipped_fields=deepcopy(final['skipped_fields']),current=deepcopy(current),
                independent=proof,creation_receipt=deepcopy(self._creation_receipt),creation_record=deepcopy(self._creation_record))
            receipt=self._record('final_held',record)
            self.report['phase']='acknowledge_held_mode';self._guard();self._verify_parent()
            if _json(self.metadata.final())!=_json(metadata_final):raise ValueError('Native mode Metadata changed before completion ACK')
            ack=_call_private_port('playlist_mode_ack',self.port,deepcopy(receipt),dict(kind='native_mode_completion',
                observed_receipt=deepcopy(receipt),observed_record=deepcopy(record),metadata_receipt=deepcopy(metadata_receipt),metadata_final=deepcopy(metadata_final)))
            if (type(ack) is not dict or set(ack)!={'accepted','writes_performed','mode_held'}
                    or ack['accepted'] is not True or ack['writes_performed'] is not False or ack['mode_held'] is not True):
                raise ValueError('Exact native mode completion ACK required')
            self.journal.verify(receipt,stage='final_held',value=record)
            self.journal.verify(metadata_receipt,stage='metadata_final',value=metadata_final)
            self._guard();self._verify_parent();latest=self.port.read_current()
            review_native_mode_completion([row['observed'] for row in self._steps],final['skipped_fields'],latest,
                parent_frame=self._lineage['parent_frame'],parent_receipt=self._lineage['parent_receipt'],roles=self.journal.contract,
                owned=self.owned,expected_identity=self.expected_identity)
            if _json(self.metadata.final())!=_json(metadata_final):raise ValueError('Native mode Metadata changed after completion ACK')
            self._observed_record=deepcopy(record);self._observed_receipt=deepcopy(receipt)
            self.report.update(ok=True,phase='native_modes_data_held',metadata_matched=True)
            self._completion=_json(self.report);return deepcopy(self.report)
        except BaseException as error:
            self.failed=True;self.raw_errors.append(error);rpc=getattr(error,'creation_rpc',None)
            # Even a no-op follows a creation parent; uncertain state cannot be
            # downgraded merely because this owner's setter count is zero.
            self.report.update(ok=False,state_uncertain=self.report['writes_may_have_applied']
                or self._parent.report['writes_may_have_applied'] or getattr(rpc,'state_uncertain',False) is True)
            self.report['errors'].append(dict(phase=self.report['phase'],type=type(error).__name__,message=str(error),
                details=getattr(error,'details',None),raw_error_retained=True))
            if not self.journal.failed:
                try:self._record('failure',self.report)
                except BaseException as secondary:self.raw_errors.append(secondary)
            error.native_mode_coordinator=self;raise

    def run_source_observed(self):return NativeEventBirthCoordinator.run_source_observed(self)
