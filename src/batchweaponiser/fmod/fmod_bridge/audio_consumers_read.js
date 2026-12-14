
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
    