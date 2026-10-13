# ER04 — Microprice Predictive Validation & Order Book Imbalance

**Overall: `NO_DEMONSTRATED_ADVANTAGE`.** ENA, BNB and INJ are each labelled `SYSTEMATIC_DEGRADATION`.

The simple top-of-book microprice forecasts the future observed mid **worse** than the current mid
does. This holds in both qualified sessions (ER02E and ER03), at 100 ms, 1 s and 5 s.

**Recommendation:** stop simple-microprice development. See `FINAL_DECISION.md`.

ER04 is offline predictive research only. It placed no orders, made no capture or live request,
changed no production code, and was neither committed nor pushed.

| Document | Content |
|---|---|
| [PROTOCOL.md](PROTOCOL.md) | Preregistered protocol ER04-1.0, frozen before outcomes |
| [DATA_QUALIFICATION.md](DATA_QUALIFICATION.md) | Phase 0: sources, hashes, field semantics, feed resolution |
| [MICROPRICE_SPECIFICATION.md](MICROPRICE_SPECIFICATION.md) | Definitions, identity, rejections, verification |
| [PREDICTIVE_RESULTS.md](PREDICTIVE_RESULTS.md) / [PREDICTIVE_RESULTS.json](PREDICTIVE_RESULTS.json) | All results tables and the machine-readable output |
| [STATISTICAL_VALIDATION.md](STATISTICAL_VALIDATION.md) | Bootstrap, multiplicity, sensitivities, between-session contrasts |
| [CAUSALITY_TESTS.md](CAUSALITY_TESTS.md) | Tests, full-population audits, falsifications, independent reconstruction |
| [ADVERSARIAL_REVIEW.md](ADVERSARIAL_REVIEW.md) | Attempts to break the result |
| [LIMITATIONS.md](LIMITATIONS.md) | Scope and residual uncertainty |
| [FINAL_DECISION.md](FINAL_DECISION.md) | Answers A–G and the single next action |

The package layout:

- `scripts/`:
  - frozen code: `er04_core.py`, `phase0_data_qualification.py`, `run_er04.py`, `test_er04.py`,
    `preservation.py`, `freeze.py`;
  - post-freeze verification and presentation: `posthoc_verification.py`, `make_tables.py`,
    `assemble_docs.py`.
- `config/`: the frozen configuration and inputs.
- `outputs/`: Phase 0, the dry run, post-hoc verification and the generated tables.
- `manifests/`: the protocol freeze, the preservation snapshots before and after, and the output
  manifest.

Row-level outputs and logs are in `C:/Users/flavi/Documents/Python/Progetti/stark_evidence/econ_research_04/`.

## Reproduce

Use the runtime `stark_runtime/py3.14.7-sqlite3.54.0/python.exe` with the flags `-X utf8 -B -s`, and
run the commands from `scripts/`:

```
python -X utf8 -B -s test_er04.py
python -X utf8 -B -s phase0_data_qualification.py ../outputs/PHASE0_DATA_QUALIFICATION.json
python -X utf8 -B -s run_er04.py ../config/ER04_FROZEN_CONFIG.json <results.json> <rows_dir>
python -X utf8 -B -s posthoc_verification.py ../config/ER04_FROZEN_CONFIG.json <rows_dir> <posthoc.json>
```

`run_er04.py` is deterministic. Two runs produced byte-identical results and row files.
