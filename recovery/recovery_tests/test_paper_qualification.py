"""Qualification diagnostics preserve native execution and fail-closed owners."""
from pathlib import Path
from decimal import Decimal
import sqlite3
import tempfile
import unittest

from paper_execution.paper_files.paper_exchange import PaperExchange
from paper_execution.paper_files.oms_paper_adapter import PaperLatencyConfig
from recovery.recovery_benchmarks.benchmark_paper_qualification import confirmation_horizon, trajectory
from recovery.recovery_files import fresh_session as fresh
from recovery.recovery_files.durable_journal import DurableJournal
from recovery.recovery_files.session_ownership import SessionLease
from risk.risk_files.risk_models import HealthState


class PaperQualificationTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix='stark-d14b0-test-')
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)

    def test_instrumentation_preserves_real_owner_state_and_all_patches_are_released(self):
        original=(sqlite3.connect,PaperExchange.advance_to,DurableJournal.append,fresh.begin_recovery_cycle)
        measured=trajectory(self.root/'measured','timed_fills',max_checkpoint=10,reconciliation_repeats=1)
        native=trajectory(self.root/'native','timed_fills',max_checkpoint=10,reconciliation_repeats=1,instrumented=False)
        self.assertEqual((sqlite3.connect,PaperExchange.advance_to,DurableJournal.append,fresh.begin_recovery_cycle),original)
        self.assertEqual(measured['normalized_final_state_sha256'],native['normalized_final_state_sha256'])
        self.assertEqual(measured['accounting'],native['accounting'])
        self.assertEqual(measured['counts'],native['counts'])
        self.assertEqual(measured['journal_records'],45)
        self.assertGreater(measured['counts']['FILL_RECEIVED'],0)
        self.assertTrue(measured['quarantine'])
        self.assertFalse(measured['clean_halt'])
        for sample in measured['samples']:
            self.assertGreater(sample['durations_ms']['commit_RECOVERY_STATE_CHECKPOINT'],0)
            self.assertGreater(sample['durations_ms']['D_to_completion'],0)
            self.assertGreaterEqual(sample['durations_ms']['end_to_end'],sample['durations_ms']['D_to_completion'])

    def test_timed_cancel_is_not_confirmation_and_next_cutoff_denies_unresolved_reconciliation(self):
        result=trajectory(self.root/'cancel','timed_fills',max_checkpoint=10,reconciliation_repeats=1,churn_timed=True)
        self.assertEqual(result['aborted_at_checkpoint'],3)
        self.assertEqual(result['completed_cycles'],3)
        self.assertEqual(result['journal_records'],13)
        self.assertEqual(result['counts']['CANCEL'],2)
        self.assertEqual(result['counts'].get('CANCEL_CONFIRMED',0),0)
        self.assertIs(result['fault_health']['reconciliation']['state'],HealthState.UNAVAILABLE)
        # D1.4B-1: the pending is now identified as Paper-scheduled, but the native
        # fixture deadline (100 ms < 200 ms cadence) has expired: still denied.
        self.assertEqual(result['fault_health']['reconciliation']['cause'],'RECONCILIATION_CANCEL_PENDING')
        self.assertIn('RECONCILIATION_UNAVAILABLE',result['fault_risk_reasons'])
        self.assertIn('CANCEL_PENDING_TIMEOUT',result['fault_risk_reasons'])
        self.assertTrue(result['quarantine'])
        self.assertFalse(result['clean_halt'])
        self.assertEqual(result['quarantine_reason'],'CYCLE_FAILED')
        self.assertTrue(Path(result['journal_path']).is_file())

    def test_offline_churn_exercises_confirmed_cancels_fills_and_retains_nonflat_quarantine(self):
        result=trajectory(self.root/'offline','offline_churn',max_checkpoint=10,reconciliation_repeats=1)
        self.assertEqual(result['completed_cycles'],11)
        self.assertEqual(result['journal_records'],45)
        self.assertGreater(result['counts']['CANCEL'],0)
        self.assertEqual(result['counts']['CANCEL'],result['counts']['CANCEL_CONFIRMED'])
        self.assertGreater(result['counts']['partial_fill_responses'],0)
        self.assertTrue(result['quarantine'])
        self.assertFalse(result['clean_halt'])
        self.assertNotEqual(Decimal(result['accounting']['base_quantity']),Decimal(0))
        lease=SessionLease(Path(result['journal_path']).parent.parent)
        lease.require_owned()
        lease.close()

    def test_flat_no_effects_can_cleanly_halt_without_qualifying_live_clock(self):
        result=trajectory(self.root/'flat','timed_flat',max_checkpoint=0,reconciliation_repeats=2)
        self.assertEqual(result['completed_cycles'],1)
        self.assertEqual(result['journal_records'],5)
        self.assertEqual(result['counts'].get('PLACE',0),0)
        self.assertTrue(result['clean_halt'])
        self.assertFalse(result['quarantine'])
        self.assertTrue(result['synthetic_clock_feed'])
        self.assertFalse(result['private_or_public_IO'])

    def test_timed_churn_progresses_through_restricted_cycles_without_new_orders(self):
        result=trajectory(self.root/'churn','timed_churn',max_checkpoint=10,reconciliation_repeats=1,trace_all=True)
        self.assertEqual(result['completed_cycles'],11)
        self.assertEqual(result['journal_records'],45)
        self.assertEqual(result['counts']['CANCEL'],6)
        self.assertEqual(result['counts']['CANCEL_CONFIRMED'],4)  # the cycle-10 CANCELs remain pending
        self.assertEqual(result['counts']['restricted_cycles'],2)
        for cycle in result['all_cycles']:
            if cycle['counts']['restricted_cycles']:
                self.assertEqual(cycle['counts'].get('PLACE',0),0)
                self.assertEqual(cycle['counts']['CANCEL_CONFIRMED'],2)
        causes={sample['reconciliation_cause'] for sample in result['samples']}
        self.assertEqual(causes,{'FRESH_OWNERS_VERIFIED','CURRENT_RECONCILIATION_MATCH','RECONCILIATION_CANCEL_PENDING'})
        self.assertEqual(result['quarantine_reason'],'HALT_NOT_CLEAN')
        self.assertFalse(result['clean_halt'])

    def test_confirmation_horizon_reproduces_fixture_and_exposes_candidate_deadlines(self):
        latency=PaperLatencyConfig(40,70,30,60)
        fixture=confirmation_horizon(rtt_ms=20,quantization_ms=1,server_event_skew_ms=5,drift_ppm=100,
            publication_delay_ms=50,routing_budget_ms=20,max_step_ms=200,cadence_ms=200,latency=latency)
        # Native reproducer: F=1213, C=304, CANCEL_EFFECTIVE 1577, observed the next cycle.
        self.assertEqual(fixture['compensation_ms'],304)
        self.assertEqual(fixture['effect_after_route_frontier_ms']['cancel_effective'],1577-1213)
        self.assertEqual(fixture['observable']['cancel_effective']['cycles_after_route'],1)
        candidate=confirmation_horizon(rtt_ms=280.87,quantization_ms=1,server_event_skew_ms=50,drift_ppm=100,
            publication_delay_ms=1000,routing_budget_ms=20,max_step_ms=200,cadence_ms=200,latency=latency)
        waits={name:value['local_ms_after_route'] for name,value in candidate['observable'].items()}
        self.assertEqual(waits,dict(place_arrival=1600,place_ack=1600,cancel_arrival=1600,cancel_effective=1600))
        self.assertGreater(min(waits.values()),100)  # D1.4A candidate pending_new/cancel_pending deadlines
