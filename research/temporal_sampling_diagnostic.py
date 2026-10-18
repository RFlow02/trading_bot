"""Strict offline readout of linked attempt telemetry and native Targeted Research buffers."""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import statistics

from market_data.market_files.attempt_telemetry import SCHEMA, REASONS, TIMING_FIELDS, CLOCK_FIELDS, UPDATE_FIELDS
from orchestration.contracts import strict_loads
from research.coverage_integrity_diagnostic import analyze as coverage_audit
from research.markout_tolerance_diagnostic import temporal_trace


def distribution(values):
    ordered = sorted(values)
    def rank(q):
        return ordered[max(0, math.ceil(len(ordered)*q)-1)] if ordered else None
    return dict(count=len(ordered), p50=statistics.median(ordered) if ordered else None,
                p95=rank(.95), p99=rank(.99), min=min(ordered) if ordered else None,
                max=max(ordered) if ordered else None)


def load_linked(report, sidecar):
    """A COMPLETE label alone is insufficient: verify manifest linkage, file bytes and rows."""
    owner = report["attempt_telemetry"]
    if owner.get("status") != "COMPLETE":
        raise ValueError("acquisition declares telemetry unavailable")
    raw_manifest = (Path(sidecar)/"manifest.json").read_bytes()
    if owner.get("status") != "COMPLETE" or hashlib.sha256(raw_manifest).hexdigest() != owner.get("manifest_sha256"):
        raise ValueError("telemetry incomplete or manifest differs from acquisition report")
    manifest = strict_loads(raw_manifest)
    if manifest.get("schema") != SCHEMA or manifest.get("status") != "COMPLETE" or manifest.get("errors"):
        raise ValueError("telemetry is not complete qualified evidence")
    if (manifest["timing_fields"] != list(TIMING_FIELDS) or manifest["clock_fields"] != list(CLOCK_FIELDS)
            or manifest["update_fields"] != list(UPDATE_FIELDS) or manifest["reasons"] != list(REASONS)):
        raise ValueError("unrecognized telemetry field semantics")
    path = Path(sidecar)/"attempts.ndjson"
    if path.stat().st_size+len(raw_manifest) > manifest["limits"]["total_bytes"]:
        raise ValueError("evidence exceeds its declared budget")
    digest, rows = hashlib.sha256(), []
    with path.open("rb") as stream:
        for raw in stream:
            if len(raw) > manifest["limits"]["max_row_bytes"] or not raw.endswith(b"\n"):
                raise ValueError("oversize or truncated attempt row")
            digest.update(raw)
            rows.append(strict_loads(raw))
    if (digest.hexdigest() != manifest["evidence_sha256"] or path.stat().st_size != manifest["evidence_bytes"]
            or len(rows) != manifest["produced_rows"] or len(rows) != manifest["written_rows"] or manifest["lost_rows"]):
        raise ValueError("attempt file digest, size or counts differ")
    seen = set()
    for row in rows:
        identity = (row["phase"], row["attempt"], row["symbol"])
        if identity in seen or row["sid"] != manifest["session_id"] or row["phase"] not in ("WARMUP", "OBSERVATION"):
            raise ValueError("duplicate or inconsistent attempt identity")
        seen.add(identity)
        if row["symbol"] not in report["live_observation_symbols"] or type(row["attempt"]) is not int or row["attempt"] < 1:
            raise ValueError("unobserved instrument or invalid attempt")
        allowed = ({"ACCEPTED", "REJECTED_NATIVE", "RECORD_REJECTED"} if row["phase"] == "OBSERVATION" else
                   {"WARMUP_READY", "WARMUP_REJECTED", "ALREADY_WARM_NOT_REEVALUATED"})
        if row["outcome"] not in allowed:
            raise ValueError("invalid outcome for phase")
        unchecked = row["outcome"] == "ALREADY_WARM_NOT_REEVALUATED"
        if (unchecked and (row["ready"] is not None or row["fresh"] is not None or row["reasons"] != 0)
                or not unchecked and (type(row["ready"]) is not bool or type(row["fresh"]) is not bool)):
            raise ValueError("native evaluation flags unavailable or fabricated")
        if not unchecked:
            usable = row["ready"] and row["fresh"]
            accepted_path = row["outcome"] in ("ACCEPTED", "RECORD_REJECTED", "WARMUP_READY")
            if usable != accepted_path:
                raise ValueError("outcome contradicts native ready/fresh decision")
        if type(row["reasons"]) is not int or not 0 <= row["reasons"] < (1 << len(REASONS)):
            raise ValueError("invalid rejection bitmask")
        t = row["timing"]
        if (len(t) != len(TIMING_FIELDS) or any(type(v) is not int for v in t[:8])
                or not t[0] <= t[1] <= t[6] <= t[7] <= t[5] or t[2] <= 0 or not 0 <= t[4] <= t[5]-t[1]):
            raise ValueError("invalid monotonic timing")
        for start, end in ((t[8], t[9]), (t[10], t[11])):
            if (start is None) != (end is None) or start is not None and not t[6] <= start <= end <= t[7]:
                raise ValueError("invalid record/callback boundaries")
        if len(row["clocks"]) != 7 or len(row["ages"]) != 4 or len(row["updates"]) != len(UPDATE_FIELDS):
            raise ValueError("invalid channel dimensions")
        if any(type(v) is not int or v < 0 for v in row["updates"]):
            raise ValueError("feed counters unavailable")
        for stamp, age in zip(row["clocks"], row["ages"]):
            expected = None if stamp is None else row["policy_now_ms"]-stamp
            if age != expected:
                raise ValueError("recorded channel age differs from native reference clock")
    return manifest, rows


def summarize_phase(rows):
    reasons = Counter(name for row in rows for i, name in enumerate(REASONS) if row["reasons"] & (1 << i))
    overlap = Counter("+".join(name for i, name in enumerate(REASONS) if r["reasons"] & (1 << i))
                      for r in rows if r["reasons"])
    timings = [r["timing"] for r in rows]
    comparisons = [r["identical"] for r in rows if r["identical"] is not None]
    received = {}
    for i, name in enumerate(UPDATE_FIELDS):
        values = [r["updates"][i] for r in rows]
        if any(a > b for a, b in zip(values, values[1:])):
            raise ValueError("channel update counter rolled back")
        received[name] = dict(first=values[0] if values else None, last=values[-1] if values else None,
            between_first_last=values[-1]-values[0] if values else None,
            meaning="observed API watch returns / trade events; not independent market information")
    return dict(attempt_rows=len(rows), native_evaluations=sum(r["ready"] is not None for r in rows),
        outcomes=dict(Counter(r["outcome"] for r in rows)), reasons=dict(reasons), overlapping_reasons=dict(overlap),
        multi_reason_attempts=sum(r["reasons"].bit_count() > 1 for r in rows),
        ages_ms={name:distribution([r["ages"][i] for r in rows if r["ages"][i] is not None])
                 for i, name in enumerate(("ticker", "depth", "flow_heartbeat", "last_trade"))},
        scheduler_oversleep_ms=distribution([(t[1]-t[0]-t[2])/1e6 for t in timings]),
        cumulative_wake_delay_ms=distribution([(t[1]-t[3])/1e6 for t in timings]),
        final_cumulative_wake_delay_ms=(timings[-1][1]-timings[-1][3])/1e6 if timings else None,
        policy_reference_to_capture_ms=distribution([r["capture_wall_ms"]-r["policy_now_ms"] for r in rows]),
        policy_wall_rollback_count=sum(b["policy_now_ms"] < a["policy_now_ms"] for a,b in zip(rows,rows[1:])),
        wall_minus_monotonic_step_ms=distribution([(b["policy_now_ms"]-a["policy_now_ms"])-
            (b["timing"][1]-a["timing"][1])/1e6 for a,b in zip(rows,rows[1:])]),
        loop_body_before_dispatch_ms=distribution([(t[5]-t[1])/1e6 for t in timings]),
        stream_check_ms=distribution([t[4]/1e6 for t in timings]),
        symbol_evaluation_ms=distribution([(t[7]-t[6])/1e6 for t in timings]),
        record_ms=distribution([(t[9]-t[8])/1e6 for t in timings if t[8] is not None]),
        callback_ms=distribution([(t[11]-t[10])/1e6 for t in timings if t[10] is not None]),
        identical_comparisons=len(comparisons), identical_count=sum(comparisons),
        identical_ratio=sum(comparisons)/len(comparisons) if comparisons else None,
        feed_update_counts=received)


def analyze(report, sidecar):
    result = dict(schema="STARK_TEMPORAL_SAMPLING_READOUT_V1", status="UNAVAILABLE", pairs=[],
        semantics=dict(policy_changed=False, scheduling="UNCHANGED_RELATIVE_SLEEP",
            measured="recorded wall/monotonic clocks, native outcomes, ages, watch-return counters, process resources",
            derived="interval geometry, ratios, quantiles, per-cause counts and timing differences",
            counterfactual="400 ms markout uses the exact same native samples; no interpolated 200 ms data",
            unavailable="network versus venue causality; freshness between attempts; independent economic information; unsampled future mid prices"))
    try:
        result["dataset_kind"] = report["metadata"].get("dataset_kind", "SAVED_ACQUISITION")
        if report["metadata"].get("status") != "COMPLETE":
            raise ValueError("native acquisition is incomplete: "+str(report["metadata"].get("status")))
        manifest, rows = load_linked(report, sidecar)
        audit = coverage_audit(report)
        if not audit["baseline_verification"]["passed"]:
            raise ValueError("native profile/Selector baseline diverges")
        result["native_baseline_verification"] = audit["baseline_verification"]
        result["resources_measured"] = manifest["measurements"]
        result["phase_costs_measured"] = manifest["phases"]
        result["markout_costs_measured"] = manifest["stage_costs"]
        result["disk"] = dict(evidence_bytes=manifest["evidence_bytes"], manifest_bytes=(Path(sidecar)/"manifest.json").stat().st_size,
                              lost_rows=manifest["lost_rows"], queue_peak=manifest["queue_peak"])
        limits = report["configuration"]["observation"]
        for coverage in audit["pairs"]:
            symbol = coverage["symbol"]
            current = [r for r in rows if r["symbol"] == symbol]
            obs = [r for r in current if r["phase"] == "OBSERVATION"]
            warm = [r for r in current if r["phase"] == "WARMUP"]
            diag = report["observation_diagnostics"][symbol]
            accepted = [r for r in obs if r["outcome"] == "ACCEPTED"]
            checks = dict(attempts=len(obs) == diag["sample_attempts"], records=len(accepted) == diag["recorded_samples"],
                not_ready=sum(r["ready"] is False for r in obs) == diag["skipped_not_ready"],
                not_fresh=sum(r["fresh"] is False for r in obs) == diag["skipped_not_fresh"],
                record_rejected=sum(r["outcome"] == "RECORD_REJECTED" for r in obs) == diag["skipped_record_rejected"],
                warmup=sum(r["ready"] is not None for r in warm) == diag["warmup_attempts"],
                attempt_order=[r["attempt"] for r in obs] == list(range(1, len(obs)+1)))
            if not all(checks.values()):
                raise ValueError(f"{symbol}: telemetry differs from native counters")
            for row in current:
                if row["ready"] is None:  # already-warmed symbols are not rechecked by native warm-up
                    continue
                consumable = row["book_state"] in (None, "ACTIVE")
                fresh = consumable and all(age is not None and 0 <= age <= threshold for age, threshold in zip(
                    row["ages"][:3], (limits["max_ticker_age_ms"], limits["max_depth_age_ms"], limits["max_flow_age_ms"])))
                if row["fresh"] != fresh or row["ready"] != (consumable and row["missing_ready_mask"] == 0):
                    raise ValueError("telemetry snapshot differs from native ready/fresh semantics")
                expected_reasons = 0
                for i, (age, threshold) in enumerate(zip(row["ages"][:3],
                        (limits["max_ticker_age_ms"], limits["max_depth_age_ms"], limits["max_flow_age_ms"]))):
                    if age is None:
                        expected_reasons |= 1 << REASONS.index("CLOCK_MISSING")
                    elif age < 0:
                        expected_reasons |= 1 << REASONS.index("CLOCK_FUTURE")
                    elif age > threshold:
                        expected_reasons |= 1 << i
                if not consumable:
                    expected_reasons |= 1 << REASONS.index("BOOK_NONCONSUMABLE")
                if not row["ready"]:
                    expected_reasons |= 1 << REASONS.index("NOT_READY")
                if row["outcome"] == "RECORD_REJECTED":
                    expected_reasons |= 1 << REASONS.index("RECORD_REJECTED")
                if row["reasons"] != expected_reasons:
                    raise ValueError("rejection classification differs from channel clocks/native checks")
            buffer = report["targeted_research"]["sample_evidence"][symbol]["observation_buffer"]
            if [r["policy_now_ms"]/1000 for r in accepted] != [t for t, _ in buffer["mid_samples"]]:
                raise ValueError("accepted attempt timestamps differ from native buffer")
            previous_count, previous_values = 0, None
            for row in obs:
                accepted_row = row["outcome"] == "ACCEPTED"
                if row["before_count"] != previous_count or row["after_count"] != previous_count+int(accepted_row):
                    raise ValueError("record indices differ from native buffer order")
                if accepted_row:
                    values = tuple(buffer[name][previous_count][1] for name in
                                   ("spread_samples", "bid_depth_samples", "ask_depth_samples", "mid_samples"))
                    expected_same = values == previous_values if previous_values is not None else None
                    if row["identical"] != expected_same:
                        raise ValueError("snapshot equality differs from native values")
                    previous_values = values
                    previous_count += 1
            markouts = []
            for tolerance in (250, 400):
                for horizon in (1., 5.):
                    for side in ("BID", "ASK"):
                        proxies = [p for p in buffer["fill_proxy_samples"] if p["side"] == side]
                        trace = temporal_trace(proxies, buffer["mid_samples"], horizon, tolerance/1000)
                        post = [r["post_fill_move_bps"] for r in trace if r["post_fill_move_bps"] is not None]
                        markouts.append(dict(tolerance_ms=tolerance, horizon_seconds=horizon, side=side,
                            raw_proxies=len(proxies), temporal_matches=sum(r["temporal_match"] for r in trace),
                            post_fill_samples=len(post), lag_ms=distribution([r["lag_ms"] for r in trace if r["lag_ms"] is not None]),
                            accepted_lag_ms=distribution([r["lag_ms"] for r in trace if r["post_fill_move_bps"] is not None]),
                            discard_causes=dict(Counter(r["reason"] for r in trace if r["reason"] != "VALID"))))
            mids = buffer["mid_samples"]
            gaps = [b[0]-a[0] for a, b in zip(mids, mids[1:])]
            feed_comparisons = [any(b["updates"][i] > a["updates"][i] for i in (0,1,2))
                                for a,b in zip(accepted,accepted[1:])]
            gap_attribution = []
            for gap in coverage["baseline"]["channels"]["spread_samples"]["excluded_gaps"]:
                inside = [r for r in obs if gap["start"] < r["policy_now_ms"]/1000 < gap["end"]]
                gap_attribution.append(dict(gap, attempt_indices=[r["attempt"] for r in inside],
                    outcomes=dict(Counter(r["outcome"] for r in inside)),
                    reasons=dict(Counter(name for r in inside for i,name in enumerate(REASONS) if r["reasons"] & (1 << i))),
                    scope="observed attempts strictly between recorded wall endpoints; not a partition of stale seconds"))
            result["pairs"].append(dict(symbol=symbol, native_counter_checks=checks,
                warmup=summarize_phase(warm), observation=summarize_phase(obs),
                record_wall_gaps_seconds=distribution(gaps), gaps_over_one_second=sum(g > 1. for g in gaps),
                record_monotonic_gaps_ms=distribution([(b["timing"][8]-a["timing"][8])/1e6 for a, b in zip(accepted, accepted[1:])]),
                accepted_record_feed_comparisons=dict(comparisons=len(feed_comparisons),
                    with_new_watch_return=sum(feed_comparisons), without_new_watch_return=len(feed_comparisons)-sum(feed_comparisons),
                    scope="ticker/depth/trade API returns between accepted snapshots; excludes local flow heartbeat; not independent economic information"),
                coverage=coverage["baseline"], gap_attempt_attribution=gap_attribution, markouts=markouts))
        result["status"] = "COMPLETE_OFFLINE_READOUT"
    except (OSError, ValueError, TypeError, KeyError, OverflowError, AttributeError) as error:
        result.update(status="UNAVAILABLE", pairs=[], error=f"{type(error).__name__}: {error}")
    return result


def origin_sentence(kind):
    """Describe the declared input origin; only a SYNTHETIC kind is called a fixture."""
    if kind == "SAVED_ACQUISITION":
        return ("Origine: **SAVED_ACQUISITION**. Acquisizione salvata, letta con il digest SHA-256 atteso; nessun dato "
                "sintetico dichiarato. Il digest prova l'integrità dei byte conservati, non da solo la provenienza dal venue.")
    if type(kind) is str and kind.startswith("SYNTHETIC"):
        return f"Origine: **{kind}**. Fixture sintetica deterministica: input simulati, non un'acquisizione MEXC."
    return f"Origine: **{kind}**. Tipo di input non riconosciuto: non usarlo come evidenza di mercato qualificata."


def markdown(result):
    lines = ["# STARK — Temporal Observability & Sampling V1", "", "Stato: **"+result["status"]+"**.", ""]
    if result["status"] != "COMPLETE_OFFLINE_READOUT":
        return "\n".join(lines+["Diagnostica non qualificabile: "+result.get("error", "input incompleto"), ""])
    lines += [origin_sentence(result["dataset_kind"]), "",
        "Misure della sessione salvata; 400 ms è solo replay controfattuale sugli stessi campioni.", "",
        "| Coppia | Tentativi | Accettati | Rifiutati | Native coverage % | Intersezione % | Snapshot identici % |",
        "|---|---:|---:|---:|---:|---:|---:|"]
    for p in result["pairs"]:
        obs, cov = p["observation"], p["coverage"]
        count = obs["outcomes"].get("ACCEPTED", 0)
        same = "UNAVAILABLE" if obs["identical_ratio"] is None else f"{100*obs['identical_ratio']:.4f}"
        lines += [f"| {p['symbol']} | {obs['attempt_rows']} | {count} | {obs['attempt_rows']-count} | "
                  f"{100*cov['native_coverage_ratio']:.6f} | {100*cov['intersection_coverage_ratio']:.6f} | {same} |"]
    lines.append("")
    for p in result["pairs"]:
        lines += [f"Cause multicausa {p['symbol']}: `{json.dumps(p['observation']['reasons'], sort_keys=True)}`.", ""]
    lines += ["", "Il JSON contiene età p50/p95/p99/max per canale, sovrapposizioni, oversleep, ritardo cumulativo, "
        "tempi software/stream/record/callback, intervalli fra record e ledger dei gap esclusi, match/lag markout per lato, "
        "CPU/RSS/disco e costi delle fasi. Contatori watch-return non equivalgono a eventi di rete, aggiornamenti "
        "economicamente distinti o informazione indipendente. La freshness tra tentativi e la causalità rete/venue restano non identificabili.", ""]
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--telemetry-dir", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--expected-input-sha256", required=True, help="digest preserved with the acquisition")
    args = parser.parse_args(argv)
    try:
        raw = args.input.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if digest != args.expected_input_sha256.lower():
            raise ValueError("acquisition SHA-256 mismatch")
        report = strict_loads(raw)
        sidecar = args.telemetry_dir or Path(report["attempt_telemetry"]["sidecar"])
        result = analyze(report, sidecar)
        result["input_sha256"] = digest
        args.output.mkdir(parents=True, exist_ok=False)
        (args.output/"temporal.json").write_bytes(json.dumps(result, indent=2, allow_nan=False).encode()+b"\n")
        (args.output/"temporal.md").write_bytes(markdown(result).encode("utf-8"))
        print(result["status"], args.output.resolve())
        return 0 if result["status"] == "COMPLETE_OFFLINE_READOUT" else 2
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        print(f"TEMPORAL_READOUT_UNAVAILABLE: {type(error).__name__}: {error}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
