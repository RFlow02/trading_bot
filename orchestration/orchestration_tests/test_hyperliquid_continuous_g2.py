"""G2 on the continuous campaign: seeded start, lot-owned round trips, cap, exposure alpha, replay, selection."""
from decimal import Decimal as D
from pathlib import Path
import tempfile
import unittest

from orchestration.hyperliquid_continuous import ContinuousCampaign
from orchestration.hyperliquid_policy import CampaignConfig
from orchestration.orchestration_tests.hyperliquid_fixture import WALL, header
from orchestration.orchestration_tests.test_hyperliquid_continuous import continuous_header, stream
from replay.replay_files.hyperliquid_campaign_replay import replay_campaign
from replay.replay_files.hyperliquid_recording import HyperliquidRecording
from research.run_hl_continuous_paper import evaluate, score_coins


def candles_5m(count=400, wiggle=.002, end=WALL):
    """Closed 5m candles ending at the decision boundary; closes alternate by `wiggle` around 100."""
    first = end - count*300_000
    return [dict(t=first + k*300_000, T=first + (k + 1)*300_000 - 1, o='100', h=str(100*(1 + wiggle)),
                 l=str(100*(1 - wiggle)), c=str(100*(1 + wiggle*(k % 2))), v='10') for k in range(count)]


def g2_header(cap=1.0, start=.5):
    h = continuous_header()
    h['config'] = CampaignConfig(**dict(h['config'], policy='G2')).payload()
    h['candles'] = {coin: candles_5m() for coin in h['candles']}
    h['continuous']['g2'] = dict(config=dict(anchor='KAMA_MIN', k=1.0, levels=6, asks='LOT_TP', inventory_cap=cap,
                                             start_base=start), start_taker_fee='0.0007')
    return h


def run(root, h, items, factory=ContinuousCampaign):
    capture = HyperliquidRecording(Path(root)/'capture', header=h)
    campaign = factory(Path(root)/'runtime', h, capture)
    for frame in items:
        campaign.process(frame)
    report = campaign.finish()
    capture.close()
    return campaign, report


class ContinuousG2Tests(unittest.TestCase):
    def test_seeded_start_and_lot_owned_round_trips_reconcile(self):
        with tempfile.TemporaryDirectory() as d:
            campaign, report = run(d, g2_header(), stream())
            self.assertEqual(report['status'], 'STOPPED_WITH_HELD_CAPITAL')
            for coin, pair in report['pairs'].items():
                start = pair['start_allocation']
                self.assertEqual(start['mode'], 'SIMULATED_TAKER_AT_BEST_ASK')
                self.assertEqual(D(start['price']), D('101'))                 # paid the ask, not the mid
                self.assertGreater(D(start['fee_base']), 0)
                self.assertEqual(pair['reconciliation']['status'], 'RECONCILED')
                self.assertGreater(pair['filled_orders_by_side']['BID'], 0)
                self.assertGreater(pair['filled_orders_by_side']['ASK'], 0)  # bought lots sold above their cost
                self.assertIsNotNone(pair['alpha_vs_average_exposure'])
                self.assertGreater(pair['average_exposure'], 0)
            self.assertIsNotNone(report['portfolio']['alpha_vs_average_exposure'])
            # Every remaining lot is above the venue minimum and every target above its fill.
            for session in campaign.sessions.values():
                self.assertTrue(all(q*t >= 10 for q, t in session.g2_lots.values()))

    def test_a_seed_risk_would_veto_refuses_the_coin(self):
        def wide(frames, coin, ask):
            for frame in frames:
                if frame['channel'] == 'l2Book' and frame['data']['coin'] == coin:
                    frame['data']['levels'][1] = [dict(px=ask, sz='100', n=1)]
                yield frame
        with tempfile.TemporaryDirectory() as d:          # 99/130: 2715 bp, above Risk's 2000 bp abnormal spread
            _, report = run(d, g2_header(), wide(stream(), '@107', '130'))
            self.assertEqual(report['admissions']['@107'],
                             dict(status='REFUSED', reasons=['G2_SEED_RISK_VETO:ABNORMAL_SPREAD']))
            self.assertEqual(set(report['pairs']), {'@1'})
            self.assertEqual(report['pairs']['@1']['start_allocation']['mode'], 'SIMULATED_TAKER_AT_BEST_ASK')
        with tempfile.TemporaryDirectory() as d:          # 99/118: 1752 bp, within the limit
            _, report = run(d, g2_header(), wide(stream(), '@107', '118'))
            self.assertEqual(set(report['pairs']), {'@1', '@107'})

    def test_cap_at_the_start_allocation_places_no_bid_until_a_lot_sells(self):
        with tempfile.TemporaryDirectory() as d:
            _, report = run(d, g2_header(cap=.5), stream(20))
            for pair in report['pairs'].values():
                self.assertEqual(pair['filled_orders_by_side']['BID'], 0)
                self.assertTrue(all(o['side'] == 'ASK' for o in pair['active_orders']) or not pair['active_orders'])

    def test_g2_inputs_are_recomputed_only_for_new_candles_or_a_new_5m_boundary(self):
        import integration.integration_files.hyperliquid_campaign_session as module
        with tempfile.TemporaryDirectory() as d:
            campaign, _ = run(d, g2_header(), stream(12))
            session = next(iter(campaign.sessions.values()))
            calls, original = [], module.closed_g2_inputs
            module.closed_g2_inputs = lambda candles, known: calls.append(known) or original(candles, known)
            try:
                session._g2_inputs = None                              # start cold: the run already cached WALL's boundary
                session.known_at_wall_ms = WALL + 1_000
                first = session._closed_g2_inputs()
                session.known_at_wall_ms = WALL + 200_000              # same 5m boundary: cached
                self.assertIs(session._closed_g2_inputs(), first)
                session.known_at_wall_ms = WALL + 300_001              # next boundary: recomputed (stale -> None)
                self.assertIsNone(session._closed_g2_inputs())
                session.candles = candles_5m(400, end=WALL + 300_000)  # a refreshed candle list: recomputed
                self.assertIsNotNone(session._closed_g2_inputs())
                self.assertEqual(len(calls), 3)
            finally:
                module.closed_g2_inputs = original

    def test_sampled_curve_keeps_the_exact_per_step_drawdowns(self):
        from orchestration.hyperliquid_campaign import HyperliquidCampaign

        class Unsampled(ContinuousCampaign):
            CURVE_SAMPLE_MS = 0                                       # keep every step, like the finite campaign

        class Sampled(ContinuousCampaign):
            CURVE_SAMPLE_MS = 5_000                                   # the fixture spans 40 s

        with tempfile.TemporaryDirectory() as d1, tempfile.TemporaryDirectory() as d2:
            full, full_report = run(d1, g2_header(), stream(), factory=Unsampled)
            sampled, sampled_report = run(d2, g2_header(), stream(), factory=Sampled)
            reference = HyperliquidCampaign.report(full)              # the base arithmetic over the whole curve
            for coin in reference['pairs']:
                self.assertEqual(sampled_report['pairs'][coin]['drawdown'], reference['pairs'][coin]['drawdown'])
                self.assertLess(len(sampled.curves[coin]), len(full.curves[coin]))
            self.assertEqual(sampled_report['portfolio']['drawdown'], str(reference['portfolio']['drawdown']))
            self.assertEqual(full_report['portfolio']['drawdown'], str(reference['portfolio']['drawdown']))
            self.assertGreater(D(sampled_report['portfolio']['drawdown']), 0)

    def test_bounded_audit_changes_no_decision(self):
        class Unbounded(ContinuousCampaign):
            BOUND_EVERY_STEPS = 10**9

        class Aggressive(ContinuousCampaign):                     # bound at every step, retire as soon as allowed
            BOUND_EVERY_STEPS = 1
            RETIRE_AFTER_MS = 0

        with tempfile.TemporaryDirectory() as d1, tempfile.TemporaryDirectory() as d2:
            plain, plain_report = run(d1, g2_header(), stream(), factory=Unbounded)
            bounded, bounded_report = run(d2, g2_header(), stream(), factory=Aggressive)
            self.assertEqual(bounded_report['pairs'], plain_report['pairs'])
            self.assertEqual(bounded_report['portfolio'], plain_report['portfolio'])
            self.assertTrue(any(bounded.retired_orders.values()))
            for coin, session in bounded.sessions.items():
                self.assertLess(len(session.audit._entries), len(plain.sessions[coin].audit._entries))
            result = replay_campaign(Path(d2)/'capture', Path(d2)/'replay', campaign_factory=Aggressive)
            self.assertEqual(result['status'], 'EXACT_REPLAY')

    def test_hysteresis_cuts_cancels_and_still_reconciles(self):
        def header_with(h):
            header = g2_header()
            header['continuous']['g2']['config'].update(hysteresis=h, inventory_cap=1.0)
            return header

        def candle_frames():
            # the anchor drifts a little at every 5m boundary: the churn case of the live run
            from orchestration.orchestration_tests.test_hyperliquid_continuous import at
            return [at(dt, 'candles', dict(coin=coin, candles=candles_5m(end=WALL + dt//300_000*300_000)))
                    for dt in (16_000, 26_000, 36_000) for coin in ('@1', '@107')]

        def cancels(campaign):
            return sum(len(s._cancel_attempts) for s in campaign.sessions.values())

        items = sorted(list(stream()) + candle_frames(), key=lambda f: f['received_ms'])
        with tempfile.TemporaryDirectory() as d1, tempfile.TemporaryDirectory() as d2:
            plain, _ = run(d1, header_with(0.), items)
            held, report = run(d2, header_with(.5), items)
            self.assertLessEqual(cancels(held), cancels(plain))
            self.assertTrue(all(p['reconciliation']['status'] == 'RECONCILED' for p in report['pairs'].values()))
            result = replay_campaign(Path(d2)/'capture', Path(d2)/'replay', campaign_factory=ContinuousCampaign)
            self.assertEqual(result['status'], 'EXACT_REPLAY')

    def test_exact_replay(self):
        with tempfile.TemporaryDirectory() as d:
            _, report = run(d, g2_header(), stream())
            result = replay_campaign(Path(d)/'capture', Path(d)/'replay', campaign_factory=ContinuousCampaign)
            self.assertEqual(result['status'], 'EXACT_REPLAY')
            self.assertEqual(result['report']['portfolio'], report['portfolio'])

    def test_admission_waits_for_fresh_candles_instead_of_refusing(self):
        """Live 2026-10-24: a coin whose candles were one boundary stale at admission was refused for the run."""
        from orchestration.orchestration_tests.test_hyperliquid_continuous import at

        def stale_header():
            h = g2_header()
            h['candles']['@107'] = candles_5m(end=WALL - 300_000)      # newest closed candle missing at admission
            return h

        fresh = at(14_000, 'candles', dict(coin='@107', candles=candles_5m()))
        items = [f for f in stream() if f['received_ms'] - 1000000 < 14_000] + [fresh] +                 [f for f in stream() if f['received_ms'] - 1000000 >= 14_000]
        with tempfile.TemporaryDirectory() as d:
            campaign, report = run(d, stale_header(), items)
            self.assertEqual({a['status'] for a in report['admissions'].values()}, {'OPERATOR_EXPLICIT_PAPER_ONLY'})
            self.assertEqual(set(report['pairs']), {'@1', '@107'})
            self.assertGreater(report['counts']['admission_waits_for_fresh_inputs'], 0)

        class ShortWait(ContinuousCampaign):
            ADMISSION_WAIT_MS = 2_000

        with tempfile.TemporaryDirectory() as d:                         # never refreshed: refused after the wait
            _, report = run(d, stale_header(), stream(), factory=ShortWait)
            self.assertEqual(report['admissions']['@107']['reasons'], ['CLOSED_KAMA_WARMUP_INSUFFICIENT'])
            self.assertEqual(set(report['pairs']), {'@1'})

    def test_quiet_coin_is_admitted_with_the_venue_empty_candles(self):
        """Live 2026-10-24 (24 h run): @260 had not traded since its newest 5m candle, which the venue publishes only
        after a later trade, and was refused as stale. A trades snapshot proving no trade since then admits it."""
        from orchestration.orchestration_tests.test_hyperliquid_continuous import at

        class ShortWait(ContinuousCampaign):
            ADMISSION_WAIT_MS = 2_000

        def quiet_header():
            h = g2_header()
            h['candles']['@107'] = candles_5m(end=WALL - 300_000)      # no candle for [WALL - 5m, WALL)
            return h

        def quiet_stream(last_trade=None, extra=()):
            items = [f for f in stream() if not (f['channel'] == 'trades' and f['data'][0]['coin'] == '@107')]
            if last_trade is not None:                                   # the subscription's recent-trades snapshot
                items.append(at(200, 'trades', [dict(coin='@107', time=last_trade, tid=10**6, side='A', px='100',
                                                      sz='1')]))
            return sorted(items + list(extra), key=lambda f: f['received_ms'])

        newest_candle_end = WALL - 300_001
        with tempfile.TemporaryDirectory() as d:
            campaign, report = run(d, quiet_header(), quiet_stream(newest_candle_end - 100_000), factory=ShortWait)
            self.assertEqual({a['status'] for a in report['admissions'].values()}, {'OPERATOR_EXPLICIT_PAPER_ONLY'})
            self.assertEqual(set(report['pairs']), {'@1', '@107'})
            self.assertGreater(report['counts']['quiet_tail_extensions'], 0)
            self.assertNotIn('quiet_tail_contradicted', report['counts'])
            self.assertIn('BID', {o['side'] for o in report['pairs']['@107']['active_orders']})
            tail = campaign.sessions['@107'].candles
            self.assertEqual((tail[-1]['t'], tail[-1]['T'], tail[-1]['n']), (WALL - 300_000, WALL - 1, 0))
            self.assertEqual({tail[-1][k] for k in 'ohlc'}, {tail[-2]['c']})   # the venue's empty candle
            self.assertIs(campaign._quiet_tail('@107', WALL + 10_000), campaign._quiet_tail('@107', WALL + 10_000))
            self.assertIs(campaign._quiet_tail('@1', WALL + 10_000), campaign.candles['@1'])   # fresh: unchanged
            result = replay_campaign(Path(d)/'capture', Path(d)/'replay', campaign_factory=ShortWait)
            self.assertEqual(result['status'], 'EXACT_REPLAY')
        late = at(20_000, 'trades', [dict(coin='@107', time=WALL - 100, tid=10**6 + 1, side='A', px='1000', sz='1')])
        with tempfile.TemporaryDirectory() as d:                         # a trade later seen inside them is counted
            _, report = run(d, quiet_header(), quiet_stream(newest_candle_end - 100_000, [late]), factory=ShortWait)
            self.assertEqual(report['counts']['quiet_tail_contradicted'], 1)
            self.assertEqual(report['status'], 'STOPPED_WITH_HELD_CAPITAL')
        gap = at(5_000, 'gap', dict(reason='ConnectionError', generation=1))
        for name, items in (('traded after the newest candle', quiet_stream(newest_candle_end + 1)),
                            ('no trades snapshot', quiet_stream()),
                            ('snapshot before a reconnect', quiet_stream(newest_candle_end - 100_000, [gap]))):
            with self.subTest(name), tempfile.TemporaryDirectory() as d:
                _, report = run(d, quiet_header(), items, factory=ShortWait)
                self.assertEqual(report['admissions']['@107']['reasons'], ['CLOSED_KAMA_WARMUP_INSUFFICIENT'])
                self.assertEqual(set(report['pairs']), {'@1'})

    def test_a_trade_of_the_start_snapshot_block_precedes_the_session(self):
        """What-if on the 24 h capture (2026-10-24): Paper processed the start book update, then a trade stamped with
        the same ms was drained; it failed the Paper causality check and would have stopped the run at its start."""
        from orchestration.orchestration_tests.test_hyperliquid_continuous import at
        with tempfile.TemporaryDirectory() as d:
            campaign, _ = run(d, g2_header(), stream())
            coin, start = min(((c, campaign.observer.books[c].snapshot.exchange_time_ms) for c in campaign.sessions),
                              key=lambda x: x[1])
        self.assertLessEqual(start, WALL + 10_100 - 500)       # drained by the fixture's trades at WALL + 10.1 s
        bbo = at(10_150, 'bbo', dict(coin=coin, time=start, bbo=[dict(px='99', sz='100', n=1), dict(px='101', sz='100', n=1)]))
        trade = at(10_160, 'trades', [dict(coin=coin, time=start, tid=10**6, side='A', px='99', sz='1')])
        items = sorted(list(stream()) + [bbo, trade], key=lambda f: f['received_ms'])
        with tempfile.TemporaryDirectory() as d:
            _, report = run(d, g2_header(), items)
            self.assertEqual(report['status'], 'STOPPED_WITH_HELD_CAPITAL')
            self.assertEqual(report['counts']['pre_session_events_not_simulated'], 1)
            self.assertNotIn('late_trades_not_simulated', report['counts'])

    def test_partial_fills_after_a_lot_becomes_dust_sell_that_dust(self):
        """Live 2026-10-25 (24 h run v3, @256 seed lot -2): a partial fill left 323.28 base (5.5 USDC) on a resting
        ask; the lot was released as dust and the next partial fill of the same order raised KeyError: -2."""
        from types import SimpleNamespace
        from integration.integration_files.hyperliquid_campaign_session import CampaignPaperSession
        journal = []
        from quote_engine.quote_files.adaptive_grid import G2Config
        session = SimpleNamespace(g2_owner={'ask': -2, 'bid': 3}, g2_lots={-2: (D('1063.231311'), D('0.0171211'))},
                                  g2_order_spacing={'bid': .01}, g2_released=set(), g2=dict(config=G2Config()),
                                  g2_buybacks={},
                                  journal=SimpleNamespace(append=lambda kind, **f: journal.append((kind, f))))
        fill = lambda order, price, size: CampaignPaperSession._g2_fill(session, order, D(price), D(size), D(0))
        ask = lambda remaining: SimpleNamespace(client_order_id='ask', side='ASK', remaining_quantity=remaining)
        fill(ask(323.28), '0.017122', '739.95')
        self.assertNotIn(-2, session.g2_lots)                           # dust released, its ask still rests
        self.assertEqual(session.g2_released, {'ask'})
        fill(ask(0.), '0.017122', '323.28')                             # the rest of the same order: no KeyError
        self.assertEqual(journal[-1], ('g2_lot', dict(key=-2, lot=None, released_dust_sold='323.28')))
        self.assertEqual(session.g2_lots, {})
        session.g2_lots[-1] = (D('130.137924'), D('0.37'))              # rounding dust after a fully filled ask
        session.g2_owner['done'] = -1
        fill(SimpleNamespace(client_order_id='done', side='ASK', remaining_quantity=0.), '0.37', '130.13')
        self.assertNotIn(-1, session.g2_lots)
        self.assertNotIn('done', session.g2_released)
        with self.assertRaises(ValueError):                             # a live lot still refuses an oversell
            session.g2_lots[-3] = (D('100'), D('1'))
            session.g2_owner['big'] = -3
            fill(SimpleNamespace(client_order_id='big', side='ASK', remaining_quantity=0.), '1', '101')

    def test_counterfactual_g2_replay_changes_only_the_policy(self):
        with tempfile.TemporaryDirectory() as d:
            _, report = run(d, g2_header(), stream())
            same = replay_campaign(Path(d)/'capture', Path(d)/'same', campaign_factory=ContinuousCampaign)
            self.assertEqual(same['status'], 'EXACT_REPLAY')
            other = replay_campaign(Path(d)/'capture', Path(d)/'other', campaign_factory=ContinuousCampaign,
                                    g2_changes=dict(levels=3, inventory_cap=.75))
            self.assertEqual(other['status'], 'COUNTERFACTUAL')
            self.assertTrue(other['configuration_changed'])
            self.assertNotEqual(other['report']['pairs'], report['pairs'])
            self.assertEqual(other['report']['selection'], report['selection'])     # same coins, same market
            with self.assertRaises(ValueError):
                replay_campaign(Path(d)/'capture', Path(d)/'bad', campaign_factory=ContinuousCampaign,
                                g2_changes=dict(unknown=1))

    def test_buyback_records_sales_and_its_bids_become_lots(self):
        """A8: each ask order's sales go to one buyback at the first sale price x (1 - spacing); a bid on it
        becomes a lot and leaves the buyback."""
        from types import SimpleNamespace
        from integration.integration_files.hyperliquid_campaign_session import CampaignPaperSession
        from quote_engine.quote_files.adaptive_grid import BUYBACK_KEY0, G2Config
        journal = []
        session = SimpleNamespace(g2_owner={'ask': -1}, g2_lots={-1: (D('10'), D('10.1'))}, g2_order_spacing={},
                                  g2_released=set(), g2=dict(config=G2Config(levels=6, buyback=True)), g2_buybacks={},
                                  g2_buyback_of={}, _g2_next_buyback=BUYBACK_KEY0, _g2_spacing_now=.01,
                                  journal=SimpleNamespace(append=lambda kind, **f: journal.append((kind, f))))
        fill = lambda order, price, size: CampaignPaperSession._g2_fill(session, order, D(price), D(size), D(0))
        ask = SimpleNamespace(client_order_id='ask', side='ASK', remaining_quantity=6.)
        fill(ask, '10.1', '4')
        fill(SimpleNamespace(client_order_id='ask', side='ASK', remaining_quantity=0.), '10.1', '6')
        self.assertEqual(list(session.g2_buybacks), [BUYBACK_KEY0])              # one sale, one buyback
        price, notional = session.g2_buybacks[BUYBACK_KEY0]
        self.assertAlmostEqual(price, 10.1*.99)
        self.assertAlmostEqual(notional, 101.)
        session.g2_owner['bb'], session.g2_order_spacing['bb'] = BUYBACK_KEY0, .01
        fill(SimpleNamespace(client_order_id='bb', side='BID', remaining_quantity=5.), '9.999', '5')
        self.assertAlmostEqual(session.g2_buybacks[BUYBACK_KEY0][1], 101. - 49.995)
        self.assertEqual(session.g2_lots[BUYBACK_KEY0][0], D('5'))               # a lot sold at fill x (1 + s)
        fill(SimpleNamespace(client_order_id='bb', side='BID', remaining_quantity=0.), '9.999', '5')
        self.assertNotIn(BUYBACK_KEY0, session.g2_buybacks)                       # bought back: gone
        self.assertEqual(session.g2_lots[BUYBACK_KEY0][0], D('10'))

    def test_buyback_campaign_reconciles_and_replays_exactly(self):
        h = g2_header(cap=.75)
        h['continuous']['g2']['config'].update(trend='WIDEN', trend_strength=2.0, hysteresis=.25, buyback=True)
        with tempfile.TemporaryDirectory() as d:
            campaign, report = run(d, h, stream())
            for coin, pair in report['pairs'].items():
                self.assertEqual(pair['reconciliation']['status'], 'RECONCILED')
            self.assertTrue(any(s.g2_buyback_of for s in campaign.sessions.values()))
            result = replay_campaign(Path(d)/'capture', Path(d)/'replay', campaign_factory=ContinuousCampaign)
            self.assertEqual(result['status'], 'EXACT_REPLAY')

    def test_g2_settings_are_required_for_g2_only(self):
        for h in (dict(g2_header(), continuous=dict(g2_header()['continuous'], g2=None)),):
            h['continuous'].pop('g2')
            with tempfile.TemporaryDirectory() as d:
                capture = HyperliquidRecording(Path(d)/'capture', header=h)
                try:
                    with self.assertRaises(ValueError):
                        ContinuousCampaign(Path(d)/'runtime', h, capture)
                finally:
                    capture.close(False, 'TEST')


class ScoreSelectionTests(unittest.TestCase):
    def test_oscillating_pair_outranks_a_flat_one_and_thin_pairs_are_excluded(self):
        from quote_engine.quote_files.adaptive_grid import G2Config
        metadata = header()['metadata']
        series = {'@1': candles_5m(1500, wiggle=.0), '@107': candles_5m(1500, wiggle=.004)}
        rule = dict(rule='G2_TRAILING_CYCLE_PROFIT', count=1, candidates=10, min_notional_24h=200_000)
        _, coins, table, history = score_coins(metadata, rule, WALL, lambda coin: series[coin], G2Config())
        self.assertEqual(coins, ['@107'])
        self.assertEqual(set(history), {'@107'})
        _, coins, table, _ = score_coins(metadata, dict(rule, min_notional_24h=10**9), WALL, lambda c: series[c], G2Config())
        self.assertEqual(coins, [])
        self.assertTrue(all(r['score_per_day'] is None for r in table))

    def test_wide_spread_pairs_are_skipped_in_rank_order(self):
        from quote_engine.quote_files.adaptive_grid import G2Config
        metadata = header()['metadata']
        series = {'@1': candles_5m(1500, wiggle=.002), '@107': candles_5m(1500, wiggle=.004)}
        rule = dict(rule='G2_TRAILING_CYCLE_PROFIT', count=1, candidates=10, min_notional_24h=200_000)
        _, coins, _, _ = score_coins(metadata, rule, WALL, lambda c: series[c], G2Config())
        self.assertEqual(coins, ['@107'])
        with self.assertRaises(ValueError):
            score_coins(metadata, dict(rule, max_spread_bps=20), WALL, lambda c: series[c], G2Config())
        for spreads, expected in (({'@107': 2500., '@1': 5.}, ['@1']), ({'@107': None, '@1': 20.}, ['@1']),
                                  ({'@107': 19.9, '@1': 5.}, ['@107']), ({'@107': 21., '@1': 30.}, [])):
            probed = []

            def spread(coin):
                probed.append(coin)
                return spreads[coin]
            with self.subTest(spreads=spreads):
                _, coins, table, history = score_coins(metadata, dict(rule, max_spread_bps=20), WALL,
                                                       lambda c: series[c], G2Config(), spread)
                self.assertEqual(coins, expected)
                self.assertEqual(set(history), set(expected))
                self.assertEqual(probed, ['@107'] if expected == ['@107'] else ['@107', '@1'])
                self.assertEqual({r['coin']: r['spread_bps'] for r in table if 'spread_bps' in r},
                                 {c: spreads[c] for c in probed})

    def test_median_spread_rejects_a_one_sided_book(self):
        from research.run_hl_continuous_paper import median_spread_bps, quoted_spread_bps

        def book(bid, ask):
            return dict(levels=[[dict(px=bid)] if bid else [], [dict(px=ask)] if ask else []])
        self.assertAlmostEqual(quoted_spread_bps(book('99.9', '100.1')), 20.)
        books, sleeps = iter([book('99.95', '100.05'), book('99.5', '100.5'), book('99.9', '100.1')]), []
        self.assertAlmostEqual(median_spread_bps('@1', lambda c: next(books), 3, 2, sleeps.append), 20.)
        self.assertEqual(sleeps, [2, 2])
        books = iter([book('99.9', '100.1'), book('99.9', None), book('99.9', '100.1')])
        self.assertIsNone(median_spread_bps('@1', lambda c: next(books), 3, 0, lambda s: None))

    def test_the_runner_stops_cleanly_before_the_capture_budget_and_80_h_fit(self):
        """A capture past its budget refuses every write and the run ends without a report. The runner stops at
        97% instead. The config budget fits 80 h at the busiest rate seen (422 MiB/h, run 2026-10-29b)."""
        import json
        from types import SimpleNamespace
        from research.run_hl_continuous_paper import CAPTURE_STOP_FRACTION, capture_nearly_full
        budget = 1000
        self.assertFalse(capture_nearly_full(SimpleNamespace(bytes=969, max_bytes=budget)))
        self.assertTrue(capture_nearly_full(SimpleNamespace(bytes=970, max_bytes=budget)))
        config = json.loads((Path(__file__).resolve().parents[2]/'config'/'hyperliquid_continuous_paper_g2_v1.json')
                            .read_bytes())
        self.assertLess(80*422, CAPTURE_STOP_FRACTION*config['campaign']['max_capture_mib'])

    def test_a_stop_file_requests_the_clean_stop_and_the_verdict_still_needs_the_hours(self):
        """The operator stops a run early with DIR/STOP (Ctrl+C would quarantine it without a report). An early
        stop changes no criterion: under 72 h it is INCONCLUSIVE_SHORT_RUN, after 72 h it is judged as usual."""
        from research.run_hl_continuous_paper import STOP_FILE, stop_requested
        with tempfile.TemporaryDirectory() as folder:
            self.assertFalse(stop_requested(folder))
            (Path(folder)/STOP_FILE).write_bytes(b'')
            self.assertTrue(stop_requested(folder))
        criteria = dict(min_hours=72, min_sell_fills=20, robustness_replay_queue_multiplier=2,
                        alpha_metric='alpha_vs_average_exposure')
        report = lambda hours: dict(status='STOPPED_WITH_HELD_CAPITAL', campaign_stop_reason=None,
                                    run=dict(seconds_requested=80*3600, seconds_elapsed=hours*3600, stop_reasons=['STOP_FILE']),
                                    pairs={'@107': dict(filled_orders_by_side=dict(BID=30, ASK=25))},
                                    portfolio=dict(net_return='-0.03', alpha_vs_average_exposure='-0.01'))
        self.assertEqual(evaluate(report(71), criteria)['verdict'], 'INCONCLUSIVE_SHORT_RUN')
        self.assertEqual(evaluate(report(73), criteria)['verdict'], 'FAIL')

    def test_a_consumer_behind_stops_the_run_cleanly_and_never_leaves_a_hole(self):
        """Run 2026-10-30c died at 74.8 h: the consumer fell 200 s behind, the queue filled and put_nowait raised,
        so the run was quarantined without a report. A frame that does not fit now halts cleanly; it and every
        later frame are dropped even when space frees up, so no processed frame follows a lost one."""
        from research.run_hl_continuous_paper import FrameQueue
        halts = []
        frames = FrameQueue(halts.append, size=2)
        frames.put(1)
        frames.put(2)
        self.assertEqual((halts, frames.dropped), ([], 0))
        frames.put(3)
        self.assertEqual((halts, frames.dropped), (['CONSUMER_BEHIND'], 1))
        self.assertEqual(frames.queue.get_nowait(), 1)                             # space frees up
        frames.put(4)
        self.assertEqual((halts, frames.dropped, frames.queue.qsize()), (['CONSUMER_BEHIND'], 2, 1))
        self.assertEqual(frames.queue.get_nowait(), 2)

    def test_the_runner_runs_only_g2(self):
        import json
        import tempfile as temp
        from research.run_hl_continuous_paper import load_config
        root = Path(__file__).resolve().parents[2]
        config = json.loads((root/'config'/'hyperliquid_continuous_paper_g2_v1.json').read_bytes())
        self.assertEqual(load_config(root/'config'/'hyperliquid_continuous_paper_g2_v1.json')['campaign']['policy'], 'G2')
        u1 = dict(config, campaign=dict(config['campaign'], policy='U1'))
        u1.pop('g2')
        volume = dict(config, coins=dict(rule='TOP_DAY_NOTIONAL_VOLUME', count=3))
        self.assertEqual(config['coins']['max_spread_bps'], 20)
        spreads = [dict(config, coins=dict(config['coins'], **change))
                   for change in (dict(max_spread_bps=0), dict(max_spread_bps='20'), dict(spread_samples=0),
                                  dict(spread_interval_seconds=-1))]
        without_samples = dict(config, coins=dict(config['coins']))
        without_samples['coins'].pop('spread_samples')
        for bad in (u1, volume, dict(config, candles=dict(interval='15m', bars=100)), *spreads, without_samples):
            with temp.TemporaryDirectory() as d, self.subTest(bad=bad['coins']['rule']):
                path = Path(d)/'c.json'
                path.write_text(json.dumps(bad), encoding='utf-8')
                with self.assertRaises(ValueError):
                    load_config(path)

    def test_evaluate_uses_the_declared_alpha_metric(self):
        report = dict(status='STOPPED_WITH_HELD_CAPITAL', campaign_stop_reason=None, run=dict(seconds_elapsed=80*3600),
                      pairs={'@107': dict(filled_orders_by_side=dict(BID=30, ASK=25))},
                      portfolio=dict(net_return='0.01', alpha_vs_buy_hold='-0.05', alpha_vs_average_exposure='0.004'))
        criteria = dict(min_hours=72, min_sell_fills=20, robustness_replay_queue_multiplier=2)
        self.assertEqual(evaluate(report, dict(criteria, alpha_metric='alpha_vs_average_exposure'))['verdict'], 'PASS')
        self.assertEqual(evaluate(report, dict(criteria, alpha_metric='alpha_vs_buy_hold'))['verdict'], 'FAIL')


if __name__ == '__main__':
    unittest.main()
