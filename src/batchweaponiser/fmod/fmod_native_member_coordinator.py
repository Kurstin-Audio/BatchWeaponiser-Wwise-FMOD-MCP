"""Native member owner: four original journal/SDK/Metadata stages, no raw adoption."""
from copy import deepcopy

from batchweaponiser.fmod.fmod_event_birth_coordinator import EventBirthCoordinator
from batchweaponiser.fmod.fmod_native_event_birth_coordinator import NativeEventBirthCoordinator
from batchweaponiser.fmod.fmod_native_container_coordinator import NativeContainerCreationCoordinator
from batchweaponiser.fmod.fmod_new_playlist_sound_metadata_io import NewPlaylistSoundMetadataTracker
from batchweaponiser.fmod.fmod_native_birth_contract import validate_native_members_contract,MEMBER_STEPS
from batchweaponiser.fmod.fmod_native_support_observation import _copy,_json,validate_native_support_observation
from batchweaponiser.fmod.fmod_native_event_birth_intent import _stable_view
from batchweaponiser.fmod.fmod_native_playlist_member import review_native_playlist_member_step
from batchweaponiser.fmod.fmod_private_review_fence import _call_private_port


def verify_native_member_step_observation(observed,entry,receipt,*,container_id,roles,expected_identity):
    data=_copy(observed);intent=_copy(entry)
    fields={'schema','kind','entry','accepted','returned_identity','before','after','partial_captures','created_records',
        'writes_may_have_applied','state_uncertain','causal_creation_verified','authorization_verified','metadata_verified','native_qualified','release_authorized'}
    if (type(data) is not dict or set(data)!=fields or type(data['schema']) is not int or data['schema']!=1
            or data['kind']!='native-member-step-observation-v1' or data['writes_may_have_applied'] is not True
            or any(data[k] is not False for k in ('state_uncertain','causal_creation_verified','authorization_verified','metadata_verified','native_qualified','release_authorized'))
            or _json(data['entry'])!=_json(intent) or _json(data['accepted'])!=_json(_copy(receipt))
            or _json(data['before'])!=_json(intent['before'])):
        raise ValueError('Exact complete native member step observation required')
    captures=data['partial_captures']
    if type(captures) is not list or len(captures)!=3:raise ValueError('All native member prepare/imminent/after frames required')
    for frame in captures:validate_native_support_observation(frame,expected_identity=expected_identity,profile='native_playlist')
    if (_json(captures[0])!=_json(data['before']) or _json(captures[-1])!=_json(data['after'])
            or _json(_stable_view(captures[0]))!=_json(_stable_view(captures[1]))):
        raise ValueError('Native member CAS/captures differ')
    proof=review_native_playlist_member_step(data['before'],data['after'],entry=intent,returned_identity=data['returned_identity'],
        container_id=container_id,roles=roles,expected_identity=expected_identity)
    if proof['created_records']!=data['created_records']:raise ValueError('Native member recorded factory roles differ')
    if _json(_copy(observed))!=_json(data) or _json(_copy(entry))!=_json(intent):
        raise ValueError('Native member step changed during independent verification')
    return proof


class NativePlaylistMemberCoordinator(EventBirthCoordinator):
    def __init__(self,permission,parent,port,operation_id,*,live_guard,metadata,expected_identity):
        if (type(parent) not in (NativeContainerCreationCoordinator,NativePlaylistMemberCoordinator) or parent.failed
                or parent.permission is not permission or not parent.report['ok'] or parent._completion!=_json(parent.report)
                or type(metadata) is not NewPlaylistSoundMetadataTracker or metadata.failed or metadata.journal is not permission.journal
                or parent.port._pins() is not port._pins()):
            raise ValueError('Original completed same-RPC native parent and exact member Metadata tracker required')
        super().__init__(permission,port,live_guard=live_guard)
        self.metadata=self._metadata=metadata;self._metadata_guard=metadata.guard
        self._methods.update({name:getattr(port,name) for name in ('prepare_next','accept_journal','write_prepared','read_current')})
        self.parent=self._parent=parent;self.operation_id=self._operation_id=operation_id
        spec=validate_native_members_contract(self.journal.contract.get('native_members'),self.journal.contract)
        self._member_index=0 if type(parent) is NativeContainerCreationCoordinator else parent._member_index+1
        if self._member_index>=len(spec['operations']) or spec['operations'][self._member_index]['operation_id']!=operation_id:
            raise ValueError('Exact next native member operation required')
        self._spec=_copy(spec['operations'][self._member_index])
        self.expected_identity=_copy(expected_identity);self._identity_binding=_json(self.expected_identity)
        self._parent_record=_copy(parent._observed_record);self._parent_receipt=_copy(parent._observed_receipt)
        self._parent_binding=_json(dict(record=self._parent_record,receipt=self._parent_receipt))
        if type(parent) is NativeContainerCreationCoordinator:
            self.container_id=self._parent_record['independent']['created_records'][0]['id']
            self.previous=_copy(self._parent_record['observed']['after']);self._parent_stage='container_birth_observed'
        else:
            self.container_id=parent.container_id;self.previous=_copy(self._parent_record['steps'][-1]['observed']['after'])
            self._parent_stage='playlist_sound_held'
        self._container_id=self.container_id;self.sound_id=None;self._steps=[]
        keys=('saved','pending','merged','saved_directories','pending_directories','project_file_observation','project_identity')
        if metadata._snapshot!=parent.metadata._snapshot or any(metadata.baseline[k]!=parent.metadata.expected[k] for k in keys):
            raise ValueError('Original native member Metadata baseline/snapshot lineage required')
        self._parent_metadata_binding=deepcopy({k:parent.metadata.expected[k] for k in keys})
        self.report.update(kind='native_playlist_member_owner',operation_id=operation_id,steps=[],metadata_matched=False,authorization_verified=False)

    def _guard(self):
        def unchanged():
            p=self._parent
            if (self.parent is not p or p.failed or not p.report['ok'] or p.permission is not self.permission
                    or p._completion!=_json(p.report) or p.metadata is not p._metadata or p.metadata.failed or p.metadata.guard is not p._metadata_guard
                    or self.operation_id!=self._operation_id or self.container_id!=self._container_id
                    or _json(self.expected_identity)!=self._identity_binding
                    or _json(dict(record=self._parent_record,receipt=self._parent_receipt))!=self._parent_binding
                    or _json(dict(record=p._observed_record,receipt=p._observed_receipt))!=self._parent_binding):
                raise ValueError('Original native member parent/identity/operation changed')
        unchanged();super()._guard();unchanged();return True

    def _verify_parent(self):
        self.journal.verify(self._parent_receipt,stage=self._parent_stage,value=self._parent_record)
        keys=('saved','pending','merged','saved_directories','pending_directories','project_file_observation','project_identity')
        if {k:self._parent.metadata.expected[k] for k in keys}!=self._parent_metadata_binding:
            raise ValueError('Original native member parent Metadata prefix changed')

    def original_handoff(self):raise ValueError('Native member cannot be adopted by legacy raw weight ownership')

    def run(self):
        if self.attempted or self.failed:raise ValueError('Native member owner cannot replay/continue')
        self.attempted=True
        try:
            from batchweaponiser.fmod.fmod_bounded_source_epoch import _current,SourceEpoch
            epoch=_current()
            if not self.metadata._joint_selection() or type(epoch) is not SourceEpoch or epoch.permission is not self.permission:
                raise ValueError('Native member needs original joint sampling and matching source epoch')
            op=next(op for op in self.journal.contract['creation_plan']['operations'] if op['id']==self.operation_id)
            for sequence,step in enumerate(MEMBER_STEPS):
                self.report['phase']='prepare_'+step;self._guard();self._verify_parent()
                prepared=self.port.prepare_next();self.report['exchanges'].append(dict(stage='prepare',value=deepcopy(prepared)))
                if (type(prepared) is not dict or set(prepared)!={'stage','entry','writes_performed'}
                        or prepared['stage']!='awaiting_journal' or prepared['writes_performed'] is not False):
                    raise ValueError('Exact write-free native member step preparation required')
                entry=_copy(prepared['entry'])
                if (entry['operation_id']!=self.operation_id or type(entry['sequence']) is not int or entry['sequence']!=sequence
                        or entry['step']!=step or entry['sound_id']!=self.sound_id or entry['container_id']!=self.container_id
                        or entry['audio_id']!=self._spec['audio']['id'] or entry['audio_ref']!=self._spec['audio']['ref']
                        or entry['name']!=op['data']['name'] or _json(entry['parent_observed_receipt'])!=_json(self._parent_receipt)
                        or _json(_stable_view(entry['before']))!=_json(_stable_view(self.previous))):
                    raise ValueError('Native member intent differs from original plan/parent/previous step')
                validate_native_support_observation(entry['before'],expected_identity=self.expected_identity,profile='native_playlist')
                self._record('metadata_prepare',self.metadata.prepare_step(step,self.container_id,self.sound_id,entry['audio_id'],entry['name']))
                self.report['phase']='persist_'+step;self._guard();receipt=self._record('playlist_sound_prepared',entry)
                self._verify_parent();self.journal.verify(receipt,stage='playlist_sound_prepared',value=entry)
                ack=_call_private_port('playlist_member_ack',self.port,deepcopy(receipt),deepcopy(entry))
                if type(ack) is not dict or set(ack)!={'accepted','writes_performed'} or ack['accepted'] is not True or ack['writes_performed'] is not False:
                    raise ValueError('Exact write-free native member ACK required')
                self.report['exchanges'].append(dict(stage='accept',value=deepcopy(ack)))
                self.report['phase']='imminent_'+step;self._guard();self._verify_parent()
                self.journal.verify(receipt,stage='playlist_sound_prepared',value=entry);self.metadata.imminent_step();self._guard()
                self.report.update(phase='write_'+step,writes_may_have_applied=True)
                observed=_call_private_port('playlist_member',self.port)
                self.report['exchanges'].append(dict(stage='write',value=deepcopy(observed)))
                self._guard();proof=verify_native_member_step_observation(observed,entry,receipt,container_id=self.container_id,
                    roles=self.journal.contract,expected_identity=self.expected_identity)
                self.sound_id=observed['returned_identity']['id'];self.previous=_copy(observed['after'])
                self._record('metadata_observed',self.metadata.observe_step(self.sound_id))
                record=dict(receipt=deepcopy(receipt),observed=deepcopy(observed),independent=proof)
                saved=self._record('playlist_sound_observed',record)
                self._steps.append(dict(**record,observed_receipt=saved));self.report['steps'].append(step)
            self.report['phase']='complete_steps';self._guard();final=self.port.prepare_next()
            if final!={'stage':'completed_held','state':{'sequence':4,'completed':True,'failed':False}}:
                raise ValueError('Exact completed native member status required')
            current=self.port.read_current()
            validate_native_support_observation(current,expected_identity=self.expected_identity,profile='native_playlist')
            if _json(_stable_view(current))!=_json(_stable_view(self.previous)):raise ValueError('Native member final graph changed')
            metadata_final=self.metadata.final();metadata_receipt=self._record('metadata_final',metadata_final)
            record=dict(operation_id=self.operation_id,steps=deepcopy(self._steps));held_receipt=self._record('playlist_sound_held',record)
            self.report['phase']='acknowledge_held_member';self._guard();self._verify_parent()
            ack=_call_private_port('playlist_member_ack',self.port,deepcopy(held_receipt),dict(kind='native_member_completion',
                observed_receipt=deepcopy(held_receipt),observed_record=deepcopy(record),metadata_receipt=deepcopy(metadata_receipt),metadata_final=deepcopy(metadata_final)))
            if (type(ack) is not dict or set(ack)!={'accepted','writes_performed','member_held'}
                    or ack['accepted'] is not True or ack['writes_performed'] is not False or ack['member_held'] is not True):
                raise ValueError('Exact native member completion ACK required')
            self.journal.verify(held_receipt,stage='playlist_sound_held',value=record)
            self.journal.verify(metadata_receipt,stage='metadata_final',value=metadata_final)
            self._observed_record=deepcopy(record);self._observed_receipt=deepcopy(held_receipt)
            self.report.update(ok=True,phase='native_member_data_held',metadata_matched=True)
            self._completion=_json(self.report);return deepcopy(self.report)
        except BaseException as error:
            self.failed=True;self.raw_errors.append(error);rpc=getattr(error,'creation_rpc',None)
            self.report.update(ok=False,state_uncertain=self.report['writes_may_have_applied'] or getattr(rpc,'state_uncertain',False) is True)
            self.report['errors'].append(dict(phase=self.report['phase'],type=type(error).__name__,message=str(error),
                details=getattr(error,'details',None),raw_error_retained=True))
            if not self.journal.failed:
                try:self._record('failure',self.report)
                except BaseException as secondary:self.raw_errors.append(secondary)
            error.native_member_coordinator=self;raise

    def run_source_observed(self):return NativeEventBirthCoordinator.run_source_observed(self)
