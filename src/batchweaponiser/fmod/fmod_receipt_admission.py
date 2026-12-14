"""Private cache eligibility DATA only; no IO, authority, budget increase.

An original eligible single-record header may be retained by the existing
reader. All other original receipts still use the unchanged complete fallback.
No eviction, permissions, path adoption or cross-checkpoint state.
"""
from batchweaponiser.fmod.fmod_complete_report import HASH,FORMAT


def _key(path,digest):
    if (type(path) is not str or not path or type(digest) is not str
            or HASH.fullmatch(digest) is None):
        raise ValueError('Exact original receipt header required')
    return path,digest


def capture(receipts,limit):
    if type(_ENTRY) is not tuple or len(_ENTRY)!=2:
        raise ValueError('Original receipt admission entry changed')
    entry,code=_ENTRY
    if functions is not entry or entry.__code__ is not code:
        raise ValueError('Original receipt admission entry changed')
    entry()
    if type(receipts) is not list or type(limit) is not int or not 0<=limit<=32:
        raise ValueError('Original receipt list and unchanged file bound required')
    selected={}
    for receipt in receipts:
        if type(receipt) is not dict or any(type(key) is not str for key in receipt):
            raise ValueError('Literal original receipt header required')
        fields=set(receipt)
        if fields not in ({'path','sha256'},{'path','sha256','format'}):
            raise ValueError('Known original receipt header required')
        key=_key(receipt['path'],receipt['sha256'])
        if 'format' in receipt:
            if type(receipt['format']) is not str or receipt['format']!=FORMAT:
                raise ValueError('Known original multipart receipt required')
            continue  # Always the ORIGINAL complete reader, never a cached manifest.
        if limit:
            # Complete original-order validation still visits EVERY header.
            # Keep only the last <=limit unique keys, not an O(receipts) list.
            # Exact string tuples only; no callbacks, IO or permission cache.
            selected.pop(key,None)
            selected[key]=None
            if len(selected)>limit:del selected[next(iter(selected))]
    result=True,frozenset(selected)
    entry();return result


def validate(policy,original,limit):
    if type(_ENTRY) is not tuple or len(_ENTRY)!=2:
        raise ValueError('Original receipt admission entry changed')
    entry,code=_ENTRY
    if functions is not entry or entry.__code__ is not code:
        raise ValueError('Original receipt admission entry changed')
    entry()
    if (type(policy) is not tuple or len(policy)!=2 or policy is not original
            or type(policy[0]) is not bool or type(limit) is not int or not 0<=limit<=32):
        raise ValueError('Original immutable receipt admission selection changed')
    if not policy[0]:
        if policy[1] is not None:raise ValueError('Unselected receipt admission changed')
    else:
        keys=policy[1]
        if type(keys) is not frozenset or len(keys)>limit:
            raise ValueError('Original bounded receipt admission keys required')
        for key in keys:
            if type(key) is not tuple or len(key)!=2:
                raise ValueError('Literal receipt admission key required')
            _key(key[0],key[1])
    entry()


def capture_canonical(receipts,limit):
    """All headers validated; retain ONLY the required body and index.

    External logical records always use the original fresh complete reader,
    even when single-file. No canonical manifest can displace either proof.
    """
    capture(receipts,limit)
    if len(receipts)<2 or limit<2:
        raise ValueError('Canonical body and index require two original retained slots')
    if any(set(receipt)!={'path','sha256'} for receipt in receipts[:2]):
        raise ValueError('Canonical body and index must be exact single-file headers')
    return True,frozenset(_key(receipt['path'],receipt['sha256']) for receipt in receipts[:2])


def functions():
    if HASH is not _HASH or type(FORMAT) is not str or FORMAT!='physical_complete_json_v1':
        raise ValueError('Original receipt admission implementation changed')
    for name,function,code in _ORIGINAL:
        if (globals()[name] is not function or function.__code__ is not code
                or function.__defaults__ is not None or function.__kwdefaults__ is not None
                or function.__closure__ is not None or type(function.__dict__) is not dict or function.__dict__
                or type(function.__annotations__) is not dict or function.__annotations__):
            raise ValueError('Original receipt admission implementation changed')
    return capture,validate


_HASH=HASH
_ORIGINAL=tuple((function.__name__,function,function.__code__) for function in (_key,capture,validate,capture_canonical,functions))
_ENTRY=functions,functions.__code__
