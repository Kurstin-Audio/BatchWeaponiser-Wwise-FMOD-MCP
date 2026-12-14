"""Original pre-create layers and recorded birth byte conservation, not permission."""
from copy import deepcopy
from pathlib import PurePosixPath
import time
from batchweaponiser.fmod.fmod_new_playlist_mode_metadata_io import (
    NewPlaylistModeMetadataTracker,read_new_playlist_mode_metadata_layers,new_playlist_mode_settlement_policy)
from batchweaponiser.fmod.fmod_creation_metadata_preservation import verify_creation_metadata_preservation
from batchweaponiser.fmod.fmod_source_sync import _hash


class EventBirthMetadataTracker(NewPlaylistModeMetadataTracker):
    def __init__(self,journal,*,guard,snapshot,_snapshot_storage='directory',_joint_settlement=False):
        super().__init__(journal,{},guard=guard,snapshot=snapshot,_snapshot_storage=_snapshot_storage,_joint_settlement=_joint_settlement)
        if self.baseline['pending'] or self.baseline['pending_directories']:
            raise ValueError('Original clean pending layer required before structural birth')
        self.birth_prepared=False;self.birth_observed=False;self.original_records=None

    def _read(self):
        if self.failed:raise ValueError('Failed birth Metadata tracker cannot resume')
        self.journal._guard()
        if self.journal.failed or _hash(self.settlement_policy)!=self._original_settlement_policy or new_playlist_mode_settlement_policy()!=self.settlement_policy:
            raise ValueError('Original birth serializer policy/journal changed')
        observed=read_new_playlist_mode_metadata_layers(self.journal.contract,guard=self.guard);self.observations.append(observed)
        if self._saved_snapshot()!=self.baseline['saved']:
            raise ValueError('Original pre-birth saved snapshot changed')
        for key in ('saved','saved_directories','project_file_observation'):
            if observed[key]!=self.baseline[key]:raise ValueError('Birth changed saved/project layer')
        self._validate_pending_topology(observed)
        observed=self._retain_observation(observed);self.observations[-1]=observed
        return observed

    def _validate_pending_topology(self,observed):
        """Birth can add recorded files; empty unrecorded directories cannot."""
        allowed=set()
        for filename in observed['pending']:
            for parent in PurePosixPath(filename).parents:
                if str(parent)!='.':allowed.add(str(parent))
        if set(observed['pending_directories'])!=allowed:raise ValueError('Unrecorded empty birth pending directory')

    def prepare_birth(self):
        def run():
            if self.birth_prepared or self.birth_observed:raise ValueError('Original birth Metadata cannot prepare twice')
            before=self._unchanged();capacity=self._joint_prefix_preflight(before);self.birth_prepared=True
            result=dict(before_evidence=deepcopy(before['evidence']),native_qualified=False,release_authorized=False)
            if 'native_birth' in self.journal.contract:
                from batchweaponiser.fmod.fmod_native_creation_metadata import prepare_native_creation_metadata
                result['native_physical_requirements']=prepare_native_creation_metadata(before['merged'],self.journal.contract)
            if capacity is not None:result['joint_prefix_preflight']=capacity
            return result
        return self._action(run)

    def imminent_birth(self):
        def run():
            if not self.birth_prepared or self.birth_observed:raise ValueError('Original unperformed birth Metadata stage required')
            self._unchanged();return True
        return self._action(run)

    def observe_birth(self,created_records):
        def run():
            if not self.birth_prepared or self.birth_observed:raise ValueError('Original pending birth Metadata stage required')
            records=deepcopy(created_records);policy=self.settlement_policy
            time.sleep(policy['minimum_grace_seconds']);deadline=time.monotonic()+policy['maximum_seconds']
            samples=[];self.settlement_samples.append(samples);stable=0;previous=None;seen=False;proof=None
            compared=None
            from batchweaponiser.fmod.fmod_settlement_capture import structural_settlement_receipts
            with structural_settlement_receipts(self):
                for index in range(policy['max_samples']):
                    after=self._settlement_read();sample=dict(index=index,evidence=after['evidence']);samples.append(sample)
                    if after['merged']==self.baseline['merged'] and after['pending']==self.baseline['pending']:
                        if seen:raise ValueError('Birth Metadata reverted after recorded objects visible')
                        stable=0;previous=None
                    else:
                        seen=True
                        arguments=(self.baseline['merged'],after['merged'],records,self.journal.contract)
                        if compared is not None and compared[0]==arguments:
                            # Each sample has already completed a fresh full
                            # disk read and its authority checks. Reuse only
                            # the pure result for exactly equal inputs.
                            proof=deepcopy(compared[1])
                        else:
                            if 'native_birth' in self.journal.contract:
                                from batchweaponiser.fmod.fmod_native_creation_metadata import verify_native_creation_metadata
                                proof=verify_native_creation_metadata(*arguments)
                            else:
                                proof=verify_creation_metadata_preservation(*arguments[:3])
                            if self._saved_workspace is not None:
                                compared=((dict(arguments[0]),dict(arguments[1]),deepcopy(arguments[2]),
                                           deepcopy(arguments[3])),proof)
                        sample['comparison']=proof
                        signature=_hash(after['evidence']['observations'][0]);stable=stable+1 if previous==signature else 1;previous=signature
                        if stable>=policy['stable_samples']:
                            if time.monotonic()>=deadline:
                                raise ValueError('Exact recorded birth Metadata did not settle within bound policy')
                            break
                    if index+1==policy['max_samples'] or time.monotonic()>=deadline:
                        raise ValueError('Exact recorded birth Metadata did not settle within bound policy')
                    time.sleep(policy['poll_seconds'])
            # Acquisition and known closure remain inside the original window.
            if self._joint_selection() and '_canonical_store' in vars(self.journal) and time.monotonic()>=deadline:
                raise ValueError('Exact recorded birth Metadata did not settle within bound policy')
            if records!=created_records:raise ValueError('Original birth creation records changed during observation')
            self.expected=after;self.original_records=records;self.birth_observed=True
            return dict(records=records,comparison=proof,after_evidence=after['evidence'],samples=samples,
                        native_qualified=False,full_creation_qualified=False,release_authorized=False)
        return self._action(run)

    def final(self):
        """Finalize this observed Event prefix, not future mode field work.

        A complete plan can already contain native_mode while its Event factory
        is still running. As with the other structural trackers, require this
        stage's own successful observation and re-read all original byte layers.
        The exact mode tracker keeps its mandatory full creation-prefix proof.
        """
        def run():
            if self.pending is not None:
                raise ValueError('Pending field cannot finalize Metadata')
            if not self.birth_observed:
                raise ValueError('Unobserved Event birth Metadata cannot finalize')
            observation=self._unchanged()
            return dict(metadata_prefix_verified=True,evidence=observation['evidence'],
                native_qualified=False,full_diffs_verified=False,release_authorized=False)
        return self._action(run)
