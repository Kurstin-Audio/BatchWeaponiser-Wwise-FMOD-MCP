"""Native weights: original members, durable per-step ACKs and physical Metadata.

This owner is private. It neither adopts legacy raw objects nor releases the
held creation session, and it cannot qualify a real Studio implementation.
"""
from copy import deepcopy

from batchweaponiser.fmod.fmod_event_birth_coordinator import EventBirthCoordinator
from batchweaponiser.fmod.fmod_native_event_birth_coordinator import NativeEventBirthCoordinator
from batchweaponiser.fmod.fmod_native_member_coordinator import NativePlaylistMemberCoordinator
from batchweaponiser.fmod.fmod_native_container_coordinator import NativeContainerCreationCoordinator
from batchweaponiser.fmod.fmod_native_birth_contract import validate_native_weights_contract,WEIGHT_STEPS
from batchweaponiser.fmod.fmod_native_playlist_weights import review_native_playlist_weight_step
from batchweaponiser.fmod.fmod_native_support_observation import _copy,_json,validate_native_support_observation
from batchweaponiser.fmod.fmod_native_event_birth_intent import _stable_view
from batchweaponiser.fmod.fmod_new_playlist_weight_metadata_io import NewPlaylistWeightMetadataTracker
from batchweaponiser.fmod.fmod_private_review_fence import _call_private_port

_METADATA_KEYS=('saved','pending','merged','saved_directories','pending_directories',
    'project_file_observation','project_identity')


def verify_native_weight_step_observation(observed,entry,receipt,*,container_id,members,roles,expected_identity):
    data=_copy(observed);intent=_copy(entry)
    fields={'schema','kind','entry','accepted','returned_identity','before','after','partial_captures','created_records',
        'writes_may_have_applied','state_uncertain','causal_creation_verified','authorization_verified',
        'metadata_verified','native_qualified','release_authorized'}
    if (type(data) is not dict or set(data)!=fields or type(data['schema']) is not int or data['schema']!=1
            or data['kind']!='native-weight-step-observation-v1' or data['writes_may_have_applied'] is not True
            or any(data[k] is not False for k in ('state_uncertain','causal_creation_verified','authorization_verified',
                'metadata_verified','native_qualified','release_authorized'))
            or _json(data['entry'])!=_json(intent) or _json(data['accepted'])!=_json(_copy(receipt))
            or _json(data['before'])!=_json(intent['before'])):
        raise ValueError('Exact complete native weight step observation required')
    captures=data['partial_captures']
    if type(captures) is not list or len(captures)!=3:
        raise ValueError('All native weight prepare/imminent/after frames required')
    for frame in captures:
        validate_native_support_observation(frame,expected_identity=expected_identity,profile='native_playlist')
    if (_json(captures[0])!=_json(data['before']) or _json(captures[-1])!=_json(data['after'])
            or _json(_stable_view(captures[0]))!=_json(_stable_view(captures[1]))):
        raise ValueError('Native weight CAS/captures differ')
    proof=review_native_playlist_weight_step(data['before'],data['after'],entry=intent,
        returned_identity=data['returned_identity'],container_id=container_id,members=members,
        roles=roles,expected_identity=expected_identity)
    if proof['created_records']!=data['created_records']:
        raise ValueError('Native weight recorded factory roles differ')
    if _json(_copy(observed))!=_json(data) or _json(_copy(entry))!=_json(intent):
        raise ValueError('Native weight step changed during independent verification')
    return proof


class NativePlaylistWeightCoordinator(EventBirthCoordinator):
    def __init__(self,permission,parent,port,operation_id,*,live_guard,metadata,expected_identity):
        if (type(parent) is not NativePlaylistMemberCoordinator or parent.failed or parent.permission is not permission
                or not parent.report['ok'] or parent._completion!=_json(parent.report)
                or type(metadata) is not NewPlaylistWeightMetadataTracker or metadata.failed
                or metadata.journal is not permission.journal or parent.port._pins() is not port._pins()):
            raise ValueError('Original completed same-RPC members and exact weight Metadata tracker required')
        super().__init__(permission,port,live_guard=live_guard)
        self.metadata=self._metadata=metadata;self._metadata_guard=metadata.guard
        self._methods.update({name:getattr(port,name) for name in ('prepare_next','accept_journal','write_prepared','read_current')})
        spec=validate_native_weights_contract(self.journal.contract.get('native_weights'),self.journal.contract)
        declared=self.journal.contract['native_members']['operations']
        if operation_id!=spec['operation_id'] or parent._member_index!=len(declared)-1:
            raise ValueError('Every original declared member must complete before native weights')
        self.parent=self._parent=parent;self.operation_id=self._operation_id=operation_id
        chain=[];current=parent
        while type(current) is NativePlaylistMemberCoordinator:
            if any(node is current for node in chain):raise ValueError('Native member ancestry cycle')
            chain.append(current);current=current._parent
        chain.reverse()
        if (type(current) is not NativeContainerCreationCoordinator or current.failed or not current.report['ok']
                or current.permission is not permission or current._completion!=_json(current.report)
                or len(chain)!=len(declared) or [node.operation_id for node in chain]!=[row['operation_id'] for row in declared]):
            raise ValueError('Complete original ordered native member ancestry required')
        self._members=tuple(chain)
        self._member_parents=tuple(node._parent for node in chain)
        self.members=[dict(operation_id=node.operation_id,sound_id=node.sound_id) for node in chain]
        self._members_binding=_json(self.members);self._spec=_copy(spec);self._spec_binding=_json(spec)
        self.expected_identity=_copy(expected_identity);self._identity_binding=_json(self.expected_identity)
        self.container_id=self._container_id=parent.container_id;self.weights=[];self._steps=[]
        self.previous=_copy(parent._observed_record['steps'][-1]['observed']['after'])
        self._parent_record=_copy(parent._observed_record);self._parent_receipt=_copy(parent._observed_receipt)
        self._parent_binding=_json(dict(record=self._parent_record,receipt=self._parent_receipt))
        if metadata._snapshot!=parent.metadata._snapshot or any(metadata.baseline[k]!=parent.metadata.expected[k] for k in _METADATA_KEYS):
            raise ValueError('Original member-to-weight Metadata baseline/snapshot required')
        self._parent_metadata_binding=deepcopy({k:parent.metadata.expected[k] for k in _METADATA_KEYS})
        self.report.update(kind='native_playlist_weight_owner',operation_id=operation_id,steps=[],
            metadata_matched=False,authorization_verified=False)

    def _guard(self):
        def unchanged():
            p=self._parent
            if (self.parent is not p or p.failed or not p.report['ok'] or p.permission is not self.permission
                    or p._completion!=_json(p.report) or p.metadata is not p._metadata or p.metadata.failed
                    or p.metadata.guard is not p._metadata_guard or self.operation_id!=self._operation_id
                    or self.container_id!=self._container_id or _json(self.members)!=self._members_binding
                    or _json(self._spec)!=self._spec_binding or _json(self.expected_identity)!=self._identity_binding
                    or _json(dict(record=self._parent_record,receipt=self._parent_receipt))!=self._parent_binding
                    or _json(dict(record=p._observed_record,receipt=p._observed_receipt))!=self._parent_binding):
                raise ValueError('Original native weight parent/identity/vector changed')
            for index,node in enumerate(self._members):
                if (type(node) is not NativePlaylistMemberCoordinator or node.failed or not node.report['ok']
                        or node._completion!=_json(node.report) or node.permission is not self.permission
                        or dict(operation_id=node.operation_id,sound_id=node.sound_id)!=self.members[index]
                        or node.parent is not self._member_parents[index] or node._parent is not self._member_parents[index]
                        or node.metadata is not node._metadata or node.metadata.failed or node.metadata.guard is not node._metadata_guard
                        or index and node._parent is not self._members[index-1]):
                    raise ValueError('Original native weight member ancestry changed')
        unchanged();super()._guard();unchanged();return True

    def _verify_parent(self):
        self.journal.verify(self._parent_receipt,stage='playlist_sound_held',value=self._parent_record)
        if {k:self._parent.metadata.expected[k] for k in _METADATA_KEYS}!=self._parent_metadata_binding:
            raise ValueError('Original native weight parent Metadata prefix changed')

    def original_handoff(self):raise ValueError('Native weights cannot enter legacy raw mode ownership')

    def run(self):
        if self.attempted or self.failed:raise ValueError('Native weight owner cannot replay/continue')
        self.attempted=True
        try:
            from batchweaponiser.fmod.fmod_bounded_source_epoch import _current,SourceEpoch
            epoch=_current()
            if not self.metadata._joint_selection() or type(epoch) is not SourceEpoch or epoch.permission is not self.permission:
                raise ValueError('Native weights require original joint sampling and matching source epoch')
            for sequence in range(len(self._spec['entries'])*4):
                index,phase=divmod(sequence,4);step=WEIGHT_STEPS[phase];desired=self._spec['entries'][index]
                sound=next(row for row in self.members if 'op:'+row['operation_id']==desired['sound'])
                # JS emits integral binary64 values as JSON integers. Normalize
                # derived intent only, never the original bound vector/Token.
                percentage=desired['percentage']
                if type(percentage) is float and percentage.is_integer():percentage=int(percentage)
                weight_id=None if phase==0 else self.weights[index]
                self.report['phase']='prepare_'+step;self._guard();self._verify_parent()
                prepared=self.port.prepare_next();self.report['exchanges'].append(dict(stage='prepare',value=deepcopy(prepared)))
                if (type(prepared) is not dict or set(prepared)!={'stage','entry','writes_performed'}
                        or prepared['stage']!='awaiting_journal' or prepared['writes_performed'] is not False):
                    raise ValueError('Exact write-free native weight preparation required')
                entry=_copy(prepared['entry'])
                expected=dict(initialization_sha256=self.journal.expected,operation_id=self.operation_id,sequence=sequence,
                    entry_index=index,step=step,container_id=self.container_id,sound_id=sound['sound_id'],
                    sound_ref=desired['sound'],weight_id=weight_id,percentage=percentage,
                    parent_observed_receipt=self._parent_receipt)
                if (type(entry) is not dict or set(entry)!=set(expected)|{'before'}
                        or type(entry['sequence']) is not int or type(entry['entry_index']) is not int
                        or any(_json(entry[k])!=_json(value) for k,value in expected.items())
                        or _json(_stable_view(entry['before']))!=_json(_stable_view(self.previous))):
                    raise ValueError('Native weight intent differs from original vector/parent/previous step')
                validate_native_support_observation(entry['before'],expected_identity=self.expected_identity,profile='native_playlist')
                self._record('metadata_prepare',self.metadata.prepare_step(step,self.container_id,sound['sound_id'],weight_id,percentage))
                self.report['phase']='persist_'+step;self._guard();receipt=self._record('playlist_weight_prepared',entry)
                self._verify_parent();self.journal.verify(receipt,stage='playlist_weight_prepared',value=entry)
                ack=_call_private_port('playlist_weight_ack',self.port,deepcopy(receipt),deepcopy(entry))
                if ack!={'accepted':True,'writes_performed':False} or type(ack.get('accepted')) is not bool or type(ack.get('writes_performed')) is not bool:
                    raise ValueError('Exact write-free native weight ACK required')
                self.report['exchanges'].append(dict(stage='accept',value=deepcopy(ack)))
                self.report['phase']='imminent_'+step;self._guard();self._verify_parent()
                self.journal.verify(receipt,stage='playlist_weight_prepared',value=entry);self.metadata.imminent_step();self._guard()
                self.report.update(phase='write_'+step,writes_may_have_applied=True)
                observed=_call_private_port('playlist_weight',self.port)
                self.report['exchanges'].append(dict(stage='write',value=deepcopy(observed)));self._guard()
                proof=verify_native_weight_step_observation(observed,entry,receipt,container_id=self.container_id,
                    members=self.members,roles=self.journal.contract,expected_identity=self.expected_identity)
                returned=observed['returned_identity']['id']
                if phase==0:self.weights.append(returned)
                elif returned!=weight_id:raise ValueError('Original native weight factory identity changed')
                self.previous=_copy(observed['after']);self._record('metadata_observed',self.metadata.observe_step(returned))
                record=dict(receipt=deepcopy(receipt),observed=deepcopy(observed),independent=proof)
                saved=self._record('playlist_weight_observed',record)
                self._steps.append(dict(**record,observed_receipt=saved));self.report['steps'].append(step)
            self.report['phase']='complete_steps';self._guard();final=self.port.prepare_next()
            if (type(final) is not dict or set(final)!={'stage','state'} or final['stage']!='completed_held'
                    or type(final['state']) is not dict or set(final['state'])!={'sequence','completed','failed'}
                    or type(final['state']['sequence']) is not int or final['state']['sequence']!=len(self._steps)
                    or final['state']['completed'] is not True or final['state']['failed'] is not False):
                raise ValueError('Exact completed native weight status required')
            current=self.port.read_current()
            validate_native_support_observation(current,expected_identity=self.expected_identity,profile='native_playlist')
            if _json(_stable_view(current))!=_json(_stable_view(self.previous)):
                raise ValueError('Native weight final graph changed')
            metadata_final=self.metadata.final(len(self.weights));metadata_receipt=self._record('metadata_final',metadata_final)
            record=dict(operation_id=self.operation_id,steps=deepcopy(self._steps));held_receipt=self._record('playlist_weight_held',record)
            self.report['phase']='acknowledge_held_weights';self._guard();self._verify_parent()
            if _json(self.metadata.final(len(self.weights)))!=_json(metadata_final):
                raise ValueError('Native weight Metadata changed after final authority')
            ack=_call_private_port('playlist_weight_ack',self.port,deepcopy(held_receipt),dict(kind='native_weights_completion',
                observed_receipt=deepcopy(held_receipt),observed_record=deepcopy(record),metadata_receipt=deepcopy(metadata_receipt),
                metadata_final=deepcopy(metadata_final)))
            if (type(ack) is not dict or set(ack)!={'accepted','writes_performed','weights_held'}
                    or ack['accepted'] is not True or ack['writes_performed'] is not False or ack['weights_held'] is not True):
                raise ValueError('Exact native weight completion ACK required')
            self.journal.verify(held_receipt,stage='playlist_weight_held',value=record)
            self.journal.verify(metadata_receipt,stage='metadata_final',value=metadata_final)
            self._guard();self._verify_parent()
            current=self.port.read_current()
            validate_native_support_observation(current,expected_identity=self.expected_identity,profile='native_playlist')
            if _json(_stable_view(current))!=_json(_stable_view(self.previous)):
                raise ValueError('Native weight graph changed after completion ACK')
            if _json(self.metadata.final(len(self.weights)))!=_json(metadata_final):
                raise ValueError('Native weight Metadata changed during completion publication')
            self._observed_record=deepcopy(record);self._observed_receipt=deepcopy(held_receipt)
            self.report.update(ok=True,phase='native_weights_data_held',metadata_matched=True)
            self._completion=_json(self.report);return deepcopy(self.report)
        except BaseException as error:
            self.failed=True;self.raw_errors.append(error);rpc=getattr(error,'creation_rpc',None)
            self.report.update(ok=False,state_uncertain=self.report['writes_may_have_applied'] or getattr(rpc,'state_uncertain',False) is True)
            self.report['errors'].append(dict(phase=self.report['phase'],type=type(error).__name__,message=str(error),
                details=getattr(error,'details',None),raw_error_retained=True))
            if not self.journal.failed:
                try:self._record('failure',self.report)
                except BaseException as secondary:self.raw_errors.append(secondary)
            error.native_weight_coordinator=self;raise

    def run_source_observed(self):return NativeEventBirthCoordinator.run_source_observed(self)
