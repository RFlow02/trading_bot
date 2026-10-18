# Piano di migrazione (opzione B)

**Regole comuni a ogni fase:**
- opt-in, con V1 predefinita;
- identità dei risultati V1 a flag spenti, compreso il differenziale Codex di 13 scenari e i readout delle fixture;
- FULL confrontata per identità ed esito;
- nessuna modifica a soglie, freshness, tolleranza, default a 500 ms, E3B-4, Risk, OMS, Accounting, Recovery o Quote
  Engine;
- ogni fase ha un commit autonomo e un rollback tramite flag o revert;
- nessuna fase dipende da acquisizioni live per essere qualificata offline. Quelle che richiedono dati live
  dichiarano il budget e attendono autorizzazione.

## Fase 0 — Evidenza di acquisizione (circa 2–4 g)

| | |
|---|---|
| **Moduli** | `research/run_pair_selection.py` (flag `--record-market-events`, sezione `bootstrap_evidence` nel report); `market_data/market_files/validated_mexc.py` (hook evidence-only sui delta prima del seed) |
| **Riuso** | `replay/replay_files/validated_market_recorder.py`, `validated_market_models.py`, `raw_market_recorder.py` (writer off-loop), `attempt_telemetry` |
| **Contratti** | Registrazione `RAW_MARKET_RECORDER_V2` invariata; nuovo blocco di report `bootstrap_evidence` (versionato); la salute del recorder non tocca l'esito nativo |
| **Test** | ON/OFF: report nativo identico (stessa tecnica della qualifica della telemetria); overflow del recorder → registrazione `UNQUALIFIED` ed esito nativo invariato; hook di bootstrap senza effetti su stato e tempi del book (fixture deterministica); limiti di byte |
| **Evidenze** | Overhead a flag acceso (CPU, RSS, byte/min) su fixture; una finestra live autorizzata facoltativa |
| **Completamento** | FULL identica; differenziale identico; overhead ≤ budget dichiarato |
| **Rollback** | Flag spenti (default) |

## Fase 1 — Evidence Builder, ricostruzione e replay V1-equivalente (circa 4–6 g)

| | |
|---|---|
| **Moduli nuovi** | `research/evidence_builder/{reconstruct.py, replay_v1.py, bundle.py}` |
| **Refactor strutturale (identità obbligatoria)** | Estrarre da `observe_pair_profiles` una funzione pura `evaluate_attempt(raw_state, now_ms, limits, buffer, trade_events)` usata sia dal loop live sia dal replay. Un'unica fonte di verità, nessuna duplicazione della policy |
| **Riuso** | `iter_valid_market_records`, readers schema 2, funzioni di `mexc_client` (flow, volatilità, ready, fresh), `record_market_state`, `build_pair_profile`, `select_pairs` |
| **Contratti** | `EvidenceBundle` V1 (digest degli input, `builder_version`, parametri, finestra); schedule `LIVE` e griglie dichiarate |
| **Test** | Identità del loop live prima e dopo l'estrazione (FULL, fixture temporali, differenziale); il replay della registrazione di una fixture riproduce byte per byte i buffer e il report live; doppio replay identico; **proprietà anti-look-ahead** (gli eventi dopo t, alterati, non cambiano l'esito a t); fault injection (GAP, cambio di lineage, perdita del recorder → `DATA_INVALID`) |
| **Evidenze** | Su almeno una registrazione live autorizzata: lo schedule `LIVE` riproduce la sequenza di esiti della telemetria. Ogni discrepanza è contata e spiegata |
| **Completamento** | Identità del 100% sulle fixture; 0 discrepanze non spiegate sul live |
| **Rollback** | Builder offline: nessun impatto runtime; il refactor si annulla con il revert del commit |

## Fase 2 — Evidenza a tempo di evento e classificazione del Selector (circa 3–5 g)

| | |
|---|---|
| **Moduli nuovi** | `research/evidence_builder/event_time.py` (etichette `LIVE_VALID`, `RETRO_CERTIFIED_UNCHANGED`, `UNCERTIFIED_TAIL`, `INVALID`; mid e markout dagli eventi); `research/evidence_builder/classification.py` (`evidence_class` per gate) |
| **Contratti** | Contratto nuovo, separato dalla vista V1; nessuna sostituzione delle metriche V1 nei report esistenti |
| **Test** | Certificazione solo con delta contiguo nella stessa lineage e generation; coda non certificata; nessun mid precedente al target; `UNAVAILABLE` mai PASS; mutazioni con verdetti verificati dall'esecuzione |
| **Evidenze** | Confronto fra vista V1 e tempo di evento sulle stesse registrazioni; differenze documentate come contratto nuovo |
| **Completamento** | Protocollo di `VALIDATION_PROTOCOL.md` pre-registrato e criteri soddisfatti offline |
| **Rollback** | Moduli offline |

## Fase 3 — Replay appaiato A/C e studio dello scheduling (circa 2–3 g più una campagna autorizzata)

- Una campagna con registrazione abilitata (budget da autorizzare), poi replay offline degli schedule 500 ms, 200 ms e
  a scadenze assolute **sugli stessi byte**.
- La campagna live serve a misurare l'overhead reale; il replay serve a isolare gli effetti di campionamento.
- Nessun cambio di default discende da questa fase.

## Fase 4 — Research Controller, offline e poi shadow (circa 3–5 g)

| | |
|---|---|
| **Moduli nuovi** | `research/research_controller.py` (decisioni pure su `EvidenceBundle` e budget) |
| **Integrazione shadow** | Decisioni calcolate e registrate accanto alle esecuzioni V1, **senza agire** |
| **Test** | Semantica dei 6 stati; budget rigidi; **invarianza anti-optional-stopping** (a parità di conteggi di sufficienza, valori delle metriche diversi danno la stessa decisione di proseguire); nessuna promozione verso l'orchestratore |
| **Completamento** | Decisioni shadow riproducibili offline su tutte le campagne disponibili |
| **Rollback** | Modulo non usato |

## Fase 5 — Proposte di adattatore e readiness, qualificate separatamente

- **`snapshotDelay` (F4):** confronto fra trattamenti con registrazione. Si valuta la riduzione della latenza di seed
  contro la frequenza di `SNAPSHOT_BEHIND_CACHE`. È un cambio dell'adattatore, quindi richiede approvazione,
  qualifica e confronto fra trattamenti non aggregati.
- **Readiness (F5):** per l'evidenza di ricerca distinguere `BOOK_READY` (book, ticker e flow) da `TRADE_READY`. Il
  default V1 dell'observer resta invariato.

## Fase 6 — Condizionale: sessione di acquisizione multi-finestra

Solo se le fasi 1–4 mostrano che la continuità del feed resta il collo di bottiglia misurato. Un solo adattatore,
finestre contigue, durata limitata, FAIL_STOP per simbolo. Sostituirebbe le chiamate multiple all'observer di
Balanced e Probed.

## Deprecazioni

Nessuna prima della fase 6. Eventuali deprecazioni (per esempio le chiamate ripetute all'observer in
`probed_discovery`) solo dopo una sostituzione qualificata.
