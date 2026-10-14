"""Bounded descriptive accumulators over existing immutable recorder states."""
from bisect import bisect_right
from collections import Counter
import json
import math

from quote_engine.quote_files.quote_engine import (
    calculate_market_geometry, build_side_geometry, quantize_price,
)

NS_MS = 1_000_000


class Scalar:
    def __init__(self):
        self.count = 0
        self.total = self.minimum = self.maximum = None

    def add(self, value):
        if value is None:
            return
        if not math.isfinite(value):
            raise ValueError("nonfinite descriptive scalar")
        self.count += 1
        self.total = value if self.total is None else self.total + value
        self.minimum = value if self.minimum is None else min(self.minimum, value)
        self.maximum = value if self.maximum is None else max(self.maximum, value)

    def result(self):
        return dict(count=self.count, minimum=self.minimum, maximum=self.maximum,
                    mean=self.total / self.count if self.count else None)


def features(book, tick, reference):
    """Geometry only through frozen Quote owner; no quote decisions or orders."""
    bid, ask = book.bids[0][0], book.asks[0][0]
    mid, spread, half = calculate_market_geometry(bid, ask)
    bid_base = sum(level[1] for level in book.bids)
    ask_base = sum(level[1] for level in book.asks)
    bid_usdt = sum(level[0] * level[1] for level in book.bids)
    ask_usdt = sum(level[0] * level[1] for level in book.asks)
    coverage, distances = [], []
    for side, touch in (("BID", bid), ("ASK", ask)):
        geometry = build_side_geometry(mid, half, reference["num_levels"],
            reference["bid_k" if side == "BID" else "ask_k"],
            reference["bid_step" if side == "BID" else "ask_step"], side)
        edge = touch * (1 - book.record_band_bps / 10000 if side == "BID"
                        else 1 + book.record_band_bps / 10000)
        for level, price, distance in geometry:
            price = quantize_price(price, tick, side) if price > 0 else price
            coverage.append(price > 0 and (edge <= price <= touch if side == "BID" else touch <= price <= edge))
            distances.append(dict(side=side, level=level, price=price,
                                  touch_distance_bps=abs(price - touch) * 10000 / touch,
                                  in_recorded_band=coverage[-1]))
    return dict(spread_bps=spread, visible_bid_base=bid_base, visible_ask_base=ask_base,
                visible_bid_usdt=bid_usdt, visible_ask_usdt=ask_usdt,
                visible_notional_imbalance=(bid_usdt - ask_usdt) / (bid_usdt + ask_usdt),
                bid_levels=len(book.bids), ask_levels=len(book.asks),
                reference_band_covered=all(coverage), reference_levels_in_band=sum(coverage),
                reference_distances=distances)


class IntervalWriter:
    """Merge only consecutive equal classifications. Never bridge censored time."""
    def __init__(self, path, max_examples=10):
        self.file = path.open("x", encoding="utf-8", newline="\n")
        self.pending = None
        self.counts = Counter()
        self.durations = Counter()
        self.examples = []
        self.max_examples = max_examples

    def add(self, start, end, reasons, covered):
        if end <= start:
            return
        key = (tuple(reasons), covered)
        if self.pending and self.pending["end_ns"] == start and self.pending["key"] == key:
            self.pending["end_ns"] = end
            return
        self.flush()
        self.pending = dict(start_ns=start, end_ns=end, key=key)

    def flush(self):
        if not self.pending:
            return
        row = self.pending
        reasons, covered = row.pop("key")
        row.update(status="PASS" if not reasons else "NOT_EVALUABLE",
                   reasons=list(reasons), reference_band_covered=covered,
                   qualification_scope="LOCAL_IMMUTABLE_OBSERVATIONS_ONLY")
        self.file.write(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n")
        self.counts[row["status"]] += 1
        seconds = (row["end_ns"] - row["start_ns"]) / 1e9
        self.durations[row["status"]] += seconds
        if row["status"] == "PASS" and covered:
            self.durations["PASS_REFERENCE_BAND"] += seconds
        if row["status"] != "PASS":
            self.durations["|".join(reasons)] += seconds
        if len(self.examples) < self.max_examples:
            self.examples.append(row.copy())
        self.pending = None

    def close(self):
        self.flush()
        self.file.close()
        return dict(interval_counts=dict(self.counts), duration_seconds=dict(self.durations),
                    examples=self.examples)


class SymbolObservations:
    def __init__(self, symbol, path, config, tick):
        self.symbol, self.config, self.tick = symbol, config, tick
        self.writer = IntervalWriter(path, config["max_examples"])
        self.active = False
        self.lineage = self.transport = self.generation = None
        self.book = self.ticker = None
        self.book_received = self.ticker_received = None
        self.book_bound = False
        self.last_ns = None
        self.current_features = None
        self.book_id = self.measured_book_id = None
        self.counts = Counter()
        self.scalar = {name: Scalar() for name in ("spread_bps", "visible_bid_base", "visible_ask_base",
            "visible_bid_usdt", "visible_ask_usdt", "visible_notional_imbalance", "bid_levels", "ask_levels")}
        self.edges = config["spread_histogram_edges_bps"]
        self.hist_count = Counter()
        self.hist_ns = Counter()
        self.weighted_spread = self.qualified_ns = 0
        self.spread_run = self.depth_run = None
        self.spread_persistence = Scalar()
        self.depth_persistence = Scalar()
        self.last_metrics = None
        self.geometry_examples = []

    def reasons_at(self, now):
        reasons = []
        if not self.active:
            reasons.append("BOOK_NOT_ACTIVE")
        if self.book is None:
            reasons.append("BOOK_UNOBSERVED")
        elif not self.book_bound:
            reasons.append("BOOK_NATIVE_BINDING_UNQUALIFIED")
        if self.ticker is None:
            reasons.append("TICKER_UNOBSERVED_OR_INVALID")
        if self.book_received is not None and now >= self.book_received + self.config["fresh_book_ms"] * NS_MS:
            reasons.append("BOOK_STALE")
        if self.ticker_received is not None and now >= self.ticker_received + self.config["fresh_ticker_ms"] * NS_MS:
            reasons.append("TICKER_STALE")
        return tuple(reasons)

    def _features(self):
        if self.current_features is None:
            self.current_features = features(self.book, self.tick, self.config["reference"])
        return self.current_features

    def measure_book(self, now):
        if self.reasons_at(now) or self.measured_book_id == self.book_id:
            return
        f = self._features()
        self.measured_book_id = self.book_id
        self.counts["qualified_book_observations"] += 1
        self.counts["reference_all_six_in_band_observations"] += int(f["reference_band_covered"])
        self.counts["reference_levels_in_band"] += f["reference_levels_in_band"]
        for name, scalar in self.scalar.items():
            scalar.add(f[name])
        bucket = min(len(self.edges) - 2, max(0, bisect_right(self.edges, f["spread_bps"]) - 1))
        self.hist_count[bucket] += 1
        if not f["reference_band_covered"] and len(self.geometry_examples) < self.config["max_examples"]:
            self.geometry_examples.append(dict(available_ns=now, distances=f["reference_distances"]))

    def _end_runs(self, now):
        for name, scalar in (("spread_run", self.spread_persistence), ("depth_run", self.depth_persistence)):
            run = getattr(self, name)
            if run:
                scalar.add((now - run[1]) / 1e9)
                setattr(self, name, None)
        self.last_metrics = None

    def advance(self, now):
        if self.last_ns is None:
            self.last_ns = now
            return
        if now < self.last_ns:
            raise ValueError("conservative availability regressed")
        points = [self.last_ns, now]
        for received, age in ((self.book_received, self.config["fresh_book_ms"]),
                              (self.ticker_received, self.config["fresh_ticker_ms"])):
            if received is not None and self.last_ns < received + age * NS_MS < now:
                points.append(received + age * NS_MS)
        points = sorted(set(points))
        for left, right in zip(points, points[1:]):
            reasons = self.reasons_at(left)
            f = self._features() if not reasons else None
            self.writer.add(left, right, reasons, f["reference_band_covered"] if f else None)
            if f:
                dt = right - left
                self.qualified_ns += dt
                self.weighted_spread += f["spread_bps"] * dt
                bucket = min(len(self.edges) - 2, max(0, bisect_right(self.edges, f["spread_bps"]) - 1))
                self.hist_ns[bucket] += dt
                for name, value, scalar in (("spread_run", f["spread_bps"], self.spread_persistence),
                        ("depth_run", (f["visible_bid_usdt"], f["visible_ask_usdt"]), self.depth_persistence)):
                    run = getattr(self, name)
                    if run is None or run[0] != value:
                        if run is not None:
                            scalar.add((left - run[1]) / 1e9)
                        setattr(self, name, (value, left))
            else:
                self._end_runs(left)
        self.last_ns = now

    def lifecycle(self, payload, generation):
        self.generation = generation
        if payload.book_validity == "ACTIVE" and payload.event.value in ("DATA_VALID", "BOOK_STATE"):
            if (payload.book_lineage_id, payload.transport_generation) != (self.lineage, self.transport):
                self.book = None
                self.book_received = None
                self.current_features = None
            self.active = True
            self.lineage, self.transport = payload.book_lineage_id, payload.transport_generation
        elif payload.event.value in ("STREAM_START", "STREAM_STOP", "STREAM_FAILURE", "DATA_INVALID_GAP") or payload.book_validity != "ACTIVE":
            self.active = False
            if "depth" in payload.channels:
                self.book = None
                self.book_received = None
                self.current_features = None
            if "ticker" in payload.channels:
                self.ticker = None
                self.ticker_received = None

    def update_book(self, payload, timing, generation, bound, record_id):
        self.book, self.book_received = payload, timing.local_received_monotonic_ns
        self.current_features = None
        self.book_id = record_id
        self.book_bound = (bound and self.active and generation == self.generation
            and payload.book_lineage_id == self.lineage and payload.transport_generation == self.transport)
        self.measure_book(timing.writer_dequeued_monotonic_ns)

    def update_ticker(self, payload, timing):
        valid = (payload.best_bid is not None and payload.best_ask is not None
            and 0 < payload.best_bid < payload.best_ask
            and all(value is None or value >= 0 for value in (payload.bid_quantity, payload.ask_quantity)))
        self.counts["invalid_ticker_observations"] += int(not valid)
        self.ticker = payload if valid else None
        self.ticker_received = timing.local_received_monotonic_ns
        self.measure_book(timing.writer_dequeued_monotonic_ns)

    def trade(self, now, duplicate=False):
        self.counts["observed_trade_records"] += 1
        if not duplicate and not self.reasons_at(now):
            self.counts["observed_trades_in_qualified_local_intervals"] += 1

    def finish(self):
        self._end_runs(self.last_ns or 0)
        intervals = self.writer.close()
        duration = self.qualified_ns / 1e9
        return dict(symbol=self.symbol, counts=dict(self.counts), intervals=intervals,
            measurement_scope="QUALIFIED_LOCAL_OBSERVATIONS; RECEIVE_HOLD_AND_VENUE_RATE_ARE_PROXIES",
            qualified_local_seconds=duration,
            metrics={name: value.result() for name, value in self.scalar.items()},
            spread_time_weighted_bps=self.weighted_spread / self.qualified_ns if self.qualified_ns else None,
            spread_histogram=[dict(lower_bps=a, upper_bps=b, upper_exclusive=True,
                observations=self.hist_count[i], held_seconds=self.hist_ns[i] / 1e9)
                for i, (a, b) in enumerate(zip(self.edges, self.edges[1:]))],
            observed_trade_rate_per_minute=60 * self.counts["observed_trades_in_qualified_local_intervals"] / duration if duration else None,
            trade_rate_status="DESCRIPTIVE_PROXY_FEED_COMPLETENESS_NOT_QUALIFIED",
            zero_trades_interpretation="NO_OBSERVED_TRADE_IS_NOT_EVIDENCE_OF_LOSS_OR_ZERO_VENUE_ACTIVITY",
            spread_persistence_seconds=self.spread_persistence.result(),
            visible_depth_persistence_seconds=self.depth_persistence.result(),
            out_of_band_examples=self.geometry_examples)


def intersect_intervals(paths, output, *, require_reference=False, max_examples=10):
    """K-way streaming intersection of disjoint ordered qualified intervals."""
    files = [path.open(encoding="utf-8") for path in paths]
    def next_valid(source):
        for line in source:
            row = json.loads(line)
            if row["status"] == "PASS" and (not require_reference or row["reference_band_covered"]):
                return row
        return None
    rows = [next_valid(source) for source in files]
    duration = count = 0
    examples = []
    try:
        with output.open("x", encoding="utf-8", newline="\n") as destination:
            while all(row is not None for row in rows):
                left, right = max(row["start_ns"] for row in rows), min(row["end_ns"] for row in rows)
                if right > left:
                    row = dict(start_ns=left, end_ns=right, status="PASS",
                        qualification_scope="SIMULTANEOUS_LOCAL_OBSERVATIONS_ONLY",
                        require_reference_band=require_reference)
                    destination.write(json.dumps(row, sort_keys=True) + "\n")
                    count += 1
                    duration += right - left
                    if len(examples) < max_examples:
                        examples.append(row)
                for index, row in enumerate(rows):
                    if row["end_ns"] == right:
                        rows[index] = next_valid(files[index])
    finally:
        for source in files:
            source.close()
    return dict(interval_count=count, duration_seconds=duration / 1e9, examples=examples)
