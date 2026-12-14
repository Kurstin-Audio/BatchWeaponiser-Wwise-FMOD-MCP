"""Official WAAPI SoundBank generate/convert with honest disk snapshots.

ak.wwise.core.soundbank.generate writes to the project's platform
soundBankPath only when writeToDisk is true; the official default is false.
There is no official WAAPI argument here to redirect that output folder.
Generation is not a Wwise undo-group operation. clearAudioFileCache, if
acked, officially clears the whole cache for every platform.

A disk generate is admitted only for already-existing named SoundBanks,
explicit platforms, and either an explicit language list or skipLanguages.
An omitted bank list would officially generate every user-defined bank and
is refused without a separate product admission, which this module does
not grant. A missing bank name is refused rather than allowing official
temporary SoundBank creation.

convertExternalSources requires a real wsources input file. Optional
output is official; when omitted the official default is
WwiseProject/.cache/ExternalSources/Platform.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Mapping

from batchweaponiser.wwise.wwise_apply_authorization import (
    E_BANK_NOT_FOUND,
    E_CLEAR_CACHE_NOT_ACKED,
    E_CONVERT_SOURCE_MISSING,
    E_GENERATE_BANKS_REQUIRED,
    E_GENERATE_LANGUAGE_REQUIRED,
    E_GENERATE_PLATFORM_REQUIRED,
    E_OUTPUT_OVERWRITE_NOT_ACKED,
    WwiseApplyRefused,
)


def project_output_layout(project_info: Mapping[str, Any] | None) -> dict[str, Any]:
    raw = dict(project_info or {})
    platforms = []
    for item in raw.get("platforms") or []:
        if not isinstance(item, Mapping):
            continue
        platforms.append(
            {
                "id": item.get("id"),
                "name": item.get("name"),
                "baseName": item.get("baseName"),
                "baseDisplayName": item.get("baseDisplayName"),
                "soundBankPath": item.get("soundBankPath") or "",
                "copiedMediaPath": item.get("copiedMediaPath") or "",
            }
        )
    languages = []
    for item in raw.get("languages") or []:
        if not isinstance(item, Mapping):
            continue
        languages.append(
            {
                "id": item.get("id"),
                "name": item.get("name"),
                "shortId": item.get("shortId"),
            }
        )
    return {
        "project_path": str(raw.get("path") or ""),
        "platforms": platforms,
        "languages": languages,
        "currentPlatformId": raw.get("currentPlatformId"),
        "currentLanguageId": raw.get("currentLanguageId"),
        "referenceLanguageId": raw.get("referenceLanguageId"),
        "not_undoable": True,
        "write_to_disk_default": False,
        "output_path_overridable_in_waapi_generate": False,
    }


def fingerprint_directory(root: str | Path) -> dict[str, str]:
    base = Path(root)
    found: dict[str, str] = {}
    if not base.exists():
        return found
    for path in base.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(base).as_posix()
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        found[rel] = digest
    return found


def diff_fingerprints(before: Mapping[str, str], after: Mapping[str, str]) -> dict[str, Any]:
    before_keys = set(before)
    after_keys = set(after)
    added = sorted(after_keys - before_keys)
    removed = sorted(before_keys - after_keys)
    changed = sorted(key for key in before_keys & after_keys if before[key] != after[key])
    return {
        "added": added,
        "removed": removed,
        "changed": changed,
        "identical": not (added or removed or changed),
    }


def _string_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        text = value.strip()
        return [text] if text else []
    items = []
    for item in value:
        text = str(item or "").strip()
        if text:
            items.append(text)
    return items


def _bank_entries(value: Any) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    if isinstance(value, str) or value is None:
        names = _string_list(value)
        return [{"name": name} for name in names]
    for item in value or []:
        if isinstance(item, str):
            name = item.strip()
            if name:
                entries.append({"name": name})
            continue
        if not isinstance(item, Mapping):
            continue
        name = str(item.get("name") or item.get("bank_name") or item.get("soundbank") or "").strip()
        if not name:
            continue
        entry: dict[str, Any] = {"name": name}
        if item.get("rebuild") is True:
            entry["rebuild"] = True
        entries.append(entry)
    return entries


def resolve_existing_soundbank(service: Any, name: str) -> dict[str, Any] | None:
    """Resolve a SoundBank by official path/id, or by exact name among ofType SoundBank."""

    text = str(name or "").strip()
    if not text:
        return None
    if text.startswith("\\") or text.startswith("{"):
        found = service.get_object(text, ["id", "name", "type", "path"])
        if found and found.get("id"):
            return found
        return None
    result = service.call(
        "ak.wwise.core.object.get",
        {
            "from": {"ofType": ["SoundBank"]},
            "options": {"return": ["id", "name", "type", "path"]},
        },
    ) or {}
    for item in result.get("return") or []:
        if not isinstance(item, Mapping):
            continue
        if str(item.get("name") or "") == text:
            return dict(item)
    return None



def existing_files_in_output_dirs(output_dirs: list[Mapping[str, Any]]) -> list[str]:
    found: list[str] = []
    for item in output_dirs:
        root = str(item.get("soundBankPath") or item.get("output") or "").strip()
        if not root:
            continue
        base = Path(root)
        if not base.exists():
            continue
        for path in base.rglob("*"):
            if path.is_file():
                found.append(str(path))
    return found


def refuse_unacked_overwrite(output_dirs: list[Mapping[str, Any]], data: Mapping[str, Any], *, first_state: Mapping[str, Any]) -> None:
    existing = existing_files_in_output_dirs(output_dirs)
    if existing and data.get("ack_overwrite_existing") is not True:
        raise WwiseApplyRefused(
            "writeToDisk or convert output would run in a folder that already has files. "
            "Existing files will not be overwritten unless ack_overwrite_existing is true. "
            "Even then, changed existing files cannot be silently restored; only files this "
            "operation adds can be unlinked.",
            E_OUTPUT_OVERWRITE_NOT_ACKED,
            existing_files=existing,
            first_state_snapshot=first_state,
            controlled_output_roots=[
                str(item.get("soundBankPath") or item.get("output") or "") for item in output_dirs
            ],
        )


def admit_generate_soundbanks(
    data: Mapping[str, Any],
    *,
    layout: Mapping[str, Any],
    resolve_bank,
) -> dict[str, Any]:
    banks = _bank_entries(data.get("soundbanks") or data.get("bank_names") or data.get("soundbank"))
    if not banks:
        raise WwiseApplyRefused(
            "generate_soundbanks requires an explicit list of existing SoundBank names; "
            "an omitted list would officially generate every user-defined bank.",
            E_GENERATE_BANKS_REQUIRED,
        )
    platforms = _string_list(data.get("platforms") or data.get("platform"))
    if not platforms:
        raise WwiseApplyRefused(
            "generate_soundbanks requires an explicit platform list so disk output stays bounded.",
            E_GENERATE_PLATFORM_REQUIRED,
        )
    skip_languages = bool(data.get("skip_languages") or data.get("skipLanguages"))
    languages = _string_list(data.get("languages") or data.get("language"))
    if not skip_languages and not languages:
        raise WwiseApplyRefused(
            "generate_soundbanks requires an explicit language list, or skip_languages=true.",
            E_GENERATE_LANGUAGE_REQUIRED,
        )
    if data.get("clear_audio_file_cache") or data.get("clearAudioFileCache"):
        if data.get("ack_clear_audio_file_cache") is not True:
            raise WwiseApplyRefused(
                "clearAudioFileCache officially clears the whole Wwise audio file cache "
                "for every platform. It is refused unless ack_clear_audio_file_cache is true.",
                E_CLEAR_CACHE_NOT_ACKED,
            )
    resolved = []
    for entry in banks:
        found = resolve_bank(entry["name"])
        if not found or not found.get("id"):
            raise WwiseApplyRefused(
                "SoundBank not found: " + entry["name"] + ". Temporary official bank creation is not admitted.",
                E_BANK_NOT_FOUND,
                soundbank=entry["name"],
            )
        resolved.append({**entry, "id": found["id"], "path": found.get("path"), "type": found.get("type")})

    platform_layout = []
    known = list(layout.get("platforms") or [])
    for name in platforms:
        match = next(
            (
                item
                for item in known
                if str(item.get("name") or "") == name
                or str(item.get("id") or "") == name
                or str(item.get("baseName") or "") == name
            ),
            None,
        )
        if match is None:
            raise WwiseApplyRefused(
                "Platform is not in the official project layout: " + name,
                E_GENERATE_PLATFORM_REQUIRED,
                platform=name,
            )
        platform_layout.append(match)

    write_to_disk = bool(data.get("write_to_disk") if "write_to_disk" in data else data.get("writeToDisk"))
    args: dict[str, Any] = {
        "soundbanks": [{"name": item["name"], **({"rebuild": True} if item.get("rebuild") else {})} for item in resolved],
        "platforms": platforms,
        "writeToDisk": write_to_disk,
    }
    if skip_languages:
        args["skipLanguages"] = True
    else:
        args["languages"] = languages
    if data.get("rebuild_soundbanks") or data.get("rebuildSoundBanks"):
        args["rebuildSoundBanks"] = True
    if data.get("rebuild_init_bank") or data.get("rebuildInitBank"):
        args["rebuildInitBank"] = True
    if data.get("ack_clear_audio_file_cache") is True and (
        data.get("clear_audio_file_cache") or data.get("clearAudioFileCache")
    ):
        args["clearAudioFileCache"] = True

    output_dirs = [
        {
            "platform": item.get("name"),
            "soundBankPath": item.get("soundBankPath") or "",
            "copiedMediaPath": item.get("copiedMediaPath") or "",
        }
        for item in platform_layout
    ]
    first_state = snapshot_output_dirs(output_dirs)
    if write_to_disk:
        refuse_unacked_overwrite(output_dirs, data, first_state=first_state)
    return {
        "args": args,
        "banks": resolved,
        "first_state_snapshot": first_state,
        "platforms": platform_layout,
        "languages": languages,
        "skip_languages": skip_languages,
        "write_to_disk": write_to_disk,
        "output_dirs": output_dirs,
        "not_undoable": True,
        "undo_scope": "none",
        "waapi": "ak.wwise.core.soundbank.generate",
        "output_path_overridable_in_waapi_generate": False,
    }


def admit_convert_external_sources(data: Mapping[str, Any]) -> dict[str, Any]:
    raw_sources = data.get("sources") or []
    if isinstance(raw_sources, Mapping):
        raw_sources = [raw_sources]
    sources: list[dict[str, Any]] = []
    for item in raw_sources:
        if not isinstance(item, Mapping):
            continue
        input_path = str(item.get("input") or item.get("source_file") or item.get("wsources") or "").strip()
        platform = str(item.get("platform") or "").strip()
        output = str(item.get("output") or "").strip()
        if not input_path or not platform:
            continue
        if not Path(input_path).is_file():
            raise WwiseApplyRefused(
                "External source definition file does not exist: " + input_path,
                E_CONVERT_SOURCE_MISSING,
                input=input_path,
                platform=platform,
            )
        entry: dict[str, Any] = {"input": input_path, "platform": platform}
        if output:
            entry["output"] = output
        sources.append(entry)
    if not sources:
        raise WwiseApplyRefused(
            "convert_external_sources requires sources[].input (an existing .wsources file) and sources[].platform.",
            E_CONVERT_SOURCE_MISSING,
        )
    output_dirs = [{"output": item["output"], "platform": item.get("platform")} for item in sources if item.get("output")]
    first_state = snapshot_output_dirs(output_dirs) if output_dirs else {"directories": []}
    if output_dirs:
        refuse_unacked_overwrite(output_dirs, data, first_state=first_state)
    return {
        "args": {"sources": sources},
        "sources": sources,
        "first_state_snapshot": first_state,
        "not_undoable": True,
        "undo_scope": "none",
        "waapi": "ak.wwise.core.soundbank.convertExternalSources",
        "default_output_if_omitted": "WwiseProject/.cache/ExternalSources/Platform",
    }


def snapshot_output_dirs(output_dirs: list[Mapping[str, Any]]) -> dict[str, Any]:
    snaps: list[dict[str, Any]] = []
    for item in output_dirs:
        path = str(item.get("soundBankPath") or item.get("output") or "").strip()
        snaps.append(
            {
                **dict(item),
                "path": path,
                "fingerprint": fingerprint_directory(path) if path else {},
            }
        )
    return {"directories": snaps}


def apply_generate_soundbanks(service: Any, admission: Mapping[str, Any]) -> dict[str, Any]:
    before = snapshot_output_dirs(list(admission.get("output_dirs") or []))
    result = service.call("ak.wwise.core.soundbank.generate", dict(admission["args"])) or {}
    after = snapshot_output_dirs(list(admission.get("output_dirs") or []))
    diffs = []
    written: list[str] = []
    for left, right in zip(before["directories"], after["directories"]):
        change = diff_fingerprints(left.get("fingerprint") or {}, right.get("fingerprint") or {})
        root = right.get("path") or ""
        diffs.append({"path": root, **change})
        for rel in change["added"] + change["changed"]:
            written.append(str(Path(root) / rel) if root else rel)
    changed_existing = []
    added_only = []
    for item in diffs:
        root = item.get("path") or ""
        for rel in item.get("changed") or []:
            changed_existing.append(str(Path(root) / rel) if root else rel)
        for rel in item.get("added") or []:
            added_only.append(str(Path(root) / rel) if root else rel)
    recovery = "none" if not admission.get("write_to_disk") else (
        "complete_added_only" if not changed_existing else "partial_changed_existing_remain"
    )
    return {
        "official_result": result,
        "official_error": result.get("error") if isinstance(result, Mapping) else None,
        "write_to_disk": admission.get("write_to_disk"),
        "not_undoable": True,
        "output_diff": diffs,
        "written_files": written,
        "added_files": added_only,
        "changed_existing_files": changed_existing,
        "first_state_snapshot": before,
        "disk_recovery": recovery,
        "cannot_silently_restore_changed_existing": bool(changed_existing),
        "controlled_output_roots": [item.get("path") for item in after.get("directories") or []],
        "banks": admission.get("banks"),
        "waapi": "ak.wwise.core.soundbank.generate",
    }


def apply_convert_external_sources(service: Any, admission: Mapping[str, Any]) -> dict[str, Any]:
    output_dirs = []
    for item in admission.get("sources") or []:
        output = str(item.get("output") or "").strip()
        if output:
            output_dirs.append({"output": output, "platform": item.get("platform")})
    before = snapshot_output_dirs(output_dirs) if output_dirs else {"directories": []}
    result = service.call("ak.wwise.core.soundbank.convertExternalSources", dict(admission["args"])) or {}
    after = snapshot_output_dirs(output_dirs) if output_dirs else {"directories": []}
    diffs = []
    written: list[str] = []
    for left, right in zip(before["directories"], after["directories"]):
        change = diff_fingerprints(left.get("fingerprint") or {}, right.get("fingerprint") or {})
        root = right.get("path") or ""
        diffs.append({"path": root, **change})
        for rel in change["added"] + change["changed"]:
            written.append(str(Path(root) / rel) if root else rel)
    changed_existing = []
    added_only = []
    for item in diffs:
        root = item.get("path") or ""
        for rel in item.get("changed") or []:
            changed_existing.append(str(Path(root) / rel) if root else rel)
        for rel in item.get("added") or []:
            added_only.append(str(Path(root) / rel) if root else rel)
    return {
        "official_result": result,
        "not_undoable": True,
        "output_diff": diffs,
        "written_files": written,
        "added_files": added_only,
        "changed_existing_files": changed_existing,
        "first_state_snapshot": before,
        "disk_recovery": "complete_added_only" if not changed_existing else "partial_changed_existing_remain",
        "cannot_silently_restore_changed_existing": bool(changed_existing),
        "sources": admission.get("sources"),
        "waapi": "ak.wwise.core.soundbank.convertExternalSources",
        "output_snapshot_limited_to_explicit_output": not bool(output_dirs),
    }


def restore_written_files(diff: Mapping[str, Any]) -> dict[str, Any]:
    """Remove files this generate added. Changed files are not silently overwritten."""

    removed = []
    remaining = []
    for item in diff.get("output_diff") or []:
        root = Path(str(item.get("path") or ""))
        for rel in item.get("added") or []:
            path = root / rel if str(root) else Path(rel)
            try:
                if path.is_file():
                    path.unlink()
                    removed.append(str(path))
                else:
                    remaining.append(str(path))
            except OSError:
                remaining.append(str(path))
        for rel in item.get("changed") or []:
            remaining.append(str(root / rel if str(root) else Path(rel)))
    return {
        "removed": removed,
        "remaining": remaining,
        "restored": not remaining,
        "full_disk_recovery": not remaining,
        "note": "Only files this operation added are unlinked. Changed existing files are left in remaining and are not silently overwritten or restored.",
    }
