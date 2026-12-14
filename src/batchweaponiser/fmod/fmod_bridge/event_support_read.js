/* Fixed private SDK reader, not an exported MCP function or write authority.
 * Eight-class default or fixed ten-class container profile, not whole census.
 * Raw references remain private and are never JSON.
 */
function createEventSupportReader(studio,requireAuthority,profile,observationPolicy) {
    if(observationPolicy!==undefined&&observationPolicy!=='native_observation_v1')throw Error('Unknown support observation policy');
    var observational=observationPolicy==='native_observation_v1',activeEvidence=null,reading=false,terminalObservation=false;
    var propertyText=0,totalProperties=0;
    var names=['Event','Timeline','MasterTrack','EventMixer','EventMixerMaster','MixerInput','GroupTrack','EventMixerGroup'];
    if(profile!==undefined&&profile!=='container'&&profile!=='playlist'&&!(observational&&(profile==='native_event'||profile==='native_creation'||profile==='native_playlist')))throw Error('Unknown fixed support profile');
    if(profile==='native_event'||profile==='native_creation'||profile==='native_playlist')names=names.concat(['EventAutomatableProperties','MarkerTrack','MixerBusEffectChain','MixerBusPanner']);
    if(profile==='native_creation'||profile==='native_playlist')names=names.concat(['EventFolder','MasterEventFolder','MixerMaster']);
    if(profile==='container'||profile==='playlist'||profile==='native_playlist')names=names.concat(['MultiSound','PlayPercentage']);
    if(profile==='playlist'||profile==='native_playlist')names=names.concat(['SingleSound','AudioFile']);
    if(!studio||!studio.project||typeof requireAuthority!=='function')throw Error('Original Studio and owning guard required');
    var project=studio.project,workspace=project.workspace,application=studio.application,version=studio.version;
    var models=project.model,lookup=project.lookup,pins=Object.create(null),failed=false,rawErrors=[],captures=[];
    if(!workspace||!application||!version||!models||typeof lookup!=='function')throw Error('Original fixed SDK APIs unavailable');
    names.forEach(function(name){var model=models[name];
        if(!model||typeof model.document!=='function'||typeof model.findInstances!=='function')throw Error('Original model API unavailable: '+name);
        pins[name]={model:model,document:model.document,find:model.findInstances};});
    var baseline=null;
    function identity(result){
        // The terminal reread follows the LAST owning callback, as in the raw
        // reader. Native identity checks there cannot introduce new callbacks
        // that mutate objects already reread. Runtime/API checks still run.
        if((!observational||!terminalObservation)&&requireAuthority()!==true)throw Error('Original live owning authority unavailable');
        if(observational&&failed)throw Error('Failed native observation cannot continue after authority');
        if(studio.project!==project||(!observational&&(project.workspace!==workspace||studio.application!==application||studio.version!==version))||
                project.model!==models||project.lookup!==lookup)throw Error('Original SDK host replaced');
        names.forEach(function(name){var pin=pins[name];if(models[name]!==pin.model||pin.model.document!==pin.document||pin.model.findInstances!==pin.find)
            throw Error('Original model API replaced: '+name);});
        var currentWorkspace=observational?project.workspace:workspace,
            currentApplication=observational?studio.application:application,currentVersion=observational?studio.version:version;
        if(!currentWorkspace||!currentApplication||!currentVersion)throw Error('Original runtime identity unavailable');
        var p=project.filePath,w=currentWorkspace.id,a=currentApplication.filePath;
        if(typeof p!=='string'||!/^([A-Za-z]:[\\/]|\/)/.test(p)||!/[.]fspro$/i.test(p)||
                typeof w!=='string'||!/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/i.test(w)||
                typeof a!=='string'||!/^([A-Za-z]:[\\/]|\/)/.test(a)||a.length>2048)throw Error('Literal runtime identity unavailable');
        var v=[currentVersion.productVersion,currentVersion.majorVersion,currentVersion.minorVersion,currentVersion.buildNumber];
        v.forEach(function(n){if(typeof n!=='number'||!isFinite(n)||n<0||Math.floor(n)!==n)throw Error('Literal version/build unavailable');});
        var row={project:p,workspace:w,application:a,version:v};
        if(observational){
            var runs=result.identity_observations,last=runs.length?runs[runs.length-1]:null;
            if(last&&JSON.stringify(last.identity)===JSON.stringify(row))last.count++;
            else runs.push({count:1,identity:row});
            result.identity_observation_count++;
        }else result.identity_observations.push(row);
        if(baseline!==null&&JSON.stringify(baseline)!==JSON.stringify(row))throw Error('Original runtime identity changed');
        baseline=row;return row;
    }
    function identifier(object){
        if(!object||typeof object.id!=='string'||!/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/i.test(object.id)||
                typeof object.entity!=='string'||!object.entity||typeof object.isValid!=='boolean')throw Error('Literal raw SDK identity unavailable');
        return {id:object.id.toLowerCase(),entity:object.entity,isValid:object.isValid};
    }
    function observedIdentifier(object){
        if(!observational)return identifier(object);
        identity(activeEvidence);var first=identifier(object);identity(activeEvidence);
        var second=identifier(object);identity(activeEvidence);
        if(JSON.stringify(first)!==JSON.stringify(second))throw Error('Native observation identity changed during read');
        return second;
    }
    function sameNative(left,right,phase){
        var a=observedIdentifier(left),b=observedIdentifier(right),same=JSON.stringify(a)===JSON.stringify(b);
        activeEvidence.reference_observations.push({phase:phase,id:a.id,left:a,right:b,
            native_identity_matches:same,reference_equal:left===right});
        if(activeEvidence.reference_observations.length>40000)throw Error('Native reference observation budget exceeded');
        if(!same)throw Error('Native observation identity differs: '+phase);
    }
    function lookupObserved(object,row,phase){
        identity(activeEvidence);var current=lookup.call(project,row.id);identity(activeEvidence);
        sameNative(current,object,phase);
    }
    function array(value){if(!value||typeof value==='string'||typeof value.length!=='number'||value.length<0||value.length>10000||
            Math.floor(value.length)!==value.length)throw Error('Complete SDK array unavailable or exceeds10000');return value;}
    function destinations(values,held){var source=array(values),rows=[],seen=Object.create(null);
        for(var i=0;i<source.length;i++){var object=source[i];held.push(object);var row=observedIdentifier(object);
            if(seen[row.id])throw Error('Destination identity duplicated/replaced');
            if(observational)lookupObserved(object,row,'destination_lookup');
            else if(lookup.call(project,row.id)!==object)throw Error('Destination identity duplicated/replaced');
            seen[row.id]=true;rows.push(row);}return rows;}
    function relationships(object,row,held){
        var map=object.relationships;if(!map||typeof map!=='object')throw Error('Relationship metadata unavailable');
        if(observational)sameNative(map.parent,object,'relationship_map_host');
        var keys=Object.keys(map).sort();if(keys.length>1000)throw Error('Relationship metadata exceeds1000');
        keys.forEach(function(key){if(key==='dump'||key==='toString')return;
            // RelationshipMap.parent is metadata, not a model relation.
            // Preserve the private original-reference requirement as well.
            if(key==='parent'){
                if(observational)return;
                if(map[key]!==object||JSON.stringify(identifier(map[key]))!==JSON.stringify(identifier(object)))
                    throw Error('Original relationship map host differs');
                return;
            }
            var relation=map[key],record={};row.relationships[key]=record;
            if(!relation||(relation.cardinality!=='ToOne'&&relation.cardinality!=='ToMany'))throw Error('Unknown relationship cardinality');
            record.cardinality=relation.cardinality;record.destinations=destinations(relation.destinations,held);
            if(record.cardinality==='ToOne'){
                var direct=object[key];record.direct=direct===null?null:destinations([direct],held)[0];
                if(record.destinations.length>1||(record.destinations.length===0?record.direct!==null:
                        JSON.stringify(record.direct)!==JSON.stringify(record.destinations[0])))throw Error('Direct/ToOne mismatch');
            }else{
                if(typeof relation.isOrdered!=='boolean')throw Error('Unknown relationship ordering');
                record.ordered=relation.isOrdered;record.direct=destinations(object[key],held);
                if(!record.ordered){function order(a,b){return a.id<b.id?-1:a.id>b.id?1:0;}record.direct.sort(order);record.destinations.sort(order);}
                if(JSON.stringify(record.direct)!==JSON.stringify(record.destinations))throw Error('Direct/ToMany mismatch');
            }
        });
    }
    function properties(object,row){
        var map=object.properties;
        if(!map||typeof map!=='object'||!observational&&map.parent!==object)throw Error('Original complete SDK property map unavailable');
        if(observational)sameNative(map.parent,object,'property_map_host');
        function keys(){var result=[];for(var key in map)if(['parent','dump','toString'].indexOf(key)<0)result.push(key);
            if(result.length>1000)throw Error('Original property map exceeds1000');return result.sort();}
        function literal(value){
            if(observational&&typeof value==='string'){
                propertyText+=value.length;
                if(value.length>65536||propertyText>524288)throw Error('Native property text budget exceeded');
            }
            if(value===null||typeof value==='string'||typeof value==='boolean')return value;
            if(typeof value==='number'&&isFinite(value)&&!(value===0&&1/value===-Infinity))return value;
            throw Error('Unknown SDK property literal; no omission/default inference');}
        function observedLiteral(record,key,value){
            // Known literal text is retained BEFORE its size can refuse it.
            // Unknown SDK objects stay only in raw captures, never traversed
            // or silently JSON-coerced into a plausible literal value.
            if(observational&&typeof value==='string')record[key]=value;
            if(observational&&(value===undefined||typeof value==='object'&&value!==null||
                    typeof value==='number'&&(!isFinite(value)||value===0&&1/value===-Infinity))){
                record[key+'_observed_type']=typeof value;
                if(typeof value==='number')record[key+'_invalid_number']=value!==value?'nan':
                    value===0?'negative_zero':value>0?'positive_infinity':'negative_infinity';
            }
            return literal(value);
        }
        var names=keys();
        names.forEach(function(key){var descriptor=map[key],record={};row.properties[key]=record;
            if(observational&&++totalProperties>20000)throw Error('Native property entry budget exceeded');
            if(!descriptor||!observational&&descriptor.parent!==object||descriptor.name!==key)throw Error('Original SDK property descriptor differs');
            if(observational)sameNative(descriptor.parent,object,'property_descriptor_host');
            record.data_type=observedLiteral(record,'data_type',descriptor.dataType);
            if(observational){
                identity(activeEvidence);var value=descriptor.defaultValue;identity(activeEvidence);
                record.default_value_type=typeof value;
                if(value===undefined)activeEvidence.unavailable_default_observations++;
                else record.default_value=observedLiteral(record,'default_value',value);
            }else record.default_value=literal(descriptor.defaultValue);
            record.value=observedLiteral(record,'value',descriptor.value);record.direct=observedLiteral(record,'direct',object[key]);
            if(record.value!==record.direct)throw Error('Direct/typed SDK property value differs');});
        if(JSON.stringify(names)!==JSON.stringify(keys()))throw Error('SDK property declarations changed during read');
        if(observational)sameNative(map.parent,object,'property_map_host_after');
    }
    function read(){
        if(failed)throw Error('Failed original support reader cannot continue');
        if(observational&&reading){
            var reentry=Error('Native observation cannot reenter');failed=true;rawErrors.push(reentry);
            if(activeEvidence)activeEvidence.problems.push(String(reentry));throw reentry;
        }
        var result={schema:profile==='playlist'?4:profile==='container'?3:2,mode:'readonly-test-event-support',complete:false,coverage:names.slice(),passes:[],
            identity_observations:[],problems:[],writes_performed:false,causal_creation_verified:false,
            whole_project_census_verified:false,native_authoring_qualified:false};
        var capture={evidence:result,objects:[],raw_passes:[],raw_destinations:[]};captures.push(capture);
        if(observational){
            result.schema=5;result.mode='readonly-native-event-support';result.identity_policy='native_observation_v1';
            result.reference_observations=[];result.write_hash=null;
            result.identity_observation_encoding='rle-v1';result.identity_observation_count=0;
            result.terminal_objects=[];
            result.native_qualified=false;result.public_execution_qualified=false;
            result.release_authorized=false;result.rollback_authorized=false;
            result.default_metadata_complete=false;result.unavailable_default_observations=0;
            propertyText=0;totalProperties=0;activeEvidence=result;reading=true;
        }
        try{
            identity(result);var documents=0,first=Object.create(null);
            for(var pass=0;pass<2;pass++){
                var current={documents:Object.create(null),objects:[]},raw=[],seen=Object.create(null);
                result.passes.push(current);capture.raw_passes.push(raw);
                names.forEach(function(name){identity(result);var pin=pins[name],text=pin.document.call(pin.model);
                    current.documents[name]=text;
                    if(typeof text!=='string'||!text)throw Error('Model document unavailable');
                    documents+=text.length;if(text.length>65536||documents>524288)throw Error('Existing document budget exceeded');
                    identity(result);var objects=array(pin.find.call(pin.model,{includeDerivedTypes:false}));
                    if(current.objects.length+objects.length>10000)throw Error('Complete covered census exceeds10000');
                    for(var i=0;i<objects.length;i++){
                        var object=objects[i];raw.push(object);var row=observedIdentifier(object);row.relationships=Object.create(null);row.properties=Object.create(null);current.objects.push(row);
                        if(row.entity!==name||seen[row.id])throw Error('Wrong/duplicate/replaced raw covered object');
                        if(observational)lookupObserved(object,row,'census_lookup');
                        else if(lookup.call(project,row.id)!==object)throw Error('Wrong/duplicate/replaced raw covered object');
                        seen[row.id]=object;
                        if(pass===0)first[row.id]=object;
                        else if(observational)sameNative(first[row.id],object,'between_passes');
                        else if(first[row.id]!==object)throw Error('Raw wrapper changed between passes');
                        if(row.isValid){properties(object,row);relationships(object,row,capture.raw_destinations);}
                        identity(result);if(JSON.stringify(observedIdentifier(object))!==JSON.stringify({id:row.id,entity:row.entity,isValid:row.isValid}))
                            throw Error('Original object changed during read');
                    }
                    identity(result);
                });
                current.objects.sort(function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;});identity(result);
                if(pass===1&&JSON.stringify(result.passes[0])!==JSON.stringify(current))throw Error('Complete covered schema/topology changed');
            }
            identity(result);
            // Owning probes may change SDK objects. Re-read original references
            // and every covered relationship AFTER the last identity guard.
            if(observational)terminalObservation=true;
            var finalRows=[];capture.final_rows=finalRows;
            if(observational)result.terminal_objects=finalRows;
            capture.raw_passes[1].forEach(function(object){var row=observedIdentifier(object);row.relationships=Object.create(null);row.properties=Object.create(null);
                finalRows.push(row);
                if(observational){sameNative(first[row.id],object,'final_pass');lookupObserved(object,row,'final_lookup');}
                else if(first[row.id]!==object||lookup.call(project,row.id)!==object)throw Error('Original raw pin changed at final handoff');
                if(row.isValid){properties(object,row);relationships(object,row,capture.raw_destinations);}
                if(observational)identity(result);});
            finalRows.sort(function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;});
            if(JSON.stringify(finalRows)!==JSON.stringify(result.passes[1].objects))throw Error('Original relationships changed at final handoff');
            capture.objects=capture.raw_passes[1].slice();
            if(observational)result.default_metadata_complete=result.unavailable_default_observations===0;
            result.complete=true;return capture;
        }catch(error){failed=true;rawErrors.push(error);result.problems.push(String(error));throw error;}
        finally{if(observational){reading=false;terminalObservation=false;activeEvidence=null;}}
    }
    if(observational)return {readObservation:read,rawCaptures:captures,rawErrors:rawErrors};
    return {readCovered:read,lookupOriginal:function(id){if(failed)throw Error('Failed original reader cannot continue');
        return lookup.call(project,id);},rawCaptures:captures,rawErrors:rawErrors};
}

/* Observation DATA has no raw creator ABI, writable hash or ownership grant.
 * Existing factories keep the default strict-reference path unchanged. */
function createEventSupportObservationReader(studio,requireAuthority,profile){
    return createEventSupportReader(studio,requireAuthority,profile,'native_observation_v1');
}
