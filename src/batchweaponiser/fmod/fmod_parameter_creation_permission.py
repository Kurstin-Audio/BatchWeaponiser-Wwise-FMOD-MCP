"""Consumed Apply permission component, NEVER complete parameter authoring.

Does not mint/spend tokens, acquire/release leases, observe Studio/Metadata or
dispatch SDK. Live identity/dirty/full Metadata and owned recovery remain
independent mandatory host gates. Private operations are not public registry.
"""
import os
from pathlib import Path
import re
import threading

from batchweaponiser.fmod.fmod_parameter_definition_delta import _clone
from batchweaponiser.fmod.fmod_parameter_definition_runtime import prepare_parameter_definition_runtime
from batchweaponiser.fmod.fmod_state import (ConfirmToken,ProjectMutationLease,ProjectState,TokenStore,
    canonical_plan_hash,scope_digest,_require_safe_id)
from batchweaponiser.fmod.fmod_source_sync import _read_file,_root
from batchweaponiser.fmod.fmod_source_sync_backup import _encode
from batchweaponiser.fmod.fmod_adapter import derive_project_key
if os.name=='nt':
    from batchweaponiser.fmod.fmod_private_source_batch import read_batch_source as packaged_source_manifest
else:
    from batchweaponiser.fmod.fmod_source_manifest import packaged_source_manifest


def bind_parameter_creation_execution(prefix,contract,*,owned_recovery=False):
    """Bind pure preview DATA; no token, permission or registered operation."""
    if type(owned_recovery) is not bool:raise ValueError('Exact private recovery selection required')
    prefix=_clone(prefix);prepared=prepare_parameter_definition_runtime(contract)
    checked=prepared['contract'];identity=checked['baseline']['project_identity'];intent=checked['intent']
    if type(prefix) is not dict:raise ValueError('Exact original parameter Apply prefix required')
    _require_safe_id(prefix.get('id'),'plan id')
    operation=dict(id='parameter_definition',type='create_parameter_definition',enabled=True,data=intent)
    key=derive_project_key(identity['workspace_id'],identity['project_path'])
    runtime=prefix.get('runtime_identity',{})
    expected=dict(project_file=identity['project_path'],workspace_id=identity['workspace_id'],
        project_key=key,studio_version=identity['studio_version'])
    targets=sorted([intent['parent_ref'],intent['parameter_path']])
    if (prefix.get('target')!='fmod' or prefix.get('action')!='apply'
            or 'parameter_creation_execution' in prefix or _encode(prefix.get('operations'))!=_encode([operation])
            or _encode(prefix.get('authorization_scope'))!=_encode(checked['authorization_scope'])
            or prefix.get('declared_targets')!=targets or type(runtime) is not dict
            or any(runtime.get(name)!=value for name,value in expected.items())):
        raise ValueError('Original exact parameter plan/project/independent scope differs')
    metadata=prefix.get('metadata_before');safety=prefix.get('safety')
    required=('dirty_state_required','metadata_snapshot_required','metadata_deep_hash_required',
        'metadata_preview_binding_required','identity_rechecks_required','zero_metadata_exemptions')
    if (type(metadata) is not dict or set(metadata)!={'root','policy','count','directory_count','digest'}
            or type(metadata['root']) is not str or Path(metadata['root'])!=Path(identity['project_path']).parent/'Metadata'
            or type(metadata['count']) is not int or metadata['count']<0
            or type(metadata['directory_count']) is not int or metadata['directory_count']<0
            or _encode(metadata['policy'])!=_encode(dict(deep=True,patterns=['**/*']))
            or type(metadata['digest']) is not str or not re.fullmatch('[0-9a-f]{64}',metadata['digest'])
            or type(safety) is not dict or any(safety.get(name) is not True for name in required)):
        raise ValueError('Original complete Metadata/identity safety preimage required')
    manifest=packaged_source_manifest()
    if (type(manifest) is not dict or not manifest or any(type(name) is not str or not name
            or type(digest) is not str or not re.fullmatch('[0-9a-f]{64}',digest) for name,digest in manifest.items())):
        raise ValueError('Complete original packaged source manifest required')
    prefix['parameter_creation_execution']=dict(schema=1,contract=checked,
        source_manifest=manifest,native_qualified=False,public_execution_qualified=False)
    if owned_recovery:prefix['parameter_creation_execution']['owned_recovery']=True
    prefix['plan_hash']=canonical_plan_hash(prefix)
    return prefix


class ParameterCreationPermissionGuard:
    """Real original spent-token/lease proof; not live project/Metadata proof."""
    def __init__(self,execution,lease,spent):
        if type(execution) is not dict or type(lease) is not ProjectMutationLease or type(spent) is not ConfirmToken:
            raise ValueError('Exact original parameter execution/lease/consumed token required')
        bound=execution.get('parameter_creation_execution')
        base={'schema','contract','source_manifest','native_qualified','public_execution_qualified'}
        if (type(bound) is not dict or set(bound) not in (base,base|{'owned_recovery'})
                or 'owned_recovery' in bound and bound['owned_recovery'] is not True
                or type(bound['schema']) is not int or bound['schema']!=1
                or bound['native_qualified'] is not False or bound['public_execution_qualified'] is not False):
            raise ValueError('Complete original private parameter execution binding required')
        prefix=_clone(execution);prefix.pop('parameter_creation_execution');prefix.pop('plan_hash',None)
        rebuilt=bind_parameter_creation_execution(prefix,bound['contract'],owned_recovery=bound.get('owned_recovery',False))
        if _encode(rebuilt)!=_encode(execution):raise ValueError('Original parameter execution/source preimage changed')
        self.execution=execution;self.lease=lease;self.spent=spent
        self.failed=False;self.raw_errors=[];self.checks=0;self.full_source_checks=0
        self.thread=threading.get_ident();self.thread_object=threading.current_thread()
        self._execution=_encode(execution);self._spent=_encode(spent.to_dict())
        identity=bound['contract']['baseline']['project_identity'];state=lease.state
        key=derive_project_key(identity['workspace_id'],identity['project_path'])
        if (type(state) is not ProjectState or state.project_key!=key or lease.stage!='apply'
                or spent.stage!='apply' or spent.target!='fmod' or spent.project_key!=key
                or spent.project_path!=identity['project_path'] or spent.plan_id!=execution['id']
                or spent.plan_hash!=canonical_plan_hash(execution)
                or spent.scope_digest!=scope_digest(execution['declared_targets'])
                or spent.ack_no_transaction is not True or spent.ack_touches_disk is not True
                or type(spent.consumed_at) not in (int,float)
                or not spent.issued_at<=spent.consumed_at<spent.expires_at):
            raise ValueError('Original consumed parameter Apply permission differs')
        self.state=state;self.directory=_root(str(state.plan_dir(execution['id'])))
        project=_root(str(Path(identity['project_path']).parent));root=_root(str(state.root))
        if root==project or root in project.parents or project in root.parents:
            raise ValueError('Parameter permission state must be disjoint from project')
        self._lease=(lease,state,state.root,state.project_key,lease.path,lease._handle)
        self._lease_identity=self._check_lease()
        store=TokenStore(state);self._paths=(store._path(spent.token_id),store._claim_path(spent.token_id))
        self._original_files=self._files()
        if (store.read(spent.token_id).to_dict()!=spent.to_dict()
                or self._original_files[1]['bytes']!=str(spent.consumed_at).encode('ascii')):
            raise ValueError('Original persisted consumed parameter Token/claim differs')
        self()

    def __bool__(self):raise TypeError('Parameter permission component is not complete authoring authority')

    def _check_lease(self):
        lease,state,root,key,path,handle=self._lease
        if (self.lease is not lease or lease.state is not state or state.root!=root or state.project_key!=key
                or lease.path!=path or lease.stage!='apply' or lease._locked is not True
                or handle is None or lease._handle is not handle or handle.closed):
            raise ValueError('Original parameter lease handle/state lost or replaced')
        held=os.fstat(handle.fileno());current=os.stat(path,follow_symlinks=False)
        if (held.st_dev,held.st_ino)!=(current.st_dev,current.st_ino):
            raise ValueError('Original parameter lease path/handle identity differs')
        return held.st_dev,held.st_ino,held.st_size,held.st_mtime_ns

    def _files(self):
        rows=[]
        for path in self._paths:
            content=[];evidence=_read_file(path,{'bytes':1024*1024},capture=content)
            rows.append(dict(path=str(path),evidence=evidence,bytes=content[0]))
        return rows

    def _verify(self,*,sources):
        if self.failed:raise ValueError('Failed parameter permission cannot resume')
        try:
            if threading.get_ident()!=self.thread or threading.current_thread() is not self.thread_object:
                raise ValueError('Original parameter permission thread changed')
            if _encode(self.execution)!=self._execution or _encode(self.spent.to_dict())!=self._spent:
                raise ValueError('Original parameter execution or consumed permission changed')
            if self._check_lease()!=self._lease_identity:raise ValueError('Original parameter lease changed')
            if self._files()!=self._original_files:raise ValueError('Original parameter Token/claim changed')
            if sources:
                if packaged_source_manifest()!=self.execution['parameter_creation_execution']['source_manifest']:
                    raise ValueError('Original parameter packaged source changed')
                self.full_source_checks+=1
            # No permission caching: re-read after every observation/guard.
            if (self._files()!=self._original_files or self._check_lease()!=self._lease_identity
                    or _encode(self.execution)!=self._execution or _encode(self.spent.to_dict())!=self._spent
                    or threading.get_ident()!=self.thread or threading.current_thread() is not self.thread_object):
                raise ValueError('Original parameter permission changed during observation')
            self.checks+=1;return True
        except BaseException as error:
            self.failed=True;self.raw_errors.append(error);error.parameter_creation_permission=self
            raise

    def check_persisted(self):
        """Token/claim/lease/plan component only; NOT complete source permission."""
        return self._verify(sources=False)

    def __call__(self):return self._verify(sources=True)
