"""Streaming RIFF/WAVE facts for import attribution, not Studio qualification.

Only uncompressed PCM/IEEE-float layouts are interpreted. Opaque chunks retain
hashes; samples are never decoded, resampled or written. RF64/RIFX/compressed and
unknown extensible subformats remain explicit unsupported inputs, not guesses.
AMB subtype headers are interpreted as declared FuMa layouts, not speaker feeds
or verified sample semantics. No extension rename or audio conversion is performed.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import struct
import uuid

from batchweaponiser.fmod.fmod_source_sync import AUDIO_SUFFIXES, _hash, _read_file, _recheck_tree, _root

MAX_CHUNKS = 4096
MAX_REPORT_BYTES = 4 * 1024**2
_SUBFORMATS = {
    "00000001-0000-0010-8000-00aa00389b71": "pcm",
    "00000003-0000-0010-8000-00aa00389b71": "ieee_float",
}
AMB_SUBFORMATS = {
    "00000001-0721-11d3-8644-c8c1ca000000": "pcm",
    "00000003-0721-11d3-8644-c8c1ca000000": "ieee_float",
}
# Format author's normative subtype definitions and channel table:
# https://rwdobson.com/bformat.html (ICMC 2000 Appendix A also requires mask 0).
# These are header declarations, not a claim that sample values obey FuMa.
_AMB_CHANNEL_ORDER = {
    1: "W", 2: "WY", 3: "WXY", 4: "WXYZ", 5: "WXYUV", 6: "WXYZUV",
    7: "WXYUVPQ", 8: "WXYZUVPQ", 9: "WXYZRSTUV", 11: "WXYZRSTUVPQ",
    16: "WXYZRSTUVKLMNOPQ",
}


class WaveFactsReader:
    """Feed bounded blocks; retain only small headers, chunk hashes and facts."""

    def __init__(self):
        self.size = 0
        self.digest = hashlib.sha256()
        self.buffer = bytearray()
        self.state = "riff"
        self.expected_size = None
        self.offset = 0
        self.remaining = 0
        self.row = None
        self.chunk_digest = None
        self.small = bytearray()
        self.chunks = []
        self.fmt = None
        self.fact = None
        self.data = None
        self.problems = []
        self.finished = False

    def feed(self, block: bytes) -> None:
        if self.finished:
            raise ValueError("audio facts reader was already finalized")
        if type(block) is not bytes:
            raise TypeError("audio facts require byte blocks")
        self.size += len(block)
        self.digest.update(block)
        if self.problems:
            return  # Still hash every byte after a parse failure.
        view = memoryview(block)
        index = 0
        try:
            while index < len(view):
                if self.state in {"riff", "chunk"}:
                    target = 12 if self.state == "riff" else 8
                    take = min(target - len(self.buffer), len(view) - index)
                    self.buffer.extend(view[index:index + take]); index += take
                    if len(self.buffer) < target:
                        continue
                    header = bytes(self.buffer); self.buffer.clear()
                    if self.state == "riff":
                        if header[:4] != b"RIFF" or header[8:] != b"WAVE":
                            raise ValueError("only little-endian RIFF/WAVE is currently interpreted (not RF64/RIFX)")
                        self.expected_size = struct.unpack_from("<I", header, 4)[0] + 8
                        self.offset = 12
                        if self.expected_size < self.offset:
                            raise ValueError("RIFF size is shorter than its form header")
                        self.state = "chunk"
                    else:
                        if len(self.chunks) >= MAX_CHUNKS:
                            raise ValueError("RIFF chunk-count budget exceeded")
                        name, size = struct.unpack("<4sI", header)
                        end = self.offset + 8 + size + (size & 1)
                        if end > self.expected_size:
                            raise ValueError("RIFF chunk extends past the declared container")
                        self.row = {"id_hex": name.hex(), "offset": self.offset,
                                    "size": size, "padding": size & 1}
                        self.offset += 8
                        self.remaining = size
                        self.chunk_digest = hashlib.sha256()
                        self.small.clear()
                        self.state = "payload"
                        if not size:
                            self._end_chunk()
                elif self.state == "payload":
                    take = min(self.remaining, len(view) - index)
                    piece = view[index:index + take]
                    self.chunk_digest.update(piece)
                    if self.row["id_hex"] in {b"fmt ".hex(), b"fact".hex()}:
                        # Unsupported extensions are hashed, never allocated in full.
                        self.small.extend(piece[:max(0, 40 - len(self.small))])
                    self.remaining -= take; index += take; self.offset += take
                    if not self.remaining:
                        self._end_chunk()
                else:  # WORD alignment byte is outside the chunk's data size.
                    self.row["padding_hex"] = bytes(view[index:index + 1]).hex()
                    index += 1; self.offset += 1
                    self.state = "chunk"
        except ValueError as exc:
            self.problems.append(str(exc))
            self.buffer.clear(); self.small.clear()

    def _end_chunk(self):
        self.row["sha256"] = self.chunk_digest.hexdigest()
        self.chunks.append(self.row)
        name = bytes.fromhex(self.row["id_hex"])
        if name == b"fmt ":
            if self.fmt is not None:
                raise ValueError("multiple fmt chunks are ambiguous")
            self.fmt = self._format(bytes(self.small), self.row["size"])
        elif name == b"data":
            if self.data is not None:
                raise ValueError("multiple data chunks are not qualified")
            self.data = deepcopy(self.row)
        elif name == b"fact":
            if self.fact is not None or self.row["size"] < 4:
                raise ValueError("fact chunk is duplicate or too short")
            self.fact = struct.unpack_from("<I", self.small)[0]
        self.state = "pad" if self.row["padding"] else "chunk"

    @staticmethod
    def _format(raw, size):
        if size < 16:
            raise ValueError("fmt chunk is shorter than WAVEFORMAT")
        tag, channels, rate, average, align, bits = struct.unpack_from("<HHIIHH", raw)
        subformat, mask, valid = None, None, bits
        if tag in (1, 3):
            if size not in (16, 18) or (size == 18 and struct.unpack_from("<H", raw, 16)[0] != 0):
                raise ValueError("unqualified PCM/float format extension")
            encoding = "pcm" if tag == 1 else "ieee_float"
        elif tag == 0xfffe:
            if size != 40 or struct.unpack_from("<H", raw, 16)[0] != 22:
                raise ValueError("unqualified WAVEFORMATEXTENSIBLE size")
            valid, mask = struct.unpack_from("<HI", raw, 18)
            subformat = str(uuid.UUID(bytes_le=raw[24:40]))
            encoding = _SUBFORMATS.get(subformat) or AMB_SUBFORMATS.get(subformat)
            if encoding is None:
                raise ValueError("unsupported extensible subformat: " + subformat)
        else:
            raise ValueError("unsupported compressed/unknown WAVE format tag: " + str(tag))
        if not channels or not rate or bits not in (8, 16, 24, 32, 64):
            raise ValueError("invalid or unqualified channel/rate/container width")
        if not 1 <= valid <= bits or (encoding == "ieee_float" and (bits not in (32, 64) or valid != bits)):
            raise ValueError("invalid valid-bits/float container layout")
        if align != channels * (bits // 8) or average != rate * align:
            raise ValueError("block alignment or average byte rate contradicts PCM/float layout")
        result = {"format_tag": tag, "encoding": encoding, "channels": channels,
                "sample_rate_hz": rate, "container_bits": bits, "valid_bits": valid,
                "block_align": align, "average_bytes_per_second": average,
                "channel_mask": mask, "subformat_guid": subformat}
        if subformat in AMB_SUBFORMATS:
            if mask != 0 or channels not in _AMB_CHANNEL_ORDER:
                raise ValueError("AMB needs a zero speaker mask and a defined FuMa channel count")
            if (encoding == "ieee_float" and bits != 32) or (encoding == "pcm" and bits not in (8, 16, 24, 32)):
                raise ValueError("unqualified AMB sample width; float requires 32 bits")
            result["declared_ambisonic_layout"] = {
                "format": "AMB", "normalization": "FuMa",
                "channel_order": list(_AMB_CHANNEL_ORDER[channels]),
                "evidence": "header_declaration_only"}
        return result

    def finish(self) -> dict:
        if self.finished:
            raise ValueError("audio facts reader was already finalized")
        self.finished = True
        if not self.problems:
            if self.expected_size != self.size or self.state != "chunk" or self.buffer:
                self.problems.append("truncated RIFF/chunk/padding or trailing bytes outside the container")
            if self.fmt is None or self.data is None:
                self.problems.append("exactly one fmt and data chunk is required")
        facts = None
        if not self.problems:
            size, align = self.data["size"], self.fmt["block_align"]
            if not size or size % align:
                self.problems.append("data is empty or contains an incomplete sample frame")
            elif self.fact is not None and self.fact != size // align:
                self.problems.append("fact sample length contradicts the data frame count")
            else:
                frames = size // align
                facts = {**self.fmt, "frames": frames, "data_bytes": size,
                         "data_sha256": self.data["sha256"],
                         "duration": {"numerator": frames, "denominator": self.fmt["sample_rate_hz"]}}
        result = {"schema": 1, "size": self.size, "sha256": self.digest.hexdigest(),
                  "complete": not self.problems, "problems": list(self.problems),
                  "facts": facts, "chunks": deepcopy(self.chunks),
                  "samples_decoded": False, "channel_semantics_verified": False,
                  "studio_import_verified": False, "import_attribution_verified": False,
                  "executable": False}
        result["audio_facts_sha256"] = _hash(result) if not self.problems else None
        return result


def inspect_sync_audio_facts(preview: dict) -> dict:
    """Read all manifested WAV/AMB in both trees, with original identity/hash CAS."""
    from batchweaponiser.fmod.fmod_audio_consumers import ConsumerInspectionError

    rows, problems, report_bytes = [], [], 0
    budget = {"bytes": preview["scan_limits"]["max_bytes"]}
    try:
        for side in ("source", "destination"):
            tree = preview[side]
            root = _root(tree["root"])
            _recheck_tree(tree)
            for path, expected in sorted(tree["files"].items()):
                if Path(path).suffix.lower() not in AUDIO_SUFFIXES:
                    continue
                reader = WaveFactsReader()
                observed = _read_file(root / path, budget, observe=reader.feed)
                profile = reader.finish()
                row = {"side": side, "path": path, "observation": observed, "profile": profile}
                rows.append(row)
                if observed != expected or profile["size"] != observed["size"] or profile["sha256"] != observed["sha256"]:
                    raise ValueError("audio changed since the sync manifest: " + side + ":" + path)
                if not profile["complete"]:
                    problems.append({"side": side, "path": path, "problems": profile["problems"]})
                # JSON's ASCII encoding is also the canonical hash encoding.
                report_bytes += len(json.dumps(row, ensure_ascii=True).encode("ascii"))
                if report_bytes > MAX_REPORT_BYTES:
                    raise ValueError("audio facts report budget exceeded; no partial evidence is usable")
            _recheck_tree(tree)
        if problems:
            raise ValueError("one or more audio containers could not be fully interpreted")
    except Exception as exc:
        raise ConsumerInspectionError(str(exc), {"audio_files": rows, "problems": problems,
            "complete": False, "audio_facts_sha256": None, "executable": False,
            "import_attribution_verified": False}) from exc
    result = {"schema": 1, "preview_sha256": preview["preview_sha256"], "files": rows,
              "complete": True, "problems": [], "samples_decoded": False,
              "studio_import_verified": False, "import_attribution_verified": False, "executable": False}
    result["audio_facts_sha256"] = _hash(result)
    return result
