"""Fixed-latency causal requote sensitivity, separate from frozen v1 and R0.

Pending deadlines use local monotonic receive time. Each symbol's valid book or
trade is an eligible checkpoint: activate BEFORE if strictly overdue, AFTER the
first event exactly at deadline. INVALID_BOOK never activates a replacement.
The old quote stays fillable until that transition. No Paper or QuoteEngine.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Context, Decimal, localcontext
from itertools import combinations
import json
from pathlib import Path

from pair_selection.selector_files.pair_metrics_updated import entry_edge_bps, negative_ratio
from research.research_files import quote_distance_fill_proxy as v1
from research.research_files import quote_distance_fill_proxy_v2 as r0

CaptureEvent = v1.CaptureEvent
DISTANCES_BPS = v1.DISTANCES_BPS
REARM_DELAYS_MS = v1.REARM_DELAYS_MS
REQUOTE_LATENCIES_MS = (0, 100, 250, 500, 1000)
SIDES = v1.SIDES
RELATIONS = v1.RELATIONS
JOURNAL_EVENTS = (
    "PLACE", "REQUOTE_REQUEST", "REQUOTE_TARGET_UPDATE", "REQUOTE_CANCELLED",
    "REPLACE_EFFECTIVE", "FILL",
)


@dataclass(frozen=True)
class AnalyzerConfig(r0.AnalyzerConfig):
    """Frozen R0 configuration plus the independent fixed requote-latency axis."""

    requote_latencies_ms: tuple[int, ...] = REQUOTE_LATENCIES_MS

    def __post_init__(self):
        super().__post_init__()
        if (self.requote_latencies_ms != REQUOTE_LATENCIES_MS
                or any(type(value) is not int for value in self.requote_latencies_ms)):
            raise ValueError("v2-R1 requires requote latencies 0/100/250/500/1000 ms")


def load_capture(input_path: Path, summary_path: Path, config: AnalyzerConfig):
    events, validation, metadata = v1.load_capture(input_path, summary_path, config)
    return events, validation, {**metadata, "analyzer": "QUOTE_DISTANCE_FILL_PROXY_V2_R1"}


@dataclass
class _Revision(r0._Revision):
    started_phase: str = "AFTER"


@dataclass
class _PendingRequote:
    started: CaptureEvent
    deadline_ns: int
    target: Decimal
    target_book: CaptureEvent
    updates: int = 0
    ended: CaptureEvent | None = None
    ended_phase: str | None = None
    reason: str | None = None


@dataclass
class _LogicalOrder(r0._LogicalOrder):
    pending_episodes: list[_PendingRequote] = field(default_factory=list)
    stale_book_count: int = 0


@dataclass
class _SideState(r0._SideState):
    pending: _PendingRequote | None = None


def _context(scenario, order, event, event_type, pending=None, desired=None):
    return {
        **r0._ledger_context(scenario, order, event, event_type),
        "requote_latency_ms": scenario["requote_latency_ms"],
        "active_price": float(order.quote),
        "active_price_decimal": str(order.quote),
        "desired_price": float(desired) if desired is not None else None,
        "desired_price_decimal": str(desired) if desired is not None else None,
        "remaining_base_quantity": float(order.remaining),
        "remaining_base_quantity_decimal": str(order.remaining),
        "pending_target_price_decimal": str(pending.target) if pending else None,
        "pending_started_file_index": pending.started.file_index if pending else None,
        "pending_started_wall_clock_ms": pending.started.wall_ms if pending else None,
        "pending_started_monotonic_ns": pending.started.monotonic_ns if pending else None,
        "pending_deadline_monotonic_ns": pending.deadline_ns if pending else None,
        "pending_target_book_file_index": pending.target_book.file_index if pending else None,
    }


def _cancel_pending(scenario, state, event, ledger, reason, desired=None):
    pending = state.pending
    pending.ended, pending.ended_phase, pending.reason = event, "AFTER", reason
    ledger.append({
        **_context(scenario, state.current, event, "REQUOTE_CANCELLED", pending, desired),
        "reason": reason,
        "pending_lifetime_ms": (event.monotonic_ns - pending.started.monotonic_ns) / 1_000_000,
    })
    state.pending = None
    state.state = "ACTIVE"


def _activate_pending(scenario, state, event, phase, ledger):
    """An internal transition at an observed checkpoint, never a made-up book."""
    order, pending = state.current, state.pending
    previous = order.revisions[-1]
    previous.ended = event
    order.quote = pending.target
    order.revisions.append(_Revision(
        previous.number + 1, pending.target, event,
        v1.placement_relation(pending.target, pending.target_book, order.side),
        started_phase=phase,
    ))
    pending.ended, pending.ended_phase, pending.reason = event, phase, "EFFECTIVE"
    replacement = {
        **_context(scenario, order, event, "REPLACE_EFFECTIVE", pending, pending.target),
        "reason": "DEADLINE_REACHED",
        "activation_phase": phase,
        "scheduled_deadline_monotonic_ns": pending.deadline_ns,
        "actual_activation_file_index": event.file_index,
        "actual_activation_monotonic_ns": event.monotonic_ns,
        "actual_activation_wall_clock_ms": event.wall_ms,
        "source_book_file_index": pending.target_book.file_index,
        "previous_revision_number": previous.number,
        "previous_revision_id": f"{order.order_id}:r{previous.number}",
        "price_before_replacement": float(previous.quote),
        "price_before_replacement_decimal": str(previous.quote),
        "price_after_replacement": float(order.quote),
        "price_after_replacement_decimal": str(order.quote),
        "residual_base_transferred": float(order.remaining),
        "residual_base_transferred_decimal": str(order.remaining),
        "previous_revision_lifetime_ms": (event.monotonic_ns - previous.started.monotonic_ns) / 1_000_000,
        "pending_lifetime_ms": (event.monotonic_ns - pending.started.monotonic_ns) / 1_000_000,
    }
    order.replacements.append(replacement)
    ledger.append(replacement)
    state.pending, state.state = None, "ACTIVE"


def _on_book(scenario, side, state, event, ledger):
    if (state.state not in ("ACTIVE", "REQUOTE_PENDING") and state.cooldown_until is not None
            and (event.wall_ms < state.cooldown_until
                 or event.file_index <= state.full_fill_index
                 or event.monotonic_ns < state.full_fill_monotonic_ns)):
        return
    desired = v1.quote_price(event.mid, scenario["distance_bps"], side, scenario["tick"])
    if state.state in ("ACTIVE", "REQUOTE_PENDING"):
        order = state.current
        if desired == order.quote:
            if state.pending is not None:
                _cancel_pending(scenario, state, event, ledger, "DESIRED_RETURNED_TO_ACTIVE_PRICE", desired)
            return
        order.stale_book_count += 1
        if state.pending is None:
            pending = _PendingRequote(
                event, event.monotonic_ns + scenario["requote_latency_ms"] * 1_000_000,
                desired, event,
            )
            order.pending_episodes.append(pending)
            state.pending, state.state = pending, "REQUOTE_PENDING"
            ledger.append({
                **_context(scenario, order, event, "REQUOTE_REQUEST", pending, desired),
                "reason": "DESIRED_PRICE_CHANGED",
            })
        elif desired != state.pending.target:
            previous_target = state.pending.target
            state.pending.target, state.pending.target_book = desired, event
            state.pending.updates += 1
            ledger.append({
                **_context(scenario, order, event, "REQUOTE_TARGET_UPDATE", state.pending, desired),
                "previous_pending_target_price_decimal": str(previous_target),
                "reason": "LATEST_DESIRED_TARGET_WINS",
            })
        return
    target = Decimal(str(scenario["order_notional"])) / desired
    relation = v1.placement_relation(desired, event, side)
    order = _LogicalOrder(
        f"{event.symbol}:v2-R1:{scenario['tick_mode']}:{scenario['distance_bps']}:"
        f"{scenario['rearm_delay_ms']}:{scenario['requote_latency_ms']}:{side}:{len(state.orders) + 1}",
        side, desired, desired, target, target, event, relation,
        [_Revision(0, desired, event, relation)],
    )
    state.orders.append(order)
    state.current, state.state = order, "ACTIVE"
    ledger.append({
        **_context(scenario, order, event, "PLACE", desired=desired),
        "source_book_file_index": event.file_index,
        "target_notional": scenario["order_notional"],
    })


def _on_trade(scenario, side, state, event, book, ledger):
    order = state.current
    if state.state not in ("ACTIVE", "REQUOTE_PENDING"):
        if state.cooldown_until is not None and event.wall_ms >= state.cooldown_until:
            state.state = "WAITING_FOR_BOOK"
        if order:
            state.ignored[order.relation] += 1
        else:
            state.unassigned_ignored += 1
        return
    revision = order.revisions[-1]
    if (event.file_index < revision.started.file_index
            or (event.file_index == revision.started.file_index and revision.started_phase != "BEFORE")
            or event.wall_ms < revision.started.wall_ms
            or event.monotonic_ns < revision.started.monotonic_ns):
        return
    if event.generation != order.placed.generation:
        raise ValueError("resting order/trade generation mismatch: no recovery policy in v1")
    price = Decimal(str(event.price))
    if (side == "BID" and price > order.quote) or (side == "ASK" and price < order.quote):
        return
    applied = min(Decimal(str(event.quantity)), order.remaining)
    order.remaining -= applied
    complete = order.remaining <= order.target * v1.COMPLETION_RELATIVE_TOLERANCE
    causal = v1._causal_book(book, event)
    mid = book.mid if causal else None
    desired = v1.quote_price(mid, scenario["distance_bps"], side, scenario["tick"]) if causal else None
    displacement = abs(order.quote - desired) if desired is not None else None
    stale_bps = float(displacement / Decimal(str(mid)) * 10000) if causal else None
    half_spread = (Decimal(str(book.ask)) - Decimal(str(book.bid))) / 2 if causal else None
    stale_fraction = float(displacement / half_spread) if half_spread is not None and half_spread > 0 else None
    pending = state.pending
    edge = entry_edge_bps(float(order.quote), mid, side)
    fill = {
        **_context(scenario, order, event, "FILL", pending, desired),
        "fill_label": "QUEUE_FREE_PLAUSIBLE_FILL",
        "public_trade_id": event.trade_id, "trade_file_index": event.file_index,
        "simulated_fill_price": float(order.quote),
        "trade_price": event.price, "trade_base_quantity": event.quantity,
        "filled_base_quantity": float(applied),
        "simulated_filled_notional": float(applied * order.quote),
        "remaining_base_quantity_after_fill": float(order.remaining),
        "filled_base_quantity_decimal": str(applied),
        "remaining_base_quantity_after_fill_decimal": str(order.remaining),
        "simulated_filled_notional_decimal": str(applied * order.quote),
        "partial_or_complete": "COMPLETE" if complete else "PARTIAL",
        "quote_placed_wall_clock_ms": order.placed.wall_ms,
        "quote_placed_monotonic_ns": order.placed.monotonic_ns,
        "quote_placed_file_index": order.placed.file_index,
        "revision_started_wall_clock_ms": revision.started.wall_ms,
        "revision_started_monotonic_ns": revision.started.monotonic_ns,
        "revision_started_phase": revision.started_phase,
        "order_age_ms": (event.monotonic_ns - order.placed.monotonic_ns) / 1_000_000,
        "revision_age_ms": (event.monotonic_ns - revision.started.monotonic_ns) / 1_000_000,
        "active_quote_age_at_fill_ms": (event.monotonic_ns - revision.started.monotonic_ns) / 1_000_000,
        "pending_age_at_fill_ms": (event.monotonic_ns - pending.started.monotonic_ns) / 1_000_000 if pending else None,
        "stale_displacement_bps_at_fill": stale_bps,
        "stale_fraction_of_half_spread_at_fill": stale_fraction,
        "pre_fill_mid": mid, "placement_distance_bps": scenario["distance_bps"],
        "placement_entry_edge_bps": entry_edge_bps(float(order.initial_quote), order.placed.mid, side),
        "entry_edge_bps": edge, "effective_quote_distance_bps_at_fill": edge,
    }
    order.fills.append(fill)
    ledger.append(fill)
    if complete:
        if state.pending is not None:
            _cancel_pending(scenario, state, event, ledger, "LOGICAL_ORDER_COMPLETED", desired)
        order.completed, order.completion_time = True, event.wall_ms
        revision.ended = event
        state.state = "COOLDOWN"
        state.cooldown_until = event.wall_ms + scenario["rearm_delay_ms"]
        state.full_fill_index, state.full_fill_monotonic_ns = event.file_index, event.monotonic_ns


def _fill_metrics(orders, ignored, end_event, unassigned_ignored=0):
    metrics = r0._fill_metrics(orders, ignored, end_event, unassigned_ignored)
    episodes = [episode for order in orders for episode in order.pending_episodes]
    closed = [episode for episode in episodes if episode.ended is not None]
    observed_ages = [(episode.ended or end_event).monotonic_ns - episode.started.monotonic_ns
                     for episode in episodes]
    closed_ages = [episode.ended.monotonic_ns - episode.started.monotonic_ns for episode in closed]
    fills = [fill for order in orders for fill in order.fills]
    metrics.update({
        "fill_event_count": len(fills),
        "requote_request_count": len(episodes),
        "effective_replacement_count": sum(episode.reason == "EFFECTIVE" for episode in episodes),
        "cancelled_pending_requote_count": sum(episode.reason in (
            "DESIRED_RETURNED_TO_ACTIVE_PRICE", "LOGICAL_ORDER_COMPLETED"
        ) for episode in episodes),
        "pending_target_update_count": sum(episode.updates for episode in episodes),
        "pending_requotes_completed_by_fill_before_activation_count": sum(
            episode.reason == "LOGICAL_ORDER_COMPLETED" for episode in episodes
        ),
        "pending_return_to_active_cancellation_count": sum(
            episode.reason == "DESIRED_RETURNED_TO_ACTIVE_PRICE" for episode in episodes
        ),
        "pending_requotes_at_end": len(episodes) - len(closed),
        "pending_requote_lifetime_ms": v1.distribution([age / 1_000_000 for age in observed_ages]),
        "closed_pending_requote_lifetime_ms": v1.distribution([age / 1_000_000 for age in closed_ages]),
        "actual_stale_duration_ms": v1.distribution([age / 1_000_000 for age in closed_ages]),
        "right_censored_pending_requote_count": len(episodes) - len(closed),
        "active_quote_stale_book_count": sum(order.stale_book_count for order in orders),
        "active_quote_age_at_fill_ms": v1.distribution([fill["active_quote_age_at_fill_ms"] for fill in fills]),
        "pending_age_at_fill_ms": v1.distribution([fill["pending_age_at_fill_ms"] for fill in fills]),
        "stale_displacement_bps_at_fill": v1.distribution([fill["stale_displacement_bps_at_fill"] for fill in fills]),
        "stale_fraction_of_half_spread_at_fill": v1.distribution([fill["stale_fraction_of_half_spread_at_fill"] for fill in fills]),
    })
    for horizon in (1, 5):
        values = [fill[f"post_fill_move_{horizon}s_bps"] for fill in fills
                  if fill[f"post_fill_move_{horizon}s_bps"] is not None]
        metrics[f"negative_post_fill_move_{horizon}s_ratio"] = negative_ratio(values)
        metrics[f"valid_post_fill_move_{horizon}s_samples"] = len(values)
    return metrics


def _comparison_key(scenario, side):
    return (scenario["symbol"], scenario["tick_mode"], scenario["distance_bps"], scenario["rearm_delay_ms"], side)


def analyze_events(events: list[CaptureEvent], config: AnalyzerConfig, validation: dict, metadata: dict):
    """Return a deterministic report/journal; future markouts never affect execution."""
    with localcontext(Context(prec=50)):
        return _analyze_events(events, config, validation, metadata)


def _analyze_events(events, config, validation, metadata):
    if any(b.file_index <= a.file_index for a, b in zip(events, events[1:])):
        raise ValueError("events must retain strictly increasing recorder file order")
    last_times = {}
    for event in events:
        if event.kind not in ("MARKET_BOOK", "MARKET_TRADE"):
            continue
        previous = last_times.get(event.symbol)
        if previous and (event.wall_ms < previous[0] or event.monotonic_ns < previous[1]):
            raise ValueError("receive clock regressed; do not reorder events")
        last_times[event.symbol] = event.wall_ms, event.monotonic_ns
    ticks = dict(config.tick_sizes)
    audit, location, cadence, upper = v1._audit(events, config.symbols, ticks)
    scenarios = []
    for symbol in config.symbols:
        modes = [("CONTINUOUS", None)] + ([("USER_SUPPLIED", ticks[symbol])] if symbol in ticks else [])
        for mode, tick in modes:
            for distance in config.distances_bps:
                for delay in config.rearm_delays_ms:
                    for latency in config.requote_latencies_ms:
                        scenarios.append({
                            "symbol": symbol, "tick_mode": mode, "distance_bps": distance,
                            "rearm_delay_ms": delay, "requote_latency_ms": latency,
                            "tick": tick, "order_notional": config.order_notional,
                            "states": {side: _SideState() for side in SIDES},
                        })
    by_symbol = defaultdict(list)
    for scenario in scenarios:
        by_symbol[scenario["symbol"]].append(scenario)
    ledger, latest, last_event, books_by_symbol = [], {}, {}, defaultdict(list)
    for event in events:
        last_event[event.symbol] = event
        if event.kind in ("MARKET_BOOK", "INVALID_BOOK"):
            latest[event.symbol] = event if event.kind == "MARKET_BOOK" else None
        if event.kind == "MARKET_BOOK":
            books_by_symbol[event.symbol].append(event)
        if event.kind not in ("MARKET_BOOK", "MARKET_TRADE"):
            continue
        for scenario in by_symbol[event.symbol]:
            for state in scenario["states"].values():
                if state.pending is not None and event.monotonic_ns > state.pending.deadline_ns:
                    _activate_pending(scenario, state, event, "BEFORE", ledger)
            for side, state in scenario["states"].items():
                if event.kind == "MARKET_BOOK":
                    _on_book(scenario, side, state, event, ledger)
                elif event.side == ("SELL" if side == "BID" else "BUY"):
                    _on_trade(scenario, side, state, event, latest.get(event.symbol), ledger)
            for state in scenario["states"].values():
                if state.pending is not None and event.monotonic_ns == state.pending.deadline_ns:
                    _activate_pending(scenario, state, event, "AFTER", ledger)
    v1._add_markouts([row for row in ledger if row["event_type"] == "FILL"], events, config.symbols)
    zero_fill_indices = {}
    for scenario in scenarios:
        if scenario["requote_latency_ms"] == 0:
            for side, state in scenario["states"].items():
                zero_fill_indices[_comparison_key(scenario, side)] = {fill["trade_file_index"]
                                                                    for order in state.orders for fill in order.fills}
    results, signatures = [], {}
    for scenario in scenarios:
        result = {key: scenario[key] for key in ("symbol", "tick_mode", "distance_bps", "rearm_delay_ms", "requote_latency_ms")}
        symbol, end_event = scenario["symbol"], last_event.get(scenario["symbol"])
        books = books_by_symbol[symbol]
        result["observation_window_seconds"] = (books[-1].wall_ms - books[0].wall_ms) / 1000 if books else None
        result["monotonic_observation_window_seconds"] = (books[-1].monotonic_ns - books[0].monotonic_ns) / 1_000_000_000 if books else None
        sides = {}
        for side, state in scenario["states"].items():
            sides[side] = {
                relation: _fill_metrics([order for order in state.orders if order.relation == relation], state.ignored[relation], end_event)
                for relation in RELATIONS
            }
            sides[side]["ALL"] = _fill_metrics(state.orders, sum(state.ignored.values()), end_event, state.unassigned_ignored)
            sides[side]["unassigned_ignored_waiting_for_initial_book"] = state.unassigned_ignored
            sides[side]["end_state"] = state.state
            fills = [fill for order in state.orders for fill in order.fills]
            baseline = zero_fill_indices[_comparison_key(scenario, side)]
            actual = {fill["trade_file_index"] for fill in fills}
            sides[side]["fill_event_comparison_vs_r0"] = {
                "comparison": "same public trade file indices; not matched logical orders or profitability",
                "r0_fill_event_count": len(baseline), "r1_fill_event_count": len(actual),
                "shared_fill_event_count": len(actual & baseline),
                "r0_only_fill_event_count": len(baseline - actual),
                "r1_only_fill_event_count": len(actual - baseline),
            }
            for fill in fills:
                fill["r0_fills_same_public_trade"] = fill["trade_file_index"] in baseline
        result["sides"] = sides
        orders = [order for state in scenario["states"].values() for order in state.orders]
        result["combined"] = {
            relation: _fill_metrics(
                [order for order in orders if relation == "ALL" or order.relation == relation],
                sum(sum(state.ignored.values()) if relation == "ALL" else state.ignored[relation]
                    for state in scenario["states"].values()), end_event,
                sum(state.unassigned_ignored for state in scenario["states"].values()) if relation == "ALL" else 0,
            ) for relation in (*RELATIONS, "ALL")
        }
        bid, ask = sides["BID"]["ALL"], sides["ASK"]["ALL"]
        result["bid_quote_replacement_count"], result["ask_quote_replacement_count"] = bid["quote_replacement_count"], ask["quote_replacement_count"]
        result["quote_replacement_count"] = bid["quote_replacement_count"] + ask["quote_replacement_count"]
        result["net_filled_base_bid_minus_ask"] = {
            "label": "ONE_SIDEDNESS_DIAGNOSTIC_ONLY_NO_INVENTORY",
            "base_quantity": bid["total_filled_base"] - ask["total_filled_base"],
            "signed_filled_notional": bid["total_simulated_filled_notional"] - ask["total_simulated_filled_notional"],
        }
        results.append(result)
        signatures[(symbol, scenario["tick_mode"], scenario["distance_bps"], scenario["requote_latency_ms"], scenario["rearm_delay_ms"])] = [
            result["combined"],
            [[(order.placed.file_index, str(order.initial_quote), str(order.target), str(order.remaining),
               [(revision.started.file_index, revision.started_phase, str(revision.quote)) for revision in order.revisions],
               [(episode.started.file_index, episode.deadline_ns, str(episode.target),
                 episode.ended.file_index if episode.ended else None, episode.ended_phase, episode.reason)
                for episode in order.pending_episodes],
               [(fill["trade_file_index"], fill["revision_number"], fill["filled_base_quantity_decimal"]) for fill in order.fills])
              for order in state.orders] for state in scenario["states"].values()],
        ]
    identical = []
    for symbol in config.symbols:
        for mode in ("CONTINUOUS", "USER_SUPPLIED"):
            for distance in config.distances_bps:
                for latency in config.requote_latencies_ms:
                    for first, second in combinations(config.rearm_delays_ms, 2):
                        key = symbol, mode, distance, latency
                        if (*key, first) in signatures and signatures[(*key, first)] == signatures[(*key, second)]:
                            identical.append({"symbol": symbol, "tick_mode": mode, "distance_bps": distance,
                                              "requote_latency_ms": latency, "delays_ms": [first, second]})
    report = {
        "metadata": {**metadata, "analyzer": "QUOTE_DISTANCE_FILL_PROXY_V2_R1"},
        "capture_validation": validation,
        "configuration": {
            "symbols": list(config.symbols), "order_notional": config.order_notional,
            "distances_bps": list(config.distances_bps), "rearm_delays_ms": list(config.rearm_delays_ms),
            "requote_latencies_ms": list(config.requote_latencies_ms),
            "tick_sizes": {symbol: str(tick) for symbol, tick in config.tick_sizes},
            "tick_modes": ["CONTINUOUS"] + (["USER_SUPPLIED"] if ticks else []),
            "tick_policy": "CONTINUOUS separate; USER_SUPPLIED only for mapped symbols; same outward rounding as v1/R0",
            "completion_relative_tolerance": str(v1.COMPLETION_RELATIVE_TOLERANCE),
            "replacement_model": "FIXED_LATENCY_CAUSAL_REQUOTE_SENSITIVITY",
            "baseline": "not calibrated, optimized, realistic execution or economic-edge evidence",
            "deadline": "request monotonic_ns + latency_ms * 1000000; latest target wins without resetting deadline",
            "activation": "same-symbol valid MARKET_BOOK/MARKET_TRADE; BEFORE if overdue; AFTER first exact-deadline event",
            "invalid_book": "clears causal mid; never requests, updates, cancels or activates pending replacement",
            "clock": "monotonic receive latency/ages; unchanged local wall receive cooldown/markouts; exchange time evidence only",
            "markout_lookup": "first valid book at/after local receive + horizon, no interpolation, max lag 0.25 s",
            "markout_horizons_seconds": [1, 5],
            "primary_adverse_selection_metrics": ["post_fill_move_1s_bps", "post_fill_move_5s_bps"],
            "stale_displacement": "absolute active minus causal desired price / causal mid * 10000; half-spread fraction absolute",
            "actual_stale_duration": "closed observed pending episode age through activation/cancellation/fill boundary; no continuous market inference",
            "pending_lifetime": "includes open episodes right-censored at last analyzed symbol event; closed subset separate",
            "active_quote_age": "age of current active revision; logical cycle age remains separately reported",
            "placement_relation": "initial logical placement; current revision placement relation in journal",
            "fill_fraction": "filled notional / initial target notional; may exceed 1 without replenishing base",
            "fill_survival": "paired public trade file-index overlap with equivalent L=0; logical cycles may diverge",
        },
        "original_fill_proxy_audit": audit, "trade_location_distribution": location,
        "trade_arrival_cadence": cadence, "crossing_opportunity_upper_bound": upper,
        "stateful_queue_free_proxy": {"scenarios": results, "identical_rearm_scenario_pairs": identical},
        "limitations": [line for line in v1.LIMITATIONS if not line.startswith("Quotes stay fixed")] + [
            "Fixed requote latency is a sensitivity experiment; no calibrated latency, queue ahead, ACK or cancel-race model.",
            "Historical inside-spread fills are counterfactual upper bounds; our improved touch could change the public trades.",
            "Gross markout is not economic edge. Post-fill movement is the primary adverse-selection diagnostic.",
        ],
        "warnings": [
            "Open revisions/pending episodes are right-censored; no deadlines are flushed beyond eligible recorder checkpoints.",
            "Invalid books do not activate overdue pending replacements; waits can exceed the latency setting.",
            "The first exact-deadline event is market-first; subsequent tied events see the newly active quote.",
            "Repeated residual transfers are activity, not new exposure. Completion tolerance residual is never booked as fill.",
            "Decimal journal strings retain economic arithmetic; JSON numbers are float presentation.",
        ],
    }
    for symbol in config.symbols:
        books = books_by_symbol[symbol]
        if len(books) > 1:
            difference = books[-1].wall_ms - books[0].wall_ms - (books[-1].monotonic_ns - books[0].monotonic_ns) / 1_000_000
            if difference:
                report["warnings"].append(f"{symbol}: receive wall vs monotonic window difference {difference:.6f} ms. "
                                          "Latency uses monotonic; cooldown/markouts retain wall receive time.")
    return report, ledger


def markdown_report(report):
    zero = {**report, "stateful_queue_free_proxy": {
        "scenarios": [scenario for scenario in report["stateful_queue_free_proxy"]["scenarios"] if scenario["requote_latency_ms"] == 0],
        "identical_rearm_scenario_pairs": [pair for pair in report["stateful_queue_free_proxy"]["identical_rearm_scenario_pairs"]
                                           if pair["requote_latency_ms"] == 0],
    }}
    _, legacy = v1.markdown_report(zero).split("\n", 1)
    lines = [
        "# Quote-distance / fill-proxy analyzer v2-R1", "",
        "Fixed requote-latency sensitivity. No latency ranking, calibrated execution, profitability or edge claim.",
        "Primary adverse-selection diagnostics: post_fill_move_1s_bps and post_fill_move_5s_bps.",
        "Gross markout remains a compatibility diagnostic; inside-spread fills are counterfactual upper bounds.", "",
        "## Compatibility tables: L=0 only", "", legacy.rstrip(), "",
        "## Fixed-latency paired scenarios: full grid, BID/ASK separate", "",
        "| Symbol | Mode | d bps | Rearm ms | L ms | Side | Fills | Requests/effective/cancelled/updates | Post-fill 1s p50/p99 (n) | Post-fill 5s p50/p99 (n) | Stale bps p50/p99 | Pending age p50 ms | Shared/R0-only/R1-only fill events |",
        "|---|---|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    def fmt(value):
        return "n/a" if value is None else f"{value:.3f}"
    for scenario in report["stateful_queue_free_proxy"]["scenarios"]:
        for side in SIDES:
            metrics = scenario["sides"][side]["ALL"]
            first, fifth = metrics["post_fill_move_1s_bps"], metrics["post_fill_move_5s_bps"]
            stale = metrics["stale_displacement_bps_at_fill"]
            comparison = scenario["sides"][side]["fill_event_comparison_vs_r0"]
            lines.append(
                f"| {scenario['symbol']} | {scenario['tick_mode']} | {scenario['distance_bps']} | "
                f"{scenario['rearm_delay_ms']} | {scenario['requote_latency_ms']} | {side} | {metrics['fill_event_count']} | "
                f"{metrics['requote_request_count']}/{metrics['effective_replacement_count']}/"
                f"{metrics['cancelled_pending_requote_count']}/{metrics['pending_target_update_count']} | "
                f"{fmt(first['p50'])}/{fmt(first['p99'])} ({first['count']}) | "
                f"{fmt(fifth['p50'])}/{fmt(fifth['p99'])} ({fifth['count']}) | "
                f"{fmt(stale['p50'])}/{fmt(stale['p99'])} | {fmt(metrics['pending_age_at_fill_ms']['p50'])} | "
                f"{comparison['shared_fill_event_count']}/{comparison['r0_only_fill_event_count']}/{comparison['r1_only_fill_event_count']} |"
            )
    return "\n".join(lines) + "\n"


def write_outputs(report, ledger, output_json: Path, output_md: Path, output_ledger: Path):
    for path in (output_json, output_md, output_ledger):
        path.parent.mkdir(parents=True, exist_ok=True)
    with output_ledger.open("w", encoding="utf-8", newline="\n") as stream:
        for row in ledger:
            stream.write(json.dumps(row, sort_keys=True, allow_nan=False) + "\n")
    report["ledger"] = {
        "path": str(output_ledger.resolve()), "row_count": len(ledger),
        "sha256": v1.sha256_file(output_ledger), "event_types": list(JOURNAL_EVENTS),
        "fill_row_count": sum(row["event_type"] == "FILL" for row in ledger),
    }
    output_json.write_text(json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    output_md.write_text(markdown_report(report), encoding="utf-8", newline="\n")
