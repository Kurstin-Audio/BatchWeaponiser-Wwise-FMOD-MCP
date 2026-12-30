"""Private physical scalar contract, not public Token admission or authority.

Join the COMPLETE Event graph with the separate five-class census. Neither may
substitute for the other. The fixed runtime still needs trusted host guards,
durable reporting/Metadata and the public pipeline before native qualification.
"""
from copy import deepcopy
import hashlib
from pathlib import Path

from batchweaponiser.fmod.fmod_instance_limit import (validate_instance_limit_graph, require_instance_limit_scope,
    project_instance_limit)
from batchweaponiser.fmod.fmod_instance_limit_census import normalize_instance_limit_census, _literal_identity, _reader_source
from batchweaponiser.fmod.fmod_path_preservation import digest
from batchweaponiser.fmod.fmod_scalars import graph_core


def build_instance_limit_contract(data, scope, graph, census):
    try:
        owner=validate_instance_limit_graph(graph,data)
        require_instance_limit_scope(data,scope)
        if type(census) is not dict:
            raise ValueError('Physical transaction requires its separate complete census')
        raw=census.get('observations')
        checked=normalize_instance_limit_census(raw,ref=data['event'],
            reader_sha256=census.get('reader_sha256'),max_objects=10000)
        if not checked['complete'] or checked['census_sha256']!=census.get('census_sha256'):
            raise ValueError('Physical transaction census content/hash differs from complete evidence')
        if checked['reader_sha256']!=hashlib.sha256(_reader_source()).hexdigest():
            raise ValueError('Physical transaction census came from a different fixed reader source')
        physical=checked['owner']
        if owner!=physical:
            raise ValueError('Physical transaction full Event graph and census owners/values disagree')
        core=graph_core(graph);rows={row['id']:row for row in core['nodes']}
        records={row['id']:row for row in raw['passes']['first']['nodes']}
        selected=[owner[key] for key in ('event','master_track','event_mixer','mixer')]
        for identifier in selected:
            a,b=rows[identifier],records[identifier]
            if a['entity']!=b['entity'] or a['path']!=b['path']:
                raise ValueError('Physical transaction graph/census physical identities disagree')
            for field,value in b['properties'].items():
                if type(a['properties'].get(field)) is not int or a['properties'][field]!=value:
                    raise ValueError('Physical transaction graph/census physical fields disagree')
            for field,target in b['relationships'].items():
                actual=[edge['target'] for edge in core['edges']
                    if (edge['source'],edge['relationship'])==(identifier,field)]
                if actual!=[target]:
                    raise ValueError('Physical transaction graph/census reciprocal links disagree')
        identity=deepcopy(_literal_identity(raw['identity']))
        before_census=deepcopy(raw['passes']['first']);after_census=deepcopy(before_census)
        next(row for row in after_census['nodes'] if row['id']==data['mixer'])['properties']['maxInstances']=data['value']
        contract=dict(schema=1,request=deepcopy(data),authorization_scope=deepcopy(scope),
            project_identity=identity,reader_sha256=checked['reader_sha256'],
            before=dict(graph=core,census=before_census),
            expected_after=dict(graph=graph_core(project_instance_limit(graph,data)),census=after_census),
            owner=deepcopy(owner),before_event_graph_sha256=graph['graph_sha256'],
            runtime_sha256=hashlib.sha256((Path(__file__).parent/'fmod_bridge/instance_limit_runtime.js').read_bytes()).hexdigest(),
            after_event_graph_sha256=project_instance_limit(graph,data)['graph_sha256'],
            before_census_sha256=checked['census_sha256'],
            no_op=data['expected_current']==data['value'],external_consumers_verified=False,native_qualified=False)
        contract['contract_sha256']=digest(contract)
        return contract
    except Exception as exc:
        failure=ValueError(str(exc))
        failure.details=dict(phase='physical_instance_limit_contract',request=deepcopy(data),
            authorization_scope=deepcopy(scope),before_graph=deepcopy(graph),census=deepcopy(census),
            cause_type=type(exc).__name__,cause_details=deepcopy(getattr(exc,'details',None)))
        raise failure from exc


def build_instance_limit_state_contract(data,scope,state):
    """Strict full-sidecar binder for the future public host, still not a Token."""
    try:
        from batchweaponiser.fmod.fmod_instance_limit_graph import normalize_event_physical_state
        if type(state) is not dict:
            raise ValueError('Physical transaction requires its complete fixed Event state')
        checked=normalize_event_physical_state(state.get('observations'),ref=data['event'],
            reader_sha256=state.get('reader_sha256'),max_objects=10000)
        if not checked['complete'] or checked['physical_state_sha256']!=state.get('physical_state_sha256'):
            error=ValueError('Physical transaction full sidecar content/source/hash changed')
            error.details=dict(phase='physical_instance_limit_state_contract',state=deepcopy(state),
                rechecked_state=checked,request=deepcopy(data),authorization_scope=deepcopy(scope))
            raise error
        contract=build_instance_limit_contract(data,scope,checked['graph'],checked['census'])
        contract.pop('contract_sha256')
        contract.update(physical_state_sha256=checked['physical_state_sha256'],
            physical_reader_sha256=checked['reader_sha256'],physical_source_sha256=deepcopy(checked['source_sha256']),
            physical_preservation_sha256=checked['preservation_graph']['preservation_sha256'])
        contract['contract_sha256']=digest(contract)
        return contract
    except Exception as exc:
        error=ValueError(str(exc))
        error.details=dict(phase='physical_instance_limit_state_contract',state=deepcopy(state),
            request=deepcopy(data),authorization_scope=deepcopy(scope),cause_type=type(exc).__name__,
            cause_details=deepcopy(getattr(exc,'details',None)))
        raise error from exc
