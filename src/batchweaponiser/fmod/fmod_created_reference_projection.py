"""Ordered positive ToOne proof for new objects, never a future Studio graph."""
from copy import deepcopy
import hashlib
import math
from batchweaponiser.fmod.fmod_scalars import _json
from batchweaponiser.fmod.fmod_plan import FMOD_MUTATING_OPERATION_TYPES
from batchweaponiser.fmod.fmod_created_bank_projection import PRESERVING
from batchweaponiser.fmod.fmod_eventsound_event_targets import EVENTSOUND_EVENT_TARGET_ENTITIES

RULES={'audioFile':('SingleSound',frozenset({'AudioFile'})),
       'event':('EventSound',EVENTSOUND_EVENT_TARGET_ENTITIES),
       'preset':('ParameterProxy',frozenset({'GameParameter'})),
       'output':('Event',frozenset({'MixerGroup','MixerMaster'}))}


class CreatedReferenceProjection:
    def __init__(self,adapter):
        self.adapter=adapter;self.created={};self.links={};self.destinations={};self.steps=[];self.unknown=[]
        self.parents={}
        self.parameters={};self.page_parameters={}
        self.events={}
        self.commands={}
        self.properties={}
        from batchweaponiser.fmod.fmod_created_membership import CreatedMembershipProjection
        self.membership=CreatedMembershipProjection(self.created)

    def _event(self,ref):
        if ref.startswith('op:'):
            if self.created.get(ref)!={'entity':'Event','event_ref':ref}:
                raise ValueError('Created reference proof requires an exact prior Event creation')
            return ref
        from batchweaponiser.fmod.fmod_verify import _stable_event
        graphs,core,found=_stable_event(self.adapter,ref,10000,{'ref':ref,'passed':False})
        evidence={'identity':deepcopy(found),'graph':deepcopy(graphs[-1])}
        from batchweaponiser.fmod.fmod_scalars import require_complete_graph
        def signature(row):return _json({'identity':row['identity'],'core':require_complete_graph(row['graph'])})
        if ref in self.events and signature(self.events[ref])!=signature(evidence):
            raise ValueError('Existing Event original graph changed during creation reference validation')
        if any(row['identity']['id']==found['id'] and signature(row)!=signature(evidence) for row in self.events.values()):
            raise ValueError('Existing Event aliases disagree during creation reference validation')
        self.events[ref]=evidence
        return found['id']

    def _parameter(self,ref):
        preset=self._destination(ref,{'ParameterPreset'})
        observed=self.adapter.describe_parameter(ref)
        keys=('id','parameter_id','path','entity','parameter_type','minimum','maximum',
              'initial_value','enumeration_labels','is_global')
        if (type(observed) is not dict or observed.get('found') is not True or observed.get('problems')!=[]
                or any(key not in observed for key in keys) or observed['id']!=preset
                or observed['path']!=(self.destinations[ref]['identity'].get('path') or preset)
                or observed['entity']!='ParameterPreset' or observed['parameter_type'] not in {'UserDiscrete','UserEnumeration'}):
            raise ValueError('Created parameter page requires a complete existing discrete/enumeration Preset definition')
        core={key:deepcopy(observed[key]) for key in keys}
        for key in ('minimum','maximum','initial_value'):
            try:finite=type(core[key]) in (int,float) and math.isfinite(core[key])
            except OverflowError:finite=False
            if not finite:
                raise ValueError('Created parameter page requires finite explicit bounds/default')
        labels=core['enumeration_labels']
        if (type(core['is_global']) is not bool or not core['minimum']<=core['initial_value']<=core['maximum']
                or type(labels) is not list or any(type(label) is not str for label in labels)
                or len(set(labels))!=len(labels) or core['parameter_type']=='UserEnumeration' and not labels):
            raise ValueError('Created parameter page has incomplete/ambiguous definition facts')
        digest=hashlib.sha256(_json(core).encode()).hexdigest()
        if digest!=observed.get('parameter_sha256'):
            raise ValueError('Created parameter definition hash does not match its complete facts')
        self._destination(core['parameter_id'],{'GameParameter'})
        if ref in self.parameters and _json(self.parameters[ref])!=_json(core):
            raise ValueError('Created parameter definition changed during ordered validation')
        self.parameters[ref]=core
        return core

    def _parent(self,ref,entities):
        if ref.startswith('op:'):
            if self.created.get(ref,{}).get('entity') not in entities:
                raise ValueError('Created reference parent requires an exact prior correctly typed creation')
            return
        found=self.adapter.resolve(ref)
        if (type(found) is not dict or found.get('entity') not in entities or not found.get('id')
                or self.adapter.resolve(ref)!=found):
            raise ValueError('Created reference parent is missing, changed or has the wrong type')
        if ref in self.parents and _json(self.parents[ref])!=_json(found):
            raise ValueError('Created reference parent changed during ordered validation')
        self.parents[ref]=deepcopy(found)

    def observe(self,op):
        if op.type in {'create_event_folder','create_event','create_bank'}:
            entities={'BankFolder','MasterBankFolder'} if op.type=='create_bank' else {'EventFolder','MasterEventFolder'}
            self._parent(op.data['parent_folder'],entities)
        if op.type=='create_mixer_group':self._destination(op.data['output'],RULES['output'][1])
        if op.type in {'create_event_folder','create_event','create_bank','create_mixer_group','import_audio'}:
            ref='op:'+op.id
            if ref in self.created:raise ValueError('Duplicate symbolic reference creation')
            entity={'create_event_folder':'EventFolder','create_event':'Event','create_bank':'Bank',
                'create_mixer_group':'MixerGroup','import_audio':'AudioFile'}[op.type]
            self.created[ref]={'entity':entity,'event_ref':ref if entity=='Event' else None}
            if entity=='Event':self.properties[ref]={'name':deepcopy(op.data['name'])}
        if op.type in FMOD_MUTATING_OPERATION_TYPES and op.type not in PRESERVING:self.unknown.append(op.id)

    def handles(self,op):
        if op.type in {'add_single_instrument','attach_parameter_preset','create_group_track',
                       'create_timeline_track','add_timeline_event_instrument','add_command_sound',
                       'add_timeline_multi_instrument','add_timeline_programmer_sound','add_playlist_single_sound'}:
            return True
        if op.type=='route_event_output':
            return str(op.data.get('event','')).startswith('op:')
        if op.type=='add_parameter_single_instrument':
            return any(str(op.data.get(key,'')).startswith('op:') for key in ('track','parameter'))
        if op.type=='add_instrument_adsr':
            return str(op.data.get('instrument','')).startswith('op:')
        if op.type!='verify':return False
        if op.data.get('check') in {'property_equals','object_properties'}:
            return str(op.data.get('ref','')).startswith('op:')
        if self.membership.handles(op):return True
        if op.data.get('check')=='command_configuration':
            return str(op.data.get('ref','')).startswith('op:')
        reference=op.data.get('reference') if op.data.get('check')=='object_reference' else op.data.get('relationship')
        return (op.data.get('check') in {'object_reference','relationship_contains'} and reference in RULES
            and 'event' in op.data and any(str(op.data.get(key,'')).startswith('op:') for key in ('ref','event')))

    def _destination(self,ref,entities):
        # Only an already validated typed creation establishes a symbolic
        # destination. File/creation receipts and actual GUIDs remain runtime
        # obligations; this never creates a leaf or hash for a future object.
        if ref.startswith('op:'):
            if self.created.get(ref,{}).get('entity') not in entities:
                raise ValueError('Created reference destination requires an exact prior typed creation')
            return ref
        found=self.adapter.resolve(ref)
        if type(found) is not dict or found.get('entity') not in entities or not found.get('id'):
            raise ValueError('Created reference destination is missing or has the wrong type')
        node=self.adapter.inspect_reference_leaf(found['id'])
        if (type(node) is not dict or any(node.get(key)!=found.get(key) for key in ('id','entity'))
                or node.get('path')!=(found.get('path') or found['id'])
                or self.adapter.resolve(ref)!=found):
            raise ValueError('Created reference destination changed during observation')
        evidence={'identity':deepcopy(found),'node':deepcopy(node)}
        if ref in self.destinations and _json(self.destinations[ref])!=_json(evidence):
            raise ValueError('Created reference destination changed during ordered validation')
        if any(row['identity']['id']==found['id'] and _json(row)!=_json(evidence) for row in self.destinations.values()):
            raise ValueError('Created reference destination aliases disagree')
        self.destinations[ref]=evidence
        return found['id']

    def validate(self,op):
        if self.unknown:raise ValueError('Cannot prove created references after operations: '+', '.join(self.unknown))
        if op.type=='verify' and op.data.get('check') in {'property_equals','object_properties'}:
            self._verify_properties(op)
            return
        if op.type=='add_instrument_adsr':
            instrument=self.created.get(op.data['instrument'],{})
            if instrument.get('entity')!='SingleSound' or not instrument.get('event_ref'):
                raise ValueError('Created envelope requires an exact prior typed SingleSound in its owner Event')
            event=instrument['event_ref']
        elif op.type=='add_parameter_single_instrument':
            track=self.created.get(op.data['track'],{});page=self.created.get(op.data['parameter'],{})
            if (track.get('entity')!='GroupTrack' or page.get('entity')!='ParameterProxy'
                    or track.get('event_ref')!=page.get('event_ref')):
                raise ValueError('Parameter sound track/page require exact prior types and the same Event')
            event=track['event_ref']
        elif op.type=='add_playlist_single_sound':
            container=self.created.get(op.data['container'],{})
            if container.get('entity')!='MultiSound' or not container.get('event_ref'):
                raise ValueError('Playlist sound requires an exact prior typed MultiSound creation')
            event=container['event_ref']
        else:event=op.data['event']
        event=self._event(event)
        if self.membership.handles(op):
            source=op.data['ref']
            if op.data['relationship'] in {'groupTracks','parameters'}:source=self._event(source)
            self.membership.verify(op,event,source)
            return
        if op.type=='add_instrument_adsr':
            from batchweaponiser.fmod.fmod_scalars import ADSR_ENVELOPE_FIELDS,validate_scalar_value
            source='op:'+op.id;instrument=op.data['instrument']
            if source in self.created:raise ValueError('Duplicate symbolic envelope creation')
            required=set(ADSR_ENVELOPE_FIELDS)-{'hold_ms','decay_ms'}
            if (not required<=op.data.keys()
                    or ({'hold_ms','decay_ms'}&op.data.keys()) not in (set(),{'hold_ms','decay_ms'})):
                raise ValueError('Created envelope requires six explicit fields or the complete eight-field shape')
            values={prop:deepcopy(op.data[field]) for field,prop in ADSR_ENVELOPE_FIELDS.items() if field in op.data}
            for prop,value in values.items():validate_scalar_value(prop,value)
            self.created[source]={'entity':'ADSRModulator','event_ref':event}
            self.properties[source]=values
            self.properties.setdefault(instrument,{})['isCutoff']=False
            self.membership.record(instrument,'modulators',source,event)
            self.steps.append(dict(operation_id=op.id,kind='symbolic_envelope_assignment',source_ref=source,
                instrument_ref=instrument,event_ref=event,properties=deepcopy(values),isCutoff=False,
                runtime_verification_required=True,native_units_qualified=False,playback_semantics_verified=False))
            return
        if op.type=='add_command_sound':
            source='op:'+op.id
            if source in self.created:raise ValueError('Duplicate symbolic CommandSound creation')
            configuration={'command_type':op.data['command_type']}
            if 'command_target' in op.data:
                destination=self._destination(op.data['command_target'],{'Event','Snapshot','GameParameter'})
                if destination==event:raise ValueError('CommandSound cannot target its owner Event')
                configuration['target']=destination
            if 'target_value' in op.data:configuration['target_value']=op.data['target_value']
            self.created[source]={'entity':'CommandSound','event_ref':event}
            self.properties[source]={'name':deepcopy(op.data['name']), 'commandType':op.data['command_type']}
            if 'target_value' in op.data:self.properties[source]['targetValue']=deepcopy(op.data['target_value'])
            self.commands[source]=deepcopy(configuration)
            self.steps.append(dict(operation_id=op.id,kind='symbolic_command_assignment',source_ref=source,
                event_ref=event,configuration=deepcopy(configuration),runtime_verification_required=True))
            return
        if op.type=='verify' and op.data.get('check')=='command_configuration':
            source=op.data['ref'];configuration=self.commands.get(source,{})
            if self.created.get(source)!={'entity':'CommandSound','event_ref':event}:
                raise ValueError('Created command configuration requires the exact prior CommandSound and owner')
            if set(configuration)!={'target','command_type','target_value'}:
                raise ValueError('Created command configuration needs explicit target and value; factory defaults are not proof')
            expected=deepcopy(op.data['expected'])
            expected['target']=self._destination(expected['target'],{'Event','Snapshot','GameParameter'})
            from batchweaponiser.fmod.fmod_scalars import scalar_equal
            passed=all(scalar_equal(configuration[key],expected[key]) for key in configuration)
            self.steps.append(dict(operation_id=op.id,kind='symbolic_command_verification',source_ref=source,
                event_ref=event,configuration=deepcopy(configuration),expected=expected,passed=passed,
                runtime_verification_required=True,playback_semantics_verified=False))
            if not passed:raise ValueError('Created command configuration disagrees with preceding explicit arguments')
            return
        if op.type in {'create_group_track','create_timeline_track'}:
            source='op:'+op.id
            if source in self.created:raise ValueError('Duplicate symbolic track creation')
            self.created[source]={'entity':'GroupTrack','event_ref':event}
            # Track naming writes EventMixerGroup.name, not GroupTrack.name.
            # That implicit child has no independent symbolic operation ref.
            self.membership.record(event,'groupTracks',source,event)
            return
        if op.type=='add_timeline_multi_instrument':
            track=self.created.get(op.data['track'],{})
            if track!={'entity':'GroupTrack','event_ref':event}:
                raise ValueError('MultiSound requires an exact prior track in the same Event')
            source='op:'+op.id
            if source in self.created:raise ValueError('Duplicate symbolic MultiSound creation')
            self.created[source]={'entity':'MultiSound','event_ref':event}
            self.properties[source]={'start':op.data['start_seconds'],'length':op.data['length_seconds']}
            self.membership.record(op.data['track'],'modules',source,event)
            return
        if op.type=='add_timeline_programmer_sound':
            track=self.created.get(op.data['track'],{})
            if track!={'entity':'GroupTrack','event_ref':event}:
                raise ValueError('ProgrammerSound requires an exact prior track in the same Event')
            source='op:'+op.id
            if source in self.created:raise ValueError('Duplicate symbolic ProgrammerSound creation')
            self.created[source]={'entity':'ProgrammerSound','event_ref':event}
            self.properties[source]={'start':op.data['start_seconds'],'length':op.data['length_seconds']}
            self.membership.record(op.data['track'],'modules',source,event)
            return
        if op.type=='add_timeline_event_instrument':
            track=self.created.get(op.data['track'],{})
            if track!={'entity':'GroupTrack','event_ref':event}:
                raise ValueError('EventSound requires an exact prior track in the same owner Event')
            destination=self._destination(op.data['target_event'],RULES['event'][1])
            if destination==event:
                raise ValueError('EventSound cannot reference its own owner Event')
            source='op:'+op.id
            if source in self.created:raise ValueError('Duplicate symbolic EventSound creation')
            self.created[source]={'entity':'EventSound','event_ref':event}
            self.properties[source]={'name':deepcopy(op.data['name']),
                'start':op.data['start_seconds'],'length':op.data['length_seconds']}
            self.membership.record(op.data['track'],'modules',source,event)
            self.links[(source,'event')]=destination
            self.steps.append(dict(operation_id=op.id,kind='symbolic_reference_assignment',
                source_ref=source,event_ref=event,reference='event',destination_id=destination))
            return
        if op.type=='attach_parameter_preset':
            definition=self._parameter(op.data['parameter']);source='op:'+op.id
            if source in self.created:raise ValueError('Duplicate symbolic parameter page creation')
            self.created[source]={'entity':'ParameterProxy','event_ref':event}
            self.membership.record(event,'parameters',source,event)
            self.page_parameters[source]=op.data['parameter']
            self.links[(source,'preset')]=definition['parameter_id']
            self.steps.append(dict(operation_id=op.id,kind='symbolic_reference_assignment',source_ref=source,
                event_ref=event,reference='preset',destination_id=definition['parameter_id']))
            return
        if op.type in {'add_single_instrument','add_parameter_single_instrument','add_playlist_single_sound','route_event_output'}:
            reference='output' if op.type=='route_event_output' else 'audioFile'
            if op.type=='add_parameter_single_instrument':
                definition=self._parameter(self.page_parameters[op.data['parameter']]);slot=op.data['parameter_value']
                if (type(slot) is not int or not definition['minimum']<=slot<=definition['maximum']
                        or definition['parameter_type']=='UserEnumeration' and not 0<=slot<len(definition['enumeration_labels'])):
                    raise ValueError('Parameter sound slot is outside the complete definition range/labels')
            destination=self._destination(op.data['audio_file' if reference=='audioFile' else 'bus'],RULES[reference][1])
            source='op:'+op.id if reference=='audioFile' else event
            if reference=='audioFile':
                if source in self.created:raise ValueError('Duplicate symbolic instrument creation')
                self.created[source]={'entity':'SingleSound','event_ref':event}
                if op.type=='add_playlist_single_sound':
                    self.properties[source]={'name':deepcopy(op.data['name'])}
                    self.membership.record(op.data['container'],'sounds',source,event)
                elif op.type=='add_parameter_single_instrument':
                    self.properties[source]={'start':op.data['parameter_value'],'length':1}
                    if 'transition' in op.data:
                        self.properties[source]['isCutoff']=op.data['transition']=='cut'
                    self.membership.record(op.data['track'],'modules',source,event)
                    self.membership.record(op.data['parameter'],'modules',source,event)
                else:
                    self.properties[source]={'length':op.data['length_seconds']}
                    if 'start_seconds' in op.data:self.properties[source]['start']=op.data['start_seconds']
            self.links[(source,reference)]=destination
            self.steps.append(dict(operation_id=op.id,kind='symbolic_reference_assignment',
                source_ref=source,event_ref=event,reference=reference,destination_id=destination))
            return
        reference=op.data.get('reference') if op.data['check']=='object_reference' else op.data['relationship']
        source=op.data['ref']
        if self.created.get(source)!={'entity':RULES[reference][0],'event_ref':event}:
            raise ValueError('Created reference source type or exact owner Event does not match')
        destination=self._destination(op.data['expected'],RULES[reference][1])
        passed=self.links.get((source,reference))==destination
        self.steps.append(dict(operation_id=op.id,kind='symbolic_reference_verification',source_ref=source,
            event_ref=event,reference=reference,destination_id=destination,passed=passed,runtime_verification_required=True))
        if not passed:raise ValueError('Created reference is not established by preceding explicit operations')

    def _verify_properties(self,op):
        """Only fixed preceding authoring values, never native default fields."""
        source=op.data['ref'];row=self.created.get(source,{})
        if not row.get('event_ref'):
            raise ValueError('Created property proof requires an exact prior Event-owned creation')
        event=self._event(op.data.get('event',row['event_ref']))
        if row['event_ref']!=event:
            raise ValueError('Created property proof owner Event does not match')
        expected=({op.data['property']:deepcopy(op.data['expected'])}
            if op.data['check']=='property_equals' else deepcopy(op.data['expected']))
        observed=self.properties.get(source,{})
        unknown=sorted(set(expected)-set(observed))
        if unknown:
            raise ValueError('Created properties lack preceding explicit assignments: '+', '.join(unknown))
        from batchweaponiser.fmod.fmod_scalars import scalar_equal
        passed=all(scalar_equal(observed[key],value) for key,value in expected.items())
        self.steps.append(dict(operation_id=op.id,kind='symbolic_property_verification',source_ref=source,
            event_ref=event,entity=row['entity'],expected=expected,
            observed={key:deepcopy(observed[key]) for key in expected},passed=passed,
            runtime_verification_required=True,native_defaults_assumed=False))
        if not passed:
            raise ValueError('Created property verification disagrees with preceding explicit assignments')

    def report(self):
        for ref in list(self.events):self._event(ref)
        for ref in list(self.parameters):self._parameter(ref)
        for ref,row in list(self.parents.items()):self._parent(ref,{row['entity']})
        for ref,row in list(self.destinations.items()):self._destination(ref,{row['identity']['entity']})
        return dict(schema=1,execution_performed=False,predicted_runtime_guids=False,runtime_verification_required=True,
            steps=deepcopy(self.steps),destination_baselines=deepcopy(self.destinations),
            parent_baselines=deepcopy(self.parents),parameter_baselines=deepcopy(self.parameters),
            existing_event_baselines=deepcopy(self.events),
            explicit_created_properties=deepcopy(self.properties),
            membership=self.membership.report(),
            unprojected_operations=list(self.unknown))
