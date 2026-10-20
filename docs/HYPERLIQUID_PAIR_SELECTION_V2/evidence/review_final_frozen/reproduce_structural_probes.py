"""Structural review probes; explicit synthetic payloads and recorded public prefix."""
from pathlib import Path
import sys,json,unittest,tempfile,copy,inspect
from decimal import Decimal as D
BASE=Path(__file__).resolve().parent
sys.path.insert(0,str(BASE.parents[3]))
from research.research_tests.hl_v2_fixture import plan_fixture
from orchestration.orchestration_tests.hyperliquid_fixture import header,WALL
from research.research_files.hyperliquid_v2_channels import ResearchChannels
from research.research_files.hyperliquid_v2_evidence import build_window,code_manifest
from research.research_files.hyperliquid_v2_plan import validate_plan
from research.research_files.research_recording import digest
from replay.replay_files.hyperliquid_recording import HyperliquidRecording,recording_info,iter_recording
from pair_selection.selector_files.hyperliquid_v2_selection import _economics


class StructuralReviewTests(unittest.TestCase):
    def test_pre_window_trade_snapshot_is_not_a_current_fill_proxy(self):
        plan=plan_fixture();coin=plan['instruments'][0]['coin']
        args=dict(window_start_wall_ms=WALL) if 'window_start_wall_ms' in inspect.signature(ResearchChannels).parameters else {}
        state=ResearchChannels(plan,**args)
        state.frame(dict(channel='trades',data=[dict(coin=coin,time=WALL-100000,tid=1,side='A',px='100',sz='1')],
            received_ms=1000000,received_wall_ms=WALL))
        self.assertEqual(state.events,[])
        self.assertEqual(state.pre_window_trades,1)

    def test_source_age_is_not_reset_to_zero_at_local_receipt(self):
        plan=plan_fixture();w=plan['windows'][0];start=1000000000000;end=start+90000000000
        anchor=dict(clock_domain_id=plan['clock_domain_id'],mono_ns=start,wall_ms=WALL)
        h=dict(schema='STARK_HL_RESEARCH_WINDOW_V1',plan_sha256=digest(plan),window=w,code_manifest=code_manifest(),
            start_ns=start,end_ns=end,clock_anchor=anchor,candles=header()['candles'],data_origin=plan['purpose'],
            candles_known_at_wall_ms={i['coin']:WALL for i in plan['instruments']})
        with tempfile.TemporaryDirectory() as d:
            cap=HyperliquidRecording(Path(d)/'capture',header=h);state=ResearchChannels(plan)
            try:
                for i in plan['instruments']:
                    coin=i['coin'];source=WALL-5000
                    frames=[dict(channel='l2Book',data=dict(coin=coin,time=source,levels=[
                        [dict(px='99',sz='100',n=1),dict(px='98',sz='100',n=1)],
                        [dict(px='101',sz='100',n=1),dict(px='102',sz='100',n=1)]])),
                        dict(channel='bbo',data=dict(coin=coin,time=source,bbo=[dict(px='99',sz='100'),dict(px='101',sz='100')]))]
                    for f in frames:
                        f.update(received_ms=start//1000000,received_wall_ms=WALL);cap.append('frame',f);state.frame(f)
                for dt in range(0,90001,500):
                    ns=start+dt*1000000;rows=state.checkpoint(ns,WALL+dt)
                    cap.append('checkpoint',dict(monotonic_ns=ns,wall_ms=WALL+dt,rows=rows))
                cap.append('seal',dict(status='COMPLETE',start_ns=start,end_ns=end,frames=state.frames,
                    events=len(state.events),checkpoint_sha256=digest(state.checkpoints.summary())))
            finally:cap.close()
            output=build_window(Path(d)/'capture',plan,w)
            self.assertLessEqual(output['@1']['channel']['simultaneous_coverage_lower_bound'],3/90)

    def test_economic_qualification_uses_actual_allocated_capital(self):
        plan=plan_fixture();coin=plan['instruments'][0]['coin']
        rows=[dict(candles=header()['candles'][coin],known_at_wall_ms=WALL)]
        cell=dict(block_median_interval=dict(lower=0.),regimes=dict(A=dict(median_bps=0.)),kish_block_occupancy=20,populated_blocks=20)
        shadow=dict(dimensions=dict(statistical_sufficiency=dict(by_side_and_horizon=dict(BID={'1.0':cell}))))
        with self.assertRaisesRegex(ValueError,'NOT_FUNDED'):
            args=dict(allocated_budget=D('100')) if 'allocated_budget' in inspect.signature(_economics).parameters else {}
            _economics(rows,shadow,plan,plan['instruments'][0],**args)


if __name__=='__main__':
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(StructuralReviewTests))
    summary=dict(tests=result.testsRun,failures=[dict(test=str(t),traceback=x) for t,x in result.failures],
        errors=[dict(test=str(t),traceback=x) for t,x in result.errors],source_manifest_sha256=code_manifest()['sha256'])
    (BASE/sys.argv[1]).write_text(json.dumps(summary,indent=2),encoding='utf-8')
    sys.exit(not result.wasSuccessful())
