"""Original completed weight lineage, not native/public ownership admission."""
from copy import deepcopy
from contextlib import nullcontext
from batchweaponiser.fmod.fmod_scalars import _json
from batchweaponiser.fmod.fmod_new_playlist_member import review_new_playlist_member_step
from batchweaponiser.fmod.fmod_new_playlist_weight_coordinator import NewPlaylistWeightCoordinator
from batchweaponiser.fmod.fmod_new_playlist_weight_metadata_io import NewPlaylistWeightMetadataTracker
from batchweaponiser.fmod.fmod_new_playlist_mode_metadata_io import NewPlaylistModeMetadataTracker
from batchweaponiser.fmod.fmod_lineage_obligations import defer_original_parent,UNHANDLED
from batchweaponiser.fmod.fmod_core import retain_failure_details
from batchweaponiser.fmod import fmod_completed_weight_records as published
from batchweaponiser.fmod.fmod_bounded_source_epoch import readonly_source_boundary

_PUBLISHED_ENTRY=published.functions,published.functions.__code__
_PUBLISHED_CLASS=published.CompletedWeightRecords

LAYERS=('saved','pending','merged','saved_directories','pending_directories','project_file_observation','project_identity')


class NewPlaylistWeightHandoff:
    def __init__(self,owner,*,_published_records=False):
        if type(_published_records) is not bool:raise ValueError('Exact private weight publication selection required')
        if (type(owner) is not NewPlaylistWeightCoordinator or owner.failed or not owner.attempted
                or owner._completion is None or owner._handoff is not None):
            raise ValueError('Original completed unissued weight owner required')
        self._owner=owner;self._permission=owner.permission;self._journal=owner.journal
        self._completion=owner._completion
        if not _published_records and type(owner._records) is _PUBLISHED_CLASS:
            raise ValueError('Published owner records require explicit paired selection')
        self._records=None if _published_records else deepcopy(owner._records)
        self._owned=deepcopy(owner.owned);self._entries=deepcopy(owner.entries);self._weights=deepcopy(owner.weights)
        self._claimant=None;self._mode_metadata=None;self._metadata_binding=None
        self.failed=False;self.raw_errors=[]
        if _published_records:
            try:
                if type(_PUBLISHED_ENTRY) is not tuple or len(_PUBLISHED_ENTRY)!=2:
                    raise ValueError('Original completed weight publication API changed')
                entry,code=_PUBLISHED_ENTRY
                if published.functions is not entry or entry.__code__ is not code:
                    raise ValueError('Original completed weight publication API changed')
                entry()[0](self)
            except BaseException as error:
                self.failed=True;owner.failed=True;self.raw_errors.append(error)
                if not any(value is error for value in owner.raw_errors):owner.raw_errors.append(error)
                error.new_playlist_weight_handoff=self;error.new_playlist_weight_coordinator=owner
                current=object.__getattribute__(owner,'__dict__')
                error.weight_record_publication_failure=dict(phase='private_record_publication',
                    original_records_json=current.get('_records_binding') if type(current.get('_records_binding')) is str else None,
                    original_completion_json=current.get('_completion') if type(current.get('_completion')) is str else None,
                    authoring_authorized=False,release_authorized=False,owner_stopped=True,
                    project_writes_performed_by_publication=False,writes_may_have_applied=True,state_uncertain=True)
                try:retain_failure_details(error,weight_record_publication_failure=error.weight_record_publication_failure)
                except BaseException as diagnostic:
                    self.raw_errors.append(diagnostic);error.weight_record_publication_diagnostic_error=diagnostic
                raise
        self.require(owner.permission)

    def owned(self,permission):
        self.require(permission);return deepcopy(self._owned)

    def require(self,permission,owned=None,*,claimant=None,metadata=None):
        context=readonly_source_boundary('handoff')
        if type(context) is nullcontext:return self._require_original(permission,owned,claimant=claimant,metadata=metadata)
        try:
            with context:
                return self._require_original(permission,owned,claimant=claimant,metadata=metadata)
        except BaseException as error:
            self.failed=True
            if not any(old is error for old in self.raw_errors):self.raw_errors.append(error)
            error.new_playlist_weight_handoff=self
            raise

    def _require_original(self,permission,owned=None,*,claimant=None,metadata=None):
        deferred=defer_original_parent(self,'weight_handoff',permission,owned=owned,claimant=claimant,metadata=metadata)
        if deferred is not UNHANDLED:return deferred
        if self.failed:raise ValueError('Failed original weight handoff cannot continue')
        try:
            owner=self._owner
            selected=type(self._records) is _PUBLISHED_CLASS or type(owner._records) is _PUBLISHED_CLASS
            api=None;publication=None;decoded=None
            if selected:
                if type(_PUBLISHED_ENTRY) is not tuple or len(_PUBLISHED_ENTRY)!=2:
                    raise ValueError('Original completed weight publication API changed')
                entry,code=_PUBLISHED_ENTRY
                if published.functions is not entry or entry.__code__ is not code:
                    raise ValueError('Original completed weight publication API changed')
                api=entry();publication=api[1](self)
            def rows():return decoded if selected else self._records
            def pins():
                if selected:
                    now=api[1](self)
                    if any(left is not right for left,right in zip(publication,now)):
                        raise ValueError('Published weight identity changed during original proof')
                if (permission is not self._permission or owner.permission is not permission or owner.journal is not self._journal
                        or permission.journal is not self._journal
                        or owner.failed or not owner.attempted or owner._completion!=self._completion
                        or _json(owner.report)!=self._completion or owner.report.get('ok') is not True
                        or (api[2](self) if selected else _json(owner._records))!=owner._records_binding
                        or (api[2](self) if selected else _json(self._records))!=owner._records_binding
                        or _json(owner.owned)!=_json(self._owned) or _json(owner.entries)!=_json(self._entries)
                        or _json(owner.weights)!=_json(self._weights)):
                    raise ValueError('Original weight completion/permission/mapping changed')
                if owned is not None and _json(owned)!=_json(self._owned):raise ValueError('Mode roles differ from original weights')
            pins();owner._guard();pins()
            if selected:decoded=api[3](self)
            for stage,receipt,value in rows():self._journal.verify(receipt,stage=stage,value=value)
            observed=[v for stage,_,v in rows() if stage=='playlist_weight_observed']
            prepared=[(receipt,value) for stage,receipt,value in rows() if stage=='playlist_weight_prepared']
            if not self._entries or len(observed)!=len(self._entries)*4 or len(self._weights)!=len(self._entries):
                raise ValueError('All original weight step observations required')
            if len(prepared)!=len(observed):raise ValueError('All original write-before-intent receipts required')
            previous=owner.member._owner.previous
            for index,value in enumerate(observed):
                record=value['observed'];entry=record['entry'];item=self._entries[index//4]
                expected=dict(initialization_sha256=self._journal.expected,operation_id=owner.operation_id,
                    sequence=index,entry_index=index//4,step=('create_weight','attach_weight','link_weight','set_percentage')[index%4],
                    container_id=self._owned['container_id'],sound_id=item['sound_id'],sound_ref=item['sound_ref'],
                    weight_id=None if index%4==0 else self._weights[index//4],percentage=item['percentage'])
                if (type(entry) is not dict or set(entry)!=set(expected)|{'before'}
                        or any(_json(entry[k])!=_json(v) for k,v in expected.items())
                        or _json(record['before'])!=_json(previous) or _json(entry['before'])!=_json(previous)):
                    raise ValueError('Original weight step intent/prefix changed')
                receipt,intent=prepared[index]
                if _json(intent)!=_json(entry) or value.get('receipt')!=receipt:
                    raise ValueError('Original prepared intent differs from observed receipt')
                if self._journal.receipts.index(receipt)>=self._journal.receipts.index(next(r for stage,r,v in rows() if stage=='playlist_weight_observed' and v is value)):
                    raise ValueError('Original intent must precede observation')
                proof=review_new_playlist_member_step(record['before'],record['after'],step=entry['step'],
                    container_id=self._owned['container_id'],sound_id=item['sound_id'],weight_id=self._weights[index//4],percentage=item['percentage'])
                if _json(value['independent'])!=_json(proof) or _json(record['created_records'])!=_json(proof['created_records']):
                    raise ValueError('Original weight independent proof changed')
                previous=record['after']
            if _json(owner.previous)!=_json(previous):raise ValueError('Original final weight capture changed')
            metadata_pins=None
            if metadata is not None:
                prior=owner.metadata
                if (type(prior) is not NewPlaylistWeightMetadataTracker or prior.failed or prior.weight_pending is not None
                        or prior.weight_sequence!=len(self._entries)*4 or len(prior.weight_roles)!=len(self._entries)
                        or type(metadata) is not NewPlaylistModeMetadataTracker or metadata.failed
                        or prior.journal is not self._journal or metadata.journal is not self._journal
                        or metadata._snapshot!=prior._snapshot or any(metadata.baseline[k]!=prior.expected[k] for k in LAYERS)):
                    raise ValueError('Original weight-to-mode Metadata lineage required')
                prior._roles()
                roles=[dict(container_id=self._owned['container_id'],sound_id=item['sound_id'],weight_id=weight,percentage=item['percentage'])
                    for item,weight in zip(self._entries,self._weights)]
                if _json(prior.weight_roles)!=_json(roles):raise ValueError('Original weight Metadata roles changed')
                # These layer maps intentionally retain raw bytes (including
                # opaque files). Preserve and compare them; never JSON-coerce.
                binding=deepcopy((metadata.baseline,metadata._snapshot,prior.expected,prior.weight_roles))
                if self._mode_metadata is None:self._mode_metadata=metadata;self._metadata_binding=binding
                if self._mode_metadata is not metadata or self._metadata_binding!=binding:raise ValueError('Original mode Metadata identity/baseline changed')
                metadata_pins=(prior,binding)
            if claimant is not None:
                if self._claimant is not None and self._claimant is not claimant:raise ValueError('Original weight handoff already claimed')
                self._claimant=claimant
            owner._guard();pins()
            # The final live authority callback may change on-disk receipts.
            # Never continue using the earlier disk observation after it.
            if selected:decoded=api[3](self)
            for stage,receipt,value in rows():self._journal.verify(receipt,stage=stage,value=value)
            if selected:pins()
            if _json(owner.previous)!=_json(previous):raise ValueError('Original weights changed during authority check')
            if metadata_pins is not None:
                prior,binding=metadata_pins
                if (owner.metadata is not prior or prior.failed or metadata.failed or prior.weight_pending is not None
                        or prior.weight_sequence!=len(self._entries)*4 or prior.journal is not self._journal
                        or metadata.journal is not self._journal
                        or (metadata.baseline,metadata._snapshot,prior.expected,prior.weight_roles)!=binding):
                    raise ValueError('Original Metadata lineage changed during authority check')
                prior._roles()
            return True
        except BaseException as error:
            self.failed=True;self.raw_errors.append(error);error.new_playlist_weight_handoff=self
            if 'selected' in locals() and selected:
                current=object.__getattribute__(owner,'__dict__')
                original=(publication[2][1] if publication is not None else
                    current.get('_records_binding') if type(current.get('_records_binding')) is str else None)
                detail=dict(phase='completed_weight_record_proof',original_records_json=original,
                    original_completion_json=current.get('_completion') if type(current.get('_completion')) is str else None,
                    writes_may_have_applied=True,state_uncertain=True,authoring_authorized=False,release_authorized=False)
                try:retain_failure_details(error,weight_record_read_failure=detail)
                except BaseException as diagnostic:
                    self.raw_errors.append(diagnostic);error.weight_record_read_diagnostic_error=diagnostic
            raise
