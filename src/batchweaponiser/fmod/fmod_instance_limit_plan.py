"""Physical cap plan binding, separate from semantic selector/scalar templates.

Current Bridge host supports one exact existing cap. Mixed/new-object prefixes
remain required implementation work, never silently reinterpreted permission.
"""
from copy import deepcopy
from batchweaponiser.fmod.fmod_instance_limit import validate_instance_limit_request
from batchweaponiser.fmod.fmod_instance_limit_transaction import build_instance_limit_state_contract
from batchweaponiser.fmod.fmod_authorization import validate_authorization_scope

REQUEST={'event','mixer','value','expected_current','expected_event_graph_sha256'}
LEGACY_CAP_FIELDS=frozenset({'maxVoices','maxInstances','instanceStealing'})


def require_instance_limit_build(contract):
    native = contract["project_identity"]
    if (tuple(native["version_tuple"]), native["build_number"]) not in {
            ((2, 3, 9), 155646), ((2, 3, 14), 164239), ((2, 3, 15), 168126)}:
        raise ValueError("Unsupported Studio build for physical instance limits")


def has_instance_limit(plan):
    return any(op.enabled and op.type=='set_event_max_voices' for op in plan.operations)


def has_legacy_instance_scalar(plan):
    return any(op.enabled and op.type=='set_property' and op.data.get('property') in LEGACY_CAP_FIELDS
        for op in plan.operations)


def bind_instance_limit_plan(plan,scope,adapter=None):
    enabled=[op for op in plan.operations if op.enabled]
    if len(enabled)!=1 or enabled[0].type!='set_event_max_voices':
        raise ValueError('Physical cap currently requires an isolated exact existing operation; mixed/new-Event prefixes are not yet qualified')
    operation=enabled[0]
    from batchweaponiser.fmod.fmod_plan import validate_offline
    errors,_=validate_offline(operation,set())
    if errors:
        raise ValueError('; '.join(errors))
    if set(operation.data)-REQUEST-{'declared_targets','touches_metadata','touches_disk'} or not REQUEST<=set(operation.data):
        raise ValueError('Physical cap requires exact Event/mixer/current/full graph hash; old maxVoices plans cannot migrate implicitly')
    request={key:deepcopy(operation.data[key]) for key in REQUEST}
    validate_instance_limit_request(request)
    if operation.data.get('touches_metadata') is not True or operation.data.get('touches_disk') is not False:
        raise ValueError('Physical cap normalized safety flags are incomplete')
    authority=validate_authorization_scope(plan,scope)
    result=dict(operation_id=operation.id,request=request,authorization_scope=authority,
        declared_targets=sorted([request['event'],request['mixer']]),
        native_qualified=False,public_execution_qualified=False,live_validation_required=adapter is None)
    if adapter is not None:
        state=None
        try:
            state=adapter.inspect_event_physical_state(request['event'],max_objects=10000)
            contract=build_instance_limit_state_contract(request,authority,state)
            require_instance_limit_build(contract)
        except Exception as exc:
            error=ValueError(str(exc));error.details=dict(phase='physical_instance_plan_binding',
                request=request,authorization_scope=authority,state=deepcopy(state),
                cause_type=type(exc).__name__,cause_details=deepcopy(getattr(exc,'details',None)))
            raise error from exc
        result.update(contract=contract,physical_state_sha256=state['physical_state_sha256'],
            reader_sha256=state['reader_sha256'])
    return result
