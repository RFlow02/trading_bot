"""Task qualification: invoke the unchanged public-only legacy runner with saved synthetic inputs."""
import asyncio
from dataclasses import asdict
import json
from pathlib import Path
import sys
from unittest.mock import AsyncMock, patch

def guard(event, args):
    if event == 'socket.connect' and args[1][0] not in ('127.0.0.1','::1','localhost'):
        raise AssertionError('external connection forbidden')
sys.addaudithook(guard)
root=Path(sys.argv[1]).resolve()
sys.path.insert(0,str(root))
from research import run_pair_selection as runner
from research.research_tests.test_pair_selection_runner import OfflineValidatedMexc, profile, EXAMPLE

async def case(kind):
    args=runner.parser().parse_args(['--selector-config',str(EXAMPLE),'--live-candidate-count','2'])
    exchange=OfflineValidatedMexc()
    if kind=='prescreen_only': args.prescreen_only=True
    if kind=='empty': exchange.fixture_tickers={}
    if kind=='bad_quote': exchange.fixture_tickers['A/USDT']['ask']=float('nan')
    if kind=='history': args.min_market_history_days=10
    config,evidence=runner.load_selector_config(EXAMPLE)
    evidence['path']='research/pair_selector_EXPLORATORY_UNVALIDATED_v1.json'
    async def observe(exchange,symbols,diagnostics,**kwargs):
        for s in symbols: diagnostics[s]=dict(warmup_status='READY',sample_attempts=8,recorded_samples=8)
        return [profile(s) for s in symbols]
    async def history(exchange,symbol,configuration):
        return dict(history_gate_status='PASS_HISTORY_PROVEN',failure_reason=None)
    with patch.object(runner,'observe_pair_profiles',AsyncMock(side_effect=observe)), \
         patch.object(runner,'fetch_market_history_evidence',AsyncMock(side_effect=history)), \
         patch.object(runner,'utc_now',side_effect=['2026-10-17T00:00:00Z','2026-10-17T00:00:02Z']), \
         patch.object(runner,'utc_now_ms',return_value=1792195200000), \
         patch.object(runner,'monotonic',side_effect=[10.,12.]), \
         patch.object(runner,'git_head',return_value='FROZEN_DIFFERENTIAL'):
        result=await runner.run_selection(args,config,evidence,[],exchange=exchange)
    return dict(report=runner.strict_report(result),calls=exchange.calls)

async def main():
    return {name:await case(name) for name in ('normal','prescreen_only','empty','bad_quote','history')}
Path(sys.argv[2]).write_text(json.dumps(asyncio.run(main()),sort_keys=True,allow_nan=False,indent=1)+'\n',encoding='utf-8')
