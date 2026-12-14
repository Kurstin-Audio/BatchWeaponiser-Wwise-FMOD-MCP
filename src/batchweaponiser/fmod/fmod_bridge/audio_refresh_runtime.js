/* Fixed refresh primitive, embedded in the dedicated Bridge session only.
 * Host callbacks must be repository code. Python owns consumed Token, lease,
 * authenticated disk/Metadata snapshots and durable reports. This primitive
 * alone is not permission; never pass model-supplied functions to this factory.
 */
function createAudioRefreshRuntime(suppliedContract, suppliedGraph, env) {
    var LIMIT=4194304, GUID=/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/, used=false;
    function fail(message){throw Error(message);}
    function map(v){return v!==null && Object.prototype.toString.call(v)==="[object Object]";}
    function scalar(v){return v===null || typeof v==="string" || typeof v==="boolean" || (typeof v==="number" && isFinite(v));}
    function clone(v){
        var count=0;
        function validate(value,depth){
            if(++count>500000 || depth>32)fail("refresh data traversal budget exceeded");
            if(scalar(value))return;
            if(Object.prototype.toString.call(value)==="[object Array]"){
                if(value.length>20000 || Object.keys(value).length!==value.length)fail("invalid dense refresh array");
                for(var i=0;i<value.length;i++){if(!Object.prototype.hasOwnProperty.call(value,i))fail("sparse refresh array");validate(value[i],depth+1);}return;
            }
            if(!map(value) || (Object.getPrototypeOf(value)!==Object.prototype && Object.getPrototypeOf(value)!==null))fail("non-JSON refresh value");
            Object.keys(value).forEach(function(key){
                var descriptor=Object.getOwnPropertyDescriptor(value,key);
                if(!descriptor || !Object.prototype.hasOwnProperty.call(descriptor,"value"))fail("refresh accessor is not data");
                validate(descriptor.value,depth+1);
            });
        }
        validate(v,0);
        var text=JSON.stringify(v);if(!text || text.length>LIMIT)fail("refresh data budget exceeded");return JSON.parse(text);
    }
    function canonical(v){
        if(v===null || typeof v!=="object")return JSON.stringify(v);
        if(Object.prototype.toString.call(v)==="[object Array]")return "["+v.map(canonical).join(",")+"]";
        return "{"+Object.keys(v).sort().map(function(k){return JSON.stringify(k)+":"+canonical(v[k]);}).join(",")+"}";
    }
    function same(a,b){return canonical(a)===canonical(b);}
    function array(v){if(Object.prototype.toString.call(v)!=="[object Array]" || v.length>20000)fail("invalid refresh array");return v;}
    function exact(v,names){if(!v || typeof v!=="object" || !same(Object.keys(v).sort(),names.slice().sort()))fail("invalid refresh data shape");}
    function guid(v){if(typeof v!=="string" || !GUID.test(v))fail("exact refresh GUID required");return v;}
    function graph(raw){
        raw=clone(raw);
        if(!raw || raw.schema!==1 || raw.truncated!==false || !same(raw.problems,[]))fail("incomplete refresh graph");
        var result={schema:1,project_path:raw.project_path,workspace_id:raw.workspace_id,roots:clone(array(raw.roots)).sort(),nodes:clone(array(raw.nodes))};
        if(typeof result.project_path!=="string" || !result.project_path)fail("missing graph project");guid(result.workspace_id);
        var seen={},binaryBytes=0;
        result.nodes.forEach(function(row){
            exact(row,["id","entity","path","properties","relationships"]);guid(row.id);
            if(seen[row.id] || typeof row.entity!=="string" || !row.entity ||
                (row.path!==null && typeof row.path!=="string") || !map(row.properties) || !map(row.relationships))fail("invalid graph node");
            seen[row.id]=row;
            Object.keys(row.properties).forEach(function(key){var value=row.properties[key],valid=scalar(value);
                if(Object.prototype.toString.call(value)==="[object Array]")valid=value.length<=4096 && value.every(scalar);
                if(map(value) && same(Object.keys(value).sort(),["$type","hex"]) && value.$type==="ArrayBuffer" &&
                    typeof value.hex==="string" && value.hex.length<=131072 && /^(?:[0-9a-f]{2})*$/.test(value.hex)){
                    binaryBytes+=value.hex.length/2;valid=binaryBytes<=500000;
                }
                if(!key || !valid)fail("unsupported refresh graph property");
            });
            Object.keys(row.relationships).forEach(function(key){var link=row.relationships[key];
                if(!key)fail("empty graph relationship name");
                exact(link,["cardinality","ordered","destinations"]);array(link.destinations);
                if(["ToOne","ToMany"].indexOf(link.cardinality)<0 || typeof link.ordered!=="boolean" ||
                    (link.cardinality==="ToOne" && link.destinations.length>1))fail("unknown graph relationship");
                if(!link.ordered)link.destinations.sort();
            });
        });
        result.nodes.forEach(function(row){Object.keys(row.relationships).forEach(function(key){var ids={};
            row.relationships[key].destinations.forEach(function(id){guid(id);if(!seen[id] || ids[id])fail("missing/duplicate graph destination");ids[id]=true;});
        });});
        var roots={};result.roots.forEach(function(id){guid(id);if(!seen[id] || roots[id])fail("missing/duplicate graph root");roots[id]=true;});
        if(!result.roots.length)fail("empty refresh graph roots");
        var reached={},pending=result.roots.slice();
        while(pending.length){var id=pending.pop();if(reached[id])continue;reached[id]=true;
            Object.keys(seen[id].relationships).forEach(function(key){seen[id].relationships[key].destinations.forEach(function(destination){if(!reached[destination])pending.push(destination);});});
        }
        if(Object.keys(reached).length!==result.nodes.length)fail("unreachable refresh graph nodes");
        return result;
    }
    if(!env || ["identity","readGraph","lookup","requirePermission"].some(function(k){return typeof env[k]!=="function";}))
        fail("trusted refresh host callbacks required");
    var contract=clone(suppliedContract), before=graph(suppliedGraph), expected=clone(before), scope=contract.authorization_scope;
    if(contract.schema!==1 || contract.kind!=="exact_refresh_graph_effects" || contract.executable!==false ||
        contract.authorization_verified!==false || contract.native_effects_qualified!==false || contract.scope_subset_verified!==true ||
        typeof contract.contract_sha256!=="string" || !/^[0-9a-f]{64}$/.test(contract.contract_sha256) ||
        typeof contract.routing_sha256!=="string" || !/^[0-9a-f]{64}$/.test(contract.routing_sha256))fail("invalid bound refresh contract");
    exact(scope,["schema","project_path","workspace_id","routing_sha256","audio_file_ids","objects","deletions"]);
    if(scope.schema!==1 || scope.project_path!==before.project_path || scope.workspace_id!==before.workspace_id ||
        scope.routing_sha256!==contract.routing_sha256 || !same(scope.deletions,[]) ||
        !same(scope.audio_file_ids,contract.audio_file_ids) || array(contract.audio_file_ids).length!==1)
        fail("one exact independently scoped refresh operation required");
    var targetId=guid(contract.audio_file_ids[0]), nodes={}, wanted={}, grants={};
    before.nodes.forEach(function(row){nodes[row.id]=row;});expected.nodes.forEach(function(row){wanted[row.id]=row;});
    if(!nodes[targetId] || nodes[targetId].entity!=="AudioFile")fail("refresh target is not AudioFile");
    // Match Python routing qualification: grants belong to verified routing
    // components, not merely objects whose entity name resembles a bus.
    var buses={},panners={},outputs={},busTypes=["EventMixerGroup","EventMixerMaster","MixerInput","MixerGroup","MixerMaster","MixerReturn"];
    function one(row,key,optional){
        var link=row.relationships[key];
        if(!link || link.cardinality!=="ToOne" || link.destinations.length>1 || (!optional && link.destinations.length!==1))fail("unknown routing relationship: "+key);
        return link.destinations.length?nodes[link.destinations[0]]:null;
    }
    function integer(value){return typeof value==="number" && isFinite(value) && Math.floor(value)===value;}
    before.nodes.forEach(function(row){
        if(busTypes.indexOf(row.entity)!==-1 || Object.prototype.hasOwnProperty.call(row.properties,"overridingInputFormat") ||
            Object.prototype.hasOwnProperty.call(row.relationships,"panner") || Object.prototype.hasOwnProperty.call(row.relationships,"effectChain"))buses[row.id]=true;
    });
    Object.keys(buses).forEach(function(id){var bus=nodes[id],panner=one(bus,"panner"),chain=one(bus,"effectChain"),output=one(bus,"output",true);
        if(!integer(bus.properties.overridingInputFormat) || panner.entity!=="MixerBusPanner" || chain.entity!=="MixerBusEffectChain" ||
            one(panner,"bus").id!==id || one(chain,"bus").id!==id || !integer(panner.properties.overridingOutputFormat) ||
            (output && !buses[output.id]))fail("unverified refresh routing component");
        panners[panner.id]=true;outputs[id]=output?output.id:null;
    });
    var settled={};Object.keys(outputs).forEach(function(id){var active={},cursor=id;
        while(cursor!==null && !settled[cursor]){if(active[cursor])fail("cyclic refresh bus routing");active[cursor]=true;cursor=outputs[cursor];}
        Object.keys(active).forEach(function(key){settled[key]=true;});
    });
    before.nodes.forEach(function(row){if(row.entity!=="GroupTrack" && row.entity!=="MasterTrack")return;
        var mixer=one(row,"mixerGroup"),event=one(row,"event"),expectedType=row.entity==="GroupTrack"?"EventMixerGroup":"EventMixerMaster";
        if(!buses[mixer.id] || mixer.entity!==expectedType || one(mixer,"groupTrack").id!==row.id ||
            ["Event","Snapshot"].indexOf(event.entity)===-1)fail("unverified refresh track routing");
    });
    function allowed(id,field){
        var row=nodes[id];if(!row)return false;
        if(id===targetId)return ["frequencyInKHz","channelCount","length"].indexOf(field)!==-1;
        if(row.entity==="SingleSound") {
            var audio=row.relationships.audioFile;
            return audio && audio.cardinality==="ToOne" && same(audio.destinations,[targetId]) &&
                ["length","derivedStartPoint","derivedEndPoint"].indexOf(field)!==-1;
        }
        if(buses[id])return field==="overridingInputFormat";
        return panners[id]===true && field==="overridingOutputFormat";
    }
    array(scope.objects).forEach(function(row){exact(row,["id","entity","fields"]);guid(row.id);
        if(grants[row.id] || !nodes[row.id] || nodes[row.id].entity!==row.entity || !array(row.fields).length)fail("invalid refresh object grant");
        grants[row.id]={};row.fields.forEach(function(field){
            if(typeof field!=="string" || grants[row.id][field] || !allowed(row.id,field))fail("invalid refresh field grant");grants[row.id][field]=true;
        });
    });
    var effects={};array(contract.changes).forEach(function(row){
        exact(row,["id","entity","field","before","after"]);var node=nodes[row.id], key=row.id+":"+row.field;
        if(!node || node.entity!==row.entity || effects[key] || !grants[row.id] || !grants[row.id][row.field] ||
            !allowed(row.id,row.field))fail("effect exceeds independent refresh scope");
        [row.before,row.after].forEach(function(v){
            if(typeof v!=="number" || !isFinite(v))fail("effect is not a finite number");
            if(["channelCount","overridingInputFormat","overridingOutputFormat"].indexOf(row.field)!==-1 && Math.floor(v)!==v)fail("effect requires integer");
            if((["channelCount","frequencyInKHz"].indexOf(row.field)!==-1 && v<=0) || (row.field==="length" && v<0))fail("invalid layout effect");
        });
        if(node.properties[row.field]!==row.before || row.before===row.after)fail("refresh baseline differs or effect is no-op");
        effects[key]=true;wanted[row.id].properties[row.field]=row.after;
    });
    function checkIdentity(){var value=env.identity();if(!value || value.project_path!==before.project_path || value.workspace_id!==before.workspace_id)fail("refresh project changed");}
    function checkPermission(){if(env.requirePermission()!==true)fail("refresh permission denied or unknown");}
    function ordered(g){g.nodes.sort(function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;});return g;}
    before=ordered(before);expected=ordered(expected);
    return {apply:function(){
        if(used)fail("refresh is single-attempt; no replay");used=true;
        var report={ok:false,phase:"preflight",contract_sha256:contract.contract_sha256,attempted:false,
            writes_may_have_applied:false,state_uncertain:false,rollback_attempted:false,rollback_verified:false,
            before:null,after:null,error:null,diagnostic_error:null,token_verified_by_primitive:false};
        try {
            checkPermission();checkIdentity();
            report.before=ordered(graph(env.readGraph(clone(before.roots))));
            if(!same(report.before,before))fail("refresh graph changed before dispatch");
            var target=env.lookup(targetId);
            if(!target || target.isValid!==true || String(target.id).toLowerCase()!==targetId ||
                String(target.entity)!=="AudioFile" || typeof target.refreshAudio!=="function")fail("live refresh target/method unavailable");
            checkPermission();checkIdentity();
            // Lookup and permission checks can wait or run host code. Recheck the
            // entire graph after them; this is a CAS observation, not atomicity.
            if(!same(ordered(graph(env.readGraph(clone(before.roots)))),before))fail("refresh graph changed near dispatch");
            checkIdentity();
            report.phase="refresh_call";report.attempted=true;report.writes_may_have_applied=true;
            target.refreshAudio();
            report.phase="post_read";checkIdentity();
            report.after=ordered(graph(env.readGraph(clone(before.roots))));
            if(!same(report.after,expected))fail("refresh changed unexpected graph content or expected effects missing");
            checkPermission();checkIdentity();report.phase="complete";report.ok=true;
        } catch(error) {
            report.error=String(error);report.state_uncertain=report.attempted;
            if(report.attempted && report.after===null){
                // Read-only evidence collection must never retry the SDK write,
                // replace the original failure, or inspect a switched project.
                try {
                    checkIdentity();
                    var diagnostic=ordered(graph(env.readGraph(clone(before.roots))));
                    checkIdentity();report.after=diagnostic;
                } catch(diagnosticError){report.diagnostic_error=String(diagnosticError);}
            }
        }
        return report;
    }};
}
