/* Fixed owned-input import session. Python owns authentication, the original
 * CREATE_NEW/Assets pins, Token, continuous lease and durable receipt chain.
 * This controller never certifies those facts or native asynchronous effects. */
function createOwnedAudioImportSession(host) {
    var state=null,started=false,HASH=/^[0-9a-f]{64}$/;
    function fail(s){throw Error(s);}
    ['identity','readGraph','readCensus','lookup','readAssetPath','importAudio',
        'requirePermission','assertOwnedInput'].forEach(function(k){
        if(!host || typeof host[k]!=='function')fail('Missing fixed owned-import host callback: '+k);
    });
    function copy(v){return JSON.parse(JSON.stringify(v));}
    function canonical(v){
        if(Array.isArray(v))return '['+v.map(canonical).join(',')+']';
        if(v && typeof v==='object')return '{'+Object.keys(v).sort().map(function(k){return JSON.stringify(k)+':'+canonical(v[k]);}).join(',')+'}';
        return JSON.stringify(v);
    }
    function exact(v,keys){if(!v || typeof v!=='object' || Array.isArray(v) ||
        (Object.getPrototypeOf(v)!==Object.prototype && Object.getPrototypeOf(v)!==null) ||
        (typeof Object.getOwnPropertySymbols==='function' && Object.getOwnPropertySymbols(v).length) ||
        canonical(Object.getOwnPropertyNames(v).sort())!==canonical(keys.slice().sort()))fail('Unknown owned-import fields');
        keys.forEach(function(k){var d=Object.getOwnPropertyDescriptor(v,k);
            if(!d || !d.enumerable || !Object.prototype.hasOwnProperty.call(d,'value'))fail('Non-data owned-import field');});}
    function identity(binding){var value=host.identity();
        if(!value || value.project_path!==binding.project_path || value.workspace_id!==binding.workspace_id)
            fail('Owned-import project identity changed');}
    function owned(binding){
        exact(binding,['plan_id','plan_hash','session_key','contract_sha256','project_path','workspace_id']);
        if(Object.keys(binding).some(function(k){return typeof binding[k]!=='string';}))fail('Non-string import binding');
        if(!state || canonical(binding)!==canonical(state.binding))fail('Owned-import session binding differs');
        identity(binding);return state;
    }
    function permission(binding){
        var current=owned(binding);if(current.phase!=='executing')fail('Import permission outside dispatch');
        if(host.requirePermission(copy(binding))!==true)fail('Import authority denied or unknown');
        owned(binding);return true;
    }
    function snapshot(current){return {session_open:current.phase!=='closed',binding:copy(current.binding),
        phase:current.phase,dispatch_attempted:current.attempted,execution_returned:current.returned,
        result_available:!!current.store,result_manifest:current.manifest?copy(current.manifest):null,
        result_served_bytes:current.served_bytes,
        result_fully_served:!!current.manifest && current.served_bytes===current.manifest.bytes,
        error:current.error,native_effects_qualified:false,filesystem_ownership_verified:false};}
    function runtime(binding,data){
        exact(data,['contract','graph','census']);
        if(!data.contract || data.contract.kind!=='exact_owned_audio_registration' ||
            data.contract.contract_sha256!==binding.contract_sha256 || data.contract.project_path!==binding.project_path ||
            data.contract.workspace_id!==binding.workspace_id)fail('Owned import actor differs from bound plan');
        return createOwnedAudioRegistrationRuntime(data.contract,data.graph,data.census,{
            identity:host.identity,readGraph:host.readGraph,readCensus:host.readCensus,lookup:host.lookup,
            readAssetPath:host.readAssetPath,importAudio:function(file){
                var current=owned(binding);
                if(current.completion){
                    if(file!==current.completionBinding.source_file)fail('Completion source differs from original actor');
                    return current.completion.dispatch(current.completionBinding);
                }
                return host.importAudio(file);
            },
            requirePermission:function(){return permission(binding);},
            assertOwnedInput:function(file,path,sha256){permission(binding);
                var good=host.assertOwnedInput(file,path,sha256,copy(binding));
                permission(binding);return good===true;}
        });
    }
    function completionState(binding){
        var current=owned(binding);
        if(!current.completion)fail('No original completion observer is armed');
        return current;
    }
    function completionSnapshot(current){
        var value=current.completion.inspect(current.completionBinding);
        var manifest=null;
        try{manifest=current.completion.manifest(current.completionBinding);}
        catch(error){current.completionManifestError=error;}
        var acknowledgement=current.completionAck;
        if(!manifest || !acknowledgement || acknowledgement.revision!==value.revision ||
                acknowledgement.sha256!==manifest.sha256)acknowledgement=null;
        return {binding:copy(value.binding),revision:value.revision,phase:value.phase,failed:value.failed,
            evidence_complete:value.evidence_complete,manifest:manifest,acknowledgement:copy(acknowledgement),
            dispatch_attempted:value.dispatch_attempted,callback_receipt_observed:value.callback_receipt_observed,
            disconnect_attempted:value.disconnect_attempted,disconnect_returned:value.disconnect_returned,
            listener_may_be_connected:value.listener_may_be_connected,native_effects_qualified:false,
            helpers_terminal_qualified:false,listener_removal_qualified:false,protection_release_authorized:false};
    }
    return {
        beginTransfer:function(binding,manifest){
            if(started)fail('Import controller cannot be replayed, adopted or reopened');
            exact(binding,['plan_id','plan_hash','session_key','contract_sha256','project_path','workspace_id']);
            if(binding.plan_id!=='register_owned_audio' || ['plan_hash','session_key','contract_sha256'].some(function(k){
                return typeof binding[k]!=='string' || !HASH.test(binding[k]);}) ||
                typeof binding.project_path!=='string' || !binding.project_path ||
                typeof binding.workspace_id!=='string' || !/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/.test(binding.workspace_id))
                fail('Invalid owned-import binding');
            exact(manifest,['nonce','bytes','sha256']);
            binding=copy(binding);manifest=copy(manifest);
            identity(binding);var receiver=createJsonDataReceiver(manifest);identity(binding);
            state={binding:copy(binding),receiver:receiver,transfer_manifest:copy(manifest),manifest:null,runtime:null,attempted:false,
                returned:false,phase:'receiving',error:null,store:null,raw:null,served:{},served_bytes:0};started=true;
            return {nonce:manifest.nonce,received:0,sha256:manifest.sha256};
        },
        transfer:function(binding,operation,chunk){
            var current=owned(binding);
            try {
                if(current.phase!=='receiving')fail('Import transfer is terminal');
                if(operation==='append'){exact(chunk,['nonce','offset','hex']);return current.receiver.append(chunk);}
                if(operation!=='commit')fail('Unknown import transfer operation');
                exact(chunk,['nonce']);
                var data=current.receiver.commit(chunk),ready=runtime(current.binding,data);
                owned(binding);current.actor=copy(data.contract);current.runtime=ready;current.phase='ready';
                return {nonce:current.transfer_manifest.nonce,received:current.transfer_manifest.bytes,
                    sha256:current.transfer_manifest.sha256};
            }catch(error){
                // Do not let an attempted replay demote executing/completed state.
                if(current.phase==='receiving'){current.phase='transfer_failed';current.error=String(error);current.receiver.abort();}
                throw error;
            }
        },
        armCompletion:function(binding,supplied){
            var current=owned(binding);
            if(current.phase!=='ready' || current.attempted || current.completion)
                fail('Completion must be independently armed once before original execution');
            exact(supplied,['schema','execution_sha256','actor_sha256','session_key','project_path','workspace_id',
                'studio_version','application_path','process_instance','source_file','asset_path']);
            if(supplied.execution_sha256!==binding.plan_hash || supplied.actor_sha256!==binding.contract_sha256 ||
                    supplied.session_key!==binding.session_key || supplied.project_path!==binding.project_path ||
                    supplied.workspace_id!==binding.workspace_id || supplied.source_file!==current.actor.owned_file ||
                    supplied.asset_path!==current.actor.asset_path)
                fail('Completion is not the exact original owned actor/session');
            var native=host.completionHost(copy(supplied));
            var rows=host.readCensus();
            if(!Array.isArray(rows))fail('Complete original completion census required');
            current.completionBinding=copy(supplied);current.completionAck=null;
            current.completion=createAudioImportCompletionLatch(supplied,rows.map(function(row){return row.id;}),{
                identity:native.identity,
                requirePermission:function(){
                    var active=owned(binding);
                    if(['ready','executing','completed'].indexOf(active.phase)<0)
                        fail('Completion authority outside original owned execution');
                    return host.requirePermission(copy(binding))===true;
                },
                readCensusIds:function(){return host.readCensus().map(function(row){return row.id;});},
                describeAudio:native.describeAudio,connect:native.connect,
                importAudio:native.importAudio,disconnect:native.disconnect
            });
            // Retain the original observer even if native connect throws.
            current.completion.arm(current.completionBinding);
            return completionSnapshot(current);
        },
        inspectCompletion:function(binding){return completionSnapshot(completionState(binding));},
        readCompletion:function(binding,offset){var current=completionState(binding);
            return current.completion.read(current.completionBinding,offset);},
        acknowledgeCompletion:function(binding,ack){var current=completionState(binding);
            current.completionAck=current.completion.acknowledge(current.completionBinding,ack);
            return completionSnapshot(current);},
        disconnectCompletion:function(binding){var current=completionState(binding);
            current.completion.disconnect(current.completionBinding);return completionSnapshot(current);},
        execute:function(binding){
            var current=owned(binding);
            if(current.phase!=='ready' || current.attempted)fail('Import already attempted or not ready');
            current.attempted=true;current.phase='executing';
            try {
                current.raw=current.runtime.execute();current.returned=true;
                current.store=createJsonReportStore(current.raw);current.manifest=current.store.manifest();
                current.raw=null;current.phase='completed';
            }catch(error){current.error=String(error);current.phase='execution_failed';throw error;}
            return snapshot(current);
        },
        inspect:function(binding){return snapshot(owned(binding));},
        readResult:function(binding,offset){
            var current=owned(binding);if(current.phase!=='completed' || !current.store)fail('Import report is unavailable');
            var chunk=current.store.read(offset);
            if(!current.served[String(offset)]){current.served[String(offset)]=true;current.served_bytes+=chunk.hex.length/2;}
            return chunk;
        },
        close:function(binding,acknowledgement){
            var current=owned(binding);exact(acknowledgement,['result_sha256']);
            if(current.phase==='closed'){
                if(acknowledgement.result_sha256!==(current.manifest?current.manifest.sha256:null))fail('Closed import acknowledgement differs');
                return snapshot(current);
            }
            if(current.phase==='executing' || current.phase==='execution_failed')fail('Unknown import execution must not be closed');
            if(current.completion){
                var completion=completionSnapshot(current);
                if(completion.phase!=='disconnected' || completion.failed || !completion.evidence_complete ||
                        !completion.acknowledgement)
                    fail('Pending/failed/unpublished completion observer cannot be discarded by close');
            }
            if(current.attempted && (!current.store || current.served_bytes!==current.manifest.bytes ||
                    acknowledgement.result_sha256!==current.manifest.sha256))
                fail('Full import result digest acknowledgement required before close');
            if(!current.attempted && acknowledgement.result_sha256!==null)fail('Unattempted import has no result acknowledgement');
            current.receiver.abort();if(current.store)current.store.discard();current.store=null;
            current.runtime=null;current.phase='closed';return snapshot(current);
        }
    };
}
