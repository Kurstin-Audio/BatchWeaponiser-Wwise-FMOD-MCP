/* Private fixed SDK primitive. NOT installed, registered, or a write grant.
 * The original host must bind the validated contract to source/Token/lease/
 * Metadata and durably persist EVERY record before returning true. Never pass
 * caller/model callbacks. No deletion in this creator. Optional original-session
 * recovery is a separate fixed kernel with full host consumer/Metadata gates.
 */
function createParameterDefinitionRuntime(suppliedContract, host) {
    "use strict";
    var LIMIT=2*1024*1024, used=false, project=null, workspace=null, model=null;
    var add=null, lookup=null, reader=readParameterNamespace, censusMethod=null;
    var contract, intent, baseline, parameter=null, preset=null, before=null, latest=null;
    var phase="contract", started=false, journal=[], observations=[], returned=null;
    var persistedObservations=0, persistenceFailed=false;
    var deferred=host&&host.mode==="deferred_parameter_ack_v1",ackCursor=0,deferredFault=false;
    var permissionMethod=host&&host.requirePermission,receiptMethod=host&&host.verifyReceipt;
    var recoveryEnabled=host&&host.enableOwnedRecovery===true,recoveryPins=null,recoverySeal=null,recoveryTaken=false;
    var recoveryFactory=recoveryEnabled&&typeof createParameterOwnedRecovery==="function"?createParameterOwnedRecovery:null;
    var recoveryReader=recoveryEnabled&&typeof readParameterState==="function"?readParameterState:null;
    var recoveryProfile=recoveryEnabled&&typeof readParameterDescriptorProfile==="function"?readParameterDescriptorProfile:null;
    var GUID=/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/;
    function fail(message){throw Error(message);}
    function clone(value){
        var count=0;
        function literal(item,depth){
            if(++count>500000||depth>64)fail("Parameter runtime data traversal budget exceeded");
            if(item===null||typeof item==="string"||typeof item==="boolean"||typeof item==="number"&&isFinite(item))return;
            if(!item||typeof item!=="object")fail("Finite literal parameter runtime data required");
            var array=Array.isArray(item),proto=Object.getPrototypeOf(item);
            if(!array&&proto!==Object.prototype&&proto!==null)fail("Foreign parameter runtime data refused");
            var keys=Object.keys(item);
            if(array&&(item.length>10000||keys.length!==item.length))fail("Dense bounded parameter data required");
            keys.forEach(function(key){
                var descriptor=Object.getOwnPropertyDescriptor(item,key);
                if(!descriptor||!Object.prototype.hasOwnProperty.call(descriptor,"value"))fail("Parameter data accessor refused");
                literal(descriptor.value,depth+1);
            });
        }
        literal(value,0);var text=JSON.stringify(value);
        // ensure_ascii escapes are also a conservative UTF-8 byte bound.
        var escaped=text.replace(/[^\x00-\x7f]/g,function(c){return "\\u"+("0000"+c.charCodeAt(0).toString(16)).slice(-4);});
        if(escaped.length>LIMIT)fail("Parameter runtime data byte budget exceeded");
        return JSON.parse(text);
    }
    function canonical(value){
        if(value===null||typeof value!=="object")return JSON.stringify(value);
        if(Array.isArray(value))return "["+value.map(canonical).join(",")+"]";
        return "{"+Object.keys(value).sort().map(function(key){return JSON.stringify(key)+":"+canonical(value[key]);}).join(",")+"}";
    }
    function same(a,b){return canonical(a)===canonical(b);}
    function pinRecovery(){
        if(!recoveryEnabled)return;
        if(!deferred||!recoveryFactory||!recoveryReader||!recoveryProfile||typeof project.deleteObject!=="function"||
                typeof host.requireRecoveryPermission!=="function"||typeof host.verifyRecoveryScope!=="function"||
                typeof host.verifyRecoveryReceipt!=="function")fail("Fixed original-session recovery host/source required");
        recoveryPins={remove:project.deleteObject,permission:host.requireRecoveryPermission,scope:host.verifyRecoveryScope,
            receipt:host.verifyRecoveryReceipt,types:[]};
        ["GameParameter","MasterParameterPresetFolder","ParameterPreset","ParameterPresetFolder"].forEach(function(name){
            var type=model[name];if(!type||typeof type.document!=="function"||typeof type.findInstances!=="function")
                fail("Complete fixed recovery model APIs required before creation");
            recoveryPins.types.push({name:name,type:type,document:type.document,find:type.findInstances});
        });
    }
    function recoveryIdentity(){
        if(!recoveryPins||createParameterOwnedRecovery!==recoveryFactory||readParameterState!==recoveryReader||
                readParameterDescriptorProfile!==recoveryProfile||project.deleteObject!==recoveryPins.remove||
                host.requireRecoveryPermission!==recoveryPins.permission||host.verifyRecoveryScope!==recoveryPins.scope||
                host.verifyRecoveryReceipt!==recoveryPins.receipt)fail("Original recovery host/source/API changed");
        recoveryPins.types.forEach(function(pin){if(model[pin.name]!==pin.type||pin.type.document!==pin.document||pin.type.findInstances!==pin.find)
            fail("Original recovery model API changed");});
    }
    function recoveryState(){
        recoveryIdentity();var raw=recoveryReader(baseline.project_identity);recoveryIdentity();
        if(raw.complete!==true||raw.truncated!==false||raw.problems.length||!raw.default_metadata_complete||
                raw.passes.length!==3||!same(raw.passes[0],raw.passes[1])||!same(raw.passes[1],raw.passes[2])||
                !same(raw.objects,raw.passes[2].objects)||!raw.identities.length){
            var error=Error("Complete fixed recovery state required");error.recovery_observation=clone(raw);throw error;
        }
        return clone({objects:raw.objects,documents:raw.passes[2].documents,build:raw.identities[0].build});
    }
    function guid(object,entity){
        if(!object||object.isValid!==true||typeof object.entity!=="string"||entity&&object.entity!==entity||
                typeof object.id!=="string"||!GUID.test(object.id.toLowerCase()))fail("Exact live parameter object required");
        return object.id.toLowerCase();
    }
    function check(){
        if(deferredFault)fail("Parameter session guard was reentered");
        if(host.requirePermission!==permissionMethod||deferred&&host.verifyReceipt!==receiptMethod)
            fail("Original parameter host methods changed");
        if(permissionMethod.call(host,contract,phase)!==true)fail("Parameter creation permission refused");
        if(deferredFault)fail("Parameter session guard was reentered");
        if(host.requirePermission!==permissionMethod||deferred&&host.verifyReceipt!==receiptMethod)
            fail("Original parameter host methods changed after guard");
        if(project&&(studio.project!==project||project.workspace!==workspace||project.model!==model||
                workspace.addGameParameter!==add||project.lookup!==lookup||model.GameParameter.findInstances!==censusMethod||
                readParameterNamespace!==reader))fail("Original parameter project/API changed");
        var p=studio.project;
        if(typeof p.filePath!=="string"||p.filePath!==baseline.project_identity.project_path||
                guid(p.workspace)!==baseline.project_identity.workspace_id)fail("Parameter project/workspace changed");
    }
    function persist(kind,data){
        try{
            var row=clone({sequence:journal.length,phase:phase,kind:kind,data:data});
            journal.push(row);
            if(!deferred&&host.persist(clone(row))!==true)fail("Durable parameter journal acknowledgement required");
        }catch(error){persistenceFailed=true;throw error;}
    }
    function persistObservation(record,index){
        // Keep the original per-record byte limit. A large observation is a
        // header, bounded row blocks, then a terminal marker; an acknowledged
        // prefix must NEVER be confused with a complete observation. The host
        // owns durable receipts/hashes; these indices alone are not authority.
        var namespace={},raw=record.namespace,partial=raw.partial_observations;
        Object.keys(raw).forEach(function(key){
            if(key!=="nodes"&&key!=="partial_observations")namespace[key]=raw[key];
        });
        var counts={nodes:raw.nodes.length,partial_observations:partial.map(function(rows){return rows.length;}),
            definitions:record.definitions===null?null:record.definitions.length};
        persist("observation_begin",{observation:index,namespace:namespace,counts:counts,problem:record.problem||null});
        function blocks(field,rows,partialIndex){
            for(var offset=0;offset<rows.length;offset+=32){
                persist("observation_rows",{observation:index,field:field,partial_index:partialIndex,
                    offset:offset,rows:rows.slice(offset,offset+32)});
            }
        }
        blocks("nodes",raw.nodes,null);
        partial.forEach(function(rows,partialIndex){blocks("partial_observations",rows,partialIndex);});
        if(record.definitions!==null)blocks("definitions",record.definitions,null);
        persist("observation_end",{observation:index,counts:counts});
        if(!deferred)persistedObservations++;
    }
    function observe(expected){
        check();var report=reader(10000),retain=expected===undefined;
        var record={phase:phase,namespace:clone(report),definitions:null};
        try{
        if(!report.complete||report.truncated!==false||!report.consistency_checked||report.problems.length||
                report.project_path!==baseline.project_identity.project_path||report.workspace_id!==baseline.project_identity.workspace_id)
            fail("Complete stable parameter namespace observation required");
        var all=censusMethod.call(model.GameParameter,{includeDerivedTypes:true});
        if(!all||typeof all.length!=="number"||all.length<0||Math.floor(all.length)!==all.length||all.length>10000)
            fail("Complete GameParameter identity census required");
        var definitions=[],seen={};record.definitions=definitions;
        for(var i=0;i<all.length;i++){
            var object=all[i],id=guid(object,"GameParameter");
            if(seen[id])fail("Duplicate physical GameParameter GUID");seen[id]=true;
            definitions.push(clone({id:id,preset_owner:object.presetOwner===null||object.presetOwner===undefined?null:guid(object.presetOwner,"ParameterPreset"),
                parameter_type:object.parameterType,is_global:object.isGlobal,minimum:object.minimum,maximum:object.maximum,
                initial_value:object.initialValue,enumeration_labels:object.enumerationLabels===undefined?null:object.enumerationLabels}));
        }
        definitions.sort(function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;});check();
        var snapshot={nodes:clone(report.nodes),definitions:clone(definitions)};
        // Re-read AFTER durable acknowledgement, with no subsequent persist
        // callback before dispatch. Equal data already has a complete record;
        // differing/failed reads retain their full diagnostic observation.
        if(expected!==undefined&&!same(snapshot,expected))fail("Parameter state changed after durable observation acknowledgement");
        return snapshot;
        }catch(error){
            retain=true;
            record.problem=error&&typeof error.message==="string"?error.message:"Parameter observation failed";
            throw error;
        }finally{
            if(retain){observations.push(record);persistObservation(record,observations.length-1);}
        }
    }
    function node(id,snapshot){var found=snapshot.nodes.filter(function(row){return row.id===id;});if(found.length!==1)fail("Exact namespace object absent");return found[0];}
    function pair(snapshot,final){
        var parameterId=guid(parameter,"GameParameter"),presetId=guid(preset,"ParameterPreset");
        if(parameterId===presetId||guid(parameter.presetOwner,"ParameterPreset")!==presetId||
                guid(preset.parameter,"GameParameter")!==parameterId)fail("Returned parameter pair ownership differs");
        var expectedDefinitions=before.definitions.map(function(row){return row.id;});
        if(expectedDefinitions.indexOf(parameterId)>=0||before.nodes.some(function(row){return row.id===presetId||row.id===parameterId;})||
                before.definitions.some(function(row){return row.id===presetId;}))fail("SDK returned an existing parameter identity");
        if(snapshot.nodes.length!==before.nodes.length+1||snapshot.definitions.length!==before.definitions.length+1)
            fail("Unexpected parameter SDK object allocation/removal");
        before.nodes.forEach(function(row){if(!same(row,node(row.id,snapshot)))fail("Existing parameter namespace changed");});
        before.definitions.forEach(function(row){
            var matches=snapshot.definitions.filter(function(current){return row.id===current.id;});
            if(matches.length!==1||!same(row,matches[0]))fail("Existing physical parameter definition changed");
        });
        var created=node(presetId,snapshot);
        if(created.entity!=="ParameterPreset"||created.parameter_id!==parameterId||created.name!==intent.name)
            fail("Created parameter pair differs from intent");
        var desired=intent.definition,actual=created.definition;
        if(actual.parameter_type!==desired.parameter_type||actual.minimum!==desired.minimum||actual.maximum!==desired.maximum||
                !same(actual.enumeration_labels,desired.enumeration_labels))fail("SDK parameter definition differs from request");
        if(final&&(created.parent_id!==intent.parent_ref||created.path!==intent.parameter_path||!same(actual,desired)))
            fail("Final exact parameter definition/path differs");
        return created;
    }
    function mutate(name,data,call){
        phase=name;check();persist("before_mutation",data);check();
        var immediate=observe();
        if(!same(immediate,latest))fail("Parameter state changed immediately before SDK mutation");
        if(parameter&&preset)pair(immediate,false);
        observe(immediate);
        started=true;call();persist("after_mutation",data);check();
    }
    function report(ok,error){
        // These are exclusively owned JSON records already cloned/validated at
        // capture. Do not reserialize the entire history under one RECORD's
        // limit and thereby lose all evidence after an SDK write. The original
        // host still owes bounded durable/chunked report publication; this is
        // not a directly dispatched wire method.
        return {ok:ok,phase:phase,error:error,contract_sha256:contract.contract_sha256,
            journal:journal,observations:observations,created:parameter&&preset?[
                {id:guid(parameter,"GameParameter"),entity:"GameParameter"},{id:guid(preset,"ParameterPreset"),entity:"ParameterPreset"}]:[],
            returned_identity:returned,
            observation_persistence:{complete:!persistenceFailed&&persistedObservations===observations.length,
                captured:observations.length,acknowledged:persistedObservations,acknowledgement_failed:persistenceFailed},
            writes_may_have_applied:started,state_uncertain:started&&!ok,namespace_state_verified:ok,
            rollback_performed:false,rollback_authorized:false,complete_physical_sdk_closure:false,
            wire_dispatch_qualified:false,metadata_delta_qualified:false,authoring_authorized:false,native_qualified:false,release_authorized:false};
    }
    contract=clone(suppliedContract);intent=contract.intent;baseline=contract.baseline;
    if(!host||typeof host.requirePermission!=="function"||
            (deferred?typeof host.verifyReceipt!=="function":typeof host.persist!=="function")||
            contract.schema!=="private_parameter_definition_creation_contract_v1"||
            !/^[0-9a-f]{64}$/.test(contract.contract_sha256)||!intent||!baseline||
            ["UserContinuous","UserDiscrete","UserEnumeration"].indexOf(intent.definition.parameter_type)<0)
        fail("Validated private parameter contract and original permission/journal host required");
    if(deferred)return session();
    function session(){
        var cursor=0,state="new",pending=null,sessionFailed=false,finished=false,busy=false;
        var parent=null,definition=null,failureResult=null,acceptedReceipts=[];
        function failed(error){
            sessionFailed=true;
            var message=error&&typeof error.message==="string"?error.message:"Parameter session failed",failedPhase=phase;
            try{phase="failure_observation";observe();}catch(observationError){
                observations.push({phase:phase,problem:observationError&&typeof observationError.message==="string"?
                    observationError.message:"Observation unavailable"});
            }
            phase=failedPhase;
            try{persist("failure",{phase:failedPhase,error:message});}catch(persistError){persistenceFailed=true;}
            try{failureResult=report(false,message);}catch(reportError){parameter=null;preset=null;failureResult=report(false,message);}
            state="failed";
        }
        function run(call){return function(){
            if(sessionFailed||finished)fail("Parameter session is terminal; replay forbidden");
            if(busy){sessionFailed=true;deferredFault=true;fail("Parameter session cannot reenter");}
            busy=true;
            try{var value=call.apply(null,arguments);if(sessionFailed)fail("Parameter session failed during callback");return value;}
            catch(error){failed(error);throw error;}finally{busy=false;}
        };}
        function drained(){if(ackCursor!==journal.length)fail("Every original parameter record needs a verified ACK");}
        function verifyAcknowledged(){
            drained();check();
            // ACK is not a cache of receipt validity. A deleted/changed durable
            // record must revoke continuation, even if accepted earlier.
            try{
                for(var i=0;i<ackCursor;i++){
                    if(receiptMethod.call(host,contract,clone(journal[i]),clone(acceptedReceipts[i]),"write_boundary")!==true)
                        fail("Original parameter receipt changed after ACK");
                    check();
                }
            }catch(error){persistenceFailed=true;throw error;}
        }
        function initialize(){
            phase="preflight";check();project=studio.project;workspace=project.workspace;model=project.model;
            add=workspace.addGameParameter;lookup=project.lookup;censusMethod=model.GameParameter.findInstances;
            if(typeof add!=="function"||typeof lookup!=="function"||typeof censusMethod!=="function")fail("Fixed parameter APIs unavailable");
            pinRecovery();
            before=observe();latest=before;
            if(!same(before.nodes,baseline.nodes))fail("Live parameter namespace CAS changed");
            parent=lookup.call(project,intent.parent_ref);var parentNode=node(intent.parent_ref,before);
            if(guid(parent)!==intent.parent_ref||["MasterParameterPresetFolder","ParameterPresetFolder"].indexOf(parent.entity)<0||
                    parentNode.path!==intent.parent_path||before.nodes.some(function(row){return row.path.toLowerCase()===intent.parameter_path.toLowerCase();}))
                fail("Exact parent/absent parameter target required");
            var kind=intent.definition.parameter_type,names={UserContinuous:"User",UserDiscrete:"UserDiscrete",UserEnumeration:"UserEnumeration"};
            var expected={UserContinuous:0,UserDiscrete:1,UserEnumeration:2},type=project.parameterType[names[kind]];
            if(type!==expected[kind]||intent.sdk_parameter_type!==names[kind])fail("Fixed SDK parameter enum differs");
            definition={name:intent.name,type:type,min:intent.definition.minimum,max:intent.definition.maximum};
            if(kind==="UserEnumeration")definition.enumerationLabels=clone(intent.definition.enumeration_labels);
            persist("baseline",{snapshot:before});cursor=1;state="observed";
        }
        function action(name,data,call,verify){
            phase=name;check();observe(latest);
            persist("before_mutation",data);var immediate=observe();
            if(!same(immediate,latest))fail("Parameter state changed immediately before prepared mutation");
            if(parameter&&preset)pair(immediate,false);
            pending={name:name,data:data,call:call,verify:verify,expected:immediate};state="prepared";
        }
        function snapshot(){return {state:state,phase:phase,pending_records:journal.length-ackCursor,
            next_sequence:ackCursor,prepared:pending!==null,writes_may_have_applied:started,
            state_uncertain:started&&!finished,authoring_authorized:false,native_qualified:false,release_authorized:false};}
        var api={inspect:function(){return failureResult||snapshot();}};
        api.prepare=run(function(){
            drained();check();
            if(state==="prepared"||state==="final_pending")fail("Prepared parameter stage cannot be replaced");
            if(cursor===0){initialize();return snapshot();}
            observe(latest);if(parameter&&preset)pair(latest,false);
            while(cursor<=4){
                if(cursor===1){
                    action("add_parameter",{definition:definition},function(){
                        parameter=add.call(workspace,clone(definition));returned={return_received:true,id:null,entity:null,is_valid:null};
                        if(parameter){
                            if(typeof parameter.id==="string")returned.id=parameter.id;
                            if(typeof parameter.entity==="string")returned.entity=parameter.entity;
                            if(typeof parameter.isValid==="boolean")returned.is_valid=parameter.isValid;
                        }
                    },function(){guid(parameter,"GameParameter");preset=parameter.presetOwner;guid(preset,"ParameterPreset");});
                    return snapshot();
                }
                if(cursor===2&&guid(preset.folder)!==intent.parent_ref){
                    action("place_preset",{id:guid(preset),field:"folder",before:guid(preset.folder),after:intent.parent_ref},
                        function(){preset.folder=parent;},function(){if(preset.folder!==parent)fail("Preset placement setter did not apply");});return snapshot();
                }
                if(cursor===3&&parameter.initialValue!==intent.definition.initial_value){
                    action("initial_value",{id:guid(parameter),field:"initialValue",before:parameter.initialValue,after:intent.definition.initial_value},
                        function(){parameter.initialValue=intent.definition.initial_value;},
                        function(){if(parameter.initialValue!==intent.definition.initial_value)fail("Parameter initial value setter did not apply");});return snapshot();
                }
                if(cursor===4&&parameter.isGlobal!==intent.definition.is_global){
                    action("is_global",{id:guid(parameter),field:"isGlobal",before:parameter.isGlobal,after:intent.definition.is_global},
                        function(){parameter.isGlobal=intent.definition.is_global;},
                        function(){if(parameter.isGlobal!==intent.definition.is_global)fail("Parameter global setter did not apply");});return snapshot();
                }
                cursor++;
            }
            phase="final_census";latest=observe();pair(latest,true);check();
            var verified={snapshot:latest};
            if(recoveryEnabled){recoverySeal=recoveryState();verified.recovery_state=recoverySeal;}
            persist("namespace_verified",verified);state="final_pending";return snapshot();
        });
        api.nextRecord=run(function(){check();return ackCursor<journal.length?clone(journal[ackCursor]):null;});
        api.acknowledge=run(function(receipt){
            if(ackCursor>=journal.length)fail("No pending original parameter ACK");
            check();var record=journal[ackCursor],proof=clone(receipt);
            try{
                if(receiptMethod.call(host,contract,clone(record),clone(proof),"accept")!==true)fail("Original durable parameter receipt refused");
                check();if(sessionFailed)fail("Parameter receipt callback reentered session");
            }catch(error){persistenceFailed=true;throw error;}
            if(record.kind==="observation_end")persistedObservations++;
            acceptedReceipts.push(proof);
            ackCursor++;return {accepted:true,sequence:record.sequence};
        });
        api.writePrepared=run(function(){
            drained();if(state!=="prepared"||pending===null)fail("One original prepared parameter write required");
            var selected=pending;pending=null;phase=selected.name;verifyAcknowledged();observe(selected.expected);
            if(parameter&&preset)pair(selected.expected,false);
            // Invalidate before entering SDK: thrown calls can never replay.
            state="writing";started=true;selected.call();persist("after_mutation",selected.data);check();selected.verify();
            if(cursor===1)phase="birth_census";
            latest=observe();pair(latest,false);cursor++;state="observed";return snapshot();
        });
        api.finish=run(function(){
            drained();if(state!=="final_pending"||pending!==null)fail("Complete final parameter ACKs required");
            phase="final_census";verifyAcknowledged();observe(latest);pair(latest,true);check();
            if(recoveryEnabled&&!same(recoveryState(),recoverySeal))fail("Recovery seal changed after final ACK");
            finished=true;state="complete";return report(true,null);
        });
        api.createOwnedRecovery=function(){
            // No JSON/GUID ownership adoption and no retry after a failed open.
            if(!recoveryEnabled||!finished||sessionFailed||busy||recoveryTaken||!recoverySeal)
                fail("One successful original creation session with recovery enabled required");
            recoveryTaken=true;phase="recovery_open";verifyAcknowledged();recoveryIdentity();
            if(!same(recoveryState(),recoverySeal)||lookup.call(project,parameter.id)!==parameter||
                    lookup.call(project,preset.id)!==preset)fail("Original recovery seal/reference changed");
            return recoveryFactory({project:project,contract:clone(contract),preset:preset,parameter:parameter,
                parentId:intent.parent_ref,seal:clone(recoverySeal),copy:clone,same:same,
                verify:function(){verifyAcknowledged();recoveryIdentity();},readState:recoveryState},host);
        };
        api.abort=run(function(reason){
            if(typeof reason!=="string"||!reason||reason.length>2048)fail("Bounded parameter abort reason required");
            fail("Original host stopped parameter session: "+reason);
        });
        return api;
    }
    return {execute:function(){
        if(used)fail("Parameter creation runtime is single use; SDK retry forbidden");used=true;
        try{
            phase="preflight";check();project=studio.project;workspace=project.workspace;model=project.model;
            add=workspace.addGameParameter;lookup=project.lookup;censusMethod=model.GameParameter.findInstances;
            if(typeof add!=="function"||typeof lookup!=="function"||typeof censusMethod!=="function")fail("Fixed parameter APIs unavailable");
            before=observe();latest=before;
            if(!same(before.nodes,baseline.nodes))fail("Live parameter namespace CAS changed");
            var parent=lookup.call(project,intent.parent_ref),parentNode=node(intent.parent_ref,before);
            if(guid(parent)!==intent.parent_ref||["MasterParameterPresetFolder","ParameterPresetFolder"].indexOf(parent.entity)<0||
                    parentNode.path!==intent.parent_path||before.nodes.some(function(row){return row.path.toLowerCase()===intent.parameter_path.toLowerCase();}))
                fail("Exact parent/absent parameter target required");
            var kind=intent.definition.parameter_type,names={UserContinuous:"User",UserDiscrete:"UserDiscrete",UserEnumeration:"UserEnumeration"};
            var expected={UserContinuous:0,UserDiscrete:1,UserEnumeration:2},type=project.parameterType[names[kind]];
            if(type!==expected[kind]||intent.sdk_parameter_type!==names[kind])fail("Fixed SDK parameter enum differs");
            var definition={name:intent.name,type:type,min:intent.definition.minimum,max:intent.definition.maximum};
            if(kind==="UserEnumeration")definition.enumerationLabels=clone(intent.definition.enumeration_labels);
            persist("baseline",{snapshot:before});
            mutate("add_parameter",{definition:definition},function(){
                parameter=add.call(workspace,clone(definition));returned={return_received:true,id:null,entity:null,is_valid:null};
                if(parameter){
                    // Record primitives even when a later validity/owner check
                    // fails; never stringify/coerce a foreign SDK return.
                    if(typeof parameter.id==="string")returned.id=parameter.id;
                    if(typeof parameter.entity==="string")returned.entity=parameter.entity;
                    if(typeof parameter.isValid==="boolean")returned.is_valid=parameter.isValid;
                }
            });
            guid(parameter,"GameParameter");preset=parameter.presetOwner;guid(preset,"ParameterPreset");
            phase="birth_census";latest=observe();pair(latest,false);
            // All setters target ONLY the pair just returned and independently
            // found absent from the full before parameter identity census.
            if(guid(preset.folder)!==intent.parent_ref){
                mutate("place_preset",{id:guid(preset),field:"folder",before:guid(preset.folder),after:intent.parent_ref},function(){preset.folder=parent;});
                latest=observe();pair(latest,false);
            }
            if(parameter.initialValue!==intent.definition.initial_value){
                mutate("initial_value",{id:guid(parameter),field:"initialValue",before:parameter.initialValue,after:intent.definition.initial_value},
                    function(){parameter.initialValue=intent.definition.initial_value;});latest=observe();pair(latest,false);
            }
            if(parameter.isGlobal!==intent.definition.is_global){
                mutate("is_global",{id:guid(parameter),field:"isGlobal",before:parameter.isGlobal,after:intent.definition.is_global},
                    function(){parameter.isGlobal=intent.definition.is_global;});latest=observe();pair(latest,false);
            }
            phase="final_census";latest=observe();pair(latest,true);check();
            persist("namespace_verified",{snapshot:latest});observe(latest);check();return report(true,null);
        }catch(error){
            var message=error&&typeof error.message==="string"?error.message:"Parameter SDK execution failed";
            var failedPhase=phase;
            try{phase="failure_observation";latest=observe();}catch(observationError){
                observations.push({phase:phase,problem:observationError&&typeof observationError.message==="string"?observationError.message:"Observation unavailable"});
            }
            phase=failedPhase;var result;
            // Invalid/stale returned objects must not hide the original error.
            try{result=report(false,message);}catch(reportError){parameter=null;preset=null;result=report(false,message);}
            try{persist("failure",{error:message,phase:failedPhase});result.journal=journal;}catch(persistError){
                result.journal=journal;result.persistence_problem="Final durable journal acknowledgement unavailable";
            }
            result.observation_persistence={complete:!persistenceFailed&&persistedObservations===observations.length,
                captured:observations.length,acknowledged:persistedObservations,acknowledgement_failed:persistenceFailed};
            return result;
        }
    }};
}
