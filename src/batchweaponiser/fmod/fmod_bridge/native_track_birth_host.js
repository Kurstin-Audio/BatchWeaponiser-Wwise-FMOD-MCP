/* Private fixed addGroupTrack stage. Parent is lent only by its same-RPC opaque
 * claim; this DATA host alone is NOT ownership, Metadata or public admission. */
function createNativeTrackCreationHost(studio, supplied, parent, parentReceipt, requireAuthority, verifyIntent) {
    var project=studio.project,lookup=project.lookup,readerFactory=createEventSupportObservationReader;
    function copy(value){return JSON.parse(JSON.stringify(value));}
    function canonical(value){
        if(value===null||typeof value!=='object')return JSON.stringify(value);
        if(Array.isArray(value))return '['+value.map(canonical).join(',')+']';
        return '{'+Object.keys(value).sort().map(function(k){return JSON.stringify(k)+':'+canonical(value[k]);}).join(',')+'}';
    }
    function same(a,b){return canonical(a)===canonical(b);}
    var contract=copy(supplied),original=canonical(contract),spec=contract.native_track,source=contract.native_birth;
    var roles={track:'GroupTrack',mixer:'EventMixerGroup',effect_chain:'MixerBusEffectChain',panner:'MixerBusPanner'};
    var expected={schema:1,kind:'native_track_creation_requirements_v1',event_ref:contract.event_ref,
        track_ref:contract.target_roles.track,candidate_roles:roles,output_role:'master_bus',
        parent_updates:[{role:'event',field:'groupTracks',child_role:'track'},
            {role:'master_bus',field:'input',child_role:'mixer'}],deletions:[]};
    if(!source||['native_creation','native_playlist'].indexOf(source.profile)<0||!same(spec,expected)||
            typeof requireAuthority!=='function'||typeof verifyIntent!=='function'||
            !contract.creation_scope.create_under.some(function(r){return r.ref===contract.event_ref&&r.types.indexOf('GroupTrack')>=0;}))
        throw Error('Exact bound native Track contract and independent creation scope required');
    var ops=contract.creation_plan.operations.filter(function(op){return 'op:'+op.id===spec.track_ref;});
    if(ops.length!==1||ops[0].enabled!==true||ops[0].type!=='create_timeline_track'||
            ops[0].data.event!==contract.event_ref||typeof ops[0].data.name!=='string'||!ops[0].data.name)
        throw Error('One exact native Track operation required');
    var op=ops[0],add=parent&&parent.addGroupTrack,parentId=parent&&parent.id;
    if(!parent||parent.entity!=='Event'||parent.isValid!==true||typeof add!=='function')
        throw Error('Original live parent Event/addGroupTrack required');
    var phase='new',failed=false,busy=false,attempted=false,returned=null,returnedIdentity=null;
    var before=null,after=null,intent=null,accepted=null,masterId=null,captures=[],rawErrors=[],api,methods;
    function pins(){
        if(failed||studio.project!==project||project.lookup!==lookup||readerFactory!==createEventSupportObservationReader||
                canonical(supplied)!==original||canonical(contract)!==original||parent.addGroupTrack!==add||
                parent.id!==parentId||parent.entity!=='Event'||parent.isValid!==true)
            throw Error('Original native Track parent/source binding changed');
        if(methods)Object.keys(methods).forEach(function(k){if(api[k]!==methods[k])throw Error('Native Track host method replaced');});
        var id=source.runtime_identity,v=studio.version;
        if(project.filePath!==id.project||!project.workspace||project.workspace.id!==id.workspace||
                !studio.application||studio.application.filePath!==id.application||!v||
                !same([v.productVersion,v.majorVersion,v.minorVersion,v.buildNumber],id.version))
            throw Error('Native Track runtime identity changed');
    }
    function guard(){pins();if(requireAuthority(contract)!==true)throw Error('Native Track authority refused');pins();return true;}
    function identity(object){
        function read(){var row={id:object&&object.id,entity:object&&object.entity,isValid:object&&object.isValid};
            if(typeof row.id!=='string'||!/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/.test(row.id)||
                    typeof row.entity!=='string'||typeof row.isValid!=='boolean')throw Error('Native Track return identity missing');return row;}
        pins();var a=read(),b=read();pins();if(!same(a,b))throw Error('Native Track identity drift');return a;
    }
    var reader=readerFactory(studio,guard,source.profile),read=reader.readObservation;
    function capture(){guard();if(reader.readObservation!==read)throw Error('Track reader replaced');
        var frame=read().evidence;pins();captures.push(copy(frame));return frame;}
    function stable(frame){return {passes:frame.passes,terminal:frame.terminal_objects,coverage:frame.coverage,
        identities:frame.identity_observations,encoding:frame.identity_observation_encoding,
        defaults:frame.default_metadata_complete,unavailable:frame.unavailable_default_observations};}
    function verify(receipt){guard();var r=copy(receipt),i=copy(intent),a=canonical(r),b=canonical(i);
        if(verifyIntent(contract,r,i)!==true||canonical(r)!==a||canonical(i)!==b)throw Error('Original Track intent receipt unavailable/changed');guard();}
    function maps(frame){var out=Object.create(null);frame.passes[0].objects.forEach(function(row){out[row.id]=row;});return out;}
    function one(map,row,key,type){var r=row&&row.relationships[key],t=r&&r.destinations[0],found=t&&map[t.id];
        if(!r||r.cardinality!=='ToOne'||r.destinations.length!==1||!found||found.entity!==type||found.isValid!==true||
                !same(t,{id:found.id,entity:type,isValid:true}))throw Error('Track support differs: '+key);return found;}
    function review(){
        var old=maps(before),now=maps(after),track=now[returnedIdentity.id];
        if(!same(before.passes[0].documents,after.passes[0].documents)||old[returnedIdentity.id]||
                !track||!same(returnedIdentity,{id:track.id,entity:'GroupTrack',isValid:true})||track.entity!=='GroupTrack'||!track.isValid)
            throw Error('New native Track return/model census differs');
        var mixer=one(now,track,'mixerGroup','EventMixerGroup'),chain=one(now,mixer,'effectChain','MixerBusEffectChain'),
            panner=one(now,mixer,'panner','MixerBusPanner'),selected=[track,mixer,chain,panner],ids=selected.map(function(r){return r.id;});
        if(ids.filter(function(id,i){return ids.indexOf(id)===i;}).length!==4||
                !same(Object.keys(now).filter(function(id){return !old[id];}).sort(),ids.slice().sort())||
                one(now,track,'event','Event').id!==parentId||one(now,mixer,'groupTrack','GroupTrack').id!==track.id||
                one(now,mixer,'output','EventMixerMaster').id!==masterId||
                one(now,chain,'bus','EventMixerGroup').id!==mixer.id||one(now,panner,'bus','EventMixerGroup').id!==mixer.id||
                !mixer.properties.name||mixer.properties.name.value!==op.data.name)
            throw Error('Exact native Track closure/parent/output/name differs');
        Object.keys(old).forEach(function(id){
            if(!now[id])throw Error('Native Track removed prior object');
            if(same(old[id],now[id])){if(id===parentId)throw Error('Event.groupTracks append missing');return;}
            var field=id===parentId?'groupTracks':id===masterId?'input':null,child=id===parentId?track:mixer;
            var relation=field&&old[id].relationships[field];
            if(!relation||relation.cardinality!=='ToMany'||relation.destinations.some(function(r){return r.id===child.id;}))
                throw Error('Unreviewed old native object change');
            var expected=copy(old[id]),link={id:child.id,entity:child.entity,isValid:true};
            ['destinations','direct'].forEach(function(k){expected.relationships[field][k].push(copy(link));
                if(!relation.ordered)expected.relationships[field][k].sort(function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;});});
            if(!same(expected,now[id]))throw Error('Native Track append changed other fields/order');
        });
        selected.forEach(function(row){Object.keys(row.relationships).forEach(function(field){
            row.relationships[field].destinations.forEach(function(t){if(ids.indexOf(t.id)>=0)return;
                if(row.id===track.id&&field==='event'&&t.id===parentId)return;
                if(row.id===mixer.id&&field==='output'&&t.id===masterId)return;
                throw Error('Unreviewed native Track external link');});});});
    }
    function inspect(){return copy({schema:1,kind:'native-track-creation-observation-v1',phase:phase,failed:failed,
        attempted:attempted,returned_identity:returnedIdentity,before:before,after:after,intent:intent,accepted:accepted,
        partial_captures:captures,writes_may_have_applied:attempted,state_uncertain:attempted&&(failed||phase!=='observed'),
        causal_creation_verified:false,authorization_verified:false,metadata_verified:false,rollback_authorized:false,
        native_qualified:false,public_execution_qualified:false,release_authorized:false,write_hash:null});}
    function guarded(body){return function(){
        if(busy||failed||phase==='observed'){failed=true;throw Error('Native Track reentry/replay refused');}
        busy=true;try{return body.apply(null,arguments);}catch(error){failed=true;rawErrors.push(error);
            try{if(error&&(typeof error==='object'||typeof error==='function'))error.nativeTrackObservation=inspect();}catch(secondary){rawErrors.push(secondary);}throw error;
        }finally{busy=false;}};}
    api={inspect:inspect,originalReturn:function(){return returned;},rawErrors:rawErrors,
        inspectCurrent:function(){if(phase!=='observed'||failed)throw Error('Observed native Track required');return copy(capture());}};
    api.prepare=guarded(function(){
        if(phase!=='new')throw Error('Native Track already prepared');guard();before=capture();
        var old=maps(before),root=old[parentId];
        masterId=one(old,one(old,root,'masterTrack','MasterTrack'),'mixerGroup','EventMixerMaster').id;
        ['groupTracks'].forEach(function(field){if(!root.relationships[field]||root.relationships[field].cardinality!=='ToMany')throw Error('Exact Track parent slot missing');});
        var input=old[masterId].relationships.input;
        if(!input||input.cardinality!=='ToMany')throw Error('Exact Track output append slot missing');
        root.relationships.groupTracks.destinations.forEach(function(t){var m=one(old,old[t.id],'mixerGroup','EventMixerGroup');
            if(m.properties.name&&m.properties.name.value===op.data.name)throw Error('Track name collision');});
        intent={initialization_sha256:contract.initialization_sha256,operation_id:op.id,event_id:parentId,
            name:op.data.name,parent_observed_receipt:copy(parentReceipt),before:copy(before)};
        phase='prepared';return {intent:copy(intent),writes_performed:false};
    });
    api.acceptIntent=guarded(function(receipt){if(phase!=='prepared')throw Error('Prepared Track required');verify(receipt);accepted=copy(receipt);phase='accepted';return {accepted:true,writes_performed:false};});
    api.createOnce=guarded(function(){
        if(phase!=='accepted')throw Error('Accepted Track intent required');verify(accepted);
        var imminent=capture();if(!same(stable(before),stable(imminent)))throw Error('Native Track imminent graph CAS failed');
        verify(accepted);guard();attempted=true;phase='creating';
        // Retain the actual raw result before any observation can fail. No
        // follow-up setters or inferred cleanup on an unknown returned object.
        returned=add.call(parent,op.data.name);returnedIdentity=identity(returned);guard();
        after=capture();review();phase='observed';return inspect();
    });
    methods={};Object.keys(api).forEach(function(k){methods[k]=api[k];});guard();return api;
}
