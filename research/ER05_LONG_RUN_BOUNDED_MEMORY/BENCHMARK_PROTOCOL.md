# BENCHMARK_PROTOCOL — misure comparabili per il lavoro long-run

Baseline di riferimento: `595f1200bda1d2e3d2f6463c1dc7503d87e3a0d9`, checkpoint v3. Questo protocollo vale per la Fase A (già eseguita), per i confronti di ogni intervento della Fase C e per il soak della Fase E.

## Regole generali

- **Runtime.** Python 3.14.7 / SQLite 3.54.0 dedicato (`stark_runtime/py3.14.7-sqlite3.54.0/python.exe`), avviato con `-B -s` e `PYTHONHASHSEED=0`.
- **Isolamento.** Un processo nuovo per ogni workload, esecuzioni seriali, nessun altro benchmark in parallelo.
- **Repository.** Worktree pulito al commit dichiarato. Le evidenze stanno fuori dal repository, in `stark_evidence/long_run_bounded_memory_20261015/`.
- **Rete.** Nessun accesso: guard `offline_only()`.
- **Workload.** `research.ER05_FWD01_ENGINEERING_CONSOLIDATION.audit_bench.run` **non modificato**. È la stessa sorgente dei `verified_*` del consolidamento:
  - policy E3B-4 congelata (`PROTOCOL.json` SHA256 `f84c827d…c625a`);
  - owner nativi, WAL/FULL;
  - riconciliazione osservata a ogni ciclo;
  - diagnostica V2 completa.

  Gli eventi sono costruiti e non sono evidenza di mercato.

  | Profilo | Contenuto |
  |---|---|
  | `diagnostics` | churn cancel/replace, nessun fill e nessun reject |
  | `combined` | aggiunge fill parziali e completi, race fill/cancel e reject maker ogni 11 cicli |
- **Strumenti** (solo stdlib, osservazione pura):
  - `lr_profile.py`: timer esclusivi per stadio, GC per stadio, finestre cProfile, inventario dei contenitori, dimensioni trattenute, `gc.get_referrers`, probe di restart su copia byte-per-byte del journal in un processo nuovo;
  - `lr_profile.py --tracemalloc`: attribuzione della crescita fra mark;
  - `lr_gc_experiment.py`: policy GC applicate solo nello slack fra cicli.

## Cosa si misura e dove

| Grandezza | Fonte | Nota |
|---|---|---|
| Loop p50/p95/p99/max per finestre da 100 e 1000 cicli | `bench/RESULT.json` (`rows[].loop_ms`) | stessa definizione del consolidamento (include riconciliazione, owner e diagnostica V2) |
| Ripartizione per stadio | `LR_PROFILE.json` `rows[].stages` | ms esclusivi; il GC è uno stadio separato e viene sottratto allo stadio in cui avviene |
| Pause GC per generazione | `RESULT.json` `gc`, `GC_EXPERIMENT.json` | callback `gc.callbacks` |
| RSS corrente e picco | `GetProcessMemoryInfo` | il picco di processo è monotono: si riporta il picco del processo nuovo di restart separatamente |
| Oggetti vivi per tipo, dimensioni trattenute per owner | inventario ai mark | `sys.getsizeof` sugli oggetti raggiungibili; attribuzione esclusiva nell'ordine dichiarato e dimensione standalone per ogni radice |
| Chi trattiene la storia | `gc.get_referrers` su campioni storici | contenitori riconosciuti per identità |
| Journal su disco | dimensione DB / WAL / SHM ai mark | archivio autorevole |
| Restart | probe in processo nuovo su copia del journal | `read_records`, `restore_owners`, `inspect_recovery_history`; tempo, picco RSS, picco tracemalloc |
| Halt | `bench` `halt_ms`, `replay_ms` | percorso nativo |

- Le ispezioni ai mark avvengono **prima** del timer di ciclo di `audit_bench`: l'hook è su `market_at`, chiamato all'inizio dell'iterazione. Non entrano in `loop_ms`.
- Le finestre cProfile, 50 cicli prima di ciascun mark, sono marcate `profiled` ed escluse dalle statistiche non profilate.
- Il probe di restart gira in un processo separato su una copia del journal, quindi non tocca la sessione in corso: il prefisso verificato confronta `data_version` e i file.

## Confronti obbligatori in Fase C/D

Per ogni intervento si confrontano, con gli stessi comandi:

1. baseline v3 originale (`595f120`);
2. nuova modalità bounded;
3. nuova modalità con diagnostica completa (V2) attiva in parallelo;
4. nuova modalità incrementale con verifica indipendente (replay completo e SHA256 completo calcolati offline).

Un benchmark semplificato non qualifica il runner supervisionato. Per le scadenze temporizzate (route ≤ 65 ms, feedback ≤ 120 ms) servono le fixture temporizzate native (`timed_fixture.py`), non il loop non temporizzato.

## Soak (Fase E)

- Almeno 100 000 cicli accelerati sul profilo `combined`, oppure su un profilo avversariale con churn, fill e reject più densi, dichiarato prima di eseguirlo.
- Finestre da 1000 cicli con tutte le grandezze del paragrafo precedente, più:
  - numero di lookup "a freddo" nell'indice del journal e loro latenza;
  - dimensione del working set;
  - numero di ordini storici, fill e reject.
- Si riportano i conteggi assoluti delle violazioni, non solo i percentili.
- Un singolo soak positivo non è una garanzia illimitata.
- A 1 s di cadenza nominale, 100 000 cicli equivalgono a ~27 h 47 min. Un benchmark accelerato **non** dimostra l'idoneità in tempo reale; vedi anche `CLOCK_RENEWAL_DEPENDENCY.md`.

## Comandi Fase A eseguiti

Lo script con i comandi esatti è `stark_evidence/long_run_bounded_memory_20261015/phase_a_runs.sh`:

```text
python -B -s -m research.ER05_LONG_RUN_BOUNDED_MEMORY.lr_profile --output RAW/diagnostics_9000 --profile diagnostics --cycles 9001 --marks 1000 5000 9000 --profile-window 50
python -B -s -m research.ER05_LONG_RUN_BOUNDED_MEMORY.lr_profile --output RAW/diagnostics_tracemalloc_3000 --profile diagnostics --cycles 3001 --marks 1000 2000 3000 --tracemalloc
python -B -s -m research.ER05_LONG_RUN_BOUNDED_MEMORY.lr_profile --output RAW/combined_9000 --profile combined --cycles 9001 --marks 1000 5000 9000 --profile-window 50
```

Gli esperimenti GC sono in `phase_b5_runs.sh` nella stessa directory. L'unico ciclo aggiunto (9001 invece di 9000) serve a ispezionare lo stato dopo il 9000° ciclo completato.
