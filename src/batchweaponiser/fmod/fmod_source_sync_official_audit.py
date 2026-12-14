"""Read-only official SourceSync audit from Script Server metadata only.

This path never walks Assets, never reads file audio or keys.txt, never
supplies allow_root, never writes tool state, and never mints or spends a
token. A complete official two-read is not write or recovery qualification.
Public prepare_fmod_source_sync remains a state-writing filesystem preview and
must not be used as this read-only exercise.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Mapping

from batchweaponiser.fmod.fmod_official_audiotable_consumers import (
    installed_official_audiotable_relationship_catalog,
    installed_official_programmersound_relationship_catalog,
    qualify_official_audiotable_lexical_source_paths,
    qualify_official_audiotable_programmer_sound_census,
)
from batchweaponiser.fmod.fmod_official_audiotable_prepare_integrity import (
    compose_official_audiotable_prepare_integrity,
    evidence_fields_from_official_programmersound_census,
)
from batchweaponiser.fmod.fmod_official_audiotable_source_audit import unperformed_official_audiotable_source_audit
from batchweaponiser.fmod.fmod_official_bounded_two_read import OFFICIAL_TWO_READ_UNOBTAINED, live_identity_map
from batchweaponiser.fmod.fmod_official_workspace_locale_relationships import (
    qualify_official_workspace_locale_relationships_from_census,
    unperformed_official_workspace_locale_audit,
)


def official_programmersound_census_reader_is_packaged(source: str) -> bool:
    return (
        type(source) is str
        and source.count("BEGIN OFFICIAL PROGRAMMERSOUND CENSUS READ") == 1
        and source.count("END OFFICIAL PROGRAMMERSOUND CENSUS READ") == 1
        and "function readOfficialProgrammerSoundCensus" in source
        and ".setValue(" not in source
        and "studio.project.save" not in source
        and "studio.project.build" not in source
    )


def compose_official_programmersound_census_two_read(first: Mapping[str, Any], second: Mapping[str, Any]) -> dict[str, Any]:
    composed = dict(first)
    composed["audio_tables_second"] = list(second.get("audio_tables") or [])
    composed["programmer_sounds_second"] = list(second.get("programmer_sounds") or [])
    composed["programmer_sounds_derived_second"] = list(second.get("programmer_sounds_derived") or [])
    composed["locales_second"] = list(second.get("locales") or [])
    composed["entities_second"] = dict(second.get("entities") or {})
    composed["project_file_path_second"] = second.get("project_file_path")
    composed["workspace_id_second"] = second.get("workspace_id")
    composed["project_settings_second"] = second.get("project_settings")
    composed["workspace_relationships_second"] = second.get("workspace_relationships")
    composed["writes_performed"] = first.get("writes_performed") is True or second.get("writes_performed") is True
    composed["truncated"] = first.get("truncated") is True or second.get("truncated") is True
    composed["official_reader"] = first.get("official_reader") is True and second.get("official_reader") is True
    problems = [item for item in list(first.get("problems") or []) + list(second.get("problems") or []) if type(item) is str]
    if (first.get("entities") or {}) != (second.get("entities") or {}):
        problems.append("official ProgrammerSound entity schema changed between official read passes")
    if first.get("project_file_path") != second.get("project_file_path") or first.get("workspace_id") != second.get("workspace_id"):
        problems.append("official ProgrammerSound census project identity changed between official read passes")
    def ids(rows):
        return tuple(sorted({row.get("id") for row in (rows or []) if isinstance(row, dict) and type(row.get("id")) is str}))
    for label, field in (("AudioTable", "audio_tables"), ("ProgrammerSound", "programmer_sounds"), ("Locale", "locales")):
        if ids(first.get(field)) != ids(second.get(field)):
            problems.append("official " + label + " instances changed between official read passes")
    composed["problems"] = list(dict.fromkeys(problems))
    return composed


def official_source_sync_audit_cas_payload(
    *,
    integrity: Mapping[str, Any],
    live_identity: Mapping[str, Any] | None,
    live_provenance: Mapping[str, Any] | None,
) -> dict[str, Any] | None:
    if integrity.get("prepare_integrity_qualified") is True or integrity.get("read_qualified") is True or integrity.get("qualified") is True:
        return None
    provenance = dict(live_provenance or {})
    if provenance.get("complete") is not True:
        return None
    identity = dict(live_identity or {})
    project_path = identity.get("project_path")
    workspace_id = identity.get("workspace_id")
    if type(project_path) is not str or not project_path or type(workspace_id) is not str or not workspace_id:
        return None
    return {
        "read_scope": "official_source_sync_script_server_audit",
        "qualification_kind": "official_source_sync_script_server_audit",
        "project_path": project_path.replace("\\", "/"),
        "workspace_id": workspace_id,
        "official_managed_property_two_read": provenance.get("official_managed_property_two_read") is True,
        "official_relationship_two_read": provenance.get("official_relationship_two_read") is True,
        "physical_scan_performed": False,
        "keys_txt_read": False,
        "official_package_audio_scanned": False,
        "official_one_way_census_complete": integrity.get("official_one_way_census_complete") is True,
        "official_find_instances_census_complete": integrity.get("official_find_instances_census_complete") is True,
        "official_derived_types_accounted": integrity.get("official_derived_types_accounted") is True,
        "official_bidirectional_census_agrees": integrity.get("official_bidirectional_census_agrees") is True,
        "official_locale_catalog_listed": integrity.get("official_locale_catalog_listed") is True,
        "all_studio_consumers_verified": False,
        "external_consumers_verified": False,
        "read_source": provenance.get("read_source"),
        "reader_sha256": provenance.get("reader_sha256"),
        "prepare_integrity_qualified": False,
    }


def inspect_source_sync_official_audit(adapter: Any, *, confirm_project_path: str | None = None) -> dict[str, Any]:
    """Public read-only official SourceSync audit. No filesystem audio/keys, no writes."""
    before = adapter.check_connection()
    live_identity = live_identity_map(before)
    if type(confirm_project_path) is str:
        if confirm_project_path != before.project_path:
            raise ValueError("confirm_project_path must exactly equal the reviewed live project")
    receipt = adapter.inspect_official_programmersound_census()
    after = adapter.check_connection()
    after_identity = live_identity_map(after)
    provenance = receipt.get("_live_provenance") if isinstance(receipt, dict) else None
    identity = receipt.get("_live_identity") if isinstance(receipt, dict) else live_identity
    if after_identity != live_identity or (identity and identity.get("project_path") and identity.get("project_path") != live_identity.get("project_path")):
        provenance = {
            "complete": False,
            "official_managed_property_two_read": False,
            "official_relationship_two_read": False,
            "reason": "live project identity changed during official SourceSync audit",
        }
    physical = unperformed_official_audiotable_source_audit(
        "confined physical source audit was not performed because no explicit allow_root was supplied"
    )
    if not isinstance(receipt, dict) or receipt.get("official_reader") is not True or (provenance or {}).get("complete") is not True:
        integrity = compose_official_audiotable_prepare_integrity(
            consumer_audit={"official_parser": False},
            lexical_audit={"official_parser": False},
            physical_audit=physical,
            workspace_locale_audit=unperformed_official_workspace_locale_audit(),
        )
        problems = list(receipt.get("problems") or []) if isinstance(receipt, dict) else [OFFICIAL_TWO_READ_UNOBTAINED]
        if provenance and provenance.get("reason"):
            problems.append(str(provenance["reason"]))
        return _display(
            official_census=receipt if isinstance(receipt, dict) else {"official_reader": False, "problems": problems},
            official_audit={},
            official_lexical={},
            official_physical=physical,
            official_workspace_locales=unperformed_official_workspace_locale_audit(),
            official_prepare_integrity=integrity,
            live_identity=live_identity,
            live_provenance=provenance or {"complete": False, "reason": OFFICIAL_TWO_READ_UNOBTAINED},
            problems=list(dict.fromkeys([item for item in problems if type(item) is str] + [OFFICIAL_TWO_READ_UNOBTAINED])),
        )

    attached = evidence_fields_from_official_programmersound_census(
        receipt,
        expected_project_path=live_identity.get("project_path"),
        expected_workspace_id=live_identity.get("workspace_id"),
    )
    if attached.get("ok") is not True:
        integrity = compose_official_audiotable_prepare_integrity(
            consumer_audit={"official_parser": False},
            lexical_audit={"official_parser": False},
            physical_audit=physical,
            workspace_locale_audit=unperformed_official_workspace_locale_audit(),
        )
        problems = list(attached.get("problems") or []) + [OFFICIAL_TWO_READ_UNOBTAINED]
        if provenance and provenance.get("reason"):
            problems.append(str(provenance["reason"]))
        failed_provenance = dict(provenance or {}, complete=False, reason="; ".join(problems))
        return _display(
            official_census=receipt,
            official_audit={},
            official_lexical={},
            official_physical=physical,
            official_workspace_locales=unperformed_official_workspace_locale_audit(),
            official_prepare_integrity=integrity,
            live_identity=live_identity,
            live_provenance=failed_provenance,
            problems=list(dict.fromkeys(item for item in problems if type(item) is str)),
        )
    tables = list(receipt.get("audio_tables") or [])
    second_tables = list(receipt.get("audio_tables_second") or [])
    official_audit = qualify_official_audiotable_programmer_sound_census(
        relationship_catalog=installed_official_audiotable_relationship_catalog(),
        tables=_tables_for_official_qualifier(tables),
        second_tables=_tables_for_official_qualifier(second_tables),
        identity=live_identity,
        second_identity=identity or live_identity,
        official_inverse_relationship_catalog=installed_official_programmersound_relationship_catalog(),
        programmersound_instances=attached.get("official_programmersound_find_instances"),
        second_programmersound_instances=attached.get("official_programmersound_find_instances_second"),
        find_instances_truncated=attached.get("official_programmersound_find_instances_truncated") is True or receipt.get("truncated") is True,
        include_derived_types=attached.get("official_programmersound_find_instances_include_derived_types"),
        derived_programmersound_instances=attached.get("official_programmersound_derived_find_instances"),
        second_derived_programmersound_instances=receipt.get("programmer_sounds_derived_second"),
    )
    official_lexical = qualify_official_audiotable_lexical_source_paths(
        tables=_tables_for_official_qualifier(tables),
        project_path=live_identity.get("project_path"),
        official_locale_catalog=attached.get("official_locale_catalog"),
        second_official_locale_catalog=attached.get("official_locale_catalog_second"),
        identity=live_identity,
        truncated=receipt.get("truncated") is True,
    )
    official_workspace = qualify_official_workspace_locale_relationships_from_census(receipt, identity=live_identity)
    integrity = compose_official_audiotable_prepare_integrity(
        consumer_audit=official_audit,
        lexical_audit=official_lexical,
        physical_audit=physical,
        workspace_locale_audit=official_workspace,
        expected_identity=live_identity,
        expected_source_hash=(provenance or {}).get("reader_sha256") if isinstance(provenance, dict) else None,
    )
    problems = list(official_audit.get("problems") or []) + list(official_lexical.get("problems") or []) + list(official_workspace.get("problems") or []) + list(attached.get("problems") or [])
    # Physical audit is intentionally unperformed; that unknown is not a live two-read defect, and must not be reported as qualified.
    return _display(
        official_census=receipt,
        official_audit=official_audit,
        official_lexical=official_lexical,
        official_physical=physical,
        official_workspace_locales=official_workspace,
        official_prepare_integrity=integrity,
        live_identity=live_identity,
        live_provenance=provenance,
        problems=list(dict.fromkeys(item for item in problems if type(item) is str)),
    )


def _property_value(row: Mapping[str, Any], name: str) -> Any:
    props = row.get("properties") if isinstance(row.get("properties"), Mapping) else {}
    value = props.get(name)
    if isinstance(value, Mapping) and "value" in value:
        return value.get("value")
    return value


def _tables_for_official_qualifier(rows: list[Any]) -> list[dict[str, Any]]:
    mapped: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        relationships = row.get("relationships") if isinstance(row.get("relationships"), Mapping) else {}
        programmer = relationships.get("programmerSounds") if isinstance(relationships.get("programmerSounds"), Mapping) else {}
        destinations = programmer.get("destinations") if type(programmer.get("destinations")) is list else []
        mapped.append({
            "id": row.get("id"),
            "entity": row.get("entity") or "AudioTable",
            "properties": {
                "name": _property_value(row, "name"),
                "sourceDirectory": _property_value(row, "sourceDirectory"),
                "isLocalized": _property_value(row, "isLocalized"),
                "includeSubDirectories": _property_value(row, "includeSubDirectories"),
            },
            "relationships": {
                "programmerSounds": {
                    "cardinality": programmer.get("cardinality") or "ToMany",
                    "ordered": programmer.get("ordered") is True,
                    "destinations": destinations,
                }
            },
        })
    return mapped


def _display(*, official_census, official_audit, official_lexical, official_physical, official_workspace_locales, official_prepare_integrity, live_identity, live_provenance, problems) -> dict[str, Any]:
    cas = official_source_sync_audit_cas_payload(
        integrity=official_prepare_integrity,
        live_identity=live_identity,
        live_provenance=live_provenance,
    )
    sha = None
    if cas is not None:
        sha = hashlib.sha256(json.dumps(cas, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()
    return {
        "ok": True,
        "writes_performed": False,
        "project_writes_performed": False,
        "token_issued": False,
        "executable": False,
        "physical_scan_performed": False,
        "keys_txt_read": False,
        "official_package_audio_scanned": False,
        "allow_root_supplied": False,
        "read_qualified": False,
        "prepare_integrity_qualified": official_prepare_integrity.get("prepare_integrity_qualified") is True,
        "write_scope": "closed",
        "recovery_scope": "closed",
        "write_contracts_verified": False,
        "recovery_verified": False,
        "live_identity": dict(live_identity or {}),
        "read_provenance": dict(live_provenance or {"complete": False}),
        "official_programmer_sound_consumer_audit": official_audit,
        "official_lexical_source_path_audit": official_lexical,
        "official_physical_source_audit": official_physical,
        "official_workspace_locale_audit": official_workspace_locales,
        "official_prepare_integrity": official_prepare_integrity,
        "official_source_sync_audit_sha256": sha,
        "problems": problems,
        "official_census_summary": {
            "official_reader": (official_census or {}).get("official_reader") is True,
            "truncated": (official_census or {}).get("truncated") is True,
            "audio_table_count": len((official_census or {}).get("audio_tables") or []),
            "programmer_sound_count": len((official_census or {}).get("programmer_sounds") or []),
            "locale_count": len((official_census or {}).get("locales") or []),
        },
    }
