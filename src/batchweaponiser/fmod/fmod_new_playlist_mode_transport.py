"""Fixed private RPC transport; owning native adapter/export admission separate.

dispatch is a trusted repository call primitive, never MCP JSON or JavaScript.
No generic method, reconnect/replay, permission mint or protection release.
"""
from copy import deepcopy
import inspect
import re
from types import FunctionType,CodeType
from batchweaponiser.fmod.fmod_new_playlist_mode_journal import NewPlaylistModeJournal
from batchweaponiser.fmod.fmod_new_playlist_mode_receipts import verify_new_playlist_mode_report_receipt
from batchweaponiser.fmod.fmod_receipt_checkpoint import read_original_receipt
import json
from batchweaponiser.fmod.fmod_private_review_fence import private_sdk_dispatch,require_private_dispatch_allowed
from batchweaponiser.fmod.fmod_bounded_source_epoch import readonly_source_boundary
from batchweaponiser.fmod.fmod_core import retain_failure_details


def _fixed_call_methods(value,kind,rows):
    """Static original methods; never invoke a replacement descriptor/body."""
    if NewPlaylistModeTransport is not kind or type(value) is not kind:
        raise ValueError('Original fixed mode transport class required')
    names=('_pins','_guard','_call','read_report')
    if type(rows) is not tuple or len(rows)!=len(names):
        raise ValueError('Original fixed mode transport methods required')
    for name,row in zip(names,rows):
        if (type(row) is not tuple or len(row)!=3 or type(row[0]) is not str or row[0]!=name
                or type(row[1]) is not FunctionType or type(row[2]) is not CodeType
                or inspect.getattr_static(value,name) is not row[1] or row[1].__code__ is not row[2]):
            raise ValueError('Original fixed mode transport method changed')
        defaults=row[1].__defaults__;keywords=row[1].__kwdefaults__
        if name=='_call':
            if (type(defaults) is not tuple or len(defaults)!=1 or defaults[0] is not None
                    or type(keywords) is not dict or len(keywords)!=1
                    or any(type(key) is not str for key in keywords)
                    or 'before_send' not in keywords or keywords['before_send'] is not None):
                raise ValueError('Original fixed mode transport defaults changed')
        elif defaults is not None or keywords is not None:
            raise ValueError('Original fixed mode transport defaults changed')


class NewPlaylistModeTransport:
    def __init__(self,journal,opening,*,dispatch,guard):
        if type(journal) is not NewPlaylistModeJournal or journal.failed or not callable(dispatch) or not callable(guard):
            raise ValueError('Original journal/fixed repository dispatch/owning guard required')
        keys={'planId','planHash','newPlaylistModeSessionKey','initializationSha256'}
        if (type(opening) is not dict or set(opening)!=keys
                or opening['planId']!=journal.contract['creation_plan']['id']
                or opening['initializationSha256']!=journal.expected
                or any(type(opening[key]) is not str or not re.fullmatch('[0-9a-f]{64}',opening[key])
                    for key in keys-{'planId'})):
            raise ValueError('Exact original private mode RPC session binding required')
        self.journal=journal;self.opening=deepcopy(opening);self.dispatch=dispatch;self.guard=guard
        self._original=(journal,deepcopy(opening),dispatch,guard)
        self.failed=False;self.writes_may_have_applied=False;self.exchanges=[];self.raw_errors=[]

    def _pins(self):
        journal,opening,dispatch,guard=self._original
        if self.failed:raise ValueError('Failed original mode transport cannot continue')
        if (self.journal is not journal or self.opening!=opening or self.dispatch is not dispatch
                or self.guard is not guard or journal.failed):
            raise ValueError('Original private mode transport/session authority changed')
        return journal,guard

    def _guard(self):
        journal,guard=self._pins()
        if guard() is not True:raise ValueError('Original private mode transport/session authority changed')
        self._pins();journal._guard();self._pins();return True

    def _call(self,stage,args=None,*,before_send=None):
        row=dict(stage=stage,reply=None);self.exchanges.append(row)
        try:
            binding=_CALL_METHOD_ENTRY
            if (type(binding) is not tuple or len(binding)!=4
                    or type(binding[0]) is not FunctionType or type(binding[1]) is not CodeType):
                raise ValueError('Original mode transport method verifier required')
            fixed,code,kind,methods=binding
            def verify():
                if (_CALL_METHOD_ENTRY is not binding or _fixed_call_methods is not fixed
                        or fixed.__code__ is not code or fixed.__defaults__ is not None or fixed.__kwdefaults__ is not None):
                    raise ValueError('Original mode transport method verifier changed')
                fixed(self,kind,methods)
            verify()
            self._guard();payload={**deepcopy(self.opening),**deepcopy(args or {})}
            if before_send is not None:before_send()
            verify()
            self._pins()
            mutating={'write_prepared':'mode_transport_write','accept_journal':'mode_journal_ack',
                      'acknowledge_report':'mode_report_ack'}
            if type(stage) is not str or stage not in (*mutating,'prepare_next','read_report'):
                require_private_dispatch_allowed('mode_transport_write')
                raise ValueError('Unknown fixed private mode RPC stage')
            if stage=='write_prepared':self.writes_may_have_applied=True
            if stage in mutating:
                with private_sdk_dispatch(mutating[stage]):reply=self.dispatch(stage,payload)
            else:reply=self.dispatch(stage,payload)
            row['reply']=deepcopy(reply)
            # Preserve the complete reply first, then refuse altered methods
            # BEFORE dereferencing any dynamic post-dispatch guard.
            verify()
            self._guard();return reply
        except BaseException as exc:
            self.failed=True;self.raw_errors.append(exc)
            row.update(error=dict(type=type(exc).__name__,message=str(exc),details=getattr(exc,'details',None)),
                writes_may_have_applied=self.writes_may_have_applied,state_uncertain=self.writes_may_have_applied)
            exc.mode_transport=self;raise

    def prepare_next(self):return self._call('prepare_next')
    def write_prepared(self):return self._call('write_prepared')
    def read_report(self,binding,offset):return self._call('read_report',dict(binding=binding,offset=offset))

    def accept_journal(self,receipt,entry):
        try:
            self._guard();self.journal.verify(receipt,stage='journal_prepare',value=entry)
            proof=dict(kind='python_verified_original_journal',session_key=self.opening['newPlaylistModeSessionKey'],
                initialization_sha256=self.journal.expected,receipt=deepcopy(receipt),entry=deepcopy(entry))
            return self._call('accept_journal',dict(receipt=receipt,proof=proof),
                before_send=lambda:self.journal.verify(receipt,stage='journal_prepare',value=entry))
        except BaseException as exc:self._fail(exc)

    def _verify_report_receipt(self,binding,receipt,evidence):
        # This fixed block reads/verifies only. Every original callback still
        # runs; only physical source scans are joined at its entry/exit. The
        # boundary MUST close before _call can dispatch the report ACK.
        try:
            with readonly_source_boundary('receipt'):
                return verify_new_playlist_mode_report_receipt(
                    self.journal,binding,receipt,evidence,guard=self._guard)
        except BaseException as error:
            try:
                retain_failure_details(error,transport_receipt_verification_failure=dict(
                    binding=deepcopy(binding),receipt=deepcopy(receipt),original_evidence=deepcopy(evidence),
                    read_verification=deepcopy(getattr(error,'private_mode_receipt_read',None)),
                    current_ack_dispatched=False,writes_may_have_applied=self.writes_may_have_applied,
                    state_uncertain=True,native_qualified=False,release_authorized=False))
            except BaseException as secondary:error.transport_receipt_diagnostic_error=secondary
            raise

    def acknowledge_report(self,binding,receipt):
        try:
            self._guard()
            if receipt not in self.journal.receipts:raise ValueError('Original retained transport receipt required')
            # Resolve the original journal's exact receipt format. This still
            # reads/verifies persisted bytes; a logical header is not a report
            # body or a substitute for either complete verification below.
            record=json.loads(read_original_receipt(self.journal,receipt).decode('ascii'))
            self._verify_report_receipt(binding,receipt,record['evidence'])
            proof=dict(kind='python_verified_original_report',session_key=self.opening['newPlaylistModeSessionKey'],
                initialization_sha256=self.journal.expected,receipt=deepcopy(receipt),binding=deepcopy(binding))
            return self._call('acknowledge_report',dict(binding=binding,receipt=receipt,proof=proof),
                before_send=lambda:self._verify_report_receipt(binding,receipt,record['evidence']))
        except BaseException as exc:self._fail(exc)

    def _fail(self,exc):
        self.failed=True
        if not any(error is exc for error in self.raw_errors):self.raw_errors.append(exc)
        exc.mode_transport=self;raise exc


_FENCE_TRANSPORT_METHODS=tuple((name,getattr(NewPlaylistModeTransport,name),
    getattr(NewPlaylistModeTransport,name).__code__)
    for name in ('_call','prepare_next','write_prepared','read_report','accept_journal','_verify_report_receipt','acknowledge_report'))
_CALL_METHOD_ENTRY=(_fixed_call_methods,_fixed_call_methods.__code__,NewPlaylistModeTransport,
    tuple((name,inspect.getattr_static(NewPlaylistModeTransport,name),
           inspect.getattr_static(NewPlaylistModeTransport,name).__code__)
          for name in ('_pins','_guard','_call','read_report')))
