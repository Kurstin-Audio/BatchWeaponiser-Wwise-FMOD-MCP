from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

from batchweaponiser.wwise.waapi_core import MutatingStateUncertainError, WaapiError, WwiseWaapi


class TemplateSourceMissing(WaapiError):
    pass


class AudioTemplateStore:
    def __init__(self, template_dir: str | Path | None = None) -> None:
        self.template_dir = Path(template_dir or Path.home() / ".batchweaponiser" / "audio_templates")
        self.template_dir.mkdir(parents=True, exist_ok=True)
        self.templates: dict[str, dict[str, Any]] = {}
        self.load_warnings: list[str] = []
        self._snapshot: tuple[tuple[str, int, int], ...] = ()
        self._lock = threading.RLock()
        self.load()

    def _current_snapshot(self) -> tuple[tuple[str, int, int], ...]:
        items: list[tuple[str, int, int]] = []
        for file in self.template_dir.glob("*.json"):
            try:
                stat = file.stat()
                items.append((file.name, stat.st_mtime_ns, stat.st_size))
            except OSError:
                continue
        return tuple(sorted(items))

    def maybe_reload(self) -> None:
        with self._lock:
            snapshot = self._current_snapshot()
            if snapshot != self._snapshot:
                self.load()

    def load(self) -> None:
        with self._lock:
            self.templates.clear()
            self.load_warnings = []
            for file in self.template_dir.glob("*.json"):
                try:
                    with file.open("r", encoding="utf-8") as handle:
                        template = json.load(handle)
                    name = template.get("name") or file.stem
                    self.templates[name] = template
                except Exception as exc:
                    self.load_warnings.append(f"Skipped invalid template {file.name}: {exc}")
                    continue
            self._snapshot = self._current_snapshot()

    def list_templates(self) -> list[dict[str, Any]]:
        self.maybe_reload()
        with self._lock:
            return [
                {
                    "name": name,
                    "source_path": template.get("source_path"),
                    "description": template.get("description", ""),
                    "version": template.get("version", ""),
                    "has_snapshot": bool(template.get("snapshot")),
                }
                for name, template in sorted(self.templates.items())
            ]

    def get(self, name: str) -> dict[str, Any] | None:
        if hasattr(self, "template_dir"):
            self.maybe_reload()
        lock = getattr(self, "_lock", None)
        if lock is None:
            return self.templates.get(name)
        with lock:
            return self.templates.get(name)

    @staticmethod
    def _safe_name(name: str) -> str:
        # Prevent path traversal: only keep a plain file-name component.
        safe = Path(name).name
        if not safe or safe in {".", ".."} or safe != name:
            raise WaapiError(f"Invalid template name: {name!r}")
        return safe

    def save(
        self,
        name: str,
        source_path: str,
        description: str = "",
        snapshot: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        name = self._safe_name(name)
        template = {
            "name": name,
            "source_path": source_path,
            "description": description,
            "version": "5.0",
            "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        if snapshot:
            template["snapshot"] = snapshot
        with self._lock:
            path = self.template_dir / f"{name}.json"
            tmp_path = self.template_dir / f".{name}.json.tmp"
            try:
                with tmp_path.open("w", encoding="utf-8") as handle:
                    json.dump(template, handle, indent=2, ensure_ascii=False)
                tmp_path.replace(path)
            finally:
                if tmp_path.exists():
                    try:
                        tmp_path.unlink()
                    except OSError:
                        pass
            self.templates[name] = template
            self._snapshot = self._current_snapshot()
        return template


class TemplateApplicator:
    """Apply audio templates with a Wwise 2019.2-compatible fallback path."""

    READ_ONLY_NAMES = {
        "id",
        "name",
        "type",
        "path",
        "parent",
        "children",
        "filePath",
        "workunit",
        "shortId",
        "classId",
        "convertedWemFilePath",
        "originalWavFilePath",
    }

    OVERRIDE_FLAGS_FALLBACK = [
        "OverrideOutput",
        "OverrideEffect",
        "OverridePositioning",
        "OverrideGameAuxSends",
        "OverrideUserAuxSends",
        "OverrideEarlyReflections",
        "OverrideHdrEnvelope",
        "OverridePriority",
        "OverrideVirtualVoice",
        "OverrideConversion",
        "OverrideAnalysis",
        "OverrideMetadata",
        "OverrideMidiEventsBehavior",
        "OverrideMidiNoteTracking",
    ]

    def __init__(self, waapi: WwiseWaapi, store: AudioTemplateStore | None = None) -> None:
        self.waapi = waapi
        self.store = store or AudioTemplateStore()

    def is_paste_properties_supported(self) -> bool:
        return self.waapi.get_version_year() >= 2022

    def create_snapshot(self, source_path: str) -> dict[str, Any]:
        source = self._resolve_source(source_path)
        names = self._get_property_and_reference_names(source["id"])
        values = self._get_values(source["id"], names)
        return {
            "source_path": source_path,
            "source_id": source["id"],
            "source_type": source.get("type"),
            "values": values,
            "names": names,
            "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        }

    def apply_template(
        self,
        target: str,
        template_name: str,
        prefer_snapshot: bool = False,
    ) -> dict[str, Any]:
        template = self.store.get(template_name)
        if not template:
            raise WaapiError(f"Template does not exist: {template_name}")

        source_path = template.get("source_path")
        if not source_path and not template.get("snapshot"):
            raise WaapiError(f"Template has no source_path or snapshot: {template_name}")

        target_id = self.waapi.resolve_object_id(target)
        if not target_id:
            raise WaapiError(f"Target object does not exist: {target}")

        snapshot = template.get("snapshot")
        if prefer_snapshot and snapshot:
            result = self._copy_from_snapshot(target_id, snapshot)
            self._set_override_flags(target_id)
            return result

        try:
            source = self._resolve_source(source_path) if source_path else None
        except TemplateSourceMissing as exc:
            if not snapshot:
                raise
            result = self._copy_from_snapshot(target_id, snapshot)
            result["warnings"] = [f"Template source is unavailable; used snapshot: {exc}"]
            self._set_override_flags(target_id)
            return result

        if source is None:
            if not snapshot:
                raise WaapiError(f"Template has no usable source or snapshot: {template_name}")
            result = self._copy_from_snapshot(target_id, snapshot)
            result["warnings"] = ["Template has no source_path; used snapshot."]
            self._set_override_flags(target_id)
            return result

        source_id = source["id"]
        if self.is_paste_properties_supported():
            try:
                self._set_override_flags(target_id)
                self.waapi.call(
                    "ak.wwise.core.object.pasteProperties",
                    {"source": source_id, "targets": [target_id], "pasteMode": "replaceEntire"},
                )
                self._set_override_flags(target_id)
                return {
                    "mode": "pasteProperties",
                    "template": template_name,
                    "target": target_id,
                    "copied": ["pasteProperties"],
                    "skipped": [],
                    "errors": [],
                }
            except Exception as exc:
                if not self._is_paste_properties_fallback_error(exc):
                    raise
                fallback = self._copy_from_source_object(source_id, target_id)
                fallback["warnings"] = [f"pasteProperties failed; used fallback: {exc}"]
                self._set_override_flags(target_id)
                return fallback

        result = self._copy_from_source_object(source_id, target_id)
        self._set_override_flags(target_id)
        return result

    def _resolve_source(self, source_path: str) -> dict[str, Any]:
        source = self.waapi.get_object(source_path, ["id", "name", "type", "path"])
        if not source:
            raise TemplateSourceMissing(f"Template source object does not exist: {source_path}")
        return source

    def _get_property_and_reference_names(self, object_id: str) -> list[str]:
        try:
            result = self.waapi.call(
                "ak.wwise.core.object.getPropertyAndReferenceNames",
                {"object": object_id},
            )
        except Exception as exc:
            if self._is_unsupported_property_names_error(exc):
                return list(self.OVERRIDE_FLAGS_FALLBACK)
            raise WaapiError(f"Could not query property/reference names for template copy: {exc}") from exc
        if result:
            values = result.get("return")
            if isinstance(values, list):
                return [str(item).lstrip("@") for item in values if item]
            if isinstance(values, dict):
                names: list[str] = []
                for key in ("properties", "references", "names"):
                    names.extend(str(item).lstrip("@") for item in values.get(key, []) if item)
                if names:
                    return names
            names = []
            for key in ("properties", "references", "names"):
                names.extend(str(item).lstrip("@") for item in result.get(key, []) if item)
            if names:
                return names
        return list(self.OVERRIDE_FLAGS_FALLBACK)

    @staticmethod
    def _is_paste_properties_fallback_error(exc: Exception) -> bool:
        if TemplateApplicator._is_uncertain_mutating_error(exc):
            return False
        text = str(exc).lower()
        return any(
            marker in text
            for marker in (
                "pastemode",
                "paste mode",
                "unknown procedure",
                "procedure not found",
                "not supported",
                "unsupported",
                "invalid parameter",
                "invalid argument",
                " is invalid",
                "unknown argument",
            )
        )

    @staticmethod
    def _is_unsupported_property_names_error(exc: Exception) -> bool:
        text = str(exc).lower()
        return any(
            marker in text
            for marker in (
                "unknown procedure",
                "procedure not found",
                "not supported",
                "unsupported",
            )
        )

    @staticmethod
    def _is_return_fields_fallback_error(exc: Exception) -> bool:
        text = str(exc).lower()
        return (
            any(word in text for word in ("return", "property", "field", "option"))
            and any(
                marker in text
                for marker in (
                    "too many",
                    "invalid",
                    "unknown",
                    "unsupported",
                    "not supported",
                    "cannot",
                    "can't",
                    "unrecognized",
                    "not found",
                )
            )
        )

    def _get_values(self, object_id: str, names: list[str]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        fields = ["id", "name", "type", "path"] + [f"@{name.lstrip('@')}" for name in names]
        try:
            obj = self.waapi.get_object(object_id, fields)
        except Exception as exc:
            if not self._is_return_fields_fallback_error(exc):
                raise WaapiError(f"Could not query template values: {exc}") from exc
            obj = None
        if obj:
            result.update(obj)
            return result

        # Some Wwise versions reject a large or mixed return list. Query in chunks.
        for start in range(0, len(names), 20):
            chunk = names[start : start + 20]
            try:
                obj = self.waapi.get_object(object_id, [f"@{name.lstrip('@')}" for name in chunk])
            except Exception as exc:
                if self._is_return_fields_fallback_error(exc):
                    continue
                raise WaapiError(f"Could not query template values: {exc}") from exc
            if obj:
                result.update(obj)
        return result

    def _copy_from_source_object(self, source_id: str, target_id: str) -> dict[str, Any]:
        names = self._get_property_and_reference_names(source_id)
        values = self._get_values(source_id, names)
        return self._copy_values(target_id, values, names, "fallback")

    def _copy_from_snapshot(self, target_id: str, snapshot: dict[str, Any]) -> dict[str, Any]:
        values = dict(snapshot.get("values") or {})
        names = list(snapshot.get("names") or [])
        return self._copy_values(target_id, values, names, "snapshot")

    def _copy_values(
        self,
        target_id: str,
        values: dict[str, Any],
        names: list[str],
        mode: str,
    ) -> dict[str, Any]:
        copied: list[str] = []
        skipped: list[str] = []
        errors: list[str] = []

        for raw_name in names:
            name = raw_name.lstrip("@")
            key = f"@{name}"
            if name in self.READ_ONLY_NAMES or key not in values:
                skipped.append(name)
                continue
            value = values.get(key)
            if value is None:
                skipped.append(name)
                continue

            if isinstance(value, dict) and value.get("id"):
                if self._try_set_reference(target_id, name, value["id"], errors):
                    copied.append(name)
                continue

            if isinstance(value, list):
                skipped.append(name)
                continue

            try:
                self.waapi.set_property(target_id, name, value)
                copied.append(name)
            except Exception as exc:
                if self._is_uncertain_mutating_error(exc):
                    raise
                if isinstance(value, str) and self._try_set_reference(target_id, name, value, errors):
                    copied.append(name)
                else:
                    errors.append(f"{name}: unsupported or read-only value")

        return {
            "mode": mode,
            "target": target_id,
            "copied": copied,
            "skipped": skipped,
            "errors": errors,
        }

    @staticmethod
    def _is_uncertain_mutating_error(exc: Exception) -> bool:
        if isinstance(exc, MutatingStateUncertainError):
            return True
        text = str(exc).lower()
        return any(
            marker in text
            for marker in (
                "transport failed during mutating call",
                "result is uncertain",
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

    def _try_set_reference(
        self,
        target_id: str,
        reference_name: str,
        value: str,
        errors: list[str],
    ) -> bool:
        try:
            self.waapi.set_reference(target_id, reference_name, value)
            return True
        except Exception as exc:
            if self._is_uncertain_mutating_error(exc):
                raise
            errors.append(f"{reference_name}: {exc}")
            return False

    def _set_override_flags(self, target_id: str) -> list[str]:
        flags = [
            name
            for name in self._get_property_and_reference_names(target_id)
            if name.startswith("Override") and name != "OverrideColor"
        ] or self.OVERRIDE_FLAGS_FALLBACK

        applied: list[str] = []
        for flag in flags:
            try:
                self.waapi.set_property(target_id, flag, True)
                applied.append(flag)
            except Exception as exc:
                if self._is_uncertain_mutating_error(exc):
                    raise
                continue
        return applied
