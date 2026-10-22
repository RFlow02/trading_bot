# Reproduce the delivered evidence

From the repository root, using Python 3.14.7 with SQLite 3.54.0 or the qualified runtime, run:

    python -B -s docs/HL_CLOCK_DISCIPLINE_REMEDIATION_V1/harness/verify_artifacts.py

This portable check extracts only into a temporary directory, denies external sockets, verifies artifact/source/capture hashes and receipts, replays the synthetic and historical captures, and reproduces the exact original evaluation using archived baseline sources. It changes no original artifact and starts no acquisition or Paper session.

`run_suite_wrapper.py` and `verify_local_history.py` are snapshots of the local harnesses used in this task. Only trailing blank lines were normalized. Their original workspace paths and output conventions are retained for execution provenance; use the portable verifier above for a new checkout. The official suite and producer commands are in TEST_EVIDENCE.md and RELEASE_VERIFICATION.md. For a new release, use fresh output directories and follow the official freeze/FULL/qualification sequence.
