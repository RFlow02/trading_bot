import sys,json,hashlib
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
from orchestration.orchestration_tests.hyperliquid_fixture import run_fixture
from replay.replay_files.hyperliquid_recording import recording_info,iter_recording,encoded
root=Path(sys.argv[1]);report=run_fixture(root)
_,manifest=recording_info(root/'capture');digest=hashlib.sha256();count=0
for kind,payload in iter_recording(root/'capture',manifest):
    digest.update(encoded(dict(kind=kind,payload=payload)));count+=1
print(json.dumps(dict(report_sha256=hashlib.sha256(encoded(report)).hexdigest(),trajectory_sha256=digest.hexdigest(),
    capture_records=count,pairs=list(report['pairs']),fills=report['counts'].get('simulated_fill_events',0))))
