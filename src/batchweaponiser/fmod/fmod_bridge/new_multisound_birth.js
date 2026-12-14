/* Fixed private top-level container factory; no public/native admission. */
var originalNewMultiSoundBirths=[];
function requireOriginalNewMultiSoundBirth(api,studio,contract,claimant){
    var row=originalNewMultiSoundBirths.filter(function(value){return value.api===api;})[0];
    if(!row||row.studio!==studio||row.contract!==contract||!claimant||(row.claimant&&row.claimant!==claimant))
        throw Error('Original completed container and sole member claimant required');
    if(row.claimFailed)throw Error('Original container claim failed');
    if(row.claimBusy){row.claimFailed=true;throw Error('Original container claim cannot reenter');}
    function methods(){Object.keys(row.methods).forEach(function(key){if(api[key]!==row.methods[key])throw Error('Original container method replaced');});}
    methods();row.claimBusy=true;
    try{
        row.guard();methods();var state=row.completion(),sound=row.returned();
        if(row.claimFailed||state.completed!==true||state.failed!==false||row.lookup.call(row.project,sound.id)!==sound||
                sound.audioTrack!==row.track||sound.parameter!==row.timeline||row.track.event!==row.root||row.root.timeline!==row.timeline)
            throw Error('Original completed held container topology required');
        var result={event:row.root,track:row.track,timeline:row.timeline,container:sound,capture:row.capture()};
        methods();if(row.claimFailed)throw Error('Original container claim changed during publication');
        row.claimant=claimant;return result;
    }finally{row.claimBusy=false;}
}
function createNewMultiSoundBirth(studio,contract,trackBirth,requireAuthority,verifyIntent){
    if(typeof requireAuthority!=='function'||typeof verifyIntent!=='function'||typeof requireOriginalNewTrackBirth!=='function')
        throw Error('Original Track and fixed container guards required');
    var claimant={},original=requireOriginalNewTrackBirth(trackBirth,studio,contract,claimant),root=original.event,
        track=original.track,timeline=original.timeline,project=studio.project,lookup=project.lookup,add=track.addSound,
        text=JSON.stringify(contract),before=null,intent=null,receipt=null,returned=null,attempted=false,
        completed=false,failed=false,records=null,captures=[],rawErrors=[];
    if(typeof add!=='function'||!original.capture)throw Error('Original fixed Track.addSound/capture unavailable');
    var operations=contract.creation_plan.operations.filter(function(op){return 'op:'+op.id===contract.container_ref;});
    if(operations.length!==1)throw Error('Exact container operation required');
    var op=operations[0],data=op.data,start=data.start_seconds,length=data.length_seconds;
    if(op.type!=='add_timeline_multi_instrument'||op.enabled!==true||data.event!==contract.event_ref||
            data.track!==contract.target_roles.track||typeof start!=='number'||!isFinite(start)||start<0||
            typeof length!=='number'||!isFinite(length)||length<=0||
            !contract.creation_scope.create_under.some(function(row){return row.ref===data.track&&row.types.indexOf('MultiSound')>=0;}))
        throw Error('Exact independently granted container placement required');
    function authority(){
        function pins(){var live=requireOriginalNewTrackBirth(trackBirth,studio,contract,claimant);
            if(studio.project!==project||project.lookup!==lookup||track.addSound!==add||JSON.stringify(contract)!==text||
                    live.event!==root||live.track!==track||live.timeline!==timeline||live.capture!==original.capture)
                throw Error('Original container host/Track changed');}
        pins();if(requireAuthority(contract)!==true)throw Error('Original container authority unavailable');pins();return true;
    }
    var reader=createEventSupportReader(studio,authority,'container');
    function copy(v){return JSON.parse(JSON.stringify(v));}
    function capture(){var v=reader.readCovered();captures.push(v);return v;}
    function literal(object,entity){
        if(!object||object.entity!==entity||object.isValid!==true||typeof object.id!=='string'||
                !/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/.test(object.id)||lookup.call(project,object.id)!==object)
            throw Error('Original container identity invalid/replaced');
        return {id:object.id,entity:entity,isValid:true};
    }
    function originalPrefix(value){
        var previous=original.capture.evidence.passes[0],observed=value.evidence.passes[0];
        var filtered=observed.objects.filter(function(row){return original.capture.evidence.coverage.indexOf(row.entity)>=0;});
        if(JSON.stringify(filtered)!==JSON.stringify(previous.objects))throw Error('Completed original Track prefix changed');
        Object.keys(previous.documents).forEach(function(key){if(previous.documents[key]!==observed.documents[key])throw Error('Original Track schema changed');});
        original.capture.objects.forEach(function(object){if(lookup.call(project,object.id)!==object)throw Error('Original Track raw object replaced');});
    }
    function inspect(){return {prepared:before!==null,attempted:attempted,completed:completed,failed:failed,created_records:records,
        observations:captures.map(function(v){return v.evidence;}),writes_may_have_applied:attempted,state_uncertain:attempted&&!completed,
        native_qualified:false,release_authorized:false};}
    function run(fn){return function(){if(failed||completed)throw Error('Container stage cannot replay/continue');
        try{return fn.apply(null,arguments);}catch(error){failed=true;rawErrors.push(error);throw error;}};}
    var api={inspect:inspect,rawErrors:rawErrors,rawCaptures:captures,reader:reader,originalReturn:function(){return returned;}};
    api.prepare=run(function(){if(before)throw Error('Container intent already prepared');before=capture();originalPrefix(before);
        literal(root,'Event');literal(track,'GroupTrack');literal(timeline,'Timeline');
        intent={initialization_sha256:contract.initialization_sha256,operation_id:op.id,event_id:root.id,track_id:track.id,
            timeline_id:timeline.id,start_seconds:start,length_seconds:length,before:copy(before.evidence)};
        return {intent:copy(intent),writes_performed:false};});
    api.acceptIntent=run(function(value){if(!before||receipt||attempted)throw Error('Original unaccepted container intent required');
        authority();if(verifyIntent(contract,value,copy(intent))!==true)throw Error('Original durable container intent unavailable');
        authority();receipt=copy(value);return {accepted:true,writes_performed:false};});
    api.createOnce=run(function(){if(!before||!receipt||attempted)throw Error('Original verified container intent required');
        var current=capture();if(JSON.stringify(current.evidence)!==JSON.stringify(before.evidence))throw Error('Container pre-create prefix changed');
        authority();if(verifyIntent(contract,copy(receipt),copy(intent))!==true)throw Error('Container intent changed at create boundary');authority();
        attempted=true;returned=add.call(track,timeline,'MultiSound',start,length);var child=literal(returned,'MultiSound');
        if(returned.audioTrack!==track||returned.parameter!==timeline||returned.owner!==null||returned.scattererOwner!==null||
                returned.playPercentage!==null||returned.start!==start||returned.length!==length||
                !returned.sounds||returned.sounds.length!==0||!returned.playPercentages||returned.playPercentages.length!==0)
            throw Error('New container placement/membership differs');
        ['playlistMode','playbackMode'].forEach(function(key){if(typeof returned[key]!=='number'||!isFinite(returned[key]))
            throw Error('Original new container native mode value unavailable: '+key);});
        var after=capture(),old=Object.create(null),now=Object.create(null);
        before.evidence.passes[0].objects.forEach(function(row){old[row.id]=row;});
        after.evidence.passes[0].objects.forEach(function(row){now[row.id]=row;});
        if(JSON.stringify(Object.keys(now).filter(function(id){return !old[id];}))!==JSON.stringify([returned.id]))
            throw Error('Container created extra/reused covered objects');
        var newRow=now[returned.id];
        ['start','length','playlistMode','playbackMode'].forEach(function(key){var value=newRow.properties[key];
            if(!value||value.value!==returned[key]||value.direct!==returned[key])throw Error('Required declared container property unavailable: '+key);});
        function one(key,object,entity){var value=object===null?null:literal(object,entity),relation=newRow.relationships[key];
            if(!relation||relation.cardinality!=='ToOne'||JSON.stringify(relation.destinations)!==JSON.stringify(value===null?[]:[value])||
                    JSON.stringify(relation.direct)!==JSON.stringify(value))throw Error('Required declared container relationship differs: '+key);}
        one('audioTrack',track,'GroupTrack');one('parameter',timeline,'Timeline');
        ['owner','scattererOwner','playPercentage'].forEach(function(key){one(key,null,null);});
        ['sounds','playPercentages'].forEach(function(key){var relation=newRow.relationships[key];
            if(!relation||relation.cardinality!=='ToMany'||relation.destinations.length||relation.direct.length)
                throw Error('Required declared empty container membership unavailable: '+key);});
        Object.keys(old).forEach(function(id){var expected=copy(old[id]);
            if(id===track.id||id===timeline.id){var relation=expected.relationships.modules;
                if(!relation||relation.cardinality!=='ToMany')throw Error('Original typed modules unavailable');
                relation.destinations.push(child);relation.direct.push(copy(child));
                if(!relation.ordered){var order=function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;};relation.destinations.sort(order);relation.direct.sort(order);}}
            if(JSON.stringify(now[id])!==JSON.stringify(expected))throw Error('Unreviewed existing container collateral');});
        authority();var final=capture();if(JSON.stringify(final.evidence)!==JSON.stringify(after.evidence))throw Error('Container changed after final guard');
        literal(returned,'MultiSound');records=[{id:returned.id,entity:'MultiSound'}];completed=true;return inspect();});
    originalNewMultiSoundBirths.push({api:api,studio:studio,contract:contract,guard:authority,inspect:inspect,root:root,
        completion:function(){return {completed:completed,failed:failed};},
        track:track,timeline:timeline,project:project,lookup:lookup,returned:function(){return returned;},
        capture:function(){return captures.length?captures[captures.length-1]:null;},claimant:null,
        methods:{prepare:api.prepare,acceptIntent:api.acceptIntent,createOnce:api.createOnce,inspect:api.inspect,originalReturn:api.originalReturn}});
    return api;
}
