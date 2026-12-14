/* Private fixed staged recovery session; NOT Bridge-exported/deployed.
 * DATA/ACK integrity is not authority. Python owns the real consumed Restore
 * Token, retained lease/pins, causal receipts, complete Metadata/file checks and
 * native termination. None are certified by this controller or its SDK model.
 */
function createOwnedAudioRecoverySession(host) {
    var state=null,started=false,busy=false,HASH=/^[0-9a-f]{64}$/;
    var KEYS=['plan_id','plan_hash','session_key','payload_sha256','original_execution_sha256',
        'authorization_scope_sha256','project_path','workspace_id'];
    var required=['identity','requirePermission','authenticateRecoveryPayload','authenticateOriginalReceipts',
        'requireOriginalAssetProtection','requireCompleteMetadataPrefix','readGraph','readCensus','lookup',
        'readAssetPath','deleteExact','recordPhase','authenticateReportAcknowledgement','authorizeClose'];
    function fail(s){throw Error(s);}
    required.forEach(function(k){if(!host || typeof host[k]!=='function')fail('Fixed recovery callback required: '+k);});
    function copy(value){var codec=createJsonReportStore({value:value});
        try{return JSON.parse(JSON.stringify(value));}finally{codec.discard();}}
    function canonical(value){
        if(Array.isArray(value))return '['+value.map(canonical).join(',')+']';
        if(value && typeof value==='object')return '{'+Object.keys(value).sort().map(function(k){
            return JSON.stringify(k)+':'+canonical(value[k]);}).join(',')+'}';
        return JSON.stringify(value);
    }
    function exact(value,keys){
        if(!value || typeof value!=='object' || Array.isArray(value) ||
                (Object.getPrototypeOf(value)!==Object.prototype && Object.getPrototypeOf(value)!==null) ||
                (typeof Object.getOwnPropertySymbols==='function' && Object.getOwnPropertySymbols(value).length) ||
                canonical(Object.getOwnPropertyNames(value).sort())!==canonical(keys.slice().sort()))fail('Unknown recovery fields');
        keys.forEach(function(k){var d=Object.getOwnPropertyDescriptor(value,k);
            if(!d || !d.enumerable || !Object.prototype.hasOwnProperty.call(d,'value'))fail('Non-data recovery field');});
    }
    function validateBinding(binding){
        exact(binding,KEYS);
        if(KEYS.some(function(k){return typeof binding[k]!=='string';}) || binding.plan_id!=='restore_owned_audio' ||
                ['plan_hash','session_key','payload_sha256','original_execution_sha256','authorization_scope_sha256'].some(function(k){
                    return !HASH.test(binding[k]);}) || !binding.project_path ||
                !/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/.test(binding.workspace_id))fail('Invalid fixed recovery binding');
    }
    function identity(binding){var value=host.identity();
        if(!value || value.project_path!==binding.project_path || value.workspace_id!==binding.workspace_id)
            fail('Recovery session project identity changed');}
    function authority(binding){identity(binding);
        if(host.requirePermission(copy(binding))!==true)fail('Recovery session authority denied or unknown');identity(binding);}
    function owned(binding){validateBinding(binding);
        if(!state || canonical(binding)!==canonical(state.binding))fail('Recovery session binding differs');identity(binding);return state;}
    function permission(binding){var current=owned(binding);
        if(current.phase!=='executing')fail('Recovery SDK authority outside bound transition');
        authority(binding);owned(binding);return true;}
    function call(binding,name,args){permission(binding);
        var result=host[name].apply(host,args.concat([copy(binding)]));permission(binding);return result;}
    function runtime(binding,data){
        exact(data,['original','entries','authorization_scope']);authority(binding);
        if(host.authenticateRecoveryPayload(copy(binding),copy(data))!==true)fail('Full original recovery payload is unauthenticated');
        authority(binding);
        if(!data.original || !data.original.graph || data.original.graph.project_path!==binding.project_path ||
                data.original.graph.workspace_id!==binding.workspace_id || !data.authorization_scope ||
                data.authorization_scope.project_path!==binding.project_path || data.authorization_scope.workspace_id!==binding.workspace_id)
            fail('Recovery payload project identity differs');
        return createOwnedAudioRecoveryRuntime(data.original,data.entries,data.authorization_scope,{
            identity:host.identity,
            requirePermission:function(){return permission(binding);},
            authenticateOriginalReceipts:function(entries){return call(binding,'authenticateOriginalReceipts',[entries]);},
            requireOriginalAssetProtection:function(){return call(binding,'requireOriginalAssetProtection',[]);},
            requireCompleteMetadataPrefix:function(step,expected){return call(binding,'requireCompleteMetadataPrefix',[step,expected]);},
            readGraph:function(roots){return call(binding,'readGraph',[roots]);},
            readCensus:function(){return call(binding,'readCensus',[]);},
            lookup:function(id){return call(binding,'lookup',[id]);},
            readAssetPath:function(object){return call(binding,'readAssetPath',[object]);},
            deleteExact:function(object){permission(binding);return host.deleteExact(object,copy(binding));},
            recordPhase:function(report){return call(binding,'recordPhase',[report]);}
        });
    }
    function errorEvidence(error){var result={name:'Error',message:'Unprintable recovery session error',unreadable_fields:{}};
        try{result.message=String(error);}catch(ignored){result.unreadable_fields.string=true;}
        ['name','message','code','fn','backtrace','detail','stack'].forEach(function(k){
            try{if(error!==null && error!==undefined && error[k]!==undefined)result[k]=copy(error[k]);}
            catch(ignored){result.unreadable_fields[k]=true;}});return result;}
    function snapshot(current){return {session_open:current.phase!=='closed',binding:copy(current.binding),phase:current.phase,
        runtime_stage:current.runtime_stage,next_index:current.next_index,vector_length:current.vector_length,
        sdk_dispatch_claimed:current.sdk_dispatch_claimed,transition_returned:current.returned,
        writes_may_have_applied:current.sdk_dispatch_claimed,
        state_uncertain:current.model_uncertain || (current.sdk_dispatch_claimed && current.phase==='execution_failed'),
        report_sequence:current.sequence,report_available:!!current.store,
        report_manifest:current.manifest?copy(current.manifest):null,report_served_bytes:current.served_bytes,
        report_acknowledgement:current.last_ack?copy(current.last_ack):null,error:current.error?copy(current.error):null,
        native_effects_qualified:false,filesystem_ownership_verified:false,metadata_delta_verified:false,
        full_recovery_complete:false,rollback_confirmed:false};}
    function phase(binding,operation,index){
        if(busy)fail('Recovery transition cannot be reentered');busy=true;
        try{var current=owned(binding);
        if(current.phase!=='ready' || current.store)fail('Previous recovery report must be fully acknowledged');
        if(operation==='start' && current.runtime_stage!=='unused')fail('Recovery start cannot be replayed');
        if(operation==='dispatch' || operation==='verify'){
            if(typeof index!=='number' || index%1!==0 || index!==current.next_index || index>=current.vector_length ||
                    current.runtime_stage!==(operation==='dispatch'?'ready':'awaiting_verification'))fail('Recovery phase/index differs');
        }
        if(operation==='finish' && (current.runtime_stage!=='ready' || current.next_index!==current.vector_length))
            fail('Complete recovery vector is not verified');
        authority(binding);current.phase='executing';current.returned=false;
        if(operation==='dispatch')current.sdk_dispatch_claimed=true;
        var failurePhase='runtime_transition';
        try{
            var value=operation==='start'?current.runtime.beginRecovery():operation==='dispatch'?current.runtime.dispatchNext(index):
                operation==='verify'?current.runtime.verifyNext(index):current.runtime.finishRecovery();
            current.returned=true;current.raw=value;
            failurePhase='runtime_result';current.model_uncertain=value.report.state_uncertain;
            current.runtime_stage=value.stage;current.next_index=value.next_index;current.vector_length=value.vector_length;
            // A lost/malformed result is never converted into an acknowledged
            // report or a closed session. The original owner must reconcile it.
            failurePhase='report_storage';var store=createJsonReportStore(value),manifest=store.manifest();
            current.sequence++;current.store=store;current.manifest=manifest;current.served={};current.served_bytes=0;
            current.raw=null;current.phase='report_pending';
        }catch(error){current.phase='execution_failed';current.error=errorEvidence(error);
            current.error.failure_phase=failurePhase;throw error;}
        return snapshot(current);
        }finally{busy=false;}
    }
    return {
        beginTransfer:function(binding,manifest){
            if(started || busy)fail('Recovery session cannot be reopened or adopted');
            validateBinding(binding);exact(manifest,['nonce','bytes','sha256']);
            if(manifest.sha256!==binding.payload_sha256)fail('Recovery DATA digest differs from bound full payload');
            binding=copy(binding);manifest=copy(manifest);busy=true;
            try{authority(binding);var receiver=createRecoveryJsonDataReceiver(manifest);identity(binding);
                state={binding:binding,receiver:receiver,transfer_manifest:manifest,runtime:null,runtime_stage:'unused',
                    next_index:0,vector_length:null,phase:'receiving',sequence:0,store:null,manifest:null,last_ack:null,
                    served:{},served_bytes:0,raw:null,sdk_dispatch_claimed:false,returned:false,model_uncertain:false,error:null};started=true;
            }finally{busy=false;}
            return {nonce:manifest.nonce,received:0,sha256:manifest.sha256};
        },
        transfer:function(binding,operation,chunk){
            if(busy)fail('Recovery DATA cannot be reentered');busy=true;
            try{var current=owned(binding);
            if(current.phase!=='receiving')fail('Recovery DATA transfer is terminal');
            try{authority(binding);
                if(operation==='append'){exact(chunk,['nonce','offset','hex']);var reply=current.receiver.append(chunk);
                    authority(binding);return reply;}
                if(operation!=='commit')fail('Unknown recovery DATA operation');exact(chunk,['nonce']);
                var data=current.receiver.commit(chunk),ready=runtime(current.binding,data);authority(binding);
                current.runtime=ready;current.vector_length=ready.inspectRecovery().vector_length;current.phase='ready';
                return {nonce:current.transfer_manifest.nonce,received:current.transfer_manifest.bytes,
                    sha256:current.transfer_manifest.sha256};
            }catch(error){current.phase='transfer_failed';current.error=errorEvidence(error);current.receiver.abort();throw error;}
            }finally{busy=false;}
        },
        start:function(binding){return phase(binding,'start');},
        dispatch:function(binding,index){return phase(binding,'dispatch',index);},
        verify:function(binding,index){return phase(binding,'verify',index);},
        finish:function(binding){return phase(binding,'finish');},
        inspect:function(binding){if(busy)fail('Recovery inspect cannot reenter a transition');busy=true;
            try{return snapshot(owned(binding));}finally{busy=false;}},
        readResult:function(binding,sequence,offset){if(busy)fail('Recovery report read cannot reenter');busy=true;
            try{var current=owned(binding);
            if(current.phase!=='report_pending' || !current.store || sequence!==current.sequence)
                fail('Bound recovery phase report unavailable');
            var chunk=current.store.read(offset);
            if(!current.served[String(offset)]){current.served[String(offset)]=true;current.served_bytes+=chunk.hex.length/2;}
            return chunk;}finally{busy=false;}
        },
        acknowledge:function(binding,ack){if(busy)fail('Recovery ACK cannot reenter');busy=true;
            try{var current=owned(binding);exact(ack,['report_sequence','report_sha256']);authority(binding);
            if(current.phase==='ready' && current.last_ack && canonical(ack)===canonical(current.last_ack))return snapshot(current);
            if(current.phase!=='report_pending' || !current.store || current.served_bytes!==current.manifest.bytes ||
                    ack.report_sequence!==current.sequence || ack.report_sha256!==current.manifest.sha256)
                fail('Complete recovery phase bytes/digest ACK required');
                if(host.authenticateReportAcknowledgement(copy(binding),copy(ack))!==true)fail('Recovery report ACK not durably authenticated');
                authority(binding);current.last_ack=copy(ack);current.store.discard();current.store=null;current.phase='ready';
            return snapshot(current);}finally{busy=false;}
        },
        close:function(binding,ack){if(busy)fail('Recovery close cannot reenter');busy=true;
            try{var current=owned(binding);exact(ack,['report_sequence','report_sha256']);
            var expected=current.sequence?current.last_ack:{report_sequence:0,report_sha256:null};
            if(!expected || canonical(ack)!==canonical(expected))fail('Exact recovery close ACK required');
            if(current.phase==='closed')return snapshot(current);
            if(current.store || ['executing','execution_failed','report_pending'].indexOf(current.phase)!==-1 ||
                    (current.sdk_dispatch_claimed && (current.runtime_stage!=='complete' || current.phase!=='ready')))
                fail('Pending/unknown/failed SDK recovery cannot be closed');
                authority(binding);
                if(host.authorizeClose(copy(binding),copy(ack))!==true)fail('Independent recovery close authority unavailable');
                authority(binding);current.receiver.abort();current.runtime=null;current.phase='closed';
            return snapshot(current);}finally{busy=false;}
        }
    };
}
