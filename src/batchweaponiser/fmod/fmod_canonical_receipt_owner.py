"""Fixed private canonical read identity, NOT permission or disk adoption.

An original caller independently supplies the current root/index digest. This
class never reads a guessed/latest root, publishes state, or changes a v1
journal's receipts. External admission requires BOTH original cached files to
have been fully validated by the original active checkpoint first.
"""
import hashlib
import os
from pathlib import Path
import threading
from types import FunctionType
from contextlib import contextmanager

from batchweaponiser.fmod import fmod_canonical_receipt_codec as codec
from batchweaponiser.fmod import fmod_new_playlist_mode_journal as journal_module
from batchweaponiser.fmod.fmod_new_playlist_mode_journal import NewPlaylistModeJournal
from batchweaponiser.fmod.fmod_source_sync import _chain,_plain,_stamp
from batchweaponiser.fmod.fmod_exclusive_file import _cross
from batchweaponiser.fmod.fmod_source_sync_backup import _encode

_CODEC_ENTRY=codec.functions,codec.functions.__code__
_ORIGINAL_JOURNAL_GUARD=NewPlaylistModeJournal._guard,NewPlaylistModeJournal._guard.__code__


def _api():
    entry,code=_CODEC_ENTRY
    if codec.functions is not entry or entry.__code__ is not code:
        raise ValueError('Original canonical read codec entry changed')
    return entry()


def _header(receipt):
    if (type(receipt) is not dict or any(type(key) is not str for key in receipt)
            or set(receipt) not in ({'path','sha256'},{'path','sha256','format'})
            or type(receipt.get('path')) is not str or type(receipt.get('sha256')) is not str
            or ('format' in receipt and type(receipt['format']) is not str)):
        raise ValueError('Exact canonical original receipt header required')
    return receipt['path'],receipt['sha256'],receipt.get('format')


def _backing_guard(original):
    guard,code=_ORIGINAL_JOURNAL_GUARD
    if type.__getattribute__(NewPlaylistModeJournal,'__dict__').get('_guard') is not guard or guard.__code__ is not code:
        raise ValueError('Original backing journal guard changed')
    return guard(original)


def _backing_namespace_shape(view,original):
    """Pure exact-literal relation before/after proof IO; no comparison hooks."""
    binding=view._binding
    if (view.original is not original or type(binding) is not tuple or len(binding)!=6
            or binding[0] is not original or type(view.directory) is not type(Path())
            or type(original.directory) is not type(Path())):
        raise ValueError('Exact canonical backing namespace binding required')
    for chain in (view._original_chain,original._original_chain):
        if type(chain) is not list or not chain:
            raise ValueError('Exact canonical backing namespace chain required')
        for row in chain:
            if (type(row) is not tuple or len(row)!=2 or type(row[0]) is not str
                    or type(row[1]) is not tuple or len(row[1])!=4
                    or any(type(item) is not str for item in row[1])):
                raise ValueError('Exact canonical backing namespace literals required')
    if view.directory!=original.directory or view._original_chain!=original._original_chain:
        raise ValueError('Canonical backing namespace crosses its original directory chain')


def _composed_backing_guard(view):
    """One original proof for this exact active view AND its backing journal.

    The backing route already checks the view/backing directory and full chain,
    then verifies the same native proof used by the view. There is no I/O or
    callback between these formerly adjacent namespace checks. Contract checks
    follow the proof as before; all later descriptor/path/exit checks remain.
    No caller flag, persistent witness or permission result is introduced.
    """
    from batchweaponiser.fmod import fmod_receipt_checkpoint as checkpoints
    from batchweaponiser.fmod.fmod_receipt_checkpoint import _ReceiptCheckpoint,_active,_journal_namespace
    pool=_active.get()
    if type(pool) is not _ReceiptCheckpoint or pool.journal is not view:return False
    selection=pool._namespace_selection
    if (type(selection) is not tuple or len(selection)!=1 or type(selection[0]) is not bool
            or not selection[0] or pool.directory is None):return False
    original=view.original
    if type(original) is not NewPlaylistModeJournal:
        raise ValueError('Exact canonical backing journal required')
    guard,code=_ORIGINAL_JOURNAL_GUARD
    if (type.__getattribute__(NewPlaylistModeJournal,'__dict__').get('_guard') is not guard
            or guard.__code__ is not code):
        raise ValueError('Original canonical backing contract guard changed')
    shape=_backing_namespace_shape;shape_code=shape.__code__
    shape(view,original)
    if _journal_namespace(original) is not True:return False
    # Namespace verification performs real root IO. Retain the original guard
    # entry/code and namespace binding checks AFTER it, before any contract hook.
    namespace=original._original_namespace_entry
    if (_active.get() is not pool or pool.journal is not view
            or checkpoints._journal_namespace is not _journal_namespace
            or _backing_namespace_shape is not shape or shape.__code__ is not shape_code
            or type(namespace) is not tuple or len(namespace)!=2
            or namespace[0] is not _journal_namespace or namespace[1] is not _journal_namespace.__code__
            or type.__getattribute__(NewPlaylistModeJournal,'__dict__').get('_guard') is not guard
            or guard.__code__ is not code):
        raise ValueError('Original canonical backing proof/contract binding changed')
    shape(view,original)
    # Deliberately keep the legacy guard unchanged. An AST equivalence test
    # binds this complete suffix to its original inline contract checks, with
    # only self/global names qualified; new legacy checks must be copied here.
    if (journal_module.new_playlist_mode_role_digest is not original._original_digest_function
            or journal_module._json is not original._original_json_function
            or original.expected!=original._original_expected
            or journal_module._json(original.contract)!=original._original_contract_bytes):
        raise ValueError('Original mode journal contract changed')
    comparison=original._original_ascii_comparison
    if (type(comparison) is not tuple or len(comparison)!=2
            or journal_module._ascii_record_differs is not comparison[0]
            or journal_module._ascii_record_differs.__code__ is not comparison[1]):
        raise ValueError('Original journal ASCII comparison implementation changed')
    if '_canonical_store' in vars(original):original._canonical()
    return True


class CanonicalReceiptReadView:
    def __init__(self,original,root,*,expected_index_sha256):
        functions();api=_api()
        if (type(original) is not NewPlaylistModeJournal or original.failed is not False
                or type(original.raw_errors) is not list or original.raw_errors
                or original.receipts or original.serial):
            raise ValueError('Fresh independently owned original journal required; no v1 adoption')
        _backing_guard(original);api[1](root)
        index_bytes=_encode(root)
        if (type(expected_index_sha256) is not str
                or hashlib.sha256(index_bytes).hexdigest()!=expected_index_sha256):
            raise ValueError('Independently bound complete current index required')
        context=hashlib.sha256(_encode((original.expected,original.contract['source_evidence']['project_identity']))).hexdigest()
        if root[5] and root[4]!=context:raise ValueError('Canonical root crosses original project/plan context')
        self.original=original;self.root=root;self.directory=original.directory
        self.thread=threading.get_ident();self.failed=False;self.closed=False;self._armed=None
        self._original_arm=None
        self._requirements=None
        self._original_requirements=None;self.failure_external_bytes=None
        self._original_chain=_chain(self.directory)
        self.body_receipt=dict(path=str(self.directory/'canonical-test-body.bin'),sha256=root[3])
        self.index_receipt=dict(path=str(self.directory/f'canonical-test-index-{len(root[5]):04d}.json'),sha256=expected_index_sha256)
        receipts=[self.body_receipt,self.index_receipt]
        for row in root[5]:
            if row[0]=='external':
                name,sha,format=row[9];receipt=dict(path=str(self.directory/name),sha256=sha)
                if format is not None:receipt['format']=format
                receipts.append(receipt)
        self.receipts=receipts
        self._binding=(original,root,self.directory,self.thread,self.receipts,tuple(map(_header,receipts)))

    def _guard(self):
        try:
            functions()
            if (self.failed or self.closed or self.original is not self._binding[0]
                    or self.root is not self._binding[1] or self.directory is not self._binding[2]
                    or self.thread!=self._binding[3] or threading.get_ident()!=self.thread
                    or type(self.receipts) is not list or self.receipts is not self._binding[4]
                    or tuple(map(_header,self.receipts))!=self._binding[5]
                    or self.original.failed is not False or type(self.original.raw_errors) is not list
                    or self.original.raw_errors or self.original.receipts or self.original.serial):
                raise ValueError('Original canonical read view/thread/root/headers changed')
            from batchweaponiser.fmod.fmod_receipt_checkpoint import _journal_namespace
            entry=self.original._original_namespace_entry
            if (type(entry) is not tuple or len(entry)!=2 or type(entry[0]) is not FunctionType
                    or _journal_namespace is not entry[0] or entry[0].__code__ is not entry[1]):
                raise ValueError('Original canonical namespace entry changed')
            if not _composed_backing_guard(self):
                if not _journal_namespace(self) and _chain(self.directory)!=self._original_chain:
                    raise ValueError('Original canonical directory chain changed')
                _backing_guard(self.original)
            if self._armed is not self._original_arm:
                raise ValueError('Original canonical arm identity changed')
            if self._requirements is not self._original_requirements:
                raise ValueError('Original canonical parsed requirements changed')
            if self._armed is not None:
                from batchweaponiser.fmod.fmod_receipt_checkpoint import _ReadStream,_ReceiptCheckpoint,_active
                pool,body,index,bindings=self._armed
                if type(pool) is not _ReceiptCheckpoint or _active.get() is not pool or pool.journal is not self:
                    raise ValueError('Original canonical active pool changed')
                for receipt,row,(raw,stream,stamp) in zip((self.body_receipt,self.index_receipt),(body,index),bindings):
                    key=(receipt['path'],receipt['sha256'])
                    if (pool.rows.get(key) is not row or type(row['raw']) is not bytes or row['raw'] is not raw
                            or row['stream'] is not stream or type(stream) is not _ReadStream or stream.closed
                            or type(row['stamp']) not in (tuple,list) or tuple(row['stamp'])!=stamp
                            or tuple(_stamp(os.fstat(_ReadStream.fileno(stream))))!=stamp
                            or _cross(_stamp(_plain(Path(receipt['path']),directory=False)))!=_cross(row['stamp'])):
                        raise ValueError('Original canonical cached body/index identity changed')
        except BaseException:
            self.failed=True;raise

    def __bool__(self):raise TypeError('Canonical read identity is not permission')

    def require_receipt(self,pool,receipt):
        from batchweaponiser.fmod.fmod_receipt_checkpoint import _ReceiptCheckpoint,_active
        self._guard();header=_header(receipt)
        if type(pool) is not _ReceiptCheckpoint or _active.get() is not pool or pool.journal is not self:
            self.failed=True;raise ValueError('Original active canonical checkpoint required')
        if header not in self._binding[5]:
            self.failed=True;raise ValueError('Receipt is outside the canonical current root')
        if header not in self._binding[5][:2] and (self._armed is None or self._armed[0] is not pool):
            self.failed=True;raise ValueError('External receipt requires verified held body AND index')

    def arm(self,pool):
        from batchweaponiser.fmod.fmod_receipt_checkpoint import _ReceiptCheckpoint,_active
        self._guard()
        if (self._armed is not None or type(pool) is not _ReceiptCheckpoint
                or _active.get() is not pool or pool.journal is not self or pool.failed or pool.closed):
            self.failed=True;raise ValueError('Only one original active canonical read arm is allowed')
        try:
            body=pool.rows[(self.body_receipt['path'],self.body_receipt['sha256'])]
            index=pool.rows[(self.index_receipt['path'],self.index_receipt['sha256'])]
            if index['raw']!=_encode(self.root):raise ValueError('Complete canonical index bytes differ')
            self._requirements=_api()[2](body['raw'],self.root)
            self._original_requirements=self._requirements
            bindings=tuple((row['raw'],row['stream'],tuple(row['stamp'])) for row in (body,index))
            self._armed=(pool,body,index,bindings);self._original_arm=self._armed;self._guard()
        except BaseException:
            self.failed=True;raise

    def finish(self,pool):
        from batchweaponiser.fmod.fmod_receipt_checkpoint import _ReceiptCheckpoint,_active
        functions()
        if (type(pool) is not _ReceiptCheckpoint or pool.journal is not self or _active.get() is pool
                or not pool.closed or not pool.close_attempted
                or not pool.resource_evidence()['closure_complete']):
            self.failed=True;raise ValueError('Canonical original resource closure is not complete')
        self.closed=True
        if pool.failed:self.failed=True
        if not self.failed and not pool.failed:
            self._armed=None;self._original_arm=None;self._requirements=None
            self._original_requirements=None

    def read_logical(self,index):
        self._guard()
        if self._armed is None or type(index) is not int or not 0<=index<len(self.root[5]):
            self.failed=True;raise ValueError('Exact armed canonical sequence required')
        pool=self._armed[0];pool.guard();row=self.root[5][index]
        result=None
        try:
            if row[0]=='inline':
                result=next(data for number,_,data in self._requirements.inline if number==index)
            else:
                reference=row[9];receipt=dict(path=str(self.directory/reference[0]),sha256=reference[1])
                if reference[2] is not None:receipt['format']=reference[2]
                result=pool._read_fallback(receipt)
                _api()[4](self.root,index,result,reference)
            self._guard();pool.guard();return result
        except BaseException as error:
            if row[0]=='external' and type(result) is bytes:self.failure_external_bytes=result
            self.failed=True;error.canonical_receipt_read_view=self;raise


@contextmanager
def canonical_read_scope(original,root,*,expected_index_sha256,_native_namespace=False,_tail_admission=False):
    """Fixed readonly scope; no root adoption, callbacks, SDK or permission."""
    kind,_,arm,_=functions()
    view=kind(original,root,expected_index_sha256=expected_index_sha256)
    from batchweaponiser.fmod.fmod_receipt_checkpoint import receipt_checkpoint
    with receipt_checkpoint(view,_native_namespace=_native_namespace,_tail_admission=_tail_admission) as pool:
        pool.read(view.body_receipt);pool.read(view.index_receipt);arm(view,pool)
        yield view
        view._guard()


def read_canonical_receipt(view,index):
    kind,_,_,_=functions()
    if type(view) is not kind:raise ValueError('Original canonical read view required')
    return kind.read_logical(view,index)


def functions():
    if _FUNCTIONS is not _FUNCTIONS_IDENTITY[0]:raise ValueError('Original canonical owner function table required')
    if CanonicalReceiptReadView is not _TYPE or type(CanonicalReceiptReadView) is not type:
        raise ValueError('Original canonical read view type required')
    if type.__getattribute__(CanonicalReceiptReadView,'__bases__')!=(object,):
        raise ValueError('Original canonical read view bases required')
    scope,code,wrapped,wrapped_code=_SCOPE_ENTRY
    if (canonical_read_scope is not scope or scope.__code__ is not code
            or scope.__wrapped__ is not wrapped or wrapped.__code__ is not wrapped_code):
        raise ValueError('Original canonical readonly scope entry changed')
    for name,function,code in _FUNCTIONS:
        if globals().get(name) is not function or function.__code__ is not code:
            raise ValueError('Original canonical owner entry/code required')
    fields=type.__getattribute__(CanonicalReceiptReadView,'__dict__')
    if len(fields)!=len(_CLASS_FIELDS) or any(fields.get(name) is not value for name,value in _CLASS_FIELDS):
        raise ValueError('Original canonical owner class fields required')
    for function,code,defaults,kwdefaults in _METHODS:
        if function.__code__ is not code or function.__defaults__ is not defaults or function.__kwdefaults__ is not kwdefaults:
            raise ValueError('Original canonical owner methods/defaults required')
    return CanonicalReceiptReadView,CanonicalReceiptReadView.require_receipt,CanonicalReceiptReadView.arm,CanonicalReceiptReadView.finish


_TYPE=CanonicalReceiptReadView
_CLASS_FIELDS=tuple(vars(CanonicalReceiptReadView).items())
_METHODS=tuple((value,value.__code__,value.__defaults__,value.__kwdefaults__)
    for value in vars(CanonicalReceiptReadView).values() if hasattr(value,'__code__'))
_FUNCTIONS=tuple((name,globals()[name],globals()[name].__code__)
    for name in ('_api','_header','_backing_guard','_backing_namespace_shape','_composed_backing_guard','functions','read_canonical_receipt'))
_FUNCTIONS_IDENTITY=(_FUNCTIONS,)
_SCOPE_ENTRY=(canonical_read_scope,canonical_read_scope.__code__,
    canonical_read_scope.__wrapped__,canonical_read_scope.__wrapped__.__code__)
