# Offline reproduction

From repository root, use the qualified Python 3.14.7 / SQLite 3.54.0 runtime:

    python -B -s docs/HL_CHECKPOINT_STARTUP_REMEDIATION_V1/harness/verify_artifacts.py

This verifies hashes and receipts, extracts only into a temporary directory, replays complete cases, refuses failed captures and reruns the same 1500 ms startup injections against archived baseline and current sources. Its audit guards deny external sockets. Windows asyncio requires working internal loopback. No public acquisition or Paper is invoked.

`reproduce_startup.py` also accepts explicit --sources, --plan, --phase sqlite|worker and a fresh --output. It requires SYNTHETIC_TEST_ONLY plans. Use the synthetic plan in CONTROLLED_REPRODUCTIONS.zip current/sqlite_initialization/plan.json. Baseline sources are in BASELINE_SOURCES.zip. Expected baseline: FAILED, zero records; corrected: COMPLETE with exact replay.

The executed_* files are provenance snapshots of the local harnesses; their original workspace/output paths are retained and EOF whitespace normalized. Use the portable verifier for another checkout. For a new qualification, use the official freeze/FULL/producer sequence and fresh evidence directories.
