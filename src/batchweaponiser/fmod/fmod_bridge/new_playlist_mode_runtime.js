/* Private fixed one-shot initializer. Trusted repository host callbacks only.
 * Not installed/exported by the Bridge or admitted by a public MCP operation.
 * An in-memory journal does NOT replace original Token/lease, full Metadata
 * evidence, independently verified durable receipts or native qualification.
 */
function createNewPlaylistModeRuntime(suppliedContract, env) {
    var fields=["playlistMode","playbackMode"],contract=JSON.parse(JSON.stringify(suppliedContract));
    var phase="contract",attempted=false,failed=false,completed=false,journal=[],observations=[],rawErrors=[];
    var writes=false,expected=null,originalTarget=null,cursor=0,pending=null,acknowledgedReceipt=null;
    var retainedPortBound=false,retainedPortDispatch=false;
    function fail(message){throw Error(message);}
    function canonical(value) {
        if(value===null||typeof value!=="object")return JSON.stringify(value);
        if(Array.isArray(value))return "["+value.map(canonical).join(",")+"]";
        return "{"+Object.keys(value).sort().map(function(k){return JSON.stringify(k)+":"+canonical(value[k]);}).join(",")+"}";
    }
    function clone(value){
        function check(v,stack,depth) {
            if(depth>64)fail("Complete initializer evidence nesting exceeds the fixed limit");
            if(v===null||typeof v==="string"||typeof v==="boolean")return;
            if(typeof v==="number"){if(!isFinite(v)||(v===0&&1/v===-Infinity))fail("Non-finite/negative-zero evidence must not be coerced");return;}
            if(typeof v!=="object"||stack.indexOf(v)>=0)fail("Evidence is not complete acyclic JSON");
            if(typeof Object.getOwnPropertySymbols==="function"&&Object.getOwnPropertySymbols(v).length)
                fail("Symbol evidence cannot be omitted");
            var keys=Object.getOwnPropertyNames(v),array=Array.isArray(v);
            if(array){
                if(keys.length!==v.length+1)fail("Sparse/extra array evidence cannot be omitted");
                keys=[];for(var i=0;i<v.length;i++){
                    if(!Object.prototype.hasOwnProperty.call(v,String(i)))fail("Sparse array evidence cannot be omitted");
                    keys.push(String(i));}
            }
            stack.push(v);keys.forEach(function(k){var d=Object.getOwnPropertyDescriptor(v,k);
                if(!d.enumerable||!Object.prototype.hasOwnProperty.call(d,'value'))fail("Accessor/hidden evidence cannot be omitted");
                check(d.value,stack,depth+1);});stack.pop();
        }
        check(value,[],0);return JSON.parse(JSON.stringify(value));
    }
    function same(a,b){return canonical(a)===canonical(b);}
    function pair(value) {
        if(!value||Array.isArray(value)||typeof value!=="object"||!same(Object.keys(value).sort(),fields.slice().sort()))
            fail("Both exact native mode values required");
        fields.forEach(function(key){var v=value[key];
            if(typeof v!=="number"||!isFinite(v)||Math.floor(v)!==v||v<0||v>2147483647)
                fail("Mode values must be observed native integers, not names/defaults");});
    }
    if(!contract||contract.schema!==1||contract.kind!=="planned_new_playlist_mode_roles"||
            typeof contract.initialization_sha256!=="string"||!/^[0-9a-f]{64}$/.test(contract.initialization_sha256)||
            !contract.field_scope||contract.field_scope.ref!==contract.container_ref||
            !same(contract.field_scope.allowed_fields.slice().sort(),fields.slice().sort())||
            !contract.target_roles||contract.target_roles.entity!=="MultiSound"||
            contract.target_roles.event!==contract.event_ref||typeof contract.target_roles.track!=="string"||
            !contract.source_evidence||contract.source_evidence.source_only!==true)
        fail("Exact independently compiled mode-role contract required");
    ["requireAuthority","observe","requireCreatedTarget","verifyJournal","writeMode","sourceCore"].forEach(function(name){
        if(!env||typeof env[name]!=="function")fail("Fixed trusted host callback required: "+name);});
    var values=clone(contract.source_evidence.reviewed.source_values);pair(values);
    function target(core) {
        var rows=core.nodes.filter(function(n){return n.id===originalTarget.container_id;});
        if(rows.length!==1||rows[0].entity!=="MultiSound")fail("Original new target is missing or changed type");
        return rows[0];
    }
    function modes(core) {var props=target(core).properties,result={};fields.forEach(function(k){result[k]=props[k];});pair(result);return result;}
    function observe() {
        if(env.requireAuthority(clone(contract))!==true)fail("Original consumed permission/lease/source contract unavailable");
        var delivered=env.observe(clone(contract)),record={delivered:delivered,snapshot_complete:false};
        observations.push(record); // Raw received object remains if snapshot fails.
        var row=clone(delivered);record.delivered=row;record.snapshot_complete=true;
        var owned=env.requireCreatedTarget(clone(contract));
        if(!owned||owned.event_ref!==contract.event_ref||owned.container_ref!==contract.container_ref||
                owned.track_ref!==contract.target_roles.track||
                typeof owned.event_id!=="string"||typeof owned.container_id!=="string"||owned.event_id===owned.container_id||
                !/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/.test(owned.event_id)||
                !/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/.test(owned.container_id)||
                owned.causal_original!==true||owned.entity!=="MultiSound")fail("Original causal new target ownership unavailable");
        if(originalTarget===null)originalTarget=clone(owned);
        else if(!same(owned,originalTarget))fail("Original new target ownership changed");
        if(!row||row.complete!==true||row.state_uncertain!==false||!row.source_core||!row.target_core||
                !same(row.source_core,env.sourceCore(contract.source_evidence.original_graph))||
                !same(row.project_identity,contract.source_evidence.project_identity)||
                row.target_core.event.id!==owned.event_id||!Array.isArray(row.target_core.nodes))
            fail("Complete original source/target/project observation unavailable or changed");
        var identities=[[owned.event_id,"Event"],[owned.track_id,"GroupTrack"],[owned.timeline_id,"Timeline"]];
        identities.forEach(function(item){
            if(typeof item[0]!=="string"||!/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/.test(item[0]))
                fail("Exact original new parent identity required");
            var nodes=row.target_core.nodes.filter(function(node){return node.id===item[0];});
            if(nodes.length!==1||nodes[0].entity!==item[1])fail("Original new parent graph type differs");
        });
        if([owned.event_id,owned.track_id,owned.timeline_id,owned.container_id].filter(function(id,index,all){return all.indexOf(id)===index;}).length!==4)
            fail("Original new parent identities overlap");
        function exactLink(from,key,to) {
            var links=row.target_core.edges.filter(function(edge){return edge.source===from&&edge.relationship===key;});
            if(links.filter(function(edge){return edge.target===to;}).length!==1)
                fail("Original new parent relationship is missing or duplicated");
            if(["event","timeline","audioTrack","parameter"].indexOf(key)>=0&&links.length!==1)
                fail("Original new parent ToOne relationship is ambiguous");
        }
        exactLink(owned.event_id,"groupTracks",owned.track_id);exactLink(owned.track_id,"event",owned.event_id);
        exactLink(owned.event_id,"timeline",owned.timeline_id);exactLink(owned.timeline_id,"event",owned.event_id);
        exactLink(owned.track_id,"modules",owned.container_id);exactLink(owned.timeline_id,"modules",owned.container_id);
        exactLink(owned.container_id,"audioTrack",owned.track_id);exactLink(owned.container_id,"parameter",owned.timeline_id);
        modes(row.target_core);
        if(expected===null)expected=clone(row.target_core);
        else if(!same(row.target_core,expected))fail("Mode prefix changed outside the exact owned field write");
        if(env.requireAuthority(clone(contract))!==true)fail("Original authority changed during observation");
        return row;
    }
    function inspect() {
        return {schema:1,phase:phase,attempted:attempted,completed:completed,failed:failed,
            initialization_sha256:contract.initialization_sha256,journal:clone(journal),observations:clone(observations),
            original_target:clone(originalTarget),expected_target_core:clone(expected),
            writes_may_have_applied:writes,state_uncertain:failed&&writes,
            replay_forbidden:attempted,implicit_inverse_forbidden:true,release_authorized:false,
            native_qualified:false,public_execution_qualified:false};
    }
    function capture(error) {
        failed=true;rawErrors.push(error);
        error.modeInitialization={phase:phase,journal:journal,observations:observations,
            original_target:originalTarget,expected_target_core:expected,
            writes_may_have_applied:writes,state_uncertain:writes,
            replay_forbidden:true,implicit_inverse_forbidden:true,release_authorized:false,
            native_qualified:false,public_execution_qualified:false};
        return error;
    }
    function guardedStage(fn) {return function(){
        if(retainedPortBound&&!retainedPortDispatch)fail("Original retained report port required; direct stage bypass forbidden");
        if(failed||completed)fail("Original mode initializer cannot replay");
        try{return fn.apply(null,arguments);}catch(error){throw capture(error);}
    };}
    var api={inspect:inspect,rawErrors:rawErrors};
    api.prepareNext=guardedStage(function(){
        if(pending!==null)fail("Pending journal must be acknowledged and dispatched before next preparation");
        if(!attempted){attempted=true;phase="preflight";observe();observe();}
        while(cursor<fields.length) {
            var key=fields[cursor];phase="before_"+key;observe();var before=modes(expected)[key];
            if(before===values[key]){cursor++;continue;}
            pending={schema:1,initialization_sha256:contract.initialization_sha256,
                sequence:cursor,event_id:originalTarget.event_id,container_id:originalTarget.container_id,
                field:key,before:before,written:values[key],attempted:false,completed:false,
                expected_before_core:clone(expected)};
            journal.push(pending);acknowledgedReceipt=null;phase="awaiting_journal";
            return {stage:phase,journal:clone(pending),writes_performed:false};
        }
        phase="final_readback";observe();completed=true;phase="completed_held";
        return {stage:phase,result:inspect()};
    });
    api.acceptJournal=guardedStage(function(receipt){
        if(pending===null||acknowledgedReceipt!==null||pending.attempted)fail("Exact pending unacknowledged journal required");
        phase="journal_"+pending.field;
        if(env.verifyJournal(receipt,clone(pending))!==true)fail("Complete durable original journal receipt unavailable");
        observe();acknowledgedReceipt=clone(receipt);phase="journal_acknowledged";
        return {stage:phase,sequence:pending.sequence,writes_performed:false};
    });
    api.writePrepared=guardedStage(function(){
        if(pending===null||acknowledgedReceipt===null||pending.attempted)fail("No verified pending journal; field dispatch forbidden");
        observe();phase="journal_recheck_"+pending.field;
        if(env.verifyJournal(acknowledgedReceipt,clone(pending))!==true)fail("Original journal changed at the write boundary");
        if(env.requireAuthority(clone(contract))!==true)fail("Original authority changed at the write boundary");
        var key=pending.field;phase="write_"+key;pending.attempted=true;writes=true;
        env.writeMode(originalTarget.container_id,key,values[key]);
        var node=target(expected);node.properties[key]=values[key];
        if(Object.prototype.hasOwnProperty.call(node,key))node[key]=values[key];
        phase="readback_"+key;observe();pending.completed=true;
        var written=clone(pending);pending=null;acknowledgedReceipt=null;cursor++;phase="field_observed";
        return {stage:phase,journal:written,result:inspect()};
    });
    api.apply=function() {
        if(retainedPortBound)fail("Original retained report port required; wrapper bypass forbidden");
        if(attempted||failed||completed)fail("Original mode initializer cannot replay");
        try {
            if(typeof env.persistJournal!=="function")fail("One-shot wrapper requires modeled persistence; native use must stage");
            while(true) {
                var prepared=api.prepareNext();if(prepared.stage==="completed_held")return prepared.result;
                phase="journal_"+prepared.journal.field;
                var receipt=env.persistJournal(clone(prepared.journal));
                api.acceptJournal(receipt);api.writePrepared();
            }
        } catch(error){if(rawErrors.indexOf(error)<0)capture(error);throw error;}
    };
    api.createRetainedPort=function() {
        if(retainedPortBound||attempted||failed||completed)fail("Retained report port requires one original unstarted runtime");
        if(typeof createJsonReportStore!=="function"||typeof env.verifyReportReceipt!=="function")
            fail("Fixed report store and trusted durable receipt verifier required");
        retainedPortBound=true;
        var records=[],outstanding=null,portFailed=false,portErrors=[];
        function bound(record) {return {schema:1,sequence:record.sequence,stage:record.stage,
            initialization_sha256:contract.initialization_sha256,manifest:clone(record.store.manifest())};}
        function original(binding) {
            if(!binding||typeof binding.sequence!=="number"||Math.floor(binding.sequence)!==binding.sequence||binding.sequence<0)
                fail("Original retained report binding required");
            var record=records[binding.sequence];
            if(!record||!record.store||!same(binding,bound(record)))fail("Retained report identity/manifest changed");
            return record;
        }
        function invoke(stage,fn) {
            if(portFailed||outstanding!==null)fail("Prior complete report must be durably acknowledged; no stage replay");
            var record={sequence:records.length,stage:stage,result:null,error:null,store:null,read_offsets:[],acknowledged:false};
            records.push(record);outstanding=record;
            try {
                retainedPortDispatch=true;
                try{record.result=fn();}catch(error){record.error=error;portErrors.push(error);portFailed=true;}
                finally{retainedPortDispatch=false;}
                var report={schema:1,sequence:record.sequence,stage:stage,
                    initialization_sha256:contract.initialization_sha256,ok:record.error===null,
                    result:record.result,error:record.error===null?null:{message:String(record.error.message),
                        detail:record.error.detail===undefined?null:record.error.detail,
                        modeInitialization:record.error.modeInitialization||null},
                    release_authorized:false,native_qualified:false,public_execution_qualified:false};
                if(record.error) {
                    var weightedEvidence=Object.getOwnPropertyDescriptor(record.error,"weightedMode");
                    if(weightedEvidence) {
                        if(!weightedEvidence.enumerable || !Object.prototype.hasOwnProperty.call(weightedEvidence,"value"))
                            fail("Accessor/hidden weighted error evidence cannot be omitted or executed");
                        report.error.weightedMode=weightedEvidence.value;
                    }
                }
                record.store=createJsonReportStore(clone(report));return bound(record);
            } catch(storageError) {
                portFailed=true;portErrors.push(storageError);record.storage_error=storageError;
                storageError.retainedModeRecord=record; // Original raw result/error never discarded.
                throw storageError;
            }
        }
        return {
            prepareNext:function(){return invoke("prepare_next",function(){return api.prepareNext();});},
            acceptJournal:function(receipt){return invoke("accept_journal",function(){return api.acceptJournal(receipt);});},
            writePrepared:function(){return invoke("write_prepared",function(){return api.writePrepared();});},
            read:function(binding,offset){var record=original(binding),reply=record.store.read(offset);
                if(record.read_offsets.indexOf(offset)<0)record.read_offsets.push(offset);return reply;},
            acknowledge:function(binding,receipt){
                var record=original(binding),manifest=record.store.manifest();
                if(record!==outstanding||record.acknowledged)fail("Only original pending report may be acknowledged once");
                for(var offset=0;offset<manifest.bytes;offset+=manifest.chunk_bytes)
                    if(record.read_offsets.indexOf(offset)<0)fail("All original complete report chunks must be read before ACK");
                try {
                    if(env.verifyReportReceipt(clone(binding),receipt)!==true)fail("Original durable report receipt unavailable");
                }catch(error){portFailed=true;portErrors.push(error);record.receipt_error=error;throw error;}
                record.acknowledged=true;outstanding=null;
                return {sequence:record.sequence,acknowledged:true,release_authorized:false};
            },
            rawRecords:records,rawErrors:portErrors
        };
    };
    return api;
}
