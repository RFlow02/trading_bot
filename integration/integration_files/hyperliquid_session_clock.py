"""Multi-epoch session Clock for Hyperliquid public-data Paper.

Same native arithmetic as the multi-epoch stack: one local anchor A0 (SessionLocalClock), exchange epochs
selected by bounded public-time campaigns (acquire_clock / ClockCampaign), a local discipline monitor that
decides when to renew (EpochRenewalMonitor). Only the public-time source (exchangeStatus) and its declared
skew are Hyperliquid's. There is no Recovery barrier: local Paper holds no venue authority, so a renewal
replaces the read view between frames after the native continuity checks. Every acquisition, renewal or
local-discipline failure is terminal for the run, never a fallback to the wall clock.

Local time: by default the operating-system wall clock. `exchange_anchored_sampler` replaces it with the monotonic
clock anchored to exchangeStatus: no Paper decision reads the OS wall clock, which on this machine ran up to
~800 ms off NTP and is corrected by Windows in slews or steps that would stop a multi-day run. Every exchange
epoch, renewal and continuity check still runs; only the OS clock leaves the trust chain (it is still recorded).
The monotonic clock runs at its own rate: live 2026-10-25 it lost ~80 ms/h (22 ppm) against exchangeStatus, and a
fixed offset failed the renewal skew margin after 9.85 h. Each adopted renewal re-aims the offset at its campaign's
minimum-RTT probe (the anchor's estimator) and the wall reading slews there at most WALL_SLEW_MAX_PPM, half the
declared local drift bound: never a step, and every Clock limit is unchanged.

Renewal retries (2026-10-29, docs/HL_CONTINUOUS_PAPER_V1.md): Hyperliquid's public time and WebSocket event times
fall seconds behind the true instant in episodes. Live examples: 3 s at 2026-10-29 20:01 UTC; 7 s for 54 s on
2026-10-28; up to 11.8 s for more than 6 min at 2026-10-29 20:41 UTC. A renewal campaign or its closure probe inside
such an episode disagrees with the current epoch. That was terminal, although only the candidate is in doubt.

A candidate rejected for an exchange-side observation is now discarded and recorded. The current epoch stays, with
its own bounds unchanged, and a new campaign starts after retry_backoff_ms. Campaigns start once the epoch is
renewal_age_ms old, well before the native lead, so the retries span the rest of the epoch's lifetime. The run
still stops when the current epoch's margin runs out (DRAIN). Local-clock faults stay terminal.
"""
from dataclasses import asdict, dataclass, fields, replace
import json
from pathlib import Path
import time

from common.receive_clock import ReceiveClock, sample_receive_clock
from integration.integration_files.epoch_clock import (
    EpochQualification, ExchangeEpoch, SessionLocalClock, domain_hash, epoch_id, session_clock_root,
)
from integration.integration_files.epoch_renewal import ClockCampaign, EpochRenewalError, EpochRenewalMonitor, RenewalLimits
from integration.integration_files.public_clock import ClockAcquisitionError, acquire_clock, renewal_check

NS_PER_MS = 1_000_000
PPM = 1_000_000
WALL_SLEW_MAX_PPM = 50  # half the declared local drift bound (100 ppm): a correction the discipline already admits
CAMPAIGN_DOMAIN = "STARK/CLOCK/CAMPAIGN/V1"  # recovery.epoch_journal.campaign_sha256, same domain
# Candidate faults that say the LOCAL clock is inconsistent: never retried
LOCAL_FAULTS = frozenset({'CLOCK_CAMPAIGN_START_INCOHERENT', 'CLOCK_CAMPAIGN_CONTINUITY_FAILED',
                          'CLOCK_REQUEST_OBSERVATION_DISAGREES', 'CLOCK_REJECTED_PROBE_OBSERVATION_DISAGREES',
                          'RENEWAL_LOCAL_CLOCK_DISAGREEMENT', 'RENEWAL_PROJECTED_LOCAL_TIME_DISAGREES'})


class HyperliquidClockError(ValueError):
    pass


@dataclass(frozen=True)
class HyperliquidClockProfile:
    """Declared assumptions. Local ones match the MEXC multi-epoch plans on this machine; the exchange skew is
    Hyperliquid's: exchangeStatus trailed the NTP-corrected request instant by 160-310 ms (2026-10-23)."""
    samples: int = 20
    timeout_seconds: float = 2.
    campaign_seconds: float = 30.
    quantization_ms: int = 1
    server_event_skew_ms: int = 1000
    drift_ppm: int = 100
    local_drift_ppm: int = 100
    wall_tolerance_ns: int = 5_000_000
    exchange_width_limit_ms: int = 4000
    renewal: RenewalLimits = RenewalLimits(
        samples=20, request_timeout_ms=2000, campaign_budget_ms=30_000, verification_budget_ms=30,
        barrier_budget_ms=65, boundary_closure_ms=2000, reaction_ms=1250, drain_bound_ms=5000, halt_bound_ms=5000,
        shutdown_bound_ms=5000, final_closure_ms=5000, safety_margin_ms=10_000, epoch_lifetime_ms=3_600_000)
    renewal_age_ms: int = 600_000      # renew once the epoch is this old; retries fill the rest of its lifetime
    retry_backoff_ms: int = 15_000     # wait after a rejected candidate before the next campaign

    def __post_init__(self):
        for name in ('samples', 'quantization_ms', 'server_event_skew_ms', 'drift_ppm', 'local_drift_ppm',
                     'wall_tolerance_ns', 'exchange_width_limit_ms', 'renewal_age_ms', 'retry_backoff_ms'):
            if type(getattr(self, name)) is not int or getattr(self, name) < 0:
                raise HyperliquidClockError('explicit nonnegative Clock assumption required: ' + name)
        if type(self.renewal) is not RenewalLimits or self.renewal.samples != self.samples:
            raise HyperliquidClockError('renewal campaigns use the same fixed sample count as Q0')

    @classmethod
    def from_payload(cls, value):
        value = dict(value)
        if 'renewal' in value:
            value['renewal'] = RenewalLimits(**value['renewal'])
        return cls(**value)

    def payload(self):
        return {f.name: asdict(self.renewal) if f.name == 'renewal' else getattr(self, f.name) for f in fields(self)}


async def exchange_anchor_offset_ns(fetch_time, probes=5, monotonic=time.monotonic_ns):
    """Offset mapping monotonic ns to the exchangeStatus time scale: the minimum-RTT probe, at its midpoint."""
    best = None
    for _ in range(probes):
        before = monotonic()
        server = await fetch_time()
        after = monotonic()
        if type(server) is not int or server <= 0 or after < before:
            raise HyperliquidClockError('positive exchange time and ordered monotonic readings required')
        if best is None or after - before < best[0]:
            best = (after - before, server*NS_PER_MS - (before + after)//2)
    return best[1]


class ExchangeAnchoredSampler:
    """ReceiveClock whose wall reading is monotonic + an exchange offset: no OS wall clock and never a step. A
    retarget slews the offset from its current value toward the new one at WALL_SLEW_MAX_PPM, then holds it."""

    def __init__(self, offset_ns, monotonic=time.monotonic_ns):
        if type(offset_ns) is not int:
            raise HyperliquidClockError('integer offset required')
        self.monotonic = monotonic
        self.base, self.since_ns, self.correction = offset_ns, None, 0

    def offset(self, monotonic_ns):
        if not self.correction:
            return self.base
        slewed = min(abs(self.correction), (monotonic_ns - self.since_ns)*WALL_SLEW_MAX_PPM//PPM)
        return self.base + (slewed if self.correction > 0 else -slewed)

    def __call__(self):
        before = self.monotonic()
        after = self.monotonic()
        return ReceiveClock(before + self.offset(before), before, after)

    def retarget(self, offset_ns, monotonic_ns):
        """Aim at offset_ns from the offset in force at monotonic_ns; returns the correction to slew (ns)."""
        if type(offset_ns) is not int or type(monotonic_ns) is not int or (
                self.since_ns is not None and monotonic_ns < self.since_ns):
            raise HyperliquidClockError('integer offset and forward monotonic reading required')
        current = self.offset(monotonic_ns)
        self.base, self.since_ns, self.correction = current, monotonic_ns, offset_ns - current
        return self.correction


def exchange_anchored_sampler(offset_ns, monotonic=time.monotonic_ns):
    return ExchangeAnchoredSampler(offset_ns, monotonic)


def campaign_offset_ns(campaign):
    """exchange_anchor_offset_ns over a renewal campaign's valid rows: the minimum-RTT probe, at its midpoint."""
    samples = [r['sample'] for r in campaign['rows'] if r.get('status') == 'VALID']
    if not samples:
        raise HyperliquidClockError('a renewal campaign without a valid probe')
    s = min(samples, key=lambda x: x['response_received_monotonic_ns'] - x['request_started_monotonic_ns'])
    return s['server_timestamp_ms']*NS_PER_MS - (s['request_started_monotonic_ns'] + s['response_received_monotonic_ns'])//2


def campaign_sha256(campaign):
    return domain_hash(CAMPAIGN_DOMAIN, campaign)


class HyperliquidSessionClock:
    """Owns the current EpochQualification; interval() is the only read used by the Paper runner."""

    def __init__(self, profile, *, fetch_time, session_id, evidence_dir, sampler=sample_receive_clock):
        if type(profile) is not HyperliquidClockProfile or not callable(fetch_time) or type(session_id) is not str:
            raise HyperliquidClockError('explicit profile, public-time supplier and session identity required')
        self.profile, self.fetch, self.session_id, self.sampler = profile, fetch_time, session_id, sampler
        self.evidence = Path(evidence_dir)
        self.view = self.monitor = self.root = self.campaign = None
        self.epochs = []
        self.rejections = []          # reasons of every rejected renewal candidate, in order
        self.rejected_in_epoch = 0    # rejections since the current epoch was adopted
        self.retry_after_ns = 0

    def _record(self, row):
        with (self.evidence/'clock_epochs.ndjson').open('a', encoding='utf-8') as out:
            out.write(json.dumps(row, sort_keys=True, allow_nan=False) + '\n')

    async def start(self, horizon_seconds):
        """Q0 becomes epoch 0; A0 is its selection anchor; the local horizon is the declared run duration."""
        if self.view is not None or type(horizon_seconds) is not int or horizon_seconds <= 0:
            raise HyperliquidClockError('the session Clock starts once with a finite horizon')
        p = self.profile
        started = self.sampler()
        q, selection = await acquire_clock(self.fetch, samples=p.samples, timeout_seconds=p.timeout_seconds,
            campaign_seconds=p.campaign_seconds,
            expires_monotonic_ns=started.monotonic_after_ns + p.renewal.epoch_lifetime_ms*NS_PER_MS,
            assumptions=dict(quantization_ms=p.quantization_ms, server_event_skew_ms=p.server_event_skew_ms,
                             drift_ppm=p.drift_ppm, wall_monotonic_tolerance_ns=p.wall_tolerance_ns,
                             qualification_ref='HL_EXCHANGE_STATUS_Q0'),
            output=self.evidence/'clock_q0.ndjson', clock_sampler=self.sampler)
        q = replace(q, local_drift_ppm=p.local_drift_ppm)
        local = SessionLocalClock(q.anchor, p.wall_tolerance_ns, p.local_drift_ppm,
                                  q.anchor.monotonic_before_ns + horizon_seconds*1_000_000_000)
        epoch = ExchangeEpoch(0, q, campaign_sha256(selection), None)
        self.root = session_clock_root(self.session_id, local, p.payload(), epoch)
        self.view = EpochQualification(local, epoch, epoch_id(self.session_id, self.root, epoch))
        self.monitor = EpochRenewalMonitor(self.view)
        return self._adopted(dict(root=self.root, local=local.descriptor()))

    def _adopted(self, extra):
        row = dict(epoch=self.view.epoch.descriptor(), epoch_id=self.view.epoch_id, **extra)
        self._record(row)
        self.epochs.append(dict(index=self.view.epoch.index, epoch_id=self.view.epoch_id,
                                expires_monotonic_ns=self.view.expires_monotonic_ns))
        return row

    def interval(self, monotonic_ns):
        """Outward exchange-time bounds (ms) at a local monotonic reading of the current epoch."""
        return self.view.exchange_interval(monotonic_ns)

    async def tick(self):
        """Between frames: discipline check, then at most one probe of a renewal campaign.

        Returns the adopted epoch record when a renewal completes, else None. A candidate rejected for an
        exchange-side observation is recorded and retried (module docstring); every other Clock failure raises.
        """
        p = self.profile
        try:
            observed = self.sampler()
            self.monitor.observe(observed)
            remaining = (None if self.campaign is None else
                         max(0, (self.campaign.deadline - observed.monotonic_after_ns)//NS_PER_MS))
            status = self.monitor.assess(observed, p.renewal, exchange_width_limit_ms=p.exchange_width_limit_ms,
                                         remaining_campaign_ms=remaining)
            if status['action'] == 'DRAIN':
                raise HyperliquidClockError(status['reason'] + (
                    f' after {self.rejected_in_epoch} rejected renewals (last: {self.rejections[-1]})'
                    if self.rejected_in_epoch else ''))
            age_ns = observed.monotonic_after_ns - self.view.epoch.qualification.anchor.monotonic_after_ns
            due = status['action'] == 'ACQUIRE_CANDIDATE' or age_ns >= p.renewal_age_ms*NS_PER_MS
            if self.campaign is None and due and observed.monotonic_after_ns >= self.retry_after_ns:
                self.campaign = ClockCampaign(fetch_time=self.fetch, clock_sampler=self.sampler, view=self.view,
                                              limits=p.renewal, qualification_ref='HL_EXCHANGE_STATUS_RENEWAL')
                self.campaign.start(observed)
            if self.campaign is None:
                return None
            try:
                if self.campaign.poll() != 'READY':
                    return None
                candidate, campaign = self.campaign.take()
                closure = await self.campaign.independent_closure()
                epoch = ExchangeEpoch(self.view.epoch.index + 1, candidate, campaign_sha256(campaign), self.view.epoch_id)
                view = EpochQualification(self.view.local, epoch, epoch_id(self.session_id, self.root, epoch))
                check = renewal_check(self.view, view, self.sampler())
            except (EpochRenewalError, ClockAcquisitionError) as error:
                if str(error) in LOCAL_FAULTS:
                    raise
                await self._reject(str(error), observed)
                return None
            self.view = view
            self.monitor.adopt_view(view)
            self.rejected_in_epoch = 0
            await self.close()
            extra = {}
            if type(self.sampler) is ExchangeAnchoredSampler:
                correction = self.sampler.retarget(campaign_offset_ns(campaign), self.sampler.monotonic())
                extra['wall_slew'] = dict(correction_ns=correction, max_ppm=WALL_SLEW_MAX_PPM)
            return self._adopted(dict(campaign=campaign, closure=dict(before=asdict(closure['before']),
                after=asdict(closure['after']), server_time_ms=closure['server_time_ms']), continuity=check, **extra))
        except BaseException:
            await self.close()
            raise

    async def _reject(self, reason, observed):
        """Discard the candidate, keep the current epoch, record what was seen and wait before the next campaign."""
        campaign, self.campaign = self.campaign, None
        closure = campaign.closure_observation
        if closure is not None:
            bounds = {}
            for name, q in (('current', self.view), ('candidate', campaign.candidate)):
                try:
                    bounds[name] = [q.exchange_interval(closure['before'].monotonic_before_ns)[0],
                                    q.exchange_interval(closure['after'].monotonic_after_ns)[1]]
                except (AttributeError, ValueError):
                    bounds[name] = None
            closure = dict(before=asdict(closure['before']), after=asdict(closure['after']),
                           server_time_ms=closure['server_time_ms'], allowed_ms=bounds)
        await campaign.close()
        self.rejections.append(reason)
        self.rejected_in_epoch += 1
        self.retry_after_ns = observed.monotonic_after_ns + self.profile.retry_backoff_ms*NS_PER_MS
        self._record(dict(rejected_renewal=dict(reason=reason, epoch_index=self.view.epoch.index,
            epoch_id=self.view.epoch_id, attempt_in_epoch=self.rejected_in_epoch, observed=asdict(observed),
            warmup=campaign.warmup, rows=campaign.rows, closure=closure, retry_after_monotonic_ns=self.retry_after_ns)))

    @property
    def collecting(self):
        return self.campaign is not None

    async def close(self):
        campaign, self.campaign = self.campaign, None
        if campaign is not None:
            await campaign.close()
