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
