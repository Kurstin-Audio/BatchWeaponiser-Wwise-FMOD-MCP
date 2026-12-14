"""Positive ordered new-child membership only; never an entire future graph."""
from copy import deepcopy
from batchweaponiser.fmod.fmod_relationship_checks import RELATIONSHIP_RULES

FIELDS=frozenset({'groupTracks','parameters','modules','sounds','modulators'})


class CreatedMembershipProjection:
    def __init__(self,created):
        self.created=created;self.members={};self.steps=[]

    def handles(self,op):
        return (op.type=='verify' and op.data.get('check')=='relationship_contains'
            and op.data.get('relationship') in FIELDS and 'event' in op.data
            and any(str(op.data.get(key,'')).startswith('op:') for key in ('ref','expected')))

    def _types(self,parent,field,child,event):
        source_types,child_types=RELATIONSHIP_RULES[field]
        if field in {'groupTracks','parameters'}:
            if parent!=event:raise ValueError('Created membership needs the exact root Event')
        else:
            source=self.created.get(parent,{})
            if source.get('entity') not in source_types or source.get('event_ref')!=event:
                raise ValueError('Created membership requires an exact prior typed parent in the owner Event')
        target=self.created.get(child,{})
        if target.get('entity') not in child_types or target.get('event_ref')!=event:
            raise ValueError('Created membership requires an exact prior typed child in the same Event')

    def record(self,parent,field,child,event):
        self._types(parent,field,child,event)
        self.members.setdefault((parent,field,event),set()).add(child)
        self.steps.append(dict(kind='symbolic_membership_assignment',source_ref=parent,
            relationship=field,destination_ref=child,event_ref=event))

    def verify(self,op,event,source):
        field=op.data['relationship'];child=op.data['expected']
        self._types(source,field,child,event)
        passed=child in self.members.get((source,field,event),set())
        self.steps.append(dict(operation_id=op.id,kind='symbolic_membership_verification',
            source_ref=source,relationship=field,destination_ref=child,event_ref=event,
            passed=passed,runtime_verification_required=True))
        if not passed:raise ValueError('Created child membership is not established by preceding explicit operations')

    def report(self):
        return dict(schema=1,steps=deepcopy(self.steps),execution_performed=False,
            predicted_runtime_guids=False,runtime_verification_required=True,
            complete_future_topology=False,playback_semantics_verified=False)
