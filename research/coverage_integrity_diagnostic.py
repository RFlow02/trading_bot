"""Offline coverage audit. No acquisition, clock repair, interpolation or policy changes.

python -B -s -m research.coverage_integrity_diagnostic --input SAVED.json --output NEW_DIR
"""
import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path

from market_data.market_files.market_observer import build_markout_samples, build_post_fill_move_samples
from pair_selection.selector_files.pair_metrics_updated import weighted_intervals
from pair_selection.selector_files.pair_selector import SelectorConfig, select_pairs
from research.markout_tolerance_diagnostic import canonical, distribution, finite, rebuild_profile, sha, validate_buffer

SOURCE_SHA256 = "7cfe7181f7301f94f786ae22599cfad5e17c931e623abcbabb95553cb4688489"
GAPS_SECONDS = (.5, .75, 1., 1.5, 2.)
SERIES = ("spread_samples", "bid_depth_samples", "ask_depth_samples")
DEFINITIONS = {
    "interval": "[t_i,t_(i+1)); finite current value, 0 < delta <= max_gap; native weighted_intervals; no final hold",
    "native": "min(sum(spread durations),sum(bid durations),sum(ask durations)) / (window_end-window_start)",
    "intersection": "measure(S_spread intersect S_bid intersect S_ask) / (window_end-window_start)",
    "recorded_fraction": "recorded_samples / sample_attempts; count fraction, not a duration",
    "requested_denominator_only": "native included time / requested seconds; denominator sensitivity, not bounded coverage",
    "requested_anchored_intersection": "measure(joint intervals clipped to [first recorded window_start, window_start+requested]) / requested; diagnostic anchor, actual attempt-window origin unavailable",
    "conditional": "joint valid time / union of positive <=max_gap clock intervals ignoring values; value completeness conditional on admissible geometry, not availability; None if denominator=0",
    "excluded_gap": "entire positive interval if delta > max_gap, including its first max_gap seconds; not only the excess",
    "loss_partition": "per series: included + finite-value long gaps + invalid-current-value spans + unobserved window boundaries = window duration; invalid value takes precedence over gap for this partition",
    "min_overstatement": "min(separate durations) - exact joint duration; upper bound on simultaneous support",
    "counterfactual": "gap sensitivity only; no evidence of channel freshness inside a held interval; no qualified policy",
    "quantiles": "nearest rank p25/p75/p95; arithmetic median; no rounding before comparisons",
    "identical_snapshot": "consecutive equal (spread,bid_depth,ask_depth,mid) values; does not prove equal feed update identity",
}


def union(intervals):
    """Union of already validated geometric intervals; sorting endpoints does not repair input samples."""
    merged = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged


def intersect(left, right):
    """Intersection of chronological nonoverlapping intervals, preserving all native boundaries."""
    result, i, j = [], 0, 0
    while i < len(left) and j < len(right):
        start, end = max(left[i][0], right[j][0]), min(left[i][1], right[j][1])
        if start < end:
            result.append((start, end))
        if left[i][1] <= right[j][1]:
            i += 1
        else:
            j += 1
    return result


def duration(intervals):
    return sum(end-start for start, end in intervals)


def series_audit(samples, start, end, gap):
    """Retain source ordering/duplicates. Null and nonfinite values follow native interval semantics.

    This low-level geometry helper can diagnose values rejected by build_pair_profile; those
    inputs are explicitly flagged. The qualified document path must also pass full native replay.
    """
    if (not all(finite(x) for x in (start, end, gap)) or not finite(end-start)
            or end <= start or gap <= 0):
        raise ValueError("positive finite window and max_gap required")
    if not isinstance(samples, (list, tuple)):
        raise ValueError("sample series unavailable")
    previous = start
    for row in samples:
        if (not isinstance(row, (list, tuple)) or len(row) != 2 or not finite(row[0])
                or not previous <= row[0] <= end):
            raise ValueError("invalid, unordered or out-of-window timestamp; never sorted or repaired")
        if row[1] is not None and type(row[1]) not in (int, float):
            raise ValueError("numeric or null values required")
        previous = row[0]
    valid, geometry, gaps, excluded, invalid = [], [], [], [], []
    finite_gap_loss, duplicates = 0., 0
    for current, following in zip(samples, samples[1:]):
        t, value = current
        next_t = following[0]
        delta = next_t-t
        if delta == 0:
            duplicates += 1
            continue
        gaps.append(delta)
        if delta <= gap:
            geometry.append((t, next_t))
        else:
            excluded.append(dict(start=t, end=next_t, seconds=delta))
        if not finite(value):
            invalid.append(delta)
        elif delta > gap:
            finite_gap_loss += delta
        else:
            valid.append((t, next_t))
    native_time = sum(d for _, d in weighted_intervals(samples, gap))
    if native_time != duration(valid):
        raise ValueError("interval reconstruction diverges from native weighted_intervals")
    span = samples[-1][0]-samples[0][0] if samples else 0.
    metrics = dict(samples=len(samples), positive_intervals=len(gaps), duplicate_intervals=duplicates,
        included_intervals=len(valid), included_seconds=native_time,
        excluded_gap_intervals=len(excluded), excluded_gap_seconds=sum(x["seconds"] for x in excluded),
        finite_value_gap_loss_seconds=finite_gap_loss, invalid_value_seconds=sum(invalid),
        boundary_unobserved_seconds=end-start-span, excluded_seconds=end-start-native_time,
        gap_distribution_seconds=distribution(gaps),
        excluded_gap_distribution_seconds=distribution([x["seconds"] for x in excluded]),
        excluded_gaps=excluded,
        profile_values_compatible=all(v is None or (finite(v) and v >= 0) for _, v in samples))
    return metrics, valid, geometry


def coverage_metrics(series, start, end, gap, requested_seconds):
    if not finite(requested_seconds) or requested_seconds <= 0:
        raise ValueError("positive finite requested duration required")
    channels, supports, geometry = {}, [], []
    for name in SERIES:
        metrics, valid, eligible = series_audit(series[name], start, end, gap)
        channels[name] = metrics
        supports.append(valid)
        geometry.extend(eligible)
    joint = intersect(intersect(supports[0], supports[1]), supports[2])
    joint_time = duration(joint)
    native_time = min(c["included_seconds"] for c in channels.values())
    eligible_time = duration(union(geometry))
    clipped = duration(intersect(joint, [(start, start+requested_seconds)]))
    window = end-start
    return dict(max_gap_seconds=gap, window_seconds=window, channels=channels,
        native_included_seconds=native_time, native_excluded_seconds=window-native_time,
        native_coverage_ratio=native_time/window, intersection_seconds=joint_time,
        intersection_excluded_seconds=window-joint_time, intersection_coverage_ratio=joint_time/window,
        min_overstatement_seconds=native_time-joint_time,
        min_overstatement_percentage_points=100*(native_time-joint_time)/window,
        requested_denominator_only_ratio=native_time/requested_seconds,
        requested_anchored_intersection_seconds=clipped,
        requested_anchored_intersection_ratio=clipped/requested_seconds,
        conditional_geometry_seconds=eligible_time,
        conditional_value_completeness_ratio=joint_time/eligible_time if eligible_time else None)


def baseline(report):
    """Replay full native profiles and Selector, not just trusted saved coverage fields."""
    observation = report["configuration"]["observation"]
    saved_profiles = report["profiles"]
    symbols = [p["symbol"] for p in saved_profiles]
    if not symbols or len(set(symbols)) != len(symbols) or symbols != report["live_observation_symbols"]:
        raise ValueError("one profile and buffer per observed symbol, in original order, required")
    checks, profiles = [], []
    for saved in saved_profiles:
        symbol = saved["symbol"]
        evidence = report["targeted_research"]["sample_evidence"][symbol]
        buffer = evidence["observation_buffer"]
        validate_buffer(symbol, buffer)
        gross = build_markout_samples(buffer["fill_proxy_samples"], buffer["mid_samples"],
                                     observation["markout_horizons"], observation["markout_max_lag_seconds"])
        post = build_post_fill_move_samples(buffer["fill_proxy_samples"], buffer["mid_samples"],
                                           observation["markout_horizons"], observation["markout_max_lag_seconds"])
        profile = rebuild_profile(symbol, buffer, observation, gross, post)
        profiles.append(profile)
        for component, rebuilt, acquired in (("full_profile", asdict(profile), saved),
                ("gross_samples", gross, evidence["markout_samples"]),
                ("post_fill_samples", post, evidence["post_fill_move_samples"]),
                ("diagnostic_coverage", profile.coverage_ratio, report["observation_diagnostics"][symbol]["coverage_ratio"])):
            checks.append(dict(symbol=symbol, component=component, exact=canonical(rebuilt) == canonical(acquired),
                               rebuilt_sha256=sha(rebuilt), acquired_sha256=sha(acquired)))
    selection = [asdict(r) for r in select_pairs(profiles, SelectorConfig(**report["configuration"]["selector_config"]["contents"]))]
    checks.append(dict(symbol="COHORT", component="selector", exact=canonical(selection) == canonical(report["selector_results"]),
                       rebuilt_sha256=sha(selection), acquired_sha256=sha(report["selector_results"])))
    return dict(passed=all(c["exact"] for c in checks), checks=checks)


def snapshot_evidence(buffer):
    rows = [buffer[name] for name in (*SERIES, "mid_samples")]
    clocks_equal = all([t for t, _ in r] == [t for t, _ in rows[0]] for r in rows[1:])
    snapshots = list(zip(*([v for _, v in r] for r in rows))) if clocks_equal else []
    return dict(all_four_clocks_equal=clocks_equal,
        identical_consecutive_values=sum(a == b for a, b in zip(snapshots, snapshots[1:])) if clocks_equal else None,
        consecutive_value_comparisons=max(0, len(snapshots)-1) if clocks_equal else None,
        unique_feed_updates="UNAVAILABLE: values do not identify feed updates")


def analyze(document):
    report = document.get("payload", document) if isinstance(document, dict) else None
    if not isinstance(report, dict) or not isinstance(report.get("metadata"), dict) or report["metadata"].get("execution_mode") != "TARGETED_RESEARCH":
        raise ValueError("saved TARGETED_RESEARCH object required")
    observation = report["configuration"]["observation"]
    requested = report["configuration"]["requested_duration_seconds"]
    if any(not finite(x) or x <= 0 for x in (requested, observation["sample_interval_seconds"], observation["max_gap_seconds"])):
        raise ValueError("positive finite requested duration, sample interval and baseline max_gap required")
    verification = baseline(report)
    output = dict(schema="STARK_COVERAGE_INTEGRITY_DIAGNOSTIC_V1", definitions=DEFINITIONS,
        baseline_verification=verification, pairs=[], policy_changed=False, live_acquisition=False)
    if not verification["passed"]:
        output["status"] = "BASELINE_MISMATCH_NO_QUALIFIED_ANALYSIS"
        return output
    output.update(status="OFFLINE_DIAGNOSTIC_ONLY", acquisition_metadata=report["metadata"],
        frozen_observation=observation, frozen_selector_config=report["configuration"]["selector_config"],
        requested_seconds=requested, freshness_attribution="UNAVAILABLE_PER_ATTEMPT_AND_CHANNEL",
        loop_attribution="UNAVAILABLE: no per-attempt monotonic timing or workload trace")
    for saved in report["profiles"]:
        symbol = saved["symbol"]
        buffer = report["targeted_research"]["sample_evidence"][symbol]["observation_buffer"]
        start, end = buffer["window_start"], buffer["window_end"]
        diag = report["observation_diagnostics"][symbol]
        attempts, recorded = diag["sample_attempts"], diag["recorded_samples"]
        if type(attempts) is not int or attempts <= 0 or type(recorded) is not int or not 0 <= recorded <= attempts:
            raise ValueError("consistent positive attempt counts required")
        for counter in ("skipped_not_ready", "skipped_not_fresh", "skipped_record_rejected"):
            if type(diag[counter]) is not int or not 0 <= diag[counter] <= attempts:
                raise ValueError("rejection counts must be integers between zero and attempts")
        if recorded != len(buffer["mid_samples"]) or saved["sample_count"] != min(len(buffer[n]) for n in SERIES):
            raise ValueError("recorded counts differ from raw evidence")
        reference = coverage_metrics(buffer, start, end, observation["max_gap_seconds"], requested)
        if (reference["native_included_seconds"] != saved["valid_observation_time"]
                or reference["native_coverage_ratio"] != saved["coverage_ratio"]):
            raise ValueError("coverage interval replay diverges from verified native profile")
        scenarios = []
        for gap in GAPS_SECONDS:
            scenario = coverage_metrics(buffer, start, end, gap, requested)
            scenario["delta_baseline_percentage_points"] = 100*(scenario["native_coverage_ratio"]-reference["native_coverage_ratio"])
            scenarios.append(scenario)
        output["pairs"].append(dict(symbol=symbol, baseline=reference, scenarios=scenarios,
            recorded_fraction=recorded/attempts, diagnostics_as_recorded=diag,
            snapshot_evidence=snapshot_evidence(buffer),
            profile_span_minus_requested_seconds=end-start-requested,
            nominal_attempts=requested/observation["sample_interval_seconds"],
            freshness_rejected_fraction=diag["skipped_not_fresh"]/attempts,
            attribution=dict(ticker_stale=None, book_stale=None, flow_stale=None,
                nonconsumable_book=None, scheduling_seconds=None, channel_ages="NOT_RECORDED",
                counter_overlap="ready/fresh rejection counters may overlap; do not add them")))
    return output


def load_evidence(path, expected_sha256):
    if (not isinstance(expected_sha256, str) or len(expected_sha256) != 64
            or any(c not in "0123456789abcdefABCDEF" for c in expected_sha256)):
        raise ValueError("expected SHA-256 must be 64 hexadecimal characters")
    raw = Path(path).read_bytes()
    actual = hashlib.sha256(raw).hexdigest()
    if actual != expected_sha256.lower():
        raise ValueError(f"input SHA-256 mismatch: expected {expected_sha256.lower()}, received {actual}")
    from orchestration.contracts import strict_loads
    return strict_loads(raw), actual


def markdown(result):
    lines = ["# STARK — Coverage Integrity & Temporal Sampling Audit V1", "",
        "Stato: **"+result["status"]+"**. Diagnostico offline; nessuna policy qualificata o modificata.", "",
        "Baseline nativa integrale: **"+("PASS" if result["baseline_verification"]["passed"] else "FAIL")+"**.", ""]
    if not result["baseline_verification"]["passed"]:
        return "\n".join(lines+["Analisi interrotta: nessuna sensibilità qualificata.", ""])
    lines += ["I confronti interni usano float originali senza arrotondamento; qui si arrotonda solo per lettura.", "",
        "| Coppia | Max gap s | Coverage min % | Intersezione % | Inclusi s | Esclusi s | Gap esclusi spread/bid/ask | Delta pp | Min meno intersezione s |",
        "|---|---:|---:|---:|---:|---:|---|---:|---:|"]
    for pair in result["pairs"]:
        for r in pair["scenarios"]:
            counts = "/".join(str(r["channels"][n]["excluded_gap_intervals"]) for n in SERIES)
            lines.append(f"| {pair['symbol']} | {r['max_gap_seconds']:g} | {100*r['native_coverage_ratio']:.6f} | "
                f"{100*r['intersection_coverage_ratio']:.6f} | {r['native_included_seconds']:.6f} | "
                f"{r['native_excluded_seconds']:.6f} | {counts} | {r['delta_baseline_percentage_points']:+.6f} | {r['min_overstatement_seconds']:.9f} |")
    lines += ["", "| Coppia | Campioni % | Coverage su finestra % | Solo denominatore 600 s % | Intersezione ritagliata a 600 s % | Completezza condizionata % | Snapshot consecutivi identici |",
        "|---|---:|---:|---:|---:|---:|---:|"]
    for p in result["pairs"]:
        r, snap = p["baseline"], p["snapshot_evidence"]
        conditional = r["conditional_value_completeness_ratio"]
        conditional_text = "UNAVAILABLE" if conditional is None else f"{100*conditional:.6f}"
        lines.append(f"| {p['symbol']} | {100*p['recorded_fraction']:.6f} | {100*r['native_coverage_ratio']:.6f} | "
            f"{100*r['requested_denominator_only_ratio']:.6f} | {100*r['requested_anchored_intersection_ratio']:.6f} | "
            f"{conditional_text} | {snap['identical_consecutive_values']} / {snap['consecutive_value_comparisons']} |")
    lines += ["", "## Lettura e limiti", "",
        "La baseline coincide esattamente con profili integrali, campioni markout/post-fill e Selector acquisiti. "
        "Il JSON indica se le quattro serie hanno gli stessi timestamp; la tabella quantifica min meno intersezione. "
        "In generale min è solo un limite superiore, come dimostrano i test con supporti disgiunti.", "",
        "La durata esclusa dai gap è una perdita della regola di misura, non una misura indipendente di secondi stale. "
        "Allargare max_gap non dimostra freshness dentro l'intervallo. Il 100% condizionato esclude i buchi dal denominatore: non è disponibilità. "
        "La finestra richiesta è ancorata per diagnosi al primo record, poiché l'inizio effettivo dei tentativi non è salvato.", "",
        "Le età ticker/book/flow e i tempi monotonic di ogni tentativo non sono presenti. "
        "I contatori di rifiuto freshness sono conservati nel JSON; la ripartizione per canale e fra scheduling, attesa ed elaborazione è UNAVAILABLE. "
        "Snapshot uguali non provano assenza di nuovi aggiornamenti né inattività economica.", "",
        "Priorità: raccogliere telemetria opt-in con costi limitati; qualificare separatamente l'intersezione esatta come misura di supporto simultaneo. "
        "Confrontare 200 ms con un protocollo controllato, senza inventare campioni mancanti. "
        "Vedere ANALYSIS.md e FUTURE_ACQUISITION_PROTOCOL.md per conclusioni, cause non identificabili e protocollo riproducibile.", "",
        "## Definizioni", ""]
    lines.extend(f"- **{name}**: {definition}" for name, definition in result["definitions"].items())
    provenance = result.get("provenance")
    if provenance:
        lines += ["", "SHA-256 input verificato: `"+provenance["input_sha256"]+"`."]
    return "\n".join(lines)+"\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="new directory; never overwrite evidence")
    parser.add_argument("--expected-sha256", default=SOURCE_SHA256,
                        help="independent expected digest; defaults to the preserved 18 October IOTX/ZK acquisition")
    args = parser.parse_args(argv)
    try:
        document, digest = load_evidence(args.input, args.expected_sha256)
        result = analyze(document)
        root = Path(__file__).resolve().parents[1]
        paths = ("research/coverage_integrity_diagnostic.py", "research/markout_tolerance_diagnostic.py",
                 "market_data/market_files/market_observer.py", "market_data/market_files/mexc_client.py",
                 "market_data/market_files/book_integrity.py", "pair_selection/selector_files/pair_metrics_updated.py",
                 "pair_selection/selector_files/pair_selector.py")
        result["provenance"] = dict(input_sha256=digest, expected_sha256=args.expected_sha256.lower(),
            input_integrity_verified=True, source_sha256={p:hashlib.sha256((root/p).read_bytes()).hexdigest() for p in paths})
        args.output.mkdir(parents=True, exist_ok=False)
        (args.output/"coverage.json").write_bytes(json.dumps(result, indent=2, allow_nan=False).encode("utf-8")+b"\n")
        (args.output/"coverage.md").write_bytes(markdown(result).encode("utf-8"))
        print(result["status"], args.output.resolve())
        return 0 if result["baseline_verification"]["passed"] else 2
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as error:
        print(f"OFFLINE_COVERAGE_UNAVAILABLE: {type(error).__name__}: {error}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
