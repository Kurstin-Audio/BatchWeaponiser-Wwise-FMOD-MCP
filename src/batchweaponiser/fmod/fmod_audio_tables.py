"""Typed AudioTable read evidence and conservative lexical source-directory impact.

No filesystem reads, environment expansion, AudioTable creation or write grants.
FMOD's documented sourceDirectory is interpreted relative to the live project.
Recursion/locales, aliases, CSV membership and external runtime use are NOT proven
by a lexical envelope; an empty candidate list never certifies their absence.
"""
from copy import deepcopy
import json
import math
import ntpath
import posixpath
import re
import unicodedata

from batchweaponiser.fmod.fmod_audio_consumers import ConsumerInspectionError, _guid, _path
from batchweaponiser.fmod.fmod_source_sync import _hash, MAX_ENTRIES
from batchweaponiser.fmod.fmod_source_sync_authorization import _digest, _relative

MAX_IMPACT_WORK = 640000
MAX_IMPACT_BYTES = 4 * 1024**2


def normalize_audio_tables(payload, *, reader_sha256):
    result = deepcopy(payload) if type(payload) is dict else {}
    problems = result.get("problems")
    problems = list(problems) if type(problems) is list and all(type(p) is str for p in problems) else ["AudioTable problems are unreadable"]
    result.update(census_complete=False, audio_tables_sha256=None, reader_sha256=reader_sha256,
                  bank_forward_links_complete=False, path_dependencies_verified=False,
                  external_consumers_verified=False, executable=False)
    try:
        if type(result.get("schema")) is not int or result["schema"] != 1 or not _digest(reader_sha256):
            raise ValueError("invalid AudioTable schema/reader")
        _guid(result.get("workspace_id")); _path(result.get("project_path"))
        if result.get("truncated") is not False:
            raise ValueError("AudioTable completeness is unknown or truncated")
        if len(json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")) > 4 * 1024**2:
            raise ValueError("AudioTable evidence byte budget exceeded")
        tables, banks = result.get("tables"), result.get("banks")
        if (type(tables) is not list or type(banks) is not list or len(tables)+len(banks)>20000):
            raise ValueError("AudioTable/Bank census must be bounded arrays")
        ids = {}; edges = 0; fields = 0
        def scalar(value):
            return (value is None or type(value) in (bool, int)
                    or (type(value) is str and len(value)<=32768)
                    or (type(value) is float and math.isfinite(value)))
        def relation(value):
            nonlocal edges
            if (type(value) is not dict or set(value)!={"cardinality", "ordered", "destinations"}
                    or value["cardinality"] not in {"ToOne", "ToMany"} or type(value["ordered"]) is not bool
                    or type(value["destinations"]) is not list):
                raise ValueError("unreadable AudioTable relationship")
            ds=value["destinations"]; edges+=len(ds)
            if edges>640000 or (value["cardinality"]=="ToOne" and len(ds)>1):
                raise ValueError("AudioTable relationship cardinality/budget exceeded")
            seen=set()
            for dest in ds:
                if type(dest) is not dict or set(dest)!={"id", "entity"}:
                    raise ValueError("invalid AudioTable destination")
                identifier=_guid(dest["id"]); _path(dest["entity"])
                if identifier in seen: raise ValueError("duplicate AudioTable destination")
                seen.add(identifier)
            if not value["ordered"]: ds.sort(key=lambda d:d["id"])
        for table in tables:
            if (type(table) is not dict or set(table)!={"id", "entity", "properties", "relationships"}
                    or table["entity"]!="AudioTable"):
                raise ValueError("invalid AudioTable row")
            identifier=_guid(table["id"])
            if identifier in ids: raise ValueError("duplicate AudioTable/Bank identity")
            ids[identifier]=table
            if type(table["properties"]) is not dict or type(table["relationships"]) is not dict:
                raise ValueError("unreadable AudioTable maps")
            fields+=len(table["properties"])+len(table["relationships"])
            if fields>640000: raise ValueError("AudioTable field budget exceeded")
            for key,value in table["properties"].items():
                _path(key)
                if not (scalar(value) or (type(value) is list and len(value)<=20000 and all(scalar(v) for v in value))):
                    raise ValueError("invalid AudioTable property value")
            if type(table["properties"].get("sourceDirectory")) is not str:
                raise ValueError("AudioTable.sourceDirectory must be present as a string")
            for key,value in table["relationships"].items(): _path(key); relation(value)
        table_ids=set(ids); paths=set()
        for bank in banks:
            if type(bank) is not dict or set(bank)!={"id", "path", "audio_table"}:
                raise ValueError("invalid Bank AudioTable row")
            identifier=_guid(bank["id"])
            if identifier in ids: raise ValueError("duplicate AudioTable/Bank identity")
            ids[identifier]=bank; path=_path(bank["path"])
            if not path.startswith("bank:/") or not path[6:] or path.casefold() in paths:
                raise ValueError("invalid or ambiguous AudioTable Bank path")
            _relative(path[6:]); paths.add(path.casefold()); relation(bank["audio_table"])
            if bank["audio_table"]["cardinality"]!="ToOne": raise ValueError("Bank.audioTable must be ToOne")
            for dest in bank["audio_table"]["destinations"]:
                if dest["entity"]!="AudioTable" or dest["id"] not in table_ids:
                    raise ValueError("Bank references a missing or mistyped AudioTable")
        tables.sort(key=lambda r:r["id"]); banks.sort(key=lambda r:r["id"])
        for table in tables:
            for value in table["relationships"].values():
                for dest in value["destinations"]:
                    if dest["id"] in ids and dest["entity"] != ("AudioTable" if dest["id"] in table_ids else "Bank"):
                        raise ValueError("AudioTable relationship type contradicts census")
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError, RecursionError) as exc:
        problems.append(str(exc))
    result["problems"]=sorted(set(problems))
    if not problems:
        result.update(census_complete=True, bank_forward_links_complete=True)
        result["audio_tables_sha256"]=_hash({k:result[k] for k in
            ("schema", "project_path", "workspace_id", "reader_sha256", "tables", "banks")})
    return result


def _lexical_directory(project_path, value, *, literal=False):
    """Normalize syntax only, never stat/resolve/expand a referenced directory."""
    project_path=_path(project_path)
    if type(value) is not str or not value or len(value)>32768 or any(ord(c)<32 for c in value):
        raise ValueError("empty or invalid AudioTable source directory")
    if not literal and ("$" in value or "%" in value or value.startswith("~")):
        raise ValueError("source directory contains unverified environment/home expansion")
    windows=bool(ntpath.splitdrive(project_path)[0]); module=ntpath if windows else posixpath
    if not module.isabs(project_path) or project_path.startswith(("\\\\", "//")):
        raise ValueError("project path flavor is unsupported or ambiguous")
    if value.startswith(("\\\\", "//")) or "://" in value:
        raise ValueError("network/device/URI source directory is not resolved")
    if windows:
        drive,tail=ntpath.splitdrive(value)
        if (drive and not re.fullmatch(r"[a-zA-Z]:",drive)) or (drive and not tail.startswith(("/", "\\"))):
            raise ValueError("drive-relative source directory is ambiguous")
        if not drive and value.startswith(("/", "\\")):
            raise ValueError("rooted source directory has no explicit drive")
        if any(c in value for c in ('<','>','"','|','?','*')) or ":" in tail:
            raise ValueError("invalid Windows source directory syntax")
        # Trailing dots/spaces, device names and ADS are aliases, not a lexical
        # proof of disjointness. Dot/parent segments retain documented semantics.
        parts=tail.replace("\\", "/").split("/")
        for part in parts:
            if part in ("", ".", ".."): continue
            if part.endswith((".", " ")) or re.fullmatch(r"(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?",part):
                raise ValueError("Windows directory alias requires physical qualification")
    elif "\\" in value or ntpath.splitdrive(value)[0]:
        raise ValueError("source directory uses another platform's path syntax")
    return module, module.normpath(module.join(module.dirname(project_path), value))


def inspect_sync_audio_table_impact(adapter, preview):
    if (preview.get("complete") is not True or preview.get("truncated") is not False or preview.get("problems")
            or not _digest(preview.get("preview_sha256"))):
        raise ValueError("AudioTable impact requires a complete source-sync preview")
    files=preview.get("files")
    if type(files) is not list or len(files)>MAX_ENTRIES:
        raise ValueError("AudioTable impact requires a bounded sync file list")
    seen=set()
    for file in files:
        relative=_relative(file["destination_relative"])
        key=unicodedata.normalize("NFC", relative).casefold()
        if key in seen: raise ValueError("duplicate AudioTable impact destination")
        seen.add(key)
    observed=adapter.inspect_audio_tables()
    evidence=normalize_audio_tables(observed, reader_sha256=observed.get("reader_sha256") if type(observed) is dict else None)
    if (evidence["census_complete"] is not True or evidence["audio_tables_sha256"]!=observed.get("audio_tables_sha256")
            or any(evidence[k]!=preview["project_identity"][k] for k in ("project_path", "workspace_id"))):
        raise ConsumerInspectionError("AudioTable census is incomplete, changed or from another project", evidence)
    directories=[]; candidates=[]; unresolved=[]
    bank_links={t["id"]:[] for t in evidence["tables"]}
    for bank in evidence["banks"]:
        for dest in bank["audio_table"]["destinations"]:
            bank_links[dest["id"]].append(bank["id"])
    # Both input lists can independently be within their read limits while their
    # Cartesian impact (and repeated Bank lists) exceeds safe CPU/memory bounds.
    # Fail explicitly with bounded partial diagnostics; never return a truncated
    # candidate list carrying success flags.
    work=0; output_bytes=0
    def budget_failure(message):
        raise ConsumerInspectionError(message, {"complete":False, "truncated":True,
            "audio_tables":evidence, "directories":directories, "candidate_impacts":candidates,
            "unresolved":unresolved, "path_dependencies_verified":False, "executable":False})
    def append(target, row):
        nonlocal output_bytes
        size=len(json.dumps(row, ensure_ascii=False, allow_nan=False).encode("utf-8"))
        if output_bytes+size>MAX_IMPACT_BYTES:
            budget_failure("AudioTable impact output budget exceeded; no complete review")
        output_bytes+=size
        target.append(row)
    for table in evidence["tables"]:
        source=table["properties"]["sourceDirectory"]
        bank_ids=bank_links[table["id"]]
        try:
            module,directory=_lexical_directory(evidence["project_path"],source)
            # Normalize roots with the same explicit flavor; this does not
            # confer authority to scan a table's external source directory.
            # The runtime-discovered absolute Assets root is already a literal
            # path, not an AudioTable expression. A '%' in a real project folder
            # must not be interpreted as Studio environment expansion here.
            _,assets=_lexical_directory(evidence["project_path"],preview["destination"]["root"], literal=True)
            key=lambda p:unicodedata.normalize("NFC",p).casefold() if module is ntpath else p
            append(directories, {"audio_table_id":table["id"],"source_directory":source,
                                "lexical_directory":directory,"bank_ids":bank_ids})
            for file in files:
                work+=1
                if work>MAX_IMPACT_WORK:
                    budget_failure("AudioTable impact work budget exceeded; no complete review")
                if file["action"] not in {"create", "replace"}: continue
                relative=_relative(file["destination_relative"])
                destination=module.normpath(module.join(assets,*relative.split("/")))
                try: inside=module.commonpath([key(directory),key(destination)])==key(directory)
                except ValueError: inside=False  # different literal volumes, not physical disjointness
                if inside:
                    append(candidates, {"audio_table_id":table["id"],"bank_ids":bank_ids,
                        "destination_relative":relative,"lexical_destination":destination,
                        "reason":"possible member under source-directory envelope; recursion/locales/CSV not qualified"})
        except ConsumerInspectionError:
            raise
        except ValueError as exc:
            append(unresolved, {"audio_table_id":table["id"],"source_directory":source,"bank_ids":bank_ids,"reason":str(exc)})
    from batchweaponiser.fmod.fmod_official_audiotable_consumers import (
        installed_official_audiotable_relationship_catalog,
        installed_official_programmersound_relationship_catalog,
        qualify_official_audiotable_programmer_sound_census,
        qualify_official_audiotable_lexical_source_paths,
    )
    inspect_census = getattr(adapter, "inspect_official_programmersound_census", None)
    official_census_receipt = None
    if callable(inspect_census):
        from batchweaponiser.fmod.fmod_official_audiotable_prepare_integrity import evidence_fields_from_official_programmersound_census
        official_census_receipt = inspect_census()
        attached = evidence_fields_from_official_programmersound_census(
            official_census_receipt,
            expected_project_path=evidence.get("project_path"),
            expected_workspace_id=evidence.get("workspace_id"),
        )
        evidence = dict(evidence)
        if isinstance(official_census_receipt, dict):
            evidence["official_programmersound_census_receipt"] = official_census_receipt
        if attached.get("ok") is True:
            for key, value in attached.items():
                if key in {"ok", "problems"}:
                    continue
                # Live official two-read overwrites any previously injected evidence fields.
                evidence[key] = value
        elif attached.get("problems"):
            evidence["official_programmersound_census_problems"] = list(attached["problems"])
    official_inverse = evidence.get("official_programmersound_relationship_catalog")
    if not (isinstance(official_inverse, dict) and official_inverse.get("official_parser") is True):
        official_inverse = installed_official_programmersound_relationship_catalog()
    official_audit = qualify_official_audiotable_programmer_sound_census(
        relationship_catalog=installed_official_audiotable_relationship_catalog(),
        tables=evidence.get("tables"),
        identity={"project_path": evidence.get("project_path"), "workspace_id": evidence.get("workspace_id")},
        truncated=evidence.get("truncated") is True or evidence.get("census_complete") is not True,
        official_inverse_relationship_catalog=official_inverse,
        programmersound_instances=evidence.get("official_programmersound_find_instances"),
        second_programmersound_instances=evidence.get("official_programmersound_find_instances_second"),
        find_instances_truncated=evidence.get("official_programmersound_find_instances_truncated") is True,
        include_derived_types=evidence.get("official_programmersound_find_instances_include_derived_types"),
        derived_programmersound_instances=evidence.get("official_programmersound_derived_find_instances"),
    )
    official_lexical = qualify_official_audiotable_lexical_source_paths(
        tables=evidence.get("tables"),
        project_path=evidence.get("project_path"),
        official_locale_catalog=evidence.get("official_locale_catalog"),
        second_official_locale_catalog=evidence.get("official_locale_catalog_second"),
        identity={"project_path": evidence.get("project_path"), "workspace_id": evidence.get("workspace_id")},
        truncated=evidence.get("truncated") is True or evidence.get("census_complete") is not True,
    )
    from batchweaponiser.fmod.fmod_official_audiotable_source_audit import (
        qualify_official_audiotable_physical_source_audit,
        unperformed_official_audiotable_source_audit,
    )
    from batchweaponiser.fmod.fmod_official_audiotable_prepare_integrity import (
        official_source_directories_from_lexical,
        compose_official_audiotable_prepare_integrity,
    )
    allow_root = preview.get("official_source_audit_allow_root") if isinstance(preview, dict) else None
    if allow_root is None and isinstance(evidence, dict):
        allow_root = evidence.get("official_source_audit_allow_root")
    if type(allow_root) is not str:
        official_physical = unperformed_official_audiotable_source_audit()
    else:
        lexical_dirs = official_source_directories_from_lexical(official_lexical)
        if lexical_dirs.get("computed") is not True:
            official_physical = unperformed_official_audiotable_source_audit(
                (lexical_dirs.get("problems") or ["lexical source paths were not computed; physical audit is not started"])[0]
            )
        else:
            official_physical = qualify_official_audiotable_physical_source_audit(
                allow_root=allow_root,
                source_directories=lexical_dirs["source_directories"],
                identity={"project_path": evidence.get("project_path"), "workspace_id": evidence.get("workspace_id"), "allow_root": allow_root},
                second_identity={"project_path": evidence.get("project_path"), "workspace_id": evidence.get("workspace_id"), "allow_root": allow_root},
            )
    from batchweaponiser.fmod.fmod_official_workspace_locale_relationships import (
        qualify_official_workspace_locale_relationships_from_census,
        unperformed_official_workspace_locale_audit,
    )
    official_workspace_locales = unperformed_official_workspace_locale_audit()
    census_receipt = evidence.get("official_programmersound_census_receipt") if isinstance(evidence, dict) else None
    if isinstance(census_receipt, dict):
        official_workspace_locales = qualify_official_workspace_locale_relationships_from_census(
            census_receipt,
            identity={"project_path": evidence.get("project_path"), "workspace_id": evidence.get("workspace_id")},
        )
    official_prepare_integrity = compose_official_audiotable_prepare_integrity(
        consumer_audit=official_audit,
        lexical_audit=official_lexical,
        physical_audit=official_physical,
        workspace_locale_audit=official_workspace_locales,
    )
    return {"schema":1,"preview_sha256":preview["preview_sha256"],"audio_tables_sha256":evidence["audio_tables_sha256"],
            "evidence":evidence,"directories":directories,"candidate_impacts":candidates,"unresolved":unresolved,
            "lexical_paths_resolved":not unresolved,"physical_aliases_verified":False,
            "path_dependencies_verified":False,"all_studio_consumers_verified":False,
            "external_consumers_verified":False,"import_metadata_verified":False,
            "authorization_verified":False,"executable":False,
            "official_programmer_sound_consumer_audit": official_audit,
            "official_lexical_source_path_audit": official_lexical,
            "official_physical_source_audit": official_physical,
            "official_workspace_locale_audit": official_workspace_locales,
            "official_prepare_integrity": official_prepare_integrity}

