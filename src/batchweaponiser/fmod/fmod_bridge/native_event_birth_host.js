/* Private fixed factory stage for native-wrapper observation. NOT an owner,
 * Bridge export, rollback capability or replacement for the raw creator.
 * Python/Metadata/scope admission remains mandatory and separate.
 */
var _nativeEventFactoryHosts=(function() {
    /* Private expected DATA proof; never Token, lease or SDK observation. */
    var createOwnedPlanDataProofFactory=(function(global){
        'use strict';
        var object=Object,array=Array,json=JSON,func=Function,string=String,regexp=RegExp,symbol=typeof Symbol==='function'?Symbol:null;
        var descriptor=object.getOwnPropertyDescriptor,names=object.getOwnPropertyNames,
            symbols=object.getOwnPropertySymbols,prototype=object.getPrototypeOf,
            freeze=object.freeze,frozen=object.isFrozen,extensible=object.isExtensible,
            define=object.defineProperty,isArray=array.isArray,parse=json.parse,stringify=json.stringify,
            call=func.prototype.call,bind=func.prototype.bind,hasOwn=object.prototype.hasOwnProperty,
            character=string.prototype.charCodeAt,functionText=func.prototype.toString;
        var objectProto=object.prototype,arrayProto=array.prototype,tag=symbol&&symbol.toStringTag;
        var dependencies=[[global,'Object',object],[global,'Array',array],[global,'JSON',json],
            [global,'Function',func],[global,'String',string],[global,'Symbol',symbol],
            [object,'getOwnPropertyDescriptor',descriptor],[object,'getOwnPropertyNames',names],
            [object,'getOwnPropertySymbols',symbols],[object,'getPrototypeOf',prototype],
            [object,'freeze',freeze],[object,'isFrozen',frozen],[object,'isExtensible',extensible],
            [object,'defineProperty',define],[array,'isArray',isArray],[json,'parse',parse],[json,'stringify',stringify],
            [object,'prototype',objectProto],[array,'prototype',arrayProto],
            [func.prototype,'call',call],[func.prototype,'bind',bind],[func.prototype,'toString',functionText],
            [objectProto,'hasOwnProperty',hasOwn],[string.prototype,'charCodeAt',character],
            [global,'RegExp',regexp],[regexp.prototype,'test',regexp.prototype.test]];
        var available=!!(global&&symbol),own=null,charCode=null,sourceOf=null;
        for(var n=6;n<17;n++)if(typeof dependencies[n][2]!=='function')available=false;
        if(typeof call!=='function'||typeof bind!=='function'||typeof hasOwn!=='function'||
                typeof character!=='function'||typeof functionText!=='function')available=false;
        if(available){own=call.bind(hasOwn);charCode=call.bind(character);sourceOf=call.bind(functionText);}
        var MAX_WORK=16000000,MAX_DEPTH=64,MAX_TEXT_BYTES=64*1024*1024;
        function requireCurrent(){
            if(!available)throw Error('Owned plan primitives unavailable');
            for(var i=0;i<dependencies.length;i++){
                var row=dependencies[i],d=descriptor(row[0],row[1]);
                if(!d||!own(d,'value')||d.value!==row[2])throw Error('Owned plan implementation dependency changed');
            }
            if(prototype(objectProto)!==null||prototype(arrayProto)!==objectProto)
                throw Error('Owned plan shared prototype chain changed');
            if(descriptor(objectProto,'toJSON')||descriptor(arrayProto,'toJSON')||
                    descriptor(objectProto,tag)||descriptor(arrayProto,tag))
                throw Error('Owned plan shared serialization prototype changed');
        }
        function byteLength(text){
            var size=0;
            for(var i=0;i<text.length;i++){
                var c=charCode(text,i);
                if(c<128)size++;else if(c<2048)size+=2;
                else if(c>=55296&&c<=56319&&i+1<text.length&&charCode(text,i+1)>=56320&&charCode(text,i+1)<=57343){size+=4;i++;}
                else size+=3;
                if(size>MAX_TEXT_BYTES)return size;
            }
            return size;
        }
        function requireDenseArray(value,keys){
            var length=descriptor(value,'length');
            if(!length||!own(length,'value')||typeof length.value!=='number'||length.value<0||
                    length.value>MAX_WORK||keys.length!==length.value+1||keys[length.value]!=='length')
                throw Error('Owned plan sparse/extra array refused');
            // A hole balanced by an unrelated field is not a dense array. Every
            // index must be an own data slot, so later prototype writes cannot
            // change the supposedly immutable value's observable contents.
            for(var i=0;i<length.value;i++){
                if(keys[i]!==''+i)throw Error('Owned plan sparse/extra array refused');
                var entry=descriptor(value,''+i);
                if(!entry||!entry.enumerable||!own(entry,'value'))throw Error('Owned plan sparse/extra array refused');
            }
        }
        return function createOwnedPlanDataProofFactory(){
            if(arguments.length!==0)throw Error('Owned plan factory takes no caller hooks');
            try{
                requireCurrent();
                // Trusted fixed-module-load primitives, not an interpreter sandbox.
                // Ordinary replacements before load do not qualify either.
                var nativePattern=/^function(?:\s+[^()]*)?\([^)]*\)\s*\{\s*\[native code\]\s*\}$/;
                if(!nativePattern.test(sourceOf(parse))||!nativePattern.test(sourceOf(stringify))||
                        !nativePattern.test(sourceOf(freeze)))return null;
            }catch(error){return null;}
            function fromText(text){
                if(arguments.length!==1||typeof text!=='string')throw Error('Exact owned plan JSON text required');
                requireCurrent();
                if(byteLength(text)>MAX_TEXT_BYTES)return null; // Qualification only; caller keeps legacy path.
                var parsed=parse(text),work=0;
                function copy(v,depth){
                    if(++work>MAX_WORK||depth>MAX_DEPTH)throw Error('Owned plan original traversal bound exceeded');
                    if(v===null||typeof v==='string'||typeof v==='boolean')return v;
                    if(typeof v==='number'){
                        if(v!==v||v===Infinity||v===-Infinity||v===0&&1/v===-Infinity)throw Error('Invalid owned plan number');
                        return v;
                    }
                    if(typeof v!=='object')throw Error('Complete owned JSON literal required');
                    var a=isArray(v),keys=names(v),result=a?[]:{};
                    if(prototype(v)!==(a?arrayProto:objectProto)||symbols(v).length||descriptor(v,'toJSON'))
                        throw Error('Owned plan literal prototype or hook refused');
                    if(a)requireDenseArray(v,keys);
                    for(var i=0;i<keys.length;i++){
                        var key=keys[i],d=descriptor(v,key);
                        if(a&&key==='length')continue;
                        if(!d||!d.enumerable||!own(d,'value'))throw Error('Owned plan accessor/hidden field refused');
                        define(result,key,{value:copy(d.value,depth+1),writable:true,enumerable:true,configurable:true});
                    }
                    return result;
                }
                // Never freeze/adopt the parser's result, even if a compromised
                // startup parser returned an external ordinary object. Native
                // primitive integrity is still a runtime qualification assumption.
                var value=copy(parsed,0);requireCurrent();work=0;
                function seal(v,depth){
                    if(++work>MAX_WORK||depth>MAX_DEPTH)throw Error('Owned plan original traversal bound exceeded');
                    if(v===null||typeof v==='string'||typeof v==='boolean')return;
                    if(typeof v==='number'){
                        if(v!==v||v===Infinity||v===-Infinity||v===0&&1/v===-Infinity)throw Error('Invalid owned plan number');
                        return;
                    }
                    if(typeof v!=='object')throw Error('Complete owned JSON literal required');
                    var a=isArray(v),keys=names(v);
                    if(prototype(v)!==(a?arrayProto:objectProto)||symbols(v).length||descriptor(v,'toJSON'))
                        throw Error('Owned plan literal prototype or hook refused');
                    if(a)requireDenseArray(v,keys);
                    for(var i=0;i<keys.length;i++){
                        var key=keys[i],d=descriptor(v,key);
                        if(a&&key==='length')continue;
                        if(!d||!d.enumerable||!own(d,'value'))throw Error('Owned plan accessor/hidden field refused');
                        seal(d.value,depth+1);
                    }
                    freeze(v);
                    if(extensible(v)!==false||frozen(v)!==true)throw Error('Owned plan freeze did not close the value');
                    for(var j=0;j<keys.length;j++){
                        var after=descriptor(v,keys[j]);
                        if(!after||!own(after,'value')||after.writable!==false||after.configurable!==false)
                            throw Error('Owned plan descriptor freeze proof failed');
                    }
                }
                // No caller callbacks or external objects enter this construction.
                seal(value,0);requireCurrent();
                if(stringify(value)!==text)throw Error('Canonical complete owned plan text required');
                requireCurrent();
                var failed=false;
                function matches(candidate,independentText){
                    if(failed)throw Error('Failed owned plan proof cannot continue');
                    try{
                        requireCurrent();
                        var same=arguments.length===2&&candidate===value&&(candidate!==0||1/candidate!==-Infinity)&&
                            typeof independentText==='string'&&independentText===text;
                        requireCurrent();return same;
                    }catch(error){failed=true;throw error;}
                }
                var proof={value:value,text:text,matches:matches};
                freeze(proof);
                if(!frozen(proof)||extensible(proof))throw Error('Owned plan proof interface was not frozen');
                return proof;
            }
            var api={fromText:fromText};freeze(api);
            if(!frozen(api)||extensible(api))return null;
            return api;
        };
    })(this);
    /* Private owned callback view. Targets and handlers never escape; mutation
     * attempts fail closed even if the callback catches the original exception. */
    var createReadonlyContractCandidate=(function(global,ownedFactory){
        'use strict';
        var NativeProxy=global.Proxy,descriptor=Object.getOwnPropertyDescriptor,
            names=Object.getOwnPropertyNames,symbols=Object.getOwnPropertySymbols,
            define=Object.defineProperty,freeze=Object.freeze,isArray=Array.isArray,
            objectProto=Object.prototype,arrayProto=Array.prototype,
            own=Function.prototype.call.bind(Object.prototype.hasOwnProperty);
        // Startup native primitives are a qualification assumption, not a sandbox
        // against a compromised interpreter or a preloaded native-looking Proxy.
        var nativeProxy=typeof NativeProxy==='function'&&
            /^function(?:\s+[^()]*)?\([^)]*\)\s*\{\s*\[native code\]\s*\}$/.test(Function.prototype.toString.call(NativeProxy));
        function snapshot(proto){
            var keys=names(proto),syms=symbols(proto),rows=[];
            for(var i=0;i<keys.length;i++)rows.push([keys[i],descriptor(proto,keys[i])]);
            for(var j=0;j<syms.length;j++)rows.push([syms[j],descriptor(proto,syms[j])]);
            return {keys:keys,syms:syms,rows:rows};
        }
        var baseline=typeof symbols==='function'?[snapshot(objectProto),snapshot(arrayProto)]:null;
        function sameDescriptor(a,b){
            if(!a||!b)return a===b;
            // These are genuine native descriptor results, never caller DTOs.
            // Data descriptors own value/writable; accessors own get/set; both
            // own enumerable/configurable. Do not read fields of the other kind.
            var data=own(a,'value');
            return data===own(b,'value')&&a.enumerable===b.enumerable&&a.configurable===b.configurable&&
                (data?a.value===b.value&&a.writable===b.writable:a.get===b.get&&a.set===b.set);
        }
        function prototypes(){
            if(!baseline||!nativeProxy)throw Error('Readonly contract primitives changed');
            // Validate ordinary prototypes BEFORE a contextified global lookup.
            // Poisoned descriptor fields can abort Node's VM descriptor callback.
            for(var p=0;p<2;p++){
                var proto=p?arrayProto:objectProto,expected=baseline[p],keys=names(proto),syms=symbols(proto);
                if(keys.length!==expected.keys.length||syms.length!==expected.syms.length)throw Error('Readonly contract prototype fields changed');
                for(var i=0;i<keys.length;i++)if(keys[i]!==expected.keys[i])throw Error('Readonly contract prototype keys changed');
                for(var j=0;j<syms.length;j++)if(syms[j]!==expected.syms[j])throw Error('Readonly contract prototype symbols changed');
                for(var n=0;n<expected.rows.length;n++){
                    var row=expected.rows[n],d=descriptor(proto,row[0]),old=row[1];
                    if(!sameDescriptor(d,old))
                        throw Error('Readonly contract prototype descriptor changed');
                }
            }
            var slot=descriptor(global,'Proxy');
            if(!slot||!own(slot,'value')||slot.value!==NativeProxy)throw Error('Readonly contract primitives changed');
        }
        return function(text){
            if(arguments.length!==1||typeof text!=='string')throw Error('Exact readonly contract text required');
            try{prototypes();}catch(error){return null;}
            var owner=ownedFactory();if(!owner)return null;
            var proof=owner.fromText(text);if(!proof)return null;
            if(proof.value===null||typeof proof.value!=='object')throw Error('Readonly contract object root required');
            var failed=false;
            function refuse(){failed=true;throw Error('Owned callback contract mutation refused');}
            var handlers={set:refuse,defineProperty:refuse,deleteProperty:refuse,setPrototypeOf:refuse,preventExtensions:refuse};
            freeze(handlers);
            function copy(value){
                if(value===null||typeof value!=='object')return value;
                var target=isArray(value)?[]:{},keys=names(value);
                for(var i=0;i<keys.length;i++){
                    var key=keys[i];if(isArray(value)&&key==='length')continue;
                    define(target,key,{value:copy(descriptor(value,key).value),enumerable:true,writable:true,configurable:true});
                }
                freeze(target);return new NativeProxy(target,handlers);
            }
            var value=copy(proof.value);
            function matches(candidate,independentText){
                if(failed)throw Error('Failed readonly contract cannot continue');
                try{
                    prototypes();
                    if(!proof.matches(proof.value,text))throw Error('Owned callback DATA proof changed');
                    var result=arguments.length===2&&candidate===value&&independentText===text;
                    prototypes();return result;
                }catch(error){failed=true;throw error;}
            }
            if(!matches(value,text)||JSON.stringify(value)!==text)throw Error('Readonly contract construction differs');
            return freeze({value:value,text:text,matches:matches});
        };
    })(this,createOwnedPlanDataProofFactory);
/* Private closed producer/consumer. No supplied proof, permission or SDK cache. */
var createOwnedWireRegistryCandidate=(function(global,readonlyFactory){
    'use strict';
    var MapType=global.WeakMap,SetType=global.WeakSet,descriptor=Object.getOwnPropertyDescriptor,
        freeze=Object.freeze,call=Function.prototype.call,bind=Function.prototype.bind,
        source=Function.prototype.toString,ownMethod=Object.prototype.hasOwnProperty,objectProto=Object.prototype;
    var mapGet=MapType&&MapType.prototype.get,mapSet=MapType&&MapType.prototype.set,
        setHas=SetType&&SetType.prototype.has,setAdd=SetType&&SetType.prototype.add;
    var sourceOf=typeof call==='function'&&typeof bind==='function'?call.bind(source):null;
    function nativeFunction(value){return typeof value==='function'&&sourceOf&&
        /^function(?:\s+[^()]*)?\([^)]*\)\s*\{\s*\[native code\]\s*\}$/.test(sourceOf(value));}
    var available=nativeFunction(MapType)&&nativeFunction(SetType)&&nativeFunction(mapGet)&&
        nativeFunction(mapSet)&&nativeFunction(setHas)&&nativeFunction(setAdd)&&nativeFunction(descriptor)&&nativeFunction(freeze)&&nativeFunction(ownMethod);
    var get=available?call.bind(mapGet):null,set=available?call.bind(mapSet):null,
        has=available?call.bind(setHas):null,add=available?call.bind(setAdd):null,own=available?call.bind(ownMethod):null;
    var impactFields=['value','get','set','writable','enumerable','configurable'],impactRows=[];
    if(available)for(var impact=0;impact<impactFields.length;impact++)impactRows.push(descriptor(objectProto,impactFields[impact]));
    function sameDescriptor(a,b){
        if(!a||!b)return a===b;
        // Native descriptor shape determines which fields are own data.
        var data=own(a,'value');
        return data===own(b,'value')&&a.enumerable===b.enumerable&&a.configurable===b.configurable&&
            (data?a.value===b.value&&a.writable===b.writable:a.get===b.get&&a.set===b.set);
    }
    var dependencies=available?[[global,'WeakMap',MapType],[global,'WeakSet',SetType],
        [MapType.prototype,'get',mapGet],[MapType.prototype,'set',mapSet],
        [SetType.prototype,'has',setHas],[SetType.prototype,'add',setAdd],
        [Object,'getOwnPropertyDescriptor',descriptor],[Object,'freeze',freeze],
        [Function.prototype,'call',call],[Function.prototype,'bind',bind],
        [Function.prototype,'toString',source],[objectProto,'hasOwnProperty',ownMethod]]:[];
    return function(){
        if(arguments.length!==0)throw Error('No caller producer or proof accepted');
        if(!available)return null;
        var rows=new MapType(),failed=false,busy=false;
        function pin(){
            if(failed)throw Error('Failed owned encoding registry cannot continue');
            try{
                // Check ordinary prototype descriptor fields before ANY
                // contextified global descriptor, which may otherwise abort.
                for(var field=0;field<impactFields.length;field++)
                    if(!sameDescriptor(descriptor(objectProto,impactFields[field]),impactRows[field]))
                        throw Error('Owned encoding descriptor prototype changed');
                for(var i=0;i<dependencies.length;i++){
                    var row=dependencies[i],slot=descriptor(row[0],row[1]);
                    if(!slot||!own(slot,'value')||slot.value!==row[2])throw Error('Owned encoding registry dependency changed');
                }
            }catch(error){failed=true;throw error;}
        }
        function live(){
            pin();
            if(busy){failed=true;throw Error('Owned encoding registry cannot reenter');}
        }
        function create(text){
            live();
            if(arguments.length!==1||typeof text!=='string')throw Error('Only fixed text can create owned DATA');
            busy=true;
            try{
                var proof=readonlyFactory(text);
                pin();
                if(failed)throw Error('Owned encoding producer failed');
                if(!proof)return null;
                if(!proof.matches(proof.value,text))throw Error('Original readonly producer differs');
                pin();
                set(rows,proof.value,{proof:proof,encoders:new SetType(),failed:false});
                pin();
                return proof;
            }catch(error){failed=true;throw error;}
            finally{busy=false;}
        }
        function encode(value,originalEncoder){
            live();
            if(arguments.length!==2||typeof originalEncoder!=='function')throw Error('Fixed original encoder required');
            if(value===null||(typeof value!=='object'&&typeof value!=='function'))return null;
            var row=get(rows,value);
            if(!row)return null; // No properties/traps of unowned values are read.
            busy=true;
            try{
                if(row.failed||!row.proof.matches(value,row.proof.text))throw Error('Owned encoding DATA unavailable');
                if(!has(row.encoders,originalEncoder)){
                    var encoded=originalEncoder(value);
                    pin();
                    if(failed||row.failed||encoded!==row.proof.text||!row.proof.matches(value,row.proof.text))
                        throw Error('Original owned wire qualification failed');
                    add(row.encoders,originalEncoder);
                }
                if(failed||row.failed||!row.proof.matches(value,row.proof.text))throw Error('Owned encoding proof changed');
                pin();
                return row.proof.text;
            }catch(error){row.failed=true;throw error;}
            finally{busy=false;}
        }
        return freeze({create:create,encode:encode});
    };
})(this,createReadonlyContractCandidate);

var ownedWireRegistry=createOwnedWireRegistryCandidate();
function implementation(studio, supplied, requireAuthority, verifyIntent, full) {
    var work;
    function copy(value) {
        work=0;
        function visit(v,depth,stack) {
            if(++work>16000000||depth>64)throw Error('Native birth DATA bound exceeded');
            if(v===null||typeof v==='string'||typeof v==='boolean')return v;
            if(typeof v==='number') {
                if(!isFinite(v)||(v===0&&1/v===-Infinity))throw Error('Invalid native birth DATA number');
                return v;
            }
            if(typeof v!=='object'||stack.indexOf(v)>=0)throw Error('Literal native birth DATA required');
            if(typeof Object.getOwnPropertySymbols==='function'&&Object.getOwnPropertySymbols(v).length)
                throw Error('Symbol native birth DATA refused');
            var array=Array.isArray(v),keys=Object.getOwnPropertyNames(v),out=array?[]:Object.create(null);
            if(array) {
                if(keys.length!==v.length+1)throw Error('Sparse/extra native birth DATA array');
                keys=[];for(var i=0;i<v.length;i++)keys.push(String(i));
            }
            stack.push(v);
            keys.sort().forEach(function(key) {
                var d=Object.getOwnPropertyDescriptor(v,key);
                if(!d||!d.enumerable||!Object.prototype.hasOwnProperty.call(d,'value'))
                    throw Error('Hidden/accessor native birth DATA refused');
                out[key]=visit(d.value,depth+1,stack);
            });
            stack.pop();return out;
        }
        return visit(value,0,[]);
    }
    function text(value){return JSON.stringify(copy(value));}
    function same(a,b){return text(a)===text(b);}
    var contractText=text(supplied),readonly=ownedWireRegistry?ownedWireRegistry.create(contractText):createReadonlyContractCandidate(contractText),
        contract=readonly?readonly.value:copy(supplied),project=studio&&studio.project;
    if(!full&&Object.prototype.hasOwnProperty.call(contract,'native_birth'))
        throw Error('Full native birth requirements need a matching writer; refused before factory');
    var create=project&&project.create,lookup=project&&project.lookup;
    var eventModel=full&&project&&project.model&&project.model.Event;
    var findEvents=eventModel&&eventModel.findInstances;
    var readerFactory=typeof createEventSupportObservationReader==='function'?createEventSupportObservationReader:null;
    if(!project||typeof create!=='function'||typeof lookup!=='function'||!readerFactory||
            typeof requireAuthority!=='function'||typeof verifyIntent!=='function')
        throw Error('Fixed native factory/reader/authority/receipt components required');
    var source=contract.source_evidence&&contract.source_evidence.project_identity;
    var ops=contract.creation_plan&&contract.creation_plan.operations;
    if(contract.kind!=='planned_new_playlist_mode_roles'||!/^op:[A-Za-z0-9_.-]{1,128}$/.test(contract.event_ref)||
            typeof contract.initialization_sha256!=='string'||!/^[0-9a-f]{64}$/.test(contract.initialization_sha256)||
            !source||typeof source.project_path!=='string'||typeof source.workspace_id!=='string'||
            typeof source.studio_version!=='string'||!/^\d+[.]\d+[.]\d+$/.test(source.studio_version)||!Array.isArray(ops))
        throw Error('Reviewed bound native Event operation required');
    var selected=ops.filter(function(op){return op.id===contract.event_ref.slice(3);});
    if(selected.length!==1||selected[0].type!=='create_event'||selected[0].enabled!==true||
            !selected[0].data||typeof selected[0].data.name!=='string'||!selected[0].data.name||
            typeof selected[0].data.parent_folder!=='string'||!selected[0].data.parent_folder||
            (selected[0].data.with_spatializer!==undefined&&selected[0].data.with_spatializer!==false))
        throw Error('Exact enabled native Event operation required; implicit spatializer refused');
    var native=contract.native_birth,parentRaw=null;
    var roles={event:'Event',timeline:'Timeline',master_track:'MasterTrack',mixer:'EventMixer',
        master_bus:'EventMixerMaster',mixer_input:'MixerInput',automatable_properties:'EventAutomatableProperties',
        marker_track:'MarkerTrack',master_effect_chain:'MixerBusEffectChain',master_panner:'MixerBusPanner',
        input_effect_chain:'MixerBusEffectChain',input_panner:'MixerBusPanner'};
    if(full) {
        function keys(value,expected){return value&&typeof value==='object'&&!Array.isArray(value)&&same(Object.keys(value).sort(),expected.slice().sort());}
        if(!keys(native,['schema','kind','profile','event_ref','candidate_roles','before_sha256','runtime_identity','parent','output','append_scope','deletions'])||
                native.schema!==1||native.kind!=='native_event_creation_requirements_v1'||['native_creation','native_playlist'].indexOf(native.profile)<0||
                native.event_ref!==contract.event_ref||!same(native.candidate_roles,roles)||!same(native.deletions,[])||
                typeof native.before_sha256!=='string'||!/^[0-9a-f]{64}$/.test(native.before_sha256)||
                !keys(native.runtime_identity,['project','workspace','application','version'])||
                !keys(native.parent,['ref','id','entity'])||!keys(native.output,['ref','id','entity'])||
                native.parent.ref!==selected[0].data.parent_folder||native.parent.ref.indexOf('op:')===0||
                ['EventFolder','MasterEventFolder'].indexOf(native.parent.entity)<0||native.output.entity!=='MixerMaster'||
                native.parent.id===native.output.id||native.output.ref!=='bus:/'&&native.output.ref!==native.output.id||
                !same(native.append_scope,[{id:native.parent.id,entity:native.parent.entity,field:'items',child_role:'event'},
                    {id:native.output.id,entity:native.output.entity,field:'input',child_role:'mixer_input'}])||
                !contract.creation_scope||contract.creation_scope.buses.indexOf(native.output.ref)<0||
                !contract.creation_scope.create_under.some(function(row){return row.ref===native.parent.ref&&row.types.indexOf('Event')>=0;}))
            throw Error('Exact independently authorized full native creation contract required');
    }
    var phase='new',failed=false,observed=false,busy=false,attempted=false,returned=null;
    var factoryIdentity=null,steps=[],factoryCensuses=[];
    var returnedIdentity=null,before=null,intent=null,accepted=null,after=null,rawErrors=[],reader,api,methods;
    function pins() {
        if(failed)throw Error('Failed native birth cannot continue');
        if(studio.project!==project||project.create!==create||project.lookup!==lookup||
                createEventSupportObservationReader!==readerFactory||text(supplied)!==contractText||
                !(readonly?readonly.matches(contract,contractText):text(contract)===contractText))
            throw Error('Native factory/source contract changed');
        if(methods)Object.keys(methods).forEach(function(key){if(api[key]!==methods[key])throw Error('Native birth method replaced');});
        var version=studio.version,parts=source.studio_version.split('.').map(Number);
        if(project.filePath!==source.project_path||!project.workspace||project.workspace.id!==source.workspace_id||!version||
                version.productVersion!==parts[0]||version.majorVersion!==parts[1]||version.minorVersion!==parts[2])
            throw Error('Native birth runtime differs from original source');
        if(full&&(!studio.application||!same(native.runtime_identity,{project:project.filePath,workspace:project.workspace.id,
                application:studio.application.filePath,version:[version.productVersion,version.majorVersion,version.minorVersion,version.buildNumber]})))
            throw Error('Full native creation runtime/build changed');
        if(full&&(project.model.Event!==eventModel||eventModel.findInstances!==findEvents))
            throw Error('Original current-project Event census API changed');
    }
    function authority() {
        pins();if(requireAuthority(contract)!==true)throw Error('Original consumed native birth authority unavailable');pins();return true;
    }
    function verify(receipt) {
        // A trusted verifier may retain its arguments. Never lend it the owned
        // intent/receipt tree: subsequent SDK stages must not adopt such edits.
        authority();var receiptData=copy(receipt),intentData=copy(intent);
        var original=text(receiptData),intentText=text(intentData);
        if(verifyIntent(contract,receiptData,intentData)!==true)throw Error('Original durable native intent unavailable');
        pins();if(text(receiptData)!==original||text(intentData)!==intentText)throw Error('Native intent/receipt changed during verification');
        authority();
    }
    reader=readerFactory(studio,authority,full?native.profile:undefined);
    var read=reader.readObservation;
    function capture() {
        authority();if(reader.readObservation!==read)throw Error('Native observation reader replaced');
        var frame=read().evidence;
        // No further owning callback after the reader's complete terminal reread.
        pins();return copy(frame);
    }
    function comparable(frame) {
        return {passes:frame.passes,terminal:frame.terminal_objects,coverage:frame.coverage,
            identity:frame.identity_observations,encoding:frame.identity_observation_encoding,
            defaults:frame.default_metadata_complete,unavailable:frame.unavailable_default_observations};
    }
    function identity(object) {
        function once() {
            if(!object)throw Error('Original native factory return missing');
            var row={id:object.id,entity:object.entity,isValid:object.isValid};
            if(typeof row.id!=='string'||!/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/.test(row.id)||
                    typeof row.entity!=='string'||typeof row.isValid!=='boolean')throw Error('Original native factory return malformed');
            return row;
        }
        pins();var first=once(),second=once();pins();
        if(!same(first,second))throw Error('Original native factory return identity drifted');return first;
    }
    function delta() {
        var old=Object.create(null),now=Object.create(null),ids=[];
        before.passes[0].objects.forEach(function(row){old[row.id]=row;});
        after.passes[0].objects.forEach(function(row){now[row.id]=row;});
        if(!same(before.passes[0].documents,after.passes[0].documents)||
                !same(before.identity_observations[0].identity,after.identity_observations[0].identity))
            throw Error('Native model/runtime changed across factory call');
        if(!full)Object.keys(old).forEach(function(id){if(!now[id]||!same(old[id],now[id]))throw Error('Existing native covered object changed');});
        var root=now[returnedIdentity.id];
        if(old[returnedIdentity.id]||returnedIdentity.entity!=='Event'||!returnedIdentity.isValid||!root||
                !same(returnedIdentity,{id:root.id,entity:root.entity,isValid:root.isValid}))
            throw Error('Original factory returned old/invalid/non-Event identity');
        function one(row,key,entity) {
            var relation=row.relationships[key],target=relation&&relation.destinations&&relation.destinations[0];
            var value=target&&now[target.id];
            if(!relation||relation.cardinality!=='ToOne'||relation.destinations.length!==1||!value||
                    value.entity!==entity||value.isValid!==true||!same(target,{id:value.id,entity:value.entity,isValid:true}))
                throw Error('Native support relation differs: '+key);return value;
        }
        var timeline=one(root,'timeline','Timeline'),track=one(root,'masterTrack','MasterTrack');
        var mixer=one(root,'mixer','EventMixer'),input=one(root,'mixerInput','MixerInput');
        var master=one(track,'mixerGroup','EventMixerMaster');
        if(one(mixer,'masterBus','EventMixerMaster').id!==master.id)throw Error('Native master bus differs');
        [timeline,track,mixer,input].forEach(function(row){if(one(row,'event','Event').id!==root.id)throw Error('Native support owner differs');});
        if(one(master,'groupTrack','MasterTrack').id!==track.id||one(master,'mixer','EventMixer').id!==mixer.id)
            throw Error('Native master reciprocal owner differs');
        var selectedRoles=[root,timeline,track,mixer,master,input];
        if(full) {
            var markers=root.relationships.markerTracks,target=markers&&markers.destinations&&markers.destinations[0],marker=target&&now[target.id];
            if(!markers||markers.cardinality!=='ToMany'||markers.destinations.length!==1||!marker||marker.entity!=='MarkerTrack'||
                    !same(target,{id:marker.id,entity:marker.entity,isValid:true}))throw Error('Exact single native MarkerTrack role required');
            var auto=one(root,'automatableProperties','EventAutomatableProperties');
            var masterChain=one(master,'effectChain','MixerBusEffectChain'),masterPanner=one(master,'panner','MixerBusPanner');
            var inputChain=one(input,'effectChain','MixerBusEffectChain'),inputPanner=one(input,'panner','MixerBusPanner');
            [[auto,'event',root],[marker,'event',root],[masterChain,'bus',master],[masterPanner,'bus',master],
                [inputChain,'bus',input],[inputPanner,'bus',input]].forEach(function(edge){
                if(one(edge[0],edge[1],edge[2].entity).id!==edge[2].id)
                    throw Error('Native support reciprocal owner differs: '+edge[1]);
            });
            selectedRoles=selectedRoles.concat([auto,marker,masterChain,masterPanner,inputChain,inputPanner]);
            if(one(root,'folder',native.parent.entity).id!==native.parent.id||one(input,'output',native.output.entity).id!==native.output.id||
                    !root.properties.name||root.properties.name.value!==selected[0].data.name)
                throw Error('Native created name/folder/output differs from reviewed plan');
            Object.keys(old).forEach(function(id){
                if(!now[id])throw Error('Existing native object disappeared');
                if(same(old[id],now[id]))return;
                var field=id===native.parent.id?'items':id===native.output.id?'input':null;
                var child=field==='items'?root:input,prior=field&&old[id].relationships[field];
                if(!prior||prior.cardinality!=='ToMany'||prior.destinations.some(function(row){return row.id===child.id;}))
                    throw Error('Unreviewed native existing-object change');
                var expected=copy(old[id]),link={id:child.id,entity:child.entity,isValid:true};
                expected.relationships[field].destinations.push(copy(link));expected.relationships[field].direct.push(copy(link));
                if(!prior.ordered)['destinations','direct'].forEach(function(key){expected.relationships[field][key].sort(function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;});});
                if(!same(expected,now[id]))throw Error('Native append changed other fields/order/metadata');
            });
        }
        selectedRoles.forEach(function(row){if(ids.indexOf(row.id)>=0)throw Error('Reused native support identity');ids.push(row.id);});
        if(!same(Object.keys(now).filter(function(id){return !old[id];}).sort(),ids.slice().sort()))
            throw Error('Unaccounted native covered object');
        if(full)selectedRoles.forEach(function(row){Object.keys(row.relationships).forEach(function(field){
            row.relationships[field].destinations.forEach(function(target){
                if(ids.indexOf(target.id)>=0)return;
                if(row.id===root.id&&field==='folder'&&target.id===native.parent.id)return;
                if(row.id===input.id&&field==='output'&&target.id===native.output.id)return;
                throw Error('Unreviewed native external link');
            });
        });});
    }
    function inspect() {
        var result={schema:full?2:1,kind:full?'native-event-creation-observation-v1':'native-factory-observation-v1',phase:phase,failed:failed,
            attempted:attempted,factory_return_observed:observed,returned_identity:returnedIdentity,
            before:before,after:after,intent:intent,accepted:accepted,
            partial_captures:reader.rawCaptures.map(function(row){return row.evidence;}),
            writes_may_have_applied:attempted,state_uncertain:attempted&&(!observed||failed),
            state_uncertainty_scope:full?'native-creation-observation-only':'factory-observation-only',project_state_uncertain:true,
            original_factory_call_recorded:attempted,independent_data_review_required:true,
            causal_creation_verified:false,authorization_verified:false,metadata_verified:false,
            whole_project_census_verified:false,rollback_authorized:false,release_authorized:false,
            native_qualified:false,public_execution_qualified:false,write_hash:null};
        if(full){result.factory_return_identity=factoryIdentity;result.creation_steps=steps;result.factory_censuses=factoryCensuses;}
        return copy(result);
    }
    function guarded(body) {return function() {
        if(failed||observed)throw Error('Native factory stage cannot replay or continue');
        if(busy){failed=true;var reentry=Error('Native factory stage reentry refused');rawErrors.push(reentry);throw reentry;}
        busy=true;
        try{return body.apply(null,arguments);}catch(error) {
            failed=true;rawErrors.push(error);
            try{if(error!==null&&(typeof error==='object'||typeof error==='function'))error.nativeBirthObservation=inspect();}
            catch(diagnostic){rawErrors.push(diagnostic);}
            throw error;
        }finally{busy=false;}
    };}
    api={inspect:inspect,originalReturn:function(){return returned;},rawErrors:rawErrors};
    api.prepare=guarded(function() {
        if(phase!=='new')throw Error('Native birth already prepared');phase='prepare';before=capture();
        // Veto only: neither absent text nor document defaults authorize a
        // factory shape. Known unhandled native roles must fail BEFORE create,
        // rather than leave an avoidable partial birth for Metadata to reject.
        var missing=full?{}:{EventAutomatableProperties:true,MarkerTrack:true,MixerBusEffectChain:true,MixerBusPanner:true};
        before.passes[0].objects.forEach(function(row){Object.keys(row.relationships).forEach(function(field){
            row.relationships[field].destinations.forEach(function(target){if(missing[target.entity])
                throw Error('Uncovered native creation support before factory: '+target.entity);});});});
        Object.keys(before.passes[0].documents).forEach(function(entity){
            before.passes[0].documents[entity].split('\n').forEach(function(line){
                Object.keys(missing).forEach(function(type){
                    if(line.indexOf('relationship name:')>=0&&line.indexOf('destinationType: '+type+',')>=0)
                        throw Error('Uncovered native model support before factory: '+type);
                });
            });
        });
        if(full) {
            var old={};before.passes[0].objects.forEach(function(row){old[row.id]=row;});
            if(Object.prototype.hasOwnProperty.call(contract,'native_members')){
                var members=contract.native_members;
                if(native.profile!=='native_playlist'||!keys(members,['schema','kind','container_ref','operations','deletions'])||
                        members.schema!==1||members.kind!=='native_playlist_members_requirements_v1'||
                        members.container_ref!==contract.container_ref||!same(members.deletions,[])||
                        !Array.isArray(members.operations)||!members.operations.length||members.operations.length>500)
                    throw Error('Exact native member preflight contract required before Event factory');
                members.operations.forEach(function(member){
                    if(!keys(member,['operation_id','audio','steps'])||!keys(member.audio,['ref','id','entity'])||
                            !same(member.steps,['create_sound','attach_sound','set_audio','set_name'])||
                            member.audio.entity!=='AudioFile'||contract.creation_scope.audio_refs.indexOf(member.audio.ref)<0)
                        throw Error('Exact independently allowed native member audio preflight required');
                    var audio=old[member.audio.id],resolved=lookup.call(project,member.audio.ref);
                    if(!audio||audio.entity!=='AudioFile'||audio.isValid!==true||
                            !same(identity(resolved),{id:member.audio.id,entity:'AudioFile',isValid:true}))
                        throw Error('Native member audio resolution differs before Event factory');
                });
            }
            if(contract.native_mode){
                var mode=contract.native_mode,binding=mode.source_binding;
                if(mode.schema!==1||mode.kind!=='native_playlist_mode_requirements_v1'||mode.event_ref!==contract.event_ref||
                        mode.container_ref!==contract.container_ref||!same(mode.fields,['playlistMode','playbackMode'])||
                        !same(mode.deletions,[])||!binding||binding.preflight_sha256!==native.before_sha256||
                        !Array.isArray(binding.native_source_rows)||!Array.isArray(binding.paths)||
                        binding.paths.length!==binding.native_source_rows.length||!binding.paths.length)
                    throw Error('Exact native mode source requirements required before Event factory');
                binding.native_source_rows.forEach(function(row,index){
                    var path=binding.paths[index],raw=lookup.call(project,row.id);
                    if(!same(old[row.id],row)||!path||path.id!==row.id||path.entity!==row.entity||
                            !same(identity(raw),{id:row.id,entity:row.entity,isValid:true}))
                        throw Error('Native mode source differs before Event factory');
                    var method=raw.getPath,available=method!==undefined&&method!==null,value;
                    if(available!==path.method_available||available&&typeof method!=='function')
                        throw Error('Native mode source path API differs before Event factory');
                    value=available?method.call(raw):null;
                    if((value===undefined||value===null?row.id:value)!==path.path)
                        throw Error('Native mode source path differs before Event factory');
                    authority();
                });
            }
            [native.parent,native.output].forEach(function(endpoint){
                var row=old[endpoint.id],raw=lookup.call(project,endpoint.ref);
                if(!row||row.entity!==endpoint.entity||!row.isValid||
                        !same(identity(raw),{id:endpoint.id,entity:endpoint.entity,isValid:true}))
                    throw Error('Exact pre-existing native endpoint resolution required before factory');
                if(endpoint===native.parent)parentRaw=raw;
            });
            // Reject known uncaptured dependencies before attempting a factory.
            before.passes[0].objects.forEach(function(row){Object.keys(row.relationships).forEach(function(field){
                row.relationships[field].destinations.forEach(function(target){if(!old[target.id])
                    throw Error('Uncovered native dependency before factory');});
            });});
            if(before.passes[0].objects.some(function(row){return row.entity==='Event'&&row.properties.name&&
                    row.properties.name.value===selected[0].data.name&&row.relationships.folder&&
                    row.relationships.folder.destinations.some(function(target){return target.id===native.parent.id;});}))
                throw Error('Native target name already exists before factory');
        }
        intent={initialization_sha256:contract.initialization_sha256,operation_id:contract.event_ref.slice(3),before:copy(before)};
        phase='prepared';return {intent:copy(intent),writes_performed:false};
    });
    api.acceptIntent=guarded(function(receipt) {
        if(phase!=='prepared')throw Error('Original unaccepted native intent required');
        var stored=copy(receipt);verify(stored);accepted=copy(stored);phase='accepted';return {accepted:true,writes_performed:false};
    });
    api.createOnce=guarded(function() {
        if(phase!=='accepted'||attempted)throw Error('Original verified native intent required');
        phase='imminent';var current=capture();
        if(!same(comparable(before),comparable(current)))throw Error('Native census changed before factory call');
        verify(accepted);authority();phase='factory';attempted=true;
        if(full)steps.push({phase:'factory',attempted:true,completed:false});
        returned=create.call(project,'Event'); // Store actual return BEFORE ANY follow-up read/guard.
        phase='returned';returnedIdentity=identity(returned);
        if(full) {
            factoryIdentity=copy(returnedIdentity);steps[0].completed=true;
            if(returnedIdentity.entity!=='Event'||before.passes[0].objects.some(function(row){return row.id===returnedIdentity.id;}))
                throw Error('Native factory returned old or non-Event object');
            function writeNew(field,value) {
                verify(accepted);authority();
                var current=identity(returned);
                if(current.id!==factoryIdentity.id||current.entity!=='Event')throw Error('Original native new Event identity changed');
                phase=field+'_census';
                var evidence={phase:field,objects:[],read_complete:false,return_present:false};factoryCensuses.push(evidence);
                var instances=findEvents.call(eventModel,{includeDerivedTypes:false}),seen=Object.create(null),count=instances&&instances.length;
                pins();
                if(typeof count!=='number'||!isFinite(count)||count<0||Math.floor(count)!==count||count>10000)
                    throw Error('Complete bounded current-project Event census required before field write');
                for(var index=0;index<count;index++){
                    var item=identity(instances[index]);evidence.objects.push(item);
                    if(item.entity!=='Event'||seen[item.id])throw Error('Current-project Event census has duplicate/wrong identity');
                    seen[item.id]=item;
                }
                if(instances.length!==count)throw Error('Current-project Event census changed during field preflight');
                evidence.objects.sort(function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;});evidence.read_complete=true;
                evidence.return_present=!!seen[current.id]&&same(seen[current.id],current);
                if(!evidence.return_present)throw Error('Factory return absent from current project before field write');
                var wanted=before.passes[0].objects.filter(function(row){return row.entity==='Event';});
                if(evidence.objects.length!==wanted.length+1||wanted.some(function(row){
                    return !same(seen[row.id],{id:row.id,entity:row.entity,isValid:row.isValid});}))
                    throw Error('Current-project Event prefix changed before field write');
                pins();
                phase=field;var step={phase:field,attempted:true,completed:false};steps.push(step);
                returned[field]=value; // Only the ORIGINAL new factory return.
                pins();step.completed=true;
            }
            writeNew('name',selected[0].data.name);
            if(!same(identity(lookup.call(project,native.parent.ref)),{id:native.parent.id,entity:native.parent.entity,isValid:true}))
                throw Error('Native parent changed before new Event placement');
            writeNew('folder',parentRaw);
            returnedIdentity=identity(returned);
        }
        phase='after';after=capture();delta();
        if(!same(identity(returned),returnedIdentity))throw Error('Original native return changed at handoff');
        observed=true;phase='observed';return inspect();
    });
    api.inspectCurrent=function() {
        if(failed||!observed||busy){failed=true;throw Error('Original observed native factory required for current read');}
        busy=true;
        try{return capture();}catch(error){failed=true;rawErrors.push(error);throw error;}
        finally{busy=false;}
    };
    methods={};['prepare','acceptIntent','createOnce','inspect','originalReturn','inspectCurrent'].forEach(function(key){methods[key]=api[key];});
    return api;
}
return {
    encodeOwned:ownedWireRegistry?ownedWireRegistry.encode:null,
    observation:function(studio,contract,authority,verify){return implementation(studio,contract,authority,verify,false);},
    creation:function(studio,contract,authority,verify){return implementation(studio,contract,authority,verify,true);}
};
})();
var createNativeEventBirthObservationHost=_nativeEventFactoryHosts.observation;
var createNativeEventCreationHost=_nativeEventFactoryHosts.creation;

/* Fixed wire for the ORIGINAL Python creation RPC/receipt port.
 * Full native Track uses the same closure's original parent claim. No raw
 * placement adoption, general SDK dispatch or public ownership is granted.
 */
var _nativeEventRpcFactory=(function(owner,ownedEncoding,descriptorOf,own){return function(factory,literalPinFactory,full) {
    return function(studio,opening,contract,requireAuthority) {
        function encodeOriginal(value) {
            var work=0;
            function visit(v,stack,depth) {
                if(++work>16000000||depth>64)throw Error('Native birth wire DATA bound exceeded');
                if(v===null||typeof v==='string'||typeof v==='boolean')return;
                if(typeof v==='number') {if(!isFinite(v)||(v===0&&1/v===-Infinity))throw Error('Invalid wire number');return;}
                if(typeof v!=='object'||stack.indexOf(v)>=0)throw Error('Complete literal native wire DATA required');
                if(typeof Object.getOwnPropertySymbols==='function'&&Object.getOwnPropertySymbols(v).length)throw Error('Symbol wire field');
                var keys=Object.getOwnPropertyNames(v),proto=v;
                while(proto!==null){if(Object.getOwnPropertyDescriptor(proto,'toJSON'))throw Error('Wire serializer hook refused');proto=Object.getPrototypeOf(proto);}
                if(Array.isArray(v)){if(keys.length!==v.length+1)throw Error('Sparse/extra wire array');keys=[];for(var i=0;i<v.length;i++)keys.push(String(i));}
                stack.push(v);keys.forEach(function(key){var d=Object.getOwnPropertyDescriptor(v,key);
                    if(!d||!d.enumerable||!Object.prototype.hasOwnProperty.call(d,'value'))throw Error('Hidden/accessor wire field');
                    visit(d.value,stack,depth+1);});stack.pop();
            }
            visit(value,[],0);return JSON.stringify(value);
        }
function encode(value){
            var slot=descriptorOf(owner,'encodeOwned');
            if(_nativeEventFactoryHosts!==owner||!slot||!own(slot,'value')||slot.value!==ownedEncoding)
                throw Error('Original owned wire producer binding changed');
            var encoded=ownedEncoding?ownedEncoding(value,encodeOriginal):null;
            return encoded===null?encodeOriginal(value):encoded;
        }
        function copy(value){return JSON.parse(encode(value));}
        function canonical(value) {
            if(value===null||typeof value!=='object')return JSON.stringify(value);
            if(Array.isArray(value))return '['+value.map(canonical).join(',')+']';
            return '{'+Object.keys(value).sort().map(function(key){return JSON.stringify(key)+':'+canonical(value[key]);}).join(',')+'}';
        }
        function same(a,b){return canonical(copy(a))===canonical(copy(b));}
        // Only the repeated contract callbacks use this path. Both live values
        // still pass the ORIGINAL complete encoder, in order, on EVERY call.
        // Equal encoded bytes imply equal canonical JSON without allocating two
        // parsed trees and sorted strings. Different order/bytes use the original
        // comparison on the already validated bytes; no SDK/receipt rule changes.
        function sameContract(a,b){
            var left=encode(a);
            // Proxy get(toJSON) may synthesize a hook absent from descriptors.
            // stringify can then return undefined rather than JSON text. Keep
            // the original parse refusal BEFORE reading the right operand;
            // two missing serializations are never equal wire DATA.
            if(typeof left!=='string')JSON.parse(left);
            var right=encode(b);
            if(typeof right!=='string')JSON.parse(right);
            return left===right||canonical(JSON.parse(left))===canonical(JSON.parse(right));
        }
        function shape(value,keys){return value&&typeof value==='object'&&!Array.isArray(value)&&same(Object.keys(value).sort(),keys.slice().sort());}
        function hash(value){return typeof value==='string'&&/^[0-9a-f]{64}$/.test(value);}
        function receiptShape(value) {
            if(!value||!hash(value.sha256))return false;
            if(shape(value,['path','sha256'])||shape(value,['path','sha256','format'])&&value.format==='physical_complete_json_v1')
                return typeof value.path==='string'&&!!value.path;
            return shape(value,['format','context_sha256','sequence','sha256'])&&value.format==='physical_canonical_receipts_v2_candidate'&&
                hash(value.context_sha256)&&typeof value.sequence==='number'&&isFinite(value.sequence)&&
                Math.floor(value.sequence)===value.sequence&&value.sequence>=0&&value.sequence<=9007199254740991;
        }
        var keys=['planId','planHash','creationSessionKey','initializationSha256'];
        if(typeof factory!=='function'||typeof literalPinFactory!=='function'||typeof requireAuthority!=='function')
            throw Error('Original fixed native wire components required');
        encode(opening);encode(contract);
        if(!shape(opening,keys)||typeof opening.planId!=='string'||!opening.planId||opening.planId!==contract.creation_plan.id||
                keys.slice(1).some(function(key){return !hash(opening[key]);})||opening.initializationSha256!==contract.initialization_sha256)
            throw Error('Exact native birth plan/session opening required');
        var original=copy(opening),openingText=encode(opening),contractText=encode(contract),matches=literalPinFactory(contractText,encode);
        var failed=false,busy=false,phase='new',host=null,proof=null,writes=false,exchanges=[],rawErrors=[];
        var project=studio.project,create=project.create,lookup=project.lookup,hostMethods=null;
        var birthResult=null,root=null,handle=null,claimant=null,closed=false,completionProof=null;
        var trackFactory=full&&typeof createNativeTrackCreationHost==='function'?createNativeTrackCreationHost:null;
        var trackHost=null,trackMethods=null,trackProof=null,trackResult=null,trackOwner={},trackCompletionProof=null;
        var containerFactory=full&&typeof createNativeContainerCreationHost==='function'?createNativeContainerCreationHost:null;
        var containerHost=null,containerMethods=null,containerProof=null,containerResult=null,containerOwner={},trackClaimant=null;
        var containerCompletionProof=null;
        var originalTrack=null,originalTimeline=null;
        var memberFactory=full&&typeof createNativePlaylistMemberHost==='function'?createNativePlaylistMemberHost:null;
        var memberStages=[],memberHost=null,memberMethods=null,memberOperation=null,memberProof=null,memberWrites=[];
        var weightFactory=full&&typeof createNativePlaylistWeightHost==='function'?createNativePlaylistWeightHost:null;
        var weightHost=null,weightMethods=null,weightProof=null,weightOperation=null,weightWrites=[],weightCompletionProof=null;
        var modeFactory=full&&typeof createNativePlaylistModeHost==='function'?createNativePlaylistModeHost:null;
        var modeHost=null,modeMethods=null,modeProof=null,modeWrites=[],modeFinal=null,modeCurrent=null,modeParent=null;
        function pins() {
            if(failed||closed||studio.project!==project||project.create!==create||project.lookup!==lookup||
                    (full?createNativeEventCreationHost:createNativeEventBirthObservationHost)!==factory||createEventBirthLiteralPin!==literalPinFactory||
                    encode(opening)!==openingText||encode(original)!==openingText||!matches(contract))
                throw Error('Original native birth wire binding changed');
            if(hostMethods)Object.keys(hostMethods).forEach(function(key){if(host[key]!==hostMethods[key])throw Error('Original native factory host replaced');});
            if(trackHost){
                if(createNativeTrackCreationHost!==trackFactory)throw Error('Original native Track factory replaced');
                Object.keys(trackMethods).forEach(function(key){if(trackHost[key]!==trackMethods[key])throw Error('Original native Track host replaced');});
            }
            if(containerHost){
                if(createNativeContainerCreationHost!==containerFactory)throw Error('Original native container factory replaced');
                Object.keys(containerMethods).forEach(function(k){if(containerHost[k]!==containerMethods[k])throw Error('Original native container host replaced');});
            }
            if(memberHost){
                if(createNativePlaylistMemberHost!==memberFactory)throw Error('Original native member factory replaced');
                Object.keys(memberMethods).forEach(function(k){if(memberHost[k]!==memberMethods[k])throw Error('Original native member host replaced');});
            }
            memberStages.forEach(function(stage){
                Object.keys(stage.methods).forEach(function(k){if(stage.host[k]!==stage.methods[k])throw Error('Completed native member host replaced');});
                if(stage.host.originalReturn()!==stage.returned)throw Error('Completed native member factory result changed');
            });
            if(weightHost){
                if(createNativePlaylistWeightHost!==weightFactory)throw Error('Original native weight factory replaced');
                Object.keys(weightMethods).forEach(function(k){if(weightHost[k]!==weightMethods[k])throw Error('Original native weight host replaced');});
            }
            if(modeHost){
                if(createNativePlaylistModeHost!==modeFactory)throw Error('Original native mode factory replaced');
                Object.keys(modeMethods).forEach(function(k){if(modeHost[k]!==modeMethods[k])throw Error('Original native mode host replaced');});
            }
        }
        function guard() {pins();if(requireAuthority(original,contract)!==true)throw Error('Original native wire authority refused');pins();return true;}
        function verify(bound,receipt,intent) {
            guard();return sameContract(bound,contract)&&proof&&shape(proof,['kind','session_key','initialization_sha256','phase','receipt','entry'])&&
                proof.kind==='python_verified_creation_journal'&&proof.session_key===original.creationSessionKey&&
                proof.initialization_sha256===original.initializationSha256&&proof.phase==='birth'&&receiptShape(receipt)&&
                same(proof.receipt,receipt)&&same(proof.entry,intent);
        }
        function inspect(){return {phase:phase,failed:failed,writes_may_have_applied:writes,state_uncertain:writes&&(failed||['held','track_held','container_held','member_held','weights_held','mode_held','closed'].indexOf(phase)<0),
            host:host?host.inspect():null,track:trackHost?trackHost.inspect():null,container:containerHost?containerHost.inspect():null,
            member:memberHost?memberHost.inspect():null,weights:weightHost?weightHost.inspect():null,
            mode:modeHost?modeHost.inspect():null,native_qualified:false,release_authorized:false};}
        function nativeIdentity(object) {
            if(!object||typeof object.id!=='string'||typeof object.entity!=='string'||typeof object.isValid!=='boolean')
                throw Error('Original live native factory object unavailable');
            return {id:object.id.toLowerCase(),entity:object.entity,isValid:object.isValid};
        }
        function rootPins() {
            guard();
            if(!root||host.originalReturn()!==root||!birthResult||
                    !same(nativeIdentity(root),birthResult.returned_identity)||
                    !same(nativeIdentity(lookup.call(project,birthResult.returned_identity.id)),birthResult.returned_identity))
                throw Error('Original native factory root changed');
            guard();
        }
        function completeBirth(input) {
            var p=input.proof,bundle=p&&p.entry,record=bundle&&bundle.observed_record,metadata=bundle&&bundle.metadata_final;
            if(!shape(p,['kind','session_key','initialization_sha256','phase','receipt','entry'])||
                    p.kind!=='python_verified_native_birth_completion'||p.phase!=='birth'||
                    p.session_key!==original.creationSessionKey||p.initialization_sha256!==original.initializationSha256||
                    !shape(bundle,['kind','observed_receipt','observed_record','metadata_receipt','metadata_final'])||
                    bundle.kind!=='native_birth_completion'||!receiptShape(input.receipt)||!receiptShape(bundle.metadata_receipt)||
                    !same(p.receipt,input.receipt)||!same(bundle.observed_receipt,input.receipt)||
                    !shape(record,['intent_receipt','observed','independent'])||!same(record.observed,birthResult)||
                    !same(record.intent_receipt,proof.receipt)||!metadata||metadata.metadata_prefix_verified!==true||
                    metadata.native_qualified!==false||metadata.full_diffs_verified!==false||metadata.release_authorized!==false)
                throw Error('Original observed/Metadata completion proof required');
            rootPins();completionProof=copy(p);
            // Empty identity-only capability, never deserialized or adopted.
            // No global strong-reference registry; lifecycle stays in this RPC.
            handle={};phase='held';return {accepted:true,writes_performed:false,birth_held:true};
        }
        function claimOriginalRoot(value,owner) {
            rootPins();
            if(phase!=='held'||!handle||value!==handle||!owner||typeof owner!=='object'||Array.isArray(owner)||claimant)
                throw Error('Original same-session opaque birth and single claim required');
            var current=host.inspectCurrent();
            if(!same(current.passes,birthResult.after.passes)||!same(current.terminal_objects,birthResult.after.terminal_objects))
                throw Error('Native birth changed before original held handoff');
            rootPins();claimant=owner;return root;
        }
        function trackDispatch(command,input) {
            if(!full||!trackFactory||!contract.native_track)throw Error('Bound full native Track capability required');
            if(createNativeTrackCreationHost!==trackFactory)throw Error('Original native Track factory replaced');
            if(command==='track.open') {
                if(phase!=='held'||trackHost||claimant||!completionProof)throw Error('Original completed unclaimed native parent required');
                var parent=claimOriginalRoot(handle,trackOwner);
                trackHost=trackFactory(studio,contract,parent,completionProof.entry.observed_receipt,
                    function(bound){if(!sameContract(bound,contract))throw Error('Native Track contract differs');rootPins();return true;},
                    function(bound,receipt,intent){
                        rootPins();return sameContract(bound,contract)&&trackProof&&
                            shape(trackProof,['kind','session_key','initialization_sha256','phase','receipt','entry'])&&
                            trackProof.kind==='python_verified_creation_journal'&&trackProof.phase==='track'&&
                            trackProof.session_key===original.creationSessionKey&&trackProof.initialization_sha256===original.initializationSha256&&
                            receiptShape(receipt)&&same(trackProof.receipt,receipt)&&same(trackProof.entry,intent);
                    });
                trackMethods={};['prepare','acceptIntent','createOnce','inspect','originalReturn','inspectCurrent'].forEach(function(k){trackMethods[k]=trackHost[k];});
                phase='track_opened';return {opened:true};
            }
            if(command==='track.prepare') {
                if(phase!=='track_opened')throw Error('Original unprepared native Track required');
                var prepared=trackHost.prepare();phase='track_prepared';return prepared;
            }
            if(command==='track.accept') {
                if(phase==='track_observed'){
                    var p=input.proof,bundle=p&&p.entry,record=bundle&&bundle.observed_record,metadata=bundle&&bundle.metadata_final;
                    if(!shape(p,['kind','session_key','initialization_sha256','phase','receipt','entry'])||
                            p.kind!=='python_verified_native_track_completion'||p.phase!=='track'||
                            p.session_key!==original.creationSessionKey||p.initialization_sha256!==original.initializationSha256||
                            !shape(bundle,['kind','observed_receipt','observed_record','metadata_receipt','metadata_final'])||
                            bundle.kind!=='native_track_completion'||!receiptShape(input.receipt)||!receiptShape(bundle.metadata_receipt)||
                            !same(p.receipt,input.receipt)||!same(bundle.observed_receipt,input.receipt)||
                            !shape(record,['intent_receipt','observed','independent'])||!same(record.observed,trackResult)||
                            !same(record.intent_receipt,trackProof.receipt)||!metadata||metadata.track_metadata_prefix_verified!==true||
                            metadata.native_qualified!==false||metadata.full_diffs_verified!==false||metadata.release_authorized!==false)
                        throw Error('Original Track observed/Metadata completion proof required');
                    var current=trackHost.inspectCurrent();
                    if(!same(current.passes,trackResult.after.passes)||!same(current.terminal_objects,trackResult.after.terminal_objects))
                        throw Error('Native Track changed before completion ACK');
                    rootPins();trackCompletionProof=copy(p);phase='track_held';
                    return {accepted:true,writes_performed:false,track_held:true};
                }
                if(phase!=='track_prepared')throw Error('Original unaccepted native Track required');
                trackProof=copy(input.proof);var accepted=trackHost.acceptIntent(copy(input.receipt));phase='track_accepted';return accepted;
            }
            if(phase!=='track_accepted')throw Error('Original accepted native Track required');
            writes=true;trackResult=trackHost.createOnce();phase='track_observed';return trackResult;
        }
        function containerParentPins(){
            rootPins();
            if(!originalTrack||trackHost.originalReturn()!==originalTrack||
                    !same(nativeIdentity(originalTrack),trackResult.returned_identity)||
                    !same(nativeIdentity(lookup.call(project,originalTrack.id)),trackResult.returned_identity)||
                    !originalTimeline||!same(nativeIdentity(root.timeline),nativeIdentity(originalTimeline)))
                throw Error('Original retained native Track/Timeline changed');
            rootPins();
        }
        function containerDispatch(command,input){
            if(!full||!containerFactory||!contract.native_container||createNativeContainerCreationHost!==containerFactory)
                throw Error('Exact bound native container capability required');
            if(command==='container.open'){
                if(phase!=='track_held'||containerHost||trackClaimant||!trackCompletionProof)
                    throw Error('Original completed unclaimed native Track required');
                var current=trackHost.inspectCurrent();
                if(!same(current.passes,trackResult.after.passes)||!same(current.terminal_objects,trackResult.after.terminal_objects))
                    throw Error('Native Track graph changed before container claim');
                originalTrack=trackHost.originalReturn();originalTimeline=root.timeline;containerParentPins();trackClaimant=containerOwner;
                containerHost=containerFactory(studio,contract,root,originalTrack,originalTimeline,trackCompletionProof.entry.observed_receipt,
                    function(bound){if(!sameContract(bound,contract))throw Error('Native container contract differs');containerParentPins();return true;},
                    function(bound,receipt,intent){containerParentPins();return sameContract(bound,contract)&&containerProof&&
                        shape(containerProof,['kind','session_key','initialization_sha256','phase','receipt','entry'])&&
                        containerProof.kind==='python_verified_creation_journal'&&containerProof.phase==='container'&&
                        containerProof.session_key===original.creationSessionKey&&containerProof.initialization_sha256===original.initializationSha256&&
                        receiptShape(receipt)&&same(containerProof.receipt,receipt)&&same(containerProof.entry,intent);});
                containerMethods={};['prepare','acceptIntent','createOnce','inspect','originalReturn','inspectCurrent'].forEach(function(k){containerMethods[k]=containerHost[k];});
                phase='container_opened';return {opened:true};
            }
            containerParentPins();
            if(command==='container.prepare'){
                if(phase!=='container_opened')throw Error('Original unprepared native container required');
                var prepared=containerHost.prepare();phase='container_prepared';return prepared;
            }
            if(command==='container.accept'){
                if(phase==='container_observed'){
                    var p=input.proof,b=p&&p.entry,r=b&&b.observed_record,m=b&&b.metadata_final;
                    if(!shape(p,['kind','session_key','initialization_sha256','phase','receipt','entry'])||
                            p.kind!=='python_verified_native_container_completion'||p.phase!=='container'||
                            p.session_key!==original.creationSessionKey||p.initialization_sha256!==original.initializationSha256||
                            !shape(b,['kind','observed_receipt','observed_record','metadata_receipt','metadata_final'])||
                            b.kind!=='native_container_completion'||!receiptShape(input.receipt)||!receiptShape(b.metadata_receipt)||
                            !same(p.receipt,input.receipt)||!same(b.observed_receipt,input.receipt)||
                            !shape(r,['intent_receipt','observed','independent'])||!same(r.observed,containerResult)||
                            !same(r.intent_receipt,containerProof.receipt)||!m||m.container_metadata_prefix_verified!==true||
                            m.native_qualified!==false||m.full_diffs_verified!==false||m.release_authorized!==false)
                        throw Error('Original native container observed/Metadata completion proof required');
                    var latest=containerHost.inspectCurrent();
                    if(!same(latest.passes,containerResult.after.passes)||!same(latest.terminal_objects,containerResult.after.terminal_objects))
                        throw Error('Native container changed before completion ACK');
                    containerParentPins();containerCompletionProof=copy(p);phase='container_held';return {accepted:true,writes_performed:false,container_held:true};
                }
                if(phase!=='container_prepared')throw Error('Original unaccepted native container required');
                containerProof=copy(input.proof);var ack=containerHost.acceptIntent(copy(input.receipt));phase='container_accepted';return ack;
            }
            if(phase!=='container_accepted')throw Error('Original accepted native container required');
            writes=true;containerResult=containerHost.createOnce();phase='container_observed';return containerResult;
        }
        function memberParentPins(){
            containerParentPins();var multi=containerHost.originalReturn();
            if(!multi||!same(nativeIdentity(multi),containerResult.returned_identity)||
                    !same(nativeIdentity(lookup.call(project,multi.id)),containerResult.returned_identity))
                throw Error('Original native playlist container changed');
            containerParentPins();
        }
        function memberDispatch(command,input){
            if(!full||!memberFactory||!contract.native_members||createNativePlaylistMemberHost!==memberFactory)
                throw Error('Exact native member capability required');
            memberParentPins();
            if(command==='member.open'){
                var spec=contract.native_members.operations[memberStages.length];
                if(['container_held','member_held'].indexOf(phase)<0||!spec||spec.operation_id!==input.operationId||!containerCompletionProof)
                    throw Error('Original completed container and exact next native member required');
                var current=memberHost?memberHost.readCurrent():containerHost.inspectCurrent();
                var expected=memberHost?memberWrites[3].after:containerResult.after;
                if(!same(current.passes,expected.passes)||!same(current.terminal_objects,expected.terminal_objects))
                    throw Error('Native playlist changed before member claim');
                var parentReceipt=memberStages.length?memberStages[memberStages.length-1].proof.receipt:containerCompletionProof.entry.observed_receipt;
                memberOperation=input.operationId;memberProof=null;memberWrites=[];
                memberHost=memberFactory(studio,contract,containerHost.originalReturn(),memberOperation,parentReceipt,
                    function(bound){if(!sameContract(bound,contract))throw Error('Native member contract differs');memberParentPins();return true;},
                    function(bound,receipt,entry){memberParentPins();return sameContract(bound,contract)&&memberProof&&
                        shape(memberProof,['kind','session_key','initialization_sha256','phase','receipt','entry'])&&
                        memberProof.kind==='python_verified_creation_journal'&&memberProof.phase==='member:'+memberOperation&&
                        memberProof.session_key===original.creationSessionKey&&memberProof.initialization_sha256===original.initializationSha256&&
                        receiptShape(receipt)&&same(memberProof.receipt,receipt)&&same(memberProof.entry,entry);},current);
                memberMethods={};['prepareNext','acceptJournal','writePrepared','readCurrent','inspect','originalReturn'].forEach(function(k){memberMethods[k]=memberHost[k];});
                phase='member_opened';return {opened:true};
            }
            if(!memberHost||input.operationId!==memberOperation)throw Error('Original active native member operation required');
            if(command==='member.prepare'){
                if(phase!=='member_opened')throw Error('Original native member preparation order required');
                var prepared=memberHost.prepareNext();
                phase=prepared.stage==='awaiting_journal'?'member_prepared':'member_steps_observed';return prepared;
            }
            if(command==='member.current'){
                if(['member_steps_observed','member_held'].indexOf(phase)<0)throw Error('All original native member steps required');
                return memberHost.readCurrent();
            }
            if(command==='member.accept'){
                if(phase==='member_steps_observed'){
                    var p=input.proof,b=p&&p.entry,r=b&&b.observed_record,m=b&&b.metadata_final;
                    if(!shape(p,['kind','session_key','initialization_sha256','phase','receipt','entry'])||
                            p.kind!=='python_verified_native_member_completion'||p.phase!=='member:'+memberOperation||
                            p.session_key!==original.creationSessionKey||p.initialization_sha256!==original.initializationSha256||
                            !shape(b,['kind','observed_receipt','observed_record','metadata_receipt','metadata_final'])||
                            b.kind!=='native_member_completion'||!receiptShape(input.receipt)||!receiptShape(b.metadata_receipt)||
                            !same(p.receipt,input.receipt)||!same(b.observed_receipt,input.receipt)||
                            !shape(r,['operation_id','steps'])||r.operation_id!==memberOperation||!Array.isArray(r.steps)||r.steps.length!==4||
                            !same(r.steps.map(function(s){return s.observed;}),memberWrites)||
                            !m||m.member_metadata_prefix_verified!==true||m.native_qualified!==false||m.release_authorized!==false)
                        throw Error('Original native member observed/Metadata completion proof required');
                    var final=memberHost.readCurrent();
                    if(!same(final.passes,memberWrites[3].after.passes)||!same(final.terminal_objects,memberWrites[3].after.terminal_objects))
                        throw Error('Native member changed before completion ACK');
                    memberParentPins();memberStages.push({operation_id:memberOperation,host:memberHost,methods:memberMethods,
                        returned:memberHost.originalReturn(),proof:copy(p)});phase='member_held';
                    return {accepted:true,writes_performed:false,member_held:true};
                }
                if(phase!=='member_prepared')throw Error('Original prepared native member intent required');
                memberProof=copy(input.proof);var ack=memberHost.acceptJournal(copy(input.receipt));phase='member_accepted';return ack;
            }
            if(phase!=='member_accepted')throw Error('Original accepted native member intent required');
            writes=true;var observed=memberHost.writePrepared();memberWrites.push(copy(observed));phase='member_opened';return observed;
        }
        function weightDispatch(command,input){
            if(!full||!weightFactory||!contract.native_weights||createNativePlaylistWeightHost!==weightFactory)
                throw Error('Exact native weight capability required');
            memberParentPins();
            if(command==='weights.open'){
                if(phase!=='member_held'||weightHost||input.operationId!==contract.native_weights.operation_id||
                        memberStages.length!==contract.native_members.operations.length)throw Error('Every original native member must complete before weights');
                var current=memberHost.readCurrent();
                if(!same(current.passes,memberWrites[3].after.passes)||!same(current.terminal_objects,memberWrites[3].after.terminal_objects))
                    throw Error('Native members changed before weight claim');
                weightOperation=input.operationId;
                var rawMembers=memberStages.map(function(s){return {operation_id:s.operation_id,sound:s.returned};});
                weightHost=weightFactory(studio,contract,containerHost.originalReturn(),rawMembers,weightOperation,
                    memberStages[memberStages.length-1].proof.receipt,
                    function(bound){if(!sameContract(bound,contract))throw Error('Native weight contract differs');memberParentPins();return true;},
                    function(bound,receipt,entry){memberParentPins();return sameContract(bound,contract)&&weightProof&&
                        shape(weightProof,['kind','session_key','initialization_sha256','phase','receipt','entry'])&&
                        weightProof.kind==='python_verified_creation_journal'&&weightProof.phase==='weights:'+weightOperation&&
                        weightProof.session_key===original.creationSessionKey&&weightProof.initialization_sha256===original.initializationSha256&&
                        receiptShape(receipt)&&same(weightProof.receipt,receipt)&&same(weightProof.entry,entry);},current);
                weightMethods={};['prepareNext','acceptJournal','writePrepared','readCurrent','inspect','originalReturns'].forEach(function(k){weightMethods[k]=weightHost[k];});
                phase='weights_opened';return {opened:true};
            }
            if(!weightHost||input.operationId!==weightOperation)throw Error('Original active native weight operation required');
            if(command==='weights.prepare'){
                if(phase!=='weights_opened')throw Error('Original native weight preparation order required');
                var prepared=weightHost.prepareNext();phase=prepared.stage==='awaiting_journal'?'weights_prepared':'weights_steps_observed';return prepared;
            }
            if(command==='weights.current'){
                if(['weights_steps_observed','weights_held'].indexOf(phase)<0)throw Error('All original native weights required');return weightHost.readCurrent();
            }
            if(command==='weights.accept'){
                if(phase==='weights_steps_observed'){
                    var p=input.proof,b=p&&p.entry,r=b&&b.observed_record,m=b&&b.metadata_final;
                    if(!shape(p,['kind','session_key','initialization_sha256','phase','receipt','entry'])||
                            p.kind!=='python_verified_native_weights_completion'||p.phase!=='weights:'+weightOperation||
                            p.session_key!==original.creationSessionKey||p.initialization_sha256!==original.initializationSha256||
                            !shape(b,['kind','observed_receipt','observed_record','metadata_receipt','metadata_final'])||
                            b.kind!=='native_weights_completion'||!receiptShape(input.receipt)||!receiptShape(b.metadata_receipt)||
                            !same(p.receipt,input.receipt)||!same(b.observed_receipt,input.receipt)||
                            !shape(r,['operation_id','steps'])||r.operation_id!==weightOperation||!Array.isArray(r.steps)||
                            r.steps.length!==contract.native_weights.entries.length*4||!same(r.steps.map(function(s){return s.observed;}),weightWrites)||
                            !m||m.weight_metadata_prefix_verified!==true||m.native_qualified!==false||m.release_authorized!==false)
                        throw Error('Original native weight observed/Metadata completion proof required');
                    var latest=weightHost.readCurrent(),expected=weightWrites[weightWrites.length-1].after;
                    if(!same(latest.passes,expected.passes)||!same(latest.terminal_objects,expected.terminal_objects))throw Error('Native weights changed before completion ACK');
                    memberParentPins();weightCompletionProof=copy(p);phase='weights_held';return {accepted:true,writes_performed:false,weights_held:true};
                }
                if(phase!=='weights_prepared')throw Error('Original prepared native weight intent required');
                weightProof=copy(input.proof);var ack=weightHost.acceptJournal(copy(input.receipt));phase='weights_accepted';return ack;
            }
            if(phase!=='weights_accepted')throw Error('Original accepted native weight intent required');
            writes=true;var observed=weightHost.writePrepared();weightWrites.push(copy(observed));phase='weights_opened';return observed;
        }
        function modeDispatch(command,input){
            if(!full||!modeFactory||!contract.native_mode||createNativePlaylistModeHost!==modeFactory)
                throw Error('Bound native mode capability required');
            memberParentPins();
            if(command==='native_mode.open'){
                if(modeHost||phase!==contract.native_mode.parent_stage||memberStages.length!==contract.native_members.operations.length)
                    throw Error('Original completed same-session native mode parent required');
                var weighted=contract.native_mode.parent_stage==='weights_held';
                if(weighted&&!weightCompletionProof||!weighted&&!memberStages.length)
                    throw Error('Original native mode parent completion proof missing');
                var current=weighted?weightHost.readCurrent():memberHost.readCurrent();
                var expected=weighted?weightWrites[weightWrites.length-1].after:memberWrites[3].after;
                if(!same(current.passes,expected.passes)||!same(current.terminal_objects,expected.terminal_objects))
                    throw Error('Native parent changed before mode handoff');
                modeParent=copy(weighted?weightCompletionProof.entry.observed_receipt:memberStages[memberStages.length-1].proof.receipt);
                var ids={event_id:root.id,track_id:originalTrack.id,timeline_id:originalTimeline.id,container_id:containerHost.originalReturn().id};
                modeHost=modeFactory(studio,contract,containerHost.originalReturn(),ids,modeParent,current,
                    function(bound){if(!sameContract(bound,contract))throw Error('Native mode contract differs');memberParentPins();return true;},
                    function(bound,receipt,entry){memberParentPins();return sameContract(bound,contract)&&modeProof&&
                        shape(modeProof,['kind','session_key','initialization_sha256','phase','receipt','entry'])&&
                        modeProof.kind==='python_verified_creation_journal'&&modeProof.phase==='native_mode'&&
                        modeProof.session_key===original.creationSessionKey&&modeProof.initialization_sha256===original.initializationSha256&&
                        receiptShape(receipt)&&same(modeProof.receipt,receipt)&&same(modeProof.entry,entry);});
                modeMethods={};['prepareNext','acceptJournal','writePrepared','readCurrent','inspect'].forEach(function(k){modeMethods[k]=modeHost[k];});
                phase='mode_opened';return {opened:true};
            }
            if(!modeHost)throw Error('Original active native mode host required');
            if(command==='native_mode.prepare'){
                if(phase!=='mode_opened')throw Error('Original ordered native mode preparation required');
                var prepared=modeHost.prepareNext();
                if(prepared.stage==='completed_held'){modeFinal=copy(prepared);phase='mode_steps_observed';}
                else phase='mode_prepared';
                return prepared;
            }
            if(command==='native_mode.current'){
                if(['mode_steps_observed','mode_held'].indexOf(phase)<0)throw Error('All native mode fields must complete');
                modeCurrent=copy(modeHost.readCurrent());return copy(modeCurrent);
            }
            if(command==='native_mode.accept'){
                if(phase==='mode_steps_observed'){
                    var p=input.proof,b=p&&p.entry,r=b&&b.observed_record,m=b&&b.metadata_final;
                    if(!shape(p,['kind','session_key','initialization_sha256','phase','receipt','entry'])||
                            p.kind!=='python_verified_native_mode_completion'||p.phase!=='native_mode'||
                            p.session_key!==original.creationSessionKey||p.initialization_sha256!==original.initializationSha256||
                            !shape(b,['kind','observed_receipt','observed_record','metadata_receipt','metadata_final'])||
                            b.kind!=='native_mode_completion'||!receiptShape(input.receipt)||!receiptShape(b.metadata_receipt)||
                            !same(p.receipt,input.receipt)||!same(b.observed_receipt,input.receipt)||
                            !shape(r,['steps','skipped_fields','current','independent','creation_receipt','creation_record'])||
                            !Array.isArray(r.steps)||!same(r.steps.map(function(s){return s.observed;}),modeWrites)||
                            !modeFinal||!same(r.skipped_fields,modeFinal.state.skipped_fields)||!modeCurrent||!same(r.current,modeCurrent)||
                            !receiptShape(r.creation_receipt)||!m||m.metadata_prefix_verified!==true||
                            m.native_qualified!==false||m.full_diffs_verified!==false||m.release_authorized!==false)
                        throw Error('Original native mode exchanges/Metadata completion proof required');
                    var latest=modeHost.readCurrent();
                    if(!same(latest.frame.passes,modeCurrent.frame.passes)||!same(latest.frame.terminal_objects,modeCurrent.frame.terminal_objects)||
                            !same(latest.source.path_passes,modeCurrent.source.path_passes))
                        throw Error('Native mode/source changed before completion ACK');
                    memberParentPins();phase='mode_held';return {accepted:true,writes_performed:false,mode_held:true};
                }
                if(phase!=='mode_prepared')throw Error('Original prepared native mode intent required');
                modeProof=copy(input.proof);var ack=modeHost.acceptJournal(copy(input.receipt));phase='mode_accepted';return ack;
            }
            if(phase!=='mode_accepted')throw Error('Original accepted native mode intent required');
            writes=true;var observed=modeHost.writePrepared();modeWrites.push(copy(observed));phase='mode_opened';return observed;
        }
        guard();
        function dispatch(command,input) {
            if(failed||busy){failed=true;throw Error('Native birth wire cannot reenter or continue');}
            busy=true;var row={command:command,reply:null};exchanges.push(row);
            try {
                if(['birth.open','birth.prepare','birth.accept','birth.write'].indexOf(command)<0&&
                        !(full&&['track.open','track.prepare','track.accept','track.write','container.open','container.prepare','container.accept','container.write',
                            'member.open','member.prepare','member.accept','member.write','member.current',
                            'weights.open','weights.prepare','weights.accept','weights.write','weights.current',
                            'native_mode.open','native_mode.prepare','native_mode.accept','native_mode.write','native_mode.current'].indexOf(command)>=0))
                    throw Error('Fixed native birth/Track command required');
                var extra=command==='birth.accept'||command==='track.accept'||command==='container.accept'||command==='member.accept'||command==='weights.accept'||command==='native_mode.accept'?['receipt','proof']:[];
                if(command.indexOf('member.')===0||command.indexOf('weights.')===0)extra=extra.concat(['operationId']);
                encode(input);
                if(!shape(input,keys.concat(extra))||keys.some(function(key){return input[key]!==original[key];}))
                    throw Error('Exact original native birth wire session required');
                guard();
                if(command.indexOf('native_mode.')===0)row.reply=modeDispatch(command,input);
                else if(command.indexOf('weights.')===0)row.reply=weightDispatch(command,input);
                else if(command.indexOf('member.')===0)row.reply=memberDispatch(command,input);
                else if(command.indexOf('container.')===0)row.reply=containerDispatch(command,input);
                else if(command.indexOf('track.')===0)row.reply=trackDispatch(command,input);
                else if(command==='birth.open') {
                    if(phase!=='new')throw Error('Native birth wire cannot reopen');
                    host=factory(studio,contract,function(bound){if(!sameContract(bound,contract))throw Error('Native factory contract differs');return guard();},verify);
                    hostMethods={};['prepare','acceptIntent','createOnce','inspect','originalReturn','inspectCurrent'].forEach(function(key){hostMethods[key]=host[key];});
                    phase='opened';row.reply={opened:true};
                }else if(command==='birth.prepare') {
                    if(phase!=='opened')throw Error('Original unprepared native wire required');
                    row.reply=host.prepare();phase='prepared';
                }else if(command==='birth.accept') {
                    if(phase==='observed')row.reply=completeBirth(input);
                    else {
                        if(phase!=='prepared')throw Error('Original unaccepted native wire required');
                        proof=copy(input.proof);row.reply=host.acceptIntent(copy(input.receipt));phase='accepted';
                    }
                }else {
                    if(phase!=='accepted')throw Error('Original accepted native wire required');
                    writes=true;row.reply=host.createOnce();birthResult=copy(row.reply);
                    root=host.originalReturn();rootPins();phase='observed';
                }
                guard();return copy(row.reply);
            }catch(error) {
                failed=true;rawErrors.push(error);row.error=error;
                try{if(error!==null&&(typeof error==='object'||typeof error==='function'))error.nativeBirthWireFailure=inspect();}
                catch(secondary){rawErrors.push(secondary);}
                throw error;
            }finally{busy=false;}
        }
        function protectedAction(body) {return function() {
            if(busy||failed||closed){failed=true;throw Error('Native held birth cannot reenter/continue');}
            busy=true;
            try{return body.apply(null,arguments);}catch(error){failed=true;rawErrors.push(error);throw error;}
            finally{busy=false;}
        };}
        var birthHandle=protectedAction(function(){
            rootPins();if(phase!=='held'||!handle||!completionProof)throw Error('Original completed native birth required');return handle;
        });
        var claimBirth=protectedAction(claimOriginalRoot);
        var close=protectedAction(function(){
            guard();
            if(claimant||writes&&phase!=='held')throw Error('Claimed or uncertain native birth cannot close');
            root=null;host=null;hostMethods=null;handle=null;completionProof=null;closed=true;phase='closed';
            return {closed:true,release_authorized:false,native_qualified:false};
        });
        return {dispatch:dispatch,inspect:inspect,birthHandle:birthHandle,claimBirth:claimBirth,close:close,
            rawExchanges:exchanges,rawErrors:rawErrors};
    };
};})(_nativeEventFactoryHosts,_nativeEventFactoryHosts.encodeOwned,Object.getOwnPropertyDescriptor,Function.prototype.call.bind(Object.prototype.hasOwnProperty));
var createNativeEventBirthObservationRpc=_nativeEventRpcFactory(createNativeEventBirthObservationHost,typeof createEventBirthLiteralPin==='function'?createEventBirthLiteralPin:null,false);
var createNativeEventCreationRpc=_nativeEventRpcFactory(createNativeEventCreationHost,typeof createEventBirthLiteralPin==='function'?createEventBirthLiteralPin:null,true);
