"""Fixed read-only observation for old bridges with a restricted hello.

This observes data descriptors only. It is not a substitute for the new bridge's
handshake, and never proves installation/uninstallation or grants Apply access.
"""
from batchweaponiser.fmod.fmod_core import FmodProtocolError


BRIDGE_RUNTIME_READ_JS = r'''(function(g){
    function data(o,k){
        var d=Object.getOwnPropertyDescriptor(o,k);
        if(!d || !Object.prototype.hasOwnProperty.call(d,"value"))
            throw new Error("Bridge field is missing or is an accessor: "+k);
        return d.value;
    }
    var b=data(g,"__fmodMcpBridge_v1");
    if(!b || typeof b!=="object") throw new Error("Bridge is not an observed data object");
    var version=data(b,"VERSION"),schema=data(b,"API_SCHEMA"),source=data(b,"SOURCE_FILE"),session=data(b,"_session");
    if(typeof version!=="string" || typeof schema!=="number" ||
       (source!==null && typeof source!=="string")) throw new Error("Invalid bridge identity fields");
    var open=null,plan=null;
    if(session===null) open=false;
    else if(typeof session==="object") {
        open=true; plan=data(session,"planId");
        if(typeof plan!=="string" || !plan) throw new Error("Invalid open session identity");
    } else throw new Error("Unknown bridge session state");
    return JSON.stringify({bridgeVersion:version,apiSchema:schema,sourceFile:source,
        sessionOpen:open,openPlanId:plan,observationOnly:true});
})(this)'''


def read_bridge_runtime(adapter):
    with adapter.client.local_read_session():
        before = adapter._read_identity(include_bridge=False)
        version = before.get('version') or {}
        parts = tuple(version.get(key) for key in ('productVersion', 'majorVersion', 'minorVersion'))
        if (any(type(part) is not int for part in parts) or not (2, 3, 14) <= parts < (2, 4, 0)
                or not before.get('filePath') or not before.get('workspaceId')):
            raise FmodProtocolError('Restricted bridge observation requires a known saved 2.03.14+ project.')
        observed = adapter.client.evaluate(BRIDGE_RUNTIME_READ_JS, kind='read').json()
        after = adapter._read_identity(include_bridge=False)
        if before != after:
            raise FmodProtocolError('Studio identity changed during bridge runtime observation.')
        if observed != adapter.client.evaluate(BRIDGE_RUNTIME_READ_JS, kind='read').json():
            raise FmodProtocolError('Bridge runtime changed between read-only observations.')
        if (type(observed) is not dict or observed.get('observationOnly') is not True
                or not {'bridgeVersion','apiSchema','sourceFile','sessionOpen','openPlanId','observationOnly'} <= set(observed)
                or type(observed.get('bridgeVersion')) is not str or not observed['bridgeVersion']
                or type(observed.get('apiSchema')) is not int or observed['apiSchema'] <= 0
                or type(observed.get('sessionOpen')) is not bool
                or (observed.get('sourceFile') is not None and type(observed['sourceFile']) is not str)
                or (observed['sessionOpen'] and (type(observed.get('openPlanId')) is not str or not observed['openPlanId']))
                or (not observed['sessionOpen'] and observed.get('openPlanId') is not None)):
            raise FmodProtocolError('Invalid read-only bridge runtime observation.')
        observed['runtimeIdentity'] = {'project_file': before['filePath'], 'workspace_id': before['workspaceId'],
            'studio_version': version.get('text'), 'version_tuple': list(parts)}
    return observed
