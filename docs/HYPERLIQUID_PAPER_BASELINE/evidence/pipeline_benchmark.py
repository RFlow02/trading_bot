"""End-to-end Hyperliquid Paper pipeline run on a seeded synthetic feed (offline): latency and invariants.

python -B -s docs/HYPERLIQUID_PAPER_BASELINE/evidence/pipeline_benchmark.py OUTPUT.json [--cycles 2000] [--seed 7]

Each cycle: one official-format L2 snapshot (random-walk mid, 0.2-0.5% spread), 0-3 public trades, then one
decision (Quote Engine + Risk + OMS + Paper routing) and feedback (event ledger, Accounting, token fee ledger, journal).
Every 97th snapshot is crossed on purpose (invalid -> no decision until the next valid snapshot).
Reports per-cycle wall time, fills, ledger admissions, Risk actions and verifies the journal hash chain.
This measures the software path on this machine, not a venue or a strategy.
"""
from dataclasses import replace
from decimal import Decimal
import json
from pathlib import Path
import random
import statistics
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from accounting.accounting_files.accounting_models import AccountingState  # noqa: E402
from integration.integration_files.hyperliquid_paper import (  # noqa: E402
    HyperliquidPaperConfig, HyperliquidPaperJournal, HyperliquidPaperSession,
)
from integration.integration_files.risk_session_state import start_risk_session  # noqa: E402
from market_data.market_files.hyperliquid_spot import HyperliquidSpotInstrument  # noqa: E402
from oms.oms_files.hyperliquid_order_terms import canonical_price  # noqa: E402
from paper_execution.paper_files.oms_paper_adapter import PaperLatencyConfig  # noqa: E402
from quote_engine.quote_files.inventory import InventoryConfig  # noqa: E402
from quote_engine.quote_files.quote_engine import QuoteConfig  # noqa: E402
from risk.risk_files.risk_models import ControlInputs, LatchPhase, RiskLatch  # noqa: E402
from risk.risk_tests.helpers import config as risk_fixture  # noqa: E402

D = Decimal
HYPE = HyperliquidSpotInstrument('mainnet', '@107', 107, 'HYPE', 'USDC', '0x0d01dc56dcaaca66ad901c959b4011ec',
                                 '0x6d1e7cde53ba9467b783cb7c530ce054', 2)
OFFSET = 3900


def px(value, side):
    return str(canonical_price(D(repr(value)), side, 2))


def snapshot(t, mid, spread, crossed=False):
    bid, ask = mid*(1 - spread/2), mid*(1 + spread/2)
    if crossed:
        bid, ask = ask*1.001, bid
    return dict(coin='@107', time=t, levels=[[dict(px=px(bid*(1 - k*.001), 'BID'), sz='25', n=1) for k in range(5)],
                                             [dict(px=px(ask*(1 + k*.001), 'ASK'), sz='25', n=1) for k in range(5)]])


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--cycles', type=int, default=2000)
    parser.add_argument('--seed', type=int, default=7)
    args = parser.parse_args()
    rng = random.Random(args.seed)
    cfg = risk_fixture()
    risk = replace(cfg, max_inventory=replace(cfg.max_inventory, max_base_notional=D('600'), hard_max_base_ratio=D('.9')),
                   min_inventory=replace(cfg.min_inventory, limit=D('0')),
                   max_order_notional=replace(cfg.max_order_notional, limit=D('150')),
                   capital_limit=replace(cfg.capital_limit, limit=D('2000')))
    with tempfile.TemporaryDirectory() as folder:
        config = HyperliquidPaperConfig(HYPE, 'bench', QuoteConfig(2, 1., 1., 1., 1., 100., 100., 1., 1., 0.),
                                        InventoryConfig(.5, .2, 0., .95), PaperLatencyConfig(40, 70, 30, 60))
        accounting = AccountingState('@107', D('5'), D('600'), D('78'), D(0), D(0))
        session = HyperliquidPaperSession(config, accounting, None, Path(folder)/'journal.jsonl', start_exchange_ms=900)
        mid, t, tid = 78., 1000, 0
        for k in range(6):
            session.on_l2(snapshot(950 + 10*k, mid*(1 + .0005*(-1)**k), .003), 950 + 10*k + OFFSET)
        session.risk_session = start_risk_session(accounting, session.market_state(1000 + OFFSET), risk,
                                                  RiskLatch(LatchPhase.NORMAL, None, (), None))
        timings, actions, skipped = [], {}, 0
        for cycle in range(args.cycles):
            t += 200
            mid *= 1 + rng.gauss(0, .0015)
            session.on_l2(snapshot(t, mid, rng.uniform(.002, .005), crossed=cycle % 97 == 96), t + OFFSET)
            for _ in range(rng.randint(0, 3)):
                tid += 1
                side = rng.choice('AB')
                price = mid*(1 + (.004 if side == 'B' else -.004)*rng.random())
                session.on_trade(dict(coin='@107', side=side, px=px(price, 'BID'), sz=f'{rng.uniform(.5, 5):.2f}',
                                      time=t + rng.randint(1, 30), tid=tid, hash='0x' + '0'*64, users=['0x1', '0x2']),
                                 t + 35 + OFFSET)
            started = time.perf_counter()
            # Decide 40 ms after the snapshot: inside the reference Risk freshness limit (100 ms). Hyperliquid
            # publishes l2Book at most every 0.5 s, so a live profile needs its own freshness limits (open decision).
            decision, _ = session.step(decision_ms=t + 40 + OFFSET, feedback_ms=t + 41 + OFFSET,
                                       target_exchange_ms=t + 190, risk_control=ControlInputs(False))
            timings.append(time.perf_counter() - started)
            if decision is None:
                skipped += 1
            else:
                action = decision.risk_result.risk_decision.action.name
                actions[action] = actions.get(action, 0) + 1
        rows = HyperliquidPaperJournal.verify(Path(folder)/'journal.jsonl')
        result = dict(cycles=args.cycles, seed=args.seed, decisions_skipped_invalid_book=skipped, risk_actions=actions,
                      step_ms=dict(median=1000*statistics.median(timings), p95=1000*sorted(timings)[int(.95*len(timings))],
                                   max=1000*max(timings)),
                      fills=len(session.fill_ledger.fills), ledger=session.ledger.counts,
                      wire_actions_verified=len(session.wire_actions), journal_records=len(rows), journal_chain='VERIFIED',
                      accounting=dict(base=str(session.accounting.base_quantity), quote=str(session.accounting.quote_quantity),
                                      fees_quote=str(session.accounting.fees_paid_quote)),
                      fee_ledger=session.fill_ledger.summary(), paper_failed=session.paper.failed)
    args.output.write_text(json.dumps(result, indent=1) + '\n', encoding='utf-8')
    print(json.dumps(result, indent=1))


if __name__ == '__main__':
    main()
