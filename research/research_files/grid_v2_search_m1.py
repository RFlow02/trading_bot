"""Search M1 (docs/GRID_V2_ECONOMICS/PREREGISTRATION.md): the G2 configuration and number of pairs with the highest
mean daily net, any drawdown accepted, provided it beats holding the same coins. TRAIN chooses, fresh days decide.

train: python -E -s -B -m research.research_files.grid_v2_search_m1 train --train DATASET_20261019 --output OUT.json
fresh: python -E -s -B -m research.research_files.grid_v2_search_m1 fresh --search OUT.json --fresh SPOT \
           --train-universe DATASET_20261019/universe.json --output OUT2.json
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
import json
from pathlib import Path
from statistics import mean

from research.research_files.grid_strategy_lab import CAPITAL, load_bars
from research.research_files.grid_v2_experiment import DAY_MS, MIN_NOTIONAL_24H, MINUTES
from research.research_files.grid_v2_lab import TAKER_FEE, market_cache, run_g2, warmup_bars, trailing_notional
from research.research_files.grid_v2_verdict_v1 import LIVE
from research.research_files.grid_v2_verdict_v2 import DAYS as FRESH_DAYS, FIRST_DAY_MS as FRESH_FIRST_DAY_MS

TRAILING_DAYS = 3
CAP_START = ((.5, .25), (.5, .5), (.75, .25), (.75, .5), (.75, .75), (1., .25), (1., .5), (1., .75))
CONFIGS = tuple(replace(LIVE, k=k, levels=n, inventory_cap=c, start_base=b, trend=t, trend_strength=s)
                for k in (.5, 1., 2.) for n in (3, 6, 10) for c, b in CAP_START
                for t, s in (('NONE', 0.), ('WIDEN', 2.)))
TOPS = (1, 3, 5)
THROUGHS = (0., 5.)
LIVE_TOP = 3


def key(config, through):
    return f'{config.name}@{through:g}'


def next_day(bars, minutes, config, end, span, through, cache):
    """Net (% of CAPITAL) of `config` started fresh at bar `end` and run for `span` bars. Only bars from one day
    before `end` are passed (every decision input comes from `cache`, computed on the whole history), which gives
    the same result as the full series, faster."""
    w = max(0, end - span)
    sub = {name: values[w:end + span] for name, values in cache.items()}
    result = run_g2(bars[w:end + span], minutes, config, through_bps=through, trade_from=end - w, cache=sub)
    last = result['curve'][-1]
    return None if last is None else 100*(last/CAPITAL - 1)


def pair_rows(task):
    """Per UTC day: notional, the live G2's trailing cycles score, the hold of the day and every config's net."""
    dataset, row, interval, configs, days = task
    minutes = MINUTES[interval]
    bars = load_bars(dataset, row['pair_index'], interval)
    span = round(1440/minutes)
    cache = market_cache(bars, minutes)
    out = {}
    for end in range(warmup_bars(minutes) + TRAILING_DAYS*span, len(bars) - span + 1):
        t = bars[end].t
        if t % DAY_MS or (days and t not in days) or bars[end + span - 1].t != t + DAY_MS - minutes*60_000:
            continue
        past = run_g2(bars[:end], minutes, LIVE, trade_from=end - TRAILING_DAYS*span, cache=cache)
        nets = {key(c, th): next_day(bars, minutes, c, end, span, th, cache) for c in configs for th in THROUGHS}
        if None in nets.values():
            continue
        out[t] = dict(notional=trailing_notional(bars, minutes, end), cycles=past['realized']/TRAILING_DAYS,
                      hold=100*((1 - TAKER_FEE)*bars[end + span - 1].c/bars[end].o - 1), nets=nets)
    return row['coin'], out


def collect(dataset, interval, configs, days, jobs):
    universe = json.loads((Path(dataset)/'universe.json').read_bytes())
    with ProcessPoolExecutor(jobs) as pool:
        return dict(pool.map(pair_rows, [(dataset, row, interval, configs, days) for row in universe]))


def portfolio(rows, top, keys, days=None):
    """Per day, the top `top` eligible pairs by the live trailing cycles score: the mean net of each key and of the
    hold. A day with fewer eligible pairs is cash (0 for every key and the hold)."""
    days = days or sorted(set().union(*rows.values()))
    series = {k: [] for k in keys + ('hold',)}
    for day in days:
        eligible = sorted((v[day] for v in rows.values() if day in v and v[day]['notional'] >= MIN_NOTIONAL_24H),
                          key=lambda d: -d['cycles'])[:top]
        for k in keys:
            series[k].append(mean(d['nets'][k] for d in eligible) if len(eligible) == top else 0.)
        series['hold'].append(mean(d['hold'] for d in eligible) if len(eligible) == top else 0.)
    return series


def stats(daily):
    equity = peak = 1.
    drawdown = 0.
    for net in daily:
        equity *= 1 + net/100
        peak, drawdown = max(peak, equity), max(drawdown, 1 - equity/peak)
    return dict(days=len(daily), mean_daily=mean(daily), total=100*(equity - 1), worst_day=min(daily),
                positive_days=sum(n > 0 for n in daily), max_drawdown=100*drawdown)


def evaluate(rows, days=None):
    """Every (config, top): stats at through 0, mean daily net at through 5 bp, and the hold of the same coins."""
    keys = tuple(key(c, th) for c in CONFIGS for th in THROUGHS)
    out = {}
    for top in TOPS:
        series = portfolio(rows, top, keys, days)
        hold = mean(series['hold'])
        for c in CONFIGS:
            out[f'{c.name}|top{top}'] = dict(stats(series[key(c, 0.)]), mean_daily_through5=mean(series[key(c, 5.)]),
                                             hold_mean_daily=hold, config=c.name, top=top)
    return out


def eligible(train15, train5):
    """Beats holding the same coins on TRAIN 15m and 5m at through 0, and stays positive at through 5 bp on 15m."""
    return (train15['mean_daily_through5'] > 0 and train15['mean_daily'] > train15['hold_mean_daily']
            and train5['mean_daily'] > train5['hold_mean_daily'])


def choose(train15, train5):
    """The eligible (config, top) with the highest TRAIN 15m mean daily net (a tie: the earlier one), else None."""
    order = list(train15)
    best = [(-train15[n]['mean_daily'], order.index(n), n) for n in order if eligible(train15[n], train5[n])]
    return min(best)[2] if best else None


def train(args):
    names = {c.name for c in CONFIGS}
    assert len(names) == len(CONFIGS)
    report = dict(search='M1', step='TRAIN_CHOICE', configs=len(CONFIGS), tops=TOPS)
    for interval in ('15m', '5m'):
        report[interval] = evaluate(collect(args.train, interval, CONFIGS, None, args.jobs))
    report['chosen'] = choose(report['15m'], report['5m'])
    report['live'] = f'{LIVE.name}|top{LIVE_TOP}'
    args.output.write_text(json.dumps(report, indent=1), encoding='utf-8')
    ranked = sorted(report['15m'], key=lambda n: -report['15m'][n]['mean_daily'])
    for n in ranked[:10] + [report['live']]:
        s, f = report['15m'][n], report['5m'][n]
        print(f"{n:55} 15m daily {s['mean_daily']:+.3f}% (t5 {s['mean_daily_through5']:+.3f}, hold "
              f"{s['hold_mean_daily']:+.3f}) dd {s['max_drawdown']:.1f}% worst {s['worst_day']:+.2f} | 5m daily "
              f"{f['mean_daily']:+.3f}% hold {f['hold_mean_daily']:+.3f} {'ELIGIBLE' if eligible(s, f) else ''}")
    print('CHOSEN', report['chosen'] or 'NONE: no configuration beats holding the same coins')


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
    report = evaluate(collect(args.fresh, '15m', CONFIGS, set(days), args.jobs), days)
    best, live = report[chosen], report[f'{LIVE.name}|top{LIVE_TOP}']
    confirmed = best['mean_daily'] > 0 and best['mean_daily'] > best['hold_mean_daily'] \
        and best['mean_daily'] > live['mean_daily']
    out = dict(search='M1', step='FRESH_DECISIVE', chosen=chosen, chosen_result=best, live_result=live,
               confirmed=confirmed, all=report)
    args.output.write_text(json.dumps(out, indent=1), encoding='utf-8')
    for name, s in (('CHOSEN ' + chosen, best), ('LIVE', live)):
        print(f"{name}: daily {s['mean_daily']:+.3f}% hold {s['hold_mean_daily']:+.3f}% total {s['total']:+.2f}% "
              f"dd {s['max_drawdown']:.1f}% worst {s['worst_day']:+.2f}%")
    print('M1 CONFIRMED' if confirmed else 'M1 NOT CONFIRMED')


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
