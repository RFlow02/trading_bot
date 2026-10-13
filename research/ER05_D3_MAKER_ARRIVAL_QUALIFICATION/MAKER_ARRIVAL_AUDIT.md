# ER05-D3 Fase B1 — Audit della semantica di arrivo

Audit del codice alla baseline di Fase A, prima di modificare il PaperExchange. Le righe citate sono quelle di
`389e8fc`.

## 1. Come il PaperExchange determina il top al PLACE_ARRIVAL

- `_process_place_arrival` (`paper_exchange.py`, righe 276–306) calcola solo la conoscenza della coda
  (`_level_knowledge`). Usa `_fresh_top_of_book`: l'ultimo `TopOfBookUpdate` ricevuto, purché
  `now − received_at ≤ max_book_age_ms` (1000 ms nel replay).
- Un top che l'ordine incrocia, prezzo uguale incluso, rende la coda **UNKNOWN**. L'ordine resta comunque RESTING.
  Non esiste alcun controllo di rifiuto, come già rilevato da ECONOMIC_CODE_AUDIT_01 (F1) e ER05-A.
- I livelli `BookLevelUpdate` vengono usati solo per la coda al nostro prezzo e per contraddire un livello vuoto. Non
  servono per stabilire se l'ordine incrocia il lato opposto.

## 2. Timestamp e sequenza causale

- Il PaperExchange ha un solo asse temporale, il tempo exchange. Gli eventi di mercato sono schedulati al loro
  `exchange_timestamp_ms` (vincolo di `ScheduledEvent`).
- `EVENT_PRIORITY` ordina gli eventi dello stesso millisecondo: trade 0, book/top 1, PLACE_ARRIVAL 2, ACK 3, cancel
  4–5. Un top dello stesso ms dell'arrivo è quindi già visibile all'arrivo; un aggiornamento al ms successivo no.
- `received_at_ms` è il tempo exchange di elaborazione. Il replay ER05-C ammette eventi solo entro la frontiera
  causale della `CycleClock`, quindi l'arrivo vede solo dati già pubblicati.
- Il flag ER05-C `crossed_top` è una diagnosi esterna: ultimo top elaborato nella traccia, senza controllo di
  freschezza. Resta riportato per confronto.

## 3. LIMIT, LIMIT_MAKER e post-only nei contratti esistenti

- OMS: `DesiredOrder`, `ExecutionCommand` e `PreparedCommand` non hanno tipo d'ordine né flag post-only.
- Paper: `submit_place(client_order_id, symbol, side, price, quantity, latenze)`, anche qui senza tipo.
- Pair Selector e discovery richiedono `LIMIT_MAKER` tra gli `orderTypes` dei metadati MEXC (`exchangeInfo`). È una
  capacità dichiarata, mai verificata con ordini reali (ER02C, ECONOMIC_CODE_AUDIT_01).
- ER05-A: CCXT 4.5.78 mappa `postOnly` su `LIMIT_MAKER`, ma il routing del repository è solo Paper.
- Conclusione: il repository non definisce un contratto venue verificato per il reject post-only. La forma reale del
  rifiuto MEXC (errore sincrono senza `orderId`, oppure ordine accettato e poi cancellato) non è documentata qui e
  non viene inventata.

## 4. ACK, reject, fill, cancellazione, riserve e stato OMS

- **ACK.** `ORDER_ACCEPTED` è emesso al tempo ACK (`place_ack_ms` ≥ `place_arrival_ms`). L'OMS passa
  PENDING_NEW → OPEN.
- **Reject.** `ExecutionResponseType.ORDER_REJECTED` esiste. `apply_execution_response` chiama `reject_order`, che
  accetta solo un ordine PENDING_NEW e lo porta a REJECTED, terminale. `exchange_order_id` non è richiesto. L'audit
  supporta `ORDER_REJECTED` e lo attribuisce al PLACE (`resolve_response_decision_id`). Prima di ER05-D3 il
  PaperExchange non emetteva mai questo evento e non aveva uno stato REJECTED.
- **Accounting.** `apply_execution_result` è no-op senza `applied_fill`: un reject non cambia saldi, costo medio, P&L
  o fee.
- **Riserve.** `calculate_available_balance` riserva solo gli ordini attivi (PENDING_NEW, OPEN, PARTIAL). Un ordine
  REJECTED libera la riserva quando l'OMS applica il report, non prima.
- **Cancellazione.** L'action planner mette in WAIT CANCEL e REPLACE di un ordine PENDING_NEW
  (`pending_new_exchange_ack`). Nessun cancel può quindi partire verso un ordine rifiutato prima che il reject sia
  elaborato. Il Paper rifiuterebbe comunque un `submit_cancel` su un ordine non RESTING/FILLED.
- **Fill.** Solo gli ordini RESTING o CANCEL_PENDING possono ricevere fill (`ACTIVE_STATUSES`, `_apply_fill`). Un
  ordine fuori da questi stati non partecipa al matching.
- **Risk.** `OrderStore.rejected_since` alimenta `recent_reject_timestamps_ms` e la regola `REJECT_BURST`
  (3 reject in 1000 ms → VETO_NEW_ORDERS nel protocollo B3). L'OMS applica anche `REJECT_COOLDOWN_MS` = 5000:
  nessun nuovo PLACE sul lato rifiutato per 5 s di tempo locale.
- **Recovery.** `paper_reconciliation` conosce già lo storico REJECTED e segnala `REJECTED_HISTORY_WITH_PAPER_ORDER`
  se il Paper conserva un ordine rifiutato. Riconciliazione e resume di un run maker-only non sono qualificati qui
  (vedi `LIMITATIONS.md`).

## 5. Vincoli della venue: rappresentati e ipotesi

| Aspetto | Stato |
|---|---|
| Tick, minimo d'ordine, griglia quantità | Rappresentati (metadati archiviati con la cattura) |
| Latenze arrivo/ACK/cancel | Ipotesi del protocollo (10/20/30/60 ms), non misurate sulla venue |
| Matching dei RESTING | Convenzione Paper: trade-through e at-price con coda nota; UNKNOWN produce solo un'opportunità |
| Rifiuto post-only all'arrivo | Assente prima di D3; ora simulato su evidenza causale. Forma reale MEXC non verificata |
| FIFO L3, hidden liquidity, cancellazioni nella coda | Non osservabili (L2 aggregato) |
| Fee effettive del conto | Non verificate; i regimi 0 e .001 sono di protocollo |
| Self-trade prevention | Assente; il Quote Engine non incrocia i propri lati nella stessa decisione |

## Conclusione dell'audit

L'architettura consente una modalità maker-only minima senza nuovi owner.

- **PaperExchange.** Valuta l'arrivo con i dati che già possiede e, se l'ordine incrocia, non lo mette in book. Il
  report `ORDER_REJECTED` parte al tempo dell'ACK.
- **OMS, Accounting, Risk.** Gestiscono già il reject: stato terminale, riserva liberata dal lifecycle, reject burst
  e cooldown.
- **Default storico.** La modalità storica resta il default del costruttore: i test frozen del Paper e tutte le
  evidenze archiviate dipendono dalla semantica "crossed resta in book".
