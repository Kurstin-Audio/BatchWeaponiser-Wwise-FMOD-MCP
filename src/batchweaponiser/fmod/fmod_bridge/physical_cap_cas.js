// One bounded physical change. Compare the full native observations locally.
// Only serialized evidence copies are projected. No other live property is set.
function physicalCapCAS(input) {
    "use strict";
    function check(ok, reason) { if(!ok) throw Error(reason); }
    function fence(current) {
        var project=studio.project;
        check(project.filePath===input.project && project.workspace.id===input.workspace,"Project changed");
        var event=project.lookup(input.event), master=project.lookup(input.mixer);
        check(event.isValid===true && event.id===input.event && event.entity==="Event" &&
            !event.isPlaying() && master.isValid===true && master.entity==="EventMixerMaster" &&
            master.id===input.mixer && event.masterTrack.mixerGroup.id===master.id &&
            event.mixer.masterBus.id===master.id && master.groupTrack.event.id===event.id &&
            master.mixer.event.id===event.id && master.instanceStealing===input.stealing &&
            master.maxInstances===current,"Physical owner changed or playing");
        return master;
    }
    function capture(current) {
        fence(current);
        var raw=readEventPhysicalState(input.event,10000,input.nonce);
        check(raw.complete===true && !raw.truncated && !raw.problems.length,"Incomplete physical graph");
        function normalize(rows) {
            var hits=rows.filter(function(r){return r.id===input.mixer;});
            check(hits.length===1 && hits[0].entity==="EventMixerMaster" &&
                  hits[0].properties.instanceStealing===input.stealing &&
                  hits[0].properties.maxInstances===current,"Mixer evidence differs");
            hits[0].properties.maxInstances=input.before;
        }
        [raw.census_before,raw.census].forEach(function(c){
            normalize(c.passes.first.nodes);normalize(c.passes.second.nodes);
        });
        normalize(raw.graph_before.graph.nodes);normalize(raw.graph_after.graph.nodes);
        check(sha256Utf8(JSON.stringify(raw))===input.digest,"Unexpected physical graph delta");
        return fence(current);
    }
    check([1,2,4].indexOf(input.value)>=0 && input.before!==input.value,"Invalid target");
    var master=capture(input.before);
    if(!input.apply)return JSON.stringify({ready:true,digest:input.digest});
    var result={ok:false,challenge:input.challenge,digest:input.digest,restored:false};
    try {
        master.maxInstances=input.value;
        capture(input.value);
        result.ok=true;
    } catch(e) {
        result.error=String(e);
        // Never undo an unrelated drift. Restore only a fully proved target delta.
        try {
            var owner=capture(input.value);
            owner.maxInstances=input.before;
            capture(input.before);
            result.restored=true;
        } catch(recovery) {result.recoveryError=String(recovery);}
    }
    return JSON.stringify(result);
}
