/* -------------------------------------------------------------------------
   FMOD MCP bridge, v1.11.0

   Installed into a project's Scripts folder by the MCP's install_bridge tool.
   It exposes a closed set of named functions; the MCP calls them by name with a
   single JSON argument and never sends JavaScript of its own composition.

   Design constraints, each with a measured reason:

   - ONE global, and it is not on studio.project. The four export scripts in the
     reference project each publish onto studio.project, which is why
     autoExportOnBuild.js has to probe both studio.project.exportX and a bare
     global. That namespace is already contested; this one is not.

   - No eval, no new Function, no dispatch through a caller-supplied name. The
     MCP picks the function name from a fixed list on its side.

   - No blocking UI. alert, system.message, system.question, system.getText and
     system.getNumber all open a modal, and a modal holds the scripting socket
     until a human clicks it. Diagnostics travel inside the reply instead.

   - Nothing writes to the error channel. The MCP treats an error record as a
     failed evaluation, so a stray console.error here would look like a crash.

   - Every reply is wrapped in a caller-supplied nonce, so a late reply from a
     previous call that timed out cannot be mistaken for this one's.

   - Never studio.window.triggerAction. Save and Build are both triggerable that
     way, which would be a second, unguarded route to operations that are supposed
     to need their own confirmation token.

   Deliberately absent: this file does not hash itself. The MCP only ever talks
   to 127.0.0.1, so it can read this file off disk and hash it with a real
   crypto library rather than carrying a SHA-256 implementation in JavaScript.

   How this file gets loaded, all three measured:

   - On project open, Studio evaluates every .js in the project Scripts folder.
     That is what makes the install persist across restarts.
   - Immediately after an install, the MCP evaluates this source over the
     scripting socket. studio.system.require also works but caches, so a second
     require of a changed file is a no-op -- it can load a bridge once and can
     never upgrade one. And triggerAction(ScriptReload) is refused outright,
     despite ScriptReload appearing in studio.window.actions: that enum is a
     superset of what triggerAction accepts.
   - When loaded by direct evaluation rather than from the file, __filename is not
     defined, so SOURCE_FILE comes back null. Integrity checking must not depend on
     it; the MCP hashes the file it wrote, at the path it wrote it to.

   Replacing a loaded bridge is the installer's job, not this file's. The guard
   below refuses to overwrite an existing copy, which is what should happen when
   Studio loads a stray duplicate at project-open time. An upgrade is explicit:
   the installer clears the global, then evaluates the new source.

   ------------------------------------------------------------------------- */

(function (globalContext) {

    var KEY = "__fmodMcpBridge_v1";

    function systemCallsAvailable() {
        // 2.03.14 restricts system calls on Script Server. Unknown versions are
        // also withheld: diagnostics/handshake must not invoke restricted APIs.
        var v = studio.version;
        return !!v && v.productVersion === 2 && v.majorVersion === 3 &&
            typeof v.minorVersion === "number" && v.minorVersion >= 0 && v.minorVersion < 14;
    }

    if (globalContext[KEY]) {
        if (systemCallsAvailable()) studio.system.warn(
            "[mcp_bridge] v" + globalContext[KEY].VERSION +
            " is already loaded; skipping this copy."
        );
        return;
    }

    var B = {
        VERSION: "1.11.0",
        API_SCHEMA: 4,
        SOURCE_FILE: (typeof __filename === "string") ? __filename : null,
        _session: null
    };

    /* ---------------------------------------------------------------- envelope */

    var BEGIN = "<<<FMCP1:BEGIN:";
    var END = "<<<FMCP1:END:";
    var CLOSE = ">>>";

    function wrap(nonce, payload) {
        var text;
        try {
            text = JSON.stringify(payload);
        } catch (serialiseError) {
            text = JSON.stringify({
                ok: false,
                error: { code: "E_UNSERIALISABLE", message: String(serialiseError) }
            });
        }
        return BEGIN + nonce + CLOSE + text + END + nonce + CLOSE;
    }

    function ok(nonce, fn, data, started) {
        return wrap(nonce, {
            ok: true,
            fn: fn,
            nonce: nonce,
            bridge: B.VERSION,
            apiSchema: B.API_SCHEMA,
            data: data,
            elapsedMs: (Date.now() - started)
        });
    }

    function fail(nonce, fn, code, message, detail) {
        var trace = null;
        try {
            if (systemCallsAvailable()) trace = studio.system.backtrace();
        } catch (traceError) {
            trace = null;
        }
        return wrap(nonce, {
            ok: false,
            fn: fn,
            nonce: nonce,
            bridge: B.VERSION,
            apiSchema: B.API_SCHEMA,
            error: {
                code: code,
                message: String(message),
                detail: (detail === undefined) ? null : detail,
                backtrace: trace
            }
        });
    }

    function BridgeError(code, message, detail) {
        this.code = code;
        this.message = message;
        this.detail = (detail === undefined) ? null : detail;
    }
    BridgeError.prototype.toString = function() {
        var code=this.code ? String(this.code) : "ERROR";
        var message=this.message ? String(this.message) : "";
        return message ? (code + ": " + message) : code;
    };

    function redactSensitiveValue(value, key, depth) {
        if(depth==null)depth=0;
        if(depth>6)return "<truncated>";
        var name=String(key==null?"":key);
        if(/^(token|password|secret|authorization)$/i.test(name) || /_token$/i.test(name))
            return value==null||value==="" ? value : "<redacted>";
        if(typeof value==="string")
            return value.replace(/tok_[0-9a-f]{8,}/ig,"<redacted>");
        if(!value || typeof value!=="object")return value;
        if(Array.isArray(value)) {
            var rows=[];
            for(var i=0;i<value.length && i<64;i++)rows.push(redactSensitiveValue(value[i], key, depth+1));
            return rows;
        }
        var out={};
        for(var field in value) {
            if(!Object.prototype.hasOwnProperty.call(value,field))continue;
            out[field]=redactSensitiveValue(value[field], field, depth+1);
        }
        return out;
    }
    function describeThrownError(error) {
        var code=null, message=null, detail=null;
        if(error && typeof error==="object") {
            if(typeof error.code==="string" && error.code)code=error.code;
            if(typeof error.message==="string" && error.message)message=error.message;
            if(error.detail!==undefined && error.detail!==null)detail=error.detail;
        }
        if(!message) {
            if(error==null)message="unknown error";
            else if(typeof error==="string")message=error;
            else if(typeof error==="number" || typeof error==="boolean")message=String(error);
            else if(error && typeof error.toString==="function") {
                var printed=error.toString();
                message=(printed && printed!=="[object Object]")?printed:(code?code+" thrown":"thrown error without message");
            } else message=code?code+" thrown":"thrown error without message";
        }
        if(message==="[object Object]")message=code?code+" thrown":"thrown error without message";
        return {code:code, message:String(message), detail:redactSensitiveValue(detail,"detail",0)};
    }
    function thrownContractDetail(error, phase, extra) {
        var caused=describeThrownError(error);
        var detail={phase:phase, cause:caused.message, cause_code:caused.code, cause_detail:caused.detail};
        if(extra) for(var key in extra) if(Object.prototype.hasOwnProperty.call(extra,key))detail[key]=extra[key];
        return detail;
    }


    /* Wraps one whitelist function: validates the nonce, converts a BridgeError
       into an error envelope, and never lets an exception escape as an error
       record on the wire. */
    function guarded(name, body) {
        return function (args) {
            var input = args || {};
            var nonce = input.nonce;
            if (typeof nonce !== "string" || !/^[0-9a-f]{8,64}$/.test(nonce)) {
                return wrap("00000000", {
                    ok: false,
                    fn: name,
                    bridge: B.VERSION,
                    error: {
                        code: "E_BAD_ARGS",
                        message: "Every call needs a lowercase hex nonce of 8 to 64 characters."
                    }
                });
            }
            var started = Date.now();
            try {
                if(B._session && B._session.newModePrivateBinding &&
                        ["hello","inspectEventGraph","inspectReviewedEventGraph","describeParameter","resolveObject"].indexOf(name)<0)
                    throw new BridgeError("E_SESSION_MISMATCH","Private mode session retains protection; generic dispatch/close/abort forbidden.");
                authorizeScopedCall(name, input);
                var data = body(input);
                if (B._session && B._session.authorizationScope && input.operationId && data && data.id) {
                    B._session.operationRefs["op:" + input.operationId] = String(data.id);
                }
                if (name === "abortPlan" && data) {
                    if (data.rollbackConfirmed === undefined)
                        data.rollbackConfirmed = !abortRollbackUnproven(data);
                    if (abortRollbackUnproven(data)) {
                        data.rollbackConfirmed = false;
                        return wrap(nonce, {
                            ok: false,
                            fn: name,
                            nonce: nonce,
                            bridge: B.VERSION,
                            apiSchema: B.API_SCHEMA,
                            data: data,
                            error: {
                                code: "E_AMBIGUOUS",
                                message: "Abort did not prove complete rollback; created objects that could not be verified were retained.",
                                detail: {
                                    createdDeletionUncertain: !!data.createdDeletionUncertain,
                                    rollbackConfirmed: false
                                }
                            },
                            elapsedMs: (Date.now() - started)
                        });
                    }
                }
                return ok(nonce, name, data, started);
            } catch (thrown) {
                if (thrown instanceof BridgeError) {
                    return fail(nonce, name, thrown.code, thrown.message, thrown.detail);
                }
                return fail(nonce, name, "E_STUDIO_ERROR", thrown, null);
            }
        };
    }

    /* ---------------------------------------------------------------- helpers */

    var GUID_RE = /^\{[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\}$/;
    var PATH_RE = /^(event|snapshot|bank|bus|vca|asset|parameter|effect|tag|profilersession):\//;
    var ENTITY_RE = /^[A-Za-z][A-Za-z0-9]{0,63}$/;

    function requireString(input, field) {
        var value = input[field];
        if (typeof value !== "string" || value === "") {
            throw new BridgeError("E_BAD_ARGS", "Missing or empty field: " + field);
        }
        return value;
    }

    function requireFiniteNumber(input, field) {
        var value = input[field];
        if (typeof value !== "number" || !isFinite(value)) {
            throw new BridgeError("E_BAD_ARGS", field + " must be a finite number.");
        }
        return value;
    }

    function requireRef(input, field) {
        var value = requireString(input, field);
        if (!GUID_RE.test(value) && !PATH_RE.test(value)) {
            throw new BridgeError(
                "E_BAD_ARGS",
                "Field " + field + " must be a {guid} or a typed path such as event:/folder/name.",
                { value: value }
            );
        }
        return value;
    }

    function requireEntity(input, field) {
        var value = requireString(input, field);
        if (!ENTITY_RE.test(value)) {
            throw new BridgeError("E_BAD_ARGS", "Field " + field + " is not an entity name.");
        }
        return value;
    }

    /* Object names, validated here as well as on the MCP side.

       Measured, and the reason this exists: Studio itself accepts anything. It
       created EventFolders named "a/b", "a\b", one containing a newline, one of
       4000 characters and one of nothing but spaces, without complaint. A
       separator is the dangerous one -- every reference, the scope guard's
       ancestor walk and the MCP's Metadata diff address objects by typed path,
       so a name containing "/" makes that addressing ambiguous. Control
       characters would travel into Metadata XML and into every report.

       Kept deliberately identical to the MCP's own name rule. Two layers only
       help if the inner one is not the weaker one. */
    var NAME_FORBIDDEN_RE = /[\/\\\u0000-\u001f\u007f]/;
    var NAME_MAX_LENGTH = 128;

    function requireName(input, field) {
        var value = requireString(input, field);
        if (value.length > NAME_MAX_LENGTH) {
            throw new BridgeError(
                "E_BAD_ARGS",
                "Field " + field + " must be at most " + NAME_MAX_LENGTH + " characters.",
                { length: value.length }
            );
        }
        if (NAME_FORBIDDEN_RE.test(value)) {
            throw new BridgeError(
                "E_BAD_ARGS",
                "Field " + field + " may not contain a path separator or a control character."
            );
        }
        if (!/[^\s]/.test(value)) {
            throw new BridgeError(
                "E_BAD_ARGS",
                "Field " + field + " may not be only whitespace."
            );
        }
        return value;
    }

    var ASSET_COMPONENT_FORBIDDEN_RE = /[<>\x22\/\\|?*\u0000-\u001f\u007f]/;
    var WINDOWS_RESERVED_COMPONENT_RE = /^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?$/i;

    function requireAssetRelativePath(input, field) {
        var value = requireString(input, field);
        if (value.length > 641 || value.indexOf("\\") !== -1 || value.charAt(0) === "/") {
            throw new BridgeError("E_BAD_ARGS", field + " is not a portable relative Assets path.");
        }
        var components = value.split("/");
        for (var i = 0; i < components.length; i++) {
            var component = components[i];
            if (!component || component.length > 128 || component === "." || component === ".." ||
                /[. ]$/.test(component) || ASSET_COMPONENT_FORBIDDEN_RE.test(component) ||
                WINDOWS_RESERVED_COMPONENT_RE.test(component)) {
                throw new BridgeError(
                    "E_BAD_ARGS",
                    field + " contains an unsafe, reserved, empty, or overlong component."
                );
            }
        }
        if (!/\.wav$/i.test(components[components.length - 1])) {
            throw new BridgeError("E_BAD_ARGS", field + " must end in a .wav filename.");
        }
        if (components.slice(0, -1).join("/").length > 512) {
            throw new BridgeError("E_BAD_ARGS", field + " has an overlong Assets subdirectory.");
        }
        return value;
    }

    function pathOf(object) {
        if (object && typeof object.getPath === "function") {
            try {
                var text = object.getPath();
                return (text === undefined || text === null) ? null : String(text);
            } catch (pathError) {
                return null;
            }
        }
        return null;
    }

    function isLive(object) {
        /* Measured: a deleted object stays reachable through lookup by GUID with
           isValid false, while lookup by path stops finding it. So presence has
           to be "resolves AND is valid", or the same question gets opposite
           answers depending on how the caller referred to the object. */
        if (!object) {
            return false;
        }
        try {
            return !!object.isValid;
        } catch (validityError) {
            return false;
        }
    }

    /* Resolves a reference to a live object, or throws. Never returns a
       tombstone, and never returns something falsy for a caller to assign
       onwards: assigning a non-object to a ToOne relationship silently clears
       it, so an unresolved reference must stop here. */
    function resolveLive(ref, field) {
        var object = studio.project.lookup(ref);
        if (!object) {
            throw new BridgeError("E_NOT_FOUND", "Nothing found for " + field + ": " + ref);
        }
        if (!isLive(object)) {
            throw new BridgeError(
                "E_NOT_FOUND",
                "The object for " + field + " has been deleted: " + ref
            );
        }
        return object;
    }

    function describe(object) {
        var name = null;
        try {
            name = (object.name === undefined || object.name === null) ? null : String(object.name);
        } catch (nameError) {
            name = null;
        }
        return {
            id: String(object.id),
            entity: String(object.entity),
            name: name,
            path: pathOf(object),
            isValid: isLive(object)
        };
    }

    // BEGIN EMBEDDED event_namespace_read.js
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
    // END EMBEDDED event_namespace_read.js

    // BEGIN EMBEDDED path_preservation_read.js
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
    // END EMBEDDED path_preservation_read.js

    // BEGIN EMBEDDED path_runtime.js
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
    // END EMBEDDED path_runtime.js

    // BEGIN EMBEDDED instance_limit_read.js
    /* Fixed read-only physical Event-owner census. No setters, loading, window,
     * installation or menu calls. These five classes prove native model ownership,
     * not arbitrary external consumers or Event graph/Metadata conservation.
     */
    function readEventInstanceLimitCensus(ref, cap, nonce) {
        var result={schema:1,complete:false,truncated:false,problems:[],passes:{},identity_observations:[],
            identity_checks:0,phase:"identity",last_identity:null,probe_nonce:nonce},baseline=null;
        var classes=["Event","Snapshot","MasterTrack","EventMixer","EventMixerMaster"];
        var fields={Event:["masterTrack","mixer"],Snapshot:["masterTrack","mixer"],
            MasterTrack:["event","mixerGroup"],EventMixer:["event","masterBus"],EventMixerMaster:["groupTrack","mixer"]};
        var types={masterTrack:["MasterTrack"],event:["Event","Snapshot"],mixerGroup:["EventMixerMaster"],
            masterBus:["EventMixerMaster"],groupTrack:["MasterTrack"],mixer:["EventMixer"]};
        function guid(value) {
            if(typeof value!=="string" || !/^\{[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\}$/i.test(value))
                throw Error("literal physical GUID is unreadable");
            return value.toLowerCase();
        }
        function identity(stage) {
            var p=studio.project,v=studio.version;
            var value={project_path:p.filePath,workspace_id:guid(p.workspace.id),application_path:studio.application.filePath,
                studio_version:v.toString(),version_tuple:[v.productVersion,v.majorVersion,v.minorVersion],build_number:v.buildNumber};
            if(typeof value.project_path!=="string" || !value.project_path || typeof value.application_path!=="string" ||
                    !value.application_path || typeof value.studio_version!=="string" || !value.studio_version ||
                    value.version_tuple.some(function(n){return typeof n!=="number" || !isFinite(n) || n<0 || Math.floor(n)!==n;}) ||
                    typeof value.build_number!=="number" || !isFinite(value.build_number) || value.build_number<0 || Math.floor(value.build_number)!==value.build_number)
                throw Error("literal project/runtime identity is unreadable");
            result.identity_checks++;result.last_identity=value;
            if(stage)result.identity_observations.push({stage:stage,identity:value});
            if(baseline && JSON.stringify(baseline)!==JSON.stringify(value))throw Error("original project/runtime changed during physical census");
            if(!baseline)baseline=value;
            return value;
        }
        function live(object,expected) {
            identity();
            if(!object || object.isValid!==true || typeof object.entity!=="string" || expected.indexOf(object.entity)<0)
                throw Error("physical census object is invalid, unloaded, missing or has a different entity");
            var entity=object.entity,id=guid(object.id);identity();
            if(object.isValid!==true || object.entity!==entity || expected.indexOf(object.entity)<0 || guid(object.id)!==id)
                throw Error("physical literal identity changed during access");
            return id;
        }
        function path(object) {
            identity();
            // Non-addressable track and mixer nodes in 2.03.09 have no getPath.
            // Use the same live GUID fallback as the independent graph reader.
            if(object.getPath===undefined && ["MasterTrack","EventMixer"].indexOf(object.entity)>=0)
                return guid(object.id);
            if(typeof object.getPath!=="function")throw Error("physical census path method is unavailable");
            var value=object.getPath();identity();
            if(value===null || value===undefined)return guid(object.id);
            if(typeof value!=="string" || !value)throw Error("physical census path is unreadable");
            return value;
        }
        function array(value) {
            if(!value || typeof value==="string" || typeof value.length!=="number" || value.length<0 || Math.floor(value.length)!==value.length)
                throw Error("physical census array is unreadable");
            if(value.length>cap){result.truncated=true;throw Error("physical census array exceeds bound");}
            return value;
        }
        function one(object,key) {
            identity();
            var relation=object.relationships && object.relationships[key],direct=object[key];
            if(!relation || relation.cardinality!=="ToOne")throw Error("required physical ToOne metadata missing: "+key);
            var rows=array(relation.destinations);
            if(rows.length!==1)throw Error("physical ToOne ownership is missing or ambiguous: "+key);
            var directId=live(direct,types[key]),relationId=live(rows[0],types[key]);
            if(directId!==relationId || direct.entity!==rows[0].entity)throw Error("physical direct/ToOne identities disagree: "+key);
            identity();return directId;
        }
        function integer(value,label) {
            if(typeof value!=="number" || !isFinite(value) || Math.floor(value)!==value || value<0)
                throw Error("physical raw integer is unreadable: "+label);
            return value;
        }
        function pass(name) {
            var current={nodes:[],counts:{},root:null},seen={};result.passes[name]=current;
            identity(name+"_before");
            var root=studio.project.lookup(ref),rootId=live(root,["Event"]);
            current.root={id:rootId,path:path(root)};
            for(var ci=0;ci<classes.length;ci++) {
                var entity=classes[ci];result.phase=name+"_"+entity;
                identity(result.phase+"_before");
                var model=studio.project.model[entity];
                if(!model || typeof model.findInstances!=="function")throw Error("physical census model unavailable: "+entity);
                var objects=array(model.findInstances({includeDerivedTypes:false}));identity();current.counts[entity]=objects.length;
                if(current.nodes.length+objects.length>cap){result.truncated=true;throw Error("complete physical census exceeds total bound");}
                for(var oi=0;oi<objects.length;oi++) {
                    var object=objects[oi],id=live(object,[entity]);
                    if(seen[id])throw Error("physical census has duplicate or case-aliased GUIDs");seen[id]=true;
                    var row={id:id,entity:entity,path:path(object),properties:{},relationships:{}};
                    current.nodes.push(row);
                    for(var fi=0;fi<fields[entity].length;fi++){var key=fields[entity][fi];row.relationships[key]=one(object,key);}
                    if(entity==="EventMixerMaster") {
                        identity();var properties=object.properties;
                        if(!properties || properties.maxInstances===undefined || properties.instanceStealing===undefined)
                            throw Error("physical maxInstances/instanceStealing are not declared");
                        row.properties.maxInstances=integer(object.maxInstances,"maxInstances");identity();
                        row.properties.instanceStealing=integer(object.instanceStealing,"instanceStealing");identity();
                    }
                }
                identity(result.phase+"_after");
            }
            current.nodes.sort(function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;});
            var finalRoot=studio.project.lookup(ref);
            if(live(finalRoot,["Event"])!==current.root.id || path(finalRoot)!==current.root.path)
                throw Error("requested Event identity changed during physical census");
            identity(name+"_after");return current;
        }
        function targetFence(current) {
            var records={};current.nodes.forEach(function(row){records[row.id]=row;});
            var root=studio.project.lookup(ref),rootId=live(root,["Event"]);
            if(rootId!==current.root.id || path(root)!==current.root.path)throw Error("selected Event changed at handoff");
            var trackId=one(root,"masterTrack"),mixerId=one(root,"mixer");
            var track=studio.project.lookup(trackId),mixer=studio.project.lookup(mixerId);
            live(track,["MasterTrack"]);live(mixer,["EventMixer"]);
            var masterId=one(track,"mixerGroup"),master=studio.project.lookup(masterId);
            live(master,["EventMixerMaster"]);
            [root,track,mixer,master].forEach(function(object){
                var id=guid(object.id),row=records[id];
                if(!row || live(object,[row.entity])!==id || path(object)!==row.path || object.entity!==row.entity)
                    throw Error("selected physical path/identity changed at handoff");
                fields[row.entity].forEach(function(key){
                    if(one(object,key)!==row.relationships[key])throw Error("selected physical owner changed at handoff");
                });
            });
            if(!master.properties || master.properties.maxInstances===undefined || master.properties.instanceStealing===undefined)
                throw Error("selected physical field declaration changed at handoff");
            for(var check=0;check<2;check++){
                identity();
                if(integer(master.maxInstances,"maxInstances")!==records[masterId].properties.maxInstances ||
                        integer(master.instanceStealing,"instanceStealing")!==records[masterId].properties.instanceStealing)
                    throw Error("selected physical field changed after peer census");
                if(live(master,["EventMixerMaster"])!==masterId)throw Error("selected physical identity changed after field access");
                identity();
            }
        }
        try {
            if(typeof nonce!=="string" || !/^[0-9a-f]{32}$/.test(nonce))throw Error("physical census needs a fresh call identifier");
            if(typeof ref!=="string" || !ref || typeof cap!=="number" || Math.floor(cap)!==cap || cap<1 || cap>10000)
                throw Error("physical census needs a literal Event reference and bounded count");
            var first=pass("first"),second=pass("second");result.phase="compare";
            if(JSON.stringify(first)!==JSON.stringify(second))throw Error("physical census changed between complete passes");
            result.phase="handoff_target";targetFence(second);result.handoff_verified=true;
            identity("handoff");result.identity=baseline;result.coverage=classes.slice();result.complete=true;
        } catch(error) {result.problems.push(String(error));}
        return result;
    }
    // END EMBEDDED instance_limit_read.js
    // BEGIN EMBEDDED instance_limit_graph_read.js
    /* Fixed physical Event sidecar. Uses the reviewed all-declared reachable reader
     * and separate physical census; reachability never grants ownership or writes.
     * FMOD_PHYSICAL_READER_SOURCES is inserted by the trusted packaged caller.
     */
    function readEventPhysicalState(ref, cap, nonce) {
        var result={schema:1,complete:false,truncated:false,problems:[],phase:"census_before",probe_nonce:nonce,
            source_sha256:FMOD_PHYSICAL_READER_SOURCES},baseline=null,fieldCount=0;
        function fail(message){throw Error(message);}
        function canonical(value) {
            if(value===null||typeof value!=="object")return JSON.stringify(value);
            if(Array.isArray(value))return "["+value.map(canonical).join(",")+"]";
            return "{"+Object.keys(value).sort().map(function(key){return JSON.stringify(key)+":"+canonical(value[key]);}).join(",")+"}";
        }
        function same(a,b){return canonical(a)===canonical(b);}
        function guid(value){if(typeof value!=="string"||!/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/.test(value))fail("Physical sidecar needs literal canonical GUIDs");return value;}
        function identity(){
            var p=studio.project,v=studio.version,value={project_path:p.filePath,workspace_id:guid(p.workspace.id),
                application_path:studio.application.filePath,studio_version:v.toString(),
                version_tuple:[v.productVersion,v.majorVersion,v.minorVersion],build_number:v.buildNumber};
            if(!same(value,baseline))fail("Physical sidecar project/runtime changed");return value;
        }
        function live(object) {
            identity();
            if(!object||object.isValid!==true||typeof object.entity!=="string"||!object.entity)fail("Physical reachable node has unknown validity/type");
            return guid(object.id);
        }
        function path(object) {
            var method=object.getPath;
            if(method===undefined||method===null)return null;
            if(typeof method!=="function")fail("Physical reachable path reader is unavailable");
            var value=method.call(object);
            if(value!==undefined&&value!==null&&(typeof value!=="string"||!value))fail("Physical reachable path is not literal");
            return value===undefined?null:value;
        }
        function keys(map) {
            if(!map||typeof map!=="object"||Array.isArray(map))fail("Physical reachable metadata map is unavailable");
            var result=[];
            for(var key in map)if(["parent","toString","dump"].indexOf(key)<0)result.push(key);
            fieldCount+=result.length;
            if(fieldCount>cap*64){result.truncated=true;fail("Physical reachable metadata field budget exceeded");}
            return result.sort();
        }
        function ids(rows) {
            if(!rows||typeof rows==="string"||typeof rows.length!=="number"||!isFinite(rows.length)||
                rows.length<0||Math.floor(rows.length)!==rows.length||rows.length>cap*64)fail("Physical relationship members unreadable/excessive");
            var out=[];
            for(var i=0;i<rows.length;i++){var id=live(rows[i]);if(out.indexOf(id)>=0)fail("Physical relationship has duplicate identities");out.push(id);}
            return out;
        }
        function graph(root) {
            fieldCount=0;identity();var payload=readPathPreservationGraph([root],cap);
            var orders={},seen={};result[result.phase]={graph:payload,playlist_orders:orders};
            if(!payload||payload.schema!==1||payload.truncated!==false||!same(payload.problems,[])||
                payload.project_path!==baseline.project_path||payload.workspace_id!==baseline.workspace_id||
                !same(payload.roots,[root])||!Array.isArray(payload.nodes)||!payload.nodes.length)fail("Declared physical reachable graph is incomplete");
            for(var i=0;i<payload.nodes.length;i++) {
                var row=payload.nodes[i],object=studio.project.lookup(guid(row.id));
                if(seen[row.id]||live(object)!==row.id||object.id!==row.id||object.entity!==row.entity||path(object)!==row.path)
                    fail("Physical reachable identity/path changed during serialization");
                seen[row.id]=true;
                var properties=keys(object.properties).filter(function(key){return !/^ui/.test(key)&&["cursorPosition","playheadPosition","isSelected"].indexOf(key)<0;});
                if(!same(properties,Object.keys(row.properties).sort()))fail("Physical property declarations changed during traversal");
                var relations=keys(object.relationships);
                if(!same(relations,Object.keys(row.relationships).sort()))fail("Physical relationship declarations changed during traversal");
                for(var ri=0;ri<relations.length;ri++) {
                    var key=relations[ri],relation=object.relationships[key],expected=row.relationships[key],actual=ids(relation.destinations);
                    if(relation.cardinality!==expected.cardinality||relation.isOrdered!==expected.ordered||
                        !same(relation.isOrdered?actual:actual.slice().sort(),expected.destinations))fail("Physical declared relationship changed: "+key);
                    var direct=object[key];
                    // A metadata-only endpoint remains evidence, never guessed as
                    // absent. When the SDK exposes a direct view it must agree.
                    if(direct!==undefined&&direct!==null) {
                        var directIds=relation.cardinality==="ToOne"?[live(direct)]:ids(direct);
                        if(!same(relation.isOrdered?directIds:directIds.slice().sort(),expected.destinations))fail("Physical direct/declared relationship differs: "+key);
                    } else if(["Event","Snapshot","MasterTrack","EventMixer","EventMixerMaster"].indexOf(row.entity)>=0 &&
                            ["masterTrack","mixer","event","mixerGroup","masterBus","groupTrack"].indexOf(key)>=0 && expected.destinations.length)
                        fail("Required direct physical owner is unavailable");
                }
                if(row.entity==="MultiSound") {
                    var members=ids(object.sounds),relation=row.relationships.sounds;
                    if(!relation||relation.cardinality!=="ToMany"||!same(members.slice().sort(),relation.destinations.slice().sort()))
                        fail("Physical MultiSound direct order is unavailable or contradictory");
                    orders[row.id]=members;
                }
                if(live(object)!==row.id||object.entity!==row.entity||path(object)!==row.path)fail("Physical final node identity changed");
            }
            payload.nodes.sort(function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;});
            identity();return {graph:payload,playlist_orders:orders};
        }
        try {
            if(typeof cap!=="number"||Math.floor(cap)!==cap||cap<1||cap>10000)fail("Physical sidecar node cap must be1..10000");
            result.census_before=readEventInstanceLimitCensus(ref,cap,nonce);
            if(!result.census_before.complete)fail("Physical baseline census is incomplete");
            baseline=result.census_before.identity;result.identity=baseline;
            var root=guid(result.census_before.passes.first.root.id);
            result.phase="graph_before";result.graph_before=graph(root);
            result.phase="census";result.census=readEventInstanceLimitCensus(root,cap,nonce);
            if(!result.census.complete||!same(result.census.identity,baseline)||
                !same(result.census_before.passes.first,result.census.passes.first))fail("Physical census changed around full graph");
            result.phase="graph_after";result.graph_after=graph(root);
            if(!same(result.graph_before,result.graph_after))fail("Complete physical graph changed during census access");
            identity();result.phase="complete";result.complete=true;
        } catch(error) {
            result.problems.push(String(error));result.truncated=!!(result.truncated||(result.census_before&&result.census_before.truncated)||
                (result.census&&result.census.truncated)||(result.graph_before&&result.graph_before.graph.truncated)||
                (result.graph_after&&result.graph_after.graph.truncated));
        }
        return result;
    }
    // END EMBEDDED instance_limit_graph_read.js
    // BEGIN EMBEDDED instance_limit_runtime.js
    /* Fixed private physical maxInstances transaction. Trusted host callbacks only;
     * model arguments are JSON. This in-memory journal does not replace the Python
     * Token, full Metadata snapshot, durable report or deployment qualification.
     * No creation, deletion, Event expando, bus lookup or instanceStealing setter.
     */
    function createInstanceLimitRuntimeUnchecked(suppliedScope, suppliedContract, env) {
        var LIMIT=4194304,GUID=/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/;
        var phases=[],observations=[],journal=null,phase="contract",attempted=false,completed=false,recovered=false;
        var writesMayHaveApplied=false,inverseMayHaveApplied=false;
        function fail(message){throw Error(message);}
        function clone(value){var text=JSON.stringify(value);if(typeof text!=="string"||text.length>LIMIT)fail("Physical evidence exceeds budget");return JSON.parse(text);}
        function canonical(value){
            if(value===null||typeof value!=="object")return JSON.stringify(value);
            if(Array.isArray(value))return "["+value.map(canonical).join(",")+"]";
            return "{"+Object.keys(value).sort().map(function(key){return JSON.stringify(key)+":"+canonical(value[key]);}).join(",")+"}";
        }
        function same(a,b){return canonical(a)===canonical(b);}
        function guid(value){if(typeof value!=="string"||!GUID.test(value))fail("Physical transaction needs exact canonical GUIDs");return value;}
        function keys(value,wanted){if(!value||Array.isArray(value)||typeof value!=="object"||!same(Object.keys(value).sort(),wanted.slice().sort()))fail("Physical evidence shape differs");}
        function integer(value){if(typeof value!=="number"||!isFinite(value)||Math.floor(value)!==value||value<0)fail("Physical raw integer is unreadable");return value;}
        function identity(value){
            keys(value,["project_path","workspace_id","application_path","studio_version","version_tuple","build_number"]);
            guid(value.workspace_id);
            ["project_path","application_path","studio_version"].forEach(function(key){if(typeof value[key]!=="string"||!value[key])fail("Physical runtime identity is unreadable");});
            if(!Array.isArray(value.version_tuple)||value.version_tuple.length!==3)fail("Physical version tuple is unreadable");
            value.version_tuple.forEach(integer);integer(value.build_number);return value;
        }
        var contract=clone(suppliedContract),scope=clone(suppliedScope);
        if(contract.schema!==1||!same(scope,contract.authorization_scope)||typeof contract.contract_sha256!=="string"||
                !/^[0-9a-f]{64}$/.test(contract.contract_sha256))fail("Physical contract is not bound to independent scope");
        var request=contract.request;
        keys(request,["event","mixer","value","expected_current","expected_event_graph_sha256"]);
        var event=guid(request.event),masterId=guid(request.mixer);
        if(event===masterId||[1,2,4].indexOf(request.value)<0||integer(request.expected_current)<1||request.expected_current>65||
                contract.no_op!==(request.expected_current===request.value)||request.expected_event_graph_sha256!==contract.before_event_graph_sha256)
            fail("Physical request value/current/full graph contract differs");
        identity(contract.project_identity);
        if(Object.prototype.hasOwnProperty.call(contract,"physical_state_sha256")){
            ["physical_state_sha256","physical_reader_sha256","physical_preservation_sha256"].forEach(function(key){
                if(typeof contract[key]!=="string"||!/^[0-9a-f]{64}$/.test(contract[key]))fail("Physical full-sidecar digest unavailable");
            });
            keys(contract.physical_source_sha256,["path_preservation_read.js","instance_limit_read.js","instance_limit_graph_read.js"]);
            Object.keys(contract.physical_source_sha256).forEach(function(key){if(!/^[0-9a-f]{64}$/.test(contract.physical_source_sha256[key]))fail("Physical constituent source digest unavailable");});
        }
        ["reader_sha256","runtime_sha256","before_event_graph_sha256","after_event_graph_sha256","before_census_sha256"].forEach(function(key){
            if(typeof contract[key]!=="string"||!/^[0-9a-f]{64}$/.test(contract[key]))fail("Physical source/graph/census digest unavailable");
        });
        if(!scope||!Array.isArray(scope.existing_objects)||!same(scope.deletions,[]))fail("Physical scope must forbid deletion");
        var grants={};scope.existing_objects.forEach(function(row){
            keys(row,["ref","allowed_fields"]);
            if(typeof row.ref!=="string"||!row.ref||Object.prototype.hasOwnProperty.call(grants,row.ref)||!Array.isArray(row.allowed_fields))fail("Physical scope entries are ambiguous");
            row.allowed_fields.forEach(function(field,index){if(typeof field!=="string"||row.allowed_fields.indexOf(field)!==index)fail("Physical scope fields are unreadable");});
            grants[row.ref]=row.allowed_fields;
        });
        if(!grants[event]||!grants[masterId]||grants[masterId].indexOf("maxInstances")<0)
            fail("Independent exact Event and EventMixerMaster.maxInstances grants required");
        var fields={Event:{masterTrack:"MasterTrack",mixer:"EventMixer"},Snapshot:{masterTrack:"MasterTrack",mixer:"EventMixer"},
            MasterTrack:{event:["Event","Snapshot"],mixerGroup:"EventMixerMaster"},
            EventMixer:{event:["Event","Snapshot"],masterBus:"EventMixerMaster"},EventMixerMaster:{groupTrack:"MasterTrack",mixer:"EventMixer"}};
        var classes=Object.keys(fields).sort();
        function graph(raw){
            var value=clone(raw);keys(value,["event","graph_version","nodes","edges"]);
            if(value.graph_version!==2||value.event.id!==event||!Array.isArray(value.nodes)||!Array.isArray(value.edges)||
                    !value.nodes.length||value.nodes.length>10000||value.edges.length>320000)fail("Complete physical Event graph unavailable");
            var rows={};value.nodes.forEach(function(row){
                guid(row.id);if(rows[row.id]||typeof row.entity!=="string"||!row.entity||typeof row.path!=="string"||!row.path||
                    !row.properties||Array.isArray(row.properties))fail("Physical full graph has invalid nodes");rows[row.id]=row;
            });
            if(!rows[event]||rows[event].entity!=="Event"||rows[event].path!==value.event.path)fail("Physical full graph root differs");
            var seen={};value.edges.forEach(function(edge){
                keys(edge,["source","relationship","target"]);var key=canonical(edge);
                if(!rows[edge.source]||!rows[edge.target]||typeof edge.relationship!=="string"||!edge.relationship||seen[key])fail("Physical full graph edge is dangling/duplicated");seen[key]=true;
            });
            value.nodes.sort(function(a,b){var x=[a.entity,a.path,a.id],y=[b.entity,b.path,b.id];for(var i=0;i<3;i++){if(x[i]<y[i])return -1;if(x[i]>y[i])return 1;}return 0;});
            value.edges.sort(function(a,b){var x=[a.source,a.relationship,a.target],y=[b.source,b.relationship,b.target];for(var i=0;i<3;i++){if(x[i]<y[i])return -1;if(x[i]>y[i])return 1;}return 0;});return value;
        }
        function inventory(raw){
            var value=clone(raw);keys(value,["nodes","counts","root"]);
            if(!Array.isArray(value.nodes)||!value.nodes.length||value.nodes.length>10000||value.root.id!==event)fail("Physical census root/membership differs");
            keys(value.counts,classes);var rows={},counts={};classes.forEach(function(type){counts[type]=0;integer(value.counts[type]);});
            value.nodes.forEach(function(row){
                keys(row,["id","entity","path","properties","relationships"]);guid(row.id);
                if(rows[row.id]||!fields[row.entity]||typeof row.path!=="string"||!row.path)fail("Physical census has duplicate/unknown identities");
                keys(row.relationships,Object.keys(fields[row.entity]));
                keys(row.properties,row.entity==="EventMixerMaster"?["maxInstances","instanceStealing"]:[]);
                Object.keys(row.properties).forEach(function(key){integer(row.properties[key]);});
                Object.keys(row.relationships).forEach(function(key){guid(row.relationships[key]);});
                rows[row.id]=row;counts[row.entity]++;
            });
            if(!same(counts,value.counts)||!rows[event]||rows[event].entity!=="Event"||rows[event].path!==value.root.path)fail("Physical census counts/root differ");
            value.nodes.forEach(function(row){Object.keys(row.relationships).forEach(function(key){
                var expected=fields[row.entity][key],target=rows[row.relationships[key]];
                if(!target||(Array.isArray(expected)?expected:[expected]).indexOf(target.entity)<0)fail("Physical census typed ownership is dangling");
            });});
            var track=rows[event].relationships.masterTrack,mixer=rows[event].relationships.mixer;
            if(!rows[masterId]||rows[masterId].entity!=="EventMixerMaster"||rows[track].relationships.event!==event||
                    rows[track].relationships.mixerGroup!==masterId||rows[mixer].relationships.event!==event||rows[mixer].relationships.masterBus!==masterId||
                    rows[masterId].relationships.groupTrack!==track||rows[masterId].relationships.mixer!==mixer||
                    [event,track,mixer,masterId].filter(function(id,i,a){return a.indexOf(id)===i;}).length!==4)
                fail("Physical Event owner is not uniquely reciprocal");
            var expected={};expected[masterId+"/mixerGroup"]=[track];expected[masterId+"/masterBus"]=[mixer];
            expected[track+"/masterTrack"]=[event];expected[track+"/groupTrack"]=[masterId];expected[mixer+"/mixer"]=[event,masterId].sort();
            Object.keys(expected).forEach(function(key){var target=key.split("/")[0],field=key.split("/")[1],sources=[];
                value.nodes.forEach(function(row){if(row.relationships[field]===target)sources.push(row.id);});
                if(!same(sources.sort(),expected[key]))fail("Physical owner slot is shared");
            });
            ["MasterTrack","EventMixer"].forEach(function(type){var owners=value.nodes.filter(function(row){return row.entity===type&&row.relationships.event===event;}).map(function(row){return row.id;});
                if(!same(owners,[type==="MasterTrack"?track:mixer]))fail("Physical Event has another owner");
            });
            value.nodes.sort(function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;});return value;
        }
        function state(raw){
            keys(raw,["graph","census"]);var result={graph:graph(raw.graph),census:inventory(raw.census)};
            var rows={};result.graph.nodes.forEach(function(row){rows[row.id]=row;});
            var selected=[event,contract.owner.master_track,contract.owner.event_mixer,masterId];
            selected.forEach(function(id){var row=result.census.nodes.filter(function(n){return n.id===id;})[0],full=rows[id];
                if(!row||!full||row.entity!==full.entity||row.path!==full.path)fail("Physical full graph/census identity differs");
                Object.keys(row.properties).forEach(function(key){if(full.properties[key]!==row.properties[key])fail("Physical full graph/census fields differ");});
                Object.keys(row.relationships).forEach(function(key){var actual=result.graph.edges.filter(function(e){return e.source===id&&e.relationship===key;}).map(function(e){return e.target;});
                    if(!same(actual,[row.relationships[key]]))fail("Physical full graph/census links differ");
                });
            });return result;
        }
        var before=state(contract.before),after=state(contract.expected_after),projected=clone(before);
        var root=before.census.nodes.filter(function(n){return n.id===event;})[0];
        if(!contract.owner||contract.owner.event!==event||contract.owner.mixer!==masterId||
                contract.owner.master_track!==root.relationships.masterTrack||contract.owner.event_mixer!==root.relationships.mixer)
            fail("Physical contract selected owner differs from reciprocal census");
        var old=before.census.nodes.filter(function(n){return n.id===masterId;})[0].properties;
        if(old.maxInstances!==request.expected_current||integer(old.instanceStealing)>2147483647)fail("Physical original fields differ");
        projected.census.nodes.filter(function(n){return n.id===masterId;})[0].properties.maxInstances=request.value;
        var physical=projected.graph.nodes.filter(function(n){return n.id===masterId;})[0];physical.properties.maxInstances=request.value;
        if(Object.prototype.hasOwnProperty.call(physical,"maxInstances"))physical.maxInstances=request.value;
        if(!same(projected,after))fail("Physical expected delta includes unreviewed changes");
        function fence(stage){phase=stage;phases.push(stage);env.fence(stage);
            if(!same(identity(env.identity()),contract.project_identity))fail("Original physical project/runtime identity changed");}
        function observeOne(stage){
            var raw=env.read(event,10000);observations.push({stage:stage,value:raw});
            if(contract.physical_source_sha256&&!same(raw&&raw.source_sha256,contract.physical_source_sha256))
                fail("Physical full-sidecar constituent source changed at runtime");
            if(!raw||!same(identity(raw.identity),contract.project_identity))fail("Physical graph/census observation identity changed");
            var c=raw.census;
            if(!c||c.schema!==1||c.complete!==true||c.truncated!==false||!same(c.problems,[])||c.handoff_verified!==true||
                    !same(c.coverage.slice().sort(),classes)||!same(c.identity,contract.project_identity)||
                    !same(c.last_identity,contract.project_identity)||typeof c.probe_nonce!=="string"||!/^[0-9a-f]{32}$/.test(c.probe_nonce)||
                    integer(c.identity_checks)<1||!Array.isArray(c.identity_observations)||!c.identity_observations.length||
                    !c.passes||!same(c.passes.first,c.passes.second))fail("Physical census is incomplete or changed");
            c.identity_observations.forEach(function(row){if(!same(identity(row.identity),contract.project_identity))fail("Physical runtime drift inside census");});
            var current=state({graph:raw.graph,census:c.passes.first});
            if(!same(current.graph,graph(raw.graph_after)))fail("Full physical Event graph changed during census access");
            return current;
        }
        function observe(stage){
            var first=observeOne(stage+"_first"),second=observeOne(stage+"_second");
            if(!same(first,second))fail("Complete physical Event graph/census changed between observations");
            return second;
        }
        function read(stage){
            fence(stage);var current=observe(stage);fence(stage+"_after");return current;
        }
        function objects(expected){
            var rows={};expected.census.nodes.forEach(function(row){rows[row.id]=row;});
            var list=[event,contract.owner.master_track,contract.owner.event_mixer,masterId],found={};
            list.forEach(function(id){
                var object=env.lookup(id),row=rows[id];
                if(!object||object.id!==id||object.entity!==row.entity||object.isValid!==true||typeof object.getPath!=="function")fail("Physical endpoint identity/liveness differs");
                var path=object.getPath();if(path===undefined||path===null)path=id;
                if(path!==row.path)fail("Physical endpoint path changed");
                Object.keys(row.relationships).forEach(function(key){
                    var direct=object[key],relation=object.relationships&&object.relationships[key],ds=relation&&relation.destinations;
                    if(!direct||direct.id!==row.relationships[key]||direct.isValid!==true||!rows[direct.id]||direct.entity!==rows[direct.id].entity||
                            !relation||relation.cardinality!=="ToOne"||!Array.isArray(ds)||ds.length!==1||!ds[0]||
                            ds[0].id!==direct.id||ds[0].entity!==direct.entity||ds[0].isValid!==true)fail("Physical imminent reciprocal owner changed");
                });found[id]=object;
            });
            var master=found[masterId];
            if(!master.properties||master.properties.maxInstances===undefined||master.properties.instanceStealing===undefined||
                    master.maxInstances!==rows[masterId].properties.maxInstances||master.instanceStealing!==old.instanceStealing)
                fail("Physical imminent field/declaration changed");
            fence(phase+"_endpoints");
            // Host/session readers are not presumed inert. Re-observe the WHOLE
            // bound graph/census after the final host callback, not just this value.
            if(!same(observe(phase+"_boundary"),expected))fail("Physical full state changed after the last host guard");
            if(master.id!==masterId||master.entity!=="EventMixerMaster"||master.isValid!==true||
                    master.instanceStealing!==old.instanceStealing||master.maxInstances!==rows[masterId].properties.maxInstances)
                fail("Physical field changed at assignment boundary");
            return master;
        }
        function error(original){var message;try{message=String(original&&original.message!==undefined?original.message:original);}catch(ignored){message="Unreadable physical error";}
            var wrapped=Error("Physical instance limit stopped at "+phase+": "+message);
            wrapped.detail={phase:phase,phases:phases.slice(),journal:journal?clone(journal):null,observations:observations.slice(),
                before:clone(before),expected_after:clone(after),contract_sha256:contract.contract_sha256,
                writes_may_have_applied:writesMayHaveApplied||inverseMayHaveApplied,state_uncertain:writesMayHaveApplied||inverseMayHaveApplied,
                cause_type:original&&original.name||null,cause_code:original&&original.code||null,
                cause_message:message,cause_detail:original&&original.detail!==undefined?original.detail:null};return wrapped;
        }
        return {
            verifyOpening:function(){
                try{if(attempted)fail("Physical opening cannot verify an already attempted transaction");
                    if(!same(read("opening"),before))fail("Physical original state changed before opening");
                    objects(before);if(!same(read("opening_final"),before))fail("Physical original state changed at opening handoff");
                    return {verified:true,native_qualified:false};
                }catch(original){throw error(original);}
            },
            verifyEnd:function(){
                try{if(!completed||recovered)fail("Physical successful close needs an unrecovered completed transaction");
                    if(!same(read("close"),after))fail("Physical expected state changed before close");
                    objects(after);if(!same(read("close_final"),after))fail("Physical expected state changed at close handoff");
                    return {verified:true,native_qualified:false};
                }catch(original){throw error(original);}
            },
            verifyRestored:function(){
                try{if(!recovered)fail("Physical recovery close needs verified original state");
                    if(!same(read("recovered_close"),before))fail("Physical original state changed before recovery close");
                    objects(before);if(!same(read("recovered_close_final"),before))fail("Physical original state changed at recovery close handoff");
                    return {verified:true,native_qualified:false};
                }catch(original){throw error(original);}
            },
            apply:function(operationId){
                try{
                    if(attempted||typeof operationId!=="string"||!/^[A-Za-z0-9_.-]{1,128}$/.test(operationId))fail("Physical transaction is single-attempt with exact operationId");
                    attempted=true;
                    var current=read("forward_before");if(!same(current,before))fail("Original full physical state changed before setter");
                    var master=objects(before);
                    if(contract.no_op){var again=read("forward_noop");if(!same(again,before))fail("Physical no-op state changed");completed=true;return {changed:false,journal:null,observation:again,native_qualified:false};}
                    phase="journal";journal={kind:"physical_instance_limit",operation_id:operationId,id:masterId,
                        event:event,property:"maxInstances",before:request.expected_current,written:request.value,
                        instance_stealing_raw:old.instanceStealing,contract_sha256:contract.contract_sha256};
                    env.record(clone(journal));
                    // A journal callback can read SDK/host state. Repeat the COMPLETE
                    // state and endpoints after it, before the actual setter.
                    if(!same(read("forward_imminent"),before))fail("Physical state changed while recording journal");
                    master=objects(before);phase="forward_setter";writesMayHaveApplied=true;master.maxInstances=request.value;
                    current=read("forward_after");if(!same(current,after))fail("Physical setter changed unreviewed state or did not take");
                    objects(after);if(!same(read("forward_final"),after))fail("Physical final state changed");
                    completed=true;return {changed:true,journal:clone(journal),observation:current,native_qualified:false};
                }catch(original){throw error(original);}
            },
            recover:function(){
                try{
                    if(!attempted)fail("Physical recovery requires the original attempted transaction");
                    var current=read("recovery_before");
                    if(same(current,before)){objects(before);if(!same(read("recovery_noop"),before))fail("Original state changed during recovery no-op");
                        recovered=true;return {restored:true,inverse_applied:false,journal:journal?clone(journal):null,observation:current,native_qualified:false};}
                    if(!journal||!writesMayHaveApplied||!same(current,after))fail("Physical state changed outside original journal; refusing inverse");
                    var master=objects(after);
                    if(!same(read("recovery_imminent"),after))fail("Physical state changed at inverse boundary");
                    master=objects(after);phase="inverse_setter";inverseMayHaveApplied=true;master.maxInstances=journal.before;
                    current=read("recovery_after");if(!same(current,before))fail("Physical inverse did not restore full original state");
                    objects(before);if(!same(read("recovery_final"),before))fail("Physical original state changed at recovery handoff");
                    recovered=true;return {restored:true,inverse_applied:true,journal:clone(journal),observation:current,native_qualified:false};
                }catch(original){throw error(original);}
            },
            inspect:function(){return {attempted:attempted,completed:completed,recovered:recovered,phase:phase,journal:journal?clone(journal):null,
                writes_may_have_applied:writesMayHaveApplied||inverseMayHaveApplied,state_uncertain:(writesMayHaveApplied||inverseMayHaveApplied)&&!recovered,
                observations:observations.slice(),native_qualified:false};}
        };
    }

    function createInstanceLimitRuntime(suppliedScope, suppliedContract, env) {
        try{return createInstanceLimitRuntimeUnchecked(suppliedScope,suppliedContract,env);}
        catch(original){
            // Constructor refusal occurs before any setter; retain full supplied
            // evidence even though the private component was never opened.
            if(!original.detail)original.detail={phase:"constructor",authorization_scope:suppliedScope,
                contract:suppliedContract,writes_may_have_applied:false,state_uncertain:false,
                cause_type:original.name||null,cause_message:String(original.message||original)};
            throw original;
        }
    }
    // END EMBEDDED instance_limit_runtime.js
    // BEGIN EMBEDDED instance_limit_host.js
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
    // END EMBEDDED instance_limit_host.js
    // BEGIN EMBEDDED parameter_namespace_read.js
    /* Fixed read-only parameter browser census. Not a creation or SDK ownership gate. */
    function readParameterNamespace(cap) {
        "use strict";
        var MAX_BYTES=2*1024*1024-8192, partial=[], truncated=false, rootId=null;
        var GUID=/^\{[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\}$/i;
        function stop(message,budget){var error=Error(message);error.budget=budget===true;throw error;}
        function text(value,label){if(typeof value!=="string")stop(label+" is not a literal string");return value;}
        function id(object){var value=text(object&&object.id,"GUID");if(!GUID.test(value))stop("Invalid parameter GUID");return value.toLowerCase();}
        function live(object,entity){
            if(!object||object.isValid!==true||typeof object.entity!=="string"||entity&&object.entity!==entity)
                stop("Unknown/invalid parameter census object");
            id(object);return object;
        }
        function bytes(value){
            var count=0;
            for(var i=0;i<value.length;i++){
                var c=value.charCodeAt(i);
                if(c>=0xd800&&c<=0xdbff){var next=value.charCodeAt(++i);if(!(next>=0xdc00&&next<=0xdfff))stop("Unpaired UTF-16 surrogate");count+=4;}
                else if(c>=0xdc00&&c<=0xdfff)stop("Unpaired UTF-16 surrogate");
                else count+=c<128?1:c<2048?2:3;
                if(count>MAX_BYTES)stop("Parameter census byte budget exceeded",true);
            }
            return count;
        }
        function labels(value){
            if(value===null||value===undefined)return [];
            if(!Array.isArray(value))stop("Unreadable parameter labels");
            if(value.length>10000)stop("Over-budget parameter labels",true);
            var result=[],size=0;
            for(var i=0;i<value.length;i++){var label=text(value[i],"Label");size+=bytes(label)+3;if(size>MAX_BYTES)stop("Label byte budget exceeded",true);result.push(label);}
            return result;
        }
        function list(model,derived){
            if(!model||typeof model.findInstances!=="function")stop("Parameter model census unavailable");
            var all=model.findInstances({includeDerivedTypes:derived});
            if(!all||typeof all==="string"||typeof all.length!=="number"||all.length<0||Math.floor(all.length)!==all.length)
                stop("Parameter model census unreadable");
            if(all.length>cap)stop("Parameter model census exceeds node budget",true);
            return all;
        }
        function identity(){var p=studio.project;return {project_path:text(p.filePath,"Project path"),workspace_id:id(p.workspace)};}
        function snapshot(rows){
            partial.push(rows);
            var project=studio.project,root=live(project.workspace.masterParameterPresetFolder,"MasterParameterPresetFolder");
            rootId=id(root);
            var folders=list(project.model.ParameterPresetFolder,true),presets=list(project.model.ParameterPreset,true);
            if(folders.length+presets.length>cap)stop("Complete parameter census exceeds node budget",true);
            var seen={},definitionIds={},children={},byId={},nativePaths={},facts=[],used=0;
            function add(object){
                live(object);var entity=object.entity,identifier=id(object),parent=null,rawName=object.name,row;
                var name=entity==="MasterParameterPresetFolder"&&(rawName===null||rawName===undefined)?"":text(rawName,"Name");
                if(identifier===before.workspace_id)stop("Workspace GUID aliases a parameter namespace object");
                if(seen[identifier])stop("Duplicate parameter namespace GUID");seen[identifier]=true;
                if(entity!=="MasterParameterPresetFolder"&&entity!=="ParameterPresetFolder"&&entity!=="ParameterPreset")stop("Unknown parameter namespace entity");
                if(entity==="MasterParameterPresetFolder"){
                    if(identifier!==rootId||object.folder!==null&&object.folder!==undefined)stop("Wrong parameter namespace root");
                }else{
                    parent=id(live(object.folder));
                    if(!name||name==="."||name===".."||/[\/\\<>:|?*\u0000-\u001f\u007f]/.test(name))stop("Unsafe parameter namespace name");
                    bytes(name);
                }
                row={id:identifier,entity:entity,parent_id:parent,path:null,name:name};
                var first=[],second=[];
                if(entity==="ParameterPreset"){
                    var parameter=live(object.parameter,"GameParameter"),parameterId=id(parameter);
                    if(parameterId===before.workspace_id)stop("Workspace GUID aliases a parameter definition");
                    if(id(live(parameter.presetOwner,"ParameterPreset"))!==identifier)stop("Parameter definition ownership disagrees");
                    if(definitionIds[parameterId])stop("Aliased parameter definition");definitionIds[parameterId]=true;
                    var kind=parameter.parameterType;
                    if(typeof kind!=="number"||!isFinite(kind)||Math.floor(kind)!==kind||kind<0)stop("Unknown parameter type");
                    var names={0:"UserContinuous",1:"UserDiscrete",2:"UserEnumeration"};
                    first=labels(parameter.enumerationLabels);second=labels(object.enumerationLabels);
                    if(first.length&&second.length&&JSON.stringify(first)!==JSON.stringify(second))stop("Parameter label sources disagree");
                    var isGlobal=parameter.isGlobal;
                    if(typeof isGlobal!=="boolean")stop("Unknown parameter global/local state");
                    var values=[parameter.minimum,parameter.maximum,parameter.initialValue];
                    for(var vi=0;vi<values.length;vi++)if(typeof values[vi]!=="number"||!isFinite(values[vi]))stop("Non-finite/unreadable parameter definition");
                    row.parameter_id=parameterId;
                    row.definition={parameter_type:names[kind]||"Native:"+kind,is_global:isGlobal,
                        minimum:values[0],maximum:values[1],initial_value:values[2],enumeration_labels:first.length?first:second};
                    if(typeof object.getPath!=="function")stop("Preset path API unavailable");
                    nativePaths[identifier]=text(object.getPath(),"Preset path");
                }
                var fingerprint=JSON.stringify([row,first,second]);used+=bytes(fingerprint)+1;
                if(used>MAX_BYTES)stop("Parameter census byte budget exceeded",true);
                rows.push(row);byId[identifier]=row;facts.push([identifier,first,second]);
            }
            for(var i=0;i<folders.length;i++)add(folders[i]);
            for(var j=0;j<presets.length;j++)add(presets[j]);
            if(folders.length!==Object.keys(seen).length-presets.length)stop("Parameter census membership changed");
            var rootRow=byId[rootId];if(!rootRow||rootRow.entity!=="MasterParameterPresetFolder")stop("Master folder absent from complete model census");
            for(var key in definitionIds)if(Object.prototype.hasOwnProperty.call(definitionIds,key)&&seen[key])stop("Definition GUID aliases a namespace object");
            for(var ni=0;ni<rows.length;ni++){
                var node=rows[ni];if(node===rootRow)continue;
                var owner=byId[node.parent_id];
                if(!owner||(owner.entity!=="ParameterPresetFolder"&&owner.entity!=="MasterParameterPresetFolder"))stop("Missing/non-folder parameter parent");
                (children[node.parent_id]||(children[node.parent_id]=[])).push(node);
            }
            var queue=[rootRow],visited={};rootRow.path="parameter:/";
            for(var qi=0;qi<queue.length;qi++){
                var current=queue[qi];if(visited[current.id])stop("Cyclic parameter namespace");visited[current.id]=true;
                var items=children[current.id]||[];
                for(var ci=0;ci<items.length;ci++){
                    var child=items[ci];child.path=current.path+(current===rootRow?"":"/")+child.name;
                    if(child.entity==="ParameterPreset"&&nativePaths[child.id]!==child.path)stop("Preset path disagrees with folder ownership");
                    used+=bytes(child.path)+3;if(used>MAX_BYTES)stop("Parameter namespace paths exceed byte budget",true);
                    queue.push(child);
                }
            }
            if(queue.length!==rows.length)stop("Disconnected/cyclic parameter namespace");
            rows.sort(function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;});
            facts.sort(function(a,b){return a[0]<b[0]?-1:a[0]>b[0]?1:0;});
            return {nodes:rows,label_sources:facts};
        }
        var before=null,after=null,first=[],second=[],problems=[],complete=false;
        try{
            if(typeof cap!=="number"||Math.floor(cap)!==cap||cap<1||cap>10000)stop("Exact parameter census cap in 1..10000 required");
            before=identity();var a=snapshot(first),b=snapshot(second);after=identity();
            if(JSON.stringify(before)!==JSON.stringify(after)||JSON.stringify(a)!==JSON.stringify(b))stop("Parameter namespace/project changed during read");
            complete=true;
        }catch(error){truncated=error&&error.budget===true;problems.push(error&&typeof error.message==="string"?error.message:"Parameter census failed");}
        return {schema:1,complete:complete,truncated:truncated,problems:problems,root_id:rootId,
            project_path:before?before.project_path:null,workspace_id:before?before.workspace_id:null,
            nodes:complete?first:[],partial_observations:complete?[]:partial,
            consistency_checked:complete,coverage:["ParameterPresetFolder","ParameterPreset"],
            unrooted_game_parameters_complete:false};
    }
    // END EMBEDDED parameter_namespace_read.js
    // BEGIN EMBEDDED parameter_definition_runtime.js
    /* Private fixed SDK primitive. NOT installed, registered, or a write grant.
     * The original host must bind the validated contract to source/Token/lease/
     * Metadata and durably persist EVERY record before returning true. Never pass
     * caller/model callbacks. No deletion in this creator. Optional original-session
     * recovery is a separate fixed kernel with full host consumer/Metadata gates.
     */
    function createParameterDefinitionRuntime(suppliedContract, host) {
        "use strict";
        var LIMIT=2*1024*1024, used=false, project=null, workspace=null, model=null;
        var add=null, lookup=null, reader=readParameterNamespace, censusMethod=null;
        var contract, intent, baseline, parameter=null, preset=null, before=null, latest=null;
        var phase="contract", started=false, journal=[], observations=[], returned=null;
        var persistedObservations=0, persistenceFailed=false;
        var deferred=host&&host.mode==="deferred_parameter_ack_v1",ackCursor=0,deferredFault=false;
        var permissionMethod=host&&host.requirePermission,receiptMethod=host&&host.verifyReceipt;
        var recoveryEnabled=host&&host.enableOwnedRecovery===true,recoveryPins=null,recoverySeal=null,recoveryTaken=false;
        var recoveryFactory=recoveryEnabled&&typeof createParameterOwnedRecovery==="function"?createParameterOwnedRecovery:null;
        var recoveryReader=recoveryEnabled&&typeof readParameterState==="function"?readParameterState:null;
        var recoveryProfile=recoveryEnabled&&typeof readParameterDescriptorProfile==="function"?readParameterDescriptorProfile:null;
        var GUID=/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/;
        function fail(message){throw Error(message);}
        function clone(value){
            var count=0;
            function literal(item,depth){
                if(++count>500000||depth>64)fail("Parameter runtime data traversal budget exceeded");
                if(item===null||typeof item==="string"||typeof item==="boolean"||typeof item==="number"&&isFinite(item))return;
                if(!item||typeof item!=="object")fail("Finite literal parameter runtime data required");
                var array=Array.isArray(item),proto=Object.getPrototypeOf(item);
                if(!array&&proto!==Object.prototype&&proto!==null)fail("Foreign parameter runtime data refused");
                var keys=Object.keys(item);
                if(array&&(item.length>10000||keys.length!==item.length))fail("Dense bounded parameter data required");
                keys.forEach(function(key){
                    var descriptor=Object.getOwnPropertyDescriptor(item,key);
                    if(!descriptor||!Object.prototype.hasOwnProperty.call(descriptor,"value"))fail("Parameter data accessor refused");
                    literal(descriptor.value,depth+1);
                });
            }
            literal(value,0);var text=JSON.stringify(value);
            // ensure_ascii escapes are also a conservative UTF-8 byte bound.
            var escaped=text.replace(/[^\x00-\x7f]/g,function(c){return "\\u"+("0000"+c.charCodeAt(0).toString(16)).slice(-4);});
            if(escaped.length>LIMIT)fail("Parameter runtime data byte budget exceeded");
            return JSON.parse(text);
        }
        function canonical(value){
            if(value===null||typeof value!=="object")return JSON.stringify(value);
            if(Array.isArray(value))return "["+value.map(canonical).join(",")+"]";
            return "{"+Object.keys(value).sort().map(function(key){return JSON.stringify(key)+":"+canonical(value[key]);}).join(",")+"}";
        }
        function same(a,b){return canonical(a)===canonical(b);}
        function pinRecovery(){
            if(!recoveryEnabled)return;
            if(!deferred||!recoveryFactory||!recoveryReader||!recoveryProfile||typeof project.deleteObject!=="function"||
                    typeof host.requireRecoveryPermission!=="function"||typeof host.verifyRecoveryScope!=="function"||
                    typeof host.verifyRecoveryReceipt!=="function")fail("Fixed original-session recovery host/source required");
            recoveryPins={remove:project.deleteObject,permission:host.requireRecoveryPermission,scope:host.verifyRecoveryScope,
                receipt:host.verifyRecoveryReceipt,types:[]};
            ["GameParameter","MasterParameterPresetFolder","ParameterPreset","ParameterPresetFolder"].forEach(function(name){
                var type=model[name];if(!type||typeof type.document!=="function"||typeof type.findInstances!=="function")
                    fail("Complete fixed recovery model APIs required before creation");
                recoveryPins.types.push({name:name,type:type,document:type.document,find:type.findInstances});
            });
        }
        function recoveryIdentity(){
            if(!recoveryPins||createParameterOwnedRecovery!==recoveryFactory||readParameterState!==recoveryReader||
                    readParameterDescriptorProfile!==recoveryProfile||project.deleteObject!==recoveryPins.remove||
                    host.requireRecoveryPermission!==recoveryPins.permission||host.verifyRecoveryScope!==recoveryPins.scope||
                    host.verifyRecoveryReceipt!==recoveryPins.receipt)fail("Original recovery host/source/API changed");
            recoveryPins.types.forEach(function(pin){if(model[pin.name]!==pin.type||pin.type.document!==pin.document||pin.type.findInstances!==pin.find)
                fail("Original recovery model API changed");});
        }
        function recoveryState(){
            recoveryIdentity();var raw=recoveryReader(baseline.project_identity);recoveryIdentity();
            if(raw.complete!==true||raw.truncated!==false||raw.problems.length||!raw.default_metadata_complete||
                    raw.passes.length!==3||!same(raw.passes[0],raw.passes[1])||!same(raw.passes[1],raw.passes[2])||
                    !same(raw.objects,raw.passes[2].objects)||!raw.identities.length){
                var error=Error("Complete fixed recovery state required");error.recovery_observation=clone(raw);throw error;
            }
            return clone({objects:raw.objects,documents:raw.passes[2].documents,build:raw.identities[0].build});
        }
        function guid(object,entity){
            if(!object||object.isValid!==true||typeof object.entity!=="string"||entity&&object.entity!==entity||
                    typeof object.id!=="string"||!GUID.test(object.id.toLowerCase()))fail("Exact live parameter object required");
            return object.id.toLowerCase();
        }
        function check(){
            if(deferredFault)fail("Parameter session guard was reentered");
            if(host.requirePermission!==permissionMethod||deferred&&host.verifyReceipt!==receiptMethod)
                fail("Original parameter host methods changed");
            if(permissionMethod.call(host,contract,phase)!==true)fail("Parameter creation permission refused");
            if(deferredFault)fail("Parameter session guard was reentered");
            if(host.requirePermission!==permissionMethod||deferred&&host.verifyReceipt!==receiptMethod)
                fail("Original parameter host methods changed after guard");
            if(project&&(studio.project!==project||project.workspace!==workspace||project.model!==model||
                    workspace.addGameParameter!==add||project.lookup!==lookup||model.GameParameter.findInstances!==censusMethod||
                    readParameterNamespace!==reader))fail("Original parameter project/API changed");
            var p=studio.project;
            if(typeof p.filePath!=="string"||p.filePath!==baseline.project_identity.project_path||
                    guid(p.workspace)!==baseline.project_identity.workspace_id)fail("Parameter project/workspace changed");
        }
        function persist(kind,data){
            try{
                var row=clone({sequence:journal.length,phase:phase,kind:kind,data:data});
                journal.push(row);
                if(!deferred&&host.persist(clone(row))!==true)fail("Durable parameter journal acknowledgement required");
            }catch(error){persistenceFailed=true;throw error;}
        }
        function persistObservation(record,index){
            // Keep the original per-record byte limit. A large observation is a
            // header, bounded row blocks, then a terminal marker; an acknowledged
            // prefix must NEVER be confused with a complete observation. The host
            // owns durable receipts/hashes; these indices alone are not authority.
            var namespace={},raw=record.namespace,partial=raw.partial_observations;
            Object.keys(raw).forEach(function(key){
                if(key!=="nodes"&&key!=="partial_observations")namespace[key]=raw[key];
            });
            var counts={nodes:raw.nodes.length,partial_observations:partial.map(function(rows){return rows.length;}),
                definitions:record.definitions===null?null:record.definitions.length};
            persist("observation_begin",{observation:index,namespace:namespace,counts:counts,problem:record.problem||null});
            function blocks(field,rows,partialIndex){
                for(var offset=0;offset<rows.length;offset+=32){
                    persist("observation_rows",{observation:index,field:field,partial_index:partialIndex,
                        offset:offset,rows:rows.slice(offset,offset+32)});
                }
            }
            blocks("nodes",raw.nodes,null);
            partial.forEach(function(rows,partialIndex){blocks("partial_observations",rows,partialIndex);});
            if(record.definitions!==null)blocks("definitions",record.definitions,null);
            persist("observation_end",{observation:index,counts:counts});
            if(!deferred)persistedObservations++;
        }
        function observe(expected){
            check();var report=reader(10000),retain=expected===undefined;
            var record={phase:phase,namespace:clone(report),definitions:null};
            try{
            if(!report.complete||report.truncated!==false||!report.consistency_checked||report.problems.length||
                    report.project_path!==baseline.project_identity.project_path||report.workspace_id!==baseline.project_identity.workspace_id)
                fail("Complete stable parameter namespace observation required");
            var all=censusMethod.call(model.GameParameter,{includeDerivedTypes:true});
            if(!all||typeof all.length!=="number"||all.length<0||Math.floor(all.length)!==all.length||all.length>10000)
                fail("Complete GameParameter identity census required");
            var definitions=[],seen={};record.definitions=definitions;
            for(var i=0;i<all.length;i++){
                var object=all[i],id=guid(object,"GameParameter");
                if(seen[id])fail("Duplicate physical GameParameter GUID");seen[id]=true;
                definitions.push(clone({id:id,preset_owner:object.presetOwner===null||object.presetOwner===undefined?null:guid(object.presetOwner,"ParameterPreset"),
                    parameter_type:object.parameterType,is_global:object.isGlobal,minimum:object.minimum,maximum:object.maximum,
                    initial_value:object.initialValue,enumeration_labels:object.enumerationLabels===undefined?null:object.enumerationLabels}));
            }
            definitions.sort(function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;});check();
            var snapshot={nodes:clone(report.nodes),definitions:clone(definitions)};
            // Re-read AFTER durable acknowledgement, with no subsequent persist
            // callback before dispatch. Equal data already has a complete record;
            // differing/failed reads retain their full diagnostic observation.
            if(expected!==undefined&&!same(snapshot,expected))fail("Parameter state changed after durable observation acknowledgement");
            return snapshot;
            }catch(error){
                retain=true;
                record.problem=error&&typeof error.message==="string"?error.message:"Parameter observation failed";
                throw error;
            }finally{
                if(retain){observations.push(record);persistObservation(record,observations.length-1);}
            }
        }
        function node(id,snapshot){var found=snapshot.nodes.filter(function(row){return row.id===id;});if(found.length!==1)fail("Exact namespace object absent");return found[0];}
        function pair(snapshot,final){
            var parameterId=guid(parameter,"GameParameter"),presetId=guid(preset,"ParameterPreset");
            if(parameterId===presetId||guid(parameter.presetOwner,"ParameterPreset")!==presetId||
                    guid(preset.parameter,"GameParameter")!==parameterId)fail("Returned parameter pair ownership differs");
            var expectedDefinitions=before.definitions.map(function(row){return row.id;});
            if(expectedDefinitions.indexOf(parameterId)>=0||before.nodes.some(function(row){return row.id===presetId||row.id===parameterId;})||
                    before.definitions.some(function(row){return row.id===presetId;}))fail("SDK returned an existing parameter identity");
            if(snapshot.nodes.length!==before.nodes.length+1||snapshot.definitions.length!==before.definitions.length+1)
                fail("Unexpected parameter SDK object allocation/removal");
            before.nodes.forEach(function(row){if(!same(row,node(row.id,snapshot)))fail("Existing parameter namespace changed");});
            before.definitions.forEach(function(row){
                var matches=snapshot.definitions.filter(function(current){return row.id===current.id;});
                if(matches.length!==1||!same(row,matches[0]))fail("Existing physical parameter definition changed");
            });
            var created=node(presetId,snapshot);
            if(created.entity!=="ParameterPreset"||created.parameter_id!==parameterId||created.name!==intent.name)
                fail("Created parameter pair differs from intent");
            var desired=intent.definition,actual=created.definition;
            if(actual.parameter_type!==desired.parameter_type||actual.minimum!==desired.minimum||actual.maximum!==desired.maximum||
                    !same(actual.enumeration_labels,desired.enumeration_labels))fail("SDK parameter definition differs from request");
            if(final&&(created.parent_id!==intent.parent_ref||created.path!==intent.parameter_path||!same(actual,desired)))
                fail("Final exact parameter definition/path differs");
            return created;
        }
        function mutate(name,data,call){
            phase=name;check();persist("before_mutation",data);check();
            var immediate=observe();
            if(!same(immediate,latest))fail("Parameter state changed immediately before SDK mutation");
            if(parameter&&preset)pair(immediate,false);
            observe(immediate);
            started=true;call();persist("after_mutation",data);check();
        }
        function report(ok,error){
            // These are exclusively owned JSON records already cloned/validated at
            // capture. Do not reserialize the entire history under one RECORD's
            // limit and thereby lose all evidence after an SDK write. The original
            // host still owes bounded durable/chunked report publication; this is
            // not a directly dispatched wire method.
            return {ok:ok,phase:phase,error:error,contract_sha256:contract.contract_sha256,
                journal:journal,observations:observations,created:parameter&&preset?[
                    {id:guid(parameter,"GameParameter"),entity:"GameParameter"},{id:guid(preset,"ParameterPreset"),entity:"ParameterPreset"}]:[],
                returned_identity:returned,
                observation_persistence:{complete:!persistenceFailed&&persistedObservations===observations.length,
                    captured:observations.length,acknowledged:persistedObservations,acknowledgement_failed:persistenceFailed},
                writes_may_have_applied:started,state_uncertain:started&&!ok,namespace_state_verified:ok,
                rollback_performed:false,rollback_authorized:false,complete_physical_sdk_closure:false,
                wire_dispatch_qualified:false,metadata_delta_qualified:false,authoring_authorized:false,native_qualified:false,release_authorized:false};
        }
        contract=clone(suppliedContract);intent=contract.intent;baseline=contract.baseline;
        if(!host||typeof host.requirePermission!=="function"||
                (deferred?typeof host.verifyReceipt!=="function":typeof host.persist!=="function")||
                contract.schema!=="private_parameter_definition_creation_contract_v1"||
                !/^[0-9a-f]{64}$/.test(contract.contract_sha256)||!intent||!baseline||
                ["UserContinuous","UserDiscrete","UserEnumeration"].indexOf(intent.definition.parameter_type)<0)
            fail("Validated private parameter contract and original permission/journal host required");
        if(deferred)return session();
        function session(){
            var cursor=0,state="new",pending=null,sessionFailed=false,finished=false,busy=false;
            var parent=null,definition=null,failureResult=null,acceptedReceipts=[];
            function failed(error){
                sessionFailed=true;
                var message=error&&typeof error.message==="string"?error.message:"Parameter session failed",failedPhase=phase;
                try{phase="failure_observation";observe();}catch(observationError){
                    observations.push({phase:phase,problem:observationError&&typeof observationError.message==="string"?
                        observationError.message:"Observation unavailable"});
                }
                phase=failedPhase;
                try{persist("failure",{phase:failedPhase,error:message});}catch(persistError){persistenceFailed=true;}
                try{failureResult=report(false,message);}catch(reportError){parameter=null;preset=null;failureResult=report(false,message);}
                state="failed";
            }
            function run(call){return function(){
                if(sessionFailed||finished)fail("Parameter session is terminal; replay forbidden");
                if(busy){sessionFailed=true;deferredFault=true;fail("Parameter session cannot reenter");}
                busy=true;
                try{var value=call.apply(null,arguments);if(sessionFailed)fail("Parameter session failed during callback");return value;}
                catch(error){failed(error);throw error;}finally{busy=false;}
            };}
            function drained(){if(ackCursor!==journal.length)fail("Every original parameter record needs a verified ACK");}
            function verifyAcknowledged(){
                drained();check();
                // ACK is not a cache of receipt validity. A deleted/changed durable
                // record must revoke continuation, even if accepted earlier.
                try{
                    for(var i=0;i<ackCursor;i++){
                        if(receiptMethod.call(host,contract,clone(journal[i]),clone(acceptedReceipts[i]),"write_boundary")!==true)
                            fail("Original parameter receipt changed after ACK");
                        check();
                    }
                }catch(error){persistenceFailed=true;throw error;}
            }
            function initialize(){
                phase="preflight";check();project=studio.project;workspace=project.workspace;model=project.model;
                add=workspace.addGameParameter;lookup=project.lookup;censusMethod=model.GameParameter.findInstances;
                if(typeof add!=="function"||typeof lookup!=="function"||typeof censusMethod!=="function")fail("Fixed parameter APIs unavailable");
                pinRecovery();
                before=observe();latest=before;
                if(!same(before.nodes,baseline.nodes))fail("Live parameter namespace CAS changed");
                parent=lookup.call(project,intent.parent_ref);var parentNode=node(intent.parent_ref,before);
                if(guid(parent)!==intent.parent_ref||["MasterParameterPresetFolder","ParameterPresetFolder"].indexOf(parent.entity)<0||
                        parentNode.path!==intent.parent_path||before.nodes.some(function(row){return row.path.toLowerCase()===intent.parameter_path.toLowerCase();}))
                    fail("Exact parent/absent parameter target required");
                var kind=intent.definition.parameter_type,names={UserContinuous:"User",UserDiscrete:"UserDiscrete",UserEnumeration:"UserEnumeration"};
                var expected={UserContinuous:0,UserDiscrete:1,UserEnumeration:2},type=project.parameterType[names[kind]];
                if(type!==expected[kind]||intent.sdk_parameter_type!==names[kind])fail("Fixed SDK parameter enum differs");
                definition={name:intent.name,type:type,min:intent.definition.minimum,max:intent.definition.maximum};
                if(kind==="UserEnumeration")definition.enumerationLabels=clone(intent.definition.enumeration_labels);
                persist("baseline",{snapshot:before});cursor=1;state="observed";
            }
            function action(name,data,call,verify){
                phase=name;check();observe(latest);
                persist("before_mutation",data);var immediate=observe();
                if(!same(immediate,latest))fail("Parameter state changed immediately before prepared mutation");
                if(parameter&&preset)pair(immediate,false);
                pending={name:name,data:data,call:call,verify:verify,expected:immediate};state="prepared";
            }
            function snapshot(){return {state:state,phase:phase,pending_records:journal.length-ackCursor,
                next_sequence:ackCursor,prepared:pending!==null,writes_may_have_applied:started,
                state_uncertain:started&&!finished,authoring_authorized:false,native_qualified:false,release_authorized:false};}
            var api={inspect:function(){return failureResult||snapshot();}};
            api.prepare=run(function(){
                drained();check();
                if(state==="prepared"||state==="final_pending")fail("Prepared parameter stage cannot be replaced");
                if(cursor===0){initialize();return snapshot();}
                observe(latest);if(parameter&&preset)pair(latest,false);
                while(cursor<=4){
                    if(cursor===1){
                        action("add_parameter",{definition:definition},function(){
                            parameter=add.call(workspace,clone(definition));returned={return_received:true,id:null,entity:null,is_valid:null};
                            if(parameter){
                                if(typeof parameter.id==="string")returned.id=parameter.id;
                                if(typeof parameter.entity==="string")returned.entity=parameter.entity;
                                if(typeof parameter.isValid==="boolean")returned.is_valid=parameter.isValid;
                            }
                        },function(){guid(parameter,"GameParameter");preset=parameter.presetOwner;guid(preset,"ParameterPreset");});
                        return snapshot();
                    }
                    if(cursor===2&&guid(preset.folder)!==intent.parent_ref){
                        action("place_preset",{id:guid(preset),field:"folder",before:guid(preset.folder),after:intent.parent_ref},
                            function(){preset.folder=parent;},function(){if(preset.folder!==parent)fail("Preset placement setter did not apply");});return snapshot();
                    }
                    if(cursor===3&&parameter.initialValue!==intent.definition.initial_value){
                        action("initial_value",{id:guid(parameter),field:"initialValue",before:parameter.initialValue,after:intent.definition.initial_value},
                            function(){parameter.initialValue=intent.definition.initial_value;},
                            function(){if(parameter.initialValue!==intent.definition.initial_value)fail("Parameter initial value setter did not apply");});return snapshot();
                    }
                    if(cursor===4&&parameter.isGlobal!==intent.definition.is_global){
                        action("is_global",{id:guid(parameter),field:"isGlobal",before:parameter.isGlobal,after:intent.definition.is_global},
                            function(){parameter.isGlobal=intent.definition.is_global;},
                            function(){if(parameter.isGlobal!==intent.definition.is_global)fail("Parameter global setter did not apply");});return snapshot();
                    }
                    cursor++;
                }
                phase="final_census";latest=observe();pair(latest,true);check();
                var verified={snapshot:latest};
                if(recoveryEnabled){recoverySeal=recoveryState();verified.recovery_state=recoverySeal;}
                persist("namespace_verified",verified);state="final_pending";return snapshot();
            });
            api.nextRecord=run(function(){check();return ackCursor<journal.length?clone(journal[ackCursor]):null;});
            api.acknowledge=run(function(receipt){
                if(ackCursor>=journal.length)fail("No pending original parameter ACK");
                check();var record=journal[ackCursor],proof=clone(receipt);
                try{
                    if(receiptMethod.call(host,contract,clone(record),clone(proof),"accept")!==true)fail("Original durable parameter receipt refused");
                    check();if(sessionFailed)fail("Parameter receipt callback reentered session");
                }catch(error){persistenceFailed=true;throw error;}
                if(record.kind==="observation_end")persistedObservations++;
                acceptedReceipts.push(proof);
                ackCursor++;return {accepted:true,sequence:record.sequence};
            });
            api.writePrepared=run(function(){
                drained();if(state!=="prepared"||pending===null)fail("One original prepared parameter write required");
                var selected=pending;pending=null;phase=selected.name;verifyAcknowledged();observe(selected.expected);
                if(parameter&&preset)pair(selected.expected,false);
                // Invalidate before entering SDK: thrown calls can never replay.
                state="writing";started=true;selected.call();persist("after_mutation",selected.data);check();selected.verify();
                if(cursor===1)phase="birth_census";
                latest=observe();pair(latest,false);cursor++;state="observed";return snapshot();
            });
            api.finish=run(function(){
                drained();if(state!=="final_pending"||pending!==null)fail("Complete final parameter ACKs required");
                phase="final_census";verifyAcknowledged();observe(latest);pair(latest,true);check();
                if(recoveryEnabled&&!same(recoveryState(),recoverySeal))fail("Recovery seal changed after final ACK");
                finished=true;state="complete";return report(true,null);
            });
            api.createOwnedRecovery=function(){
                // No JSON/GUID ownership adoption and no retry after a failed open.
                if(!recoveryEnabled||!finished||sessionFailed||busy||recoveryTaken||!recoverySeal)
                    fail("One successful original creation session with recovery enabled required");
                recoveryTaken=true;phase="recovery_open";verifyAcknowledged();recoveryIdentity();
                if(!same(recoveryState(),recoverySeal)||lookup.call(project,parameter.id)!==parameter||
                        lookup.call(project,preset.id)!==preset)fail("Original recovery seal/reference changed");
                return recoveryFactory({project:project,contract:clone(contract),preset:preset,parameter:parameter,
                    parentId:intent.parent_ref,seal:clone(recoverySeal),copy:clone,same:same,
                    verify:function(){verifyAcknowledged();recoveryIdentity();},readState:recoveryState},host);
            };
            api.abort=run(function(reason){
                if(typeof reason!=="string"||!reason||reason.length>2048)fail("Bounded parameter abort reason required");
                fail("Original host stopped parameter session: "+reason);
            });
            return api;
        }
        return {execute:function(){
            if(used)fail("Parameter creation runtime is single use; SDK retry forbidden");used=true;
            try{
                phase="preflight";check();project=studio.project;workspace=project.workspace;model=project.model;
                add=workspace.addGameParameter;lookup=project.lookup;censusMethod=model.GameParameter.findInstances;
                if(typeof add!=="function"||typeof lookup!=="function"||typeof censusMethod!=="function")fail("Fixed parameter APIs unavailable");
                before=observe();latest=before;
                if(!same(before.nodes,baseline.nodes))fail("Live parameter namespace CAS changed");
                var parent=lookup.call(project,intent.parent_ref),parentNode=node(intent.parent_ref,before);
                if(guid(parent)!==intent.parent_ref||["MasterParameterPresetFolder","ParameterPresetFolder"].indexOf(parent.entity)<0||
                        parentNode.path!==intent.parent_path||before.nodes.some(function(row){return row.path.toLowerCase()===intent.parameter_path.toLowerCase();}))
                    fail("Exact parent/absent parameter target required");
                var kind=intent.definition.parameter_type,names={UserContinuous:"User",UserDiscrete:"UserDiscrete",UserEnumeration:"UserEnumeration"};
                var expected={UserContinuous:0,UserDiscrete:1,UserEnumeration:2},type=project.parameterType[names[kind]];
                if(type!==expected[kind]||intent.sdk_parameter_type!==names[kind])fail("Fixed SDK parameter enum differs");
                var definition={name:intent.name,type:type,min:intent.definition.minimum,max:intent.definition.maximum};
                if(kind==="UserEnumeration")definition.enumerationLabels=clone(intent.definition.enumeration_labels);
                persist("baseline",{snapshot:before});
                mutate("add_parameter",{definition:definition},function(){
                    parameter=add.call(workspace,clone(definition));returned={return_received:true,id:null,entity:null,is_valid:null};
                    if(parameter){
                        // Record primitives even when a later validity/owner check
                        // fails; never stringify/coerce a foreign SDK return.
                        if(typeof parameter.id==="string")returned.id=parameter.id;
                        if(typeof parameter.entity==="string")returned.entity=parameter.entity;
                        if(typeof parameter.isValid==="boolean")returned.is_valid=parameter.isValid;
                    }
                });
                guid(parameter,"GameParameter");preset=parameter.presetOwner;guid(preset,"ParameterPreset");
                phase="birth_census";latest=observe();pair(latest,false);
                // All setters target ONLY the pair just returned and independently
                // found absent from the full before parameter identity census.
                if(guid(preset.folder)!==intent.parent_ref){
                    mutate("place_preset",{id:guid(preset),field:"folder",before:guid(preset.folder),after:intent.parent_ref},function(){preset.folder=parent;});
                    latest=observe();pair(latest,false);
                }
                if(parameter.initialValue!==intent.definition.initial_value){
                    mutate("initial_value",{id:guid(parameter),field:"initialValue",before:parameter.initialValue,after:intent.definition.initial_value},
                        function(){parameter.initialValue=intent.definition.initial_value;});latest=observe();pair(latest,false);
                }
                if(parameter.isGlobal!==intent.definition.is_global){
                    mutate("is_global",{id:guid(parameter),field:"isGlobal",before:parameter.isGlobal,after:intent.definition.is_global},
                        function(){parameter.isGlobal=intent.definition.is_global;});latest=observe();pair(latest,false);
                }
                phase="final_census";latest=observe();pair(latest,true);check();
                persist("namespace_verified",{snapshot:latest});observe(latest);check();return report(true,null);
            }catch(error){
                var message=error&&typeof error.message==="string"?error.message:"Parameter SDK execution failed";
                var failedPhase=phase;
                try{phase="failure_observation";latest=observe();}catch(observationError){
                    observations.push({phase:phase,problem:observationError&&typeof observationError.message==="string"?observationError.message:"Observation unavailable"});
                }
                phase=failedPhase;var result;
                // Invalid/stale returned objects must not hide the original error.
                try{result=report(false,message);}catch(reportError){parameter=null;preset=null;result=report(false,message);}
                try{persist("failure",{error:message,phase:failedPhase});result.journal=journal;}catch(persistError){
                    result.journal=journal;result.persistence_problem="Final durable journal acknowledgement unavailable";
                }
                result.observation_persistence={complete:!persistenceFailed&&persistedObservations===observations.length,
                    captured:observations.length,acknowledged:persistedObservations,acknowledgement_failed:persistenceFailed};
                return result;
            }
        }};
    }
    // END EMBEDDED parameter_definition_runtime.js
    // BEGIN EMBEDDED parameter_definition_rpc.js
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
    // END EMBEDDED parameter_definition_rpc.js
    // BEGIN EMBEDDED json_report_store.js
    /* Fixed JSON report store. No Studio calls, eval, IO or dispatch. A report is
     * data, not permission or native completion proof. UTF-8 chunks keep aggregate
     * evidence out of the bounded Script Server envelope; nothing is truncated. */
    function createJsonReportStore(value) {
        var CHUNK=65536,LIMIT=64*1024*1024,parts=[],hex="",size=0,discarded=false;
        // Validate before stringify: never invoke accessors/toJSON, omit hidden or
        // symbolic evidence, coerce nonfinite values, or replace invalid Unicode.
        var work=0,characters=0,active=[];
        function string(s){
            characters+=s.length;if(characters>LIMIT)throw Error('Full report exceeds character budget');
            for(var i=0;i<s.length;i++){var c=s.charCodeAt(i);
                if(c>=0xd800 && c<=0xdbff){var lo=s.charCodeAt(++i);
                    if(!(lo>=0xdc00 && lo<=0xdfff))throw Error('Unpaired report surrogate');}
                else if(c>=0xdc00 && c<=0xdfff)throw Error('Unpaired report surrogate');
            }
        }
        function check(v,depth){
            // A fixed actor can retain ten separately bounded 500k-value states,
            // a diagnostic state and independently bounded native error fields.
            // Aggregate capacity must not be smaller than valid constituent reports.
            if(++work>16000000 || depth>100)throw Error('Full report traversal budget exceeded');
            if(v===null || typeof v==='boolean')return;
            if(typeof v==='string'){string(v);return;}
            if(typeof v==='number'){
                if(!isFinite(v) || (v===0 && 1/v===-Infinity))throw Error('Lossy JSON report number');return;}
            if(!v || typeof v!=='object' || active.indexOf(v)!==-1)throw Error('Non-JSON/cyclic report data');
            if(typeof Object.getOwnPropertySymbols==='function' && Object.getOwnPropertySymbols(v).length)
                throw Error('Symbol report evidence');
            var array=Array.isArray(v),proto=Object.getPrototypeOf(v),keys=Object.getOwnPropertyNames(v);
            if(array){
                if(proto!==Array.prototype || v.length>2000000 || keys.length!==v.length+1 || Object.keys(v).length!==v.length)
                    throw Error('Non-dense/extra report array data');
                keys=[];for(var index=0;index<v.length;index++){
                    if(!Object.prototype.hasOwnProperty.call(v,String(index)))throw Error('Sparse report array');
                    keys.push(String(index));}
            }else if(proto!==Object.prototype && proto!==null)throw Error('Non-plain report data');
            active.push(v);
            keys.forEach(function(k){var d=Object.getOwnPropertyDescriptor(v,k);
                if(!d.enumerable || !Object.prototype.hasOwnProperty.call(d,'value'))throw Error('Accessor/hidden report evidence');
                string(k);check(d.value,depth+1);
            });active.pop();
        }
        if(!value || typeof value!=="object" || Array.isArray(value))
            throw Error("Report must be a JSON object");
        check(value,0);var text=JSON.stringify(value);
        var h=[0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19];
        var k=[0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
            0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
            0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
            0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
            0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
            0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
            0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
            0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2];
        var block=[];
        function rr(x,n){return (x>>>n)|(x<<(32-n));}
        function hashByte(v){
            block.push(v);if(block.length!==64)return;
            var w=[],j,x,y,a=h[0],b=h[1],c=h[2],d=h[3],e=h[4],f=h[5],g=h[6],q=h[7];
            for(j=0;j<16;j++)w[j]=(block[4*j]<<24)|(block[4*j+1]<<16)|(block[4*j+2]<<8)|block[4*j+3];
            for(j=16;j<64;j++){x=w[j-15];y=w[j-2];w[j]=(w[j-16]+(rr(x,7)^rr(x,18)^(x>>>3))+w[j-7]+(rr(y,17)^rr(y,19)^(y>>>10)))>>>0;}
            for(j=0;j<64;j++){
                x=(q+(rr(e,6)^rr(e,11)^rr(e,25))+((e&f)^((~e)&g))+k[j]+w[j])>>>0;
                y=((rr(a,2)^rr(a,13)^rr(a,22))+((a&b)^(a&c)^(b&c)))>>>0;
                q=g;g=f;f=e;e=(d+x)>>>0;d=c;c=b;b=a;a=(x+y)>>>0;
            }
            var words=[a,b,c,d,e,f,g,q];for(j=0;j<8;j++)h[j]=(h[j]+words[j])>>>0;block=[];
        }
        function byte(v){
            if(++size>LIMIT)throw Error("Full report exceeds byte budget; never truncate");
            hashByte(v);hex+=("0"+v.toString(16)).slice(-2);
            if(size%CHUNK===0){parts.push(hex);hex="";}
        }
        for(var i=0;i<text.length;i++){
            var v=text.charCodeAt(i);
            if(v>=0xd800 && v<=0xdbff){
                var lo=text.charCodeAt(++i);
                if(!(lo>=0xdc00 && lo<=0xdfff))throw Error("Report has unpaired surrogate; no replacement decoding");
                v=0x10000+((v-0xd800)<<10)+(lo-0xdc00);
                byte(0xf0|(v>>>18));byte(0x80|((v>>>12)&63));byte(0x80|((v>>>6)&63));byte(0x80|(v&63));
            }else if(v>=0xdc00 && v<=0xdfff)throw Error("Report has unpaired surrogate; no replacement decoding");
            else if(v<128)byte(v);
            else if(v<2048){byte(0xc0|(v>>>6));byte(0x80|(v&63));}
            else{byte(0xe0|(v>>>12));byte(0x80|((v>>>6)&63));byte(0x80|(v&63));}
        }
        if(hex)parts.push(hex);
        var bitLength=size*8;hashByte(128);while(block.length!==56)hashByte(0);
        [0,0,0,0,(bitLength>>>24)&255,(bitLength>>>16)&255,(bitLength>>>8)&255,bitLength&255].forEach(hashByte);
        var digest=h.map(function(v){return ("00000000"+v.toString(16)).slice(-8);}).join("");text=null;
        return {
            manifest:function(){return {bytes:size,sha256:digest,chunk_bytes:CHUNK};},
            read:function(offset){
                if(discarded || typeof offset!=="number" || !isFinite(offset) || offset%CHUNK!==0 || offset<0 || offset>=size)
                    throw Error("Invalid report chunk offset");
                return {offset:offset,hex:parts[offset/CHUNK],bytes:size,sha256:digest};
            },
            discard:function(){parts=[];discarded=true;}
        };
    }
    // END EMBEDDED json_report_store.js
    // BEGIN EMBEDDED parameter_object_read.js
    /* Fixed private parameter descriptor reader. Never a writer or ownership grant. */
    function readParameterObjects(expected,claims) {
        return readParameterDescriptorProfile(expected,claims,"pair");
    }
    function readParameterState(expected) {
        return readParameterDescriptorProfile(expected,null,"state");
    }
    function readMetadataObjects(expected,claims) {
        return readParameterDescriptorProfile(expected,claims,"metadata");
    }
    function readParameterDescriptorProfile(expected,claims,profile) {
        "use strict";
        var LIMIT=2*1024*1024-8192,GUID=/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/i;
        var project=null,models=null,lookup=null,build=null,textSize=0,documentSize=0,literalVisits=0;
        var result={schema:1,complete:false,truncated:false,problems:[],passes:[],objects:[],
            identities:[],unavailable_defaults:[],default_metadata_complete:false,
            writes_performed:false,authoring_authorized:false,native_qualified:false,
            release_authorized:false,write_hash:null};
        var metadata=profile==="metadata",state=profile==="state",pins=Object.create(null),types=state?
            ["GameParameter","MasterParameterPresetFolder","ParameterPreset","ParameterPresetFolder"]:["GameParameter","ParameterPreset"];
        if(state)result.coverage=types.slice();
        function fail(message,budget){var error=Error(message);error.budget=budget===true;throw error;}
        function id(object){
            if(!object||typeof object.id!=="string"||!GUID.test(object.id)||typeof object.entity!=="string"||object.isValid!==true)
                fail("Live canonical parameter object identity unavailable");
            return {id:object.id.toLowerCase(),entity:object.entity,isValid:true};
        }
        function same(a,b){return JSON.stringify(a)===JSON.stringify(b);}
        function byteSize(text){var size=0;for(var i=0;i<text.length;i++){
            var c=text.charCodeAt(i);if(c>=0xd800&&c<=0xdbff){i++;size+=4;}else size+=c<128?1:c<2048?2:3;
            if(size>LIMIT)return size;}return size;}
        function identity(){
            if(studio.project!==project||project.model!==models||project.lookup!==lookup||typeof lookup!=="function")
                fail("Original parameter SDK API replaced");
            var workspace=id(project.workspace),version=studio.version;
            if(!version)fail("Studio version unavailable");
            var numbers=[version.productVersion,version.majorVersion,version.minorVersion,version.buildNumber];
            numbers.forEach(function(value){if(typeof value!=="number"||!isFinite(value)||value<0||Math.floor(value)!==value)
                fail("Known finite Studio version/build required");});
            if(project.filePath!==expected.project_path||workspace.id!==expected.workspace_id||workspace.entity!=="Workspace"||
                    numbers.slice(0,3).join(".")!==expected.studio_version)fail("Parameter project/workspace/version changed");
            if(build!==null&&build!==numbers[3])fail("Studio build changed");build=numbers[3];
            types.forEach(function(name){var pin=pins[name];if(pin&&(models[name]!==pin.model||pin.model.document!==pin.document||state&&pin.model.findInstances!==pin.find))
                fail("Parameter model document API replaced");});
            result.identities.push({project_path:project.filePath,workspace_id:workspace.id,
                studio_version:expected.studio_version,build:build});
            if(result.identities.length>4096)fail("Parameter identity budget exceeded",true);
        }
        function checked(object){identity();var first=id(object),other=id(lookup.call(project,first.id));identity();
            if(!same(first,id(object))||!same(first,other))fail("Parameter lookup/wrapper identity differs");return first;}
        function literal(value,name){
            if(metadata&&++literalVisits>20000)fail("Metadata property traversal budget exceeded",true);
            if(Array.isArray(value)){
                if(!metadata&&name!=="enumerationLabels"||value.length>10000)fail("Unknown/over-budget parameter array",true);
                return value.map(function(label){
                    if(!metadata&&typeof label!=="string"||metadata&&label!==null&&typeof label==="object")fail("Flat literal SDK property array required");
                    return literal(label,"");});
            }
            if(typeof value==="string"){
                textSize+=value.length;
                if(value.length>65536||textSize>524288)fail("Parameter property text budget exceeded",true);
                for(var i=0;i<value.length;i++){
                    var c=value.charCodeAt(i);
                    if(c>=0xd800&&c<=0xdbff){var next=value.charCodeAt(++i);if(!(next>=0xdc00&&next<=0xdfff))fail("Unpaired parameter surrogate");}
                    else if(c>=0xdc00&&c<=0xdfff)fail("Unpaired parameter surrogate");
                }
                return value;
            }
            if(value===null||typeof value==="boolean")return value;
            if(typeof value==="number"&&isFinite(value)&&!(value===0&&1/value===-Infinity))return value;
            fail("Unknown/nonfinite parameter property; no default inference");
        }
        function keys(map){
            var names=[];
            for(var name in map){
                if(name==="parent"||name==="dump"||name==="toString")continue;
                if(!name||name.length>256||["__proto__","constructor","prototype"].indexOf(name)>=0)fail("Reserved parameter descriptor name");
                names.push(name);if(names.length>128)fail("Parameter descriptor map budget exceeded",true);
            }
            return names.sort();
        }
        function host(map,object){if(!map||typeof map!=="object"||!same(checked(map.parent),checked(object)))
                fail("Parameter metadata map host differs");}
        function properties(object,row){
            var map=object.properties;host(map,object);var names=keys(map);
            var required=metadata||row.entity==="MasterParameterPresetFolder"?[]:
                row.entity==="GameParameter"?["parameterType","minimum","maximum","initialValue","isGlobal","enumerationLabels"]:["name"];
            required.forEach(function(name){if(names.indexOf(name)<0)fail("Required parameter property missing: "+name);});
            names.forEach(function(name){
                var descriptor=map[name],record={};row.properties[name]=record;
                if(!descriptor||descriptor.name!==name||!same(checked(descriptor.parent),checked(object)))fail("Parameter descriptor host/name differs");
                identity();var type=descriptor.dataType,defaultValue=descriptor.defaultValue;
                if(typeof type!=="string"||!type)fail("Known parameter property type required");record.data_type=type;
                record.default_value_type=typeof defaultValue;
                if(defaultValue===undefined)result.unavailable_defaults.push({pass:result.passes.length-1,id:row.id,property:name});
                else record.default_value=literal(defaultValue,name);
                var value=descriptor.value,direct=object[name];
                if(name==="enumerationLabels"&&value===undefined&&direct===undefined&&
                        (object.parameterType===0||object.parameterType===1)){
                    record.value_type="undefined";record.direct_type="undefined";
                }else{
                    record.value=literal(value,name);record.direct=literal(direct,name);
                    if(!same(record.value,record.direct))fail("Parameter direct/property value differs");
                }
                identity();
            });
            if(!same(names,keys(map)))fail("Parameter property map changed during read");host(map,object);
        }
        function destinations(values){
            if(!values||typeof values==="string"||typeof values.length!=="number"||values.length<0||
                    Math.floor(values.length)!==values.length||values.length>10000)fail("Complete bounded parameter destinations required",true);
            var rows=[],seen={};
            for(var i=0;i<values.length;i++){var row=checked(values[i]);if(seen[row.id])fail("Duplicate parameter destination");seen[row.id]=true;rows.push(row);}
            return rows;
        }
        function relationships(object,row){
            var map=object.relationships;host(map,object);var names=keys(map);
            var required=metadata?[]:row.entity==="ParameterPreset"?["folder","parameter"]:row.entity==="GameParameter"?["presetOwner"]:
                row.entity==="ParameterPresetFolder"?["folder","items"]:["items"];
            required.forEach(function(name){if(names.indexOf(name)<0)fail("Required parameter relationship missing: "+name);});
            names.forEach(function(name){
                var link=map[name],record={};row.relationships[name]=record;
                if(!link||["ToOne","ToMany"].indexOf(link.cardinality)<0)fail("Unknown parameter relationship cardinality");
                record.cardinality=link.cardinality;record.destinations=destinations(link.destinations);
                if(record.cardinality==="ToOne"){
                    var direct=object[name];record.direct=direct===null?null:checked(direct);
                    if(record.destinations.length>1||!same(record.direct,record.destinations.length?record.destinations[0]:null))
                        fail("Parameter ToOne/direct mismatch");
                }else{
                    if(typeof link.isOrdered!=="boolean")fail("Known parameter relationship ordering required");
                    record.ordered=link.isOrdered;record.direct=destinations(object[name]);
                    if(!record.ordered){var order=function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;};record.destinations.sort(order);record.direct.sort(order);}
                    if(!same(record.direct,record.destinations))fail("Parameter ToMany/direct mismatch");
                }
            });
            if(!same(names,keys(map)))fail("Parameter relationship map changed during read");host(map,object);
        }
        try{
            if(profile!=="pair"&&!state&&!metadata)fail("Unknown fixed parameter read profile");
            if(!expected||!state&&(!Array.isArray(claims)||(metadata?(claims.length<1||claims.length>10000):claims.length!==2)))
                fail("Exact parameter identity and bounded recorded object claims required");
            if(metadata){
                types=[];
                claims.forEach(function(claim){
                    if(!claim||typeof claim.entity!=="string"||!(/^[A-Za-z][A-Za-z0-9_]{0,127}$/).test(claim.entity)||
                            ["constructor","prototype","__proto__"].indexOf(claim.entity)>=0)fail("Exact literal Metadata class required");
                    if(types.indexOf(claim.entity)<0)types.push(claim.entity);
                });types.sort();result.coverage=types.slice();result.profile="metadata_objects_v1";
            }
            if(typeof studio!=="object"||!studio||!studio.project)fail("Parameter Studio project unavailable");
            project=studio.project;models=project.model;lookup=project.lookup;
            identity();var roles=Object.create(null),ids=Object.create(null);
            (state?[]:claims).forEach(function(claim){
                if(!claim||Object.keys(claim).sort().join(",")!=="entity,id"||types.indexOf(claim.entity)<0||!metadata&&roles[claim.entity]||typeof claim.id!=="string"||!GUID.test(claim.id)||ids[claim.id.toLowerCase()])
                    fail("Exact distinct parameter creation roles required");
                if(metadata){if(!roles[claim.entity])roles[claim.entity]=[];roles[claim.entity].push(claim.id.toLowerCase());}
                else roles[claim.entity]=claim.id.toLowerCase();ids[claim.id.toLowerCase()]=true;
            });
            types.forEach(function(name){var model=models[name];if(!model||typeof model.document!=="function"||state&&typeof model.findInstances!=="function")fail("Parameter model document/census unavailable");
                pins[name]={model:model,document:model.document,find:state?model.findInstances:null};});
            for(var pass=0;pass<(state||metadata?3:2);pass++){
                var current={documents:{},objects:[]};result.passes.push(current);
                types.forEach(function(name){
                    identity();var text=pins[name].document.call(pins[name].model);identity();
                    if(typeof text!=="string"||!text||text.length>65536)fail("Bounded complete parameter type document required",true);
                    if(metadata){documentSize+=text.length;if(documentSize>524288)fail("Metadata document budget exceeded",true);}
                    current.documents[name]=text;
                    var values=state?pins[name].find.call(pins[name].model,{includeDerivedTypes:false}):metadata?
                        roles[name].map(function(ref){return lookup.call(project,ref);}):[lookup.call(project,roles[name])];
                    if(!values||typeof values.length!=="number"||values.length<0||Math.floor(values.length)!==values.length||
                            values.length+current.objects.length>10000)fail("Bounded complete parameter class census required",true);
                    for(var index=0;index<values.length;index++){
                        var object=values[index],facts=checked(object);
                        if(facts.entity!==name||!state&&(metadata?roles[name].indexOf(facts.id)<0:facts.id!==roles[name]))fail("Recorded parameter SDK type/GUID differs");
                        if(current.objects.some(function(row){return row.id===facts.id;}))fail("Duplicate parameter class census GUID");
                        var row={id:facts.id,entity:name,isValid:true,properties:{},relationships:{}};current.objects.push(row);
                        properties(object,row);relationships(object,row);identity();
                        if(!same(checked(object),facts))fail("Parameter object changed during metadata read");
                    }
                });
                current.objects.sort(function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;});
            }
            identity();
            if(!same(result.passes[0],result.passes[1]))fail("Parameter descriptors/documents changed between observations");
            if((state||metadata)&&!same(result.passes[1],result.passes[2]))fail("Parameter class census changed during terminal reread");
            result.unavailable_defaults.sort(function(a,b){return a.pass-b.pass||(a.id<b.id?-1:a.id>b.id?1:a.property<b.property?-1:a.property>b.property?1:0);});
            result.objects=result.passes[result.passes.length-1].objects;result.default_metadata_complete=result.unavailable_defaults.length===0;
            if(byteSize(JSON.stringify(result))>LIMIT)fail("Parameter observation output budget exceeded",true);
            result.complete=true;
        }catch(error){
            result.objects=[];result.complete=false;result.truncated=!!error&&error.budget===true;
            result.problems.push(error&&typeof error.message==="string"?error.message:"Parameter descriptor read failed");
        }
        return result;
    }
    // END EMBEDDED parameter_object_read.js
    // BEGIN EMBEDDED parameter_owned_recovery.js
    /* Private original-session recovery. Never registered as an MCP/Bridge method.
     * Only the fixed creator supplies raw SDK references and its acknowledged seal.
     * The trusted host still owes Token/lease/source, full external consumers and
     * Metadata fences. A successful local cleanup is NOT authoring qualification.
     */
    function createParameterOwnedRecovery(owner, host) {
        "use strict";
        var project=owner.project,workspace=project.workspace,model=project.model;
        var lookup=project.lookup,remove=project.deleteObject,read=readParameterState;
        var permission=host.requireRecoveryPermission,scope=host.verifyRecoveryScope,receipt=host.verifyRecoveryReceipt;
        var journal=[],proofs=[],ack=0,pending=null,busy=false,failed=false,finished=false,finalPrepared=false;
        var phase="recovery_preflight",error=null,wrote=false,uncertain=false,deleted=[],expected=copy(owner.seal);
        var pins=[],types=["GameParameter","MasterParameterPresetFolder","ParameterPreset","ParameterPresetFolder"];
        function fail(message){throw Error(message);}
        function copy(value){return owner.copy(value);}
        function equal(a,b){return owner.same(a,b);}
        if(typeof permission!=="function"||typeof scope!=="function"||typeof receipt!=="function"||typeof remove!=="function")
            fail("Original recovery permission, scope, receipt and SDK APIs required");
        types.forEach(function(name){var type=model[name];pins.push({name:name,type:type,find:type.findInstances,document:type.document});});
        function apiIdentity(){
            if(studio.project!==project||project.workspace!==workspace||project.model!==model||project.lookup!==lookup||
                    project.deleteObject!==remove||readParameterState!==read||host.requireRecoveryPermission!==permission||
                    host.verifyRecoveryScope!==scope||host.verifyRecoveryReceipt!==receipt)
                fail("Original recovery project/host/API changed");
            pins.forEach(function(pin){if(model[pin.name]!==pin.type||pin.type.findInstances!==pin.find||pin.type.document!==pin.document)
                fail("Original recovery descriptor/census API changed");});
            if(failed)fail("Recovery callback reentered the session");
        }
        function guard(){
            apiIdentity();owner.verify();apiIdentity();
            if(permission.call(host,copy(owner.contract),phase)!==true)fail("Original recovery permission refused");
            apiIdentity();
            if(scope.call(host,copy(owner.contract),phase,copy(expected))!==true)fail("Complete external consumer/Metadata recovery scope refused");
            apiIdentity();owner.verify();apiIdentity();
            if(permission.call(host,copy(owner.contract),phase)!==true)fail("Recovery permission revoked during scope verification");
            apiIdentity();
        }
        function readCurrent(){
            apiIdentity();var value=owner.readState();apiIdentity();
            if(!equal(value,expected)){
                retain("unexpected_state",{state:value});retain("expected_state",{state:expected});
                fail("Sealed recovery state changed; user/shared/unknown data retained");
            }
            // Raw wrapper identity is deliberately stricter than GUID equality.
            // Never resolve a replacement object and adopt it for deletion.
            [owner.preset,owner.parameter].forEach(function(object){
                if(deleted.indexOf(object.id.toLowerCase())<0&&
                        (object.isValid!==true||lookup.call(project,object.id)!==object))fail("Original owned SDK reference changed");
            });
            apiIdentity();return value;
        }
        function retain(kind,data){
            if(journal.length>=32)fail("Recovery journal record budget exceeded");
            journal.push(copy({sequence:journal.length,phase:phase,kind:kind,data:data}));
        }
        function drained(){if(ack!==journal.length)fail("Every recovery record requires a durable ACK");}
        function receipts(){
            drained();
            for(var i=0;i<ack;i++){
                if(receipt.call(host,copy(owner.contract),copy(journal[i]),copy(proofs[i]),"write_boundary")!==true)
                    fail("Original recovery receipt changed after ACK");
                apiIdentity();
            }
        }
        function result(){return {ok:finished&&!failed,phase:phase,error:error,journal:copyJournal(),
            acknowledged:ack,confirmed_deleted:deleted.slice(),writes_may_have_applied:wrote,state_uncertain:uncertain,
            sealed_parameter_state_restored:finished&&!failed,metadata_restored:false,complete_physical_sdk_closure:false,
            rollback_authorized:false,authoring_authorized:false,native_qualified:false,release_authorized:false};}
        function copyJournal(){return journal.map(function(row){return copy(row);});}
        function run(call){return function(){
            if(failed||finished)fail("Recovery session is terminal; replay forbidden");
            if(busy){failed=true;error="Recovery session cannot reenter";if(wrote)uncertain=true;fail(error);}
            busy=true;
            try{return call.apply(null,arguments);}catch(caught){
                failed=true;error=caught&&typeof caught.message==="string"?caught.message:"Recovery failed";
                if(caught&&caught.recovery_observation){try{retain("incomplete_state",{state:caught.recovery_observation});}catch(ignored){}}
                // An entered SDK call with no proven readback remains uncertain.
                // Full journal stays available without running another mutation.
                try{retain("failure",{error:error,writes_may_have_applied:wrote,state_uncertain:uncertain});}catch(ignored){}
                throw caught;
            }finally{busy=false;}
        };}
        function row(id){var rows=expected.objects.filter(function(item){return item.id===id;});
            if(rows.length!==1)fail("Exactly one sealed owned descriptor required");return rows[0];}
        var presetId=owner.preset.id.toLowerCase(),parameterId=owner.parameter.id.toLowerCase();
        function checkPairLinks(){
            var allowed={ParameterPreset:{folder:owner.parentId,parameter:parameterId},GameParameter:{presetOwner:presetId}};
            [row(presetId),row(parameterId)].forEach(function(object){
                Object.keys(object.relationships).forEach(function(name){var link=object.relationships[name],target=allowed[object.entity][name];
                    if(link.destinations.length&&(target===undefined||link.cardinality!=="ToOne"||link.destinations.length!==1||
                            link.destinations[0].id!==target))fail("Owned pair has an unproved shared relationship");
                });
            });
            expected.objects.forEach(function(object){if(object.id===presetId||object.id===parameterId)return;
                Object.keys(object.relationships).forEach(function(name){var link=object.relationships[name];
                    link.destinations.forEach(function(target){if(target.id===presetId||target.id===parameterId){
                        if(object.id!==owner.parentId||name!=="items"||link.cardinality!=="ToMany"||target.id!==presetId)
                            fail("Another parameter object consumes the owned pair");
                    }});
                });
            });
        }
        function afterPreset(cascade){
            var next=copy(expected);
            next.objects=next.objects.filter(function(object){return object.id!==presetId&&(!cascade||object.id!==parameterId);});
            next.objects.forEach(function(object){
                if(object.id===owner.parentId){var link=object.relationships.items;
                    link.destinations=link.destinations.filter(function(item){return item.id!==presetId;});
                    link.direct=link.direct.filter(function(item){return item.id!==presetId;});
                }
                if(object.id===parameterId){object.relationships.presetOwner.destinations=[];object.relationships.presetOwner.direct=null;}
            });return next;
        }
        function absent(object){
            var found=lookup.call(project,object.id);
            // Only explicit null/undefined, or the SAME invalid raw tombstone.
            return found===null||found===undefined||found===object&&found.isValid===false;
        }
        var api={inspect:function(){return result();}};
        api.abort=run(function(reason){
            if(typeof reason!=="string"||!reason||reason.length>2048)fail("Bounded recovery abort reason required");
            fail("Original host stopped recovery: "+reason);
        });
        api.prepare=run(function(){
            drained();if(pending!==null||finalPrepared)fail("Prepared recovery stage cannot be replaced");
            phase=deleted.length?"delete_definition":"delete_preset";guard();receipts();readCurrent();
            if(deleted.length===0)checkPairLinks();
            var target=deleted.length===0?owner.preset:deleted.indexOf(parameterId)<0?owner.parameter:null;
            if(target===null){phase="recovery_final";retain("state_restored",{state:expected});finalPrepared=true;return {state:"final_pending"};}
            pending=target;retain("before_delete",{id:target.id.toLowerCase(),entity:target.entity,state:expected});
            return {state:"prepared",id:target.id.toLowerCase(),entity:target.entity};
        });
        api.nextRecord=run(function(){guard();return ack<journal.length?copy(journal[ack]):null;});
        api.acknowledge=run(function(proof){
            if(ack>=journal.length)fail("No original recovery record pending");guard();var value=copy(proof);
            if(receipt.call(host,copy(owner.contract),copy(journal[ack]),copy(value),"accept")!==true)
                fail("Original durable recovery receipt refused");
            apiIdentity();proofs.push(value);ack++;return {accepted:true};
        });
        api.deletePrepared=run(function(){
            drained();if(pending===null)fail("Exactly one prepared original deletion required");
            guard();receipts();guard();
            // No external callbacks after this final descriptor/reference read.
            readCurrent();var target=pending;pending=null;wrote=true;uncertain=true;
            retain("delete_entered",{id:target.id.toLowerCase(),entity:target.entity});
            var returned=remove.call(project,target);retain("delete_returned",{id:target.id.toLowerCase(),returned_true:returned===true});
            apiIdentity();if(returned!==true)fail("SDK deletion did not explicitly return true");
            if(!absent(target))fail("Deleted original object still resolves");
            var next;
            if(target===owner.preset){
                var cascade=absent(owner.parameter);next=afterPreset(cascade);
                deleted.push(presetId);if(cascade)deleted.push(parameterId);
            }else{next=copy(expected);next.objects=next.objects.filter(function(object){return object.id!==parameterId;});deleted.push(parameterId);}
            var actual=owner.readState();apiIdentity();
            retain("delete_readback",{state:actual});retain("expected_readback",{state:next});
            if(!equal(actual,next))fail("SDK deletion affected unexpected objects/properties/relationships");
            expected=next;uncertain=false;return {state:"observed",confirmed_deleted:deleted.slice()};
        });
        api.finish=run(function(){
            drained();if(pending!==null||deleted.indexOf(presetId)<0||deleted.indexOf(parameterId)<0||
                    !journal.length||journal[journal.length-1].kind!=="state_restored")fail("Complete acknowledged recovery terminal required");
            phase="recovery_final";guard();receipts();guard();readCurrent();
            if(!absent(owner.preset)||!absent(owner.parameter))fail("Original owned object reappeared");
            finished=true;return result();
        });
        return api;
    }
    // END EMBEDDED parameter_owned_recovery.js

    var FMOD_PARAMETER_DEFINITION_SOURCES={"parameter_namespace_read.js":"bebd360be556ec4e89f4445e79d04a7444beebca84586c6facca40ddcd1cbc2b","parameter_definition_runtime.js":"c7d76a0c9c6917e03cd10c09299542f0992f0fa12a3d1ff04b5ac937772a8b65","parameter_definition_rpc.js":"95d62cafb7e442f035c796d572ff8c85b12008a27f165fe01deac321a4824852","json_report_store.js":"ff5e4e5cc15cd1e498200788733a07026c57fc98ee5913c66264d25fe5ba937c","parameter_object_read.js":"0e0231a12ec6df72b5dfb590cfcd0b70ea4bb3671cb953545c08636878ba94c2","parameter_owned_recovery.js":"65bde0f7d96720582011590dd4c198bc7206f8bf772fb2c1a7d08a159d3e411e"};

    function verifyParameterDefinitionOpening(opening, contract) {
        if (!opening || typeof opening !== "object" || !contract || typeof contract !== "object")
            throw new BridgeError("E_BAD_ARGS", "Parameter definition RPC opening and contract required.");
        var pins = {
            reader_sha256: FMOD_PARAMETER_DEFINITION_SOURCES["parameter_namespace_read.js"],
            runtime_sha256: FMOD_PARAMETER_DEFINITION_SOURCES["parameter_definition_runtime.js"],
            rpc_sha256: FMOD_PARAMETER_DEFINITION_SOURCES["parameter_definition_rpc.js"],
            report_store_sha256: FMOD_PARAMETER_DEFINITION_SOURCES["json_report_store.js"]
        };
        if (Object.prototype.hasOwnProperty.call(opening, "recovery_sha256")) {
            pins.state_reader_sha256 = FMOD_PARAMETER_DEFINITION_SOURCES["parameter_object_read.js"];
            pins.recovery_sha256 = FMOD_PARAMETER_DEFINITION_SOURCES["parameter_owned_recovery.js"];
        }
        var key;
        for (key in pins) {
            if (opening[key] !== pins[key])
                throw new BridgeError("E_BAD_ARGS", "Parameter fixed-source bindings differ from this Bridge.");
        }
        if (typeof opening.session_key !== "string" || !/^[0-9a-f]{64}$/.test(opening.session_key) ||
                typeof opening.contract_sha256 !== "string" || opening.contract_sha256 !== contract.contract_sha256)
            throw new BridgeError("E_BAD_ARGS", "Parameter definition contract does not match the opening.");
    }

    var FMOD_PHYSICAL_READER_SOURCES={"instance_limit_graph_read.js":"33c6b499a60be44dc8400a9cebfabfc97fe6c76e71413e06a674562c0b96d42d","instance_limit_read.js":"99d2115fedb4a1ad293ca2d3f55f9d891b13827a485c4985fcff3d3a03c22735","path_preservation_read.js":"607d7bd84698239fa407419a40744ff93ac35de588c0e3f4bf4bf63a51935dd5"};
    var FMOD_PHYSICAL_RUNTIME_SHA256="da80acdbad0b26ff9f926c8b6041d1f837213604a311cfd4107e32ace9427a7f";

    function physicalGraphCore(view) {
        var graph=view.graph,root=graph.roots[0],node=graph.nodes.filter(function(row){return row.id===root;})[0];
        var rows=graph.nodes.map(function(row){var value={id:row.id,entity:row.entity,path:row.path||row.id,
            properties:row.properties,declared_relationships:row.relationships};
            if(row.entity==="MultiSound")value.playlist_sound_ids=view.playlist_orders[row.id];return value;});
        var edges=[];graph.nodes.forEach(function(row){Object.keys(row.relationships).forEach(function(key){
            row.relationships[key].destinations.forEach(function(target){edges.push({source:row.id,relationship:key,target:target});});
        });});
        return {event:{id:root,path:node.path||root},graph_version:2,nodes:rows,edges:edges};
    }
    var physicalReadCounter=0;
    function physicalRuntimeIdentity(){
        var p=studio.project,v=studio.version;
        return {project_path:p.filePath,workspace_id:p.workspace.id,application_path:studio.application.filePath,
            studio_version:v.toString(),version_tuple:[v.productVersion,v.majorVersion,v.minorVersion],build_number:v.buildNumber};
    }
    function makePhysicalBinding(input,identity,scope,declared) {
        var contract=input.instanceLimitContract,operationId=input.instanceLimitOperationId,opening=true;
        var sessionKey=input.instanceLimitSessionKey===undefined?null:input.instanceLimitSessionKey;
        if(sessionKey!==null && (typeof sessionKey!=="string"||!/^[0-9a-f]{64}$/.test(sessionKey)))
            throw new BridgeError("E_BAD_ARGS","Physical session key must be an exact Token-derived SHA256.");
        if(!contract||!scope||input.pathAuthorizationScope||input.eventReferenceContract||input.playlistScalarComposition)
            throw new BridgeError("E_BAD_ARGS","Physical cap requires its independent scope and single physical contract.");
        if(typeof input.planHash!=="string"||!/^[0-9a-f]{64}$/.test(input.planHash)||
            typeof contract.physical_state_sha256!=="string"||!/^[0-9a-f]{64}$/.test(contract.physical_state_sha256))
            throw new BridgeError("E_BAD_ARGS","Physical cap requires exact plan and full sidecar bindings.");
        if(scalarCanonical(contract.physical_source_sha256)!==scalarCanonical(FMOD_PHYSICAL_READER_SOURCES)||
            contract.runtime_sha256!==FMOD_PHYSICAL_RUNTIME_SHA256)
            throw new BridgeError("E_BAD_ARGS","Physical fixed-source bindings differ from this Bridge.");
        if(!declared[contract.request.event]||!declared[contract.request.mixer])
            throw new BridgeError("E_TARGET_NOT_DECLARED","Exact Event and physical master GUIDs must both be declared.");
        var original=JSON.parse(JSON.stringify(contract)),journal=[];
        var controller=createInstanceLimitHost(scope,original,operationId,{
            sessionKey:sessionKey,
            lookup:function(ref){return studio.project.lookup(ref);},identity:physicalRuntimeIdentity,
            fence:function(){
                if(opening){var now=literalPlanIdentity();
                    if(now.projectFile!==identity.projectFile||now.workspaceId!==identity.workspaceId)
                        throw new BridgeError("E_SESSION_MISMATCH","Physical original project changed during opening.");
                }else requirePlan({planId:input.planId});
            },
            record:function(row){journal.push(JSON.parse(JSON.stringify(row)));},
            read:function(event,cap){
                var nonce=("00000000000000000000000000000000"+String(++physicalReadCounter)).slice(-32);
                var state=readEventPhysicalState(event,cap,nonce);
                if(!state.complete)throw new BridgeError("E_AMBIGUOUS","Complete physical state is unavailable.",state);
                return {identity:state.identity,graph:physicalGraphCore(state.graph_before),
                    graph_after:physicalGraphCore(state.graph_after),census:state.census,source_sha256:state.source_sha256};
            }
        });
        controller.verifyOpening();
        return {controller:controller,contract:original,operationId:operationId,journal:journal,sessionKey:sessionKey,
            seal:function(){opening=false;}};
    }
    function cachedPhysicalSession(input){
        var state=session();
        if(!state.physicalInstanceBinding||input.planId!==state.planId||input.planHash!==state.planHash||
            input.contractSha256!==state.physicalInstanceBinding.contract.contract_sha256||
            (state.physicalInstanceBinding.sessionKey!==null && input.instanceLimitSessionKey!==state.physicalInstanceBinding.sessionKey))
            throw new BridgeError("E_SESSION_MISMATCH","Cached physical report binding differs.");
        return state;
    }

    /* ---------------------------------------------------------------- session */

    function session() {
        if (!B._session) {
            throw new BridgeError(
                "E_NO_SESSION",
                "No plan is open. Call beginPlan before any write."
            );
        }
        return B._session;
    }

    function literalPlanIdentity() {
        function read() {
            var project=studio.project, path=project && project.filePath,
                workspace=project && project.workspace, id=workspace && workspace.id;
            if(typeof path!=="string" || !path || typeof id!=="string" || !GUID_RE.test(id))
                throw new BridgeError("E_SESSION_MISMATCH","Literal saved project path/workspace GUID is unreadable; no writes or rollback are allowed.");
            return {projectFile:path,workspaceId:id};
        }
        var first=read(), second=read();
        if(first.projectFile!==second.projectFile || first.workspaceId!==second.workspaceId)
            throw new BridgeError("E_SESSION_MISMATCH","Project identity changed during its readers; no writes or rollback are allowed.");
        return second;
    }

    function requirePlan(input) {
        var state = session();
        var identity=literalPlanIdentity();
        if (identity.projectFile !== state.projectFile || identity.workspaceId !== state.workspaceId) {
            throw new BridgeError("E_SESSION_MISMATCH", "The project changed during the plan; no further writes or rollback are allowed.");
        }
        var planId = requireString(input, "planId");
        if (planId !== state.planId) {
            throw new BridgeError(
                "E_SESSION_MISMATCH",
                "Plan " + state.planId + " is open, not " + planId + "."
            );
        }
        if(state.newModePrivateBinding && (input.newPlaylistModeSessionKey!==state.newModePrivateBinding.key ||
                input.planHash!==state.planHash || input.initializationSha256!==state.newModePrivateBinding.digest))
            throw new BridgeError("E_SESSION_MISMATCH","Original private mode session required; generic write/close/abort forbidden.");
        if (state.audioRefreshController && (input.refreshSessionKey!==state.refreshSessionKey ||
                input.planHash!==state.planHash || input.contractSha256!==state.refreshContractSha256))
            throw new BridgeError("E_SESSION_MISMATCH","Refresh plan/key/contract binding changed.");
        if (state.ownedImportController && (input.importSessionKey!==state.importSessionKey ||
                input.planHash!==state.planHash || input.contractSha256!==state.importContractSha256))
            throw new BridgeError("E_SESSION_MISMATCH","Owned-import plan/key/contract binding changed.");
        if ((state.eventSoundRecoveryRuntime || state.eventSoundRecoveryReceiver) &&
                (input.recoverySessionKey !== state.recoverySessionKey || input.planHash !== state.planHash))
            throw new BridgeError("E_SESSION_MISMATCH", "Recovery execution key or plan hash changed.");
        if ((state.eventReferenceRuntime || state.eventReferenceReceiver) &&
                (input.eventReferenceSessionKey !== state.eventReferenceSessionKey || input.planHash !== state.planHash)) {
            throw new BridgeError("E_SESSION_MISMATCH", "Event reference execution key or plan hash changed; no write, close or rollback is allowed.");
        }
        return state;
    }

    function ancestorKeys(object) {
        /* Walks the containment chain so a declared folder covers what is inside
           it. Bounded: a cycle or a deep tree must not hang the socket. */
        var keys = [];
        var current = object;
        var depth = 0;
        var links = ["folder", "owner", "event", "track", "parent"];
        while (current && depth < 32) {
            keys.push(String(current.id));
            var path = pathOf(current);
            if (path) {
                keys.push(path);
            }
            var next = null;
            for (var i = 0; i < links.length; i++) {
                try {
                    var candidate = current[links[i]];
                    if (candidate && candidate.id && String(candidate.id) !== String(current.id)) {
                        next = candidate;
                        break;
                    }
                } catch (linkError) {
                    /* a relationship this entity does not have */
                }
            }
            current = next;
            depth++;
        }
        return keys;
    }

    /* Studio-side scope check.
       A belt, not the braces, and coarse on purpose: declaring a container grants
       write on the container itself as well as everything under it, because
       creating a child requires reaching its parent. So declaring bus:/ in order
       to add a bus also permits editing the master bus. The fine-grained check is
       the MCP's Metadata diff, which maps every changed file to a declared or
       created object and reports anything else -- including the project-wide
       files, which are excused by nothing. What this guard catches is a plan
       reaching for something outside its declared containers entirely. */
    function writeGuard(ref, field) {
        var state = session();
        var object = resolveLive(ref, field);
        var keys = ancestorKeys(object);
        for (var i = 0; i < keys.length; i++) {
            if (state.declared[keys[i]]) {
                if (!state.touched[String(object.id)]) {
                    state.touched[String(object.id)] = describe(object);
                }
                return object;
            }
        }
        throw new BridgeError(
            "E_TARGET_NOT_DECLARED",
            "This plan did not declare " + ref + ", so it may not be modified.",
            { ref: ref, tried: keys }
        );
    }

    function createdPathIdentity(object) {
        var reader=typeof object.getPath==="function",value=reader?object.getPath():null;
        if(value!==null && value!==undefined && typeof value!=="string")
            throw new BridgeError("E_AMBIGUOUS","Created object path is unreadable");
        var identity={reader:reader,path:value===undefined?null:value};
        if(object.entity==="AudioFile") {
            if(typeof object.getAssetPath!=="function")
                throw new BridgeError("E_AMBIGUOUS","Created AudioFile asset path reader is unavailable");
            var assetPath=object.getAssetPath();
            if(typeof assetPath!=="string" || !assetPath || assetPath.length>32768)
                throw new BridgeError("E_AMBIGUOUS","Created AudioFile asset path is unreadable");
            identity.assetPath=assetPath;
        }
        return identity;
    }

    function recordCreated(object,input) {
        var state = requirePlan(input);
        var record = describe(object);
        var pathIdentity=createdPathIdentity(object);
        if(record.path!==pathIdentity.path)
            throw new BridgeError("E_AMBIGUOUS","Created object path changed during capture");
        requirePlan(input);
        if(String(object.id)!==record.id || object.entity!==record.entity || object.isValid!==true)
            throw new BridgeError("E_AMBIGUOUS","Created object identity changed during capture");
        requirePlan(input);
        if(!state.createdPathIdentities)state.createdPathIdentities={};
        state.createdPathIdentities[record.id]=pathIdentity;
        if(!state.createdObjectPins)state.createdObjectPins={};
        if(state.createdObjectPins[record.id] && state.createdObjectPins[record.id]!==object)
            throw new BridgeError("E_AMBIGUOUS","Original causal creation identity was replaced");
        state.createdObjectPins[record.id]=object;
        state.created.push(record);
        /* A freshly created object becomes declared, so later operations in the
           same plan can build on it without the plan having to predict ids it
           could not have known. */
        state.declared[record.id] = true;
        /* Declare the stable GUID only. A transient creation path may later
           be rebound to an unrelated object after the object is parented. */
        return record;
    }

    function wasCreated(state, object) {
        for (var i = 0; i < state.created.length; i++) {
            if (state.created[i].id === String(object.id)) return true;
        }
        return false;
    }

    function bankIds(event) {
        var objects=event.banks, ids=[];
        if (!objects || typeof objects.length!=="number") throw new BridgeError("E_BAD_ARGS","Event Bank membership is unreadable");
        for(var i=0;i<objects.length;i++) {
            if(!isLive(objects[i]) || String(objects[i].entity)!=="Bank") throw new BridgeError("E_BAD_ARGS","Event Bank membership contains invalid objects");
            var id=String(objects[i].id);
            if(ids.indexOf(id)!==-1) throw new BridgeError("E_BAD_ARGS","Duplicate Event Bank membership");
            ids.push(id);
        }
        return ids.sort();
    }

    function journalProperty(state, object, property, written, before) {
        /* This-plan creations must still be journaled. Graph-fenced earlier
           steps such as playlist mode copy restore a captured Event core;
           unjournaled later scalars on a created MultiSound make that fence
           fail, skip owned deletion, and previously still reported abort
           success. Restore then delete when the delta is proven; an unproven
           restore still refuses to delete. */
        if (arguments.length < 5) before = object[property];
        var entry={kind:"scalar", id:String(object.id), property:property,
            before:before, beforeWasUndefined:typeof before==="undefined", written:written};
        state.journal.push(entry);
        return entry;
    }

    function requireAuthorizedField(state, object, property) {
        if (!state.authorizationScope || wasCreated(state, object)) return;
        var rows = state.authorizationScope.existing_objects || [];
        var id = String(object.id), path = pathOf(object);
        for (var i = 0; i < rows.length; i++) {
            if (scopeMatches(state, rows[i].ref, object) && (rows[i].allowed_fields || []).indexOf(property) !== -1) return;
        }
        throw new BridgeError("E_TARGET_NOT_DECLARED", "Field is outside authorization_scope", {id:id,path:path,property:property});
    }

    function scopeMatches(state, ref, object) {
        var id = state.operationRefs[ref] || state.scopeIds[ref];
        return !!id && id === String(object.id);
    }

    function authorizeScopedCall(name, input) {
        if(name==="readInstanceLimitReport"||name==="ackInstanceLimitReport"||name==="inspectInstanceLimitReports"){
            cachedPhysicalSession(input);return;
        }
        var importCalls=["transferOwnedAudioImport","executeOwnedAudioImport","inspectOwnedAudioImport",
            "readOwnedAudioImportResult","closeOwnedAudioImport","armOwnedAudioImportCompletion",
            "inspectOwnedAudioImportCompletion","readOwnedAudioImportCompletion",
            "acknowledgeOwnedAudioImportCompletion","disconnectOwnedAudioImportCompletion"];
        if(B._session && B._session.ownedImportController) {
            if(["ping","hello","resolve","unsavedState","inspectEventGraph","inspectReviewedEventGraph","describeParameter","inspectCommandModel","inspectTagNamespace","inspectMasterEffectChain"].indexOf(name)>=0)return;
            requirePlan(input);
            if(importCalls.indexOf(name)<0)
                throw new BridgeError("E_TARGET_NOT_DECLARED","Only bound owned-import transfer/execute/read/close is permitted.");
            return;
        }
        if(importCalls.indexOf(name)>=0) {
            if(!B._session && lastClosedOwnedImport &&
                    ["inspectOwnedAudioImport","closeOwnedAudioImport","inspectOwnedAudioImportCompletion",
                        "readOwnedAudioImportCompletion"].indexOf(name)>=0)return;
            throw new BridgeError("E_TARGET_NOT_DECLARED","A dedicated owned-import session is required.");
        }
        if(B._session && B._session.audioRefreshController) {
            if(["ping","hello","resolve","unsavedState","inspectEventGraph","inspectReviewedEventGraph","describeParameter","inspectCommandModel","inspectTagNamespace","inspectMasterEffectChain"].indexOf(name)>=0)return;
            requirePlan(input);
            if(["transferAudioRefresh","executeAudioRefresh","closeAudioRefresh"].indexOf(name)<0)
                throw new BridgeError("E_TARGET_NOT_DECLARED","Only the bound refresh transfer/execution/close are allowed.");
            return;
        }
        if(["transferAudioRefresh","executeAudioRefresh","closeAudioRefresh"].indexOf(name)>=0)
            throw new BridgeError("E_TARGET_NOT_DECLARED","A dedicated refresh session is required.");
        if(B._session && (B._session.eventSoundRecoveryRuntime || B._session.eventSoundRecoveryReceiver)) {
            if(["ping","hello","resolve","unsavedState","inspectEventGraph","inspectReviewedEventGraph","describeParameter","inspectCommandModel","inspectTagNamespace","inspectMasterEffectChain"].indexOf(name)>=0)return;
            requirePlan(input);
            if(["transferEventSoundRecovery","executeEventSoundRecovery","closeEventSoundRecovery"].indexOf(name)<0)
                throw new BridgeError("E_TARGET_NOT_DECLARED","Only the bound recovery call and non-rollback close are allowed.");
            return;
        }
        if(name==="transferEventSoundRecovery" || name==="executeEventSoundRecovery" || name==="closeEventSoundRecovery")
            throw new BridgeError("E_TARGET_NOT_DECLARED","A dedicated recovery session is required.");
        if(B._session && (B._session.eventReferenceRuntime || B._session.eventReferenceReceiver)) {
            if(["ping","hello","resolve","unsavedState","inspectEventGraph","inspectReviewedEventGraph","describeParameter","inspectCommandModel","inspectTagNamespace","inspectMasterEffectChain"].indexOf(name)>=0) return;
            requirePlan(input);
            if(["applyEventReference","endPlan","abortPlan","transferEventReference"].indexOf(name)<0)
                throw new BridgeError("E_TARGET_NOT_DECLARED","Only the bound Event reference step is permitted in this session.");
            return;
        }
        if(name==="applyEventReference" || name==="transferEventReference")
            throw new BridgeError("E_TARGET_NOT_DECLARED","Event reference writes require their independent session contract.");
        if(B._session && B._session.pathRuntime) {
            if(["ping","hello","resolve","unsavedState","inspectEventGraph","inspectReviewedEventGraph","describeParameter","inspectCommandModel","inspectTagNamespace","inspectMasterEffectChain"].indexOf(name)>=0) return;
            requirePlan(input);
            if(["applyPathStep","endPlan","abortPlan"].indexOf(name)<0)
                throw new BridgeError("E_TARGET_NOT_DECLARED","Only the reviewed path step is permitted in a path session.");
            return;
        }
        if(B._session && B._session.parameterDefinitionRpc) {
            if(["ping","hello","resolve","unsavedState","inspectEventGraph","inspectReviewedEventGraph","describeParameter","inspectCommandModel","inspectTagNamespace","inspectMasterEffectChain"].indexOf(name)>=0) return;
            requirePlan(input);
            if(["dispatchParameterDefinitionRpc","closeParameterDefinitionRpc","endPlan","abortPlan"].indexOf(name)<0)
                throw new BridgeError("E_TARGET_NOT_DECLARED","Only the bound parameter definition RPC is permitted in this session.");
            return;
        }
        if(name==="dispatchParameterDefinitionRpc" || name==="closeParameterDefinitionRpc")
            throw new BridgeError("E_TARGET_NOT_DECLARED","Parameter definition RPC requires its independent session.");
        if(name==="beginParameterDefinitionRpc") {
            requirePlan(input);
            return;
        }
        var parameterWrite = ["attachParameterPreset", "createGroupTrack", "addParameterSingleInstrument",
            "addInstrumentAdsr", "setEventMaxVoices", "setReference", "createTimelineTrack",
            "addTimelineMultiInstrument", "addTimelineEventInstrument", "addTimelineProgrammerSound", "addEventPluginEffect", "addEventBuiltinEffect", "addEventReturnTrack", "addEventMarkerTrack", "addNamedMarker", "addLoopRegion", "addSustainPoint", "addTransitionMarker", "addTransitionRegion", "addProjectTag", "addPlaylistSingleSound", "initializePlaylistWeights",
            "createCommandSound", "setPlaylistWeights", "copyPlaylistModes"].indexOf(name) !== -1;
        if (name === "setProperty" && ("event" in input || "beforeGraph" in input)) parameterWrite = true;
        if (parameterWrite && (!B._session || !B._session.authorizationScope)) {
            throw new BridgeError("E_TARGET_NOT_DECLARED", "Parameter writes require an independent authorization scope.");
        }
        if (!B._session || !B._session.authorizationScope) return;
        if (["ping", "hello", "resolve", "unsavedState", "inspectEventGraph", "inspectReviewedEventGraph", "describeParameter", "inspectCommandModel", "inspectTagNamespace", "inspectMasterEffectChain", "beginPlan"].indexOf(name) !== -1) return;
        var state = requirePlan(input), scope = state.authorizationScope;
        if(state.physicalInstanceBinding && ["setEventMaxVoices","endPlan","abortPlan"].indexOf(name)>=0 &&
            state.physicalInstanceBinding.sessionKey!==null && input.instanceLimitSessionKey!==state.physicalInstanceBinding.sessionKey)
            throw new BridgeError("E_SESSION_MISMATCH","Physical write/close belongs to a different Token session.");
        if(state.physicalInstanceBinding && ["setEventMaxVoices","endPlan","abortPlan"].indexOf(name)<0)
            throw new BridgeError("E_BAD_ARGS","Physical cap session cannot mix other write families yet.");
        if(state.playlistScalarComposition && ["setProperty","setPlaylistWeights","copyPlaylistModes","beginPlaylistModeGraphTransfer","transferPlaylistModeGraphs","endPlan","abortPlan"].indexOf(name)<0)
            throw new BridgeError("E_BAD_ARGS","Scalar/playlist composition cannot mix other write families.");
        if(state.playlistModeGraphTransferFailed && ["transferPlaylistModeGraphs","abortPlan"].indexOf(name)<0)
            throw new BridgeError("E_BAD_ARGS","Failed mode-graph transfer is terminal; only close or abort is allowed.");
        if((state.playlistModeGraphReceiver || state.playlistModeGraphCommitted)
                && ["transferPlaylistModeGraphs","copyPlaylistModes","endPlan","abortPlan"].indexOf(name)<0)
            throw new BridgeError("E_BAD_ARGS","Open mode-graph transfer cannot mix other write families.");
        if (["endPlan", "abortPlan", "deleteCreatedObject", "beginPlaylistModeGraphTransfer", "transferPlaylistModeGraphs"].indexOf(name) !== -1) return;
        if (typeof input.operationId !== "string" || !/^[A-Za-z0-9_.-]{1,128}$/.test(input.operationId))
            throw new BridgeError("E_BAD_ARGS", "Scoped writes need a reviewed operationId.");
        if (state.executedOperations[input.operationId])
            throw new BridgeError("E_AMBIGUOUS", "Scoped operation has already been attempted.");
        function permitted(condition, message) {
            if (!condition) throw new BridgeError("E_TARGET_NOT_DECLARED", message);
        }
        function object(field) { return resolveLive(requireRef(input, field), field); }
        function listed(key, target) {
            var values = scope[key] || [];
            for (var i = 0; i < values.length; i++) if (scopeMatches(state, values[i], target)) return true;
            return false;
        }
        var rules = {
            createEventFolder: ["parentFolder", "EventFolder"], createEvent: ["parentFolder", "Event"],
            createBank: ["parentFolder", "Bank"], createMixerGroup: ["output", "MixerGroup"],
            attachParameterPreset: ["event", "ParameterProxy"], createGroupTrack: ["event", "GroupTrack"],
            createTimelineTrack: ["event", "GroupTrack"], addTimelineMultiInstrument: ["track", "MultiSound"],
            addTimelineEventInstrument: ["track", "EventSound"], addTimelineProgrammerSound: ["track", "ProgrammerSound"], addEventPluginEffect: ["event", "PluginEffect"], addEventReturnTrack: ["event", "ReturnTrack"],
            addEventMarkerTrack: ["event", "MarkerTrack"], addNamedMarker: ["track", "NamedMarker"], addLoopRegion: ["track", "LoopRegion"], noteThisPlanOfficialLoopRegion: ["track", "LoopRegion"], addSustainPoint: ["track", "SustainPoint"], addTransitionMarker: ["track", "TransitionMarker"], addTransitionRegion: ["track", "TransitionRegion"],
            addSingleInstrument: ["event", "SingleSound"],
            addPlaylistSingleSound: ["container", "SingleSound"],
            initializePlaylistWeights: ["container", "PlayPercentage"],
            addParameterSingleInstrument: ["track", "SingleSound"], addInstrumentAdsr: ["instrument", "ADSRModulator"],
            createCommandSound: ["event", "CommandSound"]
        };
        if (rules[name]) {
            var rule = rules[name], parent = object(rule[0]), rows = scope.create_under || [], allowed = false;
            for (var ci = 0; ci < rows.length; ci++) {
                if (scopeMatches(state, rows[ci].ref, parent) && (rows[ci].types || []).indexOf(rule[1]) !== -1) allowed = true;
            }
            permitted(allowed, "Creation parent or entity is outside authorization_scope.");
        }
        if (name === "importAudio") {
            var imports = scope.imports || [], found = false;
            var source = requireString(input, "sourceFile"), base = source.replace(/\\/g, "/").split("/").pop();
            for (var ai = 0; ai < imports.length; ai++) {
                var destination = (imports[ai].asset_subdir ? imports[ai].asset_subdir + "/" : "") + base;
                if (imports[ai].source_file === source && destination === input.assetRelativePath) found = true;
            }
            permitted(found, "Import source or destination is outside authorization_scope.");
        } else if (name === "attachParameterPreset") {
            permitted(listed("parameters", object("parameter")), "Parameter is not authorized.");
        } else if (name === "createTimelineTrack") {
            permitted(wasCreated(state, object("event")), "Container track requires this plan's new Event.");
        } else if (name === "addTimelineMultiInstrument") {
            permitted(wasCreated(state, object("event")) && wasCreated(state, object("track")),
                "Container requires this plan's new Event and track.");
        } else if (name === "addTimelineProgrammerSound") {
            permitted(wasCreated(state, object("event")) && wasCreated(state, object("track")),
                "ProgrammerSound requires this plan's new Event and track.");
        } else if (name === "addEventPluginEffect") {
            permitted(wasCreated(state, object("event")),
                "PluginEffect requires this plan's new Event.");
        } else if (name === "addEventBuiltinEffect") {
            var builtinType = requireString(input, "effectType");
            var builtinParent = object("event"), builtinRows = scope.create_under || [], builtinAllowed = false;
            for (var bi = 0; bi < builtinRows.length; bi++) {
                if (scopeMatches(state, builtinRows[bi].ref, builtinParent) && (builtinRows[bi].types || []).indexOf(builtinType) !== -1)
                    builtinAllowed = true;
            }
            permitted(builtinAllowed, "Creation parent or entity is outside authorization_scope.");
            permitted(wasCreated(state, builtinParent),
                "builtin effect requires this plan's new Event.");
        } else if (name === "addEventReturnTrack") {
            permitted(wasCreated(state, object("event")),
                "return track requires this plan's new Event.");
        } else if (name === "addEventMarkerTrack") {
            permitted(markerHostAllowed(state, object("event")),
                "marker track requires a new or explicitly authorized Event.");
        } else if (name === "addNamedMarker" || name === "addLoopRegion" || name === "addSustainPoint"
                || name === "addTransitionMarker" || name === "addTransitionRegion") {
            permitted(wasCreated(state, object("track")),
                "marker requires this plan's new MarkerTrack.");
            if(name === "addTransitionMarker" || name === "addTransitionRegion") {
                var dest=object("destination");
                permitted(wasCreated(state, dest) && (String(dest.entity)==="NamedMarker" || String(dest.entity)==="LoopRegion"),
                    "transition destination must be this plan's new NamedMarker or LoopRegion.");
            }
        } else if (name === "addProjectTag") {
            var tagWorkspace = object("workspace");
            var tagRows = scope.create_under || [], tagAllowed = false;
            for (var ti = 0; ti < tagRows.length; ti++) {
                if (scopeMatches(state, tagRows[ti].ref, tagWorkspace) && (tagRows[ti].types || []).indexOf("Tag") !== -1)
                    tagAllowed = true;
            }
            permitted(tagAllowed, "Creation parent or entity is outside authorization_scope.");
            permitted(String(tagWorkspace.id).toLowerCase()===String(studio.project.workspace.id).toLowerCase(),
                "project tag workspace must be the bound project workspace.");
        } else if (name === "addTimelineEventInstrument") {
            permitted(wasCreated(state, object("event")) && wasCreated(state, object("track")),
                "Event instrument requires this plan's new owner and track.");
            var eventSoundTarget = object("targetEvent");
            if (String(eventSoundTarget.entity) === "Event") {
                permitted(wasCreated(state, eventSoundTarget),
                    "Event instrument Event target must be this plan's new Event.");
            } else if (String(eventSoundTarget.entity) === "Snapshot") {
                permitted(!wasCreated(state, eventSoundTarget),
                    "EventSound Snapshot target must already exist; Snapshot creation is not supported.");
                permitted(listed("snapshot_targets", eventSoundTarget),
                    "EventSound existing Snapshot target is not acknowledged in snapshot_targets.");
                permitted(String(eventSoundTarget.id).toLowerCase() !== String(object("event").id).toLowerCase(),
                    "EventSound cannot reference its own owner Event.");
            } else {
                permitted(false, "EventSound.event must reference a later new Event or an existing Snapshot.");
            }
        } else if (name === "addPlaylistSingleSound") {
            permitted(wasCreated(state, object("container")), "Playlist requires this plan's new container.");
            permitted(listed("audio_refs", object("audioFile")) || wasCreated(state, object("audioFile")),
                "Playlist AudioFile is not authorized.");
        } else if (name === "initializePlaylistWeights") {
            permitted(wasCreated(state, object("container")), "Weights require this plan's new container.");
        } else if (name === "copyPlaylistModes") {
            var modeEvent=object("event"), modeContainer=object("container");
            var createdEvent=wasCreated(state,modeEvent), createdContainer=wasCreated(state,modeContainer);
            permitted(createdEvent === createdContainer,
                "Mode copy cannot mix created and existing target identities.");
            permitted(scope.existing_objects.some(function(row){return scopeMatches(state,row.ref,modeEvent);}),
                "Mode target Event is not authorized.");
            if(createdEvent) {
                permitted(scope.existing_objects.some(function(row){
                    return scopeMatches(state,row.ref,modeContainer)
                        && (row.allowed_fields||[]).indexOf("playlistMode")>=0
                        && (row.allowed_fields||[]).indexOf("playbackMode")>=0
                        && (row.allowed_fields||[]).length===2;
                }), "New mode target fields are not independently authorized.");
                permitted(!wasCreated(state, object("sourceEvent")) && !wasCreated(state, object("sourceContainer")),
                    "Mode copy source must be existing objects.");
            } else {
                permitted(!wasCreated(state,modeEvent) && !wasCreated(state,modeContainer),"Mode copy requires existing targets.");
                requireAuthorizedField(state,modeContainer,"playlistMode");
                requireAuthorizedField(state,modeContainer,"playbackMode");
            }
        } else if (name === "setPlaylistWeights") {
            var weightEvent=object("event"), weightContainer=object("container");
            function listedExisting(target) {
                return scope.existing_objects.some(function(row){return scopeMatches(state,row.ref,target);});
            }
            permitted(listedExisting(weightEvent) && listedExisting(weightContainer), "Weight owner Event and container are not authorized.");
            permitted(Object.prototype.toString.call(input.entries)==="[object Array]" && input.entries.length>0 && input.entries.length<=500,
                "Weights require a complete bounded vector.");
            input.entries.forEach(function(row) {
                var weight=resolveLive(row.weight,"weight");
                permitted(!wasCreated(state,weight),"Weight editing requires existing objects.");
                requireAuthorizedField(state,weight,"percentage");
            });
        } else if (name === "addParameterSingleInstrument") {
            var audio = object("audioFile"), proxy = object("parameter");
            permitted(listed("audio_refs", audio) || wasCreated(state, audio), "AudioFile is not authorized.");
            var preset = proxy.preset, presets = scope.parameters || [], presetAllowed = false;
            for (var pi = 0; pi < presets.length; pi++) {
                var parameterObject = studio.project.lookup(state.scopeIds[presets[pi]]);
                var definition = parameterObject && (parameterObject.parameter || parameterObject);
                if (definition && preset && String(definition.id) === String(preset.id)) presetAllowed = true;
            }
            permitted(presetAllowed, "ParameterProxy uses an unreviewed definition.");
        } else if (name === "createCommandSound") {
            /* The owning Event's create_under grant is already checked by rules[].
               Naming a command target is a separate permission: the assignment
               also edits the target's inverse commandSounds, and the documented
               Command Instrument affects every instance of that target, never a
               selected one. The reviewer therefore acknowledges the target by ref
               with that exact impact wording. */
            if (Object.prototype.hasOwnProperty.call(input, "commandTarget")) {
                var commandTargetObject = object("commandTarget"), commandRows = scope.command_targets || [],
                    commandTargetAllowed = false;
                for (var ti = 0; ti < commandRows.length; ti++) {
                    if (commandRows[ti].instance_impact !== "all_target_event_instances")
                        throw new BridgeError("E_BAD_ARGS",
                            "command_targets rows must acknowledge all_target_event_instances impact.");
                    if (scopeMatches(state, commandRows[ti].ref, commandTargetObject)) commandTargetAllowed = true;
                }
                permitted(commandTargetAllowed,
                    "Command target is not acknowledged with whole-target-instance impact in authorization_scope.");
            }
        } else if (name === "addInstrumentAdsr") {
            requireAuthorizedField(state, object("instrument"), "isCutoff");
        } else if (name === "setEventMaxVoices") {
            permitted(!!state.physicalInstanceBinding,"Legacy Event.maxVoices is not a native physical cap; use an exact independent physical contract.");
            requireAuthorizedField(state, object("mixer"), "maxInstances");
        } else if (name === "setProperty") {
            permitted(!!input.event && !!input.beforeGraph && "expectedCurrent" in input,
                "Scoped scalar writes require an Event graph and expectedCurrent.");
            requireAuthorizedField(state,object("ref"),requireString(input,"property"));
            var scalarOwner=object("event"), scalarOwnerAllowed=false;
            for(var si=0;si<scope.existing_objects.length;si++)
                if(scopeMatches(state,scope.existing_objects[si].ref,scalarOwner)) scalarOwnerAllowed=true;
            permitted(scalarOwnerAllowed, "Scalar owner Event is not authorized.");
        } else if (name === "setReference") {
            var relationship=requireString(input,"relationship"), owner=object("event"), ownerAllowed=false;
            permitted(relationship==="audioFile" || relationship==="output" || relationship==="commandTarget", "Reference field is not whitelisted.");
            requireAuthorizedField(state,object("ref"),relationship);
            for(var oi=0;oi<scope.existing_objects.length;oi++)
                if(scopeMatches(state,scope.existing_objects[oi].ref,owner)) ownerAllowed=true;
            permitted(ownerAllowed, "Reference owner Event is not authorized.");
            if (relationship==="commandTarget") {
                /* Inverse commandSounds membership changes on both the previous
                   and the new destination, and Command Instruments affect every
                   instance of that target. Both refs need the same impact wording. */
                var commandRows = scope.command_targets || [];
                function commandTargetAcknowledged(obj, label) {
                    var allowed = false;
                    for (var ti = 0; ti < commandRows.length; ti++) {
                        if (commandRows[ti].instance_impact !== "all_target_event_instances")
                            throw new BridgeError("E_BAD_ARGS",
                                "command_targets rows must acknowledge all_target_event_instances impact.");
                        if (scopeMatches(state, commandRows[ti].ref, obj)) allowed = true;
                    }
                    permitted(allowed, label);
                }
                commandTargetAcknowledged(object("value"),
                    "Command target destination is not acknowledged with whole-target-instance impact in authorization_scope.");
                commandTargetAcknowledged(object("expectedCurrent"),
                    "Command target previous is not acknowledged with whole-target-instance impact in authorization_scope.");
            } else {
                permitted(listed(relationship==="audioFile"?"audio_refs":"buses",object("value")), "Reference destination is not authorized.");
            }
        } else if (name === "assignToBank" || name === "routeEventOutput") {
            var targetEvent=object("event");
            if(name==="assignToBank" && !wasCreated(state,targetEvent)) {
                requireAuthorizedField(state,targetEvent,"banks");
                permitted(Object.prototype.toString.call(input.expectedBanks)==="[object Array]", "Existing Bank assignment requires complete expectedBanks.");
            } else permitted(wasCreated(state,targetEvent), "Existing Event relationship changes are not covered by this scope.");
            permitted(listed(name === "assignToBank" ? "banks" : "buses", object(name === "assignToBank" ? "bank" : "bus")), "Reference target is not authorized.");
        } else if (name === "setFadeCurve") {
            // Official setFadeInCurve/setFadeOutCurve on this plan's new Sound,
            // or on an existing Sound whose fade relationship was declared.
            // Does not authorize writes against undeclared official example objects.
            var fadeSound = object("ref"), fadeOwner = object("event");
            var fadeEntity = String(fadeSound.entity);
            permitted(["SingleSound", "MultiSound", "ProgrammerSound", "EventSound"].indexOf(fadeEntity) >= 0,
                "Fade curves are limited to addressable Sound types on a track or playlist.");
            permitted(String(fadeOwner.entity) === "Event",
                "Fade curve owner must be an Event");
            var fadeSide = requireString(input, "side");
            var fadeRel = fadeSide === "in" ? "fadeInCurve" : (fadeSide === "out" ? "fadeOutCurve" : "");
            permitted(fadeRel !== "", "fade side must be in or out");
            if (wasCreated(state, fadeSound) && wasCreated(state, fadeOwner)) {
                // This-plan EventSound/container Sound: field grants follow the
                // created-object rule in requireAuthorizedField.
            } else {
                requireAuthorizedField(state, fadeSound, fadeRel);
                var fadeOwnerAllowed = false;
                for (var fi = 0; fi < (scope.existing_objects || []).length; fi++) {
                    if (scopeMatches(state, scope.existing_objects[fi].ref, fadeOwner)) fadeOwnerAllowed = true;
                }
                permitted(fadeOwnerAllowed, "Fade owner Event is not authorized.");
            }
        } else if (name === "addSingleInstrument") {
            permitted(wasCreated(state, object("event")),
                "single instrument requires this plan's new Event.");
            permitted(listed("audio_refs", object("audioFile")) || wasCreated(state, object("audioFile")),
                "single instrument AudioFile is not authorized.");
        } else if (name === "noteThisPlanOfficialLoopRegion") {
            permitted(wasCreated(state, object("track")) && String(object("track").entity)==="MarkerTrack",
                "official LoopRegion journal requires this plan's new MarkerTrack.");
            permitted(String(object("loopRegion").entity)==="LoopRegion" && object("loopRegion").isValid===true,
                "official LoopRegion journal requires a live LoopRegion.");
        } else if (name === "deleteThisPlanJournaledFadeObjects") {
            // Official project.deleteObject on FadeCurve/AutomationPoint
            // journaled by this plan's setFade only. Existing-Event residuals
            // and undeclared objects stay refused. The dedicated branch must
            // not fall through to generic rules[name]. Independent delete
            // stays closed until a verified safe recovery contract exists;
            // Event cascade is not a verified safe fallback after live 149.
            var fadeDeleteOwner = object("event");
            permitted(String(fadeDeleteOwner.entity) === "Event",
                "Official this-plan fade delete owner must be an Event");
            permitted(wasCreated(state, fadeDeleteOwner),
                "Official this-plan fade delete is limited to this plan's new Event");
            permitted(false,
                "this-plan official fade delete is closed until a verified safe recovery contract exists; Event cascade is not a verified safe fallback after live Studio crash 149; retaining objects is not recovery success");
        } else {
            permitted(!!rules[name], "This operation is not allowed in a scoped plan.");
        }
        state.executedOperations[input.operationId] = true;
    }

    /* Post-write check. isValid is deliberately not trusted on its own: measured,
       an EventFolder with no name at all still reports isValid true, so the
       documented "an event with no name is invalid" is weaker than it sounds. */
    function assertLive(object, what) {
        if (!isLive(object)) {
            throw new BridgeError(
                "E_INVALID_OBJECT",
                "Studio reports " + what + " as invalid immediately after the write."
            );
        }
        return object;
    }

    /* ---------------------------------------------------------------- read-only */

    B.ping = guarded("ping", function () {
        return { t: Date.now() };
    });

    function readUnsavedState() {
        var filePath = String(studio.project.filePath || "");
        var state = { known: false, dirty: null, pendingFiles: null };
        if (!filePath) {
            state.reason = "project has never been saved";
            return state;
        }
        var directory = filePath.replace(/\\/g, "/");
        directory = directory.substr(0, directory.lastIndexOf("/") + 1);
        state.unsavedMetadataDir = directory + ".unsaved/Metadata";
        if (!systemCallsAvailable()) {
            state.reason = "Studio system reads are restricted or unqualified; use the Python identity-bound local Metadata check.";
            return state;
        }
        try {
            var entries = studio.system.readDir(state.unsavedMetadataDir);
            if (Object.prototype.toString.call(entries) !== "[object Array]") {
                throw new Error("Studio returned an invalid directory listing");
            }
            var files = [];
            for (var i = 0; i < entries.length; i++) {
                if (typeof entries[i] !== "string") {
                    throw new Error("Studio returned an invalid directory entry");
                }
                if (entries[i] !== "." && entries[i] !== "..") files.push(entries[i]);
            }
            state.known = true;
            state.dirty = files.length > 0;
            state.pendingFiles = files;
        } catch (readError) {
            // An exception does not prove absence, including permission failures.
            state.reason = "could not read .unsaved/Metadata from Studio: " + String(readError);
        }
        return state;
    }

    B.hello = guarded("hello", function (input) {
        var project = {
            filePath: String(studio.project.filePath || ""),
            workspaceId: String(studio.project.workspace.id)
        };
        var unsaved = readUnsavedState();
        var reply = {
            bridgeVersion: B.VERSION,
            apiSchema: B.API_SCHEMA,
            sourceFile: B.SOURCE_FILE,
            sourceLoad: B.SOURCE_TRANSFER || null,
            client: (input.client === undefined) ? null : String(input.client),
            studio: {
                productVersion: studio.version.productVersion,
                majorVersion: studio.version.majorVersion,
                minorVersion: studio.version.minorVersion,
                buildNumber: studio.version.buildNumber,
                text: String(studio.version.toString())
            },
            os: String(studio.os.platform),
            applicationPath: String(studio.application.filePath),
            project: project,
            unsavedMetadataFiles: unsaved.pendingFiles,
            unsavedState: unsaved,
            sessionOpen: !!B._session,
            openPlanId: B._session ? B._session.planId : null,
            sessionBinding: B._session ? {
                planId: B._session.planId, planHash: B._session.planHash,
                projectFile: B._session.projectFile, workspaceId: B._session.workspaceId,
                kind: B._session.ownedImportController ? "owned_audio_import" : (B._session.audioRefreshController ? "audio_refresh" : ((B._session.eventSoundRecoveryRuntime || B._session.eventSoundRecoveryReceiver) ? "event_sound_recovery" : ((B._session.eventReferenceRuntime || B._session.eventReferenceReceiver) ? "event_reference" : (B._session.pathRuntime ? "path" : "generic")))),
                recoverySessionKey: B._session.recoverySessionKey || null,
                recoveryContractSha256: B._session.recoveryContractSha256 || null,
                eventReferenceSessionKey: B._session.eventReferenceSessionKey || null,
                eventReferenceContractSha256: B._session.eventReferenceContractSha256 || null
            } : null
        };
        // Preserve exact legacy bindings; refresh-only fields belong only to
        // the dedicated refresh session, not every existing plan handshake.
        if (B._session && B._session.audioRefreshController) {
            reply.sessionBinding.refreshSessionKey = B._session.refreshSessionKey || null;
            reply.sessionBinding.refreshContractSha256 = B._session.refreshContractSha256 || null;
        }
        if(B._session && B._session.ownedImportController) {
            reply.sessionBinding.importSessionKey=B._session.importSessionKey;
            reply.sessionBinding.importContractSha256=B._session.importContractSha256;
        }
        if(B._session && B._session.physicalInstanceBinding){
            reply.sessionBinding.kind="physical_instance_limit";
            reply.sessionBinding.instanceLimitSessionKey=B._session.physicalInstanceBinding.sessionKey;
            reply.sessionBinding.instanceLimitContractSha256=B._session.physicalInstanceBinding.contract.contract_sha256;
            reply.sessionBinding.instanceLimitOperationId=B._session.physicalInstanceBinding.operationId;
        }
        return reply;
    });

    B.resolve = guarded("resolve", function (input) {
        var ref = requireRef(input, "ref");
        var object = studio.project.lookup(ref);
        if (!object) {
            return null;
        }
        var record = describe(object);
        if (!record.isValid && input.includeDeleted !== true) {
            return null;
        }
        return record;
    });

    B.unsavedState = guarded("unsavedState", function () {
        return readUnsavedState();
    });

    B.describeParameter = guarded("describeParameter", function (input) {
        var object = resolveLive(requireRef(input, "ref"), "ref");
        var parameter = object.parameter || object;
        var labels = parameter.enumerationLabels || object.enumerationLabels || [];
        var copied = [];
        for (var i = 0; i < labels.length; i++) copied.push(String(labels[i]));
        return {found:true,id:String(object.id),path:pathOf(object),entity:String(object.entity),
            parameterType:(parameter.parameterType === undefined ? null : parameter.parameterType),
            minimum:(parameter.minimum === undefined ? null : parameter.minimum),
            maximum:(parameter.maximum === undefined ? null : parameter.maximum),
            initialValue:(parameter.initialValue === undefined ? null : parameter.initialValue),
            enumerationLabels:copied,isGlobal:!!parameter.isGlobal};
    });

    // BEGIN EMBEDDED command_model_read.js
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
    // END EMBEDDED command_model_read.js

    B.inspectCommandModel = guarded("inspectCommandModel", function () {
        return readCommandModel();
    });

    /* BEGIN FIXED EVENT GRAPH READ: also extracted by the Python fallback. */
    function readEventGraph(ref, cap, referenceLeafOnly, containerClose) {
        var event = studio.project.lookup(ref);
        if (!event) return {found:false};
        var nodes=[], edges=[], seen={}, queued={}, queue=[], problems=[], truncated=false, playlistObjects={}, visitedObjects={};
        function problem(o, key, error) {
            var label="<unreadable identity>";
            try {var diagnosticId=o && o.id;if(typeof diagnosticId==="string" && diagnosticId)label=diagnosticId;}catch(identityError){}
            problems.push(label + "." + key + ": " + String(error));
        }
        function val(o, key) {
            try { var value=o[key]; return value===undefined ? null : value; }
            catch (error) { problem(o,key,error); return null; }
        }
        function literalId(o) {
            if(!o)return null;
            var id=val(o,"id");
            if(typeof id!=="string" || !id){problem(o,"id","literal identity is unreadable");return null;}
            return id;
        }
        function path(o) {
            var id=literalId(o);if(id===null)return null;
            try {
                var reader=o.getPath;
                if(reader===undefined || reader===null)return id;
                if(typeof reader!=="function")throw Error("path reader is not callable");
                var value=reader.call(o);
                if(value===undefined || value===null)return id;
                if(typeof value!=="string" || !value)throw Error("literal path is unreadable");
                return value;
            } catch (error) { problem(o,"getPath",error); return id; }
        }
        function destinations(o, key) {
            try {
                var relation=o.relationships && o.relationships[key];
                if (relation) return relation.destinations || [];
                var direct=o[key];
                if (direct && direct.id) return [direct];
                if (direct && typeof direct.length === "number" && typeof direct !== "string") return direct;
                return [];
            } catch (error) { problem(o,key,error); return []; }
        }
        function properties(o) {
            var result={};
            try {
                var map=o.properties;
                if (!map) { problem(o,"properties","property map is unavailable"); return result; }
                for(var key in map) {
                    if (key==="toString" || key==="dump" || key==="parent" || /^ui/.test(key)
                            || ["cursorPosition","playheadPosition","isSelected"].indexOf(key)!==-1) continue;
                    var value=val(o,key);
                    if (value===null || typeof value==="string" || typeof value==="boolean") result[key]=value;
                    else if(typeof value==="number" && isFinite(value)) result[key]=value;
                    else if(Object.prototype.toString.call(value)==="[object Array]") {
                        var items=[], supported=true;
                        for(var vi=0;vi<value.length;vi++) {
                            var item=value[vi];
                            if(item===null || typeof item==="string" || typeof item==="boolean" || (typeof item==="number" && isFinite(item))) items.push(item);
                            else supported=false;
                        }
                        if(supported) result[key]=items; else problem(o,key,"unsupported property array");
                    } else problem(o,key,"unsupported or non-finite property value");
                }
            } catch(error) { problem(o,"properties",error); }
            return result;
        }
        function placementDestinations(o, key) {
            try {
                var relation=o.relationships && o.relationships[key], direct, rows;
                if(relation!==undefined && relation!==null) {
                    rows=relation.destinations;
                    if(Object.prototype.toString.call(rows)!=="[object Array]" || rows.length>1 ||
                            (relation.cardinality!==undefined && relation.cardinality!=="ToOne"))
                        throw Error("invalid ToOne placement relationship");
                    if(key==="playPercentage" || key==="objectBeingModulated" ||
                            (String(o.entity)==="PlayPercentage" && ["owner","sound"].indexOf(key)>=0)) {
                        direct=o[key];
                        if((rows.length===0 && direct!==undefined && direct!==null) ||
                                (rows.length===1 && (!direct || !rows[0] || direct.id!==rows[0].id || direct.entity!==rows[0].entity)))
                            throw Error("direct "+key+" and relationship destinations disagree");
                    }
                    return rows;
                }
                direct=o[key];
                if(direct===undefined || direct===null) return [];
                if(typeof direct!=="object" || !direct.id) throw Error("invalid placement destination");
                return [direct];
            } catch(error) { problem(o,key,error); return []; }
        }
        function observedPlaylistOrder(o) {
            var members=o.sounds, memberIds=[], memberSeen={};
            if(Object.prototype.toString.call(members)!=="[object Array]")
                throw Error("direct sounds array is unreadable; missing is not empty");
            if(members.length>cap){truncated=true;throw Error("sounds array exceeds graph budget");}
            for(var si=0;si<members.length;si++) {
                var member=members[si];
                if(!member || member.isValid!==true || typeof member.id!=="string" || !member.id
                        || typeof member.entity!=="string" || !member.entity || memberSeen[member.id])
                    throw Error("sounds array contains invalid or duplicate identities");
                memberSeen[member.id]=true;memberIds.push(member.id);
            }
            var relation=o.relationships && o.relationships.sounds;
            if(relation) {
                var memberDestinations=relation.destinations, relationIds=[];
                if(relation.cardinality!=="ToMany" || Object.prototype.toString.call(memberDestinations)!=="[object Array]")
                    throw Error("sounds ToMany metadata is unreadable");
                if(memberDestinations.length>cap){truncated=true;throw Error("sounds metadata exceeds graph budget");}
                for(var mi=0;mi<memberDestinations.length;mi++) {
                    var destination=memberDestinations[mi];
                    if(!destination || destination.isValid!==true || typeof destination.id!=="string" || !destination.id
                            || relationIds.indexOf(destination.id)>=0)
                        throw Error("sounds metadata has invalid or duplicate identities");
                    relationIds.push(destination.id);
                }
                var actual=relation.isOrdered===true?relationIds:relationIds.slice().sort(),
                    expected=relation.isOrdered===true?memberIds:memberIds.slice().sort();
                if(JSON.stringify(actual)!==JSON.stringify(expected))
                    throw Error("direct sounds and ToMany identities/order disagree");
            }
            return memberIds;
        }
        function observedWeightMembers(o) {
            var direct=o.playPercentages,relation=o.relationships && o.relationships.playPercentages;
            if(direct===undefined || direct===null)direct=[];
            if(Object.prototype.toString.call(direct)!=="[object Array]")throw Error("direct weight members are unreadable");
            function identities(rows) {
                if(Object.prototype.toString.call(rows)!=="[object Array]" || rows.length>cap) {
                    if(rows && rows.length>cap)truncated=true;
                    throw Error("weight members exceed budget or are unreadable");
                }
                var ids=[],unique={};
                for(var i=0;i<rows.length;i++) {
                    var row=rows[i];
                    if(!row || row.isValid!==true || typeof row.id!=="string" || !row.id || row.entity!=="PlayPercentage" || unique[row.id])
                        throw Error("weight members contain invalid or duplicate identities");
                    unique[row.id]=true;ids.push(row.id);
                }return ids.sort();
            }
            var directIds=identities(direct);
            if(relation && (relation.cardinality!=="ToMany" || JSON.stringify(identities(relation.destinations))!==JSON.stringify(directIds)))
                throw Error("direct weight members and ToMany identities disagree");
            return direct;
        }
        function verifyWeightRelationships() {
            // Whole graph CAS must not carry old reciprocal weight links after
            // a later getter changed them. Values/percentages are not ownership.
            for(var pass=0;pass<2;pass++)for(var id in visitedObjects)if(Object.prototype.hasOwnProperty.call(visitedObjects,id)) {
                var object=visitedObjects[id],entity=seen[id].entity,keys=[];
                if(["SingleSound","EventSound","MultiSound"].indexOf(entity)>=0)keys.push("playPercentage");
                if(entity==="MultiSound")keys.push("playPercentages");
                if(entity==="PlayPercentage")keys.push("owner","sound");
                for(var ki=0;ki<keys.length;ki++) {
                    var key=keys[ki];
                    try {
                        var rows=key==="playPercentages"?observedWeightMembers(object):placementDestinations(object,key);
                        var actual=rows.map(function(row){return JSON.stringify([String(row.id),String(row.entity)]);}).sort();
                        var expected=edges.filter(function(e){return e.source===id && e.relationship===key;}).map(function(e){
                            return JSON.stringify([e.target,seen[e.target].entity]);
                        }).sort();
                        if(JSON.stringify(actual)!==JSON.stringify(expected))throw Error("reciprocal weight relationship changed during graph inspection");
                    } catch(weightError) {problem(object,key,weightError);}
                }
            }
        }
        function add(o, traverse) {
            if (!o) return;
            var id=literalId(o),entity=val(o,"entity");
            if(id===null || typeof entity!=="string" || !entity) {
                problem(o,"identity","literal id/entity is unreadable");return false;
            }
            if (!seen[id]) {
                if (nodes.length >= cap) { truncated=true; return; }
                var row={id:id,entity:entity,path:path(o),page:null};
                visitedObjects[id]=o;
                var validity=val(o,"isValid");
                if(validity!==true) {
                    var diagnostic="unresolved";
                    try {
                        var rebound=studio.project.lookup(id);
                        if(rebound && rebound.id===id && rebound.entity===entity)
                            diagnostic=rebound.isValid===true?"live replacement":"invalid or unknown";
                    } catch(rebindError) { diagnostic="lookup failed"; }
                    problem(o,"isValid","visited graph object is dead or has unknown validity ("+
                        entity+", "+(validity===false?"false":"unknown")+", GUID lookup: "+diagnostic+")");
                }
                row.properties=properties(o);
                if(entity==="MultiSound") {
                    // Relationship edges are later sorted for stable hashing.
                    // Keep the observed authoring sequence separately: treating
                    // membership as a set loses observed playlist design.
                    row.playlist_sound_ids=null;
                    try {
                        row.playlist_sound_ids=observedPlaylistOrder(o);playlistObjects[id]=o;
                    } catch(orderError) {problem(o,"playlist_sound_ids",orderError);}
                }
                if(entity==="CommandSound") {
                    // The enum's integer is evidence, not a verified command
                    // meaning. Missing fields must not hash as a valid command.
                    var commandType=row.properties.commandType, targetValue=row.properties.targetValue;
                    if(typeof commandType!=="number" || !isFinite(commandType) || Math.floor(commandType)!==commandType)
                        problem(o,"commandType","required finite integer command property is unreadable");
                    if(typeof targetValue!=="number" || !isFinite(targetValue))
                        problem(o,"targetValue","required finite target value is unreadable");
                }
                row.kind=/Sound/.test(entity) ? "sound" : null;
                var fields=["name","start","length","isCutoff","maxVoices","attackTime","releaseTime",
                    "initialValue","peakValue","sustainValue","finalValue","holdTime","decayTime",
                    "propertyName","property","nameOfPropertyBeingModulated","triggerProbability","retriggerMode"];
                for(var i=0;i<fields.length;i++) {
                    var v=val(o,fields[i]);
                    if (v===null || typeof v==="string" || typeof v==="boolean" || (typeof v==="number" && isFinite(v))) row[fields[i]]=v;
                    else problem(o,fields[i],"non-scalar or non-finite property");
                }
                var audio=val(o,"audioFile"); row.audioFile=audio?path(audio):null; row.audioFileId=literalId(audio);
                var preset=destinations(o,"preset"); row.parameterId=preset.length===1?literalId(preset[0]):null;
                seen[id]=row; nodes.push(row);
            }
            if (traverse && !queued[id]) { queued[id]=true; queue.push(o); }
        }
        function link(o,key,d,traverse) {
            var sourceId=literalId(o),destinationId=literalId(d);
            if(sourceId===null || destinationId===null) { problem(o,key,"destination has no identity (literal identity required)"); return; }
            if (edges.length >= cap*32) { truncated=true; return; }
            if(add(d,traverse)===false)return;
            edges.push({source:sourceId,relationship:key,target:destinationId});
        }
        function verifyVisitedObjects() {
            // Bounded read fences, not an atomic SDK snapshot. Never omit a
            // dead/unknown leaf and still publish a supposedly complete graph.
            for(var pass=0;pass<2;pass++)for(var id in visitedObjects)if(Object.prototype.hasOwnProperty.call(visitedObjects,id)) {
                var object=visitedObjects[id],row=seen[id];
                try {
                    if(object.isValid!==true)throw Error("visited graph object no longer has proven live validity");
                    if(object.id!==row.id || object.entity!==row.entity || path(object)!==row.path)
                        throw Error("visited graph object identity/path changed during traversal");
                } catch(liveError) {problem(object,"liveness",liveError);}
            }
        }
        // Internal, fixed read-only leaf observation for ordered reference plans.
        // It shares the graph's exact node serializer and never traverses a leaf.
        if (referenceLeafOnly === true) {
            if (val(event,"isValid") !== true || ["AudioFile","MixerGroup","MixerMaster","Bank"].indexOf(val(event,"entity")) < 0)
                return {found:true,complete:false,truncated:false,problems:problems.concat(["not a live reference leaf"]),leafVersion:1,node:null};
            add(event,false);verifyVisitedObjects();
            return {found:true,complete:!truncated && problems.length===0,truncated:truncated,
                problems:problems,leafVersion:1,node:nodes.length===1?nodes[0]:null};
        }
        add(event,true);
        if (val(event,"entity")!=="Event" && val(event,"entity")!=="Snapshot") problems.push("reference is not an Event or Snapshot");
        var owned=["timeline","parameters","groupTracks","returnTracks","masterTrack","modules","modulators","automators",
            "automationCurves","automationPoints","actionSheets","parameterConditions","conditions",
            "sounds","playPercentages","markerTracks","markers","markerTrack","destination",
            "fadeInCurve","fadeOutCurve","startPoint","endPoint"];
        for(var qi=0;qi<queue.length && !truncated;qi++) {
            var owner=queue[qi],ownerEntity=val(owner,"entity");
            if(typeof ownerEntity!=="string" || !ownerEntity){problem(owner,"entity","literal entity is unreadable");continue;}
            // GroupTrack has no native name. Its reciprocal mixer owns that
            // value; retain the exact leaf in graph CAS without granting any
            // mixer write/rename or claiming its effects have been traversed.
            if(ownerEntity==="GroupTrack") {
                try {
                    function trackOne(object,field,type) {
                        var relation=object.relationships && object.relationships[field];
                        var rows=relation && relation.destinations, direct=object[field];
                        if(!relation || relation.cardinality!=="ToOne" || !rows || rows.length!==1 ||
                                !direct || direct.isValid!==true || direct.entity!==type ||
                                typeof direct.id!=="string" || !direct.id || !rows[0] ||
                                rows[0].isValid!==true || rows[0].entity!==type || rows[0].id!==direct.id)
                            throw Error("required reciprocal track mixer relationship is unreadable: "+field);
                        return direct;
                    }
                    var trackMixer=trackOne(owner,"mixerGroup","EventMixerGroup");
                    if(trackOne(trackMixer,"groupTrack","GroupTrack").id!==owner.id ||
                            typeof trackMixer.name!=="string" || !trackMixer.properties ||
                            !("name" in trackMixer.properties))
                        throw Error("track mixer name/owner evidence is unavailable");
                    link(owner,"mixerGroup",trackMixer,false);
                    link(trackMixer,"groupTrack",owner,false);
                } catch(trackReadError) {problem(owner,"mixerGroup",trackReadError);}
            }
            if(ownerEntity==="ReturnTrack") {
                try {
                    function returnOne(object,field,type) {
                        var relation=object.relationships && object.relationships[field];
                        var rows=relation && relation.destinations, direct=object[field];
                        if(!relation || relation.cardinality!=="ToOne" || !rows || rows.length!==1 ||
                                !direct || direct.isValid!==true || direct.entity!==type ||
                                typeof direct.id!=="string" || !direct.id || !rows[0] ||
                                rows[0].isValid!==true || rows[0].entity!==type || rows[0].id!==direct.id)
                            throw Error("required return track mixer relationship is unreadable: "+field);
                        return direct;
                    }
                    var returnMixer=returnOne(owner,"mixerReturn","EventMixerReturn");
                    if(typeof returnMixer.name!=="string" || !returnMixer.properties ||
                            !("name" in returnMixer.properties))
                        throw Error("return track mixer name evidence is unavailable");
                    link(owner,"mixerReturn",returnMixer,false);
                } catch(returnReadError) {problem(owner,"mixerReturn",returnReadError);}
            }
            for(var ri=0;ri<owned.length;ri++) {
                var key=owned[ri], ds=destinations(owner,key);
                if(key==="playPercentages" && ownerEntity==="MultiSound") {
                    try {ds=observedWeightMembers(owner);}catch(weightMemberError){problem(owner,key,weightMemberError);ds=[];}
                }
                for(var di=0;di<ds.length && !truncated;di++) link(owner,key,ds[di],true);
            }
            // Studio 2.03's SoundScatterer owns an internal MultiSound through
            // `sound`, not a direct `sounds` playlist. Never omit its producers.
            if(ownerEntity==="SoundScatterer") {
                var internal=destinations(owner,"sound");
                if(internal.length!==1 || !internal[0] || String(internal[0].entity)!=="MultiSound")
                    problem(owner,"sound","required internal MultiSound is unreadable");
                else {
                    var inverse=destinations(internal[0],"scattererOwner");
                    if(inverse.length!==1 || !inverse[0] || String(inverse[0].id)!==String(owner.id))
                        problem(owner,"sound","internal MultiSound scattererOwner disagrees");
                    link(owner,"sound",internal[0],true);
                }
            }
            var refs=["parameter","audioTrack","preset","audioFile","banks","objectBeingModulated"];
            if(containerClose===true) refs=refs.concat(["references","folder"]);
            // Sound.triggerConditions is the actual SDK relationship (not
            // `conditions`). Absence/unreadability cannot prove an unconditional
            // selector. Only verified ParameterCondition dependencies on
            // supported sounds can contribute to a complete graph.
            if(/Sound/.test(ownerEntity)) {
                try {
                    var triggerRelation=owner.relationships && owner.relationships.triggerConditions;
                    if(!triggerRelation || triggerRelation.cardinality!=="ToMany")
                        throw Error("triggerConditions ToMany metadata is unavailable");
                    var triggerRows=triggerRelation.destinations, directTriggers=owner.triggerConditions;
                    if(Object.prototype.toString.call(triggerRows)!=="[object Array]" ||
                            Object.prototype.toString.call(directTriggers)!=="[object Array]" ||
                            triggerRows.length!==directTriggers.length)
                        throw Error("triggerConditions destinations and direct list disagree");
                    if(triggerRows.length>cap || directTriggers.length>cap) {
                        truncated=true; throw Error("triggerConditions exceeds graph budget");
                    }
                    var triggerIds=[],directTriggerIds=[];
                    for(var tc=0;tc<triggerRows.length;tc++) {
                        var tr=triggerRows[tc],dt=directTriggers[tc];
                        if(!tr || !dt || tr.isValid!==true || dt.isValid!==true ||
                                typeof tr.id!=="string" || !tr.id || typeof dt.id!=="string" || !dt.id ||
                                typeof tr.entity!=="string" || !tr.entity || typeof dt.entity!=="string" || !dt.entity ||
                                typeof tr.isOfType!=="function" || tr.isOfType("TriggerCondition")!==true ||
                                typeof dt.isOfType!=="function" || dt.isOfType("TriggerCondition")!==true)
                            throw Error("triggerConditions contains an invalid or untyped condition");
                        var triggerKey=JSON.stringify([tr.id,tr.entity]),directTriggerKey=JSON.stringify([dt.id,dt.entity]);
                        if(triggerIds.indexOf(triggerKey)>=0 || directTriggerIds.indexOf(directTriggerKey)>=0)
                            throw Error("triggerConditions contains duplicate destinations");
                        triggerIds.push(triggerKey);directTriggerIds.push(directTriggerKey);
                    }
                    if(JSON.stringify(triggerIds.sort())!==JSON.stringify(directTriggerIds.sort()))
                        throw Error("triggerConditions direct and relationship identities disagree");
                    for(var tl=0;tl<triggerRows.length && !truncated;tl++) link(owner,"triggerConditions",triggerRows[tl],false);
                    for(var ci=0;ci<triggerRows.length && !truncated;ci++) {
                        var cond=triggerRows[ci];
                        if(cond.entity!=="ParameterCondition" ||
                                ["SingleSound","EventSound"].indexOf(ownerEntity)<0) {
                            problem(owner,"triggerConditions","condition subtype dependency graph is not yet qualified; writes are refused");
                            continue;
                        }
                        var param=cond.parameter, rel=cond.relationships && cond.relationships.parameter;
                        var dst=rel && rel.destinations, props=seen[cond.id].properties;
                        if(!param || param.isValid!==true || param.entity!=="GameParameter" ||
                                !rel || rel.cardinality!=="ToOne" || !Array.isArray(dst) || dst.length!==1 ||
                                !dst[0] || dst[0].id!==param.id || dst[0].entity!==param.entity || dst[0].isValid!==true ||
                                typeof props.minimum!=="number" || typeof props.maximum!=="number" ||
                                props.minimum>props.maximum || props.minimum!==cond.minimum || props.maximum!==cond.maximum ||
                                (cond.owner && (cond.owner.id!==owner.id || cond.owner.isValid!==true)))
                            throw Error("ParameterCondition has invalid owner, parameter binding or range");
                        link(cond,"parameter",param,false);
                        var dep=seen[param.id] && seen[param.id].properties;
                        if(!dep || typeof dep.minimum!=="number" || typeof dep.maximum!=="number" ||
                                dep.minimum>props.minimum || dep.maximum<props.maximum ||
                                dep.minimum!==param.minimum || dep.maximum!==param.maximum ||
                                cond.parameter.id!==param.id || cond.parameter.isValid!==true)
                            throw Error("ParameterCondition dependency bounds are not proven");
                    }
                } catch(triggerReadError) {problem(owner,"triggerConditions",triggerReadError);}
            }
            // CommandTarget is polymorphic (Event derives from it). Its optional
            // ToOne reference must be observed even though its contents are not
            // owned by this event. Never confuse missing evidence with null.
            if(ownerEntity==="CommandSound") {
                try {
                    if(owner.isValid!==true) throw Error("command is not a live object");
                    var commandRelation=owner.relationships && owner.relationships.commandTarget;
                    if(!commandRelation || commandRelation.cardinality!=="ToOne")
                        throw Error("commandTarget ToOne relationship metadata is unavailable");
                    var commandTargets=commandRelation.destinations, directCommandTarget=owner.commandTarget;
                    if(Object.prototype.toString.call(commandTargets)!=="[object Array]" || commandTargets.length>1)
                        throw Error("invalid commandTarget destinations");
                    if(commandTargets.length===0) {
                        if(directCommandTarget!==null) throw Error("empty commandTarget and direct reference disagree");
                    } else {
                        var commandTarget=commandTargets[0];
                        if(!commandTarget || commandTarget.isValid!==true ||
                                typeof commandTarget.id!=="string" || !commandTarget.id ||
                                typeof commandTarget.entity!=="string" || !commandTarget.entity ||
                                typeof commandTarget.isOfType!=="function" || commandTarget.isOfType("CommandTarget")!==true)
                            throw Error("required live CommandTarget type evidence is unreadable");
                        if(!directCommandTarget || directCommandTarget.isValid!==true ||
                                directCommandTarget.id!==commandTarget.id || directCommandTarget.entity!==commandTarget.entity ||
                                typeof directCommandTarget.isOfType!=="function" || directCommandTarget.isOfType("CommandTarget")!==true)
                            throw Error("direct CommandTarget and relationship destinations disagree");
                        link(owner,"commandTarget",commandTarget,false);
                    }
                } catch(commandReadError) {problem(owner,"commandTarget",commandReadError);}
            }
            // EventSound.event is a required reference, NOT owned contents.
            // Without it a target swap would leave the supposedly complete hash
            // unchanged. Read it strictly and never traverse the target Event.
            if(ownerEntity==="EventSound") {
                try {
                var eventTargets=placementDestinations(owner,"event");
                if(eventTargets.length!==1 || !eventTargets[0] ||
                        ["Event","Snapshot"].indexOf(String(eventTargets[0].entity))<0 ||
                        eventTargets[0].isValid!==true)
                    problem(owner,"event","required live Event reference is unreadable");
                else {
                    var directEvent=owner.event;
                    if(!directEvent || String(directEvent.id)!==String(eventTargets[0].id) ||
                            String(directEvent.entity)!==String(eventTargets[0].entity) || directEvent.isValid!==true)
                        problem(owner,"event","direct Event and relationship destinations disagree");
                    else link(owner,"event",eventTargets[0],false);
                }
                } catch(eventReadError) {problem(owner,"event",eventReadError);}
            }
            // Preserve reciprocal placement evidence, including contradictory
            // owner links; scalar editing must never infer absence from omission.
            var placement=[];
            if(["GroupTrack","Timeline","ParameterProxy"].indexOf(ownerEntity)>=0) placement.push("event");
            if(/Sound/.test(ownerEntity)) placement.push("owner");
            if(ownerEntity==="MultiSound") placement.push("scattererOwner");
            if(ownerEntity==="PlayPercentage") placement.push("owner", "sound");
            if(["SingleSound","EventSound","MultiSound"].indexOf(ownerEntity)>=0) placement.push("playPercentage");
            for(var pj=0;pj<placement.length;pj++) {
                var ps=placementDestinations(owner,placement[pj]);
                for(var pi=0;pi<ps.length && !truncated;pi++) link(owner,placement[pj],ps[pi],false);
            }
            for(var rj=0;rj<refs.length;rj++) {
                var refsKey=refs[rj], targets=(ownerEntity==="ADSRModulator" && refsKey==="objectBeingModulated")?
                    placementDestinations(owner,refsKey):destinations(owner,refsKey);
                for(var tj=0;tj<targets.length && !truncated;tj++) link(owner,refsKey,targets[tj],false);
            }
        }
        var mixer=val(event,"mixerInput"), output=mixer?val(mixer,"output"):null;
        if(output) { link(event,"output",output,false); var outputId=literalId(output);if(seen[outputId])seen[outputId].relation="output"; }
        // A track's module list does not identify the parameter sheet. Preserve all
        // edges first, then derive pages only from the actual sheet relationship.
        for(var ei=0;ei<edges.length;ei++) {
            var edge=edges[ei], source=seen[edge.source], target=seen[edge.target];
            if (!source || !target) continue;
            var sound=null, sheet=null;
            if(edge.relationship==="modules" && ["Timeline","ParameterProxy","ActionSheet"].indexOf(source.entity)!==-1) { sound=target; sheet=source; }
            if(edge.relationship==="parameter") { sound=source; sheet=target; }
            if(sound && sound.kind==="sound" && sheet) {
                var page=sheet.entity==="Timeline"?"timeline":(sheet.entity==="ParameterProxy"?"parameter":"unknown");
                if(sound.sheetId && sound.sheetId!==sheet.id) problems.push("sound belongs to multiple parameter sheets: "+sound.id);
                sound.sheetId=sheet.id; sound.page=page;
            }
        }
        // A traversal can itself encounter changed getters. Never publish an
        // earlier order after the live member array/metadata changed mid-read.
        Object.keys(playlistObjects).forEach(function(id){
            var object=playlistObjects[id];
            try {
                if(JSON.stringify(observedPlaylistOrder(object))!==JSON.stringify(seen[id].playlist_sound_ids))
                    throw Error("playlist order changed during graph inspection");
            } catch(orderError) {problem(object,"playlist_sound_ids",orderError);}
        });
        var eventSummary={id:literalId(event),path:path(event),maxVoices:val(event,"maxVoices")};
        verifyWeightRelationships();
        verifyVisitedObjects();
        return {found:true,event:eventSummary,
            nodes:nodes,edges:edges,problems:problems,truncated:truncated,graphVersion:2};
    }
    /* END FIXED EVENT GRAPH READ */

    B.inspectEventGraph = guarded("inspectEventGraph", function (input) {
        var cap = Number(input.maxNodes || 2000);
        if (!isFinite(cap) || cap < 1 || cap > 10000 || Math.floor(cap)!==cap)
            throw new BridgeError("E_BAD_ARGS", "maxNodes must be an integer in 1..10000");
        return readEventGraph(requireRef(input, "ref"), cap);
    });

    function canonicalJson(value) {
        // Matches Python json.dumps(ensure_ascii=True, sort_keys=True,
        // separators=(",", ":"), allow_nan=False) used by
        // FmodBackendAdapter.inspect_event_graph to hash reviewed envelopes.
        function fail(message) { throw new BridgeError("E_AMBIGUOUS", message); }
        function hex4(n) {
            var h = n.toString(16);
            while (h.length < 4) h = "0" + h;
            return h;
        }
        function encode(v) {
            if (v === null) return "null";
            var typ = typeof v;
            if (typ === "boolean") return v ? "true" : "false";
            if (typ === "number") {
                if (!isFinite(v)) fail("Event graph content is not finite JSON evidence");
                if (v === 0) return "0";
                if (Math.floor(v) === v && Math.abs(v) <= 9007199254740991) return String(v);
                return JSON.stringify(v);
            }
            if (typ === "string") {
                var out = "\"", i, c, lo;
                for (i = 0; i < v.length; i++) {
                    c = v.charCodeAt(i);
                    if (c >= 0xd800 && c <= 0xdbff) {
                        lo = v.charCodeAt(i + 1);
                        if (lo >= 0xdc00 && lo <= 0xdfff) {
                            out += "\\u" + hex4(c) + "\\u" + hex4(lo);
                            i += 1;
                            continue;
                        }
                        fail("Event graph content is not finite JSON evidence");
                    }
                    if (c === 0x22) out += "\\\"";
                    else if (c === 0x5c) out += "\\\\";
                    else if (c === 0x08) out += "\\b";
                    else if (c === 0x0c) out += "\\f";
                    else if (c === 0x0a) out += "\\n";
                    else if (c === 0x0d) out += "\\r";
                    else if (c === 0x09) out += "\\t";
                    else if (c < 0x20 || c >= 0x80) out += "\\u" + hex4(c);
                    else out += v.charAt(i);
                }
                return out + "\"";
            }
            if (Object.prototype.toString.call(v) === "[object Array]") {
                var items = [];
                for (var ai = 0; ai < v.length; ai++) items.push(encode(v[ai]));
                return "[" + items.join(",") + "]";
            }
            if (v && typ === "object") {
                var keys = Object.keys(v).sort(), parts = [], ki, key;
                for (ki = 0; ki < keys.length; ki++) {
                    key = keys[ki];
                    parts.push(encode(key) + ":" + encode(v[key]));
                }
                return "{" + parts.join(",") + "}";
            }
            fail("Event graph content is not finite JSON evidence");
        }
        return encode(value);
    }
    function sha256Utf8(text) {
        var h = [0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19];
        var k = [0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
            0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
            0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
            0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
            0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
            0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
            0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
            0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2];
        var block = [];
        function rr(x, n) { return (x >>> n) | (x << (32 - n)); }
        function hashByte(v) {
            block.push(v);
            if (block.length !== 64) return;
            var w = [], j, x, y, a = h[0], b = h[1], c = h[2], d = h[3], e = h[4], f = h[5], g = h[6], q = h[7];
            for (j = 0; j < 16; j++) w[j] = (block[4 * j] << 24) | (block[4 * j + 1] << 16) | (block[4 * j + 2] << 8) | block[4 * j + 3];
            for (j = 16; j < 64; j++) {
                x = w[j - 15]; y = w[j - 2];
                w[j] = (w[j - 16] + (rr(x, 7) ^ rr(x, 18) ^ (x >>> 3)) + w[j - 7] + (rr(y, 17) ^ rr(y, 19) ^ (y >>> 10))) >>> 0;
            }
            for (j = 0; j < 64; j++) {
                x = (q + (rr(e, 6) ^ rr(e, 11) ^ rr(e, 25)) + ((e & f) ^ ((~e) & g)) + k[j] + w[j]) >>> 0;
                y = ((rr(a, 2) ^ rr(a, 13) ^ rr(a, 22)) + ((a & b) ^ (a & c) ^ (b & c))) >>> 0;
                q = g; g = f; f = e; e = (d + x) >>> 0; d = c; c = b; b = a; a = (x + y) >>> 0;
            }
            var words = [a, b, c, d, e, f, g, q];
            for (j = 0; j < 8; j++) h[j] = (h[j] + words[j]) >>> 0;
            block = [];
        }
        var size = 0, i, v, lo;
        function byte(ch) { size += 1; hashByte(ch); }
        for (i = 0; i < text.length; i++) {
            v = text.charCodeAt(i);
            if (v >= 0xd800 && v <= 0xdbff) {
                lo = text.charCodeAt(++i);
                if (!(lo >= 0xdc00 && lo <= 0xdfff)) throw new BridgeError("E_AMBIGUOUS", "Event graph content is not finite JSON evidence");
                v = 0x10000 + ((v - 0xd800) << 10) + (lo - 0xdc00);
                byte(0xf0 | (v >>> 18)); byte(0x80 | ((v >>> 12) & 63)); byte(0x80 | ((v >>> 6) & 63)); byte(0x80 | (v & 63));
            } else if (v >= 0xdc00 && v <= 0xdfff) {
                throw new BridgeError("E_AMBIGUOUS", "Event graph content is not finite JSON evidence");
            } else if (v < 128) byte(v);
            else if (v < 2048) { byte(0xc0 | (v >>> 6)); byte(0x80 | (v & 63)); }
            else { byte(0xe0 | (v >>> 12)); byte(0x80 | ((v >>> 6) & 63)); byte(0x80 | (v & 63)); }
        }
        var bitLength = size * 8;
        hashByte(128);
        while (block.length !== 56) hashByte(0);
        [0, 0, 0, 0, (bitLength >>> 24) & 255, (bitLength >>> 16) & 255, (bitLength >>> 8) & 255, bitLength & 255].forEach(hashByte);
        return h.map(function (n) {
            var hex = n.toString(16);
            while (hex.length < 8) hex = "0" + hex;
            return hex;
        }).join("");
    }
    function reviewLiveEventGraph(payload, ref, cap) {
        // Official reviewed envelope, kept identical to FmodBackendAdapter.inspect_event_graph.
        // Does not invent a hash for an incomplete or truncated live graph.
        if (!payload || typeof payload !== "object") {
            return {found:false, ref:ref, complete:false, truncated:false, nodes:[], edges:[],
                graph_sha256:null, problems:["Event graph found evidence is missing or not a literal boolean"]};
        }
        if (payload.found === false) {
            return {found:false, ref:ref, complete:true, truncated:false, nodes:[],
                graph_sha256:null, problems:["event does not resolve"]};
        }
        if (payload.found !== true) {
            return {found:false, ref:ref, complete:false, truncated:false, nodes:[], edges:[],
                graph_sha256:null, problems:["Event graph found evidence is missing or not a literal boolean"]};
        }
        var problems = [];
        if (Object.prototype.toString.call(payload.problems) === "[object Array]"
                && payload.problems.every(function (p) { return typeof p === "string"; })) {
            for (var pi = 0; pi < payload.problems.length; pi++) problems.push(payload.problems[pi]);
        } else {
            problems.push("Event graph problem evidence is missing or unreadable");
        }
        function rows(field) {
            var value = payload[field];
            if (Object.prototype.toString.call(value) !== "[object Array]"
                    || value.some(function (row) { return !row || typeof row !== "object" || Object.prototype.toString.call(row) === "[object Array]"; })) {
                problems.push("Event graph " + field + " evidence is missing or unreadable");
                return [];
            }
            return value.slice();
        }
        function compare(fields) {
            return function (a, b) {
                for (var i = 0; i < fields.length; i++) {
                    var left = String((a && a[fields[i]]) || ""), right = String((b && b[fields[i]]) || "");
                    if (left < right) return -1;
                    if (left > right) return 1;
                }
                return 0;
            };
        }
        var nodes = rows("nodes").sort(compare(["entity", "path", "id"]));
        var edges = rows("edges").sort(compare(["source", "relationship", "target"]));
        if (typeof payload.graphVersion !== "number" || payload.graphVersion !== 2) {
            problems.push("Event graph reader schema is missing or unsupported");
        }
        if (!payload.event || typeof payload.event !== "object" || Object.prototype.toString.call(payload.event) === "[object Array]") {
            problems.push("Event graph root summary is missing or unreadable");
        }
        if (typeof payload.truncated !== "boolean") {
            problems.push("Event graph truncation evidence is missing or not a literal boolean");
        }
        if (nodes.length > cap) problems.push("Event graph reader exceeded its requested node bound");
        if (nodes.some(function (row) {
            return ["id", "entity", "path"].some(function (field) { return typeof row[field] !== "string" || !row[field]; });
        })) problems.push("Event graph node identity evidence is missing or unreadable");
        var nodeIds = {};
        nodes.forEach(function (row) {
            if (typeof row.id === "string" && row.id) nodeIds[row.id] = true;
        });
        if (Object.keys(nodeIds).length !== nodes.length) {
            problems.push("Event graph node identities are missing or duplicate");
        }
        edges.forEach(function (edge) {
            if (["source", "relationship", "target"].some(function (field) { return typeof edge[field] !== "string" || !edge[field]; })) {
                problems.push("Event graph edge evidence is missing or unreadable");
            } else if (!nodeIds[edge.source] || !nodeIds[edge.target]) {
                problems.push("Event graph contains dangling edge identities");
            }
        });
        var root = payload.event;
        if (root && typeof root === "object" && Object.prototype.toString.call(root) !== "[object Array]") {
            var roots = nodes.filter(function (row) {
                return row.id === root.id && (row.entity === "Event" || row.entity === "Snapshot");
            });
            if (typeof root.id !== "string" || typeof root.path !== "string" || roots.length !== 1 || roots[0].path !== root.path) {
                problems.push("Event graph root summary disagrees with its exact Event or Snapshot node");
            }
        }
        nodes.forEach(function (node) {
            if (node.entity === "MultiSound") {
                try { scalarPlaylistOrder({nodes: nodes, edges: edges}, node.id); }
                catch (exc) { problems.push(String(exc && exc.message ? exc.message : exc)); }
            }
        });
        var graph = {event: payload.event, nodes: nodes, edges: edges, graph_version: 2};
        var encoded = null;
        try { encoded = canonicalJson(graph); }
        catch (jsonError) {
            encoded = null;
            problems.push("Event graph content is not finite JSON evidence");
        }
        var complete = payload.truncated === false && problems.length === 0;
        var result = {
            found: true,
            ref: ref,
            event: payload.event,
            nodes: nodes,
            complete: complete,
            truncated: payload.truncated === true,
            edges: edges,
            graph_version: 2,
            omitted_count: (payload.omittedCount === undefined ? null : payload.omittedCount),
            problems: problems,
            parameter_selector: nodes.some(function (row) { return row.entity === "ParameterProxy"; })
        };
        if (complete) result.graph_sha256 = sha256Utf8(encoded);
        else {
            result.graph_sha256 = null;
            if (payload.truncated) result.problems.push("event graph exceeded max_nodes; writes are refused");
        }
        return result;
    }

    B.inspectReviewedEventGraph = guarded("inspectReviewedEventGraph", function (input) {
        var cap = Number(input.maxNodes || 2000);
        if (!isFinite(cap) || cap < 1 || cap > 10000 || Math.floor(cap) !== cap)
            throw new BridgeError("E_BAD_ARGS", "maxNodes must be an integer in 1..10000");
        var ref = requireRef(input, "ref");
        return reviewLiveEventGraph(readEventGraph(ref, cap), ref, cap);
    });



    B.inspectMasterEffectChain = guarded("inspectMasterEffectChain", function(input) {
        // Official 2.03.14 Event.masterTrack.mixerGroup.effectChain census only.
        // EventMixerMaster is the documented master-track mixer. This does not
        // walk EventMixer, group-track mixers, plugin internals, AudioTable, or MixerMaster.
        var project=studio.project, workspace=project && project.workspace;
        if(!project || !workspace || workspace.isValid!==true || !GUID_RE.test(String(workspace.id)))
            throw new BridgeError("E_STUDIO_ERROR","master effect chain needs a live bound workspace");
        var ref=input && input.ref;
        if(typeof ref!=="string" || !ref || ref.length>32768)
            throw new BridgeError("E_BAD_ARGS","master effect chain needs an Event ref");
        function collect() {
            var event=studio.project.lookup(ref);
            if(!event || event.isValid!==true || String(event.entity)!=="Event" || !GUID_RE.test(String(event.id)))
                throw new BridgeError("E_STUDIO_ERROR","master effect chain Event is missing or invalid");
            var master=event.masterTrack;
            if(!master || master.isValid!==true || String(master.entity)!=="MasterTrack" || !GUID_RE.test(String(master.id)))
                throw new BridgeError("E_STUDIO_ERROR","Event.masterTrack is missing or not a MasterTrack");
            var mixer=master.mixerGroup;
            if(!mixer || mixer.isValid!==true || String(mixer.entity)!=="EventMixerMaster" || !GUID_RE.test(String(mixer.id)))
                throw new BridgeError("E_STUDIO_ERROR","MasterTrack.mixerGroup is not a live EventMixerMaster");
            var masterLink=master.relationships && master.relationships.mixerGroup;
            if(!masterLink || masterLink.cardinality!=="ToOne" || !masterLink.destinations ||
                    masterLink.destinations.length!==1 || String(masterLink.destinations[0].id)!==String(mixer.id))
                throw new BridgeError("E_STUDIO_ERROR","MasterTrack.mixerGroup relationship disagrees with the direct mixer");
            var chain=mixer.effectChain;
            if(!chain || chain.isValid!==true || String(chain.entity)!=="MixerBusEffectChain" || !GUID_RE.test(String(chain.id)))
                throw new BridgeError("E_STUDIO_ERROR","EventMixerMaster.effectChain is missing or invalid");
            var chainLink=mixer.relationships && mixer.relationships.effectChain;
            if(!chainLink || chainLink.cardinality!=="ToOne" || !chainLink.destinations ||
                    chainLink.destinations.length!==1 || String(chainLink.destinations[0].id)!==String(chain.id))
                throw new BridgeError("E_STUDIO_ERROR","EventMixerMaster.effectChain relationship disagrees with the direct chain");
            var rel=chain.relationships && chain.relationships.effects;
            var direct=chain.effects;
            if(!rel || rel.cardinality!=="ToMany" || typeof rel.isOrdered!=="boolean" ||
                    Object.prototype.toString.call(rel.destinations)!=="[object Array]" ||
                    Object.prototype.toString.call(direct)!=="[object Array]")
                throw new BridgeError("E_STUDIO_ERROR","MixerBusEffectChain.effects contract is unavailable");
            if(direct.length!==rel.destinations.length || direct.length>256)
                throw new BridgeError("E_STUDIO_ERROR","MixerBusEffectChain.effects membership is unreadable or over budget");
            var effects=[], seen={};
            for(var i=0;i<direct.length;i++) {
                var effect=direct[i], meta=rel.destinations[i];
                if(!effect || effect.isValid!==true || !GUID_RE.test(String(effect.id)) ||
                        !meta || String(meta.id)!==String(effect.id) || String(meta.entity)!==String(effect.entity))
                    throw new BridgeError("E_STUDIO_ERROR","MixerBusEffectChain.effects identities disagree");
                var id=String(effect.id).toLowerCase();
                if(seen[id]) throw new BridgeError("E_STUDIO_ERROR","MixerBusEffectChain.effects has a duplicate identity");
                seen[id]=true;
                var owner=effect.owner, ownerRel=effect.relationships && effect.relationships.owner;
                var rels={};
                // Official docs do not require MixerEffect.owner. If the live
                // object or relationship is present, it must be this chain;
                // never adopt an external bus or another strip. Absence is not
                // invented. Membership remains chain.effects.
                if(owner!==undefined && owner!==null) {
                    if(owner.isValid!==true || String(owner.id)!==String(chain.id))
                        throw new BridgeError("E_STUDIO_ERROR","effect owner is present but is not this MixerBusEffectChain");
                    rels.owner={cardinality:"ToOne",ordered:false,destinations:[String(chain.id).toLowerCase()]};
                }
                if(ownerRel!==undefined && ownerRel!==null) {
                    if(ownerRel.cardinality!=="ToOne" || !ownerRel.destinations ||
                            ownerRel.destinations.length!==1 || String(ownerRel.destinations[0].id)!==String(chain.id))
                        throw new BridgeError("E_STUDIO_ERROR","effect owner relationship is present but is not this MixerBusEffectChain");
                    rels.owner={cardinality:"ToOne",ordered:false,destinations:[String(chain.id).toLowerCase()]};
                }
                if(String(effect.entity)==="PluginEffect") {
                    var plugin=effect.plugin, pluginRel=effect.relationships && effect.relationships.plugin;
                    var pluginId=null;
                    if(plugin!==undefined && plugin!==null) {
                        if(plugin.isValid!==true || !GUID_RE.test(String(plugin.id)) || String(plugin.entity)!=="Plugin")
                            throw new BridgeError("E_STUDIO_ERROR","PluginEffect.plugin is not a live official Plugin");
                        pluginId=String(plugin.id);
                    }
                    if(pluginRel!==undefined && pluginRel!==null) {
                        if(pluginRel.cardinality!=="ToOne" || !pluginRel.destinations || pluginRel.destinations.length!==1
                                || !GUID_RE.test(String(pluginRel.destinations[0].id)))
                            throw new BridgeError("E_STUDIO_ERROR","PluginEffect.plugin relationship is unreadable");
                        var relPluginId=String(pluginRel.destinations[0].id);
                        if(pluginId && relPluginId.toLowerCase()!==pluginId.toLowerCase())
                            throw new BridgeError("E_STUDIO_ERROR","PluginEffect.plugin relationship disagrees with the direct plugin");
                        pluginId=pluginId||relPluginId;
                    }
                    if(pluginId)
                        rels.plugin={cardinality:"ToOne",ordered:false,destinations:[pluginId.toLowerCase()]};
                    // Record the official Plugin identity only. Do not adopt
                    // Plugin.pluginParameters or other plugin-internal nodes.
                }
                effects.push({
                    id:id,
                    entity:String(effect.entity),
                    isValid:true,
                    relationships:rels
                });
            }
            function oneRel(destId) {
                return {cardinality:"ToOne",ordered:false,destinations:[String(destId).toLowerCase()]};
            }
            function manyRel(rows) {
                var destinations=[];
                for(var ei=0;ei<rows.length;ei++) destinations.push(rows[ei].id);
                return {cardinality:"ToMany",ordered:true,destinations:destinations};
            }
            var nodes=[
                {id:String(event.id).toLowerCase(),entity:"Event",isValid:true,path:(typeof event.getPath==="function"?String(event.getPath()):String(event.id)),
                    relationships:{masterTrack:oneRel(master.id)}},
                {id:String(master.id).toLowerCase(),entity:"MasterTrack",isValid:true,
                    relationships:{mixerGroup:oneRel(mixer.id)}},
                {id:String(mixer.id).toLowerCase(),entity:"EventMixerMaster",isValid:true,
                    relationships:{effectChain:oneRel(chain.id)}},
                {id:String(chain.id).toLowerCase(),entity:"MixerBusEffectChain",isValid:true,
                    relationships:{effects:manyRel(effects)}}
            ];
            for(var xi=0;xi<effects.length;xi++) nodes.push(effects[xi]);
            return {
                schema:1,
                kind:"fmod-master-effect-chain-v1",
                complete:true,
                observed_stable:true,
                truncated:false,
                problems:[],
                project_path:String(project.filePath||""),
                project_file:String(project.filePath||""),
                workspace_id:String(workspace.id).toLowerCase(),
                nodes:nodes
            };
        }
        var first=collect(), second=collect();
        if(JSON.stringify(first)!==JSON.stringify(second))
            throw new BridgeError("E_AMBIGUOUS","master effect chain changed during inspection");
        return first;
    });

    B.inspectTagNamespace = guarded("inspectTagNamespace", function(input) {
        // Official 2.03.14 Entity.findInstances census of project.model.Tag.
        // Used only for workspace.addTag CAS / readback. No Event binding.
        var project=studio.project, workspace=project && project.workspace;
        if(!project || !workspace || workspace.isValid!==true || !GUID_RE.test(String(workspace.id)))
            throw new BridgeError("E_STUDIO_ERROR","Tag namespace needs a live bound workspace");
        var model=project.model && project.model.Tag;
        if(!model || typeof model.findInstances!=="function")
            throw new BridgeError("E_STUDIO_ERROR","official project.model.Tag.findInstances is unavailable");
        var objects=model.findInstances({includeDerivedTypes:false}), tags=[], seen={};
        if(!objects || typeof objects.length!=="number" || objects.length<0 || objects.length>10000 || Math.floor(objects.length)!==objects.length)
            throw new BridgeError("E_STUDIO_ERROR","Tag namespace census is unreadable");
        for(var i=0;i<objects.length;i++) {
            var obj=objects[i];
            if(!obj || obj.isValid!==true) continue;
            if(String(obj.entity)!=="Tag" || typeof obj.name!=="string" || !obj.name || !GUID_RE.test(String(obj.id)))
                throw new BridgeError("E_STUDIO_ERROR","Tag namespace census has an invalid live Tag");
            var id=String(obj.id).toLowerCase();
            if(seen[id]) throw new BridgeError("E_STUDIO_ERROR","Tag namespace census has a duplicate identity");
            seen[id]=true;
            tags.push({id:id,entity:"Tag",name:obj.name,isValid:true});
        }
        tags.sort(function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;});
        var names={};
        for(var ni=0;ni<tags.length;ni++) {
            if(names[tags[ni].name]) throw new BridgeError("E_STUDIO_ERROR","Tag namespace census has a duplicate official name");
            names[tags[ni].name]=true;
        }
        return {
            schema:1,
            kind:"fmod-tag-namespace-v1",
            complete:true,
            observed_stable:true,
            project_path:String(project.filePath||""),
            project_file:String(project.filePath||""),
            workspace_id:String(workspace.id).toLowerCase(),
            tags:tags
        };
    });


    /* ---------------------------------------------------------------- session */

    /* BEGIN FIXED EVENT REFERENCE CENSUS */
/* Fixed read-only AudioFile/SingleSound inverse census and Event search contexts.
 * This does not inspect external code, infer ownership, or authorize file writes.
 */
function readAudioConsumers(cap, includeDependencies) {
    var p=studio.project, problems=[], truncated=false, visits=0;
    var identity={project_path:p.filePath,workspace_id:String(p.workspace.id).toLowerCase()};
    function fail(message) {throw Error(message);}
    function count(n) {
        visits+=n;
        if(visits>cap*32) {truncated=true;fail("consumer census work budget exceeded");}
    }
    function live(o) {
        if(!o || o.isValid!==true || !o.id || !o.entity) fail("unreadable consumer object");
        return o;
    }
    function id(o) {return String(live(o).id).toLowerCase();}
    function array(value) {
        if(!value || typeof value==="string" || typeof value.length!=="number"
                || value.length<0 || Math.floor(value.length)!==value.length) fail("unreadable census array");
        if(value.length>cap) {truncated=true;fail("consumer census limit exceeded");}
        count(value.length); return value;
    }
    function instances(name,context) {
        var model=p.model[name];
        if(!model || typeof model.findInstances!=="function") fail("missing consumer model: "+name);
        var options={includeDerivedTypes:true};
        if(context) options.searchContext=context;
        var values=array(model.findInstances(options)), out=[], seen={};
        for(var i=0;i<values.length;i++) {
            var o=values[i];
            if(o && o.isValid===false) continue; // explicit tombstones, not unknown validity
            var key=id(o);
            // Official 2.03.14 EventSound.findInstances({includeDerivedTypes:true})
            // also returns SnapshotModule, the Snapshot Instrument derived type
            // documented under model.EventSound. Accept only that exact type when
            // isOfType("EventSound")===true; do not invent other derived factories.
            var allowedDerived=(includeDependencies===true && name==="Event"
                && String(o.entity)==="Snapshot" && typeof o.isOfType==="function" && o.isOfType("Event")===true)
                || (includeDependencies===true && name==="EventSound"
                && String(o.entity)==="SnapshotModule" && typeof o.isOfType==="function" && o.isOfType("EventSound")===true);
            if(String(o.entity)!==name && !allowedDerived)
                fail("unsupported derived consumer entity: "+o.entity);
            if(seen[key]) fail("duplicate census object");
            seen[key]=true; out.push(o);
        }
        out.sort(function(a,b){return id(a)<id(b)?-1:1;}); return out;
    }
    function relation(o,key,cardinality) {
        var r=o.relationships && o.relationships[key];
        if(!r || r.cardinality!==cardinality || typeof r.isOrdered!=="boolean") fail("unreadable consumer relationship: "+key);
        var ds=array(r.destinations), out=[], seen={};
        if(cardinality==="ToOne" && ds.length>1) fail("invalid ToOne consumer relation");
        for(var i=0;i<ds.length;i++) {
            var identifier=id(ds[i]);
            if(seen[identifier]) fail("duplicate relationship destination");
            seen[identifier]=true; out.push(identifier);
        }
        out.sort(); return out;
    }
    function text(o,method) {
        if(typeof o[method]!=="function") fail("missing consumer path getter: "+method);
        var v=o[method]();
        if(typeof v!=="string" || !v || v.length>32768) fail("invalid consumer path");
        return v;
    }
    function commandInverse(event) {
        var r=event.relationships && event.relationships.commandSounds, direct=event.commandSounds;
        if(!r || Object.prototype.toString.call(r.destinations)!=="[object Array]" ||
                Object.prototype.toString.call(direct)!=="[object Array]") fail("Event.commandSounds arrays unavailable");
        var expected=relation(event,"commandSounds","ToMany"), actual=[], seen={};
        array(direct);
        for(var i=0;i<direct.length;i++) {
            var member=live(direct[i]), key=id(member);
            if(String(member.entity)!=="CommandSound" || seen[key]) fail("invalid direct command inverse member");
            seen[key]=true;actual.push(key);
        }
        for(var j=0;j<r.destinations.length;j++)
            if(String(live(r.destinations[j]).entity)!=="CommandSound")fail("invalid command inverse member type");
        actual.sort();
        if(JSON.stringify(actual)!==JSON.stringify(expected))fail("Event.commandSounds direct and relationship disagree");
        return expected;
    }
    function assetPaths(asset) {
        // Asset has getAssetPath/getAbsoluteAssetPath, not a general getPath.
        // A typed alias is evidence only after resolving back to this live GUID.
        var relative=text(asset,"getAssetPath").replace(/\\/g,"/"), parts=relative.split("/");
        for(var i=0;i<parts.length;i++)
            if(!parts[i] || parts[i]==="." || parts[i]===".." || /[:\x00]/.test(parts[i]))
                fail("invalid relative AudioFile asset path");
        var path="asset:/"+relative;
        if(typeof p.lookup!=="function")fail("AudioFile path lookup unavailable");
        var resolved=live(p.lookup(path));
        if(id(resolved)!==id(asset) || String(resolved.entity)!=="AudioFile")
            fail("AudioFile virtual path resolves to a different identity/type");
        return {path:path,relative:relative,absolute:text(asset,"getAbsoluteAssetPath")};
    }
    function commandTarget(instrument) {
        var r=instrument.relationships && instrument.relationships.commandTarget;
        if(!r || Object.prototype.toString.call(r.destinations)!=="[object Array]")fail("CommandSound.commandTarget contract unavailable");
        var expected=relation(instrument,"commandTarget","ToOne"), direct=instrument.commandTarget;
        if(!expected.length) {
            if(direct!==null)fail("unassigned command target must be explicitly null");
        } else {
            var target=live(r.destinations[0]);live(direct);
            if(typeof target.isOfType!=="function" || target.isOfType("CommandTarget")!==true ||
                    typeof direct.isOfType!=="function" || direct.isOfType("CommandTarget")!==true ||
                    id(direct)!==id(target) || String(direct.entity)!==String(target.entity))
                fail("CommandSound.commandTarget direct/type evidence disagrees");
        }
    }
    function collect() {
        var audio=instances("AudioFile"), sounds=instances("SingleSound"), events=instances("Event");
        var eventSounds=includeDependencies===true?instances("EventSound"):[],
            commands=includeDependencies===true?instances("CommandSound"):[],
            banks=includeDependencies===true?instances("Bank"):[];
        if(audio.length+sounds.length+events.length+eventSounds.length+commands.length+banks.length>cap)
            {truncated=true;fail("total consumer node limit exceeded");}
        var result={audio_files:[],sounds:[],events:[]}, serialized=0;
        if(includeDependencies===true) {result.event_instruments=[];result.banks=[];}
        function append(list,row) {
            serialized+=JSON.stringify(row).length;
            if(serialized>1500000) {truncated=true;fail("consumer evidence byte budget exceeded");}
            list.push(row);
        }
        for(var a=0;a<audio.length;a++) {
            var paths=assetPaths(audio[a]);
            append(result.audio_files,{id:id(audio[a]),path:paths.path,asset_path:paths.relative,
                absolute_path:paths.absolute,sound_ids:relation(audio[a],"sounds","ToMany")});
        }
        for(var s=0;s<sounds.length;s++) {
            var refs=relation(sounds[s],"audioFile","ToOne");
            append(result.sounds,{id:id(sounds[s]),audio_file_id:refs.length?refs[0]:null});
        }
        for(var e=0;e<events.length;e++) {
            var children=instances("SingleSound",events[e]), ids=[];
            for(var c=0;c<children.length;c++) ids.push(id(children[c]));
            var eventRow={id:id(events[e]),path:text(events[e],"getPath"),sound_ids:ids};
            if(includeDependencies===true) {
                eventRow.entity=String(events[e].entity);
                eventRow.bank_ids=relation(events[e],"banks","ToMany");
                eventRow.reference_ids=relation(events[e],"references","ToMany");
                eventRow.command_reference_ids=commandInverse(events[e]);
                eventRow.instrument_ids=[];
                var contextual=instances("EventSound",events[e]).concat(instances("CommandSound",events[e]));
                for(var ci=0;ci<contextual.length;ci++) eventRow.instrument_ids.push(id(contextual[ci]));
                eventRow.instrument_ids.sort();
            }
            append(result.events,eventRow);
        }
        if(includeDependencies===true) {
            var instruments=eventSounds.concat(commands);
            instruments.sort(function(a,b){return id(a)<id(b)?-1:1;});
            for(var ni=0;ni<instruments.length;ni++) {
                var instrument=instruments[ni], links=[], map=instrument.relationships;
                if(String(instrument.entity)==="CommandSound")commandTarget(instrument);
                if(!map || typeof map!=="object") fail("event instrument relationships unavailable");
                var keys=[];
                for(var key in map) {
                    if(["parent","toString","dump"].indexOf(key)!==-1) continue;
                    count(1);keys.push(key);
                }
                keys.sort();
                var contracts={}, pendingChars=0;
                for(var rk=0;rk<keys.length;rk++) {
                    var name=keys[rk], rel=map[name];
                    if(!rel || ["ToOne","ToMany"].indexOf(rel.cardinality)===-1) fail("unknown event reference cardinality");
                    // Validate every declared relationship, not just guessed target fields.
                    relation(instrument,name,rel.cardinality);
                    var ds=array(rel.destinations), refs=[];
                    for(var di=0;di<ds.length;di++) {
                        var dest=live(ds[di]), destId=id(dest), entity=String(dest.entity);
                        refs.push({id:destId,entity:entity});
                        if(entity==="Event" || entity==="Snapshot") links.push({relationship:name,target_id:destId});
                    }
                    if(!rel.isOrdered) refs.sort(function(a,b){return a.id<b.id?-1:1;});
                    contracts[name]={cardinality:rel.cardinality,ordered:rel.isOrdered,destinations:refs};
                    pendingChars+=JSON.stringify(contracts[name]).length;
                    if(serialized+pendingChars>1500000) {truncated=true;fail("event relationship text budget exceeded");}
                }
                if((String(instrument.entity)==="EventSound" || String(instrument.entity)==="SnapshotModule")
                    && (!contracts.event || contracts.event.cardinality!=="ToOne"))
                    fail("EventSound.event contract unavailable");
                links.sort(function(a,b){var x=a.relationship+":"+a.target_id,y=b.relationship+":"+b.target_id;return x<y?-1:x>y?1:0;});
                append(result.event_instruments,{id:id(instrument),entity:String(instrument.entity),
                    relationships:contracts,event_references:links});
            }
            for(var bi=0;bi<banks.length;bi++) append(result.banks,{id:id(banks[bi]),path:text(banks[bi],"getPath"),
                event_ids:relation(banks[bi],"events","ToMany")});
        }
        if(JSON.stringify(result).length>1500000) {truncated=true;fail("consumer evidence byte budget exceeded");}
        return result;
    }
    var result={audio_files:[],sounds:[],events:[]};
    try {
        result=collect();
        var again=collect();
        if(JSON.stringify(result)!==JSON.stringify(again)) fail("consumer census changed during inspection");
        if(p.filePath!==identity.project_path || String(p.workspace.id).toLowerCase()!==identity.workspace_id)
            fail("project changed during consumer inspection");
    } catch(error) {problems.push(String(error));}
    result.schema=includeDependencies===true?2:1; result.project_path=identity.project_path; result.workspace_id=identity.workspace_id;
    result.truncated=truncated; result.problems=problems;
    return result;
}
    /* END FIXED EVENT REFERENCE CENSUS */
    /* BEGIN FIXED EVENT REFERENCE RUNTIME */
/* Fixed EventSound reference transaction. The host supplies only trusted SDK
 * readers/resolvers; model input supplies JSON, never callbacks or JavaScript.
 * This memory journal is NOT the Python durable journal/Token/Metadata boundary.
 */
function createEventReferenceRuntime(suppliedScope, suppliedContract, env) {
    var LIMIT=4194304, GUID=/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/;
    function fail(message,detail) {var e=env.error?env.error(message,detail||null):new Error(message);e.code="E_AMBIGUOUS";e.detail=detail||null;throw e;}
    function copy(value) {var text=JSON.stringify(value);if(!text||text.length>LIMIT)fail("Event reference evidence exceeds budget");return JSON.parse(text);}
    function same(a,b) {return env.canonical(a)===env.canonical(b);}
    function message(e) {try{return String(e&&e.message!==undefined?e.message:e);}catch(ignored){return "Unreadable Event reference exception";}}
    function object(value) {return value&&typeof value==="object"&&Object.prototype.toString.call(value)!=="[object Array]";}
    function keys(value,expected) {if(!object(value)||!same(Object.keys(value).sort(),expected.slice().sort()))fail("Event reference object shape mismatch");}
    function array(value) {if(Object.prototype.toString.call(value)!=="[object Array]"||value.length>20000)fail("Event reference array unavailable or excessive");return value;}
    function id(value) {if(typeof value!=="string"||!GUID.test(value))fail("Event reference requires a canonical GUID");return value;}
    function ids(value) {var seen={},out=[];array(value).forEach(function(v){id(v);if(seen[v])fail("Duplicate Event reference GUID");seen[v]=true;out.push(v);});return out.sort();}
    function rows(value) {var out={},list=array(value);list.forEach(function(row){if(!object(row)||out[id(row.id)])fail("Duplicate or malformed Event reference row");out[row.id]=row;});return out;}
    function scope(value) {
        keys(value,["schema","project_path","workspace_id","source","owner_event","existing_objects","event_refs","affected_event_ids","affected_bank_ids","deletions"]);
        if(value.schema!==1||typeof value.project_path!=="string"||!value.project_path)fail("Event reference authority schema/path unavailable");
        var out=copy(value),seen={};["workspace_id","source","owner_event"].forEach(function(k){id(out[k]);});
        ["event_refs","affected_event_ids","affected_bank_ids","deletions"].forEach(function(k){out[k]=ids(out[k]);});
        if(out.deletions.length)fail("Event reference deletion permission is forbidden");
        array(out.existing_objects).forEach(function(row){
            keys(row,["ref","allowed_fields"]);id(row.ref);if(seen[row.ref])fail("Duplicate field grant");seen[row.ref]=true;
            var fs=array(row.allowed_fields);if(fs.length>2)fail("Too many Event reference fields");
            fs.forEach(function(f,i){if(["event","references"].indexOf(f)<0||fs.indexOf(f)!==i)fail("Unsupported Event reference field");});fs.sort();
        });
        out.existing_objects.sort(function(a,b){return a.ref<b.ref?-1:a.ref>b.ref?1:0;});return out;
    }
    var grant=scope(suppliedScope),contract=copy(suppliedContract);
    if(contract.schema!==1||!same(grant,scope(contract.authorization_scope))||typeof contract.contract_sha256!=="string"||!/^[0-9a-f]{64}$/.test(contract.contract_sha256))
        fail("Event reference contract is not bound to the independent scope");
    var resolved=contract.resolved,identity=contract.project_identity;
    keys(resolved,["owner","instrument","previous","destination"]);
    Object.keys(resolved).forEach(function(k){keys(resolved[k],["id","entity","path"]);id(resolved[k].id);
        var allowed=k==="instrument"?["EventSound"]:k==="owner"?["Event"]:["Event","Snapshot"];
        if(allowed.indexOf(resolved[k].entity)<0||typeof resolved[k].path!=="string"||!resolved[k].path)fail("Event reference resolved type/path mismatch");
        if((k==="previous"||k==="destination")&&resolved[k].entity==="Snapshot"&&resolved[k].path!==resolved[k].id&&resolved[k].path.indexOf("snapshot:/")!==0)
            fail("Snapshot EventSound.event path must use snapshot:/ or the literal GUID");
        if((k==="previous"||k==="destination")&&resolved[k].entity==="Event"&&resolved[k].path!==resolved[k].id&&resolved[k].path.indexOf("event:/")!==0)
            fail("Event EventSound.event path must use event:/ or the literal GUID");});
    var source=resolved.instrument.id,owner=resolved.owner.id,previous=resolved.previous.id,destination=resolved.destination.id;
    var roots=Object.keys((function(){var r={};r[owner]=true;r[previous]=true;r[destination]=true;return r;})()).sort();
    if(grant.source!==source||grant.owner_event!==owner||grant.project_path!==identity.project_path||grant.workspace_id!==identity.workspace_id)
        fail("Event reference authority source/owner/project mismatch");
    var cap=contract.request.max_nodes;
    if(typeof cap!=="number"||Math.floor(cap)!==cap||cap<1||cap>10000)fail("Event reference graph budget invalid");
    var fieldGrants={};grant.existing_objects.forEach(function(row){fieldGrants[row.ref]=row.allowed_fields;});
    function allowedField(ref,field) {if(!fieldGrants[ref]||fieldGrants[ref].indexOf(field)<0)fail("Independent Event reference field grant missing: "+field);}
    allowedField(source,"event");
    [previous,destination].forEach(function(ref){if(grant.event_refs.indexOf(ref)<0)fail("Independent Event target use grant missing");});
    if(previous!==destination){allowedField(previous,"references");allowedField(destination,"references");}
    if(contract.no_op!==(previous===destination))fail("Event reference no-op contract mismatch");
    function census(raw) {
        if(!raw||raw.schema!==2||raw.truncated!==false||!raw.problems||raw.problems.length)fail("Event dependency census incomplete");
        var out={};["schema","project_path","workspace_id","audio_files","sounds","events","event_instruments","banks"].forEach(function(k){out[k]=copy(raw[k]);});
        if(out.project_path!==identity.project_path||out.workspace_id!==identity.workspace_id)fail("Event census project changed");
        ["audio_files","sounds","events","event_instruments","banks"].forEach(function(k){rows(out[k]);out[k].sort(function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;});});
        out.audio_files.forEach(function(row){row.sound_ids=ids(row.sound_ids);if(typeof row.asset_path!=="string")fail("Audio path unreadable");row.asset_path=row.asset_path.replace(/\\/g,"/");});
        out.events.forEach(function(row){["sound_ids","instrument_ids","reference_ids","bank_ids"].forEach(function(k){row[k]=ids(row[k]);});});
        out.banks.forEach(function(row){row.event_ids=ids(row.event_ids);});
        out.event_instruments.forEach(function(row){
            if(["EventSound","CommandSound"].indexOf(row.entity)<0||!object(row.relationships))fail("Event instrument relationship map unavailable");
            var links=[];
            Object.keys(row.relationships).forEach(function(k){var r=row.relationships[k];
                keys(r,["cardinality","ordered","destinations"]);if(["ToOne","ToMany"].indexOf(r.cardinality)<0||typeof r.ordered!=="boolean")fail("Unknown Event relationship contract");
                var ds=array(r.destinations);ids(ds.map(function(d){keys(d,["id","entity"]);if(typeof d.entity!=="string")fail("Unknown Event reference entity");return d.id;}));
                if(r.cardinality==="ToOne"&&ds.length>1)fail("Malformed Event ToOne relation");
                if(!r.ordered)ds.sort(function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;});
                ds.forEach(function(d){if(d.entity==="Event"||d.entity==="Snapshot")links.push({relationship:k,target_id:d.id});});
            });
            links.sort(function(a,b){var x=a.relationship+":"+a.target_id,y=b.relationship+":"+b.target_id;return x<y?-1:x>y?1:0;});
            if(!same(links,row.event_references))fail("Event reference summary differs from declared relationships");
        });return out;
    }
    function graph(core,root) {
        keys(core,["event","graph_version","nodes","edges"]);
        if(core.graph_version!==2||core.event.id!==root)fail("Event graph root/schema mismatch");
        var expectedRoot=root===owner?"Event":root===previous?resolved.previous.entity:root===destination?resolved.destination.entity:"Event";
        if(["Event","Snapshot"].indexOf(expectedRoot)<0)fail("Event graph root has an unsupported entity");
        var ns=rows(core.nodes);if(!ns[root]||ns[root].entity!==expectedRoot)fail("Event graph root node missing");
        array(core.edges).forEach(function(e){keys(e,["source","relationship","target"]);if(!ns[e.source]||!ns[e.target])fail("Event graph edge is dangling");});
        core.nodes.sort(function(a,b){var ak=[a.entity,a.path,a.id],bk=[b.entity,b.path,b.id];for(var i=0;i<3;i++){if(ak[i]<bk[i])return -1;if(ak[i]>bk[i])return 1;}return 0;});
        core.edges.sort(function(a,b){var ak=[a.source,a.relationship,a.target],bk=[b.source,b.relationship,b.target];for(var i=0;i<3;i++){if(ak[i]<bk[i])return -1;if(ak[i]>bk[i])return 1;}return 0;});return core;
    }
    function normalize(state) {
        keys(state,["graphs","census"]);keys(state.graphs,roots);var result={graphs:{},census:census(state.census)},count=0;
        roots.forEach(function(root){result.graphs[root]=graph(copy(state.graphs[root]),root);count+=result.graphs[root].nodes.length;});
        if(count>cap)fail("Combined Event reference graph exceeds cap");return result;
    }
    var before=normalize(contract.before),expected=normalize(contract.expected_after),projected=copy(before);
    function edgesAndImpact(c) {
        var events=rows(c.events),instruments=rows(c.event_instruments),links=[],contexts=[],inverse={};
        Object.keys(events).forEach(function(e){inverse[e]=[];});
        Object.keys(instruments).forEach(function(i){var instrument=instruments[i];
            if(instrument.entity==="EventSound") {
                var relation=instrument.relationships.event;
                if(!relation||relation.cardinality!=="ToOne")fail("EventSound.event missing");
                relation.destinations.forEach(function(d){if(!events[d.id]||events[d.id].entity!==d.entity)fail("EventSound target missing from census");inverse[d.id].push(i);});
            }
        });
        Object.keys(events).forEach(function(e){var event=events[e];
            var refs=event.reference_ids.filter(function(i){if(!instruments[i])fail("Unknown inverse Event instrument");return instruments[i].entity==="EventSound";}).sort();
            if(!same(refs,inverse[e].sort()))fail("Event references inverse mismatch");
            event.instrument_ids.forEach(function(i){var instrument=instruments[i];if(!instrument)fail("Unknown Event instrument context");if(i===source)contexts.push(e);
                instrument.event_references.forEach(function(link){if(!events[link.target_id])fail("Unknown Event dependency destination");links.push({source:e,target:link.target_id,instrument:i,relationship:link.relationship});});});
        });
        if(!same(contexts.sort(),[owner]))fail("EventSound has ambiguous or mismatched context");
        var selected=links.filter(function(e){return e.instrument===source;});
        if(selected.length!==1||selected[0].source!==owner||selected[0].target!==previous||selected[0].relationship!=="event")fail("EventSound expected reference changed");
        var incoming={};links.forEach(function(e){(incoming[e.target]||(incoming[e.target]=[])).push(e.source);});
        var seen={},pending=[owner],work=0;
        while(pending.length){if(++work>640000)fail("Event influence budget exceeded");var current=pending.pop();if(seen[current])continue;seen[current]=true;
            (incoming[current]||[]).forEach(function(i){if(!seen[i])pending.push(i);});}
        Object.keys(seen).forEach(function(e){if(grant.affected_event_ids.indexOf(e)<0)fail("Affected Event exceeds independent grant");
            events[e].bank_ids.forEach(function(b){if(grant.affected_bank_ids.indexOf(b)<0)fail("Affected Bank exceeds independent grant");});});
        selected[0].target=destination;
        var outgoing={};links.forEach(function(e){(outgoing[e.source]||(outgoing[e.source]=[])).push(e.target);});
        var active={},done={},stack=[{id:owner,index:0}];active[owner]=true;work=0;
        while(stack.length){if(++work>640000)fail("Event cycle budget exceeded");var top=stack[stack.length-1],children=outgoing[top.id]||[];
            if(top.index===children.length){delete active[top.id];done[top.id]=true;stack.pop();continue;}
            var child=children[top.index++];if(active[child])fail("Event reference would reach a cycle");
            if(!done[child]){active[child]=true;stack.push({id:child,index:0});}}
        return {events:events,instruments:instruments};
    }
    var model=edgesAndImpact(before.census);
    env.ownership(before.graphs[owner],source);
    var sourceNode=rows(before.graphs[owner].nodes)[source];
    if(!sourceNode||sourceNode.entity!=="EventSound"||sourceNode.path!==resolved.instrument.path)fail("EventSound graph identity mismatch");
    var targetEdges=projected.graphs[owner].edges.filter(function(e){return e.source===source&&e.relationship==="event";});
    if(targetEdges.length!==1||targetEdges[0].target!==previous)fail("EventSound graph target changed");
    if(previous!==destination) {
        targetEdges[0].target=destination;
        var ns=rows(projected.graphs[owner].nodes),targetNode=rows(before.graphs[destination].nodes)[destination];
        if(ns[destination]&&!same(ns[destination],targetNode))fail("Event target leaf differs from independent graph");
        if(!ns[destination])projected.graphs[owner].nodes.push(copy(targetNode));
        if(previous!==owner){if(projected.graphs[owner].edges.some(function(e){return e.source===previous;}))fail("Referenced Event is traversed as owned contents");
            if(!projected.graphs[owner].edges.some(function(e){return e.target===previous;}))projected.graphs[owner].nodes=projected.graphs[owner].nodes.filter(function(n){return n.id!==previous;});}
        var instruments=rows(projected.census.event_instruments),events=rows(projected.census.events);
        if(instruments[source].entity!=="EventSound"||!same(instruments[source].relationships.event.destinations,[{id:previous,entity:resolved.previous.entity}]))fail("EventSound census source mismatch");
        instruments[source].relationships.event.destinations=[{id:destination,entity:resolved.destination.entity}];
        instruments[source].event_references=[{relationship:"event",target_id:destination}];
        if(events[previous].reference_ids.indexOf(source)<0||events[destination].reference_ids.indexOf(source)>=0)fail("Inverse target membership changed");
        events[previous].reference_ids=events[previous].reference_ids.filter(function(i){return i!==source;});events[destination].reference_ids.push(source);
    }
    projected.census.truncated=false;projected.census.problems=[];
    if(!same(normalize(projected),expected))fail("Event reference expected-after includes unreviewed effects");
    var attempted=false,finished=false,recovered=false,failed=false,operationId=null,journal=null,lastBefore=null,lastAfter=null,phase="ready";
    function identityCheck() {if(!same(env.identity(),identity))fail("Event reference runtime project/version identity changed");}
    function snapshot() {
        identityCheck();var raw={graphs:{},census:null};
        try {roots.forEach(function(root){raw.graphs[root]=env.readGraph(root,cap);});raw.census=env.readCensus(cap);identityCheck();return normalize(raw);}
        catch(e){var annotated=new Error(message(e));annotated.partial_observation=raw;throw annotated;}
    }
    function objects() {
        var found={};Object.keys(resolved).forEach(function(k){var r=resolved[k],o=env.resolve(r.id);
            if(!o||o.isValid!==true||String(o.id)!==r.id||String(o.entity)!==r.entity)fail("Live Event reference identity/type changed");
            var path=typeof o.getPath==="function"?o.getPath():null;if(String(path||o.id)!==r.path)fail("Live Event reference path changed");found[k]=o;});return found;
    }
    function error(e,inverseStarted) {failed=true;var partial=null;try{partial=e&&e.partial_observation||null;}catch(ignored){}
        return {phase:phase,message:message(e),journal:journal,
        before:lastBefore,after:lastAfter,partial_observation:partial,
        writes_may_have_applied:attempted||!!inverseStarted,state_uncertain:attempted||!!inverseStarted};}
    return {
        apply:function(op,expectedHash) {
            try {
                phase="preflight";
                if(attempted||finished||recovered||failed||typeof op!=="string"||!op||expectedHash!==contract.contract_sha256)fail("Event reference operation is not a fresh bound step");
                operationId=op;lastBefore=snapshot();if(!same(lastBefore,before))fail("Event reference before snapshot changed");
                var found=objects();env.ownership(lastBefore.graphs[owner],source);
                phase="prewrite_snapshot";lastBefore=snapshot();if(!same(lastBefore,before))fail("Event reference changed immediately before assignment");
                identityCheck();if(!found.instrument.event||String(found.instrument.event.id)!==previous)fail("EventSound current target changed");
                if(previous===destination){finished=true;phase="verified_noop";return {changed:false,before:lastBefore,after:lastBefore,journal:null};}
                journal={operationId:op,source:source,property:"event",beforeId:previous,writtenId:destination,contract_sha256:contract.contract_sha256};
                phase="assign";attempted=true;found.instrument.event=found.destination;
                phase="verify_after";lastAfter=snapshot();if(!same(lastAfter,expected))fail("Event reference assignment changed unreviewed content");
                objects();env.ownership(lastAfter.graphs[owner],source);finished=true;phase="verified";
                return {changed:true,before:lastBefore,after:lastAfter,journal:journal};
            } catch(e){var detail=error(e,false);fail("Event reference apply stopped at "+phase,detail);}
        },
        verifyEnd:function() {
            try {
                phase="end_verify";
                if(!finished||failed||recovered)fail("Event reference step requires recovery, not endPlan");
                lastAfter=snapshot();if(!same(lastAfter,expected))fail("Event reference changed before endPlan");
                return {verified:true,contract_sha256:contract.contract_sha256};
            } catch(e){fail("Event reference end verification failed",error(e,false));}
        },
        recover:function() {
            var inverseStarted=false;
            try {
                phase="recovery_snapshot";lastAfter=snapshot();
                if(same(lastAfter,before)){recovered=true;return {restored:true,inverseApplied:false,observation:lastAfter,journal:journal};}
                if(!attempted||recovered||!same(lastAfter,expected))fail("Event reference recovery refuses a third or unowned state");
                var found=objects();env.ownership(lastAfter.graphs[owner],source);
                phase="recovery_prewrite";lastAfter=snapshot();if(!same(lastAfter,expected))fail("Event reference changed immediately before inverse");
                identityCheck();if(!found.instrument.event||String(found.instrument.event.id)!==destination)fail("Event reference inverse CAS failed");
                phase="inverse_assign";inverseStarted=true;found.instrument.event=found.previous;
                phase="verify_restored";lastAfter=snapshot();if(!same(lastAfter,before))fail("Event reference inverse changed unreviewed content");
                objects();env.ownership(lastAfter.graphs[owner],source);recovered=true;
                return {restored:true,inverseApplied:true,observation:lastAfter,journal:journal};
            } catch(e){return {restored:false,inverseApplied:inverseStarted,detail:error(e,inverseStarted)};}
        }
    };
}
    /* END FIXED EVENT REFERENCE RUNTIME */

    // BEGIN EMBEDDED event_sound_recovery_read.js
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
    // END EMBEDDED event_sound_recovery_read.js

    // BEGIN EMBEDDED event_sound_recovery_runtime.js
    /* Private recovery runtime candidate. Host-owned SDK callbacks only; not a
     * public dispatcher. Python must own Token, lease, source pin and durable report.
     * No retry, automatic rollback, session adoption, Save or Build is provided.
     */
    function createEventSoundRecoveryRuntime(authority, suppliedContract, env) {
        var LIMIT=4194304, GUID=/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/;
        function fail(message) {throw Error(message);}
        function clone(v) {var s=JSON.stringify(v);if(!s || s.length>LIMIT)fail("recovery evidence budget exceeded");return JSON.parse(s);}
        function canonical(v) {
            if(v===null || typeof v!=="object")return JSON.stringify(v);
            if(Object.prototype.toString.call(v)==="[object Array]")return "["+v.map(canonical).join(",")+"]";
            return "{"+Object.keys(v).sort().map(function(k){return JSON.stringify(k)+":"+canonical(v[k]);}).join(",")+"}";
        }
        function same(a,b) {return canonical(a)===canonical(b);}
        function keys(v,expected) {if(!v || !same(Object.keys(v).sort(),expected.slice().sort()))fail("recovery object shape differs");}
        function guid(v) {if(typeof v!=="string" || !GUID.test(v))fail("recovery requires exact GUID");return v;}
        function array(v) {if(Object.prototype.toString.call(v)!=="[object Array]" || v.length>20000)fail("recovery array unavailable or excessive");return v;}
        var grant=clone(authority), contract=clone(suppliedContract), used=false;
        keys(grant,["schema","project_path","workspace_id","event_id","event_path","sound_id","deletions","parent_memberships"]);
        if(grant.schema!==1 || typeof grant.project_path!=="string" || !grant.project_path ||
                typeof grant.event_path!=="string" || grant.event_path.indexOf("event:/")!==0)fail("recovery authority identity missing");
        ["workspace_id","event_id","sound_id"].forEach(function(k){guid(grant[k]);});
        if(!same(grant.deletions,[grant.sound_id]) || !same(grant,contract.authorization) || contract.schema!==1 ||
                contract.action!=="remove_detached_invalid_event_sound" || contract.save_included!==false ||
                contract.build_included!==false || contract.saved_metadata_must_remain_identical!==true ||
                typeof contract.contract_sha256!=="string" || !/^[0-9a-f]{64}$/.test(contract.contract_sha256))fail("recovery contract/authority mismatch");
        var parents={};
        if(array(grant.parent_memberships).length!==2)fail("exactly two parent grants required");
        grant.parent_memberships.forEach(function(row){keys(row,["ref","field","remove"]);guid(row.ref);
            if(parents[row.ref] || row.field!=="modules" || row.remove!==grant.sound_id)fail("invalid membership grant");parents[row.ref]=true;});
        function normalizeNodes(input, diagnostic) {
            var ns=clone(array(input)), seen={};
            ns.forEach(function(row){
                keys(row,diagnostic?["id","entity","path","properties","relationships","isValid"]:["id","entity","path","properties","relationships"]);
                guid(row.id);if(seen[row.id])fail("duplicate recovery graph identity");seen[row.id]=true;
                if(diagnostic && row.isValid!==(row.id===grant.sound_id?false:true))fail("invalid object outside exact candidate");
                Object.keys(row.relationships).forEach(function(k){var rel=row.relationships[k];
                    keys(rel,["cardinality","ordered","destinations"]);
                    if(["ToOne","ToMany"].indexOf(rel.cardinality)<0 || typeof rel.ordered!=="boolean")fail("invalid relationship contract");
                    array(rel.destinations);if(!rel.ordered)rel.destinations.sort();
                });
            });
            ns.forEach(function(row){Object.keys(row.relationships).forEach(function(k){var rel=row.relationships[k], ds=rel.destinations, found={};
                if(rel.cardinality==="ToOne" && ds.length>1)fail("multiple destinations in ToOne relationship");
                ds.forEach(function(id){guid(id);if(!seen[id] || found[id])fail("missing or duplicate relationship destination");found[id]=true;});
            });});
            return ns.sort(function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;});
        }
        var before=normalizeNodes(contract.before_nodes,true), expected=normalizeNodes(contract.expected_after_nodes,false);
        var ids={};before.forEach(function(row){ids[row.id]=row;});
        var sound=ids[grant.sound_id], event=ids[grant.event_id];
        if(!sound || sound.entity!=="EventSound" || !event || event.entity!=="Event" || event.path!==grant.event_path)fail("candidate/Event identity differs");
        function ds(row,key) {if(!row.relationships[key])fail("missing recovery relationship "+key);return row.relationships[key].destinations;}
        if(ds(sound,"event").length)fail("candidate has acquired a target");
        var placement={audioTrack:"GroupTrack",parameter:"Timeline"};
        Object.keys(placement).forEach(function(k){var ds0=ds(sound,k), parent=ids[ds0[0]], ownerKey=k==="audioTrack"?"groupTracks":"timeline";
            if(ds0.length!==1 || !parent || parent.entity!==placement[k] || !parents[parent.id] ||
                    !same(ds(parent,"event"),[event.id]) || !same(ds(parent,k==="audioTrack"?"selector":"eventSelector"),[event.id]) ||
                    ds(event,ownerKey).indexOf(parent.id)<0)fail("parent identity/ownership differs");});
        Object.keys(sound.relationships).forEach(function(k){if(!placement[k] && ds(sound,k).length)fail("candidate has additional outgoing references");});
        var incoming=[];
        before.forEach(function(row){Object.keys(row.relationships).forEach(function(k){if(ds(row,k).indexOf(sound.id)>=0)incoming.push({ref:row.id,field:k,remove:sound.id});});});
        incoming.sort(function(a,b){return a.ref<b.ref?-1:a.ref>b.ref?1:0;});
        if(!same(incoming,grant.parent_memberships))fail("candidate has additional or missing incoming references");
        var projected=[];
        before.forEach(function(row){if(row.id===sound.id)return;var p=clone(row);delete p.isValid;
            if(parents[row.id])p.relationships.modules.destinations=p.relationships.modules.destinations.filter(function(id){return id!==sound.id;});projected.push(p);});
        if(!same(projected,expected))fail("caller expected_after exceeds exact removal");
        function guard() {env.guard();var identity=env.identity();
            if(identity.project_path!==grant.project_path || identity.workspace_id!==grant.workspace_id)fail("project identity changed");}
        function observe(diagnostic) {
            guard();var g=clone(diagnostic?env.readDiagnostic():env.readOrdinary());guard();
            if(g.schema!==(diagnostic?"event_sound_recovery_diagnostic_v1":1) || g.truncated!==false ||
                    !same(g.problems,[]) || !same(g.roots.slice().sort(),contract.roots.slice().sort()) ||
                    g.project_path!==grant.project_path || g.workspace_id!==grant.workspace_id ||
                    (diagnostic && g.candidate_id!==sound.id))fail("incomplete or wrong-project recovery graph");
            return normalizeNodes(g.nodes,diagnostic);
        }
        return {execute:function(){
            if(used)fail("recovery invocation already used; retry forbidden");used=true;
            var r={ok:false,phase:"preflight",contract_sha256:contract.contract_sha256,before:null,after:null,
                native_acknowledged:false,writes_may_have_applied:false,state_uncertain:false,error:null,
                metadata_delta_verified:false,rollback_confirmed:false};
            try {
                r.before=observe(true);if(!same(r.before,before))fail("live graph changed before recovery");
                r.phase="resolve_candidate";guard();var native=env.lookup(sound.id);
                if(!native || String(native.id)!==sound.id || String(native.entity)!=="EventSound" || native.isValid!==false)fail("native candidate identity/validity changed");
                r.phase="last_prewrite_read";if(!same(observe(true),before))fail("live graph changed at write boundary");
                guard();r.phase="native_delete";r.writes_may_have_applied=true;r.state_uncertain=true;
                var ack=env.deleteExact(native);r.native_acknowledged=ack===true;
                if(ack!==true)fail("native deletion was not explicitly acknowledged");
                r.phase="verify_after";r.after=observe(false);if(!same(r.after,expected))fail("native recovery changed undeclared graph content");
                r.ok=true;r.phase="graph_verified";r.state_uncertain=false;
            } catch(e) {r.error={phase:r.phase,message:String(e&&e.message!==undefined?e.message:e)};}
            return clone(r);
        }};
    }
    // END EMBEDDED event_sound_recovery_runtime.js

    // BEGIN EMBEDDED json_data_receiver.js
    /* Fixed DATA receiver. Does not dispatch, evaluate code, or touch Studio objects.
     * The owning lifecycle must bind identity, hold its lease, and forbid retries.
     * ASCII JSON from ensure_ascii=True avoids implicit UTF-8 replacement decoding.
     */
    function createJsonDataReceiver(manifest) {
        var received=0, parts=[], ended=false;
        function exact(obj, keys) {
            if(!obj || typeof obj!=="object" || Array.isArray(obj) ||
               Object.keys(obj).sort().join("|")!==keys.slice().sort().join("|"))
                throw new Error("Unexpected JSON transfer fields");
        }
        exact(manifest,["nonce","bytes","sha256"]);
        if(typeof manifest.nonce!=="string" || !/^[0-9a-f]{64}$/.test(manifest.nonce) ||
           typeof manifest.sha256!=="string" || !/^[0-9a-f]{64}$/.test(manifest.sha256) ||
           typeof manifest.bytes!=="number" || manifest.bytes%1!==0 ||
           manifest.bytes<2 || manifest.bytes>4*1024*1024)
            throw new Error("Invalid JSON transfer manifest");
        var nonce=manifest.nonce, size=manifest.bytes, digest=manifest.sha256;
    function rr(x,n){return (x>>>n)|(x<<(32-n));}
    function sha(bytes){
     var h=[0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19];
     var k=[],p=2,d,prime,j,t,w=[],a,b,c,f,q,r,s,u,x,y,len=bytes.length;
     while(k.length<64){prime=true;for(d=2;d*d<=p;d++){if(p%d===0){prime=false;break;}}
     if(prime)k.push((Math.pow(p,1/3)%1*4294967296)>>>0);p++;}
     bytes=bytes.slice(0);bytes.push(128);while(bytes.length%64!==56)bytes.push(0);
     bytes.push(0,0,0,0,(len>>>21)&255,(len>>>13)&255,(len>>>5)&255,(len<<3)&255);
     for(t=0;t<bytes.length;t+=64){
      for(j=0;j<16;j++)w[j]=(bytes[t+j*4]<<24)|(bytes[t+j*4+1]<<16)|(bytes[t+j*4+2]<<8)|bytes[t+j*4+3];
      for(j=16;j<64;j++){x=w[j-15];y=w[j-2];w[j]=(w[j-16]+(rr(x,7)^rr(x,18)^(x>>>3))+w[j-7]+(rr(y,17)^rr(y,19)^(y>>>10)))>>>0;}
      a=h[0];b=h[1];c=h[2];f=h[3];q=h[4];r=h[5];s=h[6];u=h[7];
      for(j=0;j<64;j++){x=(u+(rr(q,6)^rr(q,11)^rr(q,25))+((q&r)^((~q)&s))+k[j]+w[j])>>>0;
       y=((rr(a,2)^rr(a,13)^rr(a,22))+((a&b)^(a&c)^(b&c)))>>>0;
       u=s;s=r;r=q;q=(f+x)>>>0;f=c;c=b;b=a;a=(x+y)>>>0;}
      w=[a,b,c,f,q,r,s,u];for(j=0;j<8;j++)h[j]=(h[j]+w[j])>>>0;w=[];
     }
     var out="";for(j=0;j<8;j++)out+=("00000000"+h[j].toString(16)).slice(-8);return out;
    }

        function receipt() {return {nonce:nonce,received:received,sha256:digest};}
        return {
            append:function(input) {
                try {
                    if(ended)throw new Error("JSON transfer is terminal");
                    exact(input,["nonce","offset","hex"]);
                    if(input.nonce!==nonce || input.offset!==received ||
                       typeof input.hex!=="string" || !/^([0-9a-f]{2})+$/.test(input.hex) ||
                       input.hex.length>1024 || received+input.hex.length/2>size)
                        throw new Error("Invalid JSON chunk or offset");
                    parts.push(input.hex); received+=input.hex.length/2;
                    return receipt();
                } catch(error) {ended=true;parts=[];throw error;}
            },
            commit:function(input) {
                try {
                    if(ended)throw new Error("JSON transfer is terminal");
                    ended=true;
                    exact(input,["nonce"]);
                    if(input.nonce!==nonce || received!==size)
                        throw new Error("Incomplete JSON transfer or wrong nonce");
                    var hex=parts.join(""), bytes=[], text="", i, b;
                    parts=[];
                    for(i=0;i<hex.length;i+=2) {
                        b=parseInt(hex.substr(i,2),16);bytes.push(b);
                        if(b>127)throw new Error("Expected ASCII-escaped JSON");
                        text+=String.fromCharCode(b);
                    }
                    if(sha(bytes)!==digest)throw new Error("JSON SHA-256 mismatch");
                    var value=JSON.parse(text);
                    if(!value || typeof value!=="object" || Array.isArray(value))
                        throw new Error("Expected JSON object");
                    return value;
                } catch(error) {ended=true;parts=[];throw error;}
            },
            abort:function() {ended=true;parts=[];return receipt();}
        };
    }
    // END EMBEDDED json_data_receiver.js

    // BEGIN EMBEDDED audio_refresh_runtime.js
/* Fixed refresh primitive, embedded in the dedicated Bridge session only.
 * Host callbacks must be repository code. Python owns consumed Token, lease,
 * authenticated disk/Metadata snapshots and durable reports. This primitive
 * alone is not permission; never pass model-supplied functions to this factory.
 */
function createAudioRefreshRuntime(suppliedContract, suppliedGraph, env) {
    var LIMIT=4194304, GUID=/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/, used=false;
    function fail(message){throw Error(message);}
    function map(v){return v!==null && Object.prototype.toString.call(v)==="[object Object]";}
    function scalar(v){return v===null || typeof v==="string" || typeof v==="boolean" || (typeof v==="number" && isFinite(v));}
    function clone(v){
        var count=0;
        function validate(value,depth){
            if(++count>500000 || depth>32)fail("refresh data traversal budget exceeded");
            if(scalar(value))return;
            if(Object.prototype.toString.call(value)==="[object Array]"){
                if(value.length>20000 || Object.keys(value).length!==value.length)fail("invalid dense refresh array");
                for(var i=0;i<value.length;i++){if(!Object.prototype.hasOwnProperty.call(value,i))fail("sparse refresh array");validate(value[i],depth+1);}return;
            }
            if(!map(value) || (Object.getPrototypeOf(value)!==Object.prototype && Object.getPrototypeOf(value)!==null))fail("non-JSON refresh value");
            Object.keys(value).forEach(function(key){
                var descriptor=Object.getOwnPropertyDescriptor(value,key);
                if(!descriptor || !Object.prototype.hasOwnProperty.call(descriptor,"value"))fail("refresh accessor is not data");
                validate(descriptor.value,depth+1);
            });
        }
        validate(v,0);
        var text=JSON.stringify(v);if(!text || text.length>LIMIT)fail("refresh data budget exceeded");return JSON.parse(text);
    }
    function canonical(v){
        if(v===null || typeof v!=="object")return JSON.stringify(v);
        if(Object.prototype.toString.call(v)==="[object Array]")return "["+v.map(canonical).join(",")+"]";
        return "{"+Object.keys(v).sort().map(function(k){return JSON.stringify(k)+":"+canonical(v[k]);}).join(",")+"}";
    }
    function same(a,b){return canonical(a)===canonical(b);}
    function array(v){if(Object.prototype.toString.call(v)!=="[object Array]" || v.length>20000)fail("invalid refresh array");return v;}
    function exact(v,names){if(!v || typeof v!=="object" || !same(Object.keys(v).sort(),names.slice().sort()))fail("invalid refresh data shape");}
    function guid(v){if(typeof v!=="string" || !GUID.test(v))fail("exact refresh GUID required");return v;}
    function graph(raw){
        raw=clone(raw);
        if(!raw || raw.schema!==1 || raw.truncated!==false || !same(raw.problems,[]))fail("incomplete refresh graph");
        var result={schema:1,project_path:raw.project_path,workspace_id:raw.workspace_id,roots:clone(array(raw.roots)).sort(),nodes:clone(array(raw.nodes))};
        if(typeof result.project_path!=="string" || !result.project_path)fail("missing graph project");guid(result.workspace_id);
        var seen={},binaryBytes=0;
        result.nodes.forEach(function(row){
            exact(row,["id","entity","path","properties","relationships"]);guid(row.id);
            if(seen[row.id] || typeof row.entity!=="string" || !row.entity ||
                (row.path!==null && typeof row.path!=="string") || !map(row.properties) || !map(row.relationships))fail("invalid graph node");
            seen[row.id]=row;
            Object.keys(row.properties).forEach(function(key){var value=row.properties[key],valid=scalar(value);
                if(Object.prototype.toString.call(value)==="[object Array]")valid=value.length<=4096 && value.every(scalar);
                if(map(value) && same(Object.keys(value).sort(),["$type","hex"]) && value.$type==="ArrayBuffer" &&
                    typeof value.hex==="string" && value.hex.length<=131072 && /^(?:[0-9a-f]{2})*$/.test(value.hex)){
                    binaryBytes+=value.hex.length/2;valid=binaryBytes<=500000;
                }
                if(!key || !valid)fail("unsupported refresh graph property");
            });
            Object.keys(row.relationships).forEach(function(key){var link=row.relationships[key];
                if(!key)fail("empty graph relationship name");
                exact(link,["cardinality","ordered","destinations"]);array(link.destinations);
                if(["ToOne","ToMany"].indexOf(link.cardinality)<0 || typeof link.ordered!=="boolean" ||
                    (link.cardinality==="ToOne" && link.destinations.length>1))fail("unknown graph relationship");
                if(!link.ordered)link.destinations.sort();
            });
        });
        result.nodes.forEach(function(row){Object.keys(row.relationships).forEach(function(key){var ids={};
            row.relationships[key].destinations.forEach(function(id){guid(id);if(!seen[id] || ids[id])fail("missing/duplicate graph destination");ids[id]=true;});
        });});
        var roots={};result.roots.forEach(function(id){guid(id);if(!seen[id] || roots[id])fail("missing/duplicate graph root");roots[id]=true;});
        if(!result.roots.length)fail("empty refresh graph roots");
        var reached={},pending=result.roots.slice();
        while(pending.length){var id=pending.pop();if(reached[id])continue;reached[id]=true;
            Object.keys(seen[id].relationships).forEach(function(key){seen[id].relationships[key].destinations.forEach(function(destination){if(!reached[destination])pending.push(destination);});});
        }
        if(Object.keys(reached).length!==result.nodes.length)fail("unreachable refresh graph nodes");
        return result;
    }
    if(!env || ["identity","readGraph","lookup","requirePermission"].some(function(k){return typeof env[k]!=="function";}))
        fail("trusted refresh host callbacks required");
    var contract=clone(suppliedContract), before=graph(suppliedGraph), expected=clone(before), scope=contract.authorization_scope;
    if(contract.schema!==1 || contract.kind!=="exact_refresh_graph_effects" || contract.executable!==false ||
        contract.authorization_verified!==false || contract.native_effects_qualified!==false || contract.scope_subset_verified!==true ||
        typeof contract.contract_sha256!=="string" || !/^[0-9a-f]{64}$/.test(contract.contract_sha256) ||
        typeof contract.routing_sha256!=="string" || !/^[0-9a-f]{64}$/.test(contract.routing_sha256))fail("invalid bound refresh contract");
    exact(scope,["schema","project_path","workspace_id","routing_sha256","audio_file_ids","objects","deletions"]);
    if(scope.schema!==1 || scope.project_path!==before.project_path || scope.workspace_id!==before.workspace_id ||
        scope.routing_sha256!==contract.routing_sha256 || !same(scope.deletions,[]) ||
        !same(scope.audio_file_ids,contract.audio_file_ids) || array(contract.audio_file_ids).length!==1)
        fail("one exact independently scoped refresh operation required");
    var targetId=guid(contract.audio_file_ids[0]), nodes={}, wanted={}, grants={};
    before.nodes.forEach(function(row){nodes[row.id]=row;});expected.nodes.forEach(function(row){wanted[row.id]=row;});
    if(!nodes[targetId] || nodes[targetId].entity!=="AudioFile")fail("refresh target is not AudioFile");
    // Match Python routing qualification: grants belong to verified routing
    // components, not merely objects whose entity name resembles a bus.
    var buses={},panners={},outputs={},busTypes=["EventMixerGroup","EventMixerMaster","MixerInput","MixerGroup","MixerMaster","MixerReturn"];
    function one(row,key,optional){
        var link=row.relationships[key];
        if(!link || link.cardinality!=="ToOne" || link.destinations.length>1 || (!optional && link.destinations.length!==1))fail("unknown routing relationship: "+key);
        return link.destinations.length?nodes[link.destinations[0]]:null;
    }
    function integer(value){return typeof value==="number" && isFinite(value) && Math.floor(value)===value;}
    before.nodes.forEach(function(row){
        if(busTypes.indexOf(row.entity)!==-1 || Object.prototype.hasOwnProperty.call(row.properties,"overridingInputFormat") ||
            Object.prototype.hasOwnProperty.call(row.relationships,"panner") || Object.prototype.hasOwnProperty.call(row.relationships,"effectChain"))buses[row.id]=true;
    });
    Object.keys(buses).forEach(function(id){var bus=nodes[id],panner=one(bus,"panner"),chain=one(bus,"effectChain"),output=one(bus,"output",true);
        if(!integer(bus.properties.overridingInputFormat) || panner.entity!=="MixerBusPanner" || chain.entity!=="MixerBusEffectChain" ||
            one(panner,"bus").id!==id || one(chain,"bus").id!==id || !integer(panner.properties.overridingOutputFormat) ||
            (output && !buses[output.id]))fail("unverified refresh routing component");
        panners[panner.id]=true;outputs[id]=output?output.id:null;
    });
    var settled={};Object.keys(outputs).forEach(function(id){var active={},cursor=id;
        while(cursor!==null && !settled[cursor]){if(active[cursor])fail("cyclic refresh bus routing");active[cursor]=true;cursor=outputs[cursor];}
        Object.keys(active).forEach(function(key){settled[key]=true;});
    });
    before.nodes.forEach(function(row){if(row.entity!=="GroupTrack" && row.entity!=="MasterTrack")return;
        var mixer=one(row,"mixerGroup"),event=one(row,"event"),expectedType=row.entity==="GroupTrack"?"EventMixerGroup":"EventMixerMaster";
        if(!buses[mixer.id] || mixer.entity!==expectedType || one(mixer,"groupTrack").id!==row.id ||
            ["Event","Snapshot"].indexOf(event.entity)===-1)fail("unverified refresh track routing");
    });
    function allowed(id,field){
        var row=nodes[id];if(!row)return false;
        if(id===targetId)return ["frequencyInKHz","channelCount","length"].indexOf(field)!==-1;
        if(row.entity==="SingleSound") {
            var audio=row.relationships.audioFile;
            return audio && audio.cardinality==="ToOne" && same(audio.destinations,[targetId]) &&
                ["length","derivedStartPoint","derivedEndPoint"].indexOf(field)!==-1;
        }
        if(buses[id])return field==="overridingInputFormat";
        return panners[id]===true && field==="overridingOutputFormat";
    }
    array(scope.objects).forEach(function(row){exact(row,["id","entity","fields"]);guid(row.id);
        if(grants[row.id] || !nodes[row.id] || nodes[row.id].entity!==row.entity || !array(row.fields).length)fail("invalid refresh object grant");
        grants[row.id]={};row.fields.forEach(function(field){
            if(typeof field!=="string" || grants[row.id][field] || !allowed(row.id,field))fail("invalid refresh field grant");grants[row.id][field]=true;
        });
    });
    var effects={};array(contract.changes).forEach(function(row){
        exact(row,["id","entity","field","before","after"]);var node=nodes[row.id], key=row.id+":"+row.field;
        if(!node || node.entity!==row.entity || effects[key] || !grants[row.id] || !grants[row.id][row.field] ||
            !allowed(row.id,row.field))fail("effect exceeds independent refresh scope");
        [row.before,row.after].forEach(function(v){
            if(typeof v!=="number" || !isFinite(v))fail("effect is not a finite number");
            if(["channelCount","overridingInputFormat","overridingOutputFormat"].indexOf(row.field)!==-1 && Math.floor(v)!==v)fail("effect requires integer");
            if((["channelCount","frequencyInKHz"].indexOf(row.field)!==-1 && v<=0) || (row.field==="length" && v<0))fail("invalid layout effect");
        });
        if(node.properties[row.field]!==row.before || row.before===row.after)fail("refresh baseline differs or effect is no-op");
        effects[key]=true;wanted[row.id].properties[row.field]=row.after;
    });
    function checkIdentity(){var value=env.identity();if(!value || value.project_path!==before.project_path || value.workspace_id!==before.workspace_id)fail("refresh project changed");}
    function checkPermission(){if(env.requirePermission()!==true)fail("refresh permission denied or unknown");}
    function ordered(g){g.nodes.sort(function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;});return g;}
    before=ordered(before);expected=ordered(expected);
    return {apply:function(){
        if(used)fail("refresh is single-attempt; no replay");used=true;
        var report={ok:false,phase:"preflight",contract_sha256:contract.contract_sha256,attempted:false,
            writes_may_have_applied:false,state_uncertain:false,rollback_attempted:false,rollback_verified:false,
            before:null,after:null,error:null,diagnostic_error:null,token_verified_by_primitive:false};
        try {
            checkPermission();checkIdentity();
            report.before=ordered(graph(env.readGraph(clone(before.roots))));
            if(!same(report.before,before))fail("refresh graph changed before dispatch");
            var target=env.lookup(targetId);
            if(!target || target.isValid!==true || String(target.id).toLowerCase()!==targetId ||
                String(target.entity)!=="AudioFile" || typeof target.refreshAudio!=="function")fail("live refresh target/method unavailable");
            checkPermission();checkIdentity();
            // Lookup and permission checks can wait or run host code. Recheck the
            // entire graph after them; this is a CAS observation, not atomicity.
            if(!same(ordered(graph(env.readGraph(clone(before.roots)))),before))fail("refresh graph changed near dispatch");
            checkIdentity();
            report.phase="refresh_call";report.attempted=true;report.writes_may_have_applied=true;
            target.refreshAudio();
            report.phase="post_read";checkIdentity();
            report.after=ordered(graph(env.readGraph(clone(before.roots))));
            if(!same(report.after,expected))fail("refresh changed unexpected graph content or expected effects missing");
            checkPermission();checkIdentity();report.phase="complete";report.ok=true;
        } catch(error) {
            report.error=String(error);report.state_uncertain=report.attempted;
            if(report.attempted && report.after===null){
                // Read-only evidence collection must never retry the SDK write,
                // replace the original failure, or inspect a switched project.
                try {
                    checkIdentity();
                    var diagnostic=ordered(graph(env.readGraph(clone(before.roots))));
                    checkIdentity();report.after=diagnostic;
                } catch(diagnosticError){report.diagnostic_error=String(diagnosticError);}
            }
        }
        return report;
    }};
}
    // END EMBEDDED audio_refresh_runtime.js

    // BEGIN EMBEDDED audio_refresh_session.js
/* Fixed refresh session controller, embedded by the dedicated Bridge calls.
 * Python owns Token authentication and persistent evidence. This controller
 * binds one fixed runtime to one exact plan/key; it never owns authorization.
 * Repository host supplies identity/readGraph/lookup/requirePermission only.
 */
function createAudioRefreshSession(host) {
    var state=null, started=false, HASH=/^[0-9a-f]{64}$/;
    function fail(message){throw Error(message);}
    function canonical(v){
        if(Array.isArray(v))return '['+v.map(canonical).join(',')+']';
        if(v && typeof v==='object')return '{'+Object.keys(v).sort().map(function(k){return JSON.stringify(k)+':'+canonical(v[k]);}).join(',')+'}';
        return JSON.stringify(v);
    }
    function fields(v,keys){if(!v || canonical(Object.keys(v).sort())!==canonical(keys.slice().sort()))fail('unknown refresh session fields');}
    function identity(binding){var current=host.identity();
        if(!current || current.project_path!==binding.project_path || current.workspace_id!==binding.workspace_id)fail('refresh session project changed');
    }
    function requireBinding(binding){
        if(!state || canonical(binding)!==canonical(state.binding))fail('refresh session binding differs');
        identity(binding);return state;
    }
    function permission(binding){
        requireBinding(binding);
        if(host.requirePermission(binding)!==true)fail('refresh host permission denied or unknown');
        requireBinding(binding);return true;
    }
    function validateBinding(binding){
        if(state || started)fail('refresh controller is single-session; no adoption or reopening');
        fields(binding,['plan_id','plan_hash','session_key','contract_sha256','project_path','workspace_id']);
        Object.keys(binding).forEach(function(key){if(typeof binding[key]!=='string' || !binding[key])fail('refresh binding requires exact strings');});
        if(binding.plan_id!=='refresh_audio' || !HASH.test(binding.plan_hash) || !HASH.test(binding.session_key) ||
            !HASH.test(binding.contract_sha256))fail('invalid refresh session binding');
        identity(binding);return JSON.parse(JSON.stringify(binding));
    }
    function runtimeFor(binding,contract,graph){
        if(!contract || contract.contract_sha256!==binding.contract_sha256 || !graph ||
            graph.project_path!==binding.project_path || graph.workspace_id!==binding.workspace_id)fail('refresh transferred contract/identity differs');
        return createAudioRefreshRuntime(contract,graph,{
            identity:host.identity,readGraph:host.readGraph,lookup:host.lookup,
            requirePermission:function(){return permission(binding);}
        });
    }
    return {
        begin:function(binding,contract,graph){
            var owned=validateBinding(binding);
            // Runtime construction validates all contract/graph data but performs
            // no host or SDK writes. Publish the session only after it succeeds.
            var runtime=runtimeFor(owned,contract,graph);
            identity(owned);
            state={binding:owned,runtime:runtime,attempted:false,result:null};started=true;
            return {session_open:true,binding:JSON.parse(JSON.stringify(owned)),attempted:false};
        },
        beginTransfer:function(binding,manifest){
            var owned=validateBinding(binding),receiver=createJsonDataReceiver(manifest);
            identity(owned);
            state={binding:owned,receiver:receiver,manifest:JSON.parse(JSON.stringify(manifest)),runtime:null,failed:false,attempted:false,result:null};started=true;
            return {nonce:manifest.nonce,received:0,sha256:manifest.sha256};
        },
        transfer:function(binding,operation,chunk){
            var current=requireBinding(binding);
            try {
                if(!current.receiver || current.runtime || current.failed || current.attempted)fail('refresh transfer is terminal');
                if(operation==='append')return current.receiver.append(chunk);
                if(operation!=='commit')fail('unknown refresh transfer operation');
                var data=current.receiver.commit(chunk);
                fields(data,['contract','graph']);
                current.runtime=runtimeFor(current.binding,data.contract,data.graph);
                requireBinding(binding);
                return {nonce:current.manifest.nonce,received:current.manifest.bytes,sha256:current.manifest.sha256};
            } catch(error){current.failed=true;if(current.receiver)current.receiver.abort();throw error;}
        },
        execute:function(binding){
            var current=requireBinding(binding);
            if(current.attempted || current.failed || !current.runtime)fail('refresh execution is incomplete, failed or already attempted');
            // Terminal even if a permission/transport/SDK error prevents success.
            current.attempted=true;
            current.result=current.runtime.apply();
            return JSON.parse(JSON.stringify(current.result));
        },
        close:function(binding){
            var current=requireBinding(binding);
            if(current.receiver)current.receiver.abort();
            var result={session_closed:true,attempted:current.attempted,result:current.result,rollback_confirmed:false};
            state=null;return JSON.parse(JSON.stringify(result));
        },
        inspect:function(){return state?{session_open:true,binding:JSON.parse(JSON.stringify(state.binding)),attempted:state.attempted}:
            {session_open:false,binding:null,attempted:false};}
    };
}
    // END EMBEDDED audio_refresh_session.js

    // BEGIN EMBEDDED audio_import_census_read.js
/* Fixed read-only full AudioFile census. Tombstones are retained, never looked
 * up as live objects or read through getAssetPath. No import, move or deletion. */
function readAudioImportCensus(cap) {
    var result={schema:1,project_path:null,workspace_id:null,audio_files:[],problems:[],truncated:false,error:null};
    var GUID=/^\{[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}\}$/, bytes=0, phase="identity_before";
    function fail(message){throw Error(message);}
    function identity(){
        var p=studio.project, path=p.filePath, id=p.workspace.id;
        if(typeof path!=="string" || !path || path.length>32768 || typeof id!=="string" || !GUID.test(id))
            fail("full AudioFile census project identity is unreadable");
        return {project_path:path,workspace_id:id.toLowerCase()};
    }
    function errorData(error){
        var info={phase:phase}, unreadable=[];
        ["name","message","code","fn","backtrace","detail","stack"].forEach(function(k){
            try {
                var value=error && error[k];
                if(value===undefined)return;
                var text=JSON.stringify(value);
                if(text===undefined || text.length>1000000)throw Error("unserializable/oversized error field");
                info[k]=JSON.parse(text);
            } catch(secondary){unreadable.push(k);}
        });
        info.unreadable_fields=unreadable;
        return info;
    }
    try {
        if(typeof cap!=="number" || !isFinite(cap) || Math.floor(cap)!==cap || cap<1 || cap>20000)
            fail("full AudioFile census requires an integer cap in 1..20000");
        var before=identity();result.project_path=before.project_path;result.workspace_id=before.workspace_id;
        phase="instances";
        var model=studio.project.model.AudioFile;
        if(!model || typeof model.findInstances!=="function")fail("full AudioFile model is unavailable");
        var objects=model.findInstances({includeDerivedTypes:true}), seen={};
        if(!objects || typeof objects==="string" || typeof objects.length!=="number" || !isFinite(objects.length) ||
                objects.length<0 || Math.floor(objects.length)!==objects.length)fail("full AudioFile array is unreadable");
        if(objects.length>cap){result.truncated=true;fail("full AudioFile census node budget exceeded");}
        for(var i=0;i<objects.length;i++){
            phase="audio_file_"+i;
            var object=objects[i];
            if(!object)fail("full AudioFile census contains a missing object");
            var id=object.id, entity=object.entity, valid=object.isValid, path=null;
            if(typeof id!=="string" || !GUID.test(id) || entity!=="AudioFile" || typeof valid!=="boolean")
                fail("full AudioFile identity/type/validity is unreadable");
            id=id.toLowerCase();if(seen[id])fail("duplicate full AudioFile GUID");seen[id]=true;
            if(valid){
                if(typeof object.getAssetPath!=="function")fail("live AudioFile path getter is unavailable");
                path=object.getAssetPath();
                if(typeof path!=="string" || !path || path.length>512)fail("live AudioFile assetPath is unreadable");
            }
            var row={id:id,entity:entity,isValid:valid,assetPath:path};
            bytes+=JSON.stringify(row).length;
            if(bytes>1000000){result.truncated=true;fail("full AudioFile census text budget exceeded");}
            result.audio_files.push(row);
        }
        result.audio_files.sort(function(a,b){return a.id<b.id?-1:1;});
        phase="identity_after";
        var after=identity();
        if(after.project_path!==before.project_path || after.workspace_id!==before.workspace_id)
            fail("project switched during full AudioFile census");
    } catch(error){
        result.error=errorData(error);
        result.problems.push("full AudioFile census failed at "+phase);
    }
    return result;
}
    // END EMBEDDED audio_import_census_read.js

    // BEGIN EMBEDDED audio_import_runtime.js
/* Fixed new-import primitive, NOT embedded/exported by the deployed Bridge.
 * Only repository callbacks may construct this factory. The future Python owner
 * must authenticate source/Assets/Metadata, independent literal grants, consumed
 * Token, project lease and complete durable receipts. Model proof here is NOT
 * filesystem ownership, deletion permission, native qualification or public Go.
 * No setters other than one SDK import and at most one classified asset move.
 */
function createAudioImportRuntime(suppliedContract, suppliedGraph, suppliedCensus, env) {
    return createFixedAudioImportRuntime(suppliedContract,suppliedGraph,suppliedCensus,env,false);
}
/* Separate policy, never a pre-copied-file bypass in the old importer. The
 * Python coordinator owns/holds the CREATE_NEW file throughout this call.
 * Native SDK registration-in-place is unqualified; any copying/path drift
 * fails without move/retry, and model proof still confers no file ownership. */
function createOwnedAudioRegistrationRuntime(suppliedContract, suppliedGraph, suppliedCensus, env) {
    return createFixedAudioImportRuntime(suppliedContract,suppliedGraph,suppliedCensus,env,true);
}
function createFixedAudioImportRuntime(suppliedContract, suppliedGraph, suppliedCensus, env, owned) {
    var LIMIT=4194304, GUID=/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/, used=false;
    function fail(message){throw Error(message);}
    function map(v){return v!==null && Object.prototype.toString.call(v)==="[object Object]";}
    function scalar(v){return v===null || typeof v==="string" || typeof v==="boolean" || (typeof v==="number" && isFinite(v));}
    function clone(v){
        var work=0;
        function check(value,depth){
            if(++work>500000 || depth>32)fail("import JSON traversal budget exceeded");
            if(typeof value==="number" && value===0 && 1/value===-Infinity)fail("negative zero is not lossless JSON data");
            if(scalar(value))return;
            if(value && typeof value==="object" && typeof Object.getOwnPropertySymbols==="function" &&
                    Object.getOwnPropertySymbols(value).length)fail("import symbol data cannot be serialized");
            if(Array.isArray(value)){
                if(Object.getPrototypeOf(value)!==Array.prototype || value.length>20000 ||
                        Object.keys(value).length!==value.length || Object.getOwnPropertyNames(value).length!==value.length+1)
                    fail("invalid dense import array");
                for(var i=0;i<value.length;i++){
                    var d=Object.getOwnPropertyDescriptor(value,String(i));
                    if(!d || !d.enumerable || !Object.prototype.hasOwnProperty.call(d,"value"))fail("sparse/accessor import array");
                    check(d.value,depth+1);
                }
                return;
            }
            if(!map(value) || (Object.getPrototypeOf(value)!==Object.prototype && Object.getPrototypeOf(value)!==null))
                fail("non-JSON import value");
            Object.getOwnPropertyNames(value).forEach(function(key){
                var d=Object.getOwnPropertyDescriptor(value,key);
                if(!d || !d.enumerable || !Object.prototype.hasOwnProperty.call(d,"value"))fail("import accessor/hidden field is not JSON data");
                check(d.value,depth+1);
            });
        }
        check(v,0);
        var text=JSON.stringify(v);
        var bytes=0;
        if(!text)fail("missing import JSON data");
        for(var j=0;j<text.length;j++){
            var c=text.charCodeAt(j);
            if(c<128)bytes++;else if(c<2048)bytes+=2;
            else if(c>=55296 && c<=56319 && j+1<text.length && text.charCodeAt(j+1)>=56320 && text.charCodeAt(j+1)<=57343){bytes+=4;j++;}
            else bytes+=3;
            if(bytes>LIMIT)fail("import JSON byte budget exceeded");
        }
        return JSON.parse(text);
    }
    function canonical(v){
        if(v===null || typeof v!=="object")return JSON.stringify(v);
        if(Array.isArray(v))return "["+v.map(canonical).join(",")+"]";
        return "{"+Object.keys(v).sort().map(function(k){return JSON.stringify(k)+":"+canonical(v[k]);}).join(",")+"}";
    }
    function same(a,b){return canonical(a)===canonical(b);}
    function exact(v,keys){if(!map(v) || !same(Object.keys(v).sort(),keys.slice().sort()))fail("invalid import data shape");}
    function guid(v){if(typeof v!=="string" || !GUID.test(v))fail("exact import GUID required");return v;}
    function array(v){if(!Array.isArray(v) || v.length>20000)fail("bounded import array required");return v;}
    function relative(v,maxLength,maxComponent){
        if(typeof v!=="string" || !v || v.length>(maxLength||512) || v.indexOf("\\")!==-1 || v.indexOf(":")!==-1 ||
                v.split("/").some(function(p){return !p || p.length>(maxComponent||128) || p==="." || p===".." || /[\x00-\x1f\x7f<>\"|?*]/.test(p) || /[. ]$/.test(p) ||
                    /^(?:con|prn|aux|nul|com[1-9\u00b9\u00b2\u00b3]|lpt[1-9\u00b9\u00b2\u00b3])(?:\.|$)/i.test(p);}))
            fail("exact Assets-relative import path required");
        return v;
    }
    function absolute(v){
        if(typeof v!=="string" || v.length>32768 || !/^(?:[A-Za-z]:[\\/]|\/).+\.wav$/i.test(v))fail("exact absolute source WAV required");
        var normalized=v.replace(/\\/g,"/");
        // UNC/device paths and lexical aliases need a separately qualified policy.
        if(normalized.indexOf("//")!==-1)fail("ambiguous/UNC source path");
        relative(normalized.replace(/^(?:[A-Za-z]:\/|\/)/,""),32768,255);
        return v;
    }
    function graph(raw){
        raw=clone(raw);
        // Official path_preservation_read.js since 164f270 returns a complete-page
        // envelope (page, page_count, total_nodes, start_index). Product
        // preservation_sha256 already excludes those fields. Import runtime must
        // accept that official envelope and compare the core graph only.
        var envelopeKeys=["page","page_count","start_index","total_nodes"], present=[];
        envelopeKeys.forEach(function(k){if(Object.prototype.hasOwnProperty.call(raw,k))present.push(k);});
        if(present.length){
            // Any official envelope field requires the complete first-page set:
            // integer page=0, page_count=1, start_index=0, total_nodes===nodes.length.
            // Partial envelopes, later pages, and non-integer types are refused.
            // Unknown extra fields remain for exact() after these four are removed.
            function exactInt(v){return typeof v==="number" && isFinite(v) && Math.floor(v)===v && 1/v!==-Infinity;}
            if(present.length!==4 || !exactInt(raw.page) || !exactInt(raw.page_count) ||
                    !exactInt(raw.start_index) || !exactInt(raw.total_nodes) ||
                    raw.page!==0 || raw.page_count!==1 || raw.start_index!==0 ||
                    !Array.isArray(raw.nodes) || raw.nodes.length>20000 ||
                    raw.total_nodes<0 || raw.total_nodes!==raw.nodes.length)
                fail("import graph page envelope is not a complete first page");
            delete raw.page;delete raw.page_count;delete raw.start_index;delete raw.total_nodes;
        }
        exact(raw,["schema","project_path","workspace_id","roots","nodes","problems","truncated"]);
        if(raw.schema!==1 || raw.truncated!==false || !same(raw.problems,[]) || typeof raw.project_path!=="string" || !raw.project_path)
            fail("incomplete import graph");
        guid(raw.workspace_id);array(raw.roots);array(raw.nodes);
        var nodes={}, binaryBytes=0;
        raw.nodes.forEach(function(row){
            exact(row,["id","entity","path","properties","relationships"]);guid(row.id);
            if(nodes[row.id] || typeof row.entity!=="string" || !row.entity || (row.path!==null && typeof row.path!=="string") ||
                    !map(row.properties) || !map(row.relationships))fail("invalid import graph node");
            nodes[row.id]=row;
            Object.keys(row.properties).forEach(function(k){var value=row.properties[k], valid=scalar(value);
                if(Array.isArray(value))valid=value.length<=4096 && value.every(scalar);
                if(map(value)){
                    valid=same(Object.keys(value).sort(),["$type","hex"]) && value.$type==="ArrayBuffer" &&
                        typeof value.hex==="string" && value.hex.length<=131072 && /^(?:[0-9a-f]{2})*$/.test(value.hex);
                    if(valid){binaryBytes+=value.hex.length/2;valid=binaryBytes<=500000;}
                }
                if(!k || !valid)fail("unsupported import graph property");
            });
            Object.keys(row.relationships).forEach(function(k){var link=row.relationships[k];
                exact(link,["cardinality","ordered","destinations"]);array(link.destinations);
                if(!k || ["ToOne","ToMany"].indexOf(link.cardinality)<0 || typeof link.ordered!=="boolean" ||
                        (link.cardinality==="ToOne" && link.destinations.length>1))fail("invalid import graph relationship");
                if(!link.ordered)link.destinations.sort();
            });
        });
        raw.nodes.forEach(function(row){Object.keys(row.relationships).forEach(function(k){var seen={};
            row.relationships[k].destinations.forEach(function(id){guid(id);
                if(!nodes[id] || seen[id])fail("missing/duplicate import graph destination");seen[id]=true;
            });
        });});
        var reached={}, pending=[], roots={};
        raw.roots.forEach(function(id){guid(id);if(!nodes[id] || roots[id])fail("missing/duplicate import root");roots[id]=true;pending.push(id);});
        if(!pending.length)fail("empty import roots");
        while(pending.length){var id=pending.pop();if(reached[id])continue;reached[id]=true;
            Object.keys(nodes[id].relationships).forEach(function(k){nodes[id].relationships[k].destinations.forEach(function(d){pending.push(d);});});
        }
        if(Object.keys(reached).length!==raw.nodes.length)fail("unreachable import graph nodes");
        raw.roots.sort();raw.nodes.sort(function(a,b){return a.id<b.id?-1:1;});return raw;
    }
    function census(raw){
        var result=clone(array(raw)), seen={};
        result.forEach(function(row){
            exact(row,["id","entity","isValid","assetPath"]);guid(row.id);
            if(seen[row.id] || row.entity!=="AudioFile" || typeof row.isValid!=="boolean" ||
                    (row.isValid?typeof row.assetPath!=="string" || !row.assetPath:row.assetPath!==null))fail("invalid full AudioFile census");
            seen[row.id]=true;
        });
        result.sort(function(a,b){return a.id<b.id?-1:1;});return result;
    }
    function byId(state){var result={};state.nodes.forEach(function(n){result[n.id]=n;});return result;}
    function pathKey(path){
        if(typeof String.prototype.normalize!=="function" && /[^\x00-\x7f]/.test(path))fail("Unicode path normalization unavailable");
        return (typeof String.prototype.normalize==="function"?path.normalize("NFC"):path).toLowerCase();
    }
    function state(rawGraph,rawCensus){
        var g=graph(rawGraph), c=census(rawCensus), nodes=byId(g), live={};
        c.forEach(function(row){if(row.isValid){var n=nodes[row.id];relative(row.assetPath);
            if(!n || n.entity!=="AudioFile" || (n.path!==null && n.path!=="asset:/"+row.assetPath) || n.properties.assetPath!==row.assetPath)
                fail("AudioFile graph/census disagreement");live[row.id]=true;
        }else if(nodes[row.id])fail("tombstone cannot be a live graph node");});
        g.nodes.forEach(function(n){if(n.entity==="AudioFile" && !live[n.id])fail("AudioFile absent from full live census");});
        return clone({graph:g,census:c});
    }
    var callbacks=["identity","readGraph","readCensus","lookup","readAssetPath","requirePermission","importAudio"];
    callbacks=callbacks.concat(owned?["assertOwnedInput"]:["assertDestinationAbsent","moveAudio"]);
    if(!env || callbacks.some(function(k){return typeof env[k]!=="function";}))
        fail("fixed repository import callbacks required");
    var contract=clone(suppliedContract), before=state(suppliedGraph,suppliedCensus);
    var fields=["schema","kind","contract_sha256","project_path","workspace_id","source_file","source_sha256",
        "transient_asset_path","asset_path","root_folder_id","folder_id","audio_properties","audio_relationships","authorization_scope"];
    exact(contract,fields.concat(owned?["owned_file","assets_root"]:[]));
    if(contract.schema!==1 || contract.kind!==(owned?"exact_owned_audio_registration":"exact_new_audio_import") || typeof contract.contract_sha256!=="string" ||
            !/^[0-9a-f]{64}$/.test(contract.contract_sha256) || typeof contract.source_sha256!=="string" ||
            !/^[0-9a-f]{64}$/.test(contract.source_sha256) || contract.project_path!==before.graph.project_path ||
            contract.workspace_id!==before.graph.workspace_id)fail("invalid fixed import binding");
    absolute(contract.source_file);
    var basename=contract.source_file.replace(/\\/g,"/").split("/").pop();
    if(relative(contract.transient_asset_path)!==(owned?contract.asset_path:basename) || relative(contract.asset_path).split("/").pop()!==basename)
        fail("import cannot rename source or hide transient root destination");
    if(owned){
        absolute(contract.owned_file);
        if(typeof contract.assets_root!=="string" || /[\\/]$/.test(contract.assets_root))fail("exact runtime Assets root required");
        absolute(contract.assets_root+"/__path_validation_only.wav");
        if(contract.owned_file.replace(/\\/g,"/")!==contract.assets_root.replace(/\\/g,"/")+"/"+contract.asset_path ||
                contract.source_file.replace(/\\/g,"/")===contract.owned_file.replace(/\\/g,"/"))
            fail("owned SDK input must be the distinct exact final Assets path");
    }
    var firstPath=owned?contract.asset_path:basename;
    var rootId=guid(contract.root_folder_id), folderId=guid(contract.folder_id), nodes=byId(before.graph);
    var registry=nodes[rootId], workspace=nodes[contract.workspace_id], folder=nodes[folderId];
    if(!registry || registry.entity!=="MasterAssetFolder" || !workspace || workspace.entity!=="Workspace" ||
            !same(workspace.relationships.masterAssetFolder,{cardinality:"ToOne",ordered:false,destinations:[rootId]}) ||
            !same(registry.relationships.workspace,{cardinality:"ToOne",ordered:false,destinations:[workspace.id]}) ||
            !registry.relationships.assets || registry.relationships.assets.cardinality!=="ToMany" || registry.relationships.assets.ordered!==false)
        fail("exact reciprocal Workspace/MasterAssetFolder registry required");
    before.census.forEach(function(row){if(row.isValid){
        if(!same(nodes[row.id].relationships.masterAssetFolder,{cardinality:"ToOne",ordered:false,destinations:[rootId]}) ||
                registry.relationships.assets.destinations.indexOf(row.id)<0)fail("existing AudioFile/registry inverse is incomplete");
    }});
    var subdir=contract.asset_path.split("/").slice(0,-1).join("/");
    if(subdir){
        if(!folder || folder.entity!=="EncodableAsset" || folder.properties.assetPath!==subdir+"/" ||
                !same(folder.relationships.masterAssetFolder,{cardinality:"ToOne",ordered:false,destinations:[rootId]}) ||
                registry.relationships.assets.destinations.indexOf(folderId)<0)
            fail("exact existing classified folder path/registry required");
    }else if(folderId!==rootId)fail("root import requires the exact master registry");
    var scope=contract.authorization_scope;
    exact(scope,["schema","project_path","workspace_id","imports","existing_objects","related_refs","deletions"]);
    var grant={source_file:contract.source_file,source_sha256:contract.source_sha256,
                transient_asset_path:contract.transient_asset_path,asset_path:contract.asset_path,
                root_folder_id:rootId,folder_id:folderId,new_entity:"AudioFile"};
    if(owned){grant.owned_file=contract.owned_file;grant.assets_root=contract.assets_root;}
    if(scope.schema!==1 || scope.project_path!==contract.project_path || scope.workspace_id!==contract.workspace_id || !same(scope.deletions,[]) ||
            !same(scope.imports,[grant]))fail("independent exact import grant required");
    if(!same(scope.existing_objects,[{id:rootId,entity:"MasterAssetFolder",relationships:["assets"]}]))
        fail("only exact master registry membership change is supported");
    if(!map(contract.audio_properties) || contract.audio_properties.assetPath!==firstPath || !map(contract.audio_relationships))
        fail("complete reviewed new-AudioFile template required");
    var p=contract.audio_properties;
    if(typeof p.channelCount!=="number" || Math.floor(p.channelCount)!==p.channelCount || p.channelCount<=0 || p.channelCount>65535 ||
            typeof p.frequencyInKHz!=="number" || !isFinite(p.frequencyInKHz) || p.frequencyInKHz<=0 ||
            typeof p.length!=="number" || !isFinite(p.length) || p.length<=0 || typeof p.color!=="string" ||
            typeof p.note!=="string" || typeof p.isStreaming!=="boolean")fail("invalid reviewed source layout/default property types");
    var links=contract.audio_relationships, refs=[rootId];if(folderId!==rootId)refs.push(folderId);refs.sort();
    exact(links,["dataReferees","encodingSettings","masterAssetFolder","programmerSounds","sounds"]);
    Object.keys(links).forEach(function(k){
        if(!same(links[k],{cardinality:k==="masterAssetFolder"?"ToOne":"ToMany",ordered:false,
                destinations:k==="masterAssetFolder"?[rootId]:[]}))fail("new audio cannot attach existing consumers/settings");
    });
    if(!same(scope.related_refs,refs))fail("new audio references need exact independent grants");
    before.census.forEach(function(row){if(row.isValid &&
            [pathKey(firstPath),pathKey(contract.asset_path)].indexOf(pathKey(row.assetPath))>=0)fail("import path/alias already exists in Studio");});
    function identity(){var actual=clone(env.identity());
        if(!same(actual,{project_path:contract.project_path,workspace_id:contract.workspace_id}))fail("import project switched");
    }
    function ownedInput(){if(env.assertOwnedInput(contract.owned_file,contract.asset_path,contract.source_sha256)!==true)
        fail("original held file authority is unavailable");}
    function permission(){if(env.requirePermission()!==true)fail("consumed import authority is unavailable");identity();if(owned)ownedInput();}
    function read(record,key){
        identity();var raw={graph:null,census:null};
        if(record)record[key]=raw;
        raw.graph=clone(env.readGraph(before.graph.roots.slice()));
        raw.census=clone(env.readCensus());
        identity();var observed=state(raw.graph,raw.census);
        if(record)record[key]=observed;
        return observed;
    }
    function prove(wanted,result,label){
        var record=result.observations[label]={first:null,second:null};
        permission();var first=read(record,"first");
        permission();var second=read(record,"second");
        if(!same(first,second) || !same(second,wanted))fail("complete import graph/census differs at "+label);
        return second;
    }
    function object(id,entity){var o=env.lookup(id);
        if(!o || o.isValid!==true || String(o.id)!==id || String(o.entity)!==entity)fail("import object identity/type changed");return o;
    }
    function expected(id,final){
        var wanted=clone(before), g=wanted.graph, lookup=byId(g);
        var row={id:id,entity:"AudioFile",path:null,
            properties:clone(contract.audio_properties),relationships:clone(links)};
        row.properties.assetPath=final?contract.asset_path:firstPath;
        lookup[rootId].relationships.assets.destinations.push(id);g.nodes.push(row);
        wanted.census.push({id:id,entity:"AudioFile",isValid:true,assetPath:row.properties.assetPath});
        return state(g,wanted.census);
    }
    // Validate the complete new template before any host callback or SDK write.
    var placeholder, placeholderIndex=0, known={};
    Object.keys(nodes).forEach(function(id){known[id]=true;});before.census.forEach(function(r){known[r.id]=true;});
    do {
        if(placeholderIndex>40000)fail("template placeholder budget exceeded");
        var suffix=(placeholderIndex++).toString(16);
        placeholder="{ffffffff-ffff-ffff-ffff-"+("000000000000"+suffix).slice(-12)+"}";
    }while(known[placeholder]);
    expected(placeholder,false);expected(placeholder,true);
    function errorData(error){
        var result={name:"Error",message:String(error),evidence_complete:true,unreadable_fields:{}};
        ["name","message","code","fn","backtrace","detail","stack"].forEach(function(k){
            try {if(error!==null && error!==undefined && error[k]!==undefined)result[k]=clone(error[k]);}
            catch(e){result.evidence_complete=false;result.unreadable_fields[k]=String(e);}
        });
        return result;
    }
    function absent(path){if(env.assertDestinationAbsent(path)!==true)fail("physical/model import destination appeared: "+path);}
    function inputReady(){
        if(owned)ownedInput();
        else {absent(basename);if(contract.asset_path!==basename)absent(contract.asset_path);}
    }
    return {execute:function(){
        if(used)fail("import runtime cannot be replayed");used=true;
        var result={ok:false,phase:"before_import",attempted:false,move_attempted:false,returned_id:null,
            model_creation_verified:false,created_audio_id:null,observations:{},error:null,diagnostic_error:null,
            writes_may_have_applied:false,state_uncertain:false,rollback_confirmed:false,
            filesystem_ownership_verified:false,metadata_delta_verified:false,native_effects_qualified:false,public_dispatch_supported:false};
        try {
            prove(before,result,"before");object(rootId,"MasterAssetFolder");object(folderId,subdir?"EncodableAsset":"MasterAssetFolder");
            inputReady();
            prove(before,result,"before_sdk");
            inputReady();
            result.phase="sdk_import";result.attempted=true;result.writes_may_have_applied=true;
            var returned=env.importAudio(owned?contract.owned_file:contract.source_file);
            if(!returned || returned.isValid!==true || String(returned.entity)!=="AudioFile")fail("SDK did not return live AudioFile");
            var id=guid(String(returned.id));result.returned_id=id;
            if(nodes[id])fail("SDK returned a pre-existing graph object");
            before.census.forEach(function(row){if(row.id===id)fail("SDK returned existing/tombstone AudioFile");});
            if(env.readAssetPath(returned)!==firstPath)fail("SDK AudioFile is outside the reviewed initial path");
            result.phase="prove_new_audio";var imported=expected(id,false);prove(imported,result,"after_import");
            object(id,"AudioFile");result.model_creation_verified=true;result.created_audio_id=id;
            if(!owned && contract.asset_path!==basename){
                result.phase="before_classification";object(folderId,"EncodableAsset");
                absent(contract.asset_path);
                prove(imported,result,"before_move");
                var audio=object(id,"AudioFile");
                if(env.readAssetPath(audio)!==basename)fail("owned transient AudioFile path changed");
                prove(imported,result,"before_move_sdk");
                absent(contract.asset_path);
                result.phase="sdk_classification";result.move_attempted=true;
                // The documented boolean is diagnostic only; prove actual path
                // and full model instead of retrying false/undefined results.
                var moved=env.moveAudio(audio,contract.asset_path);
                if(moved===undefined)result.move_return={kind:"undefined"};
                else if(scalar(moved))result.move_return={kind:"scalar",value:moved};
                else fail("classification returned unqualified data");
            }
            result.phase="prove_final";prove(expected(id,true),result,"final");
            if(env.readAssetPath(object(id,"AudioFile"))!==contract.asset_path)fail("final AudioFile path disagrees");
            prove(expected(id,true),result,"handoff");
            result.ok=true;result.phase="complete";
        } catch(error) {
            result.error=errorData(error);
            result.state_uncertain=result.writes_may_have_applied;
            try {read(result,"diagnostic_state");}catch(diagnostic){result.diagnostic_error=errorData(diagnostic);}
        }
        // Each owned observation is already lossless/bounded. A combined report
        // may exceed one graph's4MiB cap; the host must persist/transport it with
        // its existing authenticated report codec, never drop evidence here.
        return result;
    }};
}
    // END EMBEDDED audio_import_runtime.js

    // BEGIN EMBEDDED json_report_store.js
/* Fixed JSON report store. No Studio calls, eval, IO or dispatch. A report is
 * data, not permission or native completion proof. UTF-8 chunks keep aggregate
 * evidence out of the bounded Script Server envelope; nothing is truncated. */
function createJsonReportStore(value) {
    var CHUNK=65536,LIMIT=64*1024*1024,parts=[],hex="",size=0,discarded=false;
    // Validate before stringify: never invoke accessors/toJSON, omit hidden or
    // symbolic evidence, coerce nonfinite values, or replace invalid Unicode.
    var work=0,characters=0,active=[];
    function string(s){
        characters+=s.length;if(characters>LIMIT)throw Error('Full report exceeds character budget');
        for(var i=0;i<s.length;i++){var c=s.charCodeAt(i);
            if(c>=0xd800 && c<=0xdbff){var lo=s.charCodeAt(++i);
                if(!(lo>=0xdc00 && lo<=0xdfff))throw Error('Unpaired report surrogate');}
            else if(c>=0xdc00 && c<=0xdfff)throw Error('Unpaired report surrogate');
        }
    }
    function check(v,depth){
        // A fixed actor can retain ten separately bounded 500k-value states,
        // a diagnostic state and independently bounded native error fields.
        // Aggregate capacity must not be smaller than valid constituent reports.
        if(++work>16000000 || depth>100)throw Error('Full report traversal budget exceeded');
        if(v===null || typeof v==='boolean')return;
        if(typeof v==='string'){string(v);return;}
        if(typeof v==='number'){
            if(!isFinite(v) || (v===0 && 1/v===-Infinity))throw Error('Lossy JSON report number');return;}
        if(!v || typeof v!=='object' || active.indexOf(v)!==-1)throw Error('Non-JSON/cyclic report data');
        if(typeof Object.getOwnPropertySymbols==='function' && Object.getOwnPropertySymbols(v).length)
            throw Error('Symbol report evidence');
        var array=Array.isArray(v),proto=Object.getPrototypeOf(v),keys=Object.getOwnPropertyNames(v);
        if(array){
            if(proto!==Array.prototype || v.length>2000000 || keys.length!==v.length+1 || Object.keys(v).length!==v.length)
                throw Error('Non-dense/extra report array data');
            keys=[];for(var index=0;index<v.length;index++){
                if(!Object.prototype.hasOwnProperty.call(v,String(index)))throw Error('Sparse report array');
                keys.push(String(index));}
        }else if(proto!==Object.prototype && proto!==null)throw Error('Non-plain report data');
        active.push(v);
        keys.forEach(function(k){var d=Object.getOwnPropertyDescriptor(v,k);
            if(!d.enumerable || !Object.prototype.hasOwnProperty.call(d,'value'))throw Error('Accessor/hidden report evidence');
            string(k);check(d.value,depth+1);
        });active.pop();
    }
    if(!value || typeof value!=="object" || Array.isArray(value))
        throw Error("Report must be a JSON object");
    check(value,0);var text=JSON.stringify(value);
    var h=[0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19];
    var k=[0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
        0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
        0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
        0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
        0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
        0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
        0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
        0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2];
    var block=[];
    function rr(x,n){return (x>>>n)|(x<<(32-n));}
    function hashByte(v){
        block.push(v);if(block.length!==64)return;
        var w=[],j,x,y,a=h[0],b=h[1],c=h[2],d=h[3],e=h[4],f=h[5],g=h[6],q=h[7];
        for(j=0;j<16;j++)w[j]=(block[4*j]<<24)|(block[4*j+1]<<16)|(block[4*j+2]<<8)|block[4*j+3];
        for(j=16;j<64;j++){x=w[j-15];y=w[j-2];w[j]=(w[j-16]+(rr(x,7)^rr(x,18)^(x>>>3))+w[j-7]+(rr(y,17)^rr(y,19)^(y>>>10)))>>>0;}
        for(j=0;j<64;j++){
            x=(q+(rr(e,6)^rr(e,11)^rr(e,25))+((e&f)^((~e)&g))+k[j]+w[j])>>>0;
            y=((rr(a,2)^rr(a,13)^rr(a,22))+((a&b)^(a&c)^(b&c)))>>>0;
            q=g;g=f;f=e;e=(d+x)>>>0;d=c;c=b;b=a;a=(x+y)>>>0;
        }
        var words=[a,b,c,d,e,f,g,q];for(j=0;j<8;j++)h[j]=(h[j]+words[j])>>>0;block=[];
    }
    function byte(v){
        if(++size>LIMIT)throw Error("Full report exceeds byte budget; never truncate");
        hashByte(v);hex+=("0"+v.toString(16)).slice(-2);
        if(size%CHUNK===0){parts.push(hex);hex="";}
    }
    for(var i=0;i<text.length;i++){
        var v=text.charCodeAt(i);
        if(v>=0xd800 && v<=0xdbff){
            var lo=text.charCodeAt(++i);
            if(!(lo>=0xdc00 && lo<=0xdfff))throw Error("Report has unpaired surrogate; no replacement decoding");
            v=0x10000+((v-0xd800)<<10)+(lo-0xdc00);
            byte(0xf0|(v>>>18));byte(0x80|((v>>>12)&63));byte(0x80|((v>>>6)&63));byte(0x80|(v&63));
        }else if(v>=0xdc00 && v<=0xdfff)throw Error("Report has unpaired surrogate; no replacement decoding");
        else if(v<128)byte(v);
        else if(v<2048){byte(0xc0|(v>>>6));byte(0x80|(v&63));}
        else{byte(0xe0|(v>>>12));byte(0x80|((v>>>6)&63));byte(0x80|(v&63));}
    }
    if(hex)parts.push(hex);
    var bitLength=size*8;hashByte(128);while(block.length!==56)hashByte(0);
    [0,0,0,0,(bitLength>>>24)&255,(bitLength>>>16)&255,(bitLength>>>8)&255,bitLength&255].forEach(hashByte);
    var digest=h.map(function(v){return ("00000000"+v.toString(16)).slice(-8);}).join("");text=null;
    return {
        manifest:function(){return {bytes:size,sha256:digest,chunk_bytes:CHUNK};},
        read:function(offset){
            if(discarded || typeof offset!=="number" || !isFinite(offset) || offset%CHUNK!==0 || offset<0 || offset>=size)
                throw Error("Invalid report chunk offset");
            return {offset:offset,hex:parts[offset/CHUNK],bytes:size,sha256:digest};
        },
        discard:function(){parts=[];discarded=true;}
    };
}
    // END EMBEDDED json_report_store.js

    // BEGIN EMBEDDED audio_import_completion.js
/* Private fixed one-import callback latch. NOT embedded/exported by Bridge.
 * Python remains the safety boundary: original process witness, full source /
 * Assets / Metadata / graph CAS, consumed Token, lease and durable receipts.
 * This module records a callback of one returned NEW AudioFile only; it NEVER
 * qualifies helpers/services, native terminal state, filesystem ownership,
 * listener removal, rollback or protection release.
 *
 * Trusted repository host only; no user callback/code/Studio menu/eval. Connect,
 * import and disconnect must close over the SAME native project/API instance.
 * Full report reads and exact revision/digest ACKs are necessary, not sufficient
 * evidence of Python durable publication. The host MUST publish and re-read
 * those bytes before ACK. Unknown dispatched work retains its original listener.
 */
var audioImportCompletionOriginalOwners=Object.create(null);
function getOriginalAudioImportCompletionLatch(suppliedBinding) {
    if(!suppliedBinding || typeof suppliedBinding!=='object')throw Error('Original completion binding required');
    var descriptor=Object.getOwnPropertyDescriptor(suppliedBinding,'session_key');
    if(!descriptor || !descriptor.enumerable || !Object.prototype.hasOwnProperty.call(descriptor,'value') ||
            typeof descriptor.value!=='string')throw Error('Original completion nonce must be data');
    var original=audioImportCompletionOriginalOwners[descriptor.value];
    if(!original)throw Error('No original completion owner; never reconstruct from JSON');
    original.inspect(suppliedBinding); // Full strict binding, not nonce-only adoption.
    return original;
}
function createAudioImportCompletionLatch(suppliedBinding, suppliedIds, host) {
    var HASH=/^[0-9a-f]{64}$/,GUID=/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/;
    var busy=false,store=null,manifest=null,served={},servedBytes=0,acked=null;
    var originals=[],rawErrors=[],rawFrames=[],rawReturns=[],phase='created',failed=false;
    function fail(message){throw Error(message);}
    function plain(v){return v && typeof v==='object' && !Array.isArray(v) &&
        (Object.getPrototypeOf(v)===Object.prototype || Object.getPrototypeOf(v)===null);}
    function copy(v) {
        var active=[],work=0;
        function check(x,depth) {
            if(++work>1000000 || depth>50)fail('Completion JSON budget exceeded; never truncate');
            if(x===null || typeof x==='boolean')return;
            if(typeof x==='string'){
                for(var i=0;i<x.length;i++){
                    var c=x.charCodeAt(i);
                    if(c>=0xd800 && c<=0xdbff){var next=x.charCodeAt(++i);
                        if(!(next>=0xdc00 && next<=0xdfff))fail('Invalid completion Unicode');}
                    else if(c>=0xdc00 && c<=0xdfff)fail('Invalid completion Unicode');
                }return;
            }
            if(typeof x==='number'){
                if(!isFinite(x) || (x===0 && 1/x===-Infinity))fail('Lossy completion number');return;
            }
            if(!x || typeof x!=='object' || active.indexOf(x)!==-1 ||
                    (typeof Object.getOwnPropertySymbols==='function' && Object.getOwnPropertySymbols(x).length))
                fail('Opaque/cyclic completion data');
            var keys=Object.getOwnPropertyNames(x),array=Array.isArray(x);
            if(array){
                if(Object.getPrototypeOf(x)!==Array.prototype || keys.length!==x.length+1 ||
                        Object.keys(x).length!==x.length || x.length>20000)fail('Non-dense completion array');
                keys=[];for(var index=0;index<x.length;index++)keys.push(String(index));
            }else if(!plain(x))fail('Non-plain completion data');
            active.push(x);
            keys.forEach(function(k){
                var d=Object.getOwnPropertyDescriptor(x,k);
                if(!d || !d.enumerable || !Object.prototype.hasOwnProperty.call(d,'value'))
                    fail('Accessor/hidden completion data');
                check(d.value,depth+1);
            });active.pop();
        }
        check(v,0);return JSON.parse(JSON.stringify(v));
    }
    function exact(v,keys){
        if(!plain(v) || JSON.stringify(Object.keys(v).sort())!==JSON.stringify(keys.slice().sort()))
            fail('Unknown completion fields');
    }
    function canonical(v){
        if(Array.isArray(v))return '['+v.map(canonical).join(',')+']';
        if(plain(v))return '{'+Object.keys(v).sort().map(function(k){return JSON.stringify(k)+':'+canonical(v[k]);}).join(',')+'}';
        return JSON.stringify(v);
    }
    function same(a,b){return canonical(a)===canonical(b);}
    if(typeof createJsonReportStore!=='function')fail('Fixed complete JSON report codec required');
    var fixed={};
    ['identity','requirePermission','readCensusIds','describeAudio','connect','importAudio','disconnect'].forEach(function(k){
        if(!host || typeof host[k]!=='function')fail('Fixed completion host callback required: '+k);
        fixed[k]=host[k];
    });
    function invoke(name,args){return fixed[name].apply(host,args||[]);}
    function callbacksUnchanged(){
        Object.keys(fixed).forEach(function(k){if(host[k]!==fixed[k])fail('Original native completion callback changed: '+k);});
    }
    var binding=copy(suppliedBinding);
    exact(binding,['schema','execution_sha256','actor_sha256','session_key','project_path','workspace_id',
        'studio_version','application_path','process_instance','source_file','asset_path']);
    if(binding.schema!==1 || Object.keys(binding).some(function(k){return k!=='schema' && typeof binding[k]!=='string';}) ||
            ['execution_sha256','actor_sha256','session_key','process_instance'].some(function(k){return !HASH.test(binding[k]);}) ||
            !GUID.test(binding.workspace_id) || !binding.studio_version || !binding.application_path ||
            !/\.fspro$/i.test(binding.project_path) || !/^(?:[A-Za-z]:[\\/]|\/).+\.wav$/i.test(binding.source_file) ||
            !binding.asset_path || binding.asset_path.length>512 || /[\\:\x00-\x1f\x7f<>"|?*]/.test(binding.asset_path) ||
            binding.asset_path.split('/').some(function(p){return !p || p==='.' || p==='..' || /[. ]$/.test(p);}))
        fail('Exact original completion binding required');
    var sourcePath=binding.source_file.replace(/\\/g,'/');
    if(sourcePath.length>32768 || sourcePath.indexOf('//')!==-1 ||
            sourcePath.replace(/^(?:[A-Za-z]:\/|\/)/,'').split('/').some(function(p){
                return !p || p==='.' || p==='..' || p.length>255 || /[. ]$/.test(p) ||
                    /[\x00-\x1f\x7f<>"|?*]/.test(p) || p.indexOf(':')!==-1;}) ||
            sourcePath.split('/').pop()!==binding.asset_path.split('/').pop())
        fail('Source lexical aliases/renames need a separately qualified policy');
    if(Object.prototype.hasOwnProperty.call(audioImportCompletionOriginalOwners,binding.session_key))
        fail('Original completion nonce cannot be reconstructed, adopted or replayed');
    if(Object.keys(audioImportCompletionOriginalOwners).length>=20000)
        fail('Original completion owner budget reached; retain existing owners');
    var originalIdentity={project_path:binding.project_path,workspace_id:binding.workspace_id,
        studio_version:binding.studio_version,application_path:binding.application_path,
        process_instance:binding.process_instance};
    function ids(raw) {
        var list=copy(raw),seen={};
        if(!Array.isArray(list) || list.length>20000)fail('Complete bounded pre-import GUID census required');
        list.forEach(function(id){if(typeof id!=='string' || !GUID.test(id) || seen[id])fail('Unknown/duplicate census GUID');seen[id]=true;});
        return list.sort();
    }
    var beforeIds=ids(suppliedIds),report={schema:1,binding:binding,revision:0,phase:phase,failed:false,
        connect_attempted:false,connect_returned:false,connect_return:null,
        dispatch_attempted:false,actor_returned:false,returned_audio:null,
        callback_receipt_observed:false,events:[],errors:[],
        disconnect_attempted:false,disconnect_returned:false,disconnect_return:null,
        listener_may_be_connected:false,listener_removal_qualified:false,evidence_complete:true,
        writes_may_have_applied:false,state_uncertain:false,native_effects_qualified:false,
        helpers_terminal_qualified:false,native_causality_qualified:false,filesystem_ownership_verified:false,
        metadata_delta_verified:false,protection_release_authorized:false,public_dispatch_supported:false};
    function bound(value){if(!same(copy(value),binding))fail('Original completion binding differs');}
    function errorData(error) {
        var value={evidence_complete:true,fields:{},unreadable_fields:{}};
        rawErrors.push(error);
        ['name','message','code','fn','backtrace','detail','stack'].forEach(function(k){
            try {var field=error===null || error===undefined?undefined:error[k];
                if(field!==undefined)value.fields[k]=copy(field);}
            catch(secondary){
                rawErrors.push(secondary);value.evidence_complete=false;
                try{value.unreadable_fields[k]=String(secondary);}catch(opaque){rawErrors.push(opaque);value.unreadable_fields[k]='unreadable diagnostic';}
            }
        });
        // Throwing opaque primitives are still failures; never a coerced success.
        if(!Object.keys(value.fields).length){
            try{value.thrown=copy(error);}catch(opaque){rawErrors.push(opaque);value.evidence_complete=false;}
        }
        return value;
    }
    function failure(error,at) {
        var previous=phase;
        failed=true;phase='failed';report.phase=phase;report.failed=true;report.callback_receipt_observed=false;
        var value=errorData(error);report.errors.push({phase:at,state_before:previous,error:value});
        report.evidence_complete=report.evidence_complete && value.evidence_complete;
        report.state_uncertain=report.dispatch_attempted || (report.connect_attempted && !report.connect_returned);
    }
    function publish() {
        report.phase=phase;report.revision++;acked=null;served={};servedBytes=0;store=null;manifest=null;
        try{store=createJsonReportStore(report);manifest=store.manifest();}
        catch(error){failure(error,'publish');report.evidence_complete=false;store=null;manifest=null;}
    }
    function identity() {
        callbacksUnchanged();
        if(!same(copy(invoke('identity')),originalIdentity))fail('Original completion process/project/version changed');
        callbacksUnchanged();
    }
    function authority() {
        identity();
        if(invoke('requirePermission',[copy(binding)])!==true)fail('Original consumed completion authority/pins unavailable');
        identity();
        if(failed)fail('Original callback has already failed');
    }
    function census() {
        authority();var value=ids(invoke('readCensusIds'));authority();
        if(!same(value,beforeIds))fail('Pre-dispatch AudioFile census changed; do not adopt watcher births');
    }
    function audio(object,record) {
        identity();var value=copy(invoke('describeAudio',[object]));
        if(record)record(value); // Preserve even a readable but invalid native row.
        identity();
        exact(value,['id','entity','isValid','asset_path']);
        if(typeof value.id!=='string' || !GUID.test(value.id) || value.entity!=='AudioFile' ||
                value.isValid!==true || value.asset_path!==binding.asset_path || beforeIds.indexOf(value.id)!==-1)
            fail('Callback/return is not a new live AudioFile at the exact initial path');
        return value;
    }
    function matched() {
        if(report.actor_returned && report.events.length===1 && report.events[0].audio &&
                same(report.returned_audio,report.events[0].audio) && !failed){
            report.callback_receipt_observed=true;phase='observed';
        }else if(report.actor_returned && report.events.length)
            fail('Completion callback does not match the returned new AudioFile');
    }
    function listener(object) {
        // Never throw into the SDK dispatcher; preserve every event/error instead.
        var frame=Array.prototype.slice.call(arguments);rawFrames.push(frame);
        frame.forEach(function(value){originals.push(value);});
        var event={index:report.events.length,phase:phase,arity:frame.length,
            audio:null,argument_values:[]};report.events.push(event);
        try{
            if(frame.length!==1)frame.forEach(function(value,index){
                try{event.argument_values.push({index:index,kind:'json',value:copy(value)});}
                catch(error){
                    rawErrors.push(error);report.evidence_complete=false;
                    event.argument_values.push({index:index,kind:'opaque',evidence_complete:false});
                }
            });
            if(arguments.length!==1)fail('Callback arity is not the documented single AudioFile');
            if(failed || (phase!=='dispatching' && phase!=='awaiting_callback'))
                fail('Completion callback outside original dispatched call');
            if(report.events.length!==1)fail('Duplicate/unmatched completion callback');
            authority();event.audio=audio(object,function(value){event.audio=value;});authority();
            if(report.actor_returned)matched();
        }catch(error){failure(error,'callback');}
        publish();
    }
    function returnKind(value,key) {
        if(value===undefined){report[key]={kind:'undefined'};return report[key];}
        var data;
        try{data=copy(value);report[key]={kind:'json',value:data};}
        catch(error){
            report[key]={kind:'opaque',evidence_complete:false};report.evidence_complete=false;throw error;
        }
        if(data!==true)fail('Unqualified native listener return value');
        return {kind:'boolean',value:true};
    }
    function acknowledged() {
        if(!manifest || !report.evidence_complete || !acked ||
                acked.revision!==report.revision || acked.sha256!==manifest.sha256)
            fail('Exact fully served current report must be durably acknowledged first');
    }
    function action(value,allowed,fn) {
        bound(value);
        if(busy)fail('Completion command reentry refused');
        if(allowed.indexOf(phase)<0)fail('Completion phase cannot be replayed or skipped');
        busy=true;
        try{return fn();}
        finally{busy=false;}
    }
    publish();
    var owner={
        arm:function(value){return action(value,['created'],function(){
            try{
                authority();census();authority();
                phase='connecting';report.connect_attempted=true;report.listener_may_be_connected=true;
                var returned=invoke('connect',[listener]);report.connect_returned=true;
                rawReturns.push({phase:'connect',value:returned});
                report.connect_return=returnKind(returned,'connect_return');
                authority();phase='armed';
            }catch(error){failure(error,'arm');publish();throw error;}
            publish();return copy(report);
        });},
        dispatch:function(value){return action(value,['armed'],function(){
            var returned;
            try{
                acknowledged();authority();census();authority();
                phase='dispatching';report.dispatch_attempted=true;report.writes_may_have_applied=true;
                report.state_uncertain=true;
                returned=invoke('importAudio',[binding.source_file]);report.actor_returned=true;originals.push(returned);
                rawReturns.push({phase:'import',value:returned});
                report.returned_audio=audio(returned,function(value){report.returned_audio=value;});authority();
                phase='awaiting_callback';matched();
            }catch(error){failure(error,'dispatch');publish();throw error;}
            publish();return returned; // The actual SDK object, not an adopted GUID.
        });},
        disconnect:function(value){return action(value,['armed','observed','failed'],function(){
            if(report.dispatch_attempted && (failed || !report.callback_receipt_observed))
                fail('Unknown dispatched import must retain the original listener');
            if(!report.connect_attempted || report.disconnect_attempted)
                fail('No original listener or cleanup already attempted');
            // Listener cleanup is NOT a project write or pin release. Keep the
            // exact original identity and full report ACK even after revocation.
            try{
                acknowledged();identity();
                phase='disconnecting';report.disconnect_attempted=true;
                var returned=invoke('disconnect',[listener]);report.disconnect_returned=true;
                rawReturns.push({phase:'disconnect',value:returned});
                report.disconnect_return=returnKind(returned,'disconnect_return');identity();
                if(failed && report.dispatch_attempted)fail('Callback failure during listener cleanup');
                phase='disconnected';
                // A returned void/true is diagnostic, NOT removal qualification.
                report.listener_may_be_connected=true;
            }catch(error){failure(error,'disconnect');publish();throw error;}
            publish();return copy(report);
        });},
        inspect:function(value){bound(value);return copy(report);},
        manifest:function(value){bound(value);if(!manifest)fail('Full completion report is not serializable');return copy(manifest);},
        read:function(value,offset){
            bound(value);if(!store)fail('Full completion report unavailable');
            var chunk=store.read(offset);
            if(!served[offset]){served[offset]=true;servedBytes+=chunk.hex.length/2;}
            return chunk;
        },
        acknowledge:function(value,ack){
            bound(value);ack=copy(ack);exact(ack,['revision','sha256']);
            if(busy || !manifest || !report.evidence_complete || typeof ack.revision!=='number' ||
                    !isFinite(ack.revision) || Math.floor(ack.revision)!==ack.revision || ack.revision<0 ||
                    ack.revision>9007199254740991 ||
                    ack.revision!==report.revision || ack.sha256!==manifest.sha256 || servedBytes!==manifest.bytes)
                fail('Unknown/incomplete/stale completion report ACK');
            acked=ack;return {revision:report.revision,sha256:manifest.sha256};
        },
        retainedDiagnostics:function(){
            // Trusted owner failure handoff only. Raw opaque native references
            // stay alive; no public JSON endpoint can discard/coerce them.
            return {binding:copy(binding),native_objects:originals.slice(),raw_errors:rawErrors.slice(),
                callback_arguments:rawFrames.map(function(frame){return frame.slice();}),
                native_returns:rawReturns.map(function(entry){return {phase:entry.phase,value:entry.value};})};
        }
    };
    // Strong original references survive a lost constructor/dispatch reply.
    // No automatic GC/TTL/reconstruction, including failed or disconnected data.
    audioImportCompletionOriginalOwners[binding.session_key]=owner;
    return owner;
}

/* Explicit opt-in pairing with the ORIGINAL owned-input model verifier.
 * Neither old/default factory nor shared Bridge changes. The full original
 * Token/file/Metadata owner must drive arm -> durable full ACK -> execute ->
 * await callback -> durable full ACK -> disconnect, retaining all protections.
 * Model report ok before a delayed callback is NOT a completion receipt.
 */
function createCompletionObservedOwnedRuntime(suppliedBinding, contract, graph, census, host) {
    if(typeof createOwnedAudioRegistrationRuntime!=='function')
        throw Error('Fixed owned-input runtime required for completion pairing');
    var keys=['identity','requirePermission','readGraph','readCensus','lookup','readAssetPath',
        'assertOwnedInput','describeAudio','connect','importAudio','disconnect'],original={},completion=null;
    keys.forEach(function(k){
        if(!host || typeof host[k]!=='function')throw Error('Fixed paired host callback missing: '+k);
        original[k]=host[k];
    });
    function unchanged(){
        keys.forEach(function(k){if(host[k]!==original[k])throw Error('Original paired host callback changed: '+k);});
    }
    function call(k,args){unchanged();return original[k].apply(host,args||[]);}
    var runtime=createOwnedAudioRegistrationRuntime(contract,graph,census,{
        identity:function(){var value=call('identity');return {project_path:value.project_path,workspace_id:value.workspace_id};},
        requirePermission:function(){return call('requirePermission');},
        readGraph:function(roots){return call('readGraph',[roots]);},
        readCensus:function(){return call('readCensus');},
        lookup:function(id){return call('lookup',[id]);},
        readAssetPath:function(audio){return call('readAssetPath',[audio]);},
        assertOwnedInput:function(file,path,hash){return call('assertOwnedInput',[file,path,hash]);},
        importAudio:function(file){
            if(!completion || file!==binding.source_file)throw Error('Original completion actor/source differs');
            return completion.dispatch(binding);
        }
    });
    // The old constructor above fully validates/clones all actor/graph/census
    // data before any host/native call, including accessors and unknown fields.
    var actor=JSON.parse(JSON.stringify(contract)),known=census.map(function(row){return row.id;});
    completion=createAudioImportCompletionLatch(suppliedBinding,known,{
        identity:function(){unchanged();return call('identity');},
        requirePermission:function(){unchanged();return call('requirePermission');},
        readCensusIds:function(){
            var rows=call('readCensus');
            if(!Array.isArray(rows) || rows.length>20000)throw Error('Paired full AudioFile census required');
            return rows.map(function(row){
                if(!row || Object.keys(row).sort().join(',')!=='assetPath,entity,id,isValid' ||
                        row.entity!=='AudioFile' || typeof row.isValid!=='boolean' ||
                        (row.isValid?(typeof row.assetPath!=='string' || !row.assetPath):row.assetPath!==null))
                    throw Error('Paired live/tombstone census is incomplete');
                return row.id;
            });
        },
        describeAudio:function(audio){return call('describeAudio',[audio]);},
        connect:function(listener){return call('connect',[listener]);},
        importAudio:function(file){return call('importAudio',[file]);},
        disconnect:function(listener){return call('disconnect',[listener]);}
    });
    var binding=completion.inspect(suppliedBinding).binding;
    if(actor.kind!=='exact_owned_audio_registration' || binding.actor_sha256!==actor.contract_sha256 ||
            binding.project_path!==actor.project_path || binding.workspace_id!==actor.workspace_id ||
            binding.source_file!==actor.owned_file || binding.asset_path!==actor.asset_path)
        throw Error('Completion binding is not the exact original owned actor');
    return {completion:completion,execute:function(value){
        var status=completion.inspect(value);
        if(status.phase!=='armed' || status.failed)throw Error('Paired completion listener must be armed first');
        return runtime.execute();
    }};
}
    // END EMBEDDED audio_import_completion.js

    // BEGIN EMBEDDED audio_import_session.js
/* Fixed owned-input import session. Python owns authentication, the original
 * CREATE_NEW/Assets pins, Token, continuous lease and durable receipt chain.
 * This controller never certifies those facts or native asynchronous effects. */
function createOwnedAudioImportSession(host) {
    var state=null,started=false,HASH=/^[0-9a-f]{64}$/;
    function fail(s){throw Error(s);}
    ['identity','readGraph','readCensus','lookup','readAssetPath','importAudio',
        'requirePermission','assertOwnedInput'].forEach(function(k){
        if(!host || typeof host[k]!=='function')fail('Missing fixed owned-import host callback: '+k);
    });
    function copy(v){return JSON.parse(JSON.stringify(v));}
    function canonical(v){
        if(Array.isArray(v))return '['+v.map(canonical).join(',')+']';
        if(v && typeof v==='object')return '{'+Object.keys(v).sort().map(function(k){return JSON.stringify(k)+':'+canonical(v[k]);}).join(',')+'}';
        return JSON.stringify(v);
    }
    function exact(v,keys){if(!v || typeof v!=='object' || Array.isArray(v) ||
        (Object.getPrototypeOf(v)!==Object.prototype && Object.getPrototypeOf(v)!==null) ||
        (typeof Object.getOwnPropertySymbols==='function' && Object.getOwnPropertySymbols(v).length) ||
        canonical(Object.getOwnPropertyNames(v).sort())!==canonical(keys.slice().sort()))fail('Unknown owned-import fields');
        keys.forEach(function(k){var d=Object.getOwnPropertyDescriptor(v,k);
            if(!d || !d.enumerable || !Object.prototype.hasOwnProperty.call(d,'value'))fail('Non-data owned-import field');});}
    function identity(binding){var value=host.identity();
        if(!value || value.project_path!==binding.project_path || value.workspace_id!==binding.workspace_id)
            fail('Owned-import project identity changed');}
    function owned(binding){
        exact(binding,['plan_id','plan_hash','session_key','contract_sha256','project_path','workspace_id']);
        if(Object.keys(binding).some(function(k){return typeof binding[k]!=='string';}))fail('Non-string import binding');
        if(!state || canonical(binding)!==canonical(state.binding))fail('Owned-import session binding differs');
        identity(binding);return state;
    }
    function permission(binding){
        var current=owned(binding);if(current.phase!=='executing')fail('Import permission outside dispatch');
        if(host.requirePermission(copy(binding))!==true)fail('Import authority denied or unknown');
        owned(binding);return true;
    }
    function snapshot(current){return {session_open:current.phase!=='closed',binding:copy(current.binding),
        phase:current.phase,dispatch_attempted:current.attempted,execution_returned:current.returned,
        result_available:!!current.store,result_manifest:current.manifest?copy(current.manifest):null,
        result_served_bytes:current.served_bytes,
        result_fully_served:!!current.manifest && current.served_bytes===current.manifest.bytes,
        error:current.error,native_effects_qualified:false,filesystem_ownership_verified:false};}
    function runtime(binding,data){
        exact(data,['contract','graph','census']);
        if(!data.contract || data.contract.kind!=='exact_owned_audio_registration' ||
            data.contract.contract_sha256!==binding.contract_sha256 || data.contract.project_path!==binding.project_path ||
            data.contract.workspace_id!==binding.workspace_id)fail('Owned import actor differs from bound plan');
        return createOwnedAudioRegistrationRuntime(data.contract,data.graph,data.census,{
            identity:host.identity,readGraph:host.readGraph,readCensus:host.readCensus,lookup:host.lookup,
            readAssetPath:host.readAssetPath,importAudio:function(file){
                var current=owned(binding);
                if(current.completion){
                    if(file!==current.completionBinding.source_file)fail('Completion source differs from original actor');
                    return current.completion.dispatch(current.completionBinding);
                }
                return host.importAudio(file);
            },
            requirePermission:function(){return permission(binding);},
            assertOwnedInput:function(file,path,sha256){permission(binding);
                var good=host.assertOwnedInput(file,path,sha256,copy(binding));
                permission(binding);return good===true;}
        });
    }
    function completionState(binding){
        var current=owned(binding);
        if(!current.completion)fail('No original completion observer is armed');
        return current;
    }
    function completionSnapshot(current){
        var value=current.completion.inspect(current.completionBinding);
        var manifest=null;
        try{manifest=current.completion.manifest(current.completionBinding);}
        catch(error){current.completionManifestError=error;}
        var acknowledgement=current.completionAck;
        if(!manifest || !acknowledgement || acknowledgement.revision!==value.revision ||
                acknowledgement.sha256!==manifest.sha256)acknowledgement=null;
        return {binding:copy(value.binding),revision:value.revision,phase:value.phase,failed:value.failed,
            evidence_complete:value.evidence_complete,manifest:manifest,acknowledgement:copy(acknowledgement),
            dispatch_attempted:value.dispatch_attempted,callback_receipt_observed:value.callback_receipt_observed,
            disconnect_attempted:value.disconnect_attempted,disconnect_returned:value.disconnect_returned,
            listener_may_be_connected:value.listener_may_be_connected,native_effects_qualified:false,
            helpers_terminal_qualified:false,listener_removal_qualified:false,protection_release_authorized:false};
    }
    return {
        beginTransfer:function(binding,manifest){
            if(started)fail('Import controller cannot be replayed, adopted or reopened');
            exact(binding,['plan_id','plan_hash','session_key','contract_sha256','project_path','workspace_id']);
            if(binding.plan_id!=='register_owned_audio' || ['plan_hash','session_key','contract_sha256'].some(function(k){
                return typeof binding[k]!=='string' || !HASH.test(binding[k]);}) ||
                typeof binding.project_path!=='string' || !binding.project_path ||
                typeof binding.workspace_id!=='string' || !/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/.test(binding.workspace_id))
                fail('Invalid owned-import binding');
            exact(manifest,['nonce','bytes','sha256']);
            binding=copy(binding);manifest=copy(manifest);
            identity(binding);var receiver=createJsonDataReceiver(manifest);identity(binding);
            state={binding:copy(binding),receiver:receiver,transfer_manifest:copy(manifest),manifest:null,runtime:null,attempted:false,
                returned:false,phase:'receiving',error:null,store:null,raw:null,served:{},served_bytes:0};started=true;
            return {nonce:manifest.nonce,received:0,sha256:manifest.sha256};
        },
        transfer:function(binding,operation,chunk){
            var current=owned(binding);
            try {
                if(current.phase!=='receiving')fail('Import transfer is terminal');
                if(operation==='append'){exact(chunk,['nonce','offset','hex']);return current.receiver.append(chunk);}
                if(operation!=='commit')fail('Unknown import transfer operation');
                exact(chunk,['nonce']);
                var data=current.receiver.commit(chunk),ready=runtime(current.binding,data);
                owned(binding);current.actor=copy(data.contract);current.runtime=ready;current.phase='ready';
                return {nonce:current.transfer_manifest.nonce,received:current.transfer_manifest.bytes,
                    sha256:current.transfer_manifest.sha256};
            }catch(error){
                // Do not let an attempted replay demote executing/completed state.
                if(current.phase==='receiving'){current.phase='transfer_failed';current.error=String(error);current.receiver.abort();}
                throw error;
            }
        },
        armCompletion:function(binding,supplied){
            var current=owned(binding);
            if(current.phase!=='ready' || current.attempted || current.completion)
                fail('Completion must be independently armed once before original execution');
            exact(supplied,['schema','execution_sha256','actor_sha256','session_key','project_path','workspace_id',
                'studio_version','application_path','process_instance','source_file','asset_path']);
            if(supplied.execution_sha256!==binding.plan_hash || supplied.actor_sha256!==binding.contract_sha256 ||
                    supplied.session_key!==binding.session_key || supplied.project_path!==binding.project_path ||
                    supplied.workspace_id!==binding.workspace_id || supplied.source_file!==current.actor.owned_file ||
                    supplied.asset_path!==current.actor.asset_path)
                fail('Completion is not the exact original owned actor/session');
            var native=host.completionHost(copy(supplied));
            var rows=host.readCensus();
            if(!Array.isArray(rows))fail('Complete original completion census required');
            current.completionBinding=copy(supplied);current.completionAck=null;
            current.completion=createAudioImportCompletionLatch(supplied,rows.map(function(row){return row.id;}),{
                identity:native.identity,
                requirePermission:function(){
                    var active=owned(binding);
                    if(['ready','executing','completed'].indexOf(active.phase)<0)
                        fail('Completion authority outside original owned execution');
                    return host.requirePermission(copy(binding))===true;
                },
                readCensusIds:function(){return host.readCensus().map(function(row){return row.id;});},
                describeAudio:native.describeAudio,connect:native.connect,
                importAudio:native.importAudio,disconnect:native.disconnect
            });
            // Retain the original observer even if native connect throws.
            current.completion.arm(current.completionBinding);
            return completionSnapshot(current);
        },
        inspectCompletion:function(binding){return completionSnapshot(completionState(binding));},
        readCompletion:function(binding,offset){var current=completionState(binding);
            return current.completion.read(current.completionBinding,offset);},
        acknowledgeCompletion:function(binding,ack){var current=completionState(binding);
            current.completionAck=current.completion.acknowledge(current.completionBinding,ack);
            return completionSnapshot(current);},
        disconnectCompletion:function(binding){var current=completionState(binding);
            current.completion.disconnect(current.completionBinding);return completionSnapshot(current);},
        execute:function(binding){
            var current=owned(binding);
            if(current.phase!=='ready' || current.attempted)fail('Import already attempted or not ready');
            current.attempted=true;current.phase='executing';
            try {
                current.raw=current.runtime.execute();current.returned=true;
                current.store=createJsonReportStore(current.raw);current.manifest=current.store.manifest();
                current.raw=null;current.phase='completed';
            }catch(error){current.error=String(error);current.phase='execution_failed';throw error;}
            return snapshot(current);
        },
        inspect:function(binding){return snapshot(owned(binding));},
        readResult:function(binding,offset){
            var current=owned(binding);if(current.phase!=='completed' || !current.store)fail('Import report is unavailable');
            var chunk=current.store.read(offset);
            if(!current.served[String(offset)]){current.served[String(offset)]=true;current.served_bytes+=chunk.hex.length/2;}
            return chunk;
        },
        close:function(binding,acknowledgement){
            var current=owned(binding);exact(acknowledgement,['result_sha256']);
            if(current.phase==='closed'){
                if(acknowledgement.result_sha256!==(current.manifest?current.manifest.sha256:null))fail('Closed import acknowledgement differs');
                return snapshot(current);
            }
            if(current.phase==='executing' || current.phase==='execution_failed')fail('Unknown import execution must not be closed');
            if(current.completion){
                var completion=completionSnapshot(current);
                if(completion.phase!=='disconnected' || completion.failed || !completion.evidence_complete ||
                        !completion.acknowledgement)
                    fail('Pending/failed/unpublished completion observer cannot be discarded by close');
            }
            if(current.attempted && (!current.store || current.served_bytes!==current.manifest.bytes ||
                    acknowledgement.result_sha256!==current.manifest.sha256))
                fail('Full import result digest acknowledgement required before close');
            if(!current.attempted && acknowledgement.result_sha256!==null)fail('Unattempted import has no result acknowledgement');
            current.receiver.abort();if(current.store)current.store.discard();current.store=null;
            current.runtime=null;current.phase='closed';return snapshot(current);
        }
    };
}
    // END EMBEDDED audio_import_session.js

    // Compact closed-session acknowledgement only. No adoption, report payload,
    // SDK retry, filesystem operation or automatic recovery is retained here.
    var lastClosedOwnedImport=null;
    function importBinding(input) {
        return {plan_id:input.planId,plan_hash:input.planHash,session_key:input.importSessionKey,
            contract_sha256:input.contractSha256,project_path:input.projectFile,workspace_id:input.workspaceId};
    }
    function importCallState(input,extra,closedAllowed) {
        exactTransferFields(input,["nonce","planId","planHash","importSessionKey","contractSha256","projectFile","workspaceId"].concat(extra||[]));
        if(B._session)return requirePlan(input);
        if(closedAllowed && lastClosedOwnedImport)return lastClosedOwnedImport;
        throw new BridgeError("E_NO_SESSION","No owned-import session is available.");
    }
    B.beginOwnedAudioImport = guarded("beginOwnedAudioImport",function(input){
        if(B._session)throw new BridgeError("E_SESSION_MISMATCH","An existing session cannot be adopted for import.");
        exactTransferFields(input,["nonce","planId","planHash","importSessionKey","contractSha256","projectFile","workspaceId","transfer","ownedInput"]);
        var binding=importBinding(input),handoff=input.ownedInput;
        if(lastClosedOwnedImport && input.importSessionKey===lastClosedOwnedImport.importSessionKey)
            throw new BridgeError("E_SESSION_MISMATCH","A closed import key must not be reused.");
        exactTransferFields(handoff,["owned_file","asset_path","source_sha256"]);
        if(typeof handoff.owned_file!=="string" || typeof handoff.asset_path!=="string" ||
                typeof handoff.source_sha256!=="string" || !/^[0-9a-f]{64}$/.test(handoff.source_sha256))
            throw new BridgeError("E_BAD_ARGS","Exact owned-input handoff is required.");
        handoff=JSON.parse(JSON.stringify(handoff));
        function permission(owned) {
            var current=requirePlan({planId:owned.plan_id,planHash:owned.plan_hash,
                importSessionKey:owned.session_key,contractSha256:owned.contract_sha256});
            if(current.ownedImportController!==controller)
                throw new BridgeError("E_SESSION_MISMATCH","Owned-import controller changed.");
            return true;
        }
        var controller=createOwnedAudioImportSession({
            identity:function(){return {project_path:String(studio.project.filePath),workspace_id:String(studio.project.workspace.id)};},
            lookup:function(id){return studio.project.lookup(id);},
            readGraph:function(roots){return readPathPreservationGraph(roots,20000);},
            readCensus:function(){var value=readAudioImportCensus(20000);
                if(value.truncated!==false || value.error!==null || value.problems.length ||
                        value.project_path!==binding.project_path || value.workspace_id!==binding.workspace_id){
                    var error=Error("Complete owned-import AudioFile census unavailable");error.detail=value;throw error;}
                return value.audio_files;},
            readAssetPath:function(audio){return audio.getAssetPath();},
            importAudio:function(file){return studio.project.importAudioFile(file);},
            completionHost:function(confirmed){
                var project=studio.project,connect=project.audioFileImportedConnect,
                    importer=project.importAudioFile,disconnect=project.audioFileImportedDisconnect;
                if(typeof connect!=="function" || typeof importer!=="function" || typeof disconnect!=="function")
                    throw Error("Fixed native import-completion method APIs unavailable");
                function identity(){
                    if(studio.project!==project || project.audioFileImportedConnect!==connect ||
                            project.importAudioFile!==importer || project.audioFileImportedDisconnect!==disconnect)
                        throw Error("Original native completion project/API changed");
                    return {project_path:String(project.filePath),workspace_id:String(project.workspace.id),
                        studio_version:String(studio.version.toString()),application_path:String(studio.application.filePath),
                        // Opaque original OS/socket witness key is authenticated
                        // by Python on EVERY call; JS cannot certify that witness.
                        process_instance:confirmed.process_instance};
                }
                return {identity:identity,connect:function(fn){identity();return connect.call(project,fn);},
                    importAudio:function(file){identity();return importer.call(project,file);},
                    disconnect:function(fn){identity();return disconnect.call(project,fn);},
                    describeAudio:function(object){identity();return {id:String(object.id),
                        entity:String(object.entity),isValid:object.isValid===true,asset_path:object.getAssetPath()};}};
            },
            requirePermission:permission,
            // This checks ONLY the exact Python handoff, NOT OS file ownership.
            // The real Python Token/lease host must keep original CREATE_NEW and
            // existing Assets read pins live throughout dispatch/result recovery.
            // No public write path may infer those handles from this acknowledgement.
            assertOwnedInput:function(file,path,sha256,owned){permission(owned);
                return file===handoff.owned_file && path===handoff.asset_path && sha256===handoff.source_sha256;}
        });
        var receipt=controller.beginTransfer(binding,input.transfer);
        B._session={planId:binding.plan_id,planHash:binding.plan_hash,projectFile:binding.project_path,
            workspaceId:binding.workspace_id,importSessionKey:binding.session_key,importContractSha256:binding.contract_sha256,
            ownedImportController:controller,created:[],touched:{},journal:[],declared:{},openedAt:Date.now()};
        lastClosedOwnedImport=null;return receipt;
    });
    B.transferOwnedAudioImport = guarded("transferOwnedAudioImport",function(input){
        var current=importCallState(input,["operation","chunk"]);
        return current.ownedImportController.transfer(importBinding(input),input.operation,input.chunk);
    });
    B.executeOwnedAudioImport = guarded("executeOwnedAudioImport",function(input){
        return importCallState(input).ownedImportController.execute(importBinding(input));
    });
    B.inspectOwnedAudioImport = guarded("inspectOwnedAudioImport",function(input){
        return importCallState(input,[],true).ownedImportController.inspect(importBinding(input));
    });
    B.readOwnedAudioImportResult = guarded("readOwnedAudioImportResult",function(input){
        return importCallState(input,["offset"]).ownedImportController.readResult(importBinding(input),input.offset);
    });
    B.armOwnedAudioImportCompletion = guarded("armOwnedAudioImportCompletion",function(input){
        return importCallState(input,["completionBinding"]).ownedImportController.armCompletion(importBinding(input),input.completionBinding);
    });
    B.inspectOwnedAudioImportCompletion = guarded("inspectOwnedAudioImportCompletion",function(input){
        return importCallState(input,[],true).ownedImportController.inspectCompletion(importBinding(input));
    });
    B.readOwnedAudioImportCompletion = guarded("readOwnedAudioImportCompletion",function(input){
        return importCallState(input,["offset"],true).ownedImportController.readCompletion(importBinding(input),input.offset);
    });
    B.acknowledgeOwnedAudioImportCompletion = guarded("acknowledgeOwnedAudioImportCompletion",function(input){
        return importCallState(input,["acknowledgement"]).ownedImportController.acknowledgeCompletion(importBinding(input),input.acknowledgement);
    });
    B.disconnectOwnedAudioImportCompletion = guarded("disconnectOwnedAudioImportCompletion",function(input){
        return importCallState(input).ownedImportController.disconnectCompletion(importBinding(input));
    });
    B.closeOwnedAudioImport = guarded("closeOwnedAudioImport",function(input){
        var current=importCallState(input,["resultSha256"],true);
        var result=current.ownedImportController.close(importBinding(input),{result_sha256:input.resultSha256});
        lastClosedOwnedImport=current;B._session=null;return result;
    });

    function refreshBinding(input) {
        return {plan_id:input.planId,plan_hash:input.planHash,session_key:input.refreshSessionKey,
            contract_sha256:input.contractSha256,project_path:input.projectFile,workspace_id:input.workspaceId};
    }
    function refreshCallState(input,extra) {
        exactTransferFields(input,["nonce","planId","planHash","refreshSessionKey","contractSha256","projectFile","workspaceId"].concat(extra||[]));
        return requirePlan(input);
    }
    B.beginAudioRefresh = guarded("beginAudioRefresh",function(input){
        if(B._session)throw new BridgeError("E_SESSION_MISMATCH","An existing session cannot be adopted for refresh.");
        exactTransferFields(input,["nonce","planId","planHash","refreshSessionKey","contractSha256","projectFile","workspaceId","transfer"]);
        var binding=refreshBinding(input);
        var controller=createAudioRefreshSession({
            identity:function(){return {project_path:String(studio.project.filePath),workspace_id:String(studio.project.workspace.id)};},
            lookup:function(id){return studio.project.lookup(id);},
            readGraph:function(roots){return readPathPreservationGraph(roots,20000);},
            requirePermission:function(owned){
                var current=requirePlan({planId:owned.plan_id,planHash:owned.plan_hash,refreshSessionKey:owned.session_key,contractSha256:owned.contract_sha256});
                if(current.audioRefreshController!==controller)throw new BridgeError("E_SESSION_MISMATCH","Refresh controller ownership changed.");
                return true;
            }
        });
        var receipt=controller.beginTransfer(binding,input.transfer);
        B._session={planId:input.planId,planHash:input.planHash,projectFile:input.projectFile,workspaceId:input.workspaceId,
            refreshSessionKey:input.refreshSessionKey,refreshContractSha256:input.contractSha256,audioRefreshController:controller,
            created:[],touched:{},journal:[],declared:{},openedAt:Date.now()};
        return receipt;
    });
    B.transferAudioRefresh = guarded("transferAudioRefresh",function(input){
        var current=refreshCallState(input,["operation","chunk"]);
        return current.audioRefreshController.transfer(refreshBinding(input),input.operation,input.chunk);
    });
    B.executeAudioRefresh = guarded("executeAudioRefresh",function(input){
        var current=refreshCallState(input);
        return current.audioRefreshController.execute(refreshBinding(input));
    });
    B.closeAudioRefresh = guarded("closeAudioRefresh",function(input){
        var current=refreshCallState(input);
        var result=current.audioRefreshController.close(refreshBinding(input));
        B._session=null;return result;
    });

    B.beginEventSoundRecovery = guarded("beginEventSoundRecovery", function(input) {
        if(B._session)throw new BridgeError("E_SESSION_MISMATCH","An existing session must not be adopted for recovery.");
        var planId=requireString(input,"planId"), planHash=requireString(input,"planHash"), key=requireString(input,"recoverySessionKey");
        if(!/^[0-9a-f]{64}$/.test(planHash) || !/^[0-9a-f]{64}$/.test(key))
            throw new BridgeError("E_BAD_ARGS","Recovery requires exact plan SHA and execution-specific key.");
        var allowed=["nonce","planId","planHash","recoverySessionKey","authorization","contract","transfer","contractSha256"];
        Object.keys(input).forEach(function(k){if(allowed.indexOf(k)<0)throw new BridgeError("E_BAD_ARGS","Recovery cannot mix modes or arguments.");});
        var binding={planId:planId,planHash:planHash,recoverySessionKey:key};
        var projectFile=String(studio.project.filePath),workspaceId=String(studio.project.workspace.id);
        if(!input.authorization || input.authorization.project_path!==projectFile || input.authorization.workspace_id!==workspaceId)
            throw new BridgeError("E_SESSION_MISMATCH","Recovery authority differs from the live project.");
        if(input.transfer) {
            if(Object.prototype.hasOwnProperty.call(input,"contract") || !/^[0-9a-f]{64}$/.test(input.contractSha256))
                throw new BridgeError("E_BAD_ARGS","Transfer must bind a contract digest without inline data.");
            var receiver=createJsonDataReceiver(input.transfer);
            B._session={planId:planId,planHash:planHash,projectFile:projectFile,workspaceId:workspaceId,
                eventSoundRecoveryReceiver:receiver,recoverySessionKey:key,recoveryContractSha256:input.contractSha256,
                recoveryAuthorization:JSON.parse(JSON.stringify(input.authorization)),recoveryTransfer:JSON.parse(JSON.stringify(input.transfer)),
                recoveryTransferFailed:false,recoveryResult:null,created:[],touched:{},journal:[],declared:{},openedAt:Date.now()};
            return {nonce:input.transfer.nonce,received:0,sha256:input.transfer.sha256};
        }
        var contract=JSON.parse(JSON.stringify(input.contract));
        var runtime=recoveryRuntime(input.authorization,contract,binding);
        B._session={planId:planId,planHash:planHash,projectFile:projectFile,workspaceId:workspaceId,
            eventSoundRecoveryRuntime:runtime,recoverySessionKey:key,recoveryContractSha256:contract.contract_sha256,
            recoveryResult:null,created:[],touched:{},journal:[],declared:{},openedAt:Date.now()};
        return {planId:planId,planHash:planHash,kind:"event_sound_recovery",contractSha256:contract.contract_sha256};
    });
    function recoveryRuntime(authorization,contract,binding) {
        return createEventSoundRecoveryRuntime(authorization,contract,{
            guard:function(){requirePlan(binding);},
            identity:function(){return {project_path:String(studio.project.filePath),workspace_id:String(studio.project.workspace.id)};},
            lookup:function(id){return studio.project.lookup(id);},
            readDiagnostic:function(){return readEventSoundRecoveryGraph(contract.roots,20000,contract.authorization.sound_id);},
            readOrdinary:function(){return readPathPreservationGraph(contract.roots,20000);},
            deleteExact:function(object){return studio.project.deleteObject(object);}
        });
    }
    function recoveryDataCanonical(value) {
        if(Array.isArray(value))return "["+value.map(recoveryDataCanonical).join(",")+"]";
        if(value && typeof value==="object")return "{"+Object.keys(value).sort().map(function(k){
            return JSON.stringify(k)+":"+recoveryDataCanonical(value[k]);}).join(",")+"}";
        return JSON.stringify(value);
    }
    B.transferEventSoundRecovery = guarded("transferEventSoundRecovery",function(input){
        var state=requirePlan(input);
        try {
            if(!state.eventSoundRecoveryReceiver || state.recoveryTransferFailed || state.eventSoundRecoveryRuntime)
                throw new Error("Recovery transfer is not active; retry forbidden.");
            if(input.contractSha256!==state.recoveryContractSha256)
                throw new Error("Recovery transfer contract changed.");
            if(input.operation==="append")return state.eventSoundRecoveryReceiver.append(input.chunk);
            if(input.operation!=="commit")throw new Error("Unknown recovery transfer operation.");
            var data=state.eventSoundRecoveryReceiver.commit(input.chunk);
            if(Object.keys(data).sort().join("|")!=="authorization|contract" ||
               recoveryDataCanonical(data.authorization)!==recoveryDataCanonical(state.recoveryAuthorization) ||
               !data.contract || data.contract.contract_sha256!==state.recoveryContractSha256)
                throw new Error("Transferred recovery authority/contract differs.");
            state.eventSoundRecoveryRuntime=recoveryRuntime(data.authorization,data.contract,
                {planId:state.planId,planHash:state.planHash,recoverySessionKey:state.recoverySessionKey});
            return {nonce:state.recoveryTransfer.nonce,received:state.recoveryTransfer.bytes,sha256:state.recoveryTransfer.sha256};
        } catch(error) {state.recoveryTransferFailed=true;
            if(state.eventSoundRecoveryReceiver)state.eventSoundRecoveryReceiver.abort();throw error;}
    });
    B.executeEventSoundRecovery = guarded("executeEventSoundRecovery",function(input){
        var state=requirePlan(input);
        if(!state.eventSoundRecoveryRuntime || state.recoveryTransferFailed)
            throw new BridgeError("E_BAD_ARGS","Recovery contract transfer is incomplete or failed.");
        if(input.contractSha256!==state.recoveryContractSha256)
            throw new BridgeError("E_SESSION_MISMATCH","Recovery contract digest differs.");
        state.recoveryResult=state.eventSoundRecoveryRuntime.execute();
        return state.recoveryResult;
    });
    B.closeEventSoundRecovery = guarded("closeEventSoundRecovery",function(input){
        var state=requirePlan(input);
        if(input.contractSha256!==state.recoveryContractSha256)
            throw new BridgeError("E_SESSION_MISMATCH","Recovery close contract digest differs.");
        var result={planId:state.planId,contractSha256:state.recoveryContractSha256,
            sessionClosed:true,rollbackConfirmed:false,recoveryResult:state.recoveryResult};
        B._session=null;return result;
    });

    function referenceRuntime(authorization,contract) {
        return createEventReferenceRuntime(authorization,contract,{
            canonical:scalarCanonical, ownership:referenceInstrumentOwnership,
            error:function(message,detail){return new BridgeError("E_AMBIGUOUS",message,detail);},
            resolve:function(ref){return resolveLive(ref,"Event reference");},
            identity:function(){return {project_path:String(studio.project.filePath),workspace_id:String(studio.project.workspace.id).toLowerCase(),
                tool_version:String(studio.version.toString()),application_path:String(studio.application.filePath),build_number:studio.version.buildNumber};},
            readGraph:function(ref,cap){return scalarGraphCore(readEventGraph(ref,cap),false);},
            readCensus:function(cap){return readAudioConsumers(cap,true);}
        });
    }
    function exactTransferFields(input,allowed) {
        Object.keys(input).forEach(function(key){
            if(allowed.indexOf(key)<0)throw new BridgeError("E_BAD_ARGS","Unknown reference transfer field: "+key);
        });
    }

    function abortPlaylistModeGraphTransfer(state) {
        if(state.playlistModeGraphReceiver){
            try { state.playlistModeGraphReceiver.abort(); } catch (error) {}
        }
        state.playlistModeGraphReceiver=null;
        state.playlistModeGraphCommitted=null;
        state.playlistModeGraphTransfer=null;
        state.playlistModeGraphSessionKey=null;
        state.playlistModeGraphOperationId=null;
        state.playlistModeGraphTransferFailed=false;
    }
    function exactModeGraphTransferFields(input,allowed) {
        Object.keys(input).forEach(function(key){
            if(allowed.indexOf(key)<0)throw new BridgeError("E_BAD_ARGS","Unknown mode-graph transfer field: "+key);
        });
    }
    B.beginPlaylistModeGraphTransfer = guarded("beginPlaylistModeGraphTransfer",function(input){
        var state=requirePlan(input);
        exactModeGraphTransferFields(input,["nonce","planId","operationId","projectFile","workspaceId","modeGraphSessionKey","transfer"]);
        if(state.playlistModeGraphReceiver || state.playlistModeGraphCommitted)
            throw new BridgeError("E_BAD_ARGS","A mode-graph transfer is already open.");
        if(state.playlistModeGraphTransferFailed)
            throw new BridgeError("E_BAD_ARGS","Mode-graph transfer is terminal; retry forbidden.");
        if(typeof input.operationId!=="string" || !/^[A-Za-z0-9_.-]{1,128}$/.test(input.operationId))
            throw new BridgeError("E_BAD_ARGS","Scoped writes need a reviewed operationId.");
        if(typeof input.modeGraphSessionKey!=="string" || !/^[0-9a-f]{64}$/.test(input.modeGraphSessionKey))
            throw new BridgeError("E_BAD_ARGS","Exact mode-graph session key required.");
        var identity=literalPlanIdentity();
        if(input.projectFile!==identity.projectFile || input.workspaceId!==identity.workspaceId ||
                input.projectFile!==state.projectFile || input.workspaceId!==state.workspaceId)
            throw new BridgeError("E_SESSION_MISMATCH","Mode-graph transfer project/workspace changed.");
        var receiver=createJsonDataReceiver(input.transfer);
        state.playlistModeGraphReceiver=receiver;
        state.playlistModeGraphTransfer=JSON.parse(JSON.stringify(input.transfer));
        state.playlistModeGraphSessionKey=input.modeGraphSessionKey;
        state.playlistModeGraphOperationId=input.operationId;
        state.playlistModeGraphTransferFailed=false;
        state.playlistModeGraphCommitted=null;
        return {nonce:input.transfer.nonce,received:0,sha256:input.transfer.sha256};
    });
    B.transferPlaylistModeGraphs = guarded("transferPlaylistModeGraphs",function(input){
        var state=requirePlan(input);
        try {
            exactModeGraphTransferFields(input,["nonce","planId","operationId","modeGraphSessionKey","operation","chunk"]);
            if(!state.playlistModeGraphReceiver)
                throw new Error("No mode-graph transfer to manage.");
            if(input.modeGraphSessionKey!==state.playlistModeGraphSessionKey || input.operationId!==state.playlistModeGraphOperationId)
                throw new BridgeError("E_SESSION_MISMATCH","Mode-graph transfer session or operation changed.");
            if(input.operation==="close") {
                if(Object.prototype.hasOwnProperty.call(input,"chunk"))throw new Error("Close cannot include data.");
                abortPlaylistModeGraphTransfer(state);
                return {planId:state.planId,transferClosed:true};
            }
            if(state.playlistModeGraphTransferFailed || state.playlistModeGraphCommitted)
                throw new Error("Mode-graph transfer is terminal; retry forbidden.");
            if(input.operation==="append")return state.playlistModeGraphReceiver.append(input.chunk);
            if(input.operation!=="commit")throw new Error("Unknown mode-graph transfer operation.");
            var data=state.playlistModeGraphReceiver.commit(input.chunk);
            if(!data || Object.keys(data).sort().join("|")!=="beforeGraph|sourceGraph")
                throw new Error("Transferred mode graphs or fields differ.");
            if(!data.beforeGraph || typeof data.beforeGraph!=="object" || Array.isArray(data.beforeGraph) ||
                    !data.sourceGraph || typeof data.sourceGraph!=="object" || Array.isArray(data.sourceGraph))
                throw new Error("Transferred mode graphs are not objects.");
            state.playlistModeGraphCommitted={
                nonce:state.playlistModeGraphTransfer.nonce,
                bytes:state.playlistModeGraphTransfer.bytes,
                sha256:state.playlistModeGraphTransfer.sha256,
                beforeGraph:data.beforeGraph,
                sourceGraph:data.sourceGraph
            };
            return {nonce:state.playlistModeGraphTransfer.nonce,received:state.playlistModeGraphTransfer.bytes,sha256:state.playlistModeGraphTransfer.sha256};
        } catch(error) {
            if(input && input.operation==="close")throw error;
            state.playlistModeGraphTransferFailed=true;
            if(state.playlistModeGraphReceiver){
                try { state.playlistModeGraphReceiver.abort(); } catch (abortError) {}
            }
            throw error;
        }
    });

    B.beginEventReferenceTransfer = guarded("beginEventReferenceTransfer",function(input){
        if(B._session)throw new BridgeError("E_SESSION_MISMATCH","An existing session cannot be adopted.");
        exactTransferFields(input,["nonce","planId","planHash","eventReferenceSessionKey","contractSha256","projectFile","workspaceId","transfer"]);
        var planId=requireString(input,"planId");
        ["planHash","eventReferenceSessionKey","contractSha256"].forEach(function(key){
            if(typeof input[key]!=="string" || !/^[0-9a-f]{64}$/.test(input[key]))
                throw new BridgeError("E_BAD_ARGS","Exact reference hashes/key required.");
        });
        if(input.projectFile!==String(studio.project.filePath) || input.workspaceId!==String(studio.project.workspace.id))
            throw new BridgeError("E_SESSION_MISMATCH","Reference transfer project/workspace changed.");
        var receiver=createJsonDataReceiver(input.transfer);
        B._session={planId:planId,planHash:input.planHash,projectFile:input.projectFile,workspaceId:input.workspaceId,
            eventReferenceReceiver:receiver,eventReferenceTransfer:JSON.parse(JSON.stringify(input.transfer)),
            eventReferenceTransferFailed:false,eventReferenceApplyAttempted:false,eventReferenceRuntime:null,
            eventReferenceSessionKey:input.eventReferenceSessionKey,eventReferenceContractSha256:input.contractSha256,
            declared:{},created:[],touched:{},journal:[],operationRefs:{},scopeIds:{},containerExpectations:{},openedAt:Date.now()};
        return {nonce:input.transfer.nonce,received:0,sha256:input.transfer.sha256};
    });
    B.transferEventReference = guarded("transferEventReference",function(input){
        var state=requirePlan(input);
        if(!state.eventReferenceReceiver || state.eventReferenceApplyAttempted)
            throw new BridgeError("E_BAD_ARGS","No unwritten reference transfer to manage.");
        try {
            exactTransferFields(input,["nonce","planId","planHash","eventReferenceSessionKey","contractSha256","operation","chunk"]);
            if(input.contractSha256!==state.eventReferenceContractSha256)
                throw new Error("Reference transfer contract digest changed.");
            if(input.operation==="close") {
                if(Object.prototype.hasOwnProperty.call(input,"chunk"))throw new Error("Close cannot include data.");
                state.eventReferenceReceiver.abort();B._session=null;
                return {planId:state.planId,sessionClosed:true,rollbackConfirmed:false};
            }
            if(state.eventReferenceTransferFailed || state.eventReferenceRuntime)
                throw new Error("Reference transfer is terminal; retry forbidden.");
            if(input.operation==="append")return state.eventReferenceReceiver.append(input.chunk);
            if(input.operation!=="commit")throw new Error("Unknown reference transfer operation.");
            var data=state.eventReferenceReceiver.commit(input.chunk);
            if(Object.keys(data).sort().join("|")!=="authorization|contract|declaredTargets" || !data.contract ||
                    data.contract.contract_sha256!==state.eventReferenceContractSha256 || !Array.isArray(data.declaredTargets))
                throw new Error("Transferred reference contract or fields differ.");
            var refs=data.contract.resolved || {},declared={};
            ["owner","instrument","previous","destination"].forEach(function(key){
                if(!refs[key] || typeof refs[key].id!=="string" || !GUID_RE.test(refs[key].id))
                    throw new Error("Transferred reference identity is invalid.");
                declared[refs[key].id]=true;
            });
            if(recoveryDataCanonical(data.declaredTargets)!==recoveryDataCanonical(Object.keys(declared).sort()))
                throw new Error("Reference declarations must be the exact unique resolved identities.");
            state.eventReferenceRuntime=referenceRuntime(data.authorization,data.contract);
            state.declared=declared;
            return {nonce:state.eventReferenceTransfer.nonce,received:state.eventReferenceTransfer.bytes,sha256:state.eventReferenceTransfer.sha256};
        } catch(error) {state.eventReferenceTransferFailed=true;state.eventReferenceReceiver.abort();throw error;}
    });

    function physicalSessionConfirmation(state,opened) {
        var contract=state.physicalInstanceBinding.contract;
        return {planId:state.planId,sessionOpen:opened,physicalInstanceLimit:{
            event:contract.request.event,mixer:contract.request.mixer,contractSha256:contract.contract_sha256}};
    }

    B.beginPlan = guarded("beginPlan", function (input) {
        if (B._session) {
            throw new BridgeError(
                "E_SESSION_MISMATCH",
                "Plan " + B._session.planId + " is still open. Close it with endPlan or abortPlan."
            );
        }
        var originalIdentity=literalPlanIdentity();
        var planId = requireString(input, "planId");
        var declaredList = input.declaredTargets;
        if (!declaredList || typeof declaredList.length !== "number") {
            throw new BridgeError("E_BAD_ARGS", "declaredTargets must be an array.");
        }
        var declared = {};
        var accepted = [];
        for (var i = 0; i < declaredList.length; i++) {
            var ref = String(declaredList[i]);
            if (!GUID_RE.test(ref) && !PATH_RE.test(ref)) {
                throw new BridgeError(
                    "E_BAD_ARGS",
                    "declaredTargets entry is not a {guid} or typed path: " + ref
                );
            }
            declared[ref] = true;
            var entry = { ref: ref, resolved: false, id: null, path: null };
            /* Resolve now and record the id too. Some containers cannot report
               their own path -- the master event folder's getPath() returns null --
               so matching an ancestor chain by path alone would never see a target
               the caller declared by path. A target that does not resolve yet is
               fine: a plan may declare something it is about to create. */
            var object = studio.project.lookup(ref);
            if (object && isLive(object)) {
                entry.resolved = true;
                entry.id = String(object.id);
                entry.path = pathOf(object);
                declared[entry.id] = true;
                if (entry.path) {
                    declared[entry.path] = true;
                }
            }
            accepted.push(entry);
        }
        var authorizationScope = input.authorizationScope || null;
        if(input.playlistScalarComposition!==undefined && typeof input.playlistScalarComposition!=="boolean")
            throw new BridgeError("E_BAD_ARGS","Playlist composition intent must be boolean.");
        if(input.playlistScalarComposition===true && (!authorizationScope || input.pathAuthorizationScope ||
                input.eventReferenceAuthorizationScope!==undefined || input.eventReferenceContract!==undefined))
            throw new BridgeError("E_BAD_ARGS","Playlist composition requires its independent field scope, without other session modes.");
        if(input.playlistScalarComposition!==true && input.playlistScalarBaselines!==undefined)
            throw new BridgeError("E_BAD_ARGS","Playlist baselines must be paired with composition intent.");
        var playlistScalarBaselines=input.playlistScalarComposition===true ?
            playlistScalarOpening(input.playlistScalarBaselines) : {};
        if(input.pathAuthorizationScope && authorizationScope)
            throw new BridgeError("E_BAD_ARGS","Path and other write scopes cannot be mixed.");
        var pathRuntime=input.pathAuthorizationScope ? createPathRuntime(input.pathAuthorizationScope,input.pathSteps) : null;
        var eventReferenceRuntime=null;
        if(input.eventReferenceAuthorizationScope!==undefined || input.eventReferenceContract!==undefined) {
            if(authorizationScope || input.pathAuthorizationScope || !input.eventReferenceAuthorizationScope || !input.eventReferenceContract)
                throw new BridgeError("E_BAD_ARGS","Event reference scope/contract must be paired and cannot mix write modes.");
            if(typeof input.eventReferenceSessionKey!=="string" || !/^[0-9a-f]{64}$/.test(input.eventReferenceSessionKey) ||
                    typeof input.planHash!=="string" || !/^[0-9a-f]{64}$/.test(input.planHash))
                throw new BridgeError("E_BAD_ARGS","Event reference sessions require an execution-specific key and exact plan SHA-256.");
            var eventRefs=input.eventReferenceContract.resolved || {};
            ["owner","instrument","previous","destination"].forEach(function(key){
                if(!eventRefs[key] || !declared[eventRefs[key].id])
                    throw new BridgeError("E_TARGET_NOT_DECLARED","Every Event reference identity must be declared explicitly.");
            });
            eventReferenceRuntime=referenceRuntime(input.eventReferenceAuthorizationScope,input.eventReferenceContract);
        }
        if (authorizationScope && authorizationScope.deletions && authorizationScope.deletions.length)
            throw new BridgeError("E_BAD_ARGS", "parameter-selector authorization_scope deletions must be empty");
        var scopeIds = {};
        function captureScopeRef(ref) {
            if (typeof ref !== "string") throw new BridgeError("E_BAD_ARGS", "Invalid scope reference.");
            if (/^op:[A-Za-z0-9_.-]{1,128}$/.test(ref)) return;
            var object = resolveLive(ref, "authorizationScope");
            scopeIds[ref] = String(object.id);
        }
        if (authorizationScope) {
            var rowKeys = ["existing_objects", "create_under", "command_targets"], listKeys = ["audio_refs", "parameters", "banks", "buses", "snapshot_targets"];
            for (var rk = 0; rk < rowKeys.length; rk++) {
                var scopeRows = authorizationScope[rowKeys[rk]] || [];
                for (var sr = 0; sr < scopeRows.length; sr++) captureScopeRef(scopeRows[sr].ref);
            }
            for (var lk = 0; lk < listKeys.length; lk++) {
                var scopeList = authorizationScope[listKeys[lk]] || [];
                for (var sl = 0; sl < scopeList.length; sl++) captureScopeRef(scopeList[sl]);
            }
        }
        var physicalInstanceBinding=input.instanceLimitContract!==undefined||input.instanceLimitOperationId!==undefined ?
            makePhysicalBinding(input,originalIdentity,authorizationScope,declared):null;
        var finalIdentity=literalPlanIdentity();
        if(finalIdentity.projectFile!==originalIdentity.projectFile || finalIdentity.workspaceId!==originalIdentity.workspaceId)
            throw new BridgeError("E_SESSION_MISMATCH","The original project changed during beginPlan; no session was opened.");
        B._session = {
            planId: planId,
            planHash: (input.planHash === undefined) ? null : String(input.planHash),
            declared: declared,
            created: [],
            touched: {},
            journal: [],
            authorizationScope: authorizationScope,
            physicalInstanceBinding: physicalInstanceBinding,
            playlistScalarComposition: input.playlistScalarComposition===true,
            playlistScalarExpected: playlistScalarBaselines,
            playlistScalarAttempts: [],
            pathRuntime: pathRuntime,
            eventReferenceRuntime: eventReferenceRuntime,
            eventReferenceSessionKey: eventReferenceRuntime ? input.eventReferenceSessionKey : null,
            eventReferenceContractSha256: eventReferenceRuntime ? input.eventReferenceContract.contract_sha256 : null,
            scopeIds: scopeIds,
            operationRefs: {},
            executedOperations: {},
            containerExpectations: {},
            projectFile: originalIdentity.projectFile,
            workspaceId: originalIdentity.workspaceId,
            openedAt: Date.now()
        };
        if(physicalInstanceBinding)physicalInstanceBinding.seal();
        if(physicalInstanceBinding)return physicalSessionConfirmation(B._session,true);
        return { planId: planId, declaredTargets: accepted };
    });

    B.endPlan = guarded("endPlan", function (input) {
        var state = requirePlan(input);
        if(state.physicalInstanceBinding){
            var physicalEnd=state.physicalInstanceBinding.controller.verifyEnd();
            if(!physicalEnd.ok)throw new BridgeError("E_AMBIGUOUS",physicalEnd.message,physicalEnd.report);
            requirePlan(input);
            B._session=null;
            return physicalSessionConfirmation(state,false);
        }
        if((state.playlistScalarAttempts || []).some(function(entry){return entry.completed!==true;}))
            throw new BridgeError("E_AMBIGUOUS","Failed scalar composition requires abort, not successful close.");
        state.journal.forEach(function(entry){
            if((entry.kind==="playlist_weights" || entry.kind==="playlist_modes") && entry.completed!==true)
                throw new BridgeError("E_AMBIGUOUS","Failed weight vector requires abort, not successful close.");
        });
        Object.keys(state.playlistEditExpected || {}).forEach(function(eventId){
            if(scalarCanonical(state.playlistEditExpected[eventId])!==scalarCanonical(scalarGraphCore(readEventGraph(eventId,10000),false)))
                throw new BridgeError("E_AMBIGUOUS","Weight Event graph changed before close.");
        });
        modeCopyFence(state.modeCopyExpected || {});
        if(state.playlistScalarComposition)modeCopyFence(state.playlistScalarExpected || {});
        if(state.eventReferenceReceiver && (!state.eventReferenceRuntime || state.eventReferenceTransferFailed))
            throw new BridgeError("E_BAD_ARGS","Incomplete/failed reference transfer cannot end a plan.");
        if(state.playlistModeGraphReceiver || state.playlistModeGraphCommitted || state.playlistModeGraphTransferFailed)
            throw new BridgeError("E_BAD_ARGS","Incomplete/failed mode-graph transfer cannot end a plan.");
        var eventReferenceVerification=state.eventReferenceRuntime?state.eventReferenceRuntime.verifyEnd():null;
        var containerVerification = verifyContainerExpectations(input, state);
        if(state.pathRuntime && !state.pathRuntime.canEnd())
            throw new BridgeError("E_AMBIGUOUS","Failed path step requires abort and full recovery evidence.");
        var touched = [];
        for (var id in state.touched) {
            touched.push(state.touched[id]);
        }
        requirePlan(input);
        B._session = null;
        return {
            planId: state.planId,
            created: state.created,
            touched: touched,
            containerVerification: containerVerification,
            eventReferenceVerification:eventReferenceVerification,
            elapsedMs: (Date.now() - state.openedAt)
        };
    });

    function abortRollbackUnproven(data) {
        return !!(data && (data.createdDeletionUncertain || data.selectorCreationUncertain || data.state_uncertain));
    }

    function finishAbort(input,state,report,mayClose) {
        try {
            requirePlan(input);
            if(mayClose!==false)B._session=null;
            report.sessionClosed=mayClose!==false;
        } catch(identityError) {
            // Retain the full recovery report and original journal. A changed
            // or unreadable identity grants neither close nor further writes.
            report.sessionClosed=false;
            report.rollbackConfirmed=false;
            report.createdDeletionUncertain=true;
            report.state_uncertain=true;
            report.writes_may_have_applied=state.journal.length>0 || state.created.length>0 ||
                !!(state.pathRuntime || state.eventReferenceRuntime);
            report.requiresMetadataAndSessionVerification=true;
            report.phase="abort_final_identity";
            report.identityError={code:identityError.code||"E_STUDIO_ERROR",
                message:identityError.message||String(identityError),detail:identityError.detail||null};
        }
        return report;
    }

    B.abortPlan = guarded("abortPlan", function (input) {
        var state = requirePlan(input);
        var thisPlanFadeJournaledForAbort=false;
        for (var fadeAbortIdx=0; fadeAbortIdx<state.created.length; fadeAbortIdx++) {
            var fadeAbortEntity=state.created[fadeAbortIdx] && state.created[fadeAbortIdx].entity;
            // Regular AutomationCurve.addAutomationPoint also journals
            // AutomationPoint. Only a journaled FadeCurve marks the 149 fade
            // retain path. A bare AutomationPoint is not a fade journal.
            if (fadeAbortEntity==="FadeCurve")
                thisPlanFadeJournaledForAbort=true;
        }
        // Cover every abort recovery branch: once this-plan FadeCurve or
        // AutomationPoint is journaled, do not deleteObject those objects or
        // their Sound/Track/Event, and do not enter path/envelope/Event-cascade
        // or other automatic recovery that could cascade. Live 149 / plan_639
        // crashed after abort deleteObject. Retaining objects is not recovery
        // success and must not be reported as rollbackConfirmed.
        if(thisPlanFadeJournaledForAbort) {
            state.createdDeletionUncertain=true;
            var fadeRetainReport=[];
            for (var fadeRetainI=state.created.length-1; fadeRetainI>=0; fadeRetainI--) {
                var fadeRetainRecord=state.created[fadeRetainI];
                fadeRetainReport.push({id:fadeRetainRecord.id,path:fadeRetainRecord.path,
                    result:"retained-unverified-fade-event-cascade",
                    message:"this-plan FadeCurve/AutomationPoint Event-cascade abort is not a verified safe fallback after live Studio crash 149; created objects are retained"});
            }
            return finishAbort(input,state,{planId:state.planId,restored:[],deleted:fadeRetainReport,
                createdDeletionUncertain:true,rollbackConfirmed:false});
        }
        if(state.physicalInstanceBinding){
            var host=state.physicalInstanceBinding.controller;
            if(host.canCloseRecovery()){
                var closed=host.verifyRecoveryClose();
                if(!closed.ok)throw new BridgeError("E_AMBIGUOUS",closed.message,closed.report);
                return finishAbort(input,state,{planId:state.planId,created:[],deleted:[],restored:[],
                    physicalRecovery:closed.verification,rollbackConfirmed:false,requiresMetadataAndSessionVerification:true});
            }
            var recovery=host.recover();
            return {planId:state.planId,physicalRecovery:recovery,sessionClosed:false,rollbackConfirmed:false,
                requiresMetadataAndSessionVerification:true};
        }
        if(state.playlistModeGraphReceiver || state.playlistModeGraphCommitted || state.playlistModeGraphTransferFailed)
            abortPlaylistModeGraphTransfer(state);
        if(state.eventReferenceReceiver && (!state.eventReferenceRuntime || state.eventReferenceTransferFailed))
            throw new BridgeError("E_BAD_ARGS","Unwritten reference staging requires non-rollback close.");
        if(state.eventReferenceRuntime) {
            var eventReferenceRecovery=state.eventReferenceRuntime.recover();
            return finishAbort(input,state,{planId:state.planId,created:[],deleted:[],restored:[],eventReferenceRecovery:eventReferenceRecovery,
                rollbackConfirmed:false,requiresMetadataAndSessionVerification:true},eventReferenceRecovery.restored===true);
        }
        if(input.preserveCreatedObjects===true)state.selectorCreationUncertain=true;
        var containerConflict=null;
        try { verifyContainerExpectations(input,state); }
        catch(containerError) { containerConflict=containerError.detail || {message:String(containerError)}; }
        var report = [];
        var restored = [];
        if(state.pathRuntime) {
            var paths=state.pathRuntime.recover();
            return finishAbort(input,state,{planId:state.planId,created:[],deleted:[],restored:[],pathRestored:paths,
                rollbackConfirmed:false,requiresMetadataAndSessionVerification:true});
        }
        if(hasRepeatedEnvelopeEvent(state.journal)) {
            var envelopeRecovery=recoverEnvelopePrefixes(input,state,containerConflict);
            return finishAbort(input,state,envelopeRecovery);
        }
        for (var ji = state.journal.length - 1; ji >= 0; ji--) {
            var entry = state.journal[ji];
            try {
                requirePlan(input);
                var target = studio.project.lookup(entry.id);
                if (!target || !isLive(target)) { restored.push({id:entry.id,property:entry.property,result:"missing"}); continue; }
                if(entry.kind==="created_route") {restored.push(entry.restoreRoute(input));continue;}
                if(entry.kind==="playlist_weights") {restored.push(restorePlaylistWeights(entry));continue;}
                if(entry.kind==="playlist_modes") {restored.push(restorePlaylistModes(entry));continue;}
                if(entry.kind==="bank_addition") {
                    var now=bankIds(target);
                    requirePlan(input);
                    if(JSON.stringify(now)===JSON.stringify(entry.beforeIds)) {
                        restored.push({id:entry.id,property:"banks",result:"restored",before:entry.beforeIds,after:now}); continue;
                    }
                    if(JSON.stringify(now)!==JSON.stringify(entry.afterIds)) {
                        restored.push({id:entry.id,property:"banks",result:"conflict",before:entry.beforeIds,after:now,
                            message:"Bank set changed concurrently; refusing to alter it"}); continue;
                    }
                    var addedBank=resolveLive(entry.bankId,"journal bank");
                    requirePlan(input);
                    target.relationships.banks.remove(addedBank);
                    requirePlan(input);
                    var restoredIds=bankIds(target);
                    requirePlan(input);
                    restored.push({id:entry.id,property:"banks",before:entry.beforeIds,after:restoredIds,
                        result:JSON.stringify(restoredIds)===JSON.stringify(entry.beforeIds)?"restored":"mismatch"});
                    continue;
                }
                if (entry.kind==="reference") {
                    verifyReferenceJournalOwner(entry);
                    requirePlan(input);
                    var current=target[entry.property], old=studio.project.lookup(entry.beforeId);
                    requirePlan(input);
                    if (!old || !isLive(old)) throw new BridgeError("E_NOT_FOUND", "Original reference target disappeared during rollback");
                    verifyReferenceJournalOwner(entry);
                    current=target[entry.property];
                    verifyReferenceJournalIdentities(entry);
                    // Endpoint path readers may have changed the reference
                    // after the prior read. CAS must use the actual last value.
                    current=target[entry.property];
                    requirePlan(input);
                    if (!referenceValueMatches(current,entry.writtenIdentity) && !referenceValueMatches(current,entry.beforeIdentity)) {
                        restored.push({id:entry.id,property:entry.property,result:"conflict",message:"Reference changed outside this operation; refusing to overwrite it"});
                        continue;
                    }
                    requirePlan(input);
                    if (String(current.id)!==entry.beforeId) target[entry.property]=old;
                    requirePlan(input);
                    verifyReferenceJournalOwner(entry);
                    requirePlan(input);
                    var after=target[entry.property];
                    requirePlan(input);
                    restored.push({id:entry.id,property:entry.property,before:entry.beforeId,after:after?String(after.id):null,
                        result:after&&String(after.id)===entry.beforeId?"restored":"mismatch"});
                    continue;
                }
                if(entry.placement) verifyScalarPlacement(entry,target);
                if(entry.modulation) verifyScalarModulation(entry,target);
                if(entry.multiCutGraph) verifyMultiCutJournal(entry,target);
                var currentScalar = target[entry.property];
                if(entry.envelopeBinding) verifyStandaloneEnvelopeJournal(entry,target);
                if(entry.selectorEnvelopeBinding) verifySelectorEnvelopeJournal(input,entry.selectorEnvelopeBinding,target);
                if (currentScalar !== entry.before && currentScalar !== entry.written) {
                    restored.push({id:entry.id,property:entry.property,result:"conflict",
                        before:entry.before,written:entry.written,after:currentScalar,
                        message:"Scalar changed outside this operation; refusing to overwrite it"});
                    continue;
                }
                requirePlan(input);
                if (currentScalar !== entry.before) target[entry.property] = entry.before;
                requirePlan(input);
                if(entry.placement) verifyScalarPlacement(entry,target);
                if(entry.modulation) verifyScalarModulation(entry,target);
                if(entry.multiCutGraph) verifyMultiCutJournal(entry,target);
                if(entry.envelopeBinding) verifyStandaloneEnvelopeJournal(entry,target);
                if(entry.selectorEnvelopeBinding) verifySelectorEnvelopeJournal(input,entry.selectorEnvelopeBinding,target);
                restored.push({id:entry.id,property:entry.property,before:entry.before,
                    beforeWasUndefined:entry.beforeWasUndefined===true,after:target[entry.property],
                    result:(target[entry.property]===entry.before?"restored":"mismatch")});
            } catch (restoreError) { restored.push({id:entry.id,property:entry.property,result:"error",
                message:restoreError.message||String(restoreError),detail:restoreError.detail||null}); }
        }
        /* A failed journal can leave an existing object referencing a creation.
           Deleting that creation would bypass the conflict refusal above. */
        for(var ri=0;ri<restored.length;ri++) {
            if(restored[ri].result!=="restored")state.createdDeletionUncertain=true;
        }
        /* Reverse creation order; stop destructive cleanup after the first
           unknown child outcome rather than proceeding to its ancestors. */
        var journalUnproven=!!state.createdDeletionUncertain;
        var markerIndependentRefusal=null;
        var deferredOfficialEventCascade=null;
        var deferredOfficialEventIds={};
        function rememberDeferredOfficialEvent(eventId,eventPath,record) {
            if(!eventId)return;
            deferredOfficialEventIds[eventId]={eventId:eventId,eventPath:eventPath||null,record:record||null};
        }
        var thisPlanFadeJournaledForAbort=false;
        for (var fadeAbortIdx=0; fadeAbortIdx<state.created.length; fadeAbortIdx++) {
            var fadeAbortEntity=state.created[fadeAbortIdx] && state.created[fadeAbortIdx].entity;
            if (fadeAbortEntity==="FadeCurve" || fadeAbortEntity==="AutomationPoint")
                thisPlanFadeJournaledForAbort=true;
        }
        // Live 149 / plan_639: after this-plan setFade journaled FadeCurve and
        // AutomationPoint, official independent fade deleteObject was refused
        // (scoped authorize), then abortPlan ran deleteObject over created[]
        // (points/curves then Event). Studio 2.03.14 crashed fatally (crashpad
        // last_crash 2026-11-18T15:38:53.293Z, WinError 10054). Official docs
        // (project.deleteObject; Sound.setFadeInCurve/setFadeOutCurve) do not
        // specify a required deleteObject point/curve order or an unlink step.
        // Event cascade is therefore not a verified safe fallback on this path.
        // Fail closed: retain the journaled fade cluster; do not deleteObject
        // these objects or their this-plan Event. This is not independent fade
        // recovery and must not be reported as rollbackConfirmed.
        for (var i = state.created.length - 1; i >= 0; i--) {
            var record = state.created[i];
            if(state.selectorCreationUncertain) {
                report.push({id:record.id,path:record.path,result:"skipped-uncertain-creation",
                    message:"Creation had an unknown effect; deletion could cascade or alter references to unowned objects"});
                continue;
            }
            if(thisPlanFadeJournaledForAbort) {
                state.createdDeletionUncertain=true;
                report.push({id:record.id,path:record.path,result:"retained-unverified-fade-event-cascade",
                    message:"this-plan FadeCurve/AutomationPoint Event-cascade abort is not a verified safe fallback after live Studio crash 149; created objects are retained"});
                continue;
            }
            if(state.createdDeletionUncertain) {
                report.push({id:record.id,path:record.path,result:"skipped-uncertain-rollback",
                    message:"An earlier journal or deletion was not confirmed; dependent creations are retained"});
                continue;
            }
            /* Official MarkerTrack and marker objects are not independently
               deleteObject'd while their this-plan Event is still live.
               Live 2.03.14 deleteObject(MarkerTrack) returns false, and
               deleting a child can also leave the empty official default
               MarkerTrack already absent. Recover the unique this-plan Event
               (and these objects) only via official Event cascade. */
            // Parent/child identity consults that decide independent delete vs
            // official Event cascade belong to the same unproven-deletion
            // contract as removeOwnedCreation. A throwing lookup must mark
            // createdDeletionUncertain, retain later dependents, and must not
            // escape abortPlan as a report-less E_STUDIO_ERROR or continue
            // parent cleanup. This does not relocate the deleteObject handler.
            try {
            var markerOwnerEventId=eventIdForMarkerRecord(state,record);
            var markerOwnerEvent=markerOwnerEventId?studio.project.lookup(markerOwnerEventId):null;
            var markerOwnerIsThisPlan=false;
            if(markerOwnerEventId) {
                for(var ev=0;ev<state.created.length;ev++)
                    if(state.created[ev].entity==="Event" && state.created[ev].id===markerOwnerEventId)
                        markerOwnerIsThisPlan=true;
            }
            if(isOfficialEventCascadeMarkerEntity(record.entity) && markerOwnerIsThisPlan
                    && markerOwnerEvent && markerOwnerEvent.isValid===true && markerOwnerEvent.entity==="Event") {
                noteOfficialDefaultMarkerTrackIfAbsent(state,markerOwnerEventId);
                deferredOfficialEventCascade={
                    record:record,
                    eventId:markerOwnerEventId,
                    eventPath:null
                };
                if(typeof markerOwnerEvent.getPath==="function") {
                    try { deferredOfficialEventCascade.eventPath=markerOwnerEvent.getPath(); }
                    catch(pathError) { deferredOfficialEventCascade.eventPath=null; }
                }
                rememberDeferredOfficialEvent(markerOwnerEventId,deferredOfficialEventCascade.eventPath,record);
                report.push({id:record.id,path:record.path,result:"deferred-to-official-event-cascade",
                    message:"this-plan marker objects are recovered only by official Event cascade"});
                continue;
            }
            if(record.entity==="Event" && deferredOfficialEventIds[record.id]) {
                report.push({id:record.id,path:record.path,result:"deferred-to-official-event-cascade",
                    message:"this-plan Event is recovered by official Event cascade after marker deferral"});
                continue;
            }
            var factoryEventId=eventIdForCreatedRecord(state,record);
            var factoryReceipt=factoryEventId && state.eventFactorySideEffects
                && state.eventFactorySideEffects[factoryEventId];
            if(record.entity==="MarkerTrack" && factoryReceipt && factoryReceipt.defaultMarkerTrack
                    && String(factoryReceipt.defaultMarkerTrack.id)===String(record.id)) {
                var factoryEvent=studio.project.lookup(factoryEventId);
                if(factoryEvent && factoryEvent.isValid===true) {
                    rememberDeferredOfficialEvent(factoryEventId,typeof factoryEvent.getPath==="function"?factoryEvent.getPath():null,record);
                    report.push({id:record.id,path:record.path,result:"deferred-to-official-event-cascade",
                        message:"Official default MarkerTrack is recovered only by official Event cascade"});
                    continue;
                }
                var leftover=studio.project.lookup(record.id);
                if(!leftover || leftover.isValid!==true) {
                    report.push({id:record.id,path:record.path,result:"already-absent"});
                    if(!state.confirmedCreatedDeletions)state.confirmedCreatedDeletions={};
                    state.confirmedCreatedDeletions[record.id]=true;
                    markConfirmedFactoryDefaultMarkerTrack(state,record);
                    continue;
                }
                state.createdDeletionUncertain=true;
                report.push({id:record.id,path:record.path,result:"error",
                    message:"Official default MarkerTrack remained live after its Event; independent deletion is refused"});
                continue;
            }
            } catch (inspectError) {
                state.createdDeletionUncertain=true;
                report.push({
                    id: record.id, path: record.path,
                    result: "error", message: inspectError.message||String(inspectError),
                    detail:inspectError.detail||null
                });
                continue;
            }
            try {
                report.push(removeOwnedCreation(input,state,record));
            } catch (deleteError) {
                state.createdDeletionUncertain=true;
                report.push({
                    id: record.id, path: record.path,
                    result: "error", message: deleteError.message||String(deleteError),detail:deleteError.detail||null
                });
                if(!journalUnproven && !state.selectorCreationUncertain
                        && isOfficialMarkerTrackIndependentRefusal(record,deleteError)) {
                    markerIndependentRefusal={
                        record:record,
                        eventId:eventIdForCreatedRecord(state,record),
                        eventPath:null
                    };
                    var refusedEvent=null;
                    if(markerIndependentRefusal.eventId)
                        refusedEvent=studio.project.lookup(markerIndependentRefusal.eventId);
                    if(refusedEvent && refusedEvent.isValid===true && typeof refusedEvent.getPath==="function") {
                        try { markerIndependentRefusal.eventPath=refusedEvent.getPath(); }
                        catch(pathError) { markerIndependentRefusal.eventPath=null; }
                    }
                    rememberDeferredOfficialEvent(markerIndependentRefusal.eventId,markerIndependentRefusal.eventPath,record);
                }
            }
        }
        if(thisPlanFadeJournaledForAbort) {
            // Event cascade is not a verified safe fallback after live Studio
            // crash 149; do not recoverThisPlanEventByOfficialCascade.
        } else if(!journalUnproven && !state.selectorCreationUncertain) {
            var deferredEventIds=Object.keys(deferredOfficialEventIds);
            // Recover later this-plan Events first so earlier Events can still
            // be reviewed against a stable consumer census.
            deferredEventIds.sort(function(a,b){
                function createdIndex(id) {
                    for(var ci=0;ci<state.created.length;ci++)if(state.created[ci].id===id)return ci;
                    return -1;
                }
                return createdIndex(b)-createdIndex(a);
            });
            for(var di=0;di<deferredEventIds.length;di++) {
                if(state.createdDeletionUncertain)break;
                var cascadeRequest=deferredOfficialEventIds[deferredEventIds[di]];
                try {
                    recoverThisPlanEventByOfficialCascade(input,state,report,cascadeRequest);
                } catch(cascadeError) {
                    state.createdDeletionUncertain=true;
                    report.push({
                        id: cascadeRequest.eventId || null,
                        path: cascadeRequest.eventPath || null,
                        result: "error",
                        message: cascadeError.message || String(cascadeError),
                        detail: {
                            phase: "official_event_cascade",
                            cause: cascadeError.message || String(cascadeError),
                            cause_code: cascadeError.code || null,
                            cause_detail: cascadeError.detail === undefined ? null : cascadeError.detail
                        }
                    });
                }
            }
        }
        var abortReport={ planId: state.planId, restored: restored, deleted: report,
            containerConflict:containerConflict,
            createdDeletionUncertain:!!(state.createdDeletionUncertain||state.selectorCreationUncertain) };
        if(abortReport.createdDeletionUncertain) {
            abortReport.unverifiedCreations=state.created.filter(function(record){
                return !report.some(function(row){return row.id===record.id &&
                    (row.result==="deleted" || row.result==="already-absent");});
            }).map(function(record){return {id:record.id,entity:record.entity};});
            abortReport.recoveryAdvice="Do not save or retry. Inspect the retained GUIDs and compare the pre-Apply snapshot before recovery.";
        }
        abortReport.rollbackConfirmed=!abortReport.createdDeletionUncertain;
        return finishAbort(input,state,abortReport);
    });

    function describeOfficialDeleteObjectResult(nativeResult, object, lookup) {
        // Official FMOD Studio 2.03.14 scripting API
        // scripting-api-reference-project.html#projectdeleteobject:
        // "Returns true if the operation succeeds, or false otherwise."
        // Do not loosen the explicit-success rule; surface the complete native cause.
        var detail = {
            official_contract: "project.deleteObject returns true if the operation succeeds, or false otherwise",
            official_doc: "scripting-api-reference-project.html#projectdeleteobject",
            native_result_type: typeof nativeResult
        };
        if (nativeResult === null) {
            detail.native_result = null;
            detail.native_result_is_null = true;
        } else if (typeof nativeResult === "undefined") {
            detail.native_result = null;
            detail.native_result_absent = true;
        } else if (typeof nativeResult === "boolean" || typeof nativeResult === "number" || typeof nativeResult === "string") {
            detail.native_result = nativeResult;
        } else {
            detail.native_result = null;
            detail.native_result_unprintable = true;
        }
        if (object && typeof object.isValid === "boolean") detail.target_isValid_after_call = object.isValid;
        if (typeof lookup === "function") {
            try {
                var remaining = lookup();
                detail.target_still_resolves_live = !!(remaining && remaining.isValid === true);
            } catch (lookupError) {
                detail.target_lookup_after_call = "error";
                detail.target_lookup_error = lookupError.message || String(lookupError);
            }
        }
        return detail;
    }
    function markConfirmedFactoryDefaultMarkerTrack(state, record) {
        if (!record || record.entity !== "MarkerTrack" || !state.eventFactorySideEffects) return;
        var eventIds = Object.keys(state.eventFactorySideEffects);
        for (var i = 0; i < eventIds.length; i++) {
            var effect = state.eventFactorySideEffects[eventIds[i]];
            if (effect && effect.defaultMarkerTrack && effect.defaultMarkerTrack.id === record.id) {
                if (!state.confirmedFactoryDeletions) state.confirmedFactoryDeletions = {};
                state.confirmedFactoryDeletions[record.id] = true;
            }
        }
    }

    function removeOwnedCreation(input,state,record,beforeDelete) {
        var phase="before_lookup",writeStarted=false;
        function lookupExact() {
            var object=studio.project.lookup(record.id);
            if(object===null||typeof object==="undefined")return null;
            if(String(object.id)!==record.id||object.entity!==record.entity||typeof object.isValid!=="boolean")
                throw new BridgeError("E_AMBIGUOUS","Owned deletion identity/type/validity is not proven");
            return object.isValid?object:null;
        }
        try {
            requirePlan(input);
            var object=lookupExact();
            requirePlan(input);
            if(!object) {
                // Absence is not an explicit successful own deletion receipt;
                // do not let an externally invalidated child authorize parent
                // cascade cleanup through a stale inverse array.
                return {id:record.id,path:record.path,result:"already-absent"};
            }
            phase="verify_identity";
            var expectedPath=state.createdPathIdentities && state.createdPathIdentities[record.id];
            if(!expectedPath)throw new BridgeError("E_AMBIGUOUS","Owned deletion lacks its original path receipt");
            for(var pathPass=0;pathPass<2;pathPass++) {
                var current=lookupExact();
                requirePlan(input);
                if(!current || scalarCanonical(createdPathIdentity(current))!==scalarCanonical(expectedPath))
                    throw new BridgeError("E_AMBIGUOUS","Owned deletion path/reader changed after creation");
                requirePlan(input);
            }
            if(record.entity==="GroupTrack")verifyOwnedTrackCascade(input,state,object);
            if(record.entity==="ReturnTrack")verifyOwnedReturnTrackCascade(input,state,object);
            if(record.entity==="MarkerTrack") {
                var factoryEventId=eventIdForCreatedRecord(state,record);
                var factoryReceipt=factoryEventId && state.eventFactorySideEffects
                    && state.eventFactorySideEffects[factoryEventId];
                if(factoryReceipt && factoryReceipt.defaultMarkerTrack
                        && String(factoryReceipt.defaultMarkerTrack.id)===String(record.id)) {
                    throw new BridgeError("E_AMBIGUOUS",
                        "Official default MarkerTrack is recovered only by official Event cascade");
                }
                verifyOwnedMarkerTrackCascade(input,state,object);
            }
            if(record.entity==="EventFolder")verifyOwnedFolderCascade(input,state,object);
            if(record.entity==="Event") {
                // Official default MarkerTrack is released only by official
                // Event deleteObject cascade. A prior independent deleteObject
                // is a non-atomic write: foreign visible children can still
                // refuse the Event afterward, leaving the factory track gone.
                refuseOwnedEventForeignOrUnprovedLiveChildren(input,state,object);
            }
            if(state.createdLinkGuards && state.createdLinkGuards[record.id]) {
                for(var linkPass=0;linkPass<2;linkPass++) {
                    if(scalarCanonical(createdLinkIdentity(object,state))!==scalarCanonical(state.createdLinkGuards[record.id]))
                        throw new BridgeError("E_AMBIGUOUS","Owned cleanup original references changed");
                    verifyNoLiveOwnedChildren(input,state,object);
                    requirePlan(input);
                }
            }
            if(beforeDelete)beforeDelete();
            if(record.entity==="ADSRModulator")verifyNoLiveOwnedChildren(input,state,object);
            verifySelectorEnvelopeDeletion(input,state,record);
            verifyStandaloneEnvelopeDeletion(input,state,record);
            if(record.entity==="ADSRModulator")verifyNoLiveOwnedChildren(input,state,object);
            verifyRecoveredEnvelopeCut(input,state,record);
            requirePlan(input);
            if(String(object.id)!==record.id || object.entity!==record.entity || object.isValid!==true)
                throw new BridgeError("E_AMBIGUOUS","Owned deletion cached identity changed during path reads");
            phase="delete";writeStarted=true;
            var nativeResult=studio.project.deleteObject(object);
            if(nativeResult!==true)
                throw new BridgeError("E_STUDIO_ERROR","Owned deletion did not return explicit success",
                    describeOfficialDeleteObjectResult(nativeResult,object,lookupExact));
            phase="readback";
            requirePlan(input);
            var remaining=lookupExact();
            requirePlan(input);
            if(remaining)throw new BridgeError("E_STUDIO_ERROR","Owned deletion target still resolves live");
            if(record.entity==="Event") {
                var evReceipt=state.eventFactorySideEffects && state.eventFactorySideEffects[record.id];
                proveOfficialEventFactorySideEffectsAbsent(state,record);
                proveThisPlanEventEffectObjectsAbsent(evReceipt,state,evReceipt && evReceipt.output);
            }
            if(record.entity==="GroupTrack")verifyOwnedTrackFactoryTombstones(input,state,record);
            if(record.entity==="ReturnTrack")verifyOwnedReturnTrackFactoryTombstones(input,state,record);
            if(!state.confirmedCreatedDeletions)state.confirmedCreatedDeletions={};
            state.confirmedCreatedDeletions[record.id]=true;
            markConfirmedFactoryDefaultMarkerTrack(state,record);
            return {id:record.id,path:record.path,result:"deleted"};
        } catch(error) {
            state.createdDeletionUncertain=true;
            throw new BridgeError("E_STUDIO_ERROR","Owned deletion could not be confirmed",{
                phase:phase,id:record.id,entity:record.entity,writes_may_have_applied:writeStarted,
                state_uncertain:true,cause:error.message||String(error),cause_code:error.code||null,cause_detail:error.detail||null});
        }
    }

    B.deleteCreatedObject = guarded("deleteCreatedObject", function (input) {
        var state = requirePlan(input);
        var id = requireString(input, "id");
        var known = null;
        for (var i = 0; i < state.created.length; i++) {
            if (state.created[i].id === id) {
                known = state.created[i];
                break;
            }
        }
        if (!known) {
            /* Structural, not advisory: this bridge cannot delete anything it did
               not create in the open plan. */
            throw new BridgeError(
                "E_TARGET_NOT_DECLARED",
                "This plan did not create " + id + ", so it may not be deleted."
            );
        }
        if(state.selectorCreationUncertain||state.createdDeletionUncertain)
            throw new BridgeError("E_TARGET_NOT_DECLARED","Uncertain creation/rollback requires retaining all created objects");
        for (var fadeCreatedI=0; fadeCreatedI<state.created.length; fadeCreatedI++) {
            var fadeCreatedEntity=state.created[fadeCreatedI] && state.created[fadeCreatedI].entity;
            if (fadeCreatedEntity==="FadeCurve" || fadeCreatedEntity==="AutomationPoint")
                throw new BridgeError("E_TARGET_NOT_DECLARED",
                    "this-plan official fade delete is closed until a verified safe recovery contract exists; Event cascade is not a verified safe fallback after live Studio crash 149; retaining objects is not recovery success; journaled fade objects and their Sound/Track/Event must be retained");
        }
        return removeOwnedCreation(input,state,known);
    });

    B.deleteThisPlanJournaledFadeObjects = guarded("deleteThisPlanJournaledFadeObjects", function (input) {
        var state = requirePlan(input);
        throw new BridgeError("E_TARGET_NOT_DECLARED",
            "this-plan official fade delete is closed until a verified safe recovery contract exists; Event cascade is not a verified safe fallback after live Studio crash 149; retaining objects is not recovery success");
        if(state.selectorCreationUncertain||state.createdDeletionUncertain)
            throw new BridgeError("E_TARGET_NOT_DECLARED","Uncertain creation/rollback requires retaining all created objects");
        var records = [];
        for (var i = 0; i < state.created.length; i++) {
            var entity = state.created[i].entity;
            if (entity === "AutomationPoint" || entity === "FadeCurve") records.push(state.created[i]);
        }
        if (!records.length)
            throw new BridgeError("E_TARGET_NOT_DECLARED", "This plan did not journal any this-plan FadeCurve or AutomationPoint");
        records.sort(function(a,b){
            var ra = a.entity === "AutomationPoint" ? 0 : 1;
            var rb = b.entity === "AutomationPoint" ? 0 : 1;
            if (ra !== rb) return ra - rb;
            return a.id < b.id ? -1 : a.id > b.id ? 1 : 0;
        });
        function lookupFade(record) {
            var object=studio.project.lookup(record.id);
            if(object===null||typeof object==="undefined")return null;
            if(String(object.id)!==record.id||object.entity!==record.entity||typeof object.isValid!=="boolean")
                throw new BridgeError("E_AMBIGUOUS","This-plan fade deletion identity/type/validity is not proven");
            return object.isValid?object:null;
        }
        var acknowledgements = [];
        var goneAfterTrue = {};
        var attempted = 0;
        var failure = null;
        for (var ri = 0; ri < records.length; ri++) {
            var record = records[ri];
            if (goneAfterTrue[record.id]) {
                acknowledgements.push({id:record.id,entity:record.entity,ack:null,result:"deleted-via-official-object-references"});
                continue;
            }
            var expectedPath=state.createdPathIdentities && state.createdPathIdentities[record.id];
            if(!expectedPath)throw new BridgeError("E_AMBIGUOUS","Owned fade deletion lacks its original path receipt");
            var object=lookupFade(record);
            if(!object) {
                acknowledgements.push({id:record.id,entity:record.entity,ack:false,result:"official-delete-false"});
                failure = "this-plan fade object "+record.id+" was not live for official deleteObject";
                break;
            }
            for(var pathPass=0;pathPass<2;pathPass++) {
                var current=lookupFade(record);
                requirePlan(input);
                if(!current || scalarCanonical(createdPathIdentity(current))!==scalarCanonical(expectedPath))
                    throw new BridgeError("E_AMBIGUOUS","Owned fade deletion path/reader changed after creation");
            }
            requirePlan(input);
            var nativeResult=studio.project.deleteObject(object);
            attempted += 1;
            if (nativeResult === true) {
                requirePlan(input);
                if(lookupFade(record))
                    throw new BridgeError("E_STUDIO_ERROR","Owned fade deletion target still resolves live");
                acknowledgements.push({id:record.id,entity:record.entity,ack:true,result:"deleted"});
                goneAfterTrue[record.id]=true;
                if(!state.confirmedCreatedDeletions)state.confirmedCreatedDeletions={};
                state.confirmedCreatedDeletions[record.id]=true;
                for (var cj = 0; cj < records.length; cj++) {
                    if (goneAfterTrue[records[cj].id]) continue;
                    if (!lookupFade(records[cj])) goneAfterTrue[records[cj].id]=true;
                }
                continue;
            }
            if (record.entity === "AutomationPoint") {
                acknowledgements.push({id:record.id,entity:record.entity,ack:nativeResult,result:"official-delete-false-deferred"});
                continue;
            }
            acknowledgements.push({id:record.id,entity:record.entity,ack:nativeResult,result:"official-delete-false"});
            failure = "official project.deleteObject did not return true for "+record.id;
            break;
        }
        for (var ai = 0; ai < acknowledgements.length; ai++) {
            var row = acknowledgements[ai];
            if (row.result !== "official-delete-false-deferred") continue;
            var rec = null;
            for (var x = 0; x < records.length; x++) if (records[x].id === row.id) rec = records[x];
            if (goneAfterTrue[row.id] || (rec && !lookupFade(rec))) {
                row.result = "deleted-via-official-object-references";
                goneAfterTrue[row.id]=true;
            } else {
                row.result = "official-delete-false";
                failure = failure || ("official project.deleteObject did not prove AutomationPoint "+row.id+" gone by an independent true acknowledgement or a find-proved FadeCurve reference cascade");
            }
        }
        var remainingLive = [];
        for (var zi = 0; zi < records.length; zi++) {
            if (lookupFade(records[zi])) remainingLive.push(records[zi].id);
        }
        var confirmed = !failure && attempted >= 1 && remainingLive.length === 0;
        for (var bi = 0; bi < acknowledgements.length; bi++) {
            if (acknowledgements[bi].result !== "deleted" && acknowledgements[bi].result !== "deleted-via-official-object-references")
                confirmed = false;
        }
        if (!confirmed)
            throw new BridgeError("E_STUDIO_ERROR", failure || "official this-plan fade deleteObject was not completely proved",
                {acknowledgements:acknowledgements, remainingLive:remainingLive,
                 event_cascade_used:false, length_zero_used:false, official_delete_confirmed:false});
        return {
            official_delete_confirmed: true,
            event_cascade_used: false,
            length_zero_used: false,
            independent_fade_recovery_confirmed: true,
            acknowledgements: acknowledgements,
            attempted: attempted
        };
    });

    /* ---------------------------------------------------------------- writes */

    function readImportAudioCensus() {
        var model = studio.project.model && studio.project.model.AudioFile;
        if (!model || typeof model.findInstances !== "function")
            throw new BridgeError("E_STUDIO_ERROR", "AudioFile ownership census is unavailable; import refused.");
        var objects = model.findInstances({includeDerivedTypes:true}), rows=[], seen={}, bytes=0;
        if (!objects || typeof objects.length !== "number" || objects.length < 0 ||
                objects.length > 10000 || Math.floor(objects.length) !== objects.length)
            throw new BridgeError("E_STUDIO_ERROR", "AudioFile ownership census is unreadable or exceeds its limit.");
        for (var i=0; i<objects.length; i++) {
            var object=objects[i];
            // Retain even tombstone identities: resurrection/reuse is not proof
            // that the returned GUID was freshly created by this import.
            if (!object || typeof object.isValid !== "boolean" || !GUID_RE.test(String(object.id)) ||
                    String(object.entity) !== "AudioFile")
                throw new BridgeError("E_STUDIO_ERROR", "AudioFile ownership census contains an invalid identity/type.");
            var id=String(object.id).toLowerCase(), path=null;
            if (seen[id]) throw new BridgeError("E_STUDIO_ERROR", "Duplicate AudioFile ownership census identity.");
            seen[id]=true;
            if (object.isValid) {
                if (typeof object.getAssetPath !== "function")
                    throw new BridgeError("E_STUDIO_ERROR", "AudioFile path getter is unavailable.");
                path=object.getAssetPath();
                if (typeof path !== "string" || !path || path.length > 32768)
                    throw new BridgeError("E_STUDIO_ERROR", "AudioFile ownership census path is unreadable.");
            }
            var row={id:id, isValid:object.isValid, assetPath:path};
            bytes+=JSON.stringify(row).length;
            if (bytes>250000) throw new BridgeError("E_STUDIO_ERROR", "AudioFile ownership census text limit exceeded.");
            rows.push(row);
        }
        rows.sort(function(a,b){return a.id<b.id?-1:1;});
        return rows;
    }

    function soleImportedAudio(before, after, id) {
        var remaining=[], added=[];
        for (var i=0; i<after.length; i++) {
            if (after[i].id===id) added.push(after[i]);
            else remaining.push(after[i]);
        }
        if (added.length!==1 || !added[0].isValid || JSON.stringify(remaining)!==JSON.stringify(before))
            throw new BridgeError("E_STUDIO_ERROR", "The importer result is not the sole new AudioFile, or existing audio paths/identities changed.");
        return added[0];
    }

    B.importAudio = guarded("importAudio", function (input) {
        var importState=requirePlan(input);
        var sourceFile = requireString(input, "sourceFile");
        var assetRelativePath = requireAssetRelativePath(input, "assetRelativePath");
        if (!/^(?:[A-Za-z]:[\\/]|\/).+\.wav$/i.test(sourceFile)) {
            throw new BridgeError(
                "E_BAD_ARGS",
                "sourceFile must be an absolute .wav path."
            );
        }
        var masterAssetFolder = studio.project.workspace.masterAssetFolder;
        if (masterAssetFolder.getAsset(assetRelativePath)) {
            throw new BridgeError(
                "E_AMBIGUOUS",
                "The reviewed Assets destination appeared before import: " + assetRelativePath
            );
        }
        var targetComponents = assetRelativePath.split("/");
        var rootImportPath = targetComponents[targetComponents.length - 1];
        if (targetComponents.length > 1 && masterAssetFolder.getAsset(rootImportPath)) {
            throw new BridgeError(
                "E_AMBIGUOUS",
                "FMOD's transient root import destination appeared before import: " + rootImportPath
            );
        }
        if (targetComponents.length > 1) {
            var subdir = targetComponents.slice(0, -1).join("/");
            var container = masterAssetFolder.getAsset(subdir);
            if (!container || !isLive(container)) {
                throw new BridgeError(
                    "E_STUDIO_ERROR",
                    "The reviewed asset folder is not visible in Studio: " + subdir
                );
            }
        }
        var ownershipBefore=readImportAudioCensus(), ownershipRecheck=readImportAudioCensus();
        if (JSON.stringify(ownershipBefore)!==JSON.stringify(ownershipRecheck))
            throw new BridgeError("E_STUDIO_ERROR", "AudioFile census changed before import; no importer call was made.",
                {phase:"ownership_before", before:ownershipBefore, after:ownershipRecheck, writes_may_have_applied:false});
        requirePlan(input);
        if (masterAssetFolder.getAsset(assetRelativePath) ||
                (targetComponents.length>1 && masterAssetFolder.getAsset(rootImportPath)))
            throw new BridgeError("E_AMBIGUOUS", "An import destination appeared during ownership inspection; importer was not called.");
        if (targetComponents.length>1) {
            var currentContainer=masterAssetFolder.getAsset(subdir);
            if (!currentContainer || !isLive(currentContainer) || String(currentContainer.id)!==String(container.id))
                throw new BridgeError("E_AMBIGUOUS", "The classified AssetFolder changed during ownership inspection; importer was not called.");
        }
        var ownershipAfter=null, ownershipFinal=null, returnedId=null, phase="import_call", ownershipRecorded=false;
        try {
        var audioFile = studio.project.importAudioFile(sourceFile);
        if (!audioFile) {
            throw new BridgeError("E_STUDIO_ERROR", "importAudioFile returned nothing.");
        }
        phase="ownership_after";
        requirePlan(input);
        if (audioFile.isValid !== true || String(audioFile.entity)!=="AudioFile" || !GUID_RE.test(String(audioFile.id)))
            throw new BridgeError("E_INVALID_OBJECT", "The import did not return a live AudioFile with a valid GUID.");
        returnedId=String(audioFile.id).toLowerCase();
        for (var oi=0; oi<ownershipBefore.length; oi++) {
            if (ownershipBefore[oi].id===returnedId)
                throw new BridgeError("E_STUDIO_ERROR", "The importer returned a pre-existing AudioFile; it cannot be moved or owned for rollback.");
        }
        ownershipAfter=readImportAudioCensus();
        var importedRow=soleImportedAudio(ownershipBefore,ownershipAfter,returnedId);
        var importedPath=importedRow.assetPath.replace(/\\/g,"/");
        if (importedPath!==rootImportPath && importedPath!==assetRelativePath)
            throw new BridgeError("E_STUDIO_ERROR", "The importer returned an AudioFile outside the expected transient/final path; ownership is unproven.");
        requirePlan(input);
        // Only after the complete identity delta is proven can classification
        // failure make this GUID eligible for the plan's owned-only rollback.
        var record = recordCreated(audioFile,input);
        ownershipRecorded=true;
        /* setAssetPath expects a complete master-Assets-relative path and owns
           both the model relationship and the disk move. Assigning container
           first makes Studio 2.03 interpret that complete path relative to the
           new container and reject it. The lookup above remains a fail-closed
           proof that the reviewed destination folder already exists. */
        var originalAssetPath = String(audioFile.getAssetPath()).replace(/\\/g, "/");
        var setAssetPathResult = null;
        phase="classification";
        requirePlan(input);
        if (originalAssetPath !== assetRelativePath) {
            /* Studio 2.03.00 has been observed returning undefined even when
               the move completes. Treat the documented boolean as diagnostic
               only and prove success from the resulting path and GUID below. */
            setAssetPathResult = audioFile.setAssetPath(assetRelativePath);
        }
        requirePlan(input);
        var actualAssetPath = String(audioFile.getAssetPath()).replace(/\\/g, "/");
        phase="classification_verify";
        requirePlan(input);
        if (actualAssetPath !== assetRelativePath) {
            throw new BridgeError(
                "E_STUDIO_ERROR",
                "The classified asset path did not take.",
                {
                    wanted: assetRelativePath,
                    got: actualAssetPath,
                    original: originalAssetPath,
                    setAssetPathResult: setAssetPathResult
                }
            );
        }
        var resolvedAsset = masterAssetFolder.getAsset(assetRelativePath);
        if (!resolvedAsset || String(resolvedAsset.id) !== String(audioFile.id)) {
            throw new BridgeError(
                "E_STUDIO_ERROR",
                "The classified asset cannot be resolved at its reviewed path: " + assetRelativePath
            );
        }
        var finalRecord = describe(audioFile);
        record.entity = finalRecord.entity;
        record.name = finalRecord.name;
        record.path = finalRecord.path;
        record.isValid = finalRecord.isValid;
        var absolutePath = null;
        try {
            absolutePath = String(audioFile.getAbsoluteAssetPath());
        } catch (pathError) {
            absolutePath = null;
        }
        phase="ownership_final";
        ownershipFinal=readImportAudioCensus();
        var finalRow=soleImportedAudio(ownershipBefore,ownershipFinal,returnedId);
        if (finalRow.assetPath.replace(/\\/g,"/")!==assetRelativePath)
            throw new BridgeError("E_STUDIO_ERROR", "Final AudioFile census disagrees with the classified path.");
        requirePlan(input);
        // Classification is an explicitly reviewed move of this sole new GUID.
        // Bind its verified final native asset path, not its transient root path
        // or an invented getPath() value (native AudioFile may have no getPath).
        var classifiedIdentity=createdPathIdentity(audioFile);
        requirePlan(input);
        if(classifiedIdentity.path!==record.path ||
                classifiedIdentity.assetPath.replace(/\\/g,"/")!==assetRelativePath ||
                scalarCanonical(createdPathIdentity(audioFile))!==scalarCanonical(classifiedIdentity))
            throw new BridgeError("E_AMBIGUOUS","Classified AudioFile path changed during final ownership capture");
        requirePlan(input);
        if(String(audioFile.id)!==record.id || audioFile.entity!=="AudioFile" || audioFile.isValid!==true)
            throw new BridgeError("E_AMBIGUOUS","Classified AudioFile identity changed during final ownership capture");
        importState.createdPathIdentities[record.id]=classifiedIdentity;
        return {
            id: record.id,
            entity: record.entity,
            name: record.name,
            path: record.path,
            isValid: record.isValid,
            assetRelativePath: actualAssetPath,
            absoluteAssetPath: absolutePath,
            setAssetPathResult: setAssetPathResult,
            ownershipEvidence: {before:ownershipBefore, afterImport:ownershipAfter, afterClassification:ownershipFinal, newAudioFileId:returnedId},
            created: [record]
        };
        } catch (importError) {
            importState.selectorCreationUncertain=true;
            throw new BridgeError("E_STUDIO_ERROR", "Import stopped at " + phase + ": " + String(importError.message || importError),
                {phase:phase, returned_id:returnedId, ownership_recorded:ownershipRecorded,
                    before:ownershipBefore, after:ownershipAfter, afterClassification:ownershipFinal,
                    cause_code:importError.code || null,
                    cause_detail:importError.detail === undefined ? null : importError.detail,
                    writes_may_have_applied:true, state_uncertain:true});
        }
    });

    B.createEventFolder = guarded("createEventFolder", function (input) {
        requirePlan(input);
        var name = requireName(input, "name");
        /* No implicit master-folder default. Falling back to it would let a plan
           create objects under a parent it never declared, which is exactly the
           scope leak the guard exists to prevent. */
        var parent = writeGuard(requireRef(input, "parentFolder"), "parentFolder");
        return createOwnedNamedObject(input,"EventFolder",name,parent,"folder",function(){
            return studio.project.create("EventFolder");
        });
    });

    B.createEvent = guarded("createEvent", function (input) {
        requireExactFields(input, ["name", "parentFolder", "withSpatializer"], "Event creation");
        if (input.withSpatializer !== undefined && typeof input.withSpatializer !== "boolean")
            throw new BridgeError("E_BAD_ARGS", "withSpatializer must be a boolean");
        requirePlan(input);
        var name = requireName(input, "name");
        var parent = writeGuard(requireRef(input, "parentFolder"), "parentFolder");
        var withSpatializer = (input.withSpatializer === true);
        return createOwnedNamedObject(input,"Event",name,parent,"folder",function(){
            return studio.project.workspace.addEvent(name,withSpatializer);
        });
    });

    B.addSingleInstrument = guarded("addSingleInstrument", function (input) {
        var state=null,phase="preflight",modelWriteStarted=false,trackRecord=null,soundRecord=null;
        try {
        state=requirePlan(input);
        var event = writeGuard(requireRef(input, "event"), "event");
        var audioFile = resolveLive(requireRef(input, "audioFile"), "audioFile");
        if (String(event.entity) !== "Event") {
            throw new BridgeError("E_BAD_ARGS", "event must resolve to an Event.");
        }
        if (String(audioFile.entity) !== "AudioFile") {
            throw new BridgeError("E_BAD_ARGS", "audioFile must resolve to an AudioFile.");
        }
        var trackName = requireName(input, "trackName");
        var start = requireFiniteNumber(input, "startSeconds");
        var length = requireFiniteNumber(input, "lengthSeconds");
        if (start < 0 || length <= 0) {
            throw new BridgeError(
                "E_BAD_ARGS",
                "startSeconds must be non-negative and lengthSeconds must be positive."
            );
        }
        var timeline=event.timeline,track=null,sound=null,mixerBefore=null;
        if(!timeline || timeline.entity!=="Timeline" || timeline.isValid!==true || !GUID_RE.test(String(timeline.id)))
            throw new BridgeError("E_STUDIO_ERROR","A live exact Timeline is required");
        sameSelectorObject(timeline.event,event,"timeline.event");
        var soundPreflight=selectorIdentityCensus("SingleSound");
        function verifyTrack(object) {
            sameSelectorObject(object.event,event,"track.event");exactSelectorMember(event,"groupTracks",object);
            verifyCreatedTrackMixer(object,trackName,mixerBefore,input);
            track=object;
        }
        phase="create_track";
        trackRecord=createOwnedSelectorObject(input,"GroupTrack",function(){
            writeGuard(requireRef(input,"event"),"event");sameSelectorObject(event.timeline,timeline,"event.timeline");
            mixerBefore=selectorIdentityCensus("EventMixerGroup");
            requirePlan(input);
            modelWriteStarted=true;return event.addGroupTrack(trackName);
        },verifyTrack);
        if(JSON.stringify(selectorIdentityCensus("SingleSound"))!==JSON.stringify(soundPreflight))
            throw new BridgeError("E_STUDIO_ERROR","Sound identity census changed during track creation");
        phase="create_sound";
        function verifySound(object) {
            sameSelectorObject(object.audioTrack,track,"sound.audioTrack");sameSelectorObject(object.parameter,timeline,"sound.parameter");
            exactSelectorMember(track,"modules",object);exactSelectorMember(timeline,"modules",object);
            if(object.start!==start || object.length!==length)throw new BridgeError("E_STUDIO_ERROR","Timeline position/length did not take");
            sound=object;
        }
        soundRecord=createOwnedSelectorObject(input,"SingleSound",function(){
            assertLive(track,"the timeline track");assertLive(audioFile,"audio file");
            sameSelectorObject(event.timeline,timeline,"event.timeline");sameSelectorObject(timeline.event,event,"timeline.event");
            requirePlan(input);
            modelWriteStarted=true;return track.addSound(timeline,"SingleSound",start,length);
        },verifySound,function(object){
            requirePlan(input);object.audioFile=audioFile;requirePlan(input);
            sameSelectorObject(object.audioFile,audioFile,"sound.audioFile");requirePlan(input);
        });
        phase="verify_complete";requirePlan(input);verifyTrack(track);verifySound(sound);
        sameSelectorObject(event.timeline,timeline,"event.timeline");sameSelectorObject(sound.audioFile,audioFile,"sound.audioFile");
        if(JSON.stringify(selectorIdentityCensus("GroupTrack"))!==JSON.stringify(trackRecord.ownershipEvidence.afterProperties))
            throw new BridgeError("E_STUDIO_ERROR","Track identity census changed during sound creation");
        requirePlan(input);
        return {
            id: soundRecord.id,
            entity: soundRecord.entity,
            name: soundRecord.name,
            path: soundRecord.path,
            isValid: soundRecord.isValid,
            event: pathOf(event),
            audioFile: pathOf(audioFile) || String(audioFile.id),
            track: trackRecord,
            created: [trackRecord, soundRecord]
        };
        } catch(error) {
            var uncertain=modelWriteStarted || !!(error.detail && error.detail.state_uncertain===true);
            if(uncertain && state)state.selectorCreationUncertain=true;
            throw new BridgeError(error.code || "E_STUDIO_ERROR","Timeline creation stopped at "+phase+": "+String(error.message || error),
                {phase:phase,track:trackRecord,sound:soundRecord,cause_code:error.code || null,
                    cause_detail:error.detail===undefined?null:error.detail,
                    writes_may_have_applied:modelWriteStarted,state_uncertain:uncertain});
        }
    });

    /* This census proves only type identity/liveness, not all model effects.
       Parent/page membership is checked separately before claiming ownership. */
    function selectorIdentityCensus(entity) {
        if(["ParameterProxy","GroupTrack","EventMixerGroup","SingleSound","MultiSound","EventSound","ProgrammerSound","PlayPercentage","EventFolder","Event","Bank","MixerGroup","CommandSound","PluginEffect","ThreeEQEffect","ChannelMixEffect","ChorusEffect","CompressorEffect","ConvolutionReverbEffect","DistortionEffect","DelayEffect","FlangerEffect","GainEffect","LimiterEffect","MultibandEqEffect","PitchShifterEffect","SFXReverbEffect","TransceiverEffect","TremoloEffect","HighpassEffect","HighpassSimpleEffect","LowpassEffect","LowpassSimpleEffect","ParamEqEffect","SpatialiserEffect","ObjectSpatialiserEffect","LoudnessMeter","Tag","ReturnTrack","MarkerTrack","NamedMarker","LoopRegion","SustainPoint","TransitionMarker","TransitionRegion"].indexOf(entity)===-1)
            throw new BridgeError("E_BAD_ARGS","Unsupported selector creation census");
        var model=studio.project.model && studio.project.model[entity];
        if(!model || typeof model.findInstances!=="function")
            throw new BridgeError("E_STUDIO_ERROR","Selector identity census unavailable: "+entity);
        // Ownership is proven for this exact concrete entity, including its
        // tombstones. GroupTrack's derived union also contains MasterTrack in
        // Studio; requesting that union contradicts the exact-type check below.
        // Never silently filter unexpected rows from an allegedly exact census.
        var objects=model.findInstances({includeDerivedTypes:false}),rows=[],seen={},bytes=0;
        if(!objects || typeof objects.length!=="number" || objects.length<0 || objects.length>10000 || Math.floor(objects.length)!==objects.length)
            throw new BridgeError("E_STUDIO_ERROR","Selector identity census incomplete or exceeds limit");
        for(var i=0;i<objects.length;i++) {
            var obj=objects[i];
            if(!obj || String(obj.entity)!==entity || typeof obj.isValid!=="boolean" || !GUID_RE.test(String(obj.id)))
                throw new BridgeError("E_STUDIO_ERROR","Invalid selector census identity/type");
            var id=String(obj.id).toLowerCase();
            if(seen[id])throw new BridgeError("E_STUDIO_ERROR","Duplicate selector census identity");
            seen[id]=true;var row={id:id,isValid:obj.isValid};bytes+=JSON.stringify(row).length;
            if(bytes>1024*1024)throw new BridgeError("E_STUDIO_ERROR","Selector census text limit exceeded");
            rows.push(row);
        }
        rows.sort(function(a,b){return a.id<b.id?-1:1;});return rows;
    }

    function exactSelectorMember(parent,field,child) {
        var members=parent[field],count=0,seen={};
        if(!members || typeof members.length!=="number" || members.length<0 || members.length>10000 || Math.floor(members.length)!==members.length)
            throw new BridgeError("E_STUDIO_ERROR","Selector parent membership unreadable: "+field);
        for(var i=0;i<members.length;i++) {
            var member=members[i];
            if(!member || member.isValid!==true || !GUID_RE.test(String(member.id)))
                throw new BridgeError("E_STUDIO_ERROR","Selector parent contains unreadable member: "+field);
            var id=String(member.id).toLowerCase();
            if(seen[id])throw new BridgeError("E_STUDIO_ERROR","Selector parent has duplicate membership: "+field);
            seen[id]=true;if(id===String(child.id).toLowerCase())count++;
        }
        if(count!==1)throw new BridgeError("E_STUDIO_ERROR","Selector child is not uniquely attached: "+field);
    }

    function exactOwnedSelectorMember(parent,field,child,state) {
        // Owned cleanup may still observe tombstoned this-plan siblings in a
        // ToMany array after official deleteObject. Allow only members that
        // have a confirmed this-plan deletion receipt; any other invalid or
        // foreign member stays fail-closed. Live unique attachment of child
        // is still required.
        var members=parent[field],count=0,seen={};
        if(!members || typeof members.length!=="number" || members.length<0 || members.length>10000 || Math.floor(members.length)!==members.length)
            throw new BridgeError("E_STUDIO_ERROR","Selector parent membership unreadable: "+field);
        for(var i=0;i<members.length;i++) {
            var member=members[i];
            if(!member || typeof member.isValid!=="boolean" || !GUID_RE.test(String(member.id)))
                throw new BridgeError("E_STUDIO_ERROR","Selector parent contains unreadable member: "+field);
            var id=String(member.id);
            if(seen[id.toLowerCase()])throw new BridgeError("E_STUDIO_ERROR","Selector parent has duplicate membership: "+field);
            seen[id.toLowerCase()]=true;
            if(member.isValid!==true) {
                var confirmed=(state.confirmedCreatedDeletions && state.confirmedCreatedDeletions[id]===true)
                    || (state.confirmedFactoryDeletions && state.confirmedFactoryDeletions[id]===true);
                var planned=false;
                for(var ri=0;ri<state.created.length;ri++)if(state.created[ri].id===id)planned=true;
                if(!confirmed || !planned)
                    throw new BridgeError("E_STUDIO_ERROR","Selector parent contains unreadable member: "+field);
                continue;
            }
            if(id.toLowerCase()===String(child.id).toLowerCase())count++;
        }
        if(count!==1)throw new BridgeError("E_STUDIO_ERROR","Selector child is not uniquely attached: "+field);
    }

    function sameSelectorObject(actual,expected,field) {
        if(!actual || actual.isValid!==true || String(actual.id).toLowerCase()!==String(expected.id).toLowerCase())
            throw new BridgeError("E_STUDIO_ERROR","Selector relationship differs: "+field);
    }

    // Diagnostic scalars only: never serialize a native object, invoke toJSON,
    // or treat an unreadable/invalid return as an owned creation.
    function selectorCreationReturn(obj) {
        var result={kind:obj===null?"null":typeof obj,fields:{}};
        if(obj===null || (typeof obj!=="object" && typeof obj!=="function"))return result;
        var names=["entity","isValid","id"];
        for(var i=0;i<names.length;i++) {
            var name=names[i];
            try {
                var value=obj[name],type=value===null?"null":typeof value;
                var row={type:type,readable:true};
                if(type==="string" && value.length>1024) {row.truncated=true;row.length=value.length;}
                else if(type==="string" || type==="boolean" || type==="null")row.value=value;
                result.fields[name]=row;
            } catch(error) {
                result.fields[name]={readable:false};
            }
        }
        return result;
    }

    function createOwnedSelectorObject(input,entity,create,verify,finish,initializeRequired,verifyAllocated,eventCensusBefore) {
        var phase="before_census",started=false,recorded=false,before=null,after=null,finalCensus=null,id=null,state=null;
        var returnedIdentity=null,failureCensus=null,failureCensusProblem=null,birthCensus=null;
        try {
            state=requirePlan(input);
            before=selectorIdentityCensus(entity);
            if(JSON.stringify(before)!==JSON.stringify(selectorIdentityCensus(entity)))
                throw new BridgeError("E_AMBIGUOUS","Selector identities changed before creation");
            requirePlan(input);phase="create";started=true;
            var attachmentEvent=resolveThisPlanEventForAttachmentCensus(input,state,null);
            var attachmentReceipt=attachmentEvent?state.eventFactorySideEffects[String(attachmentEvent.id)]:null;
            if(attachmentEvent)requireThisPlanEventOwnedPlanCensus(attachmentEvent,attachmentReceipt,"pre-create");
            var obj=create();requirePlan(input);phase="prove_ownership";
            returnedIdentity=selectorCreationReturn(obj);
            var identity=returnedIdentity.fields;
            if(!identity.entity || identity.entity.value!==entity || !identity.isValid || identity.isValid.type!=="boolean"
                    || !identity.id || identity.id.type!=="string" || !GUID_RE.test(identity.id.value || ""))
                throw new BridgeError("E_STUDIO_ERROR","Invalid selector creation return identity/type");
            if(!initializeRequired && identity.isValid.value!==true)
                throw new BridgeError("E_STUDIO_ERROR","Invalid selector creation return identity/type");
            id=identity.id.value.toLowerCase();
            if(initializeRequired) {
                // Only fixed independent constructors below use this path.
                // EventSound must not use addSound: that convenience factory
                // creates an unrequested nested Event in native Studio.
                // Native create allocates the object; absence from findInstances
                // alone is NOT an allocation proof (orphans may be excluded).
                // Reject a known prior identity before touching any relationship.
                if(entity!=="SingleSound" && entity!=="PlayPercentage" && entity!=="EventSound" && entity!=="CommandSound")
                    throw new BridgeError("E_BAD_ARGS","Unsupported required-relationship initializer");
                for(var bi=0;bi<before.length;bi++) if(before[bi].id===id)
                    throw new BridgeError("E_STUDIO_ERROR","Detached factory returned a pre-existing identity");
                var emptyFields=entity==="SingleSound"?["owner","audioTrack","parameter","audioFile","playPercentage"]:
                    entity==="EventSound"?["owner","event","audioTrack","parameter","playPercentage"]:
                    entity==="CommandSound"?["owner","audioTrack","parameter","commandTarget","playPercentage"]:["owner","sound"];
                for(var fi=0;fi<emptyFields.length;fi++) if(obj[emptyFields[fi]]!==null)
                    throw new BridgeError("E_STUDIO_ERROR","Detached factory returned nonempty or unknown relationship: "+emptyFields[fi]);
                birthCensus=selectorIdentityCensus(entity);
                var priorBirth=[];
                for(var ci=0;ci<birthCensus.length;ci++) if(birthCensus[ci].id!==id)priorBirth.push(birthCensus[ci]);
                if(JSON.stringify(priorBirth)!==JSON.stringify(before))
                    throw new BridgeError("E_STUDIO_ERROR","Other identities changed during detached allocation");
                requirePlan(input);
                if(obj.entity!==entity || obj.id!==identity.id.value || typeof obj.isValid!=="boolean")
                    throw new BridgeError("E_STUDIO_ERROR","Detached identity changed before initialization");
                if(entity==="EventSound") {
                    if(typeof verifyAllocated!=="function")
                        throw new BridgeError("E_BAD_ARGS","EventSound requires a fixed placement verifier");
                    verifyAllocated(obj);requirePlan(input);
                }
                phase="initialize_required_relationships";
                initializeRequired(obj);requirePlan(input);
                // Initialization is not permission to edit or delete invalid
                // objects generally. Do not record rollback ownership until the
                // fixed constructor finishes and the unique valid delta is proved.
                if(obj.entity!==entity || obj.id!==identity.id.value || obj.isValid!==true)
                    throw new BridgeError("E_STUDIO_ERROR","Initialized object identity/validity differs");
                phase="prove_initialized_ownership";
            }
            after=selectorIdentityCensus(entity);
            var remainder=[],added=[];
            for(var i=0;i<after.length;i++){if(after[i].id===id)added.push(after[i]);else remainder.push(after[i]);}
            if(added.length!==1 || !added[0].isValid || JSON.stringify(remainder)!==JSON.stringify(before))
                throw new BridgeError("E_STUDIO_ERROR","Selector return is not the sole new identity with prior liveness unchanged");
            verify(obj);requirePlan(input);
            var record=recordCreated(obj,input);recorded=true;phase="set_properties";
            if(finish)finish(obj);
            phase="verify_membership";verify(obj);requirePlan(input);
            phase="final_census";finalCensus=selectorIdentityCensus(entity);
            if(JSON.stringify(finalCensus)!==JSON.stringify(after))
                throw new BridgeError("E_STUDIO_ERROR","Selector identities changed during property writes");
            requirePlan(input);
            var finalRecord=describe(obj);
            var finalPathIdentity=createdPathIdentity(obj);
            if(finalRecord.path!==finalPathIdentity.path)
                throw new BridgeError("E_AMBIGUOUS","Created object path changed during final capture");
            requirePlan(input);
            if(finalRecord.id!==record.id || finalRecord.entity!==record.entity || finalRecord.isValid!==true ||
                    String(obj.id)!==record.id || obj.entity!==record.entity || obj.isValid!==true)
                throw new BridgeError("E_AMBIGUOUS","Created object identity changed during final capture");
            requirePlan(input);
            state.createdPathIdentities[record.id]=finalPathIdentity;
            if(entity==="EventFolder") {
                // Do not adopt an altered parent observed by final path readers.
                // The named constructor binds its original pre-allocation parent.
                verify(obj);
                if(!state.createdFolderGuards || !state.createdFolderGuards[record.id])
                    throw new BridgeError("E_AMBIGUOUS","EventFolder original parent receipt unavailable");
                requirePlan(input);
            }
            if(["ParameterProxy","SingleSound","MultiSound","EventSound","ProgrammerSound","CommandSound","PlayPercentage","PluginEffect"].indexOf(entity)>=0) {
                if(!state.createdLinkGuards)state.createdLinkGuards={};
                state.createdLinkGuards[record.id]=createdLinkIdentity(obj);
                requirePlan(input);
            }
            record.name=finalRecord.name;record.path=finalRecord.path;record.isValid=finalRecord.isValid;
            record.ownershipEvidence={entity:entity,before:before,afterCreation:after,afterProperties:finalCensus,newObjectId:id};
            if(entity==="Event")attachThisPlanEventCensusBefore(state,record,before);
            if(entity==="Event") {
                var eventReceipt=state.eventFactorySideEffects && state.eventFactorySideEffects[record.id];
                if(!eventReceipt || !eventReceipt.ownedPlanCensus)
                    throw new BridgeError("E_AMBIGUOUS","Created Event lacks its official attachment census after factory capture");
                requireThisPlanEventOwnedPlanCensus(obj,eventReceipt,"post-create");
            } else if(attachmentEvent && attachmentReceipt) {
                captureThisPlanEventOwnedPlanDelta(input,attachmentEvent,attachmentReceipt,record);
            }
            if(initializeRequired)record.initializationEvidence={returnedIdentity:returnedIdentity,birthCensus:birthCensus,requiredRelationshipsInitialized:true};
            return record;
        } catch(error) {
            var uncertain=started || (phase==="before_census" && error.code==="E_AMBIGUOUS");
            var relatedEventCensus=null;
            if(uncertain && state)state.selectorCreationUncertain=true;
            // A failed return previously lost both its raw identity and the
            // post-call census. Capture evidence without replaying the create,
            // touching properties, or using an unchanged census to grant rollback.
            if(started) {
                try {
                    requirePlan(input);
                    failureCensus=selectorIdentityCensus(entity);
                    requirePlan(input);
                } catch(observationError) {
                    failureCensus=null;
                    failureCensusProblem="Post-failure identity census unavailable or project/session changed";
                }
            }
            // A factory/setter can create another entity and then throw before
            // parent verification. Observe only: never grant ownership or hide
            // the original failure, including when this observation also fails.
            if(started && entity==="EventSound" && eventCensusBefore) {
                relatedEventCensus={before:eventCensusBefore,after:null,problem:null};
                try {
                    requirePlan(input);
                    var relatedAfter=selectorIdentityCensus("Event");
                    requirePlan(input);
                    if(JSON.stringify(relatedAfter)!==JSON.stringify(selectorIdentityCensus("Event")))
                        throw new BridgeError("E_AMBIGUOUS","Related Event census changed during observation");
                    requirePlan(input);
                    relatedEventCensus.after=relatedAfter;
                } catch(relatedError) {
                    relatedEventCensus.problem="Post-failure Event census unavailable, unstable or project/session changed";
                }
            }
            throw new BridgeError(error.code || "E_STUDIO_ERROR","Selector creation stopped at "+phase+": "+String(error.message || error),
                {phase:phase,entity:entity,returned_id:id,ownership_recorded:recorded,before:before,after:after,afterProperties:finalCensus,
                    returned_identity:returnedIdentity,birthCensus:birthCensus,afterFailure:failureCensus,afterFailureProblem:failureCensusProblem,
                    relatedEventCensus:relatedEventCensus,
                    cause_code:error.code || null,cause_detail:error.detail===undefined?null:error.detail,
                    writes_may_have_applied:started,state_uncertain:uncertain});
        }
    }

    B.attachParameterPreset = guarded("attachParameterPreset", function (input) {
        requirePlan(input);
        var event = writeGuard(requireRef(input, "event"), "event");
        var preset = resolveLive(requireRef(input, "parameter"), "parameter");
        if (String(event.entity) !== "Event" || String(preset.entity) !== "ParameterPreset")
            throw new BridgeError("E_BAD_ARGS", "event/parameter entities are not Event/ParameterPreset");
        var definition=preset.parameter;
        if (!definition || [1,2,"UserDiscrete","UserEnumeration"].indexOf(definition.parameterType)===-1)
            throw new BridgeError("E_BAD_ARGS", "only existing discrete/enumeration parameters can be attached");
        var existing = event.parameters;
        if(!existing || typeof existing.length!=="number" || existing.length>10000 || existing.length<0 || Math.floor(existing.length)!==existing.length)
            throw new BridgeError("E_STUDIO_ERROR","Event parameter membership unreadable");
        var matches=[];
        for (var i = 0; i < existing.length; i++) {
            if (existing[i].preset && preset.parameter && String(existing[i].preset.id) === String(preset.parameter.id)) {
                matches.push(existing[i]);
            }
        }
        if(matches.length>1)throw new BridgeError("E_AMBIGUOUS","Multiple proxies use this parameter");
        function verifyProxy(proxy) {
            assertLive(proxy,"the parameter proxy");
            if(String(proxy.entity)!=="ParameterProxy")throw new BridgeError("E_STUDIO_ERROR","Expected a ParameterProxy");
            sameSelectorObject(proxy.event,event,"proxy.event");sameSelectorObject(proxy.preset,definition,"proxy.preset");
            exactSelectorMember(event,"parameters",proxy);
        }
        if(matches.length) {
            verifyProxy(matches[0]);requirePlan(input);
            var reused=describe(matches[0]);reused.created=[];return reused;
        }
        return createOwnedSelectorObject(input,"ParameterProxy",function(){
            writeGuard(requireRef(input,"event"),"event");assertLive(preset,"parameter preset");
            sameSelectorObject(preset.parameter,definition,"preset.parameter");requirePlan(input);
            return event.addGameParameter(preset);
        },verifyProxy);
    });

    B.createGroupTrack = guarded("createGroupTrack", function (input) {
        return createGroupTrackObject(input);
    });


    function trackReturnMixer(track) {
        var mixer=track.mixerReturn;
        if(!mixer || String(mixer.entity)!=="EventMixerReturn" || mixer.isValid!==true || !GUID_RE.test(String(mixer.id)))
            throw new BridgeError("E_STUDIO_ERROR","ReturnTrack needs an exact live EventMixerReturn via mixerReturn");
        function reciprocal(owner,field,target) {
            sameSelectorObject(owner[field],target,field);
            var relation=owner.relationships && owner.relationships[field],rows=relation && relation.destinations;
            if(!relation || relation.cardinality!=="ToOne" || !rows || rows.length!==1)
                throw new BridgeError("E_STUDIO_ERROR","Return track mixer relationship is not uniquely readable: "+field);
            sameSelectorObject(rows[0],target,field+".destinations");
        }
        reciprocal(track,"mixerReturn",mixer);
        var resolved=studio.project.lookup(String(mixer.id));
        if(!resolved || String(resolved.entity)!=="EventMixerReturn")
            throw new BridgeError("E_STUDIO_ERROR","Return track mixer GUID lookup type differs");
        sameSelectorObject(resolved,mixer,"return track mixer GUID lookup");
        if(typeof mixer.name!=="string")throw new BridgeError("E_STUDIO_ERROR","EventMixerReturn name is unreadable");
        if(!mixer.properties || !("name" in mixer.properties))
            throw new BridgeError("E_STUDIO_ERROR","EventMixerReturn name property evidence is unavailable");
        return mixer;
    }
    function rememberReturnTrackGuard(input,track,event,name) {
        var mixer=trackReturnMixer(track),state=requirePlan(input);
        assertLive(event,"new ReturnTrack owner Event");
        var receipt={event:{id:String(event.id),entity:event.entity,path:createdPathIdentity(event)},
            mixer:{id:String(mixer.id),entity:mixer.entity,name:name,path:createdPathIdentity(mixer)},
            factory:captureOwnedTrackFactoryGraph(track,mixer,event)};
        requirePlan(input);
        if(!state.createdReturnTrackGuards)state.createdReturnTrackGuards={};
        var previous=state.createdReturnTrackGuards[String(track.id)];
        if(previous && scalarCanonical(previous)!==scalarCanonical(receipt))
            throw new BridgeError("E_AMBIGUOUS","Created ReturnTrack original parent/mixer receipt changed");
        state.createdReturnTrackGuards[String(track.id)]=receipt;
        return mixer;
    }
    function verifyOwnedReturnTrackCascade(input,state,track) {
        var receipt=state.createdReturnTrackGuards && state.createdReturnTrackGuards[String(track.id)];
        if(!receipt)throw new BridgeError("E_AMBIGUOUS","Owned ReturnTrack deletion lacks original parent/mixer proof");
        function identity(object,expected) {
            if(!object || object.id!==expected.id || object.entity!==expected.entity || object.isValid!==true
                    || scalarCanonical(createdPathIdentity(object))!==scalarCanonical(expected.path))
                throw new BridgeError("E_AMBIGUOUS","Owned ReturnTrack parent/mixer identity changed");
            requirePlan(input);
        }
        var prior=null;
        for(var pass=0;pass<2;pass++) {
            requirePlan(input);
            var event=studio.project.lookup(receipt.event.id),mixer=trackReturnMixer(track);
            identity(event,receipt.event);identity(mixer,receipt.mixer);
            if(track.event!==undefined && track.event!==null)
                sameSelectorObject(track.event,event,"owned ReturnTrack event");
            var members=event.returnTracks,matches=0;
            if(!members || typeof members.length!=="number" || members.length<0 || members.length>10000
                    || Math.floor(members.length)!==members.length)
                throw new BridgeError("E_AMBIGUOUS","Owned ReturnTrack parent membership is unreadable");
            for(var i=0;i<members.length;i++) {
                var sibling=members[i];
                if(!sibling || sibling.entity!=="ReturnTrack" || typeof sibling.isValid!=="boolean" ||
                        (sibling.isValid!==true && (!state.confirmedCreatedDeletions || state.confirmedCreatedDeletions[sibling.id]!==true)))
                    throw new BridgeError("E_AMBIGUOUS","Owned ReturnTrack parent membership has an unproved identity/tombstone");
                if(sibling.id===String(track.id))matches++;
            }
            if(matches!==1)throw new BridgeError("E_AMBIGUOUS","Owned ReturnTrack parent membership is not uniquely reciprocal");
            if(mixer.name!==receipt.mixer.name)
                throw new BridgeError("E_AMBIGUOUS","Owned ReturnTrack EventMixerReturn name changed");
            var current=String(event.id)+"|"+String(mixer.id)+"|"+mixer.name;
            if(prior!==null && current!==prior)
                throw new BridgeError("E_AMBIGUOUS","Owned ReturnTrack parent/mixer changed between deletion fences");
            prior=current;requirePlan(input);
        }
    }
    function verifyOwnedReturnTrackFactoryTombstones(input,state,record) {
        var receipt=state.createdReturnTrackGuards && state.createdReturnTrackGuards[String(record.id)];
        if(!receipt || !receipt.mixer || !receipt.factory)
            throw new BridgeError("E_AMBIGUOUS","Owned ReturnTrack deletion lacks official mixerReturn proof");
        function lookup(id) {
            var object=studio.project.lookup(id);
            if(object===null||typeof object==="undefined")return null;
            return object;
        }
        requirePlan(input);
        var mixer=lookup(receipt.mixer.id);
        if(mixer && (String(mixer.id)!==receipt.mixer.id || String(mixer.entity)!==receipt.mixer.entity || mixer.isValid===true))
            throw new BridgeError("E_AMBIGUOUS","EventMixerReturn survived official ReturnTrack deletion");
        function tombstone(expected,label) {
            var object=lookup(expected.id);
            if(!object)return;
            if(String(object.id)!==expected.id || String(object.entity)!==expected.entity || object.isValid===true)
                throw new BridgeError("E_AMBIGUOUS",label+" survived official ReturnTrack deletion");
        }
        tombstone(receipt.factory.chain,"Owned ReturnTrack effect chain");
        tombstone(receipt.factory.panner,"Owned ReturnTrack panner");
        tombstone(receipt.factory.fader,"Owned ReturnTrack fader");
        var event=lookup(receipt.event.id);
        if(!event || String(event.id)!==receipt.event.id || String(event.entity)!==receipt.event.entity || event.isValid!==true)
            throw new BridgeError("E_AMBIGUOUS","ReturnTrack parent Event was lost during official deletion");
        var master=lookup(receipt.factory.output.id);
        if(!master || String(master.id)!==receipt.factory.output.id || String(master.entity)!=="EventMixerMaster" || master.isValid!==true)
            throw new BridgeError("E_AMBIGUOUS","Event EventMixerMaster was lost during official ReturnTrack deletion");
        requirePlan(input);
    }
    function trackMixerGroup(track) {
        var mixer=track.mixerGroup;
        if(!mixer || String(mixer.entity)!=="EventMixerGroup" || mixer.isValid!==true || !GUID_RE.test(String(mixer.id)))
            throw new BridgeError("E_STUDIO_ERROR","Track needs an exact live EventMixerGroup");
        function reciprocal(owner,field,target) {
            sameSelectorObject(owner[field],target,field);
            var relation=owner.relationships && owner.relationships[field],rows=relation && relation.destinations;
            if(!relation || relation.cardinality!=="ToOne" || !rows || rows.length!==1)
                throw new BridgeError("E_STUDIO_ERROR","Track mixer relationship is not uniquely readable: "+field);
            sameSelectorObject(rows[0],target,field+".destinations");
        }
        reciprocal(track,"mixerGroup",mixer);reciprocal(mixer,"groupTrack",track);
        var resolved=studio.project.lookup(String(mixer.id));
        if(!resolved || String(resolved.entity)!=="EventMixerGroup")
            throw new BridgeError("E_STUDIO_ERROR","Track mixer GUID lookup type differs");
        sameSelectorObject(resolved,mixer,"track mixer GUID lookup");
        if(typeof mixer.name!=="string")throw new BridgeError("E_STUDIO_ERROR","Track mixer name is unreadable");
        return mixer;
    }
    function ownedRelationshipKeys(owner) {
        var relationships=owner && owner.relationships;
        if(!relationships || typeof relationships!=="object")
            throw new BridgeError("E_AMBIGUOUS","Owned relationship table is unreadable");
        var keys=[], names=Object.getOwnPropertyNames(relationships);
        for(var i=0;i<names.length;i++) {
            if(typeof relationships[names[i]]==="function")continue;
            keys.push(names[i]);
        }
        return keys;
    }
    function snapshotOwnedRelationshipGraph(owner,label) {
        var relationships=owner && owner.relationships;
        if(!relationships || typeof relationships!=="object")
            throw new BridgeError("E_AMBIGUOUS",label+" relationships are unreadable");
        var keys=ownedRelationshipKeys(owner), graph={};
        if(keys.length>200)throw new BridgeError("E_AMBIGUOUS",label+" relationship budget exceeded");
        for(var i=0;i<keys.length;i++) {
            var key=keys[i], relation=relationships[key], direct=owner[key];
            if(relation===undefined || relation===null) {
                if(direct!==undefined && direct!==null && typeof direct!=="function"
                        && !(typeof direct.length==="number" && direct.length===0))
                    throw new BridgeError("E_AMBIGUOUS",label+" has a direct relation without a relationship record: "+key);
                graph[key]={kind:"absent"};
                continue;
            }
            if(typeof relation==="function")continue;
            var destinations=relation.destinations, cardinality=relation.cardinality;
            var isRecord=(cardinality==="ToOne"||cardinality==="ToMany") && destinations && typeof destinations.length==="number";
            if(!isRecord) {
                if(direct!==undefined && direct!==null && typeof direct!=="function")
                    throw new BridgeError("E_AMBIGUOUS",label+" has an unreadable implicit relationship: "+key);
                graph[key]={kind:"stub"};
                continue;
            }
            if(destinations.length>10000 || destinations.length<0 || Math.floor(destinations.length)!==destinations.length)
                throw new BridgeError("E_AMBIGUOUS",label+" destination list is unreadable: "+key);
            var rows=[], ids={};
            for(var d=0;d<destinations.length;d++) {
                var child=destinations[d];
                if(!child || typeof child.id!=="string" || !GUID_RE.test(child.id) || typeof child.entity!=="string"
                        || typeof child.isValid!=="boolean" || ids[child.id])
                    throw new BridgeError("E_AMBIGUOUS",label+" destination identity is unknown/duplicate: "+key);
                ids[child.id]=true;
                rows.push({id:String(child.id),entity:String(child.entity),isValid:child.isValid===true});
            }
            if(cardinality==="ToOne" && rows.length>1)
                throw new BridgeError("E_AMBIGUOUS",label+" ToOne relationship is not unique: "+key);
            if(direct!==undefined && direct!==null && cardinality==="ToOne") {
                if(rows.length!==1 || String(direct.id)!==rows[0].id || String(direct.entity)!==rows[0].entity)
                    throw new BridgeError("E_AMBIGUOUS",label+" direct ToOne disagrees: "+key);
            }
            if(direct!==undefined && direct!==null && cardinality==="ToMany") {
                if(typeof direct.length!=="number" || direct.length!==rows.length)
                    throw new BridgeError("E_AMBIGUOUS",label+" direct ToMany disagrees: "+key);
            }
            graph[key]={kind:"relation",cardinality:cardinality,destinations:rows};
        }
        return graph;
    }
    function eventMasterMixer(event) {
        var masterTrack=event && event.masterTrack, mixer=masterTrack && masterTrack.mixerGroup;
        if(!masterTrack || String(masterTrack.entity)!=="MasterTrack" || masterTrack.isValid!==true)
            throw new BridgeError("E_STUDIO_ERROR","Event needs an exact live MasterTrack");
        if(!mixer || String(mixer.entity)!=="EventMixerMaster" || mixer.isValid!==true || !GUID_RE.test(String(mixer.id)))
            throw new BridgeError("E_STUDIO_ERROR","Event needs an exact live EventMixerMaster");
        return mixer;
    }
    function requireOnlyAllowedNonempty(graph, allowed, label) {
        var keys=Object.getOwnPropertyNames(graph);
        for(var i=0;i<keys.length;i++) {
            var key=keys[i], row=graph[key];
            if(!row)throw new BridgeError("E_AMBIGUOUS",label+" graph is unreadable");
            if(row.kind==="stub" || row.kind==="absent")continue;
            if(row.kind==="relation" && row.destinations && row.destinations.length===0)continue;
            if(allowed[key])continue;
            throw new BridgeError("E_AMBIGUOUS",label+" has unexpected implicit relationship: "+key);
        }
    }
    function captureOwnedTrackFactoryGraph(track,mixer,event) {
        // Official 2.03.14 new GroupTrack EventMixerGroup and ReturnTrack
        // EventMixerReturn always have a factory MixerBusEffectChain (with one
        // MixerBusFader), MixerBusPanner, and a ToOne output to this Event's
        // EventMixerMaster. Live 2.03.14 Event XML shows the same official trio
        // on EventMixerReturn; those types are not invented. A relationships.parent
        // stub has no cardinality/destinations and no live direct. Inherited
        // toString/dump must not be treated as relationships. deleteObject(track)
        // cascades the factory mixer/chain/fader/panner but leaves Event and
        // EventMixerMaster live; companions are proved at create and re-read as
        // tombstones after deletion rather than required to be empty.
        var mixerEntity=String(mixer.entity);
        if(mixerEntity!=="EventMixerGroup" && mixerEntity!=="EventMixerReturn")
            throw new BridgeError("E_STUDIO_ERROR","Track mixer is not an official EventMixerGroup or EventMixerReturn");
        var master=eventMasterMixer(event);
        var chain=mixer.effectChain, panner=mixer.panner, output=mixer.output;
        if(!chain || String(chain.entity)!=="MixerBusEffectChain" || chain.isValid!==true || !GUID_RE.test(String(chain.id)))
            throw new BridgeError("E_STUDIO_ERROR","New Track mixer needs its official MixerBusEffectChain");
        if(!panner || String(panner.entity)!=="MixerBusPanner" || panner.isValid!==true || !GUID_RE.test(String(panner.id)))
            throw new BridgeError("E_STUDIO_ERROR","New Track mixer needs its official MixerBusPanner");
        if(!output || String(output.entity)!=="EventMixerMaster" || String(output.id)!==String(master.id) || output.isValid!==true)
            throw new BridgeError("E_STUDIO_ERROR","New Track mixer output must be this Event's EventMixerMaster");
        var faders=chain.effects;
        if(!faders || typeof faders.length!=="number" || faders.length!==1 || !faders[0]
                || String(faders[0].entity)!=="MixerBusFader" || faders[0].isValid!==true || !GUID_RE.test(String(faders[0].id)))
            throw new BridgeError("E_STUDIO_ERROR","New Track effect chain needs its official MixerBusFader only");
        var fader=faders[0];
        var mixerGraph=snapshotOwnedRelationshipGraph(mixer,"Owned Track mixer");
        var allowedMixer={effectChain:true,panner:true,output:true};
        if(mixerEntity==="EventMixerGroup")allowedMixer.groupTrack=true;
        else allowedMixer.returnTrack=true;
        requireOnlyAllowedNonempty(mixerGraph,allowedMixer,"Owned Track mixer");
        var chainGraph=snapshotOwnedRelationshipGraph(chain,"Owned Track effect chain");
        requireOnlyAllowedNonempty(chainGraph,{effects:true,bus:true},"Owned Track effect chain");
        var pannerGraph=snapshotOwnedRelationshipGraph(panner,"Owned Track panner");
        requireOnlyAllowedNonempty(pannerGraph,{bus:true},"Owned Track panner");
        var faderGraph=snapshotOwnedRelationshipGraph(fader,"Owned Track fader");
        if(!mixerGraph.effectChain || mixerGraph.effectChain.kind!=="relation" || mixerGraph.effectChain.cardinality!=="ToOne"
                || !mixerGraph.effectChain.destinations || mixerGraph.effectChain.destinations.length!==1
                || mixerGraph.effectChain.destinations[0].id!==String(chain.id)
                || mixerGraph.effectChain.destinations[0].entity!=="MixerBusEffectChain"
                || mixerGraph.effectChain.destinations[0].isValid!==true)
            throw new BridgeError("E_AMBIGUOUS","Owned Track mixer effectChain is not the official factory companion");
        return {
            mixerGraph:mixerGraph, chainGraph:chainGraph, pannerGraph:pannerGraph, faderGraph:faderGraph,
            chain:{id:String(chain.id),entity:"MixerBusEffectChain"},
            panner:{id:String(panner.id),entity:"MixerBusPanner"},
            fader:{id:String(fader.id),entity:"MixerBusFader"},
            output:{id:String(master.id),entity:"EventMixerMaster"}
        };
    }
    function proveOwnedTrackFactoryGraph(track,mixer,event,receipt) {
        var factory=receipt && receipt.factory;
        if(!factory)throw new BridgeError("E_AMBIGUOUS","Owned Track deletion lacks official factory mixer proof");
        var current=captureOwnedTrackFactoryGraph(track,mixer,event);
        if(scalarCanonical({mixerGraph:current.mixerGraph,chainGraph:current.chainGraph,pannerGraph:current.pannerGraph,faderGraph:current.faderGraph,
                chain:current.chain,panner:current.panner,fader:current.fader,output:current.output})
                !==scalarCanonical({mixerGraph:factory.mixerGraph,chainGraph:factory.chainGraph,pannerGraph:factory.pannerGraph,faderGraph:factory.faderGraph,
                chain:factory.chain,panner:factory.panner,fader:factory.fader,output:factory.output}))
            throw new BridgeError("E_AMBIGUOUS","Owned Track official factory relationship graph changed");
    }
    function verifyOwnedTrackFactoryTombstones(input,state,record) {
        var receipt=state.createdTrackGuards && state.createdTrackGuards[String(record.id)];
        var factory=receipt && receipt.factory;
        if(!factory)throw new BridgeError("E_AMBIGUOUS","Owned Track deletion lacks official factory mixer proof");
        function lookup(id) {
            var object=studio.project.lookup(id);
            if(object===null||typeof object==="undefined")return null;
            return object;
        }
        function tombstone(expected,label) {
            var object=lookup(expected.id);
            if(!object)return;
            if(String(object.id)!==expected.id || String(object.entity)!==expected.entity || object.isValid===true)
                throw new BridgeError("E_AMBIGUOUS",label+" survived owned Track deletion");
        }
        function live(expected,label) {
            var object=lookup(expected.id);
            if(!object || String(object.id)!==expected.id || String(object.entity)!==expected.entity || object.isValid!==true)
                throw new BridgeError("E_AMBIGUOUS",label+" was lost during owned Track deletion");
        }
        requirePlan(input);
        tombstone({id:receipt.mixer.id,entity:receipt.mixer.entity},"Owned Track mixer");
        tombstone(factory.chain,"Owned Track effect chain");
        tombstone(factory.panner,"Owned Track panner");
        tombstone(factory.fader,"Owned Track fader");
        live({id:receipt.event.id,entity:receipt.event.entity},"Owned Track parent Event");
        live(factory.output,"Event EventMixerMaster");
        var master=lookup(factory.output.id);
        var inputs=master && master.input;
        if(!inputs || typeof inputs.length!=="number")
            throw new BridgeError("E_AMBIGUOUS","Event EventMixerMaster inputs are unreadable after Track deletion");
        for(var i=0;i<inputs.length;i++) {
            if(inputs[i] && String(inputs[i].id)===String(receipt.mixer.id))
                throw new BridgeError("E_AMBIGUOUS","Deleted Track mixer is still an EventMixerMaster input");
        }
        requirePlan(input);
    }
    function verifyCreatedTrackMixer(track,name,before,input) {
        var mixer=trackMixerGroup(track),after=selectorIdentityCensus("EventMixerGroup"),remainder=[],added=[];
        var id=String(mixer.id).toLowerCase();
        for(var i=0;i<after.length;i++) {if(after[i].id===id)added.push(after[i]);else remainder.push(after[i]);}
        if(mixer.name!==name || added.length!==1 || !added[0].isValid || JSON.stringify(remainder)!==JSON.stringify(before))
            throw new BridgeError("E_STUDIO_ERROR","Track name or sole new mixer identity differs from reviewed creation");
        var state=requirePlan(input),event=track.event;
        assertLive(event,"new Track owner Event");
        var receipt={event:{id:String(event.id),entity:event.entity,path:createdPathIdentity(event)},
            mixer:{id:String(mixer.id),entity:mixer.entity,name:name,path:createdPathIdentity(mixer)},
            factory:captureOwnedTrackFactoryGraph(track,mixer,event)};
        requirePlan(input);
        if(!state.createdTrackGuards)state.createdTrackGuards={};
        var previous=state.createdTrackGuards[String(track.id)];
        if(previous && scalarCanonical(previous)!==scalarCanonical(receipt))
            throw new BridgeError("E_AMBIGUOUS","Created Track original parent/mixer receipt changed");
        state.createdTrackGuards[String(track.id)]=receipt;
        return mixer;
    }
    function verifyOwnedTrackCascade(input,state,track) {
        var receipt=state.createdTrackGuards && state.createdTrackGuards[String(track.id)];
        if(!receipt)throw new BridgeError("E_AMBIGUOUS","Owned Track deletion lacks original parent/mixer proof");
        function identity(object,expected) {
            if(!object || object.id!==expected.id || object.entity!==expected.entity || object.isValid!==true
                    || scalarCanonical(createdPathIdentity(object))!==scalarCanonical(expected.path))
                throw new BridgeError("E_AMBIGUOUS","Owned Track parent/mixer identity changed");
            requirePlan(input);
        }
        function members(object,field,required) {
            var direct=object[field],relation=object.relationships && object.relationships[field],metadata=relation && relation.destinations;
            if(direct===undefined || direct===null) {
                if(metadata!==undefined && metadata!==null)direct=metadata;
                else if(!required)return [];
            }
            if(!direct || typeof direct.length!=="number" || !isFinite(direct.length) || direct.length<0
                    || direct.length>10000 || Math.floor(direct.length)!==direct.length)
                throw new BridgeError("E_AMBIGUOUS","Owned Track descendant list is unreadable: "+field);
            var values=[],ids={};
            for(var i=0;i<direct.length;i++) {
                var child=direct[i];
                if(!child || typeof child.id!=="string" || !GUID_RE.test(child.id) || ids[child.id])
                    throw new BridgeError("E_AMBIGUOUS","Owned Track descendant identity is unknown/duplicate: "+field);
                ids[child.id]=true;values.push(child);
            }
            if(metadata!==undefined && metadata!==null) {
                if(typeof metadata.length!=="number" || metadata.length!==values.length)
                    throw new BridgeError("E_AMBIGUOUS","Owned Track descendant metadata disagrees: "+field);
                for(var mi=0;mi<values.length;mi++)if(!metadata[mi] || metadata[mi].id!==values[mi].id)
                    throw new BridgeError("E_AMBIGUOUS","Owned Track descendant order/metadata disagrees: "+field);
            }
            requirePlan(input);return values;
        }
        var prior=null;
        for(var pass=0;pass<2;pass++) {
            requirePlan(input);var event=studio.project.lookup(receipt.event.id),mixer=trackMixerGroup(track);
            identity(event,receipt.event);identity(mixer,receipt.mixer);
            sameSelectorObject(track.event,event,"owned Track event");
            var parentTracks=members(event,"groupTracks",true),matches=0;
            for(var pti=0;pti<parentTracks.length;pti++) {
                var sibling=parentTracks[pti];
                if(sibling.entity!=="GroupTrack" || typeof sibling.isValid!=="boolean" ||
                        (sibling.isValid!==true && (!state.confirmedCreatedDeletions || state.confirmedCreatedDeletions[sibling.id]!==true)))
                    throw new BridgeError("E_AMBIGUOUS","Owned Track parent membership has an unproved identity/tombstone");
                if(sibling.id===String(track.id))matches++;
            }
            if(matches!==1)throw new BridgeError("E_AMBIGUOUS","Owned Track parent membership is not uniquely reciprocal");
            if(mixer.name!==receipt.mixer.name)throw new BridgeError("E_AMBIGUOUS","Owned Track mixer name changed");
            // Official factory mixer companions are proved by the create-time
            // receipt, not by pretending the factory graph is empty. Unexpected
            // later implicit children still fail closed.
            proveOwnedTrackFactoryGraph(track,mixer,event,receipt);
            requirePlan(input);
            var records={};for(var ri=0;ri<state.created.length;ri++)records[state.created[ri].id]=state.created[ri];
            var queue=members(track,"modules",true),observed=[];
            for(var qi=0;qi<queue.length;qi++) {
                if(qi>=10000)throw new BridgeError("E_AMBIGUOUS","Owned Track descendant budget exceeded");
                var child=queue[qi],record=records[child.id];
                if(!record || child.entity!==record.entity || typeof child.isValid!=="boolean")
                    throw new BridgeError("E_AMBIGUOUS","Owned Track contains foreign/unproved descendant: "+child.id);
                if(child.isValid===false) {
                    if(!state.confirmedCreatedDeletions || state.confirmedCreatedDeletions[child.id]!==true)
                        throw new BridgeError("E_AMBIGUOUS","Owned Track descendant became invalid without confirmed cleanup");
                    observed.push({id:child.id,entity:child.entity,deleted:true});continue;
                }
                // Even proved own live children are cleaned explicitly first.
                // Never rely on implicit SDK cascade to stand in for per-GUID
                // deletion/identity/readback evidence.
                throw new BridgeError("E_AMBIGUOUS","Owned Track still has live descendants; clean children explicitly first");
            }
            verifyNoLiveOwnedChildren(input,state,track);
            var current=scalarCanonical(observed);
            if(prior!==null && current!==prior)throw new BridgeError("E_AMBIGUOUS","Owned Track descendants changed between deletion fences");
            prior=current;requirePlan(input);
        }
    }
    function verifyOwnedFolderCascade(input,state,folder) {
        var receipt=state.createdFolderGuards && state.createdFolderGuards[folder.id];
        if(!receipt)throw new BridgeError("E_AMBIGUOUS","Owned folder lacks its original parent/name receipt");
        function members(values) {
            if(Object.prototype.toString.call(values)!=="[object Array]" || values.length>10000)
                throw new BridgeError("E_AMBIGUOUS","Owned folder children are unreadable");
            var ids=[],seen={};
            for(var i=0;i<values.length;i++) {
                var child=values[i];
                if(!child || typeof child.id!=="string" || !GUID_RE.test(child.id) || seen[child.id])
                    throw new BridgeError("E_AMBIGUOUS","Owned folder children have unknown/duplicate identities");
                seen[child.id]=true;ids.push(child.id);
                var record=null;
                for(var ri=0;ri<state.created.length;ri++)if(state.created[ri].id===child.id)record=state.created[ri];
                if(!record || child.entity!==record.entity || child.isValid!==false ||
                        !state.confirmedCreatedDeletions || state.confirmedCreatedDeletions[child.id]!==true)
                    throw new BridgeError("E_AMBIGUOUS","Owned folder has live/foreign/unproved children; explicit child cleanup required");
                var current=studio.project.lookup(child.id);
                requirePlan(input);
                if(current!==null && current!==undefined && (current.id!==child.id || current.entity!==record.entity || current.isValid!==false))
                    throw new BridgeError("E_AMBIGUOUS","Deleted own folder child no longer has confirmed absence");
            }
            return ids;
        }
        var prior=null;
        for(var pass=0;pass<2;pass++) {
            requirePlan(input);
            var parent=folder.folder;
            if(!parent || ["EventFolder","MasterEventFolder"].indexOf(parent.entity)<0 ||
                    scalarCanonical(selectorEnvelopeIdentity(parent))!==scalarCanonical(receipt.parent) ||
                    folder.name!==receipt.name || typeof parent.getItem!=="function")
                throw new BridgeError("E_AMBIGUOUS","Owned folder original parent/name/path changed");
            sameSelectorObject(parent.getItem(receipt.name),folder,"owned folder parent.getItem");
            exactSelectorMember(parent,"items",folder);
            var direct=members(folder.items),relation=folder.relationships && folder.relationships.items;
            if(!relation || relation.cardinality!=="ToMany" || typeof relation.isOrdered!=="boolean")
                throw new BridgeError("E_AMBIGUOUS","Owned folder child relationship contract unavailable");
            var metadata=members(relation.destinations);
            if(scalarCanonical(direct)!==scalarCanonical(metadata) || (prior!==null && scalarCanonical(direct)!==prior))
                throw new BridgeError("E_AMBIGUOUS","Owned folder children changed or direct/metadata disagree");
            prior=scalarCanonical(direct);
            verifyNoLiveOwnedChildren(input,state,folder);requirePlan(input);
            if((folder.folder!==parent && (!folder.folder || folder.folder.id!==parent.id)) ||
                    folder.name!==receipt.name || parent.id!==receipt.parent.id || parent.entity!==receipt.parent.entity || parent.isValid!==true)
                throw new BridgeError("E_AMBIGUOUS","Owned folder identity changed during child reads");
        }
    }
    function verifyNoLiveOwnedChildren(input,state,object) {
        var fields=["sounds","modulators","automators","playPercentages","modules","triggerConditions","conditions",
            "parameterConditions","automationCurves","automationPoints"];
        for(var fi=0;fi<fields.length;fi++) {
            var direct=object[fields[fi]],relation=object.relationships && object.relationships[fields[fi]];
            var metadata=relation && relation.destinations;
            function check(values) {
                if(values===undefined || values===null)return;
                if(typeof values.length!=="number" || !isFinite(values.length) || values.length<0
                        || values.length>10000 || Math.floor(values.length)!==values.length)
                    throw new BridgeError("E_AMBIGUOUS","Owned cleanup descendants are unreadable");
                for(var i=0;i<values.length;i++) {
                    var child=values[i];
                    if(!child || child.isValid!==false || !state.confirmedCreatedDeletions || state.confirmedCreatedDeletions[child.id]!==true)
                        throw new BridgeError("E_AMBIGUOUS","Owned cleanup has live/unproved descendants; explicit child cleanup required");
                }
                requirePlan(input);
            }
            check(direct);check(metadata);requirePlan(input);
        }
    }

    var OFFICIAL_EVENT_CLOSE_GRAPH_CAP=10000;
    var OFFICIAL_EVENT_BOUNDARY_ENTITIES={
        MixerMaster:true,AudioFile:true,Bank:true,EventFolder:true,MasterEventFolder:true,MasterBankFolder:true
    };

    function officialEventCloseGraph(eventId,options) {
        var graph=readEventGraph(String(eventId),OFFICIAL_EVENT_CLOSE_GRAPH_CAP,false,true);
        if(!graph || graph.found!==true || graph.truncated!==false
                || Object.prototype.toString.call(graph.nodes)!=="[object Array]"
                || Object.prototype.toString.call(graph.edges)!=="[object Array]")
            throw new BridgeError("E_AMBIGUOUS","this-plan Event ownership graph is unreadable or incomplete");
        var confirmed=(options && options.confirmedDeletions) || {};
        var problems=graph.problems?graph.problems.slice():[];
        var remaining=[];
        for(var i=0;i<problems.length;i++) {
            var problem=String(problems[i]||"");
            var match=problem.match(/\{[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\}/);
            if(match && confirmed[match[0]]===true)continue;
            remaining.push(problems[i]);
        }
        if(remaining.length)
            throw new BridgeError("E_AMBIGUOUS","this-plan Event ownership graph has unreadable members",
                {problems:remaining.slice(0,32)});
        graph.problems=remaining;
        return graph;
    }

    function classifyOfficialEventCloseGraph(graph,eventId) {
        var thisEvent=null,owned=[],boundaries=[],seen={};
        for(var i=0;i<graph.nodes.length;i++) {
            var node=graph.nodes[i];
            if(!node || typeof node.id!=="string" || !GUID_RE.test(node.id) || typeof node.entity!=="string")
                throw new BridgeError("E_AMBIGUOUS","this-plan Event ownership graph has an unreadable node");
            if(seen[node.id])throw new BridgeError("E_AMBIGUOUS","this-plan Event ownership graph has a duplicate node");
            seen[node.id]=true;
            var row={id:String(node.id),entity:String(node.entity),path:node.path===undefined?null:node.path};
            if(row.id===String(eventId) && row.entity==="Event")thisEvent=row;
            else if(row.entity==="Event" || OFFICIAL_EVENT_BOUNDARY_ENTITIES[row.entity])boundaries.push(row);
            else owned.push(row);
        }
        if(!thisEvent)
            throw new BridgeError("E_AMBIGUOUS","this-plan Event is missing from its ownership graph");
        return {event:thisEvent,owned:owned,boundaries:boundaries};
    }

    function requireMixerMasterBoundary(boundaries,expected) {
        var masters=[];
        for(var i=0;i<boundaries.length;i++)if(boundaries[i].entity==="MixerMaster")masters.push(boundaries[i]);
        if(masters.length!==1 || masters[0].path!=="bus:/")
            throw new BridgeError("E_AMBIGUOUS","Event.output must be the unique project MixerMaster at bus:/");
        if(expected && (masters[0].id!==expected.id || masters[0].entity!==expected.entity || masters[0].path!==expected.path))
            throw new BridgeError("E_AMBIGUOUS","project MixerMaster identity/path drifted");
        return masters[0];
    }

    function walkThisPlanEventAttachments(event,options) {
        // Follow only relationships actually present on the live Event and its
        // attached objects. Do not invent factory types. Stop at official
        // reference-target boundaries and never walk MixerMaster outgoing edges.
        // Confirmed this-plan tombstones may still be referenced by the parent
        // after an earlier official delete; skip them, do not treat parent
        // absence or a stale pointer as cascade success.
        var confirmed=(options && options.confirmedDeletions) || {};
        var owned=[],boundaries=[],seen={};
        var fields=["masterTrack","markerTracks","groupTracks","returnTracks","timeline",
            "mixerInput","automatableProperties","mixer","mixerGroup","mixerReturn",
            "effectChain","effects","panner","markers","modules","sounds","parameters",
            "output","masterBus","triggerConditions"];
        function visit(node,fromEvent) {
            if(!node || typeof node.id!=="string" || !GUID_RE.test(String(node.id)) || typeof node.entity!=="string")
                throw new BridgeError("E_AMBIGUOUS","Event attachment identity is unreadable");
            var id=String(node.id);
            if(seen[id])return;
            if(!fromEvent && id===String(event.id))return;
            if(confirmed[id]===true && node.isValid!==true){seen[id]=true;return;}
            if(!fromEvent && (OFFICIAL_EVENT_BOUNDARY_ENTITIES[node.entity] || node.entity==="Event")) {
                var path=null;
                if(typeof node.getPath==="function") {
                    try { path=node.getPath(); } catch(pathError) { path=null; }
                }
                boundaries.push({id:id,entity:String(node.entity),path:path});
                seen[id]=true;
                return;
            }
            seen[id]=true;
            if(!fromEvent)owned.push({id:id,entity:String(node.entity)});
            if(node.isValid!==true)
                throw new BridgeError("E_AMBIGUOUS","Event attachment is not live: "+id);
            for(var i=0;i<fields.length;i++) {
                var value=node[fields[i]];
                if(value===undefined || value===null)continue;
                if(Object.prototype.toString.call(value)==="[object Array]") {
                    for(var j=0;j<value.length;j++)if(value[j])visit(value[j],false);
                } else if(typeof value==="object" && value.id)visit(value,false);
            }
        }
        visit(event,true);
        var output=event.mixerInput && event.mixerInput.output;
        if(output)visit(output,false);
        if(event.folder)visit(event.folder,false);
        owned.sort(function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;});
        boundaries.sort(function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;});
        return {owned:owned,boundaries:boundaries};
    }

    function captureThisPlanEventFactoryCensus(input,event,receipt) {
        requirePlan(input);
        var attachments=walkThisPlanEventAttachments(event);
        requirePlan(input);
        if(scalarCanonical(walkThisPlanEventAttachments(event))!==scalarCanonical(attachments))
            throw new BridgeError("E_AMBIGUOUS","this-plan Event factory attachments changed during capture");
        requirePlan(input);
        var graph=officialEventCloseGraph(event.id);
        requirePlan(input);
        var classified=classifyOfficialEventCloseGraph(graph,event.id);
        var output=requireMixerMasterBoundary(classified.boundaries,null);
        var walkedMaster=requireMixerMasterBoundary(attachments.boundaries,output);
        if(walkedMaster.id!==output.id)
            throw new BridgeError("E_AMBIGUOUS","Event mixer output and close-graph MixerMaster disagree");
        receipt.masterTrack=event.masterTrack && event.masterTrack.isValid===true && event.masterTrack.entity==="MasterTrack"
            ? {id:String(event.masterTrack.id),entity:"MasterTrack"} : null;
        receipt.timeline=event.timeline && event.timeline.isValid===true && event.timeline.entity==="Timeline"
            ? {id:String(event.timeline.id),entity:"Timeline"} : null;
        receipt.mixerInput=event.mixerInput && event.mixerInput.isValid===true
            ? {id:String(event.mixerInput.id),entity:String(event.mixerInput.entity)} : null;
        receipt.output={id:output.id,entity:output.entity,path:output.path};
        receipt.ownedFactoryCensus=attachments.owned.slice();
        receipt.ownedPlanCensus=attachments.owned.slice();
        receipt.boundaries=attachments.boundaries.slice();
        if(!receipt.masterTrack || !receipt.timeline || !receipt.mixerInput)
            throw new BridgeError("E_AMBIGUOUS","official Event factory MasterTrack/Timeline/MixerInput was not present in the live readback");
        var required={};
        required[receipt.defaultMarkerTrack.id]="MarkerTrack";
        required[receipt.masterTrack.id]="MasterTrack";
        required[receipt.timeline.id]="Timeline";
        required[receipt.mixerInput.id]=receipt.mixerInput.entity;
        for(var i=0;i<attachments.owned.length;i++) {
            if(required[attachments.owned[i].id] && required[attachments.owned[i].id]!==attachments.owned[i].entity)
                throw new BridgeError("E_AMBIGUOUS","official Event factory identity disagrees with the live readback");
            delete required[attachments.owned[i].id];
        }
        var missing=Object.keys(required);
        if(missing.length)
            throw new BridgeError("E_AMBIGUOUS","official Event factory readback is missing a required identity",{missing:missing});
        // Close-graph owned nodes must be a subset of the live attachment census.
        // The graph may omit mixer internals; it must not introduce unknown members.
        var ownedById={};
        for(var oi=0;oi<attachments.owned.length;oi++)ownedById[attachments.owned[oi].id]=attachments.owned[oi];
        for(var ci=0;ci<classified.owned.length;ci++) {
            var node=classified.owned[ci];
            if(!ownedById[node.id] || ownedById[node.id].entity!==node.entity)
                throw new BridgeError("E_AMBIGUOUS","close graph introduced an unknown factory member",
                    {id:node.id,entity:node.entity});
        }
        requirePlan(input);
    }


    function lookupInputManagedRef(input,field) {
        if(!input || input[field]===undefined || input[field]===null)return null;
        var ref=input[field];
        var id=typeof ref==="string"?ref:(ref && typeof ref.id==="string"?ref.id:null);
        if(typeof id!=="string" || !GUID_RE.test(id))return null;
        var object=studio.project.lookup(id);
        if(!object || object.isValid!==true)return null;
        return object;
    }
    function eventOwnerFromManaged(object) {
        if(!object)return null;
        if(object.entity==="Event")return object;
        if(object.event && object.event.entity==="Event")return object.event;
        if(object.audioTrack && object.audioTrack.event && object.audioTrack.event.entity==="Event")
            return object.audioTrack.event;
        if(object.markerTrack && object.markerTrack.event && object.markerTrack.event.entity==="Event")
            return object.markerTrack.event;
        if(object.parameter && object.parameter.event && object.parameter.event.entity==="Event")
            return object.parameter.event;
        return null;
    }
    function resolveThisPlanEventForAttachmentCensus(input,state,obj) {
        if(!state || !state.eventFactorySideEffects)return null;
        var event=eventOwnerFromManaged(obj);
        if(!event) {
            var fields=["event","track","container","parent"];
            for(var i=0;i<fields.length && !event;i++)
                event=eventOwnerFromManaged(lookupInputManagedRef(input,fields[i]));
        }
        if(!event) {
            var ids=Object.keys(state.eventFactorySideEffects);
            if(ids.length===1) {
                var unique=studio.project.lookup(ids[0]);
                if(unique && unique.entity==="Event" && unique.isValid===true)event=unique;
            }
        }
        if(!event || !state.eventFactorySideEffects[String(event.id)] || !state.eventFactorySideEffects[String(event.id)].ownedPlanCensus)
            return null;
        return event;
    }
    function requireThisPlanEventOwnedPlanCensus(event,receipt,label) {
        var attachments=walkThisPlanEventAttachments(event);
        if(scalarCanonical(attachments.owned)!==scalarCanonical(receipt.ownedPlanCensus))
            throw new BridgeError("E_AMBIGUOUS",label+" this-plan Event attachment census drifted");
        return attachments;
    }
    function captureThisPlanEventOwnedPlanDelta(input,event,receipt,record) {
        requirePlan(input);
        var attachments=walkThisPlanEventAttachments(event);
        requirePlan(input);
        var beforeById={};
        for(var i=0;i<(receipt.ownedPlanCensus||[]).length;i++)
            beforeById[receipt.ownedPlanCensus[i].id]=receipt.ownedPlanCensus[i];
        var afterById={}, added=[];
        for(var ai=0;ai<attachments.owned.length;ai++) {
            var row=attachments.owned[ai];
            afterById[row.id]=row;
            if(!beforeById[row.id])added.push({id:row.id,entity:row.entity});
            else if(beforeById[row.id].entity!==row.entity)
                throw new BridgeError("E_AMBIGUOUS","this-plan Event attachment identity drifted: "+row.id);
        }
        for(var bi=0;bi<(receipt.ownedPlanCensus||[]).length;bi++) {
            var prior=receipt.ownedPlanCensus[bi];
            if(!afterById[prior.id])
                throw new BridgeError("E_AMBIGUOUS","this-plan Event attachment disappeared during a later official create: "+prior.id);
        }
        receipt.ownedPlanCensus=attachments.owned.slice();
        if(record)record.attachmentSideEffects=added;
        requirePlan(input);
        return added;
    }
    function adoptThisPlanTrackFactoryOwned(allowedById,guardMap,eventId) {
        if(!guardMap)return;
        var ids=Object.keys(guardMap);
        for(var i=0;i<ids.length;i++) {
            var guard=guardMap[ids[i]];
            if(!guard || !guard.event || guard.event.id!==eventId)continue;
            var adopt=function(row) {
                if(!row || typeof row.id!=="string" || typeof row.entity!=="string")return;
                if(row.entity==="EventMixerMaster")return;
                if(allowedById[row.id] && allowedById[row.id].entity!==row.entity)
                    throw new BridgeError("E_AMBIGUOUS","this-plan Track factory identity disagrees: "+row.id);
                allowedById[row.id]={id:row.id,entity:row.entity};
            };
            if(guard.mixer)adopt({id:guard.mixer.id,entity:guard.mixer.entity});
            if(guard.factory) {
                adopt(guard.factory.chain);
                adopt(guard.factory.panner);
                adopt(guard.factory.fader);
            }
        }
    }

    function attachThisPlanEventCensusBefore(state,record,before) {
        var receipt=state.eventFactorySideEffects && state.eventFactorySideEffects[record.id];
        if(!receipt)
            throw new BridgeError("E_AMBIGUOUS","Created Event lacks its official factory receipt when recording the pre-create Event census");
        if(!before || Object.prototype.toString.call(before)!=="[object Array]")
            throw new BridgeError("E_AMBIGUOUS","Created Event pre-create Event census is unreadable");
        var copy=JSON.parse(JSON.stringify(before));
        if(receipt.eventCensusBefore && scalarCanonical(receipt.eventCensusBefore)!==scalarCanonical(copy))
            throw new BridgeError("E_AMBIGUOUS","Created Event pre-create Event census changed");
        receipt.eventCensusBefore=copy;
    }

    function isOfficialMarkerTrackIndependentRefusal(record,error) {
        if(!record || record.entity!=="MarkerTrack" || !error || !error.detail)return false;
        var detail=error.detail;
        if(detail.phase!=="delete" || detail.entity!=="MarkerTrack" || detail.id!==record.id)return false;
        var cause=detail.cause_detail;
        if(!cause || cause.native_result_type!=="boolean" || cause.native_result!==false)return false;
        if(cause.target_isValid_after_call!==true || cause.target_still_resolves_live!==true)return false;
        return true;
    }

    function eventIdForCreatedRecord(state,record) {
        if(!record)return null;
        if(record.entity==="Event")return record.id;
        if(state.eventFactorySideEffects) {
            var eventIds=Object.keys(state.eventFactorySideEffects);
            for(var i=0;i<eventIds.length;i++) {
                var effect=state.eventFactorySideEffects[eventIds[i]];
                if(effect && effect.defaultMarkerTrack && effect.defaultMarkerTrack.id===record.id)return eventIds[i];
            }
        }
        var object=studio.project.lookup(record.id);
        if(object && object.isValid===true && object.event && object.event.entity==="Event" && object.event.isValid===true)
            return String(object.event.id);
        return null;
    }

    function lookupExactId(id,entity) {
        var object=studio.project.lookup(id);
        if(object===null || typeof object==="undefined")return null;
        if(String(object.id)!==id || (entity && object.entity!==entity) || typeof object.isValid!=="boolean")
            throw new BridgeError("E_AMBIGUOUS","Post-delete identity/type/validity is not proven: "+id);
        return object.isValid===true?object:null;
    }

    function proveEventCensusUnchanged(census,label) {
        if(!census || Object.prototype.toString.call(census)!=="[object Array]")
            throw new BridgeError("E_AMBIGUOUS",label+" Event census is unreadable");
        for(var i=0;i<census.length;i++) {
            var row=census[i];
            if(!row || typeof row.id!=="string" || !GUID_RE.test(row.id))
                throw new BridgeError("E_AMBIGUOUS",label+" Event census has an unreadable row");
            var live=lookupExactId(row.id,"Event");
            if(!live)
                throw new BridgeError("E_AMBIGUOUS",label+" Event disappeared during official Event recovery: "+row.id);
            if(row.isValid===true && live.isValid!==true)
                throw new BridgeError("E_AMBIGUOUS",label+" Event liveness drifted during official Event recovery: "+row.id);
        }
    }

    function refuseExternalEventConsumers(event,state) {
        var kinds=["EventSound","CommandSound"];
        var owned={};
        for(var i=0;i<state.created.length;i++)owned[state.created[i].id]=true;
        var factory=state.eventFactorySideEffects && state.eventFactorySideEffects[String(event.id)];
        if(factory && factory.ownedFactoryCensus) {
            for(var fi=0;fi<factory.ownedFactoryCensus.length;fi++)owned[factory.ownedFactoryCensus[fi].id]=true;
        }
        owned[String(event.id)]=true;
        for(var ki=0;ki<kinds.length;ki++) {
            var model=studio.project.model && studio.project.model[kinds[ki]];
            if(!model)continue;
            if(typeof model.findInstances!=="function")
                throw new BridgeError("E_AMBIGUOUS","External consumer census is unreadable: "+kinds[ki]);
            var instances=model.findInstances({includeDerivedTypes:true});
            if(!instances || typeof instances.length!=="number" || instances.length>10000)
                throw new BridgeError("E_AMBIGUOUS","External consumer census is incomplete: "+kinds[ki]);
            for(var ii=0;ii<instances.length;ii++) {
                var consumer=instances[ii];
                if(!consumer || consumer.isValid!==true)continue;
                if(owned[String(consumer.id)])continue;
                var target=consumer.event || consumer.commandTarget;
                if(target && String(target.id)===String(event.id))
                    throw new BridgeError("E_AMBIGUOUS","External incoming Event consumer is present; refusing official Event recovery");
            }
        }
    }

    function proveThisPlanEventEffectObjectsAbsent(receipt,state,output) {
        // Event invalidation is not proof that effect objects are gone.
        var seen={}, leftover=[];
        function check(id,entity) {
            if(!id || seen[id])return;
            seen[id]=true;
            var live=lookupExactId(id,entity||null);
            if(live)leftover.push({id:id,entity:live.entity});
        }
        function maybeEffect(row) {
            if(!row || !row.id)return;
            var entity=String(row.entity||"");
            if(entity==="MixerBusEffectChain" || entity==="MixerBusFader" || entity==="MixerBusPanner"
                    || entity==="PluginEffect" || entity==="Plugin" || entity==="LoudnessMeter"
                    || /Effect$/.test(entity))
                check(row.id,entity);
        }
        if(receipt) {
            var lists=[receipt.ownedFactoryCensus,receipt.ownedPlanCensus];
            for(var i=0;i<lists.length;i++) {
                var list=lists[i]||[];
                for(var j=0;j<list.length;j++)maybeEffect(list[j]);
            }
        }
        if(state && state.created) {
            for(var c=0;c<state.created.length;c++)maybeEffect(state.created[c]);
        }
        if(!output || !output.id)
            throw new BridgeError("E_AMBIGUOUS","Event effect absence proof lacks the MixerMaster boundary receipt");
        var master=lookupExactId(output.id,"MixerMaster");
        if(!master || (typeof master.getPath==="function" && master.getPath()!=="bus:/"))
            throw new BridgeError("E_STUDIO_ERROR","Event effect absence proof did not prove MixerMaster at bus:/ still live");
        if(leftover.length)
            throw new BridgeError("E_STUDIO_ERROR","Official Event deletion left effect objects live",
                {remaining:leftover.slice(0,32)});
    }

    function recoverThisPlanEventByOfficialCascade(input,state,report,refusal) {
        // Official 2.03.14 scripting-terminal-reference.html 25.3.1:
        // a newly created Event is deleted with studio.project.deleteObject(myEvent).
        // Independent MarkerTrack deleteObject returned official false and stayed live.
        // This restricted recovery deletes only the unique this-plan Event after an
        // ownership/reference/drift review, then proves every this-plan and official
        // factory identity is gone. Boundary MixerMaster / folder / official sources
        // and the pre-create Event census must survive. Parent absence alone is not success.
        requirePlan(input);
        var events=[];
        for(var ci=0;ci<state.created.length;ci++)if(state.created[ci].entity==="Event")events.push(state.created[ci]);
        var eventRecord=null;
        if(refusal && refusal.eventId) {
            for(var ei=0;ei<events.length;ei++)if(events[ei].id===refusal.eventId) {
                if(eventRecord)
                    throw new BridgeError("E_AMBIGUOUS","Official Event recovery is not uniquely identified");
                eventRecord=events[ei];
            }
            if(!eventRecord)
                throw new BridgeError("E_AMBIGUOUS","Official MarkerTrack refusal is not uniquely owned by a this-plan Event");
        } else if(events.length===1) {
            eventRecord=events[0];
        } else {
            throw new BridgeError("E_AMBIGUOUS","Official Event recovery requires a unique this-plan Event id");
        }
        var receipt=state.eventFactorySideEffects && state.eventFactorySideEffects[eventRecord.id];
        if(!receipt || !receipt.ownedFactoryCensus || !receipt.output || !receipt.eventCensusBefore)
            throw new BridgeError("E_AMBIGUOUS","this-plan Event lacks a complete official factory/census receipt");
        var expectedPath=state.createdPathIdentities && state.createdPathIdentities[eventRecord.id];
        if(!expectedPath)throw new BridgeError("E_AMBIGUOUS","this-plan Event lacks its original path receipt");
        var event=lookupExactId(eventRecord.id,"Event");
        if(!event)throw new BridgeError("E_AMBIGUOUS","this-plan Event is already absent; refusing unproved official recovery");
        if(scalarCanonical(createdPathIdentity(event))!==scalarCanonical(expectedPath))
            throw new BridgeError("E_AMBIGUOUS","this-plan Event path/reader drifted before official recovery");
        requirePlan(input);
        proveEventCensusUnchanged(receipt.eventCensusBefore,"pre-create");
        requirePlan(input);
        refuseExternalEventConsumers(event,state);
        requirePlan(input);
        var attachments=walkThisPlanEventAttachments(event,{
            confirmedDeletions:state.confirmedCreatedDeletions||{}
        });
        requirePlan(input);
        var graph=officialEventCloseGraph(event.id,{
            confirmedDeletions:state.confirmedCreatedDeletions||{}
        });
        requirePlan(input);
        var classified=classifyOfficialEventCloseGraph(graph,event.id);
        var output=requireMixerMasterBoundary(classified.boundaries,receipt.output);
        requireMixerMasterBoundary(attachments.boundaries,output);
        var factoryById={},boundaryById={},allowedById={};
        for(var fi=0;fi<receipt.ownedFactoryCensus.length;fi++) {
            factoryById[receipt.ownedFactoryCensus[fi].id]=receipt.ownedFactoryCensus[fi];
            allowedById[receipt.ownedFactoryCensus[fi].id]=receipt.ownedFactoryCensus[fi];
        }
        if(receipt.ownedPlanCensus) {
            for(var pci=0;pci<receipt.ownedPlanCensus.length;pci++) {
                var planRow=receipt.ownedPlanCensus[pci];
                if(allowedById[planRow.id] && allowedById[planRow.id].entity!==planRow.entity)
                    throw new BridgeError("E_AMBIGUOUS","this-plan Event attachment identity drifted: "+planRow.id);
                allowedById[planRow.id]=planRow;
            }
        }
        adoptThisPlanTrackFactoryOwned(allowedById,state.createdTrackGuards,eventRecord.id);
        adoptThisPlanTrackFactoryOwned(allowedById,state.createdReturnTrackGuards,eventRecord.id);
        for(var bi=0;bi<receipt.boundaries.length;bi++)boundaryById[receipt.boundaries[bi].id]=receipt.boundaries[bi];
        var plannedById={};
        for(var pi=0;pi<state.created.length;pi++)plannedById[state.created[pi].id]=state.created[pi];
        function refuseUnknownOwned(owned) {
            if(factoryById[owned.id]) {
                if(factoryById[owned.id].entity!==owned.entity)
                    throw new BridgeError("E_AMBIGUOUS","official Event factory identity drifted: "+owned.id);
                return;
            }
            if(allowedById[owned.id]) {
                if(allowedById[owned.id].entity!==owned.entity)
                    throw new BridgeError("E_AMBIGUOUS","this-plan Event attachment identity drifted: "+owned.id);
                return;
            }
            if(plannedById[owned.id] && plannedById[owned.id].entity===owned.entity)return;
            throw new BridgeError("E_AMBIGUOUS","Unknown live member would be cascaded; refusing official Event recovery",
                {id:owned.id,entity:owned.entity});
        }
        for(var ai=0;ai<attachments.owned.length;ai++)refuseUnknownOwned(attachments.owned[ai]);
        for(var oi=0;oi<classified.owned.length;oi++)refuseUnknownOwned(classified.owned[oi]);
        for(var bj=0;bj<classified.boundaries.length;bj++) {
            var boundary=classified.boundaries[bj];
            if(boundary.id===output.id && boundary.entity==="MixerMaster")continue;
            if(boundaryById[boundary.id] && boundaryById[boundary.id].entity===boundary.entity)continue;
            if(boundary.entity==="Event")
                throw new BridgeError("E_AMBIGUOUS","Foreign Event appeared on the this-plan Event graph; refusing official Event recovery",
                    {id:boundary.id});
            // Newly observed official source leaves (AudioFile/Bank/folder) may
            // exist as reference targets after later this-plan writes; they are
            // never adopted into the deletion set.
            if(!OFFICIAL_EVENT_BOUNDARY_ENTITIES[boundary.entity] && boundary.entity!=="Event")
                throw new BridgeError("E_AMBIGUOUS","Unknown boundary member on the this-plan Event graph; refusing official Event recovery",
                    {id:boundary.id,entity:boundary.entity});
        }
        var deletionIds={};
        deletionIds[eventRecord.id]=true;
        function claimDeletion(id,entity) {
            if(!id)return;
            if(id===output.id || (boundaryById[id] && OFFICIAL_EVENT_BOUNDARY_ENTITIES[boundaryById[id].entity]))
                throw new BridgeError("E_AMBIGUOUS","Official Event recovery tried to adopt a boundary identity: "+id);
            deletionIds[id]=entity||true;
        }
        function sideEffectConfirmed(id) {
            if(state.confirmedCreatedDeletions && state.confirmedCreatedDeletions[id]===true)return true;
            if(state.confirmedFactoryDeletions && state.confirmedFactoryDeletions[id]===true)return true;
            function parentTrackConfirmed(guardMap) {
                if(!guardMap)return false;
                var keys=Object.keys(guardMap);
                for(var gi=0;gi<keys.length;gi++) {
                    var guard=guardMap[keys[gi]];
                    if(!guard || !guard.event || guard.event.id!==eventRecord.id)continue;
                    if(!(state.confirmedCreatedDeletions && state.confirmedCreatedDeletions[keys[gi]]===true))continue;
                    if(guard.mixer && guard.mixer.id===id)return true;
                    if(guard.factory && ((guard.factory.chain && guard.factory.chain.id===id)
                            || (guard.factory.panner && guard.factory.panner.id===id)
                            || (guard.factory.fader && guard.factory.fader.id===id)))return true;
                }
                return false;
            }
            return parentTrackConfirmed(state.createdTrackGuards) || parentTrackConfirmed(state.createdReturnTrackGuards);
        }
        var claimRows=Object.keys(allowedById);
        for(var fj=0;fj<claimRows.length;fj++) {
            var factoryRow=allowedById[claimRows[fj]];
            var factoryLive=lookupExactId(factoryRow.id,factoryRow.entity);
            if(factoryLive)claimDeletion(factoryRow.id,factoryRow.entity);
            else if(sideEffectConfirmed(factoryRow.id)) {
                continue;
            } else if(factoryLive===null && receipt.defaultMarkerTrack
                    && factoryRow.id===receipt.defaultMarkerTrack.id && factoryRow.entity==="MarkerTrack"
                    && noteOfficialDefaultMarkerTrackIfAbsent(state,eventRecord.id)==="already-absent") {
                continue;
            } else if(!sideEffectConfirmed(factoryRow.id) && factoryLive===null) {
                // Absence without a this-plan deletion receipt is unknown drift.
                throw new BridgeError("E_AMBIGUOUS","official Event factory identity disappeared without a confirmed deletion: "+factoryRow.id);
            }
        }
        for(var pj=0;pj<state.created.length;pj++) {
            var created=state.created[pj];
            if(created.id===eventRecord.id)continue;
            if(created.entity==="Event")continue;
            var createdOwnerEventId=eventIdForCreatedRecord(state,created);
            if(!createdOwnerEventId)createdOwnerEventId=eventIdForMarkerRecord(state,created);
            if(createdOwnerEventId && createdOwnerEventId!==eventRecord.id)continue;
            var createdLive=lookupExactId(created.id,created.entity);
            var createdConfirmed=state.confirmedCreatedDeletions && state.confirmedCreatedDeletions[created.id]===true;
            if(createdLive) {
                var inGraph=false;
                // officialEventCloseGraph omits the master effect chain. This-plan
                // effects are still Event-owned when present on the attachment
                // walk or ownedPlanCensus. Close-graph absence is not non-ownership.
                for(var gk=0;gk<classified.owned.length;gk++)if(classified.owned[gk].id===created.id)inGraph=true;
                for(var ak=0;ak<attachments.owned.length;ak++)if(attachments.owned[ak].id===created.id)inGraph=true;
                if(allowedById[created.id] && allowedById[created.id].entity===created.entity)inGraph=true;
                if(!inGraph && classified.event.id!==created.id)
                    throw new BridgeError("E_AMBIGUOUS","this-plan object is not owned by the Event being recovered; refusing official Event recovery",
                        {id:created.id,entity:created.entity});
                claimDeletion(created.id,created.entity);
            } else if(!createdConfirmed) {
                throw new BridgeError("E_AMBIGUOUS","this-plan identity disappeared without a confirmed deletion: "+created.id);
            }
        }
        proveEventCensusUnchanged(receipt.eventCensusBefore,"pre-delete");
        var masterBefore=lookupExactId(output.id,"MixerMaster");
        if(!masterBefore || (typeof masterBefore.getPath==="function" && masterBefore.getPath()!=="bus:/"))
            throw new BridgeError("E_AMBIGUOUS","project MixerMaster at bus:/ is not live before official Event recovery");
        requirePlan(input);
        if(String(event.id)!==eventRecord.id || event.entity!=="Event" || event.isValid!==true)
            throw new BridgeError("E_AMBIGUOUS","this-plan Event identity changed during the official recovery review");
        requirePlan(input);
        // Event cascade must reuse the same foreign/unproved-child refusal as
        // direct this-plan Event deletion. Close-graph walks can omit live
        // commandSounds and other attachment fields that official deleteObject
        // would still cascade.
        refuseOwnedEventForeignOrUnprovedLiveChildren(input,state,event,{allowThisPlanLive:true});
        requirePlan(input);
        var nativeResult=studio.project.deleteObject(event);
        if(nativeResult!==true)
            throw new BridgeError("E_STUDIO_ERROR","Official Event deletion did not return explicit success",
                describeOfficialDeleteObjectResult(nativeResult,event,function(){return lookupExactId(eventRecord.id,"Event");}));
        requirePlan(input);
        if(lookupExactId(eventRecord.id,"Event"))
            throw new BridgeError("E_STUDIO_ERROR","Official Event deletion left the Event resolving live");
        var remaining=[];
        var deletionList=Object.keys(deletionIds);
        for(var di=0;di<deletionList.length;di++) {
            var leftover=lookupExactId(deletionList[di],null);
            if(leftover)remaining.push({id:deletionList[di],entity:leftover.entity});
        }
        if(remaining.length)
            throw new BridgeError("E_STUDIO_ERROR","Official Event deletion left this-plan or factory identities live",
                {remaining:remaining.slice(0,32)});
        proveThisPlanEventEffectObjectsAbsent(receipt,state,output);
        var masterAfter=lookupExactId(output.id,"MixerMaster");
        if(!masterAfter || (typeof masterAfter.getPath==="function" && masterAfter.getPath()!=="bus:/"))
            throw new BridgeError("E_STUDIO_ERROR","Official Event deletion did not prove MixerMaster at bus:/ still live");
        proveEventCensusUnchanged(receipt.eventCensusBefore,"post-delete");
        if(!state.confirmedCreatedDeletions)state.confirmedCreatedDeletions={};
        if(!state.confirmedFactoryDeletions)state.confirmedFactoryDeletions={};
        for(var dj=0;dj<deletionList.length;dj++) {
            state.confirmedCreatedDeletions[deletionList[dj]]=true;
            if(factoryById[deletionList[dj]])state.confirmedFactoryDeletions[deletionList[dj]]=true;
        }
        markConfirmedFactoryDefaultMarkerTrack(state,{id:receipt.defaultMarkerTrack.id,entity:"MarkerTrack"});
        state.createdDeletionUncertain=false;
        for(var ri=0;ri<report.length;ri++) {
            if(deletionIds[report[ri].id] && report[ri].result!=="deleted") {
                report[ri].cascade="official_event_deleteObject";
                if(report[ri].id===eventRecord.id) {
                    report[ri].result="deleted";
                    report[ri].message="Deleted by official project.deleteObject of the this-plan Event";
                } else if(report[ri].result==="error" || report[ri].result==="skipped-uncertain-rollback"
                        || report[ri].result==="deferred-to-official-event-cascade") {
                    report[ri].result="deleted-via-official-event-cascade";
                    report[ri].message="Proved absent after official project.deleteObject of the this-plan Event";
                }
            }
        }
        var known={};
        for(var rk=0;rk<report.length;rk++)known[report[rk].id]=true;
        if(!known[eventRecord.id])
            report.push({id:eventRecord.id,path:eventRecord.path,result:"deleted",
                message:"Deleted by official project.deleteObject of the this-plan Event"});
        for(var dl=0;dl<deletionList.length;dl++) {
            if(known[deletionList[dl]] || deletionList[dl]===eventRecord.id)continue;
            report.push({id:deletionList[dl],path:null,result:"deleted-via-official-event-cascade",
                message:"Proved absent after official project.deleteObject of the this-plan Event"});
        }
        return {confirmed:true,eventId:eventRecord.id,output:output};
    }

    function captureOfficialEventFactorySideEffects(input,event) {
        var state=requirePlan(input);
        var tracks=event.markerTracks;
        var relation=event.relationships && event.relationships.markerTracks;
        if(!tracks || typeof tracks.length!=="number" || tracks.length!==1)
            throw new BridgeError("E_AMBIGUOUS","this-plan new Event must have exactly one official default MarkerTrack");
        var track=tracks[0];
        if(!track || track.isValid!==true || track.entity!=="MarkerTrack" || typeof track.id!=="string" || !GUID_RE.test(track.id))
            throw new BridgeError("E_AMBIGUOUS","official default MarkerTrack identity is unreadable");
        if(relation) {
            if(relation.cardinality!=="ToMany" || !relation.destinations || relation.destinations.length!==1
                    || !relation.destinations[0] || relation.destinations[0].id!==track.id)
                throw new BridgeError("E_AMBIGUOUS","official default MarkerTrack membership disagrees with metadata");
        }
        var markers=track.markers;
        if(markers && typeof markers.length==="number" && markers.length)
            throw new BridgeError("E_AMBIGUOUS","official default MarkerTrack is not empty");
        if(track.event && track.event.id!==event.id)
            throw new BridgeError("E_AMBIGUOUS","official default MarkerTrack is not owned by the new Event");
        var receipt={defaultMarkerTrack:{id:String(track.id),entity:"MarkerTrack"}};
        if(!state.eventFactorySideEffects)state.eventFactorySideEffects={};
        var prior=state.eventFactorySideEffects[String(event.id)];
        if(prior && scalarCanonical(prior)!==scalarCanonical(receipt))
            throw new BridgeError("E_AMBIGUOUS","Event factory side-effect receipt changed");
        var already=false;
        for(var ci=0;ci<state.created.length;ci++)if(state.created[ci].id===String(track.id))already=true;
        if(!already) {
            var recorded=recordCreated(track,input);
            if(recorded.entity!=="MarkerTrack" || recorded.id!==String(track.id))
                throw new BridgeError("E_AMBIGUOUS","official default MarkerTrack journal receipt identity is unproved");
            if(!state.createdPathIdentities || !state.createdPathIdentities[recorded.id])
                throw new BridgeError("E_AMBIGUOUS","official default MarkerTrack lacks its original path receipt");
            if(scalarCanonical(state.createdPathIdentities[recorded.id])!==scalarCanonical(createdPathIdentity(track)))
                throw new BridgeError("E_AMBIGUOUS","official default MarkerTrack path receipt does not match the live object");
        } else {
            var expectedPath=state.createdPathIdentities && state.createdPathIdentities[String(track.id)];
            if(!expectedPath || scalarCanonical(createdPathIdentity(track))!==scalarCanonical(expectedPath))
                throw new BridgeError("E_AMBIGUOUS","official default MarkerTrack path receipt changed");
        }
        captureThisPlanEventFactoryCensus(input,event,receipt);
        state.eventFactorySideEffects[String(event.id)]=receipt;
    }
    function releaseOfficialEventFactorySideEffects(input,state,event) {
        var receipt=state.eventFactorySideEffects && state.eventFactorySideEffects[String(event.id)];
        if(!receipt || !receipt.defaultMarkerTrack || typeof receipt.defaultMarkerTrack.id!=="string")
            throw new BridgeError("E_AMBIGUOUS","Created Event lacks its official default MarkerTrack receipt");
        var expectedId=receipt.defaultMarkerTrack.id;
        if((state.confirmedFactoryDeletions && state.confirmedFactoryDeletions[expectedId]===true)
                || (state.confirmedCreatedDeletions && state.confirmedCreatedDeletions[expectedId]===true)) {
            var leftover=studio.project.lookup(expectedId);
            if(leftover && leftover.isValid===true)
                throw new BridgeError("E_AMBIGUOUS","Official default MarkerTrack deletion no longer proves absence.");
            if(!state.confirmedFactoryDeletions)state.confirmedFactoryDeletions={};
            state.confirmedFactoryDeletions[expectedId]=true;
            return;
        }
        function liveDefault() {
            var object=studio.project.lookup(expectedId);
            if(object===null||typeof object==="undefined")return null;
            if(String(object.id)!==expectedId || object.entity!=="MarkerTrack" || typeof object.isValid!=="boolean")
                throw new BridgeError("E_AMBIGUOUS","Official default MarkerTrack identity/type/validity is not proven");
            return object.isValid?object:null;
        }
        var object=liveDefault();
        requirePlan(input);
        if(!object)
            throw new BridgeError("E_AMBIGUOUS","Official default MarkerTrack is absent without a confirmed factory deletion");
        if(object.event && object.event.id!==event.id)
            throw new BridgeError("E_AMBIGUOUS","Official default MarkerTrack owner changed");
        var markers=object.markers;
        if(markers && typeof markers.length==="number" && markers.length)
            throw new BridgeError("E_AMBIGUOUS","Official default MarkerTrack is not empty; refusing guessed cleanup");
        var members=event.markerTracks;
        if(!members || typeof members.length!=="number")
            throw new BridgeError("E_AMBIGUOUS","Created Event markerTracks are unreadable");
        var matches=0,unprovedLive=0;
        for(var i=0;i<members.length;i++) {
            var child=members[i];
            if(!child)continue;
            if(child.id===expectedId){matches++;continue;}
            if(child.isValid!==true)continue;
            var planned=false;
            for(var ri=0;ri<state.created.length;ri++) {
                if(state.created[ri].id===child.id && state.confirmedCreatedDeletions
                        && state.confirmedCreatedDeletions[child.id]===true)planned=true;
            }
            if(!planned)unprovedLive++;
        }
        if(matches!==1)
            throw new BridgeError("E_AMBIGUOUS","Official default MarkerTrack is not uniquely attached to the Event");
        if(unprovedLive)
            throw new BridgeError("E_AMBIGUOUS","Created Event has a non-receipted live MarkerTrack; refusing guessed cleanup");
        requirePlan(input);
        var nativeResult=studio.project.deleteObject(object);
        if(nativeResult!==true)
            throw new BridgeError("E_STUDIO_ERROR","Official default MarkerTrack deletion did not return explicit success",
                describeOfficialDeleteObjectResult(nativeResult,object,liveDefault));
        requirePlan(input);
        if(liveDefault())
            throw new BridgeError("E_STUDIO_ERROR","Official default MarkerTrack still resolves live");
        if(!state.confirmedFactoryDeletions)state.confirmedFactoryDeletions={};
        state.confirmedFactoryDeletions[expectedId]=true;
    }
    function officialDefaultMarkerTrackId(state,eventId) {
        var factory=state.eventFactorySideEffects && state.eventFactorySideEffects[String(eventId)];
        if(!factory || !factory.defaultMarkerTrack || typeof factory.defaultMarkerTrack.id!=="string")return null;
        return factory.defaultMarkerTrack.id;
    }
    function isOfficialEventCascadeMarkerEntity(entity) {
        return entity==="MarkerTrack" || entity==="NamedMarker" || entity==="LoopRegion"
            || entity==="SustainPoint" || entity==="TransitionMarker" || entity==="TransitionRegion";
    }
    function eventIdForMarkerRecord(state,record) {
        var eventId=eventIdForCreatedRecord(state,record);
        if(eventId)return eventId;
        if(!record || !record.id)return null;
        var object=studio.project.lookup(record.id);
        if(!object || object.isValid!==true)return null;
        if(object.entity==="MarkerTrack" && object.event && object.event.entity==="Event" && object.event.isValid===true)
            return String(object.event.id);
        var track=object.markerTrack;
        if(track && track.isValid===true && track.event && track.event.entity==="Event" && track.event.isValid===true)
            return String(track.event.id);
        if(object.event && object.event.entity==="Event" && object.event.isValid===true)
            return String(object.event.id);
        return null;
    }
    function noteOfficialDefaultMarkerTrackIfAbsent(state,eventId) {
        // Live 2.03.14 may leave the empty official default MarkerTrack already
        // absent after later this-plan marker writes. Absence is confirmed only
        // when lookup is null and Event.markerTracks no longer holds that id.
        var defaultId=officialDefaultMarkerTrackId(state,eventId);
        if(!defaultId)return null;
        if((state.confirmedFactoryDeletions && state.confirmedFactoryDeletions[defaultId]===true)
                || (state.confirmedCreatedDeletions && state.confirmedCreatedDeletions[defaultId]===true))
            return "already-absent";
        var event=lookupExactId(eventId,"Event");
        if(!event)return null;
        var leftover=studio.project.lookup(defaultId);
        if(leftover===null || typeof leftover==="undefined") {
            var members=event.markerTracks;
            if(members && typeof members.length==="number") {
                for(var i=0;i<members.length;i++) {
                    var child=members[i];
                    if(child && child.id===defaultId && child.isValid===true)
                        throw new BridgeError("E_AMBIGUOUS","Official default MarkerTrack lookup is absent but Event.markerTracks still holds a live identity");
                }
            }
            if(!state.confirmedFactoryDeletions)state.confirmedFactoryDeletions={};
            if(!state.confirmedCreatedDeletions)state.confirmedCreatedDeletions={};
            state.confirmedFactoryDeletions[defaultId]=true;
            state.confirmedCreatedDeletions[defaultId]=true;
            markConfirmedFactoryDefaultMarkerTrack(state,{id:defaultId,entity:"MarkerTrack"});
            containerDropExpectedMember(state,event,"markerTracks",defaultId);
            return "already-absent";
        }
        if(String(leftover.id)!==defaultId || leftover.entity!=="MarkerTrack" || typeof leftover.isValid!=="boolean")
            throw new BridgeError("E_AMBIGUOUS","Official default MarkerTrack identity/type/validity is not proven");
        return leftover.isValid===true?"live":null;
    }
    function refuseOwnedEventForeignOrUnprovedLiveChildren(input,state,event,options) {
        // Pre-write census. Official default MarkerTrack may still be live;
        // it is not deleted independently. Direct Event deletion also requires
        // every other visible child to already be a confirmed tombstone.
        // Official Event cascade may leave this-plan created children live so
        // they can be recovered by project.deleteObject(Event); any other live
        // visible child is still foreign or unproved and refuses with no writes.
        var allowThisPlanLive=options && options.allowThisPlanLive===true;
        var defaultId=officialDefaultMarkerTrackId(state,event.id);
        if(!defaultId)
            throw new BridgeError("E_AMBIGUOUS","Created Event lacks its official default MarkerTrack receipt");
        function check(values,field) {
            if(Object.prototype.toString.call(values)!=="[object Array]" || values.length>10000)
                throw new BridgeError("E_AMBIGUOUS","Created Event visible children are unreadable.");
            var seen={};
            for(var i=0;i<values.length;i++) {
                var child=values[i];
                if(!child || typeof child.id!=="string" || seen[child.id])
                    throw new BridgeError("E_AMBIGUOUS","Created Event has live/unproved children; retain the Event.");
                seen[child.id]=true;
                var isOfficialDefault=child.id===defaultId && child.entity==="MarkerTrack";
                if(isOfficialDefault) {
                    if(child.isValid===true)continue;
                    if(child.isValid!==false || !state.confirmedFactoryDeletions || state.confirmedFactoryDeletions[child.id]!==true)
                        throw new BridgeError("E_AMBIGUOUS","Created Event has live/unproved children; retain the Event.");
                    continue;
                }
                if(allowThisPlanLive) {
                    var liveRecord=null;
                    for(var lri=0;lri<state.created.length;lri++)
                        if(state.created[lri].id===child.id)liveRecord=state.created[lri];
                    if(liveRecord && child.isValid===true && child.entity===liveRecord.entity)continue;
                }
                if(child.isValid!==false)
                    throw new BridgeError("E_AMBIGUOUS","Created Event has live/unproved children; retain the Event.");
                var record=null;
                for(var ri=0;ri<state.created.length;ri++)if(state.created[ri].id===child.id)record=state.created[ri];
                if(!state.confirmedCreatedDeletions || state.confirmedCreatedDeletions[child.id]!==true)
                    throw new BridgeError("E_AMBIGUOUS","Created Event has live/unproved children; retain the Event.");
                if(!record || child.entity!==record.entity)
                    throw new BridgeError("E_AMBIGUOUS","Created Event child tombstone has unproved identity/type.");
            }
            requirePlan(input);
        }
        function surface(owner,field) {
            var direct=owner[field],relation=owner.relationships && owner.relationships[field];
            if(direct!==undefined)check(direct,field);
            if(relation!==undefined && relation!==null) {
                if(relation.cardinality!=="ToMany")
                    throw new BridgeError("E_AMBIGUOUS","Created Event child relationship has unknown cardinality.");
                check(relation.destinations,field);
            }
            requirePlan(input);
        }
        for(var pass=0;pass<2;pass++) {
            for(var fi=0;fi<7;fi++)surface(event,["groupTracks","returnTracks","markerTracks","parameters","references","commandSounds","modules"][fi]);
            var timeline=event.timeline;requirePlan(input);
            if(timeline!==undefined && timeline!==null) {
                if(timeline.isValid!==true || timeline.entity!=="Timeline" || !timeline.event ||
                        timeline.event.id!==event.id || timeline.event.entity!=="Event" || timeline.event.isValid!==true)
                    throw new BridgeError("E_AMBIGUOUS","Created Event Timeline identity/owner is unproved.");
                surface(timeline,"modules");
                surface(timeline,"markers");
                var marks=timeline.markers;
                if(marks && typeof marks.length==="number") {
                    if(marks.length>10000)
                        throw new BridgeError("E_AMBIGUOUS","Created Event Timeline markers are unreadable.");
                    for(var mi=0;mi<marks.length;mi++) {
                        var mark=marks[mi];
                        if(!mark)continue;
                        if(mark.triggerConditions!==undefined || (mark.relationships && mark.relationships.triggerConditions!==undefined))
                            surface(mark,"triggerConditions");
                    }
                }
            }
        }
        requirePlan(input);
    }
    function proveOfficialEventFactorySideEffectsAbsent(state,record) {
        var expectedId=officialDefaultMarkerTrackId(state,record.id);
        if(!expectedId)
            throw new BridgeError("E_AMBIGUOUS","Created Event lacks its official default MarkerTrack receipt");
        var leftover=studio.project.lookup(expectedId);
        if(leftover && leftover.isValid===true)
            throw new BridgeError("E_AMBIGUOUS","Official default MarkerTrack deletion no longer proves absence.");
        if(!state.confirmedFactoryDeletions)state.confirmedFactoryDeletions={};
        state.confirmedFactoryDeletions[expectedId]=true;
        markConfirmedFactoryDefaultMarkerTrack(state,{id:expectedId,entity:"MarkerTrack"});
    }
                function verifyOwnedEventVisibleChildren(input,state,event) {
        // Visible surfaces are additional refusal fences, not a declaration
        // that hidden SDK defaults or global inverse consumers are owned.
        function check(values) {
            if(Object.prototype.toString.call(values)!=="[object Array]" || values.length>10000)
                throw new BridgeError("E_AMBIGUOUS","Created Event visible children are unreadable.");
            var seen={};
            for(var i=0;i<values.length;i++) {
                var child=values[i],record=null;
                if(!child || typeof child.id!=="string" || seen[child.id] || child.isValid!==false)
                    throw new BridgeError("E_AMBIGUOUS","Created Event has live/unproved children; retain the Event.");
                seen[child.id]=true;
                for(var ri=0;ri<state.created.length;ri++)if(state.created[ri].id===child.id)record=state.created[ri];
                var factory=state.eventFactorySideEffects && state.eventFactorySideEffects[String(event.id)];
                var factoryDefault=factory && factory.defaultMarkerTrack && factory.defaultMarkerTrack.id===child.id
                    && child.entity==="MarkerTrack"
                    && state.confirmedFactoryDeletions && state.confirmedFactoryDeletions[child.id]===true;
                if(!factoryDefault && (!state.confirmedCreatedDeletions || state.confirmedCreatedDeletions[child.id]!==true))
                    throw new BridgeError("E_AMBIGUOUS","Created Event has live/unproved children; retain the Event.");
                if(!factoryDefault && (!record || child.entity!==record.entity))
                    throw new BridgeError("E_AMBIGUOUS","Created Event child tombstone has unproved identity/type.");
                if(factoryDefault)record=factory.defaultMarkerTrack;
                var current=studio.project.lookup(child.id);requirePlan(input);
                if(current!==null && current!==undefined && (current.id!==record.id || current.entity!==record.entity || current.isValid!==false))
                    throw new BridgeError("E_AMBIGUOUS","Created Event child deletion no longer proves absence.");
            }
            requirePlan(input);
        }
        function surface(owner,field) {
            var direct=owner[field],relation=owner.relationships && owner.relationships[field];
            if(direct!==undefined)check(direct);
            if(relation!==undefined && relation!==null) {
                if(relation.cardinality!=="ToMany")
                    throw new BridgeError("E_AMBIGUOUS","Created Event child relationship has unknown cardinality.");
                check(relation.destinations);
            }
            requirePlan(input);
        }
        for(var pass=0;pass<2;pass++) {
            for(var fi=0;fi<7;fi++)surface(event,["groupTracks","returnTracks","markerTracks","parameters","references","commandSounds","modules"][fi]);
            var timeline=event.timeline;requirePlan(input);
            if(timeline!==undefined && timeline!==null) {
                if(timeline.isValid!==true || timeline.entity!=="Timeline" || !timeline.event ||
                        timeline.event.id!==event.id || timeline.event.entity!=="Event" || timeline.event.isValid!==true)
                    throw new BridgeError("E_AMBIGUOUS","Created Event Timeline identity/owner is unproved.");
                surface(timeline,"modules");
                surface(timeline,"markers");
                var marks=timeline.markers;
                if(marks && typeof marks.length==="number") {
                    if(marks.length>10000)
                        throw new BridgeError("E_AMBIGUOUS","Created Event Timeline markers are unreadable.");
                    for(var mi=0;mi<marks.length;mi++) {
                        var mark=marks[mi];
                        if(!mark)continue;
                        if(mark.triggerConditions!==undefined || (mark.relationships && mark.relationships.triggerConditions!==undefined))
                            surface(mark,"triggerConditions");
                    }
                }
            }
        }
        requirePlan(input);
    }
    function createdLinkIdentity(object,state) {
        var result={},fields=object.entity==="ParameterProxy"?["event","preset"]:
            object.entity==="PlayPercentage"?["owner","sound"]:
            ["audioTrack","parameter","owner","audioFile","event","commandTarget","playPercentage"];
        for(var i=0;i<fields.length;i++) {
            var field=fields[i],value=object[field];
            if(value===undefined || value===null || (state && value.isValid===false && state.confirmedCreatedDeletions
                    && state.confirmedCreatedDeletions[value.id]===true))result[field]=null;
            else {
                if(typeof value.id!=="string" || !GUID_RE.test(value.id) || value.isValid!==true || typeof value.entity!=="string")
                    throw new BridgeError("E_AMBIGUOUS","Created reference identity is unreadable: "+field);
                result[field]={id:value.id,entity:value.entity,path:typeof value.getPath==="function"?value.getPath():null};
                if(result[field].path!==null && typeof result[field].path!=="string")
                    throw new BridgeError("E_AMBIGUOUS","Created reference path is unreadable: "+field);
            }
        }
        return result;
    }

    function createGroupTrackObject(input) {
        requirePlan(input);
        var event = writeGuard(requireRef(input, "event"), "event");
        if (String(event.entity)!=="Event") throw new BridgeError("E_BAD_ARGS", "track parent must be Event");
        var name=requireName(input,"name"),mixerBefore=null;
        return createOwnedSelectorObject(input,"GroupTrack",function(){
            writeGuard(requireRef(input,"event"),"event");mixerBefore=selectorIdentityCensus("EventMixerGroup");
            requirePlan(input);
            return event.addGroupTrack(name);
        },function(track){
            sameSelectorObject(track.event,event,"track.event");exactSelectorMember(event,"groupTracks",track);
            verifyCreatedTrackMixer(track,name,mixerBefore,input);
        });
    }

    /* Creation primitives only: no random-mode enum or weight interpretation.
       All parents must have been created by this exact scoped plan. */
    function requireNewContainerParent(input, ref, entity) {
        var state=requirePlan(input),object=writeGuard(ref,"container parent");
        if(String(object.entity)!==entity || !wasCreated(state,object))
            throw new BridgeError("E_TARGET_NOT_DECLARED","Container parent must be this plan's new "+entity);
        return object;
    }
    function requireExactFields(input, fields, context) {
        var allowed=fields.concat(["nonce","planId","operationId"]);
        for(var key in input)if(allowed.indexOf(key)===-1)
            throw new BridgeError("E_BAD_ARGS","Unknown "+context+" field: "+key);
    }
    function requireContainerFields(input, fields) {
        requireExactFields(input, fields, "container creation");
    }
    function containerMemberIds(parent,field) {
        var values=parent[field],ids=[],seen={};
        if(!values || typeof values.length!=="number" || values.length<0 || values.length>10000 || Math.floor(values.length)!==values.length)
            throw new BridgeError("E_STUDIO_ERROR","Container membership is unreadable: "+field);
        for(var i=0;i<values.length;i++) {
            var obj=values[i],id=obj && String(obj.id).toLowerCase();
            if(!obj || obj.isValid!==true || !GUID_RE.test(id) || seen[id])
                throw new BridgeError("E_STUDIO_ERROR","Container membership has invalid or duplicate identities: "+field);
            seen[id]=true;ids.push(id);
        }
        return ids.sort();
    }
    function requireContainerMembers(parent,field,expected) {
        if(JSON.stringify(containerMemberIds(parent,field))!==JSON.stringify(expected.slice().sort()))
            throw new BridgeError("E_AMBIGUOUS","Container membership changed beyond the new child: "+field);
    }
    // Session-local expected values, not ownership markers in user objects.
    // Only the exact successful creation delta may advance an expectation.
    function containerId(object) {
        if(object===null)return null;
        if(typeof object==="undefined")
            throw new BridgeError("E_STUDIO_ERROR","Container relationship is unknown, not confirmed null");
        assertLive(object,"container contract reference");
        var id=String(object.id).toLowerCase();
        if(!GUID_RE.test(id))throw new BridgeError("E_STUDIO_ERROR","Container contract has an invalid GUID");
        return id;
    }
    function containerRemember(state,object,properties,links,sets) {
        var id=containerId(object);
        if(state.containerExpectations[id])throw new BridgeError("E_AMBIGUOUS","Cannot replace a container expectation");
        state.containerExpectations[id]={id:id,entity:String(object.entity),properties:properties,links:links,sets:sets};
    }
    function containerSetSnapshot(parent,field) {
        var contract=parent.relationships && parent.relationships[field];
        if(!contract || contract.cardinality!=="ToMany" || typeof contract.isOrdered!=="boolean")
            throw new BridgeError("E_STUDIO_ERROR","Container ordering contract is unreadable: "+field);
        var ids=containerMemberIds(parent,field);
        if(contract.isOrdered) {
            ids=[];for(var i=0;i<parent[field].length;i++)ids.push(containerId(parent[field][i]));
        }
        return {ordered:contract.isOrdered,ids:ids};
    }
    function containerDropExpectedMember(state,parent,field,childId) {
        if(!state || !state.containerExpectations || !parent || !field || !childId)return;
        var row=state.containerExpectations[containerId(parent)];
        if(!row || !row.sets || !row.sets[field] || !row.sets[field].ids)return;
        row.sets[field].ids=row.sets[field].ids.filter(function(id){return id!==childId;});
    }
    function containerAddExpectedMember(state,parent,field,child) {
        var id=containerId(parent), row=state.containerExpectations[id], childId=containerId(child);
        if(!row) {
            var sets={};sets[field]=containerSetSnapshot(parent,field);
            if(sets[field].ids.indexOf(childId)===-1)
                throw new BridgeError("E_AMBIGUOUS","Official membership snapshot missed the new container member: "+field);
            containerRemember(state,parent,{}, {},sets);
            return;
        }
        if(!row.sets[field]) {
            // First official review of another relationship on an already
            // remembered parent. Read the live membership now; do not invent
            // it, and do not refuse just because a prior field was reviewed.
            row.sets[field]=containerSetSnapshot(parent,field);
            if(row.sets[field].ids.indexOf(childId)===-1)
                throw new BridgeError("E_AMBIGUOUS","Official membership snapshot missed the new container member: "+field);
            return;
        }
        row.sets[field].ids.push(childId);
        if(!row.sets[field].ordered)row.sets[field].ids.sort();
    }
    function verifyContainerExpectations(input,state) {
        var expected=state.containerExpectations || {}, observed=[],phase="container_contract_read";
        try {
            var ids=Object.keys(expected).sort();
            for(var i=0;i<ids.length;i++) {
                requirePlan(input);
                var row=expected[ids[i]],object=resolveLive(row.id,"container contract"),actual={
                    id:containerId(object),entity:String(object.entity),properties:{},links:{},sets:{}};
                observed.push(actual);
                if(String(object.entity)==="GroupTrack")trackMixerGroup(object);
                for(var p in row.properties) {
                    var value=object[p];
                    if(typeof value!=="string" && typeof value!=="boolean" && !(typeof value==="number" && isFinite(value)))
                        throw new BridgeError("E_STUDIO_ERROR","Unreadable container property: "+p);
                    actual.properties[p]=value;
                }
                for(var link in row.links)actual.links[link]=containerId(object[link]);
                for(var field in row.sets)actual.sets[field]=containerSetSnapshot(object,field);
                if(JSON.stringify(actual)!==JSON.stringify(row))
                    throw new BridgeError("E_AMBIGUOUS","Previously reviewed container content changed: "+row.id);
            }
            requirePlan(input);
            return {complete:true,records:observed,coverage:"reviewed-container-fields-and-memberships"};
        } catch(error) {
            state.selectorCreationUncertain=true;
            var verifyCode=(error && error.code) || "E_STUDIO_ERROR";
            throw new BridgeError(verifyCode,"Container contract verification failed",
                thrownContractDetail(error,phase,{
                    expected:expected,observed:observed,
                    writes_may_have_applied:state.created.length>0,state_uncertain:true}));
        }
    }
    function containerGuarded(name,fn) {
        return guarded(name,function(input) {
            var state=requirePlan(input);verifyContainerExpectations(input,state);
            var before=state.created.length;
            try {
                var result=fn(input);verifyContainerExpectations(input,state);return result;
            } catch(error) {
                if(state.created.length!==before)state.selectorCreationUncertain=true;
                if(state.created.length!==before && !(error.detail && error.detail.state_uncertain))
                    throw new BridgeError((error && error.code) || "E_STUDIO_ERROR","Container creation contract failed",
                        thrownContractDetail(error,"container_contract_registration",{
                            writes_may_have_applied:true,state_uncertain:true}));
                throw error;
            }
        });
    }
    B.createTimelineTrack = containerGuarded("createTimelineTrack", function(input) {
        requireContainerFields(input,["event","name"]);
        requireNewContainerParent(input,requireRef(input,"event"),"Event");
        var result=createGroupTrackObject(input),state=requirePlan(input),track=resolveLive(result.id,"new track");
        var mixer=trackMixerGroup(track);
        containerRemember(state,track,{},{event:containerId(track.event),mixerGroup:containerId(mixer)},{modules:containerSetSnapshot(track,"modules")});
        containerRemember(state,mixer,{name:input.name},{groupTrack:containerId(track)},{});
        containerAddExpectedMember(state,track.event,"groupTracks",track);
        return result;
    });
    B.addTimelineMultiInstrument = containerGuarded("addTimelineMultiInstrument", function(input) {
        requireContainerFields(input,["event","track","startSeconds","lengthSeconds"]);
        var event=requireNewContainerParent(input,requireRef(input,"event"),"Event");
        var track=requireNewContainerParent(input,requireRef(input,"track"),"GroupTrack");
        var start=requireFiniteNumber(input,"startSeconds"),length=requireFiniteNumber(input,"lengthSeconds");
        if(start<0 || length<=0)throw new BridgeError("E_BAD_ARGS","Container start/length must be non-negative/positive");
        var timeline=event.timeline;
        if(!timeline || String(timeline.entity)!=="Timeline" || timeline.isValid!==true)
            throw new BridgeError("E_BAD_ARGS","Container needs the new Event's exact Timeline");
        function parents() {
            requireNewContainerParent(input,requireRef(input,"event"),"Event");
            requireNewContainerParent(input,requireRef(input,"track"),"GroupTrack");
            sameSelectorObject(track.event,event,"track.event");sameSelectorObject(event.timeline,timeline,"event.timeline");
            sameSelectorObject(timeline.event,event,"timeline.event");exactSelectorMember(event,"groupTracks",track);
        }
        parents();
        var beforeTrack=containerMemberIds(track,"modules"),beforePage=containerMemberIds(timeline,"modules");
        var result=createOwnedSelectorObject(input,"MultiSound",function(){
            parents();requireContainerMembers(track,"modules",beforeTrack);requireContainerMembers(timeline,"modules",beforePage);
            requirePlan(input);
            return track.addSound(timeline,"MultiSound",start,length);
        },function(sound){
            parents();sameSelectorObject(sound.audioTrack,track,"multi.audioTrack");sameSelectorObject(sound.parameter,timeline,"multi.parameter");
            exactSelectorMember(track,"modules",sound);exactSelectorMember(timeline,"modules",sound);
            requireContainerMembers(track,"modules",beforeTrack.concat([String(sound.id).toLowerCase()]));
            requireContainerMembers(timeline,"modules",beforePage.concat([String(sound.id).toLowerCase()]));
            if(sound.owner!==null || sound.scattererOwner!==null || !sound.sounds || sound.sounds.length!==0
                    || !sound.playPercentages || sound.playPercentages.length!==0
                    || sound.start!==start || sound.length!==length)
                throw new BridgeError("E_STUDIO_ERROR","New MultiSound has unexpected membership or position");
        });
        var state=requirePlan(input),multi=resolveLive(result.id,"new MultiSound");
        var modes={start:start,length:length,playlistMode:multi.playlistMode,playbackMode:multi.playbackMode};
        if(typeof modes.playlistMode!=="number" || !isFinite(modes.playlistMode)
                || typeof modes.playbackMode!=="number" || !isFinite(modes.playbackMode))
            throw new BridgeError("E_STUDIO_ERROR","New playlist modes are unreadable");
        containerRemember(state,multi,modes,{audioTrack:containerId(track),parameter:containerId(timeline),owner:null,scattererOwner:null},
            {sounds:containerSetSnapshot(multi,"sounds"),playPercentages:containerSetSnapshot(multi,"playPercentages")});
        containerAddExpectedMember(state,track,"modules",multi);
        containerAddExpectedMember(state,timeline,"modules",multi);
        var eventRow=state.containerExpectations[containerId(event)],timelineRow=state.containerExpectations[containerId(timeline)];
        if(eventRow.links.timeline && eventRow.links.timeline!==containerId(timeline))
            throw new BridgeError("E_AMBIGUOUS","Event Timeline expectation cannot be replaced");
        eventRow.links.timeline=containerId(timeline);timelineRow.links.event=containerId(event);
        return result;
    });
    B.addTimelineProgrammerSound = containerGuarded("addTimelineProgrammerSound", function(input) {
        // Official 2.03 GroupTrack.addSound(parameter, soundType, start, length)
        // with soundType ProgrammerSound. Do not invent placeholder, key, or name.
        requireContainerFields(input,["event","track","startSeconds","lengthSeconds"]);
        var event=requireNewContainerParent(input,requireRef(input,"event"),"Event");
        var track=requireNewContainerParent(input,requireRef(input,"track"),"GroupTrack");
        var start=requireFiniteNumber(input,"startSeconds"),length=requireFiniteNumber(input,"lengthSeconds");
        if(start<0 || length<=0)throw new BridgeError("E_BAD_ARGS","Container start/length must be non-negative/positive");
        var timeline=event.timeline;
        if(!timeline || String(timeline.entity)!=="Timeline" || timeline.isValid!==true)
            throw new BridgeError("E_BAD_ARGS","ProgrammerSound needs the new Event's exact Timeline");
        function parents() {
            requireNewContainerParent(input,requireRef(input,"event"),"Event");
            requireNewContainerParent(input,requireRef(input,"track"),"GroupTrack");
            sameSelectorObject(track.event,event,"track.event");sameSelectorObject(event.timeline,timeline,"event.timeline");
            sameSelectorObject(timeline.event,event,"timeline.event");exactSelectorMember(event,"groupTracks",track);
        }
        parents();
        var beforeTrack=containerMemberIds(track,"modules"),beforePage=containerMemberIds(timeline,"modules");
        var result=createOwnedSelectorObject(input,"ProgrammerSound",function(){
            parents();requireContainerMembers(track,"modules",beforeTrack);requireContainerMembers(timeline,"modules",beforePage);
            requirePlan(input);
            return track.addSound(timeline,"ProgrammerSound",start,length);
        },function(sound){
            parents();sameSelectorObject(sound.audioTrack,track,"programmer.audioTrack");sameSelectorObject(sound.parameter,timeline,"programmer.parameter");
            exactSelectorMember(track,"modules",sound);exactSelectorMember(timeline,"modules",sound);
            requireContainerMembers(track,"modules",beforeTrack.concat([String(sound.id).toLowerCase()]));
            requireContainerMembers(timeline,"modules",beforePage.concat([String(sound.id).toLowerCase()]));
            if(sound.owner!==null || sound.start!==start || sound.length!==length)
                throw new BridgeError("E_STUDIO_ERROR","New ProgrammerSound has unexpected membership or position");
        });
        var state=requirePlan(input),sound=resolveLive(result.id,"new ProgrammerSound");
        containerRemember(state,sound,{start:start,length:length},{audioTrack:containerId(track),parameter:containerId(timeline),owner:null},
            {});
        containerAddExpectedMember(state,track,"modules",sound);
        containerAddExpectedMember(state,timeline,"modules",sound);
        var eventRow=state.containerExpectations[containerId(event)],timelineRow=state.containerExpectations[containerId(timeline)];
        if(eventRow.links.timeline && eventRow.links.timeline!==containerId(timeline))
            throw new BridgeError("E_AMBIGUOUS","Event Timeline expectation cannot be replaced");
        eventRow.links.timeline=containerId(timeline);timelineRow.links.event=containerId(event);
        return result;
    });

    B.addEventPluginEffect = containerGuarded("addEventPluginEffect", function(input) {
        // Official 2.03.14 workspace.createPlugin(identifier) plus staff-documented
        // owner assignment onto masterTrack.mixerGroup.effectChain. addEffect is
        // officially closed to plugin identifiers in 2.03.14. This operation
        // places a plug-in effect only; a plug-in instrument result is refused.
        requireContainerFields(input,["event","pluginIdentifier"]);
        var event=requireNewContainerParent(input,requireRef(input,"event"),"Event");
        var identifier=requireString(input,"pluginIdentifier");
        if(!identifier || /[\/\\\x00-\x1f\x7f]/.test(identifier) || identifier.length>128)
            throw new BridgeError("E_BAD_ARGS","pluginIdentifier must be an FMOD_DSP_DESCRIPTION name");
        function masterChain() {
            var master=event.masterTrack, mixer=master && master.mixerGroup, chain=mixer && mixer.effectChain;
            if(!master || String(master.entity)!=="MasterTrack" || master.isValid!==true)
                throw new BridgeError("E_BAD_ARGS","PluginEffect needs the new Event's MasterTrack");
            if(!mixer || mixer.isValid!==true)
                throw new BridgeError("E_BAD_ARGS","PluginEffect needs the MasterTrack mixerGroup");
            if(!chain || String(chain.entity)!=="MixerBusEffectChain" || chain.isValid!==true)
                throw new BridgeError("E_BAD_ARGS","PluginEffect needs the official MixerBusEffectChain");
            return chain;
        }
        function parents() {
            requireNewContainerParent(input,requireRef(input,"event"),"Event");
            masterChain();
        }
        parents();
        var available;
        try { available = studio.project.findAvailablePlugins(); }
        catch (err) { throw new BridgeError("E_STUDIO_ERROR","findAvailablePlugins failed",{cause:String(err&&err.message||err)}); }
        if(!Array.isArray(available) || available.indexOf(identifier)<0)
            throw new BridgeError("E_BAD_ARGS","pluginIdentifier is not listed by findAvailablePlugins");
        var chain=masterChain(), before=containerMemberIds(chain,"effects");
        var result=createOwnedSelectorObject(input,"PluginEffect",function(){
            parents();requireContainerMembers(chain,"effects",before);requirePlan(input);
            if(typeof studio.project.workspace.createPlugin!=="function")
                throw new BridgeError("E_STUDIO_ERROR","workspace.createPlugin is unavailable");
            var created=studio.project.workspace.createPlugin(identifier);
            if(!created) throw new BridgeError("E_STUDIO_ERROR","workspace.createPlugin returned no object");
            if(String(created.entity)==="PluginSound" || (typeof created.isOfType==="function" && created.isOfType("PluginSound")))
                throw new BridgeError("E_STUDIO_ERROR","createPlugin produced a plug-in instrument; this operation only places plug-in effects");
            created.owner=chain;
            return created;
        },function(effect){
            parents();
            sameSelectorObject(effect.owner,chain,"pluginEffect.owner");
            exactSelectorMember(chain,"effects",effect);
            requireContainerMembers(chain,"effects",before.concat([String(effect.id).toLowerCase()]));
            if(String(effect.entity)!=="PluginEffect")
                throw new BridgeError("E_STUDIO_ERROR","New plug-in is not a PluginEffect");
        });
        var state=requirePlan(input),effect=resolveLive(result.id,"new PluginEffect");
        containerRemember(state,effect,{},{owner:containerId(chain)},{});
        containerAddExpectedMember(state,chain,"effects",effect);
        return result;
    });

    B.addEventBuiltinEffect = containerGuarded("addEventBuiltinEffect", function(input) {
        // Official 2.03.14 MixerBusEffectChain.addEffect(effectDefinition):
        // The factory appends one effect.
        // This operation admits only the official closed type-string allowlist
        // on this plan's new Event masterTrack.mixerGroup.effectChain.
        // Plugin identifiers belong to workspace.createPlugin, not addEffect.
        // EffectPreset, shared MixerEffect, parameter writes, IR paths and
        // insert-at-index are not accepted. Official addEffect text does not
        // name the ToMany or a rollback API; membership/"end of the chain"
        // proof uses the observed ordered effects relationship already used
        // for this chain. Recovery is official project.deleteObject on the
        // returned effect only; unproven restoration stays fail-closed.
        var officialBuiltinEffects = ["ThreeEQEffect","ChannelMixEffect","ChorusEffect","CompressorEffect","ConvolutionReverbEffect","DistortionEffect","DelayEffect","FlangerEffect","GainEffect","LimiterEffect","MultibandEqEffect","PitchShifterEffect","SFXReverbEffect","TransceiverEffect","TremoloEffect","HighpassEffect","HighpassSimpleEffect","LowpassEffect","LowpassSimpleEffect","ParamEqEffect","SpatialiserEffect","ObjectSpatialiserEffect","LoudnessMeter"];
        requireContainerFields(input,["event","effectType"]);
        var event=requireNewContainerParent(input,requireRef(input,"event"),"Event");
        var effectType=requireString(input,"effectType");
        if(officialBuiltinEffects.indexOf(effectType)<0)
            throw new BridgeError("E_BAD_ARGS","effectType must be an official 2.03.14 MixerBusEffectChain.addEffect string");
        function masterChain() {
            var master=event.masterTrack, mixer=master && master.mixerGroup, chain=mixer && mixer.effectChain;
            if(!master || String(master.entity)!=="MasterTrack" || master.isValid!==true)
                throw new BridgeError("E_BAD_ARGS","builtin effect needs the new Event's MasterTrack");
            if(!mixer || mixer.isValid!==true)
                throw new BridgeError("E_BAD_ARGS","builtin effect needs the MasterTrack mixerGroup");
            if(!chain || String(chain.entity)!=="MixerBusEffectChain" || chain.isValid!==true)
                throw new BridgeError("E_STUDIO_ERROR","builtin effect needs the official MixerBusEffectChain");
            return chain;
        }
        function parents() {
            requireNewContainerParent(input,requireRef(input,"event"),"Event");
            masterChain();
        }
        parents();
        var chain=masterChain();
        var relation=chain.relationships && chain.relationships.effects;
        if(!relation || relation.cardinality!=="ToMany" || relation.isOrdered!==true)
            throw new BridgeError("E_STUDIO_ERROR","official addEffect end-of-chain order cannot be proved");
        function orderedEffectIds(parent) {
            var values=parent.effects,ids=[];
            if(!values || typeof values.length!=="number" || values.length<0 || values.length>10000 || Math.floor(values.length)!==values.length)
                throw new BridgeError("E_STUDIO_ERROR","effect chain membership is unreadable");
            for(var i=0;i<values.length;i++) {
                var obj=values[i],id=obj && String(obj.id).toLowerCase();
                if(!obj || obj.isValid!==true || !GUID_RE.test(id))
                    throw new BridgeError("E_STUDIO_ERROR","effect chain membership has an invalid identity");
                ids.push(id);
            }
            return ids;
        }
        var before=containerMemberIds(chain,"effects"), beforeOrder=orderedEffectIds(chain);
        var result=createOwnedSelectorObject(input,effectType,function(){
            parents();requireContainerMembers(chain,"effects",before);requirePlan(input);
            if(JSON.stringify(orderedEffectIds(chain))!==JSON.stringify(beforeOrder))
                throw new BridgeError("E_AMBIGUOUS","effect chain order changed before addEffect");
            if(typeof chain.addEffect!=="function")
                throw new BridgeError("E_STUDIO_ERROR","MixerBusEffectChain.addEffect is unavailable");
            var created=chain.addEffect(effectType);
            if(!created) throw new BridgeError("E_STUDIO_ERROR","MixerBusEffectChain.addEffect returned no object");
            if(String(created.entity)==="PluginEffect" || String(created.entity)==="PluginSound" ||
                    (typeof created.isOfType==="function" && (created.isOfType("PluginEffect") || created.isOfType("PluginSound"))))
                throw new BridgeError("E_STUDIO_ERROR","addEffect produced a plug-in object; this operation only places official builtin effects");
            return created;
        },function(effect){
            parents();
            if(String(effect.entity)!==effectType)
                throw new BridgeError("E_STUDIO_ERROR","New effect is not the requested official builtin type");
            if(typeof effect.isOfExactType==="function" && effect.isOfExactType(effectType)!==true)
                throw new BridgeError("E_STUDIO_ERROR","New effect failed official isOfExactType for the requested type");
            exactSelectorMember(chain,"effects",effect);
            var afterOrder=orderedEffectIds(chain);
            if(afterOrder.length!==beforeOrder.length+1)
                throw new BridgeError("E_STUDIO_ERROR","addEffect did not add exactly one effect to the chain");
            for(var oi=0;oi<beforeOrder.length;oi++) {
                if(afterOrder[oi]!==beforeOrder[oi])
                    throw new BridgeError("E_STUDIO_ERROR","addEffect changed prior official chain order");
            }
            if(afterOrder[afterOrder.length-1]!==String(effect.id).toLowerCase())
                throw new BridgeError("E_STUDIO_ERROR","official addEffect result is not at the end of the chain");
            requireContainerMembers(chain,"effects",before.concat([String(effect.id).toLowerCase()]));
            if(effect.owner!==undefined && effect.owner!==null)
                sameSelectorObject(effect.owner,chain,"builtinEffect.owner");
        });
        var state=requirePlan(input),effect=resolveLive(result.id,"new builtin effect");
        containerRemember(state,effect,{},{},{});
        containerAddExpectedMember(state,chain,"effects",effect);
        return result;
    });

    B.addEventReturnTrack = containerGuarded("addEventReturnTrack", function(input) {
        // Official 2.03.14 Event.addReturnTrack(name):
        // The factory creates and names an event return track.
        // Official Examples persist Event.returnTracks -> ReturnTrack.mixerReturn
        // -> EventMixerReturn, with the name on EventMixerReturn. This path
        // requires that observed pair after the official factory returns. It
        // does not invent project-level MixerReturn, MixerSend, or Wwise Aux.
        // Recovery is official project.deleteObject on the returned ReturnTrack;
        // if the observed EventMixerReturn is not proved gone, abort stays
        // fail-closed. Optional mixer children are not invented as required.
        requireContainerFields(input,["event","name"]);
        var event=requireNewContainerParent(input,requireRef(input,"event"),"Event");
        var name=requireName(input,"name");
        function parents() {
            requireNewContainerParent(input,requireRef(input,"event"),"Event");
        }
        parents();
        var relation=event.relationships && event.relationships.returnTracks;
        if(!relation || relation.cardinality!=="ToMany" || typeof relation.isOrdered!=="boolean")
            throw new BridgeError("E_STUDIO_ERROR","official addReturnTrack Event.returnTracks membership cannot be proved");
        var before=containerMemberIds(event,"returnTracks");
        var result=createOwnedSelectorObject(input,"ReturnTrack",function(){
            parents();requireContainerMembers(event,"returnTracks",before);requirePlan(input);
            if(typeof event.addReturnTrack!=="function")
                throw new BridgeError("E_STUDIO_ERROR","Event.addReturnTrack is unavailable");
            var created=event.addReturnTrack(name);
            if(!created) throw new BridgeError("E_STUDIO_ERROR","Event.addReturnTrack returned no object");
            return created;
        },function(track){
            parents();
            if(String(track.entity)!=="ReturnTrack")
                throw new BridgeError("E_STUDIO_ERROR","New object is not a ReturnTrack");
            if(typeof track.isOfExactType==="function" && track.isOfExactType("ReturnTrack")!==true)
                throw new BridgeError("E_STUDIO_ERROR","New ReturnTrack failed official isOfExactType");
            exactSelectorMember(event,"returnTracks",track);
            requireContainerMembers(event,"returnTracks",before.concat([String(track.id).toLowerCase()]));
            if(track.event!==undefined && track.event!==null)
                sameSelectorObject(track.event,event,"ReturnTrack.event");
            var mixer=trackReturnMixer(track);
            if(mixer.name!==name)
                throw new BridgeError("E_STUDIO_ERROR","EventMixerReturn name does not match the official addReturnTrack argument");
        });
        var state=requirePlan(input),track=resolveLive(result.id,"new return track");
        var mixer=rememberReturnTrackGuard(input,track,event,name);
        var trackLinks={mixerReturn:containerId(mixer)};
        if(track.event!==undefined && track.event!==null)trackLinks.event=containerId(track.event);
        containerRemember(state,track,{},trackLinks,{});
        containerRemember(state,mixer,{name:name},{},{});
        containerAddExpectedMember(state,event,"returnTracks",track);
        return result;
    });

    function officialTimelinePosition(input, field) {
        var value=input[field];
        if(typeof value!=="number" || !isFinite(value) || value<0)
            throw new BridgeError("E_BAD_ARGS", field+" must be a finite official numerical position of at least 0");
        return value;
    }
    function officialRegionLength(input, field) {
        var value=input[field];
        if(typeof value!=="number" || !isFinite(value) || value<=0)
            throw new BridgeError("E_BAD_ARGS", field+" must be a finite official positive numerical length");
        return value;
    }
    function officialLoopMode(input) {
        var value=input.loopMode, mode=studio.project && studio.project.regionLoopMode;
        if(value===undefined || value===null) {
            if(mode && typeof mode.Looping==="number") return mode.Looping;
            return 1;
        }
        if(mode) {
            if(value===mode.None || value===mode.Looping || value===mode.Magnet) return value;
            if(value==="None") return mode.None;
            if(value==="Looping") return mode.Looping;
            if(value==="Magnet") return mode.Magnet;
        }
        if(value===0 || value===1 || value===2) return value;
        if(value==="None") return 0;
        if(value==="Looping") return 1;
        if(value==="Magnet") return 2;
        throw new BridgeError("E_BAD_ARGS","loopMode must be official project.regionLoopMode None, Looping, or Magnet");
    }
    function markerHostAllowed(state,event) {
        if(!event || event.entity!=="Event" || event.isValid!==true)return false;
        if(wasCreated(state,event))return true;
        var scope=state.authorizationScope, id=String(event.id);
        return GUID_RE.test(id) && scope && scope.existing_objects.some(function(row){
            return row.ref===id && scopeMatches(state,row.ref,event);
        }) && scope.create_under.some(function(row){
            return row.ref===id && row.types.indexOf("MarkerTrack")!==-1;
        });
    }
    function requireMarkerHost(input) {
        var ref=requireRef(input,"event"), event=writeGuard(ref,"marker host"), state=requirePlan(input);
        if(!markerHostAllowed(state,event) || (!wasCreated(state,event) && ref!==String(event.id)))
            throw new BridgeError("E_TARGET_NOT_DECLARED","Unauthorized marker host");
        return event;
    }
    function requireMarkerParents(input) {
        var track=requireNewContainerParent(input,requireRef(input,"track"),"MarkerTrack");
        var event=track.event;
        if(!markerHostAllowed(requirePlan(input),event))
            throw new BridgeError("E_TARGET_NOT_DECLARED","MarkerTrack is not on an authorized Event");
        var timeline=event.timeline;
        if(!timeline || String(timeline.entity)!=="Timeline" || timeline.isValid!==true)
            throw new BridgeError("E_STUDIO_ERROR","marker needs the new Event Timeline");
        var relation=event.relationships && event.relationships.markerTracks;
        var markerRelation=timeline.relationships && timeline.relationships.markers;
        if(!relation || relation.cardinality!=="ToMany" || typeof relation.isOrdered!=="boolean")
            throw new BridgeError("E_STUDIO_ERROR","Event.markerTracks membership cannot be proved");
        if(!markerRelation || markerRelation.cardinality!=="ToMany" || typeof markerRelation.isOrdered!=="boolean")
            throw new BridgeError("E_STUDIO_ERROR","Timeline.markers membership cannot be proved");
        exactSelectorMember(event,"markerTracks",track);
        return {track:track,event:event,timeline:timeline};
    }
    function verifyCreatedMarker(input,entity,marker,parents,beforeMarkers) {
        if(String(marker.entity)!==entity)
            throw new BridgeError("E_STUDIO_ERROR","New object is not a "+entity);
        if(typeof marker.isOfExactType==="function" && marker.isOfExactType(entity)!==true)
            throw new BridgeError("E_STUDIO_ERROR","New "+entity+" failed official isOfExactType");
        exactSelectorMember(parents.timeline,"markers",marker);
        requireContainerMembers(parents.timeline,"markers",beforeMarkers.concat([String(marker.id).toLowerCase()]));
        sameSelectorObject(marker.markerTrack,parents.track,entity+".markerTrack");
        sameSelectorObject(marker.timeline,parents.timeline,entity+".timeline");
        var relation=marker.relationships && marker.relationships.markerTrack;
        var rows=relation && relation.destinations;
        if(!relation || relation.cardinality!=="ToOne" || !rows || rows.length!==1)
            throw new BridgeError("E_STUDIO_ERROR",entity+" markerTrack relationship is not uniquely readable");
        sameSelectorObject(rows[0],parents.track,entity+".markerTrack.destinations");
        var timelineRel=marker.relationships && marker.relationships.timeline;
        var timelineRows=timelineRel && timelineRel.destinations;
        if(!timelineRel || timelineRel.cardinality!=="ToOne" || !timelineRows || timelineRows.length!==1)
            throw new BridgeError("E_STUDIO_ERROR",entity+" timeline relationship is not uniquely readable");
        sameSelectorObject(timelineRows[0],parents.timeline,entity+".timeline.destinations");
        refuseUnexpectedMarkerCompanions(marker,entity);
    }
    function officialAllowedMarkerRelationships(entity) {
        var allowed={markerTrack:true,timeline:true};
        if(entity==="TransitionMarker" || entity==="TransitionRegion") allowed.destination=true;
        return allowed;
    }
    function refuseUnexpectedMarkerCompanions(marker,entity) {
        // Official addRegion/addNamedMarker/addSustainPoint/addTransition*
        // document only the factory object plus markerTrack and timeline
        // membership. Observed Examples may later gain triggerConditions,
        // quantizationInterval, or destination, but those are not proved
        // addRegion/addSustainPoint side effects and must not be adopted.
        // Empty ToMany rows are allowed; any live unexpected destination
        // refuses closed so Event cascade never owns an unreceipted child.
        var allowed=officialAllowedMarkerRelationships(entity);
        var rels=marker.relationships;
        if(!rels || typeof rels!=="object")
            throw new BridgeError("E_STUDIO_ERROR",entity+" relationships are unreadable");
        var keys=Object.getOwnPropertyNames(rels);
        for(var i=0;i<keys.length;i++) {
            var key=keys[i],rel=rels[key];
            if(!rel)
                throw new BridgeError("E_AMBIGUOUS",entity+" relationship is unreadable: "+key);
            if(allowed[key])continue;
            var dests=rel.destinations;
            if(dests===undefined || dests===null)continue;
            if(Object.prototype.toString.call(dests)!=="[object Array]" || dests.length>10000)
                throw new BridgeError("E_AMBIGUOUS",entity+" relationship destinations are unreadable: "+key);
            if(dests.length===0)continue;
            throw new BridgeError("E_AMBIGUOUS",entity+" has unexpected implicit relationship: "+key);
        }
        var extras=["triggerConditions","automators","modulators","transitionTimeline","conditions"];
        for(var j=0;j<extras.length;j++) {
            var field=extras[j];
            if(allowed[field])continue;
            var value=marker[field];
            if(value===undefined || value===null)continue;
            if(Object.prototype.toString.call(value)==="[object Array]") {
                if(value.length===0)continue;
                if(value.length>10000)
                    throw new BridgeError("E_AMBIGUOUS",entity+" companion list is unreadable: "+field);
                throw new BridgeError("E_AMBIGUOUS",entity+" has unexpected implicit relationship: "+field);
            }
            if(typeof value==="object" && value.id)
                throw new BridgeError("E_AMBIGUOUS",entity+" has unexpected implicit relationship: "+field);
        }
    }
    function rememberMarker(state,parents,marker,properties,links) {
        containerRemember(state,marker,properties,Object.assign({
            markerTrack:containerId(parents.track),timeline:containerId(parents.timeline)
        },links||{}),{});
        containerAddExpectedMember(state,parents.timeline,"markers",marker);
        var owner=parents.track && parents.track.event;
        if(owner && owner.entity==="Event" && owner.isValid===true)
            noteOfficialDefaultMarkerTrackIfAbsent(state,String(owner.id));
    }
    function requireTransitionDestination(input,parents) {
        var dest=resolveLive(requireRef(input,"destination"),"transition destination");
        if(String(dest.entity)!=="NamedMarker" && String(dest.entity)!=="LoopRegion")
            throw new BridgeError("E_BAD_ARGS","transition destination must be a NamedMarker or LoopRegion");
        if(!wasCreated(requirePlan(input),dest))
            throw new BridgeError("E_TARGET_NOT_DECLARED","transition destination must be this plan's new NamedMarker or LoopRegion");
        sameSelectorObject(dest.timeline,parents.timeline,"destination.timeline");
        return dest;
    }
    function verifyOwnedMarkerTrackCascade(input,state,track) {
        var event=track.event;
        if(!event || String(event.entity)!=="Event" || event.isValid!==true)
            throw new BridgeError("E_AMBIGUOUS","Owned MarkerTrack parent Event is unproved");
        exactOwnedSelectorMember(event,"markerTracks",track,state);
        var timeline=event.timeline;
        if(!timeline || String(timeline.entity)!=="Timeline" || timeline.isValid!==true)
            throw new BridgeError("E_AMBIGUOUS","Owned MarkerTrack Timeline is unproved");
        var members=timeline.markers || [];
        if(typeof members.length!=="number" || members.length>10000)
            throw new BridgeError("E_AMBIGUOUS","Owned MarkerTrack timeline markers are unreadable");
        for(var i=0;i<members.length;i++) {
            var child=members[i];
            if(!child || child.markerTrack!==track) continue;
            if(child.isValid!==false || !state.confirmedCreatedDeletions || state.confirmedCreatedDeletions[child.id]!==true)
                throw new BridgeError("E_AMBIGUOUS","Owned MarkerTrack still has live markers; clean children explicitly first");
        }
        requirePlan(input);
    }


    B.addEventMarkerTrack = containerGuarded("addEventMarkerTrack", function(input) {
        // Official 2.03.14 Event.addMarkerTrack(): "Adds a marker track to the event."
        // "Returns the newly created model.MarkerTrack."
        requireContainerFields(input,["event"]);
        var event=requireMarkerHost(input);
        function parents(){sameSelectorObject(requireMarkerHost(input),event,"marker host");}
        parents();
        var relation=event.relationships && event.relationships.markerTracks;
        if(!relation || relation.cardinality!=="ToMany" || typeof relation.isOrdered!=="boolean")
            throw new BridgeError("E_STUDIO_ERROR","official addMarkerTrack Event.markerTracks membership cannot be proved");
        var before=containerMemberIds(event,"markerTracks");
        var result=createOwnedSelectorObject(input,"MarkerTrack",function(){
            parents();requireContainerMembers(event,"markerTracks",before);requirePlan(input);
            if(typeof event.addMarkerTrack!=="function")
                throw new BridgeError("E_STUDIO_ERROR","Event.addMarkerTrack is unavailable");
            var created=event.addMarkerTrack();
            if(!created) throw new BridgeError("E_STUDIO_ERROR","Event.addMarkerTrack returned no object");
            return created;
        },function(track){
            parents();
            if(String(track.entity)!=="MarkerTrack")
                throw new BridgeError("E_STUDIO_ERROR","New object is not a MarkerTrack");
            exactSelectorMember(event,"markerTracks",track);
            requireContainerMembers(event,"markerTracks",before.concat([String(track.id).toLowerCase()]));
            if(track.event!==undefined && track.event!==null)
                sameSelectorObject(track.event,event,"MarkerTrack.event");
        });
        var state=requirePlan(input),track=resolveLive(result.id,"new marker track");
        var links={};
        if(track.event!==undefined && track.event!==null)links.event=containerId(track.event);
        containerRemember(state,track,{},links,{});
        containerAddExpectedMember(state,event,"markerTracks",track);
        noteOfficialDefaultMarkerTrackIfAbsent(state,String(event.id));
        return result;
    });

    B.addNamedMarker = containerGuarded("addNamedMarker", function(input) {
        // Official 2.03.14 MarkerTrack.addNamedMarker(name, position)
        requireContainerFields(input,["track","name","position"]);
        var name=requireName(input,"name"), position=officialTimelinePosition(input,"position");
        var parents=requireMarkerParents(input), before=containerMemberIds(parents.timeline,"markers");
        var result=createOwnedSelectorObject(input,"NamedMarker",function(){
            requireMarkerParents(input);requireContainerMembers(parents.timeline,"markers",before);requirePlan(input);
            if(typeof parents.track.addNamedMarker!=="function")
                throw new BridgeError("E_STUDIO_ERROR","MarkerTrack.addNamedMarker is unavailable");
            var created=parents.track.addNamedMarker(name, position);
            if(!created) throw new BridgeError("E_STUDIO_ERROR","MarkerTrack.addNamedMarker returned no object");
            return created;
        },function(marker){
            var current=requireMarkerParents(input);
            verifyCreatedMarker(input,"NamedMarker",marker,current,before);
            if(marker.name!==name) throw new BridgeError("E_STUDIO_ERROR","NamedMarker name does not match the official argument");
            if(marker.position!==position) throw new BridgeError("E_STUDIO_ERROR","NamedMarker position does not match the official argument");
        });
        var state=requirePlan(input),marker=resolveLive(result.id,"new NamedMarker");
        rememberMarker(state,parents,marker,{name:name,position:position},{});
        return result;
    });

    B.addLoopRegion = containerGuarded("addLoopRegion", function(input) {
        // Official 2.03.14 MarkerTrack.addRegion(position, length, name, loopMode)
        // Official default loopMode is project.regionLoopMode.Looping if undefined.
        requireExactFields(input,["track","name","position","length","loopMode"],"container creation");
        var name=requireName(input,"name"), position=officialTimelinePosition(input,"position");
        var length=officialRegionLength(input,"length"), loopMode=officialLoopMode(input);
        var parents=requireMarkerParents(input), before=containerMemberIds(parents.timeline,"markers");
        var result=createOwnedSelectorObject(input,"LoopRegion",function(){
            requireMarkerParents(input);requireContainerMembers(parents.timeline,"markers",before);requirePlan(input);
            var liveTrack=studio.project.lookup(String(parents.track.id));
            if(!liveTrack || liveTrack.isValid!==true || String(liveTrack.entity)!=="MarkerTrack")
                throw new BridgeError("E_STUDIO_ERROR","MarkerTrack lookup failed before addRegion");
            sameSelectorObject(liveTrack,parents.track,"lookup MarkerTrack");
            if(typeof liveTrack.addRegion!=="function")
                throw new BridgeError("E_STUDIO_ERROR","MarkerTrack.addRegion is unavailable");
            var created=input.loopMode===undefined || input.loopMode===null
                ? liveTrack.addRegion(position, length, name)
                : liveTrack.addRegion(position, length, name, loopMode);
            if(!created) throw new BridgeError("E_STUDIO_ERROR","MarkerTrack.addRegion returned no object");
            return created;
        },function(marker){
            var current=requireMarkerParents(input);
            verifyCreatedMarker(input,"LoopRegion",marker,current,before);
            if(marker.name!==name) throw new BridgeError("E_STUDIO_ERROR","LoopRegion name does not match the official argument");
            if(marker.position!==position) throw new BridgeError("E_STUDIO_ERROR","LoopRegion position does not match the official argument");
            if(marker.length!==length) throw new BridgeError("E_STUDIO_ERROR","LoopRegion length does not match the official argument");
            if(marker.loopMode!==undefined && marker.loopMode!==null && marker.loopMode!==loopMode)
                throw new BridgeError("E_STUDIO_ERROR","LoopRegion loopMode does not match official project.regionLoopMode");
        });
        var state=requirePlan(input),marker=resolveLive(result.id,"new LoopRegion");
        var loopProps={name:name,position:position,length:length};
        if(marker.loopMode!==undefined && marker.loopMode!==null) loopProps.loopMode=marker.loopMode;
        rememberMarker(state,parents,marker,loopProps,{});
        return result;
    });

    B.noteThisPlanOfficialLoopRegion = guarded("noteThisPlanOfficialLoopRegion", function(input) {
        // Journal a LoopRegion already created by official MarkerTrack.addRegion
        // on this plan's MarkerTrack. Does not create a second object.
        requireExactFields(input,["track","loopRegion"],"container creation");
        var state=requirePlan(input);
        var parents=requireMarkerParents(input);
        var loop=resolveLive(requireRef(input,"loopRegion"),"loopRegion");
        if(String(loop.entity)!=="LoopRegion" || loop.isValid!==true)
            throw new BridgeError("E_BAD_ARGS","loopRegion must be a live LoopRegion");
        sameSelectorObject(loop.markerTrack,parents.track,"loopRegion.markerTrack");
        exactSelectorMember(parents.timeline,"markers",loop);
        if(wasCreated(state,loop)) {
            var existing=null;
            for(var i=0;i<state.created.length;i++)
                if(state.created[i].id===String(loop.id)) existing=state.created[i];
            if(!existing || existing.entity!=="LoopRegion")
                throw new BridgeError("E_AMBIGUOUS","loopRegion is already declared as a different entity");
            return existing;
        }
        var record=recordCreated(loop,input);
        var loopProps={};
        if(loop.name!==undefined && loop.name!==null) loopProps.name=loop.name;
        if(typeof loop.position==="number") loopProps.position=loop.position;
        if(typeof loop.length==="number") loopProps.length=loop.length;
        if(loop.loopMode!==undefined && loop.loopMode!==null) loopProps.loopMode=loop.loopMode;
        rememberMarker(state,parents,loop,loopProps,{});
        var attachmentEvent=resolveThisPlanEventForAttachmentCensus(input,state,loop);
        var attachmentReceipt=attachmentEvent?state.eventFactorySideEffects[String(attachmentEvent.id)]:null;
        if(!attachmentEvent || !attachmentReceipt)
            throw new BridgeError("E_AMBIGUOUS","official LoopRegion journal lacks this-plan Event attachment census");
        captureThisPlanEventOwnedPlanDelta(input,attachmentEvent,attachmentReceipt,record);
        var added=record.attachmentSideEffects||[], saw=false;
        for(var ai=0;ai<added.length;ai++)
            if(String(added[ai].id).toLowerCase()===String(loop.id).toLowerCase() && added[ai].entity==="LoopRegion")
                saw=true;
        if(!saw)
            throw new BridgeError("E_AMBIGUOUS","official LoopRegion journal did not observe the LoopRegion in the Event attachment delta");
        if(!wasCreated(requirePlan(input),loop))
            throw new BridgeError("E_AMBIGUOUS","LoopRegion was not declared after journal");
        return record;
    });

    B.addSustainPoint = containerGuarded("addSustainPoint", function(input) {
        // Official 2.03.14 MarkerTrack.addSustainPoint(position)
        requireContainerFields(input,["track","position"]);
        var position=officialTimelinePosition(input,"position");
        var parents=requireMarkerParents(input), before=containerMemberIds(parents.timeline,"markers");
        var result=createOwnedSelectorObject(input,"SustainPoint",function(){
            requireMarkerParents(input);requireContainerMembers(parents.timeline,"markers",before);requirePlan(input);
            if(typeof parents.track.addSustainPoint!=="function")
                throw new BridgeError("E_STUDIO_ERROR","MarkerTrack.addSustainPoint is unavailable");
            var created=parents.track.addSustainPoint(position);
            if(!created) throw new BridgeError("E_STUDIO_ERROR","MarkerTrack.addSustainPoint returned no object");
            return created;
        },function(marker){
            var current=requireMarkerParents(input);
            verifyCreatedMarker(input,"SustainPoint",marker,current,before);
            if(marker.position!==position) throw new BridgeError("E_STUDIO_ERROR","SustainPoint position does not match the official argument");
        });
        var state=requirePlan(input),marker=resolveLive(result.id,"new SustainPoint");
        rememberMarker(state,parents,marker,{position:position},{});
        return result;
    });

    B.addTransitionMarker = containerGuarded("addTransitionMarker", function(input) {
        // Official 2.03.14 MarkerTrack.addTransitionMarker(position, destination)
        requireContainerFields(input,["track","position","destination"]);
        var position=officialTimelinePosition(input,"position");
        var parents=requireMarkerParents(input), dest=requireTransitionDestination(input,parents);
        var before=containerMemberIds(parents.timeline,"markers");
        var result=createOwnedSelectorObject(input,"TransitionMarker",function(){
            requireMarkerParents(input);requireTransitionDestination(input,parents);
            requireContainerMembers(parents.timeline,"markers",before);requirePlan(input);
            if(typeof parents.track.addTransitionMarker!=="function")
                throw new BridgeError("E_STUDIO_ERROR","MarkerTrack.addTransitionMarker is unavailable");
            var created=parents.track.addTransitionMarker(position, dest);
            if(!created) throw new BridgeError("E_STUDIO_ERROR","MarkerTrack.addTransitionMarker returned no object");
            return created;
        },function(marker){
            var current=requireMarkerParents(input), liveDest=requireTransitionDestination(input,current);
            verifyCreatedMarker(input,"TransitionMarker",marker,current,before);
            if(marker.position!==position) throw new BridgeError("E_STUDIO_ERROR","TransitionMarker position does not match the official argument");
            sameSelectorObject(marker.destination,liveDest,"TransitionMarker.destination");
            var relation=marker.relationships && marker.relationships.destination, rows=relation && relation.destinations;
            if(!relation || relation.cardinality!=="ToOne" || !rows || rows.length!==1)
                throw new BridgeError("E_STUDIO_ERROR","TransitionMarker destination relationship is not uniquely readable");
            sameSelectorObject(rows[0],liveDest,"TransitionMarker.destination.destinations");
        });
        var state=requirePlan(input),marker=resolveLive(result.id,"new TransitionMarker");
        rememberMarker(state,parents,marker,{position:position},{destination:containerId(dest)});
        return result;
    });

    B.addTransitionRegion = containerGuarded("addTransitionRegion", function(input) {
        // Official 2.03.14 MarkerTrack.addTransitionRegion(position, length, destination)
        requireContainerFields(input,["track","position","length","destination"]);
        var position=officialTimelinePosition(input,"position"), length=officialRegionLength(input,"length");
        var parents=requireMarkerParents(input), dest=requireTransitionDestination(input,parents);
        var before=containerMemberIds(parents.timeline,"markers");
        var result=createOwnedSelectorObject(input,"TransitionRegion",function(){
            requireMarkerParents(input);requireTransitionDestination(input,parents);
            requireContainerMembers(parents.timeline,"markers",before);requirePlan(input);
            if(typeof parents.track.addTransitionRegion!=="function")
                throw new BridgeError("E_STUDIO_ERROR","MarkerTrack.addTransitionRegion is unavailable");
            var created=parents.track.addTransitionRegion(position, length, dest);
            if(!created) throw new BridgeError("E_STUDIO_ERROR","MarkerTrack.addTransitionRegion returned no object");
            return created;
        },function(marker){
            var current=requireMarkerParents(input), liveDest=requireTransitionDestination(input,current);
            verifyCreatedMarker(input,"TransitionRegion",marker,current,before);
            if(marker.position!==position) throw new BridgeError("E_STUDIO_ERROR","TransitionRegion position does not match the official argument");
            if(marker.length!==length) throw new BridgeError("E_STUDIO_ERROR","TransitionRegion length does not match the official argument");
            sameSelectorObject(marker.destination,liveDest,"TransitionRegion.destination");
            var relation=marker.relationships && marker.relationships.destination, rows=relation && relation.destinations;
            if(!relation || relation.cardinality!=="ToOne" || !rows || rows.length!==1)
                throw new BridgeError("E_STUDIO_ERROR","TransitionRegion destination relationship is not uniquely readable");
            sameSelectorObject(rows[0],liveDest,"TransitionRegion.destination.destinations");
        });
        var state=requirePlan(input),marker=resolveLive(result.id,"new TransitionRegion");
        rememberMarker(state,parents,marker,{position:position,length:length},{destination:containerId(dest)});
        return result;
    });

    B.addProjectTag = containerGuarded("addProjectTag", function(input) {
        // Official 2.03.14 workspace.addTag(name):
        // The factory can return an existing tag.
        // This public path creates a new project-level Tag only. An existing
        // same-name tag is refused rather than adopted. Official scripting
        // documents no Event/Snapshot binding, so none is performed.
        requireContainerFields(input,["name","workspace","expectedNamespaceSha256"]);
        var name=requireName(input,"name");
        var expected=requireString(input,"expectedNamespaceSha256");
        if(!/^[0-9a-f]{64}$/.test(expected))
            throw new BridgeError("E_BAD_ARGS","expectedNamespaceSha256 must be a 64-character SHA-256 digest");
        var workspace=resolveLive(requireRef(input,"workspace"),"workspace");
        if(String(workspace.id).toLowerCase()!==String(studio.project.workspace.id).toLowerCase()
                || workspace.isValid!==true)
            throw new BridgeError("E_TARGET_NOT_DECLARED","project tag workspace must be the bound project workspace");
        function tagCensus() {
            var model=studio.project.model && studio.project.model.Tag;
            if(!model || typeof model.findInstances!=="function")
                throw new BridgeError("E_STUDIO_ERROR","official project.model.Tag.findInstances is unavailable");
            var objects=model.findInstances({includeDerivedTypes:false}), tags=[], seen={};
            if(!objects || typeof objects.length!=="number" || objects.length<0 || objects.length>10000 || Math.floor(objects.length)!==objects.length)
                throw new BridgeError("E_STUDIO_ERROR","Tag namespace census is unreadable");
            for(var i=0;i<objects.length;i++) {
                var obj=objects[i];
                if(!obj || obj.isValid!==true) continue;
                if(String(obj.entity)!=="Tag" || typeof obj.name!=="string" || !obj.name || !GUID_RE.test(String(obj.id)))
                    throw new BridgeError("E_STUDIO_ERROR","Tag namespace census has an invalid live Tag");
                var id=String(obj.id).toLowerCase();
                if(seen[id]) throw new BridgeError("E_STUDIO_ERROR","Tag namespace census has a duplicate identity");
                seen[id]=true;
                tags.push({id:id,entity:"Tag",name:obj.name,isValid:true});
            }
            tags.sort(function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;});
            return tags;
        }
        function sameCensus(a,b){return JSON.stringify(a)===JSON.stringify(b);}
        var first=tagCensus(), second=tagCensus();
        if(!sameCensus(first,second))
            throw new BridgeError("E_AMBIGUOUS","Tag namespace changed during double-pass identity read");
        for(var ei=0;ei<first.length;ei++) {
            if(first[ei].name===name)
                throw new BridgeError("E_AMBIGUOUS","Official addTag would return the existing same-name tag; this path does not adopt pre-existing tags");
        }
        var beforeIds=first.map(function(row){return row.id;});
        var result=createOwnedSelectorObject(input,"Tag",function(){
            requirePlan(input);
            if(!sameCensus(tagCensus(),first))
                throw new BridgeError("E_AMBIGUOUS","Tag namespace changed before addTag");
            if(typeof studio.project.workspace.addTag!=="function")
                throw new BridgeError("E_STUDIO_ERROR","workspace.addTag is unavailable");
            var created=studio.project.workspace.addTag(name);
            if(!created) throw new BridgeError("E_STUDIO_ERROR","workspace.addTag returned no object");
            return created;
        },function(tag){
            if(String(tag.entity)!=="Tag")
                throw new BridgeError("E_STUDIO_ERROR","official addTag result is not a Tag ManagedObject");
            if(typeof tag.isOfExactType==="function" && tag.isOfExactType("Tag")!==true)
                throw new BridgeError("E_STUDIO_ERROR","official addTag result failed isOfExactType(Tag)");
            if(tag.name!==name)
                throw new BridgeError("E_STUDIO_ERROR","official addTag result name differs from the requested name");
            if(beforeIds.indexOf(String(tag.id).toLowerCase())>=0)
                throw new BridgeError("E_AMBIGUOUS","workspace.addTag returned a pre-existing tag");
            var after=tagCensus();
            if(after.length!==first.length+1)
                throw new BridgeError("E_STUDIO_ERROR","addTag did not add exactly one live Tag");
            var afterIds=after.map(function(row){return row.id;});
            if(afterIds.indexOf(String(tag.id).toLowerCase())<0)
                throw new BridgeError("E_STUDIO_ERROR","official addTag result is missing from the Tag census");
            for(var bi=0;bi<first.length;bi++) {
                var prior=null;
                for(var ai=0;ai<after.length;ai++) if(after[ai].id===first[bi].id) prior=after[ai];
                if(!prior || prior.name!==first[bi].name)
                    throw new BridgeError("E_STUDIO_ERROR","addTag changed an existing Tag identity or name");
            }
        });
        var state=requirePlan(input), tag=resolveLive(result.id,"new Tag");
        containerRemember(state,tag,{name:name},{},{});
        // The reviewed digest is required on the wire; Python applies the SHA-256
        // CAS against official inspectTagNamespace. The Bridge independently
        // double-passes the official live census equality above.
        if(expected && expected.length!==64)
            throw new BridgeError("E_BAD_ARGS","expectedNamespaceSha256 must remain the reviewed digest");
        return result;
    });


    // Fixed construction primitive. Public MCP Apply remains gated until Test
    // qualification; the separate canary uses the full Python Token pipeline.
    // Edges run strictly from earlier to later newly created Events: no cycles,
    // existing target edits, inferred routing or reparenting are permitted.
    function newEventReferenceOrder(state,source,target) {
        var sourceIndex=-1,targetIndex=-1;
        for(var i=0;i<state.created.length;i++) {
            var row=state.created[i];
            if(row.entity!=="Event")continue;
            if(row.id===String(source.id))sourceIndex=i;
            if(row.id===String(target.id))targetIndex=i;
        }
        if(sourceIndex<0 || targetIndex<=sourceIndex)
            throw new BridgeError("E_TARGET_NOT_DECLARED","Event reference must point to a later Event created by this plan");
    }
    function verifyNewEventReferenceClosure(input,state,candidate) {
        for(var i=0;i<state.created.length;i++) {
            if(state.created[i].entity!=="Event")continue;
            var event=resolveLive(state.created[i].id,"new reference Event");
            var ids=containerMemberIds(event,"references");
            for(var ri=0;ri<ids.length;ri++) {
                var sound=resolveLive(ids[ri],"new Event incoming reference");
                if(sound.entity!=="EventSound" || (!wasCreated(state,sound)
                        && (!candidate || containerId(sound)!==containerId(candidate))))
                    throw new BridgeError("E_TARGET_NOT_DECLARED","New Event has an unowned or unsupported incoming reference");
                var track=sound.audioTrack,owner=track && track.event;
                if(!track || track.entity!=="GroupTrack" || !wasCreated(state,track)
                        || !owner || owner.entity!=="Event" || !wasCreated(state,owner))
                    throw new BridgeError("E_TARGET_NOT_DECLARED","EventSound is not on this plan's new track/Event");
                sameSelectorObject(sound.event,event,"EventSound.event");
                sameSelectorObject(sound.parameter,owner.timeline,"EventSound.parameter");
                exactSelectorMember(track,"modules",sound);exactSelectorMember(owner.timeline,"modules",sound);
                exactSelectorMember(owner,"groupTracks",track);
                newEventReferenceOrder(state,owner,event);
            }
            requirePlan(input);
        }
    }
    B.addTimelineEventInstrument = containerGuarded("addTimelineEventInstrument", function(input) {
        requireContainerFields(input,["event","track","targetEvent","startSeconds","lengthSeconds","name"]);
        var state=requirePlan(input),event=requireNewContainerParent(input,requireRef(input,"event"),"Event");
        var track=requireNewContainerParent(input,requireRef(input,"track"),"GroupTrack");
        function resolveEventSoundTarget() {
            var live=writeGuard(requireRef(input,"targetEvent"),"EventSound target");
            var entity=String(live.entity);
            if(entity==="Event")
                return requireNewContainerParent(input,requireRef(input,"targetEvent"),"Event");
            if(entity==="Snapshot") {
                if(wasCreated(state,live))
                    throw new BridgeError("E_BAD_ARGS","EventSound Snapshot target must already exist; Snapshot creation is not supported");
                if(String(live.id).toLowerCase()===String(event.id).toLowerCase())
                    throw new BridgeError("E_BAD_ARGS","EventSound cannot reference its own owner Event");
                return live;
            }
            throw new BridgeError("E_BAD_ARGS","EventSound.event must reference a later new Event or an existing Snapshot");
        }
        var target=resolveEventSoundTarget();
        var start=requireFiniteNumber(input,"startSeconds"),length=requireFiniteNumber(input,"lengthSeconds"),name=requireName(input,"name");
        if(start<0 || length<=0)throw new BridgeError("E_BAD_ARGS","Event instrument start/length must be non-negative/positive");
        var timeline=event.timeline;
        if(!timeline || timeline.entity!=="Timeline" || timeline.isValid!==true)
            throw new BridgeError("E_BAD_ARGS","Event instrument requires an exact live Timeline");
        var beforeEvents=selectorIdentityCensus("Event");
        function parents() {
            requireNewContainerParent(input,requireRef(input,"event"),"Event");
            requireNewContainerParent(input,requireRef(input,"track"),"GroupTrack");
            target=resolveEventSoundTarget();
            if(String(target.entity)==="Event") newEventReferenceOrder(state,event,target);
            sameSelectorObject(track.event,event,"track.event");sameSelectorObject(event.timeline,timeline,"event.timeline");
            sameSelectorObject(timeline.event,event,"timeline.event");exactSelectorMember(event,"groupTracks",track);
            var afterEvents=selectorIdentityCensus("Event");
            if(JSON.stringify(afterEvents)!==JSON.stringify(beforeEvents))
                throw new BridgeError("E_STUDIO_ERROR","Event identities changed during EventSound allocation or binding",{
                    phase:"event_sound_event_census",before:beforeEvents,after:afterEvents});
        }
        parents();verifyNewEventReferenceClosure(input,state,null);
        // Reserve the complete success/error census and the later session-close
        // evidence before allocation. Never truncate evidence to fit transport.
        var censusSize=JSON.stringify(selectorIdentityCensus("EventSound")).length;
        var replyBudget=4*(JSON.stringify(state.created).length+2*JSON.stringify(state.containerExpectations).length
            +7*(censusSize+256)+2*JSON.stringify(beforeEvents).length+131072);
        if(replyBudget>6*1024*1024)
            throw new BridgeError("E_BAD_ARGS","EventSound complete reply evidence would exceed the reserved budget",{
                phase:"event_sound_reply_budget",estimated_bytes:replyBudget,writes_may_have_applied:false,state_uncertain:false});
        // Capture incoming references on every new Event. Do not adopt a changed
        // previously registered expectation, even when it still looks acyclic.
        if(String(target.entity)==="Snapshot") {
            var snapshotId=containerId(target),snapshotRow=state.containerExpectations[snapshotId];
            var snapshotReferences=containerSetSnapshot(target,"references");
            if(!snapshotRow)containerRemember(state,target,{},{},{references:snapshotReferences});
            else if(!snapshotRow.sets.references)snapshotRow.sets.references=snapshotReferences;
        }
        for(var ei=0;ei<state.created.length;ei++) {
            if(state.created[ei].entity!=="Event")continue;
            var newEvent=resolveLive(state.created[ei].id,"new reference Event"),eid=containerId(newEvent);
            var row=state.containerExpectations[eid],references=containerSetSnapshot(newEvent,"references");
            if(!row)containerRemember(state,newEvent,{}, {},{references:references,groupTracks:containerSetSnapshot(newEvent,"groupTracks")});
            else {
                if(!row.sets.references)row.sets.references=references;
                if(!row.sets.groupTracks)row.sets.groupTracks=containerSetSnapshot(newEvent,"groupTracks");
            }
        }
        verifyContainerExpectations(input,state);
        var beforeTrack=containerMemberIds(track,"modules"),beforePage=containerMemberIds(timeline,"modules");
        var beforeReferences=containerMemberIds(target,"references");
        function placed(sound,allowInvalid) {
            parents();sameSelectorObject(sound.audioTrack,track,"EventSound.audioTrack");
            sameSelectorObject(sound.parameter,timeline,"EventSound.parameter");
            if(sound.owner!==null || sound.playPercentage!==null || sound.start!==start || sound.length!==length)
                throw new BridgeError("E_STUDIO_ERROR","EventSound allocation has unexpected placement or ownership");
            function members(parent,field,before) {
                // While binding the sheet, the candidate alone may still be
                // invalid because its event is unset. No other invalid member
                // is accepted, and this never grants general invalid-object edits.
                var values=parent[field],ids=[];
                if(!values || typeof values.length!=="number" || values.length!==before.length+1)
                    throw new BridgeError("E_STUDIO_ERROR","EventSound allocation membership differs");
                for(var mi=0;mi<values.length;mi++) {
                    var member=values[mi];
                    // Native relationship reads may return another wrapper for
                    // the same SDK GUID. JS reference equality is not identity.
                    // Only this candidate, with exact entity/typed validity,
                    // may be invalid while its mandatory target is initialized.
                    if(allowInvalid && member && member.entity==="EventSound"
                            && typeof member.isValid==="boolean" && member.id===sound.id)
                        ids.push(String(sound.id).toLowerCase());
                    else ids.push(containerId(member));
                }
                if(JSON.stringify(ids.sort())!==JSON.stringify(before.concat([String(sound.id).toLowerCase()]).sort()))
                    throw new BridgeError("E_STUDIO_ERROR","EventSound allocation changed another member");
            }
            members(track,"modules",beforeTrack);members(timeline,"modules",beforePage);
        }
        var result=createOwnedSelectorObject(input,"EventSound",function(){
            parents();verifyNewEventReferenceClosure(input,state,null);
            requireContainerMembers(track,"modules",beforeTrack);requireContainerMembers(timeline,"modules",beforePage);
            requireContainerMembers(target,"references",beforeReferences);
            requirePlan(input);
            return studio.project.create("EventSound");
        },function(sound){
            placed(sound,false);sameSelectorObject(sound.event,target,"EventSound.event");
            requireContainerMembers(target,"references",beforeReferences.concat([String(sound.id).toLowerCase()]));
            verifyNewEventReferenceClosure(input,state,sound);
            if(containerMemberIds(sound,"parameters").length || containerMemberIds(sound,"triggerConditions").length)
                throw new BridgeError("E_STUDIO_ERROR","New EventSound has unexpected parameter overrides or conditions");
        },function(sound){requirePlan(input);sound.name=name;requirePlan(input);},function(sound){
            parents();
            requireContainerMembers(target,"references",beforeReferences);
            requirePlan(input);sound.audioTrack=track;requirePlan(input);parents();
            requirePlan(input);sound.parameter=timeline;requirePlan(input);parents();
            requirePlan(input);sound.start=start;requirePlan(input);parents();
            requirePlan(input);sound.length=length;requirePlan(input);parents();
            placed(sound,true);
            requirePlan(input);sound.event=target;requirePlan(input);
        },function(sound){
            // The independent factory must leave all placement and target links
            // empty; createOwnedSelectorObject checked their literal null values.
            parents();
            requireContainerMembers(track,"modules",beforeTrack);
            requireContainerMembers(timeline,"modules",beforePage);
            requireContainerMembers(target,"references",beforeReferences);
            verifyNewEventReferenceClosure(input,state,null);
        },beforeEvents);
        var instrument=resolveLive(result.id,"new EventSound");
        if(instrument.name!==name)throw new BridgeError("E_STUDIO_ERROR","EventSound name was not applied exactly");
        containerRemember(state,instrument,{name:name,start:start,length:length},
            {audioTrack:containerId(track),parameter:containerId(timeline),event:containerId(target),owner:null,playPercentage:null},
            {parameters:containerSetSnapshot(instrument,"parameters"),triggerConditions:containerSetSnapshot(instrument,"triggerConditions")});
        containerAddExpectedMember(state,track,"modules",instrument);
        containerAddExpectedMember(state,timeline,"modules",instrument);
        containerAddExpectedMember(state,target,"references",instrument);
        var eventRow=state.containerExpectations[containerId(event)],timelineRow=state.containerExpectations[containerId(timeline)];
        eventRow.links.timeline=containerId(timeline);timelineRow.links.event=containerId(event);
        verifyNewEventReferenceClosure(input,state,null);
        parents();
        result.eventAllocationEvidence={before:beforeEvents,after:selectorIdentityCensus("Event")};
        parents();
        return result;
    });
    B.addPlaylistSingleSound = containerGuarded("addPlaylistSingleSound", function(input) {
        requireContainerFields(input,["container","audioFile","name"]);
        var multi=requireNewContainerParent(input,requireRef(input,"container"),"MultiSound");
        var audio=resolveLive(requireRef(input,"audioFile"),"audioFile"),name=requireName(input,"name");
        if(String(audio.entity)!=="AudioFile")throw new BridgeError("E_BAD_ARGS","Playlist audio must be AudioFile");
        var attached=false;
        function parents() {
            requireNewContainerParent(input,requireRef(input,"container"),"MultiSound");assertLive(audio,"playlist audio");
            var track=multi.audioTrack,timeline=multi.parameter,event=track && track.event;
            if(!track || String(track.entity)!=="GroupTrack" || !timeline || String(timeline.entity)!=="Timeline"
                    || !event || String(event.entity)!=="Event" || !wasCreated(requirePlan(input),track)
                    || !wasCreated(requirePlan(input),event) || multi.owner || multi.scattererOwner)
                throw new BridgeError("E_TARGET_NOT_DECLARED","Playlist parent placement is not this plan's new Timeline container");
            sameSelectorObject(timeline.event,event,"timeline.event");sameSelectorObject(event.timeline,timeline,"event.timeline");
            exactSelectorMember(event,"groupTracks",track);exactSelectorMember(track,"modules",multi);exactSelectorMember(timeline,"modules",multi);
        }
        parents();
        var beforeSounds=containerMemberIds(multi,"sounds"),beforeWeights=containerMemberIds(multi,"playPercentages");
        if(beforeWeights.length)throw new BridgeError("E_BAD_ARGS","Cannot append after the complete weight contract");
        var result=createOwnedSelectorObject(input,"SingleSound",function(){
            parents();requireContainerMembers(multi,"sounds",beforeSounds);requireContainerMembers(multi,"playPercentages",beforeWeights);
            requirePlan(input);
            return studio.project.create("SingleSound");
        },function(sound){
            parents();
            requireContainerMembers(multi,"playPercentages",beforeWeights);
            requireContainerMembers(multi,"sounds",beforeSounds.concat([String(sound.id).toLowerCase()]));
            if(sound.audioTrack || sound.parameter || sound.playPercentage)
                throw new BridgeError("E_STUDIO_ERROR","Playlist child unexpectedly has a sheet or weight");
            if(!attached) {
                sameSelectorObject(sound.owner,multi,"sound.owner");
                if(sound.audioFile!==null)throw new BridgeError("E_STUDIO_ERROR","New playlist child already has audio");
            } else {
                sameSelectorObject(sound.owner,multi,"sound.owner");exactSelectorMember(multi,"sounds",sound);
                sameSelectorObject(sound.audioFile,audio,"sound.audioFile");
                if(sound.name!==name)throw new BridgeError("E_STUDIO_ERROR","Playlist sound name did not take");
            }
        },function(sound){
            parents();sameSelectorObject(sound.owner,multi,"sound.owner");exactSelectorMember(multi,"sounds",sound);
            requirePlan(input);sound.audioFile=audio;requirePlan(input);
            sound.name=name;requirePlan(input);attached=true;
        },function(sound){
            parents();requireContainerMembers(multi,"sounds",beforeSounds);requireContainerMembers(multi,"playPercentages",beforeWeights);
            requirePlan(input);sound.owner=multi;requirePlan(input);
            sameSelectorObject(sound.owner,multi,"sound.owner");exactSelectorMember(multi,"sounds",sound);
        });
        var state=requirePlan(input),child=resolveLive(result.id,"new playlist sound");
        containerRemember(state,child,{name:name},{owner:containerId(multi),audioFile:containerId(audio),
            audioTrack:null,parameter:null,playPercentage:null},{});
        containerAddExpectedMember(state,multi,"sounds",child);
        return result;
    });

    B.initializePlaylistWeights = containerGuarded("initializePlaylistWeights", function(input) {
        var state=null,phase="preflight",started=false,records=[],index=-1;
        try {
            state=requirePlan(input);requireContainerFields(input,["container","entries"]);
            var multi=requireNewContainerParent(input,requireRef(input,"container"),"MultiSound");
            var entries=input.entries,items=[],seen={},total=0;
            if(Object.prototype.toString.call(entries)!=="[object Array]" || entries.length<1 || entries.length>500)
                throw new BridgeError("E_BAD_ARGS","Weights require 1..500 complete explicit entries");
            for(var ei=0;ei<entries.length;ei++) {
                var entry=entries[ei];
                if(!entry || typeof entry!=="object" || Object.keys(entry).sort().join(",")!=="percentage,sound")
                    throw new BridgeError("E_BAD_ARGS","Each weight requires only sound and percentage");
                var sound=resolveLive(requireRef(entry,"sound"),"weight sound"),percentage=requireFiniteNumber(entry,"percentage");
                var id=String(sound.id).toLowerCase();
                if(percentage<0 || percentage>100 || seen[id] || String(sound.entity)!=="SingleSound" || !wasCreated(state,sound))
                    throw new BridgeError("E_BAD_ARGS","Weights require unique new SingleSounds and percentages in 0..100");
                seen[id]=true;total+=percentage;items.push({sound:sound,percentage:percentage,weight:null});
            }
            if(total!==100)throw new BridgeError("E_BAD_ARGS","Complete explicit percentages must sum exactly to 100");
            // Each created record retains full before/after identity evidence.
            // Bound the composite before writes, leaving room inside the 8 MiB
            // transport envelope for nested failures and the rest of the report.
            var censusBytes=JSON.stringify(selectorIdentityCensus("PlayPercentage")).length;
            var evidenceBudget=(censusBytes+80*items.length)*5*(items.length+1)+4096*items.length+131072;
            if(evidenceBudget>2*1024*1024)
                throw new BridgeError("E_BAD_ARGS","Full weight creation evidence would exceed the safe reply budget");
            var soundIds=items.map(function(item){return String(item.sound.id).toLowerCase();}).sort();
            var playlistMode=multi.playlistMode,playbackMode=multi.playbackMode;
            if(typeof playlistMode!=="number" || !isFinite(playlistMode) || typeof playbackMode!=="number" || !isFinite(playbackMode))
                throw new BridgeError("E_STUDIO_ERROR","Playlist modes must be readable for preservation, not inferred");
            function verifyProgress() {
                requireNewContainerParent(input,requireRef(input,"container"),"MultiSound");
                var track=multi.audioTrack,timeline=multi.parameter,event=track && track.event;
                if(!track || String(track.entity)!=="GroupTrack" || !timeline || String(timeline.entity)!=="Timeline"
                        || !event || String(event.entity)!=="Event" || !wasCreated(state,track) || !wasCreated(state,event)
                        || multi.owner || multi.scattererOwner)
                    throw new BridgeError("E_TARGET_NOT_DECLARED","Weights require this plan's new Timeline container chain");
                sameSelectorObject(timeline.event,event,"timeline.event");sameSelectorObject(event.timeline,timeline,"event.timeline");
                exactSelectorMember(event,"groupTracks",track);exactSelectorMember(track,"modules",multi);exactSelectorMember(timeline,"modules",multi);
                requireContainerMembers(multi,"sounds",soundIds);
                if(multi.playlistMode!==playlistMode || multi.playbackMode!==playbackMode)
                    throw new BridgeError("E_AMBIGUOUS","Weight initialization changed or raced playlist modes");
                var weights=[];
                for(var ii=0;ii<items.length;ii++) {
                    var item=items[ii],child=item.sound;
                    assertLive(child,"weight sound");sameSelectorObject(child.owner,multi,"weight sound.owner");
                    if(child.audioTrack || child.parameter || !wasCreated(state,child))
                        throw new BridgeError("E_AMBIGUOUS","Weight sound has unexpected placement");
                    if(item.weight) {
                        sameSelectorObject(child.playPercentage,item.weight,"sound.playPercentage");
                        sameSelectorObject(item.weight.sound,child,"weight.sound");sameSelectorObject(item.weight.owner,multi,"weight.owner");
                        if(item.weight.percentage!==item.percentage)
                            throw new BridgeError("E_STUDIO_ERROR","Weight percentage changed or was implicitly redistributed");
                        weights.push(String(item.weight.id).toLowerCase());
                    } else if(child.playPercentage)throw new BridgeError("E_AMBIGUOUS","Unexpected pre-existing or concurrent weight");
                }
                requireContainerMembers(multi,"playPercentages",weights);requirePlan(input);
            }
            verifyProgress();
            for(index=0;index<items.length;index++) {
                phase="initialize_entry";var current=items[index],attached=false;
                var record=createOwnedSelectorObject(input,"PlayPercentage",function(){
                    verifyProgress();requirePlan(input);started=true;return studio.project.create("PlayPercentage");
                },function(weight){
                    if(!attached) {
                        if(weight.owner || weight.sound)throw new BridgeError("E_STUDIO_ERROR","New PlayPercentage must start detached");
                    } else {
                        sameSelectorObject(weight.owner,multi,"weight.owner");sameSelectorObject(weight.sound,current.sound,"weight.sound");
                        sameSelectorObject(current.sound.playPercentage,weight,"sound.playPercentage");
                        if(weight.percentage!==current.percentage)throw new BridgeError("E_STUDIO_ERROR","Weight percentage write did not take");
                    }
                    verifyProgress();
                },null,function(weight){
                    verifyProgress();requirePlan(input);weight.owner=multi;requirePlan(input);
                    sameSelectorObject(weight.owner,multi,"weight.owner");
                    assertLive(current.sound,"weight sound");
                    requirePlan(input);weight.sound=current.sound;requirePlan(input);assertLive(weight,"initialized weight");
                    sameSelectorObject(weight.sound,current.sound,"weight.sound");
                    sameSelectorObject(current.sound.playPercentage,weight,"sound.playPercentage");
                    requirePlan(input);weight.percentage=current.percentage;requirePlan(input);
                    current.weight=weight;attached=true;
                });
                records.push(record);verifyProgress();
            }
            phase="verify_complete";verifyProgress();
            for(var wi=0;wi<items.length;wi++) {
                var item=items[wi],childExpectation=state.containerExpectations[containerId(item.sound)];
                if(!childExpectation || childExpectation.links.playPercentage!==null)
                    throw new BridgeError("E_AMBIGUOUS","Missing unweighted child contract");
                childExpectation.links.playPercentage=containerId(item.weight);
                containerRemember(state,item.weight,{percentage:item.percentage},
                    {owner:containerId(multi),sound:containerId(item.sound)},{});
                containerAddExpectedMember(state,multi,"playPercentages",item.weight);
            }
            return {container:String(multi.id),created:records,modeChanged:false,
                entries:items.map(function(item){return {sound:String(item.sound.id),weight:String(item.weight.id),percentage:item.percentage};})};
        } catch(error) {
            var uncertain=started || !!(error.detail && error.detail.state_uncertain===true);
            if(uncertain && state)state.selectorCreationUncertain=true;
            throw new BridgeError(error.code || "E_STUDIO_ERROR","Playlist weight initialization stopped at "+phase+": "+String(error.message || error),
                {phase:phase,entry_index:index,created:records,cause_code:error.code || null,
                    cause_detail:error.detail===undefined?null:error.detail,writes_may_have_applied:started,state_uncertain:uncertain});
        }
    });

    B.addParameterSingleInstrument = guarded("addParameterSingleInstrument", function (input) {
        requirePlan(input);
        var track = writeGuard(requireRef(input, "track"), "track");
        var parameter = resolveLive(requireRef(input, "parameter"), "parameter");
        var audio = resolveLive(requireRef(input, "audioFile"), "audioFile");
        if (String(track.entity)!=="GroupTrack" || String(parameter.entity)!=="ParameterProxy" || String(audio.entity)!=="AudioFile")
            throw new BridgeError("E_BAD_ARGS", "parameter sound requires GroupTrack, ParameterProxy and AudioFile");
        if (!track.event || !parameter.event || String(track.event.id)!==String(parameter.event.id))
            throw new BridgeError("E_BAD_ARGS", "track and parameter sheet must belong to the same Event");
        if (input.transition!=="cut" && input.transition!=="ahdsr") throw new BridgeError("E_BAD_ARGS", "unknown transition");
        var value = requireFiniteNumber(input, "parameterValue");
        if (Math.floor(value) !== value) throw new BridgeError("E_BAD_ARGS", "parameterValue must be an integer");
        var definition=parameter.preset;
        if (!definition || [1,2,"UserDiscrete","UserEnumeration"].indexOf(definition.parameterType)===-1
                || typeof definition.minimum!=="number" || typeof definition.maximum!=="number"
                || !isFinite(definition.minimum) || !isFinite(definition.maximum)
                || value<definition.minimum || value>definition.maximum)
            throw new BridgeError("E_BAD_ARGS", "slot is outside a known discrete/enumeration parameter range");
        var record=createOwnedSelectorObject(input,"SingleSound",function(){
            writeGuard(requireRef(input,"track"),"track");assertLive(parameter,"parameter sheet");assertLive(audio,"audio file");
            sameSelectorObject(track.event,parameter.event,"track/parameter Event");
            requirePlan(input);
            return track.addSound(parameter,"SingleSound",value,1);
        },function(sound){
            sameSelectorObject(sound.audioTrack,track,"sound.audioTrack");sameSelectorObject(sound.parameter,parameter,"sound.parameter");
            exactSelectorMember(track,"modules",sound);exactSelectorMember(parameter,"modules",sound);
            if(sound.start!==value || sound.length!==1)throw new BridgeError("E_STUDIO_ERROR","Parameter slot differs from reviewed position/length");
        },function(sound){
            requirePlan(input);sound.audioFile=audio;requirePlan(input);
            sound.isCutoff=input.transition==="cut";requirePlan(input);
            sameSelectorObject(sound.audioFile,audio,"sound.audioFile");requirePlan(input);
            if(sound.isCutoff!==(input.transition==="cut"))throw new BridgeError("E_STUDIO_ERROR","Parameter Cut property did not take");
            requirePlan(input);
        });
        return {id:record.id,entity:record.entity,path:record.path,created:[record],parameterValue:value,
            audioFile:pathOf(audio)||String(audio.id),isCutoff:input.transition==="cut"};
    });

    function readAdsrCreationCensus() {
        var model=studio.project.model && studio.project.model.ADSRModulator;
        if(!model || typeof model.findInstances!=="function") throw new BridgeError("E_STUDIO_ERROR","ADSR ownership census unavailable");
        var objects=model.findInstances({includeDerivedTypes:true}), rows=[],seen={},bytes=0;
        if(!objects || typeof objects.length!=="number" || objects.length<0 || objects.length>10000 || Math.floor(objects.length)!==objects.length)
            throw new BridgeError("E_STUDIO_ERROR","ADSR ownership census incomplete or exceeds its limit");
        for(var ci=0;ci<objects.length;ci++) {
            var obj=objects[ci];
            if(!obj || String(obj.entity)!=="ADSRModulator" || typeof obj.isValid!=="boolean" || !GUID_RE.test(String(obj.id)))
                throw new BridgeError("E_STUDIO_ERROR","Invalid ADSR census identity/type");
            var id=String(obj.id).toLowerCase(),owner=null,property=null;
            if(seen[id]) throw new BridgeError("E_STUDIO_ERROR","Duplicate ADSR census identity");
            seen[id]=true;
            if(obj.isValid) {
                var target=obj.objectBeingModulated;
                if(!target || target.isValid!==true || !GUID_RE.test(String(target.id)))
                    throw new BridgeError("E_STUDIO_ERROR","ADSR modulation target unreadable");
                owner=String(target.id).toLowerCase();property=obj.nameOfPropertyBeingModulated;
                if(typeof property!=="string" || !property || property.length>256)
                    throw new BridgeError("E_STUDIO_ERROR","ADSR modulation property unreadable");
            }
            var row={id:id,isValid:obj.isValid,owner:owner,property:property};
            bytes+=JSON.stringify(row).length;
            if(bytes>1024*1024) throw new BridgeError("E_STUDIO_ERROR","ADSR census text budget exceeded");
            rows.push(row);
        }
        rows.sort(function(a,b){return a.id<b.id?-1:1;});return rows;
    }

    function standaloneEnvelopePreflight(input,instrument) {
        var event=writeGuard(requireRef(input,"event"),"event");
        if(String(event.entity)!=="Event" || wasCreated(B._session,event) || wasCreated(B._session,instrument))
            throw new BridgeError("E_BAD_ARGS","Standalone AHDSR needs exact existing Event/instrument");
        var reviewed=scalarGraphCore(input.beforeGraph,true), live=scalarGraphCore(readEventGraph(String(event.id),10000),false);
        if(live.event.id!==String(event.id) || scalarCanonical(live)!==scalarCanonical(reviewed))
            throw new BridgeError("E_AMBIGUOUS","Standalone AHDSR complete graph changed before allocation");
        var node=scalarGraphNode(live,instrument,"volume",["SingleSound","EventSound"].indexOf(String(instrument.entity))>=0);
        var expected=input.expectedInstrumentEntity || "SingleSound";
        if(node.entity!==expected || node.path!==(pathOf(instrument)||String(instrument.id))
                || !instrument.properties.isCutoff || instrument.isCutoff!==true || node.properties.isCutoff!==true
                || ("isCutoff" in node && node.isCutoff!==true) || !instrument.properties.volume
                || typeof instrument.volume!=="number" || !isFinite(instrument.volume)
                || node.properties.volume!==instrument.volume || ("volume" in node && node.volume!==instrument.volume))
            throw new BridgeError("E_BAD_ARGS","Standalone AHDSR needs readable exact Cut/volume properties");
        if(live.edges.some(function(e){return e.source===String(instrument.id) && ["modulators","automators"].indexOf(e.relationship)>=0;}))
            throw new BridgeError("E_BAD_ARGS","Standalone AHDSR refuses existing modulation; no migration");
        if(node.entity==="MultiSound") {
            validateMultiSoundMembers(live,String(instrument.id));
        }
        requireFiniteNumber(input,"holdMs");requireFiniteNumber(input,"decayMs");
        return live;
    }
    function verifyStandaloneEnvelopeCore(before,input,instrument,modulator,propertyFields,expectedCutoff) {
        var after=scalarGraphCore(readEventGraph(requireRef(input,"event"),10000),false), old={},fresh={}, id=String(modulator.id);
        try {
        before.nodes.forEach(function(n){old[n.id]=n;});after.nodes.forEach(function(n){fresh[n.id]=n;});
        if(scalarCanonical(before.event)!==scalarCanonical(after.event) ||
                Object.keys(fresh).filter(function(k){return !old[k];}).join(",")!==id)
            throw new BridgeError("E_AMBIGUOUS","Standalone AHDSR has undeclared Event/new-object changes");
        for(var k in old) if(Object.prototype.hasOwnProperty.call(old,k)) {
            var expected=JSON.parse(JSON.stringify(old[k]));
            if(k===String(instrument.id)) {var cutoff=typeof expectedCutoff==="boolean"?expectedCutoff:false;
                expected.properties.isCutoff=cutoff;if("isCutoff" in expected)expected.isCutoff=cutoff;}
            if(scalarCanonical(expected)!==scalarCanonical(fresh[k]))
                throw new BridgeError("E_AMBIGUOUS","Standalone AHDSR changed existing node: "+k);
        }
        var edges=after.edges.filter(function(e){return e.source!==id && e.target!==id;});
        if(scalarCanonical(edges)!==scalarCanonical(before.edges))
            throw new BridgeError("E_AMBIGUOUS","Standalone AHDSR changed existing relationships");
        var added=after.edges.filter(function(e){return e.source===id || e.target===id;});
        var wanted=[{source:id,relationship:"objectBeingModulated",target:String(instrument.id)},
            {source:String(instrument.id),relationship:"modulators",target:id}];
        function sortEdges(a,b){return scalarCanonical(a).localeCompare(scalarCanonical(b));}
        if(scalarCanonical(added.sort(sortEdges))!==scalarCanonical(wanted.sort(sortEdges)))
            throw new BridgeError("E_AMBIGUOUS","Standalone AHDSR new modulation has unreviewed coupling");
        var binding=scalarModulationBinding(after,id,"initialValue",modulator);
        if(binding.owner.id!==String(instrument.id) || binding.property!=="volume")
            throw new BridgeError("E_AMBIGUOUS","Standalone AHDSR new volume owner differs");
        for(var wire in propertyFields) if(Object.prototype.hasOwnProperty.call(propertyFields,wire)) {
            var prop=propertyFields[wire], value=fresh[id].properties[prop];
            scalarCatalogValue(prop,value,true);
            if(value!==input[wire] || (prop in fresh[id] && fresh[id][prop]!==value))
                throw new BridgeError("E_AMBIGUOUS","Standalone AHDSR envelope readback differs: "+wire);
        }
        return after;
        } catch(envelopeError) {
            throw new BridgeError(envelopeError.code || "E_STUDIO_ERROR",String(envelopeError.message || envelopeError),
                {before_graph:before,after_graph:after,cause_detail:envelopeError.detail===undefined?null:envelopeError.detail});
        }
    }
    function standaloneEnvelopeJournalBinding(instrument,modulator,input,propertyFields,beforeCore) {
        var properties={};for(var wire in propertyFields) if(Object.prototype.hasOwnProperty.call(propertyFields,wire))
            properties[propertyFields[wire]]=input[wire];
        var wireValues={event:beforeCore.event.id};for(var field in propertyFields)if(Object.prototype.hasOwnProperty.call(propertyFields,field))
            wireValues[field]=input[field];
        return {modulatorId:String(modulator.id),properties:properties,
            audioId:instrument.audioFile?String(instrument.audioFile.id):null,
            weightId:instrument.playPercentage?String(instrument.playPercentage.id):null,
            volume:instrument.volume,beforeCore:JSON.parse(JSON.stringify(beforeCore)),wireValues:wireValues,propertyFields:propertyFields,
            allowNestedLeaf:["SingleSound","EventSound"].indexOf(String(instrument.entity))>=0};
    }
    function hasRepeatedEnvelopeEvent(journal) {
        var seen={};
        for(var i=0;i<journal.length;i++)if(journal[i].envelopeBinding) {
            var event=journal[i].envelopeBinding.beforeCore.event.id;
            if(seen[event])return true;seen[event]=true;
        }
        return false;
    }
    function recoverEnvelopePrefixes(input,state,containerConflict) {
        var restored=[],deleted=[],records={},seen={},phase="validate_receipts",eligible=!containerConflict;
        for(var ci=0;ci<state.created.length;ci++) {
            var creation=state.created[ci];
            if(creation.entity!=="ADSRModulator" || records[creation.id])eligible=false;
            records[creation.id]=creation;
        }
        if(state.created.length!==state.journal.length)eligible=false;
        for(var ji=0;ji<state.journal.length;ji++) {
            var row=state.journal[ji],binding=row.envelopeBinding;
            if(!binding || row.property!=="isCutoff" || row.before!==true || row.written!==false
                    || !records[binding.modulatorId] || seen[binding.modulatorId])eligible=false;
            if(binding)seen[binding.modulatorId]=true;
        }
        if(!eligible)state.createdDeletionUncertain=true;
        for(var i=state.journal.length-1;i>=0;i--) {
            var entry=state.journal[i],record=entry.envelopeBinding?records[entry.envelopeBinding.modulatorId]:null;
            if(state.createdDeletionUncertain) {
                restored.push({id:entry.id,property:entry.property,result:"skipped-uncertain-prefix",
                    message:"Later prefix or receipts are not proven; earlier journals are retained"});
                if(record)deleted.push({id:record.id,path:record.path,result:"skipped-uncertain-rollback"});
                continue;
            }
            try {
                phase="verify_cut_prefix";requirePlan(input);
                var target=resolveLive(entry.id,"envelope prefix instrument");
                verifyScalarPlacement(entry,target);verifyStandaloneEnvelopeJournal(entry,target);
                var current=target[entry.property];requirePlan(input);
                if(current!==entry.before && current!==entry.written)
                    throw new BridgeError("E_AMBIGUOUS","Envelope prefix Cut changed outside its journal");
                phase="restore_cut";requirePlan(input);
                if(current!==entry.before)target[entry.property]=entry.before;
                requirePlan(input);verifyScalarPlacement(entry,target);verifyStandaloneEnvelopeJournal(entry,target);
                var readback=target[entry.property];requirePlan(input);
                if(readback!==entry.before)throw new BridgeError("E_STUDIO_ERROR","Envelope prefix Cut restore did not take");
                restored.push({id:entry.id,property:entry.property,before:entry.before,after:readback,result:"restored"});
                if(state.selectorCreationUncertain)
                    throw new BridgeError("E_AMBIGUOUS","Unknown creation prevents prefix deletion or earlier restoration");
                phase="delete_own_modulator";
                // Path/lookup readers can mutate the design. Re-prove its
                // complete current prefix at the imminent deletion boundary.
                deleted.push(removeOwnedCreation(input,state,record,function(){
                    requirePlan(input);verifyStandaloneEnvelopeJournal(entry,target);
                    if(target.isCutoff!==true)throw new BridgeError("E_AMBIGUOUS","Envelope prefix Cut changed before deletion");
                    requirePlan(input);
                }));
                phase="verify_preceding_prefix";
                for(var pass=0;pass<2;pass++) {
                    var graph=scalarGraphCore(readEventGraph(entry.envelopeBinding.beforeCore.event.id,10000),false);
                    requirePlan(input);
                    if(scalarCanonical(graph)!==scalarCanonical(entry.envelopeBinding.beforeCore))
                        throw new BridgeError("E_AMBIGUOUS","Envelope deletion did not restore the complete preceding prefix");
                }
            } catch(error) {
                state.createdDeletionUncertain=true;
                if(!restored.length || restored[restored.length-1].id!==entry.id)
                    restored.push({id:entry.id,property:entry.property,result:"error",phase:phase,message:error.message||String(error),detail:error.detail||null});
                deleted.push({id:record.id,path:record.path,result:"error",phase:phase,message:error.message||String(error),detail:error.detail||null});
            }
        }
        return {planId:state.planId,restored:restored,deleted:deleted,containerConflict:containerConflict,
            envelopePrefixRecovery:true,rollbackConfirmed:false,requiresMetadataAndSessionVerification:true,
            createdDeletionUncertain:!!(state.createdDeletionUncertain||state.selectorCreationUncertain)};
    }
    function verifyStandaloneEnvelopeJournal(entry,instrument) {
        var binding=entry.envelopeBinding, modulator=resolveLive(binding.modulatorId,"standalone envelope journal Modulator");
        assertLive(modulator,"standalone envelope journal Modulator");
        if(String(modulator.entity)!=="ADSRModulator" || String(modulator.objectBeingModulated.id)!==entry.id
                || modulator.nameOfPropertyBeingModulated!=="volume" || instrument.volume!==binding.volume
                || (instrument.audioFile?String(instrument.audioFile.id):null)!==binding.audioId
                || (instrument.playPercentage?String(instrument.playPercentage.id):null)!==binding.weightId)
            throw new BridgeError("E_AMBIGUOUS","Standalone AHDSR journal target/audio/weight/design changed");
        var rows=readAdsrCreationCensus().filter(function(row){return row.owner===entry.id.toLowerCase();});
        if(rows.length!==1 || rows[0].id!==binding.modulatorId.toLowerCase() || !rows[0].isValid || rows[0].property!=="volume")
            throw new BridgeError("E_AMBIGUOUS","Standalone AHDSR journal modulation census changed");
        for(var property in binding.properties) if(Object.prototype.hasOwnProperty.call(binding.properties,property))
            if(modulator[property]!==binding.properties[property])
                throw new BridgeError("E_AMBIGUOUS","Standalone AHDSR journal new envelope design changed: "+property);
        if(typeof instrument.isCutoff!=="boolean")throw new BridgeError("E_AMBIGUOUS","Standalone AHDSR journal Cut became non-boolean");
        verifyStandaloneEnvelopeCore(binding.beforeCore,binding.wireValues,instrument,modulator,binding.propertyFields,instrument.isCutoff);
    }

    function verifyEnvelopeBatchGraphs(input,state) {
        if(!("envelopeBatchGraphs" in input))return;
        requirePlan(input);
        var rows=input.envelopeBatchGraphs,seen={},active=resolveLive(requireRef(input,"event"),"batch active Event"),
            instrument=resolveLive(requireRef(input,"instrument"),"batch active instrument");
        if(!state.authorizationScope || Object.prototype.toString.call(rows)!=="[object Array]" || rows.length>10000
                || (!rows.length && input.envelopeBatchActiveOnly!==true)
                || (rows.length && "envelopeBatchActiveOnly" in input))
            throw new BridgeError("E_BAD_ARGS","Envelope batch needs bounded complete scoped peer graphs");
        for(var i=0;i<rows.length;i++) {
            var row=rows[i],ref=requireRef(row,"ref");
            if(!GUID_RE.test(ref))throw new BridgeError("E_BAD_ARGS","Envelope batch peers require exact GUIDs");
            var event=resolveLive(ref,"envelope batch peer Event");assertLive(event,"envelope batch peer Event");
            if(String(event.entity)!=="Event" || String(event.id)===String(active.id) || seen[String(event.id)])
                throw new BridgeError("E_AMBIGUOUS","Envelope batch peers must be distinct independent Events");
            seen[String(event.id)]=true;
            if(!state.authorizationScope.existing_objects.some(function(grant){return scopeMatches(state,grant.ref,event);}))
                throw new BridgeError("E_TARGET_NOT_DECLARED","Envelope batch peer Event lacks independent scope");
            var expected=scalarGraphCore(row.expectedGraph,true),actual=scalarGraphCore(readEventGraph(ref,10000),false);
            if(expected.event.id!==String(event.id) || expected.nodes.some(function(n){return n.id===String(active.id)||n.id===String(instrument.id);})
                    || scalarCanonical(actual)!==scalarCanonical(expected))
                throw new BridgeError("E_AMBIGUOUS","Envelope batch peer graph/identity/coupling changed");
        }
        requirePlan(input);
    }
    function selectorEnvelopeIdentity(object) {
        if(!object || typeof object.id!=="string" || !GUID_RE.test(object.id) || object.isValid!==true || typeof object.entity!=="string")
            throw new BridgeError("E_AMBIGUOUS","Selector envelope identity is unknown");
        var result={id:object.id,entity:object.entity,reader:typeof object.getPath==="function",path:null};
        if(result.reader)result.path=object.getPath();
        if(result.path!==null && typeof result.path!=="string")
            throw new BridgeError("E_AMBIGUOUS","Selector envelope path is unknown");
        if(object.id!==result.id || object.entity!==result.entity || object.isValid!==true)
            throw new BridgeError("E_AMBIGUOUS","Selector envelope identity changed during path read");
        return result;
    }
    function selectorEnvelopeValues(object,fields) {
        var result={};
        for(var i=0;i<fields.length;i++) {
            var value=object[fields[i]];
            if(value!==undefined && (typeof value!=="number" || !isFinite(value)))
                throw new BridgeError("E_AMBIGUOUS","Selector envelope numeric design is unknown: "+fields[i]);
            result[fields[i]]={defined:value!==undefined,value:value===undefined?null:value};
        }
        return result;
    }
    function selectorEnvelopeMembers(parent,field,child) {
        exactSelectorMember(parent,field,child);
        var rows=Array.prototype.map.call(parent[field],selectorEnvelopeIdentity);
        var relation=parent.relationships && parent.relationships[field];
        if(relation) {
            var metadata=relation.destinations;
            if(!metadata || typeof metadata.length!=="number" || !isFinite(metadata.length) || metadata.length<0
                    || metadata.length>10000 || Math.floor(metadata.length)!==metadata.length
                    || scalarCanonical(Array.prototype.map.call(metadata,selectorEnvelopeIdentity))!==scalarCanonical(rows))
                throw new BridgeError("E_AMBIGUOUS","Selector envelope direct/metadata membership differs: "+field);
        }
        return rows;
    }
    function selectorEnvelopeSource(instrument) {
        var track=instrument.audioTrack,sheet=instrument.parameter,event=track && track.event;
        if(!track || track.entity!=="GroupTrack" || !sheet || ["Timeline","ParameterProxy"].indexOf(sheet.entity)<0
                || !event || event.entity!=="Event" || !sheet.event || sheet.event.id!==event.id)
            throw new BridgeError("E_AMBIGUOUS","Selector envelope original sheet/Track/Event ownership is unknown");
        return {identity:selectorEnvelopeIdentity(instrument),links:createdLinkIdentity(instrument),
            values:selectorEnvelopeValues(instrument,["start","length","volume","pitch"]),
            event:selectorEnvelopeIdentity(event),sheetEvent:selectorEnvelopeIdentity(sheet.event),
            mixer:track.mixerGroup?selectorEnvelopeIdentity(track.mixerGroup):null,
            preset:sheet.preset?selectorEnvelopeIdentity(sheet.preset):null,
            eventTracks:selectorEnvelopeMembers(event,"groupTracks",track),
            trackModules:selectorEnvelopeMembers(track,"modules",instrument),
            sheetModules:selectorEnvelopeMembers(sheet,"modules",instrument)};
    }
    function selectorEnvelopeModulators(instrument,census) {
        var rows=census.filter(function(row){return row.owner===String(instrument.id).toLowerCase();});
        return rows.map(function(row){
            var modulator=resolveLive(row.id,"selector envelope census Modulator");
            return {census:row,identity:selectorEnvelopeIdentity(modulator),
                properties:selectorEnvelopeValues(modulator,["attackTime","releaseTime","holdTime","decayTime",
                    "initialValue","peakValue","sustainValue","finalValue"])};
        });
    }
    function verifySelectorEnvelopeJournal(input,binding,instrument) {
        for(var pass=0;pass<2;pass++) {
            requirePlan(input);
            if(scalarCanonical(selectorEnvelopeSource(instrument))!==scalarCanonical(binding.source))
                throw new BridgeError("E_AMBIGUOUS","Selector envelope original placement/audio/design changed");
            var actual=selectorEnvelopeModulators(instrument,readAdsrCreationCensus());
            if(scalarCanonical(actual)!==scalarCanonical(binding.modulators))
                throw new BridgeError("E_AMBIGUOUS","Selector envelope target census/properties/identity changed");
            var created=null;
            for(var i=0;i<actual.length;i++)if(actual[i].identity.id===binding.modulator.id)created=actual[i];
            if(!created)throw new BridgeError("E_AMBIGUOUS","Selector own envelope disappeared");
            for(var property in binding.expectedProperties)if(Object.prototype.hasOwnProperty.call(binding.expectedProperties,property)) {
                var readback=created.properties[property];
                if(!readback || !readback.defined || readback.value!==binding.expectedProperties[property])
                    throw new BridgeError("E_AMBIGUOUS","Selector envelope requested value differs: "+property);
            }
            // A later Modulator/path reader may alter an earlier endpoint.
            if(scalarCanonical(selectorEnvelopeSource(instrument))!==scalarCanonical(binding.source))
                throw new BridgeError("E_AMBIGUOUS","Selector envelope source changed during modulation reads");
            requirePlan(input);
        }
    }
    function verifySelectorEnvelopeDeletion(input,state,record) {
        var entry=null;
        for(var i=0;i<state.journal.length;i++) {
            var row=state.journal[i];
            if(row.selectorEnvelopeBinding && row.selectorEnvelopeBinding.modulator.id===record.id) {
                if(entry)throw new BridgeError("E_AMBIGUOUS","Duplicate selector envelope recovery receipt");
                entry=row;
            }
        }
        if(!entry)return;
        var original=resolveLive(entry.id,"selector envelope original instrument"),cut=original.isCutoff;
        verifySelectorEnvelopeJournal(input,entry.selectorEnvelopeBinding,original);
        if(cut!==entry.before || original.isCutoff!==entry.before)
            throw new BridgeError("E_AMBIGUOUS","Selector Cut recovery is not confirmed before own Modulator deletion");
        requirePlan(input);
    }
    function verifyRecoveredEnvelopeCut(input,state,record) {
        // Child collection getters run after complete journal authentication.
        // Their final read must not reopen a Cut dependency onto this creation.
        // This bounded fence is not atomic SDK isolation or a global census.
        for(var i=0;i<state.journal.length;i++) {
            var entry=state.journal[i],binding=entry.envelopeBinding || entry.selectorEnvelopeBinding;
            if(!binding)continue;
            var modulatorId=entry.envelopeBinding?binding.modulatorId:binding.modulator.id;
            if(modulatorId!==record.id)continue;
            var original=resolveLive(entry.id,"recovered envelope original instrument");
            if(original.isCutoff!==entry.before)
                throw new BridgeError("E_AMBIGUOUS","Cut changed at the imminent own Modulator deletion boundary");
            requirePlan(input);
        }
    }
    function verifyStandaloneEnvelopeDeletion(input,state,record) {
        var entry=null;
        for(var i=0;i<state.journal.length;i++) {
            var row=state.journal[i];
            if(row.envelopeBinding && row.envelopeBinding.modulatorId===record.id) {
                if(entry)throw new BridgeError("E_AMBIGUOUS","Duplicate standalone envelope recovery receipt");
                entry=row;
            }
        }
        if(!entry)return;
        var original=resolveLive(entry.id,"standalone envelope original instrument"),cut=original.isCutoff;
        verifyScalarPlacement(entry,original);
        verifyStandaloneEnvelopeJournal(entry,original);
        if(cut!==entry.before || original.isCutoff!==entry.before)
            throw new BridgeError("E_AMBIGUOUS","Standalone Cut recovery is not confirmed before own Modulator deletion");
        requirePlan(input);
    }
    B.addInstrumentAdsr = guarded("addInstrumentAdsr", function (input) {
        var phase="preflight",callStarted=false,ownershipRecorded=false,before=null,after=null,finalCensus=null,returnedId=null;
        try {
        var state = requirePlan(input);
        var instrument = writeGuard(requireRef(input, "instrument"), "instrument");
        var standalone=("event" in input || "beforeGraph" in input || "expectedInstrumentEntity" in input), standaloneBefore=null;
        if("envelopeBatchActiveOnly" in input && (!standalone || !("envelopeBatchGraphs" in input)))
            throw new BridgeError("E_BAD_ARGS","Active-only envelope guard requires its scoped standalone graph cohort");
        if("envelopeBatchGraphs" in input && !standalone)
            throw new BridgeError("E_BAD_ARGS","Envelope batch guards cannot downgrade to selector mode");
        var expectedEntity=standalone?(input.expectedInstrumentEntity===undefined?"SingleSound":input.expectedInstrumentEntity):"SingleSound";
        if(typeof expectedEntity!=="string" || ["SingleSound","MultiSound","EventSound"].indexOf(expectedEntity)<0
                || String(instrument.entity)!==expectedEntity)
            throw new BridgeError("E_BAD_ARGS", "ADSR target must match its exact reviewed instrument entity");
        if (!wasCreated(state,instrument) && (input.expectedCutoff!==true || instrument.isCutoff!==true))
            throw new BridgeError("E_AMBIGUOUS", "existing isCutoff changed after the reviewed Cut source");
        if(standalone) standaloneBefore=standaloneEnvelopePreflight(input,instrument);
        var selectorSource=!standalone && !wasCreated(state,instrument)?selectorEnvelopeSource(instrument):null;
        var originalEnvelopeLinks=standalone?{audioId:instrument.audioFile?String(instrument.audioFile.id):null,
            weightId:instrument.playPercentage?String(instrument.playPercentage.id):null,volume:instrument.volume}:null;
        var fields=["attackMs","releaseMs","initialDb","peakDb","sustainDb","finalDb"];
        var extended=("holdMs" in input || "decayMs" in input);
        if(extended) fields=fields.concat(["holdMs","decayMs"]);
        var propertyFields={attackMs:"attackTime",releaseMs:"releaseTime",holdMs:"holdTime",decayMs:"decayTime",
            initialDb:"initialValue",peakDb:"peakValue",sustainDb:"sustainValue",finalDb:"finalValue"};
        for(var fi=0;fi<fields.length;fi++)
            scalarCatalogValue(propertyFields[fields[fi]],requireFiniteNumber(input,fields[fi]),false);
        if (input.attackMs<0 || input.releaseMs<0 || (extended && (input.holdMs<0 || input.decayMs<0)))
            throw new BridgeError("E_BAD_ARGS", "ADSR times must be non-negative");
        phase="before_census";
        before=readAdsrCreationCensus();
        if(JSON.stringify(before)!==JSON.stringify(readAdsrCreationCensus()))
            throw new BridgeError("E_AMBIGUOUS","ADSR census changed before creation");
        var selectorPrior=selectorSource?selectorEnvelopeModulators(instrument,before):null;
        if(standalone && before.some(function(row){return row.owner===String(instrument.id).toLowerCase();}))
            throw new BridgeError("E_AMBIGUOUS","Standalone AHDSR census found prior target modulation outside its graph");
        requirePlan(input);instrument=writeGuard(requireRef(input,"instrument"),"instrument");
        assertLive(instrument,"the instrument before ADSR creation");
        if(!wasCreated(state,instrument) && instrument.isCutoff!==true)
            throw new BridgeError("E_AMBIGUOUS","Cut state changed before ADSR creation");
        if(standalone) {
            standaloneBefore=standaloneEnvelopePreflight(input,instrument);
            if(JSON.stringify(before)!==JSON.stringify(readAdsrCreationCensus()))
                throw new BridgeError("E_AMBIGUOUS","Standalone AHDSR census changed at the allocation boundary");
        }
        phase="batch_before_allocation";verifyEnvelopeBatchGraphs(input,state);
        if("envelopeBatchGraphs" in input) {
            // Peer readers are not an atomic SDK transaction. Recheck the
            // active original and census after those reads, before allocation.
            standaloneBefore=standaloneEnvelopePreflight(input,instrument);
            if(JSON.stringify(before)!==JSON.stringify(readAdsrCreationCensus()))
                throw new BridgeError("E_AMBIGUOUS","Envelope batch census changed at the allocation boundary");
            requirePlan(input);
        }
        requirePlan(input);
        if(selectorPrior && scalarCanonical(selectorEnvelopeModulators(instrument,readAdsrCreationCensus()))!==scalarCanonical(selectorPrior))
            throw new BridgeError("E_AMBIGUOUS","Selector prior envelopes changed before ADSR allocation");
        if(selectorSource && scalarCanonical(selectorEnvelopeSource(instrument))!==scalarCanonical(selectorSource))
            throw new BridgeError("E_AMBIGUOUS","Selector original source changed before ADSR allocation");
        requirePlan(input);
        phase="add_modulator";callStarted=true;
        var modulator = instrument.addModulator("ADSRModulator", "volume");
        if (!modulator) throw new BridgeError("E_STUDIO_ERROR", "addModulator returned nothing");
        requirePlan(input);phase="prove_ownership";
        if(!GUID_RE.test(String(modulator.id)) || String(modulator.entity)!=="ADSRModulator" || modulator.isValid!==true)
            throw new BridgeError("E_STUDIO_ERROR","Invalid addModulator return identity/type");
        returnedId=String(modulator.id).toLowerCase();after=readAdsrCreationCensus();
        var remaining=[],added=[];
        for(var ai=0;ai<after.length;ai++) {if(after[ai].id===returnedId) added.push(after[ai]);else remaining.push(after[ai]);}
        if(added.length!==1 || !added[0].isValid || added[0].owner!==String(instrument.id).toLowerCase() || added[0].property!=="volume"
                || JSON.stringify(remaining)!==JSON.stringify(before))
            throw new BridgeError("E_STUDIO_ERROR","ADSR return is not the sole new volume modulator; prior identities/targets changed");
        var record = recordCreated(modulator,input);
        ownershipRecorded=true;phase="batch_after_allocation";verifyEnvelopeBatchGraphs(input,state);phase="set_envelope";
        // Keep the existing assignment order and six/eight-field contracts.
        // Stop after the first setter or reader that changes the original
        // project. A later failure must not authorize the remaining writes.
        var assignmentFields=["attackMs","releaseMs"];
        if(extended)assignmentFields=assignmentFields.concat(["holdMs","decayMs"]);
        assignmentFields=assignmentFields.concat(["initialDb","peakDb","sustainDb","finalDb"]);
        for(var wi=0;wi<assignmentFields.length;wi++) {
            requirePlan(input);
            modulator[propertyFields[assignmentFields[wi]]]=requireFiniteNumber(input,assignmentFields[wi]);
            requirePlan(input);
        }
        for(var vi=0;vi<fields.length;vi++) {
            requirePlan(input);
            var envelopeReadback=modulator[propertyFields[fields[vi]]];
            requirePlan(input);
            if(envelopeReadback!==input[fields[vi]])
                throw new BridgeError("E_STUDIO_ERROR", "ADSR setter readback differs: "+fields[vi]);
        }
        phase="set_cutoff";
        if(standalone && (instrument.isCutoff!==true || instrument.volume!==originalEnvelopeLinks.volume
                || (instrument.audioFile?String(instrument.audioFile.id):null)!==originalEnvelopeLinks.audioId
                || (instrument.playPercentage?String(instrument.playPercentage.id):null)!==originalEnvelopeLinks.weightId))
            throw new BridgeError("E_AMBIGUOUS","Standalone AHDSR Cut/audio/weight/volume changed at the scalar boundary");
        // Allocation/setters can have side effects on existing members or
        // non-owning Event targets. Prove the whole original design again
        // BEFORE touching Cut, not only after this existing-field write.
        if(standalone) verifyStandaloneEnvelopeCore(standaloneBefore,input,instrument,modulator,propertyFields,true);
        phase="batch_before_cutoff";verifyEnvelopeBatchGraphs(input,state);phase="set_cutoff";
        if("envelopeBatchGraphs" in input) {
            verifyStandaloneEnvelopeCore(standaloneBefore,input,instrument,modulator,propertyFields,true);
            requirePlan(input);
        }
        requirePlan(input);
        var selectorBinding=null;
        if(selectorSource) {
            selectorBinding={source:selectorSource,modulator:selectorEnvelopeIdentity(modulator),
                census:after,modulators:selectorEnvelopeModulators(instrument,after),expectedProperties:{}};
            for(var sf=0;sf<fields.length;sf++)selectorBinding.expectedProperties[propertyFields[fields[sf]]]=input[fields[sf]];
            var retained=selectorBinding.modulators.filter(function(row){return row.identity.id!==selectorBinding.modulator.id;});
            if(scalarCanonical(retained)!==scalarCanonical(selectorPrior))
                throw new BridgeError("E_AMBIGUOUS","Selector allocation/setters changed prior envelope design");
            verifySelectorEnvelopeJournal(input,selectorBinding,instrument);
        }
        requirePlan(input);
        var cutoffJournal=journalProperty(state, instrument, "isCutoff", false);
        if(selectorBinding && cutoffJournal)cutoffJournal.selectorEnvelopeBinding=selectorBinding;
        if(standalone && cutoffJournal) {
            cutoffJournal.placementProperty="volume";
            cutoffJournal.placement=scalarInstrumentPlacement(standaloneBefore,String(instrument.id),"volume",
                ["SingleSound","EventSound"].indexOf(String(instrument.entity))>=0);
            cutoffJournal.envelopeBinding=standaloneEnvelopeJournalBinding(instrument,modulator,input,propertyFields,standaloneBefore);
        }
        requirePlan(input);
        instrument.isCutoff = false;
        requirePlan(input);
        var cutoffReadback=instrument.isCutoff;
        requirePlan(input);
        if (cutoffReadback !== false) throw new BridgeError("E_STUDIO_ERROR", "isCutoff assignment did not take");
        phase="batch_after_cutoff";verifyEnvelopeBatchGraphs(input,state);
        assertLive(modulator, "the ADSR modulator");
        phase="final_census";finalCensus=readAdsrCreationCensus();
        if(JSON.stringify(finalCensus)!==JSON.stringify(after))
            throw new BridgeError("E_STUDIO_ERROR","ADSR identities/targets changed during envelope writes");
        if(standalone) {phase="standalone_graph_postcondition";
            verifyStandaloneEnvelopeCore(standaloneBefore,input,instrument,modulator,propertyFields);}
        requirePlan(input);
        record.ownershipEvidence={before:before,afterCreation:after,afterEnvelope:finalCensus,newModulatorId:returnedId};
        return record;
        } catch(error) {
            if(callStarted)state.selectorCreationUncertain=true;
            throw new BridgeError(error.code || "E_STUDIO_ERROR","ADSR creation stopped at "+phase+": "+String(error.message || error),
                {phase:phase,returned_id:returnedId,ownership_recorded:ownershipRecorded,before:before,after:after,afterEnvelope:finalCensus,
                    cause_code:error.code || null,cause_detail:error.detail===undefined?null:error.detail,
                    writes_may_have_applied:callStarted,state_uncertain:callStarted});
        }
    });

    B.setEventMaxVoices = guarded("setEventMaxVoices", function (input) {
        var state=requirePlan(input),binding=state.physicalInstanceBinding;
        if(!binding)throw new BridgeError("E_BAD_ARGS","Legacy Event.maxVoices cannot prove a physical instance limit.");
        var data=binding.contract.request;
        if(input.operationId!==binding.operationId||input.event!==data.event||input.mixer!==data.mixer||
            input.value!==data.value||input.expectedCurrent!==data.expected_current||input.contractSha256!==binding.contract.contract_sha256)
            throw new BridgeError("E_BAD_ARGS","Physical call differs from its opening contract.");
        writeGuard(data.event,"event");writeGuard(data.mixer,"physical master");
        var result=binding.controller.apply();
        if(!result.ok)throw new BridgeError("E_STUDIO_ERROR",result.message,result.report);
        return result;
    });

    B.readInstanceLimitReport = guarded("readInstanceLimitReport",function(input){
        return cachedPhysicalSession(input).physicalInstanceBinding.controller.readReport(
            requireString(input,"reportId"),input.offset,input.maxChars);
    });
    B.inspectInstanceLimitReports = guarded("inspectInstanceLimitReports",function(input){
        return cachedPhysicalSession(input).physicalInstanceBinding.controller.inspect();
    });
    B.ackInstanceLimitReport = guarded("ackInstanceLimitReport",function(input){
        return cachedPhysicalSession(input).physicalInstanceBinding.controller.acknowledge(
            requireString(input,"reportId"),input.totalChars,input.reportSha256);
    });

    function createOwnedNamedObject(input,entity,name,parent,relationship,create) {
        var types=entity==="Bank"?["BankFolder","MasterBankFolder"]:
            (entity==="MixerGroup"?["MixerGroup","MixerMaster"]:["EventFolder","MasterEventFolder"]);
        if(types.indexOf(String(parent.entity))===-1)
            throw new BridgeError("E_BAD_ARGS","Named creation parent has the wrong entity");
        if(typeof parent.getItem!=="function")throw new BridgeError("E_STUDIO_ERROR","Parent item lookup unavailable");
        if(parent.getItem(name))throw new BridgeError("E_AMBIGUOUS","Requested name is already occupied; no overwrite");
        var finished=false,originalFolderParent=entity==="EventFolder"?selectorEnvelopeIdentity(parent):null;
        requirePlan(input);
        function checkOriginalFolderParent(obj) {
            if(!originalFolderParent)return;
            if(scalarCanonical(selectorEnvelopeIdentity(parent))!==scalarCanonical(originalFolderParent))
                throw new BridgeError("E_AMBIGUOUS","EventFolder original creation parent changed");
            if(finished && (scalarCanonical(selectorEnvelopeIdentity(obj.folder))!==scalarCanonical(originalFolderParent) ||
                    !obj.folder || obj.folder.id!==originalFolderParent.id || obj.folder.entity!==originalFolderParent.entity || obj.folder.isValid!==true))
                throw new BridgeError("E_AMBIGUOUS","EventFolder original parent changed during final capture");
            requirePlan(input);
        }
        return createOwnedSelectorObject(input,entity,function(){
            writeGuard(String(parent.id),"creation parent");
            if(parent.getItem(name))throw new BridgeError("E_AMBIGUOUS","Requested name appeared before creation");
            checkOriginalFolderParent(null);
            requirePlan(input);
            return create();
        },function(obj){
            assertLive(parent,"creation parent");
            checkOriginalFolderParent(obj);
            if(finished) {
                if(obj.name!==name)throw new BridgeError("E_STUDIO_ERROR","The created name did not take");
                sameSelectorObject(obj[relationship],parent,"created."+relationship);
                sameSelectorObject(parent.getItem(name),obj,"parent.getItem(name)");
                if(relationship==="folder") {
                    exactSelectorMember(parent,"items",obj);
                    var siblings=parent.items,named=0;
                    for(var si=0;si<siblings.length;si++) {
                        if(typeof siblings[si].name!=="string")throw new BridgeError("E_STUDIO_ERROR","Sibling name is unreadable");
                        if(siblings[si].name.toLowerCase()===name.toLowerCase())named++;
                    }
                    if(named!==1)throw new BridgeError("E_AMBIGUOUS","Created name is ambiguous among folder items");
                }
                if(entity==="Event")captureOfficialEventFactorySideEffects(input,obj);
                if(originalFolderParent) {
                    checkOriginalFolderParent(obj);
                    var folderState=requirePlan(input);
                    if(!folderState.createdFolderGuards)folderState.createdFolderGuards={};
                    var guard={name:name,parent:originalFolderParent},old=folderState.createdFolderGuards[obj.id];
                    if(old && scalarCanonical(old)!==scalarCanonical(guard))
                        throw new BridgeError("E_AMBIGUOUS","EventFolder original receipt changed");
                    folderState.createdFolderGuards[obj.id]=guard;
                }
            }
        },function(obj){
            /* Root identity is proved before assigning any name or parent.
               Event name is authored by addEvent and must not be repaired. */
            requirePlan(input);
            if(entity!=="Event"){obj.name=name;requirePlan(input);}
            obj[relationship]=parent;requirePlan(input);finished=true;
        });
    }

    B.createBank = guarded("createBank", function (input) {
        requirePlan(input);
        var name = requireName(input, "name");
        var parent = writeGuard(requireRef(input, "parentFolder"), "parentFolder");
        return createOwnedNamedObject(input,"Bank",name,parent,"folder",function(){
            return studio.project.create("Bank");
        });
    });

    B.createMixerGroup = guarded("createMixerGroup", function (input) {
        requirePlan(input);
        var name = requireName(input, "name");
        /* A mixer group's place in the bus tree is its output, not a folder. That
           is how it acquires a bus:/ path at all -- and since it determines where
           the object lands, it goes through the guard like any other parent. */
        var output = writeGuard(requireRef(input, "output"), "output");
        return createOwnedNamedObject(input,"MixerGroup",name,output,"output",function(){
            return studio.project.create("MixerGroup");
        });
    });

    /* Test-only CommandSound authoring probe. Creates exactly one CommandSound
       through the generic factory and mounts it on the declared probe Event's
       action-track MultiSound (the UI-sampled command-event structure:
       Event.parameters -> ActionSheet.modules -> MultiSound.sounds). commandType
       accepts only the two evidence-backed values (0=Start, 1=Stop); every other
       integer is refused rather than explored blindly. The creation is recorded
       in the plan journal like any other creation, so abortPlan removes it with
       the same ownership/rollback proofs. This probe proves factory/mount/setter
       mechanics only; it does not claim runtime Start/Stop behavior. */
    B.createCommandSound = guarded("createCommandSound", function (input) {
        requireExactFields(input, ["event", "commandType", "name", "commandTarget", "targetValue",
            "planId", "operationId"], "CommandSound creation");
        var state = requirePlan(input);
        var event = writeGuard(requireRef(input, "event"), "event");
        if (String(event.entity) !== "Event")
            throw new BridgeError("E_BAD_ARGS", "event must resolve to an Event.");
        var commandType = input.commandType;
        if (typeof commandType !== "number" || !isFinite(commandType) ||
                Math.floor(commandType) !== commandType || (commandType !== 0 && commandType !== 1))
            throw new BridgeError("E_BAD_ARGS",
                "commandType must be exactly 0 (Start) or 1 (Stop); other enum values are unverified.");
        var name = requireName(input, "name");
        /* The optional command target. Assigning the ToOne commandTarget also
           changes the target's inverse commandSounds membership, so the target
           is a modified object: it goes through writeGuard like any other
           declared write target, never through the command Event's grant.
           CommandTarget is abstract in the model document, so the type gate is
           the live isOfType("CommandTarget") predicate the read-side consumer
           reader already relies on -- not a guessed concrete entity list. */
        var hasTarget = Object.prototype.hasOwnProperty.call(input, "commandTarget");
        var target = null;
        if (hasTarget) {
            target = writeGuard(requireRef(input, "commandTarget"), "commandTarget");
            if (typeof target.isOfType !== "function" || target.isOfType("CommandTarget") !== true)
                throw new BridgeError("E_BAD_ARGS",
                    "commandTarget must resolve to a live CommandTarget.");
            if (String(target.id) === String(event.id))
                throw new BridgeError("E_BAD_ARGS",
                    "commandTarget must not be the command's own owning Event.");
        }
        /* targetValue is written as the literal native Double the reviewer
           supplied. No integer/enum meaning is decoded here: the documented
           Command Instrument reference supplies no targetValue mapping for
           Start/Stop, and the read-side command_configuration check is equally
           literal. Absent means the factory default 0. */
        var hasValue = Object.prototype.hasOwnProperty.call(input, "targetValue");
        var targetValue = hasValue ? input.targetValue : 0;
        if (typeof targetValue !== "number" || !isFinite(targetValue))
            throw new BridgeError("E_BAD_ARGS", "targetValue must be a finite number.");
        /* Locate the action-track MultiSound through the Event's existing
           CommandSound anchor chain (verified against the UI-authored sample
           graph): CommandSound.owner -> MultiSound, MultiSound.parameter ->
           ActionSheet, MultiSound.audioTrack -> MasterTrack, and
           MasterTrack.event -> owning Event. Script-created Events expose no
           reachable ActionSheet (event.parameters is a ParameterProxy
           collection, not the persisted ActionSheet object), so creation
           requires an existing CommandSound as the anchor. This bounds the
           operation to "add a CommandSound to an existing action track". */
        function actionHolder() {
            requirePlan(input);
            var existing = studio.project.model.CommandSound.findInstances({includeDerivedTypes: false});
            if (!existing || typeof existing.length !== "number")
                throw new BridgeError("E_STUDIO_ERROR", "CommandSound census unavailable");
            var anchor = null;
            for (var i = 0; i < existing.length; i++) {
                var candidate = existing[i];
                if (!candidate || String(candidate.entity) !== "CommandSound" || candidate.isValid !== true)
                    continue;
                var owner = candidate.owner;
                if (!owner || String(owner.entity) !== "MultiSound" || owner.isValid !== true)
                    continue;
                var sheet = owner.parameter;
                var track = owner.audioTrack;
                if (!sheet || String(sheet.entity) !== "ActionSheet" || sheet.isValid !== true)
                    continue;
                if (!track || String(track.entity) !== "MasterTrack" || track.isValid !== true)
                    continue;
                var trackEvent = track.event;
                if (trackEvent && String(trackEvent.id) === String(event.id)) {
                    if (anchor && String(anchor.id) !== String(owner.id))
                        throw new BridgeError("E_AMBIGUOUS",
                            "Target Event has multiple action-track MultiSound containers");
                    anchor = owner;
                }
            }
            if (!anchor)
                throw new BridgeError("E_STUDIO_ERROR",
                    "Target Event has no existing CommandSound-anchored action track; " +
                    "script-created Events have no reachable ActionSheet (event.parameters " +
                    "is a ParameterProxy collection, not the persisted ActionSheet object)");
            return anchor;
        }
        var holder = actionHolder();
        var beforeSounds = [];
        (function(){var sounds=holder.sounds||[];for(var i=0;i<sounds.length;i++)beforeSounds.push(String(sounds[i].id).toLowerCase());})();
        beforeSounds.sort();
        function requireSounds(expected) {
            var sounds=holder.sounds,now=[];
            if(!sounds || typeof sounds.length!=="number")
                throw new BridgeError("E_STUDIO_ERROR","Action-track sounds are unreadable");
            for(var i=0;i<sounds.length;i++)now.push(String(sounds[i].id).toLowerCase());
            now.sort();
            if(JSON.stringify(now)!==JSON.stringify(expected))
                throw new BridgeError("E_STUDIO_ERROR","Action-track MultiSound membership changed unexpectedly");
        }
        /* The target's inverse ToMany membership is the second half of the
           reference write. It is read before the creation and required to move
           by exactly the one new command, so a reference that silently
           detaches or replaces another command fails closed. */
        function targetCommandIds() {
            if (!hasTarget) return null;
            var members = target.commandSounds, ids = [], seen = {};
            if (!members || typeof members.length !== "number" || members.length < 0 ||
                    members.length > 10000 || Math.floor(members.length) !== members.length)
                throw new BridgeError("E_STUDIO_ERROR", "CommandTarget.commandSounds is unreadable");
            for (var i = 0; i < members.length; i++) {
                var member = members[i], memberId = member && String(member.id).toLowerCase();
                if (!member || member.isValid !== true || String(member.entity) !== "CommandSound" ||
                        !GUID_RE.test(memberId) || seen[memberId])
                    throw new BridgeError("E_STUDIO_ERROR",
                        "CommandTarget.commandSounds has an invalid or duplicate member");
                seen[memberId] = true; ids.push(memberId);
            }
            return ids.sort();
        }
        var beforeTargetSounds = targetCommandIds();
        function requireTargetSounds(expected) {
            if (!hasTarget) return;
            if (JSON.stringify(targetCommandIds()) !== JSON.stringify(expected))
                throw new BridgeError("E_STUDIO_ERROR",
                    "CommandTarget.commandSounds membership changed unexpectedly");
        }
        var attached = false, finished = false;
        var result = createOwnedSelectorObject(input, "CommandSound", function () {
            actionHolder();
            requireSounds(beforeSounds);
            requireTargetSounds(beforeTargetSounds);
            requirePlan(input);
            return studio.project.create("CommandSound");
        }, function (sound) {
            actionHolder();
            if (attached) {
                requireSounds(beforeSounds.concat([String(sound.id).toLowerCase()]).sort());
                sameSelectorObject(sound.owner, holder, "sound.owner");
            }
            if (finished) {
                if (sound.commandType !== commandType)
                    throw new BridgeError("E_STUDIO_ERROR", "commandType did not take: expected " +
                        commandType + ", read back " + String(sound.commandType));
                if (sound.targetValue !== targetValue)
                    throw new BridgeError("E_STUDIO_ERROR", "New CommandSound has unexpected targetValue: expected " +
                        targetValue + ", read back " + String(sound.targetValue));
                if (sound.name !== name)
                    throw new BridgeError("E_STUDIO_ERROR", "CommandSound name did not take");
                if (hasTarget) {
                    sameSelectorObject(sound.commandTarget, target, "sound.commandTarget");
                    requireTargetSounds(beforeTargetSounds.concat([String(sound.id).toLowerCase()]).sort());
                    exactSelectorMember(target, "commandSounds", sound);
                } else if (sound.commandTarget !== null) {
                    throw new BridgeError("E_STUDIO_ERROR",
                        "CommandSound acquired a command target this operation did not request");
                }
            } else {
                requireTargetSounds(beforeTargetSounds);
            }
        }, function (sound) {
            /* finish: the reviewed scalar and name, after initialization proved
               ownership (same ordering as the EventSound constructor). */
            actionHolder();
            requirePlan(input);
            sound.commandType = commandType;
            requirePlan(input);
            if (hasValue){sound.targetValue = targetValue;requirePlan(input);}
            if (hasTarget){sound.commandTarget = target;requirePlan(input);}
            sound.name = name;requirePlan(input);
            finished = true;
        }, function (sound) {
            /* initializeRequired: the detached factory returns an invalid,
               fully unlinked instrument (official evidence: create succeeds but
               the plain path rejects its identity at prove_ownership). Mounting
               assigns the ToOne owner, the inverse of MultiSound.sounds, which
               makes the instrument valid exactly like the playlist SingleSound
               initializer. */
            actionHolder();
            requirePlan(input);sound.owner = holder;requirePlan(input);
            attached = true;
            requirePlan(input);
            sameSelectorObject(sound.owner, holder, "sound.owner");
            exactSelectorMember(holder, "sounds", sound);
        });
        return result;
    });

    B.assignToBank = guarded("assignToBank", function (input) {
        var state=requirePlan(input);
        var event = writeGuard(requireRef(input, "event"), "event");
        var bank = resolveLive(requireRef(input, "bank"), "bank");
        if(String(event.entity)!=="Event" || String(bank.entity)!=="Bank") throw new BridgeError("E_BAD_ARGS","Assignment requires Event and Bank");
        var beforeIds=bankIds(event), expectedIds=[];
        if("expectedBanks" in input) {
            if(Object.prototype.toString.call(input.expectedBanks)!=="[object Array]") throw new BridgeError("E_BAD_ARGS","expectedBanks must be an array");
            for(var ei=0;ei<input.expectedBanks.length;ei++) {
                var expectedBank=resolveLive(String(input.expectedBanks[ei]),"expectedBanks");
                if(String(expectedBank.entity)!=="Bank" || expectedIds.indexOf(String(expectedBank.id))!==-1)
                    throw new BridgeError("E_BAD_ARGS","expectedBanks must contain unique Bank objects");
                expectedIds.push(String(expectedBank.id));
            }
            expectedIds.sort();
            if(JSON.stringify(expectedIds)!==JSON.stringify(beforeIds)) throw new BridgeError("E_AMBIGUOUS","Bank membership changed after preview");
        }
        var bankPath = pathOf(bank);
        if(input.beforeGraph!==undefined && scalarCanonical(scalarGraphCore(input.beforeGraph,true))!==
                scalarCanonical(scalarGraphCore(readEventGraph(String(event.id),10000),false)))
            throw new BridgeError("E_AMBIGUOUS","Bank Event graph changed immediately before assignment.");
        function confirmBankLeaf() {
            if(input.bankLeaf===undefined)return;
            var leaf=readEventGraph(String(bank.id),1,true);
            if(leaf.complete!==true || leaf.truncated!==false || leaf.problems.length ||
                    scalarCanonical(leaf.node)!==scalarCanonical(input.bankLeaf))
                throw new BridgeError("E_AMBIGUOUS","Bank leaf changed from the reviewed projection.");
        }
        confirmBankLeaf();
        requirePlan(input);

        var before = [];
        var current = event.banks || [];
        for (var i = 0; i < current.length; i++) {
            before.push(pathOf(current[i]));
        }
        if(input.beforeGraph!==undefined && scalarCanonical(scalarGraphCore(input.beforeGraph,true))!==
                scalarCanonical(scalarGraphCore(readEventGraph(String(event.id),10000),false)))
            throw new BridgeError("E_AMBIGUOUS","Bank Event graph changed after destination-leaf reads.");
        var finalBankIds=bankIds(event);
        requirePlan(input);
        if(JSON.stringify(finalBankIds)!==JSON.stringify(beforeIds))
            throw new BridgeError("E_AMBIGUOUS","Bank membership changed immediately before assignment.");
        var already = beforeIds.indexOf(String(bank.id))!==-1;
        if (!already) {
            if(!wasCreated(state,event)) {
                if(!event.relationships.banks || typeof event.relationships.banks.remove!=="function")
                    throw new BridgeError("E_BAD_ARGS","Bank relationship cannot be journaled for recovery");
                state.journal.push({kind:"bank_addition",id:String(event.id),property:"banks",bankId:String(bank.id),
                    beforeIds:beforeIds.slice(),afterIds:beforeIds.concat([String(bank.id)]).sort()});
            }
            /* add, never "=": measured, assigning to a ToMany with the equals
               operator neither throws nor changes anything, which is worse than
               an error because the caller would believe it worked. */
            requirePlan(input);
            event.relationships.banks.add(bank);
            requirePlan(input);
        }
        confirmBankLeaf();
        var after = [];
        var updated = event.banks || [];
        for (var k = 0; k < updated.length; k++) {
            after.push(pathOf(updated[k]));
        }
        var confirmed = false;
        for (var m = 0; m < after.length; m++) {
            if (after[m] === bankPath) {
                confirmed = true;
                break;
            }
        }
        if (!confirmed) {
            throw new BridgeError("E_STUDIO_ERROR", "The bank assignment did not take.");
        }
        var wantedIds=already?beforeIds:beforeIds.concat([String(bank.id)]).sort(), afterIds=bankIds(event);
        requirePlan(input);
        if(JSON.stringify(afterIds)!==JSON.stringify(wantedIds)) throw new BridgeError("E_STUDIO_ERROR","Bank assignment changed unexpected memberships");
        return { event: pathOf(event), bank: bankPath, before: before, after: after, alreadyAssigned: already,
            changed:!already,beforeIds:beforeIds,afterIds:afterIds };
    });

    B.routeEventOutput = guarded("routeEventOutput", function (input) {
        requirePlan(input);
        var event = resolveLive(requireRef(input, "event"), "event");
        var bus = resolveLive(requireRef(input, "bus"), "bus");
        var mixerInput = event.mixerInput;
        if (!mixerInput) {
            throw new BridgeError("E_STUDIO_ERROR", "This event has no mixer input.");
        }
        var previous=mixerInput.output;
        function routeIdentity(object) {
            var originalId=object && object.id, originalEntity=object && object.entity;
            var identity=referenceJournalIdentity(object);
            requirePlan(input);
            if(typeof originalId!=="string" || typeof originalEntity!=="string" ||
                    identity.id!==originalId || identity.entity!==originalEntity ||
                    !referenceValueMatches(object,identity))
                throw new BridgeError("E_AMBIGUOUS","Routing endpoint changed during identity inspection.");
            return identity;
        }
        var eventIdentity=routeIdentity(event), inputIdentity=routeIdentity(mixerInput),
            beforeIdentity=routeIdentity(previous), busIdentity=routeIdentity(bus);
        if(eventIdentity.entity!=="Event" || ["MixerGroup","MixerMaster"].indexOf(busIdentity.entity)<0 ||
                ["MixerGroup","MixerMaster"].indexOf(beforeIdentity.entity)<0)
            throw new BridgeError("E_AMBIGUOUS","Routing endpoints have unsupported types.");
        // Studio can expose an unnamed MixerInput through the Event and a
        // named proxy through lookup. Bind the two views separately. Never
        // accept two conflicting concrete paths, or a change to either view.
        var lookupInput=routeIdentity(resolveLive(inputIdentity.id,"routing input"));
        if(lookupInput.id!==inputIdentity.id || lookupInput.entity!==inputIdentity.entity ||
                (lookupInput.path!==lookupInput.id && inputIdentity.path!==inputIdentity.id &&
                 lookupInput.path!==inputIdentity.path))
            throw new BridgeError("E_AMBIGUOUS","Routing input proxy identity/path changed.");
        // Studio derives the input path from its current bus and the Event name.
        // Project only that exact transition, never adopt a post-setter path.
        var leaf=eventIdentity.path.slice(eventIdentity.path.lastIndexOf("/")+1);
        function projectedInput(original,output) {
            if(output.id===beforeIdentity.id || original.entity!=="MixerInput" ||
                    !leaf || eventIdentity.path.indexOf("event:/")!==0 ||
                    beforeIdentity.path.indexOf("bus:/")!==0 || output.path.indexOf("bus:/")!==0)
                return original;
            function under(path){return path+(path.slice(-1)==="/"?"":"/")+leaf;}
            if(original.path!==under(beforeIdentity.path))return original;
            return {id:original.id,entity:original.entity,path:under(output.path)};
        }
        function confirmRoute(currentIdentity) {
            var identities=[eventIdentity,projectedInput(lookupInput,currentIdentity),beforeIdentity,busIdentity];
            for(var pass=0;pass<2;pass++)for(var ri=0;ri<identities.length;ri++) {
                var expected=identities[ri];
                var live=resolveLive(expected.id,"routing endpoint");
                var observed=routeIdentity(live), fields=["id","entity","path"];
                for(var fi=0;fi<fields.length;fi++)if(observed[fields[fi]]!==expected[fields[fi]])
                    throw new BridgeError("E_AMBIGUOUS","Routing endpoint identity/path changed.",{
                        endpoint:["event","mixerInput","previousOutput","targetBus"][ri],
                        field:fields[fi],pass:pass+1});
                if(ri===1 && scalarCanonical(routeIdentity(event.mixerInput))!==scalarCanonical(projectedInput(inputIdentity,currentIdentity)))
                    throw new BridgeError("E_AMBIGUOUS","Event mixer input identity/path changed.",{
                        endpoint:"event.mixerInput",field:"identity_or_path",pass:pass+1});
            }
            var currentInput=event.mixerInput;
            requirePlan(input);
            if(!referenceValueMatches(currentInput,inputIdentity))
                throw new BridgeError("E_AMBIGUOUS","Original Event mixer input changed.");
            var currentOutput=mixerInput.output;
            requirePlan(input);
            if(!referenceValueMatches(currentOutput,currentIdentity))
                throw new BridgeError("E_AMBIGUOUS","Routing current output changed after inspection.");
            if(!referenceValueMatches(event,eventIdentity) || !referenceValueMatches(mixerInput,inputIdentity) ||
                    !referenceValueMatches(previous,beforeIdentity) || !referenceValueMatches(bus,busIdentity))
                throw new BridgeError("E_AMBIGUOUS","Routing endpoint changed during the final current-output read.");
            requirePlan(input);
        }
        var before = pathOf(previous), wanted=pathOf(bus), eventPath=pathOf(event);
        if(!referenceValueMatches(writeGuard(requireRef(input,"event"),"event"),eventIdentity))
            throw new BridgeError("E_AMBIGUOUS","Original routing Event changed.");
        confirmRoute(beforeIdentity);
        /* bus is a resolved live object by construction. Assigning a string, null
           or undefined here would silently clear the routing instead of failing,
           which is why resolveLive throws rather than returning something falsy. */
        var changed=beforeIdentity.id!==busIdentity.id;
        requirePlan(input);
        var state=requirePlan(input);
        if(changed && wasCreated(state,event)) {
            // The factory receipt proves the original output. Restore it before
            // the created-object census, including a setter that threw after writing.
            state.journal.push({kind:"created_route",id:eventIdentity.id,property:"output",
                before:beforeIdentity.id,written:busIdentity.id,restoreRoute:function(abortInput) {
                    requirePlan(abortInput);
                    if(!wasCreated(state,event))
                        throw new BridgeError("E_AMBIGUOUS","Route owner is not a creation of this plan.");
                    var current=mixerInput.output;
                    if(referenceValueMatches(current,busIdentity)) {
                        confirmRoute(busIdentity);
                        requirePlan(abortInput);
                        mixerInput.output=previous;
                    }
                    confirmRoute(beforeIdentity);
                    return {id:eventIdentity.id,property:"output",before:beforeIdentity.id,
                        after:beforeIdentity.id,result:"restored"};
                }});
        }
        if(changed) mixerInput.output = bus;
        requirePlan(input);
        var after = pathOf(mixerInput.output);
        confirmRoute(busIdentity);
        if (after !== wanted) {
            throw new BridgeError(
                "E_STUDIO_ERROR",
                "The routing did not take.",
                { wanted: wanted, got: after }
            );
        }
        return { event: eventPath, before: before, after: after, changed: changed };
    });

    function referenceValueMatches(object,identity) {
        return !!(object && identity && object.isValid===true && typeof object.id==="string" &&
            object.id===identity.id && object.entity===identity.entity);
    }
    function referenceJournalIdentity(object) {
        if(!object || object.isValid!==true || typeof object.id!=="string" || !object.id ||
                typeof object.entity!=="string" || !object.entity || typeof object.getPath!=="function")
            throw new BridgeError("E_AMBIGUOUS","Reference journal endpoint identity is unreadable.");
        var path=object.getPath();
        if(path!==null && path!==undefined && typeof path!=="string")
            throw new BridgeError("E_AMBIGUOUS","Reference journal endpoint path is unreadable.");
        return {id:object.id,entity:object.entity,path:path || object.id};
    }
    function verifyReferenceJournalIdentities(entry) {
        var identities=[entry.eventIdentity,entry.sourceIdentity,entry.beforeIdentity,entry.writtenIdentity];
        // Recheck the cohort: a later endpoint reader must not invalidate an
        // earlier match. This is a bounded fence, not atomic SDK isolation.
        for(var pass=0;pass<2;pass++)for(var i=0;i<identities.length;i++) {
            var expected=identities[i];
            if(!expected || scalarCanonical(referenceJournalIdentity(resolveLive(expected.id,"reference journal endpoint")))!==scalarCanonical(expected))
                throw new BridgeError("E_AMBIGUOUS","Reference journal endpoint identity/path changed; restoration refused.");
        }
    }
    function verifyReferenceJournalOwner(entry) {
        verifyReferenceJournalIdentities(entry);
        var event=resolveLive(entry.eventId,"reference journal Event");
        if(String(event.entity)!=="Event")throw new BridgeError("E_AMBIGUOUS","Reference journal Event changed type.");
        if(entry.ownerChain) {
            var core=scalarGraphCore(readEventGraph(entry.eventId,10000),false);
            if(scalarCanonical(referenceInstrumentOwnership(core,entry.id))!==scalarCanonical(entry.ownerChain))
                throw new BridgeError("E_AMBIGUOUS","Reference ownership changed; restoration refused.");
        } else if(!event.mixerInput||String(event.mixerInput.id)!==entry.id)
            throw new BridgeError("E_AMBIGUOUS","Reference mixer input changed; restoration refused.");
        verifyReferenceJournalIdentities(entry);
    }
    function referenceInstrumentOwnership(core,id) {
        var nodes={},seen={},chain=[],edges=core.edges;
        for(var ni=0;ni<core.nodes.length;ni++)nodes[core.nodes[ni].id]=core.nodes[ni];
        function targets(source,field) {return edges.filter(function(e){return e.source===source&&e.relationship===field;}).map(function(e){return e.target;});}
        function structuralIncoming(target) {
            var weights=targets(target,"playPercentage"),inverse=edges.filter(function(e){
                return e.target===target&&e.relationship==="sound"&&nodes[e.source].entity==="PlayPercentage";
            }).map(function(e){return e.source;});
            if(weights.length||inverse.length) {
                var owners=targets(target,"owner"),weight=weights[0],parent=owners[0];
                if(["SingleSound","EventSound","MultiSound"].indexOf(nodes[target].entity)<0||weights.length!==1||owners.length!==1||
                        !nodes[parent]||nodes[parent].entity!=="MultiSound"||scalarCanonical(inverse)!==scalarCanonical(weights))
                    throw new BridgeError("E_TARGET_NOT_DECLARED","Playlist weight inverse has ambiguous child or owner.");
                var parents=edges.filter(function(e){return e.target===weight&&["playPercentages","playPercentage"].indexOf(e.relationship)>=0;
                }).map(function(e){return JSON.stringify([e.source,e.relationship]);}).sort();
                if(!nodes[weight]||nodes[weight].entity!=="PlayPercentage"||scalarCanonical(targets(weight,"owner"))!==scalarCanonical([parent])||
                        scalarCanonical(targets(weight,"sound"))!==scalarCanonical([target])||
                        targets(parent,"playPercentages").filter(function(v){return v===weight;}).length!==1||
                        scalarCanonical(parents)!==scalarCanonical([JSON.stringify([parent,"playPercentages"]),JSON.stringify([target,"playPercentage"])].sort()))
                    throw new BridgeError("E_TARGET_NOT_DECLARED","Playlist weight inverse is not uniquely reciprocal.");
            }
            return edges.filter(function(e){return e.target===target&&["modules","sounds","sound"].indexOf(e.relationship)>=0&&
                !(e.relationship==="sound"&&inverse.indexOf(e.source)>=0);});
        }
        while(true) {
            if(seen[id]||chain.length>=64||!nodes[id])throw new BridgeError("E_TARGET_NOT_DECLARED","Reference ownership is cyclic, missing or excessive.");
            seen[id]=true;
            if(["SingleSound","EventSound","MultiSound","SoundScatterer"].indexOf(nodes[id].entity)<0)
                throw new BridgeError("E_TARGET_NOT_DECLARED","Unsupported reference ownership entity.");
            var owners=targets(id,"owner"),scatterers=targets(id,"scattererOwner"),tracks=targets(id,"audioTrack"),sheets=targets(id,"parameter");
            if(owners.length||scatterers.length) {
                if(tracks.length||sheets.length||(owners.length&&scatterers.length))
                    throw new BridgeError("E_TARGET_NOT_DECLARED","Conflicting reference ownership placement.");
                var parents=owners.length?owners:scatterers,parent=parents[0],field=owners.length?"sounds":"sound";
                if(parents.length!==1||!nodes[parent]||
                        (owners.length?nodes[parent].entity!=="MultiSound":nodes[id].entity!=="MultiSound"||nodes[parent].entity!=="SoundScatterer"))
                    throw new BridgeError("E_TARGET_NOT_DECLARED","Invalid reciprocal reference owner type.");
                var incoming=structuralIncoming(id);
                if(targets(parent,field).filter(function(value){return value===id;}).length!==1||incoming.length!==1||incoming[0].source!==parent||incoming[0].relationship!==field)
                    throw new BridgeError("E_TARGET_NOT_DECLARED","Reference membership is not uniquely reciprocal.");
                var entry={id:id,entity:nodes[id].entity,path:nodes[id].path,parent:parent,relationship:field};
                var entryWeights=targets(id,"playPercentage");
                if(entryWeights.length) {
                    var entryWeight=nodes[entryWeights[0]];
                    entry.playlist_weight={id:entryWeight.id,entity:entryWeight.entity,path:entryWeight.path,owner:parent,sound:id};
                }
                if(nodes[id].entity==="MultiSound")entry.playlist_sound_ids=scalarPlaylistOrder(core,id);
                chain.push(entry);id=parent;continue;
            }
            var placement=requireSheetInstrumentPlacement(core,id);
            chain.push({id:id,entity:nodes[id].entity,path:nodes[id].path,event:core.event.id,track:placement.trackId,sheet:placement.sheetId,sheet_entity:placement.sheetEntity});
            if(nodes[id].entity==="MultiSound")chain[chain.length-1].playlist_sound_ids=scalarPlaylistOrder(core,id);
            return chain;
        }
    }
    function commandTargetSoundIds(owner) {
        var members = owner.commandSounds, ids = [], seen = {};
        if (!members || typeof members.length !== "number" || members.length < 0 ||
                members.length > 10000 || Math.floor(members.length) !== members.length)
            throw new BridgeError("E_STUDIO_ERROR", "CommandTarget.commandSounds is unreadable");
        for (var i = 0; i < members.length; i++) {
            var member = members[i], memberId = member && String(member.id).toLowerCase();
            if (!member || member.isValid !== true || String(member.entity) !== "CommandSound" ||
                    !GUID_RE.test(memberId) || seen[memberId])
                throw new BridgeError("E_STUDIO_ERROR",
                    "CommandTarget.commandSounds has an invalid or duplicate member");
            seen[memberId] = true; ids.push(memberId);
        }
        return ids.sort();
    }
    function referenceGraphContent(core,previous,destination,relationship) {
        var allowed=relationship==="audioFile"?["AudioFile"]
            :(relationship==="commandTarget"?["Event","Snapshot","GameParameter"]
            :["MixerGroup","MixerMaster"]);
        return scalarCanonical({event:core.event,graph_version:core.graph_version,edges:core.edges,nodes:core.nodes.filter(function(row){
            if(row.id!==String(previous.id)&&row.id!==String(destination.id))return true;
            if(allowed.indexOf(row.entity)<0)throw new BridgeError("E_AMBIGUOUS","Reference leaf type changed.");
            return false;
        })});
    }
    B.setReference = guarded("setReference", function (input) {
        var state=requirePlan(input), target=writeGuard(requireRef(input,"ref"),"ref");
        var event=resolveLive(requireRef(input,"event"),"event");
        var destination=resolveLive(requireRef(input,"value"),"value");
        var previous=resolveLive(requireRef(input,"expectedCurrent"),"expectedCurrent");
        var relationship=requireString(input,"relationship"), actual=target;
        if (String(event.entity)!=="Event") throw new BridgeError("E_BAD_ARGS","Reference owner must be Event");
        if (relationship==="output") {
            if (String(target.id)!==String(event.id) || ["MixerGroup","MixerMaster"].indexOf(String(destination.entity))===-1
                    || ["MixerGroup","MixerMaster"].indexOf(String(previous.entity))===-1)
                throw new BridgeError("E_BAD_ARGS","Output requires the exact Event and live Bus references");
            actual=event.mixerInput;
            if (!actual || !isLive(actual)) throw new BridgeError("E_BAD_ARGS","Event has no live mixer input");
        } else if (relationship==="audioFile") {
            if (String(target.entity)!=="SingleSound" || String(destination.entity)!=="AudioFile" || String(previous.entity)!=="AudioFile")
                throw new BridgeError("E_BAD_ARGS","audioFile requires SingleSound and live AudioFile references");
        } else if (relationship==="commandTarget") {
            if (String(target.entity)!=="CommandSound")
                throw new BridgeError("E_BAD_ARGS","commandTarget requires a CommandSound source");
            destination=writeGuard(requireRef(input,"value"),"value");
            previous=writeGuard(requireRef(input,"expectedCurrent"),"expectedCurrent");
            if (typeof destination.isOfType!=="function" || destination.isOfType("CommandTarget")!==true
                    || typeof previous.isOfType!=="function" || previous.isOfType("CommandTarget")!==true)
                throw new BridgeError("E_BAD_ARGS","commandTarget must resolve to a live CommandTarget.");
            if (String(destination.id)===String(event.id) || String(previous.id)===String(event.id))
                throw new BridgeError("E_BAD_ARGS","commandTarget must not be the command's own owning Event.");
        } else throw new BridgeError("E_BAD_ARGS","Reference field is not whitelisted");
        var referenceIdentities={eventIdentity:referenceJournalIdentity(event),sourceIdentity:referenceJournalIdentity(actual),
            beforeIdentity:referenceJournalIdentity(previous),writtenIdentity:referenceJournalIdentity(destination)};
        var referenceBefore=scalarGraphCore(readEventGraph(String(event.id),10000),false);
        var ownerChain=relationship==="audioFile"?referenceInstrumentOwnership(referenceBefore,String(target.id)):null;
        var reviewed=scalarGraphCore(input.beforeGraph,true);
        if(scalarCanonical(referenceBefore)!==scalarCanonical(reviewed))
            throw new BridgeError("E_AMBIGUOUS","Reference Event graph changed immediately before writing.");
        var referenceLinks=referenceBefore.edges.filter(function(e){return e.source===String(target.id)&&e.relationship===relationship;});
        if(referenceLinks.length!==1||referenceLinks[0].target!==String(previous.id))
            throw new BridgeError("E_AMBIGUOUS","Reference graph/current disagree before writing.");
        var referenceNodes=referenceBefore.nodes.filter(function(n){return n.id===String(target.id);});
        if(referenceNodes.length!==1||referenceNodes[0].entity!==String(target.entity)||
                referenceNodes[0].path!==(pathOf(target)||String(target.id))||
                (relationship==="audioFile"&&(referenceNodes[0].audioFileId!==String(previous.id)||referenceNodes[0].audioFile!==(pathOf(previous)||String(previous.id)))))
            throw new BridgeError("E_AMBIGUOUS","Reference source identity or audio projection disagrees before writing.");
        var current=actual[relationship];
        if (!current || String(current.id)!==String(previous.id)) throw new BridgeError("E_AMBIGUOUS","Reference changed after preview");
        var beforePreviousSounds=null, beforeDestinationSounds=null;
        if (relationship==="commandTarget") {
            beforePreviousSounds=commandTargetSoundIds(previous);
            beforeDestinationSounds=commandTargetSoundIds(destination);
            var currentSoundId=String(target.id).toLowerCase();
            if (beforePreviousSounds.indexOf(currentSoundId)<0)
                throw new BridgeError("E_AMBIGUOUS","CommandTarget.commandSounds does not currently include this CommandSound.");
            if (String(previous.id)!==String(destination.id) && beforeDestinationSounds.indexOf(currentSoundId)>=0)
                throw new BridgeError("E_AMBIGUOUS","Destination CommandTarget.commandSounds already includes this CommandSound.");
        }
        function confirmReferenceLeaf() {
            if(input.referenceLeaf===undefined)return;
            var observed=readEventGraph(String(destination.id),1,true);
            if(!observed || observed.complete!==true || observed.truncated!==false || observed.problems.length ||
                    scalarCanonical(observed.node)!==scalarCanonical(input.referenceLeaf))
                throw new BridgeError("E_AMBIGUOUS","Reference destination leaf changed from the reviewed projection.");
        }
        confirmReferenceLeaf();
        var finalReferenceBefore=scalarGraphCore(readEventGraph(String(event.id),10000),false);
        if(scalarCanonical(finalReferenceBefore)!==scalarCanonical(referenceBefore))
            throw new BridgeError("E_AMBIGUOUS","Reference Event graph changed after destination-leaf reads.");
        current=actual[relationship];
        requirePlan(input);
        var referenceJournal={kind:"reference",id:String(actual.id),property:relationship,beforeId:String(previous.id),writtenId:String(destination.id),
            eventId:String(event.id),ownerChain:ownerChain,eventIdentity:referenceIdentities.eventIdentity,
            sourceIdentity:referenceIdentities.sourceIdentity,beforeIdentity:referenceIdentities.beforeIdentity,
            writtenIdentity:referenceIdentities.writtenIdentity};
        verifyReferenceJournalOwner(referenceJournal);
        current=actual[relationship];
        verifyReferenceJournalIdentities(referenceJournal);
        current=actual[relationship];
        requirePlan(input);
        if(!referenceValueMatches(current,referenceIdentities.beforeIdentity))
            throw new BridgeError("E_AMBIGUOUS","Reference changed immediately before assignment.");
        if (String(current.id)===String(destination.id)) return {id:String(target.id),changed:false,before:String(current.id),after:String(current.id)};
        state.journal.push(referenceJournal);
        requirePlan(input);
        actual[relationship]=destination;
        requirePlan(input);
        var after=actual[relationship];
        requirePlan(input);
        if (!after || !isLive(after) || String(after.id)!==String(destination.id)) throw new BridgeError("E_STUDIO_ERROR","Reference assignment did not take");
        if (relationship==="commandTarget") {
            sameSelectorObject(after, destination, "sound.commandTarget");
            var movedSoundId=String(target.id).toLowerCase();
            function withoutSound(ids, id) {
                var next=[];
                for (var wi=0; wi<ids.length; wi++) if (ids[wi]!==id) next.push(ids[wi]);
                return next;
            }
            var expectPrev=withoutSound(beforePreviousSounds, movedSoundId);
            var expectDest=beforeDestinationSounds.concat([movedSoundId]).sort();
            if (JSON.stringify(commandTargetSoundIds(previous))!==JSON.stringify(expectPrev))
                throw new BridgeError("E_STUDIO_ERROR","Previous CommandTarget.commandSounds membership changed unexpectedly");
            if (JSON.stringify(commandTargetSoundIds(destination))!==JSON.stringify(expectDest))
                throw new BridgeError("E_STUDIO_ERROR","Destination CommandTarget.commandSounds membership changed unexpectedly");
            exactSelectorMember(destination, "commandSounds", target);
        }
        confirmReferenceLeaf();
        var referenceAfter=scalarGraphCore(readEventGraph(String(event.id),10000),false),matched=0;
        requirePlan(input);
        if(ownerChain&&scalarCanonical(referenceInstrumentOwnership(referenceAfter,String(target.id)))!==scalarCanonical(ownerChain))
            throw new BridgeError("E_STUDIO_ERROR","Reference ownership changed during assignment.");
        for(var ei=0;ei<referenceBefore.edges.length;ei++) {
            var edge=referenceBefore.edges[ei];
            if(edge.source===String(target.id)&&edge.relationship===relationship) {
                if(edge.target!==String(previous.id))throw new BridgeError("E_AMBIGUOUS","Reference graph/current disagree.");
                edge.target=String(destination.id);matched++;
            }
        }
        if(matched!==1)throw new BridgeError("E_AMBIGUOUS","Reference graph edge is ambiguous.");
        for(var ni=0;ni<referenceBefore.nodes.length;ni++)if(referenceBefore.nodes[ni].id===String(target.id)&&relationship==="audioFile") {
            referenceBefore.nodes[ni].audioFile=pathOf(destination)||String(destination.id);
            referenceBefore.nodes[ni].audioFileId=String(destination.id);
        }
        referenceBefore.edges=scalarGraphCore({found:true,graphVersion:2,problems:[],nodes:referenceBefore.nodes,edges:referenceBefore.edges,event:referenceBefore.event},false).edges;
        if(referenceGraphContent(referenceBefore,previous,destination,relationship)!==referenceGraphContent(referenceAfter,previous,destination,relationship))
            throw new BridgeError("E_STUDIO_ERROR","Reference assignment changed unreviewed Event graph content.");
        return {id:String(target.id),changed:true,before:String(previous.id),after:String(after.id),relationship:relationship};
    });

    B.applyEventReference = guarded("applyEventReference", function (input) {
        var state=requirePlan(input);
        if(!state.eventReferenceRuntime || state.eventReferenceTransferFailed)
            throw new BridgeError("E_BAD_ARGS","No complete valid Event reference contract");
        state.eventReferenceApplyAttempted=true;
        return state.eventReferenceRuntime.apply(requireString(input,"operationId"),requireString(input,"contractSha256"));
    });

    B.applyPathStep = guarded("applyPathStep", function (input) {
        var state=requirePlan(input);
        if(!state.pathRuntime) throw new BridgeError("E_TARGET_NOT_DECLARED","Path writes require an independent path scope.");
        var result=state.pathRuntime.apply(input.operationId,input.journal);
        if(!result.ok) throw new BridgeError("E_AMBIGUOUS","Path step failed; inspect full evidence and abort.",result);
        return result;
    });

    // Scoped catalog mirrors fmod_scalars.py. No generic fallback for unknown
    // entities/fields or null/unset originals in an independently scoped plan.
    var SCALAR_RULES = {
        start:["SingleSound","time"],length:["SingleSound","duration"],
        note:["Event","string"],maxVoices:["Event","one"],isCutoff:["SingleSound","boolean"],
        looping:["SingleSound","boolean"],
        volume:["SingleSound","number"],pitch:["SingleSound","number"],
        triggerProbabilityEnabled:["SingleSound","boolean"],triggerProbability:["SingleSound","percent"],
        attackTime:["ADSRModulator","time"],releaseTime:["ADSRModulator","time"],
        holdTime:["ADSRModulator","time"],decayTime:["ADSRModulator","time"],
        initialValue:["ADSRModulator","number"],peakValue:["ADSRModulator","number"],
        sustainValue:["ADSRModulator","number"],finalValue:["ADSRModulator","number"]
    };
    // Mirrors the Python supported policy; not a claim about SDK hard limits.
    var ADSR_VALUE_BOUNDS = {attackTime:[0,60000],releaseTime:[0,60000],holdTime:[0,60000],decayTime:[0,60000],
        initialValue:[-80,10],peakValue:[-80,10],sustainValue:[-80,10],finalValue:[-80,10]};
    function sheetScalar(property) {
        return ["volume","pitch","triggerProbabilityEnabled","triggerProbability","looping"].indexOf(property)>=0;
    }
    function scalarEntityAllowed(property, entity) {
        var rule=SCALAR_RULES[property];
        return !!rule && (entity===rule[0] ||
            ((sheetScalar(property) || property==="isCutoff") && entity==="MultiSound") ||
            ((sheetScalar(property) || property==="isCutoff") && entity==="EventSound"));
    }
    function scalarPlacementRequired(property, entity) {
        return property==="start" || property==="length" || sheetScalar(property) || (["EventSound","MultiSound"].indexOf(entity)>=0 && property==="isCutoff");
    }
    function scalarCatalogValue(property, value, previous) {
        var rule=SCALAR_RULES[property], kind=rule && rule[1], valid=false;
        if(kind==="string" || kind==="boolean") valid=typeof value===kind;
        else if(kind && typeof value==="number" && isFinite(value)) {
            valid=true;
            if(kind==="time") valid=value>=0;
            if(kind==="duration") valid=value>0;
            if(kind==="percent") valid=value>=0 && value<=100;
            if(kind==="one") valid=Math.floor(value)===value && (previous ? value>=0 : value===1);
            var bounds=ADSR_VALUE_BOUNDS[property];
            if(valid && bounds) valid=value>=bounds[0] && value<=bounds[1];
        }
        if(!valid) throw new BridgeError("E_BAD_ARGS","Unsupported scoped scalar value or field: "+property);
    }
    function scalarCanonical(value) {
        if(value===null || typeof value!=="object") return JSON.stringify(value);
        if(Object.prototype.toString.call(value)==="[object Array]")
            return "["+value.map(scalarCanonical).join(",")+"]";
        var keys=Object.keys(value).sort(), parts=[];
        for(var i=0;i<keys.length;i++) parts.push(JSON.stringify(keys[i])+":"+scalarCanonical(value[keys[i]]));
        return "{"+parts.join(",")+"}";
    }
    function scalarGraphCore(graph, reviewed) {
        if(!graph || graph.found!==true || graph.truncated || !graph.problems || graph.problems.length ||
                (reviewed ? graph.complete!==true || graph.graph_version!==2 || !graph.graph_sha256 : graph.graphVersion!==2))
            throw new BridgeError("E_AMBIGUOUS","Scoped scalar needs a complete problem-free graph.");
        function compare(fields) { return function(a,b) {
            for(var i=0;i<fields.length;i++) {var key=fields[i]; if(a[key]<b[key])return -1; if(a[key]>b[key])return 1;}return 0;
        }; }
        var core={event:graph.event,graph_version:2,nodes:graph.nodes.slice().sort(compare(["entity","path","id"])),
            edges:graph.edges.slice().sort(compare(["source","relationship","target"]))};
        core.nodes.forEach(function(n){if(n.entity==="MultiSound")scalarPlaylistOrder(core,n.id);});
        return core;
    }
    function scalarGraphNode(core, object, property, allowNestedEdit) {
        var rule=SCALAR_RULES[property], id=String(object.id), node=null;
        if(!scalarEntityAllowed(property,String(object.entity))) throw new BridgeError("E_BAD_ARGS","Unsupported scoped scalar entity/field.");
        var owned={}, progress=true, keys=["timeline","parameters","groupTracks","masterTrack","modules","modulators",
            "automators","automationCurves","automationPoints","actionSheets","parameterConditions","conditions","sounds","markerTracks","markers"];
        owned[core.event.id]=true;
        while(progress) {progress=false;for(var ei=0;ei<core.edges.length;ei++) {
            var edge=core.edges[ei];
            if(owned[edge.source] && !owned[edge.target] && keys.indexOf(edge.relationship)>=0) {owned[edge.target]=true;progress=true;}
        }}
        if(!owned[id] || (rule[0]==="Event" && core.event.id!==id))
            throw new BridgeError("E_TARGET_NOT_DECLARED","Scalar object is not owned by the exact Event.");
        if(property==="start" || property==="length") {
            var timingEdges=core.edges.filter(function(e){return e.source===id;});
            function timingTarget(rel,entity) {
                var links=timingEdges.filter(function(e){return e.relationship===rel;});
                return links.length===1 && core.nodes.some(function(n){return n.id===links[0].target && n.entity===entity;});
            }
            if(!timingTarget("parameter","Timeline") || !timingTarget("audioFile","AudioFile") ||
                    timingEdges.some(function(e){return ["fadeInCurve","fadeOutCurve"].indexOf(e.relationship)>=0;}))
                throw new BridgeError("E_BAD_ARGS","Timing requires direct Timeline placement without fades.");
        }
        if(scalarPlacementRequired(property,String(object.entity)))scalarInstrumentPlacement(core,id,property,allowNestedEdit);
        if(String(object.entity)==="MultiSound" && property==="isCutoff")validateMultiSoundMembers(core,id);
        if(String(object.entity)==="EventSound") {
            var targets=[],targetNode=null;
            for(var te=0;te<core.edges.length;te++) {
                var targetEdge=core.edges[te];
                if(targetEdge.source===id && targetEdge.relationship==="event")targets.push(targetEdge.target);
            }
            if(targets.length!==1 || targets[0]===core.event.id || core.edges.some(function(e){return e.source===id&&e.relationship==="audioFile";}))
                throw new BridgeError("E_TARGET_NOT_DECLARED","EventSound base scalar needs one distinct Event target");
            for(var tn=0;tn<core.nodes.length;tn++)if(core.nodes[tn].id===targets[0])targetNode=core.nodes[tn];
            var liveTarget=object.event;
            if(!targetNode || targetNode.entity!=="Event" || !liveTarget || liveTarget.isValid!==true
                    || String(liveTarget.id)!==targetNode.id || String(liveTarget.entity)!=="Event"
                    || (typeof liveTarget.getPath==="function"?String(liveTarget.getPath()||liveTarget.id):String(liveTarget.id))!==targetNode.path)
                throw new BridgeError("E_TARGET_NOT_DECLARED","EventSound target identity/type differs from its graph");
        }
        if(rule[0]==="ADSRModulator") {
            var owners=[],affected=[];
            for(var ai=0;ai<core.edges.length;ai++) {
                var ae=core.edges[ai];
                if(ae.target===id && ae.relationship==="modulators") owners.push(ae.source);
                if(ae.source===id && ae.relationship==="objectBeingModulated") affected.push(ae.target);
            }
            if(owners.length!==1 || affected.length!==1 || affected[0]!==owners[0] || !owned[owners[0]])
                throw new BridgeError("E_TARGET_NOT_DECLARED","ADSR must affect its single reciprocal owned Event descendant.");
            scalarModulationBinding(core,id,property,object);
        }
        for(var ni=0;ni<core.nodes.length;ni++) if(core.nodes[ni].id===id) {
            if(node) throw new BridgeError("E_AMBIGUOUS","Duplicate scalar graph identity.");
            node=core.nodes[ni];
        }
        if(!node || node.entity!==String(object.entity) || !scalarEntityAllowed(property,node.entity) || !node.properties || !(property in node.properties))
            throw new BridgeError("E_BAD_ARGS","Scalar field is not exposed in the graph.");
        scalarCatalogValue(property,node.properties[property],true);
        if((property in node && node[property]!==node.properties[property]) ||
                (property==="maxVoices" && core.event[property]!==node.properties[property]))
            throw new BridgeError("E_AMBIGUOUS","Scalar graph projections disagree.");
        return node;
    }

    function scalarModulationBinding(core,id,property,object) {
        var nodes={},owners=[],affected=[],edges=core.edges;
        var keys=["timeline","parameters","groupTracks","masterTrack","modules","modulators","automators",
            "automationCurves","automationPoints","actionSheets","parameterConditions","conditions","sounds","markerTracks","markers"];
        core.nodes.forEach(function(n){nodes[n.id]=n;});
        edges.forEach(function(e){
            if(e.target===id&&e.relationship==="modulators")owners.push(e.source);
            if(e.source===id&&e.relationship==="objectBeingModulated")affected.push(e.target);
        });
        if(owners.length!==1||scalarCanonical(affected)!==scalarCanonical(owners)||!nodes[id]||nodes[id].entity!=="ADSRModulator")
            throw new BridgeError("E_AMBIGUOUS","ADSR modulation needs one reciprocal exact owner");
        var node=nodes[id],props=node.properties||{},name=("nameOfPropertyBeingModulated" in node)?
            node.nameOfPropertyBeingModulated:props.nameOfPropertyBeingModulated;
        if(typeof name!=="string"||!name||name.length>256||
                ("nameOfPropertyBeingModulated" in props&&props.nameOfPropertyBeingModulated!==name))
            throw new BridgeError("E_AMBIGUOUS","ADSR modulation property is missing, unreadable or contradictory");
        if(["initialValue","peakValue","sustainValue","finalValue"].indexOf(property)>=0&&name!=="volume")
            throw new BridgeError("E_BAD_ARGS","dB ADSR levels require exact volume modulation");
        var ownerNode=nodes[owners[0]],ownerProps=ownerNode.properties||{},ownerValue=ownerProps[name];
        if(typeof ownerValue!=="number"||!isFinite(ownerValue)||(name in ownerNode&&ownerNode[name]!==ownerValue))
            throw new BridgeError("E_AMBIGUOUS","ADSR named modulation needs an exposed finite numeric owner property");
        var target=object.objectBeingModulated;
        assertLive(target,"ADSR modulation owner");
        if(String(target.id)!==owners[0]||String(target.entity)!==nodes[owners[0]].entity||
                (pathOf(target)||String(target.id))!==nodes[owners[0]].path||object.nameOfPropertyBeingModulated!==name||
                !target.properties||target.properties[name]===undefined||target[name]!==ownerValue)
            throw new BridgeError("E_AMBIGUOUS","ADSR physical modulation owner/property differs from its graph");
        var ancestors={},progress=true;ancestors[owners[0]]=true;
        while(progress){progress=false;edges.forEach(function(e){
            if(ancestors[e.target]&&keys.indexOf(e.relationship)>=0&&!ancestors[e.source]){ancestors[e.source]=true;progress=true;}
        });}
        if(!ancestors[core.event.id])throw new BridgeError("E_TARGET_NOT_DECLARED","ADSR owner has no exact Event ancestry");
        function identity(targetId){var n=nodes[targetId];return {id:n.id,entity:n.entity,path:n.path};}
        // Pin owned membership and all outgoing reference identities, not
        // numeric values. A same-GUID instrument can still acquire a different
        // audio/Event/playlist design; old envelopes must not be restored there.
        var designOwned={},designKeys=keys.concat(["playPercentages","playPercentage","sound"]);
        designOwned[owners[0]]=true;progress=true;
        while(progress){progress=false;edges.forEach(function(e){
            if(designOwned[e.source]&&designKeys.indexOf(e.relationship)>=0&&!designOwned[e.target]){
                designOwned[e.target]=true;progress=true;}
        });}
        var referenceEdges=edges.filter(function(e){return designOwned[e.source];}),referenceNodes={};
        Object.keys(designOwned).forEach(function(k){referenceNodes[k]=true;});
        referenceEdges.forEach(function(e){referenceNodes[e.target]=true;});
        var playlistOwners={};Object.keys(ancestors).concat(Object.keys(designOwned)).forEach(function(k){
            if(nodes[k].entity==="MultiSound")playlistOwners[k]=true;
        });
        function edgeOrder(a,b){var fields=["source","relationship","target"];
            for(var i=0;i<fields.length;i++){var key=fields[i];if(a[key]<b[key])return -1;if(a[key]>b[key])return 1;}return 0;}
        return {event_id:core.event.id,modulator:identity(id),owner:identity(owners[0]),property:name,
            ancestry_nodes:Object.keys(ancestors).sort().map(identity),
            ancestry_edges:edges.filter(function(e){return ancestors[e.source]&&ancestors[e.target]&&keys.indexOf(e.relationship)>=0;})
                .slice().sort(edgeOrder),owner_reference_nodes:Object.keys(referenceNodes).sort().map(identity),
            owner_reference_edges:referenceEdges.slice().sort(edgeOrder),
            playlist_orders:Object.keys(playlistOwners).sort()
                .map(function(k){return {id:k,playlist_sound_ids:scalarPlaylistOrder(core,k)};})};
    }
    function scalarPlaylistOrder(core,id) {
        var rows=core.nodes.filter(function(n){return n.id===id;}),order=rows.length===1?rows[0].playlist_sound_ids:null;
        var children=core.edges.filter(function(e){return e.source===id&&e.relationship==="sounds";}).map(function(e){return e.target;});
        if(rows.length!==1||rows[0].entity!=="MultiSound"||Object.prototype.toString.call(order)!=="[object Array]"||
                order.some(function(k,i){return typeof k!=="string"||!k||order.indexOf(k)!==i;})||
                children.some(function(k,i){return children.indexOf(k)!==i;})||
                scalarCanonical(order.slice().sort())!==scalarCanonical(children.slice().sort()))
            throw new BridgeError("E_AMBIGUOUS","MultiSound ordered membership is missing, unreadable or contradictory");
        return order.slice();
    }
    function validateMultiSoundMembers(core,id) {
        scalarPlaylistOrder(core,id);
        var children=core.edges.filter(function(e){return e.source===id&&e.relationship==="sounds";}),childWeights=[];
        for(var ci=0;ci<children.length;ci++) {
            var child=resolveLive(children[ci].target,"MultiSound control child");assertLive(child,"MultiSound control child");
            if(["SingleSound","EventSound"].indexOf(String(child.entity))<0)
                throw new BridgeError("E_BAD_ARGS","MultiSound control refuses nested/action/unknown children");
            var chain=referenceInstrumentOwnership(core,String(child.id));
            if(chain.length!==2 || chain[1].id!==id)
                throw new BridgeError("E_AMBIGUOUS","MultiSound child ownership is not exact reciprocal placement");
            scalarGraphNode(core,child,"volume");
            if(String(child.entity)==="SingleSound") {
                var audio=core.edges.filter(function(e){return e.source===String(child.id)&&e.relationship==="audioFile";}),
                    childNode=core.nodes.filter(function(n){return n.id===String(child.id);})[0],audioNode=null,liveAudio=child.audioFile;
                if(audio.length>1)throw new BridgeError("E_AMBIGUOUS","MultiSound child has ambiguous audio references");
                if(audio.length)audioNode=core.nodes.filter(function(n){return n.id===audio[0].target;})[0];
                if(audioNode) {
                    assertLive(liveAudio,"MultiSound member audio");
                    if(audioNode.entity!=="AudioFile" || String(liveAudio.entity)!=="AudioFile" || String(liveAudio.id)!==audioNode.id
                            || (pathOf(liveAudio)||String(liveAudio.id))!==audioNode.path
                            || childNode.audioFileId!==audioNode.id || childNode.audioFile!==audioNode.path)
                        throw new BridgeError("E_AMBIGUOUS","MultiSound child audio identity/projections differ");
                } else if(liveAudio || childNode.audioFileId!==null || childNode.audioFile!==null)
                    throw new BridgeError("E_AMBIGUOUS","MultiSound child has conflicting audio projections");
            }
            core.edges.forEach(function(e){if(e.source===String(child.id)&&e.relationship==="playPercentage")childWeights.push(e.target);});
        }
        var weights=core.edges.filter(function(e){return e.source===id&&e.relationship==="playPercentages";}).map(function(e){return e.target;});
        if(scalarCanonical(weights.slice().sort())!==scalarCanonical(childWeights.slice().sort()) ||
                weights.some(function(w,i){return weights.indexOf(w)!==i;}))
            throw new BridgeError("E_AMBIGUOUS","MultiSound weight census differs from direct member weights");
        weights.forEach(function(w){var weight=resolveLive(w,"MultiSound member weight");assertLive(weight,"MultiSound member weight");
            var node=core.nodes.filter(function(n){return n.id===w;})[0],value=weight.percentage;
            if(String(weight.entity)!=="PlayPercentage" || !weight.properties || !weight.properties.percentage ||
                    typeof value!=="number" || !isFinite(value) || value<0 || value>100 ||
                    !node || !node.properties || node.properties.percentage!==value || ("percentage" in node&&node.percentage!==value))
                throw new BridgeError("E_BAD_ARGS","MultiSound weight percentage is unreadable or contradictory");
        });
    }
    function verifyMultiCutJournal(entry,target) {
        var core=scalarGraphCore(readEventGraph(entry.multiCutGraph.event.id,10000),false);
        scalarGraphNode(core,target,"isCutoff");
        var expected=JSON.parse(JSON.stringify(entry.multiCutGraph));
        for(var ni=0;ni<expected.nodes.length;ni++)if(expected.nodes[ni].id===entry.id){
            expected.nodes[ni].properties.isCutoff=target.isCutoff;
            if("isCutoff" in expected.nodes[ni])expected.nodes[ni].isCutoff=target.isCutoff;
        }
        if(scalarCanonical(expected)!==scalarCanonical(core))
            throw new BridgeError("E_AMBIGUOUS","MultiSound Cut design changed; refusing restoration");
    }
    function verifyScalarModulation(entry,target) {
        var core=scalarGraphCore(readEventGraph(entry.modulation.event_id,10000),false);
        scalarGraphNode(core,target,entry.property);
        if(scalarCanonical(scalarModulationBinding(core,entry.id,entry.property,target))!==scalarCanonical(entry.modulation))
            throw new BridgeError("E_AMBIGUOUS","ADSR modulation design changed; refusing restoration");
    }
    function requireSheetInstrumentPlacement(core,id) {
        var nodes={},edges=core.edges;
        for(var ni=0;ni<core.nodes.length;ni++)nodes[core.nodes[ni].id]=core.nodes[ni];
        function targets(source,field) {
            var result=[];for(var ei=0;ei<edges.length;ei++)
                if(edges[ei].source===source&&edges[ei].relationship===field)result.push(edges[ei].target);
            return result;
        }
        function count(rows,target) {var total=0;for(var i=0;i<rows.length;i++)if(rows[i]===target)total++;return total;}
        var tracks=targets(id,"audioTrack"),sheets=targets(id,"parameter");
        if(tracks.length!==1||sheets.length!==1)
            throw new BridgeError("E_TARGET_NOT_DECLARED","Sheet scalar needs one explicit track and parameter sheet.");
        var track=tracks[0],sheet=sheets[0];
        if(!nodes[track]||nodes[track].entity!=="GroupTrack"||!nodes[sheet]||
                ["Timeline","ParameterProxy"].indexOf(nodes[sheet].entity)<0)
            throw new BridgeError("E_TARGET_NOT_DECLARED","Sheet scalar requires GroupTrack and Timeline/ParameterProxy.");
        var field=nodes[sheet].entity==="Timeline"?"timeline":"parameters";
        if(count(targets(core.event.id,"groupTracks"),track)!==1||count(targets(core.event.id,field),sheet)!==1)
            throw new BridgeError("E_TARGET_NOT_DECLARED","Instrument track and sheet must belong to the exact Event.");
        if(scalarCanonical(targets(track,"event"))!==scalarCanonical([core.event.id])||
                scalarCanonical(targets(sheet,"event"))!==scalarCanonical([core.event.id]))
            throw new BridgeError("E_TARGET_NOT_DECLARED","Instrument track and sheet need reciprocal exact Event ownership.");
        if(targets(id,"owner").length||targets(id,"scattererOwner").length)
            throw new BridgeError("E_TARGET_NOT_DECLARED","Playlist-owned or scatterer-owned instruments are not qualified.");
        var parents=[];
        for(var pi=0;pi<edges.length;pi++)if(edges[pi].target===id) {
            if(edges[pi].relationship==="sounds"||edges[pi].relationship==="sound")throw new BridgeError("E_TARGET_NOT_DECLARED","Playlist placement is not qualified for base scalar editing.");
            if(edges[pi].relationship==="modules")parents.push(edges[pi].source);
        }
        if(scalarCanonical(parents.sort())!==scalarCanonical([track,sheet].sort()))
            throw new BridgeError("E_TARGET_NOT_DECLARED","Instrument requires unique reciprocal track/sheet membership.");
        return {eventId:core.event.id,id:id,entity:nodes[id].entity,trackId:track,sheetId:sheet,sheetEntity:nodes[sheet].entity};
    }
    function scalarInstrumentPlacement(core,id,property,allowNestedEdit) {
        var node=null,owners=[];
        core.nodes.forEach(function(n){if(n.id===id)node=n;});
        core.edges.forEach(function(e){if(e.source===id&&e.relationship==="owner")owners.push(e.target);});
        if(node && (["volume","pitch"].indexOf(property)>=0 || (node.entity==="EventSound" && property==="isCutoff")) &&
                ["SingleSound","EventSound"].indexOf(node.entity)>=0 && owners.length) {
            var chain=referenceInstrumentOwnership(core,id);
            var nested=allowNestedEdit===true && (["volume","pitch"].indexOf(property)>=0 ||
                (node.entity==="EventSound" && property==="isCutoff")) && chain.length>=2 &&
                chain.slice(1).every(function(row){return row.entity==="MultiSound";}) &&
                chain.slice(0,-1).every(function(row){return row.relationship==="sounds";});
            if(chain[0].entity!==node.entity || (!nested &&
                    (chain.length!==2 || chain[0].relationship!=="sounds" || chain[1].entity!=="MultiSound")))
                throw new BridgeError("E_TARGET_NOT_DECLARED","Playlist scalar requires exact reciprocal MultiSound ancestry; unsupported placement");
            var weights=core.edges.filter(function(e){return e.source===id&&e.relationship==="playPercentage";});
            return {eventId:core.event.id,id:id,entity:node.entity,playlistOwnerId:owners[0],chain:chain,
                playlistWeightId:weights.length?weights[0].target:null,playlistSoundIds:scalarPlaylistOrder(core,owners[0])};
        }
        return requireSheetInstrumentPlacement(core,id);
    }
    function verifyScalarPlacement(entry,target) {
        var core=scalarGraphCore(readEventGraph(entry.placement.eventId,10000),false);
        var placementProperty=entry.placementProperty || entry.property;
        var allowNested=!entry.envelopeBinding || entry.envelopeBinding.allowNestedLeaf===true;
        scalarGraphNode(core,target,placementProperty,allowNested);
        if(entry.eventTarget) {
            var destination=target.event;
            if(!destination || scalarCanonical({id:String(destination.id),entity:String(destination.entity),
                    path:pathOf(destination)||String(destination.id)})!==scalarCanonical(entry.eventTarget))
                throw new BridgeError("E_AMBIGUOUS","EventSound target changed; refusing base-field restoration in another design");
        }
        if(scalarCanonical(scalarInstrumentPlacement(core,entry.id,placementProperty,allowNested))!==scalarCanonical(entry.placement))
            throw new BridgeError("E_AMBIGUOUS","Scalar placement changed; refusing restoration in another structure.");
    }

    function playlistEditTargets(core,eventId,containerId,entries,checkValues) {
        function fail(message) {throw new BridgeError("E_AMBIGUOUS",message);}
        var nodes={},seenEdges={};
        if(core.event.id!==eventId)fail("Weight owner Event differs.");
        core.nodes.forEach(function(n){
            var key=String(n.id).toLowerCase();
            if(nodes[key] || n.id!==key)fail("Weight graph has aliased or noncanonical identities.");
            nodes[key]=n;
        });
        core.edges.forEach(function(e){
            var key=JSON.stringify([e.source,e.relationship,e.target]);
            if(seenEdges[key] || !nodes[e.source] || !nodes[e.target])fail("Weight graph has duplicate or dangling edges.");
            seenEdges[key]=true;
        });
        function links(id,field) {return core.edges.filter(function(e){return e.source===id&&e.relationship===field;})
            .map(function(e){return e.target;});}
        function same(a,b){return scalarCanonical(a.slice().sort())===scalarCanonical(b.slice().sort());}
        if(!nodes[eventId] || nodes[eventId].entity!=="Event")fail("Weight owner must be an Event.");
        if(!nodes[containerId] || nodes[containerId].entity!=="MultiSound")fail("Weight container must be MultiSound.");
        requireSheetInstrumentPlacement(core,containerId);
        if(!same(links(containerId,"sounds"),entries.map(function(r){return r.sound;})) ||
                !same(links(containerId,"playPercentages"),entries.map(function(r){return r.weight;})))
            fail("Weight edit must cover every sound and existing weight.");
        entries.forEach(function(row){
            var sound=nodes[row.sound],weight=nodes[row.weight];
            if(!sound || ["SingleSound","EventSound"].indexOf(sound.entity)<0 || !weight || weight.entity!=="PlayPercentage")
                fail("Weight edit requires SingleSound/EventSound and PlayPercentage entities.");
            if(sound.entity==="EventSound") {
                var destinations=links(row.sound,"event"),target=destinations.length===1?nodes[destinations[0]]:null;
                if(!target || target.entity!=="Event" || target.id===eventId || links(row.sound,"audioFile").length)
                    fail("EventSound weight entry requires one distinct Event and no conflicting audio target.");
                var liveSound=resolveLive(row.sound,"weight EventSound"),liveTarget=liveSound.event;
                if(String(liveSound.entity)!=="EventSound" || !liveTarget || liveTarget.isValid!==true ||
                        String(liveTarget.id)!==target.id || String(liveTarget.entity)!=="Event" ||
                        (pathOf(liveTarget)||String(liveTarget.id))!==target.path)
                    fail("EventSound weight target identity/type differs from its graph.");
            }
            if(!same(links(row.sound,"owner"),[containerId]) || !same(links(row.sound,"playPercentage"),[row.weight]) ||
                    !same(links(row.weight,"owner"),[containerId]) || !same(links(row.weight,"sound"),[row.sound]) ||
                    links(row.sound,"audioTrack").length || links(row.sound,"parameter").length || links(row.sound,"scattererOwner").length)
                fail("Weight and sound reciprocal placement differs.");
            var soundParents=[],weightParents=[];
            core.edges.forEach(function(e){
                if(e.target===row.sound && ["sounds","modules","sound"].indexOf(e.relationship)>=0 && nodes[e.source].entity!=="AudioFile")
                    soundParents.push(JSON.stringify([e.source,e.relationship]));
                if(e.target===row.weight && ["playPercentages","playPercentage"].indexOf(e.relationship)>=0)
                    weightParents.push(JSON.stringify([e.source,e.relationship]));
            });
            if(!same(soundParents,[JSON.stringify([containerId,"sounds"]),JSON.stringify([row.weight,"sound"])]) ||
                    !same(weightParents,[JSON.stringify([containerId,"playPercentages"]),JSON.stringify([row.sound,"playPercentage"])]))
                fail("Weight edit refuses shared or coupled placement.");
            var value=weight.properties && weight.properties.percentage;
            if(typeof value!=="number" || !isFinite(value) || value<0 || value>100 ||
                    (checkValues && value!==row.expected_current) || ("percentage" in weight && weight.percentage!==value))
                fail("Weight percentage changed or is unreadable.");
        });
        return nodes;
    }

    function playlistEditValue(core,id,value) {
        var node=core.nodes.filter(function(n){return n.id===id;})[0];
        node.properties.percentage=value;
        if("percentage" in node)node.percentage=value;
    }

    function restorePlaylistWeights(entry) {
        var expected=JSON.parse(JSON.stringify(entry.before)), report={id:entry.id,property:"percentage",result:"restored"};
        requirePlan({planId:entry.planId});
        var observed=scalarGraphCore(readEventGraph(entry.eventId,10000),false);
        var nodes=playlistEditTargets(observed,entry.eventId,entry.id,entry.entries,false);
        entry.entries.forEach(function(row,index){
            var value=nodes[row.weight].properties.percentage;
            if(value!==row.expected_current && !(index<entry.attempted && value===row.percentage))
                throw new BridgeError("E_AMBIGUOUS","Weight changed outside this operation; refusing restoration.");
            playlistEditValue(expected,row.weight,value);
        });
        if(scalarCanonical(expected)!==scalarCanonical(observed))
            throw new BridgeError("E_AMBIGUOUS","Unreviewed graph change prevents weight restoration.");
        for(var i=entry.attempted-1;i>=0;i--) {
            requirePlan({planId:entry.planId});
            if(scalarCanonical(expected)!==scalarCanonical(scalarGraphCore(readEventGraph(entry.eventId,10000),false)))
                throw new BridgeError("E_AMBIGUOUS","Graph changed during weight restoration.");
            var row=entry.entries[i],target=writeGuard(row.weight,"weight restoration");
            if(target.percentage!==row.expected_current)target.percentage=row.expected_current;
            playlistEditValue(expected,row.weight,row.expected_current);
            if(scalarCanonical(expected)!==scalarCanonical(scalarGraphCore(readEventGraph(entry.eventId,10000),false)))
                throw new BridgeError("E_STUDIO_ERROR","Weight restoration changed unreviewed graph content.");
        }
        if(scalarCanonical(expected)!==scalarCanonical(entry.before))
            throw new BridgeError("E_STUDIO_ERROR","Weight restoration did not restore the original graph.");
        return report;
    }

    function playlistEditFence(state, active, opening) {
        var expected={};
        [state.playlistEditExpected || {},state.modeCopyExpected || {},state.playlistScalarExpected || {}].forEach(function(cache){
            Object.keys(cache).forEach(function(id){
                if(expected[id] && scalarCanonical(expected[id])!==scalarCanonical(cache[id]))
                    throw new BridgeError("E_AMBIGUOUS","Verified playlist prefixes disagree.",{event:id});
                expected[id]=cache[id];
            });
        });
        Object.keys(active).forEach(function(id){
            if(state.playlistScalarComposition && !expected[id])
                throw new BridgeError("E_BAD_ARGS","Composition step uses an Event absent from its opening cohort.",{event:id});
            if(opening && expected[id] && scalarCanonical(expected[id])!==scalarCanonical(active[id]))
                throw new BridgeError("E_AMBIGUOUS","Playlist step does not continue the verified prefix.",{event:id});
            expected[id]=active[id];
        });
        requirePlan({planId:state.planId});modeCopyFence(expected);requirePlan({planId:state.planId});
    }
    function recordPlaylistEditPrefix(state, graphs, kind) {
        state[kind]=state[kind] || {};
        Object.keys(graphs).forEach(function(id){
            ["playlistEditExpected","modeCopyExpected","playlistScalarExpected"].forEach(function(key){
                if(key===kind || state[key] && state[key][id])
                    state[key][id]=JSON.parse(JSON.stringify(graphs[id]));
            });
        });
    }

    B.setPlaylistWeights = guarded("setPlaylistWeights",function(input) {
        var state=requirePlan(input),event=writeGuard(requireRef(input,"event"),"event"),
            container=writeGuard(requireRef(input,"container"),"container"),entries=input.entries,total=0,sounds={},weights={};
        if(Object.keys(input).some(function(k){return ["nonce","planId","operationId","event","container","entries","beforeGraph"].indexOf(k)<0;}))
            throw new BridgeError("E_BAD_ARGS","Weight edit has unknown fields.");
        function guid(value){return typeof value==="string" && /^\{[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\}$/.test(value);}
        if(!guid(input.event) || !guid(input.container) || input.event===input.container ||
                String(event.entity)!=="Event" || String(container.entity)!=="MultiSound" ||
                Object.prototype.toString.call(entries)!=="[object Array]" || entries.length<1 || entries.length>500)
            throw new BridgeError("E_BAD_ARGS","Weight edit needs exact existing identities and a bounded complete vector.");
        entries.forEach(function(row){
            if(!row || scalarCanonical(Object.keys(row).sort())!==scalarCanonical(["expected_current","percentage","sound","weight"]) ||
                    !guid(row.sound) || !guid(row.weight) || sounds[row.sound] || weights[row.weight])
                throw new BridgeError("E_BAD_ARGS","Weight edit entries have invalid or duplicate identities.");
            sounds[row.sound]=true;weights[row.weight]=true;
            [row.expected_current,row.percentage].forEach(function(v){
                if(typeof v!=="number" || !isFinite(v) || v<0 || v>100)
                    throw new BridgeError("E_BAD_ARGS","Weight percentage must be finite in 0..100.");
            });
            var sound=writeGuard(row.sound,"sound"),weight=writeGuard(row.weight,"weight");
            if(wasCreated(state,sound) || wasCreated(state,weight))throw new BridgeError("E_BAD_ARGS","Weight edit requires existing objects.");
            total+=row.percentage;
        });
        Object.keys(sounds).forEach(function(id){if(weights[id] || id===input.event || id===input.container)
            throw new BridgeError("E_BAD_ARGS","Weight identities must be distinct.");});
        Object.keys(weights).forEach(function(id){if(id===input.event || id===input.container)
            throw new BridgeError("E_BAD_ARGS","Weight identities must be distinct.");});
        if(total!==100)throw new BridgeError("E_BAD_ARGS","Complete weight percentages must sum exactly to 100.");
        var before=scalarGraphCore(readEventGraph(input.event,10000),false),reviewed=scalarGraphCore(input.beforeGraph,true);
        playlistEditTargets(before,input.event,input.container,entries,true);
        if(scalarCanonical(before)!==scalarCanonical(reviewed))throw new BridgeError("E_AMBIGUOUS","Weight graph changed before writing.");
        var graphs={};graphs[input.event]=before;playlistEditFence(state,graphs,true);
        var changed=entries.some(function(r){return r.percentage!==r.expected_current;});
        if(!changed){recordPlaylistEditPrefix(state,graphs,"playlistEditExpected");return {container:input.container,entries:entries,changed:false};}
        var journal={kind:"playlist_weights",id:input.container,property:"percentage",eventId:input.event,planId:input.planId,
            before:JSON.parse(JSON.stringify(before)),entries:JSON.parse(JSON.stringify(entries)),attempted:0,completed:false};
        state.journal.push(journal);
        for(var i=0;i<entries.length;i++) {
            requirePlan(input);
            playlistEditFence(state,graphs,false);
            if(scalarCanonical(before)!==scalarCanonical(scalarGraphCore(readEventGraph(input.event,10000),false)))
                throw new BridgeError("E_AMBIGUOUS","Graph changed before a weight setter.");
            var row=entries[i],weight=writeGuard(row.weight,"weight");
            requireAuthorizedField(state,weight,"percentage");
            journal.attempted=i+1;
            if(row.expected_current!==row.percentage)weight.percentage=row.percentage;
            playlistEditValue(before,row.weight,row.percentage);
            var after=scalarGraphCore(readEventGraph(input.event,10000),false);
            if(scalarCanonical(before)!==scalarCanonical(after))
                throw new BridgeError("E_STUDIO_ERROR","Weight setter changed unreviewed graph content.",{before_graph:input.beforeGraph,after_graph:after});
            playlistEditFence(state,graphs,false);
        }
        journal.completed=true;recordPlaylistEditPrefix(state,graphs,"playlistEditExpected");
        return {container:input.container,entries:entries,changed:true};
    });

    var modeCopyFields=["playlistMode","playbackMode"];
    /* Internal source-only composition. Not exported through B or a dispatcher.
       Fixed Python owner still needs Token/lease/Metadata/capacity admission.
       Receipt verifier is trusted repository host code, never an MCP argument. */
    function createNativeNewPlaylistModeHost(input,suppliedContract,verifyReceipt) {
        if(typeof createNewPlaylistModeRuntime!=="function" || typeof verifyReceipt!=="function")
            throw new BridgeError("E_BAD_ARGS","Fixed private runtime and owning receipt verifier required");
        var originalState=requirePlan(input),contract=JSON.parse(JSON.stringify(suppliedContract)),
            opening=JSON.parse(JSON.stringify(input)),source=contract.source_evidence,
            originalScope=scalarCanonical(originalState.authorizationScope),
            originalContract=scalarCanonical(contract),pins=originalState.createdObjectPins || {};
        if(originalState.newModePrivateBinding || !originalState.authorizationScope ||
                typeof input.planHash!=="string" || !/^[0-9a-f]{64}$/.test(input.planHash) ||
                input.planHash!==originalState.planHash ||
                typeof input.newPlaylistModeSessionKey!=="string" || !/^[0-9a-f]{64}$/.test(input.newPlaylistModeSessionKey) ||
                input.initializationSha256!==contract.initialization_sha256 ||
                contract.creation_plan.id!==originalState.planId ||
                scalarCanonical(contract.creation_scope)!==originalScope ||
                contract.field_scope.ref!==contract.container_ref ||
                scalarCanonical(contract.field_scope.allowed_fields.slice().sort())!==scalarCanonical(modeCopyFields.slice().sort()))
            throw new BridgeError("E_BAD_ARGS","Exact original plan/scope and independent new-target field grant required");
        var refs=[contract.event_ref,contract.target_roles.track,contract.container_ref],
            types=["Event","GroupTrack","MultiSound"],objects=[];
        var sourceCore=scalarGraphCore(source.original_graph,true);
        modeCopyNode(sourceCore,source.reviewed.source_event,source.reviewed.source_container,source.reviewed.source_values);
        [source.reviewed.source_event,source.reviewed.source_container].forEach(function(ref){
            if(typeof ref!=="string" || !/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/.test(ref) ||
                    wasCreated(originalState,resolveLive(ref,"existing mode source")))
                throw new BridgeError("E_TARGET_NOT_DECLARED","Mode source must be exact existing canonical identities");
        });
        refs.forEach(function(ref,index){
            var id=originalState.operationRefs[ref],object=id && resolveLive(id,"new mode target");
            if(!object || object.entity!==types[index] || !wasCreated(originalState,object) || pins[id]!==object)
                throw new BridgeError("E_TARGET_NOT_DECLARED","Exact causal original Event/Track/MultiSound required");
            objects.push(object);
        });
        var timeline=objects[0].timeline;
        if(!timeline || timeline.entity!=="Timeline" || timeline.isValid!==true)
            throw new BridgeError("E_AMBIGUOUS","Original new Event Timeline unavailable");
        var binding={key:input.newPlaylistModeSessionKey,digest:contract.initialization_sha256};
        originalState.newModePrivateBinding=binding;
        function authority() {
            if(B._session!==originalState || originalState.newModePrivateBinding!==binding ||
                    requirePlan(opening)!==originalState || scalarCanonical(suppliedContract)!==originalContract ||
                    scalarCanonical(originalState.authorizationScope)!==originalScope ||
                    originalState.selectorCreationUncertain)
                throw new BridgeError("E_SESSION_MISMATCH","Original mode session/scope/contract changed or is uncertain");
            var identity=literalPlanIdentity(),version=String(studio.version.toString());
            if(identity.projectFile!==source.project_identity.project_path ||
                    identity.workspaceId.toLowerCase()!==source.project_identity.workspace_id ||
                    version!==source.project_identity.studio_version)
                throw new BridgeError("E_SESSION_MISMATCH","Original mode project/workspace/version changed");
            refs.forEach(function(ref,index){var object=objects[index],id=String(object.id);
                if(object.isValid!==true || object.entity!==types[index] || originalState.operationRefs[ref]!==id ||
                        originalState.createdObjectPins[id]!==object || studio.project.lookup(id)!==object)
                    throw new BridgeError("E_AMBIGUOUS","Original causal mode object replaced or invalid");});
            if(objects[0].timeline!==timeline || timeline.isValid!==true || timeline.event!==objects[0])
                throw new BridgeError("E_AMBIGUOUS","Original new Timeline ownership changed");
            return true;
        }
        var env={requireAuthority:authority,
            sourceCore:function(graph){return scalarGraphCore(graph,true);},
            observe:function(){
                authority();var original=scalarGraphCore(readEventGraph(source.reviewed.source_event,10000),false),
                    target=scalarGraphCore(readEventGraph(String(objects[0].id),10000),false);
                authority();return {complete:true,state_uncertain:false,source_core:original,target_core:target,
                    project_identity:JSON.parse(JSON.stringify(source.project_identity))};
            },
            requireCreatedTarget:function(){authority();return {event_ref:contract.event_ref,container_ref:contract.container_ref,
                track_ref:contract.target_roles.track,event_id:String(objects[0].id),track_id:String(objects[1].id),
                container_id:String(objects[2].id),timeline_id:String(timeline.id),entity:"MultiSound",causal_original:true};},
            verifyJournal:function(receipt,entry){authority();return verifyReceipt("journal",contract,receipt,entry)===true;},
            verifyReportReceipt:function(report,receipt){authority();return verifyReceipt("report",contract,receipt,report)===true;},
            writeMode:function(id,field,value){
                authority();verifyContainerExpectations(opening,originalState);
                if(id!==String(objects[2].id) || modeCopyFields.indexOf(field)<0 ||
                        value!==source.reviewed.source_values[field] ||
                        contract.field_scope.ref!==contract.container_ref || contract.field_scope.allowed_fields.indexOf(field)<0)
                    throw new BridgeError("E_TARGET_NOT_DECLARED","Only independently granted exact new-container mode fields allowed");
                var expectation=originalState.containerExpectations[id];
                if(!expectation || expectation.entity!=="MultiSound" || !Object.prototype.hasOwnProperty.call(expectation.properties,field) ||
                        objects[2][field]!==expectation.properties[field])
                    throw new BridgeError("E_AMBIGUOUS","Original container field expectation missing or changed; no setter called");
                try {
                    objects[2][field]=value;
                    if(objects[2][field]!==value)throw new BridgeError("E_STUDIO_ERROR","Mode setter did not retain exact value");
                    expectation.properties[field]=value;authority();
                }catch(error){originalState.selectorCreationUncertain=true;throw error;}
            }};
        try {authority();var runtime=createNewPlaylistModeRuntime(contract,env);return runtime.createRetainedPort();}
        catch(error){originalState.selectorCreationUncertain=true;throw error;}
    }
    function modeCopyValues(values) {
        if(!values || scalarCanonical(Object.keys(values).sort())!==scalarCanonical(["playbackMode","playlistMode"]) ||
                modeCopyFields.some(function(key){var v=values[key];return typeof v!=="number" || !isFinite(v) ||
                    v<0 || v>2147483647 || Math.floor(v)!==v;}))
            throw new BridgeError("E_BAD_ARGS","Mode copy requires both reviewed native integer values.");
    }
    function modeCopyNode(core,eventId,id,values) {
        var node=core.nodes.filter(function(n){return n.id===id;})[0],root=core.nodes.filter(function(n){return n.id===eventId;})[0],edges={};
        if(core.event.id!==eventId || !root || root.entity!=="Event" || !node || node.entity!=="MultiSound" ||
                core.nodes.some(function(n){return n.id!==n.id.toLowerCase();}))
            throw new BridgeError("E_BAD_ARGS","Mode copy requires exact Event and MultiSound graph identities.");
        core.edges.forEach(function(e){var key=scalarCanonical(e);if(edges[key])
            throw new BridgeError("E_BAD_ARGS","Mode graph contains duplicate links.");edges[key]=true;});
        referenceInstrumentOwnership(core,id);
        var observed={playlistMode:node.properties && node.properties.playlistMode,playbackMode:node.properties && node.properties.playbackMode};
        modeCopyValues(observed);
        if(scalarCanonical(observed)!==scalarCanonical(values) || modeCopyFields.some(function(k){return k in node && node[k]!==observed[k];}))
            throw new BridgeError("E_AMBIGUOUS","Reviewed native mode values changed or projections disagree.");
        return node;
    }
    function modeCopyValue(core,id,key,value) {
        var node=core.nodes.filter(function(n){return n.id===id;})[0];
        node.properties[key]=value;if(key in node)node[key]=value;
    }
    function modeCopyFence(expected) {
        Object.keys(expected).sort().forEach(function(id){
            var current=scalarGraphCore(readEventGraph(id,10000),false);
            if(scalarCanonical(current)!==scalarCanonical(expected[id]))
                throw new BridgeError("E_AMBIGUOUS","Mode source/target graph changed.",{event:id,expected:expected[id],observed:current});
        });
    }
    function playlistScalarOpening(baselines) {
        if(!baselines || Object.prototype.toString.call(baselines)!=="[object Object]" || !Object.keys(baselines).length)
            throw new BridgeError("E_BAD_ARGS","Composition needs every original Event baseline before opening.");
        if(scalarCanonical(baselines).length>2*1024*1024)
            throw new BridgeError("E_BAD_ARGS","Composition baseline transport budget exceeded; refusing without truncation.");
        var expected={};
        Object.keys(baselines).sort().forEach(function(id){
            if(!/^\{[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\}$/.test(id))
                throw new BridgeError("E_BAD_ARGS","Composition baseline keys must be exact Event GUIDs.");
            var graph=baselines[id],event=resolveLive(id,"composition baseline"),core=scalarGraphCore(graph,true);
            var roots=core.nodes.filter(function(node){return node.id===id;});
            if(String(event.entity)!=="Event" || String(event.id)!==id || core.event.id!==id ||
                    core.event.path!==pathOf(event) || roots.length!==1 || roots[0].entity!=="Event" ||
                    roots[0].path!==core.event.path || typeof graph.graph_sha256!=="string" || !/^[0-9a-f]{64}$/.test(graph.graph_sha256))
                throw new BridgeError("E_BAD_ARGS","Composition baseline identity is inconsistent.");
            expected[id]=JSON.parse(JSON.stringify(core));
        });
        // Source Events remain observations, not declared or authorized writers.
        // Re-read the entire cohort twice before publishing the session.
        modeCopyFence(expected);modeCopyFence(expected);
        return expected;
    }
    function restorePlaylistModes(entry) {
        var expected=JSON.parse(JSON.stringify(entry.graphs)),state=requirePlan({planId:entry.planId});
        var observed=scalarGraphCore(readEventGraph(entry.eventId,10000),false);
        var node=observed.nodes.filter(function(n){return n.id===entry.id;})[0];
        if(!node || !node.properties)throw new BridgeError("E_AMBIGUOUS","Mode target is missing during restoration.");
        modeCopyFields.forEach(function(key){var value=node.properties[key];
            if(value!==entry.beforeValues[key] && !(entry.attempted.indexOf(key)>=0 && value===entry.sourceValues[key]))
                throw new BridgeError("E_AMBIGUOUS","Third-party mode value prevents restoration.");
            modeCopyValue(expected[entry.eventId],entry.id,key,value);
        });
        modeCopyFence(expected);
        for(var i=entry.attempted.length-1;i>=0;i--) {
            requirePlan({planId:entry.planId});modeCopyFence(expected);
            var key=entry.attempted[i],target=writeGuard(entry.id,"mode restoration");
            requireAuthorizedField(state,target,key);
            if(target[key]!==entry.beforeValues[key])target[key]=entry.beforeValues[key];
            modeCopyValue(expected[entry.eventId],entry.id,key,entry.beforeValues[key]);
            requirePlan({planId:entry.planId});modeCopyFence(expected);
        }
        if(scalarCanonical(expected)!==scalarCanonical(entry.graphs))
            throw new BridgeError("E_STUDIO_ERROR","Original mode graphs were not restored.");
        if(state.containerExpectations) {
            var restoredExpectation=state.containerExpectations[String(entry.id).toLowerCase()];
            if(restoredExpectation && restoredExpectation.entity==="MultiSound") {
                modeCopyFields.forEach(function(key){
                    if(Object.prototype.hasOwnProperty.call(restoredExpectation.properties,key))
                        restoredExpectation.properties[key]=entry.beforeValues[key];
                });
            }
        }
        return {id:entry.id,property:"playlistModes",result:"restored"};
    }
    B.copyPlaylistModes = guarded("copyPlaylistModes",function(input) {
        var state=requirePlan(input);
        var hasInline=Object.prototype.hasOwnProperty.call(input,"beforeGraph") && Object.prototype.hasOwnProperty.call(input,"sourceGraph");
        var hasTransfer=Object.prototype.hasOwnProperty.call(input,"graphTransfer");
        var allowed=["nonce","planId","operationId","event","container","sourceEvent","sourceContainer","expectedCurrent","sourceValues"];
        if(hasInline && !hasTransfer) allowed=allowed.concat(["beforeGraph","sourceGraph"]);
        else if(hasTransfer && !hasInline) allowed=allowed.concat(["graphTransfer","modeGraphSessionKey"]);
        else throw new BridgeError("E_BAD_ARGS","Mode copy requires exactly one of inline graphs or a committed graph transfer.");
        if(Object.keys(input).some(function(k){return allowed.indexOf(k)<0;}))
            throw new BridgeError("E_BAD_ARGS","Mode copy has unknown fields.");
        var beforeGraph, sourceGraph;
        if(hasTransfer) {
            var committed=state.playlistModeGraphCommitted;
            if(!committed || state.playlistModeGraphTransferFailed)
                throw new BridgeError("E_BAD_ARGS","Mode copy has no committed graph transfer.");
            if(input.modeGraphSessionKey!==state.playlistModeGraphSessionKey || input.operationId!==state.playlistModeGraphOperationId)
                throw new BridgeError("E_SESSION_MISMATCH","Mode-graph transfer session or operation changed.");
            if(!input.graphTransfer || typeof input.graphTransfer!=="object" || Array.isArray(input.graphTransfer) ||
                    Object.keys(input.graphTransfer).sort().join("|")!=="bytes|nonce|sha256")
                throw new BridgeError("E_BAD_ARGS","Mode copy graph transfer receipt differs.");
            if(input.graphTransfer.nonce!==committed.nonce || input.graphTransfer.bytes!==committed.bytes ||
                    input.graphTransfer.sha256!==committed.sha256)
                throw new BridgeError("E_BAD_ARGS","Mode copy graph transfer receipt differs.");
            beforeGraph=committed.beforeGraph;
            sourceGraph=committed.sourceGraph;
            state.playlistModeGraphCommitted=null;
            state.playlistModeGraphReceiver=null;
            state.playlistModeGraphTransfer=null;
            state.playlistModeGraphSessionKey=null;
            state.playlistModeGraphOperationId=null;
        } else {
            beforeGraph=input.beforeGraph;
            sourceGraph=input.sourceGraph;
        }
        modeCopyValues(input.expectedCurrent);modeCopyValues(input.sourceValues);
        var refs=[input.event,input.container,input.sourceEvent,input.sourceContainer];
        if(refs.some(function(r){return typeof r!=="string" || !/^\{[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\}$/.test(r);}) ||
                input.container===input.sourceContainer || [input.event,input.sourceEvent].indexOf(input.container)>=0 ||
                [input.event,input.sourceEvent].indexOf(input.sourceContainer)>=0)
            throw new BridgeError("E_BAD_ARGS","Mode copy needs distinct canonical existing container identities.");
        var targetEventObj=resolveLive(input.event,"mode event");
        var targetContainerObj=resolveLive(input.container,"mode container");
        var sourceEventObj=resolveLive(input.sourceEvent,"mode source event");
        var sourceContainerObj=resolveLive(input.sourceContainer,"mode source container");
        var createdEvent=wasCreated(state,targetEventObj), createdContainer=wasCreated(state,targetContainerObj);
        if(wasCreated(state,sourceEventObj) || wasCreated(state,sourceContainerObj))
            throw new BridgeError("E_BAD_ARGS","Mode copy source must be existing objects.");
        if(createdEvent !== createdContainer)
            throw new BridgeError("E_BAD_ARGS","Mode copy cannot mix created and existing target identities.");
        if(createdEvent) {
            if(String(targetEventObj.entity)!=="Event" || String(targetContainerObj.entity)!=="MultiSound")
                throw new BridgeError("E_BAD_ARGS","New-target mode copy needs this plan's Event and MultiSound.");
        }
        var target=writeGuard(input.container,"container"),graphs={};
        graphs[input.event]=scalarGraphCore(beforeGraph,true);
        var source=scalarGraphCore(sourceGraph,true);
        if(input.event===input.sourceEvent && scalarCanonical(graphs[input.event])!==scalarCanonical(source))
            throw new BridgeError("E_BAD_ARGS","Same-Event mode graphs disagree.");
        graphs[input.sourceEvent]=source;
        modeCopyNode(graphs[input.event],input.event,input.container,input.expectedCurrent);
        modeCopyNode(graphs[input.sourceEvent],input.sourceEvent,input.sourceContainer,input.sourceValues);
        playlistEditFence(state,graphs,true);
        var changed=scalarCanonical(input.expectedCurrent)!==scalarCanonical(input.sourceValues),journal=null;
        if(changed) {
            journal={kind:"playlist_modes",id:input.container,property:"playlistModes",eventId:input.event,planId:input.planId,
                graphs:JSON.parse(JSON.stringify(graphs)),beforeValues:JSON.parse(JSON.stringify(input.expectedCurrent)),
                sourceValues:JSON.parse(JSON.stringify(input.sourceValues)),attempted:[],completed:false};
            state.journal.push(journal);
            modeCopyFields.forEach(function(key){
                requirePlan(input);playlistEditFence(state,graphs,false);requireAuthorizedField(state,target,key);
                if(createdEvent) {
                    var granted=false, rows=(state.authorizationScope&&state.authorizationScope.existing_objects)||[];
                    for(var gi=0;gi<rows.length;gi++) {
                        if(scopeMatches(state,rows[gi].ref,target) && (rows[gi].allowed_fields||[]).indexOf(key)>=0) granted=true;
                    }
                    if(!granted) throw new BridgeError("E_TARGET_NOT_DECLARED","New mode field is outside authorization_scope",{id:String(target.id),property:key});
                }
                if(input.expectedCurrent[key]===input.sourceValues[key])return;
                journal.attempted.push(key);target[key]=input.sourceValues[key];
                modeCopyValue(graphs[input.event],input.container,key,input.sourceValues[key]);playlistEditFence(state,graphs,false);
            });
        }
        requirePlan(input);playlistEditFence(state,graphs,false);
        if(journal)journal.completed=true;
        if(createdEvent) {
            var expectation=state.containerExpectations[containerId(target)];
            if(!expectation || expectation.entity!=="MultiSound")
                throw new BridgeError("E_AMBIGUOUS","New-target mode copy requires the original MultiSound birth expectation");
            modeCopyFields.forEach(function(key){
                if(!Object.prototype.hasOwnProperty.call(expectation.properties,key))
                    throw new BridgeError("E_AMBIGUOUS","New-target mode expectation is missing");
                expectation.properties[key]=input.sourceValues[key];
            });
        }
        recordPlaylistEditPrefix(state,graphs,"modeCopyExpected");
        return {container:input.container,sourceContainer:input.sourceContainer,values:input.sourceValues,changed:changed};
    });

    B.setProperty = guarded("setProperty", function (input) {
        var state = requirePlan(input);
        var scalarAttempt=null,scalarGraphs={};
        if(state.playlistScalarComposition){scalarAttempt={completed:false};state.playlistScalarAttempts.push(scalarAttempt);}
        var object = writeGuard(requireRef(input, "ref"), "ref");
        if(state.playlistScalarComposition && wasCreated(state,object))
            throw new BridgeError("E_BAD_ARGS","Composition scalars require existing independently authorized objects.");
        var property = requireString(input, "property");
        if(property==="start" || property==="length") {
            if(!state.authorizationScope || !("expectedCurrent" in input) || object.entity!=="SingleSound")
                throw new BridgeError("E_BAD_ARGS","Timing requires exact SingleSound scope.");
            scalarCatalogValue("start",object.start,true);
            scalarCatalogValue("length",object.length,true);
            scalarCatalogValue(property,input.value,false);
            if((property==="start"?input.value+object.length:object.start+input.value)>2147483.647)
                throw new BridgeError("E_BAD_ARGS","Timeline end exceeds the signed millisecond range.");
        }
        if(["maxVoices","maxInstances","instanceStealing"].indexOf(property)>=0)
            throw new BridgeError("E_BAD_ARGS","Instance limits require the exact independently scoped physical transaction; generic cap/stealing writes are forbidden.");
        if(String(object.entity)==="MultiSound" && property==="isCutoff" && !state.authorizationScope)
            throw new BridgeError("E_BAD_ARGS","MultiSound Cut requires the scoped complete-graph pipeline");
        if (!/^[A-Za-z_][A-Za-z0-9_]{0,63}$/.test(property)) {
            throw new BridgeError("E_BAD_ARGS", "Not a property name: " + property);
        }
        /* Also applies to legacy sessions: a generic property grant is not
           transitive path or typed-reference authorization. */
        if (["name", "folder", "path", "id", "entity", "relationships", "properties",
                "audioFile", "event", "output", "banks", "owner", "sound", "sounds", "playPercentage", "playPercentages",
                "percentage", "playlistMode", "playbackMode", "commandType", "targetValue", "commandTarget", "commandSounds"].indexOf(property) >= 0) {
            throw new BridgeError("E_BAD_ARGS", "Structural properties require a dedicated authorized operation: " + property);
        }
        if (!("value" in input)) {
            throw new BridgeError("E_BAD_ARGS", "Missing field: value");
        }
        function scalar(value) {
            return typeof value === "string" || typeof value === "boolean" ||
                (typeof value === "number" && isFinite(value));
        }
        if (!scalar(input.value) || ("expectedCurrent" in input && input.expectedCurrent !== null && !scalar(input.expectedCurrent))) {
            throw new BridgeError("E_BAD_ARGS", "Generic property writes require finite scalar values; arrays/objects need dedicated operations");
        }
        /* Existence is asked of the property map, not inferred from the value.
           An unset property that genuinely exists reads back as undefined -- note
           on an Event is one -- so treating undefined as "no such property" would
           refuse a legitimate write. */
        var known = false;
        try {
            known = (object.properties[property] !== undefined);
        } catch (mapError) {
            known = false;
        }
        if (!known) {
            throw new BridgeError(
                "E_BAD_ARGS",
                "No such property on this object: " + property,
                { entity: String(object.entity) }
            );
        }
        var before = null;
        try {
            before = object[property];
        } catch (readError) {
            throw new BridgeError("E_BAD_ARGS", "Property is not readable: " + property);
        }
        if (before !== null && typeof before !== "undefined" && !scalar(before)) {
            throw new BridgeError("E_BAD_ARGS", "Existing property is not a readable finite scalar");
        }
        if ("expectedCurrent" in input && before !== input.expectedCurrent) {
            /* Optimistic concurrency: the value moved since it was previewed. */
            throw new BridgeError(
                "E_AMBIGUOUS",
                "Property " + property + " is not what the plan expected.",
                { expected: input.expectedCurrent, actual: before }
            );
        }
        var scalarBefore=null;
        if(state.authorizationScope) {
            scalarCatalogValue(property,input.value,false);
            scalarCatalogValue(property,before,true);
            var owner=resolveLive(requireRef(input,"event"),"event");
            if(String(owner.entity)!=="Event") throw new BridgeError("E_BAD_ARGS","Scalar owner must be an Event.");
            scalarBefore=scalarGraphCore(readEventGraph(String(owner.id),10000),false);
            var reviewed=scalarGraphCore(input.beforeGraph,true), scalarNode=scalarGraphNode(scalarBefore,object,property,true);
            if(scalarCanonical(scalarBefore)!==scalarCanonical(reviewed) || scalarNode.properties[property]!==before || object[property]!==before)
                throw new BridgeError("E_AMBIGUOUS","Scalar Event graph changed immediately before writing.");
            if(state.playlistScalarComposition){scalarGraphs[String(owner.id)]=scalarBefore;playlistEditFence(state,scalarGraphs,true);}
        }
        requirePlan(input);
        if (before === input.value) {
            var unchangedRef=pathOf(object)||String(object.id);
            requirePlan(input);
            if(scalarAttempt){playlistEditFence(state,scalarGraphs,false);recordPlaylistEditPrefix(state,scalarGraphs,"playlistScalarExpected");scalarAttempt.completed=true;}
            return {ref:unchangedRef,property:property,before:before,after:before,changed:false};
        }
        var scalarJournal=journalProperty(state, object, property, input.value, before);
        if(scalarJournal && scalarBefore && scalarPlacementRequired(property,String(object.entity)))
            scalarJournal.placement=scalarInstrumentPlacement(scalarBefore,String(object.id),property,true);
        if(scalarJournal && scalarBefore && String(object.entity)==="EventSound")
            scalarJournal.eventTarget={id:String(object.event.id),entity:String(object.event.entity),
                path:pathOf(object.event)||String(object.event.id)};
        if(scalarJournal && scalarBefore && String(object.entity)==="ADSRModulator")
            scalarJournal.modulation=scalarModulationBinding(scalarBefore,String(object.id),property,object);
        if(scalarJournal && scalarBefore && String(object.entity)==="MultiSound" && property==="isCutoff")
            scalarJournal.multiCutGraph=JSON.parse(JSON.stringify(scalarBefore));
        if(object[property]!==before)
            throw new BridgeError("E_AMBIGUOUS","Scalar changed at the immediate assignment boundary");
        requirePlan(input);
        if(scalarAttempt)playlistEditFence(state,scalarGraphs,false);
        object[property] = input.value;
        requirePlan(input);
        var after = object[property];
        assertLive(object, "the object after the property write");
        requirePlan(input);
        if(scalarBefore) {
            var scalarAfter=scalarGraphCore(readEventGraph(requireRef(input,"event"),10000),false);
            var expectedNode=scalarGraphNode(scalarBefore,object,property,true);
            var actualNode=scalarGraphNode(scalarAfter,object,property,true);
            expectedNode.properties[property]=input.value;
            if(property in expectedNode) expectedNode[property]=input.value;
            if(property==="maxVoices") scalarBefore.event[property]=input.value;
            if(actualNode.properties[property]!==input.value || scalarCanonical(scalarBefore)!==scalarCanonical(scalarAfter))
                throw new BridgeError("E_STUDIO_ERROR","Scalar write changed unreviewed Event graph content.",
                    {before_graph:input.beforeGraph,after_graph:scalarAfter});
        }
        if (after !== input.value) {
            throw new BridgeError(
                "E_STUDIO_ERROR",
                "The property write did not take.",
                { wanted: input.value, got: after }
            );
        }
        var writtenRef=pathOf(object)||String(object.id);
        requirePlan(input);
        if(scalarAttempt){playlistEditFence(state,scalarGraphs,false);recordPlaylistEditPrefix(state,scalarGraphs,"playlistScalarExpected");scalarAttempt.completed=true;}
        else if(scalarBefore) {
            var eventId=requireRef(input,"event"), prefixGraphs={};
            prefixGraphs[eventId]=scalarBefore;
            if((state.playlistEditExpected && state.playlistEditExpected[eventId]) ||
                    (state.modeCopyExpected && state.modeCopyExpected[eventId]) ||
                    (state.playlistScalarExpected && state.playlistScalarExpected[eventId]))
                recordPlaylistEditPrefix(state,prefixGraphs,"playlistScalarExpected");
        }
        return { ref: writtenRef, property: property, before: before,
            beforeWasUndefined:typeof before==="undefined", after: after, changed:true };
    });


    /* BEGIN FIXED FADE CURVE WRITE */
    // Official 2.03 Sound.setFadeInCurve / setFadeOutCurve(length, curveShape).
    // length approaching 0 removes/does not add a curve. curveShape is optional
    // (default when omitted). This does not invent a point format or use AHDSR.
    // Numeric length/shape readback is not officially documented; presence may
    // be observed from fadeInCurve/fadeOutCurve relationship maps when readable.
    var FADE_SOUND_ENTITIES = ["SingleSound", "MultiSound", "ProgrammerSound", "EventSound"];
    var FADE_RELATIONSHIPS = {in: "fadeInCurve", out: "fadeOutCurve"};
    var FADE_METHODS = {in: "setFadeInCurve", out: "setFadeOutCurve"};
    function officialFadePresence(sound, relationship) {
        // Relationship destinations only. Empty destinations are not proof that a
        // FadeCurve or AutomationPoint object is gone.
        var rel = sound.relationships && sound.relationships[relationship];
        if (rel === undefined || rel === null) return "absent";
        var ds = rel.destinations;
        if (Object.prototype.toString.call(ds) !== "[object Array]")
            throw new BridgeError("E_STUDIO_ERROR", "Fade relationship destinations are unreadable: " + relationship);
        return ds.length > 0 ? "present" : "absent";
    }
    function applyOfficialFadeCurve(sound, side, length, curveShapeOmitted, curveShape) {
        var entity = String(sound.entity);
        if (FADE_SOUND_ENTITIES.indexOf(entity) < 0)
            throw new BridgeError("E_BAD_ARGS", "Fade curves are limited to addressable Sound types on a track or playlist");
        if (typeof length !== "number" || !isFinite(length) || length < 0)
            throw new BridgeError("E_BAD_ARGS", "Official setFade* length must be a finite number >= 0");
        if (!curveShapeOmitted && (typeof curveShape !== "number" || !isFinite(curveShape)))
            throw new BridgeError("E_BAD_ARGS", "Official curveShape must be a finite number when provided");
        var method = FADE_METHODS[side];
        if (typeof sound[method] !== "function")
            throw new BridgeError("E_STUDIO_ERROR", "Official " + method + " is unavailable on this Sound");
        if (curveShapeOmitted) sound[method](length);
        else sound[method](length, curveShape);
    }
    function requireFadeCurveInput(input) {
        var allowed = ["nonce", "planId", "operationId", "ref", "event", "side", "length",
            "curveShape", "expectedFadePresence", "beforeGraph", "recovery"];
        for (var key in input) if (allowed.indexOf(key) === -1) {
            if (["points", "curve", "curvePoints", "fadePoints", "coordinates", "values", "automationPoints"].indexOf(key) >= 0)
                throw new BridgeError("E_BAD_ARGS", "Official 2.03 fade curves use length and optional curveShape only; point/coordinate payloads are refused");
            throw new BridgeError("E_BAD_ARGS", "Unknown fade curve field: " + key);
        }
        var side = requireString(input, "side");
        if (side !== "in" && side !== "out")
            throw new BridgeError("E_BAD_ARGS", "fade side must be in or out");
        if (typeof input.length !== "number" || !isFinite(input.length) || input.length < 0)
            throw new BridgeError("E_BAD_ARGS", "Official setFade* length must be a finite number >= 0");
        var omitted = !("curveShape" in input);
        if (!omitted && (typeof input.curveShape !== "number" || !isFinite(input.curveShape)))
            throw new BridgeError("E_BAD_ARGS", "Official curveShape must be a finite number when provided");
        if (input.expectedFadePresence !== "absent" && input.expectedFadePresence !== "present")
            throw new BridgeError("E_BAD_ARGS", "expectedFadePresence must be absent or present");
        return {side: side, relationship: FADE_RELATIONSHIPS[side], method: FADE_METHODS[side],
            length: input.length, curveShapeOmitted: omitted, curveShape: omitted ? null : input.curveShape};
    }

    var FADE_OBJECT_ENTITIES = ["FadeCurve", "AutomationPoint"];
    var FADE_POINT_RELATIONSHIPS = ["startPoint", "endPoint"];
    function officialRelationshipDestinations(object, relationship) {
        var rel = object && object.relationships && object.relationships[relationship];
        if (rel === undefined || rel === null) return [];
        var ds = rel.destinations;
        if (Object.prototype.toString.call(ds) !== "[object Array]")
            throw new BridgeError("E_STUDIO_ERROR", "Fade relationship destinations are unreadable: " + relationship);
        return ds;
    }
    function collectOfficialFadeSideObjects(sound, relationship) {
        // Official Sound fadeInCurve/fadeOutCurve destinations, then each
        // FadeCurve startPoint/endPoint destinations. Presence of those
        // relationships is not proof of absence of other objects.
        var collected = [], seen = {};
        function take(object, expectedEntity, context) {
            if (object === undefined || object === null)
                throw new BridgeError("E_STUDIO_ERROR", "Official " + context + " destination is missing");
            if (object.isValid !== true)
                throw new BridgeError("E_STUDIO_ERROR", "Official " + context + " destination is not live");
            if (String(object.entity) !== expectedEntity)
                throw new BridgeError("E_STUDIO_ERROR", "Official " + context + " destination is not " + expectedEntity);
            if (typeof object.id !== "string" || !object.id)
                throw new BridgeError("E_STUDIO_ERROR", "Official " + context + " destination has no identity");
            var id = String(object.id);
            if (seen[id]) {
                if (seen[id] !== expectedEntity)
                    throw new BridgeError("E_AMBIGUOUS", "Fade object identity collided across entity types");
                return;
            }
            seen[id] = expectedEntity;
            collected.push(object);
        }
        var curves = officialRelationshipDestinations(sound, relationship);
        for (var i = 0; i < curves.length; i++) {
            take(curves[i], "FadeCurve", relationship);
            var curve = curves[i];
            for (var p = 0; p < FADE_POINT_RELATIONSHIPS.length; p++) {
                var relName = FADE_POINT_RELATIONSHIPS[p];
                var points = officialRelationshipDestinations(curve, relName);
                for (var j = 0; j < points.length; j++)
                    take(points[j], "AutomationPoint", relName);
            }
        }
        return collected;
    }
    function fadeEntityIdsFromGraph(graph) {
        var ids = [], seen = {};
        var nodes = graph && graph.nodes;
        if (Object.prototype.toString.call(nodes) !== "[object Array]")
            throw new BridgeError("E_AMBIGUOUS", "Fade Event graph nodes are unreadable");
        for (var i = 0; i < nodes.length; i++) {
            var node = nodes[i];
            if (!node) continue;
            var entity = String(node.entity || "");
            if (FADE_OBJECT_ENTITIES.indexOf(entity) < 0) continue;
            var id = String(node.id || "");
            if (!id) throw new BridgeError("E_AMBIGUOUS", "Fade Event graph node has no identity");
            if (seen[id]) continue;
            seen[id] = true;
            ids.push(id);
        }
        return ids;
    }
    function selectJournalableThisPlanFadeObjects(sound, relationship, beforeGraph, presenceBefore, length, alreadyCreatedIds, thisPlanSoundAndEvent) {
        // This-plan journal only: official setFade* on a this-plan created
        // Sound and Event, starting from absent presence, length > 0.
        // Ids already in the before Event graph or already created by this
        // plan are not journaled (including 0828-style residuals or relinks).
        if (presenceBefore !== "absent" || !(length > 0) || thisPlanSoundAndEvent !== true)
            return [];
        var beforeIds = fadeEntityIdsFromGraph(beforeGraph || {nodes: []});
        var beforeSet = {};
        for (var i = 0; i < beforeIds.length; i++) beforeSet[beforeIds[i]] = true;
        var already = {};
        alreadyCreatedIds = alreadyCreatedIds || [];
        for (var j = 0; j < alreadyCreatedIds.length; j++) already[String(alreadyCreatedIds[j])] = true;
        var after = collectOfficialFadeSideObjects(sound, relationship);
        var selected = [];
        for (var k = 0; k < after.length; k++) {
            var id = String(after[k].id);
            if (beforeSet[id] || already[id]) continue;
            selected.push(after[k]);
        }
        return selected;
    }
    /* END FIXED FADE CURVE WRITE */

    B.setFadeCurve = guarded("setFadeCurve", function (input) {
        var state = requirePlan(input);
        var spec = requireFadeCurveInput(input);
        var object = writeGuard(requireRef(input, "ref"), "fade sound");
        var owner = resolveLive(requireRef(input, "event"), "event");
        if (String(owner.entity) !== "Event")
            throw new BridgeError("E_BAD_ARGS", "Fade curve owner must be an Event");
        if (FADE_SOUND_ENTITIES.indexOf(String(object.entity)) < 0)
            throw new BridgeError("E_BAD_ARGS", "Fade curves are limited to addressable Sound types on a track or playlist");
        var presence = officialFadePresence(object, spec.relationship);
        if (presence !== input.expectedFadePresence)
            throw new BridgeError("E_AMBIGUOUS", "Observed fade presence differs from expectedFadePresence",
                {expected: input.expectedFadePresence, actual: presence});
        var before = null;
        if (state.authorizationScope) {
            before = scalarGraphCore(readEventGraph(String(owner.id), 10000), false);
            if (input.beforeGraph) {
                var reviewed = scalarGraphCore(input.beforeGraph, true);
                if (scalarCanonical(before) !== scalarCanonical(reviewed))
                    throw new BridgeError("E_AMBIGUOUS", "Fade Event graph changed immediately before writing.");
            }
        }
        var mayJournal = presence === "absent" && spec.length > 0 && !input.recovery
            && wasCreated(state, object) && wasCreated(state, owner);
        var beforeCensus = null;
        if (mayJournal) {
            beforeCensus = before || scalarGraphCore(readEventGraph(String(owner.id), 10000), false);
        }
        requirePlan(input);
        applyOfficialFadeCurve(object, spec.side, spec.length, spec.curveShapeOmitted, spec.curveShape);
        requirePlan(input);
        var afterPresence = officialFadePresence(object, spec.relationship);
        var createdFadeObjects = [];
        if (mayJournal) {
            var already = [];
            for (var ci = 0; ci < state.created.length; ci++) already.push(state.created[ci].id);
            var selected = selectJournalableThisPlanFadeObjects(
                object, spec.relationship, beforeCensus, presence, spec.length, already, true);
            var journaledCurve = false;
            for (var si = 0; si < selected.length; si++) {
                if (String(selected[si].entity) === "FadeCurve") journaledCurve = true;
            }
            if (!journaledCurve) {
                throw new BridgeError(
                    "E_AMBIGUOUS",
                    "Official setFade* did not produce a this-plan journalable FadeCurve"
                );
            }
            for (var ji = 0; ji < selected.length; ji++) {
                createdFadeObjects.push(recordCreated(selected[ji], input));
                requirePlan(input);
            }
        }
        return {
            ref: String(object.id).toLowerCase(),
            event: String(owner.id).toLowerCase(),
            side: spec.side,
            method: spec.method,
            requestedLength: spec.length,
            requestedCurveShape: spec.curveShape,
            curveShapeOmitted: spec.curveShapeOmitted,
            observedPresenceBefore: presence,
            observedPresenceAfter: afterPresence,
            createdFadeObjects: createdFadeObjects,
            thisPlanFadeJournaled: createdFadeObjects.length > 0,
            numericReadbackOfficial: false,
            nativeQualified: false,
            runtimeQualified: false
        };
    });

    B.beginParameterDefinitionRpc = guarded("beginParameterDefinitionRpc", function(input) {
        var state = requirePlan(input);
        if (state.parameterDefinitionRpc)
            throw new BridgeError("E_BAD_ARGS", "Parameter definition RPC is already open.");
        if (state.eventReferenceRuntime || state.eventReferenceReceiver || state.pathRuntime || state.physicalInstanceBinding)
            throw new BridgeError("E_BAD_ARGS", "Parameter definition RPC cannot mix other write families.");
        if (input.javascript || input.dispatch_source || input.native_verified || input.authoring_authorized)
            throw new BridgeError("E_BAD_ARGS", "Parameter definition RPC does not accept caller script or qualification flags.");
        if (input.reader_source || input.runtime_source || input.rpc_source || input.report_store_source ||
                input.recovery_source || input.state_reader_source)
            throw new BridgeError("E_BAD_ARGS", "Parameter definition RPC uses the embedded fixed sources only.");
        verifyParameterDefinitionOpening(input.opening, input.contract);
        if (!state.authorizationScope || !Array.isArray((state.authorizationScope.create_parameters || [])) ||
                state.authorizationScope.create_parameters.length < 1)
            throw new BridgeError("E_TARGET_NOT_DECLARED", "Parameter definition RPC requires a reviewed create_parameters scope.");
        state.parameterDefinitionAllowed = true;
        state.parameterDefinitionOpening = input.opening;
        state.parameterDefinitionRpc = createParameterDefinitionRpc(
            input.opening, input.contract,
            function() {
                requirePlan(input);
                return state.parameterDefinitionAllowed === true;
            },
            function() {
                requirePlan(input);
                return state.parameterDefinitionAllowed === true;
            }
        );
        return {ready: true, fixture_loaded: false, transport: "live_bridge"};
    });

    B.dispatchParameterDefinitionRpc = guarded("dispatchParameterDefinitionRpc", function(input) {
        var state = requirePlan(input);
        if (!state.parameterDefinitionRpc)
            throw new BridgeError("E_TARGET_NOT_DECLARED", "Parameter definition RPC requires its independent session.");
        if (input.javascript || input.dispatch_source || input.native_verified || input.authoring_authorized)
            throw new BridgeError("E_BAD_ARGS", "Parameter definition RPC does not accept caller script or qualification flags.");
        if (!input.payload || typeof input.payload !== "object" || Array.isArray(input.payload) ||
                typeof input.stage !== "string" || !input.stage || input.stage.charAt(0) === "_")
            throw new BridgeError("E_BAD_ARGS", "Unknown fixed parameter RPC stage or binding");
        if (input.payload.javascript || input.payload.dispatch_source || input.payload.native_verified ||
                input.payload.authoring_authorized)
            throw new BridgeError("E_BAD_ARGS", "Parameter definition RPC does not accept caller script or qualification flags.");
        return state.parameterDefinitionRpc.dispatch(input.stage, input.payload);
    });

    B.closeParameterDefinitionRpc = guarded("closeParameterDefinitionRpc", function(input) {
        var state = requirePlan(input);
        if (!state.parameterDefinitionRpc)
            throw new BridgeError("E_TARGET_NOT_DECLARED", "Parameter definition RPC requires its independent session.");
        state.parameterDefinitionAllowed = false;
        state.parameterDefinitionRpc = null;
        state.parameterDefinitionOpening = null;
        return {closed: true, fixture_loaded: false, transport: "live_bridge"};
    });

    /* ---------------------------------------------------------------- publish */

    globalContext[KEY] = B;

    /* A short alias, for a human typing in Studio's own console. The MCP always
       uses the long name on the wire, and this never shadows anything. */
    if (typeof globalContext.mcp === "undefined") {
        globalContext.mcp = B;
    }

    if (systemCallsAvailable()) studio.system.print("[mcp_bridge] v" + B.VERSION + " loaded as " + KEY);

})(this);
