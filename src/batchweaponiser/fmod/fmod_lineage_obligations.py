"""Private synchronous parent obligations, NEVER a permission/result cache.

No active original review: this helper returns UNHANDLED to its fixed caller.
The completed-member caller separately selects an eligible whole read round.
The actual review owns a process-wide write fence; cross-thread use is refused.
"""
from contextvars import ContextVar


UNHANDLED=object()
ACTIVE=ContextVar('fmod_original_lineage_obligations',default=None)


def defer_original_parent(value,kind,permission,*,owned=None,claimant=None,metadata=None):
    frame=ACTIVE.get()
    if frame is None:return UNHANDLED
    from batchweaponiser.fmod.fmod_original_lineage_round import _OriginalLineageRound
    if type(frame) is not _OriginalLineageRound:
        raise ValueError('Unknown original lineage obligation owner')
    return _OriginalLineageRound.defer(frame,value,kind,permission,owned=owned,claimant=claimant,metadata=metadata)


def original_member_vector_binding(value,permission):
    """Same live round's immutable baseline ONLY, never validated data/success."""
    frame=ACTIVE.get()
    if frame is None:return UNHANDLED
    from batchweaponiser.fmod.fmod_original_lineage_round import _OriginalLineageRound
    if type(frame) is not _OriginalLineageRound:
        raise ValueError('Unknown original member vector binding owner')
    return _OriginalLineageRound.member_vector_binding(frame,value,permission)
