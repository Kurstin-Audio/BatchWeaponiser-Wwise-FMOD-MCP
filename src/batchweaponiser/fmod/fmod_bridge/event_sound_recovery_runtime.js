/* Private recovery runtime candidate. Host-owned SDK callbacks only; not a
 * public dispatcher. Python must own Token, lease, source pin and durable report.
 * No retry, automatic rollback, session adoption, Save or Build is provided.
 */
function createEventSoundRecoveryRuntime(authority, suppliedContract, env) {
    var LIMIT=4194304, GUID=/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/;
    function fail(message) {throw Error(message);}
    function clone(v) {var s=JSON.stringify(v);if(!s || s.length>LIMIT)fail("recovery evidence budget exceeded");return JSON.parse(s);}
    function canonical(v) {
        if(v===null || typeof v!=="object")return JSON.stringify(v);
        if(Object.prototype.toString.call(v)==="[object Array]")return "["+v.map(canonical).join(",")+"]";
        return "{"+Object.keys(v).sort().map(function(k){return JSON.stringify(k)+":"+canonical(v[k]);}).join(",")+"}";
    }
    function same(a,b) {return canonical(a)===canonical(b);}
    function keys(v,expected) {if(!v || !same(Object.keys(v).sort(),expected.slice().sort()))fail("recovery object shape differs");}
    function guid(v) {if(typeof v!=="string" || !GUID.test(v))fail("recovery requires exact GUID");return v;}
    function array(v) {if(Object.prototype.toString.call(v)!=="[object Array]" || v.length>20000)fail("recovery array unavailable or excessive");return v;}
    var grant=clone(authority), contract=clone(suppliedContract), used=false;
    keys(grant,["schema","project_path","workspace_id","event_id","event_path","sound_id","deletions","parent_memberships"]);
    if(grant.schema!==1 || typeof grant.project_path!=="string" || !grant.project_path ||
            typeof grant.event_path!=="string" || grant.event_path.indexOf("event:/")!==0)fail("recovery authority identity missing");
    ["workspace_id","event_id","sound_id"].forEach(function(k){guid(grant[k]);});
    if(!same(grant.deletions,[grant.sound_id]) || !same(grant,contract.authorization) || contract.schema!==1 ||
            contract.action!=="remove_detached_invalid_event_sound" || contract.save_included!==false ||
            contract.build_included!==false || contract.saved_metadata_must_remain_identical!==true ||
            typeof contract.contract_sha256!=="string" || !/^[0-9a-f]{64}$/.test(contract.contract_sha256))fail("recovery contract/authority mismatch");
    var parents={};
    if(array(grant.parent_memberships).length!==2)fail("exactly two parent grants required");
    grant.parent_memberships.forEach(function(row){keys(row,["ref","field","remove"]);guid(row.ref);
        if(parents[row.ref] || row.field!=="modules" || row.remove!==grant.sound_id)fail("invalid membership grant");parents[row.ref]=true;});
    function normalizeNodes(input, diagnostic) {
        var ns=clone(array(input)), seen={};
        ns.forEach(function(row){
            keys(row,diagnostic?["id","entity","path","properties","relationships","isValid"]:["id","entity","path","properties","relationships"]);
            guid(row.id);if(seen[row.id])fail("duplicate recovery graph identity");seen[row.id]=true;
            if(diagnostic && row.isValid!==(row.id===grant.sound_id?false:true))fail("invalid object outside exact candidate");
            Object.keys(row.relationships).forEach(function(k){var rel=row.relationships[k];
                keys(rel,["cardinality","ordered","destinations"]);
                if(["ToOne","ToMany"].indexOf(rel.cardinality)<0 || typeof rel.ordered!=="boolean")fail("invalid relationship contract");
                array(rel.destinations);if(!rel.ordered)rel.destinations.sort();
            });
        });
        ns.forEach(function(row){Object.keys(row.relationships).forEach(function(k){var rel=row.relationships[k], ds=rel.destinations, found={};
            if(rel.cardinality==="ToOne" && ds.length>1)fail("multiple destinations in ToOne relationship");
            ds.forEach(function(id){guid(id);if(!seen[id] || found[id])fail("missing or duplicate relationship destination");found[id]=true;});
        });});
        return ns.sort(function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;});
    }
    var before=normalizeNodes(contract.before_nodes,true), expected=normalizeNodes(contract.expected_after_nodes,false);
    var ids={};before.forEach(function(row){ids[row.id]=row;});
    var sound=ids[grant.sound_id], event=ids[grant.event_id];
    if(!sound || sound.entity!=="EventSound" || !event || event.entity!=="Event" || event.path!==grant.event_path)fail("candidate/Event identity differs");
    function ds(row,key) {if(!row.relationships[key])fail("missing recovery relationship "+key);return row.relationships[key].destinations;}
    if(ds(sound,"event").length)fail("candidate has acquired a target");
    var placement={audioTrack:"GroupTrack",parameter:"Timeline"};
    Object.keys(placement).forEach(function(k){var ds0=ds(sound,k), parent=ids[ds0[0]], ownerKey=k==="audioTrack"?"groupTracks":"timeline";
        if(ds0.length!==1 || !parent || parent.entity!==placement[k] || !parents[parent.id] ||
                !same(ds(parent,"event"),[event.id]) || !same(ds(parent,k==="audioTrack"?"selector":"eventSelector"),[event.id]) ||
                ds(event,ownerKey).indexOf(parent.id)<0)fail("parent identity/ownership differs");});
    Object.keys(sound.relationships).forEach(function(k){if(!placement[k] && ds(sound,k).length)fail("candidate has additional outgoing references");});
    var incoming=[];
    before.forEach(function(row){Object.keys(row.relationships).forEach(function(k){if(ds(row,k).indexOf(sound.id)>=0)incoming.push({ref:row.id,field:k,remove:sound.id});});});
    incoming.sort(function(a,b){return a.ref<b.ref?-1:a.ref>b.ref?1:0;});
    if(!same(incoming,grant.parent_memberships))fail("candidate has additional or missing incoming references");
    var projected=[];
    before.forEach(function(row){if(row.id===sound.id)return;var p=clone(row);delete p.isValid;
        if(parents[row.id])p.relationships.modules.destinations=p.relationships.modules.destinations.filter(function(id){return id!==sound.id;});projected.push(p);});
    if(!same(projected,expected))fail("caller expected_after exceeds exact removal");
    function guard() {env.guard();var identity=env.identity();
        if(identity.project_path!==grant.project_path || identity.workspace_id!==grant.workspace_id)fail("project identity changed");}
    function observe(diagnostic) {
        guard();var g=clone(diagnostic?env.readDiagnostic():env.readOrdinary());guard();
        if(g.schema!==(diagnostic?"event_sound_recovery_diagnostic_v1":1) || g.truncated!==false ||
                !same(g.problems,[]) || !same(g.roots.slice().sort(),contract.roots.slice().sort()) ||
                g.project_path!==grant.project_path || g.workspace_id!==grant.workspace_id ||
                (diagnostic && g.candidate_id!==sound.id))fail("incomplete or wrong-project recovery graph");
        return normalizeNodes(g.nodes,diagnostic);
    }
    return {execute:function(){
        if(used)fail("recovery invocation already used; retry forbidden");used=true;
        var r={ok:false,phase:"preflight",contract_sha256:contract.contract_sha256,before:null,after:null,
            native_acknowledged:false,writes_may_have_applied:false,state_uncertain:false,error:null,
            metadata_delta_verified:false,rollback_confirmed:false};
        try {
            r.before=observe(true);if(!same(r.before,before))fail("live graph changed before recovery");
            r.phase="resolve_candidate";guard();var native=env.lookup(sound.id);
            if(!native || String(native.id)!==sound.id || String(native.entity)!=="EventSound" || native.isValid!==false)fail("native candidate identity/validity changed");
            r.phase="last_prewrite_read";if(!same(observe(true),before))fail("live graph changed at write boundary");
            guard();r.phase="native_delete";r.writes_may_have_applied=true;r.state_uncertain=true;
            var ack=env.deleteExact(native);r.native_acknowledged=ack===true;
            if(ack!==true)fail("native deletion was not explicitly acknowledged");
            r.phase="verify_after";r.after=observe(false);if(!same(r.after,expected))fail("native recovery changed undeclared graph content");
            r.ok=true;r.phase="graph_verified";r.state_uncertain=false;
        } catch(e) {r.error={phase:r.phase,message:String(e&&e.message!==undefined?e.message:e)};}
        return clone(r);
    }};
}
