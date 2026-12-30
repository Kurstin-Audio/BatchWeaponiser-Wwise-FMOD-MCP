"""Complete physical serializer observation contract; pure, not a time sampler."""
import hashlib
from pathlib import Path
import re

HASH=re.compile(r'[0-9a-f]{64}\Z')
TIME=re.compile(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z\Z')


def _same_identity(left,right):
    if type(left) is not type(right):return False
    if type(right) is dict:
        return set(left)==set(right) and all(_same_identity(left[key],value) for key,value in right.items())
    if type(right) in (tuple,list):
        return len(left)==len(right) and all(_same_identity(a,b) for a,b in zip(left,right))
    return type(right) in (str,int,float,bool,type(None)) and left==right


def verify_physical_settlement(value,*,identity,before_content,source_file,minimum_samples):
    """Keep all raw data; reject missing/unknown/foreign/non-deep evidence.

    The owner still performs fresh graph/Metadata attribution after sampling.
    This verifies the returned evidence, not Studio atomicity or authoring rights.
    """
    fields={'identity','dirty','metadata','pending_unsaved','assets','samples','stable_samples'}
    if (type(value) is not dict or set(value)!=fields or not _same_identity(value['identity'],identity) or value['assets'] is not None
            or type(minimum_samples) is not int or minimum_samples<1
            or type(value['samples']) is not int or type(value['stable_samples']) is not int
            or not minimum_samples<=value['stable_samples']<=value['samples']
            or type(value['dirty']) is not dict or value['dirty'].get('known') is not True
            or type(value['dirty'].get('dirty')) is not bool):
        raise ValueError('Physical serializer observation is incomplete, unstable or has a foreign identity')
    for key,path in (('metadata',identity['metadata_dir']),('pending_unsaved',identity['unsaved_metadata_dir'])):
        tree=value[key]
        if (type(tree) is not dict or set(tree)!={'root','exists','policy','count','files','taken_at'}
                or tree['root']!=Path(path).as_posix() or type(tree['exists']) is not bool
                or type(tree['policy']) is not dict or tree['policy']!={'deep':True,'patterns':['**/*']}
                or tree['policy'].get('deep') is not True or type(tree['count']) is not int
                or type(tree['files']) is not dict or not 0<=tree['count']==len(tree['files'])<=10000
                or type(tree['taken_at']) is not str or not TIME.fullmatch(tree['taken_at'])
                or (not tree['exists'] and tree['files'])):
            raise ValueError('Physical serializer fingerprint is incomplete, shallow or outside its original root')
        for name,row in tree['files'].items():
            if (type(name) is not str or type(row) is not dict or set(row)!={'rel','size','mtime_ns','sha256'}
                    or row['rel']!=name or type(row['size']) is not int or row['size']<0
                    or type(row['mtime_ns']) is not int or type(row['sha256']) is not str or not HASH.fullmatch(row['sha256'])):
                raise ValueError('Physical serializer file fingerprint has an invalid complete record')
    saved=value['metadata']
    if not saved['exists'] or set(saved['files'])!=set(before_content):
        raise ValueError('Physical serializer saved Metadata membership changed')
    for name,data in before_content.items():
        if saved['files'][name]['size']!=len(data) or saved['files'][name]['sha256']!=hashlib.sha256(data).hexdigest():
            raise ValueError('Physical serializer saved Metadata bytes changed')
    pending=value['pending_unsaved']['files']
    if set(pending)-{source_file}:
        raise ValueError('Physical serializer pending files exceed the exact authorized source')
    if pending and value['dirty']['dirty'] is not True:
        raise ValueError('Physical serializer dirty state contradicts pending Metadata')
    return dict(serializer_evidence_complete=True,original_saved_bytes_verified=True,
        native_qualified=False,public_execution_qualified=False)
