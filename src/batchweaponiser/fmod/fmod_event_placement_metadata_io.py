"""Actual layer tracking for placement; no native/public execution admission."""
from copy import deepcopy
from pathlib import PurePosixPath
import time
from batchweaponiser.fmod.fmod_new_playlist_mode_metadata_io import (
    NewPlaylistModeMetadataTracker,read_new_playlist_mode_metadata_layers,new_playlist_mode_settlement_policy)
from batchweaponiser.fmod.fmod_event_placement_metadata import verify_event_placement_metadata
from batchweaponiser.fmod.fmod_metadata_semantics import _inventory
from batchweaponiser.fmod.fmod_source_sync import _hash


class EventPlacementMetadataTracker(NewPlaylistModeMetadataTracker):
    def __init__(self,journal,*,guard,snapshot,_snapshot_storage='directory',_joint_settlement=False):
        super().__init__(journal,{},guard=guard,snapshot=snapshot,_snapshot_storage=_snapshot_storage,_joint_settlement=_joint_settlement)

    def _read(self):
        if self.failed:raise ValueError('Failed placement Metadata tracker cannot resume')
        self.journal._guard()
        if self.journal.failed or _hash(self.settlement_policy)!=self._original_settlement_policy or self.settlement_policy!=new_playlist_mode_settlement_policy():
            raise ValueError('Original placement Metadata policy/journal changed')
        observed=read_new_playlist_mode_metadata_layers(self.journal.contract,guard=self.guard);self.observations.append(observed)
        if self._saved_snapshot()!=self.baseline['saved']:
            raise ValueError('Original placement saved snapshot changed')
        for key in ('saved','saved_directories','project_file_observation'):
            if observed[key]!=self.baseline[key]:raise ValueError('Original placement saved/project layer changed')
        self._validate_pending_topology(observed)
        observed=self._retain_observation(observed);self.observations[-1]=observed
        return observed

    def _validate_pending_topology(self,observed):
        """Only this prepared placement may add its exact declared files."""
        allowed=set(self.expected['pending'])
        dirs=set(self.expected['pending_directories'])
        if self.pending is not None:
            for filename in self.pending[1]:
                allowed.add(filename)
                for parent in PurePosixPath(filename).parents:
                    if str(parent)!='.':dirs.add(str(parent))
        if not set(self.expected['pending'])<=set(observed['pending']) or not set(observed['pending'])<=allowed:
            raise ValueError('Unreviewed pending placement file membership')
        if not set(self.expected['pending_directories'])<=set(observed['pending_directories']) or not set(observed['pending_directories'])<=dirs:
            raise ValueError('Unreviewed pending placement directory topology')

    def prepare(self,entry):
        def run():
            if self.pending is not None or type(entry.get('sequence')) is not int or entry['sequence']!=self.last_sequence+1:
                raise ValueError('Original ordered placement field required')
            before=self._unchanged();capacity=self._joint_prefix_preflight(before);inventory=_inventory(before['merged'])
            ids=[entry['event_id']]+([entry['parent_id']] if entry['field']=='folder' else [])
            files=[inventory['objects'][identifier]['file'] for identifier in ids]
            self.pending=(deepcopy(entry),files,before)
            result=dict(before_evidence=before['evidence'],entry=deepcopy(entry),native_qualified=False,release_authorized=False)
            if capacity is not None:result['joint_prefix_preflight']=capacity
            return result
        return self._action(run)

    def observe(self,entry):
        def run():
            if self.pending is None or entry!=self.pending[0]:raise ValueError('Original prepared placement Metadata entry changed')
            original,_,before=self.pending;policy=self.settlement_policy
            time.sleep(policy['minimum_grace_seconds']);deadline=time.monotonic()+policy['maximum_seconds']
            samples=[];self.settlement_samples.append(samples);stable=0;previous=None;seen=False;proof=None
            from batchweaponiser.fmod.fmod_settlement_capture import structural_settlement_receipts
            with structural_settlement_receipts(self):
                for index in range(policy['max_samples']):
                    after=self._settlement_read();sample=dict(index=index,evidence=after['evidence']);samples.append(sample)
                    if after['pending']==before['pending'] and after['merged']==before['merged']:
                        if seen:raise ValueError('Placement Metadata reverted after expected result')
                        stable=0;previous=None
                    else:
                        seen=True;proof=verify_event_placement_metadata(before['merged'],after['merged'],original);sample['comparison']=proof
                        signature=_hash(after['evidence']['observations'][0]);stable=stable+1 if signature==previous else 1;previous=signature
                        if stable>=policy['stable_samples']:
                            if time.monotonic()>=deadline:
                                raise ValueError('Exact placement Metadata did not settle within bound policy')
                            break
                    if index+1==policy['max_samples'] or time.monotonic()>=deadline:
                        raise ValueError('Exact placement Metadata did not settle within bound policy')
                    time.sleep(policy['poll_seconds'])
            # Acquisition and known closure remain inside the original window.
            if self._joint_selection() and '_canonical_store' in vars(self.journal) and time.monotonic()>=deadline:
                raise ValueError('Exact placement Metadata did not settle within bound policy')
            self.expected=after;self.pending=None;self.last_sequence=original['sequence']
            return dict(comparison=proof,after_evidence=after['evidence'],samples=samples,stable_samples=stable,
                        native_qualified=False,release_authorized=False)
        return self._action(run)
