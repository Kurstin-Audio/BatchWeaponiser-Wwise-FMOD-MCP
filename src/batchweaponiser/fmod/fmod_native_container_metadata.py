"""Write-free physical preflight for the exact native container append sites."""
from batchweaponiser.fmod.fmod_audio_consumers import _guid
from batchweaponiser.fmod.fmod_native_birth_contract import validate_native_container_contract
from batchweaponiser.fmod.fmod_native_creation_metadata import _members,_span
from batchweaponiser.fmod.fmod_event_placement_metadata import _fields
from batchweaponiser.fmod.fmod_instance_limit_metadata import _leaf
from batchweaponiser.fmod.fmod_metadata_semantics import _inventory


def prepare_native_container_metadata(before,roles,*,event_id,track_id,timeline_id):
    validate_native_container_contract(roles.get('native_container'),roles)
    ids=(event_id,track_id,timeline_id)
    if len(set(ids))!=3 or any(type(v) is not str or _guid(v)!=v for v in ids):
        raise ValueError('Exact distinct native container parent identities required')
    inventory=_inventory(before)
    if inventory['problems']:raise ValueError('Complete native container physical preflight required')
    rows={}
    for identifier,entity in zip(ids,('Event','GroupTrack','Timeline')):
        row=inventory['objects'].get(identifier)
        if not row or row['class']!=entity:raise ValueError('Native container original serialized parent missing')
        rows[identifier]=row
    for identifier,field,target in ((event_id,'timeline',timeline_id),(track_id,'event',event_id),(timeline_id,'event',event_id)):
        node,value=_leaf(rows[identifier],field,'relationship')
        if value!=target or node['children'][0]['tail'] is not None:raise ValueError('Native container physical parent relationship differs')
    if track_id not in _members(rows[event_id],'groupTracks'):raise ValueError('Original native Event does not contain Track')
    sites=[]
    for identifier in (track_id,timeline_id):
        row=rows[identifier];raw=before[row['file']];span=_span(raw,identifier)
        fields=[r for r in _fields(raw,identifier) if r['key']=='relationship:modules']
        if (len(fields)>1 or raw[span['start']:span['end']].rstrip().endswith(b'/>')
                or fields and raw[fields[0]['start']:fields[0]['end']].rstrip().endswith(b'/>')):
            raise ValueError('Unique non-self-closing native container append boundary required')
        sites.append(dict(id=identifier,entity=row['class'],field='modules',file=row['file'],
            original_destinations=_members(row,'modules')))
    return dict(schema=1,kind='native_container_physical_requirements_v1',sites=sites,
        executable=False,authorization_verified=False,native_qualified=False)
