"""Stable, bounded identity of the installed implementation package.

This is code evidence, never a model-supplied reader or a write permission.
No source contents are returned. Every entry is checked before suffix filtering.
"""
from copy import deepcopy
from pathlib import Path
import stat

from batchweaponiser.fmod import fmod_source_sync as filesystem

MAX_SOURCE_FILES = 1000
MAX_SOURCE_ENTRIES = 10000
MAX_SOURCE_BYTES = 64 * 1024**2


class SourceManifestChanged(ValueError):
    """A rejected observation, with enough evidence to diagnose the race.

    No retry or partial manifest is returned. Source bytes are never included.
    """
    def __init__(self, message, *, phase, path, before, after):
        super().__init__(message)
        self.details = {"phase": phase, "path": str(path), "before": deepcopy(before),
                        "after": deepcopy(after), "manifest_available": False}


def _package_roots():
    import batchweaponiser
    from batchweaponiser import core, wwise, fmod, mcp

    root = Path(batchweaponiser.__file__).parent
    for package, directory in ((batchweaponiser, root), (core, root / "core"),
                               (wwise, root / "wwise"), (fmod, root / "fmod"),
                               (mcp, root / "mcp")):
        if (Path(package.__file__) != directory / "__init__.py"
                or list(package.__path__) != [str(directory)]):
            raise ValueError("Unexpected implementation package location")
    return {"batchweaponiser": root}


def require_layout(manifest):
    for package in ("batchweaponiser", "batchweaponiser/core", "batchweaponiser/wwise",
                    "batchweaponiser/fmod", "batchweaponiser/mcp"):
        if package + "/__init__.py" not in manifest:
            raise ValueError("Missing implementation package: " + package)


def _directory_listing(directory, budget):
    """Bounded member names, types and identities, including ignored suffixes.

    Directory st_size describes filesystem storage, not its member set. Keep
    the raw stamp for diagnostics but compare actual entries instead of that
    size. Source file byte/metadata checks remain in the existing file reader.
    """
    rows = []
    for path in directory.iterdir():
        budget['entries'] -= 1
        if budget['entries'] < 0:
            raise ValueError('Packaged source entry budget exceeded')
        is_directory = stat.S_ISDIR(path.lstat().st_mode)
        value = filesystem._plain(path, directory=is_directory)
        stamp = filesystem._stamp(value)
        rows.append({'name': path.name, 'directory': is_directory,
                     'identity': stamp[:3] + stamp[6:]})
    return sorted(rows, key=lambda row: row['name'])


def _directory_key(observation):
    stamp = observation['stamp']
    # Only the directory storage size is excluded. Preserve dev/inode/mode,
    # mtime/ctime/nlink plus every entry's identity. This is not a cache exemption.
    return stamp[:3] + stamp[4:], observation['entries']


def _read_pass(roots):
    result = {}; folded = set()
    directories = {}; files = {}
    budget = {'bytes': MAX_SOURCE_BYTES}
    entry_budget = {'entries': MAX_SOURCE_ENTRIES}
    for label, root in sorted(roots.items()):
        pending = [root]
        while pending:
            directory = pending.pop()
            identity = filesystem._chain(directory)
            raw_stamp = filesystem._stamp(filesystem._plain(directory, directory=True))
            children = _directory_listing(directory, entry_budget)
            directories[directory] = {'stamp': raw_stamp, 'entries': children}
            for child in children:
                path = directory / child['name']
                if child['directory']:
                    pending.append(path)
                    continue
                if path.suffix.casefold() not in {'.py', '.js'}:
                    continue
                key = label + '/' + path.relative_to(root).as_posix()
                alias = filesystem._key(key)
                if alias in folded:
                    raise ValueError('Packaged source contains ambiguous path aliases')
                folded.add(alias)
                if len(result) >= MAX_SOURCE_FILES:
                    raise ValueError('Packaged source file budget exceeded')
                result[key] = filesystem._read_file(path, budget)
                files[path] = result[key]['identity']
            observed = filesystem._chain(directory)
            if observed != identity:
                raise SourceManifestChanged('Packaged source directory changed during collection',
                    phase='directory_post_listing', path=directory, before=identity, after=observed)
    # Recheck early directories/files after all later reads. Merely doing two
    # passes would miss a new file added after its directory's second listing.
    final_entry_budget = {'entries': MAX_SOURCE_ENTRIES}
    for path, identity in directories.items():
        observed = {'stamp': filesystem._stamp(filesystem._plain(path, directory=True)),
                    'entries': _directory_listing(path, final_entry_budget)}
        if _directory_key(observed) != _directory_key(identity):
            raise SourceManifestChanged('Packaged source directory changed during collection',
                phase='directory_final_recheck', path=path, before=identity, after=observed)
    for path, identity in files.items():
        observed = list(filesystem._stamp(filesystem._plain(path, directory=False)))
        if observed != identity:
            raise SourceManifestChanged('Packaged source file changed during collection',
                phase='file_final_recheck', path=path, before=identity, after=observed)
    if not result or any(not any(key.startswith(label + '/') for key in result) for label in roots):
        raise ValueError('Packaged source manifest is missing')
    require_layout(result)
    return result


def packaged_source_manifest():
    roots = _package_roots()
    if set(roots) != {'batchweaponiser'}:
        raise ValueError('Exact implementation package root required')
    roots = {name: filesystem._root(str(path)) for name, path in roots.items()}
    identities = {name: filesystem._chain(path) for name, path in roots.items()}
    observations = []
    for number in (1, 2):
        try:
            observations.append(_read_pass(roots))
        except SourceManifestChanged as exc:
            exc.details['pass'] = number
            raise
    first, second = observations
    if first != second:
        raise SourceManifestChanged('Packaged implementation changed while binding the manifest',
            phase='pass_comparison', path='', before=first, after=second)
    observed_roots = _package_roots()
    if observed_roots != roots:
        raise SourceManifestChanged('Packaged implementation changed while binding the manifest',
            phase='package_root_rebinding', path='',
            before={name: str(path) for name, path in roots.items()},
            after={name: str(path) for name, path in observed_roots.items()})
    for name, path in roots.items():
        observed = filesystem._chain(path)
        if observed != identities[name]:
            raise SourceManifestChanged('Packaged implementation changed while binding the manifest',
                phase='root_final_recheck', path=path, before=identities[name], after=observed)
    return {key: row['sha256'] for key, row in sorted(second.items())}
