"""Finish the public project-lease scope before publishing its final result.

Internal control flow only: no adapter, token mint, retry, recovery, Save/Build
or filesystem destination policy. The owning tool supplies its fixed operation
and existing report writer. This is not a crash-recovery or publication receipt.
"""
from copy import deepcopy
import math


def _exception_graph(exc):
    pending = [exc]; seen = set()
    while pending:
        current = pending.pop(0)
        if id(current) in seen:
            continue
        seen.add(id(current))
        yield current
        for related in (current.__cause__, current.__context__):
            if related is not None:
                pending.append(related)


def _errors(exc):
    return [{'type': type(current).__name__, 'message': str(current),
             'details': deepcopy(getattr(current, 'details', {}))}
            for current in _exception_graph(exc)]


def verify_consumed_permission(recorded, spent):
    """Pure comparison; does not claim a token or authorize execution itself."""
    expected = recorded.to_dict()
    moment = spent.consumed_at
    if type(moment) not in (int, float) or not math.isfinite(moment):
        raise ValueError('Token consumption did not return a finite claim time')
    expected['consumed_at'] = moment
    actual = spent.to_dict()
    if actual != expected:
        error = ValueError('Token permission changed between admission and consumption')
        error.details = {'expected': expected, 'returned': actual,
            'changed_fields': sorted(key for key in set(expected) | set(actual)
                                     if expected.get(key) != actual.get(key))}
        raise error


def consume_registered_token(store, recorded, result, *, stage, plan, project_path):
    """Claim once, after result registration, and reject changed permission.

    A failed claim is not evidence of an unspent/reusable token. None means
    consumption is unconfirmed; no authoring call may follow this exception.
    """
    result.update(phase='token_consumption', token_consumption_attempted=True,
                  token_consumed=None)
    try:
        spent = store.spend(result['token'], stage=stage, plan=plan, project_path=project_path)
        verify_consumed_permission(recorded, spent)
    except BaseException as exc:
        result['token_consumption_error'] = _errors(exc)
        result['state_uncertain'] = True
        raise
    result.update(phase='token_spent', token_consumed=True)
    return spent


def run_with_lease_report(lease, operation, publish):
    """Retain registered evidence across body/lease failures; never retry it.

    operation registers its actual refreshed plan/result in outcome before
    dispatch. Admission exceptions without a result keep their existing API.
    Report writers retain responsibility for their own publication failures.
    """
    outcome = {}; body_returned = False; interrupted = None
    try:
        with lease:
            result = operation(outcome)
            body_returned = True
            if outcome.get('result') is not result:
                raise RuntimeError('Mutation did not register its final evidence')
        result['project_lease_closed'] = True
    except BaseException as exc:
        if 'result' not in outcome:
            raise
        result = outcome['result']
        result['completion_error'] = {
            'phase': 'project_lease_exit' if body_returned else 'execution',
            'execution_phase': result.get('phase'), 'errors': _errors(exc),
        }
        # Keep execution facts separate from the end-to-end completion claim.
        result['execution_before_completion_error'] = {
            key: deepcopy(result[key]) for key in
            ('ok', 'saved', 'built', 'restored', 'rollback_confirmed',
             'postconditions_satisfied', 'state_uncertain', 'writes_may_have_applied')
            if key in result
        }
        # The registered claim helper raises before any project dispatch, even
        # if token-state persistence might already have succeeded.
        claim_failed = bool(result.get('token_consumption_error'))
        result.update(ok=False, state_uncertain=True, project_lease_closed=False,
                      phase='completion_failed', writes_may_have_applied=not claim_failed)
        for key in ('saved', 'built', 'restored', 'rollback_confirmed', 'postconditions_satisfied'):
            if key in result:
                result[key] = False
        # A lease's OSError may mask a KeyboardInterrupt from the body. Preserve
        # cancellation even when it is only visible in the chained exceptions.
        interrupted = next((item for item in _exception_graph(exc)
                            if not isinstance(item, Exception)), None)
    finally:
        if 'result' in outcome:
            # Deliberately outside the project lease; do not persist an earlier
            # success and subsequently try to repair/overwrite it on exit.
            publish(outcome['plan'], outcome['result'])
    if interrupted is not None:
        raise interrupted
    return result
