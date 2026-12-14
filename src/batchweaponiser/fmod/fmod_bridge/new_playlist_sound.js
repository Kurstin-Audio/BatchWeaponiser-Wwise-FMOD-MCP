/* Fixed private original SingleSound stages. No arbitrary actions or public API. */
var originalNewPlaylistSounds=[];
function requireOriginalNewPlaylistSound(api,studio,contract,claimant){
    var row=originalNewPlaylistSounds.filter(function(v){return v.api===api;})[0];
    if(!row||row.studio!==studio||row.contract!==contract||!claimant||(row.claimant&&row.claimant!==claimant))
        throw Error('Original completed member and sole continuation claimant required');
    if(row.claimFailed)throw Error('Original member claim failed');
    if(row.claimBusy){row.claimFailed=true;throw Error('Original member claim cannot reenter');}
    function methods(){Object.keys(row.methods).forEach(function(key){if(api[key]!==row.methods[key])throw Error('Original member method replaced');});}
    methods();row.claimBusy=true;
    try{
        row.guard();methods();var state=row.completion();
        if(row.claimFailed||state.completed!==true||state.failed!==false||row.lookup.call(row.project,row.returned().id)!==row.returned())throw Error('Original completed member return required');
        var result={event:row.original.event,track:row.original.track,timeline:row.original.timeline,
            container:row.original.container,capture:row.capture(),previous_operation_id:row.operation_id,members:row.members()};
        methods();if(row.claimFailed)throw Error('Original member claim changed during publication');
        row.claimant=claimant;return result;
    }finally{row.claimBusy=false;}
}
function createNewPlaylistSound(studio,contract,containerBirth,operationId,requireAuthority,verifyJournal){
    if(typeof requireAuthority!=='function'||typeof verifyJournal!=='function'||typeof requireOriginalNewMultiSoundBirth!=='function')
        throw Error('Original container and fixed member authority/journal guards required');
    var claimant={},prior=originalNewPlaylistSounds.some(function(row){return row.api===containerBirth;}),
        requirePrefix=prior?requireOriginalNewPlaylistSound:requireOriginalNewMultiSoundBirth,
        original=requirePrefix(containerBirth,studio,contract,claimant),multi=original.container,
        project=studio.project,lookup=project.lookup,create=project.create,text=JSON.stringify(contract),returned=null,
        failed=false,completed=false,attempted=false,sequence=0,pending=null,receipt=null,baseline=null,records=[],rawErrors=[],priorMembers=null;
    var matches=contract.creation_plan.operations.filter(function(op){return op.id===operationId;});
    if(matches.length!==1)throw Error('Exact member operation required');
    var op=matches[0],data=op.data,scope=contract.creation_scope,audio=lookup.call(project,data.audio_file);
    var enabled=contract.creation_plan.operations.filter(function(row){return row.enabled===true;}),position=enabled.indexOf(op);
    if(position<1||('op:'+enabled[position-1].id)!==(prior?'op:'+original.previous_operation_id:contract.container_ref))
        throw Error('Member must immediately follow original container/member operation');
    if(op.type!=='add_playlist_single_sound'||op.enabled!==true||data.container!==contract.container_ref||
            !scope||scope.deletions.length||!scope.create_under.some(function(row){return row.ref===data.container&&row.types.indexOf('SingleSound')>=0;})||
            scope.audio_refs.indexOf(data.audio_file)<0||!audio||audio.entity!=='AudioFile'||audio.isValid!==true||
            typeof data.name!=='string'||!data.name.trim()||data.name!==data.name.trim()||data.name.length>255||/[\\/\x00-\x1f]/.test(data.name)||typeof create!=='function')
        throw Error('Exact independently granted original member/audio/name required');
    function copy(v){return JSON.parse(JSON.stringify(v));}
    function literal(object,entity){
        if(!object||object.entity!==entity||object.isValid!==true||typeof object.id!=='string'||
                !/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/.test(object.id)||lookup.call(project,object.id)!==object)
            throw Error('Original member identity invalid/replaced');
        return {id:object.id,entity:entity,isValid:true};
    }
    function authority(){
        function pins(){var live=requirePrefix(containerBirth,studio,contract,claimant);
            if(studio.project!==project||project.lookup!==lookup||project.create!==create||JSON.stringify(contract)!==text||
                    live.container!==multi||live.capture!==original.capture)throw Error('Original member host/container changed');
            literal(audio,'AudioFile');if(lookup.call(project,data.audio_file)!==audio)throw Error('Original member audio reference changed');
            if(returned)literal(returned,'SingleSound');}
        pins();if(requireAuthority(contract)!==true)throw Error('Original member authority unavailable');pins();return true;
    }
    var reader=createEventSupportReader(studio,authority,'playlist');
    function capture(){return reader.readCovered();}
    function equal(a,b){return JSON.stringify(a)===JSON.stringify(b);}
    function one(row,key,value){var wanted=value===null?null:literal(value,value.entity),rel=row.relationships[key];
        if(!rel||rel.cardinality!=='ToOne'||!equal(rel.destinations,wanted===null?[]:[wanted])||!equal(rel.direct,wanted))
            throw Error('Exact declared member relationship required: '+key);}
    function inspect(){return {sequence:sequence,completed:completed,failed:failed,attempted:attempted,records:copy(records),
        writes_may_have_applied:attempted,state_uncertain:attempted&&!completed,native_qualified:false,release_authorized:false};}
    function run(fn){return function(){if(failed||completed)throw Error('Member host cannot replay/continue');
        try{return fn.apply(null,arguments);}catch(error){failed=true;rawErrors.push(error);throw error;}};}
    var api={inspect:inspect,rawErrors:rawErrors,originalReturn:function(){return returned;}};
    api.readCurrent=function(){
        if(failed||!completed)throw Error('Original completed member required for final reread');
        try{authority();var value=capture();if(!equal(value.evidence,baseline.evidence))throw Error('Completed member prefix changed');
            authority();var final=capture();if(!equal(final.evidence,value.evidence))throw Error('Member changed after final read authority');
            return copy(final.evidence);
        }catch(error){failed=true;rawErrors.push(error);throw error;}
    };
    api.prepareNext=run(function(){
        if(pending)throw Error('Unconsumed original member journal');
        var current=capture();
        if(!baseline){
            var previous=original.capture.evidence.passes[0],observed=current.evidence.passes[0];
            if(!equal(observed.objects.filter(function(row){return original.capture.evidence.coverage.indexOf(row.entity)>=0;}),previous.objects))
                throw Error('Original completed container prefix changed');
            Object.keys(previous.documents).forEach(function(key){if(previous.documents[key]!==observed.documents[key])throw Error('Original container schema changed');});
            original.capture.objects.forEach(function(object){if(lookup.call(project,object.id)!==object)throw Error('Original container raw object replaced');});
            if(!multi.sounds||multi.playPercentages.length||(!prior&&multi.sounds.length))throw Error('Original unweighted member prefix required');
            priorMembers=Array.prototype.slice.call(multi.sounds);
            priorMembers.forEach(function(child){literal(child,'SingleSound');if(child.owner!==multi||child.audioTrack!==null||child.parameter!==null||child.playPercentage!==null||
                    !child.audioFile||child.audioFile.entity!=='AudioFile'||typeof child.name!=='string'||child.name===data.name)
                throw Error('Original completed unique member prefix required');});
            baseline=current;
        }else if(!equal(current.evidence,baseline.evidence))throw Error('Member prefix changed before preparation');
        if(sequence===4){completed=true;return {stage:'completed_held',state:inspect()};}
        pending={initialization_sha256:contract.initialization_sha256,operation_id:op.id,sequence:sequence,
            step:['create_sound','attach_sound','set_audio','set_name'][sequence],container_id:multi.id,
            sound_id:returned?returned.id:null,audio_id:audio.id,audio_ref:data.audio_file,name:data.name,before:copy(baseline.evidence)};
        return {stage:'awaiting_journal',entry:copy(pending),writes_performed:false};
    });
    api.acceptJournal=run(function(value){if(!pending||receipt)throw Error('Original pending member journal required');
        authority();if(verifyJournal(contract,value,copy(pending))!==true)throw Error('Original durable member journal unavailable');
        authority();receipt=copy(value);return {accepted:true,writes_performed:false};});
    api.writePrepared=run(function(){
        if(!pending||!receipt)throw Error('Original verified member journal required');
        var before=capture();if(!equal(before.evidence,baseline.evidence))throw Error('Member prefix changed at write');
        authority();if(verifyJournal(contract,copy(receipt),copy(pending))!==true)throw Error('Member journal changed at write boundary');authority();
        attempted=true;
        if(sequence===0)returned=create.call(project,'SingleSound');
        else if(sequence===1)returned.owner=multi;
        else if(sequence===2)returned.audioFile=audio;
        else returned.name=data.name;
        var child=literal(returned,'SingleSound'),after=capture(),old={},now={};
        before.evidence.passes[0].objects.forEach(function(row){old[row.id]=copy(row);});
        after.evidence.passes[0].objects.forEach(function(row){now[row.id]=row;});
        if(sequence===0){
            if(old[returned.id]||!equal(Object.keys(now).filter(function(id){return !old[id];}),[returned.id]))throw Error('Exactly one new original SingleSound required');
            ['owner','audioTrack','parameter','audioFile','playPercentage'].forEach(function(key){one(now[returned.id],key,null);});
            old[returned.id]=copy(now[returned.id]);
        }else if(sequence===1){
            one(old[returned.id],'owner',null);old[returned.id].relationships.owner={cardinality:'ToOne',destinations:[literal(multi,'MultiSound')],direct:literal(multi,'MultiSound')};
            var rel=old[multi.id].relationships.sounds;
            if(!rel||rel.cardinality!=='ToMany'||rel.destinations.some(function(v){return v.id===child.id;}))throw Error('Original unique member list required');
            rel.destinations.push(child);rel.direct.push(copy(child));
            if(!rel.ordered){var order=function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;};rel.destinations.sort(order);rel.direct.sort(order);}
        }else if(sequence===2){
            one(old[returned.id],'audioFile',null);old[returned.id].relationships.audioFile={cardinality:'ToOne',destinations:[literal(audio,'AudioFile')],direct:literal(audio,'AudioFile')};
        }else{
            if(!old[returned.id].properties.name)throw Error('Declared original sound name required');
            old[returned.id].properties.name.value=data.name;old[returned.id].properties.name.direct=data.name;
        }
        Object.keys(old).forEach(function(id){if(!equal(now[id],old[id]))throw Error('Unreviewed member field/collateral');});
        if(Object.keys(now).length!==Object.keys(old).length)throw Error('Extra member census delta');
        if(sequence>0){one(now[returned.id],'owner',multi);
            if(multi.sounds.length!==priorMembers.length+1||multi.sounds[multi.sounds.length-1]!==returned||
                    priorMembers.some(function(child,index){return multi.sounds[index]!==child;}))throw Error('Original member owner reciprocal differs');}
        authority();var final=capture();if(!equal(final.evidence,after.evidence))throw Error('Member changed after final authority');
        var record={entry:copy(pending),before:copy(before.evidence),after:copy(final.evidence),created_records:sequence===0?[{id:returned.id,entity:'SingleSound'}]:[],native_qualified:false};
        records.push(record);baseline=final;pending=null;receipt=null;sequence++;return copy(record);
    });
    originalNewPlaylistSounds.push({api:api,studio:studio,contract:contract,original:original,project:project,lookup:lookup,
        completion:function(){return {completed:completed,failed:failed};},
        operation_id:op.id,guard:authority,inspect:inspect,returned:function(){return returned;},capture:function(){return baseline;},claimant:null,
        members:function(){return (original.members||[]).concat([{operation_id:op.id,sound:returned}]);},
        methods:{prepareNext:api.prepareNext,acceptJournal:api.acceptJournal,writePrepared:api.writePrepared,readCurrent:api.readCurrent,inspect:api.inspect,originalReturn:api.originalReturn}});
    return api;
}
