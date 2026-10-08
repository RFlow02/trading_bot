"""Deterministic offline checks for the fixed near-zero addendum."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from research.research_files import discovery_empirical_audit as empirical
from research.research_files import discovery_gate as gate
from research.research_files import discovery_near_zero_audit as audit


class NearZeroAuditTests(unittest.TestCase):
    def test_fixed_grid_includes_every_requested_band(self):
        self.assertEqual(audit.EPSILON_BPS,(0.0,1e-14,1e-13,1e-12,1e-11,1e-10,1e-9,1e-8))

    def test_epsilon_zero_reproduces_original_sign_counts(self):
        values=[-1,-1e-15,-0.0,0,1e-15,1,None]
        original=empirical.sign_distribution(values)
        row=audit.band_profile(values)[0]
        self.assertEqual([row[k] for k in ('n_negative','n_zero_or_near_zero','n_positive','n_valid')],
                         [original[k] for k in ('n_negative','n_zero','n_positive','n_valid')])
        self.assertEqual(row['negative_ratio'],original['p_negative'])
        self.assertEqual(row['negative_ratio_outside_band'],original['q'])

    def test_negative_zero_is_exact_zero_in_every_band(self):
        for row in audit.band_profile([-0.0]):
            self.assertEqual(row['n_exact_zero'],1)
            self.assertEqual(row['n_near_zero_nonzero'],0)
            self.assertEqual(row['n_negative'],0)

    def test_signed_near_values_are_separate_from_exact_zero(self):
        row=audit.band_profile([-5e-15,0,5e-15])[1]
        self.assertEqual(row['n_zero_or_near_zero'],3)
        self.assertEqual(row['n_exact_zero'],1)
        self.assertEqual(row['n_near_negative'],1)
        self.assertEqual(row['n_near_positive'],1)

    def test_band_edges_are_inclusive_on_both_sides(self):
        row=audit.band_profile([-1e-14,1e-14,-1.0001e-14,1.0001e-14])[1]
        self.assertEqual([row[k] for k in ('n_negative','n_zero_or_near_zero','n_positive')],[1,2,1])

    def test_near_zero_count_is_monotone_and_negative_ratio_nonincreasing(self):
        rows=audit.band_profile([-1,-1e-10,-1e-12,0,1e-13,1])
        self.assertEqual([r['n_zero_or_near_zero'] for r in rows],sorted(r['n_zero_or_near_zero'] for r in rows))
        self.assertEqual([r['negative_ratio'] for r in rows],sorted((r['negative_ratio'] for r in rows),reverse=True))

    def test_valid_denominator_is_conserved(self):
        for row in audit.band_profile([-1e-12,0,1,None]):
            self.assertEqual(row['n_valid'],3)
            self.assertEqual(row['n_negative']+row['n_zero_or_near_zero']+row['n_positive'],3)

    def test_missing_nonfinite_and_non_numeric_are_excluded_not_zero(self):
        for row in audit.band_profile([None,float('nan'),float('inf'),-float('inf'),False,'0',0]):
            self.assertEqual(row['n_valid'],1)
            self.assertEqual(row['n_missing_or_invalid'],6)
            self.assertEqual(row['n_zero_or_near_zero'],1)

    def test_no_valid_observations_have_no_probabilities_or_pass(self):
        for row in audit.band_profile([None]):
            self.assertIsNone(row['negative_ratio'])
            self.assertIsNone(row['fraction_zero_or_near_zero'])
            self.assertIsNone(row['delta_negative_ratio'])
            self.assertEqual(row['d_ratio_condition'],'NOT_EVALUABLE')

    def test_conditioned_ratio_is_undefined_when_all_values_in_band(self):
        row=audit.band_profile([-1e-15,0,1e-15])[1]
        self.assertEqual(row['n_outside_band'],0)
        self.assertIsNone(row['negative_ratio_outside_band'])
        self.assertIsNone(row['delta_negative_ratio_outside_band'])

    def test_count_and_ratio_deltas_use_epsilon_zero(self):
        row=audit.band_profile([-1,-1e-15,0,1e-15,1])[1]
        self.assertEqual(row['delta_n_negative'],-1)
        self.assertEqual(row['delta_n_zero_or_near_zero'],2)
        self.assertEqual(row['delta_n_positive'],-1)
        self.assertAlmostEqual(row['delta_negative_ratio'],-.2)
        self.assertAlmostEqual(row['delta_fraction_zero_or_near_zero'],.4)

    def test_exact_threshold_parity_passes_numeric_condition(self):
        self.assertEqual(audit.band_profile([-1]*5+[1]*5)[0]['d_qualified'],'PASS')

    def test_counterfactual_flip_can_only_describe_d(self):
        row=audit.band_profile([-1]*5+[-1e-15]+[1]*4)[1]
        self.assertEqual(row['d_original_qualified'],'FAIL')
        self.assertEqual(row['d_qualified'],'PASS')
        self.assertTrue(row['d_qualified_changed'])
        self.assertNotIn('gate_result',row)

    def test_insufficient_samples_never_become_qualified_pass(self):
        row=audit.band_profile([-1,-1e-15,1])[1]
        self.assertEqual(row['d_ratio_condition'],'PASS')
        self.assertTrue(row['d_ratio_condition_changed'])
        self.assertEqual(row['d_original_qualified'],'NOT_EVALUABLE')
        self.assertEqual(row['d_qualified'],'NOT_EVALUABLE')
        self.assertFalse(row['d_qualified_changed'])

    def test_insufficient_original_duration_is_not_promoted(self):
        rows=audit.band_profile([0]*20,observation_sufficient=False)
        self.assertTrue(all(row['d_qualified']=='NOT_EVALUABLE' for row in rows))

    def test_explicit_sufficiency_is_required(self):
        with self.assertRaises(ValueError):
            audit.band_profile([0]*10,observation_sufficient='yes')

    def test_threshold_and_floor_are_read_from_gate_configuration(self):
        with patch.dict(gate.GATE_CONFIG,max_negative_post_fill_ratio=.4,min_samples_per_side_horizon=11):
            row=audit.band_profile([-1]*5+[1]*5)[0]
        self.assertEqual(row['d_ratio_condition'],'FAIL')
        self.assertEqual(row['d_qualified'],'NOT_EVALUABLE')

    def test_cohorts_and_window_identity_are_preserved_separately(self):
        cells={f'{side}:{h}s':[0]*10 for side in ('BID','ASK') for h in (1,5)}
        cal=audit.window_profiles('cal','CALIBRATION',cells,observation_sufficient=True)
        clean=audit.window_profiles('test','CLEAN_TEST',cells,observation_sufficient=True)
        self.assertEqual((cal['window_id'],cal['cohort']),('cal','CALIBRATION'))
        self.assertEqual((clean['window_id'],clean['cohort']),('test','CLEAN_TEST'))
        self.assertEqual(len(clean['cells']),4)

    def test_unknown_cohort_or_missing_cell_is_rejected(self):
        with self.assertRaises(ValueError):
            audit.window_profiles('w','UNKNOWN',{},observation_sufficient=True)
        with self.assertRaises(empirical.AuditError):
            audit.window_profiles('w','CLEAN_TEST',{},observation_sufficient=True)

    def test_reference_reader_reuses_validation_and_never_writes_source(self):
        config=gate.campaign_configuration(30)
        fill={'event_type':'FILL','symbol':'A/USDT','side':'BID',**config['gate']['reference_cell'],
              'capital_budget_usdt_decimal':'30','post_fill_move_1s_bps':-1e-15,'post_fill_move_5s_bps':None}
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'journal.jsonl'
            path.write_text(json.dumps(fill)+'\n',encoding='utf-8')
            before=path.read_bytes()
            result=audit.read_reference_values(path,('A/USDT',),config,expected_rows=1,expected_fills=1)
            self.assertEqual(path.read_bytes(),before)
            self.assertEqual(result['values']['A/USDT|BID|1s'],[-1e-15])
            self.assertEqual(result['values']['A/USDT|BID|5s'],[None])

    def test_reference_reader_rejects_missing_fields_and_wrong_counts(self):
        config=gate.campaign_configuration(30)
        row={'event_type':'FILL','symbol':'A','side':'BID',**config['gate']['reference_cell'],'capital_budget_usdt_decimal':'30'}
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'journal.jsonl'; path.write_text(json.dumps(row)+'\n')
            with self.assertRaisesRegex(empirical.AuditError,'POST_FILL_FIELDS_NOT_AVAILABLE'):
                audit.read_reference_values(path,('A',),config,expected_rows=1,expected_fills=1)

    def test_public_analysis_leaves_configuration_and_inputs_unchanged(self):
        before=deepcopy(gate.GATE_CONFIG); values=[-1e-15,0,1]
        with patch('socket.socket',side_effect=AssertionError('network')):
            audit.band_profile(values)
        self.assertEqual(gate.GATE_CONFIG,before)
        self.assertEqual(values,[-1e-15,0,1])

    def test_reproducibility_for_lists_and_one_shot_generators(self):
        values=[-1e-12,0,1e-14,None]
        self.assertEqual(audit.band_profile(values),audit.band_profile(iter(values)))

    def test_process_and_hash_seed_reproducibility(self):
        import os
        command=[sys.executable,'-B','-c',
                 'import json; from research.research_files.discovery_near_zero_audit import band_profile; '
                 'print(json.dumps(band_profile([-1e-12,0,1e-14,None]),sort_keys=True))']
        outputs=[subprocess.check_output(command,env={**os.environ,'PYTHONHASHSEED':seed},
                                         cwd=Path(__file__).resolve().parents[2]) for seed in ('0','12345')]
        self.assertEqual(outputs[0],outputs[1])

    def test_exact_arithmetic_on_equal_original_mids_is_zero(self):
        for side in ('BID','ASK'):
            result=audit.independent_arithmetic(.997,1,1,side)
            self.assertTrue(result['exact_reference_is_zero'])
            self.assertEqual(result['original_float_bps'],0)
            self.assertFalse(result['nonzero_from_final_arithmetic_on_zero_reference'])

    def test_nonzero_small_exact_reference_is_not_automatically_noise(self):
        result=audit.independent_arithmetic(1,1,1+2**-52,'BID')
        self.assertFalse(result['exact_reference_is_zero'])
        self.assertGreater(result['exact_reference_bps'],0)
        self.assertFalse(result['nonzero_from_final_arithmetic_on_zero_reference'])

    def test_exact_reference_respects_side_and_has_no_roundoff(self):
        bid=audit.independent_arithmetic(2,2,2.25,'BID')
        ask=audit.independent_arithmetic(2,2,2.25,'ASK')
        self.assertEqual(bid['exact_reference_bps'],1250)
        self.assertEqual(ask['exact_reference_bps'],-1250)
        self.assertEqual(bid['absolute_arithmetic_difference_bps'],0)

    def test_arithmetic_invalid_operands_are_not_zero(self):
        for price in (None,0,float('nan'),float('inf'),True):
            with self.assertRaises(ValueError):
                audit.independent_arithmetic(price,1,1,'BID')


if __name__=='__main__':
    unittest.main()
