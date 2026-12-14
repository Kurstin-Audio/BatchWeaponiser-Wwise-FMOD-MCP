"""Explicit single joint observation, NOT the legacy two-observation proof.

Fixed private structural trackers only; no default consumer or SDK/authoring path.
Settlement still needs three independently captured, semantically valid stable
samples under the original deadline. A single result never proves settlement.
"""
from copy import deepcopy
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

from batchweaponiser.fmod import fmod_bounded_source_epoch as sources
from batchweaponiser.fmod import fmod_private_native_tree as native
from batchweaponiser.fmod import fmod_source_sync as fs
from batchweaponiser.fmod.fmod_core import retain_failure_details
from batchweaponiser.fmod.fmod_local_unsaved import _pending
from batchweaponiser.fmod.fmod_metadata_path_scope import MetadataPathScope
from batchweaponiser.fmod import fmod_metadata_semantics as semantics
from batchweaponiser.fmod.fmod_metadata_semantics import _inventory
from batchweaponiser.fmod.fmod_new_playlist_mode_metadata_io import NewPlaylistModeMetadataTracker, _encoded, _join_scan_content
from batchweaponiser.fmod.fmod_new_playlist_modes import new_playlist_mode_role_digest
from batchweaponiser.fmod.fmod_private_review_fence import private_lineage_review

_SOURCE_CONTEXT = sources._CURRENT_ENTRY
_SCHEMA = 'private_settlement_joint_capture_v1'


@contextmanager
def member_settlement_receipts(tracker):
    """Retain the original member-only entry contract."""
    from batchweaponiser.fmod.fmod_new_playlist_sound_metadata_io import NewPlaylistSoundMetadataTracker
    if type(tracker) is not NewPlaylistSoundMetadataTracker:
        raise ValueError('Exact original member Metadata tracker required')
    with structural_settlement_receipts(tracker) as pool:
        yield pool


@contextmanager
def structural_settlement_receipts(tracker):
    """Fixed canonical structural reader; never a permission or write scope.

    Acquisition/authentication and closure belong INSIDE the caller's original
    settlement deadline. Legacy storage/selection do not acquire new resources.
    A failed/nested/over-budget pool is not retried through another reader.
    """
    _tracker_predicate(tracker)
    if not tracker._joint_selection() or '_canonical_store' not in vars(tracker.journal):
        yield None
        return
    from batchweaponiser.fmod.fmod_receipt_checkpoint import receipt_checkpoint
    with receipt_checkpoint(tracker.journal, _native_namespace=True, _tail_admission=True) as pool:
        yield pool
    if pool.failed or not pool.resource_evidence()['closure_complete']:
        raise ValueError('Complete original structural receipt resource closure required')


@contextmanager
def _settlement_namespace_batch(tracker, review):
    """Borrow only THIS capture's review, not an outer active batch/review.

    The original current body/index and pool are fully authenticated before
    borrowing their locked ancestor evidence. Token/claim bytes, lease, source,
    Metadata and each original permission call remain independently checked.
    """
    from batchweaponiser.fmod import fmod_receipt_checkpoint as checkpoints
    pool = checkpoints._active.get()
    if pool is None or '_canonical_store' not in vars(tracker.journal):
        yield None
        return
    store = checkpoints._canonical_journal_store(tracker.journal)
    checkpoints._canonical_journal_bound(tracker.journal, store, pool.journal, pool, store.root, store.index)
    from batchweaponiser.fmod.fmod_receipt_namespace_identity import read_batch
    with read_batch(pool._namespace_identity, review) as batch:
        yield batch
    if not batch.complete or batch.state_uncertain:
        raise ValueError('Complete original settlement namespace batch required')


def _tracker_predicate(tracker):
    """Fixed exact types and original stage rules, never a caller callback."""
    from batchweaponiser.fmod.fmod_event_birth_metadata_io import EventBirthMetadataTracker as Birth
    from batchweaponiser.fmod.fmod_event_placement_metadata_io import EventPlacementMetadataTracker as Placement
    from batchweaponiser.fmod.fmod_new_track_metadata_io import NewTrackMetadataTracker as Track
    from batchweaponiser.fmod.fmod_new_multisound_metadata_io import NewMultiSoundMetadataTracker as Container
    from batchweaponiser.fmod.fmod_new_playlist_sound_metadata_io import NewPlaylistSoundMetadataTracker as Sound
    from batchweaponiser.fmod.fmod_new_playlist_weight_metadata_io import NewPlaylistWeightMetadataTracker as Weight
    predicates = ((NewPlaylistModeMetadataTracker, NewPlaylistModeMetadataTracker._validate_pending_topology),
                  (Birth, Birth._validate_pending_topology),
                  (Placement, Placement._validate_pending_topology),
                  (Track, Track._validate_pending_topology),
                  (Container, Track._validate_pending_topology),
                  (Sound, Track._validate_pending_topology),
                  (Weight, Track._validate_pending_topology))
    for cls, predicate in predicates:
        if type(tracker) is cls:
            return predicate
    raise ValueError('Exact fixed structural Metadata tracker required')


class _PendingPins:
    """Original pending predicate with registered native resource ownership.

    Scope reserves its original two pending handles. Register the real holder
    as a child too, so an unknown close cannot release project ancestors.
    Cleanup keeps the first error, unlike untracked ExitStack callbacks.
    """
    def __init__(self, scope):
        self.scope = scope
        self.holder = native._Capture(scope.root/'.unsaved/Metadata',
            native.MAX_CONTENT_FILES, native.MAX_CONTENT_BYTES, False, _path_scope=scope)
        self.closed = False
        self.callbacks = []

    def open(self, path, *, directory):
        if self.closed or directory is not True or path not in (
                self.scope.root/'.unsaved', self.scope.root/'.unsaved/Metadata'):
            raise ValueError('Only the original two pending directory pins are allowed')
        return self.holder.open(path, True)

    def close(self, row):
        return self.holder.close(row)

    def callback(self, close, row):
        if (self.closed or close != self.close or type(row) is not dict
                or not any(row is owned for owned in self.holder.resources)
                or any(row is prior for prior in self.callbacks)):
            raise ValueError('Original pending pin callback ownership required')
        self.callbacks.append(row)

    def __enter__(self):
        if self.closed: raise ValueError('Pending pin lifetime cannot replay')
        return self

    def __exit__(self, kind, primary, traceback):
        self.closed = True
        original = primary
        for row in reversed(self.holder.resources):
            if row['close_attempts']: continue
            try: self.holder.close(row)
            except BaseException as error:
                if primary is None: primary = error
                elif error is not primary: self.holder.raw_errors.append(error)
        if primary is not None:
            primary.settlement_pending_holder = self.holder
            if original is None: raise primary
        return False


class _RetainedMetadataResources:
    """Stop extra source IO BEFORE the enclosing source boundary unwinds."""
    def __init__(self,epoch,tracker):
        self.epoch=epoch;self.tracker=tracker;self.scope=None

    def __enter__(self):return self

    def __exit__(self,kind,primary,traceback):
        if primary is None:return False
        scope=self.scope if self.scope is not None else getattr(primary,'metadata_path_scope',None)
        if type(scope) is MetadataPathScope and scope.tracker is self.tracker and not scope.pins_closed:
            retained=scope.round.owner.active+sum(capture.active for capture in scope.captures)
            try:self.epoch._forbid_physical_with_retained_metadata(primary,retained)
            except BaseException as secondary:
                primary.settlement_source_refusal_error=secondary
                self.epoch.stop(primary)
        return False


def _workspace(content, workspace, *, reuse=None, parsed_files=None):
    parsed = _inventory(content, _reuse=reuse, _parsed=parsed_files)
    value = parsed['objects'].get(workspace)
    rows = [row for row in parsed['objects'].values() if row['class'] == 'Workspace']
    if (parsed['problems'] or len(rows) != 1 or value is None or value['class'] != 'Workspace'
            or value['file'] != 'Workspace.xml'
            or parsed['documents']['Workspace.xml']['order'] != [{'object': workspace}]):
        raise ValueError('Complete saved/merged Workspace identity required')


def _workspace_rows(parsed):
    return {path: (nodes, tuple((identifier, row['class']) for identifier,row in objects.items()),
                   tuple(item.get('object') for item in doc['order']))
            for path, (_, _, doc, objects, nodes) in parsed.items()}


@dataclass(frozen=True, slots=True, init=False)
class _SavedWorkspace:
    """Pure XML facts for the verified baseline. No filesystem evidence."""
    reference: MappingProxyType
    rows: MappingProxyType
    workspace: str
    limits: tuple

    def __init__(self, content, workspace):
        parsed = {}
        _workspace(content, workspace, parsed_files=parsed)
        object.__setattr__(self,'reference',MappingProxyType(dict(content)))
        object.__setattr__(self,'rows',MappingProxyType(_workspace_rows(parsed)))
        object.__setattr__(self,'workspace',workspace)
        object.__setattr__(self,'limits',self.current_limits())

    @staticmethod
    def current_limits():
        return (semantics.MAX_CONTENT_FILES,semantics.MAX_CONTENT_BYTES,
                semantics.MAX_XML_NODES,semantics.MAX_XML_DEPTH)

    def require_bytes(self, saved, workspace):
        if self.limits != self.current_limits() or self.workspace != workspace or saved != self.reference:
            raise ValueError('Original saved Metadata bytes changed after baseline parsing')

    def require_overlay(self, saved, pending):
        changed = {path: raw for path,raw in pending.items() if saved.get(path) != raw}
        merged = {**saved, **pending}
        if (len(merged) > semantics.MAX_CONTENT_FILES or sum(map(len,merged.values())) > semantics.MAX_CONTENT_BYTES
                or len({fs._key(path) for path in merged}) != len(merged)):
            raise ValueError('Merged Metadata exceeds the original path or byte constraints')
        parsed = {}
        if _inventory(changed, _parsed=parsed)['problems']:
            raise ValueError('Complete saved/merged Workspace identity required')
        rows = {path: row for path,row in self.rows.items() if path not in changed}
        rows.update(_workspace_rows(parsed))
        if sum(row[0] for row in rows.values()) > semantics.MAX_XML_NODES:
            raise ValueError('Metadata XML node budget exceeded')
        identities = set()
        workspaces = []
        for path, (_, objects, _) in rows.items():
            for identifier, entity in objects:
                if identifier in identities:
                    raise ValueError('Duplicate saved/merged Metadata object GUID')
                identities.add(identifier)
                if entity == 'Workspace':
                    workspaces.append((identifier,path))
        if (workspaces != [(self.workspace,'Workspace.xml')]
                or rows['Workspace.xml'][2] != (self.workspace,)):
            raise ValueError('Complete saved/merged Workspace identity required')


def capture_settlement_sample(tracker):
    """One explicit fresh sample; never fabricates legacy observations.

    Source epoch is mandatory: physical source entry/exit observations happen
    outside the live project pins, while every original interior authority gate
    remains fresh. A process-wide read fence rejects even swallowed dispatch.
    """
    predicate = _tracker_predicate(tracker)
    tracker_type = type(tracker)
    def original_tracker_type():
        if type(tracker) is not tracker_type:
            raise ValueError('Original structural Metadata tracker type changed during sample')
    if tracker.failed:
        raise ValueError('Exact healthy original structural Metadata tracker required')
    if tracker._snapshot_binding[0] != 'bundle_v1':
        raise ValueError('Explicit independently verified bundle snapshot required')
    current, code = _SOURCE_CONTEXT
    if sources._current is not current or current.__code__ is not code:
        raise ValueError('Original source context entry changed')
    epoch = current()
    if type(epoch) is not sources.SourceEpoch or epoch.permission.journal is not tracker.journal:
        raise ValueError('Original matching physical source epoch required')
    epoch.require()
    evidence = dict(schema=_SCHEMA, complete=False, phase='identity', observations=[], guard_calls=0,
        independent_observations=1, settlement_verified=False, native_qualified=False,
        authoring_admitted=False, release_authorized=False, usable_for_apply=False)
    captures = {}; scope = None
    try:
        original = deepcopy(tracker.journal.contract)
        if new_playlist_mode_role_digest(original) != original['initialization_sha256']:
            raise ValueError('Original mode initialization contract required')
        identity = original['source_evidence']['project_identity']
        project_file = Path(identity['project_path'])
        if not project_file.is_absolute() or project_file.suffix.lower() != '.fspro' or '..' in project_file.parts:
            raise ValueError('Exact absolute original fspro required')
        with private_lineage_review() as review, ExitStack() as source_boundary:
            source_boundary.enter_context(sources.readonly_source_boundary('metadata'))
            source_boundary.enter_context(_settlement_namespace_batch(tracker, review))
            def gate():
                original_tracker_type()
                review.require(); tracker.journal._guard()
                if tracker.journal.contract != original or tracker.guard() is not True:
                    raise ValueError('Original live project/contract authority changed')
                original_tracker_type()
                evidence['guard_calls'] += 1
                review.require()
            gate()
            with _RetainedMetadataResources(epoch,tracker) as retention, MetadataPathScope(tracker,_joint_settlement=True) as scope:
                retention.scope=scope
                scope.claim(tracker)
                before = fs._read_file(project_file, {'bytes': native.MAX_CONTENT_BYTES})
                if not before['size']: raise ValueError('Original saved fspro must be nonempty')
                with _PendingPins(scope) as pending_pins:
                    first = _pending(scope.root, pending_pins, pending_pins, set())
                    gate(); evidence['phase'] = 'saved_capture'
                    captures['saved'] = native.read_private_native_tree(scope.root/'Metadata', _path_scope=scope,
                        _parallel_saved=len(tracker.baseline['saved'])>=128)
                    saved = captures['saved']['content']
                    _join_scan_content(captures['saved']['tree'], saved, layer='settlement_saved',
                        captured_tree=captures['saved']['tree'])
                    workspace_facts = tracker._saved_workspace
                    if (workspace_facts is not tracker._original_saved_workspace
                            or workspace_facts is not None and type(workspace_facts) is not _SavedWorkspace):
                        raise ValueError('Original saved Workspace computation changed')
                    if workspace_facts is None:
                        parsed_saved = {}
                        _workspace(saved, identity['workspace_id'], parsed_files=parsed_saved)
                    else:
                        workspace_facts.require_bytes(saved, identity['workspace_id'])
                    gate(); evidence['phase'] = 'pending_capture'
                    pending = {}
                    gate()
                    if first['exists']:
                        captures['pending'] = native.read_private_native_tree(scope.root/'.unsaved/Metadata', _path_scope=scope)
                        pending = captures['pending']['content']
                        _join_scan_content(captures['pending']['tree'], pending, layer='settlement_pending',
                            captured_tree=captures['pending']['tree'])
                    merged = {**saved, **pending}
                    if workspace_facts is not None:
                        workspace_facts.require_bytes(saved, identity['workspace_id'])
                        workspace_facts.require_overlay(saved, pending)
                    elif pending:
                        _workspace(merged, identity['workspace_id'], reuse=parsed_saved)
                    if _pending(scope.root, pending_pins, pending_pins, set(str(row['path']) for row in pending_pins.callbacks)) != first:
                        raise ValueError('Original pending namespace changed during sample')
                    # Recheck BOTH complete captured trees after the other layer
                    # and guard callbacks. No separate scan/bytes identity ABA.
                    for capture in captures.values():
                        fs._recheck_tree(capture['tree'], _parallel_plain_files=True)
                    gate(); evidence['phase'] = 'final_identity'
                    if fs._read_file(project_file, {'bytes': native.MAX_CONTENT_BYTES}) != before:
                        raise ValueError('Original fspro identity/bytes changed during sample')
                    gate()
                    for capture in captures.values():
                        fs._recheck_tree(capture['tree'], _parallel_plain_files=True)
                # Known closure of pending children is required before scope
                # release; an unknown child retains all ancestor pins.
                scope.release_project()
                evidence['phase'] = 'independent_snapshot'
                if tracker._saved_snapshot() != tracker.baseline['saved']:
                    raise ValueError('Original independent saved snapshot changed')
            original_tracker_type()
            for key, value in (('saved', saved), ('saved_directories', captures['saved']['tree']['directories']),
                               ('project_file_observation', before)):
                if value != tracker.baseline[key]: raise ValueError('Original saved/project baseline changed')
            saved_dirs = captures['saved']['tree']['directories']
            pending_dirs = [] if 'pending' not in captures else captures['pending']['tree']['directories']
            # Membership is stage-specific. Full semantic verification still
            # belongs to the original observe loop, not this read-only proof.
            predicate(tracker,dict(pending=pending,pending_directories=pending_dirs))
            row = dict(saved_hex=_encoded(saved), pending_hex=_encoded(pending),
                saved_tree=captures['saved']['tree'], pending_tree=None if 'pending' not in captures else captures['pending']['tree'],
                saved_directories=saved_dirs, pending_directories=pending_dirs)
            evidence['observations'].append(row)
            review.require()
            # Close THIS source boundary while the dispatch fence STILL holds.
            # A caller's outer read boundary remains provisional, never a new
            # source/authoring grant. Recheck all resources owned by this call.
            evidence['phase'] = 'post_owned_close'
            source_boundary.close()
            original_tracker_type()
            evidence['outer_source_verification_pending'] = epoch.boundary is not None
            if fs._read_file(project_file, {'bytes': native.MAX_CONTENT_BYTES}) != before:
                raise ValueError('Original fspro changed after complete resource closure')
            for capture in captures.values():
                fs._recheck_tree(capture['tree'], _parallel_plain_files=True)
            review.require()
            original_tracker_type()
        evidence.update(complete=True, phase='complete')
        return dict(saved=saved, pending=pending, merged=merged, saved_directories=saved_dirs,
            pending_directories=pending_dirs, project_identity=identity, project_file_observation=before,
            evidence=evidence, evidence_sha256=fs._hash(evidence))
    except BaseException as error:
        tracker.failed = True
        if all(prior is not error for prior in tracker.raw_errors): tracker.raw_errors.append(error)
        evidence.update(error=dict(type=type(error).__name__, message=str(error)), complete=False)
        error.settlement_sample_captures = captures
        error.settlement_sample_scope = scope
        try:
            retain_failure_details(error, settlement_sample_failure=dict(**evidence,
                state_uncertain=True, project_writes_performed=False, writes_may_have_applied=False,
                captured_hex={layer: _encoded(capture['content']) for layer, capture in captures.items()},
                captured_trees={layer: capture['tree'] for layer, capture in captures.items()}))
        except BaseException as secondary: error.settlement_sample_diagnostic_error = secondary
        raise
