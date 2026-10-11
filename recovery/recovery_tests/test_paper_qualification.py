"""Qualification diagnostics preserve native execution and fail-closed owners."""
from pathlib import Path
from decimal import Decimal
import sqlite3
import tempfile
import unittest

from paper_execution.paper_files.paper_exchange import PaperExchange
from recovery.recovery_benchmarks.benchmark_paper_qualification import trajectory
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
        self.assertEqual(result['fault_health']['reconciliation']['cause'],'RECONCILIATION_UNRESOLVED')
        self.assertIn('RECONCILIATION_UNAVAILABLE',result['fault_risk_reasons'])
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
