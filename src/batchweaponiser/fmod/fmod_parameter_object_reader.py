"""Fixed two-object SDK reads and physical DATA comparison, not public authority."""
import hashlib
import json

from batchweaponiser.fmod.fmod_source_origin import fixed_parameter_resource
from batchweaponiser.fmod.fmod_parameter_definition_runtime import prepare_parameter_definition_runtime
from batchweaponiser.fmod.fmod_parameter_namespace_reader import _identity
from batchweaponiser.fmod.fmod_parameter_definition_delta import _clone
from batchweaponiser.fmod.fmod_parameter_definition_contract import _guid
from batchweaponiser.fmod.fmod_parameter_metadata_semantics import (_sdk_data,_property_descriptor,_relationship,
    verify_parameter_metadata_semantics)
from batchweaponiser.fmod.fmod_parameter_metadata import encode_parameter_metadata_layers
from batchweaponiser.fmod.fmod_source_sync_backup import _encode
from batchweaponiser.fmod.fmod_core import FmodReply,capture_reply_evidence


def parameter_object_source():
    raw=fixed_parameter_resource('fmod/fmod_bridge/parameter_object_read.js')
    return raw.decode('utf-8'),hashlib.sha256(raw).hexdigest()


def prepare_parameter_object_read(contract,created):
    prepared=prepare_parameter_definition_runtime(contract);contract=prepared['contract'];claims=_sdk_data(created)
    if type(claims) is not list or len(claims)!=2:raise ValueError('Exact recorded parameter pair required')
    original=contract['baseline'];known={original['project_identity']['workspace_id']}
    for row in original['nodes']:
        known.add(row['id'])
        if row['entity']=='ParameterPreset':known.add(row['parameter_id'])
    roles=set();identifiers=set()
    for row in claims:
        if (type(row) is not dict or set(row)!={'id','entity'} or type(row['entity']) is not str
                or row['entity'] not in ('ParameterPreset','GameParameter') or row['entity'] in roles
                or _guid(row['id'])!=row['id'] or row['id'] in identifiers or row['id'] in known):
            raise ValueError('Exact distinct new parameter roles; no existing GUID adoption')
        roles.add(row['entity']);identifiers.add(row['id'])
    claims.sort(key=lambda row:row['entity']);source,digest=parameter_object_source()
    identity=original['project_identity']
    script='(function(){\n'+source+'\nreturn JSON.stringify(readParameterObjects('+_encode(identity).decode('ascii')+','+_encode(claims).decode('ascii')+'));\n})()'
    return dict(script=script,reader_sha256=digest,identity=_clone(identity),created=claims,
        contract_sha256=contract['contract_sha256'],authoring_authorized=False,native_qualified=False)


class ParameterObjectCaptureError(ValueError):
    def __init__(self,message,details):super().__init__(message);self.details=details


def _reply_data(reply):
    if reply.errors or type(reply.value) is not str:raise ValueError('Error-free complete parameter JSON value required')
    def pairs(rows):
        result={}
        for key,value in rows:
            if key in result:raise ValueError('Duplicate parameter SDK observation field')
            result[key]=value
        return result
    def constant(value):raise ValueError('Nonfinite parameter JSON constant refused')
    return _sdk_data(json.loads(reply.value,object_pairs_hook=pairs,parse_constant=constant))


def _validate_report(report,prepared):
    keys={'schema','complete','truncated','problems','passes','objects','identities','unavailable_defaults',
        'default_metadata_complete','writes_performed','authoring_authorized','native_qualified','release_authorized','write_hash'}
    if (type(report) is not dict or set(report)!=keys or type(report['schema']) is not int or report['schema']!=1
            or report['complete'] is not True or report['truncated'] is not False or report['problems']!=[]
            or any(report[key] is not False for key in ('writes_performed','authoring_authorized','native_qualified','release_authorized'))
            or report['write_hash'] is not None):
        raise ValueError('Complete fixed readonly parameter observation required')
    passes=report['passes'];identities=report['identities']
    if type(passes) is not list or len(passes)!=2 or _encode(passes[0])!=_encode(passes[1]):
        raise ValueError('Matching complete parameter observation passes required')
    if type(identities) is not list or not identities or len(identities)>4096:
        raise ValueError('Bounded parameter live identities required')
    identity=prepared['identity'];build=None
    for row in identities:
        if (type(row) is not dict or set(row)!=set(identity)|{'build'} or any(row[key]!=value for key,value in identity.items())
                or type(row['build']) is not int or row['build']<0 or build is not None and row['build']!=build):
            raise ValueError('Parameter runtime identity/version/build differs')
        build=row['build']
    unavailable=[]
    for index,part in enumerate(passes):
        if (type(part) is not dict or set(part)!={'documents','objects'} or type(part['documents']) is not dict
                or set(part['documents'])!={'ParameterPreset','GameParameter'}
                or any(type(text) is not str or not text or len(text)>65536 for text in part['documents'].values())
                or type(part['objects']) is not list or len(part['objects'])!=2):
            raise ValueError('Complete parameter model documents and pair required')
        claimed={(row['entity'],row['id']) for row in prepared['created']};found=set()
        for row in part['objects']:
            if (type(row) is not dict or set(row)!={'id','entity','isValid','properties','relationships'}
                    or type(row['entity']) is not str or type(row['id']) is not str or row['isValid'] is not True
                    or type(row['properties']) is not dict or type(row['relationships']) is not dict):
                raise ValueError('Complete SDK parameter object maps required')
            found.add((row['entity'],row['id']))
            props=row['properties'];links=row['relationships']
            required={'name'} if row['entity']=='ParameterPreset' else {'parameterType','minimum','maximum','initialValue','isGlobal','enumerationLabels'}
            rels={'folder','parameter'} if row['entity']=='ParameterPreset' else {'presetOwner'}
            if (not required<=set(props) or not rels<=set(links) or not 0<len(props)<=128 or not 0<len(links)<=128
                    or any(not name or len(name)>256 or name in ('parent','dump','toString','__proto__','constructor','prototype')
                        for name in list(props)+list(links))):
                raise ValueError('Complete known parameter descriptor map required')
            for name,prop in row['properties'].items():
                _property_descriptor(name,prop)
                if prop.get('value_type')=='undefined' and (row['entity']!='GameParameter'
                        or props['parameterType'].get('value') not in (0,1)
                        or type(props['parameterType'].get('value')) is bool):
                    raise ValueError('Active parameter labels unavailable')
                if prop.get('default_value_type')=='undefined':unavailable.append(dict(pass_=index,id=row['id'],property=name))
            for link in links.values():_relationship(link)
        if found!=claimed:raise ValueError('SDK parameter pair differs from recorded creation roles')
    expected=[{'pass':row['pass_'],'id':row['id'],'property':row['property']} for row in unavailable]
    expected.sort(key=lambda row:(row['pass'],row['id'],row['property']))
    if (report['unavailable_defaults']!=expected or report['default_metadata_complete'] is not (not expected)
            or _encode(report['objects'])!=_encode(passes[-1]['objects'])):
        raise ValueError('Complete parameter default/object observations differ')


def capture_parameter_objects(adapter,contract,created,*,guard):
    evidence=dict(phase='prepare',complete=False,read_reports=[],transport_replies=[],identity_observations=[],
        authoring_authorized=False,native_qualified=False,release_authorized=False,writes_performed=False)
    try:
        if not callable(guard):raise ValueError('Original readonly parameter host guard required')
        prepared=prepare_parameter_object_read(contract,created);binding=(_encode(contract),_encode(created))
        evidence['reader_sha256']=prepared['reader_sha256'];source=parameter_object_source()
        if source[1]!=prepared['reader_sha256']:raise ValueError('Parameter reader source changed after script preparation')
        original=_identity(adapter)
        if any(original[key]!=value for key,value in prepared['identity'].items()):raise ValueError('Parameter contract differs from live project identity')
        def gate():
            def unchanged():
                if (_encode(contract)!=binding[0] or _encode(created)!=binding[1] or parameter_object_source()!=source):
                    raise ValueError('Original parameter reader/source/contract/roles changed')
            unchanged();current=_identity(adapter);evidence['identity_observations'].append(current)
            if current!=original or guard() is not True:raise ValueError('Original live parameter guard refused or project changed')
            unchanged();current=_identity(adapter);evidence['identity_observations'].append(current)
            if current!=original:raise ValueError('Parameter project changed during guard')
        with adapter._client.local_read_session() as session:
            evidence['connection_session']=_clone(session);gate()
            for index in range(2):
                evidence['phase']='read_'+str(index);gate()
                reply=adapter._client.evaluate(prepared['script'],kind='read')
                if type(reply) is not FmodReply:raise ValueError('Original complete FMOD reply required')
                evidence['transport_replies'].append(_clone(capture_reply_evidence(reply)))
                report=_reply_data(reply);evidence['read_reports'].append(report)
                gate();_validate_report(report,prepared)
            if _encode(evidence['read_reports'][0])!=_encode(evidence['read_reports'][1]):
                raise ValueError('Parameter descriptors changed between fixed reads')
            evidence['phase']='session_exit';gate()
        evidence['phase']='complete';evidence['complete']=True;evidence['connection_session_checked']=True
        return dict(objects=_clone(evidence['read_reports'][-1]['objects']),evidence=evidence,
            reader_sha256=prepared['reader_sha256'],fixed_read_count=2,
            authoring_authorized=False,native_qualified=False,release_authorized=False)
    except BaseException as error:
        evidence['error']=dict(type=type(error).__name__,message=str(error))
        evidence['original_failure']=getattr(error,'details',None);evidence['raw_error_reply']=getattr(error,'raw_reply',None)
        error.parameter_object_capture=evidence
        if not isinstance(error,Exception):raise
        raise ParameterObjectCaptureError(str(error),evidence) from error


def capture_parameter_object_semantics(adapter,contract,before,after,created,*,guard):
    """Bind supplied physical DATA across fixed reads; never adopt it as native IO."""
    capture=None;original=None
    def state():return (_encode(contract),_encode(created),_encode(encode_parameter_metadata_layers(before)),_encode(encode_parameter_metadata_layers(after)))
    def unchanged():
        if state()!=original or guard() is not True or state()!=original:
            raise ValueError('Original physical parameter inputs/host guard changed')
        return True
    try:
        if not callable(guard):raise ValueError('Original physical parameter guard required')
        original=state()
        capture=capture_parameter_objects(adapter,contract,created,guard=unchanged)
        result=verify_parameter_metadata_semantics(contract,before,after,created,capture['objects'])
        unchanged()
        return dict(capture=capture,comparison=result,physical_data_components_match=True,
            authoring_authorized=False,native_qualified=False,release_authorized=False)
    except BaseException as error:
        details=dict(capture=capture,comparison_failure=getattr(error,'details',None),
            authoring_authorized=False,native_qualified=False,release_authorized=False)
        error.parameter_object_semantics=details
        if not isinstance(error,Exception):raise
        raise ParameterObjectCaptureError(str(error),details) from error
