/* Private fixed one-import callback latch. NOT embedded/exported by Bridge.
 * Python remains the safety boundary: original process witness, full source /
 * Assets / Metadata / graph CAS, consumed Token, lease and durable receipts.
 * This module records a callback of one returned NEW AudioFile only; it NEVER
 * qualifies helpers/services, native terminal state, filesystem ownership,
 * listener removal, rollback or protection release.
 *
 * Trusted repository host only; no user callback/code/Studio menu/eval. Connect,
 * import and disconnect must close over the SAME native project/API instance.
 * Full report reads and exact revision/digest ACKs are necessary, not sufficient
 * evidence of Python durable publication. The host MUST publish and re-read
 * those bytes before ACK. Unknown dispatched work retains its original listener.
 */
var audioImportCompletionOriginalOwners=Object.create(null);
function getOriginalAudioImportCompletionLatch(suppliedBinding) {
    if(!suppliedBinding || typeof suppliedBinding!=='object')throw Error('Original completion binding required');
    var descriptor=Object.getOwnPropertyDescriptor(suppliedBinding,'session_key');
    if(!descriptor || !descriptor.enumerable || !Object.prototype.hasOwnProperty.call(descriptor,'value') ||
            typeof descriptor.value!=='string')throw Error('Original completion nonce must be data');
    var original=audioImportCompletionOriginalOwners[descriptor.value];
    if(!original)throw Error('No original completion owner; never reconstruct from JSON');
    original.inspect(suppliedBinding); // Full strict binding, not nonce-only adoption.
    return original;
}
function createAudioImportCompletionLatch(suppliedBinding, suppliedIds, host) {
    var HASH=/^[0-9a-f]{64}$/,GUID=/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/;
    var busy=false,store=null,manifest=null,served={},servedBytes=0,acked=null;
    var originals=[],rawErrors=[],rawFrames=[],rawReturns=[],phase='created',failed=false;
    function fail(message){throw Error(message);}
    function plain(v){return v && typeof v==='object' && !Array.isArray(v) &&
        (Object.getPrototypeOf(v)===Object.prototype || Object.getPrototypeOf(v)===null);}
    function copy(v) {
        var active=[],work=0;
        function check(x,depth) {
            if(++work>1000000 || depth>50)fail('Completion JSON budget exceeded; never truncate');
            if(x===null || typeof x==='boolean')return;
            if(typeof x==='string'){
                for(var i=0;i<x.length;i++){
                    var c=x.charCodeAt(i);
                    if(c>=0xd800 && c<=0xdbff){var next=x.charCodeAt(++i);
                        if(!(next>=0xdc00 && next<=0xdfff))fail('Invalid completion Unicode');}
                    else if(c>=0xdc00 && c<=0xdfff)fail('Invalid completion Unicode');
                }return;
            }
            if(typeof x==='number'){
                if(!isFinite(x) || (x===0 && 1/x===-Infinity))fail('Lossy completion number');return;
            }
            if(!x || typeof x!=='object' || active.indexOf(x)!==-1 ||
                    (typeof Object.getOwnPropertySymbols==='function' && Object.getOwnPropertySymbols(x).length))
                fail('Opaque/cyclic completion data');
            var keys=Object.getOwnPropertyNames(x),array=Array.isArray(x);
            if(array){
                if(Object.getPrototypeOf(x)!==Array.prototype || keys.length!==x.length+1 ||
                        Object.keys(x).length!==x.length || x.length>20000)fail('Non-dense completion array');
                keys=[];for(var index=0;index<x.length;index++)keys.push(String(index));
            }else if(!plain(x))fail('Non-plain completion data');
            active.push(x);
            keys.forEach(function(k){
                var d=Object.getOwnPropertyDescriptor(x,k);
                if(!d || !d.enumerable || !Object.prototype.hasOwnProperty.call(d,'value'))
                    fail('Accessor/hidden completion data');
                check(d.value,depth+1);
            });active.pop();
        }
        check(v,0);return JSON.parse(JSON.stringify(v));
    }
    function exact(v,keys){
        if(!plain(v) || JSON.stringify(Object.keys(v).sort())!==JSON.stringify(keys.slice().sort()))
            fail('Unknown completion fields');
    }
    function canonical(v){
        if(Array.isArray(v))return '['+v.map(canonical).join(',')+']';
        if(plain(v))return '{'+Object.keys(v).sort().map(function(k){return JSON.stringify(k)+':'+canonical(v[k]);}).join(',')+'}';
        return JSON.stringify(v);
    }
    function same(a,b){return canonical(a)===canonical(b);}
    if(typeof createJsonReportStore!=='function')fail('Fixed complete JSON report codec required');
    var fixed={};
    ['identity','requirePermission','readCensusIds','describeAudio','connect','importAudio','disconnect'].forEach(function(k){
        if(!host || typeof host[k]!=='function')fail('Fixed completion host callback required: '+k);
        fixed[k]=host[k];
    });
    function invoke(name,args){return fixed[name].apply(host,args||[]);}
    function callbacksUnchanged(){
        Object.keys(fixed).forEach(function(k){if(host[k]!==fixed[k])fail('Original native completion callback changed: '+k);});
    }
    var binding=copy(suppliedBinding);
    exact(binding,['schema','execution_sha256','actor_sha256','session_key','project_path','workspace_id',
        'studio_version','application_path','process_instance','source_file','asset_path']);
    if(binding.schema!==1 || Object.keys(binding).some(function(k){return k!=='schema' && typeof binding[k]!=='string';}) ||
            ['execution_sha256','actor_sha256','session_key','process_instance'].some(function(k){return !HASH.test(binding[k]);}) ||
            !GUID.test(binding.workspace_id) || !binding.studio_version || !binding.application_path ||
            !/\.fspro$/i.test(binding.project_path) || !/^(?:[A-Za-z]:[\\/]|\/).+\.wav$/i.test(binding.source_file) ||
            !binding.asset_path || binding.asset_path.length>512 || /[\\:\x00-\x1f\x7f<>"|?*]/.test(binding.asset_path) ||
            binding.asset_path.split('/').some(function(p){return !p || p==='.' || p==='..' || /[. ]$/.test(p);}))
        fail('Exact original completion binding required');
    var sourcePath=binding.source_file.replace(/\\/g,'/');
    if(sourcePath.length>32768 || sourcePath.indexOf('//')!==-1 ||
            sourcePath.replace(/^(?:[A-Za-z]:\/|\/)/,'').split('/').some(function(p){
                return !p || p==='.' || p==='..' || p.length>255 || /[. ]$/.test(p) ||
                    /[\x00-\x1f\x7f<>"|?*]/.test(p) || p.indexOf(':')!==-1;}) ||
            sourcePath.split('/').pop()!==binding.asset_path.split('/').pop())
        fail('Source lexical aliases/renames need a separately qualified policy');
    if(Object.prototype.hasOwnProperty.call(audioImportCompletionOriginalOwners,binding.session_key))
        fail('Original completion nonce cannot be reconstructed, adopted or replayed');
    if(Object.keys(audioImportCompletionOriginalOwners).length>=20000)
        fail('Original completion owner budget reached; retain existing owners');
    var originalIdentity={project_path:binding.project_path,workspace_id:binding.workspace_id,
        studio_version:binding.studio_version,application_path:binding.application_path,
        process_instance:binding.process_instance};
    function ids(raw) {
        var list=copy(raw),seen={};
        if(!Array.isArray(list) || list.length>20000)fail('Complete bounded pre-import GUID census required');
        list.forEach(function(id){if(typeof id!=='string' || !GUID.test(id) || seen[id])fail('Unknown/duplicate census GUID');seen[id]=true;});
        return list.sort();
    }
    var beforeIds=ids(suppliedIds),report={schema:1,binding:binding,revision:0,phase:phase,failed:false,
        connect_attempted:false,connect_returned:false,connect_return:null,
        dispatch_attempted:false,actor_returned:false,returned_audio:null,
        callback_receipt_observed:false,events:[],errors:[],
        disconnect_attempted:false,disconnect_returned:false,disconnect_return:null,
        listener_may_be_connected:false,listener_removal_qualified:false,evidence_complete:true,
        writes_may_have_applied:false,state_uncertain:false,native_effects_qualified:false,
        helpers_terminal_qualified:false,native_causality_qualified:false,filesystem_ownership_verified:false,
        metadata_delta_verified:false,protection_release_authorized:false,public_dispatch_supported:false};
    function bound(value){if(!same(copy(value),binding))fail('Original completion binding differs');}
    function errorData(error) {
        var value={evidence_complete:true,fields:{},unreadable_fields:{}};
        rawErrors.push(error);
        ['name','message','code','fn','backtrace','detail','stack'].forEach(function(k){
            try {var field=error===null || error===undefined?undefined:error[k];
                if(field!==undefined)value.fields[k]=copy(field);}
            catch(secondary){
                rawErrors.push(secondary);value.evidence_complete=false;
                try{value.unreadable_fields[k]=String(secondary);}catch(opaque){rawErrors.push(opaque);value.unreadable_fields[k]='unreadable diagnostic';}
            }
        });
        // Throwing opaque primitives are still failures; never a coerced success.
        if(!Object.keys(value.fields).length){
            try{value.thrown=copy(error);}catch(opaque){rawErrors.push(opaque);value.evidence_complete=false;}
        }
        return value;
    }
    function failure(error,at) {
        var previous=phase;
        failed=true;phase='failed';report.phase=phase;report.failed=true;report.callback_receipt_observed=false;
        var value=errorData(error);report.errors.push({phase:at,state_before:previous,error:value});
        report.evidence_complete=report.evidence_complete && value.evidence_complete;
        report.state_uncertain=report.dispatch_attempted || (report.connect_attempted && !report.connect_returned);
    }
    function publish() {
        report.phase=phase;report.revision++;acked=null;served={};servedBytes=0;store=null;manifest=null;
        try{store=createJsonReportStore(report);manifest=store.manifest();}
        catch(error){failure(error,'publish');report.evidence_complete=false;store=null;manifest=null;}
    }
    function identity() {
        callbacksUnchanged();
        if(!same(copy(invoke('identity')),originalIdentity))fail('Original completion process/project/version changed');
        callbacksUnchanged();
    }
    function authority() {
        identity();
        if(invoke('requirePermission',[copy(binding)])!==true)fail('Original consumed completion authority/pins unavailable');
        identity();
        if(failed)fail('Original callback has already failed');
    }
    function census() {
        authority();var value=ids(invoke('readCensusIds'));authority();
        if(!same(value,beforeIds))fail('Pre-dispatch AudioFile census changed; do not adopt watcher births');
    }
    function audio(object,record) {
        identity();var value=copy(invoke('describeAudio',[object]));
        if(record)record(value); // Preserve even a readable but invalid native row.
        identity();
        exact(value,['id','entity','isValid','asset_path']);
        if(typeof value.id!=='string' || !GUID.test(value.id) || value.entity!=='AudioFile' ||
                value.isValid!==true || value.asset_path!==binding.asset_path || beforeIds.indexOf(value.id)!==-1)
            fail('Callback/return is not a new live AudioFile at the exact initial path');
        return value;
    }
    function matched() {
        if(report.actor_returned && report.events.length===1 && report.events[0].audio &&
                same(report.returned_audio,report.events[0].audio) && !failed){
            report.callback_receipt_observed=true;phase='observed';
        }else if(report.actor_returned && report.events.length)
            fail('Completion callback does not match the returned new AudioFile');
    }
    function listener(object) {
        // Never throw into the SDK dispatcher; preserve every event/error instead.
        var frame=Array.prototype.slice.call(arguments);rawFrames.push(frame);
        frame.forEach(function(value){originals.push(value);});
        var event={index:report.events.length,phase:phase,arity:frame.length,
            audio:null,argument_values:[]};report.events.push(event);
        try{
            if(frame.length!==1)frame.forEach(function(value,index){
                try{event.argument_values.push({index:index,kind:'json',value:copy(value)});}
                catch(error){
                    rawErrors.push(error);report.evidence_complete=false;
                    event.argument_values.push({index:index,kind:'opaque',evidence_complete:false});
                }
            });
            if(arguments.length!==1)fail('Callback arity is not the documented single AudioFile');
            if(failed || (phase!=='dispatching' && phase!=='awaiting_callback'))
                fail('Completion callback outside original dispatched call');
            if(report.events.length!==1)fail('Duplicate/unmatched completion callback');
            authority();event.audio=audio(object,function(value){event.audio=value;});authority();
            if(report.actor_returned)matched();
        }catch(error){failure(error,'callback');}
        publish();
    }
    function returnKind(value,key) {
        if(value===undefined){report[key]={kind:'undefined'};return report[key];}
        var data;
        try{data=copy(value);report[key]={kind:'json',value:data};}
        catch(error){
            report[key]={kind:'opaque',evidence_complete:false};report.evidence_complete=false;throw error;
        }
        if(data!==true)fail('Unqualified native listener return value');
        return {kind:'boolean',value:true};
    }
    function acknowledged() {
        if(!manifest || !report.evidence_complete || !acked ||
                acked.revision!==report.revision || acked.sha256!==manifest.sha256)
            fail('Exact fully served current report must be durably acknowledged first');
    }
    function action(value,allowed,fn) {
        bound(value);
        if(busy)fail('Completion command reentry refused');
        if(allowed.indexOf(phase)<0)fail('Completion phase cannot be replayed or skipped');
        busy=true;
        try{return fn();}
        finally{busy=false;}
    }
    publish();
    var owner={
        arm:function(value){return action(value,['created'],function(){
            try{
                authority();census();authority();
                phase='connecting';report.connect_attempted=true;report.listener_may_be_connected=true;
                var returned=invoke('connect',[listener]);report.connect_returned=true;
                rawReturns.push({phase:'connect',value:returned});
                report.connect_return=returnKind(returned,'connect_return');
                authority();phase='armed';
            }catch(error){failure(error,'arm');publish();throw error;}
            publish();return copy(report);
        });},
        dispatch:function(value){return action(value,['armed'],function(){
            var returned;
            try{
                acknowledged();authority();census();authority();
                phase='dispatching';report.dispatch_attempted=true;report.writes_may_have_applied=true;
                report.state_uncertain=true;
                returned=invoke('importAudio',[binding.source_file]);report.actor_returned=true;originals.push(returned);
                rawReturns.push({phase:'import',value:returned});
                report.returned_audio=audio(returned,function(value){report.returned_audio=value;});authority();
                phase='awaiting_callback';matched();
            }catch(error){failure(error,'dispatch');publish();throw error;}
            publish();return returned; // The actual SDK object, not an adopted GUID.
        });},
        disconnect:function(value){return action(value,['armed','observed','failed'],function(){
            if(report.dispatch_attempted && (failed || !report.callback_receipt_observed))
                fail('Unknown dispatched import must retain the original listener');
            if(!report.connect_attempted || report.disconnect_attempted)
                fail('No original listener or cleanup already attempted');
            // Listener cleanup is NOT a project write or pin release. Keep the
            // exact original identity and full report ACK even after revocation.
            try{
                acknowledged();identity();
                phase='disconnecting';report.disconnect_attempted=true;
                var returned=invoke('disconnect',[listener]);report.disconnect_returned=true;
                rawReturns.push({phase:'disconnect',value:returned});
                report.disconnect_return=returnKind(returned,'disconnect_return');identity();
                if(failed && report.dispatch_attempted)fail('Callback failure during listener cleanup');
                phase='disconnected';
                // A returned void/true is diagnostic, NOT removal qualification.
                report.listener_may_be_connected=true;
            }catch(error){failure(error,'disconnect');publish();throw error;}
            publish();return copy(report);
        });},
        inspect:function(value){bound(value);return copy(report);},
        manifest:function(value){bound(value);if(!manifest)fail('Full completion report is not serializable');return copy(manifest);},
        read:function(value,offset){
            bound(value);if(!store)fail('Full completion report unavailable');
            var chunk=store.read(offset);
            if(!served[offset]){served[offset]=true;servedBytes+=chunk.hex.length/2;}
            return chunk;
        },
        acknowledge:function(value,ack){
            bound(value);ack=copy(ack);exact(ack,['revision','sha256']);
            if(busy || !manifest || !report.evidence_complete || typeof ack.revision!=='number' ||
                    !isFinite(ack.revision) || Math.floor(ack.revision)!==ack.revision || ack.revision<0 ||
                    ack.revision>9007199254740991 ||
                    ack.revision!==report.revision || ack.sha256!==manifest.sha256 || servedBytes!==manifest.bytes)
                fail('Unknown/incomplete/stale completion report ACK');
            acked=ack;return {revision:report.revision,sha256:manifest.sha256};
        },
        retainedDiagnostics:function(){
            // Trusted owner failure handoff only. Raw opaque native references
            // stay alive; no public JSON endpoint can discard/coerce them.
            return {binding:copy(binding),native_objects:originals.slice(),raw_errors:rawErrors.slice(),
                callback_arguments:rawFrames.map(function(frame){return frame.slice();}),
                native_returns:rawReturns.map(function(entry){return {phase:entry.phase,value:entry.value};})};
        }
    };
    // Strong original references survive a lost constructor/dispatch reply.
    // No automatic GC/TTL/reconstruction, including failed or disconnected data.
    audioImportCompletionOriginalOwners[binding.session_key]=owner;
    return owner;
}

/* Explicit opt-in pairing with the ORIGINAL owned-input model verifier.
 * Neither old/default factory nor shared Bridge changes. The full original
 * Token/file/Metadata owner must drive arm -> durable full ACK -> execute ->
 * await callback -> durable full ACK -> disconnect, retaining all protections.
 * Model report ok before a delayed callback is NOT a completion receipt.
 */
function createCompletionObservedOwnedRuntime(suppliedBinding, contract, graph, census, host) {
    if(typeof createOwnedAudioRegistrationRuntime!=='function')
        throw Error('Fixed owned-input runtime required for completion pairing');
    var keys=['identity','requirePermission','readGraph','readCensus','lookup','readAssetPath',
        'assertOwnedInput','describeAudio','connect','importAudio','disconnect'],original={},completion=null;
    keys.forEach(function(k){
        if(!host || typeof host[k]!=='function')throw Error('Fixed paired host callback missing: '+k);
        original[k]=host[k];
    });
    function unchanged(){
        keys.forEach(function(k){if(host[k]!==original[k])throw Error('Original paired host callback changed: '+k);});
    }
    function call(k,args){unchanged();return original[k].apply(host,args||[]);}
    var runtime=createOwnedAudioRegistrationRuntime(contract,graph,census,{
        identity:function(){var value=call('identity');return {project_path:value.project_path,workspace_id:value.workspace_id};},
        requirePermission:function(){return call('requirePermission');},
        readGraph:function(roots){return call('readGraph',[roots]);},
        readCensus:function(){return call('readCensus');},
        lookup:function(id){return call('lookup',[id]);},
        readAssetPath:function(audio){return call('readAssetPath',[audio]);},
        assertOwnedInput:function(file,path,hash){return call('assertOwnedInput',[file,path,hash]);},
        importAudio:function(file){
            if(!completion || file!==binding.source_file)throw Error('Original completion actor/source differs');
            return completion.dispatch(binding);
        }
    });
    // The old constructor above fully validates/clones all actor/graph/census
    // data before any host/native call, including accessors and unknown fields.
    var actor=JSON.parse(JSON.stringify(contract)),known=census.map(function(row){return row.id;});
    completion=createAudioImportCompletionLatch(suppliedBinding,known,{
        identity:function(){unchanged();return call('identity');},
        requirePermission:function(){unchanged();return call('requirePermission');},
        readCensusIds:function(){
            var rows=call('readCensus');
            if(!Array.isArray(rows) || rows.length>20000)throw Error('Paired full AudioFile census required');
            return rows.map(function(row){
                if(!row || Object.keys(row).sort().join(',')!=='assetPath,entity,id,isValid' ||
                        row.entity!=='AudioFile' || typeof row.isValid!=='boolean' ||
                        (row.isValid?(typeof row.assetPath!=='string' || !row.assetPath):row.assetPath!==null))
                    throw Error('Paired live/tombstone census is incomplete');
                return row.id;
            });
        },
        describeAudio:function(audio){return call('describeAudio',[audio]);},
        connect:function(listener){return call('connect',[listener]);},
        importAudio:function(file){return call('importAudio',[file]);},
        disconnect:function(listener){return call('disconnect',[listener]);}
    });
    var binding=completion.inspect(suppliedBinding).binding;
    if(actor.kind!=='exact_owned_audio_registration' || binding.actor_sha256!==actor.contract_sha256 ||
            binding.project_path!==actor.project_path || binding.workspace_id!==actor.workspace_id ||
            binding.source_file!==actor.owned_file || binding.asset_path!==actor.asset_path)
        throw Error('Completion binding is not the exact original owned actor');
    return {completion:completion,execute:function(value){
        var status=completion.inspect(value);
        if(status.phase!=='armed' || status.failed)throw Error('Paired completion listener must be armed first');
        return runtime.execute();
    }};
}
