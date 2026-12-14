"""Lossless run-length storage of *completed* private diagnostic observations.

Never read by an authority check. Every check still obtains its own live data.
Adjacent equal rows use run lengths; nearby equal complete texts may also share
immutable strings. Every logical row remains available, in order, as a fresh
independent JSON value. This is not
a bounded history, sampling, a file/permission cache, or a public wire schema.
"""
from collections.abc import Sequence
import json
import operator


class PermissionAudit(Sequence):
    def __init__(self):
        self._runs = []
        self._length = 0

    @property
    def run_count(self):
        return len(self._runs)

    def append(self, row):
        # Preserve field order, all bytes and every failure field. Do not
        # canonicalize unequal diagnostics into one observation.
        text = json.dumps(row, ensure_ascii=True, separators=(',', ':'), allow_nan=False)
        if self._runs and self._runs[-1][0] == text:
            previous, count = self._runs[-1]
            self._runs[-1] = (previous, count + 1)
        else:
            # Storage only AFTER this check produced its own complete JSON.
            # Probe at most three earlier runs; do not hash the whole payload,
            # add mutable indexes, prune history or reuse an observation/result.
            # A miss/collision changes compression only, never any logical row.
            for previous in reversed(self._runs[-4:-1]):
                if (type(previous) is tuple and len(previous) == 2
                        and type(previous[0]) is str and previous[0] == text):
                    text = previous[0]
                    break
            self._runs.append((text, 1))
        self._length += 1

    def __len__(self):
        return self._length

    def __iter__(self):
        for text, count in self._runs:
            for _ in range(count):
                yield json.loads(text)

    def __getitem__(self, index):
        if isinstance(index, slice):
            return [self[n] for n in range(*index.indices(self._length))]
        index = operator.index(index)
        if index < 0:
            index += self._length
        if index < 0 or index >= self._length:
            raise IndexError('Permission observation index out of range')
        for text, count in self._runs:
            if index < count:
                return json.loads(text)
            index -= count
        raise IndexError('Permission observation index out of range')
