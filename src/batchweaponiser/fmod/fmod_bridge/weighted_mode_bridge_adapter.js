/* Private lexical Bridge adapter, not an exported command or session grant.
 * Loaded only by fixed repository composition; raw causal creator stays owner.
 */
function createFixedWeightedModeBridgeAdapter(contract,requireAuthority,verifyReceipt){
    if(typeof requireAuthority!=='function'||typeof verifyReceipt!=='function'||
            typeof readEventGraph!=='function'||typeof scalarGraphCore!=='function')
        throw Error('Fixed Bridge graph reader and original authority/verifier required');
    var serialized=scalarCanonical(contract),source=contract.source_evidence,
        identity=source&&source.project_identity,sourceEvent=source&&source.reviewed&&source.reviewed.source_event,
        expectedCore=scalarGraphCore(source.original_graph,true),failed=false,reads=[];
    function guard(){
        if(failed)throw Error('Failed original weighted Bridge graph adapter cannot continue');
        function pins(){
            var live=literalPlanIdentity();
            if(scalarCanonical(contract)!==serialized||live.projectFile!==identity.project_path||
                    live.workspaceId.toLowerCase()!==identity.workspace_id||String(studio.version.toString())!==identity.studio_version)
                throw Error('Original weighted Bridge project/contract changed');
        }
        try{pins();if(requireAuthority(contract)!==true)throw Error('Original weighted Bridge authority unavailable');pins();return true;}
        catch(error){failed=true;throw error;}
    }
    guard();modeCopyNode(expectedCore,source.reviewed.source_event,source.reviewed.source_container,source.reviewed.source_values);
    return {
        requireAuthority:guard,
        sourceCore:function(graph){guard();var value=scalarGraphCore(graph,true);
            if(scalarCanonical(value)!==scalarCanonical(expectedCore)){failed=true;throw Error('Original reviewed weighted source graph changed');}return value;},
        readEventCore:function(ref){
            var record={ref:ref,first:null,second:null,complete:false};reads.push(record);
            try{
                guard();if(typeof ref!=='string'||!/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/.test(ref))
                    throw Error('Weighted mode graph reads require exact canonical Event GUIDs');
                record.first=readEventGraph(ref,10000);var first=scalarGraphCore(record.first,false);guard();
                record.second=readEventGraph(ref,10000);var second=scalarGraphCore(record.second,false);
                if(scalarCanonical(first)!==scalarCanonical(second))throw Error('Complete weighted Event graph changed during authority');
                if(ref===sourceEvent&&scalarCanonical(second)!==scalarCanonical(expectedCore))throw Error('Original weighted source Event graph changed');
                record.complete=true;return second;
            }catch(error){failed=true;error.detail={original_detail:error.detail===undefined?null:error.detail,
                weighted_bridge_reads:reads,release_authorized:false,native_qualified:false};throw error;}
        },
        verifyJournal:function(bound,receipt,entry){guard();if(bound!==contract)throw Error('Original weighted receipt contract required');
            var accepted=verifyReceipt('journal',bound,receipt,entry);guard();return accepted===true;},
        verifyReportReceipt:function(bound,binding,receipt){guard();if(bound!==contract)throw Error('Original weighted report contract required');
            var accepted=verifyReceipt('report',bound,receipt,binding);guard();return accepted===true;}
    };
}
