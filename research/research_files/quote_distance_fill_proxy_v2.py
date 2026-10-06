"""IDEALIZED CAUSAL REQUOTE BASELINE: queue-free, atomic zero-latency repricing.

Only quote price changes within a logical cycle. Parsing, quote geometry, fills,
completion tolerance, rearm and markout lookup reuse the frozen v1 contracts.
This is offline research, without PaperExchange, QuoteEngine or inventory.
"""

from collections import Counter
from dataclasses import dataclass, field, replace
from decimal import Context, Decimal, localcontext
from itertools import combinations
import json
from pathlib import Path

from pair_selection.selector_files.pair_metrics_updated import entry_edge_bps
from research.research_files import quote_distance_fill_proxy as v1

CaptureEvent = v1.CaptureEvent
DISTANCES_BPS = v1.DISTANCES_BPS
REARM_DELAYS_MS = v1.REARM_DELAYS_MS
SIDES = v1.SIDES
RELATIONS = v1.RELATIONS


@dataclass(frozen=True)
class AnalyzerConfig(v1.AnalyzerConfig):
    """The v1 grids/ticks with the experiment's fixed 10 USDT logical target."""

    def __post_init__(self):
        super().__post_init__()
        if self.order_notional != 10:
            raise ValueError("v2-R0 requires order_notional=10 USDT")


def load_capture(input_path: Path, summary_path: Path, config: AnalyzerConfig):
    """Reuse canonical v1 parsing, validation, count reconciliation and hashes."""
    events, validation, metadata = v1.load_capture(input_path, summary_path, config)
    return events, validation, {**metadata, "analyzer": "QUOTE_DISTANCE_FILL_PROXY_V2_R0"}


@dataclass
class _Revision:
    number: int
    quote: Decimal
    started: CaptureEvent
    relation: str
    ended: CaptureEvent | None = None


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
    replacements: list[dict] = field(default_factory=list)
    completed: bool = False
    completion_time: int | None = None


@dataclass
class _SideState:
    state: str = "WAITING_FOR_BOOK"
    current: _LogicalOrder | None = None
    cooldown_until: int | None = None
    full_fill_index: int = 0
    full_fill_monotonic_ns: int = 0
    orders: list[_LogicalOrder] = field(default_factory=list)
    ignored: Counter = field(default_factory=Counter)
    unassigned_ignored: int = 0


def _ledger_context(scenario, order, event, event_type):
    revision = order.revisions[-1]
    return {
        "event_type": event_type,
        "symbol": event.symbol,
        "tick_mode": scenario["tick_mode"],
        "distance_bps": scenario["distance_bps"],
        "rearm_delay_ms": scenario["rearm_delay_ms"],
        "order_id": order.order_id,
        "logical_order_id": order.order_id,
        "revision_number": revision.number,
        "revision_id": f"{order.order_id}:r{revision.number}",
        "side": order.side,
        "placement_relation": order.relation,
        "revision_placement_relation": revision.relation,
        "event_file_index": event.file_index,
        "local_received_wall_clock_ms": event.wall_ms,
        "local_received_monotonic_ns": event.monotonic_ns,
        "exchange_timestamp_ms": event.exchange_ms,
        "stream_generation": event.generation,
        "book_lineage_id": order.placed.lineage,
        "quote_price": float(order.quote),
        "quote_price_decimal": str(order.quote),
        "target_base_quantity": float(order.target),
        "target_base_quantity_decimal": str(order.target),
        "logical_order_placed_file_index": order.placed.file_index,
        "revision_started_file_index": revision.started.file_index,
    }


def _on_book(scenario, side, state, event, ledger):
    if (state.state != "ACTIVE" and state.cooldown_until is not None
            and (event.wall_ms < state.cooldown_until
                 or event.file_index <= state.full_fill_index
                 or event.monotonic_ns < state.full_fill_monotonic_ns)):
        return
    desired = v1.quote_price(event.mid, scenario["distance_bps"], side, scenario["tick"])
    if state.state == "ACTIVE":
        order = state.current
        if desired == order.quote:
            return
        previous = order.revisions[-1]
        previous.ended = event
        order.quote = desired
        order.revisions.append(_Revision(
            previous.number + 1, desired, event, v1.placement_relation(desired, event, side)
        ))
        replacement = {
            **_ledger_context(scenario, order, event, "REPLACE"),
            "source_book_file_index": event.file_index,
            "previous_revision_number": previous.number,
            "previous_revision_id": f"{order.order_id}:r{previous.number}",
            "price_before_replacement": float(previous.quote),
            "price_before_replacement_decimal": str(previous.quote),
            "price_after_replacement": float(desired),
            "price_after_replacement_decimal": str(desired),
            "residual_base_transferred": float(order.remaining),
            "residual_base_transferred_decimal": str(order.remaining),
            "previous_revision_lifetime_ms": (
                event.monotonic_ns - previous.started.monotonic_ns
            ) / 1_000_000,
        }
        order.replacements.append(replacement)
        ledger.append(replacement)
        return
    target = Decimal(str(scenario["order_notional"])) / desired
    relation = v1.placement_relation(desired, event, side)
    order = _LogicalOrder(
        f"{event.symbol}:v2-R0:{scenario['tick_mode']}:{scenario['distance_bps']}:"
        f"{scenario['rearm_delay_ms']}:{side}:{len(state.orders) + 1}",
        side, desired, desired, target, target, event, relation,
        [_Revision(0, desired, event, relation)],
    )
    state.orders.append(order)
    state.current, state.state = order, "ACTIVE"
    ledger.append({
        **_ledger_context(scenario, order, event, "PLACE"),
        "source_book_file_index": event.file_index,
        "target_notional": scenario["order_notional"],
        "remaining_base_quantity_decimal": str(order.remaining),
    })


def _on_trade(scenario, side, state, event, book, ledger):
    order = state.current
    if state.state != "ACTIVE":
        if state.cooldown_until is not None and event.wall_ms >= state.cooldown_until:
            state.state = "WAITING_FOR_BOOK"
        if order:
            state.ignored[order.relation] += 1
        else:
            state.unassigned_ignored += 1
        return
    revision = order.revisions[-1]
    if (event.file_index <= revision.started.file_index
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
    mid = book.mid if v1._causal_book(book, event) else None
    edge = entry_edge_bps(float(order.quote), mid, side)
    fill = {
        **_ledger_context(scenario, order, event, "FILL"),
        "fill_label": "QUEUE_FREE_PLAUSIBLE_FILL",
        "public_trade_id": event.trade_id,
        "trade_file_index": event.file_index,
        "simulated_fill_price": float(order.quote),
        "trade_price": event.price,
        "trade_base_quantity": event.quantity,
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
        "order_age_ms": (event.monotonic_ns - order.placed.monotonic_ns) / 1_000_000,
        "revision_age_ms": (event.monotonic_ns - revision.started.monotonic_ns) / 1_000_000,
        "pre_fill_mid": mid,
        "placement_distance_bps": scenario["distance_bps"],
        "placement_entry_edge_bps": entry_edge_bps(float(order.initial_quote), order.placed.mid, side),
        "entry_edge_bps": edge,
        "effective_quote_distance_bps_at_fill": edge,
    }
    order.fills.append(fill)
    ledger.append(fill)
    if complete:
        order.completed, order.completion_time = True, event.wall_ms
        revision.ended = event
        state.state = "COOLDOWN"
        state.cooldown_until = event.wall_ms + scenario["rearm_delay_ms"]
        state.full_fill_index, state.full_fill_monotonic_ns = event.file_index, event.monotonic_ns


def _fill_metrics(orders, ignored, end_event, unassigned_ignored=0):
    # The pure v1 aggregator needs initial prices for target notionals. Its
    # fill dictionaries already contain the actual active revision prices.
    metrics = v1._fill_metrics(
        [replace(order, quote=order.initial_quote) for order in orders],
        ignored, unassigned_ignored,
    )
    fills = [fill for order in orders for fill in order.fills]
    replacements = [row for order in orders for row in order.replacements]
    lifetimes, closed_lifetimes = [], []
    for order in orders:
        for revision in order.revisions:
            end = revision.ended or end_event
            age = (end.monotonic_ns - revision.started.monotonic_ns) / 1_000_000
            lifetimes.append(age)
            if revision.ended is not None:
                closed_lifetimes.append(age)
    transferred = sum((Decimal(row["residual_base_transferred_decimal"])
                       for row in replacements), Decimal(0))
    metrics.update({
        "logical_orders_placed": len(orders),
        "complete_logical_orders": sum(order.completed for order in orders),
        "incomplete_logical_orders_at_end": sum(not order.completed for order in orders),
        "quote_replacement_count": len(replacements),
        "active_quote_stale_book_count": len(replacements),
        "replacements_per_logical_order": v1.distribution([len(order.replacements) for order in orders]),
        "quote_revision_lifetime_ms": v1.distribution(lifetimes),
        "closed_quote_revision_lifetime_ms": v1.distribution(closed_lifetimes),
        "right_censored_revision_count": len(lifetimes) - len(closed_lifetimes),
        "logical_order_age_at_fill_ms": v1.distribution([fill["order_age_ms"] for fill in fills]),
        "current_revision_age_at_fill_ms": v1.distribution([fill["revision_age_ms"] for fill in fills]),
        "residual_base_transferred_during_replacement": v1.distribution(
            [row["residual_base_transferred"] for row in replacements]
        ),
        "total_base_transferred_through_replacements": float(transferred),
        "total_base_transferred_through_replacements_decimal": str(transferred),
        "effective_quote_distance_bps_at_fill": v1.distribution(
            [fill["effective_quote_distance_bps_at_fill"] for fill in fills]
        ),
    })
    return metrics


def analyze_events(events: list[CaptureEvent], config: AnalyzerConfig, validation: dict, metadata: dict):
    """Return report and PLACE/REPLACE/FILL journal, retaining strict file order.

    Events come from load_capture (or equivalent synthetic test projections).
    Markouts are appended only after execution; they never affect a transition.
    Each grid scenario remains an independent counterfactual, as in v1.
    """
    if config.order_notional != 10:
        raise ValueError("v2-R0 requires order_notional=10 USDT")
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
                    scenarios.append({
                        "symbol": symbol, "tick_mode": mode, "distance_bps": distance,
                        "rearm_delay_ms": delay, "tick": tick, "order_notional": config.order_notional,
                        "states": {side: _SideState() for side in SIDES},
                    })
    ledger, latest, last_event = [], {}, {}
    for event in events:
        last_event[event.symbol] = event
        if event.kind in ("MARKET_BOOK", "INVALID_BOOK"):
            latest[event.symbol] = event if event.kind == "MARKET_BOOK" else None
        for scenario in scenarios:
            if scenario["symbol"] != event.symbol:
                continue
            for side, state in scenario["states"].items():
                if event.kind == "MARKET_BOOK":
                    _on_book(scenario, side, state, event, ledger)
                elif event.kind == "MARKET_TRADE" and event.side == ("SELL" if side == "BID" else "BUY"):
                    _on_trade(scenario, side, state, event, latest.get(event.symbol), ledger)
    v1._add_markouts([row for row in ledger if row["event_type"] == "FILL"], events, config.symbols)
    results, signatures = [], {}
    for scenario in scenarios:
        result = {key: scenario[key] for key in ("symbol", "tick_mode", "distance_bps", "rearm_delay_ms")}
        symbol = scenario["symbol"]
        books = [event for event in events if event.symbol == symbol and event.kind == "MARKET_BOOK"]
        result["observation_window_seconds"] = (books[-1].wall_ms - books[0].wall_ms) / 1000 if books else None
        result["monotonic_observation_window_seconds"] = (
            (books[-1].monotonic_ns - books[0].monotonic_ns) / 1_000_000_000 if books else None
        )
        end_event = last_event.get(symbol)
        sides = {}
        for side, state in scenario["states"].items():
            sides[side] = {
                relation: _fill_metrics([order for order in state.orders if order.relation == relation],
                                       state.ignored[relation], end_event)
                for relation in RELATIONS
            }
            sides[side]["ALL"] = _fill_metrics(
                state.orders, sum(state.ignored.values()), end_event, state.unassigned_ignored
            )
            sides[side]["unassigned_ignored_waiting_for_initial_book"] = state.unassigned_ignored
            sides[side]["end_state"] = state.state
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
        result["bid_quote_replacement_count"] = bid["quote_replacement_count"]
        result["ask_quote_replacement_count"] = ask["quote_replacement_count"]
        result["quote_replacement_count"] = bid["quote_replacement_count"] + ask["quote_replacement_count"]
        result["net_filled_base_bid_minus_ask"] = {
            "label": "ONE_SIDEDNESS_DIAGNOSTIC_ONLY_NO_INVENTORY",
            "base_quantity": bid["total_filled_base"] - ask["total_filled_base"],
            "signed_filled_notional": bid["total_simulated_filled_notional"] - ask["total_simulated_filled_notional"],
        }
        results.append(result)
        signatures[(symbol, scenario["tick_mode"], scenario["distance_bps"], scenario["rearm_delay_ms"])] = [
            sides, result["combined"],
            [[(order.placed.file_index, str(order.initial_quote), str(order.target), str(order.remaining),
               [(revision.started.file_index, str(revision.quote)) for revision in order.revisions],
               [(fill["trade_file_index"], fill["revision_number"], fill["filled_base_quantity_decimal"])
                for fill in order.fills]) for order in state.orders]
             for state in scenario["states"].values()],
        ]
    identical = []
    for symbol in config.symbols:
        for mode in ("CONTINUOUS", "USER_SUPPLIED"):
            for distance in config.distances_bps:
                for first, second in combinations(config.rearm_delays_ms, 2):
                    key = symbol, mode, distance
                    if (*key, first) in signatures and signatures[(*key, first)] == signatures[(*key, second)]:
                        identical.append({"symbol": symbol, "tick_mode": mode, "distance_bps": distance,
                                          "delays_ms": [first, second]})
    limitations = [line for line in v1.LIMITATIONS if not line.startswith("Quotes stay fixed")]
    limitations.append("IDEALIZED CAUSAL REQUOTE BASELINE: atomic zero-latency replacement; no cancel races or latency model.")
    report = {
        "metadata": {**metadata, "analyzer": "QUOTE_DISTANCE_FILL_PROXY_V2_R0"},
        "capture_validation": validation,
        "configuration": {
            "symbols": list(config.symbols), "order_notional": config.order_notional,
            "distances_bps": list(config.distances_bps), "rearm_delays_ms": list(config.rearm_delays_ms),
            "tick_sizes": {symbol: str(tick) for symbol, tick in config.tick_sizes},
            "tick_modes": ["CONTINUOUS"] + (["USER_SUPPLIED"] if ticks else []),
            "tick_policy": "CONTINUOUS always separate; USER_SUPPLIED only for explicitly mapped symbols",
            "completion_relative_tolerance": str(v1.COMPLETION_RELATIVE_TOLERANCE),
            "requote_policy": "REPLACE only the side whose desired quantized price differs; KEEP otherwise",
            "replacement_model": "ATOMIC_ZERO_LATENCY_CAUSAL_REPLACEMENT",
            "baseline": "IDEALIZED CAUSAL REQUOTE BASELINE",
            "clock": "file order with local monotonic receive causality; local receive wall time for cooldown/markouts",
            "markout_lookup": "first valid book at/after local receive + horizon, no interpolation, max lag 0.25 s",
            "markout_horizons_seconds": [1, 5], "spread_position_bins": list(v1.SPREAD_POSITION_BINS),
            "time_weighted_spread": "hold valid touch spread to next book/validity event; final sample has no weight",
            "rearm_interpretation": {"0": "zero-rearm upper sensitivity", "250": "aggressive sensitivity",
                                     "500": "baseline research sensitivity", "1000": "conservative sensitivity",
                                     "2000": "stress sensitivity"},
            "revision_lifetime": "monotonic receive age; open revisions right-censored at last analyzed symbol event",
            "placement_relation": "initial logical placement; revision relation additionally recorded in journal",
            "transferred_quantity": "sum of residuals at each reprice; repeated transfers are not new exposure",
            "fill_fraction": "filled notional / initial target notional; may exceed 1 after repricing the same base target",
        },
        "original_fill_proxy_audit": audit, "trade_location_distribution": location,
        "trade_arrival_cadence": cadence, "crossing_opportunity_upper_bound": upper,
        "stateful_queue_free_proxy": {"scenarios": results, "identical_rearm_scenario_pairs": identical},
        "warnings": [
            "No authoritative tick size in capture; continuous prices are not executable guarantees.",
            "Recovery/restart captures and regressing receive clocks are refused; no lifecycle recovery is invented.",
            "Completion tolerance residual is reported separately and never booked as filled quantity.",
            "Numeric JSON quantities are float presentation values; Decimal journal strings preserve economic arithmetic.",
            "Ignored waiting/cooldown trades count only the relevant taker direction; initial waits belong only to ALL.",
            "Stale-book counts are side/scenario counts, not a continuous-time stale exposure estimate.",
        ],
        "limitations": limitations,
    }
    for symbol in config.symbols:
        books = [event for event in events if event.symbol == symbol and event.kind == "MARKET_BOOK"]
        if len(books) > 1:
            wall_duration = books[-1].wall_ms - books[0].wall_ms
            mono_duration = (books[-1].monotonic_ns - books[0].monotonic_ns) / 1_000_000
            if wall_duration != mono_duration:
                report["warnings"].append(
                    f"{symbol}: receive wall vs monotonic window difference {wall_duration - mono_duration:.6f} ms. "
                    "Horizons/cooldown use wall receive time; causality and book age use monotonic receive time. "
                    "Both window lengths are exported."
                )
    return report, ledger


def markdown_report(report):
    """Retain v1 diagnostic tables and append the requote lifecycle diagnostics."""
    _, body = v1.markdown_report(report).split("\n", 1)
    lines = [
        "# Quote-distance / fill-proxy analyzer v2-R0", "",
        "IDEALIZED CAUSAL REQUOTE BASELINE. Atomic zero-latency replacement; diagnostic only.",
        "Analyzer v1 = fixed resting quote baseline. No realistic paper execution or economic-edge evidence.",
        body.rstrip(), "", "## Requote lifecycle: full sensitivity grid", "",
        "Placement-relation groups use the initial logical placement; revision relations are in the journal.",
        "Open revision lifetimes are right-censored at the final analyzed event for each symbol.", "",
        "| Symbol | Mode | d bps | Rearm ms | Side | Replaces | Replaces/order p50/p99 | Revision age p50/p99 ms | Logical/revision fill age p50 ms | Residual transferred base | Effective distance p50 bps |",
        "|---|---|---:|---:|---|---:|---:|---:|---:|---:|---:|",
    ]
    def fmt(value):
        return "n/a" if value is None else f"{value:.3f}"
    for scenario in report["stateful_queue_free_proxy"]["scenarios"]:
        for side in SIDES:
            metrics = scenario["sides"][side]["ALL"]
            counts = metrics["replacements_per_logical_order"]
            age = metrics["quote_revision_lifetime_ms"]
            lines.append(
                f"| {scenario['symbol']} | {scenario['tick_mode']} | {scenario['distance_bps']} | "
                f"{scenario['rearm_delay_ms']} | {side} | {metrics['quote_replacement_count']} | "
                f"{fmt(counts['p50'])}/{fmt(counts['p99'])} | {fmt(age['p50'])}/{fmt(age['p99'])} | "
                f"{fmt(metrics['logical_order_age_at_fill_ms']['p50'])}/"
                f"{fmt(metrics['current_revision_age_at_fill_ms']['p50'])} | "
                f"{fmt(metrics['total_base_transferred_through_replacements'])} | "
                f"{fmt(metrics['effective_quote_distance_bps_at_fill']['p50'])} |"
            )
    return "\n".join(lines) + "\n"


def write_outputs(report, ledger, output_json: Path, output_md: Path, output_ledger: Path):
    """Write deterministic finite JSON and the complete PLACE/REPLACE/FILL journal."""
    for path in (output_json, output_md, output_ledger):
        path.parent.mkdir(parents=True, exist_ok=True)
    with output_ledger.open("w", encoding="utf-8", newline="\n") as stream:
        for row in ledger:
            stream.write(json.dumps(row, sort_keys=True, allow_nan=False) + "\n")
    report["ledger"] = {
        "path": str(output_ledger.resolve()), "row_count": len(ledger),
        "sha256": v1.sha256_file(output_ledger), "event_types": ["PLACE", "REPLACE", "FILL"],
        "fill_row_count": sum(row["event_type"] == "FILL" for row in ledger),
    }
    output_json.write_text(json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n",
                           encoding="utf-8", newline="\n")
    output_md.write_text(markdown_report(report), encoding="utf-8", newline="\n")
