/* Two exact native fields on an original retained target. Private repository
 * composition only; no lookup-to-adoption, rollback, factory or release API. */
function createNativePlaylistModeHost(studio,supplied,multi,owned,parentReceipt,parentFrame,requireAuthority,verifyJournal){
    function copy(v){return JSON.parse(JSON.stringify(v));}
    function compileCanonicalSnapshot(text,canonical){
        var stringify=JSON.stringify,parse=JSON.parse,keys=Object.keys,isArray=Array.isArray,
            map=Array.prototype.map,join=Array.prototype.join,sort=Array.prototype.sort,freeze=Object.freeze,createOwn=Object.create;
        var slice=String.prototype.slice,sliceText=Function.prototype.call.bind(slice);
        var parsed=parse(text),offset=0;
        if(canonical(parsed)!==text)throw Error('Exact original canonical JSON text required');
        function compile(value){
            var start=offset,children=[];
            if(value===null||typeof value!=='object'){
                var literal=canonical(value);offset+=literal.length;
                return freeze({kind:'scalar',text:literal,start:start,end:offset});
            }
            if(isArray(value)){
                offset++;
                for(var a=0;a<value.length;a++){if(a)offset++;children.push(compile(value[a]));}
                offset++;
                return freeze({kind:'array',children:freeze(children),start:start,end:offset});
            }
            var names=keys(value).sort(),encoded=[];
            offset++;
            for(var i=0;i<names.length;i++){
                if(i)offset++;var key=stringify(names[i]);encoded.push(key);offset+=key.length+1;
                children.push(compile(value[names[i]]));
            }
            offset++;
            return freeze({kind:'object',encoded:freeze(encoded),children:freeze(children),start:start,end:offset});
        }
        var expected=compile(parsed);
        if(offset!==text.length)throw Error('Complete expected canonical spans required');
        function expectedText(node){return node.kind==='scalar'?node.text:sliceText(text,node.start,node.end);}
        function original(){return JSON.stringify===stringify&&JSON.parse===parse&&Object.keys===keys&&Array.isArray===isArray&&
            Array.prototype.map===map&&Array.prototype.join===join&&Array.prototype.sort===sort&&Object.freeze===freeze&&String.prototype.slice===slice&&Object.create===createOwn;}
        function encode(value,node){
            if(value===null||typeof value!=='object'||!node)return canonical(value);
            if(isArray(value)){
                if(node.kind!=='array')return canonical(value);
                return '['+value.map(function(item,index){return encode(item,node.children[index]);}).join(',')+']';
            }
            if(node.kind!=='object')return canonical(value);
            /* Object.keys already owns every numeric slot: reuse those slots rather
             * than calling push or assigning into a new array with inherited setters. */
            var names=keys(value).sort(),foreign=null,same=names.length===node.encoded.length;
            for(var i=0;i<names.length;i++){
                var key=stringify(names[i]),matched=i<node.encoded.length&&key===node.encoded[i];
                var content=encode(value[names[i]],matched?node.children[i]:null);
                if(!matched){if(!foreign)foreign=createOwn(null);foreign[i]={key:key};}
                names[i]=content;
                same=matched&&content===expectedText(node.children[i])&&same;
            }
            if(same)return expectedText(node);
            for(var j=0;j<names.length;j++)names[j]=(foreign&&foreign[j]?foreign[j].key:node.encoded[j])+':'+names[j];
            return '{'+names.join(',')+'}';
        }
        return function matches(value){
            if(!original())return canonical(value)===text;
            var result=encode(value,expected)===text;
            if(!original())throw Error('Canonical comparison intrinsics changed');
            return result;
        };
    }
    function canonical(v){if(v===null||typeof v!=='object')return JSON.stringify(v);
        if(Array.isArray(v))return '['+v.map(canonical).join(',')+']';
        return '{'+Object.keys(v).sort().map(function(k){return JSON.stringify(k)+':'+canonical(v[k]);}).join(',')+'}';}
    function same(a,b){return canonical(a)===canonical(b);}
    function shape(v,keys){return v&&typeof v==='object'&&!Array.isArray(v)&&same(Object.keys(v).sort(),keys.slice().sort());}
    var contract=copy(supplied),text=canonical(contract),sourceMatches=compileCanonicalSnapshot(text,canonical),spec=contract.native_mode,fields=['playlistMode','playbackMode'];
    if(!shape(spec,['schema','kind','event_ref','container_ref','fields','parent_stage','source_binding','deletions'])||
        spec.schema!==1||spec.kind!=='native_playlist_mode_requirements_v1'||spec.event_ref!==contract.event_ref||
        spec.container_ref!==contract.container_ref||!same(spec.fields,fields)||!same(spec.deletions,[])||
        !contract.field_scope||contract.field_scope.ref!==contract.container_ref||
        !same(contract.field_scope.allowed_fields.slice().sort(),fields.slice().sort())||
        typeof requireAuthority!=='function'||typeof verifyJournal!=='function'||typeof observeNativePlaylistModeSource!=='function')
        throw Error('Exact independently granted native mode target/fields required');
    var originalOwned=copy(owned),ownedText=canonical(owned),binding=spec.source_binding,
        project=studio.project,lookup=project.lookup,sourceReader=observeNativePlaylistModeSource;
    if(!shape(owned,['event_id','track_id','timeline_id','container_id'])||owned.container_id!==multi.id||
        Object.keys(owned).map(function(k){return owned[k];}).filter(function(id,index,all){return all.indexOf(id)===index;}).length!==4||
        binding.native_source_rows.some(function(row){return Object.keys(owned).some(function(k){return row.id===owned[k];});}))
        throw Error('Distinct retained native mode roles, never source objects, required');
    var targetIdentity=triple(multi),sourceRequest={nodes:binding.paths.map(function(row){return {id:row.id,entity:row.entity,path:row.path};})};
    var sequence=0,failed=false,busy=false,attempted=false,baseline=null,pending=null,accepted=null,
        records=[],skipped=[],observations=[],rawErrors=[],phase='prepared',api,methods,sourceBaseline={},initial=copy(parentFrame);
    function triple(o){if(!o||typeof o.id!=='string'||typeof o.entity!=='string'||o.isValid!==true)
        throw Error('Live retained native mode target required');return {id:o.id,entity:o.entity,isValid:true};}
    function map(frame){var result=Object.create(null);frame.passes[0].objects.forEach(function(row){result[row.id]=row;});return result;}
    function stable(v){return {passes:v.passes,terminal:v.terminal_objects,coverage:v.coverage,identity:v.identity_observations,
        encoding:v.identity_observation_encoding,defaults:v.default_metadata_complete,unavailable:v.unavailable_default_observations};}
    var initialRows=map(initial);
    binding.native_source_rows.forEach(function(row){if(!initialRows[row.id])throw Error('Original parent source prefix missing');
        sourceBaseline[row.id]=copy(initialRows[row.id]);});
    function pins(){
        if(failed||studio.project!==project||project.lookup!==lookup||observeNativePlaylistModeSource!==sourceReader||
            !sourceMatches(supplied)||!sourceMatches(contract)||canonical(owned)!==ownedText||
            !same(triple(multi),targetIdentity)||!same(triple(lookup.call(project,targetIdentity.id)),targetIdentity))
            throw Error('Original native mode binding/target changed');
        var expected=contract.native_birth.runtime_identity,w=project.workspace,a=studio.application,v=studio.version;
        if(!w||!a||!v||!same({project:project.filePath,workspace:w.id,application:a.filePath,
            version:[v.productVersion,v.majorVersion,v.minorVersion,v.buildNumber]},expected))
            throw Error('Native mode runtime changed');
        if(methods)Object.keys(methods).forEach(function(k){if(api[k]!==methods[k])throw Error('Original native mode host replaced');});
    }
    function authority(){pins();if(requireAuthority(contract)!==true)throw Error('Native mode authority refused');pins();return true;}
    function modes(rows,id){var row=rows[id],result={};
        if(!row||row.entity!=='MultiSound'||row.isValid!==true)throw Error('Retained native mode target absent');
        fields.forEach(function(field){var prop=row.properties[field];if(!prop||typeof prop.value!=='number'||
            !isFinite(prop.value)||Math.floor(prop.value)!==prop.value||prop.value<0||prop.value>2147483647||prop.direct!==prop.value)
                throw Error('Both exact native mode integer values required');result[field]=prop.value;});return result;
    }
    function capture(){
        authority();var observation=sourceReader(studio,sourceRequest,authority);observations.push(copy(observation));
        var a=observation.before,b=observation.after;
        if(observation.complete!==true||!same(stable(a),stable(b))||
            !same(observation.path_passes[0],binding.paths)||!same(observation.path_passes[1],binding.paths))
            throw Error('Complete stable original native mode source paths/frames required');
        var rows=map(b);Object.keys(sourceBaseline).forEach(function(id){if(!same(rows[id],sourceBaseline[id]))throw Error('Original source changed after parent completion');});
        if(!same(modes(rows,binding.source_container),binding.source_values))throw Error('Original native source mode values changed');
        modes(rows,originalOwned.container_id);authority();return {frame:copy(b),source:copy(observation)};
    }
    function verify(receipt){authority();var r=copy(receipt),e=copy(pending),rt=canonical(r),et=canonical(e);
        if(verifyJournal(contract,r,e)!==true||canonical(r)!==rt||canonical(e)!==et)throw Error('Original native mode journal unavailable/changed');authority();}
    function inspect(){return copy({sequence:sequence,phase:phase,completed:sequence===2,failed:failed,records:records,
        observations:observations,pending:pending,skipped_fields:skipped,
        writes_may_have_applied:attempted,state_uncertain:attempted&&(failed||sequence!==2),
        native_qualified:false,authorization_verified:false,metadata_verified:false,release_authorized:false,write_hash:null});}
    function guarded(body){return function(){if(failed||busy){failed=true;throw Error('Native mode cannot reenter/continue');}
        busy=true;try{return body.apply(null,arguments);}catch(error){failed=true;rawErrors.push(error);
            try{if(error&&(typeof error==='object'||typeof error==='function'))error.nativeModeObservation=inspect();}catch(secondary){rawErrors.push(secondary);}throw error;
        }finally{busy=false;}};}
    api={inspect:inspect,rawErrors:rawErrors};
    api.prepareNext=guarded(function(){
        if(pending)throw Error('Unconsumed native mode intent');phase='prepare';var current=capture();
        if(!same(stable(current.frame),stable(baseline?baseline.frame:initial)))throw Error('Native mode prefix changed before preparation');
        baseline=current;
        while(sequence<2){var field=fields[sequence],value=modes(map(current.frame),originalOwned.container_id)[field],desired=binding.source_values[field];
            if(value!==desired)break;
            skipped.push({sequence:sequence,field:field,value:value});sequence++;
        }
        if(sequence===2){phase='completed_held';return {stage:'completed_held',state:{sequence:2,completed:true,failed:false,skipped_fields:copy(skipped)}};}
        var field=fields[sequence];pending={initialization_sha256:contract.initialization_sha256,sequence:sequence,field:field,
            before_value:modes(map(current.frame),originalOwned.container_id)[field],written:binding.source_values[field],
            owned:copy(originalOwned),parent_observed_receipt:copy(parentReceipt),before:copy(current.frame),source_observation:copy(current.source)};
        return {stage:'awaiting_journal',entry:copy(pending),writes_performed:false};
    });
    api.acceptJournal=guarded(function(receipt){if(!pending||accepted)throw Error('Original unaccepted native mode intent required');phase='accept';verify(receipt);
        accepted=copy(receipt);return {accepted:true,writes_performed:false};});
    api.writePrepared=guarded(function(){
        if(!pending||!accepted||sequence>=2)throw Error('Original accepted changed-field native mode intent required');verify(accepted);
        phase='imminent';var imminent=capture();if(!same(stable(imminent.frame),stable(baseline.frame)))throw Error('Native mode imminent CAS failed');
        verify(accepted);authority();phase='write';attempted=true;multi[pending.field]=pending.written;pins();
        phase='after';var after=capture();phase='review';var expected=map(imminent.frame),now=map(after.frame),prop=expected[originalOwned.container_id].properties[pending.field];
        prop.value=pending.written;prop.direct=pending.written;
        if(!same(imminent.frame.passes[0].documents,after.frame.passes[0].documents)||!same(expected,now))
            throw Error('Native mode changed an undeclared field/object or ignored the setter');
        var record={schema:1,kind:'native-mode-step-observation-v1',entry:copy(pending),accepted:copy(accepted),
            before:copy(baseline.frame),after:copy(after.frame),source_observations:[copy(baseline.source),copy(imminent.source),copy(after.source)],
            created_records:[],writes_may_have_applied:true,state_uncertain:false,
            authorization_verified:false,metadata_verified:false,native_qualified:false,release_authorized:false};
        records.push(record);baseline=after;pending=null;accepted=null;sequence++;return copy(record);
    });
    api.readCurrent=guarded(function(){if(sequence!==2||pending)throw Error('Every native mode field must complete');var current=capture();
        if(!same(stable(current.frame),stable(baseline.frame)))throw Error('Completed native mode prefix changed');return copy(current);});
    methods={};Object.keys(api).forEach(function(k){methods[k]=api[k];});authority();return api;
}
