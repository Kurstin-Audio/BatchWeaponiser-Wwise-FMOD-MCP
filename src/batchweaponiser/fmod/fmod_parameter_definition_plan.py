"""Public plan vocabulary for parameter definition creation.

`create_parameter_definition` is registered in `FMOD_OPERATION_SPECS` for
offline planning and the private coordinator path. That table membership is
not the hashed private intent's `operation_registered` flag. The flag stays
false because the hashed intent is not itself a write, authoring, native, or
release grant. Public Apply may now dispatch through the private coordinator;
production still uses an unqualified native port until live Studio evidence
exists. That is a layered gate, not a missing source path.
"""
import hashlib
import json

from batchweaponiser.fmod.fmod_parameter_definition_intent import normalize_parameter_definition_intent
from batchweaponiser.fmod.fmod_plan import make_fmod_plan, validate_offline




def has_parameter_definition_operation(plan):
    """True when an enabled create_parameter_definition is present."""
    return any(op.enabled and op.type == 'create_parameter_definition' for op in plan.operations)


def parameter_definition_is_exclusive(plan):
    """True when the only enabled operation is create_parameter_definition."""
    enabled = [op for op in plan.operations if op.enabled]
    return len(enabled) == 1 and enabled[0].type == 'create_parameter_definition'

def validate_parameter_definition_plan_data(data):
    """Accept a raw request or the hashed private intent; never raise authority flags."""
    if type(data) is not dict or any(type(key) is not str for key in data):
        raise ValueError('Exact parameter definition plan data required')
    if data.get('schema') == 'private_parameter_definition_intent_v1':
        if any(data.get(key) is not False for key in (
                'authoring_authorized', 'operation_registered', 'native_qualified', 'release_authorized')):
            raise ValueError('Parameter definition plan cannot grant authoring, operation admission or native qualification')
        # Planning may attach derived declared_targets/touches_* fields. They
        # are not part of the hashed private intent preimage.
        body = {key: value for key, value in data.items()
            if key not in {'intent_sha256', 'declared_targets', 'touches_metadata', 'touches_disk'}}
        encoded = json.dumps(body, sort_keys=True, separators=(',', ':'), ensure_ascii=True,
            allow_nan=False).encode('ascii')
        if data.get('intent_sha256') != hashlib.sha256(encoded).hexdigest():
            raise ValueError('Parameter definition intent hash mismatch')
        return {**body, 'intent_sha256': data['intent_sha256']}
    return normalize_parameter_definition_intent(data)


def draft_parameter_definition_operation(request, *, operation_id='parameter_definition'):
    """Wrap a reviewed intent as one public plan operation without Apply admission."""
    if type(operation_id) is not str or not operation_id:
        raise ValueError('Exact parameter definition operation id required')
    intent = normalize_parameter_definition_intent(request)
    return dict(id=operation_id, type='create_parameter_definition', enabled=True, data=intent)


def draft_parameter_definition_plan(request, *, title='FMOD parameter definition plan'):
    operation = draft_parameter_definition_operation(request)
    return make_fmod_plan(
        'Create a new FMOD parameter definition from a reviewed private intent',
        [operation], title=title)


def validate_parameter_definition_plan(plan):
    """Structural offline validation only; not live identity, Token or Apply."""
    errors = []
    prior = set()
    for op in plan.operations:
        found, _warnings = validate_offline(op, prior)
        errors.extend(found)
        if op.enabled and op.type == 'create_parameter_definition':
            prior.add('op:' + op.id)
    if errors:
        raise ValueError('; '.join(errors))
    return plan


def parameter_definition_intent_from_plan(plan):
    """Read the unique reviewed intent from a validated plan. Not a write grant."""
    operations = [op for op in plan.operations if op.enabled and op.type == 'create_parameter_definition']
    if len(operations) != 1:
        raise ValueError('Exactly one enabled create_parameter_definition operation required')
    return validate_parameter_definition_plan_data(operations[0].data)
