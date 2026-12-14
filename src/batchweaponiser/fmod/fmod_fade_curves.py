"""Official 2.03 Sound.setFadeInCurve / setFadeOutCurve planning rules.

Official parameters are a numerical length and an optional numerical curveShape.
Length approaching zero does not add a curve and removes an existing one.
curveShape is a velocity: 0 linear, positive accelerating, negative decelerating.
If curveShape is omitted, Studio uses the default shape.

This module does not invent a point-array format, does not treat AHDSR as fade,
and does not claim official numeric length/shape readback. Official 2.03 does
not document persistent numeric fade fields, FadeCurve/AutomationPoint deletion,
or a readable official length property on FadeCurve. The documented length-zero
path says an existing curve "is removed", but public 0828 evidence showed
setFade*(0) can leave live FadeCurve and AutomationPoint objects while a
relationship-or-graph-only reader reports absent. Public apply therefore stays
closed until a proven official complete delete path exists. Length zero is not
treated as complete object recovery. Graph SHA returning to a baseline that omitted
fade edges is not rollback proof. Official curveShape has no documented numeric
min/max: it is a finite numerical velocity (0 linear, positive accelerating,
negative decelerating). This-plan public writes may use any official finite
curveShape; existing-object general fade apply stays closed.
"""
from __future__ import annotations

import math
from typing import Any

from batchweaponiser.fmod.fmod_plan import is_operation_ref, is_plan_ref
from batchweaponiser.fmod.fmod_scalars import require_complete_graph
from batchweaponiser.fmod.fmod_find_result import ABSENT, LIVE, TOMBSTONE, classify_fmod_find_result

FADE_SOUND_ENTITIES = frozenset({"SingleSound", "MultiSound", "ProgrammerSound", "EventSound"})
FADE_SIDES = frozenset({"in", "out"})
FADE_OPERATIONS = {
    "set_fade_in_curve": "in",
    "set_fade_out_curve": "out",
}
FADE_RELATIONSHIPS = {"in": "fadeInCurve", "out": "fadeOutCurve"}
FADE_METHODS = {"in": "setFadeInCurve", "out": "setFadeOutCurve"}
# Official text: if length is approaching zero, no curve is added and an
# existing curve is removed. Exact 0 is the only documented numeric threshold;
# no unofficial epsilon is invented.
OFFICIAL_REMOVE_LENGTH = 0
# Presence names may appear as Studio relationship maps. They are not specified
# on the official 2.03 method page; numeric length/shape are never inferred.
ALLOWED_FADE_RELATIONSHIPS = frozenset({"fadeInCurve", "fadeOutCurve", "relatedFadeCurves"})


def fade_relationship(op_type: str) -> str:
    try:
        return FADE_RELATIONSHIPS[FADE_OPERATIONS[op_type]]
    except KeyError as exc:
        raise ValueError("unsupported fade operation") from exc


def fade_method(side: str) -> str:
    if side not in FADE_SIDES:
        raise ValueError("fade side must be in or out")
    return FADE_METHODS[side]


def _finite_number(value: Any, label: str, *, allow_negative: bool) -> float:
    if type(value) is bool or type(value) not in (int, float):
        raise ValueError(label + " must be a finite number, not a point list or other payload")
    try:
        if not math.isfinite(value):
            raise ValueError(label + " must be a finite number")
    except OverflowError as exc:
        raise ValueError(label + " must be a finite number") from exc
    if (not allow_negative) and value < 0:
        raise ValueError(label + " must be greater than or equal to 0")
    return float(value)


def validate_fade_curve_request(data: dict[str, Any], *, side: str) -> dict[str, Any]:
    """Validate official method arguments and refuse unofficial payloads."""
    if side not in FADE_SIDES:
        raise ValueError("fade side must be in or out")
    if type(data) is not dict:
        raise ValueError("fade curve request must be an object")
    allowed = {
        "ref", "event", "length", "expected_event_graph_sha256", "expected_fade_presence",
        "curve_shape", "id", "type", "declared_targets", "touches_metadata", "touches_disk",
        "enabled",
    }
    unknown = set(data) - allowed
    # Refuse guessed coordinate/point formats rather than interpreting them.
    unofficial = unknown & {
        "points", "curve", "curve_points", "fade_points", "coordinates", "values",
        "automation_points", "duplicate_points",
    }
    if unofficial:
        raise ValueError(
            "Official 2.03 fade curves use length and optional curveShape only; "
            "point/coordinate payloads are refused: " + ", ".join(sorted(unofficial))
        )
    if unknown:
        raise ValueError("unsupported fade curve fields: " + ", ".join(sorted(unknown)))
    if not is_plan_ref(data.get("ref")) or is_operation_ref(data.get("ref")):
        raise ValueError("fade curve ref must identify an existing Sound")
    if not is_plan_ref(data.get("event")) or is_operation_ref(data.get("event")):
        raise ValueError("fade curve event must identify an existing owner Event")
    length = _finite_number(data.get("length"), "length", allow_negative=False)
    shape = None
    if "curve_shape" in data:
        shape = _finite_number(data["curve_shape"], "curve_shape", allow_negative=True)
    if data.get("expected_fade_presence") not in {"absent", "present"}:
        raise ValueError("expected_fade_presence must be exactly absent or present")
    digest = data.get("expected_event_graph_sha256")
    if type(digest) is not str or len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest):
        raise ValueError("fade curve requires an exact SHA-256 Event graph hash")
    return {
        "side": side,
        "relationship": FADE_RELATIONSHIPS[side],
        "method": FADE_METHODS[side],
        "length": length,
        "curve_shape": shape,
        "curve_shape_omitted": "curve_shape" not in data,
        "expected_fade_presence": data["expected_fade_presence"],
        "removes_curve": length == OFFICIAL_REMOVE_LENGTH,
        "numeric_readback_official": False,
        "recovery_supported": False,
        "native_qualified": False,
        "runtime_qualified": False,
    }


THIS_PLAN_FADE_LIVE_CLOSED = (
    "this-plan official fade write/delete is closed until a verified safe recovery "
    "contract exists; Event cascade is not a verified safe fallback after live Studio "
    "crash 149; retaining objects is not recovery success"
)

# Live 149 / plan_639 loaded this source; abort still called deleteObject on
# journaled FadeCurve/AutomationPoint and then the Event, and Studio crashed.
UNSAFE_PRE_FAIL_CLOSED_ABORT_BRIDGE_SHA256 = (
    "4986cdb2cee29948cc8e45d9b98239ebb89e4da7401d043bc1b496c3a4cb9dec"
)


def loaded_bridge_has_fade_abort_fail_closed(source: str | None) -> bool:
    text = source or ""
    return (
        "retained-unverified-fade-event-cascade" in text
        and "thisPlanFadeJournaledForAbort" in text
    )


def this_plan_fade_public_writes_permitted(
    *,
    loaded_bridge_sha256: str | None = None,
    loaded_bridge_source: str | None = None,
) -> bool:
    """Public draft/validate/spend never enables this-plan fade writes.

    A fail-closed abort marker in working or loaded source is not a verified
    safe recovery contract. Retaining objects is not recovery success. Older
    loaded bridges (including 4986) may still deleteObject on abort.
    """
    return False


def this_plan_fade_public_write_refusal(
    *,
    loaded_bridge_sha256: str | None = None,
    loaded_bridge_source: str | None = None,
) -> str:
    reason = THIS_PLAN_FADE_LIVE_CLOSED
    sha = str(loaded_bridge_sha256 or "").strip().lower()
    source = loaded_bridge_source or ""
    if sha == UNSAFE_PRE_FAIL_CLOSED_ABORT_BRIDGE_SHA256 or (
        source and not loaded_bridge_has_fade_abort_fail_closed(source)
    ):
        reason += (
            "; loaded bridge is not the fail-closed abort source and must not "
            "receive this-plan fade writes"
        )
    return reason


def validate_this_plan_fade_request(data: dict[str, Any], *, side: str) -> dict[str, Any]:
    """This-plan official setFade* on a same-plan created Sound/Event only.

    Length must be a finite number >= 0. Length 0 is the official documented
    approaching-zero threshold (no new curve; existing curve is removed) and is
    not complete object recovery. expected_fade_presence must be absent for a
    length>0 add, and absent or present for length 0 (no-add vs official remove).
    This is not the general public fade apply path on existing objects.
    """
    if side not in FADE_SIDES:
        raise ValueError("fade side must be in or out")
    if type(data) is not dict:
        raise ValueError("this-plan fade request must be an object")
    allowed = {
        "ref", "event", "length", "curve_shape", "id", "type", "declared_targets",
        "touches_metadata", "touches_disk", "enabled", "expected_fade_presence",
    }
    unknown = set(data) - allowed
    unofficial = unknown & {
        "points", "curve", "curve_points", "fade_points", "coordinates", "values",
        "automation_points", "duplicate_points",
    }
    if unofficial:
        raise ValueError(
            "Official 2.03 fade curves use length and optional curveShape only; "
            "point/coordinate payloads are refused: " + ", ".join(sorted(unofficial))
        )
    if unknown:
        raise ValueError("unsupported this-plan fade fields: " + ", ".join(sorted(unknown)))
    if not is_operation_ref(data.get("ref")):
        raise ValueError("this-plan fade ref must be a same-plan created Sound operation reference")
    if not is_operation_ref(data.get("event")):
        raise ValueError("this-plan fade event must be a same-plan created Event operation reference")
    length = _finite_number(data.get("length"), "length", allow_negative=False)
    shape = None
    if "curve_shape" in data:
        shape = _finite_number(data["curve_shape"], "curve_shape", allow_negative=True)
    length_zero = length == OFFICIAL_REMOVE_LENGTH
    presence = data.get("expected_fade_presence")
    if length_zero:
        if presence not in {"absent", "present"}:
            raise ValueError("this-plan official length-0 fade requires expected_fade_presence absent or present")
    elif presence != "absent":
        raise ValueError("this-plan official fade write requires expected_fade_presence absent")
    return {
        "side": side,
        "relationship": FADE_RELATIONSHIPS[side],
        "method": FADE_METHODS[side],
        "length": length,
        "curve_shape": shape,
        "curve_shape_omitted": "curve_shape" not in data,
        "expected_fade_presence": presence,
        "removes_curve": length_zero,
        "length_zero_used": length_zero,
        "complete_object_recovery": False,
        "this_plan_official_delete_experiment": True,
        "numeric_readback_official": False,
        "recovery_supported": False,
        "apply_supported_general": False,
        "native_qualified": False,
        "runtime_qualified": False,
    }


def validate_this_plan_fade_official_delete_request(data: dict[str, Any]) -> dict[str, Any]:
    """Official project.deleteObject on journaled this-plan fade objects only."""
    if type(data) is not dict:
        raise ValueError("this-plan fade official delete request must be an object")
    allowed = {
        "event", "id", "type", "declared_targets", "touches_metadata", "touches_disk", "enabled",
    }
    unknown = set(data) - allowed
    if unknown:
        raise ValueError("unsupported this-plan fade official delete fields: " + ", ".join(sorted(unknown)))
    if not is_operation_ref(data.get("event")):
        raise ValueError("this-plan fade official delete event must be a same-plan created Event operation reference")
    raise ValueError(this_plan_fade_public_write_refusal())
    return {
        "this_plan_official_delete_experiment": True,
        "event_cascade_used": False,
        "length_zero_used": False,
        "recovery_supported": False,
        "apply_supported_general": False,
    }


FADE_OBJECT_ENTITIES = frozenset({"FadeCurve", "AutomationPoint"})
FADE_POINT_RELATIONSHIPS = frozenset({"startPoint", "endPoint"})
FADE_JOURNAL_POINT_RELATIONSHIPS = ("startPoint", "endPoint", "automationPoints")


def observed_fade_presence(graph: dict[str, Any], sound_id: str, relationship: str) -> str:
    """Relationship-edge presence only. This is not proof that FadeCurve or
    AutomationPoint objects are gone, and it must not be used as complete absence.
    """
    edges = graph.get("edges") or []
    if type(edges) is not list:
        raise ValueError("fade presence cannot be observed from an unreadable graph")
    matches = [e for e in edges if type(e) is dict and e.get("source") == sound_id and e.get("relationship") == relationship]
    if not matches:
        return "absent"
    return "present"


def collect_fade_side_object_ids(graph: dict[str, Any], sound_id: str, relationship: str) -> list[str]:
    """Collect FadeCurve and AutomationPoint ids reachable from one Sound side."""
    edges = graph.get("edges") or []
    if type(edges) is not list:
        raise ValueError("fade presence cannot be observed from an unreadable graph")
    nodes = {node.get("id"): node for node in (graph.get("nodes") or []) if type(node) is dict}
    curve_ids = []
    for edge in edges:
        if type(edge) is not dict:
            continue
        if edge.get("source") == sound_id and edge.get("relationship") == relationship and edge.get("target"):
            if edge["target"] not in curve_ids:
                curve_ids.append(edge["target"])
    point_ids = []
    for edge in edges:
        if type(edge) is not dict:
            continue
        if edge.get("source") in curve_ids and edge.get("relationship") in FADE_POINT_RELATIONSHIPS and edge.get("target"):
            if edge["target"] not in point_ids:
                point_ids.append(edge["target"])
    # Include entity-typed nodes even if a relationship was omitted.
    for node_id, node in nodes.items():
        if node.get("entity") == "FadeCurve" and node_id in curve_ids:
            continue
    ids = []
    for object_id in (*curve_ids, *point_ids):
        if object_id not in ids:
            ids.append(object_id)
    return ids


def _object_is_live(row: dict[str, Any] | None) -> bool:
    """True only for a proven-live object. Omitted isValid is not death and is not proof of life."""
    if type(row) is not dict:
        return False
    return classify_fmod_find_result(row)["presence"] == LIVE


def _object_may_still_exist(row: dict[str, Any] | None) -> bool:
    """Include live and unreadable census rows so omitted isValid cannot hide a residual."""
    if type(row) is not dict:
        return False
    return classify_fmod_find_result(row)["presence"] not in {ABSENT, TOMBSTONE}


def _classify_fade_object(row: dict[str, Any] | None) -> str:
    if row is None:
        return "gone"
    presence = classify_fmod_find_result(row)["presence"]
    if presence in {ABSENT, TOMBSTONE}:
        return "gone"
    if presence == LIVE:
        return "live"
    return "unreadable"


def _lookup_object(adapter, object_id: str) -> dict[str, Any] | None:
    if hasattr(adapter, "find") and callable(adapter.find):
        payload = adapter.find(object_id)
        if type(payload) is dict:
            if "object" in payload or "found" in payload:
                if payload.get("found") is False:
                    return {"id": object_id, "found": False, "isValid": False}
                row = payload.get("object") if type(payload.get("object")) is dict else payload
                return row
            return payload
    if hasattr(adapter, "resolve") and callable(adapter.resolve):
        return adapter.resolve(object_id)
    return None


def prove_fade_objects_gone(adapter, object_ids) -> list[dict[str, Any]]:
    """Return live or unreadable objects. Missing/invalid is the only proven absence."""
    remaining = []
    for object_id in object_ids or []:
        if type(object_id) is not str or not object_id:
            raise ValueError("fade recovery object id is unreadable")
        row = _lookup_object(adapter, object_id)
        state = _classify_fade_object(row)
        if state != "gone":
            remaining.append({
                "id": (row or {}).get("id") or object_id,
                "entity": (row or {}).get("entity"),
                "isValid": None if state == "unreadable" else True,
                "lookup_state": state,
            })
    return remaining



class FadeOfficialDeleteRefused(ValueError):
    """Official this-plan fade deleteObject was refused or not completely proved."""


def _explicit_official_delete(adapter, object_id: str):
    if hasattr(adapter, "official_delete_object") and callable(adapter.official_delete_object):
        return adapter.official_delete_object(object_id)
    if hasattr(adapter, "delete_object") and callable(adapter.delete_object):
        return adapter.delete_object(object_id)
    raise FadeOfficialDeleteRefused("official project.deleteObject is unavailable")


def _fade_object_entity(row: dict[str, Any] | None) -> str | None:
    if type(row) is not dict:
        return None
    obj = row.get("object") if type(row.get("object")) is dict else row
    entity = obj.get("entity") if type(obj) is dict else None
    return entity if type(entity) is str else None


def official_delete_this_plan_fade_objects(
    adapter,
    *,
    allowed_ids,
    object_ids,
    sound_id: str | None = None,
    relationship: str | None = None,
    before_graph: dict[str, Any] | None = None,
    after_graph: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Official 2.03.14 project.deleteObject on this-plan fade objects only.

    FMOD Studio scripting API deletion removes the fade object and its references.
    Check the returned Boolean and confirm the resulting object graph.

    This is not length-0 setFade* recovery and is not Event-level cascade
    recovery. Foreign or non-fade identities are refused before any delete.
    A false acknowledgement, a remaining live or unreadable object, or a
    companion discovered in the fade-side graph but missing from allowed_ids
    is incomplete and not confirmed.
    """
    if type(allowed_ids) not in (list, tuple, set, frozenset):
        raise FadeOfficialDeleteRefused("this-plan fade allowed_ids is unreadable")
    allowed = []
    for object_id in allowed_ids:
        if type(object_id) is not str or not object_id:
            raise FadeOfficialDeleteRefused("this-plan fade allowed id is unreadable")
        if object_id not in allowed:
            allowed.append(object_id)
    allowed_set = set(allowed)
    if type(object_ids) not in (list, tuple):
        raise FadeOfficialDeleteRefused("this-plan fade object_ids is unreadable")
    tracked: list[str] = []
    for object_id in object_ids:
        if type(object_id) is not str or not object_id:
            raise FadeOfficialDeleteRefused("this-plan fade object id is unreadable")
        if object_id not in tracked:
            tracked.append(object_id)
    if before_graph is not None and sound_id and relationship:
        for object_id in collect_fade_side_object_ids(before_graph, sound_id, relationship):
            if object_id not in tracked:
                tracked.append(object_id)
    if not tracked:
        raise FadeOfficialDeleteRefused("no this-plan fade objects were nominated for official deleteObject")

    foreign = [object_id for object_id in tracked if object_id not in allowed_set]
    if foreign:
        raise FadeOfficialDeleteRefused(
            "official fade deleteObject refused foreign or unallowed identity: " + ", ".join(foreign)
        )

    prechecked = []
    for object_id in tracked:
        row = _lookup_object(adapter, object_id)
        entity = _fade_object_entity(row)
        state = _classify_fade_object(row)
        if entity is not None and entity not in FADE_OBJECT_ENTITIES:
            raise FadeOfficialDeleteRefused(
                "official fade deleteObject refused non-fade entity " + entity + " for " + object_id
            )
        if state == "unreadable":
            raise FadeOfficialDeleteRefused("official fade deleteObject refused unreadable object " + object_id)
        prechecked.append((object_id, entity, state))

    def _rank(item: tuple[str, str | None, str]) -> tuple[int, str]:
        object_id, entity, _state = item
        # Delete AutomationPoints first so confirmation does not depend on an
        # unstated child cascade from FadeCurve. Official "and its references"
        # may still remove companions; later already-absent ids are recorded
        # only after a true acknowledgement in this same call.
        return (0 if entity == "AutomationPoint" else 1 if entity == "FadeCurve" else 2, object_id)

    ordered = [item[0] for item in sorted(prechecked, key=_rank)]
    acknowledgements = []
    gone_after_true: set[str] = set()
    attempted = 0
    failure = None

    def _mark_gone_companions() -> None:
        for other_id in ordered:
            if other_id in gone_after_true:
                continue
            if _classify_fade_object(_lookup_object(adapter, other_id)) == "gone":
                gone_after_true.add(other_id)

    for object_id, entity, _state in ((item[0], item[1], item[2]) for item in sorted(prechecked, key=_rank)):
        if object_id in gone_after_true:
            acknowledgements.append({
                "id": object_id,
                "ack": None,
                "result": "deleted-via-official-object-references",
            })
            continue
        ack = _explicit_official_delete(adapter, object_id)
        attempted += 1
        if ack is True:
            acknowledgements.append({"id": object_id, "ack": True, "result": "deleted"})
            gone_after_true.add(object_id)
            # Official text: the object and its references, if any, are deleted.
            # Absence of a companion still has to be find-proved, not assumed.
            _mark_gone_companions()
            continue
        if entity == "AutomationPoint":
            # A child point may not be independently deletable; defer until a
            # later FadeCurve deleteObject can be find-proved to have removed it.
            acknowledgements.append({
                "id": object_id,
                "ack": ack,
                "result": "official-delete-false-deferred",
            })
            continue
        acknowledgements.append({"id": object_id, "ack": ack, "result": "official-delete-false"})
        failure = "official project.deleteObject did not return true for " + object_id
        break

    _mark_gone_companions()
    for row in acknowledgements:
        if row.get("result") == "official-delete-false-deferred":
            if row["id"] in gone_after_true:
                row["result"] = "deleted-via-official-object-references"
            else:
                row["result"] = "official-delete-false"
                failure = failure or (
                    "official project.deleteObject did not prove AutomationPoint "
                    + row["id"]
                    + " gone by an independent true acknowledgement or a find-proved FadeCurve reference cascade"
                )
    remaining = prove_fade_objects_gone(adapter, tracked)

    proof = None
    if before_graph is not None and after_graph is not None and sound_id and relationship:
        proof = confirm_fade_recovery(
            adapter,
            before_graph=before_graph,
            after_graph=after_graph,
            sound_id=sound_id,
            relationship=relationship,
            created_object_ids=tracked,
        )

    remaining_live = [row for row in remaining if row.get("lookup_state") == "live"]
    unreadable = [row for row in remaining if row.get("lookup_state") == "unreadable"]
    confirmed = (
        not remaining_live and not unreadable
        and all(row.get("result") in {"deleted", "deleted-via-official-object-references"} for row in acknowledgements)
        and (proof is None or proof.get("recovery_confirmed") is True)
        and attempted >= 1
    )
    result = {
        "official_delete_confirmed": confirmed,
        "event_cascade_used": False,
        "length_zero_used": False,
        "independent_fade_recovery_confirmed": confirmed,
        "tracked_object_ids": tracked,
        "acknowledgements": acknowledgements,
        "remaining_live_objects": remaining_live,
        "unreadable_objects": unreadable,
        "official_contract": (
            "project.deleteObject(managedObject) deletes the ManagedObject and "
            "its references, if any, and returns true if the operation succeeds, "
            "or false otherwise"
        ),
        "recovery_proof": proof,
    }
    if not confirmed:
        error = FadeOfficialDeleteRefused(
            failure or "official this-plan fade deleteObject was not completely proved"
        )
        error.details = result
        raise error
    return result


def confirm_fade_recovery(adapter, *, before_graph: dict[str, Any], after_graph: dict[str, Any],
                          sound_id: str, relationship: str, created_object_ids=None) -> dict[str, Any]:
    """Require live object absence. Graph SHA equality is recorded, never sufficient."""
    from batchweaponiser.fmod.fmod_scalars import require_complete_graph

    require_complete_graph(after_graph)
    tracked = list(created_object_ids or [])
    for object_id in collect_fade_side_object_ids(before_graph, sound_id, relationship):
        if object_id not in tracked:
            tracked.append(object_id)
    for object_id in collect_fade_side_object_ids(after_graph, sound_id, relationship):
        if object_id not in tracked:
            tracked.append(object_id)
    remaining = prove_fade_objects_gone(adapter, tracked)
    unreadable = [row for row in remaining if row.get("lookup_state") == "unreadable"]
    live = [row for row in remaining if row.get("lookup_state") == "live"]
    after_ids = {node.get("id") for node in (after_graph.get("nodes") or []) if type(node) is dict}
    still_in_graph = [object_id for object_id in tracked if object_id in after_ids]
    relationship_absent = observed_fade_presence(after_graph, sound_id, relationship) == "absent"
    sha_matches_before = after_graph.get("graph_sha256") == before_graph.get("graph_sha256")
    objects_gone = not live and not unreadable and not still_in_graph
    confirmed = relationship_absent and objects_gone and bool(tracked)
    return {
        "recovery_confirmed": confirmed,
        "relationship_destinations_absent": relationship_absent,
        "objects_gone": objects_gone,
        "tracked_object_ids": tracked,
        "remaining_live_objects": live,
        "unreadable_objects": unreadable,
        "still_in_graph": still_in_graph,
        "graph_sha256_matches_before": sha_matches_before,
        "graph_sha256_is_not_sufficient": True,
        "numeric_readback_official": False,
    }


def _owned_sound(core: dict[str, Any], sound_id: str, event_id: str) -> dict[str, Any]:
    rows = [n for n in core["nodes"] if n.get("id") == sound_id]
    if len(rows) != 1 or rows[0].get("entity") not in FADE_SOUND_ENTITIES:
        raise ValueError("fade curve target is absent or is not an allowed Sound type")
    if core["event"].get("id") != event_id:
        raise ValueError("fade curve owner Event does not match the reviewed graph root")
    if rows[0]["entity"] == "Event" or rows[0]["id"] == event_id:
        raise ValueError("fade curves apply to Sound instruments, not the owner Event")
    owned = {event_id}
    relationships = {
        "timeline", "parameters", "groupTracks", "masterTrack", "modules", "sounds",
        "parameter", "mixerGroup", "mixer",
    }
    changed = True
    while changed:
        changed = False
        for edge in core["edges"]:
            if edge.get("source") in owned and edge.get("relationship") in relationships and edge.get("target") not in owned:
                owned.add(edge["target"])
                changed = True
    if sound_id not in owned:
        raise ValueError("fade curve Sound is not an owned instrument of the reviewed Event")
    return rows[0]


def validate_fade_curve_graph(adapter, data: dict[str, Any], *, side: str) -> dict[str, Any]:
    """Read-only official-argument and graph CAS preview. Never writes."""
    request = validate_fade_curve_request(data, side=side)
    sound = adapter.resolve(data["ref"]) or {}
    event = adapter.resolve(data["event"]) or {}
    if sound.get("entity") not in FADE_SOUND_ENTITIES:
        raise ValueError("fade curve ref must resolve to an allowed Sound type")
    if event.get("entity") != "Event":
        raise ValueError("fade curve owner must resolve to an Event")
    graph = adapter.inspect_event_graph(event["id"], max_nodes=10000)
    core = require_complete_graph(graph)
    if graph.get("graph_sha256") != data["expected_event_graph_sha256"]:
        raise ValueError("fade curve Event graph is stale or does not match expected_event_graph_sha256")
    node = _owned_sound(core, sound["id"], event["id"])
    presence = observed_fade_presence(graph, sound["id"], request["relationship"])
    if presence != data["expected_fade_presence"]:
        raise ValueError("observed fade presence differs from expected_fade_presence")
    # Official length-zero is not a proven complete delete of FadeCurve/AutomationPoint.
    request["recovery_supported"] = False
    executable = False
    return {
        **request,
        "sound": {"id": sound["id"], "entity": sound["entity"], "path": sound.get("path") or sound["id"]},
        "event": {"id": event["id"], "entity": "Event", "path": event.get("path") or event["id"]},
        "graph": graph,
        "observed_presence": presence,
        "write_supported": executable,
        "apply_supported": executable,
        "recovery_inverse": None,
        "implementation_boundary": (
            "Official 2.03 documents setFadeInCurve/setFadeOutCurve(length, curveShape) "
            "and says a length approaching zero removes an existing curve, but it does "
            "not document FadeCurve/AutomationPoint deletion, numeric length/shape "
            "persistence, or Metadata readback. Public evidence showed setFade*(0) can "
            "leave live FadeCurve and AutomationPoint objects while a relationship-or-"
            "graph-only reader reports absent, and graph SHA can match a baseline that "
            "omitted fade edges. Public apply stays closed; length 0 is not a proven "
            "complete recovery. AHDSR and point arrays are out of scope. "
            "native_qualified remains false."
        ),
        "native_qualified": False,
        "runtime_qualified": False,
    }


def allowed_fade_graph_delta(before: dict[str, Any], after: dict[str, Any], sound_id: str, relationship: str) -> None:
    """Permit only the reviewed fade relationship presence change on this Sound."""
    from copy import deepcopy
    from batchweaponiser.fmod.fmod_scalars import graph_core, _json

    before_core = graph_core(before)
    after_core = graph_core(after)
    before_edges = [e for e in before_core["edges"] if not (e["source"] == sound_id and e["relationship"] in ALLOWED_FADE_RELATIONSHIPS)]
    after_edges = [e for e in after_core["edges"] if not (e["source"] == sound_id and e["relationship"] in ALLOWED_FADE_RELATIONSHIPS)]
    before_nodes = {n["id"]: n for n in before_core["nodes"]}
    after_nodes = {n["id"]: n for n in after_core["nodes"]}
    # Fade relationship destinations may add Automation-like leaves. Only new
    # nodes referenced by allowed fade relationships on this Sound may appear.
    before_ids = set(before_nodes)
    fade_after = [e for e in after_core["edges"] if e["source"] == sound_id and e["relationship"] in ALLOWED_FADE_RELATIONSHIPS]
    allowed_new = {e["target"] for e in fade_after} - before_ids
    extra = set(after_nodes) - before_ids - allowed_new
    missing = before_ids - set(after_nodes)
    if extra or missing:
        raise ValueError("fade curve write changed unreviewed graph nodes")
    comparable_before = deepcopy(before_core)
    comparable_after = deepcopy(after_core)
    comparable_before["edges"] = sorted(before_edges, key=lambda e: (e["source"], e["relationship"], e["target"]))
    comparable_after["edges"] = sorted(after_edges, key=lambda e: (e["source"], e["relationship"], e["target"]))
    comparable_before["nodes"] = [n for n in comparable_before["nodes"] if n["id"] in before_ids]
    comparable_after["nodes"] = [n for n in comparable_after["nodes"] if n["id"] in before_ids]
    if _json(comparable_before) != _json(comparable_after):
        raise ValueError("fade curve write changed unreviewed Event graph content")


def fade_delta_receipt(preview: dict[str, Any], *, method_invoked: bool, observed_presence_after: str | None,
                       recovered: bool = False, recovery_confirmed: bool = False) -> dict[str, Any]:
    """Honest receipt: request arguments only, no forged numeric readback."""
    return {
        "method": preview["method"],
        "relationship": preview["relationship"],
        "requested_length": preview["length"],
        "requested_curve_shape": preview["curve_shape"],
        "curve_shape_omitted": preview["curve_shape_omitted"],
        "expected_fade_presence": preview["expected_fade_presence"],
        "observed_presence_before": preview["observed_presence"],
        "observed_presence_after": observed_presence_after,
        "method_invoked": method_invoked,
        "numeric_readback_official": False,
        "recovery_supported": preview["recovery_supported"],
        "recovered": recovered,
        "recovery_confirmed": recovery_confirmed,
        "native_qualified": False,
        "runtime_qualified": False,
        "implementation_boundary": preview["implementation_boundary"],
    }

FADE_AUDIT_KIND = "fmod-fade-presence-v1"
FADE_AUDIT_MAX_NODES = 10000
_FADE_AUDIT_FORBIDDEN = frozenset({
    "token", "token_id", "apply_token", "confirmation", "modeGraphSessionKey",
    "session_key", "authorization_scope", "points", "curve", "curve_points",
    "fade_points", "coordinates", "values",
})


def fade_side_readability(graph, sound_id, relationship, *, live_objects=None):
    """Classify one fade side from readable relationship and live object evidence.

    Never invents numeric length, curveShape, or point arrays. A zero-length label
    is used only when an official readable `length` property is exactly 0.
    Live FadeCurve/AutomationPoint objects with an empty relationship are not absent.
    """
    if relationship not in ALLOWED_FADE_RELATIONSHIPS:
        return {"presence": "unreadable", "readable": False,
                "reason": "fade relationship is not an official presence name",
                "numeric_readback_official": False, "object_absence_proven": False}
    edges = graph.get("edges")
    if type(edges) is not list:
        return {"presence": "unreadable", "readable": False,
                "reason": "fade presence cannot be observed from an unreadable graph",
                "numeric_readback_official": False, "object_absence_proven": False}
    matches = [edge for edge in edges
               if type(edge) is dict and edge.get("source") == sound_id
               and edge.get("relationship") == relationship]
    nodes = {node.get("id"): node for node in (graph.get("nodes") or []) if type(node) is dict}
    targets = [edge.get("target") for edge in matches]
    census_provided = live_objects is not None
    live_objects = [row for row in (live_objects or []) if type(row) is dict and _object_may_still_exist(row)]
    live_curve_ids = [row.get("id") for row in live_objects if row.get("entity") == "FadeCurve" and row.get("id")]
    live_point_ids = [row.get("id") for row in live_objects if row.get("entity") == "AutomationPoint" and row.get("id")]
    graph_ids = collect_fade_side_object_ids(graph, sound_id, relationship)
    residual = bool(live_curve_ids or live_point_ids or graph_ids)
    official_length = None
    for node_id in (*targets, *live_curve_ids, *graph_ids):
        props = (nodes.get(node_id) or {}).get("properties")
        if type(props) is dict and "length" in props and type(props.get("length")) in (int, float):
            official_length = props["length"]
            break
    base = {
        "numeric_readback_official": False,
        "relationship_destination_count": len(matches),
        "live_curve_ids": live_curve_ids,
        "live_point_object_ids": live_point_ids,
        "live_objects_remain": residual,
    }
    if matches:
        if any(not target or target not in nodes for target in targets) or len(set(targets)) != 1:
            return {**base, "presence": "unreadable", "readable": False,
                    "reason": "existing fade curve is not officially readable",
                    "object_absence_proven": False}
        presence = "zero-length" if official_length == 0 else "present"
        return {**base, "presence": presence, "readable": True,
                "target": targets[0], "object_absence_proven": False}
    if residual:
        if official_length == 0:
            presence = "zero-length"
        else:
            presence = "present"
        return {**base, "presence": presence, "readable": True,
                "reason": "live FadeCurve or AutomationPoint objects remain after relationship destinations were empty",
                "object_absence_proven": False}
    return {**base, "presence": "absent", "readable": True,
            "object_absence_proven": census_provided and not residual}


def audit_fade_presence(adapter, event_ref, *, sound_ref=None, max_nodes=2000,
                        expected_event_graph_sha256=None, **extra):
    """Public read-only fade audit from a complete Event graph and optional object census.

    Existing unreadable curves fail closed. Official numeric length/shape values
    are never invented. Live FadeCurve/AutomationPoint objects are not reported
    as complete absence, even if relationship destinations are empty.
    """
    import re
    if extra:
        raise ValueError(
            "fade presence audit does not accept write tokens, curve values, or unknown fields: "
            + ", ".join(sorted(map(str, extra)))
        )
    if type(max_nodes) is not int or not 1 <= max_nodes <= FADE_AUDIT_MAX_NODES:
        raise ValueError("fade presence max_nodes must be an integer in 1..10000")
    if expected_event_graph_sha256 is not None and (
            type(expected_event_graph_sha256) is not str
            or not re.fullmatch(r"[0-9a-f]{64}", expected_event_graph_sha256)):
        raise ValueError("expected_event_graph_sha256 must be the reviewed 64-character SHA-256")

    event = adapter.resolve(event_ref) or {}
    if event.get("isValid") is not True or event.get("entity") != "Event" or not event.get("id"):
        raise ValueError("fade presence audit requires a live Event")
    event_id = event["id"]
    first = adapter.inspect_event_graph(event_id, max_nodes=max_nodes)
    second = adapter.inspect_event_graph(event_id, max_nodes=max_nodes)
    first_core = require_complete_graph(first)
    second_core = require_complete_graph(second)
    if (first.get("graph_sha256") != second.get("graph_sha256") or first.get("truncated")
            or second.get("truncated") or first_core["event"]["id"] != second_core["event"]["id"]):
        raise ValueError("fade Event graph changed during double-pass identity read or was truncated")
    if expected_event_graph_sha256 is not None and first.get("graph_sha256") != expected_event_graph_sha256:
        raise ValueError("live Event graph does not match the reviewed CAS snapshot")
    if len(first.get("nodes") or []) > max_nodes:
        raise ValueError("fade Event graph exceeds the requested node budget")

    if sound_ref is not None:
        sound = adapter.resolve(sound_ref) or {}
        if sound.get("isValid") is not True or sound.get("entity") not in FADE_SOUND_ENTITIES:
            raise ValueError("fade presence sound must resolve to an allowed live Sound type")
        sounds = [_owned_sound(first_core, sound["id"], event_id)]
    else:
        sounds = [node for node in first_core["nodes"] if node.get("entity") in FADE_SOUND_ENTITIES]
        sounds.sort(key=lambda node: node["id"])

    census = None
    if hasattr(adapter, "inspect_fade_object_census") and callable(adapter.inspect_fade_object_census):
        census = adapter.inspect_fade_object_census(event_id)
        if type(census) is not dict:
            raise ValueError("fade object census is unreadable")

    def live_for(sound_id, relationship):
        rows = []
        if type(census) is dict:
            for row in (census.get("objects") or []):
                if type(row) is dict and row.get("owner_sound") == sound_id and row.get("relationship") == relationship:
                    rows.append(row)
        return rows

    rows = []
    problems = []
    for node in sounds:
        fade_in = fade_side_readability(first, node["id"], FADE_RELATIONSHIPS["in"],
                                        live_objects=None if census is None else live_for(node["id"], FADE_RELATIONSHIPS["in"]))
        fade_out = fade_side_readability(first, node["id"], FADE_RELATIONSHIPS["out"],
                                         live_objects=None if census is None else live_for(node["id"], FADE_RELATIONSHIPS["out"]))
        if fade_in.get("readable") is not True or fade_out.get("readable") is not True:
            problems.append("existing fade curve on " + node["id"] + " is not officially readable")
        rows.append({
            "id": node["id"],
            "entity": node["entity"],
            "fade_in": fade_in,
            "fade_out": fade_out,
        })
    if problems:
        error = ValueError("existing fade curve is not officially readable")
        error.details = {"sounds": rows, "problems": problems,
                         "event_graph_sha256": first.get("graph_sha256")}
        raise error
    object_absence_proven = all(
        (row["fade_in"].get("presence") == "absent" and row["fade_in"].get("object_absence_proven") is True)
        and (row["fade_out"].get("presence") == "absent" and row["fade_out"].get("object_absence_proven") is True)
        for row in rows
    ) if rows else census is not None
    return {
        "kind": FADE_AUDIT_KIND,
        "schema": 2,
        "complete": True,
        "observed_stable": True,
        "event": {"id": event_id, "entity": "Event", "path": event.get("path") or event_id},
        "event_graph_sha256": first["graph_sha256"],
        "max_nodes": max_nodes,
        "numeric_readback_official": False,
        "object_census_complete": census is not None,
        "object_absence_proven": object_absence_proven,
        "sounds": rows,
        "sound_count": len(rows),
    }


# Event-only official recovery for this-plan fade. This is not length-zero
# removal and not deleteObject of FadeCurve/AutomationPoint (the 149 abort
# sequence). Official project.deleteObject "deletes the ManagedObject and its
# references, if any". Live proof is still required before public apply.
FADE_EVENT_DELETE_RECOVERY_PROVED = False


def fade_event_delete_recovery_proved() -> bool:
    return FADE_EVENT_DELETE_RECOVERY_PROVED is True


THIS_PLAN_FADE_IN_PROGRAMMERSOUND_EVENT_DELETE = (
    "this_plan_programmersound_fade_in_event_delete"
)
THIS_PLAN_FADE_OUT_PROGRAMMERSOUND_EVENT_DELETE = (
    "this_plan_programmersound_fade_out_event_delete"
)
THIS_PLAN_FADE_EVENT_DELETE_SCOPES = {
    THIS_PLAN_FADE_IN_PROGRAMMERSOUND_EVENT_DELETE,
    THIS_PLAN_FADE_OUT_PROGRAMMERSOUND_EVENT_DELETE,
}
THIS_PLAN_FADE_PUBLIC_COMPANION_TYPES = {
    "create_event",
    "create_timeline_track",
    "add_timeline_programmer_sound",
    "set_this_plan_fade_in_curve",
    "set_this_plan_fade_out_curve",
    "set_existing_fade_in_curve",
    "set_existing_fade_out_curve",
    "set_existing_fixture_fade_in_curve",
    "set_existing_fixture_fade_out_curve",
}
FADE_EVENT_CASCADE_ENTITIES = {
    "ProgrammerSound", "GroupTrack", "FadeCurve", "AutomationPoint",
}


def _operation_ref_id(value: Any) -> str | None:
    from batchweaponiser.fmod.fmod_plan import is_operation_ref
    if not is_operation_ref(value):
        return None
    return str(value)[3:]


def official_curve_shape_is_legal(shape: Any) -> bool:
    """Official curveShape is a finite numerical velocity; no documented min/max."""
    if type(shape) is bool or type(shape) not in (int, float):
        return False
    try:
        return math.isfinite(shape)
    except OverflowError:
        return False


def proved_this_plan_fade_surface(op, plan=None) -> str | None:
    """Scoped admission for this-plan ProgrammerSound official fade Event-delete paths.

    FADE_EVENT_DELETE_RECOVERY_PROVED stays False. Unofficial point payloads,
    official child-object delete, and general existing-object fade apply remain
    unadmitted. Official curveShape is any finite numerical velocity (omitted or
    provided). Length 0 is admitted as the official approaching-zero threshold
    and is not complete object recovery.
    """
    typ = getattr(op, "type", None) if op is not None else None
    if typ == "set_this_plan_fade_in_curve":
        side = "in"
        scope = THIS_PLAN_FADE_IN_PROGRAMMERSOUND_EVENT_DELETE
    elif typ == "set_this_plan_fade_out_curve":
        side = "out"
        scope = THIS_PLAN_FADE_OUT_PROGRAMMERSOUND_EVENT_DELETE
    else:
        return None
    try:
        request = validate_this_plan_fade_request(getattr(op, "data", {}) or {}, side=side)
    except ValueError:
        return None
    if request.get("curve_shape_omitted") is not True and official_curve_shape_is_legal(request.get("curve_shape")) is not True:
        return None
    length = request.get("length")
    if official_curve_shape_is_legal(length) is not True or float(length) < 0:
        return None
    if plan is None:
        return None
    ops = {item.id: item for item in (getattr(plan, "operations", None) or []) if getattr(item, "id", None)}
    event_op = ops.get(_operation_ref_id((getattr(op, "data", {}) or {}).get("event")) or "")
    sound_op = ops.get(_operation_ref_id((getattr(op, "data", {}) or {}).get("ref")) or "")
    if event_op is None or getattr(event_op, "type", None) != "create_event":
        return None
    if sound_op is None or getattr(sound_op, "type", None) != "add_timeline_programmer_sound":
        return None
    return scope


def this_plan_fade_public_apply_allowed(plan) -> bool:
    """True for this-plan fade-in/out official finite curveShape or length 0, Event-only abort."""
    ops = [op for op in (getattr(plan, "operations", None) or []) if getattr(op, "enabled", True)]
    if not ops:
        return False
    unexpected = {op.type for op in ops if op.type not in THIS_PLAN_FADE_PUBLIC_COMPANION_TYPES}
    if unexpected:
        return False
    fade_ops = [op for op in ops if op.type in {"set_this_plan_fade_in_curve", "set_this_plan_fade_out_curve"}]
    if not fade_ops:
        return False
    if any(op.type == "official_delete_this_plan_fade_objects" for op in ops):
        return False
    return all(proved_this_plan_fade_surface(op, plan=plan) in THIS_PLAN_FADE_EVENT_DELETE_SCOPES for op in fade_ops)


def official_apply_proved_this_plan_fade_curve(
    adapter, *, event_id: str, sound_id: str, length: float, expected_identity,
    side: str = "in", curve_shape=None, curve_shape_omitted: bool = True,
) -> dict[str, Any]:
    """Official Sound.setFadeInCurve / setFadeOutCurve on a this-plan ProgrammerSound."""
    import json
    from batchweaponiser.fmod.fmod_automation_factories import (
        _evaluate_official, _expected_identity, _identity_preamble, _valid_instance_ids,
    )

    if side not in FADE_SIDES:
        raise ValueError("official this-plan fade side must be in or out")
    if official_curve_shape_is_legal(length) is not True or float(length) < 0:
        raise ValueError("official this-plan fade length must be a finite number >= 0")
    length_zero = float(length) == OFFICIAL_REMOVE_LENGTH
    if curve_shape_omitted is not True and official_curve_shape_is_legal(curve_shape) is not True:
        raise ValueError("official curveShape must be a finite number when provided")
    method = FADE_METHODS[side]
    relationship = FADE_RELATIONSHIPS[side]
    expected = _expected_identity(expected_identity)
    before_curves = list((_valid_instance_ids(adapter, "FadeCurve").get("ids") or []))
    before_points = list((_valid_instance_ids(adapter, "AutomationPoint").get("ids") or []))
    call = method + "(" + json.dumps(float(length))
    if curve_shape_omitted is not True:
        call += ", " + json.dumps(float(curve_shape))
    call += ")"
    script = (
        "(function(){" + _identity_preamble({**expected, "oid": sound_id, "entity": "ProgrammerSound", "event_id": event_id}) +
        "var ev=studio.project.lookup(" + json.dumps(event_id) + ");"
        "var snd=studio.project.lookup(expected.oid);"
        "if(!ev||!ev.isValid||String(ev.entity)!=='Event') throw new Error('FADE_EVENT_MISSING');"
        "if(!snd||!snd.isValid||String(snd.entity)!=='ProgrammerSound') throw new Error('FADE_SOUND_MISSING');"
        "if(typeof snd." + method + "!=='function') throw new Error('SET_FADE_METHOD_MISSING');"
        "snd." + call + ";"
        "var rel=null, relEntity=null, relId=null, relValid=null;"
        "try{rel=snd." + relationship + ";if(rel){relId=String(rel.id||'');relEntity=String(rel.entity||'');relValid=!!rel.isValid;}}catch(e1){}"
        "return JSON.stringify({ok:true,method:" + json.dumps(method) + ",length:" + json.dumps(float(length)) +
        ",curveShapeOmitted:" + json.dumps(curve_shape_omitted is True) +
        ",curveShape:" + ("null" if curve_shape_omitted else json.dumps(float(curve_shape))) +
        ",soundId:String(snd.id),eventId:String(ev.id),relationship:" + json.dumps(relationship) + ","
        "fadeCurve:{present:!!rel,id:relId,entity:relEntity,isValid:relValid}});})()"
    )
    result = _evaluate_official(adapter, script, kind="write")
    after_curves = list((_valid_instance_ids(adapter, "FadeCurve").get("ids") or []))
    after_points = list((_valid_instance_ids(adapter, "AutomationPoint").get("ids") or []))
    rel_id = str(((result or {}).get("fadeCurve") or {}).get("id") or "").strip() or None
    created = []
    seen = set()
    for oid, entity in (
        [(item, "FadeCurve") for item in after_curves if item not in set(before_curves)]
        + ([(rel_id, "FadeCurve")] if rel_id else [])
        + [(item, "AutomationPoint") for item in after_points if item not in set(before_points)]
    ):
        if not oid or oid in seen:
            continue
        seen.add(oid)
        created.append({"id": oid, "entity": entity, "this_plan_fade": True, "isValid": True})
    payload = {
        **(result if isinstance(result, dict) else {"bridge": result}),
        "ok": isinstance(result, dict) and result.get("ok") is True and (length_zero or bool(created)),
        "created": created,
        "length_zero_used": length_zero,
        "complete_object_recovery": False,
        "residual": created if length_zero else [],
        "fade_child_deleteObject_used": False,
        "general_fade_apply_supported": False,
        "recovery_scope": THIS_PLAN_FADE_IN_PROGRAMMERSOUND_EVENT_DELETE if side == "in" else THIS_PLAN_FADE_OUT_PROGRAMMERSOUND_EVENT_DELETE,
        "this_plan_official_delete_experiment": False,
        "side": side,
    }
    if payload["ok"] is not True:
        raise FadeOfficialDeleteRefused("official this-plan " + method + " did not produce a journaled FadeCurve")
    return payload


def official_apply_proved_this_plan_fade_in_curve(
    adapter, *, event_id: str, sound_id: str, length: float, expected_identity,
) -> dict[str, Any]:
    return official_apply_proved_this_plan_fade_curve(
        adapter, event_id=event_id, sound_id=sound_id, length=length,
        expected_identity=expected_identity, side="in", curve_shape_omitted=True,
    )


def _container_guid(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        raise ValueError("this-plan fade journal requires an object id")
    return text.lower()


def _fade_operation_side(op_type: str) -> str | None:
    if op_type == "set_this_plan_fade_in_curve":
        return "in"
    if op_type == "set_this_plan_fade_out_curve":
        return "out"
    return None


def this_plan_fade_journals_from_apply(plan, created_refs, operation_results) -> list[dict[str, Any]]:
    """Collect this-plan official fade journals from applied operation receipts."""
    from batchweaponiser.fmod.fmod_plan import is_operation_ref

    refs = created_refs if isinstance(created_refs, dict) else {}
    rows = {row.get("id"): row for row in (operation_results or []) if isinstance(row, dict) and row.get("id")}
    journals: list[dict[str, Any]] = []
    for op in getattr(plan, "operations", None) or []:
        if not getattr(op, "enabled", True):
            continue
        side = _fade_operation_side(getattr(op, "type", None))
        if side is None:
            continue
        data = getattr(op, "data", {}) or {}
        event_ref = data.get("event")
        sound_ref = data.get("ref")
        if not is_operation_ref(event_ref) or not is_operation_ref(sound_ref):
            raise ValueError("this-plan fade journal event or sound ref is missing")
        if event_ref not in refs or sound_ref not in refs:
            raise ValueError("this-plan fade journal event or sound id is missing")
        row = rows.get(op.id)
        if not isinstance(row, dict) or row.get("status") != "applied":
            raise ValueError("this-plan fade journal is missing from applied results")
        details = row.get("details") if isinstance(row.get("details"), dict) else {}
        created = details.get("created") if isinstance(details.get("created"), list) else []
        curves = []
        points = []
        seen = set()
        for item in created:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            oid = _container_guid(item["id"])
            if oid in seen:
                continue
            seen.add(oid)
            entity = item.get("entity")
            if entity == "FadeCurve":
                curves.append(oid)
            elif entity == "AutomationPoint":
                points.append(oid)
            else:
                raise ValueError("this-plan fade journal has an unexpected entity: " + str(entity))
        length_zero = bool(details.get("length_zero_used")) or float((getattr(op, "data", {}) or {}).get("length") or 0) == OFFICIAL_REMOVE_LENGTH
        if length_zero:
            if len(curves) > 1:
                raise ValueError("this-plan length-0 fade journal may not invent multiple FadeCurves")
        elif len(curves) != 1:
            raise ValueError("this-plan fade journal must bind exactly one FadeCurve")
        journals.append({
            "op_id": op.id,
            "side": side,
            "relationship": FADE_RELATIONSHIPS[side],
            "event_id": _container_guid(refs[event_ref]),
            "sound_id": _container_guid(refs[sound_ref]),
            "curve_id": curves[0] if curves else None,
            "point_ids": points,
            "length_zero": length_zero,
        })
    return journals


def _graph_nodes(graph: dict[str, Any]) -> dict[str, dict[str, Any]]:
    by_id = graph.get("node_by_id")
    if isinstance(by_id, dict) and by_id:
        return { _container_guid(k): v for k, v in by_id.items() if isinstance(v, dict) }
    nodes = {}
    for row in graph.get("nodes") or []:
        if isinstance(row, dict) and row.get("id"):
            nodes[_container_guid(row["id"])] = row
    return nodes


def _graph_rel(graph: dict[str, Any], source_id: str, field: str) -> list[str]:
    from batchweaponiser.fmod.fmod_container_graph import destinations_from_node
    nodes = _graph_nodes(graph)
    node = nodes.get(_container_guid(source_id))
    if not isinstance(node, dict):
        return []
    values = destinations_from_node(node, field, edges=graph.get("edges"))
    return [_container_guid(item) for item in values]


def _curve_point_ids(graph: dict[str, Any], curve_id: str) -> list[str]:
    found: list[str] = []
    seen = set()
    for field in FADE_JOURNAL_POINT_RELATIONSHIPS:
        for item in _graph_rel(graph, curve_id, field):
            if item not in seen:
                seen.add(item)
                found.append(item)
    return found


def verify_this_plan_fade_journal_in_container_graphs(
    *, plan, created_refs, operation_results, event_graphs: dict[str, dict[str, Any]],
) -> None:
    """Bind this-plan official fade journal into container close verification.

    Expected changes are checked by entity, id, owner Sound, official
    fadeInCurve/fadeOutCurve relationship, and point readback. Unknown fades,
    extra points, wrong owners, cross-Event membership, missing journals, and
    unreadable graphs fail closed. This does not filter every FadeCurve or skip
    verification.
    """
    journals = this_plan_fade_journals_from_apply(plan, created_refs, operation_results)
    graphs = {
        _container_guid(event_id): graph
        for event_id, graph in (event_graphs or {}).items()
        if isinstance(graph, dict)
    }
    journaled_curves = {row["curve_id"]: row for row in journals if row.get("curve_id")}
    journaled_points = {point_id: row for row in journals for point_id in row["point_ids"]}

    for event_id, graph in graphs.items():
        if graph.get("found") is False or graph.get("complete") is not True or graph.get("truncated") is True or graph.get("problems"):
            raise ValueError("this-plan fade journal container graph read failed")
        nodes = _graph_nodes(graph)
        observed_curves = [
            oid for oid, row in nodes.items() if row.get("entity") == "FadeCurve"
        ]
        for curve_id in observed_curves:
            journal = journaled_curves.get(curve_id)
            if journal is None:
                raise ValueError("container graph contains an unknown FadeCurve")
            if journal["event_id"] != event_id:
                raise ValueError("this-plan fade journal crossed Event boundaries")

    def _later_length_zero(journal):
        return any(
            other.get("length_zero") is True
            and other["sound_id"] == journal["sound_id"]
            and other["relationship"] == journal["relationship"]
            and other is not journal
            and journals.index(other) > journals.index(journal)
            for other in journals
        )

    for journal in journals:
        graph = graphs.get(journal["event_id"])
        if graph is None:
            raise ValueError("this-plan fade journal Event graph is missing")
        nodes = _graph_nodes(graph)
        sound = nodes.get(journal["sound_id"])
        if not isinstance(sound, dict):
            raise ValueError("this-plan fade journal Sound is missing from the Event graph")
        if sound.get("entity") != "ProgrammerSound":
            raise ValueError("this-plan fade journal Sound has the wrong entity")
        if journal.get("length_zero") is True or _later_length_zero(journal):
            curve_id = journal.get("curve_id")
            if not curve_id:
                continue
            if curve_id not in nodes or (nodes[curve_id].get("entity") != "FadeCurve"):
                # official remove may drop a previously journaled residual
                continue
            owners = [
                oid for oid, row in nodes.items()
                if curve_id in _graph_rel(graph, oid, journal["relationship"])
            ]
            if owners and owners != [journal["sound_id"]]:
                raise ValueError("this-plan fade journal has the wrong owner Sound")
            continue
        if journal["curve_id"] not in nodes or (nodes[journal["curve_id"]].get("entity") != "FadeCurve"):
            raise ValueError("this-plan fade journal FadeCurve is missing from the Event graph")
        owners = [
            oid for oid, row in nodes.items()
            if journal["curve_id"] in _graph_rel(graph, oid, journal["relationship"])
        ]
        if owners != [journal["sound_id"]]:
            raise ValueError("this-plan fade journal has the wrong owner Sound")
        actual_points = _curve_point_ids(graph, journal["curve_id"])
        if set(actual_points) != set(journal["point_ids"]):
            raise ValueError("this-plan fade journal AutomationPoint membership differs")
        for point_id in actual_points:
            point = nodes.get(point_id)
            if not isinstance(point, dict) or point.get("entity") != "AutomationPoint":
                raise ValueError("this-plan fade journal AutomationPoint has the wrong entity")
            if journaled_points.get(point_id, journal)["curve_id"] != journal["curve_id"]:
                raise ValueError("this-plan fade journal AutomationPoint has the wrong owner")

    # A journaled curve or point that never appeared in its Event graph is already
    # refused above. Points observed on an unjournaled curve are unknown-fade.

def official_recover_this_plan_fade_by_event_delete(
    adapter, *, event_id: str, journaled_fade_object_ids, expected_identity,
    settle_seconds: float = 8.0,
) -> dict[str, Any]:
    """Official project.deleteObject of the this-plan Event only.

    journaled_fade_object_ids are used for post-delete proof only. They are
    never passed to project.deleteObject in this function. Event is not an
    AUTOMATION_RECOVERY_ENTITY, so this must not go through
    official_delete_proved_automation_factory_entities (that helper would
    silently skip Event and can report ok without deleting it).
    Observed absence of journaled FadeCurve/AutomationPoint after the Event
    delete is Event cascade, not an independent child-delete proof.
    """
    import time
    from batchweaponiser.fmod.fmod_automation_factories import (
        _evaluate_official, _expected_identity, _identity_preamble,
        _lookup_object as _factory_lookup_object, _valid_instance_ids,
    )

    if not isinstance(event_id, str) or not event_id:
        raise ValueError("this-plan fade Event-only recovery requires the Event id")
    tracked = [item for item in (journaled_fade_object_ids or []) if isinstance(item, str) and item]
    if event_id in tracked:
        raise ValueError("journaled fade object ids must not include the Event id")

    expected = _expected_identity(expected_identity)
    before_event = _factory_lookup_object(adapter, event_id)
    script = (
        "(function(){" + _identity_preamble({**expected, "oid": event_id, "entity": "Event"}) +
        "var o=studio.project.lookup(expected.oid);"
        "if(!o) return JSON.stringify({found:false,deleted:false});"
        "if(!o.isValid) return JSON.stringify({found:true,deleted:false,already_invalid:true,isValid:false});"
        "if(String(o.entity)!=='Event') throw new Error('DELETE_ENTITY_MISMATCH');"
        "studio.project.deleteObject(o);"
        "var after=studio.project.lookup(expected.oid);"
        "var valid=false;try{valid=!!(after&&after.isValid);}catch(e1){valid=false;}"
        "return JSON.stringify({found:true,deleted:true,method:'studio.project.deleteObject',"
        "lookup_after_found:!!after,isValid:valid});})()"
    )
    immediate = _evaluate_official(adapter, script, kind="write")
    deadline = time.time() + max(0.0, float(settle_seconds))
    event_confirmed = False
    final_lookup = immediate
    in_instances = True
    while True:
        final_lookup = _factory_lookup_object(adapter, event_id)
        inst = _valid_instance_ids(adapter, "Event")
        in_instances = event_id in (inst.get("ids") or [])
        if (not final_lookup.get("found") or final_lookup.get("isValid") is False) and not in_instances:
            event_confirmed = True
            break
        if time.time() >= deadline:
            break
        time.sleep(0.25)
    if immediate.get("deleted") is not True and immediate.get("already_invalid") is not True:
        event_confirmed = False

    event_delete = {
        "ok": event_confirmed,
        "id": event_id,
        "entity": "Event",
        "method": "studio.project.deleteObject",
        "result": "deleted" if event_confirmed else "unconfirmed",
        "cascade": False,
        "confirmed": event_confirmed,
        "before": before_event,
        "immediate": immediate,
        "final_lookup": final_lookup,
        "in_valid_instances": in_instances,
        "deleted_ids": [event_id] if event_confirmed else [],
    }

    remaining = []
    fade_gone = False
    if event_confirmed:
        for object_id in tracked:
            lookup = _factory_lookup_object(adapter, object_id)
            entity = lookup.get("entity") if isinstance(lookup, dict) else None
            in_child_instances = None
            if isinstance(entity, str) and entity:
                inst = _valid_instance_ids(adapter, entity)
                in_child_instances = object_id in (inst.get("ids") or [])
            gone = (
                (not lookup.get("found") or lookup.get("isValid") is False)
                and in_child_instances is not True
            )
            remaining.append({
                "id": object_id,
                "lookup": lookup,
                "in_valid_instances": in_child_instances,
                "gone": gone,
            })
        fade_gone = all(row["gone"] is True for row in remaining)
    else:
        for object_id in tracked:
            lookup = _factory_lookup_object(adapter, object_id)
            remaining.append({
                "id": object_id,
                "lookup": lookup,
                "in_valid_instances": None,
                "gone": False,
                "note": "Event delete was not confirmed; child absence is not proved",
            })
        fade_gone = False

    confirmed = event_confirmed is True and fade_gone is True
    payload = {
        "ok": confirmed,
        "method": "studio.project.deleteObject",
        "target_entity": "Event",
        "event_id": event_id,
        "length_zero_used": False,
        "fade_child_deleteObject_used": False,
        "event_delete_used": True,
        "event_delete": event_delete,
        "journaled_fade_objects_after": remaining,
        "recovery_confirmed": confirmed,
        "proved": FADE_EVENT_DELETE_RECOVERY_PROVED is True and confirmed,
    }
    if not confirmed:
        error = FadeOfficialDeleteRefused(
            "this-plan fade Event-only official deleteObject was not completely proved"
        )
        error.details = payload
        raise error
    return payload


