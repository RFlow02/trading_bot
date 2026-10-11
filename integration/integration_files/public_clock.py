"""Bounded original public Clock observations; assumptions remain conditional."""
import asyncio
from dataclasses import asdict
import json
from pathlib import Path

from integration.integration_files.causal_clock import ClockQualification
from market_data.market_files.mexc_feed_evidence import ReceiveClock, clock_anomalies, sample_receive_clock
from replay.replay_files.raw_market_models import ClockSample


class ClockAcquisitionError(ValueError):
    pass


def select_clock(rows, anchor, *, expires_monotonic_ns, quantization_ms,
                 server_event_skew_ms, drift_ppm, wall_monotonic_tolerance_ns, qualification_ref):
    """Compare native outward intervals at ONE original common anchor; no averaging."""
    candidates=[]
    for row in rows:
        if row['status']!='VALID':
            continue
        q=ClockQualification(ClockSample(**row['sample']),anchor,expires_monotonic_ns,
            quantization_ms,server_event_skew_ms,drift_ppm,wall_monotonic_tolerance_ns,qualification_ref)
        lower,upper=q.exchange_interval(anchor.monotonic_after_ns)
        row['interval_at_selection_ms']=[lower,upper]
        candidates.append((upper-lower,q.sample.observed_rtt_ms,row['index'],q))
    if not candidates:
        raise ClockAcquisitionError('NO_VALID_PUBLIC_CLOCK_SAMPLE')
    _,_,index,q=min(candidates,key=lambda item:item[:3])
    intervals=[item[3].exchange_interval(anchor.monotonic_after_ns) for item in candidates]
    if max(bounds[0] for bounds in intervals)>min(bounds[1] for bounds in intervals):
        raise ClockAcquisitionError('CLOCK_CAMPAIGN_NATIVE_INTERVALS_DISAGREE')
    return q,index


async def acquire_clock(fetch_time, *, samples, timeout_seconds, campaign_seconds,
                        expires_monotonic_ns, assumptions, output, clock_sampler=sample_receive_clock):
    """One warm-up followed by 20..50 fixed attempts. Persist every outcome before selection.

    No retry or sample replacement. A clock regression is terminal. Transport or
    format rejection is retained; the fixed attempt window may continue.
    """
    if type(samples) is not int or not 20<=samples<=50:
        raise ValueError('Clock window must be 20..50 attempts')
    if not 0<timeout_seconds<=15 or not 0<campaign_seconds<=60:
        raise ValueError('bounded Clock request and campaign time required')
    output=Path(output)
    rows=[]
    previous=None
    with output.open('x',encoding='utf-8') as evidence:
        async def probe(index):
            nonlocal previous
            before=clock_sampler()
            row=dict(index=index,purpose='WARM_KEEP_ALIVE' if index==-1 else 'CAMPAIGN',before=asdict(before))
            try:
                if previous and clock_anomalies(previous,before,tolerance_ns=assumptions['wall_monotonic_tolerance_ns']):
                    raise ClockAcquisitionError('CLOCK_CAMPAIGN_CONTINUITY_FAILED')
                server=await asyncio.wait_for(fetch_time(),timeout_seconds)
                after=clock_sampler()
                row['after']=asdict(after)
                if clock_anomalies(before,after,tolerance_ns=assumptions['wall_monotonic_tolerance_ns']):
                    raise ClockAcquisitionError('CLOCK_REQUEST_OBSERVATION_DISAGREES')
                if type(server) is not int or server<=0:
                    raise ValueError('positive native serverTime required')
                sample=ClockSample(before.wall_ms,before.monotonic_before_ns,server,after.wall_ms,after.monotonic_after_ns)
                row.update(status='VALID',sample=asdict(sample),rtt_ms=sample.observed_rtt_ms)
            except Exception as error:
                if 'after' not in row: row['after']=asdict(clock_sampler())
                row.update(status='REJECTED',reason=type(error).__name__+': '+str(error))
                if isinstance(error,ClockAcquisitionError):
                    evidence.write(json.dumps(row,allow_nan=False)+'\n'); evidence.flush()
                    rows.append(row)
                    raise
            previous=ReceiveClock(**row['after'])
            evidence.write(json.dumps(row,allow_nan=False)+'\n'); evidence.flush()
            rows.append(row)
            return row
        async with asyncio.timeout(campaign_seconds):
            warm=await probe(-1)
            if warm['status']!='VALID': raise ClockAcquisitionError('CLOCK_WARMUP_FAILED')
            for index in range(samples): await probe(index)
        anchor=clock_sampler()
        if clock_anomalies(previous,anchor,tolerance_ns=assumptions['wall_monotonic_tolerance_ns']):
            raise ClockAcquisitionError('CLOCK_SELECTION_ANCHOR_DISAGREES')
        q,index=select_clock(rows[1:],anchor,expires_monotonic_ns=expires_monotonic_ns,**assumptions)
        selection=dict(purpose='SELECTION',anchor=asdict(anchor),selected_index=index,
            selected_sample=asdict(q.sample),interval_ms=list(q.exchange_interval(anchor.monotonic_after_ns)),
            qualification=asdict(q),attempts=samples,valid=sum(r['status']=='VALID' for r in rows[1:]),
            rejected=sum(r['status']=='REJECTED' for r in rows[1:]),operational_bound_proven=False,
            rows=rows)
        evidence.write(json.dumps({k:v for k,v in selection.items() if k!='rows'},allow_nan=False)+'\n')
    return q,selection


def closure_check(previous, before, after, server_time):
    """Independent new server observation against old assumptions, never a repair."""
    if type(server_time) is not int or server_time<=0:
        raise ClockAcquisitionError('CLOSURE_SERVER_TIME_INVALID')
    if previous.local_anomalies(previous.anchor,before) or previous.local_anomalies(before,after):
        raise ClockAcquisitionError('CLOSURE_CLOCK_DISAGREEMENT')
    lower=previous.exchange_interval(before.monotonic_before_ns)[0]
    upper=previous.exchange_interval(after.monotonic_after_ns)[1]
    if not lower<=server_time<=upper:
        raise ClockAcquisitionError('CLOSURE_SERVER_OUTSIDE_PREVIOUS_INTERVAL')
    return dict(status='CONSISTENT_OBSERVATION',before=asdict(before),after=asdict(after),
        server_time=server_time,previous_interval_ms=[lower,upper],retroactive_validation=False)


def renewal_check(previous, candidate, observation):
    """Necessary continuity checks only; no replacement of an owned TimedProfile.

    Native qualifications cannot evaluate receipts preceding their own sample or
    anchor. Pending historical events therefore prevent general in-place renewal.
    A successful check yields a candidate for a reviewed future session only.
    """
    if previous.local_anomalies(previous.anchor,observation):
        raise ClockAcquisitionError('RENEWAL_LOCAL_CLOCK_DISAGREEMENT')
    old=previous.exchange_interval(observation.monotonic_after_ns)
    new=candidate.exchange_interval(observation.monotonic_after_ns)
    if max(old[0],new[0])>min(old[1],new[1]):
        raise ClockAcquisitionError('RENEWAL_INTERVALS_DISJOINT')
    if candidate.sample.response_received_monotonic_ns<previous.sample.response_received_monotonic_ns:
        raise ClockAcquisitionError('RENEWAL_SAMPLE_REGRESSION')
    old_local=previous.local_ms(observation)
    new_local=candidate.local_ms(observation)
    elapsed=max(0,observation.monotonic_after_ns-previous.anchor.monotonic_before_ns)
    local_bound=previous.wall_monotonic_tolerance_ns+(elapsed*(previous.local_drift_ppm or 0)+999999)//1000000
    if abs(new_local-old_local)*1_000_000>local_bound:
        raise ClockAcquisitionError('RENEWAL_PROJECTED_LOCAL_TIME_DISAGREES')
    return dict(status='CONTINUITY_CHECK_PASSED',old_interval_ms=list(old),new_interval_ms=list(new),
        original_local_ms=old_local,candidate_local_ms=new_local,
        installed_in_owned_session=False,frontier_changed=False,historical_evidence_replaced=False)


def falsify_event_clock(event_timestamp, receipt, qualification):
    if type(event_timestamp) is not int or event_timestamp<0 or type(receipt) is not ReceiveClock:
        raise ClockAcquisitionError('EVENT_CLOCK_EVIDENCE_INVALID')
    upper=qualification.exchange_interval(receipt.monotonic_after_ns)[1]
    if event_timestamp>upper:
        raise ClockAcquisitionError('EVENT_TIMESTAMP_AFTER_RECEIPT_INTERVAL_UPPER')
    return upper


def check_live_clock(qualification, observation):
    """Stop even while bootstrap/features are unavailable; expiry has no fallback."""
    if type(observation) is not ReceiveClock:
        raise ClockAcquisitionError('LIVE_CLOCK_ORIGINAL_OBSERVATION_REQUIRED')
    if qualification.local_anomalies(qualification.anchor,observation):
        raise ClockAcquisitionError('LIVE_CLOCK_CONTINUITY_DISAGREES')
    return qualification.exchange_interval(observation.monotonic_after_ns)
