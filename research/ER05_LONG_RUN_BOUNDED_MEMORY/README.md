# ER05 — Long-run scalability / bounded memory

**Verdetto: `IMPLEMENTED_NOT_QUALIFIED`** (`LONG_RUN_READINESS.md`).

- **Implementate e qualificate sull'equivalenza:** D-LR-1a, D-LR-1, D-LR-2+3, D-LR-4.
- **Soak da 100 000 cicli:** memoria e latenza non crescono più con ordini, fill, audit, Paper ed evidenza.
- **Residuo lineare O(reject):** gli ordini REJECTED restano in RAM e il percorso Risk li scorre a ogni ciclo, perché D-LR-5 non è approvata. Da solo impedisce `LONG_RUN_OFFLINE_QUALIFIED` sul workload denso di reject.
- **Clock:** l'idoneità a sessioni live lunghe dipende comunque dal rinnovo Clock, che resta aperto.

**Baseline:** `595f120`, più il merge di `e612785` (fix G3, solo file di ricerca). Ogni novità è opt-in e versionata; v1/v2/v3, V2 e lo schema 1 del journal restano i default, invariati.

| Componente | Cosa cambia | Opt-in |
|---|---|---|
| D-LR-1a | `paper_orders_sha256` V2 identico, calcolato con una cache per ordine | sempre attivo, output identico |
| D-LR-1 | diagnostica `STARK_EXECUTION_DIAGNOSTICS_V3`: catena di delta esatte degli ordini Paper, legata alla sessione | `diagnostics=V3` / `execution_diagnostics: "V3"` |
| D-LR-2+3 | checkpoint v4: retirement fisico, journal schema 2 con indice derivato nella stessa transazione, reidratazione a freddo, deduplica dei fill per ordini residenti | `checkpoint_version=4` + `incremental_recovery` (richiede V3) |
| D-LR-4 | replay streaming, halt/restart v4, verifica streaming della sessione precedente | con v4 |

## Documenti

Fasi A e B (progetto):
1. `ARCHITECTURE_AUDIT.md`
2. `MEMORY_OWNERSHIP_MAP.md`
3. `BOUNDED_STATE_DESIGN.md`
4. `CONTRACT_CHANGE_PROPOSAL.md`
5. `IMPLEMENTATION_PLAN.md`
6. `EQUIVALENCE_REQUIREMENTS.md`
7. `BENCHMARK_PROTOCOL.md`
8. `RISKS_AND_ROLLBACK.md`
9. `CLOCK_RENEWAL_DEPENDENCY.md`

Fasi C, D, E:
10. `IMPLEMENTATION_REPORT.md`
11. `PERFORMANCE_RESULTS.md`
12. `EQUIVALENCE_RESULTS.md`
13. `LONG_RUN_READINESS.md`

Sintesi committate con gli SHA256 dei file grezzi:
- `results/PHASE_A_SUMMARY.json`
- `results/PHASE_C_SUMMARY.json`
- `results/RAW_EVIDENCE.json`: il manifest dei dati grezzi esterni in `stark_evidence/long_run_bounded_memory_20261015/`.

## Strumenti

| Strumento | Uso |
|---|---|
| `lr_profile.py`, `lr_gc_experiment.py` | profiling e GC (Fase A) |
| `lr_bench.py` | benchmark e soak: workload `audit_bench`, versione e diagnostica selezionabili |
| `lr_differential.py` | 28 traiettorie, v3 contro v4 |
| `lr_legacy42.py` | 42 scenari legacy in default, v3, v4 |
| `lr_summarize.py` | sintesi (`--phase A\|C`) |

Comandi esatti: `stark_evidence/long_run_bounded_memory_20261015/phase_a_runs.sh`, `phase_b5_runs.sh`, `phase_c_runs.sh`, `phase_d_runs.sh`.

## Test

- `recovery/recovery_tests/test_long_run_characterization.py`: 5 test.
- `recovery/recovery_tests/test_execution_diagnostics_v3.py`: 41 test.
- `recovery/recovery_tests/test_long_run_bounded_v4.py`: 129 test, che includono le suite di sessione esistenti rieseguite in v4.
