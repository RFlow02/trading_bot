"""Finite spot feasibility on frozen R1 geometry, holdoff and queue-free fills.

Each symbol/grid scenario owns its budget and zero initial base. No production
execution/accounting integration, sizing changes, forced exit, fees or P&L.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from decimal import Context, Decimal, InvalidOperation, localcontext
import json
import math
from pathlib import Path

from pair_selection.selector_files.pair_metrics_updated import negative_ratio, spread_bps, time_weighted_percentile
from research.research_files import quote_distance_fill_proxy as v1
from research.research_files import quote_distance_fill_proxy_v2_r1 as r1

CaptureEvent = v1.CaptureEvent
DISTANCES_BPS = r1.DISTANCES_BPS
REARM_DELAYS_MS = r1.REARM_DELAYS_MS
REQUOTE_LATENCIES_MS = r1.REQUOTE_LATENCIES_MS
JOURNAL_MODES = r1.JOURNAL_MODES
SIDES = r1.SIDES
EVIDENCE_CLASSES = (
    "AT_OR_THROUGH_DISPLAYED_TOUCH", "STRICTLY_INSIDE_DISPLAYED_SPREAD",
    "UNAVAILABLE", "OTHER_DISPLAYED_BOOK_RELATION",
)
JOURNAL_EVENTS = (*r1.JOURNAL_EVENTS, "SPOT_BLOCK", "SPOT_REENABLED",
                  "BID_DISABLED", "BID_RESUMED", "INVENTORY_END")
ZERO = Decimal(0)
NUMERICAL_RELATIVE_TOLERANCE = Decimal("1e-45")
NUMERICAL_QUOTE_TOLERANCE_MAX = Decimal("1e-40")


@dataclass(frozen=True)
class AnalyzerConfig(r1.AnalyzerConfig):
    """Required, independent per-scenario budget; all R1 axes remain frozen."""

    capital_budget_usdt: Decimal = field(kw_only=True)

    def __post_init__(self):
        super().__post_init__()
        with localcontext(Context(prec=50)):
            try:
                budget = Decimal(str(self.capital_budget_usdt))
            except (InvalidOperation, ValueError):
                raise ValueError("capital_budget_usdt must be finite and positive") from None
            if not budget.is_finite() or budget <= 0:
                raise ValueError("capital_budget_usdt must be finite and positive")
        object.__setattr__(self, "capital_budget_usdt", budget)


def load_capture(input_path: Path, summary_path: Path, config: AnalyzerConfig):
    events, validation, metadata = v1.load_capture(input_path, summary_path, config)
    return events, validation, {**metadata, "analyzer": "QUOTE_DISTANCE_FILL_PROXY_V2_R2"}


@dataclass
class _Spot:
    budget: Decimal
    total_quote: Decimal
    total_base: Decimal = ZERO
    reserved_quote: Decimal = ZERO
    reserved_base: Decimal = ZERO
    cost_basis: Decimal = ZERO
    max_cost_basis: Decimal = ZERO
    max_base: Decimal = ZERO
    max_notional_at_mid: Decimal | None = None
    bid_fills: int = 0
    ask_fills: int = 0
    acquired_base: Decimal = ZERO
    released_base: Decimal = ZERO
    spent_quote: Decimal = ZERO
    received_quote: Decimal = ZERO
    flat_returns: int = 0
    completed_ask_logical_orders: int = 0
    completed_ask_released_base: Decimal = ZERO
    completed_ask_released_cost_basis_usdt: Decimal = ZERO
    rounding_adjustments: dict[str, Decimal] = field(default_factory=dict)
    rounding_counts: Counter = field(default_factory=Counter)

    @property
    def free_quote(self):
        return self.total_quote - self.reserved_quote

    @property
    def free_base(self):
        return self.total_base - self.reserved_base

    @property
    def capacity(self):
        return self.budget - self.cost_basis


@dataclass
class _SideState(r1._SideState):
    # Funding status is independent of the inherited rearm clock/state.
    blocked_reasons: frozenset[str] = frozenset()
    block_counts: Counter = field(default_factory=Counter)
    blocked_since_ns: int | None = None
    closed_blocked_ns: int = 0
    desired: Decimal | None = None
    disabled: bool = False
    disabled_file_index: int | None = None
    disabled_count: int = 0
    resumed_count: int = 0
    # Reporting only: two scalars for the current ASK, including partial fills.
    ask_order_released_base: Decimal = ZERO
    ask_order_released_cost_basis_usdt: Decimal = ZERO


def _presentation(value):
    """Strict JSON presentation; the Decimal string remains authoritative."""
    result = float(value)
    return result if math.isfinite(result) else None


def _snapshot(spot):
    values = {
        "free_quote_usdt": spot.free_quote, "reserved_quote_usdt": spot.reserved_quote,
        "total_quote_usdt": spot.total_quote, "free_base": spot.free_base,
        "reserved_base": spot.reserved_base, "total_base": spot.total_base,
        "inventory_cost_basis_usdt": spot.cost_basis,
        "remaining_inventory_capacity_usdt": spot.capacity,
    }
    return {key: _presentation(value) for key, value in values.items()} | {
        f"{key}_decimal": str(value) for key, value in values.items()
    }


def _assert_spot(scenario):
    spot = scenario["spot"]
    if min(spot.free_quote, spot.reserved_quote, spot.free_base,
           spot.reserved_base, spot.cost_basis, spot.capacity) < 0:
        raise ArithmeticError("spot balances/cost basis violated nonnegative capital boundaries")
    for side, state in scenario["states"].items():
        if state.state in ("ACTIVE", "REQUOTE_PENDING"):
            required = state.current.remaining * state.current.quote if side == "BID" else state.current.remaining
            reserved = spot.reserved_quote if side == "BID" else spot.reserved_base
            if abs(required - reserved) > _numerical_tolerance(scenario, side, required, state.current.quote):
                raise ArithmeticError("active spot order lacks a reserve within the numerical tolerance")
            if side == "BID" and required - spot.capacity > _numerical_tolerance(scenario, side, required, state.current.quote):
                raise ArithmeticError("active BID residual exceeds inventory capacity")


def _numerical_tolerance(scenario, side, required, price, reference=ZERO):
    """R1 precision tails only: relative 1e-45 AND at most 1e-40 USDT.

    Base tolerance is scaled in base, then limited by its quote value. Zero
    ownership cannot fund a whole target even for extremely high-priced assets.
    """
    spot = scenario["spot"]
    scale = (max(abs(required), abs(spot.total_quote), spot.budget) if side == "BID"
             else max(abs(required), spot.total_base, reference))
    ceiling = NUMERICAL_QUOTE_TOLERANCE_MAX if side == "BID" else NUMERICAL_QUOTE_TOLERANCE_MAX / price
    return min(scale * NUMERICAL_RELATIVE_TOLERANCE, ceiling)


def _record_rounding(spot, key, delta):
    if delta:
        spot.rounding_adjustments[key] = spot.rounding_adjustments.get(key, ZERO) + delta
        spot.rounding_counts[key] += 1


def _nonnegative_numeric(scenario, value, side, price, key, upper=None, reference=ZERO):
    adjusted = max(ZERO, value)
    if upper is not None:
        adjusted = min(adjusted, upper)
    delta = adjusted - value
    if abs(delta) > _numerical_tolerance(scenario, side, value, price, reference):
        raise ArithmeticError(f"economically significant spot deficit: {key}")
    _record_rounding(scenario["spot"], key, delta)
    return adjusted


def fill_evidence_class(side, event, book):
    """Pure pre-trade displayed-book evidence; never a fill eligibility gate."""
    if book is None or book.kind != "MARKET_BOOK" or not v1._causal_book(book, event):
        return "UNAVAILABLE"
    if ((side == "BID" and event.price <= book.bid)
            or (side == "ASK" and event.price >= book.ask)):
        return "AT_OR_THROUGH_DISPLAYED_TOUCH"
    if book.bid < event.price < book.ask:
        return "STRICTLY_INSIDE_DISPLAYED_SPREAD"
    return "OTHER_DISPLAYED_BOOK_RELATION"


def _observe_inventory(spot, event, book):
    spot.max_base = max(spot.max_base, spot.total_base)
    spot.max_cost_basis = max(spot.max_cost_basis, spot.cost_basis)
    causal = (event.kind == "MARKET_BOOK" and book is event) or v1._causal_book(book, event)
    if causal:
        notional = spot.total_base * Decimal(str(book.mid))
        spot.max_notional_at_mid = max(spot.max_notional_at_mid or ZERO, notional)


def _apply_spot_fill(scenario, row):
    spot = scenario["spot"]
    side = row["side"]
    order = scenario["states"][side].current
    quantity = Decimal(row["filled_base_quantity_decimal"])
    notional = Decimal(row["simulated_filled_notional_decimal"])
    complete = row["partial_or_complete"] == "COMPLETE"
    before_base = spot.total_base
    row["spot_before_fill"] = _snapshot(spot)
    if side == "BID":
        spot.total_quote -= notional
        spot.total_base += quantity
        spot.cost_basis += notional
        spot.acquired_base += quantity
        spot.spent_quote += notional
        spot.bid_fills += 1
        released = order.remaining * order.quote if complete else ZERO
    else:
        released_basis = spot.cost_basis * (quantity / before_base)
        spot.cost_basis -= released_basis
        spot.total_base -= quantity
        spot.total_quote += notional
        spot.released_base += quantity
        spot.received_quote += notional
        spot.ask_fills += 1
        state = scenario["states"][side]
        state.ask_order_released_base += quantity
        state.ask_order_released_cost_basis_usdt += released_basis
        if complete:
            spot.completed_ask_logical_orders += 1
            spot.completed_ask_released_base += state.ask_order_released_base
            spot.completed_ask_released_cost_basis_usdt += state.ask_order_released_cost_basis_usdt
            state.ask_order_released_base = ZERO
            state.ask_order_released_cost_basis_usdt = ZERO
        tolerance = order.target * v1.COMPLETION_RELATIVE_TOLERANCE
        if before_base > tolerance and spot.total_base <= tolerance:
            spot.flat_returns += 1
        released = order.remaining if complete else ZERO
    # Preserve every frozen R1 fill value. Only arithmetic dust at resource
    # boundaries is reconciled, separately audited; significant deficits fail.
    spot.total_quote = _nonnegative_numeric(scenario, spot.total_quote, "BID", order.quote, "quote_balance")
    spot.total_base = _nonnegative_numeric(scenario, spot.total_base, "ASK", order.quote,
                                          "base_balance", reference=before_base)
    spot.cost_basis = _nonnegative_numeric(scenario, spot.cost_basis, "BID", order.quote, "cost_basis", spot.budget)
    _reserve(scenario, side, ZERO if complete else order.remaining, order.quote)
    row["tolerance_reservation_released_decimal"] = str(released)
    row["tolerance_reservation_asset"] = "QUOTE" if side == "BID" else "BASE"


class _Journal(r1._Journal):
    """Reuse R1's streaming spool and shared fill objects, with spot snapshots."""

    scenario = event = book = None

    def append(self, row):
        if self.scenario is not None:
            scenario = self.scenario
            if row["event_type"] == "FILL":
                _apply_spot_fill(scenario, row)
                row["fill_evidence_class"] = fill_evidence_class(row["side"], self.event, self.book)
                _observe_inventory(scenario["spot"], self.event, self.book)
            row["spot"] = _snapshot(scenario["spot"])
            row["capital_budget_usdt_decimal"] = str(scenario["spot"].budget)
            row["spot_block_context"] = {
                side: sorted(state.blocked_reasons) for side, state in scenario["states"].items()
            }
            row["numerical_reconciliation_decimal"] = {
                key: str(value) for key, value in sorted(scenario["spot"].rounding_adjustments.items())
            }
        super().append(row)

    def persist(self, path):
        metadata = super().persist(path)
        metadata["event_counts"] = {kind: self.counts[kind] for kind in JOURNAL_EVENTS}
        return metadata


def _spot_row(scenario, side, event, kind, **fields):
    state = scenario["states"].get(side)
    return {
        **{key: scenario[key] for key in ("symbol", "tick_mode", "distance_bps", "rearm_delay_ms", "requote_latency_ms")},
        "event_type": kind, "side": side, "event_file_index": event.file_index,
        "local_received_wall_clock_ms": event.wall_ms,
        "local_received_monotonic_ns": event.monotonic_ns,
        "logical_order_id": state.current.order_id if state and state.current else None,
        **fields,
    }


def _funding_reasons(scenario, side, quantity, price):
    spot = scenario["spot"]
    if side == "ASK":
        tolerance = _numerical_tolerance(scenario, side, quantity, price)
        return frozenset({"ASK_BLOCKED_INSUFFICIENT_BASE"} if quantity - spot.free_base > tolerance else ())
    required = quantity * price
    tolerance = _numerical_tolerance(scenario, side, required, price)
    reasons = set()
    if required - spot.total_quote > tolerance:
        reasons.add("BID_BLOCKED_QUOTE_FUNDING")
    if required - spot.capacity > tolerance:
        reasons.add("BID_BLOCKED_INVENTORY_CAP")
    return frozenset(reasons)


def _set_blocked(scenario, side, state, event, reasons, ledger):
    previous = state.blocked_reasons
    if reasons == previous:
        return
    if reasons and not previous:
        state.blocked_since_ns = event.monotonic_ns
    elif previous and not reasons:
        state.closed_blocked_ns += event.monotonic_ns - state.blocked_since_ns
        state.blocked_since_ns = None
    state.block_counts.update(reasons - previous)
    state.blocked_reasons = reasons
    kind = "SPOT_BLOCK" if reasons else "SPOT_REENABLED"
    reason = (sorted(reasons) if reasons else ["BID_REENABLED_CAPACITY_AVAILABLE" if side == "BID"
                                             else "ASK_REENABLED_BASE_AVAILABLE"])
    ledger.append(_spot_row(scenario, side, event, kind, reasons=reason,
                            timing_state=state.state, placement_requires_later_valid_book=True))


def _refresh_constraints(scenario, event, ledger):
    for side, state in scenario["states"].items():
        if state.state in ("ACTIVE", "REQUOTE_PENDING") or state.desired is None:
            continue
        quantity = (state.current.remaining if state.disabled
                    else Decimal(str(scenario["order_notional"])) / state.desired)
        _set_blocked(scenario, side, state, event,
                     _funding_reasons(scenario, side, quantity, state.desired), ledger)


def _reserve(scenario, side, quantity, price):
    spot = scenario["spot"]
    if side == "BID":
        required = quantity * price
        spot.reserved_quote = _nonnegative_numeric(scenario, required, side, price,
                                                   "quote_reservation", spot.total_quote)
    else:
        spot.reserved_base = _nonnegative_numeric(scenario, quantity, side, price,
                                                  "base_reservation", spot.total_base)


def _on_book(scenario, side, state, event, ledger):
    desired = v1.quote_price(event.mid, scenario["distance_bps"], side, scenario["tick"])
    state.desired = desired
    if state.state in ("ACTIVE", "REQUOTE_PENDING"):
        r1._on_book(scenario, side, state, event, ledger)
        return
    quantity = state.current.remaining if state.disabled else Decimal(str(scenario["order_notional"])) / desired
    _set_blocked(scenario, side, state, event, _funding_reasons(scenario, side, quantity, desired), ledger)
    if state.blocked_reasons:
        return
    if (state.cooldown_until is not None
            and (event.wall_ms < state.cooldown_until or event.file_index <= state.full_fill_index
                 or event.monotonic_ns < state.full_fill_monotonic_ns)):
        return
    if state.disabled:
        if event.file_index <= state.disabled_file_index:
            return
        order = state.current
        previous = order.revisions[-1]
        order.closed_revision_lifetimes.append((previous.ended.monotonic_ns - previous.started.monotonic_ns) / 1_000_000)
        order.quote = desired
        order.revisions[:] = [r1._Revision(previous.number + 1, desired, event,
                                          v1.placement_relation(desired, event, side))]
        order.revision_signature.extend(r1._encoded_signature((event.file_index, "AFTER", str(desired))))
        order.transferred_quantities.append(order.remaining)
        state.disabled, state.state = False, "ACTIVE"
        state.resumed_count += 1
        _reserve(scenario, side, quantity, desired)
        ledger.append({**r1._context(scenario, order, event, "BID_RESUMED", desired=desired),
                       "reason": "BID_REENABLED_CAPACITY_AVAILABLE",
                       "residual_base_transferred_decimal": str(order.remaining),
                       "source_book_file_index": event.file_index})
        return
    relation = v1.placement_relation(desired, event, side)
    order = r1._LogicalOrder(
        f"{event.symbol}:v2-R2:{scenario['tick_mode']}:{scenario['distance_bps']}:"
        f"{scenario['rearm_delay_ms']}:{scenario['requote_latency_ms']}:{side}:{len(state.orders) + 1}",
        side, desired, desired, quantity, quantity, event, relation,
        [r1._Revision(0, desired, event, relation)],
    )
    order.revision_signature.extend(r1._encoded_signature((event.file_index, "AFTER", str(desired))))
    state.orders.append(order)
    state.current, state.state = order, "ACTIVE"
    _reserve(scenario, side, quantity, desired)
    ledger.append({**r1._context(scenario, order, event, "PLACE", desired=desired),
                   "source_book_file_index": event.file_index, "target_notional": scenario["order_notional"]})


def _activate_pending(scenario, state, event, phase, ledger):
    order, pending = state.current, state.pending
    if order.side == "BID":
        reasons = _funding_reasons(scenario, "BID", order.remaining, pending.target)
        if reasons:
            desired = pending.target
            r1._cancel_pending(scenario, state, event, ledger, "BID_DISABLED_SPOT_CONSTRAINT", desired)
            scenario["spot"].reserved_quote = ZERO
            order.revisions[-1].ended = event
            state.disabled, state.state = True, "SPOT_DISABLED"
            state.disabled_file_index = event.file_index
            state.disabled_count += 1
            state.desired = desired
            _set_blocked(scenario, "BID", state, event, reasons, ledger)
            ledger.append(_spot_row(scenario, "BID", event, "BID_DISABLED", reasons=sorted(reasons),
                                    activation_phase=phase, attempted_price_decimal=str(desired),
                                    remaining_base_quantity_decimal=str(order.remaining),
                                    reason="BID_DISABLED_SPOT_CONSTRAINT"))
            return
        _reserve(scenario, "BID", order.remaining, pending.target)
    r1._activate_pending(scenario, state, event, phase, ledger)


def _evidence_metrics(fills):
    result = {}
    for evidence in EVIDENCE_CLASSES:
        selected = [fill for fill in fills if fill["fill_evidence_class"] == evidence]
        result[evidence] = {
            "fill_count": len(selected),
            "filled_base": math.fsum(fill["filled_base_quantity"] for fill in selected),
            "filled_notional": math.fsum(fill["simulated_filled_notional"] for fill in selected),
            "percentage_of_fills": len(selected) / len(fills) * 100 if fills else None,
        }
        for horizon in (1, 5):
            for metric in ("markout", "post_fill_move"):
                key = f"{metric}_{horizon}s_bps"
                result[evidence][key] = v1.distribution([fill[key] for fill in selected])
            values = [fill[f"post_fill_move_{horizon}s_bps"] for fill in selected
                      if fill[f"post_fill_move_{horizon}s_bps"] is not None]
            result[evidence][f"negative_post_fill_move_{horizon}s_ratio"] = negative_ratio(values)
            result[evidence][f"valid_post_fill_move_{horizon}s_samples"] = len(values)
    return result


def _inventory_metrics(scenario, first_event, end_event, suppressed):
    spot = scenario["spot"]
    metrics = _snapshot(spot)
    metrics.update({
        "initial_quote_balance_usdt": _presentation(spot.budget), "initial_quote_balance_usdt_decimal": str(spot.budget),
        "initial_base": 0, "max_inventory_cost_basis_usdt": _presentation(spot.max_cost_basis),
        "max_inventory_cost_basis_usdt_decimal": str(spot.max_cost_basis),
        "max_observed_base_inventory": _presentation(spot.max_base),
        "max_observed_inventory_notional_at_causal_mid_usdt": (
            _presentation(spot.max_notional_at_mid) if spot.max_notional_at_mid is not None else None),
        "bid_fill_count": spot.bid_fills, "ask_fill_count": spot.ask_fills,
        "bid_ask_fill_count_ratio": spot.bid_fills / spot.ask_fills if spot.ask_fills else None,
        "inventory_effectively_flat_returns": spot.flat_returns,
        "completed_ask_logical_orders": spot.completed_ask_logical_orders,
        "r1_fill_events_suppressed_by_spot_constraints": suppressed,
        "suppressed_comparison": "R1-only public trade indices, including subsequent path divergence; not matched economic cycles",
        "numerical_reconciliation_decimal": {
            key: str(value) for key, value in sorted(spot.rounding_adjustments.items())
        },
        "numerical_reconciliation_counts": dict(sorted(spot.rounding_counts.items())),
    })
    for key, value in (("bid_acquired_base", spot.acquired_base), ("ask_released_base", spot.released_base),
                       ("bid_spent_quote_usdt", spot.spent_quote), ("ask_received_quote_usdt", spot.received_quote),
                       ("completed_ask_released_base", spot.completed_ask_released_base),
                       ("completed_ask_released_cost_basis_usdt", spot.completed_ask_released_cost_basis_usdt)):
        metrics[key], metrics[f"{key}_decimal"] = _presentation(value), str(value)
    duration_ns = end_event.monotonic_ns - first_event.monotonic_ns if first_event else 0
    metrics["observation_monotonic_ms"] = duration_ns / 1_000_000
    for side, state in scenario["states"].items():
        blocked_ns = state.closed_blocked_ns
        if state.blocked_since_ns is not None:
            blocked_ns += end_event.monotonic_ns - state.blocked_since_ns
        metrics[f"{side.lower()}_blocked_ms"] = blocked_ns / 1_000_000
        metrics[f"{side.lower()}_blocked_observation_fraction"] = blocked_ns / duration_ns if duration_ns else None
        metrics[f"{side.lower()}_open_block_right_censored"] = state.blocked_since_ns is not None
        metrics[f"{side.lower()}_block_counts"] = {
            reason: state.block_counts[reason] for reason in (
                ("BID_BLOCKED_QUOTE_FUNDING", "BID_BLOCKED_INVENTORY_CAP") if side == "BID"
                else ("ASK_BLOCKED_INSUFFICIENT_BASE",))
        }
    return metrics


def _key(scenario, side):
    return (*r1._comparison_key(scenario, side), scenario["requote_latency_ms"])


def _r1_reference(events, config, validation, metadata):
    # Execute the frozen baseline separately. Retain only audit/configuration and
    # compact paired indices; discard its report/fill dictionaries before R2.
    baseline_config = r1.AnalyzerConfig(
        config.symbols, config.order_notional, config.distances_bps,
        config.rearm_delays_ms, config.tick_sizes, config.requote_latencies_ms,
    )
    with r1._Journal("none") as journal:
        report = r1._analyze_events(events, baseline_config, validation, metadata, journal)
        indices = defaultdict(set)
        for fill in journal.fills:
            indices[_key(fill, fill["side"])].add(fill["trade_file_index"])
        reference = {key: report[key] for key in (
            "original_fill_proxy_audit", "trade_location_distribution", "trade_arrival_cadence",
            "crossing_opportunity_upper_bound", "configuration",
        )}
    return reference, indices


def _analyze_events(events, config, validation, metadata, journal):
    reference, r1_indices = _r1_reference(events, config, validation, metadata)
    ticks = dict(config.tick_sizes)
    scenarios, by_symbol = [], defaultdict(list)
    for symbol in config.symbols:
        modes = [("CONTINUOUS", None)] + ([("USER_SUPPLIED", ticks[symbol])] if symbol in ticks else [])
        for mode, tick in modes:
            for distance in config.distances_bps:
                for delay in config.rearm_delays_ms:
                    for holdoff in config.requote_latencies_ms:
                        scenario = {
                            "symbol": symbol, "tick_mode": mode, "tick": tick, "distance_bps": distance,
                            "rearm_delay_ms": delay, "requote_latency_ms": holdoff,
                            "order_notional": config.order_notional,
                            "spot": _Spot(config.capital_budget_usdt, config.capital_budget_usdt),
                            "states": {side: _SideState() for side in SIDES},
                        }
                        scenarios.append(scenario)
                        by_symbol[symbol].append(scenario)
    latest, first, last = {}, {}, {}
    for event in events:
        first.setdefault(event.symbol, event)
        last[event.symbol] = event
        if event.kind in ("MARKET_BOOK", "INVALID_BOOK"):
            latest[event.symbol] = event if event.kind == "MARKET_BOOK" else None
        if event.kind not in ("MARKET_BOOK", "MARKET_TRADE"):
            continue
        for scenario in by_symbol[event.symbol]:
            journal.scenario, journal.event, journal.book = scenario, event, latest.get(event.symbol)
            for state in scenario["states"].values():
                if state.pending is not None and event.monotonic_ns > state.pending.deadline_ns:
                    _activate_pending(scenario, state, event, "BEFORE", journal)
            for side, state in scenario["states"].items():
                if event.kind == "MARKET_BOOK":
                    _on_book(scenario, side, state, event, journal)
                elif event.side == ("SELL" if side == "BID" else "BUY"):
                    r1._on_trade(scenario, side, state, event, latest.get(event.symbol), journal)
            for state in scenario["states"].values():
                if state.pending is not None and event.monotonic_ns == state.pending.deadline_ns:
                    _activate_pending(scenario, state, event, "AFTER", journal)
            _refresh_constraints(scenario, event, journal)
            _observe_inventory(scenario["spot"], event, latest.get(event.symbol))
            _assert_spot(scenario)
    v1._add_markouts(journal.fills, events, config.symbols)
    results = []
    for scenario in scenarios:
        result = {key: scenario[key] for key in ("symbol", "tick_mode", "distance_bps", "rearm_delay_ms", "requote_latency_ms")}
        result["capital_budget_usdt_decimal"] = str(config.capital_budget_usdt)
        end_event = last.get(scenario["symbol"])
        sides, suppressed = {}, 0
        for side, state in scenario["states"].items():
            side_metrics = {
                relation: r1._fill_metrics([order for order in state.orders if order.relation == relation],
                                          state.ignored[relation], end_event)
                for relation in v1.RELATIONS
            }
            side_metrics["ALL"] = r1._fill_metrics(state.orders, sum(state.ignored.values()), end_event, state.unassigned_ignored)
            spot_cancellations = sum(order.pending_reasons["BID_DISABLED_SPOT_CONSTRAINT"] for order in state.orders)
            side_metrics["ALL"]["cancelled_pending_requote_count"] += spot_cancellations
            side_metrics.update(end_state=state.state, spot_blocked_reasons=sorted(state.blocked_reasons),
                                spot_disabled_count=state.disabled_count, spot_resumed_count=state.resumed_count)
            fills = [fill for order in state.orders for fill in order.fills]
            actual = {fill["trade_file_index"] for fill in fills}
            baseline = r1_indices[_key(scenario, side)]
            comparison = {
                "comparison": "paired public trade events only; not profitability or matched economic cycles",
                "r1_fill_event_count": len(baseline), "r2_fill_event_count": len(actual),
                "shared_fill_event_count": len(baseline & actual),
                "r1_only_fill_event_count": len(baseline - actual),
                "r2_only_fill_event_count": len(actual - baseline),
            }
            suppressed += comparison["r1_only_fill_event_count"]
            side_metrics["fill_event_comparison_vs_r1"] = comparison
            side_metrics["fill_evidence"] = _evidence_metrics(fills)
            side_metrics["touch_supported_fill_ratio"] = (
                side_metrics["fill_evidence"][EVIDENCE_CLASSES[0]]["fill_count"] / len(fills) if fills else None)
            for fill in fills:
                fill["r1_fills_same_public_trade"] = fill["trade_file_index"] in baseline
            sides[side] = side_metrics
        result["sides"] = sides
        result["inventory"] = _inventory_metrics(scenario, first.get(scenario["symbol"]), end_event, suppressed)
        if end_event is not None:
            journal.scenario, journal.event, journal.book = scenario, end_event, latest.get(scenario["symbol"])
            journal.append(_spot_row(scenario, None, end_event, "INVENTORY_END", reason="NO_FORCED_UNWIND"))
        results.append(result)
    journal.scenario = None
    configuration = {**reference.pop("configuration"),
                     "capital_budget_usdt_decimal": str(config.capital_budget_usdt),
                     "capital_scope": "INDEPENDENT_PER_SYMBOL_AND_SCENARIO",
                     "initial_base": 0, "inventory_cap": "AVERAGE_COST_BASIS",
                     "spot_model": "FINITE_QUOTE_OWNED_BASE_NO_SHORT_NO_RESIZING",
                     "unfundable_bid": "disable; retain logical ID/target/residual; resume immediately on later eligible book",
                     "blocked_clock": "local monotonic receive; funding recovery separate from cooldown/placement",
                     "numerical_relative_tolerance": str(NUMERICAL_RELATIVE_TOLERANCE),
                     "numerical_quote_tolerance_max_usdt": str(NUMERICAL_QUOTE_TOLERANCE_MAX),
                     "numerical_reconciliation": "audited precision tails only; frozen R1 fill values unchanged; no significant deficits",
                     "inventory_reporting_definitions": {
                         "inventory_effectively_flat_returns": "EXACT_INVENTORY_FLATNESS_DIAGNOSTIC: ASK fill crosses from owned base > selling order target * 1e-9 to <= that tolerance; fixed-notional price differences can leave dust and keep this zero",
                         "completed_ask_logical_orders": "INVENTORY_RELEASE_COMPLETIONS: ASK logical orders reaching frozen R2 COMPLETE (remaining <= target * 1e-9), regardless of residual owned base",
                         "completed_ask_released_base": "Actual base sold by all fills of completed ASK logical orders; excludes unfilled tolerance residual and still-partial orders",
                         "completed_ask_released_cost_basis_usdt": "Sum of existing average-cost basis releases for all fills of completed ASK logical orders; not P&L, matched round trips or evidence of profitability",
                     },
                     "evidence_classes": list(EVIDENCE_CLASSES), "forced_unwind": False}
    journal_metadata = r1._journal_metadata(journal.counts, journal.mode)
    journal_metadata["event_counts"] = {kind: journal.counts[kind] for kind in JOURNAL_EVENTS}
    return {
        "metadata": {**metadata, "analyzer": "QUOTE_DISTANCE_FILL_PROXY_V2_R2", "journal_mode": journal.mode,
                     "capital_budget_usdt_decimal": str(config.capital_budget_usdt)},
        "configuration": configuration, "capture_validation": validation, "journal": journal_metadata,
        **reference, "stateful_queue_free_proxy": {"scenarios": results},
        "window_spread_p50_bps": {
            "definition": {
                "source": "pair_selector.build_spread_fields / pair_metrics_updated.time_weighted_percentile",
                "quantity": "(ask - bid) * 10000 / ((bid + ask) / 2)",
                "weighting": "hold valid book spread to next book/validity event; invalid values have no weight; final sample has no weight",
                "clock": "local_received_wall_clock_ms / 1000", "max_gap_seconds": 1.0, "quantile": 0.5,
            },
            "values": {symbol: time_weighted_percentile([
                (event.wall_ms / 1000, spread_bps(event.bid, event.ask) if event.kind == "MARKET_BOOK" else None)
                for event in events if event.symbol == symbol and event.kind in ("MARKET_BOOK", "INVALID_BOOK")
            ], .5, 1.0) for symbol in config.symbols},
        },
        "limitations": [line for line in v1.LIMITATIONS
                        if not line.startswith(("Quotes stay fixed", "ASK fills assume"))] + [
            "R1 is unconstrained synthetic two-sided availability; R2 starts with zero base even with a large budget.",
            "Inside-spread fills are counterfactual evidence; displayed-touch-supported fills are more plausible, not guaranteed.",
            "Evidence classes are diagnostic only. No queue, latency, fees, P&L, skew or forced exit.",
            "Received quote minus spent quote is not P&L. Cost basis only enforces inventory capacity.",
        ],
        "warnings": [
            "Open spot blocks are right-censored at the last analyzed symbol event; no artificial timer events.",
            "Funding can recover on a fill; placement still needs a later valid book and independent rearm eligibility.",
            "R1-only fill indices include path divergence; comparisons are public trade events, not matched economic cycles.",
            "FULL streams lifecycle snapshots. FILLS retains fill snapshots; NONE retains aggregate inventory transitions only.",
        ],
    }


def analyze_events(events: list[CaptureEvent], config: AnalyzerConfig, validation: dict, metadata: dict):
    """Small synthetic/test path; large captures should use the streaming writer."""
    with _Journal(materialize=True) as journal, localcontext(Context(prec=50)):
        report = _analyze_events(events, config, validation, metadata, journal)
        return report, journal.rows


def markdown_report(report):
    lines = [
        "# Spot inventory feasibility analyzer v2-R2", "",
        "R1 quote/fill mechanics + finite spot capital and owned base. Diagnostic research; no P&L or forced unwind.",
        f"Capital per symbol/scenario: {report['configuration']['capital_budget_usdt_decimal']} USDT. Initial base: zero.",
        "Decision holdoff is unchanged; exchange execution latency = 0. Evidence classification never filters fills.", "",
        "| Symbol | Mode | d bps | Rearm ms | H ms | BID/ASK fills | End quote/base | Cost basis/capacity | BID/ASK blocked ms | Touch BID/ASK ratio | R1-only BID/ASK events |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    def fmt(value):
        return "n/a" if value is None else f"{value:.6g}"
    for scenario in report["stateful_queue_free_proxy"]["scenarios"]:
        inventory, sides = scenario["inventory"], scenario["sides"]
        lines.append(
            f"| {scenario['symbol']} | {scenario['tick_mode']} | {scenario['distance_bps']} | "
            f"{scenario['rearm_delay_ms']} | {scenario['requote_latency_ms']} | "
            f"{inventory['bid_fill_count']}/{inventory['ask_fill_count']} | "
            f"{fmt(inventory['total_quote_usdt'])}/{fmt(inventory['total_base'])} | "
            f"{fmt(inventory['inventory_cost_basis_usdt'])}/{fmt(inventory['remaining_inventory_capacity_usdt'])} | "
            f"{fmt(inventory['bid_blocked_ms'])}/{fmt(inventory['ask_blocked_ms'])} | "
            f"{fmt(sides['BID']['touch_supported_fill_ratio'])}/{fmt(sides['ASK']['touch_supported_fill_ratio'])} | "
            f"{sides['BID']['fill_event_comparison_vs_r1']['r1_only_fill_event_count']}/"
            f"{sides['ASK']['fill_event_comparison_vs_r1']['r1_only_fill_event_count']} |"
        )
    lines.extend(["", "## Inventory release completions", "",
                  "`inventory_effectively_flat_returns` retains its strict flatness diagnostic: an ASK fill crosses "
                  "from owned base > selling order target * 1e-9 to <= that tolerance. Fixed-notional BID/ASK "
                  "quantities differ with price, so residual base dust can keep this zero.", "",
                  "`completed_ask_logical_orders` counts frozen R2 COMPLETE ASK orders (remaining <= target * 1e-9). "
                  "Residual owned base may remain. Released base and cost basis include all actual fills of those "
                  "completed orders, excluding unfilled tolerance residual and still-partial orders. No sizing changed; "
                  "no new flatness threshold. These metrics are not P&L, matched round trips or evidence of profitability.", "",
                  "| Symbol | Mode | d bps | Rearm ms | H ms | inventory_effectively_flat_returns | completed_ask_logical_orders | completed_ask_released_base | completed_ask_released_cost_basis_usdt |",
                  "|---|---|---:|---:|---:|---:|---:|---:|---:|"])
    for scenario in report["stateful_queue_free_proxy"]["scenarios"]:
        inventory = scenario["inventory"]
        lines.append(
            f"| {scenario['symbol']} | {scenario['tick_mode']} | {scenario['distance_bps']} | "
            f"{scenario['rearm_delay_ms']} | {scenario['requote_latency_ms']} | "
            f"{inventory['inventory_effectively_flat_returns']} | {inventory['completed_ask_logical_orders']} | "
            f"{fmt(inventory['completed_ask_released_base'])} | "
            f"{fmt(inventory['completed_ask_released_cost_basis_usdt'])} |"
        )
    lines.extend(["", "Paired public trade events only; not profitability or matched economic cycles.", "",
                  "## Limitations", "", *[f"- {line}" for line in report["limitations"]]])
    return "\n".join(lines) + "\n"


def _write_reports(report, journal_metadata, output_json, output_md):
    report["journal"] = journal_metadata
    report["metadata"]["journal_mode"] = journal_metadata["mode"]
    report["ledger"] = {
        "path": journal_metadata["path"], "sha256": journal_metadata["sha256"],
        "row_count": journal_metadata["persisted_row_count"],
        "fill_row_count": journal_metadata["fill_event_count"] if journal_metadata["mode"] != "none" else 0,
        "event_types": list(JOURNAL_EVENTS) if journal_metadata["mode"] == "full"
        else (["FILL"] if journal_metadata["mode"] == "fills" else []),
    }
    for path in (output_json, output_md):
        path.parent.mkdir(parents=True, exist_ok=True)
    with output_json.open("w", encoding="utf-8", newline="\n") as stream:
        json.dump(report, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")
    output_md.write_text(markdown_report(report), encoding="utf-8", newline="\n")


def analyze_events_to_outputs(events: list[CaptureEvent], config: AnalyzerConfig, validation: dict, metadata: dict,
                              output_json: Path, output_md: Path, output_ledger: Path, *, journal_mode="full"):
    """Return a complete report; stream FULL, persist FILLS, or no JSONL for NONE.

    R1-compatible memory floor includes loaded evidence, fills, compact metric
    samples and report. No inventory-history list or full lifecycle list is built.
    """
    with _Journal(journal_mode) as journal, localcontext(Context(prec=50)):
        report = _analyze_events(events, config, validation, metadata, journal)
        _write_reports(report, journal.persist(output_ledger), output_json, output_md)
        return report
