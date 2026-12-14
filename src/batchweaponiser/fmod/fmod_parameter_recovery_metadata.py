"""Exact restoration DATA and unchanged three-sample policy, never inverse IO.

Only the original SDK session may remove its own pair. This reader does not
delete XML, save, authorize cleanup or bless an unknown serializer transition.
"""
import math
import time

from batchweaponiser.fmod.fmod_parameter_definition_runtime import prepare_parameter_definition_runtime
from batchweaponiser.fmod.fmod_parameter_definition_delta import _clone
from batchweaponiser.fmod.fmod_parameter_namespace_reader import parameter_namespace_source
from batchweaponiser.fmod.fmod_parameter_definition_contract import _guid
from batchweaponiser.fmod.fmod_parameter_metadata import (capture_parameter_metadata_layers,encode_parameter_metadata_layers,
    parameter_metadata_settlement_policy,_settlement_input_state,_workspace,_directories)
from batchweaponiser.fmod.fmod_metadata_semantics import compare_metadata_content
from batchweaponiser.fmod.fmod_source_sync_backup import _encode


LAYER_KEYS=('saved','pending','merged','saved_directories','pending_directories','project_identity','project_file_observation')


class ParameterRecoveryMetadataError(ValueError):
    def __init__(self,message,details):super().__init__(message);self.details=details


def _state(layers):
    return _settlement_input_state({key:layers[key] for key in LAYER_KEYS})


def verify_parameter_metadata_restoration(contract,before,after,created):
    """Every original byte and directory, not just absence of the new GUIDs."""
    details=dict(schema=1,phase='inputs',metadata_content_restored=False,project_writes_performed=False,
        whole_sdk_closure_verified=False,authoring_authorized=False,rollback_authorized=False,
        native_qualified=False,release_authorized=False,state_uncertain=True)
    try:
        original=prepare_parameter_definition_runtime(contract)['contract'];identity=original['baseline']['project_identity']
        roles={}
        if type(created) is not list or len(created)!=2:raise ValueError('Original exact created pair required')
        for row in created:
            if (type(row) is not dict or set(row)!={'id','entity'} or row['entity'] not in ('ParameterPreset','GameParameter')
                    or row['entity'] in roles or _guid(row['id'])!=row['id']):raise ValueError('Exact original parameter pair roles required')
            roles[row['entity']]=row['id']
        if len(set(roles.values()))!=2:raise ValueError('Created pair roles alias')
        details.update(before=encode_parameter_metadata_layers(before),after=encode_parameter_metadata_layers(after),created=_clone(created))
        details['metadata_diff']=compare_metadata_content(before['saved'],after['merged'])
        for layers in (before,after):
            _state(layers)
            _directories(layers['saved_directories']);_directories(layers['pending_directories'])
            if (_encode(layers['project_identity'])!=_encode(identity) or layers['merged']!={**layers['saved'],**layers['pending']}):
                raise ValueError('Exact recovery identity and complete layer overlay required')
            _workspace(layers['saved'],identity);_workspace(layers['merged'],identity)
        if before['pending']:
            raise ValueError('Original clean pending Metadata preimage required')
        baseline=_workspace(before['saved'],identity)
        if set(roles.values())&set(baseline['objects']):raise ValueError('Recovery cannot adopt an existing Metadata object')
        details['phase']='complete_byte_restoration'
        if _state(before)!=_state(after):raise ValueError('Metadata bytes/directories/project identity did not exactly restore')
        details.update(phase='restored_data',metadata_content_restored=True,state_uncertain=False)
        return details
    except (ValueError,TypeError,KeyError,IndexError) as error:
        details['error']=dict(type=type(error).__name__,message=str(error))
        details['underlying']=getattr(error,'details',None)
        raise ParameterRecoveryMetadataError(str(error),details) from error


def settle_parameter_metadata_restoration(contract,before,created_state,created,*,guard):
    """Original 3s/3 samples; only the sealed creation endpoint may lag.

    Unknown intermediate XML, extra empty files, formatting changes or a return
    to the creation endpoint after restoration are refused, never normalized.
    """
    evidence=dict(schema=1,complete=False,samples=[],stable_samples=0,metadata_content_restored=False,
        project_writes_performed=False,authoring_authorized=False,native_qualified=False,
        release_authorized=False,state_uncertain=True)
    try:
        prepared=prepare_parameter_definition_runtime(contract);binding=_encode(contract)
        policy=parameter_metadata_settlement_policy();policy_bytes=_encode(policy);evidence['policy']=policy
        before_state=_state(before);post_state=_state(created_state);pair_bytes=_encode(_clone(created))
        # Validate the original created endpoint as DATA before accepting it as
        # a temporary serialization lag. It is not cleanup authority.
        from batchweaponiser.fmod.fmod_parameter_metadata import verify_parameter_metadata_preservation
        verify_parameter_metadata_preservation(contract,before,created_state,created)
        if not callable(guard):raise ValueError('Original restoration host guard required')
        previous_clock=None
        def now():
            nonlocal previous_clock
            value=time.monotonic()
            if (type(value) not in (int,float) or not math.isfinite(value) or previous_clock is not None and value<previous_clock):
                raise ValueError('Original finite monotonic recovery clock required')
            previous_clock=value;return value
        def gate():
            def unchanged():
                if (_encode(contract)!=binding or _state(before)!=before_state or _state(created_state)!=post_state
                        or _encode(_clone(created))!=pair_bytes or parameter_namespace_source()[1]!=prepared['reader_sha256']
                        or _encode(parameter_metadata_settlement_policy())!=policy_bytes):
                    raise ValueError('Original recovery inputs/source/policy changed')
            unchanged()
            if guard() is not True:raise ValueError('Original recovery permission refused')
            unchanged()
        gate();time.sleep(policy['minimum_grace_seconds']);started=now();deadline=started+policy['maximum_seconds']
        evidence.update(started=started,deadline=deadline);seen=False;stable=0;after=None;comparison=None
        for index in range(policy['max_samples']):
            if now()>=deadline:raise ValueError('Recovery Metadata exceeded original time/sample policy')
            gate();after=capture_parameter_metadata_layers(contract,guard=guard)
            sample=dict(index=index,capture=after['evidence'],restored=False);evidence['samples'].append(sample)
            current=_state(after)
            if current==before_state:
                comparison=verify_parameter_metadata_restoration(contract,before,after,created)
                stable+=1;seen=True;sample['restored']=True;sample['comparison']=comparison
            elif current==post_state:
                if seen:raise ValueError('Recorded pair Metadata reappeared after restoration')
                stable=0
            else:
                # Retain full differing layers and raw diff through the strict
                # comparator rather than waiting for an undeclared edit to vanish.
                verify_parameter_metadata_restoration(contract,before,after,created)
                raise ValueError('Unknown restoration transition')
            evidence['stable_samples']=stable;gate()
            if now()>=deadline:raise ValueError('Recovery Metadata exceeded original time/sample policy')
            if stable>=policy['stable_samples']:
                evidence.update(complete=True,state_uncertain=False,metadata_content_restored=True)
                return dict(after=after,comparison=comparison,evidence=evidence,metadata_content_restored=True,
                    authoring_authorized=False,native_qualified=False,release_authorized=False)
            if index+1==policy['max_samples']:raise ValueError('Recovery Metadata exceeded original time/sample policy')
            time.sleep(policy['poll_seconds'])
        raise ValueError('Recovery Metadata did not settle')
    except BaseException as error:
        evidence['error']=dict(type=type(error).__name__,message=str(error));evidence['underlying']=getattr(error,'details',None)
        if not isinstance(error,Exception):error.parameter_recovery_metadata=evidence;raise
        raise ParameterRecoveryMetadataError(str(error),evidence) from error
