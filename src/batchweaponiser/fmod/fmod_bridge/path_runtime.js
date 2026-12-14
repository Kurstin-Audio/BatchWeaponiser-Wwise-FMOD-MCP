/* Fixed runtime for exact Event/EventFolder path steps. Embedded in the bridge.
 * Python remains responsible for tokens, locks, source/Metadata snapshots and
 * durable reports. No caller-provided script or callback is accepted here.
 */
function createPathRuntime(scope, approvedSteps) {
    var entries=[], used={};
    function clone(value) { return JSON.parse(JSON.stringify(value)); }
    function stable(value) {
        if (value===null || typeof value!=="object") return JSON.stringify(value);
        if (Object.prototype.toString.call(value)==="[object Array]") return "["+value.map(stable).join(",")+"]";
        return "{"+Object.keys(value).sort().map(function(k){return JSON.stringify(k)+":"+stable(value[k]);}).join(",")+"}";
    }
    function equal(a,b) { return stable(a)===stable(b); }
    function demand(ok,message) { if(!ok) throw Error(message); }
    function sorted(rows) { return clone(rows).sort(function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;}); }
    function namespace(value) {
        demand(value && value.schema===2 && value.truncated===false && value.problems.length===0,"incomplete path namespace");
        return {schema:2,project_path:value.project_path,workspace_id:value.workspace_id,root_id:value.root_id,
            nodes:sorted(value.nodes),model_events:sorted(value.model_events),known_consumers:sorted(value.known_consumers),
            consumer_coverage:value.consumer_coverage};
    }
    function graph(value) {
        demand(value && value.schema===1 && value.truncated===false && value.problems.length===0,"incomplete reachable graph");
        return {schema:1,project_path:value.project_path,workspace_id:value.workspace_id,
            roots:clone(value.roots).sort(),nodes:sorted(value.nodes)};
    }
    function byId(rows,id) {
        var matches=rows.filter(function(row){return row.id===id;});
        demand(matches.length===1,"missing or ambiguous GUID: "+id); return matches[0];
    }
    function live(id) {
        var object=studio.project.lookup(id);
        demand(object && object.isValid===true && String(object.id)===id,"GUID no longer resolves: "+id); return object;
    }
    function read(roots) {
        var evidence={};
        try {
            evidence.namespace=readEventNamespace(5000);
            var ns=namespace(evidence.namespace);
            evidence.graph=readPathPreservationGraph(roots,20000);
            var gr=graph(evidence.graph);
            evidence.namespace_after=readEventNamespace(5000);
            demand(equal(ns,namespace(evidence.namespace_after)),"namespace changed during graph read");
            demand(ns.project_path===gr.project_path && ns.workspace_id===gr.workspace_id,"project changed during graph read");
            return {namespace:ns,graph:gr};
        } catch(error) {error.pathEvidence=evidence;throw error;}
    }
    demand(scope && equal(Object.keys(scope).sort(),["deletions","existing_objects","memberships","namespace_sha256","path_transitions"]),"invalid independent path scope");
    demand(equal(scope.deletions,[]) && typeof scope.namespace_sha256==="string", "path scope cannot authorize deletion");
    scope=clone(scope);
    if(approvedSteps!==undefined) {
        demand(Object.prototype.toString.call(approvedSteps)==="[object Array]" && approvedSteps.length>0 && approvedSteps.length<=200,"invalid path sequence");
        approvedSteps=clone(approvedSteps);
        var stepIds={};
        approvedSteps.forEach(function(step){
            demand(step && typeof step.operation_id==="string" && /^[A-Za-z0-9_.-]{1,128}$/.test(step.operation_id)
                && !stepIds[step.operation_id] && step.forward,"invalid or duplicate path operation ID");
            stepIds[step.operation_id]=true;
        });
    }
    function compile(record) {
        var rebasedScope=clone(scope);
        if(entries.length) rebasedScope.namespace_sha256=record.before_namespace.namespace_sha256;
        demand(record && record.schema===1 && equal(record.authorization_scope,rebasedScope),"path scope differs from session authorization");
        demand(record.before_namespace.namespace_sha256===rebasedScope.namespace_sha256,"path scope namespace differs from journal");
        demand(record.before_namespace.namespace_complete===true && record.before_graph.reachable_complete===true,"incomplete journal");
        var before={namespace:namespace(record.before_namespace),graph:graph(record.before_graph)};
        var ns=before.namespace, after=clone(ns), command=record.forward;
        [["existing_objects",5000],["path_transitions",10000],["memberships",400]].forEach(function(pair){
            demand(Object.prototype.toString.call(scope[pair[0]])==="[object Array]" && scope[pair[0]].length<=pair[1],"unbounded path scope");
        });
        scope.existing_objects.forEach(function(row){
            demand(equal(Object.keys(row).sort(),["allowed_fields","ref"]),"invalid path field grant");
            demand(byId(ns.nodes,row.ref).entity!=="MasterEventFolder","root field grant forbidden");
            demand(Object.prototype.toString.call(row.allowed_fields)==="[object Array]" && row.allowed_fields.length>0
                && row.allowed_fields.every(function(field){return field==="name" || field==="folder";}),"unsupported path field grant");
        });
        scope.path_transitions.forEach(function(row){
            demand(equal(Object.keys(row).sort(),["after","before","ref"]),"invalid path transition grant");
            byId(ns.nodes,row.ref);
            [row.before,row.after].forEach(function(path){
                demand(typeof path==="string" && path.indexOf("event:/")===0 && path!=="event:/"
                    && path.substring(7).split("/").every(function(part){return part.length>0 && part.length<=128 && /\S/.test(part)
                        && part!=="." && part!==".." && !/[\\\u0000-\u001f\u007f]/.test(part);}),"unsafe path transition grant");
            });
        });
        scope.memberships.forEach(function(row){
            demand(equal(Object.keys(row).sort(),["action","child","parent"]),"invalid membership grant");
            var parent=byId(ns.nodes,row.parent), child=byId(ns.nodes,row.child);
            demand(["MasterEventFolder","EventFolder"].indexOf(parent.entity)>=0 && ["Event","EventFolder"].indexOf(child.entity)>=0
                && child.containment==="folder" && parent.id!==child.id && ["add","remove"].indexOf(row.action)>=0,"invalid membership target");
        });
        demand(command && (command.action==="set_name" || command.action==="move_object"),"unsupported path action");
        var target=byId(ns.nodes,command.ref), moved=command.action==="move_object";
        demand(target.entity==="Event" || target.entity==="EventFolder","only Event/EventFolder path edits are supported");
        demand(!moved || target.containment==="folder","nested Event movement is not folder movement");
        var parent=byId(ns.nodes,moved?command.new_parent:target.parent_id), name=moved?target.name:command.new_name;
        demand(typeof name==="string" && name.length<=128 && /\S/.test(name)
            && !/[\/\\\u0000-\u001f\u007f]/.test(name) && name!=="." && name!=="..","unsafe path name");
        demand(moved ? ["EventFolder","MasterEventFolder"].indexOf(parent.entity)>=0 : parent.id===target.parent_id,"invalid destination folder");
        var path=parent.path+(parent.path==="event:/"?"":"/")+name, transitions=[];
        var descendants=ns.nodes.filter(function(row){return row.id===target.id || row.path.indexOf(target.path+"/")===0;});
        demand(!descendants.some(function(row){return row.id===parent.id;}),"path cycle");
        var field=moved?"folder":"name", noop=path===target.path;
        if(!noop) demand(scope.existing_objects.some(function(row){return row.ref===target.id && row.allowed_fields.indexOf(field)>=0;}),"path field not authorized");
        descendants.forEach(function(row){
            var next=path+row.path.substring(target.path.length);
            demand(!ns.nodes.some(function(other){return !descendants.some(function(d){return d.id===other.id;}) && other.path.toLowerCase()===next.toLowerCase();}),"path collision");
            if(row.path!==next) {
                demand(scope.path_transitions.some(function(grant){return grant.ref===row.id && grant.before===row.path && grant.after===next;}),"descendant path transition not authorized");
                transitions.push({id:row.id,before:row.path,after:next});
            }
            byId(after.nodes,row.id).path=next;
            after.model_events.forEach(function(event){if(event.id===row.id) event.path=next;});
        });
        if(moved && !noop) [[target.parent_id,"remove"],[parent.id,"add"]].forEach(function(pair){
            demand(scope.memberships.some(function(grant){return grant.parent===pair[0] && grant.child===target.id && grant.action===pair[1];}),"parent membership not authorized");
        });
        var nextTarget=byId(after.nodes,target.id); nextTarget.name=name; nextTarget.parent_id=parent.id;
        after.model_events.forEach(function(event){if(event.id===target.id) event.name=name;});
        demand(equal(after,namespace(record.expected_after_namespace)),"predicted path namespace differs from exact operation");
        var inverse={action:command.action,ref:target.id}; inverse[moved?"new_parent":"new_name"]=moved?target.parent_id:target.name;
        demand(equal(inverse,record.inverse) && record.idempotent===noop,"journal inverse or no-op differs");
        var roots=ns.nodes.concat(ns.known_consumers).map(function(row){return row.id;}).filter(function(id,index,all){return all.indexOf(id)===index;}).sort();
        demand(equal(roots,before.graph.roots),"journal graph roots do not cover namespace and consumers");
        demand(ns.project_path===before.graph.project_path && ns.workspace_id===before.graph.workspace_id,"journal graph identity mismatch");
        var targetObject=live(target.id), sourceObject=live(target.parent_id), destinationObject=live(parent.id);
        demand(String(targetObject.entity)===target.entity,"live target type changed");
        if(moved && !noop) {
            [sourceObject,destinationObject].forEach(function(folder){
                var rel=folder.relationships.items;
                demand(rel && rel.cardinality==="ToMany" && typeof rel.isOrdered==="boolean","unreadable folder membership");
                if(rel.isOrdered) demand(typeof rel.remove==="function" && typeof rel.insert==="function","ordered membership recovery unavailable");
            });
        }
        return {before:before,afterNamespace:after,target:target,name:name,parent:parent,moved:moved,noop:noop,transitions:transitions};
    }
    function expectedGraph(step,observed) {
        var expected=clone(step.before.graph), rows=expected.nodes;
        step.transitions.forEach(function(change){var row=byId(rows,change.id); if(row.path===change.before) row.path=change.after;});
        if(!step.noop) {
            var target=byId(rows,step.target.id);
            if(!step.moved) {demand(target.properties.name===step.target.name,"before name mismatch");target.properties.name=step.name;}
            else {
                demand(target.relationships.folder.cardinality==="ToOne" && equal(target.relationships.folder.destinations,[step.target.parent_id]),"before folder mismatch");
                target.relationships.folder.destinations=[step.parent.id];
                [step.target.parent_id,step.parent.id].forEach(function(parent,index){
                    var rel=byId(rows,parent).relationships.items, ids=rel.destinations;
                    demand(rel.cardinality==="ToMany","invalid parent relationship");
                    if(index===0) {demand(ids.indexOf(step.target.id)>=0,"source membership missing");ids.splice(ids.indexOf(step.target.id),1);}
                    else {
                        var actual=byId(observed.nodes,parent).relationships.items.destinations, position=actual.indexOf(step.target.id);
                        demand(position>=0 && actual.lastIndexOf(step.target.id)===position && ids.indexOf(step.target.id)<0,"destination membership mismatch");
                        ids.splice(position,0,step.target.id);
                    }
                });
            }
        }
        return expected;
    }
    function matchesAfter(step,state) {
        return equal(state.namespace,step.afterNamespace) && equal(state.graph,expectedGraph(step,state.graph));
    }
    function apply(id,record) {
        demand(entries.every(function(entry){return entry.ok;}),"cannot continue after a failed path step");
        if(approvedSteps) {
            var approved=approvedSteps[entries.length];
            demand(approved && approved.operation_id===id && equal(approved.forward,record.forward)
                && approved.expected_namespace_sha256===record.before_namespace.namespace_sha256
                && approved.expected_after_namespace_sha256===record.expected_after_namespace.namespace_sha256,"path operation differs from reviewed sequence");
        } else demand(entries.length===0,"a batch requires a reviewed path sequence");
        demand(typeof id==="string" && /^[A-Za-z0-9_.-]{1,128}$/.test(id) && !used[id],"path operation already attempted or invalid");
        used[id]=true;
        var step=compile(clone(record)), entry={operation_id:id,step:step,attempted:false,ok:false,error:null,current:null};
        if(entries.length) demand(equal(step.before,entries[entries.length-1].current),"rebased graph differs from previous verified result");
        entries.push(entry);
        try {
            var current=read(step.before.graph.roots); entry.current=current;
            demand(equal(current,step.before),"path namespace or reachable graph changed before write");
            if(step.noop) {entry.ok=true;return clone(entry);}
            // There is no network yield between the full read and this setter.
            // Record intent BEFORE dispatch, including exceptions from setters.
            entry.attempted=true;
            var target=live(step.target.id);
            if(step.moved) target.folder=live(step.parent.id); else target.name=step.name;
            entry.current=read(step.before.graph.roots);
            demand(matchesAfter(step,entry.current),"path write changed unreviewed reachable content");
            entry.ok=true;
        } catch(error) {
            entry.error=String(error);
            try {entry.current=read(step.before.graph.roots);} catch(readError) {entry.current=null;entry.read_error=String(readError);entry.read_evidence=readError.pathEvidence||{};}
        }
        return clone(entry);
    }
    function recover() {
        var reports=[];
        for(var i=entries.length-1;i>=0;i--) {
            var entry=entries[i], step=entry.step, report={operation_id:entry.operation_id,result:"error",writes_may_have_applied:entry.attempted,
                before:clone(step.before),current:null,rollback_confirmed:false};
            try {
                var current=read(step.before.graph.roots); report.current=current;
                if(equal(current,step.before)) {report.result="restored";reports.push(report);continue;}
                demand(entry.attempted && matchesAfter(step,current),"concurrent or unreviewed change; refusing inverse");
                var target=live(step.target.id);
                if(!step.moved) target.name=step.target.name;
                else {
                    var source=live(step.target.parent_id), original=byId(step.before.graph.nodes,step.target.parent_id).relationships.items;
                    target.folder=source;
                    var rel=source.relationships.items;
                    if(original.ordered) {
                        var midway=read(step.before.graph.roots), comparable=clone(midway);
                        var ids=byId(midway.graph.nodes,step.target.parent_id).relationships.items.destinations;
                        byId(comparable.graph.nodes,step.target.parent_id).relationships.items.destinations=clone(original.destinations);
                        demand(equal(comparable,step.before),"inverse changed unrelated content; refusing reorder");
                        var position=original.destinations.indexOf(step.target.id);
                        demand(equal(ids.filter(function(id){return id!==step.target.id;}),original.destinations.filter(function(id){return id!==step.target.id;})),"siblings changed during inverse; refusing reorder");
                        if(ids.indexOf(step.target.id)!==position) {rel.remove(target);rel.insert(position,target);}
                    }
                }
                report.current=read(step.before.graph.roots);
                report.result=equal(report.current,step.before)?"restored":"mismatch";
            } catch(error) {
                report.error=String(error);
                try {report.current=read(step.before.graph.roots);} catch(readError) {report.current=null;report.read_error=String(readError);report.read_evidence=readError.pathEvidence||{};}
            }
            reports.push(report);
            // An unresolved later step invalidates evidence for every earlier one.
            if(report.result!=="restored") break;
        }
        return reports;
    }
    return {apply:apply,recover:recover,canEnd:function(){return (!approvedSteps || entries.length===approvedSteps.length)
        && entries.every(function(entry){return entry.ok;});}};
}
