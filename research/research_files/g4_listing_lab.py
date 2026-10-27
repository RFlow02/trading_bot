"""G4-L1 new Hyperliquid perp listings (docs/G4_LISTINGS/PREREGISTRATION.md). Research only: no order.

python -B -s -m research.research_files.g4_listing_lab --candles G4_CANDLES --listing-funding G4_LISTING_FUNDING
    --hedge-funding G4_HEDGE_FUNDING --output OUT.json
"""
import argparse
from collections import defaultdict
import datetime
import hashlib
import json
import math
from pathlib import Path
import random
from statistics import mean, median, pstdev

from research.research_files.g3_trend_lab import Funding
from research.research_files.grid_strategy_lab import Bar

HOUR, DAY = 3_600_000, 86_400_000
FIRST_LISTING = 1_686_355_200_000          # 2023-06-10 UTC: the funding archive is hourly from 2023-06-08
SPLIT = 1_735_689_600_000                  # 2025-01-01 UTC: TRAIN listings before it, HOLDOUT listings from it
RENAMED = frozenset({'RENDER', 'POL', 'S', 'SKY'})      # from RNDR, MATIC, FTM, MKR: not new tokens
HEDGE = 'BTC'
HORIZONS = (1, 3, 7, 14, 30)
ESTABLISHED_DAYS = 90
HOLD_DAYS = 14
MAINTENANCE = 1/6                          # half the initial margin at 3x, the lowest maximum leverage observed
COSTS = dict(BASE=(.0015, .00075), STRESS=(.004, .0015))    # per side on the entry notional: token leg, BTC leg
MAX_MISSING_FUNDING_HOURS = 24
DRAWS, SEED = 10_000, 0
TRAIN_P, HOLDOUT_P = .05, .10


def utc(ms):
    return datetime.datetime.fromtimestamp(ms/1000, datetime.UTC).date()


def perp(name, rows, delisted=False):
    """Closed 1d candles of one perp: the listing day is the first candle with trades (`n > 0`); earlier candles are
    history imported from elsewhere."""
    traded = [r['t'] for r in rows if r['n'] > 0]
    bars = [Bar(r['t'], float(r['o']), float(r['h']), float(r['l']), float(r['c']), float(r['v'])) for r in rows]
    listing = traded[0] if traded else None
    return dict(name=name, delisted=delisted, bars=bars, days={b.t: b for b in bars}, traded=set(traded),
                listing=listing, imported=listing is not None and rows[0]['t'] < listing)


def events(perps, first_funding):
    """The pre-registered events (entry = the day after listing) and the excluded perps with their reason."""
    out, excluded = [], {}
    for name, p in sorted(perps.items()):
        listing, funded = p['listing'], first_funding.get(name)
        if listing is None:
            excluded[name] = 'never traded'
        elif listing < FIRST_LISTING:
            excluded[name] = 'listed before the hourly funding archive'
        elif name in RENAMED:
            excluded[name] = 'renamed or migrated token'
        elif funded is None or funded - funded % DAY not in (listing, listing + DAY):
            excluded[name] = 'first funding not on the listing day or the next'
        else:
            out.append(dict(name=name, listing=listing, entry=listing + DAY))
    return out, excluded


def price_at_open(p, day):
    """The open of `day`, or the last close of a perp delisted before `day`; None if unavailable."""
    bar = p['days'].get(day)
    if bar is not None:
        return bar.o
    last = p['bars'][-1] if p['bars'] else None
    return last.c if p['delisted'] and last is not None and last.t < day else None


def interval_return(p, start, end):
    a, b = price_at_open(p, start), price_at_open(p, end)
    return None if a is None or b is None else b/a - 1


def market_return(perps, exclude, start, end):
    """Equal-weight return of the perps listed at least ESTABLISHED_DAYS before `start` and traded on `start`."""
    values = [interval_return(p, start, end) for name, p in perps.items()
              if name != exclude and p['listing'] is not None and p['listing'] <= start - ESTABLISHED_DAYS*DAY
              and start in p['traded']]
    values = [v for v in values if v is not None]
    return mean(values) if values else None


def stats(values):
    values = [v for v in values if v is not None]
    if not values:
        return dict(events=0)
    return dict(events=len(values), mean_pct=100*mean(values), median_pct=100*median(values),
                negative_share=sum(v < 0 for v in values)/len(values))


def half_year(ms):
    day = utc(ms)
    return f'{day.year}H{1 if day.month <= 6 else 2}'


def phase_a(evts, perps, last_day):
    """Descriptive event study: raw, BTC-relative and market-relative returns from the entry open, per horizon."""
    rows = []
    for e in evts:
        token = perps[e['name']]
        for h in HORIZONS:
            end = e['entry'] + h*DAY
            if end > last_day:
                continue
            r = interval_return(token, e['entry'], end)
            btc = interval_return(perps[HEDGE], e['entry'], end)
            market = market_return(perps, e['name'], e['entry'], end)
            if r is None:
                continue
            rows.append(dict(name=e['name'], h=h, cohort=half_year(e['listing']), imported=token['imported'],
                             delisted=token['delisted'], raw=r, excess_btc=None if btc is None else r - btc,
                             excess_market=None if market is None else r - market))
    out = {}
    for h in HORIZONS:
        mine = [r for r in rows if r['h'] == h]
        out[h] = dict({k: stats([r[k] for r in mine]) for k in ('raw', 'excess_btc', 'excess_market')},
                      by_cohort={c: stats([r['excess_market'] for r in mine if r['cohort'] == c])
                                 for c in sorted({r['cohort'] for r in mine})},
                      by_imported_history={str(flag): stats([r['excess_market'] for r in mine if r['imported'] == flag])
                                           for flag in (True, False)},
                      by_delisted={str(flag): stats([r['excess_market'] for r in mine if r['delisted'] == flag])
                                   for flag in (True, False)})
    return out


def simulate_event(token, btc, token_funding, btc_funding, entry, cost_token, cost_btc):
    """Short the token and long BTC, notional 1 each, isolated at 1x, from the open of `entry` for HOLD_DAYS days.
    Returns the event (net in units of the leg notional) and its P&L by UTC day."""
    tok, hedge = defaultdict(float), defaultdict(float)
    p0, b0 = token['days'][entry].o, btc['days'][entry].o
    liquidation = p0*2/(1 + MAINTENANCE)
    tok[entry] -= cost_token
    hedge[entry] -= cost_btc
    mark, bmark = p0, b0
    end, exit_token, exit_btc, liquidated, delisted = entry + HOLD_DAYS*DAY, None, None, False, False
    for day in range(entry, end, DAY):
        bar = token['days'].get(day)
        if bar is None:                                          # delisted: the token leg exits at its last close
            delisted, exit_token, exit_btc = True, day, day
            break
        bbar = btc['days'][day]
        if bar.h >= liquidation:
            liquidated, exit_token, exit_btc = True, day, day + DAY
            hedge[day] += (bbar.c - bmark)/b0
            bmark = bbar.c
            break
        tok[day] += -(bar.c - mark)/p0
        hedge[day] += (bbar.c - bmark)/b0
        mark, bmark = bar.c, bbar.c
    if exit_token is None:
        exit_token = exit_btc = end
        price = price_at_open(token, end)
        tok[end] += -(price - mark)/p0
        mark = price
    hedge[exit_btc] += (btc['days'][exit_btc].o - bmark)/b0
    hedge[exit_btc] -= cost_btc
    if not liquidated:
        tok[exit_token] -= cost_token
    paid_token, missing_token = token_funding.between(entry, exit_token)
    paid_btc, missing_btc = btc_funding.between(entry, exit_btc)
    for h in range(entry + HOUR, exit_token + 1, HOUR):          # settlements in (entry, exit]: the short receives
        tok[h - h % DAY] += token_funding.between(h - 1, h)[0]
    for h in range(entry + HOUR, exit_btc + 1, HOUR):            # the long pays
        hedge[h - h % DAY] -= btc_funding.between(h - 1, h)[0]
    if liquidated:                                               # the whole margin is lost, funding and fees included
        tok[exit_token] += -1 - sum(tok.values())
    daily = defaultdict(float)
    for leg in (tok, hedge):
        for d, v in leg.items():
            daily[d] += v
    event = dict(name=token['name'], entry=entry, exit=exit_btc, net=sum(daily.values()), token_leg=sum(tok.values()),
                 btc_leg=sum(hedge.values()), token_funding=paid_token, btc_funding=-paid_btc,
                 btc_return=btc['days'][exit_btc].o/b0 - 1, liquidated=liquidated, delisted=delisted,
                 missing_funding_hours=max(missing_token, missing_btc))
    return event, daily


def bootstrap_p(nets_with_entry, draws=DRAWS, seed=SEED):
    """Listing months resampled with replacement: p = (1 + draws whose mean net per event <= 0) / (1 + draws)."""
    months = defaultdict(list)
    for entry, net in nets_with_entry:
        months[utc(entry).strftime('%Y-%m')].append(net)
    if not months:
        return None
    keys, rng, hits = sorted(months), random.Random(seed), 0
    for _ in range(draws):
        sample = [v for _ in keys for v in months[rng.choice(keys)]]
        hits += mean(sample) <= 0
    return (1 + hits)/(1 + draws)


def portfolio(daily, btc, results):
    """Daily P&L of all events summed (units of the leg notional), from the first entry to the last exit."""
    if not daily:
        return {}
    days = list(range(min(daily), max(daily) + DAY, DAY))
    values = [daily.get(d, 0.) for d in days]
    sd = pstdev(values)
    cumulative, peak, drawdown = 0., 0., 0.
    for v in values:
        cumulative += v
        peak, drawdown = max(peak, cumulative), max(drawdown, peak - cumulative)
    moves = [(daily.get(d, 0.), btc['days'][d].c/btc['days'][d - DAY].c - 1) for d in days
             if d in btc['days'] and d - DAY in btc['days']]
    mv, mx = mean(v for v, _ in moves), mean(m for _, m in moves)
    variance = sum((m - mx)**2 for _, m in moves)
    beta = sum((v - mv)*(m - mx) for v, m in moves)/variance if variance else None
    concurrent = max(sum(r['entry'] <= d < r['exit'] for r in results) for d in days)
    return dict(days=len(days), sharpe=mean(values)/sd*math.sqrt(365) if sd else 0.,
                max_drawdown_event_capitals=drawdown/2, worst_day_event_capitals=min(values)/2, beta_to_btc=beta,
                max_concurrent_events=concurrent)


def phase_b(evts, perps, token_rates, btc_rates, last_day):
    """The frozen rule on the given events, at both costs."""
    window = [e for e in evts if e['entry'] + HOLD_DAYS*DAY <= last_day]
    btc = perps[HEDGE]
    btc_funding = Funding(btc_rates, min((e['entry'] for e in window), default=0), last_day + DAY)
    out = {}
    for label, (cost_token, cost_btc) in COSTS.items():
        results, excluded, daily = [], {}, defaultdict(float)
        for e in window:
            funding = Funding(token_rates[e['name']], e['entry'], e['entry'] + (HOLD_DAYS + 1)*DAY)
            event, days = simulate_event(perps[e['name']], btc, funding, btc_funding, e['entry'], cost_token, cost_btc)
            if event['missing_funding_hours'] > MAX_MISSING_FUNDING_HOURS:
                excluded[e['name']] = event['missing_funding_hours']
                continue
            results.append(event)
            for d, v in days.items():
                daily[d] += v
        nets = sorted(r['net'] for r in results)
        out[label] = dict(events=len(results), excluded_missing_funding=excluded,
                          mean_net_pct=100*mean(nets) if nets else None,
                          median_net_pct=100*median(nets) if nets else None,
                          positive_share=sum(n > 0 for n in nets)/len(nets) if nets else None,
                          worst_net_pct=100*nets[0] if nets else None,
                          quantile_5_net_pct=100*nets[int(.05*len(nets))] if nets else None,
                          liquidations=sum(r['liquidated'] for r in results),
                          delisted_during_hold=sum(r['delisted'] for r in results),
                          token_funding_received_pct=100*sum(r['token_funding'] for r in results),
                          btc_funding_paid_pct=-100*sum(r['btc_funding'] for r in results),
                          btc_up_10_mean_net_pct=100*mean(up) if (up := [r['net'] for r in results
                                                                          if r['btc_return'] > .1]) else None,
                          bootstrap_p=bootstrap_p([(r['entry'], r['net']) for r in results]),
                          portfolio=portfolio(daily, btc, results), results=results)
    return out


def passes(result, p_limit):
    base, stress = result['BASE'], result['STRESS']
    return (base['events'] > 0 and base['mean_net_pct'] > 0 and stress['mean_net_pct'] > 0
            and base['bootstrap_p'] <= p_limit)


def load(candle_data, listing_data, hedge_data):
    manifest = json.loads((candle_data/'manifest.json').read_bytes())
    end_ms = manifest['summary']['end_ms']
    digest = hashlib.sha256((candle_data/'manifest.json').read_bytes()).hexdigest()
    listing = json.loads((listing_data/'manifest.json').read_bytes())['summary']
    hedge = json.loads((hedge_data/'manifest.json').read_bytes())['summary']
    problems = [f'{label} was not collected from this candle dataset' for label, s in (('listing funding', listing),
                                                                                       ('hedge funding', hedge))
                if s['candle_manifest_sha256'] != digest]
    problems += [f'{name}: conflicts' for name, s in manifest['summary']['perps'].items()
                 if s['candle_conflicts'] or s['funding_conflicts']]
    problems += [f'{name}: funding conflicts' for s in (listing, hedge) for name, p in s['perps'].items()
                 if p['funding_conflicts']]
    if problems:
        raise ValueError('data integrity refuses the study: ' + '; '.join(problems))
    universe = json.loads((candle_data/'meta_and_asset_ctxs.json').read_bytes())[0]['universe']
    perps = {a['name']: perp(a['name'], [r for r in json.loads((candle_data/'candles_1d'/f"{a['name']}.json").read_bytes())
                                         if r['T'] < end_ms], bool(a.get('isDelisted')))
             for a in universe}
    first_funding = {name: p['first_funding'] for name, p in listing['perps'].items() if p['first_funding']}
    token_rates = {name: json.loads((listing_data/'funding'/f'{name}.json').read_bytes()) for name in perps}
    btc_rates = json.loads((hedge_data/'funding'/f'{HEDGE}.json').read_bytes())
    return perps, first_funding, token_rates, btc_rates, perps[HEDGE]['bars'][-1].t


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ('--candles', '--listing-funding', '--hedge-funding', '--output'):
        parser.add_argument(flag, type=Path, required=True)
    args = parser.parse_args(argv)
    perps, first_funding, token_rates, btc_rates, last_day = load(args.candles, args.listing_funding,
                                                                  args.hedge_funding)
    evts, excluded = events(perps, first_funding)
    train = [e for e in evts if e['listing'] < SPLIT]
    holdout = [e for e in evts if e['listing'] >= SPLIT]
    report = dict(study='G4_L1_LISTINGS', last_day=last_day, excluded=excluded, train_events=len(train),
                  holdout_events=len(holdout), phase_a_train=phase_a(train, perps, last_day),
                  phase_b_train=phase_b(train, perps, token_rates, btc_rates, last_day))
    report['train_passes'] = passes(report['phase_b_train'], TRAIN_P)
    if report['train_passes']:
        report['phase_c_holdout'] = phase_b(holdout, perps, token_rates, btc_rates, last_day)
        report['holdout_passes'] = passes(report['phase_c_holdout'], HOLDOUT_P)
    args.output.write_text(json.dumps(report, indent=1), encoding='utf-8')
    print(f"events: TRAIN {len(train)}, HOLDOUT {len(holdout)}, excluded {len(excluded)}")
    for h, row in report['phase_a_train'].items():
        cells = '  '.join(f"{k} mean {row[k]['mean_pct']:+.1f}% median {row[k]['median_pct']:+.1f}% "
                          f"neg {row[k]['negative_share']:.0%}" for k in ('raw', 'excess_btc', 'excess_market')
                          if row[k]['events'])
        print(f"A TRAIN {h:2}d n={row['raw']['events']}: {cells}")
        print('   by cohort (excess market median): ' + ', '.join(f"{c} {s['median_pct']:+.1f}% ({s['events']})"
                                                                for c, s in row['by_cohort'].items() if s['events']))
    show = lambda m: (f"events {m['events']} mean {m['mean_net_pct']:+.2f}% median {m['median_net_pct']:+.2f}% "
                      f"win {m['positive_share']:.0%} worst {m['worst_net_pct']:+.1f}% q5 {m['quantile_5_net_pct']:+.1f}% "
                      f"liq {m['liquidations']} delisted {m['delisted_during_hold']} p {m['bootstrap_p']:.4f} "
                      f"Sharpe {m['portfolio']['sharpe']:+.2f} beta {m['portfolio']['beta_to_btc']:+.2f} "
                      f"maxDD {m['portfolio']['max_drawdown_event_capitals']:.2f} ev.cap "
                      f"conc {m['portfolio']['max_concurrent_events']}" if m['events'] else 'no events')
    for label in COSTS:
        print(f"B TRAIN {label:6}: {show(report['phase_b_train'][label])}")
    if not report['train_passes']:
        print('G4-L1 ELIMINATED ON TRAIN: the holdout is not read')
        return
    for label in COSTS:
        print(f"C HOLDOUT {label:6}: {show(report['phase_c_holdout'][label])}")
    print('G4-L1 PASSES THE HOLDOUT: perp support and a Paper forward test are next' if report['holdout_passes']
          else 'G4-L1 ELIMINATED ON THE HOLDOUT')


if __name__ == '__main__':
    main()
