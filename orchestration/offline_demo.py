"""Demonstrable offline workflow (no network): real Pair Selector, real native owners in a persistent domain.

Campaign A (one domain, three iterations):
  1. AAA (selector rank 1, not in the registry) refused -> ETH (rank 2) -> plan -> Paper Fixture child ->
     DRAINED/CLEAN halt -> independent verification -> reconciliation -> cooldown;
  2. new decision: ETH again (strict succession: Recovery verifies the predecessor natively), BBB refused for
     market inactivity against the frozen freshness limits;
  3. new decision: every market quiet -> NO_SESSION.
Campaign B (another domain): ETH fills scenario -> residual inventory -> HALT_NOT_CLEAN -> BLOCKED_INVENTORY;
  a second campaign on that domain stops at boot without launching.

python -E -s -B -m orchestration.offline_demo --output DIR   (DIR outside the repository, not existing)
"""
import argparse
import json
from pathlib import Path
import sys
import time

from common.instrument import ETH_USDT, Instrument
from market_data.market_files.market_state import MarketState
from orchestration.activity import ActivityLimits
from orchestration.contracts import ref, strict_loads
from orchestration.controller import CONFIG_SCHEMA, Orchestrator
from orchestration.domain import create_domain
from orchestration.evaluation import FixtureResearchSource, selector_config
from orchestration.instrument_registry import CAPABILITIES
from orchestration.planner import instrument_market
from orchestration.portfolio import inspect
from research.run_mexc_supervised_paper import risk_config

REPO = Path(__file__).resolve().parents[1]
REFERENCE = REPO / "docs" / "LIVE_PAPER_MULTI_EPOCH_PLAN_1H.json"
SELECTOR = REPO / "research" / "pair_selector_EXPLORATORY_UNVALIDATED_v1.json"
AAA = Instrument("AAA/USDT", "AAAUSDT", "AAA", "USDT")
BBB = Instrument("BBB/USDT", "BBBUSDT", "BBB", "USDT")
# The offline fixture's own venue row (recovery_benchmarks._venue_market) with its identity fields.
FIXTURE_MARKET = dict(symbol="ETH/USDT", active=True, spot=True, precision=dict(price=.01, amount=.1),
                      limits=dict(amount=dict(min=.1), cost=dict(min=1., max=4000000)),
                      info=dict(tradeSideType=1, isSpotTradingAllowed=True, orderTypes=["LIMIT"],
                                filters=[dict(filterType="PERCENT_PRICE_BY_SIDE", bidMultiplierUp="0.005",
                                              askMultiplierDown="0.005")]),
                      id="ETHUSDT", base="ETH", quote="USDT", type="spot")


def _states(symbol, trade_age, n=40):
    return [MarketState(symbol, 10_000 + t * 1000, *(10_000 + t * 1000 - 100,) * 4, 10_000 + t * 1000 - trade_age,
                        10_000 + t * 1000 - trade_age, 99.0, 101.0, 1.0, 1.0, 10.0, 10.0, 0.0, 0.0) for t in range(n)]


def _spec(instrument, spread, depth, active=True, median=1.0):
    post = {side: {1.0: dict(count=8, median_markout_bps=median, negative_ratio=0.4)} for side in ("BID", "ASK")}
    return dict(symbol=instrument.symbol, samples=30, spread_bps=spread, depth=depth, post_fill_move=post,
                activity_states=_states(instrument.symbol, 300 if active else 6000))


def _entry(instrument, *qualified):
    caps = {name: dict(state="NOT_QUALIFIED", reason="not proven") for name in CAPABILITIES}
    for name in qualified:
        caps[name] = dict(state="QUALIFIED", scope="OFFLINE_FIXTURE", evidence=["offline demo"],
                          source_manifest_sha256=None)
    return dict(instrument=instrument.payload(), status="DEMO", capabilities=caps, plan_profile="DEMO",
                valid_until_utc=None, revoked=None,
                activity_policy=dict(min_samples=20, min_quotable_fraction=0.8, basis="offline demo"))


def campaign(base, name, domain, windows, scenario, cycles):
    registry = base / f"{name}-registry.json"
    registry.write_text(json.dumps(dict(schema="STARK_INSTRUMENT_REGISTRY_V1", registry_id="offline-demo",
        code_sources=["common/instrument.py"], entries=[_entry(ETH_USDT, "PAPER_FIXTURE"), _entry(BBB, "PAPER_FIXTURE")])))
    config = dict(schema=CONFIG_SCHEMA, campaign_id=name, mode="PAPER_FIXTURE", domain_root=str(domain),
                  registry=ref(registry), reference_plan=ref(REFERENCE),
                  economic=dict(evaluator="FROZEN_BASELINE_NO_EDGE_CLAIM", policy="CONTROLLED_RESEARCH_ONLY"),
                  activity=dict(min_samples=20, min_quotable_fraction=0.8),
                  limits=dict(max_iterations=len(windows), max_launches=5, max_consecutive_no_session=5, cooldown_ms=0,
                              selection_ttl_ms=600_000, max_authorization_wait_ms=1, authorization_poll_ms=1,
                              child_timeout_s=1800, min_free_disk_bytes=1 << 30),
                  session=dict(cycles=cycles, scenario=scenario, segment_frames=max(40, cycles // 3)),
                  qualification_trial=None)
    limits = ActivityLimits.from_plan(strict_loads(REFERENCE.read_bytes()))
    metadata = {i.symbol: instrument_market(i, FIXTURE_MARKET) for i in (ETH_USDT, AAA, BBB)}
    research = FixtureResearchSource(windows, selector_config=selector_config(json.loads(SELECTOR.read_text())),
                                     metadata=metadata, limits=limits)
    started = time.perf_counter()
    summary = Orchestrator(config, research=research).run()
    summary["wall_s"] = time.perf_counter() - started
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    parser.add_argument("--cycles", type=int, default=120)
    args = parser.parse_args(argv)
    base = Path(args.output).resolve()
    if base == REPO or REPO in base.parents or base.exists():
        raise SystemExit("output must be new and outside the repository")
    base.mkdir(parents=True)
    a = create_domain(base / "domain-A", "offline-demo-A")
    windows = [dict(symbols=[_spec(AAA, 12.0, 900.0, median=2.0), _spec(ETH_USDT, 3.0, 5000.0)]),
               dict(symbols=[_spec(ETH_USDT, 3.0, 5000.0), _spec(BBB, 9.0, 900.0, active=False)]),
               dict(symbols=[_spec(ETH_USDT, 3.0, 5000.0, active=False), _spec(BBB, 9.0, 900.0, active=False)])]
    report = dict(campaign_A=campaign(base, "A", a, windows, "flat", args.cycles))
    b = create_domain(base / "domain-B", "offline-demo-B")
    one = [dict(symbols=[_spec(ETH_USDT, 3.0, 5000.0)])]
    report["campaign_B"] = campaign(base, "B1", b, one, "fills", args.cycles)
    report["campaign_B_restart"] = campaign(base, "B2", b, one, "flat", args.cycles)
    config = risk_config(strict_loads(REFERENCE.read_bytes())["risk_config"])
    report["portfolio_A"] = inspect(a / "recovery", config)
    report["portfolio_B"] = inspect(b / "recovery", config)
    (base / "DEMO_REPORT.json").write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    brief = dict(A=[(i["outcome"], i["selected"], (i.get("report") or {}).get("technical_verdict")) for i in
                    report["campaign_A"]["iterations"]] + [report["campaign_A"]["stop"]],
                 B=[(i["outcome"], (i.get("report") or {}).get("technical_verdict")) for i in report["campaign_B"]["iterations"]]
                 + [report["campaign_B"]["stop"], report["campaign_B_restart"]["stop"]],
                 portfolio=[report["portfolio_A"]["status"], report["portfolio_B"]["status"]])
    print(json.dumps(brief))
    return 0


if __name__ == "__main__":
    sys.exit(main())
