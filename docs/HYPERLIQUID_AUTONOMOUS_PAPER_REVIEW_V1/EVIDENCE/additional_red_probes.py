import sys,tempfile,unittest,copy
from pathlib import Path
from types import SimpleNamespace as NS
from orchestration.orchestration_tests.hyperliquid_fixture import header,frames,run_fixture,WALL
from orchestration.hyperliquid_campaign import HyperliquidCampaign
from replay.replay_files.hyperliquid_recording import HyperliquidRecording,read_recording


class AdditionalForensicTests(unittest.TestCase):
    def test_capture_contains_execution_trajectory(self):
        with tempfile.TemporaryDirectory() as d:
            run_fixture(d)
            kinds={k for k,p in read_recording(Path(d)/'capture')[1]}
            self.assertIn('decision',kinds)

    def test_close_failure_does_not_skip_other_owned_resources(self):
        closed=[]
        def fail():closed.append('first');raise OSError('injected fault')
        c=HyperliquidCampaign.__new__(HyperliquidCampaign)
        c.sessions={'a':NS(journal=NS(close=fail)),'b':NS(journal=NS(close=lambda:closed.append('second')))}
        c.lease=NS(close=lambda:closed.append('lease'))
        try:c.close_resources()
        except BaseException:pass
        self.assertEqual(closed,['first','second','lease'])

    def test_newest_bbo_marks_inventory(self):
        with tempfile.TemporaryDirectory() as d:
            h=header();cap=HyperliquidRecording(Path(d)/'cap',header=h);c=HyperliquidCampaign(Path(d)/'run',h,cap)
            try:
                for f in frames():c.process(f)
                f=dict(channel='bbo',data=dict(coin='@107',time=WALL+21000,bbo=[dict(px='99.5',sz='100'),dict(px='101.5',sz='100')]),
                    received_ms=1021000,processing_ms=1021000,received_wall_ms=WALL+21000,processing_wall_ms=WALL+21000)
                c.process(f);r=c.finish();state=c.sessions['@107'].accounting
                from decimal import Decimal as D
                self.assertEqual(D(r['pairs']['@107']['equity']),state.quote_quantity+state.base_quantity*D('100.5'))
            finally:c.close_resources();cap.close(False,'diagnostic')

if __name__=='__main__':unittest.main(verbosity=2)
