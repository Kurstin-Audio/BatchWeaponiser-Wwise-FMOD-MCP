"""Fixed four-class parameter census and creation delta, not whole-SDK authority.

Includes unrooted Presets/Definitions; arbitrary supplied JSON cannot grant
ownership, deletion or recovery. The original coordinator owns the fresh reads,
consumed permission and Metadata; other SDK classes remain a release gate.
"""
from batchweaponiser.fmod.fmod_parameter_definition_runtime import prepare_parameter_definition_runtime
from batchweaponiser.fmod.fmod_parameter_object_reader import parameter_object_source, _reply_data
from batchweaponiser.fmod.fmod_parameter_definition_delta import _clone
from batchweaponiser.fmod.fmod_parameter_definition_contract import _guid
from batchweaponiser.fmod.fmod_parameter_namespace_reader import _identity
from batchweaponiser.fmod.fmod_parameter_metadata_semantics import _sdk_data, _property_descriptor, _relationship
from batchweaponiser.fmod.fmod_source_sync_backup import _encode
from batchweaponiser.fmod.fmod_core import FmodReply, capture_reply_evidence

COVERAGE = ('GameParameter', 'MasterParameterPresetFolder', 'ParameterPreset', 'ParameterPresetFolder')


class ParameterStateError(ValueError):
    def __init__(self, message, details):
        super().__init__(message); self.details = details


def prepare_parameter_state_read(contract):
    original = prepare_parameter_definition_runtime(contract)['contract']
    source, digest = parameter_object_source(); identity = original['baseline']['project_identity']
    return dict(script='(function(){\n' + source + '\nreturn JSON.stringify(readParameterState('
        + _encode(identity).decode('ascii') + '));\n})()', reader_sha256=digest,
        identity=_clone(identity), contract_sha256=original['contract_sha256'])


def _validate(report, prepared):
    keys = {'schema', 'complete', 'truncated', 'problems', 'passes', 'objects', 'identities', 'unavailable_defaults',
        'default_metadata_complete', 'writes_performed', 'authoring_authorized', 'native_qualified',
        'release_authorized', 'write_hash', 'coverage'}
    if (type(report) is not dict or set(report) != keys or type(report['schema']) is not int or report['schema'] != 1
            or report['coverage'] != list(COVERAGE) or report['complete'] is not True or report['truncated'] is not False
            or report['problems'] != [] or report['write_hash'] is not None
            or any(report[key] is not False for key in ('writes_performed', 'authoring_authorized', 'native_qualified', 'release_authorized'))):
        raise ValueError('Complete fixed four-class parameter census required')
    identities = report['identities']; build = None
    if type(identities) is not list or not identities or len(identities) > 4096:
        raise ValueError('Bounded parameter census identities required')
    for identity in identities:
        if (type(identity) is not dict or set(identity) != set(prepared['identity']) | {'build'}
                or any(identity[key] != value for key, value in prepared['identity'].items())
                or type(identity['build']) is not int or identity['build'] < 0
                or build is not None and identity['build'] != build):
            raise ValueError('Parameter census project/version/build changed')
        build = identity['build']
    passes = report['passes']; unavailable = []
    if (type(passes) is not list or len(passes) != 3 or _encode(passes[0]) != _encode(passes[1])
            or _encode(passes[1]) != _encode(passes[2])):
        raise ValueError('Complete repeated parameter class census must agree')
    for index, current in enumerate(passes):
        if (type(current) is not dict or set(current) != {'documents', 'objects'}
                or type(current['documents']) is not dict or set(current['documents']) != set(COVERAGE)
                or any(type(text) is not str or not text or len(text) > 65536 for text in current['documents'].values())
                or type(current['objects']) is not list or len(current['objects']) > 10000):
            raise ValueError('Bounded complete parameter class documents/objects required')
        seen = []
        for row in current['objects']:
            if (type(row) is not dict or set(row) != {'id', 'entity', 'isValid', 'properties', 'relationships'}
                    or type(row['entity']) is not str or row['entity'] not in COVERAGE or row['isValid'] is not True
                    or _guid(row['id']) != row['id'] or row['id'] == prepared['identity']['workspace_id']
                    or type(row['properties']) is not dict or type(row['relationships']) is not dict):
                raise ValueError('Exact distinct live parameter class objects required')
            seen.append(row['id']); props = row['properties']; links = row['relationships']
            required = (set() if row['entity'] == 'MasterParameterPresetFolder' else
                {'parameterType', 'minimum', 'maximum', 'initialValue', 'isGlobal', 'enumerationLabels'} if row['entity'] == 'GameParameter' else {'name'})
            relations = {'ParameterPreset': {'folder', 'parameter'}, 'GameParameter': {'presetOwner'},
                'ParameterPresetFolder': {'folder', 'items'}, 'MasterParameterPresetFolder': {'items'}}[row['entity']]
            if (not required <= set(props) or not relations <= set(links) or not 0 <= len(props) <= 128 or not 0 < len(links) <= 128
                    or any(type(name) is not str or not name or len(name) > 256
                        or name in ('parent', 'dump', 'toString', '__proto__', 'constructor', 'prototype') for name in list(props) + list(links))):
                raise ValueError('Complete fixed parameter property/relationship maps required')
            for name, prop in props.items():
                _property_descriptor(name, prop)
                if prop.get('value_type') == 'undefined' and (row['entity'] != 'GameParameter'
                        or type(props['parameterType'].get('value')) is not int or props['parameterType']['value'] not in (0, 1)):
                    raise ValueError('Only inactive non-enumeration labels may be unavailable')
                if prop.get('default_value_type') == 'undefined': unavailable.append(dict(pass_=index, id=row['id'], property=name))
            for link in links.values(): _relationship(link)
        if seen != sorted(set(seen)):
            raise ValueError('Canonical sorted unique parameter class census required')
        if sum(row['entity'] == 'MasterParameterPresetFolder' for row in current['objects']) != 1:
            raise ValueError('Exactly one master parameter folder required')
    expected = [{'pass': row['pass_'], 'id': row['id'], 'property': row['property']} for row in unavailable]
    expected.sort(key=lambda row: (row['pass'], row['id'], row['property']))
    if (report['unavailable_defaults'] != expected or report['default_metadata_complete'] is not (not expected)
            or _encode(report['objects']) != _encode(passes[-1]['objects'])):
        raise ValueError('Complete parameter census default/final evidence differs')


def capture_parameter_state(adapter, contract, *, guard):
    evidence = dict(phase='prepare', complete=False, read_reports=[], transport_replies=[], identity_observations=[],
        writes_performed=False, authoring_authorized=False, native_qualified=False, release_authorized=False)
    try:
        if not callable(guard): raise ValueError('Original parameter state guard required')
        prepared = prepare_parameter_state_read(contract); binding = _encode(contract); source = parameter_object_source()
        original = _identity(adapter)
        if any(original[key] != value for key, value in prepared['identity'].items()):
            raise ValueError('Parameter census contract differs from the live project')
        def gate():
            def unchanged():
                if _encode(contract) != binding or parameter_object_source() != source or source[1] != prepared['reader_sha256']:
                    raise ValueError('Original parameter state source/contract changed')
            unchanged(); current = _identity(adapter); evidence['identity_observations'].append(current)
            if current != original or guard() is not True: raise ValueError('Original parameter state identity/permission refused')
            unchanged(); current = _identity(adapter); evidence['identity_observations'].append(current)
            if current != original: raise ValueError('Parameter state project changed during guard')
        with adapter._client.local_read_session() as session:
            evidence['connection_session'] = _clone(session); gate()
            for index in range(2):
                evidence['phase'] = 'read_' + str(index); gate()
                reply = adapter._client.evaluate(prepared['script'], kind='read')
                if type(reply) is not FmodReply: raise ValueError('Original complete parameter census reply required')
                evidence['transport_replies'].append(_clone(capture_reply_evidence(reply)))
                report = _reply_data(reply); evidence['read_reports'].append(report)
                gate(); _validate(report, prepared)
            if _encode(evidence['read_reports'][0]) != _encode(evidence['read_reports'][1]):
                raise ValueError('Parameter class census changed between fixed reads')
            evidence['phase'] = 'session_exit'; gate()
        evidence['complete'] = True; evidence['phase'] = 'complete'; evidence['connection_session_checked'] = True
        return dict(objects=_clone(report['objects']), evidence=evidence, reader_sha256=prepared['reader_sha256'],
            fixed_read_count=2, authoring_authorized=False, native_qualified=False, release_authorized=False)
    except BaseException as error:
        evidence['error'] = dict(type=type(error).__name__, message=str(error))
        if isinstance(error, Exception): raise ParameterStateError(str(error), evidence) from error
        error.parameter_state_capture = evidence; raise


def verify_parameter_state_delta(contract, before, after, created):
    """Exact four-class DATA delta; no inference about other SDK types or deletion."""
    details = dict(phase='inputs', parameter_class_delta_verified=False, whole_sdk_closure_verified=False,
        ownership_causality_qualified=False, rollback_authorized=False, authoring_authorized=False,
        native_qualified=False, release_authorized=False, state_uncertain=True, writes_may_have_applied=True)
    try:
        prepared = prepare_parameter_state_read(contract); original = prepare_parameter_definition_runtime(contract)['contract']
        before = _sdk_data(before); after = _sdk_data(after); created = _sdk_data(created)
        details.update(before=before, after=after, created=created, phase='complete_reports')
        _validate(before, prepared); _validate(after, prepared)
        if (before['identities'][0] != after['identities'][0]
                or _encode(before['passes'][0]['documents']) != _encode(after['passes'][0]['documents'])):
            raise ValueError('Parameter class runtime/model documents changed')
        if type(created) is not list or len(created) != 2: raise ValueError('Exact original returned pair required')
        roles = {}
        for claim in created:
            if (type(claim) is not dict or set(claim) != {'id', 'entity'} or type(claim['entity']) is not str
                    or claim['entity'] not in ('GameParameter', 'ParameterPreset') or claim['entity'] in roles
                    or _guid(claim['id']) != claim['id']):
                raise ValueError('Exact distinct parameter creation roles required')
            roles[claim['entity']] = claim['id']
        if len(set(roles.values())) != 2: raise ValueError('Parameter creation roles alias')
        old = {row['id']: row for row in before['objects']}; now = {row['id']: row for row in after['objects']}
        details['phase'] = 'object_set'
        if set(now) - set(old) != set(roles.values()) or set(old) - set(now):
            raise ValueError('Parameter creation allocated/removed an unexpected covered object')
        intent = original['intent']; parent = old.get(intent['parent_ref'])
        if not parent or parent['entity'] not in ('MasterParameterPresetFolder', 'ParameterPresetFolder'):
            raise ValueError('Exact original parameter parent absent from the full census')
        expected = _clone(parent); items = expected['relationships']['items']
        if items['cardinality'] != 'ToMany': raise ValueError('Complete parent items relationship required')
        destination = dict(id=roles['ParameterPreset'], entity='ParameterPreset', isValid=True)
        items['destinations'].append(destination)
        if not items['ordered']: items['destinations'].sort(key=lambda row: row['id'])
        items['direct'] = _clone(items['destinations'])
        details['phase'] = 'existing_objects'
        for ref, row in old.items():
            if _encode(now[ref]) != _encode(expected if ref == intent['parent_ref'] else row):
                raise ValueError('Existing parameter object changed outside the exact parent append: ' + ref)
        details['phase'] = 'new_pair_relationships'
        for entity, ref in roles.items():
            row = now[ref]
            if row['entity'] != entity: raise ValueError('Returned parameter pair has a different class')
            allowed = {'folder': (intent['parent_ref'], parent['entity']), 'parameter': (roles['GameParameter'], 'GameParameter')} if entity == 'ParameterPreset' else {'presetOwner': (roles['ParameterPreset'], 'ParameterPreset')}
            for name, link in row['relationships'].items():
                values = link['destinations']
                if name in allowed:
                    target, kind = allowed[name]
                    if link['cardinality'] != 'ToOne' or values != [dict(id=target, entity=kind, isValid=True)]:
                        raise ValueError('Created parameter pair has an unexpected required relationship')
                elif values:
                    raise ValueError('Created parameter pair has an undeclared relationship/consumer: ' + name)
        details.update(phase='covered_delta_verified', parameter_class_delta_verified=True,
            allowed_parent_append=dict(parent_id=intent['parent_ref'], field='items', child_id=roles['ParameterPreset']),
            before_ids=sorted(old), after_ids=sorted(now), created_objects=_clone(created))
        return details
    except (ValueError, TypeError, KeyError, IndexError) as error:
        raise ParameterStateError(str(error), details) from error
