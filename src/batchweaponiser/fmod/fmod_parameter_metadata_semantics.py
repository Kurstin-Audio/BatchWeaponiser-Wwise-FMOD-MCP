"""Complete parameter XML/SDK DATA comparison; never SDK or write authority.

The owning host must independently collect and bind the full SDK descriptors.
Caller-supplied descriptors are not proof of native defaults, completeness or
causality. Omitted XML values require a known, equal default; no inferred zero.
"""
from decimal import Decimal,InvalidOperation
import math
import re

from batchweaponiser.fmod.fmod_parameter_definition_delta import _clone
from batchweaponiser.fmod.fmod_parameter_definition_runtime import prepare_parameter_definition_runtime
from batchweaponiser.fmod.fmod_parameter_metadata import (verify_parameter_metadata_preservation,
    encode_parameter_metadata_layers)
from batchweaponiser.fmod.fmod_metadata_semantics import _inventory
from batchweaponiser.fmod.fmod_audio_consumers import _guid
from batchweaponiser.fmod.fmod_source_sync import _hash
from batchweaponiser.fmod.fmod_source_sync_backup import _encode

MAX_SDK_BYTES=2*1024*1024-8192
_NUMBER=re.compile(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?\Z')
_TYPES={'UserContinuous':0,'UserDiscrete':1,'UserEnumeration':2}


class ParameterMetadataSemanticsError(ValueError):
    def __init__(self,message,details):super().__init__(message);self.details=details


def _sdk_data(value):
    work=[value];nodes=0;characters=0
    while work:
        item=work.pop();kind=type(item);nodes+=1
        if nodes>20000:raise ValueError('Parameter SDK descriptor node budget exceeded')
        if kind is dict:
            if len(item)>20000:raise ValueError('Parameter SDK descriptor map budget exceeded')
            if any(type(key) is not str for key in item):raise ValueError('Exact SDK descriptor keys required')
            work.extend(item);work.extend(item.values())
        elif kind is list:
            if len(item)>20000:raise ValueError('Parameter SDK descriptor list budget exceeded')
            work.extend(item)
        elif kind is str:
            characters+=len(item)
            if characters>MAX_SDK_BYTES:raise ValueError('Parameter SDK descriptor character budget exceeded')
            item.encode('utf-8')
        elif kind is int or kind is float:
            try:valid=math.isfinite(item)
            except OverflowError:valid=False
            if not valid or kind is float and item==0 and math.copysign(1,item)<0:
                raise ValueError('Finite non-negative-zero SDK values required')
        elif item is not None and kind is not bool:raise ValueError('Only exact literal SDK descriptors supported')
        if characters>MAX_SDK_BYTES:raise ValueError('Parameter SDK descriptor character budget exceeded')
    result=_clone(value)
    if len(_encode(result))>MAX_SDK_BYTES:raise ValueError('Parameter SDK descriptor byte budget exceeded')
    return result


def _keys(value,keys):
    if type(value) is not dict or set(value)!=set(keys):raise ValueError('Complete exact parameter SDK fields required')


def _same(left,right):
    if type(left) is bool or type(right) is bool:return type(left) is type(right) and left is right
    if type(left) in (int,float) and type(right) in (int,float):return left==right
    if type(left) is list and type(right) is list:
        return len(left)==len(right) and all(_same(a,b) for a,b in zip(left,right))
    return type(left) is type(right) and left==right


def _kind(value):
    if value is None or type(value) is list:return 'object'
    return 'boolean' if type(value) is bool else 'number' if type(value) in (int,float) else 'string'


def _property_descriptor(name,prop):
    if type(prop) is not dict:raise ValueError('Complete SDK property descriptor required')
    absent=prop.get('default_value_type')=='undefined'
    if 'value_type' in prop:
        _keys(prop,{'data_type','value_type','direct_type','default_value_type'}|(set() if absent else {'default_value'}))
        if (name!='enumerationLabels' or prop['value_type']!='undefined' or prop['direct_type']!='undefined'
                or type(prop['data_type']) is not str or not prop['data_type']):
            raise ValueError('Only explicit inactive label unavailability is supported')
        if not absent and (type(prop['default_value']) not in (type(None),list)
                or type(prop['default_value']) is list and any(type(label) is not str for label in prop['default_value'])
                or prop['default_value_type']!=_kind(prop['default_value'])):
            raise ValueError('Inactive label default descriptor differs')
        return prop
    _keys(prop,{'data_type','value','direct','default_value_type'}|(set() if absent else {'default_value'}))
    if type(prop['data_type']) is not str or not prop['data_type'] or not _same(prop['value'],prop['direct']):
        raise ValueError('SDK property type/direct value disagrees: '+name)
    for value in (prop['value'],) if absent else (prop['value'],prop['default_value']):
        if type(value) is dict or type(value) is list and (name!='enumerationLabels'
                or any(type(label) is not str for label in value)):
            raise ValueError('Unknown parameter property representation: '+name)
    if not absent and prop['default_value_type']!=_kind(prop['default_value']):
        raise ValueError('SDK default literal type disagrees: '+name)
    return prop


def _values(field,name,tag):
    child_tag='value' if tag=='property' else 'destination'
    if (field['tag']!=tag or field['attributes']!={'name':name}
            or field['text'] is not None or field['tail'] is not None):
        raise ValueError('Unknown parameter XML field markup: '+name)
    result=[]
    for child in field['children']:
        if (child['tag']!=child_tag or child['attributes'] or child['children']
                or child['tail'] is not None or child['text'] is not None and type(child['text']) is not str):
            raise ValueError('Unknown parameter XML leaf markup: '+name)
        result.append(child['text'])
    return result


def _physical_value(field,name,expected):
    values=_values(field,name,'property')
    if type(expected) is list:
        return [text if text is not None else '' for text in values]
    if not values and expected in (None,''):return expected
    if len(values)!=1:raise ValueError('Exact scalar parameter XML value required: '+name)
    text=values[0]
    if type(expected) is str:return '' if text is None else text
    if type(expected) is bool:
        if text not in ('true','false'):raise ValueError('Exact parameter XML boolean required: '+name)
        return text=='true'
    if type(expected) in (int,float):
        if type(text) is not str or not _NUMBER.fullmatch(text):raise ValueError('Exact parameter XML number required: '+name)
        try:
            decimal=Decimal(text)
            if not decimal.is_finite() or decimal.is_zero() and decimal.is_signed():raise ValueError('Negative-zero/nonfinite XML number')
            if type(expected) is int:
                if decimal!=Decimal(expected):raise ValueError('Integral parameter XML value differs: '+name)
                return expected
            number=float(text)
            if not math.isfinite(number) or number==0 and not decimal.is_zero():raise ValueError('XML number overflow/underflow')
            return number
        except InvalidOperation as error:raise ValueError('Invalid parameter XML number') from error
    raise ValueError('Unknown parameter XML scalar representation: '+name)


def _relationship(value):
    if type(value) is not dict:raise ValueError('Complete SDK parameter relationship required')
    kind=value.get('cardinality')
    if kind not in ('ToOne','ToMany'):raise ValueError('Unknown parameter relationship cardinality')
    _keys(value,{'cardinality','destinations','direct'}|({'ordered'} if kind=='ToMany' else set()))
    if type(value['destinations']) is not list:raise ValueError('Complete parameter destinations required')
    result=[]
    for row in value['destinations']:
        _keys(row,{'id','entity','isValid'})
        if row['isValid'] is not True or type(row['entity']) is not str or not row['entity']:
            raise ValueError('Live typed parameter relationship destination required')
        if _guid(row['id'])!=row['id']:raise ValueError('Canonical parameter destination GUID required')
        result.append(row)
    if len({row['id'] for row in result})!=len(result):raise ValueError('Duplicate parameter destination')
    if kind=='ToOne':
        if len(result)>1 or value['direct']!=(result[0] if result else None):raise ValueError('Parameter ToOne/direct disagrees')
    elif (type(value['ordered']) is not bool or value['direct']!=result
            or not value['ordered'] and [row['id'] for row in result]!=sorted(row['id'] for row in result)):
        raise ValueError('Parameter ToMany/direct/order disagrees')
    return result


def verify_parameter_metadata_semantics(contract,before,after,created,sdk_objects):
    """Compare complete DATA without blessing its producer or granting writes."""
    report=dict(schema=1,data_only=True,parameter_properties_match=False,parameter_relationships_match=False,
        sdk_diagnostic_complete=False,metadata_diagnostic_complete=False,
        defaulted_fields=[],inverse_fields=[],inactive_fields=[],new_object_properties_qualified=False,
        causal_ownership_qualified=False,authoring_authorized=False,rollback_authorized=False,
        native_qualified=False,public_execution_qualified=False,release_authorized=False)
    try:
        prepared=prepare_parameter_definition_runtime(contract);intent=prepared['contract']['intent']
        report['preservation']=verify_parameter_metadata_preservation(contract,before,after,created)
        data=_sdk_data(sdk_objects);report['sdk_objects']=data;report['sdk_diagnostic_complete']=True
        if type(data) is not list or len(data)!=2:raise ValueError('Complete recorded SDK parameter pair required')
        roles={row['entity']:row['id'] for row in created}
        if len(set(roles.values()))!=2:raise ValueError('Parameter role GUIDs must be distinct')
        inventory=_inventory(after['merged']);old=_inventory(before['merged'])
        models={row['attributes']['serializationModel'] for row in old['documents'].values()}
        if len(models)!=1:raise ValueError('Single known baseline serialization model required')
        expected=dict(parameterType=_TYPES[intent['definition']['parameter_type']],
            minimum=intent['definition']['minimum'],maximum=intent['definition']['maximum'],
            initialValue=intent['definition']['initial_value'],isGlobal=intent['definition']['is_global'],
            enumerationLabels=intent['definition']['enumeration_labels'])
        seen=set()
        for sdk in data:
            _keys(sdk,{'id','entity','isValid','properties','relationships'})
            entity=sdk['entity'];identifier=sdk['id']
            if entity not in roles or identifier!=roles[entity] or entity in seen or sdk['isValid'] is not True:
                raise ValueError('SDK objects differ from exact live recorded pair')
            seen.add(entity);row=inventory['objects'][identifier];document=inventory['documents'][row['file']]
            if (row['class']!=entity or row['attributes']!={'class':entity,'id':identifier}
                    or row['text'] is not None or row['tail'] is not None
                    or document['attributes']!={'serializationModel':next(iter(models))}):
                raise ValueError('Unknown new parameter XML object/document markup')
            properties=sdk['properties'];relations=sdk['relationships']
            if (type(properties) is not dict or not 0<len(properties)<=128
                    or type(relations) is not dict or not 0<len(relations)<=128):
                raise ValueError('Complete bounded parameter property/relationship maps required')
            if any(not name or len(name)>256 or name in ('parent','dump','toString','__proto__','constructor','prototype')
                    for name in list(properties)+list(relations)):
                raise ValueError('Unknown/reserved parameter SDK field name')
            critical={'name':intent['name']} if entity=='ParameterPreset' else expected
            if not set(critical)<=set(properties):raise ValueError('SDK parameter definition fields missing')
            for name,prop in properties.items():
                _property_descriptor(name,prop)
                if prop.get('value_type')=='undefined':
                    if (entity!='GameParameter' or name!='enumerationLabels'
                            or intent['definition']['parameter_type']=='UserEnumeration'
                            or 'property:'+name in row['fields']):
                        raise ValueError('Unavailable active/serialized parameter labels refused')
                    report['inactive_fields'].append(dict(id=identifier,field=name,observed_type='undefined'))
                    continue
                if name in critical:
                    if not _same(prop['value'],critical[name]):raise ValueError('Requested parameter field differs: '+name)
                elif prop['default_value_type']=='undefined' or not _same(prop['value'],prop['default_value']):
                    raise ValueError('Unrequested parameter field is not a known default: '+name)
                physical=row['fields'].get('property:'+name)
                if physical is None:
                    if prop['default_value_type']=='undefined' or not _same(prop['value'],prop['default_value']):
                        raise ValueError('Omitted parameter XML default is unknown or differs: '+name)
                    report['defaulted_fields'].append(dict(id=identifier,field=name))
                elif not _same(_physical_value(physical,name,prop['value']),prop['value']):
                    raise ValueError('Parameter XML/runtime property differs: '+name)
            parent_entity=next(node['entity'] for node in prepared['contract']['baseline']['nodes'] if node['id']==intent['parent_ref'])
            endpoints=({'folder':(intent['parent_ref'],parent_entity),'parameter':(roles['GameParameter'],'GameParameter')}
                if entity=='ParameterPreset' else {'presetOwner':(roles['ParameterPreset'],'ParameterPreset')})
            if not set(endpoints)<=set(relations):raise ValueError('Required SDK parameter ownership relationship missing')
            for name,relation in relations.items():
                destinations=_relationship(relation)
                if name in endpoints:
                    ref,kind=endpoints[name]
                    if relation['cardinality']!='ToOne' or destinations!=[dict(id=ref,entity=kind,isValid=True)]:
                        raise ValueError('Exact parameter ownership relationship differs: '+name)
                elif destinations:raise ValueError('New parameter has an undeclared consumer/relationship: '+name)
                physical=row['fields'].get('relationship:'+name)
                if physical is None:
                    if entity=='GameParameter' and name=='presetOwner':
                        report['inverse_fields'].append(dict(id=identifier,field=name))
                    elif destinations:raise ValueError('Nonempty parameter XML relationship missing: '+name)
                else:
                    actual=[_guid(text) for text in _values(physical,name,'relationship')]
                    if actual!=[dest['id'] for dest in destinations]:raise ValueError('XML/SDK relationship destinations differ: '+name)
            allowed={'property:'+name for name in properties}|{'relationship:'+name for name in relations}
            if set(row['fields'])-allowed:raise ValueError('Unknown/uncaptured parameter XML field')
        report.update(parameter_properties_match=True,parameter_relationships_match=True,
            metadata_diagnostic_complete=True,
            sdk_objects_sha256=_hash(data),contract_sha256=prepared['contract']['contract_sha256'])
        return report
    except BaseException as error:
        report['error']=dict(type=type(error).__name__,message=str(error));report['original_failure']=getattr(error,'details',None)
        report['diagnostic_complete']=False
        try:
            report['before_layers']=encode_parameter_metadata_layers(before)
            report['after_layers']=encode_parameter_metadata_layers(after);report['created']=_clone(created)
            report['metadata_diagnostic_complete']=True
            report['diagnostic_complete']=report['sdk_diagnostic_complete']
        except BaseException as diagnostic_error:report['diagnostic_error']=dict(type=type(diagnostic_error).__name__,message=str(diagnostic_error))
        error.parameter_metadata_semantics=report
        error.parameter_metadata_semantics_inputs=(contract,before,after,created,sdk_objects)
        if not isinstance(error,Exception):raise
        raise ParameterMetadataSemanticsError(str(error),report) from error
