"""Fixed two-pass physical ownership read, separate from Event/Metadata CAS.

Internal only. Even a complete five-class model census is not arbitrary external
consumer, setter, recovery or actual-Studio write qualification.
"""
from copy import deepcopy
import hashlib
import json
from pathlib import Path

from batchweaponiser.fmod.fmod_instance_limit import _guid, instance_limit_owner
from batchweaponiser.fmod.fmod_path_preservation import digest
from batchweaponiser.fmod.fmod_plan import is_plan_ref
from batchweaponiser.fmod.fmod_scalars import graph_core, _json

CLASSES=frozenset({'Event','Snapshot','MasterTrack','EventMixer','EventMixerMaster'})
LINKS={'Event':{'masterTrack':'MasterTrack','mixer':'EventMixer'},
    'Snapshot':{'masterTrack':'MasterTrack','mixer':'EventMixer'},
    'MasterTrack':{'event':('Event','Snapshot'),'mixerGroup':'EventMixerMaster'},
    'EventMixer':{'event':('Event','Snapshot'),'masterBus':'EventMixerMaster'},
    'EventMixerMaster':{'groupTrack':'MasterTrack','mixer':'EventMixer'}}


def _literal_identity(value):
    keys={'project_path','workspace_id','application_path','studio_version','version_tuple','build_number'}
    if (type(value) is not dict or set(value)!=keys or any(type(value[key]) is not str or not value[key]
            for key in ('project_path','application_path','studio_version'))
            or type(value['version_tuple']) is not list or len(value['version_tuple'])!=3
            or any(type(n) is not int or n<0 for n in value['version_tuple'])
            or type(value['build_number']) is not int or value['build_number']<0):
        raise ValueError('Literal complete physical-census runtime identity is mandatory')
    _guid(value['workspace_id']);return value


def normalize_instance_limit_census(payload,*,ref,reader_sha256,max_objects,expected_nonce=None):
    result=dict(complete=False,census_sha256=None,ownership_classes_complete=False,
        external_consumers_verified=False,native_qualified=False,write_authorized=False,
        observations=deepcopy(payload),problems=[],owner=None)
    try:
        if (type(max_objects) is not int or not 1<=max_objects<=10000 or type(ref) is not str
                or not is_plan_ref(ref) or not(ref.startswith('event:/') or ref.startswith('{'))):
            raise ValueError('Physical census requires an exact Event ref and bounded object count')
        if (type(payload) is not dict or type(payload.get('schema')) is not int or payload['schema']!=1
                or payload.get('complete') is not True or payload.get('truncated') is not False
                or payload.get('problems')!=[] or payload.get('handoff_verified') is not True
                or type(payload.get('coverage')) is not list
                or len(payload['coverage'])!=len(CLASSES) or set(payload['coverage'])!=CLASSES):
            raise ValueError('Physical census is incomplete, truncated or has unsupported coverage')
        nonce=payload.get('probe_nonce')
        if (type(nonce) is not str or len(nonce)!=32 or any(c not in '0123456789abcdef' for c in nonce)
                or expected_nonce is not None and expected_nonce!=nonce):
            raise ValueError('Physical census reply belongs to another or unknown read call')
        identity=_literal_identity(payload.get('identity'));observations=payload.get('identity_observations')
        if (type(payload.get('identity_checks')) is not int or payload['identity_checks']<1
                or type(observations) is not list or not 1<=len(observations)<=64
                or payload.get('last_identity')!=identity):
            raise ValueError('Physical census identity fence evidence is unreadable')
        for observed in observations:
            if (type(observed) is not dict or set(observed)!={'stage','identity'}
                    or type(observed['stage']) is not str or not observed['stage']
                    or _literal_identity(observed['identity'])!=identity):
                raise ValueError('Physical census identity changed during observation')
        if type(reader_sha256) is not str or len(reader_sha256)!=64 or any(c not in '0123456789abcdef' for c in reader_sha256):
            raise ValueError('Fixed physical reader identity is unreadable')
        if len(_json(payload).encode('ascii'))>4*1024**2:
            raise ValueError('Complete physical census exceeds supported serialized budget')
        passes=payload.get('passes')
        if type(passes) is not dict or set(passes)!={'first','second'} or passes['first']!=passes['second']:
            raise ValueError('Physical census complete passes disagree')
        census=passes['first']
        if type(census) is not dict or set(census)!={'nodes','counts','root'}:
            raise ValueError('Physical census pass shape is unreadable')
        rows=census['nodes'];root=census['root'];counts=census['counts']
        if (type(rows) is not list or not 1<=len(rows)<=max_objects or type(counts) is not dict
                or set(counts)!=CLASSES or any(type(n) is not int or n<0 for n in counts.values())
                or sum(counts.values())!=len(rows) or type(root) is not dict or set(root)!={'id','path'}):
            raise ValueError('Physical census lacks its full membership/count/root evidence')
        nodes={};edges=[]
        for row in rows:
            if type(row) is not dict or set(row)!={'id','entity','path','properties','relationships'}:
                raise ValueError('Physical census node shape is unreadable')
            identifier=_guid(row['id']);entity=row['entity']
            if (identifier in nodes or entity not in CLASSES or type(row['path']) is not str or not row['path']
                    or type(row['properties']) is not dict or type(row['relationships']) is not dict
                    or set(row['relationships'])!=set(LINKS[entity])):
                raise ValueError('Physical census has duplicate, untyped or incomplete nodes')
            if set(row['properties'])!=({'maxInstances','instanceStealing'} if entity=='EventMixerMaster' else set()):
                raise ValueError('Physical census property evidence differs from the fixed reader')
            if any(type(value) is not int or value<0 for value in row['properties'].values()):
                raise ValueError('Physical census contains an unreadable raw integer on an owner or peer')
            nodes[identifier]={key:deepcopy(row[key]) for key in ('id','entity','path','properties')}
            for key,target in row['relationships'].items():
                edges.append(dict(source=identifier,relationship=key,target=_guid(target)))
        if counts!={entity:sum(n['entity']==entity for n in nodes.values()) for entity in CLASSES}:
            raise ValueError('Physical census type counts disagree with complete membership')
        for edge in edges:
            expected=LINKS[nodes[edge['source']]['entity']][edge['relationship']]
            allowed=(expected,) if type(expected) is str else expected
            if nodes.get(edge['target'],{}).get('entity') not in allowed:
                raise ValueError('Physical census has dangling or differently typed endpoints')
        event=_guid(root['id']);node=nodes.get(event,{})
        if (node.get('entity')!='Event' or root['path']!=node.get('path')
                or (ref!=event and ref!=root['path'])):
            raise ValueError('Physical census root differs from the exact requested Event')
        track=node and next(e['target'] for e in edges if e['source']==event and e['relationship']=='masterTrack')
        mixer=next(e['target'] for e in edges if e['source']==track and e['relationship']=='mixerGroup')
        graph=dict(event=deepcopy(root),nodes=list(nodes.values()),edges=edges,found=True,complete=True,
            truncated=False,problems=[],graph_version=2)
        graph['graph_sha256']=hashlib.sha256(_json(graph_core(graph)).encode('ascii')).hexdigest()
        proof=instance_limit_owner(graph,event,mixer)
        # This graph contains only census fields; it MUST NOT replace the full
        # Event graph or be passed as expected_event_graph_sha256 for writes.
        result.update(complete=True,ownership_classes_complete=True,owner=proof,
            ownership_graph=graph,reader_sha256=reader_sha256)
        result['census_sha256']=digest(dict(schema=1,identity=payload['identity'],census=census,reader_sha256=reader_sha256))
    except Exception as exc:
        result.update(complete=False,census_sha256=None,ownership_classes_complete=False)
        result['problems']=list(payload.get('problems',[])) if type(payload) is dict and type(payload.get('problems')) is list else []
        result['problems'].append(str(exc))
    return result


def _identity(info):
    details=info.details or {}
    value=dict(project_path=info.project_path,workspace_id=details.get('workspace_id'),
        application_path=details.get('application_path'),studio_version=info.tool_version,
        version_tuple=list(info.version_tuple),build_number=details.get('build_number'))
    if (info.connected is not True or info.target!='fmod'
            or any(type(value[key]) is not str or not value[key] for key in ('project_path','application_path','studio_version'))
            or len(value['version_tuple'])!=3 or any(type(n) is not int or n<0 for n in value['version_tuple'])
            or type(value['build_number']) is not int or value['build_number']<0):
        raise ValueError('Known connected physical-census project/runtime identity is mandatory')
    value['workspace_id']=_guid(value['workspace_id']);return _literal_identity(value)


def _reader_source():
    return (Path(__file__).parent/'fmod_bridge/instance_limit_read.js').read_bytes()


def inspect_instance_limit_census(adapter,ref,*,max_objects=2000):
    if (type(max_objects) is not int or not 1<=max_objects<=10000 or type(ref) is not str
            or not is_plan_ref(ref) or not(ref.startswith('event:/') or ref.startswith('{'))):
        raise ValueError('Physical census requires an existing Event ref and integer bound1..10000')
    from batchweaponiser.fmod.fmod_fixed_physical_read import inspect_fixed_physical_read
    def script(source, ref, bound, nonce):
        return '(function(){'+source.decode('utf-8')+'return JSON.stringify(readEventInstanceLimitCensus('+json.dumps(ref)+','+str(bound)+','+json.dumps(nonce)+'));})()'
    return inspect_fixed_physical_read(adapter,ref=ref,bound=max_objects,source_reader=_reader_source,
        script_builder=script,normalizer=normalize_instance_limit_census,hash_key='census_sha256',
        complete_flags=('ownership_classes_complete',))
