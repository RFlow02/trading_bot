"""STARK_MULTI_EPOCH_CLOCK_V1 journal grammar (D-MEC-2/4/7): GENESIS v2, START/FEEDBACK v3, CLOCK_EPOCH_TRANSITION v1.

ClockCursor is the bounded Clock state of one replay: session-local clock A0, the
active exchange epoch, the clock chain, a pending barrier awaiting its completion
proof, the last feedback observation and a catalog of at most max_epochs descriptors.
It re-derives every identity and recomputes every interval from the journaled
descriptors; it never infers an epoch from wall time or from the latest file found.

A transition is accepted only between cycles, immediately after a checkpoint, and is
checked independently: identity and parent, successor descriptor and its campaign
selection, covered prefix, ordering after the last feedback, overlap and local
continuity, the independent closure, Health/Risk at the barrier (all OK, or the exact
G3 pending-CANCEL condition), the carry manifest digest and limits, and the envelope.
The first START of the new epoch must carry the barrier completion proof.
"""
from dataclasses import replace
import hashlib

from integration.integration_files.epoch_clock import (
    CLOCK_CONTRACT, MANIFEST_DOMAIN, EpochQualification, ExchangeEpoch, SessionLocalClock, chain_start, chain_step,
    domain_hash, epoch_id, is_digest, session_clock_root)
from integration.integration_files.public_clock import select_clock
from market_data.market_files.mexc_feed_evidence import ReceiveClock

TRANSITION = "CLOCK_EPOCH_TRANSITION"
POLICY_DOMAIN = "STARK/CLOCK/POLICY/V1"
CAMPAIGN_DOMAIN = "STARK/CLOCK/CAMPAIGN/V1"
ASSUMPTIONS = ("quantization_ms", "server_event_skew_ms", "drift_ppm", "wall_monotonic_tolerance_ns", "local_drift_ppm")
LIMITS = ("max_epochs", "max_total_cycles", "max_session_duration_ms", "max_manifest_orders", "max_manifest_events",
          "max_transition_bytes", "max_campaign_rows", "stop_reserve_ms", "commit_budget_ms", "segment_cycles",
          "cadence_ms")
GENESIS_CLOCK_KEYS = frozenset({"clock_contract", "local_clock", "clock_policy", "q0", "clock_root"})
START_V3_EXTRA = frozenset({"epoch_index", "epoch_id", "clock_chain", "barrier"})
FEEDBACK_V3_KEYS = frozenset({"version", "session_id", "feedback_batch_id", "observing_cycle_id", "feedback_processed_at_ms",
                              "final_time_ms", "execution_responses", "processed_event_metadata", "clock",
                              "epoch_index", "epoch_id"})
TRANSITION_KEYS = frozenset({"version", "session_id", "transition_id", "genesis_sha256", "clock_root", "index",
                             "previous_epoch_id", "previous_chain", "successor", "successor_epoch_id", "prefix",
                             "boundary", "carry", "envelope", "campaign"})
PREFIX_KEYS = frozenset({"last_sequence", "last_record_id", "last_record_sha256", "covered_prefix_sha256",
                         "last_checkpoint_sequence", "last_checkpoint_id", "owners_sha256", "last_completed_cycle_id"})
BOUNDARY_KEYS = frozenset({"ready", "commit_deadline_monotonic_ns", "paper_frontier_ms", "overlap", "closure", "health", "risk"})
CARRY_KEYS = frozenset({"orders", "paper_events", "public_events", "digest"})
ENVELOPE_KEYS = frozenset({"policy_sha256", "stop_reserve_ms", "segment_forecast"})
CAMPAIGN_KEYS = frozenset({"rows", "anchor", "selected_index"})
NS_PER_MS = 1_000_000
G3_CAUSE = "RECONCILIATION_CANCEL_PENDING"


class EpochJournalError(ValueError):
    """The multi-epoch Clock evidence is structurally invalid."""


def _require(condition, message):
    if not condition:
        raise EpochJournalError(message)


def _observation(value, name):
    _require(type(value) is dict and set(value) == {"wall_ns", "monotonic_before_ns", "monotonic_after_ns"}
             and all(type(v) is int and v >= 0 for v in value.values()), f"invalid {name} observation")
    return ReceiveClock(**value)


def _int(value, name, minimum=0):
    _require(type(value) is int and value >= minimum, f"invalid {name}")
    return value


def validate_policy(policy, q0=None):
    """The fingerprinted policy: identical assumptions for every epoch, finite limits and reserves."""
    _require(type(policy) is dict and set(policy) == set(ASSUMPTIONS) | set(LIMITS), "invalid Clock policy schema")
    for name in ASSUMPTIONS:
        _int(policy[name], name)
    for name in LIMITS:
        _int(policy[name], name, 1)
    _require(policy["max_epochs"] >= 2, "a multi-epoch policy admits at least one renewal")
    if q0 is not None:
        _require(all(getattr(q0, name) == policy[name] for name in ASSUMPTIONS), "Q0 assumptions differ from the policy")
    return policy


def policy_sha256(policy):
    return domain_hash(POLICY_DOMAIN, policy)


def campaign_sha256(campaign):
    return domain_hash(CAMPAIGN_DOMAIN, campaign)


def manifest_digest(orders, paper_events, public_events):
    return domain_hash(MANIFEST_DOMAIN, orders, paper_events, public_events)


def carry_orders(store, symbol):
    """Working-set OMS orders active at a barrier: identity, local times, residuals; no history."""
    return [dict(client_order_id=order.client_order_id, exchange_order_id=order.exchange_order_id,
                 status=order.status.value, side=str(order.side), price=repr(order.price),
                 original_quantity=repr(order.original_quantity), filled_quantity=repr(order.filled_quantity),
                 created_at_ms=order.created_at_ms, updated_at_ms=order.updated_at_ms, cancel_pending=bool(order.cancel_pending))
            for order in sorted(store.active_orders(symbol), key=lambda value: value.client_order_id)]


def genesis_clock(session_id, local, epoch0, policy):
    """GENESIS v2 configuration fields; the root does not depend on the GENESIS fingerprint."""
    validate_policy(policy, epoch0.qualification)
    root = session_clock_root(session_id, local, policy, epoch0)
    return dict(clock_contract=CLOCK_CONTRACT, local_clock=local.descriptor(), clock_policy=policy,
                q0=epoch0.descriptor(), clock_root=root)


class ClockCursor:
    """Bounded Clock state of one replay (see module docstring)."""

    def __init__(self, session_id, configuration):
        _require(GENESIS_CLOCK_KEYS <= set(configuration) and configuration["clock_contract"] == CLOCK_CONTRACT,
                 "GENESIS v2 requires the multi-epoch Clock contract")
        _require(configuration.get("checkpoint_version") == 4, "the multi-epoch Clock requires checkpoint v4")
        self.session_id = session_id
        self.local = SessionLocalClock.from_descriptor(configuration["local_clock"])
        epoch0 = ExchangeEpoch.from_descriptor(configuration["q0"])
        _require(epoch0.index == 0, "Q0 must be epoch 0")
        self.policy = validate_policy(configuration["clock_policy"], epoch0.qualification)
        self.root = session_clock_root(session_id, self.local, self.policy, epoch0)
        _require(configuration["clock_root"] == self.root, "Clock root differs from its descriptors")
        self.active, self.active_id = epoch0, epoch_id(session_id, self.root, epoch0)
        self.view = EpochQualification(self.local, epoch0, self.active_id)
        self.chain = chain_start(self.root, self.active_id)
        self.catalog = {self.active_id: epoch0}  # bounded by max_epochs
        self.timeline = [(0, self.active_id, None, None)]  # (index, id, ready, complete): installation windows
        self.pending_barrier = None
        self.last_feedback = None
        self.cycles = self.transitions = 0

    # -- cycles --------------------------------------------------------------------------------------
    def on_start(self, payload):
        _require(set(payload) >= START_V3_EXTRA, "START v3 lacks its epoch binding")
        _require(payload["epoch_index"] == self.active.index and payload["epoch_id"] == self.active_id
                 and payload["clock_chain"] == self.chain, "START epoch or clock chain differs from the active authority")
        decision = _observation(payload["decision_clock"], "decision")
        barrier = payload["barrier"]
        if self.pending_barrier is None:
            _require(barrier is None, "START carries a barrier proof without a barrier")
        else:
            pending = self.pending_barrier
            _require(type(barrier) is dict and set(barrier) == {"sequence", "transition_id", "complete"}
                     and barrier["sequence"] == pending["sequence"] and barrier["transition_id"] == pending["transition_id"],
                     "first START of the epoch must prove its barrier")
            complete = _observation(barrier["complete"], "barrier completion")
            ready = pending["ready"]
            _require(complete.monotonic_before_ns >= ready.monotonic_after_ns
                     and complete.monotonic_after_ns <= pending["deadline"], "barrier completion is late or misordered")
            _require(not self.local.local_anomalies(ready, complete) and not self.local.local_anomalies(complete, decision),
                     "barrier completion local Clock is incoherent")
            _require(decision.monotonic_before_ns >= complete.monotonic_after_ns, "START precedes the barrier completion")
            index, identifier, _, _ = self.timeline[-1]
            self.timeline[-1] = (index, identifier, ready, complete)
            self.pending_barrier = None
        self.cycles += 1
        _require(self.cycles <= self.policy["max_total_cycles"], "multi-epoch cycle limit exceeded")
        _require(decision.monotonic_after_ns - self.local.anchor.monotonic_before_ns
                 <= self.policy["max_session_duration_ms"] * NS_PER_MS, "multi-epoch session duration exceeded")
        view = self.view
        _require(not view.local_anomalies(view.anchor, decision), "decision Clock incoherent with A0")
        _require(view.local_ms(decision) == payload["decision_processed_at_ms"], "decision local time is not A0 time")
        lower, _ = view.exchange_interval(decision.monotonic_before_ns)
        _require(payload["target_exchange_ms"] <= lower - payload["publication_delay_ms"],
                 "target frontier beyond the active epoch's completeness cutoff")
        view.exchange_interval(payload["feedback_deadline_monotonic_ns"])  # deadline inside the active epoch

    def on_feedback(self, start, payload):
        _require(set(payload) == FEEDBACK_V3_KEYS, "invalid FEEDBACK v3 schema")
        _require(payload["epoch_index"] == start["epoch_index"] and payload["epoch_id"] == start["epoch_id"],
                 "FEEDBACK epoch differs from its START")
        observed = _observation(payload["clock"]["feedback"], "feedback")
        _require(self.view.local_ms(observed) == payload["feedback_processed_at_ms"], "feedback local time is not A0 time")
        self.view.exchange_interval(observed.monotonic_after_ns)
        self.last_feedback = observed

    # -- transition ----------------------------------------------------------------------------------
    def on_transition(self, record, payload, *, previous_record, previous_payload, prefix_digest, genesis_record):
        _require(type(payload) is dict and set(payload) == TRANSITION_KEYS and payload["version"] == 1,
                 "invalid CLOCK_EPOCH_TRANSITION schema")
        _require(len(record.payload_json.encode("utf-8")) <= self.policy["max_transition_bytes"], "transition record too large")
        _require(payload["session_id"] == record.session_id == self.session_id
                 and payload["transition_id"] == record.record_id == record.correlation_id, "transition identity differs")
        _require(payload["genesis_sha256"] == hashlib.sha256(genesis_record.payload_json.encode("utf-8")).hexdigest()
                 and payload["clock_root"] == self.root, "transition is bound to another GENESIS or Clock root")
        _require(self.pending_barrier is None and self.last_feedback is not None,
                 "a transition requires a completed cycle since the previous barrier")
        index = payload["index"]
        _require(type(index) is int and index == self.active.index + 1 and index < self.policy["max_epochs"],
                 "transition skips, repeats or exceeds the epoch limit")
        _require(payload["previous_epoch_id"] == self.active_id and payload["previous_chain"] == self.chain,
                 "transition parent differs from the active authority")
        successor = ExchangeEpoch.from_descriptor(payload["successor"])
        _require(successor.index == index and successor.previous_epoch_id == self.active_id,
                 "successor descriptor does not continue the active epoch")
        identifier = epoch_id(self.session_id, self.root, successor)
        _require(payload["successor_epoch_id"] == identifier, "successor epoch identity differs")
        q, active = successor.qualification, self.active.qualification
        _require(all(getattr(q, name) == self.policy[name] for name in ASSUMPTIONS), "successor assumptions differ from policy")
        _require(q.sample.request_started_monotonic_ns > active.sample.response_received_monotonic_ns,
                 "successor sample is not strictly after the active sample")
        self._campaign(payload["campaign"], successor)
        self._prefix(payload["prefix"], record, previous_record, previous_payload, prefix_digest)
        view = EpochQualification(self.local, successor, identifier)
        ready, deadline = self._boundary(payload["boundary"], view)
        self._carry(payload["carry"])
        envelope = payload["envelope"]
        _require(type(envelope) is dict and set(envelope) == ENVELOPE_KEYS
                 and envelope["policy_sha256"] == policy_sha256(self.policy)
                 and envelope["stop_reserve_ms"] == self.policy["stop_reserve_ms"]
                 and type(envelope["segment_forecast"]) is dict and envelope["segment_forecast"].get("sufficient") is True,
                 "transition envelope differs from the policy or has no sufficient forecast")
        self.chain = chain_step(self.chain, payload)
        self.active, self.active_id, self.view = successor, identifier, view
        _require(len(self.catalog) < self.policy["max_epochs"], "epoch catalog limit exceeded")
        self.catalog[identifier] = successor
        self.timeline.append((index, identifier, ready, None))
        self.pending_barrier = dict(sequence=record.sequence, transition_id=record.record_id, ready=ready, deadline=deadline)
        self.transitions += 1

    def _campaign(self, campaign, successor):
        _require(type(campaign) is dict and set(campaign) == CAMPAIGN_KEYS and type(campaign["rows"]) is list
                 and 1 <= len(campaign["rows"]) <= self.policy["max_campaign_rows"], "invalid candidate campaign")
        _require(successor.campaign_sha256 == campaign_sha256(campaign), "campaign differs from the successor binding")
        anchor = _observation(campaign["anchor"], "selection anchor")
        q = successor.qualification
        _require(q.anchor == anchor, "successor anchor differs from its campaign selection anchor")
        rows = [dict(row) for row in campaign["rows"]]
        selected, index = select_clock(rows, anchor, expires_monotonic_ns=q.expires_monotonic_ns,
            quantization_ms=q.quantization_ms, server_event_skew_ms=q.server_event_skew_ms, drift_ppm=q.drift_ppm,
            wall_monotonic_tolerance_ns=q.wall_monotonic_tolerance_ns, qualification_ref=q.qualification_ref)
        _require(campaign["selected_index"] == index and replace(selected, local_drift_ppm=q.local_drift_ppm) == q,
                 "successor is not the deterministic selection of its campaign")

    def _prefix(self, prefix, record, previous_record, previous_payload, prefix_digest):
        _require(type(prefix) is dict and set(prefix) == PREFIX_KEYS, "invalid transition prefix schema")
        _require(previous_record.event_type == "RECOVERY_STATE_CHECKPOINT" and previous_record.sequence == record.sequence - 1,
                 "a transition must immediately follow an execution checkpoint")
        _require(prefix["last_sequence"] == prefix["last_checkpoint_sequence"] == previous_record.sequence
                 and prefix["last_record_id"] == prefix["last_checkpoint_id"] == previous_record.record_id
                 and prefix["last_record_sha256"] == hashlib.sha256(previous_record.payload_json.encode("utf-8")).hexdigest()
                 and prefix["covered_prefix_sha256"] == prefix_digest
                 and prefix["owners_sha256"] == previous_payload["state"]["owners_sha256"]
                 and prefix["last_completed_cycle_id"] == previous_payload["last_completed_cycle_id"],
                 "transition does not cover the verified execution prefix")

    def _boundary(self, boundary, successor_view):
        _require(type(boundary) is dict and set(boundary) == BOUNDARY_KEYS, "invalid transition boundary schema")
        ready = _observation(boundary["ready"], "barrier ready")
        deadline = _int(boundary["commit_deadline_monotonic_ns"], "commit deadline")
        _int(boundary["paper_frontier_ms"], "Paper frontier")
        active = self.view
        _require(ready.monotonic_before_ns >= self.last_feedback.monotonic_after_ns
                 and not self.local.local_anomalies(self.local.anchor, ready)
                 and not self.local.local_anomalies(self.last_feedback, ready), "barrier is not after the last cycle")
        _require(ready.monotonic_after_ns <= deadline <= min(active.expires_monotonic_ns, successor_view.expires_monotonic_ns),
                 "commit deadline outside both epochs")
        _require(successor_view.expires_monotonic_ns - deadline >= self.policy["stop_reserve_ms"] * NS_PER_MS,
                 "successor cannot hold the stop reserve after the commit deadline")
        successor_view.exchange_interval(ready.monotonic_before_ns)  # the successor already covers the barrier
        overlap = boundary["overlap"]
        _require(type(overlap) is dict and set(overlap) == {"observation", "previous_interval_ms", "successor_interval_ms",
                                                             "previous_local_ms", "successor_local_ms"}, "invalid overlap")
        at = _observation(overlap["observation"], "overlap")
        _require(self.last_feedback.monotonic_after_ns <= at.monotonic_before_ns and at.monotonic_after_ns
                 <= ready.monotonic_before_ns, "overlap observation outside the boundary")
        previous_interval = list(active.exchange_interval(at.monotonic_after_ns))
        successor_interval = list(successor_view.exchange_interval(at.monotonic_after_ns))
        _require(overlap["previous_interval_ms"] == previous_interval and overlap["successor_interval_ms"] == successor_interval
                 and max(previous_interval[0], successor_interval[0]) <= min(previous_interval[1], successor_interval[1]),
                 "epoch intervals are disjoint or misreported")
        own = successor_view.epoch.qualification
        # Local continuity, exactly: the candidate's own anchor must satisfy the session-local model
        # against A0 (jitter + declared drift over the elapsed time). Its projection stays informational.
        _require(not self.local.local_anomalies(self.local.anchor, own.anchor)
                 and overlap["previous_local_ms"] == self.local.local_ms(at) and overlap["successor_local_ms"] == own.local_ms(at),
                 "successor local projection is incompatible with the session-local model")
        closure = boundary["closure"]
        _require(type(closure) is dict and set(closure) == {"before", "after", "server_time_ms", "previous_interval_ms",
                                                             "successor_interval_ms"}, "invalid closure")
        before, after = _observation(closure["before"], "closure"), _observation(closure["after"], "closure")
        server = _int(closure["server_time_ms"], "closure server time", 1)
        _require(self.last_feedback.monotonic_after_ns <= before.monotonic_before_ns
                 and before.monotonic_after_ns <= after.monotonic_before_ns
                 and after.monotonic_after_ns <= ready.monotonic_before_ns, "closure outside the boundary")
        for name, view in (("previous_interval_ms", active), ("successor_interval_ms", successor_view)):
            interval = [view.exchange_interval(before.monotonic_before_ns)[0], view.exchange_interval(after.monotonic_after_ns)[1]]
            _require(closure[name] == interval and interval[0] <= server <= interval[1],
                     "independent closure outside an epoch interval")
        health, risk = boundary["health"], boundary["risk"]
        _require(type(health) is dict and set(health) == {"stream", "reconciliation", "clock"}
                 and all(type(v) is list and len(v) == 2 for v in health.values()), "invalid barrier Health")
        _require(type(risk) is dict and set(risk) == {"action", "reasons", "latch_before", "latch_after"}
                 and risk["latch_before"] == risk["latch_after"] == "NORMAL", "barrier Risk latch is not NORMAL")
        states = {name: value[0] for name, value in health.items()}
        ordinary = all(state == "OK" for state in states.values()) and risk["action"] == "ALLOW"
        g3 = (states["stream"] == states["clock"] == "OK" and health["reconciliation"] == ["UNAVAILABLE", G3_CAUSE]
              and risk["action"] == "VETO_NEW_ORDERS" and not {"CANCEL_PENDING_TIMEOUT", "CANCEL_PENDING_AGE_UNAVAILABLE"}
              & set(risk["reasons"]))
        _require(ordinary or g3, "barrier Health/Risk does not admit a transition")
        return ready, deadline

    def _carry(self, carry):
        _require(type(carry) is dict and set(carry) == CARRY_KEYS
                 and all(type(carry[name]) is list for name in ("orders", "paper_events", "public_events")),
                 "invalid carry manifest")
        _require(len(carry["orders"]) <= self.policy["max_manifest_orders"]
                 and len(carry["paper_events"]) + len(carry["public_events"]) <= self.policy["max_manifest_events"],
                 "carry manifest exceeds its declared capacity")
        _require(carry["digest"] == manifest_digest(carry["orders"], carry["paper_events"], carry["public_events"]),
                 "carry manifest digest differs")

    # -- bindings (D-MEC-5) --------------------------------------------------------------------------
    def epoch_at(self, observation):
        """The epoch whose installation window contains this observation; ambiguous inside a barrier window."""
        _require(type(observation) is ReceiveClock, "original observation required")
        chosen = None
        for position, (index, identifier, ready, complete) in enumerate(self.timeline):
            if ready is not None:
                window_end = complete.monotonic_after_ns if complete is not None else None
                if observation.monotonic_after_ns >= ready.monotonic_before_ns and (
                        window_end is None or observation.monotonic_before_ns <= window_end):
                    raise EpochJournalError("observation inside a barrier window: epoch attribution is ambiguous")
                if complete is None or observation.monotonic_before_ns < complete.monotonic_after_ns:
                    break
            chosen = (index, identifier)
        _require(chosen is not None, "observation precedes every installed epoch")
        return chosen

    def state(self):
        return dict(active_index=self.active.index, active_epoch_id=self.active_id, clock_chain=self.chain,
                    transitions=self.transitions, cycles=self.cycles,
                    pending_barrier=None if self.pending_barrier is None else dict(
                        sequence=self.pending_barrier["sequence"], transition_id=self.pending_barrier["transition_id"]))
