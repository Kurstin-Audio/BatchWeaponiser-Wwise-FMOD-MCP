from __future__ import annotations

import shutil
import asyncio
import threading
import warnings
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from pathlib import Path
from typing import Any

try:
    from waapi import CannotConnectToWaapiException, WaapiClient
except Exception:  # pragma: no cover - dependency may be absent during static checks
    CannotConnectToWaapiException = Exception
    WaapiClient = None


class WaapiError(RuntimeError):
    pass


class MutatingStateUncertainError(WaapiError):
    pass


READ_ONLY_PROCEDURES = {
    "ak.wwise.core.getInfo",
    "ak.wwise.core.getProjectInfo",
    "ak.wwise.core.object.get",
    "ak.wwise.core.soundbank.getInclusions",
    "ak.wwise.core.object.getPropertyAndReferenceNames",
    "ak.wwise.core.switchContainer.getAssignments",
    "ak.wwise.core.transport.getList",
    "ak.wwise.core.transport.getState",
    "ak.soundengine.getState",
    "ak.soundengine.getSwitch",
}

EVENT_ACTION_TYPES = {"play": 1, "stop": 2, "pause": 7, "resume": 9, "break": 34}
IMPORT_SOUND_TYPES = {"Sound", "Sound Voice"}
ORIGINALS_SOUND_TYPES = {"SFX", "Voices"}


DEFAULT_WAAPI_CONNECT_TIMEOUT_SEC = 10.0
DEFAULT_WAAPI_CALL_TIMEOUT_SEC = 20.0


class WwiseWaapi:
    """Small WAAPI wrapper with no Qt dependency."""

    def __init__(self) -> None:
        self.client: Any | None = None
        self.connected = False
        self._lock = threading.RLock()
        # In-process RLock only: it serializes mutating plans (for example undo
        # groups) on this WwiseWaapi instance / MCP process. It is not a
        # cross-process lock and does not reject a second Wwise or MCP instance.
        self.apply_lock = threading.RLock()
        self._undo_group_open = False
        # Pre-images of mutations performed inside the open undo group. Used to
        # prove rollback, because cancelGroup succeeds even when it does not revert.
        self._undo_journal: list[dict[str, Any]] = []
        self._undo_unjournaled_mutations = False
        self._rollback_confirming = False
        self._client_executor: ThreadPoolExecutor | None = None
        self.call_timeout_sec = DEFAULT_WAAPI_CALL_TIMEOUT_SEC
        self.connect_timeout_sec = DEFAULT_WAAPI_CONNECT_TIMEOUT_SEC
        self._wamp_call_timed_out = False

    @staticmethod
    def _running_async_loop() -> bool:
        try:
            asyncio.get_running_loop()
            return True
        except RuntimeError:
            return False

    def _ensure_client_executor(self) -> ThreadPoolExecutor:
        if self._client_executor is None:
            self._client_executor = ThreadPoolExecutor(
                max_workers=1,
                thread_name_prefix="batchweaponiser-waapi",
            )
        return self._client_executor

    def _run_client_function(self, function: Any, args: tuple[Any, ...]) -> Any:
        # Always run waapi-client off the caller thread so a hung WAMP RPC can
        # time out. Official waapi-client has no per-call timeout; a blocked
        # RPC can occupy an official WAMP client slot (default max 5).
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            try:
                previous_loop = asyncio.get_event_loop()
            except RuntimeError:
                previous_loop = None
        try:
            return function(*args)
        finally:
            asyncio.set_event_loop(previous_loop)

    def _abandon_client_after_timeout(self) -> None:
        """Drop a WAMP client after a timeout without waiting on the hung RPC.

        The official call may still be running and occupying a WAMP slot.
        Do not reuse this client, do not kill Wwise, and do not replay a
        spent apply token. Official HTTP may still answer identity reads.
        """
        client = self.client
        executor = self._client_executor
        self.client = None
        self.connected = False
        self._wamp_call_timed_out = True
        self._client_executor = None
        if client is not None:
            closer = ThreadPoolExecutor(max_workers=1, thread_name_prefix="batchweaponiser-waapi-close")
            closer.submit(client.disconnect)
            closer.shutdown(wait=False, cancel_futures=False)
        if executor is not None:
            executor.shutdown(wait=False, cancel_futures=False)

    def _invoke_client(self, function: Any, *args: Any, timeout: float | None = None) -> Any:
        if timeout is None:
            timeout = self.call_timeout_sec
        future = self._ensure_client_executor().submit(self._run_client_function, function, args)
        try:
            return future.result(timeout=None if timeout is None or float(timeout) <= 0 else float(timeout))
        except FuturesTimeoutError as exc:
            self._abandon_client_after_timeout()
            raise TimeoutError(
                "WAAPI WAMP call timed out after " + str(timeout) + "s. "
                "The official WAMP request may still be running and occupying a client slot. "
                "Do not replay a spent apply token. Official HTTP may still work for identity reads."
            ) from exc

    @staticmethod
    def _construct_client() -> Any:
        # waapi-client 0.8 reuses asyncio.get_event_loop(). When constructed
        # from FastMCP's running loop, its own worker thread then tries to run
        # that already-running loop. Construction in our dedicated worker with
        # no current loop lets waapi-client create the loop it owns.
        asyncio.set_event_loop(None)
        return WaapiClient(allow_exception=True)

    def connect(self) -> dict[str, Any]:
        if WaapiClient is None:
            raise WaapiError("waapi-client is not installed. Run: pip install waapi-client")

        with self._lock:
            if self.connected and self.client is not None:
                # Health-check the existing connection. If the stale client's
                # getInfo fails, drop it and fall through to a fresh connect
                # instead of leaving connected=True with a dead client.
                try:
                    return self.get_info()
                except Exception:
                    try:
                        self._invoke_client(self.client.disconnect)
                    except Exception:
                        pass
                    self.client = None
                    self.connected = False
            try:
                # waapi-client otherwise logs WAMP business errors and returns
                # None, which can make failed mutations look successful.
                self._wamp_call_timed_out = False
                self.client = self._invoke_client(self._construct_client, timeout=self.connect_timeout_sec)
                info = self.call("ak.wwise.core.getInfo")
                self.connected = True
                return info or {}
            except CannotConnectToWaapiException as exc:
                self.client = None
                self.connected = False
                raise WaapiError(
                    "Cannot connect to Wwise. Open Wwise and enable WAAPI in "
                    "Project > User Preferences."
                ) from exc

    def disconnect(self) -> None:
        client_executor: ThreadPoolExecutor | None = None
        with self._lock:
            if self.client is not None:
                try:
                    self._invoke_client(self.client.disconnect)
                except Exception:
                    pass
            self.client = None
            self.connected = False
            self._undo_group_open = False
            self._undo_journal = []
            self._undo_unjournaled_mutations = False
            client_executor = self._client_executor
            self._client_executor = None
        if client_executor is not None:
            # A timed-out WAMP call may still be running on this executor.
            # Waiting would hang the caller; do not block disconnect on it.
            client_executor.shutdown(wait=not self._wamp_call_timed_out, cancel_futures=False)

    def ensure_connected(self) -> None:
        if not self.connected or self.client is None:
            self.connect()

    def call(self, procedure: str, args: dict[str, Any] | None = None, _allow_reconnect: bool = True) -> dict[str, Any] | None:
        with self._lock:
            self.ensure_connected_for_call(procedure)
            try:
                args = args or {}
                journal_entry: dict[str, Any] | None = None
                if self._undo_group_open:
                    journal_entry = self._capture_mutation_preimage(procedure, args)
                    if (
                        journal_entry is None
                        and procedure not in READ_ONLY_PROCEDURES
                        and procedure not in self._UNDO_CONTROL_PROCEDURES
                    ):
                        # A mutation we could not snapshot cannot be proven restored.
                        self._undo_unjournaled_mutations = True
                result = self._invoke_client(self.client.call, procedure, args)
                if result is None and not self._is_transport_alive():
                    raise ConnectionError("WAAPI transport closed without returning a response")
                if journal_entry is not None:
                    self._complete_mutation_journal(journal_entry, procedure, args, result)
                    self._undo_journal.append(journal_entry)
                return result
            except Exception as exc:
                # Only reconnect when the transport is actually dead. A business
                # error (bad property, invalid object, permission) leaves the
                # connection alive: we must NOT swap the client mid-undo-group,
                # or the executor would cancel the undo group on a different
                # client and the surfaced error would be the retry's, not the
                # real one. getInfo during reconnect must not recurse.
                transport_failed = not self._is_transport_alive() or self._is_transport_error(exc)
                if transport_failed and self._undo_group_open:
                    self.connected = False
                    self.client = None
                    self._undo_group_open = False
                    raise MutatingStateUncertainError(
                        f"WAAPI transport failed while an undo group was active [{procedure}]. "
                        "The transaction state is uncertain; inspect Wwise and undo manually if needed. "
                        f"Original error: {exc}"
                    ) from exc
                if self._rollback_confirming:
                    # A reconnect could attach to a different session and make
                    # missing objects look like a successful rollback.
                    raise WaapiError(f"WAAPI call failed [{procedure}]: {exc}") from exc
                if _allow_reconnect and procedure != "ak.wwise.core.getInfo" and transport_failed:
                    self.connected = False
                    self.client = None
                    if procedure in READ_ONLY_PROCEDURES and self._wamp_call_timed_out:
                        raise WaapiError(f"WAAPI call failed [{procedure}]: {exc}") from exc
                    if procedure in READ_ONLY_PROCEDURES:
                        try:
                            self.connect()
                        except Exception:
                            raise WaapiError(f"WAAPI call failed [{procedure}]: {exc}") from exc
                        return self.call(procedure, args, _allow_reconnect=False)
                    raise MutatingStateUncertainError(
                        f"WAAPI transport failed during mutating call [{procedure}]. "
                        "The result is uncertain; inspect Wwise and undo manually if needed. "
                        f"Original error: {exc}"
                    ) from exc
                raise WaapiError(f"WAAPI call failed [{procedure}]: {exc}") from exc

    def _is_transport_alive(self) -> bool:
        client = self.client
        if client is None:
            return False
        is_connected = getattr(client, "is_connected", None)
        if callable(is_connected):
            try:
                return bool(is_connected())
            except Exception:
                return False
        # Unknown client (e.g. a test double): assume alive so we do not
        # reconnect on ordinary business errors.
        return True

    @staticmethod
    def _is_transport_error(exc: Exception) -> bool:
        if isinstance(exc, (ConnectionError, TimeoutError, BrokenPipeError, ConnectionResetError, ConnectionAbortedError)):
            return True
        text = str(exc).lower()
        return any(
            marker in text
            for marker in (
                "connection lost",
                "connection reset",
                "connection closed",
                "connection aborted",
                "broken pipe",
                "timed out",
                "websocket connection closed",
                "websocket connection is closed",
                "socket is closed",
                "socket closed",
                "failed to connect",
                "connection refused",
                "cannot connect to waapi",
            )
        )

    def try_call(self, procedure: str, args: dict[str, Any] | None = None) -> dict[str, Any] | None:
        try:
            return self.call(procedure, args)
        except Exception:
            return None

    def ensure_connected_for_call(self, procedure: str) -> None:
        if procedure == "ak.wwise.core.getInfo" and self.client is not None:
            return
        if not self.connected or self.client is None:
            self.connect()

    def get_info(self) -> dict[str, Any]:
        return self.call("ak.wwise.core.getInfo") or {}

    def get_project_identity(self) -> dict[str, Any]:
        """Official live project path and name from ak.wwise.core.getProjectInfo."""
        self.ensure_connected()
        project = self.try_call("ak.wwise.core.getProjectInfo") or {}
        if not isinstance(project, dict):
            project = {}
        path = str(project.get("path") or "").strip()
        name = str(project.get("name") or "").strip()
        if not path:
            raise WaapiError(
                "Wwise project path is unavailable from ak.wwise.core.getProjectInfo."
            )
        return {"project_path": path, "project_name": name, "raw": project}

    def get_version_year(self) -> int:
        info = self.get_info()
        version = info.get("version", {})
        try:
            return int(version.get("year") or 0)
        except (TypeError, ValueError):
            return 0

    def get_object(
        self,
        object_ref: str,
        return_fields: list[str] | None = None,
        select: list[str] | None = None,
    ) -> dict[str, Any] | None:
        if not str(object_ref or "").strip():
            return None
        from_clause = {"path": [object_ref]} if object_ref.startswith("\\") else {"id": [object_ref]}
        args: dict[str, Any] = {
            "from": from_clause,
            "options": {"return": return_fields or ["id", "name", "type", "path"]},
        }
        if select:
            args["transform"] = [{"select": select}]
        try:
            result = self.call("ak.wwise.core.object.get", args) or {}
        except WaapiError as exc:
            if self._is_unknown_object_error(exc):
                return None
            raise
        values = result.get("return") or []
        return values[0] if values else None

    @staticmethod
    def _is_unknown_object_error(exc: Exception) -> bool:
        text = str(exc).lower()
        return any(
            marker in text
            for marker in (
                "ak.wwise.query.unknown_object",
                "from path cannot be resolved",
                "from id cannot be resolved",
                "from id object is unknown",
                "object id '",
            )
        )

    def get_children(self, object_ref: str) -> list[dict[str, Any]]:
        args = {
            "from": {"path": [object_ref]} if object_ref.startswith("\\") else {"id": [object_ref]},
            "transform": [{"select": ["children"]}],
            "options": {
                "return": ["id", "name", "type", "path", "@RandomOrSequence", "@Weight"]
            },
        }
        result = self.call("ak.wwise.core.object.get", args) or {}
        return list(result.get("return") or [])

    def resolve_object_id(self, object_ref: str) -> str | None:
        if not object_ref:
            return None
        obj = self.get_object(object_ref, ["id"])
        if obj:
            return obj.get("id")
        if object_ref.startswith("{") and object_ref.endswith("}"):
            return object_ref
        return None

    def create_object(
        self,
        parent: str,
        object_type: str,
        name: str,
        on_name_conflict: str = "merge",
        properties: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        args: dict[str, Any] = {
            "parent": parent,
            "type": object_type,
            "name": name,
            "onNameConflict": on_name_conflict,
        }
        for key, value in (properties or {}).items():
            args[f"@{key}" if not key.startswith("@") else key] = value
        result = self.call("ak.wwise.core.object.create", args) or {}
        if "id" not in result:
            raise WaapiError(f"Failed to create {object_type}: {name}")
        return result

    def import_audio(
        self,
        audio_file: str,
        import_location: str,
        object_name: str | None = None,
        sound_type: str = "Sound",
        language: str = "SFX",
    ) -> dict[str, Any]:
        if sound_type not in IMPORT_SOUND_TYPES:
            raise WaapiError(f"Unsupported sound_type: {sound_type}")
        if not Path(audio_file).is_file():
            raise WaapiError(f"Audio file does not exist: {audio_file}")
        name = object_name or Path(audio_file).stem
        type_tag = "<Sound Voice>" if sound_type == "Sound Voice" else "<Sound>"
        import_language = language if sound_type == "Sound Voice" else "SFX"
        args = {
            "importOperation": "useExisting",
            "default": {"importLanguage": import_language},
            "imports": [
                {
                    "audioFile": audio_file.replace("/", "\\"),
                    "objectPath": f"{import_location}\\{type_tag}{name}",
                }
            ],
        }
        result = self.call("ak.wwise.core.audio.import", args) or {}
        objects = result.get("objects") or []
        if not objects:
            raise WaapiError(f"Failed to import audio: {audio_file}")
        return objects[0]

    def create_event(
        self,
        event_name: str,
        event_parent: str,
        target: str,
        action_type: str = "play",
        on_name_conflict: str = "replace",
        action_properties: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if action_type not in EVENT_ACTION_TYPES:
            raise WaapiError(f"Unsupported event action_type: {action_type}")
        event = self.create_object(event_parent, "Event", event_name, on_name_conflict)
        action = self.create_object(
            event["id"],
            "Action",
            "",
            "merge",
            {"ActionType": EVENT_ACTION_TYPES[action_type]},
        )
        target_id = self.resolve_object_id(target) or target
        self.set_reference(action["id"], "Target", target_id)
        for name, value in (action_properties or {}).items():
            self.set_property(action["id"], name, value)
        event["action_id"] = action["id"]
        event["target"] = target_id
        return event

    def set_name(self, target: str, new_name: str) -> dict[str, Any]:
        object_id = self.resolve_object_id(target) or target
        return self.call("ak.wwise.core.object.setName", {"object": object_id, "value": new_name}) or {}

    def move_object(self, target: str, new_parent: str) -> dict[str, Any]:
        object_id = self.resolve_object_id(target) or target
        parent_id = self.resolve_object_id(new_parent) or new_parent
        return self.call(
            "ak.wwise.core.object.move",
            {"object": object_id, "parent": parent_id, "onNameConflict": "fail"},
        ) or {}

    def count_descendants_by_type(self, object_ref: str) -> dict[str, Any]:
        args = {
            "from": {"path": [object_ref]} if object_ref.startswith("\\") else {"id": [object_ref]},
            "transform": [{"select": ["descendants"]}],
            "options": {"return": ["id", "name", "type", "path", "@IsVoice"]},
        }
        is_voice_available = True
        try:
            result = self.call("ak.wwise.core.object.get", args) or {}
        except Exception as exc:
            if self._is_unknown_object_error(exc):
                return {"__target_exists__": False, "__is_voice_available__": True}
            if not self._is_return_field_fallback_error(exc, "@IsVoice"):
                raise
            is_voice_available = False
            args["options"] = {"return": ["id", "name", "type", "path"]}
            result = self.call("ak.wwise.core.object.get", args) or {}
        counts: dict[str, int] = {}
        for item in result.get("return", []):
            object_type = item.get("type")
            if not object_type:
                continue
            counts[object_type] = counts.get(object_type, 0) + 1
            if object_type == "Sound" and "@IsVoice" in item:
                sound_kind = "Sound Voice" if item.get("@IsVoice") else "Sound SFX"
                counts[sound_kind] = counts.get(sound_kind, 0) + 1
        counts["__is_voice_available__"] = is_voice_available
        return counts

    @staticmethod
    def _is_return_field_fallback_error(exc: Exception, field_name: str) -> bool:
        text = str(exc).lower()
        field = field_name.lower().lstrip("@")
        return (
            field in text
            and any(word in text for word in ("return", "field", "property", "option"))
            and any(
                marker in text
                for marker in (
                    "invalid",
                    "unknown",
                    "unsupported",
                    "not supported",
                    "unrecognized",
                    "not found",
                    "cannot",
                    "can't",
                )
            )
        )

    def verify_object_exists(self, object_ref: str) -> dict[str, Any]:
        obj = self.get_object(object_ref, ["id", "name", "type", "path"])
        return {"target": object_ref, "exists": obj is not None, "object": obj}

    def verify_object_properties(
        self,
        object_ref: str,
        expected: dict[str, Any],
    ) -> dict[str, Any]:
        fields = ["id", "name", "type", "path"] + [f"@{name.lstrip('@')}" for name in expected]
        obj = self.get_object(object_ref, fields) or {}
        checked: list[dict[str, Any]] = []
        mismatches: list[dict[str, Any]] = []
        for name, want in expected.items():
            key = f"@{name.lstrip('@')}"
            actual = obj.get(key)
            ok = actual == want
            checked.append({"property": name, "expected": want, "actual": actual})
            if not ok:
                mismatches.append({"property": name, "expected": want, "actual": actual})
        return {
            "target": object_ref,
            "exists": bool(obj),
            "checked": checked,
            "mismatches": mismatches,
        }

    def verify_event_action(
        self,
        event_ref: str,
        expected_action_type: int | None = None,
        expected_target: str | None = None,
        expected_target_ref: str | None = None,
        expected_action_properties: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        property_names = list((expected_action_properties or {}).keys())
        try:
            result = self.call(
                "ak.wwise.core.object.get",
                {
                    "from": {"path": [event_ref]} if event_ref.startswith("\\") else {"id": [event_ref]},
                    "transform": [{"select": ["descendants"]}],
                    "options": {
                        "return": ["id", "name", "type", "path", "@ActionType", "@Target"]
                        + [f"@{name.lstrip('@')}" for name in property_names]
                    },
                },
            ) or {}
        except WaapiError as exc:
            if not self._is_unknown_object_error(exc):
                raise
            return {
                "event": event_ref,
                "action_count": 0,
                "mismatches": [{"property": "event", "expected": "exists", "actual": "missing"}],
            }
        actions = [item for item in result.get("return", []) if item.get("type") == "Action"]
        mismatches: list[dict[str, Any]] = []
        if not actions:
            mismatches.append({"property": "action", "expected": "exactly one", "actual": "none"})
        elif len(actions) > 1:
            mismatches.append({"property": "action", "expected": "exactly one", "actual": f"{len(actions)}"})
        else:
            action = actions[0]
            if expected_action_type is not None and action.get("@ActionType") != expected_action_type:
                mismatches.append(
                    {"property": "ActionType", "expected": expected_action_type, "actual": action.get("@ActionType")}
                )
            target = action.get("@Target") or {}
            target_name = target.get("name") if isinstance(target, dict) else target
            target_id = target.get("id") if isinstance(target, dict) else target
            if expected_target is not None and target_name != expected_target:
                mismatches.append(
                    {"property": "Target", "expected": expected_target, "actual": target_name}
                )
            if expected_target_ref is not None:
                expected_target_id = self.resolve_object_id(expected_target_ref) or expected_target_ref
                if target_id != expected_target_id:
                    mismatches.append(
                        {"property": "TargetId", "expected": expected_target_id, "actual": target_id}
                    )
            for name, expected_value in (expected_action_properties or {}).items():
                key = f"@{name.lstrip('@')}"
                actual_value = action.get(key)
                if actual_value != expected_value:
                    mismatches.append(
                        {"property": name, "expected": expected_value, "actual": actual_value}
                    )
        return {
            "event": event_ref,
            "action_count": len(actions),
            "mismatches": mismatches,
        }

    def verify_soundbank_inclusion(
        self,
        soundbank_ref: str,
        object_ref: str,
        filters: list[str] | None = None,
    ) -> dict[str, Any]:
        bank_id = self.resolve_object_id(soundbank_ref) or soundbank_ref
        obj_id = self.resolve_object_id(object_ref) or object_ref
        expected_filters = filters or ["events", "structures", "media"]
        try:
            inclusions = self.call("ak.wwise.core.soundbank.getInclusions", {"soundbank": bank_id}) or {}
        except WaapiError as exc:
            if not self._is_unknown_object_error(exc):
                raise
            return {
                "soundbank": soundbank_ref,
                "object": object_ref,
                "filters": expected_filters,
                "matched": False,
                "mismatches": [{"expected": "SoundBank exists", "actual": "missing"}],
            }
        items = inclusions.get("inclusions", [])
        expected_filter_set = set(expected_filters)
        matched = []
        for item in items:
            raw_object = item.get("object")
            item_object_id = raw_object.get("id") if isinstance(raw_object, dict) else raw_object
            raw_filter = item.get("filter") or []
            if item_object_id == obj_id and set(raw_filter) == expected_filter_set:
                matched.append(item)
        return {
            "soundbank": soundbank_ref,
            "object": object_ref,
            "filters": expected_filters,
            "matched": bool(matched),
            "mismatches": [] if matched else [{"expected": f"inclusion {expected_filters}", "actual": "missing"}],
        }

    def set_property(self, target: str, property_name: str, value: Any) -> dict[str, Any]:
        object_id = self.resolve_object_id(target) or target
        return self.call(
            "ak.wwise.core.object.setProperty",
            {"object": object_id, "property": property_name.lstrip("@"), "value": value},
        ) or {}

    def set_reference(self, target: str, reference_name: str, value: str) -> dict[str, Any]:
        object_id = self.resolve_object_id(target) or target
        value_id = self.resolve_object_id(value) or value
        return self.call(
            "ak.wwise.core.object.setReference",
            {"object": object_id, "reference": reference_name.lstrip("@"), "value": value_id},
        ) or {}

    def create_soundbank(
        self,
        bank_name: str,
        bank_parent: str = "\\SoundBanks\\Default Work Unit",
        on_name_conflict: str = "merge",
    ) -> dict[str, Any]:
        return self.create_object(bank_parent, "SoundBank", bank_name, on_name_conflict)

    def add_to_soundbank(
        self,
        soundbank: str,
        object_refs: list[str],
        filters: list[str] | None = None,
    ) -> dict[str, Any]:
        if not isinstance(object_refs, list) or not object_refs or not all(
            isinstance(ref, str) and ref for ref in object_refs
        ):
            raise WaapiError("object_refs must be a non-empty list of Wwise object references")
        if filters is not None and (
            not isinstance(filters, list)
            or not filters
            or not all(isinstance(item, str) and item for item in filters)
        ):
            raise WaapiError("filters must be a non-empty list of strings")
        bank_id = self.resolve_object_id(soundbank) or soundbank
        resolved = [self.resolve_object_id(ref) or ref for ref in object_refs]
        args = {
            "soundbank": bank_id,
            "operation": "add",
            "inclusions": [
                {"object": object_id, "filter": filters or ["events", "structures", "media"]}
                for object_id in resolved
            ],
        }
        return self.call("ak.wwise.core.soundbank.setInclusions", args) or {}

    # Official 2025.1.6 cancelGroup argument: undo defaults to false and does
    # not revert operations performed since beginGroup. The product must pass
    # undo=true and then prove official object state was restored.
    _UNDO_CONTROL_PROCEDURES = {
        "ak.wwise.core.undo.beginGroup",
        "ak.wwise.core.undo.endGroup",
        "ak.wwise.core.undo.cancelGroup",
        "ak.wwise.core.undo.undo",
    }
    _JOURNALED_MUTATIONS = {
        "ak.wwise.core.object.create",
        "ak.wwise.core.audio.import",
        "ak.wwise.core.object.setName",
        "ak.wwise.core.object.setProperty",
        "ak.wwise.core.object.setReference",
        "ak.wwise.core.object.move",
        "ak.wwise.core.object.pasteProperties",
        "ak.wwise.core.object.delete",
        "ak.wwise.core.object.copy",
        "ak.wwise.core.object.set",
        "ak.wwise.core.object.setStateGroups",
        "ak.wwise.core.object.setStateProperties",
        "ak.wwise.core.gameParameter.setRange",
        "ak.wwise.core.switchContainer.addAssignment",
        "ak.wwise.core.switchContainer.removeAssignment",
        "ak.wwise.core.soundbank.setInclusions",
    }

    def begin_undo_group(self) -> None:
        with self._lock:
            if self._undo_group_open:
                raise WaapiError("A Wwise undo group is already active on this connection.")
            self._undo_journal = []
            self._undo_unjournaled_mutations = False
            self.call("ak.wwise.core.undo.beginGroup")
            self._undo_group_open = True

    def end_undo_group(self, display_name: str) -> None:
        with self._lock:
            try:
                self.call("ak.wwise.core.undo.endGroup", {"displayName": display_name})
            except Exception:
                # Do not reuse a client that may still own a half-open group.
                self.disconnect()
                raise
            self._undo_group_open = False
            self._undo_journal = []
            self._undo_unjournaled_mutations = False

    def cancel_undo_group(self) -> bool:
        """Cancel the open group and confirm official state was restored.

        Returns True only when cancelGroup(undo=true) succeeds *and* every
        journaled mutation is proven restored. API success alone is not
        confirmation: official cancelGroup defaults to undo=false and still
        returns success while leaving creates, property edits, renames, moves,
        references and inclusions in place.
        """
        with self._lock:
            if not self._undo_group_open:
                # Calling cancelGroup with no group of ours could close or
                # undo a different group. Recovery is not confirmed.
                return False
            journal = list(self._undo_journal)
            unjournaled = self._undo_unjournaled_mutations
            try:
                # Official argument: without undo=true, operations are kept.
                self.call("ak.wwise.core.undo.cancelGroup", {"undo": True})
                self._undo_group_open = False
            except Exception:
                # Avoid carrying an unresolved group into the next plan.
                self.disconnect()
                return False
            try:
                # An empty journal is confirmation only when no unjournaled
                # mutations occurred. Otherwise cancel would be a vacuous true.
                confirmed = (not unjournaled) and self._journal_restored(journal)
            except Exception:
                self._undo_journal = []
                self._undo_unjournaled_mutations = False
                return False
            self._undo_journal = []
            self._undo_unjournaled_mutations = False
            return bool(confirmed)

    def _capture_mutation_preimage(self, procedure: str, args: dict[str, Any]) -> dict[str, Any] | None:
        if procedure not in self._JOURNALED_MUTATIONS:
            return None
        try:
            if procedure in {"ak.wwise.core.object.create", "ak.wwise.core.object.copy"}:
                entry = {"kind": "created", "procedure": procedure}
                if procedure.endswith(".create") and args.get("type") == "Event" and args.get("children"):
                    entry["action_count"] = len(args["children"])
                return entry
            if procedure == "ak.wwise.core.audio.import":
                before, listed = self._try_list_originals_files()
                entry = {"kind": "created", "procedure": procedure, "originals_listed": listed}
                if listed:
                    entry["originals_before"] = before
                else:
                    # Import copies media into Originals; if we cannot snapshot
                    # that side effect, recovery cannot be confirmed.
                    entry["kind"] = "unverified"
                    entry["reason"] = "originals_unlisted"
                return entry
            if procedure == "ak.wwise.core.object.setName":
                target = args.get("object")
                obj = self.get_object(str(target), ["id", "name", "path"]) if target else None
                if not obj or not obj.get("id"):
                    return {"kind": "unverified", "procedure": procedure, "reason": "missing_preimage"}
                return {"kind": "name", "procedure": procedure, "id": obj["id"], "before": {"name": obj.get("name"), "path": obj.get("path")}}
            if procedure == "ak.wwise.core.object.move":
                target = args.get("object")
                obj = self.get_object(str(target), ["id", "name", "path", "parent"]) if target else None
                if not obj or not obj.get("id"):
                    return {"kind": "unverified", "procedure": procedure, "reason": "missing_preimage"}
                return {"kind": "move", "procedure": procedure, "id": obj["id"], "before": {"path": obj.get("path"), "parent": self._reference_id(obj.get("parent"))}}
            if procedure == "ak.wwise.core.object.setProperty":
                target = args.get("object")
                prop = str(args.get("property") or "").lstrip("@")
                fields = ["id", "name", "path", f"@{prop}"] if prop else ["id", "name", "path"]
                obj = self.get_object(str(target), fields) if target else None
                if not obj or not obj.get("id") or not prop:
                    return {"kind": "unverified", "procedure": procedure, "reason": "missing_preimage"}
                return {"kind": "property", "procedure": procedure, "id": obj["id"], "property": prop, "before": obj.get(f"@{prop}")}
            if procedure == "ak.wwise.core.object.setReference":
                target = args.get("object")
                ref = str(args.get("reference") or "").lstrip("@")
                fields = ["id", "name", "path", f"@{ref}"] if ref else ["id", "name", "path"]
                obj = self.get_object(str(target), fields) if target else None
                if not obj or not obj.get("id") or not ref:
                    return {"kind": "unverified", "procedure": procedure, "reason": "missing_preimage"}
                return {"kind": "reference", "procedure": procedure, "id": obj["id"], "reference": ref, "before": self._reference_id(obj.get(f"@{ref}"))}
            if procedure in {
                "ak.wwise.core.object.set",
                "ak.wwise.core.object.setStateGroups",
                "ak.wwise.core.object.setStateProperties",
                "ak.wwise.core.gameParameter.setRange",
            }:
                targets: list[str] = []
                if procedure == "ak.wwise.core.object.set":
                    for item in args.get("objects") or []:
                        if isinstance(item, dict) and item.get("object"):
                            targets.append(str(item["object"]))
                elif args.get("object"):
                    targets.append(str(args.get("object")))
                snapshots = []
                for target in targets:
                    snap = self._snapshot_object_state(target)
                    if not snap or not snap.get("id"):
                        return {"kind": "unverified", "procedure": procedure, "reason": "missing_preimage"}
                    # Official list accessors needed for RTPC first-state.
                    extra = self.get_object(
                        str(snap["id"]),
                        [
                            "id",
                            "@RTPC",
                            "@SwitchGroupOrStateGroup",
                            "@DefaultSwitchOrState",
                            "@Min",
                            "@Max",
                            "stateGroups",
                            "stateProperties",
                            "customStates",
                        ],
                    ) or {}
                    snap.update(self._authoring_list_accessors(extra))
                    snapshots.append(snap)
                if not snapshots:
                    return {"kind": "unverified", "procedure": procedure, "reason": "missing_preimage"}
                return {"kind": "snapshot", "procedure": procedure, "before": snapshots}
            if procedure in {
                "ak.wwise.core.switchContainer.addAssignment",
                "ak.wwise.core.switchContainer.removeAssignment",
            }:
                child = self.get_object(str(args.get("child") or ""), ["id", "parent", "path"]) if args.get("child") else None
                parent = (child or {}).get("parent") if isinstance(child, dict) else None
                if isinstance(parent, list):
                    parent = parent[0] if parent else None
                container_id = parent.get("id") if isinstance(parent, dict) else parent
                if not container_id:
                    return {"kind": "unverified", "procedure": procedure, "reason": "missing_preimage"}
                raw = self.call("ak.wwise.core.switchContainer.getAssignments", {"id": container_id}) or {}
                if isinstance(raw, list):
                    before = list(raw)
                elif isinstance(raw, dict):
                    before = list(raw.get("return") or [])
                else:
                    before = []
                return {
                    "kind": "assignments",
                    "procedure": procedure,
                    "id": str(container_id),
                    "before": before,
                }
            if procedure == "ak.wwise.core.soundbank.setInclusions":
                bank = args.get("soundbank")
                if not bank:
                    return {"kind": "unverified", "procedure": procedure, "reason": "missing_preimage"}
                raw = self.call("ak.wwise.core.soundbank.getInclusions", {"soundbank": bank}) or {}
                return {"kind": "inclusions", "procedure": procedure, "id": str(bank), "before": self._normalize_inclusions(raw)}
            if procedure == "ak.wwise.core.object.pasteProperties":
                targets = list(args.get("targets") or [])
                source = args.get("source")
                if source and not targets:
                    targets = [source]
                snapshots = []
                for target in targets:
                    snap = self._snapshot_object_state(str(target))
                    if not snap or not snap.get("id"):
                        return {"kind": "unverified", "procedure": procedure, "reason": "missing_preimage"}
                    snapshots.append(snap)
                if not snapshots:
                    return {"kind": "unverified", "procedure": procedure, "reason": "missing_preimage"}
                return {"kind": "snapshot", "procedure": procedure, "before": snapshots}
            if procedure == "ak.wwise.core.object.delete":
                target = args.get("object")
                obj = self.get_object(str(target), ["id", "name", "type", "path", "parent"]) if target else None
                if not obj or not obj.get("id"):
                    return {"kind": "unverified", "procedure": procedure, "reason": "missing_preimage"}
                try:
                    descendant_args = {
                        "from": {"id": [obj["id"]]},
                        "transform": [{"select": ["descendants"]}],
                        "options": {"return": ["id", "name", "type", "path", "parent"]},
                    }
                    raw = self.call("ak.wwise.core.object.get", descendant_args) or {}
                    descendants = [dict(item) for item in raw.get("return") or [] if isinstance(item, dict) and item.get("id")]
                except Exception:
                    return {"kind": "unverified", "procedure": procedure, "reason": "delete_scope_unresolved", "before": obj}
                return {
                    "kind": "deleted",
                    "procedure": procedure,
                    "id": obj["id"],
                    "before": obj,
                    "descendants": descendants,
                }
        except Exception as exc:
            return {"kind": "unverified", "procedure": procedure, "reason": f"preimage_error:{exc}"}
        return {"kind": "unverified", "procedure": procedure, "reason": "unhandled"}

    def _complete_mutation_journal(
        self,
        entry: dict[str, Any],
        procedure: str,
        args: dict[str, Any],
        result: dict[str, Any] | None,
    ) -> None:
        if entry.get("kind") not in {"created"}:
            return
        ids: list[str] = []
        if isinstance(result, dict):
            if result.get("id"):
                ids.append(str(result["id"]))
            for item in result.get("objects") or []:
                if isinstance(item, dict) and item.get("id"):
                    ids.append(str(item["id"]))
        if "action_count" in entry:
            children = result.get("children") if isinstance(result, dict) else None
            if not isinstance(children, list) or len(children) != entry["action_count"] or any(
                not isinstance(child, dict) or not child.get("id") for child in children
            ):
                entry.update(kind="unverified", reason="event_create_without_complete_action_ids")
                return
            ids.extend(str(child["id"]) for child in children)
        entry["ids"] = ids
        if not ids:
            entry["kind"] = "unverified"
            entry["reason"] = "create_without_id"
            return
        if entry.get("procedure") == "ak.wwise.core.audio.import" and entry.get("originals_listed"):
            after, listed = self._try_list_originals_files()
            if not listed:
                entry["kind"] = "unverified"
                entry["reason"] = "originals_unlisted_after"
                return
            entry["originals_new"] = sorted(after - set(entry.get("originals_before") or []))

    def _journal_restored(self, journal: list[dict[str, Any]]) -> bool:
        # Group cancel reverts *all* mutations to the pre-begin state. Later
        # preimages in the same group include earlier ops (rename then move)
        # and must not be used as the expected restored state. Fold to the
        # first preimage per field, then prove that official state.
        created_ids: set[str] = set()
        baselines: dict[str, dict[str, Any]] = {}
        snapshots: list[dict[str, Any]] = []
        deletes: list[dict[str, Any]] = []
        for entry in journal:
            kind = entry.get("kind")
            if kind == "unverified":
                return False
            if kind == "created":
                ids = entry.get("ids") or []
                if not ids:
                    return False
                created_ids.update(str(item) for item in ids)
                continue
            if kind == "snapshot":
                snapshots.extend(entry.get("before") or [])
                continue
            if kind == "deleted":
                deletes.append(entry)
                continue
            object_id = str(entry.get("id") or "")
            if not object_id:
                return False
            base = baselines.setdefault(object_id, {"id": object_id})
            before = entry.get("before")
            if kind == "name" and isinstance(before, dict):
                base.setdefault("name", before.get("name"))
                base.setdefault("path", before.get("path"))
            elif kind == "move" and isinstance(before, dict):
                base.setdefault("path", before.get("path"))
                base.setdefault("parent", before.get("parent"))
            elif kind == "property":
                props = base.setdefault("properties", {})
                props.setdefault(entry.get("property"), before)
            elif kind == "reference":
                refs = base.setdefault("references", {})
                refs.setdefault(entry.get("reference"), before)
            elif kind == "inclusions":
                base.setdefault("inclusions", before)
            elif kind == "assignments":
                base.setdefault("assignments", before)
            else:
                return False

        previous = self._rollback_confirming
        self._rollback_confirming = True
        try:
            leftover_files: list[str] = []
            for entry in journal:
                leftover_files.extend(entry.get("originals_new") or [])
            for object_id in created_ids:
                if self.get_object(object_id, ["id"]) is not None:
                    return False
            for file_path in leftover_files:
                if Path(file_path).is_file():
                    # Authoring object may be gone while the imported wav remains.
                    return False
            for object_id, base in baselines.items():
                if object_id in created_ids:
                    continue
                if not self._baseline_restored(object_id, base):
                    return False
            for snap in snapshots:
                object_id = str(snap.get("id") or "")
                if object_id in created_ids:
                    continue
                current = self._snapshot_object_state(object_id or str(snap.get("path") or ""))
                if not current:
                    return False
                for key, want in snap.items():
                    if not self._values_equal(current.get(key), want):
                        return False
            for entry in deletes:
                before = entry.get("before") or {}
                object_id = str(entry.get("id") or "")
                obj = self.get_object(object_id, ["id", "name", "type", "path", "parent"])
                if not obj or not self._values_equal(obj.get("name"), before.get("name")) or not self._values_equal(obj.get("path"), before.get("path")):
                    return False
                for child in entry.get("descendants") or []:
                    child_id = str(child.get("id") or "")
                    restored = self.get_object(child_id, ["id", "name", "type", "path", "parent"])
                    if not restored or not self._values_equal(restored.get("name"), child.get("name")) or not self._values_equal(restored.get("path"), child.get("path")):
                        return False
            return True
        finally:
            self._rollback_confirming = previous

    def _baseline_restored(self, object_id: str, base: dict[str, Any]) -> bool:
        fields = ["id", "name", "path", "parent"]
        for prop in (base.get("properties") or {}):
            fields.append(f"@{prop}")
        for ref in (base.get("references") or {}):
            fields.append(f"@{ref}")
        obj = self.get_object(object_id, fields)
        if obj is None:
            return False
        if "name" in base and not self._values_equal(obj.get("name"), base.get("name")):
            return False
        if "path" in base and not self._values_equal(obj.get("path"), base.get("path")):
            return False
        if "parent" in base and not self._values_equal(self._reference_id(obj.get("parent")), base.get("parent")):
            return False
        for prop, want in (base.get("properties") or {}).items():
            if not self._values_equal(obj.get(f"@{prop}"), want):
                return False
        for ref, want in (base.get("references") or {}).items():
            if not self._values_equal(self._reference_id(obj.get(f"@{ref}")), want):
                return False
        if "inclusions" in base:
            try:
                raw = self.call("ak.wwise.core.soundbank.getInclusions", {"soundbank": object_id}) or {}
            except WaapiError as exc:
                if self._is_unknown_object_error(exc):
                    return False
                raise
            if self._normalize_inclusions(raw) != (base.get("inclusions") or set()):
                return False
        if "assignments" in base:
            raw = self.call("ak.wwise.core.switchContainer.getAssignments", {"id": object_id}) or {}
            current = list(raw.get("return") or [])
            want = list(base.get("assignments") or [])
            def _pair(item):
                if not isinstance(item, dict):
                    return ("", "")
                child = item.get("child")
                state = item.get("stateOrSwitch")
                child_id = child.get("id") if isinstance(child, dict) else child
                state_id = state.get("id") if isinstance(state, dict) else state
                return (str(child_id or ""), str(state_id or ""))
            return sorted(_pair(item) for item in current) == sorted(_pair(item) for item in want)
        return True

    def _journal_entry_restored(self, entry: dict[str, Any], created_ids: set[str]) -> bool:
        kind = entry.get("kind")
        if kind == "unverified":
            return False
        if kind == "created":
            ids = entry.get("ids") or []
            if not ids:
                return False
            return all(self.get_object(object_id, ["id"]) is None for object_id in ids)
        object_id = str(entry.get("id") or "")
        if kind in {"name", "move", "property", "reference", "inclusions", "deleted"} and not object_id:
            return False
        if kind == "deleted":
            obj = self.get_object(object_id, ["id", "name", "type", "path", "parent"])
            return bool(obj) and self._values_equal(obj.get("name"), (entry.get("before") or {}).get("name")) and self._values_equal(obj.get("path"), (entry.get("before") or {}).get("path"))
        if kind in {"name", "move", "property", "reference"}:
            fields = ["id", "name", "path", "parent"]
            if kind == "property":
                fields.append(f"@{entry['property']}")
            if kind == "reference":
                fields.append(f"@{entry['reference']}")
            obj = self.get_object(object_id, fields)
            if obj is None:
                # An object created in this same group should disappear.
                return object_id in created_ids
            before = entry.get("before")
            if kind == "name":
                return self._values_equal(obj.get("name"), before.get("name")) and self._values_equal(obj.get("path"), before.get("path"))
            if kind == "move":
                return self._values_equal(obj.get("path"), before.get("path")) and self._values_equal(self._reference_id(obj.get("parent")), before.get("parent"))
            if kind == "property":
                return self._values_equal(obj.get(f"@{entry['property']}"), before)
            if kind == "reference":
                return self._values_equal(self._reference_id(obj.get(f"@{entry['reference']}")), before)
        if kind == "inclusions":
            try:
                raw = self.call("ak.wwise.core.soundbank.getInclusions", {"soundbank": object_id}) or {}
            except WaapiError as exc:
                if self._is_unknown_object_error(exc):
                    return object_id in created_ids
                raise
            return self._normalize_inclusions(raw) == (entry.get("before") or set())
        if kind == "snapshot":
            for before in entry.get("before") or []:
                current = self._snapshot_object_state(str(before.get("id") or before.get("path") or ""))
                if not current:
                    if before.get("id") in created_ids:
                        continue
                    return False
                for key, want in before.items():
                    if not self._values_equal(current.get(key), want):
                        return False
            return True
        return False

    def _snapshot_object_state(self, object_ref: str) -> dict[str, Any] | None:
        obj = self.get_object(object_ref, ["id", "name", "type", "path", "parent"])
        if not obj or not obj.get("id"):
            return None
        names: list[str] = []
        try:
            raw = self.call("ak.wwise.core.object.getPropertyAndReferenceNames", {"object": obj["id"]}) or {}
            names = self._property_names_from(raw)
        except Exception:
            names = ["Volume", "OutputBus"]
        fields = [f"@{name.lstrip('@')}" for name in names if name]
        if fields:
            detailed = self.get_object(obj["id"], ["id", "name", "type", "path", "parent", *fields]) or obj
        else:
            detailed = obj
        snap: dict[str, Any] = {
            "id": detailed.get("id"),
            "name": detailed.get("name"),
            "type": detailed.get("type"),
            "path": detailed.get("path"),
            "parent": self._reference_id(detailed.get("parent")),
        }
        for key, value in detailed.items():
            if key.startswith("@"):
                snap[key] = self._reference_id(value) if isinstance(value, dict) else value
        extra = self.get_object(
            str(snap["id"]),
            ["id", "@RTPC", "@SwitchGroupOrStateGroup", "@DefaultSwitchOrState", "stateGroups", "stateProperties", "customStates"],
        ) or {}
        snap.update(self._authoring_list_accessors(extra))
        return snap

    @classmethod
    def _authoring_list_accessors(cls, raw: dict[str, Any] | None) -> dict[str, Any]:
        """Official list/reference accessors used as first-state, not raw generated RTPC ids."""

        data = raw or {}
        out: dict[str, Any] = {}
        if "stateGroups" in data:
            groups = []
            for item in data.get("stateGroups") or []:
                if isinstance(item, dict):
                    groups.append({"id": item.get("id"), "name": item.get("name")})
                elif item:
                    groups.append({"id": item})
            out["stateGroups"] = sorted(groups, key=lambda item: str(item.get("id") or ""))
        if "stateProperties" in data:
            out["stateProperties"] = sorted(str(item) for item in (data.get("stateProperties") or []) if item)
        if "customStates" in data:
            states = []
            for item in data.get("customStates") or []:
                if isinstance(item, dict):
                    states.append({"id": item.get("id"), "name": item.get("name")})
                elif item:
                    states.append({"id": item})
            out["customStates"] = sorted(states, key=lambda item: str(item.get("id") or ""))
        for key in ("@SwitchGroupOrStateGroup", "@DefaultSwitchOrState"):
            if key in data:
                out[key] = cls._reference_id(data.get(key))
        if "@RTPC" in data:
            curves = []
            for item in data.get("@RTPC") or []:
                if not isinstance(item, dict):
                    continue
                curve = item.get("@Curve") if isinstance(item.get("@Curve"), dict) else {}
                points = []
                for point in curve.get("points") or []:
                    if isinstance(point, dict):
                        points.append({"x": point.get("x"), "y": point.get("y"), "shape": point.get("shape")})
                control = item.get("@ControlInput")
                curves.append(
                    {
                        "property": item.get("@PropertyName"),
                        "control": cls._reference_id(control),
                        "points": points,
                    }
                )
            out["rtpc_curves"] = sorted(curves, key=lambda item: (str(item.get("property") or ""), str(item.get("control") or "")))
        return out

    @staticmethod
    def _property_names_from(raw: dict[str, Any]) -> list[str]:
        names: list[str] = []
        values = raw.get("return")
        if isinstance(values, list):
            names.extend(str(item).lstrip("@") for item in values if item)
        elif isinstance(values, dict):
            for key in ("properties", "references", "names"):
                names.extend(str(item).lstrip("@") for item in values.get(key, []) if item)
        for key in ("properties", "references", "names"):
            names.extend(str(item).lstrip("@") for item in raw.get(key, []) if item)
        # Preserve order but drop duplicates.
        seen: set[str] = set()
        unique: list[str] = []
        for name in names:
            if name not in seen:
                seen.add(name)
                unique.append(name)
        return unique

    @staticmethod
    def _reference_id(value: Any) -> Any:
        if isinstance(value, dict):
            return value.get("id") or value
        return value

    @staticmethod
    def _values_equal(left: Any, right: Any) -> bool:
        if left == right:
            return True
        if isinstance(left, (int, float)) and isinstance(right, (int, float)):
            return float(left) == float(right)
        left_id = left.get("id") if isinstance(left, dict) else left
        right_id = right.get("id") if isinstance(right, dict) else right
        return bool(left_id) and left_id == right_id

    @staticmethod
    def _normalize_inclusions(raw: dict[str, Any] | None) -> set[tuple[str, tuple[str, ...]]]:
        items = (raw or {}).get("inclusions") or []
        normalized: set[tuple[str, tuple[str, ...]]] = set()
        for item in items:
            if not isinstance(item, dict):
                continue
            raw_object = item.get("object")
            object_id = raw_object.get("id") if isinstance(raw_object, dict) else raw_object
            filters = item.get("filter") or []
            if object_id:
                normalized.add((str(object_id), tuple(sorted(str(f) for f in filters))))
        return normalized


    def _try_list_originals_files(self) -> tuple[set[str], bool]:
        """Return (paths, listed). listed is False when the folder cannot be snapshotted."""
        paths: set[str] = set()
        listed_any = False
        errors = 0
        for sound_type in ("SFX", "Voices"):
            try:
                root = self.get_originals_path(sound_type)
            except Exception:
                errors += 1
                continue
            if not root:
                continue
            folder = Path(root)
            if not folder.is_dir():
                continue
            listed_any = True
            try:
                paths.update(str(item) for item in folder.rglob("*") if item.is_file())
            except Exception:
                return set(), False
        # No resolved Originals folder is not a successful empty snapshot.
        if not listed_any:
            return set(), False
        return paths, True

    def get_originals_path(self, sound_type: str = "SFX") -> str | None:
        project_info = self.try_call("ak.wwise.core.getProjectInfo") or {}
        directories = project_info.get("directories") or {}
        originals_root = directories.get("originals")
        if originals_root:
            return str(Path(originals_root) / ("Voices" if sound_type == "Voices" else "SFX"))

        wproj = project_info.get("path")
        if not wproj:
            project = self.get_object_from_type("Project", ["filePath"])
            wproj = (project or {}).get("filePath")
        if not wproj:
            return None
        return str(Path(wproj).parent / "Originals" / ("Voices" if sound_type == "Voices" else "SFX"))

    def get_object_from_type(self, object_type: str, return_fields: list[str]) -> dict[str, Any] | None:
        result = self.try_call(
            "ak.wwise.core.object.get",
            {"from": {"ofType": [object_type]}, "options": {"return": return_fields}},
        )
        values = (result or {}).get("return") or []
        return values[0] if values else None

    def sync_folder_to_originals(self, source_folder: str, sound_type: str = "SFX") -> dict[str, Any]:
        if sound_type not in ORIGINALS_SOUND_TYPES:
            raise WaapiError(f"Unsupported Originals sound_type: {sound_type}")
        originals = self.get_originals_path(sound_type)
        if not originals:
            raise WaapiError("Could not resolve Wwise Originals folder.")
        source = Path(source_folder)
        if not source.is_dir():
            raise WaapiError(f"Source folder does not exist: {source_folder}")

        supported = {".wav", ".amb"}
        copied: list[str] = []
        errors: list[str] = []
        root_parent = source.parent
        try:
            for file in source.rglob("*"):
                try:
                    if not file.is_file() or file.suffix.lower() not in supported:
                        continue
                    rel = file.relative_to(root_parent)
                    target = Path(originals) / rel
                    target.parent.mkdir(parents=True, exist_ok=True)
                    if self._needs_copy(file, target):
                        shutil.copy2(file, target)
                        copied.append(str(target))
                except Exception as exc:
                    errors.append(f"{file}: {exc}")
        except Exception as exc:
            # rglob can fail while advancing the iterator. Preserve any files
            # already copied so the executor can report partial writes.
            errors.append(f"{source}: could not enumerate source folder: {exc}")
        return {"copied": copied, "errors": errors, "originals": originals}

    @staticmethod
    def _needs_copy(source: Path, target: Path) -> bool:
        if not target.exists():
            return True
        src_stat = source.stat()
        dst_stat = target.stat()
        # Size differs -> definitely changed. Same size but newer source
        # mtime -> content may have changed (size-only checks miss edits that
        # preserve length). copy2 preserves mtime, so equal mtime means synced.
        if src_stat.st_size != dst_stat.st_size:
            return True
        return src_stat.st_mtime > dst_stat.st_mtime + 1
