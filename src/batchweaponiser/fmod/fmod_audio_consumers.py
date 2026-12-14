"""Read-only direct audio consumer evidence; never a production write gate.

SingleSound census, inverse AudioFile.sounds and Event search contexts must agree.
Event contexts are not guessed immediate ownership or external/transitive usage.
"""
from copy import deepcopy
import ntpath
import posixpath
import re

from batchweaponiser.fmod.fmod_source_sync import _hash, _key, MAX_ENTRIES
from batchweaponiser.fmod.fmod_source_sync_authorization import _digest, _relative

_GUID = re.compile(r"\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}")


class ConsumerInspectionError(ValueError):
    def __init__(self, message, evidence):
        super().__init__(message)
        self.details={"stage":"audio_consumer_inspection","error":message,
                      "evidence":deepcopy(evidence),"writes_may_have_applied":False}


def _guid(value):
    if type(value) is not str or not _GUID.fullmatch(value):
        raise ValueError("consumer identity must be a canonical GUID")
    return value


def _path(value):
    if type(value) is not str or not value or len(value)>32768 or "\0" in value:
        raise ValueError("consumer path is missing or invalid")
    return value


def _physical(root, relative, absolute):
    """Compare both documented asset getters; no filesystem IO or alias resolving."""
    root, absolute = _path(root), _path(absolute)
    module = ntpath if ntpath.splitdrive(root)[0] else posixpath
    if not module.isabs(root) or not module.isabs(absolute):
        raise ValueError("consumer asset paths must be absolute")
    if module.normcase(module.normpath(module.join(root,relative))) != module.normcase(module.normpath(absolute)):
        raise ValueError("relative/absolute AudioFile getters disagree with Assets root")


def normalize_audio_consumers(payload, *, reader_sha256, assets_root):
    """Validate complete typed census; malformed evidence returns no digest."""
    # Studio uses forward slashes while Windows Path renders backslashes.
    # Canonicalize only separator spelling, never case, '..', aliases or symlinks.
    # A POSIX backslash can be a literal filename character and must be preserved.
    if type(assets_root) is str and ntpath.splitdrive(assets_root)[0]:
        assets_root = assets_root.replace('\\', '/')
    result = deepcopy(payload) if type(payload) is dict else {}
    problems = result.get("problems")
    if type(problems) is not list or any(type(p) is not str for p in problems):
        problems = ["consumer problems array missing or invalid"]
    else:
        problems = list(problems)
    result.update(consumer_sha256=None, single_sound_consumers_complete=False,
                  event_dependencies_complete=False, bank_membership_complete=False,
                  all_studio_consumers_verified=False,
                  external_consumers_verified=False, executable=False,
                  reader_sha256=reader_sha256, assets_root=assets_root)
    try:
        if type(result.get("schema")) is not int or result["schema"] not in {1,2} or not _digest(reader_sha256):
            raise ValueError("invalid consumer schema/reader identity")
        _guid(result.get("workspace_id")); _path(result.get("project_path")); _path(assets_root)
        if type(result.get("truncated")) is not bool or result["truncated"]:
            raise ValueError("consumer completeness unknown or truncated")
        maps = {}
        shapes = {"audio_files":{"id","path","asset_path","absolute_path","sound_ids"},
                  "sounds":{"id","audio_file_id"}, "events":{"id","path","sound_ids"}}
        if result["schema"]==2:
            shapes["events"] |= {"entity","bank_ids","reference_ids","command_reference_ids","instrument_ids"}
        total = 0; memberships = 0
        for name, shape in shapes.items():
            rows=result.get(name)
            if type(rows) is not list or len(rows)>20000:
                raise ValueError("consumer census must contain bounded arrays")
            total+=len(rows); byid={}; paths=set()
            for row in rows:
                if type(row) is not dict or set(row)!=shape:
                    raise ValueError("invalid consumer row shape")
                identifier=_guid(row["id"])
                if identifier in byid or any(identifier in m for m in maps.values()):
                    raise ValueError("duplicate consumer GUID")
                byid[identifier]=row
                if "path" in row:
                    path=_path(row["path"])
                    prefix="asset:/" if name=="audio_files" else "snapshot:/" if row.get("entity")=="Snapshot" else "event:/"
                    if not path.startswith(prefix) or _key(path) in paths:
                        raise ValueError("ambiguous or mistyped consumer path")
                    _relative(path[len(prefix):]); paths.add(_key(path))
                for field in ("sound_ids","bank_ids","reference_ids","command_reference_ids","instrument_ids"):
                    if field not in row: continue
                    ids=row[field]
                    if type(ids) is not list or len(ids)>20000:
                        raise ValueError("consumer membership must be bounded")
                    memberships+=len(ids)
                    if memberships>640000: raise ValueError("consumer membership budget exceeded")
                    for i in ids: _guid(i)
                    if len(set(ids))!=len(ids): raise ValueError("duplicate consumer membership")
                    ids.sort()
                if name=="audio_files":
                    relative=_relative(_path(row["asset_path"]).replace("\\","/"))
                    row["asset_path"]=relative
                    _physical(assets_root,relative,row["absolute_path"])
            maps[name]=byid
            rows.sort(key=lambda row:row["id"])
        if total>20000: raise ValueError("total consumer nodes exceed limit")
        audio,sounds,events=(maps[n] for n in ("audio_files","sounds","events"))
        expected={a:[] for a in audio}; contexts={s:[] for s in sounds}
        for sound in sounds.values():
            ref=sound["audio_file_id"]
            if ref is not None:
                _guid(ref)
                if ref not in audio: raise ValueError("sound references AudioFile absent from census")
                expected[ref].append(sound["id"])
        for item in audio.values():
            if item["sound_ids"]!=sorted(expected[item["id"]]):
                raise ValueError("AudioFile.sounds and SingleSound.audioFile disagree")
        for event in events.values():
            for sid in event["sound_ids"]:
                if sid not in sounds: raise ValueError("Event context contains unknown sound")
                contexts[sid].append(event["id"])
        for sid,sound in sounds.items():
            if sound["audio_file_id"] is not None and not contexts[sid]:
                raise ValueError("referencing sound has no verified Event search context")
        result["event_contexts"]={s:sorted(v) for s,v in sorted(contexts.items())}
        if result["schema"]==2:
            from batchweaponiser.fmod.fmod_event_dependencies import validate_event_dependencies
            validate_event_dependencies(result)
    except (ValueError,TypeError,KeyError,AttributeError) as exc:
        problems.append(str(exc))
    result["problems"]=sorted(set(problems))
    if not problems:
        result["single_sound_consumers_complete"]=True
        fields=["schema","project_path","workspace_id","reader_sha256","assets_root","audio_files","sounds","events","event_contexts"]
        if result["schema"]==2:
            result["event_dependencies_complete"]=True; result["bank_membership_complete"]=True
            fields += ["event_instruments","banks","instrument_event_contexts","event_dependency_edges"]
        result["consumer_sha256"]=_hash({k:result[k] for k in fields})
    return result


def inspect_sync_consumer_impact(adapter, preview, *, authorization_scope=None, include_event_dependencies=False):
    """Read fresh direct consumers for an internally verified source-sync preview.

    This is not exposed to model-supplied preview JSON and does not replace the
    mandatory full external/import evidence reader in the write lifecycle.
    """
    if (preview.get("complete") is not True or preview.get("truncated") is not False
            or preview.get("problems") or not _digest(preview.get("preview_sha256"))):
        raise ValueError("consumer impact needs a complete internal sync preview")
    if type(include_event_dependencies) is not bool:
        raise ValueError("include_event_dependencies must be a boolean")
    observed=(adapter.inspect_audio_consumers(include_event_dependencies=True) if include_event_dependencies
              else adapter.inspect_audio_consumers())
    evidence=normalize_audio_consumers(observed,reader_sha256=observed.get("reader_sha256"),
                                       assets_root=preview["destination"]["root"])
    identity=preview["project_identity"]
    if (not evidence["single_sound_consumers_complete"] or observed.get("consumer_sha256")!=evidence["consumer_sha256"]
            or evidence.get("schema") != (2 if include_event_dependencies else 1)
            or (include_event_dependencies and not evidence["event_dependencies_complete"])
            or evidence["project_path"]!=identity["project_path"] or evidence["workspace_id"]!=identity["workspace_id"]):
        raise ConsumerInspectionError("consumer evidence is incomplete, changed or from another project", evidence)
    files=preview["files"]
    if type(files) is not list or len(files)>MAX_ENTRIES: raise ValueError("invalid sync file list")
    audio=evidence["audio_files"]; effects=[]; seen=set()
    for file in files:
        if file["action"] not in {"create","replace"}: continue
        relative=_relative(file["destination_relative"])
        if _key(relative) in seen: raise ValueError("duplicate sync consumer destination")
        seen.add(_key(relative))
        aliases=[a for a in audio if _key(a["asset_path"])==_key(relative)]
        if file["action"]=="create" and aliases:
            raise ValueError("create destination already has Studio AudioFile metadata")
        for asset in aliases:
            for sid in asset["sound_ids"]:
                effects.append({"destination_relative":relative,"audio_file_id":asset["id"],
                    "sound_id":sid,"event_context_ids":evidence["event_contexts"][sid]})
    effects.sort(key=lambda x:(x["destination_relative"],x["audio_file_id"],x["sound_id"]))
    if include_event_dependencies:
        from batchweaponiser.fmod.fmod_event_dependencies import annotate_affected_dependencies
        try: annotate_affected_dependencies(effects,evidence)
        except ValueError as exc: raise ConsumerInspectionError(str(exc),evidence) from exc
    binding={"schema":2 if include_event_dependencies else 1,"project_path":identity["project_path"],"workspace_id":identity["workspace_id"],
             "preview_sha256":preview["preview_sha256"],"consumer_sha256":evidence["consumer_sha256"]}
    authorized=False
    if authorization_scope is not None:
        scope=deepcopy(authorization_scope)
        if type(scope) is not dict or set(scope)!=set(binding)|{"affected_consumers","deletions"}:
            raise ValueError("consumer authorization requires exact independent scope fields")
        if type(scope["schema"]) is not int or any(scope[k]!=v for k,v in binding.items()):
            raise ValueError("stale consumer authorization binding")
        if type(scope["deletions"]) is not list or scope["deletions"]:
            raise ValueError("consumer authorization cannot grant deletion")
        # Exact normalized list; never expand a parent/Event or infer a grant.
        if type(scope["affected_consumers"]) is not list or scope["affected_consumers"]!=effects:
            raise ValueError("consumer authorization must cover every exact affected sound and Event context")
        authorized=True
    return {**binding,"affected_consumers":effects,"evidence":evidence,
            "event_dependencies_complete":include_event_dependencies and evidence["event_dependencies_complete"],
            "bank_membership_complete":include_event_dependencies and evidence["bank_membership_complete"],
            "bank_build_impact_verified":False,
            "authorization_verified":authorized,"authorization_sha256":_hash(authorization_scope) if authorized else None,
            "all_studio_consumers_verified":False,"external_consumers_verified":False,
            "import_metadata_verified":False,"executable":False}
