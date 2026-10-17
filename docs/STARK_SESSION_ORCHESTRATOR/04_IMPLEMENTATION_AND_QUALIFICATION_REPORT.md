# STARK Session Orchestrator V1 — implementazione e qualificazione offline

Branch `feat/session-orchestrator`, base `master` e2b0702 + documenti di progetto 9ce490d.
Data: 17 ottobre 2026. Stato: **IMPLEMENTATO E QUALIFICATO OFFLINE; NESSUNA QUALIFICAZIONE LIVE;
NESSUNA AUTORIZZAZIONE**. Nessuna sessione MEXC, chiamata privata o ordine è stata eseguita.

Evidenze: `stark_evidence/orchestrator_20261017/`.

## 1. Cosa è implementato

| Area | Modulo | Contenuto |
|---|---|---|
| Strumento | `common/instrument.py` | `Instrument` immutabile (simbolo, market id, base, quote) letto dai metadata e verificato, mai dedotto dallo spelling; `ETH_USDT` è il default |
| Percorso causale multi-symbol | decoder, driver, adapter, shadow consumer, Health, venue preflight, `VenueContract`, readiness, lettori di evidenza, replay | lo strumento viene iniettato una volta; i verificatori lo ricavano dal GENESIS verificato (`genesis_instrument`); frame di un altro simbolo, alias o market id diversi vengono rifiutati |
| Runner | `research/run_mexc_supervised_paper.py` | schema separato `STARK_ORCHESTRATED_PAPER_PLAN_V1` (strumento, dominio Recovery persistente, Accounting iniziale verificato, stop cooperativo tramite il drain posseduto); lo schema legacy resta solo ETH; un consenso per un non-ETH viene rifiutato prima di qualsiasi effetto |
| Recovery | `fresh_session.inspect_successor` | facade read-only della verifica nativa dei predecessori (nessuna scrittura, nessuna autorizzazione) |
| Contratti | `orchestration/contracts.py` | JSON stretto (chiavi duplicate e NaN rifiutati), ref `{path, sha256}`, scritture create-exclusive con fsync, manifest dei sorgenti |
| Registro | `orchestration/instrument_registry.py`, `config/instrument_qualifications_v1.json` | deny-by-default; capability per modalità legate al manifest dei sorgenti; scadenza e revoca; trial di qualificazione one-shot con prerequisiti |
| Attività | `orchestration/activity.py` | gate di attività con i limiti congelati del piano: lastTrade venue 2000 ms, book min(Health 1000, stale depth/ticker 1000) ms; solo frazione minima e campioni minimi sono policy esplicite |
| Economia | `orchestration/economic.py` | valutatore sostituibile per nome e versione; baseline congelata `FROZEN_BASELINE_NO_EDGE_CLAIM`, che non dichiara mai un edge |
| Decisione | `orchestration/decision.py` | funzione pura; sei gruppi di gate (ranking, data_quality, technical, activity, economic, operational); ordine del selector; UNKNOWN non passa mai; NO_SESSION motivata per ogni candidato |
| Dominio | `orchestration/domain.py` | `DOMAIN.json`, lease di controllo, log del lifecycle concatenato per hash e streammato, archi legali, start intent at-most-once, integrità degli artefatti |
| Portafoglio | `orchestration/portfolio.py` | ispezione read-only in ordine di lineage; riconciliazione esatta dell'Accounting; stato EMPTY / READY / BLOCKED_*; gate di successione confermato da Recovery |
| Estensioni | `orchestration/succession_extensions.py` | `FLAT_USDT_SUCCESSION_V1` e `INVENTORY_CARRY_SUCCESSION_V1` preparate, **non approvate**: ogni uso viene rifiutato |
| Pianificazione e lancio | `planner.py`, `supervisor.py`, `fixture_child.py` | piano immutabile hashato; intent prima dello spawn; figlio finito con timeout; nessun consenso, Q0 o permesso nel piano |
| Verifica | `results.py` | verdetto tecnico indipendente: halt nativo ri-verificato con replay completo, verificatore streaming rieseguito, riconciliazione; stato economico come etichetta, mai "profittevole" |
| Campagna | `controller.py`, `research/run_session_orchestrator.py` | macchina a stati seriale e finita; boot che mette in quarantena o blocca; attesa del consenso per il Paper; preflight esterno; CLI `init` / `run` / `status` |
| Demo offline | `orchestration/offline_demo.py` | workflow completo da CLI, senza rete |

## 2. Qualificazione offline

| Prova | Esito |
|---|---|
| Suite completa dopo l'iniezione dello strumento (prima dell'orchestratore) | 4038 test, `IDENTICAL_HISTORICAL_PROBLEMS` rispetto a master (stessi 8 problemi storici "environment differs from frozen pin"), nessun ID nuovo o mancante |
| Differenziale dei journal ETH legacy, master e2b0702 contro branch, identità di sessione fissata, 240 cicli | flat, churn e fills senza segmenti: digest **identici**. Con segmenti i digest variano anche tra due run di master (474e… contro b905…): i sigilli includono l'hash di un'evidenza che contiene tempi. Non è una differenza di codice |
| Test dell'orchestratore (`orchestration/orchestration_tests`) | vedi §2.1 e la suite finale |
| Demo offline, 120 cicli per sessione | A: ETH → VERIFIED_CLEAN, ETH → VERIFIED_CLEAN, NO_SESSION; B: fills → VERIFIED_NOT_CLEAN → BLOCKED_INVENTORY (9,0 ETH a costo medio 99,878, riconciliato); riavvio di B fermato al boot senza lanci |
| Strumento sintetico AAA/USDT | sessione completa nel percorso generalizzato: DRAINED, CLEAN, QUALIFIED_EVIDENCE, FINAL_REPLAY_VERIFIED; poi successione cross-symbol rifiutata |
| Overhead dell'orchestratore | circa 1,2–1,7 s per lancio (verifica indipendente e replay del portafoglio), sempre fuori dalla sessione; boot di un dominio bloccato 0,25 s |
| Mutazioni | vedi §2.2 |
| Suite completa finale | vedi §2.3 |

### 2.1 Scenari coperti dai test

Workflow completo (rank 1 rifiutato → rank 2 → sessione → CLEAN → nuova decisione → successione stretta → NO_SESSION); inventario residuo che blocca per sempre il dominio; strumento non-ETH end-to-end e cross-symbol rifiutato; NO_SESSION senza processi figli (inattivo, non qualificato, selezione PARTIAL); modalità Research senza lanci; Paper che attende il consenso senza mai crearlo; consenso ETH-only per i non-ETH; piano alterato durante l'attesa mai lanciato e dominio poi in quarantena; lancio interrotto in quarantena e mai ripreso; doppio controllo del dominio rifiutato; figlio bloccato terminato; figlio fallito prima del GENESIS; Recovery che rifiuta ogni variazione dei saldi del predecessore (quote, P&L, fee, base, simbolo, schema fee); log del lifecycle troncato, editato, riordinato o falsificato rifiutato; intent at-most-once; registro (scadenza, revoca, compatibilità del codice, trial one-shot); gate di attività; decisione deterministica.

### 2.2 Mutazioni

22 mutanti negli invarianti dell'orchestratore (M01–M05, M08–M15, M20 dal progetto; O01–O08 specifici). Gli invarianti nativi (registro consensi, OMS, Risk, Clock, A4) mantengono le proprie matrici già qualificate. Esito: `MUTATIONS_RESULT`.

### 2.3 Suite completa finale

`SUITE_RESULT`

## 3. Strumenti realmente supportati

| Strumento | RESEARCH | PAPER_FIXTURE | CAUSAL_SHADOW | PUBLIC_PAPER |
|---|---|---|---|---|
| ETH/USDT | non qualificato (il wrapper orchestrato non è mai stato eseguito in pubblico) | **QUALIFICATO offline** (legato al manifest dei sorgenti) | non qualificato | non qualificato |
| qualsiasi altro | non nel registro | non nel registro | non nel registro | non nel registro |

AAA/USDT e BBB/USDT sono strumenti **sintetici di test**: provano che il codice è generico, non che un mercato reale sia supportato.

## 4. Cosa richiede ancora qualificazione live (richiede la tua autorizzazione)

1. Ricerca orchestrata pubblica (RESEARCH): una campagna di sola osservazione con un trial di qualificazione.
2. ETH CAUSAL_SHADOW orchestrata: trial one-shot (execution-disabled, dominio persistente, piano orchestrato).
3. ETH PUBLIC_PAPER: dopo la shadow, una sessione supervisionata con consenso one-shot per il piano esatto.
4. Ogni secondo strumento reale: metadata reali, frame pubblici reali, shadow, poi paper. Il primo candidato deve passare il gate di attività: sulle catture disponibili solo ETH lo supera.

## 5. Decisioni richieste (fail-closed finché non vengono prese)

1. **Inventario residuo** (decisione centrale): oggi una sessione con acquisti netti termina in HALT_NOT_CLEAN e il dominio resta in BLOCKED_INVENTORY. Opzioni, da approvare:
   - (a) riduzione nativa dell'inventario nella finestra di drain, posseduta da Risk e Quote (cambio di comportamento della strategia);
   - (b) `INVENTORY_CARRY_SUCCESSION_V1`: successione sulla stessa coppia con base e costo medio portati avanti (nuove versioni di Recovery, Accounting e Risk);
   - (c) chiusura del dominio da parte dell'operatore con witness di equity e apertura di un dominio nuovo dichiarato.
2. **Rotazione tra coppie**: approvare `FLAT_USDT_SUCCESSION_V1` (GENESIS con witness, lineage v2, certificato v5).
3. **Consenso multi-symbol**: oggi lo statement nomina ETH/USDT, quindi il Paper è possibile solo su ETH. Serve un nuovo contratto di consenso, legato allo strumento.
4. **Soglia di attività**: `min_quotable_fraction` è una policy operativa. Il valore di riferimento è circa 0,8, derivato da ETH (82–88% di tempo quotabile sulle catture); ogni campagna la dichiara esplicitamente.
5. **Finalità economica**: `CONTROLLED_RESEARCH_ONLY` (ammette raccolta di evidenza ECONOMIC_UNVALIDATED) oppure `REQUIRE_VALIDATED_EDGE` (oggi dà sempre NO_SESSION). La strategia economica più raffinata entrerà come nuovo valutatore, senza toccare ranking e gate.

## 6. Limiti dichiarati

- Lo stop cooperativo esiste nel runner live (multi-epoch, drain posseduto); il fixture offline non ha un canale di stop.
- La lease è locale a Windows e cooperativa: nessuna esclusione cross-host; i runner legacy lanciati a mano in altre root restano fuori controllo.
- La perdita di alimentazione non è qualificata (nessun fsync di directory su Windows).
- Le metriche di attività in Research sono un proxy dichiarato (età sul clock di ricezione dell'observer, campioni saltati contati come non quotabili); i gate nativi della sessione restano autorevoli.
- La riconciliazione non valuta il mark dell'inventario residuo (`NOT_EVALUATED`).
- Il budget di perdita di campagna (`max_campaign_loss_quote`) del progetto non è implementato: con il blocco sull'inventario e la successione stretta non c'è perdita cumulativa oltre i limiti nativi di sessione, ma la decisione 1 lo renderà necessario.
