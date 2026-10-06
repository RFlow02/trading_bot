"""Offline schema-2 evidence analysis; no production execution or inventory model.

File order breaks receive-time ties. Resting quotes never chase the market.
Decimal arithmetic limits each order's economic quantity; completion tolerates
at most 1e-9 of its target, without fabricating a fill for the residual.
"""

from bisect import bisect_left
from collections import Counter
from dataclasses import dataclass, field
from decimal import Context, Decimal, ROUND_CEILING, ROUND_FLOOR, localcontext
import hashlib
from itertools import combinations
import json
import math
from pathlib import Path

from pair_selection.selector_files.pair_metrics_updated import (
    entry_edge_bps, markout_curve, negative_ratio, percentile,
    post_fill_move_bps, time_weighted_percentile,
)
from replay.replay_files.raw_market_models import RawRecordType, ReceiveTiming
from replay.replay_files.validated_market_models import validated_record_from_dict

DISTANCES_BPS = (1, 3, 5, 10)
REARM_DELAYS_MS = (0, 250, 500, 1000, 2000)
SIDES = ("BID", "ASK")
RELATIONS = ("INSIDE_SPREAD", "AT_OR_BEHIND_TOUCH")
COMPLETION_RELATIVE_TOLERANCE = Decimal("1e-9")
SPREAD_POSITION_BINS = ("<0", "[0,0.2)", "[0.2,0.4)", "[0.4,0.6)",
                        "[0.6,0.8)", "[0.8,1]", ">1")
LIMITATIONS = [
    "QUEUE_FREE_PLAUSIBLE_FILL is an optimistic mechanical proxy, not an actual fill.",
    "One approximately 15-minute window at one time of day cannot establish repeatability.",
    "CT volume is outside the intended capital class; no market ranking is produced.",
    "Continuous prices have no executable tick guarantee. No tick is inferred from observed steps; "
    "in particular 1/3 bps on CT/CRV must not be treated as executable without authoritative ticks.",
    "Quotes stay fixed until completion and may go stale; no cancel/replace policy is modelled.",
    "Our own quote would change the touch; this effect is not modelled.",
    "AT_OR_BEHIND_TOUCH has unmodelled queue ahead and is not comparable to INSIDE_SPREAD.",
    "ASK fills assume base that we may not hold in spot; no inventory or balance model exists.",
    "No fees, P&L, profitability or economic-edge claim; markouts and entry edge are diagnostics.",
    "Rearm values are sensitivity cases, not calibrated authenticated order latencies.",
]


@dataclass(frozen=True)
class AnalyzerConfig:
    """Fixed v1 research grids with an explicit notional and optional supplied ticks."""

    symbols: tuple[str, ...]
    order_notional: float = 10.0
    distances_bps: tuple[int, ...] = DISTANCES_BPS
    rearm_delays_ms: tuple[int, ...] = REARM_DELAYS_MS
    tick_sizes: tuple[tuple[str, Decimal], ...] = ()

    def __post_init__(self):
        if (not self.symbols or len(set(self.symbols)) != len(self.symbols)
                or any(type(s) is not str or not s or s != s.strip() for s in self.symbols)):
            raise ValueError("symbols must be distinct non-empty strings")
        if (type(self.order_notional) not in (int, float)
                or not math.isfinite(self.order_notional) or self.order_notional <= 0):
            raise ValueError("order_notional must be finite and positive")
        if self.distances_bps != DISTANCES_BPS or self.rearm_delays_ms != REARM_DELAYS_MS:
            raise ValueError("v1 requires distances 1/3/5/10 and rearm 0/250/500/1000/2000")
        ticks = dict(self.tick_sizes)
        if len(ticks) != len(self.tick_sizes):
            raise ValueError("duplicate tick symbol")
        for symbol, tick in self.tick_sizes:
            if (symbol not in self.symbols or not isinstance(tick, Decimal)
                    or not tick.is_finite() or tick <= 0):
                raise ValueError("tick sizes must be positive Decimal values for requested symbols")


@dataclass(frozen=True)
class CaptureEvent:
    """Small analytics projection made only after canonical record validation."""

    file_index: int
    kind: str
    symbol: str
    wall_ms: int
    monotonic_ns: int
    exchange_ms: int | None
    generation: int
    lineage: int | None = None
    transport: int | None = None
    bid: float | None = None
    ask: float | None = None
    price: float | None = None
    quantity: float | None = None
    side: str | None = None
    trade_id: int | str | None = None
    invalid_reason: str | None = None

    @property
    def mid(self):
        return None if self.bid is None or self.ask is None else (self.bid + self.ask) / 2


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _strict_json(text):
    def reject(value):
        raise ValueError(f"nonfinite JSON constant: {value}")
    return json.loads(text, parse_constant=reject)


def validate_summary(summary: dict, symbols: tuple[str, ...]) -> dict:
    """Fail closed on incomplete/lossy evidence; no research override is supported."""
    if type(summary) is not dict or type(summary.get("recorder_health")) is not dict:
        raise ValueError("capture summary and recorder_health must be objects")
    health = summary["recorder_health"]
    required = {"format": "MEXC_VALIDATED_CAPTURE_V1", "schema_version": 2,
                "status": "COMPLETE", "error": None, "record_truncated": False,
                "book_policy": "FAIL_STOP", "transport_policy": "FAIL_STOP"}
    for key, expected in required.items():
        if key not in summary or summary[key] != expected or type(summary[key]) is not type(expected):
            raise ValueError(f"capture summary requires {key}={expected!r}")
    for key, expected in (("dropped_event_count", 0), ("rejected_event_count", 0),
                          ("writer_failure", None), ("complete", True)):
        if key not in health or health[key] != expected or type(health[key]) is not type(expected):
            raise ValueError(f"capture recorder health requires {key}={expected!r}")
    states = summary.get("final_states", {})
    if type(states) is not dict or type(summary.get("symbols")) is not list:
        raise ValueError("invalid summary symbols/final_states")
    for symbol in symbols:
        if (symbol not in summary["symbols"] or type(states.get(symbol)) is not dict
                or states[symbol].get("state") != "ACTIVE"):
            raise ValueError(f"capture must include final ACTIVE state for {symbol}")
        for name in ("book_lineage_id", "transport_generation"):
            if type(states[symbol].get(name)) is not int or states[symbol][name] <= 0:
                raise ValueError(f"invalid final {name} for {symbol}")
    for name in ("recovery_attempts", "breaker_trips"):
        counts = summary.get(name)
        if type(counts) is not dict or any(type(n) is not int or n != 0 for n in counts.values()):
            raise ValueError(f"v1 supports unrecovered captures only: {name}")
    if type(summary.get("blocked_invalid_records")) is not int or summary["blocked_invalid_records"] < 0:
        raise ValueError("missing/invalid blocked_invalid_records")
    counts = summary.get("record_counts")
    if (type(counts) is not dict or set(counts) != {kind.value for kind in RawRecordType}
            or any(type(count) is not int or count < 0 for count in counts.values())):
        raise ValueError("record_counts must contain every canonical type with nonnegative integer counts")
    return {**required, "recorder_health": health,
            "final_states": {s: states[s] for s in symbols},
            "recovery_attempts": summary["recovery_attempts"],
            "breaker_trips": summary["breaker_trips"],
            "blocked_invalid_records": summary["blocked_invalid_records"]}


def _invalid_book_reason(payload):
    if payload.get("book_validity") != "ACTIVE":
        return "NON_ACTIVE"
    for name in ("recorded_bid_touch", "recorded_ask_touch"):
        value = payload.get(name)
        if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
            return "MISSING_OR_INVALID_TOUCH"
    if payload["recorded_ask_touch"] <= payload["recorded_bid_touch"]:
        return "CROSSED_OR_LOCKED"
    return "CANONICAL_BOOK_REJECTED"


def load_capture(input_path: Path, summary_path: Path, config: AnalyzerConfig):
    """Use the schema-2 parser, count unusable books, reconcile header/footer/counts.

    A rejected book is retained only as an invalidation diagnostic. Its envelope
    and ReceiveTiming still must be valid. Other rejected records stop analysis.
    Clock regressions and lineage changes fail rather than inventing recovery.
    """
    summary = _strict_json(summary_path.read_text(encoding="utf-8-sig"))
    validation = validate_summary(summary, config.symbols)
    events, counts, invalid, last_times = [], Counter({kind.value: 0 for kind in RawRecordType}), Counter(), {}
    active_symbols = set()
    header = footer = None
    for index, line in enumerate(input_path.open(encoding="utf-8-sig"), 1):
        data = _strict_json(line)
        if type(data) is not dict:
            raise ValueError(f"record must be an object at line {index}")
        kind, symbol = data.get("record_type"), data.get("symbol")
        if index == 1 and kind != "SESSION_START":
            raise ValueError("first record must be SESSION_START")
        if footer is not None:
            raise ValueError("records after SESSION_END")
        counts[kind] += 1
        if data.get("session_id") != summary.get("session_id"):
            raise ValueError(f"session mismatch at line {index}")
        try:
            record = validated_record_from_dict(data)
        except (ValueError, TypeError, KeyError) as error:
            if kind != "MARKET_BOOK" or type(data.get("payload")) is not dict:
                raise ValueError(f"invalid schema-2 record at line {index}: {error}") from error
            # This is not an alternate book parser: none of its prices are usable.
            if (set(data) != {"schema_version", "record_type", "session_id", "symbol",
                              "stream_generation", "timing", "payload"}
                    or type(data["schema_version"]) is not int or data["schema_version"] != 2
                    or symbol not in summary["symbols"]
                    or type(data["stream_generation"]) is not int or data["stream_generation"] <= 0
                    or data["payload"].get("record_truncated") is not False):
                raise ValueError(f"invalid book envelope at line {index}") from error
            timing = ReceiveTiming(**data["timing"])
            if symbol in config.symbols:
                previous = last_times.get(symbol)
                wall, mono = timing.local_received_wall_clock_ms, timing.local_received_monotonic_ns
                if previous and (wall < previous[0] or mono < previous[1]):
                    raise ValueError(f"receive clock regressed for {symbol} at line {index}")
                last_times[symbol] = wall, mono
            reason = _invalid_book_reason(data["payload"])
            invalid[f"{symbol}:{reason}"] += 1
            if symbol in config.symbols:
                events.append(CaptureEvent(index, "INVALID_BOOK", symbol,
                    timing.local_received_wall_clock_ms, timing.local_received_monotonic_ns,
                    timing.exchange_timestamp_ms, data["stream_generation"], invalid_reason=reason))
            continue
        if kind == "SESSION_START":
            if header is not None:
                raise ValueError("duplicate SESSION_START")
            header = record.payload
            if set(header.symbols) != set(summary["symbols"]):
                raise ValueError("header/summary symbols disagree")
            if header.book_recovery_policy != summary["book_policy"] or header.transport_recovery_policy != summary["transport_policy"]:
                raise ValueError("header/summary recovery policies disagree")
        elif kind == "SESSION_END":
            footer = record.payload
        elif symbol in config.symbols and kind in ("MARKET_BOOK", "MARKET_TRADE", "STREAM_EVENT"):
            payload = record.payload
            timing = record.timing
            wall = timing.local_received_wall_clock_ms if timing else payload.observed_wall_clock_ms
            mono = timing.local_received_monotonic_ns if timing else payload.observed_monotonic_ns
            if kind != "STREAM_EVENT":
                previous = last_times.get(symbol)
                if previous and (wall < previous[0] or mono < previous[1]):
                    raise ValueError(f"receive clock regressed for {symbol} at line {index}")
                last_times[symbol] = wall, mono
            base = dict(file_index=index, kind=kind, symbol=symbol, wall_ms=wall,
                        monotonic_ns=mono, exchange_ms=timing.exchange_timestamp_ms if timing else None,
                        generation=record.stream_generation)
            if kind == "MARKET_BOOK":
                final = summary["final_states"][symbol]
                mismatch = (payload.book_lineage_id != final["book_lineage_id"]
                            or payload.transport_generation != final["transport_generation"]
                            or record.stream_generation != final["transport_generation"])
                if mismatch:
                    invalid[f"{symbol}:LINEAGE_GENERATION_MISMATCH"] += 1
                events.append(CaptureEvent(**{**base, "kind": "INVALID_BOOK" if mismatch else kind},
                    lineage=payload.book_lineage_id, transport=payload.transport_generation,
                    bid=None if mismatch else payload.recorded_bid_touch,
                    ask=None if mismatch else payload.recorded_ask_touch,
                    invalid_reason="LINEAGE_GENERATION_MISMATCH" if mismatch else None))
                if not mismatch:
                    active_symbols.add(symbol)
            elif kind == "MARKET_TRADE":
                side = payload.side.upper() if payload.side is not None else None
                if side not in ("BUY", "SELL") or payload.price <= 0 or payload.quantity <= 0:
                    raise ValueError(f"unsupported trade side/price/quantity at line {index}")
                events.append(CaptureEvent(**base, price=payload.price, quantity=payload.quantity,
                                           side=side, trade_id=payload.public_trade_id))
            else:
                if payload.book_validity != "ACTIVE":
                    if symbol in active_symbols:
                        raise ValueError(f"post-activation stream invalidation for {symbol}; no recovery policy in v1")
                    events.append(CaptureEvent(**{**base, "kind": "INVALID_BOOK"},
                                               invalid_reason="STREAM_NOT_ACTIVE"))
    if header is None or footer is None or not footer.complete:
        raise ValueError("complete canonical header/footer required")
    if dict(counts) != summary.get("record_counts"):
        raise ValueError("raw record counts disagree with summary")
    footer_counts = {"MARKET_TICKER": footer.total_ticker_records,
                     "MARKET_BOOK": footer.total_book_records, "MARKET_TRADE": footer.total_trade_records,
                     "STREAM_EVENT": footer.stream_lifecycle_record_count, "CLOCK_SAMPLE": footer.clock_sample_count}
    if any(counts[k] != v for k, v in footer_counts.items()):
        raise ValueError("raw record counts disagree with footer")
    validation.update(raw_record_counts=dict(counts), summary_record_counts=summary["record_counts"],
                      counts_match=True, invalid_book_counts=dict(sorted(invalid.items())))
    metadata = {"analyzer": "QUOTE_DISTANCE_FILL_PROXY_V1", "session_id": summary["session_id"],
                "input": str(input_path.resolve()), "summary": str(summary_path.resolve()),
                "raw_sha256": sha256_file(input_path), "summary_sha256": sha256_file(summary_path)}
    return events, validation, metadata


def distribution(values):
    values = [float(v) for v in values if v is not None]
    if any(not math.isfinite(v) for v in values):
        raise ValueError("nonfinite diagnostic result")
    return {"count": len(values), **{f"p{p}": percentile(values, p / 100) for p in (5, 25, 50, 75, 90, 95, 99)},
            "max": max(values) if values else None}


def quote_price(mid, distance, side, tick=None):
    """Continuous v1 price, or explicit user tick rounded BID down / ASK up."""
    price = Decimal(str(mid)) * (1 + Decimal(distance) / 10000 * (-1 if side == "BID" else 1))
    if tick is not None:
        rounding = ROUND_FLOOR if side == "BID" else ROUND_CEILING
        price = (price / tick).to_integral_value(rounding=rounding) * tick
    if price <= 0 or not math.isfinite(float(price)):
        raise ValueError("supplied tick/price cannot produce a positive finite quote")
    return price


def placement_relation(price, book, side):
    inside = price > Decimal(str(book.bid)) if side == "BID" else price < Decimal(str(book.ask))
    return "INSIDE_SPREAD" if inside else "AT_OR_BEHIND_TOUCH"


def _causal_book(book, trade):
    return (book is not None and book.file_index < trade.file_index
            and book.monotonic_ns <= trade.monotonic_ns and book.wall_ms <= trade.wall_ms
            and book.generation == trade.generation)


def _audit(events, symbols, ticks):
    """Audit first, independently of any finite-order lifecycle."""
    latest, invalid_context, audits, locations, spread_samples, batches, upper = {}, {}, {}, {}, {}, {}, []
    for symbol in symbols:
        audits[symbol] = {side: {"classifications": Counter(), "ages": []} for side in ("SELL", "BUY")}
        locations[symbol] = {side: {"histogram": Counter(), "displacements": [], "central": Counter()}
                             for side in ("SELL", "BUY")}
        spread_samples[symbol], batches[symbol] = [], Counter()
        modes = [("CONTINUOUS", None)] + ([("USER_SUPPLIED", ticks[symbol])] if symbol in ticks else [])
        for mode, tick in modes:
            for distance in DISTANCES_BPS:
                upper.append({"symbol": symbol, "tick_mode": mode, "distance_bps": distance,
                              "flow_label": "TRADED_FLOW_REACHING_PRICE_REGION",
                              "sides": {s: {"crossing_trade_count": 0, "total_trade_base": Decimal(0),
                                            "total_trade_notional": Decimal(0), "no_prior_book_count": 0,
                                            "lineage_generation_mismatch_count": 0} for s in SIDES}})
    for event in events:
        symbol = event.symbol
        if event.kind in ("MARKET_BOOK", "INVALID_BOOK"):
            latest[symbol] = event if event.kind == "MARKET_BOOK" else None
            invalid_context[symbol] = event.invalid_reason
            spread_samples[symbol].append((event.wall_ms / 1000,
                (event.ask - event.bid) / event.mid * 10000 if event.kind == "MARKET_BOOK" else None))
        elif event.kind == "MARKET_TRADE":
            batches[symbol][event.wall_ms] += 1
            book = latest.get(symbol)
            causal = _causal_book(book, event)
            mismatch = ((book is not None and book.generation != event.generation)
                        or invalid_context.get(symbol) == "LINEAGE_GENERATION_MISMATCH")
            group = audits[symbol][event.side]
            if not causal:
                classification = "LINEAGE_GENERATION_MISMATCH" if mismatch else "NO_CAUSAL_VALID_BOOK"
            else:
                age = (event.monotonic_ns - book.monotonic_ns) / 1_000_000
                group["ages"].append(age)
                if book.bid < event.price < book.ask:
                    classification = "INSIDE_SPREAD"
                elif event.side == "SELL":
                    classification = "TOUCH_OR_THROUGH_BID" if event.price <= book.bid else "OPPOSITE_OR_ANOMALOUS"
                else:
                    classification = "TOUCH_OR_THROUGH_ASK" if event.price >= book.ask else "OPPOSITE_OR_ANOMALOUS"
                location = locations[symbol][event.side]
                position = (event.price - book.bid) / (book.ask - book.bid)
                bin_index = 0 if position < 0 else 6 if position > 1 else min(5, int(position * 5) + 1)
                location["histogram"][SPREAD_POSITION_BINS[bin_index]] += 1
                location["displacements"].append((event.price - book.mid) / book.mid * 10000)
                for fraction in (.25, .5, 1):
                    if abs(event.price - book.mid) <= fraction * (book.ask - book.bid) / 2:
                        location["central"][fraction] += 1
            group["classifications"][classification] += 1
            for scenario in upper:
                if scenario["symbol"] != symbol:
                    continue
                side = "BID" if event.side == "SELL" else "ASK"
                stats = scenario["sides"][side]
                if not causal:
                    stats["lineage_generation_mismatch_count" if mismatch else "no_prior_book_count"] += 1
                    continue
                quote = quote_price(book.mid, scenario["distance_bps"], side,
                                    ticks.get(symbol) if scenario["tick_mode"] == "USER_SUPPLIED" else None)
                crosses = Decimal(str(event.price)) <= quote if side == "BID" else Decimal(str(event.price)) >= quote
                if crosses:
                    stats["crossing_trade_count"] += 1
                    stats["total_trade_base"] += Decimal(str(event.quantity))
                    stats["total_trade_notional"] += Decimal(str(event.quantity)) * Decimal(str(event.price))
    audit_result, location_result, cadence = {}, {}, {}
    for symbol in symbols:
        audit_result[symbol], location_result[symbol] = {}, {}
        for side in ("SELL", "BUY"):
            group, location = audits[symbol][side], locations[symbol][side]
            total = sum(group["classifications"].values())
            matched = len(group["ages"])
            audit_result[symbol][side] = {
                "old_proxy_maker_side": "BID" if side == "SELL" else "ASK", "trade_count": total,
                "classifications": dict(sorted(group["classifications"].items())),
                "inside_spread_fraction_of_all_trades": group["classifications"]["INSIDE_SPREAD"] / total if total else None,
                "inside_spread_fraction_of_matched_trades": group["classifications"]["INSIDE_SPREAD"] / matched if matched else None,
                "pre_trade_book_age_ms": distribution(group["ages"])}
            location_result[symbol][side] = {
                "spread_position_histogram": {b: location["histogram"][b] for b in SPREAD_POSITION_BINS},
                "trade_minus_mid_bps": distribution(location["displacements"]),
                "within_fraction_of_half_spread": {str(f): location["central"][f] / matched if matched else None for f in (.25, .5, 1)}}
        location_result[symbol]["time_weighted_quoted_spread_bps"] = {
            "p50": time_weighted_percentile(spread_samples[symbol], .5),
            "p90": time_weighted_percentile(spread_samples[symbol], .9)}
        times, sizes = list(batches[symbol]), list(batches[symbol].values())
        cadence[symbol] = {"trade_count": sum(sizes), "distinct_local_receive_timestamp_batches": len(times),
                           "trades_per_batch": {"mean": sum(sizes) / len(sizes) if sizes else None,
                                                **distribution(sizes)},
                           "inter_batch_interval_ms": distribution([b - a for a, b in zip(times, times[1:])])}
    for scenario in upper:
        for stats in scenario["sides"].values():
            for key in ("total_trade_base", "total_trade_notional"):
                stats[key] = float(stats[key])
    return audit_result, location_result, cadence, upper


@dataclass
class _RestingOrder:
    order_id: str
    side: str
    quote: Decimal
    target: Decimal
    remaining: Decimal
    placed: CaptureEvent
    relation: str
    fills: list[dict] = field(default_factory=list)
    completed: bool = False
    completion_time: int | None = None


@dataclass
class _SideState:
    state: str = "WAITING_FOR_BOOK"
    current: _RestingOrder | None = None
    cooldown_until: int | None = None
    full_fill_index: int = 0
    full_fill_monotonic_ns: int = 0
    orders: list[_RestingOrder] = field(default_factory=list)
    ignored: Counter = field(default_factory=Counter)
    unassigned_ignored: int = 0


def _fill_metrics(orders, ignored, unassigned_ignored=0):
    fills = [fill for order in orders for fill in order.fills]
    filled_orders = [o for o in orders if o.fills]
    complete = [o for o in orders if o.completed]
    target = sum((o.target * o.quote for o in orders), Decimal(0))
    filled_notional = math.fsum(f["simulated_filled_notional"] for f in fills)
    metrics = {
        "orders_placed": len(orders), "orders_with_any_fill": len(filled_orders),
        "complete_orders": len(complete), "incomplete_orders_at_end": len(orders) - len(complete),
        "crossing_trade_count": len(fills), "ignored_during_cooldown_count": ignored + unassigned_ignored,
        "partial_fill_event_count": sum(f["partial_or_complete"] == "PARTIAL" for f in fills),
        "complete_fill_event_count": len(complete),
        "total_filled_base": math.fsum(f["filled_base_quantity"] for f in fills),
        "total_simulated_filled_notional": filled_notional,
        "total_target_notional_placed": float(target),
        "fill_fraction_of_placed_notional": filled_notional / float(target) if target else None,
        "mean_fills_per_filled_order": len(fills) / len(filled_orders) if filled_orders else None,
        "median_fills_per_filled_order": percentile([len(o.fills) for o in filled_orders], .5),
        "time_to_first_fill_ms": distribution([o.fills[0]["local_received_wall_clock_ms"] - o.placed.wall_ms for o in filled_orders]),
        "time_to_complete_fill_ms": distribution([o.completion_time - o.placed.wall_ms for o in complete]),
        "residual_base_at_end": float(sum((o.remaining for o in orders if not o.completed), Decimal(0))),
        "completion_tolerance_unfilled_base": float(sum((o.remaining for o in complete), Decimal(0))),
        "realized_entry_edge_bps_at_fill": distribution([f["entry_edge_bps"] for f in fills]),
    }
    for horizon in (1, 5):
        values = [f[f"markout_{horizon}s_bps"] for f in fills if f[f"markout_{horizon}s_bps"] is not None]
        metrics[f"markout_{horizon}s_bps"] = distribution(values)
        metrics[f"negative_markout_{horizon}s_ratio"] = negative_ratio(values)
        metrics[f"valid_markout_{horizon}s_samples"] = len(values)
        metrics[f"post_fill_move_{horizon}s_bps"] = distribution([f[f"post_fill_move_{horizon}s_bps"] for f in fills])
    return metrics


def _add_markouts(ledger, events, symbols):
    books = {symbol: [e for e in events if e.symbol == symbol and e.kind == "MARKET_BOOK"] for symbol in symbols}
    times = {symbol: [e.wall_ms for e in values] for symbol, values in books.items()}
    for fill in ledger:
        for horizon in (1, 5):
            target_ms = fill["local_received_wall_clock_ms"] + horizon * 1000
            index = bisect_left(times[fill["symbol"]], target_ms)
            values = books[fill["symbol"]]
            future = values[index] if index < len(values) else None
            if (future is None or future.wall_ms - target_ms > 250
                    or future.file_index <= fill["trade_file_index"]
                    or future.generation != fill["stream_generation"]
                    or future.lineage != fill["book_lineage_id"]):
                future = None
            # Reuse markout_curve unchanged, with the candidate selected by bisect.
            samples = [(future.wall_ms / 1000, future.mid)] if future else []
            markout = markout_curve(fill["local_received_wall_clock_ms"] / 1000,
                                   fill["quote_price"], fill["side"], samples, (horizon,), .25).get(horizon)
            fill[f"markout_{horizon}s_bps"] = markout
            fill[f"post_fill_move_{horizon}s_bps"] = post_fill_move_bps(
                fill["quote_price"], fill["pre_fill_mid"], future.mid if future else None, fill["side"])


def analyze_events(events: list[CaptureEvent], config: AnalyzerConfig, validation: dict, metadata: dict):
    """Return (compact report, fill ledger), preserving input event order exactly.

    Events must be produced by load_capture; synthetic tests may construct the
    same projection. Scenario volumes are independent counterfactuals, never
    accumulated across distances, delays or tick modes.
    """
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
    audit, location, cadence, upper = _audit(events, config.symbols, ticks)
    scenarios = []
    for symbol in config.symbols:
        modes = [("CONTINUOUS", None)] + ([("USER_SUPPLIED", ticks[symbol])] if symbol in ticks else [])
        for mode, tick in modes:
            for distance in config.distances_bps:
                for delay in config.rearm_delays_ms:
                    scenarios.append({"symbol": symbol, "tick_mode": mode, "distance_bps": distance,
                                      "rearm_delay_ms": delay, "tick": tick,
                                      "states": {side: _SideState() for side in SIDES}})
    ledger, latest = [], {}
    for event in events:
        if event.kind in ("MARKET_BOOK", "INVALID_BOOK"):
            latest[event.symbol] = event if event.kind == "MARKET_BOOK" else None
        for scenario in scenarios:
            if scenario["symbol"] != event.symbol:
                continue
            for side, state in scenario["states"].items():
                if event.kind == "MARKET_BOOK":
                    if state.state == "ACTIVE":
                        continue
                    if (state.cooldown_until is not None
                            and (event.wall_ms < state.cooldown_until or event.file_index <= state.full_fill_index
                                 or event.monotonic_ns < state.full_fill_monotonic_ns)):
                        continue
                    quote = quote_price(event.mid, scenario["distance_bps"], side, scenario["tick"])
                    number = len(state.orders) + 1
                    order = _RestingOrder(
                        f"{event.symbol}:{scenario['tick_mode']}:{scenario['distance_bps']}:{scenario['rearm_delay_ms']}:{side}:{number}",
                        side, quote, Decimal(str(config.order_notional)) / quote,
                        Decimal(str(config.order_notional)) / quote, event, placement_relation(quote, event, side))
                    state.orders.append(order)
                    state.current, state.state = order, "ACTIVE"
                elif event.kind == "MARKET_TRADE" and event.side == ("SELL" if side == "BID" else "BUY"):
                    order = state.current
                    if state.state != "ACTIVE":
                        if state.cooldown_until is not None and event.wall_ms >= state.cooldown_until:
                            state.state = "WAITING_FOR_BOOK"
                        if order:
                            state.ignored[order.relation] += 1
                        else:
                            state.unassigned_ignored += 1
                        continue
                    if (event.file_index <= order.placed.file_index or event.wall_ms < order.placed.wall_ms
                            or event.monotonic_ns < order.placed.monotonic_ns):
                        continue
                    if event.generation != order.placed.generation:
                        raise ValueError("resting order/trade generation mismatch: no recovery policy in v1")
                    price = Decimal(str(event.price))
                    if (side == "BID" and price > order.quote) or (side == "ASK" and price < order.quote):
                        continue
                    applied = min(Decimal(str(event.quantity)), order.remaining)
                    order.remaining -= applied
                    complete = order.remaining <= order.target * COMPLETION_RELATIVE_TOLERANCE
                    book = latest.get(event.symbol)
                    mid = book.mid if _causal_book(book, event) else None
                    fill = {
                        "fill_label": "QUEUE_FREE_PLAUSIBLE_FILL", "symbol": event.symbol,
                        "tick_mode": scenario["tick_mode"], "distance_bps": scenario["distance_bps"],
                        "rearm_delay_ms": scenario["rearm_delay_ms"], "order_id": order.order_id,
                        "side": side, "placement_relation": order.relation,
                        "public_trade_id": event.trade_id, "trade_file_index": event.file_index,
                        "exchange_timestamp_ms": event.exchange_ms,
                        "local_received_wall_clock_ms": event.wall_ms,
                        "local_received_monotonic_ns": event.monotonic_ns,
                        "stream_generation": event.generation, "book_lineage_id": order.placed.lineage,
                        "quote_price": float(order.quote), "simulated_fill_price": float(order.quote),
                        "trade_price": event.price, "trade_base_quantity": event.quantity,
                        "filled_base_quantity": float(applied), "simulated_filled_notional": float(applied * order.quote),
                        "remaining_base_quantity_after_fill": float(order.remaining),
                        "target_base_quantity": float(order.target),
                        "quote_price_decimal": str(order.quote),
                        "target_base_quantity_decimal": str(order.target),
                        "filled_base_quantity_decimal": str(applied),
                        "remaining_base_quantity_after_fill_decimal": str(order.remaining),
                        "simulated_filled_notional_decimal": str(applied * order.quote),
                        "partial_or_complete": "COMPLETE" if complete else "PARTIAL",
                        "quote_placed_wall_clock_ms": order.placed.wall_ms,
                        "quote_placed_monotonic_ns": order.placed.monotonic_ns,
                        "quote_placed_file_index": order.placed.file_index,
                        "order_age_ms": (event.monotonic_ns - order.placed.monotonic_ns) / 1_000_000,
                        "pre_fill_mid": mid, "placement_distance_bps": scenario["distance_bps"],
                        "placement_entry_edge_bps": entry_edge_bps(float(order.quote), order.placed.mid, side),
                        "entry_edge_bps": entry_edge_bps(float(order.quote), mid, side),
                    }
                    order.fills.append(fill)
                    ledger.append(fill)
                    if complete:
                        order.completed, order.completion_time = True, event.wall_ms
                        state.state = "COOLDOWN"
                        state.cooldown_until = event.wall_ms + scenario["rearm_delay_ms"]
                        state.full_fill_index, state.full_fill_monotonic_ns = event.file_index, event.monotonic_ns
    _add_markouts(ledger, events, config.symbols)
    results = []
    signatures = {}
    for scenario in scenarios:
        result = {k: scenario[k] for k in ("symbol", "tick_mode", "distance_bps", "rearm_delay_ms")}
        symbol_books = [e for e in events if e.symbol == scenario["symbol"] and e.kind == "MARKET_BOOK"]
        result["observation_window_seconds"] = (symbol_books[-1].wall_ms - symbol_books[0].wall_ms) / 1000 if symbol_books else None
        result["monotonic_observation_window_seconds"] = ((symbol_books[-1].monotonic_ns - symbol_books[0].monotonic_ns)
                                                          / 1_000_000_000 if symbol_books else None)
        sides = {}
        for side, state in scenario["states"].items():
            sides[side] = {relation: _fill_metrics([o for o in state.orders if o.relation == relation], state.ignored[relation])
                           for relation in RELATIONS}
            sides[side]["ALL"] = _fill_metrics(state.orders, sum(state.ignored.values()), state.unassigned_ignored)
            sides[side]["unassigned_ignored_waiting_for_initial_book"] = state.unassigned_ignored
            sides[side]["end_state"] = state.state
        result["sides"] = sides
        all_orders = [o for s in scenario["states"].values() for o in s.orders]
        result["combined"] = {relation: _fill_metrics([o for o in all_orders if relation == "ALL" or o.relation == relation],
            sum(sum(s.ignored.values()) if relation == "ALL" else s.ignored[relation] for s in scenario["states"].values()),
            sum(s.unassigned_ignored for s in scenario["states"].values()) if relation == "ALL" else 0)
            for relation in (*RELATIONS, "ALL")}
        bid, ask = sides["BID"]["ALL"], sides["ASK"]["ALL"]
        result["net_filled_base_bid_minus_ask"] = {"label": "ONE_SIDEDNESS_DIAGNOSTIC_ONLY_NO_INVENTORY",
            "base_quantity": bid["total_filled_base"] - ask["total_filled_base"],
            "signed_filled_notional": bid["total_simulated_filled_notional"] - ask["total_simulated_filled_notional"]}
        results.append(result)
        # Compare economic events AND placement histories, excluding parameter-derived IDs.
        signature = [sides, result["combined"], [[(o.placed.file_index, str(o.quote), str(o.target), str(o.remaining),
            [(f["trade_file_index"], f["filled_base_quantity"]) for f in o.fills]) for o in state.orders]
            for state in scenario["states"].values()]]
        signatures[(scenario["symbol"], scenario["tick_mode"], scenario["distance_bps"], scenario["rearm_delay_ms"])] = signature
    identical = []
    for symbol in config.symbols:
        for mode in ("CONTINUOUS", "USER_SUPPLIED"):
            for distance in config.distances_bps:
                for a, b in combinations(config.rearm_delays_ms, 2):
                    key_a, key_b = (symbol, mode, distance, a), (symbol, mode, distance, b)
                    if key_a in signatures and signatures[key_a] == signatures[key_b]:
                        identical.append({"symbol": symbol, "tick_mode": mode, "distance_bps": distance, "delays_ms": [a, b]})
    report = {
        "metadata": metadata, "capture_validation": validation,
        "configuration": {"symbols": list(config.symbols), "order_notional": config.order_notional,
            "distances_bps": list(config.distances_bps), "rearm_delays_ms": list(config.rearm_delays_ms),
            "tick_sizes": {s: str(t) for s, t in config.tick_sizes},
            "tick_modes": ["CONTINUOUS"] + (["USER_SUPPLIED"] if ticks else []),
            "tick_policy": "CONTINUOUS always separate; USER_SUPPLIED only for explicitly mapped symbols",
            "completion_relative_tolerance": str(COMPLETION_RELATIVE_TOLERANCE),
            "clock": "file order with local monotonic receive causality; local receive wall time for cooldown/markouts",
            "markout_lookup": "first valid book at/after local receive + horizon, no interpolation, max lag 0.25 s",
            "markout_horizons_seconds": [1, 5], "spread_position_bins": list(SPREAD_POSITION_BINS),
            "time_weighted_spread": "hold valid touch spread to next book/validity event; final sample has no weight",
            "rearm_interpretation": {"0": "zero-rearm upper sensitivity", "250": "aggressive sensitivity",
                                     "500": "baseline research sensitivity", "1000": "conservative sensitivity", "2000": "stress sensitivity"}},
        "original_fill_proxy_audit": audit, "trade_location_distribution": location,
        "trade_arrival_cadence": cadence, "crossing_opportunity_upper_bound": upper,
        "stateful_queue_free_proxy": {"scenarios": results, "identical_rearm_scenario_pairs": identical},
        "warnings": ["No authoritative tick size in capture; continuous prices are not executable guarantees.",
                     "Recovery/restart captures and regressing receive clocks are refused; no lifecycle recovery is invented.",
                     "Completion tolerance residual is reported separately and never booked as filled quantity.",
                     "Numeric JSON quantities are float presentation values; Decimal string fields in the ledger "
                     "preserve the economic arithmetic for exact reconciliation.",
                     "Ignored waiting/cooldown trades count only the taker direction relevant to that side; "
                     "pre-placement waits have no placement relation and are included only in ALL."],
        "limitations": list(LIMITATIONS),
    }
    for symbol in config.symbols:
        books = [event for event in events if event.symbol == symbol and event.kind == "MARKET_BOOK"]
        if len(books) > 1:
            wall_duration = books[-1].wall_ms - books[0].wall_ms
            mono_duration = (books[-1].monotonic_ns - books[0].monotonic_ns) / 1_000_000
            if wall_duration != mono_duration:
                report["warnings"].append(f"{symbol}: receive wall vs monotonic window difference "
                    f"{wall_duration - mono_duration:.6f} ms. Horizons/cooldown use wall receive time; "
                    "causality and book age use monotonic receive time. Both window lengths are exported.")
    return report, ledger


def markdown_report(report):
    """Concise baseline and sensitivity tables; no parameter selection or ranking."""
    lines = ["# Quote-distance / fill-proxy analyzer v1", "",
             "Offline research diagnostics. No actual fills, fees or P&L.", "",
             f"Capture: `{report['metadata']['session_id']}`; COMPLETE, schema 2, reconciled counts.",
             f"Health: {json.dumps(report['capture_validation'], sort_keys=True)}", "",
             "## Original proxy and trade location", "",
             "| Symbol | Side | Trades | Inside/all % | Inside/matched % | Touch/through | Opposite | No causal book | Book age p50/p99 ms | Mid displacement p50 bps | Within 50% half-spread % |",
             "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    notes = []
    def fmt(value):
        return "n/a" if value is None else f"{value:.3f}"
    for symbol, groups in report["original_fill_proxy_audit"].items():
        for side, group in groups.items():
            loc = report["trade_location_distribution"][symbol][side]
            age = group["pre_trade_book_age_ms"]
            inside = group["inside_spread_fraction_of_all_trades"]
            matched = group["inside_spread_fraction_of_matched_trades"]
            central = loc["within_fraction_of_half_spread"]["0.5"]
            counts = group["classifications"]
            touch = counts.get("TOUCH_OR_THROUGH_BID", 0) + counts.get("TOUCH_OR_THROUGH_ASK", 0)
            no_book = counts.get("NO_CAUSAL_VALID_BOOK", 0) + counts.get("LINEAGE_GENERATION_MISMATCH", 0)
            lines.append(f"| {symbol} | {side} | {group['trade_count']} | {fmt(100*inside) if inside is not None else 'n/a'} | "
                         f"{fmt(100*matched) if matched is not None else 'n/a'} | {touch} | {counts.get('OPPOSITE_OR_ANOMALOUS', 0)} | "
                         f"{no_book} | {fmt(age['p50'])}/{fmt(age['p99'])} | "
                         f"{fmt(loc['trade_minus_mid_bps']['p50'])} | {fmt(100*central) if central is not None else 'n/a'} |")
            notes.append(f"{symbol} {side}: spread-position bins {json.dumps(loc['spread_position_histogram'])}.")
        cadence = report["trade_arrival_cadence"][symbol]
        spread = report["trade_location_distribution"][symbol]["time_weighted_quoted_spread_bps"]
        notes.extend(["", f"{symbol}: spread time-weighted p50/p90 {fmt(spread['p50'])}/{fmt(spread['p90'])} bps; "
            f"{cadence['distinct_local_receive_timestamp_batches']} trade batches, mean {fmt(cadence['trades_per_batch']['mean'])} trades/batch, "
            f"inter-batch p50/p90 {fmt(cadence['inter_batch_interval_ms']['p50'])}/{fmt(cadence['inter_batch_interval_ms']['p90'])} ms.", ""])
    lines.extend([""] + notes)
    lines.extend(["## A: crossing opportunity upper bound", "",
                  "TRADED_FLOW_REACHING_PRICE_REGION; these are trade notionals, not simulated fills.", "",
                  "| Symbol | Mode | d bps | BID/ASK crossings | BID/ASK traded notional |",
                  "|---|---|---:|---:|---:|"])
    for s in report["crossing_opportunity_upper_bound"]:
        bid, ask = s["sides"]["BID"], s["sides"]["ASK"]
        lines.append(f"| {s['symbol']} | {s['tick_mode']} | {s['distance_bps']} | "
                     f"{bid['crossing_trade_count']}/{ask['crossing_trade_count']} | "
                     f"{fmt(bid['total_trade_notional'])}/{fmt(ask['total_trade_notional'])} |")
    lines.append("")
    lines.extend(["## Stateful proxy: 500 ms baseline sensitivity, placement relations kept separate", "",
        "Not calibrated latency. All rows are QUEUE_FREE_PLAUSIBLE_FILL.", "",
        "| Symbol | Mode | d bps | Side | Relation | Orders | Partial/complete events | Filled notional | Entry p50 bps | Markout 1s/5s p50 (samples) |",
        "|---|---|---:|---|---|---:|---:|---:|---:|---:|"])
    for scenario in report["stateful_queue_free_proxy"]["scenarios"]:
        if scenario["rearm_delay_ms"] != 500:
            continue
        for side in SIDES:
            for relation in RELATIONS:
                m = scenario["sides"][side][relation]
                lines.append(f"| {scenario['symbol']} | {scenario['tick_mode']} | {scenario['distance_bps']} | {side} | {relation} | "
                    f"{m['orders_placed']} | {m['partial_fill_event_count']}/{m['complete_fill_event_count']} | "
                    f"{fmt(m['total_simulated_filled_notional'])} | {fmt(m['realized_entry_edge_bps_at_fill']['p50'])} | "
                    f"{fmt(m['markout_1s_bps']['p50'])} ({m['valid_markout_1s_samples']}) / "
                    f"{fmt(m['markout_5s_bps']['p50'])} ({m['valid_markout_5s_samples']}) |")
    lines.extend(["", "## Rearm sensitivity: combined BID + ASK diagnostics", "",
                  "| Symbol | Mode | d bps | Delay ms | Window s | Complete orders | Filled notional | Net filled base |",
                  "|---|---|---:|---:|---:|---:|---:|---:|"])
    for s in report["stateful_queue_free_proxy"]["scenarios"]:
        m = s["combined"]["ALL"]
        lines.append(f"| {s['symbol']} | {s['tick_mode']} | {s['distance_bps']} | {s['rearm_delay_ms']} | "
                     f"{fmt(s['observation_window_seconds'])} | {m['complete_orders']} | {fmt(m['total_simulated_filled_notional'])} | "
                     f"{fmt(s['net_filled_base_bid_minus_ask']['base_quantity'])} |")
    lines.extend(["", "Identical economic and placement histories (IDs/delay labels excluded):", ""])
    for pair in report["stateful_queue_free_proxy"]["identical_rearm_scenario_pairs"]:
        lines.append(f"- {pair['symbol']} {pair['tick_mode']} d={pair['distance_bps']}: {pair['delays_ms']} ms")
    lines.extend(["", "## Upper bound and ledger", "",
        "A counts traded flow reaching a floating price region, not filled notional. B consumes finite resting size; "
        "Excess trade volume is discarded; a later book rearms the side using only subsequent trades.",
        f"Ledger: {json.dumps(report.get('ledger', {}), sort_keys=True)}", "", "## Limitations", ""])
    lines.extend(f"- {line}" for line in report["limitations"] + report["warnings"])
    return "\n".join(lines) + "\n"


def write_outputs(report, ledger, output_json: Path, output_md: Path, output_ledger: Path):
    """Stable JSON/JSONL, strict finite output, ledger referenced rather than duplicated."""
    for path in (output_json, output_md, output_ledger):
        path.parent.mkdir(parents=True, exist_ok=True)
    with output_ledger.open("w", encoding="utf-8", newline="\n") as stream:
        for fill in ledger:
            stream.write(json.dumps(fill, sort_keys=True, allow_nan=False) + "\n")
    report["ledger"] = {"path": str(output_ledger.resolve()), "row_count": len(ledger), "sha256": sha256_file(output_ledger)}
    output_json.write_text(json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    output_md.write_text(markdown_report(report), encoding="utf-8", newline="\n")
