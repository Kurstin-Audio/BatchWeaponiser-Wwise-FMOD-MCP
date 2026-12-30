"""Official read-only marker, MarkerTrack, and Timeline census qualification.

Live entity.document() on Studio 2.03.14 lists NamedMarker, TempoMarker,
LoopRegion, TransitionRegion, TransitionMarker, SustainPoint, MarkerTrack,
and Timeline, plus abstract Marker, Region, TransitionDestination,
TransitionTimelineOwner, Triggerable, and Quantizable. There is no
DestinationMarker model; destination is a ToOne TransitionDestination,
and the official concrete destination types are NamedMarker and LoopRegion.

This qualifier consumes a write-free official census receipt. It does not
open apply or recovery, does not call addNamedMarker / addRegion /
addSustainPoint / addTransitionMarker / addTransitionRegion, and does not
treat type-page factories or instance observations as write contracts.
Enum properties are qualified as numeric ManagedProperty reads only;
symbolic labels stay unverified. UI drawer/track-height properties may be
schema-listed but are not part of the functional qualified scope.

Triggerable.findInstances({includeDerivedTypes:true}) also includes sounds
and modules; marker qualification only requires the documented marker
triggerables to be present in that set, not equality with it.
"""
from __future__ import annotations

import re
from typing import Any, Mapping

from batchweaponiser.fmod.fmod_official_property_read import _PARSER_MARK, _as_mapping

_GUID_RE = re.compile(r"\{[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\}")
DOCUMENT_HEAD_RE = re.compile(
    r"superEntities: \[([^\]]*)\], isAbstract: (true|false), isGlobal: (true|false), isSingleton: (true|false)"
)
DOCUMENT_PROP_RE = re.compile(r"property name: (\w+), dataType: (\w+), defaultValue: ?(.*)")
DOCUMENT_REL_RE = re.compile(
    r"relationship name: (\w+), cardinality: (ToOne|ToMany), destinationType: (\w+), isRequired: (true|false)"
)

CONCRETE_MARKER_ENTITIES = (
    "NamedMarker",
    "TempoMarker",
    "LoopRegion",
    "TransitionRegion",
    "TransitionMarker",
    "SustainPoint",
)
ABSTRACT_ENTITIES = (
    "Marker",
    "Region",
    "TransitionDestination",
    "TransitionTimelineOwner",
    "Triggerable",
    "Quantizable",
)
CONTAINER_ENTITIES = ("MarkerTrack", "Timeline")
OFFICIAL_TRANSITION_DESTINATION_ENTITIES = frozenset({"NamedMarker", "LoopRegion"})
INVENTED_ENTITIES = frozenset({"DestinationMarker"})

FUNCTIONAL_PROPERTIES = {
    "NamedMarker": ("position", "name"),
    "TempoMarker": ("position", "tempo", "timeSignatureNumerator", "timeSignatureDenominator"),
    "LoopRegion": (
        "position",
        "length",
        "name",
        "looping",
        "triggerProbabilityEnabled",
        "triggerProbability",
        "triggerConditionMode",
        "quantizationInterval",
        "transitionOffset",
    ),
    "TransitionRegion": (
        "position",
        "length",
        "triggerProbabilityEnabled",
        "triggerProbability",
        "triggerConditionMode",
        "quantizationInterval",
        "transitionOffset",
    ),
    "TransitionMarker": ("position", "triggerProbabilityEnabled", "triggerProbability", "triggerConditionMode"),
    "SustainPoint": ("position", "triggerProbabilityEnabled", "triggerProbability", "triggerConditionMode"),
    "Timeline": ("isProxyEnabled",),
}
FUNCTIONAL_RELATIONSHIPS = {
    "NamedMarker": ("timeline", "markerTrack", "references"),
    "TempoMarker": ("timeline", "markerTrack"),
    "LoopRegion": ("timeline", "markerTrack", "destination", "references", "transitionTimeline", "triggerConditions"),
    "TransitionRegion": ("timeline", "markerTrack", "destination", "transitionTimeline", "triggerConditions"),
    "TransitionMarker": ("timeline", "markerTrack", "destination", "transitionTimeline", "triggerConditions"),
    "SustainPoint": ("timeline", "markerTrack", "triggerConditions"),
    "MarkerTrack": ("event", "markers"),
    "Timeline": ("event", "markers"),
}
REQUIRED_RELATIONSHIPS = {
    "NamedMarker": ("timeline", "markerTrack"),
    "TempoMarker": ("timeline", "markerTrack"),
    "LoopRegion": ("timeline", "markerTrack"),
    "TransitionRegion": ("timeline", "markerTrack"),
    "TransitionMarker": ("timeline", "markerTrack"),
    "SustainPoint": ("timeline", "markerTrack"),
    "MarkerTrack": ("event",),
    "Timeline": ("event",),
}
PARTITION = {
    "Marker": frozenset(CONCRETE_MARKER_ENTITIES),
    "Region": frozenset({"LoopRegion", "TransitionRegion"}),
    "TransitionDestination": frozenset({"NamedMarker", "LoopRegion"}),
    "TransitionTimelineOwner": frozenset({"LoopRegion", "TransitionRegion", "TransitionMarker"}),
    "Quantizable": frozenset({"LoopRegion", "TransitionRegion"}),
}
TRIGGERABLE_MARKER_ENTITIES = frozenset({"LoopRegion", "TransitionRegion", "TransitionMarker", "SustainPoint"})
WRITE_REFUSAL = (
    "Official marker census qualification is read-only. Type-page "
    "MarkerTrack.addNamedMarker / addRegion / addSustainPoint / "
    "addTransitionMarker / addTransitionRegion and Event.addMarkerTrack are "
    "write factories, not a read grant. ManagedProperty.setValue, dotted "
    "assignment, triggerAction, and recovery stay closed."
)

def _required_relationships(entity: str, schemas: Mapping[str, Any] | None = None) -> tuple[str, ...]:
    schema = (schemas or {}).get(entity) or {}
    rels = schema.get("relationships") or {}
    if schema.get("listed") is True and isinstance(rels, Mapping) and rels:
        return tuple(
            name for name, info in rels.items()
            if isinstance(info, Mapping) and info.get("isRequired") is True
        )
    return REQUIRED_RELATIONSHIPS.get(entity, ())


def official_marker_writes_permitted() -> bool:
    return False


def official_destination_marker_model_exists() -> bool:
    return False


def official_marker_enum_labels_verified() -> bool:
    return False


def parse_official_entity_document(document: Any) -> dict[str, Any]:
    if type(document) is not str or not document:
        return {"listed": False}
    head = DOCUMENT_HEAD_RE.search(document.splitlines()[0] if document.splitlines() else document)
    properties: dict[str, dict[str, Any]] = {}
    relationships: dict[str, dict[str, Any]] = {}
    for name, data_type, default in DOCUMENT_PROP_RE.findall(document):
        properties[name] = {"name": name, "dataType": data_type, "defaultValue": default.strip()}
    for name, cardinality, destination, required in DOCUMENT_REL_RE.findall(document):
        relationships[name] = {
            "name": name,
            "cardinality": cardinality,
            "destinationType": destination,
            "isRequired": required == "true",
        }
    supers = [part.strip() for part in head.group(1).split(",") if part.strip()] if head else []
    return {
        "listed": True,
        "superEntities": supers,
        "isAbstract": (head.group(2) == "true") if head else None,
        "properties": properties,
        "relationships": relationships,
    }


def _id(value: Any) -> str:
    if type(value) is not str or not _GUID_RE.fullmatch(value):
        raise ValueError("official marker identity must be a canonical GUID")
    return value


def _destinations(value: Any) -> list[dict[str, str]]:
    data = _as_mapping(value)
    if data is None:
        raise ValueError("official relationship receipt is not a mapping")
    if data.get("omitted") is True:
        raise ValueError("official relationship destinations were omitted")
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
    return rows


def _one(dests: list[dict[str, str]]) -> dict[str, str] | None:
    if not dests:
        return None
    if len(dests) != 1:
        raise ValueError("official ToOne relationship has multiple destinations")
    return dests[0]


def _property_value(value: Any) -> tuple[bool, Any]:
    data = _as_mapping(value)
    if data is None or data.get("present") is not True or "value" not in data:
        return False, None
    return True, data.get("value")


def _instance_ids(rows: list[dict[str, Any]]) -> list[str]:
    return sorted(row["id"] for row in rows)


def _read_instances(block: Any, *, allow_thin: bool = False) -> list[dict[str, Any]]:
    data = _as_mapping(block)
    if data is None or data.get("available") is not True or type(data.get("instances")) is not list:
        raise ValueError("official findInstances receipt is missing")
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in data["instances"]:
        row = _as_mapping(item)
        if row is None:
            raise ValueError("official instance receipt is unreadable")
        identifier = _id(row.get("id"))
        entity = row.get("entity")
        if type(entity) is not str or not entity:
            raise ValueError("official instance entity is unreadable")
        if identifier in seen:
            raise ValueError("duplicate official instance")
        seen.add(identifier)
        parsed = {
            "id": identifier,
            "entity": entity,
            "isValid": row.get("isValid") is True,
            "thin": row.get("thin") is True,
            "properties": row.get("properties") if isinstance(row.get("properties"), dict) else {},
            "relationships": row.get("relationships") if isinstance(row.get("relationships"), dict) else {},
        }
        if parsed["thin"] and not allow_thin:
            raise ValueError("official functional instance was thinned")
        out.append(parsed)
    return out


def _stable_type(first: Any, second: Any, *, allow_thin: bool = False) -> tuple[list[dict[str, Any]], list[str]]:
    problems: list[str] = []
    try:
        a = _read_instances(first, allow_thin=allow_thin)
        b = _read_instances(second if second is not None else first, allow_thin=allow_thin)
    except ValueError as exc:
        return [], [str(exc)]
    first_map = _as_mapping(first) or {}
    second_map = _as_mapping(second) or first_map
    if first_map.get("truncated") is True or second_map.get("truncated") is True:
        problems.append("official marker census was truncated")
    if _instance_ids(a) != _instance_ids(b):
        problems.append("official marker census changed between official read passes")
        return a, problems
    # Compare functional payloads, ignoring thin-only derived rows.
    # Relationship membership is compared as a set sorted by stable id.
    # Order changes are reported separately and still fail closed.
    def payload(row: dict[str, Any]) -> Any:
        return (row["entity"], row["isValid"], row.get("properties"), _relationships_for_set_compare(row.get("relationships")))
    if [payload(row) for row in a] != [payload(row) for row in b]:
        problems.append("official marker census changed between official read passes")
    order_problems = _relationship_order_problems(a, b)
    problems.extend(order_problems)
    return a, problems


def unperformed_official_marker_audit(reason: str | None = None) -> dict[str, Any]:
    return {
        _PARSER_MARK: True,
        "performed": False,
        "qualified": False,
        "writes_permitted": False,
        "executable": False,
        "write_contracts_verified": False,
        "recovery_verified": False,
        "enum_symbolic_labels_verified": False,
        "invented_destination_marker": False,
        "problems": [reason or "official marker census receipt was not supplied"],
        "reasons": [WRITE_REFUSAL],
    }


def _schema(documents: Mapping[str, Any], name: str) -> dict[str, Any]:
    data = _as_mapping(documents.get(name))
    if data is None:
        return {"listed": False}
    if data.get("available") is not True:
        return {"listed": False, "available": False}
    parsed = parse_official_entity_document(data.get("document"))
    parsed["available"] = True
    return parsed


def qualify_official_marker_census(
    census: Any,
    *,
    identity: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    data = _as_mapping(census)
    if data is None or data.get("official_reader") is not True:
        receipt_problems = [item for item in (data or {}).get("problems") or [] if type(item) is str] if data is not None else []
        reason = "; ".join(receipt_problems) if receipt_problems else "official marker census receipt is missing"
        return unperformed_official_marker_audit(reason)
    problems: list[str] = []
    if data.get("writes_performed") is True:
        return unperformed_official_marker_audit("official marker census receipt reported writes; qualification is refused")
    if data.get("invented_destination_marker") is True or data.get("destination_marker_model_available") is True:
        problems.append("DestinationMarker must not be invented or treated as an official destination type")
    if data.get("truncated") is True:
        problems.append("official marker census was truncated")
    if data.get("project_file_path") != data.get("project_file_path_second") or data.get("workspace_id") != data.get("workspace_id_second"):
        problems.append("official marker census project identity changed between official read passes")
    expected = _as_mapping(identity)
    if expected is not None:
        path = expected.get("project_path") or expected.get("project_file_path")
        workspace = expected.get("workspace_id")
        census_path = data.get("project_file_path")
        if path and census_path and _normalize_path(path) != _normalize_path(census_path):
            problems.append("official marker census project path does not match the bound identity")
        if workspace and data.get("workspace_id") and workspace != data.get("workspace_id"):
            problems.append("official marker census workspace does not match the bound identity")
    if data.get("census_complete") is False:
        problems.append(LIVE_OFFICIAL_MARKER_TWO_READ_UNOBTAINED)
    second_documents = data.get("documents_second")
    if second_documents is not None and (_as_mapping(data.get("documents")) or {}) != (_as_mapping(second_documents) or {}):
        problems.append("official marker entity schema changed between official read passes")
    if type(data.get("problems")) is list:
        problems.extend(item for item in data["problems"] if type(item) is str and item not in problems)

    documents = _as_mapping(data.get("documents")) or {}
    types = _as_mapping(data.get("types")) or {}
    schemas: dict[str, dict[str, Any]] = {}
    schema_listed = True
    for name in CONCRETE_MARKER_ENTITIES + ABSTRACT_ENTITIES + CONTAINER_ENTITIES:
        schema = _schema(documents, name)
        schemas[name] = schema
        if schema.get("listed") is not True:
            schema_listed = False
            problems.append(name + " official entity.document() was not listed")
        if name in ABSTRACT_ENTITIES and schema.get("isAbstract") is not True:
            problems.append(name + " official document does not list the type as abstract")

    concrete: dict[str, list[dict[str, Any]]] = {}
    for name in CONCRETE_MARKER_ENTITIES + CONTAINER_ENTITIES:
        typ = _as_mapping(types.get(name)) or {}
        rows, type_problems = _stable_type(typ.get("find"), typ.get("find_second"))
        problems.extend(name + ": " + item for item in type_problems)
        for row in rows:
            if row["entity"] != name:
                problems.append(name + " findInstances included a " + row["entity"] + " row")
        concrete[name] = rows

    derived: dict[str, list[dict[str, Any]]] = {}
    for name in ABSTRACT_ENTITIES:
        typ = _as_mapping(types.get(name)) or {}
        base, base_problems = _stable_type(typ.get("find"), typ.get("find_second"), allow_thin=True)
        problems.extend(name + " non-derived: " + item for item in base_problems)
        if base:
            problems.append(name + " findInstances without derived types was not empty")
        rows, type_problems = _stable_type(typ.get("find_derived"), typ.get("find_derived_second"), allow_thin=True)
        problems.extend(name + " derived: " + item for item in type_problems)
        derived[name] = rows

    concrete_markers = [row for name in CONCRETE_MARKER_ENTITIES for row in concrete.get(name, [])]
    partition_agrees = True
    for name, allowed in PARTITION.items():
        expected_ids = sorted(row["id"] for kind, rows in concrete.items() if kind in allowed for row in rows)
        actual_ids = _instance_ids(derived.get(name, []))
        actual_entities = {row["entity"] for row in derived.get(name, [])}
        if actual_ids != expected_ids or not actual_entities.issubset(set(allowed)):
            partition_agrees = False
            problems.append("official " + name + ".findInstances derived partition disagrees with the documented concrete types")
    triggerable_ids = {row["id"] for row in derived.get("Triggerable", [])}
    for row in concrete_markers:
        if row["entity"] in TRIGGERABLE_MARKER_ENTITIES and row["id"] not in triggerable_ids:
            partition_agrees = False
            problems.append("official Triggerable derived census is missing " + row["entity"] + " " + row["id"])

    tracks = {row["id"]: row for row in concrete.get("MarkerTrack", [])}
    timelines = {row["id"]: row for row in concrete.get("Timeline", [])}
    markers_by_id = {row["id"]: row for row in concrete_markers}

    unreadable_relationships: set[tuple[str, str, str]] = set()

    def dests(row: dict[str, Any], key: str, *, optional: bool = False) -> list[dict[str, str]] | None:
        rel = (row.get("relationships") or {}).get(key, {"destinations": []} if optional else {"destinations": []})
        try:
            return _destinations(rel)
        except ValueError as exc:
            problems.append(row["entity"] + " " + row["id"] + " " + key + ": " + str(exc))
            unreadable_relationships.add((row["entity"], row["id"], key))
            return None

    membership_agrees = True
    event_agrees = True
    required_present = True
    properties_readable = True
    destinations_official = True
    cross_event: list[dict[str, str]] = []
    events: dict[str, dict[str, Any]] = {}
    event_ids: dict[str, str] = {}

    track_members: dict[str, set[str]] = {tid: {item["id"] for item in (dests(row, "markers") or [])} for tid, row in tracks.items()}
    timeline_members: dict[str, set[str]] = {tid: {item["id"] for item in (dests(row, "markers") or [])} for tid, row in timelines.items()}

    for row in list(tracks.values()) + list(timelines.values()):
        for rel in _required_relationships(row["entity"], schemas):
            got = dests(row, rel)
            if got is None or not got:
                required_present = False
                problems.append(row["entity"] + " " + row["id"] + " is missing required " + rel)
        if row["entity"] == "Timeline":
            ok, _value = _property_value((row.get("properties") or {}).get("isProxyEnabled"))
            if not ok:
                properties_readable = False
                problems.append("Timeline " + row["id"] + " isProxyEnabled was not an official ManagedProperty read")

    for marker in concrete_markers:
        entity = marker["entity"]
        for prop in FUNCTIONAL_PROPERTIES[entity]:
            ok, _value = _property_value((marker.get("properties") or {}).get(prop))
            if not ok:
                properties_readable = False
                problems.append(entity + " " + marker["id"] + " " + prop + " was not an official ManagedProperty read")
        for rel in _required_relationships(entity, schemas):
            got = dests(marker, rel)
            if got is None or not got:
                required_present = False
                problems.append(entity + " " + marker["id"] + " is missing required " + rel)
        track = _one(dests(marker, "markerTrack"))
        timeline = _one(dests(marker, "timeline"))
        if track is None or timeline is None:
            continue
        if track["id"] not in tracks or timeline["id"] not in timelines:
            membership_agrees = False
            problems.append(entity + " " + marker["id"] + " points at an unknown MarkerTrack or Timeline")
            continue
        if marker["id"] not in track_members.get(track["id"], set()) or marker["id"] not in timeline_members.get(timeline["id"], set()):
            membership_agrees = False
            problems.append(entity + " " + marker["id"] + " is missing from its MarkerTrack.markers or Timeline.markers")
        track_event = _one(dests(tracks[track["id"]], "event"))
        timeline_event = _one(dests(timelines[timeline["id"]], "event"))
        if track_event is None or timeline_event is None or track_event["id"] != timeline_event["id"]:
            event_agrees = False
            problems.append(entity + " " + marker["id"] + " MarkerTrack.event and Timeline.event disagree or are missing")
            event_id = None
        else:
            event_id = track_event["id"]
            event_ids[marker["id"]] = event_id
            bucket = events.setdefault(event_id, {"event_id": event_id, "marker_ids": [], "track_ids": set()})
            bucket["marker_ids"].append(marker["id"])
            bucket["track_ids"].add(track["id"])
        dest = None
        if "destination" in FUNCTIONAL_RELATIONSHIPS[entity]:
            dest_rows = dests(marker, "destination", optional=True)
            if dest_rows is None:
                destinations_official = False
                problems.append(entity + " " + marker["id"] + " optional destination was unreadable; that is not an official empty destination")
            else:
                dest = _one(dest_rows)
        if dest is not None:
            if dest["entity"] not in OFFICIAL_TRANSITION_DESTINATION_ENTITIES or dest["entity"] in INVENTED_ENTITIES:
                destinations_official = False
                problems.append(entity + " " + marker["id"] + " destination entity " + dest["entity"] + " is not an official NamedMarker or LoopRegion")
            elif dest["id"] not in markers_by_id:
                destinations_official = False
                problems.append(entity + " " + marker["id"] + " destination was not present in the official concrete census")
            elif event_id is not None:
                dest_marker = markers_by_id[dest["id"]]
                dest_track = _one(dests(dest_marker, "markerTrack"))
                dest_event = _one(dests(tracks[dest_track["id"]], "event")) if dest_track and dest_track["id"] in tracks else None
                if dest_event and dest_event["id"] != event_id:
                    cross_event.append({
                        "source_id": marker["id"],
                        "source_entity": entity,
                        "destination_id": dest["id"],
                        "destination_entity": dest["entity"],
                        "source_event_id": event_id,
                        "destination_event_id": dest_event["id"],
                    })

    for tid, members in list(track_members.items()) + list(timeline_members.items()):
        unknown = [mid for mid in members if mid not in markers_by_id]
        if unknown:
            membership_agrees = False
            problems.append("MarkerTrack or Timeline " + tid + " lists marker identities outside the official concrete census")

    event_summaries = []
    multi_track_events = 0
    for event_id, bucket in sorted(events.items()):
        tracks_used = len(bucket["track_ids"])
        if tracks_used > 1:
            multi_track_events += 1
        event_summaries.append({
            "event_id": event_id,
            "marker_count": len(bucket["marker_ids"]),
            "marker_track_count": tracks_used,
        })

    problems = sorted(set(problems))
    census_complete = not any("truncated" in item or "changed between official read passes" in item or "identity" in item or "receipt is missing" in item for item in problems)
    qualified = (
        schema_listed
        and census_complete
        and partition_agrees
        and membership_agrees
        and event_agrees
        and required_present
        and properties_readable
        and destinations_official
        and not problems
        and data.get("writes_performed") is not True
    )
    return {
        _PARSER_MARK: True,
        "performed": True,
        "qualified": qualified,
        "writes_permitted": False,
        "executable": False,
        "write_contracts_verified": False,
        "recovery_verified": False,
        "enum_symbolic_labels_verified": False,
        "invented_destination_marker": False,
        "official_marker_schema_listed": schema_listed,
        "official_concrete_findinstances_complete": census_complete and not any(item.startswith(name + ":") and "truncated" in item for name in CONCRETE_MARKER_ENTITIES for item in problems),
        "official_derived_marker_partition_agrees": partition_agrees,
        "official_functional_properties_readable": properties_readable,
        "official_required_relationships_present": required_present,
        "official_track_timeline_event_agrees": event_agrees,
        "official_membership_agrees": membership_agrees,
        "official_transition_destinations_are_namedmarker_or_loopregion": destinations_official,
        "cross_event_destinations_observed": cross_event,
        "cross_event_destinations_are_not_a_write_contract": True,
        "marker_count": len(concrete_markers),
        "marker_track_count": len(tracks),
        "timeline_count": len(timelines),
        "events_with_markers": event_summaries,
        "multi_track_events_with_markers": multi_track_events,
        "concrete_markers": [
            {
                "id": row["id"],
                "entity": row["entity"],
                "properties": {key: ((row.get("properties") or {}).get(key) or {}).get("value") for key in FUNCTIONAL_PROPERTIES[row["entity"]]},
                "marker_track_id": (_one(dests(row, "markerTrack")) or {}).get("id"),
                "timeline_id": (_one(dests(row, "timeline")) or {}).get("id"),
                "destination": (lambda rows: None if rows is None else _one(rows))(dests(row, "destination", optional=True)) if "destination" in FUNCTIONAL_RELATIONSHIPS[row["entity"]] else None,
                "event_id": event_ids.get(row["id"]),
            }
            for row in concrete_markers
        ],
        "problems": problems,
        "reasons": [WRITE_REFUSAL],
    }


def _normalize_path(value: Any) -> str:
    if type(value) is not str:
        return ""
    return value.replace("\\", "/").lower()


def event_official_marker_audit(
    audit: Any,
    *,
    event_id: str | None = None,
    event_path: str | None = None,
    live_identity: Mapping[str, Any] | None = None,
    live_provenance: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    data = _as_mapping(audit)
    if data is None or data.get(_PARSER_MARK) is not True:
        return unperformed_official_marker_audit("official marker audit is missing")
    display = dict(data)
    display["event_id"] = event_id
    display["event_path"] = event_path
    display["writes_permitted"] = False
    display["executable"] = False
    display["write_contracts_verified"] = False
    display["recovery_verified"] = False
    if type(event_id) is not str or not event_id:
        display["event_marker_count"] = None
        display["event_scope_complete"] = False
        return display
    matches = [row for row in (data.get("events_with_markers") or []) if _as_mapping(row) and row.get("event_id") == event_id]
    markers = [row for row in (data.get("concrete_markers") or []) if True]
    # Filter displayed markers by this event via events_with_markers ids
    ids = set()
    if matches:
        # reconstruct from concrete list by event summary is incomplete (no ids list exported as set)
        pass
    event_rows = []
    for row in data.get("events_with_markers") or []:
        mapping = _as_mapping(row)
        if mapping and mapping.get("event_id") == event_id:
            event_rows.append(mapping)
    summary = event_rows[0] if event_rows else {"event_id": event_id, "marker_count": 0, "marker_track_count": 0}
    # concrete_markers do not currently include event_id; add it in qualify
    scoped = [row for row in (data.get("concrete_markers") or []) if _as_mapping(row) and row.get("event_id") == event_id]
    display["event_markers"] = scoped
    display["event_marker_count"] = summary.get("marker_count", len(scoped))
    display["event_marker_track_count"] = summary.get("marker_track_count", 0)
    display["event_scope_complete"] = data.get("qualified") is True
    display["qualified_for_event"] = data.get("qualified") is True
    display["read_qualified"] = data.get("qualified") is True
    display["read_scope"] = "official_marker_census_read"
    display["qualification_kind"] = "official_marker_census_read"
    display["write_scope"] = "closed"
    display["recovery_scope"] = "closed"
    display["writes_permitted"] = False
    display["write_contracts_verified"] = False
    display["recovery_verified"] = False
    display["official_marker_audit_sha256"] = None
    if live_provenance is not None:
        display["read_provenance"] = dict(live_provenance)
        if display["read_qualified"] is True and display["read_provenance"].get("complete") is not True:
            display["read_qualified"] = False
            display["qualified_for_event"] = False
            display["event_scope_complete"] = False
            display["problems"] = list(dict.fromkeys(list(display.get("problems") or []) + [LIVE_OFFICIAL_MARKER_TWO_READ_UNOBTAINED]))
        cas = official_marker_audit_cas_payload(
            audit=display,
            live_identity=live_identity,
            live_provenance=display.get("read_provenance"),
            event_id=event_id,
            event_path=event_path,
        )
        if cas is not None:
            import hashlib
            import json
            display["official_marker_audit_sha256"] = hashlib.sha256(
                json.dumps(cas, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
            ).hexdigest()
    else:
        display["read_provenance"] = None
    return display


def _dest_id(item: Any) -> str:
    if isinstance(item, Mapping):
        value = item.get("id")
        return value if type(value) is str else ""
    return ""


def _relationships_for_set_compare(relationships: Any) -> dict[str, Any]:
    data = _as_mapping(relationships) or {}
    comparable: dict[str, Any] = {}
    for name, row in data.items():
        mapping = _as_mapping(row) or {}
        if mapping.get("omitted") is True or mapping.get("present") is False:
            comparable[name] = {"omitted": True, "error": mapping.get("error")}
            continue
        dests = list(mapping.get("destinations") or [])
        dest_ids = tuple(sorted({_dest_id(item) for item in dests if _dest_id(item)}))
        comparable[name] = {
            "cardinality": mapping.get("cardinality"),
            "destinationType": mapping.get("destinationType"),
            "isRequired": mapping.get("isRequired"),
            "destination_ids": dest_ids,
        }
    return comparable


def _relationship_order_problems(first_rows: list[dict[str, Any]], second_rows: list[dict[str, Any]]) -> list[str]:
    problems: list[str] = []
    second_by_id = {row.get("id"): row for row in second_rows}
    for row in first_rows:
        ident = row.get("id")
        other = second_by_id.get(ident)
        if not other:
            continue
        first_rel = _as_mapping(row.get("relationships")) or {}
        second_rel = _as_mapping(other.get("relationships")) or {}
        for name in sorted(set(first_rel) | set(second_rel)):
            a = _as_mapping(first_rel.get(name)) or {}
            b = _as_mapping(second_rel.get(name)) or {}
            if a.get("omitted") is True or b.get("omitted") is True:
                continue
            order_a = tuple(_dest_id(item) for item in (a.get("destinations") or []) if _dest_id(item))
            order_b = tuple(_dest_id(item) for item in (b.get("destinations") or []) if _dest_id(item))
            if tuple(sorted(set(order_a))) == tuple(sorted(set(order_b))) and order_a != order_b:
                problems.append(
                    (row.get("entity") or "object")
                    + " "
                    + str(ident)
                    + " relationship order of "
                    + name
                    + " changed between official read passes"
                )
    return problems


OFFICIAL_MARKER_BOUNDED_OUTPUT_BYTES = 65536
OFFICIAL_MARKER_CENSUS_READER_BEGIN = "BEGIN OFFICIAL MARKER CENSUS READ"
OFFICIAL_MARKER_CENSUS_READER_END = "END OFFICIAL MARKER CENSUS READ"
LIVE_OFFICIAL_MARKER_TWO_READ_UNOBTAINED = (
    "official marker schema, ManagedProperty, or relationship two-read was not obtained live"
)
OFFICIAL_MARKER_CENSUS_SHARDS = (
    {
        "name": "documents_and_concrete",
        "includeDocuments": True,
        "includeDerived": False,
        "entities": list(CONCRETE_MARKER_ENTITIES),
    },
    {
        "name": "containers",
        "includeDocuments": False,
        "includeDerived": False,
        "entities": list(CONTAINER_ENTITIES),
    },
    {
        "name": "abstract_and_triggerable",
        "includeDocuments": False,
        "includeDerived": True,
        "entities": list(ABSTRACT_ENTITIES),
    },
)


def official_marker_census_reader_is_packaged(source: str) -> bool:
    return (
        type(source) is str
        and source.count(OFFICIAL_MARKER_CENSUS_READER_BEGIN) == 1
        and source.count(OFFICIAL_MARKER_CENSUS_READER_END) == 1
        and "function readOfficialMarkerCensus" in source
        and "function readOfficialMarkerCensusShard" in source
        and ".setValue(" not in source
        and "studio.project.save" not in source
        and "studio.project.build" not in source
    )


def merge_official_marker_census_shards(shards: list[Mapping[str, Any]]) -> dict[str, Any]:
    merged = {
        "schema": 1,
        "writes_performed": False,
        "official_reader": True,
        "truncated": False,
        "problems": [],
        "invented_destination_marker": False,
        "documents": {},
        "types": {},
        "project_file_path": None,
        "workspace_id": None,
    }
    if not shards:
        merged["official_reader"] = False
        merged["problems"] = [LIVE_OFFICIAL_MARKER_TWO_READ_UNOBTAINED]
        return merged
    for shard in shards:
        data = _as_mapping(shard)
        if data is None or data.get("official_reader") is not True:
            merged["official_reader"] = False
            merged["problems"].append(LIVE_OFFICIAL_MARKER_TWO_READ_UNOBTAINED)
            if data is not None and type(data.get("problems")) is list:
                merged["problems"].extend(item for item in data["problems"] if type(item) is str)
            continue
        if data.get("writes_performed") is True:
            merged["writes_performed"] = True
            merged["problems"].append("official marker census receipt reported writes")
        if data.get("truncated") is True:
            merged["truncated"] = True
        if data.get("invented_destination_marker") is True or data.get("destination_marker_model_available") is True:
            merged["invented_destination_marker"] = True
            merged["destination_marker_model_available"] = data.get("destination_marker_model_available")
        if type(data.get("problems")) is list:
            merged["problems"].extend(item for item in data["problems"] if type(item) is str)
        for section in ("documents", "types"):
            for key, value in (_as_mapping(data.get(section)) or {}).items():
                if key in merged[section] and merged[section][key] != value:
                    merged["official_reader"] = False
                    merged["problems"].append("marker census shard evidence changed")
                merged[section][key] = value
        for field in ("project_file_path", "workspace_id"):
            value = data.get(field)
            if merged[field] is not None and merged[field] != value:
                merged["official_reader"] = False
                merged["problems"].append("marker census shard identity changed")
            if value:
                merged[field] = value
    merged["problems"] = list(dict.fromkeys(merged["problems"]))
    return merged


def compose_official_marker_census_two_read(first: Mapping[str, Any], second: Mapping[str, Any]) -> dict[str, Any]:
    composed = dict(first)
    composed["project_file_path_second"] = second.get("project_file_path")
    composed["workspace_id_second"] = second.get("workspace_id")
    composed["documents_second"] = second.get("documents") or {}
    composed["writes_performed"] = first.get("writes_performed") is True or second.get("writes_performed") is True
    composed["truncated"] = first.get("truncated") is True or second.get("truncated") is True
    composed["official_reader"] = first.get("official_reader") is True and second.get("official_reader") is True
    problems = list(first.get("problems") or []) + list(second.get("problems") or [])
    types: dict[str, Any] = {}
    first_types = _as_mapping(first.get("types")) or {}
    second_types = _as_mapping(second.get("types")) or {}
    for name in sorted(set(first_types) | set(second_types)):
        left = _as_mapping(first_types.get(name)) or {}
        right = _as_mapping(second_types.get(name)) or {}
        types[name] = {
            "find": left.get("find"),
            "find_second": right.get("find"),
            "find_derived": left.get("find_derived"),
            "find_derived_second": right.get("find_derived"),
        }
    composed["types"] = types
    schema_problems = official_marker_schema_two_read_problems(first, second)
    problems.extend(schema_problems)
    composed["problems"] = list(dict.fromkeys(problems))
    return composed


def official_marker_schema_two_read_problems(first: Mapping[str, Any], second: Mapping[str, Any]) -> list[str]:
    problems: list[str] = []
    if (_as_mapping(first.get("documents")) or {}) != (_as_mapping(second.get("documents")) or {}):
        problems.append("official marker entity schema changed between official read passes")
    return problems


def official_marker_audit_cas_payload(
    *,
    audit: Mapping[str, Any],
    live_identity: Mapping[str, Any] | None,
    live_provenance: Mapping[str, Any] | None,
    event_id: str | None,
    event_path: str | None,
) -> dict[str, Any] | None:
    if audit.get("problems"):
        return None
    if audit.get("read_qualified") is not True and audit.get("qualified_for_event") is not True and audit.get("qualified") is not True:
        return None
    provenance = _as_mapping(live_provenance) or {}
    if provenance.get("complete") is not True:
        return None
    identity = _as_mapping(live_identity) or {}
    project_path = identity.get("project_path")
    workspace_id = identity.get("workspace_id")
    if type(project_path) is not str or not project_path or type(workspace_id) is not str or not workspace_id:
        return None
    marker_ids = sorted(
        row.get("id")
        for row in (audit.get("event_markers") or [])
        if isinstance(row, Mapping) and type(row.get("id")) is str
    )
    return {
        "read_scope": "official_marker_census_read",
        "qualification_kind": "official_marker_census_read",
        "project_path": project_path.replace("\\", "/"),
        "workspace_id": workspace_id,
        "event_id": event_id,
        "event_path": event_path,
        "official_marker_schema_listed": audit.get("official_marker_schema_listed") is True,
        "official_managed_property_two_read": provenance.get("official_managed_property_two_read") is True,
        "official_relationship_two_read": provenance.get("official_relationship_two_read") is True,
        "marker_ids": marker_ids,
        "marker_count": audit.get("event_marker_count"),
        "read_source": provenance.get("read_source") or "official_script_server_marker_census_read",
        "reader_sha256": provenance.get("reader_sha256"),
    }


def graph_display_conflicts_with_official_marker_audit(graph: Mapping[str, Any], audit: Mapping[str, Any]) -> list[str]:
    """Return problems when the displayed event graph disagrees with official marker audit facts."""
    problems: list[str] = []
    event_id = audit.get("event_id")
    official_rows = {
        row.get("id"): row
        for row in (audit.get("event_markers") or [])
        if isinstance(row, Mapping) and type(row.get("id")) is str
    }
    nodes = graph.get("nodes") if type(graph.get("nodes")) is list else []
    displayed = []
    for node in nodes:
        mapping = _as_mapping(node)
        if mapping is None:
            continue
        entity = mapping.get("entity")
        ident = mapping.get("id")
        if entity in CONCRETE_MARKER_ENTITIES and type(ident) is str:
            displayed.append(mapping)
    for node in displayed:
        ident = node.get("id")
        official = official_rows.get(ident)
        if official is None:
            problems.append("event graph displays marker " + ident + " that is absent from the official marker audit")
            continue
        if official.get("entity") != node.get("entity"):
            problems.append("event graph entity for marker " + ident + " conflicts with the official marker audit")
        official_event = official.get("event_id")
        node_event = node.get("event_id") or node.get("event")
        if type(node_event) is str and official_event and node_event != official_event:
            problems.append("event graph event assignment for marker " + ident + " conflicts with the official marker audit")
        if event_id and official_event and official_event != event_id and ident in official_rows:
            problems.append("event graph displays a marker from another Event as if it belonged to this Event")
    return list(dict.fromkeys(problems))


def complete_live_official_marker_provenance(*, reader_sha256: str, live_identity_bound: bool) -> dict[str, Any]:
    bound = live_identity_bound is True
    return {
        "official_entity_schema_read": True,
        "official_managed_property_two_read": True,
        "official_relationship_two_read": True,
        "live_identity_bound": bound,
        "fixture_was_not_used_as_live_schema": True,
        "read_source": "official_script_server_marker_census_read",
        "reader_sha256": reader_sha256,
        "complete": bound,
        "reason": None if bound else "live project identity was missing or changed during official marker reads",
    }


def unperformed_live_official_marker_provenance(*, reason: str, reader_sha256: str | None = None) -> dict[str, Any]:
    return {
        "official_entity_schema_read": False,
        "official_managed_property_two_read": False,
        "official_relationship_two_read": False,
        "live_identity_bound": False,
        "fixture_was_not_used_as_live_schema": True,
        "read_source": "official_script_server_marker_census_read",
        "reader_sha256": reader_sha256,
        "complete": False,
        "reason": reason,
    }
