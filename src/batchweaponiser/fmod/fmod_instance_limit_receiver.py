"""Complete physical report reception; persist and reread BEFORE native ACK.

Internal trusted callbacks only. This does not mint a Token, grant execution,
close a session, verify Metadata or turn a failed native operation into success.
"""
from copy import deepcopy
from contextlib import contextmanager, nullcontext
import hashlib
import json
import os
from pathlib import Path
import re
import uuid

from batchweaponiser.fmod.fmod_json_report import read_json_report, CHUNK_BYTES, MAX_BYTES
from batchweaponiser.fmod.fmod_path_preservation import digest
from batchweaponiser.fmod.fmod_state import read_json_text
from batchweaponiser.fmod.fmod_instance_limit_inventory import validate_instance_limit_inventory

HASH=re.compile(r'[0-9a-f]{64}\Z')
ID=re.compile(r'[A-Za-z0-9_.-]{1,128}\Z')


def _units(text):
    return len(text.encode('utf-16-le',errors='strict'))//2


def _receipt(plan_id,plan_hash,contract_sha256,descriptor,text,report):
    return dict(schema=1,plan_id=plan_id,plan_hash=plan_hash,contract_sha256=contract_sha256,
        descriptor=descriptor,text=text,report=report,text_sha256=hashlib.sha256(text.encode('utf-8')).hexdigest(),
        total_chars=descriptor['total_chars'],native_qualified=False)


def _receipt_bytes(value):
    return json.dumps(value,ensure_ascii=False,indent=2,sort_keys=True,allow_nan=False).encode('utf-8')


def _write_receipt_exclusive(path,value):
    # A receipt is immutable evidence, not replaceable Token state. A newly
    # claimed file/link must fail rather than be overwritten by os.replace.
    with Path(path).open('xb') as stream:
        stream.write(_receipt_bytes(value));stream.flush();os.fsync(stream.fileno())


@contextmanager
def verified_instance_limit_published_receipt(state,*,plan_id,path,expected_bytes):
    """Pin exact original receipt bytes; fixed private owner holds until close.

    No SDK call/ACK, Token, authoring grant or weaker portable qualification.
    Partial publication remains on disk if verification/locking/release fails.
    """
    from batchweaponiser.fmod.fmod_event_reference_journal import _pinned_directory
    from batchweaponiser.fmod.fmod_exclusive_file import _Windows
    from batchweaponiser.fmod.fmod_source_sync import _root,_plain
    path=Path(path);directory=state.plan_dir(plan_id)/'physical-reports'
    if (not path.is_absolute() or path.parent!=directory.absolute()
            or not re.fullmatch(r'[0-9a-f]{32}\.json',path.name)
            or type(expected_bytes) is not bytes or len(expected_bytes)<2):
        raise ValueError('Original published receipt has an invalid path or byte binding')
    with _pinned_directory(_root(str(directory))):
        _plain(path,directory=False)
        with os.fdopen(_Windows().descriptor(path,write=False),'rb') as held:
            if held.read(len(expected_bytes)+1)!=expected_bytes:
                raise ValueError('Original published receipt bytes changed before locking')
            yield dict(receipt_path=str(path),receipt_sha256=hashlib.sha256(expected_bytes).hexdigest(),
                receipt_bytes_held=True,native_qualified=False)
            held.seek(0)
            if held.read(len(expected_bytes)+1)!=expected_bytes:
                raise ValueError('Original published receipt changed at proof handoff')


def decode_instance_limit_report(wire):
    """Only the fixed lossless error-history alias; no arbitrary JSON pointers."""
    if type(wire) is not dict or type(wire.get('schema')) is not int:
        raise ValueError('Physical report schema is unreadable')
    if wire['schema']==1:
        if 'error_observations_alias' in wire:raise ValueError('Legacy physical report cannot hide an observation alias')
        return wire
    if (wire['schema']!=2 or wire.get('error_observations_alias') is not True
            or type(wire.get('error')) is not dict or type(wire['error'].get('detail')) is not dict
            or 'observations' in wire['error']['detail'] or type(wire.get('state')) is not dict
            or type(wire['state'].get('observations')) is not list):
        raise ValueError('Physical fixed observation alias is incomplete or ambiguous')
    return {**wire,'error':{**wire['error'],'detail':{**wire['error']['detail'],
        'observations':wire['state']['observations']}}}


@contextmanager
def verified_instance_limit_ack_receipt(state,*,plan_id,plan_hash,contract,session_key,inventory,evidence):
    """Hold exact ORIGINAL durable bytes while reconciling a lost ACK response.

    Cache flags alone never qualify. No retry, ACK, close, authoring guard or
    mutation occurs here. Caller retains original Token/lease and fresh fences.
    Native Windows file/ancestor locks refuse a weaker portable proof.
    """
    if (type(evidence) is not dict or evidence.get('durable_verified') is not True
            or evidence.get('ack_sent') is not True or evidence.get('ack_confirmed') is not False
            or type(session_key) is not str or not HASH.fullmatch(session_key)
            or type(inventory) is not dict or inventory.get('native_qualified') is not False
            or type(inventory.get('reports')) is not list or type(inventory.get('receipts')) is not list):
        raise ValueError('Lost physical ACK requires original durable evidence and immutable native receipts')
    descriptor=evidence['descriptor'];report=evidence['report']
    if (report.get('session_key')!=session_key or report.get('contract_sha256')!=contract['contract_sha256']
            or descriptor.get('acknowledged') is not False):
        raise ValueError('Original ACK evidence belongs to another session/contract')
    claimed=deepcopy(contract);digest_claimed=claimed.pop('contract_sha256')
    if digest(claimed)!=digest_claimed:raise ValueError('Original ACK contract digest changed')
    text=''.join(row['chunk'] for row in evidence['chunks'])
    original=_receipt(plan_id,plan_hash,contract['contract_sha256'],descriptor,text,report)
    if (_units(text)!=descriptor['total_chars'] or original['text_sha256']!=evidence.get('text_sha256')
            or decode_instance_limit_report(json.loads(text))!=report):raise ValueError('Original complete ACK report bytes changed')
    native_reports,native_receipts=validate_instance_limit_inventory(inventory,report['operation_id'])
    identifier=descriptor['report_id'];native=native_reports.get(identifier)
    expected_native={**descriptor,'acknowledged':True}
    if (type(native) is not dict or set(native)!=set(expected_native)
            or any(type(native[k]) is not type(v) or native[k]!=v for k,v in expected_native.items())
            or native_receipts.get(identifier)!=dict(report_id=identifier,total_chars=descriptor['total_chars'],
                receiver_sha256=original['text_sha256'])):
        raise ValueError('Native ACK receipt differs from the ORIGINAL complete durable report')
    path=Path(evidence['report_path']);directory=state.plan_dir(plan_id)/'physical-reports'
    if (not path.is_absolute() or path.parent!=directory.absolute()
            or not re.fullmatch(r'[0-9a-f]{32}\.json',path.name)):
        raise ValueError('Original ACK receipt escaped its exact allocated plan directory')
    with verified_instance_limit_published_receipt(state,plan_id=plan_id,path=path,
            expected_bytes=_receipt_bytes(original)) as pin:
        yield dict(report_id=identifier,total_chars=descriptor['total_chars'],text_sha256=original['text_sha256'],
            receipt_path=pin['receipt_path'],receipt_sha256=pin['receipt_sha256'])


def _strict_json(raw,evidence):
    manifest=dict(bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest(),chunk_bytes=CHUNK_BYTES)
    return read_json_report(manifest,guard=lambda:None,evidence=evidence,
        fetch=lambda offset:dict(offset=offset,hex=raw[offset:offset+CHUNK_BYTES].hex(),
            bytes=len(raw),sha256=manifest['sha256']))


def receive_instance_limit_report(adapter,state,*,plan_id,plan_hash,contract,descriptor,
        guard,evidence,chunk_chars=65536,session_key=None,ack_guard=None,acknowledge=True,
        receipt_guard=None,publication_guard=None):
    if type(evidence) is not dict or evidence:
        raise ValueError('Physical receiver requires fresh evidence')
    evidence.update(phase='binding',completed=False,ack_sent=False,ack_confirmed=False,
        durable_verified=False,state_uncertain=False,chunks=[],received_chars=0,
        descriptor=deepcopy(descriptor),report_path=None,error=None,native_qualified=False)
    try:
        if (type(plan_id) is not str or not ID.fullmatch(plan_id) or type(plan_hash) is not str or not HASH.fullmatch(plan_hash)
                or type(contract) is not dict or type(contract.get('contract_sha256')) is not str
                or type(chunk_chars) is not int or not 2<=chunk_chars<=65536 or type(acknowledge) is not bool):
            raise ValueError('Physical report requires exact plan/contract and bounded chunk arguments')
        expected=deepcopy(contract);claimed=expected.pop('contract_sha256')
        if session_key is not None and (type(session_key) is not str or not HASH.fullmatch(session_key)):
            raise ValueError('Physical report session key must be an exact Token-derived SHA256')
        if not HASH.fullmatch(claimed) or digest(expected)!=claimed:
            raise ValueError('Physical receiver contract digest is not its full original content')
        fields={'report_id','total_chars','phase','acknowledged','writes_may_have_applied','state_uncertain','native_qualified'}
        if (type(descriptor) is not dict or set(descriptor)!=fields or type(descriptor['report_id']) is not str
                or not re.fullmatch(r'[A-Za-z0-9_.-]{1,128}\.[1-9][0-9]*',descriptor['report_id'])
                or type(descriptor['total_chars']) is not int or not 2<=descriptor['total_chars']<=MAX_BYTES
                or type(descriptor['phase']) is not str or not descriptor['phase']
                or descriptor['acknowledged'] is not False or descriptor['native_qualified'] is not False
                or any(type(descriptor[key]) is not bool for key in ('writes_may_have_applied','state_uncertain'))):
            raise ValueError('Physical report descriptor is incomplete or unsupported')
        evidence['state_uncertain']=descriptor['state_uncertain']
        bound=deepcopy(descriptor);binding=dict(planId=plan_id,planHash=plan_hash,contractSha256=claimed)
        if session_key is not None:binding['instanceLimitSessionKey']=session_key
        offset=0;parts=[];expect_surrogate_pair=False
        while offset<bound['total_chars']:
            evidence['phase']='before_read_guard';guard()
            evidence['phase']='read_chunk'
            reply=adapter.call_bridge('readInstanceLimitReport',{**binding,'reportId':bound['report_id'],
                'offset':offset,'maxChars':chunk_chars},kind='read')
            evidence['last_reply']=deepcopy(reply)
            requested_end=min(offset+chunk_chars,bound['total_chars'])
            minimum_end=requested_end-1 if requested_end<bound['total_chars'] else requested_end
            if (type(reply) is not dict or set(reply)!={'report_id','total_chars','offset','next_offset','chunk','complete','native_qualified'}
                    or reply['report_id']!=bound['report_id'] or type(reply['total_chars']) is not int or reply['total_chars']!=bound['total_chars']
                    or type(reply['offset']) is not int or reply['offset']!=offset or type(reply['next_offset']) is not int
                    or not minimum_end<=reply['next_offset']<=requested_end or reply['next_offset']<=offset
                    or type(reply['chunk']) is not str or _units(reply['chunk'])!=reply['next_offset']-offset
                    or type(reply['complete']) is not bool or reply['complete']!=(reply['next_offset']==bound['total_chars'])
                    or reply['native_qualified'] is not False):
                raise ValueError('Physical report chunk differs from bound identity/offset/UTF-16 prefix')
            if expect_surrogate_pair and (not reply['chunk'] or ord(reply['chunk'][0])<=0xffff):
                raise ValueError('Physical report short chunk did not conserve its UTF-16 surrogate boundary')
            expect_surrogate_pair=reply['next_offset']!=requested_end
            evidence['chunks'].append(deepcopy(reply));parts.append(reply['chunk'])
            offset=reply['next_offset'];evidence['received_chars']=offset
            evidence['phase']='after_read_guard';guard()
        text=''.join(parts);raw=text.encode('utf-8',errors='strict')
        if len(raw)>MAX_BYTES or _units(text)!=bound['total_chars']:
            raise ValueError('Physical complete report exceeds UTF-8 budget or differs from delivered total')
        evidence['phase']='strict_json';parse={};evidence['parse']=parse
        report=decode_instance_limit_report(_strict_json(raw,parse))
        evidence['report']=deepcopy(report)
        if (type(report.get('schema')) is not int or report['schema'] not in {1,2}
                or report.get('contract_sha256')!=claimed or type(report.get('operation_id')) is not str
                or not ID.fullmatch(report['operation_id'])
                or not re.fullmatch(re.escape(report['operation_id'])+r'\.[1-9][0-9]*',bound['report_id'])
                or report.get('stage') not in {'apply','recover','close','recovered_close'}
                or type(report.get('state')) is not dict or report['state'].get('native_qualified') is not False
                or type(report['state'].get('observations')) is not list):
            raise ValueError('Physical full report does not match original contract/operation/schema')
        if session_key is not None and report.get('session_key')!=session_key:
            raise ValueError('Physical full report belongs to a different Token session')
        evidence['report']=deepcopy(report)
        evidence['phase']='before_publish_guard';guard()
        root=state.root.resolve();directory=state.plan_dir(plan_id)/'physical-reports'
        for parent in (directory,*directory.parents):
            if parent.is_symlink() or getattr(parent,'is_junction',lambda:False)():
                raise ValueError('Physical report state directory has an unsafe link')
            if parent==state.root:break
        if not directory.resolve().is_relative_to(root):
            raise ValueError('Physical report target escaped its trusted project state')
        directory.mkdir(parents=True,exist_ok=True)
        # The real owner pins this namespace BEFORE any immutable file write.
        # Pinning only a receipt afterward cannot prevent an ancestor race.
        evidence['phase']='pin_publication_directory'
        directory_pin=publication_guard(directory) if publication_guard is not None else None
        evidence['publication_pin']=deepcopy(directory_pin)
        if publication_guard is not None and (type(directory_pin) is not dict
                or directory_pin!=dict(directory_path=str(directory),directory_held=True,native_qualified=False)
                or directory_pin.get('directory_held') is not True or directory_pin.get('native_qualified') is not False):
            raise ValueError('Physical publication directory lifetime proof is incomplete or misbound')
        target=directory/(uuid.uuid4().hex+'.json')
        if target.exists():raise ValueError('Unique physical receipt target already exists')
        evidence['report_path']=str(target)
        receipt=_receipt(plan_id,plan_hash,claimed,bound,text,report)
        expected_bytes=_receipt_bytes(receipt)
        evidence['phase']='publish';_write_receipt_exclusive(target,receipt)
        evidence['phase']='pin_receipt'
        # Pure transport/model calls remain explicitly unqualified. The fixed
        # owning coordinator supplies its mandatory native lifetime context;
        # no public tool accepts this callback or lets users bypass that owner.
        with (receipt_guard(target,expected_bytes) if receipt_guard is not None else nullcontext(None)) as pin:
            evidence['receipt_pin']=deepcopy(pin)
            if receipt_guard is not None and (type(pin) is not dict
                    or pin!=dict(receipt_path=str(target),receipt_sha256=hashlib.sha256(expected_bytes).hexdigest(),
                        receipt_bytes_held=True,native_qualified=False)
                    or type(pin.get('receipt_bytes_held')) is not bool or pin.get('native_qualified') is not False):
                raise ValueError('Physical original receipt lifetime proof is incomplete or misbound')
            evidence['phase']='readback';persisted=read_json_text(target)
            if persisted.encode('utf-8')!=expected_bytes:
                raise ValueError('Physical durable report readback differs from complete receipt')
            evidence['durable_verified']=True;evidence['text_sha256']=receipt['text_sha256']
            if not acknowledge:
                # Diagnostic-only reception never creates recovery permission.
                guard();evidence.update(phase='durable_diagnostic',completed=True)
                return dict(report=report,report_path=str(target),text_sha256=receipt['text_sha256'],
                    acknowledged=False,native_qualified=False)
            evidence['phase']='before_ack_guard';(ack_guard if ack_guard is not None else guard)()
            evidence['phase']='ack';evidence['ack_sent']=True
            ack=adapter.call_bridge('ackInstanceLimitReport',{**binding,'reportId':bound['report_id'],
                'totalChars':bound['total_chars'],'reportSha256':receipt['text_sha256']},kind='apply')
            evidence['ack_reply']=deepcopy(ack)
            if (type(ack) is not dict or set(ack)!=fields or ack['acknowledged'] is not True
                    or any(type(ack[key]) is not type(bound[key]) or ack[key]!=bound[key] for key in fields-{'acknowledged'})):
                raise ValueError('Physical report ACK differs from bound complete durable receipt')
            evidence.update(phase='complete',completed=True,ack_confirmed=True)
            return dict(report=report,report_path=str(target),text_sha256=receipt['text_sha256'],
                acknowledged=True,native_qualified=False)
    except BaseException as exc:
        evidence['state_uncertain']=True
        evidence['error']=dict(type=type(exc).__name__,message=str(exc),details=deepcopy(getattr(exc,'details',None)))
        raise
