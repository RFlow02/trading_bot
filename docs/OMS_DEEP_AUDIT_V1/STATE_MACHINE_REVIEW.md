# Lifecycle reale e invarianti

La baseline definisce esattamente sei `OrderStatus`: PENDING_NEW, OPEN, PARTIAL, FILLED, CANCELLED, REJECTED. `PREPARED`, `PLACE`, `ACK`, `UNKNOWN` e `TIMEOUT` non sono stati dell'ordine. PLACE/CANCEL sono comandi; ACK è una risposta; cancel_pending è un flag su OPEN/PARTIAL. Fonte: [oms/oms_files/order_models.py:12–44](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/oms/oms_files/order_models.py#L12-L44).

```mermaid
stateDiagram-v2
  [*] --> PENDING_NEW: prepare PLACE + store.add
  PENDING_NEW --> OPEN: ORDER_ACCEPTED
  PENDING_NEW --> REJECTED: ORDER_REJECTED
  PENDING_NEW --> PARTIAL: FILL_RECEIVED inferisce acceptance
  PENDING_NEW --> FILLED: fill completo prima ACK
  OPEN --> PARTIAL: fill parziale
  OPEN --> FILLED: fill completo
  PARTIAL --> PARTIAL: fill parziale
  PARTIAL --> FILLED: fill completo
  OPEN --> OPEN: cancel request / cancel_pending=true
  PARTIAL --> PARTIAL: cancel request / cancel_pending=true
  OPEN --> CANCELLED: conferma cancel pending
  PARTIAL --> CANCELLED: conferma cancel pending
  CANCELLED --> CANCELLED: fill tardivo parziale autentico
  CANCELLED --> FILLED: fill tardivo completa quantità
  FILLED --> FILLED: ACK stesso oid / esito cancel tardivo
```

Il diagramma non include ogni guardia e no-op; tabella e sorgente prevalgono per i dettagli.

| Evento / stato corrente | Esito reale | Vincolo |
| --- | --- | --- |
| PLACE preparato | Store PENDING_NEW, ID consumato | Nessun invio implicito; errore successivo può lasciare preparazione parziale |
| Acceptance su pending | OPEN con oid immutabile | ID valido e clock locale non regressivo |
| ACK tardivo dopo fill, stesso oid | No-op | Non inventa una nuova acceptance; early no-op non aggiorna il clock |
| ACK con oid differente o ordine ignoto | Rifiuto | Nessuna adoption automatica |
| Fill prima ACK | Acceptance inferita + PARTIAL/FILLED | Fill prova accettazione, non finalità globale del conto |
| Fill duplicate compatibile | No-op e applied_fill=None | Verifica oid prima di dedup; coerenza completa payload nel registry integrato |
| Fill nuovo oltre quantità originale | Rifiuto | Decimal esatto, nessun clamp economico |
| Cancel request | Mantiene status, pone flag | Solo OPEN/PARTIAL; prepare usa snapshot più recente dello store |
| Fill durante cancel pending | Aggiorna residuo; flag resta se parziale | Il cancel non protegge dai fill in transito |
| Cancel confirmed | CANCELLED, flag false | Richiede flag su OPEN/PARTIAL; terminali già cancellati/filled sono no-op dopo controllo tempo |
| Cancel rejected | Mantiene ordine, flag false | Può essere ripetuto; senza attempt ID può interferire con retry successivo O03 |
| Fill dopo CANCELLED | Aggiorna cumulativo, non riapre | Diventa FILLED soltanto se residuo zero |
| Reject PLACE duplicato | Eccezione O02 | Non idempotente nel raw handler |
| Nessuna risposta / timeout | Nessuna transizione automatica | Pending conserva riserva; nessuna inferenza “ordine assente” |
| Snapshot esterno / attività manuale | Nessun import live implementato | Non trattare uno snapshot parziale come prova di assenza |

Fonti: [oms/oms_files/order_state_machine.py:35–97](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/oms/oms_files/order_state_machine.py#L35-L97), [oms/oms_files/order_state_machine.py:100–203](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/oms/oms_files/order_state_machine.py#L100-L203), [oms/oms_files/order_state_machine.py:206–299](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/oms/oms_files/order_state_machine.py#L206-L299), [oms/oms_files/execution_response_handler.py:59–146](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/oms/oms_files/execution_response_handler.py#L59-L146).

## Invarianti verificate e condizioni

**Quantità e capitale.** `0 <= filled <= original`, residuo esatto o rifiuto se non rappresentabile; i termini originali non cambiano nello store. PENDING_NEW/OPEN/PARTIAL, anche cancel_pending, riservano residuo. BID riserva `remaining*limit*(1+maker_fee)` in quote; ASK `remaining` in base. Dopo fill il residuo e Accounting devono essere aggiornati nello stesso owner seriale prima di una nuova fotografia di capitale. CANCELLED non riserva più: in live servirà anche dimostrare la completezza dei fill causali prima di riutilizzare tutto il saldo.

Il test con fill dopo cancel prova aggiornamento dell'ordine; il fake non applica un ledger bancario né simula nuovi acquisti fra cancel e fill tardivo. Non dimostra perciò sicurezza del capitale rispetto a report remoti incompleti. Il percorso Paper attuale ha causalità e applicazione seriale controllate; il live richiede watermark/fill reconciliation (O01/O05).

**Identità.** Store impedisce client ID duplicati, exchange ID riusati e mutazione dei termini. Non offre una transazione multi-owner né CAS. Le API richiedono ultimo snapshot e singolo caller. Chiavi dei fill devono includere domini di rete, conto e strumento nel nuovo adapter; un semplice tid non va promosso a identificatore globale senza il contesto documentato.

**Tempo.** `created_at_ms` e `updated_at_ms` sono clock locale di processing, monotoni per ordine; `last_exchange_event_ms` è massimo exchange time osservato. I due domini non vengono confrontati. Tempo uguale è lecito: introdurre `>` ovunque romperebbe fill/cancel nello stesso millisecondo. Idempotent ACK/fill early-return non prova che il relativo timestamp sia un nuovo watermark. I clock epoch e guard di sessione fanno parte del wrapper; l'OMS puro non sincronizza l'orologio del signer.

**Convergenza.** Desired stabile e feedback completo portano a KEEP. REPLACE è cancel-first e attende conferma; usa il desired più recente al prossimo ciclo. Partial fill già coperto può restare KEEP anche se sotto target: `remaining <= desired <= original` sullo stesso prezzo evita replenishment e churn deliberatamente. Non è un “ordine mancante” dimostrato. Pending senza feedback non converge da solo e non deve essere sbloccato assumendo assenza.

**Veto.** Risk blocca nuovi PLACE e può richiedere cancel-resting/cancel-all; non rende cancellabile un PENDING_NEW senza oid. L'OMS standalone accetta budget/gate opzionali per legacy; la via Risk integrata richiede budget tipizzato. Non qualificare una chiamata diretta legacy come equivalente alla via supervisionata.

## Stato di invio futuro separato

Per il live è candidato un envelope persistente `intent → committed → dispatch attempt → outcome known/uncertain → reconciled`. Sono etichette proposte, **non implementate**. Uno stato remoto incerto deve mantenere holds e veto appropriati; una stessa intenzione conserva cloid anche con più tentativi. Non aggiungere UNKNOWN indiscriminatamente all'enum economico rompendo i consumer legacy: prima definire semantica, owner, schema journal e migrazione.

Il Coordinator è fail-closed e HALTED terminale; inspection, restore candidate e read-only reconciliation non sono autorizzazione a riprendere. Un kill switch live deve inoltre avere un canale operativo indipendente per osservare e cancellare ordini superstiti: revocare l'agente o arrestare Python non equivale a cancellarli. Tale procedura resta da progettare e qualificare offline.
