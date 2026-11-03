"""Trend T1 (docs/TREND_T1/PREREGISTRATION.md): signal, execution, funding, missing days, verdict and the collector."""
import json
from pathlib import Path
import tempfile
import unittest

from research.research_files import hyperliquid_daily_perp_data as daily
from research.research_files import hyperliquid_public_data as hl
from research.research_files import trend_t1 as t1
from research.research_files.grid_v2_hedge_h1 import HOUR

DAY = daily.DAY_MS
T0 = 1_700_006_400_000 - 1_700_006_400_000 % DAY


def series(prices, rate=0.):
    """One coin: candles opening at the previous close, and the same hourly funding rate every hour."""
    candles = {T0 + i*DAY: (prices[i - 1] if i else p, p) for i, p in enumerate(prices)}
    return dict(candles=candles, rates={T0 + h*HOUR: rate for h in range(len(prices)*24)})


def grid(prices):
    return {T0 + i*DAY: p for i, p in enumerate(prices)}


class SignalTests(unittest.TestCase):
    def test_the_signal_is_the_mean_sign_of_the_lookbacks_scaled_to_the_volatility_target(self):
        rising = [100*1.001**i for i in range(200)]
        self.assertEqual(t1.target_weight(grid(rising), T0 + 199*DAY), 1.)           # sigma 0: capped at 1
        steep = [100*1.01**i for i in range(180)]
        dip = steep + [steep[-1]*.99**(i + 1) for i in range(20)]                     # down 20 d, up 60 and 120 d
        self.assertAlmostEqual(t1.target_weight(grid(dip), T0 + 199*DAY, scaled=False), 1/3)
        wild = [100*(1.1 if i % 2 else 1.) * 1.002**i for i in range(200)]           # +-10% days: sigma ~ 1.8
        weight = t1.target_weight(grid(wild), T0 + 199*DAY)
        self.assertGreater(weight, 0.)
        self.assertLess(weight, .3)
        self.assertEqual(t1.target_weight(grid([100.]*200), T0 + 199*DAY), 0.)       # sign(0) = 0: flat

    def test_the_window_starts_after_150_closes_of_every_coin(self):
        market = dict(A=series([100.]*300), B=series([100.]*250))
        del market['B']['candles'][T0]
        days = t1.window(market)
        self.assertEqual(days[0], T0 + 151*DAY)
        self.assertEqual(days[-1], T0 + 249*DAY)


class SimulationTests(unittest.TestCase):
    def test_a_rising_market_is_held_long_once_and_a_falling_one_short(self):
        prices = [100*1.01**i for i in range(300)]
        up = dict(A=series(prices), B=series(prices))                               # each coin is half the equity
        run = t1.simulate(up, t1.window(up))
        self.assertEqual(run['trades'], 2)                                         # the band keeps the positions
        self.assertGreater(run['long'], 0.)
        self.assertEqual(run['short'], 0.)
        self.assertAlmostEqual(run['fees'], t1.CAPITAL*(t1.PERP_TAKER_FEE + t1.SLIPPAGE))
        down = dict(A=series([100*.99**i for i in range(300)]))
        run = t1.simulate(down, t1.window(down))
        self.assertGreater(run['short'], 0.)
        self.assertEqual(run['long'], 0.)
        self.assertGreater(run['equity'][-1], t1.CAPITAL)

    def test_a_long_pays_positive_funding_and_a_short_receives_it(self):
        for prices, side in (([100*1.01**i for i in range(200)], -1), ([100*.99**i for i in range(200)], 1)):
            market = dict(A=series(prices, rate=.0001))
            run = t1.simulate(market, t1.window(market))
            self.assertEqual(run['funding'] > 0, side > 0)

    def test_a_reversal_flips_the_position_and_costs_follow_the_traded_notional(self):
        prices = [100*1.01**i for i in range(200)] + [100*1.01**199*.98**i for i in range(1, 150)]
        market = dict(A=series(prices))
        run = t1.simulate(market, t1.window(market))
        self.assertGreater(run['short'], 0.)
        self.assertGreater(run['trades'], 2)
        self.assertGreater(t1.simulate(market, t1.window(market), cost=2.)['fees'], run['fees'])

    def test_a_missing_day_is_not_traded_and_is_marked_at_the_last_close(self):
        market = dict(A=series([100*1.01**i for i in range(200)], rate=0.))
        days = t1.window(market)
        missing = days[10]
        del market['A']['candles'][missing]
        run = t1.simulate(market, days)
        self.assertEqual(run['missing_days'], 1)
        self.assertEqual(run['returns'][10], 0.)
        self.assertGreater(run['returns'][11], 0.)                                  # the next day's gap is marked


class VerdictTests(unittest.TestCase):
    def test_all_three_conditions_are_required(self):
        steady = [.002, -.001]*200
        self.assertTrue(t1.verdict(steady)['passes'])
        bad_second_half = steady[:200] + [-.002, .001]*100
        result = t1.verdict(bad_second_half)
        self.assertFalse(result['passes'])
        self.assertEqual(result['checks'], dict(sharpe_at_least_min=False, total_positive=False,
                                                first_half_positive=True, second_half_positive=False))
        noisy = [.02, -.0195]*200                                                     # positive but Sharpe < 0.5
        self.assertEqual(t1.verdict(noisy)['checks']['sharpe_at_least_min'], False)
        self.assertFalse(t1.verdict(noisy)['passes'])

    def test_the_screen_reads_a_dataset_and_reports_the_registered_parts(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)/'data'
            (data/'candles').mkdir(parents=True)
            (data/'funding').mkdir()
            for coin, step in (('BTC', 1.004), ('ETH', .997)):
                prices = [100*step**i*(1.02 if i % 3 else 1.) for i in range(400)]
                rows = [dict(t=T0 + i*DAY, o=str(prices[i - 1] if i else p), c=str(p), n=0 if i < 20 else 5)
                        for i, p in enumerate(prices)]                               # A1: 20 days without trades
                (data/'candles'/f'{coin}_1d.json').write_text(json.dumps(rows))
                (data/'funding'/f'{coin}.json').write_text(json.dumps(
                    [dict(coin=coin, fundingRate='0.00001', premium='0', time=T0 + h*HOUR + 7) for h in range(400*24)]))
            (data/'manifest.json').write_text('{}')
            t1.main(['--data', str(data), '--output', str(Path(folder)/'out.json')])
            result = json.loads((Path(folder)/'out.json').read_bytes())
        self.assertEqual(result['window']['days'], 230)                                 # 150 traded days of warmup
        self.assertEqual(set(result['verdict']['checks']), {'sharpe_at_least_min', 'total_positive',
                                                            'first_half_positive', 'second_half_positive'})
        self.assertEqual(set(result['descriptive_variants']), {'lookback_20_only', 'lookback_60_only',
                                                               'lookback_120_only', 'costs_x2', 'no_volatility_scaling'})
        self.assertIsNone(result['least_seen_from_2026_06_01'])                       # synthetic days are 2023


class DailyTransport:
    def __init__(self):
        self.bodies = []

    def post(self, url, payload, timeout=30):
        body = json.loads(payload)
        self.bodies.append(body)
        if body['type'] == 'fundingHistory':
            start = -(-body['startTime']//HOUR)*HOUR
            times = list(range(start, body['endTime'], HOUR))[:daily.FUNDING_PAGE]
            return 200, json.dumps([dict(coin=body['coin'], fundingRate='0.00001', premium='0', time=t + 7)
                                    for t in times]).encode()
        req = body['req']
        first = max(req['startTime'], T0) - max(req['startTime'], T0) % DAY
        times = list(range(first, req['endTime'], DAY))                            # includes today's open candle
        return 200, json.dumps([dict(t=t, T=t + DAY - 1, s=req['coin'], i='1d', o='1', c='1', h='1', l='1', v='1',
                                     n=1) for t in times]).encode()


class CollectorTests(unittest.TestCase):
    def test_collect_keeps_closed_days_and_pages_funding(self):
        with tempfile.TemporaryDirectory() as folder:
            transport = DailyTransport()
            now = T0 + 30*DAY + 5*HOUR
            manifest = daily.collect(Path(folder)/'out', transport=transport, now_ms=now,
                                     pacer=hl.Pacer(clock=lambda: 0., sleep=lambda s: None))
            candles = json.loads((Path(folder)/'out'/'candles'/'BTC_1d.json').read_bytes())
        self.assertEqual(len(candles), 30)                                         # today's open day is dropped
        self.assertEqual(candles[-1]['t'], T0 + 29*DAY)
        self.assertEqual(manifest['summary']['perps']['ETH']['funding'], 30*24)
        self.assertEqual(manifest['summary']['perps']['BTC']['missing_days'], 0)
        self.assertEqual({b['type'] for b in transport.bodies}, {'candleSnapshot', 'fundingHistory'})
        self.assertEqual(sum(b['type'] == 'fundingHistory' for b in transport.bodies), 2*3)  # 500 + 220 + an empty page
        self.assertEqual((manifest['orders'], manifest['signing'], manifest['account']), (0, False, None))
        self.assertIn('funding/ETH.json', manifest['files'])


if __name__ == '__main__':
    unittest.main()
