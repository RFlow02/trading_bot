# Performance e costo operativo

Misure locali [benchmark.py](evidence/benchmark.py), [raw](evidence/benchmark.json), Python 3.14.7 su Windows 11 / AMD64 Family 25 Model 97. Tre warmup; 21 campioni fino a N=100, 7 oltre; `perf_counter_ns`, GC attivo. P95 = valore ordinato all'indice floor(.95*N), quindi è vicino al massimo con pochi campioni. Tracemalloc è misurato in una chiamata separata e non altera i tempi riportati.

Il benchmark è stato avviato dopo la fine della suite. Un breve probe CCXT in un altro processo si è sovrapposto all'inizio: i valori piccoli non sono una misura su host esclusivo. Non attribuire ai decimali una precisione sperimentale superiore al campione; nessuna inferenza di speedup senza benchmark di un candidato.

## Tempi osservati

Tutte le latenze nella tabella sono **microsecondi**. N = livelli totali sul solo lato BID, non per lato. Stable: stessi termini. Changed: ogni prezzo differisce di .001 rispetto al live, senza exact match. Prepare: store vuoto, nuovo audit e generator, percorso legacy senza capital/Risk/journal.

| N | Stable diff mediana µs | Changed diff mediana µs | Changed P95 µs | Fresh prepare mediana µs | Changed peak traced byte |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 7.4 | 7.4 | 7.9 | 15.8 | 1576 |
| 6 | 40.1 | 129.7 | 168.2 | 71.9 | 2728 |
| 20 | 129.1 | 1212.9 | 1421.6 | 214.8 | 7400 |
| 100 | 628.2 | 29537.0 | 30174.7 | 1162.2 | 30800 |
| 300 | 1891.2 | 263411.6 | 272605.1 | 3313.5 | 60376 |
| 1000 | 6351.0 | 2958521.0 | 3022477.0 | 11226.0 | 206936 |

Non sono latenze decision-to-exchange: mancano sincronizzazione dati, Risk, capital snapshot, journal/fsync, firma, rete, ACK e code. Non sommare le tre colonne come se misurassero fasi dello stesso ciclo. Il grande carico N=1.000 è uno stress sintetico, non un target operativo consigliato.

## Complessità, richieste e convergenza

Il diff fa exact matching, coverage dei partial e infine same-side replacement con ricerca/rimozione in liste; worst case `O(D*A + D log D + A log A)`. Se D≈A=N e nessuna corrispondenza, prevale O(N²). Stable trova subito ogni match dopo il sorting. Fonte: [oms/oms_files/diff_engine.py:121–211](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/oms/oms_files/diff_engine.py#L121-L211). Gli indici G2 dello store evitano scansione di tutta la storia se integri; se il mapping viene sostituito o contiene entry non classificabili, tornano prudentemente alle scansioni: [oms/oms_files/order_store.py:16–25](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/oms/oms_files/order_store.py#L16-L25), [oms/oms_files/order_store.py:201–247](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/oms/oms_files/order_store.py#L201-L247).

Per N prezzi cambiati il diff produce N REPLACE, planner prepara N CANCEL. Finché il feedback non arriva, il ciclo prepara zero nuovi cancel; dopo conferma, se il desired persiste e ha fondi/gate, N nuovi PLACE. Totale logico 2N azioni su almeno due cicli; numero HTTP dipenderà dal batching futuro. Stable/partial-covered producono KEEP e zero nuove submission. Non sostituire cancel-first con cancel+place simultanei per ridurre latenza senza doppio finanziamento e projected exposure.

Un tick oscillante può azzerare queue tenure ripetutamente: il meccanismo è reale, la perdita economica resta un'ipotesi da testare con dati. Mancano nel core hysteresis, scheduling/rate-limit per venue e deadline di rete. Lo scheduling deve stare nel transport owner, conservando priorità Risk/cancel, nonce, ID e holds. I limiti ufficiali distinguono peso IP, messaggi WS, inflight e quota per account; il limiter generico CCXT da solo non dimostra che siano tutti rispettati: [specifica HL](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/rate-limits-and-user-limits).

## Opportunità da verificare

| Candidato | Beneficio ipotizzato | Costo/rischio | Criterio candidato di accettazione |
| --- | --- | --- | --- |
| Indice `(side, price, quantity)` per primo passaggio | Ridurre scansioni nel changed diff | Medio; tie-break, duplicate desiderati e partial coverage possono cambiare | Stessi output su suite, 100.000 casi generati e replay; N=300 mediana <50% baseline, N≤6 regressione mediana ≤10% su almeno 30 run alternati |
| Budget per ciclo e batching transport | Controllare burst / overhead richieste | Medio-alto; batch parziali, priorità cancel e nonce | Zero superamenti dei limiti configurati in 1 h simulata con reconnect storm; nessun PLACE precede il veto, nessun cancel perso |
| Hysteresis/holdoff versionata | Ridurre churn e preservare coda | Alto rischio strategico: quote obsolete e adverse selection | Su holdout, cancel per fill inferiore di almeno 20%; limite superiore intervallo 95% dell'aggravio markout ≤0,5 bp e nessun incremento esposizione oltre limite |
| Ridurre allocazioni del planner | Meno garbage sotto carico | Non prioritario ai pochi livelli correnti | Profilo mostra almeno 10% del costo ciclo qui; candidato riduce peak ≥20% senza cambiare DTO/audit |

Queste soglie sono **proposte sperimentali**, non prestazioni raggiunte o SLA concordati. Non introdurre concorrenza multi-writer per velocizzare un owner progettato seriale. Misurare prima journal, code e replay su profilo reale; nessuna riscrittura OMS è giustificata dal solo test a mille livelli.
