"""Exact incoming relationship projection for new-only EventSound plans.

Pure validation, not write authorization or object ownership discovery. Inputs
must be complete normalized graphs and independently bound creation receipts.
"""
from batchweaponiser.fmod.fmod_path_preservation import GUID


ENTITIES = {
    'create_event_folder': 'EventFolder', 'create_event': 'Event',
    'create_timeline_track': 'GroupTrack', 'add_timeline_event_instrument': 'EventSound',
    'add_timeline_multi_instrument': 'MultiSound', 'add_timeline_programmer_sound': 'ProgrammerSound',
    'add_playlist_single_sound': 'SingleSound',
}


def verify_creation_relationships(plan, before_nodes, after_nodes, namespace_nodes, created_refs, audio_bindings):
    result = {'passed': False, 'changes': [], 'problems': [],
              'coverage': 'existing-relationships-exact-new-only-incoming-delta'}
    try:
        def guid(value):
            if type(value) is not str or not GUID.fullmatch(value):
                raise ValueError('Exact relationship GUID required')
            return value.lower()
        def index(nodes):
            values = {guid(node['id']): node for node in nodes}
            if len(values) != len(nodes): raise ValueError('Duplicate graph GUID')
            return values
        old, new = index(before_nodes), index(after_nodes)
        if not old: raise ValueError('Empty pre-write graph')
        paths = {}
        for node in namespace_nodes:
            path = node['path']
            if path in paths: raise ValueError('Ambiguous namespace path')
            paths[path] = guid(node['id'])
        refs = {key: guid(value) for key, value in created_refs.items()}
        if len(set(refs.values())) != len(refs) or set(refs.values()) & set(old):
            raise ValueError('Creation receipts reuse existing or duplicate GUIDs')
        allowed = {}
        def node(identifier, entity):
            value = new.get(identifier)
            if not value or value['entity'] != entity: raise ValueError('Creation entity missing or mismatched')
            return value
        def one(value, field):
            rel = value['relationships'][field]
            if rel['cardinality'] != 'ToOne' or len(rel['destinations']) != 1:
                raise ValueError('Expected exact reciprocal ToOne ' + field)
            return guid(rel['destinations'][0])
        def addition(parent, relation, child, entity):
            if parent not in old: return
            if old[parent]['entity'] not in entity: raise ValueError('Unauthorized existing parent type')
            targets = allowed.setdefault((parent, relation), [])
            if child in targets: raise ValueError('Duplicate incoming relationship projection')
            targets.append(child)
        # Read-only verification has no creation receipt and introduces no
        # relationship delta. Its execution result is checked by the pipeline.
        enabled = [op for op in plan.operations if op.enabled and op.type != 'verify']
        from batchweaponiser.fmod.fmod_modulator_factories import (
            ADD_MODULATOR_OPERATION,
            modulator_factory_plan_on_proved_surfaces,
            proved_modulator_factory_surface,
        )
        modulator_ops = [op for op in enabled if op.type == ADD_MODULATOR_OPERATION]
        creation_ops = [op for op in enabled if op.type != ADD_MODULATOR_OPERATION]
        if modulator_ops and modulator_factory_plan_on_proved_surfaces(plan) is not True:
            raise ValueError('Mixed or unsupported creation operation')
        if set(refs) != {'op:' + op.id for op in enabled}:
            raise ValueError('Incomplete or surplus creation receipts')
        mixers = set()
        expected_mods = {}
        for op in modulator_ops:
            if proved_modulator_factory_surface(op, plan=plan) != 'this_plan_event_sound':
                raise ValueError('Mixed or unsupported creation operation')
            typ = op.data.get('modulator_type')
            identifier = refs['op:' + op.id]
            obj = node(identifier, typ)
            owner_id = refs.get(op.data.get('instrument'))
            if not owner_id:
                raise ValueError('Modulator owner receipt is missing')
            owner = new.get(owner_id)
            if not owner or owner['entity'] != 'EventSound' or owner_id in old:
                raise ValueError('Modulator owner is not this-plan EventSound')
            if one(obj, 'objectBeingModulated') != owner_id:
                raise ValueError('Modulator objectBeingModulated differs from this-plan EventSound')
            expected_mods.setdefault(owner_id, []).append(identifier)
        for owner_id, mod_ids in expected_mods.items():
            rel = new[owner_id]['relationships']['modulators']
            if rel['cardinality'] != 'ToMany' or rel['ordered'] is not False:
                raise ValueError('EventSound.modulators is not the official unordered ToMany contract')
            right = [guid(x) for x in rel['destinations']]
            if set(right) != set(mod_ids) or len(right) != len(set(right)):
                raise ValueError('EventSound.modulators does not match this-plan modulator receipts exactly')
        for op in creation_ops:
            if op.type not in ENTITIES: raise ValueError('Mixed or unsupported creation operation')
            identifier = refs['op:' + op.id]
            obj = node(identifier, ENTITIES[op.type])
            if op.type in {'create_event_folder', 'create_event'}:
                parent_ref = op.data['parent_folder']
                parent = refs.get(parent_ref) or paths.get(parent_ref)
                if parent is None and GUID.fullmatch(str(parent_ref)): parent = guid(parent_ref)
                if not parent or one(obj, 'folder') != parent:
                    raise ValueError('Creation folder differs from reviewed parent')
                addition(parent, 'items', identifier, {'MasterEventFolder', 'EventFolder'})
            if op.type == 'create_event':
                mixer = one(obj, 'mixerInput')
                if mixer in old or mixer in mixers or mixer in refs.values():
                    raise ValueError('New Event reused a MixerInput')
                mixers.add(mixer)
                inp = node(mixer, 'MixerInput')
                if one(inp, 'event') != identifier: raise ValueError('MixerInput owner mismatch')
                output = one(inp, 'output')
                masters = [key for key, value in old.items() if value['entity'] == 'MixerMaster']
                if masters != [output]: raise ValueError('Default routing is not the unique existing MixerMaster')
                addition(output, 'input', mixer, {'MixerMaster'})
            if op.type == 'add_playlist_single_sound':
                audio = guid(audio_bindings[op.data['audio_file']])
                node(audio, 'AudioFile')
                if one(obj, 'audioFile') != audio: raise ValueError('Audio binding changed')
                addition(audio, 'sounds', identifier, {'AudioFile'})
        for identifier, expected in sorted(old.items()):
            observed = new.get(identifier)
            if observed is None: raise ValueError('Pre-existing graph node disappeared')
            before, after = expected['relationships'], observed['relationships']
            if set(before) != set(after): raise ValueError('Pre-existing relationship schema changed')
            for field, relation in before.items():
                actual = after[field]
                extra = allowed.get((identifier, field), [])
                good = all(relation[key] == actual[key] for key in ('cardinality', 'ordered'))
                left = [guid(x) for x in relation['destinations']]
                right = [guid(x) for x in actual['destinations']]
                good = good and len(left) == len(set(left)) and len(right) == len(set(right))
                good = good and not (set(extra) & set(left)) and set(right) == set(left) | set(extra)
                if extra: good = good and relation['cardinality'] == 'ToMany'
                if relation['ordered']:
                    good = good and [x for x in right if x not in extra] == left
                if not good:
                    result['changes'].append({'id': identifier, 'relationship': field,
                        'before': relation, 'after': actual, 'allowed_additions': extra})
        if result['changes']: raise ValueError('Undeclared existing relationship changes')
        result['passed'] = True
    except Exception as exc:
        result['problems'].append(str(exc))
    return result
