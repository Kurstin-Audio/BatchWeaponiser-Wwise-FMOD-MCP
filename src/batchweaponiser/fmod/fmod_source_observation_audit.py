"""Lossless private diagnostics, never source/Token/authoring authority.

The complete JSON is retained in bounded, independently verifiable compressed
rows. No source bytes, permission result or open resource is cached here.
"""
import base64
import hashlib
import json
import math
import zlib

MAX_ROW_BYTES=64*1024*1024


class SourceObservationAudit:
    __slots__=('_runs','_length')

    def __init__(self):self._runs=[];self._length=0

    def __len__(self):return self._length

    def _plain(self,value):
        kind=type(value)
        if value is None or kind in (str,int,bool):return
        if kind is float and math.isfinite(value):return
        if kind in (list,tuple):
            for item in value:self._plain(item)
            return
        if kind is dict:
            for key,item in value.items():
                if type(key) is not str:raise ValueError('Exact string diagnostic keys required')
                self._plain(item)
            return
        raise ValueError('Only complete plain finite JSON diagnostics supported')

    def append(self,value):
        self._plain(value)
        raw=json.dumps(value,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode('utf-8')
        if len(raw)>MAX_ROW_BYTES:raise ValueError('Source diagnostic exceeds existing 64 MiB row budget')
        row=(zlib.compress(raw),len(raw),hashlib.sha256(raw).hexdigest(),1)
        if self._runs and self._runs[-1][:3]==row[:3]:
            prior=self._runs[-1];self._runs[-1]=prior[:3]+(prior[3]+1,)
        else:self._runs.append(row)
        self._length+=1

    def _decode(self,row):
        if (type(row) is not tuple or len(row)!=4 or type(row[0]) is not bytes
                or type(row[1]) is not int or not 0<=row[1]<=MAX_ROW_BYTES
                or type(row[2]) is not str or len(row[2])!=64
                or type(row[3]) is not int or row[3]<1):
            raise ValueError('Original complete diagnostic row required')
        stream=zlib.decompressobj()
        raw=stream.decompress(row[0],row[1]+1)
        if (len(raw)!=row[1] or not stream.eof or stream.unused_data or stream.unconsumed_tail
                or hashlib.sha256(raw).hexdigest()!=row[2]):
            raise ValueError('Complete source diagnostic size/checksum/stream mismatch')
        value=json.loads(raw.decode('utf-8'));self._plain(value)
        return value

    def __iter__(self):
        for row in self._runs:
            value=self._decode(row)
            for _ in range(row[3]):
                # Each occurrence is independent mutable data, not permission.
                yield json.loads(json.dumps(value,ensure_ascii=False,allow_nan=False))

    def __getitem__(self,index):
        if type(index) is not int:raise TypeError('Exact diagnostic index required')
        if index<0:index+=len(self)
        if not 0<=index<len(self):raise IndexError(index)
        for row in self._runs:
            if index<row[3]:return self._decode(row)
            index-=row[3]
        raise ValueError('Incomplete diagnostic run history')

    def encoded(self):
        runs=[];count=0
        for row in self._runs:
            self._decode(row)  # Reject corruption before publishing success.
            runs.append(dict(zlib_base64=base64.b64encode(row[0]).decode('ascii'),
                json_bytes=row[1],json_sha256=row[2],repeat=row[3]))
            count+=row[3]
        if count!=self._length:raise ValueError('Incomplete diagnostic history')
        return dict(encoding='zlib-json-runs-v1',logical_rows=count,runs=runs)
