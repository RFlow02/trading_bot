# ER05-E3B-4 Fase 1 — Revisione indipendente di E3B-3

**Esito: nessun difetto causale, di attribuzione o contabile.** La qualificazione economica può proseguire sotto le
ipotesi dichiarate. Baseline `b98bbe8d`.

## Metodo

- **Lettura del codice.** `driver.py`, `native.py`, `cli.py` di E3B-3; `temporal.py`, `TEMPORAL_CONTRACT.md` e
  `GENERALIZATION.md` di E3B-2; diff produttivo da ER05-D3 (`558ef96..b98bbe8`).
- **Riproduzione.** Il runner E3B-4 ([runner.py](runner.py)), con un protocollo identico a E3B-3, rigenera la finestra
  ETH di 300 s già pubblicata: stessa contabilità finale (cash, base, costo medio, P&L, fee), 81 fill, 295 decisioni,
  122 600 eventi e 682 risposte. Nessun esito economico nuovo prima del congelamento del protocollo.
- **Audit indipendente** ([audit.py](audit.py)).
  - Rilegge i byte nativi con il descrittore pinned, senza la sorgente, il decoder, il catalogo o il reducer E3B.
  - Ricostruisce il ledger dalle risposte grezze del Paper invece che dai fill applicati dall'OMS.
  - Ricalcola barriere e arrivi dall'aritmetica del protocollo.
  - 13 iniezioni di difetti in `test_economics.py` dimostrano che ogni controllo può fallire.

## Invarianti

| Invariante | Esito | Evidenza |
|---|---|---|
| Separazione venue/agente | PASS | La venue legge l'indice SQLite ordinato per tempo exchange; l'agente legge i byte in ordine di ricezione tramite `AvailablePrefix`; `AgentView.validate` rifiuta ricevute future. L'audit verifica ricevute ≤ cutoff in ogni decisione |
| Indipendenza dal prefisso | PASS | Metamorfismi E3B-3 (193 test eseguiti sulla baseline). L'audit confronta il top dell'agente con il bookTicker alla stessa versione disponibile al cutoff: 280/280 nella riproduzione, 100% nelle run complete (vedi `results/`) |
| Arrivo dopo la decisione | PASS | `scheduled_arrival ≥ lower(D) + outbound` ricalcolato; ogni fill avviene dopo l'arrivo dell'ordine |
| Rifiuto maker-only degli incroci | PASS | Paper `MAKER_ONLY_REJECT_CROSSED`; tutti gli ordini riempiti hanno valutazione PASSIVE all'arrivo |
| Semantica del cancel | PASS | Richiesta alla decisione, arrivo con lo stesso outbound, effettivo +50 ms; nessun fill dopo il cancel effettivo; un trade nello stesso ms precede il cancel (convenzione frozen) |
| Attribuzione dei fill ai trade nativi | PASS | Il callback `on_event` restituisce le risposte dell'evento che le genera; l'audit ritrova ogni `tradeId` nei byte, con stesso prezzo, quantità e tempo, lato opposto, prezzo pari o attraversato |
| Feedback differito e visibilità dell'inventario | PASS | Barriera = istante locale in cui il clock di scenario raggiunge t + 500 ms (ricalcolata esattamente); l'inventario di ogni decisione è uguale ai soli fill disponibili a quel cutoff |
| Contabilità e fee | PASS | Ledger esatto dalle risposte del Paper = Accounting (cash, base, fee); solo fee maker; nessuna fee taker addebitata |
| Nessun volume o fill duplicato | PASS | ID nativi unici nell'archivio; ID fill unici; Σ fill per trade ≤ quantità del trade |
| Ordinamento deterministico | PASS | Chiave (t, EVENT_PRIORITY, receipt sequence, item); tracce byte-identiche fra processi (riproduzione e determinismo E3B-4) |
| Censura e informazione ignota | PASS | Book BOOTSTRAPPING censurato; coda UNKNOWN senza fill al prezzo; completezza dei trade, FIFO e clock fisico restano NOT_EVALUABLE |

## `PaperExchange.advance_to(..., on_event=...)`

- **Unica modifica produttiva** da ER05-D3 (`paper_exchange.py`: 16 righe aggiunte e 3 cambiate).
- **Comportamento.** Il callback viene invocato dopo la mutazione dell'owner, una volta per evento, con le sue risposte.
  Con `None` il ramo non viene eseguito: matching, lifecycle e risultato di default restano identici. Un callback non
  callable viene rifiutato prima dell'avanzamento; un'eccezione del callback attraversa il normale confine fail-stop.
- **Valutazione.** Non altera il default. Rende esatta, invece che dedotta, l'attribuzione fill → trade quando più
  print cadono nello stesso millisecondo.

## Indipendenza dell'oracle contabile di E3B-3

`accounting_oracle` di `driver.py` ricalcola in Fraction cash, base e fee **a partire dalla lista dei fill applicati
dall'OMS** e replica il confine di divisione Decimal del costo medio.

- **Cosa verifica.** L'aritmetica dell'Accounting.
- **Cosa non verifica.** Che i fill applicati siano esattamente quelli generati dalla venue, né la loro attribuzione.

Per le conclusioni economiche E3B-4 aggiunge tre controlli indipendenti: ledger dalle risposte grezze del Paper,
attribuzione ai byte nativi e identità di decomposizione esatta del P&L (residuo 0 in Fraction).

## Osservazioni che non sono difetti, ma pesano sull'economia

1. **Clock di scenario.** Il protocollo E3B-3 pone il tempo venue all'ancora pari alla prima pubblicazione + 1000 ms.
   In pratica ogni osservazione dell'agente è vecchia di circa 1 s, più lo scarto variabile di ricezione, rispetto
   all'istante venue della decisione, e l'ordine arriva 150 ms dopo. È una finzione dichiarata, non una latenza
   misurata. Per questo E3B-4 la mette in sensibilità (offset 500/1000/2000 ms).
2. **Convenzione di matching.** Il trade-through frozen riempie un ordine solo quando un trade passa oltre il suo
   prezzo, anche a coda ignota. Ne segue lo spread catturato negativo rispetto al mid precedente al trade, in tutti
   i mercati.
3. **Freschezza della depth.** `STALE_DEPTH` (semantica Risk storica, depth non rinnovata dal ticker) produce veti
   nei book silenziosi.
4. **Fine archivio.** 12 dei 23 511 trade cadono dopo la fine del catalogo: censura a destra dichiarata.

**Correzione di una mia revisione precedente.** La proiezione m/P proposta in ER05-E3B (revisione d'architettura) è
stata correttamente falsificata da E3B-2 (`TEMPORAL_CONTRACT.md`): P(L) è solo un limite inferiore del tempo venue e,
usandola per instradare gli ordini, un ordine potrebbe precedere fisicamente la decisione. Lo scenario di clock
dichiarato che la sostituisce è la scelta corretta.
