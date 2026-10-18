# Architettura attuale della pipeline di ricerca (master `d76e24e`)

Ricostruita dal codice: import reali, call graph dei runner, letture di file e clock. Nessuna esecuzione live.

## Flusso

```
run_pair_selection.run_selection          (un processo, una chiamata)
 ├─ ValidatedMexc()  ── creato qui, chiuso nel finally
 ├─ load_markets / defaultSymbols / fetch_tickers        (REST pubblico)
 ├─ ammissione: Legacy prescreen | Balanced/Probed allocate + enrichment | Targeted admit
 ├─ observer: observe_pair_profiles(...)  ×1 (Legacy/Targeted) | ×finestre e sonde (Balanced/Probed)
 │    ├─ start_market_streams → 5 task per simbolo (ticker, depth, trade, flow 100 ms, volatilità 1 s)
 │    ├─ warm-up: sleep relativo, is_state_ready ∧ is_state_fresh
 │    ├─ osservazione: sleep relativo, campione tutto-o-niente → buffer
 │    ├─ build_pair_profile (coverage da intervalli fra campioni, max_gap 1 s)
 │    ├─ markout e post-fill dai mid campionati (tolleranza 250 ms)
 │    └─ stop_market_streams
 ├─ select_pairs (7 gate rigidi + ranking relativo alla coorte)
 └─ report JSON (+ telemetria opt-in) → strict_report
orchestration.LiveResearchSource: una run_selection per iterazione → decide() su 6 gruppi di gate
```

## Componenti

| Componente | Responsabilità effettive | Stato | Clock | Isolamento dei fallimenti |
|---|---|---|---|---|
| `validated_mexc.ValidatedMexc` | Adattatore CCXT 4.5.78 con sorgenti pinnate, solo pubblico. Snapshot REST a 2.000 livelli al bootstrap, applicazione dei delta, contiguità dei nonce | Book CCXT in memoria per istanza; `bootstrap_evidence` (50), `snapshot_errors` (30), `callback_ms` | monotonic per i costi; wall implicito di CCXT | Un errore di book colpisce un solo simbolo; un errore di trasporto invalida tutti i book |
| `book_integrity.BookSupervisor` | Stati BOOTSTRAPPING → VALIDATING (seed) → ACTIVE (≥ 2 delta applicati dopo il seed); GAP, OVERLAP, BACKWARDS, CROSSED o strutturali portano a FAIL_STOP (default) | `BookStatus` per simbolo, ultime 2.000 transizioni, `native_counts` | monotonic delle transizioni | Fail-closed sincrono; il recupero è opt-in (`mexc_stream_supervisor`) |
| `mexc_client` (task degli stream) | Scrivono un dict mutabile condiviso `raw_state` per simbolo; calcolano flow (100 ms) e volatilità (1 s) | `raw_state`, deque dei trade (senza limite, salvo `trade_retention_limit`) | **wall `time.time()`** per tutti i `*_received_ms`; timestamp dell'exchange dal payload | Il fallimento di un task si rileva con `get_stream_failure` ad ogni giro |
| `is_state_ready` | Book ACTIVE e 14 campi presenti, **compreso il primo trade ricevuto** | — | — | — |
| `is_state_fresh` | Book ACTIVE ed età di ticker, depth e flow ≤ 2.000 ms. `depth_received_ms` avanza **solo quando il book cambia** | — | wall | — |
| `market_observer.observe_pair_profiles` (circa 700 righe) | Ciclo di vita degli stream, warm-up, campionamento, consumo dei trade, buffer, profili, markout, stampa della validazione direzionale, hook di diagnostica e telemetria | Buffer per finestra; stream creati e distrutti per chiamata | sleep relativo; `now_ms` wall | Simboli rimossi su fallimento dello stream; `TimeoutError` se nessun warm-up riesce |
| `attempt_telemetry` | Una riga NDJSON per tentativo (opt-in, limitata, thread writer) | ≤ 16 MiB per sessione | wall della policy + monotonic dei bracket | Una perdita rende la diagnostica UNAVAILABLE e non tocca le decisioni |
| `pair_selector` | `build_pair_profile` (coverage = tempo valido fra campioni ≤ max_gap / durata), 7 gate PASS/FAIL/UNAVAILABLE, ranking | — | tempi in secondi wall | Configurazione non valida produce ValueError |
| `run_pair_selection.run_selection` | Crea e chiude l'adattatore; metadata, ammissione, prescreen, allocazione, storia, arricchimento, osservazione, Selector, report, telemetria | Report in memoria | wall UTC | Ogni fase porta a `<STAGE>_FAILED` con i parziali conservati |
| Discovery (`balanced`, `probed`, `targeted`) | Più chiamate all'observer **sulla stessa istanza dell'adattatore** | — | — | Un fallimento tecnico ferma l'acquisizione |
| `orchestration.evaluation.LiveResearchSource` | Una `run_selection` per iterazione, quindi un adattatore e un bootstrap nuovi a ogni iterazione | Recorder dell'attività | `clock_ms` dell'orchestratore | Veti nella decisione |
| `replay.raw_market_recorder` (schema 1), `validated_market_recorder` (schema 2) | Registrazione limitata e non bloccante di ticker, trade, book validato (±100 bps, nonce, lineage, transport generation), transizioni di validità e eventi degli stream | JSONL off-loop | wall, monotonic, enqueue e dequeue per evento | Overflow trattato come perdita esplicita, mai troncamento |
| `mexc_frame_tap`, `mexc_d1_decoder`, `mexc_causal_driver` (percorso Paper/D1) | Ricevute dei frame binari, decodifica, `CausalFrame` immutabili con catena di hash, top autorevole al nonce | Limitato; dedup dei trade su disco | clock di ricevuta, decodifica, applicazione e disponibilità | Fail-closed in caso di perdita. **Strumento singolo, consumato da Recovery e Paper** |
| Readout (`coverage_integrity`, `markout_tolerance`, `temporal_sampling`, calibrazione) | Diagnostica offline con verifica dei digest | — | — | UNAVAILABLE se l'evidenza è incompleta |

## Contratti pubblici rilevanti

- **Runner:** CLI di `run_pair_selection` (flag, exit code 0/1/2) e schema del report (`pipeline_counts`, `profiles`, `selector_results`, `observation_diagnostics`, `discovery`/`targeted_research`, `attempt_telemetry`).
- **Observer:** firma di `observe_pair_profiles`, `MarketState`, `PairProfile`, `SelectionResult`/`GateResult`; il Selector configurato con 8 campi esatti.
- **Recorder:** schemi `RAW_MARKET_RECORDER_V1/V2` con lettori stretti e `iter_valid_market_records`.
- **Orchestratore:** `decide()` con i gruppi ranking, data_quality, technical, activity, economic, operational.

## Costi misurati (Market Data Calibration V1, 12 finestre)

- **CPU del runner:** circa 4,3–4,7 s per finestra, quasi tutta per importazioni e avvio. La fase di osservazione costa 0,5–0,9 s di CPU ogni 120 s.
- **RAM e disco:** picco di 176 MiB; 0,4–0,9 MiB di evidenza per finestra.
- **Frequenze su ZK:** ticker 10 ritorni/s costanti, depth 1,2–2,3/s, trade 0,03–0,05/s.
