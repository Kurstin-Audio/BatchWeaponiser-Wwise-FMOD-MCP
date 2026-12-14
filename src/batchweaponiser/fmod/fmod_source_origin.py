"""Private archive-origin DATA witness and fixed parameter resources, not authority.

Private execution plans may independently bind this DATA. Public Apply does
not select it. Directory resources keep the original importlib path. Errors never fall
back to a directory or loader cache. Every archive lookup rereads all bytes.
"""
import hashlib
import importlib
from importlib import resources
from importlib.machinery import ModuleSpec,SourceFileLoader
import json
from pathlib import Path
import sys
import types
import zipimport

from batchweaponiser.fmod import fmod_source_archive as archive
from batchweaponiser.fmod import fmod_private_native_tree as native

DOMAIN='fmod-source-archive/v1'
FIXED_RESOURCES=frozenset('fmod/fmod_bridge/'+name for name in (
    'parameter_namespace_read.js','parameter_definition_runtime.js',
    'parameter_definition_rpc.js','json_report_store.js','parameter_object_read.js','parameter_owned_recovery.js',
    'model_catalog_read.js'))


class ArchiveOrigin:
    __slots__=('_data','_roots','_binding')
    def __new__(cls):raise TypeError('Only current archive observation creates origin DATA')
    def __setattr__(self,name,value):raise TypeError('Origin DATA is immutable')
    def __bool__(self):raise TypeError('Origin DATA is not Token, lease or authorization')
    def __init_subclass__(cls,**kwargs):raise TypeError('Origin DATA cannot be subclassed')


def _entry(*,native_required=True):
    if type(native_required) is not bool:raise ValueError('Exact native observation selection required')
    if (ArchiveOrigin is not _CLASS or _FIXED is not _FIXED_ROOT[0]
            or FIXED_RESOURCES is not _RESOURCE_ROOT or DOMAIN!='fmod-source-archive/v1'):
        raise ValueError('Original source-origin implementation roots required')
    fields=vars(_CLASS)
    if len(fields)!=len(_CLASS_FIELDS) or any(fields.get(name) is not value for name,value in _CLASS_FIELDS):
        raise ValueError('Original source-origin storage required')
    for function,code in _CLASS_METHODS:
        if function.__code__ is not code:raise ValueError('Original source-origin class implementation required')
    for name,function,code,defaults,keywords,keyword_rows in _FIXED:
        if (globals().get(name) is not function or function.__code__ is not code or function.__defaults__ is not defaults
                or function.__kwdefaults__ is not keywords or keywords is not None and (
                    len(keywords)!=len(keyword_rows) or any(keywords.get(key) is not item for key,item in keyword_rows))):
            raise ValueError('Original source-origin implementation required')
    if native_required:
        for name,owner,fields,bases in _NATIVE_TYPES:
            current=type.__getattribute__(owner,'__dict__')
            if (vars(native).get(name) is not owner or type.__getattribute__(owner,'__bases__') is not bases
                    or len(current)!=len(fields) or any(current.get(key) is not item for key,item in fields)):
                raise ValueError('Original source-origin native storage required')
        for owner,name,function,code in _NATIVE:
            if getattr(owner,name) is not function or function.__code__ is not code:
                raise ValueError('Original source-origin native read implementation required')
    function,code=_FORMAT_ENTRY
    if archive._require is not function or function.__code__ is not code:
        raise ValueError('Original source-origin archive API required')
    function()


def _locate():
    roots=[];kinds=[];paths=[]
    for name in sorted(archive.ROOTS):
        module=importlib.import_module(name.replace('/', '.'))
        if type(module) is not types.ModuleType:raise ValueError('Original package module required')
        fields=vars(module);spec=fields.get('__spec__');loader=fields.get('__loader__')
        if (type(spec) is not ModuleSpec or spec.loader is not loader
                or type(spec.origin) is not str or type(fields.get('__file__')) is not str
                or fields['__file__']!=spec.origin):
            raise ValueError('Unknown package root origin')
        if type(loader) is SourceFileLoader:kinds.append('directory');continue
        if type(loader) is not zipimport.zipimporter:raise ValueError('Unsupported source layout')
        kinds.append('archive');path=Path(loader.archive)
        expected=path/name/'__init__.py'
        if (type(spec.origin) is not str or Path(spec.origin)!=expected
                or type(fields.get('__path__')) is not list
                or fields['__path__'] is not spec.submodule_search_locations
                or [Path(value) for value in fields['__path__']]!=[path/name]):
            raise ValueError('Unknown archive package root location')
        paths.append(path)
        roots.append((name,module,spec,loader,spec.origin,loader.prefix))
    if kinds==['directory']*len(archive.ROOTS):return None
    if kinds!=['archive']*len(archive.ROOTS) or len(set(paths))!=1:
        raise ValueError('Mixed package source layouts cannot be adopted')
    return paths[0],tuple(roots)


def _same_roots(first,second):
    if first[0]!=second[0] or len(first[1])!=len(second[1]):return False
    return all(left[0]==right[0] and all(left[i] is right[i] for i in (1,2,3))
               and left[4:]==right[4:] for left,right in zip(first[1],second[1]))


def _collect(expected=None,member=None):
    _entry();located=_locate()
    if located is None:raise ValueError('Archive observation requires actual archive-loaded roots')
    path,roots=located
    pins=None;phase='pin_open'
    try:
        with archive.pin_archive(path) as pins:
            phase='native_identity';api=native._MetadataApi()
            handle=pins['resources'][-1]['handle'];before=api.info(handle)
            phase='full_archive_read'
            _entry();stamp,catalog,sha,payload=archive.read_archive(path,expected,member)
            _entry();phase='identity_recheck'
            if api.info(handle)!=before or not _same_roots(located,_locate()):
                raise ValueError('Archive physical identity or loaded roots changed')
            identity,basic=before
            if basic[6] is not False or basic[5]!=1:raise ValueError('Plain single-link native archive required')
            data=(DOMAIN,str(path),sha,tuple(str(item) for item in stamp),
                (str(identity[0]),identity[1].hex(),tuple(str(item) for item in basic)),
                tuple(sorted(catalog['source_manifest'].items())),tuple(sorted(catalog['resource_manifest'].items())),
                catalog['directories'],tuple((row[0],row[4],row[5]) for row in roots))
            phase='pin_close'
        if not pins['complete'] or not pins['closed'] or pins['state_uncertain']:
            raise ValueError('Complete native archive resource closure required')
    except BaseException as error:
        try:
            observed=pins if pins is not None else getattr(error,'source_archive_retained_pins',None)
            error.source_archive_observation=dict(phase=phase,path=str(path),expected_sha256=expected,
                source_domain=DOMAIN,complete=False,manifest_available=False,
                native_resources=json.loads(json.dumps(observed)),authoring_authorized=False)
        except BaseException as recording:error.source_archive_diagnostic_error=recording
        raise
    data+=((pins['resource_limit'],pins['peak'],pins['reserved_read_slots'],
            pins['complete'],pins['closed'],pins['state_uncertain']),)
    _entry();return data,roots,payload


def observe_archive_origin(expected_sha256=None):
    _entry();data,roots,_=_collect(expected_sha256)
    value=object.__new__(_CLASS);binding=(data,roots)
    for name,item in zip(_CLASS.__slots__,(data,roots,binding)):object.__setattr__(value,name,item)
    _entry();return value


def binding(value):
    _entry()
    if type(value) is not _CLASS:raise ValueError('Exact source-origin DATA required')
    held=object.__getattribute__(value,'_binding')
    if (type(held) is not tuple or len(held)!=2 or object.__getattribute__(value,'_data') is not held[0]
            or object.__getattribute__(value,'_roots') is not held[1]):
        raise ValueError('Source-origin original binding changed')
    _entry();return held


def describe(value):
    data,_=binding(value)
    encoded=json.dumps(data,ensure_ascii=True,separators=(',',':')).encode('ascii')
    return dict(domain=DOMAIN,path=data[1],archive_sha256=data[2],
        origin_sha256=hashlib.sha256(encoded).hexdigest(),source_manifest=dict(data[5]),
        resource_manifest=dict(data[6]),physical_native_identity=data[4],
        native_resource_evidence=dict(resource_limit=data[9][0],peak=data[9][1],
            reserved_read_slots=data[9][2],complete=data[9][3],closed=data[9][4],state_uncertain=data[9][5]),
        authoring_authorized=False,token_binding_qualified=False,current_object_fields_qualified=False)


def verify_origin(value,original):
    held=binding(value)
    if held is not original:raise ValueError('Independent original origin binding required')
    data,roots,_=_collect(held[0][2])
    if data!=held[0] or not _same_roots((Path(data[1]),roots),(Path(held[0][1]),held[1])):
        raise ValueError('Source-origin complete live observation changed')
    if binding(value) is not original:raise ValueError('Origin binding changed during verification')
    return None  # Never a permission or cached-success result.


def read_origin_resource(value,original,member):
    _entry()
    if type(member) is not str or member not in FIXED_RESOURCES:
        raise ValueError('Fixed parameter resource name required')
    held=binding(value)
    if held is not original:raise ValueError('Independent original origin binding required')
    data,roots,payload=_collect(held[0][2],'batchweaponiser/'+member)
    if (data!=held[0] or not _same_roots((Path(data[1]),roots),(Path(held[0][1]),held[1]))
            or type(payload) is not bytes or binding(value) is not original):
        raise ValueError('Fixed resource differs from original live archive origin')
    _entry();return payload


def fixed_parameter_resource(member):
    _entry()
    if type(member) is not str or member not in FIXED_RESOURCES:
        raise ValueError('Fixed parameter resource name required')
    if _locate() is None:
        raw=resources.files('batchweaponiser').joinpath(member).read_bytes()
        _entry();return raw
    value=observe_archive_origin();held=binding(value)
    return read_origin_resource(value,held,member)


def read_execution_sources(expected=None,*,preparing=False):
    """Fresh source DATA for an independently bound existing execution plan.

    None only means actual directory roots; selected failures never fall back.
    Preparing a preimage does not mint/consume a Token or grant any SDK write.
    """
    _entry(native_required=False)
    if type(preparing) is not bool or preparing and expected is not None:
        raise ValueError('Exact source-preimage preparation selection required')
    located=_locate()
    if located is None:
        if expected is not None:raise ValueError('Archive-bound plan cannot use directory-loaded source')
        return None
    _entry()
    if not preparing and type(expected) is not dict:
        raise ValueError('Independent archive source preimage required; old plans cannot adopt archive')
    if expected is not None and (expected.get('domain')!=DOMAIN
            or type(expected.get('archive_sha256')) is not str):
        raise ValueError('Exact independent archive source domain/hash required')
    value=observe_archive_origin(None if preparing else expected['archive_sha256'])
    current=json.loads(json.dumps(describe(value),allow_nan=False))
    if not preparing and json.dumps(current,sort_keys=True,allow_nan=False)!=json.dumps(expected,sort_keys=True,allow_nan=False):
        raise ValueError('Complete archive source preimage changed')
    evidence=dict(source_domain=DOMAIN,complete=True,manifest_available=True,
        origin=current,authoring_authorized=False,release_authorized=False)
    _entry();return current['source_manifest'],current,evidence


_CLASS=ArchiveOrigin
_CLASS_FIELDS=tuple(vars(_CLASS).items())
_CLASS_METHODS=tuple((function,function.__code__) for name in ('__new__','__setattr__','__bool__','__init_subclass__')
    for function in (getattr(_CLASS,name).__func__ if name=='__init_subclass__' else getattr(_CLASS,name),))
_RESOURCE_ROOT=FIXED_RESOURCES
_FORMAT_ENTRY=(archive._require,archive._require.__code__)
_FIXED=tuple((name,function,function.__code__,function.__defaults__,function.__kwdefaults__,
    () if function.__kwdefaults__ is None else tuple(function.__kwdefaults__.items()))
    for name in ('_entry','_locate','_same_roots','_collect','observe_archive_origin','binding','describe',
                 'verify_origin','read_origin_resource','fixed_parameter_resource','read_execution_sources') for function in (globals()[name],))
_FIXED_ROOT=(_FIXED,)
_NATIVE=tuple((owner,name,getattr(owner,name),getattr(owner,name).__code__)
    for owner,names in ((native._Api,('info',)),(native._MetadataApi,('__init__','query')))
    for name in names)
_NATIVE_TYPES=tuple((name,owner,tuple(vars(owner).items()),owner.__bases__)
    for name in ('_Api','_MetadataApi') for owner in (vars(native)[name],))
