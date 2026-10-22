"""Source-age uncertainty arithmetic and refusal facts, never admission authority.

Bounds are caller-supplied premises, not authenticated clock measurements. The
live reducer does not consume them. A bound-satisfied age alone qualifies neither
an observation, a markout nor Paper. No I/O, clock adjustment or timestamp repair.
"""
from dataclasses import dataclass
from copy import deepcopy
from common.temporal_config import integer,MAX_NS

STRICT_SOURCE_TIME='LEGACY_STRICT_SOURCE_WALL_V1'
RECEIPT_CAUSAL_CAPTURE='RECEIPT_CAUSAL_CAPTURE_SOURCE_VETO_V1'


def source_contract(plan):
    """Absence preserves the historical contract; unknown explicit modes fail."""
    value=plan.get('source_time_contract',STRICT_SOURCE_TIME)
    if type(value) is not str or value not in (STRICT_SOURCE_TIME,RECEIPT_CAUSAL_CAPTURE):
        raise ValueError('SOURCE_TIME_CONTRACT_UNKNOWN')
    return value


class SourceTimeQualificationError(ValueError):
    def __init__(self,summary):
        super().__init__('HL_SOURCE_TIME_WINDOW_UNQUALIFIED')
        self.source_time_qualification=deepcopy(summary)


@dataclass(frozen=True,slots=True)
class SourceOffsetBound:
    """Assumed bound on source clock minus local wall clock, valid in one domain."""
    identity:str
    source_clock:str
    local_domain:str
    lower_ms:int
    upper_ms:int
    known_at_ns:int
    valid_from_ns:int
    valid_until_ns:int

    def __post_init__(self):
        for name in ('identity','source_clock','local_domain'):
            value=getattr(self,name)
            if type(value) is not str or not 0<len(value)<=128:raise ValueError('bounded clock-bound identity required')
        integer(self.lower_ms,'offset lower',-MAX_NS);integer(self.upper_ms,'offset upper',-MAX_NS)
        if self.lower_ms>self.upper_ms:raise ValueError('inverted clock offset interval')
        for name in ('known_at_ns','valid_from_ns','valid_until_ns'):integer(getattr(self,name),name)
        if self.valid_from_ns>self.valid_until_ns:raise ValueError('inverted clock-bound lifetime')


def source_age_assessment(source_ms,wall_ms,received_ns,limit_ms,*,source_clock,local_domain,prior_source_ms=None,bounds=()):
    """Conservative age interval, conditional on independently justified bounds.

    This function cannot establish the provenance/accuracy of supplied witnesses.
    Even BOUND_SATISFIED is diagnostic only. Missing, late, expired, mismatched or
    contradictory witnesses never produce that result; no midpoint is selected.
    """
    for name,value in (('source ms',source_ms),('wall ms',wall_ms),('receipt ns',received_ns),('freshness ms',limit_ms)):
        integer(value,name,1 if name in ('source ms','freshness ms') else 0)
    if prior_source_ms is not None:integer(prior_source_ms,'prior source ms')
    if type(bounds) not in (tuple,list) or len(bounds)>4 or any(type(b) is not SourceOffsetBound for b in bounds):
        raise ValueError('at most four typed clock bounds required')
    result=dict(schema='STARK_SOURCE_AGE_ASSESSMENT_V1',status='AMBIGUOUS',reason='NO_INDEPENDENT_OFFSET_BOUND',
        source_ms=source_ms,local_receipt_wall_ms=wall_ms,available_ns=received_ns,apparent_age_ms=wall_ms-source_ms,
        freshness_limit_ms=limit_ms,prior_source_ms=prior_source_ms,source_age_interval_ms=None,
        scope='CONDITIONAL_SOURCE_AGE_ARITHMETIC_ONLY',operational_use=False)
    if prior_source_ms is not None and source_ms<prior_source_ms:
        result.update(status='INVALID',reason='SOURCE_TIMESTAMP_REGRESSION');return result
    if not bounds:return result
    for bound in bounds:
        reason=('CLOCK_BOUND_DOMAIN_MISMATCH' if (bound.source_clock,bound.local_domain)!=(source_clock,local_domain) else
            'CLOCK_BOUND_NOT_KNOWN_AT_RECEIPT' if bound.known_at_ns>received_ns else
            'CLOCK_BOUND_NOT_YET_VALID' if received_ns<bound.valid_from_ns else
            'CLOCK_BOUND_EXPIRED' if received_ns>bound.valid_until_ns else None)
        if reason:result['reason']=reason;return result
    low=max(b.lower_ms for b in bounds);high=min(b.upper_ms for b in bounds)
    if low>high:result['reason']='CONFLICTING_CLOCK_BOUNDS';return result
    age_low,age_high=wall_ms+low-source_ms,wall_ms+high-source_ms
    result['source_age_interval_ms']=[age_low,age_high]
    if age_high<0 or age_low>limit_ms:result.update(status='INVALID',reason='SOURCE_AGE_OUTSIDE_BOUND')
    elif 0<=age_low<=age_high<=limit_ms:result.update(status='BOUND_SATISFIED',reason='ALL_POSSIBLE_SOURCE_AGES_WITHIN_LIMIT')
    else:result['reason']='SOURCE_AGE_INTERVAL_CROSSES_LIMIT'
    return result


class SourceClockError(ValueError):
    """The legacy gate refuses; a negative apparent age is not proof of causality failure."""
    def __init__(self,*,coin,channel,source_ms,wall_ms,received_ns,limit_ms,prior_source_ms,local_domain):
        super().__init__('HL_RESEARCH_SOURCE_CLOCK_INVALID')
        try:
            self.diagnostic=source_age_assessment(source_ms,wall_ms,received_ns,limit_ms,
                source_clock='HL:'+channel+':time',local_domain=local_domain,prior_source_ms=prior_source_ms)
        except ValueError:
            # Malformed scalars must not replace the legacy refusal or escape the
            # bounded report as arbitrarily large integers. Raw data stays in the journal.
            self.diagnostic=dict(status='INVALID',reason='CLOCK_DIAGNOSTIC_VALUE_OUT_OF_RANGE',
                scope='CONDITIONAL_SOURCE_AGE_ARITHMETIC_ONLY',operational_use=False)
        self.diagnostic.update(schema='STARK_SOURCE_CLOCK_REFUSAL_V1',coin=coin,channel=channel,
            source_order_regressed=prior_source_ms is not None and source_ms<prior_source_ms,
            legacy_veto='SOURCE_REGRESSION' if prior_source_ms is not None and source_ms<prior_source_ms else
                'NEGATIVE_APPARENT_AGE' if wall_ms<source_ms else 'APPARENT_AGE_EXCEEDS_LIMIT',
            acceptance_contract='UNCHANGED_LEGACY_APPARENT_AGE_GATE',offset_bound_activation='DISABLED')

    def bind_frame(self,frame):
        for name in ('clock_observation','processing_clock_observation'):
            value=frame.get(name)
            if (type(value) is dict and set(value)=={'wall_ns','monotonic_before_ns','monotonic_after_ns'}
                    and all(type(n) is int and 0<=n<=MAX_NS for n in value.values())):
                self.diagnostic[name]=dict(value)
        for name in ('source_received_ms','source_received_wall_ms'):
            value=frame.get(name)
            if type(value) is int and 0<=value<=MAX_NS:self.diagnostic[name]=value


def source_clock_failures(error):
    pending=[error];rows=[];visited=0
    while pending and len(rows)<2 and visited<32:
        item=pending.pop();visited+=1
        if isinstance(item,SourceClockError):rows.append(deepcopy(item.diagnostic))
        elif isinstance(item,BaseExceptionGroup):pending.extend(reversed(item.exceptions[:8]))
    return rows
