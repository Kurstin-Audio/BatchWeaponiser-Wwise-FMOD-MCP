"""Full native byte capture and creation preservation, not XML field authority.

No Studio call, XML write, SDK dispatch, token consumption or safe rollback.
New-object serialization/defaults and complete physical causality stay separate
qualification gates. Unknown existing changes have NO exemptions.
"""
from pathlib import Path,PurePosixPath
import hashlib
import math
import time

from batchweaponiser.fmod.fmod_parameter_definition_runtime import prepare_parameter_definition_runtime
from batchweaponiser.fmod.fmod_parameter_definition_delta import _clone
from batchweaponiser.fmod.fmod_parameter_namespace_reader import parameter_namespace_source
from batchweaponiser.fmod.fmod_new_playlist_mode_metadata_io import (_read_mode_layers,
    _share_observation_hex_strings)
from batchweaponiser.fmod.fmod_metadata_semantics import _inventory,compare_metadata_content,MAX_CONTENT_BYTES,MAX_CONTENT_FILES
from batchweaponiser.fmod.fmod_creation_metadata_preservation import verify_creation_metadata_preservation
from batchweaponiser.fmod.fmod_event_reference_journal import _pinned_directory
from batchweaponiser.fmod.fmod_source_sync import _root,_read_file,_hash,_key
from batchweaponiser.fmod.fmod_source_sync_backup import _encode
from batchweaponiser.fmod.fmod_source_sync_authorization import _relative
from batchweaponiser.fmod.fmod_exclusive_file import _Windows


class ParameterMetadataError(ValueError):
    def __init__(self,message,details):super().__init__(message);self.details=details


# Fixed product policy, never a caller argument or a reduced-sample shortcut.
# The deadline includes capture, validation and final guard work, not merely
# the time between sample starts. Official unsaved serialization may finish
# after addGameParameter; visibility_wait_seconds is a bounded wait for the
# first complete capture that shows the receipted pair. After that, three
# real two-pass full-Metadata samples are required, each budgeted at
# per_sample_seconds. maximum_seconds is derived from those parts.
# Live 2026-11-23 official-examples-copy evidence: a two-pass capture of 326
# Metadata files is ~2.2s when clean; a 15s single maximum was exhausted
# after two visible complete samples because the deadline includes capture
# time and unsaved flush, and failure evidence previously copied full
# saved_hex of the entire tree.
def _parameter_metadata_settlement_policy_expected():
    visibility_wait_seconds=20.0
    per_sample_seconds=8.0
    poll_seconds=0.1
    stable_samples=3
    maximum_seconds=(
        visibility_wait_seconds
        + stable_samples*per_sample_seconds
        + (stable_samples-1)*poll_seconds)
    return dict(
        schema=2,minimum_grace_seconds=1.0,poll_seconds=poll_seconds,
        visibility_wait_seconds=visibility_wait_seconds,
        per_sample_seconds=per_sample_seconds,
        maximum_seconds=maximum_seconds,stable_samples=stable_samples,
        max_samples=31,native_qualified=False,release_authorized=False)

_PARAMETER_METADATA_SETTLEMENT_POLICY_EXPECTED=_parameter_metadata_settlement_policy_expected()

_UNSTABLE_CAPTURE_MESSAGES=(
    "Saved/pending Metadata changed between full observations",
    "Pending Metadata changed during full capture",
    "Parameter saved/pending bytes or directories changed during capture",
)

def parameter_metadata_settlement_policy():
    """Fixed parameter settlement policy, never a caller-adjustable shortcut."""
    policy=dict(_PARAMETER_METADATA_SETTLEMENT_POLICY_EXPECTED)
    if _encode(policy)!=_encode(_PARAMETER_METADATA_SETTLEMENT_POLICY_EXPECTED):
        raise ValueError('Original parameter Metadata settlement policy changed')
    return policy


def _workspace(content,identity):
    inventory=_inventory(content)
    rows=[(ref,row) for ref,row in inventory['objects'].items() if row['class']=='Workspace']
    if (inventory['problems'] or len(rows)!=1 or rows[0][0]!=identity['workspace_id']
            or rows[0][1]['file']!='Workspace.xml'
            or inventory['documents']['Workspace.xml']['order']!=[{'object':identity['workspace_id']}]):
        raise ValueError('Complete sole saved/pending Workspace identity required')
    return inventory


def _bytes_sha256(raw):
    if type(raw) is not bytes:
        raise ValueError('Complete parameter Metadata file bytes required')
    return hashlib.sha256(raw).hexdigest()


def _layer_digest(content):
    if type(content) is not dict:
        raise ValueError('Complete parameter Metadata layer required')
    return _hash({name:_bytes_sha256(raw) for name,raw in content.items()})


def _layer_observation(saved,pending,saved_dirs,pending_dirs):
    """Digest the complete captured bytes; do not retain tree-wide saved_hex.

    Verification still uses the raw saved/pending maps. Observation records
    keep pending_hex for the unsaved pair and sha256 of every layer so a
    settlement log cannot expand into a full-tree hex dump.
    """
    return dict(
        saved_sha256=_layer_digest(saved),
        pending_sha256=_layer_digest(pending),
        saved_files=len(saved),
        pending_files=len(pending),
        pending_paths=sorted(pending),
        pending_hex={name:raw.hex() for name,raw in pending.items()},
        saved_directories=saved_dirs,
        pending_directories=pending_dirs,
    )


def _is_unstable_capture(error):
    message=str(error)
    return any(item in message for item in _UNSTABLE_CAPTURE_MESSAGES)


def capture_parameter_metadata_layers(contract,*,guard):
    """Two complete native observations, not three-sample SDK settlement."""
    evidence=dict(phase='contract',complete=False,observations=[],project_writes_performed=False,
        authoring_authorized=False,native_qualified=False,settlement_qualified=False)
    received=None
    try:
        prepared=prepare_parameter_definition_runtime(contract);original=_encode(contract)
        identity=prepared['contract']['baseline']['project_identity'];path=Path(identity['project_path'])
        if not callable(guard):raise ValueError('Original parameter Metadata host guard required')
        project=_root(str(path.parent));_Windows().require_fixed_drive(project)
        def gate():
            if (_encode(contract)!=original or guard() is not True or _encode(contract)!=original
                    or parameter_namespace_source()[1]!=prepared['reader_sha256']):
                raise ValueError('Original parameter contract/reader/authority changed')
        with _pinned_directory(project):
            gate();before=_read_file(path,{'bytes':16*1024*1024})
            if not before['size']:raise ValueError('Original saved parameter project file is empty')
            result=None
            for _ in range(2):
                gate();evidence['phase']='complete_layers'
                saved,pending,pending_dirs,saved_dirs=_read_mode_layers(str(path))
                received=dict(saved=saved,pending=pending,saved_directories=saved_dirs,pending_directories=pending_dirs)
                for content in (saved,pending,{**saved,**pending}):
                    if (type(content) is not dict or len(content)>MAX_CONTENT_FILES
                            or any(type(raw) is not bytes for raw in content.values())
                            or sum(len(raw) for raw in content.values())>MAX_CONTENT_BYTES):
                        raise ValueError('Complete parameter Metadata exceeds original byte/file budget')
                row=_layer_observation(saved,pending,saved_dirs,pending_dirs)
                evidence['observations'].append(row)
                _workspace(saved,identity);_workspace({**saved,**pending},identity)
                if result is not None and (
                        saved!=result['saved'] or pending!=result['pending']
                        or saved_dirs!=result['saved_directories']
                        or pending_dirs!=result['pending_directories']
                        or row!=evidence['observations'][0]):
                    raise ValueError('Parameter saved/pending bytes or directories changed during capture')
                result=dict(saved=saved,pending=pending,merged={**saved,**pending},
                    saved_directories=saved_dirs,pending_directories=pending_dirs,
                    project_identity=_clone(identity),project_file_observation=before)
                gate()
            evidence['phase']='project_recheck'
            if _read_file(path,{'bytes':16*1024*1024})!=before:
                raise ValueError('Original parameter project file bytes/identity changed')
            gate()
        evidence.update(phase='complete',complete=True)
        return {**result,'evidence':evidence,'evidence_sha256':_hash(evidence)}
    except BaseException as error:
        evidence.update(error=dict(type=type(error).__name__,message=str(error)),state_uncertain=True)
        evidence['original_failure']=getattr(error,'details',None)
        error.parameter_metadata_received_layers=received
        if not isinstance(error,Exception):error.parameter_metadata_capture=evidence;raise
        failure=ParameterMetadataError(str(error),evidence);failure.parameter_metadata_received_layers=received
        raise failure from error


def _directories(value):
    if type(value) is not list or any(type(path) is not str for path in value) or len(value)>10000:
        raise ValueError('Complete bounded Metadata directory list required')
    for path in value:_relative(path)
    if value!=sorted(set(value)) or len({_key(path) for path in value})!=len(value):
        raise ValueError('Exact unique Metadata directory identities required')
    return set(value)


def encode_parameter_metadata_layers(value):
    """Lossless JSON DATA for native reports, not an authenticated capture."""
    if type(value) is not dict:raise ValueError('Exact parameter Metadata capture DATA required')
    result={}
    for name,item in value.items():
        if type(name) is not str:raise ValueError('Exact Metadata capture field required')
        if name in ('saved','pending','merged'):
            _inventory(item)  # Exact path/byte types and original content budget.
            result[name+'_hex']={path:raw.hex() for path,raw in item.items()}
        else:result[name]=_clone(item)
    return result


def verify_parameter_metadata_preservation(contract,before,after,created):
    """Only byte/identity DATA preservation, never new-field semantic authority."""
    report=dict(schema=1,existing_metadata_preserved=False,saved_metadata_unchanged=False,
        created_pair_accounted=False,preservation=None,new_object_properties_qualified=False,
        causal_ownership_qualified=False,settlement_qualified=False,rollback_authorized=False,
        authoring_authorized=False,native_qualified=False,public_execution_qualified=False)
    try:
        prepared=prepare_parameter_definition_runtime(contract);identity=prepared['contract']['baseline']['project_identity']
        if type(before) is dict and type(after) is dict:
            report['metadata_diff']=compare_metadata_content(before.get('saved'),after.get('merged'))
        for value in (before,after):
            if (type(value) is not dict or _encode(_clone(value.get('project_identity')))!=_encode(identity)
                    or type(value.get('saved')) is not dict or type(value.get('pending')) is not dict
                    or type(value.get('merged')) is not dict):
                raise ValueError('Complete exact parameter Metadata layer DATA required')
            _workspace(value['saved'],identity);_workspace(value['merged'],identity)
            _inventory(value['pending'])
            if value['merged']!={**value['saved'],**value['pending']}:
                raise ValueError('Parameter Metadata merged layer differs from complete overlay')
        baseline_inventory=_workspace(before['saved'],identity)
        parent=prepared['contract']['intent']['parent_ref']
        parent_entity=next(row['entity'] for row in prepared['contract']['baseline']['nodes'] if row['id']==parent)
        if baseline_inventory['objects'].get(parent,{}).get('class')!=parent_entity:
            raise ValueError('Exact existing parameter parent is absent from Metadata')
        if before['pending']:raise ValueError('Parameter creation baseline has pending Metadata; clean preflight required')
        if after['saved']!=before['saved'] or after['saved_directories']!=before['saved_directories']:
            raise ValueError('Saved Metadata changed without independent Save authority')
        if _encode(_clone(before['project_file_observation']))!=_encode(_clone(after['project_file_observation'])):
            raise ValueError('Parameter project file changed during creation')
        if (type(created) is not list or len(created)!=2 or any(type(row) is not dict for row in created)
                or {row.get('entity') for row in created}!={'ParameterPreset','GameParameter'}):
            raise ValueError('Exactly the recorded parameter Preset/Definition pair required')
        old_dirs=_directories(before['pending_directories']);new_dirs=_directories(after['pending_directories'])
        expected=set(old_dirs)
        for name in after['pending']:
            _relative(name);expected.update(str(parent) for parent in PurePosixPath(name).parents if str(parent)!='.')
        if new_dirs!=expected:raise ValueError('Undeclared pending Metadata directory change')
        # Independent byte-level preservation keeps old fields, formatting,
        # comments and opaque files intact. It never blesses new field values.
        report['preservation']=verify_creation_metadata_preservation(before['saved'],after['merged'],created)
        report.update(existing_metadata_preserved=True,saved_metadata_unchanged=True,created_pair_accounted=True)
        return report
    except BaseException as error:
        report['error']=dict(type=type(error).__name__,message=str(error))
        report['original_failure']=getattr(error,'details',None)
        report['diagnostic_complete']=False
        try:
            report['before_layers']=encode_parameter_metadata_layers(before)
            report['after_layers']=encode_parameter_metadata_layers(after);report['created']=_clone(created)
            report['diagnostic_complete']=True
        except BaseException as diagnostic_error:
            report['diagnostic_error']=dict(type=type(diagnostic_error).__name__,message=str(diagnostic_error))
        error.parameter_metadata_original_inputs=(before,after,created)
        if not isinstance(error,Exception):error.parameter_metadata_preservation=report;raise
        failure=ParameterMetadataError(str(error),report);failure.parameter_metadata_original_inputs=(before,after,created)
        raise failure from error


def _share_settlement_hex(previous,current):
    """Only immutable equal leaves AFTER complete independent observations."""
    for old,row in zip(previous['capture']['observations'],current['capture']['observations']):
        _share_observation_hex_strings(old,row)
        for key in ('saved_sha256','pending_sha256'):
            value=row.get(key);original=old.get(key)
            if type(value) is str and type(original) is str and value==original:
                row[key]=original
    old_changes=previous.get('comparison',{}).get('preservation',{}).get('raw_file_changes',[])
    new_changes=current.get('comparison',{}).get('preservation',{}).get('raw_file_changes',[])
    lookup={row['path']:row for row in old_changes}
    for row in new_changes:
        old=lookup.get(row['path'],{})
        for key in ('before_hex','after_hex'):
            value=row.get(key);original=old.get(key)
            if type(value) is str and type(original) is str and value==original:row[key]=original


def _settlement_input_state(value):
    """Detached typed DATA; retain immutable bytes/strings, not expanded JSON.

    This binds caller inputs only. It never replaces a file read or a guard.
    """
    def literal(item):
        kind=type(item)
        if kind is dict:return (kind,tuple((key,literal(item[key])) for key in sorted(item)))
        if kind is list:return (kind,tuple(literal(child) for child in item))
        return (kind,item)
    if type(value) is not dict or any(type(key) is not str for key in value):
        raise ValueError('Exact parameter Metadata baseline required')
    rows=[]
    for name,item in sorted(value.items()):
        if name in ('saved','pending','merged'):
            if (type(item) is not dict or len(item)>MAX_CONTENT_FILES
                    or any(type(key) is not str or type(raw) is not bytes for key,raw in item.items())
                    or sum(len(raw) for raw in item.values())>MAX_CONTENT_BYTES):
                raise ValueError('Complete bounded parameter Metadata baseline required')
            rows.append((name,tuple(sorted(item.items()))))
        else:rows.append((name,literal(_clone(item))))
    return tuple(rows)


def settle_parameter_metadata_preservation(contract,before,created,*,guard):
    """Prove stable preservation DATA, NEVER unknown serialized field values.

    Capture includes all original native closure. The deadline includes capture,
    pure validation and final guard work, not merely sample acquisition starts.
    """
    evidence=dict(schema=1,complete=False,samples=[],stable_samples=0,expected_pair_visible=False,
        authoring_authorized=False,native_qualified=False,new_object_properties_qualified=False,
        settlement_qualified=False,project_writes_performed=False,state_uncertain=True)
    try:
        policy=parameter_metadata_settlement_policy();evidence['policy']=policy
        if _encode(policy)!=_encode(_PARAMETER_METADATA_SETTLEMENT_POLICY_EXPECTED):
            raise ValueError('Original parameter Metadata settlement policy changed')
        prepared=prepare_parameter_definition_runtime(contract);original=_encode(contract)
        baseline_state=_settlement_input_state(before);created_bytes=_encode(_clone(created))
        policy_bytes=_encode(policy)
        previous_clock=None
        def now():
            nonlocal previous_clock
            value=time.monotonic()
            if (type(value) not in (int,float) or not math.isfinite(value)
                    or previous_clock is not None and value<previous_clock):
                raise ValueError('Original finite monotonic settlement clock required')
            previous_clock=value;return value
        def gate():
            def inputs_unchanged():
                if (_settlement_input_state(before)!=baseline_state
                        or _encode(_clone(created))!=created_bytes):
                    raise ValueError('Original parameter settlement inputs changed')
            inputs_unchanged()
            if (_encode(contract)!=original or guard() is not True or _encode(contract)!=original
                    or parameter_namespace_source()[1]!=prepared['reader_sha256']
                    or _encode(policy)!=policy_bytes
                    or _encode(parameter_metadata_settlement_policy())!=policy_bytes):
                raise ValueError('Original parameter settlement contract/source/guard changed')
            inputs_unchanged()
        required=set(_PARAMETER_METADATA_SETTLEMENT_POLICY_EXPECTED)
        if set(policy)!=required or policy['stable_samples']!=3:
            raise ValueError('Original parameter Metadata settlement policy changed')
        gate();time.sleep(policy['minimum_grace_seconds'])
        started=now();deadline=started+policy['maximum_seconds'];evidence['started']=started;evidence['deadline']=deadline
        evidence['unstable_captures']=0
        stable=0;previous=None;seen=False;after=None;proof=None
        for index in range(policy['max_samples']):
            if now()>=deadline:raise ValueError('Parameter Metadata exceeded original time/sample policy')
            gate()
            captured_at=now()
            try:
                after=capture_parameter_metadata_layers(contract,guard=guard)
            except ParameterMetadataError as exc:
                if _is_unstable_capture(exc) is not True:
                    raise
                evidence['unstable_captures']+=1
                evidence.setdefault('unstable_capture_errors',[]).append(
                    dict(index=index,message=str(exc),elapsed_seconds=now()-captured_at))
                if now()>=deadline:raise ValueError('Parameter Metadata exceeded original time/sample policy') from exc
                if index+1==policy['max_samples']:raise ValueError('Parameter Metadata exceeded original time/sample policy') from exc
                time.sleep(policy['poll_seconds'])
                continue
            sample=dict(index=index,capture=after['evidence'],expected_pair_visible=False,
                capture_seconds=now()-captured_at)
            evidence['samples'].append(sample)
            unchanged=(after['saved']==before['saved'] and after['pending']==before['pending']
                and after['saved_directories']==before['saved_directories'] and after['pending_directories']==before['pending_directories']
                and after['project_file_observation']==before['project_file_observation'])
            if unchanged:
                if seen:raise ValueError('Parameter Metadata reverted after the recorded pair was visible')
                stable=0;previous=None
            else:
                proof=verify_parameter_metadata_preservation(contract,before,after,created)
                sample['comparison']=proof;sample['expected_pair_visible']=True;seen=True
                signature=_hash(dict(layer=after['evidence']['observations'][0],project=after['project_file_observation']))
                stable=stable+1 if signature==previous else 1;previous=signature
            if len(evidence['samples'])>1:_share_settlement_hex(evidence['samples'][-2],sample)
            evidence.update(stable_samples=stable,expected_pair_visible=seen)
            gate()
            if now()>=deadline:raise ValueError('Parameter Metadata exceeded original time/sample policy')
            if stable>=policy['stable_samples']:
                evidence.update(complete=True,state_uncertain=False)
                return dict(after=after,comparison=proof,evidence=evidence,stable_preservation_observed=True,
                    new_object_properties_qualified=False,authoring_authorized=False,native_qualified=False,
                    settlement_qualified=False,release_authorized=False)
            if index+1==policy['max_samples']:raise ValueError('Parameter Metadata exceeded original time/sample policy')
            time.sleep(policy['poll_seconds'])
        raise ValueError('Parameter Metadata did not settle')
    except BaseException as error:
        evidence['error']=dict(type=type(error).__name__,message=str(error));evidence['original_failure']=getattr(error,'details',None)
        if not isinstance(error,Exception):error.parameter_metadata_settlement=evidence;raise
        failure=ParameterMetadataError(str(error),evidence)
        failure.parameter_metadata_original_error=error
        raise failure from error
