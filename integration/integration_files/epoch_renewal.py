"""Bounded preventive acquisition for the opt-in Clock; no network client or execution authority.

A campaign owns at most one asynchronous fetch. Poll/start/close run between
cycles. The owner still decides every transition through the durable barrier.
Tests and the offline runner supply a synthetic public-time endpoint explicitly;
this module does not enable a live runner or confer consent.
"""
import asyncio
import copy
from dataclasses import asdict, dataclass, replace

from integration.integration_files.clock_discipline import ClockDiscipline
from integration.integration_files.epoch_clock import EpochQualification
from integration.integration_files.public_clock import select_clock
from common.receive_clock import ReceiveClock
from replay.replay_files.raw_market_models import ClockSample

NS_PER_MS = 1_000_000


class EpochRenewalError(ValueError):
    pass


@dataclass(frozen=True)
class RenewalLimits:
    samples: int
    request_timeout_ms: int
    campaign_budget_ms: int
    verification_budget_ms: int
    barrier_budget_ms: int
    boundary_closure_ms: int
    reaction_ms: int
    drain_bound_ms: int
    halt_bound_ms: int
    shutdown_bound_ms: int
    final_closure_ms: int
    safety_margin_ms: int
    epoch_lifetime_ms: int

    def __post_init__(self):
        for name, value in asdict(self).items():
            if type(value) is not int or value < (0 if name == "reaction_ms" else 1):
                raise EpochRenewalError("explicit finite renewal bound required: " + name)
        if not 20 <= self.samples <= 50:
            raise EpochRenewalError("a qualified campaign requires 20..50 fixed attempts")
        if self.request_timeout_ms > 15_000 or self.campaign_budget_ms > 60_000:
            raise EpochRenewalError("campaign/request limit exceeds the native public Clock procedure")
        if self.epoch_lifetime_ms <= self.procedure_ms + self.stop_reserve_ms + self.reaction_ms:
            raise EpochRenewalError("epoch lifetime cannot cover acquisition and stop reserve")

    @property
    def stop_reserve_ms(self):
        return (self.drain_bound_ms + self.halt_bound_ms + self.shutdown_bound_ms
                + self.final_closure_ms + self.safety_margin_ms)

    @property
    def procedure_ms(self):
        return (self.campaign_budget_ms + self.verification_budget_ms
                + self.barrier_budget_ms + self.boundary_closure_ms)


class EpochRenewalMonitor(ClockDiscipline):
    """Same bounded local discipline and native lead arithmetic across exchange epochs.

    Adopting an owner's new immutable view preserves A0, the adjacent observation,
    every retained regime, failure state, count and jitter. No local reanchor.
    """
    def __init__(self, view):
        if type(view) is not EpochQualification:
            raise EpochRenewalError("owned immutable epoch view required")
        super().__init__(view)

    def adopt_view(self, view):
        if self.failed:
            raise EpochRenewalError("renewal monitor already failed")
        previous = self.qualification
        if (type(view) is not EpochQualification or view.local != previous.local
                or view.epoch.index != previous.epoch.index + 1
                or view.epoch.previous_epoch_id != previous.epoch_id):
            self.failed = True
            raise EpochRenewalError("new owner view does not continue the same local Clock")
        self.qualification = view

    def assess(self, current, limits, *, exchange_width_limit_ms, remaining_campaign_ms=None):
        """Before a procedure, insufficient margin closes openings; it never authorizes a rescue.

        A collecting campaign supplies its remaining fixed budget, not a fresh
        full allowance at every poll. Real Clock faults remain latched.
        """
        procedure = limits.procedure_ms
        if remaining_campaign_ms is not None:
            if type(remaining_campaign_ms) is not int or not 0 <= remaining_campaign_ms <= limits.campaign_budget_ms:
                raise EpochRenewalError("invalid remaining campaign budget")
            procedure += remaining_campaign_ms - limits.campaign_budget_ms
        checked = copy.copy(self)  # status only reads the monitor and may latch insufficient-margin on this copy
        try:
            return checked.renewal_status(current, procedure_ns=procedure * NS_PER_MS,
                guard_ns=limits.stop_reserve_ms * NS_PER_MS, reaction_ns=limits.reaction_ms * NS_PER_MS,
                exchange_width_limit_ms=exchange_width_limit_ms)
        except ValueError as error:
            if str(error) == "CLOCK_RENEWAL_INSUFFICIENT_SAFE_MARGIN":
                return dict(action="DRAIN", reason=str(error), procedure_ns=procedure * NS_PER_MS,
                            guard_ns=limits.stop_reserve_ms * NS_PER_MS, authority_changed=False)
            self.failed = True
            raise


class ClockCampaign:
    """One warm-up and N fixed probes, selected once; no second Recovery owner or unbounded task queue."""
    def __init__(self, *, fetch_time, clock_sampler, view, limits, qualification_ref):
        if not callable(fetch_time) or not callable(clock_sampler) or type(view) is not EpochQualification:
            raise EpochRenewalError("explicit public-time supplier, original sampler and epoch view required")
        if type(limits) is not RenewalLimits or type(qualification_ref) is not str or not qualification_ref.strip():
            raise EpochRenewalError("explicit acquisition bounds/reference required")
        self.fetch, self.clock, self.view, self.limits, self.reference = fetch_time, clock_sampler, view, limits, qualification_ref
        self.state, self.fault, self.task = "IDLE", None, None
        self.started, self.deadline, self.expiry = None, None, None
        self.warmup, self.rows, self.previous = None, [], None
        self.candidate = self.campaign = None
        self._closure_used = False
        self.pending_row = None
        self.closure_observation = None

    def _observe(self):
        observed = self.clock()
        if type(observed) is not ReceiveClock:
            raise EpochRenewalError("original acquisition observation required")
        observed.__post_init__()
        if (self.view.local_anomalies(self.view.anchor, observed)
                or self.previous is not None and self.view.local_anomalies(self.previous, observed)):
            raise EpochRenewalError("CLOCK_CAMPAIGN_CONTINUITY_FAILED")
        self.previous = observed
        return observed

    def _fail(self, reason):
        self.fault = self.fault or str(reason) or type(reason).__name__  # a bare TimeoutError has no message
        self.state = "FAILED"
        if self.task is not None and not self.task.done():
            self.task.cancel()
        raise EpochRenewalError(self.fault)

    def start(self, observed):
        if self.state != "IDLE" or type(observed) is not ReceiveClock:
            raise EpochRenewalError("a campaign starts exactly once between cycles")
        observed.__post_init__()
        if self.view.local_anomalies(self.view.anchor, observed):
            self._fail("CLOCK_CAMPAIGN_START_INCOHERENT")
        self.started, self.previous = observed, observed
        self.deadline = observed.monotonic_before_ns + self.limits.campaign_budget_ms * NS_PER_MS
        self.state = "COLLECTING"

    async def _probe(self, index):
        before = self._observe()
        row = dict(index=index, purpose="WARM_KEEP_ALIVE" if index == -1 else "CAMPAIGN", before=asdict(before))
        self.pending_row = row
        try:
            server = await asyncio.wait_for(self.fetch(), self.limits.request_timeout_ms / 1000)
            after = self.clock()
            if type(after) is ReceiveClock:
                row["after"] = asdict(after)
            if (type(after) is not ReceiveClock or self.view.local_anomalies(before, after)
                    or self.view.local_anomalies(self.previous, after)):
                raise EpochRenewalError("CLOCK_REQUEST_OBSERVATION_DISAGREES")
            after.__post_init__()
            self.previous = after
            row["after"] = asdict(after)
            if type(server) is not int or server <= 0:
                raise ValueError("positive native serverTime required")
            sample = ClockSample(before.wall_ms, before.monotonic_before_ns, server, after.wall_ms, after.monotonic_after_ns)
            row.update(status="VALID", sample=asdict(sample))
        except EpochRenewalError:
            raise
        except Exception as error:
            after = self.clock()
            if (type(after) is not ReceiveClock or self.view.local_anomalies(before, after)
                    or self.view.local_anomalies(self.previous, after)):
                raise EpochRenewalError("CLOCK_REJECTED_PROBE_OBSERVATION_DISAGREES") from error
            self.previous = after
            row.update(after=asdict(after), status="REJECTED", reason=type(error).__name__ + ": " + str(error))
        return row

    def poll(self):
        """Nonblocking: harvest one completed probe or launch one; selection never installs authority."""
        if self.state != "COLLECTING":
            if self.state == "FAILED":
                raise EpochRenewalError(self.fault)
            return self.state
        try:
            observed = self._observe()
            if observed.monotonic_after_ns > self.deadline:
                self._fail("CLOCK_CAMPAIGN_DEADLINE_EXCEEDED")
            if self.task is not None:
                if not self.task.done():
                    return self.state
                row = self.task.result()
                self.task = None
                if self.warmup is None:
                    self.warmup = row
                    if row["status"] != "VALID":
                        self._fail("CLOCK_WARMUP_FAILED")
                else:
                    self.rows.append(row)
            if len(self.rows) == self.limits.samples:
                anchor = self._observe()
                # Predeclared formula, evaluated once at the original selection anchor;
                # a selected descriptor is never extended by subsequent polling.
                self.expiry = min(anchor.monotonic_after_ns + self.limits.epoch_lifetime_ms * NS_PER_MS,
                                  self.view.local.horizon_monotonic_ns)
                q = self.view.epoch.qualification
                selected, index = select_clock(copy.deepcopy(self.rows), anchor, expires_monotonic_ns=self.expiry,
                    quantization_ms=q.quantization_ms, server_event_skew_ms=q.server_event_skew_ms, drift_ppm=q.drift_ppm,
                    wall_monotonic_tolerance_ns=q.wall_monotonic_tolerance_ns, qualification_ref=self.reference)
                self.candidate = replace(selected, local_drift_ppm=q.local_drift_ppm)
                self.campaign = dict(rows=copy.deepcopy(self.rows), anchor=asdict(anchor), selected_index=index,
                    warmup=self.warmup, procedure=dict(samples=self.limits.samples,
                        request_timeout_ms=self.limits.request_timeout_ms, campaign_budget_ms=self.limits.campaign_budget_ms,
                        started=asdict(self.started), epoch_lifetime_ms=self.limits.epoch_lifetime_ms,
                        expires_monotonic_ns=self.expiry))
                self.state = "READY"
                return self.state
            index = -1 if self.warmup is None else len(self.rows)
            self.task = asyncio.create_task(self._probe(index))
            return self.state
        except (ValueError, TypeError, KeyError, asyncio.CancelledError) as error:
            self._fail(error)

    def take(self):
        if self.state != "READY":
            raise EpochRenewalError("candidate unavailable, already consumed, or campaign closed")
        self.state = "CONSUMED"
        return self.candidate, copy.deepcopy(self.campaign)

    async def independent_closure(self):
        """One fresh bounded probe after selection; not part of selection and never a repair."""
        if self.state not in ("READY", "CONSUMED") or self._closure_used:
            raise EpochRenewalError("independent closure requires a selected candidate")
        self._closure_used = True
        before = self._observe()
        try:
            server = await asyncio.wait_for(self.fetch(), self.limits.boundary_closure_ms / 1000)
            after = self.clock()
            self.closure_observation = dict(before=before, after=after, server_time_ms=server)  # evidence, kept on failure
            if (type(server) is not int or server <= 0 or type(after) is not ReceiveClock
                    or self.view.local_anomalies(before, after)):
                self._fail("CLOCK_BOUNDARY_CLOSURE_INVALID")
            for q in (self.view, self.candidate):
                if not q.exchange_interval(before.monotonic_before_ns)[0] <= server <= q.exchange_interval(after.monotonic_after_ns)[1]:
                    self._fail("CLOCK_BOUNDARY_CLOSURE_OUTSIDE_INTERVAL")
            self.previous = after
            return dict(before=before, after=after, server_time_ms=server)
        except (ValueError, TypeError, asyncio.TimeoutError) as error:
            self._fail(error)

    async def close(self):
        """Cancel and join outstanding acquisition; no late response can become an installed candidate."""
        if self.task is not None:
            self.task.cancel()
            try:
                await self.task
            except (asyncio.CancelledError, Exception):
                pass
            self.task = None
        self.state = "CLOSED"
        self.candidate = None
