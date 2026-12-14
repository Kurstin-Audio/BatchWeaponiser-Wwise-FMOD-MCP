"""Private parameter execution/preservation composition, not public admission.

Only an original already-consumed permission is accepted; the ACK transport is
constructed with the coordinator's immutable-preimage guard. No existing
transport can be adopted. This does not mint tokens, connect to Studio, authorize
unknown XML fields, delete objects, save/build or release the project lease.
"""
import hashlib
import json
from pathlib import Path

from batchweaponiser.fmod.fmod_parameter_creation_permission import ParameterCreationPermissionGuard
from batchweaponiser.fmod.fmod_parameter_ack_transport import ParameterAckTransport
from batchweaponiser.fmod.fmod_parameter_definition_delta import _clone
from batchweaponiser.fmod.fmod_parameter_definition_runtime import read_parameter_definition_result
from batchweaponiser.fmod.fmod_parameter_object_reader import capture_parameter_objects
from batchweaponiser.fmod.fmod_parameter_state import capture_parameter_state,verify_parameter_state_delta
from batchweaponiser.fmod.fmod_metadata_object_reader import (capture_metadata_objects,verify_persistent_parameter_delta,
    verify_persistent_parameter_restoration)
from batchweaponiser.fmod.fmod_parameter_recovery_metadata import settle_parameter_metadata_restoration
from batchweaponiser.fmod.fmod_parameter_metadata_semantics import verify_parameter_metadata_semantics
from batchweaponiser.fmod.fmod_metadata_semantics import compare_metadata_content
from batchweaponiser.fmod.fmod_parameter_metadata import (capture_parameter_metadata_layers,
    encode_parameter_metadata_layers,settle_parameter_metadata_preservation,_settlement_input_state)
from batchweaponiser.fmod.fmod_complete_report import write_complete_report,read_complete_report
from batchweaponiser.fmod.fmod_state import fingerprint_tree
from batchweaponiser.fmod.fmod_source_sync_backup import _encode



def _require_unqualified_catalog_proof(proof, *, restored=False):
    """Accept only a covered catalog proof that grants no extra authority."""
    required_false = ('consumer_instances_verified', 'object_census_complete',
        'authoring_authorized', 'native_qualified', 'release_authorized')
    if restored:
        required_false += ('rollback_authorized',)
    if (type(proof) is not dict or proof.get('property_data_types_bound') is not True
            or proof.get('descriptor_binding_complete') is not True
            or proof.get('write_hash') is not None
            or any(proof.get(key) is not False for key in required_false)
            or (not restored and proof.get('persistent_sdk_delta_verified') is not True)
            or (restored and proof.get('covered_sdk_restored') is not True)):
        raise ValueError('Catalog consumer scope is not an unqualified covered comparison')
    return proof


def _summary(value):
    # Same complete preview fingerprint payload as the existing Apply prefix.
    payload=dict(exists=value.get('exists'),policy=value.get('policy'),
        files=value.get('files') or {},directories=value.get('directories') or [],
        symlinks=value.get('symlinks') or {},special_entries=value.get('special_entries') or [])
    raw=json.dumps(payload,ensure_ascii=True,sort_keys=True,separators=(',',':')).encode('utf-8')
    return dict(root=value.get('root'),policy=value.get('policy'),
        count=len(value.get('files') or {}),directory_count=len(value.get('directories') or []),
        digest=hashlib.sha256(raw).hexdigest())


class ParameterCreationCoordinator:
    def __init__(self,permission,opening,*,dispatch,live_guard,recovery_scope_guard=None):
        if (type(permission) is not ParameterCreationPermissionGuard or permission.failed
                or not callable(dispatch) or not callable(live_guard)):
            raise ValueError('Original consumed parameter permission and fixed host callbacks required')
        contract=permission.execution['parameter_creation_execution']['contract']
        self.permission=permission;self.dispatch=dispatch;self.live_guard=live_guard
        self.contract=_clone(contract)
        self._host=(permission,dispatch,live_guard,_encode(contract))
        self._before_binding=None;self._before_receipt=None
        self.attempted=False;self.failed=False;self.raw_errors=[];self.persistence_error=None
        self.before=None;self.settlement=None;self.report_receipt=None;self.publications=[]
        self.physical_attempted=False;self._component_bytes=None;self._component_receipt=None
        self.owned_recovery_attempted=False;self._physical_after=None;self._physical_bytes=None;self._physical_receipt=None
        self._recovery_preimage=None;self._catalog=None
        transport=ParameterAckTransport(contract,opening,permission.directory,dispatch=dispatch,
            guard=self._transport_guard,permission=permission,recovery_scope_guard=recovery_scope_guard)
        self.transport=transport;self.directory=transport.directory
        self._original=(permission,transport,_encode(contract),transport.execute,transport._guard,self.directory)
        self.report=dict(schema=1,kind='private_parameter_creation_components',phase='prepared',
            components_completed=False,writes_may_have_applied=False,state_uncertain=True,
            before_receipt=None,result_receipt=None,settlement_receipt=None,errors=[],
            authoring_authorized=False,release_authorized=False,native_qualified=False,
            public_execution_qualified=False,rollback_authorized=False,
            pending_gates=['new_object_xml_semantics','complete_physical_sdk_causality',
                'owned_recovery','native_public_deployment'])

    def _transport_guard(self):
        # Invoked by the original transport on EVERY checkpoint, including
        # immediately before a write. Do not recurse through transport._guard.
        permission,dispatch,live_guard,contract=self._host
        def unchanged():
            if (self.failed or self.permission is not permission or self.dispatch is not dispatch
                    or self.live_guard is not live_guard or _encode(self.contract)!=contract
                    or _encode(permission.execution['parameter_creation_execution']['contract'])!=contract
                    or self._before_binding is not None and
                        _encode(encode_parameter_metadata_layers(self.before))!=self._before_binding):
                raise ValueError('Original parameter host/preimage binding changed')
            if self._before_binding is not None and (self._before_receipt is None
                    or read_complete_report(self._before_receipt)!=self._before_binding):
                raise ValueError('Original durable parameter preimage changed')
            if self._recovery_preimage is not None:
                content,receipt=self._recovery_preimage
                if (self._physical_after is None or _encode(encode_parameter_metadata_layers(self._physical_after))!=content
                        or read_complete_report(receipt)!=content):
                    raise ValueError('Original physical recovery preimage changed')
        unchanged();permission.check_persisted()
        if live_guard() is not True:raise ValueError('Original parameter live identity/dirty guard refused')
        unchanged();permission.check_persisted();return True

    def _assert_original(self):
        permission,transport,contract,execute,guard,directory=self._original
        if (self.failed or self.permission is not permission or self.transport is not transport
                or transport.permission is not permission or transport.execute!=execute or transport._guard!=guard
                or self.directory!=directory or transport.directory!=directory
                or _encode(self.contract)!=contract
                or _encode(permission.execution['parameter_creation_execution']['contract'])!=contract):
            raise ValueError('Original parameter coordinator component/contract changed')

    def _guard(self):
        self._assert_original();self.permission();self.transport._guard();self._assert_original();return True

    def _metadata_guard(self):
        # Metadata is not an RPC request. Keep the complete permission/source,
        # live host, component identities and durable-preimage checks, without
        # rebuilding a new RPC opening for each filesystem observation. The
        # original RPC guard remains unchanged on every RPC/write checkpoint.
        self._assert_original();self.permission();self._transport_guard();self._assert_original();return True

    def _persist(self,directory,name,value):
        receipt=write_complete_report(directory/name,value)
        # Publication can succeed and its independent readback then fail.
        # Retain that receipt before reading, rather than losing its location.
        self.publications.append(dict(name=name,receipt=_clone(receipt)))
        if read_complete_report(receipt)!=_encode(value):
            raise ValueError('Complete parameter coordinator report readback differs')
        return receipt

    def _preview(self):
        self._guard()
        root=Path(self.contract['baseline']['project_identity']['project_path']).parent/'Metadata'
        observed=fingerprint_tree(root,deep=True,patterns=('**/*',))
        expected=self.permission.execution['metadata_before']
        if _encode(_summary(observed))!=_encode(expected):
            raise ValueError('Parameter Metadata differs from consumed preview')
        self._guard();return observed

    def _persistent_sdk(self,adapter,layers,label):
        # The low-level reader accepts snapshot DATA; only this original host
        # supplies real native file fences. Do not infer freshness from a flag.
        expected=_settlement_input_state({key:layers[key] for key in (
            'saved','pending','merged','saved_directories','pending_directories',
            'project_identity','project_file_observation')})
        for edge in ('entry','exit'):
            self._guard()
            current=capture_parameter_metadata_layers(self.contract,guard=self._metadata_guard)
            self._persist(self.directory,'coordinator-persistent-'+label+'-'+edge+'.json',
                encode_parameter_metadata_layers(current))
            if _settlement_input_state({key:current[key] for key in (
                    'saved','pending','merged','saved_directories','pending_directories',
                    'project_identity','project_file_observation')})!=expected:
                error=ValueError('Metadata changed around persistent SDK '+label+' '+edge)
                error.details=dict(metadata_diff=compare_metadata_content(layers['merged'],current['merged']))
                raise error
            if edge=='entry':
                capture=capture_metadata_objects(adapter,self.contract,layers,guard=self._guard)
                pending='persistent_sdk_'+label+'_pending_capture'
                self.report[pending]=capture
                self.report['persistent_sdk_'+label+'_data_receipt']=self._persist(self.directory,
                    'coordinator-persistent-'+label+'-sdk.json',capture)
                self.report.pop(pending)
        self._guard()
        return dict(capture=capture,metadata_cas_verified=True,authoring_authorized=False,rollback_authorized=False)

    def _publish_terminal(self,directory,name,primary):
        self.report['writes_may_have_applied']=(self.report['writes_may_have_applied']
            or self.transport.writes_may_have_applied)
        self.report['state_uncertain']=True
        try:
            if primary is not None and self._before_binding is not None:
                try:
                    if self._before_receipt is None or read_complete_report(self._before_receipt)!=self._before_binding:
                        raise ValueError('Original preimage unavailable')
                except BaseException:
                    # Tool-state evidence only; never inverse-write a project.
                    try:
                        self.report['before_recovery_receipt']=self._persist(directory,
                            'coordinator-before-recovery.json',json.loads(self._before_binding))
                    except BaseException as recovery_error:
                        self.persistence_error=recovery_error;self.raw_errors.append(recovery_error)
                        self.report['before_recovery_error']=dict(type=type(recovery_error).__name__,
                            message=str(recovery_error),preimage_recovery_complete=False)
            self.report['transport_failure_receipt']=self.transport.failure_receipt
            self.report['publications']=_clone(self.publications)
            self.report_receipt=self._persist(directory,name,self.report)
        except BaseException as error:
            self.persistence_error=error;self.raw_errors.append(error)
            if primary is None:
                self.failed=True;error.parameter_creation_coordinator=self;raise

    def execute(self,*,state_adapter=None,persistent_scope=False,catalog=None):
        if self.attempted is not False:
            raise ValueError('Parameter coordinator is single use; replay forbidden')
        self.attempted=True;primary=None;directory=self._original[-1]
        try:
            self.report['phase']='execution_inputs'
            if type(persistent_scope) is not bool or persistent_scope and state_adapter is None:
                raise ValueError('Persistent object scope requires the original state adapter')
            if persistent_scope and catalog is None:
                raise ValueError('Persistent object scope requires exact parsed SDK catalog descriptors')
            if persistent_scope:
                self._catalog=catalog
            self.report['phase']='metadata_preflight'
            fingerprint=self._preview()
            self.before=capture_parameter_metadata_layers(self.contract,guard=self._metadata_guard)
            if self.before['pending']:
                raise ValueError('Clean parameter Metadata baseline required')
            files=fingerprint['files'];saved=self.before['saved']
            if (set(files)!=set(saved) or any(len(raw)!=files[name]['size']
                    or hashlib.sha256(raw).hexdigest()!=files[name]['sha256'] for name,raw in saved.items())):
                raise ValueError('Parameter capture differs from preview bytes')
            self._before_binding=_encode(encode_parameter_metadata_layers(self.before))
            self.report['phase']='persist_before'
            self.report['before_receipt']=self._persist(directory,'coordinator-before.json',
                encode_parameter_metadata_layers(self.before))
            self._before_receipt=_clone(self.report['before_receipt'])
            sdk_before=None
            persistent_before=None
            if state_adapter is not None:
                self.report['phase']='parameter_state_before'
                sdk_before=capture_parameter_state(state_adapter,self.contract,guard=self._guard)
                self.report['parameter_state_before_receipt']=self._persist(directory,
                    'coordinator-parameter-state-before.json',sdk_before)
                if persistent_scope:
                    self.report['phase']='persistent_sdk_before'
                    persistent_before=self._persistent_sdk(state_adapter,self.before,'before')
                    self.report['persistent_sdk_before_receipt']=self._persist(directory,
                        'coordinator-persistent-before.json',persistent_before)
            self._preview()
            if read_complete_report(self.report['before_receipt'])!=_encode(encode_parameter_metadata_layers(self.before)):
                raise ValueError('Parameter preimage changed before dispatch')
            self._guard();self.report['phase']='execute'
            result=self.transport.execute()
            self.report['writes_may_have_applied']=self.transport.writes_may_have_applied
            self.report['result_receipt']=result['receipt']
            restored=read_parameter_definition_result(result['receipt'],self.contract)
            if _encode(restored['result'])!=_encode(result['result']):
                raise ValueError('Original durable parameter result differs')
            self._guard();self.report['phase']='metadata_settlement'
            self.settlement=settle_parameter_metadata_preservation(self.contract,self.before,
                restored['result']['created'],guard=self._metadata_guard)
            self.report['settlement_receipt']=self._persist(directory,'coordinator-settlement.json',
                dict(after=encode_parameter_metadata_layers(self.settlement['after']),
                    comparison=self.settlement['comparison'],evidence=self.settlement['evidence']))
            self._guard()
            if state_adapter is not None:
                self.report['phase']='parameter_state_after'
                sdk_after=capture_parameter_state(state_adapter,self.contract,guard=self._guard)
                self.report['parameter_state_after_receipt']=self._persist(directory,
                    'coordinator-parameter-state-after.json',sdk_after)
                self.report['phase']='parameter_state_delta'
                comparison=verify_parameter_state_delta(self.contract,
                    sdk_before['evidence']['read_reports'][-1],sdk_after['evidence']['read_reports'][-1],
                    restored['result']['created'])
                self.report['parameter_state_delta_receipt']=self._persist(directory,
                    'coordinator-parameter-state-delta.json',comparison)
                self.report['parameter_class_delta_verified']=True
                self._guard()
                if persistent_scope:
                    self.report['phase']='persistent_sdk_after'
                    persistent_after=self._persistent_sdk(state_adapter,self.settlement['after'],'after')
                    self.report['persistent_sdk_after_receipt']=self._persist(directory,
                        'coordinator-persistent-after.json',persistent_after)
                    self.report['phase']='persistent_sdk_delta'
                    persistent_delta=verify_persistent_parameter_delta(self.contract,self.before,self.settlement['after'],
                        persistent_before['capture'],persistent_after['capture'],
                        sdk_before['evidence']['read_reports'][-1],sdk_after['evidence']['read_reports'][-1],restored['result']['created'])
                    self.report['persistent_sdk_delta_receipt']=self._persist(directory,
                        'coordinator-persistent-delta.json',persistent_delta)
                    self.report['persistent_sdk_delta_verified']=True
                    self.report['phase']='catalog_persistent_scope'
                    from batchweaponiser.fmod.fmod_sdk_catalog_consumer_scope import prove_persistent_consumer_scope
                    catalog_proof=prove_persistent_consumer_scope(self.contract,self.before,self.settlement['after'],
                        persistent_before['capture'],persistent_after['capture'],
                        sdk_before['evidence']['read_reports'][-1],sdk_after['evidence']['read_reports'][-1],
                        restored['result']['created'],self._catalog)
                    self.report['catalog_persistent_scope_receipt']=self._persist(directory,
                        'coordinator-catalog-persistent-scope.json',catalog_proof)
                    _require_unqualified_catalog_proof(catalog_proof)
                    self.report['property_data_types_bound']=True
                    self.report['descriptor_binding_complete']=True
                    self._guard()
            # The component checker deliberately does not qualify new fields,
            # causal ownership or release. Preserve those remaining gates.
            self.report.update(phase='components_completed',components_completed=True)
        except BaseException as error:
            primary=error;self.failed=True;self.raw_errors.append(error)
            self.report['errors'].append(dict(phase=self.report['phase'],type=type(error).__name__,
                message=str(error),details=getattr(error,'details',None)))
            error.parameter_creation_coordinator=self
            raise
        finally:
            self._publish_terminal(directory,'coordinator-report.json',primary)
        self._component_bytes=_encode(self.report);self._component_receipt=_clone(self.report_receipt)
        return dict(report=_clone(self.report),receipt=_clone(self.report_receipt))

    def verify_physical(self,adapter):
        """One readonly post-create stage; all native/release gates stay closed."""
        if (self.physical_attempted is not False or self.failed or self._component_bytes is None
                or self.report.get('components_completed') is not True):
            raise ValueError('Original completed parameter components required; physical stage cannot replay')
        self.physical_attempted=True;primary=None;directory=self._original[-1]
        try:
            self._guard()
            if (_encode(self.report)!=self._component_bytes
                    or read_complete_report(self._component_receipt)!=self._component_bytes):
                raise ValueError('Original parameter component completion changed')
            self.report['creation_components_receipt']=_clone(self._component_receipt)
            restored=read_parameter_definition_result(self.report['result_receipt'],self.contract)
            if _encode(restored['result'])!=_encode(self.transport.result):
                raise ValueError('Original parameter SDK result changed before physical stage')
            created=restored['result']['created']
            self.report['phase']='physical_sdk_before'
            first=capture_parameter_objects(adapter,self.contract,created,guard=self._metadata_guard)
            self.report['sdk_before_receipt']=self._persist(directory,'coordinator-sdk-before.json',first)
            self.report['phase']='physical_metadata'
            settled=settle_parameter_metadata_preservation(self.contract,self.before,created,guard=self._metadata_guard)
            self.report['physical_metadata_receipt']=self._persist(directory,'coordinator-physical-metadata.json',
                dict(after=encode_parameter_metadata_layers(settled['after']),comparison=settled['comparison'],evidence=settled['evidence']))
            self.report['phase']='physical_sdk_after'
            last=capture_parameter_objects(adapter,self.contract,created,guard=self._metadata_guard)
            self.report['sdk_after_receipt']=self._persist(directory,'coordinator-sdk-after.json',last)
            self.report['phase']='physical_metadata_terminal'
            terminal=capture_parameter_metadata_layers(self.contract,guard=self._metadata_guard)
            self.report['physical_terminal_receipt']=self._persist(directory,'coordinator-physical-terminal.json',
                encode_parameter_metadata_layers(terminal))
            self.report['physical_metadata_diff']=compare_metadata_content(self.before['saved'],terminal['merged'])
            for key in ('saved','pending','saved_directories','pending_directories','project_identity','project_file_observation'):
                if terminal[key]!=settled['after'][key]:
                    raise ValueError('Parameter Metadata changed after final fixed SDK read: '+key)
            self.report['phase']='physical_sdk_compare'
            def signature(capture):
                report=capture['evidence']['read_reports'][-1]
                return _encode(dict(objects=capture['objects'],documents=report['passes'][-1]['documents'],
                    identity=report['identities'][0],reader_sha256=capture['reader_sha256']))
            if signature(first)!=signature(last):raise ValueError('Parameter SDK objects/defaults changed across physical Metadata settlement')
            self.report['phase']='physical_compare'
            comparison=verify_parameter_metadata_semantics(self.contract,self.before,settled['after'],created,last['objects'])
            self._guard()
            self.report['physical_comparison_receipt']=self._persist(directory,'coordinator-physical-comparison.json',comparison)
            self.report.update(phase='physical_data_components_completed',physical_data_components_completed=True)
            # A model or unaudited host cannot qualify actual SDK causality,
            # serializer semantics, owned recovery or public authoring.
        except BaseException as error:
            primary=error;self.failed=True;self.raw_errors.append(error)
            self.report['errors'].append(dict(phase=self.report['phase'],type=type(error).__name__,
                message=str(error),details=getattr(error,'details',None)))
            error.parameter_creation_coordinator=self
            raise
        finally:self._publish_terminal(directory,'coordinator-physical-report.json',primary)
        self._physical_after=terminal;self._physical_bytes=_encode(self.report);self._physical_receipt=_clone(self.report_receipt)
        return dict(report=_clone(self.report),receipt=_clone(self.report_receipt))

    def recover_owned_pair(self,adapter,catalog=None):
        """Original session recovery plus independently verified covered data.

        The original transport still requires its PREVIEW-bound independent
        full scope host. These four-class/Metadata checks never replace it.
        This method does not Save/Build, inverse-write XML or release the lease.
        """
        if self.owned_recovery_attempted:raise ValueError('Original coordinator recovery is single use; replay forbidden')
        self.owned_recovery_attempted=True;primary=None;directory=self._original[-1]
        try:
            previous_report=_encode(self.report)
            self.report['phase']='recovery_preflight'
            self._guard()
            if (self._physical_after is None or self._physical_bytes is None or self._physical_receipt is None
                    or read_complete_report(self._physical_receipt)!=self._physical_bytes
                    or self.report.get('physical_data_components_completed') is not True
                    or self.report.get('persistent_sdk_delta_verified') is not True
                    or self.report.get('parameter_class_delta_verified') is not True
                    or self.permission.execution['parameter_creation_execution'].get('owned_recovery') is not True):
                raise ValueError('Original physical/persistent creation and preview-bound recovery required')
            # Set phase only AFTER validating the exact completion report.
            original_report=json.loads(self._physical_bytes);original_report['phase']='recovery_preflight'
            if previous_report!=self._physical_bytes or _encode(self.report)!=_encode(original_report):
                raise ValueError('Original physical completion changed before recovery')
            self.report['recovery_creation_receipt']=_clone(self._physical_receipt)
            if read_complete_report(self.report['physical_terminal_receipt'])!=_encode(encode_parameter_metadata_layers(self._physical_after)):
                raise ValueError('Original physical Metadata preimage changed')
            self._recovery_preimage=(_encode(encode_parameter_metadata_layers(self._physical_after)),
                _clone(self.report['physical_terminal_receipt']))
            before_state=json.loads(read_complete_report(self.report['parameter_state_before_receipt']))
            after_state=json.loads(read_complete_report(self.report['parameter_state_after_receipt']))
            persistent_before=json.loads(read_complete_report(self.report['persistent_sdk_before_receipt']))
            created=read_parameter_definition_result(self.report['result_receipt'],self.contract)['result']['created']
            self.report['phase']='recovery_state_preflight'
            current_state=capture_parameter_state(adapter,self.contract,guard=self._guard)
            self.report['recovery_state_preflight_receipt']=self._recovery_persist('coordinator-recovery-state-preflight.json',current_state)
            for key in ('objects',):
                if _encode(current_state[key])!=_encode(after_state[key]):raise ValueError('Covered SDK state changed before recovery')
            self.report['phase']='recovery_persistent_preflight'
            current_persistent=self._persistent_sdk(adapter,self._physical_after,'recovery-preflight')
            preflight=verify_persistent_parameter_delta(self.contract,self.before,self._physical_after,persistent_before['capture'],
                current_persistent['capture'],before_state['evidence']['read_reports'][-1],
                current_state['evidence']['read_reports'][-1],created)
            self.report['recovery_preflight_receipt']=self._recovery_persist('coordinator-recovery-preflight.json',preflight)
            self.report['phase']='catalog_recovery_preflight'
            bound_catalog=catalog if catalog is not None else getattr(self,'_catalog',None)
            if bound_catalog is None:
                raise ValueError('Covered recovery requires exact parsed SDK catalog descriptors')
            if (catalog is not None and getattr(self,'_catalog',None) is not None
                    and _encode(catalog)!=_encode(self._catalog)):
                raise ValueError('Recovery catalog differs from the bound persistent catalog')
            from batchweaponiser.fmod.fmod_sdk_catalog_consumer_scope import prove_persistent_consumer_scope
            catalog_preflight=prove_persistent_consumer_scope(self.contract,self.before,self._physical_after,
                persistent_before['capture'],current_persistent['capture'],
                before_state['evidence']['read_reports'][-1],current_state['evidence']['read_reports'][-1],
                created,bound_catalog)
            self.report['catalog_recovery_preflight_receipt']=self._recovery_persist(
                'coordinator-catalog-recovery-preflight.json',catalog_preflight)
            _require_unqualified_catalog_proof(catalog_preflight)
            self._guard();self.report['phase']='owned_session_recovery'
            recovered=self.transport.recover_owned_pair()
            self.report['owned_recovery_receipt']=_clone(recovered['receipt'])
            if read_complete_report(recovered['receipt'])!=_encode(recovered['result']):raise ValueError('Original recovery result changed')
            self.report['phase']='recovery_metadata_settlement'
            settled=settle_parameter_metadata_restoration(self.contract,self.before,self._physical_after,created,guard=self._metadata_guard)
            self.report['recovery_metadata_receipt']=self._recovery_persist('coordinator-recovery-metadata.json',
                dict(after=encode_parameter_metadata_layers(settled['after']),comparison=settled['comparison'],evidence=settled['evidence']))
            self.report['phase']='recovery_state_after'
            state=capture_parameter_state(adapter,self.contract,guard=self._guard)
            self.report['recovery_state_after_receipt']=self._recovery_persist('coordinator-recovery-state-after.json',state)
            self.report['phase']='recovery_persistent_after'
            persistent=self._persistent_sdk(adapter,settled['after'],'recovery-after')
            proof=verify_persistent_parameter_restoration(self.contract,self.before,settled['after'],persistent_before['capture'],
                persistent['capture'],before_state['evidence']['read_reports'][-1],state['evidence']['read_reports'][-1],created)
            self.report['covered_recovery_receipt']=self._recovery_persist('coordinator-covered-recovery.json',proof)
            self.report['phase']='catalog_restored_scope'
            bound_catalog=catalog if catalog is not None else getattr(self,'_catalog',None)
            if bound_catalog is None:
                raise ValueError('Covered recovery requires exact parsed SDK catalog descriptors')
            if (catalog is not None and getattr(self,'_catalog',None) is not None
                    and _encode(catalog)!=_encode(self._catalog)):
                raise ValueError('Recovery catalog differs from the bound persistent catalog')
            from batchweaponiser.fmod.fmod_sdk_catalog_consumer_scope import prove_restored_consumer_scope
            catalog_restored=prove_restored_consumer_scope(self.contract,self.before,settled['after'],
                persistent_before['capture'],persistent['capture'],
                before_state['evidence']['read_reports'][-1],state['evidence']['read_reports'][-1],
                created,bound_catalog)
            self.report['catalog_restored_scope_receipt']=self._recovery_persist(
                'coordinator-catalog-restored-scope.json',catalog_restored)
            _require_unqualified_catalog_proof(catalog_restored,restored=True)
            self.report['property_data_types_bound']=True
            self.report['descriptor_binding_complete']=True
            self._guard()
            self.report['phase']='recovery_state_terminal'
            terminal_state=capture_parameter_state(adapter,self.contract,guard=self._guard)
            self.report['recovery_state_terminal_receipt']=self._recovery_persist('coordinator-recovery-state-terminal.json',terminal_state)
            if _encode(terminal_state['objects'])!=_encode(state['objects']):raise ValueError('Covered SDK state changed after persistent readback')
            self.report['phase']='recovery_terminal_metadata'
            terminal=capture_parameter_metadata_layers(self.contract,guard=self._metadata_guard)
            self.report['recovery_terminal_metadata_receipt']=self._recovery_persist('coordinator-recovery-terminal-metadata.json',
                encode_parameter_metadata_layers(terminal))
            from batchweaponiser.fmod.fmod_parameter_recovery_metadata import verify_parameter_metadata_restoration
            verify_parameter_metadata_restoration(self.contract,self.before,terminal,created)
            self._guard();self.report.update(phase='covered_recovery_components_completed',covered_recovery_components_completed=True,
                metadata_content_restored=True,whole_sdk_recovery_qualified=False)
        except BaseException as error:
            primary=error;self.failed=True;self.raw_errors.append(error)
            self.report['errors'].append(dict(phase=self.report['phase'],type=type(error).__name__,message=str(error),details=getattr(error,'details',None)))
            self.report['owned_recovery_failure_receipt']=self.transport.recovery_failure_receipt
            error.parameter_creation_coordinator=self;raise
        finally:self._publish_terminal(directory,'coordinator-owned-recovery-report.json',primary)
        return dict(report=_clone(self.report),receipt=_clone(self.report_receipt))

    def _recovery_persist(self,name,value):
        # Retain the complete detached DATA before publication so a publisher
        # exception cannot erase the SDK/Metadata result that was just read.
        self.report['recovery_pending_capture']=dict(name=name,value=_clone(value))
        receipt=self._persist(self._original[-1],name,value)
        self.report.pop('recovery_pending_capture')
        return receipt
