"""Synthetic but internally consistent multi-epoch Clock fixtures (artificial domains, no network).

The exchange domain of test_causal_clock: server 1000 ms at monotonic 10..30 ms, wall
= 1_000_000 + monotonic_ms - 30. Candidates Qk are sampled later, each with its own
selection anchor and expiry and the same assumptions; their server times are chosen
inside the active interval so overlap and closure are genuinely satisfied. Every helper
only builds inputs: the session and the journal replay decide what is valid.
"""
from dataclasses import asdict, replace

from integration.integration_files.causal_clock import ClockQualification
from integration.integration_files.epoch_clock import EpochTimedProfile, ExchangeEpoch, SessionLocalClock
from integration.integration_tests.test_causal_clock import MS, observation
from recovery.recovery_files.epoch_journal import campaign_sha256
from recovery.recovery_tests.test_timed_session import Samples, cycle_samples
from replay.replay_files.raw_market_models import ClockSample

ASSUMPTIONS = dict(quantization_ms=1, server_event_skew_ms=5, drift_ppm=100, wall_monotonic_tolerance_ns=0,
                   local_drift_ppm=50)
REF = "TEST_ONLY_MULTI_EPOCH_ARTIFICIAL_DOMAIN"


def policy(**changes):
    result = dict(ASSUMPTIONS, max_epochs=8, max_total_cycles=1000, max_session_duration_ms=100_000,
                max_manifest_orders=64, max_manifest_events=256, max_transition_bytes=1_000_000, max_campaign_rows=60,
                stop_reserve_ms=300, commit_budget_ms=50, segment_cycles=20, cadence_ms=200) | changes
    result['timing']=dict(publication_delay_ms=50,routing_budget_ms=20,feedback_budget_ms=100,max_step_ms=200,
                          latency=dict(place_arrival_ms=0,place_ack_ms=0,cancel_arrival_ms=0,cancel_effective_ms=0))
    result["drain_cycles"] = changes.get("drain_cycles", result["segment_cycles"])
    return result


def server_at(ms):
    """A server time consistent with the base exchange domain at monotonic ms (offset +980)."""
    return 980 + ms


def campaign(sample_ms, anchor_ms, *, server=None, rows=1, width=10):
    """Native campaign rows (select_clock format) and the selection anchor; the first row is the narrowest.

    width=20 reproduces Q0's geometry exactly (same offset and uncertainty): identical exchange intervals.
    """
    entries = []
    for index in range(rows):
        start, end = sample_ms + index * 2, sample_ms + index * 2 + width + index
        sample = ClockSample(1_000_000 + start - 30, start * MS,
                             server_at(start + width // 2) if server is None else server + index * 2,
                             1_000_000 + end - 30, end * MS)
        entries.append(dict(index=index, status="VALID", sample=asdict(sample)))
    return dict(rows=entries, anchor=asdict(observation(anchor_ms)), selected_index=0)


def candidate(campaign_value, expires_ms):
    sample = ClockSample(**campaign_value["rows"][campaign_value["selected_index"]]["sample"])
    anchor = observation(campaign_value["anchor"]["monotonic_before_ns"] // MS)
    return ClockQualification(sample, anchor, expires_ms * MS, ASSUMPTIONS["quantization_ms"],
        ASSUMPTIONS["server_event_skew_ms"], ASSUMPTIONS["drift_ppm"], ASSUMPTIONS["wall_monotonic_tolerance_ns"], REF,
        ASSUMPTIONS["local_drift_ppm"])


def q0(expires_ms=2000):
    return ClockQualification(ClockSample(999980, 10 * MS, 1000, 1000000, 30 * MS), observation(30), expires_ms * MS,
        ASSUMPTIONS["quantization_ms"], ASSUMPTIONS["server_event_skew_ms"], ASSUMPTIONS["drift_ppm"],
        ASSUMPTIONS["wall_monotonic_tolerance_ns"], REF, ASSUMPTIONS["local_drift_ppm"])


def profile(*samples, q0_expires_ms=2000, horizon_ms=100_000, policy_changes=None, **changes):
    q = q0(q0_expires_ms)
    local = SessionLocalClock(q.anchor, ASSUMPTIONS["wall_monotonic_tolerance_ns"], ASSUMPTIONS["local_drift_ppm"],
                              horizon_ms * MS)
    epoch0 = ExchangeEpoch(0, q, campaign_sha256(dict(rows=[], anchor=asdict(q.anchor), selected_index=0)), None)
    values = dict(local=local, q0=epoch0, policy=policy(**(policy_changes or {})), publication_delay_ms=50,
                  routing_budget_ms=20, feedback_budget_ms=100, max_step_ms=200, expiry_margin_ms=10,
                  completeness_ref="TEST_ONLY_NO_FEED_CERTIFICATION", clock_sampler=Samples(*samples))
    return EpochTimedProfile(**(values | changes))


def closure(before_ms, after_ms, server=None):
    return dict(before=observation(before_ms), after=observation(after_ms),
                server_time_ms=server_at((before_ms + after_ms) // 2) if server is None else server)


def barrier_samples(at):
    """reconciled_at, Health check, overlap, ready, complete: the barrier's own observations."""
    return tuple(observation(at + offset) for offset in (0, 1, 2, 3, 5))


__all__ = ["MS", "candidate", "campaign", "closure", "cycle_samples", "barrier_samples", "observation", "policy",
           "profile", "q0", "replace", "server_at"]


def owner_values(pending_ms=2000):
    """Timed runtime owners whose pending deadlines cover the artificial 200 ms cadence geometry (test only)."""
    from integration.integration_files.risk_session_state import start_risk_session
    from recovery.recovery_tests.health_fixture import runtime
    values = runtime()
    session = values["risk_session"]
    config = session.risk_config
    config = replace(config, pending_new_timeout=replace(config.pending_new_timeout, limit=pending_ms),
                     cancel_pending_timeout=replace(config.cancel_pending_timeout, limit=pending_ms))
    values["risk_session"] = start_risk_session(values["accounting_state"], values["market_state"], config, session.latch)
    return {name: values[name] for name in ("market_state", "accounting_state", "risk_session", "risk_control")}
