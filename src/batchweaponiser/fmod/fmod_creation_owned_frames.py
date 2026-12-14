"""Private same-process, source-owned literal DATA frames; no authority.

Only append(plain_value) and item(integer) exist. There is NO serialized import,
disk adoption, recovery, RPC wire decoder or code execution. Marshal reads only
this instance's own validated, immutable, fully hash-checked encoder output.
Python version/process/thread and original root custody cannot change.
"""
from hashlib import sha256
import io
import marshal
import math
import os
import sys
import threading
import zlib

MAX_BYTES = 64 * 1024 * 1024
MAX_WORK = 2000000
MAX_DEPTH = 64
FRAME_OVERHEAD = 512
_BUILTINS = ((marshal, 'dumps', marshal.dumps), (marshal, 'load', marshal.load),
             (zlib, 'compress', zlib.compress), (zlib, 'decompressobj', zlib.decompressobj))


def _literal(value, limit):
    work = 0
    total = 0
    active = set()

    def visit(item, depth):
        nonlocal work, total
        work += 1
        if work > MAX_WORK or depth > MAX_DEPTH:
            raise ValueError('Original complete literal work/depth budget exceeded')
        kind = type(item)
        total += 8
        if item is None or kind is bool:
            pass
        elif kind is int:
            total += (abs(item).bit_length()+7)//8
        elif kind is float:
            if not math.isfinite(item):
                raise ValueError('Finite complete literal required')
        elif kind is bytes:
            total += len(item)
        elif kind is str:
            if len(item) > limit:
                raise ValueError('Complete literal content exceeds byte budget')
            if item.isascii():
                total += len(item)
            else:
                for character in item:
                    ordinal = ord(character)
                    total += 1 if ordinal <= 127 else 2 if ordinal <= 2047 else 3 if ordinal <= 65535 else 4
                    if total > limit:
                        raise ValueError('Complete literal content exceeds byte budget')
        elif kind is dict or kind is list or kind is tuple:
            if id(item) in active:
                raise ValueError('Cyclic literal refused')
            active.add(id(item))
            try:
                if kind is dict:
                    if any(type(key) is not str for key in item):
                        raise ValueError('Exact string literal keys required')
                    for key, child in item.items():
                        visit(key, depth+1)
                        visit(child, depth+1)
                else:
                    for child in item:
                        visit(child, depth+1)
            finally:
                active.remove(id(item))
        else:
            raise ValueError('Unknown/custom literal refused without hooks')
        if total > limit:
            raise ValueError('Complete literal content exceeds byte budget')

    visit(value, 0)


class OwnedFrames:
    def __init__(self, limit=MAX_BYTES):
        if type(limit) is not int or not FRAME_OVERHEAD < limit <= MAX_BYTES:
            raise ValueError('Original non-increased data budget required')
        self.limit = limit
        self._root = ()
        self._pin = self._root
        self._owner = (os.getpid(), threading.current_thread(), sys.version_info[:2], limit)
        self._origin_owner = self._owner
        self.used = 0
        self.failed = False
        self.failure = None

    def __bool__(self):
        raise TypeError('Literal frames are not authority')

    def _check(self):
        if self.failed:
            raise ValueError('Failed literal producer cannot resume')
        owner = self._owner
        if (type(owner) is not tuple or owner is not self._origin_owner or len(owner) != 4
                or type(owner[0]) is not int or owner[0] != os.getpid()
                or owner[1] is not threading.current_thread() or type(owner[2]) is not tuple
                or len(owner[2]) != 2 or any(type(part) is not int for part in owner[2])
                or owner[2] != sys.version_info[:2] or type(owner[3]) is not int
                or self._root is not self._pin or type(self._root) is not tuple
                or type(self.limit) is not int or self.limit != owner[3] or not FRAME_OVERHEAD < self.limit <= MAX_BYTES
                or len(self._root) > self.limit//FRAME_OVERHEAD or type(self.used) is not int):
            raise ValueError('Original same-process literal root custody changed')
        used = 0
        for row in self._root:
            if type(row) is not tuple or len(row) != 4 or type(row[2]) is not bytes:
                raise ValueError('Original immutable owned frame required')
            used += len(row[2])+FRAME_OVERHEAD
        if used != self.used or not 0 <= used <= self.limit:
            raise ValueError('Complete owned frame byte inventory changed')
        for module, name, entry in _BUILTINS:
            if getattr(module, name) is not entry:
                raise ValueError('Original literal encoder/decoder entry changed')

    def _fail(self, error, phase, value, raw):
        self.failed = True
        self.failure = dict(error=error, phase=phase, original_value=value, raw=raw,
                            authoring_authorized=False, native_qualified=False, recovery_qualified=False)

    def append(self, value):
        phase = 'validate'
        raw = None
        try:
            self._check()
            _literal(value, self.limit)
            phase = 'encode'
            raw = marshal.dumps(value, 4)
            if len(raw) > self.limit:
                raise ValueError('Full literal frame exceeds original receive budget')
            phase = 'compress'
            packed = zlib.compress(raw, 1)
            cost = len(packed)+FRAME_OVERHEAD
            if self.used+cost > self.limit:
                raise ValueError('Full retained literal frames exceed original budget')
            self._check()
            row = (len(raw), sha256(raw).digest(), packed, sha256(packed).digest())
            phase = 'publish_data'
            self._root = self._root+(row,)
            self._pin = self._root
            self.used += cost
            return len(self._root)-1
        except BaseException as error:
            self._fail(error, phase, value, raw)
            raise

    def item(self, index):
        raw = None
        phase = 'read_custody'
        try:
            self._check()
            if type(index) is not int or not 0 <= index < len(self._root):
                raise ValueError('Exact existing frame index required')
            root = self._root
            size, digest, packed, stored_digest = root[index]
            if (type(size) is not int or not 0 < size <= self.limit or type(packed) is not bytes
                    or type(digest) is not bytes or len(digest) != 32
                    or type(stored_digest) is not bytes or len(stored_digest) != 32
                    or sha256(packed).digest() != stored_digest):
                raise ValueError('Complete owned frame header/body differs')
            phase = 'decompress'
            stream = zlib.decompressobj()
            raw = stream.decompress(packed, size+1)
            if (len(raw) != size or not stream.eof or stream.unused_data or stream.unconsumed_tail
                    or sha256(raw).digest() != digest):
                raise ValueError('Complete original frame bytes differ')
            self._check()
            phase = 'restore_own_data'
            # No external bytes can be supplied here through the public API.
            # Framing also rejects ignored trailing bytes; never use loads.
            with io.BytesIO(raw) as source:
                result = marshal.load(source)
                if source.tell() != size:
                    raise ValueError('Owned literal frame has an unconsumed tail')
            phase = 'validate_restored_data'
            _literal(result, self.limit)
            self._check()
            if self._root is not root:
                raise ValueError('Original frame root changed during restore')
            return result
        except BaseException as error:
            self._fail(error, phase, None, raw)
            raise
