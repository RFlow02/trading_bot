"""Adversarial regression probes, first executed against the feature unchanged."""
import copy,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace as NS
from decimal import Decimal as D
from dataclasses import replace
from orchestration.orchestration_tests.hyperliquid_fixture import header,frames,run_fixture,WALL
from orchestration.hyperliquid_campaign import HyperliquidCampaign
from orchestration.hyperliquid_policy import CampaignConfig,resolve_paper_trial
from replay.replay_files.hyperliquid_recording import HyperliquidRecording
from market_data.market_files.hyperliquid_spot import instruments_from_spot_meta
from market_data.market_tests.test_hyperliquid_spot import META,book
from quote_engine.quote_files.u1_faithful import u1_desired,ClosedAnchor,U1Config
from oms.oms_files.pre_trade_capital import PreTradeCapitalBudget
from pair_selection.selector_tests.test_hyperliquid_observer import fixture_observer


class HyperliquidReviewTests(unittest.TestCase):
    def test_coarse_tick_never_multiplies_funded_quantity(self):
        i=replace(instruments_from_spot_meta(META,'mainnet')['@107'],sz_decimals=8)
        cap=NS(pre_trade_capital_budget=PreTradeCapitalBudget(i.coin,D(0),D(0),D('.0004')))
        order=NS(symbol=i.coin,side='BID',price=99.,remaining_quantity=1.)
        desired=u1_desired(i,ClosedAnchor(100,100,1,2),NS(best_bid=98.,best_ask=101.),cap,(order,),U1Config(10,.01))
        self.assertEqual(sum(D(str(o.quantity)) for o in desired.orders),D(1))

    def test_invalid_book_breaks_prior_mid_for_trade_proxy(self):
        o=fixture_observer();o.event('l2Book',book(1000,[('99','2'),('98','2')],[('101','2'),('102','2')]),1000)
        o.event('l2Book',book(1100,[('102','2')],[('101','2')]),1100)
        o.event('trades',dict(coin='@107',time=1200,tid=1,side='A',px='99',sz='1'),1200)
        self.assertIsNone(o.trades['@107'][-1]['entry_mid'])

    def test_reconnect_breaks_prior_mid_for_trade_proxy(self):
        o=fixture_observer();o.event('l2Book',book(1000,[('99','2')],[('101','2')]),1000)
        o.event('gap',{},1100)
        o.event('trades',dict(coin='@107',time=1200,tid=1,side='A',px='99',sz='1'),1200)
        self.assertIsNone(o.trades['@107'][-1]['entry_mid'])

    def test_receipt_scope_cannot_be_repurposed(self):
        h=header();i=instruments_from_spot_meta(META,'mainnet')['@107']
        receipt=dict(h['qualification_receipt'],scope='UNRELATED_EVIDENCE')
        self.assertEqual(resolve_paper_trial(i,CampaignConfig(**h['config']),dict(eligible=True,rankable=True),receipt,WALL)['status'],'REFUSED')

    def test_synthetic_report_carries_origin(self):
        with tempfile.TemporaryDirectory() as d:
            r=run_fixture(d)
            self.assertEqual(r.get('data_origin'),'SYNTHETIC_TEST_ONLY')

    def test_missing_anchor_never_opens_u1_session(self):
        with tempfile.TemporaryDirectory() as d:
            h=header();h['candles']={};cap=HyperliquidRecording(Path(d)/'cap',header=h)
            c=HyperliquidCampaign(Path(d)/'run',h,cap)
            try:
                for f in frames(11):c.process(f)
                self.assertEqual(c.sessions,{})
            finally:c.close_resources();cap.close(False,'diagnostic')

    def test_underfunded_buckets_remain_idle(self):
        with tempfile.TemporaryDirectory() as d:
            h=header();h['config']['virtual_quote']='50';h['config']['per_pair_quote']='25'
            cap=HyperliquidRecording(Path(d)/'cap',header=h);c=HyperliquidCampaign(Path(d)/'run',h,cap)
            try:
                for f in frames(11):c.process(f)
                r=c.report();self.assertEqual(r['portfolio']['equity'],'50')
            finally:c.close_resources();cap.close(False,'diagnostic')

    def test_fee_received_token_balances_equal_executable_accounting(self):
        with tempfile.TemporaryDirectory() as d:
            h=header();cap=HyperliquidRecording(Path(d)/'cap',header=h);c=HyperliquidCampaign(Path(d)/'run',h,cap)
            try:
                for f in frames():c.process(f)
                for coin,s in c.sessions.items():
                    self.assertGreater(len(s.fill_ledger.fills),0)
                    self.assertEqual(s.accounting.base_quantity,s.fill_ledger.balances[s.instrument.base])
                    self.assertEqual(s.accounting.quote_quantity,D(c.initial[coin]['quote_quantity'])+s.fill_ledger.balances[s.instrument.quote])
            finally:c.close_resources();cap.close(False,'diagnostic')

    def test_stale_trade_after_paper_is_quarantined(self):
        with tempfile.TemporaryDirectory() as d:
            h=header();cap=HyperliquidRecording(Path(d)/'cap',header=h);c=HyperliquidCampaign(Path(d)/'run',h,cap)
            try:
                for f in frames(11):c.process(f)
                self.assertTrue(c.sessions)
                f=copy.deepcopy(f);f['channel']='trades';f['data']=[dict(coin='@107',time=WALL,tid=999,side='A',px='99',sz='1')]
                c.process(f)
                self.assertTrue(c.status.startswith('QUARANTINED'))
            finally:c.close_resources();cap.close(False,'diagnostic')

    def test_future_input_cannot_qualify_observations(self):
        with tempfile.TemporaryDirectory() as d:
            h=header();cap=HyperliquidRecording(Path(d)/'cap',header=h);c=HyperliquidCampaign(Path(d)/'run',h,cap)
            try:
                f=next(frames());f['data']['time']+=60000
                c.process(f)
                self.assertFalse(any(r[1] is not None for r in c.observer.rows['@1']))
            finally:c.close_resources();cap.close(False,'diagnostic')
