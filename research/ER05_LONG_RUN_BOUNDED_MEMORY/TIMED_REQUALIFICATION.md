# TIMED_REQUALIFICATION — riqualificazione temporizzata nativa, checkpoint v4 + V3, fix G3

**Baseline:** `76f2d3e` (branch `long-run-bounded-memory`, con il fix G3 `e612785` incluso). Nessun codice di prodotto cambiato da allora: solo harness di ricerca e test.

**Esito:** **tutti i criteri soddisfatti** (`results/PHASE_T_SUMMARY.json`, campo `criteria_failures` vuoto).

**Dati grezzi:** `stark_evidence/long_run_timed_20261016/`, 1769 file, 4,98 GB, con manifest `MANIFEST.json`. SHA256 del manifest `9bc4b818…3e5996` in `results/RAW_EVIDENCE_TIMED.json`.

**Comandi esatti:** `phase_t_runs.sh` nella cartella dei dati.

## Cosa è stato rieseguito e come

**Fixture.** È quella nativa della qualifica G3 (`ER05_FWD01_ENGINEERING_CONSOLIDATION/timed_fixture.py`), invariata in clock, wire sintetico reale, driver del feed, adapter, runner, owner, schedule, deadline e guard:
- cadenza 1000 ms, route 65 ms, feedback 120 ms, loop guard 250 ms;
- latenza Paper 150/150/150/200 ms;
- Health 1000/1000 ms.

**Hook aggiunti alla fixture.** Due, opzionali, con default che riproducono G3 byte per byte (verificato dalla regressione sotto):
- `variant(plan)`: una variante di storage del piano già validato;
- `verifier(...)`: la verifica L2 per v4. Il percorso lungo di G3 legge gli owner con storia completa, che in v4 non esistono più.

**Tre varianti** (`lr_timed.py`):

| Variante | Piano | Ruolo |
|---|---|---|
| `v3_V2` | FWD_L_SAFETY_V1 congelato, come lo eseguiva G3 | regressione del percorso di default |
| `v3_V3` | stesso piano, diagnostica V3 | gemello di riferimento |
| `v4_V3` | stesso piano, checkpoint v4 + diagnostica V3 | candidato |

La variante cambia **solo** `owner_inputs.checkpoint_version` ed `execution_diagnostics`: la differenza viene calcolata e verificata a ogni run. Tutti gli altri controlli del runner passano, incluso "v4 richiede V3".

**Il validatore del profilo congelato rifiuta il piano v4** (`frozen FWD owner configuration differs: checkpoint_version`): FWD_L_SAFETY_V1 fissa il checkpoint 3. Il rifiuto è registrato a ogni run, **non è stato modificato né aggirato in silenzio**. Usare v4 in un trial FWD-L richiede una modifica del profilo approvata da te (vedi sotto).

**I gemelli hanno la stessa identità di sessione** (uuid fissato), quindi le righe di evidenza si confrontano direttamente.

## Scenari

| Gruppo | Run |
|---|---|
| Nominali | `flat` (1800 aperture, 1804 cicli), `churn` e `fills` a 20 aperture (come G3) e a 1800 aperture, ciascuno in v3_V3 e v4_V3; i corti anche in v3_V2 |
| Guasti iniettati | `route_fault` (66 ms), `feedback_fault` (121 ms), `completion_fault` (121 ms dopo il COMMIT), `late` (+1500 ms), `expiry` (Q0 in scadenza), in tutte e tre le varianti; `late` anche limitato a 20 cicli come in G3 |
| Stabilità | `flat` v4 ripetuto 3 volte |
| Sotto contesa | `flat` v4 con 8 processi a CPU piena in parallelo (metà dei 16 core logici) |
| Crash | tagli coerenti del journal `flat` v3 e v4 a 1, 101, 999, 1500 e 1800 cicli, più code incomplete da 1 a 3 record dopo 1500 cicli. Ogni taglio è un COMMIT FULL in WAL seguito dalla morte del processo; in v4 si tagliano insieme record e righe d'indice, come in un crash reale |
| Carico lungo | il soak non temporizzato da 100 000 cicli ripetuto con il campionatore dell'host |

**Attività dell'host** (`lr_host.py`, solo stdlib):
- ogni secondo: occupazione della CPU di sistema e carico di memoria;
- ogni 60 s: i processi con più CPU consumata.

È registrata per tutta la campagna (`HOST.ndjson`) e per il soak (`soak_HOST.ndjson`); ogni run riporta l'attività nel proprio intervallo.

## Deadline e latenze (tempi fisici `perf_counter`, run nominali)

| | v3 (peggiore fra le run) | **v4 (peggiore fra le run)** | Budget |
|---|---|---|---|
| D → route: p99 / max | 6,6 / 37,7 ms | **7,0 / 31,4 ms** | 65 ms |
| D → feedback: p99 / max | 6,7 / 37,8 ms | **7,2 / 31,6 ms** | 120 ms |
| D → completamento: p99 / max | 10,8 / 43,0 ms | **11,6 / 40,7 ms** | 120 ms |
| Loop: p99 / max | 18,6 / 51,3 ms | **20,6 / 48,9 ms** (contesa inclusa) | 250 ms |
| Slot saltati, ritardo | 0 | **0** | — |
| Violazioni | 0 | **0** | — |

Altre misure:
- **Ripetizioni di `flat` v4:** loop p99 18,2 / 18,2 / 18,2 ms.
- **Contesa** (CPU dell'host al 58 % di media, picco 69 %): D→route massimo 17,7 ms, loop p99 20,6 ms, 0 violazioni.
- **Guasti iniettati:** generano esattamente la violazione sintetica attesa al ciclo 5 e nient'altro, identici in v3 e v4.

## Pending-CANCEL (G3), Health, halt, restart, fail-closed

| Proprietà | Esito |
|---|---|
| Continuità dei pending-CANCEL | `churn` a 1800 aperture: 469 cicli in modalità ristretta (`RECONCILIATION_UNAVAILABLE`), **0 PLACE** in quei cicli, 451 conferme di cancel reali, identici fra v3 e v4. `fills` a 1800: 24 cicli ristretti e 24 conferme, identici |
| Health e Risk | righe di evidenza identiche fra v3 e v4 in ogni ciclo di ogni scenario (motivi Risk, Health, intent, risposte, Accounting, catena V3 degli ordini Paper) |
| Halt pulito | `flat`, `churn`, `late`: DRAINED e CLEAN; in v4 certificato **sigillato** (v3), verifica offline completa superata |
| Restart | il successore verifica il predecessore in **72–91 ms** in v4 (seal), contro 1,0–1,6 s del replay in v3, a ~1800 cicli. L'halt v4 (replay completo + seal) richiede ~2,1 s |
| Fail-closed | guasti di route, feedback e completamento: CYCLE_FAILED, quarantena, successore **rifiutato**. `expiry`: QUALIFICATION_EXPIRING, halt non pulito, successore rifiutato. `fills`: halt non pulito per inventario residuo, successore rifiutato. Identici in v3 e v4 |
| Live = replay (v4) | uguali in ogni run terminata a confine di ciclo. Nei guasti di route e feedback lo stato live è avanti di un ciclo non scritto nel checkpoint (audit e guard): è il fail-stop documentato, senza rollback e con quarantena. Lo stesso vale in v3 |
| L1 / L2 | L1 `QUALIFIED_EVIDENCE` ovunque. L2 streaming `EXACT` (l'Accounting di ogni checkpoint uguale alla sua riga di evidenza) ovunque, tranne `completion_fault`: `INCOMPLETE_CYCLE_EVIDENCE` come in G3, perché il guasto avviene dopo il COMMIT del checkpoint |
| Crash | 8/8 tagli PASS: code incomplete rifiutate, prefissi completi ripristinati; witness e Accounting **identici fra v3 e v4** a ogni taglio |

## RSS e stabilità sotto carico

- **RSS durante la run, 1800 cicli temporizzati:**
  - `flat` +3 MiB in v4 contro +10 MiB in v3;
  - `churn` +2 MiB contro +16 MiB;
  - `fills` +3 MiB contro +19 MiB.
- **Picco di processo con la verifica post-run:** 357–393 MiB in v4, contro 430–524 MiB in v3.
- **Soak da 100 000 cicli con campionatore:**
  - p50 13,3 ms, p99 17,8 ms, 0 cicli sopra 65 ms;
  - prime contro ultime 5 finestre: p50 +0,02 %, p99 +1,2 %;
  - RSS +4,8 MiB; al massimo 6 ordini residenti; 0 trade ID.
- **Gradino di latenza.** Fra ~12 000 e ~20 000 cicli la media sale di +0,4–0,6 ms (dopo l'allineamento delle finestre con i campioni dell'host), poi rientra. Nello stesso intervallo:
  - la CPU dell'host sale all'8,2 % contro il 6,8 % del resto del soak;
  - gli unici elenchi di processi che mostrano ChatGPT (2,3 s e 4,4 s di CPU) e Snipping Tool cadono lì.

  Nel soak precedente il gradino stava altrove (31 000–95 000) e in entrambi i casi rientra con la storia in crescita. **È attività concorrente dell'host, non costo di STARK.**

## Equivalenza e regressione

| Prova | Esito |
|---|---|
| Gemelli v3_V3 / v4_V3, 10 scenari | **10/10 EQUIVALENT**, 0 differenze non dichiarate. Dichiarate: durata fisica della chiamata owner; byte del record di checkpoint (versione, fingerprint, prefisso); versione e percorso nell'header; snapshot di sessione a fine trial (working set v4, D-LR-4) |
| v3_V2 sul branch contro l'archivio G3 (`e612785`) | **8/8 scenari con esito nativo identico**; `late` confrontato alla pari, limitato a 20 cicli |
| Suite completa | 3850 test (+3 nuovi: `research_tests/test_long_run_timed.py`); solo gli 8 problemi noti di pin OS, per identità |
| 28 traiettorie / 42 scenari legacy | 28/28 EQUIVALENT; 42/42 identici in default, v3 e v4 |

## Limiti dichiarati (non bloccanti per la qualifica offline)

- **Fixture accelerate.** I tempi fisici misurano CPU e storage; gli endpoint sintetici verificano le guard. Non è una sessione di 30 minuti in tempo reale.
- **Il profilo FWD_L_SAFETY_V1 fissa il checkpoint 3.** Abilitare v4 + V3 in un trial FWD-L richiede la tua approvazione di una modifica del profilo, per esempio un FWD_L_SAFETY_V2 che ammetta `checkpoint_version` 4 con `execution_diagnostics` V3 e non cambi altro. Questa campagna **non** l'ha fatta.
- **L'halt resta O(storia):** ~2 s a 1800 cicli, ~5 min a 100 000. Una sessione temporizzata è comunque limitata dalla Q0 a ~1800 cicli.
- **Clock multi-epoch non qualificato:** è un prerequisito indipendente (`CLOCK_RENEWAL_DEPENDENCY.md`).
- **L3/L4 economici non eseguiti:** nessuna validità economica dichiarata.
