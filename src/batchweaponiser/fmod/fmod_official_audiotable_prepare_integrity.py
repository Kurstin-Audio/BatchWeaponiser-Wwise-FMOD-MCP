"""Compose SourceSync prepare official AudioTable audit output without promoting unknowns.

The official ProgrammerSound reverse census, lexical source-path audit, and
confined physical/keys audit are display receipts only. This module closes the
public output loop so a performed synthetic read, a keys.txt fact, or an
installed schema-only locale catalog cannot be mistaken for qualification.
It does not open SourceSync apply or recovery.
"""
from __future__ import annotations

from typing import Any, Mapping

from batchweaponiser.fmod.fmod_official_property_read import _PARSER_MARK, _as_mapping
from batchweaponiser.fmod.fmod_official_audiotable_consumers import _guid


WRITE_REFUSAL = (
    "Official AudioTable prepare integrity is display-only. It does not open "
    "SourceSync apply or recovery, does not verify external game callbacks, "
    "and does not treat a confined synthetic allow_root read as official-package "
    "or live-project qualification. Official keys.txt grammar beyond the "
    "comma-separated example stays unknown."
)


def _locale_code_from_instance(row: Mapping[str, Any]) -> str | None:
    props = _as_mapping(row.get("properties")) or {}
    for key in ("localeCode", "locale_code"):
        value = props.get(key)
        if type(value) is str and value:
            return value
        if isinstance(value, dict):
            inner = value.get("value")
            if type(inner) is str and inner:
                return inner
    code = row.get("locale_code")
    return code if type(code) is str and code else None


def official_locale_catalog_from_census_receipt(census: Any) -> dict[str, Any]:
    """Build an official-parser locale catalog from a write-free census receipt."""
    from batchweaponiser.fmod.fmod_official_audiotable_consumers import parse_official_locale_instance_catalog

    data = _as_mapping(census) or {}
    problems: list[str] = []
    if data.get("official_reader") is not True:
        problems.append("locale catalog requires an official write-free census receipt")
    if data.get("writes_performed") is True:
        problems.append("locale catalog refused a census receipt that reported writes")
    rows = data.get("locales")
    locales: list[dict[str, str]] = []
    if type(rows) is not list:
        problems.append("official Locale.findInstances receipt is missing")
        rows = []
    try:
        for row in rows:
            item = _as_mapping(row)
            if item is None or item.get("entity") != "Locale":
                raise ValueError("locale instance entity is not Locale")
            code = _locale_code_from_instance(item)
            if type(code) is not str or not code:
                raise ValueError("official localeCode is unreadable")
            locales.append({"id": _guid(item.get("id")), "entity": "Locale", "locale_code": code})
    except ValueError as exc:
        problems.append(str(exc))
        locales = []
    catalog = parse_official_locale_instance_catalog({
        _PARSER_MARK: True,
        "entity": "Locale",
        "code_property": "localeCode",
        "locales": locales,
        "problems": problems,
    })
    second = data.get("locales_second")
    if second is not None:
        second_rows: list[dict[str, str]] = []
        second_problems: list[str] = []
        if type(second) is not list:
            second_problems.append("official Locale.findInstances second receipt is missing")
        else:
            try:
                for row in second:
                    item = _as_mapping(row)
                    if item is None or item.get("entity") != "Locale":
                        raise ValueError("locale instance entity is not Locale")
                    code = _locale_code_from_instance(item)
                    if type(code) is not str or not code:
                        raise ValueError("official localeCode is unreadable")
                    second_rows.append({"id": _guid(item.get("id")), "entity": "Locale", "locale_code": code})
            except ValueError as exc:
                second_problems.append(str(exc))
                second_rows = []
        second_catalog = parse_official_locale_instance_catalog({
            _PARSER_MARK: True,
            "entity": "Locale",
            "code_property": "localeCode",
            "locales": second_rows,
            "problems": second_problems,
        })
        if catalog.get("locales") != second_catalog.get("locales") or second_catalog.get("problems"):
            catalog = dict(catalog)
            catalog["problems"] = sorted(set(list(catalog.get("problems") or []) + [
                "official Locale.findInstances changed between official read passes"
            ] + list(second_catalog.get("problems") or [])))
            if catalog.get("locales") != second_catalog.get("locales"):
                catalog["locales"] = []
    return catalog


def evidence_fields_from_official_programmersound_census(
    census: Any,
    *,
    expected_project_path: Any = None,
    expected_workspace_id: Any = None,
) -> dict[str, Any]:
    """Map a write-free official census receipt onto inspect evidence fields."""
    data = _as_mapping(census)
    if data is None or data.get("official_reader") is not True:
        return {"ok": False, "problems": ["official ProgrammerSound census receipt is missing"]}
    problems: list[str] = []
    if data.get("writes_performed") is not False:
        problems.append("official ProgrammerSound census receipt is not write-free")
    project = data.get("project_file_path") or data.get("project_path")
    workspace = data.get("workspace_id")
    if expected_project_path is not None or expected_workspace_id is not None:
        same_path = (
            _norm_path(project) == _norm_path(expected_project_path)
            if type(project) is str and type(expected_project_path) is str
            else project == expected_project_path
        )
        same_workspace = str(workspace or "").lower() == str(expected_workspace_id or "").lower()
        if not same_path or not same_workspace:
            problems.append("official ProgrammerSound census identity does not match the AudioTable census project")
    if problems:
        return {"ok": False, "problems": problems}
    locale_catalog = official_locale_catalog_from_census_receipt(data)
    second_locale = None
    if data.get("locales_second") is not None:
        second_locale = official_locale_catalog_from_census_receipt({
            "official_reader": True,
            "writes_performed": False,
            "locales": data.get("locales_second"),
        })
    return {
        "ok": True,
        "official_programmersound_find_instances": data.get("programmer_sounds"),
        "official_programmersound_find_instances_second": data.get("programmer_sounds_second"),
        "official_programmersound_find_instances_truncated": data.get("truncated") is True,
        "official_programmersound_find_instances_include_derived_types": False,
        "official_programmersound_derived_find_instances": data.get("programmer_sounds_derived"),
        "official_locale_catalog": locale_catalog,
        "official_locale_catalog_second": second_locale,
        "problems": list(locale_catalog.get("problems") or []),
    }


def _norm_path(value: str) -> str:
    module = __import__("ntpath")
    return module.normcase(module.normpath(value.replace("/", "\\")))


def official_source_directories_from_lexical(lexical: Any) -> dict[str, Any]:
    """Thread computed lexical paths and locale codes into a physical audit request."""
    data = _as_mapping(lexical)
    if data is None or data.get(_PARSER_MARK) is not True:
        return {"computed": False, "source_directories": [], "problems": ["lexical audit was not produced by the official parser"]}
    if data.get("official_lexical_source_paths_computed") is not True:
        return {"computed": False, "source_directories": [], "problems": ["lexical source paths were not computed; physical audit is not started"]}
    directories: list[dict[str, Any]] = []
    problems: list[str] = []
    rows = data.get("tables")
    if type(rows) is not list:
        return {"computed": False, "source_directories": [], "problems": ["lexical audit tables are missing"]}
    for row in rows:
        item = _as_mapping(row) or {}
        entries = item.get("lexical_source_entries")
        if type(entries) is not list or not entries:
            problems.append("lexical source entries are missing; physical audit is not started")
            continue
        recursive = item.get("include_sub_directories") is True
        for entry in entries:
            mapping = _as_mapping(entry) or {}
            path = mapping.get("path")
            if type(path) is not str or not path:
                problems.append("lexical source entry path is missing")
                continue
            directories.append({
                "path": path,
                "include_sub_directories": mapping.get("include_sub_directories") if type(mapping.get("include_sub_directories")) is bool else recursive,
                "locale_code": mapping.get("locale_code") if type(mapping.get("locale_code")) is str else None,
            })
    return {"computed": bool(directories) and not problems, "source_directories": directories, "problems": problems}



OFFICIAL_CONSUMER_ONE_WAY_FIELD = "official_programmersounds_relationship_census_complete"
OFFICIAL_CONSUMER_FIND_INSTANCES_FIELD = "official_programmersound_find_instances_census_complete"
OFFICIAL_CONSUMER_DERIVED_ACCOUNTED_FIELD = "official_derived_types_accounted"
OFFICIAL_CONSUMER_BIDIRECTIONAL_FIELD = "official_bidirectional_census_agrees"
LEGACY_CONSUMER_ONE_WAY_FIELD = "official_one_way_census_complete"
LEGACY_CONSUMER_FIND_INSTANCES_FIELD = "official_find_instances_census_complete"
KNOWN_CONSUMER_SCHEMA_VERSIONS = (1, "1", "official_audiotable_consumer_audit_v1")
KNOWN_INVERSE_NAMES = (None, "placeholder")
KNOWN_INVERSE_SOURCES = (None, "official-entity-relationships-or-document")
KNOWN_PLACEHOLDER_SOURCES = (None, "official-examples-metadata-observed-not-scripting-type-page")


def _strict_true(row: Mapping[str, Any], field: str, problems: list[str]) -> bool:
    if field not in row:
        return False
    value = row.get(field)
    if type(value) is not bool:
        problems.append(field + " is not a strict boolean")
        return False
    return value is True


def _mapped_complete(row: Mapping[str, Any], *, current: str, legacy: str, label: str, problems: list[str]) -> bool:
    has_current = current in row
    has_legacy = legacy in row
    if has_legacy and not has_current:
        problems.append(label + " used renamed/legacy field " + legacy + " instead of " + current)
        return False
    if has_legacy and has_current and row.get(current) != row.get(legacy):
        problems.append(label + " current and legacy fields contradict")
        return False
    return _strict_true(row, current, problems)


def _binding_identity(row: Mapping[str, Any]) -> tuple[str | None, str | None]:
    nested = row.get("identity") if isinstance(row.get("identity"), Mapping) else None
    source = nested or row
    path = source.get("project_path") or source.get("project_file_path")
    workspace = source.get("workspace_id")
    path_out = path.replace("\\", "/") if type(path) is str and path else None
    workspace_out = workspace if type(workspace) is str and workspace else None
    return path_out, workspace_out


def _binding_source_hash(row: Mapping[str, Any]) -> str | None:
    for field in ("source_audit_sha256", "reader_sha256"):
        value = row.get(field)
        if type(value) is str and value:
            return value
    return None


def compose_official_audiotable_prepare_integrity(
    *,
    consumer_audit: Any,
    lexical_audit: Any,
    physical_audit: Any,
    workspace_locale_audit: Any = None,
    expected_identity: Mapping[str, Any] | None = None,
    expected_source_hash: str | None = None,
) -> dict[str, Any]:
    """Public prepare integrity: never promote unknown, synthetic, or partial audits to qualified.

    Sub-item completeness follows the official consumer field names and strict
    booleans only. A complete one-way or findInstances census is not all-Studio
    consumer proof, external-callback proof, physical proof, or prepare qualification.
    """
    consumer = _as_mapping(consumer_audit) or {}
    lexical = _as_mapping(lexical_audit) or {}
    physical = _as_mapping(physical_audit) or {}
    workspace_locales = _as_mapping(workspace_locale_audit) or {}
    problems: list[str] = []
    unknowns: list[str] = []

    def require_parser(name: str, row: Mapping[str, Any]) -> None:
        if row.get(_PARSER_MARK) is not True:
            problems.append(name + " was not produced by the official parser")

    require_parser("official ProgrammerSound consumer audit", consumer)
    require_parser("official lexical source-path audit", lexical)
    require_parser("official physical source audit", physical)

    if consumer.get("all_studio_consumers_verified") is True or lexical.get("all_studio_consumers_verified") is True or physical.get("all_studio_consumers_verified") is True:
        problems.append("all-studio-consumer verification was asserted without a complete official proof")
    if consumer.get("external_consumers_verified") is True or lexical.get("external_consumers_verified") is True or physical.get("external_consumers_verified") is True:
        problems.append("external consumer verification was asserted without a complete official proof")
    if physical.get("locale_and_keys_txt_verified") is True or lexical.get("locale_and_keys_txt_verified") is True:
        problems.append("keys.txt or locale verification was asserted without a known official grammar")
    if physical.get("physical_path_dependencies_verified") is True or lexical.get("physical_path_dependencies_verified") is True:
        problems.append("physical path dependencies were asserted verified")
    if consumer.get("executable") is True or lexical.get("executable") is True or physical.get("executable") is True:
        problems.append("an official audit opened SourceSync apply or marked the review executable")
    if consumer.get("writes_permitted") is True or lexical.get("writes_permitted") is True or physical.get("writes_permitted") is True:
        problems.append("an official audit permitted writes")
    if physical.get("official_package_audio_scanned") is True:
        problems.append("official package audio was scanned")
    if workspace_locales.get("writes_permitted") is True or workspace_locales.get("executable") is True:
        problems.append("workspace locale qualification permitted writes or opened apply")

    schema_version = consumer.get("official_audit_schema_version", consumer.get("schema_version"))
    if schema_version is not None and schema_version not in KNOWN_CONSUMER_SCHEMA_VERSIONS:
        problems.append("official consumer audit schema version is unknown or renamed")

    inverse_name = consumer.get("official_inverse_relationship_name")
    if "official_inverse_relationship_name" in consumer and inverse_name not in KNOWN_INVERSE_NAMES:
        problems.append("official inverse relationship name is an unknown enumeration")
    inverse_source = consumer.get("official_inverse_source")
    if "official_inverse_source" in consumer and inverse_source not in KNOWN_INVERSE_SOURCES:
        problems.append("official inverse source is an unknown enumeration")
    placeholder_source = consumer.get("observed_placeholder_inverse_source")
    if "observed_placeholder_inverse_source" in consumer and placeholder_source not in KNOWN_PLACEHOLDER_SOURCES:
        problems.append("observed placeholder inverse source is an unknown enumeration")

    expected = dict(expected_identity or {})
    expected_path = None
    expected_workspace = None
    if expected:
        expected_path, expected_workspace = _binding_identity(expected)
    for name, row in (
        ("consumer audit", consumer),
        ("lexical audit", lexical),
        ("physical audit", physical),
        ("workspace locale audit", workspace_locales),
    ):
        path, workspace = _binding_identity(row)
        if expected_path and path and path != expected_path:
            problems.append(name + " project identity does not match the trusted SourceSync binding")
        if expected_workspace and workspace and workspace != expected_workspace:
            problems.append(name + " workspace identity does not match the trusted SourceSync binding")
        source_hash = _binding_source_hash(row)
        if type(expected_source_hash) is str and expected_source_hash and source_hash and source_hash != expected_source_hash:
            problems.append(name + " source audit hash does not match the trusted official reader")

    one_way = _mapped_complete(
        consumer,
        current=OFFICIAL_CONSUMER_ONE_WAY_FIELD,
        legacy=LEGACY_CONSUMER_ONE_WAY_FIELD,
        label="official AudioTable.programmerSounds one-way census",
        problems=problems,
    )
    find_complete = _mapped_complete(
        consumer,
        current=OFFICIAL_CONSUMER_FIND_INSTANCES_FIELD,
        legacy=LEGACY_CONSUMER_FIND_INSTANCES_FIELD,
        label="official ProgrammerSound.findInstances census",
        problems=problems,
    )
    derived_accounted = _strict_true(consumer, OFFICIAL_CONSUMER_DERIVED_ACCOUNTED_FIELD, problems)
    bidirectional = _strict_true(consumer, OFFICIAL_CONSUMER_BIDIRECTIONAL_FIELD, problems)
    if _PARSER_MARK in consumer and consumer.get(_PARSER_MARK) is not True:
        one_way = find_complete = derived_accounted = bidirectional = False
    if any(item.startswith("official consumer audit schema version") for item in problems):
        one_way = find_complete = derived_accounted = bidirectional = False
    if any("identity does not match" in item or "source audit hash does not match" in item for item in problems):
        one_way = find_complete = derived_accounted = bidirectional = False
    if one_way and consumer.get("official_programmersounds_relationship_listed") is not True:
        problems.append("one-way census was marked complete without a listed official programmerSounds relationship")
        one_way = False
    if type(consumer.get("problems")) is list and consumer.get("problems") and (one_way or find_complete or bidirectional or derived_accounted):
        problems.append("consumer audit completeness contradicts its own problems")
        one_way = find_complete = derived_accounted = bidirectional = False
    if bidirectional and not (one_way and find_complete):
        problems.append("official bidirectional census agreement contradicts incomplete one-way or findInstances facts")
        bidirectional = False

    locale_listed = _strict_true(lexical, "official_locale_catalog_listed", problems)
    lexical_computed = _strict_true(lexical, "official_lexical_source_paths_computed", problems)
    if type(lexical.get("problems")) is list and any("changed between official read passes" in str(item) or "truncated" in str(item) for item in lexical.get("problems") or []):
        problems.append("lexical locale integrity changed or was truncated")
        locale_listed = False
        lexical_computed = False
    workspace_agree = _strict_true(workspace_locales, "official_workspace_locales_agree_with_findinstances", problems)
    active_in_set = _strict_true(workspace_locales, "official_active_locale_in_locale_set", problems)
    if type(workspace_locales.get("problems")) is list and workspace_locales.get("problems"):
        problems.append("workspace locale audit is not problem-free")
        workspace_agree = False
        active_in_set = False

    physical_performed = physical.get("performed") is True
    physical_unperformed = physical.get("performed") is False
    keys_read = physical.get("keys_txt_read") is True

    if not one_way:
        unknowns.append("official AudioTable.programmerSounds one-way census is incomplete")
    if not find_complete:
        unknowns.append("official ProgrammerSound.findInstances census is incomplete or was not supplied to prepare")
    if not derived_accounted:
        unknowns.append("official ProgrammerSound findInstances derived types are not accounted")
    if not bidirectional:
        unknowns.append("official AudioTable and ProgrammerSound relationship census do not yet agree")
    if not locale_listed:
        unknowns.append("official Locale.findInstances locale codes were not listed for this project")
    if not lexical_computed:
        unknowns.append("official lexical source paths were not computed")
    if physical_unperformed:
        unknowns.append("confined physical source audit was not performed because no explicit allow_root was supplied")
    elif not physical_performed:
        unknowns.append("confined physical source audit receipt is missing")
    if physical_performed and keys_read:
        unknowns.append("keys.txt bytes were read as confined file facts only; official keys.txt grammar stays unknown")
    unknowns.append("external game callbacks are not verified")
    unknowns.append("all Studio consumers are not verified")

    return {
        _PARSER_MARK: True,
        "prepare_integrity_qualified": False,
        "read_qualified": False,
        "qualified": False,
        "qualification_kind": "official_prepare_integrity_read",
        "read_scope": "official_prepare_integrity_read",
        "writes_permitted": False,
        "write_scope": "closed",
        "recovery_scope": "closed",
        "executable": False,
        "excludes_official_audiotables": False,
        "official_consumer_audit_displayed": consumer.get(_PARSER_MARK) is True,
        "official_lexical_audit_displayed": lexical.get(_PARSER_MARK) is True,
        "official_physical_audit_displayed": physical.get(_PARSER_MARK) is True,
        "official_one_way_census_complete": one_way,
        "official_find_instances_census_complete": find_complete,
        "official_derived_types_accounted": derived_accounted,
        "official_bidirectional_census_agrees": bidirectional,
        "official_locale_catalog_listed": locale_listed,
        "official_lexical_source_paths_computed": lexical_computed,
        "official_workspace_locales_agree_with_findinstances": workspace_agree,
        "official_active_locale_in_locale_set": active_in_set,
        "official_workspace_locale_audit_displayed": workspace_locales.get("official_parser") is True,
        "physical_audit_performed": physical_performed,
        "physical_audit_unperformed": physical_unperformed,
        "keys_txt_read": keys_read,
        "keys_txt_read_is_not_grammar_verification": True,
        "synthetic_or_confined_facts_are_not_qualification": True,
        "physical_path_dependencies_verified": False,
        "locale_and_keys_txt_verified": False,
        "all_studio_consumers_verified": False,
        "external_consumers_verified": False,
        "unknowns": unknowns,
        "integrity_problems": sorted(set(problems)),
        "reasons": [WRITE_REFUSAL],
    }
