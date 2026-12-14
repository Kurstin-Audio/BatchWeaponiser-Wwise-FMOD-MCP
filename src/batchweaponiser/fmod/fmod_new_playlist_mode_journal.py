"""Exclusive verified tool-state records, NOT a mode owner or SDK/Token gate.

The original owner allocates the disjoint plan directory and binds the expected
contract digest outside these records. No supplied on-disk record is adopted.
Publishing evidence never authorizes authoring, ACK, recovery or lease release.
"""
from copy import deepcopy
import json
from types import FunctionType
from pathlib import Path
from batchweaponiser.fmod.fmod_adapter import derive_project_key
from batchweaponiser.fmod.fmod_state import ProjectState,_require_safe_id
from batchweaponiser.fmod.fmod_source_sync import _root,_chain
from batchweaponiser.fmod.fmod_event_reference_journal import _pinned_directory
from batchweaponiser.fmod.fmod_complete_report import write_complete_report,read_complete_report
from batchweaponiser.fmod.fmod_new_playlist_modes import new_playlist_mode_role_digest
from batchweaponiser.fmod.fmod_scalars import _json
from batchweaponiser.fmod.fmod_ascii_record_compare import _ascii_record_differs
from batchweaponiser.fmod import fmod_record_semantics as _record_semantics

_SEMANTIC_API=(_record_semantics.functions,_record_semantics.functions.__code__)
_SEMANTIC_COMPARE=(_record_semantics.matches_record,_record_semantics.matches_record.__code__)

STAGES=frozenset({'initializer_intent','journal_prepare','journal_verified','field_attempt','transport_report',
    'field_observed','failure','final_held','metadata_prepare','metadata_observed','metadata_final','creation_preservation',
    'event_birth_intent','event_birth_observed','event_placement_prepared','event_placement_observed','track_birth_intent','track_birth_observed',
    'container_birth_intent','container_birth_observed'})
STAGES=STAGES|{'creation_metadata_join','creation_chain_held'}
STAGES=STAGES|{'creation_source_observation','source_observation_failure'}
STAGES=STAGES|{'playlist_sound_prepared','playlist_sound_observed','playlist_sound_held'}
STAGES=STAGES|{'playlist_weight_prepared','playlist_weight_observed','playlist_weight_held'}


class NewPlaylistModeJournal:
    def __init__(self,state,contract,*,expected_initialization_sha256,_canonical_sources=None,
                 _canonical_source_origin=None):
        if _canonical_source_origin is not None and _canonical_sources is None:
            raise ValueError('Explicit canonical storage required for independent archive source binding')
        if (type(state) is not ProjectState or type(contract) is not dict
                or contract.get('kind')!='planned_new_playlist_mode_roles'
                or contract.get('initialization_sha256')!=expected_initialization_sha256
                or new_playlist_mode_role_digest(contract)!=expected_initialization_sha256):
            raise ValueError('Original state and independently bound mode initialization digest required')
        self.contract=deepcopy(contract);self.expected=expected_initialization_sha256
        self._original_contract_bytes=_json(self.contract)
        self._original_expected=expected_initialization_sha256
        self._original_digest_function=new_playlist_mode_role_digest;self._original_json_function=_json
        self._original_ascii_comparison=(_ascii_record_differs,_ascii_record_differs.__code__)
        identity=self.contract['source_evidence']['project_identity']
        if state.project_key!=derive_project_key(identity['workspace_id'],identity['project_path']):
            raise ValueError('Mode journal state belongs to another project')
        plan_id=self.contract['creation_plan']['id'];_require_safe_id(plan_id,'plan id')
        self.directory=_root(str(state.plan_dir(plan_id)))
        root=_root(str(state.root));project=_root(str(Path(identity['project_path']).parent))
        if (self.directory==root or root not in self.directory.parents
                or root==project or root in project.parents or project in root.parents):
            raise ValueError('Mode journal requires an already allocated disjoint tool plan directory')
        self._original_chain=_chain(self.directory);self.receipts=[];self.serial=0;self.failed=False;self.raw_errors=[]
        from batchweaponiser.fmod.fmod_receipt_checkpoint import _journal_namespace
        self._original_namespace_entry=(_journal_namespace,_journal_namespace.__code__)
        if _canonical_sources is not None:
            from batchweaponiser.fmod import fmod_canonical_receipt_store as canonical
            backing=NewPlaylistModeJournal(state,contract,expected_initialization_sha256=expected_initialization_sha256)
            store=canonical.CanonicalReceiptStore(backing,state=state,
                expected_initialization_sha256=expected_initialization_sha256,expected_sources=_canonical_sources,
                expected_source_origin=_canonical_source_origin)
            self._canonical_store=(store,canonical.require_implementation,canonical.require_implementation.__code__)

    def _canonical(self):
        """Explicit private storage only, NOT original permission admission."""
        if '_canonical_store' not in vars(self):return None
        try:return NewPlaylistModeJournal._canonical_current(self)
        except BaseException as error:
            self.failed=True
            if type(self.raw_errors) is list and all(old is not error for old in self.raw_errors):self.raw_errors.append(error)
            error.canonical_journal_owner=self
            raise

    def _canonical_current(self):
        from batchweaponiser.fmod import fmod_canonical_receipt_store as canonical
        binding=self._canonical_store
        if (type(binding) is not tuple or len(binding)!=3 or self.failed is not False
                or type(self.raw_errors) is not list or self.raw_errors
                or canonical.require_implementation is not binding[1] or binding[1].__code__ is not binding[2]):
            raise ValueError('Original canonical journal binding required')
        binding[1]()
        store=binding[0]
        if (type(store) is not canonical.CanonicalReceiptStore or store.directory!=self.directory
                or store.owner.expected!=self.expected
                or store.owner._original_contract_bytes!=self._original_contract_bytes):
            raise ValueError('Canonical journal crosses original plan/state/context')
        canonical.CanonicalReceiptStore.check_binding(store)
        rows=store.root[5]
        if (type(self.receipts) is not list or len(self.receipts)!=len(rows)
                or type(self.serial) is not int or self.serial!=len(rows)):
            raise ValueError('Original canonical journal receipt list required')
        for receipt,row in zip(self.receipts,rows):
            if (type(receipt) is not dict or any(type(key) is not str for key in receipt)
                    or set(receipt)!={'format','context_sha256','sequence','sha256'}
                    or type(receipt['sequence']) is not int
                    or any(type(receipt[key]) is not str for key in ('format','context_sha256','sha256'))):
                raise ValueError('Exact canonical logical receipt literals required')
            # Compare every live typed field in order against the independently
            # validated immutable root. Do not allocate a second complete list
            # of dicts at each read, or trust receipt/list identity as a cache.
            if (receipt['format']!='physical_canonical_receipts_v2_candidate'
                    or receipt['context_sha256']!=store.context
                    or receipt['sequence']!=row[1] or receipt['sha256']!=row[4]):
                raise ValueError('Canonical journal complete ordered receipt set changed')
        return store

    def _guard(self):
        from batchweaponiser.fmod.fmod_receipt_checkpoint import _journal_namespace
        entry=self._original_namespace_entry
        if (type(entry) is not tuple or len(entry)!=2 or type(_journal_namespace) is not FunctionType
                or _journal_namespace is not entry[0] or _journal_namespace.__code__ is not entry[1]):
            self.failed=True
            raise ValueError('Original mode journal namespace entry changed')
        if not _journal_namespace(self) and _chain(self.directory)!=self._original_chain:
            raise ValueError('Original mode journal directory identity changed')
        # Initial digest validated the entire original contract. Exact live
        # canonical bytes and pinned expected/function identities imply that
        # same digest; no live receipt/source/lease read is cached or omitted.
        if (new_playlist_mode_role_digest is not self._original_digest_function or _json is not self._original_json_function
                or self.expected!=self._original_expected or _json(self.contract)!=self._original_contract_bytes):
            raise ValueError('Original mode journal contract changed')
        comparison=self._original_ascii_comparison
        if (type(comparison) is not tuple or len(comparison)!=2
                or _ascii_record_differs is not comparison[0]
                or _ascii_record_differs.__code__ is not comparison[1]):
            raise ValueError('Original journal ASCII comparison implementation changed')
        if '_canonical_store' in vars(self):self._canonical()

    def append(self,stage,value,*,_bounded_readback=False):
        if type(_bounded_readback) is not bool:raise ValueError('Exact private journal readback selection required')
        if self.failed:raise ValueError('Failed mode journal cannot publish successful continuation')
        if stage not in STAGES:raise ValueError('Unknown fixed mode journal stage')
        if '_canonical_store' in vars(self):
            try:
                self._guard();store=self._canonical()
                logical=store.append_auto(stage,deepcopy(value))
                receipt=dict(format=logical[0],context_sha256=logical[1],sequence=logical[2],sha256=logical[3])
                self.receipts.append(deepcopy(receipt));self.serial+=1;self._guard()
                return deepcopy(receipt)
            except BaseException as exc:
                self.failed=True;self.raw_errors.append(exc)
                exc.mode_journal_failure=dict(stage=stage,receipt_verified=False,
                    canonical_storage=True,authoring_authorized=False,original_error_retained=True)
                raise
        index=self.serial;self.serial+=1  # Never reuse a failed/partial publication path.
        path=self.directory/f'new-mode-{index:04d}.json'
        try:
            self._guard()
            record=dict(schema=1,kind='new_playlist_mode_journal',sequence=index,stage=stage,
                initialization_sha256=self.expected,project_identity=deepcopy(self.contract['source_evidence']['project_identity']),
                evidence=deepcopy(value),authoring_authorized=False,native_qualified=False,public_execution_qualified=False)
            with _pinned_directory(self.directory):
                self._guard()
                receipt=(write_complete_report(path,record,_bounded_readback=True) if _bounded_readback
                         else write_complete_report(path,record))
                if _bounded_readback and 'format' in receipt:
                    matches=read_complete_report(receipt,_expected_bytes=_json(record).encode('ascii')) is True
                else:matches=read_complete_report(receipt)==_json(record).encode('ascii')
                if not matches:
                    raise ValueError('Complete original mode journal receipt failed readback')
                self._guard()
            self._guard();self.receipts.append(deepcopy(receipt));return deepcopy(receipt)
        except BaseException as exc:
            self.failed=True;self.raw_errors.append(exc)
            try:partial_exists=path.exists()
            except BaseException as observation_error:
                partial_exists=None;self.raw_errors.append(observation_error)
            exc.mode_journal_failure=dict(path=str(path),sequence=index,stage=stage,receipt_verified=False,
                state_writes_may_have_applied=partial_exists is not False,partial_path_exists=partial_exists,
                authoring_authorized=False,
                original_error_retained=True)
            raise

    def verify(self,receipt,*,stage,value,_bounded_semantics=False):
        if self.failed:raise ValueError('Failed mode journal cannot verify successful continuation')
        try:
            if type(_bounded_semantics) is not bool or _bounded_semantics and stage!='creation_source_observation':
                raise ValueError('Exact private source-publication semantic selection required')
            if '_canonical_store' in vars(self):
                # Same complete original semantics; the checkpoint router
                # supplies bytes from the bound current view, never Store's
                # standalone helper which mutates diagnostic operations.
                return self._verify_original(receipt,stage=stage,value=value,
                    _bounded_semantics=_bounded_semantics)
            return (self._verify_original(receipt,stage=stage,value=value,_bounded_semantics=True) if _bounded_semantics
                    else self._verify_original(receipt,stage=stage,value=value))
        except BaseException as exc:
            self.failed=True;self.raw_errors.append(exc)
            exc.mode_journal_failure=dict(stage=stage,receipt_verified=False,
                authoring_authorized=False,original_error_retained=True)
            raise

    def _verify_original(self,receipt,*,stage,value,_bounded_semantics=False):
        if receipt not in self.receipts:raise ValueError('Only original independently retained mode journal receipts may be verified')
        from batchweaponiser.fmod.fmod_receipt_checkpoint import read_original_receipt
        self._guard()
        compare=None
        if _bounded_semantics:
            entry,code=_SEMANTIC_API
            if _record_semantics.functions is not entry or entry.__code__ is not code:
                raise ValueError('Original source-publication semantic API changed')
            compare=entry()
            if compare is not _SEMANTIC_COMPARE[0] or compare.__code__ is not _SEMANTIC_COMPARE[1]:
                raise ValueError('Original source-publication semantic comparison changed')
        raw=read_original_receipt(self,receipt)
        if compare is None:record=json.loads(raw.decode('ascii'))
        # Canonical serialization below reads the entire live expected value.
        # No callback/await or cached mutable value: cloning first duplicates
        # large evidence without adding a byte or semantic comparison.
        expected=dict(schema=1,kind='new_playlist_mode_journal',sequence=self.receipts.index(receipt),stage=stage,
            initialization_sha256=self.expected,project_identity=self.contract['source_evidence']['project_identity'],
            evidence=value,authoring_authorized=False,native_qualified=False,public_execution_qualified=False)
        matches=(compare(raw,expected) if compare is not None
                 else not (_ascii_record_differs(raw,_json(expected)) or record!=expected))
        if not matches:
            raise ValueError('Mode journal record differs from the complete original requested evidence')
        # The full byte and semantic comparisons have consumed these temporary
        # containers. Do not retain a second decoded evidence tree during the
        # exit guard's source/namespace work. Keep raw for complete failure
        # evidence if that guard refuses; caller value/receipt are untouched.
        del expected
        if compare is None:
            del record
        self._guard();return True
