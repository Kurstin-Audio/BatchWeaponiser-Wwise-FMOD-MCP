"""Pure exact creation delta. Never SDK ownership, Metadata or rollback authority."""
import math

from batchweaponiser.fmod.fmod_parameter_definition_contract import (
    compile_parameter_creation_contract,normalize_parameter_namespace,_json,_guid,_keys)
from batchweaponiser.fmod.fmod_parameter_definition_intent import normalize_parameter_definition_intent


def _clone(value,stack=None,depth=0):
    """Only closed JSON data; no deepcopy/reduce/equality hooks on foreign input."""
    if depth>64:raise ValueError('Bounded literal parameter creation data required')
    kind=type(value)
    if value is None or kind in (str,bool,int):return value
    if kind is float and math.isfinite(value):return value
    if kind not in (dict,list):raise ValueError('Exact finite JSON parameter creation data required')
    stack=set() if stack is None else stack
    if id(value) in stack:raise ValueError('Cyclic parameter creation data refused')
    stack.add(id(value))
    try:
        if kind is list:return [_clone(item,stack,depth+1) for item in value]
        if any(type(key) is not str for key in value):raise ValueError('Literal parameter creation field names required')
        return {key:_clone(item,stack,depth+1) for key,item in value.items()}
    finally:stack.remove(id(value))


def validate_parameter_creation_contract(contract,*,reader_sha256):
    """Rebuild DATA, not a signature, authenticated receipt or user permission."""
    supplied=_clone(contract)
    if type(supplied) is not dict:raise ValueError('Complete original parameter creation contract required')
    try:
        intent=supplied['intent'];definition=intent['definition']
        request={key:intent[key] for key in ('parameter_path','parent_ref','parent_path','parent_namespace_sha256')}
        request.update(parameter_type=definition['parameter_type'],is_global=definition['is_global'])
        if definition['parameter_type']=='UserEnumeration':
            labels=definition['enumeration_labels'];initial=definition['initial_value']
            if type(labels) is not list or type(initial) is not int or not 0<=initial<len(labels):
                raise ValueError('Exact original labeled parameter default required')
            request.update(enumeration_labels=labels,initial_label=labels[initial])
        else:request.update({key:definition[key] for key in ('minimum','maximum','initial_value')})
        if _json(normalize_parameter_definition_intent(request))!=_json(intent):
            raise ValueError('Original complete normalized parameter intent changed')
        baseline=dict(supplied['baseline']);baseline.pop('namespace_sha256')
        rebuilt=compile_parameter_creation_contract(request,supplied['authorization_scope'],[baseline,baseline],
            reader_sha256=reader_sha256)
        if _json(rebuilt)!=_json(supplied):raise ValueError('Original complete parameter creation contract changed')
        return rebuilt
    except (KeyError,TypeError,IndexError) as error:
        raise ValueError('Complete intact parameter creation contract required') from error


class ParameterCreationDeltaError(ValueError):
    def __init__(self,message,details):super().__init__(message);self.details=details


def verify_parameter_creation_delta(contract,after,created,*,reader_sha256):
    """Exact namespace DATA proof only; the host still owes full Metadata/CAS/lease.

    The host must retain original SDK reports before invoking this validator.
    Claimed created IDs are not causal ownership and never authorize deletion.
    """
    details=dict(phase='literal_inputs',contract=None,after=None,created=None,
        writes_may_have_applied=True,state_uncertain=True,native_qualified=False,
        authoring_authorized=False,sdk_calls_performed=False)
    try:
        details['contract']=_clone(contract);details['after']=_clone(after);details['created']=_clone(created)
        details['phase']='contract'
        original=validate_parameter_creation_contract(details['contract'],reader_sha256=reader_sha256)
        baseline=original['baseline'];intent=original['intent']
        details['phase']='post_namespace'
        observed=normalize_parameter_namespace(details['after'],reader_sha256=reader_sha256,_allow_owned_dirty=True)
        if (observed['project_identity']!=baseline['project_identity'] or observed['root_id']!=baseline['root_id']
                or observed['reader_sha256']!=baseline['reader_sha256']):
            raise ValueError('Project/root/fixed reader changed during parameter creation')
        details['phase']='created_claims'
        claims=details['created']
        if type(claims) is not list or len(claims)!=2:raise ValueError('Exactly one new Preset/Definition pair required')
        roles={}
        for claim in claims:
            _keys(claim,('id','entity'));entity=claim['entity']
            if type(entity) is not str or entity not in ('ParameterPreset','GameParameter') or entity in roles:
                raise ValueError('Exact distinct parameter creation roles required')
            roles[entity]=_guid(claim['id'])
        if len(set(roles.values()))!=2:raise ValueError('Created parameter GUIDs must be distinct')
        before={node['id']:node for node in baseline['nodes']};current={node['id']:node for node in observed['nodes']}
        old_ids=set(before)|{node['parameter_id'] for node in before.values() if node['entity']=='ParameterPreset'}
        if old_ids & set(roles.values()):raise ValueError('Created parameter claim adopts an existing GUID')
        details['phase']='complete_namespace_delta'
        if set(current)-set(before)!={roles['ParameterPreset']} or set(before)-set(current):
            raise ValueError('Parameter creation changed an undeclared namespace object set')
        if any(_json(current[ref])!=_json(node) for ref,node in before.items()):
            raise ValueError('Parameter creation changed an existing namespace object or definition')
        new=current[roles['ParameterPreset']]
        if (new['entity']!='ParameterPreset' or new['parent_id']!=intent['parent_ref']
                or new['path']!=intent['parameter_path'] or new['name']!=intent['name']
                or new['parameter_id']!=roles['GameParameter']):
            raise ValueError('Created parameter pair differs from exact parent/path/ownership roles')
        definition=new['definition']
        if definition['parameter_type']=='UserContinuous':
            # JSON's integer spelling of an exactly integral continuous value
            # has the same numeric meaning. Never round or use an epsilon.
            request={key:intent[key] for key in ('parameter_path','parent_ref','parent_path','parent_namespace_sha256')}
            request.update({key:definition[key] for key in ('parameter_type','is_global','minimum','maximum','initial_value')})
            definition=normalize_parameter_definition_intent(request)['definition']
            if new['definition']['enumeration_labels']:raise ValueError('Continuous parameter has unexpected labels')
        if _json(definition)!=_json(intent['definition']):raise ValueError('Created parameter definition values differ')
        return dict(data_only=True,parameter_namespace_delta_verified=True,contract_sha256=original['contract_sha256'],
            before_namespace_sha256=baseline['namespace_sha256'],after_namespace_sha256=observed['namespace_sha256'],
            created_objects=[dict(entity=entity,id=roles[entity]) for entity in ('ParameterPreset','GameParameter')],
            project_dirty_after=observed['project_state']['dirty'],observed_namespace=observed,
            ownership_causality_qualified=False,metadata_delta_qualified=False,rollback_authorized=False,
            authoring_authorized=False,sdk_creation_qualified=False,native_qualified=False,release_authorized=False)
    except (ValueError,TypeError,KeyError,IndexError) as error:
        raise ParameterCreationDeltaError(str(error),details) from error
