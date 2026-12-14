/* Dedicated read-only diagnostic graph. Never usable as a normal writable graph.
 * One exact EventSound may be invalid; every other object must remain valid.
 * No relationship is pruned. No writes, ownership assignment or cleanup occurs.
 */
function readEventSoundRecoveryGraph(rootIds, cap, soundId) {
    var project=studio.project, nodes=[], queue=[], seen={}, problems=[], truncated=false;
    var edgesRead=0, fieldsRead=0, valuesRead=0, textRead=0, serializedChars=JSON.stringify(rootIds).length;
    var identity={project_path:project.filePath,workspace_id:String(project.workspace.id)};
    function live(o) {
        if(!o || !o.id || !o.entity || (o.isValid!==true &&
                !(o.isValid===false && String(o.id)===soundId && String(o.entity)==="EventSound")))
            throw Error("invalid reachable object outside exact diagnostic candidate");
        return o;
    }
    function enqueue(o) {
        live(o); var id=String(o.id);
        if(seen[id]) return id;
        if(queue.length>=cap) {truncated=true;throw Error("reachable node limit exceeded");}
        seen[id]=true; queue.push(o); return id;
    }
    function keys(map) {
        if(!map || typeof map!=="object") throw Error("object map is unavailable");
        var result=[];
        for(var key in map) {
            if(key==="parent" || key==="toString" || key==="dump") continue;
            fieldsRead++;
            if(fieldsRead>cap*64) {truncated=true;throw Error("map field limit exceeded");}
            result.push(key);
        }
        result.sort(); return result;
    }
    function property(value) {
        valuesRead++;
        if(typeof value==="string") textRead+=value.length;
        if(valuesRead>cap*64 || textRead>1000000) {truncated=true;throw Error("property value budget exceeded");}
        if(value===null || typeof value==="string" || typeof value==="boolean") return value;
        if(typeof value==="number" && isFinite(value)) return value;
        if(Object.prototype.toString.call(value)==="[object ArrayBuffer]") {
            if(typeof Uint8Array!=="function") throw Error("binary property reader unavailable");
            if(typeof value.byteLength!=="number" || value.byteLength>65536) {
                truncated=true;throw Error("binary property byte limit exceeded");
            }
            var bytes=new Uint8Array(value), hex="", digits="0123456789abcdef";
            if(bytes.buffer!==value || bytes.byteLength!==value.byteLength) throw Error("invalid ArrayBuffer identity");
            valuesRead+=bytes.length;textRead+=bytes.length*2;
            if(valuesRead>cap*64 || textRead>1000000) {truncated=true;throw Error("binary property work budget exceeded");}
            for(var bi=0;bi<bytes.length;bi++) hex+=digits.charAt(bytes[bi]>>4)+digits.charAt(bytes[bi]&15);
            return {$type:"ArrayBuffer",hex:hex};
        }
        if(Object.prototype.toString.call(value)==="[object Array]") {
            var result=[];
            if(value.length>4096) {truncated=true;throw Error("property array limit exceeded");}
            for(var i=0;i<value.length;i++) {
                var item=value[i];
                valuesRead++;
                if(typeof item==="string") textRead+=item.length;
                if(valuesRead>cap*64 || textRead>1000000) {truncated=true;throw Error("property value budget exceeded");}
                if(item===null || typeof item==="string" || typeof item==="boolean"
                        || (typeof item==="number" && isFinite(item))) result.push(item);
                else throw Error("unsupported property array item");
            }
            return result;
        }
        throw Error("unsupported or non-finite declared property");
    }
    try {
        if(typeof soundId!=="string" || !/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/.test(soundId)
                || typeof cap!=="number" || cap<1 || cap>20000 || Math.floor(cap)!==cap
                || Object.prototype.toString.call(rootIds)!=="[object Array]" || !rootIds.length)
            throw Error("invalid diagnostic read arguments");
        for(var ri=0;ri<rootIds.length;ri++) {
            var root=live(project.lookup(rootIds[ri]));
            if(String(root.id)!==rootIds[ri]) throw Error("root GUID lookup disagrees");
            enqueue(root);
        }
        for(var qi=0;qi<queue.length;qi++) {
            var o=live(queue[qi]), row={id:String(o.id),entity:String(o.entity),path:null,properties:{},relationships:{},isValid:o.isValid};
            var nativePath=typeof o.getPath==="function"?o.getPath():null;
            if(nativePath!==null && nativePath!==undefined && typeof nativePath!=="string") throw Error("unreadable native path");
            row.path=nativePath || null;
            var propertyKeys=keys(o.properties), relationKeys=keys(o.relationships);
            for(var pi=0;pi<propertyKeys.length;pi++) {
                var pk=propertyKeys[pi];
                if(/^ui/.test(pk) || ["cursorPosition","playheadPosition","isSelected"].indexOf(pk)!==-1) continue;
                var rawValue;
                rawValue=undefined;
                try {rawValue=o[pk];row.properties[pk]=property(rawValue);}
                catch(propertyError) {throw Error("reachable property "+row.entity+" "+row.id+"."+pk+
                    " ("+typeof rawValue+", "+Object.prototype.toString.call(rawValue)+"): "+String(propertyError));}
            }
            for(var ki=0;ki<relationKeys.length;ki++) {
                var key=relationKeys[ki], relation=o.relationships[key];
                if(!relation || ["ToOne","ToMany"].indexOf(relation.cardinality)===-1
                        || typeof relation.isOrdered!=="boolean") throw Error("unreadable relationship contract: "+row.id+"."+key);
                var ds=relation.destinations;
                if(!ds || typeof ds==="string" || typeof ds.length!=="number"
                        || ds.length<0 || Math.floor(ds.length)!==ds.length
                        || (relation.cardinality==="ToOne" && ds.length>1)) throw Error("unreadable relationship destinations: "+key);
                var destinations=[];
                for(var di=0;di<ds.length;di++) {
                    edgesRead++;
                    if(edgesRead>cap*64) {truncated=true;throw Error("relationship edge limit exceeded");}
                    destinations.push(enqueue(ds[di]));
                }
                if(!relation.isOrdered) destinations.sort();
                row.relationships[key]={cardinality:relation.cardinality,ordered:relation.isOrdered,destinations:destinations};
            }
            serializedChars+=JSON.stringify(row).length;
            if(serializedChars>2000000) {truncated=true;throw Error("serialized graph budget exceeded");}
            nodes.push(row);
        }
        var candidate=project.lookup(soundId);
        if(!seen[soundId] || !candidate || candidate.isValid!==false || String(candidate.entity)!=="EventSound")
            throw Error("exact invalid EventSound candidate is absent or changed");
        if(project.filePath!==identity.project_path || String(project.workspace.id)!==identity.workspace_id)
            throw Error("project changed during diagnostic read");
    } catch(error) {problems.push(String(error));}
    return {schema:"event_sound_recovery_diagnostic_v1",candidate_id:soundId,project_path:identity.project_path,workspace_id:identity.workspace_id,
        roots:rootIds,nodes:nodes,truncated:truncated,problems:problems};
}
