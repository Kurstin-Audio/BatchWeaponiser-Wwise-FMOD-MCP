/* Fixed read-only physical Event-owner census. No setters, loading, window,
 * installation or menu calls. These five classes prove native model ownership,
 * not arbitrary external consumers or Event graph/Metadata conservation.
 */
function readEventInstanceLimitCensus(ref, cap, nonce) {
    var result={schema:1,complete:false,truncated:false,problems:[],passes:{},identity_observations:[],
        identity_checks:0,phase:"identity",last_identity:null,probe_nonce:nonce},baseline=null;
    var classes=["Event","Snapshot","MasterTrack","EventMixer","EventMixerMaster"];
    var fields={Event:["masterTrack","mixer"],Snapshot:["masterTrack","mixer"],
        MasterTrack:["event","mixerGroup"],EventMixer:["event","masterBus"],EventMixerMaster:["groupTrack","mixer"]};
    var types={masterTrack:["MasterTrack"],event:["Event","Snapshot"],mixerGroup:["EventMixerMaster"],
        masterBus:["EventMixerMaster"],groupTrack:["MasterTrack"],mixer:["EventMixer"]};
    function guid(value) {
        if(typeof value!=="string" || !/^\{[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\}$/i.test(value))
            throw Error("literal physical GUID is unreadable");
        return value.toLowerCase();
    }
    function identity(stage) {
        var p=studio.project,v=studio.version;
        var value={project_path:p.filePath,workspace_id:guid(p.workspace.id),application_path:studio.application.filePath,
            studio_version:v.toString(),version_tuple:[v.productVersion,v.majorVersion,v.minorVersion],build_number:v.buildNumber};
        if(typeof value.project_path!=="string" || !value.project_path || typeof value.application_path!=="string" ||
                !value.application_path || typeof value.studio_version!=="string" || !value.studio_version ||
                value.version_tuple.some(function(n){return typeof n!=="number" || !isFinite(n) || n<0 || Math.floor(n)!==n;}) ||
                typeof value.build_number!=="number" || !isFinite(value.build_number) || value.build_number<0 || Math.floor(value.build_number)!==value.build_number)
            throw Error("literal project/runtime identity is unreadable");
        result.identity_checks++;result.last_identity=value;
        if(stage)result.identity_observations.push({stage:stage,identity:value});
        if(baseline && JSON.stringify(baseline)!==JSON.stringify(value))throw Error("original project/runtime changed during physical census");
        if(!baseline)baseline=value;
        return value;
    }
    function live(object,expected) {
        identity();
        if(!object || object.isValid!==true || typeof object.entity!=="string" || expected.indexOf(object.entity)<0)
            throw Error("physical census object is invalid, unloaded, missing or has a different entity");
        var entity=object.entity,id=guid(object.id);identity();
        if(object.isValid!==true || object.entity!==entity || expected.indexOf(object.entity)<0 || guid(object.id)!==id)
            throw Error("physical literal identity changed during access");
        return id;
    }
    function path(object) {
        identity();
        // Non-addressable track and mixer nodes in 2.03.09 have no getPath.
        // Use the same live GUID fallback as the independent graph reader.
        if(object.getPath===undefined && ["MasterTrack","EventMixer"].indexOf(object.entity)>=0)
            return guid(object.id);
        if(typeof object.getPath!=="function")throw Error("physical census path method is unavailable");
        var value=object.getPath();identity();
        if(value===null || value===undefined)return guid(object.id);
        if(typeof value!=="string" || !value)throw Error("physical census path is unreadable");
        return value;
    }
    function array(value) {
        if(!value || typeof value==="string" || typeof value.length!=="number" || value.length<0 || Math.floor(value.length)!==value.length)
            throw Error("physical census array is unreadable");
        if(value.length>cap){result.truncated=true;throw Error("physical census array exceeds bound");}
        return value;
    }
    function one(object,key) {
        identity();
        var relation=object.relationships && object.relationships[key],direct=object[key];
        if(!relation || relation.cardinality!=="ToOne")throw Error("required physical ToOne metadata missing: "+key);
        var rows=array(relation.destinations);
        if(rows.length!==1)throw Error("physical ToOne ownership is missing or ambiguous: "+key);
        var directId=live(direct,types[key]),relationId=live(rows[0],types[key]);
        if(directId!==relationId || direct.entity!==rows[0].entity)throw Error("physical direct/ToOne identities disagree: "+key);
        identity();return directId;
    }
    function integer(value,label) {
        if(typeof value!=="number" || !isFinite(value) || Math.floor(value)!==value || value<0)
            throw Error("physical raw integer is unreadable: "+label);
        return value;
    }
    function pass(name) {
        var current={nodes:[],counts:{},root:null},seen={};result.passes[name]=current;
        identity(name+"_before");
        var root=studio.project.lookup(ref),rootId=live(root,["Event"]);
        current.root={id:rootId,path:path(root)};
        for(var ci=0;ci<classes.length;ci++) {
            var entity=classes[ci];result.phase=name+"_"+entity;
            identity(result.phase+"_before");
            var model=studio.project.model[entity];
            if(!model || typeof model.findInstances!=="function")throw Error("physical census model unavailable: "+entity);
            var objects=array(model.findInstances({includeDerivedTypes:false}));identity();current.counts[entity]=objects.length;
            if(current.nodes.length+objects.length>cap){result.truncated=true;throw Error("complete physical census exceeds total bound");}
            for(var oi=0;oi<objects.length;oi++) {
                var object=objects[oi],id=live(object,[entity]);
                if(seen[id])throw Error("physical census has duplicate or case-aliased GUIDs");seen[id]=true;
                var row={id:id,entity:entity,path:path(object),properties:{},relationships:{}};
                current.nodes.push(row);
                for(var fi=0;fi<fields[entity].length;fi++){var key=fields[entity][fi];row.relationships[key]=one(object,key);}
                if(entity==="EventMixerMaster") {
                    identity();var properties=object.properties;
                    if(!properties || properties.maxInstances===undefined || properties.instanceStealing===undefined)
                        throw Error("physical maxInstances/instanceStealing are not declared");
                    row.properties.maxInstances=integer(object.maxInstances,"maxInstances");identity();
                    row.properties.instanceStealing=integer(object.instanceStealing,"instanceStealing");identity();
                }
            }
            identity(result.phase+"_after");
        }
        current.nodes.sort(function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;});
        var finalRoot=studio.project.lookup(ref);
        if(live(finalRoot,["Event"])!==current.root.id || path(finalRoot)!==current.root.path)
            throw Error("requested Event identity changed during physical census");
        identity(name+"_after");return current;
    }
    function targetFence(current) {
        var records={};current.nodes.forEach(function(row){records[row.id]=row;});
        var root=studio.project.lookup(ref),rootId=live(root,["Event"]);
        if(rootId!==current.root.id || path(root)!==current.root.path)throw Error("selected Event changed at handoff");
        var trackId=one(root,"masterTrack"),mixerId=one(root,"mixer");
        var track=studio.project.lookup(trackId),mixer=studio.project.lookup(mixerId);
        live(track,["MasterTrack"]);live(mixer,["EventMixer"]);
        var masterId=one(track,"mixerGroup"),master=studio.project.lookup(masterId);
        live(master,["EventMixerMaster"]);
        [root,track,mixer,master].forEach(function(object){
            var id=guid(object.id),row=records[id];
            if(!row || live(object,[row.entity])!==id || path(object)!==row.path || object.entity!==row.entity)
                throw Error("selected physical path/identity changed at handoff");
            fields[row.entity].forEach(function(key){
                if(one(object,key)!==row.relationships[key])throw Error("selected physical owner changed at handoff");
            });
        });
        if(!master.properties || master.properties.maxInstances===undefined || master.properties.instanceStealing===undefined)
            throw Error("selected physical field declaration changed at handoff");
        for(var check=0;check<2;check++){
            identity();
            if(integer(master.maxInstances,"maxInstances")!==records[masterId].properties.maxInstances ||
                    integer(master.instanceStealing,"instanceStealing")!==records[masterId].properties.instanceStealing)
                throw Error("selected physical field changed after peer census");
            if(live(master,["EventMixerMaster"])!==masterId)throw Error("selected physical identity changed after field access");
            identity();
        }
    }
    try {
        if(typeof nonce!=="string" || !/^[0-9a-f]{32}$/.test(nonce))throw Error("physical census needs a fresh call identifier");
        if(typeof ref!=="string" || !ref || typeof cap!=="number" || Math.floor(cap)!==cap || cap<1 || cap>10000)
            throw Error("physical census needs a literal Event reference and bounded count");
        var first=pass("first"),second=pass("second");result.phase="compare";
        if(JSON.stringify(first)!==JSON.stringify(second))throw Error("physical census changed between complete passes");
        result.phase="handoff_target";targetFence(second);result.handoff_verified=true;
        identity("handoff");result.identity=baseline;result.coverage=classes.slice();result.complete=true;
    } catch(error) {result.problems.push(String(error));}
    return result;
}
