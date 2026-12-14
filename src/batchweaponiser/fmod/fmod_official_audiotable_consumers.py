"""Official read-only AudioTable ProgrammerSound consumer qualification.

This is not a SourceSync apply or recovery grant. It does not invent a member
listing API, scan source directories, read keys.txt, or exclude official
AudioTables. Official findInstances and entity.relationships may close a
Studio-side pair set; that still does not prove external game callbacks.

Official 2.03.14 surfaces used:

- ``entity.document()`` / ``entity.properties`` captured live for AudioTable
  list ``programmerSounds`` as ToMany ``ProgrammerSound``. AudioTable
  superEntities include ``ProgrammerSoundPlaceholder``.
- ``ManagedObject.relationships`` is the generic official relationship map.
- The ProgrammerSound type page does not document a ``placeholder``
  relationship. Official examples metadata observes ``ProgrammerSound.placeholder``
  pointing at the AudioTable; that observation is not a scripting type-page
  contract and does not complete inverse verification.
- Dialogue and Localization 13.1: members live outside the asset folder,
  source paths may include environment variables, localized tables append
  locale codes, ``keys.txt`` filters bank membership, and game callbacks
  select files at runtime. Those remain unproven here.
"""
from __future__ import annotations

import json
from typing import Any, Mapping

from batchweaponiser.fmod.fmod_official_property_read import _PARSER_MARK, _as_mapping, _require_parsed

_GUID = r"{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}}"
import re
_GUID_RE = re.compile(_GUID)

OFFICIAL_PROGRAMMERSOUNDS_RELATIONSHIP = "programmerSounds"
OFFICIAL_PROGRAMMERSOUNDS_DESTINATION = "ProgrammerSound"
OBSERVED_PLACEHOLDER_RELATIONSHIP = "placeholder"
WRITE_REFUSAL = (
    "Official AudioTable consumer qualification is read-only. "
    "SourceSync apply, recovery, member-directory scans, and write gates stay closed. "
    "A complete one-way programmerSounds census is not all-studio-consumer verification, "
    "and it is not physical, locale, keys.txt, or external-callback qualification."
)
MAX_DESTINATIONS = 20000
MAX_TABLES = 20000

# Frozen from live official AudioTable.document() in the isolated sandbox,
# 2026-11-19 02:27:45 Asia/Shanghai. Not a ProgrammerSound inverse schema.
OFFICIAL_AUDIOTABLE_RELATIONSHIPS = {
    "folder": {"cardinality": "ToOne", "destinationType": "Folder", "isRequired": False},
    "encodingSettings": {"cardinality": "ToMany", "destinationType": "EncodingSetting", "isRequired": False},
    "programmerSounds": {"cardinality": "ToMany", "destinationType": "ProgrammerSound", "isRequired": False},
    "bank": {"cardinality": "ToOne", "destinationType": "Bank", "isRequired": True},
}
OFFICIAL_AUDIOTABLE_SUPERENTITIES = ("WorkspaceItem", "Encodable", "ProgrammerSoundPlaceholder")


def installed_official_audiotable_relationship_catalog() -> dict:
    return parse_official_entity_relationship_catalog(OFFICIAL_AUDIOTABLE_RELATIONSHIPS)



def official_audiotable_consumer_writes_permitted() -> bool:
    return False


def official_audiotable_consumer_write_refusal(action: str | None = None) -> str:
    suffix = "" if not action else " Refused action: " + action + "."
    return WRITE_REFUSAL + suffix


def parse_official_entity_relationship_catalog(raw: Any) -> dict[str, Any]:
    """Parse official entity.relationships / document() relationship descriptions."""
    if raw is None:
        return {_PARSER_MARK: True, "shape": "missing", "relationships": {}, "problems": ["entity relationship catalog is missing"]}
    data = _as_mapping(raw)
    if data is None:
        return {_PARSER_MARK: True, "shape": "invalid", "relationships": {}, "problems": ["entity relationship catalog has an unknown shape"]}
    relationships: dict[str, dict[str, Any]] = {}
    problems: list[str] = []
    for name, value in data.items():
        if type(name) is not str or not name:
            problems.append("relationship name is unreadable")
            continue
        row = _as_mapping(value)
        if row is None or row.get("cardinality") not in {"ToOne", "ToMany"}:
            problems.append("relationship is not an official description: " + name)
            continue
        destination = row.get("destinationType")
        if type(destination) is not str or not destination:
            problems.append("relationship destinationType missing: " + name)
            continue
        required = row.get("isRequired")
        if required not in (True, False):
            problems.append("relationship isRequired missing: " + name)
            continue
        relationships[name] = {
            "cardinality": row["cardinality"],
            "destinationType": destination,
            "isRequired": required,
        }
    return {_PARSER_MARK: True, "shape": "named_map", "relationships": relationships, "problems": problems}


def _guid(value: Any) -> str:
    if type(value) is not str or not _GUID_RE.fullmatch(value):
        raise ValueError("AudioTable consumer identity must be a canonical GUID")
    return value


def _destinations(value: Any, *, expected_entity: str) -> list[dict[str, str]]:
    data = _as_mapping(value)
    if data is None:
        raise ValueError("AudioTable relationship receipt is not a mapping")
    if data.get("cardinality") != "ToMany":
        raise ValueError("programmerSounds must be ToMany")
    dests = data.get("destinations")
    if type(dests) is not list or len(dests) > MAX_DESTINATIONS:
        raise ValueError("programmerSounds destinations are missing or unbounded")
    seen: set[str] = set()
    out: list[dict[str, str]] = []
    for dest in dests:
        row = _as_mapping(dest)
        if row is None:
            raise ValueError("programmerSounds destination is unreadable")
        identifier = _guid(row.get("id"))
        entity = row.get("entity")
        if entity != expected_entity:
            raise ValueError("programmerSounds destination entity is not " + expected_entity)
        if identifier in seen:
            raise ValueError("duplicate programmerSounds destination")
        seen.add(identifier)
        out.append({"id": identifier, "entity": expected_entity})
    out.sort(key=lambda item: item["id"])
    return out


def _identities_match(first: Any, second: Any) -> bool:
    a, b = _as_mapping(first), _as_mapping(second)
    if a is None or b is None:
        return False
    for key in ("project_path", "workspace_id"):
        if type(a.get(key)) is not str or not a[key] or a.get(key) != b.get(key):
            return False
    return True


def qualify_official_audiotable_programmer_sound_census(
    *,
    relationship_catalog: Any,
    tables: Any,
    second_tables: Any = None,
    identity: Mapping[str, Any] | None = None,
    second_identity: Mapping[str, Any] | None = None,
    programmer_sounds: Any = None,
    truncated: bool = False,
    official_inverse_relationship_catalog: Any = None,
    programmersound_instances: Any = None,
    second_programmersound_instances: Any = None,
    find_instances_truncated: bool = False,
    include_derived_types: bool | None = None,
    second_programmersound_relationship_catalog: Any = None,
    derived_programmersound_instances: Any = None,
    second_derived_programmersound_instances: Any = None,
) -> dict[str, Any]:
    """Qualify a one-way official programmerSounds census. Never a write grant."""
    catalog = _require_parsed(relationship_catalog, "AudioTable relationship catalog")
    problems: list[str] = list(catalog.get("problems") or []) if catalog is not None else ["relationship catalog missing"]
    listed = False
    schema = {}
    if catalog is not None:
        schema = catalog.get("relationships") or {}
        listed = isinstance(schema, dict) and OFFICIAL_PROGRAMMERSOUNDS_RELATIONSHIP in schema
        if listed:
            row = schema[OFFICIAL_PROGRAMMERSOUNDS_RELATIONSHIP]
            if row.get("cardinality") != "ToMany" or row.get("destinationType") != OFFICIAL_PROGRAMMERSOUNDS_DESTINATION:
                listed = False
                problems.append("official programmerSounds schema is not ToMany ProgrammerSound")
        else:
            problems.append("official AudioTable catalog does not list programmerSounds")

    if truncated is True:
        problems.append("AudioTable consumer census is truncated; fail closed")
    if second_tables is not None and json.dumps(tables, sort_keys=True, default=str) != json.dumps(second_tables, sort_keys=True, default=str):
        problems.append("AudioTable census changed between official read passes")
    if identity is not None or second_identity is not None:
        if not _identities_match(identity, second_identity if second_identity is not None else identity):
            problems.append("project identity is missing or changed during AudioTable consumer reads")

    consumers: list[dict[str, Any]] = []
    omitted = False
    if type(tables) is not list or len(tables) > MAX_TABLES:
        problems.append("AudioTable census must be a bounded list")
        tables = []
    try:
        for table in tables:
            row = _as_mapping(table)
            if row is None or row.get("entity") != "AudioTable":
                raise ValueError("census row is not an AudioTable")
            table_id = _guid(row.get("id"))
            relations = _as_mapping(row.get("relationships")) or {}
            if OFFICIAL_PROGRAMMERSOUNDS_RELATIONSHIP not in relations:
                omitted = True
                problems.append("official programmerSounds relationship omitted from instance " + table_id)
                continue
            dests = _destinations(relations[OFFICIAL_PROGRAMMERSOUNDS_RELATIONSHIP], expected_entity=OFFICIAL_PROGRAMMERSOUNDS_DESTINATION)
            consumers.append({"audio_table_id": table_id, "programmer_sounds": dests})
    except ValueError as exc:
        problems.append(str(exc))

    # One-way programmerSounds completeness is independent of inverse,
    # findInstances, and observed-placeholder metadata.
    one_way = (not problems and listed and not omitted and truncated is not True)

    inverse_catalog = None
    if official_inverse_relationship_catalog is not None:
        inverse_catalog = _require_parsed(official_inverse_relationship_catalog, "ProgrammerSound relationship catalog")
    if second_programmersound_relationship_catalog is not None:
        second_inverse = _require_parsed(second_programmersound_relationship_catalog, "ProgrammerSound relationship catalog")
        if json.dumps((inverse_catalog or {}).get("relationships"), sort_keys=True, default=str) != json.dumps((second_inverse or {}).get("relationships"), sort_keys=True, default=str):
            problems.append("official ProgrammerSound relationship catalog changed between official read passes")
    inverse_info = official_inverse_relationship(inverse_catalog) if inverse_catalog is not None else None
    inverse_official = bool(inverse_info and inverse_info.get("name") and not inverse_info.get("ambiguous"))
    inverse_name = inverse_info.get("name") if inverse_official else None
    if inverse_info and inverse_info.get("ambiguous"):
        problems.append("official ProgrammerSound inverse catalog lists multiple AudioTable/ProgrammerSoundPlaceholder relationships: " + ",".join(inverse_info.get("names") or []))
    if official_inverse_relationship_catalog is not None and not inverse_official and not (inverse_info and inverse_info.get("ambiguous")):
        problems.append("official ProgrammerSound relationship catalog does not list a unique inverse to AudioTable or ProgrammerSoundPlaceholder")

    observed_inverse_agrees = None
    if programmer_sounds is not None:
        if type(programmer_sounds) is not list or len(programmer_sounds) > MAX_DESTINATIONS:
            problems.append("ProgrammerSound inverse census is missing or unbounded")
        else:
            from_tables = {(row["audio_table_id"], item["id"]) for row in consumers for item in row["programmer_sounds"]}
            from_sounds: set[tuple[str, str]] = set()
            try:
                for sound in programmer_sounds:
                    srow = _as_mapping(sound)
                    if srow is None or srow.get("entity") != "ProgrammerSound":
                        raise ValueError("inverse census row is not a ProgrammerSound")
                    sound_id = _guid(srow.get("id"))
                    placeholder = srow.get("placeholder_id")
                    if placeholder is None:
                        continue
                    from_sounds.add((_guid(placeholder), sound_id))
                observed_inverse_agrees = from_tables == from_sounds
                if not observed_inverse_agrees:
                    problems.append("observed ProgrammerSound placeholder set disagrees with AudioTable.programmerSounds")
            except ValueError as exc:
                problems.append(str(exc))
                observed_inverse_agrees = False

    find_complete = False
    bidirectional = None
    official_pairs: set[tuple[str, str]] = set()
    find_omitted = False
    if find_instances_truncated is True:
        problems.append("ProgrammerSound findInstances census is truncated; fail closed")
    if second_programmersound_instances is not None and json.dumps(programmersound_instances, sort_keys=True, default=str) != json.dumps(second_programmersound_instances, sort_keys=True, default=str):
        problems.append("ProgrammerSound findInstances census changed between official read passes")
    if programmersound_instances is not None:
        if type(programmersound_instances) is not list or len(programmersound_instances) > MAX_DESTINATIONS:
            problems.append("ProgrammerSound findInstances census is missing or unbounded")
        else:
            seen_sounds: set[str] = set()
            try:
                for sound in programmersound_instances:
                    srow = _as_mapping(sound)
                    if srow is None or srow.get("entity") != "ProgrammerSound":
                        raise ValueError("findInstances census row is not a ProgrammerSound")
                    sound_id = _guid(srow.get("id"))
                    if sound_id in seen_sounds:
                        raise ValueError("duplicate ProgrammerSound findInstances destination")
                    seen_sounds.add(sound_id)
                    if inverse_official:
                        relations = _as_mapping(srow.get("relationships")) or {}
                        if inverse_name not in relations:
                            find_omitted = True
                            problems.append("official inverse relationship " + inverse_name + " omitted from ProgrammerSound " + sound_id)
                            continue
                        dest = _official_toone_destination(
                            relations[inverse_name],
                            expected_types=set(OFFICIAL_INVERSE_DESTINATION_TYPES),
                            supertypes=installed_official_placeholder_supertype_catalog(),
                        )
                        if dest is None:
                            if inverse_info.get("isRequired") is True:
                                problems.append("required official inverse destination missing on ProgrammerSound " + sound_id)
                            continue
                        official_pairs.add((dest["id"], dest["entity"], sound_id))
            except ValueError as exc:
                problems.append(str(exc))
                parse_failed = True
            else:
                parse_failed = False
            find_complete = (
                find_instances_truncated is not True
                and not parse_failed
                and not any(
                    "findInstances census changed" in problem or "findInstances census is missing" in problem
                    for problem in problems
                )
            )
            if inverse_official:
                table_ids = {row["audio_table_id"] for row in consumers}
                from_tables = {(row["audio_table_id"], item["id"]) for row in consumers for item in row["programmer_sounds"]}
                from_sound_tables: set[tuple[str, str]] = set()
                identity_conflict = False
                for dest_id, dest_entity, sound_id in official_pairs:
                    table_like = dest_entity == "AudioTable" or (
                        dest_entity == "ProgrammerSoundPlaceholder" and dest_id in table_ids
                    )
                    if table_like:
                        if dest_id not in table_ids:
                            problems.append("placeholder AudioTable destination is absent from official AudioTable census")
                            identity_conflict = True
                        else:
                            from_sound_tables.add((dest_id, sound_id))
                    elif dest_id in table_ids:
                        problems.append("official non-AudioTable placeholder destination reuses an AudioTable identity")
                        identity_conflict = True
                listed_sound_ids = {item[1] for item in from_tables}
                found_sound_ids = {item.get("id") for item in programmersound_instances if isinstance(item, dict)}
                if find_complete and not find_omitted and one_way and not identity_conflict:
                    missing = listed_sound_ids - found_sound_ids
                    if missing:
                        problems.append("AudioTable.programmerSounds includes ProgrammerSounds absent from official findInstances")
                        bidirectional = False
                    else:
                        bidirectional = from_sound_tables == from_tables
                        if bidirectional is not True:
                            problems.append("official findInstances AudioTable placeholder set disagrees with AudioTable.programmerSounds")
                            bidirectional = False
                else:
                    bidirectional = False

    derived_accounted = None
    if derived_programmersound_instances is not None:
        if type(derived_programmersound_instances) is not list or len(derived_programmersound_instances) > MAX_DESTINATIONS:
            problems.append("derived ProgrammerSound findInstances census is missing or unbounded")
            derived_accounted = False
        elif second_derived_programmersound_instances is not None and json.dumps(derived_programmersound_instances, sort_keys=True, default=str) != json.dumps(second_derived_programmersound_instances, sort_keys=True, default=str):
            problems.append("derived ProgrammerSound findInstances census changed between official read passes")
            derived_accounted = False
        else:
            try:
                derived_ids: set[str] = set()
                for row in derived_programmersound_instances:
                    item = _as_mapping(row)
                    if item is None or type(item.get("entity")) is not str or not item.get("entity"):
                        raise ValueError("derived findInstances row is unreadable")
                    identifier = _guid(item.get("id"))
                    if identifier in derived_ids:
                        raise ValueError("duplicate derived ProgrammerSound findInstances destination")
                    derived_ids.add(identifier)
                exact_ids = set()
                if type(programmersound_instances) is list:
                    for row in programmersound_instances:
                        item = _as_mapping(row)
                        if item is not None and item.get("entity") == "ProgrammerSound":
                            try:
                                exact_ids.add(_guid(item.get("id")))
                            except ValueError:
                                pass
                if not exact_ids.issubset(derived_ids):
                    problems.append("exact ProgrammerSound findInstances are not a subset of includeDerivedTypes results")
                    derived_accounted = False
                elif derived_ids != exact_ids and include_derived_types is not True:
                    problems.append("official findInstances includeDerivedTypes revealed additional instances not in the exact-type census")
                    derived_accounted = False
                else:
                    derived_accounted = True
            except ValueError as exc:
                problems.append(str(exc))
                derived_accounted = False

    problems = sorted(set(problems))
    all_studio = False
    return {
        _PARSER_MARK: True,
        "writes_permitted": False,
        "excludes_official_audiotables": False,
        "official_programmersounds_relationship_listed": listed,
        "official_programmersounds_relationship_census_complete": one_way,
        "official_programmersound_inverse_schema_listed": inverse_official,
        "official_inverse_relationship_name": inverse_name,
        "official_programmersound_find_instances_census_complete": bool(find_complete and programmersound_instances is not None),
        "official_find_instances_includes_derived_types": include_derived_types is True,
        "official_derived_types_accounted": derived_accounted,
        "official_bidirectional_census_agrees": bidirectional,
        "observed_placeholder_inverse_agrees": observed_inverse_agrees,
        "observed_placeholder_inverse_source": (
            "official-examples-metadata-observed-not-scripting-type-page"
            if programmer_sounds is not None else None
        ),
        "official_inverse_source": (
            "official-entity-relationships-or-document" if inverse_official else None
        ),
        "all_studio_consumers_verified": all_studio,
        "external_consumers_verified": False,
        "physical_path_dependencies_verified": False,
        "locale_and_keys_txt_verified": False,
        "source_directory_members_enumerated": False,
        "executable": False,
        "consumers": consumers,
        "problems": problems,
        "reasons": [
            official_audiotable_consumer_write_refusal(),
            "AudioTable.programmerSounds is the official one-way studio relationship census",
            "ProgrammerSound inverse is official only when entity.relationships or entity.document lists a unique relationship to AudioTable or ProgrammerSoundPlaceholder; the ProgrammerSound type page does not document placeholder",
            "A closed official findInstances cross-check is not all-studio-consumer, physical, keys.txt, or external game-callback verification",
            "Physical source directories, locales, keys.txt, aliases, and game-callback consumers stay unproven",
        ],
    }



OFFICIAL_INVERSE_DESTINATION_TYPES = frozenset({"AudioTable", "ProgrammerSoundPlaceholder"})
OFFICIAL_AUDIOTABLE_PATH_PROPERTIES = ("sourceDirectory", "isLocalized", "includeSubDirectories")
# Dialogue and Localization 13.1 documents locale codes in the preferences
# dialog assets tab. Installed 2.03.14 Project/Workspace/Entity type pages do
# not document a scripting locale-list method. Live official model.Locale
# plus Entity.findInstances and localeCode are official-entity-schema, not a
# type-page locale API, and not physical or keys.txt verification.
OFFICIAL_SCRIPTING_LOCALE_LIST_API_DOCUMENTED = False
OFFICIAL_LOCALE_LIST_API_ABSENCE = (
    "Official 2.03.14 type pages do not document a locale-list method. Locales "
    "are described in Dialogue and Localization 13.1 as preferences-dialog "
    "assets-tab data. Live official studio.project.model.Locale.document() "
    "lists name and localeCode, and Entity.findInstances is the official "
    "generic instance census. That is official-entity-schema, not a type-page "
    "locale API. This module does not scan source directories, keys.txt, or "
    "official package audio."
)
# Frozen from live official entity.relationships / document() / superEntities
# in the isolated official-examples sandbox, 2026-11-19 15:08-15:09 Asia/Shanghai.
# The fade-curve relationships are recorded as schema only; they are not a write grant.
OFFICIAL_PROGRAMMERSOUND_RELATIONSHIPS = {
    "automators": {"cardinality": "ToMany", "destinationType": "Automator", "isRequired": False},
    "modulators": {"cardinality": "ToMany", "destinationType": "Modulator", "isRequired": False},
    "snapshotProperties": {"cardinality": "ToMany", "destinationType": "SnapshotProperty", "isRequired": False},
    "customBindings": {"cardinality": "ToOne", "destinationType": "ControlSurfaceCustomBinding", "isRequired": False},
    "selector": {"cardinality": "ToOne", "destinationType": "Selector", "isRequired": False},
    "triggerConditions": {"cardinality": "ToMany", "destinationType": "TriggerCondition", "isRequired": False},
    "fadeInCurve": {"cardinality": "ToOne", "destinationType": "FadeCurve", "isRequired": False},
    "fadeOutCurve": {"cardinality": "ToOne", "destinationType": "FadeCurve", "isRequired": False},
    "relatedFadeCurves": {"cardinality": "ToMany", "destinationType": "FadeCurve", "isRequired": False},
    "audioTrack": {"cardinality": "ToOne", "destinationType": "AudioTrack", "isRequired": False},
    "parameter": {"cardinality": "ToOne", "destinationType": "Parameter", "isRequired": False},
    "playPercentage": {"cardinality": "ToOne", "destinationType": "PlayPercentage", "isRequired": False},
    "owner": {"cardinality": "ToOne", "destinationType": "MultiSound", "isRequired": False},
    "placeholder": {"cardinality": "ToOne", "destinationType": "ProgrammerSoundPlaceholder", "isRequired": False},
}
OFFICIAL_PLACEHOLDER_CONCRETE_SUPERENTITIES = {
    "AudioTable": OFFICIAL_AUDIOTABLE_SUPERENTITIES,
    "AudioFile": ("EncodableAsset", "ReferenceableData", "ProgrammerSoundPlaceholder"),
}
OFFICIAL_LOCALE_ENTITY = "Locale"
OFFICIAL_LOCALE_CODE_PROPERTY = "localeCode"
LEXICAL_WRITE_REFUSAL = (
    "Official AudioTable source-path qualification is lexical and read-only. "
    "It does not expand environment variables against the host, does not stat "
    "or list directories, does not read keys.txt, and does not scan official "
    "package audio. Computed lexical paths are not physical, locale, or "
    "keys.txt verification, and they do not open SourceSync apply or recovery."
)
_ENV_TOKEN_RE = re.compile(r"%[^%\\/]+%|\$\{[^}]+\}|\$[A-Za-z_][A-Za-z0-9_]*")


def official_scripting_locale_list_api_documented() -> bool:
    return OFFICIAL_SCRIPTING_LOCALE_LIST_API_DOCUMENTED is True


def official_locale_list_api_absence_reason() -> str:
    return OFFICIAL_LOCALE_LIST_API_ABSENCE


def installed_official_programmersound_relationship_catalog() -> dict:
    return parse_official_entity_relationship_catalog(OFFICIAL_PROGRAMMERSOUND_RELATIONSHIPS)


def installed_official_placeholder_supertype_catalog() -> dict[str, tuple[str, ...]]:
    return dict(OFFICIAL_PLACEHOLDER_CONCRETE_SUPERENTITIES)


def official_placeholder_destination_allowed(entity: Any, *, supertypes: Any = None) -> bool:
    if entity == "ProgrammerSoundPlaceholder":
        return True
    catalog = supertypes if isinstance(supertypes, dict) else installed_official_placeholder_supertype_catalog()
    parents = catalog.get(entity)
    return isinstance(parents, (tuple, list)) and "ProgrammerSoundPlaceholder" in parents


def installed_official_locale_schema() -> dict:
    return {
        _PARSER_MARK: True,
        "shape": "schema_only",
        "entity": OFFICIAL_LOCALE_ENTITY,
        "code_property": OFFICIAL_LOCALE_CODE_PROPERTY,
        "locales": [],
        "problems": [],
        "official_source": "official-entity-schema-and-findinstances-not-type-page",
    }


def installed_official_locale_catalog() -> dict:
    # Schema only; locale instances are per-project findInstances receipts.
    return installed_official_locale_schema()


def official_inverse_relationship(catalog: Any) -> dict[str, Any] | None:
    """Return the unique official ProgrammerSound relationship targeting AudioTable or ProgrammerSoundPlaceholder."""
    parsed = catalog if isinstance(catalog, dict) and catalog.get(_PARSER_MARK) is True else None
    if parsed is None:
        return None
    matches: list[tuple[str, dict[str, Any]]] = []
    relationships = parsed.get("relationships")
    if not isinstance(relationships, dict):
        return None
    for name, row in relationships.items():
        if not isinstance(row, dict):
            continue
        if row.get("destinationType") in OFFICIAL_INVERSE_DESTINATION_TYPES:
            matches.append((name, row))
    if len(matches) == 1:
        name, row = matches[0]
        return {"name": name, "cardinality": row["cardinality"], "destinationType": row["destinationType"], "isRequired": row["isRequired"]}
    if len(matches) > 1:
        return {"ambiguous": True, "names": [item[0] for item in matches]}
    return None


def _official_toone_destination(value: Any, *, expected_types: set[str], supertypes: Any = None) -> dict[str, str] | None:
    data = _as_mapping(value)
    if data is None:
        raise ValueError("official inverse relationship receipt is not a mapping")
    if data.get("cardinality") != "ToOne":
        raise ValueError("official ProgrammerSound inverse must be ToOne")
    dests = data.get("destinations")
    if type(dests) is not list:
        raise ValueError("official inverse destinations are missing")
    if len(dests) == 0:
        return None
    if len(dests) != 1:
        raise ValueError("official ToOne inverse has multiple destinations")
    row = _as_mapping(dests[0])
    if row is None:
        raise ValueError("official inverse destination is unreadable")
    identifier = _guid(row.get("id"))
    entity = row.get("entity")
    if entity in expected_types or official_placeholder_destination_allowed(entity, supertypes=supertypes):
        return {"id": identifier, "entity": entity}
    raise ValueError("official inverse destination entity is not an official ProgrammerSoundPlaceholder type")


def qualify_official_programmersound_find_instances_census(
    *,
    relationship_catalog: Any,
    tables: Any,
    programmersound_relationship_catalog: Any,
    programmersound_instances: Any,
    second_tables: Any = None,
    second_programmersound_instances: Any = None,
    identity: Mapping[str, Any] | None = None,
    second_identity: Mapping[str, Any] | None = None,
    truncated: bool = False,
    find_instances_truncated: bool = False,
    include_derived_types: bool | None = None,
    second_programmersound_relationship_catalog: Any = None,
    derived_programmersound_instances: Any = None,
    second_derived_programmersound_instances: Any = None,
) -> dict[str, Any]:
    """Qualify official findInstances ProgrammerSound census against AudioTable.programmerSounds.

    Completeness here is not all-studio-consumer verification and not a write grant.
    """
    base = qualify_official_audiotable_programmer_sound_census(
        relationship_catalog=relationship_catalog,
        tables=tables,
        second_tables=second_tables,
        identity=identity,
        second_identity=second_identity,
        truncated=truncated,
        official_inverse_relationship_catalog=programmersound_relationship_catalog,
        programmersound_instances=programmersound_instances,
        second_programmersound_instances=second_programmersound_instances,
        find_instances_truncated=find_instances_truncated,
        include_derived_types=include_derived_types,
        second_programmersound_relationship_catalog=second_programmersound_relationship_catalog,
        derived_programmersound_instances=derived_programmersound_instances,
        second_derived_programmersound_instances=second_derived_programmersound_instances,
    )
    return base


def _environment_tokens(value: str) -> list[str]:
    return _ENV_TOKEN_RE.findall(value)


def _lexical_project_source_path(project_path: Any, source_directory: Any) -> dict[str, Any]:
    if type(project_path) is not str or not project_path:
        raise ValueError("project_path is missing")
    if type(source_directory) is not str or not source_directory or len(source_directory) > 32768:
        raise ValueError("sourceDirectory is missing or unbounded")
    if any(ord(c) < 32 for c in source_directory):
        raise ValueError("sourceDirectory contains control characters")
    tokens = _environment_tokens(source_directory)
    if tokens or source_directory.startswith("~"):
        return {
            "computed": False,
            "reason": "sourceDirectory contains unverified environment or home expansion",
            "environment_variable_tokens": tokens or ["~"],
        }
    windows = bool(re.match(r"^[A-Za-z]:[\\/]", project_path) or project_path.startswith("\\\\"))
    module = __import__("ntpath") if windows else __import__("posixpath")
    if not module.isabs(project_path) or project_path.startswith(("\\\\", "//")):
        raise ValueError("project path flavor is unsupported or ambiguous")
    if source_directory.startswith(("\\\\", "//")) or "://" in source_directory:
        raise ValueError("network/device/URI source directory is not resolved")
    if windows:
        drive, tail = module.splitdrive(source_directory)
        if (drive and not re.fullmatch(r"[A-Za-z]:", drive)) or (drive and not tail.startswith(("/", "\\"))):
            raise ValueError("drive-relative source directory is ambiguous")
        if not drive and source_directory.startswith(("/", "\\")):
            raise ValueError("rooted source directory has no explicit drive")
        project_folder = module.dirname(project_path)
        lexical = module.normpath(module.join(project_folder, source_directory))
    else:
        if "\\" in source_directory:
            raise ValueError("source directory uses another platform's path syntax")
        project_folder = module.dirname(project_path)
        lexical = module.normpath(module.join(project_folder, source_directory))
    return {"computed": True, "lexical_directory": lexical, "environment_variable_tokens": []}


def parse_official_locale_instance_catalog(raw: Any, *, code_property: Any = None) -> dict[str, Any]:
    """Parse a caller-supplied official locale instance catalog. Missing is the installed default."""
    if raw is None:
        return installed_official_locale_catalog()
    data = raw if isinstance(raw, dict) and raw.get(_PARSER_MARK) is True else None
    if data is None:
        return {
            _PARSER_MARK: True,
            "shape": "invalid",
            "entity": None,
            "code_property": None,
            "locales": [],
            "problems": ["locale catalog was not produced by the official parser"],
        }
    problems = list(data.get("problems") or [])
    entity = data.get("entity")
    prop = data.get("code_property") if data.get("code_property") is not None else code_property
    if type(entity) is not str or not entity:
        problems.append("official locale entity name is missing")
    if type(prop) is not str or not prop:
        problems.append("official locale code property name is missing")
    rows = data.get("locales")
    locales: list[dict[str, str]] = []
    if type(rows) is not list or len(rows) > MAX_TABLES:
        problems.append("official locale instances are missing or unbounded")
        rows = []
    seen: set[str] = set()
    try:
        for row in rows:
            item = _as_mapping(row)
            if item is None or item.get("entity") != entity:
                raise ValueError("locale instance entity does not match official locale catalog")
            identifier = _guid(item.get("id"))
            if identifier in seen:
                raise ValueError("duplicate official locale instance")
            seen.add(identifier)
            code = item.get(prop) if type(prop) is str else None
            if type(code) is not str:
                code = item.get("locale_code")
            if type(code) is not str or not code or "/" in code or "\\" in code or len(code) > 64:
                raise ValueError("official locale code is unreadable")
            locales.append({"id": identifier, "entity": entity, "locale_code": code})
    except ValueError as exc:
        problems.append(str(exc))
        locales = []
    locales.sort(key=lambda item: item["locale_code"])
    shape = "named_map" if not problems and locales else ("empty" if not problems else "invalid")
    if not problems and not locales:
        problems.append("official locale instance catalog is empty")
        shape = "empty"
    return {
        _PARSER_MARK: True,
        "shape": shape,
        "entity": entity if type(entity) is str else None,
        "code_property": prop if type(prop) is str else None,
        "locales": locales,
        "problems": problems,
    }


def qualify_official_audiotable_lexical_source_paths(
    *,
    tables: Any,
    project_path: Any,
    official_locale_catalog: Any = None,
    second_tables: Any = None,
    second_official_locale_catalog: Any = None,
    identity: Mapping[str, Any] | None = None,
    second_identity: Mapping[str, Any] | None = None,
    truncated: bool = False,
    scan_source_directories: bool = False,
    read_keys_txt: bool = False,
    scan_official_package_audio: bool = False,
) -> dict[str, Any]:
    """Lexical official sourceDirectory / locale / keys.txt qualification. Never a filesystem scan or write."""
    problems: list[str] = []
    if scan_source_directories or read_keys_txt or scan_official_package_audio:
        problems.append(
            "refused source-directory, keys.txt, or official-package scan; lexical qualification does not read those files"
        )
    if truncated is True:
        problems.append("AudioTable lexical path census is truncated; fail closed")
    if second_tables is not None and json.dumps(tables, sort_keys=True, default=str) != json.dumps(second_tables, sort_keys=True, default=str):
        problems.append("AudioTable lexical census changed between official read passes")
    if identity is not None or second_identity is not None:
        if not _identities_match(identity, second_identity if second_identity is not None else identity):
            problems.append("project identity is missing or changed during AudioTable lexical reads")
    locale_catalog = parse_official_locale_instance_catalog(official_locale_catalog)
    if official_locale_catalog is None:
        locale_catalog = installed_official_locale_catalog()
    if second_official_locale_catalog is not None:
        second_locale = parse_official_locale_instance_catalog(second_official_locale_catalog)
        if json.dumps(locale_catalog.get("locales"), sort_keys=True, default=str) != json.dumps(second_locale.get("locales"), sort_keys=True, default=str):
            problems.append("official locale catalog changed between official read passes")
            problems.extend(second_locale.get("problems") or [])
    locale_listed = bool(locale_catalog.get("locales")) and not locale_catalog.get("problems")
    if official_locale_catalog is not None and locale_catalog.get("problems"):
        problems.extend(locale_catalog["problems"])

    rows: list[dict[str, Any]] = []
    if type(tables) is not list or len(tables) > MAX_TABLES:
        problems.append("AudioTable lexical census must be a bounded list")
        tables = []
    try:
        for table in tables:
            item = _as_mapping(table)
            if item is None or item.get("entity") != "AudioTable":
                raise ValueError("lexical census row is not an AudioTable")
            table_id = _guid(item.get("id"))
            props = _as_mapping(item.get("properties")) or {}
            missing = [name for name in OFFICIAL_AUDIOTABLE_PATH_PROPERTIES if name not in props]
            if missing:
                problems.append("official path properties omitted from instance " + table_id + ": " + ",".join(missing))
                continue
            source = props.get("sourceDirectory")
            localized = props.get("isLocalized")
            include = props.get("includeSubDirectories")
            if localized not in (True, False) or include not in (True, False):
                problems.append("isLocalized or includeSubDirectories is not an official boolean on " + table_id)
                continue
            try:
                lexical = _lexical_project_source_path(project_path, source)
            except ValueError as exc:
                problems.append(str(exc) + " on " + table_id)
                continue
            computed_dirs: list[str] = []
            keys_txt: list[str] = []
            localized_computed = False
            if lexical.get("computed") is True:
                root = lexical["lexical_directory"]
                if localized is False:
                    computed_dirs = [root]
                    localized_computed = True
                elif locale_listed:
                    module = __import__("ntpath") if (re.match(r"^[A-Za-z]:", root) or "\\" in root) else __import__("posixpath")
                    for locale in locale_catalog["locales"]:
                        computed_dirs.append(module.normpath(module.join(root, locale["locale_code"])))
                    localized_computed = True
                    official_schema = (
                        locale_catalog.get("entity") == OFFICIAL_LOCALE_ENTITY
                        and locale_catalog.get("code_property") == OFFICIAL_LOCALE_CODE_PROPERTY
                    )
                    if official_schema:
                        problems.append("lexical locale suffixes used official model.Locale.findInstances / localeCode; type pages still do not document a locale-list method, and paths are not physically verified")
                    else:
                        problems.append("lexical locale suffixes used a caller-supplied official locale catalog; installed scripting type pages still do not document a locale-list API")
                else:
                    problems.append("localized AudioTable " + table_id + " has no official Locale.findInstances locale list; suffix paths stay uncomputed")
                if localized_computed:
                    module = __import__("ntpath") if (re.match(r"^[A-Za-z]:", root) or "\\" in root) else __import__("posixpath")
                    keys_txt = [module.join(path, "keys.txt") for path in computed_dirs]
            entries = []
            if computed_dirs:
                if localized is False:
                    entries = [{"path": computed_dirs[0], "locale_code": None, "include_sub_directories": include}]
                elif locale_listed:
                    for locale, path in zip(locale_catalog["locales"], computed_dirs):
                        entries.append({
                            "path": path,
                            "locale_code": locale["locale_code"],
                            "include_sub_directories": include,
                        })
            rows.append({
                "audio_table_id": table_id,
                "source_directory": source,
                "is_localized": localized,
                "include_sub_directories": include,
                "environment_variable_tokens": lexical.get("environment_variable_tokens") or [],
                "lexical_source_directories": computed_dirs,
                "lexical_source_entries": entries,
                "lexical_keys_txt_paths": keys_txt,
                "lexical_paths_computed": bool(computed_dirs),
            })
    except ValueError as exc:
        problems.append(str(exc))

    problems = sorted(set(problems))
    any_computed = any(row["lexical_paths_computed"] for row in rows)
    return {
        _PARSER_MARK: True,
        "writes_permitted": False,
        "executable": False,
        "excludes_official_audiotables": False,
        "official_scripting_locale_list_api_documented": official_scripting_locale_list_api_documented(),
        "official_locale_catalog_listed": locale_listed,
        "official_lexical_source_paths_computed": any_computed and not any("truncated" in problem or "changed between" in problem or "identity" in problem or "refused" in problem for problem in problems) and all(row["lexical_paths_computed"] for row in rows) and bool(rows),
        "physical_path_dependencies_verified": False,
        "locale_and_keys_txt_verified": False,
        "source_directory_members_enumerated": False,
        "keys_txt_read": False,
        "official_package_audio_scanned": False,
        "tables": rows,
        "problems": problems,
        "reasons": [
            LEXICAL_WRITE_REFUSAL,
            OFFICIAL_LOCALE_LIST_API_ABSENCE,
            "Dialogue and Localization 13.1: localized tables append locale codes; keys.txt in each source directory filters membership; unlisted files are omitted from the bank.",
        ],
    }
