"""Private fixed two-read transport. Callbacks come from reviewed Python code,
never MCP/model input. Full original typed receipts and diagnostics survive.
"""
from copy import deepcopy
import hashlib
import math
import secrets

from batchweaponiser.fmod.fmod_core import FmodReply, FmodEvalError


def inspect_fixed_physical_read(adapter, *, ref, bound, source_reader, script_builder,
        normalizer, hash_key, complete_flags):
    from batchweaponiser.fmod.fmod_instance_limit_census import _identity
    before=_identity(adapter.check_connection())
    source=source_reader();source_hash=hashlib.sha256(source).hexdigest()
    payload=None;transport=[];connections=[before];receipts=[]
    try:
        previous=None
        for _ in range(2):
            nonce=secrets.token_hex(16)
            reply=adapter._client.evaluate(script_builder(source,ref,bound,nonce),kind='read')
            if not isinstance(reply,FmodReply):raise ValueError('Physical read requires the original typed TCP reply')
            receipt=dict(value=reply.value,logs=list(reply.logs),errors=list(reply.errors),
                raw_prefix=list(reply.raw_prefix),elapsed_ms=reply.elapsed_ms)
            receipts.append(deepcopy(receipt))
            if (reply.value is not None and type(reply.value) is not str or
                    any(type(rows) is not tuple or any(type(row) is not str for row in rows)
                        for rows in (reply.logs,reply.errors,reply.raw_prefix))
                    or type(reply.elapsed_ms) not in (int,float) or not math.isfinite(reply.elapsed_ms) or reply.elapsed_ms<0):
                raise ValueError('Original physical TCP diagnostics are unreadable')
            if reply.errors:
                try:
                    payload=reply.json();transport.append(deepcopy(payload))
                except Exception as parse_error:
                    receipts[-1]['diagnostic_parse_error']=dict(type=type(parse_error).__name__,message=str(parse_error))
                raise FmodEvalError(reply.errors[0],records=reply.errors)
            payload=reply.json();transport.append(deepcopy(payload))
            after=_identity(adapter.check_connection());connections.append(after)
            result=normalizer(payload,ref=ref,reader_sha256=source_hash,max_objects=bound,expected_nonce=nonce)
            if before!=after or type(payload) is not dict or payload.get('identity')!=before:
                raise ValueError('Original connection/project/runtime changed during physical read')
            if not result['complete']:
                result.update(transport_observations=transport,connection_observations=connections,
                    transport_receipts=receipts,observed_stable=False)
                return result
            if previous is not None and previous!=result[hash_key]:
                raise ValueError('Complete physical state changed between independent transport observations')
            previous=result[hash_key]
        if source_reader()!=source:
            raise ValueError('Fixed physical reader source changed during observation')
        result['connection_identity']=before
        result.update(transport_observations=transport,connection_observations=connections,
            transport_receipts=receipts,observed_stable=True,transport_passes=2,atomic_snapshot=False)
        return result
    except Exception as exc:
        return dict(complete=False,**{hash_key:None},**{flag:False for flag in complete_flags},
            external_consumers_verified=False,native_qualified=False,write_authorized=False,
            observations=deepcopy(payload),transport_observations=transport,connection_observations=connections,
            transport_receipts=receipts,observed_stable=False,problems=[str(exc)],
            error=dict(type=type(exc).__name__,message=str(exc),details=deepcopy(getattr(exc,'details',None))))
