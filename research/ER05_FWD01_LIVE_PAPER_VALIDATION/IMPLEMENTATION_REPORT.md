# FWD-01: implementazione offline

**Verdetto: PARTIALLY_READY_WITH_BLOCKERS.**
Sono consegnati codice, test, benchmark paired e strumenti riproducibili. Non è autorizzato né qualificato il primo avvio forward.
READINESS_STATUS.md distingue i gap chiusi dai blocchi residui. I documenti preesistenti restano la fotografia della fase di progetto.

## Cambiamenti

- Recovery opt-in: prefisso durevole verificato, parsing del solo suffisso e proiezione incrementale degli owner con le stesse transizioni.
  La cache è una struttura di accelerazione, legata a checkpoint e digest durevoli; resta una ricostruzione indipendente completa.
- Maker-only: configurazione dal piano a GENESIS e restore; riconciliazione dei reject anche prima dell'ACK. Il default storico non viene scritto in GENESIS.
- Forecast: formulazione completa, limitata a 100.000 slot, con le stesse CycleClock e verifiche per ogni slot. Il percorso ≤100 conserva il comportamento.
- Piano E3B-4: letto dalla fonte SHA-bound, tre livelli per lato, base zero, 1.000 quote, inventario/quote/guard/fee conservati.
  La deviazione timeout è derivata dall'intero orizzonte, non scelta da un esempio. Nessun'altra regola Risk cambia.
- PaperExchange: inserimento ordinato della coda e indice degli ordini attivi. Gli ordini terminali e tutte le diagnostiche restano conservati.
- Evidenza: manifest esterno, conversione CausalFrame→E2A verificata, reference pubblicazioni native, L1/L2 dal journal e metriche esatte dove valutabili.
- Prospettico: configurazione offline, freeze bozza, protocollo derivato, validazione prima dell'economia e riuso degli analizzatori E3B/EXE/RCA.
- REST opzionale: processo separato, solo GET pubblico, limiti espliciti, byte raw e ricevute fsync, nessun retry. Provato con fixture offline.

## Limiti che determinano il verdetto

Il replay completo ad ogni ciclo è eliminato nel percorso opt-in, ma CP v2 richiede ancora witness dello stato intero e riconciliazione nativa.
G2 resta parziale: la prova da 2.000 cicli è un test ingegneristico e non qualifica 30 minuti a p99≤250 ms/degrado≤20%.
Tre unavailable_policy congelate sono RECORD_ONLY, mentre Health temporizzato esige VETO/HARD_STOP: non sono state cambiate senza autorizzazione.
G6 verifica fedeltà dei dati, non equivalenza economica fra clock/book builder diversi. G7 ha L1/L2, mentre L3/L4 e varie sensibilità restano da qualificare.
Una lista manuale di classificazioni, anche vuota, non abilita valid_for_economics.

## Modifiche al codice

| File | Tipo |
|---|---|
| integration/integration_files/timing_envelope.py | MODIFIED |
| integration/integration_tests/test_fwd_forecast.py | NEW |
| paper_execution/paper_files/event_queue.py | MODIFIED |
| paper_execution/paper_files/paper_exchange.py | MODIFIED |
| recovery/recovery_benchmarks/benchmark_paper_qualification.py | MODIFIED |
| recovery/recovery_files/durable_journal.py | MODIFIED |
| recovery/recovery_files/execution_evidence.py | MODIFIED |
| recovery/recovery_files/fresh_session.py | MODIFIED |
| recovery/recovery_files/history_inspection.py | MODIFIED |
| recovery/recovery_files/journal_prefix.py | NEW |
| recovery/recovery_files/paper_reconciliation.py | MODIFIED |
| recovery/recovery_files/recovery_coordinator.py | MODIFIED |
| recovery/recovery_files/state_bridge.py | MODIFIED |
| recovery/recovery_files/supervised_trial.py | MODIFIED |
| recovery/recovery_tests/test_fwd_incremental.py | NEW |
| research/ER05_E3B4_ECONOMIC_DIAGNOSTICS/runner.py | MODIFIED |
| research/ER05_FWD01_LIVE_PAPER_VALIDATION/engineering_bench.py | NEW |
| research/ER05_FWD01_LIVE_PAPER_VALIDATION/evidence.py | NEW |
| research/ER05_FWD01_LIVE_PAPER_VALIDATION/historical_bench.py | NEW |
| research/ER05_FWD01_LIVE_PAPER_VALIDATION/journal_report.py | NEW |
| research/ER05_FWD01_LIVE_PAPER_VALIDATION/microbench.py | NEW |
| research/ER05_FWD01_LIVE_PAPER_VALIDATION/offline.py | NEW |
| research/ER05_FWD01_LIVE_PAPER_VALIDATION/paired_bench.py | NEW |
| research/ER05_FWD01_LIVE_PAPER_VALIDATION/plan.py | NEW |
| research/ER05_FWD01_LIVE_PAPER_VALIDATION/prospective.py | NEW |
| research/ER05_FWD01_LIVE_PAPER_VALIDATION/qualification.py | NEW |
| research/ER05_FWD01_LIVE_PAPER_VALIDATION/recovery_boundaries.py | NEW |
| research/ER05_FWD01_LIVE_PAPER_VALIDATION/reference.py | NEW |
| research/ER05_FWD01_LIVE_PAPER_VALIDATION/rest_sampler.py | NEW |
| research/ER05_FWD01_LIVE_PAPER_VALIDATION/rest_x0_check.py | MODIFIED |
| research/ER05_FWD01_LIVE_PAPER_VALIDATION/suite_runner.py | NEW |
| research/research_tests/test_fwd_tools.py | NEW |
| research/run_mexc_supervised_paper.py | MODIFIED |

SOURCE_CHANGES.json registra hash prima/dopo. I test e le misure sono descritti in VALIDATION_RESULTS.md, OWNER_COMPATIBILITY.md e PERFORMANCE_RESULTS.md.
I dati raw nuovi sono esterni al repository: C:/Users/flavi/Documents/Python/Progetti/stark_evidence/er05_fwd01_engineering_20261015.
Nessuna rete MEXC, API privata, credenziale, esecuzione reale, spesa, servizio, cattura o sessione live è stata avviata.
Nessun commit o push.
