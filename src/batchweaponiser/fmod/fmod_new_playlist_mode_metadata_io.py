"""Fixed layer/snapshot IO; owning live identity/settlement gates stay separate.

No SDK call, XML edit, Token consumption, Save/Build or project write. Trusted
owner guard only, never caller JSON callbacks. Windows fixed-drive/pinned paths.
"""
from copy import deepcopy
from contextlib import ExitStack
from pathlib import Path
import hashlib
import os
import sys
import time
from batchweaponiser.fmod.fmod_new_playlist_modes import new_playlist_mode_role_digest
from batchweaponiser.fmod.fmod_metadata_semantics import _inventory
from batchweaponiser.fmod.fmod_source_sync import _root,_read_file,_hash
from batchweaponiser.fmod.fmod_event_reference_journal import _pinned_directory
from batchweaponiser.fmod.fmod_exclusive_file import _Windows
from batchweaponiser.fmod.fmod_core import retain_failure_details
from batchweaponiser.fmod.fmod_new_playlist_mode_journal import NewPlaylistModeJournal
from batchweaponiser.fmod.fmod_bounded_source_epoch import readonly_source_boundary
from batchweaponiser.fmod.fmod_private_native_tree import (read_private_native_tree,
    read_private_pinned_content as _original_pinned_content,read_private_handle_content)
from batchweaponiser.fmod.fmod_private_native_tree import _path_root, _path_call

_PATH_IO_ENTRIES = ((_path_root, _path_root.__code__), (_path_call, _path_call.__code__))


def _scoped_root(value, scope):
    if scope is None: return _root(value)
    function, code = _PATH_IO_ENTRIES[0]
    if _path_root is not function or function.__code__ is not code: raise ValueError('Original scoped root entry changed')
    return function(value, scope)


def _scoped_directory(path, scope):
    if scope is None: return _pinned_directory(path)
    function, code = _PATH_IO_ENTRIES[1]
    if _path_call is not function or function.__code__ is not code: raise ValueError('Original scoped directory entry changed')
    return function('directory', scope, path)


def _mode_content_backend():
    # The handle/stat mapping is qualified only for this implementation. Other
    # platforms keep the original proof; a SELECTED read failure never retries.
    if (os.name=='nt' and sys.implementation.name=='cpython' and sys.version_info[:2]==(3,12)
            and sys.byteorder=='little'):
        return read_private_handle_content
    return _original_pinned_content


read_private_pinned_content=_mode_content_backend()


def _join_scan_content(scan,content,*,layer,captured_tree=None):
    """Bind returned bytes to the SAME complete original scan, never a cache.

    The independent scan and content rounds remain. Comparing their two
    streams only with themselves can accept an ABA excursion: scans see A,
    both content rounds see B, final scan again sees A. Require their exact
    membership, size and SHA256 to agree before returning either layer.
    """
    if type(scan) is not dict or type(scan.get('files')) is not dict or type(content) is not dict:
        raise ValueError('Exact complete Metadata scan/content maps required')
    files=scan['files']
    if (any(type(path) is not str or type(raw) is not bytes for path,raw in content.items())
            or any(type(path) is not str or type(row) is not dict
                or type(row.get('size')) is not int or row['size']<0
                or type(row.get('sha256')) is not str for path,row in files.items())):
        raise ValueError('Exact complete Metadata file/byte identities required')
    bytes_differ=(set(files)!=set(content) or any(len(content[path])!=row['size']
            or hashlib.sha256(content[path]).hexdigest()!=row['sha256'] for path,row in files.items()))
    identity_differ=captured_tree is not None and (type(captured_tree) is not dict or captured_tree!=scan)
    if bytes_differ or identity_differ:
        error=ValueError('Complete '+layer+' Metadata '+('bytes differ' if bytes_differ else 'capture identity differs')+' from original scan')
        # Keep the exact complete inputs BEFORE allocating the expanded report.
        # These references are failure-only evidence, not an authority/result
        # cache. A failed diagnostic must not replace the original mismatch.
        error.mode_metadata_scan_content_original_scan=scan
        error.mode_metadata_scan_content_original_content=content
        error.mode_metadata_scan_content_original_tree=captured_tree
        error.mode_metadata_scan_content_layer=layer
        error.mode_metadata_scan_content_diagnostic_complete=False
        error.details={'mode_metadata_scan_content_failure':dict(layer=layer,complete=False,
            bytes_differ=bytes_differ,identity_differ=identity_differ,state_uncertain=True,
            diagnostic_complete=False,complete_raw_inputs_retained_on_exception=True,
            project_writes_performed=False,authoring_authorized=False,native_qualified=False,release_authorized=False)}
        try:
            retain_failure_details(error,mode_metadata_scan_content_failure=dict(layer=layer,
                scan=deepcopy(scan),captured_hex=_encoded(content),captured_tree=deepcopy(captured_tree),complete=False,
                bytes_differ=bytes_differ,identity_differ=identity_differ,state_uncertain=True,
                diagnostic_complete=True,
                project_writes_performed=False,authoring_authorized=False,native_qualified=False,release_authorized=False))
            error.mode_metadata_scan_content_diagnostic_complete=True
        except BaseException as secondary:
            error.mode_metadata_scan_content_diagnostic_error=secondary
        raise error


def _read_mode_layers(project_file,*,_path_scope=None):
    """Original full layer algorithm, private identity-joined IO backend only.

    Same saved/pending scans, three byte passes per content capture, final
    membership/content comparisons, pins and missing-only predicate; now also
    join every returned byte map to the original scan's size/hash/membership.
    No cache,
    skipped source/authority guard, new accepted baseline or portable fallback.
    Shared lifecycle._layers and shared readers stay untouched.
    """
    from batchweaponiser.fmod.fmod_local_unsaved import _pending
    project=_scoped_root(str(Path(project_file).parent),_path_scope)
    def scan(path):
        return (read_private_native_tree(path,capture_content=False) if _path_scope is None else
            read_private_native_tree(path,capture_content=False,_path_scope=_path_scope))['tree']
    def content(path):
        tree={}
        if _path_scope is None: return read_private_pinned_content(path,_tree_evidence=tree),tree
        if read_private_pinned_content is not read_private_handle_content:
            raise ValueError('Scoped Metadata requires the qualified handle backend')
        return read_private_handle_content(path,_path_scope=_path_scope,_tree_evidence=tree),tree
    with _scoped_directory(project,_path_scope),ExitStack() as stack:
        api=_Windows();pinned=set();first=_pending(project,api,stack,pinned)
        saved_scan=scan(project/'Metadata')
        saved,saved_tree=content(project/'Metadata')
        _join_scan_content(saved_scan,saved,layer='saved',captured_tree=saved_tree)
        pending,pending_scan={},None
        if first['exists']:
            path=project/'.unsaved/Metadata';pending_scan=scan(path)
            pending,pending_tree=content(path)
            _join_scan_content(pending_scan,pending,layer='pending',captured_tree=pending_tree)
            if scan(path)!=pending_scan:raise ValueError('Pending Metadata changed during full capture')
        if _pending(project,api,stack,pinned)!=first:
            raise ValueError('Saved/pending Metadata changed between full observations')
        saved_again,saved_again_tree=content(project/'Metadata')
        _join_scan_content(saved_scan,saved_again,layer='saved_confirmation',captured_tree=saved_again_tree)
        if (saved_again!=saved
                or scan(project/'Metadata')!=saved_scan):
            raise ValueError('Saved/pending Metadata changed between full observations')
        directories=[] if pending_scan is None else pending_scan['directories']
    return saved,pending,directories,saved_scan['directories']


def new_playlist_mode_settlement_policy():
    from batchweaponiser.mcp import fmod_apply_tools as apply
    return dict(schema=1,minimum_grace_seconds=apply._POST_WRITE_MIN_SETTLE_SECONDS,
        poll_seconds=apply._POST_WRITE_POLL_SECONDS,maximum_seconds=apply._POST_WRITE_MAX_SECONDS,
        stable_samples=apply._POST_WRITE_STABLE_SAMPLES,max_samples=31,
        native_qualified=False,release_authorized=False)


def _encoded(content):return {path:raw.hex() for path,raw in sorted(content.items())}


def _share_observation_hex_strings(previous,current):
    """Only storage, never a successful observation/file/permission cache.

    Both byte observations already exist independently. Keep every mutable
    container separate; replace only exact str leaves with equal exact str
    leaves. Even a standalone call cannot overwrite a changed current value.
    """
    if type(previous) is not dict or type(current) is not dict:return
    for layer in ('saved_hex','pending_hex'):
        source=previous.get(layer);target=current.get(layer)
        if (type(source) is not dict or type(target) is not dict or source is target
                or any(type(key) is not str for key in source)):
            continue
        for path,value in target.items():
            if type(path) is not str or type(value) is not str:continue
            original=source.get(path)
            if type(original) is str and value==original:target[path]=original


_SHARE_HEX_ENTRY=(_share_observation_hex_strings,_share_observation_hex_strings.__code__)


def read_new_playlist_mode_metadata_layers(contract,*,guard,_path_scope=None):
    """Complete exact project byte layers; no dirty or native qualification."""
    evidence=dict(phase='identity',complete=False,observations=[],native_qualified=False,authoring_admitted=False)
    try:
        if not callable(guard) or new_playlist_mode_role_digest(contract)!=contract['initialization_sha256']:
            raise ValueError('Original contract and fixed owning guard required')
        original=deepcopy(contract);identity=original['source_evidence']['project_identity']
        project_file=Path(identity['project_path'])
        if not project_file.is_absolute() or project_file.suffix.lower()!='.fspro' or '..' in project_file.parts:
            raise ValueError('Original exact absolute fspro path required')
        project=_scoped_root(str(project_file.parent),_path_scope);_Windows().require_fixed_drive(project)
        def gate():
            if contract!=original or guard() is not True:raise ValueError('Original contract/project authority guard changed')
        with _scoped_directory(project,_path_scope),readonly_source_boundary('metadata'):
            gate();project_before=_read_file(project_file,{'bytes':16*1024**2})
            if not project_before['size']:raise ValueError('Original saved fspro file is empty')
            result=None
            for _ in range(2):
                gate();evidence['phase']='layers'
                saved,pending,pending_dirs,saved_dirs=(_read_mode_layers(str(project_file)) if _path_scope is None else
                    _read_mode_layers(str(project_file),_path_scope=_path_scope))
                row=dict(saved_hex=_encoded(saved),pending_hex=_encoded(pending),
                    saved_directories=saved_dirs,pending_directories=pending_dirs)
                evidence['observations'].append(row)
                inventory=_inventory(saved)
                workspace=[item for item in inventory['objects'].values() if item['class']=='Workspace']
                expected=inventory['objects'].get(identity['workspace_id'])
                if (inventory['problems'] or len(workspace)!=1 or expected is None or expected['class']!='Workspace'
                        or expected['file']!='Workspace.xml'
                        or inventory['documents']['Workspace.xml']['order']!=[{'object':identity['workspace_id']}]):
                    raise ValueError('Saved Workspace.xml does not uniquely match original workspace')
                merged={**saved,**pending}
                # Pure local computation only: an exact empty pending map
                # cannot change any saved bytes. Reuse this round's complete
                # parsed inventory, never a disk/permission observation or a
                # prior round's result. A nonempty overlay is always parsed
                # independently, including one containing identical bytes.
                merged_inventory=(inventory if type(pending) is dict and not pending else _inventory(merged))
                if merged_inventory['problems']:raise ValueError('Merged pending Metadata is unreadable; no tombstone/default inference')
                merged_workspaces=[item for item in merged_inventory['objects'].values() if item['class']=='Workspace']
                merged_workspace=merged_inventory['objects'].get(identity['workspace_id'])
                if (len(merged_workspaces)!=1 or not merged_workspace or merged_workspace['class']!='Workspace'
                        or merged_workspace['file']!='Workspace.xml'
                        or merged_inventory['documents']['Workspace.xml']['order']!=[{'object':identity['workspace_id']}]):
                    raise ValueError('Pending Workspace identity differs from original saved project')
                # Only byte layers/evidence are returned. Do not retain these
                # potentially large parsed trees across the next full IO round
                # or a guard callback. Failure paths above retain their locals.
                del inventory,workspace,expected,merged_inventory,merged_workspaces,merged_workspace
                if result is not None and row!=evidence['observations'][0]:
                    raise ValueError('Saved/pending byte layers or directory topology changed')
                if result is not None:
                    share,code=_SHARE_HEX_ENTRY
                    if _share_observation_hex_strings is not share or share.__code__ is not code:
                        raise ValueError('Original immutable observation storage implementation changed')
                    share(evidence['observations'][0],row)
                gate();result=dict(saved=saved,pending=pending,merged=merged,
                    saved_directories=saved_dirs,pending_directories=pending_dirs,
                    project_identity=deepcopy(identity),project_file_observation=project_before)
            evidence['phase']='final_identity'
            if _read_file(project_file,{'bytes':16*1024**2})!=project_before:
                raise ValueError('Original fspro bytes/identity changed during layer capture')
            gate()
        evidence.update(phase='complete',complete=True);result['evidence']=evidence
        result['evidence_sha256']=_hash(evidence);return result
    except BaseException as exc:
        evidence['error']=dict(type=type(exc).__name__,message=str(exc))
        retain_failure_details(exc,mode_metadata_io_failure=evidence)
        raise


def _snapshot_storage_selection(value):
    if type(value) is not str or value not in ('directory','bundle_v1'):
        raise ValueError('Exact private saved snapshot storage required')
    return value


def _read_saved_snapshot(journal,snapshot,storage,files_sha256):
    """Explicit format, no receipt-driven dispatch or old-schema fallback."""
    _snapshot_storage_selection(storage)
    suffix='new-mode' if storage=='directory' else 'bundle-v1'
    expected=journal.directory/('event-reference-metadata-'+suffix)
    if (type(snapshot) is not dict or snapshot.get('path')!=str(expected)
            or snapshot.get('complete_bytes_verified') is not True
            or snapshot.get('files_sha256')!=files_sha256):
        raise ValueError('Original complete saved snapshot bytes/path required')
    if storage=='directory':
        if 'storage' in snapshot or 'bundle_receipt' in snapshot:
            raise ValueError('Original directory snapshot cannot adopt a bundle receipt')
        return read_private_pinned_content(expected)
    fields={'path','files_sha256','complete_bytes_verified','native_qualified','authoring_admitted',
            'storage','bundle_receipt'}
    if (set(snapshot)!=fields or snapshot['storage']!='bundle_v1'
            or snapshot['native_qualified'] is not False or snapshot['authoring_admitted'] is not False):
        raise ValueError('Exact private bundled saved snapshot required')
    from batchweaponiser.fmod.fmod_private_metadata_bundle import read_metadata_bundle
    return read_metadata_bundle(journal,snapshot['bundle_receipt'])


def _snapshot_saved_metadata(journal,observation,*,guard,_storage='directory'):
    """Exclusive full saved snapshot in original disjoint managed plan state."""
    _snapshot_storage_selection(_storage)
    if type(journal) is not NewPlaylistModeJournal or journal.failed or not callable(guard):
        raise ValueError('Original journal/guard required for snapshot')
    evidence=observation.get('evidence',{})
    if (type(evidence) is not dict or 'schema' in evidence or 'independent_observations' in evidence
            or evidence.get('complete') is not True or observation.get('evidence_sha256')!=_hash(evidence)
            or observation.get('project_identity')!=journal.contract['source_evidence']['project_identity']
            or len(evidence.get('observations',[]))!=2
            or _encoded(observation['saved'])!=evidence['observations'][0]['saved_hex']):
        raise ValueError('Original complete byte observation required; no caller snapshot adoption')
    from batchweaponiser.mcp.fmod_event_reference_lifecycle import _snapshot_content
    def current():
        observed=read_new_playlist_mode_metadata_layers(journal.contract,guard=guard)
        for key in ('saved','pending','saved_directories','pending_directories','project_file_observation'):
            if observed[key]!=observation[key]:
                raise ValueError('Original saved/pending project state changed before snapshot handoff')
    journal._guard()
    if guard() is not True:raise ValueError('Original project guard unavailable before snapshot')
    current()
    if _storage=='directory':
        destination=_snapshot_content(journal.directory,'new-mode',observation['saved'])
        result=dict(path=str(destination),files_sha256=_hash(_encoded(observation['saved'])),
            complete_bytes_verified=True,native_qualified=False,authoring_admitted=False)
    else:
        from batchweaponiser.fmod.fmod_private_metadata_bundle import write_metadata_bundle
        receipt=write_metadata_bundle(journal,observation['saved'])
        result=dict(path=receipt['path'],files_sha256=_hash(_encoded(observation['saved'])),
            complete_bytes_verified=True,native_qualified=False,authoring_admitted=False,
            storage='bundle_v1',bundle_receipt=receipt)
    if _read_saved_snapshot(journal,result,_storage,result['files_sha256'])!=observation['saved']:
        raise ValueError('Original complete saved snapshot differs after readback')
    current()
    journal._guard()
    if guard() is not True:raise ValueError('Original project guard changed after snapshot')
    return result


def snapshot_new_playlist_mode_saved_metadata(journal,observation,*,guard,_storage='directory'):
    """Keep partial state evidence and original errors, never delete/retry."""
    try:return _snapshot_saved_metadata(journal,observation,guard=guard,_storage=_storage)
    except BaseException as exc:
        suffix='bundle-v1' if type(_storage) is str and _storage=='bundle_v1' else 'new-mode'
        path=journal.directory/('event-reference-metadata-'+suffix) if type(journal) is NewPlaylistModeJournal else None
        secondary=None
        try:exists=path.exists() if path is not None else None
        except BaseException as observation_error:
            exists=None;secondary=observation_error
            exc.mode_metadata_snapshot_secondary_error=observation_error
        retain_failure_details(exc,mode_metadata_snapshot_failure=dict(
            path=str(path) if path is not None else None,partial_snapshot_exists=exists,
            state_writes_may_have_applied=exists is not False,project_writes_performed=False,
            native_qualified=False,authoring_admitted=False,original_error_retained=True,
            secondary_error=None if secondary is None else dict(type=type(secondary).__name__,message=str(secondary))))
        raise


class NewPlaylistModeMetadataTracker:
    """Actual byte prefixes under an owning guard, not native timing/authority."""
    def __init__(self,journal,owned,*,guard,snapshot,_snapshot_storage='directory',_joint_settlement=False):
        storage=_snapshot_storage_selection(_snapshot_storage)
        if type(_joint_settlement) is not bool or _joint_settlement and storage!='bundle_v1':
            raise ValueError('Explicit joint settlement with bundle snapshot required')
        if _joint_settlement:
            from batchweaponiser.fmod.fmod_settlement_capture import _tracker_predicate
            _tracker_predicate(self)
        self._joint_settlement=_joint_settlement;self._joint_settlement_binding=(_joint_settlement,)
        if type(journal) is not NewPlaylistModeJournal or journal.failed or not callable(guard):
            raise ValueError('Original journal/owning guard required')
        self.journal=journal;self.owned=deepcopy(owned);self.guard=guard;self.failed=False
        self.pending=None;self.last_sequence=-1;self.observations=[];self.raw_errors=[]
        self.creation_preservation=None;self._creation_records=None;self._creation_binding=None
        self._creation_bound=False;self._creation_receipt=None
        self.settlement_policy=new_playlist_mode_settlement_policy()
        self.settlement_samples=[]
        self._original_settlement_policy=_hash(self.settlement_policy)
        self.baseline=read_new_playlist_mode_metadata_layers(journal.contract,guard=guard)
        saved_hash=_hash(_encoded(self.baseline['saved']))
        if _read_saved_snapshot(journal,snapshot,storage,saved_hash)!=self.baseline['saved']:
            raise ValueError('Original complete saved snapshot bytes/path required')
        self._snapshot=deepcopy(snapshot)
        self._snapshot_binding=(storage,_hash(self._snapshot),saved_hash)
        self.baseline=self._retain_observation(self.baseline)
        self.expected=deepcopy(self.baseline)
        self._saved_workspace=None
        if _joint_settlement and len(self.baseline['saved'])>=128:
            from batchweaponiser.fmod.fmod_settlement_capture import _SavedWorkspace
            self._saved_workspace=_SavedWorkspace(self.baseline['saved'],self.baseline['project_identity']['workspace_id'])
        self._original_saved_workspace=self._saved_workspace

    def _retain_observation(self, observation):
        # Bundle factoring is only selected by the sealed, canonical joint
        # composition. Small and legacy evidence keeps its existing shape.
        if (self._joint_selection() and '_canonical_store' in vars(self.journal)
                and sum(map(len, observation['saved'].values())) >= 1024 * 1024):
            from batchweaponiser.fmod.fmod_saved_metadata_evidence import factor_saved_evidence
            factored=factor_saved_evidence(observation, self._snapshot)
            original=self.baseline['saved']
            if original!=observation['saved']:
                raise ValueError('Cannot retain a different original saved Metadata layer')
            # The fresh read and comparison have finished. Retain equal
            # immutable byte strings once, with independent layer maps.
            saved=dict(original)
            return {**factored,'saved':saved,'merged':{**saved,**observation['pending']}}
        return observation

    def _saved_snapshot(self):
        binding=self._snapshot_binding
        if (type(binding) is not tuple or len(binding)!=3 or _hash(self._snapshot)!=binding[1]):
            raise ValueError('Original saved snapshot selection/receipt changed')
        return _read_saved_snapshot(self.journal,self._snapshot,binding[0],binding[2])

    def _joint_selection(self):
        binding=self._joint_settlement_binding
        if (type(binding) is not tuple or len(binding)!=1 or type(binding[0]) is not bool
                or self._joint_settlement is not binding[0]):
            raise ValueError('Original joint settlement selection changed')
        return binding[0]

    def _settlement_read(self):
        if not self._joint_selection():return self._read()
        if (self.failed or self.journal.failed or _hash(self.settlement_policy)!=self._original_settlement_policy
                or new_playlist_mode_settlement_policy()!=self.settlement_policy):
            raise ValueError('Original Metadata journal/serializer policy changed')
        from batchweaponiser.fmod.fmod_settlement_capture import capture_settlement_sample
        observation=capture_settlement_sample(self)
        self.observations.append(observation)
        factored=self._retain_observation(observation)
        self.observations[-1]=factored
        return factored

    def _joint_prefix_preflight(self,before):
        """Existing evidence only, NOT unknown birth growth/SDK admission.

        Original record/value/content limits still apply after every capture.
        This private candidate cannot claim whole-owner capacity qualification.
        """
        if not self._joint_selection():return None
        sample=self._settlement_read()
        from batchweaponiser.fmod.fmod_new_playlist_mode_capacity import planned_joint_prefix_evidence_capacity
        capacity=planned_joint_prefix_evidence_capacity(before,sample,self.settlement_policy)
        if not capacity['known_existing_prefix_fits']:
            raise ValueError('Known joint prefix evidence cannot fit original record limits')
        return dict(before_evidence=deepcopy(sample['evidence']),**capacity)

    def _read(self):
        function, code = _SCOPED_READ_ENTRY
        if NewPlaylistModeMetadataTracker._read_in_path_scope is not function or function.__code__ is not code:
            raise ValueError('Original scoped Metadata reader implementation changed')
        return function(self,None)

    def _read_in_path_scope(self,_path_scope):
        if _path_scope is not None:
            _path_call('bind',_path_scope)
            _path_scope.claim(self)
        if self.failed:raise ValueError('Failed Metadata tracker cannot resume')
        self.journal._guard()
        if self.journal.failed or _hash(self.settlement_policy)!=self._original_settlement_policy or new_playlist_mode_settlement_policy()!=self.settlement_policy:
            raise ValueError('Original Metadata journal/serializer policy changed')
        observation=(read_new_playlist_mode_metadata_layers(self.journal.contract,guard=self.guard) if _path_scope is None else
            read_new_playlist_mode_metadata_layers(self.journal.contract,guard=self.guard,_path_scope=_path_scope))
        self.observations.append(observation)
        if _path_scope is not None: _path_scope.release_project()
        if self._saved_snapshot()!=self.baseline['saved']:
            raise ValueError('Original saved snapshot bytes changed')
        for key in ('saved','saved_directories','project_file_observation'):
            if observation[key]!=self.baseline[key]:raise ValueError('Original saved Metadata/project identity changed')
        self._validate_pending_topology(observation)
        # Storage only AFTER every original fresh read and full comparison.
        # These histories already remain alive; no pool, authority result or
        # mutable container is reused, including across successive samples.
        share,code=_SHARE_HEX_ENTRY
        if _share_observation_hex_strings is not share or share.__code__ is not code:
            raise ValueError('Original immutable observation storage implementation changed')
        for previous in (self.baseline,self.expected):
            for row in observation['evidence']['observations']:
                share(previous['evidence']['observations'][0],row)
        observation=self._retain_observation(observation)
        self.observations[-1]=observation
        return observation

    def _validate_pending_topology(self,observation):
        """Membership only; full byte/field semantics remain with each stage."""
        for key in ('pending_directories',):
            if observation[key]!=self.expected[key]:raise ValueError('Original pending Metadata topology changed')
        if set(observation['pending'])!=set(self.expected['pending']):
            raise ValueError('Original pending Metadata file membership changed')

    def _action(self,function):
        if self.failed:raise ValueError('Failed Metadata tracker cannot resume')
        try:
            with readonly_source_boundary('metadata'):
                return function()
        except BaseException as exc:
            self.failed=True;self.raw_errors.append(exc)
            retain_failure_details(exc,mode_metadata_tracker_failure=dict(
                complete_observations=[row['evidence'] for row in self.observations],
                settlement_samples=deepcopy(self.settlement_samples),
                native_qualified=False,authoring_admitted=False,release_authorized=False))
            exc.mode_metadata_tracker=self;raise

    def _unchanged(self):
        observation=self._read()
        if observation['merged']!=self.expected['merged'] or observation['pending']!=self.expected['pending']:
            raise ValueError('Original Metadata prefix changed outside the expected field stage')
        return observation

    def bind_creation_preservation(self,created_records):
        """Bind existing-byte conservation, not caller records as SDK ownership."""
        def run():
            if (self._creation_bound or any(value is not None for value in (self.creation_preservation,self._creation_records,self._creation_binding,self._creation_receipt))
                    or self.pending is not None or self.last_sequence!=-1):
                raise ValueError('Creation preservation must bind once before any mode field')
            self._unchanged()
            from batchweaponiser.fmod.fmod_creation_metadata_preservation import verify_creation_metadata_preservation
            proof=verify_creation_metadata_preservation(self.baseline['saved'],self.baseline['merged'],created_records)
            self._creation_records=deepcopy(created_records);self.creation_preservation=deepcopy(proof)
            record=dict(records=deepcopy(self._creation_records),proof=deepcopy(proof),before_evidence=deepcopy(self.baseline['evidence']))
            self._creation_binding=_hash(record);self._creation_bound=True
            receipt=self.journal.append('creation_preservation',record)
            self.journal.verify(receipt,stage='creation_preservation',value=record)
            self._creation_receipt=deepcopy(receipt)
            self._unchanged()
            return deepcopy(proof)
        return self._action(run)

    def bind_native_creation_preservation(self,created_records,birth_records):
        """Original snapshot/receipts, with the explicit native append proof.

        Records account for bytes only. The native owner must separately bind
        every record to its actual SDK result and original journal lineage.
        """
        def run():
            from batchweaponiser.fmod.fmod_native_mode_contract import validate_native_mode_contract
            validate_native_mode_contract(self.journal.contract.get('native_mode'),self.journal.contract)
            if (self._creation_bound or any(value is not None for value in (self.creation_preservation,self._creation_records,self._creation_binding,self._creation_receipt))
                    or self.pending is not None or self.last_sequence!=-1):
                raise ValueError('Native creation preservation must bind once before any mode field')
            self._unchanged()
            from batchweaponiser.fmod.fmod_native_creation_metadata import verify_native_creation_prefix_metadata
            proof=verify_native_creation_prefix_metadata(self.baseline['saved'],self.baseline['merged'],
                created_records,birth_records,self.journal.contract)
            self._creation_records=deepcopy(created_records);self.creation_preservation=deepcopy(proof)
            record=dict(records=deepcopy(self._creation_records),proof=deepcopy(proof),before_evidence=deepcopy(self.baseline['evidence']))
            self._creation_binding=_hash(record);self._creation_bound=True
            receipt=self.journal.append('creation_preservation',record)
            self.journal.verify(receipt,stage='creation_preservation',value=record)
            self._creation_receipt=deepcopy(receipt)
            self._unchanged()
            return deepcopy(proof)
        return self._action(run)

    def _verify_creation_preservation(self):
        """Fresh original comparison and receipt, never a cached acceptance."""
        if 'native_mode' in self.journal.contract:
            from batchweaponiser.fmod.fmod_native_mode_contract import validate_native_mode_contract
            from batchweaponiser.fmod.fmod_native_creation_metadata import verify_native_creation_prefix_metadata
            validate_native_mode_contract(self.journal.contract['native_mode'],self.journal.contract)
            if (type(self.creation_preservation) is not dict
                    or self.creation_preservation.get('kind')!='native_creation_prefix_physical_delta_v1'):
                raise ValueError('Native mode requires its original full creation-prefix preservation binding')
            proof=verify_native_creation_prefix_metadata(self.baseline['saved'],self.baseline['merged'],
                self._creation_records,self.creation_preservation.get('native_birth_records'),self.journal.contract)
        else:
            from batchweaponiser.fmod.fmod_creation_metadata_preservation import verify_creation_metadata_preservation
            proof=verify_creation_metadata_preservation(self.baseline['saved'],self.baseline['merged'],self._creation_records)
        record=dict(records=deepcopy(self._creation_records),proof=deepcopy(proof),before_evidence=deepcopy(self.baseline['evidence']))
        if not self._creation_bound or _hash(record)!=self._creation_binding or proof!=self.creation_preservation:
            raise ValueError('Original creation preservation binding changed')
        self.journal.verify(self._creation_receipt,stage='creation_preservation',value=record)
        return True

    def prepare(self,entry):
        def run():
            if self.pending is not None or type(entry.get('sequence')) is not int or entry['sequence']<=self.last_sequence:
                raise ValueError('Exact ordered unprepared field stage required')
            before=self._unchanged()
            if ('native_mode' in self.journal.contract or self._creation_bound
                    or any(value is not None for value in (self.creation_preservation,self._creation_records,self._creation_binding,self._creation_receipt))):
                self._verify_creation_preservation()
            from batchweaponiser.fmod.fmod_new_playlist_mode_metadata import prepare_new_playlist_mode_metadata
            template=prepare_new_playlist_mode_metadata(self.journal.contract,self.owned,before['merged'],entry)
            from batchweaponiser.fmod.fmod_new_playlist_mode_capacity import planned_new_mode_metadata_capacity
            if self._joint_selection():
                # Fresh selected evidence BEFORE any setter, not an assumed
                # smaller schema. Preserve the original admission estimate and
                # add the complete new proof plus identity-growth allowance.
                capacity=planned_new_mode_metadata_capacity(before,template,self.settlement_policy,
                    joint_observation=self._settlement_read())
            else:capacity=planned_new_mode_metadata_capacity(before,template,self.settlement_policy)
            if not capacity['known_components_fit']:
                error=ValueError('Known complete Metadata success evidence exceeds existing publication/parser limits; no setter permitted')
                error.details={'mode_metadata_capacity':capacity}
                raise error
            self.pending=(deepcopy(entry),template,before)
            return dict(template=template,before_evidence=before['evidence'],capacity=capacity,native_qualified=False,release_authorized=False)
        return self._action(run)

    def imminent(self):
        def run():
            if self.pending is None:raise ValueError('Prepared exact Metadata field stage required')
            if 'native_mode' in self.journal.contract:self._verify_creation_preservation()
            self._unchanged();return True
        return self._action(run)

    def observe(self,written):
        def run():
            if self.pending is None:raise ValueError('Original pending Metadata stage missing')
            entry,template,before=self.pending;expected=deepcopy(entry);expected.update(attempted=True,completed=True)
            if written!=expected:raise ValueError('Original completed field journal changed')
            from batchweaponiser.fmod.fmod_new_playlist_mode_metadata import verify_new_playlist_mode_metadata
            policy=self.settlement_policy;time.sleep(policy['minimum_grace_seconds'])
            deadline=time.monotonic()+policy['maximum_seconds'];stable=0;previous=None;report=None;after=None
            samples=[];self.settlement_samples.append(samples);seen_after=False
            from batchweaponiser.fmod.fmod_settlement_capture import structural_settlement_receipts
            with structural_settlement_receipts(self):
                for index in range(policy['max_samples']):
                    after=self._settlement_read();sample=dict(index=index,evidence=after['evidence'],expected_field_visible=False)
                    samples.append(sample)
                    if after['merged']==before['merged'] and after['pending']==before['pending']:
                        if seen_after:raise ValueError('Observed mode Metadata reverted after the expected field was visible')
                        stable=0;previous=None
                    else:
                        seen_after=True
                        report=verify_new_playlist_mode_metadata(template,self.journal.contract,self.owned,before['merged'],after['merged'],entry)
                        sample['comparison']=report;sample['expected_field_visible']=True
                        signature=_hash(after['evidence']['observations'][0])
                        stable=stable+1 if previous==signature else 1;previous=signature
                        if stable>=policy['stable_samples']:
                            if time.monotonic()>=deadline:
                                raise ValueError('Exact authorized Metadata field did not settle within original time/sample policy')
                            break
                    if index+1==policy['max_samples'] or time.monotonic()>=deadline:
                        raise ValueError('Exact authorized Metadata field did not settle within original time/sample policy')
                    time.sleep(policy['poll_seconds'])
            # Acquisition and known closure remain inside the original window.
            if self._joint_selection() and '_canonical_store' in vars(self.journal) and time.monotonic()>=deadline:
                raise ValueError('Exact authorized Metadata field did not settle within original time/sample policy')
            self.expected=after;self.last_sequence=entry['sequence'];self.pending=None
            return dict(comparison=report,after_evidence=after['evidence'],settlement_policy=deepcopy(policy),
                samples=samples,stable_samples=stable,native_qualified=False,release_authorized=False)
        return self._action(run)

    def final(self):
        def run():
            if self.pending is not None:raise ValueError('Pending field cannot finalize Metadata')
            observation=self._unchanged()
            if 'native_mode' in self.journal.contract:self._verify_creation_preservation()
            return dict(metadata_prefix_verified=True,evidence=observation['evidence'],
                native_qualified=False,full_diffs_verified=False,release_authorized=False)
        return self._action(run)


_SCOPED_READ_ENTRY = (NewPlaylistModeMetadataTracker._read_in_path_scope, NewPlaylistModeMetadataTracker._read_in_path_scope.__code__)
