"""Official Workspace.locales and ProjectSettings.activeLocale read qualification.

The Workspace type page documents only addEvent, addGameParameter, addTag, and
createPlugin. That is not a locale-list method and not a write grant.

Official entity.document() for Studio 2.03.14 lists Workspace.locales as
ToMany Locale, and ProjectSettings.activeLocale as ToOne Locale. Live
instance relationships on the authorized Examples copy agree with that
schema. This qualifier treats those official relationships and
Locale.findInstances as a read-only census. It does not set activeLocale,
does not open apply/recovery, and does not verify keys.txt or external
game callbacks.
"""
from __future__ import annotations

import re
from typing import Any, Mapping

from batchweaponiser.fmod.fmod_official_property_read import _PARSER_MARK, _as_mapping


_GUID_RE = re.compile(r"\{[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\}")

WRITE_REFUSAL = (
    "Official Workspace.locales and ProjectSettings.activeLocale qualification "
    "is read-only. The Workspace type page does not document a locale-list "
    "method. entity.document() and instance relationships are not a write grant, "
    "not keys.txt verification, and not external game-callback proof."
)
DOCUMENT_REL_RE = re.compile(
    r"relationship name: (\w+), cardinality: (ToOne|ToMany), destinationType: (\w+), isRequired: (true|false)"
)


def official_workspace_locales_type_page_method_documented() -> bool:
    return False


def official_active_locale_write_permitted() -> bool:
    return False


def _id(value: Any) -> str:
    if type(value) is not str or not _GUID_RE.fullmatch(value):
        raise ValueError("official locale identity must be a canonical GUID")
    return value


def _relationship_destinations(value: Any) -> dict[str, Any]:
    data = _as_mapping(value)
    if data is None:
        raise ValueError("official relationship receipt is not a mapping")
    dests = data.get("destinations")
    if type(dests) is not list:
        raise ValueError("official relationship destinations are missing")
    rows: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in dests:
        mapping = _as_mapping(item)
        if mapping is None:
            raise ValueError("official relationship destination is unreadable")
        identifier = _id(mapping.get("id"))
        entity = mapping.get("entity")
        if type(entity) is not str or not entity:
            raise ValueError("official relationship destination entity is unreadable")
        if identifier in seen:
            raise ValueError("duplicate official relationship destination")
        seen.add(identifier)
        rows.append({"id": identifier, "entity": entity})
    return {
        "cardinality": data.get("cardinality"),
        "destinationType": data.get("destinationType"),
        "isRequired": data.get("isRequired") is True,
        "destinations": rows,
    }


def parse_official_entity_document_relationships(document: Any) -> dict[str, dict[str, Any]]:
    if type(document) is not str or not document:
        return {}
    rows: dict[str, dict[str, Any]] = {}
    for name, cardinality, destination, required in DOCUMENT_REL_RE.findall(document):
        rows[name] = {
            "name": name,
            "cardinality": cardinality,
            "destinationType": destination,
            "isRequired": required == "true",
        }
    return rows


def official_workspace_locales_schema_from_document(document: Any) -> dict[str, Any]:
    rels = parse_official_entity_document_relationships(document)
    locales = rels.get("locales")
    if not locales or locales.get("destinationType") != "Locale" or locales.get("cardinality") != "ToMany":
        return {_PARSER_MARK: True, "listed": False, "problems": ["official Workspace.document does not list locales as ToMany Locale"]}
    return {_PARSER_MARK: True, "listed": True, "schema": locales, "problems": []}


def official_active_locale_schema_from_document(document: Any) -> dict[str, Any]:
    rels = parse_official_entity_document_relationships(document)
    active = rels.get("activeLocale")
    if not active or active.get("destinationType") != "Locale" or active.get("cardinality") != "ToOne":
        return {_PARSER_MARK: True, "listed": False, "problems": ["official ProjectSettings.document does not list activeLocale as ToOne Locale"]}
    return {_PARSER_MARK: True, "listed": True, "schema": active, "problems": []}


def qualify_official_workspace_locale_relationships(
    *,
    workspace_document: Any = None,
    project_settings_document: Any = None,
    workspace_relationships: Any = None,
    project_settings_relationships: Any = None,
    locale_instances: Any = None,
    second_workspace_relationships: Any = None,
    second_project_settings_relationships: Any = None,
    second_locale_instances: Any = None,
    identity: Mapping[str, Any] | None = None,
    second_identity: Mapping[str, Any] | None = None,
    truncated: bool = False,
) -> dict[str, Any]:
    """Qualify official Workspace.locales vs Locale instances and activeLocale."""
    problems: list[str] = []
    if truncated is True:
        problems.append("official workspace locale census is truncated; fail closed")
    if identity is not None or second_identity is not None:
        first = _as_mapping(identity) or {}
        second = _as_mapping(second_identity if second_identity is not None else identity) or {}
        if first.get("project_path") != second.get("project_path") or first.get("workspace_id") != second.get("workspace_id"):
            problems.append("project identity is missing or changed during official workspace locale reads")
    workspace_schema = official_workspace_locales_schema_from_document(workspace_document)
    settings_schema = official_active_locale_schema_from_document(project_settings_document)
    if workspace_schema.get("listed") is not True:
        problems.extend(workspace_schema.get("problems") or [])
    if settings_schema.get("listed") is not True:
        problems.extend(settings_schema.get("problems") or [])

    def locales_from_instances(raw: Any, label: str) -> list[dict[str, str]]:
        if type(raw) is not list:
            problems.append(label + " are missing")
            return []
        rows: list[dict[str, str]] = []
        seen: set[str] = set()
        try:
            for item in raw:
                mapping = _as_mapping(item)
                if mapping is None or mapping.get("entity") != "Locale":
                    raise ValueError(label + " contains a non-Locale instance")
                identifier = _id(mapping.get("id"))
                if identifier in seen:
                    raise ValueError(label + " contains a duplicate Locale")
                seen.add(identifier)
                rows.append({"id": identifier, "entity": "Locale"})
        except ValueError as exc:
            problems.append(str(exc))
            return []
        rows.sort(key=lambda item: item["id"])
        return rows

    def locales_from_workspace(raw: Any, label: str) -> list[dict[str, str]]:
        data = _as_mapping(raw) or {}
        rel = data.get("locales")
        if rel is None:
            problems.append(label + " is missing the official locales relationship")
            return []
        try:
            parsed = _relationship_destinations(rel)
        except ValueError as exc:
            problems.append(label + ": " + str(exc))
            return []
        if parsed.get("cardinality") not in (None, "ToMany"):
            problems.append(label + " locales cardinality is not ToMany")
        unexpected = [row for row in parsed["destinations"] if row["entity"] != "Locale"]
        if unexpected:
            problems.append(label + " locales destination is not Locale")
            return []
        return sorted(parsed["destinations"], key=lambda item: item["id"])

    def active_from_settings(raw: Any, label: str) -> dict[str, str] | None:
        data = _as_mapping(raw) or {}
        rel = data.get("activeLocale")
        if rel is None:
            problems.append(label + " is missing the official activeLocale relationship")
            return None
        try:
            parsed = _relationship_destinations(rel)
        except ValueError as exc:
            problems.append(label + ": " + str(exc))
            return None
        if parsed.get("cardinality") not in (None, "ToOne"):
            problems.append(label + " activeLocale cardinality is not ToOne")
        if len(parsed["destinations"]) > 1:
            problems.append(label + " activeLocale ToOne has multiple destinations")
            return None
        if not parsed["destinations"]:
            return None
        row = parsed["destinations"][0]
        if row["entity"] != "Locale":
            problems.append(label + " activeLocale destination is not Locale")
            return None
        return row

    first_instances = locales_from_instances(locale_instances, "Locale.findInstances")
    first_workspace = locales_from_workspace(workspace_relationships, "Workspace.locales")
    first_active = active_from_settings(project_settings_relationships, "ProjectSettings")
    if second_locale_instances is not None or second_workspace_relationships is not None or second_project_settings_relationships is not None:
        second_instances = locales_from_instances(second_locale_instances if second_locale_instances is not None else locale_instances, "Locale.findInstances second read")
        second_workspace = locales_from_workspace(second_workspace_relationships if second_workspace_relationships is not None else workspace_relationships, "Workspace.locales second read")
        second_active = active_from_settings(second_project_settings_relationships if second_project_settings_relationships is not None else project_settings_relationships, "ProjectSettings second read")
        if first_instances != second_instances or first_workspace != second_workspace or first_active != second_active:
            problems.append("official workspace locale census changed between official read passes")

    ids_instances = [row["id"] for row in first_instances]
    ids_workspace = [row["id"] for row in first_workspace]
    agreement = bool(first_instances) and ids_instances == ids_workspace and not any("changed between" in problem or "truncated" in problem or "identity" in problem for problem in problems)
    if first_instances and first_workspace and ids_instances != ids_workspace:
        problems.append("Workspace.locales and Locale.findInstances disagree")
    active_in_set = first_active is not None and first_active["id"] in ids_instances and first_active["id"] in ids_workspace
    if first_active is not None and not active_in_set:
        problems.append("ProjectSettings.activeLocale is not in the official Workspace.locales / Locale.findInstances set")

    problems = sorted(set(problems))
    read_qualified = (
        not problems
        and agreement is True
        and active_in_set is True
        and workspace_schema.get("listed") is True
        and settings_schema.get("listed") is True
    )
    return {
        _PARSER_MARK: True,
        "performed": True,
        "read_qualified": read_qualified,
        "qualified": read_qualified,
        "qualification_kind": "official_workspace_locale_relationship_read",
        "read_scope": "official_workspace_locale_relationship_read",
        "writes_permitted": False,
        "write_scope": "closed",
        "recovery_scope": "closed",
        "executable": False,
        "official_workspace_locales_type_page_method_documented": official_workspace_locales_type_page_method_documented(),
        "official_workspace_locales_schema_listed": workspace_schema.get("listed") is True,
        "official_active_locale_schema_listed": settings_schema.get("listed") is True,
        "official_workspace_locales_agree_with_findinstances": agreement,
        "official_active_locale_in_locale_set": active_in_set,
        "active_locale": first_active,
        "workspace_locales": first_workspace,
        "findinstances_locales": first_instances,
        "locale_and_keys_txt_verified": False,
        "all_studio_consumers_verified": False,
        "external_consumers_verified": False,
        "physical_path_dependencies_verified": False,
        "problems": problems,
        "reasons": [WRITE_REFUSAL],
    }


def unperformed_official_workspace_locale_audit(reason: str | None = None) -> dict[str, Any]:
    return {
        _PARSER_MARK: True,
        "performed": False,
        "read_qualified": False,
        "qualified": False,
        "qualification_kind": "official_workspace_locale_relationship_read",
        "read_scope": "official_workspace_locale_relationship_read",
        "writes_permitted": False,
        "write_scope": "closed",
        "recovery_scope": "closed",
        "executable": False,
        "official_workspace_locales_type_page_method_documented": official_workspace_locales_type_page_method_documented(),
        "official_workspace_locales_schema_listed": False,
        "official_active_locale_schema_listed": False,
        "official_workspace_locales_agree_with_findinstances": False,
        "official_active_locale_in_locale_set": False,
        "locale_and_keys_txt_verified": False,
        "all_studio_consumers_verified": False,
        "external_consumers_verified": False,
        "problems": [reason or "official Workspace.locales / ProjectSettings.activeLocale receipts were not supplied"],
        "reasons": [WRITE_REFUSAL],
    }


def qualify_official_workspace_locale_relationships_from_census(
    census: Any,
    *,
    identity: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    data = _as_mapping(census)
    if data is None or data.get("official_reader") is not True:
        return unperformed_official_workspace_locale_audit("official ProgrammerSound/Locale census receipt is missing")
    if data.get("writes_performed") is True:
        return unperformed_official_workspace_locale_audit("official census receipt reported writes; workspace locale qualification is refused")
    settings = data.get("project_settings")
    second_settings = data.get("project_settings_second")
    first_settings_rel = None
    second_settings_rel = None
    if type(settings) is list and settings:
        first_settings_rel = (_as_mapping(settings[0]) or {}).get("relationships")
    if type(second_settings) is list and second_settings:
        second_settings_rel = (_as_mapping(second_settings[0]) or {}).get("relationships")
    return qualify_official_workspace_locale_relationships(
        workspace_document=data.get("workspace_document"),
        project_settings_document=data.get("project_settings_document"),
        workspace_relationships=data.get("workspace_relationships"),
        project_settings_relationships=first_settings_rel,
        locale_instances=data.get("locales"),
        second_workspace_relationships=data.get("workspace_relationships_second"),
        second_project_settings_relationships=second_settings_rel,
        second_locale_instances=data.get("locales_second"),
        identity=identity,
        second_identity=identity,
        truncated=data.get("truncated") is True,
    )
