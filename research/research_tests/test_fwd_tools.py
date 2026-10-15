"""FWD tools: frozen policy, maker restoration, manifests and offline sampler."""
import json
import hashlib
from decimal import Decimal
from types import SimpleNamespace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import UUID

from integration.integration_files.risk_inputs_builder import require_timed_health_config
from market_data.market_files.mexc_feed_evidence import ReceiveClock
from paper_execution.paper_files.paper_models import PlaceArrivalPolicy, TopOfBookUpdate
from recovery.recovery_files import fresh_session
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files.state_bridge import restore_owners
from recovery.recovery_files.history_inspection import inspect_recovery_history
from recovery.recovery_files.paper_reconciliation import reconcile_paper_state,ComparisonStatus
from recovery.recovery_tests.test_supervised_session import initialize,cycle,private_session
from research.ER05_E2A_TEMPORAL_ACQUISITION.capture import verify_bundle
from research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.runner import catalog_protocol_sha,leaf_differences,EXECUTION_SECTIONS
from research.ER05_FWD01_LIVE_PAPER_VALIDATION.evidence import manifest,verify_manifest
from research.ER05_FWD01_LIVE_PAPER_VALIDATION.journal_report import classify_mismatches
from research.ER05_FWD01_LIVE_PAPER_VALIDATION.rest_sampler import sample,validate
from research.ER05_FWD01_LIVE_PAPER_VALIDATION.prospective import capture_validity
from research.ER05_FWD01_LIVE_PAPER_VALIDATION.rest_x0_check import check_sampler


class FwdToolsTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='stark-fwd-tools-')
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.owner=RecoveryCoordinator()
        self.addCleanup(lambda: private_session(self.owner) is not None and private_session(self.owner)._close())

    def test_maker_policy_is_durable_and_rejects_crossed_arrival_after_replay(self):
        initial=initialize(self.owner,self.root/'domain',place_arrival_policy=PlaceArrivalPolicy.MAKER_ONLY_REJECT_CROSSED)
        cycle(self.owner,events=(TopOfBookUpdate('BTC/USDT',98.,98.01,1020),))
        session=private_session(self.owner)
        restored=restore_owners(initial.journal_path,session.risk.risk_config,verified_genesis=session.genesis)
        self.assertIs(restored.place_arrival_policy,PlaceArrivalPolicy.MAKER_ONLY_REJECT_CROSSED)
        self.assertTrue(any(o.status.value=='REJECTED' for o in restored.order_store.orders_by_client_id.values()))
        self.assertEqual(session.paper.place_arrival_policy,restored.place_arrival_policy)
        inspection=inspect_recovery_history(initial.journal_path,session.risk.risk_config,verified_genesis=session.genesis)
        self.assertIs(reconcile_paper_state(inspection,session.paper).global_status,ComparisonStatus.MATCH)

    def test_default_genesis_omits_maker_policy_and_explicit_default_is_identical(self):
        payloads=[]
        for index,kwargs in enumerate(({},dict(place_arrival_policy=PlaceArrivalPolicy.HISTORICAL_REST))):
            owner=RecoveryCoordinator()
            try:
                with patch.object(fresh_session,'uuid4',return_value=UUID(int=7)):
                    initialize(owner,self.root/f'd{index}',**kwargs)
                payloads.append(private_session(owner).genesis.payload_json)
            finally:
                if private_session(owner): private_session(owner)._close()
        self.assertEqual(payloads[0],payloads[1])
        self.assertNotIn('place_arrival_policy',json.loads(payloads[0])['configuration'])

    def test_maker_rejection_before_ack_remains_coherent_pending_new(self):
        initial=initialize(self.owner,self.root/'domain',place_arrival_policy=PlaceArrivalPolicy.MAKER_ONLY_REJECT_CROSSED)
        cycle(self.owner,target=1045,events=(TopOfBookUpdate('BTC/USDT',98.,98.01,1020),))
        session=private_session(self.owner)
        inspection=inspect_recovery_history(initial.journal_path,session.risk.risk_config,verified_genesis=session.genesis)
        self.assertIs(reconcile_paper_state(inspection,session.paper).global_status,ComparisonStatus.MATCH)
        cycle(self.owner,now=1045,target=1100)

    def test_manifest_refuses_changes_and_unexplained_mismatch_invalidates(self):
        (self.root/'data').write_bytes(b'original')
        expected=manifest(self.root)
        verify_manifest(self.root,expected)
        (self.root/'data').write_bytes(b'altered')
        with self.assertRaises(ValueError): verify_manifest(self.root,expected)
        self.assertFalse(classify_mismatches([dict(classification='UNEXPLAINED',explanation='pending',witness='a/b')]))
        with self.assertRaises(ValueError): classify_mismatches([dict(classification='BOOK_BUILDER',explanation='',witness='')])

    def test_derived_catalog_is_bound_to_new_protocol_only_after_declared_differences(self):
        parent=Path(__file__).resolve().parents[1]/'ER05_E3B4_ECONOMIC_DIAGNOSTICS/PROTOCOL.json'
        raw=parent.read_bytes()
        protocol=json.loads(raw)
        parent_sha=hashlib.sha256(raw).hexdigest()
        protocol['input_manifest_sha256']='1'*64
        protocol['derived_from']=dict(protocol_sha256=parent_sha,declared_differences=sorted(
            d for key in EXECUTION_SECTIONS for d in leaf_differences(json.loads(raw).get(key),protocol.get(key),key)))
        self.assertEqual(catalog_protocol_sha(protocol,'2'*64,parent),parent_sha)
        protocol['derived_from']['catalog_binding']='DERIVED_PROTOCOL_V1'
        self.assertEqual(catalog_protocol_sha(protocol,'2'*64,parent),'2'*64)
        protocol['policy']['capital']['quote']=999
        with self.assertRaises(ValueError):catalog_protocol_sha(protocol,'2'*64,parent)

    def test_invalid_capture_is_rejected_before_economic_analysis(self):
        health=dict(complete=True,dropped_event_count=0,rejected_event_count=0)
        capture=dict(status='COMPLETE',recorder_health=health,blocked_invalid_records=0,record_truncated=False,
                     recovery_attempts={},receive_window_seconds=7200)
        summary=dict(format='ER05_E2A_RUN_V1',status='COMPLETED_RECEIVE_WINDOW',capture=capture,errors=[],
                     raw_frame_rows_persisted=12,raw_frame_rows_drained=12,raw_frame_total_received=12)
        self.assertEqual(capture_validity(summary,dict(duration_seconds=7200))['status'],'VALID_CAPTURE')
        for field,value in (('status','FAILED'),('receive_window_seconds',3391),('blocked_invalid_records',1)):
            with self.subTest(field=field),self.assertRaises(ValueError):
                capture_validity(dict(summary,capture=dict(capture,**{field:value})),dict(duration_seconds=7200))

    def test_sampler_uses_bounded_get_fixture_raw_bytes_no_retry_and_valid_manifest(self):
        config=dict(schema='STARK_FWD_REST_SAMPLER_V1',duration_s=61,interval_s=60,max_requests=2,
                    max_response_bytes=1024,max_total_bytes=2048,timeout_s=1)
        now=[0]
        def clock(): return ReceiveClock(now[0],now[0],now[0])
        def wait(seconds): now[0]+=int(seconds*1_000_000_000)
        payload=b'[ {"id": null, "price":"1.00"} ]'
        calls=[]
        result=sample(config,self.root/'sampler',request=lambda *a:(calls.append(a) or payload),clock=clock,wait=wait)
        self.assertEqual(result['attempts'],2)
        self.assertEqual((self.root/'sampler/response_0001.raw.json').read_bytes(),payload)
        verify_bundle(self.root/'sampler')
        with self.assertRaises(ValueError): validate(dict(config,interval_s=1))
        calls=[]
        result=sample(config,self.root/'oversize',request=lambda *a:(calls.append(a) or b'x'*1025),clock=clock,wait=wait)
        self.assertEqual(len(calls),1)

    def test_sampler_comparison_does_not_match_opposite_trade_sides(self):
        config=dict(schema='STARK_FWD_REST_SAMPLER_V1',duration_s=1,interval_s=60,max_requests=1,
                    max_response_bytes=1024,max_total_bytes=2048,timeout_s=1)
        sample(config,self.root/'sides',request=lambda *a:b'[{"time":100,"price":"1","qty":"2","tradeType":"ASK"}]',
               clock=lambda:ReceiveClock(0,0,0),wait=lambda _:None)
        run=self.root/'input'
        run.mkdir()
        (run/'frames.ndjson').write_text('{}\n')
        trade=SimpleNamespace(trade_id='native',exchange_timestamp_ms=100,price=SimpleNamespace(value=Decimal(1)),
                              quantity=SimpleNamespace(value=Decimal(2)),trade_type=1)
        frame=SimpleNamespace(symbol='ETH/USDT',envelope=SimpleNamespace(trades=[trade]))
        with patch('research.ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION.source.NativeSource',return_value=[frame]):
            self.assertEqual(check_sampler(run,self.root/'sides')['comparison'],{'STANDARD:NO_MATCH_IN_WINDOW':1})
            trade.trade_type=2
            self.assertEqual(check_sampler(run,self.root/'sides')['comparison'],{'STANDARD:MATCH':1})
