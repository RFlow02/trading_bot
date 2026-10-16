"""Offline measurement of live ETH/USDT public trade-ID rates from archived frames (D-LR-9 proposal).

Reads only local evidence files (CausalFrame `frames.ndjson` records, or the raw base64
frames of the ER05_E2A captures, decoded with the pinned MexcD1Decoder). No network.
Synthetic fixtures (trade IDs that are not `<n>X<k>_<n>X<k>`) are reported as live=false.

    python -B -m research.ER05_LONG_RUN_BOUNDED_MEMORY.lr_trade_id_rates OUT.json FRAMES...
"""
import base64
import datetime
import json
import re
import sys
from collections import Counter, deque

from market_data.market_files.mexc_d1_decoder import MexcD1Decoder, MexcDecodeError

LIVE_ID = re.compile(r"^(\d+)X(\d+)_(\d+)X(\d+)$")
CAP = 10000                    # MexcCausalDriver default max_trade_ids
SNOWFLAKE_EPOCH_MS = 1615782235800  # empirical fit, see the proposal; never a contract
HORIZONS_MS = (10_000, 60_000, 300_000)


def frames_of(path):
    """(receive wall ms, trades, opaque deal bytes) per ETHUSDT frame, in receipt order."""
    decoder = MexcD1Decoder()
    with open(path, encoding="utf-8") as f:
        for line in f:
            record = json.loads(line)
            receipt = record["receipt"]
            wall_ms = receipt["clock"]["wall_ns"] // 1_000_000
            if "envelope" in record:
                envelope = record["envelope"]
                trades = [(t["trade_id"], t["price"]["text"], t["quantity"]["text"], t["trade_type"],
                           t["exchange_timestamp_ms"]) for t in envelope["trades"]]
                opaque = sum(40 for x in envelope["opaque_fields"] if "deals[" in x.get("location", ""))
            else:
                try:
                    envelope = decoder.decode(base64.b64decode(record["frame_base64"]), receive_wall_ms=wall_ms,
                                              receive_monotonic_ns=receipt["clock"]["monotonic_after_ns"])
                except MexcDecodeError:  # other symbols of the multi-symbol capture
                    continue
                trades = [(t.trade_id, t.price.text, t.quantity.text, t.trade_type, t.exchange_timestamp_ms)
                          for t in envelope.trades]
                opaque = sum(32 + (len(x.data) if type(x.data) is bytes else 8)
                             for x in envelope.opaque_fields if "deals[" in x.location)
            yield wall_ms, trades, opaque


def quantiles(values):
    if not values:
        return None
    s = sorted(values)
    pick = lambda q: s[int(q * (len(s) - 1))]
    return dict(min=s[0], p50=pick(.5), p99=pick(.99), p999=pick(.999), max=s[-1])


def scan(path):
    seen, arrivals, buckets = {}, [], Counter()
    first = last = max_ts = None
    deals = dup_identical = dup_conflict = regressions = regression_max = 0
    per_frame, accounted, id_lag, old_ids = Counter(), 0, [], 0
    windows = {h: deque() for h in HORIZONS_MS}
    window_peak = dict.fromkeys(HORIZONS_MS, 0)
    live = None
    for wall_ms, trades, opaque in frames_of(path):
        first = wall_ms if first is None else first
        last = wall_ms
        if trades:
            per_frame[len(trades)] += 1
        for trade_id, price, quantity, side, ts in trades:
            deals += 1
            match = LIVE_ID.match(trade_id)
            live = bool(match) if live is None else live
            identity = (price, quantity, side, ts)
            if trade_id in seen:
                dup_identical += seen[trade_id] == identity
                dup_conflict += seen[trade_id] != identity
                continue
            seen[trade_id] = identity
            arrivals.append(wall_ms)
            buckets[(wall_ms - first) // 600_000] += 1
            # MexcCausalDriver identity accounting: 512 + key + price + quantity (+ opaque).
            accounted += 512 + len(trade_id.encode()) + len(price) + len(quantity) + opaque // len(trades)
            if max_ts is not None and ts < max_ts:
                regressions += 1
                regression_max = max(regression_max, max_ts - ts)
            max_ts = ts if max_ts is None else max(max_ts, ts)
            for horizon, window in windows.items():  # exchange-time window ledger, insertion-order eviction
                window.append(ts)
                while window[0] < max_ts - horizon:
                    window.popleft()
                window_peak[horizon] = max(window_peak[horizon], len(window))
            if match:
                lag = ts - SNOWFLAKE_EPOCH_MS - (max(int(match.group(1)), int(match.group(3))) >> 22)
                id_lag.append(lag)
                old_ids += not 0 <= lag <= 1000
    duration_s = (last - first) / 1000 if first is not None else 0
    n = len(seen)

    def peak(window_ms):
        best = j = 0
        for i, wall in enumerate(arrivals):
            while arrivals[j] < wall - window_ms:
                j += 1
            best = max(best, i - j + 1)
        return best

    utc = lambda ms: datetime.datetime.fromtimestamp(ms / 1000, datetime.UTC).strftime("%Y-%m-%dT%H:%MZ")
    rate = n / duration_s if duration_s else None
    return dict(
        path=path, live=live, first_receipt_utc=utc(first), last_receipt_utc=utc(last), duration_s=round(duration_s, 1),
        deals=deals, distinct_ids=n, rate_ids_per_hour=round(rate * 3600) if rate else None,
        hours_to_cap_at_mean_rate=round(CAP / rate / 3600, 2) if rate else None,
        measured_s_to_cap=round((arrivals[CAP - 1] - first) / 1000, 1) if n >= CAP else None,
        new_ids_per_10min=[buckets[i] for i in range(max(buckets) + 1)] if buckets else [],
        peak_new_ids_60s=peak(60_000), peak_new_ids_600s=peak(600_000),
        deals_per_frame_max=max(per_frame) if per_frame else 0,
        dup_identical=dup_identical, dup_conflict=dup_conflict,
        exchange_ts_regressions=regressions, exchange_ts_regression_ms_max=regression_max,
        accounted_identity_bytes_per_id=round(accounted / n, 1) if n else None,
        window_ledger_peak={str(h): window_peak[h] for h in HORIZONS_MS},
        trade_ts_minus_newer_id_time_ms=quantiles(id_lag), ids_without_recent_component=old_ids,
    )


def main(out_path, paths):
    results = [scan(path) for path in paths]
    live = [r for r in results if r["live"]]
    pooled_ids, pooled_s = sum(r["distinct_ids"] for r in live), sum(r["duration_s"] for r in live)
    summary = dict(captures=len(live), distinct_ids=pooled_ids, hours=round(pooled_s / 3600, 2),
                   pooled_ids_per_hour=round(pooled_ids / pooled_s * 3600),
                   dup_identical=sum(r["dup_identical"] for r in live), dup_conflict=sum(r["dup_conflict"] for r in live),
                   exchange_ts_regressions=sum(r["exchange_ts_regressions"] for r in live))
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(dict(summary=summary, captures=results), f, indent=1)
    print(json.dumps(summary))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
