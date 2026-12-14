"""Offline event-folder routing into an explicit recipe, not playback routing.

No Studio access, path discovery, action inference, automatic folder creation or
authority. The normal template batch produces independently reviewed child plans.
"""
from __future__ import annotations

import copy
import unicodedata

from batchweaponiser.fmod.fmod_plan import is_plan_ref, is_safe_fmod_name
from batchweaponiser.fmod.fmod_templates import _bounded_json, _digest, expand_fmod_template_batch


def _alias_key(value):
    # Conservative ambiguity rejection only. Never rewrite requested names or
    # use this key to match a rule, resolve an object, or grant authority.
    return unicodedata.normalize('NFC', value).casefold()


def _name(value):
    if (type(value) is not str or not is_safe_fmod_name(value)
            or value in {'.', '..'} or value != value.strip()
            or not is_plan_ref('event:/' + value)):
        raise ValueError('routing names must be exact safe Event path components')
    return value


def _parent(value):
    if type(value) is not str or len(value) > 2048 or not value.startswith('event:/'):
        raise ValueError('routing parent must be an exact event:/ folder path')
    if value != 'event:/':
        for part in value[7:].split('/'):
            _name(part)
    return value


def _resolve_template_routes(definition: dict, routing: dict) -> dict:
    """Resolve explicit > prefix > default; reject ambiguities within a tier.

    Every requested event needs its own binding entry (an empty dict is valid
    when common bindings suffice). Names/parents are inserted only into the two
    declared parameters of exactly one create_event operation in the recipe.
    Per-event bindings explicitly override common values, never routed fields.
    """
    _bounded_json(routing)
    _bounded_json(definition)
    stored = type(definition) is dict and 'event_routing' in definition
    if stored:
        profile = definition['event_routing']
        required_profile = {'name_parameter', 'parent_parameter'}
        optional_profile = {'default_parent', 'explicit_routes', 'prefix_routes'}
        if (type(profile) is not dict
                or not required_profile <= set(profile) <= required_profile | optional_profile):
            raise ValueError('event_routing must contain only name/parent parameters and routing rules')
        if (type(routing) is not dict
                or not {'event_names', 'event_bindings'} <= set(routing)
                <= {'event_names', 'event_bindings', 'common_bindings'}):
            raise ValueError('a pinned event_routing profile cannot be overridden or redeclared at use time')
        routing = {**copy.deepcopy(profile), **copy.deepcopy(routing)}
    required = {'event_names', 'name_parameter', 'parent_parameter', 'event_bindings'}
    optional = {'default_parent', 'explicit_routes', 'prefix_routes', 'common_bindings'}
    if type(routing) is not dict or not required <= set(routing) <= required | optional:
        raise ValueError('routing requires event_names, name/parent_parameter and event_bindings')
    names = routing['event_names']
    if type(names) is not list or not 1 <= len(names) <= 100:
        raise ValueError('routing requires 1..100 exact event names')
    names = [_name(name) for name in names]
    if len({_alias_key(name) for name in names}) != len(names):
        raise ValueError('routing event names are duplicate or case aliases')
    name_key, parent_key = routing['name_parameter'], routing['parent_parameter']
    if (type(name_key) is not str or type(parent_key) is not str or name_key == parent_key
            or type(definition) is not dict or type(definition.get('parameters')) is not dict):
        raise ValueError('routing requires two distinct declared recipe parameters')
    parameters = definition['parameters']
    if (type(parameters.get(name_key)) is not dict or parameters[name_key].get('type') != 'name'
            or type(parameters.get(parent_key)) is not dict or parameters[parent_key].get('type') != 'ref'):
        raise ValueError('routing parameters must have name/ref types')
    raw_ops = definition.get('operations')
    if type(raw_ops) is not list or any(type(op) is not dict for op in raw_ops):
        raise ValueError('routing requires explicit recipe operations')
    creators = [op for op in raw_ops if op.get('type') == 'create_event']
    if (len(creators) != 1 or type(creators[0].get('data')) is not dict
            or creators[0]['data'].get('name') != {'$param': name_key}
            or creators[0]['data'].get('parent_folder') != {'$param': parent_key}):
        raise ValueError('routing must bind name and parent of exactly one recipe create_event')
    common = routing.get('common_bindings', {})
    per_event = routing['event_bindings']
    if (type(common) is not dict or type(per_event) is not dict or set(per_event) != set(names)
            or any(type(row) is not dict for row in per_event.values())):
        raise ValueError('routing needs exact per-event binding coverage')
    if any({name_key, parent_key} & set(row) for row in [common, *per_event.values()]):
        raise ValueError('bindings cannot override routed name/parent parameters')
    default = _parent(routing['default_parent']) if 'default_parent' in routing else None
    explicit, prefixes = routing.get('explicit_routes', []), routing.get('prefix_routes', [])
    for rules in (explicit, prefixes):
        if type(rules) is not list or len(rules) > 100:
            raise ValueError('routing rules must be lists of at most 100 items')
    for rule in explicit:
        if type(rule) is not dict or set(rule) != {'events', 'parent'}:
            raise ValueError('explicit route requires exactly events and parent')
        _parent(rule['parent'])
        if type(rule['events']) is not list or not 1 <= len(rule['events']) <= 100:
            raise ValueError('explicit route events must be a bounded nonempty list')
        checked = [_name(name) for name in rule['events']]
        if len({_alias_key(name) for name in checked}) != len(checked):
            raise ValueError('explicit route contains duplicate event names')
    for rule in prefixes:
        if (type(rule) is not dict or not {'prefix', 'parent'} <= set(rule) <= {'prefix', 'parent', 'group_index'}):
            raise ValueError('prefix route requires prefix/parent and optional group_index')
        _name(rule['prefix']); _parent(rule['parent'])
        if 'group_index' in rule and (type(rule['group_index']) is not int or not 0 <= rule['group_index'] < 100):
            raise ValueError('group_index must be an integer in 0..99')
    bindings, rows = [], []
    parent_spellings = {}
    for name in names:
        matches = [(i, rule) for i, rule in enumerate(explicit) if name in rule['events']]
        tier = 'explicit'
        if not matches:
            matches = [(i, rule) for i, rule in enumerate(prefixes) if name.startswith(rule['prefix'])]
            tier = 'prefix'
        if len(matches) > 1:
            raise ValueError('ambiguous ' + tier + ' routes for ' + name)
        if matches:
            index, rule = matches[0]
            parent = rule['parent']
            if tier == 'prefix' and 'group_index' in rule:
                tokens = name[len(rule['prefix']):].split('_')
                group = rule['group_index']
                if group >= len(tokens):
                    raise ValueError('missing prefix group token for ' + name)
                parent = _parent(parent.rstrip('/') + '/' + _name(tokens[group]))
        else:
            tier, index, parent = 'default', None, default
            if parent is None:
                raise ValueError('no explicit, prefix or default route for ' + name)
        # Different casing of any shared folder prefix is ambiguous on Studio.
        parts = parent[7:].split('/') if parent != 'event:/' else []
        for size in range(1, len(parts) + 1):
            path = 'event:/' + '/'.join(parts[:size])
            prior = parent_spellings.setdefault(_alias_key(path), path)
            if prior != path:
                raise ValueError('routed folders have conflicting case spellings')
        rows.append({'name': name, 'parent': parent, 'event_path': parent.rstrip('/') + '/' + name,
                     'rule_kind': tier, 'rule_index': index})
        bindings.append({**copy.deepcopy(common), **copy.deepcopy(per_event[name]),
                         name_key: name, parent_key: parent})
    event_paths = {_alias_key(row['event_path']) for row in rows}
    if event_paths & set(parent_spellings):
        raise ValueError('a routed Event would also be required as an EventFolder')
    return {'bindings_batch': bindings, 'routes': rows, 'rules': copy.deepcopy(routing),
            'stored_profile': stored}


def validate_profile_bindings(definition: dict, bindings_batch: list[dict]) -> None:
    """Enforce a recipe's pinned routing for every expansion path, without recursion.

    Stored rules are recipe data, never authority. Even manual bindings must
    agree with them. Full batches also retain cross-event alias/namespace checks.
    """
    profile = definition['event_routing']
    if (type(profile) is not dict or type(profile.get('name_parameter')) is not str
            or type(profile.get('parent_parameter')) is not str):
        raise ValueError('event_routing requires exact name/parent parameters')
    name_key, parent_key = profile['name_parameter'], profile['parent_parameter']
    if any(name_key not in row or parent_key not in row for row in bindings_batch):
        raise ValueError('profile expansion is missing routed name/parent bindings')
    names = [row[name_key] for row in bindings_batch]
    # Validate names before using them as dictionary keys; do not coerce JSON.
    for name in names: _name(name)
    routing = {'event_names': names, 'event_bindings': {
        row[name_key]: {key: value for key, value in row.items() if key not in {name_key, parent_key}}
        for row in bindings_batch}}
    resolved = _resolve_template_routes(definition, routing)
    if resolved['bindings_batch'] != bindings_batch:
        raise ValueError('manual template bindings do not match the pinned event_routing destinations')


def route_template_bindings(definition: dict, routing: dict) -> dict:
    """Expand explicit rules or a pinned profile into independently reviewed plans."""
    resolved = _resolve_template_routes(definition, routing)
    bindings = resolved['bindings_batch']
    # Validate all substitutions and aggregate amplification budgets before any
    # partial rows can leave this function. No single child grants authority.
    batch = expand_fmod_template_batch(definition, bindings)
    receipt = {'rules': resolved['rules'], 'routes': resolved['routes'],
               'template_sha256': batch['template_sha256'],
               'bindings_batch_sha256': batch['bindings_batch_sha256'],
               'authorization_included': False, 'live_validation_required': True,
               'folder_creation_inferred': False, 'playback_action_inferred': False}
    if resolved['stored_profile']:
        receipt.update(stored_profile=True, profile_sha256=_digest(definition['event_routing']))
    receipt['routing_sha256'] = _digest(receipt)
    return {'bindings_batch': bindings, 'routing_receipt': receipt}
