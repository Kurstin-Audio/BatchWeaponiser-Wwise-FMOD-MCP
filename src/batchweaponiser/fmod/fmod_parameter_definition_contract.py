"""Pure parameter-creation scope/CAS compiler; not a writer or authority gate.

Observations and scope are DATA, not evidence that Studio was actually read or
that a human approved anything. A future original host must obtain both through
its fixed reader and separately bind source/project/Metadata/Token/lease.
"""
import hashlib
import json
import math
from pathlib import PureWindowsPath,PurePosixPath
import re

from batchweaponiser.fmod.fmod_parameter_definition_intent import normalize_parameter_definition_intent,_path,_GUID,_HASH

MAX_NODES=10000


def _json(value):return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False)
def _hash(value):return hashlib.sha256(_json(value).encode('ascii')).hexdigest()


def _guid(value):
    if type(value) is not str or not _GUID.fullmatch(value):raise ValueError('Exact namespace GUID required')
    return value.lower()


def _digest(value):
    if type(value) is not str or not _HASH.fullmatch(value):raise ValueError('Complete namespace/source hash required')
    return value


def _keys(value,keys):
    if type(value) is not dict or any(type(key) is not str for key in value) or set(value)!=set(keys):
        raise ValueError('Complete exact literal namespace/scope fields required')


def _definition(value):
    _keys(value,('parameter_type','is_global','minimum','maximum','initial_value','enumeration_labels'))
    kind=value['parameter_type'];labels=value['enumeration_labels']
    if (type(kind) is not str or not kind or type(value['is_global']) is not bool
            or type(labels) is not list or any(type(label) is not str for label in labels)):
        raise ValueError('Readable complete existing parameter definition required')
    for key in ('minimum','maximum','initial_value'):
        item=value[key]
        if type(item) not in (int,float):raise ValueError('Readable finite parameter definition required')
        try:finite=math.isfinite(item)
        except (ValueError,OverflowError):finite=False
        if not finite:raise ValueError('Readable finite parameter definition required')
    # Preserve existing definitions, including native types outside creation's
    # user-only whitelist. This census never grants their modification.
    return {**value,'enumeration_labels':list(labels)}


def _project_identity(identity):
    _keys(identity,('project_path','workspace_id','studio_version'))
    path=identity['project_path'];version=identity['studio_version']
    if (type(path) is not str or not path or any(ord(char)<32 or 0xD800<=ord(char)<=0xDFFF for char in path)
            or not (PureWindowsPath(path).is_absolute() or PurePosixPath(path).is_absolute())
            or PureWindowsPath(path).suffix.lower()!='.fspro'
            or type(version) is not str or not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+',version)):
        raise ValueError('Exact known project path and Studio version required')
    return {**identity,'workspace_id':_guid(identity['workspace_id'])}


def normalize_parameter_namespace(payload,*,reader_sha256,_allow_owned_dirty=False):
    if type(_allow_owned_dirty) is not bool:raise ValueError('Exact private post-write observation selection required')
    _keys(payload,('schema','complete','truncated','problems','project_identity','project_state','reader_sha256','root_id','nodes'))
    if (type(payload['schema']) is not str or payload['schema']!='parameter_namespace_v1_candidate' or payload['complete'] is not True
            or payload['truncated'] is not False or type(payload['problems']) is not list or payload['problems']):
        raise ValueError('Complete untruncated parameter namespace required')
    source=_digest(reader_sha256)
    if _digest(payload['reader_sha256'])!=source:raise ValueError('Fixed parameter reader identity changed')
    project=_project_identity(payload['project_identity']);state=payload['project_state']
    _keys(state,('readable','saved','dirty'))
    if (state['readable'] is not True or state['saved'] is not True or type(state['dirty']) is not bool
            or state['dirty'] and not _allow_owned_dirty):
        raise ValueError('Readable saved clean project required')
    raw=payload['nodes']
    if type(raw) is not list or not 1<=len(raw)<=MAX_NODES:raise ValueError('Bounded complete parameter census required')
    nodes=[];ids=set();paths=set();definition_ids=set();root_id=_guid(payload['root_id'])
    for supplied in raw:
        if type(supplied) is not dict:raise ValueError('Literal parameter namespace node required')
        entity=supplied.get('entity')
        if type(entity) is not str or entity not in ('MasterParameterPresetFolder','ParameterPresetFolder','ParameterPreset'):
            raise ValueError('Unknown parameter namespace entity')
        fields=('id','entity','parent_id','path','name')
        _keys(supplied,(*fields,'parameter_id','definition') if entity=='ParameterPreset' else fields)
        node={key:supplied[key] for key in fields};node['id']=_guid(node['id']);node['path']=_path(node['path'])
        if type(node['name']) is not str:raise ValueError('Exact parameter node name required')
        node['parent_id']=None if node['parent_id'] is None else _guid(node['parent_id'])
        if node['id'] in ids or node['path'].casefold() in paths:raise ValueError('Duplicate namespace GUID or path')
        ids.add(node['id']);paths.add(node['path'].casefold())
        if entity=='ParameterPreset':
            parameter_id=_guid(supplied['parameter_id'])
            if parameter_id in definition_ids:raise ValueError('Aliased parameter definition is not a unique creation namespace')
            definition_ids.add(parameter_id);node.update(parameter_id=parameter_id,definition=_definition(supplied['definition']))
        nodes.append(node)
    if ids & definition_ids:raise ValueError('Parameter definition GUID aliases a namespace object')
    if project['workspace_id'] in ids|definition_ids:
        raise ValueError('Workspace GUID aliases a parameter namespace object or definition')
    by_id={node['id']:node for node in nodes};root=by_id.get(root_id)
    if (root is None or root['entity']!='MasterParameterPresetFolder' or root['path']!='parameter:/'
            or root['parent_id'] is not None or sum(n['entity']=='MasterParameterPresetFolder' for n in nodes)!=1):
        raise ValueError('Exact sole parameter namespace root required')
    children={}
    for node in nodes:
        if node is root:continue
        parent=by_id.get(node['parent_id'])
        if parent is None or parent['entity'] not in ('MasterParameterPresetFolder','ParameterPresetFolder'):
            raise ValueError('Parameter namespace parent must be an exact existing folder')
        expected=parent['path']+('' if parent is root else '/')+node['name']
        if node['path']!=expected or node['name'] in ('','.','..') or '/' in node['name']:
            raise ValueError('Parameter namespace path disagrees with parent/name')
        children.setdefault(parent['id'],[]).append(node['id'])
    # One complete traversal, not a repeated ancestor walk for every node.
    # All parent/name/path checks above remain independent and exhaustive.
    pending=[root_id];seen=set()
    while pending:
        identifier=pending.pop()
        if identifier in seen:raise ValueError('Cyclic parameter namespace refused')
        seen.add(identifier);pending.extend(children.get(identifier,()))
    if len(seen)!=len(nodes):raise ValueError('Disconnected/cyclic parameter namespace refused')
    result=dict(schema=payload['schema'],complete=True,truncated=False,problems=[],reader_sha256=source,
        project_identity=project,project_state=dict(state),root_id=root_id,nodes=sorted(nodes,key=lambda n:n['id']))
    return {**result,'namespace_sha256':_hash(result)}


def compile_parameter_creation_contract(spec,authorization_scope,observations,*,reader_sha256):
    intent=normalize_parameter_definition_intent(spec)
    if type(observations) is not list or len(observations)!=2:raise ValueError('Two independent fixed-reader observations required')
    before,after=[normalize_parameter_namespace(row,reader_sha256=reader_sha256) for row in observations]
    if before['namespace_sha256']!=after['namespace_sha256']:
        raise ValueError('Parameter namespace/project/state changed between observations')
    if before['namespace_sha256']!=intent['parent_namespace_sha256']:
        raise ValueError('Parameter creation namespace CAS differs from reviewed intent')
    parents=[n for n in before['nodes'] if n['id']==intent['parent_ref'] and n['path']==intent['parent_path']
        and n['entity'] in ('MasterParameterPresetFolder','ParameterPresetFolder')]
    if len(parents)!=1:raise ValueError('Exact existing parent GUID/path required; no inferred parent or folder creation')
    target=intent['parameter_path'].casefold()
    if any(n['path'].casefold()==target for n in before['nodes']):raise ValueError('New parameter target already exists; overwrite/adoption refused')
    _keys(authorization_scope,('schema','create_parameters','existing_objects','deletions','event_attachments'))
    if type(authorization_scope['schema']) is not int or authorization_scope['schema']!=1:
        raise ValueError('Exact independent parameter creation scope required')
    for key in ('existing_objects','deletions','event_attachments'):
        if type(authorization_scope[key]) is not list or authorization_scope[key]:
            raise ValueError('No existing-object edits, deletions or event attachments are allowed')
    grants=authorization_scope['create_parameters']
    if type(grants) is not list or len(grants)!=1:raise ValueError('One exact independently granted new parameter required')
    grant=grants[0]
    _keys(grant,('parent_ref','parent_path','parameter_path','entities','definition'))
    entities=grant['entities']
    if (type(entities) is not list or len(entities)!=2 or any(type(item) is not str for item in entities)
            or set(entities)!={'GameParameter','ParameterPreset'}):raise ValueError('Both exact owned parameter creation types required')
    normalized_grant=dict(parent_ref=_guid(grant['parent_ref']),parent_path=_path(grant['parent_path']),
        parameter_path=_path(grant['parameter_path']),entities=sorted(entities),definition=_definition(grant['definition']))
    expected={key:intent[key] for key in ('parent_ref','parent_path','parameter_path')}
    expected.update(entities=['GameParameter','ParameterPreset'],definition=intent['definition'])
    if _json(normalized_grant)!=_json(expected):raise ValueError('New parameter definition exceeds independent exact scope')
    scope=dict(schema=1,create_parameters=[normalized_grant],existing_objects=[],deletions=[],event_attachments=[])
    contract=dict(schema='private_parameter_definition_creation_contract_v1',intent=intent,authorization_scope=scope,
        authorization_scope_sha256=_hash(scope),baseline=before,
        observation_sha256=[before['namespace_sha256'],after['namespace_sha256']],
        authoring_authorized=False,operation_registered=False,native_qualified=False,release_authorized=False,
        sdk_creation_qualified=False,observation_causality_qualified=False)
    return {**contract,'contract_sha256':_hash(contract)}
