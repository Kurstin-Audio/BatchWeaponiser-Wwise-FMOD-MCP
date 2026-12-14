"""Whole-set initialization of new playlist percentages, not a playback-mode enum."""
from __future__ import annotations

import math

from batchweaponiser.fmod.fmod_plan import is_operation_ref, is_plan_ref
from batchweaponiser.fmod.fmod_path_preservation import GUID


def validate_weight_entries(entries, *, operation_refs=True):
    if type(entries) is not list or not 1 <= len(entries) <= 500:
        raise ValueError('playlist weights require 1..500 complete entries')
    seen = set(); total = 0.0
    for row in entries:
        if type(row) is not dict or set(row) != {'sound', 'percentage'}:
            raise ValueError('each weight requires only sound and percentage')
        ref, value = row['sound'], row['percentage']
        if not is_plan_ref(ref) or (operation_refs and not is_operation_ref(ref)) or ref in seen:
            raise ValueError('weight sound must be a unique prior creation reference')
        seen.add(ref)
        try:
            valid = type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 100
        except OverflowError:
            valid = False
        if not valid:
            raise ValueError('percentage must be a finite number in 0..100')
        # Deliberate binary64 left-to-right addition, matching the fixed JS.
        # No hidden redistribution, tolerance, rounding or equal-weight default.
        total += float(value)
    if total != 100.0:
        raise ValueError('complete explicit playlist percentages must sum exactly to 100')
    return entries


def validate_playlist_weight_semantics(plan):
    enabled = [op for op in plan.operations if op.enabled]
    if any(op.type == 'set_playlist_weights' for op in enabled):
        from batchweaponiser.fmod.fmod_plan import FMOD_MUTATING_OPERATION_TYPES
        from batchweaponiser.fmod.fmod_playlist_modes import playlist_edit_operation
        if any(op.type in FMOD_MUTATING_OPERATION_TYPES and not playlist_edit_operation(op) for op in enabled):
            raise ValueError('existing weight vector plans cannot mix other write families')
    created = {}; members = {}; configured = set()
    for op in enabled:
        d = op.data
        if op.type == 'add_timeline_multi_instrument':
            created['op:' + op.id] = op.type
            members['op:' + op.id] = set()
        elif op.type == 'add_playlist_single_sound':
            parent = d.get('container')
            if parent in configured:
                raise ValueError('cannot append playlist entries after its complete weight contract')
            if parent in members:
                members[parent].add('op:' + op.id)
        elif op.type == 'initialize_playlist_weights':
            parent = d.get('container')
            if parent not in created or parent in configured:
                raise ValueError('weight initialization requires one prior new MultiSound and cannot repeat')
            entries = validate_weight_entries(d.get('entries'))
            if {row['sound'] for row in entries} != members[parent]:
                raise ValueError('weight contract must cover every new playlist entry exactly once')
            configured.add(parent)
    return configured, set(created)


def validate_weight_receipt(data, receipt, *, prior_created_ids=()):
    """Check the complete fixed-call reply, not a boolean success alone."""
    def guid(value):
        if type(value) is not str or not GUID.fullmatch(value):
            raise ValueError('weight receipt requires exact GUID identities')
        return value.lower()
    if type(receipt) is not dict or set(receipt) != {'container', 'created', 'entries', 'modeChanged'}:
        raise ValueError('weight receipt has missing or unexpected fields')
    if receipt['modeChanged'] is not False or guid(receipt['container']) != guid(data['container']):
        raise ValueError('weight receipt changed modes or identifies another container')
    entries, created = receipt['entries'], receipt['created']
    if type(entries) is not list or type(created) is not list or len(entries) != len(data['entries']) or len(created) != len(entries):
        raise ValueError('weight receipt does not cover the complete creation set')
    weights = []
    forbidden = {guid(ref) for ref in prior_created_ids} | {guid(data['container'])}
    forbidden.update(guid(row['sound']) for row in data['entries'])
    for expected, actual in zip(data['entries'], entries):
        if type(actual) is not dict or set(actual) != {'sound', 'weight', 'percentage'}:
            raise ValueError('weight receipt entry has unexpected fields')
        if (guid(actual['sound']) != guid(expected['sound']) or type(actual['percentage']) not in (int, float)
                or actual['percentage'] != expected['percentage']):
            raise ValueError('weight receipt differs from the reviewed percentage vector')
        weights.append(guid(actual['weight']))
    if len(set(weights)) != len(weights) or set(weights) & forbidden:
        raise ValueError('weight receipt reuses a previous or duplicated identity')
    ids = []
    for record in created:
        if type(record) is not dict or record.get('entity') != 'PlayPercentage' or record.get('isValid') is not True:
            raise ValueError('weight creation receipt has the wrong entity or liveness')
        ids.append(guid(record.get('id')))
    if len(set(ids)) != len(ids) or set(ids) != set(weights):
        raise ValueError('weight receipt created records do not match the assigned weights')
    return receipt
