"""Search M3 (docs/GRID_V2_ECONOMICS/PREREGISTRATION.md): M2 with an equity stop on each pair - when a pair's equity
falls L% below its day open, sell its base at the next bar open (taker) and either stay in USDC for the rest of the
day (CASH) or move what is left to the next ranked pair (SWITCH, once per slot a day). TRAIN chooses, fresh decides.

train: python -E -s -B -m research.research_files.grid_v2_search_m3 train --train DATASET_20261019 --output OUT.json
fresh: python -E -s -B -m research.research_files.grid_v2_search_m3 fresh --search OUT.json --fresh SPOT \
           --train-universe DATASET_20261019/universe.json --output OUT2.json
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
from statistics import mean

from research.research_files.grid_strategy_lab import CAPITAL, load_bars
from research.research_files.grid_v2_experiment import DAY_MS, MIN_NOTIONAL_24H, MINUTES
from research.research_files.grid_v2_lab import TAKER_FEE, market_cache, run_g2, trailing_notional, warmup_bars
from research.research_files.grid_v2_search_m1 import CONFIGS, LIVE, LIVE_TOP, THROUGHS, TOPS, TRAILING_DAYS, stats
from research.research_files.grid_v2_search_m2 import FRACTIONS, MAX_LOSS_PCT, confirmed, eligible, worst_window
from research.research_files.grid_v2_verdict_v2 import DAYS as FRESH_DAYS, FIRST_DAY_MS as FRESH_FIRST_DAY_MS

STOPS = (None, 2., 3., 5.)          # % below the pair's day-open equity; None: no stop (M2)
MODES = ('CASH', 'SWITCH')
RULES = ((None, 'CASH'),) + tuple((s, m) for s in STOPS[1:] for m in MODES)


def rule_name(stop, mode):
    return 'NOSTOP' if stop is None else f'STOP{stop:g}_{mode}'


def name(config, top, fraction, stop, mode):
    return f'{config.name}|top{top}|f{fraction:.2f}|{rule_name(stop, mode)}'


class Pair:
    def __init__(self, bars, minutes):
        self.bars, self.minutes, self.cache = bars, minutes, market_cache(bars, minutes)
        self.index = {b.t: i for i, b in enumerate(bars)}
        self.span = round(1440/minutes)
        self.runs = {}

    def run(self, config, through, start, end):
        """run_g2 started fresh at bar `start` until bar `end` (exclusive), from one day of bars before it."""
        memo = (config, through, start, end)
        if memo not in self.runs:
            w = max(0, start - self.span)
            sub = {k: v[w:end] for k, v in self.cache.items()}
            r = run_g2(self.bars[w:end], self.minutes, config, through_bps=through, trade_from=start - w, cache=sub)
            self.runs[memo] = (w, r['curve'], r['bases'])
        return self.runs[memo]

    def slot(self, config, through, start, end, stop, capital=CAPITAL):
        """Equity at `end` of `capital` traded from `start`: (equity, stop bar or None). A stop at bar i sells the
        base at bar i + 1's open (taker) and holds the USDC; a stop on the last bar is not acted on."""
        w, curve, bases = self.run(config, through, start, end)
        scale = capital/CAPITAL
        if stop is not None:
            for i in range(start, end - 1):
                e = curve[i - w]
                if e is not None and e <= CAPITAL*(1 - stop/100):
                    cash = e - bases[i - w]*self.bars[i].c
                    return scale*(cash + bases[i - w]*self.bars[i + 1].o*(1 - TAKER_FEE)), i + 1
        return scale*curve[end - 1 - w], None


def load_universe(dataset, interval):
    universe = json.loads((Path(dataset)/'universe.json').read_bytes())
    return {row['coin']: Pair(load_bars(dataset, row['pair_index'], interval), MINUTES[interval]) for row in universe}


def day_ranking(pairs, day, minutes):
    """Eligible pairs at `day`, best trailing live-G2 cycles first, with their hold of the day; None if not a day."""
    out = []
    for coin, p in pairs.items():
        end = p.index.get(day)
        if end is None or end < warmup_bars(minutes) + TRAILING_DAYS*p.span or end + p.span > len(p.bars):
            continue
        if p.bars[end + p.span - 1].t != day + DAY_MS - minutes*60_000:
            continue
        if trailing_notional(p.bars, minutes, end) < MIN_NOTIONAL_24H:
            continue
        past = run_g2(p.bars[:end], minutes, LIVE, trade_from=end - TRAILING_DAYS*p.span, cache=p.cache)
        hold = 100*((1 - TAKER_FEE)*p.bars[end + p.span - 1].c/p.bars[end].o - 1)
        out.append((-past['realized']/TRAILING_DAYS, coin, end, hold))
    return [(coin, end, hold) for _, coin, end, hold in sorted(out)]


def day_net(pairs, ranking, config, through, top, stop, mode):
    """Mean net (%) over the `top` slots of one day; a day with fewer eligible pairs is cash (0)."""
    if len(ranking) < top:
        return 0.
    spare = list(ranking[top:])
    nets = []
    for coin, end, _ in ranking[:top]:
        p = pairs[coin]
        equity, stopped = p.slot(config, through, end, end + p.span, stop)
        if stopped is not None and mode == 'SWITCH':
            t = p.bars[stopped].t
            while spare:
                other, oend, _ = spare.pop(0)
                q = pairs[other]
                start = q.index.get(t)
                if start is not None and start < oend + q.span - 1:
                    equity, _ = q.slot(config, through, start, oend + q.span, stop, capital=equity)
                    break
        nets.append(100*(equity/CAPITAL - 1))
    return mean(nets)


def days_task(task):
    """Every candidate's day net (fraction 1) on the given days, and the hold of each top."""
    dataset, interval, days = task
    pairs, minutes = load_universe(dataset, interval), MINUTES[interval]
    out = {}
    for day in days:
        ranking = day_ranking(pairs, day, minutes)
        row = {f'hold|top{top}': mean(h for _, _, h in ranking[:top]) if len(ranking) >= top else 0. for top in TOPS}
        for c in CONFIGS:
            for th in THROUGHS:
                for top in TOPS:
                    for stop, mode in RULES:
                        row[f'{c.name}|top{top}|{rule_name(stop, mode)}@{th:g}'] = day_net(
                            pairs, ranking, c, th, top, stop, mode)
        out[day] = row
    return out


def all_days(dataset, interval):
    """UTC day opens of the dataset with TRAILING_DAYS and the warmup behind them (from its first pair's bars)."""
    universe = json.loads((Path(dataset)/'universe.json').read_bytes())
    bars = load_bars(dataset, universe[0]['pair_index'], interval)
    span = round(1440/MINUTES[interval])
    first = warmup_bars(MINUTES[interval]) + TRAILING_DAYS*span
    return [b.t for b in bars[first:len(bars) - span + 1] if b.t % DAY_MS == 0]


def collect(dataset, interval, days, jobs):
    chunks = [days[i::jobs] for i in range(jobs) if days[i::jobs]]
    rows = {}
    with ProcessPoolExecutor(len(chunks)) as pool:
        for part in pool.map(days_task, [(dataset, interval, chunk) for chunk in chunks]):
            rows.update(part)
    return [rows[d] for d in sorted(rows)]


def evaluate(rows):
    out = {}
    for c in CONFIGS:
        for top in TOPS:
            hold = mean(r[f'hold|top{top}'] for r in rows)
            for stop, mode in RULES:
                base = f'{c.name}|top{top}|{rule_name(stop, mode)}'
                d0, d5 = [r[base + '@0'] for r in rows], [r[base + '@5'] for r in rows]
                for f in FRACTIONS:
                    daily = [f*x for x in d0]
                    out[name(c, top, f, stop, mode)] = dict(stats(daily), worst_14_days=worst_window(daily),
                                                            mean_daily_through5=f*mean(d5), hold_mean_daily=f*hold)
    return out


def choose(train15, train5):
    order = list(train15)
    best = [(-train15[n]['mean_daily'], order.index(n), n) for n in order if eligible(train15[n], train5[n])]
    return min(best)[2] if best else None


def twin(candidate):
    """The same candidate without a stop (its M2 twin)."""
    return candidate.rsplit('|', 1)[0] + '|NOSTOP'


def show(label, s):
    print(f"{label:75} daily {s['mean_daily']:+.3f}% (t5 {s['mean_daily_through5']:+.3f}, hold "
          f"{s['hold_mean_daily']:+.3f}) total {s['total']:+.1f}% worst 14 d {s['worst_14_days']:+.1f}% "
          f"dd {s['max_drawdown']:.1f}% worst day {s['worst_day']:+.2f}%")


def train(args):
    report = dict(search='M3', step='TRAIN_CHOICE')
    for interval in ('15m', '5m'):
        report[interval] = evaluate(collect(args.train, interval, all_days(args.train, interval), args.jobs))
    report['candidates'] = len(report['15m'])
    report['chosen'] = choose(report['15m'], report['5m'])
    report['live'] = name(LIVE, LIVE_TOP, 1., None, 'CASH')
    args.output.write_text(json.dumps(report, indent=1), encoding='utf-8')
    ok = [n for n in report['15m'] if eligible(report['15m'][n], report['5m'][n])]
    for n in sorted(ok, key=lambda n: -report['15m'][n]['mean_daily'])[:10]:
        show(n, report['15m'][n])
    if report['chosen']:
        show('ITS TWIN WITHOUT STOP ' + twin(report['chosen']), report['15m'][twin(report['chosen'])])
    show('LIVE', report['15m'][report['live']])
    print(f"eligible {len(ok)} of {report['candidates']}; CHOSEN", report['chosen'] or 'NONE')


def fresh(args):
    chosen = json.loads(args.search.read_bytes())['chosen']
    if chosen is None:
        raise SystemExit('the search chose nothing: nothing to confirm')
    universe = json.loads((args.fresh/'universe.json').read_bytes())
    if [r['coin'] for r in universe] != [r['coin'] for r in json.loads(args.train_universe.read_bytes())]:
        raise SystemExit('not decisive: the spot universe is not the TRAIN universe')
    if json.loads((args.fresh/'manifest.json').read_bytes())['summary']['end_ms'] < FRESH_FIRST_DAY_MS + FRESH_DAYS*DAY_MS:
        raise SystemExit('not decisive: the spot dataset ends before 2026-11-16 00:00 UTC')
    days = [FRESH_FIRST_DAY_MS + k*DAY_MS for k in range(FRESH_DAYS)]
    report = evaluate(collect(args.fresh, '15m', days, args.jobs))
    best, live, plain = report[chosen], report[name(LIVE, LIVE_TOP, 1., None, 'CASH')], report[twin(chosen)]
    ok = confirmed(best, live) and (chosen == twin(chosen) or best['mean_daily'] > plain['mean_daily'])
    out = dict(search='M3', step='FRESH_DECISIVE', chosen=chosen, chosen_result=best, twin_result=plain,
               live_result=live, confirmed=ok, all=report)
    args.output.write_text(json.dumps(out, indent=1), encoding='utf-8')
    for label, s in (('CHOSEN ' + chosen, best), ('TWIN ' + twin(chosen), plain), ('LIVE', live)):
        show(label, s)
    print('M3 CONFIRMED' if ok else 'M3 NOT CONFIRMED')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    first = sub.add_parser('train')
    first.add_argument('--train', type=Path, required=True)
    second = sub.add_parser('fresh')
    second.add_argument('--search', type=Path, required=True)
    second.add_argument('--fresh', type=Path, required=True)
    second.add_argument('--train-universe', type=Path, required=True)
    for p in (first, second):
        p.add_argument('--output', type=Path, required=True)
        p.add_argument('--jobs', type=int, default=12)
    args = parser.parse_args(argv)
    (train if args.command == 'train' else fresh)(args)


if __name__ == '__main__':
    main()
