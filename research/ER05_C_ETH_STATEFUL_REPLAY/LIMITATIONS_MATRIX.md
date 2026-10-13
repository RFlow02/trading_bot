# ER05-C — Matrice PASS/FAIL/NOT_EVALUABLE

Gli esiti riguardano la prova indicata sulla traccia eseguita (D1.4B-6 ETH/USDT, 348 cicli), non garanzie generiche.
PASS non significa redditività; NOT_EVALUABLE non significa zero.

| Invariante / requisito | Esito | Evidenza / limite |
|---|---|---|
| Integrità degli input (manifest, hash, ri-decodifica wire, identità trade, prefix digest) | PASS | Header di `TRACE.json`, `captured_events()` |
| Seed REST legato alla catena depth (superseded, copertura seed+1, contiguità, nonce) | PASS | `header.seed`; seed verificato, non iniettato |
| Qualification Q0 originale della sessione, expiry coperta | PASS | `local_discipline_declaration`, Addendum 1 |
| Ammissione causale (disponibile a D, dentro la frontiera, nessun LATE, regola di completezza) | PASS | `admission_check` di ogni ciclo; test |
| MarketState solo da osservazioni disponibili a D | PASS | Età top ≤ 124 ms; test di mutazione del futuro |
| Latenza ordini con compensazione nativa di CycleClock | PASS | 2442–2512 ms dalla frontiera; arrivi 178–211 ms dopo D |
| Policy mid/spread, 3 livelli per lato, inventario pooled | PASS | 3 BID/3 ASK desiderati; ASK coperte da stock comune |
| Stato carry continuo (Accounting, fill ID, Risk, OMS, Paper unico) | PASS | 348 cicli, nessun reset; frontiera contigua |
| Fill solo nativi, ID unici, dopo l'arrivo | PASS | 93 fill; test |
| `unknown_queue` mai convertita in fill | PASS | 9 opportunità; i fill concorrenti hanno un trade through distinto |
| Contabilità contro oracolo indipendente | PASS | Cash/base/fee esatti; P&L realizzato Δ 5e−25 |
| Capitale non negativo, riserve coerenti, ASK ≤ stock | PASS | Ogni ciclo |
| Risk single-pass, latch portato avanti, DEGRADE e HARD_STOP nativi | PASS | DEGRADE ×5 (inventario); kill → `HARD_STOP_DRAINED` |
| Drain finale senza PLACE, nessun ordine residuo | PASS | Ultimi 10 cicli |
| Determinismo cross-process | PASS | JSON/MD byte-identici, seed 0/12345 |
| Moduli produttivi e test preservati | PASS | 584 file dello snapshot ER04 identici |
| Maker passivo all'arrivo | FAIL osservato, non bloccante per protocollo | 6 arrivi incrociati, marcati; 9 fill su questi ordini, non certificabili come maker |
| Limite inventario proiettato sul batch finanziato | Gap osservato | Ratio fino a ~1.0 contro max 0.9; Risk DEGRADE dopo i fill |
| FIFO/coda reale, cancel davanti, hidden liquidity | NOT_EVALUABLE | L2 aggregato 100 ms; trade-through è una convenzione Paper |
| Fill reali, reject LIMIT_MAKER, fee del conto | NOT_EVALUABLE | Nessuna esecuzione venue |
| Health stream/reconciliation/clock nel percorso timed durevole | NOT_EVALUABLE | NOT_WIRED/RECORD_ONLY offline; FreshSession non eseguita |
| Completezza pubblica dei trade | NOT_EVALUABLE | Nessun confronto WS/REST verificato (B3) |
| Latenza/CPU operative reali | NOT_EVALUABLE | Calcolo istantaneo e feedback a budget dichiarato |
| Edge, P&L netto atteso, significatività | NOT_EVALUABLE | Una sessione di 6 minuti; P&L descrittivo −7.18 USDT a mid, di cui 6.82 di fee sintetiche |
