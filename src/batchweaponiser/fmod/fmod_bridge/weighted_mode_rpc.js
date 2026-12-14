/* Private fixed weighted mode protocol, not a public Bridge export/authority. */
function createWeightedModeRpcHost(studio,opening,contract,weightHost,requireAuthority){
    function canonical(value){if(value===null||typeof value!=='object')return JSON.stringify(value);
        if(Array.isArray(value))return '['+value.map(canonical).join(',')+']';
        return '{'+Object.keys(value).sort().map(function(key){return JSON.stringify(key)+':'+canonical(value[key]);}).join(',')+'}';}
    function same(left,right){return canonical(left)===canonical(right);}
    function shape(value,keys){return !!value&&typeof value==='object'&&!Array.isArray(value)&&same(Object.keys(value).sort(),keys.slice().sort());}
    function receiptShape(receipt){
        if(!receipt||typeof receipt.sha256!=='string'||!/^[0-9a-f]{64}$/.test(receipt.sha256))return false;
        if(shape(receipt,['path','sha256'])||shape(receipt,['path','sha256','format'])&&receipt.format==='physical_complete_json_v1')
            return typeof receipt.path==='string'&&!!receipt.path;
        // Shape/session attestation only. The original Python authority must
        // independently verify Token-selected storage and complete disk bytes.
        return shape(receipt,['format','context_sha256','sequence','sha256'])&&
            receipt.format==='physical_canonical_receipts_v2_candidate'&&
            typeof receipt.context_sha256==='string'&&/^[0-9a-f]{64}$/.test(receipt.context_sha256)&&
            typeof receipt.sequence==='number'&&isFinite(receipt.sequence)&&Math.floor(receipt.sequence)===receipt.sequence&&
            receipt.sequence>=0&&receipt.sequence<=9007199254740991;
    }
    var keys=['planId','planHash','newPlaylistModeSessionKey','initializationSha256'];
    if(typeof requireAuthority!=='function'||typeof createFixedWeightedModeBridgeAdapter!=='function'||typeof createNewWeightedModeRuntime!=='function'||
            !shape(opening,keys)||opening.planId!==contract.creation_plan.id||opening.initializationSha256!==contract.initialization_sha256||
            keys.slice(1).some(function(key){return typeof opening[key]!=='string'||!/^[0-9a-f]{64}$/.test(opening[key]);}))
        throw Error('Exact original weighted RPC opening and fixed components required');
    var original=JSON.parse(JSON.stringify(opening)),openingText=canonical(opening),contractText=canonical(contract),
        failed=false,busy=false,attestation=null,journalProof=null,rawErrors=[],exchanges=[];
    function guard(){
        if(failed||canonical(opening)!==openingText||canonical(original)!==openingText||canonical(contract)!==contractText||requireAuthority(original,contract)!==true)
            throw Error('Original weighted RPC authority/binding changed');
        if(failed||canonical(opening)!==openingText||canonical(original)!==openingText||canonical(contract)!==contractText)
            throw Error('Original weighted RPC authority changed during callback');return true;
    }
    function verify(kind,bound,receipt,value){
        guard();var proof=kind==='journal'&&attestation===null?journalProof:attestation;
        if(bound!==contract||!proof||proof.session_key!==original.newPlaylistModeSessionKey||
                proof.initialization_sha256!==original.initializationSha256||!same(proof.receipt,receipt)||
                !receiptShape(receipt))return false;
        if(kind==='journal'){
            var accepted=shape(proof,['kind','session_key','initialization_sha256','receipt','entry'])&&
                proof.kind==='python_verified_original_journal'&&same(proof.entry,value);
            if(accepted&&attestation!==null)journalProof=JSON.parse(JSON.stringify(proof));return accepted;
        }
        return kind==='report'&&shape(proof,['kind','session_key','initialization_sha256','receipt','binding'])&&
            proof.kind==='python_verified_original_report'&&same(proof.binding,value);
    }
    guard();var fixed=createFixedWeightedModeBridgeAdapter(contract,guard,verify),
        runtime=createNewWeightedModeRuntime(studio,contract,weightHost,fixed),port=runtime.createRetainedPort();
    function dispatch(stage,input){
        if(busy){failed=true;throw Error('Original weighted RPC cannot reenter');}
        if(failed)throw Error('Failed weighted RPC cannot continue');busy=true;
        var exchange={stage:stage,reply:null,error:null};exchanges.push(exchange);
        function publish(value){exchange.reply=value;guard();return value;}
        try{
            var extra={prepare_next:[],write_prepared:[],read_report:['binding','offset'],accept_journal:['receipt','proof'],acknowledge_report:['binding','receipt','proof']}[stage];
            if(!extra||!shape(input,keys.concat(extra))||keys.some(function(key){return input[key]!==original[key];}))
                throw Error('Unknown weighted RPC stage or original binding mismatch');
            guard();
            if(stage==='prepare_next')return publish(port.prepareNext());
            if(stage==='write_prepared')return publish(port.writePrepared());
            if(stage==='read_report')return publish(port.read(input.binding,input.offset));
            attestation=JSON.parse(JSON.stringify(input.proof));
            try{return publish(stage==='accept_journal'?port.acceptJournal(input.receipt):port.acknowledge(input.binding,input.receipt));}
            finally{attestation=null;}
        }catch(error){failed=true;rawErrors.push(error);exchange.error=error;throw error;}
        finally{busy=false;}
    }
    return {dispatch:dispatch,rawErrors:rawErrors,rawExchanges:exchanges};
}
