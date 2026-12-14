"""Exact existing-AudioFile layout delta contracts; NOT import authorization.

This pure verifier is an input to a future qualified importer policy. It never
opens/writes XML, claims a newly observed GUID, or grants permission from a hash.
Existing objects, paths, relations and all non-layout fields must be preserved.
"""
from copy import deepcopy
import json
import math
import re

from batchweaponiser.fmod.fmod_audio_consumers import _guid, normalize_audio_consumers
from batchweaponiser.fmod.fmod_audio_facts import AMB_SUBFORMATS
from batchweaponiser.fmod.fmod_metadata_semantics import _inventory, compare_metadata_content
from batchweaponiser.fmod.fmod_source_sync import _hash, _key, MAX_ENTRIES
from batchweaponiser.fmod.fmod_source_sync_authorization import _digest, _relative

_LAYOUT_FIELDS = ("frequencyInKHz", "channelCount", "length")
MAX_CONTRACT_BYTES = 4 * 1024**2
_NUMBER = re.compile(r"[+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]{1,4})?\Z")


def _verified_inventory(content):
    inventory = _inventory(content)
    if inventory["problems"]:
        raise ValueError("incomplete Metadata inventory: " + str(inventory["problems"]))
    if not inventory["files"]:
        raise ValueError("an existing Metadata baseline is required")
    return inventory


def _value_field(obj, name):
    field = obj["fields"].get("property:" + name)
    if (not isinstance(field, dict) or field["tag"] != "property"
            or field["attributes"] != {"name": name} or field["text"] is not None
            or len(field["children"]) != 1):
        raise ValueError("unqualified AudioFile property shape: " + name)
    value = field["children"][0]
    if value["tag"] != "value" or value["attributes"] or value["children"] or type(value["text"]) is not str:
        raise ValueError("unqualified AudioFile value shape: " + name)
    return value


def _number(value, name):
    if len(value) > 128 or not _NUMBER.fullmatch(value):
        raise ValueError("invalid AudioFile numeric value: " + name)
    parsed = float(value)
    if not math.isfinite(parsed) or parsed <= 0:
        raise ValueError("nonpositive/nonfinite AudioFile numeric value: " + name)
    if name == "channelCount" and not re.fullmatch(r"[1-9][0-9]*", value):
        raise ValueError("channelCount must be an exact positive integer")
    return parsed


def _profile_values(profile):
    if (type(profile) is not dict or profile.get("complete") is not True or profile.get("problems") != []
            or not _digest(profile.get("sha256")) or not _digest(profile.get("audio_facts_sha256"))
            or profile["audio_facts_sha256"] != _hash({k: v for k, v in profile.items() if k != "audio_facts_sha256"})):
        raise ValueError("audio layout facts are incomplete or changed")
    facts = profile.get("facts")
    if type(facts) is dict and ("declared_ambisonic_layout" in facts
                               or (type(facts.get("subformat_guid")) is str
                                   and facts["subformat_guid"].casefold() in AMB_SUBFORMATS)):
        raise ValueError("AMB ambisonic header facts need a separately qualified Studio import/channel policy")
    if (type(facts) is not dict or any(type(facts.get(k)) is not int or facts[k] <= 0
            for k in ("channels", "sample_rate_hz", "frames", "block_align", "container_bits", "data_bytes"))
            or facts.get("encoding") not in {"pcm", "ieee_float"}
            or facts["container_bits"] % 8 or facts["block_align"] != facts["channels"] * facts["container_bits"] // 8
            or facts["data_bytes"] != facts["frames"] * facts["block_align"]
            or facts["channels"] > 65535 or facts["sample_rate_hz"] > 0xffffffff
            or facts["data_bytes"] > 0xffffffff or facts["frames"] > 0xffffffff
            or facts.get("duration") != {"numerator": facts["frames"], "denominator": facts["sample_rate_hz"]}):
        raise ValueError("invalid audio frame/layout evidence")
    # Exact binary64 identity, never an epsilon. This accommodates equivalent XML
    # round-trip spellings such as 0.1 and 0.10000000000000001. It is NOT proof of
    # a Studio version's serializer/import behavior; runtime qualification is separate.
    values = {"frequencyInKHz": facts["sample_rate_hz"] / 1000,
              "channelCount": float(facts["channels"]), "length": facts["frames"] / facts["sample_rate_hz"]}
    if any(not math.isfinite(v) or v <= 0 for v in values.values()):
        raise ValueError("unrepresentable audio layout values")
    return values


def compile_audio_replacement_contract(before_content, replacements):
    """Bind explicit GUID/path + verified old/new file profiles to a whole baseline.

    Caller must supply genuine, freshly captured evidence and separate user
    authorization. Serialized dictionaries/hash validity alone prove neither.
    This contract covers replacement layout edits, not automatic new objects.
    """
    inventory = _verified_inventory(before_content)
    if type(replacements) is not list or len(replacements) > MAX_ENTRIES:
        raise ValueError("replacement contract needs a bounded explicit list")
    seen, updates, byte_count = set(), [], 0
    for item in replacements:
        if type(item) is not dict or set(item) != {"audio_file_id", "asset_path", "before_audio", "after_audio"}:
            raise ValueError("replacement requires exact GUID/path/old/new audio evidence")
        byte_count += len(json.dumps(item, ensure_ascii=True, allow_nan=False).encode("ascii"))
        if byte_count > MAX_CONTRACT_BYTES:
            raise ValueError("audio replacement contract byte budget exceeded")
        identifier = _guid(item["audio_file_id"])
        if identifier in seen:
            raise ValueError("duplicate replacement AudioFile GUID")
        seen.add(identifier)
        path = _relative(item["asset_path"])
        obj = inventory["objects"].get(identifier)
        if obj is None or obj["class"] != "AudioFile" or _value_field(obj, "assetPath")["text"] != path:
            raise ValueError("replacement does not match the exact existing AudioFile/path")
        old_values, new_values = _profile_values(item["before_audio"]), _profile_values(item["after_audio"])
        changes = []
        for name in _LAYOUT_FIELDS:
            value = _value_field(obj, name)
            current = _number(value["text"], name)
            if current != old_values[name]:
                raise ValueError("saved AudioFile disagrees with the original audio layout: " + identifier + ":" + name)
            if current != new_values[name]:
                changes.append({"field": name, "before_text": value["text"],
                                "expected_binary64": new_values[name].hex()})
        updates.append({"id": identifier, "file": obj["file"], "asset_path": path, "fields": changes,
                        "before_audio_sha256": item["before_audio"]["sha256"],
                        "after_audio_sha256": item["after_audio"]["sha256"]})
    result = {"schema": 1, "kind": "existing_audio_layout_replacement",
              "before_content_sha256": _hash(inventory["files"]),
              "inputs": deepcopy(sorted(replacements, key=lambda item: item["audio_file_id"])),
              "updates": sorted(updates, key=lambda item: item["id"]),
              "runtime_qualified": False, "authorization_verified": False, "executable": False}
    result["contract_sha256"] = _hash(result)
    return result


def verify_audio_replacement_delta(before_content, after_content, contract):
    """Check all Metadata, permitting only each contract's exact numeric leaves.

    Byte rewrites of untouched files, added/deleted objects, structure/relationship
    changes and extra fields fail. Raw file differences always remain reported.
    Matching the contract is not causal attribution, permission or ownership.
    """
    report = {"schema": 1, "complete": False, "matches_expected_delta": False,
              "delta_sha256": None, "metadata_diff": compare_metadata_content(before_content, after_content),
              "problems": [], "checked_fields": [], "import_attribution_verified": False,
              "runtime_qualified": False, "authorization_verified": False, "executable": False}
    try:
        if type(contract) is not dict:
            raise ValueError("explicit audio replacement contract is required")
        rebuilt = compile_audio_replacement_contract(before_content, contract.get("inputs"))
        if _hash(rebuilt) != _hash(contract):
            raise ValueError("replacement contract/baseline changed")
        report["contract_sha256"] = rebuilt["contract_sha256"]
        if not report["metadata_diff"]["complete"]:
            raise ValueError("incomplete post-write Metadata comparison")
        before, after = _verified_inventory(before_content), _verified_inventory(after_content)
        problems = report["problems"]
        if before["documents"] != after["documents"]:
            problems.append({"kind": "document_structure_changed"})
        expected_objects = deepcopy(before["objects"])
        mutable_files = set()
        for update in rebuilt["updates"]:
            obj = after["objects"].get(update["id"])
            if obj is None:
                problems.append({"kind": "missing_audio_file", "id": update["id"]})
                continue
            for change in update["fields"]:
                name = change["field"]
                try:
                    value = _value_field(obj, name)
                    actual = _number(value["text"], name)
                    matched = actual.hex() == change["expected_binary64"]
                    report["checked_fields"].append({"id": update["id"], "field": name,
                        "expected_binary64": change["expected_binary64"], "after_text": value["text"], "matched": matched})
                    if not matched:
                        raise ValueError("numeric value does not match the new audio layout")
                    # Change only the requested leaf; its siblings, attributes,
                    # ordering and all other objects remain exactly constrained.
                    _value_field(expected_objects[update["id"]], name)["text"] = value["text"]
                    mutable_files.add(update["file"])
                except (ValueError, KeyError, TypeError) as exc:
                    problems.append({"kind": "field_mismatch", "id": update["id"], "field": name, "error": str(exc)})
        for identifier in sorted(expected_objects.keys() | after["objects"].keys()):
            if expected_objects.get(identifier) != after["objects"].get(identifier):
                problems.append({"kind": "unexpected_object_delta", "id": identifier})
        for change in report["metadata_diff"]["file_changes"]:
            if change["key"] not in mutable_files or not change["before_present"] or not change["after_present"]:
                problems.append({"kind": "unexpected_file_rewrite", "file": change["key"]})
        report["complete"] = True
        report["matches_expected_delta"] = not problems
        if not problems:
            report["delta_sha256"] = _hash(report)
    except (ValueError, KeyError, TypeError, OverflowError, RecursionError) as exc:
        report["problems"].append({"kind": "invalid_evidence", "error": str(exc)})
    return report


def verify_audio_replacement_pending_delta(before_content, saved_content, pending_content,
                                           contract, *, expected_contract_sha256):
    """Check unsaved replacement layouts without permitting Save or claiming import.

    Pure byte-map verifier for a future importer coordinator. Caller must capture
    the complete saved/pending trees under identity/CAS and bind the contract
    before writing. This neither weakens SyncLifecycleGuard nor attributes writes.
    """
    result = {"schema": 1, "complete": False, "matches_expected_pending_delta": False,
        "pending_delta_sha256": None, "contract_sha256": None,
        "saved_metadata_diff": None, "effective_delta": None,
        "pending_files": [], "unexpected_pending_files": [], "missing_pending_files": [],
        "pending_content_sha256": None, "problems": [],
        "import_attribution_verified": False, "runtime_qualified": False,
        "authorization_verified": False, "executable": False}
    try:
        if not _digest(expected_contract_sha256) or type(contract) is not dict:
            raise ValueError("an explicit pre-write replacement contract binding is required")
        rebuilt = compile_audio_replacement_contract(before_content, contract.get("inputs"))
        if _hash(rebuilt) != _hash(contract) or rebuilt['contract_sha256'] != expected_contract_sha256:
            raise ValueError("replacement contract differs from its pre-write binding")
        result['contract_sha256'] = expected_contract_sha256
        # Inventory both complete maps before constructing an overlay; malformed
        # XML, aliases, traversal, opaque files and resource limits still apply.
        _verified_inventory(saved_content)
        pending = _inventory(pending_content)
        if pending['problems']:
            raise ValueError('incomplete pending Metadata inventory: ' + str(pending['problems']))
        result['pending_files'] = sorted(pending['files'])
        result['pending_content_sha256'] = _hash(pending['files'])
        expected_files = {row['file'] for row in rebuilt['updates'] if row['fields']}
        actual_files = set(pending['files'])
        result['unexpected_pending_files'] = sorted(actual_files - expected_files)
        result['missing_pending_files'] = sorted(expected_files - actual_files)
        if result['unexpected_pending_files'] or result['missing_pending_files']:
            result['problems'].append({'kind': 'pending_file_set_mismatch'})
        saved_diff = compare_metadata_content(before_content, saved_content)
        result['saved_metadata_diff'] = saved_diff
        if not saved_diff['complete']:
            raise ValueError('incomplete saved Metadata comparison')
        if saved_diff['file_changes']:
            result['problems'].append({'kind': 'saved_metadata_changed_without_save_authority'})
        effective = dict(saved_content)
        effective.update(pending_content)
        result['effective_delta'] = verify_audio_replacement_delta(before_content, effective, rebuilt)
        if not result['effective_delta']['matches_expected_delta']:
            result['problems'].append({'kind': 'effective_metadata_delta_mismatch'})
        result['complete'] = result['effective_delta']['complete']
        result['matches_expected_pending_delta'] = result['complete'] and not result['problems']
        if result['matches_expected_pending_delta']:
            result['pending_delta_sha256'] = _hash(result)
    except (ValueError, KeyError, TypeError, OverflowError, RecursionError) as exc:
        result['problems'].append({'kind': 'invalid_evidence', 'error': str(exc)})
    return result


def _reviewed_sync_audio_inputs(preview, before_content):
    """Revalidate original audio review without dropping any manifest rows.

    Internal evidence only: callers must partition every original action and
    independently enforce its ownership/authorization policy.
    """
    facts = preview.get("audio_file_facts")
    impact = preview.get("consumer_impact")
    review = preview.get("dependency_review") or {}
    if (preview.get("complete") is not True or preview.get("truncated") is not False or preview.get("problems") != []
            or not isinstance(facts, dict) or not isinstance(impact, dict)
            or facts.get("complete") is not True or facts.get("preview_sha256") != preview.get("preview_sha256")
            or impact.get("preview_sha256") != preview.get("preview_sha256")
            or facts.get("audio_facts_sha256") != _hash({k: v for k, v in facts.items() if k != "audio_facts_sha256"})
            or type(review.get("schema")) is not int or review["schema"] != 1
            or type(review.get("passes")) is not int or review["passes"] != 2
            or review.get("observed_stable") is not True or review.get("atomic_snapshot") is not False
            or review.get("executable") is not False
            or review.get("preview_sha256") != preview.get("preview_sha256")
            or review.get("dependency_review_sha256") != _hash({k: review[k] for k in ("schema", "preview_sha256", "passes", "components")})
            or review.get("components", {}).get("audio_file_facts") != _hash(facts)
            or review.get("components", {}).get("consumer_impact") != _hash(impact)):
        raise ValueError("complete preview-bound audio facts and consumer review are required")
    original = impact["evidence"]
    census = normalize_audio_consumers(original, reader_sha256=original.get("reader_sha256"),
                                       assets_root=preview["destination"]["root"])
    identity = preview["project_identity"]
    if (not census["single_sound_consumers_complete"] or census.get("consumer_sha256") != original.get("consumer_sha256")
            or census.get("project_path") != identity["project_path"] or census.get("workspace_id") != identity["workspace_id"]):
        raise ValueError("AudioFile census identity/content is incomplete or mismatched")
    inventory = _verified_inventory(before_content)
    if {k for k, v in inventory["objects"].items() if v["class"] == "AudioFile"} != {row["id"] for row in census["audio_files"]}:
        raise ValueError("saved Metadata and live AudioFile census disagree")
    for row in census["audio_files"]:
        if _value_field(inventory["objects"][row["id"]], "assetPath")["text"] != row["asset_path"]:
            raise ValueError("saved Metadata and live AudioFile path disagree: " + row["id"])
    profiles = {}
    for row in facts["files"]:
        key = (row["side"], row["path"])
        if key in profiles or row["side"] not in {"source", "destination"}:
            raise ValueError("duplicate/unknown audio profile source")
        if row["observation"] != preview[row["side"]]["files"].get(row["path"]):
            raise ValueError("audio profile differs from the manifest")
        if row["profile"]["sha256"] != row["observation"]["sha256"]:
            raise ValueError("audio profile file hash changed")
        profiles[key] = row["profile"]
    return census, profiles


def audio_contract_from_sync_preview(preview, before_content):
    """Select ALL replacement aliases; refuse creates rather than omit them."""
    census, profiles = _reviewed_sync_audio_inputs(preview, before_content)
    replacements = []
    for item in preview["files"]:
        if item["action"] == "identical":
            continue
        if item["action"] != "replace":
            raise ValueError("new/conflicting imports require a separate ownership/creation contract")
        target = item["destination_relative"]
        aliases = [row for row in census["audio_files"] if _key(row["asset_path"]) == _key(target)]
        if not aliases:
            raise ValueError("replacement has no identified existing AudioFile: " + target)
        for alias in aliases:
            if alias["asset_path"] != target:
                raise ValueError("case/Unicode physical alias needs separate qualification: " + alias["asset_path"])
            replacements.append({"audio_file_id": alias["id"], "asset_path": target,
                "before_audio": profiles[("destination", target)],
                "after_audio": profiles[("source", item["source_relative"])]})
    return compile_audio_replacement_contract(before_content, replacements)


def verify_audio_replacement_outcome(preview, before_content, after_content, *,
                                     expected_contract_sha256, current_source,
                                     current_assets, file_writes, directory_writes):
    """Combine complete filesystem receipts and the pre-bound Metadata contract.

    Internal, pure postcondition checker. The caller must authenticate the preview,
    receipts and observations, and bind expected_contract_sha256 BEFORE writes.
    A matching file is never promoted to an owned write receipt here. Even a full
    match is not Studio/import causality, pending-state or consumer authorization.
    """
    from batchweaponiser.fmod.fmod_source_sync_delta import compare_sync_tree_delta

    result = {"schema": 1, "complete": False, "replacement_postcondition_verified": False,
        "postcondition_sha256": None, "contract_sha256": None,
        "filesystem": None, "metadata": None, "errors": [],
        "receipt_ownership_verified": False, "import_attribution_verified": False,
        "runtime_qualified": False, "authorization_verified": False, "executable": False}
    # Keep both diagnoses if either side fails. No partial-prefix success: each
    # replacement in the pre-write contract must have a finished owned receipt.
    try:
        result["filesystem"] = compare_sync_tree_delta(preview, current_source, current_assets,
            file_writes=file_writes, directory_writes=directory_writes, require_complete=True)
    except (ValueError, KeyError, TypeError, OverflowError, RecursionError) as exc:
        result["errors"].append({"stage": "filesystem", "type": type(exc).__name__, "message": str(exc)})
    try:
        if not _digest(expected_contract_sha256):
            raise ValueError("a pre-write contract hash binding is required")
        contract = audio_contract_from_sync_preview(preview, before_content)
        if contract["contract_sha256"] != expected_contract_sha256:
            raise ValueError("pre-write audio replacement contract changed")
        result["contract_sha256"] = contract["contract_sha256"]
        result["metadata"] = verify_audio_replacement_delta(before_content, after_content, contract)
    except (ValueError, KeyError, TypeError, OverflowError, RecursionError) as exc:
        result["errors"].append({"stage": "metadata_contract", "type": type(exc).__name__, "message": str(exc)})
    filesystem, metadata = result["filesystem"], result["metadata"]
    result["complete"] = not result["errors"] and metadata is not None and metadata["complete"]
    result["replacement_postcondition_verified"] = bool(result["complete"] and filesystem is not None
        and filesystem["full_sync_filesystem_postcondition_verified"] and metadata["matches_expected_delta"])
    if result["replacement_postcondition_verified"]:
        result["postcondition_sha256"] = _hash(result)
    return result
