"""Private original-component assembly; not native/public write admission.

No permission mint/spend, lease acquisition/release, deployment or SDK factory.
The future native owner must still qualify transport, creation prefix, complete
capacity and process identity before invoking this source-only assembly.
"""
from copy import deepcopy
from batchweaponiser.fmod.fmod_new_playlist_mode_permission import NewPlaylistModePermissionGuard
from batchweaponiser.fmod.fmod_new_playlist_mode_metadata_io import NewPlaylistModeMetadataTracker
from batchweaponiser.fmod.fmod_new_playlist_mode_receiver import NewPlaylistModeReportReceiver
from batchweaponiser.fmod.fmod_new_playlist_mode_coordinator import NewPlaylistModeCoordinator
from batchweaponiser.fmod.fmod_lineage_obligations import UNHANDLED


class NewPlaylistModeOwner:
    def __init__(self,permission,metadata,transport,*,live_guard,birth=None,container=None,
                 _readonly_report_verification=False):
        if type(_readonly_report_verification) is not bool:
            raise ValueError('Exact private report verification selection required')
        if (type(permission) is not NewPlaylistModePermissionGuard or permission.failed
                or type(metadata) is not NewPlaylistModeMetadataTracker or metadata.failed
                or metadata.journal is not permission.journal or not callable(live_guard)):
            raise ValueError('Exact original consumed permission and typed Metadata journal required')
        self.permission=permission;self.metadata=metadata;self.transport=transport
        self.live_guard=live_guard;self.attempted=False;self.failed=False;self.raw_errors=[]
        self._original=(permission,metadata,transport,live_guard,permission.journal)
        contract=permission.journal.contract;owned=metadata.owned
        if (type(owned) is not dict or owned.get('event_ref')!=contract['event_ref']
                or owned.get('container_ref')!=contract['container_ref']
                or owned.get('track_ref')!=contract['target_roles']['track']
                or owned.get('entity')!='MultiSound' or owned.get('causal_original') is not True):
            raise ValueError('Original Metadata target roles differ from consumed mode permission')
        self._owned=deepcopy(owned);self._metadata_guard=metadata.guard
        if birth is not None and container is not None:raise ValueError('Use one original creation handoff, not two claimants')
        if birth is not None:
            from batchweaponiser.fmod.fmod_event_birth_coordinator import EventBirthHandoff
            if type(birth) is not EventBirthHandoff:raise ValueError('Original typed Event birth handoff required')
            birth.require(permission,metadata.owned,claimant=self)
        self.birth=birth;self._birth=birth
        if container is not None:
            from batchweaponiser.fmod.fmod_new_multisound_coordinator import NewMultiSoundHandoff
            from batchweaponiser.fmod.fmod_new_playlist_sound_coordinator import NewPlaylistSoundHandoff
            from batchweaponiser.fmod.fmod_new_playlist_weight_handoff import NewPlaylistWeightHandoff
            if type(container) not in (NewMultiSoundHandoff,NewPlaylistSoundHandoff,NewPlaylistWeightHandoff):
                raise ValueError('Original typed container/member/weight handoff required')
            container.require(permission,metadata.owned,claimant=self,metadata=metadata)
        self.container=container;self._container=container
        self.receiver=NewPlaylistModeReportReceiver(permission.journal,transport,guard=self._guard)
        if _readonly_report_verification:
            self._readonly_report_verification=True
            self.receiver._readonly_report_verification=True
        self.coordinator=NewPlaylistModeCoordinator(permission.journal,self.receiver,
            guard=self._guard,metadata=metadata)
        self._receiver=self.receiver;self._coordinator=self.coordinator
        self._guard()

    def _guard(self):
        from batchweaponiser.fmod.fmod_receipt_checkpoint import receipt_checkpoint
        try:
            select,code=_MODE_AUTO_REVIEW_IMPLEMENTATION
            if _try_bound_mode_review is not select or select.__code__ is not code:
                raise ValueError('Original bound-mode review selection changed')
            reviewed=select(self)
            if reviewed is not UNHANDLED:return reviewed
            with receipt_checkpoint(self._original[4]):return self._guard_original()
        except BaseException as exc:
            self.failed=True
            if not any(value is exc for value in self.raw_errors):self.raw_errors.append(exc)
            for handoff in (self._birth,self._container):
                if handoff is not None and handoff._claimant is self:
                    handoff.failed=True
                    if not any(value is exc for value in handoff.raw_errors):handoff.raw_errors.append(exc)
            exc.mode_owner=self;raise

    def _guard_original(self):
        if self.failed:raise ValueError('Failed original mode owner cannot continue')
        try:
            permission,metadata,transport,live_guard,journal=self._original
            def unchanged():
                if (self.failed or self.permission is not permission or self.metadata is not metadata
                    or self.transport is not transport or self.live_guard is not live_guard
                    or self.birth is not self._birth or self.container is not self._container
                    or permission.journal is not journal or metadata.journal is not journal
                    or metadata.owned!=self._owned or metadata.guard is not self._metadata_guard
                    or metadata.failed or journal.failed or self.receiver is not self._receiver
                    or self.coordinator is not self._coordinator
                    or self.receiver.transport is not transport or self.receiver.journal is not journal
                    or self.coordinator.journal is not journal or self.coordinator.port is not self.receiver
                    or self.coordinator.metadata is not metadata
                    or self.receiver.guard!=self._guard or self.coordinator.guard!=self._guard):
                    raise ValueError('Original mode owner component identity changed')
            unchanged()
            permission()
            if self.birth is not None:self.birth.require(permission,metadata.owned,claimant=self)
            if self.container is not None:self.container.require(permission,metadata.owned,claimant=self,metadata=metadata)
            if live_guard() is not True:raise ValueError('Original live project/creation-prefix guard unavailable')
            # Live probes may revoke permission; never dispatch on the prior observation.
            permission()
            unchanged()
            # The live probe can also change the original birth journal. Recheck
            # its held receipt after the probe, immediately before continuation.
            if self.birth is not self._birth:raise ValueError('Original mode owner birth identity changed')
            if self._birth is not None:self._birth.require(permission,metadata.owned,claimant=self)
            if self._container is not None:self._container.require(permission,metadata.owned,claimant=self,metadata=metadata)
            unchanged()
            return True
        except BaseException as exc:
            self.failed=True;self.raw_errors.append(exc);exc.mode_owner=self
            raise

    def run(self):
        if self.attempted or self.failed:raise ValueError('Original mode owner cannot replay or continue')
        self.attempted=True
        try:
            self._guard()
            result=self.coordinator.run()
            before=self.metadata.final()
            self._guard()
            if self.metadata.final()!=before:raise ValueError('Mode Metadata changed after final owner authority guard')
            result['owner_components_bound']=True
            result['container_handoff_bound']=self.container is not None
            result['whole_owner_capacity_qualified']=False
            result['creation_prefix_qualified']=False
            return result
        except BaseException as exc:
            self.failed=True
            scope=getattr(exc,'published_receipt_scope',None)
            resources_uncertain=type(scope) is dict and scope.get('resource_state_uncertain') is True
            self.coordinator.report.update(ok=False,
                state_uncertain=self.coordinator.report['state_uncertain']
                    or self.coordinator.report['writes_may_have_applied'] or resources_uncertain,
                release_authorized=False)
            if not any(error is exc for error in self.raw_errors):self.raw_errors.append(exc)
            exc.mode_owner=self
            raise


def _try_bound_mode_review(owner):
    """Linear ORIGINAL local validators only for an already-bound mode owner.

    Eligibility is not authority. The selected round freshly reads the complete
    Token/source/lease and receipts, seals memory and closes its own resources.
    Never adopt a claim, borrow a pool, cache permission or fall back on failure.
    """
    from batchweaponiser.fmod.fmod_lineage_obligations import ACTIVE
    if ACTIVE.get() is not None:return UNHANDLED
    if type(owner) is not NewPlaylistModeOwner:return UNHANDLED
    fields=object.__getattribute__(owner,'__dict__')
    if type(fields) is not dict:raise ValueError('Original literal mode owner storage required')
    selected_namespace='_readonly_report_verification' in fields
    if selected_namespace and fields['_readonly_report_verification'] is not True:
        raise ValueError('Exact original private read-only namespace selection required')
    from batchweaponiser.fmod.fmod_new_multisound_coordinator import NewMultiSoundHandoff
    from batchweaponiser.fmod.fmod_new_playlist_sound_coordinator import NewPlaylistSoundHandoff
    from batchweaponiser.fmod.fmod_new_playlist_weight_handoff import NewPlaylistWeightHandoff
    container=fields.get('container');permission=fields.get('permission');metadata=fields.get('metadata')
    if (fields.get('failed') is not False or fields.get('birth') is not None
            or fields.get('_birth') is not None or fields.get('_container') is not container
            or type(container) not in (NewMultiSoundHandoff,NewPlaylistSoundHandoff,NewPlaylistWeightHandoff)
            or type(permission) is not NewPlaylistModePermissionGuard
            or type(metadata) is not NewPlaylistModeMetadataTracker):
        return UNHANDLED
    bound=object.__getattribute__(container,'__dict__')
    if type(bound) is not dict:raise ValueError('Original literal mode container storage required')
    if (bound.get('failed') is not False or bound.get('_claimant') is not owner
            or bound.get('_mode_metadata') is not metadata or bound.get('_permission') is not permission
            or bound.get('_journal') is not permission.journal or metadata.journal is not permission.journal):
        return UNHANDLED
    if type(container) is NewPlaylistWeightHandoff:
        from batchweaponiser.fmod.fmod_member_binding_snapshot import _fields
        from batchweaponiser.fmod.fmod_new_playlist_weight_coordinator import NewPlaylistWeightCoordinator
        from batchweaponiser.fmod.fmod_new_playlist_weight_metadata_io import NewPlaylistWeightMetadataTracker
        weight=bound.get('_owner')
        if type(weight) is not NewPlaylistWeightCoordinator:return UNHANDLED
        current=_fields(weight,NewPlaylistWeightCoordinator);prior=current.get('metadata')
        if (current.get('failed') is not False or current.get('attempted') is not True
                or current.get('_guard_active',False) is not False or current.get('_handoff') is not container
                or current.get('_completion') is None or current.get('permission') is not permission
                or current.get('journal') is not permission.journal or bound.get('_metadata_binding') is None
                or type(prior) is not NewPlaylistWeightMetadataTracker):
            return UNHANDLED
        prior_fields=_fields(prior,NewPlaylistWeightMetadataTracker)
        if prior_fields.get('failed') is not False or prior_fields.get('journal') is not permission.journal:
            return UNHANDLED
    from batchweaponiser.fmod.fmod_receipt_checkpoint import _active
    if _active.get() is not None:return UNHANDLED
    from batchweaponiser.fmod.fmod_private_review_fence import private_review_is_idle
    idle=private_review_is_idle()
    if type(idle) is not bool:raise ValueError('Original private review availability must be known')
    if not idle:return UNHANDLED
    from batchweaponiser.fmod.fmod_original_lineage_round import review_original_mode_owner
    # Reuse the qualified original read-only round, not a lighter guard. The
    # selected private owner already forbids SDK dispatch throughout this read.
    # Every original local validator/permission/receipt and exit seal remains;
    # only namespace pin queries share that ONE owned fence/pool lifetime.
    options=dict(_tail_admission=True,_namespace_batch=True,_compact_prefix=True) if selected_namespace else {}
    from batchweaponiser.fmod.fmod_new_playlist_mode_journal import NewPlaylistModeJournal
    selected_window=(selected_namespace and type(permission.journal) is NewPlaylistModeJournal
        and '_canonical_store' in object.__getattribute__(permission.journal,'__dict__'))
    # Eligibility ONLY. The same original frame establishes Store/Token/lease/
    # source/Metadata and owns full window entry/exit. Legacy journals stay on
    # their unchanged route; malformed canonical stores cannot fall back.
    if selected_window:options['_receipt_read_window']=True
    evidence={};result=review_original_mode_owner(owner,evidence=evidence,**options)
    if (result is not evidence or result.get('complete') is not True
            or type(result.get('receipt_resources')) is not dict or result['receipt_resources'].get('closure_complete') is not True
            or any(result.get(key) is not False for key in ('authoring_authorized','native_qualified',
                'public_execution_qualified','release_authorized','new_claims_acquired'))):
        raise ValueError('Original bound-mode read review/closed resources required; never authoring permission')
    if selected_namespace:
        batch=result.get('namespace_batch')
        if (result.get('tail_receipt_admission') is not True
                or type(result.get('prefix_memory_format')) is not int or result['prefix_memory_format']!=2
                or type(batch) is not dict
                or batch.get('complete') is not True or batch.get('state_uncertain') is not False
                or type(batch.get('checks')) is not int or batch['checks']<1
                or batch.get('authoring_authorized') is not False):
            raise ValueError('Original complete closed namespace batch required; no selected fallback')
    if selected_window:
        window=result.get('readonly_receipt_window')
        if (type(window) is not dict or any(type(key) is not str for key in window)
                or set(window)!={'complete','reads','authoring_authorized'}
                or window['complete'] is not True or type(window['reads']) is not int
                or window['reads']<=0 or window['authoring_authorized'] is not False):
            raise ValueError('Original complete closed receipt window required; no selected fallback')
    return True  # Original private validity result only, never write admission.


_MODE_AUTO_REVIEW_IMPLEMENTATION=(_try_bound_mode_review,_try_bound_mode_review.__code__)
_REPORT_READ_OWNER_GUARD=(NewPlaylistModeOwner._guard,NewPlaylistModeOwner._guard.__code__)
