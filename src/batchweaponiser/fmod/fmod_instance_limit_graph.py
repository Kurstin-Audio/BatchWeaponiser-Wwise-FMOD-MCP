"""Private full physical Event sidecar, never reachability-as-permission."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path

from batchweaponiser.fmod.fmod_fixed_physical_read import inspect_fixed_physical_read
from batchweaponiser.fmod.fmod_instance_limit import instance_limit_owner, _guid
from batchweaponiser.fmod.fmod_instance_limit_census import normalize_instance_limit_census, _literal_identity
from batchweaponiser.fmod.fmod_path_preservation import normalize_preservation_graph, digest
from batchweaponiser.fmod.fmod_plan import is_plan_ref
from batchweaponiser.fmod.fmod_scalars import graph_core, _json

FILES=('path_preservation_read.js','instance_limit_read.js','instance_limit_graph_read.js')


def _sources():
    folder=Path(__file__).parent/'fmod_bridge'
    return {name:(folder/name).read_bytes() for name in FILES}


def _bundle_source():
    sources=_sources();hashes={name:hashlib.sha256(source).hexdigest() for name,source in sources.items()}
    header=('var FMOD_PHYSICAL_READER_SOURCES='+json.dumps(hashes,sort_keys=True,separators=(',',':'))+';\n').encode('utf-8')
    return header+b'\n'.join(sources.values())


def normalize_event_physical_state(payload,*,ref,reader_sha256,max_objects,expected_nonce=None):
    result=dict(complete=False,physical_state_sha256=None,graph_coverage_complete=False,
        ownership_classes_complete=False,external_consumers_verified=False,native_qualified=False,
        write_authorized=False,observations=deepcopy(payload),problems=[],graph=None,census=None)
    try:
        if (type(max_objects) is not int or not 1<=max_objects<=10000 or type(ref) is not str
                or not is_plan_ref(ref) or not(ref.startswith('event:/') or ref.startswith('{'))):
            raise ValueError('Physical Event state needs an exact ref and integer bound1..10000')
        if (type(payload) is not dict or type(payload.get('schema')) is not int or payload['schema']!=1
                or payload.get('complete') is not True or payload.get('truncated') is not False
                or payload.get('problems')!=[]):
            raise ValueError('Physical Event state is incomplete or truncated')
        if reader_sha256!=hashlib.sha256(_bundle_source()).hexdigest():
            raise ValueError('Physical Event state source bundle differs from packaged fixed readers')
        sources={name:hashlib.sha256(value).hexdigest() for name,value in _sources().items()}
        if payload.get('source_sha256')!=sources:
            raise ValueError('Physical Event state constituent source bytes differ')
        nonce=payload.get('probe_nonce')
        if (type(nonce) is not str or len(nonce)!=32 or any(c not in '0123456789abcdef' for c in nonce)
                or expected_nonce is not None and nonce!=expected_nonce):
            raise ValueError('Physical Event state belongs to an unrelated read call')
        identity=_literal_identity(payload.get('identity'))
        if len(_json(payload).encode('ascii'))>6*1024**2:
            raise ValueError('Physical Event state complete evidence exceeds supported budget')
        censuses=[]
        for field in ('census_before','census'):
            census=normalize_instance_limit_census(payload.get(field),ref=ref,
                reader_sha256=sources['instance_limit_read.js'],max_objects=max_objects,expected_nonce=nonce)
            if not census['complete'] or payload[field].get('identity')!=identity:
                raise ValueError('Physical Event state requires its complete original census: '+str(census['problems']))
            censuses.append(census)
        if censuses[0]['census_sha256']!=censuses[1]['census_sha256']:
            raise ValueError('Physical Event census changed around its full graph')
        root=censuses[1]['owner']['event'];normalized=[]
        for field in ('graph_before','graph_after'):
            view=payload.get(field)
            if type(view) is not dict or set(view)!={'graph','playlist_orders'}:
                raise ValueError('Physical full graph view/playlist ordering evidence is missing')
            raw=view['graph']
            if (type(raw) is not dict or type(raw.get('schema')) is not int or raw['schema']!=1
                    or type(raw.get('problems')) is not list or any(type(p) is not str for p in raw['problems'])
                    or raw.get('truncated') is not False or raw.get('project_path')!=identity['project_path']
                    or raw.get('workspace_id')!=identity['workspace_id']):
                raise ValueError('Physical reachable graph completeness/identity is unknown')
            graph=normalize_preservation_graph(raw,reader_sha256=sources['path_preservation_read.js'],expected_roots=[root])
            if not graph['reachable_complete'] or len(graph['nodes'])>max_objects:
                raise ValueError('Physical full graph is incomplete: '+str(graph['problems']))
            normalized.append((graph,view['playlist_orders']))
        if normalized[0]!=normalized[1]:
            raise ValueError('Complete physical full graph changed during census access')
        preservation,orders=normalized[1]
        if type(orders) is not dict:
            raise ValueError('Physical full graph playlist order map is unreadable')
        nodes=[];edges=[];multi=[]
        for raw in preservation['nodes']:
            _guid(raw['id'])
            node=dict(id=raw['id'],entity=raw['entity'],path=raw['path'] or raw['id'],
                properties=deepcopy(raw['properties']),declared_relationships=deepcopy(raw['relationships']))
            if type(raw['entity']) is not str or not raw['entity'] or raw['path']=='':
                raise ValueError('Physical full graph has nonliteral identity/path')
            if raw['entity']=='MultiSound':
                multi.append(raw['id']);node['playlist_sound_ids']=deepcopy(orders.get(raw['id']))
            nodes.append(node)
            for key,relation in raw['relationships'].items():
                edges.extend(dict(source=raw['id'],relationship=key,target=identifier) for identifier in relation['destinations'])
        if set(orders)!=set(multi):
            raise ValueError('Physical full graph playlist order coverage differs')
        physical_records={row['id']:row for row in payload['census']['passes']['first']['nodes']}
        for node in nodes:
            if node['entity'] not in {'Event','Snapshot','MasterTrack','EventMixer','EventMixerMaster'}:
                continue
            peer=physical_records.get(node['id'])
            if not peer or peer['entity']!=node['entity'] or peer['path']!=node['path']:
                raise ValueError('Observed physical peer identity differs between graph and complete census')
            for field,value in peer['properties'].items():
                if type(node['properties'].get(field)) is not int or node['properties'][field]!=value:
                    raise ValueError('Observed physical peer raw value differs between graph and census')
            for field,target in peer['relationships'].items():
                relation=node['declared_relationships'].get(field,{})
                if relation.get('cardinality')!='ToOne' or relation.get('destinations')!=[target]:
                    raise ValueError('Observed physical peer ownership differs between graph and census')
        node=next(row for row in nodes if row['id']==root)
        graph=dict(found=True,complete=True,truncated=False,problems=[],graph_version=2,
            event=dict(id=root,path=node['path']),nodes=nodes,edges=edges)
        graph['graph_sha256']=hashlib.sha256(_json(graph_core(graph)).encode('ascii')).hexdigest()
        physical=censuses[1]['owner']
        owner=instance_limit_owner(graph,root,physical['mixer'])
        if owner!=physical:
            raise ValueError('Physical complete Event graph and census owner/values disagree')
        # Keep declaration ordering/cardinality in the hashed node sidecar; bare
        # sorted edges cannot conserve empty/ordered relationship metadata.
        result.update(complete=True,graph_coverage_complete=True,ownership_classes_complete=True,
            graph=graph,census=censuses[1],preservation_graph=preservation,source_sha256=sources,
            reader_sha256=reader_sha256,project_identity=deepcopy(identity))
        result['physical_state_sha256']=digest(dict(schema=1,graph_sha256=graph['graph_sha256'],
            preservation_sha256=preservation['preservation_sha256'],census_sha256=censuses[1]['census_sha256'],
            identity=identity,reader_sha256=reader_sha256))
    except Exception as exc:
        result.update(complete=False,physical_state_sha256=None,graph_coverage_complete=False,
            ownership_classes_complete=False,graph=None,census=None)
        result['problems']=list(payload.get('problems',[])) if type(payload) is dict and type(payload.get('problems')) is list else []
        result['problems'].append(str(exc))
    return result


def inspect_event_physical_state(adapter,ref,*,max_objects=2000):
    if (type(max_objects) is not int or not 1<=max_objects<=10000 or type(ref) is not str
            or not is_plan_ref(ref) or not(ref.startswith('event:/') or ref.startswith('{'))):
        raise ValueError('Physical Event state needs an exact ref and integer bound1..10000')
    def script(source,ref,bound,nonce):
        return '(function(){'+source.decode('utf-8')+'return JSON.stringify(readEventPhysicalState('+json.dumps(ref)+','+str(bound)+','+json.dumps(nonce)+'));})()'
    return inspect_fixed_physical_read(adapter,ref=ref,bound=max_objects,source_reader=_bundle_source,
        script_builder=script,normalizer=normalize_event_physical_state,hash_key='physical_state_sha256',
        complete_flags=('graph_coverage_complete','ownership_classes_complete'))
