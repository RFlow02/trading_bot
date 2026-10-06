"""Offline reconstruction of saved Run 1 exclusions; never connects to an exchange."""
import argparse
from dataclasses import asdict
import hashlib
import json
import math
from pathlib import Path
import sys

from pair_selection.selector_files import pair_selector as selector

FORMAT = "pair_selector_run1_exclusion_audit_v1"
# Exact frozen decision protocol, allowing only platform newline differences.
CRITERIA_TEXT_SHA256 = "4f67357bbd763873c3e351ab4dee3050f0a272647664854619b418a1d5f2bc1a"
HORIZONS = (1.0, 5.0)


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def read_json(path):
    def invalid_constant(value):
        raise ValueError(f"nonfinite JSON input: {value}")
    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result
    return json.loads(path.read_bytes().decode("utf-8-sig"), parse_constant=invalid_constant,
                      object_pairs_hook=unique_object)


def finite(value):
    try:
        return not isinstance(value, bool) and math.isfinite(value)
    except (TypeError, ValueError, OverflowError):
        return False


def restore_profile(record):
    """Restore numeric horizon keys lost by ordinary JSON object serialization."""
    values = dict(record)
    for name in ("markout_profile", "post_fill_move_profile"):
        if isinstance(values.get(name), dict):
            restored = {}
            for side, horizons in values[name].items():
                if not isinstance(horizons, dict):
                    restored[side] = horizons
                    continue
                restored[side] = {}
                for key, stats in horizons.items():
                    horizon = float(key)
                    if not finite(horizon) or horizon <= 0 or horizon in restored[side]:
                        raise ValueError(f"invalid/duplicate horizon in {record['symbol']}")
                    restored[side][horizon] = stats
            values[name] = restored
    return selector.PairProfile(**values)


def side_stats(profile, name, side, horizon):
    stats = getattr(profile, name)
    if not isinstance(stats, dict) or not isinstance(stats.get(side), dict):
        return {}
    result = stats[side].get(horizon)
    return result if isinstance(result, dict) else {}


def manual_protocol(profile):
    """Audit the frozen text protocol separately from all selector hard gates.

    Insufficient/missing evidence takes NOT_EVALUABLE precedence; known failed
    comparisons are still retained. Counts in both post-fill/markout views are
    checked (identical in actual Run 1), with medians/ratios from post-fill only.
    """
    checks = []
    floor = profile.spread_p25_bps
    checks.append(dict(name="spread_p25_floor", observed=floor, threshold=5.0, rule="min",
                       status="NOT_EVALUABLE" if not finite(floor) else "PASS" if floor >= 5 else "FAIL"))
    median_floor = -profile.spread_p50_bps / 4 if finite(profile.spread_p50_bps) else None
    horizons = []
    for horizon in HORIZONS:
        bid = side_stats(profile, "post_fill_move_profile", "BID", horizon)
        ask = side_stats(profile, "post_fill_move_profile", "ASK", horizon)
        medians = [bid.get("median_markout_bps"), ask.get("median_markout_bps")]
        ratios = [bid.get("negative_ratio"), ask.get("negative_ratio")]
        counts = {name: {side: side_stats(profile, name, side, horizon).get("count")
                         for side in ("BID", "ASK")}
                  for name in ("post_fill_move_profile", "markout_profile")}
        enough = all(type(count) is int and count >= 10 for sides in counts.values() for count in sides.values())
        weaker = min(medians) if all(finite(value) for value in medians) else None
        worst = max(ratios) if all(finite(value) for value in ratios) else None
        horizon_checks = [
            dict(name=f"post_fill_median_{horizon:g}s", observed=weaker, threshold=median_floor, rule="min",
                 status="NOT_EVALUABLE" if weaker is None or median_floor is None else "PASS" if weaker >= median_floor else "FAIL"),
            dict(name=f"negative_ratio_{horizon:g}s", observed=worst, threshold=0.5, rule="max",
                 status="NOT_EVALUABLE" if worst is None else "PASS" if worst <= 0.5 else "FAIL"),
            dict(name=f"sample_sufficiency_{horizon:g}s", observed=counts, threshold=10, rule="min_both_sides",
                 status="PASS" if enough else "NOT_EVALUABLE"),
        ]
        checks.extend(horizon_checks)
        horizons.append(dict(horizon_seconds=horizon, bid_post_fill=bid, ask_post_fill=ask,
                             weaker_median_bps=weaker, median_floor_bps=median_floor,
                             worst_negative_ratio=worst, counts=counts, checks=horizon_checks))
    statuses = [row["status"] for row in checks]
    classification = "NOT_EVALUABLE" if "NOT_EVALUABLE" in statuses else "FAIL" if "FAIL" in statuses else "PASS"
    return dict(classification=classification, checks=checks, horizons=horizons,
                reasons=[row for row in checks if row["status"] != "PASS"],
                interpretation="manual protocol only; never promotes a selector-rejected pair")


def parameter_provenance(data, config, profiles):
    rows = []
    def add(name, value, source, category, changes, effect):
        rows.append(dict(parameter=name, value=value, source=source, classification=category,
                         changing_alters_selection_semantics=changes, effect=effect))
    for name, value in asdict(config).items():
        add(name, value, "selector_config.json; recorded configuration.selector_config.contents",
            "USER_FROZEN_RUN1", True, "explicit user-frozen hard-gate threshold/horizon; not economic validation")
    for name, value in data["configuration"]["prescreen"].items():
        add(name, value, f"CLI --{name.replace('_', '-')}; configuration.prescreen",
            "USER_FROZEN_RUN1", True, "frozen screening input/cohort/budget")
    for name in ("requested_duration_seconds", "sample_interval_seconds"):
        add(name, data["configuration"][name], "Run 1 CLI; configuration", "USER_FROZEN_RUN1", True,
            "frozen observation sampling/window input")
    observation = data["configuration"]["observation"]
    for name, value in observation.items():
        if name in ("sample_interval_seconds", "sample_attempts", "order_notional"):
            continue
        effect = "inherited profile availability/metric construction; no economic validation established"
        if name == "spread_threshold_bps":
            effect = "spread persistence measures time >=1 bps, independently of mean >=5 and manual p25 >=5"
        add(name, value, "research/run_pair_selection.py: observation_parameters; earlier test_live_multi_profile.py",
            "INHERITED_EXPLORATORY", True, effect)
    for name, value, source, effect in (
        ("depth_distance_percentage", 0.5, "mexc_client.py: calculate_depth default", "depth is within 0.5% (50 bps) of each side's best price, not whole deep snapshot"),
        ("entry_mid_max_age_ms", 250, "mexc_client.py: ENTRY_MID_MAX_AGE_MS, find_pre_trade_mid", "unavailable pre-trade entry mid removes post-fill samples"),
        ("entry_mid_ticker_history_size", 1000, "mexc_client.py: ENTRY_MID_TICKER_HISTORY_SIZE", "bounded history can affect anchor availability"),
        ("trade_window_ms", 5000, "mexc_client.py: TRADE_WINDOW_MS", "flow readiness/diagnostic construction"),
        ("flow_update_interval_seconds", 0.1, "mexc_client.py: flow_loop", "local flow freshness is refreshed even without new trades"),
        ("prescreen_order", "spread DESC, volume DESC, symbol ASC", "market_universe_updated.py: prescreen_market_making_candidates", "cohort selection mechanism kept unchanged; explicitly frozen in user task"),
        ("ranking_categories_and_directions", selector.RANKING_CATEGORIES, "pair_selector.py: RANKING_CATEGORIES", "feature membership determines rankability; directions affect relative ranking"),
        ("ranking_category_weights", "equal category means; equal feature means within each category", "pair_selector.py: category_scores, build_final_scores", "relative score construction; no economic calibration established"),
        ("fill_proxy_source", "observed taker trades, opposite maker side; local receive-time anchor", "market_observer.py: consume_trade_events", "research proxies, not executed maker fills or queue/fill probabilities; supplies post-fill sample counts and metrics"),
    ):
        category = "USER_FROZEN_RUN1" if name == "prescreen_order" else "INHERITED_EXPLORATORY"
        add(name, value, source, category, True, effect)
    infrastructure = data["metadata"]["validated_mexc"]
    for name, value in (("adapter", infrastructure["adapter"]), ("book_policy", infrastructure["book_policy"]),
                        ("transport_policy", infrastructure["transport_policy"]),
                        ("public_spot_scope", data["metadata"]["market_scope"]),
                        ("source_pins", infrastructure["source_pins"]),
                        ("bootstrap_depth", 2000), ("book_consumability", "ACTIVE validated book required")):
        add(name, value, "validated_mexc.py/book_integrity.py; docs/MEXC_BOOK_DATA_ADOPTION_V1_ACCEPTANCE.md",
            "VALIDATED_INFRASTRUCTURE", False,
            "market-data correctness mechanism; changing it may affect availability, not validate economic thresholds; adoption scope remains bounded")
    add("derived_sample_attempts", data["configuration"]["derived_sample_attempts"], "ceil(duration / interval)",
        "DERIVED", True, "derived nominal attempts, not measured wall-time deadline")
    add("order_notional", observation["order_notional"], "observation_parameters: CLI budget",
        "DERIVED", True, "research notional equals frozen budget; no executed order")
    for name, formula in (
        ("required_depth", "order_notional / max_depth_participation_ratio"),
        ("window_duration", "window_end - window_start"),
        ("coverage_ratio", "valid_observation_time / window_duration; duration-weighted, not sample-count fraction"),
        ("two_sided_depth_persistence", "min(BID persistence, ASK persistence); both finite"),
        ("volatility_to_spread_ratio", "sigma_q90_bps / spread_p50_bps; safe_ratio"),
    ):
        add(name, {p.symbol: getattr(p, name) for p in profiles}, f"pair_selector.py: {formula}",
            "DERIVED", True, "computed data; recomputation checked where aggregates suffice")
    add("post_fill_move_min_sample_count", {
        p.symbol: selector.build_post_fill_move_fields(p, config.markout_horizon_seconds)["post_fill_move_min_sample_count"] for p in profiles
    }, "pair_selector.py: min(BID count, ASK count) at configured post-fill horizon", "DERIVED", True,
        "uses post_fill_move_profile, not gross markout medians/counts from another horizon")
    return rows


def audit_files(input_path, config_path, criteria_path):
    input_path, config_path, criteria_path = [Path(path).resolve() for path in (input_path, config_path, criteria_path)]
    sources = {"pair_selection.json": input_path, "selector_config.json": config_path,
               "selection_criteria.txt": criteria_path, "exit_code.txt": input_path.parent / "exit_code.txt",
               "terminal.log": input_path.parent / "terminal.log"}
    originals = {name: path.read_bytes() if path.exists() else None for name, path in sources.items()}
    if any(originals[name] is None for name in ("pair_selection.json", "selector_config.json", "selection_criteria.txt")):
        raise ValueError("input, selector config and criteria files are required")
    data, contents = read_json(input_path), read_json(config_path)
    config = selector.SelectorConfig(**contents)
    criteria_text = originals["selection_criteria.txt"].decode("utf-8-sig").replace("\r\n", "\n")
    mismatches, checks = [], []
    def check(path, expected, actual):
        # Normalize dataclass tuple fields to their ordinary JSON representation.
        expected = json.loads(json.dumps(expected, allow_nan=False))
        actual = json.loads(json.dumps(actual, allow_nan=False))
        match = expected == actual
        row = dict(path=path, expected=expected, actual=actual, result="MATCH" if match else "MISMATCH")
        checks.append(row)
        if not match:
            mismatches.append(row)
        return row

    for name, raw in originals.items():
        check(f"evidence_presence.{name}", True, raw is not None)
    exit_text = originals["exit_code.txt"].decode("utf-8-sig").strip() if originals["exit_code.txt"] else None
    check("exit_code", "0", exit_text)
    check("metadata.format", "pair_selector_live_runner_v1", data["metadata"].get("format"))
    check("metadata.status", "PARTIAL", data["metadata"].get("status"))
    check("selector_config.sha256", sha256(originals["selector_config.json"]), data["configuration"]["selector_config"]["sha256"])
    check("selector_config.contents", contents, data["configuration"]["selector_config"]["contents"])
    protocol_match = check("frozen_criteria.normalized_text_sha256", CRITERIA_TEXT_SHA256, sha256(criteria_text.encode("utf-8")))["result"] == "MATCH"
    profiles = [restore_profile(record) for record in data["profiles"]]
    profile_symbols = [profile.symbol for profile in profiles]
    actual_results = data["selector_results"]
    result_symbols = [row["symbol"] for row in actual_results]
    if len(set(profile_symbols)) != len(profiles) or len(set(result_symbols)) != len(actual_results):
        raise ValueError("duplicate profile or result symbol")
    results_by_symbol = {row["symbol"]: row for row in actual_results}
    check("result_symbol_set", sorted(profile_symbols), sorted(result_symbols))
    reconstructed = selector.select_pairs(profiles, config)
    reconstructed_by_symbol = {row.symbol: row for row in reconstructed}
    check("selector_results.full_reconstruction", [asdict(row) for row in reconstructed], actual_results)
    live = data["live_observation_symbols"]
    check("partial_profile_count", True, 0 < len(profiles) < len(live))
    diagnostics = data["observation_diagnostics"]
    check("diagnostic_symbol_set", sorted(live), sorted(diagnostics))
    check("profile_symbols_are_live", True, set(profile_symbols).issubset(live))
    candidates = data["prescreen_candidates"]
    ordered = sorted(candidates, key=lambda row: (-row["spread_bps"], -row["quote_volume"], row["symbol"]))
    check("prescreen.order", [row["symbol"] for row in ordered], [row["symbol"] for row in candidates])
    prescreen = data["configuration"]["prescreen"]
    expected_live = [row["symbol"] for row in ordered[:prescreen["prescreen_count"]][:prescreen["live_candidate_count"]]]
    check("prescreen.live_cutoff", expected_live, live)
    for index, row in enumerate(candidates, 1):
        check(f"prescreen.{row['symbol']}.spread_range", True,
              finite(row["spread_bps"]) and prescreen["min_spread_bps"] <= row["spread_bps"] <= prescreen["max_spread_bps"])
        check(f"prescreen.{row['symbol']}.volume_floor", True,
              finite(row["quote_volume"]) and row["quote_volume"] > 0 and row["quote_volume"] >= prescreen["min_quote_volume"])
        check(f"prescreen.{row['symbol']}.rank", index, row["prescreen_rank"])
        check(f"prescreen.{row['symbol']}.selected", row["symbol"] in live, row["selected_for_live_observation"])
        check(f"prescreen.{row['symbol']}.pool", index <= prescreen["prescreen_count"], row["within_prescreen_count"])
        if row["symbol"] not in live:
            check(f"prescreen.{row['symbol']}.visible_cutoff", "PRESCREENED_NOT_OBSERVED", row["status"])
            reason = "prescreen_count cutoff" if index > prescreen["prescreen_count"] else "live_candidate_count cutoff"
            check(f"prescreen.{row['symbol']}.cutoff_reason", reason, row["exclusion_reason"])
    counts = data["pipeline_counts"]
    for name, expected in (("prescreen_candidate_count", len(candidates)), ("live_observation_candidate_count", len(live)),
                           ("profiles_produced", len(profiles)), ("selector_eligible_count", sum(row.eligible for row in reconstructed)),
                           ("selector_rankable_count", sum(row.rankable for row in reconstructed))):
        check(f"pipeline_counts.{name}", expected, counts[name])
    observation = data["configuration"]["observation"]
    check("derived_attempts", math.ceil(data["configuration"]["requested_duration_seconds"] / data["configuration"]["sample_interval_seconds"]), data["configuration"]["derived_sample_attempts"])
    check("observation.attempts", data["configuration"]["derived_sample_attempts"], observation["sample_attempts"])
    check("budget_to_observer_notional", prescreen["budget"], observation["order_notional"])
    per_symbol = []
    for profile in profiles:
        symbol = profile.symbol
        actual = results_by_symbol.get(symbol, {})
        expected_gates = selector.evaluate_hard_gates(profile, config)
        gate_rows = []
        for name, expected in expected_gates.items():
            actual_gate = actual.get("gate_results", {}).get(name)
            comparison = check(f"{symbol}.gate.{name}", asdict(expected), actual_gate)
            gate_rows.append(dict(gate=name, observed=expected.observed, threshold=expected.threshold,
                                  rule=expected.rule, expected_status=expected.status,
                                  actual_status=actual_gate.get("status") if isinstance(actual_gate, dict) else None,
                                  expected_selector_gate=asdict(expected), actual_selector_gate=actual_gate,
                                  result=comparison["result"]))
        required = profile.order_notional / profile.max_depth_participation_ratio
        required_check = check(f"{symbol}.required_depth", required, profile.required_depth)
        check(f"{symbol}.order_notional", observation["order_notional"], profile.order_notional)
        check(f"{symbol}.participation_ratio", observation["max_depth_participation_ratio"], profile.max_depth_participation_ratio)
        weaker = selector.two_sided_min(profile.bid_depth_persistence_ratio, profile.ask_depth_persistence_ratio)
        depth_check = check(f"{symbol}.weaker_depth", weaker, profile.two_sided_depth_persistence)
        check(f"{symbol}.window_duration", profile.window_end - profile.window_start, profile.window_duration)
        check(f"{symbol}.coverage_ratio", profile.valid_observation_time / profile.window_duration, profile.coverage_ratio)
        check(f"{symbol}.volatility_ratio", selector.safe_ratio(profile.sigma_q90_bps, profile.spread_p50_bps), profile.volatility_to_spread_ratio)
        check(f"{symbol}.spread_persistence_threshold", observation["spread_threshold_bps"], profile.spread_threshold_bps)
        bid_count = side_stats(profile, "post_fill_move_profile", "BID", config.markout_horizon_seconds).get("count")
        ask_count = side_stats(profile, "post_fill_move_profile", "ASK", config.markout_horizon_seconds).get("count")
        minimum_count = min(bid_count, ask_count) if finite(bid_count) and finite(ask_count) else None
        check(f"{symbol}.post_fill_min_count", minimum_count,
              selector.build_post_fill_move_fields(profile, config.markout_horizon_seconds)["post_fill_move_min_sample_count"])
        diag = diagnostics[symbol]
        check(f"{symbol}.counter_bounds", True,
              0 <= diag["recorded_samples"] <= diag["sample_attempts"] <= observation["sample_attempts"]
              and 0 <= diag["skipped_not_ready"] <= diag["sample_attempts"]
              and 0 <= diag["skipped_not_fresh"] <= diag["sample_attempts"])
        check(f"{symbol}.sample_count", profile.sample_count, diag["recorded_samples"])
        check(f"{symbol}.diagnostic_coverage", profile.coverage_ratio, diag["coverage_ratio"])
        expected_selection = reconstructed_by_symbol[symbol]
        expected_status = "SELECTOR_REJECTED" if not expected_selection.eligible else "SELECTOR_UNRANKABLE" if not expected_selection.rankable else "RANKED"
        check(f"{symbol}.lifecycle", expected_status, diag["status"])
        per_symbol.append(dict(
            symbol=symbol, classification=expected_status, gates=gate_rows,
            depth={name: getattr(profile, name) for name in (
                "order_notional", "max_depth_participation_ratio", "required_depth", "bid_depth_p25", "bid_depth_p50",
                "ask_depth_p25", "ask_depth_p50", "bid_depth_persistence_ratio", "ask_depth_persistence_ratio", "two_sided_depth_persistence")},
            depth_derivation=dict(formula="order_notional / max_depth_participation_ratio", expected_required_depth=required,
                                  required_depth_match=required_check["result"], weaker_side_expected=weaker,
                                  weaker_side_match=depth_check["result"], gate_threshold=config.min_two_sided_depth_persistence),
            post_fill_count=dict(horizon_seconds=config.markout_horizon_seconds, bid_count=bid_count, ask_count=ask_count,
                                 min_count=minimum_count, configured_minimum=config.min_markout_samples_per_side),
            observation=dict(diag, sample_count_fraction=diag["recorded_samples"] / diag["sample_attempts"] if diag["sample_attempts"] else None,
                             freshness_interpretation="not-fresh skips can reflect quiet ticker/book silence; per-channel ages were not saved"),
            manual_protocol=manual_protocol(profile) if protocol_match else dict(classification="NOT_EVALUABLE", reasons=["frozen protocol text mismatch"]),
        ))
    not_profiled = []
    for symbol in live:
        if symbol in profile_symbols:
            continue
        check(f"{symbol}.no_fabricated_result", False, symbol in result_symbols)
        not_profiled.append(dict(symbol=symbol, classification="NOT_OBSERVABLE_UNDER_CURRENT_OBSERVER_CONTRACT",
                                 selector_rejected=False, lifecycle=diagnostics[symbol], manual_classification="NOT_EVALUABLE"))
    preserved = all(path.read_bytes() == originals[name] for name, path in sources.items() if originals[name] is not None)
    check("evidence_bytes_unchanged", True, preserved)
    repository = Path(__file__).resolve().parents[1]
    code_paths = ("research/audit_pair_selection_run1.py", "research/run_pair_selection.py",
                  "market_data/market_files/market_observer.py", "market_data/market_files/mexc_client.py",
                  "pair_selection/selector_files/pair_selector.py", "pair_selection/selector_files/pair_metrics_updated.py")
    return dict(
        format=FORMAT,
        evidence={name: dict(path=str(path), sha256=sha256(originals[name]) if originals[name] is not None else None)
                  for name, path in sources.items()},
        provenance=dict(run_git_head=data["metadata"]["git_head"], source_hashes={name: sha256((repository/name).read_bytes()) for name in code_paths},
                        frozen_protocol_normalized_sha256=sha256(criteria_text.encode("utf-8")),
                        pre_result_freeze="user-attested protocol; identical pre-completion copies independently checked in task audit; hashes alone do not attest creation time"),
        verdict=dict(gate_application_correctness="PASS" if not mismatches else "BLOCKED_MISMATCH",
                     unintended_exclusion_found=False if not mismatches else "UNRESOLVED_MISMATCH", hidden_inherited_assumptions_found=True,
                     economic_assumptions="NOT_FULLY_VALIDATED", evidence_preserved=preserved,
                     interpretation="mechanical exclusions checked under recorded contract; no rejected pair promoted"),
        pipeline_counts=counts, checks=checks, mismatches=mismatches, symbols=per_symbol,
        not_profiled=not_profiled, parameter_provenance=parameter_provenance(data, config, profiles),
        code_findings=[
            "All hard gates evaluated before ranking; ineligible pairs remain visible and unranked.",
            "Two-sided depth and post-fill count use the weaker/minimum side; worst negative ratio uses maximum.",
            "Mean spread selector gate and percentile manual floor are separate intentional recorded contracts.",
            "Persistence threshold is observer 1 bps, not frozen mean/p25 5 bps.",
            "Missing/nonfinite metrics remain unavailable, never implicitly zero; actual Run 1 nonfinite export list is empty.",
            "Depth is quote-notional within 50 bps per side; required 1000 USDT is derived from budget10 / participation0.01.",
            "Post-fill uses maker BID for taker sell and maker ASK for taker buy; unavailable pre-trade entry mid skips post-fill samples.",
            "Trade proxies are drained before market-sample freshness filtering; they are separate from recorded market states. Post-fill statistics require entry-mid availability and a valid future-mid horizon match.",
            "Each horizon is matched independently; 5s count exceeding 1s count is not evidence of an error.",
            "Existing observer can skip no-sample/return/volatility profiles or propagate build exceptions; lifecycle diagnostics keep requested symbols visible.",
        ],
        freshness_contract=dict(
            formula="consumable validated book AND 0<=now-ticker_received<=max_ticker_age AND 0<=now-depth_received<=max_depth_age AND 0<=now-flow_updated<=max_flow_age; all clocks present",
            readiness="consumable book plus non-None quote, depth, flow volumes and ticker/depth/trade timestamps/receive clocks; a trade is needed for initial readiness",
            flow="flow_updated refreshed every 0.1s even without trades; last trade receive time is a readiness requirement, not the flow freshness clock",
            quiet_market="ticker/book silence can exceed 2000ms without proving corrupt data; exact failing channel in RUNE/UPC unavailable",
        ),
        limitations=[
            "No raw market/ticker snapshots, time-series depth/spread samples, trades or per-channel age traces were saved in this artifact. Cannot independently recalculate upstream universe gates, raw percentiles/persistences/fill-side assignment or individual freshness decisions.",
            "Coverage/depth aggregation/volatility ratio and gate application can be recomputed from saved aggregates; full raw-data correctness is not established by this audit.",
            "UPC last ready=false/fresh=false proves failure under the contract, not its underlying cause; RUNE's 192 skips cannot be assigned to a specific clock.",
            "Infrastructure adoption validation is bounded and separate from economic threshold validation; no live session or strategy tuning.",
        ],
    )


def markdown(report):
    def value(item):
        if isinstance(item, (dict, list)):
            return json.dumps(item, ensure_ascii=True, sort_keys=True)
        return "unavailable" if item is None else str(item)
    def table(headers, rows):
        return ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"] + [
            "| " + " | ".join(value(item).replace("|", "\\|").replace("\n", " ") for item in row) + " |" for row in rows]
    lines = ["# Pair Selector Run 1 exclusion audit v1", "", f"Gate application: **{report['verdict']['gate_application_correctness']}**.",
             "Economic assumptions: **NOT_FULLY_VALIDATED**. No selector-rejected pair is promoted.", ""]
    if report["mismatches"]:
        lines += ["**BLOCKER: recorded output/provenance mismatch.**", "", *table(["Path", "Expected", "Actual"],
                   [(row["path"], row["expected"], row["actual"]) for row in report["mismatches"]]), ""]
    lines += ["## Evidence", "", *table(["Artifact", "SHA-256", "Path"],
              [(name, entry["sha256"], entry["path"]) for name, entry in report["evidence"].items()]), "",
              f"Recorded Run HEAD: `{report['provenance']['run_git_head']}`. Evidence preserved: {report['verdict']['evidence_preserved']}.", "",
              "## Independent hard gates", "", *table(["Symbol", "Gate", "Observed", "Threshold", "Rule", "Expected", "Actual", "Match"],
              [(item["symbol"], gate["gate"], gate["observed"], gate["threshold"], gate["rule"], gate["expected_status"], gate["actual_status"], gate["result"])
               for item in report["symbols"] for gate in item["gates"]]), "",
              "## Depth causal chain", "", "Budget -> observed notional -> participation -> required depth -> side persistence -> minimum side -> configured hard gate.", "",
              *table(["Symbol", "Required USDT", "Bid p25", "Bid p50", "Ask p25", "Ask p50", "Bid persistence", "Ask persistence", "Minimum"],
              [(item["symbol"], *[item["depth"][name] for name in ("required_depth", "bid_depth_p25", "bid_depth_p50", "ask_depth_p25", "ask_depth_p50", "bid_depth_persistence_ratio", "ask_depth_persistence_ratio", "two_sided_depth_persistence")]) for item in report["symbols"]]), "",
              "## Post-fill count at configured horizon", "", *table(["Symbol", "Horizon", "BID", "ASK", "Minimum", "Threshold"],
              [(item["symbol"], *[item["post_fill_count"][name] for name in ("horizon_seconds", "bid_count", "ask_count", "min_count", "configured_minimum")]) for item in report["symbols"]]), "",
              "## Manual frozen protocol (separate from selector)", "", *table(["Symbol", "Manual classification", "Reasons; known failures remain visible"],
              [(item["symbol"], item["manual_protocol"]["classification"], item["manual_protocol"]["reasons"]) for item in report["symbols"]]), ""]
    for item in report["symbols"]:
        lines += [f"### {item['symbol']}", ""]
        for horizon in item["manual_protocol"].get("horizons", []):
            lines += [f"{horizon['horizon_seconds']:g}s: weaker median={value(horizon['weaker_median_bps'])}, floor={value(horizon['median_floor_bps'])}; worst negative ratio={value(horizon['worst_negative_ratio'])} <=0.5; counts={value(horizon['counts'])} (>=10 each).", ""]
    lines += ["## Observation and freshness", "", *table(["Symbol", "Status", "Attempts", "Recorded", "Not ready", "Not fresh", "Coverage", "Count fraction"],
              [(item["symbol"], item["classification"], *[item["observation"].get(name) for name in ("sample_attempts", "recorded_samples", "skipped_not_ready", "skipped_not_fresh", "coverage_ratio", "sample_count_fraction")]) for item in report["symbols"]]), ""]
    for item in report["not_profiled"]:
        lines += [f"{item['symbol']}: **{item['classification']}**, not rejected by selector; lifecycle={value(item['lifecycle'])}.", ""]
    lines += [value(report["freshness_contract"]), "", "## Parameter provenance", "",
              *table(["Parameter", "Value", "Class", "Source", "Changes selection semantics", "Effect"],
              [(row["parameter"], row["value"], row["classification"], row["source"], row["changing_alters_selection_semantics"], row["effect"]) for row in report["parameter_provenance"]]), "",
              "## Code findings", "", *["- " + finding for finding in report["code_findings"]], "",
              "## Scope limits", "", *["- " + limitation for limitation in report["limitations"]], ""]
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("input", "selector-config", "selection-criteria", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        outputs = [args.output.resolve(), args.output.with_suffix(".md").resolve()]
        protected = [args.input.resolve(), args.selector_config.resolve(), args.selection_criteria.resolve(),
                     args.input.parent.resolve() / "exit_code.txt", args.input.parent.resolve() / "terminal.log"]
        if outputs[0] == outputs[1] or any(path in protected for path in outputs):
            raise ValueError("audit output must not overwrite any evidence file; use a .json output path")
        report = audit_files(args.input, args.selector_config, args.selection_criteria)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
        args.output.with_suffix(".md").write_text(markdown(report), encoding="utf-8")
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as error:
        parser.error(str(error).encode("ascii", "backslashreplace").decode("ascii"))
    print(json.dumps(dict(verdict=report["verdict"], gate_count=sum(len(item["gates"]) for item in report["symbols"]),
                          mismatches=len(report["mismatches"]), json=str(args.output.resolve()), markdown=str(args.output.with_suffix(".md").resolve())), ensure_ascii=True))
    return 1 if report["mismatches"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
