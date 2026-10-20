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
from replay.replay_files.hyperliquid_campaign_replay import replay_campaign
from replay.replay_files.hyperliquid_recording import read_recording
from unittest.mock import patch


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

    def test_receipt_does_not_authorize_a_relaxed_selector_profile(self):
        h=header();i=instruments_from_spot_meta(META,'mainnet')['@107']
        h['config']['selector']=dict(h['config']['selector'],min_coverage_ratio=.1)
        r=resolve_paper_trial(i,CampaignConfig(**h['config']),dict(eligible=True,rankable=True),h['qualification_receipt'],WALL,
                              data_origin='SYNTHETIC_TEST_ONLY')
        self.assertEqual(r['status'],'REFUSED')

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
                r=c.report();self.assertEqual(D(r['portfolio']['equity']),D(50))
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

    def test_missing_mark_propagates_unavailable_portfolio(self):
        with tempfile.TemporaryDirectory() as d:
            h=header();cap=HyperliquidRecording(Path(d)/'cap',header=h);c=HyperliquidCampaign(Path(d)/'run',h,cap)
            try:
                for f in frames(11):c.process(f)
                next(iter(c.sessions.values())).book.invalidate()
                r=c.report()
                self.assertIsNone(r['portfolio']['equity']);self.assertIsNone(r['portfolio']['net_return'])
                self.assertEqual(r['portfolio']['marks_status'],'UNAVAILABLE')
            finally:c.close_resources();cap.close(False,'diagnostic')

    def test_report_uses_newest_observed_bbo_not_older_l2_mid(self):
        with tempfile.TemporaryDirectory() as d:
            h=header();cap=HyperliquidRecording(Path(d)/'cap',header=h);c=HyperliquidCampaign(Path(d)/'run',h,cap)
            try:
                for f in frames():c.process(f)
                f=dict(channel='bbo',data=dict(coin='@107',time=WALL+21000,
                    bbo=[dict(px='99.5',sz='100'),dict(px='101.5',sz='100')]),
                    received_ms=1021000,processing_ms=1021000,received_wall_ms=WALL+21000,processing_wall_ms=WALL+21000)
                c.process(f);r=c.finish();state=c.sessions['@107'].accounting
                self.assertEqual(D(r['pairs']['@107']['equity']),state.quote_quantity+state.base_quantity*D('100.5'))
                self.assertEqual(r['pairs']['@107']['mark_exchange_ms'],WALL+21000)
            finally:c.close_resources();cap.close(False,'diagnostic')

    def test_all_resources_close_even_when_first_journal_fails(self):
        closed=[]
        def fail():closed.append('first');raise OSError('injected disk fault')
        c=HyperliquidCampaign.__new__(HyperliquidCampaign)
        c.sessions={'a':NS(journal=NS(close=fail)),'b':NS(journal=NS(close=lambda:closed.append('second')))}
        c.lease=NS(close=lambda:closed.append('lease'))
        with self.assertRaises(ExceptionGroup):c.close_resources()
        self.assertEqual(closed,['first','second','lease'])

    def test_bbo_duplicate_does_not_refresh_mid_time(self):
        o=fixture_observer();raw=dict(coin='@107',time=1000,bbo=[dict(px='99',sz='1'),dict(px='101',sz='1')])
        o.event('bbo',raw,1000);o.event('bbo',raw,4000)
        self.assertEqual(o.mids['@107'],[(1.,100.,0)])

    def test_trade_decimal_format_is_not_a_conflict(self):
        o=fixture_observer();raw=dict(coin='@107',time=1000,tid=1,side='A',px='99',sz='1')
        o.event('trades',raw,1000);o.event('trades',dict(raw,px='99.0',sz='1.00'),1001)
        self.assertEqual(len(o.trades['@107']),1);self.assertEqual(o.duplicates,1)

    def test_float_overflow_or_underflow_is_rejected(self):
        from market_data.market_files.hyperliquid_events import trade_identity,bbo_fields
        for bad in ('1e1000','1e-1000','NaN','Infinity'):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):trade_identity(dict(coin='@107',time=1,tid=1,side='A',px=bad,sz='1'),'@107')
                with self.assertRaises(ValueError):bbo_fields(dict(coin='@107',time=1,bbo=[dict(px='99',sz=bad),dict(px='101',sz='1')]),'@107')

    def test_capture_reader_never_opens_a_writer(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'cap';cap=HyperliquidRecording(p,header={});cap.append('frame',dict(x=1));cap.close()
            before={f.name:f.read_bytes() for f in p.iterdir()}
            with patch('replay.replay_files.hyperliquid_recording.DurableJournal',side_effect=AssertionError('writer forbidden')):
                self.assertEqual(len(read_recording(p)[1]),1)
            self.assertEqual(before,{f.name:f.read_bytes() for f in p.iterdir()})

    def test_rebates_credit_actual_token_and_keep_native_accounting_invariant(self):
        with tempfile.TemporaryDirectory() as d:
            h=header();h['config']['maker_fee_rate']='-0.0002'
            cap=HyperliquidRecording(Path(d)/'cap',header=h);c=HyperliquidCampaign(Path(d)/'run',h,cap)
            try:
                for f in frames():c.process(f)
                for s in c.sessions.values():
                    self.assertGreater(len(s.fill_ledger.fills),0)
                    self.assertEqual(s.accounting.base_quantity,s.fill_ledger.balances[s.instrument.base])
                    self.assertEqual(s.accounting.fees_paid_quote,D(0))
                r=c.finish();self.assertTrue(all(p['reconciliation']['status']=='RECONCILED' for p in r['pairs'].values()))
            finally:c.close_resources();cap.close(False,'diagnostic')

    def test_h1_and_native_u2_counterfactuals_share_input_and_reconcile(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);run_fixture(root/'original')
            for policy in ('H1','U2'):
                with self.subTest(policy=policy):
                    r=replay_campaign(root/'original/capture',root/policy,strategy=policy)
                    self.assertEqual(r['status'],'COUNTERFACTUAL');self.assertEqual(len(r['report']['pairs']),2)
                    self.assertTrue(all(p['reconciliation']['status']=='RECONCILED' for p in r['report']['pairs'].values()))
                    self.assertGreater(r['report']['counts'].get('simulated_fill_events',0),0)

    def test_u1_budget_and_passthrough_across_precision_magnitudes(self):
        import random
        rng=random.Random(41)
        for _ in range(250):
            sz=rng.randrange(9);price=10**rng.uniform(-4,5)
            i=replace(instruments_from_spot_meta(META,'mainnet')['@107'],sz_decimals=sz)
            cap=NS(pre_trade_capital_budget=PreTradeCapitalBudget(i.coin,D(1000),D(100000),D('.0004')))
            desired=u1_desired(i,ClosedAnchor(price,price,1,2),NS(best_bid=price*.999,best_ask=price*1.001),cap,())
            self.assertLessEqual(sum(D(str(o.quantity)) for o in desired.orders if o.side=='ASK'),D(1000))
            spent=sum(D(str(o.price))*D(str(o.quantity))*D('1.0004') for o in desired.orders if o.side=='BID')
            self.assertLessEqual(spent,D(100000))
            self.assertEqual(len({(o.side,o.price) for o in desired.orders}),len(desired.orders))

    def test_duplicate_public_trades_do_not_change_fills_or_accounting(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);baseline=run_fixture(root/'baseline')
            h=header();cap=HyperliquidRecording(root/'cap',header=h);c=HyperliquidCampaign(root/'run',h,cap)
            try:
                for f in frames():
                    c.process(f)
                    if f['channel']=='trades':c.process(copy.deepcopy(f))
                actual=c.finish()
                self.assertEqual(actual['counts']['simulated_fill_events'],baseline['counts']['simulated_fill_events'])
                self.assertEqual({s:p['accounting'] for s,p in actual['pairs'].items()},
                                 {s:p['accounting'] for s,p in baseline['pairs'].items()})
            finally:c.close_resources();cap.close()

    def test_gap_quarantines_inventory_and_replay_preserves_it(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);h=header();cap=HyperliquidRecording(root/'cap',header=h);c=HyperliquidCampaign(root/'run',h,cap)
            for f in frames():c.process(f)
            f=dict(f,channel='gap',data=dict(reason='injected disconnect'));c.process(f)
            r=c.finish();cap.close()
            self.assertTrue(r['status'].startswith('QUARANTINED'))
            self.assertTrue(all(p['paper_failed'] for p in r['pairs'].values()))
            self.assertFalse(r['portfolio']['capital_released'])
            replay=replay_campaign(root/'cap',root/'replay')
            self.assertEqual(replay['report'],r)

    def test_frozen_shortlist_cannot_rotate_or_reset_funded_sessions(self):
        with tempfile.TemporaryDirectory() as d:
            h=header();cap=HyperliquidRecording(Path(d)/'cap',header=h);c=HyperliquidCampaign(Path(d)/'run',h,cap)
            try:
                for f in frames():c.process(f)
                before={s:(id(v),v.accounting) for s,v in c.sessions.items()}
                with self.assertRaises(ValueError):c.select(f)
                self.assertEqual(before,{s:(id(v),v.accounting) for s,v in c.sessions.items()})
            finally:c.close_resources();cap.close(False,'diagnostic')

    def test_process_death_leaves_prefix_and_refuses_empty_balance_restart(self):
        import subprocess,sys
        code='''from pathlib import Path
import os,sys
from orchestration.orchestration_tests.hyperliquid_fixture import header,frames
from replay.replay_files.hyperliquid_recording import HyperliquidRecording
from orchestration.hyperliquid_campaign import HyperliquidCampaign
p=Path(sys.argv[1]);h=header();cap=HyperliquidRecording(p/'cap',header=h);c=HyperliquidCampaign(p/'run',h,cap)
for f in frames(16):c.process(f)
os._exit(0)
'''
        with tempfile.TemporaryDirectory() as d:
            subprocess.run([sys.executable,'-B','-s','-c',code,d],check=True,timeout=40)
            root=Path(d)
            with self.assertRaises(ValueError):read_recording(root/'cap')
            h,events,manifest=read_recording(root/'cap',allow_incomplete=True)
            self.assertEqual(manifest['status'],'OPEN');self.assertGreater(len(events),100)
            with self.assertRaises(ValueError):HyperliquidCampaign(root/'run',h,NS(append=lambda *a:None))

    def test_replay_checks_trajectory_not_only_final_pnl(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);run_fixture(root/'original')
            h,events,_=read_recording(root/'original/capture')
            cap=HyperliquidRecording(root/'forged',header=h);changed=False
            for kind,payload in events:
                if kind=='decision' and payload['commands'] and not changed:
                    payload=copy.deepcopy(payload);payload['commands'][0]['order']['price']+=1;changed=True
                cap.append(kind,payload)
            cap.close();self.assertTrue(changed)
            with self.assertRaisesRegex(ValueError,'REPLAY_EVENT_OR_DECISION_DIFFERS'):
                replay_campaign(root/'forged',root/'replay')
