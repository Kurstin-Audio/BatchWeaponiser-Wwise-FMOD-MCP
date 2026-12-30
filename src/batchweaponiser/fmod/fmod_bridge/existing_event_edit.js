// Fixed transaction for one existing Event. No user expressions, Save or Build.
function existingEventEdit(input) {
    "use strict";
    var p=studio.project, op=input.operation;
    function check(ok, reason) { if(!ok) throw Error(reason); }
    function identity() {
        check(p.filePath===input.project && p.workspace.id===input.workspace,"Project changed");
    }
    function live(id, type) {
        var item=p.lookup(id);
        check(item && item.id===id && item.entity===type && item.isValid===true,"Invalid "+type);
        return item;
    }
    function member(items, id) {
        return items.filter(function(x){return x && x.id===id && x.isValid===true;}).length===1;
    }
    function graph() {
        identity();
        var result=reviewLiveEventGraph(readEventGraph(op.event,10000),op.event,10000);
        check(result.complete && result.event.id===op.event,"Incomplete Event");
        return result;
    }
    function finite(x) {return typeof x==="number" && isFinite(x);}
    identity();
    var event=live(op.event,"Event"), original=graph(), cmd, track, sheet, target, receipt;
    check(original.graph_sha256===op.expected_event_graph_sha256,"Stale Event graph");
    check(!event.isPlaying(),"Stop the Event before editing");
    if(op.type==="add_parameter_event_instrument") {
        track=live(op.track,"GroupTrack");
        sheet=live(op.parameter,"ParameterProxy");
        target=live(op.target_event,"Event");
        var def=sheet.preset, slot=op.parameter_value;
        check(target.id!==event.id && member(event.groupTracks,track.id) && member(event.parameters,sheet.id) &&
            track.event.id===event.id && sheet.event.id===event.id,"Foreign placement");
        check(def && def.isValid===true && def.entity==="GameParameter" && [1,2].indexOf(def.parameterType)>=0 &&
            finite(slot) && Math.floor(slot)===slot && finite(def.minimum) && finite(def.maximum) &&
            slot>=def.minimum && slot<=def.maximum,"Outside discrete parameter range");
        if(def.parameterType===2)check(Array.isArray(def.enumerationLabels) &&
            slot>=0 && slot<def.enumerationLabels.length,"Unknown enumeration slot");
        var reused=false;
        sheet.modules.forEach(function(s){
            check(s.isValid===true && s.parameter.id===sheet.id && finite(s.start) && finite(s.length) &&
                s.length>0 && s.audioTrack.isValid===true,"Invalid parameter module");
            if(s.audioTrack.id===track.id) {
                check(s.start>=slot+1 || s.start+s.length<=slot,"Occupied parameter slot");
                if(s.entity==="EventSound" && s.event.id===target.id && s.event.isValid===true) reused=true;
            }
        });
        check(reused,"Only an existing child reference on this track can be reused");
        receipt={preset:def.id,slot:slot,track:track.id,target:target.id};
    } else {
        check(op.type==="set_command_enabled","Unsupported existing Event edit");
        cmd=live(op.command,"CommandSound");
        target=live(op.target_parameter,"GameParameter");
        check(cmd.commandType===3 && cmd.commandTarget.id===target.id && cmd.commandTarget.isValid===true &&
            finite(cmd.targetValue) && cmd.targetValue===op.expected_target_value &&
            cmd.audioTrack.event.id===event.id && member(event.groupTracks,cmd.audioTrack.id) &&
            member(cmd.audioTrack.modules,cmd.id) && cmd.parameter.id===event.timeline.id &&
            member(event.timeline.modules,cmd.id),"Wrong command, owner or target");
        check(cmd.properties.triggerProbabilityEnabled && cmd.properties.triggerProbability &&
            cmd.triggerProbabilityEnabled===op.expected_enabled_flag &&
            cmd.triggerProbability===op.expected_probability,"Unsupported or changed command probability");
        receipt={command:cmd.id,target:target.id,original_probability:cmd.triggerProbability,
            original_enabled_flag:cmd.triggerProbabilityEnabled};
    }
    if(!input.apply)return JSON.stringify(receipt);
    check(canonicalJson(input.expected)===canonicalJson(receipt) &&
          graph().graph_sha256===original.graph_sha256,"Edit changed after preview");
    identity();
    var sound=null, attempted=false;
    try {
        if(cmd) {
            attempted=true;
            cmd.triggerProbability=op.enabled?op.restore_probability:0;
            identity();
            cmd.triggerProbabilityEnabled=op.enabled?op.restore_enabled_flag:true;
            check(cmd.triggerProbability===(op.enabled?op.restore_probability:0) &&
                cmd.triggerProbabilityEnabled===(op.enabled?op.restore_enabled_flag:true),"Command readback failed");
        } else {
            sound=p.create("EventSound");
            check(sound && sound.entity==="EventSound" && sound.id && !sound.audioTrack &&
                !sound.parameter && !sound.event && !original.nodes.some(function(n){return n.id===sound.id;}),
                "Unexpected EventSound allocation");
            attempted=true;
            identity(); sound.audioTrack=track;
            identity(); sound.parameter=sheet;
            identity(); sound.start=op.parameter_value;
            identity(); sound.length=1;
            identity(); sound.event=target;
            identity(); sound.isCutoff=true;
            check(sound.isValid===true && sound.start===slot && sound.length===1 &&
                sound.isCutoff===true && sound.event.id===target.id && member(track.modules,sound.id) &&
                member(sheet.modules,sound.id) && member(target.references,sound.id) &&
                !sound.triggerConditions.length && !sound.parameters.length,"EventSound readback failed");
            receipt.created=sound.id;
        }
        var after=graph(), nodes=after.nodes, edges=after.edges;
        if(cmd) {
            var changed=original.nodes.filter(function(n){return n.id===cmd.id;})[0];
            changed.triggerProbability=cmd.triggerProbability;
            changed.properties.triggerProbability=cmd.triggerProbability;
            changed.properties.triggerProbabilityEnabled=cmd.triggerProbabilityEnabled;
        } else {
            nodes=nodes.filter(function(n){return n.id!==sound.id;});
            edges=edges.filter(function(e){return e.source!==sound.id && e.target!==sound.id;});
            check(after.nodes.length===nodes.length+1,"Missing EventSound");
        }
        check(canonicalJson(original.nodes)===canonicalJson(nodes) &&
            canonicalJson(original.edges)===canonicalJson(edges) &&
            canonicalJson(original.event)===canonicalJson(after.event),"Unexpected Event delta");
        receipt.after=after.graph_sha256;
        identity();
        return JSON.stringify(receipt);
    } catch(err) {
        identity();
        if(attempted && cmd && cmd.isValid===true && cmd.commandTarget.id===target.id &&
                cmd.targetValue===op.expected_target_value && cmd.audioTrack.event.id===op.event &&
                cmd.parameter.id===event.timeline.id && member(event.timeline.modules,cmd.id) &&
                [op.expected_enabled_flag,op.enabled?op.restore_enabled_flag:true].indexOf(cmd.triggerProbabilityEnabled)>=0 &&
                [op.expected_probability,op.enabled?op.restore_probability:0].indexOf(cmd.triggerProbability)>=0) {
            cmd.triggerProbability=op.expected_probability;
            identity(); cmd.triggerProbabilityEnabled=op.expected_enabled_flag;
        } else if(attempted && sound && sound.isValid===true && sound.audioTrack.id===track.id &&
                sound.parameter.id===sheet.id && sound.event && sound.event.id===target.id) {
            identity(); p.deleteObject(sound);
        }
        throw err;
    }
}
