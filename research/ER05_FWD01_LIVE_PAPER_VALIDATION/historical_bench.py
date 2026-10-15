"""Serial offline benchmark; execute unchanged on either source tree."""
import argparse
import cProfile
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import sqlite3
import sys
import time
from types import SimpleNamespace

p = argparse.ArgumentParser()
p.add_argument('--repository', required=True)
p.add_argument('--evidence', required=True)
p.add_argument('--output', required=True)
p.add_argument('--symbol', default='ETH/USDT')
p.add_argument('--seconds', type=int, default=300)
p.add_argument('--profile', action='store_true')
a = p.parse_args()
repo, evidence, out = map(lambda v: Path(v).resolve(), (a.repository, a.evidence, a.output))
if out.is_relative_to(repo) or any(out.is_relative_to(evidence/relative) for relative in (
        'er05_e2a/run_20261014_102759','er05_e3b4/catalog')):
    raise ValueError('new benchmark output must be outside the repository and historical inputs')
out.mkdir(parents=True, exist_ok=False)
sys.path[:] = [str(repo)] + [entry for entry in sys.path if entry and Path(entry).resolve().is_relative_to(Path(sys.base_prefix).resolve())]
from research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.runner import cmd_run, leaf_differences, EXECUTION_SECTIONS
from recovery.recovery_benchmarks.benchmark_state_bridge import peak_working_set
parent = repo / 'research/ER05_E3B4_ECONOMIC_DIAGNOSTICS/PROTOCOL.json'
raw = parent.read_bytes()
original = json.loads(raw)
protocol = json.loads(raw)
if a.seconds:
    protocol['session']['last_decision_offset_ms'] = protocol['session']['first_decision_offset_ms'] + a.seconds * 1000
    protocol['derived_from'] = dict(protocol_sha256=hashlib.sha256(raw).hexdigest(), declared_differences=sorted(
        d for key in EXECUTION_SECTIONS for d in leaf_differences(original.get(key), protocol.get(key), key)))
protocol_path = out / 'PROTOCOL.json'
protocol_path.write_text(json.dumps(protocol, sort_keys=True, indent=1) + '\n', encoding='utf-8')
args = SimpleNamespace(protocol=str(protocol_path), parent_protocol=str(parent) if a.seconds else None,
    input=str(evidence / 'er05_e2a/run_20261014_102759'), catalog=str(evidence / 'er05_e3b4/catalog'),
    scenario='PRIMARY', symbol=a.symbol, output=str(out / 'run'))
profile = cProfile.Profile()
wall, cpu = time.perf_counter(), time.process_time()
if a.profile:
    profile.enable()
guard_spec = importlib.util.spec_from_file_location('benchmark_offline_guard', Path(__file__).with_name('offline.py'))
guard = importlib.util.module_from_spec(guard_spec)
guard_spec.loader.exec_module(guard)
with guard.offline_only():
    cmd_run(args)
if a.profile:
    profile.disable()
    profile.dump_stats(str(out / 'profile.pstats'))
metrics = dict(wall_seconds=time.perf_counter()-wall, cpu_seconds=time.process_time()-cpu,
    peak_rss_bytes=peak_working_set(), python=sys.version, sqlite=sqlite3.sqlite_version,
    platform=platform.platform(), hashseed=os.environ.get('PYTHONHASHSEED'),ignore_environment=sys.flags.ignore_environment,
    hash_seed_witness=hash('STARK_FWD01_HASH_SEED_WITNESS'),symbol=a.symbol, seconds=a.seconds,
    hashes={n: hashlib.sha256((out/'run'/n).read_bytes()).hexdigest() for n in ('SUMMARY.json','ORDERS.json','TRACE.jsonl.gz')})
(out / 'MEASUREMENT.json').write_text(json.dumps(metrics, sort_keys=True, indent=1)+'\n', encoding='utf-8')
print(json.dumps(metrics, sort_keys=True), flush=True)
