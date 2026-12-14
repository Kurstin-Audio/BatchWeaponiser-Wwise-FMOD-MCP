/* Private one-shot birth recorder. Trusted repository host only, never JSON
 * callbacks or public creation authority. Complete native admission is separate.
 */
function createEventSupportBirthAttempt(supplied,env) {
    var methods=['requireAuthority','readCovered','createEvent','verifyIntent','lookupOriginal'];
    var originals=Object.create(null),contract=copy(supplied),phase='prepared',prepared=false,accepted=null;
    var attempted=false,failed=false,completed=false,before=null,returned=null,review=null;
    var captures=[],rawErrors=[],intent=null,returnedIdentity=null,corePins=[],diagnosticsSealed=false;
    function copy(value){
        var work=0;
        function check(v,stack,depth){
            if(++work>16000000||depth>64)throw Error('Complete birth evidence exceeds existing traversal limits');
            if(v===null||typeof v==='string'||typeof v==='boolean')return;
            if(typeof v==='number'){
                if(!isFinite(v)||(v===0&&1/v===-Infinity))throw Error('Nonfinite/negative-zero birth evidence');return;
            }
            if(typeof v!=='object'||stack.indexOf(v)>=0)throw Error('Birth evidence is not complete JSON');
            if(typeof Object.getOwnPropertySymbols==='function'&&Object.getOwnPropertySymbols(v).length)
                throw Error('Symbol birth evidence cannot be omitted');
            var keys=Object.getOwnPropertyNames(v);
            if(Array.isArray(v)){
                if(keys.length!==v.length+1)throw Error('Sparse/extra birth evidence array');
                keys=[];for(var index=0;index<v.length;index++)keys.push(String(index));
            }
            stack.push(v);
            keys.forEach(function(key){var descriptor=Object.getOwnPropertyDescriptor(v,key);
                if(!descriptor||!descriptor.enumerable||!Object.prototype.hasOwnProperty.call(descriptor,'value'))
                    throw Error('Hidden/accessor birth evidence cannot be omitted');
                check(descriptor.value,stack,depth+1);});stack.pop();
        }
        check(value,[],0);return JSON.parse(JSON.stringify(value));
    }
    function canonical(value){
        if(value===null||typeof value!=='object')return JSON.stringify(value);
        if(Array.isArray(value))return '['+value.map(canonical).join(',')+']';
        return '{'+Object.keys(value).sort().map(function(key){return JSON.stringify(key)+':'+canonical(value[key]);}).join(',')+'}';
    }
    function same(a,b){return canonical(a)===canonical(b);}
    methods.forEach(function(name){
        var descriptor=env&&Object.getOwnPropertyDescriptor(env,name);
        if(!descriptor||typeof descriptor.value!=='function')throw Error('Fixed original birth host required: '+name);
        originals[name]=descriptor.value;
    });
    if(!contract || typeof contract.initialization_sha256!=='string'||!/^[0-9a-f]{64}$/.test(contract.initialization_sha256)||
            typeof contract.operation_id!=='string'||!/^[A-Za-z0-9_.-]{1,128}$/.test(contract.operation_id))
        throw Error('Original bound creation intent digest required');
    function authority(){
        function unchanged(){
            if(!same(copy(supplied),contract))throw Error('Original birth contract changed');
            methods.forEach(function(name){var descriptor=Object.getOwnPropertyDescriptor(env,name);
                if(!descriptor||descriptor.value!==originals[name])throw Error('Original birth host callback replaced');});
        }
        unchanged();
        if(originals.requireAuthority(copy(contract))!==true)throw Error('Original consumed permission/creation guard unavailable');
        unchanged();
    }
    function identity(object){
        if(!object||typeof object.id!=='string'||!/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/.test(object.id)||
                typeof object.entity!=='string'||typeof object.isValid!=='boolean')throw Error('Literal raw birth identity unavailable');
        return {id:object.id,entity:object.entity,isValid:object.isValid};
    }
    function capture(){
        authority();var raw=originals.readCovered(copy(contract)),record={raw:raw,evidence:null};captures.push(record);
        if(!raw||!Array.isArray(raw.objects))throw Error('Original covered raw-object census unavailable');
        record.evidence=copy(raw.evidence);
        if(!record.evidence||record.evidence.complete!==true||!Array.isArray(record.evidence.passes)||record.evidence.passes.length!==2||
                !same(record.evidence.passes[0],record.evidence.passes[1]))throw Error('Original covered evidence is incomplete/unstable');
        var coverage=['Event','Timeline','MasterTrack','EventMixer','EventMixerMaster','MixerInput','GroupTrack','EventMixerGroup'];
        if([1,2].indexOf(record.evidence.schema)<0||!Array.isArray(record.evidence.coverage)||
                !same(record.evidence.coverage.slice().sort(),coverage.slice().sort())||record.evidence.problems.length!==0||
                ['writes_performed','causal_creation_verified','whole_project_census_verified','native_authoring_qualified'].some(function(key){return record.evidence[key]!==false;}))
            throw Error('Original covered evidence has unknown coverage or claims authority');
        if(!Array.isArray(record.evidence.identity_observations)||!record.evidence.identity_observations.length)
            throw Error('Complete covered runtime identity missing');
        record.evidence.identity_observations.forEach(function(value){
            if(!same(value,record.evidence.identity_observations[0]))throw Error('Original covered runtime identity drifted');});
        var rows=record.evidence.passes[0].objects,map=Object.create(null);
        if(!Array.isArray(rows)||rows.length!==raw.objects.length)throw Error('Original raw census/evidence membership differs');
        raw.objects.forEach(function(object){var value=identity(object);
            if(map[value.id]||originals.lookupOriginal(value.id)!==object)throw Error('Raw original census object replaced or duplicated');
            map[value.id]=object;});
        var observed=Object.create(null);
        rows.forEach(function(row){
            var expectedKeys=['entity','id','isValid','relationships'];if(record.evidence.schema===2)expectedKeys.push('properties');expectedKeys.sort();
            if(!row||!same(Object.keys(row).sort(),expectedKeys)||
                    coverage.indexOf(row.entity)<0||observed[row.id]||!map[row.id]||
                    !same(identity(map[row.id]),{id:row.id,entity:row.entity,isValid:row.isValid}))
                throw Error('Raw original object disagrees with covered snapshot');
            observed[row.id]=true;
        });
        if(Object.keys(observed).length!==Object.keys(map).length)throw Error('Original covered snapshot omits a raw object');
        authority();record.objects=map;return record;
    }
    function inspect(){return copy({phase:phase,prepared:prepared,accepted:accepted,attempted:attempted,failed:failed,completed:completed,
        captures:captures.map(function(row){return {evidence:row.evidence,snapshot_complete:row.evidence!==null};}),
        returned_identity:returnedIdentity,review:review,writes_may_have_applied:attempted,state_uncertain:attempted&&!completed,
        covered_original_return_pinned:completed,whole_project_census_verified:false,
        rollback_authorized:false,release_authorized:false,native_qualified:false,public_execution_qualified:false});}
    function sealDiagnostics(){
        // Only our JSON snapshots are recursively frozen, NEVER raw SDK census
        // objects or returns. A completed attempt cannot append new captures.
        // Thus a lifecycle check need not clone historical diagnostic trees to
        // discover a malformed external edit: no mutable edit route survives.
        function freezeJson(value){
            if(value!==null&&typeof value==='object'){
                Object.keys(value).forEach(function(key){freezeJson(value[key]);});
                Object.freeze(value);
            }
        }
        captures.forEach(function(row){
            // Revalidate exposed historical snapshots with the original strict
            // JSON bounds before traversing them for freezing. Freeze a fresh
            // JSON-owned tree, not a possibly substituted SDK/Proxy object.
            var descriptor=Object.getOwnPropertyDescriptor(row,'evidence');
            if(!descriptor||!Object.prototype.hasOwnProperty.call(descriptor,'value')||!descriptor.writable)
                throw Error('Original birth diagnostic snapshot replaced');
            var snapshot=copy(descriptor.value);
            Object.defineProperty(row,'evidence',{value:snapshot});
            freezeJson(snapshot);Object.freeze(row);
        });
        Object.freeze(captures);diagnosticsSealed=true;
    }
    function completion(){
        if(completed&&!diagnosticsSealed)throw Error('Original completed birth diagnostics are not sealed');
        return {completed:completed,failed:failed};
    }
    function guarded(fn){return function(){
        if(failed||completed)throw Error('Original Event birth attempt cannot replay or continue');
        try{return fn.apply(null,arguments);}catch(error){
            failed=true;rawErrors.push(error);
            try{
                if(error!==null&&(typeof error==='object'||typeof error==='function'))error.eventSupportBirth=inspect();
            }catch(secondary){rawErrors.push(secondary);}
            throw error; // Primitive/control/SDK errors never replaced by diagnostic attachment failure.
        }
    };}
    var api={inspect:inspect,completion:completion,rawErrors:rawErrors,rawCaptures:captures,originalReturn:function(){return returned;}};
    api.prepare=guarded(function(){
        if(prepared)throw Error('Original birth intent already prepared');
        phase='prepare';before=capture();intent={initialization_sha256:contract.initialization_sha256,
            operation_id:contract.operation_id,before:copy(before.evidence)};
        prepared=true;return {intent:copy(intent),writes_performed:false};
    });
    api.acceptIntent=guarded(function(receipt){
        if(!prepared||accepted!==null||attempted)throw Error('Original unaccepted birth intent required');
        phase='accept_intent';authority();
        if(originals.verifyIntent(receipt,copy(intent))!==true)throw Error('Original durable birth intent unavailable');
        accepted=copy(receipt);authority();return {accepted:true,writes_performed:false};
    });
    api.createOnce=guarded(function(){
        if(!prepared||accepted===null||attempted)throw Error('Original verified birth intent required; no fallback');
        phase='imminent';var current=capture();
        if(!same(current.evidence,before.evidence))throw Error('Original covered census changed before create');
        authority();if(originals.verifyIntent(copy(accepted),copy(intent))!==true)throw Error('Original intent changed at create boundary');
        authority();phase='create';attempted=true;
        returned=originals.createEvent(copy(contract)); // Retain the raw SDK return BEFORE subsequent identity/guard/read.
        phase='returned';returnedIdentity=identity(returned);
        if(returnedIdentity.entity!=='Event'||returnedIdentity.isValid!==true||before.objects[returnedIdentity.id])
            throw Error('Original create returned an invalid/pre-existing/non-Event object');
        authority();phase='after';var after=capture();
        if(after.objects[returnedIdentity.id]!==returned)throw Error('Original returned Event reference was replaced');
        if(!same(before.evidence.passes[0].documents,after.evidence.passes[0].documents)||
                before.evidence.schema!==after.evidence.schema||
                !same(before.evidence.identity_observations[0],after.evidence.identity_observations[0]))
            throw Error('Original runtime/schema changed across creation');
        var afterRows=Object.create(null);
        after.evidence.passes[0].objects.forEach(function(row){afterRows[row.id]=row;});
        before.evidence.passes[0].objects.forEach(function(row){
            if(!afterRows[row.id]||!same(row,afterRows[row.id]))throw Error('Existing covered support changed during create');});
        review={schema:1,covered_birth_delta_verified:false,created_records:[],
            covered_property_values_verified:before.evidence.schema===2&&after.evidence.schema===2,
            observations:{before:copy(before.evidence),after:copy(after.evidence),returned_id:returnedIdentity.id},
            causal_creation_verified:false,whole_project_census_verified:false,authorization_verified:false,
            rollback_authorized:false,native_authoring_qualified:false};
        var selected=[returned,returned.timeline,returned.masterTrack,returned.mixer,returned.masterTrack.mixerGroup,returned.mixerInput];
        var expected=['Event','Timeline','MasterTrack','EventMixer','EventMixerMaster','MixerInput'],seen=Object.create(null);
        selected.forEach(function(object,index){var value=identity(object);
            if(value.entity!==expected[index]||value.isValid!==true||seen[value.id]||before.objects[value.id]||
                    after.objects[value.id]!==object||originals.lookupOriginal(value.id)!==object)
                throw Error('Original implicit support reference/census/record differs');
            seen[value.id]=true;corePins.push(object);review.created_records.push({id:value.id,entity:value.entity});});
        var added=Object.keys(after.objects).filter(function(id){return !before.objects[id];}).sort();
        if(!same(added,Object.keys(seen).sort()))throw Error('Unaccounted additional covered support object');
        function topology(){
            var now=[returned,returned.timeline,returned.masterTrack,returned.mixer,returned.masterTrack.mixerGroup,returned.mixerInput];
            now.forEach(function(object,index){if(object!==corePins[index])throw Error('Original raw support role was replaced');});
            if(returned.timeline.event!==returned||returned.masterTrack.event!==returned||returned.mixer.event!==returned||
                    returned.mixerInput.event!==returned||returned.mixer.masterBus!==returned.masterTrack.mixerGroup||
                    returned.masterTrack.mixerGroup.groupTrack!==returned.masterTrack||returned.masterTrack.mixerGroup.mixer!==returned.mixer)
                throw Error('Raw core support reciprocity differs from original Event');
        }
        topology();review.covered_birth_delta_verified=true;
        phase='final';authority();
        corePins.forEach(function(object,index){var value=identity(object);
            if(!same(value,{id:review.created_records[index].id,entity:expected[index],isValid:true})||originals.lookupOriginal(value.id)!==object)
                throw Error('Original raw core pin changed at final handoff');});
        topology();
        sealDiagnostics();completed=true;phase='completed_held';return inspect();
    });
    return api;
}
