/* Fixed native PlayPercentage stages. Raw member/weight objects stay in this
 * session; no JSON ownership adoption, implicit redistribution or mode edits. */
function createNativePlaylistWeightHost(studio,supplied,multi,members,operationId,parentReceipt,requireAuthority,verifyJournal,parentFrame){
    function copy(v){return JSON.parse(JSON.stringify(v));}
    /* Compile only the immutable expected text; every current value is reread. */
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
    var contract=copy(supplied),text=canonical(contract),sourceMatches=compileCanonicalSnapshot(text,canonical),spec=contract.native_weights,steps=['create_weight','attach_weight','link_weight','set_percentage'];
    if(!shape(spec,['schema','kind','operation_id','container_ref','entries','steps','parent_update','member_updates','deletions'])||
            spec.schema!==1||spec.kind!=='native_playlist_weights_requirements_v1'||spec.operation_id!==operationId||
            spec.container_ref!==contract.container_ref||!same(spec.steps,steps)||!same(spec.deletions,[])||
            !same(spec.parent_update,{field:'playPercentages',child_entity:'PlayPercentage'})||contract.native_birth.profile!=='native_playlist'||
            !Array.isArray(members)||!members.length||members.length>500||typeof requireAuthority!=='function'||typeof verifyJournal!=='function')
        throw Error('Exact native weight vector/parent/guard requirements required');
    var ops=contract.creation_plan.operations.filter(function(op){return op.id===operationId;});
    if(ops.length!==1||ops[0].enabled!==true||ops[0].type!=='initialize_playlist_weights'||ops[0].data.container!==contract.container_ref||
            !same(spec.entries,ops[0].data.entries)||!Array.isArray(spec.entries)||spec.entries.length!==members.length||
            !same(members.map(function(m){return m.operation_id;}),contract.native_members.operations.map(function(m){return m.operation_id;}))||
            !contract.creation_scope.create_under.some(function(r){return r.ref===contract.container_ref&&r.types.indexOf('PlayPercentage')>=0;}))
        throw Error('Complete independently granted native weight operation required');
    var project=studio.project,create=project.create,lookup=project.lookup,readerFactory=createEventSupportObservationReader;
    var containerId=multi&&multi.id,items=[],seen=Object.create(null),total=0;
    spec.entries.forEach(function(e){
        if(!shape(e,['sound','percentage'])||typeof e.sound!=='string'||seen[e.sound]||typeof e.percentage!=='number'||
                !isFinite(e.percentage)||e.percentage<0||e.percentage>100||e.percentage===0&&1/e.percentage===-Infinity)
            throw Error('Exact unique native percentages required');
        var selected=members.filter(function(m){return 'op:'+m.operation_id===e.sound;});
        if(selected.length!==1)throw Error('Native weight must name an original created member');
        seen[e.sound]=true;total+=e.percentage;items.push({sound:selected[0].sound,identity:triple(selected[0].sound),ref:e.sound,percentage:e.percentage});
    });
    if(total!==100||!same(spec.member_updates,spec.entries.map(function(e){return {sound:e.sound,field:'playPercentage'};})))
        throw Error('Native complete sum100 and independent member inverse grants required');
    var sequence=0,failed=false,busy=false,attempted=false,baseline=null,pending=null,accepted=null,
        weights=[],weightIdentities=[],records=[],rawErrors=[],api,methods,initialPrefix=parentFrame===undefined?null:copy(parentFrame);
    function triple(o){if(!o||typeof o.id!=='string'||!/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/.test(o.id)||
        typeof o.entity!=='string'||typeof o.isValid!=='boolean')throw Error('Native weight identity unavailable');
        return {id:o.id,entity:o.entity,isValid:o.isValid};}
    function pins(){
        if(failed||studio.project!==project||project.create!==create||project.lookup!==lookup||createEventSupportObservationReader!==readerFactory||
                !sourceMatches(supplied)||!sourceMatches(contract)||!same(triple(multi),{id:containerId,entity:'MultiSound',isValid:true}))
            throw Error('Original native weight source/parent binding changed');
        var id=contract.native_birth.runtime_identity,v=studio.version;
        if(project.filePath!==id.project||!project.workspace||project.workspace.id!==id.workspace||!studio.application||
                studio.application.filePath!==id.application||!v||!same([v.productVersion,v.majorVersion,v.minorVersion,v.buildNumber],id.version))
            throw Error('Native weight runtime changed');
        items.forEach(function(item){if(item.identity.entity!=='SingleSound'||item.identity.isValid!==true||!same(triple(item.sound),item.identity)||
            !same(triple(lookup.call(project,item.identity.id)),item.identity))throw Error('Original native weight member changed');});
        weights.forEach(function(weight,index){if(weightIdentities[index]&&(!same(triple(weight),weightIdentities[index])||
            !same(triple(lookup.call(project,weightIdentities[index].id)),weightIdentities[index])))throw Error('Original native weight factory identity changed');});
        if(methods)Object.keys(methods).forEach(function(k){if(api[k]!==methods[k])throw Error('Original native weight host replaced');});
    }
    function guard(){pins();if(requireAuthority(contract)!==true)throw Error('Native weight authority refused');pins();return true;}
    if(typeof create!=='function')throw Error('Original native weight factory required');
    var reader=readerFactory(studio,guard,'native_playlist'),read=reader.readObservation;
    function capture(){guard();if(reader.readObservation!==read)throw Error('Native weight reader replaced');var frame=read().evidence;pins();return copy(frame);}
    function stable(v){return {passes:v.passes,terminal:v.terminal_objects,coverage:v.coverage,identity:v.identity_observations,
        encoding:v.identity_observation_encoding,defaults:v.default_metadata_complete,unavailable:v.unavailable_default_observations};}
    function map(v){var rows=Object.create(null);v.passes[0].objects.forEach(function(r){rows[r.id]=r;});return rows;}
    function one(row,key,target){if(!row||!same(row.relationships[key],{cardinality:'ToOne',destinations:target?[target]:[],direct:target}))
        throw Error('Exact native weight relation differs: '+key);}
    function verify(receipt){guard();var r=copy(receipt),e=copy(pending),a=canonical(r),b=canonical(e);
        if(verifyJournal(contract,r,e)!==true||canonical(r)!==a||canonical(e)!==b)throw Error('Original native weight journal changed/unavailable');guard();}
    function review(before,after,child,index,phase){
        var old=map(before),now=map(after),expected=copy(old),item=items[index],weight=expected[child.id];
        if(!same(before.passes[0].documents,after.passes[0].documents))throw Error('Native weight schema changed');
        function assign(row,key,target){one(row,key,null);row.relationships[key]={cardinality:'ToOne',destinations:[copy(target)],direct:copy(target)};}
        if(phase===0){
            if(old[child.id]||!same(Object.keys(now).filter(function(k){return !old[k];}),[child.id])||!now[child.id]||
                    now[child.id].entity!=='PlayPercentage'||!now[child.id].isValid)throw Error('Exactly one new live native PlayPercentage required');
            weight=copy(now[child.id]);one(weight,'owner',null);one(weight,'sound',null);
            if(!weight.properties.percentage||typeof weight.properties.percentage.value!=='number'||!isFinite(weight.properties.percentage.value))
                throw Error('Declared finite native percentage required');expected[child.id]=weight;
        }else{
            if(!weight||weight.entity!=='PlayPercentage'||!weight.isValid)throw Error('Original native weight missing');
            if(phase===1){
                assign(weight,'owner',triple(multi));var rel=expected[containerId].relationships.playPercentages;
                if(!rel||rel.cardinality!=='ToMany'||rel.destinations.some(function(t){return t.id===child.id;}))throw Error('Original unique native weight list required');
                ['destinations','direct'].forEach(function(k){rel[k].push(copy(child));if(!rel.ordered)rel[k].sort(function(a,b){return a.id<b.id?-1:a.id>b.id?1:0;});});
            }else if(phase===2){assign(weight,'sound',triple(item.sound));assign(expected[item.sound.id],'playPercentage',child);}
            else{var prop=weight.properties.percentage;if(!prop||typeof prop.value!=='number')throw Error('Original declared native percentage required');
                prop.value=item.percentage;prop.direct=item.percentage;}
        }
        if(!same(expected,now))throw Error('Unreviewed native weight change/redistribution/collateral');
        Object.keys(now[child.id].relationships).forEach(function(k){now[child.id].relationships[k].destinations.forEach(function(t){
            if(phase>=1&&k==='owner'&&t.id===containerId||phase>=2&&k==='sound'&&t.id===item.sound.id)return;
            throw Error('Unreviewed native weight external reference');});});
    }
    function inspect(){return copy({sequence:sequence,total_stages:items.length*4,steps_complete:sequence===items.length*4,failed:failed,
        attempted:attempted,records:records,created_records:weightIdentities.filter(function(identity){return !!identity;}).map(function(identity){return {id:identity.id,entity:identity.entity};}),
        factory_return_count:weights.length,unresolved_factory_returns:weights.length-weightIdentities.filter(function(identity){return !!identity;}).length,
        writes_may_have_applied:attempted,state_uncertain:attempted&&(failed||sequence!==items.length*4),
        native_qualified:false,authorization_verified:false,metadata_verified:false,release_authorized:false,write_hash:null});}
    function guarded(body){return function(){if(failed||busy){failed=true;throw Error('Native weights cannot reenter/continue');}
        busy=true;try{return body.apply(null,arguments);}catch(error){failed=true;rawErrors.push(error);
            try{if(error&&(typeof error==='object'||typeof error==='function'))error.nativeWeightObservation=inspect();}catch(second){rawErrors.push(second);}throw error;
        }finally{busy=false;}};}
    api={inspect:inspect,originalReturns:function(){return weights.slice();},rawErrors:rawErrors};
    api.prepareNext=guarded(function(){
        if(pending)throw Error('Unconsumed native weight intent');var current=capture();
        if((baseline&&!same(stable(current),stable(baseline)))||(!baseline&&initialPrefix&&!same(stable(current),stable(initialPrefix))))
            throw Error('Native weight prefix changed before preparation');
        if(!baseline){var rows=map(current),parent=rows[containerId],sounds=parent&&parent.relationships.sounds,percentages=parent&&parent.relationships.playPercentages;
            if(!sounds||!percentages||sounds.cardinality!=='ToMany'||percentages.cardinality!=='ToMany'||percentages.destinations.length||
                    !same(sounds.destinations,members.map(function(m){return triple(m.sound);})))throw Error('Complete original unweighted native member list required');
            items.forEach(function(item){one(rows[item.sound.id],'owner',triple(multi));one(rows[item.sound.id],'playPercentage',null);});}
        baseline=current;
        if(sequence===items.length*4){
            items.forEach(function(item,i){var w=weights[i];if(!same(triple(w.owner),triple(multi))||!same(triple(w.sound),triple(item.sound))||
                !same(triple(item.sound.playPercentage),triple(w))||w.percentage!==item.percentage)throw Error('Final native weight vector differs');});
            return {stage:'completed_held',state:{sequence:sequence,completed:true,failed:false}};
        }
        var index=Math.floor(sequence/4),phase=sequence%4,item=items[index];
        pending={initialization_sha256:contract.initialization_sha256,operation_id:operationId,sequence:sequence,entry_index:index,step:steps[phase],
            container_id:containerId,sound_id:item.sound.id,sound_ref:item.ref,weight_id:weights[index]?weights[index].id:null,percentage:item.percentage,
            parent_observed_receipt:copy(parentReceipt),before:copy(current)};
        return {stage:'awaiting_journal',entry:copy(pending),writes_performed:false};
    });
    api.acceptJournal=guarded(function(receipt){if(!pending||accepted)throw Error('Original unaccepted native weight intent required');verify(receipt);
        accepted=copy(receipt);return {accepted:true,writes_performed:false};});
    api.writePrepared=guarded(function(){
        if(!pending||!accepted||sequence>=items.length*4)throw Error('Original accepted native weight intent required');verify(accepted);
        var imminent=capture();if(!same(stable(imminent),stable(baseline)))throw Error('Native weight imminent CAS failed');
        var index=Math.floor(sequence/4),phase=sequence%4,item=items[index],weight=weights[index];
        if(phase>0){var row=map(imminent)[weight.id];if(!row||!same(triple(weight),{id:row.id,entity:'PlayPercentage',isValid:true})||
            !same(triple(lookup.call(project,weight.id)),triple(weight)))throw Error('Original native weight return absent from census');}
        verify(accepted);guard();attempted=true;
        if(phase===0){weight=create.call(project,'PlayPercentage');weights.push(weight);}
        else if(phase===1)weight.owner=multi;
        else if(phase===2)weight.sound=item.sound;
        else weight.percentage=item.percentage;
        var a=triple(weight),b=triple(weight);pins();if(!same(a,b)||!same(a,{id:a.id,entity:'PlayPercentage',isValid:true}))throw Error('Native weight return identity differs');
        if(phase===0)weightIdentities[index]=copy(a);
        else if(!same(a,weightIdentities[index]))throw Error('Original native weight identity drifted at setter');
        var after=capture();review(imminent,after,a,index,phase);
        var record={schema:1,kind:'native-weight-step-observation-v1',entry:copy(pending),accepted:copy(accepted),returned_identity:a,
            before:copy(baseline),after:copy(after),partial_captures:[copy(baseline),copy(imminent),copy(after)],
            created_records:phase===0?[{id:a.id,entity:'PlayPercentage'}]:[],writes_may_have_applied:true,state_uncertain:false,
            causal_creation_verified:false,authorization_verified:false,metadata_verified:false,native_qualified:false,release_authorized:false};
        records.push(record);baseline=after;pending=null;accepted=null;sequence++;return copy(record);
    });
    api.readCurrent=guarded(function(){if(sequence!==items.length*4||pending)throw Error('Every original native weight stage required');
        var current=capture();if(!same(stable(current),stable(baseline)))throw Error('Completed native weights changed');return current;});
    methods={};Object.keys(api).forEach(function(k){methods[k]=api[k];});guard();return api;
}
