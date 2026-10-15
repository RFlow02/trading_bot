"""ER05-SIM-02: analysis of the closed-loop replays with the corrected venue stream (ADDENDUM-01),
side by side with the original E3B-4 PRIMARY runs. Reuses E3B-4 economics, EXE-01 decomposition
and RCA-01 fill-level tests; nothing is recomputed differently for the two streams.

    python -B -s -m research.ER05_SIM02_BOOK_ALIGNMENT.analyze_closed --evidence E --corrected C --dataset D --output OUT
"""
import argparse
import json
from pathlib import Path

from research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.economics import analyse_run as e3b4_analyse
from research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.runner import save
from research.ER05_EXE01_EXECUTION_EDGE_DIAGNOSIS.diagnose import analyse_run as exe_analyse, summarise
from research.ER05_RCA01_COMMON_CAUSE.rca import analyse as rca_analyse, reconstruct
from research.ER05_SIM02_BOOK_ALIGNMENT.align import is_consecutive_x0, load_inputs

MARKETS = ('APR', 'PAID', 'SMART', 'ETH')


def profile(run_dir, catalog_dir, dataset, parent):
    run_dir = Path(run_dir)
    e3b4, fill_rows, _ = e3b4_analyse(run_dir, catalog_dir, parent, dataset)
    exe = summarise(exe_analyse(run_dir, catalog_dir, dataset, parent))
    rca = rca_analyse(reconstruct(run_dir, catalog_dir, dataset, parent))
    x0_fills = sum(1 for r in fill_rows if is_consecutive_x0(r['trade_id']))
    eco, ex, inv = e3b4['economics'], e3b4['execution'], e3b4['inventory']
    return dict(
        status=e3b4['status'], fills=ex['fills'], fills_by_side=ex['fills_by_side'], fills_from_consecutive_x0=x0_fills,
        turnover=eco['turnover_quote'], total_pnl=eco['total_pnl'], realized=eco['realized_pnl'], unrealized=eco['unrealized_pnl'],
        max_drawdown=eco['max_drawdown'], residual_exposure=eco['residual_exposure_at_mid'], liquidation_pnl=eco['liquidation_pnl'],
        maker_arrivals=ex['maker_arrivals'], active_share=ex['active_order_time_share'],
        max_inventory_ratio=inv['max_inventory_ratio'], fifo_round_trips=inv['fifo_round_trips'],
        through_share=exe['through_share'], decomposition_bps=exe['breakeven']['per_turnover_bps'], gap_bps=exe['breakeven']['gap_bps'],
        markout_5s=exe['totals']['markout_5s'], B_bps=exe['totals']['B_bps'], invariants=exe['invariants'],
        rca_fresh_fills=dict(n=rca['H2']['fresh_fills'], resting_deterioration=rca['H2']['resting_deterioration'], markout_5s=rca['H2']['markout_5s']),
        rca_best_conditions=dict(n=rca['H6']['best_conditions_fills'], markout_5s=rca['H6']['markout_5s']),
        rca_invariants=rca['invariants'])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('--evidence', '--corrected', '--dataset', '--output'):
        parser.add_argument(name, required=True)
    parser.add_argument('--markets', nargs='+', default=list(MARKETS))
    args = parser.parse_args(argv)
    raw, protocol, exe_protocol, parent = load_inputs(args.evidence)
    catalog = Path(args.evidence) / 'catalog'
    out = {}
    for m in args.markets:
        original = profile(Path(args.evidence) / 'runs_seed0' / 'PRIMARY' / m, catalog, args.dataset, parent)
        corrected = profile(Path(args.corrected) / m, catalog, args.dataset, parent)
        out[m] = dict(original=original, corrected=corrected)
        print(json.dumps(dict(market=m, original=dict(fills=original['fills'], pnl=original['total_pnl']),
                              corrected=dict(fills=corrected['fills'], pnl=corrected['total_pnl'], x0_fills=corrected['fills_from_consecutive_x0']))), flush=True)
    target = Path(args.output)
    target.mkdir(parents=True, exist_ok=True)
    save(target / 'CLOSED_LOOP.json', dict(venue_stream='EXCLUDE_CONSECUTIVE_X0', markets=out))


if __name__ == '__main__':
    main()
