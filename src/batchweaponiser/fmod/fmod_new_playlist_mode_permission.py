"""Original consumed Apply permission guard, NOT a complete native mode owner.

No Token mint/spend, SDK/project call, lease release or public admission here.
Live process/project/dirty/Metadata/prefix/capacity gates remain independent.
"""
from copy import deepcopy
import os
from pathlib import Path
import re
from batchweaponiser.fmod.fmod_new_playlist_modes import new_playlist_mode_role_digest
from batchweaponiser.fmod.fmod_playlist_modes import new_playlist_mode_source_digest
if os.name=='nt':
    from batchweaponiser.fmod.fmod_private_source_batch import read_batch_source as packaged_source_manifest
else:
    # Preserve portable source-only planning; actual native state/lease gates
    # remain Windows-only. Never fall back after a native read has started.
    from batchweaponiser.fmod.fmod_source_manifest import packaged_source_manifest
from batchweaponiser.fmod.fmod_source_sync import _read_file
from batchweaponiser.fmod.fmod_scalars import _json
from batchweaponiser.fmod.fmod_state import ProjectMutationLease,ConfirmToken,TokenStore,canonical_plan_hash,scope_digest
from batchweaponiser.fmod.fmod_new_playlist_mode_journal import NewPlaylistModeJournal
from batchweaponiser.fmod.fmod_core import retain_failure_details
from batchweaponiser.fmod.fmod_permission_audit import PermissionAudit
from batchweaponiser.fmod import fmod_bounded_source_epoch as bounded_sources
from batchweaponiser.fmod import fmod_source_origin as source_origin

_SOURCE_READ_ENTRY=bounded_sources.read_permission_sources,bounded_sources.read_permission_sources.__code__
_ORIGIN_READ_ENTRY=source_origin.read_execution_sources,source_origin.read_execution_sources.__code__


def bind_new_playlist_mode_execution(prefix,contract,*,_receipt_storage='v1'):
    """Extend existing Apply preimage; no token/state writes or execution grant."""
    if type(_receipt_storage) is not str or _receipt_storage not in ('v1','canonical_v2'):
        raise ValueError('Exact private receipt storage selection required')
    result=deepcopy(prefix);reviewed=deepcopy(contract)
    if (type(prefix) is not dict or type(contract) is not dict or prefix.get('target')!='fmod'
            or prefix.get('action')!='apply' or 'new_playlist_mode_execution' in prefix
            or contract.get('kind')!='planned_new_playlist_mode_roles'
            or new_playlist_mode_role_digest(reviewed)!=reviewed.get('initialization_sha256')
            or new_playlist_mode_source_digest(reviewed['source_evidence'])!=reviewed['source_evidence'].get('source_sha256')):
        raise ValueError('Original Apply prefix and independently verified mode/source contract required')
    if any(_json(prefix.get(key))!=_json(value) for key,value in reviewed['creation_plan'].items()):
        raise ValueError('Original creation plan differs from the Apply execution prefix')
    if _json(prefix.get('authorization_scope'))!=_json(reviewed['creation_scope']):
        raise ValueError('Original creation scope differs from the Apply prefix')
    identity=prefix.get('runtime_identity',{});source=reviewed['source_evidence']['project_identity']
    for destination,original in (('project_file','project_path'),('workspace_id','workspace_id'),
                                 ('project_key','project_key'),('studio_version','studio_version')):
        if not identity.get(destination) or identity[destination]!=source[original]:
            raise ValueError('Original mode project identity differs from Apply prefix')
    metadata=prefix.get('metadata_before')
    if (type(metadata) is not dict or set(metadata)!={'root','policy','count','directory_count','digest'}
            or metadata.get('policy')!={'deep':True,'patterns':['**/*']}
            or type(metadata.get('policy',{}).get('deep')) is not bool
            or type(metadata.get('count')) is not int or metadata['count']<0
            or type(metadata.get('directory_count')) is not int or metadata['directory_count']<0
            or type(metadata.get('digest')) is not str or not re.fullmatch('[0-9a-f]{64}',metadata['digest'])
            or type(metadata.get('root')) is not str or Path(metadata['root'])!=Path(source['project_path']).parent/'Metadata'
            or prefix.get('safety',{}).get('metadata_snapshot_required') is not True):
        raise ValueError('Original Apply Metadata snapshot binding required')
    origin_read,origin_code=_ORIGIN_READ_ENTRY
    if source_origin.read_execution_sources is not origin_read or origin_read.__code__ is not origin_code:
        raise ValueError('Original private execution source entry required')
    observed=origin_read(preparing=True)
    sources=packaged_source_manifest() if observed is None else observed[0]
    result['new_playlist_mode_execution']=dict(schema=1,contract=reviewed,
        initialization_sha256=reviewed['initialization_sha256'],source_manifest=sources,
        native_qualified=False,public_execution_qualified=False)
    if observed is not None:result['new_playlist_mode_execution']['source_origin']=observed[1]
    from batchweaponiser.fmod.fmod_new_playlist_mode_metadata_io import new_playlist_mode_settlement_policy
    result['new_playlist_mode_execution']['settlement_policy']=new_playlist_mode_settlement_policy()
    if _receipt_storage=='canonical_v2':
        result['new_playlist_mode_execution']['receipt_storage']='physical_canonical_receipts_v2_candidate'
    result['plan_hash']=canonical_plan_hash(result)
    return result


def _receipt_storage(journal,execution):
    """Pure preimage/identity selection, NOT a journal or permission guard.

    The caller MUST still execute both original live journal guards and all
    Token/claim/source/lease checks. Repeating their path walks here introduces
    no additional authority; this helper never returns a successful permission.
    """
    binding=execution.get('new_playlist_mode_execution',{})
    if type(binding) is not dict:raise ValueError('Exact original mode execution binding required')
    selected=type(journal) is NewPlaylistModeJournal and '_canonical_store' in vars(journal)
    if not selected:
        if 'receipt_storage' in binding:raise ValueError('Token selected canonical storage but journal is legacy')
        return None
    if (type(binding) is not dict or type(binding.get('receipt_storage')) is not str
            or binding['receipt_storage']!='physical_canonical_receipts_v2_candidate'):
        raise ValueError('Canonical journal is not admitted without explicit Token storage selection')
    function,code=_STORAGE_SELECTOR
    if NewPlaylistModeJournal._canonical is not function or function.__code__ is not code:
        raise ValueError('Original canonical journal selector changed')
    from batchweaponiser.fmod import fmod_canonical_receipt_store as canonical
    fields=object.__getattribute__(journal,'__dict__');storage=fields['_canonical_store']
    if (type(storage) is not tuple or len(storage)!=3
            or canonical.require_implementation is not storage[1] or storage[1].__code__ is not storage[2]):
        raise ValueError('Original canonical implementation selection required')
    storage[1]()  # Complete fixed class/code seal, no file/permission read.
    store=storage[0]
    if type(store) is not canonical.CanonicalReceiptStore:
        raise ValueError('Exact original canonical producer required')
    from batchweaponiser.fmod.fmod_source_sync_backup import _encode
    if _encode(binding.get('source_manifest'))!=store.source_bytes:
        raise ValueError('Independent Token and canonical source manifests differ')
    expected_origin=binding.get('source_origin')
    if ((len(store.scope)==8) is not ('source_origin' in binding)
            or expected_origin is not None and _encode(expected_origin)!=store.scope[7]):
        raise ValueError('Independent Token and canonical source origins differ')
    return store


_STORAGE_SELECTOR=(NewPlaylistModeJournal._canonical,NewPlaylistModeJournal._canonical.__code__)
_STORAGE_ENTRY=(_receipt_storage,_receipt_storage.__code__)


class NewPlaylistModePermissionGuard:
    """Require original spent Token and still-held original lease at checkpoints."""
    def __init__(self,journal,execution,lease,spent):
        entry,code=_STORAGE_ENTRY
        if _receipt_storage is not entry or entry.__code__ is not code:
            raise ValueError('Original receipt storage selection entry changed')
        if (type(journal) is NewPlaylistModeJournal and '_canonical_store' in vars(journal)
                and type(execution) is not dict):
            raise ValueError('Canonical journal is not admitted without explicit Token storage selection')
        canonical=entry(journal,execution) if type(execution) is dict else None
        if (type(journal) is not NewPlaylistModeJournal or journal.failed
                or type(lease) is not ProjectMutationLease or type(spent) is not ConfirmToken):
            raise ValueError('Original journal, project lease and consumed permission required')
        self.journal=journal;self.execution=execution;self.lease=lease;self.spent=spent
        self.failed=False;self.raw_errors=[];self.observations=PermissionAudit()
        self.unrecorded_observations=[]
        self._execution_bytes=_json(execution);self._spent_bytes=_json(spent.to_dict())
        binding=execution.get('new_playlist_mode_execution',{})
        from batchweaponiser.fmod.fmod_new_playlist_mode_metadata_io import new_playlist_mode_settlement_policy
        expected_fields={'schema','contract','initialization_sha256','source_manifest','settlement_policy','native_qualified','public_execution_qualified'}
        if canonical is not None:expected_fields.add('receipt_storage')
        if 'source_origin' in binding:
            if type(binding['source_origin']) is not dict:raise ValueError('Exact independent archive source preimage required')
            expected_fields.add('source_origin')
        if (type(binding) is not dict or set(binding)!=expected_fields
                or type(binding.get('schema')) is not int or binding['schema']!=1 or binding.get('initialization_sha256')!=journal.expected
                or _json(binding.get('settlement_policy'))!=_json(new_playlist_mode_settlement_policy())
                or _json(binding.get('contract'))!=_json(journal.contract)
                or binding.get('native_qualified') is not False or binding.get('public_execution_qualified') is not False
                or new_playlist_mode_source_digest(journal.contract['source_evidence'])!=journal.contract['source_evidence']['source_sha256']):
            raise ValueError('Original Token preimage lacks the complete independently verified mode binding')
        identity=journal.contract['source_evidence']['project_identity']
        if (canonical is not None and canonical.state is not lease.state
                or lease.state.project_key!=journal.contract['source_evidence']['project_identity']['project_key']
                or lease.state.plan_dir(execution['id'])!=journal.directory or lease.stage!='apply'
                or spent.stage!='apply' or spent.target!='fmod' or spent.project_key!=lease.state.project_key
                or spent.project_path!=identity['project_path'] or spent.plan_id!=execution['id']
                or spent.plan_hash!=canonical_plan_hash(execution)
                or spent.scope_digest!=scope_digest(execution.get('declared_targets',[]))
                or spent.ack_no_transaction is not True or spent.ack_touches_disk is not True
                or type(spent.consumed_at) not in (int,float)
                or not spent.issued_at<=spent.consumed_at<spent.expires_at):
            raise ValueError('Consumed Apply permission/project/plan/scope does not match original mode execution')
        self._lease_handle=lease._handle
        self._lease_path=Path(lease.path);self._lease_state=lease.state
        self._lease_root=lease.state.root;self._lease_key=lease.state.project_key
        self._lease_identity=self._lease_check()
        store=TokenStore(lease.state)
        self._paths=(store._path(spent.token_id),store._claim_path(spent.token_id))
        self._original_files=self._files()
        if (store.read(spent.token_id).to_dict()!=spent.to_dict()
                or self._original_files[1]['bytes']!=str(spent.consumed_at).encode('ascii')):
            raise ValueError('Original persisted consumed Token/claim differs from returned permission')
        self()

    def _lease_check(self):
        lease=self.lease
        if (not lease._locked or lease._handle is None or lease._handle is not self._lease_handle or lease._handle.closed
                or lease.path!=self._lease_path or lease.state is not self._lease_state or lease.stage!='apply'
                or lease.state.root!=self._lease_root or lease.state.project_key!=self._lease_key):
            raise ValueError('Original project lease handle lost or replaced')
        stat=os.fstat(lease._handle.fileno())
        path_stat=os.stat(self._lease_path,follow_symlinks=False)
        if (stat.st_dev,stat.st_ino)!=(path_stat.st_dev,path_stat.st_ino):
            raise ValueError('Original project lease path does not identify its held handle')
        return (stat.st_dev,stat.st_ino,stat.st_size,stat.st_mtime_ns)

    def _files(self):
        # Lazy dependency avoids the existing journal/checkpoint import cycle.
        # The owning module publishes its entry/code AT DEFINITION TIME; this
        # does not pin a first observed callback or accept a caller-supplied IO.
        from batchweaponiser.fmod import fmod_revocable_authority_read as authority
        from types import FunctionType,CodeType
        binding=authority._PERMISSION_FILES_ENTRY
        if (type(binding) is not tuple or len(binding)!=2 or type(binding[0]) is not FunctionType
                or type(binding[1]) is not CodeType or authority.read_permission_files is not binding[0]
                or binding[0].__code__ is not binding[1]):
            raise ValueError('Original private permission file-read entry changed')
        selected=binding[0](self)
        if selected is not None:
            if (type(selected) is not list or len(selected)!=len(self._paths)
                    or any(type(row) is not dict or set(row)!={'path','observation','bytes'}
                        or row['path']!=str(path) or type(row['bytes']) is not bytes
                        or type(row['observation']) is not dict
                        or set(row['observation'])!={'size','sha256','identity'}
                        for row,path in zip(selected,self._paths))):
                raise ValueError('Complete original permission file data required')
            return selected
        result=[]
        for path in self._paths:
            content=[];observation=_read_file(path,{'bytes':1024*1024},capture=content)
            result.append(dict(path=str(path),observation=observation,bytes=content[0]))
        return result

    def __call__(self):
        if self.failed:raise ValueError('Failed original mode permission guard cannot resume')
        row={'complete':False,'authoring_admitted':False,'native_qualified':False};primary=None
        try:
            entry,code=_STORAGE_ENTRY
            if _receipt_storage is not entry or entry.__code__ is not code:
                raise ValueError('Original receipt storage selection entry changed')
            canonical=entry(self.journal,self.execution)
            if canonical is not None and canonical.state is not self.lease.state:
                raise ValueError('Original canonical state and still-held lease differ')
            self.journal._guard()
            if self.journal.failed:raise ValueError('Original mode journal is failed')
            if _json(self.execution)!=self._execution_bytes or _json(self.spent.to_dict())!=self._spent_bytes:
                raise ValueError('Original execution preimage or consumed permission changed')
            row['lease_identity']=self._lease_check()
            if row['lease_identity']!=self._lease_identity:raise ValueError('Original held lease identity changed')
            files=self._files();row['files']=[dict(path=item['path'],observation=deepcopy(item['observation']),
                bytes_hex=item['bytes'].hex()) for item in files]
            if files!=self._original_files:raise ValueError('Original Token/claim bytes or identity changed')
            if type(_SOURCE_READ_ENTRY) is not tuple or len(_SOURCE_READ_ENTRY)!=2:
                raise ValueError('Original private source read entry required')
            source_read,source_code=_SOURCE_READ_ENTRY
            if bounded_sources.read_permission_sources is not source_read or source_read.__code__ is not source_code:
                raise ValueError('Original private source read entry changed')
            row['source_manifest']=source_read(self,packaged_source_manifest,row)
            if row['source_manifest']!=self.execution['new_playlist_mode_execution']['source_manifest']:
                raise ValueError('Original packaged source changed')
            from batchweaponiser.fmod.fmod_new_playlist_mode_metadata_io import new_playlist_mode_settlement_policy
            if _json(new_playlist_mode_settlement_policy())!=_json(self.execution['new_playlist_mode_execution']['settlement_policy']):
                raise ValueError('Original serializer settlement policy changed')
            # Source/serializer observation is not permission. Re-read the
            # original persisted consumption after it, not just before it.
            final_files=self._files();row['files_after']=[dict(path=item['path'],observation=deepcopy(item['observation']),
                bytes_hex=item['bytes'].hex()) for item in final_files]
            if final_files!=self._original_files:
                raise ValueError('Original Token/claim changed during permission observation')
            if _json(self.execution)!=self._execution_bytes or _json(self.spent.to_dict())!=self._spent_bytes:
                raise ValueError('Original execution preimage or consumed permission changed during observation')
            self.journal._guard()
            if _receipt_storage is not entry or entry.__code__ is not code:
                raise ValueError('Original receipt storage selection entry changed during observation')
            if entry(self.journal,self.execution) is not canonical:
                raise ValueError('Original canonical storage changed during permission observation')
            if self.journal.failed:raise ValueError('Original mode journal failed during permission observation')
            if self._lease_check()!=self._lease_identity:
                raise ValueError('Original project lease changed during permission observation')
            row['complete']=True;return True
        except BaseException as exc:
            primary=exc
            self.failed=True;self.raw_errors.append(exc)
            if type(getattr(exc,'revocable_authority_read',None)) is dict:
                row['revocable_file_read_failure']=deepcopy(exc.revocable_authority_read)
            row['error']={'type':type(exc).__name__,'message':str(exc)}
            retain_failure_details(exc,mode_permission_failure=deepcopy(row))
            exc.mode_permission_guard=self
            raise
        finally:
            try:self.observations.append(row)
            except BaseException as audit_error:
                # Failed recording is never a successful check or a replacement
                # for the primary error. Retain the original unencoded row too.
                self.failed=True;self.raw_errors.append(audit_error)
                self.unrecorded_observations.append(row)
                if primary is None:
                    audit_error.mode_permission_guard=self
                    retain_failure_details(audit_error,mode_permission_unrecorded=row)
                    raise
                primary.mode_permission_audit_error=audit_error
                retain_failure_details(primary,mode_permission_unrecorded=row)


_SOURCE_EPOCH_PERMISSION_CLASS=NewPlaylistModePermissionGuard
_SOURCE_EPOCH_PERMISSION_METHODS=tuple((name,getattr(NewPlaylistModePermissionGuard,name),
    getattr(NewPlaylistModePermissionGuard,name).__code__) for name in ('__call__','_files','_lease_check'))
