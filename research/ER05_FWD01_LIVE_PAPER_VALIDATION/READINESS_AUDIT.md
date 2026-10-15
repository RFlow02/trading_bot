# ER05-FWD-01 — Audit di prontezza dell'infrastruttura live

Audit in sola lettura al commit `944138c`. Fonti:
- il codice;
- i test mirati, eseguiti offline: 129 test e 66 subtest verdi su `test_supervised_trial`, `test_consent_registry`,
  `test_trial_lifecycle`, `test_trial_qualification`, `test_mexc_causal_driver`;
- i report D1.x e le evidenze archiviate in `stark_evidence` (trial già eseguiti, benchmark);
- due calcoli offline nuovi: [results/TIMING_FORECAST.json](results/TIMING_FORECAST.json) e
  [results/X0_REST_CHECK.json](results/X0_REST_CHECK.json).

Nessuna connessione live e nessuna sessione avviata.

Legenda: **READY** riusabile invariato · **NEEDS_WORK** riusabile con una modifica circoscritta · **BLOCKED** impedisce una
sessione FWD-01 come specificata · **NOT_EVALUABLE** non verificabile senza nuova evidenza.

## 1. Cosa esiste già (ed è più maturo di quanto sembri)

Il runner [run_mexc_supervised_paper.py](../run_mexc_supervised_paper.py) compone, in un solo processo:

- runtime attestato;
- clock pubblico qualificato una sola volta (Q0, mai rinnovato mentre è ACTIVE);
- metadata, bootstrap del feed, readiness di mercato e un preflight nativo;
- owner durevole (`RecoveryCoordinator` con journal SQLite WAL), il ciclo `run_paper_closed_loop_step` (Quote → Risk → OMS con
  guardia d'inventario proiettato → PaperExchange → Accounting), la catena di evidenze, la chiusura.

È stato **usato dal vivo**:

| Trial | Esito |
|---|---|
| `first_supervised_paper_broute65` | preflight non soddisfatto, chiusura CLEAN |
| `trial2` | fault del feed `UNACCOUNTED_NATIVE_DELTA`, fail-stop corretto |
| `trial3`, `trial4`, `trial5` | armati, completati (`DRAINED`), chiusura CLEAN, `QUALIFIED_EVIDENCE` |

I trial 3–5 sono durati 32 cicli da 200 ms (circa 6 s ciascuno), con la policy ridotta della qualificazione finale: un livello,
BID 20 USDT, ASK 0. Nessun fill.

## 2. Matrice di prontezza

### Dati di mercato

| Requisito | Stato | Evidenza nel codice | Note |
|---|---|---|---|
| WebSocket pubblico MEXC, decodifica protobuf nativa | READY | `market_data/market_files/mexc_causal_driver.py:67`, `mexc_d1_decoder.py:25-27` | Canali `aggre.deals`, `aggre.depth` e `aggre.bookTicker` a 100 ms |
| Conservazione dei frame grezzi | READY | `integration/integration_files/shadow_consumer.py:69-99` | Ogni frame in `frames.ndjson` con byte originali, ricevuta, clock e sequenza verificata |
| Integrità e freschezza del book | READY | `mexc_causal_driver.py:133-144, 181-205, 418-419`; `run_mexc_supervised_paper.py:211-214` | Fail-stop su book INVALID, reseed vietato |
| Identità dei trade, duplicati e conflitti | READY fino a 10 000 trade | `mexc_causal_driver.py:249-266` | `TRADE_ID_CONFLICT` è fatale; oltre `max_trade_ids` (al massimo 10 000 dal piano, `run_mexc_supervised_paper.py:79`) arriva un fail-stop. ETH ≈ 1,9 trade/s: circa 85 min, molto meno nei momenti attivi (E2A: 18 300 in 2 h) |
| Ordinamento e timestamp | READY | `mexc_causal_driver.py:275-283` | Metriche per regressioni di pubblicazione e tempi fuori ordine; anomalie del clock locale fatali |
| Riconnessione | READY come fail-stop | `mexc_causal_driver.py:418-419` | Nessun recupero silenzioso: la sessione finisce |
| Confronto con REST pubblico | NEEDS_WORK | `research/public_rest.py:19-21, 40-53, 85-117` | Allowlist con `trades` e `aggTrades` (solo ETHUSDT), al massimo 64 richieste; il runner non fa HTTP durante ACTIVE. Il campionamento dei trade durante la sessione richiede un processo separato |
| Completezza del feed | NOT_EVALUABLE | `completeness_ref` del piano (`D14B7_CONDITIONAL_P1000_PUBLIC_BEST_EFFORT`) | Dichiarata best effort |

### Pipeline decisionale e policy congelata

| Requisito | Stato | Evidenza | Note |
|---|---|---|---|
| Market State → Quote → Risk → OMS → Paper → Accounting in tempo reale | READY per trial brevi | `recovery/recovery_files/fresh_session.py:704`; trial 3–5 | Guardia d'inventario proiettato sempre attiva (`integration/integration_files/paper_decision_cycle.py:81-104`) |
| Policy E3B-4: quote, inventario, capitale, fee | READY via piano | `run_mexc_supervised_paper.py:102-123` | Il piano D1.4B-7 contiene però un'altra policy (vedi `GAP_ANALYSIS.md` G3) |
| Risk E3B-4 (configurazione B3) | NEEDS_WORK | `research/run_mexc_recovery_shadow.py:46-62`; `run_mexc_supervised_paper.py:87-90` | Va serializzata nel piano. I timeout pending sono vincolati al timing del trial: 3000 ms in E3B-4 contro 3120–4120 ms di deadline previste (G4) |
| Arrivo maker-only (`MAKER_ONLY_REJECT_CROSSED`) | **BLOCKED** | `fresh_session.py:329-330` crea Paper senza `place_arrival_policy`; il default è `HISTORICAL_REST` (`paper_execution/paper_files/oms_paper_adapter.py:48-58`) | Senza modifica dell'owner, la policy live non è quella di E3B-4 (G1) |
| Volatilità e sizing adattivi | READY (spenti) | `recovery_coordinator.py:71-72`: default `None`, il runner non li passa | Come in E3B-4 |
| Sessioni lunghe (oltre circa 25–50 cicli con churn) | **BLOCKED** | `docs/D1_4B_3_CAUSAL_INTEGRATION_PERFORMANCE.md:82, 88, 258`; `docs/D1_4B_1_2_CONTINUITY_QUALIFICATION.md:180` | Riconciliazione e checkpoint rigiocano l'intera storia a ogni ciclo. A 100 checkpoint con churn, D→route p50 è 25,5 ms e D→completamento 84,9 ms dopo l'ottimizzazione; prima erano 76 e 197 ms. La crescita è lineare e il fix (replay incrementale) è stato esplicitamente rinviato (G2) |
| Previsione del timing oltre 100 cicli | **BLOCKED** | `recovery/recovery_files/supervised_trial.py:266-273`; `integration/integration_files/timing_envelope.py:13` | Con più di 100 cicli d'apertura `rows[opening_cycles-1]` va fuori indice (G5) |
| Arresto su feed guasto o stale | READY | `run_mexc_supervised_paper.py:209-214, 275-278`; Health e Risk `stale_*` | Un ciclo con feature mancanti viene saltato e contato |

### Timing misurabile dal vivo

| Grandezza | Stato | Dominio |
|---|---|---|
| Ricezione dei frame (wall e monotonic, before/after) | Osservabile | L, W |
| Decodifica, applicazione al book, disponibilità (`decoded_at`, `applied_at`, `available_at`) | Osservabile | L |
| Ricezione → consumo, blocco del loop, ritardo della schedulazione | Osservabile; già nel `summary.json` | L |
| Calcolo della decisione (Quote+Risk+OMS), commit del journal | Osservabile con il benchmark nativo; nel trial va estratto dalle righe di ciclo | L |
| Età della pubblicazione (sendTime − ricezione wall) | Osservabile come differenza **mista** E/W, non separabile in ritardo e offset (E3B-2): trial 3–5 tra −270 e −338 ms | E−W |
| Arrivo simulato alla venue Paper, ACK, cancel, visibilità del feedback | **Dichiarati o derivati** dal CycleClock: latenza base più compensazione dell'intervallo Q0 | Scenario |
| Latenza reale degli ordini MEXC | **Non osservabile** senza ordini reali | — |

### Sicurezza

| Requisito | Stato | Evidenza |
|---|---|---|
| Endpoint privati irraggiungibili | READY | Nessun client privato nel percorso (docstring e composizione, `run_mexc_supervised_paper.py:19-20`); `require_public_only` rifiuta credenziali (`supervised_trial.py:111-116`); allowlist REST solo GET pubblici (`public_rest.py:40-53`) |
| Credenziali richieste | No | Il client CCXT è costruito senza chiavi (`run_mexc_supervised_paper.py:171`) |
| Percorso di esecuzione reale | Assente | PaperExchange è l'unica venue (`supervised_trial.py:1-13`) |
| Consenso | READY | Riguarda solo l'esecuzione simulata: testo fisso `PAPER_SIMULATED_ONLY`, legato all'hash del piano e del runtime, monouso con ricevuta durevole fuori dal repository (`supervised_trial.py:34-35, 93-108`; `run_mexc_supervised_paper.py:126-141`) |
| Solo ETH/USDT | Sì, cablato | `run_mexc_supervised_paper.py:71`, `mexc_causal_driver.py:421-431`, `market_event_adapter.py:23`, `public_rest.py:47`. Va bene per FWD-01A; non è un'architettura agnostica rispetto al mercato |

### Evidenza e ricostruzione offline

| Requisito | Stato | Evidenza |
|---|---|---|
| Catena d'evidenza verificata | READY | `trial_evidence.ndjson` più journal, `verify_trial_evidence` (`run_mexc_supervised_paper.py:335-338`) |
| Ricostruzione dello stato degli owner dal journal | READY | `recovery/recovery_files/history_inspection.py`, `state_bridge.py`, `paper_reconciliation.py` |
| Replay offline dei frame live con la pipeline E3B | NEEDS_WORK | I frame live sono righe `CausalFrame` (`shadow_consumer.py:85`); `NativeSource` legge solo bundle E2A (`research/ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION/source.py:30-60`). Serve un convertitore research-only (G6) |
| Report economico del trial (markout, A/B/C/D) | NEEDS_WORK | Gli analizzatori E3B-4 ed EXE-01 leggono tracce E3B, non journal live (G7) |

### Capacità (ETH misurato in D1.4B-4: 20,4 frame/s, 3,1 KB per frame, 1,9 trade/s)

| Durata | Frame | Spazio frame | Trade | Esito con i limiti del piano |
|---|---:|---:|---:|---|
| 30 min | ~37 000 | ~113 MB | ~3 500 | Entro `max_frames` 200 000, `max_bytes` 256 MiB e `max_trade_ids` 10 000 |
| 2 h | ~147 000 | ~450 MB | 14 000–18 000 | Supera `max_bytes` e `max_trade_ids`: fail-stop |

## 3. Due risultati nuovi di questo audit

1. **Geometria temporale delle sessioni lunghe**
   ([offline_forecast.py](offline_forecast.py), [risultati](results/TIMING_FORECAST.json)). Con le latenze E3B-4 (uscita 150 ms,
   cancel 200 ms), cadenza 1 s, P = 1000 ms e la forma della Q0 archiviata (deriva dichiarata 100 ppm):
   - la compensazione del CycleClock vale 2,44–2,46 s all'apertura e 3,16–3,18 s dopo un'ora, perché l'intervallo del clock si
     allarga da 376 a 1096 ms;
   - le deadline candidate pending-new e cancel-pending valgono **3120 ms** all'apertura e **4120 ms** dopo 30–45 minuti, oltre i
     3000 ms del Risk E3B-4: il preflight rifiuterebbe;
   - gli ordini simulati raggiungerebbero la venue Paper circa 2,5–3,2 s dopo la decisione, contro 150 ms in E3B-4. È uno scenario
     temporale diverso e molto più lento.

   È una previsione, non un'evidenza live.
2. **Seconda sorgente di trade (`X0`)** ([rest_x0_check.py](rest_x0_check.py), [risultati](results/X0_REST_CHECK.json)). Nella
   prova D1.4B-4, una richiesta REST `trades` copre 133 s.
   - I trade REST hanno `id = null`, ma espongono `isBuyerMaker`, `tradeType`, `isBestMatch` e `isRpi`.
   - **138 deal `X0` su 138** (e l'unico standard) trovano corrispondenza esatta 1:1 su tempo, prezzo e quantità, con **lo stesso
     lato**, `isBestMatch = true` e `isRpi = false`.
   - Gli `X0` non sono aggregazioni né ordini RPI: per MEXC sono trade best-match ordinari. Il REST però non fornisce un lato
     indipendente.
   - In quel campione il 99% dei deal ETH era `X0`.

## 4. Sintesi

- **Sicurezza:** READY. Il percorso è solo pubblico e simulato per costruzione.
- **Operatività:** READY per trial di decine di cicli.
- **Una sessione FWD-01A da 30 minuti con la policy E3B-4:** BLOCKED. Le cause, in ordine di gravità:
  1. costo per ciclo lineare nella storia;
  2. arrivo maker-only non configurabile nell'owner;
  3. previsione limitata a 100 cicli;
  4. geometria temporale incompatibile con i timeout E3B-4.

Il dettaglio delle correzioni è in [GAP_ANALYSIS.md](GAP_ANALYSIS.md).
