/* Fixed EventSound reference transaction. The host supplies only trusted SDK
 * readers/resolvers; model input supplies JSON, never callbacks or JavaScript.
 * This memory journal is NOT the Python durable journal/Token/Metadata boundary.
 */
function createEventReferenceRuntime(suppliedScope, suppliedContract, env) {
    var LIMIT=4194304, GUID=/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/;
    function fail(message,detail) {var e=env.error?env.error(message,detail||null):new Error(message);e.code="E_AMBIGUOUS";e.detail=detail||null;throw e;}
    function copy(value) {var text=JSON.stringify(value);if(!text||text.length>LIMIT)fail("Event reference evidence exceeds budget");return JSON.parse(text);}
    function same(a,b) {return env.canonical(a)===env.canonical(b);}
    function message(e) {try{return String(e&&e.message!==undefined?e.message:e);}catch(ignored){return "Unreadable Event reference exception";}}
    function object(value) {return value&&typeof value==="object"&&Object.prototype.toString.call(value)!=="[object Array]";}
    function keys(value,expected) {if(!object(value)||!same(Object.keys(value).sort(),expected.slice().sort()))fail("Event reference object shape mismatch");}
    function array(value) {if(Object.prototype.toString.call(value)!=="[object Array]"||value.length>20000)fail("Event reference array unavailable or excessive");return value;}
    function id(value) {if(typeof value!=="string"||!GUID.test(value))fail("Event reference requires a canonical GUID");return value;}
    function ids(value) {var seen={},out=[];array(value).forEach(function(v){id(v);if(seen[v])fail("Duplicate Event reference GUID");seen[v]=true;out.push(v);});return out.sort();}
    function rows(value) {var out={},list=array(value);list.forEach(function(row){if(!object(row)||out[id(row.id)])fail("Duplicate or malformed Event reference row");out[row.id]=row;});return out;}
    function scope(value) {
        keys(value,["schema","project_path","workspace_id","source","owner_event","existing_objects","event_refs","affected_event_ids","affected_bank_ids","deletions"]);
        if(value.schema!==1||typeof value.project_path!=="string"||!value.project_path)fail("Event reference authority schema/path unavailable");
        var out=copy(value),seen={};["workspace_id","source","owner_event"].forEach(function(k){id(out[k]);});
        ["event_refs","affected_event_ids","affected_bank_ids","deletions"].forEach(function(k){out[k]=ids(out[k]);});
        if(out.deletions.length)fail("Event reference deletion permission is forbidden");
        array(out.existing_objects).forEach(function(row){
            keys(row,["ref","allowed_fields"]);id(row.ref);if(seen[row.ref])fail("Duplicate field grant");seen[row.ref]=true;
            var fs=array(row.allowed_fields);if(fs.length>2)fail("Too many Event reference fields");
            fs.forEach(function(f,i){if(["event","references"].indexOf(f)<0||fs.indexOf(f)!==i)fail("Unsupported Event reference field");});fs.sort();
        });
        out.existing_objects.sort(function(a,b){return a.ref<b.ref?-1:a.ref>b.ref?1:0;});return out;
    }
    var grant=scope(suppliedScope),contract=copy(suppliedContract);
    if(contract.schema!==1||!same(grant,scope(contract.authorization_scope))||typeof contract.contract_sha256!=="string"||!/^[0-9a-f]{64}$/.test(contract.contract_sha256))
        fail("Event reference contract is not bound to the independent scope");
    var resolved=contract.resolved,identity=contract.project_identity;
    keys(resolved,["owner","instrument","previous","destination"]);
    Object.keys(resolved).forEach(function(k){keys(resolved[k],["id","entity","path"]);id(resolved[k].id);
        var allowed=k==="instrument"?["EventSound"]:k==="owner"?["Event"]:["Event","Snapshot"];
        if(allowed.indexOf(resolved[k].entity)<0||typeof resolved[k].path!=="string"||!resolved[k].path)fail("Event reference resolved type/path mismatch");
        if((k==="previous"||k==="destination")&&resolved[k].entity==="Snapshot"&&resolved[k].path!==resolved[k].id&&resolved[k].path.indexOf("snapshot:/")!==0)
            fail("Snapshot EventSound.event path must use snapshot:/ or the literal GUID");
        if((k==="previous"||k==="destination")&&resolved[k].entity==="Event"&&resolved[k].path!==resolved[k].id&&resolved[k].path.indexOf("event:/")!==0)
            fail("Event EventSound.event path must use event:/ or the literal GUID");});
    var source=resolved.instrument.id,owner=resolved.owner.id,previous=resolved.previous.id,destination=resolved.destination.id;
    var roots=Object.keys((function(){var r={};r[owner]=true;r[previous]=true;r[destination]=true;return r;})()).sort();
    if(grant.source!==source||grant.owner_event!==owner||grant.project_path!==identity.project_path||grant.workspace_id!==identity.workspace_id)
        fail("Event reference authority source/owner/project mismatch");
    var cap=contract.request.max_nodes;
    if(typeof cap!=="number"||Math.floor(cap)!==cap||cap<1||cap>10000)fail("Event reference graph budget invalid");
    var fieldGrants={};grant.existing_objects.forEach(function(row){fieldGrants[row.ref]=row.allowed_fields;});
    function allowedField(ref,field) {if(!fieldGrants[ref]||fieldGrants[ref].indexOf(field)<0)fail("Independent Event reference field grant missing: "+field);}
    allowedField(source,"event");
    [previous,destination].forEach(function(ref){if(grant.event_refs.indexOf(ref)<0)fail("Independent Event target use grant missing");});
    if(previous!==destination){allowedField(previous,"references");allowedField(destination,"references");}
    if(contract.no_op!==(previous===destination))fail("Event reference no-op contract mismatch");
    function census(raw) {
        if(!raw||raw.schema!==2||raw.truncated!==false||!raw.problems||raw.problems.length)fail("Event dependency census incomplete");
        var out={};["schema","project_path","workspace_id","audio_files","sounds","events","event_instruments","banks"].forEach(function(k){out[k]=copy(raw[k]);});
        if(out.project_path!==identity.project_path||out.workspace_id!==identity.workspace_id)fail("Event census project changed");
        ["audio_files","sounds","events","event_instruments","banks"].forEach(function(k){rows(out[k]);out[k].sort(function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;});});
        out.audio_files.forEach(function(row){row.sound_ids=ids(row.sound_ids);if(typeof row.asset_path!=="string")fail("Audio path unreadable");row.asset_path=row.asset_path.replace(/\\/g,"/");});
        out.events.forEach(function(row){["sound_ids","instrument_ids","reference_ids","bank_ids"].forEach(function(k){row[k]=ids(row[k]);});});
        out.banks.forEach(function(row){row.event_ids=ids(row.event_ids);});
        out.event_instruments.forEach(function(row){
            if(["EventSound","CommandSound"].indexOf(row.entity)<0||!object(row.relationships))fail("Event instrument relationship map unavailable");
            var links=[];
            Object.keys(row.relationships).forEach(function(k){var r=row.relationships[k];
                keys(r,["cardinality","ordered","destinations"]);if(["ToOne","ToMany"].indexOf(r.cardinality)<0||typeof r.ordered!=="boolean")fail("Unknown Event relationship contract");
                var ds=array(r.destinations);ids(ds.map(function(d){keys(d,["id","entity"]);if(typeof d.entity!=="string")fail("Unknown Event reference entity");return d.id;}));
                if(r.cardinality==="ToOne"&&ds.length>1)fail("Malformed Event ToOne relation");
                if(!r.ordered)ds.sort(function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;});
                ds.forEach(function(d){if(d.entity==="Event"||d.entity==="Snapshot")links.push({relationship:k,target_id:d.id});});
            });
            links.sort(function(a,b){var x=a.relationship+":"+a.target_id,y=b.relationship+":"+b.target_id;return x<y?-1:x>y?1:0;});
            if(!same(links,row.event_references))fail("Event reference summary differs from declared relationships");
        });return out;
    }
    function graph(core,root) {
        keys(core,["event","graph_version","nodes","edges"]);
        if(core.graph_version!==2||core.event.id!==root)fail("Event graph root/schema mismatch");
        var expectedRoot=root===owner?"Event":root===previous?resolved.previous.entity:root===destination?resolved.destination.entity:"Event";
        if(["Event","Snapshot"].indexOf(expectedRoot)<0)fail("Event graph root has an unsupported entity");
        var ns=rows(core.nodes);if(!ns[root]||ns[root].entity!==expectedRoot)fail("Event graph root node missing");
        array(core.edges).forEach(function(e){keys(e,["source","relationship","target"]);if(!ns[e.source]||!ns[e.target])fail("Event graph edge is dangling");});
        core.nodes.sort(function(a,b){var ak=[a.entity,a.path,a.id],bk=[b.entity,b.path,b.id];for(var i=0;i<3;i++){if(ak[i]<bk[i])return -1;if(ak[i]>bk[i])return 1;}return 0;});
        core.edges.sort(function(a,b){var ak=[a.source,a.relationship,a.target],bk=[b.source,b.relationship,b.target];for(var i=0;i<3;i++){if(ak[i]<bk[i])return -1;if(ak[i]>bk[i])return 1;}return 0;});return core;
    }
    function normalize(state) {
        keys(state,["graphs","census"]);keys(state.graphs,roots);var result={graphs:{},census:census(state.census)},count=0;
        roots.forEach(function(root){result.graphs[root]=graph(copy(state.graphs[root]),root);count+=result.graphs[root].nodes.length;});
        if(count>cap)fail("Combined Event reference graph exceeds cap");return result;
    }
    var before=normalize(contract.before),expected=normalize(contract.expected_after),projected=copy(before);
    function edgesAndImpact(c) {
        var events=rows(c.events),instruments=rows(c.event_instruments),links=[],contexts=[],inverse={};
        Object.keys(events).forEach(function(e){inverse[e]=[];});
        Object.keys(instruments).forEach(function(i){var instrument=instruments[i];
            if(instrument.entity==="EventSound") {
                var relation=instrument.relationships.event;
                if(!relation||relation.cardinality!=="ToOne")fail("EventSound.event missing");
                relation.destinations.forEach(function(d){if(!events[d.id]||events[d.id].entity!==d.entity)fail("EventSound target missing from census");inverse[d.id].push(i);});
            }
        });
        Object.keys(events).forEach(function(e){var event=events[e];
            var refs=event.reference_ids.filter(function(i){if(!instruments[i])fail("Unknown inverse Event instrument");return instruments[i].entity==="EventSound";}).sort();
            if(!same(refs,inverse[e].sort()))fail("Event references inverse mismatch");
            event.instrument_ids.forEach(function(i){var instrument=instruments[i];if(!instrument)fail("Unknown Event instrument context");if(i===source)contexts.push(e);
                instrument.event_references.forEach(function(link){if(!events[link.target_id])fail("Unknown Event dependency destination");links.push({source:e,target:link.target_id,instrument:i,relationship:link.relationship});});});
        });
        if(!same(contexts.sort(),[owner]))fail("EventSound has ambiguous or mismatched context");
        var selected=links.filter(function(e){return e.instrument===source;});
        if(selected.length!==1||selected[0].source!==owner||selected[0].target!==previous||selected[0].relationship!=="event")fail("EventSound expected reference changed");
        var incoming={};links.forEach(function(e){(incoming[e.target]||(incoming[e.target]=[])).push(e.source);});
        var seen={},pending=[owner],work=0;
        while(pending.length){if(++work>640000)fail("Event influence budget exceeded");var current=pending.pop();if(seen[current])continue;seen[current]=true;
            (incoming[current]||[]).forEach(function(i){if(!seen[i])pending.push(i);});}
        Object.keys(seen).forEach(function(e){if(grant.affected_event_ids.indexOf(e)<0)fail("Affected Event exceeds independent grant");
            events[e].bank_ids.forEach(function(b){if(grant.affected_bank_ids.indexOf(b)<0)fail("Affected Bank exceeds independent grant");});});
        selected[0].target=destination;
        var outgoing={};links.forEach(function(e){(outgoing[e.source]||(outgoing[e.source]=[])).push(e.target);});
        var active={},done={},stack=[{id:owner,index:0}];active[owner]=true;work=0;
        while(stack.length){if(++work>640000)fail("Event cycle budget exceeded");var top=stack[stack.length-1],children=outgoing[top.id]||[];
            if(top.index===children.length){delete active[top.id];done[top.id]=true;stack.pop();continue;}
            var child=children[top.index++];if(active[child])fail("Event reference would reach a cycle");
            if(!done[child]){active[child]=true;stack.push({id:child,index:0});}}
        return {events:events,instruments:instruments};
    }
    var model=edgesAndImpact(before.census);
    env.ownership(before.graphs[owner],source);
    var sourceNode=rows(before.graphs[owner].nodes)[source];
    if(!sourceNode||sourceNode.entity!=="EventSound"||sourceNode.path!==resolved.instrument.path)fail("EventSound graph identity mismatch");
    var targetEdges=projected.graphs[owner].edges.filter(function(e){return e.source===source&&e.relationship==="event";});
    if(targetEdges.length!==1||targetEdges[0].target!==previous)fail("EventSound graph target changed");
    if(previous!==destination) {
        targetEdges[0].target=destination;
        var ns=rows(projected.graphs[owner].nodes),targetNode=rows(before.graphs[destination].nodes)[destination];
        if(ns[destination]&&!same(ns[destination],targetNode))fail("Event target leaf differs from independent graph");
        if(!ns[destination])projected.graphs[owner].nodes.push(copy(targetNode));
        if(previous!==owner){if(projected.graphs[owner].edges.some(function(e){return e.source===previous;}))fail("Referenced Event is traversed as owned contents");
            if(!projected.graphs[owner].edges.some(function(e){return e.target===previous;}))projected.graphs[owner].nodes=projected.graphs[owner].nodes.filter(function(n){return n.id!==previous;});}
        var instruments=rows(projected.census.event_instruments),events=rows(projected.census.events);
        if(instruments[source].entity!=="EventSound"||!same(instruments[source].relationships.event.destinations,[{id:previous,entity:resolved.previous.entity}]))fail("EventSound census source mismatch");
        instruments[source].relationships.event.destinations=[{id:destination,entity:resolved.destination.entity}];
        instruments[source].event_references=[{relationship:"event",target_id:destination}];
        if(events[previous].reference_ids.indexOf(source)<0||events[destination].reference_ids.indexOf(source)>=0)fail("Inverse target membership changed");
        events[previous].reference_ids=events[previous].reference_ids.filter(function(i){return i!==source;});events[destination].reference_ids.push(source);
    }
    projected.census.truncated=false;projected.census.problems=[];
    if(!same(normalize(projected),expected))fail("Event reference expected-after includes unreviewed effects");
    var attempted=false,finished=false,recovered=false,failed=false,operationId=null,journal=null,lastBefore=null,lastAfter=null,phase="ready";
    function identityCheck() {if(!same(env.identity(),identity))fail("Event reference runtime project/version identity changed");}
    function snapshot() {
        identityCheck();var raw={graphs:{},census:null};
        try {roots.forEach(function(root){raw.graphs[root]=env.readGraph(root,cap);});raw.census=env.readCensus(cap);identityCheck();return normalize(raw);}
        catch(e){var annotated=new Error(message(e));annotated.partial_observation=raw;throw annotated;}
    }
    function objects() {
        var found={};Object.keys(resolved).forEach(function(k){var r=resolved[k],o=env.resolve(r.id);
            if(!o||o.isValid!==true||String(o.id)!==r.id||String(o.entity)!==r.entity)fail("Live Event reference identity/type changed");
            var path=typeof o.getPath==="function"?o.getPath():null;if(String(path||o.id)!==r.path)fail("Live Event reference path changed");found[k]=o;});return found;
    }
    function error(e,inverseStarted) {failed=true;var partial=null;try{partial=e&&e.partial_observation||null;}catch(ignored){}
        return {phase:phase,message:message(e),journal:journal,
        before:lastBefore,after:lastAfter,partial_observation:partial,
        writes_may_have_applied:attempted||!!inverseStarted,state_uncertain:attempted||!!inverseStarted};}
    return {
        apply:function(op,expectedHash) {
            try {
                phase="preflight";
                if(attempted||finished||recovered||failed||typeof op!=="string"||!op||expectedHash!==contract.contract_sha256)fail("Event reference operation is not a fresh bound step");
                operationId=op;lastBefore=snapshot();if(!same(lastBefore,before))fail("Event reference before snapshot changed");
                var found=objects();env.ownership(lastBefore.graphs[owner],source);
                phase="prewrite_snapshot";lastBefore=snapshot();if(!same(lastBefore,before))fail("Event reference changed immediately before assignment");
                identityCheck();if(!found.instrument.event||String(found.instrument.event.id)!==previous)fail("EventSound current target changed");
                if(previous===destination){finished=true;phase="verified_noop";return {changed:false,before:lastBefore,after:lastBefore,journal:null};}
                journal={operationId:op,source:source,property:"event",beforeId:previous,writtenId:destination,contract_sha256:contract.contract_sha256};
                phase="assign";attempted=true;found.instrument.event=found.destination;
                phase="verify_after";lastAfter=snapshot();if(!same(lastAfter,expected))fail("Event reference assignment changed unreviewed content");
                objects();env.ownership(lastAfter.graphs[owner],source);finished=true;phase="verified";
                return {changed:true,before:lastBefore,after:lastAfter,journal:journal};
            } catch(e){var detail=error(e,false);fail("Event reference apply stopped at "+phase,detail);}
        },
        verifyEnd:function() {
            try {
                phase="end_verify";
                if(!finished||failed||recovered)fail("Event reference step requires recovery, not endPlan");
                lastAfter=snapshot();if(!same(lastAfter,expected))fail("Event reference changed before endPlan");
                return {verified:true,contract_sha256:contract.contract_sha256};
            } catch(e){fail("Event reference end verification failed",error(e,false));}
        },
        recover:function() {
            var inverseStarted=false;
            try {
                phase="recovery_snapshot";lastAfter=snapshot();
                if(same(lastAfter,before)){recovered=true;return {restored:true,inverseApplied:false,observation:lastAfter,journal:journal};}
                if(!attempted||recovered||!same(lastAfter,expected))fail("Event reference recovery refuses a third or unowned state");
                var found=objects();env.ownership(lastAfter.graphs[owner],source);
                phase="recovery_prewrite";lastAfter=snapshot();if(!same(lastAfter,expected))fail("Event reference changed immediately before inverse");
                identityCheck();if(!found.instrument.event||String(found.instrument.event.id)!==destination)fail("Event reference inverse CAS failed");
                phase="inverse_assign";inverseStarted=true;found.instrument.event=found.previous;
                phase="verify_restored";lastAfter=snapshot();if(!same(lastAfter,before))fail("Event reference inverse changed unreviewed content");
                objects();env.ownership(lastAfter.graphs[owner],source);recovered=true;
                return {restored:true,inverseApplied:true,observation:lastAfter,journal:journal};
            } catch(e){return {restored:false,inverseApplied:inverseStarted,detail:error(e,inverseStarted)};}
        }
    };
}
