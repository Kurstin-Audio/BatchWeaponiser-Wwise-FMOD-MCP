"""Fixed private SDK preparation and complete tool-state result publication.

No adapter, Token, lease or real SDK calls. Preparation rebuilds the complete
contract and writes nothing. Result publication writes only disjoint tool state;
actual host integration, Metadata and safe owned rollback remain release gates.
"""
import hashlib
import json
from batchweaponiser.fmod.fmod_source_origin import fixed_parameter_resource
from pathlib import Path

from batchweaponiser.fmod.fmod_parameter_definition_delta import validate_parameter_creation_contract,verify_parameter_creation_delta
from batchweaponiser.fmod.fmod_parameter_definition_delta import _clone
from batchweaponiser.fmod.fmod_parameter_namespace_reader import parameter_namespace_source
from batchweaponiser.fmod.fmod_complete_report import write_complete_report,read_complete_report
from batchweaponiser.fmod.fmod_source_sync_backup import _encode
from batchweaponiser.fmod.fmod_source_sync import _root
from batchweaponiser.fmod.fmod_event_reference_journal import _pinned_directory


class ParameterResultPublicationError(ValueError):
    """Full detached input and any published receipt remain diagnostic only."""
    def __init__(self,message,details):
        super().__init__(message)
        self.details=details


def _check_success_observations(journal,observations):
    index=0;pending=None;counts=None
    for row in journal:
        kind=row['kind'];data=row['data']
        if kind=='observation_begin':
            if (set(data)!={'observation','namespace','counts','problem'} or pending is not None
                    or type(data.get('observation')) is not int or data['observation']!=index):
                raise ValueError('Overlapping or unordered parameter observation stream')
            counts=data['counts'];namespace=_clone(data['namespace'])
            if (type(namespace) is not dict or type(counts) is not dict
                    or set(counts)!={'nodes','partial_observations','definitions'}
                    or type(counts['nodes']) is not int or not 0<=counts['nodes']<=10000
                    or type(counts['partial_observations']) is not list
                    or any(type(count) is not int or not 0<=count<=10000 for count in counts['partial_observations'])
                    or counts['definitions'] is not None and (type(counts['definitions']) is not int
                        or not 0<=counts['definitions']<=10000)):
                raise ValueError('Exact bounded parameter observation counts required')
            namespace.update(nodes=[],partial_observations=[[] for _ in counts['partial_observations']])
            pending=dict(phase=row['phase'],namespace=namespace,
                definitions=None if counts['definitions'] is None else [])
            if data['problem'] is not None:pending['problem']=data['problem']
        elif kind=='observation_rows':
            if (set(data)!={'observation','field','partial_index','offset','rows'} or pending is None
                    or type(data.get('observation')) is not int or data['observation']!=index):
                raise ValueError('Parameter observation rows have no original header')
            field=data['field']
            if field in ('nodes','definitions'):
                if data['partial_index'] is not None:raise ValueError('Unexpected parameter observation partial index')
                target=pending['namespace']['nodes'] if field=='nodes' else pending['definitions']
            elif field=='partial_observations':
                if type(data['partial_index']) is not int or not 0<=data['partial_index']<len(pending['namespace'][field]):
                    raise ValueError('Exact parameter partial observation index required')
                target=pending['namespace'][field][data['partial_index']]
            else:raise ValueError('Unknown parameter observation row field')
            if (type(target) is not list or type(data['offset']) is not int or data['offset']!=len(target)
                    or type(data['rows']) is not list or not 1<=len(data['rows'])<=32):
                raise ValueError('Incomplete ordered bounded parameter observation rows')
            target.extend(data['rows'])
        elif kind=='observation_end':
            if (set(data)!={'observation','counts'} or pending is None or type(data.get('observation')) is not int
                    or data['observation']!=index or _encode(counts)!=_encode(data['counts'])
                    or len(pending['namespace']['nodes'])!=counts['nodes']
                    or [len(rows) for rows in pending['namespace']['partial_observations']]!=counts['partial_observations']
                    or (None if pending['definitions'] is None else len(pending['definitions']))!=counts['definitions']
                    or index>=len(observations) or _encode(pending)!=_encode(observations[index])):
                raise ValueError('Complete parameter observation terminal/content differs')
            pending=None;index+=1
    if pending is not None or index!=len(observations):
        raise ValueError('Parameter success has an incomplete observation stream')


def parameter_definition_runtime_source():
    raw=fixed_parameter_resource('fmod/fmod_bridge/parameter_definition_runtime.js')
    return raw.decode('utf-8'),hashlib.sha256(raw).hexdigest()


def parameter_owned_recovery_source():
    """Fixed private cleanup kernel; source DATA never grants deletion rights."""
    raw=fixed_parameter_resource('fmod/fmod_bridge/parameter_owned_recovery.js')
    return raw.decode('utf-8'),hashlib.sha256(raw).hexdigest()


def prepare_parameter_definition_runtime(contract):
    """Return fixed source identities plus validated DATA, not an execution grant."""
    reader,reader_hash=parameter_namespace_source()
    validated=validate_parameter_creation_contract(contract,reader_sha256=reader_hash)
    source,source_hash=parameter_definition_runtime_source()
    return dict(contract=validated,reader_source=reader,reader_sha256=reader_hash,
        runtime_source=source,runtime_sha256=source_hash,authoring_authorized=False,
        operation_registered=False,native_qualified=False,release_authorized=False)


def _check_result(value,prepared):
    if type(value) is not dict or value.get('contract_sha256')!=prepared['contract']['contract_sha256']:
        raise ValueError('Exact parameter execution contract binding required')
    flags=('ok','writes_may_have_applied','state_uncertain','namespace_state_verified',
        'rollback_performed','rollback_authorized','complete_physical_sdk_closure','wire_dispatch_qualified',
        'metadata_delta_qualified','authoring_authorized','native_qualified','release_authorized')
    if any(type(value.get(key)) is not bool for key in flags):
        raise ValueError('Complete exact parameter execution flags required')
    if any(value[key] for key in flags[4:]):
        raise ValueError('Private parameter result cannot claim recovery or release qualification')
    if type(value.get('phase')) is not str or not value['phase']:
        raise ValueError('Exact parameter execution phase required')
    journal=value.get('journal');observations=value.get('observations')
    if type(journal) is not list or type(observations) is not list:
        raise ValueError('Full parameter journal and observations required')
    for sequence,row in enumerate(journal):
        if (type(row) is not dict or set(row)!=set(('sequence','phase','kind','data'))
                or type(row['sequence']) is not int or row['sequence']!=sequence
                or type(row['phase']) is not str or not row['phase'] or type(row['kind']) is not str
                or row['kind'] not in ('baseline','before_mutation','after_mutation','namespace_verified','failure',
                    'observation_begin','observation_rows','observation_end')
                or type(row['data']) is not dict):
            raise ValueError('Complete ordered parameter journal required')
    state=value.get('observation_persistence')
    if (type(state) is not dict or set(state)!=set(('complete','captured','acknowledged','acknowledgement_failed'))
            or type(state['complete']) is not bool or type(state['acknowledgement_failed']) is not bool
            or type(state['captured']) is not int or type(state['acknowledged']) is not int
            or state['captured']!=len(observations) or not 0<=state['acknowledged']<=state['captured']
            or state['complete']!=(not state['acknowledgement_failed'] and state['captured']==state['acknowledged'])):
        raise ValueError('Complete parameter observation persistence state required')
    if value['ok']:
        if (value.get('error') is not None or value['state_uncertain'] or not value['namespace_state_verified']
                or not state['complete'] or not observations or not journal):
            raise ValueError('Successful parameter result has incomplete evidence')
        _check_success_observations(journal,observations)
        final=observations[-1]['namespace'];baseline=prepared['contract']['baseline']
        if (final.get('complete') is not True or final.get('truncated') is not False
                or final.get('consistency_checked') is not True or final.get('problems')!=[]):
            raise ValueError('Successful parameter result lacks a complete final namespace')
        # DATA delta only. Studio version/dirty/Metadata/causal ownership remain
        # original-host obligations, not inferred from this persisted report.
        after={key:_clone(item) for key,item in baseline.items() if key!='namespace_sha256'}
        after.update(root_id=final['root_id'],nodes=final['nodes'])
        after['project_identity'].update(project_path=final['project_path'],workspace_id=final['workspace_id'])
        verify_parameter_creation_delta(prepared['contract'],after,value['created'],reader_sha256=prepared['reader_sha256'])
    elif (type(value.get('error')) is not str or not value['error'] or value['namespace_state_verified']
            or value['writes_may_have_applied'] and not value['state_uncertain']):
        raise ValueError('Failed parameter result must retain error and write uncertainty')


def _result_envelope(contract,result):
    prepared=prepare_parameter_definition_runtime(contract)
    return dict(schema='private_parameter_definition_result_v1',contract=prepared['contract'],
        reader_sha256=prepared['reader_sha256'],runtime_sha256=prepared['runtime_sha256'],
        result=_clone(result),authoring_authorized=False,release_authorized=False),prepared


def _publication_location(path,prepared):
    path=Path(path)
    if not path.is_absolute() or '..' in path.parts:
        raise ValueError('Exact absolute parameter result state path required')
    parent=_root(str(path.parent))
    project=_root(str(Path(prepared['contract']['baseline']['project_identity']['project_path']).parent))
    if parent==project or parent in project.parents or project in parent.parents:
        raise ValueError('Parameter result state must be disjoint from the project tree')
    return project


def publish_parameter_definition_result(path,contract,result):
    """Publish complete DATA, including invalid SDK results, never a write grant.

    Uses the existing exclusive/fsync/full-readback publisher and its unchanged
    record/total budgets. Semantic rejection AFTER publication keeps its receipt
    as diagnostic evidence. The original host still owes per-step persistence,
    Token/lease/Metadata and wire integration; this function dispatches nothing.
    """
    details=dict(phase='literal_input',receipt=None,envelope=None,complete=False,
        project_writes_performed=False,authoring_authorized=False)
    try:
        envelope,prepared=_result_envelope(contract,result);details['envelope']=envelope
        details['phase']='complete_publication'
        project=_publication_location(path,prepared)
        with _pinned_directory(project):
            details['receipt']=write_complete_report(path,envelope,_bounded_readback=True)
        details['phase']='result_validation';_check_result(envelope['result'],prepared)
        # Rebuild current source identities after publication, before returning
        # any usable receipt; published old-source evidence is still retained.
        details['phase']='source_recheck'
        if _encode(prepare_parameter_definition_runtime(contract))!=_encode(prepared):
            raise ValueError('Parameter runtime source changed during result publication')
        details['complete']=True
        return dict(receipt=details['receipt'],contract_sha256=prepared['contract']['contract_sha256'],
            result_data_validated=True,authoring_authorized=False,native_qualified=False,release_authorized=False)
    except BaseException as error:
        details.update(error_type=type(error).__name__,error=str(error))
        details['publication_error']=getattr(error,'details',None)
        if not isinstance(error,Exception):
            error.parameter_result_publication=details
            raise
        raise ParameterResultPublicationError(str(error),details) from error


def read_parameter_definition_result(receipt,contract):
    """Full receipt read against an independently supplied current contract."""
    if type(receipt) is not dict or type(receipt.get('path')) is not str:
        raise ValueError('Exact original parameter result receipt required')
    def pairs(rows):
        result={}
        for key,value in rows:
            if key in result:raise ValueError('Duplicate parameter result field')
            result[key]=value
        return result
    prepared=prepare_parameter_definition_runtime(contract)
    project=_publication_location(receipt['path'],prepared)
    with _pinned_directory(project):raw=read_complete_report(receipt)
    observed=_clone(json.loads(raw.decode('ascii'),object_pairs_hook=pairs))
    envelope,prepared=_result_envelope(contract,observed.get('result') if type(observed) is dict else None)
    if _encode(observed)!=_encode(envelope):
        raise ValueError('Complete parameter result contract/source/envelope differs')
    try:_check_result(envelope['result'],prepared)
    except (KeyError,TypeError,IndexError) as error:
        raise ValueError('Complete structured parameter result evidence required') from error
    if _encode(prepare_parameter_definition_runtime(contract))!=_encode(prepared):
        raise ValueError('Parameter runtime source changed during result read')
    return envelope
