"""Per-project state, fingerprints, snapshots and confirmation tokens for FMOD.

FMOD Studio has no undo group, so a write there cannot be wrapped in a
transaction the tool can cancel. Everything in this module exists to replace that
missing guarantee with two things a caller can actually rely on:

1. A content snapshot and a fingerprint diff, so after a write we can say exactly
   which files changed -- including any that the plan never declared.
2. A confirmation token bound to the plan, the project and the stage, so the
   thing that gets applied is the thing that was previewed, once.

Deliberately version-control free. The safety net must behave identically on an
SVN working copy, a Git repository, Perforce or a plain folder, so nothing here
ever shells out to a VCS.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import secrets
import shutil
import stat
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Literal

Stage = Literal["apply", "save", "build", "install_bridge", "restore", "rollback"]

#: How long a minted token stays spendable. Build gets longer because a large
#: project legitimately takes a while to think about.
TOKEN_TTL_SECONDS: dict[str, int] = {
    "apply": 15 * 60,
    "save": 15 * 60,
    "build": 60 * 60,
    "install_bridge": 15 * 60,
    "restore": 15 * 60,
    "rollback": 15 * 60,
}

#: Plan fields excluded from the hash a token binds to. Re-validating a plan
#: rewrites these, and that must not invalidate a token; editing an operation's
#: content must. ``plan_hash`` is excluded for a different reason: a plan that
#: carries its own hash cannot include that field in the hash without being
#: self-referential, and the install plans do carry it so a caller can see it.
VOLATILE_PLAN_FIELDS = ("status", "created_at", "summary", "warnings", "errors", "plan_hash")
VOLATILE_OP_FIELDS = ("status", "warnings", "errors")

#: Metadata layout is one XML file per object, named for its GUID.
_METADATA_GUID_RE = re.compile(
    r"^(?P<cls>[^/\\]+)[/\\]\{(?P<guid>[0-9a-fA-F-]{36})\}\.xml$"
)

#: The four project-wide Metadata files. These are *named* rather than excused:
#: measured on a real apply, creating a folder, an event, a bank and a bus added
#: four files and modified none of these, so a blanket allowance buys nothing --
#: and it costs a great deal, because a deliberate undeclared change to the master
#: bus volume lands in Master.xml and would then be reported as clean. Mixer, tags
#: and workspace changes are among the most important things to surface, so they
#: are classified into their own bucket and count as unexpected unless a caller
#: explicitly allows them for a specific operation.
PROJECT_WIDE_METADATA_FILES = ("Workspace.xml", "Mixer.xml", "Master.xml", "Tags.xml")

#: Kept as an alias because it reads as a set of files rather than a policy, but
#: nothing allows these by default any more.
ROOT_METADATA_FILES = PROJECT_WIDE_METADATA_FILES

#: Plan-directory names the tools claim for themselves, each the ``_PLAN_ID`` of
#: one module. ``plan_dir`` refuses these and ``tool_plan_dir`` accepts only
#: these, so a caller-supplied plan id and a tool-owned directory can never name
#: the same place. That matters most for ``build_fmod_banks``: the Restore tool
#: treats its contents as trusted Build reports, and Apply's plan id comes
#: straight from the submitted plan. There is a test asserting this set equals the
#: ``_PLAN_ID`` constants that actually exist, so the list cannot silently drift.
RESERVED_PLAN_IDS = frozenset({"build_fmod_banks", "save_fmod_project"})


class StateError(RuntimeError):
    """Base class for state-directory and token failures."""


class TokenInvalid(StateError):
    """The token does not exist, or is not the token this call needs."""


class TokenExpired(StateError):
    """The token was minted too long ago to be spent."""


class TokenConsumed(StateError):
    """The token was already spent. Tokens are single use by design."""


class PlanChanged(StateError):
    """The plan differs from the one the token was minted against."""


class ProjectMismatch(StateError):
    """The token was minted against a different project than the live one."""


class ProjectMutationBusy(StateError):
    """Another mutating FMOD stage already owns this project's write lease."""


# ---------------------------------------------------------------------------
# state directory
# ---------------------------------------------------------------------------


def state_root() -> Path:
    """Root of the tool's own state, overridable for tests and roamed profiles."""
    override = os.environ.get("BATCHWEAPONISER_STATE_DIR")
    if override:
        return Path(override)
    return Path.home() / ".batchweaponiser"


def fmod_root() -> Path:
    return state_root() / "fmod"


@dataclass(slots=True)
class ProjectState:
    """One project's corner of the state directory.

    Keyed by the composite project key rather than by name or path alone, so a
    copied project cannot share another copy's snapshots. See
    ``fmod_adapter.derive_project_key`` for why each half is needed.
    """

    project_key: str
    root: Path

    @classmethod
    def for_key(cls, project_key: str) -> "ProjectState":
        if not project_key or "/" in project_key or "\\" in project_key or ".." in project_key:
            raise StateError("Refusing an unsafe project key: " + repr(project_key))
        return cls(project_key=project_key, root=fmod_root() / project_key)

    # -- layout ------------------------------------------------------------

    @property
    def descriptor_path(self) -> Path:
        return self.root / "project.json"

    @property
    def tokens_dir(self) -> Path:
        return self.root / "tokens"

    @property
    def snapshots_dir(self) -> Path:
        return self.root / "snapshots"

    @property
    def log_dir(self) -> Path:
        return self.root / "log"

    @property
    def mutation_lock_path(self) -> Path:
        return self.root / "mutation.lock"

    def plan_dir(self, plan_id: str) -> Path:
        """Directory for one plan, named by a caller-supplied or derived plan id.

        Refuses the ids the tools own for themselves. Apply takes its plan id
        straight from the submitted plan, so without this a caller could aim an
        Apply plan's snapshot and report at the Build tool's directory -- which
        the Restore tool reads as its source of trusted Build reports. Use
        :meth:`tool_plan_dir` for a directory named by a module constant.
        """
        _require_safe_id(plan_id, "plan id")
        if plan_id in RESERVED_PLAN_IDS:
            raise StateError(
                "Plan id {0!r} is reserved for the tool that owns it; a submitted "
                "plan may not name it.".format(plan_id)
            )
        return self.snapshots_dir / plan_id

    def tool_plan_dir(self, plan_id: str) -> Path:
        """Directory owned by one tool, named by a module constant, never a caller.

        Separate from :meth:`plan_dir` so that "this directory cannot be written
        through a caller-chosen name" is a property of the code rather than of
        every call site remembering to check.
        """
        if plan_id not in RESERVED_PLAN_IDS:
            raise StateError(
                "{0!r} is not a registered tool-owned plan id. Add it to "
                "RESERVED_PLAN_IDS so plan_dir refuses it too.".format(plan_id)
            )
        _require_safe_id(plan_id, "plan id")
        return self.snapshots_dir / plan_id

    def ensure(self) -> "ProjectState":
        for directory in (self.root, self.tokens_dir, self.snapshots_dir, self.log_dir):
            directory.mkdir(parents=True, exist_ok=True)
        return self

    # -- descriptor --------------------------------------------------------

    def read_descriptor(self) -> dict[str, Any]:
        if not self.descriptor_path.is_file():
            return {}
        try:
            return json.loads(read_json_text(self.descriptor_path))
        except (OSError, ValueError):
            return {}

    def record_project(
        self,
        *,
        workspace_id: str,
        project_file: str,
        project_name: str = "",
        studio_version: str = "",
        serialization_model: str = "",
    ) -> dict[str, Any]:
        """Write or update the descriptor, reporting a project that looks copied.

        Two working copies with the same workspace GUID but different paths are
        almost always a copy of one project, and merging their snapshots would
        make either one's rollback wrong. The composite key already keeps them
        apart; this records the observation so it can be reported rather than
        silently tolerated.
        """
        self.ensure()
        existing = self.read_descriptor()
        now = _utc_iso()
        aliases = list(existing.get("alias_paths") or [])
        previous = existing.get("project_file")
        notes = list(existing.get("notes") or [])
        if previous and previous != project_file:
            if previous not in aliases:
                aliases.append(previous)
            notes.append(
                "{0}: project_file changed from {1} to {2}".format(now, previous, project_file)
            )
        descriptor = {
            "project_key": self.project_key,
            "workspace_id": workspace_id,
            "project_file": project_file,
            "project_name": project_name,
            "studio_version": studio_version,
            "serialization_model": serialization_model,
            "first_seen": existing.get("first_seen") or now,
            "last_seen": now,
            "alias_paths": aliases,
            "notes": notes[-20:],
        }
        _write_json(self.descriptor_path, descriptor)
        return descriptor


_MUTATION_THREAD_LOCKS_GUARD = threading.Lock()
_MUTATION_THREAD_LOCKS: dict[str, threading.Lock] = {}
_STATE_JSON_THREAD_LOCK = threading.Lock()


def _mutation_thread_lock(path: Path) -> threading.Lock:
    key = str(path.resolve()).replace("\\", "/").casefold()
    with _MUTATION_THREAD_LOCKS_GUARD:
        return _MUTATION_THREAD_LOCKS.setdefault(key, threading.Lock())


class ProjectMutationLease:
    """Fail-fast project-wide lease shared by every mutating FMOD stage.

    The Python lock prevents two tool threads in this process from interleaving
    Apply, Save, Build, Restore or bridge lifecycle work.  The byte-range/file
    lock provides the same guarantee across multiple MCP server processes.  The
    operating system owns the lock lifetime, so a crashed process releases it;
    the small lock file itself is deliberately persistent and is never used as a
    stale-lock signal.
    """

    def __init__(self, state: ProjectState, *, stage: str) -> None:
        if stage not in TOKEN_TTL_SECONDS:
            raise StateError("Unknown mutation lease stage: " + repr(stage))
        self.state = state
        self.stage = stage
        self.path = state.mutation_lock_path
        self._thread_lock = _mutation_thread_lock(self.path)
        self._handle: Any | None = None
        self._locked = False

    def __enter__(self) -> "ProjectMutationLease":
        if not self._thread_lock.acquire(blocking=False):
            raise ProjectMutationBusy(
                "Another FMOD mutation is already running for project "
                + self.state.project_key
                + "; refusing to interleave stage "
                + self.stage
                + "."
            )
        try:
            self.state.ensure()
            handle = self._open_handle()
            handle.seek(0, os.SEEK_END)
            if handle.tell() == 0:
                handle.write(b"\0")
                handle.flush()
                os.fsync(handle.fileno())
            handle.seek(0)
            try:
                _lock_file_nonblocking(handle)
            except OSError as exc:
                handle.close()
                raise ProjectMutationBusy(
                    "Another MCP process is already mutating project "
                    + self.state.project_key
                    + "; refusing stage "
                    + self.stage
                    + "."
                ) from exc
            self._handle = handle
            self._locked = True
            return self
        except Exception:
            self._thread_lock.release()
            raise

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        try:
            if self._locked and self._handle is not None:
                try:
                    _unlock_file(self._handle)
                finally:
                    self._handle.close()
        finally:
            self._locked = False
            self._handle = None
            self._thread_lock.release()

    def _open_handle(self):
        """Default opener; specialized native coordinators may tighten it."""
        return self.path.open('a+b')


def _lock_file_nonblocking(handle: Any) -> None:
    if os.name == "nt":
        import msvcrt

        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        return
    if os.name == "posix":
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return
    raise StateError("Project mutation leases are unsupported on os.name=" + repr(os.name))


def _lock_file_blocking(handle: Any) -> None:
    if os.name == "nt":
        import msvcrt

        msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        return
    if os.name == "posix":
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        return
    raise StateError("State file locks are unsupported on os.name=" + repr(os.name))


def _unlock_file(handle: Any) -> None:
    handle.seek(0)
    if os.name == "nt":
        import msvcrt

        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        return
    if os.name == "posix":
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        return
    raise StateError("Project mutation leases are unsupported on os.name=" + repr(os.name))


# ---------------------------------------------------------------------------
# fingerprints
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FingerprintPolicy:
    """How a fingerprint was taken.

    Recorded alongside the data because comparing a deep-hashed set against a
    shallow one would report every file as modified. A diff refuses to run across
    mismatched policies rather than producing that.
    """

    deep: bool
    patterns: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {"deep": self.deep, "patterns": list(self.patterns)}


def sha256_file(path: Path, *, chunk: int = 1 << 20) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            block = handle.read(chunk)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def _deep_full_inventory(base: Path) -> dict[str, dict[str, Any]]:
    """Enumerate once, then independently read every file in this observation."""
    directories = [(str(base), "")]
    paths = []
    while directories:
        directory, prefix = directories.pop()
        with os.scandir(directory) as entries:
            for entry in entries:
                rel = prefix + entry.name
                if entry.is_dir(follow_symlinks=False):
                    info = entry.stat(follow_symlinks=False)
                    if getattr(info, "st_file_attributes", 0) & 0x400:
                        raise StateError("Reparse directory in deep inventory: " + rel)
                    directories.append((entry.path, rel + "/"))
                elif entry.is_file():
                    paths.append((entry.path, rel))

    def identity(value):
        # Access time may advance during the read and is not part of the
        # fingerprint or the file-change predicate.
        return (value.st_dev, value.st_ino, value.st_mode, value.st_nlink, value.st_size,
                value.st_mtime_ns, value.st_ctime_ns)

    def read(item):
        path, rel = item
        with open(path, "rb") as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode):
                raise StateError("Non-regular file in deep inventory: " + rel)
            digest = hashlib.sha256()
            count = 0
            while block := stream.read(256 * 1024):
                count += len(block)
                if count > before.st_size:
                    raise StateError("File grew during deep inventory: " + rel)
                digest.update(block)
            after = os.fstat(stream.fileno())
        # A pathname which changed during a handle read cannot inherit the
        # bytes of the formerly opened file as proof of its current content.
        current = os.stat(path)
        # Windows path stat and descriptor stat report different ctime
        # semantics. Keep the full descriptor check and compare the common
        # identity and mtime against the actual pathname.
        matches_path = identity(after)[:-1] == identity(current)[:-1] if os.name == "nt" else identity(after) == identity(current)
        if count != before.st_size or identity(before) != identity(after) or not matches_path:
            raise StateError("File changed during deep inventory: " + rel)
        return rel, {"rel": rel, "size": before.st_size, "mtime_ns": before.st_mtime_ns,
                     "sha256": digest.hexdigest()}

    # A small bounded batch amortizes open/stat latency on the local volume.
    # No workers, file bytes or results survive into another observation.
    if len(paths) >= 128:
        with ThreadPoolExecutor(max_workers=4) as pool:
            return dict(pool.map(read, paths))
    return dict(map(read, paths))


def fingerprint_tree(
    root: str | Path,
    *,
    patterns: Iterable[str] = ("**/*",),
    deep: bool = True,
    _settlement_full: bool = False,
) -> dict[str, Any]:
    """Fingerprint every matching file under ``root``.

    ``deep`` hashes contents. Metadata is small enough to always deep-hash; bank
    output is hundreds of megabytes, so it defaults to size and mtime there and
    the choice is recorded in the result.
    """
    base = Path(root)
    policy = FingerprintPolicy(deep=deep, patterns=tuple(patterns))
    files: dict[str, dict[str, Any]] = {}
    if _settlement_full and (not deep or policy.patterns != ("**/*",)):
        raise StateError("Settlement requires an unfiltered deep fingerprint")
    exists = base.is_dir()
    if exists and _settlement_full:
        files = _deep_full_inventory(base)
    elif exists:
        seen: set[Path] = set()
        for pattern in policy.patterns:
            for path in base.glob(pattern):
                if not path.is_file() or path in seen:
                    continue
                seen.add(path)
                rel = path.relative_to(base).as_posix()
                stat = path.stat()
                record: dict[str, Any] = {
                    "rel": rel,
                    "size": stat.st_size,
                    "mtime_ns": stat.st_mtime_ns,
                }
                if deep:
                    record["sha256"] = sha256_file(path)
                files[rel] = record
    return {
        "root": base.as_posix(),
        "exists": base.is_dir(),
        "policy": policy.to_dict(),
        "count": len(files),
        "files": files,
        "taken_at": _utc_iso(),
    }


def diff_fingerprints(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """Compare two fingerprints taken under the same policy."""
    policy_before = (before.get("policy") or {}).get("deep")
    policy_after = (after.get("policy") or {}).get("deep")
    if policy_before != policy_after:
        raise StateError(
            "Refusing to diff fingerprints taken under different policies "
            "(deep={0} vs deep={1}): every file would look modified.".format(
                policy_before, policy_after
            )
        )
    old = before.get("files") or {}
    new = after.get("files") or {}
    deep = bool(policy_after)
    added = sorted(set(new) - set(old))
    removed = sorted(set(old) - set(new))
    modified: list[str] = []
    for rel in sorted(set(old) & set(new)):
        a, b = old[rel], new[rel]
        if deep:
            if a.get("sha256") != b.get("sha256"):
                modified.append(rel)
        elif a.get("size") != b.get("size") or a.get("mtime_ns") != b.get("mtime_ns"):
            modified.append(rel)
    return {
        "deep": deep,
        "added": added,
        "removed": removed,
        "modified": modified,
        "changed": sorted(added + removed + modified),
        "unchanged_count": len(set(old) & set(new)) - len(modified),
        "identical": not (added or removed or modified),
    }


# ---------------------------------------------------------------------------
# snapshots
# ---------------------------------------------------------------------------


def snapshot_metadata(
    metadata_dir: str | Path,
    destination: str | Path,
) -> dict[str, Any]:
    """Copy every file under a project's Metadata tree verbatim.

    The snapshot is deliberately rooted at ``Metadata`` and never includes the
    project's audio or bank output.  It does not assume that every Studio
    metadata artifact ends in ``.xml``: an unknown file must be preserved and
    hashed, not silently exempted from the safety proof.
    """
    source = Path(metadata_dir)
    target = Path(destination)
    if not source.is_dir():
        raise StateError("Metadata directory does not exist: " + str(source))
    if target.exists() and any(target.iterdir()):
        raise StateError(
            "Metadata snapshot destination is not empty; refusing to mix two "
            "snapshots: " + str(target)
        )
    target.mkdir(parents=True, exist_ok=True)
    copied = 0
    total_bytes = 0
    for path in source.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(source)
        out = target / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, out)
        copied += 1
        total_bytes += path.stat().st_size
    return {
        "source": source.as_posix(),
        "destination": target.as_posix(),
        "files": copied,
        "bytes": total_bytes,
        "taken_at": _utc_iso(),
    }


# ---------------------------------------------------------------------------
# out-of-scope detection
# ---------------------------------------------------------------------------


def guid_from_metadata_rel(rel: str) -> str | None:
    """Map ``Event/{guid}.xml`` to its GUID.

    One XML file holds one object's whole subgraph, so a changed file maps to
    exactly one declared-or-not decision.
    """
    match = _METADATA_GUID_RE.match(rel)
    if not match:
        return None
    return "{" + match.group("guid").lower() + "}"


def normalize_guid(value: str) -> str:
    text = str(value).strip()
    if not text.startswith("{"):
        text = "{" + text
    if not text.endswith("}"):
        text = text + "}"
    return text.lower()


def classify_metadata_changes(
    changed: Iterable[str],
    *,
    declared_guids: Iterable[str] = (),
    created_guids: Iterable[str] = (),
    expected_collateral: Iterable[str] = (),
) -> dict[str, Any]:
    """Split changed Metadata files into in-scope and unexpected.

    Anything left in ``unexpected`` is the finding: the plan changed something it
    never declared. Reporting that loudly is the point of the whole snapshot
    mechanism, because without a transaction it is the only way to know.

    ``expected_collateral`` is empty by default. Nothing is excused unless a
    caller names it for a specific operation, including the four project-wide
    files: those get their own ``project_wide`` bucket so a report can say what
    kind of change it was, but they still count as unexpected.
    """
    declared = {normalize_guid(item) for item in declared_guids if item}
    created = {normalize_guid(item) for item in created_guids if item}
    allowed = {str(item).replace(chr(92), "/") for item in expected_collateral}
    project_wide_names = {name.replace(chr(92), "/") for name in PROJECT_WIDE_METADATA_FILES}

    in_scope: list[str] = []
    collateral_hits: list[str] = []
    project_wide: list[str] = []
    unexpected: list[str] = []
    unmapped: list[str] = []

    for rel in changed:
        key = rel.replace(chr(92), "/")
        if key in allowed:
            collateral_hits.append(rel)
            continue
        if key in project_wide_names:
            # Named, so a report can say "a project-wide file changed" rather
            # than "something unmappable", but still a finding.
            project_wide.append(rel)
            unexpected.append(rel)
            continue
        guid = guid_from_metadata_rel(key)
        if guid is None:
            unmapped.append(rel)
            unexpected.append(rel)
            continue
        if guid in declared or guid in created:
            in_scope.append(rel)
        else:
            unexpected.append(rel)

    return {
        "in_scope": sorted(in_scope),
        "expected_collateral": sorted(collateral_hits),
        "project_wide": sorted(project_wide),
        "unexpected": sorted(unexpected),
        "unmapped": sorted(unmapped),
        "clean": not unexpected,
    }


# ---------------------------------------------------------------------------
# confirmation tokens
# ---------------------------------------------------------------------------


def canonical_plan_hash(plan: dict[str, Any]) -> str:
    """Hash of a plan's content, ignoring fields that validation rewrites.

    A token must survive re-validating the same plan and must not survive an edit
    to what the plan actually does.
    """
    reduced: dict[str, Any] = {
        key: value for key, value in plan.items() if key not in VOLATILE_PLAN_FIELDS
    }
    operations = []
    for op in plan.get("operations") or []:
        operations.append(
            {key: value for key, value in op.items() if key not in VOLATILE_OP_FIELDS}
        )
    reduced["operations"] = operations
    blob = json.dumps(reduced, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def scope_digest(declared_targets: Iterable[str]) -> str:
    items = sorted({str(item) for item in declared_targets})
    blob = json.dumps(items, ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


@dataclass(slots=True)
class ConfirmToken:
    token_id: str
    stage: str
    target: str
    project_key: str
    project_path: str
    plan_id: str
    plan_hash: str
    scope_digest: str = ""
    ack_no_transaction: bool = False
    ack_touches_disk: bool = False
    issued_at: float = 0.0
    expires_at: float = 0.0
    consumed_at: float | None = None
    nonce: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "token_id": self.token_id,
            "stage": self.stage,
            "target": self.target,
            "project_key": self.project_key,
            "project_path": self.project_path,
            "plan_id": self.plan_id,
            "plan_hash": self.plan_hash,
            "scope_digest": self.scope_digest,
            "ack_no_transaction": self.ack_no_transaction,
            "ack_touches_disk": self.ack_touches_disk,
            "issued_at": self.issued_at,
            "expires_at": self.expires_at,
            "consumed_at": self.consumed_at,
            "nonce": self.nonce,
        }

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "ConfirmToken":
        if type(value) is not dict:
            raise ValueError("Confirmation token must be a JSON object")
        # Corrupt state must not turn the string "false" into True or a NaN
        # expiry into a token for which every expiry comparison is false.
        def acknowledgement(name: str) -> bool:
            item = value.get(name, False)
            if type(item) is not bool:
                raise ValueError("Token acknowledgement must be a boolean: " + name)
            return item

        def timestamp(name: str) -> float:
            item = value.get(name, 0.0)
            if type(item) not in (int, float):
                raise ValueError("Token timestamp must be a finite number: " + name)
            try:
                number = float(item)
            except OverflowError as exc:
                raise ValueError("Token timestamp exceeds the numeric range: " + name) from exc
            if not math.isfinite(number):
                raise ValueError("Token timestamp must be a finite number: " + name)
            return number

        return cls(
            token_id=str(value.get("token_id") or ""),
            stage=str(value.get("stage") or ""),
            target=str(value.get("target") or ""),
            project_key=str(value.get("project_key") or ""),
            project_path=str(value.get("project_path") or ""),
            plan_id=str(value.get("plan_id") or ""),
            plan_hash=str(value.get("plan_hash") or ""),
            scope_digest=str(value.get("scope_digest") or ""),
            ack_no_transaction=acknowledgement("ack_no_transaction"),
            ack_touches_disk=acknowledgement("ack_touches_disk"),
            issued_at=timestamp("issued_at"),
            expires_at=timestamp("expires_at"),
            consumed_at=timestamp("consumed_at") if value.get("consumed_at") is not None else None,
            nonce=str(value.get("nonce") or ""),
        )


class TokenStore:
    """Mints and spends single-use confirmation tokens for one project."""

    def __init__(self, state: ProjectState) -> None:
        self._state = state

    def _path(self, token_id: str) -> Path:
        _require_safe_id(token_id, "token id")
        return self._state.tokens_dir / (token_id + ".json")

    def _claim_path(self, token_id: str) -> Path:
        _require_safe_id(token_id, "token id")
        return self._state.tokens_dir / (token_id + ".claim")

    def mint(
        self,
        *,
        stage: str,
        target: str,
        project_path: str,
        plan_id: str,
        plan: dict[str, Any],
        declared_targets: Iterable[str] = (),
        ack_no_transaction: bool = False,
        ack_touches_disk: bool = False,
        now: float | None = None,
    ) -> ConfirmToken:
        if stage not in TOKEN_TTL_SECONDS:
            raise StateError("Unknown confirmation stage: " + repr(stage))
        self._state.ensure()
        moment = time.time() if now is None else now
        token = ConfirmToken(
            token_id="tok_" + secrets.token_hex(8),
            stage=stage,
            target=target,
            project_key=self._state.project_key,
            project_path=project_path,
            plan_id=plan_id,
            plan_hash=canonical_plan_hash(plan),
            scope_digest=scope_digest(declared_targets),
            ack_no_transaction=ack_no_transaction,
            ack_touches_disk=ack_touches_disk,
            issued_at=moment,
            expires_at=moment + TOKEN_TTL_SECONDS[stage],
            nonce=secrets.token_hex(8),
        )
        _write_json(self._path(token.token_id), token.to_dict())
        return token

    def read(self, token_id: str) -> ConfirmToken:
        path = self._path(token_id)
        if not path.is_file():
            raise TokenInvalid("No such confirmation token: " + token_id)
        try:
            return ConfirmToken.from_dict(json.loads(read_json_text(path)))
        except ValueError as exc:
            raise TokenInvalid("Confirmation token is unreadable: " + token_id) from exc

    def spend(
        self,
        token_id: str,
        *,
        stage: str,
        plan: dict[str, Any],
        project_path: str,
        now: float | None = None,
    ) -> ConfirmToken:
        """Validate and consume a token, or raise saying precisely what is wrong.

        Every check answers a different mistake: wrong stage means a save token
        was offered for a build, a hash mismatch means the plan was edited after
        it was previewed, and a path mismatch means the token belongs to a
        different project than the one currently open.
        """
        moment = time.time() if now is None else now
        token = self.read(token_id)
        if token.stage != stage:
            raise TokenInvalid(
                "Confirmation token is for stage '{0}', not '{1}'.".format(token.stage, stage)
            )
        if token.project_key != self._state.project_key:
            raise ProjectMismatch(
                "Confirmation token belongs to project {0}, not {1}.".format(
                    token.project_key, self._state.project_key
                )
            )
        if _normalize_path(token.project_path) != _normalize_path(project_path):
            raise ProjectMismatch(
                "Confirmation token was minted against {0}, but {1} is open.".format(
                    token.project_path, project_path
                )
            )
        if token.consumed_at is not None:
            raise TokenConsumed(
                "Confirmation token was already spent at {0}.".format(token.consumed_at)
            )
        if moment >= token.expires_at:
            raise TokenExpired(
                "Confirmation token expired; preview again to mint a new one."
            )
        current = canonical_plan_hash(plan)
        if current != token.plan_hash:
            raise PlanChanged(
                "The plan changed after this token was minted. Preview again so the "
                "thing being applied is the thing that was reviewed."
            )
        # Atomic claim, so two concurrent callers cannot both spend one token.
        claim = self._claim_path(token_id)
        try:
            handle = os.open(str(claim), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError as exc:
            raise TokenConsumed("Confirmation token is already being spent.") from exc
        try:
            os.write(handle, str(moment).encode("ascii"))
        finally:
            os.close(handle)
        token.consumed_at = moment
        _write_json(self._path(token_id), token.to_dict())
        return token

    def sweep(self, *, older_than_seconds: int = 24 * 60 * 60, now: float | None = None) -> int:
        """Delete stale token files. Returns how many were removed."""
        moment = time.time() if now is None else now
        if not self._state.tokens_dir.is_dir():
            return 0
        removed = 0
        for path in self._state.tokens_dir.glob("tok_*.json"):
            try:
                data = json.loads(read_json_text(path))
                issued = float(data.get("issued_at") or 0.0)
            except OSError:
                # An unreadable token is not evidence of age. Keep its claim
                # too: a transient sharing failure must not erase replay state.
                continue
            except ValueError:
                issued = 0.0
            if moment - issued > older_than_seconds:
                try:
                    path.unlink()
                except OSError:
                    # Never remove replay evidence while the token survives.
                    continue
                removed += 1
                try:
                    path.with_suffix(".claim").unlink()
                except OSError:
                    pass
        return removed


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

_SAFE_ID_RE = re.compile(r"[A-Za-z0-9_.-]{1,64}")

#: An id made of nothing but dots. ``.`` and ``..`` are ordinary matches for the
#: character class above, so the class alone let a caller-supplied plan id become
#: a directory traversal: ``plan_dir("..")`` resolved to the project state root
#: rather than a directory under ``snapshots/``. No legitimate id is all dots.
_DOTS_ONLY_RE = re.compile(r"\.+")


def _require_safe_id(value: str, what: str) -> None:
    """Reject anything that must not become a path segment.

    ``fullmatch`` rather than ``match``: ``$`` also matches immediately before a
    trailing newline, so ``re.match`` accepted ``"plan\\n"`` as a directory name.
    """
    text = str(value or "")
    if not _SAFE_ID_RE.fullmatch(text) or _DOTS_ONLY_RE.fullmatch(text):
        raise StateError("Unsafe {0}: {1!r}".format(what, value))


def _normalize_path(value: str) -> str:
    return str(value or "").replace("\\", "/").casefold().rstrip("/")


def _utc_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    write_json_atomic(path, payload)


#: How long to keep re-trying a file operation Windows refused for sharing.
#: Long enough to outlast a reader's open handle or a virus scanner's pass,
#: short enough that a genuine permission problem still surfaces promptly.
_SHARING_RETRY_SECONDS = 5.0
_SHARING_RETRY_SLEEP = 0.005


def _retry_sharing_violation(operation: Callable[[], Any]) -> Any:
    """Run a file operation Windows can transiently refuse, and mean it.

    An ordinary ``open()`` on Windows denies delete-sharing, so ``os.replace``
    onto a file that anything else currently has open -- another thread reading
    a token, or the runner's virus scanner sampling the new temporary -- fails
    with ``ERROR_ACCESS_DENIED``, and a read that starts while a replace is
    mid-flight fails the same way. These may be transient sharing conflicts; genuine access denials can
    raise the same exception and must surface once the retry budget expires. POSIX has no such window, so a
    ``PermissionError`` there is real and is re-raised immediately rather than
    being slept on.
    """
    if os.name != "nt":
        return operation()
    deadline = time.monotonic() + _SHARING_RETRY_SECONDS
    while True:
        try:
            return operation()
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(_SHARING_RETRY_SLEEP)


@contextmanager
def _state_file_lock() -> Iterator[None]:
    """Serialize state-file reads against state-file replaces.

    Reads take the same lock as writes, not just writes against each other. On
    Windows an ordinary ``open()`` does not grant delete-sharing, so
    ``os.replace`` onto a file any reader currently holds open fails with
    ``ERROR_ACCESS_DENIED`` -- and under continuous read pressure it never
    finds a gap to succeed in. ``TokenStore.spend`` creates exactly that
    pressure when several callers race for one token: each reads the token and
    then rewrites it, so every spend could fail, the rightful winner included.
    A byte-range lock rather than only the thread lock, because a second MCP
    process shares this directory.
    """
    lock_path = fmod_root() / ".state-write.lock"
    with _STATE_JSON_THREAD_LOCK:
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        with lock_path.open("a+b") as lock_handle:
            lock_handle.seek(0, os.SEEK_END)
            if lock_handle.tell() == 0:
                lock_handle.write(b"\0")
                lock_handle.flush()
                os.fsync(lock_handle.fileno())
            lock_handle.seek(0)
            _lock_file_blocking(lock_handle)
            try:
                yield
            finally:
                _unlock_file(lock_handle)


def read_json_text(path: str | Path) -> str:
    """Read a state file that ``write_json_atomic`` may be replacing right now."""
    target = Path(path)
    with _state_file_lock():
        # Retried inside the lock too: the lock only covers readers that come
        # through here, and on a CI runner a virus scanner can hold the file.
        return _retry_sharing_violation(lambda: target.read_text(encoding="utf-8"))


def write_json_atomic(path: str | Path, payload: dict[str, Any]) -> None:
    """Atomically replace JSON without sharing a predictable temporary path."""
    target = Path(path)
    with _state_file_lock():
        target.parent.mkdir(parents=True, exist_ok=True)
        # Write then replace, so a crash cannot leave a half-written
        # descriptor or token that would later read as valid. The random
        # exclusive name prevents temporary-file aliasing too.
        temporary = target.with_name(target.name + "." + secrets.token_hex(8) + ".tmp")
        created = False
        try:
            with temporary.open("x", encoding="utf-8", newline="\n") as stream:
                created = True
                stream.write(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
                stream.flush()
                os.fsync(stream.fileno())
            _retry_sharing_violation(lambda: os.replace(temporary, target))
            created = False
        finally:
            if created:
                try:
                    temporary.unlink()
                except OSError:
                    pass
