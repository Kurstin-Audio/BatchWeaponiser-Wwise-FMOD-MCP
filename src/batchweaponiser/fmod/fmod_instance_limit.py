"""Physical Event instance-cap contract; not a registered writer or permission.

The property belongs to an exact EventMixerMaster, not the Event or shared
bus:/ path. This pure component proves the observed reciprocal context only;
global/native census, actual fixed readers/setter/journal and Token wiring must
be qualified before public dispatch. No Event.maxVoices fallback/remapping.
"""
from copy import deepcopy
import hashlib
import re

from batchweaponiser.fmod.fmod_path_preservation import GUID
from batchweaponiser.fmod.fmod_scalars import require_complete_graph, graph_core, _json


def _guid(value):
    if type(value) is not str or not GUID.fullmatch(value) or value!=value.lower():
        raise ValueError('Instance limit requires exact canonical physical GUIDs, never bus paths')
    return value


def _raw_limit(value):
    # Supported restorable raw policy. 65 is observed native data; do not label
    # it as an infinity enum or pretend this discovers every SDK version/range.
    if type(value) is not int or not 1<=value<=65:
        raise ValueError('Instance limit needs an exposed restorable raw integer in 1..65')


def validate_instance_limit_request(data):
    required={'event','mixer','value','expected_current','expected_event_graph_sha256'}
    if type(data) is not dict or set(data)!=required:
        raise ValueError('Instance limit requires only exact Event/mixer/value/current/full graph hash')
    if _guid(data['event'])==_guid(data['mixer']):
        raise ValueError('Instance limit Event and physical mixer must be distinct')
    if type(data['value']) is not int or data['value'] not in (1, 2, 4):
        raise ValueError('Only explicit physical maxInstances values 1, 2 and 4 are supported')
    _raw_limit(data['expected_current'])
    if type(data['expected_event_graph_sha256']) is not str or not re.fullmatch('[0-9a-f]{64}',data['expected_event_graph_sha256']):
        raise ValueError('Instance limit requires the full original graph SHA256')


def instance_limit_owner(graph,event,mixer):
    """Prove each observed physical owner link, not global consumer absence."""
    event=_guid(event);mixer=_guid(mixer)
    if (type(graph) is not dict or type(graph.get('nodes')) is not list
            or any(type(row) is not dict or any(type(row.get(field)) is not str or not row[field]
                for field in ('id','entity','path')) for row in graph['nodes'])):
        raise ValueError('Instance limit physical graph identity evidence is unreadable')
    core=require_complete_graph(graph)
    nodes={_guid(row['id']):row for row in core['nodes']}
    edges=[(row['source'],row['relationship'],row['target']) for row in core['edges']]
    if len(edges)!=len(set(edges)) or core['event']['id']!=event:
        raise ValueError('Instance limit graph has duplicate links or a different Event root')
    def typed(identifier,entity):
        node=nodes.get(identifier)
        if not node or node['entity']!=entity:
            raise ValueError('Instance limit physical context requires exact '+entity)
        return node
    def one(identifier,relationship):
        values=[target for source,field,target in edges if (source,field)==(identifier,relationship)]
        if len(values)!=1:raise ValueError('Instance limit ownership missing or ambiguous: '+relationship)
        return values[0]
    root=typed(event,'Event');physical=typed(mixer,'EventMixerMaster')
    if root['path']!=core['event']['path']:
        raise ValueError('Instance limit Event path differs from its full graph')
    track=one(event,'masterTrack');typed(track,'MasterTrack')
    event_mixer=one(event,'mixer');typed(event_mixer,'EventMixer')
    if len({event,mixer,track,event_mixer})!=4 or any(actual!=expected for actual,expected in (
        (one(track,'event'),event),(one(track,'mixerGroup'),mixer),
        (one(mixer,'groupTrack'),track),(one(mixer,'mixer'),event_mixer),
        (one(event_mixer,'event'),event),(one(event_mixer,'masterBus'),mixer))):
        raise ValueError('Instance limit physical context is not uniquely reciprocal')
    for entity,wanted in (('MasterTrack',track),('EventMixer',event_mixer)):
        owners=[source for source,field,target in edges if field=='event' and target==event and nodes[source]['entity']==entity]
        if owners!=[wanted]:
            raise ValueError('Instance limit Event has another visible physical owner')
    # Another visible track/mixer/Event must not share any ownership slot. Audio
    # outputs/panner/effect links are not ownership and remain in full graph CAS.
    expected_inbound={
        (mixer,'mixerGroup'):[track],(mixer,'masterBus'):[event_mixer],
        (track,'masterTrack'):[event],(track,'groupTrack'):[mixer],
        (event_mixer,'mixer'):[event,mixer]}
    for (target,field),wanted in expected_inbound.items():
        actual=[source for source,relationship,destination in edges
            if (destination,relationship)==(target,field) and nodes[source]['entity'] in
                ('Event','Snapshot','MasterTrack','EventMixer','EventMixerMaster')]
        if sorted(actual)!=sorted(wanted):
            raise ValueError('Instance limit physical owner is shared or has contradictory inbound links')
    props=physical.get('properties',{})
    if 'maxInstances' not in props or 'instanceStealing' not in props:
        raise ValueError('Instance limit physical property/stealing evidence is not exposed')
    _raw_limit(props['maxInstances'])
    if type(props['instanceStealing']) is not int or not 0<=props['instanceStealing']<=2147483647:
        raise ValueError('Instance limit stealing raw value is unreadable; it must remain unchanged')
    for field in ('maxInstances','instanceStealing'):
        if field in physical and (type(physical[field]) is not int or physical[field]!=props[field]):
            raise ValueError('Instance limit physical field and graph mirror disagree')
    return dict(event=event,mixer=mixer,master_track=track,event_mixer=event_mixer,
        current=props['maxInstances'],instance_stealing_raw=props['instanceStealing'],
        observed_owner_verified=True,external_consumers_verified=False,native_qualified=False)


def validate_instance_limit_graph(graph,data):
    validate_instance_limit_request(data)
    proof=instance_limit_owner(graph,data['event'],data['mixer'])
    if graph['graph_sha256']!=data['expected_event_graph_sha256'] or proof['current']!=data['expected_current']:
        raise ValueError('Instance limit original graph or physical current value changed')
    return proof


def require_instance_limit_scope(data,scope):
    """Private proof, not a substitute for whole-plan scope normalization."""
    validate_instance_limit_request(data)
    if type(scope) is not dict or scope.get('deletions')!=[] or type(scope.get('existing_objects')) is not list:
        raise ValueError('Instance limit needs independent existing-object scope with empty deletions')
    entries={}
    for row in scope['existing_objects']:
        if (type(row) is not dict or set(row)!={'ref','allowed_fields'} or
                type(row['ref']) is not str or not row['ref'] or row['ref'] in entries):
            raise ValueError('Instance limit scope has ambiguous entries')
        if (type(row['allowed_fields']) is not list or any(type(field) is not str for field in row['allowed_fields'])
                or len(set(row['allowed_fields']))!=len(row['allowed_fields'])):
            raise ValueError('Instance limit scope field list is unreadable')
        entries[row['ref']]=row['allowed_fields']
    if data['event'] not in entries or 'maxInstances' not in entries.get(data['mixer'],[]):
        raise ValueError('Instance limit requires the exact Event and physical maxInstances field grant')


def project_instance_limit(graph,data):
    validate_instance_limit_graph(graph,data);after=deepcopy(graph)
    node=next(row for row in after['nodes'] if row['id']==data['mixer'])
    node['properties']['maxInstances']=data['value']
    if 'maxInstances' in node:node['maxInstances']=data['value']
    after['graph_sha256']=hashlib.sha256(_json(graph_core(after)).encode('ascii')).hexdigest()
    return after


def verify_instance_limit_delta(before,after,data):
    expected=None
    try:
        expected=project_instance_limit(before,data)
        instance_limit_owner(after,data['event'],data['mixer'])
        if require_complete_graph(after)!=require_complete_graph(expected) or after['graph_sha256']!=expected['graph_sha256']:
            raise ValueError('Instance limit changed unreviewed physical/context/stealing fields')
    except Exception as exc:
        error=ValueError(str(exc))
        error.details=dict(phase='physical_instance_limit_delta',before_graph=deepcopy(before),
            expected_graph=expected,after_graph=deepcopy(after),cause_type=type(exc).__name__,
            cause_details=deepcopy(getattr(exc,'details',None)))
        raise error from exc
    return dict(physical_delta_verified=True,changed=data['expected_current']!=data['value'],
        native_qualified=False,external_consumers_verified=False)
