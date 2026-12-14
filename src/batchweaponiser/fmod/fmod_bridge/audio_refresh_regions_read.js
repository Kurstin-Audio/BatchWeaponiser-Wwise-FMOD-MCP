/* Fixed read-only refresh-region evidence. Requires readAudioConsumers.
 * No refreshAudio invocation, object setters, menus, selection or playback.
 */
function readAudioRefreshRegions(cap) {
    var p=studio.project, identity={project_path:p.filePath,workspace_id:String(p.workspace.id).toLowerCase()};
    var result={schema:1,project_path:identity.project_path,workspace_id:identity.workspace_id,
        census:null,regions:[],problems:[],truncated:false};
    var numeric=["start","length","derivedStartPoint","derivedEndPoint","startOffset","timelockedOffset","pitch"];
    var flags=["isAsync","isCutoff","looping"];
    function id(o) {
        if(!o || o.isValid!==true || !/^\{[0-9a-f-]{36}\}$/i.test(String(o.id)) || !o.entity)
            throw Error("Unknown region object identity");
        return String(o.id).toLowerCase();
    }
    function link(o,key) {
        var rel=o.relationships && o.relationships[key], direct=o[key];
        if(!rel || rel.cardinality!=="ToOne" || typeof rel.isOrdered!=="boolean" ||
                Object.prototype.toString.call(rel.destinations)!=="[object Array]" || rel.destinations.length>1)
            throw Error("Unreadable region relationship: "+key);
        if(!rel.destinations.length) {
            if(direct!==null) throw Error("Unassigned region relationship not explicitly null: "+key);
            return null;
        }
        var target=rel.destinations[0], identifier=id(target);
        if(id(direct)!==identifier || String(direct.entity)!==String(target.entity)) throw Error("Region relationship disagrees: "+key);
        return {id:identifier,entity:String(target.entity)};
    }
    function collect() {
        var census=readAudioConsumers(cap,false);
        if(census.truncated || census.problems.length) throw Error("Incomplete AudioFile/SingleSound census: "+JSON.stringify(census.problems));
        var regions=[],size=0;
        for(var i=0;i<census.sounds.length;i++) {
            var expected=census.sounds[i], o=p.lookup(expected.id);
            if(id(o)!==expected.id || String(o.entity)!=="SingleSound") throw Error("Census sound changed");
            var row={id:expected.id,fields:{},relationships:{}};
            for(var n=0;n<numeric.length;n++) {
                var value=o[numeric[n]];
                if(typeof value!=="number" || !isFinite(value)) throw Error("Unknown region numeric field: "+numeric[n]);
                row.fields[numeric[n]]=value;
            }
            for(var b=0;b<flags.length;b++) {
                var flag=o[flags[b]];
                if(typeof flag!=="boolean") throw Error("Unknown region boolean field: "+flags[b]);
                row.fields[flags[b]]=flag;
            }
            var keys=["audioFile","audioTrack","owner","parameter"];
            for(var r=0;r<keys.length;r++) row.relationships[keys[r]]=link(o,keys[r]);
            var audio=row.relationships.audioFile;
            if((audio?audio.id:null)!==expected.audio_file_id || (audio && audio.entity!=="AudioFile"))
                throw Error("Region AudioFile differs from census");
            size+=JSON.stringify(row).length;
            if(size>1500000) throw Error("Region evidence byte budget exceeded");
            regions.push(row);
        }
        return {census:census,regions:regions};
    }
    try {
        var first=collect(); result.census=first.census;result.regions=first.regions;
        var second=collect();
        if(JSON.stringify(first)!==JSON.stringify(second)) throw Error("Refresh regions changed during read");
        if(p.filePath!==identity.project_path || String(p.workspace.id).toLowerCase()!==identity.workspace_id)
            throw Error("Project changed during refresh-region read");
    } catch(error) {result.problems.push(String(error));}
    return result;
}
