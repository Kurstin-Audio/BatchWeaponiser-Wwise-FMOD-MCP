"""Actual byte-layer member tracker; immutable saved snapshot, no XML writes."""
from copy import deepcopy
import time
from batchweaponiser.fmod.fmod_new_track_metadata_io import NewTrackMetadataTracker
from batchweaponiser.fmod.fmod_new_playlist_sound_metadata import verify_new_playlist_sound_metadata
from batchweaponiser.fmod.fmod_source_sync import _hash


class NewPlaylistSoundMetadataTracker(NewTrackMetadataTracker):
    def __init__(self,journal,*,guard,snapshot,_snapshot_storage='directory',_joint_settlement=False):
        super().__init__(journal,guard=guard,snapshot=snapshot,_snapshot_storage=_snapshot_storage,_joint_settlement=_joint_settlement)
        self.member_pending=None;self.member_sequence=0

    def prepare_step(self,step,container_id,sound_id,audio_id,name):
        def run():
            steps=('create_sound','attach_sound','set_audio','set_name')
            if self.member_pending is not None or self.member_sequence>=len(steps) or step!=steps[self.member_sequence]:raise ValueError('Exact original ordered member Metadata stage required')
            before=self._unchanged();capacity=self._joint_prefix_preflight(before);self.member_pending=(deepcopy((step,container_id,sound_id,audio_id,name)),before)
            result=dict(step=step,before_evidence=before['evidence'],native_qualified=False,release_authorized=False)
            if capacity is not None:result['joint_prefix_preflight']=capacity
            return result
        return self._action(run)

    def imminent_step(self):
        def run():
            if self.member_pending is None:raise ValueError('Original prepared member Metadata required')
            self._unchanged();return True
        return self._action(run)

    def observe_step(self,sound_id):
        def run():
            if self.member_pending is None:raise ValueError('Original member Metadata pending stage required')
            args,before=self.member_pending;step,container,original_sound,audio,name=args
            if original_sound is not None and sound_id!=original_sound:raise ValueError('Original member GUID changed')
            policy=self.settlement_policy;time.sleep(policy['minimum_grace_seconds']);deadline=time.monotonic()+policy['maximum_seconds']
            samples=[];self.settlement_samples.append(samples);stable=0;previous=None;seen=False
            from batchweaponiser.fmod.fmod_settlement_capture import member_settlement_receipts
            with member_settlement_receipts(self):
                for index in range(policy['max_samples']):
                    after=self._settlement_read();sample=dict(index=index,evidence=after['evidence']);samples.append(sample)
                    if after['merged']==before['merged'] and after['pending']==before['pending']:
                        if seen:raise ValueError('Member Metadata reverted after expected result')
                        stable=0;previous=None
                    else:
                        seen=True;proof=verify_new_playlist_sound_metadata(before['merged'],after['merged'],step=step,container_id=container,sound_id=sound_id,audio_id=audio,name=name)
                        sample['comparison']=proof;signature=_hash(after['evidence']['observations'][0])
                        stable=stable+1 if previous==signature else 1;previous=signature
                        if stable>=policy['stable_samples']:
                            if time.monotonic()>=deadline:
                                raise ValueError('Exact member Metadata did not settle within original policy')
                            break
                    if index+1==policy['max_samples'] or time.monotonic()>=deadline:raise ValueError('Exact member Metadata did not settle within original policy')
                    time.sleep(policy['poll_seconds'])
            # New resource acquisition AND known closure may not extend the
            # original window; do not accept three timely samples followed by
            # slow or uncertain resource closure as settlement success.
            if self._joint_selection() and '_canonical_store' in vars(self.journal) and time.monotonic()>=deadline:
                raise ValueError('Exact member Metadata did not settle within original policy')
            if self.member_pending!=(args,before):raise ValueError('Original pending member Metadata changed during observation')
            self.expected=after;self.member_pending=None;self.member_sequence+=1
            return dict(step=step,comparison=proof,after_evidence=after['evidence'],samples=samples,native_qualified=False,release_authorized=False)
        return self._action(run)

    def final(self):
        def run():
            if self.member_pending is not None or self.member_sequence!=4:raise ValueError('All original member Metadata steps required')
            observed=self._unchanged()
            return dict(member_metadata_prefix_verified=True,evidence=observed['evidence'],native_qualified=False,release_authorized=False)
        return self._action(run)
