"""Draft the cross-project UI one-shot import pilot.

The template is intentionally opinionated about ownership: it only creates new
events and marks each completed event with a content-derived note. An existing
event is skipped only when that exact marker matches; any other same-name object
is a conflict, never an invitation to merge into an unrelated structure.
"""

from __future__ import annotations

import hashlib
import json
import re
import wave
from copy import deepcopy
from pathlib import Path
from typing import Any

from batchweaponiser.fmod.fmod_plan import (
    asset_relative_path,
    is_safe_fmod_name,
    make_fmod_plan,
    normalize_asset_subdir,
    preview_summary,
)
from batchweaponiser.fmod.fmod_state import sha256_file


MARKER_PREFIX = "batchweaponiser.ui_oneshot.v1:"
_EVENT_PATH_RE = re.compile(r"^event:/[^\r\n\"'`;{}]*$")
_BANK_PATH_RE = re.compile(r"^bank:/[^\r\n\"'`;{}]+$")
_BUS_PATH_RE = re.compile(r"^bus:/[^\r\n\"'`;{}]*$")
_ALLOWED_TEMPLATE_FIELDS = frozenset({"feature", "stem", "index"})
_GROUP_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")


class FmodUiBatchRefused(ValueError):
    pass


def draft_ui_oneshot_batch_plan(
    adapter: Any,
    *,
    audio_files: list[str],
    feature_names: list[str],
    target_event_folder: str,
    bank: str,
    bus: str,
    asset_subdirs: list[str] | None = None,
    source_asset_root: str | None = None,
    naming_template: str = "ui_{feature}",
    event_properties: dict[str, Any] | None = None,
    request: str = "Import a generic FMOD UI one-shot batch",
) -> dict[str, Any]:
    if not audio_files or len(audio_files) != len(feature_names):
        raise FmodUiBatchRefused(
            "audio_files and feature_names must be non-empty lists of equal length."
        )
    if len(set(feature_names)) != len(feature_names):
        raise FmodUiBatchRefused("feature_names must be unique within one batch.")
    if asset_subdirs is not None and source_asset_root not in (None, ""):
        raise FmodUiBatchRefused(
            "Use either asset_subdirs or source_asset_root, never both."
        )
    classification_root: Path | None = None
    if source_asset_root not in (None, ""):
        raw_root = Path(str(source_asset_root))
        junction_check = getattr(raw_root, "is_junction", None)
        if (
            not raw_root.is_absolute()
            or not raw_root.is_dir()
            or raw_root.is_symlink()
            or (callable(junction_check) and junction_check())
        ):
            raise FmodUiBatchRefused(
                "source_asset_root must be an existing absolute plain directory, not a link or junction."
            )
        classification_root = raw_root.resolve(strict=True)
    if asset_subdirs is None:
        classified_subdirs = [""] * len(audio_files)
    elif len(asset_subdirs) != len(audio_files):
        raise FmodUiBatchRefused(
            "asset_subdirs must be omitted or contain exactly one entry per audio file."
        )
    else:
        try:
            classified_subdirs = [normalize_asset_subdir(item) for item in asset_subdirs]
        except ValueError as exc:
            raise FmodUiBatchRefused(str(exc)) from exc
    if not _EVENT_PATH_RE.fullmatch(target_event_folder) or not _path_components_safe(
        target_event_folder, "event:/", allow_root=True
    ):
        raise FmodUiBatchRefused("target_event_folder must be event:/ or a safe path below it.")
    if not _BANK_PATH_RE.fullmatch(bank) or not _path_components_safe(
        bank, "bank:/", allow_root=False
    ):
        raise FmodUiBatchRefused("bank must be a non-root, safe bank:/ path.")
    if not _BUS_PATH_RE.fullmatch(bus) or not _path_components_safe(
        bus, "bus:/", allow_root=True
    ):
        raise FmodUiBatchRefused("bus must be a typed bus:/ path.")
    properties = dict(event_properties or {})
    if "note" in properties:
        raise FmodUiBatchRefused(
            "event_properties.note is reserved for the exact idempotency marker."
        )

    readiness = adapter.prepare_validation()
    if not readiness.get("apply_ready"):
        raise FmodUiBatchRefused(
            "The live FMOD project is not saved, clean, and bridge-ready: "
            + "; ".join(str(item) for item in readiness.get("problems") or [])
        )

    folder_ref, folder_ops = _folder_target(adapter, target_event_folder)
    bank_ref, bank_ops = _bank_target(adapter, bank)
    resolved_bus = adapter.resolve(bus)
    if not resolved_bus or resolved_bus.get("entity") not in {"MixerGroup", "MixerMaster"}:
        raise FmodUiBatchRefused("bus does not resolve to a live MixerGroup/MixerMaster: " + bus)

    operations: list[dict[str, Any]] = [*folder_ops, *bank_ops]
    preview_items: list[dict[str, Any]] = []
    destination_names: set[str] = set()
    event_names: set[str] = set()
    validated_asset_folders: set[str] = set()
    for index, (raw_file, feature, asset_subdir) in enumerate(
        zip(audio_files, feature_names, classified_subdirs), start=1
    ):
        source = Path(raw_file)
        if not source.is_absolute() or source.suffix.lower() != ".wav" or not source.is_file():
            raise FmodUiBatchRefused(
                "Every audio file must be an existing absolute .wav path: " + str(source)
            )
        source = source.resolve(strict=True)
        if classification_root is not None:
            try:
                relative_parent = source.parent.relative_to(classification_root)
            except ValueError as exc:
                raise FmodUiBatchRefused(
                    "Every audio file must resolve inside source_asset_root: " + str(source)
                ) from exc
            derived = relative_parent.as_posix()
            try:
                asset_subdir = normalize_asset_subdir("" if derived == "." else derived)
            except ValueError as exc:
                raise FmodUiBatchRefused(
                    "A source_asset_root-relative directory is not portable: " + derived
                ) from exc
        try:
            destination_rel = asset_relative_path(source.name, asset_subdir)
        except ValueError as exc:
            raise FmodUiBatchRefused(str(exc)) from exc
        if asset_subdir and asset_subdir.casefold() not in validated_asset_folders:
            asset_folder_ref = "asset:/" + asset_subdir
            folder = adapter.resolve(asset_folder_ref)
            if not folder or folder.get("entity") != "EncodableAsset":
                raise FmodUiBatchRefused(
                    "The classified destination must already exist as a Studio-visible FMOD AssetFolder: "
                    + asset_folder_ref
                )
            validated_asset_folders.add(asset_subdir.casefold())
        destination_key = destination_rel.casefold()
        if destination_key in destination_names:
            raise FmodUiBatchRefused(
                "Two source files share the same FMOD Assets-relative destination: "
                + destination_rel
            )
        destination_names.add(destination_key)
        name = _format_event_name(naming_template, feature, source.stem, index)
        if name.casefold() in event_names:
            raise FmodUiBatchRefused("The naming template produced duplicate event name: " + name)
        event_names.add(name.casefold())
        duration = _wav_duration(source)
        event_path = target_event_folder.rstrip("/") + "/" + name
        marker = _item_marker(
            source=source,
            feature=feature,
            event_path=event_path,
            bank=bank,
            bus=bus,
            duration=duration,
            properties=properties,
            asset_relative_path=destination_rel,
        )
        existing = adapter.resolve(event_path)
        if existing is not None:
            described = adapter.describe_object(event_path) or {}
            note = (described.get("properties") or {}).get("note")
            if existing.get("entity") != "Event" or note != marker:
                raise FmodUiBatchRefused(
                    "An existing object occupies the requested event path without the exact batch marker; refusing to merge: "
                    + event_path
                )
            _verify_existing_item(
                adapter,
                event_path=event_path,
                marker=marker,
                source=source,
                bank=bank,
                bus=bus,
                duration=duration,
                properties=properties,
                asset_relative_path=destination_rel,
            )
            operations.append(
                {
                    "id": f"skip_{index}",
                    "type": "verify",
                    "enabled": False,
                    "status": "skipped",
                    "description": "Already imported with the exact UI one-shot marker",
                    "data": {
                        "ref": event_path,
                        "check": "property_equals",
                        "property": "note",
                        "expected": marker,
                    },
                }
            )
            preview_items.append(
                {
                    "feature": feature,
                    "source_file": str(source),
                    "asset_relative_path": destination_rel,
                    "event": event_path,
                    "status": "skipped",
                }
            )
            continue

        prefix = f"item_{index}"
        operations.extend(
            [
                {
                    "id": prefix + "_audio",
                    "type": "import_audio",
                    "data": {
                        "source_file": str(source),
                        "asset_subdir": asset_subdir,
                    },
                },
                {
                    "id": prefix + "_event",
                    "type": "create_event",
                    "data": {"name": name, "parent_folder": folder_ref},
                },
                {
                    "id": prefix + "_instrument",
                    "type": "add_single_instrument",
                    "data": {
                        "event": "op:" + prefix + "_event",
                        "audio_file": "op:" + prefix + "_audio",
                        "track_name": "Audio 1",
                        "start_seconds": 0.0,
                        "length_seconds": duration,
                    },
                },
                {
                    "id": prefix + "_route",
                    "type": "route_event_output",
                    "data": {"event": "op:" + prefix + "_event", "bus": bus},
                },
                {
                    "id": prefix + "_bank",
                    "type": "assign_to_bank",
                    "data": {"event": "op:" + prefix + "_event", "bank": bank_ref},
                },
            ]
        )
        for prop, value in sorted(properties.items()):
            operations.append(
                {
                    "id": f"{prefix}_property_{prop}",
                    "type": "set_property",
                    "data": {"ref": "op:" + prefix + "_event", "property": prop, "value": value},
                }
            )
        operations.append(
            {
                "id": prefix + "_marker",
                "type": "set_property",
                "data": {"ref": "op:" + prefix + "_event", "property": "note", "value": marker},
            }
        )
        preview_items.append(
            {
                "feature": feature,
                "source_file": str(source),
                "source_sha256": sha256_file(source),
                "asset_relative_path": destination_rel,
                "duration_seconds": duration,
                "event": event_path,
                "status": "planned",
                "marker": marker,
            }
        )

    plan = make_fmod_plan(request, operations, title="FMOD generic UI one-shot batch")
    result = plan.to_dict()
    result["fmod_preview"] = preview_summary(plan)
    result["ui_oneshot_preview"] = {
        "items": preview_items,
        "classification": {
            "mode": (
                "source_asset_root"
                if classification_root is not None
                else "explicit"
                if asset_subdirs is not None
                else "assets_root"
            ),
            "source_asset_root": (
                str(classification_root) if classification_root is not None else None
            ),
        },
        "planned": sum(item["status"] == "planned" for item in preview_items),
        "skipped": sum(item["status"] == "skipped" for item in preview_items),
        "enabled_operations": sum(op.enabled for op in plan.operations),
        "target_event_folder": target_event_folder,
        "bank": bank,
        "bus": bus,
        "ownership_policy": "exact_marker_or_conflict",
    }
    return result


def _folder_target(adapter: Any, target: str) -> tuple[str, list[dict[str, Any]]]:
    existing = adapter.resolve(target)
    if existing is not None:
        if existing.get("entity") not in {"EventFolder", "MasterEventFolder"}:
            raise FmodUiBatchRefused("target_event_folder resolves to a non-folder: " + target)
        return target, []
    if target == "event:/":
        raise FmodUiBatchRefused("The root EventFolder does not resolve: event:/")
    parent, _, name = target.rpartition("/")
    if not parent or not name:
        raise FmodUiBatchRefused("target_event_folder must have a resolvable parent.")
    parent_ref = parent if parent != "event:" else "event:/"
    parent_object = adapter.resolve(parent_ref)
    if not parent_object or parent_object.get("entity") not in {"EventFolder", "MasterEventFolder"}:
        raise FmodUiBatchRefused(
            "The parent EventFolder does not resolve; nested implicit creation is refused: " + parent_ref
        )
    return "op:create_target_folder", [
        {
            "id": "create_target_folder",
            "type": "create_event_folder",
            "data": {"name": name, "parent_folder": parent_ref},
        }
    ]


def _bank_target(adapter: Any, target: str) -> tuple[str, list[dict[str, Any]]]:
    existing = adapter.resolve(target)
    if existing is not None:
        if existing.get("entity") != "Bank":
            raise FmodUiBatchRefused("bank resolves to a non-Bank object: " + target)
        return target, []
    parent, _, name = target.rpartition("/")
    if not parent or not name:
        raise FmodUiBatchRefused("bank must have a resolvable parent BankFolder.")
    parent_ref = parent if parent != "bank:" else "bank:/"
    parent_object = adapter.resolve(parent_ref)
    if not parent_object or parent_object.get("entity") not in {"BankFolder", "MasterBankFolder"}:
        raise FmodUiBatchRefused(
            "The parent BankFolder does not resolve; nested implicit creation is refused: "
            + parent_ref
        )
    return "op:create_target_bank", [
        {
            "id": "create_target_bank",
            "type": "create_bank",
            "data": {"name": name, "parent_folder": parent_ref},
        }
    ]


def draft_grouped_ui_oneshot_batch_plan(
    adapter: Any,
    *,
    groups: list[dict[str, Any]],
    request: str = "Import grouped FMOD UI one-shot batches",
) -> dict[str, Any]:
    """Draft several independently classified UI groups as one atomic review unit.

    Asset folders remain an explicit precondition.  Combining group plans here,
    rather than applying several plans in sequence, gives one diff/snapshot and
    avoids a first Apply making the project dirty before the later groups can be
    reviewed.
    """
    if not isinstance(groups, list) or not groups:
        raise FmodUiBatchRefused("groups must be a non-empty list.")

    seen_group_ids: set[str] = set()
    seen_sources: set[str] = set()
    seen_assets: set[str] = set()
    seen_events: set[str] = set()
    seen_folders: set[str] = set()
    pending_banks: set[str] = set()
    combined_operations: list[dict[str, Any]] = []
    group_previews: list[dict[str, Any]] = []

    for group_index, raw_group in enumerate(groups, start=1):
        if not isinstance(raw_group, dict):
            raise FmodUiBatchRefused("Every group must be an object.")
        allowed = {
            "id",
            "audio_files",
            "feature_names",
            "target_event_folder",
            "bank",
            "bus",
            "asset_subdirs",
            "naming_template",
            "event_properties",
        }
        unknown = sorted(set(raw_group) - allowed)
        if unknown:
            raise FmodUiBatchRefused(
                "A grouped UI batch contains unknown fields: " + ", ".join(unknown)
            )
        group_id = str(raw_group.get("id") or "")
        if not _GROUP_ID_RE.fullmatch(group_id) or group_id.casefold() in seen_group_ids:
            raise FmodUiBatchRefused(
                "Every group id must be a unique 1-64 character safe identifier."
            )
        seen_group_ids.add(group_id.casefold())

        required = (
            "audio_files",
            "feature_names",
            "target_event_folder",
            "bank",
            "bus",
            "asset_subdirs",
        )
        missing = [name for name in required if name not in raw_group]
        if missing:
            raise FmodUiBatchRefused(
                "A grouped UI batch is missing required fields: " + ", ".join(missing)
            )
        audio_files = raw_group["audio_files"]
        feature_names = raw_group["feature_names"]
        asset_subdirs = raw_group["asset_subdirs"]
        if (
            not isinstance(audio_files, list)
            or not isinstance(feature_names, list)
            or not isinstance(asset_subdirs, list)
            or len(audio_files) != len(feature_names)
            or len(audio_files) != len(asset_subdirs)
            or not audio_files
        ):
            raise FmodUiBatchRefused(
                "Each group needs non-empty, equally sized audio_files, feature_names, and asset_subdirs lists."
            )

        target_event_folder = str(raw_group["target_event_folder"])
        bank = str(raw_group["bank"])
        naming_template = str(raw_group.get("naming_template") or "ui_{feature}")
        if target_event_folder != "event:/" and target_event_folder.casefold() in seen_folders:
            raise FmodUiBatchRefused(
                "Two groups target the same EventFolder; split or merge them before drafting: "
                + target_event_folder
            )
        seen_folders.add(target_event_folder.casefold())
        if adapter.resolve(bank) is None:
            if bank.casefold() in pending_banks:
                raise FmodUiBatchRefused(
                    "Two groups would create the same missing Bank: " + bank
                )
            pending_banks.add(bank.casefold())

        for item_index, (source_file, feature, asset_subdir) in enumerate(
            zip(audio_files, feature_names, asset_subdirs), start=1
        ):
            source = Path(str(source_file))
            source_key = str(source.resolve(strict=False)).casefold()
            if source_key in seen_sources:
                raise FmodUiBatchRefused(
                    "A source WAV appears in more than one group: " + str(source)
                )
            seen_sources.add(source_key)
            try:
                destination = asset_relative_path(source.name, asset_subdir)
            except ValueError as exc:
                raise FmodUiBatchRefused(str(exc)) from exc
            if destination.casefold() in seen_assets:
                raise FmodUiBatchRefused(
                    "Two groups classify to the same FMOD Assets path: " + destination
                )
            seen_assets.add(destination.casefold())
            event_name = _format_event_name(
                naming_template, str(feature), source.stem, item_index
            )
            event_path = target_event_folder.rstrip("/") + "/" + event_name
            if event_path.casefold() in seen_events:
                raise FmodUiBatchRefused(
                    "Two groups create the same Event path: " + event_path
                )
            seen_events.add(event_path.casefold())

        group_result = draft_ui_oneshot_batch_plan(
            adapter,
            audio_files=[str(item) for item in audio_files],
            feature_names=[str(item) for item in feature_names],
            target_event_folder=target_event_folder,
            bank=bank,
            bus=str(raw_group["bus"]),
            asset_subdirs=[str(item) for item in asset_subdirs],
            naming_template=naming_template,
            event_properties=raw_group.get("event_properties"),
            request=request,
        )
        operations = _prefix_group_operations(group_result["operations"], group_id)
        combined_operations.extend(operations)
        preview = dict(group_result["ui_oneshot_preview"])
        preview["id"] = group_id
        group_previews.append(preview)

    plan = make_fmod_plan(request, combined_operations, title="FMOD grouped UI one-shot batch")
    result = plan.to_dict()
    result["fmod_preview"] = preview_summary(plan)
    all_items = [item for group in group_previews for item in group["items"]]
    result["ui_oneshot_preview"] = {
        "groups": group_previews,
        "items": all_items,
        "planned": sum(item["status"] == "planned" for item in all_items),
        "skipped": sum(item["status"] == "skipped" for item in all_items),
        "enabled_operations": sum(op.enabled for op in plan.operations),
        "ownership_policy": "exact_marker_or_conflict",
    }
    return result


def _prefix_group_operations(
    operations: list[dict[str, Any]], group_id: str
) -> list[dict[str, Any]]:
    """Keep every operation reference local when several plans are combined."""
    ids = [str(operation["id"]) for operation in operations]
    mapping = {old: group_id + "_" + old for old in ids}

    def replace(value: Any) -> Any:
        if isinstance(value, str) and value.startswith("op:"):
            old = value[3:]
            return "op:" + mapping.get(old, old)
        if isinstance(value, list):
            return [replace(item) for item in value]
        if isinstance(value, dict):
            return {key: replace(item) for key, item in value.items()}
        return value

    prefixed: list[dict[str, Any]] = []
    for operation in operations:
        copied = replace(deepcopy(operation))
        copied["id"] = mapping[str(operation["id"])]
        prefixed.append(copied)
    return prefixed


def _format_event_name(template: str, feature: str, stem: str, index: int) -> str:
    fields = set(re.findall(r"\{([A-Za-z_][A-Za-z0-9_]*)\}", template))
    if fields - _ALLOWED_TEMPLATE_FIELDS:
        raise FmodUiBatchRefused(
            "naming_template may only use {feature}, {stem}, and {index}."
        )
    try:
        value = template.format(feature=feature, stem=stem, index=index)
    except (KeyError, ValueError) as exc:
        raise FmodUiBatchRefused("Invalid naming_template: " + str(exc)) from exc
    if not is_safe_fmod_name(value):
        raise FmodUiBatchRefused("The naming template produced an unsafe FMOD name: " + value)
    return value


def _path_components_safe(
    value: str, prefix: str, *, allow_root: bool, exactly_one: bool = False
) -> bool:
    if not value.startswith(prefix):
        return False
    tail = value[len(prefix) :]
    if not tail:
        return allow_root
    parts = tail.split("/")
    if exactly_one and len(parts) != 1:
        return False
    return all(is_safe_fmod_name(part) for part in parts)


def _verify_existing_item(
    adapter: Any,
    *,
    event_path: str,
    marker: str,
    source: Path,
    bank: str,
    bus: str,
    duration: float,
    properties: dict[str, Any],
    asset_relative_path: str,
) -> None:
    inspect = getattr(adapter, "inspect_ui_oneshot", None)
    if not callable(inspect):
        raise FmodUiBatchRefused(
            "The adapter cannot verify an existing UI one-shot's owned structure; "
            "refusing to treat its marker as sufficient: " + event_path
        )
    try:
        observed = inspect(event_path, property_names=tuple(sorted(properties)))
    except Exception as exc:
        raise FmodUiBatchRefused(
            "The existing UI one-shot could not be fully inspected; refusing to skip: "
            + event_path
            + " ("
            + str(exc)
            + ")"
        ) from exc
    problems: list[str] = []
    if not observed or observed.get("entity") != "Event" or not observed.get("isValid"):
        problems.append("the marked Event is missing or invalid")
    if str((observed or {}).get("note") or "") != marker:
        problems.append("the ownership marker changed during inspection")
    banks = sorted(str(item) for item in (observed or {}).get("banks") or [])
    if banks != [bank]:
        problems.append("Bank assignment is " + repr(banks) + ", expected exactly " + repr([bank]))
    if str((observed or {}).get("output") or "") != bus:
        problems.append(
            "output routing is " + repr((observed or {}).get("output")) + ", expected " + repr(bus)
        )
    if int((observed or {}).get("groupTrackCount") or 0) != 1:
        problems.append("the Event no longer has exactly one owned GroupTrack")
    if int((observed or {}).get("moduleCount") or 0) != 1:
        problems.append("the owned GroupTrack no longer has exactly one instrument module")
    sounds = list((observed or {}).get("sounds") or [])
    if len(sounds) != 1:
        problems.append("the Event no longer has exactly one SingleSound")
    else:
        sound = sounds[0]
        if not sound.get("audioFile"):
            problems.append("the SingleSound has no AudioFile relationship")
        if not _numbers_close(sound.get("start"), 0.0):
            problems.append("the SingleSound start time changed")
        if not _numbers_close(sound.get("length"), duration):
            problems.append("the SingleSound duration changed")
        asset = Path(str(sound.get("assetPath") or ""))
        if not asset.is_absolute() or not asset.is_file():
            problems.append("the copied FMOD Assets file is missing or unreadable")
        else:
            expected_parts = [item.casefold() for item in asset_relative_path.split("/")]
            actual_parts = [item.casefold() for item in asset.parts]
            if actual_parts[-len(expected_parts) :] != expected_parts:
                problems.append(
                    "the copied asset path is not classified under "
                    + repr(asset_relative_path)
                )
            if sha256_file(asset) != sha256_file(source):
                problems.append("the copied FMOD Assets file content no longer matches the source")
    observed_properties = dict((observed or {}).get("properties") or {})
    for name, expected in sorted(properties.items()):
        if not _values_equal(observed_properties.get(name), expected):
            problems.append("Event property " + name + " changed after the marker was written")
    if problems:
        raise FmodUiBatchRefused(
            "The exact marker exists, but its owned UI one-shot structure drifted; "
            "refusing to report an idempotent skip for "
            + event_path
            + ": "
            + "; ".join(problems)
        )


def _numbers_close(actual: Any, expected: float) -> bool:
    try:
        return abs(float(actual) - float(expected)) <= 1e-6
    except (TypeError, ValueError):
        return False


def _values_equal(actual: Any, expected: Any) -> bool:
    if isinstance(expected, (int, float)) and not isinstance(expected, bool):
        return _numbers_close(actual, float(expected))
    return actual == expected


def _wav_duration(path: Path) -> float:
    try:
        with wave.open(str(path), "rb") as stream:
            rate = stream.getframerate()
            frames = stream.getnframes()
    except (wave.Error, EOFError) as exc:
        raise FmodUiBatchRefused("Cannot read WAV duration for " + str(path) + ": " + str(exc)) from exc
    if rate <= 0 or frames <= 0:
        raise FmodUiBatchRefused("WAV has no positive sample rate or frames: " + str(path))
    return frames / float(rate)


def _item_marker(
    *,
    source: Path,
    feature: str,
    event_path: str,
    bank: str,
    bus: str,
    duration: float,
    properties: dict[str, Any],
    asset_relative_path: str,
) -> str:
    payload = {
        "source_sha256": sha256_file(source),
        "feature": feature,
        "event": event_path,
        "bank": bank,
        "bus": bus,
        "duration_seconds": duration,
        "properties": properties,
    }
    # Preserve the v1 root-import marker byte-for-byte. Existing owned events
    # must remain idempotent after this optional feature is introduced.
    if "/" in asset_relative_path:
        payload["asset_relative_path"] = asset_relative_path
    raw = json.dumps(payload, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return MARKER_PREFIX + hashlib.sha256(raw.encode("utf-8")).hexdigest()
