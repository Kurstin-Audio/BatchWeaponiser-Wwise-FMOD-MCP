/* Fixed private same-session Track.addSound(Timeline, MultiSound). No arbitrary
 * SDK dispatch, public admission, reverse write or automatic cleanup. */
function createNativeContainerCreationHost(studio,supplied,root,track,timeline,parentReceipt,requireAuthority,verifyIntent){
    function copy(v){return JSON.parse(JSON.stringify(v));}
    function canonical(v){if(v===null||typeof v!=='object')return JSON.stringify(v);
        if(Array.isArray(v))return '['+v.map(canonical).join(',')+']';
        return '{'+Object.keys(v).sort().map(function(k){return JSON.stringify(k)+':'+canonical(v[k]);}).join(',')+'}';}
    function same(a,b){return canonical(a)===canonical(b);}
    var contract=copy(supplied),text=canonical(contract),spec=contract.native_container;
    var expected={schema:1,kind:'native_container_creation_requirements_v1',event_ref:contract.event_ref,
        track_ref:contract.target_roles.track,container_ref:contract.container_ref,candidate_roles:{container:'MultiSound'},
        parent_updates:[{role:'track',field:'modules',child_role:'container'},{role:'timeline',field:'modules',child_role:'container'}],deletions:[]};
    if(!same(spec,expected)||!contract.native_track||contract.native_birth.profile!=='native_playlist'||
            typeof requireAuthority!=='function'||typeof verifyIntent!=='function'||
            !contract.creation_scope.create_under.some(function(r){return r.ref===spec.track_ref&&r.types.indexOf('MultiSound')>=0;}))
        throw Error('Exact native container contract/independent creation scope required');
    var ops=contract.creation_plan.operations.filter(function(op){return 'op:'+op.id===spec.container_ref;});
    if(ops.length!==1||ops[0].enabled!==true||ops[0].type!=='add_timeline_multi_instrument'||
            ops[0].data.event!==spec.event_ref||ops[0].data.track!==spec.track_ref)throw Error('Exact native container operation required');
    var op=ops[0],start=op.data.start_seconds,length=op.data.length_seconds;
    if(typeof start!=='number'||!isFinite(start)||start<0||typeof length!=='number'||!isFinite(length)||length<=0)
        throw Error('Exact finite native container placement required');
    var project=studio.project,lookup=project.lookup,readerFactory=createEventSupportObservationReader,add=track&&track.addSound;
    var rootId=root&&root.id,trackId=track&&track.id,timelineId=timeline&&timeline.id;
    if(!root||!track||!timeline||typeof add!=='function')throw Error('Original same-session container parents required');
    var phase='new',failed=false,busy=false,attempted=false,returned=null,returnedIdentity=null,before=null,after=null,
        intent=null,accepted=null,captures=[],rawErrors=[],api,methods;
    function triple(o){if(!o||typeof o.id!=='string'||!/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/.test(o.id)||
        typeof o.entity!=='string'||typeof o.isValid!=='boolean')throw Error('Live native container identity unavailable');
        return {id:o.id,entity:o.entity,isValid:o.isValid};}
    function pins(){
        if(failed||studio.project!==project||project.lookup!==lookup||readerFactory!==createEventSupportObservationReader||
                canonical(supplied)!==text||canonical(contract)!==text||track.addSound!==add||
                !same(triple(root),{id:rootId,entity:'Event',isValid:true})||!same(triple(track),{id:trackId,entity:'GroupTrack',isValid:true})||
                !same(triple(timeline),{id:timelineId,entity:'Timeline',isValid:true})||
                !same(triple(root.timeline),triple(timeline))||!same(triple(track.event),triple(root)))
            throw Error('Original native container source/parent binding changed');
        if(methods)Object.keys(methods).forEach(function(k){if(api[k]!==methods[k])throw Error('Native container host method replaced');});
        var id=contract.native_birth.runtime_identity,v=studio.version;
        if(project.filePath!==id.project||!project.workspace||project.workspace.id!==id.workspace||!studio.application||
                studio.application.filePath!==id.application||!v||
                !same([v.productVersion,v.majorVersion,v.minorVersion,v.buildNumber],id.version))
            throw Error('Native container runtime identity changed');
    }
    function guard(){pins();if(requireAuthority(contract)!==true)throw Error('Native container authority refused');pins();return true;}
    var reader=readerFactory(studio,guard,'native_playlist'),read=reader.readObservation;
    function capture(){guard();if(reader.readObservation!==read)throw Error('Native container reader replaced');
        var frame=read().evidence;pins();captures.push(copy(frame));return frame;}
    function stable(v){return {passes:v.passes,terminal:v.terminal_objects,coverage:v.coverage,identity:v.identity_observations,
        encoding:v.identity_observation_encoding,defaults:v.default_metadata_complete,unavailable:v.unavailable_default_observations};}
    function verify(receipt){guard();var r=copy(receipt),i=copy(intent),a=canonical(r),b=canonical(i);
        if(verifyIntent(contract,r,i)!==true||canonical(r)!==a||canonical(i)!==b)throw Error('Original native container intent changed/unavailable');guard();}
    function map(frame){var result=Object.create(null);frame.passes[0].objects.forEach(function(r){result[r.id]=r;});return result;}
    function one(row,key,target){if(!row||!same(row.relationships[key],{cardinality:'ToOne',destinations:target?[target]:[],direct:target}))
        throw Error('Exact native container relationship differs: '+key);}
    function review(){
        var old=map(before),now=map(after),id=returnedIdentity.id,sound=now[id];
        if(old[id]||!same(returnedIdentity,{id:id,entity:'MultiSound',isValid:true})||!sound||sound.entity!=='MultiSound'||!sound.isValid||
                !same(Object.keys(now).filter(function(k){return !old[k];}),[id])||!same(before.passes[0].documents,after.passes[0].documents))
            throw Error('Exact single native MultiSound birth required');
        one(sound,'audioTrack',triple(track));one(sound,'parameter',triple(timeline));
        ['owner','scattererOwner','playPercentage'].forEach(function(k){one(sound,k,null);});
        ['sounds','playPercentages'].forEach(function(k){var r=sound.relationships[k];
            if(!r||r.cardinality!=='ToMany'||r.destinations.length||r.direct.length)throw Error('Native container must start empty');});
        ['start','length','playlistMode','playbackMode'].forEach(function(k){var p=sound.properties[k];
            if(!p||typeof p.value!=='number'||!isFinite(p.value)||k==='start'&&p.value!==start||k==='length'&&p.value!==length)
                throw Error('Native container scalar differs: '+k);});
        Object.keys(old).forEach(function(k){var expected=copy(old[k]);
            if(k===trackId||k===timelineId){var rel=expected.relationships.modules;
                if(!rel||rel.cardinality!=='ToMany'||rel.destinations.some(function(t){return t.id===id;}))throw Error('Original native module slot required');
                ['destinations','direct'].forEach(function(key){rel[key].push(copy(returnedIdentity));
                    if(!rel.ordered)rel[key].sort(function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;});});}
            if(!now[k]||!same(now[k],expected))throw Error('Unreviewed existing native container collateral');});
        Object.keys(sound.relationships).forEach(function(k){sound.relationships[k].destinations.forEach(function(t){
            if(k==='audioTrack'&&t.id===trackId||k==='parameter'&&t.id===timelineId)return;
            throw Error('Unreviewed new native container external link');});});
    }
    function inspect(){return copy({schema:1,kind:'native-container-creation-observation-v1',phase:phase,failed:failed,attempted:attempted,
        returned_identity:returnedIdentity,before:before,after:after,intent:intent,accepted:accepted,partial_captures:captures,
        writes_may_have_applied:attempted,state_uncertain:attempted&&(failed||phase!=='observed'),write_hash:null,
        causal_creation_verified:false,authorization_verified:false,metadata_verified:false,rollback_authorized:false,
        native_qualified:false,public_execution_qualified:false,release_authorized:false});}
    function guarded(body){return function(){if(failed||busy||phase==='observed'){failed=true;throw Error('Native container reentry/replay refused');}
        busy=true;try{return body.apply(null,arguments);}catch(error){failed=true;rawErrors.push(error);
            try{if(error&&(typeof error==='object'||typeof error==='function'))error.nativeContainerObservation=inspect();}catch(second){rawErrors.push(second);}throw error;
        }finally{busy=false;}};}
    api={inspect:inspect,originalReturn:function(){return returned;},rawErrors:rawErrors,
        inspectCurrent:function(){if(failed||phase!=='observed')throw Error('Original observed native container required');return copy(capture());}};
    api.prepare=guarded(function(){if(phase!=='new')throw Error('Native container already prepared');before=capture();
        var rows=map(before);one(rows[rootId],'timeline',triple(timeline));one(rows[trackId],'event',triple(root));
        [trackId,timelineId].forEach(function(id){var r=rows[id].relationships.modules;
            if(!r||r.cardinality!=='ToMany')throw Error('Exact original container module slot required');});
        intent={initialization_sha256:contract.initialization_sha256,operation_id:op.id,event_id:rootId,track_id:trackId,
            timeline_id:timelineId,start_seconds:start,length_seconds:length,parent_observed_receipt:copy(parentReceipt),before:copy(before)};
        phase='prepared';return {intent:copy(intent),writes_performed:false};});
    api.acceptIntent=guarded(function(receipt){if(phase!=='prepared')throw Error('Prepared native container required');verify(receipt);accepted=copy(receipt);phase='accepted';return {accepted:true,writes_performed:false};});
    api.createOnce=guarded(function(){if(phase!=='accepted')throw Error('Accepted native container intent required');verify(accepted);
        var imminent=capture();if(!same(stable(before),stable(imminent)))throw Error('Native container imminent CAS failed');
        verify(accepted);guard();attempted=true;phase='creating';returned=add.call(track,timeline,'MultiSound',start,length);
        var a=triple(returned),b=triple(returned);pins();if(!same(a,b))throw Error('Native container returned identity drift');returnedIdentity=a;
        after=capture();review();phase='observed';return inspect();});
    methods={};Object.keys(api).forEach(function(k){methods[k]=api[k];});guard();return api;
}
