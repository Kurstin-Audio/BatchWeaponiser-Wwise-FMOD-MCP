/* Private native RPC facade. Python verifies disk; this validates its exact
 * session-bound attestation, not filesystem durability or Token permission.
 * Loaded only inside the fixed Bridge closure, not an exported public writer.
 */
function createNativeNewPlaylistModeRpcHost(opening,contract) {
    var original=JSON.parse(JSON.stringify(opening)),state=requirePlan(opening),attestation=null,journalProof=null,failed=false;
    var originalContract=scalarCanonical(contract);
    function same(a,b){return scalarCanonical(a)===scalarCanonical(b);}
    function shape(value,keys){return value && typeof value==='object' && !Array.isArray(value) &&
        same(Object.keys(value).sort(),keys.slice().sort());}
    function receiptShape(receipt){
        if(!receipt || typeof receipt.sha256!=='string' || !/^[0-9a-f]{64}$/.test(receipt.sha256))return false;
        if(shape(receipt,['path','sha256']) || shape(receipt,['path','sha256','format']) &&
                receipt.format==='physical_complete_json_v1')return typeof receipt.path==='string';
        // Only the exact private logical header. Python remains responsible
        // for Token-selected storage, complete disk bytes, context and index.
        return shape(receipt,['format','context_sha256','sequence','sha256']) &&
            receipt.format==='physical_canonical_receipts_v2_candidate' &&
            typeof receipt.context_sha256==='string' && /^[0-9a-f]{64}$/.test(receipt.context_sha256) &&
            typeof receipt.sequence==='number' && isFinite(receipt.sequence) &&
            Math.floor(receipt.sequence)===receipt.sequence && receipt.sequence>=0 && receipt.sequence<=9007199254740991;
    }
    function authority(input){
        if(failed || B._session!==state || requirePlan(input)!==state ||
                input.planId!==original.planId || input.planHash!==original.planHash ||
                input.newPlaylistModeSessionKey!==original.newPlaylistModeSessionKey ||
                input.initializationSha256!==original.initializationSha256 ||
                scalarCanonical(contract)!==originalContract)
            throw new BridgeError('E_SESSION_MISMATCH','Original private mode RPC binding changed or failed');
    }
    function verify(kind,bound,receipt,value){
        var proof=kind==='journal' && attestation===null?journalProof:attestation;
        if(!proof || bound!==contract && !same(bound,contract) ||
                proof.session_key!==original.newPlaylistModeSessionKey ||
                proof.initialization_sha256!==original.initializationSha256 ||
                !same(proof.receipt,receipt) || !receiptShape(receipt))return false;
        if(kind==='journal') {
            var valid=shape(proof,['kind','session_key','initialization_sha256','receipt','entry']) &&
                proof.kind==='python_verified_original_journal' && same(proof.entry,value);
            if(valid && attestation!==null)journalProof=JSON.parse(JSON.stringify(proof));
            return valid;
        }
        return kind==='report' && shape(proof,['kind','session_key','initialization_sha256','receipt','binding']) &&
            proof.kind==='python_verified_original_report' && same(proof.binding,value);
    }
    var port=createNativeNewPlaylistModeHost(opening,contract,verify);
    function dispatch(name,input){
        try {
            authority(input);
            if(name==='prepare_next')return port.prepareNext();
            if(name==='write_prepared')return port.writePrepared();
            if(name==='read_report')return port.read(input.binding,input.offset);
            if(name==='accept_journal' || name==='acknowledge_report') {
                if(attestation!==null)throw new BridgeError('E_BAD_ARGS','Receipt attestation already pending');
                attestation=JSON.parse(JSON.stringify(input.proof));
                try {return name==='accept_journal'?port.acceptJournal(input.receipt):port.acknowledge(input.binding,input.receipt);}
                finally {attestation=null;}
            }
            throw new BridgeError('E_BAD_ARGS','Unknown fixed private mode RPC stage');
        }catch(error){failed=true;throw error;}
    }
    return {dispatch:dispatch};
}
