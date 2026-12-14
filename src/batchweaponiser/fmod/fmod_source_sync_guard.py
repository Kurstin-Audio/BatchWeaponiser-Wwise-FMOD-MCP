"""Concrete source-sync identity/Metadata guard; no Token or consumer authority.

All Metadata (not just XML) is snapshotted into the prepared tool-state bundle.
This initial policy accepts NO authoring changes. Studio-generated import edits
must receive an independently qualified attribution policy before public sync.
"""
from contextlib import ExitStack
from copy import deepcopy
from pathlib import Path
import re
import secrets

from batchweaponiser.fmod.fmod_exclusive_file import _Windows
from batchweaponiser.fmod.fmod_source_sync import MAX_BYTES, MAX_ENTRIES, _chain, _hash, _read_file, _root, _scan
from batchweaponiser.fmod.fmod_source_sync_backup import _copy_checked, _exclusive_json, _read_json, _state_location, verify_sync_backup
from batchweaponiser.fmod.fmod_source_sync_delta import _diff, validate_sync_tree
from batchweaponiser.fmod.fmod_source_sync_execution import _steps


class SyncGuardError(ValueError):
    def __init__(self, details):
        super().__init__("source-sync lifecycle guard refused: " + str(details.get("error")))
        self.details = deepcopy(details)


def _binding(preview, journal_sha256):
    return {"journal_sha256": journal_sha256, "steps": _steps(preview),
        "authorization_binding_sha256": preview["authorization"]["binding_sha256"],
        "project_identity": preview["project_identity"]}


def _live(adapter):
    info = adapter.check_connection()
    dirty = adapter.is_dirty()
    details = info.details or {}; paths = details.get("paths") or {}
    identity = {"project_path": info.project_path, "project_key": info.project_key,
        "workspace_id": details.get("workspace_id"), "studio_version": info.tool_version,
        "assets_dir": paths.get("assets_dir")}
    if (info.target != "fmod" or info.connected is not True
            or any(type(value) is not str or not value for value in identity.values())
            or not re.fullmatch(r"\{[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\}", identity["workspace_id"])):
        raise ValueError("unknown/disconnected live FMOD identity")
    project = Path(identity["project_path"])
    if not project.is_absolute() or project.suffix.lower() != ".fspro" or ".." in project.parts:
        raise ValueError("live project must be an exact saved absolute fspro path")
    # Metadata has a fixed project-relative layout. Do not accept a misleading
    # adapter path that would snapshot a different tree while authoring changes.
    metadata, pending = project.parent / "Metadata", project.parent / ".unsaved/Metadata"
    # The real adapter deliberately emits forward slashes; native Windows Path
    # uses backslashes. Accept only those two exact spellings, not resolve(),
    # normcase, dot segments, alternate parents or filesystem aliases.
    if (paths.get("metadata_dir") not in (str(metadata), metadata.as_posix())
            or paths.get("unsaved_metadata_dir") not in (str(pending), pending.as_posix())):
        raise ValueError("Metadata paths must exactly match the live project's layout")
    return {"identity": identity, "dirty": deepcopy(dirty), "metadata_path": str(metadata), "pending_path": str(pending)}


def _tree(path):
    root = _root(str(path)); before = _chain(root)
    first = _scan(root, {"entries": MAX_ENTRIES, "bytes": MAX_BYTES})
    again = _scan(root, {"entries": MAX_ENTRIES, "bytes": MAX_BYTES})
    if first != again or _chain(root) != before:
        raise ValueError("Metadata tree changed between full observations")
    return first


def _pending(path):
    # Missing pending Metadata can mean clean; permission/type/reparse errors
    # cannot. Validate every existing parent rather than using Path.exists().
    project = path.parent.parent
    _root(str(project))
    try: path.parent.lstat()
    except FileNotFoundError: return {"exists": False, "path": str(path)}
    _root(str(path.parent))
    try: path.lstat()
    except FileNotFoundError: return {"exists": False, "path": str(path)}
    return {"exists": True, "path": str(path), "tree": _tree(path)}


def read_sync_guard_state(adapter, expected_identity):
    state = {"complete": False, "phase": "live_before", "live_before": None,
        "live_after": None, "project_file": None, "metadata": None, "pending": None, "error": None}
    try:
        state["live_before"] = before = _live(adapter)
        if before["identity"] != expected_identity: raise ValueError("live project differs from the authorized sync project")
        project = Path(expected_identity["project_path"])
        state["phase"] = "read_metadata"
        state["project_file"] = _read_file(project, {"bytes": 64 * 1024**2})
        state["metadata"] = _tree(Path(before["metadata_path"]))
        if not state["metadata"]["files"]: raise ValueError("saved Metadata tree is empty")
        state["pending"] = _pending(Path(before["pending_path"]))
        state["phase"] = "live_after"
        state["live_after"] = after = _live(adapter)
        if after != before: raise ValueError("live identity/dirty state changed while reading Metadata")
        if type(before["dirty"]) is not dict or before["dirty"].get("known") is not True or before["dirty"].get("dirty") is not False:
            raise ValueError("live dirty state must be explicitly known and clean")
        if state["pending"].get("tree", {}).get("files"):
            raise ValueError("pending Metadata is nonempty even though adapter reports clean")
        state["phase"] = "final_disk_recheck"
        latest_project = _read_file(project, {"bytes": 64 * 1024**2})
        if latest_project != state["project_file"]:
            state["project_file"] = latest_project
            raise ValueError("fspro changed while reading live identity")
        # Rehash after the potentially slow Studio call. Windows creation time
        # plus a restored mtime/size cannot prove that contents stayed intact.
        latest_metadata = _tree(Path(before["metadata_path"]))
        if latest_metadata != state["metadata"]:
            state["metadata"] = latest_metadata
            raise ValueError("saved Metadata changed during live identity read")
        latest_pending = _pending(Path(before["pending_path"]))
        if latest_pending != state["pending"]:
            state["pending"] = latest_pending
            raise ValueError("pending Metadata changed during live identity read")
        state.update(complete=True, phase="observed")
    except Exception as exc:
        state["error"] = {"type": type(exc).__name__, "message": str(exc)}
        raise SyncGuardError(state) from exc
    return state


def _pin_state(root, stack):
    api = _Windows()
    for parent in reversed((root, *root.parents)):
        api.require_fixed_drive(parent)
        before = _chain(parent)
        handle = api.open(parent, directory=True); stack.callback(api.close, handle)
        if _chain(parent) != before: raise ValueError("guard state path changed while pinning")


def prepare_sync_guard(adapter, directory, journal_sha256):
    """Snapshot all Metadata into flat exclusive files, never edit the project."""
    report = {"ok": False, "phase": "verify_bundle", "error": None, "snapshots": [],
        "guard_sha256": None, "baseline": None, "report_errors": [], "project_writes_performed": False}
    root = None; owned = False
    try:
        with ExitStack() as stack:
            root = _root(directory); _pin_state(root, stack)
            bundle = verify_sync_backup(str(root), journal_sha256)
            preview = bundle["journal"]["preview"]
            _state_location(str(root), preview)
            if any(path.name.startswith(("guard-", "batch")) for path in root.iterdir()):
                raise ValueError("guard requires an unused prepared bundle; no reuse or overwrite")
            report["phase"] = "read_baseline"
            baseline = read_sync_guard_state(adapter, preview["project_identity"])
            report["baseline"] = baseline
            # Claim before any snapshot. Flat files avoid adopting nested dirs.
            report["phase"] = "guard_intent"
            _exclusive_json(root / "guard-intent.json", {"journal_sha256": journal_sha256, "baseline": baseline})
            owned = True
            try:
                for index, (relative, observation) in enumerate(baseline["metadata"]["files"].items()):
                    report["phase"] = "copy_metadata"
                    name = f"guard-metadata-{index:05d}.bin"
                    item = {"relative": relative, "file": name, "observation": None}
                    report["snapshots"].append(item)
                    item["observation"] = _copy_checked(Path(baseline["metadata"]["root"]) / relative, root / name, observation)
                report["phase"] = "recheck_baseline"
                if read_sync_guard_state(adapter, preview["project_identity"]) != baseline:
                    raise ValueError("live/Metadata state changed during full snapshot")
                if verify_sync_backup(str(root), journal_sha256) != bundle:
                    raise ValueError("source-sync backup bundle changed during Metadata snapshot")
                journal = {"schema": 1, "binding": _binding(preview, journal_sha256),
                    "baseline": baseline, "snapshots": report["snapshots"], "metadata_allowances": []}
                report["phase"] = "persist_guard"
                report["guard_sha256"] = _exclusive_json(root / "guard-journal.json", journal)
                verify_sync_guard(str(root), report["guard_sha256"], journal_sha256)
                report.update(ok=True, phase="prepared")
            except Exception as exc:
                report["error"] = {"type": type(exc).__name__, "message": str(exc), "details": deepcopy(getattr(exc, "details", None))}
            finally:
                if owned:
                    try: _exclusive_json(root / "guard-report.json", report)
                    except Exception as exc: report["report_errors"].append(str(exc)); report["ok"] = False
    except Exception as exc:
        report.update(ok=False, error={"type": type(exc).__name__, "message": str(exc), "details": deepcopy(getattr(exc, "details", None))})
    if not report["ok"]: raise SyncGuardError(report)
    return report


def verify_sync_guard(directory, guard_sha256, journal_sha256):
    root = _root(directory)
    journal = _read_json(root / "guard-journal.json", guard_sha256)
    bundle = verify_sync_backup(str(root), journal_sha256)
    _state_location(str(root), bundle["journal"]["preview"])
    if (set(journal) != {"schema", "binding", "baseline", "snapshots", "metadata_allowances"}
            or type(journal["schema"]) is not int or journal["schema"] != 1 or journal["metadata_allowances"] != []
            or journal["binding"] != _binding(bundle["journal"]["preview"], journal_sha256)
            or journal["baseline"]["complete"] is not True):
        raise ValueError("invalid guard binding or unsupported Metadata allowances")
    validate_sync_tree(journal["baseline"]["metadata"])
    originals = journal["baseline"]["metadata"]["files"]
    if not originals: raise ValueError("empty Metadata snapshot is not a saved-project guard")
    if len(journal["snapshots"]) != len(originals): raise ValueError("incomplete Metadata snapshot coverage")
    seen = set()
    for index, item in enumerate(journal["snapshots"]):
        if (set(item) != {"relative", "file", "observation"} or item["relative"] not in originals
                or item["relative"] in seen or item["file"] != f"guard-metadata-{index:05d}.bin"):
            raise ValueError("invalid Metadata snapshot entry")
        seen.add(item["relative"])
        expected = originals[item["relative"]]
        actual = _read_file(root / item["file"], {"bytes": expected["size"]})
        if actual != item["observation"] or any(actual[key] != expected[key] for key in ("size", "sha256")):
            raise ValueError("Metadata snapshot bytes/identity changed")
    for item in journal["snapshots"]:
        # Earlier copies can change while later ones are checked.
        if _read_file(root / item["file"], {"bytes": item["observation"]["size"]}) != item["observation"]:
            raise ValueError("Metadata snapshot changed during verification")
    if _read_json(root / "guard-journal.json", guard_sha256) != journal:
        raise ValueError("guard journal changed during verification")
    return journal


def _metadata_diagnostics(result, journal, root, *, force=False):
    """Enrich rejected saved/pending Metadata; never override the guard error.

    Byte inputs come only from the verified original backup and the exact current
    tree observations, not from model-provided XML or a caller-selected directory.
    Pending overlay is a diagnostic only, never an exception to zero allowances.
    """
    current = result.get("current") or {}
    observed = current.get("metadata")
    baseline = journal["baseline"]
    pending = current.get("pending")
    if observed is None or (not force and observed == baseline["metadata"] and pending == baseline["pending"]):
        return
    try:
        from batchweaponiser.fmod.fmod_metadata_semantics import compare_metadata_content, MAX_CONTENT_BYTES
        # Use only the snapshotted project's exact paths. A partial observation
        # after a project switch is not sufficient authority even for diagnosis.
        anchored = baseline["live_before"]
        for name in ("live_before", "live_after"):
            live = current.get(name) or {}
            if any(live.get(key) != anchored[key] for key in ("identity", "metadata_path", "pending_path")):
                raise ValueError("project identity/layout changed before Metadata diagnostics")
        saved_path, pending_path = Path(anchored["metadata_path"]), Path(anchored["pending_path"])
        if (observed["root"] != str(saved_path) or not isinstance(pending, dict)
                or pending.get("path") != str(pending_path)
                or (pending.get("exists") is True and pending.get("tree", {}).get("root") != str(pending_path))):
            raise ValueError("Metadata diagnostic paths differ from the snapshotted project")
        before, after, unsaved = {}, {}, {}
        budget = {"bytes": MAX_CONTENT_BYTES}
        for item in journal["snapshots"]:
            capture = []
            actual = _read_file(root / item["file"], budget, capture=capture)
            if actual != item["observation"]:
                raise ValueError("Metadata snapshot changed during diagnostic read")
            before[item["relative"]] = capture[0]
        budget = {"bytes": MAX_CONTENT_BYTES}
        for relative, expected in observed["files"].items():
            capture = []
            actual = _read_file(saved_path / relative, budget, capture=capture)
            if actual != expected:
                raise ValueError("current Metadata changed during diagnostic read")
            after[relative] = capture[0]
        budget = {"bytes": MAX_CONTENT_BYTES}
        for relative, expected in pending.get("tree", {}).get("files", {}).items():
            capture = []
            actual = _read_file(pending_path / relative, budget, capture=capture)
            if actual != expected:
                raise ValueError("pending Metadata changed during diagnostic read")
            unsaved[relative] = capture[0]
        diagnostics = {"metadata_semantics": {"scope": "saved_metadata_only", **compare_metadata_content(before, after)}}
        # A matching narrow contract is diagnostic evidence, not permission to
        # relax this guard's zero allowances or claim an importer-owned object.
        try:
            preview = verify_sync_backup(str(root), journal["binding"]["journal_sha256"])["journal"]["preview"]
            if preview.get("audio_file_facts") is not None:
                from batchweaponiser.fmod.fmod_audio_import_delta import (audio_contract_from_sync_preview,
                    verify_audio_replacement_delta, verify_audio_replacement_pending_delta)
                contract = audio_contract_from_sync_preview(preview, before)
                diagnostics["audio_import_delta"] = verify_audio_replacement_delta(before, after, contract)
                # Derive only from authenticated pre-write preview/snapshot, not
                # from observed pending fields. This is NOT an execution grant.
                diagnostics["audio_pending_delta"] = verify_audio_replacement_pending_delta(
                    before, after, unsaved, contract, expected_contract_sha256=contract["contract_sha256"])
        except Exception as exc:
            for key in ("audio_import_delta", "audio_pending_delta"):
                diagnostics[key] = None
                diagnostics[key + "_error"] = {"type": type(exc).__name__, "message": str(exc)}
        # Re-observe complete trees, including unexpected added names, after ALL
        # content/backup reads. Never publish a digest from a raced capture.
        if _tree(saved_path) != observed:
            raise ValueError("Metadata tree changed after diagnostic reads")
        if _pending(pending_path) != pending:
            raise ValueError("pending Metadata tree changed after diagnostic reads")
        for item in journal["snapshots"]:
            if _read_file(root / item["file"], {"bytes": item["observation"]["size"]}) != item["observation"]:
                raise ValueError("Metadata snapshot changed after diagnostic reads")
        result.update(diagnostics)
    except Exception as exc:
        for key in ("metadata_semantics", "audio_import_delta", "audio_pending_delta"):
            result[key] = None
            result[key + "_error"] = {"type": type(exc).__name__, "message": str(exc)}


class SyncLifecycleGuard:
    """Identity/Metadata component, NOT a complete public-write authorization."""
    def __init__(self, adapter, directory, guard_sha256, journal_sha256):
        self._adapter, self._root = adapter, _root(directory)
        self._guard_sha, self._journal_sha = guard_sha256, journal_sha256
        self._journal = verify_sync_guard(directory, guard_sha256, journal_sha256)
        self._sequence = 0
        self._run_id = secrets.token_hex(12)
        self.last_check = None

    def __call__(self, context):
        result = {"ok": False, "stage": context.get("stage"), "error": None,
            "guard_sha256": self._guard_sha, "current": None, "metadata_diff": None,
            "metadata_semantics": None, "metadata_semantics_error": None,
            "audio_import_delta": None, "audio_import_delta_error": None,
            "audio_pending_delta": None, "audio_pending_delta_error": None,
            "pending_changed": None, "fspro_changed": None, "report_error": None, "post_log_verified": False}
        try:
            with ExitStack() as stack:
                _pin_state(self._root, stack)
                try:
                    journal = verify_sync_guard(str(self._root), self._guard_sha, self._journal_sha)
                    if journal != self._journal or context.get("binding") != journal["binding"] or context.get("execution_sha256") != _hash(journal["binding"]):
                        raise ValueError("batch execution differs from snapshotted guard binding")
                    try: result["current"] = read_sync_guard_state(self._adapter, journal["binding"]["project_identity"])
                    except SyncGuardError as exc:
                        result["current"] = exc.details
                        raise
                    finally:
                        current = result["current"]; before = journal["baseline"]
                        if current is not None:
                            if current.get("metadata") is not None: result["metadata_diff"] = _diff(before["metadata"], current["metadata"])
                            result["pending_changed"] = current.get("pending") != before["pending"]
                            result["fspro_changed"] = current.get("project_file") != before["project_file"]
                            _metadata_diagnostics(result, journal, self._root)
                    if (result["current"] != journal["baseline"]):
                        raise ValueError("unapproved fspro/Metadata/pending state change; zero allowances")
                    result["ok"] = True
                except Exception as exc:
                    result["error"] = {"type": type(exc).__name__, "message": str(exc)}
                finally:
                    name = f"guard-check-{self._run_id}-{self._sequence:05d}.json"; self._sequence += 1
                    try: _exclusive_json(self._root / name, result)
                    except Exception as exc: result.update(ok=False, report_error=str(exc))
                if result["ok"]:
                    # Persisting the check can block. A pre-log observation is
                    # not authority to write after that wait. The saved check
                    # explicitly remains post_log_verified=False; acceptance is
                    # returned only after fresh identity/content/snapshot checks.
                    try:
                        if verify_sync_guard(str(self._root), self._guard_sha, self._journal_sha) != self._journal:
                            raise ValueError("guard snapshot binding changed during logging")
                        current = read_sync_guard_state(self._adapter, self._journal["binding"]["project_identity"])
                        result["current"] = current
                        if current != self._journal["baseline"]:
                            raise ValueError("Metadata/live state changed during guard evidence logging")
                        result["post_log_verified"] = True
                    except Exception as exc:
                        if isinstance(exc, SyncGuardError): result["current"] = exc.details
                        current = result["current"]; before = self._journal["baseline"]
                        if current and current.get("metadata"):
                            result["metadata_diff"] = _diff(before["metadata"], current["metadata"])
                        if current:
                            result["pending_changed"] = current.get("pending") != before["pending"]
                            result["fspro_changed"] = current.get("project_file") != before["project_file"]
                        result.update(ok=False, error={"type": type(exc).__name__, "message": str(exc)})
                        _metadata_diagnostics(result, self._journal, self._root)
                        try: _exclusive_json(self._root / name.replace(".json", "-post-log-failure.json"), result)
                        except Exception as log_error: result["report_error"] = str(log_error)
        except Exception as exc:
            result.update(ok=False, error={"type": type(exc).__name__, "message": str(exc)})
        self.last_check = deepcopy(result)
        if not result["ok"]: raise SyncGuardError(result)
        return True
