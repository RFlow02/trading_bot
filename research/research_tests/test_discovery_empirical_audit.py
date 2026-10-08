"""Offline regression checks for empirical evidence interpretation."""

from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from research.research_files import discovery_empirical_audit as audit
from research.research_files.discovery_gate import campaign_configuration, GATE_CONFIG
from research.research_tests.test_discovery_manager import passing_report, SYMBOL


class EmpiricalAuditTests(unittest.TestCase):
    def setUp(self):
        self.config = campaign_configuration(30)

    def fill(self, **updates):
        return {"event_type": "FILL", "symbol": SYMBOL, "side": "BID",
                **GATE_CONFIG["reference_cell"], "capital_budget_usdt_decimal": "30",
                "post_fill_move_1s_bps": 0, "post_fill_move_5s_bps": -1, **updates}

    def stream(self, rows, **kwargs):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"journal.jsonl"
            path.write_text(''.join(json.dumps(row)+'\n' for row in rows),encoding="utf-8")
            before = path.read_bytes()
            result = audit.stream_fill_metrics(path,(SYMBOL,),self.config,**kwargs)
            self.assertEqual(path.read_bytes(),before)
            return result

    def test_exact_zero_and_negative_zero_are_zero_without_epsilon(self):
        result = audit.sign_distribution([-1,0,-0.0,1,-1e-300,1e-300])
        self.assertEqual([result[k] for k in ('n_negative','n_zero','n_positive','n_valid')],[2,2,2,6])
        self.assertEqual(result['q'],.5)

    def test_missing_nonfinite_boolean_and_strings_are_not_zero(self):
        result = audit.sign_distribution([None,float('nan'),float('inf'),-float('inf'),True,'0',0])
        self.assertEqual(result['n_missing_or_invalid'],6)
        self.assertEqual(result['n_valid'],1)
        self.assertEqual(result['z'],1)

    def test_q_is_not_evaluable_when_every_valid_move_is_zero(self):
        result = audit.sign_distribution([0,0])
        self.assertEqual(result['q'],'NOT_EVALUABLE')
        self.assertEqual(result['p_negative'],0)
        self.assertEqual(result['n_nonzero'],0)

    def test_empty_observations_are_not_missing_artifacts_or_zero_probabilities(self):
        result = audit.sign_distribution([])
        self.assertEqual(result['n_valid'],0)
        for key in ('p_negative','z','p_positive','q'):
            self.assertEqual(result[key],'NOT_EVALUABLE')

    def test_sign_counts_reconcile_and_conditional_identity_holds(self):
        result = audit.sign_distribution([-1]*3+[0]*4+[1]*2+[None])
        self.assertEqual(result['n_negative']+result['n_zero']+result['n_positive'],result['n_valid'])
        self.assertAlmostEqual(result['p_negative'],(1-result['z'])*result['q'])
        self.assertEqual(result['n_nonzero'],5)

    def test_inventory_uses_symbol_and_session_and_separates_calibration(self):
        events = [dict(event_type='PRE_CAMPAIGN_CALIBRATION',campaign_id='c',symbol='A',session_id='s'),
                  dict(event_type='PRE_CAMPAIGN_CALIBRATION',campaign_id='c',symbol='B',session_id='s'),
                  dict(event_type='GATE_EVALUATED',campaign_id='c',symbol='A',session_id='t')]
        result = audit.window_inventory(events)
        self.assertEqual([w['cohort'] for w in result['windows']],['CALIBRATION','CALIBRATION','CLEAN_TEST'])
        self.assertEqual(len(result['windows']),3)

    def test_voided_acquisition_and_rejection_are_never_market_windows(self):
        result = audit.window_inventory([dict(event_type=k) for k in
                                         ('RUN_VOIDED','ACQUISITION_FAILED','REGISTRATION_REJECTED')])
        self.assertEqual(result['windows'],[])
        self.assertEqual(len(result['excluded_events']),3)

    def test_duplicate_window_identity_is_not_counted_twice(self):
        event = dict(event_type='GATE_EVALUATED',campaign_id='c',symbol='A',session_id='s')
        with self.assertRaisesRegex(audit.AuditError,'DUPLICATE_WINDOW'):
            audit.window_inventory([event,event])

    def test_missing_artifact_is_explicit_and_never_created(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'missing'
            self.assertEqual(audit.verify_artifact(path,'0'*64)['status'],'NOT_AVAILABLE')
            self.assertFalse(path.exists())

    def test_hash_mismatch_is_explicit_and_bytes_are_unchanged(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'artifact'
            path.write_bytes(b'original')
            verified = audit.verify_artifact(path)
            self.assertEqual(verified['status'],'HASH_RECORDED_NO_DECLARATION')
            self.assertEqual(audit.verify_artifact(path,verified['actual_sha256'])['status'],'VERIFIED')
            self.assertEqual(audit.verify_artifact(path,'0'*64)['status'],'HASH_MISMATCH')
            self.assertEqual(path.read_bytes(),b'original')

    def test_reference_is_exact_and_alternative_cannot_substitute(self):
        report = passing_report()
        self.assertEqual(audit.select_reference(report,SYMBOL,self.config)['symbol'],SYMBOL)
        report['stateful_queue_free_proxy']['scenarios'][0]['distance_bps']=1
        with self.assertRaisesRegex(audit.AuditError,'REFERENCE_CELL_MISSING'):
            audit.select_reference(report,SYMBOL,self.config)

    def test_duplicate_reference_is_rejected(self):
        report = passing_report()
        report['stateful_queue_free_proxy']['scenarios'] *= 2
        with self.assertRaisesRegex(audit.AuditError,'DUPLICATED'):
            audit.select_reference(report,SYMBOL,self.config)

    def test_stream_separates_side_horizon_and_filters_other_scenarios(self):
        result = self.stream([self.fill(),self.fill(side='ASK',post_fill_move_1s_bps=1,post_fill_move_5s_bps=None),
                              self.fill(distance_bps=1),self.fill(symbol='OTHER')])
        self.assertEqual(result['cells'][f'{SYMBOL}|BID|1s']['n_zero'],1)
        self.assertEqual(result['cells'][f'{SYMBOL}|BID|5s']['n_negative'],1)
        self.assertEqual(result['cells'][f'{SYMBOL}|ASK|1s']['n_positive'],1)
        self.assertEqual(result['cells'][f'{SYMBOL}|ASK|5s']['n_missing_or_invalid'],1)
        self.assertEqual(result['total_fills'],4)

    def test_missing_postfill_field_does_not_become_missing_observation(self):
        row = self.fill()
        del row['post_fill_move_1s_bps']
        with self.assertRaisesRegex(audit.AuditError,'POST_FILL_FIELDS_NOT_AVAILABLE'):
            self.stream([row])

    def test_stream_checks_capital_and_global_row_counts(self):
        with self.assertRaisesRegex(audit.AuditError,'FILL_CAPITAL_MISMATCH'):
            self.stream([self.fill(capital_budget_usdt_decimal='31')])
        with self.assertRaisesRegex(audit.AuditError,'JOURNAL_ROW_COUNT_MISMATCH'):
            self.stream([self.fill()],expected_rows=2)
        with self.assertRaisesRegex(audit.AuditError,'JOURNAL_FILL_COUNT_MISMATCH'):
            self.stream([self.fill()],expected_fills=2)

    def test_count_match_must_be_exact_and_mismatch_is_not_authoritative(self):
        stats = audit.sign_distribution([-1,0])
        original = {'valid_post_fill_move_1s_samples':3,'negative_post_fill_move_1s_ratio':.5}
        result = audit.compare_original(stats,original,1)
        self.assertEqual(result['status'],'MISMATCH')
        self.assertFalse(result['authoritative_reconstruction'])
        self.assertEqual(original['valid_post_fill_move_1s_samples'],3)

    def test_fraction_matches_original_definition_and_reports_mismatch(self):
        stats = audit.sign_distribution([-1,0,1])
        original = {'valid_post_fill_move_1s_samples':3,'negative_post_fill_move_1s_ratio':1/3}
        self.assertEqual(audit.compare_original(stats,original,1)['status'],'MATCH')
        original['negative_post_fill_move_1s_ratio'] += 1e-10
        self.assertEqual(audit.compare_original(stats,original,1)['status'],'MISMATCH')

    def test_no_valid_samples_match_original_none_ratio(self):
        result = audit.compare_original(audit.sign_distribution([None]),
                                        {'valid_post_fill_move_1s_samples':0,'negative_post_fill_move_1s_ratio':None},1)
        self.assertEqual(result['status'],'MATCH')

    def test_gate_diagnostics_agree_with_actual_evaluator_at_boundaries(self):
        result = audit.diagnose_gate(passing_report(),SYMBOL,self.config,capture_valid=True)
        self.assertEqual(result['outcome']['result'],'PASS')
        self.assertEqual([v['state'] for v in result['criteria'].values()],['PASS']*7)
        self.assertEqual(len(result['criteria']['C']['parts']),4)
        self.assertEqual(len(result['criteria']['D']['parts']),4)
        self.assertEqual(len(result['criteria']['E']['parts']),2)

    def test_missing_evidence_precedes_failure_but_failed_subconditions_remain(self):
        report = passing_report()
        sides = report['stateful_queue_free_proxy']['scenarios'][0]['sides']
        sides['BID']['ALL']['valid_post_fill_move_1s_samples']=9
        sides['ASK']['ALL']['negative_post_fill_move_5s_ratio']=.6
        result = audit.diagnose_gate(report,SYMBOL,self.config,capture_valid=True)
        self.assertEqual(result['outcome']['result'],'NOT_EVALUABLE')
        self.assertEqual(result['criteria']['B']['state'],'NOT_EVALUABLE')
        self.assertEqual(result['criteria']['D']['parts']['ASK:5s']['state'],'FAIL')

    def test_missing_ratio_is_not_a_pass_and_d_retains_other_failures(self):
        report = passing_report()
        sides = report['stateful_queue_free_proxy']['scenarios'][0]['sides']
        sides['BID']['ALL']['negative_post_fill_move_1s_ratio']=None
        sides['ASK']['ALL']['negative_post_fill_move_5s_ratio']=.6
        result = audit.diagnose_gate(report,SYMBOL,self.config,capture_valid=True)
        self.assertEqual(result['criteria']['D']['state'],'NOT_EVALUABLE')
        self.assertEqual(result['criteria']['D']['parts']['ASK:5s']['state'],'FAIL')

    def test_short_duration_and_wrong_spread_definition_are_not_evaluable(self):
        report = passing_report()
        report['stateful_queue_free_proxy']['scenarios'][0]['inventory']['observation_monotonic_ms']=100
        report['window_spread_p50_bps']['definition']={}
        result = audit.diagnose_gate(report,SYMBOL,self.config,capture_valid=True)
        self.assertEqual(result['criteria']['B']['state'],'NOT_EVALUABLE')
        self.assertEqual(result['criteria']['C']['state'],'NOT_EVALUABLE')

    def test_capital_rejection_is_not_relabelled_as_official_fail(self):
        report = passing_report()
        report['stateful_queue_free_proxy']['scenarios'][0]['capital_budget_usdt_decimal']='31'
        result = audit.diagnose_gate(report,SYMBOL,self.config,capture_valid=True)
        self.assertEqual(result['outcome']['result'],'REJECTED')
        self.assertEqual(result['criteria']['A']['state'],'FAIL')
        self.assertEqual(result['criteria']['D']['state'],'NOT_VERIFIED')

    def test_registry_result_reasons_and_metrics_are_compared_separately(self):
        outcome = audit.diagnose_gate(passing_report(),SYMBOL,self.config,capture_valid=True)['outcome']
        event = deepcopy(outcome)
        self.assertTrue(all(audit.registry_concordance(outcome,event).values()))
        event['metrics']['tolerance_bps']=999
        self.assertFalse(audit.registry_concordance(outcome,event)['metrics_match'])

    def test_frozen_config_is_unchanged_and_gate_diagnostics_need_no_network(self):
        before = deepcopy(GATE_CONFIG)
        with patch('socket.socket',side_effect=AssertionError('network')):
            audit.diagnose_gate(passing_report(),SYMBOL,self.config,capture_valid=True)
        self.assertEqual(GATE_CONFIG,before)


if __name__ == '__main__':
    unittest.main()
