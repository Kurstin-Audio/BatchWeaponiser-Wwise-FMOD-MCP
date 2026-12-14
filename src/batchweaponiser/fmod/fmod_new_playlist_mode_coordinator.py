"""Private staged sequencing, NOT a qualified native port/Token/Metadata owner.

Fixed trusted host provides port and complete state/authority guards, never MCP
JSON callbacks. Original journal receipt is verified before ACK and dispatch.
Unknown effects retain report and stop; no replay, inverse or protection release.
"""
from copy import deepcopy
from batchweaponiser.fmod.fmod_bounded_source_epoch import readonly_prewrite_source_review
from batchweaponiser.fmod.fmod_new_playlist_mode_journal import NewPlaylistModeJournal
from batchweaponiser.fmod.fmod_scalars import _json
from batchweaponiser.fmod.fmod_private_review_fence import _call_private_port
from batchweaponiser.fmod.fmod_new_playlist_mode_receiver import NewPlaylistModeReportReceiver
from batchweaponiser.fmod.fmod_new_playlist_mode_transport import NewPlaylistModeTransport

# Resolve fixed control modules before a consumed execution's source preimage,
# not lazily on its first port call. These identities are not permission.
_EAGER_MODE_RPC_TYPES=(NewPlaylistModeReportReceiver,NewPlaylistModeTransport)


def _prepare_field_write(owner,receipt,entry,ack):
    """Fixed write-free suffix. Close the source barrier BEFORE SDK dispatch.

    Each original publication, full semantic comparison and owning guard still
    executes in its original order. The source-only group retains the original
    nested permission schedule and adds its own fresh entry/exit checks. It
    caches neither permission nor evidence and cannot encompass ACK or writes.
    Failure publication deliberately remains outside this successful suffix.
    """
    function,code=_SOURCE_REVIEW_ENTRY
    if readonly_prewrite_source_review is not function or function.__code__ is not code:
        raise ValueError('Original field-preparation source review changed')
    with function():
        owner._record('journal_verified',{'entry':entry,'receipt':receipt,'ack':ack})
        owner.journal.verify(receipt,stage='journal_prepare',value=entry);owner._guard()
        owner.report['phase']='field_attempt';owner._record('field_attempt',entry)
        owner.journal.verify(receipt,stage='journal_prepare',value=entry);owner._guard()
        if owner.metadata is not None:owner.metadata.imminent()


_SOURCE_REVIEW_ENTRY=readonly_prewrite_source_review,readonly_prewrite_source_review.__code__
_FIELD_PREPARATION_ENTRY=_prepare_field_write,_prepare_field_write.__code__


class NewPlaylistModeCoordinator:
    def __init__(self,journal,port,*,guard,metadata=None):
        if type(journal) is not NewPlaylistModeJournal or journal.failed or not callable(guard):
            raise ValueError('Original journal and fixed owning guard required')
        if not all(callable(getattr(port,name,None)) for name in ('prepare_next','accept_journal','write_prepared')):
            raise ValueError('Fixed staged mode port required, not generic dispatch')
        self.journal=journal;self.port=port;self.guard=guard;self.attempted=False;self.raw_errors=[]
        if metadata is not None:
            from batchweaponiser.fmod.fmod_new_playlist_mode_metadata_io import NewPlaylistModeMetadataTracker
            if type(metadata) is not NewPlaylistModeMetadataTracker or metadata.journal is not journal:
                raise ValueError('Original typed Metadata tracker/journal required')
        self.metadata=metadata
        self.report=dict(schema=1,initialization_sha256=journal.expected,phase='prepared',ok=False,
            exchanges=[],receipts=[],errors=[],writes_may_have_applied=False,state_uncertain=False,
            full_diffs_verified=False,release_authorized=False,native_qualified=False,public_execution_qualified=False)

    def _guard(self):
        self.journal._guard()
        if self.guard() is not True:raise ValueError('Original authority/full project-state guard unavailable')

    def _record(self,stage,value):
        snapshot=deepcopy(value)
        receipt=self.journal.append(stage,snapshot)
        self.report['receipts'].append(deepcopy(receipt))
        self.journal.verify(receipt,stage=stage,value=snapshot)
        if stage!='failure':self._guard()
        else:self.journal._guard()  # Diagnostics cannot renew/rely on revoked write permission.
        return receipt

    def run(self):
        if self.attempted:raise ValueError('Original staged mode coordinator cannot replay')
        self.attempted=True;last_sequence=-1
        try:
            self._guard();self._record('initializer_intent',{'initialization_sha256':self.journal.expected})
            for _ in range(3):  # At most two field journals then final observation.
                self.report['phase']='prepare_next';self._guard()
                prepared=self.port.prepare_next();self.report['exchanges'].append(dict(stage='prepare_next',value=deepcopy(prepared)))
                if prepared.get('stage')=='completed_held':
                    result=prepared.get('result',{})
                    if result.get('completed') is not True or result.get('failed') is not False or result.get('state_uncertain') is not False:
                        raise ValueError('Complete held runtime result unavailable')
                    if self.metadata is not None:
                        self.report['phase']='metadata_final';self._record('metadata_final',self.metadata.final())
                    self._guard();self._record('final_held',result);self.report.update(ok=True,phase='completed_held')
                    return deepcopy(self.report)
                if prepared.get('stage')!='awaiting_journal' or prepared.get('writes_performed') is not False:
                    raise ValueError('Fixed preparation did not return a write-free pending journal')
                entry=deepcopy(prepared.get('journal'))
                values=self.journal.contract['source_evidence']['reviewed']['source_values']
                if (type(entry) is not dict or entry.get('initialization_sha256')!=self.journal.expected
                        or type(entry.get('sequence')) is not int or not last_sequence<entry['sequence']<2
                        or entry.get('field')!=('playlistMode','playbackMode')[entry['sequence']]
                        or type(entry.get('written')) is not int or entry['written']!=values[entry['field']]
                        or entry.get('attempted') is not False or entry.get('completed') is not False):
                    raise ValueError('Pending journal differs from exact original field/sequence/value')
                last_sequence=entry['sequence']
                if self.metadata is not None:
                    self.report['phase']='metadata_prepare';self._record('metadata_prepare',self.metadata.prepare(entry))
                self.report['phase']='journal_prepare'
                self._guard();receipt=self._record('journal_prepare',entry)
                self.journal.verify(receipt,stage='journal_prepare',value=entry);self._guard()
                self.report['phase']='accept_journal'
                ack=_call_private_port('playlist_mode_ack',self.port,deepcopy(receipt),deepcopy(entry))
                self.report['exchanges'].append(dict(stage='accept_journal',value=deepcopy(ack)))
                if ack!={'stage':'journal_acknowledged','sequence':entry['sequence'],'writes_performed':False}:
                    raise ValueError('Original journal ACK differs or admits writes')
                prepare,prepare_code=_FIELD_PREPARATION_ENTRY
                if _prepare_field_write is not prepare or prepare.__code__ is not prepare_code:
                    raise ValueError('Original field-preparation sequence changed')
                prepare(self,receipt,entry,ack)
                self.report['phase']='write_prepared';self.report['writes_may_have_applied']=True
                observed=_call_private_port('playlist_mode',self.port);self.report['exchanges'].append(dict(stage='write_prepared',value=deepcopy(observed)))
                written=deepcopy(entry);written.update(attempted=True,completed=True)
                if observed.get('stage')!='field_observed' or _json(observed.get('journal'))!=_json(written):
                    raise ValueError('Complete field observation differs from original pending journal')
                if self.metadata is not None:
                    self.report['phase']='metadata_observed';self._record('metadata_observed',self.metadata.observe(written))
                self._guard();self._record('field_observed',observed)
            raise ValueError('Fixed two-field initialization did not terminate')
        except BaseException as exc:
            self.raw_errors.append(exc)
            scope=getattr(exc,'published_receipt_scope',None)
            resources_uncertain=type(scope) is dict and scope.get('resource_state_uncertain') is True
            self.report.update(ok=False,state_uncertain=self.report['state_uncertain']
                or self.report['writes_may_have_applied'] or resources_uncertain)
            self.report['errors'].append(dict(phase=self.report['phase'],type=type(exc).__name__,message=str(exc),
                details=getattr(exc,'details',None),raw_error_retained=True))
            if not self.journal.failed:
                try:self._record('failure',self.report)
                except BaseException as secondary:
                    self.raw_errors.append(secondary)
                    self.report['errors'].append(dict(phase='failure_publication',type=type(secondary).__name__,message=str(secondary)))
            exc.mode_coordinator=self
            raise
