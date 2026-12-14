"""Fixed two-read namespace capture. No public tool, SDK write or admission."""
import hashlib
from batchweaponiser.fmod.fmod_source_origin import fixed_parameter_resource

from batchweaponiser.core.base import BackendInfo
from batchweaponiser.fmod.fmod_adapter import derive_project_key
from batchweaponiser.fmod.fmod_core import FmodReply,capture_reply_evidence
from batchweaponiser.fmod.fmod_parameter_definition_contract import normalize_parameter_namespace,_guid,_keys,_project_identity,MAX_NODES
from batchweaponiser.fmod.fmod_parameter_definition_delta import _clone


def parameter_namespace_source():
    raw=fixed_parameter_resource('fmod/fmod_bridge/parameter_namespace_read.js')
    return raw.decode('utf-8'),hashlib.sha256(raw).hexdigest()


def _identity(adapter):
    info=adapter.check_connection()
    if (type(info) is not BackendInfo or type(info.target) is not str or info.target!='fmod' or info.connected is not True
            or type(info.project_path) is not str or not info.project_path
            or type(info.tool_version) is not str or not info.tool_version
            or type(info.version_tuple) is not tuple or len(info.version_tuple)!=3
            or any(type(item) is not int or item<0 for item in info.version_tuple)
            or type(info.project_key) is not str or type(info.details) is not dict):raise ValueError('Known saved FMOD identity/version required')
    workspace=_guid(info.details.get('workspace_id'))
    if info.project_key!=derive_project_key(workspace,info.project_path):raise ValueError('FMOD project key differs from path/workspace')
    identity=_project_identity(dict(project_path=info.project_path,workspace_id=workspace,
        studio_version='.'.join(str(item) for item in info.version_tuple)))
    return {**identity,'version_display':info.tool_version,'project_key':info.project_key}


class ParameterNamespaceCaptureError(ValueError):
    def __init__(self,message,details):super().__init__(message);self.details=details


def capture_parameter_namespace(adapter,*,max_nodes=MAX_NODES):
    """The original connection session must close successfully before publishing."""
    evidence=dict(phase='session',read_reports=[],transport_replies=[],dirty_observations=[],identity_observations=[],
        authoring_authorized=False,native_qualified=False,observation_causality_qualified=False)
    try:
        if type(max_nodes) is not int or not 1<=max_nodes<=MAX_NODES:raise ValueError('Exact parameter census cap required')
        with adapter._client.local_read_session() as session:
            evidence['connection_session']=_clone(session)
            result=_capture_parameter_namespace(adapter,max_nodes=max_nodes,_evidence=evidence)
            evidence['phase']='session_exit'
        result['connection_session_checked']=True
        return result
    except ParameterNamespaceCaptureError:
        raise
    except Exception as error:
        raise ParameterNamespaceCaptureError(str(error),evidence) from error
    except BaseException as error:
        error.parameter_namespace_capture=evidence
        raise


def _capture_parameter_namespace(adapter,*,max_nodes,_evidence):
    """Original host integration still needs qualified transport/process identity.

    Existing dirty reader is reused, never changed or bypassed. Native reading
    side effects, complete Metadata and authoring remain unqualified here.
    """
    evidence=_evidence;evidence['phase']='source'
    try:
        if type(max_nodes) is not int or not 1<=max_nodes<=MAX_NODES:raise ValueError('Exact parameter census cap required')
        source,digest=parameter_namespace_source();evidence['reader_sha256']=digest
        original=_identity(adapter);evidence['identity_observations'].append(original)
        def check():
            identity=_identity(adapter);evidence['identity_observations'].append(identity)
            if identity!=original:raise ValueError('Project/workspace/version changed during parameter capture')
            state=_clone(adapter.is_dirty());evidence['dirty_observations'].append(state)
            if (type(state) is not dict or state.get('known') is not True or state.get('dirty') is not False
                    or type(state.get('pending_files')) is not list or state['pending_files']):
                raise ValueError('Known clean pending-Metadata state required')
            identity=_identity(adapter);evidence['identity_observations'].append(identity)
            if identity!=original:raise ValueError('Project changed during pending-Metadata read')
        script='(function(){\n'+source+'\nreturn JSON.stringify(readParameterNamespace('+str(max_nodes)+'));\n})()'
        payloads=[];normalized=[]
        for index in range(2):
            evidence['phase']='read_'+str(index);check()
            if parameter_namespace_source()!=(source,digest):raise ValueError('Fixed parameter reader source changed')
            reply=adapter._client.evaluate(script,kind='read')
            if type(reply) is not FmodReply:raise ValueError('Original complete FMOD transport reply required')
            evidence['transport_replies'].append(_clone(capture_reply_evidence(reply)))
            report=_clone(reply.json());evidence['read_reports'].append(report)
            check()
            _keys(report,('schema','complete','truncated','problems','root_id','project_path','workspace_id','nodes',
                'partial_observations','consistency_checked','coverage','unrooted_game_parameters_complete'))
            if (type(report['schema']) is not int or report['schema']!=1 or report['complete'] is not True
                    or report['truncated'] is not False or type(report['problems']) is not list or report['problems']
                    or report['consistency_checked'] is not True or report['partial_observations']!=[]
                    or report['coverage']!=['ParameterPresetFolder','ParameterPreset']
                    or report['unrooted_game_parameters_complete'] is not False
                    or report['project_path']!=original['project_path'] or _guid(report['workspace_id'])!=original['workspace_id']):
                raise ValueError('Incomplete or mismatched fixed parameter census')
            identity={key:original[key] for key in ('project_path','workspace_id','studio_version')}
            payload=dict(schema='parameter_namespace_v1_candidate',complete=True,truncated=False,problems=[],
                project_identity=identity,project_state=dict(readable=True,saved=True,dirty=False),reader_sha256=digest,
                root_id=report['root_id'],nodes=report['nodes'])
            result=normalize_parameter_namespace(payload,reader_sha256=digest)
            payloads.append(payload);normalized.append(result)
        evidence['phase']='final'
        check()
        if parameter_namespace_source()!=(source,digest):raise ValueError('Fixed parameter reader source changed')
        if normalized[0]['namespace_sha256']!=normalized[1]['namespace_sha256']:
            raise ValueError('Parameter namespace changed between fixed observations')
        return dict(reader_sha256=digest,observations=payloads,namespace=normalized[-1],read_reports=evidence['read_reports'],
            transport_replies=evidence['transport_replies'],
            fixed_script_read_count=2,authoring_authorized=False,native_qualified=False,
            observation_causality_qualified=False,metadata_delta_qualified=False,release_authorized=False)
    except Exception as error:
        raise ParameterNamespaceCaptureError(str(error),evidence) from error
    except BaseException as error:
        error.parameter_namespace_capture=evidence
        raise
