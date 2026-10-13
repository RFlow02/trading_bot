# ER05-B — Matrice degli invarianti

PASS significa asserzione eseguita nel perimetro specificato, non proprietà universale. FAIL identifica un invariante fallito; NOT_TESTED non è PASS. I due FAIL e sei ERROR della suite globale sono problemi Research storici, riportati separatamente.

| Invariante | Stato | Evidenza / limite |
|---|---|---|
| Base zero iniziale, nessuna ASK scoperta | PASS | T01: target ASK positivo ma zero quote ASK e zero PLACE ASK |
| Almeno tre livelli desiderati/configurati e tre BID finanziati | PASS | T01: prezzi 99/98/97, quantità 1 ciascuna, riserva 294.294 |
| Tre ASK coperte dopo BUY | PASS | T02: tre ASK .2, somma .6 entro stock .9 |
| Cash/base non negativi e riserve aggregate entro i totali | PASS | Somme Decimal indipendenti contro snapshot prima/dopo ogni ciclo e prima del feedback |
| Totale, executable capacity e available distinti | PASS | Snapshot nativi; KEEP continua nonostante i saldi disponibili ridotti; regressioni capital snapshot |
| Quantità alla griglia e minimum actual notional | PASS | Verifica di ogni PLACE della fixture; regressioni normalizer/provenance per i rifiuti |
| BUY/SELL aggiornano cash/base/costo/fee/P&L una volta | PASS | T02: quattro expected exact, oracle Fraction e duplicate native response no-op |
| Riutilizzo del cash solo dopo feedback | PASS | Sonda prima dell'applicazione osserva cash precedente; SELL incrementa disponibile di 10.0899 dopo feedback |
| Nuovo BID dopo completamento del primo, senza refill parziale forzato | PASS | T02: ID vecchio FILLED, nuovo ID a 99, nuovo fill .2 |
| Fill condivisi entro volume, priorità per prezzo | PASS | T03: 2.5 propri con ahead 0; 2.3 propri + .2 esterno con ahead .2 |
| Partial KEEP conserva ID/arrivo, niente duplicato PLACE pending | PASS | T01 pending/ACK e T06 tre KEEP, arrivo 1010 invariato |
| CANCEL/REPLACE non rilasciano fondi all'intento | PASS | T08: .8 residue al 97; 77.6776 disponibili soltanto dopo conferma applicata |
| Fill durante cancel non perso e non duplicato | PASS | T08: fill .2 su 97 pending, cash/base aggiornati, finale CANCELLED con filled .2 e 4 ID totali |
| Nessun prezzo proprio duplicato nelle transizioni testate | PASS | Guardie su active_orders in ogni osservazione; non generalizza a tutte le collisioni T16 |
| Quote/PLACE passive alla decisione e all'arrivo nella fixture | PASS | BID sotto ask e ASK sopra bid; assert su ogni PLACE_ARRIVAL contro i TOP nativi già processati, senza introdurre un gate |
| Risk/latch/baseline carried, niente bypass nel path testato | PASS | ALLOW nativo e config/baseline identiche nei nuovi casi; single-pass/non-bypass nei test Risk esistenti eseguiti |
| Input causali, senza anticipare un cambio di top | PASS | Ogni MarketState dopo startup corrisponde all'ultimo TOP già processato; nuovo mercato ammesso prima del repricing |
| Repeatability di step, stato pubblico, audit esportato | PASS | Due processi seed 0/12345: JSON/Markdown byte-identici su 4 scenari/21 step; T02 repeat in-test |
| Frozen/source/test preesistenti preservati | PASS | 21515 hash preesistenti invariati; non cambia loader/default/formule/reason |
| Maker rejection reale all'arrivo / venue metadata reali | NOT_TESTED | Paper non certifica LIMIT_MAKER exchange; fixture è passiva nel proprio percorso |
| Collisioni proprie avversariali T16 e churn T17 | NOT_TESTED | I test hanno transizioni sicure dichiarate, non una garanzia generale di repricing |
| Overshoot count/notional proiettato T14 | NOT_TESTED | Fixture sotto i limiti; semantica Risk active/proposed preservata |
| Allocazione globale/multi-mercato e ritiro T21/T22 | NOT_TESTED | B1 è mono-simbolo; nessun portfolio manager |
| Recovery/restart del ciclo economico e queue resume | NOT_TESTED | Le regressioni Recovery del runner non sono un nuovo test crash/restore di B1 |
| Probabilità fill/FIFO reali, edge e profitto liquidato | NOT_TESTED | Modello sintetico, stock/residui finali espliciti, nessuna calibrazione |
| SELL sotto costo e liquidazione totale in B1 | NOT_TESTED | T02 vende sopra costo e mantiene stock; test unitari Accounting sono regressioni del loro scope |

Nessuna riga economica prioritaria è FAIL. I soli problemi della suite globale sono gli otto fallimenti/errori storici descritti in results/SUITE_COMPARISON.json; non sono mascherati e la suite non viene dichiarata verde.
