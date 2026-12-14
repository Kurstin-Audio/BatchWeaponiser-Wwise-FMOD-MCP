"""Private callback-free owner-field bindings of the six-object birth prefix.

Never invokes authority/ancestry, reads a receipt, touches SDK/project state or
admits a write. Opaque port/context identity is NOT inspection of its state.
Unknown Metadata data refuses rather than silently excluding a component.
"""
from dataclasses import dataclass
import inspect

from batchweaponiser.fmod.fmod_member_binding_snapshot import _fields, _freeze, _reference, _function, _class_functions, _methods, memory_compare_functions
from batchweaponiser.fmod.fmod_new_multisound_coordinator import NewMultiSoundCoordinator, NewMultiSoundHandoff
from batchweaponiser.fmod.fmod_new_track_coordinator import NewTrackCoordinator
from batchweaponiser.fmod.fmod_event_placement_coordinator import EventPlacementCoordinator
from batchweaponiser.fmod.fmod_event_birth_coordinator import EventBirthCoordinator, EventBirthHandoff
from batchweaponiser.fmod.fmod_new_multisound_metadata_io import NewMultiSoundMetadataTracker
from batchweaponiser.fmod.fmod_new_track_metadata_io import NewTrackMetadataTracker
from batchweaponiser.fmod.fmod_event_placement_metadata_io import EventPlacementMetadataTracker
from batchweaponiser.fmod.fmod_event_birth_metadata_io import EventBirthMetadataTracker
from batchweaponiser.fmod.fmod_new_playlist_mode_metadata_io import NewPlaylistModeMetadataTracker
from batchweaponiser.fmod.fmod_scalars import _json
from batchweaponiser.fmod import fmod_compact_literal_binding as _compact


_LAYERS=(NewMultiSoundHandoff, NewMultiSoundCoordinator, NewTrackCoordinator,
         EventPlacementCoordinator, EventBirthHandoff, EventBirthCoordinator)
_EDGES=('_owner','track','placement','birth','_birth')
_PORTS={NewMultiSoundCoordinator:('prepare','accept_intent','create_once'),
        NewTrackCoordinator:('prepare','accept_intent','create_once'),
        EventPlacementCoordinator:('prepare_next','accept_journal','write_prepared'),
        EventBirthCoordinator:('prepare','accept_intent','create_once')}
_REFERENCES=frozenset({'_owner','track','placement','birth','_birth','permission','_permission',
    'journal','_journal','port','live_guard','_metadata_guard','_handoff','_claimant',
    '_container_claimant','_track_claimant'})
_METADATA=frozenset({'metadata','_metadata','_metadata_original','_mode_metadata'})
_TRACKERS=(NewMultiSoundMetadataTracker,NewTrackMetadataTracker,EventPlacementMetadataTracker,
           EventBirthMetadataTracker,NewPlaylistModeMetadataTracker)
_COMPARE_ENTRY=(memory_compare_functions,memory_compare_functions.__code__)
_COMPACT_ENTRY=(_compact.functions,_compact.functions.__code__)


def _compact_functions():
    function,code=_COMPACT_ENTRY
    if _compact.functions is not function or function.__code__ is not code:
        raise ValueError('Original compact prefix literal entry changed')
    return function()


def _compact_capture(value):
    # One wrapper per FIELD preserves the original field-index contract;
    # immutable leaves inside the complete payload need no wrapper each.
    return ('compact_prefix_literal_v2',_compact_functions()[0](value))


def _compact_compare(value,original):
    if (type(original) is not tuple or len(original)!=2
            or type(original[0]) is not str or original[0]!='compact_prefix_literal_v2'):
        raise ValueError('Complete compact prefix literal required')
    _compact_functions()[1](value,original[1])
    return original  # Only after fresh full comparison, never permission.


def _literal_functions(compact):
    if type(compact) is not bool:raise ValueError('Exact compact prefix selection required')
    if not compact:return _freeze,None
    for name,function,code in _COMPACT_HELPERS:
        if globals().get(name) is not function or function.__code__ is not code:
            raise ValueError('Original compact prefix helper changed')
    _compact_functions()
    return _compact_capture,_compact_compare


_COMPACT_HELPERS=tuple((function.__name__,function,function.__code__) for function in
    (_compact_functions,_compact_capture,_compact_compare,_literal_functions))
_LITERAL_ENTRY=(_literal_functions,_literal_functions.__code__)


def _metadata_fields(refs,value,*,_expected=None,_compact_literals=False):
    freeze,compact_compare=_literal_functions(_compact_literals)
    if value is None:return ('none',)
    if type(value) not in _TRACKERS:raise ValueError('Unknown prefix Metadata component')
    fields=_fields(value,type(value))
    if fields.get('failed') is not False:raise ValueError('Failed prefix Metadata component')
    if _expected is not None:
        if type(_expected) is not tuple or len(_expected)!=3:
            raise ValueError('Original complete prefix Metadata binding required')
        function,code=_COMPARE_ENTRY
        if memory_compare_functions is not function or function.__code__ is not code:
            raise ValueError('Original prefix Metadata comparison changed')
        rows,_,compare=function();original_fields=rows(fields,_expected[2])
        if _compact_literals:compare=compact_compare
    data=[]
    for name,item in sorted(fields.items()):
        part=(_function(refs,item) if name in ('journal','guard') else
              freeze(item) if _expected is None else compare(item,original_fields[name]))
        data.append((name,part))
    reference=_reference(refs,value);methods=_class_functions(refs,value,fields)
    if _expected is not None:
        if memory_compare_functions is not function or function.__code__ is not code:
            raise ValueError('Original prefix Metadata comparison changed')
        function()
    return reference,methods,tuple(data)


def _node(value,kind,permission,journal,*,_expected=None,_compact_literals=False):
    freeze,compact_compare=_literal_functions(_compact_literals)
    fields=_fields(value,kind);refs=[value];data=[]
    if (fields.get('failed') is not False
            or fields.get('permission',fields.get('_permission')) is not permission
            or fields.get('journal',fields.get('_journal')) is not journal):
        raise ValueError('Original common prefix context unavailable')
    if _expected is not None:
        function,code=_COMPARE_ENTRY
        if memory_compare_functions is not function or function.__code__ is not code:
            raise ValueError('Original prefix memory comparison changed')
        _,rows,compare=function();original_fields=rows(fields,_expected)
        if _compact_literals:compare=compact_compare
    for name,item in sorted(fields.items()):
        if name in _REFERENCES:part=_function(refs,item)
        elif name in _METADATA:part=_metadata_fields(refs,item,
            _expected=None if _expected is None else original_fields[name],
            _compact_literals=_compact_literals)
        elif name=='_methods':
            if kind not in _PORTS:raise ValueError('Unknown prefix port owner')
            part=_methods(refs,fields['port'],item,required=_PORTS[kind])
        elif name=='_original':
            if type(item) is not tuple:raise ValueError('Original prefix component tuple required')
            part=tuple(_function(refs,entry) for entry in item)
        else:part=freeze(item) if _expected is None else compare(item,original_fields[name])
        data.append((name,part))
    # Only after literal data validation, never dict/str subclass hooks first.
    if kind in _PORTS:
        if (fields.get('attempted') is not True or type(fields.get('report')) is not dict
                or fields['report'].get('ok') is not True or type(fields.get('_completion')) is not str
                or _json(fields['report'])!=fields['_completion']):
            raise ValueError('Original completed prefix owner fields required')
        if '_records_binding' in fields and _json(fields['_records'])!=fields['_records_binding']:
            raise ValueError('Original complete prefix records changed')
        if 'metadata' not in fields:raise ValueError('Explicit prefix Metadata binding required')
        original=fields.get('_original')
        expected=((permission,fields['port'],fields['live_guard'],journal) if kind is EventBirthCoordinator
                  else (permission,fields[_EDGES[_LAYERS.index(kind)]],fields['port'],fields['live_guard'],journal))
        if type(original) is not tuple or len(original)!=len(expected) or any(a is not b for a,b in zip(original,expected)):
            raise ValueError('Original prefix component identities changed')
        if fields['metadata'] is not fields.get('_metadata',fields.get('_metadata_original')):
            raise ValueError('Original prefix Metadata identity changed')
        if fields['metadata'] is not None:
            meta=_fields(fields['metadata'],type(fields['metadata']))
            if meta.get('journal') is not journal or meta.get('guard') is not fields['_metadata_guard']:
                raise ValueError('Original prefix Metadata context changed')
    methods=_class_functions(refs,value,fields)
    if _expected is not None:
        if memory_compare_functions is not function or function.__code__ is not code:
            raise ValueError('Original prefix memory comparison changed')
        function()
    # _class_functions appends references. Freeze refs AFTER collecting these,
    # otherwise numeric reference slots could match while the functions differ.
    return tuple(refs),(methods,tuple(data))


@dataclass(frozen=True,eq=False,repr=False)
class CompletedPrefixBindings:
    _root: object
    _nodes: tuple
    _producer: object
    _code: object

    def __bool__(self):raise TypeError('Prefix owner-field bindings are not permission')

    def summary(self):
        return dict(owner_objects=len(self._nodes),owner_fields_complete=True,
            ancestry_verified=False,receipt_files_verified=False,permission_verified=False,
            sdk_port_state_verified=False,authoring_authorized=False,native_qualified=False,
            public_execution_qualified=False)

    def assert_unchanged(self):
        if capture_completed_prefix_bindings is not self._producer or self._producer.__code__ is not self._code:
            raise ValueError('Original prefix binding producer changed')
        if type(self._nodes) is not tuple or len(self._nodes)!=len(_LAYERS):
            raise ValueError('Complete six-object prefix binding required')
        fresh=self._producer(self._root,_expected=self._nodes)
        if len(fresh._nodes)!=len(self._nodes):raise ValueError('Complete six-object prefix binding required')
        for (refs,data),(observed_refs,observed_data) in zip(self._nodes,fresh._nodes):
            if len(refs)!=len(observed_refs) or any(a is not b for a,b in zip(refs,observed_refs)) or data!=observed_data:
                raise ValueError('Original complete prefix owner-field bindings changed')
        # No True result, writable hash or permission/receipt/SDK claim.


@dataclass(frozen=True,eq=False,repr=False)
class CompactCompletedPrefixBindings(CompletedPrefixBindings):
    """Private active-member full format 2; other frames retain legacy."""
    def assert_unchanged(self):
        if type(self) is not CompactCompletedPrefixBindings:
            raise ValueError('Exact compact prefix binding required')
        function,code=_COMPACT_CLASS_METHOD
        if (CompactCompletedPrefixBindings is not _COMPACT_CLASS
                or inspect.getattr_static(self,'assert_unchanged') is not function
                or function.__code__ is not code):
            raise ValueError('Original compact prefix class implementation changed')
        if capture_completed_prefix_bindings is not self._producer or self._producer.__code__ is not self._code:
            raise ValueError('Original prefix binding producer changed')
        if type(self._nodes) is not tuple or len(self._nodes)!=len(_LAYERS):
            raise ValueError('Complete six-object prefix binding required')
        fresh=self._producer(self._root,_expected=self._nodes,_compact_literals=True)
        for (refs,data),(observed_refs,observed_data) in zip(self._nodes,fresh._nodes):
            if len(refs)!=len(observed_refs) or any(a is not b for a,b in zip(refs,observed_refs)) or data!=observed_data:
                raise ValueError('Original complete compact prefix owner-field bindings changed')


_COMPACT_CLASS=CompactCompletedPrefixBindings
_COMPACT_CLASS_METHOD=(CompactCompletedPrefixBindings.assert_unchanged,
                       CompactCompletedPrefixBindings.assert_unchanged.__code__)


def capture_completed_prefix_bindings(root,*,_expected=None,_compact_literals=False):
    function,code=_LITERAL_ENTRY
    if _literal_functions is not function or function.__code__ is not code:
        raise ValueError('Original prefix literal selection changed')
    function(_compact_literals)
    if _compact_literals:
        function,code=_COMPACT_CLASS_METHOD
        if (CompactCompletedPrefixBindings is not _COMPACT_CLASS
                or inspect.getattr_static(_COMPACT_CLASS,'assert_unchanged') is not function
                or function.__code__ is not code):
            raise ValueError('Original compact prefix class implementation changed')
    if _expected is not None and (type(_expected) is not tuple or len(_expected)!=len(_LAYERS)):
        raise ValueError('Complete six-object prefix binding required')
    current=root;objects=[];seen=set()
    for index,kind in enumerate(_LAYERS):
        fields=_fields(current,kind)
        if id(current) in seen:raise ValueError('Cyclic prefix object graph')
        seen.add(id(current));objects.append(current)
        if index<len(_EDGES):current=fields[_EDGES[index]]
    first=_fields(root,NewMultiSoundHandoff)
    permission,journal=first['_permission'],first['_journal']
    nodes=tuple(_node(value,kind,permission,journal,_expected=None if _expected is None else _expected[index],
        _compact_literals=_compact_literals)
        for index,(value,kind) in enumerate(zip(objects,_LAYERS)))
    # Verify the issued handoff and pre-existing parent claim identities, not
    # a new claim/adoption. All arbitrary identities remain opaque/not admitted.
    container,track,placement,birth_handoff,birth=objects[1:]
    relations=((container,'_handoff',root),(track,'_container_claimant',container),
               (placement,'_track_claimant',track),(birth_handoff,'_claimant',placement),
               (birth,'_handoff',birth_handoff))
    for owner,name,expected in relations:
        if _fields(owner,type(owner)).get(name) is not expected:
            raise ValueError('Original issued prefix handoff/claim identity changed')
    cls=CompactCompletedPrefixBindings if _compact_literals else CompletedPrefixBindings
    return cls(root,nodes,capture_completed_prefix_bindings,
        capture_completed_prefix_bindings.__code__)
