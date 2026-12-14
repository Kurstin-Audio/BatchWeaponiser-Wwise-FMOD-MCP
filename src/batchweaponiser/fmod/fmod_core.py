"""FMOD Studio scripting-terminal client (TCP 3663).

The official specification is one sentence: data sent is interpreted as UTF-8
JavaScript, data received is a UTF-8 string representing the evaluated code. It
says nothing about framing, banners, error shape or concurrency. Everything
below was measured against FMOD Studio 2.03.06.

Measured protocol
    On connect, Studio sends one banner record:
        log(): Connected to FMOD Studio on ::ffff:127.0.0.1:3663.  CR LF NUL
    Thereafter every message is a channel-prefixed record terminated by a NUL
    byte:
        out(): <value>      CR LF CR LF NUL     the evaluation result
        log(): <message>    CR LF NUL           console.log / system.print
        error(): <message>  CR LF CR LF NUL     SyntaxError, ReferenceError, ...
    The NUL is the only reliable terminator; the number of CR LF pairs differs
    per channel. Log records for a statement arrive before its out record.
    Evaluation fires without a trailing newline. One connection serves
    sequential evaluations. Two concurrent connections are both served and do
    not cross. A 9 KB reply arrives whole, but across several recv calls.

Contract for JavaScript sent through here
    An error record always means the evaluation failed, because our own scripts
    never write to the error channel: diagnostics travel inside the JSON
    envelope instead. Callers must not send console.error or studio.system.error.
"""

from __future__ import annotations

from contextlib import contextmanager
import ipaddress
import json
import os
import secrets
import socket
import threading
import time
from dataclasses import dataclass
from typing import Any

RECORD_TERMINATOR = bytes([0])

CHANNEL_OUT = "out(): "
CHANNEL_LOG = "log(): "
CHANNEL_ERROR = "error(): "

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 3663

#: Read deadlines by operation class, in seconds. A build can legitimately run
#: for many minutes with no traffic at all, so it gets its own budget.
TIMEOUTS: dict[str, float] = {
    "connect": 2.0,
    "read": 15.0,
    "apply": 60.0,
    "reconcile": 60.0,
    "save": 180.0,
    # Commit evaluates the assembled source in one official eval (JS SHA-256,
    # decode, then the bridge). Four 2026-11-21 upgrades delivered commit but
    # got no receipt within apply's 60s; Studio later published the bridge.
    # Measured wall after delivered commit was several minutes. This budget is
    # only for that official commit eval, not a general write grant.
    "commit": 600.0,
    "build": 1800.0,
}

#: How long to wait for the connect banner before proceeding without it.
BANNER_TIMEOUT = 0.5

#: Guards against a runaway reply eating memory. Far above any real payload.
MAX_REPLY_BYTES = 8 * 1024 * 1024

# Measured 2026-11-18 against FMOD Studio 2.03.14 official TCP in the sandbox:
# evaluation fires once 65536 unframed request bytes have arrived. A complete
# ASCII script whose wire (script + the client's trailing newline) is 65537
# bytes succeeded 3/3; 65538 failed 3/3 with SyntaxError (the exact token
# depends on where the 65536-byte prefix ends). Client send() delivered the
# full buffer in one call, so this is a Studio recv/eval bound, not Python
# truncation. Changing timeouts does not change this limit.
OFFICIAL_UNFRAMED_EVAL_MAX_WIRE_BYTES = 65536

_JS_ERROR_PREFIXES = (
    "SyntaxError",
    "ReferenceError",
    "TypeError",
    "RangeError",
    "EvalError",
    "URIError",
    "InternalError",
    "Error",
)

#: The bridge attaches exactly one global. Presence/error classification must
#: refer to this exact global, not a similarly prefixed helper or other version.
BRIDGE_GLOBAL_PREFIX = "__fmodMcpBridge"
BRIDGE_GLOBAL = BRIDGE_GLOBAL_PREFIX + "_v1"

#: Short alias the bridge publishes for a human typing in Studio's own console.
#: The wire always uses the long name; the installer needs to know about it only
#: so that clearing the bridge does not leave this pointing at a dead copy.
BRIDGE_ALIAS = "mcp"

#: Envelope the bridge wraps every reply in. The nonce is generated per call on
#: this side, so a late reply from a previous call that timed out cannot be
#: mistaken for the current one's.
ENVELOPE_BEGIN = "<<<FMCP1:BEGIN:"
ENVELOPE_END = "<<<FMCP1:END:"
ENVELOPE_CLOSE = ">>>"


class FmodError(RuntimeError):
    """Base class for every failure on the FMOD scripting channel."""


class FmodNotRunning(FmodError):
    """Nothing is listening on the scripting port.

    Deliberately distinct from FmodBusyOrModal: an operator needs to know
    whether to start Studio or to go dismiss a dialog.
    """


class FmodBusyOrModal(FmodError):
    """Connected, but Studio did not answer within the deadline.

    Usually a modal dialog is open or a build is running. Several scripting
    calls block on a dialog (alert, system.message, system.question,
    system.getText, system.getNumber), which is why our own scripts never use
    them.
    """


class FmodBridgeMissing(FmodError):
    """A bridge function was called but the bridge is not loaded.

    Recognised by the exact reply measured for this case:
        error(): ReferenceError: '__fmodMcpBridge_v1' is not defined
    """


class FmodProtocolError(FmodError):
    """The reply did not match the measured record protocol."""


class FmodEvalError(FmodError):
    """Studio reported an error while evaluating the script."""

    def __init__(self, message: str, *, records: tuple[str, ...] = ()) -> None:
        super().__init__(message)
        self.records = records


class FmodOperationError(FmodError):
    """The bridge answered, and said no.

    Distinct from :class:`FmodEvalError` on purpose: this is a considered refusal
    carrying one of the bridge's closed set of error codes, not a broken script.
    ``E_TARGET_NOT_DECLARED`` in particular is the scope guard working, and a
    caller should be able to tell that apart from a crash.
    """

    def __init__(
        self,
        code: str,
        message: str,
        *,
        detail: Any = None,
        backtrace: Any = None,
        fn: str = "",
    ) -> None:
        super().__init__("{0}: {1}".format(code, message) if code else message)
        self.code = code
        self.detail = detail
        self.backtrace = backtrace
        self.fn = fn


@dataclass(slots=True)
class FmodReply:
    """One evaluation's worth of records, already split by channel."""

    value: str | None = None
    logs: tuple[str, ...] = ()
    errors: tuple[str, ...] = ()
    #: Anything received before this evaluation's own records: the connect
    #: banner, or a late reply from a previous call that timed out.
    raw_prefix: tuple[str, ...] = ()
    elapsed_ms: float = 0.0
    #: Exact decoded NUL-terminated records before channel whitespace trimming.
    raw_records: tuple[str, ...] = ()
    #: Received but unconsumed bytes, not attributed to this evaluation.
    buffered_suffix_hex: str = ""

    def json(self) -> Any:
        if self.value is None:
            raise FmodProtocolError("Reply carried no value record.")
        return json.loads(self.value)


def capture_reply_evidence(reply: FmodReply) -> dict[str, Any]:
    """Lossless received diagnostics; never authority or an aggregate byte bound."""
    return dict(value=reply.value,logs=list(reply.logs),errors=list(reply.errors),
                raw_prefix=list(reply.raw_prefix),elapsed_ms=reply.elapsed_ms,
                raw_records=list(reply.raw_records),buffered_suffix_hex=reply.buffered_suffix_hex)


def retain_failure_details(error: BaseException, **evidence: Any) -> None:
    original=getattr(error,"details",None)
    prior=dict(original) if isinstance(original,dict) else ({"prior_details":original} if original is not None else {})
    error.details={**prior,**evidence}


def _float_env(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if not raw:
        return default
    try:
        parsed = float(raw)
    except ValueError:
        return default
    return parsed if parsed > 0 else default


def timeout_for(kind: str) -> float:
    """Deadline for an operation class, overridable per class by environment."""
    base = TIMEOUTS.get(kind, TIMEOUTS["read"])
    return _float_env("BATCHWEAPONISER_FMOD_TIMEOUT_" + kind.upper(), base)


def classify_record(record: str) -> tuple[str, str]:
    """Split a record into (channel, payload).

    Channel is one of out, log, error, or other for anything unrecognised such
    as the connect banner.
    """
    for prefix, channel in ((CHANNEL_OUT, "out"), (CHANNEL_LOG, "log"), (CHANNEL_ERROR, "error")):
        if record.startswith(prefix):
            return channel, record[len(prefix):].strip()
    return "other", record.strip()


def looks_like_bridge_missing(text: str) -> bool:
    # Lifecycle code uses this classification as absence evidence. A substring
    # or another version's error cannot prove that the requested global is gone.
    # Unknown engine message shapes remain evaluation errors, never success.
    return text == "ReferenceError: '" + BRIDGE_GLOBAL + "' is not defined"


def looks_like_js_error(text: str) -> bool:
    return any(text.startswith(prefix) for prefix in _JS_ERROR_PREFIXES)


def new_nonce() -> str:
    """A fresh call nonce. Lowercase hex, which is what the bridge validates."""
    return secrets.token_hex(8)


def unwrap_envelope(value: str | None, nonce: str) -> dict[str, Any]:
    """Extract this call's reply from a value record.

    Scans for the END marker first and only then walks back to BEGIN, so that
    anything ahead of it -- the connect banner, an interleaved log, or a late
    reply from a call that already timed out -- is discarded rather than parsed.
    That is the whole reason the envelope exists: the protocol offers no way to
    tell whose reply you are holding.
    """
    if value is None:
        raise FmodProtocolError("Bridge reply carried no value record.")
    end_marker = ENVELOPE_END + nonce + ENVELOPE_CLOSE
    begin_marker = ENVELOPE_BEGIN + nonce + ENVELOPE_CLOSE
    end = value.rfind(end_marker)
    if end < 0:
        raise FmodProtocolError(
            "Bridge reply had no envelope for nonce {0}. Either the bridge is not "
            "loaded or an older copy is answering. Received: {1}".format(
                nonce, _clip(value)
            )
        )
    begin = value.rfind(begin_marker, 0, end)
    if begin < 0:
        raise FmodProtocolError(
            "Bridge reply closed an envelope for nonce {0} that it never opened. "
            "Received: {1}".format(nonce, _clip(value))
        )
    body = value[begin + len(begin_marker) : end]
    try:
        payload = json.loads(body)
    except ValueError as exc:
        raise FmodProtocolError(
            "Bridge envelope for nonce {0} did not contain JSON: {1}".format(
                nonce, _clip(body)
            )
        ) from exc
    if not isinstance(payload, dict):
        raise FmodProtocolError(
            "Bridge envelope for nonce {0} was not an object.".format(nonce)
        )
    # The bridge echoes the nonce inside the payload as well. Checking it costs
    # nothing and catches a bridge that copies markers without reading them.
    echoed = str(payload.get("nonce") or "")
    if echoed and echoed != nonce:
        raise FmodProtocolError(
            "Bridge echoed nonce {0} inside an envelope addressed to {1}.".format(
                echoed, nonce
            )
        )
    if not payload.get("ok"):
        detail = payload.get("error") or {}
        raise FmodOperationError(
            str(detail.get("code") or "E_STUDIO_ERROR"),
            str(detail.get("message") or "The bridge refused the call."),
            detail=detail.get("detail"),
            backtrace=detail.get("backtrace"),
            fn=str(payload.get("fn") or ""),
        )
    return payload


def _clip(text: str, limit: int = 400) -> str:
    text = str(text)
    return text if len(text) <= limit else text[:limit] + "..."


class FmodStudioTcp:
    """Persistent, lock-serialized client for the scripting terminal.

    Two concurrent connections were measured not to cross replies, so the lock
    is about a single socket: Studio evaluates on data arrival, so two sends
    interleaved on one connection would interleave their evaluations too.
    """

    def __init__(self, host: str | None = None, port: int | None = None) -> None:
        self.host = host or os.environ.get("BATCHWEAPONISER_FMOD_HOST") or DEFAULT_HOST
        self.port = int(port or os.environ.get("BATCHWEAPONISER_FMOD_PORT") or DEFAULT_PORT)
        self._sock: socket.socket | None = None
        self._pending = bytearray()
        self._banner: tuple[str, ...] = ()
        self._peer = ""
        self._lock = threading.RLock()

    # -- connection --------------------------------------------------------

    @property
    def connected(self) -> bool:
        return self._sock is not None

    @property
    def banner(self) -> tuple[str, ...]:
        return self._banner

    @property
    def peer(self) -> str:
        return self._peer

    def _open(self) -> socket.socket:
        # Resolve rather than assume a family: the listener was measured bound to
        # :: only, and v4-mapped acceptance is a per-machine detail.
        last: Exception | None = None
        try:
            candidates = socket.getaddrinfo(self.host, self.port, 0, socket.SOCK_STREAM)
        except OSError as exc:
            raise FmodNotRunning(
                "Could not resolve {0}:{1}: {2}".format(self.host, self.port, exc)
            ) from exc
        for family, socktype, proto, _canon, sockaddr in candidates:
            sock = socket.socket(family, socktype, proto)
            sock.settimeout(timeout_for("connect"))
            try:
                sock.connect(sockaddr)
                self._peer = "{0} {1}".format(family.name, sockaddr)
                return sock
            except OSError as exc:
                last = exc
                sock.close()
        raise FmodNotRunning(
            "FMOD Studio scripting endpoint is unreachable on {0}:{1}. "
            "Studio may be closed, Script Server may be disabled in Preferences, "
            "or the connection may be blocked. Open the intended project and "
            "check its Console Logging for 'ScriptServer is disabled'. Enabling "
            "Script Server is a user-controlled security setting; MCP will not "
            "change it or relax network protections automatically. ({2})".format(
                self.host, self.port, last
            )
        )

    def connect(self) -> tuple[str, ...]:
        """Open the socket and consume the connect banner. Returns the banner."""
        with self._lock:
            if self._sock is not None:
                return self._banner
            sock = self._open()
            self._sock = sock
            self._pending = bytearray()
            # The banner is exactly one record. Stop at it rather than burning
            # the deadline, and treat its absence as non-fatal: nothing
            # documents the banner, so a future version may not send one.
            self._banner = self._read_records(
                deadline=time.monotonic() + BANNER_TIMEOUT,
                stop_on_value=False,
                max_records=1,
            )
            return self._banner

    def close(self) -> None:
        with self._lock:
            sock, self._sock = self._sock, None
            self._pending = bytearray()
            self._banner = ()
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass

    @contextmanager
    def local_read_session(self):
        """Pin one local connection across live/disk/live read observations.

        This is not server authentication. As with the existing local bridge
        installer, a trusted local host is required; remote peers cannot provide
        evidence about this host's project files. A reconnect invalidates it.
        """
        with self._lock:
            self.connect()
            sock = self._sock
            if sock is None:
                raise FmodNotRunning("No active connection for local project reads.")
            peer = sock.getpeername()
            address = ipaddress.ip_address(peer[0])
            address = getattr(address, "ipv4_mapped", None) or address
            if not address.is_loopback:
                raise FmodError("Local project reads require an actual loopback peer.")
            local = sock.getsockname()
            # Do not bind the ephemeral client port into a later lifecycle Token.
            # Each observation pins its own connection; separate observations
            # may use a new connection to the same freshly verified project.
            yield {"peer": list(peer)}
            if self._sock is not sock or sock.getpeername() != peer or sock.getsockname() != local:
                raise FmodError("Studio connection changed during local project reads.")

    def capture_native_process_witness(self, *, expected_image_path: str):
        """Bind a read-only OS handle to this ORIGINAL live socket, before SDK.

        No connect/reconnect fallback. Fixed coordinators must discover the
        application image through a pinned read session first. This process-only
        evidence does not authorize authoring, release or independent recovery.
        """
        from batchweaponiser.fmod.fmod_native_process_witness import capture_connected_process
        with self._lock:
            if self._sock is None:
                raise FmodNotRunning('No original active socket for native process capture.')
            return capture_connected_process(self._sock, expected_image_path=expected_image_path)

    def require_native_process_witness(self, witness):
        """Read-only late CAS; never reconnect or adopt a replacement process."""
        from batchweaponiser.fmod.fmod_native_process_witness import ConnectedProcessWitness
        with self._lock:
            if type(witness) is not ConnectedProcessWitness:
                raise FmodError('Original native process witness object required, not detached data.')
            if self._sock is None:
                raise FmodNotRunning('Original native connection is unavailable; no reconnect fallback.')
            return witness.require_original_connection(self._sock)

    # -- evaluation --------------------------------------------------------

    def evaluate(self, javascript: str, *, kind: str = "read") -> FmodReply:
        """Send one script and collect records until its result arrives."""
        with self._lock:
            try:
                return self._evaluate_once(javascript, kind)
            except (FmodProtocolError, FmodBusyOrModal, FmodEvalError, FmodBridgeMissing):
                # A failed evaluation can leave more error/value records queued
                # (for example after an unframed large request). They cannot be
                # attributed to the next call. Dispose, but NEVER replay this
                # request: even a syntax/transport failure is not rollback proof.
                self.close()
                raise
            except OSError as original:
                # A write may already have applied before the reply was lost.
                # Closing/reconnecting cannot justify sending it a second time.
                self.close()
                if kind != "read":
                    raise
                # Read-only requests may retry idle connections once. A pinned
                # local read session still rejects the changed connection.
                try:
                    return self._evaluate_once(javascript, kind)
                except (FmodProtocolError, FmodBusyOrModal, FmodEvalError, FmodBridgeMissing, OSError) as retry_error:
                    retain_failure_details(retry_error,previous_read_failure=dict(
                        type=type(original).__name__,message=str(original),
                        details=getattr(original,"details",{})))
                    self.close()
                    raise

    def _evaluate_once(self, javascript: str, kind: str) -> FmodReply:
        wire = (javascript + "\n").encode("utf-8")
        if len(wire) > OFFICIAL_UNFRAMED_EVAL_MAX_WIRE_BYTES:
            raise FmodError(
                "Unframed official TCP evaluate is {0} bytes, which exceeds the "
                "measured {1}-byte Studio eval buffer; the request was not sent.".format(
                    len(wire), OFFICIAL_UNFRAMED_EVAL_MAX_WIRE_BYTES
                )
            )
        self.connect()
        sock = self._sock
        if sock is None:
            raise FmodNotRunning("Not connected to FMOD Studio.")
        started = time.monotonic()
        # Evaluation was measured to fire without a trailing newline; one is sent
        # anyway so a stray concatenation cannot merge two statements.
        sock.sendall(wire)
        deadline = started + timeout_for(kind)
        records = self._read_records(deadline=deadline, stop_on_value=True)
        return self._assemble(records, (time.monotonic() - started) * 1000.0)

    def _assemble(self, records: tuple[str, ...], elapsed_ms: float) -> FmodReply:
        value: str | None = None
        logs: list[str] = []
        errors: list[str] = []
        prefix: list[str] = []
        for record in records:
            channel, payload = classify_record(record)
            if channel == "out":
                value = payload
            elif channel == "log":
                logs.append(payload)
            elif channel == "error":
                errors.append(payload)
            else:
                prefix.append(payload)
        reply = FmodReply(
            value=value,
            logs=tuple(logs),
            errors=tuple(errors),
            raw_prefix=tuple(prefix),
            elapsed_ms=elapsed_ms,
            raw_records=records,
            buffered_suffix_hex=bytes(self._pending).hex(),
        )
        if value is None and errors:
            first = errors[0]
            if looks_like_bridge_missing(first):
                error = FmodBridgeMissing(
                    first + " -- the MCP bridge is not loaded in this project. "
                    "Install it with install_fmod_bridge, which sends the reviewed "
                    "source directly over the scripting socket. Reopen the project "
                    "only if that immediate load reports a failure."
                )
            else:
                error = FmodEvalError(first, records=tuple(errors))
            retain_failure_details(error,original_reply=capture_reply_evidence(reply))
            raise error
        if value is None:
            error = FmodBusyOrModal(
                "FMOD Studio produced no result before the deadline. It may be "
                "busy, mid-build, or waiting on a modal dialog."
            )
            retain_failure_details(error,original_reply=capture_reply_evidence(reply))
            raise error
        return reply

    def _read_records(
        self,
        *,
        deadline: float,
        stop_on_value: bool,
        max_records: int | None = None,
    ) -> tuple[str, ...]:
        """Accumulate bytes and split them on the NUL record terminator."""
        sock = self._sock
        if sock is None:
            raise FmodNotRunning("Not connected to FMOD Studio.")
        out: list[str] = []
        failed_record_hex = None
        try:
            while True:
                # Drain complete records before asking for more. Keep their
                # original text as well as classified payloads.
                while True:
                    index = self._pending.find(RECORD_TERMINATOR)
                    if index < 0:
                        break
                    raw = bytes(self._pending[:index])
                    del self._pending[: index + 1]
                    # Each NUL boundary must end complete UTF-8 independently.
                    try:
                        text = raw.decode("utf-8")
                    except UnicodeDecodeError as exc:
                        failed_record_hex = (raw + RECORD_TERMINATOR).hex()
                        raise FmodProtocolError(
                            "Studio returned an invalid or incomplete UTF-8 record."
                        ) from exc
                    out.append(text)
                    if stop_on_value:
                        channel, _payload = classify_record(text)
                        if channel in ("out", "error"):
                            return tuple(out)
                    if max_records is not None and len(out) >= max_records:
                        return tuple(out)
                if time.monotonic() >= deadline:
                    return tuple(out)
                if len(self._pending) > MAX_REPLY_BYTES:
                    raise FmodProtocolError(
                        "Reply exceeded {0} bytes with no record terminator.".format(MAX_REPLY_BYTES)
                    )
                sock.settimeout(min(0.25, max(0.01, deadline - time.monotonic())))
                try:
                    chunk = sock.recv(65536)
                except socket.timeout:
                    continue
                if not chunk:
                    raise OSError("FMOD Studio closed the scripting connection.")
                self._pending.extend(chunk)
        except BaseException as error:
            # Snapshot BEFORE close discards buffers. Unknown suffix cannot
            # prove absence, successful execution or permission to retry.
            retain_failure_details(error,record_read=dict(complete=False,
                completed_records=list(out),failed_record_hex=failed_record_hex,
                buffered_suffix_hex=bytes(self._pending).hex()))
            self.close()
            raise
