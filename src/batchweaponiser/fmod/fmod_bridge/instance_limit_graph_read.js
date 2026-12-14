/* Fixed physical Event sidecar. Uses the reviewed all-declared reachable reader
 * and separate physical census; reachability never grants ownership or writes.
 * FMOD_PHYSICAL_READER_SOURCES is inserted by the trusted packaged caller.
 */
function readEventPhysicalState(ref, cap, nonce) {
    var result={schema:1,complete:false,truncated:false,problems:[],phase:"census_before",probe_nonce:nonce,
        source_sha256:FMOD_PHYSICAL_READER_SOURCES},baseline=null,fieldCount=0;
    function fail(message){throw Error(message);}
    function canonical(value) {
        if(value===null||typeof value!=="object")return JSON.stringify(value);
        if(Array.isArray(value))return "["+value.map(canonical).join(",")+"]";
        return "{"+Object.keys(value).sort().map(function(key){return JSON.stringify(key)+":"+canonical(value[key]);}).join(",")+"}";
    }
    function same(a,b){return canonical(a)===canonical(b);}
    function guid(value){if(typeof value!=="string"||!/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/.test(value))fail("Physical sidecar needs literal canonical GUIDs");return value;}
    function identity(){
        var p=studio.project,v=studio.version,value={project_path:p.filePath,workspace_id:guid(p.workspace.id),
            application_path:studio.application.filePath,studio_version:v.toString(),
            version_tuple:[v.productVersion,v.majorVersion,v.minorVersion],build_number:v.buildNumber};
        if(!same(value,baseline))fail("Physical sidecar project/runtime changed");return value;
    }
    function live(object) {
        identity();
        if(!object||object.isValid!==true||typeof object.entity!=="string"||!object.entity)fail("Physical reachable node has unknown validity/type");
        return guid(object.id);
    }
    function path(object) {
        var method=object.getPath;
        if(method===undefined||method===null)return null;
        if(typeof method!=="function")fail("Physical reachable path reader is unavailable");
        var value=method.call(object);
        if(value!==undefined&&value!==null&&(typeof value!=="string"||!value))fail("Physical reachable path is not literal");
        return value===undefined?null:value;
    }
    function keys(map) {
        if(!map||typeof map!=="object"||Array.isArray(map))fail("Physical reachable metadata map is unavailable");
        var result=[];
        for(var key in map)if(["parent","toString","dump"].indexOf(key)<0)result.push(key);
        fieldCount+=result.length;
        if(fieldCount>cap*64){result.truncated=true;fail("Physical reachable metadata field budget exceeded");}
        return result.sort();
    }
    function ids(rows) {
        if(!rows||typeof rows==="string"||typeof rows.length!=="number"||!isFinite(rows.length)||
            rows.length<0||Math.floor(rows.length)!==rows.length||rows.length>cap*64)fail("Physical relationship members unreadable/excessive");
        var out=[];
        for(var i=0;i<rows.length;i++){var id=live(rows[i]);if(out.indexOf(id)>=0)fail("Physical relationship has duplicate identities");out.push(id);}
        return out;
    }
    function graph(root) {
        fieldCount=0;identity();var payload=readPathPreservationGraph([root],cap);
        var orders={},seen={};result[result.phase]={graph:payload,playlist_orders:orders};
        if(!payload||payload.schema!==1||payload.truncated!==false||!same(payload.problems,[])||
            payload.project_path!==baseline.project_path||payload.workspace_id!==baseline.workspace_id||
            !same(payload.roots,[root])||!Array.isArray(payload.nodes)||!payload.nodes.length)fail("Declared physical reachable graph is incomplete");
        for(var i=0;i<payload.nodes.length;i++) {
            var row=payload.nodes[i],object=studio.project.lookup(guid(row.id));
            if(seen[row.id]||live(object)!==row.id||object.id!==row.id||object.entity!==row.entity||path(object)!==row.path)
                fail("Physical reachable identity/path changed during serialization");
            seen[row.id]=true;
            var properties=keys(object.properties).filter(function(key){return !/^ui/.test(key)&&["cursorPosition","playheadPosition","isSelected"].indexOf(key)<0;});
            if(!same(properties,Object.keys(row.properties).sort()))fail("Physical property declarations changed during traversal");
            var relations=keys(object.relationships);
            if(!same(relations,Object.keys(row.relationships).sort()))fail("Physical relationship declarations changed during traversal");
            for(var ri=0;ri<relations.length;ri++) {
                var key=relations[ri],relation=object.relationships[key],expected=row.relationships[key],actual=ids(relation.destinations);
                if(relation.cardinality!==expected.cardinality||relation.isOrdered!==expected.ordered||
                    !same(relation.isOrdered?actual:actual.slice().sort(),expected.destinations))fail("Physical declared relationship changed: "+key);
                var direct=object[key];
                // A metadata-only endpoint remains evidence, never guessed as
                // absent. When the SDK exposes a direct view it must agree.
                if(direct!==undefined&&direct!==null) {
                    var directIds=relation.cardinality==="ToOne"?[live(direct)]:ids(direct);
                    if(!same(relation.isOrdered?directIds:directIds.slice().sort(),expected.destinations))fail("Physical direct/declared relationship differs: "+key);
                } else if(["Event","Snapshot","MasterTrack","EventMixer","EventMixerMaster"].indexOf(row.entity)>=0 &&
                        ["masterTrack","mixer","event","mixerGroup","masterBus","groupTrack"].indexOf(key)>=0 && expected.destinations.length)
                    fail("Required direct physical owner is unavailable");
            }
            if(row.entity==="MultiSound") {
                var members=ids(object.sounds),relation=row.relationships.sounds;
                if(!relation||relation.cardinality!=="ToMany"||!same(members.slice().sort(),relation.destinations.slice().sort()))
                    fail("Physical MultiSound direct order is unavailable or contradictory");
                orders[row.id]=members;
            }
            if(live(object)!==row.id||object.entity!==row.entity||path(object)!==row.path)fail("Physical final node identity changed");
        }
        payload.nodes.sort(function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;});
        identity();return {graph:payload,playlist_orders:orders};
    }
    try {
        if(typeof cap!=="number"||Math.floor(cap)!==cap||cap<1||cap>10000)fail("Physical sidecar node cap must be1..10000");
        result.census_before=readEventInstanceLimitCensus(ref,cap,nonce);
        if(!result.census_before.complete)fail("Physical baseline census is incomplete");
        baseline=result.census_before.identity;result.identity=baseline;
        var root=guid(result.census_before.passes.first.root.id);
        result.phase="graph_before";result.graph_before=graph(root);
        result.phase="census";result.census=readEventInstanceLimitCensus(root,cap,nonce);
        if(!result.census.complete||!same(result.census.identity,baseline)||
            !same(result.census_before.passes.first,result.census.passes.first))fail("Physical census changed around full graph");
        result.phase="graph_after";result.graph_after=graph(root);
        if(!same(result.graph_before,result.graph_after))fail("Complete physical graph changed during census access");
        identity();result.phase="complete";result.complete=true;
    } catch(error) {
        result.problems.push(String(error));result.truncated=!!(result.truncated||(result.census_before&&result.census_before.truncated)||
            (result.census&&result.census.truncated)||(result.graph_before&&result.graph_before.graph.truncated)||
            (result.graph_after&&result.graph_after.graph.truncated));
    }
    return result;
}
