/* Private original-session recovery. Never registered as an MCP/Bridge method.
 * Only the fixed creator supplies raw SDK references and its acknowledged seal.
 * The trusted host still owes Token/lease/source, full external consumers and
 * Metadata fences. A successful local cleanup is NOT authoring qualification.
 */
function createParameterOwnedRecovery(owner, host) {
    "use strict";
    var project=owner.project,workspace=project.workspace,model=project.model;
    var lookup=project.lookup,remove=project.deleteObject,read=readParameterState;
    var permission=host.requireRecoveryPermission,scope=host.verifyRecoveryScope,receipt=host.verifyRecoveryReceipt;
    var journal=[],proofs=[],ack=0,pending=null,busy=false,failed=false,finished=false,finalPrepared=false;
    var phase="recovery_preflight",error=null,wrote=false,uncertain=false,deleted=[],expected=copy(owner.seal);
    var pins=[],types=["GameParameter","MasterParameterPresetFolder","ParameterPreset","ParameterPresetFolder"];
    function fail(message){throw Error(message);}
    function copy(value){return owner.copy(value);}
    function equal(a,b){return owner.same(a,b);}
    if(typeof permission!=="function"||typeof scope!=="function"||typeof receipt!=="function"||typeof remove!=="function")
        fail("Original recovery permission, scope, receipt and SDK APIs required");
    types.forEach(function(name){var type=model[name];pins.push({name:name,type:type,find:type.findInstances,document:type.document});});
    function apiIdentity(){
        if(studio.project!==project||project.workspace!==workspace||project.model!==model||project.lookup!==lookup||
                project.deleteObject!==remove||readParameterState!==read||host.requireRecoveryPermission!==permission||
                host.verifyRecoveryScope!==scope||host.verifyRecoveryReceipt!==receipt)
            fail("Original recovery project/host/API changed");
        pins.forEach(function(pin){if(model[pin.name]!==pin.type||pin.type.findInstances!==pin.find||pin.type.document!==pin.document)
            fail("Original recovery descriptor/census API changed");});
        if(failed)fail("Recovery callback reentered the session");
    }
    function guard(){
        apiIdentity();owner.verify();apiIdentity();
        if(permission.call(host,copy(owner.contract),phase)!==true)fail("Original recovery permission refused");
        apiIdentity();
        if(scope.call(host,copy(owner.contract),phase,copy(expected))!==true)fail("Complete external consumer/Metadata recovery scope refused");
        apiIdentity();owner.verify();apiIdentity();
        if(permission.call(host,copy(owner.contract),phase)!==true)fail("Recovery permission revoked during scope verification");
        apiIdentity();
    }
    function readCurrent(){
        apiIdentity();var value=owner.readState();apiIdentity();
        if(!equal(value,expected)){
            retain("unexpected_state",{state:value});retain("expected_state",{state:expected});
            fail("Sealed recovery state changed; user/shared/unknown data retained");
        }
        // Raw wrapper identity is deliberately stricter than GUID equality.
        // Never resolve a replacement object and adopt it for deletion.
        [owner.preset,owner.parameter].forEach(function(object){
            if(deleted.indexOf(object.id.toLowerCase())<0&&
                    (object.isValid!==true||lookup.call(project,object.id)!==object))fail("Original owned SDK reference changed");
        });
        apiIdentity();return value;
    }
    function retain(kind,data){
        if(journal.length>=32)fail("Recovery journal record budget exceeded");
        journal.push(copy({sequence:journal.length,phase:phase,kind:kind,data:data}));
    }
    function drained(){if(ack!==journal.length)fail("Every recovery record requires a durable ACK");}
    function receipts(){
        drained();
        for(var i=0;i<ack;i++){
            if(receipt.call(host,copy(owner.contract),copy(journal[i]),copy(proofs[i]),"write_boundary")!==true)
                fail("Original recovery receipt changed after ACK");
            apiIdentity();
        }
    }
    function result(){return {ok:finished&&!failed,phase:phase,error:error,journal:copyJournal(),
        acknowledged:ack,confirmed_deleted:deleted.slice(),writes_may_have_applied:wrote,state_uncertain:uncertain,
        sealed_parameter_state_restored:finished&&!failed,metadata_restored:false,complete_physical_sdk_closure:false,
        rollback_authorized:false,authoring_authorized:false,native_qualified:false,release_authorized:false};}
    function copyJournal(){return journal.map(function(row){return copy(row);});}
    function run(call){return function(){
        if(failed||finished)fail("Recovery session is terminal; replay forbidden");
        if(busy){failed=true;error="Recovery session cannot reenter";if(wrote)uncertain=true;fail(error);}
        busy=true;
        try{return call.apply(null,arguments);}catch(caught){
            failed=true;error=caught&&typeof caught.message==="string"?caught.message:"Recovery failed";
            if(caught&&caught.recovery_observation){try{retain("incomplete_state",{state:caught.recovery_observation});}catch(ignored){}}
            // An entered SDK call with no proven readback remains uncertain.
            // Full journal stays available without running another mutation.
            try{retain("failure",{error:error,writes_may_have_applied:wrote,state_uncertain:uncertain});}catch(ignored){}
            throw caught;
        }finally{busy=false;}
    };}
    function row(id){var rows=expected.objects.filter(function(item){return item.id===id;});
        if(rows.length!==1)fail("Exactly one sealed owned descriptor required");return rows[0];}
    var presetId=owner.preset.id.toLowerCase(),parameterId=owner.parameter.id.toLowerCase();
    function checkPairLinks(){
        var allowed={ParameterPreset:{folder:owner.parentId,parameter:parameterId},GameParameter:{presetOwner:presetId}};
        [row(presetId),row(parameterId)].forEach(function(object){
            Object.keys(object.relationships).forEach(function(name){var link=object.relationships[name],target=allowed[object.entity][name];
                if(link.destinations.length&&(target===undefined||link.cardinality!=="ToOne"||link.destinations.length!==1||
                        link.destinations[0].id!==target))fail("Owned pair has an unproved shared relationship");
            });
        });
        expected.objects.forEach(function(object){if(object.id===presetId||object.id===parameterId)return;
            Object.keys(object.relationships).forEach(function(name){var link=object.relationships[name];
                link.destinations.forEach(function(target){if(target.id===presetId||target.id===parameterId){
                    if(object.id!==owner.parentId||name!=="items"||link.cardinality!=="ToMany"||target.id!==presetId)
                        fail("Another parameter object consumes the owned pair");
                }});
            });
        });
    }
    function afterPreset(cascade){
        var next=copy(expected);
        next.objects=next.objects.filter(function(object){return object.id!==presetId&&(!cascade||object.id!==parameterId);});
        next.objects.forEach(function(object){
            if(object.id===owner.parentId){var link=object.relationships.items;
                link.destinations=link.destinations.filter(function(item){return item.id!==presetId;});
                link.direct=link.direct.filter(function(item){return item.id!==presetId;});
            }
            if(object.id===parameterId){object.relationships.presetOwner.destinations=[];object.relationships.presetOwner.direct=null;}
        });return next;
    }
    function absent(object){
        var found=lookup.call(project,object.id);
        // Only explicit null/undefined, or the SAME invalid raw tombstone.
        return found===null||found===undefined||found===object&&found.isValid===false;
    }
    var api={inspect:function(){return result();}};
    api.abort=run(function(reason){
        if(typeof reason!=="string"||!reason||reason.length>2048)fail("Bounded recovery abort reason required");
        fail("Original host stopped recovery: "+reason);
    });
    api.prepare=run(function(){
        drained();if(pending!==null||finalPrepared)fail("Prepared recovery stage cannot be replaced");
        phase=deleted.length?"delete_definition":"delete_preset";guard();receipts();readCurrent();
        if(deleted.length===0)checkPairLinks();
        var target=deleted.length===0?owner.preset:deleted.indexOf(parameterId)<0?owner.parameter:null;
        if(target===null){phase="recovery_final";retain("state_restored",{state:expected});finalPrepared=true;return {state:"final_pending"};}
        pending=target;retain("before_delete",{id:target.id.toLowerCase(),entity:target.entity,state:expected});
        return {state:"prepared",id:target.id.toLowerCase(),entity:target.entity};
    });
    api.nextRecord=run(function(){guard();return ack<journal.length?copy(journal[ack]):null;});
    api.acknowledge=run(function(proof){
        if(ack>=journal.length)fail("No original recovery record pending");guard();var value=copy(proof);
        if(receipt.call(host,copy(owner.contract),copy(journal[ack]),copy(value),"accept")!==true)
            fail("Original durable recovery receipt refused");
        apiIdentity();proofs.push(value);ack++;return {accepted:true};
    });
    api.deletePrepared=run(function(){
        drained();if(pending===null)fail("Exactly one prepared original deletion required");
        guard();receipts();guard();
        // No external callbacks after this final descriptor/reference read.
        readCurrent();var target=pending;pending=null;wrote=true;uncertain=true;
        retain("delete_entered",{id:target.id.toLowerCase(),entity:target.entity});
        var returned=remove.call(project,target);retain("delete_returned",{id:target.id.toLowerCase(),returned_true:returned===true});
        apiIdentity();if(returned!==true)fail("SDK deletion did not explicitly return true");
        if(!absent(target))fail("Deleted original object still resolves");
        var next;
        if(target===owner.preset){
            var cascade=absent(owner.parameter);next=afterPreset(cascade);
            deleted.push(presetId);if(cascade)deleted.push(parameterId);
        }else{next=copy(expected);next.objects=next.objects.filter(function(object){return object.id!==parameterId;});deleted.push(parameterId);}
        var actual=owner.readState();apiIdentity();
        retain("delete_readback",{state:actual});retain("expected_readback",{state:next});
        if(!equal(actual,next))fail("SDK deletion affected unexpected objects/properties/relationships");
        expected=next;uncertain=false;return {state:"observed",confirmed_deleted:deleted.slice()};
    });
    api.finish=run(function(){
        drained();if(pending!==null||deleted.indexOf(presetId)<0||deleted.indexOf(parameterId)<0||
                !journal.length||journal[journal.length-1].kind!=="state_restored")fail("Complete acknowledged recovery terminal required");
        phase="recovery_final";guard();receipts();guard();readCurrent();
        if(!absent(owner.preset)||!absent(owner.parameter))fail("Original owned object reappeared");
        finished=true;return result();
    });
    return api;
}
