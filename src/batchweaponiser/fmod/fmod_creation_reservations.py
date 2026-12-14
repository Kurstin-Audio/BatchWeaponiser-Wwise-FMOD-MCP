"""Plan-local named creation reservations. Not objects, GUIDs or permission."""
from copy import deepcopy
from batchweaponiser.fmod.fmod_scalars import _json
from batchweaponiser.fmod.fmod_plan import is_safe_fmod_name

RULES={
    'create_event_folder':('event','parent_folder','EventFolder',{'EventFolder','MasterEventFolder'}),
    'create_event':('event','parent_folder','Event',{'EventFolder','MasterEventFolder'}),
    'create_bank':('bank','parent_folder','Bank',{'BankFolder','MasterBankFolder'}),
    'create_mixer_group':('bus','output','MixerGroup',{'MixerGroup','MixerMaster'})}


class CreationReservations:
    def __init__(self,adapter):
        self.adapter=adapter;self.created={};self.parents={};self.names={};self.rows=[]

    def _parent(self,ref,entities):
        if ref.startswith('op:'):
            if self.created.get(ref) not in entities:
                raise ValueError('Named creation requires an exact correctly typed prior parent')
            return 'created:'+ref
        found=self.adapter.resolve(ref)
        if (type(found) is not dict or found.get('entity') not in entities
                or type(found.get('id')) is not str or not found['id'] or self.adapter.resolve(ref)!=found):
            raise ValueError('Named creation parent is missing, changed or has the wrong type')
        if ref in self.parents and _json(self.parents[ref])!=_json(found):
            raise ValueError('Named creation parent changed during ordered validation')
        if any(row['id'].casefold()==found['id'].casefold() and _json(row)!=_json(found) for row in self.parents.values()):
            raise ValueError('Named creation parent aliases disagree')
        self.parents[ref]=deepcopy(found)
        return 'live:'+found['id'].casefold()

    def observe(self,op):
        if op.type not in RULES:return
        namespace,parent_field,entity,parents=RULES[op.type]
        name=op.data['name']
        if not is_safe_fmod_name(name):raise ValueError('Named reservation requires an exact safe name')
        parent=self._parent(op.data[parent_field],parents)
        key=(namespace,parent,name.casefold())
        if key in self.names:
            raise ValueError('Planned creation name collision between '+self.names[key]+' and '+op.id)
        ref='op:'+op.id
        if ref in self.created:raise ValueError('Duplicate named creation operation identity')
        self.names[key]=op.id;self.created[ref]=entity
        self.rows.append(dict(operation_id=op.id,namespace=namespace,parent_key=parent,
            parent_ref=op.data[parent_field],name=name,entity=entity,result_ref=ref))

    def report(self):
        for ref,row in list(self.parents.items()):self._parent(ref,{row['entity']})
        return dict(schema=1,execution_performed=False,predicted_runtime_guids=False,
            runtime_verification_required=True,reservations=deepcopy(self.rows),parent_baselines=deepcopy(self.parents))


class CreationReservationProjection:
    """Compose with existing postcondition projection; never replace its checks."""
    def __init__(self,adapter,inner):
        self.adapter=adapter;self.inner=inner;self.reservations=CreationReservations(adapter)
    def validate(self,op,prior_refs):
        errors,warnings=(self.inner.validate(op,prior_refs) if self.inner
            else self.adapter.validate_operation_live(op,prior_refs))
        if not errors:
            try:self.reservations.observe(op)
            except (ValueError,KeyError) as exc:return [str(exc)],warnings
        return errors,warnings
    def report(self):
        result=self.inner.report() if self.inner else dict(schema=1,execution_performed=False,runtime_verification_required=True)
        result['creation_reservations']=self.reservations.report()
        return result
