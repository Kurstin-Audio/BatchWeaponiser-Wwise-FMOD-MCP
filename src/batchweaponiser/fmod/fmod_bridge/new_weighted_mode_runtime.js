/* Private original weighted continuation. Fixed repository callbacks only.
 * No exported Bridge command, Token grant, B-session adoption or native proof.
 */
// Pure JSON DATA equality, not authority. Object key order is not semantic;
// every key/value and array position is. Reject unsupported shapes, never
// invoke accessors/toJSON or omit fields to make a comparison pass.
function originalWeightedModeSourceCoreEqual(left,right){
    function encode(root){
        var work=0;
        function visit(value,stack,depth){
            if(++work>16000000||depth>64)throw Error('Existing source contract traversal bound exceeded');
            if(value===null||typeof value==='string'||typeof value==='boolean')return JSON.stringify(value);
            if(typeof value==='number'){
                if(!isFinite(value))throw Error('Finite source JSON number required');
                return JSON.stringify(value);
            }
            if(typeof value!=='object'||stack.indexOf(value)>=0)throw Error('Complete plain source JSON required');
            var tag=typeof Symbol==='function'?Symbol.toStringTag:null,
                proto=Object.getPrototypeOf(value),levels=0;
            if(typeof Object.getOwnPropertySymbols==='function'&&Object.getOwnPropertySymbols(value).length)
                throw Error('Source JSON cannot contain symbols');
            while(proto!==null){
                if(++levels>64||Object.getOwnPropertyDescriptor(proto,'toJSON')||tag&&Object.getOwnPropertyDescriptor(proto,tag))
                    throw Error('Source JSON cannot contain serialization hooks');
                proto=Object.getPrototypeOf(proto);
            }
            var array=Array.isArray(value),names=Object.getOwnPropertyNames(value),parts=[];
            if(Object.prototype.toString.call(value)!==(array?'[object Array]':'[object Object]'))
                throw Error('Plain source JSON object required');
            if(array){
                if(names.length!==value.length+1)throw Error('Dense original source array required');
                names=[];for(var n=0;n<value.length;n++)names.push(String(n));
            }else names.sort();
            stack.push(value);
            names.forEach(function(name){
                var descriptor=Object.getOwnPropertyDescriptor(value,name);
                if(!descriptor||!descriptor.enumerable||!Object.prototype.hasOwnProperty.call(descriptor,'value'))
                    throw Error('Source JSON data field required');
                parts.push((array?'':JSON.stringify(name)+':')+visit(descriptor.value,stack,depth+1));
            });
            stack.pop();return (array?'[':'{')+parts.join(',')+(array?']':'}');
        }
        return visit(root,[],0);
    }
    return encode(left)===encode(right);
}
var createNewWeightedModeRuntime=(function(sourceCoreEqual){
return function createNewWeightedModeRuntime(studio,contract,weightHost,fixed){
    if(typeof requireOriginalNewPlaylistWeights!=='function'||typeof createEventSupportReader!=='function'||
            typeof createNewPlaylistModeRuntime!=='function'||!fixed||
            ['requireAuthority','readEventCore','sourceCore','verifyJournal','verifyReportReceipt'].some(function(key){return typeof fixed[key]!=='function';}))
        throw Error('Original weight lineage and fixed repository mode components required');
    var claimant={},original=requireOriginalNewPlaylistWeights(weightHost,studio,contract,claimant),
        project=studio.project,lookup=project.lookup,text=JSON.stringify(contract),failed=false,rawErrors=[],writes=false,
        expected=JSON.parse(JSON.stringify(original.capture.evidence)),fields=['playlistMode','playbackMode'],methods={},weightMethods={},sourceReads=[],
        readWeightCompletion=original.readCompletion;
    if(typeof readWeightCompletion!=='function')throw Error('Original live weight completion reader required');
    Object.keys(fixed).forEach(function(key){methods[key]=fixed[key];});
    ['prepareNext','acceptJournal','writePrepared','readCurrent','inspect','originalReturns'].forEach(function(key){
        if(typeof weightHost[key]!=='function')throw Error('Original completed weight host methods required');weightMethods[key]=weightHost[key];});
    function copy(value){return JSON.parse(JSON.stringify(value));}
    function equal(a,b){return JSON.stringify(a)===JSON.stringify(b);}
    function fail(message){throw Error(message);}
    function authority(){
        function pins(){
            if(failed||studio.project!==project||project.lookup!==lookup||JSON.stringify(contract)!==text||
                    Object.keys(methods).some(function(key){return fixed[key]!==methods[key];})||
                    Object.keys(weightMethods).some(function(key){return weightHost[key]!==weightMethods[key];}))fail('Original weighted mode host/contract changed');
            var state=readWeightCompletion();
            if(state.completed!==true||state.failed!==false)fail('Original held weight completion changed');
            [original.event,original.track,original.timeline,original.container].concat(original.members.map(function(row){return row.sound;}),original.weights).forEach(function(object){
                if(!object||object.isValid!==true||lookup.call(project,object.id)!==object)fail('Original weighted mode raw pin changed');
            });
            if(original.event.timeline!==original.timeline||original.timeline.event!==original.event||original.track.event!==original.event||
                    original.container.audioTrack!==original.track||original.container.parameter!==original.timeline)
                fail('Original weighted mode parent topology changed');
        }
        pins();if(methods.requireAuthority(contract)!==true)fail('Original weighted mode authority unavailable');pins();return true;
    }
    var reader=createEventSupportReader(studio,authority,'playlist');
    function current(){var value=reader.readCovered();
        if(!equal(value.evidence,expected))fail('Weighted mode complete covered prefix changed');return value;}
    function sourceCurrent(){
        var reviewed=methods.sourceCore(contract.source_evidence.original_graph),
            observed=methods.readEventCore(contract.source_evidence.reviewed.source_event);
        sourceReads.push({reviewed:copy(reviewed),observed:copy(observed)});
        if(originalWeightedModeSourceCoreEqual!==sourceCoreEqual)fail('Original weighted source comparator changed');
        if(!sourceCoreEqual(observed,reviewed))fail('Original weighted mode source graph changed at write boundary');
    }
    function node(evidence){var found=[];evidence.passes.forEach(function(pass){
        var rows=pass.objects.filter(function(row){return row.id===original.container.id&&row.entity==='MultiSound';});
        if(rows.length!==1)fail('Original mode container missing from covered census');found.push(rows[0]);});return found;}
    function retain(error){
        failed=true;if(rawErrors.indexOf(error)<0)rawErrors.push(error);
        error.weightedMode={writes_may_have_applied:writes,state_uncertain:writes,
            expected_covered_evidence:expected,covered_evidence:(reader.rawCaptures||[]).map(function(capture){return capture.evidence;}),source_reads:sourceReads,
            release_authorized:false,native_qualified:false};return error;
    }
    function guard(){try{return authority();}catch(error){throw retain(error);}}
    var runtime=createNewPlaylistModeRuntime(contract,{
        requireAuthority:guard,sourceCore:methods.sourceCore,
        observe:function(){
            guard();current();var source=methods.readEventCore(contract.source_evidence.reviewed.source_event),
                target=methods.readEventCore(original.event.id);guard();current();
            return {complete:true,state_uncertain:false,source_core:source,target_core:target,
                project_identity:copy(contract.source_evidence.project_identity)};
        },
        requireCreatedTarget:function(){guard();return {event_ref:contract.event_ref,container_ref:contract.container_ref,
            track_ref:contract.target_roles.track,event_id:original.event.id,track_id:original.track.id,
            timeline_id:original.timeline.id,container_id:original.container.id,entity:'MultiSound',causal_original:true};},
        verifyJournal:function(receipt,entry){guard();var result=methods.verifyJournal(contract,receipt,entry);guard();return result===true;},
        verifyReportReceipt:function(binding,receipt){guard();var result=methods.verifyReportReceipt(contract,binding,receipt);guard();return result===true;},
        writeMode:function(id,field,value){
            try{
                guard();current();
                if(id!==original.container.id||fields.indexOf(field)<0||contract.field_scope.ref!==contract.container_ref||
                        contract.field_scope.allowed_fields.indexOf(field)<0||value!==contract.source_evidence.reviewed.source_values[field])
                    fail('Exact independent weighted mode field/value grant required');
                var next=copy(expected);node(next).forEach(function(row){var property=row.properties[field];
                    if(!property||typeof property.value!=='number'||property.value!==property.direct||original.container[field]!==property.value)
                        fail('Original declared weighted mode scalar changed');property.value=value;property.direct=value;});
                // Full current capture follows the final authority callback;
                // no unchecked callback remains between it and the setter.
                guard();current();sourceCurrent();current();writes=true;original.container[field]=value;
                if(original.container[field]!==value)fail('Weighted mode setter did not retain exact scalar');
                expected=next;guard();current();
            }catch(error){throw retain(error);}
        }
    });
    return {createRetainedPort:runtime.createRetainedPort,inspect:runtime.inspect,rawErrors:rawErrors,
        rawCaptures:reader.rawCaptures||[],sourceReads:sourceReads};
};
})(originalWeightedModeSourceCoreEqual);
