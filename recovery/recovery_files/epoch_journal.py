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
from collections import OrderedDict, deque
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
          "cadence_ms", "drain_cycles")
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
BOUNDARY_KEYS = frozenset({"ready", "commit_deadline_monotonic_ns", "paper_frontier_ms", "overlap", "closure", "health", "risk", "previous_completion", "reconciled_at"})
CARRY_KEYS = frozenset({"orders", "paper_events", "public_events", "digest"})
ENVELOPE_KEYS = frozenset({"policy_sha256", "stop_reserve_ms", "segment_forecast"})
CAMPAIGN_KEYS = frozenset({"rows", "anchor", "selected_index"})
NS_PER_MS = 1_000_000
G3_CAUSE = "RECONCILIATION_CANCEL_PENDING"
EPOCH_CACHE_LIMIT = 8  # independent of the number of historical epochs
WINDOW_CACHE_LIMIT = 64  # verified historical installation windows (binary-search path), also history-independent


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
    _require(type(policy) is dict and set(policy) == set(ASSUMPTIONS) | set(LIMITS) | {"timing"}, "invalid Clock policy schema")
    for name in ASSUMPTIONS:
        _int(policy[name], name)
    for name in LIMITS:
        _int(policy[name], name, 1)
    timing=policy['timing']
    _require(type(timing) is dict and set(timing)=={'publication_delay_ms','routing_budget_ms','feedback_budget_ms','max_step_ms','latency'},
             "invalid rooted Clock timing")
    from paper_execution.paper_files.oms_paper_adapter import PaperLatencyConfig
    PaperLatencyConfig(**timing['latency']).__post_init__()
    for name in ('publication_delay_ms','routing_budget_ms','feedback_budget_ms','max_step_ms'):
        _int(timing[name],name,1)
    _require(timing['routing_budget_ms']<=timing['feedback_budget_ms']<policy['cadence_ms']
             and timing['max_step_ms']>=policy['cadence_ms'], "invalid rooted Clock timing geometry")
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

    def __init__(self, session_id, configuration, *, epoch_record_lookup=None, command_lookup=None):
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
        self._initial_epoch, self._initial_id = epoch0, self.active_id
        self._epoch_record_lookup = epoch_record_lookup
        self._command_lookup = command_lookup
        self.risk_config = configuration.get('risk_config')
        self.last_frontier = None
        self.catalog = OrderedDict(((self.active_id, epoch0),))
        self._windows = OrderedDict()
        self.timeline = deque([(0, self.active_id, None, None)], maxlen=EPOCH_CACHE_LIMIT)
        self.pending_barrier = None
        self.last_feedback = self.last_decision = self.last_feedback_deadline = None
        self.cycles = self.transitions = 0

    # -- cycles --------------------------------------------------------------------------------------
    def on_start(self, payload):
        _require(set(payload) >= START_V3_EXTRA, "START v3 lacks its epoch binding")
        _require(type(payload["epoch_index"]) is int and payload["epoch_index"] == self.active.index and payload["epoch_id"] == self.active_id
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
        _require(payload["feedback_deadline_monotonic_ns"] <= self.local.anchor.monotonic_before_ns
                 + self.policy["max_session_duration_ms"] * NS_PER_MS, "cycle deadline exceeds session duration")
        timing=self.policy['timing']
        _require(payload['publication_delay_ms']==timing['publication_delay_ms']
                 and payload['routing_budget_ms']==timing['routing_budget_ms']
                 and payload['feedback_deadline_monotonic_ns']==decision.monotonic_before_ns+timing['feedback_budget_ms']*NS_PER_MS,
                 "START differs from rooted Clock timing")
        _require(payload['target_exchange_ms']==min(lower-timing['publication_delay_ms'],
                 payload['previous_frontier_ms']+timing['max_step_ms']), "START target differs from native Clock geometry")
        upper=view.exchange_interval(decision.monotonic_before_ns+timing['routing_budget_ms']*NS_PER_MS)[1]
        _require(payload['compensation_ms']==max(0,upper-payload['previous_frontier_ms']),
                 "START compensation differs from native Clock geometry")
        self.last_frontier = payload['target_exchange_ms']
        self.last_decision = decision

    def on_feedback(self, start, payload):
        _require(set(payload) == FEEDBACK_V3_KEYS, "invalid FEEDBACK v3 schema")
        _require(payload["epoch_index"] == start["epoch_index"] and payload["epoch_id"] == start["epoch_id"],
                 "FEEDBACK epoch differs from its START")
        observed = _observation(payload["clock"]["feedback"], "feedback")
        _require(self.view.local_ms(observed) == payload["feedback_processed_at_ms"], "feedback local time is not A0 time")
        self.view.exchange_interval(observed.monotonic_after_ns)
        self.last_feedback = observed
        self.last_feedback_deadline = start["feedback_deadline_monotonic_ns"]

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
        _require(record.record_id == f"{self.session_id}:epoch:{index}", "noncanonical transition record identity")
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
        self._carry(payload["carry"], ready)
        envelope = payload["envelope"]
        _require(type(envelope) is dict and set(envelope) == ENVELOPE_KEYS
                 and envelope["policy_sha256"] == policy_sha256(self.policy)
                 and envelope["stop_reserve_ms"] == self.policy["stop_reserve_ms"]
                 and type(envelope["segment_forecast"]) is dict and envelope["segment_forecast"].get("sufficient") is True,
                 "transition envelope differs from the policy or has no sufficient forecast")
        from recovery.recovery_files.epoch_forecast import replay_forecast
        _require(payload['boundary']['paper_frontier_ms']==self.last_frontier, "barrier frontier differs from last cycle")
        _require(callable(self._command_lookup), "original command lookup required for Clock forecast")
        forecast=replay_forecast(self, view, ready, self.last_frontier, payload['carry']['orders'],
                                 self._command_lookup, record.sequence)
        _require(envelope['segment_forecast']==forecast and forecast['sufficient'],
                 "transition forecast differs from independent native timing replay")
        self.chain = chain_step(self.chain, payload)
        self.active, self.active_id, self.view = successor, identifier, view
        self._cache_epoch(identifier, successor)
        self.timeline.append((index, identifier, ready, None))
        self.pending_barrier = dict(sequence=record.sequence, transition_id=record.record_id, ready=ready, deadline=deadline)
        self.transitions += 1

    def _campaign(self, campaign, successor):
        _require(type(campaign) is dict and set(campaign) in (CAMPAIGN_KEYS, CAMPAIGN_KEYS | {"warmup", "procedure"})
                 and type(campaign["rows"]) is list
                 and 1 <= len(campaign["rows"]) <= self.policy["max_campaign_rows"], "invalid candidate campaign")
        _require(successor.campaign_sha256 == campaign_sha256(campaign), "campaign differs from the successor binding")
        anchor = _observation(campaign["anchor"], "selection anchor")
        q = successor.qualification
        _require(q.anchor == anchor, "successor anchor differs from its campaign selection anchor")
        if "procedure" in campaign:
            self._qualified_campaign_evidence(campaign, successor, anchor)
        rows = [dict(row) for row in campaign["rows"]]
        selected, index = select_clock(rows, anchor, expires_monotonic_ns=q.expires_monotonic_ns,
            quantization_ms=q.quantization_ms, server_event_skew_ms=q.server_event_skew_ms, drift_ppm=q.drift_ppm,
            wall_monotonic_tolerance_ns=q.wall_monotonic_tolerance_ns, qualification_ref=q.qualification_ref)
        _require(campaign["selected_index"] == index and replace(selected, local_drift_ppm=q.local_drift_ppm) == q,
                 "successor is not the deterministic selection of its campaign")

    def _qualified_campaign_evidence(self, campaign, successor, anchor):
        """Full B5 procedure, independently checked (small B1/B3 arithmetic fixtures remain explicit minimal inputs)."""
        from dataclasses import asdict
        from replay.replay_files.raw_market_models import ClockSample
        procedure = campaign["procedure"]
        _require(type(procedure) is dict and set(procedure) == {"samples", "request_timeout_ms", "campaign_budget_ms",
                 "started", "epoch_lifetime_ms", "expires_monotonic_ns"}, "invalid campaign procedure")
        samples = _int(procedure["samples"], "campaign samples", 20)
        _require(samples <= 50 and len(campaign["rows"]) == samples
                 and samples + 1 <= self.policy["max_campaign_rows"], "campaign fixed attempt count differs")
        _require(0 < _int(procedure["request_timeout_ms"], "request timeout") <= 15000
                 and 0 < _int(procedure["campaign_budget_ms"], "campaign duration") <= 60000,
                 "invalid campaign request/procedure bounds")
        started = _observation(procedure["started"], "campaign start")
        _require(anchor.monotonic_after_ns - started.monotonic_before_ns
                 <= procedure["campaign_budget_ms"] * NS_PER_MS, "campaign exceeded its declared time")
        expiry = min(anchor.monotonic_after_ns + _int(procedure["epoch_lifetime_ms"], "epoch lifetime", 1) * NS_PER_MS,
                     self.local.horizon_monotonic_ns)
        _require(expiry == procedure["expires_monotonic_ns"] == successor.expires_monotonic_ns,
                 "candidate expiry differs from the declared selection-anchor formula")
        previous = started
        entries = [campaign["warmup"], *campaign["rows"]]
        for index, row in enumerate(entries, -1):
            _require(type(row) is dict and type(row.get("index")) is int and row["index"] == index,
                     "campaign has missing/repeated/reordered attempts")
            _require(row.get("purpose") == ("WARM_KEEP_ALIVE" if index == -1 else "CAMPAIGN"),
                     "campaign attempt purpose differs")
            before, after = _observation(row["before"], "probe before"), _observation(row["after"], "probe after")
            _require(previous.monotonic_after_ns <= before.monotonic_before_ns
                     and before.monotonic_after_ns <= after.monotonic_before_ns
                     and after.monotonic_after_ns <= anchor.monotonic_before_ns
                     and not self.local.local_anomalies(previous, before)
                     and not self.local.local_anomalies(before, after), "campaign original observations disagree")
            _require(row.get("status") in ("VALID", "REJECTED") and (index != -1 or row["status"] == "VALID"),
                     "campaign warmup or status invalid")
            if row["status"] == "VALID":
                sample = ClockSample(**row["sample"])
                _int(sample.server_timestamp_ms, "probe server time", 1)
                original = ClockSample(before.wall_ms, before.monotonic_before_ns, sample.server_timestamp_ms,
                                       after.wall_ms, after.monotonic_after_ns)
                _require(sample == original and row["sample"] == asdict(original),
                         "probe sample differs from its original observations")
            else:
                _require(type(row.get("reason")) is str and bool(row["reason"]) and "sample" not in row,
                         "rejected probe missing its original rejection")
            previous = after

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
        previous_complete = _observation(boundary["previous_completion"], "previous cycle completion")
        reconciled = _observation(boundary["reconciled_at"], "barrier reconciliation availability")
        _require(self.last_feedback.monotonic_after_ns <= previous_complete.monotonic_before_ns
                 and previous_complete.monotonic_after_ns <= self.last_feedback_deadline
                 and previous_complete.monotonic_after_ns <= reconciled.monotonic_before_ns
                 and reconciled.monotonic_after_ns <= ready.monotonic_before_ns
                 and not self.local.local_anomalies(self.last_feedback, previous_complete)
                 and not self.local.local_anomalies(reconciled, ready), "previous completion or reconciliation is invalid")
        active.exchange_interval(previous_complete.monotonic_after_ns)
        _require(active.expires_monotonic_ns - deadline >= self.policy["stop_reserve_ms"] * NS_PER_MS,
                 "active epoch cannot hold the stop reserve through the barrier")
        _require(deadline <= self.last_decision.monotonic_before_ns + self.policy["cadence_ms"] * NS_PER_MS,
                 "barrier exceeds the next absolute cycle slot")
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
        ordinary = all(state == "OK" for state in states.values()) and risk["action"] in ("ALLOW", "DEGRADE")
        g3 = (states["stream"] == states["clock"] == "OK" and health["reconciliation"] == ["UNAVAILABLE", G3_CAUSE]
              and risk["action"] == "VETO_NEW_ORDERS" and not {"CANCEL_PENDING_TIMEOUT", "CANCEL_PENDING_AGE_UNAVAILABLE"}
              & set(risk["reasons"]))
        _require(ordinary or g3, "barrier Health/Risk does not admit a transition")
        return ready, deadline

    def _carry(self, carry, ready):
        _require(type(carry) is dict and set(carry) == CARRY_KEYS
                 and all(type(carry[name]) is list for name in ("orders", "paper_events", "public_events")),
                 "invalid carry manifest")
        _require(len(carry["orders"]) <= self.policy["max_manifest_orders"]
                 and len(carry["paper_events"]) + len(carry["public_events"]) <= self.policy["max_manifest_events"],
                 "carry manifest exceeds its declared capacity")
        _require(carry["digest"] == manifest_digest(carry["orders"], carry["paper_events"], carry["public_events"]),
                 "carry manifest digest differs")
        for event in carry["public_events"]:
            _require(type(event) is dict and set(event) == {"exchange_timestamp_ms", "kind", "symbol", "received",
                "available", "receipt_epoch", "availability_epoch", "receipt_upper_ms", "input_sha256", "provenance"},
                "invalid public event certificate")
            received = _observation(event["received"], "event receipt")
            available = _observation(event["available"], "event availability")
            _require(available.monotonic_after_ns <= ready.monotonic_before_ns
                     and not self.local.local_anomalies(received, available)
                     and not self.local.local_anomalies(self.local.anchor, received),
                     "public event certificate has future or incoherent observations")
            for field, original in (("receipt_epoch", received), ("availability_epoch", available)):
                binding = event[field]
                _require(type(binding) is list and len(binding) == 2 and type(binding[0]) is int
                         and is_digest(binding[1]) and binding == list(self.epoch_at(original)),
                         "public event certificate epoch binding differs from its original observation")
                self.descriptor(binding[0], binding[1]).exchange_interval(original.monotonic_after_ns)
            upper = self.descriptor(*event["receipt_epoch"]).exchange_interval(received.monotonic_after_ns)[1]
            _require(type(event["exchange_timestamp_ms"]) is int and 0 <= event["exchange_timestamp_ms"] <= upper
                     and type(event["receipt_upper_ms"]) is int and event["receipt_upper_ms"] == upper
                     and is_digest(event["input_sha256"]), "public event certificate receipt upper or input binding differs")

    # -- bindings (D-MEC-5) --------------------------------------------------------------------------
    def _cache_epoch(self, identifier, epoch):
        self.catalog[identifier] = epoch
        self.catalog.move_to_end(identifier)
        while len(self.catalog) > EPOCH_CACHE_LIMIT:
            key = next(iter(self.catalog))
            if key == self.active_id:
                self.catalog.move_to_end(key)
            else:
                del self.catalog[key]

    def _historical_window(self, index):
        for window in self.timeline:
            if window[0] == index:
                return window
        if index == 0:
            return 0, self._initial_id, None, None
        return self._load_window(index)

    def _load_window(self, index):
        """A historical epoch's window and descriptor from its verified journal records (cached)."""
        cached = self._windows.get(index)
        if cached is not None:
            window, epoch = cached
            self._windows.move_to_end(index)
            self._cache_epoch(window[1], epoch)
            return window
        _require(callable(self._epoch_record_lookup) and 0 < index < self.active.index,
                 "historical epoch requires its verified journal lookup")
        record, first = self._epoch_record_lookup(index)
        import json
        payload, start = json.loads(record.payload_json), json.loads(first.payload_json)
        _require(record.event_type == TRANSITION and record.session_id == self.session_id
                 and record.record_id == f"{self.session_id}:epoch:{index}" and payload["index"] == index
                 and payload["clock_root"] == self.root and first.sequence == record.sequence + 1
                 and first.event_type == "RECOVERY_CYCLE_STARTED" and first.session_id == self.session_id,
                 "historical epoch record binding differs")
        epoch = ExchangeEpoch.from_descriptor(payload["successor"])
        identifier = epoch_id(self.session_id, self.root, epoch)
        _require(epoch.index == index and identifier == payload["successor_epoch_id"]
                 and start["epoch_index"] == index and start["epoch_id"] == identifier,
                 "historical epoch descriptor identity differs")
        proof = start["barrier"]
        _require(type(proof) is dict and proof.get("sequence") == record.sequence
                 and proof.get("transition_id") == record.record_id, "historical epoch lacks its completion proof")
        ready = _observation(payload["boundary"]["ready"], "historical barrier ready")
        complete = _observation(proof["complete"], "historical barrier completion")
        decision = _observation(start["decision_clock"], "historical first decision")
        _require(ready.monotonic_after_ns <= complete.monotonic_before_ns
                 <= complete.monotonic_after_ns <= payload["boundary"]["commit_deadline_monotonic_ns"]
                 and complete.monotonic_after_ns <= decision.monotonic_before_ns
                 and not self.local.local_anomalies(ready, complete), "historical completion is invalid")
        self._cache_epoch(identifier, epoch)
        window = (index, identifier, ready, complete)
        self._windows[index] = (window, epoch)
        while len(self._windows) > WINDOW_CACHE_LIMIT:
            self._windows.popitem(last=False)
        return window

    def descriptor(self, index, identifier):
        epoch = self.catalog.get(identifier)
        if epoch is not None:
            # Catalog keys are only ever the identity computed from that very epoch (transition, verified
            # historical load, epoch 0): re-hashing a hit adds nothing; the index must still match.
            _require(type(index) is int and epoch.index == index, "epoch descriptor binding differs")
            return epoch
        if epoch is None:
            if index == 0 and identifier == self._initial_id:
                epoch = self._initial_epoch
            else:
                # The timeline (last installations) and the LRU descriptor cache are bounded
                # independently: a window still in the timeline may have lost its descriptor,
                # so a cache miss always reloads it from the verified journal.
                window = self._load_window(index)
                _require(window[1] == identifier, "historical epoch identity differs")
                epoch = self.catalog.get(identifier)
            _require(epoch is not None, "historical epoch descriptor is absent")
            self._cache_epoch(identifier, epoch)
        _require(type(index) is int and epoch.index == index
                 and epoch_id(self.session_id, self.root, epoch) == identifier, "epoch descriptor binding differs")
        return epoch

    def epoch_at(self, observation, *, pending_complete=None):
        """Find the original authority without retaining/scanning every historical epoch.

        Ordinary observations after the active barrier take O(1). Cold historical
        observations use binary search over deterministic record IDs in the verified
        journal prefix, never a new index or an unbounded in-memory timeline.
        """
        _require(type(observation) is ReceiveClock, "original observation required")
        if pending_complete is not None:
            _require(self.pending_barrier is not None, "a completion proof without a pending barrier")
            pending_complete = _observation(pending_complete, "barrier completion")
        active = self.timeline[-1]
        complete = active[3] or pending_complete
        if active[2] is None:
            return active[:2]
        if complete is not None and observation.monotonic_before_ns > complete.monotonic_after_ns:
            return active[:2]
        lo, hi, found = 1, self.active.index, 0
        while lo <= hi:
            middle = (lo + hi) // 2
            window = self._historical_window(middle)
            if observation.monotonic_after_ns >= window[2].monotonic_before_ns:
                found, lo = middle, middle + 1
            else:
                hi = middle - 1
        if found == 0:
            return 0, self._initial_id
        index, identifier, ready, observed = self._historical_window(found)
        if found == self.active.index and observed is None:
            observed = pending_complete
        _require(observed is not None and observation.monotonic_before_ns > observed.monotonic_after_ns,
                 "observation inside a barrier window: epoch attribution is ambiguous")
        return index, identifier

    def state(self):
        return dict(active_index=self.active.index, active_epoch_id=self.active_id, clock_chain=self.chain,
                    transitions=self.transitions, cycles=self.cycles,
                    pending_barrier=None if self.pending_barrier is None else dict(
                        sequence=self.pending_barrier["sequence"], transition_id=self.pending_barrier["transition_id"]))
