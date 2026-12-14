"""Independent native mode DATA increments, not raw ownership or permission."""
from copy import deepcopy
from batchweaponiser.fmod.fmod_native_support_observation import _copy,_json,validate_native_support_observation
from batchweaponiser.fmod.fmod_native_mode_contract import validate_native_mode_contract
from batchweaponiser.fmod.fmod_native_mode_source import _review_source_projection
from batchweaponiser.fmod.fmod_native_event_birth_intent import _stable_view
from batchweaponiser.fmod.fmod_playlist_modes import MODE_FIELDS


def _review_source_observation(source,roles,expected_identity,paths):
    if (type(source) is not dict or set(source)!={'schema','kind','before','path_passes','after','phase','active_pass','active_id',
            'complete','writes_performed','authorization_verified','native_qualified','write_hash'}
            or type(source['schema']) is not int or source['schema']!=1 or source['kind']!='native-playlist-mode-source-observation-v1'
            or source['phase']!='complete' or source['active_pass'] is not None or source['active_id'] is not None
            or source['complete'] is not True or source['write_hash'] is not None
            or any(source[k] is not False for k in ('writes_performed','authorization_verified','native_qualified'))
            or source['path_passes']!=[paths,paths]):
        raise ValueError('Complete current original native source observation required')
    for frame in (source['before'],source['after']):
        validate_native_support_observation(frame,expected_identity=expected_identity,profile='native_playlist')
        _review_source_projection(roles,frame['passes'][0]['objects'])
    if _json(_stable_view(source['before']))!=_json(_stable_view(source['after'])):
        raise ValueError('Native source changed during a mode capture')
    return source['after']


def _review_target_roles(rows,ids):
    if (type(ids) is not dict or set(ids)!={'event_id','track_id','timeline_id','container_id'}
            or any(type(value) is not str for value in ids.values()) or len(set(ids.values()))!=4):
        raise ValueError('Distinct original native mode target roles required')
    for key,entity in (('event_id','Event'),('track_id','GroupTrack'),('timeline_id','Timeline'),('container_id','MultiSound')):
        row=rows.get(ids[key])
        if row is None or row['entity']!=entity or row['isValid'] is not True:raise ValueError('Original native mode role absent or invalid')
    def links(identifier,field):
        relation=rows[identifier]['relationships'].get(field)
        return [] if relation is None else [row['id'] for row in relation['destinations']]
    event,track,timeline,container=(ids[k] for k in ('event_id','track_id','timeline_id','container_id'))
    if (links(container,'audioTrack')!=[track] or links(container,'parameter')!=[timeline]
            or links(container,'owner') or links(container,'scattererOwner')
            or links(track,'event')!=[event] or links(timeline,'event')!=[event]
            or links(event,'timeline')!=[timeline] or links(event,'groupTracks').count(track)!=1
            or links(track,'modules').count(container)!=1 or links(timeline,'modules').count(container)!=1):
        raise ValueError('Original native mode target placement differs from exact Event/Track/Timeline roles')


def _receipt_reference(receipt):
    def digest(value):return type(value) is str and len(value)==64 and all(c in '0123456789abcdef' for c in value)
    physical=(type(receipt) is dict and set(receipt) in ({'path','sha256'},{'path','sha256','format'})
        and type(receipt.get('path')) is str and bool(receipt['path'])
        and ('format' not in receipt or receipt['format']=='physical_complete_json_v1'))
    canonical=(type(receipt) is dict and set(receipt)=={'format','context_sha256','sequence','sha256'}
        and receipt['format']=='physical_canonical_receipts_v2_candidate' and digest(receipt['context_sha256'])
        and type(receipt['sequence']) is int and 0<=receipt['sequence']<=9007199254740991)
    if not (physical or canonical) or not digest(receipt['sha256']):
        raise ValueError('Original native mode parent receipt reference required')


def review_native_mode_intent(entry,*,roles,owned,parent_receipt,previous,expected_identity):
    """Independent full write-BEFORE gate, not an SDK/receipt authority cache."""
    intent=_copy(entry);ids=_copy(owned);prior=_copy(previous);parent=_copy(parent_receipt)
    spec=validate_native_mode_contract(roles.get('native_mode'),roles)
    if _json(expected_identity)!=_json(roles['native_birth']['runtime_identity']):
        raise ValueError('Independent original native mode runtime identity required')
    _receipt_reference(parent)
    if (type(intent) is not dict or set(intent)!={'initialization_sha256','sequence','field','before_value','written','owned',
            'parent_observed_receipt','before','source_observation'}
            or intent['initialization_sha256']!=roles['initialization_sha256'] or type(intent['sequence']) is not int
            or not 0<=intent['sequence']<2 or intent['field']!=MODE_FIELDS[intent['sequence']]
            or type(intent['before_value']) is not int or not 0<=intent['before_value']<=2147483647
            or type(intent['written']) is not int or intent['written']!=spec['source_binding']['source_values'][intent['field']]
            or intent['before_value']==intent['written'] or _json(intent['owned'])!=_json(ids)
            or _json(intent['parent_observed_receipt'])!=_json(parent)):
        raise ValueError('Exact original changed-field native mode intent required BEFORE authoring')
    validate_native_support_observation(prior,expected_identity=expected_identity,profile='native_playlist')
    frame=_review_source_observation(intent['source_observation'],roles,expected_identity,spec['source_binding']['paths'])
    if (_json(frame)!=_json(intent['before']) or _json(_stable_view(frame))!=_json(_stable_view(prior))):
        raise ValueError('Original native mode intent source/ordered CAS differs BEFORE authoring')
    rows={row['id']:row for row in frame['passes'][0]['objects']}
    _review_target_roles(rows,ids)
    if set(ids.values()) & {row['id'] for row in spec['source_binding']['native_source_rows']}:
        raise ValueError('Native mode source cannot be the creation target')
    prop=rows[ids['container_id']]['properties'].get(intent['field'])
    if (type(prop) is not dict or type(prop.get('value')) is not int or prop['value']!=intent['before_value']
            or type(prop.get('direct')) is not int or prop['direct']!=intent['before_value']):
        raise ValueError('Original native mode value differs BEFORE authoring')
    for field in MODE_FIELDS[:intent['sequence']]:
        earlier=rows[ids['container_id']]['properties'].get(field);desired=spec['source_binding']['source_values'][field]
        if (type(earlier) is not dict or type(earlier.get('value')) is not int or earlier['value']!=desired
                or type(earlier.get('direct')) is not int or earlier['direct']!=desired):
            raise ValueError('Earlier native mode field is not satisfied BEFORE authoring')
    if (_json(_copy(entry))!=_json(intent) or _json(_copy(owned))!=_json(ids)
            or _json(_copy(previous))!=_json(prior) or _json(_copy(parent_receipt))!=_json(parent)):
        raise ValueError('Native mode intent inputs changed during independent review')
    return dict(kind='native-playlist-mode-intent-data-v1',sequence=intent['sequence'],field=intent['field'],
        native_mode_intent_verified=True,write_hash=None,authorization_verified=False,metadata_verified=False,
        native_qualified=False,release_authorized=False)


def review_native_mode_step(observed,entry,receipt,*,roles,owned,expected_identity):
    spec=validate_native_mode_contract(roles.get('native_mode'),roles);data=_copy(observed);intent=_copy(entry);ids=_copy(owned)
    if _json(expected_identity)!=_json(roles['native_birth']['runtime_identity']):
        raise ValueError('Independent original native mode runtime identity required')
    fields={'schema','kind','entry','accepted','before','after','source_observations','created_records',
        'writes_may_have_applied','state_uncertain','authorization_verified','metadata_verified','native_qualified','release_authorized'}
    if (type(data) is not dict or set(data)!=fields or type(data['schema']) is not int or data['schema']!=1
            or data['kind']!='native-mode-step-observation-v1' or data['created_records']!=[]
            or data['writes_may_have_applied'] is not True
            or any(data[k] is not False for k in ('state_uncertain','authorization_verified','metadata_verified','native_qualified','release_authorized'))
            or _json(data['entry'])!=_json(intent) or _json(data['accepted'])!=_json(_copy(receipt))):
        raise ValueError('Exact complete native mode step observation required')
    if (type(intent) is not dict or set(intent)!={'initialization_sha256','sequence','field','before_value','written','owned',
            'parent_observed_receipt','before','source_observation'}
            or intent['initialization_sha256']!=roles['initialization_sha256'] or type(intent['sequence']) is not int
            or not 0<=intent['sequence']<2 or intent['field']!=MODE_FIELDS[intent['sequence']]
            or type(intent['before_value']) is not int or not 0<=intent['before_value']<=2147483647
            or type(intent['written']) is not int or intent['written']!=spec['source_binding']['source_values'][intent['field']]
            or intent['before_value']==intent['written'] or _json(intent['owned'])!=_json(ids)
            or _json(intent['before'])!=_json(data['before'])):
        raise ValueError('Exact changed native mode field/value/owner binding required')
    if (type(ids) is not dict or set(ids)!={'event_id','track_id','timeline_id','container_id'}
            or any(type(value) is not str for value in ids.values()) or len(set(ids.values()))!=4
            or set(ids.values()) & {row['id'] for row in spec['source_binding']['native_source_rows']}):
        raise ValueError('Distinct original native mode target roles required')
    sources=data['source_observations']
    if type(sources) is not list or len(sources)!=3:raise ValueError('All native mode prepare/imminent/after source observations required')
    frames=[]
    for source in sources:
        frames.append(_review_source_observation(source,roles,expected_identity,spec['source_binding']['paths']))
    if (_json(frames[0])!=_json(data['before']) or _json(frames[2])!=_json(data['after'])
            or _json(_stable_view(frames[0]))!=_json(_stable_view(frames[1]))
            or _json(intent['source_observation'])!=_json(sources[0])):
        raise ValueError('Native mode source/capture CAS differs')
    before={row['id']:row for row in frames[1]['passes'][0]['objects']};after={row['id']:row for row in frames[2]['passes'][0]['objects']}
    _review_target_roles(before,ids)
    expected=deepcopy(before);prop=expected[ids['container_id']]['properties'].get(intent['field'])
    if prop is None or type(prop['value']) is not int or prop['value']!=intent['before_value']:
        raise ValueError('Original observed native mode value differs')
    prop['value']=prop['direct']=intent['written']
    if (frames[1]['passes'][0]['documents']!=frames[2]['passes'][0]['documents'] or _json(expected)!=_json(after)):
        raise ValueError('Unreviewed native mode property/object/topology change')
    if _json(_copy(observed))!=_json(data) or _json(_copy(entry))!=_json(intent):
        raise ValueError('Native mode DATA changed during independent review')
    return dict(kind='native-playlist-mode-step-data-v1',sequence=intent['sequence'],field=intent['field'],
        native_mode_delta_verified=True,created_records=[],write_hash=None,
        authorization_verified=False,metadata_verified=False,native_qualified=False,release_authorized=False)


def review_native_mode_completion(records,skipped_fields,current,*,parent_frame,parent_receipt,roles,owned,expected_identity):
    """Whole ordered two-field DATA proof, including genuinely write-free runs.

    The caller must authenticate parent/records/receipts against the original
    retained RPC and journal. This comparison cannot adopt objects or grant ACK.
    """
    original=_copy(dict(records=records,skipped=skipped_fields,current=current,parent=parent_frame,
        receipt=parent_receipt,roles=roles,owned=owned,identity=expected_identity))
    data=_copy(original);contract=data['roles'];ids=data['owned'];identity=data['identity']
    spec=validate_native_mode_contract(contract.get('native_mode'),contract)
    if _json(identity)!=_json(contract['native_birth']['runtime_identity']):
        raise ValueError('Independent original native mode runtime identity required')
    validate_native_support_observation(data['parent'],expected_identity=identity,profile='native_playlist')
    rows={row['id']:row for row in data['parent']['passes'][0]['objects']}
    _review_target_roles(rows,ids);_review_source_projection(contract,list(rows.values()))
    if set(ids.values()) & {row['id'] for row in spec['source_binding']['native_source_rows']}:
        raise ValueError('Native mode source cannot be the creation target')
    receipt=data['receipt']
    _receipt_reference(receipt)
    if type(data['records']) is not list or type(data['skipped']) is not list:
        raise ValueError('Complete native mode records and skips required')
    changed={};skips={}
    for record in data['records']:
        if type(record) is not dict or type(record.get('entry')) is not dict:
            raise ValueError('Exact native mode step record required')
        sequence=record['entry'].get('sequence')
        if type(sequence) is not int or sequence not in (0,1) or sequence in changed:
            raise ValueError('Unique ordered native mode records required')
        changed[sequence]=record
    if list(changed)!=sorted(changed):raise ValueError('Native mode record order changed')
    for skip in data['skipped']:
        if (type(skip) is not dict or set(skip)!={'sequence','field','value'}
                or type(skip['sequence']) is not int or skip['sequence'] not in (0,1)
                or skip['sequence'] in skips or skip['sequence'] in changed):
            raise ValueError('Unique disjoint native mode skips required')
        skips[skip['sequence']]=skip
    if list(skips)!=sorted(skips) or set(changed)|set(skips)!={0,1}:
        raise ValueError('Every native mode field must be accounted exactly once')
    previous=data['parent'];proofs=[]
    for sequence,field in enumerate(MODE_FIELDS):
        if sequence in skips:
            prop=next(row for row in previous['passes'][0]['objects'] if row['id']==ids['container_id'])['properties'].get(field)
            desired=spec['source_binding']['source_values'][field]
            if (skips[sequence]['field']!=field or type(skips[sequence]['value']) is not int
                    or skips[sequence]['value']!=desired or type(prop) is not dict
                    or type(prop.get('value')) is not int or prop['value']!=desired
                    or type(prop.get('direct')) is not int or prop['direct']!=desired):
                raise ValueError('Native mode no-op lacks an exact observed unchanged value')
        else:
            record=changed[sequence];entry=record['entry']
            if (_json(entry.get('parent_observed_receipt'))!=_json(receipt)
                    or _json(_stable_view(record['before']))!=_json(_stable_view(previous))):
                raise ValueError('Native mode completion lost original parent/ordered CAS')
            proofs.append(review_native_mode_step(record,entry,record['accepted'],roles=contract,owned=ids,expected_identity=identity))
            previous=record['after']
    final=data['current']
    if type(final) is not dict or set(final)!={'frame','source'}:
        raise ValueError('Complete final native mode source/frame required')
    source_frame=_review_source_observation(final['source'],contract,identity,spec['source_binding']['paths'])
    if (_json(final['frame'])!=_json(source_frame)
            or _json(_stable_view(final['frame']))!=_json(_stable_view(previous))):
        raise ValueError('Native mode completion final graph changed')
    if _json(original)!=_json(dict(records=records,skipped=skipped_fields,current=current,parent=parent_frame,
            receipt=parent_receipt,roles=roles,owned=owned,identity=expected_identity)):
        raise ValueError('Native mode completion inputs changed during independent review')
    return dict(kind='native-playlist-mode-completion-data-v1',mode_completion_verified=True,
        changed_fields=[MODE_FIELDS[i] for i in changed],skipped_fields=[MODE_FIELDS[i] for i in skips],
        steps=proofs,write_hash=None,causal_ownership_verified=False,authorization_verified=False,
        metadata_verified=False,native_qualified=False,release_authorized=False)
