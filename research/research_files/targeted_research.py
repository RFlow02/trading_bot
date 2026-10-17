"""Operator-declared research cohort. Admission only; never allocate or replace."""
from collections import Counter

from common.instrument import Instrument
from research.research_files.balanced_discovery import audit_universe
from research.research_files.market_history_gate import fetch_market_history_evidence
from pair_selection.selector_files.market_history import history_evidence_fields

TARGETED = "TARGETED_RESEARCH"


def initialize(report, symbols):
    report["metadata"]["execution_mode"] = TARGETED
    report["targeted_research"] = dict(
        policy=TARGETED, requested_symbols=list(symbols),
        selection_semantics="OPERATOR_EXPERIMENTAL_SELECTION_NOT_ECONOMIC_RANKING",
        replacements_allowed=False, maximum_observation_windows=1, observation_windows=[],
        admission_checks=["EXACT_METADATA_IDENTITY", "MARKET_UNIVERSE", "BUDGET", "DECLARED_SPREAD_VOLUME_FILTERS",
                          "LISTING_RISK", "OPTIONAL_HISTORY"],
        admission=[dict(symbol=s, request_index=i, status="UNAVAILABLE", reason="ADMISSION_NOT_STARTED")
                   for i, s in enumerate(symbols, 1)],
        raw_market_metadata={}, raw_tickers={}, api_symbols=[], sample_evidence={}, outcomes=[],
        post_fill_semantics="PUBLIC_TRADE_FILL_PROXIES_NOT_ORDERS_OR_EXECUTED_FILLS",
    )


async def admit(exchange, markets, api_symbols, tickers, args, report):
    evidence, counts = report["targeted_research"], report["pipeline_counts"]
    requested = evidence["requested_symbols"]
    _, audit = audit_universe(markets, api_symbols, tickers, args)
    by_symbol = {r["symbol"]: r for r in audit}
    evidence.update(snapshot_scope="FULL_UNIVERSE_IDENTITY_CHECK_TARGET_METADATA_RETAINED",
                    universe_count=len(markets),
                    raw_market_metadata={s: markets[s] for s in requested if s in markets},
                    raw_tickers={s: tickers[s] for s in requested if s in tickers},
                    api_symbols=sorted(api_symbols))
    frequencies = Counter(requested)
    live, admission = [], []
    for index, symbol in enumerate(requested, 1):
        row = dict(symbol=symbol, request_index=index, status="UNAVAILABLE", reason="MARKET_NOT_FOUND")
        if symbol in by_symbol:
            native = by_symbol[symbol]
            row.update(native, request_index=index,
                       status="PASS" if native["reason"] is None else "FAIL")
            if row["status"] == "PASS":
                row["instrument"] = Instrument.from_market(dict(markets[symbol])).payload()
            if native["reason"] in ("TICKER_MISSING_OR_INVALID", "QUOTE_MISSING_INVALID_OR_CROSSED",
                                    "QUOTE_VOLUME_MISSING_OR_INVALID", "MINIMUM_UNKNOWN_OR_INVALID"):
                row["status"] = "UNAVAILABLE"
        if frequencies[symbol] > 1:
            row.update(status="FAIL", reason="DUPLICATE_REQUEST")
        admission.append(row)
    evidence["admission"] = admission
    # These counters describe the requested subset, not a top-N shortlist.
    for name in ("spot_usdt_markets", "active_spot_usdt_markets", "api_enabled_spot_usdt",
                 "limit_maker_supported", "eligible_markets"):
        counts[name] = sum(by_symbol[s]["gate_counts"].get(name, 0) for s in set(requested) if s in by_symbol)
    counts["budget_compatible_markets"] = sum(by_symbol[s]["budget_compatible"] for s in set(requested) if s in by_symbol)
    counts["prescreen_candidate_count"] = sum(r["status"] == "PASS" for r in admission)
    for row in admission:
        if row["status"] != "PASS":
            continue
        if args.min_market_history_days is not None:
            history = report["configuration"]["market_history"]
            row.update(history_evidence_fields(history))
            counts["history_candidates_checked"] += 1
            row.update(await fetch_market_history_evidence(exchange, row["symbol"], history))
            if row["history_gate_status"] != "PASS_HISTORY_PROVEN":
                counts["history_unavailable_count"] += 1
                row.update(status="UNAVAILABLE", reason="AGE_UNAVAILABLE")
                continue
            counts["history_pass_count"] += 1
        live.append(row["symbol"])
    report["live_observation_symbols"] = live
    counts["live_observation_candidate_count"] = len(live)
    report["configuration"]["live_count_availability"] = f"{len(live)} admitted of {len(requested)} explicit requests; no replacements"
    report["configuration"]["candidate_count_semantics"] = "TARGETED_SUBSET_NO_PRESCREEN_OR_LIVE_COUNT_CUTOFF"
    return live


def finalize(report):
    """Retain an explicit result for every request, including early acquisition failures."""
    evidence = report["targeted_research"]
    profiles = {p["symbol"]: p for p in report["profiles"]}
    results = {r["symbol"]: r for r in report["selector_results"]}
    outcomes = []
    for row in evidence["admission"]:
        symbol = row["symbol"]
        diagnostics = report["observation_diagnostics"].get(symbol, {})
        profile, result = profiles.get(symbol), results.get(symbol)
        technical = (diagnostics.get("runtime_stream_failure_reason")
                     or diagnostics.get("warmup_failure_reason"))
        status, reason = row["status"], row["reason"]
        if reason == "ADMISSION_NOT_STARTED":
            reason = "ADMISSION_UNAVAILABLE: " + report["metadata"]["status"]
            row["reason"] = reason
        if status == "PASS":
            status, reason = ("FAIL", technical) if technical else (
                ("UNAVAILABLE", diagnostics.get("profile_construction_failure_reason") or "PROFILE_UNAVAILABLE") if profile is None else
                ("UNAVAILABLE", "SELECTOR_RESULT_UNAVAILABLE") if result is None else
                ("FAIL", "PAIR_SELECTOR_REJECTED") if not result["eligible"] else
                ("UNAVAILABLE", "PAIR_SELECTOR_UNRANKABLE") if not result["rankable"] else
                ("PASS", "OBSERVED_AND_RANKABLE_NOT_RELEASE_ELIGIBILITY"))
        outcomes.append(dict(symbol=symbol, request_index=row["request_index"], status=status, reason=reason,
                             profile_available=profile is not None,
                             coverage_ratio=None if profile is None else profile.get("coverage_ratio"),
                             recorded_samples=diagnostics.get("recorded_samples"),
                             sample_attempts=diagnostics.get("sample_attempts"),
                             post_fill_evidence_status=evidence["sample_evidence"].get(symbol, {}).get(
                                 "post_fill_status", "UNAVAILABLE")))
    evidence["outcomes"] = outcomes
    if report["metadata"]["status"] == "COMPLETE" and (
            any(r["status"] != "PASS" for r in evidence["admission"])
            or any(report["observation_diagnostics"].get(s, {}).get("runtime_stream_failure_reason")
                   for s in report["live_observation_symbols"])):
        report["metadata"]["status"] = "PARTIAL"
    if evidence["observation_windows"]:
        evidence["observation_windows"][0]["status"] = report["metadata"]["status"]
