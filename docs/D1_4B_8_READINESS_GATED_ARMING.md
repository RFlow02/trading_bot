# STARK — D1.4B-8: Readiness-gated arming (architettura C)

Baseline `f365cf26ab1e3387667669ad656816330b006894`. Implementa la soluzione C della campagna pre-Paper, approvata dall'utente (evidenze in `stark_evidence/prepaper_stress/REPORT.md`). Perimetro stretto:

- nessun contratto frozen modificato (sessione, CycleClock, Risk, OMS, PaperExchange, journal, adapter, tracker);
- nessuna Paper avviata, nessun consenso creato o riusato.

## Problema chiuso

La frontier Paper è fissata alla genesis. Il runner D1.4B-7 creava la sessione appena le feature erano pronte, poi convertiva il backlog a blocchi (~0,8 s) e solo dopo eseguiva preflight e primo ciclo. Il primo START partiva quindi con ≥ 1,2 s di ritardo di frontier, e l'ACK arrivava a ≥ 2.000 ms, oltre i 1.920 ms di Risk (PENDING_NEW_TIMEOUT). Questo accadeva anche con trade fresco e preflight superato al primo tentativo. Il forecast del preflight, inoltre, partiva da una frontier "fresca" e non vedeva il ritardo: 237/237 preflight "sufficient" nella campagna.

**Il CONDITIONAL GO di `f365cf2` è revocato.** Quel piano non era viabile con il runner allora in uso.

## Modifiche

| File | Modifica |
| --- | --- |
| `integration/integration_files/timing_envelope.py` | `timing_envelope` accetta `initial_frontier_ms` (frontier posseduta, ≤ cutoff a start) e `first_decision_delay_ms`; i default sono identici al comportamento precedente |
| `recovery/recovery_files/supervised_trial.py` | `ReadinessPolicy` e `MarketReadiness` (readiness senza sessione su frame originali, tracker solo diagnostico, mai più lasco del gate venue, attesa e Q0 limitati); `convert_backlog` (una conversione nativa misurata, `CONVERSION_BOUND_EXCEEDED` oltre il limite); `timing_forecast` dalla frontier **posseduta**; barriera `ARMING_BARRIER_FRONTIER_LAG` prima di qualunque START, mentre nessun ciclo è completato; righe di evidenza `CONVERSION` e `ARMING_BARRIER` |
| `research/run_mexc_supervised_paper.py` | readiness prima della genesis; genesis solo a readiness raggiunta; conversione sincrona limitata e preflight nativo nella stessa iterazione, senza yield; origine del calendario sulla D del preflight; un solo preflight; stop `NOT_READY_WITHIN_BOUND`, `Q0_INSUFFICIENT_FOR_READINESS`, `FEATURES_INCOMPLETE_AT_ARMING` |
| `docs/D1_4B_7_TRIAL_PLAN_CANDIDATE.json` | nuova sezione `readiness` = {`max_last_trade_age_ms` 1.700, `max_wait_ms` 30.000, `conversion_bound_ms` 300}; `preflight_attempts` 1. Tutto il resto invariato (soglia venue 2.000, deadline 1.920, P, Broute 65, Bfeedback 120) |

Il nuovo SHA-256 canonico del piano è `254eb6ebed6ba0bb7160e9e7078125e713f94851df014322abde8dd0fcd85ad2`. Il consenso del primo tentativo resta legato al vecchio piano e verrebbe rifiutato.

**Nessuna retrodatazione.** La frontier iniziale resta quella nativa, `lower(genesis) − P`. La classificazione pre-sessione resta quella nativa dell'adapter. Il tracker di readiness è diagnostico ed è alimentato dagli stessi frame con la loro availability originale; un test verifica che il suo riferimento sia identico a quello della sessione. La decisione venue a ogni D resta della sessione.

## Verifica

- **Test mirati:**
  - 13 nuovi:
    - forecast dalla frontier posseduta;
    - armamento con ritardo piccolo;
    - barriera che rifiuta uno stallo prima del primo START e passa una volta sul percorso nominale;
    - limite di conversione;
    - readiness più stretta del venue, senza creare nulla;
    - attesa e Q0 limitati;
    - availability originale;
    - equivalenza dei tracker;
    - validazione del piano;
    - envelope con frontier posseduta.
  - 1 bypass di test esistente adeguato alla nuova firma (resta un bypass dichiarato del solo forecast, per isolare la scadenza nativa).
- **Mutation test:** 11/11 rilevate. Il primo giro, 9/11, è conservato: due test sono stati rafforzati, nessuno indebolito.
- **Suite completa sul runtime dedicato:** 3.386 test; gli unici fallimenti sono i 6 ERROR + 2 FAIL storici di Research, con identità e traceback identici (`stark_evidence/d1_4b8/regression_final.json`).
- **Shadow pubblica execution-disabled col nuovo runner, 2 run:**
  - readiness immediata (età upper 1.128 e 945 ms);
  - **conversione reale di ~1.250 frame in 112 e 126 ms** (limite 300);
  - ritardo della frontier posseduta al preflight 167 e 182 ms, forecast sufficiente;
  - 50 osservazioni OBSERVED, closure CONSISTENT, halt CLEAN;
  - evidenza QUALIFIED con coda ancorata; journal con il solo GENESIS.
- **Coerenza con la campagna:** 840 traiettorie native, 0 violazioni di invarianti; con readiness e barriera, 100 % di armamento senza timeout Risk nei regimi empirici (percentuali empiriche, non garanzie).

## Limiti residui

- Uno stallo ≥ ~700 ms dopo un PLACE consuma ancora il margine Risk di 320 ms (veto PENDING_NEW_TIMEOUT). È un limite dichiarato; le deadline non vengono alzate.
- Nei regimi quieti la finestra di apertura ha in media ~17 cicli utili su 23 (gate venue per ciclo, con cancel e replace).
- Restano condizionali: P = 1.000 ms, completezza dei trade WS, power-loss.

Il blocco del loop durante l'armamento (conversione più preflight, ~150 ms) supera una volta il loop guard di 150 ms. È solo diagnostico: le deadline native restano autoritative.

Qualunque Paper richiede una nuova autorizzazione esplicita e un nuovo consenso sul piano `254eb6eb…`.
