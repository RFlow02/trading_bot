"""Offline attribution of warm-up latency and DEPTH_STALE rejections from existing attempt telemetry.

python -B -s docs/RESEARCH_PIPELINE_V2_ARCHITECTURE/evidence/warmup_freshness_attribution.py CAMPAIGN_DIR OUTPUT_JSON

Reads only already-recorded, digest-verified telemetry (Market Data Calibration V1); no network.
For each window: when the book reached VALIDATING / ACTIVE, when the first trade was received, which condition
was the last to be satisfied before READY; and, for DEPTH_STALE rejections in observation, whether the book was
ACTIVE, the ticker fresh and whether any depth watch return arrived since the previous attempt.
"""
import hashlib
import json
from pathlib import Path
import sys


def load(window):
    sidecar = window / "session.json.attempts"
    manifest = json.loads((sidecar / "manifest.json").read_bytes())
    raw = (sidecar / "attempts.ndjson").read_bytes()
    if hashlib.sha256(raw).hexdigest() != manifest["evidence_sha256"]:
        raise ValueError(f"{window.name}: telemetry digest mismatch")
    return manifest, [json.loads(line) for line in raw.splitlines()]


def bit(manifest, name):
    return 1 << manifest["reasons"].index(name)


def analyze(window):
    manifest, rows = load(window)
    fields = manifest["required_ready_fields"]
    trade_bits = sum(1 << fields.index(f) for f in ("trade_timestamp_ms", "trade_received_ms"))
    depth_bits = sum(1 << fields.index(f) for f in ("bid_depth", "ask_depth", "depth_timestamp_ms", "depth_received_ms"))
    warm = [r for r in rows if r["phase"] == "WARMUP" and r["ready"] is not None]
    start = warm[0]["policy_now_ms"] if warm else None
    first = lambda pred: next(((r["policy_now_ms"] - start) / 1000 for r in warm if pred(r)), None)
    ready_at = first(lambda r: r["ready"] and r["fresh"])
    milestones = dict(
        validating_s=first(lambda r: r["book_state"] in ("VALIDATING", "ACTIVE")),
        active_s=first(lambda r: r["book_state"] == "ACTIVE"),
        first_trade_s=first(lambda r: not (r["missing_ready_mask"] & trade_bits)),
        depth_present_s=first(lambda r: not (r["missing_ready_mask"] & depth_bits)),
        ready_and_fresh_s=ready_at)
    candidates = {k: v for k, v in milestones.items() if k in ("active_s", "first_trade_s") and v is not None}
    binding = max(candidates, key=candidates.get) if candidates and ready_at is not None else None
    obs = [r for r in rows if r["phase"] == "OBSERVATION"]
    depth_stale = [r for r in obs if r["reasons"] & bit(manifest, "DEPTH_STALE")]
    previous = {}
    unchanged = 0
    for r in obs:
        if r in depth_stale and previous and r["updates"][1] == previous["updates"][1]:
            unchanged += 1
        previous = r
    ticker_fresh = [r for r in depth_stale if r["ages"][0] is not None and 0 <= r["ages"][0] <= 2000]
    active = [r for r in depth_stale if r["book_state"] == "ACTIVE"]
    only_depth = [r for r in depth_stale if r["reasons"] == bit(manifest, "DEPTH_STALE")]
    span_s = (obs[-1]["policy_now_ms"] - obs[0]["policy_now_ms"]) / 1000 if len(obs) > 1 else None
    return dict(window=window.name, warmup_attempts=len(warm), milestones=milestones, binding_last_condition=binding,
                observation_attempts=len(obs), depth_stale=len(depth_stale),
                depth_stale_book_active=len(active), depth_stale_ticker_fresh=len(ticker_fresh),
                depth_stale_only_cause=len(only_depth),
                depth_stale_without_new_depth_return_since_previous_attempt=unchanged,
                depth_returns_per_s=(obs[-1]["updates"][1] - obs[0]["updates"][1]) / span_s if span_s else None,
                ticker_returns_per_s=(obs[-1]["updates"][0] - obs[0]["updates"][0]) / span_s if span_s else None,
                trade_events_per_s=(obs[-1]["updates"][3] - obs[0]["updates"][3]) / span_s if span_s else None)


def main():
    root, output = Path(sys.argv[1]), Path(sys.argv[2])
    windows = sorted(p for p in (root / "windows").iterdir() if p.is_dir())
    result = dict(schema="STARK_WARMUP_FRESHNESS_ATTRIBUTION_V1", windows=[analyze(w) for w in windows])
    totals = {k: sum(w[k] for w in result["windows"]) for k in (
        "observation_attempts", "depth_stale", "depth_stale_book_active", "depth_stale_ticker_fresh",
        "depth_stale_only_cause", "depth_stale_without_new_depth_return_since_previous_attempt")}
    result["totals"] = totals
    result["binding_counts"] = {k: sum(w["binding_last_condition"] == k for w in result["windows"])
                                for k in ("active_s", "first_trade_s", None)}
    output.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    for w in result["windows"]:
        m = w["milestones"]
        print(w["window"], m, "binding:", w["binding_last_condition"], "| depth_stale", w["depth_stale"],
              "active", w["depth_stale_book_active"], "tickerFresh", w["depth_stale_ticker_fresh"],
              "noNewDepth", w["depth_stale_without_new_depth_return_since_previous_attempt"],
              "rates d/t/tr", [round(x, 3) if x is not None else None for x in
                                (w["depth_returns_per_s"], w["ticker_returns_per_s"], w["trade_events_per_s"])])
    print("TOTALS", totals, result["binding_counts"])


if __name__ == "__main__":
    main()
