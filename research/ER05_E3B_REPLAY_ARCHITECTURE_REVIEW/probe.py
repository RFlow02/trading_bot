"""ER05-E3B: read-only measurements behind the replay architecture review.

No network, no writes outside the given output file, no change to any input.
Usage (from the trading_bot root, pinned runtime):
    python -B -s -m research.ER05_E3B_REPLAY_ARCHITECTURE_REVIEW.probe <output.json>
"""
import base64
from collections import Counter, defaultdict
import glob
import hashlib
import json
from pathlib import Path
import sys

from market_data.market_files.mexc_d1_decoder import MexcD1Decoder

EVIDENCE = Path(__file__).resolve().parents[3] / "stark_evidence"
E2A = EVIDENCE / "er05_e2a" / "run_20261014_102759"
D1 = EVIDENCE / "d1_4b6" / "public_shadow"
D3_TRACE = Path(__file__).resolve().parents[1] / "ER05_D3_MAKER_ARRIVAL_QUALIFICATION" / "results" / "fee_0" / "TRACE.json"


def quantiles(values, points=(0, .01, .5, .99, 1), digits=1):
    values = sorted(values)
    if not values:
        return None
    return {f"p{round(p * 100, 1):g}": round(values[min(len(values) - 1, int(p * len(values)))], digits) for p in points}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def e2a_frames():
    """One pass over the native payloads with the pinned descriptor; no symbol restriction."""
    message_class = MexcD1Decoder()._message_class
    counts, trades, ids, duplicates, conflicts, after_send = Counter(), Counter(), defaultdict(dict), Counter(), Counter(), Counter()
    publication_lag, wall_minus_send = defaultdict(list), defaultdict(list)
    envelope, first = {}, None
    last_send, regressions, last_version, version_gaps = {}, Counter(), {}, Counter()
    last_receive, max_silence = {}, defaultdict(float)
    ticker_vs_depth, ticker_repeats, previous_ticker = defaultdict(Counter), Counter(), {}
    for line in open(E2A / "frames.ndjson", "rb"):
        frame = json.loads(line)
        clock = frame["receipt"]["clock"]
        message = message_class()
        message.ParseFromString(base64.b64decode(frame["frame_base64"]))
        body, symbol, send = message.WhichOneof("body"), message.symbol, message.sendTime
        key = f"{symbol}|{body}"
        counts[key] += 1
        receive_ms = clock["monotonic_after_ns"] / 1e6
        first = receive_ms if first is None else first
        wall_minus_send[key].append(clock["wall_ns"] / 1e6 - send)
        bucket = (symbol, int((receive_ms - first) // 300_000))
        envelope[bucket] = min(envelope.get(bucket, receive_ms - send), receive_ms - send)
        if key in last_send and send < last_send[key]:
            regressions[key] += 1
        last_send[key] = send
        if key in last_receive:
            max_silence[key] = max(max_silence[key], receive_ms - last_receive[key])
        last_receive[key] = receive_ms
        if body == "publicAggreDeals":
            for deal in message.publicAggreDeals.deals:
                trades[symbol] += 1
                content = (deal.price, deal.quantity, deal.tradeType, deal.time)
                publication_lag[symbol].append(send - deal.time)
                if deal.time > send:
                    after_send[symbol] += 1
                seen = ids[symbol].get(deal.tradeId)
                if seen is None:
                    ids[symbol][deal.tradeId] = content
                elif seen == content:
                    duplicates[symbol] += 1
                else:
                    conflicts[symbol] += 1
        elif body == "publicAggreDepths":
            depth = message.publicAggreDepths
            if symbol in last_version and int(depth.fromVersion) != last_version[symbol] + 1:
                version_gaps[symbol] += 1
            last_version[symbol] = int(depth.toVersion)
        else:
            ticker = message.publicAggreBookTicker
            version = int(ticker.version)
            state = (ticker.bidPrice, ticker.bidQuantity, ticker.askPrice, ticker.askQuantity, version)
            ticker_repeats[symbol] += previous_ticker.get(symbol) == state
            previous_ticker[symbol] = state
            if symbol in last_version:
                delta = version - last_version[symbol]
                ticker_vs_depth[symbol]["equal" if delta == 0 else "ticker_ahead" if delta > 0 else "ticker_behind"] += 1
    symbols = sorted({s for s, _ in envelope})
    return dict(
        frames=dict(sorted(counts.items())), trades=dict(trades),
        unique_trade_ids={s: len(v) for s, v in ids.items()},
        trade_id_duplicates_same_content=dict(duplicates), trade_id_conflicts=dict(conflicts),
        trade_time_after_publication=dict(after_send),
        trade_id_examples={s: next(iter(v)) for s, v in ids.items()},
        publication_minus_trade_time_ms={s: quantiles(v, (0, .5, .99, 1)) for s, v in publication_lag.items()},
        send_time_regressions=dict(regressions), depth_version_gaps_after_first=dict(version_gaps),
        max_receive_silence_ms={k: round(v, 1) for k, v in sorted(max_silence.items())},
        local_wall_minus_send_ms={k: quantiles(v) for k, v in sorted(wall_minus_send.items())},
        lower_envelope_drift_ms_per_5min_bucket={s: [round(envelope[(s, b)] - envelope[(s, 0)], 1)
            for b in sorted(b for t, b in envelope if t == s)] for s in symbols},
        ticker_version_vs_latest_depth_version={s: dict(c) for s, c in ticker_vs_depth.items()},
        ticker_frames_identical_to_previous=dict(ticker_repeats),
    )


def e2a_rest():
    """Is any REST timestamp usable as a server-clock sample inside its local bracket?"""
    rows = []
    for line in open(E2A / "public_rest.ndjson", encoding="utf-8"):
        record = json.loads(line)
        body = record.get("response") or {}
        server = body.get("serverTime", body.get("timestamp"))
        start, end = record["started"]["wall_ns"] / 1e6, record["finished"]["wall_ns"] / 1e6
        rows.append(dict(url=record["url"].split("api.mexc.com")[1], rtt_ms=round(end - start, 1),
                         server_ms=server, offset_interval_ms=None if server is None else [round(server - end, 1), round(server - start, 1)],
                         server_before_request=None if server is None else server < start))
    depth = [r["offset_interval_ms"] for r in rows if r["url"].startswith("/api/v3/depth")]
    return dict(requests=rows, depth_offset_intervals_intersect=max(i[0] for i in depth) <= min(i[1] for i in depth))


def d1_processing():
    delays = defaultdict(list)
    for line in open(D1 / "frames.ndjson", "rb"):
        frame = json.loads(line)
        delays[f"{frame['disposition']}|{frame['book_state']}"].append(
            (frame["available_at"]["monotonic_after_ns"] - frame["receipt"]["clock"]["monotonic_after_ns"]) / 1e6)
    return {k: dict(n=len(v), **quantiles(v, (.5, .99, 1), 3)) for k, v in sorted(delays.items())}


def rest_rtt():
    rtts = []
    for path in sorted(glob.glob(str(EVIDENCE / "**" / "clock_samples.ndjson"), recursive=True)):
        for line in open(path, encoding="utf-8"):
            record = json.loads(line)
            if record.get("status") == "VALID" and record.get("rtt_ms") is not None:
                rtts.append(record["rtt_ms"])
    return dict(valid_samples=len(rtts), rtt_ms=quantiles(rtts, (0, .1, .5, .9, 1)))


def frontier_lag():
    trace = json.loads(D3_TRACE.read_text(encoding="utf-8"))
    lags, compensation, widths = [], [], []
    for cycle in trace["cycles"]:
        if "accounting" not in cycle:
            continue
        lower, upper = cycle["exchange_interval_ms"]
        compensation.append(cycle["compensation_ms"])
        widths.append(upper - lower)
        lags += [lower - r["exchange_ms"] for r in cycle["responses"] if r.get("fill_id")]
    return dict(params={k: trace["header"]["params"][k] for k in ("cadence_ms", "publication_delay_ms", "latency")},
                fills=len(lags), decision_lower_bound_minus_fill_exchange_ms=quantiles(lags, (0, .5, .9, 1), 0),
                compensation_ms=quantiles(compensation, (0, .5, 1), 0), exchange_interval_width_ms=quantiles(widths, (0, .5, 1), 0))


def main():
    metadata = json.loads((E2A / "market_metadata.json").read_text(encoding="utf-8"))
    markets = metadata if isinstance(metadata, list) else metadata.get("markets", metadata)
    markets = markets.values() if isinstance(markets, dict) else markets
    venue = {m["symbol"]: dict(maker=m.get("maker"), taker=m.get("taker"), precision=m.get("precision"),
                               order_types=(m.get("info") or {}).get("orderTypes"))
             for m in markets if isinstance(m, dict) and "symbol" in m}
    result = dict(
        inputs=dict(e2a_manifest_sha256=sha256(E2A / "manifest.json"), e2a_frames_sha256=sha256(E2A / "frames.ndjson"),
                    d1_frames_sha256=sha256(D1 / "frames.ndjson"), d3_trace_sha256=sha256(D3_TRACE)),
        e2a_native_frames=e2a_frames(), e2a_rest_clock=e2a_rest(), e2a_venue_metadata=venue,
        d1_4b6_receive_to_available_ms=d1_processing(), mexc_rest_rtt=rest_rtt(), er05_d3_frontier_lag=frontier_lag())
    Path(sys.argv[1]).write_text(json.dumps(result, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print("written", sys.argv[1])


if __name__ == "__main__":
    main()
