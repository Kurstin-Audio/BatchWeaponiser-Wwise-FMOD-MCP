/* Fixed private physical maxInstances transaction. Trusted host callbacks only;
 * model arguments are JSON. This in-memory journal does not replace the Python
 * Token, full Metadata snapshot, durable report or deployment qualification.
 * No creation, deletion, Event expando, bus lookup or instanceStealing setter.
 */
function createInstanceLimitRuntimeUnchecked(suppliedScope, suppliedContract, env) {
    var LIMIT=4194304,GUID=/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/;
    var phases=[],observations=[],journal=null,phase="contract",attempted=false,completed=false,recovered=false;
    var writesMayHaveApplied=false,inverseMayHaveApplied=false;
    function fail(message){throw Error(message);}
    function clone(value){var text=JSON.stringify(value);if(typeof text!=="string"||text.length>LIMIT)fail("Physical evidence exceeds budget");return JSON.parse(text);}
    function canonical(value){
        if(value===null||typeof value!=="object")return JSON.stringify(value);
        if(Array.isArray(value))return "["+value.map(canonical).join(",")+"]";
        return "{"+Object.keys(value).sort().map(function(key){return JSON.stringify(key)+":"+canonical(value[key]);}).join(",")+"}";
    }
    function same(a,b){return canonical(a)===canonical(b);}
    function guid(value){if(typeof value!=="string"||!GUID.test(value))fail("Physical transaction needs exact canonical GUIDs");return value;}
    function keys(value,wanted){if(!value||Array.isArray(value)||typeof value!=="object"||!same(Object.keys(value).sort(),wanted.slice().sort()))fail("Physical evidence shape differs");}
    function integer(value){if(typeof value!=="number"||!isFinite(value)||Math.floor(value)!==value||value<0)fail("Physical raw integer is unreadable");return value;}
    function identity(value){
        keys(value,["project_path","workspace_id","application_path","studio_version","version_tuple","build_number"]);
        guid(value.workspace_id);
        ["project_path","application_path","studio_version"].forEach(function(key){if(typeof value[key]!=="string"||!value[key])fail("Physical runtime identity is unreadable");});
        if(!Array.isArray(value.version_tuple)||value.version_tuple.length!==3)fail("Physical version tuple is unreadable");
        value.version_tuple.forEach(integer);integer(value.build_number);return value;
    }
    var contract=clone(suppliedContract),scope=clone(suppliedScope);
    if(contract.schema!==1||!same(scope,contract.authorization_scope)||typeof contract.contract_sha256!=="string"||
            !/^[0-9a-f]{64}$/.test(contract.contract_sha256))fail("Physical contract is not bound to independent scope");
    var request=contract.request;
    keys(request,["event","mixer","value","expected_current","expected_event_graph_sha256"]);
    var event=guid(request.event),masterId=guid(request.mixer);
    if(event===masterId||[1,2,4].indexOf(request.value)<0||integer(request.expected_current)<1||request.expected_current>65||
            contract.no_op!==(request.expected_current===request.value)||request.expected_event_graph_sha256!==contract.before_event_graph_sha256)
        fail("Physical request value/current/full graph contract differs");
    identity(contract.project_identity);
    if(Object.prototype.hasOwnProperty.call(contract,"physical_state_sha256")){
        ["physical_state_sha256","physical_reader_sha256","physical_preservation_sha256"].forEach(function(key){
            if(typeof contract[key]!=="string"||!/^[0-9a-f]{64}$/.test(contract[key]))fail("Physical full-sidecar digest unavailable");
        });
        keys(contract.physical_source_sha256,["path_preservation_read.js","instance_limit_read.js","instance_limit_graph_read.js"]);
        Object.keys(contract.physical_source_sha256).forEach(function(key){if(!/^[0-9a-f]{64}$/.test(contract.physical_source_sha256[key]))fail("Physical constituent source digest unavailable");});
    }
    ["reader_sha256","runtime_sha256","before_event_graph_sha256","after_event_graph_sha256","before_census_sha256"].forEach(function(key){
        if(typeof contract[key]!=="string"||!/^[0-9a-f]{64}$/.test(contract[key]))fail("Physical source/graph/census digest unavailable");
    });
    if(!scope||!Array.isArray(scope.existing_objects)||!same(scope.deletions,[]))fail("Physical scope must forbid deletion");
    var grants={};scope.existing_objects.forEach(function(row){
        keys(row,["ref","allowed_fields"]);
        if(typeof row.ref!=="string"||!row.ref||Object.prototype.hasOwnProperty.call(grants,row.ref)||!Array.isArray(row.allowed_fields))fail("Physical scope entries are ambiguous");
        row.allowed_fields.forEach(function(field,index){if(typeof field!=="string"||row.allowed_fields.indexOf(field)!==index)fail("Physical scope fields are unreadable");});
        grants[row.ref]=row.allowed_fields;
    });
    if(!grants[event]||!grants[masterId]||grants[masterId].indexOf("maxInstances")<0)
        fail("Independent exact Event and EventMixerMaster.maxInstances grants required");
    var fields={Event:{masterTrack:"MasterTrack",mixer:"EventMixer"},Snapshot:{masterTrack:"MasterTrack",mixer:"EventMixer"},
        MasterTrack:{event:["Event","Snapshot"],mixerGroup:"EventMixerMaster"},
        EventMixer:{event:["Event","Snapshot"],masterBus:"EventMixerMaster"},EventMixerMaster:{groupTrack:"MasterTrack",mixer:"EventMixer"}};
    var classes=Object.keys(fields).sort();
    function graph(raw){
        var value=clone(raw);keys(value,["event","graph_version","nodes","edges"]);
        if(value.graph_version!==2||value.event.id!==event||!Array.isArray(value.nodes)||!Array.isArray(value.edges)||
                !value.nodes.length||value.nodes.length>10000||value.edges.length>320000)fail("Complete physical Event graph unavailable");
        var rows={};value.nodes.forEach(function(row){
            guid(row.id);if(rows[row.id]||typeof row.entity!=="string"||!row.entity||typeof row.path!=="string"||!row.path||
                !row.properties||Array.isArray(row.properties))fail("Physical full graph has invalid nodes");rows[row.id]=row;
        });
        if(!rows[event]||rows[event].entity!=="Event"||rows[event].path!==value.event.path)fail("Physical full graph root differs");
        var seen={};value.edges.forEach(function(edge){
            keys(edge,["source","relationship","target"]);var key=canonical(edge);
            if(!rows[edge.source]||!rows[edge.target]||typeof edge.relationship!=="string"||!edge.relationship||seen[key])fail("Physical full graph edge is dangling/duplicated");seen[key]=true;
        });
        value.nodes.sort(function(a,b){var x=[a.entity,a.path,a.id],y=[b.entity,b.path,b.id];for(var i=0;i<3;i++){if(x[i]<y[i])return -1;if(x[i]>y[i])return 1;}return 0;});
        value.edges.sort(function(a,b){var x=[a.source,a.relationship,a.target],y=[b.source,b.relationship,b.target];for(var i=0;i<3;i++){if(x[i]<y[i])return -1;if(x[i]>y[i])return 1;}return 0;});return value;
    }
    function inventory(raw){
        var value=clone(raw);keys(value,["nodes","counts","root"]);
        if(!Array.isArray(value.nodes)||!value.nodes.length||value.nodes.length>10000||value.root.id!==event)fail("Physical census root/membership differs");
        keys(value.counts,classes);var rows={},counts={};classes.forEach(function(type){counts[type]=0;integer(value.counts[type]);});
        value.nodes.forEach(function(row){
            keys(row,["id","entity","path","properties","relationships"]);guid(row.id);
            if(rows[row.id]||!fields[row.entity]||typeof row.path!=="string"||!row.path)fail("Physical census has duplicate/unknown identities");
            keys(row.relationships,Object.keys(fields[row.entity]));
            keys(row.properties,row.entity==="EventMixerMaster"?["maxInstances","instanceStealing"]:[]);
            Object.keys(row.properties).forEach(function(key){integer(row.properties[key]);});
            Object.keys(row.relationships).forEach(function(key){guid(row.relationships[key]);});
            rows[row.id]=row;counts[row.entity]++;
        });
        if(!same(counts,value.counts)||!rows[event]||rows[event].entity!=="Event"||rows[event].path!==value.root.path)fail("Physical census counts/root differ");
        value.nodes.forEach(function(row){Object.keys(row.relationships).forEach(function(key){
            var expected=fields[row.entity][key],target=rows[row.relationships[key]];
            if(!target||(Array.isArray(expected)?expected:[expected]).indexOf(target.entity)<0)fail("Physical census typed ownership is dangling");
        });});
        var track=rows[event].relationships.masterTrack,mixer=rows[event].relationships.mixer;
        if(!rows[masterId]||rows[masterId].entity!=="EventMixerMaster"||rows[track].relationships.event!==event||
                rows[track].relationships.mixerGroup!==masterId||rows[mixer].relationships.event!==event||rows[mixer].relationships.masterBus!==masterId||
                rows[masterId].relationships.groupTrack!==track||rows[masterId].relationships.mixer!==mixer||
                [event,track,mixer,masterId].filter(function(id,i,a){return a.indexOf(id)===i;}).length!==4)
            fail("Physical Event owner is not uniquely reciprocal");
        var expected={};expected[masterId+"/mixerGroup"]=[track];expected[masterId+"/masterBus"]=[mixer];
        expected[track+"/masterTrack"]=[event];expected[track+"/groupTrack"]=[masterId];expected[mixer+"/mixer"]=[event,masterId].sort();
        Object.keys(expected).forEach(function(key){var target=key.split("/")[0],field=key.split("/")[1],sources=[];
            value.nodes.forEach(function(row){if(row.relationships[field]===target)sources.push(row.id);});
            if(!same(sources.sort(),expected[key]))fail("Physical owner slot is shared");
        });
        ["MasterTrack","EventMixer"].forEach(function(type){var owners=value.nodes.filter(function(row){return row.entity===type&&row.relationships.event===event;}).map(function(row){return row.id;});
            if(!same(owners,[type==="MasterTrack"?track:mixer]))fail("Physical Event has another owner");
        });
        value.nodes.sort(function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;});return value;
    }
    function state(raw){
        keys(raw,["graph","census"]);var result={graph:graph(raw.graph),census:inventory(raw.census)};
        var rows={};result.graph.nodes.forEach(function(row){rows[row.id]=row;});
        var selected=[event,contract.owner.master_track,contract.owner.event_mixer,masterId];
        selected.forEach(function(id){var row=result.census.nodes.filter(function(n){return n.id===id;})[0],full=rows[id];
            if(!row||!full||row.entity!==full.entity||row.path!==full.path)fail("Physical full graph/census identity differs");
            Object.keys(row.properties).forEach(function(key){if(full.properties[key]!==row.properties[key])fail("Physical full graph/census fields differ");});
            Object.keys(row.relationships).forEach(function(key){var actual=result.graph.edges.filter(function(e){return e.source===id&&e.relationship===key;}).map(function(e){return e.target;});
                if(!same(actual,[row.relationships[key]]))fail("Physical full graph/census links differ");
            });
        });return result;
    }
    var before=state(contract.before),after=state(contract.expected_after),projected=clone(before);
    var root=before.census.nodes.filter(function(n){return n.id===event;})[0];
    if(!contract.owner||contract.owner.event!==event||contract.owner.mixer!==masterId||
            contract.owner.master_track!==root.relationships.masterTrack||contract.owner.event_mixer!==root.relationships.mixer)
        fail("Physical contract selected owner differs from reciprocal census");
    var old=before.census.nodes.filter(function(n){return n.id===masterId;})[0].properties;
    if(old.maxInstances!==request.expected_current||integer(old.instanceStealing)>2147483647)fail("Physical original fields differ");
    projected.census.nodes.filter(function(n){return n.id===masterId;})[0].properties.maxInstances=request.value;
    var physical=projected.graph.nodes.filter(function(n){return n.id===masterId;})[0];physical.properties.maxInstances=request.value;
    if(Object.prototype.hasOwnProperty.call(physical,"maxInstances"))physical.maxInstances=request.value;
    if(!same(projected,after))fail("Physical expected delta includes unreviewed changes");
    function fence(stage){phase=stage;phases.push(stage);env.fence(stage);
        if(!same(identity(env.identity()),contract.project_identity))fail("Original physical project/runtime identity changed");}
    function observeOne(stage){
        var raw=env.read(event,10000);observations.push({stage:stage,value:raw});
        if(contract.physical_source_sha256&&!same(raw&&raw.source_sha256,contract.physical_source_sha256))
            fail("Physical full-sidecar constituent source changed at runtime");
        if(!raw||!same(identity(raw.identity),contract.project_identity))fail("Physical graph/census observation identity changed");
        var c=raw.census;
        if(!c||c.schema!==1||c.complete!==true||c.truncated!==false||!same(c.problems,[])||c.handoff_verified!==true||
                !same(c.coverage.slice().sort(),classes)||!same(c.identity,contract.project_identity)||
                !same(c.last_identity,contract.project_identity)||typeof c.probe_nonce!=="string"||!/^[0-9a-f]{32}$/.test(c.probe_nonce)||
                integer(c.identity_checks)<1||!Array.isArray(c.identity_observations)||!c.identity_observations.length||
                !c.passes||!same(c.passes.first,c.passes.second))fail("Physical census is incomplete or changed");
        c.identity_observations.forEach(function(row){if(!same(identity(row.identity),contract.project_identity))fail("Physical runtime drift inside census");});
        var current=state({graph:raw.graph,census:c.passes.first});
        if(!same(current.graph,graph(raw.graph_after)))fail("Full physical Event graph changed during census access");
        return current;
    }
    function observe(stage){
        var first=observeOne(stage+"_first"),second=observeOne(stage+"_second");
        if(!same(first,second))fail("Complete physical Event graph/census changed between observations");
        return second;
    }
    function read(stage){
        fence(stage);var current=observe(stage);fence(stage+"_after");return current;
    }
    function objects(expected){
        var rows={};expected.census.nodes.forEach(function(row){rows[row.id]=row;});
        var list=[event,contract.owner.master_track,contract.owner.event_mixer,masterId],found={};
        list.forEach(function(id){
            var object=env.lookup(id),row=rows[id];
            if(!object||object.id!==id||object.entity!==row.entity||object.isValid!==true||typeof object.getPath!=="function")fail("Physical endpoint identity/liveness differs");
            var path=object.getPath();if(path===undefined||path===null)path=id;
            if(path!==row.path)fail("Physical endpoint path changed");
            Object.keys(row.relationships).forEach(function(key){
                var direct=object[key],relation=object.relationships&&object.relationships[key],ds=relation&&relation.destinations;
                if(!direct||direct.id!==row.relationships[key]||direct.isValid!==true||!rows[direct.id]||direct.entity!==rows[direct.id].entity||
                        !relation||relation.cardinality!=="ToOne"||!Array.isArray(ds)||ds.length!==1||!ds[0]||
                        ds[0].id!==direct.id||ds[0].entity!==direct.entity||ds[0].isValid!==true)fail("Physical imminent reciprocal owner changed");
            });found[id]=object;
        });
        var master=found[masterId];
        if(!master.properties||master.properties.maxInstances===undefined||master.properties.instanceStealing===undefined||
                master.maxInstances!==rows[masterId].properties.maxInstances||master.instanceStealing!==old.instanceStealing)
            fail("Physical imminent field/declaration changed");
        fence(phase+"_endpoints");
        // Host/session readers are not presumed inert. Re-observe the WHOLE
        // bound graph/census after the final host callback, not just this value.
        if(!same(observe(phase+"_boundary"),expected))fail("Physical full state changed after the last host guard");
        if(master.id!==masterId||master.entity!=="EventMixerMaster"||master.isValid!==true||
                master.instanceStealing!==old.instanceStealing||master.maxInstances!==rows[masterId].properties.maxInstances)
            fail("Physical field changed at assignment boundary");
        return master;
    }
    function error(original){var message;try{message=String(original&&original.message!==undefined?original.message:original);}catch(ignored){message="Unreadable physical error";}
        var wrapped=Error("Physical instance limit stopped at "+phase+": "+message);
        wrapped.detail={phase:phase,phases:phases.slice(),journal:journal?clone(journal):null,observations:observations.slice(),
            before:clone(before),expected_after:clone(after),contract_sha256:contract.contract_sha256,
            writes_may_have_applied:writesMayHaveApplied||inverseMayHaveApplied,state_uncertain:writesMayHaveApplied||inverseMayHaveApplied,
            cause_type:original&&original.name||null,cause_code:original&&original.code||null,
            cause_message:message,cause_detail:original&&original.detail!==undefined?original.detail:null};return wrapped;
    }
    return {
        verifyOpening:function(){
            try{if(attempted)fail("Physical opening cannot verify an already attempted transaction");
                if(!same(read("opening"),before))fail("Physical original state changed before opening");
                objects(before);if(!same(read("opening_final"),before))fail("Physical original state changed at opening handoff");
                return {verified:true,native_qualified:false};
            }catch(original){throw error(original);}
        },
        verifyEnd:function(){
            try{if(!completed||recovered)fail("Physical successful close needs an unrecovered completed transaction");
                if(!same(read("close"),after))fail("Physical expected state changed before close");
                objects(after);if(!same(read("close_final"),after))fail("Physical expected state changed at close handoff");
                return {verified:true,native_qualified:false};
            }catch(original){throw error(original);}
        },
        verifyRestored:function(){
            try{if(!recovered)fail("Physical recovery close needs verified original state");
                if(!same(read("recovered_close"),before))fail("Physical original state changed before recovery close");
                objects(before);if(!same(read("recovered_close_final"),before))fail("Physical original state changed at recovery close handoff");
                return {verified:true,native_qualified:false};
            }catch(original){throw error(original);}
        },
        apply:function(operationId){
            try{
                if(attempted||typeof operationId!=="string"||!/^[A-Za-z0-9_.-]{1,128}$/.test(operationId))fail("Physical transaction is single-attempt with exact operationId");
                attempted=true;
                var current=read("forward_before");if(!same(current,before))fail("Original full physical state changed before setter");
                var master=objects(before);
                if(contract.no_op){var again=read("forward_noop");if(!same(again,before))fail("Physical no-op state changed");completed=true;return {changed:false,journal:null,observation:again,native_qualified:false};}
                phase="journal";journal={kind:"physical_instance_limit",operation_id:operationId,id:masterId,
                    event:event,property:"maxInstances",before:request.expected_current,written:request.value,
                    instance_stealing_raw:old.instanceStealing,contract_sha256:contract.contract_sha256};
                env.record(clone(journal));
                // A journal callback can read SDK/host state. Repeat the COMPLETE
                // state and endpoints after it, before the actual setter.
                if(!same(read("forward_imminent"),before))fail("Physical state changed while recording journal");
                master=objects(before);phase="forward_setter";writesMayHaveApplied=true;master.maxInstances=request.value;
                current=read("forward_after");if(!same(current,after))fail("Physical setter changed unreviewed state or did not take");
                objects(after);if(!same(read("forward_final"),after))fail("Physical final state changed");
                completed=true;return {changed:true,journal:clone(journal),observation:current,native_qualified:false};
            }catch(original){throw error(original);}
        },
        recover:function(){
            try{
                if(!attempted)fail("Physical recovery requires the original attempted transaction");
                var current=read("recovery_before");
                if(same(current,before)){objects(before);if(!same(read("recovery_noop"),before))fail("Original state changed during recovery no-op");
                    recovered=true;return {restored:true,inverse_applied:false,journal:journal?clone(journal):null,observation:current,native_qualified:false};}
                if(!journal||!writesMayHaveApplied||!same(current,after))fail("Physical state changed outside original journal; refusing inverse");
                var master=objects(after);
                if(!same(read("recovery_imminent"),after))fail("Physical state changed at inverse boundary");
                master=objects(after);phase="inverse_setter";inverseMayHaveApplied=true;master.maxInstances=journal.before;
                current=read("recovery_after");if(!same(current,before))fail("Physical inverse did not restore full original state");
                objects(before);if(!same(read("recovery_final"),before))fail("Physical original state changed at recovery handoff");
                recovered=true;return {restored:true,inverse_applied:true,journal:clone(journal),observation:current,native_qualified:false};
            }catch(original){throw error(original);}
        },
        inspect:function(){return {attempted:attempted,completed:completed,recovered:recovered,phase:phase,journal:journal?clone(journal):null,
            writes_may_have_applied:writesMayHaveApplied||inverseMayHaveApplied,state_uncertain:(writesMayHaveApplied||inverseMayHaveApplied)&&!recovered,
            observations:observations.slice(),native_qualified:false};}
    };
}

function createInstanceLimitRuntime(suppliedScope, suppliedContract, env) {
    try{return createInstanceLimitRuntimeUnchecked(suppliedScope,suppliedContract,env);}
    catch(original){
        // Constructor refusal occurs before any setter; retain full supplied
        // evidence even though the private component was never opened.
        if(!original.detail)original.detail={phase:"constructor",authorization_scope:suppliedScope,
            contract:suppliedContract,writes_may_have_applied:false,state_uncertain:false,
            cause_type:original.name||null,cause_message:String(original.message||original)};
        throw original;
    }
}
