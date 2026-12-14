/* Fixed unexported Event SDK birth stage. Name/folder placement is separate.
 * No native/public admission, rollback, Save/Build or creator callback input.
 */
var eventBirthSdkHosts=[]; // Private original provenance, never a serialized receipt.
// Full live literal comparison, not an authority cache. Unsupported shapes use
// the original strict encoder, including its errors and JSON hook semantics.
function createEventBirthLiteralPin(text,encode){
    // Fixed implementation primitives, NOT cached object/permission results.
    var namesOf=Object.getOwnPropertyNames,descriptorOf=Object.getOwnPropertyDescriptor,
        symbolsOf=Object.getOwnPropertySymbols,prototypeOf=Object.getPrototypeOf,
        isArray=Array.isArray,hasOwn=Object.prototype.hasOwnProperty,objectTag=Object.prototype.toString,
        tagSymbol=typeof Symbol==='function'?Symbol.toStringTag:null;
    function compile(value){
        if(value===null||typeof value!=='object')return {literal:value};
        var keys=namesOf(value),array=isArray(value);
        if(array)keys=keys.filter(function(key){return key!=='length';});
        return {keys:keys,array:array,children:keys.map(function(key){return compile(value[key]);})};
    }
    var expected=compile(JSON.parse(text));
    return function(value){
        // Only serialization metadata is shared within THIS fresh traversal.
        // Inherited toJSON hooks must go through the original encoder.
        var checkedPrototypes=[];
        function noJsonHook(v){
            var proto=prototypeOf(v),depth=0;
            while(proto!==null){
                if(checkedPrototypes.indexOf(proto)>=0)return true;
                if(++depth>64||descriptorOf(proto,'toJSON')||tagSymbol&&descriptorOf(proto,tagSymbol))return false;
                checkedPrototypes.push(proto);proto=prototypeOf(proto);
            }
            return true;
        }
        function same(v,node){
            if(!node.keys)return v===node.literal&&(v!==0||1/v!==-Infinity);
            if(v===null||typeof v!=='object'||isArray(v)!==node.array)return false;
            if(typeof symbolsOf==='function'&&symbolsOf(v).length)return false;
            if(!noJsonHook(v)||objectTag.call(v)!==(node.array?'[object Array]':'[object Object]'))return false;
            var keys=namesOf(v),count=node.keys.length;
            if(keys.length!==count+(node.array?1:0))return false;
            if(node.array){
                var length=descriptorOf(v,'length');
                if(!length||length.value!==count)return false;
            }
            for(var i=0;i<count;i++){
                var key=node.keys[i];
                if(keys[i]!==key)return false;
                var descriptor=descriptorOf(v,key);
                if(!descriptor||!descriptor.enumerable||!hasOwn.call(descriptor,'value')||
                        !same(descriptor.value,node.children[i]))return false;
            }
            return true;
        }
        return same(value,expected)||encode(value)===text;
    };
}
function requireOriginalEventBirthSdkHost(host,studio,supplied){
    var row=eventBirthSdkHosts.filter(function(value){return value.host===host;})[0];
    if(!row||row.studio!==studio||row.supplied!==supplied)throw Error('Original SDK birth host provenance required');
    function pins(){
        Object.keys(row.methods).forEach(function(key){if(host[key]!==row.methods[key])throw Error('Original SDK birth host method replaced');});
        if(host.runtime!==row.runtime||row.runtime.completion!==row.completion)throw Error('Original SDK birth lifecycle replaced');
    }
    pins();row.authority();pins();var state=row.completion();
    if(state.completed!==true||state.failed!==false||row.host.originalReturn()!==row.returned()||!row.returned())
        throw Error('Original completed SDK birth root required');
    pins();
    return row.returned();
}
function claimOriginalEventPlacement(host,claimant){
    var row=eventBirthSdkHosts.filter(function(value){return value.host===host;})[0];
    if(!row||!claimant||(row.placement&&row.placement!==claimant))throw Error('Original Event placement already claimed');
    row.placement=claimant;
}
var createEventBirthSdkHost=(function(literalPinFactory){
return function createEventBirthSdkHost(studio,supplied,requireAuthority,verifyIntent) {
    if(supplied&&Object.prototype.hasOwnProperty.call(supplied,'native_mode'))
        throw Error('Native mode source preflight cannot use legacy raw Event host');
    function encode(value){
        var work=0;
        function check(v,stack,depth){
            if(++work>16000000||depth>64)throw Error('Existing contract traversal bound exceeded');
            if(v===null||typeof v==='string'||typeof v==='boolean')return;
            if(typeof v==='number'){if(!isFinite(v)||(v===0&&1/v===-Infinity))throw Error('Invalid contract number');return;}
            if(typeof v!=='object'||stack.indexOf(v)>=0)throw Error('Complete JSON contract required');
            if(typeof Object.getOwnPropertySymbols==='function'&&Object.getOwnPropertySymbols(v).length)throw Error('Symbol contract field');
            var keys=Object.getOwnPropertyNames(v);
            if(Array.isArray(v)){if(keys.length!==v.length+1)throw Error('Sparse/extra contract array');keys=[];
                for(var i=0;i<v.length;i++)keys.push(String(i));}
            stack.push(v);keys.forEach(function(key){var d=Object.getOwnPropertyDescriptor(v,key);
                if(!d||!d.enumerable||!Object.prototype.hasOwnProperty.call(d,'value'))throw Error('Hidden/accessor contract field');
                check(d.value,stack,depth+1);});stack.pop();
        }
        check(value,[],0);return JSON.stringify(value);
    }
    if(typeof createEventSupportReader!=='function'||typeof createEventSupportBirthAttempt!=='function'||
            typeof requireAuthority!=='function'||typeof verifyIntent!=='function')throw Error('Fixed repository birth components required');
    var project=studio&&studio.project,create=project&&project.create,lookup=project&&project.lookup;
    if(!project||typeof create!=='function'||typeof lookup!=='function')throw Error('Original project SDK factory unavailable');
    var text=encode(supplied),contract=JSON.parse(text),matchesContract=literalPinFactory(text,encode),
        operations=contract.creation_plan&&contract.creation_plan.operations;
    if(contract.kind!=='planned_new_playlist_mode_roles'||typeof contract.event_ref!=='string'||
            !/^op:[A-Za-z0-9_.-]{1,128}$/.test(contract.event_ref)||!Array.isArray(operations)||
            typeof contract.initialization_sha256!=='string'||!/^[0-9a-f]{64}$/.test(contract.initialization_sha256))
        throw Error('Original reviewed new Event contract required');
    var selected=operations.filter(function(op){return op.id===contract.event_ref.slice(3);});
    if(selected.length!==1||selected[0].type!=='create_event'||selected[0].enabled!==true||
            !selected[0].data||typeof selected[0].data.name!=='string'||!selected[0].data.name||
            typeof selected[0].data.parent_folder!=='string'||!selected[0].data.parent_folder||
            (selected[0].data.with_spatializer!==undefined&&selected[0].data.with_spatializer!==false))
        throw Error('Exact enabled Event operation required; unreviewed implicit spatializer refused');
    // spatializer=True remains supported by the existing public path, but this
    // six-core birth proof cannot excuse an unobserved effect object.
    var runtime=null,attempted=false,returned=null,rawErrors=[];
    var source=contract.source_evidence&&contract.source_evidence.project_identity;
    if(!source||typeof source.project_path!=='string'||typeof source.workspace_id!=='string'||
            typeof source.studio_version!=='string'||!/^\d+[.]\d+[.]\d+$/.test(source.studio_version))throw Error('Original source runtime identity required');
    function authority(){
        function pins(){if(studio.project!==project||project.create!==create||project.lookup!==lookup||!matchesContract(supplied)||!matchesContract(contract))
            throw Error('Original Event factory/contract changed');}
        pins();if(requireAuthority(contract)!==true)throw Error('Original consumed birth authority unavailable');pins();
        var v=studio.version,parts=source.studio_version.split('.').map(Number);
        if(project.filePath!==source.project_path||!project.workspace||project.workspace.id!==source.workspace_id||!v||
                v.productVersion!==parts[0]||v.majorVersion!==parts[1]||v.minorVersion!==parts[2])throw Error('Original birth source runtime differs');
        return true;
    }
    var reader=createEventSupportReader(studio,authority);
    var birthContract={initialization_sha256:contract.initialization_sha256,operation_id:contract.event_ref.slice(3)};
    runtime=createEventSupportBirthAttempt(birthContract,{
        requireAuthority:authority,readCovered:function(){return reader.readCovered();},
        lookupOriginal:function(id){return reader.lookupOriginal(id);},
        verifyIntent:function(receipt,intent){authority();var verified=verifyIntent(contract,receipt,intent);authority();return verified===true;},
        createEvent:function(){
            authority();if(attempted)throw Error('Original SDK birth cannot replay');attempted=true;
            try{returned=create.call(project,'Event');return returned;}
            catch(error){rawErrors.push(error);throw error;}
        }
    });
    var host={prepare:runtime.prepare,acceptIntent:runtime.acceptIntent,createOnce:runtime.createOnce,
        inspect:runtime.inspect,originalReturn:function(){return returned;},
        rawErrors:rawErrors,reader:reader,runtime:runtime};
    var methods={};['prepare','acceptIntent','createOnce','inspect','originalReturn'].forEach(function(key){methods[key]=host[key];});
    eventBirthSdkHosts.push({host:host,studio:studio,supplied:supplied,authority:authority,methods:methods,
        runtime:runtime,completion:runtime.completion,returned:function(){return returned;}});
    return host;
};
})(createEventBirthLiteralPin);
