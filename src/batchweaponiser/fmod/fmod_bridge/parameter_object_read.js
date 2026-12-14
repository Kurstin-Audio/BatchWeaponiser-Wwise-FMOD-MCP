/* Fixed private parameter descriptor reader. Never a writer or ownership grant. */
function readParameterObjects(expected,claims) {
    return readParameterDescriptorProfile(expected,claims,"pair");
}
function readParameterState(expected) {
    return readParameterDescriptorProfile(expected,null,"state");
}
function readMetadataObjects(expected,claims) {
    return readParameterDescriptorProfile(expected,claims,"metadata");
}
function readParameterDescriptorProfile(expected,claims,profile) {
    "use strict";
    var LIMIT=2*1024*1024-8192,GUID=/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/i;
    var project=null,models=null,lookup=null,build=null,textSize=0,documentSize=0,literalVisits=0;
    var result={schema:1,complete:false,truncated:false,problems:[],passes:[],objects:[],
        identities:[],unavailable_defaults:[],default_metadata_complete:false,
        writes_performed:false,authoring_authorized:false,native_qualified:false,
        release_authorized:false,write_hash:null};
    var metadata=profile==="metadata",state=profile==="state",pins=Object.create(null),types=state?
        ["GameParameter","MasterParameterPresetFolder","ParameterPreset","ParameterPresetFolder"]:["GameParameter","ParameterPreset"];
    if(state)result.coverage=types.slice();
    function fail(message,budget){var error=Error(message);error.budget=budget===true;throw error;}
    function id(object){
        if(!object||typeof object.id!=="string"||!GUID.test(object.id)||typeof object.entity!=="string"||object.isValid!==true)
            fail("Live canonical parameter object identity unavailable");
        return {id:object.id.toLowerCase(),entity:object.entity,isValid:true};
    }
    function same(a,b){return JSON.stringify(a)===JSON.stringify(b);}
    function byteSize(text){var size=0;for(var i=0;i<text.length;i++){
        var c=text.charCodeAt(i);if(c>=0xd800&&c<=0xdbff){i++;size+=4;}else size+=c<128?1:c<2048?2:3;
        if(size>LIMIT)return size;}return size;}
    function identity(){
        if(studio.project!==project||project.model!==models||project.lookup!==lookup||typeof lookup!=="function")
            fail("Original parameter SDK API replaced");
        var workspace=id(project.workspace),version=studio.version;
        if(!version)fail("Studio version unavailable");
        var numbers=[version.productVersion,version.majorVersion,version.minorVersion,version.buildNumber];
        numbers.forEach(function(value){if(typeof value!=="number"||!isFinite(value)||value<0||Math.floor(value)!==value)
            fail("Known finite Studio version/build required");});
        if(project.filePath!==expected.project_path||workspace.id!==expected.workspace_id||workspace.entity!=="Workspace"||
                numbers.slice(0,3).join(".")!==expected.studio_version)fail("Parameter project/workspace/version changed");
        if(build!==null&&build!==numbers[3])fail("Studio build changed");build=numbers[3];
        types.forEach(function(name){var pin=pins[name];if(pin&&(models[name]!==pin.model||pin.model.document!==pin.document||state&&pin.model.findInstances!==pin.find))
            fail("Parameter model document API replaced");});
        result.identities.push({project_path:project.filePath,workspace_id:workspace.id,
            studio_version:expected.studio_version,build:build});
        if(result.identities.length>4096)fail("Parameter identity budget exceeded",true);
    }
    function checked(object){identity();var first=id(object),other=id(lookup.call(project,first.id));identity();
        if(!same(first,id(object))||!same(first,other))fail("Parameter lookup/wrapper identity differs");return first;}
    function literal(value,name){
        if(metadata&&++literalVisits>20000)fail("Metadata property traversal budget exceeded",true);
        if(Array.isArray(value)){
            if(!metadata&&name!=="enumerationLabels"||value.length>10000)fail("Unknown/over-budget parameter array",true);
            return value.map(function(label){
                if(!metadata&&typeof label!=="string"||metadata&&label!==null&&typeof label==="object")fail("Flat literal SDK property array required");
                return literal(label,"");});
        }
        if(typeof value==="string"){
            textSize+=value.length;
            if(value.length>65536||textSize>524288)fail("Parameter property text budget exceeded",true);
            for(var i=0;i<value.length;i++){
                var c=value.charCodeAt(i);
                if(c>=0xd800&&c<=0xdbff){var next=value.charCodeAt(++i);if(!(next>=0xdc00&&next<=0xdfff))fail("Unpaired parameter surrogate");}
                else if(c>=0xdc00&&c<=0xdfff)fail("Unpaired parameter surrogate");
            }
            return value;
        }
        if(value===null||typeof value==="boolean")return value;
        if(typeof value==="number"&&isFinite(value)&&!(value===0&&1/value===-Infinity))return value;
        fail("Unknown/nonfinite parameter property; no default inference");
    }
    function keys(map){
        var names=[];
        for(var name in map){
            if(name==="parent"||name==="dump"||name==="toString")continue;
            if(!name||name.length>256||["__proto__","constructor","prototype"].indexOf(name)>=0)fail("Reserved parameter descriptor name");
            names.push(name);if(names.length>128)fail("Parameter descriptor map budget exceeded",true);
        }
        return names.sort();
    }
    function host(map,object){if(!map||typeof map!=="object"||!same(checked(map.parent),checked(object)))
            fail("Parameter metadata map host differs");}
    function properties(object,row){
        var map=object.properties;host(map,object);var names=keys(map);
        var required=metadata||row.entity==="MasterParameterPresetFolder"?[]:
            row.entity==="GameParameter"?["parameterType","minimum","maximum","initialValue","isGlobal","enumerationLabels"]:["name"];
        required.forEach(function(name){if(names.indexOf(name)<0)fail("Required parameter property missing: "+name);});
        names.forEach(function(name){
            var descriptor=map[name],record={};row.properties[name]=record;
            if(!descriptor||descriptor.name!==name||!same(checked(descriptor.parent),checked(object)))fail("Parameter descriptor host/name differs");
            identity();var type=descriptor.dataType,defaultValue=descriptor.defaultValue;
            if(typeof type!=="string"||!type)fail("Known parameter property type required");record.data_type=type;
            record.default_value_type=typeof defaultValue;
            if(defaultValue===undefined)result.unavailable_defaults.push({pass:result.passes.length-1,id:row.id,property:name});
            else record.default_value=literal(defaultValue,name);
            var value=descriptor.value,direct=object[name];
            if(name==="enumerationLabels"&&value===undefined&&direct===undefined&&
                    (object.parameterType===0||object.parameterType===1)){
                record.value_type="undefined";record.direct_type="undefined";
            }else{
                record.value=literal(value,name);record.direct=literal(direct,name);
                if(!same(record.value,record.direct))fail("Parameter direct/property value differs");
            }
            identity();
        });
        if(!same(names,keys(map)))fail("Parameter property map changed during read");host(map,object);
    }
    function destinations(values){
        if(!values||typeof values==="string"||typeof values.length!=="number"||values.length<0||
                Math.floor(values.length)!==values.length||values.length>10000)fail("Complete bounded parameter destinations required",true);
        var rows=[],seen={};
        for(var i=0;i<values.length;i++){var row=checked(values[i]);if(seen[row.id])fail("Duplicate parameter destination");seen[row.id]=true;rows.push(row);}
        return rows;
    }
    function relationships(object,row){
        var map=object.relationships;host(map,object);var names=keys(map);
        var required=metadata?[]:row.entity==="ParameterPreset"?["folder","parameter"]:row.entity==="GameParameter"?["presetOwner"]:
            row.entity==="ParameterPresetFolder"?["folder","items"]:["items"];
        required.forEach(function(name){if(names.indexOf(name)<0)fail("Required parameter relationship missing: "+name);});
        names.forEach(function(name){
            var link=map[name],record={};row.relationships[name]=record;
            if(!link||["ToOne","ToMany"].indexOf(link.cardinality)<0)fail("Unknown parameter relationship cardinality");
            record.cardinality=link.cardinality;record.destinations=destinations(link.destinations);
            if(record.cardinality==="ToOne"){
                var direct=object[name];record.direct=direct===null?null:checked(direct);
                if(record.destinations.length>1||!same(record.direct,record.destinations.length?record.destinations[0]:null))
                    fail("Parameter ToOne/direct mismatch");
            }else{
                if(typeof link.isOrdered!=="boolean")fail("Known parameter relationship ordering required");
                record.ordered=link.isOrdered;record.direct=destinations(object[name]);
                if(!record.ordered){var order=function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;};record.destinations.sort(order);record.direct.sort(order);}
                if(!same(record.direct,record.destinations))fail("Parameter ToMany/direct mismatch");
            }
        });
        if(!same(names,keys(map)))fail("Parameter relationship map changed during read");host(map,object);
    }
    try{
        if(profile!=="pair"&&!state&&!metadata)fail("Unknown fixed parameter read profile");
        if(!expected||!state&&(!Array.isArray(claims)||(metadata?(claims.length<1||claims.length>10000):claims.length!==2)))
            fail("Exact parameter identity and bounded recorded object claims required");
        if(metadata){
            types=[];
            claims.forEach(function(claim){
                if(!claim||typeof claim.entity!=="string"||!(/^[A-Za-z][A-Za-z0-9_]{0,127}$/).test(claim.entity)||
                        ["constructor","prototype","__proto__"].indexOf(claim.entity)>=0)fail("Exact literal Metadata class required");
                if(types.indexOf(claim.entity)<0)types.push(claim.entity);
            });types.sort();result.coverage=types.slice();result.profile="metadata_objects_v1";
        }
        if(typeof studio!=="object"||!studio||!studio.project)fail("Parameter Studio project unavailable");
        project=studio.project;models=project.model;lookup=project.lookup;
        identity();var roles=Object.create(null),ids=Object.create(null);
        (state?[]:claims).forEach(function(claim){
            if(!claim||Object.keys(claim).sort().join(",")!=="entity,id"||types.indexOf(claim.entity)<0||!metadata&&roles[claim.entity]||typeof claim.id!=="string"||!GUID.test(claim.id)||ids[claim.id.toLowerCase()])
                fail("Exact distinct parameter creation roles required");
            if(metadata){if(!roles[claim.entity])roles[claim.entity]=[];roles[claim.entity].push(claim.id.toLowerCase());}
            else roles[claim.entity]=claim.id.toLowerCase();ids[claim.id.toLowerCase()]=true;
        });
        types.forEach(function(name){var model=models[name];if(!model||typeof model.document!=="function"||state&&typeof model.findInstances!=="function")fail("Parameter model document/census unavailable");
            pins[name]={model:model,document:model.document,find:state?model.findInstances:null};});
        for(var pass=0;pass<(state||metadata?3:2);pass++){
            var current={documents:{},objects:[]};result.passes.push(current);
            types.forEach(function(name){
                identity();var text=pins[name].document.call(pins[name].model);identity();
                if(typeof text!=="string"||!text||text.length>65536)fail("Bounded complete parameter type document required",true);
                if(metadata){documentSize+=text.length;if(documentSize>524288)fail("Metadata document budget exceeded",true);}
                current.documents[name]=text;
                var values=state?pins[name].find.call(pins[name].model,{includeDerivedTypes:false}):metadata?
                    roles[name].map(function(ref){return lookup.call(project,ref);}):[lookup.call(project,roles[name])];
                if(!values||typeof values.length!=="number"||values.length<0||Math.floor(values.length)!==values.length||
                        values.length+current.objects.length>10000)fail("Bounded complete parameter class census required",true);
                for(var index=0;index<values.length;index++){
                    var object=values[index],facts=checked(object);
                    if(facts.entity!==name||!state&&(metadata?roles[name].indexOf(facts.id)<0:facts.id!==roles[name]))fail("Recorded parameter SDK type/GUID differs");
                    if(current.objects.some(function(row){return row.id===facts.id;}))fail("Duplicate parameter class census GUID");
                    var row={id:facts.id,entity:name,isValid:true,properties:{},relationships:{}};current.objects.push(row);
                    properties(object,row);relationships(object,row);identity();
                    if(!same(checked(object),facts))fail("Parameter object changed during metadata read");
                }
            });
            current.objects.sort(function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;});
        }
        identity();
        if(!same(result.passes[0],result.passes[1]))fail("Parameter descriptors/documents changed between observations");
        if((state||metadata)&&!same(result.passes[1],result.passes[2]))fail("Parameter class census changed during terminal reread");
        result.unavailable_defaults.sort(function(a,b){return a.pass-b.pass||(a.id<b.id?-1:a.id>b.id?1:a.property<b.property?-1:a.property>b.property?1:0);});
        result.objects=result.passes[result.passes.length-1].objects;result.default_metadata_complete=result.unavailable_defaults.length===0;
        if(byteSize(JSON.stringify(result))>LIMIT)fail("Parameter observation output budget exceeded",true);
        result.complete=true;
    }catch(error){
        result.objects=[];result.complete=false;result.truncated=!!error&&error.budget===true;
        result.problems.push(error&&typeof error.message==="string"?error.message:"Parameter descriptor read failed");
    }
    return result;
}
