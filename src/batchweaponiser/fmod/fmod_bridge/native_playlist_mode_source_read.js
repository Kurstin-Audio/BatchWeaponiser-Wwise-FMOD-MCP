/* Fixed read-only source bridge. No factory, field setter, owner adoption or
 * authority minted from the delivered DATA. Partial evidence survives errors. */
function observeNativePlaylistModeSource(studio,supplied,requireAuthority){
    function copy(v){return JSON.parse(JSON.stringify(v));}
    function canonical(v){if(v===null||typeof v!=='object')return JSON.stringify(v);
        if(Array.isArray(v))return '['+v.map(canonical).join(',')+']';
        return '{'+Object.keys(v).sort().map(function(k){return JSON.stringify(k)+':'+canonical(v[k]);}).join(',')+'}';}
    function shape(v,keys){return v&&typeof v==='object'&&!Array.isArray(v)&&
        canonical(Object.keys(v).sort())===canonical(keys.slice().sort());}
    if(!shape(supplied,['nodes'])||!Array.isArray(supplied.nodes)||!supplied.nodes.length||supplied.nodes.length>10000||
            typeof requireAuthority!=='function'||typeof createEventSupportObservationReader!=='function')
        throw Error('Exact bounded native mode source nodes and original guard required');
    var request=copy(supplied),text=canonical(supplied),seen=Object.create(null);
    request.nodes.forEach(function(row){if(!shape(row,['id','entity','path'])||typeof row.id!=='string'||
        !/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/.test(row.id)||seen[row.id]||
        typeof row.entity!=='string'||!row.entity||typeof row.path!=='string'||!row.path||row.path.length>65536)
            throw Error('Exact unique native mode source identity/path required');seen[row.id]=true;});
    var project=studio.project,lookup=project.lookup,factory=createEventSupportObservationReader,runtime=null;
    var evidence={schema:1,kind:'native-playlist-mode-source-observation-v1',before:null,path_passes:[],after:null,
        phase:'authority',active_pass:null,active_id:null,
        complete:false,writes_performed:false,authorization_verified:false,native_qualified:false,write_hash:null};
    function triple(o){if(!o||typeof o.id!=='string'||typeof o.entity!=='string'||o.isValid!==true)
        throw Error('Live native mode source identity unavailable');return {id:o.id,entity:o.entity,isValid:true};}
    function pins(){
        if(studio.project!==project||project.lookup!==lookup||createEventSupportObservationReader!==factory||
                canonical(supplied)!==text||canonical(request)!==text)throw Error('Original native mode source binding changed');
        if(runtime){var v=studio.version,w=project.workspace,a=studio.application;
            if(!v||!w||!a||canonical({project:project.filePath,workspace:w.id,application:a.filePath,
                version:[v.productVersion,v.majorVersion,v.minorVersion,v.buildNumber]})!==canonical(runtime))
                throw Error('Native mode source runtime changed');}
    }
    function guard(){pins();if(requireAuthority(copy(request))!==true)throw Error('Native mode source authority refused');pins();return true;}
    try{
        guard();var reader=factory(studio,guard,'native_playlist'),read=reader.readObservation;
        evidence.phase='before';evidence.before=read().evidence;runtime=copy(evidence.before.identity_observations[0].identity);guard();
        for(var pass=0;pass<2;pass++){
            var rows=[];evidence.path_passes.push(rows);
            request.nodes.forEach(function(wanted){
                evidence.phase='path';evidence.active_pass=pass;evidence.active_id=wanted.id;
                guard();var object=lookup.call(project,wanted.id),first=triple(object),method=object.getPath;
                if(first.id!==wanted.id||first.entity!==wanted.entity)throw Error('Native mode source lookup differs');
                guard();var available=method!==undefined&&method!==null,value;
                if(available&&typeof method!=='function')throw Error('Native mode source path reader is not callable');
                value=available?method.call(object):null;
                rows.push({id:first.id,entity:first.entity,path:value===undefined||value===null?first.id:value,method_available:available});
                guard();
                if(canonical(first)!==canonical(triple(object))||canonical(first)!==canonical(triple(lookup.call(project,wanted.id))))
                    throw Error('Native mode source identity changed during path read');
                if(typeof rows[rows.length-1].path!=='string'||!rows[rows.length-1].path||rows[rows.length-1].path!==wanted.path)
                    throw Error('Native mode source path differs from complete reviewed graph');
            });
        }
        evidence.phase='after';evidence.active_pass=null;evidence.active_id=null;
        if(reader.readObservation!==read)throw Error('Original native mode source observer changed');
        evidence.after=read().evidence;guard();evidence.phase='complete';evidence.complete=true;return copy(evidence);
    }catch(error){
        evidence.complete=false;
        if(error&&(typeof error==='object'||typeof error==='function'))error.nativeModeSourceObservation=evidence;
        throw error;
    }
}
