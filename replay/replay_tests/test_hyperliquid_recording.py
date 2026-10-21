import json,tempfile,unittest
from pathlib import Path
from replay.replay_files.hyperliquid_recording import HyperliquidRecording,read_recording


class HyperliquidRecordingTests(unittest.TestCase):
    def test_native_journal_capture_roundtrip_and_tampering(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'capture';r=HyperliquidRecording(p,header=dict(metadata=[]))
            r.append('frame',dict(channel='bbo',data={},received_ms=1));r.close()
            header,events,m=read_recording(p)
            self.assertEqual(events,[('frame',dict(channel='bbo',data={},received_ms=1))])
            self.assertEqual(m['status'],'COMPLETE')
            (p/'header.json').write_text('{}')
            with self.assertRaises(ValueError):read_recording(p)

    def test_incomplete_and_budget_are_not_complete(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'capture';r=HyperliquidRecording(p,header={},max_bytes=65536)
            with self.assertRaises(ValueError):r.append('frame',dict(x='x'*70000))
            r.close(False,'budget')
            with self.assertRaises(ValueError):read_recording(p)
            self.assertEqual(read_recording(p,allow_incomplete=True)[2]['status'],'UNAVAILABLE')
