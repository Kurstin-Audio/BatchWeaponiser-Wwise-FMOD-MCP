/* Private fixed creation protocol. Never a B export, disk/Token verifier,
 * reconnect, arbitrary JS dispatcher, rollback or release authority. */
var createFixedPlaylistCreationRpc=(function(factory,literalPinFactory){
    return function(studio,opening,contract,requireAuthority){
        function encode(value){
            var work=0;
            function visit(v,stack,depth){
                if(++work>16000000||depth>64)throw Error('Creation RPC literal bound exceeded');
                if(v===null||typeof v==='string'||typeof v==='boolean')return;
                if(typeof v==='number'){if(!isFinite(v)||(v===0&&1/v===-Infinity))throw Error('Invalid creation RPC number');return;}
                if(typeof v!=='object'||stack.indexOf(v)>=0)throw Error('Complete creation RPC literal required');
                if(typeof Object.getOwnPropertySymbols==='function'&&Object.getOwnPropertySymbols(v).length)throw Error('Symbol RPC field');
                var keys=Object.getOwnPropertyNames(v),proto=v;
                while(proto!==null){if(Object.getOwnPropertyDescriptor(proto,'toJSON'))throw Error('RPC serializer hook refused');proto=Object.getPrototypeOf(proto);}
                if(Array.isArray(v)){if(keys.length!==v.length+1)throw Error('Sparse/extra RPC array');keys=[];for(var i=0;i<v.length;i++)keys.push(String(i));}
                stack.push(v);keys.forEach(function(key){var d=Object.getOwnPropertyDescriptor(v,key);
                    if(!d||!d.enumerable||!Object.prototype.hasOwnProperty.call(d,'value'))throw Error('Hidden/accessor RPC field');
                    visit(d.value,stack,depth+1);});stack.pop();
            }
            visit(value,[],0);return JSON.stringify(value);
        }
        function canonical(value){
            if(value===null||typeof value!=='object')return JSON.stringify(value);
            if(Array.isArray(value))return '['+value.map(canonical).join(',')+']';
            return '{'+Object.keys(value).sort().map(function(key){return JSON.stringify(key)+':'+canonical(value[key]);}).join(',')+'}';
        }
        function same(a,b){
            // Objects on the real adapter's ASCII/sort_keys wire have no
            // significant key order. Validate ALL fields before comparing
            // normalized copies; arrays keep their exact order and types.
            return canonical(JSON.parse(encode(a)))===canonical(JSON.parse(encode(b)));
        }
        function shape(value,keys){return !!value&&typeof value==='object'&&!Array.isArray(value)&&
            same(Object.keys(value).sort(),keys.slice().sort());}
        function copy(value){return JSON.parse(encode(value));}
        function hash(value){return typeof value==='string'&&/^[0-9a-f]{64}$/.test(value);}
        function receiptShape(value){
            if(!value||!hash(value.sha256))return false;
            if(shape(value,['path','sha256'])||shape(value,['path','sha256','format'])&&value.format==='physical_complete_json_v1')
                return typeof value.path==='string'&&!!value.path;
            return shape(value,['format','context_sha256','sequence','sha256'])&&
                value.format==='physical_canonical_receipts_v2_candidate'&&hash(value.context_sha256)&&
                typeof value.sequence==='number'&&isFinite(value.sequence)&&Math.floor(value.sequence)===value.sequence&&
                value.sequence>=0&&value.sequence<=9007199254740991;
        }
        var keys=['planId','planHash','creationSessionKey','initializationSha256'];
        encode(opening);encode(contract);
        if(typeof factory!=='function'||typeof literalPinFactory!=='function'||typeof requireAuthority!=='function'||!shape(opening,keys)||
                typeof opening.planId!=='string'||!opening.planId||opening.planId!==contract.creation_plan.id||
                keys.slice(1).some(function(key){return !hash(opening[key]);})||opening.initializationSha256!==contract.initialization_sha256)
            throw Error('Exact original creation RPC opening required');
        var original=copy(opening),openingText=encode(opening),contractText=encode(contract),
            matchesContract=literalPinFactory(contractText,encode),
            failed=false,busy=false,writes=false,active=null,exchanges=[],rawErrors=[];
        function guard(){
            if(failed||createFixedPlaylistCreationPorts!==factory||createEventBirthLiteralPin!==literalPinFactory||
                    encode(opening)!==openingText||encode(original)!==openingText||!matchesContract(contract))
                throw Error('Original creation RPC binding/factory changed');
            if(requireAuthority(original,contract)!==true)throw Error('Original creation RPC authority refused');
            if(failed||createFixedPlaylistCreationPorts!==factory||createEventBirthLiteralPin!==literalPinFactory||
                    encode(opening)!==openingText||encode(original)!==openingText||!matchesContract(contract))
                throw Error('Creation RPC authority changed during callback');
            return true;
        }
        function verify(phase,bound,receipt,entry){
            guard();var proof=active&&active.proof;
            return bound===contract&&proof&&shape(proof,['kind','session_key','initialization_sha256','phase','receipt','entry'])&&
                proof.kind==='python_verified_creation_journal'&&proof.session_key===original.creationSessionKey&&
                proof.initialization_sha256===original.initializationSha256&&proof.phase===phase&&receiptShape(receipt)&&
                same(proof.receipt,receipt)&&same(proof.entry,entry);
        }
        guard();var ports=factory(studio,contract,function(bound){if(bound!==contract)throw Error('Original creation contract identity required');return guard();},verify);
        var modeOpening={planId:original.planId,planHash:original.planHash,
            newPlaylistModeSessionKey:original.creationSessionKey,initializationSha256:original.initializationSha256};
        function dispatch(command,input){
            if(failed||busy){failed=true;throw Error('Creation RPC cannot reenter or continue after failure');}
            busy=true;var exchange={command:command,reply:null};exchanges.push(exchange);
            try{
                if(typeof command!=='string')throw Error('Fixed creation RPC command required');
                var parts=command.split('.'),kind=parts[0],verb=parts[1],member=kind==='member'||kind==='weights';
                if(parts.length!==2||['birth','placement','track','container','member','weights','mode'].indexOf(kind)<0)
                    throw Error('Unknown fixed creation RPC phase');
                var extra=verb==='open'?[]:kind==='mode'?['payload']:verb==='accept'?['receipt','proof']:[];
                if(member)extra=extra.concat(['operationId']);
                encode(input);
                if(!shape(input,keys.concat(extra))||keys.some(function(key){return input[key]!==original[key];})||
                        member&&(typeof input.operationId!=='string'||!/^[A-Za-z0-9_.-]{1,128}$/.test(input.operationId)))
                    throw Error('Exact creation RPC session/request required');
                guard();
                if(verb==='open'){
                    var port;
                    if(kind==='birth')port=ports.eventBirth();
                    else if(kind==='placement')port=ports.eventPlacement();
                    else if(kind==='track')port=ports.track();
                    else if(kind==='container')port=ports.container();
                    else if(kind==='member')port=ports.member(input.operationId);
                    else if(kind==='weights')port=ports.weights(input.operationId);
                    else port=ports.mode(modeOpening);
                    active={kind:kind,operationId:member?input.operationId:null,port:port,proof:null};
                    exchange.reply={opened:true};
                }else{
                    if(!active||active.kind!==kind||member&&active.operationId!==input.operationId)
                        throw Error('Original active creation phase/operation required');
                    if(kind==='mode'){
                        if(['prepare_next','accept_journal','write_prepared','read_report','acknowledge_report'].indexOf(verb)<0)
                            throw Error('Unknown original mode RPC verb');
                        if(verb==='write_prepared')writes=true;
                        exchange.reply=active.port.dispatch(verb,input.payload);
                    }else if(verb==='prepare')exchange.reply=kind==='birth'||kind==='track'||kind==='container'?active.port.prepare():active.port.prepareNext();
                    else if(verb==='accept'){
                        active.proof=copy(input.proof);
                        exchange.reply=kind==='birth'||kind==='track'||kind==='container'?active.port.acceptIntent(input.receipt):active.port.acceptJournal(input.receipt);
                    }else if(verb==='write'){
                        writes=true;
                        exchange.reply=kind==='birth'||kind==='track'||kind==='container'?active.port.createOnce():active.port.writePrepared();
                        active.proof=null;
                    }else if(verb==='current'&&(kind==='member'||kind==='weights'))exchange.reply=active.port.readCurrent();
                    else throw Error('Unknown fixed creation RPC verb');
                }
                guard();return exchange.reply;
            }catch(error){
                failed=true;rawErrors.push(error);exchange.error=error;
                error.creationRpcFailure={command:command,reply:exchange.reply,writes_may_have_applied:writes,
                    state_uncertain:writes,native_qualified:false,release_authorized:false};
                throw error;
            }finally{busy=false;}
        }
        return {dispatch:dispatch,rawExchanges:exchanges,rawErrors:rawErrors};
    };
})(createFixedPlaylistCreationPorts,createEventBirthLiteralPin);
