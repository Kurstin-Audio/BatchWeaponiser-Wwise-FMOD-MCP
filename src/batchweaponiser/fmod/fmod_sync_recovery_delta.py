"""Pure exact reverse-step conservation, not authority or a filesystem writer."""
from copy import deepcopy
from pathlib import Path

from batchweaponiser.fmod.fmod_source_sync import _hash
from batchweaponiser.fmod.fmod_source_sync_delta import _diff, _file, validate_sync_tree


def verify_reverse_step(before, after, step, primitive, original):
    """Accept only the owned inverse target and its immediate structural parent.

    The caller authenticates step/original and the before-state from the completed
    ledger or preceding verified inverse. Current disk data cannot grant a step.
    """
    for trees in (before, after):
        for side in ("source", "destination"): validate_sync_tree(trees[side])
    validate_sync_tree(original)
    if before["source"] != after["source"]: raise ValueError("source changed during reverse step")
    wanted = deepcopy(before["destination"])
    relative, action = step["destination_relative"], step["action"]
    if (primitive.get("ok") is not True or primitive.get("state_uncertain") is not False
            or primitive.get("target") != str(Path(wanted["root"]) / relative)):
        raise ValueError("inverse primitive has no exact successful target receipt")
    if action == "replace":
        receipt = _file(primitive["after_close_observation"])
        old, current = original["files"][relative], wanted["files"][relative]
        if (receipt["size"] != old["size"] or receipt["sha256"] != old["sha256"]
                or receipt["identity"][:3] + receipt["identity"][6:]
                    != old["identity"][:3] + old["identity"][6:]
                or current["identity"][:3] != old["identity"][:3]):
            raise ValueError("replacement inverse does not preserve original content/identity/mode")
        wanted["files"][relative] = deepcopy(receipt)
    elif action in {"create", "create_directory"}:
        directory = action == "create_directory"
        if (primitive.get("directory") is not directory
                or primitive.get("removal_marked_under_lock") is not True
                or primitive.get("owned_path_absent_after_close") is not True
                or primitive.get("target_handle_may_be_open") is not False):
            raise ValueError("owned removal lacks confirmed handle removal/absence")
        if relative in original["files"] or relative in original["directory_identities"]:
            raise ValueError("recovery must never remove an original path")
        if directory:
            if any(name.startswith(relative + "/") for name in [*wanted["files"], *wanted["directories"]]):
                raise ValueError("inverse directory was not empty in the verified preceding state")
            wanted["directories"].remove(relative); del wanted["directory_identities"][relative]
        else: del wanted["files"][relative]
        parent = relative.rpartition("/")[0]
        prior = wanted["directory_identities"][parent]
        actual = after["destination"]["directory_identities"][parent]
        if (actual[:3] != prior[:3]
                or int(prior[6]) - int(actual[6]) not in ({0, 1} if directory else {0})):
            raise ValueError("inverse removal changed parent identity/mode/link count unexpectedly")
        wanted["directory_identities"][parent] = deepcopy(actual)
    else: raise ValueError("unsupported inverse action")
    wanted["tree_sha256"] = _hash({k: v for k, v in wanted.items() if k != "tree_sha256"})
    if wanted != after["destination"]:
        raise ValueError("inverse step changed or raced with undeclared Assets state")
    return {side: _diff(before[side], after[side]) for side in ("source", "destination")}


def verify_original_content_and_layout(original, restored):
    """Content/layout and retained identities, NOT restoration of timestamps."""
    for trees in (original, restored):
        for side in ("source", "destination"): validate_sync_tree(trees[side])
    if original["source"] != restored["source"]: raise ValueError("original source tree was not preserved")
    left, right = original["destination"], restored["destination"]
    if left["root"] != right["root"] or left["directories"] != right["directories"] or left["files"].keys() != right["files"].keys():
        raise ValueError("restored Assets layout differs from the original")
    for name, old in left["files"].items():
        actual = right["files"][name]
        if (actual["sha256"] != old["sha256"] or actual["size"] != old["size"]
                or actual["identity"][:3] + actual["identity"][6:] != old["identity"][:3] + old["identity"][6:]):
            raise ValueError("original file content/identity/mode/link not restored: " + name)
    for name, old in left["directory_identities"].items():
        actual = right["directory_identities"][name]
        if actual[:3] + actual[6:] != old[:3] + old[6:]:
            raise ValueError("original directory identity/mode/link not restored: " + name)
