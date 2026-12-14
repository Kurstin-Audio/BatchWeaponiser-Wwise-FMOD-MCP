/* Private fixed weight stages, never a public dispatcher/native permission. */
var originalNewPlaylistWeights=[];
function requireOriginalNewPlaylistWeights(api,studio,contract,claimant){
    var row=originalNewPlaylistWeights.filter(function(value){return value.api===api;})[0];
    if(!row||row.studio!==studio||row.contract!==contract||!claimant||(row.claimant&&row.claimant!==claimant))
        throw Error('Original completed weights and sole mode claimant required');
    if(row.claimFailed)throw Error('Original weight handoff failed; continuation forbidden');
    if(row.claimBusy){row.claimFailed=true;throw Error('Original weight handoff cannot reenter');}
    function methods(){Object.keys(row.methods).forEach(function(key){if(api[key]!==row.methods[key])throw Error('Original weight method replaced');});}
    methods();row.claimBusy=true;
    try{
        row.guard();methods();var state=row.completion();
        if(row.claimFailed||state.completed!==true||state.failed!==false)throw Error('Original completed held weights required');
        // readCurrent proves complete covered content, not just the causal GUIDs.
        row.methods.readCurrent();methods();state=row.completion();
        if(row.claimFailed||state.completed!==true||state.failed!==false)throw Error('Original weights changed during mode handoff');
        var completion=row.completion;
        function readCompletion(){
            methods();
            if(row.claimFailed||row.claimBusy||row.claimant!==claimant||row.completion!==completion)
                throw Error('Original weight completion provenance changed');
            // Fresh flags from the SAME closure as inspect. This is not a
            // permission/census proof; those original mode checks stay intact.
            return completion();
        }
        var result={event:row.original.event,track:row.original.track,timeline:row.original.timeline,
            container:row.original.container,capture:row.capture(),previous_operation_id:row.operation_id,
            members:row.members.slice(),weights:row.weights().slice(),readCompletion:readCompletion};
        if(row.claimFailed)throw Error('Original weight handoff changed during publication');
        row.claimant=claimant;return result;
    }finally{row.claimBusy=false;}
}
function createNewPlaylistWeights(studio,contract,memberHost,operationId,requireAuthority,verifyJournal){
    if(typeof requireAuthority!=='function'||typeof verifyJournal!=='function'||typeof requireOriginalNewPlaylistSound!=='function')
        throw Error('Original member lineage and fixed weight guards required');
    var claimant={},original=requireOriginalNewPlaylistSound(memberHost,studio,contract,claimant),multi=original.container,
        members=original.members,project=studio.project,lookup=project.lookup,create=project.create,text=JSON.stringify(contract),
        sequence=0,failed=false,completed=false,attempted=false,baseline=null,pending=null,receipt=null,records=[],weights=[],rawErrors=[];
    var operations=contract.creation_plan.operations.filter(function(row){return row.id===operationId;}),enabled=contract.creation_plan.operations.filter(function(row){return row.enabled===true;});
    if(operations.length!==1)throw Error('Exact original weight operation required');
    var op=operations[0],data=op.data,position=enabled.indexOf(op),scope=contract.creation_scope;
    if(op.type!=='initialize_playlist_weights'||op.enabled!==true||data.container!==contract.container_ref||position<1||
            enabled[position-1].id!==original.previous_operation_id||!scope||scope.deletions.length||
            !scope.create_under.some(function(row){return row.ref===data.container&&row.types.indexOf('PlayPercentage')>=0;})||
            !Array.isArray(data.entries)||!data.entries.length||data.entries.length>500||data.entries.length!==members.length||typeof create!=='function')
        throw Error('Exact complete independently granted original weight plan required');
    var items=[],seen=Object.create(null),total=0;
    data.entries.forEach(function(entry){
        if(!entry||Object.keys(entry).sort().join(',')!=='percentage,sound'||typeof entry.sound!=='string'||seen[entry.sound]||
                typeof entry.percentage!=='number'||!isFinite(entry.percentage)||entry.percentage<0||entry.percentage>100||
                (entry.percentage===0&&1/entry.percentage===-Infinity))
            throw Error('Unique exact finite weight entries required');
        var found=members.filter(function(row){return 'op:'+row.operation_id===entry.sound;});
        if(found.length!==1)throw Error('Weight entry must name an original created member');
        seen[entry.sound]=true;total+=entry.percentage;items.push({sound:found[0].sound,ref:entry.sound,percentage:entry.percentage});
    });
    if(total!==100)throw Error('Complete explicit weight percentages must sum100');
    function copy(value){return JSON.parse(JSON.stringify(value));}
    function equal(a,b){return JSON.stringify(a)===JSON.stringify(b);}
    function literal(object,entity){
        if(!object||object.entity!==entity||object.isValid!==true||typeof object.id!=='string'||
                !/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/.test(object.id)||lookup.call(project,object.id)!==object)
            throw Error('Original weight raw identity changed');
        return {id:object.id,entity:entity,isValid:true};
    }
    function authority(){
        function pins(){var live=requireOriginalNewPlaylistSound(memberHost,studio,contract,claimant);
            if(studio.project!==project||project.lookup!==lookup||project.create!==create||JSON.stringify(contract)!==text||
                    live.container!==multi||live.capture!==original.capture||live.members.length!==members.length||
                    live.members.some(function(row,index){return row.operation_id!==members[index].operation_id||row.sound!==members[index].sound;}))
                throw Error('Original weight host/member lineage changed');
            literal(multi,'MultiSound');items.forEach(function(row){literal(row.sound,'SingleSound');});
            weights.forEach(function(weight){literal(weight,'PlayPercentage');});
        }
        pins();if(requireAuthority(contract)!==true)throw Error('Original weight authority unavailable');pins();return true;
    }
    var reader=createEventSupportReader(studio,authority,'playlist');
    function capture(){return reader.readCovered();}
    function one(row,key,value){var expected=value===null?null:literal(value,value.entity),relation=row.relationships[key];
        if(!relation||relation.cardinality!=='ToOne'||!equal(relation.destinations,expected===null?[]:[expected])||!equal(relation.direct,expected))
            throw Error('Exact declared weight relation required: '+key);}
    function assign(row,key,value){one(row,key,null);var id=literal(value,value.entity);row.relationships[key]={cardinality:'ToOne',destinations:[id],direct:copy(id)};}
    function inspect(){return {sequence:sequence,total_stages:items.length*4,completed:completed,failed:failed,attempted:attempted,
        records:copy(records),created_records:weights.map(function(v){return {id:v.id,entity:'PlayPercentage'};}),
        writes_may_have_applied:attempted,state_uncertain:attempted&&(!completed||failed),native_qualified:false,release_authorized:false};}
    function guarded(fn){return function(){if(failed||completed)throw Error('Weight host cannot replay/continue');
        try{return fn.apply(null,arguments);}catch(error){failed=true;rawErrors.push(error);throw error;}};}
    var api={inspect:inspect,rawErrors:rawErrors,originalReturns:function(){return weights.slice();}};
    api.prepareNext=guarded(function(){
        if(pending)throw Error('Unconsumed original weight journal');
        var current=capture();
        if(!baseline){
            if(!equal(current.evidence,original.capture.evidence))throw Error('Original member prefix changed before weights');
            original.capture.objects.forEach(function(object){if(lookup.call(project,object.id)!==object)throw Error('Original member raw capture replaced');});
            if(!multi.playPercentages||multi.playPercentages.length||!multi.sounds||multi.sounds.length!==members.length||
                    members.some(function(row,index){return multi.sounds[index]!==row.sound||row.sound.owner!==multi||row.sound.playPercentage!==null;}))
                throw Error('Original complete unweighted members required');
            baseline=current;
        }else if(!equal(current.evidence,baseline.evidence))throw Error('Weight prefix changed before preparation');
        if(sequence===items.length*4){
            var sum=0;
            items.forEach(function(row,index){var weight=weights[index];
                if(weight.owner!==multi||weight.sound!==row.sound||row.sound.playPercentage!==weight||weight.percentage!==row.percentage)
                    throw Error('Complete explicit weight topology/value differs');sum+=weight.percentage;});
            if(multi.playPercentages.length!==items.length||sum!==100)throw Error('Complete weight membership/sum differs');
            completed=true;return {stage:'completed_held',state:inspect()};
        }
        var index=Math.floor(sequence/4),phase=sequence%4,item=items[index];
        pending={initialization_sha256:contract.initialization_sha256,operation_id:op.id,sequence:sequence,entry_index:index,
            step:['create_weight','attach_weight','link_weight','set_percentage'][phase],container_id:multi.id,
            sound_id:item.sound.id,sound_ref:item.ref,weight_id:weights[index]?weights[index].id:null,
            percentage:item.percentage,before:copy(baseline.evidence)};
        return {stage:'awaiting_journal',entry:copy(pending),writes_performed:false};
    });
    api.acceptJournal=guarded(function(value){
        if(!pending||receipt)throw Error('Original pending weight journal required');
        authority();if(verifyJournal(contract,value,copy(pending))!==true)throw Error('Original durable weight journal unavailable');
        authority();receipt=copy(value);return {accepted:true,writes_performed:false};
    });
    api.writePrepared=guarded(function(){
        if(!pending||!receipt)throw Error('Original verified weight journal required');
        var before=capture();if(!equal(before.evidence,baseline.evidence))throw Error('Original weight prefix changed at write');
        authority();if(verifyJournal(contract,copy(receipt),copy(pending))!==true)throw Error('Weight journal changed at write boundary');authority();
        var index=Math.floor(sequence/4),phase=sequence%4,item=items[index],weight=weights[index];attempted=true;
        if(phase===0){weight=create.call(project,'PlayPercentage');weights.push(weight);}
        else if(phase===1)weight.owner=multi;
        else if(phase===2)weight.sound=item.sound;
        else weight.percentage=item.percentage;
        var id=literal(weight,'PlayPercentage'),after=capture(),old=Object.create(null),now=Object.create(null);
        before.evidence.passes[0].objects.forEach(function(row){old[row.id]=copy(row);});
        after.evidence.passes[0].objects.forEach(function(row){now[row.id]=row;});
        if(phase===0){
            if(old[weight.id]||!equal(Object.keys(now).filter(function(key){return !old[key];}),[weight.id]))throw Error('Exactly one new original PlayPercentage required');
            one(now[weight.id],'owner',null);one(now[weight.id],'sound',null);
            if(!now[weight.id].properties.percentage||typeof now[weight.id].properties.percentage.value!=='number')throw Error('Declared original weight percentage required');
            old[weight.id]=copy(now[weight.id]);
        }else if(phase===1){
            assign(old[weight.id],'owner',multi);var relation=old[multi.id].relationships.playPercentages;
            if(!relation||relation.cardinality!=='ToMany'||relation.destinations.some(function(v){return v.id===weight.id;}))throw Error('Original unique weight membership required');
            relation.destinations.push(id);relation.direct.push(copy(id));
            if(!relation.ordered){var order=function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;};relation.destinations.sort(order);relation.direct.sort(order);}
        }else if(phase===2){assign(old[weight.id],'sound',item.sound);assign(old[item.sound.id],'playPercentage',weight);}
        else{
            var property=old[weight.id].properties.percentage;
            if(!property||typeof property.value!=='number')throw Error('Original declared percentage missing');
            property.value=item.percentage;property.direct=item.percentage;
        }
        Object.keys(old).forEach(function(key){if(!equal(now[key],old[key]))throw Error('Unreviewed weight field/implicit redistribution/collateral');});
        if(Object.keys(now).length!==Object.keys(old).length)throw Error('Extra covered weight census delta');
        authority();var final=capture();if(!equal(final.evidence,after.evidence))throw Error('Weight changed after final authority');
        var record={entry:copy(pending),before:copy(before.evidence),after:copy(final.evidence),
            created_records:phase===0?[{id:weight.id,entity:'PlayPercentage'}]:[],native_qualified:false};
        records.push(record);baseline=final;pending=null;receipt=null;sequence++;return copy(record);
    });
    api.readCurrent=function(){
        if(failed||!completed)throw Error('Original completed weight host required');
        try{authority();var current=capture();if(!equal(current.evidence,baseline.evidence))throw Error('Completed weights changed');
            authority();var final=capture();if(!equal(current.evidence,final.evidence))throw Error('Weights changed after final read authority');return copy(final.evidence);
        }catch(error){failed=true;rawErrors.push(error);throw error;}
    };
    originalNewPlaylistWeights.push({api:api,studio:studio,contract:contract,original:original,guard:authority,
        completion:function(){return {completed:completed,failed:failed};},operation_id:op.id,members:members,
        weights:function(){return weights;},capture:function(){return baseline;},claimant:null,claimBusy:false,claimFailed:false,
        methods:{prepareNext:api.prepareNext,acceptJournal:api.acceptJournal,writePrepared:api.writePrepared,
            readCurrent:api.readCurrent,inspect:api.inspect,originalReturns:api.originalReturns}});
    return api;
}
