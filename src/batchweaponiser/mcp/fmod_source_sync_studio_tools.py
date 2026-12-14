"""Public prepare/execute/recovery wrap for the this-plan Studio SourceSync chain.

Reuses the existing tool-owned SourceSync state parent and filesystem byte
helpers. This is not a second filesystem copy/restore entry; the public
filesystem tools stay closed for import/refresh. Recovery uses official
deleteObject plus snapshot restore or fixture unlink, never Studio undo.
"""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import json
import secrets

from batchweaponiser.fmod.fmod_automation_factories import (
    _evaluate_official,
    _expected_identity,
    _identity_preamble,
    _lookup_object,
)
from batchweaponiser.fmod.fmod_authorization import validate_authorization_scope
from batchweaponiser.fmod.fmod_plan import make_fmod_plan
from batchweaponiser.fmod.fmod_source_sync_backup import _exclusive_json
from batchweaponiser.fmod.fmod_source_sync_studio import (
    JOURNAL_NAME,
    RECEIPT_NAME,
    RECOVERY_TOKEN_NAME,
    TOKEN_NAME,
    StudioSourceSyncRefused,
    metadata_attribution,
    mint_bundle_token,
    official_bank_script,
    official_census_script,
    official_delete_script,
    official_import_script,
    official_refresh_script,
    prepare_this_plan_studio_source_sync,
    recovery_inventory,
    refuse_unknown_external_consumer_claim,
    replace_asset_from_snapshot,
    restore_asset_from_snapshot,
    spend_bundle_token,
    studio_source_sync_flags,
    validate_refresh_prerequisites,
    validate_this_plan_bank_membership,
    validate_this_plan_consumer_census,
    verify_this_plan_studio_bundle,
)
from batchweaponiser.mcp.fmod_apply_tools import run_fmod_apply
from batchweaponiser.mcp.fmod_source_sync_tools import _live_identity, _require_bool, _require_hash, _require_text, _state_parent


class PublicStudioSourceSyncRefused(StudioSourceSyncRefused):
    pass


def _flags(payload):
    data = deepcopy(payload)
    data.update(studio_source_sync_flags())
    refuse_unknown_external_consumer_claim(data)
    return data


def _identity(adapter, confirm_project_path):
    info = _live_identity(adapter, confirm_project_path)
    live = _evaluate_official(
        adapter,
        "(function(){var w=studio.project.workspace;return JSON.stringify({project_file:String(studio.project.filePath||''),workspace_id:w?String(w.id||''):''});})()",
        kind="read",
    )
    return info, _expected_identity(live)


def _official(adapter, identity, extra, body, *, kind):
    expected = dict(identity)
    expected.update(extra)
    return _evaluate_official(
        adapter,
        "(function(){" + _identity_preamble(expected) + body + "})()",
        kind=kind,
    )


def prepare_public_studio_source_sync(
    adapter,
    *,
    source_file,
    replacement_file,
    expected_source_sha256,
    expected_replacement_sha256,
    confirm_project_path,
):
    info = _live_identity(adapter, confirm_project_path)
    parent = _state_parent(info.project_key, create=True)
    prepared = prepare_this_plan_studio_source_sync(
        confirm_project_path=info.project_path,
        source_file=source_file,
        replacement_file=replacement_file,
        expected_source_sha256=expected_source_sha256,
        expected_replacement_sha256=expected_replacement_sha256,
        state_directory=str(parent),
        project_key=info.project_key,
    )
    return _flags(prepared)


def preview_or_apply_public_studio_source_sync(
    adapter,
    *,
    directory,
    journal_sha256,
    confirm_project_path,
    dry_run=True,
    ack_no_transaction=False,
    ack_touches_disk=False,
    ack_metadata_changes=False,
    ack_persist_unsaved_changes=False,
    token=None,
    event_name=None,
):
    info, identity = _identity(adapter, confirm_project_path)
    bundle = verify_this_plan_studio_bundle(
        directory, journal_sha256,
        confirm_project_path=info.project_path,
        project_key=info.project_key,
    )
    journal = bundle["journal"]
    dry_run = _require_bool(dry_run, "dry_run")
    if dry_run:
        minted = mint_bundle_token(bundle["directory"], name=TOKEN_NAME)
        return _flags({
            "ok": True,
            "phase": "dry_run",
            "directory": bundle["directory"],
            "journal_sha256": bundle["journal_sha256"],
            "confirm_project_path": info.project_path,
            "confirmation": {"token": minted["token"]},
            "expected_asset_name": journal["expected_asset_name"],
            "project_writes_performed": False,
            "token_issued": True,
            "executable": True,
        })
    if ack_no_transaction is not True or ack_touches_disk is not True or ack_metadata_changes is not True or ack_persist_unsaved_changes is not True:
        raise PublicStudioSourceSyncRefused("apply requires current acknowledgements, including persist after official import")
    if type(token) is not str or not token:
        raise PublicStudioSourceSyncRefused("apply requires the minted one-time token")
    spend_bundle_token(bundle["directory"], token, name=TOKEN_NAME)
    return _execute_this_plan_studio_chain(
        adapter, identity=identity, info=info, bundle=bundle, event_name=event_name,
    )


def prepare_public_studio_source_sync_recovery(
    adapter, *, directory, journal_sha256, execution_report_sha256, confirm_project_path,
):
    info = _live_identity(adapter, confirm_project_path)
    bundle = verify_this_plan_studio_bundle(
        directory, journal_sha256,
        confirm_project_path=info.project_path,
        project_key=info.project_key,
    )
    report = _read_execution_report(bundle["directory"], execution_report_sha256)
    inventory = recovery_inventory(
        audio_id=(report.get("import") or {}).get("audio_id"),
        event_id=(report.get("host") or {}).get("event_id"),
        bank_id=(report.get("bank") or {}).get("bank_id"),
    )
    minted = mint_bundle_token(bundle["directory"], name=RECOVERY_TOKEN_NAME)
    return _flags({
        "ok": True,
        "phase": "recovery_prepared",
        "directory": bundle["directory"],
        "journal_sha256": journal_sha256,
        "execution_report_sha256": execution_report_sha256,
        "inventory": inventory,
        "confirmation": {"token": minted["token"]},
        "confirm_project_path": info.project_path,
        "project_writes_performed": False,
        "token_issued": True,
        "recovery_uses_studio_undo": False,
    })


def apply_public_studio_source_sync_recovery(
    adapter,
    *,
    directory,
    journal_sha256,
    execution_report_sha256,
    confirm_project_path,
    dry_run=True,
    ack_no_transaction=False,
    ack_touches_disk=False,
    token=None,
):
    info, identity = _identity(adapter, confirm_project_path)
    bundle = verify_this_plan_studio_bundle(
        directory, journal_sha256,
        confirm_project_path=info.project_path,
        project_key=info.project_key,
    )
    report = _read_execution_report(bundle["directory"], execution_report_sha256)
    inventory = recovery_inventory(
        audio_id=(report.get("import") or {}).get("audio_id"),
        event_id=(report.get("host") or {}).get("event_id"),
        bank_id=(report.get("bank") or {}).get("bank_id"),
    )
    dry_run = _require_bool(dry_run, "dry_run")
    if dry_run:
        return _flags({
            "ok": True,
            "phase": "recovery_dry_run",
            "inventory": inventory,
            "directory": bundle["directory"],
            "project_writes_performed": False,
            "recovery_uses_studio_undo": False,
        })
    if ack_no_transaction is not True or ack_touches_disk is not True:
        raise PublicStudioSourceSyncRefused("recovery apply requires current acknowledgements")
    if type(token) is not str or not token:
        raise PublicStudioSourceSyncRefused("recovery apply requires the minted one-time token")
    spend_bundle_token(bundle["directory"], token, name=RECOVERY_TOKEN_NAME)
    return _recover_this_plan_studio_chain(
        adapter, identity=identity, info=info, bundle=bundle, report=report, inventory=inventory,
    )


def public_studio_source_sync_failure(exc, *, dry_run, stage):
    details = deepcopy(getattr(exc, "details", None)) if isinstance(getattr(exc, "details", None), dict) else {}
    payload = {
        "ok": False,
        "error": {"type": type(exc).__name__, "message": str(exc)},
        "phase": "public_studio_source_sync_" + stage,
        **studio_source_sync_flags(),
    }
    if details:
        payload["details"] = details
    if not isinstance(exc, (StudioSourceSyncRefused, PublicStudioSourceSyncRefused, ValueError)):
        payload.update(state_uncertain=True, writes_may_have_applied=dry_run is not True, retry_safe=False)
    return payload


def _read_execution_report(directory, expected_sha256):
    path = Path(directory) / RECEIPT_NAME
    raw = path.read_bytes()
    from hashlib import sha256
    if sha256(raw).hexdigest() != _require_hash(expected_sha256, "execution_report_sha256"):
        raise PublicStudioSourceSyncRefused("execution report hash differs from the owning receipt")
    report = json.loads(raw.decode("ascii"))
    if type(report) is not dict or report.get("surface") != "this_plan_studio_import_refresh_bank":
        raise PublicStudioSourceSyncRefused("invalid this-plan studio execution report")
    return report


def _write_execution_report(directory, report):
    path = Path(directory) / RECEIPT_NAME
    if path.exists():
        raise PublicStudioSourceSyncRefused("execution report already exists")
    payload = dict(report)
    payload["surface"] = "this_plan_studio_import_refresh_bank"
    return _exclusive_json(path, payload), payload


def _execute_this_plan_studio_chain(adapter, *, identity, info, bundle, event_name):
    journal = bundle["journal"]
    root = Path(bundle["directory"])
    source_backup = root / journal["source"]["backup"]
    replacement_backup = root / journal["replacement"]["backup"]
    report = {"ok": False, "surface": "this_plan_studio_import_refresh_bank", "recovery_uses_studio_undo": False}
    audio_id = event_id = bank_id = sound_id = None
    asset_path = None
    try:
        imported = _official(
            adapter, identity,
            {"source_file": Path(source_backup).as_posix()},
            official_import_script(str(source_backup)),
            kind="write",
        )
        report["import"] = imported
        if imported.get("ok") is not True or (imported.get("created") or {}).get("entity") != "AudioFile":
            raise PublicStudioSourceSyncRefused("official importAudioFile failed", details=imported)
        if imported.get("official_call") != "studio.project.importAudioFile(filePath)":
            raise PublicStudioSourceSyncRefused("import did not use the official importAudioFile call")
        audio_id = imported["created"]["id"]
        report["import"]["audio_id"] = audio_id
        asset_name = Path(str(imported.get("assetPath") or "")).name
        if asset_name != journal["expected_asset_name"]:
            raise PublicStudioSourceSyncRefused("imported asset name differs from the prepared fixture name")
        asset_path = Path(str(imported.get("absolutePath") or ""))
        if not asset_path.is_file() or asset_path.name != journal["expected_asset_name"]:
            raise PublicStudioSourceSyncRefused("imported absolute asset path is not the controlled fixture")

        # Public run_fmod_apply refuses a dirty field. Official import already
        # dirtied Metadata, so persist that import with the independent Save
        # tool before creating the this-plan consumer. This is not Studio undo.
        from batchweaponiser.mcp.fmod_save_tools import run_fmod_save
        preview_save = run_fmod_save(adapter, confirm_project_path=info.project_path, dry_run=True, ack_persist_unsaved_changes=True)
        save_token = (preview_save.get("confirmation") or {}).get("token")
        if not save_token or preview_save.get("ok") is not True:
            raise PublicStudioSourceSyncRefused("mid-chain Save preview after import failed", details={"error": preview_save.get("error")})
        saved = run_fmod_save(adapter, confirm_project_path=info.project_path, dry_run=False, ack_persist_unsaved_changes=True, token=save_token)
        report["mid_chain_save_after_import"] = {
            "ok": saved.get("ok") is True,
            "tool": "run_fmod_save",
            "reason": "public consumer apply refuses unsaved Metadata after official importAudioFile",
            "recovery_uses_studio_undo": False,
        }
        if saved.get("ok") is not True:
            raise PublicStudioSourceSyncRefused("mid-chain Save after import failed")

        host_name = event_name or ("LivePubSS_" + secrets.token_hex(4))
        ops = [
            {"id": "event", "type": "create_event", "parent_folder": "event:/", "name": host_name},
            {"id": "sound", "type": "add_single_instrument", "event": "op:event",
             "audio_file": audio_id, "length_seconds": 0.25, "track_name": host_name + "_trk"},
        ]
        scope = {
            "create_under": [
                {"ref": "event:/", "types": ["Event"]},
                {"ref": "op:event", "types": ["GroupTrack", "SingleSound"]},
            ],
            "audio_refs": [audio_id],
            "deletions": [],
            "parameters": [],
        }
        plan = make_fmod_plan("Public this-plan consumer for imported synthetic audio", ops)
        validate_authorization_scope(plan, scope)
        common = dict(plan=plan.to_dict(), confirm_project_path=info.project_path, authorization_scope=scope, abort_after_successful_readback=False)
        preview = run_fmod_apply(adapter, dry_run=True, ack_no_transaction=True, ack_metadata_changes=True, **common)
        host_token = (preview.get("confirmation") or {}).get("token")
        if not host_token or preview.get("ok") is not True:
            raise PublicStudioSourceSyncRefused("this-plan consumer preview failed", details={"error": preview.get("error")})
        apply = run_fmod_apply(adapter, dry_run=False, token=host_token, ack_no_transaction=True, ack_metadata_changes=True, **common)
        created = [c for c in (apply.get("created") or []) if isinstance(c, dict)]
        report["host"] = {"apply_ok": apply.get("ok"), "created": [(c.get("entity"), c.get("id")) for c in created]}
        if apply.get("ok") is not True:
            report["host"]["error"] = apply.get("error")
            raise PublicStudioSourceSyncRefused("this-plan consumer apply failed")
        by = {}
        for row in created:
            by.setdefault(row.get("entity"), []).append(row)
        event_id = by["Event"][0]["id"]
        sound_id = by["SingleSound"][0]["id"]
        report["host"].update({"event_id": event_id, "sound_id": sound_id})

        census = _official(
            adapter, identity,
            {"audio_id": audio_id, "event_id": event_id, "sound_id": sound_id},
            official_census_script(),
            kind="read",
        )
        report["census"] = census
        validate_this_plan_consumer_census(census, sound_id=sound_id)
        if census.get("project_create_type") != "function":
            raise PublicStudioSourceSyncRefused("studio.project.create is not a function")

        bank_receipt = _official(adapter, identity, {"event_id": event_id}, official_bank_script(), kind="write")
        report["bank"] = bank_receipt
        if bank_receipt.get("ok") is not True:
            if (bank_receipt.get("bank") or {}).get("id"):
                bank_id = bank_receipt["bank"]["id"]
            raise PublicStudioSourceSyncRefused("official Bank create or bind failed", details=bank_receipt)
        bank_id = bank_receipt["bank"]["id"]
        report["bank"]["bank_id"] = bank_id
        validate_this_plan_bank_membership(bank_receipt, bank_id=bank_id, event_id=event_id)

        report["metadata_attribution"] = metadata_attribution(Path(info.project_path).parent, audio_id)
        report["metadata_attribution"]["asset_path"] = census.get("assetPath")
        report["metadata_attribution"]["absolute_path"] = str(asset_path)
        before = Path(asset_path).read_bytes()
        from hashlib import sha256
        before_sha = sha256(before).hexdigest()
        validate_refresh_prerequisites(
            snapshot_sha256=journal["source"]["sha256"],
            current_sha256=before_sha,
            replacement_sha256=journal["replacement"]["sha256"],
            refresh_audio_type=census.get("refreshAudio_type"),
        )
        mid = replace_asset_from_snapshot(
            asset_path, replacement_backup,
            expected_current_sha256=journal["source"]["sha256"],
            expected_next_sha256=journal["replacement"]["sha256"],
        )
        refreshed = _official(adapter, identity, {"audio_id": audio_id}, official_refresh_script(), kind="write")
        after_sha = sha256(Path(asset_path).read_bytes()).hexdigest()
        report["refresh"] = {
            "result": refreshed,
            "sha_before": before_sha,
            "sha_mid": mid["sha256"],
            "sha_after": after_sha,
            "matches_replacement_snapshot": after_sha == journal["replacement"]["sha256"],
            "published_scripting_page_omits_refreshAudio": True,
            "ui_refresh_not_undoable": True,
            "recovery_is_byte_snapshot_restore_not_studio_undo": True,
        }
        if refreshed.get("ok") is not True or after_sha != journal["replacement"]["sha256"]:
            restore_asset_from_snapshot(asset_path, source_backup, expected_sha256=journal["source"]["sha256"])
            raise PublicStudioSourceSyncRefused("refreshAudio or replacement hash failed", details=report["refresh"])
        report["ok"] = True
        report_sha, stored = _write_execution_report(bundle["directory"], report)
        return _flags({
            "ok": True,
            "phase": "applied",
            "directory": bundle["directory"],
            "journal_sha256": bundle["journal_sha256"],
            "execution_report_sha256": report_sha,
            "report": stored,
            "project_writes_performed": True,
            "token_issued": False,
        })
    except Exception as exc:
        leftovers = recovery_inventory(audio_id=audio_id, event_id=event_id, bank_id=bank_id)
        report["ok"] = False
        report["error"] = {"type": type(exc).__name__, "message": str(exc)}
        report["partial_failure_inventory"] = leftovers
        cleanup = []
        for item in leftovers:
            try:
                cleanup.append({
                    "id": item["id"],
                    "entity": item["entity"],
                    "receipt": _official(adapter, identity, {"oid": item["id"], "entity": item["entity"]}, official_delete_script(), kind="write"),
                })
            except Exception as delete_exc:
                cleanup.append({"id": item["id"], "entity": item["entity"], "error": str(delete_exc)})
        report["partial_failure_official_delete"] = cleanup
        if asset_path and Path(asset_path).exists() and Path(asset_path).name == journal["expected_asset_name"]:
            try:
                Path(asset_path).unlink()
                report["partial_failure_asset_unlink"] = {"path": str(asset_path), "unlinked": True, "scope": "this_plan_imported_fixture_only"}
            except Exception as unlink_exc:
                report["partial_failure_asset_unlink_error"] = str(unlink_exc)
        try:
            report_sha, stored = _write_execution_report(bundle["directory"], report)
        except Exception:
            report_sha, stored = None, report
        wrapped = PublicStudioSourceSyncRefused(str(exc), details={
            "report": stored,
            "execution_report_sha256": report_sha,
            "inventory": leftovers,
            "writes_may_have_applied": True,
        })
        raise wrapped from exc


def _recover_this_plan_studio_chain(adapter, *, identity, info, bundle, report, inventory):
    journal = bundle["journal"]
    recs = []
    for item in inventory:
        rec = _official(
            adapter, identity,
            {"oid": item["id"], "entity": item["entity"]},
            official_delete_script(),
            kind="write",
        )
        recs.append({"id": item["id"], "entity": item["entity"], "receipt": rec})
    asset_name = journal["expected_asset_name"]
    abs_path = Path((report.get("metadata_attribution") or {}).get("absolute_path") or "")
    unlink = {"path": str(abs_path) if abs_path else None, "unlinked": False}
    if abs_path and abs_path.exists() and abs_path.name == asset_name:
        abs_path.unlink()
        unlink["unlinked"] = True
        unlink["scope"] = "this_plan_imported_fixture_only"
    lookups = []
    gone = True
    for item in inventory:
        row = _lookup_object(adapter, item["id"])
        lookups.append({"id": item["id"], "entity": item["entity"], "lookup": row})
        if row.get("found") is True and row.get("isValid") is True and row.get("entity") not in {"ObsoleteObject"}:
            gone = False
    attribution = metadata_attribution(Path(info.project_path).parent, (report.get("import") or {}).get("audio_id") or "{00000000-0000-0000-0000-000000000000}")
    return _flags({
        "ok": gone is True and (not abs_path.exists() if abs_path else True),
        "phase": "recovered",
        "recovery": recs,
        "asset_unlink": unlink,
        "lookups": lookups,
        "metadata_after": attribution,
        "asset_exists_final": abs_path.exists() if abs_path else False,
        "recovery_uses_studio_undo": False,
        "project_writes_performed": True,
    })
