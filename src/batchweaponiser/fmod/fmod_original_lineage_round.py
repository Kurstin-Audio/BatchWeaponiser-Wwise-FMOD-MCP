"""Private original-method linear read review, standalone or eligible caller.

No token creation, SDK dispatch, new claim, automatic cleanup or writable hash.
This diagnostic candidate is NOT a native/public execution qualification. All
original local validators and permissions execute freshly in two whole sweeps.
"""
import inspect
import json
import types
from contextlib import nullcontext
from pathlib import Path
from batchweaponiser.fmod import fmod_lineage_obligations as scope
from batchweaponiser.fmod import fmod_receipt_checkpoint as receipts
from batchweaponiser.fmod import fmod_receipt_namespace_identity as namespace
from batchweaponiser.fmod.fmod_private_review_fence import private_lineage_review
from batchweaponiser.fmod.fmod_bounded_source_epoch import readonly_source_boundary
from batchweaponiser.fmod.fmod_member_binding_snapshot import (
    capture_completed_compact_member_bindings as capture_completed_member_bindings,
    capture_completed_binary_member_bindings,CompactCompletedMemberBindings,BinaryCompletedMemberBindings,
    _fields,_freeze,_validate_literal,_function,_class_functions)
from batchweaponiser.fmod.fmod_prefix_binding_snapshot import capture_completed_prefix_bindings,CompactCompletedPrefixBindings
from batchweaponiser.fmod.fmod_event_birth_coordinator import EventBirthHandoff
from batchweaponiser.fmod.fmod_event_placement_coordinator import EventPlacementCoordinator
from batchweaponiser.fmod.fmod_new_track_coordinator import NewTrackCoordinator
from batchweaponiser.fmod.fmod_new_multisound_coordinator import NewMultiSoundHandoff
from batchweaponiser.fmod.fmod_new_playlist_sound_coordinator import NewPlaylistSoundCoordinator,NewPlaylistSoundHandoff
from batchweaponiser.fmod.fmod_new_playlist_mode_permission import NewPlaylistModePermissionGuard
from batchweaponiser.fmod.fmod_new_playlist_mode_journal import NewPlaylistModeJournal
from batchweaponiser.fmod.fmod_new_playlist_mode_owner import NewPlaylistModeOwner
from batchweaponiser.fmod.fmod_mode_owner_binding import capture_mode_owner_memory, compare_mode_owner_memory
from batchweaponiser.fmod.fmod_journal_memory_binding import compare_journal_memory,capture_canonical_memory
from batchweaponiser.fmod.fmod_new_playlist_weight_coordinator import NewPlaylistWeightCoordinator
from batchweaponiser.fmod.fmod_weight_owner_binding import capture_weight_owner_memory
from batchweaponiser.fmod.fmod_new_playlist_weight_handoff import NewPlaylistWeightHandoff
from batchweaponiser.fmod.fmod_weight_handoff_binding import capture_weight_handoff_memory
from batchweaponiser.fmod.fmod_active_member_memory import capture_active_member_memory,compare_active_member_memory
from batchweaponiser.fmod.fmod_scalars import _json
from batchweaponiser.fmod import fmod_canonical_terminal_batch as terminal_batch
from batchweaponiser.fmod import fmod_readonly_receipt_window as receipt_window

_TERMINAL_INLINE_ENTRY=(terminal_batch.verify_inline_terminal,terminal_batch.verify_inline_terminal.__code__)
_RECEIPT_WINDOW_ENTRIES=tuple((name,getattr(receipt_window,name),getattr(receipt_window,name).__code__)
    for name in ('open_window','try_read','read_payload','_fixed'))


_METHODS={'birth':(EventBirthHandoff,'require'),'placement':(EventPlacementCoordinator,'require_for_track'),
    'track':(NewTrackCoordinator,'require_for_container'),'container':(NewMultiSoundHandoff,'require'),
    'member':(NewPlaylistSoundHandoff,'require'),'weight_handoff':(NewPlaylistWeightHandoff,'require')}
_IMPL={kind:(cls,name,getattr(cls,name),getattr(cls,name).__code__) for kind,(cls,name) in _METHODS.items()}
_PERMISSION=tuple((name,getattr(NewPlaylistModePermissionGuard,name),getattr(NewPlaylistModePermissionGuard,name).__code__)
    for name in ('__call__','_files','_lease_check'))
_JOURNAL=tuple((name,getattr(NewPlaylistModeJournal,name),getattr(NewPlaylistModeJournal,name).__code__)
    for name in ('_guard','verify','_verify_original'))
_SCOPE=scope.ACTIVE;_HOOK=scope.defer_original_parent;_HOOK_CODE=_HOOK.__code__
_READ=receipts.read_original_receipt;_READ_CODE=_READ.__code__
_MODE_IMPL=(NewPlaylistModeOwner._guard_original,NewPlaylistModeOwner._guard_original.__code__)
_MODE_BINDING=(capture_mode_owner_memory,capture_mode_owner_memory.__code__)
_MODE_COMPARISON=(compare_mode_owner_memory,compare_mode_owner_memory.__code__)
_ACTIVE_MEMBER_IMPL=(NewPlaylistSoundCoordinator._guard_reference,NewPlaylistSoundCoordinator._guard_reference.__code__)
_ACTIVE_MEMBER_CAPTURE=(capture_active_member_memory,capture_active_member_memory.__code__)
_ACTIVE_MEMBER_COMPARE=(compare_active_member_memory,compare_active_member_memory.__code__)
_ACTIVE_PREFIX_CAPTURE=(capture_completed_prefix_bindings,capture_completed_prefix_bindings.__code__)
_ACTIVE_PREFIX_COMPARE=(CompactCompletedPrefixBindings.assert_unchanged,
                       CompactCompletedPrefixBindings.assert_unchanged.__code__)
_JOURNAL_COMPARISON=(compare_journal_memory,compare_journal_memory.__code__)
_CANONICAL_JOURNAL_MEMORY=(capture_canonical_memory,capture_canonical_memory.__code__)
_WEIGHT_IMPL=(NewPlaylistWeightCoordinator._guard_original,NewPlaylistWeightCoordinator._guard_original.__code__)
_WEIGHT_BINDING=(capture_weight_owner_memory,capture_weight_owner_memory.__code__)
_MEMBERS_IMPL=(NewPlaylistSoundHandoff.members,NewPlaylistSoundHandoff.members.__code__)
_WEIGHT_GUARD_IMPL=(NewPlaylistWeightCoordinator._guard,NewPlaylistWeightCoordinator._guard.__code__)
_HANDOFF_BINDING=(capture_weight_handoff_memory,capture_weight_handoff_memory.__code__)
_CONTROL_VALIDATION=(_validate_literal,_validate_literal.__code__)
_VECTOR_BINDING=(scope.original_member_vector_binding,scope.original_member_vector_binding.__code__)


def _member_binding_policy(binary):
    original,code=_MEMBER_POLICY
    if _member_binding_policy is not original or original.__code__ is not code:
        raise ValueError('Original member memory selection implementation changed')
    if type(binary) is not bool:raise ValueError('Exact private binary member selection required')
    producer=capture_completed_binary_member_bindings if binary else capture_completed_member_bindings
    kind=BinaryCompletedMemberBindings if binary else CompactCompletedMemberBindings
    expected,expected_code,expected_kind=_MEMBER_PRODUCERS[int(binary)]
    if producer is not expected or producer.__code__ is not expected_code or kind is not expected_kind:
        raise ValueError('Original member memory producer/class changed')
    return producer,kind


_MEMBER_POLICY=_member_binding_policy,_member_binding_policy.__code__
_MEMBER_PRODUCERS=tuple((producer,producer.__code__,kind) for producer,kind in
    ((capture_completed_member_bindings,CompactCompletedMemberBindings),
     (capture_completed_binary_member_bindings,BinaryCompletedMemberBindings)))


def _journal_memory(journal):
    fields=_fields(journal,NewPlaylistModeJournal);refs=[journal];data=[]
    for name,value in sorted(fields.items()):
        if name=='_canonical_store':
            function,code=_CANONICAL_JOURNAL_MEMORY
            if capture_canonical_memory is not function or function.__code__ is not code:
                raise ValueError('Original canonical journal memory capture changed')
            part=function(value,refs)
        elif name in ('_original_digest_function','_original_json_function'):part=_function(refs,value)
        elif name=='_original_ascii_comparison':
            if (type(value) is not tuple or len(value)!=2
                    or type(value[0]) is not types.FunctionType or type(value[1]) is not types.CodeType):
                raise ValueError('Original journal ASCII function/code binding required')
            # Fixed implementation references, not literal data or a permit.
            # Both function and code remain identity-bound in every full seal.
            part=tuple(_function(refs,item) for item in value)
        elif name=='_original_namespace_entry':
            if type(value) is not tuple or len(value)!=2:
                raise ValueError('Original journal namespace function/code binding required')
            part=tuple(_function(refs,item) for item in value)
        elif name=='directory':
            if type(value) is not type(Path()):raise ValueError('Literal original journal directory required')
            part=('path',value.parts)
        else:part=_freeze(value)
        data.append((name,part))
    methods=_class_functions(refs,journal,fields)
    return tuple(refs),(methods,tuple(data))


def _same(left,right):
    refs,data=left;observed,observed_data=right
    return len(refs)==len(observed) and all(a is b for a,b in zip(refs,observed)) and data==observed_data


class _OriginalLineageRound:
    def __init__(self,tail,permission,evidence,owned,claimant,metadata,*,mode_owner=None,weight_owner=None,
                 _binary_members=False,_tail_admission=False,_compact_weights=False,_namespace_batch=False,
                 _terminal_inline_batch=False,_compact_prefix=False,_receipt_read_window=False,active_member_owner=None):
        if active_member_owner is not None and (mode_owner is not None or weight_owner is not None
                or type(active_member_owner) is not NewPlaylistSoundCoordinator
                or type(tail) not in (NewMultiSoundHandoff,NewPlaylistSoundHandoff)):
            raise ValueError('Sole exact active member and completed original parent required')
        if type(_binary_members) is not bool:raise ValueError('Exact private binary member selection required')
        if type(_tail_admission) is not bool:raise ValueError('Exact private receipt admission selection required')
        if type(_compact_weights) is not bool:raise ValueError('Exact private compact weight selection required')
        if type(_namespace_batch) is not bool:raise ValueError('Exact private namespace batch selection required')
        if type(_terminal_inline_batch) is not bool:raise ValueError('Exact private terminal inline selection required')
        if type(_compact_prefix) is not bool:raise ValueError('Exact private compact prefix selection required')
        if type(_receipt_read_window) is not bool:raise ValueError('Exact private receipt window selection required')
        if _receipt_read_window and not (_namespace_batch and _tail_admission):
            raise ValueError('Receipt window requires original namespace and tail admission')
        if _terminal_inline_batch and not _namespace_batch:
            raise ValueError('Inline terminal verification requires the original namespace batch')
        producer,member_kind=_MEMBER_POLICY[0](_binary_members)
        if type(evidence) is not dict or evidence:raise ValueError('Empty caller-owned diagnostic dict required')
        self._binary_members=_binary_members
        self._tail_admission=_tail_admission
        self._compact_weights=_compact_weights
        self._namespace_batch=_namespace_batch
        self._terminal_inline_batch=_terminal_inline_batch
        self._compact_prefix=_compact_prefix
        self._receipt_read_window=_receipt_read_window
        if _tail_admission:evidence['tail_receipt_admission']=True
        self.report=evidence;self.tail=tail;self.permission=permission;self.round=None
        self.raw_errors=[];self.entry=None;self.permit=False;self.done={};self.obligations={}
        self.report.update(complete=False,phase='collect',authoring_authorized=False,native_qualified=False,
            public_execution_qualified=False,release_authorized=False,counts={'local_calls':0,'permissions':0,'deferred_edges':0,'terminal_receipts':0})
        if type(permission) is not NewPlaylistModePermissionGuard or permission.failed:
            raise ValueError('Original live consumed permission required')
        self.journal=permission.journal
        if type(self.journal) is not NewPlaylistModeJournal or self.journal.failed:
            raise ValueError('Original unfailed journal required')
        self.members=None;self.weight_handoff=None;self.weight_handoff_binding=None
        member_tail=tail
        if type(tail) is NewPlaylistWeightHandoff:
            if weight_owner is not None:raise ValueError('Weight handoff derives its sole original owner')
            self.weight_handoff=tail;self.weight_handoff_binding=capture_weight_handoff_memory(tail)
            weight_owner=_fields(tail,NewPlaylistWeightHandoff)['_owner']
            member_tail=_fields(weight_owner,NewPlaylistWeightCoordinator)['member']
        self.member_tail=member_tail
        if type(member_tail) is NewPlaylistSoundHandoff:
            self.members=producer(member_tail)
            if type(self.members) is not member_kind:raise ValueError('Exact selected member memory class required')
            if _binary_members:self.report['member_memory_format']=3
            self.root=self.members._root
            member_nodes=[refs[0] for refs,_ in reversed(self.members._nodes)]
        elif type(member_tail) is NewMultiSoundHandoff:
            if _binary_members:raise ValueError('Explicit binary selection requires an original member chain')
            self.root=member_tail;member_nodes=[]
        else:raise ValueError('Original completed container/member/weight required')
        if active_member_owner is not None or _compact_prefix:
            function,code=_ACTIVE_PREFIX_CAPTURE
            if capture_completed_prefix_bindings is not function or function.__code__ is not code:
                raise ValueError('Original active prefix capture implementation changed')
            self.prefix=function(self.root,_compact_literals=True)
            if type(self.prefix) is not CompactCompletedPrefixBindings:
                raise ValueError('Complete compact active prefix required')
            if _compact_prefix:self.report['prefix_memory_format']=2
        else:self.prefix=capture_completed_prefix_bindings(self.root)
        objects=[refs[0] for refs,_ in self.prefix._nodes]
        root,container,track,placement,birth,birth_owner=objects
        self.objects=tuple(objects+[item for node in member_nodes for item in (node,node._owner)])
        if root._permission is not permission or root._journal is not self.journal:
            raise ValueError('Original lineage crossed permission/journal context')
        for node in member_nodes:
            if node._owner._handoff is not node:raise ValueError('Only issued original member handoffs may be reviewed')
        # No new claim or Metadata binding is adopted by this read-only round.
        if claimant is not None and tail._claimant is not claimant:
            raise ValueError('Read review cannot acquire a new claimant')
        if metadata is not None and tail._mode_metadata is not metadata:
            raise ValueError('Read review cannot bind new Metadata')
        _freeze(owned)
        role_record=next(value for stage,_,value in root._records if stage=='container_birth_observed')
        self.roles=dict(event_ref=self.journal.contract['event_ref'],track_ref=self.journal.contract['target_roles']['track'],
            container_ref=self.journal.contract['container_ref'],event_id=root._roles['event_id'],track_id=root._roles['track_id'],
            timeline_id=root._roles['timeline_id'],container_id=role_record['independent']['created_records'][0]['id'],
            entity='MultiSound',causal_original=True)
        self.role_json=_json(self.roles)
        event=next(row['id'] for row in birth._record['independent']['created_records'] if row['entity']=='Event')
        # These are bound DATA, independently recomputed by the original local
        # validators below. They never indicate a parent permission succeeded.
        self.responses={id(birth):None,id(placement):_json(event),id(track):_json(container.roles),id(root):None}
        self.work=[(birth,'birth',dict(owned=None,claimant=placement)),
            (placement,'placement',dict(claimant=track)),(track,'track',dict(claimant=container)),
            (root,'container',dict(owned=self.roles,claimant=None,metadata=None))]
        self.parents={id(placement):(birth,placement),id(track):(placement,track),id(root):(track,container)}
        previous=root
        for node in member_nodes:
            self.work.append((node,'member',dict(owned=self.roles,claimant=None,metadata=None)))
            self.parents[id(node)]=(previous,node._owner);self.responses[id(node)]=None;previous=node
        if self.weight_handoff is None:
            self.work[-1]=(tail,self.work[-1][1],dict(owned=owned,claimant=claimant,metadata=metadata))
        else:
            self.work[-1]=(member_tail,'member',dict(owned=self.roles,claimant=weight_owner,metadata=None))
        self.mode_owner=mode_owner;self.mode_binding=None
        self.weight_owner=weight_owner;self.weight_binding=None
        if _compact_weights and weight_owner is None:
            raise ValueError('Explicit compact weight selection requires an original weight owner')
        if weight_owner is not None:
            current=_fields(weight_owner,NewPlaylistWeightCoordinator)
            if (mode_owner is not None and self.weight_handoff is None or type(member_tail) is not NewPlaylistSoundHandoff
                    or current.get('failed') is not False
                    or '_guard_active' in current and current['_guard_active'] is not False
                    or current.get('permission') is not permission or current.get('member') is not member_tail
                    or current.get('journal') is not self.journal or member_tail._claimant is not weight_owner
                    or self.weight_handoff is None and (claimant is not weight_owner or metadata is not None)):
                raise ValueError('Already-bound idle original weight owner/member required')
            self.weight_binding=(capture_weight_owner_memory(weight_owner,_compact_literals=True) if _compact_weights
                                 else capture_weight_owner_memory(weight_owner))
            if _compact_weights:self.report['weight_memory_format']=2
            self.objects+=(weight_owner,)
            self.parents[id(weight_owner)]=(member_tail,weight_owner)
            self.work.append((weight_owner,'weight_owner',{}))
        if self.weight_handoff is not None:
            self.objects+=(tail,);self.responses[id(weight_owner)]=None;self.responses[id(tail)]=None
            self.parents[id(tail)]=(weight_owner,tail)
            self.work.append((tail,'weight_handoff',dict(owned=owned,claimant=claimant,metadata=metadata)))
        if mode_owner is not None:
            current=_fields(mode_owner,NewPlaylistModeOwner)
            if (current.get('failed') is not False or current.get('permission') is not permission
                    or current.get('container') is not tail or current.get('_container') is not tail
                    or current.get('birth') is not None or current.get('_birth') is not None
                    or claimant is not mode_owner or metadata is not current.get('metadata')
                    or tail._claimant is not mode_owner or tail._mode_metadata is not metadata):
                raise ValueError('Already-bound original mode owner/container/Metadata required')
            self.mode_binding=capture_mode_owner_memory(mode_owner)
            self.objects+=(mode_owner,)
            self.parents[id(mode_owner)]=(tail,mode_owner)
            self.work.append((mode_owner,'mode_owner',{}))
        if active_member_owner is not None:
            current=_fields(active_member_owner,NewPlaylistSoundCoordinator)
            if (current.get('failed') is not False or current.get('_handoff') is not None
                    or type(current.get('_records')) is not list
                    or current.get('permission') is not permission or current.get('journal') is not self.journal
                    or current.get('container') is not tail or tail._claimant is not active_member_owner
                    or claimant is not active_member_owner or metadata is not None):
                raise ValueError('Already-bound active original member and parent required')
            capture,capture_code=_ACTIVE_MEMBER_CAPTURE
            if capture_active_member_memory is not capture or capture.__code__ is not capture_code:
                raise ValueError('Original active member memory capture changed')
            self.active_member_owner=active_member_owner
            self.active_member_binding=capture(active_member_owner)
            self.objects+=(active_member_owner,)
            self.parents[id(active_member_owner)]=(tail,active_member_owner)
            self.work.append((active_member_owner,'active_member_owner',{}))
        self.work=tuple(self.work);self.by_id={id(node):(node,kind) for node,kind,_ in self.work}
        self.journal_binding=_journal_memory(self.journal)
        self.receipt_json=tuple(_json(value) for value in self.journal.receipts)
        self.permission_refs=(permission.journal,permission.execution,permission.spent,permission.lease,permission._lease_handle)
        self.permission_data=(_freeze(permission.execution),permission._execution_bytes,permission._spent_bytes,
            _freeze(permission._original_files),_freeze(permission._lease_identity))
        self.audit=permission.observations;self.audit_start=len(self.audit)
        self.controls=self._control_memory()

    def __bool__(self):raise TypeError('A lineage read review is not permission')

    def _deny(self,reason):
        if self.round is not None:raise self.round._refuse(reason,'lineage')
        raise ValueError('Original lineage review refused '+reason)

    def _implementations(self):
        comparison,code=_JOURNAL_COMPARISON
        if compare_journal_memory is not comparison or comparison.__code__ is not code:
            self._deny('journal_memory_implementation_changed')
        _MEMBER_POLICY[0](_fields(self,_OriginalLineageRound).get('_binary_members'))
        if type(_fields(self,_OriginalLineageRound).get('_tail_admission')) is not bool:
            self._deny('receipt_admission_selection_changed')
        if type(_fields(self,_OriginalLineageRound).get('_compact_weights')) is not bool:
            self._deny('compact_weight_selection_changed')
        compact_prefix=_fields(self,_OriginalLineageRound).get('_compact_prefix')
        if type(compact_prefix) is not bool:self._deny('compact_prefix_selection_changed')
        if (scope.ACTIVE is not _SCOPE or scope.defer_original_parent is not _HOOK or _HOOK.__code__ is not _HOOK_CODE
                or receipts.read_original_receipt is not _READ or _READ.__code__ is not _READ_CODE):
            self._deny('implementation_changed')
        vector,vector_code=_VECTOR_BINDING
        if scope.original_member_vector_binding is not vector or vector.__code__ is not vector_code:
            self._deny('member_vector_entry_changed')
        for kind,(cls,name,function,code) in _IMPL.items():
            if getattr(cls,name) is not function or function.__code__ is not code:
                self._deny('local_implementation_changed')
            if function.__globals__.get('defer_original_parent') is not _HOOK or function.__globals__.get('UNHANDLED') is not scope.UNHANDLED:
                self._deny('local_hook_changed')
        for value,entries in ((self.permission,_PERMISSION),(self.journal,_JOURNAL)):
            for name,function,code in entries:
                if inspect.getattr_static(value,name) is not function or function.__code__ is not code:
                    self._deny('guard_implementation_changed')
        if self.mode_owner is not None:
            function,code=_MODE_IMPL;binding,binding_code=_MODE_BINDING
            compare,compare_code=_MODE_COMPARISON
            if (inspect.getattr_static(self.mode_owner,'_guard_original') is not function or function.__code__ is not code
                    or capture_mode_owner_memory is not binding or binding.__code__ is not binding_code
                    or compare_mode_owner_memory is not compare or compare.__code__ is not compare_code):
                self._deny('mode_owner_implementation_changed')
        if getattr(self,'weight_owner',None) is not None:
            function,code=_WEIGHT_IMPL;binding,binding_code=_WEIGHT_BINDING;members,members_code=_MEMBERS_IMPL
            if (inspect.getattr_static(self.weight_owner,'_guard_original') is not function or function.__code__ is not code
                    or capture_weight_owner_memory is not binding or binding.__code__ is not binding_code
                    or NewPlaylistSoundHandoff.members is not members or members.__code__ is not members_code):
                self._deny('weight_owner_implementation_changed')
            guard,guard_code=_WEIGHT_GUARD_IMPL
            if (inspect.getattr_static(self.weight_owner,'_guard') is not guard or guard.__code__ is not guard_code
                    or guard.__globals__.get('defer_original_parent') is not _HOOK
                    or guard.__globals__.get('UNHANDLED') is not scope.UNHANDLED):
                self._deny('weight_guard_hook_changed')
        if getattr(self,'weight_handoff',None) is not None:
            binding,code=_HANDOFF_BINDING
            if capture_weight_handoff_memory is not binding or binding.__code__ is not code:
                self._deny('weight_handoff_binding_changed')
        if compact_prefix or 'active_member_owner' in _fields(self,_OriginalLineageRound):
            capture,capture_code=_ACTIVE_PREFIX_CAPTURE
            prefix_function,prefix_code=_ACTIVE_PREFIX_COMPARE
            if (capture_completed_prefix_bindings is not capture or capture.__code__ is not capture_code
                    or type(self.prefix) is not CompactCompletedPrefixBindings
                    or inspect.getattr_static(self.prefix,'assert_unchanged') is not prefix_function
                    or prefix_function.__code__ is not prefix_code):
                self._deny('active_prefix_implementation_changed')
        if 'active_member_owner' in _fields(self,_OriginalLineageRound):
            owner=self.active_member_owner
            function,code=_ACTIVE_MEMBER_IMPL
            capture,capture_code=_ACTIVE_MEMBER_CAPTURE
            compare,compare_code=_ACTIVE_MEMBER_COMPARE
            if (type(owner) is not NewPlaylistSoundCoordinator
                    or inspect.getattr_static(owner,'_guard_reference') is not function or function.__code__ is not code
                    or capture_active_member_memory is not capture or capture.__code__ is not capture_code
                    or compare_active_member_memory is not compare or compare.__code__ is not compare_code):
                self._deny('active_member_implementation_changed')
        for name,(function,code) in _FRAME_IMPL.items():
            if inspect.getattr_static(self,name) is not function or function.__code__ is not code:
                raise self.round._refuse('frame_implementation_changed','lineage')

    def _control_memory(self):
        active_fields=_fields(self,_OriginalLineageRound)
        active='active_member_owner' in active_fields
        if active!=('active_member_binding' in active_fields):
            raise ValueError('Complete active member frame fields required')
        if active and type(active_fields['active_member_owner']) is not NewPlaylistSoundCoordinator:
            raise ValueError('Exact original active member frame owner required')
        binary=_fields(self,_OriginalLineageRound).get('_binary_members')
        tail=_fields(self,_OriginalLineageRound).get('_tail_admission')
        if type(tail) is not bool:raise ValueError('Exact private receipt admission selection required')
        weights=_fields(self,_OriginalLineageRound).get('_compact_weights')
        if type(weights) is not bool:raise ValueError('Exact private compact weight selection required')
        batch=_fields(self,_OriginalLineageRound).get('_namespace_batch')
        if type(batch) is not bool:raise ValueError('Exact private namespace batch selection required')
        terminal=_fields(self,_OriginalLineageRound).get('_terminal_inline_batch')
        if type(terminal) is not bool:raise ValueError('Exact private terminal inline selection required')
        prefix=active_fields.get('_compact_prefix')
        if type(prefix) is not bool:raise ValueError('Exact private compact prefix selection required')
        window=active_fields.get('_receipt_read_window')
        if type(window) is not bool:raise ValueError('Exact private receipt window selection required')
        if window:
            for name,function,code in _RECEIPT_WINDOW_ENTRIES:
                if getattr(receipt_window,name) is not function or function.__code__ is not code:
                    raise ValueError('Original receipt window entry changed')
        producer,member_kind=_MEMBER_POLICY[0](binary)
        refs=[self.tail,self.root,self.permission,self.journal,self.objects,self.prefix,self.members,
            self.mode_owner,self.mode_binding,self.weight_owner,self.weight_binding,
            self.member_tail,self.weight_handoff,self.weight_handoff_binding,
            self.work,self.parents,self.responses,self.by_id,self.receipt_json,self.audit]
        if active:
            refs.extend((active_fields['active_member_owner'],active_fields['active_member_binding']))
        work=[]
        for node,kind,args in self.work:
            refs.extend((node,args.get('claimant'),args.get('metadata')))
            work.append((id(node),kind,_freeze(args.get('owned'))))
        edges=[]
        for key,(parent,claimant) in sorted(self.parents.items()):
            refs.extend((parent,claimant));edges.append((key,id(parent),id(claimant)))
        for key,(node,kind) in sorted(self.by_id.items()):refs.append(node)
        data=(tuple(work),tuple(edges),_freeze(self.roles),self.role_json,
            tuple(sorted(self.responses.items())),tuple((key,kind) for key,(_,kind) in sorted(self.by_id.items())),self.receipt_json)
        if binary:
            refs.extend((producer,member_kind))
            data+=(('explicit_binary_member_memory',True),)
        if tail:data+=(('explicit_tail_receipt_admission',True),)
        if weights:data+=(('explicit_compact_weight_memory',2),)
        data+=(('explicit_namespace_batch',batch),)
        # False preserves the complete legacy control format. True is an
        # explicit extra bound marker; missing/non-bool still refuses above.
        if terminal:data+=(('explicit_terminal_inline_batch',True),)
        if prefix:data+=(('explicit_compact_prefix_memory',2),)
        if window:data+=(('explicit_readonly_receipt_window',True),)
        if active:data+=(('explicit_active_member_owner',True),)
        # This is a validation-only pass over the already captured complete
        # output, not the retained snapshot. Visit every occurrence without
        # allocating and immediately discarding a second frozen tree.
        validate,code=_CONTROL_VALIDATION
        if (_validate_literal is not validate or validate.__code__ is not code
                or validate.__globals__.get('_validate_literal') is not validate):
            raise ValueError('Original complete control validation changed')
        validate(data)
        return tuple(refs),data

    def _seal(self):
        self.round.require();self._implementations()
        if not _same(self.controls,self._control_memory()):self._deny('review_controls_changed')
        self.prefix.assert_unchanged()
        if self.members is not None:self.members.assert_unchanged()
        if 'active_member_owner' in _fields(self,_OriginalLineageRound):
            try:compare_active_member_memory(self.active_member_owner,self.active_member_binding)
            except BaseException as error:
                if self.round.poison is None:self.round.poison=error
                if all(error is not old for old in self.round.raw_errors):self.round.raw_errors.append(error)
                raise
        if self.mode_owner is not None:
            try:compare_mode_owner_memory(self.mode_owner,self.mode_binding)
            except BaseException as error:
                # Even a swallowed comparison failure poisons this read round.
                # Keep the actual original error, not a replacement snapshot or
                # successful permission result. All later seals/authority stay.
                if self.round.poison is None:self.round.poison=error
                if all(error is not old for old in self.round.raw_errors):self.round.raw_errors.append(error)
                raise
        if self.weight_owner is not None:
            observed=(capture_weight_owner_memory(self.weight_owner,_expected=self.weight_binding,_compact_literals=True)
                      if self._compact_weights else capture_weight_owner_memory(self.weight_owner,_expected=self.weight_binding))
            if not _same(self.weight_binding,observed):self._deny('weight_owner_memory_changed')
        if self.weight_handoff is not None and not _same(self.weight_handoff_binding,
                capture_weight_handoff_memory(self.weight_handoff,_expected=self.weight_handoff_binding)):
            self._deny('weight_handoff_memory_changed')
        try:compare_journal_memory(self.journal,self.journal_binding)
        except BaseException as error:
            if self.round.poison is None:self.round.poison=error
            if all(error is not old for old in self.round.raw_errors):self.round.raw_errors.append(error)
            raise
        permission=self.permission
        observed=(permission.journal,permission.execution,permission.spent,permission.lease,permission._lease_handle)
        if (permission.failed or permission.observations is not self.audit or any(a is not b for a,b in zip(self.permission_refs,observed))
                or permission.lease._handle is not permission._lease_handle or permission._lease_handle.closed
                or not permission.lease._locked):self._deny('permission_identity_changed')
        data=(_freeze(permission.execution),permission._execution_bytes,permission._spent_bytes,
            _freeze(permission._original_files),_freeze(permission._lease_identity))
        if data!=self.permission_data:self._deny('permission_memory_changed')

    def member_vector_binding(self,value,permission):
        try:return _fixed_call(self,'_member_vector_binding',value,permission)
        except BaseException as error:
            if self.round is not None and self.round.poison is None:
                self.round.poison=error;self.round.raw_errors.append(error)
            raise

    def _member_vector_binding(self,value,permission):
        self.round.require();self._implementations()
        if _SCOPE.get() is not self or permission is not self.permission:self._deny('foreign_vector_context')
        if self.entry is None or self.entry[1]!='weight_owner':return scope.UNHANDLED
        _,member_kind=_MEMBER_POLICY[0](_fields(self,_OriginalLineageRound).get('_binary_members'))
        owner=self.weight_owner;binding=self.members
        if (type(owner) is not NewPlaylistWeightCoordinator or self.entry[0]!=id(owner)
                or self.permit is not False or value is not self.member_tail
                or type(value) is not NewPlaylistSoundHandoff or value._claimant is not owner
                or value._permission is not permission or value._journal is not self.journal
                or owner.member is not value or owner.permission is not permission or owner.journal is not self.journal
                or type(binding) is not member_kind
                or binding._tail is not value or binding._root is not self.root):
            self._deny('unknown_original_member_vector')
        # The caller STILL runs both original require calls and both COMPLETE
        # fresh comparisons. Only duplicate construction of the same immutable
        # baseline is avoided; final seals/authority/closure remain mandatory.
        return binding

    def defer(self,value,kind,permission,*,owned=None,claimant=None,metadata=None):
        try:return _fixed_call(self,'_defer_original',value,kind,permission,owned=owned,claimant=claimant,metadata=metadata)
        except BaseException as error:
            if self.round is not None and self.round.poison is None:
                self.round.poison=error;self.round.raw_errors.append(error)
            raise

    def _defer_original(self,value,kind,permission,*,owned=None,claimant=None,metadata=None):
        self.round.require();self._implementations()
        if _SCOPE.get() is not self or permission is not self.permission:self._deny('foreign_context')
        registered=self.by_id.get(id(value))
        if registered is None or registered[0] is not value or registered[1]!=kind:self._deny('unknown_node')
        if self.entry==(id(value),kind) and self.permit:
            self.permit=False;return scope.UNHANDLED  # Run the ORIGINAL body once.
        if self.entry is None:self._deny('outside_local_call')
        edge=self.parents.get(self.entry[0])
        mode_edge=self.entry[1]=='mode_owner' and self.mode_owner is not None
        weight_edge=self.entry[1]=='weight_owner'
        active_edge=self.entry[1]=='active_member_owner'
        handoff_edge=self.entry[1]=='weight_handoff'
        vector_edge=weight_edge and claimant is None and owned is None and metadata is None
        guard_edge=handoff_edge and kind=='weight_owner' and claimant is None and owned is None and metadata is None
        if (edge is None or edge[0] is not value or (claimant is not edge[1] and not vector_edge and not guard_edge)
                or (metadata is not self.mode_owner.metadata if mode_edge else metadata is not None)):
            self._deny('unknown_parent_or_reentry')
        if weight_edge and (self.weight_owner is None or self.entry[0]!=id(self.weight_owner)
                or kind!='member' or value is not getattr(self,'member_tail',self.tail)
                or not vector_edge and (claimant is not self.weight_owner or owned is None)):
            self._deny('unknown_weight_parent_edge')
        if active_edge:
            owner=_fields(self,_OriginalLineageRound).get('active_member_owner')
            if (type(owner) is not NewPlaylistSoundCoordinator or self.entry[0]!=id(owner)
                    or kind not in ('container','member') or value is not self.tail
                    or owner.container is not value or owner.permission is not permission
                    or owner.journal is not self.journal or claimant is not owner or owned is None
                    or metadata is not None):
                self._deny('unknown_active_member_parent_edge')
        if handoff_edge and (not guard_edge or self.weight_handoff is None
                or self.entry[0]!=id(self.weight_handoff) or value is not self.weight_owner
                or value._handoff is not self.weight_handoff):
            self._deny('unknown_weight_handoff_parent')
        _freeze(owned)
        if owned is not None and _json(owned)!=self.role_json:self._deny('parent_roles_changed')
        field='_track_claimant' if kind=='placement' else '_container_claimant' if kind=='track' else '_claimant'
        if not guard_edge and getattr(value,field) is not (edge[1] if weight_edge else claimant):self._deny('parent_claim_changed')
        key=(self.entry[0],id(value),'vector') if vector_edge else (self.entry[0],id(value))
        self.obligations[key]=self.obligations.get(key,0)+1
        self.report['counts']['deferred_edges']+=1
        encoded=self.responses[id(value)]
        if kind in ('birth','container','member','weight_owner','weight_handoff'):
            if encoded is not None:self._deny('parent_cannot_return_permission')
            return None
        result=json.loads(encoded)
        if kind=='placement' and type(result) is not str:self._deny('parent_event_data_required')
        if kind=='track' and (type(result) is not dict or set(result)!={'event_id','track_id','timeline_id','capture'}):
            self._deny('parent_track_data_required')
        return result

    def _permission(self):
        self._implementations();self.report['counts']['permissions']+=1
        if self.permission() is not True:self._deny('permission_refused')

    def _local(self,node,kind,args):
        self._implementations();self.entry=(id(node),kind);self.permit=True
        try:
            if kind=='mode_owner':
                self.permit=False  # Fixed original owner body has no parent-entry hook.
                value=_MODE_IMPL[0](node)
            elif kind=='weight_owner':
                self.permit=False
                value=_WEIGHT_IMPL[0](node)
            elif kind=='active_member_owner':
                self.permit=False
                value=_ACTIVE_MEMBER_IMPL[0](node)
            else:value=_IMPL[kind][2](node,self.permission,**args)
            if self.permit:self._deny('missing_local_hook')
            if kind in ('placement','track'):
                _freeze(value)
                if _json(value)!=self.responses[id(node)]:self._deny('parent_data_differs_from_original_validation')
            elif value is not True:self._deny('original_local_validation_refused')
            self.done[id(node)]=self.done.get(id(node),0)+1;self.report['counts']['local_calls']+=1
        finally:self.entry=None;self.permit=False

    def _terminal(self):
        # Fixed original reader after ALL injected authority/live callbacks.
        # Every receipt is authenticated by its full original digest/manifest;
        # original local validators separately check complete stage semantics.
        self._seal()
        handled=False
        if self._terminal_inline_batch:
            function,code=_TERMINAL_INLINE_ENTRY
            if (terminal_batch.verify_inline_terminal is not function or function.__code__ is not code):
                self._deny('terminal_inline_implementation_changed')
            result=function(self.journal,self.receipt_json)
            if result is not scope.UNHANDLED:
                if (type(result) is not dict or set(result)!={'complete','records','hashed_bytes','ordered_sha256',
                        'authoring_authorized','native_qualified','release_authorized'}
                        or result['complete'] is not True or type(result['records']) is not int
                        or result['records']!=len(self.receipt_json) or type(result['hashed_bytes']) is not int
                        or not 0<=result['hashed_bytes']<=64*1024*1024
                        or type(result['ordered_sha256']) is not str or len(result['ordered_sha256'])!=64
                        or any(char not in '0123456789abcdef' for char in result['ordered_sha256'])
                        or any(result[key] is not False for key in ('authoring_authorized','native_qualified','release_authorized'))):
                    self._deny('incomplete_terminal_inline_verification')
                self.report['terminal_inline_batch']=dict(selected=True,**result)
                self.report['counts']['terminal_receipts']+=result['records'];handled=True
            else:self.report['terminal_inline_batch']=dict(selected=False,original_reader_retained=True)
        if not handled:
            for encoded in self.receipt_json:
                _READ(self.journal,json.loads(encoded));self.report['counts']['terminal_receipts']+=1
        self._seal()

    def _work_complete(self):
        expected_done={id(node):2 for node,_,_ in self.work}
        expected_edges={(id(node),id(self.parents[id(node)][0])):8 if kind=='member' else 4
            for node,kind,_ in self.work if id(node) in self.parents}
        for node,kind,_ in self.work:
            if kind=='weight_owner':expected_edges[(id(node),id(self.parents[id(node)][0]),'vector')]=12
        if (type(self.done) is not dict or self.done!=expected_done
                or type(self.obligations) is not dict or self.obligations!=expected_edges
                or self.report['counts']['local_calls']!=2*len(self.work)
                or self.report['counts']['deferred_edges']!=sum(expected_edges.values())):
            self._deny('incomplete_or_duplicate_original_work')

    def run(self):
        if scope.ACTIVE.get() is not None:self._deny('nested_review')
        if receipts._active.get() is not None:raise ValueError('Standalone lineage review requires its own receipt checkpoint')
        invoke=_fixed_call;invoke_code=invoke.__code__
        def fixed(name,*args,**kwargs):
            if _fixed_call is not invoke or invoke.__code__ is not invoke_code:
                raise self.round._refuse('fixed_dispatch_changed','lineage')
            return invoke(self,name,*args,**kwargs)
        try:
            with readonly_source_boundary('lineage'),private_lineage_review() as round:
                self.round=round;fixed('_seal');primary=None
                try:
                    options={}
                    if self._tail_admission:options['_tail_admission']=True
                    if self._namespace_batch:options['_native_namespace']=True
                    checkpoint=receipts.receipt_checkpoint(self.journal,**options)
                    with checkpoint as pool:
                        if self._namespace_batch:
                            # Establish the ORIGINAL complete receipt and pins;
                            # do not invent a namespace before its lazy open.
                            _READ(self.journal,json.loads(self.receipt_json[0]))
                        with (namespace.read_batch(pool._namespace_identity,round)
                                if self._namespace_batch else nullcontext()) as batch:
                            with (receipt_window.open_window(self.journal,self.receipt_json)
                                    if self._receipt_read_window else nullcontext()) as window:
                                self.report['phase']='original_local_sweeps';token=_SCOPE.set(self)
                                try:
                                    fixed('_permission')
                                    for _ in range(2):
                                        for node,kind,args in self.work:fixed('_local',node,kind,args)
                                    fixed('_permission')
                                except BaseException as error:primary=error;raise
                                finally:_SCOPE.reset(token)
                                fixed('_work_complete')
                                self.report['phase']='fixed_terminal_receipts';fixed('_terminal')
                                self.report['phase']='receipt_resource_close'
                            if window is not None:
                                self.report['readonly_receipt_window']=dict(complete=window.closed and not window.failed,
                                    reads=window.reads,authoring_authorized=False)
                    if batch is not None:
                        self.report['namespace_batch']=dict(complete=batch.complete,checks=batch.checks,
                            state_uncertain=batch.state_uncertain,authoring_authorized=False)
                except BaseException as cleanup:
                    if primary is not None and cleanup is not primary:
                        self.raw_errors.append(cleanup)
                        try:primary.lineage_cleanup_error=cleanup
                        except BaseException as attachment:self.raw_errors.append(attachment)
                        raise primary
                    raise
                self.report['receipt_resources']=pool.resource_evidence()
                if not self.report['receipt_resources']['closure_complete']:self._deny('unknown_receipt_closure')
                self.report['phase']='closed_resource_seal'
                fixed('_seal')  # Includes changes made by final resource closers.
                # Immutable receipt closure is not proof that the revocable
                # Token/claim/source/lease stayed valid during those closers.
                # Keep the pre-authority memory seal, freshly re-read ALL
                # original authority, then seal again after that observation.
                self.report['phase']='closed_resource_authority'
                fixed('_permission')
                self.report['phase']='final_authority_seal'
                fixed('_seal')
            self.report.update(complete=True,phase='completed_read_review',local_nodes=len(self.work),
                new_claims_acquired=False,dispatch_policy_modified_by_review=False)
            self.report['counts']['total_fresh_permission_checks']=len(self.audit)-self.audit_start
            return self.report
        except BaseException as error:
            self.raw_errors.append(error)
            self.report.update(complete=False,failed_phase=self.report['phase'],phase='failed_read_review',original_error_retained=True)
            if 'batch' in locals() and batch is not None:
                self.report['namespace_batch']=dict(complete=batch.complete,checks=batch.checks,
                    state_uncertain=batch.state_uncertain,authoring_authorized=False)
            if 'pool' in locals():
                try:self.report['receipt_resources']=pool.resource_evidence()
                except BaseException as diagnostic:
                    self.raw_errors.append(diagnostic)
                    self.report['receipt_resources_unknown']=True
            for value in self.objects:
                fields=object.__getattribute__(value,'__dict__');fields['failed']=True
                errors=fields.get('raw_errors')
                if type(errors) is list and all(error is not old for old in errors):errors.append(error)
            try:error.original_lineage_round=self
            except BaseException as attachment:self.raw_errors.append(attachment)
            raise


_FRAME_IMPL={name:(getattr(_OriginalLineageRound,name),getattr(_OriginalLineageRound,name).__code__)
    for name in ('__init__','_deny','_implementations','_control_memory','_seal','defer','_defer_original',
                 'member_vector_binding','_member_vector_binding','_permission','_local','_terminal','_work_complete','run')}


def _fixed_call(frame,name,*args,**kwargs):
    for member,(function,code) in _FRAME_IMPL.items():
        if inspect.getattr_static(frame,member) is not function or function.__code__ is not code:
            raise frame.round._refuse('frame_implementation_changed','lineage')
    function,code=_FRAME_IMPL[name]
    return function(frame,*args,**kwargs)


def review_original_lineage(tail,permission,*,evidence,owned=None,claimant=None,metadata=None):
    """One complete private read round; NEVER public/native write admission."""
    current=scope.ACTIVE.get()
    if current is not None:
        if type(current) is not _OriginalLineageRound:raise ValueError('Unknown original lineage obligation owner')
        current._deny('nested_review')
    return _OriginalLineageRound(tail,permission,evidence,owned,claimant,metadata).run()


def review_original_mode_owner(owner,*,evidence,_binary_members=False,_tail_admission=False,_compact_weights=False,_namespace_batch=False,
                               _terminal_inline_batch=False,_compact_prefix=False,_receipt_read_window=False):
    """Private composite read round, explicit or eligible bound-owner routing.

    The entire original owner body and its ancestry share ONE owned receipt
    checkpoint/write fence. Success remains after resource close + full seal;
    no borrowed pool, early closure, cached permission, new claim or dispatch.
    """
    if type(_binary_members) is not bool:raise ValueError('Exact private binary member selection required')
    if type(_tail_admission) is not bool:raise ValueError('Exact private receipt admission selection required')
    if type(_compact_weights) is not bool:raise ValueError('Exact private compact weight selection required')
    if type(_namespace_batch) is not bool:raise ValueError('Exact private namespace batch selection required')
    if type(_terminal_inline_batch) is not bool:raise ValueError('Exact private terminal inline selection required')
    if type(_compact_prefix) is not bool:raise ValueError('Exact private compact prefix selection required')
    if type(_receipt_read_window) is not bool:raise ValueError('Exact private receipt window selection required')
    if _receipt_read_window and not (_namespace_batch and _tail_admission):
        raise ValueError('Receipt window requires original namespace and tail admission')
    if _terminal_inline_batch and not _namespace_batch:
        raise ValueError('Inline terminal verification requires the original namespace batch')
    fields=_fields(owner,NewPlaylistModeOwner)
    try:
        current=scope.ACTIVE.get()
        if current is not None:
            if type(current) is not _OriginalLineageRound:raise ValueError('Unknown original lineage obligation owner')
            current._deny('nested_mode_review')
        if receipts._active.get() is not None:
            raise ValueError('Composite mode review requires its own complete lifetime')
        frame=_OriginalLineageRound(fields['container'],fields['permission'],evidence,
            fields['metadata'].owned,owner,fields['metadata'],mode_owner=owner,_binary_members=_binary_members,
            _tail_admission=_tail_admission,_compact_weights=_compact_weights,_namespace_batch=_namespace_batch,
            _terminal_inline_batch=_terminal_inline_batch,_compact_prefix=_compact_prefix,
            _receipt_read_window=_receipt_read_window)
        return frame.run()
    except BaseException as error:
        fields['failed']=True
        errors=fields.get('raw_errors')
        if type(errors) is list and all(error is not old for old in errors):errors.append(error)
        error.mode_owner=owner
        error.mode_owner_read_review_failure=dict(complete=False,
            phase='read_round' if 'frame' in locals() else 'construction',
            original_error_retained=True,authoring_authorized=False,release_authorized=False)
        raise


def review_original_active_member(owner,*,evidence):
    """Complete read-only composition, also used by the exact bound guard.

    The issued parent must ALREADY belong to this active owner. Both original
    parent calls are obligations within the same two complete local sweeps,
    not cached success. No new claims, SDK call or early release is permitted.
    """
    fields=_fields(owner,NewPlaylistSoundCoordinator)
    try:
        current=scope.ACTIVE.get()
        if current is not None:
            if type(current) is not _OriginalLineageRound:
                raise ValueError('Unknown original lineage obligation owner')
            current._deny('nested_active_member_review')
        if receipts._active.get() is not None:
            raise ValueError('Active member review requires its own complete lifetime')
        frame=_OriginalLineageRound(fields['container'],fields['permission'],evidence,
            fields['owned'],owner,None,active_member_owner=owner,
            _tail_admission=True,_namespace_batch=True)
        return frame.run()
    except BaseException as error:
        fields['failed']=True
        errors=fields.get('raw_errors')
        if type(errors) is list and all(error is not old for old in errors):errors.append(error)
        error.active_member_read_review_failure=dict(complete=False,
            phase='read_round' if 'frame' in locals() else 'construction',
            original_error_retained=True,authoring_authorized=False,release_authorized=False)
        raise


_ACTIVE_MEMBER_REVIEW_ENTRY=(review_original_active_member,review_original_active_member.__code__)


def review_original_weight_owner(owner,*,evidence,_compact_weights=False,_binary_members=False,
                                 _tail_admission=False,_namespace_batch=False,_compact_prefix=False,_receipt_read_window=False):
    """Private weight read round, explicit or eligible default; never admission.

    Keeps one owned receipt checkpoint around both original local sweeps and
    all eight member edges per weight guard. No parent pool is borrowed.
    All private selections remain explicit/default-OFF and use the SAME
    complete frame. No alternate reader, claim, resource limit or permission.
    """
    if type(_compact_weights) is not bool:raise ValueError('Exact private compact weight selection required')
    if type(_binary_members) is not bool:raise ValueError('Exact private weight binary member selection required')
    if type(_tail_admission) is not bool:raise ValueError('Exact private weight receipt admission selection required')
    if type(_namespace_batch) is not bool:raise ValueError('Exact private weight namespace selection required')
    if type(_compact_prefix) is not bool:raise ValueError('Exact private compact prefix selection required')
    if type(_receipt_read_window) is not bool:raise ValueError('Exact private receipt window selection required')
    if _receipt_read_window and not (_namespace_batch and _tail_admission):
        raise ValueError('Receipt window requires original namespace and tail admission')
    fields=_fields(owner,NewPlaylistWeightCoordinator)
    try:
        current=scope.ACTIVE.get()
        if current is not None:
            if type(current) is not _OriginalLineageRound:raise ValueError('Unknown original lineage obligation owner')
            current._deny('nested_weight_review')
        if receipts._active.get() is not None:
            raise ValueError('Weight read review requires its own complete lifetime')
        options={'_compact_weights':True} if _compact_weights else {}
        if _binary_members:options['_binary_members']=True
        if _tail_admission:options['_tail_admission']=True
        if _namespace_batch:options['_namespace_batch']=True
        if _compact_prefix:options['_compact_prefix']=True
        if _receipt_read_window:options['_receipt_read_window']=True
        frame=_OriginalLineageRound(fields['member'],fields['permission'],evidence,
            fields['owned'],owner,None,weight_owner=owner,**options)
        return frame.run()
    except BaseException as error:
        fields['failed']=True
        errors=fields.get('raw_errors')
        if type(errors) is list and all(error is not old for old in errors):errors.append(error)
        error.new_playlist_weight_coordinator=owner
        error.weight_owner_read_review_failure=dict(complete=False,
            phase='read_round' if 'frame' in locals() else 'construction',
            original_error_retained=True,authoring_authorized=False,release_authorized=False)
        raise
