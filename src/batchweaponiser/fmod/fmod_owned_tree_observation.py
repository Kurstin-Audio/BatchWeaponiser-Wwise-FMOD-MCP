"""Private full-tree reads joined to ORIGINAL owned creation capabilities.

Never reopen/close a held created file, filter a path, adopt matching bytes or
mint a Token. Every other file/directory/member follows the unchanged scanner.
This is read evidence, not a new accepted baseline, permission, all-files lock,
native completion, recovery or normal writable-manifest qualification. The
fixed host must authenticate the original plan/prefix and retain its barriers.
"""
from copy import deepcopy
from pathlib import Path

from batchweaponiser.fmod.fmod_owned_audio_registration import _json
from batchweaponiser.fmod.fmod_owned_creation_disposition import OwnedCreationDisposition
from batchweaponiser.fmod.fmod_source_sync import MAX_BYTES, MAX_ENTRIES, _bounds, _chain, _hash, _key, _root, _scan


class OwnedTreeObservationError(ValueError):
    def __init__(self, report):
        super().__init__('Original owned tree observation failed at ' + report['phase'])
        self.details = deepcopy(report)


class _OwnedTreeFiles:
    def __init__(self, root, owners, binding):
        if type(owners) is not tuple or not owners or len(owners) > MAX_ENTRIES:
            raise ValueError('Exact bounded original owner tuple required')
        self.root = root; self.binding = _json(binding)
        self._owners = {}; self._names = set(); self._seen = set()
        for owner in owners:
            if type(owner) is not OwnedCreationDisposition:
                raise ValueError('Original causal owner required; no supplied snapshot or callback')
            row = owner._observe_for_tree(self.binding)
            path = Path(row['target'])
            if path == root or root not in path.parents:
                raise ValueError('Original owned file is outside the exact tree root')
            key = _key(str(path))
            if key in self._names: raise ValueError('Duplicate/colliding original owned file')
            self._names.add(key); self._owners[path] = owner
        self._frozen = self.rows()
        self._frozen_by_path = {Path(row['target']): row for row in self._frozen}
        self._pass = 0; self.trace = None

    def rows(self):
        rows = []
        for path, owner in sorted(self._owners.items(), key=lambda item: item[0].as_posix()):
            rows.append({'relative_path': path.relative_to(self.root).as_posix(),
                **owner._observe_for_tree(self.binding)})
        return rows

    def _row(self, path):
        row = self._owners[path]._observe_for_tree(self.binding)
        original = self._frozen_by_path[path]
        if {'relative_path': path.relative_to(self.root).as_posix(), **row} != original:
            error = ValueError('Original descriptor phase/binding changed during complete observation')
            error.details = {'before': deepcopy(original), 'after': deepcopy(row)}
            raise error
        return row

    def begin(self, root):
        if root != self.root or self.rows() != self._frozen:
            raise ValueError('Original tree root/resource prefix changed')
        self._seen = set()
        self._pass += 1
        self.trace = {'pass': self._pass, 'complete': False, 'attempted_paths': [],
            'tree': {'root': str(self.root), 'files': {}, 'directories': [], 'directory_identities': {}}}

    def record_attempt(self, relative):
        self.trace['attempted_paths'].append(relative)

    def record_file(self, relative, value):
        self.trace['tree']['files'][relative] = deepcopy(value)

    def record_directory(self, relative, identity):
        self.trace['tree']['directory_identities'][relative] = deepcopy(identity)
        if relative: self.trace['tree']['directories'].append(relative)

    def owns(self, path):
        return path in self._owners

    def read_file(self, path, budget):
        row = self._row(path)
        if row['state'] == 'closed_absent' or row['file'] is None:
            raise ValueError('A withdrawn path is present; no replacement adoption')
        value = row['file']
        if value['size'] > budget['bytes']:
            raise ValueError('source-sync byte budget exceeded; no partial manifest is usable')
        budget['bytes'] -= value['size']; self._seen.add(path)
        return deepcopy(value)

    def recheck_file(self, path, observed):
        row = self._row(path)
        if row['file'] is None or row['file'] != observed:
            raise ValueError('Original descriptor bytes/identity changed before tree completion')

    def finish(self, tree):
        for path in self._owners:
            row = self._row(path); relative = path.relative_to(self.root).as_posix()
            if row['state'] == 'closed_absent':
                if path in self._seen or relative in tree['files'] or relative in tree['directories']:
                    raise ValueError('Closed original file was not exactly absent')
            elif path not in self._seen or tree['files'].get(relative) != row['file']:
                raise ValueError('An original held file was omitted from the complete tree')
        if self.rows() != self._frozen:
            raise ValueError('Original resource set changed before complete tree publication')
        self.trace['tree'] = deepcopy(tree)
        self.trace['complete'] = True


def observe_owned_tree(root_path, owners, binding, *, max_entries=MAX_ENTRIES, max_bytes=MAX_BYTES):
    """Two full bounded passes; original descriptor rows join, never replace, files.

    No readable partial tree hash is published on failure. Explicit intermediate
    delete-pending/closed-absent provenance cannot stand in for normal sync tree
    validation or a native terminal result. No original protection is released.
    """
    files = None
    report = {'schema': 1, 'kind': 'original_owned_descriptor_tree', 'complete': False,
        'phase': 'validate', 'binding': None, 'root': root_path, 'tree': None,
        'descriptor_files': None, 'observation_sha256': None,
        'passes': [],
        'usable_for_apply': False, 'native_effects_qualified': False,
        'error': None, 'evidence_complete': True}
    try:
        _bounds(max_entries, max_bytes)
        root = _root(root_path); before = _chain(root)
        report['root'] = str(root); report['binding'] = _json(binding)
        files = _OwnedTreeFiles(root, owners, report['binding'])
        report['descriptor_files'] = deepcopy(files._frozen)
        report['phase'] = 'first_complete_pass'
        first = _scan(root, {'entries': max_entries, 'bytes': max_bytes}, _held_files=files)
        report['passes'].append(deepcopy(files.trace))
        report['phase'] = 'second_complete_pass'
        again = _scan(root, {'entries': max_entries, 'bytes': max_bytes}, _held_files=files)
        report['passes'].append(deepcopy(files.trace))
        if first != again or _chain(root) != before or files.rows() != files._frozen:
            from batchweaponiser.fmod.fmod_source_sync_delta import _diff
            error = ValueError('Complete original tree/resources changed between full passes')
            error.details = {'diff': _diff(first, again)}
            raise error
        value = {'root': str(root), 'binding': report['binding'],
            'tree': first, 'descriptor_files': deepcopy(files._frozen)}
        report.update(phase='complete', complete=True, tree=first,
            descriptor_files=deepcopy(files._frozen), observation_sha256=_hash(value))
        return report
    except BaseException as exc:
        if files is not None and files.trace is not None and not any(
                row['pass'] == files.trace['pass'] for row in report['passes']):
            report['passes'].append(deepcopy(files.trace))
        row = {'type': type(exc).__name__, 'raw_error_retained': True}
        try:
            row.update(message=str(exc), details=_json(deepcopy(getattr(exc, 'details', {})), aggregate=True))
        except BaseException as codec:
            row['capture_failure_type'] = type(codec).__name__; report['evidence_complete'] = False
            exc.owned_tree_capture_error = codec
        report['error'] = row
        exc.owned_tree_observation = deepcopy(report)
        exc.owned_tree_original_files = files
        raise exc from OwnedTreeObservationError(report)
