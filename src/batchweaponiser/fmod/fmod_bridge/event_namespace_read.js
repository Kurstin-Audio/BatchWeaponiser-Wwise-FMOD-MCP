/* Fixed read-only Event browser inventory. No installation or bridge required.
 * A complete namespace is NOT proof of complete audio/external dependencies.
 */
function readEventNamespace(cap) {
    var nodes=[], consumers=[], modelEvents=[], problems=[], truncated=false, seen={}, queue=[], linkCount=0;
    var project=studio.project, root=project.workspace.masterEventFolder;
    function fail(message) { problems.push(String(message)); }
    function children(object) {
        var value=object.items;
        if (!value || typeof value.length!=="number" || typeof value==="string") throw Error("items is not readable");
        return value;
    }
    function live(object, context) {
        // Studio may return an unloaded Event wrapper from folder.items.
        // Resolve only its exact GUID; never omit it or accept a tombstone.
        if(object && object.isValid===false && object.id && object.entity) {
            var originalId=String(object.id), originalEntity=String(object.entity);
            if(!/^\{[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\}$/i.test(originalId))
                throw Error("invalid namespace object GUID at " + context);
            var resolved=project.lookup(originalId);
            if(!resolved || resolved.isValid!==true || String(resolved.id).toLowerCase()!==originalId.toLowerCase()
                    || String(resolved.entity)!==originalEntity)
                throw Error("unresolved namespace object at " + context + "; id=" + originalId);
            object=resolved;
        }
        if(!object || object.isValid!==true || !object.id)
            throw Error("invalid namespace object at " + (context || "unspecified relation")
                + "; type=" + typeof object + "; id=" + String(object && object.id)
                + "; entity=" + String(object && object.entity) + "; isValid=" + String(object && object.isValid));
        return object;
    }
    try {
        live(root);
        if(String(root.entity)!=="MasterEventFolder") throw Error("wrong Event browser root");
        queue.push({object:root,parent:null,path:"event:/",depth:0});
        for(var qi=0;qi<queue.length;qi++) {
            if(nodes.length>=cap) {truncated=true;break;}
            var entry=queue[qi], o=live(entry.object), id=String(o.id), entity=String(o.entity);
            if(seen[id]) throw Error("cycle or multiply-owned namespace GUID: "+id);
            seen[id]=true;
            if(entry.depth>128) {truncated=true;break;}
            if(["MasterEventFolder","EventFolder","Event"].indexOf(entity)===-1)
                throw Error("unsupported Event namespace entity: "+entity);
            var parent=o.folder, name=entry.parent===null?null:o.name;
            if(entry.parent!==null && (!parent || String(parent.id)!==entry.parent)) throw Error("folder/items disagreement: "+id);
            if(entry.parent!==null && (typeof name!=="string" || !name || /[\/\\\u0000-\u001f\u007f]/.test(name)))
                throw Error("ambiguous path component: "+id);
            if(entity==="Event") {
                if(typeof o.getPath!=="function" || String(o.getPath())!==entry.path) throw Error("live Event path disagrees with hierarchy: "+id);
            }
            nodes.push({id:id,entity:entity,name:name,parent_id:entry.parent,path:entry.path,
                containment:entry.parent===null?"root":"folder"});
            if(entity!=="Event") {
                var items=children(o), siblingNames={};
                for(var ci=0;ci<items.length;ci++) {
                var child=live(items[ci], id + ".items[" + ci + "]"), childName=child.name;
                    if(typeof childName!=="string") throw Error("child name unreadable");
                    var key="$"+childName.toLowerCase();
                    if(siblingNames[key]) throw Error("ambiguous sibling names: "+childName);
                    siblingNames[key]=true;
                    if(queue.length>=cap) {truncated=true;break;}
                    queue.push({object:child,parent:id,path:entry.path+(entry.path==="event:/"?"":"/")+childName,depth:entry.depth+1});
                }
            }
        }
        // The browser tree alone omits nested Events. Reconcile against the
        // model census and retain their actual getPath, not a guessed folder.
        var eventModel=project.model.Event;
        if(!eventModel || typeof eventModel.findInstances!=="function") throw Error("Event model census unavailable");
        var allEvents=eventModel.findInstances({includeDerivedTypes:false}), extras=[];
        if(!allEvents || typeof allEvents.length!=="number") throw Error("Event model census unreadable");
        var censusIds={};
        for(var ai=0;ai<allEvents.length;ai++) {
            if(ai>=cap) {truncated=true;break;}
            var ev=allEvents[ai]; if(ev.isValid===false) continue;
            live(ev);
            var eid=String(ev.id), ep=typeof ev.getPath==="function"?ev.getPath():null;
            if(String(ev.entity)!=="Event" || censusIds[eid]) throw Error("ambiguous Event model census: "+eid);
            censusIds[eid]=true;
            var census={id:eid,name:ev.name,path:ep===null||ep===undefined?null:String(ep),in_browser:!!seen[eid]};
            modelEvents.push(census);
            if(!seen[eid]) extras.push(census);
        }
        for(var ni=0;ni<nodes.length;ni++) {
            if(nodes[ni].entity==="Event" && !censusIds[nodes[ni].id]) throw Error("browser Event absent from model census: "+nodes[ni].id);
        }
        extras.sort(function(a,b){return String(a.path||"").length-String(b.path||"").length;});
        for(var xi=0;xi<extras.length;xi++) {
            if(nodes.length>=cap) {truncated=true;break;}
            var extra=extras[xi];
            if(typeof extra.path!=="string" || extra.path.indexOf("event:/")!==0)
                throw Error("non-browser Event has no verifiable path: "+extra.id);
            var split=extra.path.lastIndexOf("/"), parentPath=extra.path.substring(0,split), nestedParent=null;
            if(extra.path.substring(split+1)!==extra.name) throw Error("nested Event name/path disagree: "+extra.id);
            for(var pi=0;pi<nodes.length;pi++) if(nodes[pi].path===parentPath) {
                if(nestedParent) throw Error("ambiguous nested Event parent path");
                nestedParent=nodes[pi];
            }
            if(!nestedParent || nestedParent.entity!=="Event") throw Error("non-browser Event is not beneath a known Event path: "+extra.id);
            nodes.push({id:extra.id,entity:"Event",name:extra.name,parent_id:nestedParent.id,
                path:extra.path,containment:"nested_path"});
            seen[extra.id]=true;
        }
        // Discover known internal consumers by their relationship maps, not a
        // guessed EventSound.event member. Other kinds remain an explicit gap.
        var kinds=["EventSound","CommandSound"];
        for(var ki=0;ki<kinds.length;ki++) {
            var model=project.model[kinds[ki]];
            if(!model || typeof model.findInstances!=="function") throw Error("consumer model unavailable: "+kinds[ki]);
            var instances=model.findInstances({includeDerivedTypes:true});
            if(!instances || typeof instances.length!=="number") throw Error("consumer enumeration unreadable");
            for(var ii=0;ii<instances.length;ii++) {
                if(consumers.length>=cap || ii>=cap) {truncated=true;break;}
                var c=instances[ii]; if(c.isValid===false) continue;
                live(c);
                var map=c.relationships, links=[];
                if(!map) throw Error("consumer relationships unavailable: "+c.id);
                for(var rk in map) {
                    if(["parent","toString","dump"].indexOf(rk)!==-1) continue;
                    if(linkCount>=cap*32) {truncated=true;break;}
                    linkCount++;
                    var rel=map[rk], ds=rel.destinations;
                    if(!ds || typeof ds.length!=="number") throw Error("consumer relationship unreadable: "+c.id+"."+rk);
                    if(ds.length>cap) {truncated=true;break;}
                    for(var di=0;di<ds.length;di++) {
                        if(linkCount>=cap*32) {truncated=true;break;}
                        linkCount++;
                        var d=live(ds[di]);
                        if(String(d.entity)==="Event") links.push({relationship:rk,target_id:String(d.id)});
                    }
                }
                links.sort(function(a,b){var x=a.relationship+":"+a.target_id,y=b.relationship+":"+b.target_id;return x<y?-1:(x>y?1:0);});
                consumers.push({id:String(c.id),entity:String(c.entity),event_references:links});
                if(truncated) break;
            }
        }
    } catch(error) {fail(error);}
    return {schema:2,project_path:String(project.filePath||""),workspace_id:String(project.workspace.id||""),
        root_id:root?String(root.id):null,nodes:nodes,model_events:modelEvents,known_consumers:consumers,
        truncated:truncated,problems:problems,
        consumer_coverage:["EventSound","CommandSound"],external_consumers_complete:false};
}
