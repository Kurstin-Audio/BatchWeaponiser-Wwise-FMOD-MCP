"""Fixed creation ports for the original owner; no network/SDK or XML writer.

dispatch is trusted repository composition, never MCP input. Native Bridge
session/capacity/export admission remains separate. No reconnect or release.
"""
from contextlib import nullcontext
from copy import deepcopy
import inspect
import os
import re
import threading
from types import MethodType
from functools import wraps

from batchweaponiser.fmod.fmod_new_playlist_mode_journal import NewPlaylistModeJournal
from batchweaponiser.fmod.fmod_new_playlist_mode_permission import NewPlaylistModePermissionGuard
from batchweaponiser.fmod.fmod_new_playlist_mode_transport import NewPlaylistModeTransport
from batchweaponiser.fmod.fmod_private_review_fence import private_sdk_dispatch
from batchweaponiser.fmod.fmod_scalars import _json
from batchweaponiser.fmod.fmod_state import canonical_plan_hash
from batchweaponiser.fmod.fmod_core import retain_failure_details
from batchweaponiser.fmod.fmod_native_lineage_receipts import native_lineage_receipts as _native_lineage_receipts
from batchweaponiser.fmod.fmod_native_lineage_receipts import native_mode_verification_receipts as _native_mode_verification_receipts
from batchweaponiser.fmod.fmod_creation_exchange_history import CreationExchangeHistory

_NATIVE_LINEAGE_RECEIPT_ENTRY=(_native_lineage_receipts,_native_lineage_receipts.__code__)
_NATIVE_MODE_VERIFICATION_RECEIPT_ENTRY=(_native_mode_verification_receipts,_native_mode_verification_receipts.__code__)

_OPENING = frozenset(('planId', 'planHash', 'creationSessionKey', 'initializationSha256'))
_PHASES = ('birth', 'placement', 'track', 'container', 'member', 'weights', 'mode', 'native_mode')
_JOURNAL = dict(birth='event_birth_intent', placement='event_placement_prepared',
                track='track_birth_intent', container='container_birth_intent',
                member='playlist_sound_prepared', weights='playlist_weight_prepared',native_mode='journal_prepare')
_SITES = dict(birth='event_birth', placement='event_placement', track='track_birth',
              container='container_birth', member='playlist_member', weights='playlist_weight')


def _fixed(value, kind, table):
    if type(value) is not kind:
        raise ValueError('Exact original fixed creation port required')
    for name, function, code, defaults in table:
        if (inspect.getattr_static(value, name) is not function or function.__code__ is not code
                or function.__defaults__ is not defaults or function.__kwdefaults__ is not None):
            raise ValueError('Original fixed creation implementation changed')
    for name, descriptor, getter_code, setter_code in _RPC_PROPERTIES if kind is FixedPlaylistCreationRpc else ():
        if (inspect.getattr_static(value, name) is not descriptor
                or descriptor.fget.__code__ is not getter_code or descriptor.fset.__code__ is not setter_code):
            raise ValueError('Original RPC history access changed')
    if (_exchange_rows is not _ROW_READER_ENTRY[0]
            or _exchange_rows.__code__ is not _ROW_READER_ENTRY[1]):
        raise ValueError('Original RPC history reader changed')


def _require_rpc(rpc):
    _fixed(rpc, FixedPlaylistCreationRpc, _RPC_METHODS)
    return FixedPlaylistCreationRpc._guard(rpc)


def _exchange_rows(rpc):
    # The port's original _pins still establishes actual RPC authority. Plain
    # DATA fixtures retain their existing iterable ABI, with no new authority.
    if type(rpc) is FixedPlaylistCreationRpc:
        return FixedPlaylistCreationRpc._exchange_rows(rpc)
    return iter(rpc.exchanges)


class FixedPlaylistCreationRpc:
    def __init__(self, permission, opening, *, dispatch, live_guard):
        if (type(permission) is not NewPlaylistModePermissionGuard or permission.failed
                or type(permission.journal) is not NewPlaylistModeJournal
                or not callable(dispatch) or not callable(live_guard)):
            raise ValueError('Original consumed permission/journal and fixed repository calls required')
        journal = permission.journal
        if (type(opening) is not dict or set(opening) != _OPENING
                or any(type(key) is not str for key in opening)
                or type(opening['planId']) is not str
                or opening['planId'] != journal.contract['creation_plan']['id']
                or opening['initializationSha256'] != journal.expected
                or any(type(opening[key]) is not str or not re.fullmatch('[0-9a-f]{64}', opening[key])
                       for key in _OPENING - {'planId'})
                or opening['planHash'] != canonical_plan_hash(permission.execution)):
            raise ValueError('Exact consumed execution and creation RPC opening required')
        self.permission = permission
        self.journal = journal
        self.opening = deepcopy(opening)
        self.dispatch = dispatch
        self.live_guard = live_guard
        self._original = (permission, journal, _json(opening), dispatch, live_guard,
                          os.getpid(), threading.current_thread())
        self.failed = False
        self.busy = False
        self.writes_may_have_applied = False
        self.state_uncertain = False
        self._exchange_history = None
        self.exchanges = []
        self.raw_errors = []
        self._guard()

    @property
    def exchanges(self):
        try:
            history = self._history(diagnostic=True)
            if history is not None:
                rows = CreationExchangeHistory.legacy(history, self)
                self._legacy_exchanges = rows
                self._exchange_history = None
        except BaseException as error:
            self.failed = True
            self.state_uncertain = True
            self.raw_errors.append(error)
            raise
        return self._legacy_exchanges

    @exchanges.setter
    def exchanges(self, value):
        if vars(self).get('_exchange_history') is not None:
            raise ValueError('Read original compact history before replacing the legacy list')
        self._legacy_exchanges = value

    def _history(self, diagnostic=False):
        history = vars(self).get('_exchange_history')
        if history is not None:
            if (CreationExchangeHistory is not _HISTORY_ENTRY[0]
                    or type(history) is not _HISTORY_ENTRY[0]
                    or inspect.getattr_static(history, 'check_owner') is not _HISTORY_ENTRY[1]
                    or _HISTORY_ENTRY[1].__code__ is not _HISTORY_ENTRY[2]):
                raise ValueError('Original RPC history owner implementation changed')
            _HISTORY_ENTRY[1](history, self, diagnostic)
        return history

    def enable_compact_exchange_history(self):
        """Trusted private composition only; never MCP/Token input or authority."""
        _require_rpc(self)
        if (self.busy or self._history() is not None or type(self._legacy_exchanges) is not list
                or self._legacy_exchanges or self.raw_errors):
            raise ValueError('Only an empty original RPC may select compact history')
        self._exchange_history = CreationExchangeHistory(self)
        _require_rpc(self)

    def _append_exchange(self, row):
        history = self._history()
        if history is None:
            self._legacy_exchanges.append(row)
        else:
            CreationExchangeHistory.append(history, self, row)

    def _complete_exchange(self, row):
        history = self._history()
        if history is not None:
            CreationExchangeHistory.complete(history, self, row)

    def _exchange_rows(self):
        history = self._history()
        return iter(self._legacy_exchanges) if history is None else CreationExchangeHistory.rows(history, self)

    def _last_exchange(self):
        history = self._history(diagnostic=True)
        return self._legacy_exchanges[-1] if history is None else CreationExchangeHistory.last(history, self)

    def _pins(self):
        _fixed(self, FixedPlaylistCreationRpc, _RPC_METHODS)
        permission, journal, opening, dispatch, live_guard, pid, thread = self._original
        if (self.failed or self.permission is not permission or self.journal is not journal
                or permission.journal is not journal or journal.failed
                or self.dispatch is not dispatch or self.live_guard is not live_guard
                or os.getpid() != pid or threading.current_thread() is not thread
                or _json(self.opening) != opening):
            raise ValueError('Original creation RPC identity/session changed or failed')
        self._history()
        return permission, journal, dispatch, live_guard

    def _guard(self):
        from batchweaponiser.fmod.fmod_creation_guard_phase import creation_guard_phase, _GUARD_ENTRY
        from batchweaponiser.fmod.fmod_creation_read_reservation import creation_guard_sources, _GUARD_SOURCE_ENTRY
        if creation_guard_phase is not _GUARD_ENTRY[0] or creation_guard_phase.__code__ is not _GUARD_ENTRY[1]:
            raise ValueError('Original creation guard-phase entry changed')
        if creation_guard_sources is not _GUARD_SOURCE_ENTRY[0] or creation_guard_sources.__code__ is not _GUARD_SOURCE_ENTRY[1]:
            raise ValueError('Original creation guard-source entry changed')
        with creation_guard_phase(self):
            with creation_guard_sources(self):
                _fixed(self, FixedPlaylistCreationRpc, _RPC_METHODS)
                permission, journal, _, live_guard = self._pins()
                permission()
                _fixed(self, FixedPlaylistCreationRpc, _RPC_METHODS)
                if live_guard() is not True:
                    raise ValueError('Original live creation guard refused')
                _fixed(self, FixedPlaylistCreationRpc, _RPC_METHODS)
                self._pins()
                journal._guard()
                permission()
                _fixed(self, FixedPlaylistCreationRpc, _RPC_METHODS)
                self._pins()

    def _mode_guard(self):
        # Identical authority schedule to the preceding anonymous wrapper,
        # now an exact statically verifiable method for the wire reader.
        return _require_rpc(self) is None

    def _stop(self, error, row, sent):
        # Exception attributes are diagnostics, never proof that this RPC has
        # already stopped. They may be forged, descriptors, or unwritable.
        if self.failed is True and any(prior is error for prior in self.raw_errors):
            return error
        self.failed = True
        self.state_uncertain = self.state_uncertain or sent or self.writes_may_have_applied
        self.raw_errors.append(error)
        row.update(error=dict(type='BaseException',
                              message='<unavailable: original exception retained>', details=None),
                   writes_may_have_applied=self.writes_may_have_applied,
                   state_uncertain=self.state_uncertain)
        for field, read in (('type', lambda: type(error).__name__), ('message', lambda: str(error)),
                            ('details', lambda: getattr(error, 'details', None))):
            try:
                row['error'][field] = read()
            except BaseException as secondary:
                self.raw_errors.append(secondary)
                row['diagnostics_complete'] = False
                row.setdefault('diagnostic_fields_unavailable', []).append(field)
        try:
            error.creation_rpc = self
        except BaseException as secondary:
            self.raw_errors.append(secondary)
            row['diagnostics_complete'] = False
            row.setdefault('diagnostic_fields_unavailable', []).append('creation_rpc_attachment')
        try:
            exchanges = self.exchanges
            if not any(previous is row for previous in exchanges):
                exchanges = [*exchanges, row]
            retain_failure_details(error, creation_rpc_failure=dict(
                command=row['command'], request=deepcopy(row.get('request')), reply=deepcopy(row['reply']),
                exchanges=deepcopy(exchanges), writes_may_have_applied=self.writes_may_have_applied,
                state_uncertain=self.state_uncertain, native_qualified=False, release_authorized=False))
        except BaseException as secondary:
            self.raw_errors.append(secondary)
            row['diagnostics_complete'] = False
            row.setdefault('diagnostic_fields_unavailable', []).append('failure_details_attachment')
            try:
                error.creation_rpc_diagnostic_error = secondary
            except BaseException as attachment_error:
                self.raw_errors.append(attachment_error)
                row['diagnostic_fields_unavailable'].append('diagnostic_error_attachment')
        return error

    def _call(self, kind, verb, operation_id=None, payload=None, before_send=None):
        row = dict(command=str(kind) + '.' + str(verb), reply=None)
        try:
            self._append_exchange(row)
        except BaseException as error:
            raise self._stop(error, row, False)
        sent = False
        if self.busy:
            raise self._stop(ValueError('Creation RPC cannot reenter'), row, False)
        self.busy = True
        try:
            _require_rpc(self)
            member = kind in ('member', 'weights')
            if (type(kind) is not str or kind not in _PHASES or type(verb) is not str
                    or (member and (type(operation_id) is not str or not re.fullmatch('[A-Za-z0-9_.-]{1,128}', operation_id)))
                    or (not member and operation_id is not None)):
                raise ValueError('Fixed original creation phase/operation required')
            allowed = ('open', 'prepare_next', 'accept_journal', 'write_prepared', 'read_report', 'acknowledge_report') if kind == 'mode' else ('open', 'prepare', 'accept', 'write', 'current')
            if (verb not in allowed or verb == 'current' and not (member or kind=='native_mode')
                    or kind=='native_mode' and 'native_mode' not in self.journal.contract):
                raise ValueError('Fixed original creation verb required')
            request = deepcopy(self.opening)
            if member:
                request['operationId'] = operation_id
            if kind == 'mode' and verb != 'open':
                request['payload'] = deepcopy(payload)
            elif verb == 'accept':
                if type(payload) is not dict or set(payload) != {'receipt', 'proof'}:
                    raise ValueError('Exact original journal proof required')
                request.update(deepcopy(payload))
            elif payload is not None:
                raise ValueError('Unexpected creation RPC arguments')
            _json(request)
            row['request'] = deepcopy(request)
            if before_send is not None:
                before_send()
            _fixed(self, FixedPlaylistCreationRpc, _RPC_METHODS)
            self._pins()
            site = None
            if kind == 'mode':
                site = {'open': 'mode_journal_ack', 'accept_journal': 'mode_journal_ack',
                        'acknowledge_report': 'mode_report_ack', 'write_prepared': 'mode_transport_write'}.get(verb)
            elif kind=='native_mode':
                site={'open':'mode_journal_ack','accept':'mode_journal_ack','write':'mode_transport_write'}.get(verb)
            elif verb in ('open', 'accept', 'write'):
                site = _SITES[kind] + ('_ack' if verb != 'write' else '')
            # This exclusion spans the physical callback, not its preceding
            # permission/journal reads. Original outer coordinator gates stay.
            with private_sdk_dispatch(site) if site else nullcontext():
                if verb in ('write', 'write_prepared'):
                    self.writes_may_have_applied = True
                sent = True
                from batchweaponiser.fmod.fmod_creation_guard_phase import creation_callback_phase, _CALLBACK_ENTRY
                if creation_callback_phase is not _CALLBACK_ENTRY[0] or creation_callback_phase.__code__ is not _CALLBACK_ENTRY[1]:
                    raise ValueError('Original creation callback-phase entry changed')
                with creation_callback_phase(self):
                    reply = self._original[3](row['command'], request)
                    row['reply'] = deepcopy(reply)  # retain BEFORE any post-call guard, including phase closure
            _require_rpc(self)
            self._complete_exchange(row)
            return reply
        except BaseException as error:
            raise self._stop(error, row, sent)
        finally:
            self.busy = False

    def open(self, kind, operation_id=None):
        result = self._call(kind, 'open', operation_id)
        if type(result) is not dict or set(result) != {'opened'} or result['opened'] is not True:
            try:
                row = self._last_exchange()
            except BaseException as error:
                row = dict(command=str(kind)+'.open', request=deepcopy(self.opening), reply=result)
                raise self._stop(error, row, True)
            raise self._stop(ValueError('Original creation phase opening reply required'), row, True)
        return _CreationPort(self, kind, operation_id)


def _port_action(body):
    code = body.__code__
    @wraps(body)
    def call(self, *args):
        rpc = object.__getattribute__(self, '_original')[0]
        try:
            _fixed(self, _CreationPort, _PORT_METHODS)
            if body.__code__ is not code:
                raise ValueError('Original creation port body changed')
            return body(self, *args)
        except BaseException as error:
            if rpc.failed is True and any(prior is error for prior in rpc.raw_errors):
                raise
            row = dict(command='port.' + body.__name__, reply=None)
            try:
                rpc._append_exchange(row)
            except BaseException as secondary:
                rpc.raw_errors.append(secondary)
            raise rpc._stop(error, row, False)
    return call


class _CreationPort:
    def __init__(self, rpc, kind, operation_id):
        self.rpc, self.kind, self.operation_id = rpc, kind, operation_id
        self._original = (rpc, kind, operation_id)
        self.pending = None
        self.receipt = None

    def _pins(self):
        _fixed(self, _CreationPort, _PORT_METHODS)
        rpc, kind, operation = self._original
        if self.rpc is not rpc or self.kind != kind or self.operation_id != operation:
            raise ValueError('Original creation port phase changed')
        _require_rpc(rpc)
        return rpc

    @_port_action
    def prepare(self):
        return self.prepare_next()

    @_port_action
    def prepare_next(self):
        rpc = self._pins()
        result = rpc._call(self.kind, 'prepare', self.operation_id)
        if self.kind in ('birth', 'track', 'container'):
            self.pending = deepcopy(result['intent'])
        elif self.kind == 'placement':
            self.pending = None if result == {'completed': True} else deepcopy(result)
        else:
            self.pending = deepcopy(result['entry']) if result.get('stage') == 'awaiting_journal' else None
        self.receipt = None
        return result

    def _verify(self):
        rpc = self._pins()
        if self.pending is None or self.receipt is None:
            raise ValueError('Original pending persisted creation journal required')
        rpc.journal.verify(self.receipt, stage=_JOURNAL[self.kind], value=self.pending)
        if self.kind=='track' and 'native_track' in rpc.journal.contract:
            completions=[row for row in _exchange_rows(rpc) if row['command']=='birth.accept'
                and type(row.get('reply')) is dict and row['reply'].get('birth_held') is True]
            if len(completions)!=1:raise ValueError('Original completed native parent receipt required for Track dispatch')
            parent=completions[0]['request']['proof']['entry']
            from batchweaponiser.fmod.fmod_native_track_intent import verify_native_track_intent
            verify_native_track_intent(rpc.journal,self.receipt,self.pending,parent_record=parent['observed_record'],
                parent_receipt=parent['observed_receipt'],
                expected_identity=self.pending['before']['identity_observations'][0]['identity'])
        if self.kind=='container' and 'native_container' in rpc.journal.contract:
            from batchweaponiser.fmod.fmod_native_container_intent import verify_native_container_intent
            verify_native_container_intent(rpc.journal,self.receipt,self.pending,**self._native_container_lineage())
        if self.kind=='member' and 'native_members' in rpc.journal.contract:
            operations=rpc.journal.contract['native_members']['operations']
            indices=[i for i,row in enumerate(operations) if row['operation_id']==self.operation_id]
            if len(indices)!=1:raise ValueError('Exact native member operation required for parent receipt')
            index=indices[0]
            rows=[row for row in _exchange_rows(rpc) if type(row.get('reply')) is dict and (
                index==0 and row['command']=='container.accept' and row['reply'].get('container_held') is True
                or index>0 and row['command']=='member.accept' and row['request']['operationId']==operations[index-1]['operation_id']
                    and row['reply'].get('member_held') is True)]
            if len(rows)!=1:raise ValueError('Original completed same-RPC native parent required before member write')
            parent=rows[0]['request']['proof']['entry']
            if _json(self.pending['parent_observed_receipt'])!=_json(parent['observed_receipt']):
                raise ValueError('Native member original parent receipt changed')
            rpc.journal.verify(parent['observed_receipt'],stage='container_birth_observed' if index==0 else 'playlist_sound_held',
                value=parent['observed_record'])
        if self.kind=='weights' and 'native_weights' in rpc.journal.contract:
            members=self._native_weight_members()
            parent=members[-1]['entry']
            if _json(self.pending['parent_observed_receipt'])!=_json(parent['observed_receipt']):
                raise ValueError('Native weights original parent receipt changed')
        if self.kind=='native_mode':
            lineage=self.native_mode_lineage()
            if _json(self.pending['parent_observed_receipt'])!=_json(lineage['parent_receipt']):
                raise ValueError('Native mode original parent receipt changed')
            writes=[row for row in _exchange_rows(rpc) if row['command']=='native_mode.write' and type(row.get('reply')) is dict]
            from batchweaponiser.fmod.fmod_native_playlist_mode import review_native_mode_intent
            review_native_mode_intent(self.pending,roles=rpc.journal.contract,owned=lineage['owned'],
                parent_receipt=lineage['parent_receipt'],previous=writes[-1]['reply']['after'] if writes else lineage['parent_frame'],
                expected_identity=rpc.journal.contract['native_birth']['runtime_identity'])

    def _native_weight_members(self):
        """Actual ordered completions on this transport, with fresh disk receipts."""
        rpc=self._pins()
        from batchweaponiser.fmod.fmod_native_birth_contract import validate_native_weights_contract
        spec=validate_native_weights_contract(rpc.journal.contract.get('native_weights'),rpc.journal.contract)
        if self.kind!='weights' or self.operation_id!=spec['operation_id']:
            raise ValueError('Exact native weight operation required')
        declared=rpc.journal.contract['native_members']['operations'];members=[]
        completions=[row for row in _exchange_rows(rpc) if row['command']=='member.accept'
            and type(row.get('reply')) is dict and row['reply'].get('member_held') is True]
        if [row['request']['operationId'] for row in completions]!=[row['operation_id'] for row in declared]:
            raise ValueError('Every original ordered same-RPC member completion required for weights')
        for row in completions:
            entry=row['request']['proof']['entry'];record=entry['observed_record']
            rpc.journal.verify(entry['observed_receipt'],stage='playlist_sound_held',value=record)
            rpc.journal.verify(entry['metadata_receipt'],stage='metadata_final',value=entry['metadata_final'])
            members.append(dict(operation_id=record['operation_id'],
                sound_id=record['steps'][-1]['observed']['returned_identity']['id'],entry=entry))
        return members

    def _native_container_lineage(self):
        rpc=self._pins();parents={}
        for kind,flag in (('birth','birth_held'),('track','track_held')):
            rows=[row for row in _exchange_rows(rpc) if row['command']==kind+'.accept'
                and type(row.get('reply')) is dict and row['reply'].get(flag) is True]
            if len(rows)!=1:raise ValueError('Original completed native Event and Track RPC lineage required')
            parents[kind]=rows[0]['request']['proof']['entry']
        return dict(parent_record=parents['track']['observed_record'],parent_receipt=parents['track']['observed_receipt'],
            event_record=parents['birth']['observed_record'],event_receipt=parents['birth']['observed_receipt'],
            expected_identity=rpc.journal.contract['native_birth']['runtime_identity'])

    def native_mode_lineage(self):
        """Original exchanges and freshly reread receipts, never GUID adoption."""
        rpc=self._pins()
        factory,code=_NATIVE_LINEAGE_RECEIPT_ENTRY
        if _native_lineage_receipts is not factory or factory.__code__ is not code:
            raise ValueError('Original native lineage receipt factory changed')
        factory,code=_NATIVE_MODE_VERIFICATION_RECEIPT_ENTRY
        if _native_mode_verification_receipts is not factory or factory.__code__ is not code:
            raise ValueError('Original native completion receipt factory changed')
        with factory(self,rpc):
            from batchweaponiser.fmod.fmod_native_mode_contract import validate_native_mode_contract
            spec=validate_native_mode_contract(rpc.journal.contract.get('native_mode'),rpc.journal.contract)
            if self.kind!='native_mode':raise ValueError('Exact native mode port required')
            records=[];parents={}
            for kind,flag,stage in (('birth','birth_held','event_birth_observed'),('track','track_held','track_birth_observed'),
                    ('container','container_held','container_birth_observed')):
                rows=[row for row in _exchange_rows(rpc) if row['command']==kind+'.accept'
                    and type(row.get('reply')) is dict and row['reply'].get(flag) is True]
                writes=[row for row in _exchange_rows(rpc) if row['command']==kind+'.write']
                prepares=[row for row in _exchange_rows(rpc) if row['command']==kind+'.prepare']
                if len(rows)!=1 or len(writes)!=1 or len(prepares)!=1:
                    raise ValueError('Original native mode Event/Track/container exchanges required')
                bundle=rows[0]['request']['proof']['entry'];record=bundle['observed_record']
                if (_json(writes[0]['reply'])!=_json(record['observed'])
                        or _json(prepares[0]['reply']['intent'])!=_json(record['observed']['intent'])):
                    raise ValueError('Native mode parent differs from original factory exchanges')
                rpc.journal.verify(record['intent_receipt'],stage={'birth':'event_birth_intent','track':'track_birth_intent',
                    'container':'container_birth_intent'}[kind],value=record['observed']['intent'])
                rpc.journal.verify(bundle['observed_receipt'],stage=stage,value=record)
                rpc.journal.verify(bundle['metadata_receipt'],stage='metadata_final',value=bundle['metadata_final'])
                records.extend(deepcopy(record['independent']['created_records']));parents[kind]=bundle
            members=rpc.journal.contract['native_members']['operations']
            rows=[row for row in _exchange_rows(rpc) if row['command']=='member.accept'
                and type(row.get('reply')) is dict and row['reply'].get('member_held') is True]
            if [row['request']['operationId'] for row in rows]!=[row['operation_id'] for row in members]:
                raise ValueError('Every original ordered native member required for mode handoff')
            groups=[('member',row) for row in rows]
            if spec['parent_stage']=='weights_held':
                rows=[row for row in _exchange_rows(rpc) if row['command']=='weights.accept'
                    and type(row.get('reply')) is dict and row['reply'].get('weights_held') is True]
                if len(rows)!=1:raise ValueError('Original completed native weights required for mode handoff')
                groups.append(('weights',rows[0]))
            for kind,row in groups:
                bundle=row['request']['proof']['entry'];record=bundle['observed_record'];op=row['request']['operationId']
                prefix='playlist_sound' if kind=='member' else 'playlist_weight'
                writes=[item for item in _exchange_rows(rpc) if item['command']==kind+'.write' and item['request']['operationId']==op]
                prepares=[item for item in _exchange_rows(rpc) if item['command']==kind+'.prepare' and item['request']['operationId']==op
                    and type(item.get('reply')) is dict and item['reply'].get('stage')=='awaiting_journal']
                count=4 if kind=='member' else len(rpc.journal.contract['native_weights']['entries'])*4
                if record['operation_id']!=op or len(record['steps'])!=count or len(writes)!=count or len(prepares)!=count:
                    raise ValueError('Complete original native member/weight exchanges required')
                for index,step in enumerate(record['steps']):
                    if (_json(step['observed'])!=_json(writes[index]['reply'])
                            or _json(step['observed']['entry'])!=_json(prepares[index]['reply']['entry'])):
                        raise ValueError('Native mode parent steps differ from original exchanges')
                    rpc.journal.verify(step['receipt'],stage=prefix+'_prepared',value=step['observed']['entry'])
                    rpc.journal.verify(step['observed_receipt'],stage=prefix+'_observed',
                        value={k:step[k] for k in ('receipt','observed','independent')})
                    records.extend(deepcopy(step['independent']['created_records']))
                rpc.journal.verify(bundle['observed_receipt'],stage=prefix+'_held',value=record)
                rpc.journal.verify(bundle['metadata_receipt'],stage='metadata_final',value=bundle['metadata_final'])
                parents['last']=bundle
            birth=parents['birth']['observed_record']['independent']['created_records']
            ids=dict(event_id=parents['birth']['observed_record']['observed']['returned_identity']['id'],
                timeline_id=next(row['id'] for row in birth if row['entity']=='Timeline'),
                track_id=parents['track']['observed_record']['observed']['returned_identity']['id'],
                container_id=parents['container']['observed_record']['observed']['returned_identity']['id'])
            if len({row['id'] for row in records})!=len(records):raise ValueError('Native mode creation identities overlap')
            return dict(owned=ids,created_records=records,birth_records=deepcopy(birth),
                parent_receipt=deepcopy(parents['last']['observed_receipt']),
                parent_record=deepcopy(parents['last']['observed_record']),
                parent_frame=deepcopy(parents['last']['observed_record']['steps'][-1]['observed']['after']))

    @_port_action
    def accept_intent(self, receipt, intent):
        return self.accept_journal(receipt, intent)

    @_port_action
    def accept_journal(self, receipt, entry):
        rpc = self._pins()
        if (self.kind=='native_mode' and self.pending is None and type(entry) is dict and entry.get('kind')=='native_mode_completion'):
            self._verify_native_mode_completion(receipt,entry)
            proof=dict(kind='python_verified_native_mode_completion',session_key=rpc.opening['creationSessionKey'],
                initialization_sha256=rpc.journal.expected,phase='native_mode',receipt=deepcopy(receipt),entry=deepcopy(entry))
            return rpc._call('native_mode','accept',payload=dict(receipt=receipt,proof=proof),
                before_send=lambda:self._verify_native_mode_completion(receipt,entry))
        if (self.kind=='weights' and self.pending is None and type(entry) is dict and entry.get('kind')=='native_weights_completion'):
            self._verify_native_weights_completion(receipt,entry)
            proof=dict(kind='python_verified_native_weights_completion',session_key=rpc.opening['creationSessionKey'],
                initialization_sha256=rpc.journal.expected,phase='weights:'+self.operation_id,receipt=deepcopy(receipt),entry=deepcopy(entry))
            return rpc._call('weights','accept',self.operation_id,dict(receipt=receipt,proof=proof),
                before_send=lambda:self._verify_native_weights_completion(receipt,entry))
        if (self.kind=='member' and self.pending is None and type(entry) is dict and entry.get('kind')=='native_member_completion'):
            self._verify_native_member_completion(receipt,entry)
            proof=dict(kind='python_verified_native_member_completion',session_key=rpc.opening['creationSessionKey'],
                initialization_sha256=rpc.journal.expected,phase='member:'+self.operation_id,receipt=deepcopy(receipt),entry=deepcopy(entry))
            return rpc._call('member','accept',self.operation_id,dict(receipt=receipt,proof=proof),
                before_send=lambda:self._verify_native_member_completion(receipt,entry))
        if (self.kind in ('birth','track','container') and self.pending is None and type(entry) is dict
                and entry.get('kind') == 'native_'+self.kind+'_completion'):
            self._verify_native_completion(receipt, entry)
            proof = dict(kind='python_verified_native_'+self.kind+'_completion',
                session_key=rpc.opening['creationSessionKey'], initialization_sha256=rpc.journal.expected,
                phase=self.kind, receipt=deepcopy(receipt), entry=deepcopy(entry))
            return rpc._call(self.kind, 'accept', payload=dict(receipt=receipt, proof=proof),
                before_send=lambda: self._verify_native_completion(receipt, entry))
        if self.pending is None or _json(entry) != _json(self.pending):
            raise ValueError('Original prepared creation entry required')
        self.receipt = deepcopy(receipt)
        self._verify()
        phase = self.kind + (':' + self.operation_id if self.operation_id else '')
        proof = dict(kind='python_verified_creation_journal', session_key=rpc.opening['creationSessionKey'],
                     initialization_sha256=rpc.journal.expected, phase=phase,
                     receipt=deepcopy(receipt), entry=deepcopy(entry))
        return rpc._call(self.kind, 'accept', self.operation_id,
                         dict(receipt=receipt, proof=proof), self._verify)

    def _verify_native_completion(self, receipt, entry):
        rpc = self._pins()
        fields={'kind','observed_receipt','observed_record','metadata_receipt','metadata_final'}
        if (self.kind not in ('birth','track','container') or self.pending is not None or type(entry) is not dict
                or set(entry)!=fields or entry['kind']!='native_'+self.kind+'_completion'
                or _json(receipt)!=_json(entry['observed_receipt'])):
            raise ValueError('Exact original native birth completion bundle required')
        record=entry['observed_record'];metadata=entry['metadata_final']
        writes=[row for row in _exchange_rows(rpc) if row['command']==self.kind+'.write']
        metadata_key={'birth':'metadata_prefix_verified','track':'track_metadata_prefix_verified','container':'container_metadata_prefix_verified'}[self.kind]
        if (len(writes)!=1 or type(record) is not dict or set(record)!={'intent_receipt','observed','independent'}
                or _json(writes[0]['reply'])!=_json(record['observed'])
                or type(metadata) is not dict or set(metadata)!={metadata_key,'evidence',
                    'native_qualified','full_diffs_verified','release_authorized'}
                or metadata[metadata_key] is not True
                or any(metadata[key] is not False for key in ('native_qualified','full_diffs_verified','release_authorized'))):
            raise ValueError('Native completion must match original RPC result and complete Metadata record')
        from batchweaponiser.fmod.fmod_native_event_birth_intent import verify_native_event_birth_observation
        observed=record['observed'];intent=observed['intent']
        # Independently bind identity to the originally received prepare frame,
        # never to the caller's completed observation alone.
        prepares=[row for row in _exchange_rows(rpc) if row['command']==self.kind+'.prepare']
        if len(prepares)!=1 or _json(prepares[0]['reply']['intent'])!=_json(intent):
            raise ValueError('Original native preparation frame required for completion')
        expected=intent['before']['identity_observations'][0]['identity']
        if self.kind=='birth':
            independent=verify_native_event_birth_observation(rpc.journal,record['intent_receipt'],intent,observed,
                expected_identity=expected)
        elif self.kind=='track':
            completions=[row for row in _exchange_rows(rpc) if row['command']=='birth.accept'
                and type(row.get('reply')) is dict and row['reply'].get('birth_held') is True]
            if len(completions)!=1:raise ValueError('Original completed parent Event RPC required for native Track')
            parent=completions[0]['request']['proof']['entry']
            from batchweaponiser.fmod.fmod_native_track_intent import verify_native_track_observation
            independent=verify_native_track_observation(rpc.journal,record['intent_receipt'],intent,observed,
                parent_record=parent['observed_record'],parent_receipt=parent['observed_receipt'],expected_identity=expected)
        else:
            from batchweaponiser.fmod.fmod_native_container_intent import verify_native_container_observation
            independent=verify_native_container_observation(rpc.journal,record['intent_receipt'],intent,observed,
                **self._native_container_lineage())
        if _json(independent)!=_json(record['independent']):
            raise ValueError('Native completion DATA review differs from original independent result')
        rpc.journal.verify(receipt,stage={'birth':'event_birth_observed','track':'track_birth_observed','container':'container_birth_observed'}[self.kind],value=record)
        rpc.journal.verify(entry['metadata_receipt'],stage='metadata_final',value=metadata)
        self._pins()

    def _verify_native_weights_completion(self,receipt,entry):
        rpc=self._pins()
        if (self.kind!='weights' or self.pending is not None or type(entry) is not dict
                or set(entry)!={'kind','observed_receipt','observed_record','metadata_receipt','metadata_final'}
                or entry['kind']!='native_weights_completion' or _json(receipt)!=_json(entry['observed_receipt'])):
            raise ValueError('Exact original native weight completion bundle required')
        original_members=self._native_weight_members()
        members=[{k:row[k] for k in ('operation_id','sound_id')} for row in original_members]
        record=entry['observed_record'];metadata=entry['metadata_final'];count=len(members)*4
        if (type(record) is not dict or set(record)!={'operation_id','steps'} or record['operation_id']!=self.operation_id
                or type(record['steps']) is not list or len(record['steps'])!=count or type(metadata) is not dict
                or set(metadata)!={'weight_metadata_prefix_verified','evidence','native_qualified','release_authorized'}
                or metadata['weight_metadata_prefix_verified'] is not True or metadata['native_qualified'] is not False
                or metadata['release_authorized'] is not False):
            raise ValueError('Exact complete native weight/Metadata records required')
        writes=[row for row in _exchange_rows(rpc) if row['command']=='weights.write' and row['request']['operationId']==self.operation_id]
        prepares=[row for row in _exchange_rows(rpc) if row['command']=='weights.prepare' and row['request']['operationId']==self.operation_id
            and type(row.get('reply')) is dict and row['reply'].get('stage')=='awaiting_journal']
        containers=[row for row in _exchange_rows(rpc) if row['command']=='container.write']
        if len(writes)!=count or len(prepares)!=count or len(containers)!=1:
            raise ValueError('Original same-RPC container and every native weight exchange required')
        container_id=containers[0]['reply']['returned_identity']['id']
        from batchweaponiser.fmod.fmod_native_weight_coordinator import verify_native_weight_step_observation
        previous=original_members[-1]['entry']['observed_record']['steps'][-1]['observed']['after']
        from batchweaponiser.fmod.fmod_native_event_birth_intent import _stable_view
        for index,step in enumerate(record['steps']):
            if (type(step) is not dict or set(step)!={'receipt','observed','independent','observed_receipt'}
                    or _json(step['observed'])!=_json(writes[index]['reply'])
                    or _json(step['observed']['entry'])!=_json(prepares[index]['reply']['entry'])
                    or type(step['observed']['entry']['sequence']) is not int or step['observed']['entry']['sequence']!=index):
                raise ValueError('Native weight completion differs from original ordered RPC exchanges')
            observed=step['observed'];intent=observed['entry']
            if (_json(_stable_view(intent['before']))!=_json(_stable_view(previous))
                    or _json(intent['parent_observed_receipt'])!=_json(original_members[-1]['entry']['observed_receipt'])):
                raise ValueError('Native weight completion graph/parent continuity changed')
            independent=verify_native_weight_step_observation(observed,intent,step['receipt'],container_id=container_id,
                members=members,roles=rpc.journal.contract,expected_identity=rpc.journal.contract['native_birth']['runtime_identity'])
            if _json(independent)!=_json(step['independent']):raise ValueError('Native weight independent DATA review differs')
            rpc.journal.verify(step['receipt'],stage='playlist_weight_prepared',value=intent)
            rpc.journal.verify(step['observed_receipt'],stage='playlist_weight_observed',value={k:step[k] for k in ('receipt','observed','independent')})
            previous=observed['after']
        rpc.journal.verify(receipt,stage='playlist_weight_held',value=record)
        rpc.journal.verify(entry['metadata_receipt'],stage='metadata_final',value=metadata)
        self._pins()

    def _verify_native_mode_completion(self,receipt,entry):
        rpc=self._pins()
        if (self.kind!='native_mode' or self.pending is not None or type(entry) is not dict
                or set(entry)!={'kind','observed_receipt','observed_record','metadata_receipt','metadata_final'}
                or entry['kind']!='native_mode_completion' or _json(receipt)!=_json(entry['observed_receipt'])):
            raise ValueError('Exact original native mode completion bundle required')
        factory,code=_NATIVE_MODE_VERIFICATION_RECEIPT_ENTRY
        if _native_mode_verification_receipts is not factory or factory.__code__ is not code:
            raise ValueError('Original native completion receipt factory changed')
        with factory(self,rpc):
            lineage=self.native_mode_lineage();record=entry['observed_record'];metadata=entry['metadata_final']
            if (type(record) is not dict or set(record)!={'steps','skipped_fields','current','independent','creation_receipt','creation_record'}
                    or type(record['steps']) is not list or type(metadata) is not dict
                    or set(metadata)!={'metadata_prefix_verified','evidence','native_qualified','full_diffs_verified','release_authorized'}
                    or metadata['metadata_prefix_verified'] is not True
                    or any(metadata[k] is not False for k in ('native_qualified','full_diffs_verified','release_authorized'))):
                raise ValueError('Exact complete native mode/Metadata records required')
            writes=[row for row in _exchange_rows(rpc) if row['command']=='native_mode.write']
            prepares=[row for row in _exchange_rows(rpc) if row['command']=='native_mode.prepare'
                and type(row.get('reply')) is dict and row['reply'].get('stage')=='awaiting_journal']
            finals=[row for row in _exchange_rows(rpc) if row['command']=='native_mode.prepare'
                and type(row.get('reply')) is dict and row['reply'].get('stage')=='completed_held']
            currents=[row for row in _exchange_rows(rpc) if row['command']=='native_mode.current' and type(row.get('reply')) is dict]
            if (len(writes)!=len(record['steps']) or len(prepares)!=len(writes) or len(finals)!=1 or not currents
                    or _json(currents[-1]['reply'])!=_json(record['current'])
                    or _json(finals[0]['reply']['state']['skipped_fields'])!=_json(record['skipped_fields'])):
                raise ValueError('Native mode completion differs from actual prepare/write/current exchanges')
            from batchweaponiser.fmod.fmod_native_playlist_mode import review_native_mode_step,review_native_mode_completion
            observations=[]
            for index,step in enumerate(record['steps']):
                if (type(step) is not dict or set(step)!={'receipt','observed','independent','observed_receipt'}
                        or _json(step['observed'])!=_json(writes[index]['reply'])
                        or _json(step['observed']['entry'])!=_json(prepares[index]['reply']['entry'])):
                    raise ValueError('Native mode completed step differs from original ordered RPC')
                observed=step['observed'];intent=observed['entry']
                proof=review_native_mode_step(observed,intent,step['receipt'],roles=rpc.journal.contract,
                    owned=lineage['owned'],expected_identity=rpc.journal.contract['native_birth']['runtime_identity'])
                if _json(proof)!=_json(step['independent']):raise ValueError('Native mode independent step review differs')
                rpc.journal.verify(step['receipt'],stage='journal_prepare',value=intent)
                rpc.journal.verify(step['observed_receipt'],stage='field_observed',value={k:step[k] for k in ('receipt','observed','independent')})
                observations.append(observed)
            proof=review_native_mode_completion(observations,record['skipped_fields'],record['current'],
                parent_frame=lineage['parent_frame'],parent_receipt=lineage['parent_receipt'],roles=rpc.journal.contract,
                owned=lineage['owned'],expected_identity=rpc.journal.contract['native_birth']['runtime_identity'])
            if _json(proof)!=_json(record['independent']):raise ValueError('Native mode independent completion review differs')
            creation=record['creation_record']
            if (type(creation) is not dict or set(creation)!={'records','proof','before_evidence'}
                    or _json(creation['records'])!=_json(lineage['created_records'])):
                raise ValueError('Original native mode complete creation prefix required')
            # The tracker verifies physical bytes. At the transport boundary bind its
            # durable proof to the ACTUAL same-RPC identities, never caller GUIDs.
            if (creation['proof'].get('kind')!='native_creation_prefix_physical_delta_v1'
                    or _json(creation['proof'].get('native_birth_records'))!=_json(lineage['birth_records'])):
                raise ValueError('Original native mode birth prefix proof required')
            rpc.journal.verify(record['creation_receipt'],stage='creation_preservation',value=creation)
            rpc.journal.verify(receipt,stage='final_held',value=record)
            rpc.journal.verify(entry['metadata_receipt'],stage='metadata_final',value=metadata)
            self._pins()

    def _verify_native_member_completion(self,receipt,entry):
        rpc=self._pins()
        if (self.kind!='member' or self.pending is not None or type(entry) is not dict
                or set(entry)!={'kind','observed_receipt','observed_record','metadata_receipt','metadata_final'}
                or entry['kind']!='native_member_completion' or _json(receipt)!=_json(entry['observed_receipt'])):
            raise ValueError('Exact original native member completion bundle required')
        record=entry['observed_record'];metadata=entry['metadata_final']
        if (type(record) is not dict or set(record)!={'operation_id','steps'} or record['operation_id']!=self.operation_id
                or type(record['steps']) is not list or len(record['steps'])!=4 or type(metadata) is not dict
                or set(metadata)!={'member_metadata_prefix_verified','evidence','native_qualified','release_authorized'}
                or metadata['member_metadata_prefix_verified'] is not True or metadata['native_qualified'] is not False
                or metadata['release_authorized'] is not False):
            raise ValueError('Exact complete native member/Metadata records required')
        writes=[row for row in _exchange_rows(rpc) if row['command']=='member.write' and row['request']['operationId']==self.operation_id]
        prepares=[row for row in _exchange_rows(rpc) if row['command']=='member.prepare' and row['request']['operationId']==self.operation_id
            and type(row.get('reply')) is dict and row['reply'].get('stage')=='awaiting_journal']
        containers=[row for row in _exchange_rows(rpc) if row['command']=='container.write']
        if len(writes)!=4 or len(prepares)!=4 or len(containers)!=1:
            raise ValueError('Original same-RPC container and four member prepare/write exchanges required')
        container_id=containers[0]['reply']['returned_identity']['id']
        from batchweaponiser.fmod.fmod_native_member_coordinator import verify_native_member_step_observation
        for index,step in enumerate(record['steps']):
            if (type(step) is not dict or set(step)!={'receipt','observed','independent','observed_receipt'}
                    or _json(step['observed'])!=_json(writes[index]['reply'])
                    or _json(step['observed']['entry'])!=_json(prepares[index]['reply']['entry'])
                    or type(step['observed']['entry']['sequence']) is not int or step['observed']['entry']['sequence']!=index):
                raise ValueError('Native member completion differs from original ordered RPC exchanges')
            observed=step['observed'];intent=observed['entry']
            independent=verify_native_member_step_observation(observed,intent,step['receipt'],container_id=container_id,
                roles=rpc.journal.contract,expected_identity=rpc.journal.contract['native_birth']['runtime_identity'])
            if _json(independent)!=_json(step['independent']):raise ValueError('Native member independent DATA review differs')
            rpc.journal.verify(step['receipt'],stage='playlist_sound_prepared',value=intent)
            rpc.journal.verify(step['observed_receipt'],stage='playlist_sound_observed',value={k:step[k] for k in ('receipt','observed','independent')})
        rpc.journal.verify(receipt,stage='playlist_sound_held',value=record)
        rpc.journal.verify(entry['metadata_receipt'],stage='metadata_final',value=metadata)
        self._pins()

    @_port_action
    def create_once(self):
        return self.write_prepared()

    @_port_action
    def write_prepared(self):
        rpc = self._pins()
        self._verify()
        result = rpc._call(self.kind, 'write', self.operation_id, before_send=self._verify)
        self.pending = None
        self.receipt = None
        return result

    @_port_action
    def read_current(self):
        return self._pins()._call(self.kind, 'current', self.operation_id)


class FixedPlaylistCreationPorts:
    """Original NewPlaylistCreationOwner ABI, no test-only XML serialization."""
    def __init__(self, rpc):
        if type(rpc) is not FixedPlaylistCreationRpc:
            raise ValueError('Original fixed creation RPC required')
        self.rpc = rpc
        self._original_rpc = rpc

    def _rpc(self):
        _fixed(self, FixedPlaylistCreationPorts, _FACTORY_METHODS)
        rpc = self._original_rpc
        if self.rpc is not rpc:
            raise ValueError('Original creation RPC factory binding changed')
        _require_rpc(rpc)
        _fixed(self, FixedPlaylistCreationPorts, _FACTORY_METHODS)
        if self.rpc is not rpc or self._original_rpc is not rpc:
            raise ValueError('Creation factory changed during guard')
        return rpc

    def event_birth(self): return _factory_rpc(self).open('birth')
    def event_placement(self, birth): return _factory_rpc(self).open('placement')
    def track(self, placement): return _factory_rpc(self).open('track')
    def container(self, track): return _factory_rpc(self).open('container')
    def member_chain(self, previous, metadata, operation_id): return _factory_rpc(self).open('member', operation_id)
    def weights(self, previous, metadata, operation_id): return _factory_rpc(self).open('weights', operation_id)
    def native_mode(self, previous, metadata): return _factory_rpc(self).open('native_mode')

    def mode_transport(self, previous, metadata):
        rpc = _factory_rpc(self)
        rpc.open('mode')
        value = rpc.opening
        opening = dict(planId=value['planId'], planHash=value['planHash'],
                       newPlaylistModeSessionKey=value['creationSessionKey'], initializationSha256=value['initializationSha256'])
        return NewPlaylistModeTransport(rpc.journal, opening,
                                       dispatch=lambda stage, payload: rpc._call('mode', stage, payload=payload),
                                       guard=rpc._mode_guard)


def _table(kind):
    return tuple((name, value, value.__code__, value.__defaults__)
                 for name, value in vars(kind).items() if inspect.isfunction(value))


def _factory_rpc(value):
    _fixed(value, FixedPlaylistCreationPorts, _FACTORY_METHODS)
    return FixedPlaylistCreationPorts._rpc(value)


_RPC_METHODS = _table(FixedPlaylistCreationRpc)
_RPC_PROPERTIES = tuple((name, descriptor, descriptor.fget.__code__, descriptor.fset.__code__)
                        for name, descriptor in vars(FixedPlaylistCreationRpc).items() if type(descriptor) is property)
_ROW_READER_ENTRY = _exchange_rows, _exchange_rows.__code__
_HISTORY_ENTRY = CreationExchangeHistory, CreationExchangeHistory.check_owner, CreationExchangeHistory.check_owner.__code__
_PORT_METHODS = _table(_CreationPort)
_FACTORY_METHODS = _table(FixedPlaylistCreationPorts)


def creation_mode_guard_permission(guard, journal):
    """Identity proof only, NEVER a permission call or arbitrary callback.

    The original transport continues to call its complete RPC guard at every
    old checkpoint. This only identifies the SAME consumed permission for the
    already selected original owner's readonly wire boundary.
    """
    if (type(_MODE_PERMISSION_PIN) is not tuple or len(_MODE_PERMISSION_PIN) != 3
            or _MODE_PERMISSION_ENTRY is not _MODE_PERMISSION_PIN[0]
            or FixedPlaylistCreationRpc is not _MODE_PERMISSION_PIN[1] or _RPC_METHODS is not _MODE_PERMISSION_PIN[2]):
        raise ValueError('Original creation mode permission identity bindings changed')
    if type(guard) is not MethodType or type(guard.__self__) is not FixedPlaylistCreationRpc:
        return None
    rpc = guard.__self__
    _fixed(rpc, FixedPlaylistCreationRpc, _RPC_METHODS)
    if guard.__func__ is not FixedPlaylistCreationRpc._mode_guard:
        return None
    permission, original_journal, _, _ = FixedPlaylistCreationRpc._pins(rpc)
    if original_journal is not journal or permission.journal is not journal:
        raise ValueError('Same original creation RPC journal/permission required')
    return permission


_MODE_PERMISSION_ENTRY = creation_mode_guard_permission, creation_mode_guard_permission.__code__
_MODE_PERMISSION_PIN = _MODE_PERMISSION_ENTRY, FixedPlaylistCreationRpc, _RPC_METHODS
