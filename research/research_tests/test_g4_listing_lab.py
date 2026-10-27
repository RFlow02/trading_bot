"""G4-L1 lab: listing day and exclusions, event-study returns, the frozen short/long-BTC rule (exit, liquidation,
delisting, funding), the month bootstrap and the decision rule."""
import unittest

from research.research_files import g4_listing_lab as g4
from research.research_files.g3_trend_lab import Funding

DAY, HOUR = g4.DAY, g4.HOUR
L = g4.SPLIT + 10*DAY                     # a listing day after both pre-registered dates
E = L + DAY


def rows(start, closes, traded_from=None, high=None):
    """1d candles opening at the previous close (the first at its own close)."""
    out, prev = [], closes[0]
    for i, c in enumerate(closes):
        t = start + i*DAY
        out.append(dict(t=t, T=t + DAY - 1, o=str(prev), h=str(high.get(i, max(prev, c)) if high else max(prev, c)),
                        l=str(min(prev, c)), c=str(c), v='1', n=0 if traded_from is not None and t < traded_from else 1))
        prev = c
    return out


def flat(name, start, days, price=100., **kwargs):
    return g4.perp(name, rows(start, [price]*days), **kwargs)


NONE = Funding([], E, E + 20*DAY)


class EventTests(unittest.TestCase):
    def test_listing_is_the_first_traded_day_and_exclusions_are_applied(self):
        perps = dict(NEW=g4.perp('NEW', rows(L - 30*DAY, [1.]*40, traded_from=L)),
                     OLD=flat('OLD', g4.FIRST_LISTING - 5*DAY, 10),
                     POL=flat('POL', L, 10), LATE=flat('LATE', L, 10), FRESH=flat('FRESH', L, 10))
        self.assertEqual((perps['NEW']['listing'], perps['NEW']['imported'], perps['FRESH']['imported']),
                         (L, True, False))
        funded = dict(NEW=L + DAY + 5, OLD=g4.FIRST_LISTING, POL=L, LATE=L + 2*DAY, FRESH=L + 3*HOUR)
        evts, excluded = g4.events(perps, funded)
        self.assertEqual([(e['name'], e['entry']) for e in evts], [('FRESH', E), ('NEW', E)])
        self.assertEqual(excluded, dict(OLD='listed before the hourly funding archive',
                                        POL='renamed or migrated token',
                                        LATE='first funding not on the listing day or the next'))


class PhaseATests(unittest.TestCase):
    def test_returns_against_btc_and_established_market_with_delisting(self):
        perps = dict(BTC=g4.perp('BTC', rows(L - 200*DAY, [100.]*200 + [100., 100., 110., 110.] + [110.]*40)),
                     EST=g4.perp('EST', rows(L - 200*DAY, [50.]*200 + [50., 50., 40., 40.] + [40.]*40)),
                     YOUNG=g4.perp('YOUNG', rows(L - 10*DAY, [1.]*54)),
                     TOK=g4.perp('TOK', rows(L, [10., 10., 8., 7.]), delisted=True))
        self.assertEqual(g4.price_at_open(perps['TOK'], E + 10*DAY), 7.)            # delisted: its last close
        self.assertIsNone(g4.price_at_open(perps['YOUNG'], L - 20*DAY))
        self.assertAlmostEqual(g4.market_return(perps, 'TOK', E, E + 3*DAY), (.1 - .2)/2)  # YOUNG not established
        out = g4.phase_a([dict(name='TOK', listing=L, entry=E)], perps, L + 40*DAY)
        self.assertAlmostEqual(out[3]['raw']['mean_pct'], -30.)
        self.assertAlmostEqual(out[3]['excess_btc']['mean_pct'], -40.)
        self.assertAlmostEqual(out[3]['excess_market']['mean_pct'], -25.)
        self.assertEqual(out[30]['raw']['events'], 1)
        self.assertEqual(g4.phase_a([dict(name='TOK', listing=L, entry=E)], perps, E + 5*DAY)[7]['raw'], dict(events=0))


class SimulateTests(unittest.TestCase):
    btc = g4.perp('BTC', rows(L, [100.]*2 + [110.]*30))

    def test_held_to_the_exit_open_with_costs_and_funding(self):
        token = g4.perp('TOK', rows(L, [10.]*2 + [9.]*30))
        funding = Funding([dict(time=E + k*HOUR + 7, fundingRate='0.0001') for k in range(1, 20*24)], E, E + 15*DAY)
        btc_funding = Funding([dict(time=E + k*HOUR + 7, fundingRate='0.00002') for k in range(1, 20*24)], E,
                              E + 15*DAY)
        event, daily = g4.simulate_event(token, self.btc, funding, btc_funding, E, .001, .0005)
        hours = g4.HOLD_DAYS*24
        expected = .1 + .1 - 2*.001 - 2*.0005 + hours*.0001 - hours*.00002
        self.assertAlmostEqual(event['net'], expected)
        self.assertAlmostEqual(sum(daily.values()), expected)
        self.assertEqual((event['exit'], event['liquidated'], event['delisted'], event['missing_funding_hours']),
                         (E + g4.HOLD_DAYS*DAY, False, False, 0))
        self.assertAlmostEqual(event['btc_return'], .1)

    def test_a_squeeze_through_the_liquidation_price_loses_the_whole_margin(self):
        closes = [10.]*2 + [12., 16., 16.] + [16.]*30
        liquidation = 10*2/(1 + g4.MAINTENANCE)                                      # 17.14
        token = g4.perp('TOK', rows(L, closes, high={4: 17.}))
        event, _ = g4.simulate_event(token, self.btc, NONE, NONE, E, .001, .0005)
        self.assertFalse(event['liquidated'])                                        # 17 < 17.14
        token = g4.perp('TOK', rows(L, closes, high={4: liquidation}))
        event, daily = g4.simulate_event(token, self.btc, NONE, NONE, E, .001, .0005)
        self.assertTrue(event['liquidated'])
        self.assertAlmostEqual(event['token_leg'], -1.)
        self.assertEqual(event['exit'], L + 5*DAY)                                   # BTC exits at the next open
        self.assertAlmostEqual(event['net'], -1. + .1 - 2*.0005)
        self.assertAlmostEqual(sum(daily.values()), event['net'])

    def test_a_delisted_token_exits_at_its_last_close(self):
        token = g4.perp('TOK', rows(L, [10., 10., 8., 6.]), delisted=True)
        event, _ = g4.simulate_event(token, self.btc, NONE, NONE, E, 0., 0.)
        self.assertEqual((event['delisted'], event['exit']), (True, L + 4*DAY))
        self.assertAlmostEqual(event['net'], .4 + .1)
        self.assertEqual(event['missing_funding_hours'], 3*24)                       # counted, never silently zero


class DecisionTests(unittest.TestCase):
    def test_month_bootstrap_and_the_rule(self):
        good = [(E + i*31*DAY, .01) for i in range(5)]
        self.assertEqual(g4.bootstrap_p(good, draws=10), 1/11)
        self.assertEqual(g4.bootstrap_p([(E, -.01)], draws=10), 1.)
        result = lambda base, stress, p: dict(BASE=dict(events=3, mean_net_pct=base, bootstrap_p=p),
                                              STRESS=dict(mean_net_pct=stress))
        self.assertTrue(g4.passes(result(1., .1, .05), g4.TRAIN_P))
        self.assertFalse(g4.passes(result(1., -.1, .01), g4.TRAIN_P))
        self.assertFalse(g4.passes(result(1., .1, .06), g4.TRAIN_P))
        self.assertTrue(g4.passes(result(1., .1, .1), g4.HOLDOUT_P))


if __name__ == '__main__':
    unittest.main()
