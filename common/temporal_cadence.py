"""Bounded causal estimator of observation cadence, never a price-continuity claim."""
from collections import deque
from fractions import Fraction
from common.temporal_config import CadenceConfig,integer


def ceil_fraction(value):return -(-value.numerator//value.denominator)


def median(values):
    ordered=sorted(values);n=len(ordered)
    return Fraction(ordered[n//2]) if n%2 else Fraction(ordered[n//2-1]+ordered[n//2],2)


class CadenceEstimator:
    def __init__(self,config=CadenceConfig()):
        if not isinstance(config,CadenceConfig):raise ValueError('typed cadence configuration required')
        self.config=config;self.intervals=deque(maxlen=config.window)
        self.last_ns=None;self.first_ns=None;self.revision=0;self.bursts=0;self.silences=0;self.regimes=0
        self.source_delays=deque(maxlen=config.window);self.processing_delays=deque(maxlen=config.window)
        self._cached=None;self.known_at_ns=None

    def reset(self):
        self.intervals.clear();self.last_ns=None;self.first_ns=None;self.known_at_ns=None;self.revision+=1;self._cached=None
        self.source_delays.clear();self.processing_delays.clear()

    def observe(self,ns,*,known_at_ns=None,source_delay_ns=None):
        integer(ns,'cadence receipt')
        known_at_ns=ns if known_at_ns is None else integer(known_at_ns,'cadence availability',ns)
        if self.last_ns is not None and ns<self.last_ns:raise ValueError('CADENCE_CLOCK_ROLLBACK')
        if self.known_at_ns is not None and known_at_ns<self.known_at_ns:raise ValueError('CADENCE_AVAILABILITY_ROLLBACK')
        if source_delay_ns is not None and (type(source_delay_ns) is not int or abs(source_delay_ns)>((1<<63)-1)):
            raise ValueError('exact bounded source delay required')
        previous=self.last_ns;self.last_ns=ns;self.known_at_ns=known_at_ns;self.revision+=1;self._cached=None
        if source_delay_ns is not None:self.source_delays.append(source_delay_ns)
        self.processing_delays.append(known_at_ns-ns)
        if previous is None:self.first_ns=ns;return
        delta=ns-previous
        if delta<=self.config.burst_ns:self.bursts+=1
        if not delta:return  # simultaneous observations do not create a zero cadence
        if delta>self.config.max_silence_ns:
            self.intervals.clear();self.first_ns=ns;self.silences+=1
            self.source_delays.clear();self.processing_delays.clear()
            if source_delay_ns is not None:self.source_delays.append(source_delay_ns)
            self.processing_delays.append(known_at_ns-ns)
            return
        self.intervals.append(delta)
        k=self.config.regime_samples
        if len(self.intervals)>=self.config.warmup+2*k:
            values=list(self.intervals);old=median(values[:-k]);recent=median(values[-k:])
            if recent>old*self.config.regime_factor or recent*self.config.regime_factor<old:
                self.intervals=deque(values[-k:],maxlen=self.config.window)
                self.first_ns=ns-sum(values[-k:]);self.regimes+=1
                self.source_delays=deque(list(self.source_delays)[-k:],maxlen=self.config.window)
                self.processing_delays=deque(list(self.processing_delays)[-k:],maxlen=self.config.window)

    def snapshot(self,now_ns):
        integer(now_ns,'cadence decision')
        if self.known_at_ns is not None and now_ns<self.known_at_ns:raise ValueError('CADENCE_LOOKAHEAD')
        base=dict(revision=self.revision,known_at_ns=self.known_at_ns,
            history_first_ns=None if self.last_ns is None else self.last_ns-sum(self.intervals),history_last_ns=self.last_ns,
            intervals_ns=list(self.intervals),observations=len(self.intervals),bursts=self.bursts,
            source_delay_samples_ns=list(self.source_delays),processing_delay_samples_ns=list(self.processing_delays),
            silence_resets=self.silences,regime_resets=self.regimes,
            interpretation='OBSERVATION_CADENCE_NOT_MARKET_CHANGE_RATE')
        if self.last_ns is None or len(self.intervals)<self.config.warmup+self.config.stabilization:
            return dict(base,status='INSUFFICIENT_CADENCE_HISTORY',entry_max_age_ns=None,future_max_lag_ns=None)
        if now_ns-self.last_ns>self.config.max_silence_ns:
            return dict(base,status='CADENCE_STALE_OBSERVATION_SILENCE',entry_max_age_ns=None,future_max_lag_ns=None)
        if self._cached is None:
            ordered=sorted(self.intervals);n=len(ordered)
            rank=max(0,(n*self.config.quantile_num+self.config.quantile_den-1)//self.config.quantile_den-1)
            q=ordered[rank];med=Fraction(median(ordered));mad=Fraction(median([abs(Fraction(v)-med) for v in ordered]))
            jitter=mad*Fraction(self.config.jitter_factor_num,self.config.jitter_factor_den)
            lag=ceil_fraction(q*Fraction(self.config.lag_factor_num,self.config.lag_factor_den)+jitter)
            entry=ceil_fraction(q*Fraction(self.config.entry_factor_num,self.config.entry_factor_den)+jitter)
            self._cached=dict(median_ns=str(med),quantile_ns=q,mad_ns=str(mad),
                entry_max_age_ns=min(self.config.max_entry_ns,max(self.config.min_entry_ns,entry)),
                future_max_lag_ns=min(self.config.max_lag_ns,max(self.config.min_lag_ns,lag)))
        return dict(base,status='CAUSAL_STABILIZED_ESTIMATE',**self._cached)
