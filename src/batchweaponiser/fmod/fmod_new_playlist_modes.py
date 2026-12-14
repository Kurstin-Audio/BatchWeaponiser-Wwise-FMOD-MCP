"""Planned new-target mode roles; NOT a writer or public execution admission."""
from copy import deepcopy
import hashlib
from batchweaponiser.fmod.fmod_plan import validate_offline,projected_refs,is_operation_ref
from batchweaponiser.fmod.fmod_authorization import validate_authorization_scope
from batchweaponiser.fmod.fmod_playlist_modes import MODE_FIELDS,capture_new_playlist_mode_source,new_playlist_mode_source_digest
from batchweaponiser.fmod.fmod_scalars import _json

PREFIX_TYPES=frozenset({'create_event_folder','create_event','create_timeline_track',
    'add_timeline_multi_instrument','add_playlist_single_sound','initialize_playlist_weights',
    'import_audio','create_bank','assign_to_bank','create_mixer_group','route_event_output'})


def new_playlist_mode_role_digest(result):
    """Semantic contract digest, not authoring permission or runtime evidence."""
    from batchweaponiser.fmod.fmod_state import canonical_plan_hash
    fields=result.get('field_scope')
    if (type(fields) is not dict or set(fields)!={'ref','allowed_fields'}
            or fields['ref']!=result['container_ref'] or type(fields['allowed_fields']) is not list
            or len(fields['allowed_fields'])!=2 or any(type(field) is not str for field in fields['allowed_fields'])
            or set(fields['allowed_fields'])!=set(MODE_FIELDS)):
        raise ValueError('Role digest requires the original independent exact two-field grant')
    if new_playlist_mode_source_digest(result['source_evidence'])!=result['source_evidence']['source_sha256']:
        raise ValueError('Role digest source evidence differs from its independently recomputed digest')
    bound=dict(schema=1,kind=result['kind'],event_ref=result['event_ref'],container_ref=result['container_ref'],
        target_roles=result['target_roles'],creation_plan_sha256=canonical_plan_hash(result['creation_plan']),
        creation_scope=result['creation_scope'],
        field_scope=dict(ref=result['field_scope']['ref'],allowed_fields=list(MODE_FIELDS)),
        source_sha256=result['source_evidence']['source_sha256'])
    if 'native_birth' in result:
        from batchweaponiser.fmod.fmod_native_birth_contract import validate_native_birth_contract
        bound['native_birth']=validate_native_birth_contract(result['native_birth'],result)
    if 'native_track' in result:
        from batchweaponiser.fmod.fmod_native_birth_contract import validate_native_track_contract
        bound['native_track']=validate_native_track_contract(result['native_track'],result)
    if 'native_container' in result:
        from batchweaponiser.fmod.fmod_native_birth_contract import validate_native_container_contract
        bound['native_container']=validate_native_container_contract(result['native_container'],result)
    if 'native_members' in result:
        from batchweaponiser.fmod.fmod_native_birth_contract import validate_native_members_contract
        bound['native_members']=validate_native_members_contract(result['native_members'],result)
    if 'native_weights' in result:
        from batchweaponiser.fmod.fmod_native_birth_contract import validate_native_weights_contract
        bound['native_weights']=validate_native_weights_contract(result['native_weights'],result)
    if 'native_mode' in result:
        from batchweaponiser.fmod.fmod_native_mode_contract import validate_native_mode_contract
        bound['native_mode']=validate_native_mode_contract(result['native_mode'],result)
    return hashlib.sha256(_json(bound).encode()).hexdigest()


def prepare_new_playlist_mode_roles(adapter,creation_plan,*,event,container,source,
                                    creation_scope,field_scope,native_birth=None,native_track=None,native_container=None,native_members=None,native_weights=None,native_mode=None):
    """Bind exact planned roles and independent field grant, never live ownership.

    The future owner must validate runtime created receipts/whole prefix, retain
    original target values, journal each write and re-read source at dispatch.
    A creation type grant alone does not authorize either mode field.
    """
    if creation_plan.target!='fmod' or not is_operation_ref(event) or not is_operation_ref(container):
        raise ValueError('Mode initialization needs exact planned new Event/container references')
    original=deepcopy(creation_plan.to_dict());plan=deepcopy(creation_plan)
    reviewed_creation_scope=deepcopy(creation_scope)
    reviewed_fields=deepcopy(field_scope)
    from batchweaponiser.fmod.fmod_native_support_observation import _copy
    reviewed_native=None if native_birth is None else _copy(native_birth)
    reviewed_track=None if native_track is None else _copy(native_track)
    reviewed_container=None if native_container is None else _copy(native_container)
    reviewed_members=None if native_members is None else _copy(native_members)
    reviewed_weights=None if native_weights is None else _copy(native_weights)
    reviewed_mode=None if native_mode is None else _copy(native_mode)
    if (type(reviewed_fields) is not dict or set(reviewed_fields)!={'ref','allowed_fields'}
            or reviewed_fields['ref']!=container or type(reviewed_fields['allowed_fields']) is not list
            or len(reviewed_fields['allowed_fields'])!=2
            or any(type(field) is not str for field in reviewed_fields['allowed_fields'])
            or set(reviewed_fields['allowed_fields'])!=set(MODE_FIELDS)):
        raise ValueError('New mode fields need one independent exact container grant for both mode fields')
    prior=set();roles={};ids=set()
    for op in plan.operations:
        if op.id in ids:raise ValueError('New mode prefix has duplicate operation identities')
        ids.add(op.id)
        if not op.enabled:continue
        if op.type not in PREFIX_TYPES:
            raise ValueError('New mode prefix contains an unmodeled or existing-object write family')
        errors,_=validate_offline(op,prior)
        if errors:raise ValueError('Invalid new mode prefix: '+', '.join(errors))
        ref='op:'+op.id
        if op.type=='create_event':roles[ref]=dict(entity='Event',event=ref)
        elif op.type=='create_timeline_track':
            if roles.get(op.data['event'])!={'entity':'Event','event':op.data['event']}:
                raise ValueError('New mode track requires this prefix\'s prior new Event')
            roles[ref]=dict(entity='GroupTrack',event=op.data['event'])
        elif op.type=='add_timeline_multi_instrument':
            if roles.get(op.data['track'])!={'entity':'GroupTrack','event':op.data['event']}:
                raise ValueError('New mode container requires its exact prior track and Event')
            roles[ref]=dict(entity='MultiSound',event=op.data['event'],track=op.data['track'])
        elif op.type in {'assign_to_bank','route_event_output'}:
            if roles.get(op.data['event'])!={'entity':'Event','event':op.data['event']}:
                raise ValueError('New mode prefix cannot modify an existing Event or source')
        prior.update(projected_refs(op))
    if (roles.get(event)!={'entity':'Event','event':event}
            or roles.get(container,{}).get('entity')!='MultiSound'
            or roles[container]['event']!=event):
        raise ValueError('New mode target is not the exact enabled prior Event/MultiSound chain')
    scope=validate_authorization_scope(plan,reviewed_creation_scope)
    source_evidence=capture_new_playlist_mode_source(adapter,source)
    if (_json(creation_plan.to_dict())!=_json(original) or _json(field_scope)!=_json(reviewed_fields)
            or _json(creation_scope)!=_json(reviewed_creation_scope)
            or (native_birth is not None and _json(_copy(native_birth))!=_json(reviewed_native))
            or (native_track is not None and _json(_copy(native_track))!=_json(reviewed_track))
            or (native_container is not None and _json(_copy(native_container))!=_json(reviewed_container))
            or (native_members is not None and _json(_copy(native_members))!=_json(reviewed_members))
            or (native_weights is not None and _json(_copy(native_weights))!=_json(reviewed_weights))
            or (native_mode is not None and _json(_copy(native_mode))!=_json(reviewed_mode))):
        raise ValueError('Reviewed new mode prefix or field scope changed during source capture')
    result=dict(schema=1,kind='planned_new_playlist_mode_roles',event_ref=event,container_ref=container,
        target_roles=deepcopy(roles[container]),creation_plan=original,creation_scope=scope,
        field_scope=reviewed_fields,source_evidence=source_evidence,
        creation_roles_basis='ordered_plan_not_runtime_objects',execution_performed=False,
        runtime_ownership_verified=False,authoring_admitted=False,token_created=False,
        target_initialization_implemented=False,native_qualified=False,public_execution_qualified=False)
    if reviewed_native is not None:
        from batchweaponiser.fmod.fmod_native_birth_contract import validate_native_birth_contract
        result['native_birth']=validate_native_birth_contract(reviewed_native,result)
    if reviewed_track is not None:
        from batchweaponiser.fmod.fmod_native_birth_contract import validate_native_track_contract
        result['native_track']=validate_native_track_contract(reviewed_track,result)
    if reviewed_container is not None:
        from batchweaponiser.fmod.fmod_native_birth_contract import validate_native_container_contract
        result['native_container']=validate_native_container_contract(reviewed_container,result)
    if reviewed_members is not None:
        from batchweaponiser.fmod.fmod_native_birth_contract import validate_native_members_contract
        result['native_members']=validate_native_members_contract(reviewed_members,result)
    if reviewed_weights is not None:
        from batchweaponiser.fmod.fmod_native_birth_contract import validate_native_weights_contract
        result['native_weights']=validate_native_weights_contract(reviewed_weights,result)
    if reviewed_mode is not None:
        from batchweaponiser.fmod.fmod_native_mode_contract import validate_native_mode_contract
        result['native_mode']=validate_native_mode_contract(reviewed_mode,result)
    result['initialization_sha256']=new_playlist_mode_role_digest(result)
    return result
