"""Rooted native timing, tail forgery, finite final segments and normal drain."""
from contextlib import closing
from dataclasses import asdict
import json
from pathlib import Path
import sqlite3

from integration.integration_files.epoch_clock import EpochQualification, ExchangeEpoch, epoch_id
from recovery.recovery_files.durable_journal import _canonical_payload
from recovery.recovery_files.epoch_journal import TRANSITION, campaign_sha256
from recovery.recovery_files import fresh_session
from recovery.recovery_files.fresh_session import FreshSessionError
from recovery.recovery_files.state_bridge import RecoveryStateError
from recovery.recovery_files.streaming_replay import replay_journal
from recovery.recovery_tests.epoch_fixture import campaign, candidate, observation
from recovery.recovery_tests.test_multi_epoch_carry import _Carry
from recovery.recovery_tests.test_multi_epoch_session import _MultiEpoch
from recovery.recovery_tests import test_multi_epoch_session as session_fixtures
from recovery.recovery_tests.test_supervised_session import private_session


class ForecastTests(_Carry):
    def pending(self,name,**changes):
        session=self.boot(name,**changes)
        for i in range(3):self.step(i)
        return session

    def test_arming_forecast_starts_after_a_physical_observation_bracket(self):
        """Before any decision the first forecast slot is the observation's END, never its start:
        real clocks have nonzero brackets (a zero-width synthetic clock hides the difference)."""
        session=self.boot('arming')
        observed=observation(95,width_ns=200)
        forecast=session._segment_forecast(session._cursor().view,observed,first_decision_delay_ms=0)
        self.assertNotIn('reason',forecast)
        self.assertEqual(forecast['first_decision_monotonic_ns'],observed.monotonic_after_ns)

    def test_final_segment_is_bounded_by_remaining_total_cycles(self):
        session=self.pending('last',segment=20,policy=dict(max_total_cycles=10))
        cursor=session._cursor();value=campaign(533,555,width=20)
        epoch=ExchangeEpoch(1,candidate(value,10000),campaign_sha256(value),cursor.active_id)
        view=EpochQualification(cursor.local,epoch,epoch_id(session.session_id,cursor.root,epoch))
        forecast=session._segment_forecast(view,observation(561))
        self.assertEqual(forecast['cycles'],7)
        self.assertTrue(forecast['sufficient'])
        self.assertEqual(cursor.policy['timing']['latency'],asdict(session.fixed['latency_config']))

    def test_clock_margin_drain_closes_openings_but_ordinary_cycles_own_cancels(self):
        session=self.pending('drain')
        self.owner.request_clock_drain()
        result=self.step(3)
        self.assertTrue(result.opening['window_closed'])
        self.assertFalse(result.opening['allowed'])
        self.assertTrue(session.openings_closed)
        self.assertTrue(all(c.command.command_type.value!='PLACE'
            for c in result.step.decision_result.oms_result.prepared_commands))

    def test_self_consistent_control_tail_cannot_forge_forecast_claims(self):
        cases=dict(cycles=lambda f:f.update(cycles=f['cycles']+1),
                   reserve=lambda f:f.update(reserve_fits=False),
                   ack=lambda f:f.update(pending_new_candidate_ms=1),
                   age=lambda f:f['pending_effects'][0].update(age_ms=0),
                   first=lambda f:f.update(first_target_ms=f['first_target_ms']+1),
                   end=lambda f:f.update(last_feedback_deadline_monotonic_ns=f['last_feedback_deadline_monotonic_ns']+1))
        for name,mutate in cases.items():
            with self.subTest(name):
                session=self.pending(name)
                self.renew(2,5000)
                row,value=self.payloads(session,TRANSITION)[0]
                session._close()
                mutate(value['envelope']['segment_forecast'])
                with closing(sqlite3.connect(session.path)) as connection:
                    connection.execute('UPDATE journal_records SET payload_json=? WHERE sequence=?',(_canonical_payload(value),row.sequence))
                    connection.commit()
                with self.assertRaisesRegex(RecoveryStateError,'forecast differs from independent native timing replay'):
                    replay_journal(session.path,session.risk.risk_config,verified_genesis=session.genesis)


class CompletionTests(_MultiEpoch):
    flattened=session_fixtures.HaltAndSuccessionTests.flattened

    def test_offline_clean_verifier_rejects_missing_late_or_false_clock_completion(self):
        owner=self.flattened(renew_after_flat=True,name='proof')
        session=private_session(owner);owner.halt()
        directory=Path(session.path).parent;path=directory/'clean_halt.json'
        original=json.loads(path.read_text())
        fresh_session.verify_halted_session_offline(directory,session.risk.risk_config)
        for field,value in (('wall_ns',0),('monotonic_after_ns',10**18),('monotonic_before_ns',10**18)):
            with self.subTest(field):
                certificate=json.loads(json.dumps(original))
                certificate['barrier_complete']['complete'][field]=value
                path.write_text(json.dumps(certificate),encoding='utf-8')
                with self.assertRaisesRegex(FreshSessionError,'valid barrier completion'):
                    fresh_session.verify_halted_session_offline(directory,session.risk.risk_config)
        original['barrier_complete']=None
        path.write_text(json.dumps(original),encoding='utf-8')
        with self.assertRaisesRegex(FreshSessionError,'valid barrier completion'):
            fresh_session.verify_halted_session_offline(directory,session.risk.risk_config)
