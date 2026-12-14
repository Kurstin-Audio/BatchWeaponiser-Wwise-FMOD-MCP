"""Pure new-parameter intent, NOT an operation, authorization or SDK admission.

Existing definitions cannot be edited or adopted through this contract. The
future writer still needs independent scope, live parent/namespace CAS and
complete owned-creation/rollback proof. No adapter or Studio access here.

`operation_registered=False` is a hash-stable private-intent admission flag.
It does not mean the type is absent from public plan vocabulary. Plan-table
membership lives on `FMOD_OPERATION_SPECS` and is a different layer; this flag
must stay false because the hashed intent is not a write, Apply, or native grant.
"""
import hashlib
import json
import math
import re

from batchweaponiser.fmod.fmod_plan import is_safe_fmod_name

_GUID=re.compile(r'\{[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}\}\Z')
_HASH=re.compile(r'[0-9a-f]{64}\Z')
_COMMON={'parameter_path','parent_ref','parent_path','parent_namespace_sha256','parameter_type','is_global'}
_NUMERIC={'minimum','maximum','initial_value'}
_LABELED={'enumeration_labels','initial_label'}
_SDK_TYPES={'UserContinuous':'User','UserDiscrete':'UserDiscrete','UserEnumeration':'UserEnumeration'}


def _path(value):
    if type(value) is not str or not value.startswith('parameter:/'):
        raise ValueError('Exact parameter:/ path required')
    suffix=value[len('parameter:/'):]
    if suffix and any(part in ('.','..') or not is_safe_fmod_name(part)
            or any(char in '<>:|?*' or 0xD800<=ord(char)<=0xDFFF for char in part)
            for part in suffix.split('/')):
        raise ValueError('Exact parameter path contains an unsafe or empty name')
    return value


def _number(value,discrete):
    if type(value) not in (int,float) or discrete and type(value) is not int:
        raise ValueError('Exact numeric parameter value required; discrete values must be integers')
    try:normalized=float(value)
    except (OverflowError,ValueError):raise ValueError('Finite exactly representable parameter value required') from None
    if not math.isfinite(normalized) or type(value) is int and normalized!=value:
        raise ValueError('Finite exactly representable parameter value required')
    return value if discrete else normalized


def normalize_parameter_definition_intent(spec):
    """Return a detached canonical intent; its hash is never a write grant."""
    if type(spec) is not dict or any(type(key) is not str for key in spec):
        raise ValueError('Exact literal parameter definition object required')
    kind=spec.get('parameter_type')
    if type(kind) is not str or kind not in _SDK_TYPES:
        raise ValueError('Explicit supported user parameter type required')
    expected=_COMMON|(_LABELED if kind=='UserEnumeration' else _NUMERIC)
    if set(spec)!=expected:
        raise ValueError('Complete exact parameter definition fields required')
    target=_path(spec['parameter_path']);parent=_path(spec['parent_path'])
    if target=='parameter:/':raise ValueError('New parameter needs an exact leaf path')
    parent_prefix=parent if parent.endswith('/') else parent+'/'
    name=target[len(parent_prefix):] if target.startswith(parent_prefix) else ''
    if not name or '/' in name or not is_safe_fmod_name(name):
        raise ValueError('New parameter must be an exact direct child of the declared existing parent')
    ref=spec['parent_ref'];digest=spec['parent_namespace_sha256']
    if type(ref) is not str or not _GUID.fullmatch(ref):raise ValueError('Exact existing parent GUID required')
    if type(digest) is not str or not _HASH.fullmatch(digest):raise ValueError('Complete parent namespace CAS hash required')
    if type(spec['is_global']) is not bool:raise ValueError('Explicit boolean global/local selection required')
    if kind=='UserEnumeration':
        labels=spec['enumeration_labels'];initial=spec['initial_label']
        if (type(labels) is not list or not labels or any(type(label) is not str or not label
                or any(ord(char)<32 or ord(char)==127 or 0xD800<=ord(char)<=0xDFFF for char in label) for label in labels)):
            raise ValueError('Complete nonempty literal enumeration labels required')
        if len(set(labels))!=len(labels):raise ValueError('Enumeration labels must be unique without normalization')
        if type(initial) is not str or initial not in labels:raise ValueError('Exact existing initial label required')
        minimum=0;maximum=len(labels);initial_value=labels.index(initial)
        labels=list(labels)
    else:
        discrete=kind=='UserDiscrete'
        minimum,maximum,initial_value=(_number(spec[key],discrete) for key in ('minimum','maximum','initial_value'))
        if not minimum<maximum or not minimum<=initial_value<=maximum:
            raise ValueError('Parameter needs increasing bounds and an in-range default')
        labels=[]
    definition=dict(parameter_type=kind,is_global=spec['is_global'],minimum=minimum,maximum=maximum,
        initial_value=initial_value,enumeration_labels=labels)
    intent=dict(schema='private_parameter_definition_intent_v1',parameter_path=target,name=name,
        parent_ref=ref.lower(),parent_path=parent,parent_namespace_sha256=digest,definition=definition,
        sdk_parameter_type=_SDK_TYPES[kind],
        authoring_authorized=False,operation_registered=False,native_qualified=False,release_authorized=False)
    encoded=json.dumps(intent,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode('ascii')
    return {**intent,'intent_sha256':hashlib.sha256(encoded).hexdigest()}
