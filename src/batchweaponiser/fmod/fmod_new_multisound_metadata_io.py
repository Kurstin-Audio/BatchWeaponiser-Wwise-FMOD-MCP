"""Original fixed byte layers/policy for one container, not native admission."""
from copy import deepcopy
import time
from batchweaponiser.fmod.fmod_new_track_metadata_io import NewTrackMetadataTracker
from batchweaponiser.fmod.fmod_new_multisound_metadata import verify_new_multisound_metadata
from batchweaponiser.fmod.fmod_source_sync import _hash


class NewMultiSoundMetadataTracker(NewTrackMetadataTracker):
    """Reuse fixed saved/pending/snapshot reader and unchanged 31-sample policy."""
    def prepare_birth(self,*,native_parent=None):
        if 'native_container' not in self.journal.contract:
            return super().prepare_birth(native_parent=native_parent)
        def run():
            if self.prepared or self.observed:raise ValueError('Container Metadata cannot prepare twice')
            if type(native_parent) is not dict or set(native_parent)!={'event_id','track_id','timeline_id'}:
                raise ValueError('Exact original native container parent proof required')
            parent=deepcopy(native_parent);before=self._unchanged();capacity=self._joint_prefix_preflight(before)
            from batchweaponiser.fmod.fmod_native_container_metadata import prepare_native_container_metadata
            physical=prepare_native_container_metadata(before['merged'],self.journal.contract,**parent)
            if parent!=native_parent:raise ValueError('Native container parent changed during preflight')
            self.prepared=True
            result=dict(before_evidence=before['evidence'],native_physical_requirements=physical,native_qualified=False,release_authorized=False)
            if capacity is not None:result['joint_prefix_preflight']=capacity
            return result
        return self._action(run)

    def observe_birth(self,event_id,track_id,timeline_id,records,start,length,modes):
        def run():
            if not self.prepared or self.observed:
                raise ValueError('Original pending container Metadata stage required')
            original=deepcopy((event_id,track_id,timeline_id,records,start,length,modes));policy=self.settlement_policy
            time.sleep(policy['minimum_grace_seconds']);deadline=time.monotonic()+policy['maximum_seconds']
            samples=[];self.settlement_samples.append(samples);stable=0;previous=None;seen=False
            from batchweaponiser.fmod.fmod_settlement_capture import structural_settlement_receipts
            with structural_settlement_receipts(self):
                for index in range(policy['max_samples']):
                    after=self._settlement_read();sample=dict(index=index,evidence=after['evidence']);samples.append(sample)
                    if after['merged']==self.baseline['merged'] and after['pending']==self.baseline['pending']:
                        if seen:raise ValueError('Container Metadata reverted after expected result')
                        stable=0;previous=None
                    else:
                        seen=True;proof=verify_new_multisound_metadata(self.baseline['merged'],after['merged'],*original)
                        sample['comparison']=proof;signature=_hash(after['evidence']['observations'][0])
                        stable=stable+1 if previous==signature else 1;previous=signature
                        if stable>=policy['stable_samples']:
                            if time.monotonic()>=deadline:
                                raise ValueError('Exact container Metadata did not settle within original policy')
                            break
                    if index+1==policy['max_samples'] or time.monotonic()>=deadline:
                        raise ValueError('Exact container Metadata did not settle within original policy')
                    time.sleep(policy['poll_seconds'])
            # Acquisition and known closure remain inside the original window.
            if self._joint_selection() and '_canonical_store' in vars(self.journal) and time.monotonic()>=deadline:
                raise ValueError('Exact container Metadata did not settle within original policy')
            if original!=(event_id,track_id,timeline_id,records,start,length,modes):
                raise ValueError('Original container Metadata arguments changed during observation')
            self.expected=after;self.observed=True
            return dict(comparison=proof,after_evidence=after['evidence'],samples=samples,
                native_qualified=False,release_authorized=False)
        return self._action(run)

    def final(self):
        def run():
            if not self.observed:raise ValueError('Unobserved container Metadata cannot finalize')
            observed=self._unchanged()
            return dict(container_metadata_prefix_verified=True,evidence=observed['evidence'],
                native_qualified=False,full_diffs_verified=False,release_authorized=False)
        return self._action(run)
