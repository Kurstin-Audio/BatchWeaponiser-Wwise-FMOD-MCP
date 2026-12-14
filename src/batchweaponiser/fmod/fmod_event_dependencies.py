"""Event-reference reachability and potential Bank impact, not build prediction.

The fixed read census supplies EventSound/SnapshotModule/CommandSound relationships, Event
search contexts and two-sided Bank membership. No graph edge grants mutation.
"""
from batchweaponiser.fmod.fmod_audio_consumers import _guid, _path
from batchweaponiser.fmod.fmod_source_sync import _key
from batchweaponiser.fmod.fmod_source_sync_authorization import _relative

MAX_LINKS = 640000


def validate_event_dependencies(evidence):
    """Extend already normalized schema-2 audio evidence in place, or refuse."""
    events = {e["id"]: e for e in evidence["events"]}
    known = {row["id"] for name in ("events", "audio_files", "sounds") for row in evidence[name]}
    instruments, banks = {}, {}
    work = 0

    def spend(n):
        nonlocal work
        work += n
        if work > MAX_LINKS:
            raise ValueError("event dependency evidence budget exceeded")

    def rows(name, shape, target):
        values = evidence.get(name)
        if type(values) is not list or len(values) > 20000:
            raise ValueError("missing or oversized event dependency census")
        for row in values:
            if type(row) is not dict or set(row) != shape:
                raise ValueError("invalid event dependency row shape")
            identifier = _guid(row["id"])
            if identifier in known:
                raise ValueError("duplicate event dependency identity")
            known.add(identifier); target[identifier] = row
        if len(known) > 20000:
            raise ValueError("total consumer node budget exceeded")
        values.sort(key=lambda row: row["id"])

    rows("event_instruments", {"id", "entity", "relationships", "event_references"}, instruments)
    rows("banks", {"id", "path", "event_ids"}, banks)
    contexts = {i: [] for i in instruments}
    expected_inverse = {e: [] for e in events}
    expected_commands = {e: [] for e in events}
    edges = []
    for event in events.values():
        if event["entity"] not in {"Event", "Snapshot"}:
            raise ValueError("unsupported event context entity")
        for instrument in event["instrument_ids"]:
            spend(1)
            if instrument not in contexts:
                raise ValueError("Event search context contains an unknown event instrument")
            contexts[instrument].append(event["id"])
    for instrument in instruments.values():
        if instrument["entity"] not in {"EventSound", "CommandSound", "SnapshotModule"}:
            raise ValueError("unsupported event instrument entity")
        relations = instrument["relationships"]
        if type(relations) is not dict or len(relations) > 4096:
            raise ValueError("event instrument relationship map unavailable")
        expected_links = []
        for name, relation in relations.items():
            spend(1)
            if (type(name) is not str or not name or len(name) > 256 or type(relation) is not dict
                    or set(relation) != {"cardinality", "ordered", "destinations"}
                    or relation["cardinality"] not in {"ToOne", "ToMany"}
                    or type(relation["ordered"]) is not bool or type(relation["destinations"]) is not list):
                raise ValueError("invalid event instrument relationship contract")
            ds = relation["destinations"]
            if len(ds) > 20000 or (relation["cardinality"] == "ToOne" and len(ds) > 1):
                raise ValueError("invalid event instrument destination cardinality")
            seen = set()
            for target in ds:
                spend(1)
                if type(target) is not dict or set(target) != {"id", "entity"}:
                    raise ValueError("invalid event reference destination shape")
                identifier = _guid(target["id"]); entity = target["entity"]
                if type(entity) is not str or not entity or len(entity) > 256 or identifier in seen:
                    raise ValueError("unknown or duplicate event reference destination")
                seen.add(identifier)
                if identifier in events and events[identifier]["entity"] != entity:
                    raise ValueError("event reference destination type disagrees with census")
                if entity in {"Event", "Snapshot"}:
                    if identifier not in events:
                        raise ValueError("event instrument targets an event absent from census")
                    expected_links.append({"relationship": name, "target_id": identifier})
                elif instrument["entity"] in {"EventSound", "SnapshotModule"} and name == "event":
                    raise ValueError("EventSound.event targets a non-event")
            if not relation["ordered"]:
                ds.sort(key=lambda item: item["id"])
        expected_links.sort(key=lambda item: (item["relationship"], item["target_id"]))
        actual = instrument["event_references"]
        if type(actual) is not list or actual != expected_links:
            raise ValueError("event reference summary disagrees with complete relationship maps")
        if instrument["entity"] in {"EventSound", "SnapshotModule"}:
            relation = relations.get("event")
            if not relation or relation["cardinality"] != "ToOne":
                raise ValueError("EventSound.event contract missing")
            for target in relation["destinations"]:
                expected_inverse[target["id"]].append(instrument["id"])
        else:
            relation = relations.get("commandTarget")
            if not relation or relation["cardinality"] != "ToOne":
                raise ValueError("CommandSound.commandTarget contract missing")
            for target in relation["destinations"]:
                if target["id"] in events:
                    expected_commands[target["id"]].append(instrument["id"])
        if expected_links and not contexts[instrument["id"]]:
            raise ValueError("referencing event instrument has no verified Event context")
        # Conservative reference influence, including commands whose start/stop
        # semantics are not inferred from field names or runtime conditions.
        for link in expected_links:
            for source in contexts[instrument["id"]]:
                spend(1)
                edges.append({"source_event_id": source, "target_event_id": link["target_id"],
                              "instrument_id": instrument["id"], "relationship": link["relationship"],
                              "entity": instrument["entity"]})
    for event in events.values():
        if event["command_reference_ids"] != sorted(expected_commands[event["id"]]):
            raise ValueError("Event.commandSounds and CommandSound.commandTarget disagree")
        event_sound_refs = []
        for identifier in event["reference_ids"]:
            spend(1)
            consumer = instruments.get(identifier)
            if consumer is None:
                raise ValueError("Event.references contains an uncensused instrument")
            if consumer["entity"] in {"EventSound", "SnapshotModule"}:
                event_sound_refs.append(identifier)
            elif not any(link["target_id"] == event["id"] for link in consumer["event_references"]):
                raise ValueError("Event.references command has no corresponding forward target")
        if sorted(event_sound_refs) != sorted(expected_inverse[event["id"]]):
            raise ValueError("Event.references and EventSound.event disagree")
    bank_paths = set(); expected_banks = {e: [] for e in events}
    for bank in banks.values():
        path = _path(bank["path"])
        if not path.startswith("bank:/") or _key(path) in bank_paths:
            raise ValueError("ambiguous or invalid Bank path")
        _relative(path[6:]); bank_paths.add(_key(path))
        ids = bank["event_ids"]
        if type(ids) is not list or len(ids) > 20000:
            raise ValueError("Bank.events must be a complete bounded list")
        seen = set()
        for identifier in ids:
            spend(1); _guid(identifier)
            if identifier not in events or identifier in seen:
                raise ValueError("Bank.events contains unknown/duplicate event")
            seen.add(identifier); expected_banks[identifier].append(bank["id"])
        ids.sort()
    for event in events.values():
        if event["bank_ids"] != sorted(expected_banks[event["id"]]):
            raise ValueError("Event.banks and Bank.events disagree")
    evidence["instrument_event_contexts"] = {i: sorted(v) for i, v in sorted(contexts.items())}
    evidence["event_dependency_edges"] = sorted(edges, key=lambda row: (
        row["source_event_id"], row["target_event_id"], row["instrument_id"], row["relationship"]))


def annotate_affected_dependencies(effects, evidence):
    """Bounded reverse reachability, cycle-safe, without exponential path lists."""
    events = {e["id"]: e for e in evidence["events"]}
    incoming = {e: set() for e in events}
    for edge in evidence["event_dependency_edges"]:
        incoming[edge["target_event_id"]].add(edge["source_event_id"])
    cache = {}; work = 0; output_cells = 0
    for effect in effects:
        seed = tuple(effect["event_context_ids"])
        if seed not in cache:
            seen = set(); pending = list(seed)
            while pending:
                identifier = pending.pop(); work += 1
                if work > MAX_LINKS:
                    raise ValueError("event dependency reachability budget exceeded")
                if identifier in seen:
                    continue
                seen.add(identifier); pending.extend(incoming[identifier] - seen)
            bank_ids = {b for e in seen for b in events[e]["bank_ids"]}
            cache[seed] = sorted(seen), sorted(bank_ids)
        affected, banks = cache[seed]
        output_cells += len(affected) + len(banks)
        if output_cells > MAX_LINKS:
            raise ValueError("affected event/Bank evidence budget exceeded")
        effect["affected_event_ids"] = list(affected)
        effect["affected_bank_ids"] = list(banks)
