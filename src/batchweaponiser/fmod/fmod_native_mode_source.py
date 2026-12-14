"""Independent complete-graph/native19 source binding, NOT write permission."""
import hashlib
from batchweaponiser.fmod.fmod_native_support_observation import _copy,_json,validate_native_support_observation
from batchweaponiser.fmod.fmod_native_event_birth_intent import _stable_view
from batchweaponiser.fmod.fmod_native_birth_contract import native_event_preflight_digest,validate_native_birth_contract
from batchweaponiser.fmod.fmod_playlist_modes import new_playlist_mode_source_digest,mode_node,MODE_FIELDS
from batchweaponiser.fmod.fmod_scalars import require_complete_graph,scalar_equal


def native_mode_source_request(roles):
    source=roles['source_evidence']
    if (type(source) is not dict or type(source.get('schema')) is not int or source['schema']!=1
            or source.get('kind')!='new_playlist_mode_source' or source.get('source_only') is not True
            or source.get('execution_performed') is not False or source.get('authorization_included') is not False):
        raise ValueError('Original read-only mode source schema required')
    if new_playlist_mode_source_digest(source)!=source['source_sha256']:
        raise ValueError('Original complete playlist mode source digest required')
    core=require_complete_graph(source['original_graph'])
    if source['reviewed']['expected_source_graph_sha256']!=source['original_graph']['graph_sha256']:
        raise ValueError('Original reviewed mode source graph hash differs')
    nodes={node['id']:node for node in core['nodes']};reviewed=source['reviewed']
    refs=(reviewed['source_event'],reviewed['source_container']);bindings=source.get('source_bindings')
    if type(bindings) is not dict or set(bindings)!=set(refs):raise ValueError('Both original mode source identity bindings required')
    for ref in refs:
        row=bindings[ref];node=nodes[ref]
        if (type(row) is not dict or set(row)!={'id','entity','path','isValid'} or row['isValid'] is not True
                or any(row[k]!=node[k] for k in ('id','entity','path'))):
            raise ValueError('Original source identity binding differs from complete graph')
    if any(core['event'].get(k)!=nodes[reviewed['source_event']][k] for k in ('id','entity','path')):
        raise ValueError('Original mode source Event summary differs from its node')
    return dict(nodes=sorted([{key:node[key] for key in ('id','entity','path')} for node in core['nodes']],key=lambda row:row['id']))


def review_native_mode_source(roles,observed):
    original=_copy(roles);data=_copy(observed);request=native_mode_source_request(original)
    birth=validate_native_birth_contract(original.get('native_birth'),original)
    if birth['profile']!='native_playlist':raise ValueError('Native19 source preflight required')
    fields={'schema','kind','before','path_passes','after','phase','active_pass','active_id','complete','writes_performed',
        'authorization_verified','native_qualified','write_hash'}
    if (type(data) is not dict or set(data)!=fields or type(data['schema']) is not int or data['schema']!=1
            or data['kind']!='native-playlist-mode-source-observation-v1' or data['complete'] is not True
            or data['phase']!='complete' or data['active_pass'] is not None or data['active_id'] is not None
            or any(data[k] is not False for k in ('writes_performed','authorization_verified','native_qualified'))
            or data['write_hash'] is not None or type(data['path_passes']) is not list or len(data['path_passes'])!=2):
        raise ValueError('Exact complete read-only native mode source observation required')
    for frame in (data['before'],data['after']):
        validate_native_support_observation(frame,expected_identity=birth['runtime_identity'],profile='native_playlist')
    if (_json(_stable_view(data['before']))!=_json(_stable_view(data['after']))
            or native_event_preflight_digest(data['before'],expected_identity=birth['runtime_identity'],profile='native_playlist')!=birth['before_sha256']):
        raise ValueError('Native mode source differs from original complete preflight')
    for paths in data['path_passes']:
        if type(paths) is not list or len(paths)!=len(request['nodes']):raise ValueError('Both complete native source path passes required')
        for row,wanted in zip(paths,request['nodes']):
            if (type(row) is not dict or set(row)!=set(wanted)|{'method_available'} or type(row['method_available']) is not bool
                    or any(row[k]!=v for k,v in wanted.items()) or not row['method_available'] and row['path']!=row['id']):
                raise ValueError('Native source path/identity differs from complete original graph')
    if data['path_passes'][0]!=data['path_passes'][1]:raise ValueError('Native source path method availability drifted')
    source=original['source_evidence'];reviewed=source['reviewed']
    source_rows=_review_source_projection(original,data['before']['passes'][0]['objects'])
    result=dict(schema=1,kind='native_playlist_mode_source_binding_v1',source_sha256=source['source_sha256'],
        preflight_sha256=birth['before_sha256'],source_event=reviewed['source_event'],source_container=reviewed['source_container'],
        source_values=_copy(reviewed['source_values']),paths=_copy(data['path_passes'][0]),
        native_source_rows=source_rows,write_hash=None,
        authorization_verified=False,metadata_verified=False,native_qualified=False,public_execution_qualified=False)
    result['source_binding_sha256']=hashlib.sha256(_json(result).encode()).hexdigest()
    if _json(_copy(roles))!=_json(original) or _json(_copy(observed))!=_json(data):
        raise ValueError('Native mode source changed during independent verification')
    return result


def _review_source_projection(roles,objects):
    """Pure complete-graph mathematics; no schema conversion or SDK ownership."""
    source=roles['source_evidence'];reviewed=source['reviewed'];core=require_complete_graph(source['original_graph'])
    mode_node(source['original_graph'],reviewed['source_event'],reviewed['source_container'],reviewed['source_values'])
    rows={row['id']:row for row in objects};ids={node['id'] for node in core['nodes']}
    links={(edge['source'],edge['relationship'],edge['target']) for edge in core['edges']}
    source_rows=[]
    for node in core['nodes']:
        row=rows.get(node['id'])
        if row is None or row['entity']!=node['entity'] or row['isValid'] is not True:
            raise ValueError('Original mode source graph has an absent/invalid/uncovered native object')
        properties=node.get('properties')
        if type(properties) is not dict:raise ValueError('Complete mode source property map required')
        for key,value in properties.items():
            prop=row['properties'].get(key)
            if prop is None or not scalar_equal(prop['value'],value):
                raise ValueError('Original source graph/native property differs: '+key)
        if node['entity']=='MultiSound':
            relation=row['relationships'].get('sounds')
            if (relation is None or relation['cardinality']!='ToMany' or relation.get('ordered') is not True
                    or [ref['id'] for ref in relation['direct']]!=node['playlist_sound_ids']):
                raise ValueError('Original native source playlist order differs')
        for edge in (edge for edge in core['edges'] if edge['source']==node['id']):
            relation=row['relationships'].get(edge['relationship'])
            if relation is None or sum(ref['id']==edge['target'] for ref in relation['destinations'])!=1:
                raise ValueError('Original source graph/native relationship differs')
        for key,relation in row['relationships'].items():
            if any(ref['id'] in ids and (row['id'],key,ref['id']) not in links for ref in relation['destinations']):
                raise ValueError('Native source contains an undeclared internal graph edge')
        source_rows.append(_copy(row))
    target=rows[reviewed['source_container']]
    for field in MODE_FIELDS:
        prop=target['properties'].get(field)
        if prop is None or type(prop['value']) is not int or prop['value']!=reviewed['source_values'][field]:
            raise ValueError('Both exact observed native source mode integers required')
    return sorted(source_rows,key=lambda row:row['id'])
