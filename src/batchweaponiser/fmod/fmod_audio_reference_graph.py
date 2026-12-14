"""Read-only reachable AudioFile references, not a complete external-use policy.

Reuse the fixed preservation reader; cross-check its audio nodes/edges against
the independently collected typed census. Unknown reference roles are retained,
not granted write permission or interpreted as ownership. Property-backed paths
(including AudioTable sources and external runtime files) need separate policy.
"""
from copy import deepcopy
import json

from batchweaponiser.fmod.fmod_audio_consumers import ConsumerInspectionError, _guid, normalize_audio_consumers
from batchweaponiser.fmod.fmod_path_preservation import normalize_preservation_graph
from batchweaponiser.fmod.fmod_source_sync import _hash, _key
from batchweaponiser.fmod.fmod_source_sync_authorization import _digest, _relative


def validated_audio_census(evidence):
    if type(evidence) is not dict:
        raise ValueError("reference inspection requires the typed audio census")
    verified = normalize_audio_consumers(evidence, reader_sha256=evidence.get("reader_sha256"),
                                         assets_root=evidence.get("assets_root"))
    if (verified["single_sound_consumers_complete"] is not True
            or verified["consumer_sha256"] != evidence.get("consumer_sha256")):
        raise ConsumerInspectionError("reference inspection census is incomplete or changed", verified)
    return verified


def audio_reference_roots(evidence):
    census = validated_audio_census(evidence)
    # The workspace brings in reachable non-instrument relationships, while
    # explicit AudioFile roots also cover assets outside that reachable set.
    return sorted({census["workspace_id"], *(row["id"] for row in census["audio_files"])})


def _asset_registry_memberships(nodes, census):
    """Verify registry inverses, not physical subfolder placement or permission."""
    workspace = nodes[census["workspace_id"]]
    registries = {key: row for key, row in nodes.items() if row["entity"] == "MasterAssetFolder"}
    def one(row, field, target):
        relation = row["relationships"].get(field)
        return (relation is not None and relation["cardinality"] == "ToOne"
                and relation["destinations"] == [target])
    declared = {key: [] for key in registries}
    for audio in census["audio_files"]:
        row = nodes[audio["id"]]
        relation = row["relationships"].get("masterAssetFolder")
        if relation is None:
            continue  # No registry evidence is inferred from a generic graph.
        targets = relation["destinations"]
        if relation["cardinality"] != "ToOne" or len(targets) != 1 or targets[0] not in registries:
            raise ValueError("AudioFile.masterAssetFolder does not identify a verified asset registry")
        declared[targets[0]].append(audio["id"])
    memberships = set()
    audio_ids = {row["id"] for row in census["audio_files"]}
    for identifier, registry in registries.items():
        if (not one(workspace, "masterAssetFolder", identifier)
                or not one(registry, "workspace", census["workspace_id"])):
            raise ValueError("Workspace and MasterAssetFolder registry identity disagree")
        relation = registry["relationships"].get("assets")
        if relation is None or relation["cardinality"] != "ToMany":
            raise ValueError("MasterAssetFolder.assets registry membership is unreadable")
        actual = sorted(target for target in relation["destinations"] if target in audio_ids)
        if actual != sorted(declared[identifier]):
            raise ValueError("MasterAssetFolder.assets and AudioFile.masterAssetFolder disagree")
        memberships.update((identifier, target) for target in actual)
    return memberships


def normalize_audio_reference_graph(payload, *, reader_sha256, consumer_evidence):
    result = {"schema": 1, "complete": False, "reference_sha256": None,
              "consumer_sha256": None, "graph": deepcopy(payload), "incoming_references": [],
              "reference_roles_version": 1, "reference_roles": [], "incoming_roles_complete": False,
              "unclassified_references": [], "problems": [], "truncated": False,
              "all_studio_consumers_verified": False, "path_dependencies_verified": False,
              "external_consumers_verified": False, "executable": False}
    try:
        census = validated_audio_census(consumer_evidence)
        result["consumer_sha256"] = census["consumer_sha256"]
        if type(payload) is not dict or type(payload.get("schema")) is not int or payload["schema"] != 1:
            raise ValueError("reference graph schema must be the exact fixed-reader schema")
        if (type(payload.get("problems")) is not list
                or any(type(p) is not str for p in payload["problems"])):
            raise ValueError("reference graph problems are unreadable")
        if type(payload.get("truncated")) is not bool:
            raise ValueError("reference graph completeness is unknown")
        result["truncated"] = payload["truncated"]
        if len(json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")) > 4 * 1024**2:
            raise ValueError("reference graph serialized budget exceeded")
        if any(payload.get(k) != census[k] for k in ("project_path", "workspace_id")):
            raise ValueError("reference graph belongs to another project/workspace")
        roots = audio_reference_roots(census)
        graph = normalize_preservation_graph(payload, reader_sha256=reader_sha256, expected_roots=roots)
        result["graph"] = graph
        if not graph["reachable_complete"] or not _digest(graph["preservation_sha256"]):
            result["problems"].extend(graph["problems"])
            raise ValueError("reference graph is incomplete")
        nodes = {_guid(row["id"]): row for row in graph["nodes"]}
        if nodes[census["workspace_id"]]["entity"] != "Workspace":
            raise ValueError("reference graph workspace root has the wrong type")
        audio = {row["id"]: row for row in census["audio_files"]}
        if {key for key, row in nodes.items() if row["entity"] == "AudioFile"} != set(audio):
            raise ValueError("reference graph and AudioFile census disagree")
        sounds = {row["id"]: row for row in census["sounds"]}
        for identifier, asset in audio.items():
            row = nodes[identifier]
            relation = row["relationships"].get("sounds")
            # The reachable reader records the *native* getPath result. Real
            # AudioFile objects have no getPath and legitimately expose null.
            # Typed asset aliases are independently GUID-verified by the census;
            # the exact node/type, physical assetPath and inverse remain required.
            if (row["path"] not in (None, asset["path"]) or relation is None
                    or relation["cardinality"] != "ToMany"
                    or sorted(relation["destinations"]) != asset["sound_ids"]):
                raise ValueError("AudioFile path/inverse relationship changed since census")
            # AudioFile's native property is persisted relative to the Assets
            # root. Do not conflate this with the census's verified typed alias.
            relative = _relative(row["properties"]["assetPath"].replace("\\", "/"))
            if _key(relative) != _key(asset["asset_path"]):
                raise ValueError("AudioFile physical asset path changed since census")
        for identifier, sound in sounds.items():
            if sound["audio_file_id"] is None and identifier not in nodes:
                continue  # An unreachable unassigned sound has no audio edge.
            row = nodes.get(identifier)
            relation = None if row is None else row["relationships"].get("audioFile")
            expected = [] if sound["audio_file_id"] is None else [sound["audio_file_id"]]
            if (row is None or row["entity"] != "SingleSound" or relation is None
                    or relation["cardinality"] != "ToOne" or relation["destinations"] != expected):
                raise ValueError("SingleSound audio reference changed since census")
        for row in graph["nodes"]:
            if row["entity"] == "SingleSound" and row["id"] not in sounds:
                raise ValueError("reference graph contains a SingleSound absent from census")
            for name, relation in sorted(row["relationships"].items()):
                for index, destination in enumerate(relation["destinations"]):
                    if destination not in audio:
                        continue
                    result["incoming_references"].append({
                        "source_id": row["id"], "source_entity": row["entity"], "source_path": row["path"],
                        "relationship": name, "cardinality": relation["cardinality"],
                        "ordered": relation["ordered"], "index": index if relation["ordered"] else None,
                        "audio_file_id": destination,
                    })
        result["incoming_references"].sort(key=lambda r: (r["source_id"], r["relationship"], r["audio_file_id"]))
        registry_memberships = _asset_registry_memberships(nodes, census)
        for row in result["incoming_references"]:
            role = "unknown"
            if (row["source_entity"], row["relationship"]) == ("SingleSound", "audioFile"):
                role = "single_sound_audio"
            elif (row["source_entity"], row["relationship"]) == ("MasterAssetFolder", "assets") and (
                    row["source_id"], row["audio_file_id"]) in registry_memberships:
                role = "asset_registry_membership"
            result["reference_roles"].append({"reference": deepcopy(row), "role": role})
            if role == "unknown":
                result["unclassified_references"].append(deepcopy(row))
        result["reference_sha256"] = _hash({"schema": 1, "consumer_sha256": census["consumer_sha256"],
            "graph_sha256": graph["preservation_sha256"], "incoming_references": result["incoming_references"],
            "reference_roles_version": 1, "reference_roles": result["reference_roles"]})
        result["incoming_roles_complete"] = not result["unclassified_references"]
        result["complete"] = True
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError, RecursionError) as exc:
        result["problems"].append(str(exc))
        result["complete"] = False
        result["reference_sha256"] = None
    result["problems"] = sorted(set(result["problems"]))
    return result


def inspect_sync_reference_impact(adapter, preview, consumer_impact):
    """Extend a trusted internal preview with exact affected reachable references."""
    census = validated_audio_census(consumer_impact["evidence"])
    if (preview.get("complete") is not True or preview.get("truncated") is not False or preview.get("problems")
            or not _digest(preview.get("preview_sha256"))
            or consumer_impact.get("preview_sha256") != preview["preview_sha256"]
            or consumer_impact.get("consumer_sha256") != census["consumer_sha256"]
            or any(census[k] != preview["project_identity"][k] for k in ("project_path", "workspace_id"))):
        raise ValueError("reference impact requires the same complete identity-bound preview/census")
    observed = adapter.inspect_audio_reference_graph(census)
    if type(observed) is not dict or type(observed.get("graph")) is not dict:
        raise ConsumerInspectionError("reachable reference inspection returned no graph", observed)
    evidence = normalize_audio_reference_graph(observed.get("graph"),
        reader_sha256=(observed.get("graph") or {}).get("reader_sha256"), consumer_evidence=census)
    if (observed.get("complete") is not True or evidence["complete"] is not True
            or observed.get("reference_sha256") != evidence["reference_sha256"] or observed.get("problems")):
        raise ConsumerInspectionError("reachable reference evidence is incomplete or changed", observed)
    affected = []; affected_roles = []
    for file in preview["files"]:
        if file["action"] not in {"create", "replace"}: continue
        relative = _relative(file["destination_relative"])
        aliases = {a["id"] for a in census["audio_files"] if _key(a["asset_path"]) == _key(relative)}
        if file["action"] == "create" and aliases:
            raise ValueError("new destination already has an AudioFile identity")
        affected.extend({"destination_relative": relative, **deepcopy(ref)}
            for ref in evidence["incoming_references"] if ref["audio_file_id"] in aliases)
        affected_roles.extend({"destination_relative": relative, **deepcopy(role)}
            for role in evidence["reference_roles"] if role["reference"]["audio_file_id"] in aliases)
    affected.sort(key=lambda r: (r["destination_relative"], r["source_id"], r["relationship"], r["audio_file_id"]))
    affected_roles.sort(key=lambda r: (r["destination_relative"], r["reference"]["source_id"],
                                       r["reference"]["relationship"], r["reference"]["audio_file_id"]))
    return {"schema": 1, "preview_sha256": preview["preview_sha256"],
            "reference_sha256": evidence["reference_sha256"], "affected_references": affected,
            "affected_reference_roles": affected_roles,
            "evidence": evidence, "authorization_verified": False, "executable": False,
            "all_studio_consumers_verified": False, "path_dependencies_verified": False,
            "external_consumers_verified": False, "import_metadata_verified": False}
