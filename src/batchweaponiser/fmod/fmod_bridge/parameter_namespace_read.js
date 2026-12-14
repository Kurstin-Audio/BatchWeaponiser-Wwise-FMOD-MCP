/* Fixed read-only parameter browser census. Not a creation or SDK ownership gate. */
function readParameterNamespace(cap) {
    "use strict";
    var MAX_BYTES=2*1024*1024-8192, partial=[], truncated=false, rootId=null;
    var GUID=/^\{[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\}$/i;
    function stop(message,budget){var error=Error(message);error.budget=budget===true;throw error;}
    function text(value,label){if(typeof value!=="string")stop(label+" is not a literal string");return value;}
    function id(object){var value=text(object&&object.id,"GUID");if(!GUID.test(value))stop("Invalid parameter GUID");return value.toLowerCase();}
    function live(object,entity){
        if(!object||object.isValid!==true||typeof object.entity!=="string"||entity&&object.entity!==entity)
            stop("Unknown/invalid parameter census object");
        id(object);return object;
    }
    function bytes(value){
        var count=0;
        for(var i=0;i<value.length;i++){
            var c=value.charCodeAt(i);
            if(c>=0xd800&&c<=0xdbff){var next=value.charCodeAt(++i);if(!(next>=0xdc00&&next<=0xdfff))stop("Unpaired UTF-16 surrogate");count+=4;}
            else if(c>=0xdc00&&c<=0xdfff)stop("Unpaired UTF-16 surrogate");
            else count+=c<128?1:c<2048?2:3;
            if(count>MAX_BYTES)stop("Parameter census byte budget exceeded",true);
        }
        return count;
    }
    function labels(value){
        if(value===null||value===undefined)return [];
        if(!Array.isArray(value))stop("Unreadable parameter labels");
        if(value.length>10000)stop("Over-budget parameter labels",true);
        var result=[],size=0;
        for(var i=0;i<value.length;i++){var label=text(value[i],"Label");size+=bytes(label)+3;if(size>MAX_BYTES)stop("Label byte budget exceeded",true);result.push(label);}
        return result;
    }
    function list(model,derived){
        if(!model||typeof model.findInstances!=="function")stop("Parameter model census unavailable");
        var all=model.findInstances({includeDerivedTypes:derived});
        if(!all||typeof all==="string"||typeof all.length!=="number"||all.length<0||Math.floor(all.length)!==all.length)
            stop("Parameter model census unreadable");
        if(all.length>cap)stop("Parameter model census exceeds node budget",true);
        return all;
    }
    function identity(){var p=studio.project;return {project_path:text(p.filePath,"Project path"),workspace_id:id(p.workspace)};}
    function snapshot(rows){
        partial.push(rows);
        var project=studio.project,root=live(project.workspace.masterParameterPresetFolder,"MasterParameterPresetFolder");
        rootId=id(root);
        var folders=list(project.model.ParameterPresetFolder,true),presets=list(project.model.ParameterPreset,true);
        if(folders.length+presets.length>cap)stop("Complete parameter census exceeds node budget",true);
        var seen={},definitionIds={},children={},byId={},nativePaths={},facts=[],used=0;
        function add(object){
            live(object);var entity=object.entity,identifier=id(object),parent=null,rawName=object.name,row;
            var name=entity==="MasterParameterPresetFolder"&&(rawName===null||rawName===undefined)?"":text(rawName,"Name");
            if(identifier===before.workspace_id)stop("Workspace GUID aliases a parameter namespace object");
            if(seen[identifier])stop("Duplicate parameter namespace GUID");seen[identifier]=true;
            if(entity!=="MasterParameterPresetFolder"&&entity!=="ParameterPresetFolder"&&entity!=="ParameterPreset")stop("Unknown parameter namespace entity");
            if(entity==="MasterParameterPresetFolder"){
                if(identifier!==rootId||object.folder!==null&&object.folder!==undefined)stop("Wrong parameter namespace root");
            }else{
                parent=id(live(object.folder));
                if(!name||name==="."||name===".."||/[\/\\<>:|?*\u0000-\u001f\u007f]/.test(name))stop("Unsafe parameter namespace name");
                bytes(name);
            }
            row={id:identifier,entity:entity,parent_id:parent,path:null,name:name};
            var first=[],second=[];
            if(entity==="ParameterPreset"){
                var parameter=live(object.parameter,"GameParameter"),parameterId=id(parameter);
                if(parameterId===before.workspace_id)stop("Workspace GUID aliases a parameter definition");
                if(id(live(parameter.presetOwner,"ParameterPreset"))!==identifier)stop("Parameter definition ownership disagrees");
                if(definitionIds[parameterId])stop("Aliased parameter definition");definitionIds[parameterId]=true;
                var kind=parameter.parameterType;
                if(typeof kind!=="number"||!isFinite(kind)||Math.floor(kind)!==kind||kind<0)stop("Unknown parameter type");
                var names={0:"UserContinuous",1:"UserDiscrete",2:"UserEnumeration"};
                first=labels(parameter.enumerationLabels);second=labels(object.enumerationLabels);
                if(first.length&&second.length&&JSON.stringify(first)!==JSON.stringify(second))stop("Parameter label sources disagree");
                var isGlobal=parameter.isGlobal;
                if(typeof isGlobal!=="boolean")stop("Unknown parameter global/local state");
                var values=[parameter.minimum,parameter.maximum,parameter.initialValue];
                for(var vi=0;vi<values.length;vi++)if(typeof values[vi]!=="number"||!isFinite(values[vi]))stop("Non-finite/unreadable parameter definition");
                row.parameter_id=parameterId;
                row.definition={parameter_type:names[kind]||"Native:"+kind,is_global:isGlobal,
                    minimum:values[0],maximum:values[1],initial_value:values[2],enumeration_labels:first.length?first:second};
                if(typeof object.getPath!=="function")stop("Preset path API unavailable");
                nativePaths[identifier]=text(object.getPath(),"Preset path");
            }
            var fingerprint=JSON.stringify([row,first,second]);used+=bytes(fingerprint)+1;
            if(used>MAX_BYTES)stop("Parameter census byte budget exceeded",true);
            rows.push(row);byId[identifier]=row;facts.push([identifier,first,second]);
        }
        for(var i=0;i<folders.length;i++)add(folders[i]);
        for(var j=0;j<presets.length;j++)add(presets[j]);
        if(folders.length!==Object.keys(seen).length-presets.length)stop("Parameter census membership changed");
        var rootRow=byId[rootId];if(!rootRow||rootRow.entity!=="MasterParameterPresetFolder")stop("Master folder absent from complete model census");
        for(var key in definitionIds)if(Object.prototype.hasOwnProperty.call(definitionIds,key)&&seen[key])stop("Definition GUID aliases a namespace object");
        for(var ni=0;ni<rows.length;ni++){
            var node=rows[ni];if(node===rootRow)continue;
            var owner=byId[node.parent_id];
            if(!owner||(owner.entity!=="ParameterPresetFolder"&&owner.entity!=="MasterParameterPresetFolder"))stop("Missing/non-folder parameter parent");
            (children[node.parent_id]||(children[node.parent_id]=[])).push(node);
        }
        var queue=[rootRow],visited={};rootRow.path="parameter:/";
        for(var qi=0;qi<queue.length;qi++){
            var current=queue[qi];if(visited[current.id])stop("Cyclic parameter namespace");visited[current.id]=true;
            var items=children[current.id]||[];
            for(var ci=0;ci<items.length;ci++){
                var child=items[ci];child.path=current.path+(current===rootRow?"":"/")+child.name;
                if(child.entity==="ParameterPreset"&&nativePaths[child.id]!==child.path)stop("Preset path disagrees with folder ownership");
                used+=bytes(child.path)+3;if(used>MAX_BYTES)stop("Parameter namespace paths exceed byte budget",true);
                queue.push(child);
            }
        }
        if(queue.length!==rows.length)stop("Disconnected/cyclic parameter namespace");
        rows.sort(function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;});
        facts.sort(function(a,b){return a[0]<b[0]?-1:a[0]>b[0]?1:0;});
        return {nodes:rows,label_sources:facts};
    }
    var before=null,after=null,first=[],second=[],problems=[],complete=false;
    try{
        if(typeof cap!=="number"||Math.floor(cap)!==cap||cap<1||cap>10000)stop("Exact parameter census cap in 1..10000 required");
        before=identity();var a=snapshot(first),b=snapshot(second);after=identity();
        if(JSON.stringify(before)!==JSON.stringify(after)||JSON.stringify(a)!==JSON.stringify(b))stop("Parameter namespace/project changed during read");
        complete=true;
    }catch(error){truncated=error&&error.budget===true;problems.push(error&&typeof error.message==="string"?error.message:"Parameter census failed");}
    return {schema:1,complete:complete,truncated:truncated,problems:problems,root_id:rootId,
        project_path:before?before.project_path:null,workspace_id:before?before.workspace_id:null,
        nodes:complete?first:[],partial_observations:complete?[]:partial,
        consistency_checked:complete,coverage:["ParameterPresetFolder","ParameterPreset"],
        unrooted_game_parameters_complete:false};
}
