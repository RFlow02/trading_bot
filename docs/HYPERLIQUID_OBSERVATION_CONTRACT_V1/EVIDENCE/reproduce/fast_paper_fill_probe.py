"""Extra fill-level accounting check, synthetic offline only; source stays frozen."""
from pathlib import Path
import sys,os,json
ROOT=Path(__file__).resolve().parent;repo=Path(sys.argv[1]);sys.path.insert(0,str(repo))
for key in list(os.environ):
    if key.upper() not in {'SYSTEMROOT','WINDIR','COMSPEC','PATH','PATHEXT','USERPROFILE','LOCALAPPDATA','APPDATA','NUMBER_OF_PROCESSORS','PROCESSOR_ARCHITECTURE'}:os.environ.pop(key,None)
def audit(event,args):
    if event in ('socket.connect','socket.getaddrinfo'):raise RuntimeError('OFFLINE_PROBE_EXTERNAL_SOCKET_FORBIDDEN')
sys.addaudithook(audit)
from unittest.mock import patch
from research.research_tests.test_hyperliquid_observation_integration import ObservationIntegrationTests
from orchestration.hyperliquid_v2_campaign import HyperliquidV2Campaign
from research.research_files.hyperliquid_v2_evidence import code_manifest
reports=[];finish=HyperliquidV2Campaign.finish
def checked(campaign,*args,**kwargs):
    report=finish(campaign,*args,**kwargs)
    assert report['pairs'] and all(p['orders_with_fill']>0 for p in report['pairs'].values())
    assert all(p['reconciliation']['status']=='RECONCILED' for p in report['pairs'].values())
    reports.append(report);return report
case=ObservationIntegrationTests('test_explicit_fast_profile_crosses_same_native_seven_gates_without_v1_features')
with patch.object(HyperliquidV2Campaign,'finish',checked):
    case.test_explicit_fast_profile_crosses_same_native_seven_gates_without_v1_features()
summary=dict(origin='SYNTHETIC_OFFLINE_ONLY',source=code_manifest(),original_and_replay_reports=reports,
    fill_accounting_reconciled=True,external_sockets_forbidden=True,live_orders=0)
(ROOT/'FAST_PAPER_FILL_PROBE.json').write_text(json.dumps(summary,sort_keys=True,indent=2),encoding='utf-8')
print(json.dumps(dict(reports=len(reports),fills_reconciled=True,pairs=[{k:dict(orders=v['orders_created'],orders_with_fill=v['orders_with_fill']) for k,v in r['pairs'].items()} for r in reports]),indent=2))
