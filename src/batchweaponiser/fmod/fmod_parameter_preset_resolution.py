"""Fixed read-only unique Preset lookup; no parameter creation or write authority."""
import json
import re
from copy import deepcopy

GUID=re.compile(r'\{[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}\}\Z')
MAX_PRESETS=10000

SCAN=r'''(function(){
var wanted=__DEFINITION__,m=studio.project.model.ParameterPreset;
if(!m||typeof m.findInstances!=="function")throw Error("Preset census unavailable");
var all=m.findInstances({includeDerivedTypes:false}),matches=[],seen={};
if(!all||typeof all.length!=="number"||all.length<0||all.length>10000||Math.floor(all.length)!==all.length)throw Error("Preset census incomplete/over limit");
var guid=/^\{[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}\}$/;
for(var i=0;i<all.length;i++){
 var p=all[i];if(!p||typeof p.isValid!=="boolean")throw Error("Preset validity unknown");
 if(!p.isValid)continue;
 if(p.entity!=="ParameterPreset"||!guid.test(String(p.id)))throw Error("Preset identity invalid");
 var id=String(p.id).toLowerCase();if(seen[id])throw Error("Duplicate Preset identity");seen[id]=true;
 var d=p.parameter;if(!d||d.isValid!==true||d.entity!=="GameParameter"||!guid.test(String(d.id)))throw Error("Preset definition unreadable");
 if(String(d.id).toLowerCase()===wanted.toLowerCase()){
  var path=typeof p.getPath==="function"?p.getPath():null;
  if(path!==null&&path!==undefined&&(typeof path!=="string"||!path))throw Error("Preset path unreadable");
  matches.push({preset_ref:String(p.id),preset_path:path||String(p.id),parameter_id:String(d.id)});
 }
}
matches.sort(function(a,b){return a.preset_ref<b.preset_ref?-1:a.preset_ref>b.preset_ref?1:0;});
return JSON.stringify({complete:true,scanned:all.length,matches:matches});})()'''


def resolve_unique_parameter_preset(adapter,ref):
    def identity():
        info=adapter.check_connection();details=info.details or {}
        if (info.connected is not True or info.target!='fmod' or not info.project_path
                or not info.project_key or not info.tool_version or not GUID.fullmatch(str(details.get('workspace_id') or ''))):
            raise ValueError('Parameter resolution requires known live project/workspace/version identity')
        return dict(path=info.project_path,key=info.project_key,workspace=details['workspace_id'],
            version=info.tool_version,version_tuple=list(info.version_tuple),application=details.get('application_path'))
    before=identity();definition=adapter.resolve(ref)
    if (type(definition) is not dict or definition.get('entity')!='GameParameter'
            or not GUID.fullmatch(str(definition.get('id') or ''))):
        raise ValueError('Parameter Preset resolution requires an exact existing GameParameter')
    observed=[]
    for _ in range(2):
        value=adapter._client.evaluate(SCAN.replace('__DEFINITION__',json.dumps(definition['id'])),kind='read').json()
        if (type(value) is not dict or set(value)!={'complete','scanned','matches'} or value['complete'] is not True
                or type(value['scanned']) is not int or not 0<=value['scanned']<=MAX_PRESETS or type(value['matches']) is not list):
            raise ValueError('Parameter Preset census is incomplete or malformed')
        ids=set()
        for row in value['matches']:
            if (type(row) is not dict or set(row)!={'preset_ref','preset_path','parameter_id'}
                    or not GUID.fullmatch(str(row['preset_ref'])) or not GUID.fullmatch(str(row['parameter_id']))
                    or row['parameter_id'].lower()!=definition['id'].lower()
                    or type(row['preset_path']) is not str or not row['preset_path']
                    or row['preset_ref'].lower() in ids):raise ValueError('Parameter Preset match has invalid/duplicate identity')
            ids.add(row['preset_ref'].lower())
        if len(value['matches'])>value['scanned']:raise ValueError('Parameter Preset match count exceeds census')
        observed.append(deepcopy(value))
        if adapter.resolve(ref)!=definition or identity()!=before:
            raise ValueError('Project or parameter definition changed during Preset resolution')
    if observed[0]!=observed[1]:raise ValueError('Parameter Preset mapping changed during resolution')
    if len(observed[-1]['matches'])!=1:
        raise ValueError('GameParameter requires exactly one existing ParameterPreset; specify an exact Preset when missing or ambiguous')
    selected=observed[-1]['matches'][0];preset=adapter.resolve(selected['preset_ref'])
    if (not preset or preset.get('entity')!='ParameterPreset' or preset.get('id')!=selected['preset_ref']
            or (preset.get('path') or preset['id'])!=selected['preset_path']):
        raise ValueError('Selected ParameterPreset disappeared or changed type')
    if adapter.resolve(ref)!=definition or identity()!=before:raise ValueError('Parameter resolution final identity changed')
    return {**selected,'complete':True}
