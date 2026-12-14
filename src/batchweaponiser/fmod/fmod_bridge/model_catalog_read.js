/* Fixed readonly ROOT Model.document collector. No instance/authoring API.
 * Raw text is audit DATA, not a parsed/complete entity census or write grant.
 */
function readModelCatalog(expected) {
    "use strict";
    var project=null,workspace=null,model=null,documentMethod=null,original=null,total=0;
    var result={schema:1,mode:"model_catalog_document_v1",complete:false,truncated:false,problems:[],
        documents:[],identities:[],documents_read:0,instances_read:false,writes_performed:false,
        catalog_format_verified:false,object_census_complete:false,authoring_authorized:false,
        native_qualified:false,release_authorized:false,write_hash:null};
    function fail(message,budget){var error=Error(message);error.budget=budget===true;throw error;}
    function gate(){
        if(studio.project!==project||project.model!==model||model.document!==documentMethod)
            fail("Original model catalog project/API changed");
        // ManagedObject wrappers may differ by JS reference for the SAME live
        // GUID. Namespace/function API pins above are not ManagedObjects.
        var currentWorkspace=project.workspace;
        var version=studio.version,numbers=version&&[version.productVersion,version.majorVersion,version.minorVersion,version.buildNumber];
        if(!numbers||numbers.some(function(value){return typeof value!=="number"||!isFinite(value)||value<0||Math.floor(value)!==value;}))
            fail("Known Studio version/build required for model catalog");
        if(!currentWorkspace||currentWorkspace.isValid!==true||currentWorkspace.entity!=="Workspace"||typeof currentWorkspace.id!=="string"||
                currentWorkspace.id.toLowerCase()!==expected.workspace_id||project.filePath!==expected.project_path||
                numbers.slice(0,3).join(".")!==expected.studio_version)fail("Model catalog project/workspace/version differs");
        var identity={project_path:project.filePath,workspace_id:currentWorkspace.id.toLowerCase(),studio_version:expected.studio_version,build:numbers[3]};
        result.identities.push(identity);
        var serialized=JSON.stringify(identity);
        if(original!==null&&serialized!==original)fail("Model catalog identity/build changed");
        original=serialized;
    }
    function text(value){
        if(typeof value!=="string"||!value)fail("Complete primitive model catalog document required");
        // Preserve the full returned string BEFORE checking its resource budget.
        result.documents.push(value);result.documents_read++;
        total+=value.length;
        if(value.length>65536||total>524288)fail("Original model document text budget exceeded",true);
        for(var i=0;i<value.length;i++){
            var c=value.charCodeAt(i);
            if(c>=0xd800&&c<=0xdbff){var next=value.charCodeAt(++i);if(!(next>=0xdc00&&next<=0xdfff))fail("Unpaired model catalog surrogate");}
            else if(c>=0xdc00&&c<=0xdfff)fail("Unpaired model catalog surrogate");
        }
    }
    try{
        if(!expected||Object.keys(expected).sort().join(",")!=="project_path,studio_version,workspace_id"||
                typeof expected.project_path!=="string"||!expected.project_path||typeof expected.studio_version!=="string"||
                !/^\d+\.\d+\.\d+$/.test(expected.studio_version)||typeof expected.workspace_id!=="string"||
                !/^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/.test(expected.workspace_id))fail("Exact literal catalog identity required");
        project=studio.project;workspace=project.workspace;model=project.model;documentMethod=model.document;
        if(typeof documentMethod!=="function")fail("Documented root Model.document API unavailable");
        gate();
        for(var pass=0;pass<2;pass++){
            gate();text(documentMethod.call(model));gate();
        }
        if(result.documents[0]!==result.documents[1])fail("Root model catalog changed between reads");
        gate();result.complete=true;
    }catch(error){
        result.complete=false;result.truncated=!!error&&error.budget===true;
        result.problems.push(error&&typeof error.message==="string"?error.message:"Model catalog read failed");
    }
    return result;
}
