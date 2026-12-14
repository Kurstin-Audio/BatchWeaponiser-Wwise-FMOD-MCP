"""Covered Event support delta review; original native creation authority separate.

Self-consistent census JSON is not an original SDK return, ownership or rollback
grant. Eight-class coverage cannot prove no additional implicit class exists.
"""
from copy import deepcopy
from pathlib import Path,PureWindowsPath
from batchweaponiser.fmod.fmod_audio_consumers import _guid
from batchweaponiser.fmod.fmod_scalars import _json
from batchweaponiser.fmod.fmod_source_sync import _hash

COVERAGE=frozenset({'Event','Timeline','MasterTrack','EventMixer','EventMixerMaster','MixerInput','GroupTrack','EventMixerGroup'})
CONTAINER_COVERAGE=COVERAGE|{'MultiSound','PlayPercentage'}
PLAYLIST_COVERAGE=CONTAINER_COVERAGE|{'SingleSound','AudioFile'}


def _covered(payload,*,container=False,playlist=False):
    if container and playlist:raise ValueError('Exactly one fixed coverage profile required')
    coverage=PLAYLIST_COVERAGE if playlist else CONTAINER_COVERAGE if container else COVERAGE
    if (type(payload) is not dict or type(payload.get('schema')) is not int or payload['schema'] not in ((4,) if playlist else (3,) if container else (1,2))
            or payload.get('complete') is not True or payload.get('problems')!=[]
            or type(payload.get('coverage')) is not list or len(payload['coverage'])!=len(coverage)
            or set(payload['coverage'])!=coverage
            or any(payload.get(flag) is not False for flag in ('writes_performed','causal_creation_verified',
                'whole_project_census_verified','native_authoring_qualified'))):
        raise ValueError('Exact complete covered support evidence required; no authority adoption')
    passes=payload.get('passes');identities=payload.get('identity_observations')
    if (type(passes) is not list or len(passes)!=2 or _json(passes[0])!=_json(passes[1])
            or type(identities) is not list or not identities
            or any(_json(identity)!=_json(identities[0]) for identity in identities)):
        raise ValueError('Stable repeated original support/runtime evidence required')
    identity=identities[0]
    if (set(identity)!={'project','workspace','application','version'}
            or any(type(identity.get(key)) is not str or not identity[key] for key in ('project','workspace','application'))
            or _guid(identity['workspace'])!=identity['workspace'].lower()
            or type(identity.get('version')) is not list or len(identity['version'])!=4
            or any(type(number) is not int or number<0 for number in identity['version'])):
        raise ValueError('Literal complete original runtime identity required')
    if (not any(path.is_absolute() for path in (Path(identity['project']),PureWindowsPath(identity['project'])))
            or not identity['project'].lower().endswith('.fspro')
            or not any(path.is_absolute() for path in (Path(identity['application']),PureWindowsPath(identity['application'])))):
        raise ValueError('Literal absolute saved project/application paths required')
    current=passes[0]
    if (type(current) is not dict or set(current)!={'documents','objects'}
            or type(current['documents']) is not dict or set(current['documents'])!=coverage
            or any(type(text) is not str or not text for text in current['documents'].values())
            or type(current['objects']) is not list or len(current['objects'])>10000):
        raise ValueError('Complete covered schema/object census required')
    records={}
    for row in current['objects']:
        expected_keys={'id','entity','isValid','relationships'}|({'properties'} if payload['schema'] in (2,3,4) else set())
        if (type(row) is not dict or set(row)!=expected_keys
                or _guid(row['id'])!=row['id'] or row['id'] in records or row['entity'] not in coverage
                or type(row['isValid']) is not bool or type(row['relationships']) is not dict):
            raise ValueError('Covered support identity is duplicate or malformed')
        if payload['schema'] in (2,3,4):
            import math
            if type(row['properties']) is not dict:raise ValueError('Complete covered property map required')
            def literal(value):
                return value is None or type(value) in (str,bool,int) or type(value) is float and math.isfinite(value) and not (value==0 and math.copysign(1,value)<0)
            for key,prop in row['properties'].items():
                if (type(key) is not str or not key or type(prop) is not dict
                        or set(prop)!={'value','direct','data_type','default_value'} or not all(literal(v) for v in prop.values())
                        or _json(prop['value'])!=_json(prop['direct'])):raise ValueError('Covered property value/type/default/direct is unknown')
        for relation in row['relationships'].values():
            if type(relation) is not dict:raise ValueError('Covered relationship is malformed')
            cardinality=relation.get('cardinality')
            keys={'cardinality','destinations','direct'}|({'ordered'} if cardinality=='ToMany' else set())
            if (cardinality not in {'ToOne','ToMany'} or set(relation)!=keys
                    or type(relation.get('destinations')) is not list):raise ValueError('Unknown covered relationship shape')
            values=relation['destinations']
            for destination in values:
                if (type(destination) is not dict or set(destination)!={'id','entity','isValid'}
                        or _guid(destination['id'])!=destination['id'] or type(destination['entity']) is not str
                        or not destination['entity'] or type(destination['isValid']) is not bool):
                    raise ValueError('Covered destination identity is malformed')
            if cardinality=='ToOne':
                expected=values[0] if len(values)==1 else None
                if len(values)>1 or _json(relation['direct'])!=_json(expected):raise ValueError('Covered ToOne direct mismatch')
            elif type(relation['ordered']) is not bool or _json(relation['direct'])!=_json(values):
                raise ValueError('Covered ToMany ordering/direct mismatch')
        records[row['id']]=row
    return identity,current['documents'],records


def review_event_support_birth(before,after,returned_id):
    """Review an exact six-object support delta, never assign native ownership."""
    report=dict(schema=1,covered_birth_delta_verified=False,created_records=[],
        covered_property_values_verified=before.get('schema')==2 and after.get('schema')==2,
        observations=deepcopy(dict(before=before,after=after,returned_id=returned_id)),
        causal_creation_verified=False,whole_project_census_verified=False,
        authorization_verified=False,rollback_authorized=False,native_authoring_qualified=False)
    try:
        original,documents,old=_covered(before);current,current_documents,new=_covered(after)
        if before['schema']!=after['schema'] or _json(original)!=_json(current) or documents!=current_documents:
            raise ValueError('Original runtime/schema changed across create observations')
        if _guid(returned_id)!=returned_id or returned_id in old:
            raise ValueError('Original SDK return must be canonical and absent from complete prior covered census')
        for identifier,row in old.items():
            if identifier not in new or _json(row)!=_json(new[identifier]):
                raise ValueError('Existing covered support object changed or disappeared')
        root=new.get(returned_id)
        if root is None or root['entity']!='Event' or root['isValid'] is not True:
            raise ValueError('Returned Event is missing, invalid or wrong type')
        def one(source,key,entity):
            relation=source['relationships'].get(key)
            if not relation or relation['cardinality']!='ToOne' or len(relation['destinations'])!=1:
                raise ValueError('Required exact support ToOne missing: '+key)
            destination=relation['destinations'][0];row=new.get(destination['id'])
            if (row is None or row['entity']!=entity or row['isValid'] is not True
                    or destination!={k:row[k] for k in ('id','entity','isValid')}):
                raise ValueError('Required support destination disagrees with complete covered census: '+key)
            return row
        timeline=one(root,'timeline','Timeline');track=one(root,'masterTrack','MasterTrack')
        mixer=one(root,'mixer','EventMixer');input_node=one(root,'mixerInput','MixerInput')
        master=one(track,'mixerGroup','EventMixerMaster')
        if one(mixer,'masterBus','EventMixerMaster')['id']!=master['id']:
            raise ValueError('EventMixer and MasterTrack disagree about master bus')
        for row in (timeline,track,mixer,input_node):
            if one(row,'event','Event')['id']!=returned_id:raise ValueError('Support object has another Event owner')
        if one(master,'groupTrack','MasterTrack')['id']!=track['id'] or one(master,'mixer','EventMixer')['id']!=mixer['id']:
            raise ValueError('Master bus reciprocal ownership differs')
        selected=[root,timeline,track,mixer,master,input_node];ids=[row['id'] for row in selected]
        if len(set(ids))!=6 or set(new)-set(old)!=set(ids):
            raise ValueError('Covered creation includes extra/missing/reused support identities')
        report.update(covered_birth_delta_verified=True,
            created_records=[{k:row[k] for k in ('id','entity')} for row in selected])
        report['review_sha256']=_hash(report);return report
    except Exception as error:
        report['error']=dict(type=type(error).__name__,message=str(error))
        error.event_support_birth_report=report;raise


def review_event_track_birth(before,after,event_id,track_id,mixer_id,name):
    """Independent covered Track delta, not native ownership or write permission."""
    original,docs,old=_covered(before);current,nowdocs,new=_covered(after)
    if before['schema']!=2 or after['schema']!=2 or docs!=nowdocs or _json(original)!=_json(current):
        raise ValueError('Original stable property-aware Track evidence required')
    ids=(event_id,track_id,mixer_id)
    if len(set(ids))!=3 or any(_guid(value)!=value for value in ids) or set(new)-set(old)!={track_id,mixer_id}:
        raise ValueError('Exact original Event and two new Track support identities required')
    root=old.get(event_id);track=new.get(track_id);mixer=new.get(mixer_id)
    if (not root or root['entity']!='Event' or not root['isValid'] or not track or track['entity']!='GroupTrack'
            or not track['isValid'] or not mixer or mixer['entity']!='EventMixerGroup' or not mixer['isValid']
            or type(name) is not str or not name):raise ValueError('Exact live Track/mixer/root/name required')
    for identifier,row in old.items():
        expected=deepcopy(row)
        if identifier==event_id:
            relation=expected['relationships'].get('groupTracks')
            if not relation or relation['cardinality']!='ToMany':raise ValueError('Original Event groupTracks required')
            literal={key:track[key] for key in ('id','entity','isValid')}
            relation['destinations'].append(literal);relation['direct'].append(deepcopy(literal))
            if not relation['ordered']:
                relation['destinations'].sort(key=lambda row:row['id']);relation['direct'].sort(key=lambda row:row['id'])
        if _json(new.get(identifier))!=_json(expected):raise ValueError('Unreviewed existing Track prefix collateral')
    def one(row,key,destination):
        relation=row['relationships'].get(key)
        literal={field:destination[field] for field in ('id','entity','isValid')}
        if not relation or relation['cardinality']!='ToOne' or relation['destinations']!=[literal] or relation['direct']!=literal:
            raise ValueError('Original Track reciprocal relationship differs: '+key)
    one(track,'event',new[event_id]);one(track,'mixerGroup',mixer);one(mixer,'groupTrack',track)
    prop=mixer['properties'].get('name')
    if not prop or prop['value']!=name or prop['direct']!=name:raise ValueError('Original implicit mixer name differs')
    return dict(schema=1,covered_track_delta_verified=True,created_records=[{'id':track_id,'entity':'GroupTrack'},
        {'id':mixer_id,'entity':'EventMixerGroup'}],causal_ownership_verified=False,native_qualified=False,release_authorized=False)
