"""Read-only playlist evidence, not a random-weight or ownership contract.

All declared relationships come from the fixed reachable reader. In particular,
do not replace selection weights with triggerProbability or infer enum meanings
from numbers. A reachable container can belong to another referenced Event.
"""
from copy import deepcopy
import json

from batchweaponiser.fmod.fmod_path_preservation import GUID, digest, normalize_preservation_graph


def normalize_playlist_graph(payload, *, reader_sha256, ref):
    result = {"complete": False, "playlist_sha256": None, "graph_sha256": None,
              "graph": deepcopy(payload), "containers": [], "problems": [],
              "truncated": False, "executable": False,
              "coverage": "all-declared-reachable-relationships",
              "ownership_verified": False, "weight_semantics_verified": False}
    try:
        if (type(payload) is not dict or type(payload.get("schema")) is not int
                or payload["schema"] != 1 or type(payload.get("problems")) is not list
                or any(type(p) is not str for p in payload["problems"])
                or type(payload.get("truncated")) is not bool):
            raise ValueError("playlist graph schema/completeness is unreadable")
        result["truncated"] = payload["truncated"]
        result["problems"].extend(payload["problems"])
        if len(json.dumps(payload, ensure_ascii=True, allow_nan=False).encode("utf-8")) > 4 * 1024**2:
            raise ValueError("playlist graph serialized budget exceeded")
        roots = payload.get("roots")
        if (type(roots) is not list or len(roots) != 1 or type(roots[0]) is not str
                or not GUID.fullmatch(roots[0])):
            raise ValueError("playlist inspection requires one exact Event root")
        graph = normalize_preservation_graph(payload, reader_sha256=reader_sha256, expected_roots=roots)
        result["graph"] = graph
        if not graph["reachable_complete"]:
            result["problems"].extend(graph["problems"])
            raise ValueError("playlist reachable graph is incomplete")
        nodes = {row["id"]: row for row in graph["nodes"]}
        if len({identifier.lower() for identifier in nodes}) != len(nodes):
            raise ValueError("playlist graph has case-aliased GUIDs")
        root = nodes[roots[0]]
        if (root["entity"] != "Event" or type(ref) is not str
                or (GUID.fullmatch(ref) and roots[0].lower() != ref.lower())
                or (not GUID.fullmatch(ref) and root["path"] != ref)):
            raise ValueError("playlist graph root does not match the requested Event")
        result["event"] = {"id": root["id"], "path": root["path"]}
        def one(node, field, expected):
            link = node["relationships"].get(field)
            if (link is None or link["cardinality"] != "ToOne"
                    or link["destinations"] != [expected]):
                raise ValueError("playlist reciprocal relationship disagrees: " + node["id"] + "." + field)

        for row in graph["nodes"]:
            if row["entity"] not in {"MultiSound", "SoundScatterer"}:
                continue
            playlist = row
            if row["entity"] == "SoundScatterer":
                sound = row["relationships"].get("sound")
                if sound is None or sound["cardinality"] != "ToOne" or len(sound["destinations"]) != 1:
                    raise ValueError("Scatterer internal MultiSound is unreadable: " + row["id"])
                playlist = nodes[sound["destinations"][0]]
                if playlist["entity"] != "MultiSound":
                    raise ValueError("Scatterer sound destination is not MultiSound: " + row["id"])
                one(playlist, "scattererOwner", row["id"])
            relation = playlist["relationships"].get("sounds")
            if relation is None or relation["cardinality"] != "ToMany":
                raise ValueError("container playlist membership is unreadable: " + row["id"])
            entries = []
            linked_weights = set()
            for index, identifier in enumerate(relation["destinations"]):
                entry = nodes[identifier]
                one(entry, "owner", playlist["id"])
                percentage = None
                weight_link = entry["relationships"].get("playPercentage")
                if weight_link is not None:
                    if weight_link["cardinality"] != "ToOne":
                        raise ValueError("playPercentage must be a ToOne relationship")
                    if weight_link["destinations"]:
                        weight = nodes[weight_link["destinations"][0]]
                        if weight["entity"] != "PlayPercentage":
                            raise ValueError("playPercentage destination has an unexpected type")
                        one(weight, "sound", identifier)
                        one(weight, "owner", playlist["id"])
                        linked_weights.add(weight["id"])
                        # Preserve the raw value; an absent/default percentage
                        # is not permission to invent equal selection weights.
                        percentage = {"id": weight["id"], "properties": deepcopy(weight["properties"]),
                                      "relationships": deepcopy(weight["relationships"])}
                entries.append({"id": identifier, "entity": entry["entity"],
                    "index": index if relation["ordered"] else None,
                    "play_percentage": percentage,
                    "properties": deepcopy(entry["properties"]),
                    "relationships": deepcopy(entry["relationships"])})
            weight_pool = playlist["relationships"].get("playPercentages")
            if weight_pool is None:
                if linked_weights:
                    raise ValueError("playlist playPercentages membership is missing: " + playlist["id"])
            elif (weight_pool["cardinality"] != "ToMany"
                    or set(weight_pool["destinations"]) != linked_weights):
                raise ValueError("playlist playPercentages membership disagrees: " + playlist["id"])
            result["containers"].append({"id": row["id"], "entity": row["entity"],
                "playlist_id": playlist["id"], "playlist_properties": deepcopy(playlist["properties"]),
                "ordered": relation["ordered"], "properties": deepcopy(row["properties"]),
                "relationships": deepcopy(row["relationships"]), "entries": entries})
        result["complete"] = True
        result["playlist_sha256"] = digest({"schema": 1, "ref": ref,
            "preservation_sha256": graph["preservation_sha256"]})
    except (AttributeError, KeyError, TypeError, ValueError, RecursionError) as exc:
        result["problems"].append(str(exc))
    result["problems"] = sorted(set(result["problems"]))
    return result
