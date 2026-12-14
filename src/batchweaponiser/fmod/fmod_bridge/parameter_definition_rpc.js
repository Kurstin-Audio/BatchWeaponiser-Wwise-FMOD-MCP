/* Private fixed DATA protocol. No public registration or arbitrary script.
 * Receipt proofs are attestations by the original Python host, not filesystem
 * verification in JS and NEVER a replacement for Token/lease/Metadata guards.
 */
function createParameterDefinitionRpc(opening,contract,requireAuthority,recoveryScope){
    "use strict";
    function canonical(v){if(v===null||typeof v!=="object")return JSON.stringify(v);
        if(Array.isArray(v))return "["+v.map(canonical).join(",")+"]";
        return "{"+Object.keys(v).sort().map(function(k){return JSON.stringify(k)+":"+canonical(v[k]);}).join(",")+"}";}
    function same(a,b){return canonical(a)===canonical(b);}
    function shape(value,keys){return !!value&&typeof value==="object"&&!Array.isArray(value)&&same(Object.keys(value).sort(),keys.slice().sort());}
    function copy(value){return JSON.parse(JSON.stringify(value));}
    var keys=["session_key","contract_sha256","reader_sha256","runtime_sha256","rpc_sha256","report_store_sha256"];
    var recoverable=!!opening&&Object.prototype.hasOwnProperty.call(opening,"recovery_sha256"),scopeMethod=recoveryScope;
    if(recoverable)keys=keys.concat(["state_reader_sha256","recovery_sha256"]);
    if(!shape(opening,keys)||keys.some(function(k){return typeof opening[k]!=="string"||!/^[0-9a-f]{64}$/.test(opening[k]);})||
            opening.contract_sha256!==contract.contract_sha256||typeof requireAuthority!=="function"||
            typeof createJsonReportStore!=="function"||typeof createParameterDefinitionRuntime!=="function"||
            recoverable&&(typeof recoveryScope!=="function"||typeof createParameterOwnedRecovery!=="function"||typeof readParameterState!=="function"))
        throw Error("Exact fixed parameter RPC opening and original authority required");
    var original=copy(opening),contractText=canonical(contract),busy=false,failed=false,completed=false;
    var active=null,currentRecord=null,recordStore=null,recordHashes=[],accepted=[],result=null,resultStore=null;
    var recovery=null,recoveryCompleted=false,recoveryRecord=null,recoveryStore=null,recoveryHashes=[],recoveryAccepted=[],recoveryActive=null;
    var recoveryResult=null,recoveryResultStore=null;
    var guardMethod=requireAuthority;
    function guard(){
        if(failed||!same(opening,original)||canonical(contract)!==contractText||requireAuthority!==guardMethod||
                recoverable&&recoveryScope!==scopeMethod||
                guardMethod(copy(original),copy(contract))!==true||failed||!same(opening,original)||canonical(contract)!==contractText)
            throw Error("Original parameter RPC authority/source/session changed");
        return true;
    }
    function receiptShape(value){return shape(value,["path","sha256"])&&typeof value.path==="string"&&!!value.path&&
        typeof value.sha256==="string"&&/^[0-9a-f]{64}$/.test(value.sha256);}
    function proofShape(proof){return shape(proof,["sequence","record_sha256","receipt"])&&
        typeof proof.sequence==="number"&&isFinite(proof.sequence)&&Math.floor(proof.sequence)===proof.sequence&&
        proof.sequence>=0&&typeof proof.record_sha256==="string"&&/^[0-9a-f]{64}$/.test(proof.record_sha256)&&receiptShape(proof.receipt);}
    function verify(bound,row,receipt,boundary){
        guard();var proof=active&&(boundary==="accept"?active[0]:active[row.sequence]);
        if(!same(bound,contract)||!proofShape(proof)||proof.sequence!==row.sequence||
                proof.record_sha256!==recordHashes[row.sequence]||!same(proof.receipt,receipt))return false;
        return boundary==="accept"||same(accepted[row.sequence],proof);
    }
    function recoveryVerify(bound,row,receipt,boundary){
        guard();var proof=recoveryActive&&(boundary==="accept"?recoveryActive[0]:recoveryActive[row.sequence]);
        return same(bound,contract)&&proofShape(proof)&&proof.sequence===row.sequence&&
            proof.record_sha256===recoveryHashes[row.sequence]&&same(proof.receipt,receipt)&&
            (boundary==="accept"||same(recoveryAccepted[row.sequence],proof));
    }
    var host={mode:"deferred_parameter_ack_v1",requirePermission:function(){return guard();},verifyReceipt:verify};
    if(recoverable){host.enableOwnedRecovery=true;host.requireRecoveryPermission=function(){return guard();};
        host.verifyRecoveryReceipt=recoveryVerify;host.verifyRecoveryScope=function(bound,phase,state){
            guard();return same(bound,contract)&&scopeMethod(copy(original),copy(contract),phase,copy(state))===true;
        };}
    guard();var session=createParameterDefinitionRuntime(contract,host);
    function retainedRecovery(){
        if(recovery===null)throw Error("Original recovery session was never opened");
        if(recoveryResult===null)recoveryResult=recovery.inspect();
        if(recoveryResultStore===null)recoveryResultStore=createJsonReportStore(recoveryResult);
        return recoveryResultStore.manifest();
    }
    function recoveryDispatch(stage,payload){
        if(!completed||result===null||result.ok!==true||recoveryCompleted)throw Error("Successful original parameter session required for recovery");
        if(!Array.isArray(payload.creation_proofs)||!same(payload.creation_proofs,accepted))throw Error("All original creation proofs required for recovery");
        active=copy(payload.creation_proofs);guard();
        if(stage==="recovery_open"){
            if(recovery!==null)throw Error("Original recovery can only be opened once");
            recovery=session.createOwnedRecovery();return {opened:true};
        }
        if(recovery===null)throw Error("Original recovery must be opened first");
        if(stage==="recovery_prepare"){
            if(!Array.isArray(payload.proofs)||!same(payload.proofs,recoveryAccepted))throw Error("All original recovery prepare proofs required");
            recoveryActive=copy(payload.proofs);return recovery.prepare();
        }
        if(stage==="recovery_next_record"){
            var row=recovery.nextRecord();if(row===null)return null;
            if(recoveryRecord===null){recoveryRecord=copy(row);recoveryStore=createJsonReportStore(recoveryRecord);
                if(recoveryStore.manifest().bytes>2*1024*1024)throw Error("Recovery record exceeds original byte budget");
                recoveryHashes[row.sequence]=recoveryStore.manifest().sha256;
            }else if(!same(recoveryRecord,row))throw Error("Original recovery record changed");
            return {sequence:row.sequence,manifest:recoveryStore.manifest()};
        }
        if(stage==="recovery_read_record"){
            if(recoveryStore===null||payload.sha256!==recoveryStore.manifest().sha256)throw Error("Original recovery record digest required");
            return recoveryStore.read(payload.offset);
        }
        if(stage==="recovery_acknowledge"){
            if(recoveryRecord===null||!proofShape(payload.proof)||payload.proof.sequence!==recoveryRecord.sequence)
                throw Error("Exact pending recovery proof required");
            recoveryActive=[copy(payload.proof)];var value=recovery.acknowledge(payload.proof.receipt);
            recoveryAccepted.push(copy(payload.proof));recoveryRecord=null;recoveryStore.discard();recoveryStore=null;return value;
        }
        if(!Array.isArray(payload.proofs)||!same(payload.proofs,recoveryAccepted))throw Error("All original recovery proofs required");
        recoveryActive=copy(payload.proofs);
        if(stage==="recovery_delete_prepared")return recovery.deletePrepared();
        recoveryResult=recovery.finish();recoveryCompleted=true;return {complete:true,manifest:retainedRecovery()};
    }
    function retainedResult(){
        if(result===null&&failed){try{session.abort("Fixed RPC stopped after failure");}catch(abortError){}}
        if(result===null)result=session.inspect();
        if(resultStore===null)resultStore=createJsonReportStore(result);
        return resultStore.manifest();
    }
    function dispatch(stage,payload){
        if(busy){failed=true;throw Error("Parameter RPC cannot reenter");}
        var commands={prepare:[],next_record:[],read_record:["sha256","offset"],acknowledge:["proof"],
            write_prepared:["proofs"],finish:["proofs"],abort:["reason"],result_manifest:[],read_result:["sha256","offset"]};
        if(recoverable){
            ["recovery_open","recovery_prepare","recovery_next_record"].forEach(function(name){commands[name]=["creation_proofs"];});
            commands.recovery_prepare=["creation_proofs","proofs"];
            commands.recovery_read_record=["creation_proofs","sha256","offset"];
            commands.recovery_acknowledge=["creation_proofs","proof"];
            commands.recovery_delete_prepared=["creation_proofs","proofs"];commands.recovery_finish=["creation_proofs","proofs"];
            commands.recovery_abort=["reason"];commands.recovery_result_manifest=[];commands.recovery_read_result=["sha256","offset"];
        }
        var extra=typeof stage==="string"&&Object.prototype.hasOwnProperty.call(commands,stage)?commands[stage]:null;
        if(!extra||!shape(payload,keys.concat(extra))||keys.some(function(k){return payload[k]!==original[k];})){
            failed=true;throw Error("Unknown fixed parameter RPC stage or binding");
        }
        var recovering=stage.indexOf("recovery_")===0;
        var diagnostic=stage==="result_manifest"||stage==="read_result"||stage==="abort"||
            stage==="recovery_result_manifest"||stage==="recovery_read_result"||stage==="recovery_abort";
        if((failed||completed&&!recovering)&&!diagnostic)throw Error("Terminal parameter RPC cannot continue");
        busy=true;
        try{
            if(diagnostic){
                if(recovering){
                    if(stage==="recovery_abort"){
                        failed=true;if(recovery!==null&&!recoveryCompleted){try{recovery.abort(payload.reason);}catch(ignored){}}
                        return {aborted:true,completed:recoveryCompleted};
                    }
                    if(!failed&&!recoveryCompleted)throw Error("Recovery result is not terminal");
                    var recoveryManifest=retainedRecovery();if(stage==="recovery_result_manifest")return recoveryManifest;
                    if(payload.sha256!==recoveryManifest.sha256)throw Error("Original recovery result digest required");
                    return recoveryResultStore.read(payload.offset);
                }
                if(stage==="abort"){
                    if(!completed&&result===null){
                        failed=true;try{session.abort(payload.reason);}catch(abortError){}
                        result=session.inspect();
                    }
                    return {aborted:failed,completed:completed};
                }
                if(!failed&&!completed)throw Error("Parameter result is not terminal");
                var manifest=retainedResult();
                if(stage==="result_manifest")return manifest;
                if(payload.sha256!==manifest.sha256)throw Error("Original parameter result digest required");
                return resultStore.read(payload.offset);
            }
            guard();var value;
            if(recovering)value=recoveryDispatch(stage,payload);
            else if(stage==="prepare")value=session.prepare();
            else if(stage==="next_record"){
                var row=session.nextRecord();
                if(row===null)value=null;
                else{
                    if(currentRecord===null){
                        currentRecord=copy(row);recordStore=createJsonReportStore(currentRecord);
                        var recordManifest=recordStore.manifest();
                        if(recordManifest.bytes>2*1024*1024)throw Error("Parameter record exceeds original byte budget");
                        recordHashes[row.sequence]=recordManifest.sha256;
                    }else if(!same(currentRecord,row))throw Error("Original pending parameter record changed");
                    value={sequence:row.sequence,manifest:recordStore.manifest()};
                }
            }else if(stage==="read_record"){
                if(recordStore===null||payload.sha256!==recordStore.manifest().sha256)throw Error("Original pending record digest required");
                value=recordStore.read(payload.offset);
            }else if(stage==="acknowledge"){
                if(currentRecord===null||!proofShape(payload.proof)||payload.proof.sequence!==currentRecord.sequence)
                    throw Error("One exact pending parameter proof required");
                active=[copy(payload.proof)];
                value=session.acknowledge(payload.proof.receipt);
                accepted.push(copy(payload.proof));currentRecord=null;recordStore.discard();recordStore=null;
            }else{
                if(!Array.isArray(payload.proofs)||payload.proofs.length!==accepted.length||!same(payload.proofs,accepted))
                    throw Error("All original freshly verified parameter proofs required");
                active=copy(payload.proofs);
                if(stage==="write_prepared")value=session.writePrepared();
                else{result=session.finish();completed=true;value={complete:true,manifest:retainedResult()};}
            }
            guard();if(failed)throw Error("Parameter RPC failed during callback");return value;
        }catch(error){
            failed=true;
            if(recovering&&recovery!==null&&!recoveryCompleted){try{recovery.abort("Fixed recovery RPC failed");}catch(ignored){}}
            if(result===null){try{session.abort("Fixed parameter RPC failed");}catch(abortError){}result=session.inspect();}
            throw error;
        }finally{active=null;recoveryActive=null;busy=false;}
    }
    return {dispatch:dispatch,inspect:function(){return {failed:failed,completed:completed,retained_result:result};}};
}
