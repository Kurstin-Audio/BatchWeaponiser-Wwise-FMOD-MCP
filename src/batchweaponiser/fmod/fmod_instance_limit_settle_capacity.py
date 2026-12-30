"""Known successful serializer row budget; no actual sampler/authoring proof."""
from copy import deepcopy
import hashlib
from pathlib import Path,PurePosixPath

from batchweaponiser.fmod.fmod_instance_limit_capacity import _measure
from batchweaponiser.fmod.fmod_instance_limit_owner_trace import owner_trace_limits
from batchweaponiser.fmod.fmod_metadata_semantics import MAX_CONTENT_BYTES
from batchweaponiser.fmod.fmod_complete_report import TOTAL_BYTES


def planned_settle_capacity(identity,dirty,content,source_file):
    if (type(identity) is not dict or type(content) is not dict or source_file not in content
            or type(dirty) is not dict or dirty.get('known') is not True or dirty.get('dirty') is not False):
        raise ValueError('Settle footprint requires complete original identity, clean dirty evidence and source bytes')
    shape=set(dirty)
    minimal={'known','dirty'}
    legacy=minimal|{'unsaved_metadata_dir','pending_files'}
    local=minimal|{'pending_files','method','evidence','evidence_sha256'}|{'unsaved_metadata_dir'}
    if shape not in (minimal,legacy,local):
        raise ValueError('Unsupported dirty evidence schema cannot qualify a known settle budget')
    pending_root=Path(identity['unsaved_metadata_dir'])
    projected=deepcopy(dirty)
    projected['dirty']=False  # Longer JSON spelling than True.
    if shape!=minimal:
        # Bound supported readDir/local entry spelling with full source path,
        # larger than the direct Event-folder entry in the known pending case.
        projected['pending_files']=[(pending_root/source_file).as_posix()]
        if shape==local:
            if projected.get('method')!='identity_bound_local_metadata' or type(projected.get('evidence')) is not dict:
                raise ValueError('Local dirty evidence method/complete structure is unknown')
            evidence=projected['evidence']
            expected={'connection','live_before','live_after','project_file','workspace_file','pending_before','pending_after'}
            if set(evidence)!=expected:
                raise ValueError('Local dirty evidence is incomplete or extended')
            for key in ('project_file','workspace_file'):
                row=evidence[key]
                if type(row) is not dict or set(row)!={'size','sha256','identity'} or type(row['identity']) is not list or len(row['identity'])!=7:
                    raise ValueError('Local dirty source file evidence has an unknown shape')
                row['identity']=['9'*32]*7  # OS integer stamps are encoded STRINGS.
            parents=[(str(path),['9'*32]*7) for path in (pending_root.parent,pending_root)]
            entry=PurePosixPath(source_file).parts[0]
            # Includes both absent/exists variants; cost-only superset, never
            # sent to a verifier or substituted for real dirty evidence.
            value=dict(exists=False,missing=str(pending_root),parents=parents,entries=[entry])
            evidence['pending_before']=deepcopy(value);evidence['pending_after']=deepcopy(value)
            projected['evidence_sha256']='0'*64
    def fingerprint(root,files):
        return dict(root=Path(root).as_posix(),exists=False,policy={'deep':True,'patterns':['**/*']},
            count=len(files),files=files,taken_at='9999-12-31T23:59:59Z')
    saved={name:dict(rel=name,size=len(data),mtime_ns=0,sha256=hashlib.sha256(data).hexdigest()) for name,data in content.items()}
    pending={source_file:dict(rel=source_file,size=MAX_CONTENT_BYTES,mtime_ns=0,sha256='0'*64)}
    row=dict(serializer_settle=dict(identity=identity,dirty=projected,
        metadata=fingerprint(identity['metadata_dir'],saved),pending_unsaved=fingerprint(pending_root,pending),
        assets=None,samples=0,stable_samples=0))
    size=max(_measure(row),_measure({**row,'serializer_settle':{**row['serializer_settle'],'dirty':dirty}}))
    records=owner_trace_limits()['settle_records'];array=2+records*size+records-1
    return dict(settle_record_limit=records,known_settle_record_ascii_bound=size,known_settle_array_ascii_bound=array,
        complete_record_limit=TOTAL_BYTES,known_settle_components_fit=array<=TOTAL_BYTES,
        projection_used_as_live_evidence=False,unknown_dirty_and_settle_failures_bounded=False,
        complete_owner_trace_bounded=False,complete_storage_bounded=False,native_qualified=False,public_execution_qualified=False)
