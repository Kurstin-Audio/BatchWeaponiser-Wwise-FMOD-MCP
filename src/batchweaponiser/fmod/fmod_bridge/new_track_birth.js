/* Fixed private SDK stage, not exported/native/public authoring admission. */
var originalNewTrackBirths=[];
function requireOriginalNewTrackBirth(api,studio,contract,claimant){
    var row=originalNewTrackBirths.filter(function(value){return value.api===api;})[0];
    if(!row||row.studio!==studio||row.contract!==contract||!claimant||(row.claimant&&row.claimant!==claimant))
        throw Error('Original completed Track and sole container claimant required');
    if(row.claimFailed)throw Error('Original Track claim failed');
    if(row.claimBusy){row.claimFailed=true;throw Error('Original Track claim cannot reenter');}
    function methods(){Object.keys(row.methods).forEach(function(key){if(api[key]!==row.methods[key])throw Error('Original Track method replaced');});}
    methods();row.claimBusy=true;
    try{
        row.guard();methods();var state=row.completion();
        if(row.claimFailed||state.completed!==true||state.failed!==false)throw Error('Original completed held Track required');
        var root=row.root,track=row.returned(),timeline=row.timeline;
        if(row.lookup.call(row.project,root.id)!==root||row.lookup.call(row.project,track.id)!==track||
                row.lookup.call(row.project,timeline.id)!==timeline||root.timeline!==timeline||track.event!==root)
            throw Error('Original Track/Event/Timeline pin changed');
        var result={event:root,track:track,timeline:timeline,capture:row.capture()};
        methods();if(row.claimFailed)throw Error('Original Track claim changed during publication');
        row.claimant=claimant;return result;
    }finally{row.claimBusy=false;}
}
function createNewTrackBirth(studio,contract,placement,requireAuthority,verifyIntent){
    if(typeof requireAuthority!=='function'||typeof verifyIntent!=='function'||typeof requireOriginalEventPlacement!=='function')
        throw Error('Original placement and fixed track guards required');
    var root=requireOriginalEventPlacement(placement,studio,contract),project=studio.project,lookup=project.lookup,
        add=root.addGroupTrack,text=JSON.stringify(contract),record=null,returned=null,mixer=null,attempted=false,failed=false,completed=false,
        before=null,receipt=null,intent=null,captures=[],rawErrors=[],timeline=root.timeline;
    if(typeof add!=='function')throw Error('Original Event.addGroupTrack unavailable');
    var operations=contract.creation_plan.operations.filter(function(op){return 'op:'+op.id===contract.target_roles.track;});
    if(operations.length!==1||operations[0].type!=='create_timeline_track'||operations[0].enabled!==true||
            operations[0].data.event!==contract.event_ref||typeof operations[0].data.name!=='string'||!operations[0].data.name||
            !contract.creation_scope.create_under.some(function(row){return row.ref===contract.event_ref&&row.types.indexOf('GroupTrack')>=0;}))
        throw Error('Exact independently granted new Track operation required');
    var op=operations[0];
    function authority(){
        if(studio.project!==project||project.lookup!==lookup||root.addGroupTrack!==add||JSON.stringify(contract)!==text||
                requireOriginalEventPlacement(placement,studio,contract)!==root)throw Error('Original Track host/placement changed');
        if(requireAuthority(contract)!==true)throw Error('Original Track authority unavailable');
        if(root.addGroupTrack!==add||JSON.stringify(contract)!==text||requireOriginalEventPlacement(placement,studio,contract)!==root)
            throw Error('Original Track authority/host changed after guard');return true;
    }
    var reader=createEventSupportReader(studio,authority);
    function capture(){var value=reader.readCovered();captures.push(value);return value;}
    function copy(value){return JSON.parse(JSON.stringify(value));}
    function literal(object,entity){
        if(!object||object.entity!==entity||object.isValid!==true||typeof object.id!=='string'||
                !/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/.test(object.id)||lookup.call(project,object.id)!==object)
            throw Error('Original Track support identity invalid/replaced');return {id:object.id,entity:entity,isValid:true};
    }
    function inspect(){return {prepared:before!==null,attempted:attempted,failed:failed,completed:completed,
        created_records:record,observations:captures.map(function(value){return value.evidence;}),
        writes_may_have_applied:attempted,state_uncertain:attempted&&!completed,native_qualified:false,release_authorized:false};}
    function run(fn){return function(){if(failed||completed)throw Error('Original track stage cannot replay/continue');
        try{return fn.apply(null,arguments);}catch(error){failed=true;rawErrors.push(error);throw error;}};}
    var api={inspect:inspect,rawErrors:rawErrors,rawCaptures:captures,reader:reader,originalReturn:function(){return returned;}};
    api.prepare=run(function(){if(before)throw Error('Track intent already prepared');
        before=capture();
        if(before.evidence.schema!==2)throw Error('Track requires complete declared property evidence');
        var row=before.evidence.passes[0].objects.filter(function(row){return row.id===root.id;})[0];
        if(!row||!row.relationships.groupTracks||row.relationships.groupTracks.cardinality!=='ToMany')throw Error('Original root tracks unavailable');
        var values=root.groupTracks;
        for(var i=0;i<values.length;i++)if(values[i].mixerGroup&&values[i].mixerGroup.name===op.data.name)throw Error('Track name occupied');
        intent={initialization_sha256:contract.initialization_sha256,operation_id:op.id,event_id:root.id,name:op.data.name,before:copy(before.evidence)};
        return {intent:copy(intent),writes_performed:false};});
    api.acceptIntent=run(function(value){if(!before||receipt||attempted)throw Error('Original unaccepted Track intent required');
        authority();if(verifyIntent(contract,value,copy(intent))!==true)throw Error('Original Track durable intent unavailable');
        authority();receipt=copy(value);return {accepted:true,writes_performed:false};});
    api.createOnce=run(function(){if(!before||!receipt||attempted)throw Error('Original verified Track intent required');
        var current=capture();if(JSON.stringify(current.evidence)!==JSON.stringify(before.evidence))throw Error('Original Track prefix changed');
        authority();if(verifyIntent(contract,copy(receipt),copy(intent))!==true)throw Error('Track intent changed at create boundary');authority();
        attempted=true;returned=add.call(root,op.data.name);literal(returned,'GroupTrack');mixer=returned.mixerGroup;literal(mixer,'EventMixerGroup');
        if(returned.event!==root||mixer.groupTrack!==returned||mixer.name!==op.data.name)throw Error('Original Track/mixer reciprocity or name differs');
        var after=capture(),old=Object.create(null),now=Object.create(null);
        before.evidence.passes[0].objects.forEach(function(row){old[row.id]=row;});after.evidence.passes[0].objects.forEach(function(row){now[row.id]=row;});
        var added=Object.keys(now).filter(function(id){return !old[id];}).sort();
        if(JSON.stringify(added)!==JSON.stringify([returned.id,mixer.id].sort())||old[returned.id]||old[mixer.id])throw Error('Track created extra/reused covered objects');
        Object.keys(old).forEach(function(id){var expected=copy(old[id]);
            if(id===root.id){var relation=expected.relationships.groupTracks,child=literal(returned,'GroupTrack');relation.destinations.push(child);relation.direct.push(copy(child));
                if(!relation.ordered){var order=function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;};relation.destinations.sort(order);relation.direct.sort(order);}}
            if(!now[id]||JSON.stringify(now[id])!==JSON.stringify(expected))throw Error('Unreviewed Track prefix collateral');});
        authority();if(returned.mixerGroup!==mixer||returned.event!==root||mixer.groupTrack!==returned)throw Error('Track original support replaced at handoff');
        var final=capture();if(JSON.stringify(final.evidence)!==JSON.stringify(after.evidence))throw Error('Track covered prefix changed after final guard');
        literal(returned,'GroupTrack');literal(mixer,'EventMixerGroup');record=[{id:returned.id,entity:'GroupTrack'},{id:mixer.id,entity:'EventMixerGroup'}];
        completed=true;return inspect();});
    originalNewTrackBirths.push({api:api,studio:studio,contract:contract,guard:authority,inspect:inspect,root:root,
        completion:function(){return {completed:completed,failed:failed};},
        project:project,lookup:lookup,timeline:timeline,returned:function(){return returned;},
        capture:function(){return captures.length?captures[captures.length-1]:null;},claimant:null,
        methods:{prepare:api.prepare,acceptIntent:api.acceptIntent,createOnce:api.createOnce,inspect:api.inspect,
            originalReturn:api.originalReturn}});
    return api;
}
