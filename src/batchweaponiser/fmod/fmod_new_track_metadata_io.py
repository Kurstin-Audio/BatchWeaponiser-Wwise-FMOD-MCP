"""Actual original byte layers for one private Track birth, not native admission."""
from copy import deepcopy
from pathlib import PurePosixPath
import time
from batchweaponiser.fmod.fmod_new_playlist_mode_metadata_io import (
    NewPlaylistModeMetadataTracker, read_new_playlist_mode_metadata_layers, new_playlist_mode_settlement_policy)
from batchweaponiser.fmod.fmod_new_track_metadata import verify_new_track_metadata
from batchweaponiser.fmod.fmod_source_sync import _hash


class NewTrackMetadataTracker(NewPlaylistModeMetadataTracker):
    def __init__(self, journal, *, guard, snapshot, _snapshot_storage='directory',_joint_settlement=False):
        super().__init__(journal, {}, guard=guard, snapshot=snapshot,_snapshot_storage=_snapshot_storage,_joint_settlement=_joint_settlement)
        self.prepared = False; self.observed = False

    def _read(self):
        if self.failed:
            raise ValueError('Failed Track Metadata tracker cannot resume')
        self.journal._guard()
        if (self.journal.failed or _hash(self.settlement_policy) != self._original_settlement_policy
                or new_playlist_mode_settlement_policy() != self.settlement_policy):
            raise ValueError('Original Track Metadata journal/policy changed')
        observed = read_new_playlist_mode_metadata_layers(self.journal.contract, guard=self.guard)
        self.observations.append(observed)
        if self._saved_snapshot() != self.baseline['saved']:
            raise ValueError('Original Track saved snapshot changed')
        for key in ('saved', 'saved_directories', 'project_file_observation'):
            if observed[key] != self.baseline[key]:
                raise ValueError('Track changed original saved/project layer')
        self._validate_pending_topology(observed)
        # Storage only, after every fresh read and original comparison. The
        # Mode reader already does this; structural subclasses override _read
        # and otherwise retain duplicate immutable hex strings for every sample.
        from batchweaponiser.fmod import fmod_new_playlist_mode_metadata_io as mode_io
        share, code = mode_io._SHARE_HEX_ENTRY
        if mode_io._share_observation_hex_strings is not share or share.__code__ is not code:
            raise ValueError('Original immutable observation storage implementation changed')
        for previous in (self.baseline, self.expected):
            for row in observed['evidence']['observations']:
                share(previous['evidence']['observations'][0], row)
        observed = self._retain_observation(observed)
        self.observations[-1] = observed
        return observed

    def _validate_pending_topology(self,observed):
        """Preserve prior files/directories; growth must be file ancestors."""
        if not set(self.expected['pending']) <= set(observed['pending']):
            raise ValueError('Track removed an original pending file')
        dirs = set(self.expected['pending_directories'])
        for filename in observed['pending']:
            dirs.update(str(p) for p in PurePosixPath(filename).parents if str(p) != '.')
        if set(observed['pending_directories']) != dirs:
            raise ValueError('Track pending directory topology changed beyond file ancestors')

    def prepare_birth(self, *, native_parent=None):
        def run():
            if self.prepared or self.observed:
                raise ValueError('Track Metadata cannot prepare twice')
            before = self._unchanged(); capacity=self._joint_prefix_preflight(before); self.prepared = True
            result=dict(before_evidence=before['evidence'], native_qualified=False, release_authorized=False)
            if 'native_track' in self.journal.contract:
                from batchweaponiser.fmod.fmod_native_track_metadata import prepare_native_track_metadata
                if type(native_parent) is not dict or set(native_parent)!={'event_id','output_id'}:
                    raise ValueError('Original native Track parent/output proof required')
                result['native_physical_requirements']=prepare_native_track_metadata(before['merged'],
                    self.journal.contract,**deepcopy(native_parent))
            elif native_parent is not None:
                raise ValueError('Native Track parent cannot enter legacy Metadata path')
            if capacity is not None:result['joint_prefix_preflight']=capacity
            return result
        return self._action(run)

    def imminent_birth(self):
        def run():
            if not self.prepared or self.observed:
                raise ValueError('Original prepared Track Metadata stage required')
            self._unchanged(); return True
        return self._action(run)

    def observe_birth(self, event_id, records, name, *, native_parent=None):
        def run():
            if not self.prepared or self.observed:
                raise ValueError('Original pending Track Metadata stage required')
            original = deepcopy((event_id, records, name)); parent = deepcopy(native_parent); policy = self.settlement_policy
            if 'native_track' in self.journal.contract:
                if (type(parent) is not dict or set(parent)!={'event_id','output_id'} or parent['event_id']!=event_id
                        or name!=next(op for op in self.journal.contract['creation_plan']['operations']
                            if 'op:'+op['id']==self.journal.contract['target_roles']['track'])['data']['name']):
                    raise ValueError('Exact original native Track parent and planned name required')
            elif parent is not None:raise ValueError('Native Track parent cannot enter legacy Metadata path')
            time.sleep(policy['minimum_grace_seconds']); deadline = time.monotonic() + policy['maximum_seconds']
            samples = []; self.settlement_samples.append(samples)
            stable = 0; previous = None; seen = False
            from batchweaponiser.fmod.fmod_settlement_capture import structural_settlement_receipts
            with structural_settlement_receipts(self):
                for index in range(policy['max_samples']):
                    after = self._settlement_read(); sample = dict(index=index, evidence=after['evidence']); samples.append(sample)
                    if after['merged'] == self.baseline['merged'] and after['pending'] == self.baseline['pending']:
                        if seen:
                            raise ValueError('Track Metadata reverted after expected result')
                        stable = 0; previous = None
                    else:
                        seen = True
                        if 'native_track' in self.journal.contract:
                            from batchweaponiser.fmod.fmod_native_track_metadata import verify_native_track_metadata
                            proof=verify_native_track_metadata(self.baseline['merged'],after['merged'],records,
                                self.journal.contract,**parent)
                        else:proof = verify_new_track_metadata(self.baseline['merged'], after['merged'], *original)
                        sample['comparison'] = proof; signature = _hash(after['evidence']['observations'][0])
                        stable = stable + 1 if previous == signature else 1; previous = signature
                        if stable >= policy['stable_samples']:
                            if time.monotonic() >= deadline:
                                raise ValueError('Exact Track Metadata did not settle within original policy')
                            break
                    if index + 1 == policy['max_samples'] or time.monotonic() >= deadline:
                        raise ValueError('Exact Track Metadata did not settle within original policy')
                    time.sleep(policy['poll_seconds'])
            # Acquisition and known closure remain inside the original window.
            if self._joint_selection() and '_canonical_store' in vars(self.journal) and time.monotonic()>=deadline:
                raise ValueError('Exact Track Metadata did not settle within original policy')
            if original != (event_id, records, name) or parent!=native_parent:
                raise ValueError('Original Track Metadata records changed during observation')
            self.expected = after; self.observed = True
            return dict(comparison=proof, after_evidence=after['evidence'], samples=samples,
                native_qualified=False, release_authorized=False)
        return self._action(run)

    def final(self):
        def run():
            if not self.observed:
                raise ValueError('Unobserved Track Metadata cannot finalize')
            observation = self._unchanged()
            return dict(track_metadata_prefix_verified=True, evidence=observation['evidence'],
                native_qualified=False, full_diffs_verified=False, release_authorized=False)
        return self._action(run)
