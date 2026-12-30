/* Fixed read-only reachable graph inventory for path-change preservation.
 * Follow every declared relationship, including references/backlinks. This is
 * not a guessed ownership model and does not prove external code dependencies.
 *
 * The walk always completes the official relationship closure when node/edge/
 * field/property caps allow it. Edges are never dropped to fit a return.
 * Studio evaluate payloads are consistent snapshot pages of that finished
 * walk, each within the serialized row budget. truncated is true only when
 * the walk itself could not finish or a single row exceeds the page budget;
 * a paged complete inventory is truncated=false. This reader is not
 * readEventGraph and does not change the Event close-graph budget.
 */
function readPathPreservationGraph(rootIds, cap, page) {
    var project=studio.project, nodes=[], queue=[], seen={}, problems=[], truncated=false;
    var edgesRead=0, fieldsRead=0, valuesRead=0, textRead=0;
    var identity={project_path:project.filePath,workspace_id:String(project.workspace.id)};
    var SERIALIZED_PAGE_BUDGET=2000000;
    var pageIndex=0;
    if(page!==undefined && page!==null) {
        if(typeof page!=="number" || !isFinite(page) || Math.floor(page)!==page || page<0)
            problems.push("Error: preservation page is invalid");
        else pageIndex=page;
    }
    function live(o) {
        if(!o || o.isValid!==true || !o.id || !o.entity) throw Error("invalid reachable object");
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
    var optionalUnset={
        "MasterEventFolder": ["name"],
        "Workspace": ["builtBanksEncryptionKey", "builtBanksOutputDirectory"],
        "WorkspaceChangelist": ["filesOnHold", "filesExplicitlyLocked"],
        "ProjectSettings": ["openWindows", "windowLayout"],
        "SnapshotList": ["name"],
        "SingleSound": ["name"],
        "MasterAssetFolder": ["dawProjectSourceDirectory", "assetPath", "assetDirectory"],
        "MasterTagFolder": ["name"],
        "EventSound": ["name"],
        "CommandSound": ["name"],
        "GameParameter": ["enumerationLabels", "initialValue"]
    };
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
    function envelope(pageNodes, pageCount, totalNodes, startIndex) {
        return {schema:1,project_path:identity.project_path,workspace_id:identity.workspace_id,
            roots:rootIds,nodes:pageNodes,page:pageIndex,page_count:pageCount,
            total_nodes:totalNodes,start_index:startIndex,truncated:truncated,problems:problems};
    }
    try {
        if(problems.length) throw Error(problems[0].replace(/^Error: /,""));
        for(var ri=0;ri<rootIds.length;ri++) {
            var root=live(project.lookup(rootIds[ri]));
            if(String(root.id)!==rootIds[ri]) throw Error("root GUID lookup disagrees");
            enqueue(root);
        }
        for(var qi=0;qi<queue.length;qi++) {
            var o=live(queue[qi]), row={id:String(o.id),entity:String(o.entity),path:null,properties:{},relationships:{}};
            var nativePath=typeof o.getPath==="function"?o.getPath():null;
            if(nativePath!==null && nativePath!==undefined && typeof nativePath!=="string") throw Error("unreadable native path");
            row.path=nativePath || null;
            var propertyKeys=keys(o.properties), relationKeys=keys(o.relationships);
            for(var pi=0;pi<propertyKeys.length;pi++) {
                var pk=propertyKeys[pi];
                if(/^ui/.test(pk) || ["cursorPosition","playheadPosition","isSelected"].indexOf(pk)!==-1) continue;
                var rawValue;
                rawValue=undefined;
                try {
                    rawValue=o[pk];
                    // An unset optional property is distinct from null or an empty string.
                    row.properties[pk]=((pk==="note" || (optionalUnset[row.entity]||[]).indexOf(pk)>=0) && rawValue===undefined) ?
                        {$type:"Undefined"} : property(rawValue);
                }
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
            nodes.push(row);
        }
    } catch(error) {problems.push(String(error));}
    if(truncated || problems.length) return envelope(nodes,1,nodes.length,0);
    var pages=[], current=[], chars=0;
    for(var ni=0;ni<nodes.length;ni++) {
        var size=JSON.stringify(nodes[ni]).length;
        if(size>SERIALIZED_PAGE_BUDGET) {
            truncated=true;
            problems.push("Error: serialized graph budget exceeded");
            return envelope(nodes,1,nodes.length,0);
        }
        if(current.length && chars+size>SERIALIZED_PAGE_BUDGET) {
            pages.push(current); current=[]; chars=0;
        }
        current.push(nodes[ni]); chars+=size;
    }
    if(current.length) pages.push(current);
    if(!pages.length) pages.push([]);
    if(pageIndex>=pages.length) {
        truncated=true;
        problems.push("Error: preservation page is out of range");
        return envelope([],pages.length,nodes.length,0);
    }
    var startIndex=0;
    for(var pj=0;pj<pageIndex;pj++) startIndex+=pages[pj].length;
    return envelope(pages[pageIndex],pages.length,nodes.length,startIndex);
}
