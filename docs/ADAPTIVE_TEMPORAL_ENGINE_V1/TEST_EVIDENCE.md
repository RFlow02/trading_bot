# Reproducible test evidence

Runtime:Python3.14.7, SQLite3.54.0; no new dependency installed.

- Immutable baseline FULL:4610 tests/4607PASS/3SKIP,284modules,506.70s. Source remained unchanged.
- First frozen implementation FULL:4672 tests/4669PASS/3SKIP,287modules,382.46s. Source remained unchanged.
- Final streaming-source FULL:4683 tests; {'ok': 4680, 'skip': 3}; verdict PASS; 384.51s.
- M1 config5 tests; M1/M2 core34; M3 adapter49; then targeted60 plus final edge and streaming checks, with exact logs attached. These are sequential milestones, not counts to add together.
- Six semantic mutants killed, no source files edited by mutation runner. Independent250-stream linear oracle and40 future suffix changes exercise indexed matching and causal freezing.
-11 saved windows/678 legacy outcomes compared exactly;5,085 new streaming results and policy tables compared exactly. No source pin rewritten.
- Fresh-process5k/20k/80k streaming benchmark records Python heap, process WS/private bytes and CPU per event, separately from elapsed time and disk output.

Commands from repository root (use the recorded Python runtime):

```text
python -B -m unittest research.research_tests.test_temporal_engine research.research_tests.test_temporal_adapter research.research_tests.test_temporal_final_audit research.research_tests.test_temporal_stream -q
python -B -s -m tools.run_suite FULL --jobs 8 --output OUTSIDE_REPOSITORY
python -B docs/ADAPTIVE_TEMPORAL_ENGINE_V1/probes/compare_saved.py --output NEW_DIRECTORY
python -B docs/ADAPTIVE_TEMPORAL_ENGINE_V1/probes/benchmark.py --output BATCH_BENCHMARK.json
python -B docs/ADAPTIVE_TEMPORAL_ENGINE_V1/probes/stream_benchmark.py --output STREAM_BENCHMARK.json
python -B docs/ADAPTIVE_TEMPORAL_ENGINE_V1/probes/profile_batch_memory.py --output BATCH_MEMORY_CAUSE.json
python -B docs/ADAPTIVE_TEMPORAL_ENGINE_V1/probes/mutations.py --output MUTATIONS.json
python -B docs/ADAPTIVE_TEMPORAL_ENGINE_V1/probes/inventory.py --output INVENTORY.json
```

FULL used a system environment allowlist without trading credentials and a Python audit hook blocking external sockets. Limitation: children using `-E` ignore PYTHONPATH; this is not an OS firewall proof. Existing live tests remain opt-in; no private endpoint, signer/wallet, order or live-trading test was executed. No production-readiness, economic edge or global all-subsystem memory claim follows from test success.

Identity comparison is in `EVIDENCE/TEST_IDENTITY_COMPARISON.json`. Baseline skipped identities remain explicit; none was newly skipped to obtain PASS. New tests are additions only. Original old test source files remain byte-identical to baseline. Historical and final suite reports, per-worker JSONL streams and logs are retained in the suite zip files.


Publication correction at master integration: the original suite ZIP selection included metadata/console logs but omitted worker files because the runner names them `.ndjson`/`.stdout`. The complete preserved worker streams for all three earlier FULL runs are now supplied in `../MASTER_INTEGRATION_20261021/*_WORKER_STREAMS.zip`; the master FULL archive also includes these extensions. No test or recorded result was changed; original archives remain byte-preserved.
