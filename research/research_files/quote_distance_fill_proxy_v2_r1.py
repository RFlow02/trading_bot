"""Decision-holdoff sensitivity, separate from frozen v1 and R0.

Pending deadlines use local monotonic receive time. Each symbol's valid book or
trade is an eligible checkpoint: activate BEFORE if strictly overdue, AFTER the
first event exactly at deadline. INVALID_BOOK never activates a replacement.
The old quote stays fillable until that transition. Execution latency is zero;
the compatible requote_latency_ms field denotes DECISION_HOLDOFF, not a submitted
exchange request. No Paper or QuoteEngine.
"""

from array import array
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from decimal import Context, Decimal, localcontext
from itertools import combinations
import json
from pathlib import Path
from tempfile import TemporaryFile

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
JOURNAL_MODES = ("full", "fills", "none")


def _encoded_signature(value):
    # Exact, unambiguous comparison bytes, not a probabilistic history hash.
    return (json.dumps(value, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")


class _Journal:
    """Retain fills for frozen post-run diagnostics; stream other rows to disk.

    FULL uses a private disk spool with ordinal placeholders for fills. The final
    sequential pass substitutes the completed fill rows without changing JSONL
    schema/order. FILLS/NONE need no spool. Small-test materialization is opt-in.
    """

    def __init__(self, mode="full", *, materialize=False):
        if mode not in JOURNAL_MODES:
            raise ValueError(f"journal_mode must be one of {JOURNAL_MODES}")
        self.mode = mode
        self.rows = [] if materialize else None
        self.fills = []
        self.counts = Counter()
        self.spool = (TemporaryFile(mode="w+t", encoding="utf-8", newline="\n")
                      if mode == "full" and not materialize else None)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        if self.spool is not None:
            self.spool.close()

    def append(self, row):
        kind = row["event_type"]
        self.counts[kind] += 1
        if kind == "FILL":
            ordinal = len(self.fills)
            self.fills.append(row)
        if self.rows is not None:
            self.rows.append(row)
        elif self.spool is not None:
            value = ordinal if kind == "FILL" else row
            self.spool.write(json.dumps(value, sort_keys=True, allow_nan=False) + "\n")

    def persist(self, path):
        if self.mode == "none":
            return _journal_metadata(self.counts, self.mode)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8", newline="\n") as output:
            if self.spool is not None:
                self.spool.seek(0)
                for line in self.spool:
                    if not line.startswith("{"):
                        line = json.dumps(self.fills[int(line)], sort_keys=True, allow_nan=False) + "\n"
                    output.write(line)
            else:
                rows = self.rows if self.mode == "full" else self.fills
                for row in rows:
                    output.write(json.dumps(row, sort_keys=True, allow_nan=False) + "\n")
        return _journal_metadata(self.counts, self.mode, path)


def _journal_metadata(counts, mode, path=None):
    total = sum(counts.values())
    persisted = (total if mode == "full" else counts["FILL"]) if path is not None else 0
    return {
        "mode": mode, "content": {"full": "FULL_LIFECYCLE", "fills": "FILLS_ONLY", "none": "NONE"}[mode],
        "path": str(path.resolve()) if path is not None else None,
        "sha256": v1.sha256_file(path) if path is not None else None,
        "persisted_row_count": persisted, "full_lifecycle_event_count": total,
        "fill_event_count": counts["FILL"],
        "event_counts": {kind: counts[kind] for kind in JOURNAL_EVENTS},
    }


@dataclass(frozen=True)
class AnalyzerConfig(r0.AnalyzerConfig):
    """Frozen R0 axes plus DECISION_HOLDOFF; retain the serialized latency name."""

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
class _LogicalOrder:
    order_id: str
    side: str
    quote: Decimal
    initial_quote: Decimal
    target: Decimal
    remaining: Decimal
    placed: CaptureEvent
    relation: str
    revisions: list[_Revision]
    fills: list[dict] = field(default_factory=list)
    completed: bool = False
    completion_time: int | None = None
    # One current revision/pending; histories retain only exact metric samples
    # and compact comparison bytes. No lifecycle dictionaries or event history.
    pending_episode: _PendingRequote | None = None
    requote_requests: int = 0
    target_updates: int = 0
    pending_reasons: Counter = field(default_factory=Counter)
    closed_revision_lifetimes: array = field(default_factory=lambda: array("d"))
    closed_pending_lifetimes: array = field(default_factory=lambda: array("d"))
    transferred_quantities: list[Decimal] = field(default_factory=list)
    revision_signature: bytearray = field(default_factory=bytearray)
    pending_signature: bytearray = field(default_factory=bytearray)
    stale_book_count: int = 0


@dataclass
class _SideState(r0._SideState):
    current: _LogicalOrder | None = None
    orders: list[_LogicalOrder] = field(default_factory=list)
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
    _close_pending(state.current, pending)
    state.pending = None
    state.state = "ACTIVE"


def _activate_pending(scenario, state, event, phase, ledger):
    """An internal transition at an observed checkpoint, never a made-up book."""
    order, pending = state.current, state.pending
    previous = order.revisions[-1]
    previous.ended = event
    order.quote = pending.target
    order.closed_revision_lifetimes.append((event.monotonic_ns - previous.started.monotonic_ns) / 1_000_000)
    order.revisions[:] = [_Revision(
        previous.number + 1, pending.target, event,
        v1.placement_relation(pending.target, pending.target_book, order.side),
        started_phase=phase,
    )]
    order.revision_signature.extend(_encoded_signature((event.file_index, phase, str(pending.target))))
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
    order.transferred_quantities.append(order.remaining)
    ledger.append(replacement)
    _close_pending(order, pending)
    state.pending, state.state = None, "ACTIVE"


def _pending_signature(pending):
    return _encoded_signature((pending.started.file_index, pending.deadline_ns, str(pending.target),
                               pending.ended.file_index if pending.ended else None,
                               pending.ended_phase, pending.reason))


def _close_pending(order, pending):
    order.closed_pending_lifetimes.append((pending.ended.monotonic_ns - pending.started.monotonic_ns) / 1_000_000)
    order.pending_reasons[pending.reason] += 1
    order.pending_signature.extend(_pending_signature(pending))
    order.pending_episode = None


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
            order.pending_episode = pending
            order.requote_requests += 1
            state.pending, state.state = pending, "REQUOTE_PENDING"
            ledger.append({
                **_context(scenario, order, event, "REQUOTE_REQUEST", pending, desired),
                "reason": "DESIRED_PRICE_CHANGED",
            })
        elif desired != state.pending.target:
            previous_target = state.pending.target
            state.pending.target, state.pending.target_book = desired, event
            state.pending.updates += 1
            order.target_updates += 1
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
    order.revision_signature.extend(_encoded_signature((event.file_index, "AFTER", str(desired))))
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
    metrics = v1._fill_metrics([replace(order, quote=order.initial_quote) for order in orders],
                               ignored, unassigned_ignored)
    fills = [fill for order in orders for fill in order.fills]
    lifetimes, closed_lifetimes, pending_ages, closed_ages = [], [], [], []
    for order in orders:
        lifetimes.extend(order.closed_revision_lifetimes)
        closed_lifetimes.extend(order.closed_revision_lifetimes)
        revision = order.revisions[-1]
        age = ((revision.ended or end_event).monotonic_ns - revision.started.monotonic_ns) / 1_000_000
        lifetimes.append(age)
        if revision.ended is not None:
            closed_lifetimes.append(age)
        pending_ages.extend(order.closed_pending_lifetimes)
        closed_ages.extend(order.closed_pending_lifetimes)
        if order.pending_episode is not None:
            pending_ages.append((end_event.monotonic_ns - order.pending_episode.started.monotonic_ns) / 1_000_000)
    quantities = [quantity for order in orders for quantity in order.transferred_quantities]
    # Preserve the old order-by-order Decimal summation order, including rounding.
    transferred = sum(quantities, Decimal(0))
    reasons = Counter()
    for order in orders:
        reasons.update(order.pending_reasons)
    requests = sum(order.requote_requests for order in orders)
    open_count = sum(order.pending_episode is not None for order in orders)
    metrics.update({
        "logical_orders_placed": len(orders),
        "complete_logical_orders": sum(order.completed for order in orders),
        "incomplete_logical_orders_at_end": sum(not order.completed for order in orders),
        "quote_replacement_count": len(quantities),
        "replacements_per_logical_order": v1.distribution([len(order.transferred_quantities) for order in orders]),
        "quote_revision_lifetime_ms": v1.distribution(lifetimes),
        "closed_quote_revision_lifetime_ms": v1.distribution(closed_lifetimes),
        "right_censored_revision_count": len(lifetimes) - len(closed_lifetimes),
        "logical_order_age_at_fill_ms": v1.distribution([fill["order_age_ms"] for fill in fills]),
        "current_revision_age_at_fill_ms": v1.distribution([fill["revision_age_ms"] for fill in fills]),
        "residual_base_transferred_during_replacement": v1.distribution([float(quantity) for quantity in quantities]),
        "total_base_transferred_through_replacements": float(transferred),
        "total_base_transferred_through_replacements_decimal": str(transferred),
        "effective_quote_distance_bps_at_fill": v1.distribution([fill["effective_quote_distance_bps_at_fill"] for fill in fills]),
        "fill_event_count": len(fills),
        "requote_request_count": requests,
        "effective_replacement_count": reasons["EFFECTIVE"],
        "cancelled_pending_requote_count": reasons["DESIRED_RETURNED_TO_ACTIVE_PRICE"] + reasons["LOGICAL_ORDER_COMPLETED"],
        "pending_target_update_count": sum(order.target_updates for order in orders),
        "pending_requotes_completed_by_fill_before_activation_count": reasons["LOGICAL_ORDER_COMPLETED"],
        "pending_return_to_active_cancellation_count": reasons["DESIRED_RETURNED_TO_ACTIVE_PRICE"],
        "pending_requotes_at_end": open_count,
        "pending_requote_lifetime_ms": v1.distribution(pending_ages),
        "closed_pending_requote_lifetime_ms": v1.distribution(closed_ages),
        "actual_stale_duration_ms": v1.distribution(closed_ages),
        "right_censored_pending_requote_count": open_count,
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
    """Small-input compatibility path returning the complete in-memory journal.

    CLI/large captures use analyze_events_to_outputs instead. Both paths execute
    the same transitions and exact metrics; only journal persistence differs.
    """
    with _Journal(materialize=True) as journal, localcontext(Context(prec=50)):
        report = _analyze_events(events, config, validation, metadata, journal)
        return report, journal.rows


def _analyze_events(events, config, validation, metadata, journal):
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
    ledger = journal
    latest, last_event, books_by_symbol = {}, {}, defaultdict(list)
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
    v1._add_markouts(journal.fills, events, config.symbols)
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
        for order in orders:
            if order.pending_episode is not None:
                order.pending_signature.extend(_pending_signature(order.pending_episode))
        signatures[(symbol, scenario["tick_mode"], scenario["distance_bps"], scenario["requote_latency_ms"], scenario["rearm_delay_ms"])] = [
            result["combined"],
            [[(order.placed.file_index, str(order.initial_quote), str(order.target), str(order.remaining),
               order.revision_signature, order.pending_signature,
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
        "metadata": {**metadata, "analyzer": "QUOTE_DISTANCE_FILL_PROXY_V2_R1", "journal_mode": journal.mode},
        "journal": _journal_metadata(journal.counts, journal.mode),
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
            "timing_semantics": "DECISION_HOLDOFF",
            "decision_holdoff_grid_ms": list(config.requote_latencies_ms),
            "execution_latency_ms": 0,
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
            "requote_latency_ms is DECISION_HOLDOFF; execution latency is zero. No request is submitted during holdoff.",
            "Latest target can change before submission; this is optimistic relative to real in-flight cancel/replace.",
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
    return report


def markdown_report(report):
    zero = {**report, "stateful_queue_free_proxy": {
        "scenarios": [scenario for scenario in report["stateful_queue_free_proxy"]["scenarios"] if scenario["requote_latency_ms"] == 0],
        "identical_rearm_scenario_pairs": [pair for pair in report["stateful_queue_free_proxy"]["identical_rearm_scenario_pairs"]
                                           if pair["requote_latency_ms"] == 0],
    }}
    _, legacy = v1.markdown_report(zero).split("\n", 1)
    lines = [
        "# Quote-distance / fill-proxy analyzer v2-R1", "",
        "DECISION_HOLDOFF sensitivity; requote_latency_ms is the compatible field name. Execution latency = 0.",
        "Latest target wins before any exchange request is considered submitted; no calibrated execution or edge claim.",
        "Primary adverse-selection diagnostics: post_fill_move_1s_bps and post_fill_move_5s_bps.",
        "Gross markout remains a compatibility diagnostic; inside-spread fills are counterfactual upper bounds.", "",
        "## Compatibility tables: L=0 only", "", legacy.rstrip(), "",
        "## Decision-holdoff paired scenarios: full grid, BID/ASK separate", "",
        "| Symbol | Mode | d bps | Rearm ms | H ms | Side | Fills | Requests/effective/cancelled/updates | Post-fill 1s p50/p99 (n) | Post-fill 5s p50/p99 (n) | Stale bps p50/p99 | Pending age p50 ms | Shared/R0-only/R1-only fill events |",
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


def _write_reports(report, journal, output_json, output_md):
    report["metadata"]["journal_mode"] = journal["mode"]
    report["journal"] = journal
    # Retain the legacy ledger fields; their counts describe persisted rows only.
    report["ledger"] = {
        "path": journal["path"], "row_count": journal["persisted_row_count"],
        "sha256": journal["sha256"],
        "event_types": list(JOURNAL_EVENTS) if journal["mode"] == "full" else (["FILL"] if journal["mode"] == "fills" else []),
        "fill_row_count": journal["fill_event_count"] if journal["mode"] != "none" else 0,
    }
    for path in (output_json, output_md):
        path.parent.mkdir(parents=True, exist_ok=True)
    with output_json.open("w", encoding="utf-8", newline="\n") as stream:
        json.dump(report, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")
    output_md.write_text(markdown_report(report), encoding="utf-8", newline="\n")


def write_outputs(report, ledger, output_json: Path, output_md: Path, output_ledger: Path, *, journal_mode="full"):
    """Compatibility writer for materialized small-test journals; FULL by default."""
    if journal_mode not in JOURNAL_MODES:
        raise ValueError(f"journal_mode must be one of {JOURNAL_MODES}")
    counts = Counter(row["event_type"] for row in ledger)
    if journal_mode != "none":
        output_ledger.parent.mkdir(parents=True, exist_ok=True)
        with output_ledger.open("w", encoding="utf-8", newline="\n") as stream:
            for row in ledger:
                if journal_mode == "full" or row["event_type"] == "FILL":
                    stream.write(json.dumps(row, sort_keys=True, allow_nan=False) + "\n")
    journal = _journal_metadata(counts, journal_mode, output_ledger if journal_mode != "none" else None)
    _write_reports(report, journal, output_json, output_md)


def analyze_events_to_outputs(events: list[CaptureEvent], config: AnalyzerConfig, validation: dict, metadata: dict,
                              output_json: Path, output_md: Path, output_ledger: Path, *, journal_mode="full"):
    """Large-input path: exact report plus disk-streamed FULL/FILLS or report-only NONE.

    Returns the report only. It never materializes the full lifecycle list.
    Captured events, fill rows and exact compact distribution/comparison samples
    remain in memory; memory is not constant in input size. NONE creates no journal
    file and leaves an existing file at output_ledger untouched.
    """
    with _Journal(journal_mode) as journal, localcontext(Context(prec=50)):
        report = _analyze_events(events, config, validation, metadata, journal)
        journal_metadata = journal.persist(output_ledger)
        _write_reports(report, journal_metadata, output_json, output_md)
        return report
