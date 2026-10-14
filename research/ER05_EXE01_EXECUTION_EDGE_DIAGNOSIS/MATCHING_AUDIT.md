# ER05-EXE-01 — Audit indipendente delle regole di matching (Stage A)

Oggetto: `paper_execution/paper_files/paper_exchange.py` al commit `7b34088`, letto e non modificato. Ogni regola descritta qui è
riprodotta da un esempio minimo eseguibile in [test_exe01.py](test_exe01.py), parte 1. Gli esempi caratterizzano il comportamento
attuale: non lo approvano e non lo cambiano. Configurazione E3B-4: `max_book_age_ms` = 1000 (default di
[oms_paper_adapter.py:53](../../paper_execution/paper_files/oms_paper_adapter.py)), `MAKER_ONLY_REJECT_CROSSED`, ordine di
elaborazione nello stesso millisecondo: trade, poi book/top, poi arrivo, ACK, cancel
([event_queue.py:16](../../paper_execution/paper_files/event_queue.py)).

## 1. Quando un trade nativo produce cosa

Un print al prezzo P con taker SELL colpisce i nostri BID, con taker BUY i nostri ASK
([`_process_aggressive_trade`, riga 835](../../paper_execution/paper_files/paper_exchange.py)).

| Esito | Condizione esatta | Codice | Esempio minimo |
|---|---|---|---|
| **Fill trade-through** | il nostro ordine attivo (RESTING o CANCEL_PENDING) ha prezzo strettamente migliore di P. Lo stato della coda non conta: la coda viene azzerata e inizializzata (`queue_initialized=True`). Quantità = min(quantità del print non ancora assorbita, residuo dell'ordine). Più nostri ordini attraversati condividono lo stesso print, nell'ordine prezzo, arrivo, id | `_select_crossed_orders` (887), `_apply_crossing_trade_to_order` (908) | `test_through_print_fills_an_unknown_queue_order_at_its_own_price`, `test_through_fill_is_capped_by_the_single_print_quantity`, `test_one_print_is_shared_by_our_crossed_orders_best_price_first` |
| **Fill at-price con coda nota** | un nostro ordine attivo esattamente a P con coda inizializzata. La quantità rimasta dopo gli ordini attraversati consuma prima la coda davanti a noi e poi il nostro residuo | `_select_trade_target` (925), `_apply_aggressive_trade_to_order` (772) | `test_fresh_level_gives_a_known_fifo_queue_that_prints_must_exhaust_first`, `test_price_strictly_inside_a_fresh_spread_is_an_empty_known_queue` |
| **Opportunità a coda sconosciuta** | un nostro ordine attivo esattamente a P con coda non inizializzata e volume residuo positivo. Nessun fill: l'evento viene registrato come `UnmodeledFillOpportunity` | righe 868–869 | `test_print_at_price_with_unknown_queue_is_only_an_unmodeled_opportunity` |
| **Nessun fill** | (a) prezzo non raggiunto; (b) coda nota non esaurita dal print; (c) print nello stesso millisecondo dell'arrivo, che viene elaborato prima; (d) ordine rifiutato all'arrivo; (e) top che incrocia l'ordine senza alcun print | 793–804, priorità eventi, 313–318, 482–483 | `test_print_in_the_arrival_millisecond_precedes_the_arrival`, `test_crossing_arrival_is_rejected_and_never_rests`, `test_top_crossing_a_resting_order_without_a_print_does_not_fill_it` |

Il volume assorbito dai nostri ordini viene tolto dal volume che raggiunge il livello reale
(`record_trade(..., at_price_quantity=book_volume)`, riga 878): ogni unità di volume si usa una volta sola.

## 2. Conoscenza della coda

All'arrivo ([`_process_place_arrival`, 298](../../paper_execution/paper_files/paper_exchange.py);
[`_level_knowledge`, 406](../../paper_execution/paper_files/paper_exchange.py)):

- **LEVEL**: esiste un aggiornamento del livello esatto al nostro prezzo ricevuto da al massimo 1000 ms. Coda davanti = quantità
  mostrata meno il volume scambiato a quel prezzo dopo l'aggiornamento. Ci mettiamo in fondo alla coda.
- **EMPTY**: il nostro prezzo è strettamente dentro uno spread fresco e nessun livello almeno altrettanto recente lo contraddice.
  Coda zero.
- **UNKNOWN**: in tutti gli altri casi, compreso un livello più vecchio di 1000 ms, l'assenza di dati e ogni ambiguità. Non diventa
  mai una coda vuota per default.

Durante la vita dell'ordine
([`_sync_queues_with_top`, 474](../../paper_execution/paper_files/paper_exchange.py);
[`_sync_queues_with_book`, 492](../../paper_execution/paper_files/paper_exchange.py)):

- i print al nostro prezzo riducono la coda davanti;
- se la quantità mostrata al nostro livello scende sotto la coda davanti, la coda diventa la nuova quantità mostrata
  (`test_shrinking_displayed_level_moves_the_queue_to_the_new_size`);
- una coda sconosciuta torna nota solo se il livello è dimostrato vuoto (quantità zero oppure EMPTY);
- un top che incrocia l'ordine la rende sconosciuta.

Misura sullo strumento open-loop (ri-esecuzione identica, vedi [REPORT.md](REPORT.md) §2): all'arrivo la coda è sconosciuta per la
maggioranza degli ordini. APR: 5084 su 5599; PAID: 11658 su 13651; SMART: 10628 su 11793; ETH: 4407 su 6818. Su ETH, quando la
coda è nota e un print al nostro prezzo non basta, la coda davanti vale in mediana 38,8 volte il print.
Il motivo è strutturale: le nostre quote stanno di solito dietro il touch, a livelli che non ricevono un aggiornamento nel secondo
precedente l'arrivo.

## 3. Segno di ciascuna convenzione

Segno rispetto a un venue reale con priorità prezzo-tempo, a parità di ordini inviati. "Pessimista" significa meno fill o fill
peggiori del reale; "ottimista" il contrario.

| Aspetto | Regola attuale | Segno | Motivo e prova disponibile |
|---|---|---|---|
| Esistenza del fill trade-through | fill certo se un print avviene strettamente oltre il nostro prezzo mentre l'ordine riposa | **Robusto** | Con priorità di prezzo un taker che esegue a P avrebbe eseguito prima contro un prezzo migliore per lui. Non serve conoscere la coda. Unica eccezione: l'impatto del nostro ordine sul comportamento altrui, non osservabile |
| Quantità del fill trade-through | limitata al singolo print a P | **Pessimista sulla quantità** | Il taker reale ha consumato anche i livelli tra il nostro prezzo e P. Esempio: `test_through_fill_is_capped_by_the_single_print_quantity` |
| Istante del fill trade-through | al primo print oltre il nostro prezzo | **Probabilmente tardivo** | Nel reale una quota rimasta indietro rispetto al mercato viene presa appena il mercato la supera. Il prezzo del fill non cambia (è il nostro); cambiano gli esiti di cancel in corsa e la quantità |
| Top che incrocia l'ordine senza print | nessun fill, coda sconosciuta | **Ottimista** | Nel reale chi pubblica un ask pari o inferiore al nostro bid ci esegue. Misura: incroci mai riempiti con markout a 5 s negativo (SMART −10,3 bps, ETH −0,5 bps; IC sotto zero). Tutti i top nel punto di incrocio sono coerenti (bid < ask): non è un artefatto del book ricostruito |
| Print al nostro prezzo con coda sconosciuta | mai fill | **Pessimista sul numero di fill** | Esclude fill possibili. Misura: su ETH questi eventi sono migliori dei fill trade-through di +0,86 bps (IC [0,34; 1,44]), ma restano negativi in media (−0,71 bps) |
| Coda all'arrivo | in fondo al livello mostrato | **Pessimista o realistico** | Un ordine nuovo entra in fondo alla coda: è la regola del venue. Il modello però ignora gli ordini nascosti o iceberg, non osservabili |
| Riduzione della coda quando il livello si accorcia | coda = min(coda, quantità mostrata) | **Ottimista** | Assume che ogni cancellazione avvenga davanti a noi. Rilevanza limitata dai pochi fill at-price (1 APR, 0 PAID, 11 SMART, 52 ETH) |
| Arrivo maker-only | rifiuto se il top fresco o un livello opposto più recente incrocia | **Senza segno** | Corrisponde a un ordine post-only reale. Il top però è una pubblicazione proxy e l'istante dell'arrivo è una finzione dichiarata (ancoraggio del clock), quindi un rifiuto può essere spurio in un senso o nell'altro |
| Cancel in corsa | l'ordine CANCEL_PENDING riceve fill fino all'istante effettivo (+200 ms) | **Realistico** | `test_cancel_pending_order_still_fills_before_the_cancel_is_effective` |
| Replace | cancel ora e nuovo PLACE al ciclo successivo, con nuova coda | **Realistico, costoso** | Lascia il lato scoperto per circa 1 s a ogni replace. La causa `NOT_PLACED:replace_cancel_required` è misurata in TABLES §4 |
| Ordine temporale | print, poi book/top, poi arrivo; book e top usano la pubblicazione come proxy | **Senza segno** | Il clock del venue è una finzione dichiarata (E3B-3). Le tre varianti di timing esistenti (T500, T1000, T2000) lasciano invariati i risultati qualitativi (TABLES §7) |
| Impatto del nostro ordine | nessuno: i prezzi successivi restano quelli storici | **Senza segno, probabilmente ottimista sui mercati sottili** | Su APR un print tipico vale circa 20 USDT contro ordini nostri da circa 100 USDT. L'impatto di assorbire quel volume non è osservabile |
| Più ordini nostri allo stesso prezzo | vietato (errore) | n/a | La politica a tre livelli non lo produce mai: nessun fallimento nelle 16 run |

## 4. Conclusione dell'audit

- **Nessuna violazione dimostrata.** Le 9 invarianti software e contabili sono PASS in tutte le 16 run esistenti (TABLES §1). Lo
  strumento open-loop riproduce byte per byte fill, opportunità non modellate, valutazioni maker e stato finale degli ordini dove è
  stato eseguito.
- **Il modello non è uniformemente pessimista né uniformemente ottimista.**
  - Pessimista sui fill at-price (coda sconosciuta) e sulla quantità dei trade-through.
  - Ottimista sugli incroci passivi senza print e sulla riduzione della coda.
  - Senza segno su arrivo maker-only, timing e impatto.
- **Il trade-through non è in sé un artefatto.** Seleziona eventi avversi perché sono gli eventi in cui il mercato supera il nostro
  prezzo. Un venue reale con priorità di prezzo li eseguirebbe anch'esso, a quel prezzo.
