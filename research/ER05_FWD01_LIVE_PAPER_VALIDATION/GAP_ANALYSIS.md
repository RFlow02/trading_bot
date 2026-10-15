# ER05-FWD-01 — Gap analysis e modifiche minime

Nessuna modifica è implementata in questa fase. Per ogni gap: causa nel codice, patch proposta, test richiesti, costo stimato.

Stime di sforzo: giornate di lavoro di sviluppo, test mirati inclusi, suite completa esclusa.

## Gap che bloccano FWD-01A (Paper live, 30 min, policy E3B-4)

### G1 — Arrivo maker-only non configurabile nell'owner live

- **Causa.** `recovery/recovery_files/fresh_session.py:329-330` chiama `create_paper_exchange(...)` senza `place_arrival_policy`, quindi
  vale il default `HISTORICAL_REST` (`paper_execution/paper_files/oms_paper_adapter.py:48-58`). In E3B-4 (e in ER05-D3) valeva
  `MAKER_ONLY_REJECT_CROSSED`: un ordine che incrocia all'arrivo viene rifiutato. In live invece resterebbe in book.
- **Patch.**
  - Aggiungere `place_arrival_policy: PlaceArrivalPolicy = HISTORICAL_REST` a `RecoveryCoordinator.initialize_fresh_session` e a
    `_FreshPaperSession`, e passarlo a `create_paper_exchange`.
  - Registrarlo nella configurazione GENESIS **solo quando non è il default**, così i journal esistenti restano byte-identici.
  - Ripristinarlo nel percorso di recovery (`state_bridge`) quando un journal lo dichiara.
  - Nel runner, leggerlo da `owner_inputs.place_arrival_policy` (opzionale, default invariato).
- **Test.**
  - GENESIS e journal di una sessione default identici alla fixture congelata.
  - Una sessione maker-only rifiuta un arrivo che incrocia e lo segnala all'ACK.
  - La recovery da un journal maker-only ricrea la stessa policy.
  - Il piano senza il campo resta valido.
- **Costo.** 1 giornata. Tocca un owner di produzione (recovery): richiede autorizzazione esplicita.

### G2 — Costo per ciclo lineare nella storia della sessione

- **Causa.** Riconciliazione, START e CHECKPOINT rigiocano l'audit completo a ogni ciclo. Lo dicono i report del progetto
  (`docs/D1_4B_1_2_CONTINUITY_QUALIFICATION.md:180`; `docs/D1_4B_3_CAUSAL_INTEGRATION_PERFORMANCE.md:82, 258`).
  - A 100 checkpoint con churn: D→route p50 25,5 ms, D→completamento 84,9 ms, blocco del loop 222 ms. A 0 checkpoint il blocco del
    loop vale circa 17 ms.
  - La strategia E3B-4 fa cancel/replace ogni secondo: è il profilo peggiore.
  - Estrapolazione lineare (non misurata): a 1800 cicli il blocco del loop arriverebbe all'ordine dei secondi.
- **Patch.** Replay incrementale dell'audit da un prefisso verificato (`_restore_state`), come proposto e rinviato in D1.4B-3. Serve
  una prova di equivalenza: stato identico al replay completo a ogni checkpoint, su tutte le traiettorie del benchmark.
- **Test.**
  - Equivalenza su almeno 28 traiettorie esistenti, più una da 2000 cicli con churn.
  - Benchmark con costo per ciclo piatto (pendenza non significativa) fino a 2000 checkpoint.
  - Crash e recovery del WAL invariati.
- **Costo.** 3–5 giornate. È il gap più grande e tocca contratti frozen della recovery.
- **Alternativa senza patch.** Trial da al massimo 25–50 cicli. A 1 s di cadenza sono meno di un minuto: inutili per l'economia.

### G3 — Piano FWD con la policy E3B-4

- **Causa.** Il piano qualificato `docs/D1_4B_7_TRIAL_PLAN_CANDIDATE.json` **non è** E3B-4. Ha un livello, k = 1, step 0,5, BID 20
  USDT e ASK 0, skew 0,2, rapporti 0,2–0,8 e Risk diverso (max ordine 150, perdita realizzata 5, ordini attivi 4, burst 3 in 100 ms,
  timeout 1920 ms).
- **Patch.** Nuovo piano `STARK_SUPERVISED_PAPER_PLAN_V1` con questi parametri:

  | Voce | Valore |
  |---|---|
  | `quote_config` | come in `research/ER05_E3B4_ECONOMIC_DIAGNOSTICS/PROTOCOL.json` → `policy.quote` |
  | `inventory_config` | `policy.inventory` di E3B-4 |
  | Capitale | 0 base / 1000 quote |
  | Fee | 0 / 0,002 |
  | `risk_config` | `config_payload(research.ER05_C_ETH_STATEFUL_REPLAY.replay.risk_config())` |
  | `latency_config` | arrivo e ACK 150 ms, cancel 150 / 200 ms |
  | Cadenza | 1000 ms |
  | Policy d'arrivo | maker-only (dopo G1) |

  I bound di durata seguono il paragrafo "Capacità" di `READINESS_AUDIT.md`.
- **Test.** `validate_paper_plan` accetta il piano. Il payload Risk è identico byte per byte a quello di E3B-4, fatta eccezione per la
  deviazione dichiarata in G4.
- **Costo.** 0,5 giornate.

### G4 — Geometria temporale e timeout del Risk

- **Causa.** `results/TIMING_FORECAST.json`. Con le latenze E3B-4 e la forma della Q0 archiviata (deriva 100 ppm), le deadline
  candidate valgono 3120 ms all'apertura e 4120 ms dopo 30–45 minuti. `validate_paper_plan` impone che i timeout del Risk coincidano
  con quelli del trial (`research/run_mexc_supervised_paper.py:87-90`), e il preflight rifiuta se il forecast li supera
  (`recovery/recovery_files/supervised_trial.py:283-285`).
- **Decisione richiesta** (non tecnica):
  - **(a)** Timeout pending-new e cancel-pending di FWD pari al massimo previsto per la durata dichiarata (4120 ms per 30 min). È una
    deviazione dichiarata dal Risk E3B-4.
  - **(b)** Qualificare una deriva locale più bassa, che restringe l'intervallo e la compensazione. Richiede nuova evidenza sul
    clock.

  Raccomandata (a) per FWD-01A: questi timeout fanno solo da veto sui nuovi ordini.
- **Conseguenza da dichiarare in ogni report.** La latenza effettiva verso la venue Paper sarà di circa 2,4–3,2 s, contro 150 ms in
  E3B-4. Le economie live sono uno scenario temporale diverso; RCA-01 ha mostrato che reject e buchi di ciclo di vita crescono con
  questo tipo di ritardo.

### G5 — Previsione del timing limitata a 100 cicli

- **Causa.** `supervised_trial.py:268` prevede `min(100, max_trial_cycles)` cicli, poi `:273` legge `rows[opening_cycles - 1]`: con
  `opening_cycles > 100` c'è un `IndexError`, non intercettato perché `:271` cattura solo `ValueError`. `timing_envelope` rifiuta
  più di 100 cicli (`integration/integration_files/timing_envelope.py:13`).
- **Patch.** Previsione a finestre: la finestra iniziale più quella dell'ultima apertura (inizio a `(opening_cycles − 100) ×
  cadence`), come fa `offline_forecast.py`. Il preflight richiede che entrambe stiano nei timeout. L'indice viene limitato alla
  finestra.
- **Test.**
  - `opening_cycles = 1800` senza eccezione.
  - Rifiuto quando la finestra finale supera i timeout.
  - Comportamento identico al precedente con `opening_cycles ≤ 100` (fixture D1.4B-7).
- **Costo.** 1 giornata (owner recovery: autorizzazione esplicita).

### G8 — Riqualificazione offline del nuovo piano

- **Cosa.** Rieseguire l'harness della qualificazione finale (`stark_evidence/final_paper_trial_qualification/final_paper_qualification.py`:
  42 replay su 11 scenari, con e senza fill) adattato al piano G3 e a una durata di 30 minuti. Poi un preflight pubblico con esecuzione
  **disabilitata**, autorizzato a parte.
- **Costo.** 1 giornata più circa 5 minuti di preflight.

## Gap che non bloccano FWD-01A ma servono a FWD-01B/C

| Gap | Causa | Patch proposta (research-only) | Costo |
|---|---|---|---|
| G6 Replay offline dei frame live | `frames.ndjson` del trial è in formato `CausalFrame` (`integration/integration_files/shadow_consumer.py:85`); `NativeSource` legge solo bundle E2A (`research/ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION/source.py:30-60`) | Convertitore che ricostruisce un bundle E2A (byte originali e ricevute già presenti) più `intent`, `config` e `manifest`, verificato con `capture.py --verify` e `NativeSource` | 1 g |
| G7 Report economico della sessione live | Gli analizzatori E3B-4, EXE-01 e RCA-01 leggono tracce E3B, non journal live | Adattatore journal → fill, ordini e Accounting, più mid dai frame; metriche come `METRICS_SPEC.md` | 1–2 g |
| G9 Campionatore REST dei trade | Il runner non fa HTTP durante ACTIVE; `PublicRESTRecorder` ammette al massimo 64 richieste | Processo separato e indipendente: GET `/api/v3/trades` (ETHUSDT, limit 1000) ogni 60 s, budget dichiarato, nessuna interazione con il trial; facoltativa una prova su `aggTrades` | 0,5–1 g |
| G10 Sessioni oltre circa 60 min | `max_bytes` ≤ 256 MiB e `max_trade_ids` ≤ 10 000 nel validatore (`research/run_mexc_supervised_paper.py:78-84`) | Nessuna patch: sessioni ≤ 45 min (scelta di protocollo) | 0 |
| G11 Docstring superata | `MexcCausalDriver.paper_blockers` (`market_data/market_files/mexc_causal_driver.py:75-77`) elenca blocchi chiusi da D1.3/D1.4 | Solo da segnalare; nessuna modifica comportamentale | — |

## Lavoro minimo per FWD-01A

G1, G2, G3, G4 (decisione), G5 e G8, più G6 e G7 per una riproduzione e un report auditabili. Totale **circa 8–12 giornate**. G2 è il
termine dominante e il rischio maggiore, perché modifica contratti frozen della recovery.

## Percorso alternativo pronto

La **cattura pubblica prospettica più il replay causale offline** non richiede nessuno di G1–G8:
- `research/ER05_E2A_TEMPORAL_ACQUISITION/capture.py --live` è qualificato, multi-mercato e agnostico rispetto al simbolo;
- la pipeline E3B-4, EXE-01, RCA-01 e SIM-02 rilegge i bundle E2A in modo deterministico;
- serve solo G9 (facoltativo) per l'evidenza `X0`.

Risponde alla domanda economica principale, cioè se le perdite si ripetono fuori da E2A. Non misura i tempi del nostro software in
ciclo chiuso live. È la base della raccomandazione nel [README](README.md).
