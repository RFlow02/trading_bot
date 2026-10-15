"""G3: exact native pending-CANCEL continuity; every other active denial stops.

The small owner fixture uses declared synthetic capital/quotes and clock domains
to isolate preconditions. End-to-end fixtures separately use the FWD plan.
No production predicate, latch, adapter or deadline is changed by these tests.
"""
from contextlib import ExitStack
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import tempfile
from types import MethodType
import unittest
from unittest.mock import patch

from integration.integration_files.risk_session_state import start_risk_session
from recovery.recovery_tests import test_pending_cancel_continuity as native
from recovery.recovery_files import fresh_session as fresh
from recovery.recovery_files.trial_evidence import read_evidence
from research.ER05_FWD01_ENGINEERING_CONSOLIDATION.plan import build_plan
from research.ER05_FWD01_ENGINEERING_CONSOLIDATION.safety import profile_config, validate_profile
from research.ER05_FWD01_ENGINEERING_CONSOLIDATION.timed_fixture import archived_shape, run
from recovery.recovery_benchmarks.benchmark_trial_timing import _venue_market
from risk.risk_files.risk_models import AgeReading, HealthSignal, HealthState, LatchPhase, RiskAction, UnavailablePolicy


def boot(fixture, name, *, timeout=4120, enabled=True, old_policy=False):
    feed=native.FeedFixture();fixture.addCleanup(feed.close)
    owner,samples=native.RecoveryCoordinator(),native.Samples()
    fixture.addCleanup(lambda:native.private_session(owner) is not None and native.private_session(owner)._close())
    values=native.legacy_runtime('4','600','100')
    account=replace(values['accounting_state'],symbol=native.SYMBOL)
    config=profile_config(pending_new_ms=3120,cancel_pending_ms=4120)
    config=replace(config,cancel_pending_timeout=replace(config.cancel_pending_timeout,limit=timeout,enabled=enabled))
    if old_policy:
        config=replace(config,reconciliation_mismatch=replace(config.reconciliation_mismatch,
            unavailable_policy=UnavailablePolicy.HARD_STOP))
    risk=start_risk_session(account,replace(values['market_state'],symbol=native.SYMBOL),config,values['risk_session'].latch)
    snapshot=native.initialize(owner,fixture.domain/name,timed_profile=native.profile(clock_sampler=samples),
        market_data_source=feed.driver,health_policy=native.POLICY,accounting_state=account,risk_session=risk,
        checkpoint_version=3,incremental_recovery=True)
    fixture.feed,fixture.owner,fixture.samples,fixture.snapshot=feed,owner,samples,snapshot
    fixture.session=native.private_session(owner)
    return fixture.session


class G3ReconciliationVetoTests(unittest.TestCase):
    def setUp(self):
        self.native=native.PendingCancelContinuityTests(methodName='run')
        self.native.setUp()
        self.addCleanup(self.native.doCleanups)
        self.native.boot=MethodType(boot,self.native)

    def assert_terminal(self, session, call):
        before=self.native.fingerprint(session)
        with self.assertRaises(fresh.FreshSessionError) as caught:call()
        self.assertEqual(self.native.fingerprint(session),before)
        self.native.assert_quarantined(session)
        self.assertFalse(self.native.responses(session,native.Response.CANCEL_CONFIRMED))
        return caught.exception

    def test_all_other_native_reconciliation_causes_and_unknown_strings_are_terminal_under_both_profiles(self):
        cases=[(HealthState.UNAVAILABLE,cause) for cause in (
            'RECONCILIATION_UNRESOLVED','RECONCILIATION_NOT_AVAILABLE_AT_CUTOFF',
            'RECONCILIATION_UNKNOWN','RECONCILIATION_CANCEL_PENDING_EXTRA')]
        cases += [(HealthState.BAD,cause) for cause in (
            'CURRENT_OWNERS_DIFFER','FRESH_OWNERS_DIFFER','RECONCILIATION_SESSION_DIFFERS','RECONCILIATION_MISMATCH')]
        for old in (False,True):
            for state,cause in cases:
                with self.subTest(old=old,cause=cause):
                    session=self.native.pending(str(old)+cause,old_policy=old)
                    # Inject at the attested Health boundary to enumerate causes;
                    # owners, real timed preflight and durable quarantine remain native.
                    with patch.object(type(session),'_reconciliation_health',return_value=HealthSignal(state,cause)):
                        error=self.assert_terminal(session,lambda:self.native.step(3,.02))
                    expected=RiskAction.HARD_STOP if old or state is HealthState.BAD else RiskAction.VETO_NEW_ORDERS
                    self.assertIs(error.risk_decision.action,expected)
                    self.assertEqual(error.risk_inputs.health.reconciliation.cause,cause)

    def test_real_pending_is_veto_normal_cancel_only_and_confirms_once(self):
        session=self.native.pending()
        self.assertEqual(session._reconciliation_health(),HealthSignal(HealthState.UNAVAILABLE,'RECONCILIATION_CANCEL_PENDING'))
        result=self.native.step(3,.02).step
        decision=result.decision_result.risk_result.risk_decision
        self.assertIs(decision.action,RiskAction.VETO_NEW_ORDERS)
        self.assertIs(decision.next_latch.phase,LatchPhase.NORMAL)
        self.assertIs(session.risk.latch.phase,LatchPhase.NORMAL)
        self.assertTrue(all(p.command.command_type.value=='CANCEL' for p in result.decision_result.oms_result.prepared_commands))
        self.assertEqual(len(self.native.responses(session,native.Response.CANCEL_CONFIRMED)),2)
        self.native.assert_coherent(session)

    def test_old_hard_stop_profile_reproduces_the_pending_deadlock(self):
        session=self.native.pending(old_policy=True)
        error=self.assert_terminal(session,lambda:self.native.step(3,.02))
        self.assertIs(error.risk_decision.action,RiskAction.HARD_STOP)
        self.assertIn('RECONCILIATION_UNAVAILABLE',error.risk_decision.reason_codes)

    def test_stream_and_clock_unavailable_still_hard_stop_and_bad_inputs_cannot_continue(self):
        for field in ('stream_health','clock_health'):
            for state in (HealthState.UNAVAILABLE,HealthState.BAD):
                with self.subTest(field=field,state=state):
                    session=self.native.pending(field+state.name)
                    with patch.object(fresh,field,return_value=HealthSignal(state,'INJECTED_'+field.upper())):
                        error=self.assert_terminal(session,lambda:self.native.step(3,.02))
                    self.assertIs(error.risk_decision.action,
                        RiskAction.HARD_STOP if state is HealthState.UNAVAILABLE else RiskAction.VETO_NEW_ORDERS)

    def test_expired_disabled_or_unaged_cancel_deadline_cannot_continue(self):
        for name,changes in (('expired',dict(timeout=100)),('disabled',dict(enabled=False)),('unaged',{})):
            with self.subTest(name=name),ExitStack() as stack:
                session=self.native.pending(name,**changes)
                if name=='unaged':
                    original=fresh.build_risk_inputs
                    def unknown_age(**kwargs):
                        value=original(**kwargs)
                        return replace(value,orders=replace(value.orders,
                            oldest_cancel_pending_age_ms=AgeReading.unavailable('MISSING_CANCEL_PROVENANCE')))
                    stack.enter_context(patch.object(fresh,'build_risk_inputs',side_effect=unknown_age))
                error=self.assert_terminal(session,lambda:self.native.step(3,.02))
                self.assertEqual(error.risk_inputs.health.reconciliation.cause,'RECONCILIATION_CANCEL_PENDING')
                if name!='disabled':
                    self.assertIn('CANCEL_PENDING_TIMEOUT' if name=='expired' else 'CANCEL_PENDING_AGE_UNAVAILABLE',
                        error.risk_decision.reason_codes)

    def test_existing_hard_stop_latch_and_manual_kill_cannot_continue(self):
        for existing in (False,True):
            with self.subTest(existing=existing):
                session=self.native.pending(str(existing))
                if existing:
                    session.risk=replace(session.risk,latch=replace(session.risk.latch,
                        phase=LatchPhase.HARD_STOP_CANCELLING,triggered_at_ms=500,
                        trigger_codes=('MANUAL_KILL_SWITCH',),last_evaluated_at_ms=500))
                # Isolate the latch guard; a real owner/latch divergence is also
                # independently refused by reconciliation before this boundary.
                with patch.object(type(session),'_reconciliation_health',
                                  return_value=HealthSignal(HealthState.UNAVAILABLE,'RECONCILIATION_CANCEL_PENDING')):
                    error=self.assert_terminal(session,lambda:self.native.step(3,.02,kill=not existing))
                if not existing:self.assertIs(error.risk_decision.action,RiskAction.HARD_STOP)
                else:self.assertEqual(str(error),'HARD_STOP cannot authorize another cycle')
                self.assertIs(session.risk.latch.phase,LatchPhase.HARD_STOP_CANCELLING)

    def test_faulted_closed_or_missing_source_cannot_hide_behind_ok_feed_health(self):
        for name in ('fault','closed','missing'):
            with self.subTest(name=name),ExitStack() as stack:
                session=self.native.pending(name)
                source=session.market_data_source
                # Acquire the healthy snapshot BEFORE injecting source failure,
                # then invoke the actual Recovery owner rather than a feed helper.
                market=self.native.market(3,.02);self.native.samples.cycle(3)
                # A forged OK feed adapter result must not bypass source state.
                stack.enter_context(patch.object(fresh,'stream_health',return_value=HealthSignal(HealthState.OK,None)))
                if name=='missing':stack.enter_context(patch.object(session,'market_data_source',None))
                elif name=='closed':stack.enter_context(patch.object(source,'_intentional_close',True))
                else:stack.enter_context(patch.object(source,'failure','INJECTED_SOURCE_FAULT'))
                self.assert_terminal(session,lambda:self.native.owner.run_timed_cycle(
                    market_state=market,risk_control=native.ControlInputs(False),market_events=()))

    def test_profile_diff_remains_five_real_b3_leaves_and_old_plans_are_rejected(self):
        plan,declaration=build_plan(archived_shape(),json.loads(_venue_market()))
        diff=validate_profile(plan)
        self.assertEqual(len(diff),5)
        reconciliation=next(x for x in diff if x['path']=='reconciliation_mismatch.unavailable_policy.name')
        self.assertEqual((reconciliation['before'],reconciliation['after']),('RECORD_ONLY','VETO_NEW_ORDERS'))
        self.assertEqual(diff,declaration['risk_diff'])
        for policy in ('HARD_STOP','RECORD_ONLY'):
            other=deepcopy(plan);other['risk_config']['reconciliation_mismatch']['unavailable_policy']['name']=policy
            with self.subTest(policy=policy),self.assertRaisesRegex(ValueError,'unauthorized'):validate_profile(other)

    def test_native_churn_and_fills_complete_opening_and_drain_with_real_cancel_confirmations(self):
        from research.ER05_FWD01_LIVE_PAPER_VALIDATION.offline import offline_only
        for scenario in ('churn','fills'):
            with self.subTest(scenario=scenario),tempfile.TemporaryDirectory() as tmp,offline_only():
                out=Path(tmp)/scenario
                value=run(out,json.loads(_venue_market()),duration=20,scenario=scenario)
                self.assertEqual(value['summary']['stop_reason'],'DRAINED')
                self.assertTrue(value['summary']['drain']['complete'])
                self.assertEqual(value['opening_cycles_observed'],20)
                evidence=read_evidence(out/'trial_evidence.ndjson')
                self.assertFalse([r for r in evidence if r['kind']=='CYCLE_FAILED'])
                cycles=[r['payload'] for r in evidence if r['kind']=='CYCLE']
                confirms=[p for c in cycles for p in c['responses'] if p['type']=='CANCEL_CONFIRMED']
                self.assertTrue(confirms)
                restricted=[c for c in cycles if 'RECONCILIATION_UNAVAILABLE' in c['risk']['reasons']]
                self.assertTrue(restricted)
                self.assertFalse(any(i[0]=='PLACE' for c in restricted for i in c['intents']))
                self.assertEqual(value['evidence']['status'],'QUALIFIED_EVIDENCE')
                self.assertEqual(value['journal_report']['L2']['status'],'EXACT')
                self.assertFalse(value['journal_report']['valid_for_economics'])
