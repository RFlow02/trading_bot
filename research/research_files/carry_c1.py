"""Carry C1 (docs/CARRY/PREREGISTRATION.md): long spot, short the same quantity of the pair's perp, collect funding.

Research only: no order, no account. Hourly simulation on public 1h spot candles, 1h perp candles and hourly funding.

screen: python -E -s -B -m research.research_files.carry_c1 screen --spot DATASET_20261019 --perp PERP_20261027 --output OUT.json
fresh:  python -E -s -B -m research.research_files.carry_c1 fresh --screen OUT.json --spot SPOT --perp PERP \
            --train-universe DATASET_20261019/universe.json --output OUT2.json
"""
import argparse
import json
from pathlib import Path
from statistics import mean

from research.research_files.grid_v2_experiment import DAY_MS
from research.research_files.grid_v2_hedge_h1 import HOUR, PERP_TAKER_FEE, load_perp
from research.research_files.grid_v2_lab import TAKER_FEE
from research.research_files.grid_v2_verdict_v2 import BLOCK_DAYS, steadiness, steady

CAPITAL = 10_000.
LEVERAGE = 2.                 # perp margin = spot notional / 2: the account holds 1.5 x the spot notional
FORCED_EXIT = .40             # a perp high 40% above the short's entry closes both legs (margin not modelled)
TRAILING_DAYS = 7
TOP = 5
VARIANTS = ('ALL', 'TOP5')
WINDOW_DAYS = 15
SCREEN_MIN_ANNUAL = 10.
SCREEN_MIN_WINDOW_SHARE = .75
FRESH_FIRST_DAY_MS = 1_793_491_200_000      # 2026-11-01 00:00 UTC
FRESH_DAYS = 15
H1_MAPPING = Path(__file__).resolve().parents[2]/'docs'/'GRID_V2_ECONOMICS'/'evidence'/'hedge_h1_screen.json'


def load_spot(dataset, pair_index):
    """Hour -> (open, close) of the spot pair's 1h candles."""
    rows = json.loads((Path(dataset)/'candles'/f'{pair_index}_1h.json').read_bytes())
    return {r['t']: (float(r['o']), float(r['c'])) for r in rows}


def load_market(spot_dir, perp_dir, universe, mapping):
    """coin -> dict(spot, perp, rates) for every pair with a frozen H1 perp."""
    market = {}
    for row in universe:
        perp = mapping.get(row['coin'])
        if not perp:
            continue
        marks, rates = load_perp(Path(perp_dir), perp)
        rows = json.loads((Path(perp_dir)/'candles'/f'{perp}_1h.json').read_bytes())
        market[row['coin']] = dict(spot=load_spot(spot_dir, row['pair_index']), rates=rates,
                                   perp={r['t']: (float(r['o']), float(r['h']), float(r['c'])) for r in rows})
    return market


def covered(series, t0, t1):
    return all(t in series for t in range(t0, t1, HOUR))


def tradable(m, day):
    """A pair can be entered at a day open if its spot, perp and funding cover the trailing days and that open."""
    t0 = day - TRAILING_DAYS*DAY_MS
    return covered(m['spot'], t0, day + HOUR) and covered(m['perp'], t0, day + HOUR) and covered(m['rates'], t0, day)


def trailing_funding(m, day):
    return mean(m['rates'][t] for t in range(day - TRAILING_DAYS*DAY_MS, day, HOUR))


def targets(market, day, variant, universe_at_start):
    """ALL: every pair tradable at the first day, held throughout; TOP5: each day the TOP pairs by trailing mean
    funding among the tradable ones whose trailing mean is > 0 (switches pay both legs' taker fees)."""
    if variant == 'ALL':
        return universe_at_start
    ranked = sorted((c for c in market if tradable(market[c], day)), key=lambda c: -trailing_funding(market[c], day))
    return [c for c in ranked if trailing_funding(market[c], day) > 0][:TOP]


class Book:
    """Cash, and per coin the spot quantity held and the perp short (quantity, entry)."""
    def __init__(self, cash):
        self.cash, self.legs, self.fees, self.funding, self.forced = cash, {}, 0., 0., 0

    def enter(self, coin, account, spot_px, perp_px):
        notional = account/(1 + 1/LEVERAGE)
        q = notional/spot_px
        cost = notional*TAKER_FEE + q*perp_px*PERP_TAKER_FEE
        self.cash -= notional + cost
        self.fees += cost
        self.legs[coin] = (q, perp_px)

    def exit(self, coin, spot_px, perp_px):
        q, entry = self.legs.pop(coin)
        cost = q*spot_px*TAKER_FEE + q*perp_px*PERP_TAKER_FEE
        self.cash += q*spot_px - q*(perp_px - entry) - cost
        self.fees += cost

    def receive(self, coin, mark, rate):
        q, _ = self.legs[coin]
        self.cash += q*mark*rate
        self.funding += q*mark*rate

    def equity(self, spot, perp):
        return self.cash + sum(q*spot[c] - q*(perp[c] - entry) for c, (q, entry) in self.legs.items())


def run(market, first_day, days, variant):
    """Hourly carry from first_day for `days` UTC days, started from cash and closed at the last close (both legs'
    taker fees in): daily account net (%), fees, funding and forced exits."""
    book = Book(CAPITAL)
    start = sorted(c for c in market if tradable(market[c], first_day))
    last_spot = {c: m['spot'].get(first_day, (None, None))[0] for c, m in market.items()}
    last_perp = {c: m['perp'].get(first_day, (None, None, None))[0] for c, m in market.items()}
    daily, equity_before = [], CAPITAL
    for k in range(days):
        day = first_day + k*DAY_MS
        for h in range(24):
            t = day + h*HOUR
            for c in market:                      # carry the last observed marks over a missing candle
                last_spot[c] = market[c]['spot'].get(t, (last_spot[c], last_spot[c]))[0] or last_spot[c]
                last_perp[c] = market[c]['perp'].get(t, (last_perp[c],)*3)[0] or last_perp[c]
            if t > first_day:                     # the hourly settlement pays the short held over the past hour
                for c in list(book.legs):
                    book.receive(c, last_perp[c], market[c]['rates'].get(t, 0.))
            if h == 0:
                wanted = targets(market, day, variant, start)
                for c in [c for c in book.legs if c not in wanted]:
                    book.exit(c, last_spot[c], last_perp[c])
                new = [c for c in wanted if c not in book.legs]
                if new:
                    size = min(book.equity(last_spot, last_perp)/max(1, len(wanted)), book.cash/len(new))
                    for c in new:
                        book.enter(c, size, last_spot[c], last_perp[c])
            for c in list(book.legs):             # a squeeze closes both legs at the perp high of the hour
                q, entry = book.legs[c]
                bar = market[c]['perp'].get(t)
                if bar and bar[1] >= entry*(1 + FORCED_EXIT):
                    book.exit(c, market[c]['spot'].get(t, (None, last_spot[c]))[1] or last_spot[c], bar[1])
                    book.forced += 1
            closes_spot = {c: market[c]['spot'].get(t, (None, last_spot[c]))[1] or last_spot[c] for c in market}
            closes_perp = {c: market[c]['perp'].get(t, (None, None, last_perp[c]))[2] or last_perp[c] for c in market}
            last_spot.update(closes_spot)
            last_perp.update(closes_perp)
        if k == days - 1:
            for c in list(book.legs):
                book.exit(c, last_spot[c], last_perp[c])
        equity = book.equity(last_spot, last_perp)
        daily.append(100*(equity/equity_before - 1))
        equity_before = equity
    return dict(daily=daily, fees_pct=100*book.fees/CAPITAL, funding_pct=100*book.funding/CAPITAL,
                forced_exits=book.forced, coins_at_start=len(start))


def common_days(market, spot_end_ms, perp_end_ms):
    """UTC day opens with TRAILING_DAYS of history behind them and a whole day before both datasets end."""
    first = max(min(m['perp']) for m in market.values())
    first = first - first % DAY_MS + (TRAILING_DAYS + 1)*DAY_MS
    end = min(spot_end_ms, perp_end_ms)
    return first, (end - first)//DAY_MS


def windows(market, first, days, variant):
    """Every WINDOW_DAYS window starting on each day of the history, each run from cash like the fresh test."""
    return [steadiness(run(market, first + i*DAY_MS, WINDOW_DAYS, variant)['daily'])
            for i in range(days - WINDOW_DAYS + 1)]


def screen_pass(s):
    """History: >= 10% a year over the whole history and the operator's bar met on >= 75% of the 15-day windows."""
    return s['annual'] >= SCREEN_MIN_ANNUAL and s['window_share'] >= SCREEN_MIN_WINDOW_SHARE


def choose(results):
    """The passing variant with the larger share of steady windows (a tie: ALL, the simpler one), else None."""
    passing = [(-results[v]['window_share'], i, v) for i, v in enumerate(VARIANTS) if results[v]['passed']]
    return min(passing)[2] if passing else None


def frozen_inputs(spot, perp):
    universe = json.loads((Path(spot)/'universe.json').read_bytes())
    mapping = {c: m['perp'] for c, m in json.loads(H1_MAPPING.read_bytes())['mapping'].items()}
    end = lambda d: json.loads((Path(d)/'manifest.json').read_bytes())['summary']['end_ms']
    return universe, mapping, end(spot), end(perp)


def screen(args):
    universe, mapping, spot_end, perp_end = frozen_inputs(args.spot, args.perp)
    market = load_market(args.spot, args.perp, universe, mapping)
    first, days = common_days(market, spot_end, perp_end)
    report = dict(study='C1', step='HISTORY_SCREEN', first_day_ms=first, days=days, results={})
    for variant in VARIANTS:
        r = run(market, first, days, variant)
        whole, wins = steadiness(r['daily']), windows(market, first, days, variant)
        result = dict(whole, fees_pct=r['fees_pct'], funding_pct=r['funding_pct'], forced_exits=r['forced_exits'],
                      coins_at_start=r['coins_at_start'], windows=len(wins), steady_windows=sum(map(steady, wins)),
                      daily=r['daily'])
        result['window_share'] = result['steady_windows']/len(wins) if wins else 0.
        result['passed'] = screen_pass(result)
        report['results'][variant] = result
    report['chosen'] = choose(report['results'])
    args.output.write_text(json.dumps(report, indent=1), encoding='utf-8')
    for v, s in report['results'].items():
        print(f"{v:5} {s['days']} days annual {s['annual']:+.1f}% total {s['total']:+.2f}% positive days "
              f"{s['positive_days']}/{s['days']} worst day {s['worst_day']:+.2f}% dd {s['max_drawdown']:.2f}% funding "
              f"{s['funding_pct']:+.2f}% fees {s['fees_pct']:.2f}% forced {s['forced_exits']} | steady 15-day windows "
              f"{s['steady_windows']}/{s['windows']} -> {'PASS' if s['passed'] else 'fail'}")
    print('CHOSEN', report['chosen'] or 'NONE: carry C1 ends at the screen')


def fresh(args):
    chosen = json.loads(args.screen.read_bytes())['chosen']
    if chosen is None:
        raise SystemExit('the screen chose no variant: nothing to confirm')
    universe, mapping, spot_end, perp_end = frozen_inputs(args.spot, args.perp)
    train = json.loads(args.train_universe.read_bytes())
    problems = []
    if [r['coin'] for r in universe] != [r['coin'] for r in train]:
        problems.append('the spot universe is not the TRAIN universe')
    if spot_end < FRESH_FIRST_DAY_MS + FRESH_DAYS*DAY_MS:
        problems.append('the spot dataset ends before 2026-11-16 00:00 UTC')
    if perp_end < spot_end:
        problems.append('the perp dataset was not collected after the spot dataset')
    if problems:
        raise SystemExit('not decisive: ' + '; '.join(problems))
    r = run(load_market(args.spot, args.perp, universe, mapping), FRESH_FIRST_DAY_MS, FRESH_DAYS, chosen)
    s = dict(steadiness(r['daily']), fees_pct=r['fees_pct'], funding_pct=r['funding_pct'],
             forced_exits=r['forced_exits'], daily=r['daily'])
    s['steady'] = steady(s)
    args.output.write_text(json.dumps(dict(study='C1', step='FRESH_DECISIVE', chosen=chosen, result=s), indent=1),
                           encoding='utf-8')
    print(f"{chosen} annual {s['annual']:+.1f}% blocks {s['positive_blocks']}/{FRESH_DAYS//BLOCK_DAYS} worst day "
          f"{s['worst_day']:+.2f}% dd {s['max_drawdown']:.2f}% -> {'STEADY' if s['steady'] else 'NOT STEADY'}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    first = sub.add_parser('screen')
    second = sub.add_parser('fresh')
    second.add_argument('--screen', type=Path, required=True)
    second.add_argument('--train-universe', type=Path, required=True)
    for p in (first, second):
        p.add_argument('--spot', type=Path, required=True)
        p.add_argument('--perp', type=Path, required=True)
        p.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    (screen if args.command == 'screen' else fresh)(args)


if __name__ == '__main__':
    main()
