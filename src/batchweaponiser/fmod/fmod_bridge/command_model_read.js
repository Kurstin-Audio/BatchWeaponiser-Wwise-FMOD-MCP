/* Fixed read-only Command model schema probe. No caller expressions or refs.
 * Reads model documents and command-named metadata candidates only; never
 * project objects, command setters, playback or window surfaces.
 * A numeric Enum default or candidate value is not a verified command
 * semantic mapping; interpretation stays outside this primitive.
 */
function readCommandModel() {
    var result={schema:1,mode:"readonly-command-model",complete:false,documents:{},
        identity_observations:[],enum_candidates:[],problems:[],command_mapping_verified:false,
        write_authorization:false};
    var baseline=null;
    function identity() {
        var value={project:String(studio.project.filePath).replace(/\\/g,"/"),
            workspace:String(studio.project.workspace.id),application:String(studio.application.filePath),
            version:[studio.version.productVersion,studio.version.majorVersion,studio.version.minorVersion],
            build:studio.version.buildNumber};
        result.identity_observations.push(value);
        if(baseline!==null && JSON.stringify(value)!==JSON.stringify(baseline))
            throw Error("Project/application/version changed during command model read");
        baseline=value;
    }
    function candidates(label, object) {
        var keys=Object.keys(object).sort();
        if(keys.length>2000) throw Error("Command metadata key budget exceeded");
        for(var i=0;i<keys.length;i++) {
            var key=keys[i];
            if(!/^[A-Za-z0-9_]*command[A-Za-z0-9_]*$/i.test(key)) continue;
            if(key.length>128) throw Error("Command metadata name budget exceeded");
            var value=object[key],row={path:label+"."+key};
            if(typeof value==="function") row.kind="function-not-invoked";
            else if(value!==null && typeof value==="object") {
                var members=Object.keys(value).sort();
                if(members.length>64) throw Error("Command metadata member budget exceeded");
                row.kind="object";row.members=[];
                for(var j=0;j<members.length;j++) {
                    var name=members[j],v=value[name];
                    if(name.length>128) throw Error("Command member name budget exceeded");
                    if(!((typeof v==="number" && isFinite(v)) || typeof v==="boolean" ||
                        v===null || (typeof v==="string" && v.length<=256)))
                        throw Error("Command metadata member is not a bounded primitive");
                    row.members.push({name:name,value:v});
                }
            } else if((typeof value==="number" && isFinite(value)) || typeof value==="boolean" ||
                value===null || (typeof value==="string" && value.length<=256)) {
                row.kind="scalar";row.value=value;
            } else throw Error("Command metadata is not a bounded primitive");
            result.enum_candidates.push(row);
            if(result.enum_candidates.length>64) throw Error("Command candidate budget exceeded");
        }
    }
    function observe() {
        identity();
        var names=["CommandSound","CommandTarget","Sound","GroupTrack","Event","Triggerable","TriggerCondition"],total=0;
        for(var i=0;i<names.length;i++) {
            identity();
            var name=names[i],model=studio.project.model[name];
            if(!model||typeof model.document!=="function") throw Error("Model document unavailable: "+name);
            var document=model.document();
            if(typeof document!=="string"||!document||document.length>131072)
                throw Error("Model document unreadable or too large: "+name);
            total+=document.length;
            if(total>524288) throw Error("Command model total document budget exceeded");
            result.documents[name]=document;
            identity();
        }
        candidates("studio.project.model.CommandSound",studio.project.model.CommandSound);
        candidates("studio.project",studio.project);
        candidates("studio",studio);
        identity();
        result.complete=true;
    }
    try { observe(); } catch(error) { result.problems.push(String(error)); }
    return result;
}
