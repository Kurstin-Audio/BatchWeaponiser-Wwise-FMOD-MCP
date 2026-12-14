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
