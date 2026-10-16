# ER05 — Long-run scalability / bounded memory

**Verdetto: `LONG_RUN_OFFLINE_QUALIFIED`** (`LONG_RUN_READINESS.md`).
- Riguarda il percorso v4 + V3, riqualificato con le fixture temporizzate native G3 (`TIMED_REQUALIFICATION.md`).
- Non vale come idoneità a sessioni live: il rinnovo multi-epoch del Clock non è qualificato.
- Per usare v4 in un trial FWD-L serve un profilo approvato, perché FWD_L_SAFETY_V1 fissa il checkpoint 3.

- **Implementate e qualificate:** D-LR-1a, D-LR-1, D-LR-2+3, D-LR-4, D-LR-5, D-LR-6, D-LR-8.
- **Terzo soak, 100 000 cicli:**
  - latenza: p99 18,6 ms, 0 cicli > 65 ms, prime contro ultime finestre +2,7 %;
  - in memoria: al massimo 12 ordini residenti e 0 trade ID;
  - heap Python piatto;
  - restart del successore 12,4 s (prima 312 s).
- **Riqualificazione temporizzata (v4 + V3 + G3):**
  - 0 violazioni delle deadline, valori peggiori D→route 31 ms e D→feedback 32 ms;
  - pending-CANCEL, halt sigillato, restart in 72–91 ms, guasti con fail-closed;
  - 10/10 gemelli equivalenti a v3;
  - attività dell'host registrata.
- **Ancora aperti:** il rinnovo Clock (prerequisito indipendente) e l'halt, che resta O(storia).

**Baseline:** `595f120`, più il merge di `e612785` (fix G3, solo file di ricerca). Ogni novità è opt-in e versionata; v1/v2/v3, V2 e lo schema 1 del journal restano i default, invariati.

| Componente | Cosa cambia | Opt-in |
|---|---|---|
| D-LR-1a | `paper_orders_sha256` V2 identico, calcolato con una cache per ordine | sempre attivo, output identico |
| D-LR-1 | diagnostica `STARK_EXECUTION_DIAGNOSTICS_V3`: catena di delta esatte degli ordini Paper, legata alla sessione | `diagnostics=V3` / `execution_diagnostics: "V3"` |
| D-LR-2+3 | checkpoint v4: retirement fisico, journal schema 2 con indice derivato nella stessa transazione, reidratazione a freddo, deduplica dei fill per ordini residenti | `checkpoint_version=4` + `incremental_recovery` (richiede V3) |
| D-LR-4 | replay streaming, halt/restart v4, verifica streaming della sessione precedente | con v4 |
| D-LR-5 | i REJECTED ritirati restano in RAM solo nell'intervallo max(cooldown OMS 5 s, finestra Risk) | con v4 |
| D-LR-6 | deduplica esatta dei trade ID con la storia nell'indice del journal (righe `TRADE`, schema journal 3); Paper trattiene solo gli ID non ancora durevoli | con v4 |
| D-LR-8 | halt sigillato (certificato v3 con seal dei byte e witness finale): il successore verifica i byte invece di rieseguire le transizioni; la verifica completa diventa offline (`verify_halted_session_offline`) | con v4 |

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
14. `TIMED_REQUALIFICATION.md`

Sintesi committate con gli SHA256 dei file grezzi:
- `results/PHASE_A_SUMMARY.json`
- `results/PHASE_C_SUMMARY.json` (campagna prima di D-LR-5)
- `results/PHASE_C5_SUMMARY.json` (dopo D-LR-5)
- `results/PHASE_C6_SUMMARY.json` (dopo D-LR-6 e D-LR-8)
- `results/PHASE_T_SUMMARY.json` (riqualificazione temporizzata; `criteria_failures` vuoto) e `results/RAW_EVIDENCE_TIMED.json`, il manifest dei dati grezzi in `stark_evidence/long_run_timed_20261016/`
- `results/RAW_EVIDENCE.json`: il manifest dei dati grezzi esterni in `stark_evidence/long_run_bounded_memory_20261015/`.

## Strumenti

| Strumento | Uso |
|---|---|
| `lr_profile.py`, `lr_gc_experiment.py` | profiling e GC (Fase A) |
| `lr_bench.py` | benchmark e soak: workload `audit_bench`, versione e diagnostica selezionabili |
| `lr_differential.py` | 28 traiettorie, v3 contro v4 |
| `lr_legacy42.py` | 42 scenari legacy in default, v3, v4 |
| `lr_trace_v4.py` | attribuzione tracemalloc della crescita sul workload v4 |
| `lr_timed.py` | riqualificazione temporizzata: fixture G3 in v3_V2 / v3_V3 / v4_V3, gemelli, verifiche post-run, tagli di crash, riepilogo con criteri |
| `lr_host.py` | campionatore dell'attività concorrente dell'host |
| `lr_summarize.py` | sintesi (`--phase A`, `C`, `C5` o `C6`) |

Comandi esatti: `stark_evidence/long_run_bounded_memory_20261015/phase_a_runs.sh`, `phase_b5_runs.sh`, `phase_c_runs.sh`, `phase_d_runs.sh`, `phase_c5_runs.sh`, `phase_c6_runs.sh`; per la riqualificazione temporizzata `stark_evidence/long_run_timed_20261016/phase_t_runs.sh`.

## Test

- `recovery/recovery_tests/test_long_run_characterization.py`: 5 test.
- `recovery/recovery_tests/test_execution_diagnostics_v3.py`: 41 test.
- `recovery/recovery_tests/test_long_run_bounded_v4.py`: 140 test, che includono le suite di sessione esistenti rieseguite in v4 e i test di D-LR-5, D-LR-6 e D-LR-8.
- `research/research_tests/test_long_run_timed.py`: 3 test sulla fixture temporizzata nativa in v4 contro v3 (churn e fills, guasti di deadline, variante di storage dichiarata).
