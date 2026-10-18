"""Public research runner adapted from test_live_multi_profile; never executes orders."""
import argparse
import asyncio
from dataclasses import asdict, fields
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
from time import monotonic

import ccxt

from market_data.market_files.book_integrity import RecoveryPolicy
from market_data.market_files.market_observer import observe_pair_profiles
from market_data.market_files.mexc_client import fetch_mexc_api_symbols
from market_data.market_files.validated_mexc import ValidatedMexc, CCXT_VERSION, SOURCE_PINS
from pair_selection.selector_files.market_universe_updated import (
    filter_gate0, filter_budget_compatible, prescreen_market_making_candidates,
)
from pair_selection.selector_files.pair_selector import SelectorConfig, select_pairs
from pair_selection.selector_files.market_history import (
    history_evidence_fields, market_history_configuration, validate_min_market_history_days,
)
from research.research_files.market_history_gate import fetch_market_history_evidence
from pair_selection.selector_files.discovery_policy import BALANCED, LEGACY, PROBED, DiscoveryConfig, allocate

FORMAT = "pair_selector_live_runner_v1"
SCORE_MEANING = (
    "PAIR SELECTOR SCORES ARE RELATIVE RANK SCORES WITHIN THE OBSERVED ELIGIBLE / RANKABLE COHORT."
)
SCORE_EXCLUSIONS = ["expected P&L", "expected edge", "probability of profitability", "absolute quality score"]


class _EncodingSafeStream:
    """Display-only fallback for capture streams that cannot be reconfigured."""
    def __init__(self, stream):
        self._stream = stream

    def write(self, text):
        try:
            return self._stream.write(text)
        except UnicodeEncodeError as error:
            encoding = getattr(self._stream, "encoding", None)
            if not isinstance(encoding, str):
                encoding = error.encoding
            printable = text.encode(encoding, errors="backslashreplace").decode(encoding)
            self._stream.write(printable)
            return len(text)

    def __getattr__(self, name):
        return getattr(self._stream, name)


def configure_console_output():
    """Protect all workflow prints, including observer/helper and argparse output."""
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name)
        if stream is None or isinstance(stream, _EncodingSafeStream):
            continue
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            # Mocks/capture streams may lack or deny reconfigure. Only encoding
            # failures get escaped in the fallback; other write errors propagate.
            setattr(sys, name, _EncodingSafeStream(stream))


def parser():
    result = argparse.ArgumentParser(description=__doc__)
    result.add_argument("--duration-seconds", type=float, default=900.0)
    result.add_argument("--sample-interval-seconds", type=float, default=0.5)
    result.add_argument("--attempt-telemetry", action="store_true",
                        help="opt-in temporal evidence for TARGETED_RESEARCH; bounded sidecar beside --output")
    result.add_argument("--research-bootstrap", choices=("OBSERVE", "FIRST_DELTA_SEED"), default=None,
                        help="Targeted Research only: bounded bootstrap trace or experimental native first-delta seed")
    result.add_argument("--research-capabilities", action="store_true",
                        help="Targeted Research only: study valid quotes/depth independently of first-trade readiness")
    result.add_argument("--record-market-events", type=Path, default=None,
                        help="Targeted Research only: new external directory for bounded schema-2 events and checkpoints")
    result.add_argument("--record-max-mib", type=int, default=64,
                        help="event file budget for --record-market-events, 4..512 MiB; exceeding it makes the recording UNAVAILABLE")
    result.add_argument("--experimental-warmup-seconds", type=float, default=None,
                        help="explicit nominal sleep budget, ceil(seconds/interval); requires targeted attempt telemetry")
    result.add_argument("--prescreen-count", type=int, default=10)
    result.add_argument("--live-candidate-count", type=int, default=5)
    result.add_argument("--prescreen-only", action="store_true",
                        help="save the complete cheap prescreen and stop; live counts and history acquisition are not applicable")
    result.add_argument("--discovery-policy", choices=(LEGACY, BALANCED, PROBED), default=LEGACY)
    result.add_argument("--discovery-config", type=Path,
                        help="exact DiscoveryConfig JSON; valid only with BALANCED_DISCOVERY_V1 or PROBED_DISCOVERY_V1")
    result.add_argument("--probe-config", type=Path,
                        help="exact ProbeConfig JSON; valid only with PROBED_DISCOVERY_V1")
    enrichment = "; Balanced/Probed discovery only, opt-in, can only describe or exclude candidates"
    result.add_argument("--prescreen-snapshots", type=int, default=1,
                        help="public ticker snapshots for median allocation coordinates and a stability veto" + enrichment)
    result.add_argument("--snapshot-interval-seconds", type=float, default=60.0,
                        help="pause between prescreen snapshots" + enrichment)
    result.add_argument("--exclude-concept-plates", nargs="+", default=None,
                        help="exact venue sector tags (info.conceptPlates) to exclude, e.g. 'Tokenized Stocks'" + enrichment)
    result.add_argument("--min-venue-listing-age-days", type=float, default=None,
                        help="minimum age from the venue's info.firstOpenTime (a venue claim, not a history proof)" + enrichment)
    result.add_argument("--listing-announcements", type=Path, default=None,
                        help="operator announcement snapshot (STARK_LISTING_ANNOUNCEMENTS_V1); veto only" + enrichment)
    result.add_argument("--target-symbols", nargs="+", default=None,
                        help="TARGETED_RESEARCH: exact operator-selected metadata symbols; one window, no replacements")
    result.add_argument("--budget", type=float, default=10.0)
    result.add_argument("--max-depth-participation-ratio", type=float, default=0.01)
    result.add_argument("--min-market-history-days", type=int, default=None,
                        help="optional daily-history lower-bound proof; not an exact listing age")
    result.add_argument("--min-quote-volume", type=float, default=20000.0)
    result.add_argument("--min-spread-bps", type=float, default=3.0)
    result.add_argument("--max-spread-bps", type=float, default=100.0)
    result.add_argument("--selector-config", type=Path, required=True)
    result.add_argument("--output", type=Path, default=Path("research/outputs/pair_selection_v1/session.json"))
    return result


def validate_arguments(args):
    discovery = load_discovery_config(args)
    targets = getattr(args, "target_symbols", None)
    telemetry = getattr(args, "attempt_telemetry", False)
    warmup_seconds = getattr(args, "experimental_warmup_seconds", None)
    if getattr(args, "research_bootstrap", None) is not None and targets is None:
        raise ValueError("research-bootstrap requires explicit target-symbols")
    if getattr(args, "research_capabilities", False) and targets is None:
        raise ValueError("research-capabilities requires explicit target-symbols")
    event_directory = getattr(args, "record_market_events", None)
    if event_directory is not None:
        if targets is None:
            raise ValueError("record-market-events requires explicit target-symbols")
        budget = getattr(args, "record_max_mib", 64)
        if type(budget) is not int or not 4 <= budget <= 512:
            raise ValueError("record-max-mib must be an integer in [4,512]")
        if Path(event_directory).exists() or Path(args.output).exists():
            raise ValueError("Research recording requires fresh event directory and output JSON")
        repo = Path(__file__).resolve().parents[1]
        if Path(event_directory).resolve().is_relative_to(repo):
            raise ValueError("extended Research event datasets must be outside the repository")
    if telemetry and targets is None:
        raise ValueError("attempt-telemetry currently requires explicit target-symbols Research")
    if telemetry and Path(args.output).exists():
        raise ValueError("attempt telemetry requires a new output JSON; existing evidence is never overwritten")
    if warmup_seconds is not None:
        if not telemetry or type(warmup_seconds) not in (int, float) or not math.isfinite(warmup_seconds) or warmup_seconds <= 0:
            raise ValueError("experimental-warmup-seconds must be positive finite and requires attempt-telemetry")
        if args.sample_interval_seconds <= 0 or not math.isfinite(warmup_seconds / args.sample_interval_seconds):
            raise ValueError("experimental warmup/interval must be finite")
    if targets is not None:
        if type(targets) is not list or not targets or any(type(s) is not str or not s or s != s.strip() for s in targets):
            raise ValueError("target-symbols must be a nonempty list of exact symbols")
        if discovery is not None or getattr(args, "prescreen_only", False):
            raise ValueError("target-symbols is incompatible with Balanced Discovery and prescreen-only")
    validate_min_market_history_days(getattr(args, "min_market_history_days", None))
    for name in ("duration_seconds", "sample_interval_seconds", "budget",
                 "min_quote_volume", "min_spread_bps", "max_spread_bps",
                 "max_depth_participation_ratio"):
        value = getattr(args, name)
        if not math.isfinite(value) or value < 0:
            raise ValueError(f"{name} must be finite and nonnegative")
    if min(args.duration_seconds, args.sample_interval_seconds, args.budget) <= 0:
        raise ValueError("duration, sample interval and budget must be positive")
    if not 0 < args.max_depth_participation_ratio <= 1:
        raise ValueError("max_depth_participation_ratio must be > 0 and <= 1")
    if args.max_spread_bps < args.min_spread_bps:
        raise ValueError("max spread must be >= min spread")
    if getattr(args, "prescreen_only", False):
        return 0
    if targets is None and (args.prescreen_count < 1 or args.live_candidate_count < 1):
        raise ValueError("candidate counts must be positive")
    if targets is None and args.live_candidate_count > args.prescreen_count:
        raise ValueError("live-candidate-count must not exceed prescreen-count")
    if discovery is not None and discovery.max_candidate_observations < args.live_candidate_count:
        raise ValueError("discovery observation budget must cover the first whole cohort")
    probe = load_probe_config(args)
    if probe is not None and probe.max_probe_candidates < args.live_candidate_count:
        raise ValueError("probe budget must be able to fill the first whole cohort")
    validate_enrichment(args, discovery)
    attempts = args.duration_seconds / args.sample_interval_seconds
    if not math.isfinite(attempts):
        raise ValueError("duration/sample interval must be finite")
    if getattr(args, "research_capabilities", False) or getattr(args, "record_market_events", None) is not None:
        # Fail before any connection: the Research checkpoint ledger holds at most 4096 rows per symbol
        # (one per warm-up and per observation attempt); exceeding it would only surface after the live window.
        warmup = (60 if warmup_seconds is None else math.ceil(warmup_seconds / args.sample_interval_seconds))
        if warmup + math.ceil(attempts) > 4096:
            raise ValueError("Research checkpoint capacity: warm-up + observation attempts exceed 4096 per symbol")
    return math.ceil(attempts)


def validate_enrichment(args, discovery):
    snapshots = getattr(args, "prescreen_snapshots", 1)
    interval = getattr(args, "snapshot_interval_seconds", 60.0)
    used = (snapshots != 1 or any(getattr(args, name, None) is not None for name in (
        "exclude_concept_plates", "min_venue_listing_age_days", "listing_announcements")))
    if used and discovery is None:
        raise ValueError("discovery enrichment options require BALANCED_DISCOVERY_V1 or PROBED_DISCOVERY_V1")
    if type(snapshots) is not int or not 1 <= snapshots <= 5:
        raise ValueError("prescreen-snapshots must be an integer from 1 to 5")
    if type(interval) not in (int, float) or not math.isfinite(interval) or not 0 < interval <= 600:
        raise ValueError("snapshot-interval-seconds must be in (0, 600]")
    plates = getattr(args, "exclude_concept_plates", None)
    if plates is not None and (not plates or any(type(p) is not str or not p.strip() or p != p.strip() for p in plates)):
        raise ValueError("exclude-concept-plates must be exact nonempty tags")
    age = getattr(args, "min_venue_listing_age_days", None)
    if age is not None and (not math.isfinite(age) or age <= 0):
        raise ValueError("min-venue-listing-age-days must be positive and finite")


def load_discovery_config(args):
    policy = getattr(args, "discovery_policy", LEGACY)
    path = getattr(args, "discovery_config", None)
    if policy == LEGACY:
        if path is not None:
            raise ValueError("discovery-config requires BALANCED_DISCOVERY_V1")
        return None
    if policy not in (BALANCED, PROBED):
        raise ValueError("unknown discovery policy")
    if path is None:
        return DiscoveryConfig()
    from orchestration.contracts import strict_loads
    contents = strict_loads(Path(path).read_bytes())
    if type(contents) is not dict or set(contents) != {f.name for f in fields(DiscoveryConfig)}:
        raise ValueError("discovery config must contain exactly the DiscoveryConfig fields")
    return DiscoveryConfig(**contents)


def load_probe_config(args):
    """ProbeConfig for PROBED_DISCOVERY_V1 (defaults, or an exact JSON); None for every other policy."""
    path = getattr(args, "probe_config", None)
    if getattr(args, "discovery_policy", LEGACY) != PROBED:
        if path is not None:
            raise ValueError("probe-config requires PROBED_DISCOVERY_V1")
        return None
    from research.research_files.probed_discovery import ProbeConfig
    if path is None:
        return ProbeConfig()
    from orchestration.contracts import strict_loads
    contents = strict_loads(Path(path).read_bytes())
    if type(contents) is not dict or set(contents) != {f.name for f in fields(ProbeConfig)}:
        raise ValueError("probe config must contain exactly the ProbeConfig fields")
    return ProbeConfig(**contents)


def load_selector_config(path):
    """Exact eight-field mapping; validation uses the existing SelectorConfig."""
    path = path.resolve()
    raw = path.read_bytes()

    def unique_object(pairs):
        data = {}
        for key, value in pairs:
            if key in data:
                raise ValueError(f"duplicate config field: {key}")
            data[key] = value
        return data

    def invalid_constant(value):
        raise ValueError(f"nonfinite JSON config value: {value}")

    contents = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_object,
                          parse_constant=invalid_constant)
    names = {field.name for field in fields(SelectorConfig)}
    if not isinstance(contents, dict) or set(contents) != names:
        raise ValueError("selector config must contain exactly the eight SelectorConfig fields")
    for name, value in contents.items():
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError(f"{name} must be a finite JSON number")
    if type(contents["min_markout_samples_per_side"]) is not int:
        raise ValueError("min_markout_samples_per_side must be an integer")
    config = SelectorConfig(**contents)
    return config, {"path": str(path), "contents": contents,
                    "sha256": hashlib.sha256(raw).hexdigest(),
                    "threshold_validation": "USER_SUPPLIED / NO CANONICAL VALIDATED CONFIG ESTABLISHED"}


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def utc_now_ms():
    """One reference clock read at prescreen start, only when history gating is enabled."""
    return int(datetime.now(timezone.utc).timestamp() * 1000)


def git_head():
    root = Path(__file__).resolve().parents[1]
    try:
        return subprocess.check_output(
            ["git", "-c", f"safe.directory={root.as_posix()}", "rev-parse", "HEAD"],
            cwd=root, text=True, stderr=subprocess.DEVNULL, timeout=5,
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return None  # Explicitly unavailable, never invent a revision.


def require_validated_public_exchange(exchange):
    if not isinstance(exchange, ValidatedMexc):
        raise ValueError("Pair selection requires repository-owned ValidatedMexc; stock MEXC is rejected")
    if any(getattr(exchange, key, None) for key in ("apiKey", "secret", "password", "uid")):
        raise ValueError("public-only runner disallows credentials")
    if exchange.options.get("defaultType") != "spot":
        raise ValueError("public spot exchange required")
    supervisor = exchange.book_supervisor
    if (supervisor.book_policy is not RecoveryPolicy.FAIL_STOP
            or supervisor.transport_policy is not RecoveryPolicy.FAIL_STOP):
        raise ValueError("runner requires FAIL_STOP book and transport policies")


def observation_parameters(args, attempts):
    # Existing exploratory flow settings. Budget supplies the same research
    # notional to the universe check and observer; it does not fund an order.
    return dict(
        sample_interval_seconds=args.sample_interval_seconds, sample_attempts=attempts,
        max_warmup_attempts=(60 if getattr(args, "experimental_warmup_seconds", None) is None else
            math.ceil(args.experimental_warmup_seconds / args.sample_interval_seconds)),
        max_ticker_age_ms=2000, max_depth_age_ms=2000,
        max_flow_age_ms=2000, volatility_horizon_seconds=1.0, volatility_window_size=5,
        max_return_lag_seconds=0.25, spread_threshold_bps=1.0, order_notional=args.budget,
        max_depth_participation_ratio=args.max_depth_participation_ratio, volatility_thresholds_bps=[0.5, 1.0, 2.0],
        max_gap_seconds=1.0, markout_horizons=[1.0, 5.0], markout_max_lag_seconds=0.25,
    )


async def run_selection(args, config, config_evidence, cli_args, *, exchange=None, on_market_state=None,
                        on_observation_window=None):
    """Own one validated adapter; reuse universe primitives, observer and selector."""
    attempts = validate_arguments(args)
    started, clock_start = utc_now(), monotonic()
    observation = observation_parameters(args, attempts)
    derived_required_depth = args.budget / args.max_depth_participation_ratio
    min_history_days = getattr(args, "min_market_history_days", None)
    prescreen_only = getattr(args, "prescreen_only", False)
    discovery_config = load_discovery_config(args)
    targets = getattr(args, "target_symbols", None)
    counts = {name: None for name in (
        "total_markets", "spot_usdt_markets", "active_spot_usdt_markets",
        "api_enabled_spot_usdt", "limit_maker_supported", "eligible_markets",
        "budget_compatible_markets", "prescreen_candidate_count",
        "live_observation_candidate_count", "profiles_produced",
        "selector_eligible_count", "selector_rankable_count",
    )}
    counts.update(profiles_produced=0, selector_eligible_count=0, selector_rankable_count=0)
    counts.update(history_candidates_checked=0, history_pass_count=0,
                  history_unavailable_count=0, history_not_checked_after_target_count=0)
    report = {
        "metadata": {"format": FORMAT, "git_head": git_head(), "utc_start": started,
                     "utc_end": None, "elapsed_wall_seconds": None,
                     "entrypoint": "python -B -m research.run_pair_selection",
                     "cli_args": list(cli_args), "ccxt_version": ccxt.__version__,
                     "validated_mexc": {"adapter": "ValidatedMexc", "required_ccxt_version": CCXT_VERSION,
                                        "source_pins": dict(SOURCE_PINS),
                                        "book_policy": "FAIL_STOP", "transport_policy": "FAIL_STOP",
                                        "source_verification": "NOT_STARTED"},
                     "market_scope": "PUBLIC MEXC SPOT ONLY", "status": "NOT_STARTED",
                     "errors": [], "score_meaning": SCORE_MEANING,
                     "scores_do_not_measure": SCORE_EXCLUSIONS,
                     "unavailable_metrics": "null; see lifecycle, gate status and missing-feature reasons",
                     "scaling": "scaling beyond the tested symbol count remains unvalidated; no authoritative per-connection limit verified"},
        "configuration": {
            "market_history": {"status": "DISABLED" if min_history_days is None else "NOT_STARTED",
                               "min_market_history_days": min_history_days},
            "selector_config": config_evidence,
            "requested_duration_seconds": args.duration_seconds,
            "sample_interval_seconds": args.sample_interval_seconds,
            "derived_sample_attempts": attempts,
            "duration_policy": "ceil(duration/interval); warm-up, REST, processing and cleanup add wall time; stream failure may end sampling early",
            "prescreen": {name: getattr(args, name) for name in (
                "prescreen_count", "live_candidate_count", "budget", "min_quote_volume",
                "min_spread_bps", "max_spread_bps")},
            "observation": observation,
            "max_depth_participation_ratio": args.max_depth_participation_ratio,
            "order_notional": args.budget,
            "derived_required_depth": derived_required_depth,
            "profile_required_depth_consistency": {
                "relative_tolerance": 1e-9, "all_consistent": None, "per_symbol": {},
            },
            "run2_research_interpretation": {
                "status": "DOCUMENTED_ONLY_NOT_EXECUTED_BY_CODE",
                "max_inventory_per_pair_usdt": 30, "max_unwind_participation": 0.20,
                "depth_band_bps": 50,
                "limits": "Inventory assumption is not enforced; reconcile with Quote Engine / InventoryState before quoting or paper. The band does not bound slippage or expected unwind cost; depth is a liquidity sanity filter, not an edge filter.",
            } if math.isclose(derived_required_depth, 150.0, rel_tol=1e-9, abs_tol=0.0) else None,
            "freshness": {key: observation[key] for key in (
                "max_ticker_age_ms", "max_depth_age_ms", "max_flow_age_ms")},
            "sampling_counters": "per-symbol observation attempts; readiness/freshness skips may overlap; warm-up counted separately",
        },
        "pipeline_counts": counts, "prescreen_candidates": [],
        "live_observation_symbols": [], "observation_diagnostics": {},
        "profiles": [], "selector_results": [],
    }
    stage = "ADAPTER_SETUP"
    attempt_telemetry = None
    research_observation = None
    event_recorder = None
    event_directory = getattr(args, "record_market_events", None)
    if getattr(args, "research_capabilities", False) or event_directory is not None:
        from research.research_files.research_readiness import CapabilityObservation
        limits = tuple(observation[k] for k in ("max_ticker_age_ms", "max_depth_age_ms", "max_flow_age_ms"))
        research_observation = CapabilityObservation(limits, allow_quote_admission=getattr(args, "research_capabilities", False))
    if event_directory is not None:
        report["research_recording"] = dict(status="NOT_STARTED", directory=str(Path(event_directory).resolve()))
    if getattr(args, "attempt_telemetry", False):
        report["attempt_telemetry"] = dict(status="NOT_STARTED", requested=True,
            sidecar=str(Path(str(args.output)+".attempts").resolve()),
            experimental_warmup_seconds=getattr(args, "experimental_warmup_seconds", None))
    if targets is not None:
        from research.research_files.targeted_research import initialize
        initialize(report, targets)
    if prescreen_only:
        report["metadata"]["execution_mode"] = "PRESCREEN_ONLY"
        counts["live_observation_candidate_count"] = 0
        report["configuration"]["market_history"]["status"] = "NOT_APPLICABLE_PRESCREEN_ONLY"
        report["configuration"]["duration_policy"] = "stop after cheap public prescreen; no warmup or sampling"
    try:
        if exchange is None:
            if getattr(args, "research_bootstrap", None) is not None or event_directory is not None:
                from research.research_files.research_bootstrap import ResearchMexc
                exchange = ResearchMexc({"newUpdates": True, "enableRateLimit": True},
                                        policy=getattr(args, "research_bootstrap", None) or "OBSERVE")
            else:
                exchange = ValidatedMexc({"newUpdates": True, "enableRateLimit": True})
        if getattr(args, "research_bootstrap", None) is not None:
            from research.research_files.research_bootstrap import ResearchMexc
            if not isinstance(exchange, ResearchMexc) or exchange.research_policy != args.research_bootstrap:
                raise ValueError("research-bootstrap requires the matching ResearchMexc adapter")
        require_validated_public_exchange(exchange)
        report["metadata"]["validated_mexc"]["source_verification"] = "VERIFIED_BY_ADAPTER_CONSTRUCTOR"
        stage = "PRESCREEN"
        if min_history_days is not None and not prescreen_only:
            report["configuration"]["market_history"] = market_history_configuration(utc_now_ms(), min_history_days)
        markets = await exchange.load_markets()
        counts["total_markets"] = len(markets)
        if targets is not None:
            report["targeted_research"]["raw_market_metadata"] = {s: markets[s] for s in targets if s in markets}
        api_symbols = await fetch_mexc_api_symbols(exchange)
        if targets is not None:
            report["targeted_research"]["api_symbols"] = sorted(api_symbols)
        tickers = await exchange.fetch_tickers()
        if targets is not None:
            from research.research_files.targeted_research import admit
            stage = "TARGET_ADMISSION"
            report["targeted_research"]["snapshot_at_ms"] = utc_now_ms()
            live = await admit(exchange, markets, api_symbols, tickers, args, report)
            if not live:
                report["metadata"]["status"] = "NO_CANDIDATES"
                return report
        else:
            if discovery_config is not None:
                from research.research_files.balanced_discovery import audit_universe
                original_markets = markets
                report["discovery"] = dict(policy=args.discovery_policy, universe_audit=[],
                    universe_count=len(original_markets), snapshot_at_ms=utc_now_ms(),
                    raw_market_metadata=original_markets, raw_tickers=tickers,
                    api_symbols=sorted(api_symbols), observation_windows=[], replacements=[])
                markets, audit = audit_universe(markets, api_symbols, tickers, args)
                if getattr(args, "listing_announcements", None) is not None:
                    from research.research_files import listing_announcements
                    markets, report["discovery"]["listing_announcements"] = listing_announcements.apply(
                        markets, audit, *listing_announcements.load(Path(args.listing_announcements).read_bytes()))
                report["discovery"]["universe_audit"] = audit
            eligible, gate_counts = filter_gate0(markets, api_symbols)
            counts.update(gate_counts)
            compatible = filter_budget_compatible(eligible, tickers, args.budget)
            counts["budget_compatible_markets"] = len(compatible)
            candidates = prescreen_market_making_candidates(
                compatible, tickers, args.min_quote_volume, args.min_spread_bps, args.max_spread_bps,
            )
            if discovery_config is not None:
                candidates = [dict(row, legacy_prescreen_rank=rank) for rank, row in enumerate(candidates, 1)]
                coordinates = {}
                from research.research_files import discovery_enrichment
                if discovery_enrichment.requested(args, args.discovery_policy):
                    stage = "DISCOVERY_ENRICHMENT"
                    snapshots = [tickers, *await discovery_enrichment.extra_snapshots(exchange, args)]
                    candidates, excluded = discovery_enrichment.enrich(
                        candidates, markets, snapshots, args, report["discovery"]["snapshot_at_ms"])
                    report["discovery"]["enrichment"] = dict(
                        snapshots=len(snapshots), snapshot_interval_seconds=args.snapshot_interval_seconds,
                        extra_snapshot_tickers=[{s: t[s] for s in sorted(t) if s in markets} for t in snapshots[1:]],
                        exclude_concept_plates=getattr(args, "exclude_concept_plates", None),
                        min_venue_listing_age_days=getattr(args, "min_venue_listing_age_days", None),
                        excluded=[dict(symbol=r["symbol"], reason=r["enrichment_exclusion"],
                                       discovery_features=r["discovery_features"],
                                       snapshot_stability=r.get("snapshot_stability")) for r in excluded],
                        semantics="DESCRIPTIVE_OR_VETO_ONLY_NOT_EDGE")
                    coordinates = {r["symbol"]: dict(spread_bps=r["allocation_spread_bps"],
                                                     quote_volume=r["allocation_quote_volume"]) for r in candidates}
                    stage = "PRESCREEN"
                allocation = allocate([dict(r, market_id=markets[r["symbol"]]["id"], **coordinates.get(r["symbol"], {}))
                                       for r in candidates], args.live_candidate_count, discovery_config)
                report["discovery"]["allocation"] = allocation
                ordered = {r["symbol"]: r for r in candidates}
                candidates = [ordered[r["symbol"]] for r in allocation["candidates"]]
                counts["total_markets"] = len(original_markets)
                for name in gate_counts:
                    if name != "total_markets":
                        counts[name] = sum(row["gate_counts"].get(name, 0) for row in audit)
                counts["budget_compatible_markets"] = sum(row["budget_compatible"] for row in audit)
            live = ([row["symbol"] for row in candidates[:args.prescreen_count][:args.live_candidate_count]]
                    if min_history_days is None and not prescreen_only and discovery_config is None else [])
            counts["prescreen_candidate_count"] = len(candidates)
            report["live_observation_symbols"] = live
            report["prescreen_candidates"] = [
                dict(row, prescreen_rank=rank, selected_for_live_observation=row["symbol"] in live,
                     within_prescreen_count=rank <= args.prescreen_count,
                     status="SELECTED_FOR_OBSERVATION" if row["symbol"] in live else "PRESCREENED_NOT_OBSERVED",
                     exclusion_reason=None if row["symbol"] in live else (
                         "prescreen_count cutoff" if rank > args.prescreen_count else "live_candidate_count cutoff"))
                for rank, row in enumerate(candidates, 1)
            ]
            if prescreen_only:
                for row in report["prescreen_candidates"]:
                    row.update(within_prescreen_count=None,
                               exclusion_reason="PRESCREEN_ONLY: Discovery Manager selects live membership")
                report["configuration"]["live_count_availability"] = "not applicable; no raw top-N live selection"
                report["metadata"]["status"] = "PRESCREEN_COMPLETE"
                return report
            if min_history_days is not None:
                stage = "MARKET_HISTORY"
                history = report["configuration"]["market_history"]
                for row in report["prescreen_candidates"]:
                    row.update(history_evidence_fields(history), request_attempted=False, request_succeeded=None,
                               history_gate_status="PRESCREEN_COUNT_CUTOFF" if not row["within_prescreen_count"]
                               else "HISTORY_NOT_CHECKED")
                for row in report["prescreen_candidates"] if discovery_config is None else []:
                    if not row["within_prescreen_count"]:
                        continue
                    if len(live) == args.live_candidate_count:
                        row.update(history_gate_status="HISTORY_NOT_CHECKED_TARGET_REACHED",
                                   exclusion_reason="live_candidate_count target reached")
                        counts["history_not_checked_after_target_count"] += 1
                        continue
                    counts["history_candidates_checked"] += 1
                    row.update(await fetch_market_history_evidence(exchange, row["symbol"], history))
                    if row["history_gate_status"] == "PASS_HISTORY_PROVEN":
                        live.append(row["symbol"])
                        row.update(selected_for_live_observation=True, status="SELECTED_FOR_OBSERVATION",
                                   exclusion_reason=None)
                        counts["history_pass_count"] += 1
                    else:
                        row.update(status="MARKET_HISTORY_EXCLUDED",
                                   exclusion_reason=f"AGE_UNAVAILABLE: {row['failure_reason']}")
                        counts["history_unavailable_count"] += 1
            counts["live_observation_candidate_count"] = len(live)
            report["configuration"]["live_count_availability"] = (
                "requested count available" if len(live) == args.live_candidate_count
                else (f"only {len(live)} history-proven candidates available for requested {args.live_candidate_count}"
                      if min_history_days is not None else
                      f"only {len(live)} prescreen candidates available for requested {args.live_candidate_count}")
            )
            if not live and (discovery_config is None or not candidates):
                report["metadata"]["status"] = "NO_CANDIDATES"
                return report
        stage = "OBSERVATION"
        diagnostics = report["observation_diagnostics"]
        if event_directory is not None:
            try:
                from research.research_files.research_recording import ResearchRecording
                event_recorder = ResearchRecording(event_directory, live, exchange.book_supervisor,
                                                   max_bytes=getattr(args, "record_max_mib", 64)*1024*1024)
                await event_recorder.start()
            except Exception as error:
                report["research_recording"].update(status="UNAVAILABLE", error=f"SETUP: {type(error).__name__}: {error}")
                if event_recorder is not None:
                    try:
                        await event_recorder.close()
                    except Exception:
                        pass  # Setup/cleanup evidence remains UNAVAILABLE; native acquisition proceeds.
                event_recorder = None
        if getattr(args, "attempt_telemetry", False):
            try:
                from market_data.market_files.attempt_telemetry import AttemptTelemetry
                attempt_telemetry = AttemptTelemetry(report["attempt_telemetry"]["sidecar"])
            except Exception as error:
                report["attempt_telemetry"].update(status="UNAVAILABLE", error=f"SETUP: {type(error).__name__}")
        # on_market_state (orchestrator activity measurement) observes samples only; it never changes them.
        if targets is not None:
            evidence = report["targeted_research"]
            evidence["observation_windows"].append(dict(index=1, symbols=list(live),
                requested_duration_seconds=args.duration_seconds, sample_attempts_per_symbol=attempts,
                status="OBSERVING", simultaneous=True))
            profiles = await observe_pair_profiles(exchange, live, diagnostics=diagnostics,
                on_market_state=on_market_state, sample_evidence=evidence["sample_evidence"],
                **({} if research_observation is None else {"research_observation": research_observation}),
                **({} if event_recorder is None else {"recorder": event_recorder}),
                **({} if attempt_telemetry is None else {"attempt_telemetry": attempt_telemetry}), **observation)
        elif discovery_config is None:
            profiles = await observe_pair_profiles(exchange, live, diagnostics=diagnostics, on_market_state=on_market_state,
                                                   **observation)
        else:
            acquisition = dict(exchange=exchange, candidates=candidates, args=args,
                config=discovery_config, report=report, observation=observation, observer=observe_pair_profiles,
                history_fetch=fetch_market_history_evidence, history_fields=history_evidence_fields,
                on_market_state=on_market_state, on_observation_window=on_observation_window)
            if args.discovery_policy == PROBED:
                from research.research_files.probed_discovery import probe_and_observe
                profiles = await probe_and_observe(probe=load_probe_config(args),
                                                   required_post_fill_samples=config.min_markout_samples_per_side,
                                                   **acquisition)
            else:
                from research.research_files.balanced_discovery import observe_windows
                profiles = await observe_windows(**acquisition)
            live = report["live_observation_symbols"]
            diagnostics = report["observation_diagnostics"]
            counts["live_observation_candidate_count"] = len(live)
            report["configuration"]["live_count_availability"] = (
                f"final frozen window: {len(live)} of {args.live_candidate_count}; "
                f"{report['discovery']['candidate_observations']} total candidate observations")
            if not live:
                report["metadata"]["status"] = "NO_CANDIDATES"
                return report
        if targets is not None:
            returned = [profile.symbol for profile in profiles]
            if len(returned) != len(set(returned)) or not set(returned) <= set(live):
                raise ValueError("targeted observer returned duplicate or unrequested profiles")
        report["profiles"] = [asdict(profile) for profile in profiles]
        consistency = report["configuration"]["profile_required_depth_consistency"]
        consistency["per_symbol"] = {
            profile.symbol: {
                "observed_required_depth": profile.required_depth,
                "matches": math.isclose(profile.required_depth, report["configuration"]["derived_required_depth"],
                                        rel_tol=consistency["relative_tolerance"], abs_tol=0.0),
            }
            for profile in profiles
        }
        consistency["all_consistent"] = (
            all(row["matches"] for row in consistency["per_symbol"].values())
            if consistency["per_symbol"] else None
        )
        counts["profiles_produced"] = len(profiles)
        for symbol in live:
            row = diagnostics.setdefault(symbol, {})
            row["profile_returned"] = any(profile.symbol == symbol for profile in profiles)
            if not row["profile_returned"] and not row.get("profile_construction_failure_reason"):
                row.update(status="PROFILE_BUILD_FAILED", profile_construction_status="UNAVAILABLE",
                           profile_construction_failure_reason="observer returned no profile for symbol")
        stage = "SELECTOR"
        results = select_pairs(profiles, config)
        report["selector_results"] = [asdict(result) for result in results]
        counts["selector_eligible_count"] = sum(result.eligible for result in results)
        counts["selector_rankable_count"] = sum(result.rankable for result in results)
        for result in results:
            diagnostics[result.symbol]["status"] = (
                "SELECTOR_REJECTED" if not result.eligible else
                "SELECTOR_UNRANKABLE" if not result.rankable else "RANKED"
            )
        report["metadata"]["status"] = "COMPLETE" if len(profiles) == len(live) else "PARTIAL"
        if discovery_config is not None:
            final = report["discovery"]["observation_windows"][-1]
            if any(final["failures"].values()):
                report["metadata"]["status"] = "PARTIAL"
    except Exception as error:
        report["metadata"].update(status=f"{stage}_FAILED")
        report["metadata"]["errors"].append(f"{stage}: {type(error).__name__}: {error}")
        for symbol in report["live_observation_symbols"]:
            row = report["observation_diagnostics"].setdefault(symbol, {})
            if stage == "OBSERVATION":
                row["profile_returned"] = False
                if row.get("status") in (None, "PROFILE_BUILT", "NOT_STARTED", "OBSERVING"):
                    row.update(status="OBSERVATION_FAILED",
                               profile_construction_failure_reason=f"observer aborted without returning profiles: {error}")
            elif stage == "SELECTOR":
                row.update(status="SELECTOR_FAILED", selector_failure_reason=str(error))
    finally:
        if attempt_telemetry is not None:
            from market_data.market_files.attempt_telemetry import safe as telemetry_call
            # Join/flush in a thread after sampling; never block the sampling event loop on disk.
            try:
                summary = await asyncio.to_thread(telemetry_call, attempt_telemetry, "close",
                                                 completed=report["metadata"]["status"] == "COMPLETE")
            except Exception:
                summary = None  # Diagnostic executor/finalizer faults must not prevent native cleanup.
            if (type(summary) is not dict or summary.get("status") not in ("COMPLETE", "UNAVAILABLE")
                    or type(summary.get("errors")) is not dict):
                summary = dict(status="UNAVAILABLE", errors={"FINALIZATION_FAILED": True})
            report["attempt_telemetry"].update(summary)
        elif "attempt_telemetry" in report and report["attempt_telemetry"]["status"] == "NOT_STARTED":
            report["attempt_telemetry"].update(status="UNAVAILABLE", error="OBSERVATION_NOT_STARTED")
        if exchange is not None:
            try:
                await exchange.close()
            except Exception as error:
                report["metadata"]["errors"].append(f"CLEANUP: {type(error).__name__}: {error}")
                report["metadata"]["status"] = "CLEANUP_FAILED"
        report["metadata"].update(utc_end=utc_now(), elapsed_wall_seconds=monotonic() - clock_start)
        if research_observation is not None:
            from research.research_files.research_readiness import safe_summary
            report["research_capabilities"] = safe_summary(research_observation)
        if event_recorder is not None:
            try:
                bootstrap = exchange.bootstrap_report() if hasattr(exchange, "bootstrap_report") else dict(status="UNAVAILABLE")
                summary = await event_recorder.finish(report["research_capabilities"], bootstrap,
                                                      report["targeted_research"]["sample_evidence"])
                if type(summary) is not dict or summary.get("status") not in ("COMPLETE", "UNAVAILABLE"):
                    raise ValueError("malformed recording finalizer result")
                report["research_recording"].update(summary)
            except Exception as error:
                report["research_recording"].update(status="UNAVAILABLE", error=f"FINALIZE: {type(error).__name__}: {error}")
            finally:
                try:
                    await event_recorder.close()
                except Exception as error:
                    report["research_recording"].update(status="UNAVAILABLE", error=f"CLOSE: {type(error).__name__}")
        elif "research_recording" in report and report["research_recording"]["status"] == "NOT_STARTED":
            report["research_recording"].update(status="UNAVAILABLE", error="OBSERVATION_NOT_STARTED")
        if getattr(args, "research_bootstrap", None) is not None and hasattr(exchange, "bootstrap_report"):
            report["research_bootstrap"] = exchange.bootstrap_report()
        if targets is not None:
            from research.research_files.targeted_research import finalize
            finalize(report)
        if "attempt_telemetry" in report and report["metadata"]["status"] != "COMPLETE":
            report["attempt_telemetry"]["status"] = "UNAVAILABLE"
            report["attempt_telemetry"].setdefault("errors", {})["NATIVE_SESSION_INCOMPLETE"] = report["metadata"]["status"]
    return report


def print_summary(report):
    configure_console_output()
    if "attempt_telemetry" in report:
        telemetry = report["attempt_telemetry"]
        print("ATTEMPT_TELEMETRY:", telemetry["status"], telemetry.get("errors", telemetry.get("error", {})))
        print("Temporal evidence:", telemetry["sidecar"])
    if "targeted_research" in report:
        targeted = report["targeted_research"]
        print("TARGETED_RESEARCH: operator experimental selection; no economic ranking used for admission or replacements")
        print("Requested:", ", ".join(targeted["requested_symbols"]))
        for row in targeted["admission"]:
            print(f"  admission {row['symbol']}: {row['status']} {row['reason'] or ''}")
        for row in targeted["outcomes"]:
            print(f"  outcome {row['symbol']}: {row['status']} {row['reason']} coverage={row['coverage_ratio']}")
    print(SCORE_MEANING)
    print("Scores do not measure " + ", ".join(SCORE_EXCLUSIONS) + ".")
    history = report.get("configuration", {}).get("market_history", {})
    enabled = history.get("status") == "ENABLED"
    if enabled:
        print(f"Market history lower-bound proof: {history['min_market_history_days']} days; "
              f"reference={history['reference_time_utc']} cutoff={history['cutoff_time_utc']}")
        print(history["source_semantics"])
        print("Prescreen (full list): RANK | SYMBOL | SPREAD BPS | QUOTE VOLUME | HISTORY STATUS | HISTORY EVIDENCE | LIVE | STATUS / REASON")
    else:
        print("Prescreen (full list): SYMBOL | SPREAD BPS | QUOTE VOLUME | LIVE | STATUS / REASON")
    for row in report["prescreen_candidates"]:
        history_text = (f"{row['history_gate_status']} "
                        f"{row['proof_candle_open_utc'] or row['failure_reason'] or 'not checked'} "
                        if enabled else "")
        print(f"{row['prescreen_rank']:>3} {row['symbol']:<18} {row['spread_bps']:>10.3f} "
              f"{row['quote_volume']:>14.2f} {history_text}{str(row['selected_for_live_observation']):<5} "
              f"{row['status']} {row['exclusion_reason'] or ''}")
    print("Observed:", ", ".join(report["live_observation_symbols"]) or "none")
    print("Profiled:", ", ".join(row["symbol"] for row in report["profiles"]) or "none")
    print("RANK | SYMBOL | ELIGIBLE | RANKABLE | RELATIVE SCORE | STATUS")
    for row in report["selector_results"]:
        status = report["observation_diagnostics"][row["symbol"]]["status"]
        print(f"{row['rank']} | {row['symbol']} | {row['eligible']} | {row['rankable']} | {row['score']} | {status}")
        print("  absolute features:", json.dumps(row["ranking_features"], allow_nan=False))
        for name, gate in row["gate_results"].items():
            if gate["status"] != "PASS":
                print(f"  gate {name}: {gate['status']} observed={gate['observed']} threshold={gate['threshold']}")
        if row["missing_ranking_features"]:
            print("  missing:", ", ".join(row["missing_ranking_features"]))
    for symbol, row in report["observation_diagnostics"].items():
        print(f"  {symbol}: {row.get('status')} samples={row.get('recorded_samples', 'unavailable')} "
              f"attempts={row.get('sample_attempts', 'unavailable')} "
              f"not-ready={row.get('skipped_not_ready', 'unavailable')} not-fresh={row.get('skipped_not_fresh', 'unavailable')}")
        for key in ("warmup_failure_reason", "runtime_stream_failure_reason", "profile_construction_failure_reason"):
            if row.get(key):
                print(f"    {key}: {row[key]}")
    print("Counts:", json.dumps(report["pipeline_counts"]))
    for error in report["metadata"]["errors"]:
        print("ERROR:", error)
    print("Status:", report["metadata"]["status"])


def strict_report(report):
    """Export nonfinite observations as unavailable, after selector evaluation."""
    unavailable = []

    def export(value, path):
        if isinstance(value, float) and not math.isfinite(value):
            unavailable.append(path)
            return None
        if isinstance(value, dict):
            return {key: export(item, f"{path}.{key}") for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [export(item, f"{path}[{index}]") for index, item in enumerate(value)]
        return value

    result = export(report, "report")
    result["metadata"]["nonfinite_observations_exported_as_unavailable"] = unavailable
    return result


def main(argv=None):
    configure_console_output()
    cli_args = list(sys.argv[1:] if argv is None else argv)
    argument_parser = parser()
    args = argument_parser.parse_args(cli_args)
    try:
        validate_arguments(args)
        config, evidence = load_selector_config(args.selector_config)
    except (OSError, ValueError, TypeError, OverflowError) as error:
        argument_parser.error(str(error))
    report = strict_report(asyncio.run(run_selection(args, config, evidence, cli_args)))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if getattr(args, "attempt_telemetry", False) or getattr(args, "record_market_events", None) is not None:
        with args.output.open("x", encoding="utf-8", newline="\n") as destination:
            destination.write(json.dumps(report, indent=2, allow_nan=False)+"\n")
    else:
        args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print_summary(report)
    print("JSON:", args.output.resolve())
    if "attempt_telemetry" in report and report["attempt_telemetry"]["status"] != "COMPLETE":
        return 2  # Native outcomes remain in the JSON; this experiment's diagnostics are unqualified.
    if any(report.get(name, {}).get("status", "COMPLETE") != "COMPLETE"
           for name in ("research_recording", "research_capabilities", "research_bootstrap")):
        return 2
    return 0 if report["metadata"]["status"] in ("COMPLETE", "PARTIAL", "PRESCREEN_COMPLETE") else 1


if __name__ == "__main__":
    raise SystemExit(main())
