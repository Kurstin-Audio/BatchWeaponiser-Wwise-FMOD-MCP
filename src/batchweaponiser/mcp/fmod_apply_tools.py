"""Token-gated FMOD OperationPlan Apply pipeline.

This is deliberately separate from the frozen Wwise ``apply_operation_plan``
surface.  A dry run binds the normalized plan to a live, clean Studio project
and mints one short-lived token.  The write call then snapshots all Metadata,
rechecks identity/dirty/bridge state, spends the token once, and invokes only
reviewed bridge functions.  Every post-token path persists a full report.
"""

from __future__ import annotations

import json
import hashlib
import os
import threading
import time
from copy import deepcopy
from pathlib import Path
from typing import Any

from batchweaponiser.fmod.fmod_install import read_bridge_source
from batchweaponiser.fmod.fmod_core import FmodOperationError
from batchweaponiser.fmod.fmod_plan import (
    FMOD_MUTATING_OPERATION_TYPES,
    asset_relative_path,
    normalize_asset_subdir,
    normalize_fmod_operations,
    validate_create_event_fields,
)
from batchweaponiser.fmod.fmod_state import (
    ConfirmToken,
    ProjectMutationBusy,
    ProjectMutationLease,
    ProjectState,
    StateError,
    TokenStore,
    canonical_plan_hash,
    classify_metadata_changes,
    diff_fingerprints,
    fingerprint_tree,
    sha256_file,
    snapshot_metadata,
    write_json_atomic,
)
from batchweaponiser.core.operation_plan import Operation, OperationPlan, normalize_plan
from batchweaponiser.fmod.fmod_parameter_conditions import CONDITION_HOST_EVENT_CASCADE_ENTITIES
from batchweaponiser.fmod.fmod_apply_refused import FmodApplyRefused, exception_details as _exception_details
from batchweaponiser.fmod.fmod_references import confirm_bound_leaf as _confirm_bound_leaf
from batchweaponiser.mcp.fmod_lease_completion import consume_registered_token, run_with_lease_report


class _ImportCallFailed(FmodApplyRefused):
    """A failed importer reply is not proof that Studio left its model unchanged."""


class _AdsrCreationCallFailed(FmodApplyRefused):
    """A failed model creation cannot be cleared by matching disk bytes alone."""


class _SelectorCreationCallFailed(FmodApplyRefused):
    """Track/page/sound creation may have effects despite a missing reply."""


class _TimelineCreationCallFailed(FmodApplyRefused):
    """The composite track/sound call must retain uncertainty across both stages."""


class _NamedCreationCallFailed(FmodApplyRefused):
    """An unacknowledged named-root creation cannot be inferred from disk alone."""


_CONFIRMED_CREATED_DELETION_RESULTS = {
    "deleted",
    "already-absent",
    "deleted-via-official-event-cascade",
}

# Official default MarkerTrack is not independently deleteObject'd; abort
# acknowledges it as deferred-to-official-event-cascade and Event cascade
# recovers it. This is a confirmed factory-side-effect receipt, not a
# confirmed result for a created Event or other planned this-plan child.
_DEFERRED_TO_OFFICIAL_EVENT_CASCADE = "deferred-to-official-event-cascade"


def _created_ids_by_lower(created: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    if not isinstance(created, list):
        return out
    for row in created:
        if isinstance(row, dict) and isinstance(row.get("id"), str) and row["id"]:
            out[row["id"].lower()] = row
    return out


def _is_confirmed_created_deletion_result(
    row: dict[str, Any],
    created_by_id: dict[str, dict[str, Any]],
) -> bool:
    result = row.get("result")
    identity = row.get("id")
    if not isinstance(identity, str) or not identity:
        return False
    if result in _CONFIRMED_CREATED_DELETION_RESULTS:
        return True
    if result != _DEFERRED_TO_OFFICIAL_EVENT_CASCADE:
        return False
    created_row = created_by_id.get(identity.lower())
    entity = row.get("entity") if row.get("entity") is not None else (created_row or {}).get("entity")
    # Never treat a created Event as deferred. Allow official default
    # MarkerTrack, including a factory extra row not present in `created`.
    if entity == "Event" or (created_row or {}).get("entity") == "Event":
        return False
    if created_row is None:
        return entity in (None, "MarkerTrack")
    return created_row.get("entity") == "MarkerTrack"



def _factory_entity_delete_confirmed(receipts: Any, created: list[dict[str, Any]]) -> bool:
    needed = [
        row for row in created
        if isinstance(row, dict) and row.get("entity") in {"AutomationTrack", "Automator", "AutomationCurve", "AutomationPoint", "RandomizerModulator", "SidechainModulator", "AutopitchModulator", "Sidechain", "ParameterCondition", "TriggerCondition"} and row.get("id")
    ]
    if not needed:
        return True
    if not isinstance(receipts, dict) or receipts.get("ok") is not True or receipts.get("cascade") is not False:
        return False
    rows = receipts.get("receipts") or []
    if not isinstance(rows, list):
        return False
    by_id = {
        str(row.get("id") or "").lower(): row
        for row in rows if isinstance(row, dict) and row.get("id")
    }
    for item in needed:
        rec = by_id.get(str(item["id"]).lower())
        if not isinstance(rec, dict) or rec.get("confirmed") is not True:
            return False
        if rec.get("method") != "studio.project.deleteObject":
            return False
        if rec.get("cascade") is not False:
            return False
        if rec.get("result") in {"deleted-via-official-event-cascade", "deferred-to-official-event-cascade"}:
            return False
        if rec.get("in_valid_instances") is True:
            return False
        lookup = rec.get("final_lookup") or {}
        if lookup.get("found") is True and lookup.get("isValid") is not False:
            return False
    return True



def _official_existing_fade_keep_event_restore_covers(factory_abort: Any, created: list[dict[str, Any]] | None = None) -> bool:
    """True when official setFade pre-image restore succeeded and the Event was kept."""
    if not isinstance(factory_abort, dict):
        return False
    if factory_abort.get("recovery_kind") != "official_setfade_preimage_replay":
        return False
    if factory_abort.get("ok") is not True or factory_abort.get("restore_confirmed") is not True:
        return False
    if factory_abort.get("event_delete_used") is not False:
        return False
    if factory_abort.get("event_delete_used_as_recovery") is not False:
        return False
    if factory_abort.get("fade_child_deleteObject_used") is not False:
        return False
    inner = factory_abort.get("existing_fixture_restore") or {}
    return inner.get("event_still_live") is True and inner.get("restore_confirmed") is True


def _official_receipts_cover_created(factory_abort: Any, created: list[dict[str, Any]]) -> bool:
    """True when official deleteObject receipts already cover every created object.

    Used after this-plan ParameterCondition entity delete plus official host
    Event deleteObject, when abortPlan would only see already-deleted objects.
    Also used after this-plan fade Event-only official deleteObject.
    """
    if _official_existing_fade_keep_event_restore_covers(factory_abort, created):
        return True
    if _official_fade_event_delete_receipts_cover_created(factory_abort, created):
        return True
    if not isinstance(factory_abort, dict) or factory_abort.get("ok") is not True:
        return False
    if factory_abort.get("cascade") is not False:
        return False
    if _factory_entity_delete_confirmed(factory_abort, created) is not True:
        return False
    rows = factory_abort.get("receipts") or []
    if not isinstance(rows, list):
        return False
    by_id = {
        str(row.get("id") or "").lower(): row
        for row in rows if isinstance(row, dict) and row.get("id")
    }
    needed = [row for row in created if isinstance(row, dict) and row.get("id")]
    if not needed:
        return False
    has_condition = any(row.get("entity") in {"ParameterCondition", "TriggerCondition"} for row in needed)
    has_event = any(row.get("entity") == "Event" for row in needed)
    from batchweaponiser.fmod.fmod_event_game_parameter import EVENT_LOCAL_PARAMETER_ORIGIN
    has_event_local = any(
        row.get("entity") == "ParameterPreset" and row.get("origin") == EVENT_LOCAL_PARAMETER_ORIGIN
        for row in needed
    )
    if not ((has_condition and has_event) or (has_event_local and has_event)):
        return False
    for item in needed:
        rec = by_id.get(str(item["id"]).lower())
        if not isinstance(rec, dict) or rec.get("confirmed") is not True:
            return False
        if rec.get("method") != "studio.project.deleteObject":
            return False
        if rec.get("in_valid_instances") is True:
            return False
        entity = rec.get("entity") or item.get("entity")
        lookup = rec.get("final_lookup") or {}
        gone = lookup.get("found") is not True or lookup.get("isValid") is False
        if entity in {"ParameterPreset", "GameParameter"}:
            if item.get("origin") != EVENT_LOCAL_PARAMETER_ORIGIN:
                return False
            if rec.get("cascade") is not False:
                return False
        elif entity in {"ParameterCondition", "TriggerCondition", "Event"}:
            if rec.get("cascade") is not False:
                return False
        elif entity in CONDITION_HOST_EVENT_CASCADE_ENTITIES or entity == "ParameterProxy":
            if rec.get("cascade") is not True and gone is not True and rec.get("already_invalid") is not True:
                return False
        else:
            return False
        if lookup.get("found") is True and lookup.get("isValid") is not False:
            return False
    return True



def _session_close_failed_after_official_host_delete(exc: BaseException, factory_abort: Any, created: list[dict[str, Any]]) -> bool:
    """endPlan/abortPlan container verification can fail after official Event deleteObject."""
    if not _official_receipts_cover_created(factory_abort, created):
        return False
    message = str(exc)
    if (
        "Container contract verification failed" in message
        or "object for container contract has been deleted" in message
        or "Abort did not prove complete rollback" in message
    ):
        return True
    details = getattr(exc, "details", None) or {}
    detail = details.get("bridge_detail") if isinstance(details, dict) else None
    if isinstance(detail, dict):
        cause = str(detail.get("cause") or "")
        if detail.get("cause_code") == "E_NOT_FOUND" or "object for container contract has been deleted" in cause:
            return True
    return False


def _created_has_this_plan_fade_objects(created: list[dict[str, Any]]) -> bool:
    return any(
        isinstance(row, dict) and row.get("id")
        and (row.get("entity") == "FadeCurve" or row.get("this_plan_fade") is True)
        for row in created or []
    )



def _official_abort_existing_fade_by_setfade_keep_event(
    adapter: Any, created: list[dict[str, Any]], *, expected_identity: dict[str, Any] | None,
    plan: Any = None,
) -> dict[str, Any]:
    """Restore the first official fade pre-image for each sound/side. The Event stays."""
    from batchweaponiser.fmod.fmod_existing_fixture_fade import (
        ExistingFixtureFadeRefused,
        first_existing_fade_preimage_rows,
        official_restore_existing_fixture_fade_by_setfade,
    )
    rows = first_existing_fade_preimage_rows(created)
    restores: list[dict[str, Any]] = []
    if not rows:
        restore = {"ok": False, "restore_confirmed": False, "event_delete_used_as_recovery": False,
                   "fade_child_deleteObject_used": False, "event_still_live": False,
                   "reason": "missing official existing fade first pre-image"}
        restores.append(restore)
    else:
        for row in rows:
            preimage = row["existing_fixture_preimage"]
            try:
                item = official_restore_existing_fixture_fade_by_setfade(
                    adapter,
                    event_id=str(row.get("restore_event_id") or ""),
                    sound_id=str(row.get("restore_sound_id") or ""),
                    side=str(row.get("restore_side") or preimage.get("side") or "in"),
                    preimage=preimage,
                    source_length=float(preimage.get("source_length") or 0),
                    source_curve_shape=preimage.get("source_curve_shape"),
                    source_curve_shape_omitted=preimage.get("source_curve_shape_omitted") is True,
                    expected_identity=expected_identity or {},
                )
            except ExistingFixtureFadeRefused as exc:
                item = {"ok": False, "restore_confirmed": False, "event_delete_used_as_recovery": False,
                        "fade_child_deleteObject_used": False, "event_still_live": False,
                        "reason": str(exc), "details": getattr(exc, "details", None)}
            restores.append(item)
        restore = {
            **restores[-1],
            "ok": all(item.get("ok") is True for item in restores),
            "restore_confirmed": all(item.get("restore_confirmed") is True for item in restores),
            "event_still_live": all(item.get("event_still_live") is True for item in restores),
            "event_delete_used_as_recovery": any(item.get("event_delete_used_as_recovery") is True for item in restores),
            "event_delete_used": False,
            "fade_child_deleteObject_used": any(item.get("fade_child_deleteObject_used") is True for item in restores),
            "restore_from_official_points": all(item.get("restore_from_official_points") is True for item in restores),
            "journal_required": any(item.get("journal_required") is True for item in restores),
            "restores": restores,
        }
    restored = restore.get("restore_confirmed") is True and restore.get("event_still_live") is True
    return {
        "ok": restored is True,
        "restore_confirmed": restored,
        "event_delete_used_as_recovery": False,
        "event_delete_used": False,
        "fade_child_deleteObject_used": False,
        "recovery_kind": "official_setfade_preimage_replay",
        "restore_from_official_points": restore.get("restore_from_official_points") is True,
        "journal_required": restore.get("journal_required") is True,
        "existing_fixture_restore": restore,
        "fixture_event_cleanup": {
            "skipped": True,
            "ok": True,
            "event_delete_used": False,
            "reason": "mechanical existing-fade restore keeps the Event",
        },
    }



def _official_abort_existing_fade_by_point_properties_keep_event(
    adapter: Any, created: list[dict[str, Any]], *, expected_identity: dict[str, Any] | None,
    plan: Any = None,
) -> dict[str, Any]:
    """Restore official start/end properties with setValue. The Event stays. No setFade, no child delete."""
    from batchweaponiser.fmod.fmod_existing_fixture_fade import (
        ExistingFixtureFadeRefused,
        first_existing_fade_preimage_rows,
        official_restore_existing_fade_by_official_point_properties,
    )
    rows = first_existing_fade_preimage_rows(created)
    restores: list[dict[str, Any]] = []
    if not rows:
        restore = {"ok": False, "restore_confirmed": False, "event_delete_used_as_recovery": False,
                   "fade_child_deleteObject_used": False, "event_still_live": False,
                   "reason": "missing official existing fade first pre-image"}
        restores.append(restore)
    else:
        for row in rows:
            preimage = row["existing_fixture_preimage"]
            try:
                item = official_restore_existing_fade_by_official_point_properties(
                    adapter,
                    event_id=str(row.get("restore_event_id") or ""),
                    sound_id=str(row.get("restore_sound_id") or ""),
                    side=str(row.get("restore_side") or preimage.get("side") or "in"),
                    preimage=preimage,
                    expected_identity=expected_identity or {},
                )
            except ExistingFixtureFadeRefused as exc:
                item = {"ok": False, "restore_confirmed": False, "event_delete_used_as_recovery": False,
                        "fade_child_deleteObject_used": False, "event_still_live": False,
                        "reason": str(exc), "details": getattr(exc, "details", None)}
            restores.append(item)
        restore = {
            **restores[-1],
            "ok": all(item.get("ok") is True for item in restores),
            "restore_confirmed": all(item.get("restore_confirmed") is True for item in restores),
            "event_still_live": all(item.get("event_still_live") is True for item in restores),
            "event_delete_used_as_recovery": any(item.get("event_delete_used_as_recovery") is True for item in restores),
            "event_delete_used": False,
            "fade_child_deleteObject_used": any(item.get("fade_child_deleteObject_used") is True for item in restores),
            "restore_from_official_points": all(item.get("restore_from_official_points") is True for item in restores),
            "journal_required": False,
            "restores": restores,
        }
    restored = restore.get("restore_confirmed") is True and restore.get("event_still_live") is True
    return {
        "ok": restored is True,
        "restore_confirmed": restored,
        "event_delete_used_as_recovery": False,
        "event_delete_used": False,
        "fade_child_deleteObject_used": False,
        "recovery_kind": "official_point_property_writeback",
        "restore_from_official_points": restore.get("restore_from_official_points") is True,
        "journal_required": False,
        "existing_fixture_restore": restore,
        "fixture_event_cleanup": {
            "skipped": True,
            "ok": True,
            "event_delete_used": False,
            "reason": "official point-property restore keeps the Event",
        },
    }


def _official_abort_existing_fixture_fade_by_setfade_then_cleanup(
    adapter: Any, created: list[dict[str, Any]], *, expected_identity: dict[str, Any] | None,
    plan: Any = None,
) -> dict[str, Any]:
    """Restore official fade pre-image with setFade*, then Event-delete the fixture as cleanup."""
    from batchweaponiser.fmod.fmod_existing_fixture_fade import (
        ExistingFixtureFadeRefused,
        existing_fixture_preimage_from_created,
        official_restore_existing_fixture_fade_by_setfade,
    )
    row = existing_fixture_preimage_from_created(created)
    restore = {"ok": False, "restore_confirmed": False, "event_delete_used_as_recovery": False,
               "fade_child_deleteObject_used": False}
    if not isinstance(row, dict) or not isinstance(row.get("existing_fixture_preimage"), dict):
        restore["reason"] = "missing official existing-fixture fade pre-image"
    else:
        preimage = row["existing_fixture_preimage"]
        try:
            restore = official_restore_existing_fixture_fade_by_setfade(
                adapter,
                event_id=str(row.get("restore_event_id") or ""),
                sound_id=str(row.get("restore_sound_id") or ""),
                side=str(row.get("restore_side") or preimage.get("side") or "in"),
                preimage=preimage,
                source_length=float(preimage["source_length"]),
                source_curve_shape=preimage.get("source_curve_shape"),
                source_curve_shape_omitted=preimage.get("source_curve_shape_omitted") is True,
                expected_identity=expected_identity or {},
            )
        except ExistingFixtureFadeRefused as exc:
            restore = {"ok": False, "restore_confirmed": False, "event_delete_used_as_recovery": False,
                       "fade_child_deleteObject_used": False, "reason": str(exc),
                       "details": getattr(exc, "details", None)}
    cleanup = _official_abort_this_plan_fade_by_event_delete(
        adapter, created, expected_identity=expected_identity,
    )
    restored = restore.get("restore_confirmed") is True and restore.get("event_still_live") is True
    return {
        **(cleanup if isinstance(cleanup, dict) else {}),
        "ok": restored is True and isinstance(cleanup, dict) and cleanup.get("ok") is True,
        "restore_confirmed": restored,
        "event_delete_used_as_recovery": False,
        "event_delete_used": True,
        "fade_child_deleteObject_used": False,
        "recovery_kind": "official_setfade_preimage_replay",
        "restore_from_official_points": restore.get("restore_from_official_points") is True,
        "journal_required": restore.get("journal_required") is True,
        "existing_fixture_restore": restore,
        "fixture_event_cleanup": cleanup,
    }


def _official_abort_this_plan_fade_by_event_delete(
    adapter: Any, created: list[dict[str, Any]], *, expected_identity: dict[str, Any] | None,
) -> dict[str, Any]:
    """Official Event-only delete for this-plan fade abort. Never deletes fade children."""
    from batchweaponiser.fmod.fmod_fade_curves import (
        FADE_EVENT_CASCADE_ENTITIES, FadeOfficialDeleteRefused,
        official_recover_this_plan_fade_by_event_delete,
    )
    rows = [row for row in created or [] if isinstance(row, dict) and row.get("id")]
    events = [row for row in rows if row.get("entity") == "Event"]
    if len(events) != 1:
        return {
            "ok": False, "receipts": [], "method": "studio.project.deleteObject",
            "cascade": False, "fade_child_deleteObject_used": False, "event_delete_used": False,
        }
    event_id = str(events[0]["id"])
    journaled = [str(row["id"]) for row in rows if str(row["id"]) != event_id]
    try:
        recover = official_recover_this_plan_fade_by_event_delete(
            adapter, event_id=event_id, journaled_fade_object_ids=journaled,
            expected_identity=expected_identity or {},
        )
    except FadeOfficialDeleteRefused as exc:
        recover = getattr(exc, "details", None) or {"ok": False}
    receipts = []
    event_delete = recover.get("event_delete") if isinstance(recover, dict) else None
    if isinstance(event_delete, dict):
        receipts.append({
            **event_delete,
            "entity": "Event",
            "cascade": False,
            "method": "studio.project.deleteObject",
        })
    after = recover.get("journaled_fade_objects_after") if isinstance(recover, dict) else None
    by_id = {str(row["id"]): row for row in rows}
    for item in after or []:
        if not isinstance(item, dict) or not item.get("id"):
            continue
        entity = (by_id.get(str(item["id"])) or {}).get("entity") or (item.get("lookup") or {}).get("entity")
        receipts.append({
            "id": item["id"],
            "entity": entity,
            "method": "studio.project.deleteObject",
            "result": "event-cascade-observed" if item.get("gone") is True else "unconfirmed",
            "cascade": True,
            "confirmed": item.get("gone") is True,
            "final_lookup": item.get("lookup"),
            "in_valid_instances": item.get("in_valid_instances"),
            "note": "observed gone after official this-plan Event deleteObject; not an independent child recovery proof",
        })
    all_ok = recover.get("ok") is True and recover.get("recovery_confirmed") is True and recover.get("fade_child_deleteObject_used") is False
    all_ok = all_ok and all(rec.get("confirmed") is True for rec in receipts) and len(receipts) == len(rows)
    return {
        "ok": all_ok,
        "receipts": receipts,
        "method": "studio.project.deleteObject",
        "cascade": False,
        "fade_child_deleteObject_used": False,
        "event_delete_used": True,
        "event_delete": event_delete,
    }


def _official_fade_event_delete_receipts_cover_created(factory_abort: Any, created: list[dict[str, Any]]) -> bool:
    if not isinstance(factory_abort, dict):
        return False
    # Existing-fixture restore-then-cleanup: Event-only cleanup receipts may
    # already cover created objects even if restore_confirmed is False.
    # Never call abortPlan against already Event-deleted fixtures.
    cleanup = factory_abort.get("fixture_event_cleanup")
    if (
        factory_abort.get("recovery_kind") == "official_setfade_preimage_replay"
        and factory_abort.get("fade_child_deleteObject_used") is False
        and factory_abort.get("event_delete_used") is True
        and isinstance(cleanup, dict)
        and cleanup.get("ok") is True
        and cleanup.get("event_delete_used") is True
        and cleanup.get("fade_child_deleteObject_used") is False
    ):
        if _official_fade_event_delete_receipts_cover_created(
            {**cleanup, "ok": True, "cascade": False}, created,
        ):
            return True
    if factory_abort.get("ok") is not True:
        return False
    if factory_abort.get("cascade") is not False:
        return False
    if factory_abort.get("fade_child_deleteObject_used") is not False:
        return False
    if factory_abort.get("event_delete_used") is not True:
        return False
    rows = factory_abort.get("receipts") or []
    if not isinstance(rows, list):
        return False
    by_id = {
        str(row.get("id") or "").lower(): row
        for row in rows if isinstance(row, dict) and row.get("id")
    }
    needed = [row for row in created if isinstance(row, dict) and row.get("id")]
    if not needed:
        return False
    if not any(row.get("entity") == "Event" for row in needed):
        return False
    # Length 0 official setFade* may create no FadeCurve. Event-only abort of a
    # this-plan fade plan still covers Event + official cascade companions.
    from batchweaponiser.fmod.fmod_fade_curves import FADE_EVENT_CASCADE_ENTITIES
    FADE_EVENT_ONLY_COMPANIONS = FADE_EVENT_CASCADE_ENTITIES | {
        "EventMixerGroup", "MarkerTrack", "EventMixerMaster",
    }
    for item in needed:
        rec = by_id.get(str(item["id"]).lower())
        if not isinstance(rec, dict) or rec.get("confirmed") is not True:
            return False
        if rec.get("method") != "studio.project.deleteObject":
            return False
        if rec.get("in_valid_instances") is True:
            return False
        entity = rec.get("entity") or item.get("entity")
        if entity == "Event":
            if rec.get("cascade") is not False:
                return False
        elif entity in FADE_EVENT_ONLY_COMPANIONS or item.get("this_plan_fade") is True:
            if rec.get("cascade") is not True:
                return False
        else:
            return False
        lookup = rec.get("final_lookup") or {}
        if lookup.get("found") is True and lookup.get("isValid") is not False:
            return False
    return True


def _official_abort_automation_factory_entities(adapter: Any, created: list[dict[str, Any]], *, expected_identity: dict[str, Any] | None, plan: Any = None) -> dict[str, Any] | None:
    from batchweaponiser.fmod.fmod_fade_curves import this_plan_fade_public_apply_allowed
    from batchweaponiser.fmod.fmod_existing_fixture_fade import (
        existing_fade_point_property_public_apply_allowed,
        existing_fixture_fade_public_apply_allowed,
        mechanical_existing_fade_public_apply_allowed,
    )
    if existing_fade_point_property_public_apply_allowed(plan) is True:
        return _official_abort_existing_fade_by_point_properties_keep_event(
            adapter, created, expected_identity=expected_identity, plan=plan,
        )
    if mechanical_existing_fade_public_apply_allowed(plan) is True:
        return _official_abort_existing_fade_by_setfade_keep_event(
            adapter, created, expected_identity=expected_identity, plan=plan,
        )
    if existing_fixture_fade_public_apply_allowed(plan) is True:
        return _official_abort_existing_fixture_fade_by_setfade_then_cleanup(
            adapter, created, expected_identity=expected_identity, plan=plan,
        )
    if _created_has_this_plan_fade_objects(created) or this_plan_fade_public_apply_allowed(plan) is True:
        return _official_abort_this_plan_fade_by_event_delete(
            adapter, created, expected_identity=expected_identity,
        )
    identity = expected_identity or {}
    receipts: list[dict[str, Any]] = []
    calls = []
    from batchweaponiser.fmod.fmod_automation_factories import official_delete_proved_automation_factory_entities
    from batchweaponiser.fmod.fmod_modulator_factories import official_delete_proved_modulator_factory_entities
    from batchweaponiser.fmod.fmod_builtin_effects import official_delete_live_proved_sidechain_effects
    from batchweaponiser.fmod.fmod_parameter_conditions import (
        official_delete_proved_parameter_condition_entities,
        official_delete_proved_condition_host_events,
    )
    for deleter, entities in (
        (official_delete_proved_automation_factory_entities, {"AutomationTrack", "Automator", "AutomationCurve", "AutomationPoint"}),
        (official_delete_proved_modulator_factory_entities, {"RandomizerModulator", "SidechainModulator", "AutopitchModulator"}),
        (official_delete_live_proved_sidechain_effects, {"Sidechain"}),
        (official_delete_proved_parameter_condition_entities, {"ParameterCondition", "TriggerCondition"}),
    ):
        needed = [
            row for row in created
            if isinstance(row, dict) and row.get("entity") in entities and row.get("id")
        ]
        if needed:
            calls.append(deleter(adapter, needed, expected_identity=identity))
    condition_deleted = any(
        isinstance(row, dict) and row.get("entity") in {"ParameterCondition", "TriggerCondition"} and row.get("id")
        for row in created
    )
    from batchweaponiser.fmod.fmod_event_game_parameter import (
        official_delete_this_plan_event_local_parameter_presets,
        this_plan_event_local_preset_rows,
    )
    event_local_presets = this_plan_event_local_preset_rows(created)
    if event_local_presets:
        # Event delete does not remove the ParameterPreset. Independently
        # delete only this-plan Event.addGameParameter Presets, never existing
        # project parameters, then delete the host Event.
        calls.append(official_delete_this_plan_event_local_parameter_presets(
            adapter, created, expected_identity=identity,
        ))
    has_event = any(isinstance(row, dict) and row.get("entity") == "Event" and row.get("id") for row in created)
    if (condition_deleted or event_local_presets) and has_event:
        # Isolated official recovery: after ParameterCondition entity delete
        # and this-plan ParameterPreset delete, official Event deleteObject is
        # the proved host cleanup. This avoids abortPlan Event cascade refusing
        # official addRegion LoopRegions as unknown live members. Mid-failure
        # after addGameParameter still deletes the this-plan Preset and Event.
        calls.append(official_delete_proved_condition_host_events(
            adapter, created, expected_identity=identity,
        ))
    if not calls:
        return None
    all_ok = all(call.get("ok") is True and call.get("cascade") is not True for call in calls)
    for call in calls:
        receipts.extend(call.get("receipts") or [])
    return {"ok": all_ok, "receipts": receipts, "method": "studio.project.deleteObject", "cascade": False}


def _created_deletion_receipt_confirmed(abort: Any, created: list[dict[str, Any]], factory_abort: Any = None) -> bool:
    """Validate acknowledgement coverage, not whole-model deletion safety."""
    if _official_receipts_cover_created(factory_abort, created):
        return True
    if not isinstance(abort, dict) or abort.get("createdDeletionUncertain", False) is not False:
        return False
    rows = abort.get("deleted", [])
    if not isinstance(rows, list):
        return False
    created_by_id = _created_ids_by_lower(created)
    factory_confirmed = _factory_entity_delete_confirmed(factory_abort, created)
    if factory_confirmed is not True:
        return False
    factory_ids = {
        str(row["id"]).lower()
        for row in created
        if isinstance(row, dict) and row.get("entity") in {"AutomationTrack", "Automator", "AutomationCurve", "AutomationPoint", "RandomizerModulator", "SidechainModulator", "AutopitchModulator", "Sidechain", "ParameterCondition", "TriggerCondition"} and row.get("id")
    }
    if isinstance(factory_abort, dict):
        for rec in factory_abort.get("receipts") or []:
            if not isinstance(rec, dict) or rec.get("confirmed") is not True:
                continue
            if rec.get("method") != "studio.project.deleteObject" or not rec.get("id"):
                continue
            if rec.get("in_valid_instances") is True:
                continue
            entity = rec.get("entity")
            if entity == "Event" and rec.get("cascade") is False:
                factory_ids.add(str(rec["id"]).lower())
            elif entity in CONDITION_HOST_EVENT_CASCADE_ENTITIES and rec.get("cascade") is True:
                # Observed gone after official this-plan Event deleteObject.
                factory_ids.add(str(rec["id"]).lower())
    seen: set[str] = set(factory_ids)
    for row in rows:
        if not isinstance(row, dict):
            return False
        identity = row.get("id")
        if not isinstance(identity, str) or not identity:
            return False
        if identity.lower() in factory_ids:
            # Already confirmed by entity-level official deleteObject.
            # An Event-cascade receipt for the same id is not that proof
            # and is ignored rather than accepted as factory recovery.
            continue
        if not _is_confirmed_created_deletion_result(row, created_by_id):
            return False
        if identity.lower() in seen:
            return False
        seen.add(identity.lower())
    return all(
        isinstance(row.get("id"), str) and row["id"].lower() in seen
        for row in created
        if isinstance(row, dict) and row.get("id")
    )


def _official_event_delete_tombstones_only(
    observation: dict[str, Any] | None,
    abort: Any,
    created: list[dict[str, Any]],
    metadata_diff: dict[str, Any] | None,
    factory_abort: Any = None,
) -> bool:
    """Official 2.03.14 project.deleteObject(Event) leaves an unsaved
    ObsoleteObject tombstone for that Event under .unsaved/Metadata.

    Saved Metadata fingerprints stay identical because the this-plan Event was
    never committed. The tombstone is therefore pending/dirty residue, not a
    live leftover, and must not by itself keep public rollback unconfirmed
    after the official cascade receipt is already proved. Any saved Metadata
    drift, unexpected pending file, or non-ObsoleteObject body fails closed.
    """
    if not isinstance(observation, dict):
        return False
    official_host = _official_receipts_cover_created(factory_abort, created)
    if official_host:
        pass
    elif not isinstance(abort, dict):
        return False
    elif abort.get("rollbackConfirmed") is not True:
        return False
    if not _created_deletion_receipt_confirmed(abort if isinstance(abort, dict) else {"deleted": [], "createdDeletionUncertain": False}, created, factory_abort=factory_abort):
        return False
    diff = metadata_diff if isinstance(metadata_diff, dict) else None
    if diff is None or diff.get("identical") is not True:
        return False
    if diff.get("changed") or diff.get("added") or diff.get("removed") or diff.get("modified"):
        return False
    dirty = observation.get("dirty") or {}
    if dirty.get("known") is not True or dirty.get("dirty") is not True:
        return False
    pending = observation.get("pending_unsaved") or {}
    files = pending.get("files") or {}
    if not isinstance(files, dict) or not files:
        return False
    if pending.get("count") not in (None, len(files)):
        return False
    deleted_ids = {
        str(row.get("id")).lower()
        for row in ((abort or {}).get("deleted") or [])
        if isinstance(row, dict) and isinstance(row.get("id"), str)
    }
    if official_host:
        for rec in (factory_abort or {}).get("receipts") or []:
            if (
                isinstance(rec, dict)
                and rec.get("entity") == "Event"
                and rec.get("confirmed") is True
                and rec.get("cascade") is False
                and rec.get("id")
            ):
                deleted_ids.add(str(rec["id"]).lower())
    from batchweaponiser.fmod.fmod_event_game_parameter import EVENT_LOCAL_PARAMETER_ORIGIN
    event_ids = {
        str(row.get("id")).lower()
        for row in created
        if isinstance(row, dict) and row.get("entity") == "Event" and isinstance(row.get("id"), str)
    }
    this_plan_preset_ids = {
        str(row.get("id")).lower()
        for row in created
        if isinstance(row, dict)
        and row.get("entity") == "ParameterPreset"
        and row.get("origin") == EVENT_LOCAL_PARAMETER_ORIGIN
        and isinstance(row.get("id"), str)
    }
    this_plan_gp_ids = {
        str(row.get("id")).lower()
        for row in created
        if isinstance(row, dict)
        and row.get("entity") == "GameParameter"
        and row.get("origin") == EVENT_LOCAL_PARAMETER_ORIGIN
        and isinstance(row.get("id"), str)
    }
    if official_host:
        for rec in (factory_abort or {}).get("receipts") or []:
            if (
                isinstance(rec, dict)
                and rec.get("entity") in {"ParameterPreset", "GameParameter"}
                and rec.get("origin") == EVENT_LOCAL_PARAMETER_ORIGIN
                and rec.get("confirmed") is True
                and rec.get("cascade") is False
                and rec.get("id")
            ):
                deleted_ids.add(str(rec["id"]).lower())
    if not event_ids or not event_ids.issubset(deleted_ids):
        return False
    if this_plan_preset_ids and not this_plan_preset_ids.issubset(deleted_ids):
        return False
    unsaved_root = None
    root = pending.get("root")
    if isinstance(root, str) and root:
        unsaved_root = Path(root)
    else:
        identity = observation.get("identity") or {}
        project_file = identity.get("project_file") or identity.get("projectFile")
        if isinstance(project_file, str) and project_file:
            unsaved_root = Path(project_file).parent / ".unsaved" / "Metadata"
    if unsaved_root is None:
        return False
    allowed_tombstone_ids = event_ids | this_plan_preset_ids | this_plan_gp_ids
    kind_for = {}
    kind_for.update({oid: "Event" for oid in event_ids})
    kind_for.update({oid: "ParameterPreset" for oid in this_plan_preset_ids})
    kind_for.update({oid: "GameParameter" for oid in this_plan_gp_ids})
    pending_ids: set[str] = set()
    for rel in files:
        key = str(rel).replace(chr(92), "/")
        guid = next((object_id for object_id in allowed_tombstone_ids if object_id in key.lower()), None)
        if guid is None or not key.lower().endswith(".xml"):
            return False
        kind = kind_for[guid]
        if kind.lower() not in key.lower():
            return False
        candidate = unsaved_root / Path(key)
        if not candidate.exists():
            candidate = unsaved_root / kind / (guid + ".xml")
        if not candidate.exists():
            return False
        body = candidate.read_text(encoding="utf-8", errors="replace")
        if "ObsoleteObject" not in body or guid.lower() not in body.lower():
            return False
        if body.count("<object class=") != 1:
            return False
        pending_ids.add(guid)
    if not event_ids.issubset(pending_ids):
        return False
    if this_plan_preset_ids and not this_plan_preset_ids.issubset(pending_ids):
        return False
    if pending_ids - allowed_tombstone_ids:
        return False
    reported = pending.get("reported_pending_files") or pending.get("kinds") or []
    allowed_kinds = {"Event"}
    if this_plan_preset_ids:
        allowed_kinds.update({"ParameterPreset", "GameParameter"})
    if reported and set(map(str, reported)) - allowed_kinds:
        return False
    return True



_APPLY_LOCK = threading.RLock()
_STAGE = "apply"
# FMOD can return from deleteObject/abortPlan before it serialises the matching
# tombstone into .unsaved/Metadata. Immediate verification therefore races the
# Authoring serializer and can briefly observe a false clean state. Wait a
# minimum grace period, then require several identical deep observations before
# deciding rollback/uncertainty.
_POST_WRITE_MIN_SETTLE_SECONDS = 1.0
_POST_WRITE_POLL_SECONDS = 0.1
_POST_WRITE_STABLE_SAMPLES = 3
_POST_WRITE_MAX_SECONDS = 3.0


def run_fmod_apply(
    adapter: Any,
    *,
    plan: dict[str, Any],
    confirm_project_path: str,
    dry_run: bool = True,
    ack_no_transaction: bool = False,
    ack_metadata_changes: bool = False,
    token: str | None = None,
    authorization_scope: dict[str, Any] | None = None,
    path_authorization_scope: dict[str, Any] | None = None,
    ack_external_path_changes: bool = False,
    abort_after_successful_readback: bool = False,
) -> dict[str, Any]:
    # All public creation goes through the same scope, identity, graph/Metadata
    # preimages, one-use token, complete readback and durable outcome pipeline.
    return _run_fmod_apply_pipeline(adapter, plan=plan, confirm_project_path=confirm_project_path,
        dry_run=dry_run, ack_no_transaction=ack_no_transaction, ack_metadata_changes=ack_metadata_changes,
        token=token, authorization_scope=authorization_scope, path_authorization_scope=path_authorization_scope,
        ack_external_path_changes=ack_external_path_changes,
        abort_after_successful_readback=abort_after_successful_readback)


def _run_fmod_apply_pipeline(
    adapter: Any, *, plan: dict[str, Any], confirm_project_path: str,
    dry_run: bool = True, ack_no_transaction: bool = False, ack_metadata_changes: bool = False,
    token: str | None = None, authorization_scope: dict[str, Any] | None = None,
    path_authorization_scope: dict[str, Any] | None = None, ack_external_path_changes: bool = False,
    abort_after_successful_readback: bool = False,
    expected_identity: dict[str, Any] | None = None,
) -> dict[str, Any]:
    from batchweaponiser.fmod.fmod_parameter_selector import validate_authorization_scope
    from batchweaponiser.fmod.fmod_path_execution import bind_path_execution

    with _APPLY_LOCK:
        # SDK validation does not protect internal callers or the Test drill.
        # Check before any live read, state initialization or token handling.
        if any(type(flag) is not bool for flag in (dry_run, ack_no_transaction, ack_metadata_changes, ack_external_path_changes, abort_after_successful_readback)):
            raise FmodApplyRefused("FMOD Apply flags must be explicit booleans")
        normalized = _normalized_plan(plan)
        from batchweaponiser.fmod.fmod_project_mixer import mixer_operations

        mixer = mixer_operations(normalized)
        if mixer:
            from batchweaponiser.mcp.fmod_project_mixer_apply import run_project_mixer_apply

            if path_authorization_scope is not None or ack_external_path_changes:
                raise FmodApplyRefused("Project mixer Apply does not accept path or external-change grants")
            return run_project_mixer_apply(adapter, normalized, mixer[0].type, confirmed=confirm_project_path,
                                           scope=authorization_scope, dry_run=dry_run, ack=ack_no_transaction,
                                           ack_metadata=ack_metadata_changes, token=token,
                                           abort=abort_after_successful_readback)
        from batchweaponiser.fmod.fmod_instance_limit_plan import has_instance_limit, has_legacy_instance_scalar
        if has_instance_limit(normalized) or has_legacy_instance_scalar(normalized):
            from batchweaponiser.fmod.fmod_adapter import FmodBackendAdapter
            from batchweaponiser.fmod.fmod_instance_limit_plan import bind_instance_limit_plan
            from batchweaponiser.fmod.fmod_instance_limit_resources import BoundedInstanceLimitClient
            from batchweaponiser.fmod.fmod_core import FmodStudioTcp
            from batchweaponiser.mcp.fmod_instance_limit_lifecycle import preview_instance_limit, run_instance_limit
            try:
                if (not isinstance(adapter, FmodBackendAdapter) or path_authorization_scope is not None
                        or ack_external_path_changes or abort_after_successful_readback
                        or has_legacy_instance_scalar(normalized)):
                    raise ValueError("An isolated physical instance plan and a typed FMOD adapter are required")
                bind_instance_limit_plan(normalized, authorization_scope)
            except ValueError as exc:
                raise FmodApplyRefused(str(exc), phase="physical_instance_public_dispatch",
                    confirmation=None, public_execution_qualified=False, writes_may_have_applied=False,
                    state_uncertain=False) from exc
            if not dry_run and not (ack_no_transaction and ack_metadata_changes and token):
                raise FmodApplyRefused("Physical Apply requires both acknowledgements and a preview token")
            if type(adapter.client) is FmodStudioTcp:
                adapter.client.connect()
                adapter = FmodBackendAdapter(BoundedInstanceLimitClient(adapter.client))
            identity = _live_identity(adapter)
            _confirm_path(confirm_project_path, identity["project_file"])
            execution, evidence = _instance_limit_execution_plan(adapter, normalized, authorization_scope, identity)
            from batchweaponiser.fmod.fmod_instance_limit_plan import require_instance_limit_build
            try:
                require_instance_limit_build(execution["instance_limit_execution"]["contract"])
            except ValueError as exc:
                raise FmodApplyRefused(str(exc)) from exc
            state = ProjectState.for_key(identity["project_key"]).ensure()
            # A native beginPlan cannot carry a contract larger than a single Studio frame.
            from batchweaponiser.fmod.fmod_core import OFFICIAL_UNFRAMED_EVAL_MAX_WIRE_BYTES
            contract = execution["instance_limit_execution"]["contract"]
            if (type(adapter.client) is BoundedInstanceLimitClient and not contract["no_op"]
                    and len(json.dumps(contract)) > OFFICIAL_UNFRAMED_EVAL_MAX_WIRE_BYTES):
                from .fmod_cap_cas import run_cap_cas
                return run_cap_cas(adapter, state, execution, identity, evidence, dry_run, token,
                                   ack_no_transaction, ack_metadata_changes)
            if dry_run:
                return preview_instance_limit(adapter, state, execution, identity,
                    ack_no_transaction=ack_no_transaction, ack_metadata_changes=ack_metadata_changes)
            return run_instance_limit(adapter, state, execution, identity, token=token)
        from batchweaponiser.fmod.fmod_automation_factories import (
            has_automation_factory_operation,
            automation_factory_plan_on_proved_surfaces,
            automation_factory_public_apply_refusal,
        )
        from batchweaponiser.fmod.fmod_modulator_factories import (
            has_modulator_factory_operation,
            modulator_factory_plan_on_proved_surfaces,
            modulator_factory_public_apply_refusal,
        )
        if has_modulator_factory_operation(normalized) and not dry_run:
            if not modulator_factory_plan_on_proved_surfaces(normalized):
                raise FmodApplyRefused(
                    modulator_factory_public_apply_refusal(),
                    phase="modulator_factory_recovery_unproved",
                    confirmation=None,
                    public_execution_qualified=False,
                    writes_may_have_applied=False,
                    state_uncertain=False,
                )
        if has_modulator_factory_operation(normalized) and dry_run and token is not None:
            raise FmodApplyRefused(
                "Official addModulator preview does not accept a write token",
                phase="modulator_factory_preview",
                public_execution_qualified=False,
                writes_may_have_applied=False,
                state_uncertain=False,
            )
        from batchweaponiser.fmod.fmod_sidechain_binding import (
            has_sidechain_input_operation,
            sidechain_input_plan_on_proved_surfaces,
            sidechain_input_public_apply_refusal,
        )
        if has_sidechain_input_operation(normalized) and not dry_run:
            if not sidechain_input_plan_on_proved_surfaces(normalized):
                raise FmodApplyRefused(
                    sidechain_input_public_apply_refusal(),
                    phase="sidechain_input_recovery_unproved",
                    confirmation=None,
                    public_execution_qualified=False,
                    writes_may_have_applied=False,
                    state_uncertain=False,
                )
        if has_sidechain_input_operation(normalized) and dry_run and token is not None:
            raise FmodApplyRefused(
                "Official sidechain input binding preview does not accept a write token",
                phase="sidechain_input_preview",
                public_execution_qualified=False,
                writes_may_have_applied=False,
                state_uncertain=False,
            )
        if has_automation_factory_operation(normalized) and not dry_run:
            # Unproved official-example surfaces stay refused before identity,
            # token handling, or writes. Event cascade is not a recovery proof.
            # Only the live-proved master mixer_group volume / Timeline or
            # official GameParameter curve surfaces may continue to the
            # official evaluate executor.
            if not automation_factory_plan_on_proved_surfaces(normalized):
                raise FmodApplyRefused(
                    automation_factory_public_apply_refusal(),
                    phase="automation_factory_recovery_unproved",
                    confirmation=None,
                    public_execution_qualified=False,
                    writes_may_have_applied=False,
                    state_uncertain=False,
                )
        if has_automation_factory_operation(normalized) and dry_run and token is not None:
            raise FmodApplyRefused(
                "Official automation factory preview does not accept a write token",
                phase="automation_factory_preview",
                public_execution_qualified=False,
                writes_may_have_applied=False,
                state_uncertain=False,
            )
        from batchweaponiser.fmod.fmod_automation_points import (
            has_automation_point_operation,
            automation_point_public_apply_allowed,
            automation_point_public_apply_refusal,
        )
        if has_automation_point_operation(normalized) and not dry_run:
            if not automation_point_public_apply_allowed(normalized):
                raise FmodApplyRefused(
                    automation_point_public_apply_refusal(),
                    phase="automation_point_recovery_unproved",
                    confirmation=None,
                    public_execution_qualified=False,
                    writes_may_have_applied=False,
                    state_uncertain=False,
                )
        if has_automation_point_operation(normalized) and dry_run and token is not None:
            raise FmodApplyRefused(
                "Official addAutomationPoint preview does not accept a write token",
                phase="automation_point_preview",
                public_execution_qualified=False,
                writes_may_have_applied=False,
                state_uncertain=False,
            )
        from batchweaponiser.fmod.fmod_parameter_conditions import (
            has_parameter_condition_operation,
            parameter_condition_plan_on_proved_surfaces,
            parameter_condition_public_apply_refusal,
        )
        if has_parameter_condition_operation(normalized) and not dry_run:
            if not parameter_condition_plan_on_proved_surfaces(normalized):
                raise FmodApplyRefused(
                    parameter_condition_public_apply_refusal(),
                    phase="parameter_condition_recovery_unproved",
                    confirmation=None,
                    public_execution_qualified=False,
                    writes_may_have_applied=False,
                    state_uncertain=False,
                )
        if has_parameter_condition_operation(normalized) and dry_run and token is not None:
            raise FmodApplyRefused(
                "Official addParameterCondition preview does not accept a write token",
                phase="parameter_condition_preview",
                public_execution_qualified=False,
                writes_may_have_applied=False,
                state_uncertain=False,
            )
        from batchweaponiser.fmod.fmod_event_game_parameter import (
            has_event_game_parameter_operation,
            event_local_parameter_plan_on_proved_surfaces,
            event_local_parameter_public_apply_refusal,
        )
        if has_event_game_parameter_operation(normalized) and not dry_run:
            if not event_local_parameter_plan_on_proved_surfaces(normalized):
                raise FmodApplyRefused(
                    event_local_parameter_public_apply_refusal(),
                    phase="event_local_parameter_recovery_unproved",
                    confirmation=None,
                    public_execution_qualified=False,
                    writes_may_have_applied=False,
                    state_uncertain=False,
                )
        if has_event_game_parameter_operation(normalized) and dry_run and token is not None:
            raise FmodApplyRefused(
                "Official Event.addGameParameter preview does not accept a write token",
                phase="event_local_parameter_preview",
                public_execution_qualified=False,
                writes_may_have_applied=False,
                state_uncertain=False,
            )
        from batchweaponiser.fmod.fmod_parameter_definition_plan import has_parameter_definition_operation
        if has_parameter_definition_operation(normalized):
            # Source dispatch goes through identity, scope, token, lease and the
            # existing coordinator. The production native addGameParameter port
            # remains unqualified; that is a later gate, not a pre-identity ban.
            if path_authorization_scope is not None or ack_external_path_changes:
                raise FmodApplyRefused(
                    "Parameter definition and path permissions cannot be mixed",
                    phase="parameter_definition_public_dispatch",
                    public_execution_qualified=False, native_qualified=False,
                    authoring_authorized=False, release_authorized=False,
                    writes_may_have_applied=False, state_uncertain=False,
                )
            from batchweaponiser.mcp.fmod_parameter_definition_lifecycle import run_parameter_definition_apply
            return run_parameter_definition_apply(
                adapter, plan=normalized, confirm_project_path=confirm_project_path,
                dry_run=dry_run, ack_no_transaction=ack_no_transaction,
                ack_metadata_changes=ack_metadata_changes, token=token,
                authorization_scope=authorization_scope,
                abort_after_successful_readback=abort_after_successful_readback is True)
        if (not dry_run and any(op.enabled and op.type == "add_timeline_event_instrument"
                                for op in normalized.operations)
                and not (ack_no_transaction and ack_metadata_changes)):
            raise FmodApplyRefused("EventSound creation execution requires both acknowledgements",
                phase="event_sound_creation_acknowledgements", writes_may_have_applied=False,
                state_uncertain=False)
        from batchweaponiser.fmod.fmod_event_reference_plan import has_event_reference_operation, validate_event_reference_operation_plan
        if has_event_reference_operation(normalized):
            if path_authorization_scope is not None or ack_external_path_changes:
                raise FmodApplyRefused("EventSound and path permissions cannot be mixed")
            if dry_run and token is not None:
                raise FmodApplyRefused("EventSound preview does not accept a write token")
            if not dry_run and (type(token) is not str or not token
                    or not ack_no_transaction or not ack_metadata_changes):
                raise FmodApplyRefused("EventSound execution requires a one-use token and both acknowledgements")
            # Reuse the full existing saved/clean/unique-bridge gate. A valid
            # read-only graph alone does not grant a writable project identity.
            identity = _live_identity(adapter)
            _confirm_path(confirm_project_path, identity["project_file"])
            execution, validated = _event_reference_execution_plan(adapter, normalized, authorization_scope, identity)
            if not dry_run or (ack_no_transaction and ack_metadata_changes):
                from batchweaponiser.mcp.fmod_event_reference_lifecycle import (
                    preview_prepared_event_reference, run_prepared_event_reference,
                )
                # Reuse the existing pinned state and project lease; never
                # initialize a caller-selected directory inside the project.
                state = ProjectState.for_key(identity['project_key'])
                if not state.root.is_dir():
                    raise FmodApplyRefused("Initialize this project's managed state through bridge lifecycle preview before EventSound execution")
                if dry_run:
                    result = preview_prepared_event_reference(adapter, state, execution, identity,
                        ack_no_transaction=ack_no_transaction, ack_metadata_changes=ack_metadata_changes)
                    result['public_dispatch_supported'] = True
                    return result
                return run_prepared_event_reference(adapter, state, execution, identity, token=token)
            return {"ok": True, "dry_run": True, "plan": execution, "confirmation": None,
                "required_write_gates": validated['required_write_gates'],
                "public_dispatch_supported": True,
                "next_step": "Review the exact contract and scope, then request an acknowledged dry-run to mint a separate one-use Apply token. No token was issued."}
        normalized_scope = validate_authorization_scope(normalized, authorization_scope)
        identity = _live_identity(adapter, expected=expected_identity)
        _confirm_path(confirm_project_path, identity["project_file"])
        if any(op.enabled and op.type in {"set_name", "move_object"} for op in normalized.operations):
            _validate(adapter, normalized, live=False)
        try:
            path_execution = bind_path_execution(adapter, normalized, path_authorization_scope, external_review=ack_external_path_changes)
            if path_execution and normalized_scope is not None:
                raise ValueError("Path and selector/reference scopes cannot be mixed")
        except ValueError as exc:
            raise FmodApplyRefused(str(exc), **_exception_details(exc)) from exc
        validation = _validate(adapter, normalized, live=True, path_execution=path_execution)
        if path_execution:
            _live_identity(adapter, expected=identity)
        from batchweaponiser.fmod.fmod_container_contract import bind_container_audio
        from batchweaponiser.fmod.fmod_container_preflight import bind_event_sound_baseline
        container_baseline = bind_event_sound_baseline(adapter, normalized, identity)
        if container_baseline is not None:
            _live_identity(adapter, expected=identity)
        from batchweaponiser.fmod.fmod_marker_tracks import bind_marker_hosts
        marker_hosts = bind_marker_hosts(adapter, normalized, identity)
        if marker_hosts:
            validation["marker_hosts"] = marker_hosts
            _live_identity(adapter, expected=identity)
        execution = _execution_plan(normalized, identity, validation, normalized_scope, path_execution,
                                    bind_container_audio(adapter, normalized), container_baseline,
                                    abort_after_successful_readback=abort_after_successful_readback)
        state = ProjectState.for_key(identity["project_key"]).ensure()
        state.record_project(
            workspace_id=identity["workspace_id"],
            project_file=identity["project_file"],
            project_name=Path(identity["project_file"]).stem,
            studio_version=identity["studio_version"],
        )
        if dry_run:
            return _preview(
                state,
                execution,
                identity,
                ack_no_transaction=ack_no_transaction,
                ack_metadata_changes=ack_metadata_changes,
            )
        completion = {}
        def perform(outcome):
            completion['outcome'] = outcome
            return _perform(adapter, state, execution, identity, token=token, outcome=outcome)
        try:
            return run_with_lease_report(
                ProjectMutationLease(state, stage=_STAGE),
                perform,
                lambda current, result: _publish_creation_completion(
                    state, current, result, completion['outcome'].get('verify_creation_handoff')),
            )
        except ProjectMutationBusy as exc:
            raise FmodApplyRefused(str(exc)) from exc


def _instance_limit_execution_plan(adapter, normalized, authorization_scope, identity):
    """Compile the positive physical lifecycle's complete reproducible preimage.

    Internal preparation only: no Token mint, state allocation, authoring or
    public dispatch. Return raw original evidence separately from canonical
    execution: fresh read nonces must not make unchanged Token plans unstable.
    """
    from batchweaponiser.fmod.fmod_instance_limit_plan import bind_instance_limit_plan
    from batchweaponiser.fmod.fmod_instance_limit_transaction import build_instance_limit_state_contract
    from batchweaponiser.fmod.fmod_instance_limit_metadata import prepare_instance_limit_metadata, verify_instance_limit_metadata
    from batchweaponiser.fmod.fmod_source_manifest import packaged_source_manifest
    from batchweaponiser.fmod.fmod_instance_limit_resources import instance_limit_resource_contract, require_instance_limit_resource_contract
    from batchweaponiser.fmod.fmod_event_reference_execution import validate_event_reference_source
    from batchweaponiser.mcp.fmod_event_reference_lifecycle import _layers
    bound = bind_instance_limit_plan(normalized, authorization_scope)
    resource_contract=instance_limit_resource_contract()
    project = Path(identity['project_file']).parent
    if (_path_key(identity['metadata_dir']) != _path_key(str(project/'Metadata'))
            or _path_key(identity['unsaved_metadata_dir']) != _path_key(str(project/'.unsaved/Metadata'))):
        raise FmodApplyRefused('Physical lifecycle Metadata locations must belong to its exact live project')
    _live_identity(adapter, expected=identity)
    sources = packaged_source_manifest()
    state = adapter.inspect_event_physical_state(bound['request']['event'], max_objects=10000)
    contract = build_instance_limit_state_contract(bound['request'], bound['authorization_scope'], state)
    hello = adapter.call_bridge('hello', {'client':'batchweaponiser-physical-preflight',
        'instanceLimitSessionKey':canonical_plan_hash({'id':normalized.id,'purpose':'read-only physical preparation'})}, kind='read')
    native = contract['project_identity']
    if (type(hello) is not dict or hello.get('sessionOpen') is not False
            or type(hello.get('project')) is not dict or type(hello.get('studio')) is not dict
            or hello['project'].get('filePath') != native['project_path']
            or hello['project'].get('workspaceId') != native['workspace_id']
            or hello.get('applicationPath') != native['application_path']
            or hello['studio'].get('text') != native['studio_version']
            or type(hello['studio'].get('buildNumber')) is not int
            or hello['studio']['buildNumber'] != native['build_number']
            or _path_key(native['project_path']) != _path_key(identity['project_file'])
            or native['workspace_id'] != identity['workspace_id']
            or tuple(native['version_tuple']) != tuple(identity['version_tuple'])):
        raise FmodApplyRefused('Physical fixed state and original literal Bridge/project identity disagree',
            physical_state=deepcopy(state), bridge_hello=deepcopy(hello))
    validate_event_reference_source(hello.get('sourceFile'), hello.get('sourceLoad'))
    before, pending, pending_dirs, saved_dirs = _layers(identity['project_file'])
    if pending or pending_dirs:
        raise FmodApplyRefused('Physical execution preparation requires empty pending Metadata')
    metadata = prepare_instance_limit_metadata(contract, state, before)
    execution = _execution_plan(normalized, identity, {'status':'validated','errors':[],'warnings':[]},
        bound['authorization_scope'])
    execution['instance_limit_execution'] = {'operation_id':bound['operation_id'], 'contract':contract,
        'resource_contract':resource_contract,
        'metadata_contract':metadata, 'sources':sources, 'saved_metadata_directories':saved_dirs,
        'source_file':hello['sourceFile'], 'source_load':deepcopy(hello.get('sourceLoad')),
        'native_qualified':False, 'public_execution_qualified':False}
    execution['declared_targets'] = bound['declared_targets']
    # Evidence collection itself may be slow: independently prove unchanged
    # whole fixed state, both Metadata layers/topology, source and identity.
    after_state = adapter.inspect_event_physical_state(bound['request']['event'], max_objects=10000)
    if build_instance_limit_state_contract(bound['request'], bound['authorization_scope'], after_state) != contract:
        raise FmodApplyRefused('Physical original state changed during complete execution-plan assembly',
            before_state=state, after_state=after_state)
    saved, pending, current_dirs, current_saved_dirs = _layers(identity['project_file'])
    verify_instance_limit_metadata(contract, state, metadata, before, saved, pending, restoring=True)
    if current_dirs or current_saved_dirs != saved_dirs or packaged_source_manifest() != sources:
        raise FmodApplyRefused('Physical Metadata topology or packaged sources changed during preparation')
    _live_identity(adapter, expected=identity)
    final_hello = adapter.call_bridge('hello', {'client':'batchweaponiser-physical-preflight',
        'instanceLimitSessionKey':canonical_plan_hash({'id':normalized.id,'purpose':'read-only physical preparation'})}, kind='read')
    if final_hello != hello:
        raise FmodApplyRefused('Physical complete literal handshake changed during preparation',
            before_hello=hello, after_hello=final_hello)
    dirty=_live_dirty_state(adapter)
    if dirty['dirty']:
        raise FmodApplyRefused('Physical dirty state changed during complete preparation',dirty_state=deepcopy(dirty))
    settlement_identity=_live_identity(adapter,expected=identity)
    if packaged_source_manifest()!=sources:
        raise FmodApplyRefused('Physical sources changed during dirty evidence capture')
    try:require_instance_limit_resource_contract(resource_contract)
    except ValueError as invalid:
        raise FmodApplyRefused(str(invalid),phase='physical_resource_binding',
            observed_resource_contract=deepcopy(resource_contract)) from invalid
    execution['plan_hash'] = canonical_plan_hash(execution)
    return execution, {'state':state,'metadata_content':before,'hello':hello,
        'dirty_state':deepcopy(dirty),'settlement_identity':deepcopy(settlement_identity)}


def _event_reference_execution_plan(adapter, normalized, authorization_scope, identity):
    """Same complete binding for public read-only preview and internal executor.

    Public EventSound retarget dispatch uses this binding with the dedicated
    acknowledged Token/lease lifecycle; it never uses the generic setter route.
    """
    from batchweaponiser.fmod.fmod_event_reference_plan import validate_event_reference_operation_plan
    from batchweaponiser.fmod.fmod_source_sync import _root, _scan
    validated = validate_event_reference_operation_plan(normalized, authorization_scope, adapter)
    _live_identity(adapter, expected=identity)
    execution = _execution_plan(normalized, identity, {'status':'validated', 'errors':[], 'warnings':[]},
        validated['authorization_scope'])
    execution['event_reference_execution'] = validated['event_reference_execution']
    execution['declared_targets'] = validated['event_reference_execution']['declared_guids']
    execution['apply_supported'] = True
    def directories():
        return _scan(_root(identity['metadata_dir']), {'entries':10000, 'bytes':16 * 1024**2})['directories']
    execution['event_reference_metadata_directories'] = directories()
    from batchweaponiser.fmod.fmod_event_reference_execution import validate_event_reference_source
    hello = adapter.bridge_hello(client='batchweaponiser-mcp-event-reference')
    source_file = hello['sourceFile']
    source_load = deepcopy(hello.get('sourceLoad'))
    validate_event_reference_source(source_file, source_load)
    execution['event_reference_source_file'] = source_file
    execution['event_reference_source_load'] = source_load
    refreshed = validate_event_reference_operation_plan(normalized, authorization_scope, adapter)
    if refreshed['event_reference_execution'] != execution['event_reference_execution']:
        raise FmodApplyRefused('EventSound evidence changed during execution-plan assembly')
    _metadata_fingerprint_for_execution(execution, identity)
    if directories() != execution['event_reference_metadata_directories']:
        raise FmodApplyRefused('EventSound saved Metadata directory topology changed during plan assembly')
    _live_identity(adapter, expected=identity)
    hello = adapter.bridge_hello(client='batchweaponiser-mcp-event-reference')
    if ('sourceFile' not in hello or hello['sourceFile'] != source_file
            or hello.get('sourceLoad') != source_load):
        raise FmodApplyRefused('EventSound Bridge source provenance changed during plan assembly')
    execution['plan_hash'] = canonical_plan_hash(execution)
    return execution, validated


def _normalized_plan(value: dict[str, Any]) -> OperationPlan:
    plan = normalize_plan(value)
    if plan.target != "fmod":
        raise FmodApplyRefused("FMOD Apply requires plan.target='fmod'.")
    data = plan.to_dict()
    data["operations"] = normalize_fmod_operations(data["operations"])
    normalized = normalize_plan(data)
    if not any(op.enabled for op in normalized.operations):
        raise FmodApplyRefused("The FMOD plan has no enabled operations.")
    return normalized


def _validate(adapter: Any, plan: OperationPlan, *, live: bool, path_execution: dict | None = None) -> dict[str, Any]:
    from batchweaponiser.fmod.fmod_parameter_selector import validate_selector_semantics, validate_selector_live
    from batchweaponiser.fmod.fmod_path_execution import path_validation_plan
    plan = path_validation_plan(plan, path_execution)

    try:
        validate_selector_semantics(plan)
        if live:
            validate_selector_live(adapter, plan)
    except ValueError as exc:
        raise FmodApplyRefused(str(exc)) from exc
    errors: list[str] = []
    warnings: list[str] = []
    prior_refs: set[str] = set()
    from batchweaponiser.fmod.fmod_validation_projection import projection_for_plan
    projection = projection_for_plan(adapter, plan) if live and path_execution is None else None
    for op in plan.operations:
        op.errors.clear()
        op.warnings.clear()
        if not op.enabled:
            op.status = "skipped"
            continue
        offline_errors, offline_warnings = adapter.validate_operation_offline(op, prior_refs)
        op.errors.extend(item for item in offline_errors if item not in op.errors)
        op.warnings.extend(item for item in offline_warnings if item not in op.warnings)
        if live and not op.errors:
            if path_execution and op.type == 'verify':
                from batchweaponiser.fmod.fmod_path_postconditions import evaluate_path_postcondition
                try:
                    evaluate_path_postcondition(path_execution['postcondition_namespace'], op.data)
                    live_errors, live_warnings = [], []
                except ValueError as exc:
                    live_errors, live_warnings = [str(exc)], []
            else:
                live_errors, live_warnings = (projection.validate(op, prior_refs) if projection
                                             else adapter.validate_operation_live(op, prior_refs))
            op.errors.extend(item for item in live_errors if item not in op.errors)
            op.warnings.extend(item for item in live_warnings if item not in op.warnings)
        op.status = "failed" if op.errors else "validated"
        if not op.errors:
            prior_refs.update(adapter.projected_result_refs(op))
        errors.extend(op.id + ": " + item for item in op.errors)
        warnings.extend(op.id + ": " + item for item in op.warnings)
    if errors:
        details = {'errors': errors}
        if projection is not None:
            try:
                details['postcondition_projection'] = projection.report()
            except Exception as exc:
                details['projection_observation_error'] = {'type': type(exc).__name__, 'message': str(exc)}
        raise FmodApplyRefused("FMOD plan validation failed.", **details)
    result = {"status": "validated", "errors": errors, "warnings": warnings}
    if projection is not None:
        try:
            result['postcondition_projection'] = projection.report()
        except Exception as exc:
            raise FmodApplyRefused(
                'FMOD ordered validation could not confirm its final live baseline.',
                projection_observation_error={
                    'type': type(exc).__name__, 'message': str(exc),
                    'details': _exception_details(exc),
                },
            ) from exc
    return result


def _execution_plan(
    plan: OperationPlan,
    identity: dict[str, Any],
    validation: dict[str, Any],
    authorization_scope: dict[str, Any] | None = None,
    path_execution: dict[str, Any] | None = None,
    container_audio_bindings: dict[str, str] | None = None,
    container_baseline: dict[str, Any] | None = None,
    abort_after_successful_readback: bool = False,
) -> dict[str, Any]:
    this_plan_fade_types = {
        "set_this_plan_fade_in_curve", "set_this_plan_fade_out_curve",
        "official_delete_this_plan_fade_objects",
    }
    if any(op.enabled and op.type in this_plan_fade_types for op in plan.operations):
        from batchweaponiser.fmod.fmod_fade_curves import (
            this_plan_fade_public_apply_allowed, this_plan_fade_public_write_refusal,
        )
        # official_delete_this_plan_fade_objects stays refused (crash 149).
        # Official child-object delete stays refused (crash 149). This-plan
        # ProgrammerSound fade-in/out with official finite curveShape or length 0
        # plus Event-only delete may mint a token. Length 0 is not object recovery.
        # General existing-object fade apply stays closed.
        if this_plan_fade_public_apply_allowed(plan) is not True:
            raise FmodApplyRefused(this_plan_fade_public_write_refusal(
                loaded_bridge_sha256=(identity or {}).get("bridge_source_sha256"),
            ))
    requested_imports = {
        op.id: (op.data["source_file"], normalize_asset_subdir(op.data.get("asset_subdir", "")))
        for op in plan.operations if op.enabled and op.type == "import_audio" and authorization_scope is not None
    }
    filesystem = _filesystem_binding(plan, identity)
    if requested_imports:
        # Python already checked the original request against the independent
        # scope. Give the Bridge the exact same canonical spelling as the
        # byte- and identity-bound dispatch. Changes beyond native separators
        # or lexical path formatting must be reviewed as a fresh source grant.
        canonical_sources = {}
        for source in filesystem["sources"]:
            grant = requested_imports[source["operation_id"]]
            requested = Path(grant[0])
            if ".." in requested.parts or str(requested) != source["source_file"]:
                raise FmodApplyRefused("Use the exact canonical WAV path in the classified import and its authorization_scope.",
                                       operation_id=source["operation_id"])
            canonical_sources[grant] = source["source_file"]
        imports = {
            (canonical_sources.get((row["source_file"], row["asset_subdir"]), row["source_file"]), row["asset_subdir"])
            for row in authorization_scope["imports"]
        }
        authorization_scope = {**authorization_scope, "imports": [
            {"source_file": source_file, "asset_subdir": subdir} for source_file, subdir in sorted(imports)
        ]}
    metadata = fingerprint_tree(
        Path(identity["metadata_dir"]), patterns=("**/*",), deep=True
    )
    data = plan.to_dict()
    declared = sorted(
        {
            str(ref)
            for op in plan.operations
            if op.enabled
            for ref in (op.data.get("declared_targets") or [])
        }
    )
    data.update(
        {
            "action": "apply",
            "declared_targets": declared,
            "runtime_identity": {
                "project_file": identity["project_file"],
                "workspace_id": identity["workspace_id"],
                "project_key": identity["project_key"],
                "studio_version": identity["studio_version"],
                "version_tuple": list(identity["version_tuple"]),
                "bridge_version": identity["bridge_version"],
                "bridge_schema": identity["bridge_schema"],
                "bridge_source_sha256": identity["bridge_source_sha256"],
            },
            "safety": {
                "dirty_state_required": True,
                "metadata_snapshot_required": True,
                "metadata_deep_hash_required": True,
                "metadata_preview_binding_required": True,
                "identity_rechecks_required": True,
                "zero_metadata_exemptions": True,
                "rollback_only_created_objects": True,
                "assets_deep_hash_required": bool(filesystem["touches_assets"]),
                **({"abort_after_successful_readback": True} if abort_after_successful_readback is True else {}),
            },
            "filesystem": filesystem,
            "metadata_before": _fingerprint_summary(metadata),
            "validation": validation,
            "authorization_scope": authorization_scope,
        }
    )
    if path_execution is not None:
        data["path_execution"] = path_execution
        data["declared_targets"] = path_execution["declared_guids"]
        assets = _fingerprint_asset_tree(Path(identity["assets_dir"]))
        _require_plain_asset_tree(assets)
        data["path_assets_before"] = assets
    if any(op.enabled and op.type == "create_timeline_track" for op in plan.operations):
        from batchweaponiser.fmod.fmod_parameter_conditions import (
            has_parameter_condition_operation,
            parameter_condition_plan_on_proved_surfaces,
        )
        playlist_contract = any(
            op.enabled and op.type in {
                "add_playlist_single_sound",
                "initialize_playlist_weights",
                "set_playlist_weights",
            }
            for op in plan.operations
        )
        data["container_audio_bindings"] = container_audio_bindings or {}
        # An empty this-plan MultiSound used only as a proved Triggerable host
        # is not a playlist/container contract and cannot satisfy that readback.
        from batchweaponiser.fmod.fmod_modulator_factories import (
            has_modulator_factory_operation,
            modulator_factory_plan_on_proved_surfaces,
        )
        proved_host_without_playlist = (
            (
                has_parameter_condition_operation(plan)
                and parameter_condition_plan_on_proved_surfaces(plan) is True
            )
            or (
                has_modulator_factory_operation(plan)
                and modulator_factory_plan_on_proved_surfaces(plan) is True
            )
        )
        if playlist_contract or not proved_host_without_playlist:
            data["safety"]["container_final_readback_required"] = True
    if any(op.enabled and op.type == "add_event_plugin_effect" for op in plan.operations):
        data["safety"]["plugin_effect_final_readback_required"] = True
        data.setdefault("qualification", {})
        data["qualification"].update({
            "plugin_effect_creation": "new_event_master_chain",
            "public_apply_supported": True,
            "runtime_qualified": False,
        })
    if any(op.enabled and op.type == "add_event_builtin_effect" for op in plan.operations):
        data["safety"]["builtin_effect_final_readback_required"] = True
        data.setdefault("qualification", {})
        data["qualification"].update({
            "builtin_effect_creation": "new_event_master_chain_addEffect",
            "public_apply_supported": True,
            "runtime_qualified": False,
        })
    if any(op.enabled and op.type == "create_return_track" for op in plan.operations):
        data["safety"]["return_track_final_readback_required"] = True
        data.setdefault("qualification", {})
        data["qualification"].update({
            "return_track_creation": "new_event_addReturnTrack",
            "public_apply_supported": True,
            "runtime_qualified": False,
        })
    if any(op.enabled and op.type in {
        "create_marker_track", "add_named_marker", "add_loop_region",
        "add_sustain_point", "add_transition_marker", "add_transition_region",
    } for op in plan.operations):
        data["safety"]["marker_final_readback_required"] = True
        data.setdefault("qualification", {})
        data["qualification"].update({
            "marker_creation": ("existing_event_addMarkerTrack" if validation.get("marker_hosts")
                                else "new_event_addMarkerTrack_factories"),
            "public_apply_supported": True,
            "runtime_qualified": False,
        })
    if any(op.enabled and op.type == "add_project_tag" for op in plan.operations):
        tag_ops = [op for op in plan.operations if op.enabled and op.type == "add_project_tag"]
        if len(tag_ops) != 1:
            raise FmodApplyRefused("Exactly one enabled add_project_tag is required so the reviewed Tag namespace CAS stays unique")
        data["safety"]["project_tag_final_readback_required"] = True
        data.setdefault("qualification", {})
        data["qualification"].update({
            "project_tag_creation": "workspace_addTag_new_name_only",
            "public_apply_supported": True,
            "runtime_qualified": False,
        })
    this_plan_fade_types = {
        "set_this_plan_fade_in_curve", "set_this_plan_fade_out_curve",
        "official_delete_this_plan_fade_objects",
    }
    if any(op.enabled and op.type in this_plan_fade_types for op in plan.operations):
        from batchweaponiser.fmod.fmod_fade_curves import (
            FADE_METHODS,
            THIS_PLAN_FADE_EVENT_DELETE_SCOPES,
            proved_this_plan_fade_surface,
            this_plan_fade_public_apply_allowed,
            this_plan_fade_public_write_refusal,
        )
        if this_plan_fade_public_apply_allowed(plan) is not True:
            raise FmodApplyRefused(this_plan_fade_public_write_refusal(
                loaded_bridge_sha256=(identity or {}).get("bridge_source_sha256"),
            ))
        fade_ops = [
            op for op in plan.operations
            if op.enabled and op.type in {"set_this_plan_fade_in_curve", "set_this_plan_fade_out_curve"}
        ]
        scopes = [proved_this_plan_fade_surface(op, plan=plan) for op in fade_ops]
        methods = []
        for typ, method in (("set_this_plan_fade_in_curve", FADE_METHODS["in"]),
                            ("set_this_plan_fade_out_curve", FADE_METHODS["out"])):
            if any(op.type == typ for op in fade_ops):
                methods.append(method)
        unique_scopes = [scope for scope in scopes if scope in THIS_PLAN_FADE_EVENT_DELETE_SCOPES]
        data.setdefault("qualification", {})
        data["qualification"].update({
            "this_plan_fade_creation": "official_20314_" + "_".join(methods) + "_this_plan_programmersound_only",
            "public_apply_supported": True,
            "fade_event_delete_recovery_proved": False,
            "this_plan_fade_surface_recovery_proved": True,
            "this_plan_fade_recovery_scope": unique_scopes[0] if len(set(unique_scopes)) == 1 else unique_scopes,
            "runtime_qualified": False,
            "live_contract_pending": False,
            "general_fade_apply_supported": False,
        })
    if any(op.enabled and op.type == "add_timeline_event_instrument" for op in plan.operations):
        if container_baseline is None:
            raise FmodApplyRefused("EventSound requires a complete existing reachable graph preflight")
        data["event_sound_baseline"] = container_baseline
        data["qualification"] = {"event_sound_creation": "new_only_authoring", "public_apply_supported": True,
                                 "runtime_qualified": False}
        data["safety"]["event_sound_target_and_inverse_readback_required"] = True
    from batchweaponiser.fmod.fmod_automation_factories import (
        has_automation_factory_operation,
        automation_factory_plan_on_proved_surfaces,
    )
    from batchweaponiser.fmod.fmod_modulator_factories import (
        has_modulator_factory_operation,
        modulator_factory_plan_on_proved_surfaces,
    )
    from batchweaponiser.fmod.fmod_parameter_conditions import (
        has_parameter_condition_operation,
        parameter_condition_plan_on_proved_surfaces,
    )
    if has_automation_factory_operation(plan):
        proved = automation_factory_plan_on_proved_surfaces(plan) is True
        data.setdefault("qualification", {})
        data["qualification"].update({
            "automation_factory_creation": "official_20314_this_plan_new_event_only",
            "public_apply_supported": proved,
            "automation_factory_recovery_proved": False,
            "automation_factory_surface_recovery_proved": proved,
            "automation_factory_recovery_scope": (
                "master_mixer_group_volume_and_this_plan_timeline_curve" if proved else None
            ),
            "runtime_qualified": False,
            "live_contract_pending": not proved,
        })
    if has_modulator_factory_operation(plan):
        proved = modulator_factory_plan_on_proved_surfaces(plan) is True
        data.setdefault("qualification", {})
        data["qualification"].update({
            "modulator_factory_creation": "official_20314_addModulator_this_plan_sound_only",
            "public_apply_supported": proved,
            "modulator_factory_recovery_proved": False,
            "modulator_factory_surface_recovery_proved": proved,
            "modulator_factory_recovery_scope": (
                "this_plan_timeline_multi_sound_randomizer_volume_sidechain_volume_autopitch_pitch"
                if proved else None
            ),
            "runtime_qualified": False,
            "live_contract_pending": not proved,
        })
    if has_parameter_condition_operation(plan):
        proved = parameter_condition_plan_on_proved_surfaces(plan) is True
        data.setdefault("qualification", {})
        data["qualification"].update({
            "parameter_condition_creation": "official_20314_addParameterCondition_this_plan_triggerable_only",
            "public_apply_supported": proved,
            "parameter_condition_recovery_proved": False,
            "parameter_condition_surface_recovery_proved": proved,
            "parameter_condition_recovery_scope": (
                "this_plan_loop_region_parameter_preset" if proved else None
            ),
            "runtime_qualified": False,
            "live_contract_pending": not proved,
        })
    if validation.get("marker_hosts") and has_parameter_condition_operation(plan):
        data["qualification"].update({
            "parameter_condition_surface_recovery_proved": False,
            "parameter_condition_recovery_scope": None,
            "live_contract_pending": True,
        })
    from batchweaponiser.fmod.fmod_event_game_parameter import (
        has_event_game_parameter_operation,
        event_local_parameter_plan_on_proved_surfaces,
    )
    if has_event_game_parameter_operation(plan):
        proved = event_local_parameter_plan_on_proved_surfaces(plan) is True
        data.setdefault("qualification", {})
        data["qualification"].update({
            "event_local_parameter_creation": "official_20314_event_addGameParameter_this_plan_user_continuous",
            "public_apply_supported": proved and data["qualification"].get("public_apply_supported", True) is True,
            "event_local_parameter_recovery_proved": False,
            "event_local_parameter_surface_recovery_proved": proved,
            "event_local_parameter_recovery_scope": (
                "this_plan_parameter_preset_deleteObject_then_event" if proved else None
            ),
            "event_delete_does_not_remove_preset": True,
            "runtime_qualified": False,
            "live_contract_pending": not proved,
        })
    data["plan_hash"] = canonical_plan_hash(data)
    return data


def _filesystem_binding(plan: OperationPlan, identity: dict[str, Any]) -> dict[str, Any]:
    """Bind every import source and the complete Assets tree to this preview.

    FMOD first copies imported files into the root audio bin; the reviewed bridge
    may then move each one to an explicit portable Assets-relative path. We
    refuse exact destination collisions, symlinks and filesystem ambiguity, and
    deep-hash both files and directory topology so a concurrent or unrelated
    write makes the token stale before it can be spent.
    """
    imports = [op for op in plan.operations if op.enabled and op.type == "import_audio"]
    if not imports:
        return {
            "touches_assets": False,
            "assets_root": identity["assets_dir"],
            "assets_before": None,
            "sources": [],
            "expected_outputs": {},
            "expected_directories": [],
        }

    assets_dir = Path(identity["assets_dir"])
    if assets_dir.exists() and not assets_dir.is_dir():
        raise FmodApplyRefused("The live project's Assets path is not a directory.")
    if not assets_dir.exists() and not assets_dir.parent.is_dir():
        raise FmodApplyRefused("The live project's parent directory is unavailable.")
    before = _fingerprint_asset_tree(assets_dir)
    _require_plain_asset_tree(before)
    sources: list[dict[str, Any]] = []
    expected: dict[str, str] = {}
    seen_destinations: set[str] = set()
    existing_file_keys = {
        str(item).casefold() for item in (before.get("files") or {}).keys()
    }
    existing_directories = {
        str(item).casefold(): str(item) for item in before.get("directories") or []
    }
    for op in imports:
        source = Path(str(op.data.get("source_file") or ""))
        if not source.is_absolute() or source.suffix.lower() != ".wav" or not source.is_file():
            raise FmodApplyRefused(
                "Each import_audio source_file must be an existing absolute .wav file.",
                operation_id=op.id,
                source_file=str(source),
            )
        source = source.resolve(strict=True)
        try:
            rel = asset_relative_path(source.name, op.data.get("asset_subdir", ""))
        except ValueError as exc:
            raise FmodApplyRefused(str(exc), operation_id=op.id) from exc
        destination_key = rel.casefold()
        if destination_key in seen_destinations:
            raise FmodApplyRefused(
                "Two import sources have the same Assets-relative destination; refusing an ambiguous import.",
                destination=rel,
            )
        seen_destinations.add(destination_key)
        if destination_key in existing_file_keys:
            raise FmodApplyRefused(
                "The requested FMOD Assets destination already exists by case-insensitive identity; refusing to overwrite or deduplicate it.",
                operation_id=op.id,
                destination=rel,
            )
        root_import_key = source.name.casefold()
        if "/" in rel and root_import_key in existing_file_keys:
            raise FmodApplyRefused(
                "FMOD imports into the root audio bin before classification, and that transient root destination already exists; refusing to invoke Studio's collision policy.",
                operation_id=op.id,
                transient_destination=source.name,
                destination=rel,
            )
        parent_parts = rel.split("/")[:-1]
        for index in range(1, len(parent_parts) + 1):
            parent_rel = "/".join(parent_parts[:index])
            parent_key = parent_rel.casefold()
            if parent_key in existing_file_keys:
                raise FmodApplyRefused(
                    "A requested Assets directory is occupied by a file; refusing an ambiguous classified import.",
                    operation_id=op.id,
                    directory=parent_rel,
                )
            actual_directory = existing_directories.get(parent_key)
            if actual_directory is not None and actual_directory != parent_rel:
                raise FmodApplyRefused(
                    "A requested Assets directory differs only by case from an existing directory; refusing a platform-dependent path.",
                    operation_id=op.id,
                    directory=parent_rel,
                    existing_directory=actual_directory,
                )
        destination = assets_dir.joinpath(*rel.split("/"))
        if destination.exists() or destination.is_symlink():
            raise FmodApplyRefused(
                "The requested FMOD Assets destination already exists; refusing to overwrite or deduplicate it.",
                operation_id=op.id,
                destination=str(destination),
            )
        from batchweaponiser.fmod.fmod_source_sync import _read_file
        try:
            observation = _read_file(source, {"bytes": source.stat().st_size})
        except (OSError, ValueError) as exc:
            raise FmodApplyRefused(
                "Import source could not be observed completely with stable file/ancestor identity.",
                phase="import_source_observation", operation_id=op.id, source_file=str(source),
                cause_type=type(exc).__name__, cause_message=str(exc),
                cause_details=_exception_details(exc),
            ) from exc
        digest = observation["sha256"]
        op.data["source_file"] = str(source)
        op.data["source_sha256"] = digest
        op.data["source_observation"] = deepcopy(observation)
        op.data["expected_asset_rel"] = rel
        sources.append(
            {
                "operation_id": op.id,
                "source_file": str(source),
                "sha256": digest,
                "size": observation["size"],
                "observation": observation,
                "expected_asset_rel": rel,
                "transient_root_rel": source.name,
            }
        )
        expected[rel] = digest
    existing_directory_keys = set(existing_directories)
    wanted_directories: set[str] = set()
    for rel in expected:
        parts = rel.split("/")[:-1]
        for index in range(1, len(parts) + 1):
            wanted_directories.add("/".join(parts[:index]))
    planned_files_by_key = {item.casefold(): item for item in expected}
    planned_directories_by_key: dict[str, str] = {}
    for directory in sorted(wanted_directories):
        key = directory.casefold()
        if key in planned_files_by_key:
            raise FmodApplyRefused(
                "One planned Asset destination is also another destination's parent directory; refusing a structurally ambiguous batch.",
                file=planned_files_by_key[key],
                directory=directory,
            )
        prior = planned_directories_by_key.get(key)
        if prior is not None and prior != directory:
            raise FmodApplyRefused(
                "Two planned Assets directories differ only by case; refusing a platform-dependent batch.",
                directory=directory,
                conflicting_directory=prior,
            )
        planned_directories_by_key[key] = directory
    missing_directories = sorted(
        item for item in wanted_directories if item.casefold() not in existing_directory_keys
    )
    if missing_directories:
        raise FmodApplyRefused(
            "Classified FMOD AssetFolders must already exist before preview; the MCP will not synthesize or adopt missing folders.",
            missing_directories=missing_directories,
        )
    return {
        "touches_assets": True,
        "assets_root": str(assets_dir),
        "assets_before": _fingerprint_summary(before),
        "sources": sources,
        "expected_outputs": expected,
        # All classified folders are required to pre-exist in both the
        # filesystem fingerprint and Studio's Asset model. Therefore a
        # successful Apply may add files, but never directory topology.
        "expected_directories": [],
    }


def _fingerprint_asset_tree(root: str | Path) -> dict[str, Any]:
    """Deep-hash Assets without ever following a symlink or junction entry."""
    base = Path(root)
    result: dict[str, Any] = {
        "root": base.as_posix(),
        "exists": base.is_dir() and not _is_link_or_junction(base),
        "policy": {"deep": True, "patterns": ["**/*"]},
        "files": {},
        "directories": [],
        "symlinks": {},
        "special_entries": [],
    }
    if _is_link_or_junction(base):
        result["symlinks"]["."] = os.readlink(base)
        return result
    if not base.is_dir():
        return result
    stack = [base]
    while stack:
        directory = stack.pop()
        with os.scandir(directory) as entries:
            for entry in entries:
                path = Path(entry.path)
                rel = path.relative_to(base).as_posix()
                if _is_link_or_junction(path):
                    result["symlinks"][rel] = os.readlink(path)
                elif entry.is_dir(follow_symlinks=False):
                    result["directories"].append(rel)
                    stack.append(path)
                elif entry.is_file(follow_symlinks=False):
                    stat = entry.stat(follow_symlinks=False)
                    result["files"][rel] = {
                        "rel": rel,
                        "size": stat.st_size,
                        "mtime_ns": stat.st_mtime_ns,
                        "sha256": sha256_file(path),
                    }
                else:
                    result["special_entries"].append(rel)
    result["directories"].sort()
    result["special_entries"].sort()
    result["count"] = len(result["files"])
    return result


def _is_link_or_junction(path: Path) -> bool:
    junction_check = getattr(path, "is_junction", None)
    return bool(path.is_symlink() or (callable(junction_check) and junction_check()))


def _require_plain_asset_tree(value: dict[str, Any]) -> None:
    if value.get("symlinks") or value.get("special_entries"):
        raise FmodApplyRefused(
            "FMOD Assets contains a symlink, junction, or special entry; refusing a classified import.",
            symlinks=sorted((value.get("symlinks") or {}).keys()),
            special_entries=list(value.get("special_entries") or []),
        )


def _diff_asset_fingerprints(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    diff = diff_fingerprints(before, after)
    before_dirs = set(before.get("directories") or [])
    after_dirs = set(after.get("directories") or [])
    before_links = before.get("symlinks") or {}
    after_links = after.get("symlinks") or {}
    before_special = set(before.get("special_entries") or [])
    after_special = set(after.get("special_entries") or [])
    diff.update(
        {
            "added_directories": sorted(after_dirs - before_dirs),
            "removed_directories": sorted(before_dirs - after_dirs),
            "symlinks_changed": before_links != after_links,
            "special_entries_changed": before_special != after_special,
        }
    )
    diff["identical"] = bool(
        diff["identical"]
        and not diff["added_directories"]
        and not diff["removed_directories"]
        and not diff["symlinks_changed"]
        and not diff["special_entries_changed"]
    )
    return diff


def _fingerprint_digest(value: dict[str, Any]) -> str:
    payload = {
        "exists": value.get("exists"),
        "policy": value.get("policy"),
        "files": value.get("files") or {},
        "directories": value.get("directories") or [],
        "symlinks": value.get("symlinks") or {},
        "special_entries": value.get("special_entries") or [],
    }
    raw = json.dumps(payload, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _fingerprint_summary(value: dict[str, Any] | None) -> dict[str, Any] | None:
    if value is None:
        return None
    return {
        "root": value.get("root"),
        "policy": value.get("policy"),
        "count": len(value.get("files") or {}),
        "directory_count": len(value.get("directories") or []),
        "digest": _fingerprint_digest(value),
    }


def _require_import_source_observation(path, expected, *, operation_id=None):
    from batchweaponiser.fmod.fmod_source_sync import _read_file
    if (type(expected) is not dict or set(expected)!={"size","sha256","identity"}
            or type(expected.get("size")) is not int or expected["size"]<0
            or type(expected.get("identity")) is not list or not expected["identity"]):
        raise FmodApplyRefused("Import source requires its complete preview observation; preview again.",
            operation_id=operation_id,source_file=str(path))
    try:
        current=_read_file(path,{"bytes":expected["size"]})
    except (OSError,ValueError) as exc:
        raise FmodApplyRefused("The reviewed import source could not be read with stable identity; preview again.",
            operation_id=operation_id,source_file=str(path),cause_type=type(exc).__name__,cause_message=str(exc)) from exc
    if current!=expected:
        raise FmodApplyRefused("The reviewed import source bytes or file identity changed; preview again.",
            phase="import_source_observation_cas",operation_id=operation_id,source_file=str(path),
            expected_observation=deepcopy(expected),current_observation=current)
    return current


def _assets_fingerprint_for_execution(
    execution: dict[str, Any], identity: dict[str, Any]
) -> dict[str, Any] | None:
    filesystem = execution.get("filesystem") or {}
    if not filesystem.get("touches_assets"):
        return None
    current = _fingerprint_asset_tree(Path(identity["assets_dir"]))
    _require_plain_asset_tree(current)
    expected = filesystem.get("assets_before") or {}
    if _fingerprint_digest(current) != str(expected.get("digest") or ""):
        raise FmodApplyRefused("The FMOD Assets tree changed after preview; preview again.")
    for source in filesystem.get("sources") or []:
        path = Path(str(source.get("source_file") or ""))
        _require_import_source_observation(path,source.get("observation"),operation_id=source.get("operation_id"))
    return current


def _metadata_fingerprint_for_execution(
    execution: dict[str, Any], identity: dict[str, Any]
) -> dict[str, Any]:
    current = fingerprint_tree(
        Path(identity["metadata_dir"]), patterns=("**/*",), deep=True
    )
    expected = execution.get("metadata_before") or {}
    if _fingerprint_digest(current) != str(expected.get("digest") or ""):
        raise FmodApplyRefused(
            "FMOD Metadata changed after preview; preview again before Apply."
        )
    return current


def _classify_asset_changes(
    diff: dict[str, Any],
    expected_outputs: dict[str, str],
    expected_directories: list[str],
    after: dict[str, Any],
    *,
    rollback_attempted: bool,
) -> dict[str, Any]:
    expected = set(expected_outputs)
    changed = set(diff.get("changed") or [])
    files = after.get("files") or {}
    wrong_hash = sorted(
        rel
        for rel, digest in expected_outputs.items()
        if rel in files and str((files.get(rel) or {}).get("sha256") or "") != str(digest)
    )
    missing = sorted(rel for rel in expected if rel not in files)
    unexpected = sorted(changed - expected)
    expected_dirs = set(expected_directories)
    added_dirs = set(diff.get("added_directories") or [])
    missing_dirs = sorted(expected_dirs - added_dirs)
    unexpected_dirs = sorted(added_dirs - expected_dirs)
    exact_success = bool(
        not unexpected
        and not unexpected_dirs
        and not missing_dirs
        and not diff.get("removed_directories")
        and not diff.get("symlinks_changed")
        and not diff.get("special_entries_changed")
        and not wrong_hash
        and not missing
        and set(diff.get("added") or []) == expected
        and not diff.get("removed")
        and not diff.get("modified")
    )
    clean = bool(diff.get("identical")) if rollback_attempted else exact_success
    return {
        "clean": clean,
        "expected": sorted(expected),
        "unexpected": unexpected,
        "missing_expected": missing,
        "wrong_hash": wrong_hash,
        "expected_directories": sorted(expected_dirs),
        "missing_expected_directories": missing_dirs,
        "unexpected_directories": unexpected_dirs,
        "exact_expected_additions": exact_success,
    }


def _preview(
    state: ProjectState,
    execution: dict[str, Any],
    identity: dict[str, Any],
    *,
    ack_no_transaction: bool,
    ack_metadata_changes: bool,
) -> dict[str, Any]:
    plan_id = str(execution["id"])
    plan_dir = state.plan_dir(plan_id)
    plan_dir.mkdir(parents=True, exist_ok=True)
    _write_json(plan_dir / "apply_plan.json", execution)
    confirmation = None
    path_ack = execution.get("path_execution", {}).get("ack_external_path_changes", True)
    if (execution.get("qualification") or {}).get("public_apply_supported") is False:
        return {
            "ok": True,
            "dry_run": True,
            "plan": execution,
            "confirmation": None,
            "required_acknowledgements": {
                "ack_no_transaction": ack_no_transaction,
                "ack_metadata_changes": ack_metadata_changes,
                **({"ack_external_path_changes": path_ack} if "path_execution" in execution else {}),
            },
            "next_step": (
                "Public apply is refused before any write because official "
                "project.deleteObject recovery is not proved. No Apply token was issued."
            ),
        }
    if ack_no_transaction and ack_metadata_changes and path_ack:
        minted = TokenStore(state).mint(
            stage=_STAGE,
            target="fmod",
            project_path=identity["project_file"],
            plan_id=plan_id,
            plan=execution,
            declared_targets=execution["declared_targets"],
            ack_no_transaction=True,
            ack_touches_disk=True,
        )
        confirmation = {
            "token": minted.token_id,
            "stage": minted.stage,
            "expires_at": minted.expires_at,
            "plan_hash": minted.plan_hash,
        }
    return {
        "ok": True,
        "dry_run": True,
        "plan": execution,
        "confirmation": confirmation,
        "required_acknowledgements": {
            "ack_no_transaction": ack_no_transaction,
            "ack_metadata_changes": ack_metadata_changes,
            **({"ack_external_path_changes": path_ack} if "path_execution" in execution else {}),
        },
        "next_step": (
            "Review the normalized operations, declared_targets and project identity; "
            "then call again with dry_run=False and this one-time token."
            if confirmation
            else "Preview again with all required acknowledgements true to mint an Apply token."
        ),
    }


def _read_apply_token(
    state: ProjectState,
    token: str,
    execution: dict[str, Any],
    initial_identity: dict[str, Any],
) -> tuple[TokenStore, ConfirmToken]:
    """Check the recorded preview before live validation. Spending stays in _perform."""
    store = TokenStore(state)
    try:
        recorded = store.read(token)
    except StateError as exc:
        raise FmodApplyRefused(str(exc)) from exc
    if recorded.stage != _STAGE or recorded.target != "fmod":
        raise FmodApplyRefused("This token is not an FMOD Apply token.")
    if recorded.consumed_at is not None:
        raise FmodApplyRefused(
            "Apply token was already spent at " + str(recorded.consumed_at) + "."
        )
    if time.time() >= recorded.expires_at:
        raise FmodApplyRefused("Apply token expired; run the dry-run again.")
    if (
        recorded.project_key != initial_identity["project_key"]
        or _path_key(recorded.project_path) != _path_key(initial_identity["project_file"])
    ):
        raise FmodApplyRefused("This Apply token belongs to a different FMOD project.")
    if recorded.plan_id != str(execution["id"]):
        raise FmodApplyRefused("This Apply token belongs to a different plan.")
    if not recorded.ack_no_transaction or not recorded.ack_touches_disk:
        raise FmodApplyRefused("The token lacks the required Apply acknowledgements.")
    if canonical_plan_hash(execution) != recorded.plan_hash:
        raise FmodApplyRefused("The plan or live identity changed after preview; preview again.")
    return store, recorded


def _perform(
    adapter: Any,
    state: ProjectState,
    execution: dict[str, Any],
    initial_identity: dict[str, Any],
    *,
    token: str | None,
    outcome: dict[str, Any],
) -> dict[str, Any]:
    if not token:
        raise FmodApplyRefused("An Apply token is required. Run the dry-run first.")
    store, recorded = _read_apply_token(state, token, execution, initial_identity)

    identity = _live_identity(adapter, expected=initial_identity)
    metadata_dir = Path(identity["metadata_dir"])
    before = _metadata_fingerprint_for_execution(execution, identity)
    assets_before = _assets_fingerprint_for_execution(execution, identity)
    snapshot_dir = state.plan_dir(str(execution["id"])) / ("metadata_before_" + token)
    snapshot = snapshot_metadata(metadata_dir, snapshot_dir)
    snapshot_fingerprint = fingerprint_tree(snapshot_dir, patterns=("**/*",), deep=True)
    snapshot_check = diff_fingerprints(before, snapshot_fingerprint)
    snapshot["verification"] = snapshot_check
    if not snapshot_check["identical"]:
        raise FmodApplyRefused("Metadata snapshot verification failed; token was not spent.")
    after_snapshot = fingerprint_tree(metadata_dir, patterns=("**/*",), deep=True)
    if not diff_fingerprints(before, after_snapshot)["identical"]:
        raise FmodApplyRefused("Metadata changed while the snapshot was being taken; preview again.")
    assets_after_snapshot = _assets_fingerprint_for_execution(execution, identity)
    if assets_before is not None and not diff_fingerprints(
        assets_before, assets_after_snapshot
    )["identical"]:
        raise FmodApplyRefused("FMOD Assets changed while Metadata was being snapshotted; preview again.")

    identity = _live_identity(adapter, expected=initial_identity)
    from batchweaponiser.fmod.fmod_path_execution import bind_path_execution, verify_path_execution
    old_path = execution.get("path_execution")
    if old_path and old_path.get("ack_external_path_changes") is not True:
        raise FmodApplyRefused("External path consumers require explicit review acknowledgement")
    current_path = bind_path_execution(adapter, _normalized_plan(execution),
        old_path["journal"]["authorization_scope"] if old_path else None,
        external_review=bool(old_path and old_path["ack_external_path_changes"]))
    from batchweaponiser.fmod.fmod_container_contract import bind_container_audio, verify_container_readback
    from batchweaponiser.fmod.fmod_container_preflight import bind_event_sound_baseline
    normalized = _normalized_plan(execution)
    validation = _validate(adapter, normalized, live=True, path_execution=current_path)
    if execution.get("validation", {}).get("marker_hosts"):
        from batchweaponiser.fmod.fmod_marker_tracks import bind_marker_hosts
        validation["marker_hosts"] = bind_marker_hosts(adapter, normalized, identity)
        _live_identity(adapter, expected=initial_identity)
    current = _execution_plan(
        normalized,
        identity,
        validation,
        execution.get("authorization_scope"),
        current_path,
        bind_container_audio(adapter, _normalized_plan(execution)),
        bind_event_sound_baseline(adapter, _normalized_plan(execution), identity),
        abort_after_successful_readback=(execution.get("safety") or {}).get("abort_after_successful_readback") is True,
    )
    if current.get("event_sound_baseline") is not None:
        _live_identity(adapter, expected=initial_identity)
    if canonical_plan_hash(current) != recorded.plan_hash:
        raise FmodApplyRefused("The plan or live project changed before token spend; preview again.")
    resolved_declared_guids = _resolved_guids(adapter, current["declared_targets"])
    result: dict[str, Any] = {
        "ok": False,
        "dry_run": False,
        "plan_id": current["id"],
        "token": token,
        "phase": "before_token_spend",
        "snapshot": snapshot,
        "assets_before": _fingerprint_summary(assets_before),
        "operation_results": [],
        "bridge_begin": None,
        "bridge_end": None,
        "bridge_abort": None,
        "pre_close_assets_verification": None,
        "created": [],
        "change_report": None,
        "authoring_state_after": None,
        "rollback_attempted": False,
        "rollback_skipped_reason": "",
        "content_rollback_confirmed": False,
        "rollback_confirmed": False,
        "writes_applied": False,
        "writes_may_have_applied": False,
        "state_uncertain": False,
        "import_outcome_uncertain": False,
        "adsr_creation_outcome_uncertain": False,
        "selector_creation_outcome_uncertain": False,
        "timeline_creation_outcome_uncertain": False,
        "named_creation_outcome_uncertain": False,
        "error": None,
    }
    outcome.update(plan=current, result=result)
    spent = consume_registered_token(store, recorded, result, stage=_STAGE,
                                     plan=current, project_path=identity["project_file"])
    caught: Exception | None = None
    created_refs: dict[str, str] = {}
    reference_graphs: dict[str, dict[str, Any]] = {}
    selector_before: dict[str, dict[str, Any]] = {}
    from batchweaponiser.fmod.fmod_playlist_modes import playlist_scalar_composition
    from batchweaponiser.fmod.fmod_playlist_composition import verify_playlist_scalar_execution
    playlist_scalar_composed = playlist_scalar_composition(_normalized_plan(current))
    active_path = current_path
    path_index = 0
    path_previous = None
    path_journal_bytes = 0
    try:
        identity = _live_identity(adapter, expected=initial_identity)
        if current_path:
            from batchweaponiser.fmod.fmod_path_journal import persist_path_journal, recheck_path_journal
            from batchweaponiser.fmod.fmod_path_execution import read_path_state
            result["phase"] = "persist_path_journal"
            result["path_journal_path"] = str(persist_path_journal(state, str(current["id"]), current_path["journal"]))
            result["path_journal_paths"] = [result["path_journal_path"]]
            result["path_attempted_operations"] = []
            path_journal_bytes = len(json.dumps(current_path["journal"], ensure_ascii=True).encode("ascii"))
            result["phase"] = "recheck_path_before_begin"
            recheck_path_journal(current_path["journal"], *read_path_state(adapter))
            _live_identity(adapter, expected=initial_identity)
        result["phase"] = "capture_selector_graphs_before"
        for op in _normalized_plan(current).operations:
            if op.enabled and op.type == "verify_parameter_selector" and not op.data["event"].startswith("op:"):
                graph = adapter.inspect_event_graph(op.data["event"], max_nodes=10000)
                if not graph.get("complete") or graph.get("graph_sha256") != op.data.get("expected_event_graph_sha256"):
                    raise FmodApplyRefused("Existing selector graph changed immediately before beginPlan.", before_graph=graph)
                selector_before[op.id] = graph
        result["selector_graphs_before"] = selector_before
        result["phase"] = "begin_plan"
        if current_path:
            result["path_begin_attempted"] = True
            result["writes_may_have_applied"] = True
        result["bridge_begin"] = adapter.call_bridge(
            "beginPlan",
            {
                "planId": current["id"],
                "planHash": recorded.plan_hash,
                "declaredTargets": current["declared_targets"],
                "authorizationScope": current.get("authorization_scope"),
                **({"playlistScalarComposition": True,
                    "playlistScalarBaselines": current['validation']['postcondition_projection']['playlist_scalar_baselines']}
                   if playlist_scalar_composed else {}),
                **({"pathAuthorizationScope": current_path["journal"]["authorization_scope"],
                    "pathSteps": current_path["steps"]} if current_path else {}),
            },
            kind="write",
        )
        result["writes_may_have_applied"] = True
        if current["safety"].get("project_tag_final_readback_required"):
            from batchweaponiser.fmod.fmod_project_tags import double_pass_tag_namespace, TAG_OPERATION
            result["phase"] = "capture_tag_namespace_before"
            tag_op = next(op for op in _normalized_plan(current).operations if op.enabled and op.type == TAG_OPERATION)
            current["tag_namespace_before"] = double_pass_tag_namespace(
                adapter, initial_identity, tag_op.data["expected_namespace_sha256"])
            result["tag_namespace_before"] = current["tag_namespace_before"]
            if any(item["name"] == tag_op.data["name"] for item in current["tag_namespace_before"]["tags"]):
                raise FmodApplyRefused(
                    "Official addTag would return the existing same-name tag; this path does not adopt pre-existing tags",
                    namespace=current["tag_namespace_before"])
        result["phase"] = "operations"
        for raw in current["operations"]:
            op = Operation.from_dict(raw)
            if not op.enabled:
                result["operation_results"].append(
                    {"id": op.id, "type": op.type, "status": "skipped"}
                )
                continue
            try:
                if current_path and op.type == 'verify':
                    from batchweaponiser.fmod.fmod_path_postconditions import evaluate_path_postcondition
                    result['phase'] = 'verify_path_postconditions'
                    observed = verify_path_execution(adapter, active_path)
                    details = evaluate_path_postcondition(observed['current_namespace'], op.data)
                    details['reachable_graph_delta_verified'] = observed['reachable_graph_delta_verified']
                elif current_path:
                    if path_index:
                        from batchweaponiser.fmod.fmod_path_execution import rebase_path_step
                        result["phase"] = "rebase_path_step"
                        active_path = rebase_path_step(current_path, path_index, path_previous, *read_path_state(adapter))
                        from batchweaponiser.fmod.fmod_core import MAX_REPLY_BYTES
                        path_journal_bytes += len(json.dumps(active_path["journal"], ensure_ascii=True).encode("ascii"))
                        if path_journal_bytes > MAX_REPLY_BYTES // 4:
                            raise FmodApplyRefused("Cumulative path journal exceeds the recovery transport budget")
                        result["phase"] = "persist_path_journal"
                        result["path_journal_paths"].append(str(persist_path_journal(state, str(current["id"]), active_path["journal"])))
                    result["phase"] = "path_write"
                    _live_identity(adapter, expected=initial_identity, allow_open_session=True, allow_dirty=bool(path_index))
                    assets_now = _fingerprint_asset_tree(Path(initial_identity["assets_dir"]))
                    if not _diff_asset_fingerprints(current["path_assets_before"], assets_now)["identical"]:
                        raise FmodApplyRefused("Assets changed before path dispatch; no further path writes are authorized")
                    result["path_dispatch_attempted"] = True
                    result["path_attempted_operations"].append(op.id)
                    bridge_result = adapter.call_bridge("applyPathStep", {"planId": current["id"],
                        "operationId": op.id, "journal": active_path["journal"]}, kind="write")
                    result["path_bridge_result"] = bridge_result
                    result.setdefault("path_bridge_results", []).append(
                        {"operation_id": op.id, "result": bridge_result})
                    details = verify_path_execution(adapter, active_path)
                    path_previous = details
                    path_index += 1
                    pending = fingerprint_tree(Path(initial_identity["unsaved_metadata_dir"]), patterns=("**/*",), deep=True)
                    pending_classification = classify_metadata_changes(list(pending.get("files", {})),
                        declared_guids=current_path["declared_guids"], created_guids=[])
                    details["pending_metadata_classification"] = pending_classification
                    if not pending_classification["clean"]:
                        raise FmodApplyRefused("Undeclared pending Metadata after a path step", classification=pending_classification)
                else:
                    envelope_fences=None;envelope_prefix=None
                    batch_contract=(current.get('validation',{}).get('postcondition_projection') or {}).get('envelope_batch')
                    if batch_contract is not None:
                        from batchweaponiser.fmod.fmod_envelope_creation import envelope_batch_fences
                        result['phase']='standalone_envelope_batch_prefix'
                        envelope_contract=envelope_batch_fences(adapter,_normalized_plan(current),result['operation_results'],
                            batch_contract.get('events'),op.id,with_active=True)
                        envelope_fences=envelope_contract['peer_graphs'];envelope_prefix=envelope_contract['active_before_graph']
                        result.setdefault('envelope_batch_prefix_checks',[]).append(dict(operation_id=op.id,peers=len(envelope_fences),passed=True))
                    details = _apply_one(adapter, op, created_refs, plan_id=str(current["id"]),
                                     scoped=current.get("authorization_scope") is not None,
                                     reference_graphs=reference_graphs,
                                     reference_leaves=(current.get('validation', {}).get('postcondition_projection') or {}).get('reference_leaves'),
                                     creation_namespace=(current.get('validation', {}).get('postcondition_projection') or {}).get('creation_namespace'),
                                     container_audio_bindings=current.get("container_audio_bindings"),
                                     expected_identity=initial_identity,
                                     plan=_normalized_plan(current),
                                     **({'envelope_batch_graphs':envelope_fences,'envelope_prefix_graph':envelope_prefix} if envelope_fences is not None else {}))
                if op.id in selector_before:
                    from batchweaponiser.fmod.fmod_parameter_selector import verify_selector_existing_delta
                    try:
                        verify_selector_existing_delta(adapter, selector_before[op.id], details["after_graph"],
                            _normalized_plan(current).operations)
                    except ValueError as delta_error:
                        raise FmodApplyRefused(str(delta_error), phase="selector_existing_delta",
                            before_graph=selector_before[op.id], after_graph=details["after_graph"]) from delta_error
                    details["existing_graph_delta_verified"] = True
            except Exception as op_exc:
                result["operation_results"].append(
                    {
                        "id": op.id,
                        "type": op.type,
                        "status": "failed",
                        "error": {"type": type(op_exc).__name__, "message": str(op_exc),
                                  "details": _exception_details(op_exc)},
                    }
                )
                raise
            row = {"id": op.id, "type": op.type, "status": "applied", "details": details}
            result["operation_results"].append(row)
            if op.type in FMOD_MUTATING_OPERATION_TYPES and not (isinstance(details, dict) and details.get("changed") is False):
                result["writes_applied"] = True
            if op.type.startswith("create_") and isinstance(details, dict):
                created_id = str(details.get("id") or "")
                if created_id:
                    created_refs["op:" + op.id] = created_id
                    result["created"].append(details)
            elif op.type in {
                "import_audio", "add_single_instrument", "attach_parameter_preset",
                "add_parameter_single_instrument", "add_instrument_adsr",
                "add_timeline_multi_instrument", "add_timeline_event_instrument", "add_timeline_programmer_sound", "add_event_plugin_effect", "add_event_builtin_effect", "add_project_tag", "add_named_marker", "add_loop_region", "add_sustain_point", "add_transition_marker", "add_transition_region", "add_playlist_single_sound", "initialize_playlist_weights",
                "add_command_sound",
                "add_automation_track", "add_automator", "add_automation_curve", "add_automation_point", "add_modulator", "add_parameter_condition", "add_event_game_parameter", "set_this_plan_fade_in_curve", "set_this_plan_fade_out_curve", "set_existing_fade_in_curve", "set_existing_fade_out_curve", "set_existing_fixture_fade_in_curve", "set_existing_fixture_fade_out_curve", "set_existing_fade_in_point_properties", "set_existing_fade_out_point_properties",
            } and isinstance(details, dict):
                created_id = str(details.get("id") or "")
                if created_id:
                    created_refs["op:" + op.id] = created_id
                records = details.get("created")
                if isinstance(records, list):
                    from batchweaponiser.fmod.fmod_existing_fixture_fade import retain_first_official_existing_fade_preimage
                    retained = retain_first_official_existing_fade_preimage(
                        result.get("created") or [],
                        [item for item in records if isinstance(item, dict) and item.get("id")],
                    )
                    result["created"].extend(retained)
                elif created_id:
                    result["created"].append(details)
        # Rechecked while the session is still open, not after endPlan. endPlan
        # closes the bridge session and abortPlan cannot run without one, so a
        # failure raised after it left the except branch attempting a rollback
        # that was structurally impossible -- it could only ever come back
        # E_NO_SESSION.
        result["phase"] = "verify_identity_before_close"
        _live_identity(
            adapter,
            expected=initial_identity,
            allow_dirty=True,
            # The session is ours and is deliberately still open: that is the
            # whole point of checking here rather than after endPlan.
            allow_open_session=True,
        )
        if assets_before is not None:
            result["phase"] = "verify_assets_before_close"
            pre_close_assets = _fingerprint_asset_tree(
                Path(initial_identity["assets_dir"])
            )
            _require_plain_asset_tree(pre_close_assets)
            pre_close_diff = _diff_asset_fingerprints(
                assets_before, pre_close_assets
            )
            pre_close_classification = _classify_asset_changes(
                pre_close_diff,
                current["filesystem"]["expected_outputs"],
                current["filesystem"]["expected_directories"],
                pre_close_assets,
                rollback_attempted=False,
            )
            result["pre_close_assets_verification"] = {
                "diff": pre_close_diff,
                "classification": pre_close_classification,
            }
            if not pre_close_classification["clean"]:
                raise FmodApplyRefused(
                    "The imported Assets do not exactly match the reviewed hashes and directory topology; aborting while the plan session is still open.",
                    classification=pre_close_classification,
                )
            result["phase"] = "verify_import_sources_before_close"
            for source_binding in current["filesystem"].get("sources", []):
                _require_import_source_observation(Path(source_binding["source_file"]),
                    source_binding.get("observation"),operation_id=source_binding.get("operation_id"))
            # The complete Assets hash can be expensive. Recheck live identity
            # again after it so a project switch during that scan cannot close a
            # session against a mixed-project observation.
            result["phase"] = "verify_identity_after_assets"
            _live_identity(
                adapter,
                expected=initial_identity,
                allow_dirty=True,
                allow_open_session=True,
            )
        if current_path:
            result["phase"] = "verify_path_before_close"
            result["path_before_close"] = verify_path_execution(adapter, active_path)
            path_assets = _fingerprint_asset_tree(Path(initial_identity["assets_dir"]))
            result["path_assets_diff"] = _diff_asset_fingerprints(current["path_assets_before"], path_assets)
            if not result["path_assets_diff"]["identical"]:
                raise FmodApplyRefused("Assets changed during path operation; no Assets repair is authorized")
            pending = fingerprint_tree(Path(initial_identity["unsaved_metadata_dir"]), patterns=("**/*",), deep=True)
            result["path_pending_classification"] = classify_metadata_changes(
                list(pending.get("files", {})), declared_guids=current_path["declared_guids"], created_guids=[])
            if not result["path_pending_classification"]["clean"]:
                raise FmodApplyRefused("Undeclared pending Metadata appeared during path operation")
            _live_identity(adapter, expected=initial_identity, allow_dirty=True, allow_open_session=True)
        if current["safety"].get("container_final_readback_required"):
            result["phase"] = "verify_container_before_close"
            result["container_verification"] = verify_container_readback(
                adapter, _normalized_plan(current), created_refs, result["operation_results"],
                current["container_audio_bindings"], initial_identity)
            if not result["container_verification"]["passed"]:
                # A drifted/newly coupled object must not be deleted on abort.
                result["selector_creation_outcome_uncertain"] = True
                result["state_uncertain"] = True
                result["writes_may_have_applied"] = True
                raise FmodApplyRefused("Final container contract readback failed; creations retained",
                                       verification=result["container_verification"])
            _live_identity(adapter, expected=initial_identity, allow_dirty=True, allow_open_session=True)
        if current["safety"].get("plugin_effect_final_readback_required"):
            from batchweaponiser.fmod.fmod_plugin_effects import verify_plugin_effect_readback
            result["phase"] = "verify_plugin_effect_before_close"
            result["plugin_effect_verification"] = verify_plugin_effect_readback(
                adapter, _normalized_plan(current), created_refs, result["operation_results"],
                initial_identity)
            if not result["plugin_effect_verification"]["passed"]:
                result["selector_creation_outcome_uncertain"] = True
                result["state_uncertain"] = True
                result["writes_may_have_applied"] = True
                raise FmodApplyRefused("Final plugin effect readback failed; creations retained",
                                       verification=result["plugin_effect_verification"])
            _live_identity(adapter, expected=initial_identity, allow_dirty=True, allow_open_session=True)
        if current["safety"].get("builtin_effect_final_readback_required"):
            from batchweaponiser.fmod.fmod_builtin_effects import verify_builtin_effect_readback
            result["phase"] = "verify_builtin_effect_before_close"
            result["builtin_effect_verification"] = verify_builtin_effect_readback(
                adapter, _normalized_plan(current), created_refs, result["operation_results"],
                initial_identity)
            if not result["builtin_effect_verification"]["passed"]:
                result["selector_creation_outcome_uncertain"] = True
                result["state_uncertain"] = True
                result["writes_may_have_applied"] = True
                raise FmodApplyRefused("Final builtin effect readback failed; creations retained",
                                       verification=result["builtin_effect_verification"])
            _live_identity(adapter, expected=initial_identity, allow_dirty=True, allow_open_session=True)
        if current["safety"].get("return_track_final_readback_required"):
            from batchweaponiser.fmod.fmod_return_tracks import verify_return_track_readback
            result["phase"] = "verify_return_track_before_close"
            result["return_track_verification"] = verify_return_track_readback(
                adapter, _normalized_plan(current), created_refs, result["operation_results"],
                initial_identity)
            if not result["return_track_verification"]["passed"]:
                result["selector_creation_outcome_uncertain"] = True
                result["state_uncertain"] = True
                result["writes_may_have_applied"] = True
                raise FmodApplyRefused("Final return track readback failed; creations retained",
                                       verification=result["return_track_verification"])
            _live_identity(adapter, expected=initial_identity, allow_dirty=True, allow_open_session=True)
        if current["safety"].get("marker_final_readback_required"):
            from batchweaponiser.fmod.fmod_marker_tracks import verify_marker_readback
            result["phase"] = "verify_markers_before_close"
            result["marker_verification"] = verify_marker_readback(
                adapter, _normalized_plan(current), created_refs, result["operation_results"],
                initial_identity, hosts=current["validation"].get("marker_hosts"))
            if not result["marker_verification"]["passed"]:
                result["selector_creation_outcome_uncertain"] = True
                result["state_uncertain"] = True
                result["writes_may_have_applied"] = True
                raise FmodApplyRefused("Final marker readback failed; creations retained",
                                       verification=result["marker_verification"])
            _live_identity(adapter, expected=initial_identity, allow_dirty=True, allow_open_session=True)
        if current["safety"].get("project_tag_final_readback_required"):
            from batchweaponiser.fmod.fmod_project_tags import verify_project_tag_readback
            result["phase"] = "verify_project_tag_before_close"
            result["project_tag_verification"] = verify_project_tag_readback(
                adapter, _normalized_plan(current), created_refs, result["operation_results"],
                initial_identity, current.get("tag_namespace_before"))
            if not result["project_tag_verification"]["passed"]:
                result["selector_creation_outcome_uncertain"] = True
                result["state_uncertain"] = True
                result["writes_may_have_applied"] = True
                raise FmodApplyRefused("Final project tag readback failed; creations retained",
                                       verification=result["project_tag_verification"])
            _live_identity(adapter, expected=initial_identity, allow_dirty=True, allow_open_session=True)
        if current.get('event_sound_baseline') is not None:
            from batchweaponiser.fmod.fmod_container_preflight import verify_existing_event_sound_objects
            result['phase'] = 'verify_existing_event_sound_objects'
            result['existing_event_sound_objects_verification'] = verify_existing_event_sound_objects(
                adapter, _normalized_plan(current), initial_identity, current['event_sound_baseline'],
                created_refs=created_refs)
            if not result['existing_event_sound_objects_verification']['passed']:
                result['selector_creation_outcome_uncertain'] = True
                result['state_uncertain'] = True
                result['writes_may_have_applied'] = True
                raise FmodApplyRefused('Existing objects changed or could not be verified; creations retained',
                    verification=result['existing_event_sound_objects_verification'])
            _live_identity(adapter, expected=initial_identity, allow_dirty=True, allow_open_session=True)
        if playlist_scalar_composed:
            result['phase'] = 'verify_playlist_scalar_before_close'
            result['playlist_scalar_graph_before_close'] = verify_playlist_scalar_execution(
                adapter, _normalized_plan(current), reference_graphs, phase=result['phase'])
        from batchweaponiser.fmod.fmod_playlist_apply import verify_playlist_family_before_close
        verify_playlist_family_before_close(
            adapter, _normalized_plan(current), reference_graphs, created_refs, result)
        from batchweaponiser.fmod.fmod_envelope_creation import validate_envelope_plan, verify_envelope_execution
        if validate_envelope_plan(_normalized_plan(current)):
            result['phase'] = 'standalone_envelope_before_close'
            try:
                result['envelope_graph_before_close'] = verify_envelope_execution(adapter, _normalized_plan(current), result['operation_results'], phase='standalone_envelope_before_close',
                    baseline=(current.get('validation',{}).get('postcondition_projection') or {}).get('envelope_batch',{}).get('events'))
            except Exception as envelope_error:
                raise _AdsrCreationCallFailed(str(envelope_error), adsr_creation_outcome_uncertain=True,
                    phase='standalone_envelope_before_close', operation_results=deepcopy(result['operation_results']),
                    cause_details=_exception_details(envelope_error)) from envelope_error
        if current["safety"].get("abort_after_successful_readback") is True:
            # Official recovery path: all pre-close readbacks passed, then
            # abort only receipted creations (including official factory
            # default MarkerTrack) while the session is still open.
            # Entity-level official deleteObject of proved automation factory
            # objects runs first; Event cascade is not that confirmation.
            result["factory_entity_abort"] = _official_abort_automation_factory_entities(
                    adapter, result.get("created") or [], expected_identity=initial_identity,
                    plan=_normalized_plan(current),
                )
            result["rollback_attempted"] = True
            if _official_existing_fade_keep_event_restore_covers(result.get("factory_entity_abort"), result.get("created") or []):
                # Official setFade restore already put the first pre-image back.
                # abortPlan(preserveCreatedObjects=False) would target created
                # FadeCurve/point ids and is not this recovery path.
                result["phase"] = "close_session_after_existing_fade_keep_event_restore"
                result["bridge_end"] = adapter.call_bridge(
                    "endPlan", {"planId": current["id"]}, kind="write"
                )
            elif _official_receipts_cover_created(result.get("factory_entity_abort"), result.get("created") or []):
                # Official ParameterCondition and host Event deleteObject already
                # restored first state. abortPlan would only see already-deleted
                # objects and an official addRegion LoopRegion as unknown.
                # endPlan also verifies a container contract against those
                # already-deleted objects; that close error is not an unconfirmed
                # recovery failure once official receipts cover every created id.
                result["phase"] = "close_session_after_official_host_delete"
                try:
                    # abortPlan still runs container verification and may return
                    # E_AMBIGUOUS, but unlike endPlan it clears the bridge session.
                    result["bridge_abort"] = adapter.call_bridge(
                        "abortPlan", {"planId": current["id"], "preserveCreatedObjects": False}, kind="write"
                    )
                except Exception as close_exc:
                    if _session_close_failed_after_official_host_delete(
                        close_exc, result.get("factory_entity_abort"), result.get("created") or [],
                    ):
                        result["session_close_after_official_delete"] = {
                            "type": type(close_exc).__name__,
                            "message": str(close_exc),
                            "details": _exception_details(close_exc),
                        }
                    else:
                        raise
            else:
                result["phase"] = "abort_plan_after_successful_readback"
                result["bridge_abort"] = adapter.call_bridge(
                    "abortPlan", {"planId": current["id"], "preserveCreatedObjects": False}, kind="write"
                )
        else:
            result["phase"] = "end_plan"
            result["bridge_end"] = adapter.call_bridge(
                "endPlan", {"planId": current["id"]}, kind="write"
            )
    except Exception as exc:
        caught = exc
        result["error"] = {"type": type(exc).__name__, "message": str(exc), "phase": result["phase"],
                           "details": _exception_details(exc)}
        if isinstance(exc, _ImportCallFailed) and exc.details["import_outcome_uncertain"]:
            # abortPlan may remove proven creations, but neither a successful
            # abort nor identical disk bytes settles an unknown importer effect.
            result["import_outcome_uncertain"] = True
            result["state_uncertain"] = True
            result["writes_may_have_applied"] = True
        if isinstance(exc, _AdsrCreationCallFailed) and exc.details["adsr_creation_outcome_uncertain"]:
            result["adsr_creation_outcome_uncertain"] = True
            result["state_uncertain"] = True
            result["writes_may_have_applied"] = True
        if isinstance(exc, _SelectorCreationCallFailed) and exc.details["selector_creation_outcome_uncertain"]:
            result["selector_creation_outcome_uncertain"] = True
            result["state_uncertain"] = True
            result["writes_may_have_applied"] = True
        if isinstance(exc, _TimelineCreationCallFailed) and exc.details["timeline_creation_outcome_uncertain"]:
            result["timeline_creation_outcome_uncertain"] = True
            result["state_uncertain"] = True
            result["writes_may_have_applied"] = True
        if isinstance(exc, _NamedCreationCallFailed) and exc.details["named_creation_outcome_uncertain"]:
            result["named_creation_outcome_uncertain"] = True
            result["state_uncertain"] = True
            result["writes_may_have_applied"] = True
        if current_path and result.get("path_begin_attempted") and result["bridge_begin"] is None:
            result["state_uncertain"] = True
            result["rollback_skipped_reason"] = "beginPlan outcome is unknown; no unproven session will be aborted. No path operation was dispatched."
        if result["bridge_begin"] is not None and result["bridge_end"] is None:
            result["rollback_attempted"] = True
            try:
                if result.get("factory_entity_abort") is None:
                    result["factory_entity_abort"] = _official_abort_automation_factory_entities(
                    adapter, result.get("created") or [], expected_identity=initial_identity,
                    plan=_normalized_plan(current),
                )
                result["phase"] = "abort_plan"
                result["bridge_abort"] = adapter.call_bridge(
                    "abortPlan", {"planId": current["id"],
                        "preserveCreatedObjects": bool(result["selector_creation_outcome_uncertain"]
                            or result["adsr_creation_outcome_uncertain"] or result["import_outcome_uncertain"]
                            or result["timeline_creation_outcome_uncertain"] or result["named_creation_outcome_uncertain"])}, kind="write"
                )
            except Exception as abort_exc:
                result["abort_error"] = {
                    "type": type(abort_exc).__name__,
                    "message": str(abort_exc),
                    "details": _exception_details(abort_exc),
                }
                if getattr(abort_exc, "code", "") == "E_NO_SESSION":
                    # endPlan reached Studio even though its reply did not reach
                    # us, so the session is gone and there is nothing left to
                    # abort. Say that plainly instead of leaving a bare error
                    # code to be interpreted: the created list is now the only
                    # handle anyone has on undoing this.
                    result["rollback_skipped_reason"] = (
                        "The bridge had no open plan session, so abortPlan could "
                        "not run -- endPlan had already closed it. Every object "
                        "this plan created is listed under 'created'; removing "
                        "them is an explicit follow-up action."
                    )
        # Nothing may be added after endPlan inside this try. abortPlan needs an
        # open session, so a step placed after the close would have no rollback
        # available to it -- which is why the identity recheck moved above.
    finally:
        result["phase"] = "final_verification"
        classification_clean = False
        try:
            observation = _settled_post_write_observation(
                adapter,
                metadata_dir=metadata_dir,
                unsaved_metadata_dir=Path(initial_identity["unsaved_metadata_dir"]),
                expected_identity=initial_identity,
                assets_dir=(
                    Path(initial_identity["assets_dir"])
                    if current["filesystem"]["touches_assets"]
                    else None
                ),
            )
            after = observation["metadata"]
            diff = diff_fingerprints(before, after)
            created_guids = [str(item.get("id") or "") for item in result["created"]]
            classification = classify_metadata_changes(
                diff["changed"],
                declared_guids=resolved_declared_guids,
                created_guids=created_guids,
            )
            result["change_report"] = {
                "metadata_diff": diff,
                "classification": classification,
                "assets_diff": None,
                "assets_classification": None,
                "pending_unsaved_after": observation["pending_unsaved"],
                "post_write_observations": observation.get("samples"),
            }
            if (type(observation.get("samples")) is not int
                    or type(observation.get("stable_samples")) is not int
                    or not _POST_WRITE_STABLE_SAMPLES <= observation["stable_samples"] <= observation["samples"]):
                raise FmodApplyRefused(
                    "FMOD Metadata did not settle to the required stable samples.",
                    settlement_observation=observation,
                )
            assets_clean = True
            if current_path:
                verification_binding = current_path if result["rollback_attempted"] or not result.get("path_dispatch_attempted") else active_path
                result["path_final_verification"] = verify_path_execution(adapter, verification_binding,
                    recovered=result["rollback_attempted"] or not result.get("path_dispatch_attempted"))
                path_assets = _fingerprint_asset_tree(Path(initial_identity["assets_dir"]))
                result["path_assets_diff"] = _diff_asset_fingerprints(current["path_assets_before"], path_assets)
                assets_clean = bool(result["path_assets_diff"]["identical"])
                result["path_pending_classification"] = classify_metadata_changes(
                    list(observation["pending_unsaved"].get("files", {})),
                    declared_guids=current_path["declared_guids"], created_guids=[])
                assets_clean = assets_clean and bool(result["path_pending_classification"]["clean"])
            assets_after = observation.get("assets")
            if assets_before is not None and assets_after is not None:
                assets_diff = _diff_asset_fingerprints(assets_before, assets_after)
                assets_classification = _classify_asset_changes(
                    assets_diff,
                    current["filesystem"]["expected_outputs"],
                    current["filesystem"]["expected_directories"],
                    assets_after,
                    rollback_attempted=result["rollback_attempted"],
                )
                result["change_report"]["assets_diff"] = assets_diff
                result["change_report"]["assets_classification"] = assets_classification
                assets_clean = bool(assets_classification["clean"])
            if result["rollback_attempted"]:
                scalar_restores = (result.get("bridge_abort") or {}).get("restored", [])
                journal_confirmed = result.get("bridge_abort") is not None and all(
                    row.get("result") == "restored" for row in scalar_restores
                )
                if (
                    not current_path
                    and not scalar_restores
                    and (
                        _official_existing_fade_keep_event_restore_covers(result.get("factory_entity_abort"), result.get("created") or [])
                        or _official_receipts_cover_created(result.get("factory_entity_abort"), result.get("created") or [])
                    )
                ):
                    # No scalar journal to restore; official setFade pre-image
                    # replay or official host Event delete already finished.
                    journal_confirmed = True
                if current_path:
                    path_rows = (result.get("bridge_abort") or {}).get("pathRestored")
                    attempted_ids = result.get("path_attempted_operations", [])
                    journal_confirmed = bool(isinstance(path_rows, list)
                        and [row.get("operation_id") for row in path_rows] == list(reversed(attempted_ids))
                        and all(row.get("result") == "restored" for row in path_rows)
                        and result["path_final_verification"].get("reachable_content_restored") and assets_clean)
                topology_checks = []
                for op in _normalized_plan(current).operations:
                    if not op.enabled or op.type not in {"verify_parameter_selector", "set_reference", "assign_to_bank", "set_property", "set_fade_in_curve", "set_fade_out_curve", "set_this_plan_fade_in_curve", "set_this_plan_fade_out_curve", "set_existing_fade_in_curve", "set_existing_fade_out_curve", "set_existing_fixture_fade_in_curve", "set_existing_fixture_fade_out_curve", "set_existing_fade_in_point_properties", "set_existing_fade_out_point_properties", "official_delete_this_plan_fade_objects", "set_playlist_weights", "copy_playlist_modes", "add_instrument_adsr"}:
                        continue
                    if op.type == 'add_instrument_adsr' and not op.data.get('expected_event_graph_sha256'):
                        continue
                    if op.type in {"assign_to_bank", "set_property"} and not op.data.get("expected_event_graph_sha256"):
                        continue
                    if op.type in {"set_existing_fade_in_curve", "set_existing_fade_out_curve", "set_existing_fixture_fade_in_curve", "set_existing_fixture_fade_out_curve", "set_existing_fade_in_point_properties", "set_existing_fade_out_point_properties"} and not op.data.get("expected_event_graph_sha256"):
                        continue
                    ref = op.data.get("event", "")
                    if ref.startswith("op:"):
                        continue
                    graph = adapter.inspect_event_graph(ref, max_nodes=10000)
                    topology_checks.append({"event": ref, "before": op.data.get("expected_event_graph_sha256"),
                                            "after": graph.get("graph_sha256"),
                                            "confirmed": bool(graph.get("complete") and graph.get("graph_sha256")
                                                and graph["graph_sha256"] == op.data.get("expected_event_graph_sha256"))})
                    if op.type == 'copy_playlist_modes' and op.data['source_event'] != ref:
                        graph = adapter.inspect_event_graph(op.data['source_event'], max_nodes=10000)
                        from batchweaponiser.fmod.fmod_scalars import require_complete_graph
                        require_complete_graph(graph)
                        topology_checks.append(dict(event=op.data['source_event'], before=op.data['expected_source_graph_sha256'],
                            after=graph['graph_sha256'], confirmed=graph['graph_sha256'] == op.data['expected_source_graph_sha256']))
                result["rollback_topology_checks"] = topology_checks
                result["journal_restore_confirmed"] = journal_confirmed
                deletion_confirmed = _created_deletion_receipt_confirmed(
                    result.get("bridge_abort"), result["created"],
                    factory_abort=result.get("factory_entity_abort"),
                )
                result["created_deletion_confirmed"] = deletion_confirmed
                official_event_tombstones = _official_event_delete_tombstones_only(
                    observation, result.get("bridge_abort"), result["created"], diff,
                    factory_abort=result.get("factory_entity_abort"))
                result["official_event_delete_tombstones_only"] = official_event_tombstones
                restore_ok = True
                factory_abort = result.get("factory_entity_abort") or {}
                if factory_abort.get("recovery_kind") == "official_setfade_preimage_replay":
                    restore_ok = factory_abort.get("restore_confirmed") is True
                keep_event_restored = _official_existing_fade_keep_event_restore_covers(factory_abort, result.get("created") or [])
                if keep_event_restored:
                    result["content_rollback_confirmed"] = bool(
                        restore_ok
                        and (assets_before is None or assets_diff["identical"])
                        and journal_confirmed
                        and all(row["confirmed"] for row in topology_checks)
                    )
                else:
                    result["content_rollback_confirmed"] = bool(
                        restore_ok
                        and (diff["identical"] or official_event_tombstones)
                        and (assets_before is None or assets_diff["identical"])
                        and journal_confirmed and deletion_confirmed and all(row["confirmed"] for row in topology_checks)
                    )
            if caught is None and playlist_scalar_composed:
                result['phase'] = 'verify_playlist_scalar_after_close'
                result['playlist_scalar_graph_after_close'] = verify_playlist_scalar_execution(
                    adapter, _normalized_plan(current), reference_graphs, phase=result['phase'])
            if caught is None and any(op.enabled and op.type == 'set_playlist_weights' for op in _normalized_plan(current).operations):
                from batchweaponiser.fmod.fmod_playlist_edit import verify_weight_execution
                result['weight_graph_after_close'] = verify_weight_execution(adapter, _normalized_plan(current), reference_graphs)
            if caught is None and any(op.enabled and op.type == 'copy_playlist_modes' for op in _normalized_plan(current).operations):
                from batchweaponiser.fmod.fmod_playlist_modes import verify_mode_execution
                abort_after = (current.get('safety') or {}).get('abort_after_successful_readback') is True
                result['mode_graph_after_close'] = verify_mode_execution(
                    adapter, _normalized_plan(current), reference_graphs, created_refs, after_abort=abort_after)
            from batchweaponiser.fmod.fmod_envelope_creation import validate_envelope_plan, verify_envelope_execution
            if caught is None and validate_envelope_plan(_normalized_plan(current)):
                result['phase'] = 'standalone_envelope_after_close'
                result['envelope_graph_after_close'] = verify_envelope_execution(adapter, _normalized_plan(current), result['operation_results'],
                    baseline=(current.get('validation',{}).get('postcondition_projection') or {}).get('envelope_batch',{}).get('events'))
            # A pre-close graph cannot certify what endPlan actually left.
            # These checks deliberately live outside the abort-capable block:
            # late drift is evidence, never authority to delete after closure.
            if current.get('event_sound_baseline') is not None and caught is None:
                result['container_final_verification'] = verify_container_readback(
                    adapter, _normalized_plan(current), created_refs, result['operation_results'],
                    current['container_audio_bindings'], initial_identity)
                result['existing_event_sound_objects_final_verification'] = verify_existing_event_sound_objects(
                    adapter, _normalized_plan(current), initial_identity, current['event_sound_baseline'],
                    created_refs=created_refs)
                if (not result['container_final_verification']['passed']
                        or not result['existing_event_sound_objects_final_verification']['passed']):
                    raise FmodApplyRefused('Post-close EventSound creation graph changed or could not be verified')
                _live_identity(adapter, expected=initial_identity, allow_dirty=True)
            classification_clean = bool(classification["clean"] and assets_clean)
        except Exception as verify_exc:
            result["verification_error"] = {
                "type": type(verify_exc).__name__,
                "message": str(verify_exc),
                "details": _exception_details(verify_exc),
            }
            result["state_uncertain"] = True

        authoring_clean = False
        try:
            final_identity = observation["identity"]
            dirty_after = observation["dirty"]
            if not dirty_after.get("known"):
                raise FmodApplyRefused(
                    "FMOD dirty state is unknown after Apply: "
                    + str(dirty_after.get("reason"))
                )
            pending_after = observation["pending_unsaved"]
            authoring_clean = bool(
                not dirty_after.get("dirty") and pending_after["count"] == 0
            )
            result["authoring_state_after"] = {
                "known": True,
                "dirty": bool(dirty_after.get("dirty") or pending_after["count"]),
                "reported_dirty": bool(dirty_after.get("dirty")),
                "pending_count": pending_after["count"],
                "pending_files": sorted((pending_after.get("files") or {}).keys()),
                "project_file": final_identity["project_file"],
                "project_key": final_identity["project_key"],
                "workspace_id": final_identity["workspace_id"],
                "session_open": False,
            }
        except Exception as authoring_exc:
            result["authoring_verification_error"] = {
                "type": type(authoring_exc).__name__,
                "message": str(authoring_exc),
            }
            result["state_uncertain"] = True

        keep_event_restored = _official_existing_fade_keep_event_restore_covers(
            result.get("factory_entity_abort"), result.get("created") or [],
        )
        if result["rollback_attempted"]:
            result["rollback_confirmed"] = bool(
                result["content_rollback_confirmed"]
                and (
                    authoring_clean
                    or result.get("official_event_delete_tombstones_only") is True
                    or keep_event_restored
                )
                and not result["import_outcome_uncertain"]
                and not result["adsr_creation_outcome_uncertain"]
                and not result["selector_creation_outcome_uncertain"]
                and not result["timeline_creation_outcome_uncertain"]
                and not result["named_creation_outcome_uncertain"]
            )
        if result["rollback_confirmed"]:
            result["writes_applied"] = False
            result["writes_may_have_applied"] = False
        requested_rollback_incomplete = bool(
            current["safety"].get("abort_after_successful_readback")
            and not result["rollback_confirmed"]
        )
        if requested_rollback_incomplete and caught is None and result["error"] is None:
            result["error"] = {
                "type": "FmodApplyRefused",
                "message": "The requested rollback after readback was not fully confirmed.",
                "phase": "verify_requested_rollback",
                "details": {"content_rollback_confirmed": result["content_rollback_confirmed"],
                            "authoring_state_after": result.get("authoring_state_after")},
            }
            if result["writes_applied"]:
                result["writes_may_have_applied"] = True
        result["state_uncertain"] = bool(
            result["state_uncertain"]
            or (not classification_clean and not keep_event_restored)
            or (
                caught is not None
                and result["writes_may_have_applied"]
                and not result["rollback_confirmed"]
            )
        )
        result["ok"] = bool(caught is None and not result["state_uncertain"] and not requested_rollback_incomplete)
        if result["ok"]:
            result["writes_may_have_applied"] = False
        result["phase"] = "complete" if result["ok"] else "failed"
    if current.get('event_sound_baseline') is not None and result['ok']:
        # Retain the actual dispatch receipts and final deep observation, not a
        # reconstruction from current paths after the mutation lease exits.
        handoff_observation = deepcopy(observation)
        handoff_refs = deepcopy(created_refs)
        def verify_creation_handoff(phase):
            from batchweaponiser.fmod.fmod_container_contract import verify_container_readback
            from batchweaponiser.fmod.fmod_container_preflight import verify_existing_event_sound_objects
            evidence = {'passed': False, 'phase': phase, 'filesystem': []}
            result.setdefault('creation_handoff_checks', []).append(evidence)
            def filesystem():
                _live_identity(adapter, expected=initial_identity, allow_dirty=True)
                saved = fingerprint_tree(metadata_dir, patterns=('**/*',), deep=True)
                pending = fingerprint_tree(Path(initial_identity['unsaved_metadata_dir']), patterns=('**/*',), deep=True)
                diffs = {'metadata': diff_fingerprints(handoff_observation['metadata'], saved),
                         'pending': diff_fingerprints(handoff_observation['pending_unsaved'], pending)}
                evidence['filesystem'].append(diffs)
                if not all(value['identical'] for value in diffs.values()):
                    raise FmodApplyRefused('Metadata changed during creation result handoff')
            filesystem()
            evidence['container'] = verify_container_readback(adapter, _normalized_plan(current),
                handoff_refs, result['operation_results'], current['container_audio_bindings'], initial_identity)
            evidence['existing'] = verify_existing_event_sound_objects(adapter, _normalized_plan(current),
                initial_identity, current['event_sound_baseline'], created_refs=handoff_refs)
            if not evidence['container']['passed'] or not evidence['existing']['passed']:
                raise FmodApplyRefused('Creation graph changed during result handoff')
            filesystem()
            evidence['passed'] = True
        outcome['verify_creation_handoff'] = verify_creation_handoff
    return result


def _publish_creation_completion(state, execution, result, verify):
    """Read-only final checks; late failure gets a separate corrective report."""
    if verify is None or not result.get('ok'):
        return _persist_result(state, execution, result)
    phase = 'before_report'
    try:
        verify(phase)
        phase = 'report_publication'
        _persist_result(state, execution, result)
        if not result.get('ok'):
            raise FmodApplyRefused('Creation report publication did not complete',
                                   audit_errors=deepcopy(result.get('audit_errors', [])))
        phase = 'after_report'
        verify(phase)
    except BaseException as exc:
        if phase != 'before_report':
            result['previous_report'] = {'path': result.get('report_path'), 'may_be_stale': True}
        result['creation_handoff_error'] = {'phase': phase, 'type': type(exc).__name__,
            'message': str(exc), 'details': deepcopy(getattr(exc, 'details', {}))}
        result.update(ok=False, state_uncertain=True, rollback_confirmed=False,
                      writes_may_have_applied=True, phase='creation_handoff_failed')
        # A failed amendment must not mask the original cancellation or replace
        # the original graph failure with an uninformative storage exception.
        from batchweaponiser.mcp.fmod_lease_completion import _exception_graph
        interrupted = next((item for item in _exception_graph(exc)
                            if not isinstance(item, Exception)), None)
        try:
            _persist_result(state, execution, result)
            if result.get('audit_errors'):
                result['report_may_be_stale'] = True
        except BaseException as audit_exc:
            result['creation_amendment_error'] = {'type': type(audit_exc).__name__,
                'message': str(audit_exc), 'details': deepcopy(getattr(audit_exc, 'details', {}))}
            result['report_may_be_stale'] = True
            if interrupted is None:
                interrupted = next((item for item in _exception_graph(audit_exc)
                                    if not isinstance(item, Exception)), None)
        if interrupted is not None:
            details = deepcopy(getattr(interrupted, 'details', {}))
            if not isinstance(details, dict): details = {'original_details': details}
            details['completion_result'] = deepcopy(result)
            interrupted.details = details
            raise interrupted


def _settled_post_write_observation(
    adapter: Any,
    *,
    metadata_dir: Path,
    unsaved_metadata_dir: Path,
    expected_identity: dict[str, Any],
    assets_dir: Path | None = None,
    allow_open_session: bool = False,
    max_samples: int | None = None,
) -> dict[str, Any]:
    """Wait out Studio's deferred serializer, then return a stable deep view."""
    # Private callers may add a source-bound count fence. Existing callers retain
    # the unchanged time-based default; this is not a public configurable limit.
    if max_samples is not None and (type(max_samples) is not int or max_samples < _POST_WRITE_STABLE_SAMPLES):
        raise ValueError('Settlement sample ceiling must be an integer at least the stable-sample minimum')
    if _POST_WRITE_MIN_SETTLE_SECONDS > 0:
        time.sleep(_POST_WRITE_MIN_SETTLE_SECONDS)
    deadline = time.monotonic() + _POST_WRITE_MAX_SECONDS
    previous: str | None = None
    stable = 0
    samples = 0
    latest: dict[str, Any] | None = None
    while True:
        identity = _live_identity(
            adapter,
            expected=expected_identity,
            allow_dirty=True,
            allow_open_session=allow_open_session,
        )
        dirty = _live_dirty_state(adapter)
        metadata = fingerprint_tree(metadata_dir, patterns=("**/*",), deep=True, _settlement_full=True)
        pending = fingerprint_tree(
            unsaved_metadata_dir, patterns=("**/*",), deep=True, _settlement_full=True
        )
        assets = (
            _fingerprint_asset_tree(assets_dir)
            if assets_dir is not None
            else None
        )
        samples += 1
        signature = json.dumps(
            {
                "dirty": dirty,
                "metadata": metadata.get("files") or {},
                "pending": pending.get("files") or {},
                "assets": (assets or {}).get("files") or {},
            },
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":"),
        )
        if signature == previous:
            stable += 1
        else:
            previous = signature
            stable = 1
        latest = {
            "identity": identity,
            "dirty": dirty,
            "metadata": metadata,
            "pending_unsaved": pending,
            "assets": assets,
            "samples": samples,
            "stable_samples": stable,
        }
        if stable >= _POST_WRITE_STABLE_SAMPLES:
            if time.monotonic() >= deadline:
                raise FmodApplyRefused(
                    "FMOD Metadata did not settle within the existing deadline.",
                    settlement_observation=latest,
                )
            return latest
        if max_samples is not None and samples >= max_samples:
            return latest  # Preserve complete last evidence; caller rejects unstable state.
        if time.monotonic() >= deadline:
            return latest
        if _POST_WRITE_POLL_SECONDS > 0:
            time.sleep(_POST_WRITE_POLL_SECONDS)


def _apply_one(
    adapter: Any,
    op: Operation,
    created_refs: dict[str, str],
    *,
    plan_id: str,
    scoped: bool = False,
    reference_graphs: dict[str, dict[str, Any]] | None = None,
    reference_leaves: dict[str, dict[str, Any]] | None = None,
    container_audio_bindings: dict[str, str] | None = None,
    creation_namespace: dict[str, Any] | None = None,
    envelope_batch_graphs: list[dict[str,Any]] | None = None,
    envelope_prefix_graph: dict[str,Any] | None = None,
    expected_identity: dict[str, Any] | None = None,
    plan: Any = None,
) -> Any:
    if op.type == "create_parameter_definition":
        raise FmodApplyRefused(
            "create_parameter_definition is in the public plan vocabulary and the private coordinator path, "
            "but public Apply is not native-qualified; addGameParameter evidence is pending",
            phase="parameter_definition_public_dispatch", confirmation=None,
            public_execution_qualified=False, native_qualified=False,
            authoring_authorized=False, release_authorized=False,
            writes_may_have_applied=False, state_uncertain=False,
        )
    if op.type in {"add_automation_track", "add_automator", "add_automation_curve"}:
        from batchweaponiser.fmod.fmod_automation_factories import (
            AutomationFactoryApplyContext,
            apply_automation_factory_operation,
            proved_automation_factory_surface,
            refuse_unproved_automation_factory_apply,
        )
        if proved_automation_factory_surface(op, plan=plan) is None:
            refuse_unproved_automation_factory_apply()
        data = _substitute_operation_data(op, created_refs)
        return apply_automation_factory_operation(
            adapter,
            op,
            data,
            AutomationFactoryApplyContext(plan=plan, expected_identity=expected_identity),
        )
    if op.type == "add_automation_point":
        from batchweaponiser.fmod.fmod_automation_points import (
            AutomationPointApplyContext,
            apply_automation_point_operation,
            proved_automation_point_surface,
            refuse_unproved_automation_point_apply,
        )
        if proved_automation_point_surface(op, plan=plan) is None:
            refuse_unproved_automation_point_apply()
        data = _substitute_operation_data(op, created_refs)
        return apply_automation_point_operation(
            adapter,
            op,
            data,
            AutomationPointApplyContext(plan=plan, expected_identity=expected_identity),
        )
    if op.type == "add_modulator":
        from batchweaponiser.fmod.fmod_modulator_factories import (
            ModulatorFactoryApplyContext,
            apply_modulator_factory_operation,
            proved_modulator_factory_surface,
            refuse_unproved_modulator_factory_apply,
        )
        if proved_modulator_factory_surface(op, plan=plan) is None:
            refuse_unproved_modulator_factory_apply()
        data = _substitute_operation_data(op, created_refs)
        return apply_modulator_factory_operation(
            adapter,
            op,
            data,
            ModulatorFactoryApplyContext(plan=plan, expected_identity=expected_identity),
        )
    if op.type == "bind_sidechain_input":
        from batchweaponiser.fmod.fmod_sidechain_binding import (
            SidechainInputApplyContext,
            apply_sidechain_input_operation,
            proved_sidechain_input_surface,
            refuse_unproved_sidechain_input_apply,
        )
        if proved_sidechain_input_surface(op, plan=plan) is None:
            refuse_unproved_sidechain_input_apply()
        data = _substitute_operation_data(op, created_refs)
        return apply_sidechain_input_operation(
            adapter,
            op,
            data,
            SidechainInputApplyContext(plan=plan, expected_identity=expected_identity),
        )
    if op.type == "add_event_game_parameter":
        from batchweaponiser.fmod.fmod_event_game_parameter import (
            EventGameParameterApplyContext,
            apply_event_game_parameter_operation,
            proved_event_game_parameter_factory_surface,
            refuse_unproved_event_game_parameter_apply,
        )
        if proved_event_game_parameter_factory_surface(op, plan=plan) is None:
            refuse_unproved_event_game_parameter_apply()
        data = _substitute_operation_data(op, created_refs)
        return apply_event_game_parameter_operation(
            adapter,
            op,
            data,
            EventGameParameterApplyContext(
                plan=plan,
                expected_identity=expected_identity,
                plan_id=plan_id,
                operation_id=getattr(op, "id", None),
            ),
        )
    if op.type == "add_parameter_condition":
        from batchweaponiser.fmod.fmod_parameter_conditions import (
            ParameterConditionApplyContext,
            apply_parameter_condition_operation,
            proved_parameter_condition_factory_surface,
            refuse_unproved_parameter_condition_apply,
        )
        if proved_parameter_condition_factory_surface(op, plan=plan) is None:
            refuse_unproved_parameter_condition_apply()
        data = _substitute_operation_data(op, created_refs)
        return apply_parameter_condition_operation(
            adapter,
            op,
            data,
            ParameterConditionApplyContext(plan=plan, expected_identity=expected_identity),
        )
    if op.type == "add_loop_region" and expected_identity:
        from batchweaponiser.fmod.fmod_automation_factories import official_evaluate_transport_available
        # Live Studio uses official MarkerTrack.addRegion. Fake/offline adapters
        # without official evaluate keep the existing addLoopRegion bridge path.
        if official_evaluate_transport_available(adapter):
            from batchweaponiser.fmod.fmod_parameter_conditions import official_apply_this_plan_loop_region
            data = _substitute_operation_data(op, created_refs)
            from batchweaponiser.fmod.fmod_marker_tracks import (
                bind_loop_region_event_from_prior_marker_track,
            )
            bind_loop_region_event_from_prior_marker_track(op, data, plan, created_refs)
            try:
                return official_apply_this_plan_loop_region(
                    adapter, data, expected_identity=expected_identity, plan_id=plan_id,
                    operation_id=op.id,
                )
            except Exception as exc:
                raise FmodApplyRefused(
                    str(exc),
                    phase="loop_region_official_evaluate",
                    confirmation=None,
                    public_execution_qualified=False,
                    writes_may_have_applied=True,
                    state_uncertain=True,
                ) from exc
    if op.type == "create_event":
        try:
            validate_create_event_fields(op.data)
        except ValueError as exc:
            raise FmodApplyRefused(str(exc)) from exc
    data = _substitute_operation_data(op, created_refs)
    from batchweaponiser.fmod.fmod_envelope_creation import standalone_envelope
    if op.type=='set_property' and data.get('property')=='isCutoff':
        from batchweaponiser.fmod.fmod_scalars import refuse_unscoped_multisound_cutoff
        refuse_unscoped_multisound_cutoff(adapter, data)
    if standalone_envelope(op):
        return _apply_standalone_envelope(adapter, op, data, plan_id=plan_id, scoped=scoped,envelope_batch_graphs=envelope_batch_graphs,
            envelope_prefix_graph=envelope_prefix_graph)
    if op.type == "add_playlist_single_sound" and container_audio_bindings is not None:
        original_audio = op.data["audio_file"]
        if not original_audio.startswith("op:"):
            if original_audio not in container_audio_bindings:
                raise FmodApplyRefused("Reviewed playlist audio GUID binding is missing")
            data["audio_file"] = container_audio_bindings[original_audio]
    from batchweaponiser.fmod.fmod_playlist_apply import (
        PLAYLIST_APPLY_TYPES,
        PlaylistApplyContext,
        apply_playlist_operation,
    )
    if op.type in PLAYLIST_APPLY_TYPES:
        return apply_playlist_operation(
            adapter,
            op,
            data,
            PlaylistApplyContext(
                plan_id=plan_id,
                created_refs=created_refs,
                reference_graphs=reference_graphs if reference_graphs is not None else {},
                scoped=scoped,
            ),
        )
    from batchweaponiser.fmod.fmod_scalars import (
        ScalarApplyContext,
        apply_scoped_scalar_property,
        is_scoped_scalar,
    )
    if op.type == "set_property" and (scoped or is_scoped_scalar(data)):
        return apply_scoped_scalar_property(
            adapter,
            op,
            data,
            ScalarApplyContext(
                plan_id=plan_id,
                reference_graphs=reference_graphs if reference_graphs is not None else {},
                scoped=scoped,
            ),
        )
    if op.type in {"set_this_plan_fade_in_curve", "set_this_plan_fade_out_curve"}:
        from batchweaponiser.fmod.fmod_fade_curves import (
            official_apply_proved_this_plan_fade_curve,
            proved_this_plan_fade_surface,
            this_plan_fade_public_write_refusal,
            validate_this_plan_fade_request,
        )
        if proved_this_plan_fade_surface(op, plan=plan) is None:
            raise FmodApplyRefused(this_plan_fade_public_write_refusal())
        if not scoped:
            raise FmodApplyRefused("this-plan fade writes require independent authorization_scope")
        if expected_identity is None:
            raise FmodApplyRefused("this-plan fade writes require live project identity")
        side = "in" if op.type == "set_this_plan_fade_in_curve" else "out"
        try:
            request = validate_this_plan_fade_request(op.data, side=side)
        except ValueError as exc:
            raise FmodApplyRefused(str(exc)) from exc
        event_id = data.get("event")
        sound_id = data.get("ref")
        if event_id not in created_refs.values() or sound_id not in created_refs.values():
            raise FmodApplyRefused("this-plan fade write is limited to a same-plan created Event and Sound")
        return official_apply_proved_this_plan_fade_curve(
            adapter, event_id=str(event_id), sound_id=str(sound_id),
            length=request["length"], expected_identity=expected_identity,
            side=side,
            curve_shape_omitted=request.get("curve_shape_omitted") is True,
            curve_shape=request.get("curve_shape"),
        )
    if op.type in {"set_existing_fade_in_curve", "set_existing_fade_out_curve", "set_existing_fixture_fade_in_curve", "set_existing_fixture_fade_out_curve"}:
        from batchweaponiser.fmod.fmod_existing_fixture_fade import (
            EXISTING_FADE_MODIFY_TYPES,
            existing_fixture_fade_public_write_refusal,
            official_apply_existing_fixture_fade_curve,
            proved_existing_fixture_fade_surface,
            validate_existing_fixture_fade_request,
        )
        from batchweaponiser.fmod.fmod_existing_fixture_fade import (
            mechanical_existing_fade_qualifications,
        )
        from batchweaponiser.fmod.fmod_fade_curves import validate_this_plan_fade_request
        if proved_existing_fixture_fade_surface(op, plan=plan) is None:
            raise FmodApplyRefused(existing_fixture_fade_public_write_refusal())
        if not scoped:
            raise FmodApplyRefused("existing fade writes require independent authorization_scope")
        if expected_identity is None:
            raise FmodApplyRefused("existing fade writes require live project identity")
        side = EXISTING_FADE_MODIFY_TYPES[op.type]
        try:
            request = validate_existing_fixture_fade_request(op.data, side=side)
        except ValueError as exc:
            raise FmodApplyRefused(str(exc)) from exc
        event_id = data.get("event")
        sound_id = data.get("ref")
        mechanical = mechanical_existing_fade_qualifications(op, plan=plan)
        if mechanical is not None:
            return official_apply_existing_fixture_fade_curve(
                adapter, event_id=str(event_id), sound_id=str(sound_id),
                length=request["length"], expected_identity=expected_identity, side=side,
                curve_shape_omitted=request.get("curve_shape_omitted") is True,
                curve_shape=request.get("curve_shape"),
                source_length=request["length"],
                source_curve_shape=request.get("curve_shape"),
                source_curve_shape_omitted=request.get("curve_shape_omitted") is True,
            )
        if event_id not in created_refs.values() or sound_id not in created_refs.values():
            raise FmodApplyRefused("journaled existing fade write is limited to a same-plan created Event and Sound")
        source = None
        for prior in plan.operations:
            if prior is op:
                break
            if {"set_this_plan_fade_in_curve": "in", "set_this_plan_fade_out_curve": "out"}.get(prior.type) != side:
                continue
            if str((prior.data or {}).get("ref")) not in {str(op.data.get("ref")), "op:" + str(getattr(op, "id", "")) } and str(created_refs.get(str((prior.data or {}).get("ref")) or "")) != str(sound_id):
                # compare after resolution: prior ref may still be op:programmer
                if created_refs.get(str((prior.data or {}).get("ref") or "")) != sound_id and str((prior.data or {}).get("ref")) != str(op.data.get("ref")):
                    continue
            try:
                source = validate_this_plan_fade_request(prior.data, side=side)
            except ValueError as exc:
                raise FmodApplyRefused(str(exc)) from exc
        if source is None or float(source["length"]) <= 0:
            raise FmodApplyRefused(existing_fixture_fade_public_write_refusal("missing journaled official setFade* pre-image source"))
        return official_apply_existing_fixture_fade_curve(
            adapter, event_id=str(event_id), sound_id=str(sound_id),
            length=request["length"], expected_identity=expected_identity, side=side,
            curve_shape_omitted=request.get("curve_shape_omitted") is True,
            curve_shape=request.get("curve_shape"),
            source_length=source["length"],
            source_curve_shape=source.get("curve_shape"),
            source_curve_shape_omitted=source.get("curve_shape_omitted") is True,
        )

    if op.type in {"set_existing_fade_in_point_properties", "set_existing_fade_out_point_properties"}:
        from batchweaponiser.fmod.fmod_existing_fixture_fade import (
            EXISTING_FADE_POINT_PROPERTY_TYPES,
            existing_fixture_fade_public_write_refusal,
            official_apply_existing_fade_point_properties,
            proved_existing_fixture_fade_surface,
            validate_existing_fade_point_property_request,
        )
        if proved_existing_fixture_fade_surface(op, plan=plan) is None:
            raise FmodApplyRefused(existing_fixture_fade_public_write_refusal())
        if not scoped:
            raise FmodApplyRefused("existing fade writes require independent authorization_scope")
        if expected_identity is None:
            raise FmodApplyRefused("existing fade writes require live project identity")
        side = EXISTING_FADE_POINT_PROPERTY_TYPES[op.type]
        try:
            request = validate_existing_fade_point_property_request(op.data, side=side)
        except ValueError as exc:
            raise FmodApplyRefused(str(exc)) from exc
        event_id = data.get("event")
        sound_id = data.get("ref")
        if not event_id or not sound_id:
            raise FmodApplyRefused("existing fade point-property write requires resolved Event and Sound ids")
        return official_apply_existing_fade_point_properties(
            adapter, event_id=str(event_id), sound_id=str(sound_id), side=side,
            start=request["start"], end=request["end"],
            expected_identity=expected_identity,
        )

    if op.type == "official_delete_this_plan_fade_objects":
        from batchweaponiser.fmod.fmod_fade_curves import this_plan_fade_public_write_refusal
        raise FmodApplyRefused(this_plan_fade_public_write_refusal())
        if not scoped:
            raise FmodApplyRefused("this-plan fade official delete requires independent authorization_scope")
        if data.get("event") not in created_refs.values():
            raise FmodApplyRefused("this-plan fade official delete is limited to a same-plan created Event")
        event_id = data["event"]
        details = adapter.call_bridge("deleteThisPlanJournaledFadeObjects", {
            "planId": plan_id, "operationId": op.id,
        }, kind="write")
        if type(details) is not dict or details.get("official_delete_confirmed") is not True:
            raise FmodApplyRefused(
                "official this-plan fade deleteObject was not completely proved",
                writes_may_have_applied=True, state_uncertain=False,
                official_delete_confirmed=False, event_cascade_used=False, length_zero_used=False,
            )
        event_row = adapter.resolve(event_id) or {}
        if event_row.get("entity") != "Event" or event_row.get("isValid") is False:
            raise FmodApplyRefused(
                "this-plan Event was not still live after official fade deleteObject; Event cascade cannot be relabeled as independent fade recovery",
                writes_may_have_applied=True,
                official_delete_confirmed=False, event_cascade_used=False, length_zero_used=False,
            )
        return {
            **details,
            "event_still_live_after_official_fade_delete": True,
            "independent_fade_recovery_confirmed": True,
            "event_cascade_used": False,
            "length_zero_used": False,
            "general_fade_apply_supported": False,
        }
    if op.type in {"set_fade_in_curve", "set_fade_out_curve"}:
        from batchweaponiser.fmod.fmod_fade_curves import (
            validate_fade_curve_graph, allowed_fade_graph_delta, fade_delta_receipt, FADE_METHODS,
        )
        if not scoped:
            raise FmodApplyRefused("Fade curve writes require independent authorization_scope")
        cache = reference_graphs if reference_graphs is not None else {}
        event = adapter.resolve(data["event"]) or {}
        event_id = event.get("id")
        entry = cache.get(event_id)
        draft_hash = data["expected_event_graph_sha256"]
        if entry and entry["draft_hash"] != draft_hash:
            raise FmodApplyRefused("Fade batch has inconsistent initial Event graph hashes")
        live_data = {**data, "expected_event_graph_sha256": entry["expected_hash"] if entry else draft_hash}
        side = "in" if op.type == "set_fade_in_curve" else "out"
        try:
            preview = validate_fade_curve_graph(adapter, live_data, side=side)
        except ValueError as exc:
            raise FmodApplyRefused(str(exc)) from exc
        if not preview["apply_supported"]:
            raise FmodApplyRefused(
                preview["implementation_boundary"],
                writes_may_have_applied=False, state_uncertain=False,
                native_qualified=False, runtime_qualified=False,
                fade_receipt=fade_delta_receipt(preview, method_invoked=False, observed_presence_after=None),
            )
        before = preview["graph"]
        details, after = None, None
        recovery_confirmed = False
        try:
            details = adapter.call_bridge("setFadeCurve", {
                "planId": plan_id, "operationId": op.id, "ref": preview["sound"]["id"],
                "event": event_id, "side": side, "length": preview["length"],
                **({} if preview["curve_shape_omitted"] else {"curveShape": preview["curve_shape"]}),
                "expectedFadePresence": preview["expected_fade_presence"],
                "beforeGraph": before,
            }, kind="write")
            after = adapter.inspect_event_graph(str(event_id), max_nodes=10000)
            allowed_fade_graph_delta(before, after, preview["sound"]["id"], preview["relationship"])
            from batchweaponiser.fmod.fmod_fade_curves import observed_fade_presence
            observed_after = observed_fade_presence(after, preview["sound"]["id"], preview["relationship"])
            receipt = fade_delta_receipt(preview, method_invoked=True, observed_presence_after=observed_after)
        except Exception as exc:
            recovered = False
            try:
                adapter.call_bridge("setFadeCurve", {
                    "planId": plan_id, "operationId": op.id, "ref": preview["sound"]["id"],
                    "event": event_id, "side": side, "length": 0,
                    "expectedFadePresence": "present",
                    "beforeGraph": after or before, "recovery": True,
                }, kind="write")
                restored = adapter.inspect_event_graph(str(event_id), max_nodes=10000)
                from batchweaponiser.fmod.fmod_fade_curves import observed_fade_presence
                from batchweaponiser.fmod.fmod_scalars import require_complete_graph
                require_complete_graph(restored)
                from batchweaponiser.fmod.fmod_fade_curves import confirm_fade_recovery, collect_fade_side_object_ids
                tracked = collect_fade_side_object_ids(after or before, preview["sound"]["id"], preview["relationship"])
                proof = confirm_fade_recovery(
                    adapter, before_graph=before, after_graph=restored,
                    sound_id=preview["sound"]["id"], relationship=preview["relationship"],
                    created_object_ids=tracked,
                )
                recovered = proof["recovery_confirmed"]
                if recovered:
                    allowed_fade_graph_delta(restored, before, preview["sound"]["id"], preview["relationship"])
                recovery_confirmed = proof["recovery_confirmed"]
            except Exception:
                recovered = False
                recovery_confirmed = False
            raise FmodApplyRefused(str(exc), before_graph=before, after_graph=after,
                                   bridge_result=details, cause_details=_exception_details(exc),
                                   fade_receipt=fade_delta_receipt(
                                       preview, method_invoked=True,
                                       observed_presence_after=None, recovered=recovered,
                                       recovery_confirmed=recovery_confirmed),
                                   writes_may_have_applied=True, state_uncertain=not recovery_confirmed,
                                   native_qualified=False) from exc
        cache[event_id] = {"draft_hash": draft_hash, "expected_hash": after["graph_sha256"],
            "bank_ids": sorted(edge["target"] for edge in after["edges"] if edge["source"] == event_id and edge["relationship"] == "banks")}
        return {**details, "before_graph": before, "after_graph": after,
            "graph_delta_verified": True, "fade_receipt": receipt,
            "native_qualified": False, "runtime_qualified": False,
            "numeric_readback_official": False}
    from batchweaponiser.fmod.fmod_references import (
        ReferenceApplyContext,
        apply_assign_to_bank,
        apply_set_reference,
    )
    if op.type == "set_reference":
        return apply_set_reference(
            adapter,
            op,
            data,
            ReferenceApplyContext(
                plan_id=plan_id,
                reference_graphs=reference_graphs if reference_graphs is not None else {},
                reference_leaves=reference_leaves,
                scoped=scoped,
            ),
        )
    if op.type == "assign_to_bank" and scoped and not str(op.data.get("event", "")).startswith("op:"):
        return apply_assign_to_bank(
            adapter,
            op,
            data,
            ReferenceApplyContext(
                plan_id=plan_id,
                reference_graphs=reference_graphs if reference_graphs is not None else {},
                reference_leaves=reference_leaves,
                scoped=scoped,
            ),
        )
    if op.type == "add_event_builtin_effect" and data.get("effect_type") == "Sidechain":
        from batchweaponiser.fmod.fmod_builtin_effects import official_apply_live_proved_sidechain_effect
        try:
            return official_apply_live_proved_sidechain_effect(
                adapter, data, expected_identity=expected_identity,
            )
        except Exception as exc:
            raise FmodApplyRefused(
                str(exc),
                phase="sidechain_effect_official_evaluate",
                confirmation=None,
                public_execution_qualified=False,
                writes_may_have_applied=True,
                state_uncertain=True,
            ) from exc
    if op.type == "import_audio":
        source = Path(str(data.get("source_file") or ""))
        expected_source_sha = str(data.get("source_sha256") or "")
        current_source_sha = _require_import_source_observation(source,data.get("source_observation"),
            operation_id=op.id)["sha256"]
        if not expected_source_sha or current_source_sha != expected_source_sha:
            raise FmodApplyRefused(
                "The reviewed WAV changed immediately before import; aborting the open plan without importing it.",
                source_file=str(source),
                expected_sha256=expected_source_sha,
                actual_sha256=current_source_sha,
            )
    calls: dict[str, tuple[str, dict[str, Any]]] = {
        "create_event_folder": (
            "createEventFolder",
            {"name": data.get("name"), "parentFolder": data.get("parent_folder")},
        ),
        "import_audio": (
            "importAudio",
            {
                "sourceFile": data.get("source_file"),
                "assetRelativePath": data.get("expected_asset_rel"),
            },
        ),
        "create_event": (
            "createEvent",
            {
                "name": data.get("name"),
                "parentFolder": data.get("parent_folder"),
                "withSpatializer": bool(data.get("with_spatializer", False)),
            },
        ),
        "add_single_instrument": (
            "addSingleInstrument",
            {
                "event": data.get("event"),
                "audioFile": data.get("audio_file"),
                "trackName": data.get("track_name") or "Audio 1",
                "startSeconds": data.get("start_seconds", 0.0),
                "lengthSeconds": data.get("length_seconds"),
            },
        ),
        "attach_parameter_preset": (
            "attachParameterPreset",
            {"event": data.get("event"), "parameter": data.get("parameter")},
        ),
        "create_group_track": (
            "createGroupTrack",
            {"event": data.get("event"), "name": data.get("name")},
        ),
        "create_timeline_track": (
            "createTimelineTrack", {"event": data.get("event"), "name": data.get("name")},
        ),
        "add_timeline_multi_instrument": (
            "addTimelineMultiInstrument", {"event": data.get("event"), "track": data.get("track"),
                "startSeconds": data.get("start_seconds"), "lengthSeconds": data.get("length_seconds")},
        ),
        "add_timeline_event_instrument": (
            "addTimelineEventInstrument", {"event": data.get("event"), "track": data.get("track"),
                "targetEvent": data.get("target_event"), "name": data.get("name"),
                "startSeconds": data.get("start_seconds"), "lengthSeconds": data.get("length_seconds")},
        ),
        "add_timeline_programmer_sound": (
            "addTimelineProgrammerSound", {"event": data.get("event"), "track": data.get("track"),
                "startSeconds": data.get("start_seconds"), "lengthSeconds": data.get("length_seconds")},
        ),
        "add_event_plugin_effect": (
            "addEventPluginEffect", {"event": data.get("event"),
                "pluginIdentifier": data.get("plugin_identifier")},
        ),
        "add_event_builtin_effect": (
            "addEventBuiltinEffect", {"event": data.get("event"),
                "effectType": data.get("effect_type")},
        ),
        "create_return_track": (
            "addEventReturnTrack", {"event": data.get("event"),
                "name": data.get("name")},
        ),
        "create_marker_track": (
            "addEventMarkerTrack", {"event": data.get("event")},
        ),
        "add_named_marker": (
            "addNamedMarker", {"track": data.get("track"),
                "name": data.get("name"), "position": data.get("position_seconds")},
        ),
        "add_loop_region": (
            "addLoopRegion", {"track": data.get("track"),
                "name": data.get("name"), "position": data.get("position_seconds"),
                "length": data.get("length_seconds"), "loopMode": data.get("loop_mode")},
        ),
        "add_sustain_point": (
            "addSustainPoint", {"track": data.get("track"),
                "position": data.get("position_seconds")},
        ),
        "add_transition_marker": (
            "addTransitionMarker", {"track": data.get("track"),
                "position": data.get("position_seconds"),
                "destination": data.get("destination")},
        ),
        "add_transition_region": (
            "addTransitionRegion", {"track": data.get("track"),
                "position": data.get("position_seconds"),
                "length": data.get("length_seconds"),
                "destination": data.get("destination")},
        ),
        "add_project_tag": (
            "addProjectTag", {"name": data.get("name"),
                "workspace": data.get("workspace"),
                "expectedNamespaceSha256": data.get("expected_namespace_sha256")},
        ),
        "add_playlist_single_sound": (
            "addPlaylistSingleSound", {"container": data.get("container"),
                "audioFile": data.get("audio_file"), "name": data.get("name")},
        ),
        "add_command_sound": (
            # commandTarget/targetValue are forwarded only when the reviewed plan
            # actually carries them: absence means the factory defaults (no target,
            # targetValue 0) and must stay distinguishable from an explicit null.
            "createCommandSound", {"event": data.get("event"),
                "commandType": data.get("command_type"), "name": data.get("name"),
                **({"commandTarget": data["command_target"]} if "command_target" in data else {}),
                **({"targetValue": data["target_value"]} if "target_value" in data else {})},
        ),
        "initialize_playlist_weights": (
            "initializePlaylistWeights", {"container": data.get("container"), "entries": data.get("entries")},
        ),
        "add_parameter_single_instrument": (
            "addParameterSingleInstrument",
            {
                "track": data.get("track"), "parameter": data.get("parameter"),
                "parameterValue": data.get("parameter_value"),
                "audioFile": data.get("audio_file"), "transition": data.get("transition"),
            },
        ),
        "add_instrument_adsr": (
            "addInstrumentAdsr",
            {
                "instrument": data.get("instrument"), "attackMs": data.get("attack_ms"),
                "releaseMs": data.get("release_ms"), "initialDb": data.get("initial_db"),
                **{wire: data[field] for field, wire in (("hold_ms", "holdMs"), ("decay_ms", "decayMs")) if field in data},
                "peakDb": data.get("peak_db"), "sustainDb": data.get("sustain_db"),
                "finalDb": data.get("final_db"), "expectedCutoff": data.get("expected_is_cutoff"),
            },
        ),
        "set_event_max_voices": (
            "setEventMaxVoices",
            {"event": data.get("event"), "value": data.get("value"), "expectedCurrent": data.get("expected_current")},
        ),
        "create_bank": (
            "createBank",
            {"name": data.get("name"), "parentFolder": data.get("parent_folder")},
        ),
        "create_mixer_group": (
            "createMixerGroup",
            {"name": data.get("name"), "output": data.get("output")},
        ),
        "assign_to_bank": (
            "assignToBank",
            {"event": data.get("event"), "bank": data.get("bank")},
        ),
        "route_event_output": (
            "routeEventOutput",
            {"event": data.get("event"), "bus": data.get("bus")},
        ),
        "set_property": (
            "setProperty",
            {
                "ref": data.get("ref"),
                "property": data.get("property"),
                "value": data.get("value"),
                **(
                    {"expectedCurrent": data.get("expected_current")}
                    if "expected_current" in data
                    else {}
                ),
            },
        ),
    }
    if op.type == "verify_parameter_selector":
        return _verify_parameter_selector(adapter, data)
    if op.type == "verify":
        checks = [step for step in (creation_namespace or {}).get('steps', [])
                  if step.get('operation_id') == op.id and step.get('kind') in
                  {'symbolic_namespace_path', 'symbolic_namespace_count'}]
        if checks:
            if len(checks) != 1:
                raise FmodApplyRefused('Ambiguous reviewed creation namespace check')
            if checks[0]['kind'] == 'symbolic_namespace_count':
                from batchweaponiser.fmod.fmod_creation_namespace_projection import verify_creation_count_readback
                return verify_creation_count_readback(adapter, data, _substitute_creation_check(checks[0], created_refs))
            from batchweaponiser.fmod.fmod_creation_namespace_projection import verify_creation_path_readback
            return verify_creation_path_readback(adapter, data, _substitute_creation_check(checks[0], created_refs))
        return _verify(adapter, data)
    if op.type not in calls:
        raise FmodApplyRefused("Unsupported FMOD Apply operation: " + str(op.type))
    fn, args = calls[op.type]
    args["planId"] = plan_id
    if scoped:
        args["operationId"] = op.id
    try:
        response = adapter.call_bridge(fn, args, kind="write")
        if fn == "initializePlaylistWeights":
            from batchweaponiser.fmod.fmod_playlist_weights import validate_weight_receipt
            try:
                validate_weight_receipt(data, response, prior_created_ids=created_refs.values())
            except (ValueError, TypeError, KeyError) as invalid_receipt:
                raise FmodApplyRefused(str(invalid_receipt), bridge_result=response) from invalid_receipt
        return response
    except Exception as exc:
        selector_creations = {"attachParameterPreset", "createGroupTrack", "addParameterSingleInstrument",
                             "createTimelineTrack", "addTimelineMultiInstrument", "addTimelineEventInstrument", "addTimelineProgrammerSound", "addEventPluginEffect", "addEventBuiltinEffect", "addEventReturnTrack", "addEventMarkerTrack", "addNamedMarker", "addLoopRegion", "addSustainPoint", "addTransitionMarker", "addTransitionRegion", "addProjectTag", "addPlaylistSingleSound", "initializePlaylistWeights",
                             "createCommandSound"}
        named_creations = {"createEventFolder", "createEvent", "createBank", "createMixerGroup"}
        if fn not in {"importAudio", "addInstrumentAdsr", "addSingleInstrument"} | selector_creations | named_creations:
            raise
        # Only an explicit pre-write response establishes no creation effects.
        # Ownership of one new GUID does not prove other model fields unchanged.
        prewrite = bool(isinstance(exc, FmodOperationError) and exc.fn == fn
            and isinstance(exc.detail, dict)
            and exc.detail.get("writes_may_have_applied") is False
            and exc.detail.get("state_uncertain") is not True)
        if fn == "addInstrumentAdsr":
            raise _AdsrCreationCallFailed(str(exc), adsr_creation_outcome_uncertain=not prewrite,
                cause_type=type(exc).__name__, cause_details=_exception_details(exc)) from exc
        if fn == "addSingleInstrument":
            raise _TimelineCreationCallFailed(str(exc), timeline_creation_outcome_uncertain=not prewrite,
                cause_type=type(exc).__name__, cause_details=_exception_details(exc)) from exc
        if fn in named_creations:
            raise _NamedCreationCallFailed(str(exc), named_creation_outcome_uncertain=not prewrite,
                cause_type=type(exc).__name__, cause_details=_exception_details(exc),
                **(_exception_details(exc) if isinstance(exc, FmodOperationError) else {})) from exc
        if fn in selector_creations:
            raise _SelectorCreationCallFailed(str(exc), selector_creation_outcome_uncertain=not prewrite,
                cause_type=type(exc).__name__, cause_details=_exception_details(exc)) from exc
        raise _ImportCallFailed(str(exc), import_outcome_uncertain=not prewrite,
            cause_type=type(exc).__name__, cause_details=_exception_details(exc)) from exc


def _apply_standalone_envelope(adapter: Any, op: Operation, data: dict[str, Any], *, plan_id: str, scoped: bool,
                               envelope_batch_graphs: list[dict[str,Any]] | None = None,
                               envelope_prefix_graph: dict[str,Any] | None = None) -> dict[str, Any]:
    from batchweaponiser.fmod.fmod_envelope_creation import validate_envelope_graph, verify_envelope_delta
    if not scoped:
        raise FmodApplyRefused('Standalone AHDSR requires independent authorization_scope')
    try:
        reviewed_data=deepcopy(data)
        if envelope_prefix_graph is not None:
            from batchweaponiser.fmod.fmod_scalars import require_complete_graph
            require_complete_graph(envelope_prefix_graph)
            reviewed_data['expected_event_graph_sha256']=envelope_prefix_graph['graph_sha256']
        proof = validate_envelope_graph(adapter, reviewed_data)
        if envelope_prefix_graph is not None and proof['before_graph']!=envelope_prefix_graph:
            raise ValueError('Standalone AHDSR authenticated active prefix changed before Bridge')
    except ValueError as exc:
        raise FmodApplyRefused(str(exc), phase='standalone_envelope_preflight', writes_may_have_applied=False) from exc
    wires = {'attack_ms':'attackMs', 'release_ms':'releaseMs', 'hold_ms':'holdMs', 'decay_ms':'decayMs',
             'initial_db':'initialDb', 'peak_db':'peakDb', 'sustain_db':'sustainDb', 'final_db':'finalDb'}
    args = dict(planId=plan_id, operationId=op.id, event=proof['event']['id'], instrument=proof['instrument']['id'],
                beforeGraph=proof['before_graph'], expectedCutoff=True, expectedInstrumentEntity=proof['instrument']['entity'],
                **{wire: data[field] for field, wire in wires.items()})
    if envelope_batch_graphs is not None:
        args['envelopeBatchGraphs']=deepcopy(envelope_batch_graphs)
        if not envelope_batch_graphs and envelope_prefix_graph is not None:args['envelopeBatchActiveOnly']=True
    response, after = None, None
    try:
        response = adapter.call_bridge('addInstrumentAdsr', args, kind='write')
        after = adapter.inspect_event_graph(data['event'], max_nodes=10000)
        verify_envelope_delta(adapter, data, proof['before_graph'], after, response)
        return {**response, 'before_graph': proof['before_graph'], 'after_graph': after, 'graph_delta_verified': True,
                'standalone_envelope': True, 'effective_playback_value_verified': False}
    except Exception as exc:
        prewrite = (isinstance(exc, FmodOperationError) and exc.fn == 'addInstrumentAdsr' and isinstance(exc.detail, dict)
                    and exc.detail.get('writes_may_have_applied') is False and exc.detail.get('state_uncertain') is not True)
        raise _AdsrCreationCallFailed(str(exc), phase='standalone_envelope_creation', adsr_creation_outcome_uncertain=not prewrite,
            before_graph=proof['before_graph'], after_graph=after, bridge_result=response,
            cause_type=type(exc).__name__, cause_details=_exception_details(exc)) from exc


def _verify_parameter_selector(adapter: Any, data: dict[str, Any]) -> dict[str, Any]:
    from batchweaponiser.fmod.fmod_parameter_selector import read_selector_parameter, selector_graph_problems

    graph = adapter.inspect_event_graph(str(data.get("event")), max_nodes=10000)
    parameter = read_selector_parameter(adapter, str(data.get("parameter")))
    problems = selector_graph_problems(adapter, graph, parameter, data)
    if parameter.get("parameter_sha256") != data.get("expected_parameter_sha256"):
        problems.append("Parameter definition changed during Apply")
    if problems:
        raise FmodApplyRefused("Parameter-selector semantic verification failed.", problems=problems,
            phase="selector_graph_verification", after_graph=graph, parameter=parameter, contract=data)
    return {"passed": True, "graph_sha256": graph.get("graph_sha256"), "trigger_slots_exclusive": True,
            "after_graph": graph, "parameter_sha256": parameter.get("parameter_sha256"),
            "release_tails_may_overlap": data.get("transition") == "ahdsr",
            "event_instance_limit": data.get("event_instance_limit")}


def _verify(adapter: Any, data: dict[str, Any]) -> dict[str, Any]:
    from batchweaponiser.fmod.fmod_relationship_checks import graph_relationship_check
    if data.get('check') in {'object_properties', 'descendant_counts', 'object_reference', 'soundbank_inclusion', 'playlist_configuration', 'command_configuration', 'event_action'} or graph_relationship_check(data):
        from batchweaponiser.fmod.fmod_verify import verify_fmod_readonly, FmodVerificationError
        try:
            return verify_fmod_readonly(adapter, data)
        except FmodVerificationError as exc:
            raise FmodApplyRefused(str(exc), verification=exc.details) from exc
    ref = data.get("ref")
    found = adapter.resolve(ref) if isinstance(ref, str) else None
    check = data.get("check")
    if check == "object_exists":
        passed = found is not None
    elif check == "object_absent":
        passed = found is None
    elif check == "property_equals":
        from batchweaponiser.fmod.fmod_scalars import scalar_equal
        described = adapter.describe_object(ref) if found is not None else None
        passed = bool(
            described
            and data.get('property') in (described.get('properties') or {})
            and scalar_equal(described['properties'][data['property']], data.get('expected'))
        )
    elif check == "relationship_contains":
        described = adapter.describe_object(ref) if found is not None else None
        destinations = (
            ((described or {}).get("relationships") or {})
            .get(data.get("relationship"), {})
            .get("destinations", [])
        )
        passed = data.get("expected") in destinations
    else:
        raise FmodApplyRefused("Unsupported verify check: " + str(check))
    if not passed:
        raise FmodApplyRefused("FMOD verify failed: " + str(check) + " on " + str(ref))
    return {"check": check, "ref": ref, "passed": True}


def _substitute_operation_data(op: Operation, created_refs: dict[str, str]) -> dict[str, Any]:
    """Bind only typed reference slots; names and scalar values remain literal."""
    from batchweaponiser.fmod.fmod_plan import reference_fields
    data = deepcopy(op.data)

    def bind(row, fields):
        for field in fields:
            if field in row:
                row[field] = _substitute(row[field], created_refs)

    bind(data, reference_fields(op.type))
    if op.type == 'set_property':
        bind(data, ('event',))
    elif op.type == 'initialize_playlist_weights':
        for row in data.get('entries', []):
            bind(row, ('sound',))
    elif op.type == 'verify_parameter_selector':
        bind(data, ('bank', 'bus'))
        for row in data.get('mappings', []):
            bind(row, ('audio_file',))
    elif op.type == 'verify':
        check = data.get('check')
        if check in {'object_reference', 'relationship_contains'}:
            bind(data, ('event', 'expected'))
        elif check == 'soundbank_inclusion':
            bind(data, ('object_ref',))
        elif check in {'command_configuration', 'event_action'}:
            bind(data, ('event',))
            bind(data['expected'], ('target',))
        elif check == 'playlist_configuration':
            bind(data, ('event',))
            for row in data['expected']['entries']:
                bind(row, ('sound', 'audio_file'))
    return data


def _substitute_creation_check(check: dict[str, Any], created_refs: dict[str, str]) -> dict[str, Any]:
    """Resolve symbolic census identities without rewriting reviewed names."""
    result = deepcopy(check)
    result['ref'] = _substitute(result['ref'], created_refs)
    rows = result.get('matched', []) + result.get('member_rows', [])
    if 'root' in result:
        rows.append(result['root'])
    for row in rows:
        for key in ('id', 'parent_id'):
            row[key] = _substitute(row[key], created_refs)
    if 'member_refs' in result:
        result['member_refs'] = _substitute(result['member_refs'], created_refs)
    return result


def _substitute(value: Any, created_refs: dict[str, str]) -> Any:
    """Resolve a reference-only value/tree, never arbitrary operation data."""
    if isinstance(value, dict):
        return {key: _substitute(item, created_refs) for key, item in value.items()}
    if isinstance(value, list):
        return [_substitute(item, created_refs) for item in value]
    if isinstance(value, str) and value.startswith("op:"):
        if value not in created_refs:
            raise FmodApplyRefused("No created object is available for " + value)
        return created_refs[value]
    return value


def _resolved_guids(adapter: Any, refs: list[str]) -> list[str]:
    guids: list[str] = []
    for ref in refs:
        found = adapter.resolve(ref)
        if found and found.get("id"):
            guids.append(str(found["id"]))
    return guids


_TRANSIENT_PENDING_METADATA_REASONS = (
    "Pending Metadata changed between observations.",
    "Pending Metadata directory stamps did not stabilize within the observation bound.",
    "Pending directory changed before read.",
    "Pending directory changed while reading.",
    "Pending directory changed while hashing content.",
    "Pending unsaved directory changed while hashing content.",
)
_DIRTY_TRANSIENT_RETRY_ATTEMPTS = 8
_DIRTY_TRANSIENT_RETRY_PAUSE_SECONDS = 0.1


def _live_dirty_state(adapter: Any) -> dict[str, Any]:
    """Known evidence requires explicit booleans, never Python truthiness.

    allow_dirty permits an observed dirty project; it must not permit an
    unknown or malformed observation. Keep the raw reply for diagnostics.

    Official 2.03.14 create/deleteObject can still be serializing unsaved
    Event XML when identity is rechecked. A single mid-window pending change
    stays unknown from read_local_unsaved; this helper retries only those
    transient official-serializer reasons, then requires a later known
    observation. Ongoing or unrelated unknown dirty state still fails closed.
    """
    dirty = adapter.is_dirty()
    attempts = 0
    while (
        attempts < _DIRTY_TRANSIENT_RETRY_ATTEMPTS
        and isinstance(dirty, dict)
        and dirty.get("known") is not True
        and str(dirty.get("reason") or "") in _TRANSIENT_PENDING_METADATA_REASONS
    ):
        time.sleep(_DIRTY_TRANSIENT_RETRY_PAUSE_SECONDS)
        dirty = adapter.is_dirty()
        attempts += 1
    if (not isinstance(dirty, dict) or dirty.get("known") is not True
            or type(dirty.get("dirty")) is not bool):
        reason = dirty.get("reason") if isinstance(dirty, dict) else "malformed reply"
        raise FmodApplyRefused(
            "FMOD dirty state is unknown or malformed: " + str(reason),
            dirty_state=deepcopy(dirty),
        )
    return dirty



def pending_packaged_bridge_upgrade_ok(integrity: dict[str, Any] | None) -> bool:
    """True only when Save may proceed with a unique loaded managed copy whose
    on-disk bytes lag the current packaged source.

    Apply and upgrade stay closed in this state. The only allowed problems are
    the packaged-vs-disk hash mismatch. User-scope copies, strays, version or
    schema drift, missing files, or any other integrity problem stay refused.
    """
    if not isinstance(integrity, dict):
        return False
    if integrity.get("installed") is not True or integrity.get("loaded") is not True:
        return False
    handshake = integrity.get("handshake") or {}
    if (
        not isinstance(handshake, dict)
        or handshake.get("version_matches") is not True
        or handshake.get("schema_matches") is not True
        or handshake.get("file_matches_source") is not False
        or not handshake.get("disk_sha256")
        or not handshake.get("source_sha256")
        or handshake.get("disk_sha256") == handshake.get("source_sha256")
    ):
        return False
    copies = integrity.get("copies") or []
    if not isinstance(copies, list) or not copies:
        return False
    project_rows = [row for row in copies if isinstance(row, dict) and row.get("scope") == "project"]
    user_rows = [row for row in copies if isinstance(row, dict) and row.get("scope") == "user"]
    if len(project_rows) != 1 or not project_rows[0].get("file_present"):
        return False
    if project_rows[0].get("sha256") != handshake.get("disk_sha256"):
        return False
    if project_rows[0].get("error"):
        return False
    if project_rows[0].get("stray_bridge_copies"):
        return False
    for row in user_rows:
        if row.get("file_present") or row.get("stray_bridge_copies") or row.get("error"):
            return False
    allowed_exact = {"project bridge file does not match the packaged source."}
    problems = integrity.get("problems") or []
    if not isinstance(problems, list) or not problems:
        return False
    for item in problems:
        text = str(item)
        if text in allowed_exact:
            continue
        if text.startswith("The file at the installed path is not the packaged source (sha256 "):
            continue
        return False
    return True


def _live_identity(
    adapter: Any,
    *,
    expected: dict[str, Any] | None = None,
    allow_dirty: bool = False,
    allow_open_session: bool = False,
    allow_pending_packaged_upgrade: bool = False,
) -> dict[str, Any]:
    info = adapter.check_connection()
    if not info.connected:
        raise FmodApplyRefused("FMOD Studio is not reachable.", warnings=list(info.warnings))
    if not info.project_path:
        raise FmodApplyRefused("The FMOD project has never been saved.")
    dirty = _live_dirty_state(adapter)
    if dirty.get("dirty") and not allow_dirty:
        raise FmodApplyRefused("FMOD has unsaved Metadata changes; Apply is refused.")
    hello = adapter.bridge_hello(client="batchweaponiser-mcp-apply")
    if not isinstance(hello, dict) or type(hello.get("sessionOpen")) is not bool:
        raise FmodApplyRefused("FMOD bridge session state is unknown or malformed.", bridge_hello=deepcopy(hello))
    source = read_bridge_source()
    if (
        str(hello.get("bridgeVersion") or "") != source.version
        or int(hello.get("apiSchema") or -1) != source.api_schema
    ):
        raise FmodApplyRefused("Loaded bridge version/schema does not match packaged source.")
    if hello.get("sessionOpen") and not allow_open_session:
        raise FmodApplyRefused("The bridge already has an open plan session.")
    integrity_probe = getattr(adapter, "inspect_bridge_status", None)
    if integrity_probe is not None:
        integrity = integrity_probe()
    else:
        from batchweaponiser.mcp.fmod_bridge_tools import inspect_bridge_status

        integrity = inspect_bridge_status(adapter)
    handshake = integrity.get("handshake") if isinstance(integrity, dict) else None
    known_source_mismatch = isinstance(handshake, dict) and handshake.get("file_matches_source") is False
    if (not isinstance(integrity, dict) or integrity.get("ready") is not True
            or (known_source_mismatch and not allow_pending_packaged_upgrade)):
        if not (
            allow_pending_packaged_upgrade
            and pending_packaged_bridge_upgrade_ok(integrity if isinstance(integrity, dict) else None)
        ):
            raise FmodApplyRefused(
                "The FMOD bridge is not the unique managed packaged copy.",
                bridge_problems=deepcopy(integrity.get("problems")) if isinstance(integrity, dict) else None,
                bridge_copies=deepcopy(integrity.get("copies")) if isinstance(integrity, dict) else None,
                bridge_integrity=deepcopy(integrity),
            )
    if str(integrity.get("packaged_sha256") or "") != source.sha256:
        raise FmodApplyRefused("Bridge integrity was checked against a different packaged source.")
    details = info.details or {}
    paths = details.get("paths") or {}
    identity = {
        "project_file": str(info.project_path),
        "project_key": str(info.project_key),
        "workspace_id": str(details.get("workspace_id") or ""),
        "studio_version": str(info.tool_version),
        "version_tuple": tuple(info.version_tuple),
        "metadata_dir": str(paths.get("metadata_dir") or ""),
        "unsaved_metadata_dir": str(
            paths.get("unsaved_metadata_dir")
            or (Path(str(info.project_path)).parent / ".unsaved" / "Metadata")
        ),
        "assets_dir": str(
            paths.get("assets_dir")
            or (Path(str(info.project_path)).parent / "Assets")
        ),
        "bridge_version": source.version,
        "bridge_schema": source.api_schema,
        "bridge_source_sha256": source.sha256,
    }
    if not identity["metadata_dir"] or not Path(identity["metadata_dir"]).is_dir():
        raise FmodApplyRefused("The live project's Metadata directory is unavailable.")
    # The integrity scan makes several filesystem and Studio queries. Re-read
    # identity/dirty after it so a project switch inside that window cannot bind
    # the token to a mixed snapshot.
    info_after = adapter.check_connection()
    details_after = info_after.details or {}
    paths_after = details_after.get("paths") or {}
    dirty_after = _live_dirty_state(adapter)
    if (
        not info_after.connected
        or _path_key(info_after.project_path) != _path_key(identity["project_file"])
        or str(info_after.project_key) != identity["project_key"]
        or str(details_after.get("workspace_id") or "") != identity["workspace_id"]
        or tuple(info_after.version_tuple) != identity["version_tuple"]
        or _path_key(paths_after.get("metadata_dir")) != _path_key(identity["metadata_dir"])
        or _path_key(paths_after.get("unsaved_metadata_dir"))
        != _path_key(identity["unsaved_metadata_dir"])
        or _path_key(
            paths_after.get("assets_dir")
            or (Path(str(info_after.project_path)).parent / "Assets")
        )
        != _path_key(identity["assets_dir"])
        or (dirty_after.get("dirty") and not allow_dirty)
    ):
        raise FmodApplyRefused("Live FMOD identity or dirty state changed during verification.")
    if expected:
        for field in (
            "project_file",
            "project_key",
            "workspace_id",
            "studio_version",
            "version_tuple",
            "bridge_version",
            "bridge_schema",
            "bridge_source_sha256",
            "metadata_dir",
            "unsaved_metadata_dir",
            "assets_dir",
        ):
            left = identity[field]
            right = expected[field]
            if field in {"project_file", "metadata_dir", "unsaved_metadata_dir", "assets_dir"}:
                agrees = _path_key(left) == _path_key(right)
            else:
                agrees = left == right
            if not agrees:
                raise FmodApplyRefused(
                    "Live FMOD identity changed during Apply: " + field,
                    expected=right,
                    actual=left,
                )
    return identity


def _confirm_path(confirmed: str, live: str) -> None:
    if not confirmed or _path_key(confirmed) != _path_key(live):
        raise FmodApplyRefused(
            "confirm_project_path must exactly match the project open in FMOD Studio.",
            confirmed=confirmed,
            live_project_path=live,
        )


def _path_key(value: Any) -> str:
    return str(value or "").replace("\\", "/").casefold().rstrip("/")


def _persist_result(
    state: ProjectState, execution: dict[str, Any], result: dict[str, Any]
) -> None:
    # Preserve earlier durable-journal failures if the final log/report also
    # fails. Replacing them here would erase the first failed safety boundary.
    audit_errors = list(result.get('audit_errors') or [])
    try:
        state.log_dir.mkdir(parents=True, exist_ok=True)
        log = state.log_dir / "apply.jsonl"
        line = json.dumps(
            {
                "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "plan_id": execution["id"],
                "token": result["token"],
                "ok": result["ok"],
                "phase": result["phase"],
                "state_uncertain": result["state_uncertain"],
                "error": result.get("error"),
                "completion_error": result.get("completion_error"),
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        with log.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(line + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        result["apply_log"] = log.as_posix()
    except Exception as exc:
        audit_errors.append("apply log: " + str(exc))
    if audit_errors:
        result["audit_errors"] = audit_errors
        result["ok"] = False
        result["state_uncertain"] = True
    try:
        report = state.plan_dir(str(execution["id"])) / (
            "apply_result_" + str(result["token"])
            + ('_completion_failure' if result.get('creation_handoff_error', {}).get('phase') in {'after_report', 'report_publication'} else '')
            + ".json"
        )
        result["report_path"] = report.as_posix()
        _write_json(report, {"plan": execution, "result": result})
    except Exception as exc:
        audit_errors.append("result report: " + str(exc))
        result["audit_errors"] = audit_errors
        result["ok"] = False
        result["state_uncertain"] = True


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    write_json_atomic(path, payload)
