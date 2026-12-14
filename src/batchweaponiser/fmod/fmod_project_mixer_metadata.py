"""Compare saved and pending Metadata for one authorized project mixer birth."""
from __future__ import annotations

import struct
import xml.etree.ElementTree as ET

from batchweaponiser.fmod.fmod_metadata_semantics import compare_metadata_content
from batchweaponiser.fmod.fmod_project_mixer import describe_mixer_intent


def _relationship(node: dict | None, name: str) -> list[str]:
    if node is None:
        return []
    if (node["tag"] != "relationship" or node["attributes"] != {"name": name}
            or node["text"] is not None or node["tail"] is not None):
        raise ValueError("Unexpected mixer Metadata relationship representation")
    values = []
    for child in node["children"]:
        if (child["tag"] != "destination" or child["attributes"] or child["children"]
                or child["tail"] is not None or type(child["text"]) is not str):
            raise ValueError("Unexpected mixer Metadata relationship destination")
        values.append(child["text"].lower())
    if len(set(values)) != len(values):
        raise ValueError("Duplicate mixer Metadata relationship destination")
    return values


def _value(obj: dict, name: str) -> str:
    field = obj["fields"].get("property:" + name)
    if (not field or field["attributes"] != {"name": name} or field["text"] is not None
            or field["tail"] is not None or len(field["children"]) != 1):
        raise ValueError("Missing exact mixer Metadata property " + name)
    child, = field["children"]
    if (child["tag"] != "value" or child["attributes"] or child["children"]
            or child["tail"] is not None or type(child["text"]) is not str):
        raise ValueError("Malformed mixer Metadata property " + name)
    return child["text"]


def verify_project_mixer_metadata(binding: dict, saved_before: dict, saved_after: dict,
                                  pending: dict, root: str, children: dict[str, str],
                                  volume_ids: dict[str, str]) -> dict:
    """Verify exact staged bytes and object deltas captured by the execution host.

    Children and volume IDs are from the native allocation journal. Optional
    inverse serialization does not replace required live inverse readback.
    This verification never edits either Metadata layer.
    """
    if binding["live_validation_required"]:
        raise ValueError("Mixer Metadata verification requires the original live preimage")
    if saved_before != saved_after:
        raise ValueError("Saved Metadata changed during project mixer Apply")
    diff = compare_metadata_content(saved_before, {**saved_before, **pending})
    if not diff["complete"] or diff["removed_objects"]:
        raise ValueError("Project mixer Metadata comparison is incomplete or removed objects")

    intent = describe_mixer_intent(binding["operation"], binding["data"])
    types = dict(intent["required_factory_children"])
    types.update(intent["required_factory_collections"])
    if intent["entity"] == "MixerReturn":
        types["fader"] = "MixerBusFader"
    if set(children) != set(types):
        raise ValueError("Project mixer factory child receipt differs from the reviewed closure")
    targets = {row["automatableObject"].lower(): row for row in intent["snapshot_volume_overrides"]}
    if set(targets) != set(volume_ids):
        raise ValueError("Project mixer property receipt differs from the reviewed targets")
    owned = {root: intent["entity"]}
    owned.update({guid: types[role] for role, guid in children.items()})
    owned.update({guid: "SnapshotProperty" for guid in volume_ids.values()})
    added = {row["id"]: row["object"] for row in diff["added_objects"]}
    if (len(owned) != 1 + len(children) + len(volume_ids)
            or {guid: obj["class"] for guid, obj in added.items()} != owned):
        raise ValueError("Unexpected or missing project mixer Metadata objects")

    owner = added[root]
    existing = {row["ref"]: row["allowed_fields"] for row in binding["authorization_scope"]["existing_objects"]}
    allowed_external = {
        (root, name): {item.lower() for item in value} if type(value) is list else {value.lower()}
        for name, value in intent["relationships"].items()
    }
    allowed_external.update({(identifier, "automatableObject"): {target} for target, identifier in volume_ids.items()})
    for identifier, obj in added.items():
        for key, field in obj["fields"].items():
            if key.startswith("relationship:"):
                name = key.split(":", 1)[1]
                external = set(_relationship(field, name)) - owned.keys()
                if not external <= allowed_external.get((identifier, name), set()):
                    raise ValueError("Project mixer Metadata contains an unauthorized external relationship")

    def require_link(obj: dict, name: str, expected: list[str], *, ordered: bool = False) -> None:
        observed = _relationship(obj["fields"].get("relationship:" + name), name)
        if (observed if ordered else sorted(observed)) != (expected if ordered else sorted(expected)):
            raise ValueError("Project mixer Metadata forward relationship differs: " + name)

    required_serialized_inverses = set()
    for name, value in intent["relationships"].items():
        # A native inverse may be virtual and is checked independently in Studio.
        if name in {"slaves", "mixer", "owner"} and "relationship:" + name not in owner["fields"]:
            continue
        if intent["entity"] == "Snapshot" and name == "folder" and "relationship:folder" not in owner["fields"]:
            # Studio may persist the folder edge only in SnapshotList.items.
            required_serialized_inverses.add((value.lower(), "items"))
            continue
        require_link(owner, name, [item.lower() for item in value] if type(value) is list else [value.lower()])
    for role in intent["required_factory_children"] | intent["required_factory_collections"]:
        require_link(owner, role, [children[role]])
    if intent["entity"] == "MixerReturn":
        require_link(added[children["effectChain"]], "effects", [children["fader"]], ordered=True)
    if intent["entity"] == "Snapshot":
        require_link(owner, "snapshotProperties", list(volume_ids.values()))
    for target, identifier in volume_ids.items():
        obj = added[identifier]
        require_link(obj, "automatableObject", [target])
        if "relationship:snapshot" in obj["fields"]:
            require_link(obj, "snapshot", [root])
        if _value(obj, "propertyName") != "volume":
            raise ValueError("Snapshot overrides a different Metadata property")
        if struct.pack("f", float(_value(obj, "value"))) != struct.pack("f", targets[target]["value"]):
            raise ValueError("Snapshot volume differs from the reviewed value")

    for name, value in intent["properties"].items():
        actual = _value(owner, name)
        if (actual != value if isinstance(value, str)
                else struct.pack("f", float(actual)) != struct.pack("f", value)):
            raise ValueError("Project mixer Metadata property differs: " + name)

    affected_files = {obj["file"] for obj in added.values()}
    for edit in diff["changed_objects"]:
        ref = edit["id"]
        if (ref not in existing or edit["before_file"] != edit["after_file"]
                or edit["before_class"] != edit["after_class"]):
            raise ValueError("Unreviewed existing mixer Metadata object changed")
        for change in edit["field_changes"]:
            prefix, _, field = change["key"].partition(":")
            if prefix != "relationship" or field not in existing[ref]:
                raise ValueError("Unreviewed existing mixer Metadata field changed")
            old = _relationship(change["before"], field)
            new = _relationship(change["after"], field)
            expected = [*old, volume_ids[ref] if field == "snapshotProperties" else root]
            if (new if field == "effects" else sorted(new)) != (expected if field == "effects" else sorted(expected)):
                raise ValueError("Project mixer Metadata inverse differs from authorized extension")
            required_serialized_inverses.discard((ref, field))
        new_fields = {row["key"] for row in edit["field_changes"] if not row["before_present"]}
        for change in edit["structure_changes"]:
            if (change["key"] != "order"
                    or [key for key in change["after"] if key not in new_fields] != change["before"]):
                raise ValueError("Existing mixer Metadata object structure changed")
        affected_files.add(edit["after_file"])

    if required_serialized_inverses:
        raise ValueError("Project mixer Metadata is missing the serialized Snapshot folder membership")
    if set(pending) != affected_files or {row["key"] for row in diff["file_changes"]} != affected_files:
        raise ValueError("Unexpected or byte-only project mixer Metadata change")
    for document in diff["document_changes"]:
        before, after = document["before"], document["after"]
        if after is None:
            raise ValueError("Project mixer Metadata removed a document")
        survivors = [row for row in after["order"] if row.get("object") not in owned]
        if before is None:
            if (survivors or set(after["attributes"]) != {"serializationModel"}
                    or after["text"] is not None or after["tail"] is not None):
                raise ValueError("New mixer Metadata document has unexpected content")
        elif {**after, "order": survivors} != before:
            raise ValueError("Existing mixer Metadata document structure changed")
    return diff


def verify_project_mixer_recovery_preimage(binding: dict, saved: dict, pending: dict, proof: dict) -> dict:
    """Allow only the owned birth and an exact subset of reviewed inverse effects."""
    root = proof["root"]
    owned = proof["census_delta"]
    volume_ids = proof["volume_properties"]
    intent = describe_mixer_intent(binding["operation"], binding["data"])
    allowed_external = {root: intent["relationships"]}
    allowed_external.update({guid: {"automatableObject": target} for target, guid in volume_ids.items()})
    grants = {row["ref"]: row["allowed_fields"] for row in binding["authorization_scope"]["existing_objects"]}
    diff = compare_metadata_content(saved, {**saved, **pending})
    if not diff["complete"] or diff["removed_objects"]:
        raise ValueError("Incomplete project mixer recovery Metadata preimage")
    affected = set()
    for row in diff["added_objects"]:
        guid, obj = row["id"], row["object"]
        if owned.get(guid) != obj["class"]:
            raise ValueError("Unowned object in mixer recovery Metadata")
        affected.add(obj["file"])
        for key, node in obj["fields"].items():
            if key.startswith("relationship:"):
                field = key.split(":", 1)[1]
                allowed = allowed_external.get(guid, {}).get(field, [])
                allowed = allowed if isinstance(allowed, list) else [allowed]
                if set(_relationship(node, field)) - owned.keys() - {ref.lower() for ref in allowed}:
                    raise ValueError("Unreviewed external relationship in mixer recovery Metadata")
    for row in diff["changed_objects"]:
        if (row["id"] not in grants or row["before_file"] != row["after_file"]
                or row["before_class"] != row["after_class"]):
            raise ValueError("Unreviewed existing object in mixer recovery Metadata")
        additions = set()
        for delta in row["field_changes"]:
            prefix, _, field = delta["key"].partition(":")
            if prefix != "relationship" or field not in grants[row["id"]]:
                raise ValueError("Unreviewed existing field in mixer recovery Metadata")
            addition = volume_ids.get(row["id"]) if field == "snapshotProperties" else root
            old, actual = _relationship(delta["before"], field), _relationship(delta["after"], field)
            if not addition or addition in old:
                raise ValueError("Unowned inverse in mixer recovery Metadata")
            expected = [*old, addition]
            if (actual if field == "effects" else sorted(actual)) != (expected if field == "effects" else sorted(expected)):
                raise ValueError("Mixer recovery inverse contains another change")
            if not delta["before_present"]:
                additions.add(delta["key"])
        for delta in row["structure_changes"]:
            if delta["key"] != "order" or [key for key in delta["after"] if key not in additions] != delta["before"]:
                raise ValueError("Unreviewed existing structure in mixer recovery Metadata")
        affected.add(row["after_file"])
    if {row["key"] for row in diff["file_changes"]} != affected:
        raise ValueError("Unexpected byte change in mixer recovery Metadata")
    for document in diff["document_changes"]:
        before, after = document["before"], document["after"]
        if not after:
            raise ValueError("Mixer recovery Metadata lost a document")
        survivors = [row for row in after["order"] if row.get("object") not in owned]
        if before is None:
            if survivors or set(after["attributes"]) != {"serializationModel"} or after["text"] or after["tail"]:
                raise ValueError("Unexpected new mixer recovery document content")
        elif {**after, "order": survivors} != before:
            raise ValueError("Unexpected existing mixer recovery document content")
    return diff


def classify_project_mixer_recovery_residue(saved: dict, pending: dict, owned: dict) -> dict:
    """Classify only identical originals and exact tombstones of owned GUIDs."""
    identical, tombstones, unexpected = [], [], []
    for name, raw in sorted(pending.items()):
        if saved.get(name) == raw:
            identical.append(name)
            continue
        guid = name.rsplit("/", 1)[-1].removesuffix(".xml").lower()
        if (name in saved or not name.endswith(".xml") or guid not in owned
                or len(raw) > 4096 or b"<!" in raw):
            unexpected.append(name)
            continue
        try:
            xml = ET.fromstring(raw)
            children = list(xml)
            if (xml.tag != "objects" or set(xml.attrib) != {"serializationModel"} or (xml.text or "").strip()
                    or len(children) != 1 or children[0].tag != "object"
                    or children[0].attrib != {"class": "ObsoleteObject", "id": guid}
                    or len(children[0]) or (children[0].text or "").strip() or (children[0].tail or "").strip()):
                raise ValueError("Not an owned tombstone")
        except (ET.ParseError, ValueError):
            unexpected.append(name)
        else:
            tombstones.append(name)
    return {"identical_existing": identical, "owned_tombstones": tombstones, "unexpected": unexpected}
