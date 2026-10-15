# ER05-FWD-01 — Criteri di accettazione

Ci sono tre giudizi, separati e valutati in quest'ordine:
1. **operativo**: il software ha funzionato come dichiarato?
2. **validità**: la sessione può entrare nell'analisi economica?
3. **economico**: dopo N sessioni valide, la strategia mostra perdite persistenti, evidenza condizionata o niente?

Un P&L Paper positivo non è mai una profittabilità economica validata, e un fill Paper non è mai un'esecuzione reale.

## 1. Successo operativo di FWD-01A (binario L), indipendente dal P&L

FWD-01A riesce solo se **tutte** le condizioni seguenti sono vere.

| # | Criterio | Verifica |
|---|---|---|
| O1 | Nessuna credenziale, nessun endpoint privato, nessun ordine reale | Composizione del processo; `public_rest.ndjson` con soli GET in allowlist; assenza di client privati |
| O2 | Consenso monouso consumato per quel piano e quel runtime | Ricevuta nel registro fuori dal repository |
| O3 | Sessione arrivata alla fine della finestra dichiarata (1800 s) con arresto nativo `DRAINED`, oppure fermata da un cancello di sicurezza che ha funzionato come previsto | `summary.json`, `stop_reason` |
| O4 | Chiusura `CLEAN`, clock di chiusura `CONSISTENT_OBSERVATION` | `summary.json` |
| O5 | Catena d'evidenza `QUALIFIED_EVIDENCE`, verificata da `verify_trial_evidence` con journal e frame | `recovery/recovery_files/trial_evidence.py:98` |
| O6 | Costo per ciclo stabile: blocco del loop p99 ≤ 250 ms per tutta la sessione; pendenza del D→completamento tra primo e ultimo decile non superiore al 20% | Righe di ciclo |
| O7 | Cadenza: ≥ 95% degli slot eseguiti; nessuno slot saltato per lateness oltre il guard | Righe di ciclo |
| O8 | Nessun fail-stop del feed, nessun `TRADE_ID_CONFLICT`, 0 riconnessioni | Diagnostica del driver |
| O9 | Risk e OMS: nessuna violazione delle invarianti (guardia d'inventario, unicità del prezzo, ordini attivi entro limite) | Journal e audit |
| O10 | Riproduzione L1 e L2 riuscite (`REPRODUCE_PLAN.md`); L3 con mismatch tutti classificati | Report di riproduzione |
| O11 | Report generato con tutte le sezioni A–D di `METRICS_SPEC.md` e le classi dichiarate | Report |

Una sessione fermata da un cancello (O3, seconda parte) è un **successo dei cancelli**. Non è un successo di FWD-01A: va ripetuta
dopo la diagnosi, con un nuovo consenso.

## 2. Successo operativo di una sessione del binario P

| # | Criterio |
|---|---|
| P1 | `SUMMARY.json` con stato `COMPLETE`, 0 recuperi, 0 eventi persi o rifiutati |
| P2 | `capture.py --verify` e `NativeSource.verify_inputs` superati |
| P3 | Durata ≥ 80% dei 7200 s dichiarati |
| P4 | Avvio nello slot UTC preregistrato (tolleranza 15 min) |
| P5 | Replay deterministici: output byte-identici con `PYTHONHASHSEED` 0 e 12345 |
| P6 | Nessuna modifica di codice o parametri tra la freeze e l'analisi (hash dei file di pipeline in `FREEZE.json`) |

## 3. Validità per l'economia

La regola di `PROTOCOL.json` → `session_validity` si applica **prima** di calcolare qualunque metrica economica. Le sessioni invalide
si riportano solo come evidenza operativa.

## 4. Decisione economica (dopo 4 sessioni ETH valide)

Il testo vincolante è in `PROTOCOL.json` → `economic_decision`. Qui c'è la sintesi.

| Esito | Condizione |
|---|---|
| **ECONOMIC_FAILURE** | In ≥ 3 sessioni su 4, P&L totale < 0 con **entrambe** le estremità della forchetta `X0`, e mediana del markout a 5 s < 0 con entrambe |
| **CONDITIONAL_EVIDENCE** | In ≥ 3 sessioni su 4, (P&L − banda di bias ottimistico) > 0 con entrambe le estremità a fee maker 0, mediana del markout a 5 s ≥ 0 con entrambe, nessuna sessione con più del 50% del P&L sommato |
| **INCONCLUSIVE** | Tutti gli altri casi: altre 4 sessioni negli slot successivi, poi stesse regole su 8. Se resta INCONCLUSIVE si conta come **NO_DEMONSTRATED_EDGE** |

CONDITIONAL_EVIDENCE **non** autorizza il trading reale. Autorizza al massimo a progettare una validazione con esecuzione reale
controllata: un task separato, con analisi dei rischi propria e una decisione esplicita dell'utente.

## 5. Condizioni di stop

| Livello | Condizione | Azione |
|---|---|---|
| Sessione | Qualunque cancello di `SAFETY_GATES.md` | Arresto immediato, evidenza conservata, sessione invalida |
| Sessione | Fault ripetuto con la stessa causa in 2 sessioni consecutive | Sospendere la campagna e diagnosticare; nessun nuovo tentativo automatico |
| Campagna | ECONOMIC_FAILURE o NO_DEMONSTRATED_EDGE | Fermare lo sviluppo della strategia invariata. Nessuna ottimizzazione dei parametri |
| Campagna | Una modifica del codice di pipeline tra le sessioni | Le sessioni precedenti restano valide solo se la modifica è dimostrata a output identico; altrimenti la campagna riparte con una nuova freeze |
| Campagna | Tentazione di scegliere sessioni, slot o forchetta in base all'esito | Vietato. Ogni deviazione si registra come violazione del protocollo |
