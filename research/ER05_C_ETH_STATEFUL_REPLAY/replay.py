"""ER05-C: first stateful technical replay of Stark on the D1.4B-6 native ETH/USDT capture.

Composition and observation only. Inputs come from the existing verified reader captured_events();
admission, frontier and route compensation from the existing CycleClock; every decision, order,
cancel, fill and balance from run_paper_closed_loop_step (QuoteEngine -> Risk -> OMS -> PaperExchange
-> feedback -> Accounting). No production module is modified, no network is used, no fill is created
here and no input is corrected. Any failure stops the replay with its cause; the partial trace is kept.

Run from the trading_bot root:
    python -B -s -m research.ER05_C_ETH_STATEFUL_REPLAY.replay --output <new directory>
"""
import argparse
import bisect
from dataclasses import fields, is_dataclass
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from fractions import Fraction
import hashlib
import json
from pathlib import Path

from accounting.accounting_files.accounting_models import AccountingState, FeeSchedule
from integration.integration_files.capital_cycle_snapshot import build_capital_cycle_snapshot
from integration.integration_files.causal_clock import ClockQualification, CycleClock
from integration.integration_files.paper_closed_loop import (
    run_historical_unguarded_paper_closed_loop_step, run_paper_closed_loop_step,
)
from integration.integration_files.risk_session_state import start_risk_session
from market_data.market_files.market_state import MarketState
from market_data.market_files.mexc_feed_evidence import ReceiveClock
from oms.oms_files.audit_trail import AuditTrail
from oms.oms_files.command_preparer import ClientOrderIdGenerator
from oms.oms_files.order_normalizer import ExecutionConstraints
from oms.oms_files.order_store import OrderStore
from paper_execution.paper_files.clock import SimulatedClock
from paper_execution.paper_files.event_queue import EventQueue
from paper_execution.paper_files.oms_paper_adapter import LocalTimeGuard, PaperLatencyConfig, create_paper_exchange
from paper_execution.paper_files.paper_models import (
    AggressiveTradeEvent, BookLevelUpdate, PaperEventType, TopOfBookUpdate,
)
from quote_engine.quote_files.inventory import InventoryConfig
from quote_engine.quote_files.quote_engine import InstrumentConstraints, QuoteConfig
from recovery.recovery_files.execution_evidence import captured_events
from replay.replay_files.raw_market_models import ClockSample
from risk.risk_files.risk_config import (
    InventoryMaxConfig, LimitConfig, RejectBurstConfig, RiskConfig, RuleConfig, StaleConfig,
)
from risk.risk_files.risk_models import ControlInputs, LatchPhase, RiskAction, RiskLatch, UnavailablePolicy

D = Decimal
NS = 1_000_000
SYMBOL = "ETH/USDT"
TRADING_BOT = Path(__file__).resolve().parents[2]
EVIDENCE = TRADING_BOT.parent / "stark_evidence" / "d1_4b6"
SHADOW = EVIDENCE / "public_shadow"
INPUT_FILES = ("public_shadow/frames.ndjson", "public_shadow/summary.json", "public_shadow/public_rest.ndjson",
               "public_shadow/market_metadata.json", "public_shadow/plan.json")

# Protocol ER05-C (PROTOCOL.md), frozen before execution. Values from ER05-B3 and the original capture.
PARAMS = dict(
    cadence_ms=1000, publication_delay_ms=1000, routing_budget_ms=65, feedback_budget_ms=120,
    max_step_ms=1000, expiry_margin_ms=10, drain_window_ms=10000, max_book_age_ms=1000,
    completeness_ref="D14B4_CONDITIONAL_P1000_NO_EXECUTION",
    latency=dict(place_arrival_ms=10, place_ack_ms=20, cancel_arrival_ms=30, cancel_effective_ms=60),
    quote=dict(num_levels=3, bid_k=2., ask_k=2., bid_step=2., ask_step=2., bid_target_notional=300.,
               ask_target_notional=300., bid_size_decay=1., ask_size_decay=1., min_spread_bps=0.),
    inventory=dict(target_base_ratio=.5, k_skew_strength=0., min_base_ratio=0., max_base_ratio=.9),
    fees=dict(maker_rate="0.001", taker_rate="0.002"),
    capital=dict(base="0", quote="1000"),
)


# ---------------------------------------------------------------------------
# Configuration of existing owners
# ---------------------------------------------------------------------------

def risk_config():
    veto, degrade, hard = RiskAction.VETO_NEW_ORDERS, RiskAction.DEGRADE, RiskAction.HARD_STOP
    critical, record = UnavailablePolicy.VETO_NEW_ORDERS, UnavailablePolicy.RECORD_ONLY

    def limit(value, action):
        return LimitConfig(True, critical, action, value)

    return RiskConfig(
        max_inventory=InventoryMaxConfig(True, critical, degrade, D("900"), D(".95")),
        min_inventory=limit(D("0"), degrade), max_order_notional=limit(D("200"), degrade),
        max_active_orders=limit(12, veto), capital_limit=limit(D("500"), degrade),
        reject_burst=RejectBurstConfig(True, critical, veto, 1000, 3),
        pending_new_timeout=limit(3000, veto), cancel_pending_timeout=limit(3000, veto),
        session_realized_loss=limit(D("50"), hard), session_drawdown=limit(D("100"), hard),
        manual_kill_switch=RuleConfig(True, critical, hard), invalid_book=RuleConfig(True, critical, veto),
        stale_ticker=StaleConfig(True, critical, veto, 1000, 2000), stale_depth=StaleConfig(True, critical, veto, 1000, 2000),
        stale_volatility=StaleConfig(False, critical, veto, 1000, None),
        stale_trades=StaleConfig(True, record, record, 1000, None), clock_regression=RuleConfig(True, critical, veto),
        stream_failure=RuleConfig(True, record, veto), reconciliation_mismatch=RuleConfig(True, record, hard),
        exchange_clock_anomaly=RuleConfig(True, record, veto),
        abnormal_spread=LimitConfig(False, critical, veto, None), abnormal_volatility=LimitConfig(False, critical, veto, None),
        hard_stop_unresolved_after_ms=5000,
    )


def owner_constraints(metadata):
    """Venue metadata archived with the capture (date of capture), never refreshed today."""
    precision, limits = metadata["precision"], metadata["limits"]
    instrument = InstrumentConstraints(float(precision["price"]), float(limits["cost"]["min"]))
    return instrument, ExecutionConstraints(instrument, float(precision["amount"]), float(limits["amount"]["min"]))


# ---------------------------------------------------------------------------
# Input verification
# ---------------------------------------------------------------------------

def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_inputs():
    manifest_path = EVIDENCE / "manifest.json"
    declared = (EVIDENCE / "manifest.sha256").read_text(encoding="utf-8").split()[0]
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries = {e["path"]: e["sha256"] for e in manifest["sha256_files"]}
    checks = dict(manifest_sha256=sha256(manifest_path), manifest_matches_declared=sha256(manifest_path) == declared, files={})
    for name in INPUT_FILES:
        actual = sha256(EVIDENCE / name)
        checks["files"][name] = dict(sha256=actual, manifest=entries.get(name), match=entries.get(name) == actual)
    checks["pass"] = checks["manifest_matches_declared"] and all(v["match"] for v in checks["files"].values())
    return checks


def load_frame_rows():
    """Frame-level metadata only (verified separately by captured_events on the same bytes)."""
    rows = []
    with open(SHADOW / "frames.ndjson", "rb") as f:
        for line in f:
            r = json.loads(line)
            depth = r["envelope"]["depth"]
            rows.append(dict(
                seq=r["receipt"]["sequence"], received=ReceiveClock(**r["receipt"]["clock"]),
                available=ReceiveClock(**r["available_at"]), disposition=r["disposition"], state=r["book_state"],
                nonce=r["book_nonce"], top=None if r["top"] is None else tuple(r["top"]),
                send_time_ms=r["envelope"]["send_time_ms"], channel=r["envelope"]["channel"],
                versions=None if depth is None else (depth["from_version"], depth["to_version"]),
            ))
    return rows


def verify_seed(rows, summary, rest_path):
    """Binding of the original REST seed to the native depth chain; the seed itself is not injected."""
    rest = [json.loads(l) for l in rest_path.read_text(encoding="utf-8").splitlines()]
    depth = [r for r in rest if r["path"] == "depth"]
    seed = depth[0]["response"]["lastUpdateId"] if len(depth) == 1 else None
    requested = [s.get("nonce") for s in summary.get("snapshot_requests", ())]
    depth_rows = [r for r in rows if r["versions"] is not None]
    before = [r for r in depth_rows if r["versions"][1] <= (seed or -1)]
    applied = [r for r in depth_rows if r["disposition"] == "APPLIED"]
    gaps = [(a["seq"], b["seq"]) for a, b in zip(applied, applied[1:]) if b["versions"][0] != a["versions"][1] + 1]
    first = applied[0] if applied else None
    out = dict(
        rest_depth_requests=len(depth), seed_last_update_id=seed, summary_snapshot_nonces=requested,
        seed_bids=len(depth[0]["response"]["bids"]) if depth else None, seed_asks=len(depth[0]["response"]["asks"]) if depth else None,
        depth_frames=len(depth_rows), frames_at_or_before_seed=len(before),
        dispositions_at_or_before_seed=sorted({r["disposition"] for r in before}),
        first_applied=None if first is None else dict(seq=first["seq"], from_version=first["versions"][0], to_version=first["versions"][1]),
        applied_frames=len(applied), applied_version_gaps=len(gaps),
        applied_nonce_equals_to_version=all(r["nonce"] == r["versions"][1] for r in applied),
    )
    out["pass"] = (seed is not None and requested == [seed]
                   and out["dispositions_at_or_before_seed"] in ([], ["SUPERSEDED_BY_SNAPSHOT"])
                   and first is not None and first["versions"][0] <= seed + 1 <= first["versions"][1]
                   and not gaps and out["applied_nonce_equals_to_version"])
    return out


def original_qualification(summary, name="local_discipline_declaration"):
    """The session's operational qualification (Addendum 1): the discipline declaration installed by
    run_mexc_supervised_shadow. clock_selection.qualification is the raw selection, kept for reference."""
    diagnostics = summary["supervised_diagnostics"]
    q = dict(diagnostics[name] if name == "local_discipline_declaration" else diagnostics["clock_selection"]["qualification"])
    q["sample"], q["anchor"] = ClockSample(**q["sample"]), ReceiveClock(**q["anchor"])
    return ClockQualification(**q)


# ---------------------------------------------------------------------------
# Causal snapshots
# ---------------------------------------------------------------------------

class WallOffsets:
    """Real wall-monotonic relation of the latest original Clock observation at or before an instant."""

    def __init__(self, q, rows):
        points = [(q.anchor.monotonic_after_ns, q.anchor.wall_ns - q.anchor.monotonic_before_ns)]
        for r in rows:
            for c in (r["received"], r["available"]):
                points.append((c.monotonic_after_ns, c.wall_ns - c.monotonic_before_ns))
        points.sort()
        self.times, self.values = [p[0] for p in points], [p[1] for p in points]

    def at(self, monotonic_ns):
        return self.values[max(0, bisect.bisect_right(self.times, monotonic_ns) - 1)]


def virtual_clock(offsets, monotonic_ns):
    """The replayed decision instant on the capture's monotonic timeline (Addendum 1): wall follows the
    latest real wall/monotonic observation, never a synthetic anchor projection."""
    return ReceiveClock(monotonic_ns + offsets.at(monotonic_ns), monotonic_ns, monotonic_ns)


def latest_available(items, decision_ns, key):
    """Last element in receipt order whose availability precedes the decision cutoff."""
    best = None
    for item in items:
        if key(item) <= decision_ns:
            best = item
        else:
            break
    return best


def market_state_at(q, offsets, decision_ns, top_rows, trades):
    """MarketState from observations available at D only. Depth/volume/volatility are not reconstructed
    (no second book reducer); they are None and unused by this policy configuration."""
    frame = latest_available(top_rows, decision_ns, lambda r: r["available"].monotonic_after_ns)
    if frame is None:
        return None, None
    trade = latest_available(trades, decision_ns, lambda t: t.available.monotonic_after_ns)
    received = q.local_ms(frame["received"])
    bid, ask, bid_qty, ask_qty = frame["top"]
    market = MarketState(
        symbol=SYMBOL, local_timestamp_ms=q.local_ms(virtual_clock(offsets, decision_ns)),
        ticker_timestamp_ms=frame["send_time_ms"], ticker_received_ms=received,
        depth_timestamp_ms=frame["send_time_ms"], depth_received_ms=received,
        trade_timestamp_ms=None if trade is None else trade.event.exchange_timestamp_ms,
        trade_received_ms=None if trade is None else q.local_ms(trade.received),
        best_bid=bid, best_ask=ask, bid_quantity=bid_qty, ask_quantity=ask_qty,
        bid_depth=None, ask_depth=None, buy_volume_5s=None, sell_volume_5s=None,
        volatility_bps=None, volatility_updated_ms=None,
    )
    return market, frame


# ---------------------------------------------------------------------------
# Observation helpers (read-only)
# ---------------------------------------------------------------------------

def num(value):
    return None if value is None else str(value) if isinstance(value, Decimal) else repr(value) if isinstance(value, float) else value


def encode(value):
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (Decimal, float)):
        return num(value)
    if is_dataclass(value):
        return {f.name: encode(getattr(value, f.name)) for f in fields(value)}
    if isinstance(value, dict):
        return {str(k): encode(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [encode(v) for v in value]
    if isinstance(value, (set, frozenset)):
        return sorted(encode(v) for v in value)
    return value


def schedule(paper, event, now):
    kind, field = ((PaperEventType.MARKET_TRADE, "trade") if isinstance(event, AggressiveTradeEvent)
                   else (PaperEventType.BOOK_UPDATE, "book_update") if isinstance(event, BookLevelUpdate)
                   else (PaperEventType.TOP_OF_BOOK_UPDATE, "top_of_book"))
    paper.event_queue.schedule(event.exchange_timestamp_ms, kind, None, now, **{field: event})


def capital_check(accounting, store, fees):
    """Independent reservation sums against the native capital snapshot; never a second ledger."""
    active = store.active_orders(SYMBOL)
    reserved_quote = sum((D(str(o.remaining_quantity)) * D(str(o.price)) * (1 + fees.maker_rate)
                          for o in active if o.side == "BID"), D(0))
    reserved_base = sum((D(str(o.remaining_quantity)) for o in active if o.side == "ASK"), D(0))
    snapshot = build_capital_cycle_snapshot(accounting, store, fees)
    budget = snapshot.pre_trade_capital_budget
    ok = (accounting.quote_quantity >= 0 and accounting.base_quantity >= 0
          and reserved_quote <= accounting.quote_quantity and reserved_base <= accounting.base_quantity
          and budget.quote_quantity >= 0 and budget.base_quantity >= 0
          and budget.quote_quantity == accounting.quote_quantity - reserved_quote
          and budget.base_quantity == accounting.base_quantity - reserved_base)
    return ok, dict(reserved_quote_indep=str(reserved_quote), reserved_base_indep=str(reserved_base),
                    available_quote=str(budget.quote_quantity), available_base=str(budget.base_quantity))


def fill_oracle(fills, fees):
    """Fraction re-computation of cash, base and fees from the applied fills (read-only check)."""
    base, quote, fee_total = Fraction(D(PARAMS["capital"]["base"])), Fraction(D(PARAMS["capital"]["quote"])), Fraction(0)
    cost, realized = Fraction(0), Fraction(0)
    rate = Fraction(fees.maker_rate)
    for f in fills:
        q, p = Fraction(D(f["quantity"])), Fraction(D(f["price"]))
        fee = q * p * rate
        fee_total += fee
        if f["side"] == "BID":
            base += q; quote -= q * p + fee; cost += q * p + fee
        else:
            avg = cost / base
            realized += q * p - fee - q * avg
            cost -= q * avg; base -= q; quote += q * p - fee
    return dict(base=base, quote=quote, fees=fee_total, realized=realized)


# ---------------------------------------------------------------------------
# Replay
# ---------------------------------------------------------------------------

def run(latency=None, fees=None, *, projected_inventory_guard=False, place_arrival_policy=None):
    """fees: optional {'maker_rate', 'taker_rate'} override (ER05-D1); defaults reproduce ER05-C exactly.

    place_arrival_policy: optional explicit PlaceArrivalPolicy (ER05-D3). None keeps the
    PaperExchange default and the historical trace format byte for byte.
    """
    params = dict(PARAMS, latency=dict(latency or PARAMS["latency"]), fees=dict(fees or PARAMS["fees"]))
    started = datetime.now(timezone.utc).isoformat()
    summary = json.loads((SHADOW / "summary.json").read_text(encoding="utf-8"))
    metadata = json.loads((SHADOW / "market_metadata.json").read_text(encoding="utf-8"))
    inputs = verify_inputs()
    rows = load_frame_rows()
    seed = verify_seed(rows, summary, SHADOW / "public_rest.ndjson")
    captured = captured_events(path=SHADOW / "frames.ndjson")
    q = original_qualification(summary)
    offsets = WallOffsets(q, rows)
    instrument, execution = owner_constraints(metadata)
    fees = FeeSchedule(D(params["fees"]["maker_rate"]), D(params["fees"]["taker_rate"]))
    base_latency = PaperLatencyConfig(**params["latency"])
    quote_config, inventory_config = QuoteConfig(**params["quote"]), InventoryConfig(**params["inventory"])

    top_rows = [r for r in rows if r["disposition"] == "APPLIED" and r["state"] == "ACTIVE" and r["top"] is not None]
    trades = [t for t in captured.timed if isinstance(t.event, AggressiveTradeEvent)]
    availability_monotone = all(a["available"].monotonic_after_ns <= b["available"].monotonic_after_ns for a, b in zip(rows, rows[1:]))
    d0 = top_rows[0]["available"].monotonic_after_ns
    last_available = rows[-1]["available"].monotonic_after_ns
    entry_cutoff = last_available - params["drain_window_ms"] * NS
    initial_frontier = q.exchange_interval(d0)[0] - params["publication_delay_ms"]

    header = dict(started_utc=started, params=params, inputs=inputs, seed=seed,
                  captured_events=dict(count=len(captured.timed), excluded=captured.excluded,
                                       trades=len(trades), top_frames=len(top_rows), frames=len(rows),
                                       availability_monotone_in_receipt_order=availability_monotone),
                  clock=dict(qualification_ref=q.qualification_ref, expires_monotonic_ns=q.expires_monotonic_ns,
                             anchor_wall_ns=q.anchor.wall_ns, local_drift_ppm=q.local_drift_ppm,
                             wall_monotonic_tolerance_ns=q.wall_monotonic_tolerance_ns),
                  session=dict(d0_monotonic_ns=d0, d0_local_ms=q.local_ms(virtual_clock(offsets, d0)),
                               initial_frontier_ms=initial_frontier, entry_cutoff_monotonic_ns=entry_cutoff,
                               last_available_monotonic_ns=last_available),
                  constraints=dict(tick=instrument.tick_size, min_notional=instrument.minimum_order_notional,
                                   amount_step=execution.amount_step, minimum_amount=execution.minimum_amount))
    if projected_inventory_guard:
        header["projected_inventory_guard"] = True
    if place_arrival_policy is not None:
        header["place_arrival_policy"] = place_arrival_policy.value
    cycles, stop = [], None
    if not inputs["pass"] or not seed["pass"]:
        stop = dict(reason="INPUT_OR_SEED_VERIFICATION_FAILED")
        return dict(header=header, cycles=cycles, stop=stop, final=None)

    accounting = AccountingState(SYMBOL, D(params["capital"]["base"]), D(params["capital"]["quote"]), None, D(0), D(0))
    market0, _ = market_state_at(q, offsets, d0, top_rows, trades)
    session = start_risk_session(accounting, market0, risk_config(), RiskLatch(LatchPhase.NORMAL, None, (), None))
    paper = create_paper_exchange(SimulatedClock(initial_frontier), EventQueue(), {SYMBOL: execution}, "er05c",
                                  max_book_age_ms=params["max_book_age_ms"],
                                  **({} if place_arrival_policy is None else dict(place_arrival_policy=place_arrival_policy)))
    store, audit, ids, guard = OrderStore(), AuditTrail(), ClientOrderIdGenerator("er05c"), LocalTimeGuard()
    processed_fills, applied_fills = frozenset(), []

    pending, pre_session = [], 0
    for item in captured.timed:
        if item.event.exchange_timestamp_ms <= initial_frontier:
            if item.available.monotonic_after_ns <= d0:
                pre_session += 1
                continue
            stop = dict(reason="LATE_FOR_SESSION_START_FRONTIER", event=encode(item.event))
            return dict(header=header, cycles=cycles, stop=stop, final=None)
        pending.append(item)
    header["session"]["pre_session_events"] = pre_session

    last_top, crossed_ids, unmodeled_seen, sides = None, set(), 0, {}
    k = 0
    while True:
        k += 1
        decision_ns = d0 + k * params["cadence_ms"] * NS
        if decision_ns > last_available:
            break
        decision = virtual_clock(offsets, decision_ns)
        record = dict(cycle=k, decision_monotonic_ns=decision_ns, t_session_s=round((decision_ns - d0) / 1e9, 3),
                      decision_local_ms=q.local_ms(decision))
        if decision_ns + (params["feedback_budget_ms"] + params["expiry_margin_ms"]) * NS > q.expires_monotonic_ns:
            record["skipped"] = "QUALIFICATION_EXPIRING"
            cycles.append(record)
            break
        previous = paper.current_time_ms
        lower, upper = q.exchange_interval(decision_ns)
        target = min(lower - params["publication_delay_ms"], previous + params["max_step_ms"])
        record.update(frontier_previous_ms=previous, frontier_target_ms=target, exchange_interval_ms=[lower, upper])
        if target <= previous:
            record["skipped"] = "NO_ADVANCE"
            cycles.append(record)
            continue
        try:
            clock = CycleClock(qualification=q, decision=decision, previous_frontier_ms=previous,
                target_frontier_ms=target, publication_delay_ms=params["publication_delay_ms"],
                completeness_ref=params["completeness_ref"], routing_budget_ms=params["routing_budget_ms"],
                feedback_deadline_monotonic_ns=decision_ns + params["feedback_budget_ms"] * NS,
                base_latency=base_latency, clock_sampler=lambda: None)
            # Drained prefix: frames are finalized in receipt order, so only an available prefix is offered.
            offered = []
            while len(offered) < len(pending) and pending[len(offered)].available.monotonic_after_ns <= decision_ns:
                offered.append(pending[len(offered)])
            admitted, deferred = [], []
            for item in offered:
                outcome = clock.require_paper_event(item.event.exchange_timestamp_ms, item.received, item.available)
                if outcome == "DEFER":
                    if item.event.exchange_timestamp_ms <= target:
                        raise ValueError("EVENT_INSIDE_CLOSING_FRONTIER_NOT_AVAILABLE")
                    deferred.append(item)
                else:
                    admitted.append(item)
            pending = deferred + pending[len(offered):]
            admission_check = dict(
                all_available_at_decision=all(i.available.monotonic_after_ns <= decision_ns for i in admitted),
                all_inside_frontier=all(previous < i.event.exchange_timestamp_ms <= target for i in admitted),
                max_available_lag_ms=None if not admitted else round((decision_ns - max(i.available.monotonic_after_ns for i in admitted)) / NS, 3))
            for item in admitted:
                schedule(paper, item.event, previous)
            market, top_frame = market_state_at(q, offsets, decision_ns, top_rows, trades)
            kill = decision_ns > entry_cutoff
            record.update(
                compensation_ms=clock.compensation_ms, effective_latency=encode(clock.effective_latency),
                admitted=dict(trades=sum(isinstance(i.event, AggressiveTradeEvent) for i in admitted),
                              book_levels=sum(isinstance(i.event, BookLevelUpdate) for i in admitted),
                              tops=sum(isinstance(i.event, TopOfBookUpdate) for i in admitted)),
                deferred=len(deferred), not_yet_available=len(pending) - len(deferred), admission_check=admission_check,
                market=dict(best_bid=num(market.best_bid), best_ask=num(market.best_ask), bid_qty=num(market.bid_quantity),
                            ask_qty=num(market.ask_quantity), top_seq=top_frame["seq"],
                            top_age_ms=market.local_timestamp_ms - market.ticker_received_ms,
                            publication_ms=market.ticker_timestamp_ms),
                manual_kill=kill)
            # ER05-D3: the guard has no public opt-out; the historical C/D1 program
            # is reproduced only through the explicit research-only entry point.
            closed_loop_step = (run_paper_closed_loop_step if projected_inventory_guard
                                else run_historical_unguarded_paper_closed_loop_step)
            step = closed_loop_step(
                market_state=market, accounting_state=accounting, processed_fill_ids=processed_fills,
                order_store=store, fee_schedule=fees, quote_config=quote_config, instrument_constraints=instrument,
                execution_constraints=execution, inventory_config=inventory_config, id_generator=ids,
                audit_trail=audit, paper_exchange=paper, latency_config=clock.effective_latency,
                local_time_guard=guard, decision_id=f"er05c-{k}", decision_processed_at_ms=clock.decision_local_ms,
                feedback_processed_at_ms=q.local_ms(virtual_clock(offsets, decision_ns + params["feedback_budget_ms"] * NS)),
                target_exchange_ms=target, risk_session=session, risk_control=ControlInputs(kill))
        except Exception as error:  # fail-stop: no retry, no rollback, partial trace preserved
            record["error"] = f"{type(error).__name__}: {error}"
            cycles.append(record)
            stop = dict(reason="CYCLE_FAILED", cycle=k, error=record["error"])
            break

        decision_result, feedback = step.decision_result, step.feedback_result
        if projected_inventory_guard:
            record["projected_inventory"] = decision_result.oms_result.projected_inventory
        risk = decision_result.risk_result.risk_decision
        quote = decision_result.quote_decision
        record["quote"] = None if quote is None else dict(
            should_quote=quote.should_quote, reason=quote.reason, reference=num(quote.reference_price),
            spread_bps=num(quote.spread_bps),
            bids=[[num(l.price), num(l.notional)] for l in quote.bids], asks=[[num(l.price), num(l.notional)] for l in quote.asks])
        record["desired"] = [] if decision_result.desired_orders is None else [
            [o.side, num(o.price), num(o.quantity)] for o in decision_result.risk_result.effective_desired_orders.orders]
        record["risk"] = dict(action=risk.action.name, reasons=list(risk.reason_codes),
                              blocked_sides=sorted(risk.blocked_sides), latch=risk.next_latch.phase.name)
        record["planned"] = [[p.action.action_type.value,
                              None if p.action.desired_order is None else p.action.desired_order.side,
                              None if p.action.desired_order is None else num(p.action.desired_order.price),
                              None if p.action.actual_order is None else p.action.actual_order.client_order_id]
                             for p in decision_result.oms_result.planned_actions]
        record["commands"] = []
        for prepared in decision_result.oms_result.prepared_commands:
            o = prepared.order
            sides[o.client_order_id] = o.side
            record["commands"].append([prepared.command.command_type.value, o.client_order_id, o.side, num(o.price),
                                       num(o.original_quantity)])
        advance = feedback.advance_result
        own, trades_seen, market_counts = [], [], dict(MARKET_TRADE=0, BOOK_UPDATE=0, TOP_OF_BOOK_UPDATE=0)
        for event in advance.processed_events:
            kind = event.event_type
            if kind is PaperEventType.TOP_OF_BOOK_UPDATE:
                last_top = event.top_of_book
                market_counts[kind.value] += 1
            elif kind is PaperEventType.BOOK_UPDATE:
                market_counts[kind.value] += 1
            elif kind is PaperEventType.MARKET_TRADE:
                market_counts[kind.value] += 1
                trades_seen.append(event.trade)
            else:
                entry = dict(event=kind.value, client_order_id=event.client_order_id, at_ms=event.scheduled_at_ms)
                if kind is PaperEventType.PLACE_ARRIVAL:
                    order = paper.get_order(event.client_order_id)
                    crossed = last_top is not None and (order.price >= last_top.best_ask if order.side == "BID"
                                                        else order.price <= last_top.best_bid)
                    entry.update(side=order.side, price=num(order.price), quantity=num(order.quantity),
                                 top_at_arrival=None if last_top is None else [num(last_top.best_bid), num(last_top.best_ask)],
                                 crossed_top=crossed)
                    if crossed:
                        crossed_ids.add(order.client_order_id)
                    if place_arrival_policy is not None:
                        assessed = next(a for a in reversed(paper.maker_arrival_assessments())
                                        if a.client_order_id == order.client_order_id)
                        entry["maker_arrival"] = dict(status=assessed.status.value, reason=assessed.reason,
                                                      rejected=assessed.rejected)
                own.append(entry)
        record["paper"] = dict(final_time_ms=advance.final_time_ms, market_events=market_counts, own_events=own)
        responses = []
        for r in feedback.remapped_responses:
            item = dict(type=r.response_type.value, client_order_id=r.client_order_id, reason=r.reason,
                        exchange_ms=r.exchange_timestamp_ms)
            if r.fill_id is not None:
                side = sides.get(r.client_order_id)
                causes = [t for t in trades_seen if t.exchange_timestamp_ms == r.exchange_timestamp_ms
                          and t.taker_side == ("SELL" if side == "BID" else "BUY")]
                classes = {("AT_PRICE" if t.price == r.fill_price else "THROUGH") for t in causes}
                order = paper.get_order(r.client_order_id)
                item.update(fill_id=r.fill_id, side=side, quantity=num(r.fill_quantity), price=num(r.fill_price),
                            order_arrival_ms=order.arrival_at_ms, order_submitted_ms=order.submitted_at_ms,
                            cause=(classes.pop() if len(classes) == 1 else "AMBIGUOUS" if classes else "NOT_FOUND"),
                            crossed_arrival_order=r.client_order_id in crossed_ids)
            responses.append(item)
        record["responses"] = responses
        new_fill_ids = sorted(feedback.processed_fill_ids - processed_fills)
        for item in responses:
            if item.get("fill_id") in new_fill_ids:
                applied_fills.append(dict(item, cycle=k))
        record["applied_fill_ids"] = new_fill_ids
        opportunities = paper.unmodeled_fill_opportunities()
        record["unmodeled_opportunities"] = [dict(client_order_id=u.client_order_id, reason=u.reason,
            trade_id=u.trade.trade_id, taker_side=u.trade.taker_side, price=num(u.trade.price),
            quantity=num(u.trade.quantity), available_quantity=num(u.available_quantity),
            exchange_ms=u.trade.exchange_timestamp_ms) for u in opportunities[unmodeled_seen:]]
        unmodeled_seen = len(opportunities)

        accounting, processed_fills, session = feedback.accounting_state, feedback.processed_fill_ids, step.next_risk_session
        ok, capital = capital_check(accounting, store, fees)
        mid = (D(str(market.best_bid)) + D(str(market.best_ask))) / 2
        record["accounting"] = dict(base=str(accounting.base_quantity), quote=str(accounting.quote_quantity),
                                    average_cost=num(accounting.average_cost), realized_pnl=str(accounting.realized_pnl),
                                    fees_paid=str(accounting.fees_paid_quote),
                                    mark_mid=str(mid), equity_at_mid=str(accounting.quote_quantity + accounting.base_quantity * mid))
        record["capital"] = dict(capital, ok=ok)
        record["active_orders"] = [[o.client_order_id, o.side, num(o.price), num(o.original_quantity),
                                    num(o.filled_quantity), o.status.value, o.cancel_pending]
                                   for o in store.active_orders(SYMBOL)]
        record["paper_failed"] = paper.failed
        cycles.append(record)
        if not ok or paper.failed:
            stop = dict(reason="CAPITAL_INVARIANT_OR_PAPER_FAILURE", cycle=k)
            break

    final = None
    if cycles:
        oracle = fill_oracle(applied_fills, fees)
        final_mid = None
        for c in reversed(cycles):
            if "accounting" in c:
                final_mid = D(c["accounting"]["mark_mid"]); break
        unrealized = (None if final_mid is None or accounting.average_cost is None
                      else accounting.base_quantity * (final_mid - accounting.average_cost))
        final = dict(
            accounting=encode(accounting), fill_count=len(applied_fills),
            fill_ids_unique=len({f["fill_id"] for f in applied_fills}) == len(applied_fills),
            oracle=dict(base=str(D(oracle["base"].numerator) / D(oracle["base"].denominator)),
                        quote_matches=Fraction(accounting.quote_quantity) == oracle["quote"],
                        base_matches=Fraction(accounting.base_quantity) == oracle["base"],
                        fees_match=Fraction(accounting.fees_paid_quote) == oracle["fees"],
                        realized_abs_diff=float(abs(Fraction(accounting.realized_pnl) - oracle["realized"]))),
            final_mark_mid=num(final_mid),
            unrealized_at_mid=num(unrealized),
            equity_at_mid=None if final_mid is None else str(accounting.quote_quantity + accounting.base_quantity * final_mid),
            initial_equity_quote=PARAMS["capital"]["quote"],
            active_orders_at_end=[[o.client_order_id, o.side, num(o.price), num(o.remaining_quantity),
                                   o.status.value] for o in store.active_orders(SYMBOL)],
            paper_orders=len(paper.orders_snapshot()),
            unmodeled_opportunities_total=unmodeled_seen,
            crossed_arrivals=sorted(crossed_ids),
            pending_events_not_admitted=len(pending),
            client_ids=sorted(sides),
        )
    return dict(header=header, cycles=cycles, stop=stop, final=final)


def canonical(trace):
    """Determinism-relevant content: excludes the wall-clock start stamp of the process."""
    body = dict(trace, header=dict(trace["header"], started_utc=None))
    return json.dumps(body, sort_keys=True, ensure_ascii=False, indent=1) + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--latency", default=None, help="JSON PaperLatencyConfig override (sensitivity only)")
    parser.add_argument("--fees", default=None, help='JSON {"maker_rate": "...", "taker_rate": "..."} override (ER05-D1)')
    args = parser.parse_args()
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=False)
    trace = run(json.loads(args.latency) if args.latency else None, json.loads(args.fees) if args.fees else None)
    (out / "TRACE.json").write_text(canonical(trace), encoding="utf-8")
    from research.ER05_C_ETH_STATEFUL_REPLAY.render import render
    (out / "TRACE.md").write_text(render(trace), encoding="utf-8")
    print("cycles", len(trace["cycles"]), "stop", trace["stop"], "fills", (trace["final"] or {}).get("fill_count"))


if __name__ == "__main__":
    main()
