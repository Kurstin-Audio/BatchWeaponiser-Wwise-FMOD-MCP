/* Fixed single-transaction Bridge host. Chunked complete reports are held until
 * the trusted Python receiver acknowledges its durable receipt. This is not
 * itself a Token/Metadata boundary or native qualification. No caller callbacks.
 */
function createInstanceLimitHost(scope, contract, operationId, env) {
    var runtime=createInstanceLimitRuntime(scope,contract,env),reports=Object.create(null),serial=0,failed=false,attempted=false,recovery=null,
        recoveryAttempted=false,recoveryReportId=null,openingAttempted=false,
        endAttempted=false,endReportId=null,recoveryCloseAttempted=false,recoveryCloseReportId=null;
    var sessionKey=env.sessionKey===undefined?null:env.sessionKey;
    if(sessionKey!==null&&(typeof sessionKey!=="string"||!/^[0-9a-f]{64}$/.test(sessionKey)))throw Error("Invalid physical report session key");
    if(typeof operationId!=="string"||!/^[A-Za-z0-9_.-]{1,128}$/.test(operationId))throw Error("Physical operationId is mandatory");
    function descriptor(id){var row=reports[id];if(!row)throw Error("Unknown physical report");
        return {report_id:id,total_chars:row.text.length,phase:row.phase,acknowledged:row.acknowledged,
            writes_may_have_applied:row.writes,state_uncertain:row.uncertain,native_qualified:false};}
    function report(stage,value,error){
        var state=runtime.inspect(),detail=error&&error.detail||null;
        var record={schema:1,operation_id:operationId,contract_sha256:contract.contract_sha256,
            stage:stage,result:value,error:error?{message:String(error.message||error),code:error.code||null,detail:detail}:null,state:state};
        if(sessionKey!==null)record.session_key=sessionKey;
        // Lossless fixed alias for the IDENTICAL complete history. Do not trim
        // rows, approximate equality, mutate original error or accept pointers.
        if(detail&&Array.isArray(detail.observations)&&detail.observations.length===state.observations.length&&
                detail.observations.every(function(row,index){return row===state.observations[index];})){
            var copied={};Object.keys(detail).forEach(function(key){if(key!=="observations")copied[key]=detail[key];});
            record.error.detail=copied;record.schema=2;record.error_observations_alias=true;
        }
        var text=JSON.stringify(record),id=operationId+"."+String(++serial);
        reports[id]={text:text,phase:detail&&detail.phase||stage,acknowledged:false,
            writes:state.writes_may_have_applied,uncertain:error?state.writes_may_have_applied:state.state_uncertain,
            nextOffset:0,receiverDigest:null};
        return descriptor(id);
    }
    function acknowledged(){return Object.keys(reports).every(function(id){return reports[id].acknowledged;});}
    function stageRefusal(stage,id){return {ok:false,message:"Physical "+stage+" is single-attempt; no retry.",
        report:id===null?null:descriptor(id)};}
    function recoveryReady(){return !!recovery&&recoveryReportId!==null&&reports[recoveryReportId].acknowledged&&
        (recovery.restored===true||recovery.verified===true)&&acknowledged();}
    return {
        verifyOpening:function(){
            if(openingAttempted)throw Error("Physical opening is single-attempt; no retry.");
            openingAttempted=true;return runtime.verifyOpening();
        },
        apply:function(){
            if(recoveryAttempted||endAttempted)throw Error("Physical forward cannot start after close or recovery.");
            if(attempted)throw Error("Physical host is single-attempt");
            attempted=true;
            try{return {ok:true,report:report("apply",runtime.apply(operationId),null)};}
            catch(error){failed=true;return {ok:false,report:report("apply",null,error),message:String(error.message||error)};}
        },
        recover:function(){
            if(!acknowledged())return {ok:false,restored:false,message:"Original physical reports must be acknowledged before inverse.",
                report:descriptor(Object.keys(reports).filter(function(id){return !reports[id].acknowledged;})[0])};
            if(recoveryAttempted)return {ok:false,restored:false,message:"Physical inverse is single-attempt; no retry.",
                report:recoveryReportId===null?null:descriptor(recoveryReportId)};
            recoveryAttempted=true;
            try{recovery=attempted?runtime.recover():runtime.verifyOpening();
                var restoredReport=report("recover",recovery,null);recoveryReportId=restoredReport.report_id;
                return {ok:true,restored:recovery.restored===true||recovery.verified===true,report:restoredReport};}
            catch(error){failed=true;recovery=null;var failedReport=report("recover",null,error);recoveryReportId=failedReport.report_id;
                return {ok:false,restored:false,report:failedReport,message:String(error.message||error)};}
        },
        verifyEnd:function(){
            if(endAttempted)return stageRefusal("close",endReportId);
            if(!acknowledged())return {ok:false,message:"Unacknowledged physical report forbids successful close.",
                report:descriptor(Object.keys(reports).filter(function(id){return !reports[id].acknowledged;})[0])};
            if(failed)throw Error("Failed physical attempt forbids successful close");
            endAttempted=true;
            try{return {ok:true,verification:runtime.verifyEnd()};}
            catch(error){failed=true;var failedEnd=report("close",null,error);endReportId=failedEnd.report_id;
                return {ok:false,report:failedEnd,message:String(error.message||error)};}
        },
        verifyRecoveryClose:function(){
            if(recoveryCloseAttempted)return stageRefusal("recovered close",recoveryCloseReportId);
            if(!recoveryReady())return {ok:false,message:"Verified recovery and complete report ACKs are required before recovery close.",
                report:acknowledged()?null:descriptor(Object.keys(reports).filter(function(id){return !reports[id].acknowledged;})[0])};
            recoveryCloseAttempted=true;
            try{return {ok:true,verification:attempted?runtime.verifyRestored():runtime.verifyOpening()};}
            catch(error){var failedClose=report("recovered_close",null,error);recoveryCloseReportId=failedClose.report_id;
                return {ok:false,report:failedClose,message:String(error.message||error)};}
        },
        canCloseRecovery:recoveryReady,
        readReport:function(id,offset,count){
            var row=reports[id];if(!row)throw Error("Unknown physical report");
            if(typeof offset!=="number"||Math.floor(offset)!==offset||offset<0||offset>row.text.length||
                    typeof count!=="number"||Math.floor(count)!==count||count<2||count>65536)
                throw Error("Physical report needs exact UTF-16 offset and bounded count2..65536");
            // Reads must be in-order; an ACK cannot skip unseen text.
            if(offset>row.nextOffset)throw Error("Physical report offset skips the delivered prefix");
            var end=Math.min(offset+count,row.text.length);
            if(end<row.text.length&&end>offset){
                var high=row.text.charCodeAt(end-1),low=row.text.charCodeAt(end);
                if(high>=0xd800&&high<=0xdbff&&low>=0xdc00&&low<=0xdfff)end--;
            }
            var chunk=row.text.slice(offset,end);row.nextOffset=Math.max(row.nextOffset,end);
            return {report_id:id,total_chars:row.text.length,offset:offset,next_offset:end,chunk:chunk,
                complete:end===row.text.length,native_qualified:false};
        },
        acknowledge:function(id,total,digest){
            var row=reports[id];if(!row||total!==row.text.length||row.nextOffset!==row.text.length||
                    typeof digest!=="string"||digest.length!==64||!/^[0-9a-f]{64}$/.test(digest))throw Error("Physical ACK requires the complete delivered report and receiver SHA256");
            if(row.acknowledged&&row.receiverDigest!==digest)throw Error("Physical ACK receipt is immutable");
            row.acknowledged=true;row.receiverDigest=digest;return descriptor(id);
        },
        inspect:function(){return {attempted:attempted,failed:failed,recovery_confirmed:!!recovery&&
            (recovery.restored===true||recovery.verified===true),reports:Object.keys(reports).map(descriptor),
            receipts:Object.keys(reports).filter(function(id){return reports[id].acknowledged;}).map(function(id){
                return {report_id:id,total_chars:reports[id].text.length,receiver_sha256:reports[id].receiverDigest};
            }),native_qualified:false};}
    };
}
