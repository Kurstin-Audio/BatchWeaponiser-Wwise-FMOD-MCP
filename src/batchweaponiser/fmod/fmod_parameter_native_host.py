"""Restricted workspace.addGameParameter native host adapter.

Official FMOD Studio 2.03 documents workspace.addGameParameter(parameterDefinition)
with fields name, type, min, max, and enumerationLabels, returning a parameter
ManagedObject. The packaged runtime, RPC, and (now) mcp_bridge official-call
transport speak that contract.

Honesty rules:
- LIVE_STUDIO_ADMISSION_OPEN is a fixed closed constant. False only means
  admission is closed; opening the constant still does not bind a live session.
- Production bind is refuse-only live_unadmitted. The live Bridge transport
  source exists as explicit methods and guarded Bridge commands, and is not
  activated by this bind or by a public/forgeable flag.
Callers cannot supply JavaScript, native_verified, or adapter-attribute binders
through this module.
"""
from __future__ import annotations

import hashlib

from batchweaponiser.fmod.fmod_parameter_ack_transport import prepare_parameter_rpc

# Fixed closed admission. Not a function argument, env var, or adapter attribute.
LIVE_STUDIO_ADMISSION_OPEN = False

UNADMITTED_MESSAGE = (
    "production bind has no live Studio session; packaged addGameParameter "
    "runtime and live Bridge official-call transport source exist, but live "
    "Studio admission is not opened (stage=%s)"
)

_FORBIDDEN_PAYLOAD_FLAGS = ("native_verified", "authoring_authorized", "dispatch_source", "javascript")


def _rebound_prepared(prepared):
    if type(prepared) is not dict or "opening" not in prepared or "prepared" not in prepared:
        raise ValueError("Exact prepared parameter RPC envelope required")
    opening = prepared["opening"]
    rebound = prepare_parameter_rpc(
        prepared["prepared"]["contract"],
        owned_recovery="recovery_sha256" in opening,
    )
    for key in ("contract_sha256", "reader_sha256", "runtime_sha256", "rpc_sha256", "report_store_sha256"):
        if opening.get(key) != rebound["opening"][key]:
            raise ValueError("Parameter RPC opening does not match packaged sources")
    if "recovery_sha256" in opening and opening.get("recovery_sha256") != rebound["opening"].get("recovery_sha256"):
        raise ValueError("Parameter recovery source does not match packaged sources")
    supplied = (
        ("reader_sha256", prepared["prepared"].get("reader_source")),
        ("runtime_sha256", prepared["prepared"].get("runtime_source")),
        ("rpc_sha256", prepared.get("rpc_source")),
        ("report_store_sha256", prepared.get("report_store_source")),
    )
    for key, source in supplied:
        if type(source) is not str or hashlib.sha256(source.encode("utf-8")).hexdigest() != rebound["opening"][key]:
            raise ValueError("Parameter RPC opening does not match packaged sources")
    return opening, rebound


class RestrictedParameterNativeHost:
    """The default bind is refuse-only; the fixed live transport has a separate bind."""

    def __init__(self, *, mode, opening, identity, backend=None):
        if mode not in {"live_unadmitted", "live_bridge_transport"}:
            raise ValueError("Unknown restricted parameter host mode")
        if type(opening) is not dict:
            raise ValueError("Exact original parameter RPC opening required")
        self.mode = mode
        self.opening = opening
        self.identity = identity
        self._backend = backend
        self.authoring_authorized = False
        self.native_qualified = False
        self.release_authorized = False

    @classmethod
    def live_unadmitted(cls, adapter, opening, identity):
        del adapter
        if LIVE_STUDIO_ADMISSION_OPEN is not False:
            # The constant is fixed closed; flipping it still cannot open a session.
            raise ValueError("Live Studio admission cannot be opened from this host")
        return cls(mode="live_unadmitted", opening=opening, identity=identity)

    @classmethod
    def open_live_bridge_transport(cls, adapter, prepared, identity, *, plan_id=None):
        """Bind the fixed mcp_bridge official-call transport, still unadmitted.

        This proves the live transport *source* exists. It does not open
        production admission and is never selected by the production bind.
        LIVE_STUDIO_ADMISSION_OPEN remains False and is not consulted as a grant.
        Official requirePlan needs the open planId on every RPC payload.
        """
        if LIVE_STUDIO_ADMISSION_OPEN is not False:
            raise ValueError("Live Studio admission cannot be opened from this host")
        if adapter is None or not callable(getattr(adapter, "call_bridge", None)):
            raise ValueError("Live Bridge parameter transport requires adapter.call_bridge")
        opening, rebound = _rebound_prepared(prepared)
        backend = _LiveBridgeParameterBackend(
            adapter=adapter, opening=opening,
            contract=rebound["prepared"]["contract"], plan_id=plan_id)
        return cls(mode="live_bridge_transport", opening=opening, identity=identity, backend=backend)

    def close(self):
        backend = self._backend
        self._backend = None
        if backend is not None:
            backend.close()

    def dispatch(self, stage, payload):
        if type(stage) is not str or not stage or stage.startswith("_"):
            raise ValueError("Unknown fixed parameter RPC stage or binding")
        if type(payload) is not dict:
            raise ValueError("Exact original parameter RPC payload required")
        if any(flag in payload for flag in _FORBIDDEN_PAYLOAD_FLAGS):
            raise ValueError("Parameter native host does not accept qualification flags or caller script")
        if self.mode == "live_unadmitted" or LIVE_STUDIO_ADMISSION_OPEN is not False:
            raise ValueError(UNADMITTED_MESSAGE % (stage,))
        if self._backend is None:
            raise ValueError("Parameter native host backend is closed")
        return self._backend.dispatch(stage, payload)

    def recovery_scope(self, stage):
        """Independent recovery scope callback used by ParameterAckTransport."""
        if self.mode == "live_unadmitted" or LIVE_STUDIO_ADMISSION_OPEN is not False:
            raise ValueError(UNADMITTED_MESSAGE % (stage,))
        if type(stage) is not str or not stage:
            raise ValueError("Original recovery scope stage required")
        return True


def _honest_bind_flags(mode):
    return dict(
        parameter_native_host_mode=mode,
        parameter_native_packaged_runtime_present=True,
        parameter_native_live_bridge_transport_source_present=True,
        parameter_native_live_studio_admission_open=False,
        parameter_native_model_fixture_is_live_write_source=False,
        native_qualified=False,
        authoring_authorized=False,
    )


def bind_restricted_parameter_native_host(adapter, opening, identity, *, live_guard):
    """Production default binding: refuse-only, live admission closed."""
    host = RestrictedParameterNativeHost.live_unadmitted(adapter, opening, identity)
    flags = _honest_bind_flags("live_unadmitted")
    flags.update(
        dispatch=host.dispatch,
        live_guard=live_guard,
        recovery_scope_guard=None,
        owned_recovery=False,
        state_adapter=None,
        catalog=None,
        complete_owned_recovery=False,
    )
    return flags


class _LiveBridgeParameterBackend:
    """Fixed mcp_bridge official-call transport. Not a qualification grant."""

    def __init__(self, *, adapter, opening, contract, plan_id=None):
        self.adapter = adapter
        self.opening = opening
        self.contract = contract
        self.plan_id = plan_id
        self._closed = False
        started = self._call("beginParameterDefinitionRpc", dict(
            opening=opening, contract=contract,
        ))
        if type(started) is not dict or started.get("ready") is not True:
            raise ValueError("Live Bridge parameter transport did not open a fixed RPC session")
        if started.get("fixture_loaded") is True:
            raise ValueError("Live Bridge parameter transport must not load the model fixture")

    def _call(self, command, payload):
        if self._closed:
            raise ValueError("Live Bridge parameter transport is closed")
        if any(flag in payload for flag in _FORBIDDEN_PAYLOAD_FLAGS):
            raise ValueError("Parameter native host does not accept qualification flags or caller script")
        if type(self.plan_id) is str and self.plan_id:
            payload.setdefault("planId", self.plan_id)
        # Mutating official-call transport. kind must not be read: read retries are unsafe.
        reply = self.adapter.call_bridge(command, payload, kind="apply")
        return reply

    def dispatch(self, stage, payload):
        return self._call("dispatchParameterDefinitionRpc", dict(stage=stage, payload=payload))

    def close(self):
        if self._closed:
            return
        try:
            self._call("closeParameterDefinitionRpc", dict())
        except Exception:
            pass
        self._closed = True
