/* Private fixed SDK inverse, NOT embedded/exported by the deployed Bridge.
 * Python must authenticate the ORIGINAL ordered successful SDK receipts and a
 * fresh independent restore Token/lease/scope, protect all physical Assets, and
 * enforce complete Metadata prefixes. Callbacks are fixed repository code, not
 * caller JavaScript. This primitive proves MODEL deletion only. deleteObject
 * may have physical effects: model ownership grants NO physical removal right.
 * Native tombstones, asynchronous effects and full host recovery are unqualified.
 */
function createOwnedAudioRecoveryRuntime(suppliedOriginal, suppliedEntries, suppliedScope, env) {
    var used=false, HEX=/^[0-9a-f]{64}$/, GUID=/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/;
    function fail(s){throw Error(s);}
    function clone(v,limit){
        var codec=createJsonReportStore({value:v});
        try {if(codec.manifest().bytes>(limit||64*1024*1024))fail('Recovery JSON budget exceeded');
            return JSON.parse(JSON.stringify(v));}finally{codec.discard();}
    }
    function canonical(v){
        if(v===null || typeof v!=='object')return JSON.stringify(v);
        if(Array.isArray(v))return '['+v.map(canonical).join(',')+']';
        return '{'+Object.keys(v).sort().map(function(k){return JSON.stringify(k)+':'+canonical(v[k]);}).join(',')+'}';
    }
    function same(a,b){return canonical(a)===canonical(b);}
    function exact(v,keys){if(!v || Array.isArray(v) || typeof v!=='object' ||
            !same(Object.keys(v).sort(),keys.slice().sort()))fail('Invalid recovery data shape');}
    function guid(v){if(typeof v!=='string' || !GUID.test(v))fail('Exact recovery GUID required');return v;}
    function digest(v){if(typeof v!=='string' || !HEX.test(v))fail('Original receipt digest required');return v;}
    function index(s){var result={};s.graph.nodes.forEach(function(n){result[n.id]=n;});return result;}
    // Expected states below are first validated by the existing complete import
    // runtime. Observations are never reduced to a subset: unknown/missing keys,
    // malformed arrays, tombstones, unreachable nodes and >20 changes survive.
    function normalize(raw){
        var s=clone(raw);exact(s,['graph','census']);
        exact(s.graph,['schema','project_path','workspace_id','roots','nodes','problems','truncated']);
        if(s.graph.schema!==1 || s.graph.truncated!==false || !same(s.graph.problems,[]) ||
                !Array.isArray(s.graph.roots) || !Array.isArray(s.graph.nodes) || !Array.isArray(s.census))
            fail('Incomplete recovery graph/census');
        var seen={};
        s.graph.nodes.forEach(function(n){
            exact(n,['id','entity','path','properties','relationships']);guid(n.id);
            if(seen[n.id] || !n.relationships || typeof n.relationships!=='object' || Array.isArray(n.relationships))
                fail('Invalid recovery node');seen[n.id]=true;
            Object.keys(n.relationships).forEach(function(k){var r=n.relationships[k];
                exact(r,['cardinality','ordered','destinations']);
                if(!Array.isArray(r.destinations) || typeof r.ordered!=='boolean')fail('Invalid recovery relationship');
                if(!r.ordered)r.destinations.sort();
            });
        });
        seen={};s.census.forEach(function(r){exact(r,['id','entity','isValid','assetPath']);guid(r.id);
            if(seen[r.id])fail('Duplicate recovery census row');seen[r.id]=true;});
        s.graph.roots.sort();s.graph.nodes.sort(function(a,b){return a.id<b.id?-1:1;});
        s.census.sort(function(a,b){return a.id<b.id?-1:1;});return s;
    }
    var original=clone(suppliedOriginal,16*1024*1024),entries=clone(suppliedEntries),scope=clone(suppliedScope,16*1024*1024);
    exact(original,['graph','census']);
    if(!Array.isArray(entries) || !entries.length || entries.length>500)fail('Complete nonempty ordered receipt vector required');
    var prefixes=[normalize(original)],grants=[],registries={};
    entries.forEach(function(entry){
        exact(entry,['actor','receipt']);exact(entry.receipt,['actor_sha256','report_sha256','report']);
        digest(entry.receipt.actor_sha256);digest(entry.receipt.report_sha256);
        var actor=entry.actor,report=entry.receipt.report,current=prefixes[prefixes.length-1],id;
        if(entry.receipt.actor_sha256!==actor.contract_sha256)
            fail('Original SDK receipt must bind the exact actor contract digest');
        if(actor.kind!=='exact_owned_audio_registration' || report.ok!==true || report.phase!=='complete' ||
                report.attempted!==true || report.move_attempted!==false || report.model_creation_verified!==true ||
                report.state_uncertain!==false || report.returned_id!==report.created_audio_id)
            fail('Only complete original owned-registration SDK returns qualify');
        id=guid(report.returned_id);
        // Re-execute ONLY the pure model proof, using its recorded snapshots.
        // No actual SDK/environment callbacks run during construction. This is
        // not causal authentication: the trusted host must separately do that.
        var model=current,after=normalize(report.observations.handoff.second),sdkCalls=0;
        var simulated=createOwnedAudioRegistrationRuntime(actor,current.graph,current.census,{
            identity:function(){return {project_path:actor.project_path,workspace_id:actor.workspace_id};},
            requirePermission:function(){return true;},assertOwnedInput:function(){return true;},
            readGraph:function(){return clone(model.graph);},readCensus:function(){return clone(model.census);},
            lookup:function(g){var n=index(model)[g];return n?{id:n.id,entity:n.entity,isValid:true}:null;},
            readAssetPath:function(o){return index(model)[o.id].properties.assetPath;},
            importAudio:function(){sdkCalls++;model=after;return {id:id,entity:'AudioFile',isValid:true};}
        }).execute();
        if(sdkCalls!==1 || simulated.ok!==true || !same(simulated,report))fail('Original full SDK receipt/prefix proof disagrees');
        prefixes.push(after);registries[actor.root_folder_id]=true;
        grants.push({id:id,entity:'AudioFile',asset_path:actor.asset_path,
            actor_sha256:entry.receipt.actor_sha256,report_sha256:entry.receipt.report_sha256});
    });
    var project=prefixes[0].graph.project_path,workspace=prefixes[0].graph.workspace_id;
    exact(scope,['schema','project_path','workspace_id','deletions','existing_objects']);
    grants.reverse();
    var registryGrants=Object.keys(registries).sort().map(function(id){return {id:id,entity:'MasterAssetFolder',relationships:['assets']};});
    if(scope.schema!==1 || scope.project_path!==project || scope.workspace_id!==workspace ||
            !same(scope.deletions,grants) || !same(scope.existing_objects,registryGrants))
        fail('Independent literal inverse scope must equal the complete reverse vector');
    var expected=[prefixes[prefixes.length-1]];
    grants.forEach(function(grant){
        var next=clone(expected[expected.length-1]),nodes=index(next),audio=nodes[grant.id];
        if(!audio || audio.entity!=='AudioFile' || next.graph.roots.indexOf(grant.id)!==-1)
            fail('Recovery cannot delete an existing/root/unknown object');
        var rootId=audio.relationships.masterAssetFolder.destinations[0];
        next.graph.nodes.forEach(function(n){Object.keys(n.relationships).forEach(function(k){var ds=n.relationships[k].destinations;
            if(ds.indexOf(grant.id)!==-1){
                if(n.id!==rootId || n.entity!=='MasterAssetFolder' || k!=='assets' || ds.filter(function(g){return g===grant.id;}).length!==1)
                    fail('Owned audio has another consumer/reference; refuse deletion');
                ds.splice(ds.indexOf(grant.id),1);
            }
        });});
        next.graph.nodes=next.graph.nodes.filter(function(n){return n.id!==grant.id;});
        var c=next.census.filter(function(r){return r.id===grant.id;});
        if(c.length!==1 || c[0].isValid!==true || c[0].assetPath!==grant.asset_path)fail('Owned audio census drift');
        c[0].isValid=false;c[0].assetPath=null;expected.push(normalize(next));
    });
    if(!same(expected[expected.length-1].graph,prefixes[0].graph))fail('Inverse does not restore complete original topology');
    var required=['identity','requirePermission','authenticateOriginalReceipts','requireOriginalAssetProtection',
        'requireCompleteMetadataPrefix','readGraph','readCensus','lookup','readAssetPath','deleteExact','recordPhase'];
    if(!env || required.some(function(k){return typeof env[k]!=='function';}))fail('Fixed recovery host callbacks required');
    function identity(){if(!same(clone(env.identity()),{project_path:project,workspace_id:workspace}))fail('Recovery project switched');}
    function guard(step){
        identity();
        if(env.requirePermission()!==true)fail('Fresh consumed restore authority unavailable');
        if(env.authenticateOriginalReceipts(clone(entries))!==true)fail('Original causal receipts unavailable');
        if(env.requireOriginalAssetProtection()!==true)fail('Original complete Assets protection unavailable');
        if(env.requireCompleteMetadataPrefix(step,clone(expected[step]))!==true)fail('Complete inverse Metadata prefix unavailable');
        identity();
    }
    function read(target,key){
        identity();var raw=target[key]={graph:null,census:null};
        raw.graph=clone(env.readGraph(prefixes[0].graph.roots.slice()));raw.census=clone(env.readCensus());
        identity();var observed=normalize(raw);target[key]=observed;return observed;
    }
    function prove(step,result,label){
        var pair=result.observations[label]={first:null,second:null};
        guard(step);var first=read(pair,'first');guard(step);var second=read(pair,'second');
        if(!same(first,second) || !same(second,expected[step]))fail('Complete recovery graph/census differs at '+label);
    }
    function object(g){var o=env.lookup(g.id);
        if(!o || o.isValid!==true || o.id!==g.id || o.entity!=='AudioFile' || env.readAssetPath(o)!==g.asset_path)
            fail('Owned SDK target identity/path changed');return o;
    }
    function errorData(e){var data={name:'Error',message:'Unprintable recovery exception',evidence_complete:true,unreadable_fields:{}};
        function string(value){try{return String(value);}catch(ignored){return 'Unprintable diagnostic exception';}}
        try{data.message=String(e);}catch(f){data.evidence_complete=false;data.unreadable_fields.string=string(f);}
        ['name','message','code','fn','backtrace','detail','stack'].forEach(function(k){
            try{if(e!==null && e!==undefined && e[k]!==undefined)data[k]=clone(e[k]);}
            catch(f){data.evidence_complete=false;data.unreadable_fields[k]=string(f);}
        });return data;
    }
    function record(result){if(env.recordPhase(clone(result))!==true)fail('Complete recovery receipt was not durably authenticated');}
    var result=null,stage='unused',executionMode=null,nextIndex=0,active=false;
    function claim(mode){
        if(used)fail('Recovery runtime cannot be replayed');used=true;executionMode=mode;stage='starting';
        result={ok:false,phase:'before_recovery',attempted:[],verified_deletions:[],observations:{},
            error:null,diagnostic_error:null,publication_error:null,writes_may_have_applied:false,state_uncertain:false,
            model_deletion_verified:false,filesystem_ownership_verified:false,metadata_delta_verified:false,
            native_effects_qualified:false,public_dispatch_supported:false,full_recovery_complete:false,rollback_confirmed:false};
        if(mode==='staged')result.sdk_returns=[];
    }
    function failed(e){
        stage='failed';result.ok=false;result.model_deletion_verified=false;
        result.error=errorData(e);result.state_uncertain=result.writes_may_have_applied;
        try{read(result.observations,'diagnostic_state');}catch(d){result.diagnostic_error=errorData(d);}
        try{record(result);}catch(p){result.publication_error=errorData(p);}
    }
    function transition(action){
        if(active)fail('Recovery transition cannot be reentered');active=true;
        try{
            action();
        }catch(e){failed(e);}finally{active=false;}
    }
    function begin(){prove(0,result,'before');record(result);stage='ready';}
    function dispatch(i,staged){
        var g=grants[i];
        result.phase='delete_intent_'+i;prove(i,result,'intent_'+i);object(g);record(result);
        // Publication/host guard/lookup may wait or mutate state: none are an
        // authority shortcut around the fresh complete late CAS.
        result.phase='before_sdk_'+i;object(g);prove(i,result,'before_sdk_'+i);
        var o=object(g);prove(i,result,'dispatch_'+i);
        result.phase='sdk_delete_'+i;result.attempted.push(g.id);
        result.writes_may_have_applied=true;result.state_uncertain=true;
        if(env.deleteExact(o)!==true)fail('SDK delete did not return explicit true');
        if(staged){
            // Stop BEFORE post-write Metadata callbacks. The trusted Python
            // owner can now read the actual whole prefix under retained pins
            // and publish/authenticate the original SDK return. No following
            // deletion is admitted until a separate verifyNext succeeds.
            result.sdk_returns.push({id:g.id,returned:true});
            result.phase='awaiting_verification_'+i;stage='awaiting_verification';record(result);
        }
    }
    function verify(i){
        result.phase='prove_deleted_'+i;prove(i+1,result,'after_sdk_'+i);
        result.verified_deletions.push(grants[i].id);record(result);
        prove(i+1,result,'handoff_'+i);result.state_uncertain=false;
        nextIndex=i+1;stage='ready';
    }
    function finish(){
        result.phase='prove_final';prove(grants.length,result,'final');
        result.model_deletion_verified=true;result.phase='complete';result.ok=true;
        record(result);prove(grants.length,result,'published_final');stage='complete';
    }
    function requireStage(wanted,index,needsIndex){
        if(active || executionMode!=='staged' || stage!==wanted ||
                (needsIndex && (typeof index!=='number' || index%1!==0 || index!==nextIndex || index>=grants.length)))
            fail('Recovery stage/index cannot be skipped, adopted or replayed');
    }
    function view(){return clone({stage:stage,next_index:nextIndex,vector_length:grants.length,
        transition_active:active,report:result});}
    return {
        execute:function(){
            claim('inline');transition(function(){
                begin();grants.forEach(function(g,i){dispatch(i,false);verify(i);});finish();
            });return result;
        },
        beginRecovery:function(){claim('staged');transition(begin);return view();},
        dispatchNext:function(index){requireStage('ready',index,true);
            transition(function(){dispatch(index,true);});return view();},
        verifyNext:function(index){requireStage('awaiting_verification',index,true);
            transition(function(){verify(index);});return view();},
        finishRecovery:function(){requireStage('ready');
            if(nextIndex!==grants.length)fail('Complete original inverse vector is not verified');
            transition(finish);return view();},
        // Static evidence only: not a fresh graph/Metadata/native observation
        // and never a substitute for the retained owner's causal receipt chain.
        inspectRecovery:function(){return view();}
    };
}
