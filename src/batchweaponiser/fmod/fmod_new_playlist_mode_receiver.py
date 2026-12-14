"""Private retained mode-report receiver; not native/Token/lease admission.

Fixed trusted repository transport and owning guard only, never JSON callbacks.
Full report read, independent digest and verified durable publication precede
report ACK. Unknown outcomes are sticky; no replay, inverse or release.
"""
from copy import deepcopy
import inspect
from types import MethodType
from batchweaponiser.fmod.fmod_json_report import read_json_report
from batchweaponiser.fmod.fmod_new_playlist_mode_journal import NewPlaylistModeJournal


def _report_read_authority(receiver):
    """Explicit exact private owner route, not caller-supplied lighter authority."""
    fields=object.__getattribute__(receiver,'__dict__')
    if '_readonly_report_verification' not in fields:return None
    from batchweaponiser.fmod.fmod_new_playlist_mode_owner import NewPlaylistModeOwner,_REPORT_READ_OWNER_GUARD
    method=receiver.guard
    if type(method) is not MethodType or type(method.__self__) is not NewPlaylistModeOwner:
        raise ValueError('Exact original mode owner required for read-only report route')
    owner=method.__self__;function,code=_REPORT_READ_OWNER_GUARD
    if (fields['_readonly_report_verification'] is not True
            or vars(owner).get('_readonly_report_verification') is not True
            or owner.failed or owner.receiver is not receiver or owner._receiver is not receiver
            or method.__func__ is not function or function.__code__ is not code
            or inspect.getattr_static(owner,'_guard') is not function
            or owner.permission is not owner._original[0] or owner.live_guard is not owner._original[3]
            or owner.permission.journal is not receiver.journal):
        raise ValueError('Original private read-only report owner binding changed')
    # Conservative/model ports hold an exclusion around the WHOLE receiver
    # call. Never release/bypass it to enter a nested read review. This is an
    # admission hint BEFORE the candidate starts, not fallback after failure.
    from batchweaponiser.fmod.fmod_private_review_fence import private_review_is_idle
    idle=private_review_is_idle()
    if type(idle) is not bool:raise ValueError('Known original review availability required')
    if not idle:return None
    # Preserve the exact validated OWNER callback, not receiver._guard which
    # would dereference a possibly changed receiver.guard again at exit.
    return owner.permission,owner.live_guard,method


class NewPlaylistModeReportError(ValueError):
    def __init__(self,message,details):
        super().__init__(message);self.details=details


class NewPlaylistModeReportReceiver:
    def __init__(self,journal,transport,*,guard):
        methods=('prepare_next','accept_journal','write_prepared','read_report','acknowledge_report')
        if (type(journal) is not NewPlaylistModeJournal or journal.failed or not callable(guard)
                or not all(callable(getattr(transport,name,None)) for name in methods)):
            raise ValueError('Original journal, fixed retained transport and owning guard required')
        self.journal=journal;self.transport=transport;self.guard=guard;self.sequence=0
        self.failed=False;self.exchanges=[];self.raw_errors=[];self.writes_may_have_applied=False

    def _guard(self):
        if self.journal.failed:raise ValueError('Original mode journal is failed; no dispatch permitted')
        self.journal._guard()
        if self.guard() is not True:raise ValueError('Original project/authority guard unavailable')
        return True

    def _stage(self,stage,dispatch):
        if self.failed:raise ValueError('Failed mode report receiver cannot replay or continue')
        row=dict(stage=stage,sequence=self.sequence,binding=None,read={},report=None,receipt=None,
            ack_attempted=False,ack_confirmed=False,native_qualified=False,release_authorized=False)
        self.exchanges.append(row)
        try:
            if self.sequence>=7:raise ValueError('Fixed two-field mode stage count exceeded')
            self._guard()
            if stage=='write_prepared':self.writes_may_have_applied=True
            binding=dispatch();row['binding']=deepcopy(binding)
            if (type(binding) is not dict or set(binding)!={'schema','sequence','stage','initialization_sha256','manifest'}
                    or type(binding['schema']) is not int or binding['schema']!=1
                    or type(binding['sequence']) is not int or binding['sequence']!=self.sequence
                    or binding['stage']!=stage or binding['initialization_sha256']!=self.journal.expected):
                raise ValueError('Original mode stage binding changed')
            self._guard()
            # Only the explicitly selected exact owner/transport may bracket
            # reconstruction. UNHANDLED is admission before any read; a failure
            # after selection propagates to the original sticky failure path.
            from batchweaponiser.fmod.fmod_mode_wire_read import read_mode_wire_report
            from batchweaponiser.fmod.fmod_lineage_obligations import UNHANDLED
            report=read_mode_wire_report(self,row['binding'],row['read'])
            if report is UNHANDLED:
                report=read_json_report(binding['manifest'],
                    fetch=lambda offset:self.transport.read_report(deepcopy(row['binding']),offset),
                    guard=self._guard,evidence=row['read'])
            else:
                row['read_only_wire_boundary']=True
            row['report']=deepcopy(report)
            keys={'schema','sequence','stage','initialization_sha256','ok','result','error',
                  'release_authorized','native_qualified','public_execution_qualified'}
            if (set(report)!=keys or type(report['schema']) is not int or report['schema']!=1
                    or type(report['sequence']) is not int or report['sequence']!=self.sequence
                    or report['stage']!=stage or report['initialization_sha256']!=self.journal.expected
                    or type(report['ok']) is not bool
                    or any(report[key] is not False for key in
                        ('release_authorized','native_qualified','public_execution_qualified'))
                    or (report['ok'] and (report['error'] is not None or type(report['result']) is not dict))
                    or (not report['ok'] and (report['result'] is not None or type(report['error']) is not dict))):
                raise ValueError('Complete mode report envelope differs from original stage')
            # Publish complete evidence before interpreting success or sending ACK.
            evidence=dict(binding=deepcopy(row['binding']),read=deepcopy(row['read']),report=deepcopy(report))
            receipt=self.journal.append('transport_report',evidence);row['receipt']=deepcopy(receipt)
            # The fixed selected reader groups only already-published reads.
            # It closes both read boundaries and rechecks the complete owner
            # before returning. Selected failure is sticky, never legacy retry.
            proof=UNHANDLED
            # Absence alone selects legacy behavior. An explicit but invalid
            # selection must still enter the fixed reviewer and fail closed.
            if '_readonly_report_verification' in object.__getattribute__(self,'__dict__'):
                from batchweaponiser.fmod.fmod_published_report_review import review_published_mode_report
                proof=review_published_mode_report(self,row['binding'],receipt,evidence)
            if proof is UNHANDLED:
                self.journal.verify(receipt,stage='transport_report',value=evidence);self._guard()
                if report['ok'] is not True:
                    raise NewPlaylistModeReportError('Original mode runtime failed; no report ACK or continuation',deepcopy(report))
                self.journal.verify(receipt,stage='transport_report',value=evidence);self._guard()
                from batchweaponiser.fmod.fmod_new_playlist_mode_receipts import verify_new_playlist_mode_report_receipt
                select,code=_REPORT_READ_AUTHORITY_ENTRY
                if _report_read_authority is not select or select.__code__ is not code:
                    raise ValueError('Original private report selection changed')
                authority=select(self)
                if authority is None:
                    row['receipt_proof']=verify_new_playlist_mode_report_receipt(
                        self.journal,row['binding'],receipt,evidence,guard=self._guard)
                else:
                    row['read_only_receipt_boundary']=True
                    permission,live_guard,full_guard=authority
                    row['receipt_proof']=verify_new_playlist_mode_report_receipt(
                        self.journal,row['binding'],receipt,evidence,guard=full_guard,
                        _readonly_authority=(permission,live_guard))
            else:
                row['read_only_receipt_boundary']=True
                row['read_only_published_review']=True
                row['receipt_proof']=proof
            row['ack_attempted']=True
            ack=self.transport.acknowledge_report(deepcopy(row['binding']),deepcopy(receipt))
            row['ack_reply']=deepcopy(ack)
            if (type(ack) is not dict or set(ack)!={'sequence','acknowledged','release_authorized'}
                    or type(ack['sequence']) is not int or ack['sequence']!=self.sequence
                    or ack['acknowledged'] is not True or ack['release_authorized'] is not False):
                raise ValueError('Original complete mode report ACK unknown or mismatched')
            row['ack_confirmed']=True;self._guard();self.sequence+=1
            return deepcopy(report['result'])
        except BaseException as exc:
            self.failed=True;self.raw_errors.append(exc)
            scope=getattr(exc,'published_receipt_scope',None)
            resources_uncertain=type(scope) is dict and scope.get('resource_state_uncertain') is True
            row.update(error=dict(type=type(exc).__name__,message=str(exc),details=getattr(exc,'details',None)),
                writes_may_have_applied=self.writes_may_have_applied,
                state_uncertain=self.writes_may_have_applied or resources_uncertain)
            if not self.journal.failed:
                try:
                    failure=deepcopy(row);receipt=self.journal.append('failure',failure)
                    self.journal.verify(receipt,stage='failure',value=failure);row['failure_receipt']=receipt
                except BaseException as secondary:
                    self.raw_errors.append(secondary)
                    row['publication_error']=dict(type=type(secondary).__name__,message=str(secondary))
            exc.mode_report_receiver=self
            raise

    def prepare_next(self):return self._stage('prepare_next',self.transport.prepare_next)

    def accept_journal(self,receipt,entry):
        def dispatch():
            self.journal.verify(receipt,stage='journal_prepare',value=entry);self._guard()
            return self.transport.accept_journal(deepcopy(receipt),deepcopy(entry))
        return self._stage('accept_journal',dispatch)

    def write_prepared(self):return self._stage('write_prepared',self.transport.write_prepared)


# Definition-time control binding for the physical-RPC fence route. Neither
# successful authority nor receiver/report state is cached by these identities.
_FENCE_RECEIVER_METHODS=tuple((name,getattr(NewPlaylistModeReportReceiver,name),
    getattr(NewPlaylistModeReportReceiver,name).__code__)
    for name in ('_stage','prepare_next','accept_journal','write_prepared'))
_REPORT_READ_AUTHORITY_ENTRY=(_report_read_authority,_report_read_authority.__code__)
