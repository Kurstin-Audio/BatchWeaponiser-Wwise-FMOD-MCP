/* Fixed refresh session controller, embedded by the dedicated Bridge calls.
 * Python owns Token authentication and persistent evidence. This controller
 * binds one fixed runtime to one exact plan/key; it never owns authorization.
 * Repository host supplies identity/readGraph/lookup/requirePermission only.
 */
function createAudioRefreshSession(host) {
    var state=null, started=false, HASH=/^[0-9a-f]{64}$/;
    function fail(message){throw Error(message);}
    function canonical(v){
        if(Array.isArray(v))return '['+v.map(canonical).join(',')+']';
        if(v && typeof v==='object')return '{'+Object.keys(v).sort().map(function(k){return JSON.stringify(k)+':'+canonical(v[k]);}).join(',')+'}';
        return JSON.stringify(v);
    }
    function fields(v,keys){if(!v || canonical(Object.keys(v).sort())!==canonical(keys.slice().sort()))fail('unknown refresh session fields');}
    function identity(binding){var current=host.identity();
        if(!current || current.project_path!==binding.project_path || current.workspace_id!==binding.workspace_id)fail('refresh session project changed');
    }
    function requireBinding(binding){
        if(!state || canonical(binding)!==canonical(state.binding))fail('refresh session binding differs');
        identity(binding);return state;
    }
    function permission(binding){
        requireBinding(binding);
        if(host.requirePermission(binding)!==true)fail('refresh host permission denied or unknown');
        requireBinding(binding);return true;
    }
    function validateBinding(binding){
        if(state || started)fail('refresh controller is single-session; no adoption or reopening');
        fields(binding,['plan_id','plan_hash','session_key','contract_sha256','project_path','workspace_id']);
        Object.keys(binding).forEach(function(key){if(typeof binding[key]!=='string' || !binding[key])fail('refresh binding requires exact strings');});
        if(binding.plan_id!=='refresh_audio' || !HASH.test(binding.plan_hash) || !HASH.test(binding.session_key) ||
            !HASH.test(binding.contract_sha256))fail('invalid refresh session binding');
        identity(binding);return JSON.parse(JSON.stringify(binding));
    }
    function runtimeFor(binding,contract,graph){
        if(!contract || contract.contract_sha256!==binding.contract_sha256 || !graph ||
            graph.project_path!==binding.project_path || graph.workspace_id!==binding.workspace_id)fail('refresh transferred contract/identity differs');
        return createAudioRefreshRuntime(contract,graph,{
            identity:host.identity,readGraph:host.readGraph,lookup:host.lookup,
            requirePermission:function(){return permission(binding);}
        });
    }
    return {
        begin:function(binding,contract,graph){
            var owned=validateBinding(binding);
            // Runtime construction validates all contract/graph data but performs
            // no host or SDK writes. Publish the session only after it succeeds.
            var runtime=runtimeFor(owned,contract,graph);
            identity(owned);
            state={binding:owned,runtime:runtime,attempted:false,result:null};started=true;
            return {session_open:true,binding:JSON.parse(JSON.stringify(owned)),attempted:false};
        },
        beginTransfer:function(binding,manifest){
            var owned=validateBinding(binding),receiver=createJsonDataReceiver(manifest);
            identity(owned);
            state={binding:owned,receiver:receiver,manifest:JSON.parse(JSON.stringify(manifest)),runtime:null,failed:false,attempted:false,result:null};started=true;
            return {nonce:manifest.nonce,received:0,sha256:manifest.sha256};
        },
        transfer:function(binding,operation,chunk){
            var current=requireBinding(binding);
            try {
                if(!current.receiver || current.runtime || current.failed || current.attempted)fail('refresh transfer is terminal');
                if(operation==='append')return current.receiver.append(chunk);
                if(operation!=='commit')fail('unknown refresh transfer operation');
                var data=current.receiver.commit(chunk);
                fields(data,['contract','graph']);
                current.runtime=runtimeFor(current.binding,data.contract,data.graph);
                requireBinding(binding);
                return {nonce:current.manifest.nonce,received:current.manifest.bytes,sha256:current.manifest.sha256};
            } catch(error){current.failed=true;if(current.receiver)current.receiver.abort();throw error;}
        },
        execute:function(binding){
            var current=requireBinding(binding);
            if(current.attempted || current.failed || !current.runtime)fail('refresh execution is incomplete, failed or already attempted');
            // Terminal even if a permission/transport/SDK error prevents success.
            current.attempted=true;
            current.result=current.runtime.apply();
            return JSON.parse(JSON.stringify(current.result));
        },
        close:function(binding){
            var current=requireBinding(binding);
            if(current.receiver)current.receiver.abort();
            var result={session_closed:true,attempted:current.attempted,result:current.result,rollback_confirmed:false};
            state=null;return JSON.parse(JSON.stringify(result));
        },
        inspect:function(){return state?{session_open:true,binding:JSON.parse(JSON.stringify(state.binding)),attempted:state.attempted}:
            {session_open:false,binding:null,attempted:false};}
    };
}
