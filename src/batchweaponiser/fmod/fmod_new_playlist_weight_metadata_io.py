"""Original saved/pending weight-stage observer, never a Metadata writer."""
from copy import deepcopy
import time
from batchweaponiser.fmod.fmod_new_track_metadata_io import NewTrackMetadataTracker
from batchweaponiser.fmod.fmod_new_playlist_weight_metadata import verify_new_playlist_weight_metadata
from batchweaponiser.fmod.fmod_source_sync import _hash
from batchweaponiser.fmod.fmod_audio_consumers import _guid


class NewPlaylistWeightMetadataTracker(NewTrackMetadataTracker):
    def __init__(self,journal,*,guard,snapshot,_snapshot_storage='directory',_joint_settlement=False):
        super().__init__(journal,guard=guard,snapshot=snapshot,_snapshot_storage=_snapshot_storage,_joint_settlement=_joint_settlement)
        self.weight_pending=None;self.weight_sequence=0;self.weight_roles=[]
        self._roles_binding=_hash(self.weight_roles)

    def _roles(self):
        if _hash(self.weight_roles)!=self._roles_binding:raise ValueError('Original weight Metadata role lineage changed')

    def prepare_step(self,step,container_id,sound_id,weight_id,percentage):
        def run():
            self._roles();phase=self.weight_sequence%4
            if self.weight_pending is not None or step!=('create_weight','attach_weight','link_weight','set_percentage')[phase]:
                raise ValueError('Exact original ordered weight Metadata stage required')
            if _guid(container_id)!=container_id or _guid(sound_id)!=sound_id or container_id==sound_id:
                raise ValueError('Exact weight Metadata container/sound roles required')
            if phase==0:
                if weight_id is not None or len(self.weight_roles)>=500 or any(v['sound_id']==sound_id or v['container_id']!=container_id for v in self.weight_roles):
                    raise ValueError('Original unique same-container weight member required')
            elif not self.weight_roles or self.weight_roles[-1]!=dict(container_id=container_id,sound_id=sound_id,weight_id=weight_id,percentage=percentage):
                raise ValueError('Original weight Metadata member role changed')
            before=self._unchanged();capacity=self._joint_prefix_preflight(before);self.weight_pending=(deepcopy((step,container_id,sound_id,weight_id,percentage)),before)
            result=dict(step=step,before_evidence=before['evidence'],native_qualified=False,release_authorized=False)
            if capacity is not None:result['joint_prefix_preflight']=capacity
            return result
        return self._action(run)

    def imminent_step(self):
        def run():
            self._roles()
            if self.weight_pending is None:raise ValueError('Original prepared weight Metadata required')
            self._unchanged();return True
        return self._action(run)

    def observe_step(self,weight_id):
        def run():
            self._roles()
            if self.weight_pending is None or _guid(weight_id)!=weight_id:raise ValueError('Original pending weight Metadata and canonical GUID required')
            args,before=self.weight_pending;step,container,sound,original_weight,percentage=args
            if original_weight is not None and original_weight!=weight_id or weight_id in (container,sound):raise ValueError('Original weight GUID changed')
            if step=='create_weight' and any(v['weight_id']==weight_id for v in self.weight_roles):raise ValueError('Original weight GUID reused')
            policy=self.settlement_policy;time.sleep(policy['minimum_grace_seconds']);deadline=time.monotonic()+policy['maximum_seconds']
            samples=[];self.settlement_samples.append(samples);stable=0;previous=None;seen=False
            from batchweaponiser.fmod.fmod_settlement_capture import structural_settlement_receipts
            with structural_settlement_receipts(self):
                for index in range(policy['max_samples']):
                    after=self._settlement_read();sample=dict(index=index,evidence=after['evidence']);samples.append(sample)
                    if after['merged']==before['merged'] and after['pending']==before['pending'] and step!='set_percentage':
                        if seen:raise ValueError('Weight Metadata reverted after expected result')
                        stable=0;previous=None
                    else:
                        seen=True;proof=verify_new_playlist_weight_metadata(before['merged'],after['merged'],step=step,container_id=container,sound_id=sound,weight_id=weight_id,percentage=percentage)
                        sample['comparison']=proof;signature=_hash(after['evidence']['observations'][0]);stable=stable+1 if previous==signature else 1;previous=signature
                        if stable>=policy['stable_samples']:
                            if time.monotonic()>=deadline:
                                raise ValueError('Exact weight Metadata did not settle within original policy')
                            break
                    if index+1==policy['max_samples'] or time.monotonic()>=deadline:raise ValueError('Exact weight Metadata did not settle within original policy')
                    time.sleep(policy['poll_seconds'])
            # Acquisition and known closure remain inside the original window.
            if self._joint_selection() and '_canonical_store' in vars(self.journal) and time.monotonic()>=deadline:
                raise ValueError('Exact weight Metadata did not settle within original policy')
            self._roles()
            if self.weight_pending!=(args,before):raise ValueError('Original pending weight Metadata changed during observation')
            if step=='create_weight':
                self.weight_roles.append(dict(container_id=container,sound_id=sound,weight_id=weight_id,percentage=percentage));self._roles_binding=_hash(self.weight_roles)
            self.expected=after;self.weight_pending=None;self.weight_sequence+=1
            return dict(step=step,comparison=proof,after_evidence=after['evidence'],samples=samples,native_qualified=False,release_authorized=False)
        return self._action(run)

    def final(self,expected_weights):
        def run():
            self._roles()
            if type(expected_weights) is not int or not 1<=expected_weights<=500 or self.weight_pending is not None or self.weight_sequence!=expected_weights*4 or len(self.weight_roles)!=expected_weights:
                raise ValueError('All original ordered weight Metadata steps required')
            observation=self._unchanged()
            return dict(weight_metadata_prefix_verified=True,evidence=observation['evidence'],native_qualified=False,release_authorized=False)
        return self._action(run)
