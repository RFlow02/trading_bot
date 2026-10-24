"""G2 adaptive grid policy: spacing, levels, inventory cap and ask modes (pure, deterministic)."""
import math
import unittest

from quote_engine.quote_files.adaptive_grid import (
    G2Config, Lot, desired_orders, grid_spacing, hourly_sigma, seed_lots,
)


def orders(config, **state):
    values = dict(anchor=100., reference=100., spacing=.01, quote=1000., base=0., lots=[], lot_notional=1000/config.levels)
    values.update(state)
    return desired_orders(config, **values)


class AdaptiveGridTests(unittest.TestCase):
    def test_hourly_sigma_needs_a_full_day_and_measures_log_returns(self):
        self.assertIsNone(hourly_sigma([100.]*(288 + 11), 5))
        self.assertEqual(hourly_sigma([100.]*(288 + 12), 5), 0.)
        closes = [100*math.exp(.001*(i % 2)) for i in range(300)]      # 1h returns over 12 bars of an alternating path
        self.assertGreaterEqual(hourly_sigma(closes, 5), 0.)

    def test_spacing_scales_with_volatility_above_the_fee_floor(self):
        config = G2Config(k=2)
        self.assertIsNone(grid_spacing(config, None))
        self.assertEqual(grid_spacing(config, .0005), .002)               # floor: 2.5x the maker round trip
        self.assertAlmostEqual(grid_spacing(config, .006), .012)

    def test_bids_are_near_few_levels_below_the_reference(self):
        bids, asks = orders(G2Config(levels=3))
        self.assertEqual([(j, round(p, 6)) for j, p, _ in bids], [(1, 99.), (2, 98.), (3, 97.)])
        self.assertTrue(all(math.isclose(a, 1000/3) for _, _, a in bids))
        self.assertEqual(asks, [])

    def test_inventory_cap_limits_new_bids(self):
        config = G2Config(levels=3, inventory_cap=.5)
        bids, _ = orders(config, quote=600., base=4.)          # equity 1000, inventory 400, room 100 under the cap
        self.assertEqual(sum(a for _, _, a in bids), 100.)
        bids, _ = orders(config, quote=500., base=5.)          # inventory already at the cap
        self.assertEqual(bids, [])

    def test_lot_tp_sells_each_lot_above_its_cost_and_blocks_its_level(self):
        lots = [Lot(1, .5, 101.), Lot(2, .5, 99.5)]
        bids, asks = orders(G2Config(levels=3), base=1., quote=900., lots=lots, reference=100.)
        self.assertEqual(asks, [(1, 101., .5)])                 # 99.5 is not above the reference: no maker ask
        self.assertEqual([j for j, _, _ in bids], [3])

    def test_anchor_asks_split_base_over_the_ladder(self):
        _, asks = orders(G2Config(levels=3, asks='ANCHOR'), base=3., quote=700.)
        self.assertEqual([(j, round(p, 6), q) for j, p, q in asks], [(1, 101., 1.), (2, 102., 1.), (3, 103., 1.)])

    def test_minimum_notional_and_seed_lots(self):
        bids, _ = orders(G2Config(levels=3), quote=15.)
        self.assertEqual([round(a, 6) for _, _, a in bids], [15.])
        seeded = seed_lots(G2Config(levels=3, start_base=.5), 6., 100., .01)
        self.assertEqual([(lot.level, lot.quantity, round(lot.target, 6)) for lot in seeded],
                         [(-1, 2., 101.), (-2, 2., 102.), (-3, 2., 103.)])

    def test_trend_rules_change_only_bids(self):
        lots = [Lot(1, .5, 101.)]
        plain = orders(G2Config(levels=3), lots=lots, base=.5, quote=950.)
        self.assertEqual(orders(G2Config(levels=3), lots=lots, base=.5, quote=950., trend=-5.), plain)  # NONE ignores it
        paused = orders(G2Config(levels=3, trend='PAUSE', trend_strength=1.), lots=lots, base=.5, quote=950., trend=-1.5)
        self.assertEqual(paused, ([], plain[1]))                                  # no bid, the lot still sells
        self.assertEqual(orders(G2Config(levels=3, trend='PAUSE', trend_strength=1.), lots=lots, base=.5, quote=950.,
                                trend=-.5), plain)
        widened, asks = orders(G2Config(levels=3, trend='WIDEN', trend_strength=2.), trend=-.5)
        self.assertEqual([round(p, 6) for _, p, _ in widened], [98.5, 97., 95.5])      # 1.5x spacing
        capped, _ = orders(G2Config(levels=3, trend='WIDEN', trend_strength=2.), trend=-9.)
        self.assertEqual([round(p, 6) for _, p, _ in capped], [98., 96., 94.])           # at most 2x
        self.assertEqual(orders(G2Config(levels=3, trend='WIDEN', trend_strength=2.), trend=.7)[0],
                         orders(G2Config(levels=3))[0])                                   # rises change nothing

    def test_hysteresis_keeps_a_resting_bid_within_a_fraction_of_the_spacing(self):
        from quote_engine.quote_files.adaptive_grid import keep_resting
        config = G2Config(hysteresis=.25)
        self.assertTrue(keep_resting(config, 99.8, 99.6, .01))         # 20 bp move < 0.25 x 100 bp
        self.assertFalse(keep_resting(config, 99.0, 99.6, .01))        # 60 bp move: replace
        self.assertFalse(keep_resting(config, 99.8, None, .01))        # nothing resting at that level
        self.assertFalse(keep_resting(G2Config(), 99.8, 99.79, .01))   # h = 0: always the newly desired price
        self.assertIn('_H0.25', config.name)
        self.assertEqual(G2Config().name, G2Config(hysteresis=0.).name)

    def test_spread_sizing_covers_every_open_level_with_the_room_under_the_cap(self):
        fixed, _ = orders(G2Config(levels=6, inventory_cap=.75), quote=500., base=5.)       # room 250 (equity 1000)
        spread, _ = orders(G2Config(levels=6, inventory_cap=.75, lot_sizing='SPREAD'), quote=500., base=5.)
        self.assertEqual([round(a, 2) for _, _, a in fixed], [166.67, 83.33])
        self.assertEqual(len(spread), 6)
        self.assertAlmostEqual(sum(a for _, _, a in spread), 250.)
        thin, _ = orders(G2Config(levels=6, inventory_cap=.75, lot_sizing='SPREAD'), quote=275., base=7.25)  # room 25
        self.assertEqual([round(a, 2) for _, _, a in thin], [10.0, 10.0])                  # 25/6 < 10: nearest levels at 10
        self.assertIn('_SPREAD', G2Config(lot_sizing='SPREAD').name)

    def test_taper_weights_the_room_toward_the_nearest_level(self):
        taper, _ = orders(G2Config(levels=6, inventory_cap=.75, lot_sizing='TAPER'), quote=500., base=5.)   # room 250
        self.assertEqual([round(a, 2) for _, _, a in taper], [71.43, 59.52, 47.62, 35.71, 23.81, 11.9])
        self.assertAlmostEqual(sum(a for _, _, a in taper), 250.)
        thin, _ = orders(G2Config(levels=6, inventory_cap=.75, lot_sizing='TAPER'), quote=275., base=7.25)  # room 25
        self.assertEqual([round(a, 2) for _, _, a in thin], [10.0, 10.0])
        fixed = orders(G2Config(levels=6, inventory_cap=.75), quote=500., base=5.)[0]
        self.assertEqual([round(a, 2) for _, _, a in fixed], [166.67, 83.33])      # FIXED unchanged
        self.assertIn('_TAPER', G2Config(lot_sizing='TAPER').name)

    def test_vol_lots_scale_inversely_with_spacing_within_half_and_double(self):
        vol = G2Config(levels=6, lot_sizing='VOL', vol_reference=.01)
        calm, _ = orders(vol, spacing=.005)                               # 2x the reference lot, capped at double
        self.assertEqual([round(a, 2) for _, _, a in calm], [333.33, 333.33, 333.33])
        wild, _ = orders(vol, spacing=.04)                                # 0.25x, floored at half
        self.assertEqual([round(a, 2) for _, _, a in wild], [83.33]*6)
        mid, _ = orders(vol, spacing=.0125)                               # 0.8x
        self.assertEqual([round(a, 2) for _, _, a in mid][:2], [133.33, 133.33])
        same, _ = orders(vol, spacing=.01)
        self.assertEqual(same, orders(G2Config(levels=6), spacing=.01)[0])   # at the reference VOL is FIXED
        widened, _ = orders(G2Config(levels=6, lot_sizing='VOL', vol_reference=.01, trend='WIDEN', trend_strength=2.),
                            spacing=.01, trend=-3.)
        self.assertEqual({round(a, 2) for _, _, a in widened}, {166.67})   # WIDEN moves prices, not the lot
        self.assertEqual(vol.name[-8:], '_VOL0.01')

    def test_unsellable_lot_does_not_block_its_level(self):
        dust, sellable = [Lot(1, .05, 101.)], [Lot(1, .5, 101.)]                             # 5 vs 50 USDC
        self.assertIn(1, [j for j, _, _ in orders(G2Config(levels=3), lots=dust, base=.05, quote=995.)[0]])
        self.assertNotIn(1, [j for j, _, _ in orders(G2Config(levels=3), lots=sellable, base=.5, quote=950.)[0]])

    def test_invalid_configs_are_refused(self):
        for bad in (dict(anchor='MID'), dict(asks='TP'), dict(levels=0), dict(inventory_cap=0.),
                    dict(start_base=.6, inventory_cap=.5), dict(k=0.), dict(trend='STOP'),
                    dict(trend='PAUSE'), dict(trend='WIDEN', trend_strength=.5), dict(trend_strength=1.),
                    dict(hysteresis=1.), dict(hysteresis=-.1), dict(lot_sizing='ALL'),
                    dict(lot_sizing='VOL'), dict(lot_sizing='VOL', vol_reference=-.01), dict(vol_reference=.01)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                G2Config(**bad)


if __name__ == '__main__':
    unittest.main()
