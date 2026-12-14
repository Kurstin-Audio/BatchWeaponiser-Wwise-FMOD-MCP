"""Official EMBEDDED-block check and regenerate for the FMOD Studio bridge.

The running source remains the checked-in sibling ``*.js`` files plus the
``// BEGIN EMBEDDED`` / ``// END EMBEDDED`` copies inside ``mcp_bridge.js``.
This module never dynamically loads those scripts at runtime, never updates
pin or source-identity maps, and never rewrites ``BEGIN FIXED`` regions.

Each embed slot keeps its own body style. The same filename may appear in
more than one complete pair (``json_report_store.js`` is legally embedded
twice, once indented and once flush). A repeated filename is not treated as
a single unique slot.

Styles preserved per slot:

* ``indent-all`` — every source line, including blank ones, is prefixed with
  the marker indent.
* ``indent-nonempty`` — only non-empty source lines are prefixed; blank
  lines stay empty.
* ``flush`` — the body is an exact copy of the sibling file bytes (decoded
  as UTF-8, no newline translation).
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

EMBED_LINE = re.compile(r"^([ \t]*)// (BEGIN|END) EMBEDDED (.+)$")
LEGAL_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*\.js$")

# Structural check only. These regions are not generated in this phase
# because they do not have a byte-identical sibling-file mapping.
KNOWN_FIXED_PAIRS: tuple[tuple[str, str], ...] = (
    (
        "/* BEGIN FIXED EVENT GRAPH READ: also extracted by the Python fallback. */",
        "/* END FIXED EVENT GRAPH READ */",
    ),
    (
        "/* BEGIN FIXED EVENT REFERENCE CENSUS */",
        "/* END FIXED EVENT REFERENCE CENSUS */",
    ),
    (
        "/* BEGIN FIXED EVENT REFERENCE RUNTIME */",
        "/* END FIXED EVENT REFERENCE RUNTIME */",
    ),
    (
        "/* BEGIN FIXED FADE CURVE WRITE */",
        "/* END FIXED FADE CURVE WRITE */",
    ),
)

STYLES = ("indent-all", "indent-nonempty", "flush")

PACKAGE_DIR = Path(__file__).resolve().parent
DEFAULT_BRIDGE = PACKAGE_DIR / "fmod_bridge" / "mcp_bridge.js"
DEFAULT_SOURCE_DIR = DEFAULT_BRIDGE.parent


class EmbedSyncError(ValueError):
    """Refused embedded-bridge sync or check."""


@dataclass
class EmbedSlot:
    name: str
    begin_line: int
    end_line: int
    indent: str
    begin_marker: str
    end_marker: str
    body: str
    style: str | None = None
    source_path: Path | None = None


@dataclass
class ParseResult:
    slots: list[EmbedSlot] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def read_text_bytes(path: Path) -> str:
    """UTF-8 decode of raw file bytes. Does not translate newlines."""
    return path.read_bytes().decode("utf-8")


def apply_style(source: str, style: str, indent: str) -> str:
    if style == "flush":
        return source
    if style == "indent-all":
        return _prefix_all(source, indent)
    if style == "indent-nonempty":
        return _prefix_nonempty(source, indent)
    raise EmbedSyncError("unknown body style: " + style)


def _prefix_all(source: str, indent: str) -> str:
    if source == "":
        return ""
    out: list[str] = []
    start = 0
    i = 0
    while i < len(source):
        if source[i] == "\n":
            out.append(indent + source[start:i] + "\n")
            i += 1
            start = i
        else:
            i += 1
    if start < len(source):
        out.append(indent + source[start:])
    return "".join(out)


def _prefix_nonempty(source: str, indent: str) -> str:
    ended = source.endswith("\n")
    parts = source.split("\n")
    if ended:
        parts = parts[:-1]
    return "\n".join((indent + line) if line else line for line in parts) + ("\n" if ended else "")


def detect_style(body: str, source: str, indent: str) -> str | None:
    for style in STYLES:
        if body == apply_style(source, style, indent):
            return style
    return None


def infer_style(body: str, indent: str) -> str:
    """Infer a slot style from the body alone when the sibling source has drifted."""
    ended = body.endswith("\n")
    lines = body.split("\n")
    if ended:
        lines = lines[:-1]
    if indent and lines and all(line.startswith(indent) for line in lines):
        return "indent-all"
    if indent and lines and all((line.startswith(indent) or line == "") for line in lines):
        return "indent-nonempty"
    return "flush"


def _name_error(name: str) -> str | None:
    if name != name.strip() or name != name.strip("\t"):
        return "malformed embedded script name " + repr(name)
    if not LEGAL_NAME.fullmatch(name):
        return "illegal embedded script path " + repr(name)
    return None


def parse_embedded(text: str, *, require_all_known_fixed: bool = False) -> ParseResult:
    result = ParseResult()
    lines = text.split("\n")
    if text.endswith("\n"):
        lines = lines[:-1]
    open_begin: tuple[int, str, str, str] | None = None  # index, indent, name, marker
    for index, line in enumerate(lines):
        match = EMBED_LINE.match(line)
        if match is None:
            continue
        indent, kind, name = match.group(1), match.group(2), match.group(3)
        err = _name_error(name)
        if err:
            result.errors.append("line %s: %s" % (index + 1, err))
            open_begin = None if kind == "END" else open_begin
            continue
        if kind == "BEGIN":
            if open_begin is not None:
                result.errors.append(
                    "line %s: nested or overlapping BEGIN EMBEDDED %s while %s is still open"
                    % (index + 1, name, open_begin[2])
                )
            open_begin = (index, indent, name, line)
            continue
        if open_begin is None:
            result.errors.append("line %s: END EMBEDDED %s without a matching BEGIN" % (index + 1, name))
            continue
        begin_index, begin_indent, begin_name, begin_marker = open_begin
        open_begin = None
        if begin_name != name:
            result.errors.append(
                "line %s: END EMBEDDED %s does not match BEGIN EMBEDDED %s on line %s"
                % (index + 1, name, begin_name, begin_index + 1)
            )
            continue
        if begin_indent != indent:
            result.errors.append(
                "line %s: END indent does not match BEGIN indent for %s" % (index + 1, name)
            )
            continue
        body_lines = lines[begin_index + 1 : index]
        body = ("\n".join(body_lines) + "\n") if body_lines else ""
        result.slots.append(
            EmbedSlot(
                name=name,
                begin_line=begin_index + 1,
                end_line=index + 1,
                indent=indent,
                begin_marker=begin_marker,
                end_marker=line,
                body=body,
            )
        )
    if open_begin is not None:
        result.errors.append(
            "line %s: missing END EMBEDDED %s" % (open_begin[0] + 1, open_begin[2])
        )
    result.errors.extend(_unknown_marker_errors(lines))
    result.errors.extend(_fixed_pair_errors(text, require_all_known=require_all_known_fixed))
    return result


def _unknown_marker_errors(lines: list[str]) -> list[str]:
    errors: list[str] = []
    known_fixed_flat = {item for pair in KNOWN_FIXED_PAIRS for item in pair}
    for index, line in enumerate(lines):
        stripped = line.strip()
        if EMBED_LINE.match(line):
            continue
        if stripped in known_fixed_flat:
            continue
        # Protocol framing constants are not source-embed markers.
        if "<<<FMCP1:BEGIN:" in line or "<<<FMCP1:END:" in line:
            continue
        if re.search(r"//\s*BEGIN\s+EMBED", line, re.I) or re.search(r"//\s*END\s+EMBED", line, re.I):
            errors.append("line %s: unknown or malformed EMBEDDED marker" % (index + 1))
            continue
        if stripped.startswith(("/* BEGIN FIXED", "/* END FIXED", "// BEGIN FIXED", "// END FIXED")):
            errors.append("line %s: unknown FIXED marker" % (index + 1))
    return errors


def _fixed_pair_errors(text: str, *, require_all_known: bool = False) -> list[str]:
    errors: list[str] = []
    spans: list[tuple[int, int, str]] = []
    for begin, end in KNOWN_FIXED_PAIRS:
        begin_count = text.count(begin)
        end_count = text.count(end)
        present = begin_count or end_count
        if not present and not require_all_known:
            continue
        if begin_count != 1:
            errors.append("FIXED marker %s occurs %s time(s), expected once" % (begin, begin_count))
        if end_count != 1:
            errors.append("FIXED marker %s occurs %s time(s), expected once" % (end, end_count))
        if begin_count == 1 and end_count == 1:
            start = text.index(begin)
            stop = text.index(end)
            if stop < start:
                errors.append("FIXED marker pair is reversed: %s" % begin)
            else:
                spans.append((start, stop + len(end), begin))
    spans.sort()
    for prev, cur in zip(spans, spans[1:]):
        if cur[0] < prev[1]:
            errors.append("overlapping FIXED regions: %s and %s" % (prev[2], cur[2]))
    return errors


def _resolve_source(source_dir: Path, name: str) -> Path:
    if _name_error(name):
        raise EmbedSyncError(_name_error(name) or "")
    path = (source_dir / name).resolve()
    try:
        path.relative_to(source_dir.resolve())
    except ValueError:
        raise EmbedSyncError("illegal embedded script path " + repr(name)) from None
    return path


def bind_sources(slots: Iterable[EmbedSlot], source_dir: Path, errors: list[str]) -> dict[str, str]:
    """Read each referenced sibling once. Duplicate names share one source file."""
    sources: dict[str, str] = {}
    for slot in slots:
        path = _resolve_source(source_dir, slot.name)
        slot.source_path = path
        if slot.name in sources:
            continue
        if not path.is_file():
            errors.append("missing embedded script %s" % slot.name)
            continue
        try:
            sources[slot.name] = read_text_bytes(path)
        except UnicodeDecodeError as exc:
            errors.append("embedded script %s is not valid UTF-8: %s" % (slot.name, exc))
    return sources


def _is_official_bridge(bridge_path: Path) -> bool:
    try:
        return bridge_path.resolve() == DEFAULT_BRIDGE.resolve()
    except OSError:
        return False


def check_bridge(bridge_path: Path, source_dir: Path | None = None) -> list[EmbedSlot]:
    source_dir = (source_dir or bridge_path.parent)
    text = read_text_bytes(bridge_path)
    parsed = parse_embedded(text, require_all_known_fixed=_is_official_bridge(bridge_path))
    errors = list(parsed.errors)
    sources = bind_sources(parsed.slots, source_dir, errors)
    for slot in parsed.slots:
        source = sources.get(slot.name)
        if source is None:
            continue
        slot.style = detect_style(slot.body, source, slot.indent)
        if slot.style is None:
            errors.append(
                "line %s: embedded %s does not match sibling source under any preserved style"
                % (slot.begin_line, slot.name)
            )
    if errors:
        raise EmbedSyncError("embedded bridge check failed:\n- " + "\n- ".join(errors))
    return parsed.slots


def render_bridge(text: str, source_dir: Path, *, allow_source_update: bool, require_all_known_fixed: bool = False) -> str:
    parsed = parse_embedded(text, require_all_known_fixed=require_all_known_fixed)
    errors = list(parsed.errors)
    sources = bind_sources(parsed.slots, source_dir, errors)
    replacements: list[tuple[EmbedSlot, str]] = []
    for slot in parsed.slots:
        source = sources.get(slot.name)
        if source is None:
            continue
        style = detect_style(slot.body, source, slot.indent)
        if style is None:
            if not allow_source_update:
                errors.append(
                    "line %s: embedded %s does not match sibling source under any preserved style"
                    % (slot.begin_line, slot.name)
                )
                continue
            style = infer_style(slot.body, slot.indent)
        slot.style = style
        replacements.append((slot, apply_style(source, style, slot.indent)))
    if errors:
        raise EmbedSyncError("embedded bridge render refused:\n- " + "\n- ".join(errors))
    return _replace_bodies(text, replacements)


def _replace_bodies(text: str, replacements: list[tuple[EmbedSlot, str]]) -> str:
    # Rebuild from line-oriented parse so unchanged regions stay byte-identical.
    lines = text.split("\n")
    ended = text.endswith("\n")
    if ended:
        lines = lines[:-1]
    # Map begin_line (1-based) to new body. Process from the end.
    by_begin = {slot.begin_line: (slot, body) for slot, body in replacements}
    for begin_line in sorted(by_begin, reverse=True):
        slot, body = by_begin[begin_line]
        start = slot.begin_line  # 1-based BEGIN line; body starts at start
        # keep BEGIN and END marker lines; replace (start, end-1)
        body_lines = body.split("\n")
        if body.endswith("\n"):
            body_lines = body_lines[:-1]
        elif body == "":
            body_lines = []
        # If body has no trailing newline but we are between two marker lines,
        # the original format always uses a newline after the last body line
        # because markers sit on their own lines. apply_style of sibling files
        # that end with \n already includes that trailing newline.
        lines[start:slot.end_line - 1] = body_lines
    out = "\n".join(lines)
    if ended:
        out += "\n"
    return out


def write_bridge(bridge_path: Path, source_dir: Path | None = None) -> bool:
    """Render, re-check the rendered text, then atomically replace.

    Returns True if the file was written, False if bytes were already identical
    (no write is performed in that case).
    """
    source_dir = source_dir or bridge_path.parent
    original = bridge_path.read_bytes()
    text = original.decode("utf-8")
    official = _is_official_bridge(bridge_path)
    rendered = render_bridge(text, source_dir, allow_source_update=True, require_all_known_fixed=official)
    # Re-check the rendered text against the same sources without writing.
    _check_text(rendered, source_dir, require_all_known_fixed=official)
    data = rendered.encode("utf-8")
    if data == original:
        return False
    _atomic_write(bridge_path, data)
    # Confirm the on-disk result still checks clean and matches the render.
    if bridge_path.read_bytes() != data:
        raise EmbedSyncError("atomic write did not persist the verified render")
    check_bridge(bridge_path, source_dir)
    return True


def _check_text(text: str, source_dir: Path, *, require_all_known_fixed: bool = False) -> list[EmbedSlot]:
    parsed = parse_embedded(text, require_all_known_fixed=require_all_known_fixed)
    errors = list(parsed.errors)
    sources = bind_sources(parsed.slots, source_dir, errors)
    for slot in parsed.slots:
        source = sources.get(slot.name)
        if source is None:
            continue
        slot.style = detect_style(slot.body, source, slot.indent)
        if slot.style is None:
            errors.append(
                "line %s: embedded %s does not match sibling source under any preserved style"
                % (slot.begin_line, slot.name)
            )
    if errors:
        raise EmbedSyncError("embedded bridge check failed:\n- " + "\n- ".join(errors))
    return parsed.slots


def _atomic_write(path: Path, data: bytes) -> None:
    directory = path.parent
    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(directory))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="read-only; never writes; fails if a slot drifted")
    mode.add_argument("--write", action="store_true", help="verify all slots, then atomically rewrite EMBEDDED bodies only")
    parser.add_argument("--bridge", type=Path, default=DEFAULT_BRIDGE, help="Path to mcp_bridge.js")
    parser.add_argument("--source-dir", type=Path, default=None, help="Directory of sibling embedded scripts")
    args = parser.parse_args(argv)
    bridge = args.bridge
    source_dir = args.source_dir or bridge.parent
    try:
        if args.check:
            slots = check_bridge(bridge, source_dir)
            names = {}
            for slot in slots:
                names.setdefault(slot.name, 0)
                names[slot.name] += 1
            print(
                "OK %s embedded slot(s) in %s"
                % (len(slots), bridge)
            )
            return 0
        changed = write_bridge(bridge, source_dir)
        print("wrote " + str(bridge) if changed else "unchanged " + str(bridge))
        return 0
    except EmbedSyncError as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
