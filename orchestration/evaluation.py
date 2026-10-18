"""Research: the cohort the existing Pair Selector ranks, plus activity measured on the same observation.

The live source reuses research.run_pair_selection (ValidatedMexc, prescreen, history, observer,
select_pairs), preserving its legacy default and supporting opt-in balanced discovery. It attaches the activity recorder to the observer's own
on_market_state hook and counting the samples it skipped. The fixture source feeds the real
build_pair_profile / select_pairs with scripted synthetic windows (offline qualification only).
Either way the selection keeps the selector's own semantics: a relative rank in one cohort.
"""
from dataclasses import asdict
import math

from orchestration.activity import ActivityRecorder
from orchestration.contracts import canonical_sha256
from pair_selection.selector_files.pair_selector import SelectorConfig, build_pair_profile, select_pairs


def _finite(value):
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {k: _finite(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_finite(v) for v in value]
    return value


def selection_payload(results, config, *, quality_status, observed_at_ms, ttl_ms, members):
    rows = [_finite(asdict(result)) for result in results]
    cohort = dict(members=sorted(members), config=asdict(config),
                  windows={r["symbol"]: [r["window_start"], r["window_end"]] for r in rows})
    return dict(quality_status=quality_status, observed_at_ms=observed_at_ms, expires_at_ms=observed_at_ms + ttl_ms,
                cohort_sha256=canonical_sha256(cohort), results=rows, members=sorted(members),
                score_semantics="RELATIVE_COHORT_NOT_EXPECTED_PROFIT")


class FixtureResearchSource:
    """Scripted cohorts for offline workflows: each observe() returns the next window (finite)."""

    def __init__(self, windows, *, selector_config, metadata, limits):
        self.windows, self.config, self.metadata, self.limits = list(windows), selector_config, metadata, limits
        self.index = 0

    def observe(self, now_ms, ttl_ms):
        if self.index >= len(self.windows):
            raise RuntimeError("FIXTURE_RESEARCH_EXHAUSTED")
        window = self.windows[self.index]
        self.index += 1
        recorder = ActivityRecorder(self.limits)
        profiles = []
        for spec in window["symbols"]:
            profiles.append(synthetic_profile(spec))
            for state in spec["activity_states"]:
                recorder.observe(state)
            recorder.skipped(spec["symbol"], spec.get("skipped", 0))
        results = select_pairs(profiles, self.config)
        members = [spec["symbol"] for spec in window["symbols"]]
        selection = selection_payload(results, self.config, quality_status=window.get("quality", "COMPLETE"),
                                      observed_at_ms=now_ms, ttl_ms=ttl_ms, members=members)
        # Fixture marks are observed "now" (synthetic windows carry no wall time of their own).
        marks = {s: dict(m, observed_at_ms=now_ms) for s, m in recorder.marks().items()}
        return dict(selection=selection, activity={s: recorder.summary(s) for s in members},
                    metadata={s: self.metadata[s] for s in members if s in self.metadata}, marks=marks)


def synthetic_profile(spec):
    """A selector window from explicit synthetic samples (spread bps, depths, returns), 1 s apart."""
    n = spec["samples"]
    times = [float(t) for t in range(n)]
    spread = [(t, spec["spread_bps"] + (0.1 * (i % 3))) for i, t in enumerate(times)]
    # Depth dips below the required depth every fifth sample and recovers (replenishment is observable).
    bid = [(t, spec["depth"] if i % 5 else 100.0) for i, t in enumerate(times)]
    ask = [(t, spec["depth"] * 1.1 if (i + 2) % 5 else 100.0) for i, t in enumerate(times)]
    returns = [0.0001 * ((i % 5) - 2) for i in range(n - 1)]
    vol = [abs(r) * 1e4 for r in returns]
    markout = dict(spec["markout"]) if "markout" in spec else None
    return build_pair_profile(spec["symbol"], 0.0, float(n - 1), spread, bid, ask, returns, vol,
                              spread_threshold_bps=1.0, order_notional=100.0, max_depth_participation_ratio=0.5,
                              volatility_thresholds_bps=[5.0, 10.0], volatility_horizon_seconds=1.0,
                              volatility_window_size=5, markout_profile=markout,
                              post_fill_move_profile=spec.get("post_fill_move"))


class LiveResearchSource:
    """Public MEXC research through research.run_pair_selection (requires authorized public acquisition)."""

    def __init__(self, *, args, selector_config, config_evidence, limits, ttl_ms):
        self.args, self.config, self.evidence, self.limits, self.ttl_ms = args, selector_config, config_evidence, limits, ttl_ms
        self.targeted_research = getattr(args, "target_symbols", None) is not None

    def observe(self, now_ms, ttl_ms):
        import asyncio
        return asyncio.run(self._observe(now_ms, ttl_ms))

    async def _observe(self, now_ms, ttl_ms):
        from market_data.market_files.validated_mexc import ValidatedMexc
        from research.run_pair_selection import run_selection, strict_report
        from pair_selection.selector_files.discovery_policy import BALANCED, PROBED
        recorder = ActivityRecorder(self.limits)
        windows = ({"on_observation_window": lambda members: recorder.rows.clear()}
                   if getattr(self.args, "discovery_policy", None) in (BALANCED, PROBED) else {})
        report = await run_selection(self.args, self.config, self.evidence, [], on_market_state=recorder.observe,
                                     **windows)
        members = list(report["live_observation_symbols"])
        for symbol in members:
            row = report["observation_diagnostics"].get(symbol, {})
            observed = recorder.rows.get(symbol, {}).get("samples", 0)
            recorder.skipped(symbol, max(0, row.get("sample_attempts", 0) - observed))
        results = [_result_from_report(r) for r in report["selector_results"]]
        quality = "COMPLETE" if report["metadata"]["status"] == "COMPLETE" else report["metadata"]["status"]
        selection = selection_payload(results, self.config, quality_status=quality, observed_at_ms=now_ms,
                                      ttl_ms=ttl_ms, members=members)
        if "targeted_research" in report:
            selection.update(selection_origin="TARGETED_RESEARCH",
                requested_symbols=report["targeted_research"]["requested_symbols"],
                admission=report["targeted_research"]["admission"])
        # Metadata for planning only: the runner re-reads and compares every used field before arming.
        if "targeted_research" in report:
            markets = report["targeted_research"]["raw_market_metadata"]
        elif "discovery" in report:
            markets = report["discovery"]["raw_market_metadata"]
        else:
            exchange = ValidatedMexc({"enableRateLimit": True})
            try:
                markets = await exchange.load_markets()
            finally:
                await exchange.close()
        listing = ({r["symbol"]: r["listing_risk"] for r in report["discovery"]["universe_audit"]}
                   if "discovery" in report else None)
        if "targeted_research" in report:
            listing = {r["symbol"]: r["listing_risk"] for r in report["targeted_research"]["admission"]
                       if "listing_risk" in r}
        return dict(selection=selection, activity={s: recorder.summary(s) for s in members},
                    metadata={s: markets[s] for s in members if s in markets}, marks=recorder.marks(),
                    legacy_report=strict_report(report), **({"listing_risk": listing} if listing is not None else {}))


def _result_from_report(row):
    from pair_selection.selector_files.pair_selector import GateResult, SelectionResult
    return SelectionResult(**dict(row, gate_results={k: GateResult(**v) for k, v in row["gate_results"].items()},
                                  missing_ranking_features=tuple(row["missing_ranking_features"])))


def selector_config(value):
    return SelectorConfig(**value)
