"""Native mode requirements in the original Token, never source authority.

The source rows are requirements, not accepted SDK facts. The original full
native preflight must independently match them before any Event factory call.
"""
import hashlib
from batchweaponiser.fmod.fmod_native_support_observation import _copy,_json,validate_native_support_observation
from batchweaponiser.fmod.fmod_native_birth_contract import validate_native_members_contract,native_event_preflight_digest
from batchweaponiser.fmod.fmod_native_mode_source import native_mode_source_request,_review_source_projection
from batchweaponiser.fmod.fmod_playlist_modes import MODE_FIELDS

_BINDING_FIELDS={'schema','kind','source_sha256','preflight_sha256','source_event','source_container',
    'source_values','paths','native_source_rows','write_hash','authorization_verified','metadata_verified',
    'native_qualified','public_execution_qualified','source_binding_sha256'}


def native_mode_requirements(roles,source_binding):
    result=dict(schema=1,kind='native_playlist_mode_requirements_v1',event_ref=roles['event_ref'],
        container_ref=roles['container_ref'],fields=list(MODE_FIELDS),
        parent_stage='weights_held' if 'native_weights' in roles else 'member_held',
        source_binding=_copy(source_binding),deletions=[])
    return validate_native_mode_contract(result,roles)


def validate_native_mode_contract(value,roles):
    data=_copy(value);validate_native_members_contract(roles.get('native_members'),roles)
    if 'native_weights' in roles:
        from batchweaponiser.fmod.fmod_native_birth_contract import validate_native_weights_contract
        validate_native_weights_contract(roles['native_weights'],roles)
    if (type(data) is not dict or set(data)!={'schema','kind','event_ref','container_ref','fields','parent_stage','source_binding','deletions'}
            or type(data['schema']) is not int or data['schema']!=1 or data['kind']!='native_playlist_mode_requirements_v1'
            or data['event_ref']!=roles['event_ref'] or data['container_ref']!=roles['container_ref']
            or data['fields']!=list(MODE_FIELDS) or data['deletions']!=[]
            or data['parent_stage']!=('weights_held' if 'native_weights' in roles else 'member_held')):
        raise ValueError('Exact native mode target/fields/parent requirements required')
    scope=roles['field_scope']
    if (type(scope) is not dict or set(scope)!={'ref','allowed_fields'} or scope['ref']!=data['container_ref']
            or type(scope['allowed_fields']) is not list or len(scope['allowed_fields'])!=2
            or any(type(field) is not str for field in scope['allowed_fields']) or set(scope['allowed_fields'])!=set(MODE_FIELDS)):
        raise ValueError('Both independent exact native mode field grants required')
    binding=data['source_binding'];source=roles['source_evidence'];reviewed=source['reviewed'];request=native_mode_source_request(roles)
    if (type(binding) is not dict or set(binding)!=_BINDING_FIELDS or type(binding['schema']) is not int or binding['schema']!=1
            or binding['kind']!='native_playlist_mode_source_binding_v1' or binding['source_sha256']!=source['source_sha256']
            or binding['preflight_sha256']!=roles['native_birth']['before_sha256'] or binding['write_hash'] is not None
            or any(binding[k] is not False for k in ('authorization_verified','metadata_verified','native_qualified','public_execution_qualified'))
            or any(_json(binding[k])!=_json(reviewed[k]) for k in ('source_event','source_container','source_values'))
            or type(binding['paths']) is not list or len(binding['paths'])!=len(request['nodes'])
            or type(binding['native_source_rows']) is not list or len(binding['native_source_rows'])!=len(request['nodes'])):
        raise ValueError('Exact non-authorizing native mode source binding required')
    unsigned={k:v for k,v in binding.items() if k!='source_binding_sha256'}
    if binding['source_binding_sha256']!=hashlib.sha256(_json(unsigned).encode()).hexdigest():
        raise ValueError('Native mode source binding digest differs')
    for path,node,row in zip(binding['paths'],request['nodes'],binding['native_source_rows']):
        if (type(path) is not dict or set(path)!=set(node)|{'method_available'} or type(path['method_available']) is not bool
                or any(path[k]!=v for k,v in node.items()) or not path['method_available'] and path['path']!=path['id']
                or type(row) is not dict or set(row)!={'id','entity','isValid','properties','relationships'}
                or row['id']!=node['id'] or row['entity']!=node['entity'] or row['isValid'] is not True
                or type(row['properties']) is not dict or type(row['relationships']) is not dict):
            raise ValueError('Complete ordered native mode source identity/path requirements required')
    try:_review_source_projection(roles,binding['native_source_rows'])
    except (KeyError,TypeError) as error:raise ValueError('Malformed native mode source projection requirements') from error
    return data


def verify_native_mode_preflight(roles,before,*,expected_identity):
    """Actual full native frame, not a projection manufactured from a request."""
    spec=validate_native_mode_contract(roles.get('native_mode'),roles)
    bound=spec['source_binding'];original=_copy(before)
    validate_native_support_observation(original,expected_identity=expected_identity,profile='native_playlist')
    if (native_event_preflight_digest(original,expected_identity=expected_identity,profile='native_playlist')!=bound['preflight_sha256']
            or _json(expected_identity)!=_json(roles['native_birth']['runtime_identity'])):
        raise ValueError('Native mode source requires the original full pre-create frame')
    rows={row['id']:row for row in original['passes'][0]['objects']}
    _review_source_projection(roles,original['passes'][0]['objects'])
    if any(_json(rows.get(row['id']))!=_json(row) for row in bound['native_source_rows']):
        raise ValueError('Native mode source requirements differ from actual pre-create objects')
    if _json(_copy(before))!=_json(original):raise ValueError('Native mode preflight changed during verification')
    return dict(native_mode_preflight_matched=True,source_binding_sha256=bound['source_binding_sha256'],
        write_hash=None,authorization_verified=False,native_qualified=False)
