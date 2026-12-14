"""Measured bounded fixed-owner trace; never authoring or byte admission."""
from batchweaponiser.fmod.fmod_instance_limit_inventory import MAX_REPORTS


def owner_trace_limits():
    ack=2+MAX_REPORTS  # Direct forward/inverse + early validated catalog.
    diagnostic=MAX_REPORTS  # Finally validated catalog, no ACK guard.
    observes=6+4+1+ack*3*2  # Main/recovery/handoff plus ACK/reconciliation/fallback.
    return dict(ack_receives=ack,diagnostic_receives=diagnostic,receives=ack+diagnostic,
        observes=observes,physical_reads=2*observes,metadata_records=observes,settle_records=observes,
        direct_calls=3+2,phase_attempts=6+3+2*ack,phase_records=6+3+2*ack)


def empty_owner_trace():
    return {key:0 for key in owner_trace_limits() if key!='receives'}


def record_owner_trace(counts,key):
    if key not in counts or type(counts[key]) is not int or counts[key]<0:
        raise ValueError('Physical owner trace counter is malformed')
    # Never stop collecting original diagnostics because a candidate bound failed.
    counts[key]+=1


def verify_owner_trace(result):
    counts=result.get('owner_trace_counts');limits=owner_trace_limits();errors=[]
    if type(counts) is not dict or set(counts)!=set(limits)-{'receives'}:
        errors.append('Owner trace count shape changed')
    else:
        for key,value in counts.items():
            if type(value) is not int or not 0<=value<=limits[key]:errors.append(key+' exceeded or has an invalid count')
        if all(type(value) is int and value>=0 for value in counts.values()):
            calls=result.get('bridge_calls');phases=result.get('phases')
            if type(calls) is not list or len(calls)!=counts['direct_calls']:
                errors.append('Retained direct Bridge calls differ from measured attempts')
            else:
                maximum={'beginPlan':1,'setEventMaxVoices':1,'endPlan':1,'abortPlan':2};seen={key:0 for key in maximum}
                for row in calls:
                    if type(row) is not dict or type(row.get('function')) is not str or row['function'] not in maximum or type(row.get('arguments')) is not dict:
                        errors.append('Direct physical call is unknown or malformed')
                    else:seen[row['function']]+=1
                if any(seen[key]>bound for key,bound in maximum.items()):errors.append('Direct physical function repeats beyond fixed owner flow')
            if type(phases) is not list or len(phases)!=counts['phase_records'] or counts['phase_records']>counts['phase_attempts']:
                errors.append('Retained durable phases differ from attempted/completed counts')
            else:
                allowed={'begin_intent','begin_observed','setter_intent','forward_verified','close_intent','closed_verified',
                    'inverse_intent','recovery_close_intent','restoration_verified','ack_reconciliation_intent','ack_reconciled'}
                if any(type(row) is not dict or type(row.get('phase')) is not str or row['phase'] not in allowed for row in phases):
                    errors.append('Durable physical phase is unknown or malformed')
            # Only observe owns these reads/records. Failed calls can leave
            # fewer retained records, never more than their enclosing attempts.
            for key,multiplier in (('physical_reads',2),('metadata_records',1),('settle_records',1)):
                if counts[key]>multiplier*counts['observes']:
                    errors.append(key+' exceeds its enclosing observe attempts')
            total=counts['ack_receives']+counts['diagnostic_receives']
            if total>limits['receives']:errors.append('Total receiver count exceeded')
            if type(result.get('reports')) is not list or len(result['reports'])!=total:
                errors.append('Retained receiver attempts differ from measured count')
            observed={key:0 for key in ('physical_state','metadata','serializer_settle')}
            rows=result.get('observations')
            if type(rows) is not list:errors.append('Retained observations are unreadable')
            else:
                for row in rows:
                    kinds=set(row)&set(observed) if type(row) is dict else set()
                    if len(kinds)!=1:errors.append('Retained observation has no exact kind')
                    else:observed[next(iter(kinds))]+=1
                if observed['physical_state']>counts['physical_reads']:errors.append('Physical records exceed read attempts')
                if observed['metadata']!=counts['metadata_records']:errors.append('Metadata record count changed')
                if observed['serializer_settle']!=counts['settle_records']:errors.append('Settle record count changed')
    return dict(counts=counts,limits=limits,within_limits=not errors,problems=errors,
        byte_admission_qualified=False,native_qualified=False,public_execution_qualified=False)
