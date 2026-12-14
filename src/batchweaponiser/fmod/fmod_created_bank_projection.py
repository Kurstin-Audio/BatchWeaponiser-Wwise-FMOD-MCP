"""Ordered explicit membership for new Events, not predicted SDK objects.

Only positive assignments establish proof. No assumptions about Studio's new
Event defaults, no graph hash/GUID synthesis and no write/permission methods.
"""
from copy import deepcopy
from batchweaponiser.fmod.fmod_scalars import _json
from batchweaponiser.fmod.fmod_plan import FMOD_MUTATING_OPERATION_TYPES

# Fixed operations which do not remove or replace an Event's banks relationship.
# Unknown preceding mutation invalidates symbolic proof rather than being ignored.
PRESERVING=frozenset({'import_audio','create_event_folder','create_event','create_bank','create_mixer_group',
    'assign_to_bank','route_event_output','add_single_instrument','attach_parameter_preset',
    'create_group_track','create_timeline_track','add_parameter_single_instrument',
    'add_instrument_adsr','add_timeline_multi_instrument','add_timeline_event_instrument','add_timeline_programmer_sound',
    'add_playlist_single_sound','add_command_sound','initialize_playlist_weights',
    'set_playlist_weights','copy_playlist_modes'})


class CreatedBankMembershipProjection:
    def __init__(self,adapter):
        self.adapter=adapter;self.created={};self.members={};self.banks={};self.steps=[];self.unknown=[]

    def observe(self,op):
        if op.type in {'create_event','create_bank'}:
            ref='op:'+op.id
            if ref in self.created:raise ValueError('Duplicate symbolic creation identity')
            self.created[ref]='Event' if op.type=='create_event' else 'Bank'
            if op.type=='create_event':self.members[ref]=set()
        if op.type in FMOD_MUTATING_OPERATION_TYPES and op.type not in PRESERVING:
            self.unknown.append(op.id)

    def handles(self,op):
        return ((op.type=='assign_to_bank' and str(op.data.get('event','')).startswith('op:'))
            or (op.type=='verify' and op.data.get('check')=='soundbank_inclusion'
                and str(op.data.get('object_ref','')).startswith('op:')))

    def _bank(self,ref):
        if ref.startswith('op:'):
            if self.created.get(ref)!='Bank':raise ValueError('Bank membership needs an exact prior Bank creation')
            return ref
        found=self.adapter.resolve(ref)
        if (type(found) is not dict or found.get('entity')!='Bank'
                or type(found.get('id')) is not str or not found['id']
                or type(found.get('path')) is not str or not found['path'].startswith('bank:/')):
            raise ValueError('Bank membership needs an exact live Bank identity')
        node=self.adapter.inspect_reference_leaf(found['id'])
        after=self.adapter.resolve(ref)
        if (found!=after or type(node) is not dict or node.get('id')!=found['id']
                or node.get('entity')!='Bank' or node.get('path')!=found['path']):
            raise ValueError('Live Bank changed during symbolic membership observation')
        evidence={'identity':deepcopy(found),'node':deepcopy(node)}
        if ref in self.banks and _json(self.banks[ref])!=_json(evidence):
            raise ValueError('Live Bank changed during ordered membership validation')
        # A GUID and path alias may name the same Bank, but must not disagree.
        if any(row['identity']['id']==found['id'] and _json(row)!=_json(evidence) for row in self.banks.values()):
            raise ValueError('Bank aliases disagree during ordered membership validation')
        self.banks[ref]=evidence
        return found['id']

    def validate(self,op):
        if self.unknown:raise ValueError('Cannot prove new Event Bank membership after operations: '+', '.join(self.unknown))
        event=op.data['event'] if op.type=='assign_to_bank' else op.data['object_ref']
        if self.created.get(event)!='Event':raise ValueError('Bank membership needs an exact prior Event creation')
        bank=self._bank(op.data['bank'] if op.type=='assign_to_bank' else op.data['ref'])
        if op.type=='assign_to_bank':
            self.members[event].add(bank)
            self.steps.append(dict(operation_id=op.id,kind='symbolic_bank_assignment',event_ref=event,bank_id=bank))
        else:
            passed=bank in self.members[event]
            self.steps.append(dict(operation_id=op.id,kind='symbolic_bank_inclusion',event_ref=event,
                bank_id=bank,passed=passed,runtime_verification_required=True))
            if not passed:raise ValueError('Bank membership is not established by preceding explicit assignments')

    def report(self):
        for ref in list(self.banks):self._bank(ref)
        return dict(schema=1,execution_performed=False,predicted_runtime_guids=False,
            runtime_verification_required=True,steps=deepcopy(self.steps),
            bank_baselines=deepcopy(self.banks),unprojected_operations=list(self.unknown))
