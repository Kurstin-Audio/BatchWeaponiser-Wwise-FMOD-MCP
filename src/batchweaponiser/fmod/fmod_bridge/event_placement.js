/* Private new-root placement, no existing-object migration or public export. */
var originalEventPlacements=[];
function requireOriginalEventPlacement(api,studio,contract){
    var row=originalEventPlacements.filter(function(value){return value.api===api;})[0];
    if(!row||row.studio!==studio||row.contract!==contract)throw Error('Original completed placement required');
    Object.keys(row.methods).forEach(function(key){if(api[key]!==row.methods[key])throw Error('Original placement method replaced');});
    row.guard();var state=row.inspect();if(!state.completed||state.failed)throw Error('Original completed held placement required');
    return row.root;
}
function createEventPlacement(studio,contract,birth,requireAuthority,verifyJournal){
    if(typeof requireOriginalEventBirthSdkHost!=='function'||typeof requireAuthority!=='function'||typeof verifyJournal!=='function')
        throw Error('Original birth and fixed owning placement guards required');
    var root=requireOriginalEventBirthSdkHost(birth,studio,contract),project=studio.project,lookup=project.lookup;
    var operation=contract.creation_plan.operations.filter(function(op){return 'op:'+op.id===contract.event_ref;})[0];
    var data=operation.data,parent=lookup.call(project,data.parent_folder),grant=contract.creation_scope;
    if(!parent||['EventFolder','MasterEventFolder'].indexOf(parent.entity)<0||parent.isValid!==true||typeof parent.getItem!=='function'||
            !grant||!Array.isArray(grant.create_under)||!grant.create_under.some(function(row){return row.ref===data.parent_folder&&
                Array.isArray(row.types)&&row.types.indexOf('Event')>=0;})||!Array.isArray(grant.deletions)||grant.deletions.length)
        throw Error('Exact independently authorized original Event parent required');
    if(typeof data.name!=='string'||!data.name.trim()||data.name!==data.name.trim()||/[\\/\x00-\x1f]/.test(data.name))throw Error('Exact safe Event name required');
    if(root.folder!==null)throw Error('Birth Event has a pre-existing/default parent; no implicit migration');
    var originalText=JSON.stringify(contract),getItem=parent.getItem,parentId=parent.id,rootId=root.id,originalName=root.name;
    if(typeof originalName!=='string')throw Error('Original born Event name unavailable');
    var sequence=0,pending=null,receipt=null,receiptText=null,failed=false,done=false,attempted=false,rawErrors=[],records=[];
    function items(){
        var source=parent.items;if(!source||typeof source.length!=='number'||source.length>10000||source.length<0||Math.floor(source.length)!==source.length)
            throw Error('Complete original folder membership unavailable');
        var result=[],seen=Object.create(null);
        for(var i=0;i<source.length;i++){var item=source[i];if(!item||typeof item.id!=='string'||seen[item.id]||item.isValid!==true||
                typeof item.name!=='string'||lookup.call(project,item.id)!==item)throw Error('Original folder member unreadable/replaced');
            seen[item.id]=true;result.push({raw:item,id:item.id,name:item.name});}return result;
    }
    var parentReads=[],destinationPins=Object.create(null),lastParent=null,lastDestinations=null,lastParentText=null,
        freezeLiteral=Object.freeze,isFrozenLiteral=Object.isFrozen;
    function freezeOwnedRecord(value){
        if(value===null||typeof value!=='object')return true;
        var complete=true;
        Object.keys(value).forEach(function(key){if(!freezeOwnedRecord(value[key]))complete=false;});
        freezeLiteral(value);return complete&&isFrozenLiteral(value);
    }
    function retainParentCapture(capture){
        // DATA sharing only AFTER every original SDK read/lookup/declaration
        // comparison completed. Never reuse a successful read or authority.
        // On engines without immutable-data support, retain the original full
        // unshared history. Raw SDK objects are NEVER passed to freeze.
        if(typeof freezeLiteral!=='function'||typeof isFrozenLiteral!=='function')return capture.record;
        var text=JSON.stringify(capture.record),held=capture.raw_destinations;
        if(lastParent!==null&&text===lastParentText&&held.length===lastDestinations.length&&
                held.every(function(value,index){return value===lastDestinations[index];})){
            capture.record=lastParent;capture.raw_destinations=lastDestinations;
        }else if(freezeOwnedRecord(capture.record)){
            freezeLiteral(held);
            if(isFrozenLiteral(held)){lastParent=capture.record;lastDestinations=held;lastParentText=text;}
        }
        return capture.record;
    }
    function keys(map){
        if(!map||typeof map!=='object'||Array.isArray(map))throw Error('Complete parent SDK map unavailable');
        var result=[];for(var key in map)if(['parent','dump','toString'].indexOf(key)<0)result.push(key);
        if(result.length>1000)throw Error('Parent field bound exceeded');return result.sort();
    }
    function scalar(value){
        if(value===null||typeof value==='string'||typeof value==='boolean')return value;
        if(typeof value==='number'&&isFinite(value)&&!(value===0&&1/value===-Infinity))return value;
        throw Error('Unknown parent property value; cannot prove preservation');
    }
    function destinations(values,held){
        if(!values||typeof values==='string'||typeof values.length!=='number'||values.length<0||values.length>10000||Math.floor(values.length)!==values.length)
            throw Error('Complete parent destinations unavailable');
        var rows=[],seen=Object.create(null);
        for(var i=0;i<values.length;i++){var object=values[i];held.push(object);
            if(!object||typeof object.id!=='string'||typeof object.entity!=='string'||typeof object.isValid!=='boolean'||seen[object.id]||
                    lookup.call(project,object.id)!==object)throw Error('Parent destination duplicated/replaced');
            if(destinationPins[object.id]&&destinationPins[object.id]!==object)throw Error('Original parent destination wrapper changed');
            destinationPins[object.id]=object;
            seen[object.id]=true;rows.push({id:object.id,entity:object.entity,isValid:object.isValid});}return rows;
    }
    function readParent(){
        var record={properties:Object.create(null),relationships:Object.create(null)},held=[],capture={record:record,raw_destinations:held};
        parentReads.push(capture);
        var props=keys(parent.properties),rels=keys(parent.relationships);
        props.forEach(function(key){var property=parent.properties[key];
            if(!property||property.name!==key)throw Error('Parent property declaration unreadable');
            var value=scalar(property.value),direct=scalar(parent[key]);record.properties[key]=value;
            if(value!==direct)throw Error('Parent direct/property value differs');});
        rels.forEach(function(key){var relation=parent.relationships[key],row={};record.relationships[key]=row;
            if(!relation||(relation.cardinality!=='ToOne'&&relation.cardinality!=='ToMany')||typeof relation.isOrdered!=='boolean')throw Error('Unknown parent relation');
            row.cardinality=relation.cardinality;row.ordered=relation.isOrdered;row.destinations=destinations(relation.destinations,held);
            if(row.cardinality==='ToOne'){
                var direct=parent[key];row.direct=direct===null?null:destinations([direct],held)[0];
                if(row.destinations.length>1||(row.destinations.length?JSON.stringify(row.destinations[0])!==JSON.stringify(row.direct):row.direct!==null))
                    throw Error('Parent direct/ToOne differs');
            }else{row.direct=destinations(parent[key],held);
                if(!row.ordered){function order(a,b){return a.id<b.id?-1:a.id>b.id?1:0;}row.destinations.sort(order);row.direct.sort(order);}
                if(JSON.stringify(row.destinations)!==JSON.stringify(row.direct))throw Error('Parent direct/ToMany differs');}
        });
        if(JSON.stringify(props)!==JSON.stringify(keys(parent.properties))||JSON.stringify(rels)!==JSON.stringify(keys(parent.relationships)))
            throw Error('Parent field declarations changed during read');
        return retainParentCapture(capture);
    }
    var before=items(),parentBefore=readParent();
    if(!parentBefore.relationships.items||parentBefore.relationships.items.cardinality!=='ToMany')throw Error('Exact typed parent items required');
    if(JSON.stringify(parentBefore)!==JSON.stringify(readParent()))throw Error('Parent baseline unstable');
    function guard(){
        if(JSON.stringify(contract)!==originalText||studio.project!==project||project.lookup!==lookup)throw Error('Original placement contract/SDK changed');
        if(requireAuthority(contract)!==true)throw Error('Original placement authority unavailable');
        if(requireOriginalEventBirthSdkHost(birth,studio,contract)!==root||root.id!==rootId||root.entity!=='Event'||root.isValid!==true||
                lookup.call(project,rootId)!==root||parent.id!==parentId||parent.isValid!==true||parent.getItem!==getItem||
                lookup.call(project,data.parent_folder)!==parent||lookup.call(project,parentId)!==parent||JSON.stringify(contract)!==originalText)
            throw Error('Original placement root/parent replaced');
        var current=items(),expected=before.slice();if(sequence===2)expected.push({raw:root,id:rootId,name:data.name});
        if(current.length!==expected.length||current.some(function(row,i){return row.raw!==expected[i].raw||row.id!==expected[i].id||row.name!==expected[i].name;}))
            throw Error('Original parent membership/order/name changed');
        if(current.some(function(row){return row.raw!==root&&row.name.toLowerCase()===data.name.toLowerCase();}))throw Error('Requested name is occupied');
        if(root.name!==(sequence===0?originalName:data.name)||root.folder!==(sequence===2?parent:null))throw Error('Original root placement changed');
        var found=getItem.call(parent,data.name);if(sequence===2?found!==root:found!==undefined&&found!==null)throw Error('Original folder name lookup changed');
        var expectedParent=JSON.parse(JSON.stringify(parentBefore)),itemRelation=expectedParent.relationships.items;
        if(sequence===2){var literal={id:rootId,entity:'Event',isValid:true};itemRelation.destinations.push(literal);itemRelation.direct.push(literal);
            if(!itemRelation.ordered){function order(a,b){return a.id<b.id?-1:a.id>b.id?1:0;}itemRelation.destinations.sort(order);itemRelation.direct.sort(order);}}
        if(JSON.stringify(readParent())!==JSON.stringify(expectedParent))throw Error('Unreviewed parent property/relationship collateral');
        return true;
    }
    function run(fn){return function(){if(failed||done)throw Error('Placement cannot replay or continue');
        try{return fn.apply(null,arguments);}catch(error){failed=true;rawErrors.push(error);throw error;}};}
    var api={rawErrors:rawErrors,records:records,parentReads:parentReads,inspect:function(){return {sequence:sequence,failed:failed,completed:done,
        writes_may_have_applied:attempted,state_uncertain:attempted&&!done,native_qualified:false,release_authorized:false};}};
    api.prepareNext=run(function(){guard();if(pending)throw Error('Original placement field already prepared');
        if(sequence===2){done=true;return {completed:true};}
        pending={initialization_sha256:contract.initialization_sha256,operation_id:operation.id,event_id:rootId,parent_id:parentId,parent_ref:data.parent_folder,
            sequence:sequence,field:sequence===0?'name':'folder',before:sequence===0?root.name:null,after:sequence===0?data.name:parentId};
        records.push(JSON.parse(JSON.stringify(pending)));return JSON.parse(JSON.stringify(pending));});
    api.acceptJournal=run(function(value){guard();if(!pending||receipt)throw Error('Original unaccepted placement journal required');
        if(verifyJournal(contract,value,JSON.parse(JSON.stringify(pending)))!==true)throw Error('Original durable placement journal unavailable');
        guard();receiptText=JSON.stringify(value);receipt=JSON.parse(receiptText);return {accepted:true,writes_performed:false};});
    api.writePrepared=run(function(){guard();if(!pending||!receipt)throw Error('Original placement receipt required');
        if(JSON.stringify(receipt)!==receiptText||verifyJournal(contract,JSON.parse(receiptText),JSON.parse(JSON.stringify(pending)))!==true)
            throw Error('Original placement receipt changed');guard();
        var originalEntry=JSON.parse(JSON.stringify(pending));
        attempted=true;if(sequence===0)root.name=data.name;else root.folder=parent;
        sequence++;pending=null;receipt=null;receiptText=null;guard();
        return {field_observed:true,sequence:sequence,entry:originalEntry,
            observed:{event_id:rootId,name:root.name,parent_id:root.folder===null?null:root.folder.id},
            parent_before:JSON.parse(JSON.stringify(parentBefore)),parent_after:JSON.parse(JSON.stringify(parentReads[parentReads.length-1].record))};});
    guard();claimOriginalEventPlacement(birth,api);
    var methods={};['prepareNext','acceptJournal','writePrepared','inspect'].forEach(function(key){methods[key]=api[key];});
    originalEventPlacements.push({api:api,studio:studio,contract:contract,root:root,guard:guard,inspect:api.inspect,methods:methods});
    return api;
}
