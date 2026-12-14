"""Explicit synchronous report decode exclusion, never authoring permission.

The caller retains complete owning-lineage checks before/after reconstruction.
Inside, ORIGINAL consumed permission and the live probe are freshly invoked.
"""
import inspect
import os
import threading
from types import FunctionType, MethodType

from batchweaponiser.fmod import fmod_new_playlist_mode_permission as permissions
from batchweaponiser.fmod.fmod_private_review_fence import private_lineage_review


def _call_binding(callback):
    if type(callback) is FunctionType:
        return callback, callback.__code__, None, None
    if type(callback) is MethodType and type(callback.__func__) is FunctionType:
        function = callback.__func__
        if inspect.getattr_static(callback.__self__, function.__name__) is not function:
            raise ValueError('Original report live method required')
        return function, function.__code__, callback.__self__, function.__name__
    raise ValueError('Fixed Python live report probe required')


class ReportReadBoundary:
    def __init__(self, journal, permission, live_guard):
        entry, code = _VERIFY_CALL_ENTRY
        if _verify_entry is not entry or entry.__code__ is not code:
            raise ValueError('Original report read verifier entry changed')
        entry()
        if (type(permission) is not permissions._SOURCE_EPOCH_PERMISSION_CLASS
                or permission.failed or permission.journal is not journal or journal.failed):
            raise ValueError('Same original journal and live consumed permission required')
        self._original = (journal, permission, live_guard, _call_binding(live_guard),
                          os.getpid(), threading.get_ident(), threading.current_thread())
        self._anchor = self._original
        self.context = None
        self.round = None
        self.closed = False
        self.attempted = False
        self.failed = False
        self.checks = 0
        self.raw_errors = []

    def __bool__(self):
        raise TypeError('A report read exclusion is not permission')

    def _require(self):
        entry, code = _VERIFY_CALL_ENTRY
        if _verify_entry is not entry or entry.__code__ is not code:
            raise ValueError('Original report read verifier entry changed')
        entry()
        original = self._original
        if (original is not self._anchor or self.closed or self.failed
                or original[4] != os.getpid() or original[5] != threading.get_ident()
                or original[6] is not threading.current_thread()):
            raise ValueError('Original report read lifetime/thread changed')
        journal, permission, live_guard, binding = original[:4]
        if (type(permission) is not permissions._SOURCE_EPOCH_PERMISSION_CLASS
                or permission.failed or journal.failed or permission.journal is not journal):
            raise ValueError('Original report permission/journal changed')
        for name, function, code in permissions._SOURCE_EPOCH_PERMISSION_METHODS:
            if inspect.getattr_static(permission, name) is not function or function.__code__ is not code:
                raise ValueError('Original report permission implementation changed')
        function, code, owner, name = binding
        if function.__code__ is not code:
            raise ValueError('Original report live probe code changed')
        if owner is None:
            if live_guard is not function:
                raise ValueError('Original report live probe changed')
        elif (type(live_guard) is not MethodType or live_guard.__self__ is not owner
              or live_guard.__func__ is not function or inspect.getattr_static(owner, name) is not function):
            raise ValueError('Original report live method changed')
        if self.round is not None:
            self.round.require()

    def _stop(self, error):
        self.failed = True
        permission = self._anchor[1]
        permission.failed = True
        if not any(item is error for item in self.raw_errors):
            self.raw_errors.append(error)
        if not any(item is error for item in permission.raw_errors):
            permission.raw_errors.append(error)
        error.private_report_read_boundary = self

    def __enter__(self):
        try:
            if self.attempted:
                raise ValueError('Report read boundary cannot replay')
            self.attempted = True
            self._require()
            self.context = private_lineage_review()
            self.round = self.context.__enter__()
            self._require()
            return self
        except BaseException as error:
            self._stop(error)
            if self.round is not None:
                try:
                    self.context.__exit__(type(error), error, error.__traceback__)
                except BaseException as cleanup:
                    self.raw_errors.append(cleanup)
                    error.private_report_read_cleanup_error = cleanup
            self.closed = True
            raise

    def check(self):
        try:
            if self.round is None:
                raise ValueError('Active report read boundary required')
            self._require()
            _, permission, live_guard = self._original[:3]
            permission()
            if live_guard() is not True:
                raise ValueError('Original report live project/input guard unavailable')
            permission()  # A live probe may revoke authority.
            self._require()
            self.checks += 1
        except BaseException as error:
            self._stop(error)
            raise

    def __exit__(self, kind, error, traceback):
        primary = error
        try:
            if primary is None and self.failed and self.raw_errors:
                primary = self.raw_errors[0]
            if primary is None:
                try:
                    self._require()
                except BaseException as failure:
                    primary = failure
            # Close even when the lifetime/authority check above failed.
            try:
                self.context.__exit__(type(primary) if primary is not None else None, primary, traceback)
            except BaseException as cleanup:
                if primary is None:
                    primary = cleanup
                else:
                    self.raw_errors.append(cleanup)
                    primary.private_report_read_cleanup_error = cleanup
        finally:
            self.closed = True
            if primary is not None:
                self._stop(primary)
        if error is None and primary is not None:
            raise primary
        return False


def _verify():
    if ReportReadBoundary is not _BOUNDARY_CLASS:
        raise ValueError('Original report read class changed')
    if (private_lineage_review is not _REVIEW_ENTRY[0]
            or private_lineage_review.__code__ is not _REVIEW_ENTRY[1]):
        raise ValueError('Original report read exclusion changed')
    if permissions._SOURCE_EPOCH_PERMISSION_METHODS is not _PERMISSION_METHODS:
        raise ValueError('Original report permission table changed')
    for owner, name, function, code in _FIXED:
        current = globals().get(name) if owner is None else inspect.getattr_static(owner, name)
        if current is not function or function.__code__ is not code:
            raise ValueError('Original report read implementation changed')
    if permissions.NewPlaylistModePermissionGuard is not permissions._SOURCE_EPOCH_PERMISSION_CLASS:
        raise ValueError('Original report permission class changed')


def _verify_entry():
    function, code = _VERIFY_ENTRY
    if _verify is not function or function.__code__ is not code:
        raise ValueError('Original report read verifier changed')
    function()


_VERIFY_ENTRY = _verify, _verify.__code__
_VERIFY_CALL_ENTRY = _verify_entry, _verify_entry.__code__
_BOUNDARY_CLASS = ReportReadBoundary
_REVIEW_ENTRY = private_lineage_review, private_lineage_review.__code__
_PERMISSION_METHODS = permissions._SOURCE_EPOCH_PERMISSION_METHODS
_FIXED = tuple((None, function.__name__, function, function.__code__)
               for function in (_call_binding, _verify, _verify_entry)) + tuple(
                   (ReportReadBoundary, name, function, function.__code__)
                   for name, function in vars(ReportReadBoundary).items()
                   if inspect.isfunction(function))
