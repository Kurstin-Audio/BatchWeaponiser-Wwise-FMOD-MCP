"""FMOD Studio backend adapter.

MCP-002 exposes a private FMOD planning vocabulary and MCP-003 executes it only
through a dedicated token/snapshot pipeline. The legacy generic executor remains
disabled, so understanding an operation never makes a bypass executable.

Everything about the project is discovered at runtime. The FMOD install path and
version are read from Studio itself, because both change: this machine went from
2.03.06 to 2.03.00 between two days of work, taking the recorded install
directory with it.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from batchweaponiser.fmod.fmod_core import (
    BRIDGE_GLOBAL,
    FmodBridgeMissing,
    FmodError,
    FmodReply,
    FmodEvalError,
    FmodStudioTcp,
    capture_reply_evidence,
    retain_failure_details,
    new_nonce,
    timeout_for,
    unwrap_envelope,
)
from batchweaponiser.fmod.fmod_plan import (
    FMOD_MUTATING_OPERATION_TYPES,
    FMOD_OPERATION_SPECS,
    FMOD_READ_ONLY_OPERATION_TYPES,
    asset_relative_path,
    normalize_asset_subdir,
    projected_refs,
    reference_fields,
    validate_offline,
)
from batchweaponiser.core.operation_plan import Operation
from batchweaponiser.fmod.fmod_official_gameparameter_properties import (
    LIVE_OFFICIAL_SCHEMA_UNOBTAINED,
    complete_live_official_property_provenance,
    official_parameter_type_name,
    official_parameter_type_number,
    parameter_describe_cas_payload,
    public_gameparameter_property_audit,
    qualify_gameparameter_property_read,
    unperformed_live_official_property_provenance,
)
from batchweaponiser.core.base import (
    BackendInfo,
    BackendMessages,
    Capability,
    CapabilityUnsupported,
    TransactionHandle,
)

#: Supported Studio versions, as (productVersion, majorVersion, minorVersion).
#: Measured on 2.03.00 and 2.03.06; the protocol and API surface were identical.
MIN_TOOL_VERSION = (2, 2, 0)
MAX_TOOL_VERSION = (2, 4, 0)

#: Default and hard caps on how many objects one listing returns. The reference
#: project holds ~1200 Assets and ~975 AudioFiles, so an uncapped listing would
#: dominate a response for no benefit.
DEFAULT_LIST_LIMIT = 200
MAX_LIST_LIMIT = 5000

#: Members that show up when iterating a property or relationship map but are
#: methods on the map itself, not project data.
_MAP_METHODS = ("toString", "dump")

#: Deleting an object leaves it in findInstances() with isValid false, while
#: lookup() stops finding it. Listings and counts therefore filter on isValid by
#: default, or they over-report after any deletion -- and after a rollback in
#: particular, which is precisely when the number has to be trustworthy.
TOMBSTONES_EXCLUDED_BY_DEFAULT = True

#: Capabilities that depend on the project existing on disk. An unsaved project
#: has no Metadata directory, so there is nothing to fingerprint or snapshot, and
#: a write into it could not be rolled back.
NEEDS_PROJECT_FILE = frozenset(
    {
        Capability.SNAPSHOT_ROLLBACK,
        Capability.DIRTY_STATE_GUARD,
        Capability.OUT_OF_SCOPE_DETECT,
        Capability.EXPLICIT_BUILD,
    }
)

FMOD_CAPABILITIES = frozenset(
    {
        # No undo-group equivalent exists, so rollback can only ever be "delete
        # what we created" plus a content snapshot we took ourselves.
        Capability.SNAPSHOT_ROLLBACK,
        Capability.EXPLICIT_SAVE,
        Capability.EXPLICIT_BUILD,
        Capability.DIRTY_STATE_GUARD,
        Capability.PATH_LOOKUP,
        Capability.GUID_LOOKUP,
        Capability.OUT_OF_SCOPE_DETECT,
    }
)
"""What FMOD Studio actually guarantees.

``NATIVE_TRANSACTION`` and ``UNDO_LABEL`` are absent and will stay absent: the
scripting API has no cancellable undo group. That absence is what forces every
FMOD write to report itself as possibly-applied rather than claiming a clean
rollback.
"""

FMOD_MESSAGES = BackendMessages(
    validation_skipped="{tool} validation skipped: {error}",
    rollback_unconfirmed=(
        "Changes could not be rolled back automatically and {tool} has no undo "
        "history to fall back on. Only objects this plan created can be removed; "
        "inspect the change report and restore from the plan snapshot if needed."
    ),
    commit_failed=(
        "Could not close the change set cleanly in {tool}; project state is "
        "uncertain. Inspect the change report before continuing: {error}"
    ),
    rollback_skipped_uncertain=(
        "A mutating call returned an uncertain result and {tool} offers no "
        "transaction to cancel. Rollback was not attempted; inspect the change "
        "report and restore from the plan snapshot if needed."
    ),
)
"""Wording that names FMOD's real recovery path.

Telling an FMOD user to "undo manually" would be misleading -- there is no undo
group to cancel, and the honest recovery is the change report plus our snapshot.
"""

#: Every function the bridge publishes, named here so that the name sent over the
#: wire is always chosen from a hardcoded list on this side. Nothing derived from
#: a caller's or a model's text ever reaches the socket as a function name, and
#: there is a test asserting this set equals the bridge's actual surface -- so a
#: function added to the bridge without being added here simply cannot be called,
#: and one added here without existing there fails the test rather than at runtime.
BRIDGE_FUNCTIONS = frozenset(
    {
        "ping",
        "hello",
        "resolve",
        "unsavedState",
        "inspectEventGraph",
        "inspectReviewedEventGraph",
        "describeParameter",
        "inspectCommandModel",
        "beginPlan",
        "beginAudioRefresh",
        "beginOwnedAudioImport",
        "transferOwnedAudioImport",
        "executeOwnedAudioImport",
        "inspectOwnedAudioImport",
        "readOwnedAudioImportResult",
        "closeOwnedAudioImport",
        "armOwnedAudioImportCompletion",
        "inspectOwnedAudioImportCompletion",
        "readOwnedAudioImportCompletion",
        "acknowledgeOwnedAudioImportCompletion",
        "disconnectOwnedAudioImportCompletion",
        "transferAudioRefresh",
        "executeAudioRefresh",
        "closeAudioRefresh",
        "beginEventSoundRecovery",
        "transferEventSoundRecovery",
        "beginEventReferenceTransfer",
        "transferEventReference",
        "beginPlaylistModeGraphTransfer",
        "transferPlaylistModeGraphs",
        "executeEventSoundRecovery",
        "closeEventSoundRecovery",
        "endPlan",
        "abortPlan",
        "deleteCreatedObject",
        "deleteThisPlanJournaledFadeObjects",
        "importAudio",
        "createEventFolder",
        "createEvent",
        "addSingleInstrument",
        "attachParameterPreset",
        "createGroupTrack",
        "createTimelineTrack",
        "addTimelineMultiInstrument",
        "addTimelineEventInstrument",
        "addTimelineProgrammerSound",
        "addEventPluginEffect",
        "addEventBuiltinEffect",
        "addEventReturnTrack",
        "addEventMarkerTrack",
        "addNamedMarker",
        "addLoopRegion",
        "noteThisPlanOfficialLoopRegion",
        "addSustainPoint",
        "addTransitionMarker",
        "addTransitionRegion",
        "addProjectTag",
        "inspectTagNamespace",
        "inspectMasterEffectChain",
        "addPlaylistSingleSound",
        "initializePlaylistWeights",
        "setPlaylistWeights",
        "copyPlaylistModes",
        "addParameterSingleInstrument",
        "addInstrumentAdsr",
        "setEventMaxVoices",
        "readInstanceLimitReport",
        "inspectInstanceLimitReports",
        "ackInstanceLimitReport",
        "setReference",
        "applyEventReference",
        "applyPathStep",
        "createBank",
        "createMixerGroup",
        "assignToBank",
        "routeEventOutput",
        "setProperty",
        "setFadeCurve",
        "createCommandSound",
        "beginParameterDefinitionRpc",
        "dispatchParameterDefinitionRpc",
        "closeParameterDefinitionRpc",
    }
)

#: Read-only bridge calls. Legacy inventory reads need no plan; dedicated import
#: result/status reads additionally require their exact owned session binding.
#: Read classification never removes native identity/session checks or grants
#: execution/close permission. Other calls require an authorized write workflow.
BRIDGE_READ_FUNCTIONS = frozenset(
    {"ping", "hello", "resolve", "unsavedState", "inspectEventGraph", "inspectReviewedEventGraph", "describeParameter",
     "inspectCommandModel", "inspectTagNamespace", "inspectMasterEffectChain", "inspectOwnedAudioImport", "readOwnedAudioImportResult",
     "readInstanceLimitReport", "inspectInstanceLimitReports",
     "inspectOwnedAudioImportCompletion", "readOwnedAudioImportCompletion"}
)

# The only non-bridge write emitted by this adapter. Save is deliberately a
# parameter-free, repository-owned constant: callers cannot supply or splice
# JavaScript, and the MCP-006 Save pipeline is the only code path that invokes
# it after spending a stage-specific token. It calls the official API directly,
# never a project menu item, so local Build + Auto Export conventions stay out.
SAVE_PROJECT_JS = (
    "(function(){studio.project.save();return JSON.stringify({"
    "filePath:String(studio.project.filePath||''),"
    "workspaceId:String(studio.project.workspace.id)});})()"
)

_PROJECT_IDENTITY_GUARD_JS = (
    # Only an unambiguous token-bound Windows path permits Windows spelling
    # aliases. Never case-fold POSIX/unknown paths or reinterpret their literal
    # backslashes; a copied project can retain the same workspace GUID.
    r"var windowsPath=/^[A-Za-z]:[\\/]/.test(expected.project_file)||/^\\\\[^\\]/.test(expected.project_file);"
    r"function projectKey(v){var p=String(v||'');return windowsPath?p.replace(/\\/g,'/').toLowerCase().replace(/\/+$/,''):p;}"
    "var livePath=String(studio.project.filePath||'');"
    "var workspace=studio.project.workspace;"
    "var liveWorkspace=workspace?String(workspace.id||''):'';"
    "if(!livePath||!liveWorkspace||projectKey(livePath)!==projectKey(expected.project_file)"
    "||liveWorkspace.toLowerCase()!==expected.workspace_id.toLowerCase())"
    "{throw new Error('FMOD_FIXED_WRITE_IDENTITY_MISMATCH');}"
)


def fixed_project_write_expression(
    action: str, expected_identity: dict[str, Any] | None, *,
    banks: list[str] | None = None, platforms: list[str] | None = None,
) -> str:
    """Bind trusted data to fixed code; check identity in the write evaluation.

    The caller must supply the original token-bound identity, not discover a new
    project here. This closes the between-request switch window, not native SDK
    reentrancy or any other authoring/Metadata qualification.
    """
    if type(expected_identity) is not dict:
        raise ValueError("An original token-bound FMOD identity is required.")
    expected = {}
    for key in ("project_file", "workspace_id"):
        value = expected_identity.get(key)
        if type(value) is not str or not value.strip():
            raise ValueError("An original token-bound FMOD " + key + " is required.")
        expected[key] = value
    if action == "save":
        body = SAVE_PROJECT_JS
    elif action == "build":
        options = {}
        clean_banks = _build_names(banks, "bank")
        clean_platforms = _build_names(platforms, "platform")
        if clean_banks:
            options["banks"] = clean_banks
        if clean_platforms:
            options["platforms"] = clean_platforms
        call = "studio.project.build(" + json.dumps(options, ensure_ascii=True) + ")" if options else "studio.project.build()"
        body = (
            "(function(){var success=!!" + call + ";return JSON.stringify({"
            "success:success,filePath:String(studio.project.filePath||''),"
            "workspaceId:String(studio.project.workspace.id)});})()"
        )
    else:
        raise ValueError("Unknown fixed FMOD write action.")
    return (
        "(function(){var expected=" + json.dumps(expected, ensure_ascii=True, sort_keys=True)
        + ";" + _PROJECT_IDENTITY_GUARD_JS + "return " + body + ";})()"
    )


def fixed_project_write_binding(action: str, expected_identity: dict[str, Any], **options: Any) -> dict[str, Any]:
    script = fixed_project_write_expression(action, expected_identity, **options)
    return {
        "action": action,
        "expected_project_file": expected_identity["project_file"],
        "expected_workspace_id": expected_identity["workspace_id"],
        "script_sha256": hashlib.sha256(script.encode("utf-8")).hexdigest(),
    }


def verify_fixed_project_write_source(script: str, expected_sha256: str | None) -> None:
    if type(expected_sha256) is not str or re.fullmatch(r"[0-9a-f]{64}", expected_sha256) is None:
        raise ValueError("The original token-bound fixed-write source hash is required.")
    if hashlib.sha256(script.encode("utf-8")).hexdigest() != expected_sha256:
        raise ValueError("Fixed FMOD write source changed after preview; no dispatch.")

_BUILD_NAME_RE = re.compile(r"^[^/\\\r\n\x00\"'`;{}]{1,128}$")
_PROPERTY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")

_GUID_RE = re.compile(r"^\{[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\}$")
_PATH_RE = re.compile(r"^(event|snapshot|bank|bus|vca|asset|parameter|effect|tag|profilersession):/[^\r\n\"'`;{}]*$")
_ENTITY_RE = re.compile(r"^[A-Za-z][A-Za-z0-9]{0,63}$")


def is_object_ref(value: str) -> bool:
    """True for a GUID or a typed project path, the two things lookup accepts."""
    return bool(_GUID_RE.match(value) or _PATH_RE.match(value))


def _build_names(values: list[str] | None, label: str) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for raw in values or []:
        value = str(raw)
        if value.startswith("bank:/") and label == "bank":
            value = value[len("bank:/") :]
        if not _BUILD_NAME_RE.fullmatch(value):
            raise ValueError("Unsafe FMOD " + label + " name: " + repr(raw))
        key = value.casefold()
        if key in seen:
            continue
        seen.add(key)
        result.append(value)
    return result


def is_entity_name(value: str) -> bool:
    return bool(_ENTITY_RE.match(value))


@dataclass(frozen=True, slots=True)
class FmodProjectPaths:
    """Filesystem layout derived from the open project's .fspro path.

    Studio reports ``filePath`` with forward slashes; the derived paths keep that
    form so they compare cleanly against what Studio itself returns.
    """

    project_file: str
    project_dir: str
    metadata_dir: str
    assets_dir: str
    build_root: str
    unsaved_dir: str
    unsaved_metadata_dir: str

    @classmethod
    def from_project_file(cls, project_file: str) -> "FmodProjectPaths":
        # Studio commonly reports a Windows path even when this code is being
        # inspected or tested on another host. ``os.sep`` describes the host,
        # not the wire value, so always normalize backslashes explicitly.
        posix = PurePosixPath(str(project_file).replace("\\", "/"))
        root = posix.parent
        return cls(
            project_file=str(posix),
            project_dir=str(root),
            metadata_dir=str(root / "Metadata"),
            assets_dir=str(root / "Assets"),
            build_root=str(root / "Build"),
            unsaved_dir=str(root / ".unsaved"),
            # The dirty predicate. Not the parent: .unsaved also holds UI state
            # and a path-mapping file that are present with nothing pending.
            unsaved_metadata_dir=str(root / ".unsaved" / "Metadata"),
        )

    def to_dict(self) -> dict[str, str]:
        return {
            "project_file": self.project_file,
            "project_dir": self.project_dir,
            "metadata_dir": self.metadata_dir,
            "assets_dir": self.assets_dir,
            "build_root": self.build_root,
            "unsaved_dir": self.unsaved_dir,
            "unsaved_metadata_dir": self.unsaved_metadata_dir,
        }


def derive_project_key(workspace_id: str, project_file: str) -> str:
    """Namespace key for snapshots and presets.

    Composite on purpose. The workspace GUID alone is not enough: a copied
    project (a branch, an artist's duplicate, a Save As) keeps the same GUID, so
    two live working copies would share one snapshot directory and corrupt each
    other's rollback. A path hash alone is not enough either: moving the project
    would orphan its history. The project name is useless here because the
    .fspro is an 88-byte stub that does not contain one.
    """
    guid = (workspace_id or "").strip("{}").replace("-", "").lower()
    normalized = str(project_file).replace("\\", "/").casefold()
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:8]
    return "{0}-{1}".format(guid[:12] or "unknown", digest)


class FmodBackendAdapter:
    """Adapts FMOD Studio's scripting terminal to the BackendAdapter contract."""

    target = "fmod"

    def __init__(self, client: FmodStudioTcp | None = None) -> None:
        # Never connects here: a machine with no FMOD must still be able to list
        # tools and validate plans offline.
        self._client = client if client is not None else FmodStudioTcp()
        self._cached: BackendInfo | None = None

    @property
    def client(self) -> FmodStudioTcp:
        return self._client

    @property
    def tool_name(self) -> str:
        return "FMOD Studio"

    @property
    def messages(self) -> BackendMessages:
        return FMOD_MESSAGES

    @property
    def apply_lock(self) -> Any:
        # The client serializes its own socket; there is no separate plan lock
        # yet because no FMOD write path exists.
        return None

    @property
    def apply_enabled(self) -> bool:
        """The legacy generic executor is never an FMOD write entry point.

        MCP-003 is exposed only through the dedicated token-gated pipeline; this
        flag keeps ``apply_operation_plan`` from becoming a bypass.
        """
        return False

    # -- identity / health -------------------------------------------------

    def info(self) -> BackendInfo:
        if self._cached is not None:
            return self._cached
        return self._describe(connected=False)

    def check_connection(self, *, deep: bool = False) -> BackendInfo:
        try:
            raw = self._read_identity(deep=deep)
        except FmodError as exc:
            # Not connected, busy, or bridgeless are all legitimate answers to a
            # status probe; the caller asked precisely to find out.
            info = self._describe(connected=False, warnings=(str(exc),))
            self._cached = info
            return info

        version = raw.get("version") or {}
        version_tuple = (
            int(version.get("productVersion") or 0),
            int(version.get("majorVersion") or 0),
            int(version.get("minorVersion") or 0),
        )
        warnings: list[str] = []
        if not (MIN_TOOL_VERSION <= version_tuple < MAX_TOOL_VERSION):
            warnings.append(
                "FMOD Studio {0} is outside the supported range {1} to {2}; "
                "write capabilities are withheld.".format(
                    ".".join(str(part) for part in version_tuple),
                    ".".join(str(part) for part in MIN_TOOL_VERSION),
                    ".".join(str(part) for part in MAX_TOOL_VERSION),
                )
            )
        if not raw.get("bridge"):
            warnings.append(
                "The MCP bridge is not loaded in this project, so only read-only "
                "capabilities are available. Install it with install_fmod_bridge; "
                "the tool loads the reviewed source directly over the socket."
            )

        project_file = str(raw.get("filePath") or "")
        workspace_id = str(raw.get("workspaceId") or "")
        if not project_file:
            # Measured: filePath is the empty string until the project is saved.
            # Without a file there is no Metadata to snapshot, so a write here
            # could not be rolled back. Say that plainly.
            warnings.append(
                "This FMOD project has never been saved, so it has no files on "
                "disk. Snapshots, the unsaved-edits guard and change detection all "
                "need a saved project, so those capabilities are withheld. Save the "
                "project first."
            )
        info = self._describe(
            connected=True,
            tool_version=str(version.get("text") or ""),
            version_tuple=version_tuple,
            project_path=project_file,
            project_key=derive_project_key(workspace_id, project_file) if project_file else "",
            warnings=tuple(warnings),
            details={
                "workspace_id": workspace_id,
                "build_number": version.get("buildNumber"),
                "os": raw.get("os"),
                "application_path": raw.get("applicationPath"),
                "paths": FmodProjectPaths.from_project_file(project_file).to_dict() if project_file else {},
                "peer": self._client.peer,
                "banner": list(self._client.banner),
            },
            version_ok=MIN_TOOL_VERSION <= version_tuple < MAX_TOOL_VERSION,
            project_saved=bool(project_file),
            # The identity probe already asked the bridge for its VERSION, so this
            # costs no extra round trip.
            bridge_version=str(raw.get("bridge") or ""),
        )
        self._cached = info
        return info

    def connect(self) -> Any:
        """Open the channel, raising on failure, unlike :meth:`check_connection`."""
        return self._client.connect()

    def _read_identity(self, *, deep: bool = False, include_bridge: bool = True) -> dict[str, Any]:
        """One round trip for everything a status tool needs.

        Deliberately a single pre-authored expression rather than several calls:
        each round trip costs a socket turnaround, and a status probe should be
        one question.
        """
        script = (
            "JSON.stringify({"
            "filePath:studio.project.filePath,"
            "workspaceId:String(studio.project.workspace.id),"
            "applicationPath:studio.application.filePath,"
            "os:studio.os.platform,"
            "version:{productVersion:studio.version.productVersion,"
            "majorVersion:studio.version.majorVersion,"
            "minorVersion:studio.version.minorVersion,"
            "buildNumber:studio.version.buildNumber,"
            "text:studio.version.toString()},"
            "hasMenuItems:(typeof studio.menu.menuItems==='function'),"
            "bridge:" + (
                "(typeof " + BRIDGE_GLOBAL + "==='undefined'?null:" + BRIDGE_GLOBAL + ".VERSION)"
                if include_bridge else "null"
            ) + "})"
        )
        reply = self._client.evaluate(script, kind="read")
        payload = reply.json()
        if not isinstance(payload, dict):
            raise FmodError("Unexpected identity payload from FMOD Studio.")
        return payload

    def capture_native_process_witness(self):
        """Fixed read-only application discovery + original socket/OS capture.

        No caller-supplied PID/image, SDK dispatch or terminal/release authority.
        This is an evidence component only, not a public MCP tool.
        """
        witness = None
        try:
            with self._client.local_read_session():
                before = self._read_identity(include_bridge=False)
                witness = self._client.capture_native_process_witness(
                    expected_image_path=before.get('applicationPath'))
                if self._read_identity(include_bridge=False) != before:
                    raise FmodError('Studio identity changed during original process capture.')
                self._client.require_native_process_witness(witness)
                return witness
        except BaseException:
            if witness is not None: witness.close()
            raise

    def _describe(
        self,
        *,
        connected: bool,
        tool_version: str = "",
        version_tuple: tuple[int, ...] = (),
        project_path: str = "",
        project_key: str = "",
        warnings: tuple[str, ...] = (),
        details: dict[str, Any] | None = None,
        version_ok: bool = False,
        project_saved: bool = False,
        bridge_version: str = "",
    ) -> BackendInfo:
        capabilities = self.capabilities if (connected and version_ok) else frozenset()
        if capabilities and not project_saved:
            capabilities = capabilities - NEEDS_PROJECT_FILE
        return BackendInfo(
            target="fmod",
            connected=connected,
            tool_name=self.tool_name,
            tool_version=tool_version,
            version_tuple=tuple(version_tuple),
            # The .fspro is an 88-byte stub with no name inside, so the folder is
            # the only human-facing identity available.
            project_name=PurePosixPath(project_path).stem if project_path else "",
            project_path=project_path,
            project_key=project_key,
            capabilities=capabilities,
            supported_operations=self.supported_operations,
            unsupported_operations=self.unsupported_operations,
            # Which execution path would answer, which is the only thing this
            # field is for. It used to be the hardcoded read-only value, so a
            # project with a loaded, write-capable bridge still reported
            # "fmod-l0-readonly" -- the field contradicted observable state, which
            # is worse than not having it.
            executor_id=(
                "fmod-bridge-" + bridge_version if bridge_version else "fmod-l0-readonly"
            ),
            warnings=warnings,
            details={**(details or {}), "project_saved": project_saved},
        )

    # -- operation handlers ------------------------------------------------

    @property
    def operation_handlers(self) -> object | None:
        # The generic executor has no FMOD write handlers. Supported operations
        # are advertised for the dedicated token-gated Apply pipeline only.
        return None

    # -- capability / schema ----------------------------------------------

    @property
    def capabilities(self) -> frozenset[Capability]:
        return FMOD_CAPABILITIES

    @property
    def supported_operations(self) -> frozenset[str]:
        # Executable only through apply_fmod_operation_plan, whose token/snapshot
        # pipeline is the security boundary. The generic executor remains off.
        from batchweaponiser.fmod.fmod_project_mixer import MIXER_PLAN_OPERATIONS

        return frozenset(FMOD_OPERATION_SPECS.keys() - MIXER_PLAN_OPERATIONS.keys())

    @property
    def plannable_operations(self) -> frozenset[str]:
        return frozenset(FMOD_OPERATION_SPECS)

    @property
    def unsupported_operations(self) -> frozenset[str]:
        from batchweaponiser.core.operation_plan import OPERATION_SPECS

        # This reports frozen Wwise vocabulary that has no FMOD planning spec.
        return frozenset(set(OPERATION_SPECS) - set(FMOD_OPERATION_SPECS))

    def has_capability(self, capability: Capability) -> bool:
        return capability in self.capabilities

    def require_capability(self, capability: Capability) -> None:
        if not self.has_capability(capability):
            raise CapabilityUnsupported(self.target, capability)

    def operation_spec(self, op_type: str):
        return FMOD_OPERATION_SPECS.get(op_type)

    def required_fields(self, op_type: str) -> tuple[str, ...]:
        spec = self.operation_spec(op_type)
        return spec.required if spec else ()

    def is_authoring_mutating(self, op_type: str) -> bool:
        return op_type in FMOD_MUTATING_OPERATION_TYPES

    def is_filesystem(self, op_type: str) -> bool:
        return op_type == "import_audio"

    def is_read_only(self, op_type: str) -> bool:
        return op_type in FMOD_READ_ONLY_OPERATION_TYPES

    def validate_operation_offline(
        self, op: Operation, prior_refs: set[str]
    ) -> tuple[list[str], list[str]]:
        return validate_offline(op, prior_refs)

    def projected_result_refs(self, op: Operation) -> set[str]:
        return projected_refs(op)

    def prepare_validation(self) -> dict[str, Any]:
        """Read-only live prerequisites for an FMOD validation pass."""
        info = self.check_connection()
        result: dict[str, Any] = {
            "connected": info.connected,
            "version_ok": bool(info.connected and MIN_TOOL_VERSION <= info.version_tuple < MAX_TOOL_VERSION),
            "project_saved": bool(info.project_path),
            "project_path": info.project_path,
            "workspace_id": (info.details or {}).get("workspace_id"),
            "dirty_known": False,
            "dirty": None,
            "bridge_loaded": False,
            "bridge_matches": False,
            "session_open": None,
            "apply_ready": False,
            "problems": list(info.warnings),
        }
        if not info.connected:
            return result

        dirty = self.is_dirty()
        result["dirty_known"] = bool(dirty.get("known"))
        result["dirty"] = dirty.get("dirty")
        if not dirty.get("known"):
            result["problems"].append(str(dirty.get("reason") or "dirty state is unknown"))
        elif dirty.get("dirty"):
            result["problems"].append("FMOD project has unsaved Metadata changes.")

        try:
            hello = self.bridge_hello(client="batchweaponiser-mcp-validator")
            from batchweaponiser.fmod.fmod_install import read_bridge_source

            source = read_bridge_source()
            result["bridge_loaded"] = True
            result["bridge_version"] = hello.get("bridgeVersion")
            result["bridge_schema"] = hello.get("apiSchema")
            result["bridge_source_file"] = hello.get("sourceFile")
            result["session_open"] = bool(hello.get("sessionOpen"))
            result["bridge_matches"] = (
                str(hello.get("bridgeVersion") or "") == source.version
                and int(hello.get("apiSchema") or -1) == source.api_schema
            )
            if not result["bridge_matches"]:
                result["problems"].append(
                    "Loaded bridge version/schema does not match the packaged source."
                )
            if result["session_open"]:
                result["problems"].append("The bridge already has an open plan session.")
        except Exception as exc:
            result["problems"].append("Bridge handshake failed: " + str(exc))

        result["apply_ready"] = bool(
            result["connected"]
            and result["version_ok"]
            and result["project_saved"]
            and result["dirty_known"]
            and not result["dirty"]
            and result["bridge_matches"]
            and result["session_open"] is False
        )
        return result

    def validate_operation_live(
        self, op: Operation, prior_refs: set[str]
    ) -> tuple[list[str], list[str]]:
        """Resolve only existing objects; this method never invokes a write call."""
        from batchweaponiser.fmod.fmod_project_mixer import MIXER_PLAN_OPERATIONS, validate_mixer_reference_types

        if op.type in MIXER_PLAN_OPERATIONS:
            try:
                validate_mixer_reference_types(self, op.type, op.data)
            except (TypeError, ValueError, OverflowError) as exc:
                return [str(exc)], []
            return [], ["Project mixer reference types resolved. Native creation and rollback are not qualified."]
        from batchweaponiser.fmod.fmod_namespace_verification import namespace_count_request
        namespace_counts = op.type == 'verify' and namespace_count_request(op.data)
        errors: list[str] = []
        warnings: list[str] = []
        from batchweaponiser.fmod.fmod_envelope_creation import standalone_envelope, ENVELOPE_INSTRUMENT_ENTITIES
        expected_entities = {
            "import_audio": {},
            "create_event_folder": {
                "parent_folder": frozenset({"EventFolder", "MasterEventFolder"})
            },
            "create_event": {
                "parent_folder": frozenset({"EventFolder", "MasterEventFolder"})
            },
            "add_single_instrument": {
                "event": frozenset({"Event"}),
                "audio_file": frozenset({"AudioFile"}),
            },
            "create_bank": {
                "parent_folder": frozenset({"BankFolder", "MasterBankFolder"})
            },
            "create_mixer_group": {
                "output": frozenset({"MixerGroup", "MixerMaster"})
            },
            "assign_to_bank": {
                "event": frozenset({"Event"}),
                "bank": frozenset({"Bank"}),
            },
            "route_event_output": {
                "event": frozenset({"Event"}),
                "bus": frozenset({"MixerGroup", "MixerMaster"}),
            },
            "attach_parameter_preset": {
                "event": frozenset({"Event"}),
                "parameter": frozenset({"ParameterPreset"}),
            },
            "create_group_track": {"event": frozenset({"Event"})},
            "create_marker_track": {"event": frozenset({"Event"})},
            "add_parameter_condition": {"event": frozenset({"Event"}), "parameter": frozenset({"ParameterPreset"})},
            "create_timeline_track": {"event": frozenset({"Event"})},
            "add_timeline_multi_instrument": {"event": frozenset({"Event"}), "track": frozenset({"GroupTrack"})},
            "add_timeline_event_instrument": {"event": frozenset({"Event"}), "track": frozenset({"GroupTrack"}), "target_event": frozenset({"Event"})},
            "add_timeline_programmer_sound": {"event": frozenset({"Event"}), "track": frozenset({"GroupTrack"})},
            "add_playlist_single_sound": {"container": frozenset({"MultiSound"}), "audio_file": frozenset({"AudioFile"})},
            "add_command_sound": {"event": frozenset({"Event"}),
                "command_target": frozenset({"Event", "Snapshot", "GameParameter"})},
            "initialize_playlist_weights": {"container": frozenset({"MultiSound"})},
            "set_playlist_weights": {"event": frozenset({"Event"}), "container": frozenset({"MultiSound"})},
            "copy_playlist_modes": {"event": frozenset({"Event"}), "container": frozenset({"MultiSound"}),
                "source_event": frozenset({"Event"}), "source_container": frozenset({"MultiSound"})},
            "add_parameter_single_instrument": {
                "track": frozenset({"GroupTrack"}),
                "parameter": frozenset({"ParameterProxy"}),
                "audio_file": frozenset({"AudioFile"}),
            },
            "add_instrument_adsr": {"instrument": ENVELOPE_INSTRUMENT_ENTITIES if standalone_envelope(op) else frozenset({"SingleSound"}), "event": frozenset({"Event"})},
            "set_event_max_voices": {"event": frozenset({"Event"})},
            "set_reference": {"event": frozenset({"Event"})},
            "verify_parameter_selector": {
                "event": frozenset({"Event"}),
                "parameter": frozenset({"ParameterPreset"}),
            },
        }.get(op.type, {})

        if op.type == "import_audio":
            source = Path(str(op.data.get("source_file") or ""))
            if not source.is_absolute():
                errors.append("source_file must be absolute: " + str(source))
            elif not source.is_file():
                errors.append("source_file does not exist or is not a file: " + str(source))
            elif source.suffix.lower() != ".wav":
                errors.append("source_file must be a .wav file: " + str(source))
            paths = self.project_paths()
            if paths is not None:
                try:
                    relative = asset_relative_path(
                        source.name, op.data.get("asset_subdir", "")
                    )
                except ValueError as exc:
                    errors.append(str(exc))
                    relative = ""
                destination = Path(paths.assets_dir) / Path(relative)
                if relative and destination.exists():
                    errors.append(
                        "The requested FMOD Assets destination already exists; refusing to overwrite or deduplicate it: "
                        + str(destination)
                    )
            try:
                asset_subdir = normalize_asset_subdir(
                    str(op.data.get("asset_subdir") or "")
                )
            except ValueError as exc:
                errors.append(str(exc))
                asset_subdir = ""
            if asset_subdir:
                folder_ref = "asset:/" + asset_subdir
                folder = self.resolve(folder_ref)
                if folder is None:
                    errors.append(
                        "The classified Assets destination must already exist as a Studio-visible FMOD AssetFolder before preview: "
                        + folder_ref
                    )
                elif folder.get("entity") != "EncodableAsset":
                    errors.append(
                        "The classified Assets destination resolves to "
                        + str(folder.get("entity"))
                        + ", expected EncodableAsset: "
                        + folder_ref
                    )
        for field in reference_fields(op.type):
            if namespace_counts:
                # Folder getPath/lookup is not a complete namespace resolver.
                # The dedicated check resolves its root in the full census.
                continue
            ref = op.data.get(field)
            if not isinstance(ref, str) or ref.startswith("op:"):
                continue
            found = self.resolve(ref)
            if op.type == "verify" and op.data.get("check") == "object_absent":
                if found is not None:
                    errors.append("Object expected absent still exists: " + ref)
                continue
            if found is None:
                errors.append(field + " does not resolve in the open FMOD project: " + ref)
                continue
            expected = expected_entities.get(field)
            if expected and found.get("entity") not in expected:
                errors.append(
                    field + " resolves to " + str(found.get("entity"))
                    + ", expected one of " + ", ".join(sorted(expected)) + ": " + ref
                )
            elif op.type == "create_event" and field == "parent_folder":
                name = op.data.get("name")
                if isinstance(name, str) and name:
                    try:
                        if self._event_folder_name_exists(found.get("id"), name):
                            errors.append("Event name is already occupied in " + ref + ": " + name)
                    except (FmodError, ValueError) as exc:
                        errors.append("Cannot verify Event name availability in " + ref + ": " + str(exc))

        for ref in self.projected_result_refs(op):
            if ref.startswith("op:"):
                continue
            if self.resolve(ref) is not None:
                errors.append("Projected result already exists: " + ref)

        from batchweaponiser.fmod.fmod_relationship_checks import graph_relationship_check
        graph_membership = op.type == 'verify' and graph_relationship_check(op.data)
        if op.type == 'verify' and (op.data.get('check') in {'object_properties', 'descendant_counts', 'object_reference', 'soundbank_inclusion', 'playlist_configuration', 'command_configuration', 'event_action'} or graph_membership):
            deferred_fields = {'object_reference': ('ref', 'event', 'expected'),
                              'relationship_contains': ('ref', 'event', 'expected'),
                              'soundbank_inclusion': ('ref', 'object_ref')}.get(op.data.get('check'), ('ref',))
            refs = [op.data.get(field, '') for field in deferred_fields]
            if op.data.get('check') == 'event_action':
                from batchweaponiser.fmod.fmod_event_action_verification import event_action_refs
                refs = event_action_refs(op.data)
            if op.data.get('check') == 'command_configuration':
                from batchweaponiser.fmod.fmod_command_verification import command_check_refs
                refs = command_check_refs(op.data)
            if op.data.get('check') == 'playlist_configuration':
                from batchweaponiser.fmod.fmod_playlist_verification import playlist_check_refs
                refs = playlist_check_refs(op.data)
            if not any(str(ref).startswith('op:') for ref in refs):
                from batchweaponiser.fmod.fmod_verify import verify_fmod_readonly
                try:
                    verify_fmod_readonly(self, op.data)
                except ValueError as exc:
                    errors.append(str(exc))
        if op.type in {"set_property", "verify"} and not namespace_counts and not graph_membership:
            ref = op.data.get("ref")
            if isinstance(ref, str) and not ref.startswith("op:"):
                described = self.describe_object(ref)
                if described is not None:
                    self._validate_described_object(op, described, errors, warnings)
        if op.type == "set_property":
            from batchweaponiser.fmod.fmod_scalars import is_scoped_scalar, validate_scalar_graph
            if is_scoped_scalar(op.data):
                try:
                    validate_scalar_graph(self, op.data)
                except ValueError as exc:
                    errors.append(str(exc))
            elif op.data.get('property')=='isCutoff':
                target=self.resolve(op.data.get('ref')) or {}
                if target.get('entity')=='MultiSound':
                    errors.append('MultiSound Cut requires the scoped complete-graph pipeline')
        if op.type == 'copy_playlist_modes':
            from batchweaponiser.fmod.fmod_playlist_modes import (
                is_new_target_mode_copy, validate_mode_graphs, validate_mode_source_graphs)
            try:
                if is_new_target_mode_copy(op.data):
                    validate_mode_source_graphs(self, op.data)
                else:
                    validate_mode_graphs(self, op.data)
            except (ValueError, KeyError, TypeError) as exc:
                errors.append(str(exc))
        if op.type == 'set_playlist_weights':
            from batchweaponiser.fmod.fmod_playlist_edit import validate_weight_graph
            try:
                validate_weight_graph(self, op.data)
            except (ValueError, KeyError, TypeError) as exc:
                errors.append(str(exc))
        if op.type == "set_reference":
            from batchweaponiser.fmod.fmod_references import validate_reference_graph
            try:
                validate_reference_graph(self, op.data)
            except ValueError as exc:
                errors.append(str(exc))
        if op.type == "assign_to_bank" and "expected_banks" in op.data:
            from batchweaponiser.fmod.fmod_references import validate_bank_assignment_graph
            try:
                validate_bank_assignment_graph(self, op.data)
            except ValueError as exc:
                errors.append(str(exc))
        if op.type == "verify_parameter_selector":
            event_ref = op.data.get("event")
            parameter_ref = op.data.get("parameter")
            if isinstance(event_ref, str) and not event_ref.startswith("op:"):
                graph = self.inspect_event_graph(event_ref, max_nodes=10000)
                if not graph.get("complete") or not graph.get("graph_sha256"):
                    errors.append("Event graph is incomplete; parameter-selector validation is refused")
                expected = op.data.get("expected_event_graph_sha256")
                if not expected or graph.get("graph_sha256") != expected:
                    errors.append("Event topology changed after the selector draft")
            if isinstance(parameter_ref, str) and not parameter_ref.startswith("op:"):
                parameter = self.describe_selector_parameter(parameter_ref)
                expected = op.data.get("expected_parameter_sha256")
                if not expected or parameter.get("parameter_sha256") != expected:
                    errors.append("Parameter definition changed after the selector draft")
                if (not parameter.get("found") or parameter.get("problems")
                        or parameter.get("parameter_type") not in {"UserDiscrete", "UserEnumeration"}):
                    errors.append("Parameter definition is incomplete or unsupported")
                for mapping in op.data.get("mappings") or []:
                    slot = mapping.get("parameter_value")
                    labels = parameter.get("enumeration_labels") or []
                    if parameter.get("parameter_type") == "UserEnumeration":
                        if type(slot) is not int or not 0 <= slot < len(labels):
                            errors.append("selector slot is outside the exact parameter labels")
                        elif mapping.get("label") is not None and mapping["label"] != labels[slot]:
                            errors.append("selector label differs from the parameter definition")
                    elif parameter.get("parameter_type") == "UserDiscrete":
                        minimum, maximum = parameter.get("minimum"), parameter.get("maximum")
                        if (type(slot) is not int or type(minimum) not in (int, float)
                                or type(maximum) not in (int, float) or not minimum <= slot <= maximum):
                            errors.append("selector slot is outside the discrete parameter range")
        return errors, warnings

    @staticmethod
    def _validate_described_object(
        op: Operation,
        described: dict[str, Any],
        errors: list[str],
        warnings: list[str],
    ) -> None:
        props = described.get("properties") or {}
        relationships = described.get("relationships") or {}
        if op.type == "set_property":
            prop = op.data.get("property")
            if prop not in props:
                errors.append("Property is not exposed by this FMOD object: " + str(prop))
            elif "expected_current" in op.data and props.get(prop) != op.data.get("expected_current"):
                errors.append("Property current value does not match expected_current: " + str(prop))
            return
        check = op.data.get("check")
        if check == "property_equals":
            prop = op.data.get("property")
            from batchweaponiser.fmod.fmod_scalars import scalar_equal
            if prop not in props or not scalar_equal(props[prop], op.data.get("expected")):
                errors.append("Property does not equal expected value: " + str(prop))
        elif check == "relationship_contains":
            relationship = op.data.get("relationship")
            detail = relationships.get(relationship) or {}
            destinations = detail.get("destinations") or []
            if op.data.get("expected") not in destinations:
                if int(detail.get("count") or 0) > len(destinations):
                    warnings.append(
                        "Relationship sample is truncated; membership could not be proven: "
                        + str(relationship)
                    )
                else:
                    errors.append("Relationship does not contain expected destination: " + str(relationship))

    # -- transaction -------------------------------------------------------

    def begin_transaction(
        self,
        plan_id: str,
        declared_targets: tuple[str, ...] = (),
    ) -> TransactionHandle:
        raise CapabilityUnsupported(self.target, Capability.NATIVE_TRANSACTION)

    def commit_transaction(self, tx: TransactionHandle) -> None:
        raise CapabilityUnsupported(self.target, Capability.NATIVE_TRANSACTION)

    def rollback_transaction(self, tx: TransactionHandle) -> bool:
        # False, never True: this backend cannot confirm a rollback, and saying
        # otherwise would be the one lie the whole safety design rests on.
        return False

    # -- read-only project queries -----------------------------------------

    def project_paths(self) -> FmodProjectPaths | None:
        """Derived filesystem layout, or None when there is nothing on disk yet."""
        info = self.check_connection()
        if not info.connected or not info.project_path:
            return None
        return FmodProjectPaths.from_project_file(info.project_path)

    def is_dirty(self) -> dict[str, Any]:
        """Whether the open project has unsaved authoring edits.

        The predicate is a non-empty ``.unsaved/Metadata``, not a non-empty
        ``.unsaved``: measured twice, that parent directory holds UI state and a
        path-mapping file while the project is perfectly clean, and Studio
        removes the whole directory once there is nothing pending at all.
        """
        info = self.check_connection()
        if not info.connected:
            return {"known": False, "dirty": None, "reason": "not connected"}
        if not info.project_path:
            # Everything is pending in an unsaved project, and none of it is on
            # disk to be found. Reporting "clean" here would be the worst answer.
            return {
                "known": False,
                "dirty": None,
                "reason": "project has never been saved, so it has no files on disk",
            }
        paths = FmodProjectPaths.from_project_file(info.project_path)
        if info.version_tuple >= (2, 3, 14):
            # Studio 2.03.14 restricts system.readDir over Script Server. This is
            # a runtime-selected, identity-bound local reader, not an exception
            # fallback that turns failed Studio reads into a clean project.
            from batchweaponiser.fmod.fmod_local_unsaved import read_local_unsaved
            return read_local_unsaved(self)
        try:
            files = self._read_dir(paths.unsaved_metadata_dir)
        except FmodError as exc:
            return {
                "known": False,
                "dirty": None,
                "reason": "could not read .unsaved/Metadata from Studio: " + str(exc),
                "unsaved_metadata_dir": paths.unsaved_metadata_dir,
            }
        return {
            "known": True,
            "dirty": bool(files),
            "unsaved_metadata_dir": paths.unsaved_metadata_dir,
            "pending_files": files,
        }

    def _read_dir(self, directory: str) -> list[str]:
        """List a directory from inside Studio.

        Asking Studio rather than the local filesystem is deliberate: if the two
        disagree, Studio has a different project open than the caller thinks, and
        that is exactly the mistake worth catching before any write.
        """
        script = (
            "(function(){var out=[];var items=studio.system.readDir("
            + json.dumps(directory)
            + ");if(items){for(var i=0;i<items.length;i++){out.push(String(items[i]));}}"
            "return JSON.stringify(out);})()"
        )
        payload = self._client.evaluate(script, kind="read").json()
        if not isinstance(payload, list):
            raise FmodError("Studio returned an invalid directory listing for " + directory)
        # readDir reports the "." and ".." entries. Without dropping them an
        # empty directory reads as non-empty, which would make every project
        # look dirty and block every write.
        return [str(item) for item in payload if str(item) not in (".", "..")]

    def resolve(self, ref: str, *, include_deleted: bool = False) -> dict[str, Any] | None:
        """Look up one object by GUID or typed path.

        A deleted object is not reported as found. Measured: lookup by GUID still
        returns a tombstone with ``isValid`` false, while lookup by path correctly
        returns nothing -- so a caller asking whether something exists would get
        opposite answers depending on which form of reference they happened to
        use. Pass ``include_deleted`` to see tombstones, which is what a residue
        check after a rollback wants.
        """
        if not is_object_ref(ref):
            raise ValueError(
                "Not a valid FMOD object reference: expected a {guid} or a "
                "typed path such as event:/folder/name, got " + repr(ref)
            )
        script = (
            "(function(){var o=studio.project.lookup(" + json.dumps(ref) + ");"
            "if(!o){return JSON.stringify(null);}"
            "return JSON.stringify({id:String(o.id),entity:String(o.entity),"
            "name:(o.name===undefined?null:String(o.name)),"
            "path:(typeof o.getPath==='function'?String(o.getPath()):null),"
            "isValid:!!o.isValid});})()"
        )
        payload = self._client.evaluate(script, kind="read").json()
        if not isinstance(payload, dict):
            return None
        if not payload.get("isValid") and not include_deleted:
            return None
        return payload

    def _event_folder_name_exists(self, folder_id: str | None, name: str) -> bool:
        """Check direct siblings in the exact folder when typed lookup misses a live Event."""
        if not isinstance(folder_id, str) or not _GUID_RE.fullmatch(folder_id):
            raise ValueError("Event folder GUID is unreadable")
        script = (
            "(function(){var expectedId=" + json.dumps(folder_id) + ";"
            "var eventName=" + json.dumps(name) + ".toLowerCase();"
            "var folder=studio.project.lookup(expectedId);"
            "if(!folder||folder.isValid!==true||String(folder.id).toLowerCase()!==expectedId.toLowerCase()"
            "||(folder.entity!=='EventFolder'&&folder.entity!=='MasterEventFolder')){return JSON.stringify(null);}"
            "var items=folder.items;"
            "if(!items||typeof items==='string'||typeof items.length!=='number'||"
            "items.length<0||items.length%1!==0||items.length>" + str(MAX_LIST_LIMIT) + "){return JSON.stringify(null);}"
            "for(var i=0;i<items.length;i++){var child=items[i];"
            "if(child&&child.isValid===false&&child.id&&child.entity){"
            "var childId=String(child.id),entity=child.entity;child=studio.project.lookup(childId);"
            "if(!child||String(child.id).toLowerCase()!==childId.toLowerCase()||child.entity!==entity){return JSON.stringify(null);}}"
            "if(!child||child.isValid!==true||!child.folder||"
            "String(child.folder.id).toLowerCase()!==expectedId.toLowerCase()||"
            "typeof child.name!=='string'||!child.name){return JSON.stringify(null);}"
            "if(child.name.toLowerCase()===eventName){return JSON.stringify(true);}}"
            "return JSON.stringify(false);})()"
        )
        payload = self._client.evaluate(script, kind="read").json()
        if type(payload) is not bool:
            raise ValueError("Event folder children are unreadable or exceed the inspection limit")
        return payload

    def count_instances(self, entity: str, *, include_derived: bool = False) -> int:
        """How many objects of an entity type the project holds.

        See :meth:`count_instances_detail` for why the two counts differ; prefer
        that when the number is going to be shown to someone.
        """
        detail = self.count_instances_detail(entity)
        if not detail["known"]:
            return -1
        return int(detail["derived"] if include_derived else detail["exact"])

    def count_instances_detail(self, entity: str) -> dict[str, Any]:
        """Both the exact-type and derived-type counts for an entity.

        Reporting one number alone is ambiguous and the gap can be large:
        MixerGroup measured 44 exact against 797 derived, Event 385 against 407.
        Showing both means nobody has to guess which question was answered.

        Both counts exclude deleted objects, which linger in ``findInstances`` with
        ``isValid`` false. ``tombstones`` reports how many were skipped.
        """
        if not is_entity_name(entity):
            raise ValueError("Not a valid FMOD entity name: " + repr(entity))
        script = (
            "(function(){var e=studio.project.model[" + json.dumps(entity) + "];"
            "if(!e){return JSON.stringify(null);}"
            "function live(xs){var n=0;for(var i=0;i<xs.length;i++){"
            "try{if(xs[i].isValid){n++;}}catch(err){}}return n;}"
            "var ex=e.findInstances();var dv=e.findInstances({includeDerivedTypes:true});"
            "var exLive=live(ex);var dvLive=live(dv);"
            "return JSON.stringify({exact:exLive,derived:dvLive,"
            "tombstones:(dv.length-dvLive)});})()"
        )
        payload = self._client.evaluate(script, kind="read").json()
        if not isinstance(payload, dict):
            return {"entity": entity, "known": False, "exact": -1, "derived": -1, "tombstones": 0}
        return {
            "entity": entity,
            "known": True,
            "exact": int(payload.get("exact") or 0),
            "derived": int(payload.get("derived") or 0),
            "tombstones": int(payload.get("tombstones") or 0),
        }

    def project_conventions(self) -> dict[str, Any]:
        """What this Studio session has registered, for a human to trigger.

        Enumerated and never invoked. A project's own menu items are its local
        convention, not something a general-purpose tool should run: the
        reference project's "Build + Auto Export" item, for instance, is a menu
        entry rather than a build callback, so calling build over the wire does
        not trigger it either way.

        Both lists mix sources and are reported raw rather than guessed at:
        ``menuItems`` includes items from the built-in and user script folders as
        well as the project's own, and ``projectFunctions`` lists every callable
        on ``studio.project``, built-ins included. Deciding which entries are
        project-local needs a per-version baseline this adapter does not carry.
        """
        script = (
            "(function(){var out={menuItems:[],projectFunctions:[]};"
            "try{var items=studio.menu.menuItems();"
            "if(items){for(var i=0;i<items.length;i++){"
            "out.menuItems.push(String(items[i].name));}}}catch(e){}"
            "try{for(var k in studio.project){"
            "if(typeof studio.project[k]==='function'){out.projectFunctions.push(String(k));}}}"
            "catch(e){}"
            "return JSON.stringify(out);})()"
        )
        payload = self._client.evaluate(script, kind="read").json()
        if (
            type(payload) is not dict
            or type(payload.get("menuItems")) is not list
            or type(payload.get("projectFunctions")) is not list
        ):
            raise ValueError("project conventions evidence is missing or unreadable")
        return payload

    # Fixed operation, independent of the generic bridge dispatcher. Accept only
    # the bound identifiers and the live evidence returned by our own preview.
    STAGE_PAIRS_SHA256 = "f1c0f12453b361eb8efede6f15a6233358b0d5fab491857d998d46fc6d21a901"

    def stage_pairs_fixed(self, identity, event, stage, phase, *, expected=None):
        source = (Path(__file__).parent / "fmod_bridge" / "nest_stage_pairs.js").read_text("utf-8")
        if hashlib.sha256(source.encode()).hexdigest() != self.STAGE_PAIRS_SHA256:
            raise ValueError("Stage-pair script differs from the reviewed package")
        data = {"project": identity["project_file"], "workspace": identity["workspace_id"],
                "event": event, "stage": stage, "phase": phase, "apply": expected is not None,
                "expected": expected}
        expression = source.strip() + "(" + json.dumps(data, ensure_ascii=True, allow_nan=False) + ")"
        result = self._client.evaluate(expression, kind="read" if expected is None else "apply").json()
        if not isinstance(result, dict) or result.get("event") != event:
            raise ValueError("Unexpected stage-pair reply")
        return result

    def save_project_fixed(self, *, expected_identity: dict[str, Any] | None = None,
                           expected_script_sha256: str | None = None) -> dict[str, Any]:
        """Persist the open project through the one reviewed Save expression.

        No caller script is accepted. The original token-bound identity is
        checked in this same Studio evaluation BEFORE the native call. The
        caller still snapshots/rechecks identity and spends a Save token first;
        post-call identity and Metadata verification remain mandatory.
        """
        script = fixed_project_write_expression("save", expected_identity)
        verify_fixed_project_write_source(script, expected_script_sha256)
        payload = self._client.evaluate(script, kind="save").json()
        if not isinstance(payload, dict):
            raise FmodError("FMOD project.save returned an unexpected payload.")
        return payload

    def build_project_fixed(
        self,
        *,
        banks: list[str] | None = None,
        platforms: list[str] | None = None,
        expected_identity: dict[str, Any] | None = None,
        expected_script_sha256: str | None = None,
    ) -> dict[str, Any]:
        """Build through one reviewed official API expression.

        Only validated bank/platform names are JSON encoded into the fixed call.
        Callers cannot provide JavaScript or invoke a menu item, so project-local
        Build + Auto Export conventions remain unreachable.
        """
        script = fixed_project_write_expression("build", expected_identity, banks=banks, platforms=platforms)
        verify_fixed_project_write_source(script, expected_script_sha256)
        payload = self._client.evaluate(script, kind="build").json()
        if not isinstance(payload, dict):
            raise FmodError("FMOD project.build returned an unexpected payload.")
        return payload


    # -- enumeration -------------------------------------------------------

    def list_instances(
        self,
        entity: str,
        *,
        limit: int = DEFAULT_LIST_LIMIT,
        offset: int = 0,
        include_derived: bool = False,
        include_deleted: bool = False,
    ) -> dict[str, Any]:
        """Objects of one entity type, capped and reporting whether it truncated.

        ``include_derived`` defaults to False, and that default is load-bearing
        rather than cautious. Measured on the reference project: MixerGroup has 44
        exact instances but 797 with derived types, because the derived set pulls
        in every event's internal mixer objects. Asking for "the project's buses"
        and getting 797 rows, most of them not buses, is a wrong answer.

        Deleted objects are excluded unless ``include_deleted`` is set: they linger
        in ``findInstances`` with ``isValid`` false, so counting them would
        over-report a project that has had anything removed.

        Reports ``total`` alongside the page so a caller can tell an empty page
        from an empty project.
        """
        if not is_entity_name(entity):
            raise ValueError("Not a valid FMOD entity name: " + repr(entity))
        capped = max(1, min(int(limit), MAX_LIST_LIMIT))
        start = max(0, int(offset))
        derived_js = "true" if include_derived else "false"
        keep_js = "true" if include_deleted else "false"
        script = (
            "(function(){var e=studio.project.model[" + json.dumps(entity) + "];"
            "if(!e){return JSON.stringify(null);}"
            "var raw=e.findInstances({includeDerivedTypes:" + derived_js + "});"
            "var keepDeleted=" + keep_js + ";var xs=[];var tombstones=0;"
            "for(var i=0;i<raw.length;i++){var ok=false;try{ok=!!raw[i].isValid;}catch(err){ok=false;}"
            "if(ok||keepDeleted){xs.push(raw[i]);}if(!ok){tombstones++;}}"
            "var out=[];var start=" + str(start) + ";var stop=Math.min(xs.length,start+" + str(capped) + ");"
            "for(var j=start;j<stop;j++){var o=xs[j];"
            "out.push({id:String(o.id),entity:String(o.entity),"
            "name:(o.name===undefined?null:String(o.name)),"
            "path:(typeof o.getPath==='function'?String(o.getPath()):null),"
            "isValid:!!o.isValid});}"
            "return JSON.stringify({total:xs.length,tombstones:tombstones,items:out});})()"
        )
        payload = self._client.evaluate(script, kind="read").json()
        if payload is None:
            # Official model[entity] miss returns null. That is an unknown type,
            # not a complete empty page.
            return {
                "entity": entity,
                "known": False,
                "total": 0,
                "items": [],
                "truncated": False,
                "include_derived": include_derived,
                "include_deleted": include_deleted,
                "tombstones": 0,
            }
        if type(payload) is not dict:
            raise ValueError("entity instance list evidence is missing or unreadable")
        total = int(payload.get("total") or 0)
        items = payload.get("items") or []
        return {
            "entity": entity,
            "known": True,
            "include_derived": include_derived,
            "include_deleted": include_deleted,
            # How many deleted-but-not-purged objects were skipped. Surfaced
            # rather than hidden: a non-zero count means this session removed
            # things, which a caller verifying a rollback wants to know.
            "tombstones": int(payload.get("tombstones") or 0),
            "total": total,
            "offset": start,
            "limit": capped,
            "items": items,
            "truncated": start + len(items) < total,
        }

    def describe_object(self, ref: str, *, destination_guids: bool = False) -> dict[str, Any] | None:
        """One object's properties and relationship destinations.

        Iterating a property or relationship map also yields ``toString`` and
        ``dump``, which are methods on the map rather than project data, so both
        are filtered out.
        """
        if not is_object_ref(ref):
            raise ValueError(
                "Not a valid FMOD object reference: expected a {guid} or a "
                "typed path such as event:/folder/name, got " + repr(ref)
            )
        skip = json.dumps(list(_MAP_METHODS))
        destination = "String(d.id)" if destination_guids else "typeof d.getPath==='function'?String(d.getPath()):String(d.id)"
        relationship_cap = 2000 if destination_guids else 20
        script = (
            "(function(){var o=studio.project.lookup(" + json.dumps(ref) + ");"
            "if(!o){return JSON.stringify(null);}"
            "var skip=" + skip + ";"
            "function skipped(k){for(var i=0;i<skip.length;i++){if(skip[i]===k)return true;}return false;}"
            "var props={};for(var k in o.properties){if(skipped(k))continue;"
            "try{var v=o[k];props[k]=(v===undefined||v===null)?null:"
            "((typeof v==='object')?String(v):v);}catch(e){props[k]='<unreadable>';}}"
            "var rels={};for(var r in o.relationships){if(skipped(r))continue;"
            "try{var rel=o.relationships[r];var ds=rel.destinations||[];var paths=[];"
            f"for(var j=0;j<Math.min({relationship_cap},ds.length);j++){{var d=ds[j];"
            f"paths.push({destination});}}"
            "rels[r]={count:ds.length,destinations:paths};}catch(e2){rels[r]={count:-1,destinations:[]};}}"
            "return JSON.stringify({id:String(o.id),entity:String(o.entity),"
            "name:(o.name===undefined?null:String(o.name)),"
            "path:(typeof o.getPath==='function'?String(o.getPath()):null),"
            "isValid:!!o.isValid,properties:props,relationships:rels});})()"
        )
        payload = self._client.evaluate(script, kind="read").json()
        return payload if isinstance(payload, dict) else None

    def describe_mixer_object(self, ref: str) -> dict[str, Any] | None:
        return self.describe_object(ref, destination_guids=True)

    def project_mixer_read_identity(self) -> dict[str, Any]:
        def identity(info: BackendInfo) -> dict[str, Any]:
            if (not info.connected or not info.project_path or not info.tool_version
                    or not MIN_TOOL_VERSION <= info.version_tuple < MAX_TOOL_VERSION
                    or not (info.details or {}).get("project_saved")):
                raise ValueError("Project mixer binding requires a saved project in a supported Studio")
            return {"project_file": info.project_path, "workspace_id": info.details.get("workspace_id"),
                    "studio_version": info.tool_version, "project_key": info.project_key}

        before = identity(self.check_connection())
        dirty = self.is_dirty()
        if dirty.get("known") is not True or dirty.get("dirty") is not False:
            raise ValueError("Project mixer binding requires known clean pending Metadata")
        if identity(self.check_connection()) != before:
            raise ValueError("Studio project changed while checking project mixer identity")
        return before

    def resolve_parameter_preset(self, ref: str) -> dict[str, Any]:
        from batchweaponiser.fmod.fmod_parameter_preset_resolution import resolve_unique_parameter_preset
        return resolve_unique_parameter_preset(self,ref)

    def _official_entity_property_catalog_reader_path(self) -> Path:
        return Path(__file__).parent / "fmod_bridge" / "official_entity_property_catalog_read.js"

    def _official_gameparameter_property_script(self, ref: str, source: str) -> str:
        return (
            "(function(){"
            + source
            + "var receipt=readOfficialEntityPropertyCatalog([\"GameParameter\"],"
            + json.dumps([ref])
            + ");var types={};try{var enumMap=studio.project.parameterType;"
            + "if(enumMap&&typeof enumMap===\"object\"){for(var key in enumMap){"
            + "if(!Object.prototype.hasOwnProperty.call(enumMap,key))continue;"
            + "if(typeof enumMap[key]===\"number\"&&typeof enumMap[key]!==\"boolean\")types[key]=enumMap[key];}}"
            + "else{receipt.problems.push(\"studio.project.parameterType is unavailable\");}}"
            + "catch(error){receipt.problems.push(\"studio.project.parameterType: \"+String(error));}"
            + "receipt.project_parameterType=types;return JSON.stringify(receipt);})()"
        )

    def _evaluate_official_gameparameter_property_snapshot(self, ref: str, source: bytes) -> dict[str, Any]:
        from batchweaponiser.fmod.fmod_core import OFFICIAL_UNFRAMED_EVAL_MAX_WIRE_BYTES
        from batchweaponiser.fmod.fmod_official_gameparameter_properties import (
            LIVE_OFFICIAL_SCHEMA_UNOBTAINED,
            OFFICIAL_BOUNDED_OUTPUT_BYTES,
            official_gameparameter_snapshot_from_catalog_payload,
            official_property_catalog_reader_is_packaged,
        )

        text = source.decode("utf-8")
        if not official_property_catalog_reader_is_packaged(text):
            return {
                "complete": False,
                "problems": ["official entity property catalog reader boundaries are invalid"],
                "catalog": None,
                "instance_map": None,
                "dotted": None,
                "parameter_id": None,
                "enum_map": None,
            }
        script = self._official_gameparameter_property_script(ref, text)
        wire = (script + "\n").encode("utf-8")
        if len(wire) > OFFICIAL_UNFRAMED_EVAL_MAX_WIRE_BYTES:
            return {
                "complete": False,
                "problems": [
                    "official entity property catalog request exceeds the measured unframed Studio eval buffer"
                ],
                "catalog": None,
                "instance_map": None,
                "dotted": None,
                "parameter_id": None,
                "enum_map": None,
            }
        try:
            reply = self._client.evaluate(script, kind="read")
        except Exception as exc:
            return {
                "complete": False,
                "problems": [LIVE_OFFICIAL_SCHEMA_UNOBTAINED + ": " + str(exc)],
                "catalog": None,
                "instance_map": None,
                "dotted": None,
                "parameter_id": None,
                "enum_map": None,
            }
        raw = reply.value
        if type(raw) is not str:
            return {
                "complete": False,
                "problems": ["official entity property catalog reply is unreadable"],
                "catalog": None,
                "instance_map": None,
                "dotted": None,
                "parameter_id": None,
                "enum_map": None,
            }
        if len(raw.encode("utf-8")) > OFFICIAL_BOUNDED_OUTPUT_BYTES:
            return {
                "complete": False,
                "problems": ["official entity property catalog reply exceeded the bounded 64KiB output"],
                "catalog": None,
                "instance_map": None,
                "dotted": None,
                "parameter_id": None,
                "enum_map": None,
            }
        try:
            payload = reply.json()
        except Exception:
            return {
                "complete": False,
                "problems": ["official entity property catalog reply was truncated or was not JSON"],
                "catalog": None,
                "instance_map": None,
                "dotted": None,
                "parameter_id": None,
                "enum_map": None,
            }
        return official_gameparameter_snapshot_from_catalog_payload(payload, ref=ref)

    def _read_official_gameparameter_properties_two_pass(self, ref: str) -> tuple[dict[str, Any], dict[str, Any], str | None, list[str]]:
        from batchweaponiser.fmod.fmod_official_gameparameter_properties import (
            LIVE_OFFICIAL_SCHEMA_UNOBTAINED,
            live_official_property_two_read_is_consistent,
        )

        path = self._official_entity_property_catalog_reader_path()
        try:
            source = path.read_bytes()
        except OSError as exc:
            empty = {
                "complete": False,
                "problems": [LIVE_OFFICIAL_SCHEMA_UNOBTAINED + ": " + str(exc)],
                "catalog": None,
                "instance_map": None,
                "dotted": None,
                "parameter_id": None,
                "enum_map": None,
            }
            return empty, empty, None, list(empty["problems"])
        reader_sha256 = hashlib.sha256(source).hexdigest()
        first = self._evaluate_official_gameparameter_property_snapshot(ref, source)
        second = self._evaluate_official_gameparameter_property_snapshot(ref, source)
        if path.read_bytes() != source:
            problems = [LIVE_OFFICIAL_SCHEMA_UNOBTAINED, "official entity property catalog reader changed during the read"]
            first = dict(first, complete=False, problems=list(first.get("problems") or []) + problems)
            return first, second, reader_sha256, list(dict.fromkeys(first["problems"]))
        consistent, problems = live_official_property_two_read_is_consistent(first, second)
        merged = list(dict.fromkeys(list(first.get("problems") or []) + list(second.get("problems") or []) + problems))
        if not consistent:
            first = dict(first, complete=False, problems=merged)
        return first, second, reader_sha256, merged

    def describe_selector_parameter(self, ref: str) -> dict[str, Any]:
        reader = self.describe_parameter
        if getattr(reader, "__func__", None) is not FmodBackendAdapter.describe_parameter:
            # A custom backend owns its parameter evidence and may implement
            # only the public reader signature.
            return reader(ref)
        return self._describe_parameter(ref, max_consumers=500, for_selector=True)

    def describe_parameter(self, ref: str, *, max_consumers: int = 500) -> dict[str, Any]:
        return self._describe_parameter(ref, max_consumers=max_consumers, for_selector=False)

    def _describe_parameter(
        self, ref: str, *, max_consumers: int, for_selector: bool,
    ) -> dict[str, Any]:
        """Resolve one existing discrete/labeled parameter without mutating Studio."""
        if not is_object_ref(ref) or not (ref.startswith("parameter:/") or _GUID_RE.match(ref)):
            raise ValueError("Not a valid FMOD parameter reference: " + repr(ref))
        before_identity = self.check_connection()
        cap = max(1, min(int(max_consumers), MAX_LIST_LIMIT))
        script = (
            "(function(){var o=studio.project.lookup(" + json.dumps(ref) + ");"
            "if(!o){return JSON.stringify({found:false});}"
            "var problems=[];function val(x,k){try{var v=x[k];return(v===undefined||v===null)?null:v;}catch(e){problems.push('parameter.'+k+': '+String(e));return null;}}"
            "function text(v,k){if(typeof v==='string'&&v.length)return v;problems.push(k+' is not a literal identity');return null;}"
            "function id(x){return text(val(x,'id'),'id');}"
            "function path(x){try{var f=x.getPath;if(f===undefined||f===null)return id(x);"
            "if(typeof f!=='function'){problems.push('getPath is not callable');return null;}"
            "var v=f.call(x);return v===undefined||v===null?id(x):text(v,'path');"
            "}catch(e){problems.push('parameter.path: '+String(e));return null;}}"
            "var p=val(o,'parameter')||o;"
            "function labelArray(v,source){if(v===null)return [];if(!Array.isArray(v)){problems.push(source+' enumerationLabels is not an array');return [];}"
            "var a=[];for(var i=0;i<v.length;i++){if(typeof v[i]!=='string'){problems.push(source+' enumeration label is not a string at '+i);a.push(null);}else a.push(v[i]);}return a;}"
            "function definition(){var current=val(o,'parameter')||o;"
            "if(val(o,'isValid')!==true||val(p,'isValid')!==true||val(current,'isValid')!==true)problems.push('parameter definition validity is unknown or false');"
            "if(val(p,'entity')!=='GameParameter'||val(current,'entity')!=='GameParameter')problems.push('parameter definition entity is not GameParameter');"
            "if(id(current)!==id(p))problems.push('parameter preset definition changed during read');"
            "return {id:id(o),path:path(o),entity:text(val(o,'entity'),'entity'),parameterId:id(p),parameterType:val(p,'parameterType'),"
            "minimum:val(p,'minimum'),maximum:val(p,'maximum'),initialValue:val(p,'initialValue'),isGlobal:val(p,'isGlobal'),"
            "definitionLabels:labelArray(val(p,'enumerationLabels'),'definition'),presetLabels:p===o?[]:labelArray(val(o,'enumerationLabels'),'preset')};}"
            "var first=definition(),primary=first.definitionLabels,secondary=p===o?primary:first.presetLabels;"
            "if(primary.length&&secondary.length&&JSON.stringify(primary)!==JSON.stringify(secondary))problems.push('live parameter label sources disagree');"
            "var outLabels=primary.length?primary:secondary;"
            "var consumers=[],consumerCount=0,pid=first.parameterId,oid=first.id;var model=studio.project.model.ParameterProxy;"
            "var ps=model?model.findInstances({includeDerivedTypes:false}):[];"
            "for(var j=0;j<ps.length;j++){var q=ps[j];if(!q.isValid)continue;var qp=val(q,'preset')||val(q,'parameter');"
            "var qid=qp?id(qp):null,linkedDefinition=qp?val(qp,'parameter'):null,definitionId=linkedDefinition?id(linkedDefinition):null;"
            "if(qid&&(qid===pid||qid===oid||definitionId&&definitionId===pid)){consumerCount++;if(consumers.length<" + str(cap) + ")consumers.push({id:id(q),path:path(q)});}}"
            "if(JSON.stringify(first)!==JSON.stringify(definition()))problems.push('parameter definition changed during consumer/label read');"
            "return JSON.stringify({found:true,id:first.id,path:first.path,entity:first.entity,"
            "parameterType:first.parameterType,parameterId:first.parameterId,minimum:first.minimum,maximum:first.maximum,"
            "initialValue:first.initialValue,enumerationLabels:outLabels,isGlobal:first.isGlobal,"
            "problems:problems,consumers:consumers,consumerCount:consumerCount,consumersTruncated:consumerCount>" + str(cap) + "});})()"
        )
        payload = self._client.evaluate(script, kind="read").json()
        if not isinstance(payload, dict) or payload.get("found") is not True:
            return {"found": False, "ref": ref, "problems": ["parameter does not resolve"]}
        type_value = payload.get("parameterType")
        official_type_name = official_parameter_type_name(type_value)
        parameter_type = official_type_name if official_type_name is not None else (
            type_value if type(type_value) is str else "Unknown"
        )
        raw_labels = payload.get("enumerationLabels")
        raw_problems = payload.get("problems", [])
        labels = list(raw_labels) if type(raw_labels) is list else []
        problems: list[str] = (list(raw_problems) if type(raw_problems) is list
                              and all(type(problem) is str for problem in raw_problems)
                              else ["parameter problems evidence is malformed"])
        if type(raw_labels) is not list:
            problems.append("parameter enumeration labels evidence is malformed")
        for field in ("id", "parameterId"):
            value = payload.get(field)
            if type(value) is not str or not _GUID_RE.fullmatch(value):
                problems.append("parameter " + field + " must be a literal definition GUID")
        if type(payload.get("path")) is not str or not payload["path"]:
            problems.append("parameter path is not a literal identity")
        if payload.get("entity") not in ("ParameterPreset", "GameParameter"):
            problems.append("parameter entity is unknown or unqualified")
        raw_consumers = payload.get("consumers")
        consumers = list(raw_consumers) if type(raw_consumers) is list else []
        if (type(raw_consumers) is not list or any(
                type(row) is not dict or type(row.get("id")) is not str
                or not _GUID_RE.fullmatch(row["id"])
                or type(row.get("path")) is not str or not row["path"]
                for row in consumers)):
            problems.append("parameter consumer identity evidence is malformed")
        if type(payload.get("consumersTruncated")) is not bool:
            problems.append("parameter consumer truncation evidence is unknown")
        if official_type_name is None:
            problems.append("parameter type is unknown or unqualified")
        label_source = "studio"
        paths = self.project_paths()
        xml_type: int | None = None
        if not labels and paths is not None:
            parameter_id = str(payload.get("parameterId") or "")
            candidates: list[Path] = []
            preset_id = str(payload.get("id") or "")
            if _GUID_RE.match(preset_id):
                preset_xml = Path(paths.metadata_dir) / "ParameterPreset" / (preset_id + ".xml")
                if preset_xml.is_file():
                    candidates.append(preset_xml)
            if not candidates and _GUID_RE.match(parameter_id):
                for candidate in (Path(paths.metadata_dir) / "Event").glob("*.xml"):
                    try:
                        if parameter_id in candidate.read_text(encoding="utf-8", errors="strict"):
                            candidates.append(candidate)
                            break
                    except OSError:
                        continue
            for xml_path in candidates:
                try:
                    pending_path = Path(paths.unsaved_metadata_dir) / xml_path.relative_to(Path(paths.metadata_dir))
                    definition_path = pending_path if pending_path.exists() else xml_path
                    raw = definition_path.read_bytes()
                    root = ET.fromstring(raw)
                    for obj in root.findall("object"):
                        if obj.get("class") != "GameParameter" or obj.get("id") != parameter_id:
                            continue
                        for prop in obj.findall("property"):
                            values = [str(node.text or "") for node in prop.findall("value")]
                            if prop.get("name") == "enumerationLabels":
                                labels = values
                                label_source = "pending_metadata_xml" if definition_path == pending_path else "metadata_xml"
                            elif prop.get("name") == "parameterType" and values:
                                xml_type = int(values[0])
                        break
                    if raw != definition_path.read_bytes() or (definition_path == xml_path and pending_path.exists()):
                        problems.append("parameter Metadata changed while labels were read")
                except (OSError, ET.ParseError, ValueError) as exc:
                    problems.append("parameter Metadata labels could not be read: " + str(exc))
                if labels:
                    break
            if parameter_type == "UserEnumeration" and not labels and not problems:
                problems.append("enumeration labels are not exposed live and no matching Metadata labels were found")
        first_official, second_official, reader_sha256, official_problems = (
            self._read_official_gameparameter_properties_two_pass(ref)
        )
        after_identity = self.check_connection()
        if (
            before_identity.project_path != after_identity.project_path
            or (before_identity.details or {}).get("workspace_id")
            != (after_identity.details or {}).get("workspace_id")
        ):
            problems.append("FMOD project switched while parameter Metadata was read")
        if not before_identity.connected or not after_identity.connected:
            problems.append("project identity is unreadable during parameter inspection")
        xml_type_name = official_parameter_type_name(xml_type)
        if xml_type is not None and xml_type_name != parameter_type:
            problems.append("live and Metadata parameterType disagree")
        if parameter_type == "UserEnumeration" and (not labels
                or any(type(label) is not str for label in labels)
                or len(set(labels)) != len(labels)):
            problems.append("enumeration labels are missing or ambiguous")
        if not _GUID_RE.match(str(payload.get("parameterId") or "")):
            problems.append("parameter definition GUID is missing")
        if type(payload.get("isGlobal")) is not bool:
            problems.append("parameter global/local status is unknown")
        def finite_number(value: Any) -> bool:
            try:
                return type(value) in (int, float) and type(value) is not bool and math.isfinite(value)
            except OverflowError:
                return False

        # Both official observations must agree on the actual stored null.
        # An omitted/unreadable field, unknown entity, or catalog default
        # alone cannot qualify. Keep the public definition read strict.
        initial_property = ((first_official.get("instance_map") or {}).get("properties") or {}).get("initialValue") or {}
        selector_unset_initial_value = (
            for_selector and parameter_type == "UserDiscrete" and payload.get("isGlobal") is False
            and payload.get("initialValue") is None
            and first_official.get("complete") is True and not official_problems
            and first_official.get("parameter_id") == payload.get("parameterId")
            and first_official.get("instance_id") == payload.get("id")
            and initial_property.get("dataType") == "Double" and initial_property.get("present") is True
            and initial_property.get("omitted") is not True and "error" not in initial_property
            and "value" in initial_property and initial_property["value"] is None
        )
        numeric_fields = ("minimum", "maximum") if selector_unset_initial_value else ("minimum", "maximum", "initialValue")
        for field in numeric_fields:
            value = payload.get(field)
            if not finite_number(value):
                problems.append("parameter " + field + " is unreadable")
        bounds = [payload.get(field) for field in numeric_fields]
        if all(finite_number(value) for value in bounds):
            minimum, maximum = bounds[:2]
            initial = payload.get("initialValue")
            if minimum > maximum:
                problems.append(
                    "official readable minimum is greater than maximum; values were not swapped or invented"
                )
            elif initial is not None and not minimum <= initial <= maximum:
                problems.append(
                    "parameter initialValue is outside the official numeric minimum/maximum range"
                )
            if parameter_type in {"UserDiscrete", "UserEnumeration"}:
                if any(value != int(value) for value in bounds):
                    problems.append("discrete/labeled parameter range and default must be integral")
                elif parameter_type == "UserEnumeration" and labels and all(type(label) is str for label in labels):
                    if initial != int(initial) or int(initial) < 0 or int(initial) >= len(labels):
                        problems.append("parameter initialValue is not an index of an official enumeration label")
        live_identity = {
            "project_path": before_identity.project_path or "",
            "workspace_id": str((before_identity.details or {}).get("workspace_id") or ""),
        }
        second_identity = {
            "project_path": after_identity.project_path or "",
            "workspace_id": str((after_identity.details or {}).get("workspace_id") or ""),
        }
        live_identity_bound = (
            before_identity.connected is True
            and after_identity.connected is True
            and live_identity == second_identity
        )
        if first_official.get("complete") is True and not official_problems and live_identity_bound:
            live_provenance = complete_live_official_property_provenance(
                reader_sha256=reader_sha256 or "",
                live_identity_bound=True,
            )
            official_audit = qualify_gameparameter_property_read(
                catalog=first_official.get("catalog"),
                instance_map=first_official.get("instance_map"),
                dotted=first_official.get("dotted") or {
                    "parameterType": type_value,
                    "minimum": payload.get("minimum"),
                    "maximum": payload.get("maximum"),
                    "initialValue": payload.get("initialValue"),
                    "enumerationLabels": payload.get("enumerationLabels") if type(payload.get("enumerationLabels")) is list else None,
                    "isGlobal": payload.get("isGlobal"),
                },
                second_instance_map=second_official.get("instance_map"),
                second_dotted=second_official.get("dotted"),
                identity=live_identity,
                second_identity=second_identity,
                enum_map=first_official.get("enum_map"),
                truncated=False,
                selector_unset_initial_value=selector_unset_initial_value,
            )
        else:
            live_provenance = unperformed_live_official_property_provenance(
                reason="; ".join(official_problems) if official_problems else LIVE_OFFICIAL_SCHEMA_UNOBTAINED,
                reader_sha256=reader_sha256,
            )
            official_audit = qualify_gameparameter_property_read(
                dotted={
                    "parameterType": type_value,
                    "minimum": payload.get("minimum"),
                    "maximum": payload.get("maximum"),
                    "initialValue": payload.get("initialValue"),
                    "enumerationLabels": payload.get("enumerationLabels") if type(payload.get("enumerationLabels")) is list else None,
                    "isGlobal": payload.get("isGlobal"),
                },
                identity=live_identity,
                second_identity=second_identity,
            )
            official_audit = dict(official_audit, read_qualified=False, qualified=False)
            if LIVE_OFFICIAL_SCHEMA_UNOBTAINED not in official_audit["problems"]:
                official_audit["problems"] = sorted(set(list(official_audit["problems"]) + [LIVE_OFFICIAL_SCHEMA_UNOBTAINED]))
        # Caller-supplied officialEntitySchema / evidence fields on the generic
        # describe payload are ignored and cannot grant qualification.
        if first_official.get("complete") is True and live_identity_bound:
            from batchweaponiser.fmod.fmod_official_gameparameter_properties import describe_values_conflict_with_official_snapshot

            conflict_problems = describe_values_conflict_with_official_snapshot(
                parameter_id=payload.get("parameterId") if type(payload.get("parameterId")) is str else None,
                parameter_type=type_value,
                minimum=payload.get("minimum"),
                maximum=payload.get("maximum"),
                initial_value=payload.get("initialValue"),
                enumeration_labels=labels,
                is_global=payload.get("isGlobal"),
                snapshot=first_official,
            )
            if conflict_problems:
                official_audit = dict(official_audit, read_qualified=False, qualified=False)
                official_audit["problems"] = list(dict.fromkeys(list(official_audit.get("problems") or []) + conflict_problems))
                official_problems = list(dict.fromkeys(list(official_problems) + conflict_problems))
        if official_audit["official_parameter_type_name"] is not None:
            parameter_type = official_audit["official_parameter_type_name"]
        for item in official_audit["problems"]:
            if item not in problems:
                problems.append(item)
        for item in official_problems:
            if item not in problems:
                problems.append(item)
        public_audit = public_gameparameter_property_audit(official_audit, live_provenance=live_provenance)
        if selector_unset_initial_value:
            public_audit["read_scope"] = "selector_discrete_slots_with_unset_initial_value"
        result = {
            "found": True,
            "ref": ref,
            "id": payload.get("id"),
            "path": payload.get("path"),
            "entity": payload.get("entity"),
            "parameter_id": payload.get("parameterId"),
            "parameter_type": parameter_type,
            "parameter_type_numeric": official_parameter_type_number(type_value),
            "minimum": payload.get("minimum"),
            "maximum": payload.get("maximum"),
            "initial_value": payload.get("initialValue"),
            "enumeration_labels": labels,
            "enumeration_label_source": label_source,
            "is_global": payload.get("isGlobal"),
            "consumers": consumers,
            "consumers_truncated": payload.get("consumersTruncated") is True,
            "problems": problems,
            "official_property_audit": public_audit,
        }
        cas = parameter_describe_cas_payload(
            result=result,
            official_audit=public_audit,
            live_identity=live_identity,
            live_provenance=live_provenance,
        )
        result["parameter_sha256"] = None if cas is None else hashlib.sha256(
            json.dumps(cas, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
        ).hexdigest()
        return result

    def _read_graph_payload(self, ref: str, cap: int, *, reference_leaf: bool = False,
                             container_close: bool = False) -> Any:
        # One fixed implementation for bridge and bridge-free audit: only the
        # packaged read function is extracted, never caller-supplied JavaScript.
        from batchweaponiser.fmod.fmod_install import read_bridge_source

        source = read_bridge_source().text
        begin = "/* BEGIN FIXED EVENT GRAPH READ: also extracted by the Python fallback. */"
        end = "/* END FIXED EVENT GRAPH READ */"
        if source.count(begin) != 1 or source.count(end) != 1:
            raise ValueError("packaged Event graph reader boundaries are invalid")
        reader = source.split(begin, 1)[1].split(end, 1)[0]
        # Keep the fixed reader below the observed fragmented TCP request size.
        # Remove indentation only. The packaged reader contains no template literals.
        if not any(line.endswith(chr(92)) or ("`" in line and not line.lstrip().startswith("//"))
                   for line in reader.splitlines()):
            reader = "\n".join(line.lstrip(" \t") for line in reader.split("\n"))
        if reference_leaf and container_close:
            raise ValueError("reference-leaf and container-close reads cannot be combined")
        if reference_leaf:
            suffix = ",true"
        elif container_close:
            suffix = ",false,true"
        else:
            suffix = ""
        script = "(function(){" + reader + "return JSON.stringify(readEventGraph(" + json.dumps(ref) + "," + str(cap) + suffix + "));})()"
        return self._client.evaluate(script, kind="read").json()

    def inspect_reference_leaf(self, ref: str) -> dict[str, Any]:
        """Internal exact graph-node read; no traversal, public tool or authority."""
        if not is_object_ref(ref):
            raise ValueError("Not a valid FMOD reference leaf")
        found = self.resolve(ref)
        if not found or found.get('entity') not in {'AudioFile', 'MixerGroup', 'MixerMaster', 'Bank'}:
            raise ValueError('Reference leaf needs an existing AudioFile, output Bus or Bank')
        payload = self._read_graph_payload(ref, 1, reference_leaf=True)
        if (type(payload) is not dict or payload.get('found') is not True
                or payload.get('complete') is not True or payload.get('truncated') is not False
                or payload.get('problems') != [] or type(payload.get('leafVersion')) is not int
                or payload['leafVersion'] != 1):
            raise ValueError('Reference leaf read is incomplete or unsupported')
        node = payload.get('node')
        if (type(node) is not dict or node.get('id') != found.get('id')
                or node.get('entity') != found['entity']
                or node.get('path') != (found.get('path') or found['id'])
                or type(node.get('properties')) is not dict or self.resolve(ref) != found):
            raise ValueError('Reference leaf identity or property evidence changed')
        # Same JSON rules as the complete Event graph; reject nonfinite evidence.
        json.dumps(node, ensure_ascii=True, sort_keys=True, allow_nan=False)
        return node

    def inspect_event_graph(self, ref: str, *, max_nodes: int = 2000, inspect_official_markers: bool = False) -> dict[str, Any]:
        """Return a stable, bounded semantic graph for one Event."""
        if not is_object_ref(ref) or not (ref.startswith("event:/") or ref.startswith("snapshot:/") or _GUID_RE.match(ref)):
            raise ValueError("Not a valid FMOD event or snapshot reference: " + repr(ref))
        if type(inspect_official_markers) is not bool:
            raise ValueError("inspect_official_markers must be a boolean")
        cap = max(1, min(int(max_nodes), 10000))
        result = self._event_graph_from_payload(ref, self._read_graph_payload(ref, cap), cap)
        if inspect_official_markers:
            from batchweaponiser.fmod.fmod_official_marker_census import (
                event_official_marker_audit,
                graph_display_conflicts_with_official_marker_audit,
                qualify_official_marker_census,
            )
            info = self.check_connection()
            receipt = self.inspect_official_marker_census()
            live_identity = receipt.get("_live_identity") or {
                "project_path": info.project_path,
                "workspace_id": (info.details or {}).get("workspace_id"),
            }
            live_provenance = receipt.get("_live_provenance")
            audit = qualify_official_marker_census(receipt, identity=live_identity)
            display = event_official_marker_audit(
                audit,
                event_id=(result.get("event") or {}).get("id"),
                event_path=ref,
                live_identity=live_identity if live_provenance is not None else None,
                live_provenance=live_provenance,
            )
            conflicts = graph_display_conflicts_with_official_marker_audit(result, display)
            if conflicts:
                display = dict(display)
                display["read_qualified"] = False
                display["qualified_for_event"] = False
                display["event_scope_complete"] = False
                display["official_marker_audit_sha256"] = None
                display["problems"] = list(dict.fromkeys(list(display.get("problems") or []) + conflicts))
            result["official_marker_audit"] = display
        return result

    def _event_graph_from_payload(self, ref: str, payload: Any, cap: int) -> dict[str, Any]:
        if type(payload) is dict and payload.get("found") is False:
            return {"found": False, "ref": ref, "complete": True, "truncated": False,
                    "nodes": [], "graph_sha256": None, "problems": ["event does not resolve"]}
        if type(payload) is not dict or payload.get("found") is not True:
            return {"found": False, "ref": ref, "complete": False, "truncated": False,
                    "nodes": [], "edges": [], "graph_sha256": None,
                    "problems": ["Event graph found evidence is missing or not a literal boolean"]}
        problems: list[str] = []
        if type(payload.get("problems")) is list and all(type(p) is str for p in payload["problems"]):
            problems.extend(payload["problems"])
        else:
            problems.append("Event graph problem evidence is missing or unreadable")
        def rows(field: str) -> list[dict[str, Any]]:
            value = payload.get(field)
            if type(value) is not list or any(type(row) is not dict for row in value):
                problems.append("Event graph " + field + " evidence is missing or unreadable")
                return []
            return list(value)
        nodes = rows("nodes")
        nodes.sort(key=lambda row: (str(row.get("entity") or ""), str(row.get("path") or ""), str(row.get("id") or "")))
        edges = rows("edges")
        edges.sort(key=lambda row: (str(row.get("source")), str(row.get("relationship")), str(row.get("target"))))
        if type(payload.get("graphVersion")) is not int or payload["graphVersion"] != 2:
            problems.append("Event graph reader schema is missing or unsupported")
        if type(payload.get("event")) is not dict:
            problems.append("Event graph root summary is missing or unreadable")
        if type(payload.get("truncated")) is not bool:
            problems.append("Event graph truncation evidence is missing or not a literal boolean")
        if len(nodes) > cap:
            problems.append("Event graph reader exceeded its requested node bound")
        if any(any(type(row.get(field)) is not str or not row[field] for field in ("id", "entity", "path"))
               for row in nodes):
            problems.append("Event graph node identity evidence is missing or unreadable")
        node_ids = {row["id"] for row in nodes if type(row.get("id")) is str and row["id"]}
        if len(node_ids) != len(nodes):
            problems.append("Event graph node identities are missing or duplicate")
        for edge in edges:
            if any(type(edge.get(field)) is not str or not edge[field] for field in ("source", "relationship", "target")):
                problems.append("Event graph edge evidence is missing or unreadable")
            elif edge["source"] not in node_ids or edge["target"] not in node_ids:
                problems.append("Event graph contains dangling edge identities")
        root = payload.get("event")
        if type(root) is dict:
            roots = [row for row in nodes if row.get("id") == root.get("id") and row.get("entity") in {"Event", "Snapshot"}]
            if (type(root.get("id")) is not str or type(root.get("path")) is not str
                    or len(roots) != 1 or roots[0].get("path") != root["path"]):
                problems.append("Event graph root summary disagrees with its exact Event or Snapshot node")
        from batchweaponiser.fmod.fmod_scalars import playlist_sound_order
        for node in nodes:
            if node.get('entity')=='MultiSound':
                try:playlist_sound_order({'nodes':nodes,'edges':edges},node.get('id'))
                except (KeyError,TypeError,ValueError) as exc:problems.append(str(exc))
        graph = {"event": payload.get("event"), "nodes": nodes, "edges": edges, "graph_version": 2}
        try:
            encoded = json.dumps(graph, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)
        except (TypeError, ValueError):
            encoded = None
            problems.append("Event graph content is not finite JSON evidence")
        complete = payload.get("truncated") is False and not problems
        result = {
            "found": True, "ref": ref, "event": payload.get("event"), "nodes": nodes,
            "complete": complete, "truncated": payload.get("truncated") is True,
            "edges": edges, "graph_version": 2,
            "omitted_count": payload.get("omittedCount"), "problems": problems,
            "parameter_selector": any(row.get("entity") == "ParameterProxy" for row in nodes),
        }
        if complete:
            result["graph_sha256"] = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
        else:
            result["graph_sha256"] = None
            if payload.get("truncated"):
                result["problems"].append("event graph exceeded max_nodes; writes are refused")
        return result

    def inspect_container_graph(self, ref: str, *, max_nodes: int = 2000) -> dict[str, Any]:
        """Bounded classified Event graph for container close verification.

        Uses the same owned/reference/cross walk as inspect_event_graph, plus
        Event.references and Event.folder as reference leaves. Never follows
        Event.output / mixerInput.output into the project MixerMaster.
        """
        from batchweaponiser.fmod.fmod_container_graph import classify_boundary_problems

        if not is_object_ref(ref) or not (ref.startswith("event:/") or ref.startswith("snapshot:/") or _GUID_RE.match(ref)):
            raise ValueError("Not a valid FMOD event or snapshot reference: " + repr(ref))
        cap = max(1, min(int(max_nodes), 10000))
        result = self._event_graph_from_payload(
            ref, self._read_graph_payload(ref, cap, container_close=True), cap)
        result["coverage"] = "classified-ownership-reference-and-cross-edges"
        result["path_preservation_reachability"] = False
        info = self.check_connection()
        result["project_path"] = info.project_path
        result["project_file"] = info.project_path
        result["workspace_id"] = (info.details or {}).get("workspace_id")
        root_id = (result.get("event") or {}).get("id")
        if root_id:
            extra = classify_boundary_problems(result, root_id)
            if extra:
                result["problems"] = list(result.get("problems") or []) + extra
                result["complete"] = False
                result["graph_sha256"] = None
        result["observed_stable"] = result.get("complete") is True
        return result

    def inspect_event_instance_limit(self, ref: str, *, max_objects: int = 2000) -> dict[str, Any]:
        """Internal fixed physical-owner census; no public write permission."""
        from batchweaponiser.fmod.fmod_instance_limit_census import inspect_instance_limit_census
        return inspect_instance_limit_census(self, ref, max_objects=max_objects)

    def inspect_event_physical_state(self, ref: str, *, max_objects: int = 2000) -> dict[str, Any]:
        """Internal full declared graph/census sidecar, never a write grant."""
        from batchweaponiser.fmod.fmod_instance_limit_graph import inspect_event_physical_state
        return inspect_event_physical_state(self, ref, max_objects=max_objects)

    def inspect_command_model(self) -> dict[str, Any]:
        """Read-only Command model schema probe: model documents and command-named
        metadata candidates under a stable connection identity.

        This observes Studio's published schema surfaces only. It never resolves
        or creates project objects, never writes, and explicitly does not verify
        any Start/Stop semantic mapping: enum candidate values are recorded as
        observed, not interpreted."""
        payload = self.call_bridge("inspectCommandModel", {})
        if not isinstance(payload, dict) or payload.get("schema") != 1:
            return {"complete": False, "schema": None, "documents": {}, "identity_observations": [],
                    "enum_candidates": [], "problems": ["command model probe reply is unreadable"],
                    "command_mapping_verified": False, "write_authorization": False}
        problems = list(payload.get("problems") or [])
        documents = payload.get("documents")
        candidates = payload.get("enum_candidates")
        observations = payload.get("identity_observations")
        if not isinstance(documents, dict) or not isinstance(candidates, list) \
                or not isinstance(observations, list):
            problems.append("command model probe reply has an unexpected shape")
            payload["complete"] = False
        result = {
            "schema": payload.get("schema"), "mode": payload.get("mode"),
            "documents": payload.get("documents"), "identity_observations": observations,
            "enum_candidates": candidates, "complete": bool(payload.get("complete")),
            "problems": problems, "command_mapping_verified": False, "write_authorization": False,
        }
        return result

    def inspect_event_master_effect_chain(self, ref: str) -> dict[str, Any]:
        """Read-only official Event.masterTrack.mixerGroup.effectChain census.

        EventMixerMaster is the documented 2.03.14 master-track mixer. This does
        not walk EventMixer, group-track mixers, plugin internals, AudioTable,
        or MixerMaster, and it does not change Event close-reader CAS.
        """
        if not is_object_ref(ref) or not (ref.startswith("event:/") or _GUID_RE.fullmatch(ref) or _GUID_RE.match(ref)):
            raise ValueError("master effect chain inspection requires an exact Event GUID/path")
        payload = self.call_bridge("inspectMasterEffectChain", {"ref": ref}, kind="read")
        if not isinstance(payload, dict):
            return {"complete": False, "observed_stable": False, "nodes": [], "problems": ["master effect chain reply is unreadable"]}
        return payload

    def inspect_tag_namespace(self) -> dict[str, Any]:
        """Read-only official project.model.Tag.findInstances census.

        This is the CAS/readback source for workspace.addTag. It does not bind
        tags to Events and is not a live Studio production admission.
        """
        return self.call_bridge("inspectTagNamespace", {})

    def inspect_event_playlists(self, ref: str, *, max_nodes: int = 2000) -> dict[str, Any]:
        """Inspect full reachable playlist data twice, without weight/ownership guesses."""
        from batchweaponiser.fmod.fmod_playlists import normalize_playlist_graph
        from batchweaponiser.fmod.fmod_path_preservation import digest

        if not is_object_ref(ref) or not (ref.startswith("event:/") or _GUID_RE.fullmatch(ref)):
            raise ValueError("playlist inspection requires an exact Event GUID/path")
        if type(max_nodes) is not int or not 1 <= max_nodes <= 20000:
            raise ValueError("playlist max_nodes must be an integer in 1..20000")
        path = Path(__file__).parent / "fmod_bridge" / "path_preservation_read.js"
        source = path.read_bytes()
        reader_sha = hashlib.sha256(source).hexdigest()
        result = {"complete": False, "playlist_sha256": None, "graph_sha256": None,
                  "problems": [], "read_observations": [], "executable": False,
                  "ownership_verified": False, "weight_semantics_verified": False}

        def identity(info):
            return (info.connected, info.target, info.project_path, info.project_key,
                    info.tool_version, (info.details or {}).get("workspace_id"))

        try:
            before = self.check_connection()
            if (before.connected is not True or before.target != "fmod"
                    or not before.project_path or not before.project_key or not before.tool_version
                    or not _GUID_RE.fullmatch(str((before.details or {}).get("workspace_id")))):
                raise ValueError("playlist inspection requires readable project/version/workspace identity")
            script = ("(function(){" + source.decode("utf-8")
                + "var root=studio.project.lookup(" + json.dumps(ref) + ");"
                + "if(!root||root.isValid!==true||String(root.entity)!=='Event')"
                + "throw Error('playlist Event is missing or invalid');"
                + "return JSON.stringify(readPathPreservationGraph([String(root.id)],"
                + str(max_nodes) + "));})()")
            for _ in range(2):
                payload = self._client.evaluate(script, kind="read").json()
                observed = normalize_playlist_graph(payload, reader_sha256=reader_sha, ref=ref)
                result["read_observations"].append(observed)
                if observed["complete"] is not True:
                    result["problems"].extend(observed["problems"])
                    raise ValueError("playlist inspection is incomplete")
                if (payload["project_path"], payload["workspace_id"]) != (
                        before.project_path, (before.details or {}).get("workspace_id")):
                    raise ValueError("playlist graph belongs to another project/workspace")
            first, last = result["read_observations"]
            if first["playlist_sha256"] != last["playlist_sha256"]:
                raise ValueError("playlist graph changed between complete reads")
            if identity(before) != identity(self.check_connection()) or path.read_bytes() != source:
                raise ValueError("project/version/reader changed during playlist inspection")
            result.update(last)
            result["project_identity"] = dict(zip(
                ("connected", "target", "project_path", "project_key", "studio_version", "workspace_id"),
                identity(before)))
            result["playlist_sha256"] = digest({"observation_sha256": last["playlist_sha256"],
                "project_identity": result["project_identity"]})
            result["observed_stable"] = True
        except Exception as exc:
            result["problems"].append(str(exc))
            result.update(complete=False, playlist_sha256=None, observed_stable=False)
        return result

    def inspect_ui_oneshot(
        self, event_ref: str, *, property_names: list[str] | tuple[str, ...] = ()
    ) -> dict[str, Any] | None:
        """Read the complete structure owned by one UI one-shot marker.

        A marker alone proves only that this tool once finished.  This fixed read
        verifies the Event's current Bank/output plus its one GroupTrack,
        SingleSound and copied AudioFile so a later manual edit cannot be reported
        as an idempotent skip.
        """
        if not is_object_ref(event_ref):
            raise ValueError("Not a valid FMOD event reference: " + repr(event_ref))
        clean_properties: list[str] = []
        for raw in property_names:
            value = str(raw)
            if not _PROPERTY_RE.fullmatch(value):
                raise ValueError("Not a safe FMOD property name: " + repr(raw))
            if value not in clean_properties:
                clean_properties.append(value)
        requested = json.dumps(clean_properties, ensure_ascii=True)
        script = (
            "(function(){var e=studio.project.lookup(" + json.dumps(event_ref) + ");"
            "if(!e){return JSON.stringify(null);}"
            "function pathOf(o){if(!o)return null;try{if(typeof o.getPath==='function')"
            "{var p=o.getPath();if(p)return String(p);}}catch(pe){}return String(o.id);}"
            "var banks=[];var bs=e.banks||[];for(var bi=0;bi<bs.length;bi++)banks.push(pathOf(bs[bi]));"
            "var tracks=[];try{tracks=e.relationships.groupTracks.destinations||[];}catch(te){}"
            "var sounds=[];var moduleCount=0;for(var ti=0;ti<tracks.length;ti++){var mods=[];"
            "try{mods=tracks[ti].relationships.modules.destinations||[];}catch(me){}"
            "moduleCount+=mods.length;"
            "for(var mi=0;mi<mods.length;mi++){var s=mods[mi];if(String(s.entity)!=='SingleSound')continue;"
            "var af=null;try{af=s.audioFile;}catch(ae){}var absolute=null;"
            "try{if(af&&typeof af.getAbsoluteAssetPath==='function')absolute=String(af.getAbsoluteAssetPath());}catch(ape){}"
            "sounds.push({id:String(s.id),audioFile:pathOf(af),assetPath:absolute,"
            "start:Number(s.start),length:Number(s.length)});}}"
            "var output=null;try{output=pathOf(e.mixerInput.output);}catch(oe){}"
            "var props={};var wanted=" + requested + ";for(var pi=0;pi<wanted.length;pi++){"
            "var k=wanted[pi];try{var v=e[k];props[k]=(v===undefined?null:v);}catch(pre){props[k]='<unreadable>';}}"
            "return JSON.stringify({id:String(e.id),entity:String(e.entity),isValid:!!e.isValid,"
            "note:(e.note===undefined||e.note===null?null:String(e.note)),banks:banks,output:output,"
            "groupTrackCount:tracks.length,moduleCount:moduleCount,sounds:sounds,properties:props});})()"
        )
        payload = self._client.evaluate(script, kind="read").json()
        return payload if isinstance(payload, dict) else None

    def inspect_tree(
        self,
        root: str = "event:/",
        *,
        depth: int = 1,
        max_nodes: int = DEFAULT_LIST_LIMIT,
    ) -> dict[str, Any]:
        """Walk a folder subtree, bounded by both depth and node count.

        Folders expose their children through the ``items`` relationship. Two
        bounds rather than one: depth keeps the shape legible, and the node cap
        stops a wide folder from blowing the budget at depth 1.
        """
        if not is_object_ref(root):
            raise ValueError("Not a valid FMOD object reference: " + repr(root))
        clamped_depth = max(0, min(int(depth), 4))
        clamped_nodes = max(1, min(int(max_nodes), MAX_LIST_LIMIT))
        script = (
            "(function(){var root=studio.project.lookup(" + json.dumps(root) + ");"
            "if(!root){return JSON.stringify(null);}"
            "var budget={n:" + str(clamped_nodes) + ",truncated:false};"
            "function node(o,d){"
            "if(budget.n<=0){budget.truncated=true;return null;}"
            "budget.n--;"
            "var out={id:String(o.id),entity:String(o.entity),"
            "name:(o.name===undefined?null:String(o.name)),"
            "path:(typeof o.getPath==='function'?String(o.getPath()):null),children:[]};"
            "if(d<=0){return out;}"
            "var ds=[];try{var rel=o.relationships.items;if(rel){ds=rel.destinations||[];}}catch(e){}"
            "out.childCount=ds.length;"
            "for(var i=0;i<ds.length;i++){var child=node(ds[i],d-1);"
            "if(child===null){break;}out.children.push(child);}"
            "return out;}"
            "var tree=node(root," + str(clamped_depth) + ");"
            "return JSON.stringify({root:tree,truncated:budget.truncated});})()"
        )
        payload = self._client.evaluate(script, kind="read").json()
        if payload is None:
            # A resolved-missing root is a complete observation of absence.
            # An unreadable non-dict payload is not, and must not inherit
            # truncated=False as if the walk finished.
            return {"root": None, "found": False, "truncated": False,
                    "depth": clamped_depth, "max_nodes": clamped_nodes}
        if type(payload) is not dict or type(payload.get("truncated")) is not bool:
            raise ValueError("event tree evidence is missing or unreadable")
        payload["depth"] = clamped_depth
        payload["max_nodes"] = clamped_nodes
        payload["found"] = payload.get("root") is not None
        return payload

    def inspect_event_namespace(self, *, max_nodes: int = MAX_LIST_LIMIT) -> dict[str, Any]:
        """Fixed, bridge-free browser inventory for read-only path impact review.

        It deliberately does not claim complete runtime consumers or authorize
        a mutation. Folder paths are derived from checked containment, since
        EventFolder does not reliably expose getPath().
        """
        from batchweaponiser.fmod.fmod_path_changes import normalize_namespace

        if type(max_nodes) is not int or not 1 <= max_nodes <= MAX_LIST_LIMIT:
            raise ValueError("namespace max_nodes must be an integer in 1..5000")
        source = (Path(__file__).parent / "fmod_bridge" / "event_namespace_read.js").read_bytes()
        before = self.check_connection()
        payload = self._client.evaluate("(function(){" + source.decode("utf-8")
            + "return JSON.stringify(readEventNamespace(" + str(max_nodes) + "));})()", kind="read").json()
        after = self.check_connection()
        if not isinstance(payload, dict):
            raise ValueError("Event namespace read returned no structured evidence")
        payload.setdefault("problems", [])
        identities = [(info.project_path, (info.details or {}).get("workspace_id")) for info in (before, after)]
        if (not before.connected or not after.connected or identities[0] != identities[1]
                or identities[0] != (payload.get("project_path"), payload.get("workspace_id"))):
            payload["problems"].append("project identity changed or is unreadable during namespace inspection")
        return normalize_namespace(payload, reader_sha256=hashlib.sha256(source).hexdigest())

    def _evaluate_path_preservation_pages(self, source: bytes, roots: list[str], max_nodes: int) -> dict[str, Any]:
        """One consistent walk, returned as snapshot pages and assembled here."""
        from batchweaponiser.fmod.fmod_path_preservation import assemble_preservation_pages

        def read_page(index: int):
            payload = self._client.evaluate("(function(){" + source.decode("utf-8")
                + "return JSON.stringify(readPathPreservationGraph(" + json.dumps(roots)
                + "," + str(max_nodes) + "," + str(index) + "));})()", kind="read").json()
            return payload

        return assemble_preservation_pages(read_page)

    def inspect_path_preservation(self, namespace: dict[str, Any], *, max_nodes: int = 10000,
                                  include_audio_guids: list[str] | None = None) -> dict[str, Any]:
        """Read all reachable relationships; never infer write permission/ownership."""
        from batchweaponiser.fmod.fmod_path_preservation import GUID, normalize_preservation_graph, preservation_roots

        if type(max_nodes) is not int or not 1 <= max_nodes <= 20000:
            raise ValueError("preservation max_nodes must be an integer in 1..20000")
        audio_ids = []
        if include_audio_guids is not None:
            if (type(include_audio_guids) is not list or len(include_audio_guids) > 500
                    or any(type(value) is not str or not GUID.fullmatch(value) for value in include_audio_guids)):
                raise ValueError('Additional preservation roots require at most 500 exact AudioFile GUIDs')
            audio_ids = sorted(set(value.lower() for value in include_audio_guids))
        def check_audio():
            for identifier in audio_ids:
                obj = self.resolve(identifier)
                if (not obj or obj.get('isValid') is not True or obj.get('entity') != 'AudioFile'
                        or str(obj.get('id')).lower() != identifier):
                    raise ValueError('Additional preservation root is not the exact live AudioFile')
        check_audio()
        before = self.inspect_event_namespace(max_nodes=MAX_LIST_LIMIT)
        if (not before.get("namespace_complete") or not before.get("namespace_sha256")
                or before["namespace_sha256"] != namespace.get("namespace_sha256")):
            raise ValueError("namespace changed before preservation inspection")
        roots = preservation_roots(before)
        if audio_ids:
            roots = sorted(set(roots) | set(audio_ids))
        source = (Path(__file__).parent / "fmod_bridge" / "path_preservation_read.js").read_bytes()
        payload = self._evaluate_path_preservation_pages(source, roots, max_nodes)
        after = self.inspect_event_namespace(max_nodes=MAX_LIST_LIMIT)
        check_audio()
        if not isinstance(payload, dict):
            raise ValueError("preservation read returned no structured evidence")
        payload.setdefault("problems", [])
        if (after.get("namespace_sha256") != before["namespace_sha256"]
                or payload.get("project_path") != before["project_path"]
                or payload.get("workspace_id") != before["workspace_id"]):
            payload["problems"].append("namespace/project changed during preservation inspection")
        return normalize_preservation_graph(payload, reader_sha256=hashlib.sha256(source).hexdigest(),
                                            expected_roots=roots)

    def inspect_event_sound_recovery_graph(self, sound_id: str, *, max_nodes: int = 10000) -> dict[str, Any]:
        """Internal read-only diagnostic; no public tool or invalid-object write gate."""
        from batchweaponiser.fmod.fmod_audio_consumers import _guid
        from batchweaponiser.fmod.fmod_path_preservation import preservation_roots
        from batchweaponiser.fmod.fmod_event_sound_recovery_graph import normalize_event_sound_recovery_graph

        _guid(sound_id)
        if type(max_nodes) is not int or not 1 <= max_nodes <= 20000:
            raise ValueError("diagnostic max_nodes must be an integer in 1..20000")
        source = (Path(__file__).parent / "fmod_bridge" / "event_sound_recovery_read.js").read_bytes()
        namespace = self.inspect_event_namespace()
        if not namespace.get("namespace_complete") or not namespace.get("namespace_sha256"):
            raise ValueError("diagnostic namespace is incomplete")
        roots = preservation_roots(namespace)
        observations = []
        for _ in range(2):
            payload = self._client.evaluate("(function(){" + source.decode("utf-8")
                + "return JSON.stringify(readEventSoundRecoveryGraph(" + json.dumps(roots)
                + "," + str(max_nodes) + "," + json.dumps(sound_id) + "));})()", kind="read").json()
            result = normalize_event_sound_recovery_graph(payload, sound_id=sound_id,
                reader_sha256=hashlib.sha256(source).hexdigest(), expected_roots=roots)
            after = self.inspect_event_namespace()
            if (not after.get("namespace_complete") or after.get("namespace_sha256") != namespace["namespace_sha256"]
                    or result.get("project_path") != namespace["project_path"]
                    or result.get("workspace_id") != namespace["workspace_id"]):
                result["problems"].append("namespace/project changed during diagnostic read")
                result.update(diagnostic_complete=False, diagnostic_sha256=None)
            observations.append(result)
        result = dict(observations[-1])
        if (not all(row["diagnostic_complete"] for row in observations)
                or observations[0]["diagnostic_sha256"] != observations[1]["diagnostic_sha256"]):
            result["problems"] = sorted(set(result["problems"] + ["diagnostic graph is incomplete or changed between reads"]))
            result.update(diagnostic_complete=False, diagnostic_sha256=None)
        result["observations"] = observations
        return result

    def inspect_audio_consumers(self, *, max_nodes: int = 10000, include_event_dependencies: bool = False) -> dict[str, Any]:
        """Fixed bridge-free typed audio census; no external dependency claim."""
        from batchweaponiser.fmod.fmod_audio_consumers import normalize_audio_consumers

        if type(max_nodes) is not int or not 1 <= max_nodes <= 20000:
            raise ValueError("audio consumer max_nodes must be an integer in 1..20000")
        if type(include_event_dependencies) is not bool:
            raise ValueError("include_event_dependencies must be a boolean")
        source = (Path(__file__).parent / "fmod_bridge" / "audio_consumers_read.js").read_bytes()
        before = self.check_connection()
        payload = self._client.evaluate("(function(){" + source.decode("utf-8")
            + "return JSON.stringify(readAudioConsumers(" + str(max_nodes) + ","
            + json.dumps(include_event_dependencies) + "));})()", kind="read").json()
        after = self.check_connection()
        identities = [(info.connected, info.target, info.project_path, info.project_key, info.tool_version,
                       (info.details or {}).get("workspace_id"),
                       ((info.details or {}).get("paths") or {}).get("assets_dir")) for info in (before, after)]
        assets_root = ((before.details or {}).get("paths") or {}).get("assets_dir", "")
        result = normalize_audio_consumers(payload, reader_sha256=hashlib.sha256(source).hexdigest(),
                                           assets_root=assets_root)
        if result.get("schema") != (2 if include_event_dependencies else 1):
            result["problems"].append("consumer response schema differs from requested coverage")
            result["single_sound_consumers_complete"] = False
            result["event_dependencies_complete"] = False
            result["bank_membership_complete"] = False
            result["consumer_sha256"] = None
        if (not before.connected or not after.connected or before.target != "fmod" or identities[0] != identities[1]
                or (before.project_path, (before.details or {}).get("workspace_id")) !=
                (result.get("project_path"), result.get("workspace_id"))):
            result["problems"].append("project changed or is unreadable during audio consumer inspection")
            result["single_sound_consumers_complete"] = False
            result["event_dependencies_complete"] = False
            result["bank_membership_complete"] = False
            result["consumer_sha256"] = None
        return result

    def inspect_audio_import_census(self, *, max_nodes: int = 10000) -> dict[str, Any]:
        """Fixed full AudioFile double read, retaining tombstones; never import."""
        from copy import deepcopy
        from batchweaponiser.fmod.fmod_audio_import_census import normalize_audio_import_census
        if type(max_nodes) is not int or not 1 <= max_nodes <= 20000:
            raise ValueError('full AudioFile max_nodes must be an integer in 1..20000')
        path = Path(__file__).parent / 'fmod_bridge' / 'audio_import_census_read.js'
        source = path.read_bytes()
        observations = []
        result = {'complete': False, 'census_sha256': None, 'problems': [], 'observations': observations,
            'filesystem_ownership_verified': False, 'authorization_verified': False, 'executable': False}
        def identity(info):
            return (info.connected, info.target, info.project_path, info.project_key, info.tool_version,
                (info.details or {}).get('workspace_id'), ((info.details or {}).get('paths') or {}).get('assets_dir'))
        try:
            before = self.check_connection()
            if (before.connected is not True or before.target != 'fmod' or not before.project_path
                    or not before.project_key or not before.tool_version
                    or not ((before.details or {}).get('paths') or {}).get('assets_dir')):
                raise ValueError('Full AudioFile project identity is unknown before reading')
            for _ in range(2):
                payload = self._client.evaluate('(function(){' + source.decode('utf-8')
                    + 'return JSON.stringify(readAudioImportCensus(' + str(max_nodes) + '));})()', kind='read').json()
                current = normalize_audio_import_census(payload,
                    reader_sha256=hashlib.sha256(source).hexdigest(), max_nodes=max_nodes)
                observations.append(current)
                if not current['complete']:
                    raise ValueError('Full AudioFile census is incomplete')
                after = self.check_connection()
                if (identity(before) != identity(after) or (before.project_path, (before.details or {}).get('workspace_id'))
                        != (current['project_path'], current['workspace_id'])):
                    raise ValueError('Full AudioFile project/version/Assets changed during inspection')
            if observations[0]['census_sha256'] != observations[1]['census_sha256']:
                raise ValueError('Full AudioFile census changed between complete reads')
            if path.read_bytes() != source:
                raise ValueError('Fixed full AudioFile reader changed during inspection')
            result = deepcopy(observations[-1])
            result['observations'] = observations
        except Exception as exc:
            result['problems'].append(str(exc))
            result['error'] = {'type': type(exc).__name__, 'message': str(exc),
                               'details': deepcopy(getattr(exc, 'details', None))}
        return result

    def inspect_owned_import_state(self, roots: list[str], *, max_nodes: int = 10000) -> dict[str, Any]:
        """Internal fixed graph/full census read with ORIGINAL roots; no write.

        Do not replace roots with a new namespace or infer ownership/terminal
        completion from this observation. The host authenticates the original
        plan/receipts, project identity and complete Metadata/filesystem prefix.
        """
        from copy import deepcopy
        from batchweaponiser.fmod.fmod_audio_creation_metadata import _state
        from batchweaponiser.fmod.fmod_audio_import_census import normalize_audio_import_census
        if (type(roots) is not list or not roots or len(roots) > 20000
                or any(type(r) is not str or not _GUID_RE.fullmatch(r) or r != r.lower() for r in roots)
                or len(set(roots)) != len(roots)
                or type(max_nodes) is not int or not 1 <= max_nodes <= 20000):
            raise ValueError('Original canonical graph roots and bounded integer cap required')
        directory = Path(__file__).parent/'fmod_bridge'
        paths = [directory/'path_preservation_read.js', directory/'audio_import_census_read.js']
        sources = [path.read_bytes() for path in paths]
        before = deepcopy(self.check_connection())
        if before.connected is not True or before.target != 'fmod':
            raise ValueError('Unknown project before fixed owned-import state read')
        reply = self._client.evaluate('(function(){' + b'\n'.join(sources).decode('utf-8')
            + 'return JSON.stringify({graph:readPathPreservationGraph(' + json.dumps(roots)
            + ',' + str(max_nodes) + '),census:readAudioImportCensus(' + str(max_nodes) + ')});})()', kind='read')
        if reply.errors:
            error = ValueError('Fixed owned-import SDK reply contains errors')
            error.details = {'value': reply.value, 'errors': list(reply.errors), 'raw_prefix': list(reply.raw_prefix)}
            raise error
        try:
            payload = reply.json()
        except BaseException as exc:
            # JSONDecodeError/FmodProtocolError's message omits the actual
            # partial value and late/connect records. Never erase that evidence
            # when the host persists a failed graph read. Preserve cancellation.
            original_details = deepcopy(getattr(exc,'details',None))
            exc.details = {'original_details':original_details,'raw_reply':{
                'value':reply.value,'errors':list(reply.errors),'logs':list(reply.logs),'raw_prefix':list(reply.raw_prefix)}}
            raise
        if type(payload) is not dict or set(payload) != {'graph', 'census'}:
            error = ValueError('Fixed owned-import state response is incomplete or unknown')
            error.details = deepcopy(payload)
            raise error
        census = normalize_audio_import_census(payload['census'],
            reader_sha256=hashlib.sha256(sources[1]).hexdigest(), max_nodes=max_nodes)
        if not census['complete'] or census['problems']:
            error = ValueError('Fixed owned-import full census incomplete')
            error.details = payload
            raise error
        try:
            state = _state(payload['graph'], census['audio_files'])
            graph = state['graph']; nodes = {n['id']: n for n in graph['nodes']}
            if (len(nodes) != len(graph['nodes']) or len(nodes) > max_nodes
                    or len(set(graph['roots'])) != len(graph['roots'])
                    or not set(graph['roots']) <= nodes.keys()):
                raise ValueError('Fixed owned-import graph has duplicate/missing roots or exceeds cap')
            for node in nodes.values():
                if (type(node['entity']) is not str or not node['entity']
                        or (node['path'] is not None and type(node['path']) is not str)):
                    raise ValueError('Fixed owned-import graph node identity/type is unknown')
                for relation in node['relationships'].values():
                    ds = relation['destinations']
                    if (len(set(ds)) != len(ds) or not set(ds) <= nodes.keys()
                            or (relation['cardinality'] == 'ToOne' and len(ds) > 1)):
                        raise ValueError('Fixed owned-import graph relationship closure is incomplete')
            live_audio = {r['id']: r['assetPath'] for r in census['audio_files'] if r['isValid']}
            graph_audio = {n['id']: n['properties'].get('assetPath') for n in nodes.values() if n['entity'] == 'AudioFile'}
            if live_audio != graph_audio:
                raise ValueError('Fixed owned-import graph/full census live inventory disagrees')
        except Exception as exc:
            exc.details = deepcopy(payload)
            raise
        after = deepcopy(self.check_connection())
        def identity(info):
            return (info.connected, info.target, info.project_path, info.project_key,
                info.tool_version, info.version_tuple, info.details)
        if (identity(before) != identity(after) or state['graph']['roots'] != sorted(roots)
                or any((state['graph']['project_path'], state['graph']['workspace_id']) !=
                    (row['project_path'], row['workspace_id']) for row in (census,))
                or state['graph']['project_path'] != before.project_path
                or state['graph']['workspace_id'] != (before.details or {}).get('workspace_id')
                or any(path.read_bytes() != source for path, source in zip(paths, sources))):
            error = ValueError('Fixed owned-import project/roots/source changed during read')
            error.details = {'payload': deepcopy(payload), 'before': identity(before), 'after': identity(after)}
            raise error
        return {'state': state, 'reader_sha256s': [hashlib.sha256(source).hexdigest() for source in sources],
            'complete': True, 'native_effects_qualified': False, 'filesystem_ownership_verified': False}

    def inspect_audio_refresh_regions(self, *, max_nodes: int = 10000) -> dict[str, Any]:
        """Read exact SingleSound regions; never call refreshAudio or infer routing."""
        from batchweaponiser.fmod.fmod_audio_refresh_regions import normalize_refresh_regions
        if type(max_nodes) is not int or not 1 <= max_nodes <= 20000:
            raise ValueError("refresh-region max_nodes must be an integer in 1..20000")
        root = Path(__file__).parent / "fmod_bridge"
        census = (root / "audio_consumers_read.js").read_bytes()
        regions = (root / "audio_refresh_regions_read.js").read_bytes()
        source = census + b"\n" + regions
        before = self.check_connection()
        payload = self._client.evaluate("(function(){" + source.decode("utf-8")
            + "return JSON.stringify(readAudioRefreshRegions(" + str(max_nodes) + "));})()", kind="read").json()
        after = self.check_connection()
        def identity(info):
            return (info.connected, info.target, info.project_path, info.project_key, info.tool_version,
                (info.details or {}).get("workspace_id"), ((info.details or {}).get("paths") or {}).get("assets_dir"))
        result = normalize_refresh_regions(payload, reader_sha256=hashlib.sha256(source).hexdigest(),
            census_reader_sha256=hashlib.sha256(census).hexdigest(),
            assets_root=((before.details or {}).get("paths") or {}).get("assets_dir", ""))
        if (not before.connected or before.target != "fmod" or identity(before) != identity(after)
                or (before.project_path, (before.details or {}).get("workspace_id")) !=
                (result.get("project_path"), result.get("workspace_id"))):
            result['problems'].append('project changed during refresh-region read')
            result.update(complete=False, regions_sha256=None)
        return result

    def inspect_audio_refresh_routing(self, *, max_nodes: int = 10000) -> dict[str, Any]:
        """Correlate two complete region/routing reads, never execute a refresh."""
        from batchweaponiser.fmod.fmod_audio_refresh_routing import normalize_refresh_routing
        if type(max_nodes) is not int or not 1 <= max_nodes <= 20000:
            raise ValueError("refresh-routing max_nodes must be an integer in 1..20000")
        observations = []
        result = {'complete': False, 'routing_sha256': None, 'problems': [],
                  'refresh_effects_verified': False, 'authorization_verified': False, 'executable': False}
        try:
            for _ in range(2):
                regions = self.inspect_audio_refresh_regions(max_nodes=max_nodes)
                if not regions['complete']:
                    observations.append({'regions': regions})
                    raise ValueError('incomplete refresh regions')
                graph = self.inspect_audio_reference_graph(regions['census'], max_nodes=max_nodes)
                current = normalize_refresh_routing(regions, graph)
                observations.append(current)
                if not current['complete']: raise ValueError('incomplete refresh routing: ' + str(current['problems']))
            if observations[0]['routing_sha256'] != observations[1]['routing_sha256']:
                raise ValueError('refresh region/routing state changed between complete reads')
            result = dict(observations[1])
        except Exception as exc:
            result['problems'].append(str(exc))
        result['observations'] = observations
        return result

    def inspect_audio_reference_graph(self, consumer_evidence: dict, *, max_nodes: int = 10000) -> dict[str, Any]:
        """Double-read the fixed reachable graph; no complete external-use claim."""
        from batchweaponiser.fmod.fmod_audio_reference_graph import (
            audio_reference_roots, normalize_audio_reference_graph, validated_audio_census,
        )

        if type(max_nodes) is not int or not 1 <= max_nodes <= 20000:
            raise ValueError("audio reference max_nodes must be an integer in 1..20000")
        expected = validated_audio_census(consumer_evidence)
        roots = audio_reference_roots(expected)
        source_path = Path(__file__).parent / "fmod_bridge" / "path_preservation_read.js"
        source = source_path.read_bytes(); reader_sha = hashlib.sha256(source).hexdigest()
        result = {"complete": False, "reference_sha256": None, "problems": [], "graph": None,
                  "read_observations": [], "executable": False, "all_studio_consumers_verified": False,
                  "path_dependencies_verified": False, "external_consumers_verified": False}

        def identity(info):
            return (info.connected, info.target, info.project_path, info.project_key, info.tool_version,
                    (info.details or {}).get("workspace_id"),
                    ((info.details or {}).get("paths") or {}).get("assets_dir"))

        def census():
            current = self.inspect_audio_consumers(include_event_dependencies=expected["schema"] == 2)
            verified = validated_audio_census(current)
            if verified["consumer_sha256"] != expected["consumer_sha256"]:
                raise ValueError("typed audio census changed during reachable reference inspection")

        try:
            before = self.check_connection()
            if (before.connected is not True or before.target != "fmod"
                    or (before.project_path, (before.details or {}).get("workspace_id"),
                        ((before.details or {}).get("paths") or {}).get("assets_dir"))
                    != (expected["project_path"], expected["workspace_id"], expected["assets_root"])):
                raise ValueError("audio reference inspection project identity disagrees with census")
            census()
            for _ in range(2):
                payload = self._evaluate_path_preservation_pages(source, roots, max_nodes)
                graph = normalize_audio_reference_graph(payload, reader_sha256=reader_sha, consumer_evidence=expected)
                result["read_observations"].append(graph)
                result["graph"] = graph["graph"]
                if graph["complete"] is not True:
                    result["problems"].extend(graph["problems"])
                    raise ValueError("reachable audio reference graph is incomplete")
            if result["read_observations"][0]["reference_sha256"] != result["read_observations"][1]["reference_sha256"]:
                raise ValueError("reachable audio reference graph changed between full reads")
            census()
            after = self.check_connection()
            if identity(before) != identity(after) or source_path.read_bytes() != source:
                raise ValueError("project/version/reader changed during reference inspection")
            result.update(result["read_observations"][-1])
        except Exception as exc:
            result["problems"].append(str(exc))
            result.update(complete=False, reference_sha256=None)
        return result

    def inspect_audio_tables(self, *, max_nodes: int = 10000) -> dict[str, Any]:
        """Fixed double census only; no path expansion or external directory IO."""
        from batchweaponiser.fmod.fmod_audio_tables import normalize_audio_tables

        if type(max_nodes) is not int or not 1 <= max_nodes <= 20000:
            raise ValueError("AudioTable max_nodes must be an integer in 1..20000")
        path = Path(__file__).parent / "fmod_bridge" / "audio_tables_read.js"
        source = path.read_bytes(); reader_sha = hashlib.sha256(source).hexdigest()
        before = self.check_connection()
        payload = self._client.evaluate("(function(){" + source.decode("utf-8")
            + "return JSON.stringify(readAudioTables(" + str(max_nodes) + "));})()", kind="read").json()
        after = self.check_connection()
        result = normalize_audio_tables(payload, reader_sha256=reader_sha)
        identities = [(info.connected, info.target, info.project_path, info.project_key, info.tool_version,
            (info.details or {}).get("workspace_id"), ((info.details or {}).get("paths") or {}).get("assets_dir"))
            for info in (before, after)]
        if (before.connected is not True or before.target != "fmod" or identities[0] != identities[1]
                or (before.project_path, (before.details or {}).get("workspace_id"))
                != (result.get("project_path"), result.get("workspace_id"))
                or path.read_bytes() != source):
            result["problems"].append("AudioTable project/version/Assets/reader identity changed or is unreadable")
            result.update(census_complete=False, bank_forward_links_complete=False, audio_tables_sha256=None)
        return result

    def _official_marker_census_reader_path(self) -> Path:
        return Path(__file__).parent / "fmod_bridge" / "official_marker_census_read.js"

    def _evaluate_official_marker_census_shard(self, source: bytes, spec: dict[str, Any]) -> dict[str, Any]:
        from batchweaponiser.fmod.fmod_core import OFFICIAL_UNFRAMED_EVAL_MAX_WIRE_BYTES
        from batchweaponiser.fmod.fmod_official_marker_census import (
            LIVE_OFFICIAL_MARKER_TWO_READ_UNOBTAINED,
            OFFICIAL_MARKER_BOUNDED_OUTPUT_BYTES,
            official_marker_census_reader_is_packaged,
        )

        text = source.decode("utf-8")
        if not official_marker_census_reader_is_packaged(text):
            return {"official_reader": False, "writes_performed": False, "documents": {}, "types": {}, "problems": ["official marker census reader boundaries are invalid"]}
        invocation = {
            "shard": True,
            "includeDocuments": spec.get("includeDocuments") is True,
            "includeDerived": spec.get("includeDerived") is not False,
            "entities": list(spec.get("entities") or []),
        }
        from urllib.parse import unquote_to_bytes

        def failed(message):
            return {"official_reader": False, "writes_performed": False, "documents": {},
                    "types": {}, "problems": [message]}

        def read_page(offset):
            script = ("(function(){" + text + "return readMarkerPage(" +
                      json.dumps(invocation, ensure_ascii=True) + "," + str(offset) + ");})()")
            if len((script + "\n").encode("utf-8")) > OFFICIAL_UNFRAMED_EVAL_MAX_WIRE_BYTES:
                raise ValueError("official marker census request exceeds the measured unframed Studio eval buffer")
            reply = self._client.evaluate(script, kind="read")
            if type(reply.value) is not str:
                raise ValueError("official marker census reply is unreadable")
            if len(reply.value.encode("utf-8")) > OFFICIAL_MARKER_BOUNDED_OUTPUT_BYTES:
                raise ValueError("official marker census reply exceeded the bounded 64KiB output")
            payload = reply.json()
            if type(payload) is not dict:
                raise ValueError("official marker census payload is unreadable")
            return payload

        try:
            page = read_page(0)
            if "marker_page" not in page:
                return page
            total, digest = page.get("total"), page.get("digest")
            if (type(total) is not int or not 60000 < total <= 15360000
                    or type(digest) is not str or len(digest) != 64):
                raise ValueError("invalid marker page manifest")
            parts = []
            for offset in range(0, total, 60000):
                if offset:
                    page = read_page(offset)
                data = page.get("data")
                if (set(page) != {"marker_page", "offset", "total", "digest", "data"}
                        or type(page["marker_page"]) is not int or page["marker_page"] != 1
                        or type(page["offset"]) is not int or page["offset"] != offset
                        or type(page["total"]) is not int or page["total"] != total
                        or page["digest"] != digest or type(data) is not str or not data.isascii()
                        or len(data) != min(60000, total - offset)):
                    raise ValueError("missing, duplicate or changed marker page")
                parts.append(data)
            raw = unquote_to_bytes("".join(parts))
            if hashlib.sha256(raw).hexdigest() != digest:
                raise ValueError("marker census pages failed digest verification")
            payload = json.loads(raw.decode("utf-8"))
            if type(payload) is not dict or "marker_page" in payload:
                raise ValueError("invalid marker census document")
            return payload
        except Exception as exc:
            return failed(LIVE_OFFICIAL_MARKER_TWO_READ_UNOBTAINED + ": " + str(exc))

    def _read_official_marker_census_two_pass(self) -> tuple[dict[str, Any], dict[str, Any], str | None, list[str]]:
        from batchweaponiser.fmod.fmod_official_marker_census import (
            LIVE_OFFICIAL_MARKER_TWO_READ_UNOBTAINED,
            OFFICIAL_MARKER_CENSUS_SHARDS,
            complete_live_official_marker_provenance,
            compose_official_marker_census_two_read,
            merge_official_marker_census_shards,
            official_marker_schema_two_read_problems,
            unperformed_live_official_marker_provenance,
        )

        path = self._official_marker_census_reader_path()
        try:
            source = path.read_bytes()
        except OSError as exc:
            empty = {"official_reader": False, "writes_performed": False, "documents": {}, "types": {}, "problems": [LIVE_OFFICIAL_MARKER_TWO_READ_UNOBTAINED + ": " + str(exc)]}
            return empty, empty, None, list(empty["problems"])
        reader_sha256 = hashlib.sha256(source).hexdigest()
        first_shards = [self._evaluate_official_marker_census_shard(source, dict(spec)) for spec in OFFICIAL_MARKER_CENSUS_SHARDS]
        second_shards = [self._evaluate_official_marker_census_shard(source, dict(spec)) for spec in OFFICIAL_MARKER_CENSUS_SHARDS]
        if path.read_bytes() != source:
            problems = [LIVE_OFFICIAL_MARKER_TWO_READ_UNOBTAINED, "official marker census reader changed during the read"]
            first = merge_official_marker_census_shards(first_shards)
            first = dict(first, official_reader=False, problems=list(first.get("problems") or []) + problems)
            return first, merge_official_marker_census_shards(second_shards), reader_sha256, problems
        first = merge_official_marker_census_shards(first_shards)
        second = merge_official_marker_census_shards(second_shards)
        problems = list(first.get("problems") or []) + list(second.get("problems") or []) + official_marker_schema_two_read_problems(first, second)
        return first, second, reader_sha256, list(dict.fromkeys(problems))

    def inspect_official_marker_census(self) -> dict[str, Any]:
        """Write-free official marker, MarkerTrack, and Timeline census with a bounded two-read."""
        from batchweaponiser.fmod.fmod_official_marker_census import (
            LIVE_OFFICIAL_MARKER_TWO_READ_UNOBTAINED,
            complete_live_official_marker_provenance,
            compose_official_marker_census_two_read,
            unperformed_live_official_marker_provenance,
        )

        before = self.check_connection()
        first, second, reader_sha256, problems = self._read_official_marker_census_two_pass()
        after = self.check_connection()
        identities = [
            (info.connected, info.target, info.project_path, info.project_key, info.tool_version,
             (info.details or {}).get("workspace_id"))
            for info in (before, after)
        ]
        live_identity = {
            "project_path": before.project_path,
            "workspace_id": (before.details or {}).get("workspace_id"),
        }
        composed = compose_official_marker_census_two_read(first, second)
        problems = list(dict.fromkeys(list(composed.get("problems") or []) + problems))
        identity_bound = (
            before.connected is True
            and before.target == "fmod"
            and identities[0] == identities[1]
            and type(live_identity.get("project_path")) is str
            and type(live_identity.get("workspace_id")) is str
        )
        if not identity_bound:
            problems.append("official marker census project/version/reader identity changed or is unreadable")
            composed["official_reader"] = False
        if composed.get("official_reader") is not True or problems:
            composed["census_complete"] = False
            provenance = unperformed_live_official_marker_provenance(
                reason="; ".join(problems) if problems else LIVE_OFFICIAL_MARKER_TWO_READ_UNOBTAINED,
                reader_sha256=reader_sha256,
            )
        else:
            composed["census_complete"] = True
            provenance = complete_live_official_marker_provenance(
                reader_sha256=reader_sha256 or "",
                live_identity_bound=True,
            )
        composed["problems"] = problems
        composed["_live_provenance"] = provenance
        composed["_live_identity"] = live_identity
        return composed

    def inspect_official_programmersound_census(self) -> dict[str, Any]:
        """Write-free official ProgrammerSound and Locale census with a bounded two-read."""
        from batchweaponiser.fmod.fmod_core import OFFICIAL_UNFRAMED_EVAL_MAX_WIRE_BYTES
        from batchweaponiser.fmod.fmod_official_bounded_two_read import (
            OFFICIAL_TWO_READ_UNOBTAINED,
            aggregate_exceeds_output_bound,
            connection_identity,
            instance_count_exceeds_node_bound,
            live_identity_map,
            reply_exceeds_output_bound,
            request_wire_bytes,
        )
        from batchweaponiser.fmod.fmod_source_sync_official_audit import (
            compose_official_programmersound_census_two_read,
            official_programmersound_census_reader_is_packaged,
        )

        path = Path(__file__).parent / "fmod_bridge" / "official_programmersound_census_read.js"
        try:
            source = path.read_bytes()
        except OSError as exc:
            empty = {"official_reader": False, "writes_performed": False, "problems": [OFFICIAL_TWO_READ_UNOBTAINED + ": " + str(exc)], "_live_provenance": {"complete": False, "reason": str(exc)}}
            return empty
        text = source.decode("utf-8")
        reader_sha256 = hashlib.sha256(source).hexdigest()
        unperformed = {
            "official_entity_schema_read": False,
            "official_managed_property_two_read": False,
            "official_relationship_two_read": False,
            "live_identity_bound": False,
            "fixture_was_not_used_as_live_schema": True,
            "physical_scan_performed": False,
            "keys_txt_read": False,
            "official_package_audio_scanned": False,
            "read_source": "official_script_server_programmersound_census_read",
            "reader_sha256": reader_sha256,
            "complete": False,
        }
        if not official_programmersound_census_reader_is_packaged(text):
            payload = {"official_reader": False, "writes_performed": False, "problems": ["official ProgrammerSound census reader boundaries are invalid"]}
            payload["_live_provenance"] = dict(unperformed, reason=payload["problems"][0])
            return payload
        script = "(function(){" + text + "return JSON.stringify(readOfficialProgrammerSoundCensus());})()"
        if request_wire_bytes(script) > OFFICIAL_UNFRAMED_EVAL_MAX_WIRE_BYTES:
            payload = {"official_reader": False, "writes_performed": False, "problems": ["official ProgrammerSound census request exceeds the measured unframed Studio eval buffer"]}
            payload["_live_provenance"] = dict(unperformed, reason=payload["problems"][0])
            return payload

        def evaluate_once() -> dict[str, Any]:
            try:
                reply = self._client.evaluate(script, kind="read")
            except Exception as exc:
                return {"official_reader": False, "writes_performed": False, "problems": [OFFICIAL_TWO_READ_UNOBTAINED + ": " + str(exc)]}
            raw = reply.value
            if reply_exceeds_output_bound(raw):
                return {"official_reader": False, "writes_performed": False, "problems": ["official ProgrammerSound census reply exceeded the bounded 64KiB output"]}
            try:
                payload = reply.json()
            except Exception:
                return {"official_reader": False, "writes_performed": False, "problems": ["official ProgrammerSound census reply was truncated or was not JSON"]}
            if not isinstance(payload, dict):
                return {"official_reader": False, "writes_performed": False, "problems": ["official census payload is unreadable"]}
            return payload

        before = self.check_connection()
        first = evaluate_once()
        second = evaluate_once()
        after = self.check_connection()
        live_identity = live_identity_map(before)
        problems: list[str] = []
        if path.read_bytes() != source:
            problems.append("official ProgrammerSound census reader changed during the read")
        if (before.connected is not True or before.target != "fmod"
                or connection_identity(before) != connection_identity(after)
                or type(live_identity.get("project_path")) is not str
                or type(live_identity.get("workspace_id")) is not str):
            problems.append("official ProgrammerSound census project/version/reader identity changed or is unreadable")
        if type(first.get("problems")) is list:
            problems.extend(item for item in first["problems"] if type(item) is str)
        if type(second.get("problems")) is list:
            problems.extend(item for item in second["problems"] if type(item) is str)
        if first.get("official_reader") is not True or second.get("official_reader") is not True:
            problems.append(OFFICIAL_TWO_READ_UNOBTAINED)
        if aggregate_exceeds_output_bound(
            json.dumps(first, ensure_ascii=True, default=str) if isinstance(first, dict) else "",
            json.dumps(second, ensure_ascii=True, default=str) if isinstance(second, dict) else "",
        ):
            problems.append("official ProgrammerSound census aggregate output exceeded the bounded two-read budget")
        groups = [
            first.get("audio_tables"), first.get("programmer_sounds"), first.get("locales"),
            second.get("audio_tables"), second.get("programmer_sounds"), second.get("locales"),
            first.get("programmer_sounds_derived"), second.get("programmer_sounds_derived"),
        ]
        if instance_count_exceeds_node_bound(*groups):
            problems.append("official ProgrammerSound census exceeded the bounded node budget")
        # Wrong/mixed receipt shape: a second pass must be the same official census kind.
        if first.get("official_reader") is True and second.get("official_reader") is True:
            for name in ("audio_tables", "programmer_sounds", "locales"):
                if name not in first or name not in second:
                    problems.append("official ProgrammerSound census second pass is missing " + name)
        composed = compose_official_programmersound_census_two_read(first, second) if first.get("official_reader") is True else dict(first)
        if second.get("project_settings") is not None:
            composed["project_settings_second"] = second.get("project_settings")
        problems = list(dict.fromkeys(problems + list(composed.get("problems") or [])))
        identity_bound = not any("identity changed" in item or "identity changed or is unreadable" in item for item in problems) and before.connected is True and connection_identity(before) == connection_identity(after)
        if problems or composed.get("official_reader") is not True:
            composed["official_reader"] = False
            composed["census_complete"] = False
            provenance = dict(unperformed, live_identity_bound=identity_bound, reason="; ".join(problems) if problems else OFFICIAL_TWO_READ_UNOBTAINED)
        else:
            composed["census_complete"] = True
            provenance = {
                "official_entity_schema_read": True,
                "official_managed_property_two_read": True,
                "official_relationship_two_read": True,
                "live_identity_bound": True,
                "fixture_was_not_used_as_live_schema": True,
                "physical_scan_performed": False,
                "keys_txt_read": False,
                "official_package_audio_scanned": False,
                "read_source": "official_script_server_programmersound_census_read",
                "reader_sha256": reader_sha256,
                "complete": True,
                "reason": None,
            }
        composed["problems"] = problems
        composed["writes_performed"] = composed.get("writes_performed") is True
        composed["_live_provenance"] = provenance
        composed["_live_identity"] = live_identity
        return composed

    def event_bank_map(self, *, limit: int = MAX_LIST_LIMIT) -> dict[str, Any]:
        """Which bank each event is assigned to, computed live.

        This is the same information a project's own events.json export carries,
        but read from the project instead of from a generated file, so it cannot
        be stale.

        ``unassignedCount`` is reported but is **not** by itself a defect count.
        A nested event is referenced by its parent and does not need a bank of its
        own, and the reference project's unassigned set is largely nested events.
        Treat it as a list to review, not a list to fix.
        """
        capped = max(1, min(int(limit), MAX_LIST_LIMIT))
        script = (
            "(function(){function live(xs){var o=[];for(var i=0;i<xs.length;i++){"
            "try{if(xs[i].isValid){o.push(xs[i]);}}catch(err){}}return o;}"
            "var bs=live(studio.project.model.Bank.findInstances());"
            "var banks=[];var mapped=0;var cap=" + str(capped) + ";var truncated=false;"
            "for(var i=0;i<bs.length;i++){var b=bs[i];var evs=[];"
            "var ds=b.events||[];"
            "for(var j=0;j<ds.length;j++){"
            "if(mapped>=cap){truncated=true;break;}"
            "var e=ds[j];evs.push(typeof e.getPath==='function'?String(e.getPath()):String(e.id));"
            "mapped++;}"
            "banks.push({bank:String(b.name),"
            "bankPath:(typeof b.getPath==='function'?String(b.getPath()):null),"
            "eventCount:ds.length,events:evs});"
            "if(truncated){break;}}"
            "var es=live(studio.project.model.Event.findInstances());"
            "var unassigned=[];var unassignedCount=0;"
            "for(var k=0;k<es.length;k++){var ev=es[k];var eb=ev.banks;"
            "if(!eb||!eb.length){unassignedCount++;"
            "if(unassigned.length<50){unassigned.push(typeof ev.getPath==='function'?String(ev.getPath()):String(ev.id));}}}"
            "return JSON.stringify({banks:banks,bankCount:bs.length,eventCount:es.length,"
            "mappedEvents:mapped,unassignedCount:unassignedCount,"
            "unassignedSample:unassigned,truncated:truncated});})()"
        )
        payload = self._client.evaluate(script, kind="read").json()
        if (
            type(payload) is not dict
            or type(payload.get("truncated")) is not bool
            or type(payload.get("banks")) is not list
        ):
            raise ValueError("event bank map evidence is missing or unreadable")
        return payload

    def bank_output_dirs(self) -> dict[str, Any]:
        """Where built banks actually land, per platform.

        Never assume ``<project>/Build/<platform>``. The reference project points
        its only platform at a directory outside the project entirely, and its own
        ``Build/Mobile`` is empty -- so the output directory has to be resolved
        from each platform's ``subDirectory`` against ``<project>/Build/``.

        Spike B-8 confirmed both halves: the resolution rule offline, and that
        ``workspace.platforms`` and its ``subDirectory`` property are readable
        from scripting.
        """
        info = self.check_connection()
        if not info.connected:
            return {"known": False, "platforms": [], "reason": "not connected"}
        if not info.project_path:
            return {
                "known": False,
                "platforms": [],
                "reason": "project has never been saved, so its build root is not on disk yet",
            }
        paths = FmodProjectPaths.from_project_file(info.project_path)
        script = (
            "(function(){var ps=studio.project.workspace.platforms||[];var out=[];"
            "for(var i=0;i<ps.length;i++){var p=ps[i];"
            "out.push({id:String(p.id),name:String(p.name),"
            "subDirectory:(p.subDirectory===undefined?null:String(p.subDirectory)),"
            "buildMetadataOnly:!!p.buildMetadataOnly});}"
            "return JSON.stringify(out);})()"
        )
        payload = self._client.evaluate(script, kind="read").json()
        if type(payload) is not list:
            raise ValueError("bank output directory evidence is missing or unreadable")
        entries = payload
        build_root = PurePosixPath(paths.build_root)
        resolved: list[dict[str, Any]] = []
        for entry in entries:
            sub = entry.get("subDirectory") or ""
            # posixpath.normpath collapses the ".." segments the subDirectory uses
            # to climb out of the project.
            target = os.path.normpath(str(build_root / sub)).replace(os.sep, "/") if sub else str(build_root)
            resolved.append(
                {
                    "platform": entry.get("name"),
                    "platform_id": entry.get("id"),
                    "sub_directory": sub or None,
                    "output_dir": target,
                    "build_metadata_only": entry.get("buildMetadataOnly"),
                    "inside_project": target.startswith(paths.project_dir + "/"),
                }
            )
        return {
            "known": True,
            "build_root": paths.build_root,
            "platforms": resolved,
            "note": (
                "Resolved from each platform's subDirectory against <project>/Build/. "
                "An output_dir with inside_project false is normal: a project may "
                "build straight into a game repository."
            ),
        }

    def bridge_version(self) -> str | None:
        """The loaded bridge's version, or None when it is not installed."""
        script = (
            "(function(){return JSON.stringify(typeof " + BRIDGE_GLOBAL
            + "==='undefined'?null:" + BRIDGE_GLOBAL + ".VERSION);})()"
        )
        try:
            value = self._client.evaluate(script, kind="read").json()
        except FmodBridgeMissing:
            return None
        return str(value) if value else None

    # -- bridge calls ------------------------------------------------------

    def call_bridge(
        self,
        fn: str,
        args: dict[str, Any] | None = None,
        *,
        kind: str = "read",
    ) -> Any:
        """Invoke one whitelisted bridge function and return its ``data``.

        The function name is checked against :data:`BRIDGE_FUNCTIONS` before
        anything is composed, so an unknown name cannot become part of a script.
        The argument object is serialized with ``ensure_ascii``, which keeps the
        wire payload pure ASCII and sidesteps any question about how Studio
        decodes what it receives.

        Raises :class:`FmodOperationError` when the bridge refuses, carrying the
        bridge's own error code -- a refusal by the scope guard is a different
        event from a broken script and reads differently to a caller.
        """
        if fn not in BRIDGE_FUNCTIONS:
            raise ValueError(
                "Not a bridge function: " + repr(fn) + ". Known functions: "
                + ", ".join(sorted(BRIDGE_FUNCTIONS))
            )
        if fn not in BRIDGE_READ_FUNCTIONS and kind == "read":
            raise ValueError("Mutating bridge calls require an explicit non-read request kind; read retries are unsafe: " + fn)
        nonce = new_nonce()
        payload = dict(args or {})
        payload["nonce"] = nonce
        script = (
            BRIDGE_GLOBAL + "." + fn + "("
            + json.dumps(payload, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
            + ")"
        )
        reply = self._client.evaluate(script, kind=kind)
        try:
            if (fn in {"readInstanceLimitReport","ackInstanceLimitReport","inspectInstanceLimitReports"}
                    or fn in {"beginPlan","setEventMaxVoices","endPlan","abortPlan","hello"}
                    and type((args or {}).get("instanceLimitSessionKey")) is str):
                if not isinstance(reply,FmodReply):
                    raise ValueError("Physical report RPC requires the original typed TCP reply")
                if reply.errors:
                    raise FmodEvalError(reply.errors[0],records=reply.errors)
            envelope = unwrap_envelope(reply.value, nonce)
        except BaseException as error:
            if isinstance(reply,FmodReply):
                retain_failure_details(error,original_reply=capture_reply_evidence(reply))
            raise
        return envelope.get("data")

    def bridge_hello(self, *, client: str = "batchweaponiser-mcp") -> dict[str, Any]:
        """Full handshake: version, schema, source file, project and session state."""
        data = self.call_bridge("hello", {"client": client})
        if not isinstance(data, dict):
            raise FmodError("Bridge hello returned an unexpected payload.")
        return data

    def inspect_bridge_runtime(self) -> dict[str, Any]:
        """Read-only data observation, never a successful hello handshake."""
        from batchweaponiser.fmod.fmod_bridge_runtime import read_bridge_runtime
        return read_bridge_runtime(self)

    def read_timeout(self) -> float:
        return timeout_for("read")
