"""Official 2.03 EventSound.event destinations.

EventSound.event accepts an Event or Snapshot as its playback target.
The allowlist applies to target resolution only.
"""
EVENTSOUND_EVENT_TARGET_ENTITIES = frozenset({"Event", "Snapshot"})


def eventsound_event_target_entity(entity, path=None, identifier=None):
    """Return the destination entity or raise for a wrong type or path prefix."""
    if entity not in EVENTSOUND_EVENT_TARGET_ENTITIES:
        raise ValueError("EventSound.event can only reference an existing Event or Snapshot")
    if path is not None and identifier is not None and path != identifier:
        if entity == "Snapshot" and not (isinstance(path, str) and path.startswith("snapshot:/")):
            raise ValueError("Snapshot EventSound.event destinations require a snapshot:/ path or the literal GUID")
        if entity == "Event" and not (isinstance(path, str) and path.startswith("event:/")):
            raise ValueError("Event EventSound.event destinations require an event:/ path or the literal GUID")
    return entity
