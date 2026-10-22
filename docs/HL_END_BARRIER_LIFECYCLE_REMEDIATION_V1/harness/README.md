# Independent offline verification

From the repository root, using the qualified Python 3.14.7 / SQLite 3.54.0 runtime:

```
python -B -s docs/HL_END_BARRIER_LIFECYCLE_REMEDIATION_V1/harness/verify_artifacts.py
```

The verifier checks artifact hashes, ZIP integrity, current runtime identity, frozen test sources, FULL identities/outcomes, receipt validity, historical hashes/guard refusal and exact replay of corrected controlled captures. It independently reruns the same A/B/E experiments against archived baseline sources and current sources. Temporary journals are isolated and removed afterward. External socket connections and DNS are forbidden; Windows asyncio still needs local loopback.

The official qualification bundle preserves original raw test byte hashes. A separately labeled canonical LF map accommodates Git checkout line-ending conversion for portable verification. No source/receipt hashes are manually replaced. Historical SQLite is opened only in read-only mode on an extracted copy; UNAVAILABLE remains UNAVAILABLE.

For one experiment, run `reproduce_end.py` with `--sources`, `--plan`, `--output` and `--phase`. Use the preserved synthetic plan from CONTROLLED_REPRODUCTIONS.zip; the harness refuses non-synthetic plans. `executed_m0.py` and `executed_full_wrapper.py` preserve the actual original workspace commands for provenance and retain their original workspace paths. The standalone reproducer/verifier are the portable entry points.

These commands do not initiate public acquisition, Paper, wallets or orders and make no empirical public-feed performance claim.
