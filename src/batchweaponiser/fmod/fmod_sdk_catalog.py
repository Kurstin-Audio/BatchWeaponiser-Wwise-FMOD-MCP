"""Raw root type-directory read and validation; never a guessed catalog parser.

The root document is useful audit evidence only. Object capture, completeness
of type-name extraction, ownership and authoring require separate proof.
"""
import hashlib
import json

from batchweaponiser.fmod.fmod_source_origin import fixed_parameter_resource
from batchweaponiser.fmod.fmod_parameter_definition_contract import _project_identity
from batchweaponiser.fmod.fmod_parameter_definition_delta import _clone
from batchweaponiser.fmod.fmod_parameter_namespace_reader import _identity
from batchweaponiser.fmod.fmod_parameter_object_reader import _reply_data
from batchweaponiser.fmod.fmod_source_sync_backup import _encode
from batchweaponiser.fmod.fmod_core import FmodReply,capture_reply_evidence


MAX_DOCUMENT_CHARS=65536
MAX_TOTAL_CHARS=524288
MAX_REPLY_BYTES=2*1024*1024


class SdkCatalogReadError(ValueError):
    def __init__(self,message,details):super().__init__(message);self.details=details


def sdk_catalog_source():
    raw=fixed_parameter_resource('fmod/fmod_bridge/model_catalog_read.js')
    return raw.decode('utf-8'),hashlib.sha256(raw).hexdigest()


def prepare_sdk_catalog_read(identity):
    identity=_project_identity(_clone(identity));source,digest=sdk_catalog_source()
    return dict(identity=identity,reader_sha256=digest,
        script='(function(){\n'+source+'\nreturn JSON.stringify(readModelCatalog('+_encode(identity).decode('ascii')+'));\n})()',
        authoring_authorized=False,operation_registered=False,native_qualified=False,write_hash=None)


def validate_sdk_catalog_report(value,prepared):
    flags=('instances_read','writes_performed','catalog_format_verified','object_census_complete',
        'authoring_authorized','native_qualified','release_authorized')
    if (type(value) is not dict or set(value)!=set(flags)|{'schema','mode','complete','truncated','problems',
            'documents','identities','documents_read','write_hash'} or type(value['schema']) is not int or value['schema']!=1
            or value['mode']!='model_catalog_document_v1' or value['complete'] is not True or value['truncated'] is not False
            or value['problems']!=[] or any(value[name] is not False for name in flags) or value['write_hash'] is not None):
        raise ValueError('Complete unqualified fixed model catalog report required')
    documents=value['documents'];identities=value['identities']
    if (type(documents) is not list or len(documents)!=2 or type(value['documents_read']) is not int or value['documents_read']!=2
            or any(type(text) is not str or not text or len(text.encode('utf-16-le'))//2>MAX_DOCUMENT_CHARS for text in documents)
            or sum(len(text.encode('utf-16-le'))//2 for text in documents)>MAX_TOTAL_CHARS or documents[0]!=documents[1]
            or type(identities) is not list or len(identities)!=6 or len(_encode(value))>MAX_REPLY_BYTES):
        raise ValueError('Exact full bounded root model documents/identity observations required')
    for row in identities:
        if (type(row) is not dict or set(row)!=set(prepared['identity'])|{'build'}
                or any(row[key]!=expected for key,expected in prepared['identity'].items())
                or type(row['build']) is not int or row['build']<0 or row!=identities[0]):
            raise ValueError('Original stable model catalog runtime required')
    return dict(document=documents[0],document_sha256=hashlib.sha256(documents[0].encode('utf-8')).hexdigest(),
        runtime=_clone(identities[0]),reader_sha256=prepared['reader_sha256'],catalog_format_verified=False,
        object_census_complete=False,authoring_authorized=False,native_qualified=False,write_hash=None)


def capture_sdk_catalog(adapter,expected_identity,*,guard):
    evidence=dict(phase='prepare',complete=False,replies=[],reports=[],identities=[],writes_performed=False,
        authoring_authorized=False,native_qualified=False,catalog_format_verified=False,object_census_complete=False)
    try:
        if not callable(guard):raise ValueError('Original readonly catalog host guard required')
        prepared=prepare_sdk_catalog_read(expected_identity);binding=_encode(expected_identity);source=sdk_catalog_source()
        if source[1]!=prepared['reader_sha256']:raise ValueError('Catalog source changed during preparation')
        evidence['reader_sha256']=source[1];original=_identity(adapter)
        def gate():
            def unchanged():
                if (_encode(expected_identity)!=binding or sdk_catalog_source()!=source):raise ValueError('Original catalog source/identity changed')
            unchanged();current=_identity(adapter);evidence['identities'].append(current)
            if current!=original or any(current[key]!=value for key,value in prepared['identity'].items()):
                raise ValueError('Catalog expected identity differs from original connection')
            if guard() is not True:raise ValueError('Original catalog readonly guard refused')
            unchanged();current=_identity(adapter);evidence['identities'].append(current)
            if current!=original:raise ValueError('Catalog project changed during guard')
        with adapter._client.local_read_session() as session:
            evidence['session']=_clone(session);gate();evidence['phase']='root_document'
            reply=adapter._client.evaluate(prepared['script'],kind='read')
            if type(reply) is not FmodReply:raise ValueError('Original complete catalog FmodReply required')
            evidence['replies'].append(_clone(capture_reply_evidence(reply)))
            raw=_reply_data(reply);evidence['reports'].append(_clone(raw));gate()
            result=validate_sdk_catalog_report(raw,prepared);gate();evidence['phase']='session_exit'
        if sdk_catalog_source()!=source or _encode(expected_identity)!=binding:raise ValueError('Catalog source/identity changed at session close')
        evidence.update(phase='complete',complete=True,session_closed=True)
        return {**result,'evidence':evidence}
    except BaseException as error:
        evidence['error']=dict(type=type(error).__name__,message=str(error));evidence['underlying']=getattr(error,'details',None)
        if not isinstance(error,Exception):error.sdk_catalog_read=evidence;raise
        raise SdkCatalogReadError(str(error),evidence) from error
