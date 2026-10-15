# ER05-FWD-01 — Cancelli di sicurezza

Le soglie vengono dai contratti esistenti (piano D1.4B-7, `validate_paper_plan`, Health, Risk, configurazione E2A) o dalle misure di
questo audit. Dove una soglia non è ancora qualificata è indicato **BLOCCO**.

## 1. Garanzie strutturali (entrambi i binari)

| Garanzia | Dove è imposta |
|---|---|
| Nessuna credenziale privata | `require_public_only` (`recovery/recovery_files/supervised_trial.py:111-116`); `PublicRESTRecorder._check` (`research/public_rest.py:41-42`); configurazione CCXT senza chiavi |
| Nessun endpoint d'ordine | Nessun client privato nel percorso; allowlist REST solo GET pubblici `time`, `exchangeInfo`, `depth`, `trades`, `aggTrades` |
| Nessun capitale reale | PaperExchange è l'unica venue (binario L); il binario P non ha nessuna esecuzione |
| Consenso | Monouso, legato all'hash del piano e del runtime, solo `PAPER_SIMULATED_ONLY`, ricevuta fuori dal repository (`supervised_trial.py:93-108`; `research/run_mexc_supervised_paper.py:126-141`) |
| Runtime | Attestazione prima di ogni directory o rete (`research/run_mexc_supervised_paper.py:146`) |
| Output | Fuori dal repository; directory nuova ed esclusiva (`research/run_mexc_supervised_paper.py:150-153`) |
| Niente servizio 24/7 | Ogni sessione è un comando manuale con durata dichiarata |

## 2. Avvio (binario L)

| Cancello | Soglia | Fonte |
|---|---|---|
| Piano completo e validato | `validate_paper_plan` (bound espliciti per frame, byte, REST, evidenza) | Codice |
| Metadata del mercato | `active` e tick/step uguali al piano, altrimenti `REFRESHED_VENUE_DIFFERS_FROM_PLAN` | `research/run_mexc_supervised_paper.py:194-196` |
| Clock Q0 | 20–50 campioni; margine ≥ `required_q0_ms` per tutta la sessione, nessun rinnovo | `integration/integration_files/public_clock.py:44-46`; `supervised_trial.py:83-86` |
| Bootstrap | ≤ 120 s | Piano |
| Readiness | Ultimo trade più recente di 1700 ms; book nella banda della venue; attesa ≤ 30 s | Piano D1.4B-7 |
| Preflight nativo | Un solo tentativo: Health OK, venue fresca, backlog zero, forecast sufficiente | `supervised_trial.py:228-253` |
| Forecast di sessioni lunghe | **BLOCCO** fino a G5: oggi copre solo 100 cicli | GAP G5 |
| Timeout Risk contro forecast | **BLOCCO** fino a G4 (decisione) | GAP G4 |
| Spazio su disco libero | ≥ 2 × (`max_bytes` + `evidence_max_bytes` + 64 MiB). Oggi **non controllato dal codice**: va eseguito come controllo operatore prima del lancio (proposta: aggiungerlo al runner, G-extra) | Proposta |
| Host | Quieto: nessuna suite, benchmark o backup concorrente; operatore presente | Condizioni della qualificazione finale |

## 3. Durante la sessione (binario L)

| Cancello | Soglia | Esito |
|---|---|---|
| Feed | Qualunque `failure` del driver o del frame buffer; book INVALID o FAIL_STOP | Arresto FAULT, evidenza conservata |
| Dati stale | Health `max_feed_age_ms` 1000; Risk `stale_ticker` e `stale_depth` (configurazione B3) | Veto sui nuovi ordini |
| Feature mancanti | Ciclo saltato e contato; mai una decisione su dati incompleti | Contatore |
| Clock | `check_live_clock` a ogni iterazione; anomalie wall/monotonic ≥ 5 ms | FAULT |
| Costo per ciclo | Budget di route 65 ms e feedback 120 ms; il guard del loop è solo diagnostico | **BLOCCO** per sessioni lunghe fino a G2 |
| Capacità | Frame, byte, ID di trade, eventi pendenti, evidenza: tutti bound espliciti | Fail-stop al superamento |
| Durata | `max_trial_cycles` × cadenza più drain; finestra di apertura con chiusura sticky | Arresto nativo |
| Perdita simulata | Risk `session_realized_loss` 50 USDT con HARD_STOP (B3) | Arresto |
| Operatore | Interruzione (Ctrl-C) → `finish`, halt, chiusura; evidenza conservata | Sessione segnata come interrotta |

## 4. Interruzione e guasti

- **Terminale chiuso o interruzione.** `except BaseException` in `research/run_mexc_supervised_paper.py:294-345`: halt dell'owner,
  chiusura del feed, scrittura del `summary.json`, verifica dell'evidenza. Il journal WAL è durevole per costruzione (D1.4B-6).
- **Disconnessione.** Nessun reseed (`mexc_causal_driver.py:418-419`): la sessione termina, nessun recupero silenzioso.
- **Errore di scrittura su disco.** `OSError` in `drain_frames` o `TrialEvidence` → FAULT.
- **Perdita di alimentazione.** Non qualificata (dichiarato nella qualificazione finale): la sessione sarebbe invalida.

## 5. Binario P

| Cancello | Soglia | Fonte |
|---|---|---|
| Configurazione | `capture.py --check` prima di `--live` | E2A |
| Durata | `duration_seconds` dichiarato; `max_raw_bytes` 8 GiB | `acquisition_config.json` |
| Feed | Stato `COMPLETE`, 0 recuperi, 0 eventi persi o rifiutati; altrimenti sessione invalida | `SUMMARY.json` |
| Campionatore REST (G9) | Budget di richieste e byte dichiarato; nessun retry; solo GET pubblici | Proposta G9 |

## 6. Regola di validità

Una sessione con integrità dell'evidenza violata è **invalida per l'economia**, anche se mostra profitto:
- catena non `QUALIFIED_EVIDENCE`;
- hash diversi;
- cattura non COMPLETE;
- mismatch di riproduzione non classificato.

Viene riportata solo come evidenza operativa.
