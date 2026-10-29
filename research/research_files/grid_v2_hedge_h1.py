"""Hedge amendment H1 (docs/GRID_V2_ECONOMICS/PREREGISTRATION.md): live G2 with its inventory hedged by a short perp.

Research only: no order, no account. It decides whether the hedged route is worth a forward test, nothing else.

python -B -s -m research.research_files.grid_v2_hedge_h1 --train DATASET_20261019 --perp PERP_DATA --output OUT.json
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
from statistics import mean, median, quantiles

from research.research_files.grid_strategy_lab import CAPITAL, load_bars
from research.research_files.grid_v2_experiment import DAY_MS, MIN_NOTIONAL_24H, MINUTES, TOP, metrics
from research.research_files.grid_v2_lab import market_cache, run_g2, trailing_notional, warmup_bars
from research.research_files.grid_v2_selection_s1 import LIVE, TRAILING_DAYS
from research.research_files.hyperliquid_perp_data import candidates

HOUR = 3_600_000
PERP_TAKER_FEE = .00045   # Hyperliquid perp tier 0 taker: every hedge change pays it
HEDGE_LEVERAGE = 2.       # margin for the largest short (inventory cap): reported as return on grid + margin
MODES = ('DAY', 'HOUR')
MATCH = dict(coverage=.95, median=.01, p95=.03)


def match(spot, perp, start_ms, end_ms):
    """Hourly closes of a spot pair against a perp: share of spot hours present in both, median and p95 |ratio - 1|."""
    closes = {b['t']: float(b['c']) for b in perp}
    ratios = [abs(closes[b.t]/b.c - 1) for b in spot if start_ms <= b.t < end_ms and b.t in closes]
    hours = sum(start_ms <= b.t < end_ms for b in spot)
    if len(ratios) < 2 or not hours:
        return dict(coverage=0., median=None, p95=None)
    return dict(coverage=len(ratios)/hours, median=median(ratios), p95=quantiles(ratios, n=20, method='inclusive')[-1])


def tracks(stats):
    return (stats['coverage'] >= MATCH['coverage'] and stats['median'] is not None and stats['median'] <= MATCH['median']
            and stats['p95'] <= MATCH['p95'])


def choose_perp(spot, base, perps, start_ms, end_ms):
    """The first candidate perp (candidates order) whose hourly closes track the spot pair, with every match tried."""
    tried = {}
    for name in candidates(base):
        if name in perps:
            tried[name] = match(spot, perps[name], start_ms, end_ms)
            if tracks(tried[name]):
                return name, tried
    return None, tried


def hedge_day(bars, minutes, result, start, span, marks, rates, mode, start_base=LIVE.start_base):
    """One next-day campaign hedged by a short perp, on CAPITAL: dict(net, drawdown, fees, funding) in %, or None.

    The short opens at the day open at start_base * CAPITAL of perp notional. DAY holds it to the close; HOUR resets it
    at every hour to the base held at that hour's close. Marks are the perp 1h opens on the hour; every change pays the
    perp taker fee; the short receives rate * quantity * mark at each hourly funding settlement and closes at the end.
    None when a perp mark, a funding rate or the spot bar closing on an hour is missing."""
    per_hour = round(60/minutes)
    if span % per_hour:
        return None
    hours = [bars[start].t + k*HOUR for k in range(span//per_hour + 1)]
    ends = [start + k*per_hour - 1 for k in range(1, len(hours))]
    if (any(t not in marks for t in hours) or any(t not in rates for t in hours[1:]) or ends[-1] >= len(bars)
            or any(bars[i].t + minutes*60_000 != t or result['curve'][i] is None for i, t in zip(ends, hours[1:]))):
        return None
    targets = [start_base*CAPITAL/marks[hours[0]]]
    targets += [targets[0] if mode == 'DAY' else result['bases'][i] for i in ends[:-1]] + [0.]
    held = pnl = fees = funding = 0.
    peak, drawdown, equity = CAPITAL, 0., CAPITAL
    for k, t in enumerate(hours):
        fees += PERP_TAKER_FEE*abs(targets[k] - held)*marks[t]
        held = targets[k]
        if k + 1 < len(hours):
            nxt = hours[k + 1]
            pnl -= held*(marks[nxt] - marks[t])
            funding += held*marks[nxt]*rates[nxt]
            equity = result['curve'][ends[k]] + pnl - fees + funding
            peak, drawdown = max(peak, equity), max(drawdown, 1 - equity/peak)
    equity = result['curve'][ends[-1]] + pnl - fees + funding
    drawdown = max(drawdown, 1 - equity/peak)
    return dict(net=100*(equity/CAPITAL - 1), drawdown=100*drawdown, fees=100*fees/CAPITAL,
                funding=100*funding/CAPITAL)


def unhedged_day(bars, minutes, result, start, span):
    """The same campaign on the same hourly marks without a hedge: dict(net, drawdown) in % of CAPITAL, or None."""
    per_hour = round(60/minutes)
    ends = [start + k*per_hour - 1 for k in range(1, span//per_hour + 1)]
    if ends[-1] >= len(bars) or any(result['curve'][i] is None for i in ends):
        return None
    peak, drawdown = CAPITAL, 0.
    for i in ends:
        peak, drawdown = max(peak, result['curve'][i]), max(drawdown, 1 - result['curve'][i]/peak)
    return dict(net=100*(result['curve'][ends[-1]]/CAPITAL - 1), drawdown=100*drawdown)


def load_perp(perp_dir, name):
    marks = {c['t']: float(c['o']) for c in json.loads((perp_dir/'candles'/f'{name}_1h.json').read_bytes())}
    rates = {}
    for r in json.loads((perp_dir/'funding'/f'{name}.json').read_bytes()):
        rates.setdefault(r['time'] - r['time'] % HOUR, float(r['fundingRate']))
    return marks, rates


def pair_days(task):
    """Per UTC day boundary: notional, cycles score, and the next-day outcome unhedged and, with a perp, hedged.
    An optional sixth task item replaces the G2 config (verdict V2 runs the current live config)."""
    dataset, row, interval, perp_dir, perp, *rest = task
    config = rest[0] if rest else LIVE
    minutes = MINUTES[interval]
    bars = load_bars(dataset, row['pair_index'], interval)
    marks, rates = load_perp(perp_dir, perp) if perp else ({}, {})
    span = round(1440/minutes)
    cache = market_cache(bars, minutes)
    out = {}
    for end in range(warmup_bars(minutes) + TRAILING_DAYS*span, len(bars) - span + 1):
        if bars[end].t % DAY_MS:
            continue
        past = run_g2(bars[:end], minutes, config, trade_from=end - TRAILING_DAYS*span, cache=cache)
        result = run_g2(bars[:end + span], minutes, config, trade_from=end, cache=cache)
        lab, spot = metrics(bars, result, end, end + span, config.start_base), unhedged_day(bars, minutes, result, end,
                                                                                           span)
        if lab is None or spot is None:
            continue
        day = dict(notional=trailing_notional(bars, minutes, end), cycles=past['realized']/TRAILING_DAYS,
                   alpha=lab['alpha'], net=spot['net'], drawdown=spot['drawdown'], hedged=None)
        if perp:
            hedged = {mode: hedge_day(bars, minutes, result, end, span, marks, rates, mode, config.start_base)
                      for mode in MODES}
            day['hedged'] = hedged if all(hedged.values()) else None
        out[bars[end].t] = day
    return row['coin'], out


def rank_days(rows):
    """Per day: the live rule's top TOP by cycles among all eligible pairs, and the top TOP among hedgeable ones."""
    out = {}
    for day in sorted(set().union(*rows.values())):
        eligible = sorted((v[day] for v in rows.values() if day in v and v[day]['notional'] >= MIN_NOTIONAL_24H),
                          key=lambda d: -d['cycles'])
        hedgeable = [d for d in eligible if d['hedged']]
        entry = dict(eligible=len(eligible), hedgeable=len(hedgeable),
                     live_top_hedgeable=sum(d['hedged'] is not None for d in eligible[:TOP]))
        if len(eligible) >= TOP:
            entry['live'] = {k: mean(d[k] for d in eligible[:TOP]) for k in ('net', 'alpha', 'drawdown')}
        if len(hedgeable) >= TOP:
            top = hedgeable[:TOP]
            entry['unhedged'] = {k: mean(d[k] for d in top) for k in ('net', 'alpha', 'drawdown')}
            for mode in MODES:
                entry[mode] = {k: mean(d['hedged'][mode][k] for d in top) for k in ('net', 'drawdown', 'fees', 'funding')}
        out[day] = entry
    return out


def summarize(days):
    def stats(key):
        picked = [d[key] for d in days.values() if key in d]
        if not picked:
            return None
        nets = [p['net'] for p in picked]
        s = dict(days=len(picked), mean_net=mean(nets), median_net=median(nets),
                 positive_days=sum(n > 0 for n in nets)/len(nets), mean_drawdown=mean(p['drawdown'] for p in picked),
                 worst_day=min(nets))
        for extra in ('alpha', 'fees', 'funding'):
            if extra in picked[0]:
                s[f'mean_{extra}'] = mean(p[extra] for p in picked)
        if key in MODES:
            s['mean_net_on_grid_and_margin'] = s['mean_net']/(1 + LIVE.inventory_cap/HEDGE_LEVERAGE)
        return s
    live_days = [d for d in days.values() if 'live' in d]
    return dict(days=len(days), rules={key: stats(key) for key in ('live', 'unhedged') + MODES},
                live_picks_hedgeable_share=(sum(d['live_top_hedgeable'] for d in live_days)/(TOP*len(live_days))
                                            if live_days else None))


def verdict(train15, train5):
    """The pre-registered H1 screen: the hedge modes whose net survives on TRAIN 15m and 5m (may be empty)."""
    out = []
    for mode in MODES:
        r15, r5 = train15['rules'][mode], train5['rules'][mode]
        if r15 and r5 and r15['mean_net'] > 0 and r15['median_net'] > 0 and r5['mean_net'] > 0:
            out.append(mode)
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--train', type=Path, required=True)
    parser.add_argument('--perp', type=Path, required=True, help='research_files/hyperliquid_perp_data output')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--jobs', type=int, default=6)
    args = parser.parse_args(argv)
    universe = json.loads((args.train/'universe.json').read_bytes())
    end_ms = json.loads((args.train/'manifest.json').read_bytes())['summary']['end_ms']
    perps = {name: json.loads((args.perp/'candles'/f'{name}_1h.json').read_bytes())
             for name in json.loads((args.perp/'manifest.json').read_bytes())['summary']['perps']}
    report = dict(amendment='H1', step='TRAIN_SCREEN', match=MATCH, perp_taker_fee=PERP_TAKER_FEE, mapping={})
    chosen = {}
    for row in universe:
        spot = load_bars(args.train, row['pair_index'], '1h')
        first = load_bars(args.train, row['pair_index'], '15m')[0].t
        chosen[row['coin']], tried = choose_perp(spot, row['base'], perps, first, end_ms)
        report['mapping'][row['coin']] = dict(base=row['base'], perp=chosen[row['coin']], tried=tried)
    with ProcessPoolExecutor(args.jobs) as pool:
        for interval in ('15m', '5m'):
            tasks = [(args.train, row, interval, args.perp, chosen[row['coin']]) for row in universe]
            report[f'train{interval[:-1]}'] = summarize(rank_days(dict(pool.map(pair_days, tasks))))
    report['surviving_modes'] = verdict(report['train15'], report['train5'])
    args.output.write_text(json.dumps(report, indent=1), encoding='utf-8')
    hedged = {c: m['perp'] for c, m in report['mapping'].items() if m['perp']}
    print(f"hedgeable pairs {len(hedged)}/{len(universe)}: {hedged}")
    for name in ('train15', 'train5'):
        r = report[name]
        print(f"{name.upper()} ({r['days']} days, live picks hedgeable {r['live_picks_hedgeable_share']:.0%})")
        for rule, s in r['rules'].items():
            if s is None:
                print(f'  {rule:9} no day with {TOP} pairs')
                continue
            extra = ''.join(f" {k[5:]} {s[k]:+.3f}" for k in ('mean_alpha', 'mean_fees', 'mean_funding') if k in s)
            print(f"  {rule:9} {s['days']:2} days net mean {s['mean_net']:+.3f} median {s['median_net']:+.3f} "
                  f"positive {s['positive_days']:.0%} drawdown {s['mean_drawdown']:.2f} worst {s['worst_day']:+.2f}"
                  f"{extra}")
    print(f"H1 SCREEN: hedged net survives for {report['surviving_modes']}: forward test next"
          if report['surviving_modes'] else 'H1 SCREEN FAILED: the hedged alpha does not survive costs')


if __name__ == '__main__':
    main()
