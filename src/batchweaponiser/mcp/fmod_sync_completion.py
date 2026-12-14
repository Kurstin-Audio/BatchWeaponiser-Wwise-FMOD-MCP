"""Owned prepared-sync report publication; no executor, retry or authority mint.

A report file alone is not completion: publication also releases native pins.
Only the returned receipt anchors the completed publication. This is not a
process-crash recovery mechanism or a substitute for fresh next-action guards.
"""
from contextlib import ExitStack
from copy import deepcopy
import re

from batchweaponiser.fmod.fmod_source_sync import _chain
from batchweaponiser.fmod.fmod_source_sync_backup import _exclusive_json
from batchweaponiser.fmod.fmod_source_sync_guard import _pin_state
from batchweaponiser.mcp.fmod_lease_completion import _errors, _exception_graph


def provisional_report(report):
    result = deepcopy(report)
    result.update(execution_ok=report['ok'], ok=False, outcome_finalized=False,
                  report_kind='provisional', report_requires_final_receipt=True)
    return result


def publish_sync_completion(root, identity, attempt, prefix, report):
    """Publish only to the exact previously proved bundle, without overwrites."""
    if prefix not in {'lifecycle', 'restore-lifecycle'} or not re.fullmatch('[0-9a-f]{32}', attempt):
        raise ValueError('Invalid internal completion report identity')
    report.update(report_receipt=None, report_requires_final_receipt=True,
                  outcome_finalized=bool(report['ok'] and not report['root_handles_close_pending']))
    path = root / (prefix + '-completion-' + attempt + '.json')
    report['report_path'] = str(path)
    digest = None

    def persist(target):
        with ExitStack() as stack:
            _pin_state(root, stack)
            if _chain(root) != identity:
                raise ValueError('Owned report directory identity changed after workflow exit')
            result = _exclusive_json(target, report)
        return result

    try:
        # Capture the hash before pin exit too, to anchor a possibly written
        # report if publication cleanup fails. Never adopt an unrelated file.
        with ExitStack() as stack:
            _pin_state(root, stack)
            if _chain(root) != identity:
                raise ValueError('Owned report directory identity changed after workflow exit')
            digest = _exclusive_json(path, report)
        report['report_receipt'] = {'path': str(path), 'sha256': digest}
    except BaseException as exc:
        report.update(ok=False, state_uncertain=True, outcome_finalized=False,
                      publication_error=_errors(exc), report_receipt=None)
        report['previous_report'] = {'path': str(path), 'sha256': digest}
        report['report_errors'].append('completion publication: ' + str(exc))
        if report['failure_phase'] is None:
            report['failure_phase'] = 'publish_completion'
        # Keep the original execution error; publication failure is secondary.
        if report['error'] is None:
            report['error'] = _errors(exc)[0]
        failure_path = root / (prefix + '-completion-failure-' + attempt + '.json')
        report['report_path'] = str(failure_path)
        try:
            failure_digest = persist(failure_path)
            report['report_receipt'] = {'path': str(failure_path), 'sha256': failure_digest}
        except BaseException as failure:
            report['report_errors'].append('completion failure publication: ' + str(failure))
            report['failure_publication_error'] = _errors(failure)
            interrupt = next((e for e in _exception_graph(failure) if not isinstance(e, Exception)), None)
            if interrupt is not None:
                raise interrupt
        interrupt = next((e for e in _exception_graph(exc) if not isinstance(e, Exception)), None)
        if interrupt is not None:
            raise interrupt
