"""Bounded this-plan FMOD Studio import, consumer/Bank, refresh and recovery.

This module hooks the live-proved official Studio chain into a product prepare /
execute / recovery wrap. It reuses existing SourceSync filesystem byte helpers
for actual snapshot copy and hash verification; it does not replace or duplicate
the public filesystem copy/restore MCP tools.

The official calls are:
- studio.project.importAudioFile(filePath)
- public this-plan Event + add_single_instrument consumer
- studio.project.create("Bank") then Event.relationships.banks.add(Bank)
- AudioFile.refreshAudio() after a prepared byte replace
- studio.project.deleteObject plus fixture unlink / byte restore

Packaged createBank remains refused in scoped plans; this wrap does not use it.
AudioFile.refreshAudio exists on live 2.03.14 as a function, but the published
2.03.14 scripting Asset pages omit it. The UI manual states that altering an
asset file on disk is not undoable; recovery here never claims Studio undo.

Global unknown external consumers stay unverified and must not be promised.
That boundary does not block a this-plan chain whose exact consumer and Bank
membership can be proved. import_refresh_qualified stays False for the general
tree-wide SourceSync path.
"""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import json
import os
import secrets

from batchweaponiser.fmod.fmod_source_sync import _read_file, _root
from batchweaponiser.fmod.fmod_source_sync_backup import _copy_checked, _exclusive_json, _encode


THIS_PLAN_STUDIO_SURFACE = "this_plan_studio_import_refresh_bank"
OFFICIAL_IMPORT_CALL = "studio.project.importAudioFile(filePath)"
OFFICIAL_BANK_CREATE = "studio.project.create(Bank)"
OFFICIAL_BANK_BIND = "Event.relationships.banks.add"
OFFICIAL_REFRESH_CALL = "AudioFile.refreshAudio()"
OFFICIAL_DELETE_CALL = "studio.project.deleteObject"
BUNDLE_PREFIX = "studio-sync-backup-"
JOURNAL_NAME = "journal.json"
SOURCE_BACKUP_DIR = "source"
REPLACEMENT_BACKUP_DIR = "replacement"
TOKEN_NAME = "apply_token.json"
RECOVERY_TOKEN_NAME = "recovery_token.json"
RECEIPT_NAME = "execution_report.json"
MAX_FIXTURE_BYTES = 10 * 1024 * 1024
_HASH = r"[0-9a-f]{64}$"
_BUNDLE = r"studio-sync-backup-[0-9a-f]{48}$"


class StudioSourceSyncRefused(ValueError):
    def __init__(self, message, details=None):
        super().__init__(message)
        self.details = deepcopy(details) if isinstance(details, dict) else {}


def studio_source_sync_flags():
    return {
        "import_refresh_qualified": False,
        "public_apply_supported": False,
        "external_runtime_qualified": False,
        "native_effects_qualified": False,
        "authoring_authorized": False,
        "this_plan_studio_import_refresh_supported": True,
        "all_studio_consumers_verified": False,
        "external_consumers_verified": False,
        "recovery_uses_studio_undo": False,
        "published_scripting_page_omits_refreshAudio": True,
        "ui_refresh_not_undoable": True,
        "recovery_is_byte_snapshot_and_deleteObject": True,
        "packaged_createBank_scoped_plans_refused": True,
        "public_source_sync_surface": THIS_PLAN_STUDIO_SURFACE,
        "official_import_call": OFFICIAL_IMPORT_CALL,
        "official_bank_create": OFFICIAL_BANK_CREATE,
        "official_bank_bind": OFFICIAL_BANK_BIND,
        "official_refresh_call": OFFICIAL_REFRESH_CALL,
        "official_delete_call": OFFICIAL_DELETE_CALL,
    }


def recovery_inventory(*, audio_id=None, event_id=None, bank_id=None):
    """Official deleteObject order for this-plan leftovers; never Studio undo."""
    items = []
    if event_id:
        items.append({"id": event_id, "entity": "Event", "method": OFFICIAL_DELETE_CALL})
    if bank_id:
        items.append({"id": bank_id, "entity": "Bank", "method": OFFICIAL_DELETE_CALL})
    if audio_id:
        items.append({"id": audio_id, "entity": "AudioFile", "method": OFFICIAL_DELETE_CALL})
    if any(item["method"] != OFFICIAL_DELETE_CALL for item in items):
        raise StudioSourceSyncRefused("recovery inventory may only use official deleteObject")
    return items


def validate_this_plan_consumer_census(census, *, sound_id):
    if type(census) is not dict:
        raise StudioSourceSyncRefused("consumer census must be an object")
    if census.get("refreshAudio_type") != "function":
        raise StudioSourceSyncRefused("live AudioFile.refreshAudio is not a function")
    unexpected = list(census.get("unexpected_sounds") or [])
    if unexpected or census.get("sound_member") is not True or census.get("ok") is not True:
        raise StudioSourceSyncRefused(
            "imported AudioFile has unexpected or missing this-plan consumers",
            details={"unexpected_sounds": unexpected, "sound_id": sound_id},
        )
    sounds = [row.get("id") for row in (census.get("sounds") or []) if isinstance(row, dict)]
    if sounds != [sound_id]:
        raise StudioSourceSyncRefused(
            "imported AudioFile consumers are not exactly the this-plan SingleSound",
            details={"sounds": sounds, "sound_id": sound_id},
        )
    return True


def validate_this_plan_bank_membership(receipt, *, bank_id, event_id):
    if type(receipt) is not dict or receipt.get("ok") is not True:
        raise StudioSourceSyncRefused("this-plan Bank create or bind failed", details=receipt if type(receipt) is dict else {})
    bank = receipt.get("bank") or {}
    if bank.get("id") != bank_id or bank.get("entity") != "Bank":
        raise StudioSourceSyncRefused("Bank receipt does not match this-plan Bank id")
    banks = [row.get("id") for row in (receipt.get("event_banks") or []) if isinstance(row, dict)]
    unexpected = list(receipt.get("unexpected_banks") or [])
    if unexpected or receipt.get("member") is not True or banks != [bank_id]:
        raise StudioSourceSyncRefused(
            "Event.banks is not exactly the this-plan Bank",
            details={"event_id": event_id, "banks": banks, "unexpected_banks": unexpected},
        )
    if receipt.get("official_create") != OFFICIAL_BANK_CREATE:
        raise StudioSourceSyncRefused("Bank was not created by the official project.create path")
    return True


def validate_refresh_prerequisites(*, snapshot_sha256, current_sha256, replacement_sha256, refresh_audio_type):
    _require_hash(snapshot_sha256, "snapshot_sha256")
    _require_hash(current_sha256, "current_sha256")
    _require_hash(replacement_sha256, "replacement_sha256")
    if current_sha256 != snapshot_sha256:
        raise StudioSourceSyncRefused("asset bytes differ from the prepared source snapshot; refresh is refused")
    if replacement_sha256 == snapshot_sha256:
        raise StudioSourceSyncRefused("replacement snapshot is identical to the source; refresh is not a no-op")
    if refresh_audio_type != "function":
        raise StudioSourceSyncRefused("refreshAudio is not a live function; refresh is refused")
    return True


def refuse_unknown_external_consumer_claim(flags=None):
    data = studio_source_sync_flags() if flags is None else dict(flags)
    if data.get("all_studio_consumers_verified") is True or data.get("external_consumers_verified") is True:
        raise StudioSourceSyncRefused("unknown external consumers cannot be claimed verified")
    if data.get("import_refresh_qualified") is True:
        raise StudioSourceSyncRefused("tree-wide import_refresh_qualified stays closed")
    if data.get("recovery_uses_studio_undo") is True:
        raise StudioSourceSyncRefused("recovery must not claim Studio undo")
    return data


def _require_text(value, name):
    if type(value) is not str or not value:
        raise StudioSourceSyncRefused(name + " must be a non-empty string")
    return value


def _require_hash(value, name):
    import re
    if type(value) is not str or re.fullmatch(_HASH, value) is None:
        raise StudioSourceSyncRefused("exact lowercase " + name + " is required")
    return value


def _observe(path, *, expected_sha256=None):
    observed = _read_file(Path(path), {"bytes": MAX_FIXTURE_BYTES})
    if expected_sha256 is not None and observed["sha256"] != _require_hash(expected_sha256, "expected_sha256"):
        raise StudioSourceSyncRefused("file hash differs from the prepared sha256: " + str(path))
    return observed


def _wav_name(path, name):
    source = Path(_require_text(path, name))
    if not source.is_absolute() or not source.is_file():
        raise StudioSourceSyncRefused(name + " must be an existing absolute file")
    if source.suffix.lower() != ".wav":
        raise StudioSourceSyncRefused(name + " must be a .wav file")
    return source


def _new_bundle(parent):
    import re
    root = _root(str(parent))
    directory = root / (BUNDLE_PREFIX + secrets.token_hex(24))
    if re.fullmatch(_BUNDLE, directory.name) is None:
        raise StudioSourceSyncRefused("studio source-sync bundle name is invalid")
    directory.mkdir(exist_ok=False)
    return directory


def prepare_this_plan_studio_source_sync(
    *,
    confirm_project_path,
    source_file,
    replacement_file,
    expected_source_sha256,
    expected_replacement_sha256,
    state_directory,
    project_key,
    asset_root=None,
):
    """Copy fixture bytes into a tool-owned bundle. Performs no project writes."""
    confirm = _require_text(confirm_project_path, "confirm_project_path")
    project = Path(confirm)
    if project.suffix.lower() != ".fspro" or not project.is_file():
        raise StudioSourceSyncRefused("confirm_project_path must be an existing .fspro file")
    source = _wav_name(source_file, "source_file")
    replacement = _wav_name(replacement_file, "replacement_file")
    source_obs = _observe(source, expected_sha256=expected_source_sha256)
    replacement_obs = _observe(replacement, expected_sha256=expected_replacement_sha256)
    if source_obs["sha256"] == replacement_obs["sha256"]:
        raise StudioSourceSyncRefused("replacement fixture must differ from the source fixture")
    assets = Path(asset_root) if asset_root is not None else project.parent / "Assets"
    expected_asset_name = source.name
    destination = assets / expected_asset_name
    if destination.exists():
        raise StudioSourceSyncRefused("imported asset name already exists in the project Assets folder")
    parent = _root(str(state_directory))
    if parent == project.parent or parent == assets or assets in parent.parents or parent in assets.parents or project.parent in parent.parents:
        raise StudioSourceSyncRefused("studio source-sync state must be disjoint from the project and Assets trees")
    directory = _new_bundle(parent)
    source_dir = directory / SOURCE_BACKUP_DIR
    replacement_dir = directory / REPLACEMENT_BACKUP_DIR
    source_dir.mkdir(exist_ok=False)
    replacement_dir.mkdir(exist_ok=False)
    source_backup = source_dir / expected_asset_name
    replacement_backup = replacement_dir / expected_asset_name
    source_copy = _copy_checked(source, source_backup, source_obs)
    replacement_copy = _copy_checked(replacement, replacement_backup, replacement_obs)
    journal = {
        "schema": 1,
        "kind": THIS_PLAN_STUDIO_SURFACE,
        "confirm_project_path": confirm,
        "project_key": _require_text(project_key, "project_key"),
        "expected_asset_name": expected_asset_name,
        "source": {"path": str(source), "backup": SOURCE_BACKUP_DIR + "/" + expected_asset_name, **source_copy},
        "replacement": {"path": str(replacement), "backup": REPLACEMENT_BACKUP_DIR + "/" + expected_asset_name, **replacement_copy},
        "flags": studio_source_sync_flags(),
        "project_writes_performed": False,
    }
    refuse_unknown_external_consumer_claim(journal["flags"])
    journal_sha256 = _exclusive_json(directory / JOURNAL_NAME, journal)
    return {
        "ok": True,
        "phase": "prepared",
        "directory": str(directory),
        "journal_sha256": journal_sha256,
        "confirm_project_path": confirm,
        "expected_asset_name": expected_asset_name,
        "source_sha256": source_copy["sha256"],
        "replacement_sha256": replacement_copy["sha256"],
        "project_writes_performed": False,
        "token_issued": False,
        "executable": False,
        **studio_source_sync_flags(),
    }


def verify_this_plan_studio_bundle(directory, expected_journal_sha256, *, confirm_project_path=None, project_key=None):
    import re
    root = _root(_require_text(directory, "directory"))
    if re.fullmatch(_BUNDLE, root.name) is None:
        raise StudioSourceSyncRefused("directory must be a tool-owned this-plan studio bundle")
    journal_sha256 = _require_hash(expected_journal_sha256, "journal_sha256")
    raw = (root / JOURNAL_NAME).read_bytes()
    if sha256(raw).hexdigest() != journal_sha256:
        raise StudioSourceSyncRefused("studio bundle journal hash differs from the owning receipt")
    journal = json.loads(raw.decode("ascii"))
    if type(journal) is not dict or journal.get("schema") != 1 or journal.get("kind") != THIS_PLAN_STUDIO_SURFACE:
        raise StudioSourceSyncRefused("invalid this-plan studio source-sync journal")
    if confirm_project_path is not None and journal.get("confirm_project_path") != confirm_project_path:
        raise StudioSourceSyncRefused("prepared bundle identity differs from the reviewed live project")
    if project_key is not None and journal.get("project_key") != project_key:
        raise StudioSourceSyncRefused("prepared bundle project key differs from the reviewed live project")
    refuse_unknown_external_consumer_claim(journal.get("flags"))
    source_obs = _observe(root / journal["source"]["backup"], expected_sha256=journal["source"]["sha256"])
    replacement_obs = _observe(root / journal["replacement"]["backup"], expected_sha256=journal["replacement"]["sha256"])
    if source_obs["sha256"] == replacement_obs["sha256"]:
        raise StudioSourceSyncRefused("prepared source and replacement snapshots are identical")
    return {"directory": str(root), "journal_sha256": journal_sha256, "journal": journal}


def mint_bundle_token(directory, *, name=TOKEN_NAME):
    root = _root(str(directory))
    token = secrets.token_hex(32)
    payload = {"token": token, "spent": False}
    sha = _exclusive_json(root / name, payload)
    return {"token": token, "token_sha256": sha}


def spend_bundle_token(directory, token, *, name=TOKEN_NAME):
    root = _root(str(directory))
    path = root / name
    if not path.is_file():
        used = path.with_name(path.name + ".used")
        spent = path.with_name(path.stem + ".spent.json")
        if used.is_file() or spent.is_file():
            raise StudioSourceSyncRefused("studio source-sync token is missing, spent, or does not match")
        raise StudioSourceSyncRefused("studio source-sync token has not been minted")
    payload = json.loads(path.read_text(encoding="ascii"))
    if type(payload) is not dict or payload.get("spent") is True or payload.get("token") != token:
        raise StudioSourceSyncRefused("studio source-sync token is missing, spent, or does not match")
    spent = path.with_name(path.stem + ".spent.json")
    marker = _exclusive_json(spent, {"token_sha256": sha256(token.encode("ascii")).hexdigest(), "spent": True})
    os.replace(path, path.with_name(path.name + ".used"))
    return {"spent": True, "marker_sha256": marker}


def replace_asset_from_snapshot(asset_path, snapshot_path, *, expected_current_sha256, expected_next_sha256):
    asset = Path(asset_path)
    snapshot = Path(snapshot_path)
    current = _observe(asset, expected_sha256=expected_current_sha256)
    snapshot_obs = _observe(snapshot, expected_sha256=expected_next_sha256)
    validate_refresh_prerequisites(
        snapshot_sha256=current["sha256"],
        current_sha256=current["sha256"],
        replacement_sha256=snapshot_obs["sha256"],
        refresh_audio_type="function",
    )
    tmp = asset.with_name(asset.name + ".studio-refresh-tmp")
    if tmp.exists():
        raise StudioSourceSyncRefused("refresh temp file already exists")
    data = snapshot.read_bytes()
    if sha256(data).hexdigest() != expected_next_sha256:
        raise StudioSourceSyncRefused("replacement snapshot changed while reading")
    with tmp.open("xb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    if sha256(tmp.read_bytes()).hexdigest() != expected_next_sha256:
        tmp.unlink()
        raise StudioSourceSyncRefused("refresh temp file readback failed")
    os.replace(tmp, asset)
    mid = _observe(asset, expected_sha256=expected_next_sha256)
    return mid


def restore_asset_from_snapshot(asset_path, snapshot_path, *, expected_sha256):
    """Restore prepared source bytes after a failed refresh; not Studio undo."""
    asset = Path(asset_path)
    if not asset.exists():
        return {"restored": False, "reason": "asset missing"}
    try:
        current = _observe(asset)
        if current["sha256"] == expected_sha256:
            return {"restored": False, "already_source_snapshot": True, "sha256": current["sha256"]}
        mid = replace_asset_from_snapshot(
            asset, snapshot_path,
            expected_current_sha256=current["sha256"],
            expected_next_sha256=expected_sha256,
        )
        return {"restored": True, "sha256": mid["sha256"], "method": "byte_snapshot_restore"}
    except Exception as exc:
        raise StudioSourceSyncRefused("byte snapshot restore failed: " + str(exc)) from exc


def metadata_attribution(project_root, audio_id):
    root = Path(project_root)
    guid = _require_text(audio_id, "audio_id")
    unsaved = root / ".unsaved" / "Metadata" / "AudioFile" / (guid + ".xml")
    disk = root / "Metadata" / "AudioFile" / (guid + ".xml")
    return {
        "audio_id": guid,
        "unsaved_xml_exists": unsaved.exists(),
        "disk_xml_exists": disk.exists(),
        "unsaved_xml": str(unsaved) if unsaved.exists() else None,
        "disk_xml": str(disk) if disk.exists() else None,
    }


def official_import_script(source_file):
    return (
        "if(typeof studio.project.importAudioFile!=='function') throw new Error('IMPORTAUDIOFILE_NOT_A_FUNCTION');"
        "var ret=studio.project.importAudioFile(expected.source_file);"
        "if(!ret||!ret.id) return JSON.stringify({ok:false,error:'import returned no object'});"
        "var created={id:String(ret.id),entity:String(ret.entity||''),isValid:!!ret.isValid};"
        "if(created.entity!=='AudioFile'||created.isValid!==true) return JSON.stringify({ok:false,error:'UNEXPECTED_ENTITY',created:created});"
        "var assetPath=null, absPath=null;"
        "try{assetPath=ret.getAssetPath();}catch(e1){assetPath='error:'+String(e1);}"
        "try{absPath=ret.getAbsoluteAssetPath();}catch(e2){absPath='error:'+String(e2);}"
        "return JSON.stringify({ok:true,created:created,assetPath:assetPath,absolutePath:absPath,"
        "official_call:'studio.project.importAudioFile(filePath)',refreshAudio_type:typeof ret.refreshAudio});"
    )


def official_census_script():
    return (
        "var af=studio.project.lookup(expected.audio_id);"
        "var ev=studio.project.lookup(expected.event_id);"
        "if(!af||!af.isValid||!ev||!ev.isValid) throw new Error('LOOKUP_MISSING');"
        "var sounds=[]; if(af.relationships&&af.relationships.sounds){var ds=af.relationships.sounds.destinations||[];"
        "for(var i=0;i<ds.length;i++){if(ds[i]&&ds[i].id) sounds.push({id:String(ds[i].id),entity:String(ds[i].entity||'')});}}"
        "var evBanks=[]; var banksCard=null; var banksAdd=null;"
        "if(ev.relationships&&ev.relationships.banks){var rel=ev.relationships.banks; banksCard=rel.cardinality||null; banksAdd=typeof rel.add;"
        "var db=rel.destinations||[]; for(var j=0;j<db.length;j++){if(db[j]&&db[j].id) evBanks.push({id:String(db[j].id),entity:String(db[j].entity||'')});}}"
        "var soundMember=false, unexpectedSounds=[];"
        "for(var s=0;s<sounds.length;s++){if(sounds[s].id===expected.sound_id) soundMember=true; else unexpectedSounds.push(sounds[s]);}"
        "return JSON.stringify({ok:soundMember===true&&unexpectedSounds.length===0,"
        "sounds:sounds,event_banks:evBanks,banks_cardinality:banksCard,banks_add_type:banksAdd,"
        "sound_member:soundMember,unexpected_sounds:unexpectedSounds,"
        "refreshAudio_type:typeof af.refreshAudio,assetPath:af.getAssetPath(),absolutePath:af.getAbsoluteAssetPath(),"
        "project_create_type:typeof studio.project.create});"
    )


def official_bank_script():
    return (
        "var ev=studio.project.lookup(expected.event_id);"
        "if(!ev||!ev.isValid||String(ev.entity)!=='Event') throw new Error('EVENT_MISSING');"
        "var created=null, error=null;"
        "try{created=studio.project.create('Bank');}catch(e){error='create:'+String(e);}"
        "if(error) return JSON.stringify({attempted:true,ok:false,error:error});"
        "if(!created||!created.id) return JSON.stringify({attempted:true,ok:false,error:'create returned no object'});"
        "var bank={id:String(created.id),entity:String(created.entity||''),isValid:!!created.isValid};"
        "var path=null; try{if(typeof created.getPath==='function') path=created.getPath();}catch(e2){path='error:'+String(e2);}"
        "var parent=null; if(created.relationships&&created.relationships.folder&&created.relationships.folder.destinations&&created.relationships.folder.destinations[0]){var p=created.relationships.folder.destinations[0]; parent={id:String(p.id||''),entity:String(p.entity||'')};}"
        "if(bank.entity!=='Bank'||bank.isValid!==true){"
        "  try{studio.project.deleteObject(created);}catch(e3){}"
        "  return JSON.stringify({attempted:true,ok:false,error:'UNEXPECTED_BANK_ENTITY',bank:bank,path:path,parent:parent,deleted_unexpected:true});"
        "}"
        "var bindError=null, bound=false;"
        "if(ev.relationships&&ev.relationships.banks&&typeof ev.relationships.banks.add==='function'){"
        "  try{ev.relationships.banks.add(created); bound=true;}catch(e4){bindError=String(e4);}"
        "} else {bindError='Event.relationships.banks.add is not a function';}"
        "var evBanks=[]; if(ev.relationships&&ev.relationships.banks){var db=ev.relationships.banks.destinations||[];"
        "for(var j=0;j<db.length;j++){if(db[j]&&db[j].id) evBanks.push({id:String(db[j].id),entity:String(db[j].entity||'')});}}"
        "var member=false, unexpected=[];"
        "for(var b=0;b<evBanks.length;b++){if(evBanks[b].id===bank.id) member=true; else unexpected.push(evBanks[b]);}"
        "return JSON.stringify({attempted:true,ok:bound===true&&member===true&&unexpected.length===0&&bindError===null,"
        "official_create:'studio.project.create(Bank)',bank:bank,path:path,parent:parent,bound:bound,member:member,"
        "bind_error:bindError,event_banks:evBanks,unexpected_banks:unexpected});"
    )


def official_refresh_script():
    return (
        "var af=studio.project.lookup(expected.audio_id);"
        "if(!af||!af.isValid||String(af.entity)!=='AudioFile') throw new Error('AUDIO_MISSING');"
        "if(typeof af.refreshAudio!=='function') throw new Error('REFRESHAUDIO_NOT_A_FUNCTION');"
        "af.refreshAudio();"
        "return JSON.stringify({ok:true,official_call:'AudioFile.refreshAudio()',"
        "assetPath:af.getAssetPath(),absolutePath:af.getAbsoluteAssetPath(),isValid:!!af.isValid});"
    )


def official_delete_script():
    return (
        "var o=studio.project.lookup(expected.oid);"
        "if(!o) return JSON.stringify({deleted:false,found:false,method:'studio.project.deleteObject'});"
        "if(!o.isValid) return JSON.stringify({deleted:false,found:true,already_invalid:true,isValid:false,entity:String(o.entity||''),method:'studio.project.deleteObject'});"
        "if(String(o.entity)!==expected.entity) throw new Error('DELETE_ENTITY_MISMATCH');"
        "var ok=studio.project.deleteObject(o);"
        "var after=studio.project.lookup(expected.oid);"
        "var valid=false;try{valid=!!(after&&after.isValid);}catch(e){valid=false;}"
        "return JSON.stringify({deleted:!!ok,found:!!after,isValid:valid,method:'studio.project.deleteObject'});"
    )
