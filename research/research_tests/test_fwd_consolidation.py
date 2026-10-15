"""Authorized profile, runner forwarding and v3 reader regression boundaries."""
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from integration.integration_files.risk_inputs_builder import build_health_inputs, require_timed_health_config
from recovery.recovery_benchmarks.benchmark_trial_timing import _venue_market
from recovery.recovery_files.state_bridge import _history, _compact_mode, RecoveryStateError
from recovery.recovery_tests.test_supervised_session import initialize, cycle, private_session, records
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from research.ER05_FWD01_ENGINEERING_CONSOLIDATION.plan import build_plan
from research.ER05_FWD01_ENGINEERING_CONSOLIDATION.safety import profile_config, validate_profile, canonical_diff
from research.ER05_FWD01_ENGINEERING_CONSOLIDATION.timed_fixture import archived_shape
from research import run_mexc_supervised_paper as runner
from risk.risk_files.risk_engine import evaluate_risk
from risk.risk_files.risk_models import HealthSignal, HealthState, RiskAction, LatchPhase
from risk.risk_tests.helpers import inputs
from recovery.recovery_files.trial_evidence import read_evidence


class FwdProfileTests(unittest.TestCase):
    def setUp(self):
        self.plan,self.declaration=build_plan(archived_shape(),json.loads(_venue_market()))

    def test_profile_has_only_five_authorized_leaf_changes(self):
        diff=validate_profile(self.plan)
        self.assertEqual({v['path'] for v in diff},{
            'stream_failure.unavailable_policy.name','reconciliation_mismatch.unavailable_policy.name',
            'exchange_clock_anomaly.unavailable_policy.name','pending_new_timeout.limit','cancel_pending_timeout.limit'})
        self.assertEqual(diff,self.declaration['risk_diff'])
        self.assertEqual(self.plan['owner_inputs']['checkpoint_version'],3)
        require_timed_health_config(profile_config(pending_new_ms=3120,cancel_pending_ms=4120))

    def test_all_unauthorized_rule_changes_are_rejected(self):
        for name,rule in self.plan['risk_config'].items():
            if not isinstance(rule,dict):continue
            for key in rule:
                if (name,key) in {(x,'unavailable_policy') for x in ('stream_failure','reconciliation_mismatch','exchange_clock_anomaly')}:
                    continue
                if key=='limit' and name in ('pending_new_timeout','cancel_pending_timeout'):continue
                other=deepcopy(self.plan)
                other['risk_config'][name][key]={} if rule[key] is None else None
                with self.subTest(rule=name,field=key), self.assertRaises(ValueError):runner.validate_paper_plan(other)

    def test_unknown_profile_economic_changes_and_noninteger_versions_are_rejected(self):
        for field,value in (('safety_profile','OTHER'),('checkpoint_version',True),('checkpoint_version','3'),
                            ('checkpoint_version',4),('incremental_recovery',False),('quote_quantity','999')):
            other=deepcopy(self.plan);other['owner_inputs'][field]=value
            with self.subTest(field=field,value=value),self.assertRaises(ValueError):runner.validate_paper_plan(other)
        other=deepcopy(self.plan);other['risk_config']['extra_rule']={}
        with self.assertRaises(ValueError):runner.validate_paper_plan(other)

    def test_null_extra_fields_and_missing_fields_cannot_disappear_in_diff(self):
        for remove in (False,True):
            other=deepcopy(self.plan)
            if remove:del other['risk_config']['abnormal_spread']['limit']
            else:other['risk_config']['abnormal_spread']['hidden']=None
            with self.subTest(remove=remove),self.assertRaises(ValueError):validate_profile(other)
        other=deepcopy(self.plan)
        other['trial']['pending_new_timeout_ms']+=1000
        other['risk_config']['pending_new_timeout']['limit']+=1000
        with self.assertRaisesRegex(ValueError,'derivation'):runner.validate_paper_plan(other)
        other=deepcopy(self.plan);del other['owner_inputs']['fwd_timing_declaration']
        with self.assertRaises(ValueError):runner.validate_paper_plan(other)

    def test_available_bad_and_unavailable_health_keep_native_actions(self):
        config=profile_config(pending_new_ms=3120,cancel_pending_ms=4120)
        source=inputs()
        fields=(('stream_health','STREAM_FAILURE',RiskAction.VETO_NEW_ORDERS),
                ('reconciliation','RECONCILIATION_MISMATCH',RiskAction.HARD_STOP),
                ('exchange_clock_skew','EXCHANGE_CLOCK_ANOMALY',RiskAction.VETO_NEW_ORDERS))
        for field,code,bad_action in fields:
            for state,expected in ((HealthState.OK,RiskAction.ALLOW),(HealthState.BAD,bad_action),
                                   (HealthState.UNAVAILABLE,RiskAction.VETO_NEW_ORDERS if field=='reconciliation' else RiskAction.HARD_STOP)):
                value=replace(source,health=replace(source.health,**{field:HealthSignal(state,'TEST' if state is not HealthState.OK else None)}))
                verdict=evaluate_risk(value,config)
                with self.subTest(field=field,state=state):
                    self.assertEqual(verdict.action,expected)
                    if expected is RiskAction.HARD_STOP:self.assertIsNot(verdict.next_latch.phase,LatchPhase.NORMAL)

    def test_malformed_health_is_rejected_before_decision(self):
        for bad in ({},'OK',object()):
            with self.subTest(bad=bad),self.assertRaises(ValueError):build_health_inputs(bad)
        health=deepcopy(inputs().health)
        object.__setattr__(health.stream_health,'state','OK')
        with self.assertRaises(ValueError):build_health_inputs(health)

    def test_forecast_changes_with_horizon_and_shape(self):
        self.assertEqual(self.plan['trial']['opening_deadline_ms'],1801000)
        self.assertEqual(self.declaration['timing']['arming_reserve_ms'],1000)
        short,short_d=build_plan(archived_shape(),json.loads(_venue_market()),duration_s=100)
        long,long_d=build_plan(archived_shape(),json.loads(_venue_market()),duration_s=2700)
        self.assertNotEqual(short_d['timing']['forecast_cycles'],long_d['timing']['forecast_cycles'])
        self.assertNotEqual(short_d['timing']['compensation_ms'],long_d['timing']['compensation_ms'])
        self.assertLess(self.declaration['timing']['final_opening_round_trip_cycle'],self.plan['trial']['max_trial_cycles'])
        changed=archived_shape();changed['supervised_diagnostics']['local_discipline_declaration']['drift_ppm']=10000
        with self.assertRaises(ValueError):build_plan(changed,json.loads(_venue_market()))


class CheckpointWiringTests(unittest.TestCase):
    def test_native_churn_and_deadline_faults_remain_fail_closed_with_v3_evidence(self):
        from research.ER05_FWD01_ENGINEERING_CONSOLIDATION.timed_fixture import run
        from research.ER05_FWD01_LIVE_PAPER_VALIDATION.offline import offline_only
        for scenario in ('churn','route_fault','feedback_fault','completion_fault'):
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as tmp, offline_only():
                value=run(Path(tmp)/'fixture',json.loads(_venue_market()),scenario=scenario,limit=12)
                self.assertEqual(value['summary']['stop_reason'],'FIXTURE_LIMIT' if scenario=='churn' else 'CYCLE_FAILED')
                self.assertEqual(value['evidence']['status'],'QUALIFIED_EVIDENCE')
                self.assertEqual(value['journal_report']['L2']['status'],
                    'INCOMPLETE_CYCLE_EVIDENCE' if scenario=='completion_fault' else 'EXACT')
                self.assertEqual(value['genesis_checkpoint_version'],3)
                self.assertEqual(value['checkpoint_versions'],[3])
                self.assertFalse(value['journal_report']['valid_for_economics'])
                failures=[r['payload'] for r in read_evidence(
                    Path(tmp)/'fixture/trial_evidence.ndjson') if r['kind']=='CYCLE_FAILED']
                if scenario=='churn':
                    self.assertEqual(failures,[])
                    cycles=[r['payload'] for r in read_evidence(Path(tmp)/'fixture/trial_evidence.ndjson') if r['kind']=='CYCLE']
                    restricted=[c for c in cycles if 'RECONCILIATION_UNAVAILABLE' in c['risk']['reasons']]
                    self.assertTrue(restricted)
                    self.assertTrue(all(c['risk']['action']=='VETO_NEW_ORDERS' for c in restricted))
                    self.assertFalse(any(i[0]=='PLACE' for c in restricted for i in c['intents']))
                if scenario=='route_fault':self.assertEqual(value['violations']['synthetic_D_to_route_ms'],[5])
                if scenario=='feedback_fault':self.assertEqual(value['violations']['synthetic_D_to_feedback_ms'],[5])

    def test_default_and_explicit_v2_genesis_are_identical_and_v3_is_bound(self):
        values=[]
        for changes in ({},{'checkpoint_version':2},{'checkpoint_version':3,'incremental_recovery':True}):
            with tempfile.TemporaryDirectory() as tmp:
                owner=RecoveryCoordinator()
                try:
                    snapshot=initialize(owner,Path(tmp)/'domain',**changes)
                    session=private_session(owner)
                    payload=json.loads(session.genesis.payload_json)
                    values.append(payload['configuration'])
                    cycle(owner)
                    rows=records(snapshot.journal_path)
                    version=json.loads(rows[-1].payload_json)['version']
                    self.assertEqual(version,changes.get('checkpoint_version',2))
                    if version==3:
                        self.assertEqual(values[-1]['checkpoint_version'],3)
                        _history(rows,session.genesis,session.risk.risk_config)
                finally:
                    if private_session(owner):private_session(owner)._close()
        self.assertEqual(values[0],values[1])
        self.assertNotIn('checkpoint_version',values[0])
        self.assertEqual(canonical_diff(values[0],values[2]),[dict(path='checkpoint_version',before={'missing':True},after=3)])

    def test_declared_v3_cannot_be_read_as_v2(self):
        with tempfile.TemporaryDirectory() as tmp:
            owner=RecoveryCoordinator()
            try:
                snapshot=initialize(owner,Path(tmp)/'domain',checkpoint_version=3,incremental_recovery=True)
                session=private_session(owner);cycle(owner)
                rows=list(records(snapshot.journal_path));payload=json.loads(rows[-1].payload_json);payload['version']=2
                rows[-1]=replace(rows[-1],payload_json=json.dumps(payload))
                with self.assertRaisesRegex(RecoveryStateError,'GENESIS'):_history(tuple(rows),session.genesis,session.risk.risk_config)
            finally:
                if private_session(owner):private_session(owner)._close()

    def test_runner_forwards_checkpoint_configuration(self):
        plan,_=build_plan(archived_shape(),json.loads(_venue_market()))
        from integration.integration_tests.test_causal_clock import qualification,observation
        from recovery.recovery_tests.test_timed_session import timed_market
        from unittest.mock import Mock
        owner=Mock();venue=Mock();q=qualification();at=observation(100)
        with patch.object(runner,'sample_receive_clock',return_value=at):
            runner.initialize_paper_owner(owner,Path('unused'),timed_market(),object(),q,plan,
                runner.validate_paper_plan(plan),venue,at)
        kw=owner.initialize_fresh_session.call_args.kwargs
        self.assertIs(kw['incremental_recovery'],True);self.assertEqual(kw['checkpoint_version'],3)
        self.assertEqual([_compact_mode(x) for x in (1,2,3)],[False,True,3])
