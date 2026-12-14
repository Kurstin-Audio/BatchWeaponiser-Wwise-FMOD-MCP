"""Reciprocal ownership for an existing instrument's typed reference edit.

Supports sheet instruments and nested MultiSound/Scatterer playlist entries.
Following objectBeingModulated or another reference is never ownership.
PlayPercentage.sound is non-owning only after its complete reciprocal child,
weight and MultiSound membership proof; contradictory inverses never disappear.
"""
from batchweaponiser.fmod.fmod_scalars import require_complete_graph, _require_sheet_instrument_placement, playlist_sound_order


def reference_ownership(graph, target_id):
    return _reference_ownership_core(require_complete_graph(graph), target_id)


def _reference_ownership_core(core, target_id):
    """Private normalized-core proof; callers must already verify full graph CAS."""
    nodes = {node["id"]: node for node in core["nodes"]}
    edges = core["edges"]
    def targets(source, field):
        return [e["target"] for e in edges if e["source"] == source and e["relationship"] == field]
    def incoming(target):
        weights = targets(target, 'playPercentage')
        inverse = [e['source'] for e in edges if e['target'] == target and e['relationship'] == 'sound'
                   and nodes[e['source']]['entity'] == 'PlayPercentage']
        if weights or inverse:
            owners = targets(target, 'owner')
            if (nodes[target]['entity'] not in {'SingleSound', 'EventSound', 'MultiSound'} or len(weights) != 1
                    or inverse != weights or len(owners) != 1 or nodes[owners[0]]['entity'] != 'MultiSound'):
                raise ValueError('playlist weight inverse has ambiguous child or owner')
            weight, parent = weights[0], owners[0]
            parents = [(e['source'], e['relationship']) for e in edges if e['target'] == weight
                       and e['relationship'] in {'playPercentages', 'playPercentage'}]
            if (nodes[weight]['entity'] != 'PlayPercentage' or targets(weight, 'owner') != [parent]
                    or targets(weight, 'sound') != [target] or targets(parent, 'playPercentages').count(weight) != 1
                    or sorted(parents) != sorted([(parent, 'playPercentages'), (target, 'playPercentage')])):
                raise ValueError('playlist weight inverse is not uniquely reciprocal')
        return [(e["source"], e["relationship"]) for e in edges
                if e["target"] == target and e["relationship"] in {"modules", "sounds", "sound"}
                and not (e['relationship'] == 'sound' and e['source'] in inverse)]
    chain = []; seen = set(); id = target_id
    while True:
        if id in seen or len(seen) >= 64 or id not in nodes:
            raise ValueError("reference ownership is cyclic, missing or exceeds its limit")
        seen.add(id)
        node = nodes[id]
        if node["entity"] not in {"SingleSound", "EventSound", "MultiSound", "SoundScatterer"}:
            raise ValueError("reference ownership has an unsupported instrument/container type")
        owners, scatterers = targets(id, "owner"), targets(id, "scattererOwner")
        tracks, sheets = targets(id, "audioTrack"), targets(id, "parameter")
        if owners or scatterers:
            if tracks or sheets or (owners and scatterers):
                raise ValueError("reference instrument has conflicting ownership placements")
            parent_ids = owners or scatterers
            if len(parent_ids) != 1:
                raise ValueError("reference instrument needs one reciprocal owner")
            parent = parent_ids[0]
            if owners:
                if nodes[parent]["entity"] != "MultiSound":
                    raise ValueError("playlist owner must be MultiSound")
                field = "sounds"
            else:
                if node["entity"] != "MultiSound" or nodes[parent]["entity"] != "SoundScatterer":
                    raise ValueError("scatterer ownership must connect MultiSound and SoundScatterer")
                field = "sound"
            if targets(parent, field).count(id) != 1 or incoming(id) != [(parent, field)]:
                raise ValueError("reference instrument lacks unique reciprocal owner membership")
            entry={"id": id, "entity": node["entity"], "path":node['path'], "parent": parent, "relationship": field}
            weights = targets(id, 'playPercentage')
            if weights:
                weight = nodes[weights[0]]
                entry['playlist_weight'] = {key: weight[key] for key in ('id', 'entity', 'path')}
                entry['playlist_weight'].update(owner=parent, sound=id)
            if node['entity']=='MultiSound':entry['playlist_sound_ids']=playlist_sound_order(core,id)
            chain.append(entry)
            id = parent
            continue
        _require_sheet_instrument_placement(core, id)
        chain.append({"id": id, "entity": node["entity"], "path":node['path'], "event": core["event"]["id"],
                      "track": tracks[0], "sheet": sheets[0], "sheet_entity": nodes[sheets[0]]["entity"]})
        if node['entity']=='MultiSound':chain[-1]['playlist_sound_ids']=playlist_sound_order(core,id)
        return chain
