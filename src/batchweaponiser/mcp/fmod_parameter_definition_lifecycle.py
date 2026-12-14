"""Public Apply route for create_parameter_definition, not native admission.

The public plan vocabulary and private coordinator already exist. This module
walks the missing Apply dispatch: live identity, independent scope, Metadata
preimage, one-use token, lease, consumed permission, then the existing
coordinator create / ownership / recovery stages.

Production bind_restricted_parameter_native_host stays refuse-only and
LIVE_STUDIO_ADMISSION_OPEN stays the fixed closed constant. When the plan is
an exclusive official create_parameter_definition and the adapter already
exposes call_bridge, this route binds the existing live Bridge official-call
transport under an independent plan session and may recover the owned pair
by official deleteObject of the ParameterPreset. Tests may monkeypatch this
module's private host binder; that binder is not a public tool argument, is
not read from the adapter, and cannot mint native_verified, authoring, or
release authority. The Node model/fixture is never a live write source.
"""
from copy import deepcopy
from pathlib import Path

from batchweaponiser.fmod.fmod_adapter import derive_project_key
from batchweaponiser.fmod.fmod_parameter_ack_transport import prepare_parameter_rpc
from batchweaponiser.fmod.fmod_parameter_creation_coordinator import ParameterCreationCoordinator
from batchweaponiser.fmod.fmod_parameter_creation_permission import (
    ParameterCreationPermissionGuard, bind_parameter_creation_execution,
)
from batchweaponiser.fmod.fmod_parameter_definition_contract import compile_parameter_creation_contract
from batchweaponiser.fmod.fmod_parameter_definition_plan import (
    has_parameter_definition_operation, parameter_definition_intent_from_plan,
    parameter_definition_is_exclusive, validate_parameter_definition_plan,
)
from batchweaponiser.fmod.fmod_parameter_definition_runtime import read_parameter_definition_result
from batchweaponiser.fmod.fmod_parameter_definition_admission import (
    PARAMETER_DEFINITION_PUBLIC_SURFACE_PROVED_LIVE,
    PARAMETER_DEFINITION_PUBLIC_SURFACE_UNADMITTED,
    begin_parameter_definition_plan_session,
    bind_proved_live_parameter_native_host,
    close_parameter_definition_plan_session,
    official_delete_parameter_definition_pair,
    parameter_definition_public_apply_allowed,
    writing_aware_parameter_live_guard,
)
from batchweaponiser.fmod.fmod_parameter_native_host import bind_restricted_parameter_native_host
from batchweaponiser.fmod.fmod_parameter_namespace_reader import (
    ParameterNamespaceCaptureError, capture_parameter_namespace,
)
from batchweaponiser.fmod.fmod_source_sync_backup import _encode
from batchweaponiser.fmod.fmod_state import (
    PlanChanged, ProjectMismatch, ProjectMutationBusy, ProjectMutationLease,
    ProjectState, StateError, TokenConsumed, TokenExpired, TokenInvalid, TokenStore,
    fingerprint_tree,
)

from batchweaponiser.mcp import fmod_apply_tools as apply

# Test-only host injection. Public Apply never reads these from an adapter
# or tool argument; production stays on the refuse-only unadmitted bind.
_TEST_PARAMETER_CREATION_HOST_BINDER = None
_TEST_PARAMETER_CREATION_OWNED_RECOVERY = False

_AUTHORITY_FALSE = dict(
    public_execution_qualified=False,
    native_qualified=False,
    authoring_authorized=False,
    release_authorized=False,
    rollback_authorized=False,
    sdk_creation_qualified=False,
)


def unqualified_native_parameter_dispatch(stage, payload):
    """Legacy throw-only alias. Production bind remains refuse-only and unadmitted."""
    del payload
    raise ValueError(
        "production bind has no live Studio session; packaged addGameParameter "
        "runtime and live Bridge official-call transport source exist, but live "
        "Studio admission is not opened (stage=%s)" % (stage,)
    )


def _closed(**extra):
    payload = dict(_AUTHORITY_FALSE)
    payload.setdefault("writes_may_have_applied", False)
    payload.update(extra)
    for key in _AUTHORITY_FALSE:
        payload[key] = False
    return payload


def _refuse(message, *, phase, **details):
    raise apply.FmodApplyRefused(message, **_closed(phase=phase, **details))


def _wrap(exc, *, phase, **details):
    if isinstance(exc, apply.FmodApplyRefused):
        merged = dict(exc.details or {})
        merged.update(details)
        if "phase" not in exc.details:
            merged["phase"] = phase
        exc.details = _closed(**merged)
        return exc
    return apply.FmodApplyRefused(str(exc), **_closed(phase=phase, **details))


def _default_live_guard(adapter, expected):
    def guard():
        apply._live_identity(adapter, expected=expected)
        dirty = apply._live_dirty_state(adapter)
        if dirty.get("dirty") is True:
            raise ValueError("FMOD has unsaved Metadata changes; parameter Apply is refused")
        return True
    return guard


def _public_surface(adapter):
    if _TEST_PARAMETER_CREATION_HOST_BINDER is not None:
        return PARAMETER_DEFINITION_PUBLIC_SURFACE_UNADMITTED
    if parameter_definition_public_apply_allowed(adapter) is True:
        return PARAMETER_DEFINITION_PUBLIC_SURFACE_PROVED_LIVE
    return PARAMETER_DEFINITION_PUBLIC_SURFACE_UNADMITTED


def _bound_host(adapter, opening, identity, *, prepared=None, writes=None, plan_id=None):
    binder = _TEST_PARAMETER_CREATION_HOST_BINDER
    if binder is None and parameter_definition_public_apply_allowed(adapter) is True:
        if prepared is None or writes is None or type(plan_id) is not str or not plan_id:
            raise apply.FmodApplyRefused(
                "proved live parameter transport requires a prepared opening, write window, and planId",
                **_closed(phase="parameter_definition_host_binder",
                          writes_may_have_applied=False, state_uncertain=False))
        live_guard = writing_aware_parameter_live_guard(adapter, identity, writes)
        return bind_proved_live_parameter_native_host(
            adapter, prepared, identity, live_guard=live_guard, plan_id=plan_id)
    live_guard = _default_live_guard(adapter, identity)
    if binder is None:
        return bind_restricted_parameter_native_host(
            adapter, opening, identity, live_guard=live_guard)
    if not callable(binder):
        _refuse("Parameter creation host binder must be a callable adapter hook",
                phase="parameter_definition_host_binder")
    bound = binder(opening, identity)
    if type(bound) is not dict or not callable(bound.get("dispatch")):
        _refuse("Parameter creation host must supply a dispatch callable",
                phase="parameter_definition_host_binder")
    recovery_guard = bound.get("recovery_scope_guard")
    if recovery_guard is not None and not callable(recovery_guard):
        _refuse("Parameter creation recovery scope guard must be callable",
                phase="parameter_definition_host_binder")
    state_adapter = bound.get("state_adapter")
    catalog = bound.get("catalog")
    owned = recovery_guard is not None
    if bound.get("owned_recovery") is True:
        owned = True
    if owned and not callable(recovery_guard):
        _refuse("Owned parameter recovery requires a preview-bound recovery scope guard",
                phase="parameter_definition_host_binder")
    host_guard = bound.get("live_guard")
    return dict(
        dispatch=bound["dispatch"],
        live_guard=host_guard if callable(host_guard) else live_guard,
        recovery_scope_guard=recovery_guard,
        owned_recovery=owned,
        state_adapter=state_adapter,
        catalog=catalog,
        complete_owned_recovery=bound.get("complete_owned_recovery") is True,
    )



def _request_from_intent(intent):
    definition = intent["definition"]
    request = dict(
        parameter_path=intent["parameter_path"],
        parent_ref=intent["parent_ref"],
        parent_path=intent["parent_path"],
        parent_namespace_sha256=intent["parent_namespace_sha256"],
        parameter_type=definition["parameter_type"],
        is_global=definition["is_global"],
    )
    if definition["parameter_type"] == "UserEnumeration":
        labels = list(definition["enumeration_labels"])
        request["enumeration_labels"] = labels
        request["initial_label"] = labels[definition["initial_value"]]
    else:
        request.update(
            minimum=definition["minimum"], maximum=definition["maximum"],
            initial_value=definition["initial_value"])
    return request


def _owned_recovery_requested(adapter):
    del adapter
    return _TEST_PARAMETER_CREATION_OWNED_RECOVERY is True


def _authorization_scope(value):
    if type(value) is not dict:
        _refuse("create_parameter_definition requires an independent authorization_scope",
                phase="parameter_definition_authorization_scope")
    return value


def bind_parameter_definition_execution(adapter, plan, authorization_scope, identity):
    """Compile and bind a private execution prefix. Not a write or native grant."""
    validate_parameter_definition_plan(plan)
    if not parameter_definition_is_exclusive(plan):
        _refuse("create_parameter_definition cannot be mixed with other enabled operations",
                phase="parameter_definition_public_dispatch")
    intent = parameter_definition_intent_from_plan(plan)
    request = _request_from_intent(intent)
    try:
        capture = capture_parameter_namespace(adapter)
    except ParameterNamespaceCaptureError as exc:
        raise _wrap(exc, phase="parameter_definition_namespace_capture",
                    capture_details=deepcopy(exc.details),
                    writes_may_have_applied=False, state_uncertain=False) from exc
    if any(capture.get(key) is not False for key in (
            "authoring_authorized", "native_qualified", "release_authorized",
            "observation_causality_qualified", "metadata_delta_qualified")):
        _refuse("Parameter namespace capture cannot grant authoring or native qualification",
                phase="parameter_definition_namespace_capture",
                writes_may_have_applied=False, state_uncertain=False)
    live = apply._live_identity(adapter, expected=identity)
    project_path = live["project_file"]
    workspace = live["workspace_id"]
    key = derive_project_key(workspace, project_path)
    if key != live["project_key"]:
        _refuse("Live project key differs from path/workspace",
                phase="parameter_definition_identity",
                writes_may_have_applied=False, state_uncertain=False)
    try:
        contract = compile_parameter_creation_contract(
            request, authorization_scope, capture["observations"],
            reader_sha256=capture["reader_sha256"])
    except ValueError as exc:
        raise _wrap(exc, phase="parameter_definition_contract",
                    writes_may_have_applied=False, state_uncertain=False) from exc
    if any(contract.get(key) is not False for key in (
            "authoring_authorized", "operation_registered", "native_qualified",
            "release_authorized", "sdk_creation_qualified",
            "observation_causality_qualified")):
        _refuse("Parameter creation contract cannot grant authoring or native qualification",
                phase="parameter_definition_contract",
                writes_may_have_applied=False, state_uncertain=False)
    contract_identity = contract["baseline"]["project_identity"]
    if (key != derive_project_key(contract_identity["workspace_id"], contract_identity["project_path"])
            or apply._path_key(contract_identity["project_path"]) != apply._path_key(live["project_file"])
            or contract_identity["workspace_id"].lower() != live["workspace_id"].lower()):
        _refuse("Parameter contract identity differs from the live project",
                phase="parameter_definition_identity",
                writes_may_have_applied=False, state_uncertain=False)
    metadata = fingerprint_tree(Path(live["metadata_dir"]), patterns=("**/*",), deep=True)
    summary = apply._fingerprint_summary(metadata)
    prefix = dict(
        id=plan.id,
        target="fmod",
        action="apply",
        operations=[dict(
            id="parameter_definition", type="create_parameter_definition",
            enabled=True, data=contract["intent"])],
        authorization_scope=contract["authorization_scope"],
        declared_targets=sorted([contract["intent"]["parent_ref"], contract["intent"]["parameter_path"]]),
        runtime_identity=dict(
            project_file=contract_identity["project_path"],
            workspace_id=contract_identity["workspace_id"],
            project_key=derive_project_key(
                contract_identity["workspace_id"], contract_identity["project_path"]),
            studio_version=contract_identity["studio_version"]),
        metadata_before=summary,
        safety={name: True for name in (
            "dirty_state_required", "metadata_snapshot_required",
            "metadata_deep_hash_required", "metadata_preview_binding_required",
            "identity_rechecks_required", "zero_metadata_exemptions")},
    )
    return bind_parameter_creation_execution(
        prefix, contract, owned_recovery=False)


def _with_recovery_binding(execution, *, owned_recovery):
    if owned_recovery is not True:
        return execution
    if execution.get("parameter_creation_execution", {}).get("owned_recovery") is True:
        return execution
    prefix = deepcopy(execution)
    bound = prefix.get("parameter_creation_execution")
    if type(bound) is not dict:
        _refuse("Original parameter execution binding required before recovery selection",
                phase="parameter_definition_execution_binding")
    prefix.pop("parameter_creation_execution")
    prefix.pop("plan_hash", None)
    rebound = bind_parameter_creation_execution(
        prefix, bound["contract"], owned_recovery=True)
    return rebound


def preview_prepared_parameter_definition(adapter, state, execution, identity, *,
                                          ack_no_transaction, ack_metadata_changes):
    apply._live_identity(adapter, expected=identity)
    result = apply._preview(
        state, execution, identity,
        ack_no_transaction=ack_no_transaction,
        ack_metadata_changes=ack_metadata_changes,
    )
    result.update(_closed(
        public_dispatch_supported=True,
        parameter_definition_public_surface=_public_surface(adapter),
        parameter_definition_public_apply_allowed=(
            _public_surface(adapter) == PARAMETER_DEFINITION_PUBLIC_SURFACE_PROVED_LIVE),
        writes_may_have_applied=False,
        state_uncertain=False,
    ))
    return result


def _result_from_coordinator(owner, *, token, execution, recovered=False, public_surface=None):
    created = None
    if owner.report.get("result_receipt"):
        try:
            created = read_parameter_definition_result(
                owner.report["result_receipt"], owner.contract)["result"].get("created")
        except Exception:
            created = None
    surface = public_surface or PARAMETER_DEFINITION_PUBLIC_SURFACE_UNADMITTED
    return _closed(
        ok=owner.report.get("components_completed") is True and not owner.failed,
        dry_run=False,
        token=token,
        plan=execution,
        plan_id=execution["id"],
        public_dispatch_supported=True,
        parameter_definition_public_surface=surface,
        parameter_definition_public_apply_allowed=(
            surface == PARAMETER_DEFINITION_PUBLIC_SURFACE_PROVED_LIVE),
        writes_may_have_applied=bool(owner.report.get("writes_may_have_applied")),
        state_uncertain=True,
        components_completed=owner.report.get("components_completed") is True,
        physical_data_components_completed=owner.report.get("physical_data_components_completed") is True,
        owned_pair_recovered=recovered,
        created=created,
        coordinator_phase=owner.report.get("phase"),
        coordinator_report_path=(owner.report_receipt or {}).get("path") if owner.report_receipt else None,
        pending_gates=list(owner.report.get("pending_gates") or []),
    )


def run_prepared_parameter_definition(adapter, state, execution, identity, *, token,
                                      abort_after_successful_readback=False):
    """Spend the preview token and run the existing coordinator.

    Production native qualification stays closed. A proved live official-call
    bind may still run under an independent plan session when the adapter
    already exposes call_bridge.
    """
    if type(token) is not str or not token:
        _refuse("Parameter definition execution requires a one-use token",
                phase="parameter_definition_token",
                writes_may_have_applied=False, state_uncertain=False)
    apply._live_identity(adapter, expected=identity)
    current = bind_parameter_definition_execution(
        adapter, _plan_from_execution(execution), execution["authorization_scope"], identity)
    if _owned_recovery_requested(adapter) or execution["parameter_creation_execution"].get("owned_recovery") is True:
        current = _with_recovery_binding(current, owned_recovery=True)
    store = TokenStore(state)
    spend_plan = current if current["plan_hash"] == execution["plan_hash"] else execution
    try:
        previewed = store.read(token)
        if previewed.plan_hash != spend_plan["plan_hash"]:
            # Prefer the freshly rebound execution when it matches the token.
            if previewed.plan_hash == current["plan_hash"]:
                spend_plan = current
            else:
                raise PlanChanged("The parameter definition plan changed after this token was minted")
    except (TokenInvalid, TokenExpired, TokenConsumed, ProjectMismatch, PlanChanged, StateError) as exc:
        raise _wrap(exc, phase="parameter_definition_token",
                    writes_may_have_applied=False, state_uncertain=False) from exc

    def perform(_outcome):
        apply._live_identity(adapter, expected=identity)
        host = None
        opening = None
        bound_execution = spend_plan
        writes = {"applied": False}
        plan_session_open = False
        keep_created = False
        surface = _public_surface(adapter)

        def _close_live_ports(*, abort=True):
            nonlocal plan_session_open, host
            closer = (host or {}).get("close") if type(host) is dict else None
            if callable(closer):
                try:
                    closer()
                except Exception:
                    pass
                if type(host) is dict:
                    host = dict(host)
                    host["close"] = None
            if plan_session_open:
                try:
                    close_parameter_definition_plan_session(
                        adapter, abort=abort is True,
                        plan_id=bound_execution.get("id"))
                except Exception:
                    pass
                plan_session_open = False

        try:
            opening = prepare_parameter_rpc(
                spend_plan["parameter_creation_execution"]["contract"],
                owned_recovery=spend_plan["parameter_creation_execution"].get("owned_recovery") is True)
            # Spend the one-use token before any plan session or official write.
            spent = store.spend(
                token, stage="apply", plan=bound_execution,
                project_path=identity["project_file"])
            if spend_plan["parameter_creation_execution"].get("owned_recovery") is True:
                # Bind after spend only for the test/unadmitted path; live
                # proved bind happens after beginPlan below.
                pass
            if surface == PARAMETER_DEFINITION_PUBLIC_SURFACE_PROVED_LIVE:
                begin_parameter_definition_plan_session(
                    adapter, bound_execution, plan_hash=spent.plan_hash)
                plan_session_open = True
                writes["applied"] = True
                host = _bound_host(
                    adapter, opening["opening"], identity,
                    prepared=opening, writes=writes,
                    plan_id=bound_execution["id"])
            else:
                host = _bound_host(adapter, opening["opening"], identity)
            if spend_plan["parameter_creation_execution"].get("owned_recovery") is True and not host["owned_recovery"]:
                _refuse(
                    "Owned parameter recovery was preview-bound and requires the original recovery scope guard",
                    phase="parameter_definition_recovery_binding",
                    writes_may_have_applied=writes["applied"], state_uncertain=False)
            if host["owned_recovery"] and spend_plan["parameter_creation_execution"].get("owned_recovery") is not True:
                _refuse(
                    "Owned parameter recovery must be bound in the previewed execution; "
                    "it cannot be added after the token is minted",
                    phase="parameter_definition_recovery_binding",
                    writes_may_have_applied=writes["applied"], state_uncertain=False)
        except (TokenInvalid, TokenExpired, TokenConsumed, ProjectMismatch, PlanChanged, StateError) as exc:
            _close_live_ports(abort=True)
            raise _wrap(exc, phase="parameter_definition_token",
                        writes_may_have_applied=writes["applied"], state_uncertain=False) from exc
        except apply.FmodApplyRefused:
            _close_live_ports(abort=True)
            raise
        except Exception as exc:
            _close_live_ports(abort=True)
            raise _wrap(exc, phase="parameter_definition_permission",
                        writes_may_have_applied=writes["applied"], state_uncertain=False) from exc

        try:
            permission = ParameterCreationPermissionGuard(
                bound_execution, perform.lease, spent)
        except Exception as exc:
            _close_live_ports(abort=True)
            raise _wrap(exc, phase="parameter_definition_permission",
                        writes_may_have_applied=writes["applied"], state_uncertain=False) from exc

        owner = ParameterCreationCoordinator(
            permission, opening["opening"],
            dispatch=host["dispatch"], live_guard=host["live_guard"],
            recovery_scope_guard=host["recovery_scope_guard"])
        recovered = False
        official_abort = None
        try:
            try:
                execute_kwargs = {}
                if host["state_adapter"] is not None:
                    execute_kwargs["state_adapter"] = host["state_adapter"]
                    if host["catalog"] is not None:
                        execute_kwargs["persistent_scope"] = True
                        execute_kwargs["catalog"] = host["catalog"]
                owner.execute(**execute_kwargs)
                if host["state_adapter"] is not None:
                    owner.verify_physical(host["state_adapter"])
                if host["complete_owned_recovery"]:
                    owner.recover_owned_pair(host["state_adapter"], host["catalog"])
                    recovered = True
                result = _result_from_coordinator(
                    owner, token=token, execution=bound_execution,
                    recovered=recovered, public_surface=surface)
                if result["ok"] is not True:
                    _refuse("Parameter coordinator completed without components_completed",
                            phase="parameter_definition_public_execute", **result)
                if abort_after_successful_readback is True:
                    if not result.get("created"):
                        _refuse(
                            "Parameter definition abort requires receipted created objects",
                            phase="parameter_definition_official_abort", **result)
                    official_abort = official_delete_parameter_definition_pair(
                        adapter, result["created"], expected_identity=identity)
                    result["official_parameter_definition_abort"] = official_abort
                    result["created_deletion_confirmed"] = official_abort.get("created_deletion_confirmed") is True
                    result["owned_pair_recovered"] = result["created_deletion_confirmed"] is True
                    result["rollback_attempted"] = True
                    result["rollback_confirmed"] = result["created_deletion_confirmed"] is True
                    if official_abort.get("ok") is not True or result["created_deletion_confirmed"] is not True:
                        _refuse(
                            "Official ParameterPreset deleteObject did not prove both objects gone",
                            phase="parameter_definition_official_abort", **result)
                    recovered = True
                    result["owned_pair_recovered"] = True
                    result["rollback_confirmed"] = True
                    result["state_uncertain"] = False
                else:
                    keep_created = True
                return result
            except BaseException as exc:
                report = getattr(owner, "report", {}) or {}
                if (host and host["owned_recovery"] and host["state_adapter"] is not None
                        and report.get("physical_data_components_completed") is True
                        and not owner.owned_recovery_attempted):
                    try:
                        owner.recover_owned_pair(host["state_adapter"], host["catalog"])
                        recovered = True
                    except BaseException as recovery_error:
                        exc = recovery_error
                        report = getattr(owner, "report", {}) or report
                details = _result_from_coordinator(
                    owner, token=token, execution=bound_execution,
                    recovered=recovered, public_surface=surface)
                if official_abort is not None:
                    details["official_parameter_definition_abort"] = official_abort
                # If execute produced receipted objects, attempt official pair
                # recovery even on the failure path so leftovers are not kept.
                if details.get("created") and official_abort is None and surface == PARAMETER_DEFINITION_PUBLIC_SURFACE_PROVED_LIVE:
                    try:
                        official_abort = official_delete_parameter_definition_pair(
                            adapter, details["created"], expected_identity=identity)
                        details["official_parameter_definition_abort"] = official_abort
                        details["created_deletion_confirmed"] = official_abort.get("created_deletion_confirmed") is True
                        details["owned_pair_recovered"] = details["created_deletion_confirmed"] is True
                    except BaseException as abort_error:
                        details["official_parameter_definition_abort_error"] = str(abort_error)
                        details["state_uncertain"] = True
                details.update(
                    phase=report.get("phase") or "parameter_definition_public_execute",
                    coordinator_errors=deepcopy(report.get("errors") or []),
                )
                raise _wrap(exc, **details) from exc
        finally:
            _close_live_ports(abort=keep_created is not True)

    try:
        with ProjectMutationLease(state, stage="apply") as lease:
            perform.lease = lease
            return perform(None)
    except ProjectMutationBusy as exc:
        raise _wrap(exc, phase="parameter_definition_lease",
                    writes_may_have_applied=False, state_uncertain=False) from exc


def _plan_from_execution(execution):
    from batchweaponiser.fmod.fmod_plan import make_fmod_plan
    operations = execution["operations"]
    plan = make_fmod_plan(
        "Reconstructed parameter definition plan for spend-time rebind",
        operations, title="FMOD parameter definition plan")
    # Preserve the original plan id so the token hash and permission agree.
    plan.id = execution["id"]
    return plan


def run_parameter_definition_apply(adapter, *, plan, confirm_project_path, dry_run,
                                   ack_no_transaction, ack_metadata_changes, token,
                                   authorization_scope,
                                   abort_after_successful_readback=False):
    """Public Apply entry used by run_fmod_apply. No native qualification grant."""
    if not has_parameter_definition_operation(plan):
        _refuse("create_parameter_definition dispatch requires an enabled operation",
                phase="parameter_definition_public_dispatch")
    if not parameter_definition_is_exclusive(plan):
        _refuse("create_parameter_definition cannot be mixed with other enabled operations",
                phase="parameter_definition_public_dispatch",
                writes_may_have_applied=False, state_uncertain=False)
    if dry_run and token is not None:
        _refuse("Parameter definition preview does not accept a write token",
                phase="parameter_definition_token",
                writes_may_have_applied=False, state_uncertain=False)
    if not dry_run and (type(token) is not str or not token
                        or not ack_no_transaction or not ack_metadata_changes):
        _refuse("Parameter definition execution requires a one-use token and both acknowledgements",
                phase="parameter_definition_acknowledgements",
                writes_may_have_applied=False, state_uncertain=False)
    identity = apply._live_identity(adapter)
    apply._confirm_path(confirm_project_path, identity["project_file"])
    scope = _authorization_scope(authorization_scope)
    try:
        execution = bind_parameter_definition_execution(adapter, plan, scope, identity)
    except apply.FmodApplyRefused:
        raise
    except Exception as exc:
        raise _wrap(exc, phase="parameter_definition_execution_binding",
                    writes_may_have_applied=False, state_uncertain=False) from exc
    if _owned_recovery_requested(adapter):
        execution = _with_recovery_binding(execution, owned_recovery=True)
    state = ProjectState.for_key(identity["project_key"]).ensure()
    state.record_project(
        workspace_id=identity["workspace_id"],
        project_file=identity["project_file"],
        project_name=Path(identity["project_file"]).stem,
        studio_version=identity["studio_version"],
    )
    if dry_run:
        return preview_prepared_parameter_definition(
            adapter, state, execution, identity,
            ack_no_transaction=ack_no_transaction,
            ack_metadata_changes=ack_metadata_changes)
    return run_prepared_parameter_definition(
        adapter, state, execution, identity, token=token,
        abort_after_successful_readback=abort_after_successful_readback is True)
