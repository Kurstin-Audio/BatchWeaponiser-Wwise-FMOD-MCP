"""Complete physical source IO for the private Windows mode permission chain.

Original source catalog bounds/two byte passes, no cross-call/authority cache.
Every ignored entry still has exact type/identity/member rechecks. No source
contents are returned or retained in diagnostics, like the shared manifest.
Shared SourceManifest, Token/lease bytes and original guard checks stay unchanged.
"""
from pathlib import Path

from batchweaponiser.fmod import fmod_source_manifest as shared
from batchweaponiser.fmod import fmod_private_native_tree as native
from batchweaponiser.fmod import fmod_source_sync as fs
from batchweaponiser.fmod.fmod_core import retain_failure_details
from batchweaponiser.fmod.fmod_exclusive_file import _Windows

_LIMITS=(shared.MAX_SOURCE_FILES,shared.MAX_SOURCE_ENTRIES,shared.MAX_SOURCE_BYTES)
_SUFFIXES=frozenset({'.py','.js'})


def _source_relative(path,root):
    """Literal Windows descendant key, NOT filesystem/authority evidence.

    All paths originate from the exact root + native child names. Reject other
    casing/aliases rather than normalize them. The original tree reader still
    performs every full path/handle stamp, byte and namespace recheck.
    """
    if type(path) is not type(Path()) or type(root) is not type(Path()):
        raise ValueError('Literal source paths required')
    base=str(root);value=str(path)
    if not root.is_absolute() or base.endswith('\\'):
        raise ValueError('Exact non-root source directory required')
    if value==base:return ''
    prefix=base+'\\'
    if not value.startswith(prefix):raise ValueError('Source key escaped its exact root')
    relative=value[len(prefix):];parts=relative.split('\\')
    if any(part in ('','.','..') or any(char in part for char in ('/',':','\x00')) for part in parts):
        raise ValueError('Exact source child names required')
    return '/'.join(parts)


class _SourceCapture(native._Capture):
    def __init__(self,root,budget):
        self.source_limit=budget['files'];self.source_count=0
        super().__init__(root,budget['entries'],budget['bytes'],False)

    @staticmethod
    def _implementation():
        return native._Capture._implementation()+tuple((fn,fn.__code__) for fn in (
            _SourceCapture.__init__,_SourceCapture._implementation,_SourceCapture.file,_source_relative,
            private_packaged_source_manifest,shared._package_roots))+tuple(
            (getattr(_SourceCapture,name),getattr(_SourceCapture,name).__code__) for name in
            ('guard','open','close','directory','relative','run','evidence'))+(
            _LIMITS,_SUFFIXES,shared.MAX_SOURCE_FILES,shared.MAX_SOURCE_ENTRIES,shared.MAX_SOURCE_BYTES)

    def relative(self,path):return _source_relative(path,self.root)

    def file(self,path,expected,volume):
        self.guard()
        if path.suffix.casefold() in _SUFFIXES:
            if self.source_count>=self.source_limit:raise ValueError('Original source file budget exceeded')
            self.source_count+=1
            return super().file(path,expected,volume)
        # Original source catalog does NOT read ignored suffix bytes. Do not
        # fake a byte hash or charge their sizes to the executable byte budget.
        before=fs._plain(path,directory=False);identity=fs._stamp(before)
        if ((int(before.st_dev),int(before.st_ino).to_bytes(16,'little'))!=(volume,expected[-1])
                or fs._stamp(fs._plain(path,directory=False))!=identity):
            raise ValueError('Ignored source entry identity differs from exact native catalog')
        self.files[self.relative(path)]=dict(size=before.st_size,sha256=None,
            identity=list(identity),source_bytes_read=False)


def private_packaged_source_manifest():
    """Two complete physical passes, Windows only; no fallback after selection."""
    evidence=dict(complete=False,manifest_available=False,phase='roots',passes=[],source_contents_returned=False,
        limits=dict(files=_LIMITS[0],entries=_LIMITS[1],bytes=_LIMITS[2]),
        authority_cached=False,native_qualified=False,release_authorized=False)
    try:
        if _LIMITS!=(shared.MAX_SOURCE_FILES,shared.MAX_SOURCE_ENTRIES,shared.MAX_SOURCE_BYTES):
            raise ValueError('Original source catalog limits changed')
        roots=shared._package_roots()
        if type(roots) is not dict or set(roots)!={'batchweaponiser'}:
            raise ValueError('Exact implementation root required')
        roots={label:fs._root(str(path)) for label,path in roots.items()}
        for path in roots.values():_Windows().require_fixed_drive(path)
        chains={label:fs._chain(path) for label,path in roots.items()}
        observations=[]
        for phase in (1,2):
            evidence['phase']='physical_pass_'+str(phase)
            budget=dict(files=_LIMITS[0],entries=_LIMITS[1],bytes=_LIMITS[2]);trees={};manifest={};folded=set()
            evidence['passes'].append(trees)
            for label,root in roots.items():
                capture=_SourceCapture(root,budget)
                tree=capture.run()['tree'];trees[label]=tree
                budget.update(files=budget['files']-capture.source_count,entries=capture.entries,bytes=capture.bytes)
                for relative,item in tree['files'].items():
                    if Path(relative).suffix.casefold() not in _SUFFIXES:continue
                    key=label+'/'+relative;alias=fs._key(key)
                    if alias in folded or type(item['sha256']) is not str:
                        raise ValueError('Original executable source aliases or full hash changed')
                    folded.add(alias);manifest[key]=item['sha256']
            # Recheck the EARLY package after the LATER package has been read.
            # A second pass alone cannot cover a late addition on pass two.
            for label,tree in trees.items():
                fs._recheck_tree(tree)
                if fs._chain(roots[label])!=chains[label]:raise ValueError('Original source root chain changed')
            shared.require_layout(manifest)
            if not manifest or any(not any(key.startswith(label+'/') for key in manifest) for label in roots):
                raise ValueError('Original source package catalog is missing')
            observations.append((trees,manifest))
        if observations[0]!=observations[1]:raise ValueError('Complete source changed across original two byte passes')
        evidence['phase']='final_roots'
        if shared._package_roots()!=roots:raise ValueError('Original source package roots rebound')
        for label,tree in observations[-1][0].items():
            fs._recheck_tree(tree)
            if fs._root(str(roots[label]))!=roots[label] or fs._chain(roots[label])!=chains[label]:
                raise ValueError('Original source namespace changed at completion')
        return dict(sorted(observations[-1][1].items()))
    except BaseException as error:
        try:retain_failure_details(error,private_source_manifest_failure=evidence)
        except BaseException as diagnostic:error.private_source_manifest_diagnostic_error=diagnostic
        raise
