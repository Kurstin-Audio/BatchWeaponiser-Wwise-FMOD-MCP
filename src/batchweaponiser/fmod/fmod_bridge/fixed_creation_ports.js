/* Fixed private composition, not a public Bridge command or Python authority.
 * Every child is the original repository SDK host with its own provenance and
 * durable-receipt checks. No XML writer, arbitrary dispatch or rollback here.
 */
var createFixedPlaylistCreationPorts=(function(birthFactory,placementFactory,trackFactory,containerFactory,
        memberFactory,weightFactory,modeFactory){
    return function(studio,contract,requireAuthority,verifyReceipt){
        if(typeof requireAuthority!=='function'||typeof verifyReceipt!=='function')
            throw Error('Original owning creation authority and receipt verifier required');
        function encode(value){
            var work=0;
            function visit(v,stack,depth){
                if(++work>16000000||depth>64)throw Error('Original creation contract bound exceeded');
                if(v===null||typeof v==='string'||typeof v==='boolean')return;
                if(typeof v==='number'){if(!isFinite(v)||(v===0&&1/v===-Infinity))throw Error('Invalid creation number');return;}
                if(typeof v!=='object'||stack.indexOf(v)>=0)throw Error('Complete literal creation contract required');
                if(typeof Object.getOwnPropertySymbols==='function'&&Object.getOwnPropertySymbols(v).length)
                    throw Error('Symbol creation contract field');
                var names=Object.getOwnPropertyNames(v),proto=v;
                while(proto!==null){if(Object.getOwnPropertyDescriptor(proto,'toJSON'))throw Error('Creation serializer hook refused');
                    proto=Object.getPrototypeOf(proto);}
                if(Array.isArray(v)){if(names.length!==v.length+1)throw Error('Sparse/extra creation array');names=[];
                    for(var i=0;i<v.length;i++)names.push(String(i));}
                stack.push(v);names.forEach(function(key){var d=Object.getOwnPropertyDescriptor(v,key);
                    if(!d||!d.enumerable||!Object.prototype.hasOwnProperty.call(d,'value'))throw Error('Hidden/accessor creation field');
                    visit(d.value,stack,depth+1);});stack.pop();
            }
            visit(value,[],0);return JSON.stringify(value);
        }
        var text=encode(contract),project=studio&&studio.project,failed=false,busy=false,errors=[],cursor=0,
            birth=null,placement=null,track=null,container=null,member=null,weight=null,mode=null,memberIndex=0,birthContract=null;
        function pins(){
            if(createEventBirthSdkHost!==birthFactory||createEventPlacement!==placementFactory||
                    createNewTrackBirth!==trackFactory||createNewMultiSoundBirth!==containerFactory||
                    createNewPlaylistSound!==memberFactory||createNewPlaylistWeights!==weightFactory||
                    createWeightedModeRpcHost!==modeFactory||!project||studio.project!==project||encode(contract)!==text)
                throw Error('Original fixed creation factories/project/contract changed');
        }
        pins();
        var plan=contract.creation_plan,operations=plan&&plan.operations,enabled=[],ids=Object.create(null);
        if(contract.kind!=='planned_new_playlist_mode_roles'||!Array.isArray(operations)||!contract.target_roles||
                !contract.creation_scope||!Array.isArray(contract.creation_scope.deletions)||contract.creation_scope.deletions.length)
            throw Error('Exact original new-only creation contract required');
        operations.forEach(function(op){
            if(!op||typeof op.id!=='string'||!/^[A-Za-z0-9_.-]{1,128}$/.test(op.id)||ids[op.id]||typeof op.enabled!=='boolean')
                throw Error('Unique exact creation operation identities required');
            ids[op.id]=true;if(op.enabled)enabled.push(op);
        });
        if(enabled.length<5||enabled.length>504||enabled[0].type!=='create_event'||'op:'+enabled[0].id!==contract.event_ref||
                enabled[1].type!=='create_timeline_track'||'op:'+enabled[1].id!==contract.target_roles.track||
                enabled[2].type!=='add_timeline_multi_instrument'||'op:'+enabled[2].id!==contract.container_ref||
                enabled[enabled.length-1].type!=='initialize_playlist_weights')
            throw Error('Complete ordered weighted creation prefix required before birth');
        var members=enabled.slice(3,-1),weightOperation=enabled[enabled.length-1];
        if(!members.length||members.length>500||members.some(function(op){return op.type!=='add_playlist_single_sound';}))
            throw Error('Exact ordered original playlist members required before birth');
        function authority(bound){
            try{
                if(failed||bound!==contract||studio.project!==project)throw Error('Original live creation authority required');
                if(requireAuthority(bound)!==true||failed||bound!==contract||studio.project!==project)
                    throw Error('Original creation authority refused or changed');
                return true;
            }catch(error){failed=true;errors.push(error);throw error;}
        }
        function verifier(stage){return function(bound,receipt,value){
            authority(bound);var accepted=verifyReceipt(stage,bound,receipt,value);authority(bound);return accepted===true;
        };}
        function originalBirthBinding(bound){
            // The pinned original birth factory privately parses a complete
            // copy and checks BOTH live copies before/after every callback.
            // Bind that one original copy, not any caller's successful JSON.
            // This is data identity only; authority is still called each time.
            if(birthContract===null){if(encode(bound)!==text)throw Error('Original private birth contract differs');birthContract=bound;}
            else if(bound!==birthContract)throw Error('Original private birth contract identity changed');
        }
        function run(body){
            if(failed||busy){failed=true;throw Error('Fixed creation cannot reenter or continue after failure');}
            busy=true;
            try{pins();authority(contract);pins();var value=body();authority(contract);pins();return value;}
            catch(error){failed=true;errors.push(error);throw error;}
            finally{busy=false;}
        }
        // Raw children keep their original method identities. Their own
        // completion/claim checks, not cursor values, authorize the next host.
        return {
            eventBirth:function(){return run(function(){if(cursor!==0)throw Error('Birth factory already opened/out of order');
                birth=birthFactory(studio,contract,function(bound){originalBirthBinding(bound);return authority(contract);},
                    function(bound,receipt,value){originalBirthBinding(bound);return verifier('birth')(contract,receipt,value);});
                cursor=1;return birth;});},
            eventPlacement:function(){return run(function(){if(cursor!==1)throw Error('Original birth must precede placement');
                placement=placementFactory(studio,contract,birth,authority,verifier('placement'));cursor=2;return placement;});},
            track:function(){return run(function(){if(cursor!==2)throw Error('Original placement must precede Track');
                track=trackFactory(studio,contract,placement,authority,verifier('track'));cursor=3;return track;});},
            container:function(){return run(function(){if(cursor!==3)throw Error('Original Track must precede container');
                container=containerFactory(studio,contract,track,authority,verifier('container'));cursor=4;return container;});},
            member:function(operationId){return run(function(){
                if(cursor!==4||memberIndex>=members.length||operationId!==members[memberIndex].id)
                    throw Error('Exact next original member operation required');
                member=memberFactory(studio,contract,member||container,operationId,authority,verifier('member:'+operationId));
                memberIndex++;return member;});},
            weights:function(operationId){return run(function(){
                if(cursor!==4||memberIndex!==members.length||operationId!==weightOperation.id)
                    throw Error('All original members must precede exact weights');
                weight=weightFactory(studio,contract,member,operationId,authority,verifier('weights:'+operationId));cursor=5;return weight;});},
            mode:function(opening){return run(function(){if(cursor!==5)throw Error('Original completed weights must precede mode');
                mode=modeFactory(studio,opening,contract,weight,function(value,bound){return authority(bound);});cursor=6;return mode;});},
            rawErrors:errors
        };
    };
})(createEventBirthSdkHost,createEventPlacement,createNewTrackBirth,createNewMultiSoundBirth,
    createNewPlaylistSound,createNewPlaylistWeights,createWeightedModeRpcHost);
