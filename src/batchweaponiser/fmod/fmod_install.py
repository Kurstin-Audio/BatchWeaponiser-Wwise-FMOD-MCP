"""Installing, upgrading and removing the FMOD MCP bridge script.

This is the first thing in the FMOD path that writes to a user's disk, so it is
also the first user of the write exemption's preconditions: the caller echoes the
project path, a dry run produces a report, a single-use token is bound to that
report's hash, and the write itself touches exactly one file whose path was named
in the report.

Three properties are worth stating plainly, because each replaces something a
reader might otherwise assume:

* **Only one file is ever written.** Not a directory tree, not a settings file,
  not a project edit. ``writes`` in the report is a one-element list and the
  writer refuses a path that is not in it.

* **A different existing file is never overwritten.** ``install`` refuses when the
  target exists with different content and says to use ``upgrade`` instead;
  ``upgrade`` copies the old file into the state directory before replacing it.

* **Loading is separate from writing, and both are verified.** The internal
  loader stages bounded fixed-source data over the scripting socket, checks its
  full digest, then commits once. Its policy is bound to the reviewed token.
  Missing commit acknowledgement remains an unsuccessful, uncertain lifecycle
  even if a later handshake succeeds. A file on disk alone is not readiness;
  no project menu, system loader, automatic restart or save is used.

Version control is not involved anywhere here, by design: the same code has to
behave identically on an SVN working copy, a Git repository and a plain folder.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import time
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Iterable

from batchweaponiser.fmod.fmod_core import BRIDGE_ALIAS, BRIDGE_GLOBAL, BRIDGE_GLOBAL_PREFIX
from batchweaponiser.fmod.fmod_state import ProjectState, StateError, canonical_plan_hash

#: Name the bridge is installed under. Deliberately carries no version number:
#: a versioned filename would leave the old file behind on upgrade, and Studio
#: evaluates every .js in the folder at project-open time, so both copies would
#: load and the guard inside the bridge would let whichever ran first win. One
#: filename means there can only ever be one copy. The API version lives in the
#: global name instead, which is what the wire contract actually depends on.
BRIDGE_FILENAME = "fmod_mcp_bridge.js"

#: Where a project keeps its scripts, relative to the .fspro's directory.
PROJECT_SCRIPTS_SUBDIR = "Scripts"

ACTIONS = ("install", "upgrade", "uninstall")
SCOPES = ("project", "user")

#: Menu items and studio.project members this bridge claims. Both are empty on
#: purpose and the collision check compares against them, so if the bridge ever
#: does register something the check starts doing real work without being edited.
BRIDGE_MENU_ITEMS: tuple[str, ...] = ()
BRIDGE_PROJECT_MEMBERS: tuple[str, ...] = ()

#: Globals the bridge publishes: the long name it is called by, and a short alias
#: for a human at Studio's console. The alias is only claimed when nothing else
#: owns that name, so it is reported as soft rather than as a collision.
BRIDGE_GLOBALS = (BRIDGE_GLOBAL,)
BRIDGE_SOFT_GLOBALS = (BRIDGE_ALIAS,)

_VERSION_RE = re.compile(r"VERSION:\s*\"(?P<version>\d+\.\d+\.\d+)\"")
_API_SCHEMA_RE = re.compile(r"API_SCHEMA:\s*(?P<schema>\d+)")

#: addMenuItem({ ... name: "Something" ... }) -- the literal, not a computed name.
_MENU_ITEM_RE = re.compile(r"addMenuItem\s*\(\s*\{[^}]*?name\s*:\s*[\"'](?P<name>[^\"']+)")

#: studio.project.something = ... -- how the reference project's four exporters
#: publish themselves, and the reason this bridge stays off that namespace.
_PROJECT_MEMBER_RE = re.compile(r"studio\.project\.(?P<name>[A-Za-z_$][\w$]*)\s*=(?!=)")


class InstallError(RuntimeError):
    """The install cannot proceed, and the message says which precondition failed."""


class InstallRefused(InstallError):
    """A named refusal from the plan, raised when someone tries to spend it anyway."""


# ---------------------------------------------------------------------------
# the packaged source
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BridgeSource:
    """The bridge as it exists in this installation of the MCP."""

    path: Path
    text: str
    raw: bytes
    sha256: str
    version: str
    api_schema: int

    @property
    def bytes(self) -> int:
        return len(self.raw)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_path": self.path.as_posix(),
            "source_sha256": self.sha256,
            "source_bytes": self.bytes,
            "source_version": self.version,
            "source_api_schema": self.api_schema,
        }


def bridge_source_path() -> Path:
    return Path(__file__).resolve().parent / "fmod_bridge" / "mcp_bridge.js"


def read_bridge_source(path: str | Path | None = None) -> BridgeSource:
    """Read and parse the packaged bridge.

    The hash is of the bytes rather than of the decoded text, because the byte
    sequence is what gets written to disk and what a later integrity check reads
    back. Line endings are part of the file's identity here, not an accident of
    encoding.
    """
    resolved = Path(path) if path is not None else bridge_source_path()
    if not resolved.is_file():
        raise InstallError(
            "The packaged bridge script is missing from this installation: "
            + str(resolved)
        )
    raw = resolved.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        raise InstallError(
            "The packaged bridge script starts with a byte-order mark, which "
            "Studio would try to evaluate as code: " + str(resolved)
        )
    text = raw.decode("utf-8")
    version = _VERSION_RE.search(text)
    schema = _API_SCHEMA_RE.search(text)
    if not version or not schema:
        raise InstallError(
            "The packaged bridge script does not declare a VERSION and an "
            "API_SCHEMA, so a handshake could not be checked against it."
        )
    return BridgeSource(
        path=resolved,
        text=text,
        raw=raw,
        sha256=hashlib.sha256(raw).hexdigest(),
        version=version.group("version"),
        api_schema=int(schema.group("schema")),
    )


# ---------------------------------------------------------------------------
# where scripts live
# ---------------------------------------------------------------------------


def project_scripts_dir(project_file: str) -> Path:
    """``<project>/Scripts``, derived from the open project's own .fspro path.

    Derived rather than configured: the tool is cross-project, so the only
    trustworthy source for where the project lives is Studio itself.
    """
    if not project_file:
        raise InstallError(
            "This FMOD project has never been saved, so it has no folder to "
            "install into. Save the project first, or install with scope='user'."
        )
    # Normalize Studio's Windows wire path independently of the Python host.
    posix = PurePosixPath(str(project_file).replace("\\", "/"))
    return Path(str(posix.parent / PROJECT_SCRIPTS_SUBDIR))


def user_scripts_dir() -> Path:
    """The per-user Scripts folder Studio also evaluates at startup.

    Offered because it is strictly more cross-project than a per-project install:
    one copy serves every project on the machine and nothing is written inside
    anyone's project tree. It is not the default, because a per-project install is
    visible to a team that shares the project.
    """
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        raise InstallError(
            "LOCALAPPDATA is not set, so the per-user FMOD Scripts folder cannot "
            "be located. Use scope='project' instead."
        )
    return Path(base) / "FMOD Studio" / PROJECT_SCRIPTS_SUBDIR


def scripts_dir_for(scope: str, project_file: str) -> Path:
    if scope == "project":
        return project_scripts_dir(project_file)
    if scope == "user":
        return user_scripts_dir()
    raise InstallError("Unknown install scope: " + repr(scope))


# ---------------------------------------------------------------------------
# reading what is already there
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ScriptFile:
    """One .js already in the target folder, and what it claims."""

    name: str
    bytes: int
    sha256: str
    menu_items: tuple[str, ...]
    project_members: tuple[str, ...]
    mentions_bridge_global: bool
    unreadable: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "bytes": self.bytes,
            "sha256": self.sha256,
            "menu_items": list(self.menu_items),
            "project_members": list(self.project_members),
            "mentions_bridge_global": self.mentions_bridge_global,
            "unreadable": self.unreadable,
        }


def _strip_js_comments_and_strings(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    text = re.sub(r"(?m)//.*$", " ", text)
    return text


def scan_script(path: Path) -> ScriptFile:
    """Describe one existing script without executing any part of it.

    Menu names are read from the raw text because they are string literals; the
    ``studio.project`` assignments are read from a comment-stripped copy, so a
    commented-out example does not get reported as a real collision.
    """
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8")
        unreadable = ""
    except UnicodeDecodeError as exc:
        # Reported rather than skipped: a script this tool cannot read is a script
        # whose collisions it cannot check, and the caller should know that.
        text = ""
        unreadable = "not valid UTF-8: " + str(exc)
    code = _strip_js_comments_and_strings(text)
    return ScriptFile(
        name=path.name,
        bytes=len(raw),
        sha256=hashlib.sha256(raw).hexdigest(),
        menu_items=tuple(sorted({m.group("name") for m in _MENU_ITEM_RE.finditer(text)})),
        project_members=tuple(
            sorted({m.group("name") for m in _PROJECT_MEMBER_RE.finditer(code)})
        ),
        mentions_bridge_global=BRIDGE_GLOBAL_PREFIX in code,
        unreadable=unreadable,
    )


def scan_scripts_dir(directory: str | Path) -> tuple[ScriptFile, ...]:
    base = Path(directory)
    if not base.is_dir():
        return ()
    found: list[ScriptFile] = []
    for path in sorted(base.iterdir(), key=lambda item: item.name.casefold()):
        if path.is_file() and path.suffix.casefold() == ".js":
            found.append(scan_script(path))
    return tuple(found)


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ---------------------------------------------------------------------------
# the plan
# ---------------------------------------------------------------------------


def build_plan(
    *,
    action: str,
    scope: str,
    source: BridgeSource,
    project_file: str,
    workspace_id: str,
    project_key: str,
    filename: str = BRIDGE_FILENAME,
    scripts_dir: str | Path | None = None,
    other_scripts_dir: str | Path | None = None,
    loaded_bridge: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Describe exactly what the write would do, and why it might not happen.

    Contains no timestamps and no absolute paths beyond the ones being acted on,
    so the same situation always hashes to the same value. That is what makes the
    token binding meaningful: re-running the dry run on unchanged disk mints a
    token for the identical plan, while any change to what is on disk changes the
    hash and the old token stops working.
    """
    if action not in ACTIONS:
        raise InstallError("Unknown install action: " + repr(action))
    if scope not in SCOPES:
        raise InstallError("Unknown install scope: " + repr(scope))
    if not filename.casefold().endswith(".js") or "/" in filename or "\\" in filename:
        raise InstallError("Refusing an unsafe bridge filename: " + repr(filename))

    directory = Path(scripts_dir) if scripts_dir is not None else scripts_dir_for(scope, project_file)
    other_scope = "user" if scope == "project" else "project"
    if other_scripts_dir is not None:
        other_directory: Path | None = Path(other_scripts_dir)
    elif scripts_dir is None:
        other_directory = scripts_dir_for(other_scope, project_file)
    else:
        # Unit callers that inject a synthetic Scripts directory should not
        # accidentally scan the real per-user FMOD folder on the test machine.
        other_directory = None
    target = directory / filename
    existing = scan_scripts_dir(directory)
    other_existing = scan_scripts_dir(other_directory) if other_directory is not None else ()

    target_exists = target.is_file()
    target_sha = sha256_of(target) if target_exists else ""
    target_matches = bool(target_exists and target_sha == source.sha256)

    others = tuple(item for item in existing if item.name.casefold() != filename.casefold())
    stray = tuple(item.name for item in others if item.mentions_bridge_global)
    hard_globals = tuple(
        item.name for item in others if BRIDGE_GLOBAL_PREFIX in " ".join(item.project_members)
    )
    menu_clash = tuple(
        item.name
        for item in others
        if set(item.menu_items) & set(BRIDGE_MENU_ITEMS)
    )
    member_clash = tuple(
        item.name
        for item in others
        if set(item.project_members) & set(BRIDGE_PROJECT_MEMBERS)
    )
    unreadable = tuple(item.name for item in others if item.unreadable)
    cross_scope = tuple(
        item.name
        for item in other_existing
        if item.mentions_bridge_global or item.name.casefold() == filename.casefold()
    )

    refusals: list[str] = []
    findings: list[str] = []

    if stray:
        # Two files defining the same global is the one failure mode a version-free
        # filename is meant to prevent, so it is refused rather than warned about:
        # Studio evaluates the whole folder at project open, the bridge's own guard
        # declines to overwrite an already-loaded copy, and which copy wins comes
        # down to load order.
        refusals.append(
            "Another script in this folder already mentions " + BRIDGE_GLOBAL_PREFIX
            + " (" + ", ".join(stray) + "). Two copies would both load at project "
            "open and the older one could win. Remove the stray copy first."
        )
    if unreadable:
        findings.append(
            "Could not decode " + ", ".join(unreadable) + " as UTF-8, so their "
            "menu items and globals were not checked for collisions."
        )
    if cross_scope and action != "uninstall":
        refusals.append(
            "The other FMOD Scripts scope ('" + other_scope + "') already contains "
            "a bridge copy (" + ", ".join(cross_scope) + "). Project and user "
            "copies would both load and whichever ran first could win. Remove or "
            "uninstall the other copy before continuing."
        )

    if action == "install":
        if target_matches:
            verdict = "already_installed"
            findings.append(
                filename + " is already present and byte-identical to the packaged "
                "source, so there is nothing to write. Use upgrade_bridge to "
                "reload it, or check_fmod_bridge to see whether it is loaded."
            )
        elif target_exists:
            verdict = "refused"
            refusals.append(
                filename + " already exists with different content (sha256 "
                + target_sha[:12] + "). install_bridge never overwrites; use "
                "upgrade_bridge, which backs the old file up first."
            )
        else:
            verdict = "ready"
        writes = [target.as_posix()] if verdict == "ready" else []
        deletes: list[str] = []
    elif action == "upgrade":
        if not target_exists:
            verdict = "refused"
            refusals.append(
                filename + " is not present, so there is nothing to upgrade. Use "
                "install_bridge."
            )
        elif (
            target_matches
            and loaded_bridge
            and loaded_bridge.get("state") == "loaded"
            and loaded_bridge.get("loaded_version") == source.version
            and loaded_bridge.get("loaded_api_schema") == source.api_schema
            and (
                loaded_bridge.get("reported_source_file") is None
                or paths_agree(loaded_bridge["reported_source_file"], target.as_posix())
            )
        ):
            verdict = "already_installed"
            findings.append("The installed bytes and running bridge match the package. No upgrade needed.")
        elif target_matches:
            # Not "nothing to do": the file matching does not mean the loaded copy
            # matches, and re-evaluating the source is exactly how a stale loaded
            # bridge gets replaced.
            verdict = "ready"
            findings.append(
                filename + " is already byte-identical to the packaged source. The "
                "upgrade will still clear the loaded global and evaluate the "
                "source again, which is how a stale in-memory copy is replaced."
            )
        else:
            verdict = "ready"
        writes = [target.as_posix()] if verdict == "ready" else []
        deletes = []
    else:  # uninstall
        if not target_exists:
            verdict = "refused"
            refusals.append(filename + " is not present, so there is nothing to remove.")
        else:
            verdict = "ready"
        writes = []
        deletes = [target.as_posix()] if verdict == "ready" else []

    if refusals and verdict != "refused":
        verdict = "refused"

    plan: dict[str, Any] = {
        "kind": "fmod_bridge_install",
        "action": action,
        "scope": scope,
        "verdict": verdict,
        "scripts_dir": directory.as_posix(),
        "scripts_dir_exists": directory.is_dir(),
        "filename": filename,
        "target_path": target.as_posix(),
        "target_exists": target_exists,
        "target_sha256": target_sha,
        "target_matches_source": target_matches,
        "writes": writes,
        "deletes": deletes,
        "existing_scripts": [item.to_dict() for item in existing],
        "existing_script_count": len(existing),
        "scope_scans": {
            scope: {
                "scripts_dir": directory.as_posix(),
                "scripts": [item.to_dict() for item in existing],
            },
            other_scope: {
                "scripts_dir": other_directory.as_posix() if other_directory is not None else "",
                "scripts": [item.to_dict() for item in other_existing],
            },
        },
        "collisions": {
            "filename": [item.name for item in existing if item.name.casefold() == filename.casefold()],
            "menu_items": list(menu_clash),
            "project_members": list(member_clash),
            "bridge_global": list(hard_globals),
            "stray_bridge_copies": list(stray),
            "cross_scope_bridge_copies": list(cross_scope),
        },
        "declares": {
            "globals": list(BRIDGE_GLOBALS),
            "soft_globals": list(BRIDGE_SOFT_GLOBALS),
            "menu_items": list(BRIDGE_MENU_ITEMS),
            "project_members": list(BRIDGE_PROJECT_MEMBERS),
        },
        "project": {
            "project_file": project_file,
            "workspace_id": workspace_id,
            "project_key": project_key,
        },
        "refusals": refusals,
        "findings": findings,
        **source.to_dict(),
    }
    plan["plan_hash"] = canonical_plan_hash(plan)
    return plan


def plan_id_for(plan: dict[str, Any]) -> str:
    """A safe, stable id for the state directory, derived from the plan hash."""
    return "bridge-{0}-{1}".format(plan["action"], str(plan.get("plan_hash") or "")[:12])


def drift_against_disk(plan: dict[str, Any]) -> list[str]:
    """What changed on disk since the plan was made.

    Checked immediately before the write as well as at plan time. The token proves
    the plan was reviewed; only this proves the folder still looks the way the
    review said it did.
    """
    target = Path(plan["target_path"])
    drift: list[str] = []
    exists = target.is_file()
    if exists != bool(plan.get("target_exists")):
        drift.append(
            "{0} {1} exist when the plan was made and {2} now.".format(
                plan["filename"],
                "did" if plan.get("target_exists") else "did not",
                "does" if exists else "does not",
            )
        )
    elif exists:
        current = sha256_of(target)
        if current != str(plan.get("target_sha256") or ""):
            drift.append(
                "{0} changed on disk since the plan was made (sha256 {1} then, "
                "{2} now).".format(plan["filename"], str(plan.get("target_sha256"))[:12], current[:12])
            )
    recorded = {item["name"]: item["sha256"] for item in plan.get("existing_scripts") or []}
    current_scripts = {item.name: item.sha256 for item in scan_scripts_dir(plan["scripts_dir"])}
    for name in sorted(set(recorded) | set(current_scripts)):
        if name.casefold() == str(plan["filename"]).casefold():
            continue  # already covered above, with a better message
        if name not in current_scripts:
            drift.append("Script " + name + " was removed since the plan was made.")
        elif name not in recorded:
            drift.append("Script " + name + " appeared since the plan was made.")
        elif recorded[name] != current_scripts[name]:
            drift.append("Script " + name + " was edited since the plan was made.")
    for scope_name, scope_scan in (plan.get("scope_scans") or {}).items():
        directory = str(scope_scan.get("scripts_dir") or "")
        if not directory or _normalize(directory) == _normalize(plan["scripts_dir"]):
            continue
        recorded_other = {
            item["name"]: item["sha256"] for item in scope_scan.get("scripts") or []
        }
        current_other = {
            item.name: item.sha256 for item in scan_scripts_dir(directory)
        }
        for name in sorted(set(recorded_other) | set(current_other)):
            if name not in current_other:
                drift.append(scope_name + " scope script " + name + " was removed.")
            elif name not in recorded_other:
                drift.append(scope_name + " scope script " + name + " appeared.")
            elif recorded_other[name] != current_other[name]:
                drift.append(scope_name + " scope script " + name + " was edited.")
    return drift


# ---------------------------------------------------------------------------
# the write
# ---------------------------------------------------------------------------


def write_bridge_file(plan: dict[str, Any], source: BridgeSource) -> dict[str, Any]:
    """Write the one file the plan names, and verify it landed byte-for-byte.

    Refuses any path the plan did not name, which is what keeps "only one file is
    written" a property of the code rather than of the caller's good behaviour.
    Written to a temporary name and moved into place, so an interrupted install
    cannot leave a half-written script for Studio to evaluate at project open.
    """
    writes = list(plan.get("writes") or [])
    if len(writes) != 1:
        raise InstallError(
            "This plan does not write exactly one file, so there is nothing to do."
        )
    target = _validated_target(plan, writes[0])
    target.parent.mkdir(parents=True, exist_ok=True)
    action = str(plan.get("action") or "")
    if action == "install":
        # Direct exclusive creation is intentional. A check followed by replace
        # has a race in which a newly appeared hand-written file gets overwritten.
        try:
            with target.open("xb") as handle:
                handle.write(source.raw)
                handle.flush()
                os.fsync(handle.fileno())
        except FileExistsError as exc:
            raise InstallRefused(
                "The bridge target appeared after preview; install never overwrites: "
                + target.as_posix()
            ) from exc
        except Exception:
            try:
                if target.is_file() and sha256_of(target) != source.sha256:
                    target.unlink()
            except OSError:
                pass
            raise
    else:
        expected = str(plan.get("target_sha256") or "")
        if not target.is_file() or sha256_of(target) != expected:
            raise InstallRefused(
                "The bridge target changed immediately before replacement; preview again."
            )
        temporary = target.with_name(
            target.name + ".mcp-tmp-" + secrets.token_hex(6)
        )
        try:
            with temporary.open("xb") as handle:
                handle.write(source.raw)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, target)
        finally:
            try:
                temporary.unlink()
            except OSError:
                pass
    landed = sha256_of(target)
    if landed != source.sha256:
        raise InstallError(
            "The bridge file on disk does not match the packaged source after "
            "writing it (expected " + source.sha256[:12] + ", found " + landed[:12] + ")."
        )
    return {"path": target.as_posix(), "sha256": landed, "bytes": source.bytes}


def backup_file(path: str | Path, destination_dir: str | Path, *, label: str = "") -> dict[str, Any]:
    """Copy a file into the state directory before it is replaced or removed.

    Nothing is deleted or overwritten without a copy landing here first, so an
    uninstall of a hand-edited bridge is recoverable even though the tool refuses
    to reason about what the edits were.
    """
    source = Path(path)
    if not source.is_file():
        return {"backed_up": False, "reason": "file does not exist"}
    target_dir = Path(destination_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()) + "-" + secrets.token_hex(4)
    suffix = ("-" + label) if label else ""
    target = target_dir / (stamp + suffix + "-" + source.name)
    shutil.copy2(source, target)
    return {
        "backed_up": True,
        "path": target.as_posix(),
        "sha256": sha256_of(target),
        "bytes": target.stat().st_size,
    }


def remove_bridge_file(plan: dict[str, Any]) -> dict[str, Any]:
    deletes = list(plan.get("deletes") or [])
    if len(deletes) != 1:
        raise InstallError(
            "This plan does not delete exactly one file, so there is nothing to do."
        )
    target = _validated_target(plan, deletes[0])
    expected = str(plan.get("target_sha256") or "")
    if not target.is_file() or sha256_of(target) != expected:
        raise InstallRefused(
            "The bridge target changed immediately before deletion; preview again."
        )
    target.unlink()
    return {"path": target.as_posix(), "removed": True, "still_present": target.is_file()}


def _validated_target(plan: dict[str, Any], value: str | Path) -> Path:
    """Prove the mutator is still acting on the one planned filename."""
    target = Path(value)
    planned = Path(str(plan.get("target_path") or ""))
    directory = Path(str(plan.get("scripts_dir") or ""))
    if (
        _normalize(target.as_posix()) != _normalize(planned.as_posix())
        or _normalize(target.parent.as_posix()) != _normalize(directory.as_posix())
        or target.name != str(plan.get("filename") or "")
    ):
        raise InstallRefused("The bridge target is outside the planned Scripts path.")
    return target


# ---------------------------------------------------------------------------
# loading and unloading, over the scripting socket
# ---------------------------------------------------------------------------

#: Removes the bridge global, and the console alias only when it still points at
#: that same object. Pre-authored: nothing here is composed from caller input.
#: Written as an expression over the file-scope ``this`` because, exactly as in the
#: bridge itself, a strict-mode function would see ``this`` as undefined and could
#: not reach the global object at all.
CLEAR_GLOBAL_JS = (
    "(function(g){"
    'var k="' + BRIDGE_GLOBAL + '";'
    'var a="' + BRIDGE_ALIAS + '";'
    'var expected=/*EXPECTED*/null;'
    'function refuse(why){return JSON.stringify({cleared:false,aliasCleared:false,refused:why,writesMayHaveApplied:false});}'
    'function norm(p){return String(p).replace(/\\\\/g,"/").toLowerCase();}'
    'function data(o,key){var d=Object.getOwnPropertyDescriptor(o,key);'
    'if(!d||!Object.prototype.hasOwnProperty.call(d,"value"))throw new Error("Unknown/accessor bridge field: "+key);return d.value;}'
    'if(!expected||!expected.loaded)return refuse("Missing exact runtime binding");'
    'if(norm(studio.project.filePath)!==norm(expected.project_file)||String(studio.project.workspace.id)!==expected.workspace_id)'
    'return refuse("Live project changed before clear");'
    'var descriptor=Object.getOwnPropertyDescriptor(g,k);'
    'if(descriptor&&!Object.prototype.hasOwnProperty.call(descriptor,"value"))return refuse("Unknown bridge accessor");'
    'var had=!!descriptor&&descriptor.value!==undefined;var b=had?descriptor.value:null;'
    'if(had!==(expected.loaded.state!=="missing"))return refuse("Bridge presence changed before clear");'
    "var version=null;"
    'if(had){if(!b||typeof b!=="object")return refuse("Unknown bridge object");'
    'version=data(b,"VERSION");var source=data(b,"SOURCE_FILE");'
    'if(version!==expected.loaded.loaded_version||data(b,"API_SCHEMA")!==expected.loaded.loaded_api_schema||'
    '(source===null?expected.loaded.reported_source_file!==null:'
    'typeof source!=="string"||typeof expected.loaded.reported_source_file!=="string"||norm(source)!==norm(expected.loaded.reported_source_file)))'
    'return refuse("Bridge identity changed before clear");'
    'if(data(b,"_session")!==null)return refuse("Bridge session is open or unknown");}'
    "var aliasWasOurs=false;"
    'var alias=Object.getOwnPropertyDescriptor(g,a);'
    'aliasWasOurs=!!(had&&alias&&Object.prototype.hasOwnProperty.call(alias,"value")&&alias.value===b);'
    "try{delete g[k];}catch(e2){g[k]=undefined;}"
    'if(typeof g[k]!=="undefined")return refuse("Bridge global could not be removed; alias preserved");'
    "if(aliasWasOurs){try{delete g[a];}catch(e3){g[a]=undefined;}}"
    "return JSON.stringify({had:had,version:version,"
    'cleared:(typeof g[k]==="undefined"),'
    "aliasWasOurs:aliasWasOurs,"
    'aliasCleared:(!aliasWasOurs||typeof g[a]==="undefined")});'
    "})(this)"
)


def build_clear_script(expected: dict[str, Any]) -> str:
    loaded = expected.get("loaded") if type(expected) is dict else None
    if (type(loaded) is not dict or loaded.get("state") not in ("missing", "loaded", "observed")
            or type(expected.get("project_file")) is not str or not expected["project_file"]
            or type(expected.get("workspace_id")) is not str or not expected["workspace_id"]
            or (loaded["state"] != "missing" and loaded.get("session_open") is not False)):
        raise InstallError("Clearing a bridge requires an exact project and known closed runtime binding.")
    return CLEAR_GLOBAL_JS.replace("/*EXPECTED*/null", json.dumps(expected, ensure_ascii=True, allow_nan=False))


def clear_loaded_bridge(client: Any, *, expected: dict[str, Any]) -> dict[str, Any]:
    """Drop the loaded bridge so a fresh copy can define itself.

    Necessary because the bridge refuses to overwrite an already-loaded copy --
    the right behaviour when Studio evaluates a stray duplicate at project open,
    and the reason an upgrade has to be explicit about clearing first.
    """
    payload = client.evaluate(build_clear_script(expected), kind="apply").json()
    return payload if isinstance(payload, dict) else {"cleared": False}


def load_bridge_source(client: Any, source: BridgeSource, *, identity: dict,
                       verify_safety, expected_policy: dict) -> dict[str, Any]:
    """Transfer fixed package bytes, verify the full digest and commit once.

    Only the token-owning installer calls this helper. It must provide the
    reviewed loader policy and a fresh clean/identity guard. A large script is
    never sent as one unframed block or replayed after an uncertain response.
    """
    from batchweaponiser.fmod.fmod_bridge_transfer import transfer_bridge_source
    return transfer_bridge_source(client, source, identity=identity,
                                  verify_safety=verify_safety, expected_policy=expected_policy)




RECONCILE_KIND = "fmod-bridge-reconcile-v1"


def _source_load(hello):
    if type(hello) is not dict or "sourceLoad" not in hello:
        return None
    payload = hello.get("sourceLoad")
    if payload is None:
        return None
    if type(payload) is not dict:
        raise InstallError("Bridge sourceLoad is unreadable")
    return payload


def reconcile_loaded_bridge(
    adapter,
    source: BridgeSource,
    *,
    expected_identity=None,
    expected_nonce=None,
    expected_path="",
    hello=None,
) -> dict[str, Any]:
    """Read-only disk + loaded-bytes proof. Never rewrites a spend or replays a transfer."""
    report = {
        "kind": RECONCILE_KIND,
        "distinct_from_spend": True,
        "does_not_rewrite_spend": True,
        "transfer_replayed": False,
        "loaded_proved": False,
        "identity_matches": None,
        "disk_matches_source": False,
        "loaded_bytes_match_source": False,
        "nonce_matches": None,
        "user_scope_pollution": False,
        "problems": [],
        "source_load": None,
        "disk_sha256": "",
        "expected_path": expected_path or "",
        "expected_nonce": expected_nonce,
        "source_sha256": source.sha256,
        "source_bytes": len(source.raw),
    }
    problems = report["problems"]
    if expected_path:
        target = Path(expected_path)
        disk = sha256_of(target) if target.is_file() else ""
        report["disk_sha256"] = disk
        report["disk_matches_source"] = bool(disk) and disk == source.sha256
        if not target.is_file():
            problems.append("No bridge file exists at the expected installed path")
        elif not report["disk_matches_source"]:
            problems.append("Installed bridge file is not the expected source")
    if expected_identity is not None:
        project_file = str((expected_identity or {}).get("project_file") or "")
        try:
            user_dir = user_scripts_dir()
            user_copy = user_dir / BRIDGE_FILENAME
            if user_copy.is_file():
                report["user_scope_pollution"] = True
                problems.append("A bridge file exists in the user Scripts directory")
        except Exception as exc:
            problems.append("User Scripts scope could not be inspected: " + str(exc))

    if hello is None:
        try:
            hello = adapter.bridge_hello()
        except Exception as exc:
            problems.append("Live hello failed: " + type(exc).__name__ + ": " + str(exc))
            report["hello_error"] = {"type": type(exc).__name__, "message": str(exc)}
            return report
    load = None
    try:
        load = _source_load(hello)
    except InstallError as exc:
        problems.append(str(exc))
        return report
    report["source_load"] = (
        {"protocol": load.get("protocol"), "sha256": load.get("sha256"),
         "bytes": load.get("bytes"), "nonce": load.get("nonce")}
        if type(load) is dict else None
    )
    if type(load) is not dict:
        problems.append("Loaded sourceLoad receipt is absent, so loaded bytes are not proved")
    else:
        sha = load.get("sha256")
        nbytes = load.get("bytes")
        nonce = load.get("nonce")
        report["loaded_bytes_match_source"] = (
            type(sha) is str and sha == source.sha256
            and type(nbytes) is int and nbytes == len(source.raw)
        )
        if not report["loaded_bytes_match_source"]:
            problems.append("Loaded sourceLoad sha256/bytes do not match the expected source")
        if expected_nonce is not None:
            report["nonce_matches"] = type(nonce) is str and nonce == expected_nonce
            if report["nonce_matches"] is not True:
                problems.append("Loaded sourceLoad nonce does not match the attempted transfer")
        else:
            report["nonce_matches"] = None
    if expected_identity is not None:
        expected_file = str(expected_identity.get("project_file") or "")
        expected_workspace = str(expected_identity.get("workspace_id") or "")
        expected_version = list(expected_identity.get("version_tuple") or [])
        project = hello.get("project") if type(hello.get("project")) is dict else {}
        studio = hello.get("studio") if type(hello.get("studio")) is dict else {}
        live_file = str(project.get("filePath") or "")
        live_workspace = str(project.get("workspaceId") or "")
        live_version = [
            studio.get("productVersion"),
            studio.get("majorVersion"),
            studio.get("minorVersion"),
        ] if studio else []
        # Hello may omit project/studio when a test adapter only returns bridge fields;
        # identity is then proved by the caller’s live identity check, not invented here.
        if live_file or live_workspace or any(part is not None for part in live_version):
            report["identity_matches"] = (
                (not expected_file or paths_agree(live_file, expected_file))
                and (not expected_workspace or live_workspace == expected_workspace)
                and (not expected_version or live_version == expected_version)
            )
            if report["identity_matches"] is not True:
                problems.append("Live hello identity does not match the reviewed project")
        else:
            report["identity_matches"] = None
    report["loaded_proved"] = bool(
        report["disk_matches_source"]
        and report["loaded_bytes_match_source"]
        and report["user_scope_pollution"] is False
        and (report["nonce_matches"] is True if expected_nonce is not None else True)
        and (report["identity_matches"] is not False)
        and not problems
    )
    return report


# ---------------------------------------------------------------------------
# handshake
# ---------------------------------------------------------------------------


def check_handshake(
    hello: dict[str, Any],
    source: BridgeSource,
    *,
    expected_path: str = "",
    disk_sha256: str = "",
) -> dict[str, Any]:
    """Compare a live ``hello`` against the source that was supposed to be loaded.

    Two independent facts, kept separate because they can disagree and the
    difference matters:

    * ``version_matches`` / ``schema_matches`` -- what is loaded in Studio right
      now agrees with the packaged source's declarations.
    * ``file_matches_source`` -- the bytes at the installed path are the packaged
      source's bytes, which is what the next project open will load.

    ``sourceFile`` is reported but never required: measured, it is null when the
    bridge was loaded by evaluating the source rather than from the file, so
    demanding it would fail every fresh install.
    """
    loaded_version = str(hello.get("bridgeVersion") or "")
    loaded_schema = hello.get("apiSchema")
    source_file = hello.get("sourceFile")
    version_matches = loaded_version == source.version
    schema_matches = int(loaded_schema or -1) == source.api_schema
    file_matches = bool(disk_sha256) and disk_sha256 == source.sha256

    source_file_note = ""
    if source_file is None:
        source_file_note = (
            "The loaded bridge reports no source file, which is expected right "
            "after an install: it was loaded by evaluating the source over the "
            "socket, not read from disk. It will report the file path after the "
            "project is reopened."
        )
    elif expected_path and _normalize(str(source_file)) != _normalize(expected_path):
        source_file_note = (
            "The loaded bridge was read from " + str(source_file) + ", not from "
            + expected_path + ". Another copy is loaded."
        )

    problems: list[str] = []
    if not version_matches:
        problems.append(
            "Loaded bridge is version " + (loaded_version or "unknown")
            + " but the packaged source declares " + source.version + "."
        )
    if not schema_matches:
        problems.append(
            "Loaded bridge reports API schema " + str(loaded_schema)
            + " but the packaged source declares " + str(source.api_schema) + "."
        )
    if disk_sha256 and not file_matches:
        problems.append(
            "The file at the installed path is not the packaged source (sha256 "
            + disk_sha256[:12] + " on disk, " + source.sha256[:12] + " packaged)."
        )
    if expected_path and not disk_sha256:
        problems.append(
            "No bridge file exists at the expected installed path: " + expected_path + "."
        )
    if source_file is not None and expected_path and _normalize(str(source_file)) != _normalize(expected_path):
        problems.append(source_file_note)
    return {
        "ok": not problems,
        "loaded_version": loaded_version,
        "loaded_api_schema": loaded_schema,
        "expected_version": source.version,
        "expected_api_schema": source.api_schema,
        "version_matches": version_matches,
        "schema_matches": schema_matches,
        "file_matches_source": file_matches,
        "disk_sha256": disk_sha256,
        "source_sha256": source.sha256,
        "reported_source_file": source_file,
        "source_file_note": source_file_note,
        "session_open": bool(hello.get("sessionOpen")),
        "open_plan_id": hello.get("openPlanId"),
        "problems": problems,
    }


# ---------------------------------------------------------------------------
# the install log
# ---------------------------------------------------------------------------


def install_log_path(state: ProjectState) -> Path:
    return state.root / "bridge_installs.jsonl"


def append_install_log(state: ProjectState, record: dict[str, Any]) -> Path:
    """Append one line per completed action. Never rewritten, only appended.

    This is the answer to "what did this tool ever put on my disk", and it has to
    survive the state directory being inspected long after the fact, so it is a
    flat append-only file rather than anything with structure to corrupt.
    """
    state.ensure()
    path = install_log_path(state)
    line = json.dumps({"at": _utc_iso(), **record}, ensure_ascii=False, sort_keys=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")
    return path


def read_install_log(state: ProjectState, *, limit: int = 50) -> list[dict[str, Any]]:
    path = install_log_path(state)
    if not path.is_file():
        return []
    records: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            records.append(json.loads(line))
        except ValueError:
            records.append({"unparsable": line[:200]})
    return records[-limit:]


def backups_dir(state: ProjectState) -> Path:
    return state.root / "bridge_backups"


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _normalize(value: str) -> str:
    return str(value or "").replace("\\", "/").casefold().rstrip("/")


def paths_agree(left: str, right: str) -> bool:
    """Whether two paths name the same file, for echo checking.

    Case-folded and slash-normalized: Studio reports forward slashes, Windows
    reports either, and a caller echoing a path back should not have to guess
    which. Not resolved through the filesystem, because the point is to compare
    what the caller said against what Studio said -- not to consult a third
    source that could paper over a real disagreement.
    """
    return _normalize(left) == _normalize(right)


def _utc_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def state_for(project_key: str) -> ProjectState:
    try:
        return ProjectState.for_key(project_key).ensure()
    except StateError as exc:
        raise InstallError(str(exc)) from exc
