"""Invoke from each checkout; fixed clocks, real universe/profile/selector, mocked public acquisition."""
import asyncio
import contextlib
import io
import json
import os
from pathlib import Path
import sys
from unittest.mock import AsyncMock, patch
sys.path.insert(0, os.getcwd())
from research import run_pair_selection as runner
from research.research_tests.test_pair_selection_runner import OfflineValidatedMexc, profile, EXAMPLE
from research.temporal_observability_fixture import run_fixture


async def main():
    results = {}
    for mode in ('LEGACY', 'BALANCED', 'TARGETED'):
        arguments = ['--selector-config', str(EXAMPLE), '--live-candidate-count', '2']
        if mode == 'BALANCED': arguments += ['--discovery-policy', 'BALANCED_DISCOVERY_V1']
        if mode == 'TARGETED': arguments += ['--target-symbols', 'A/USDT', 'B/USDT']
        args = runner.parser().parse_args(arguments)
        config, evidence = runner.load_selector_config(EXAMPLE)
        evidence['path'] = 'FIXED_FIXTURE_CONFIG'
        e = OfflineValidatedMexc()
        for s, m in e.fixture_markets.items(): m.update(base=s.split('/')[0], type='spot', contract=False)
        async def observe(exchange, symbols, diagnostics, **kwargs):
            for s in symbols:
                diagnostics[s] = dict(status='PROFILE_BUILT', warmup_status='READY',
                                     recorded_samples=8, sample_attempts=kwargs['sample_attempts'])
            return [profile(s) for s in symbols]
        with patch.object(runner, 'observe_pair_profiles', AsyncMock(side_effect=observe)), \
                patch.object(runner, 'git_head', return_value='FIXTURE_HEAD'), \
                patch.object(runner, 'utc_now', side_effect=['START', 'END']), \
                patch.object(runner, 'utc_now_ms', return_value=1700000000000), \
                patch.object(runner, 'monotonic', side_effect=[10., 12.]):
            results[mode] = await runner.run_selection(args, config, evidence, [], exchange=e)
        results[mode + '_CALLS'] = e.calls
    # Native observer, buffers, real formulas and selector with identical simulated inputs.
    results['OBSERVER'] = await run_fixture()
    results['OBSERVER']['configuration']['selector_config']['path'] = 'FIXED_FIXTURE_CONFIG'
    return runner.strict_report(dict(metadata={}, cases=results))


async def guarded():
    # Windows creates its internal event-loop socketpair before this guard.
    with patch('socket.socket.connect', side_effect=AssertionError('offline only')), \
            patch('socket.getaddrinfo', side_effect=AssertionError('offline only')), \
            contextlib.redirect_stdout(io.StringIO()):
        return await main()
result = asyncio.run(guarded())
Path(sys.argv[1]).write_bytes((json.dumps(result, sort_keys=True, separators=(',', ':'))+'\n').encode())
