"""Read SDK objects named by a complete Metadata snapshot; never authoring authority.

No guessed SDK-class catalogue and no project-file IO here. The owning host must
freshly fence Metadata around collection. Unpersisted objects outside the separate
parameter census are NOT covered. Fixed bounded lookup scripts, never caller JS.
"""
import re

from batchweaponiser.fmod.fmod_parameter_definition_runtime import prepare_parameter_definition_runtime
from batchweaponiser.fmod.fmod_parameter_object_reader import parameter_object_source, _reply_data
from batchweaponiser.fmod.fmod_parameter_namespace_reader import _identity
from batchweaponiser.fmod.fmod_parameter_definition_delta import _clone
from batchweaponiser.fmod.fmod_parameter_metadata import _settlement_input_state
from batchweaponiser.fmod.fmod_parameter_metadata_semantics import _sdk_data, _relationship, _kind, _same
from batchweaponiser.fmod.fmod_metadata_semantics import _inventory
from batchweaponiser.fmod.fmod_core import FmodReply, capture_reply_evidence
from batchweaponiser.fmod.fmod_source_sync_backup import _encode

MAX_TOTAL = 64 * 1024 * 1024
CLASS = re.compile(r'[A-Za-z][A-Za-z0-9_]{0,127}\Z')


class MetadataObjectReadError(ValueError):
    def __init__(self, message, details):
        super().__init__(message); self.details = details


def metadata_object_claims(contract, layers):
    prepared = prepare_parameter_definition_runtime(contract); _settlement_input_state(layers)
    if (not {'saved', 'pending', 'merged', 'project_identity'} <= set(layers)
            or layers['merged'] != {**layers['saved'], **layers['pending']}
            or _encode(layers['project_identity']) != _encode(prepared['contract']['baseline']['project_identity'])):
        raise ValueError('Complete original saved/pending Metadata identity required')
    inventory = _inventory(layers['merged'])
    if inventory['problems'] or not 1 <= len(inventory['objects']) <= 10000:
        raise ValueError('Complete bounded Metadata object inventory required')
    claims = [dict(id=ref, entity=row['class']) for ref, row in sorted(inventory['objects'].items())]
    if any(not CLASS.fullmatch(row['entity']) or row['entity'] in ('constructor', 'prototype', '__proto__') for row in claims):
        raise ValueError('Literal supported Metadata SDK class names required')
    workspace = prepared['contract']['baseline']['project_identity']['workspace_id']
    if [row for row in claims if row['entity'] == 'Workspace'] != [dict(id=workspace, entity='Workspace')]:
        raise ValueError('Exact sole Metadata Workspace required')
    return claims


def prepare_metadata_object_read(contract, claims):
    prepared = prepare_parameter_definition_runtime(contract); claims = _sdk_data(claims)
    if (type(claims) is not list or not 1 <= len(claims) <= 10000
            or any(type(row) is not dict or set(row) != {'id', 'entity'} for row in claims)):
        raise ValueError('Exact bounded Metadata object claims required')
    from batchweaponiser.fmod.fmod_parameter_definition_contract import _guid
    if (any(_guid(row['id']) != row['id'] or type(row['entity']) is not str
            or not CLASS.fullmatch(row['entity']) or row['entity'] in ('constructor', 'prototype', '__proto__') for row in claims)
            or [row['id'] for row in claims] != sorted({row['id'] for row in claims})):
        raise ValueError('Canonical unique Metadata object claims required')
    source, digest = parameter_object_source(); identity = prepared['contract']['baseline']['project_identity']
    return dict(script='(function(){\n' + source + '\nreturn JSON.stringify(readMetadataObjects('
        + _encode(identity).decode('ascii') + ',' + _encode(claims).decode('ascii') + '));\n})()',
        identity=_clone(identity), claims=claims, reader_sha256=digest)


def _property(name, prop, row):
    if type(prop) is not dict: raise ValueError('Complete literal SDK descriptor required')
    absent = prop.get('default_value_type') == 'undefined'
    base = {'data_type', 'default_value_type'} | (set() if absent else {'default_value'})
    if type(prop.get('data_type')) is not str or not prop['data_type']:
        raise ValueError('Known SDK descriptor data type required')
    if 'value_type' in prop:
        if (set(prop) != base | {'value_type', 'direct_type'} or name != 'enumerationLabels'
                or prop['value_type'] != 'undefined' or prop['direct_type'] != 'undefined' or row['entity'] != 'GameParameter'
                or type(row['properties'].get('parameterType', {}).get('value')) is not int
                or row['properties']['parameterType']['value'] not in (0, 1)):
            raise ValueError('Only explicitly inactive parameter labels may be unavailable')
    elif set(prop) != base | {'value', 'direct'} or not _same(prop['value'], prop['direct']):
        raise ValueError('Complete equal SDK property/direct values required')
    for field in ('value', 'direct', 'default_value'):
        if field not in prop: continue
        value = prop[field]
        if type(value) is dict or type(value) is list and any(type(item) in (dict, list) for item in value):
            raise ValueError('Only flat literal SDK property arrays supported')
    if not absent and prop['default_value_type'] != _kind(prop['default_value']):
        raise ValueError('SDK default literal type differs')


def validate_metadata_object_report(report, prepared):
    keys = {'schema', 'complete', 'truncated', 'problems', 'passes', 'objects', 'identities', 'unavailable_defaults',
        'default_metadata_complete', 'writes_performed', 'authoring_authorized', 'native_qualified', 'release_authorized',
        'write_hash', 'coverage', 'profile'}
    if (type(report) is not dict or set(report) != keys or type(report['schema']) is not int or report['schema'] != 1
            or report['profile'] != 'metadata_objects_v1' or report['coverage'] != sorted({row['entity'] for row in prepared['claims']})
            or report['complete'] is not True or report['truncated'] is not False or report['problems'] != []
            or report['write_hash'] is not None or any(report[key] is not False
                for key in ('writes_performed', 'authoring_authorized', 'native_qualified', 'release_authorized'))):
        raise ValueError('Complete fixed Metadata-object report required')
    identities = report['identities']; build = None
    if type(identities) is not list or not 1 <= len(identities) <= 4096: raise ValueError('Bounded live identities required')
    for identity in identities:
        if (type(identity) is not dict or set(identity) != set(prepared['identity']) | {'build'}
                or any(identity[key] != value for key, value in prepared['identity'].items())
                or type(identity['build']) is not int or identity['build'] < 0
                or build is not None and identity['build'] != build):
            raise ValueError('Metadata-object runtime identity/build changed')
        build = identity['build']
    passes = report['passes']; unavailable = []
    if type(passes) is not list or len(passes) != 3 or any(_encode(part) != _encode(passes[0]) for part in passes[1:]):
        raise ValueError('Complete independent passes and terminal reread must agree')
    for index, part in enumerate(passes):
        if (type(part) is not dict or set(part) != {'documents', 'objects'} or type(part['documents']) is not dict
                or sorted(part['documents']) != report['coverage']
                or any(type(text) is not str or not text or len(text) > 65536 for text in part['documents'].values())
                or type(part['objects']) is not list): raise ValueError('Complete SDK model documents/objects required')
        actual = []
        for row in part['objects']:
            if (type(row) is not dict or set(row) != {'id', 'entity', 'isValid', 'properties', 'relationships'}
                    or row['isValid'] is not True or type(row['properties']) is not dict or type(row['relationships']) is not dict
                    or not 0 <= len(row['properties']) <= 128 or not 0 <= len(row['relationships']) <= 128):
                raise ValueError('Complete SDK descriptor maps required')
            actual.append(dict(id=row['id'], entity=row['entity']))
            for name in list(row['properties']) + list(row['relationships']):
                if (type(name) is not str or not name or len(name) > 256
                        or name in ('parent', 'dump', 'toString', '__proto__', 'constructor', 'prototype')):
                    raise ValueError('Reserved/unreadable SDK descriptor name')
            for name, prop in row['properties'].items():
                _property(name, prop, row)
                if prop['default_value_type'] == 'undefined': unavailable.append(dict(pass_=index, id=row['id'], property=name))
            for link in row['relationships'].values(): _relationship(link)
        if actual != prepared['claims']: raise ValueError('SDK objects differ from exact Metadata GUID/classes')
    expected = [{'pass': row['pass_'], 'id': row['id'], 'property': row['property']} for row in unavailable]
    expected.sort(key=lambda row: (row['pass'], row['id'], row['property']))
    if (report['unavailable_defaults'] != expected or report['default_metadata_complete'] is not (not expected)
            or _encode(report['objects']) != _encode(passes[-1]['objects'])):
        raise ValueError('Complete default/final SDK object evidence differs')


def capture_metadata_objects(adapter, contract, layers, *, guard):
    """Read every supplied-snapshot object twice; original host owes live file fences."""
    evidence = dict(phase='inputs', complete=False, records=[], current_reply=None, metadata_cas_verified=False,
        authoring_authorized=False, rollback_authorized=False, native_qualified=False, release_authorized=False,
        unpersisted_sdk_objects_verified=False, writes_performed=False, state_uncertain=True)
    try:
        if not callable(guard): raise ValueError('Original read-only Metadata-object guard required')
        claims = metadata_object_claims(contract, layers); original = _identity(adapter)
        identity = prepare_parameter_definition_runtime(contract)['contract']['baseline']['project_identity']
        if any(original[key] != value for key, value in identity.items()): raise ValueError('Metadata objects belong to another project')
        binding = (_encode(contract), _settlement_input_state(layers)); source = parameter_object_source()
        def gate():
            def unchanged():
                if (_encode(contract) != binding[0] or _settlement_input_state(layers) != binding[1]
                        or parameter_object_source() != source): raise ValueError('Original Metadata input/source changed')
            unchanged()
            if _identity(adapter) != original or guard() is not True: raise ValueError('Original Metadata-object identity/permission refused')
            unchanged()
            if _identity(adapter) != original: raise ValueError('Metadata-object project changed during guard')
        rounds = []; runtime = None; total = 0
        with adapter._client.local_read_session() as session:
            evidence['connection_session'] = _clone(session); gate()
            for turn in range(2):
                objects = []; documents = {}
                for claim in claims:
                    evidence['phase'] = f'read_{turn}_{claim["id"]}'; gate()
                    prepared = prepare_metadata_object_read(contract, [claim])
                    if prepared['reader_sha256'] != source[1]: raise ValueError('Metadata reader changed during preparation')
                    gate()
                    reply = adapter._client.evaluate(prepared['script'], kind='read')
                    if type(reply) is not FmodReply: raise ValueError('Original complete SDK reply required')
                    evidence['current_reply'] = _clone(capture_reply_evidence(reply))
                    report = _reply_data(reply); validate_metadata_object_report(report, prepared); gate()
                    record = dict(round=turn, claim=_clone(claim), reply=evidence['current_reply'], report=report)
                    total += len(_encode(record)) + 1
                    if total > MAX_TOTAL: raise ValueError('Metadata-object reports exceed unchanged 64MiB state budget')
                    evidence['records'].append(record); evidence['current_reply'] = None
                    if runtime is not None and runtime != report['identities'][0]: raise ValueError('SDK build changed between Metadata objects')
                    runtime = report['identities'][0]
                    objects.extend(report['objects'])
                    for entity, document in report['passes'][0]['documents'].items():
                        if entity in documents and documents[entity] != document: raise ValueError('SDK model document changed between objects')
                        documents[entity] = document
                rounds.append(dict(objects=objects, documents=documents))
            if _encode(rounds[0]) != _encode(rounds[1]): raise ValueError('Complete Metadata-object rounds changed')
            gate(); evidence['phase'] = 'session_exit'
        evidence.update(phase='complete', complete=True, connection_session_checked=True, claims=_clone(claims),
            reader_sha256=source[1], runtime_identity=_clone(runtime))
        value = dict(objects=_clone(rounds[-1]['objects']), documents=_clone(rounds[-1]['documents']), evidence=evidence,
            metadata_objects_read=True, whole_sdk_closure_verified=False, authoring_authorized=False, rollback_authorized=False)
        if len(_encode(value)) > MAX_TOTAL: raise ValueError('Complete Metadata-object capture exceeds unchanged state budget')
        return value
    except BaseException as error:
        evidence['complete'] = False; evidence['error'] = dict(type=type(error).__name__, message=str(error))
        if isinstance(error, Exception): raise MetadataObjectReadError(str(error), evidence) from error
        error.metadata_object_capture = evidence; raise


def _checked_capture(contract, layers, capture):
    capture = _clone(capture)
    if len(_encode(capture)) > MAX_TOTAL: raise ValueError('Bounded complete Metadata capture required')
    claims = metadata_object_claims(contract, layers)
    if (type(capture) is not dict or capture.get('metadata_objects_read') is not True
            or capture.get('whole_sdk_closure_verified') is not False
            or any(capture.get(key) is not False for key in ('authoring_authorized', 'rollback_authorized'))):
        raise ValueError('Original complete Metadata SDK capture required')
    evidence = capture.get('evidence')
    if (type(evidence) is not dict or evidence.get('complete') is not True
            or evidence.get('connection_session_checked') is not True or evidence.get('claims') != claims
            or evidence.get('reader_sha256') != parameter_object_source()[1]
            or type(evidence.get('records')) is not list or len(evidence['records']) != len(claims) * 2):
        raise ValueError('Complete current-source Metadata capture records required')
    rounds = [[], []]; documents = {}; runtime = None
    for index, record in enumerate(evidence['records']):
        turn, offset = divmod(index, len(claims)); claim = claims[offset]
        if (type(record) is not dict or set(record) != {'round', 'claim', 'reply', 'report'}
                or type(record['round']) is not int or record['round'] != turn or record['claim'] != claim):
            raise ValueError('Exact ordered Metadata SDK read records required')
        report = _sdk_data(record['report']); validate_metadata_object_report(report, prepare_metadata_object_read(contract, [claim]))
        if runtime is not None and runtime != report['identities'][0]: raise ValueError('SDK capture runtime changed')
        runtime = report['identities'][0]; rounds[turn].extend(report['objects'])
        for name, text in report['passes'][0]['documents'].items():
            if name in documents and documents[name] != text: raise ValueError('SDK capture model document changed')
            documents[name] = text
    if (_encode(rounds[0]) != _encode(rounds[1]) or _encode(rounds[1]) != _encode(capture.get('objects'))
            or documents != capture.get('documents') or runtime != evidence.get('runtime_identity')):
        raise ValueError('Complete Metadata SDK capture content differs')
    return rounds[-1], runtime, documents


def verify_persistent_parameter_delta(contract, before_layers, after_layers, before_capture, after_capture,
        before_parameter_report, after_parameter_report, created):
    """Fresh host-owned DATA comparison, not a proof of all unpersisted SDK types."""
    from batchweaponiser.fmod.fmod_parameter_metadata import verify_parameter_metadata_preservation
    from batchweaponiser.fmod.fmod_parameter_state import verify_parameter_state_delta, COVERAGE
    details = dict(phase='metadata_preservation', persistent_sdk_delta_verified=False, whole_sdk_closure_verified=False,
        rollback_authorized=False, authoring_authorized=False, native_qualified=False, release_authorized=False,
        state_uncertain=True, writes_may_have_applied=True)
    try:
        created = _sdk_data(created)
        details['metadata_preservation'] = verify_parameter_metadata_preservation(contract, before_layers, after_layers, created)
        details['phase'] = 'parameter_class_delta'
        details['parameter_delta'] = verify_parameter_state_delta(contract, before_parameter_report, after_parameter_report, created)
        before_parameter_report = details['parameter_delta']['before']
        after_parameter_report = details['parameter_delta']['after']
        details['phase'] = 'complete_metadata_sdk_captures'
        old, before_identity, before_documents = _checked_capture(contract, before_layers, before_capture)
        now, after_identity, after_documents = _checked_capture(contract, after_layers, after_capture)
        details.update(before_sdk_objects=_clone(old), after_sdk_objects=_clone(now))
        if before_identity != after_identity or any(after_documents.get(name) != text for name, text in before_documents.items()):
            raise ValueError('Persistent SDK runtime/model schema changed')
        # The same GUID seen by both fixed readers must mean the SAME complete
        # object. No weaker synthesized "parameter-only" view is adopted.
        for objects, parameter_report, documents, identity in (
                (old, before_parameter_report, before_documents, before_identity),
                (now, after_parameter_report, after_documents, after_identity)):
            if identity != parameter_report['identities'][0] or any(
                    documents[name] != text for name, text in parameter_report['passes'][0]['documents'].items() if name in documents):
                raise ValueError('Parameter/Metadata runtime or model documents disagree')
            parameters = {row['id']: row for row in parameter_report['objects']}
            if any(row['entity'] in COVERAGE and row['id'] not in parameters for row in objects):
                raise ValueError('Metadata contains a parameter object missing from the full class census')
            if any(ref in parameters and _encode(row) != _encode(parameters[ref]) for row in objects for ref in (row['id'],)):
                raise ValueError('Parameter/Metadata SDK readers disagree on a shared object')
        old = {row['id']: row for row in old}; now = {row['id']: row for row in now}
        allowed = details['parameter_delta']['allowed_parent_append']
        claimed = {row['id']: row['entity'] for row in created}
        if set(now) - set(old) != set(claimed) or set(old) - set(now):
            raise ValueError('Persistent SDK object set changed outside the exact created pair')
        details['phase'] = 'persistent_consumers'
        for ref, original in old.items():
            expected = _clone(original)
            if ref == allowed['parent_id']:
                items = expected['relationships']['items']
                destination = dict(id=allowed['child_id'], entity='ParameterPreset', isValid=True)
                items['destinations'].append(destination)
                if not items['ordered']: items['destinations'].sort(key=lambda row: row['id'])
                items['direct'] = _clone(items['destinations'])
            if _encode(expected) != _encode(now[ref]):
                raise ValueError('Unrelated persistent SDK object/property/reference changed: ' + ref)
        details.update(phase='persistent_scope_verified', persistent_sdk_delta_verified=True,
            before_ids=sorted(old), after_ids=sorted(now), allowed_parent_append=_clone(allowed))
        return details
    except (ValueError, TypeError, KeyError, IndexError) as error:
        details['underlying'] = getattr(error, 'details', None)
        raise MetadataObjectReadError(str(error), details) from error


def verify_persistent_parameter_restoration(contract,before_layers,after_layers,before_capture,after_capture,
        before_parameter_report,after_parameter_report,created):
    """Exact covered SDK restoration; not closure of unpersisted other classes."""
    from batchweaponiser.fmod.fmod_parameter_recovery_metadata import verify_parameter_metadata_restoration
    from batchweaponiser.fmod.fmod_parameter_state import _validate,prepare_parameter_state_read,COVERAGE
    details=dict(phase='metadata_restoration',covered_sdk_restored=False,whole_sdk_closure_verified=False,
        authoring_authorized=False,rollback_authorized=False,native_qualified=False,release_authorized=False,state_uncertain=True)
    try:
        details['metadata']=verify_parameter_metadata_restoration(contract,before_layers,after_layers,created)
        prepared=prepare_parameter_state_read(contract)
        before_parameter_report=_sdk_data(before_parameter_report);after_parameter_report=_sdk_data(after_parameter_report)
        details.update(before_parameter=before_parameter_report,after_parameter=after_parameter_report,phase='parameter_restoration')
        for value in (before_parameter_report,after_parameter_report):_validate(value,prepared)
        if (before_parameter_report['identities'][0]!=after_parameter_report['identities'][0]
                or _encode(before_parameter_report['passes'][0]['documents'])!=_encode(after_parameter_report['passes'][0]['documents'])
                or _encode(before_parameter_report['objects'])!=_encode(after_parameter_report['objects'])):
            raise ValueError('Covered parameter SDK objects/properties/relationships did not exactly restore')
        details['phase']='persistent_restoration'
        old,old_runtime,old_documents=_checked_capture(contract,before_layers,before_capture)
        current,runtime,documents=_checked_capture(contract,after_layers,after_capture)
        details.update(before_sdk_objects=_clone(old),after_sdk_objects=_clone(current))
        if old_runtime!=runtime or old_documents!=documents or _encode(old)!=_encode(current):
            raise ValueError('Persistent SDK object/property/consumer did not exactly restore')
        for rows,parameter_report in ((old,before_parameter_report),(current,after_parameter_report)):
            if runtime!=parameter_report['identities'][0] or any(documents.get(name,text)!=text
                    for name,text in parameter_report['passes'][0]['documents'].items()):
                raise ValueError('Restored SDK readers disagree on runtime or type documents')
            parameters={row['id']:row for row in parameter_report['objects']}
            for row in rows:
                if row['entity'] in COVERAGE and row['id'] not in parameters:
                    raise ValueError('Restored Metadata parameter missing from full class census')
                if row['id'] in parameters and _encode(row)!=_encode(parameters[row['id']]):
                    raise ValueError('Restored SDK readers disagree on a shared object')
        details.update(phase='covered_restoration_verified',covered_sdk_restored=True,state_uncertain=False)
        return details
    except (ValueError,TypeError,KeyError,IndexError) as error:
        details['underlying']=getattr(error,'details',None)
        raise MetadataObjectReadError(str(error),details) from error
