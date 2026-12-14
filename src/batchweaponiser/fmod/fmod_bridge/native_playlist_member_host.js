/* Fixed private native SingleSound stages; original factory result is retained
 * before observation. Every setter requires the preceding complete census CAS.
 * No raw legacy adoption, arbitrary field writes, undo or public admission. */
function createNativePlaylistMemberHost(studio,supplied,multi,operationId,parentReceipt,requireAuthority,verifyJournal,parentFrame){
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
    var contract=copy(supplied),text=canonical(contract),sourceMatches=compileCanonicalSnapshot(text,canonical),steps=['create_sound','attach_sound','set_audio','set_name'],spec=contract.native_members;
    if(!shape(spec,['schema','kind','container_ref','operations','deletions'])||spec.schema!==1||
            spec.kind!=='native_playlist_members_requirements_v1'||spec.container_ref!==contract.container_ref||
            !same(spec.deletions,[])||!Array.isArray(spec.operations)||!spec.operations.length||spec.operations.length>500||
            !contract.native_container||contract.native_birth.profile!=='native_playlist'||
            typeof requireAuthority!=='function'||typeof verifyJournal!=='function')throw Error('Exact native member contract required');
    var selected=spec.operations.filter(function(r){return r.operation_id===operationId;}),
        ops=contract.creation_plan.operations.filter(function(op){return op.id===operationId;});
    if(selected.length!==1||ops.length!==1)throw Error('One exact native member operation required');
    var row=selected[0],op=ops[0],data=op.data,scope=contract.creation_scope;
    if(!shape(row,['operation_id','audio','steps'])||!same(row.steps,steps)||!shape(row.audio,['ref','id','entity'])||
            row.audio.entity!=='AudioFile'||row.audio.ref!==data.audio_file||op.enabled!==true||
            op.type!=='add_playlist_single_sound'||data.container!==contract.container_ref||scope.deletions.length||
            !scope.create_under.some(function(r){return r.ref===contract.container_ref&&r.types.indexOf('SingleSound')>=0;})||
            scope.audio_refs.indexOf(data.audio_file)<0||typeof data.name!=='string'||!data.name||data.name!==data.name.trim()||
            data.name.length>255||/[\\/\x00-\x1f]/.test(data.name))throw Error('Exact independently granted native member/audio/name required');
    var project=studio.project,create=project.create,lookup=project.lookup,readerFactory=createEventSupportObservationReader,
        audio=lookup.call(project,data.audio_file),containerId=multi&&multi.id;
    var sequence=0,failed=false,busy=false,attempted=false,returned=null,returnedIdentity=null,pending=null,accepted=null,baseline=null,
        records=[],rawErrors=[],api,methods;
    var initialPrefix=parentFrame===undefined?null:copy(parentFrame);
    function triple(o){if(!o||typeof o.id!=='string'||!/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/.test(o.id)||
        typeof o.entity!=='string'||typeof o.isValid!=='boolean')throw Error('Native member identity unavailable');
        return {id:o.id,entity:o.entity,isValid:o.isValid};}
    if(typeof create!=='function'||!same(triple(audio),{id:row.audio.id,entity:'AudioFile',isValid:true})||
            !same(triple(multi),{id:containerId,entity:'MultiSound',isValid:true}))throw Error('Original live native member parent/audio required');
    function pins(){
        if(failed||studio.project!==project||project.create!==create||project.lookup!==lookup||
                createEventSupportObservationReader!==readerFactory||!sourceMatches(supplied)||!sourceMatches(contract)||
                !same(triple(multi),{id:containerId,entity:'MultiSound',isValid:true})||
                !same(triple(audio),{id:row.audio.id,entity:'AudioFile',isValid:true})||
                !same(triple(lookup.call(project,data.audio_file)),triple(audio)))throw Error('Original native member binding changed');
        if(returnedIdentity&&(!same(triple(returned),returnedIdentity)||!same(triple(lookup.call(project,returnedIdentity.id)),returnedIdentity)))
            throw Error('Original native member factory identity changed');
        var identity=contract.native_birth.runtime_identity,v=studio.version;
        if(project.filePath!==identity.project||!project.workspace||project.workspace.id!==identity.workspace||
                !studio.application||studio.application.filePath!==identity.application||!v||
                !same([v.productVersion,v.majorVersion,v.minorVersion,v.buildNumber],identity.version))throw Error('Native member runtime changed');
        if(methods)Object.keys(methods).forEach(function(k){if(api[k]!==methods[k])throw Error('Original native member host replaced');});
    }
    function guard(){pins();if(requireAuthority(contract)!==true)throw Error('Native member authority refused');pins();return true;}
    var reader=readerFactory(studio,guard,'native_playlist'),read=reader.readObservation;
    function capture(){guard();if(reader.readObservation!==read)throw Error('Native member reader replaced');var frame=read().evidence;pins();return copy(frame);}
    function stable(v){return {passes:v.passes,terminal:v.terminal_objects,coverage:v.coverage,identity:v.identity_observations,
        encoding:v.identity_observation_encoding,defaults:v.default_metadata_complete,unavailable:v.unavailable_default_observations};}
    function map(frame){var rows=Object.create(null);frame.passes[0].objects.forEach(function(r){rows[r.id]=r;});return rows;}
    function one(r,key,target){if(!r||!same(r.relationships[key],{cardinality:'ToOne',destinations:target?[target]:[],direct:target}))
        throw Error('Exact native member relation differs: '+key);}
    function verify(receipt){guard();var r=copy(receipt),e=copy(pending),a=canonical(r),b=canonical(e);
        if(verifyJournal(contract,r,e)!==true||canonical(r)!==a||canonical(e)!==b)throw Error('Original native member journal unavailable/changed');guard();}
    function review(before,after,child){
        var old=map(before),now=map(after),expected=copy(old),id=child.id,parent=expected[containerId],sound;
        if(!same(before.passes[0].documents,after.passes[0].documents)||!parent||parent.entity!=='MultiSound'||!parent.isValid)
            throw Error('Original native member schema/parent differs');
        if(sequence===0){
            if(old[id]||!same(Object.keys(now).filter(function(k){return !old[k];}),[id])||!now[id]||
                    now[id].entity!=='SingleSound'||!now[id].isValid)throw Error('Exactly one new live native SingleSound required');
            sound=copy(now[id]);['owner','audioTrack','parameter','audioFile','playPercentage'].forEach(function(k){one(sound,k,null);});
            expected[id]=sound;
        }else{
            sound=expected[id];if(!sound||sound.entity!=='SingleSound'||!sound.isValid)throw Error('Original created member missing');
            one(sound,'audioTrack',null);one(sound,'parameter',null);one(sound,'playPercentage',null);
            if(sequence===1){
                one(sound,'owner',null);sound.relationships.owner={cardinality:'ToOne',destinations:[triple(multi)],direct:triple(multi)};
                var rel=parent.relationships.sounds;
                if(!rel||rel.cardinality!=='ToMany'||rel.destinations.some(function(t){return t.id===id;}))throw Error('Exact native member append slot required');
                ['destinations','direct'].forEach(function(k){rel[k].push(copy(child));if(!rel.ordered)rel[k].sort(function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;});});
            }else{
                one(sound,'owner',triple(multi));
                if(sequence===2){one(sound,'audioFile',null);sound.relationships.audioFile={cardinality:'ToOne',destinations:[triple(audio)],direct:triple(audio)};}
                else{if(!sound.properties.name)throw Error('Original declared member name required');sound.properties.name.value=data.name;sound.properties.name.direct=data.name;}
            }
        }
        if(!same(expected,now))throw Error('Unreviewed native member field/collateral');
        Object.keys(now[id].relationships).forEach(function(k){now[id].relationships[k].destinations.forEach(function(t){
            if(sequence>=1&&k==='owner'&&t.id===containerId||sequence>=2&&k==='audioFile'&&t.id===row.audio.id)return;
            throw Error('Unreviewed native member external reference');});});
    }
    function inspect(){return copy({sequence:sequence,failed:failed,attempted:attempted,steps_complete:sequence===4,
        records:records,writes_may_have_applied:attempted,state_uncertain:attempted&&(failed||sequence!==4),
        native_qualified:false,authorization_verified:false,metadata_verified:false,release_authorized:false,write_hash:null});}
    function guarded(body){return function(){if(failed||busy){failed=true;throw Error('Native member reentry/failed continuation refused');}
        busy=true;try{return body.apply(null,arguments);}catch(error){failed=true;rawErrors.push(error);
            try{if(error&&(typeof error==='object'||typeof error==='function'))error.nativeMemberObservation=inspect();}catch(second){rawErrors.push(second);}throw error;
        }finally{busy=false;}};}
    api={inspect:inspect,originalReturn:function(){return returned;},rawErrors:rawErrors};
    api.prepareNext=guarded(function(){
        if(pending)throw Error('Unconsumed native member intent');var current=capture();
        if(!baseline&&initialPrefix&&!same(stable(current),stable(initialPrefix)))throw Error('Native container changed after member claim');
        if(baseline&&!same(stable(current),stable(baseline)))throw Error('Native member prefix changed before prepare');
        baseline=current;
        if(sequence===4)return {stage:'completed_held',state:{sequence:4,completed:true,failed:false}};
        if(sequence===0){
            var rows=map(current),rel=rows[containerId]&&rows[containerId].relationships.sounds;
            if(!rel||rel.cardinality!=='ToMany')throw Error('Original native member list missing');
            rel.destinations.forEach(function(t){var child=rows[t.id];if(!child||child.entity!=='SingleSound'||
                !child.properties.name||child.properties.name.value===data.name)throw Error('Native member name/prefix conflict');});
        }
        pending={initialization_sha256:contract.initialization_sha256,operation_id:op.id,sequence:sequence,step:steps[sequence],
            container_id:containerId,sound_id:returned?returned.id:null,audio_id:row.audio.id,audio_ref:data.audio_file,name:data.name,
            parent_observed_receipt:copy(parentReceipt),before:copy(current)};
        return {stage:'awaiting_journal',entry:copy(pending),writes_performed:false};
    });
    api.acceptJournal=guarded(function(receipt){if(!pending||accepted)throw Error('Unaccepted native member intent required');
        verify(receipt);accepted=copy(receipt);return {accepted:true,writes_performed:false};});
    api.writePrepared=guarded(function(){
        if(!pending||!accepted||sequence>=4)throw Error('Original accepted native member intent required');verify(accepted);
        var imminent=capture();if(!same(stable(imminent),stable(baseline)))throw Error('Native member imminent CAS failed');
        if(sequence>0){var live=map(imminent)[returned.id];if(!live||!same(triple(returned),{id:live.id,entity:'SingleSound',isValid:true})||
            !same(triple(lookup.call(project,returned.id)),triple(returned)))throw Error('Original member return absent from current census');}
        verify(accepted);guard();attempted=true;
        if(sequence===0)returned=create.call(project,'SingleSound');
        else if(sequence===1)returned.owner=multi;
        else if(sequence===2)returned.audioFile=audio;
        else returned.name=data.name;
        var first=triple(returned),second=triple(returned);pins();
        if(!same(first,second)||!same(first,{id:first.id,entity:'SingleSound',isValid:true}))throw Error('Native member returned identity differs');
        if(sequence===0)returnedIdentity=copy(first);
        else if(!same(first,returnedIdentity))throw Error('Original native member factory identity drifted at setter');
        var after=capture();review(imminent,after,first);
        var record={schema:1,kind:'native-member-step-observation-v1',entry:copy(pending),accepted:copy(accepted),returned_identity:first,
            before:copy(baseline),after:copy(after),partial_captures:[copy(baseline),copy(imminent),copy(after)],
            created_records:sequence===0?[{id:first.id,entity:'SingleSound'}]:[],writes_may_have_applied:true,state_uncertain:false,
            causal_creation_verified:false,authorization_verified:false,metadata_verified:false,native_qualified:false,release_authorized:false};
        records.push(record);baseline=after;pending=null;accepted=null;sequence++;return copy(record);
    });
    api.readCurrent=guarded(function(){if(sequence!==4||pending)throw Error('All native member steps required');
        var current=capture();if(!same(stable(current),stable(baseline)))throw Error('Completed native member prefix changed');return current;});
    methods={};Object.keys(api).forEach(function(k){methods[k]=api[k];});guard();return api;
}
