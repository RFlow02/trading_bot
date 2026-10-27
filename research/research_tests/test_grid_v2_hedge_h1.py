"""Hedge amendment H1: perp candidates and price match, the hedged day arithmetic, ranking, screen and collector."""
import json
from pathlib import Path
import tempfile
import unittest

from research.research_files import hyperliquid_perp_data as perp_data
from research.research_files import hyperliquid_public_data as hl
from research.research_files.grid_strategy_lab import Bar
from research.research_files.grid_v2_hedge_h1 import (HOUR, choose_perp, hedge_day, rank_days, summarize, unhedged_day,
                                                      verdict)

T0 = 1_790_000_000_000 - 1_790_000_000_000 % 86_400_000


def bars(n, minutes=15, close=100.):
    return [Bar(T0 + i*minutes*60_000, close, close, close, close, 1.) for i in range(n)]


def campaign(bases3=3.):
    curve, bases = [None]*8, [None]*8
    curve[3], curve[7], bases[3], bases[7] = 1040., 1020., bases3, 4.
    return dict(curve=curve, bases=bases)


MARKS = {T0: 100., T0 + HOUR: 110., T0 + 2*HOUR: 105.}
RATES = {T0 + HOUR: .0001, T0 + 2*HOUR: -.0002}


class HedgeDayTests(unittest.TestCase):
    def test_day_hedge_holds_half_the_capital_short_and_pays_fees_and_funding(self):
        r = hedge_day(bars(8), 15, campaign(), 0, 8, MARKS, RATES, 'DAY')
        # short 5 at 100: -5*10 then +5*5; fees 4.5 bp on 500 and 525; funding 5*110*1bp - 5*105*2bp
        self.assertAlmostEqual(r['net'], 100*((1020 - 25 - .46125 - .05)/1000 - 1))
        self.assertAlmostEqual(r['fees'], .046125)
        self.assertAlmostEqual(r['funding'], -.005)
        self.assertAlmostEqual(r['drawdown'], 100*(1 - (1040 - 50 - .225 + .055)/1000))

    def test_hour_hedge_resets_the_short_to_the_base_held_on_each_hour(self):
        r = hedge_day(bars(8), 15, campaign(bases3=3.), 0, 8, MARKS, RATES, 'HOUR')
        self.assertAlmostEqual(r['net'], 100*((1020 - 35 - .46575 - .008)/1000 - 1))
        self.assertAlmostEqual(r['fees'], .046575)
        self.assertAlmostEqual(r['drawdown'], 100*(1 - (1020 - 35 - .46575 - .008)/1000))

    def test_a_missing_mark_rate_or_hour_bar_skips_the_day(self):
        self.assertIsNone(hedge_day(bars(8), 15, campaign(), 0, 8, MARKS, {T0 + HOUR: .0001}, 'DAY'))
        self.assertIsNone(hedge_day(bars(8), 15, campaign(), 0, 8, {T0: 100.}, RATES, 'DAY'))
        gap = bars(8)
        gap[3] = Bar(gap[3].t - 60_000, 100., 100., 100., 100., 1.)
        self.assertIsNone(hedge_day(gap, 15, campaign(), 0, 8, MARKS, RATES, 'DAY'))

    def test_unhedged_day_uses_the_same_hourly_marks(self):
        r = unhedged_day(bars(8), 15, campaign(), 0, 8)
        self.assertAlmostEqual(r['net'], 2.)
        self.assertAlmostEqual(r['drawdown'], 100*(1 - 1020/1040))


class MatchTests(unittest.TestCase):
    def test_candidates_strip_one_bridge_prefix_or_digit_suffix(self):
        self.assertEqual(perp_data.candidates('UBTC'), ['UBTC', 'BTC'])
        self.assertEqual(perp_data.candidates('XMR1'), ['XMR1', 'XMR'])
        self.assertEqual(perp_data.candidates('UFART'), ['UFART', 'FART', 'FARTCOIN'])
        self.assertEqual(perp_data.candidates('DRV'), ['DRV'])

    def test_the_first_candidate_whose_price_tracks_the_spot_pair_is_chosen(self):
        spot = bars(100, minutes=60)
        candle = lambda b, c: dict(t=b.t, c=str(c))
        perps = {'UBTC': [candle(b, 50.) for b in spot], 'BTC': [candle(b, 100.5) for b in spot]}
        name, tried = choose_perp(spot, 'UBTC', perps, T0, T0 + 100*HOUR)
        self.assertEqual(name, 'BTC')
        self.assertAlmostEqual(tried['BTC']['median'], .005)
        sparse = {'BTC': [candle(b, 100.) for b in spot[::2]]}
        self.assertEqual(choose_perp(spot, 'UBTC', sparse, T0, T0 + 100*HOUR)[0], None)    # coverage 50%


def day(cycles, net, hedged):
    h = None if hedged is None else {m: dict(net=hedged, drawdown=1., fees=.05, funding=.01) for m in ('DAY', 'HOUR')}
    return dict(notional=1e6, cycles=cycles, net=net, alpha=net + 1, drawdown=2., hedged=h)


class RankTests(unittest.TestCase):
    def test_live_rule_and_hedgeable_top_three_are_ranked_separately(self):
        rows = {'A': {1: day(9., -3., None)}, 'B': {1: day(8., 1., .5)}, 'C': {1: day(7., 2., .1)},
                'D': {1: day(6., 3., -.3)}, 'E': {1: dict(day(99., 9., 9.), notional=1.)}}
        r = rank_days(rows)[1]
        self.assertEqual((r['eligible'], r['hedgeable'], r['live_top_hedgeable']), (4, 3, 2))
        self.assertAlmostEqual(r['live']['net'], 0.)
        self.assertAlmostEqual(r['unhedged']['net'], 2.)
        self.assertAlmostEqual(r['DAY']['net'], .1)
        s = summarize(rank_days(rows))
        self.assertAlmostEqual(s['live_picks_hedgeable_share'], 2/3)
        self.assertAlmostEqual(s['rules']['HOUR']['mean_net_on_grid_and_margin'], .1/1.375)

    def test_screen_needs_mean_and_median_on_15m_and_mean_on_5m(self):
        rule = lambda mean_net, median_net: dict(mean_net=mean_net, median_net=median_net)
        good = dict(rules=dict(DAY=rule(.1, .1), HOUR=rule(.1, -.1)))
        self.assertEqual(verdict(good, dict(rules=dict(DAY=rule(.1, -1.), HOUR=rule(1., 1.)))), ['DAY'])
        self.assertEqual(verdict(good, dict(rules=dict(DAY=rule(-.1, 1.), HOUR=None))), [])


class PerpTransport:
    def __init__(self):
        self.bodies = []

    def post(self, url, payload, timeout=30):
        body = json.loads(payload)
        self.bodies.append(body)
        if body['type'] == 'meta':
            return 200, json.dumps(dict(universe=[dict(name='BTC', szDecimals=5)])).encode()
        if body['type'] == 'fundingHistory':
            start = -(-body['startTime']//HOUR)*HOUR
            times = list(range(start, body['endTime'], HOUR))[:perp_data.FUNDING_PAGE]
            return 200, json.dumps([dict(coin=body['coin'], fundingRate='0.00001', premium='0', time=t + 7)
                                    for t in times]).encode()
        req = body['req']
        times = list(range(-(-req['startTime']//HOUR)*HOUR, req['endTime'], HOUR))[:hl.PAGE_ITEMS]
        return 200, json.dumps([dict(t=t, T=t + HOUR - 1, s=req['coin'], i='1h', o='1', c='1', h='1', l='1', v='1',
                                     n=1) for t in times]).encode()


class CollectorTests(unittest.TestCase):
    def test_collect_maps_candidates_to_listed_perps_and_pages_funding(self):
        with tempfile.TemporaryDirectory() as tmp:
            spot = Path(tmp)/'spot'
            (spot/'candles').mkdir(parents=True)
            (spot/'manifest.json').write_text(json.dumps(dict(summary=dict(end_ms=T0))))
            (spot/'universe.json').write_text(json.dumps([dict(coin='@142', pair_index=142, base='UBTC'),
                                                          dict(coin='@700', pair_index=700, base='DRV')]))
            for index in (142, 700):
                (spot/'candles'/f'{index}_1h.json').write_text(json.dumps([dict(t=T0 - 900*HOUR)]))
            transport = PerpTransport()
            manifest = perp_data.collect(Path(tmp)/'out', spot, transport=transport, now_ms=T0,
                                         pacer=hl.Pacer(clock=lambda: 0., sleep=lambda s: None))
            out = Path(tmp)/'out'
            self.assertEqual(json.loads((out/'candidates.json').read_bytes()), {'@142': ['BTC'], '@700': []})
            self.assertEqual(manifest['summary']['perps']['BTC']['funding'], 900)
            self.assertEqual(sum(b['type'] == 'fundingHistory' for b in transport.bodies), 3)
            self.assertEqual({b['type'] for b in transport.bodies}, {'meta', 'candleSnapshot', 'fundingHistory'})
            self.assertEqual(manifest['orders'], 0)
            self.assertIn('funding/BTC.json', manifest['files'])
        with self.assertRaisesRegex(ValueError, 'not an allowed public'):
            hl.PublicInfoClient(PerpTransport(), hl.Pacer(), [], perp_data.PERP_TYPES).query(dict(type='userFills'))
        self.assertEqual(hl.request_weight(dict(type='fundingHistory'), 500), 45)


if __name__ == '__main__':
    unittest.main()
