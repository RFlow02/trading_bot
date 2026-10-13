# ER05-E2B — Definizioni e formati

Metriche descriptive v1, sempre per simbolo/timeframe/finestra. La colonna di
volume OHLCV è quantità **base**, non USDT. Nessuna annualizzazione, ottimizzazione,
soglia di profitto, score o classificazione di trading viene introdotta.

Per candele accettate ordinate C_i (close), O_i/H_i/L_i e V_i, e solo per coppie
di barre esattamente adiacenti sulla griglia:

| Metrica | Definizione / unità |
|---|---|
| Realized volatility | 100 × sqrt(sum(log(C_i/C_(i−1))²)); include drift, senza sottrarre la media; solo ritorni adiacenti osservati |
| Return population sigma | Deviazione standard esistente con divisore N, sui log-return in bps; diversa dalla RV |
| Efficiency ratio | abs(C_last−C_first) / sum(abs(C_i−C_(i−1))); close path completo; zero denominatore → null |
| Movimento netto | 100 × (C_last/C_first−1); close path completo |
| Drawdown massimo | max_i 100 × (1−C_i/max_(j≤i) C_j); solo close; non assume l'ordine intrabar H/L |
| Escursioni di finestra | Up: 100 × (max(H)/O_first−1); down: 100 × (1−min(L)/O_first); range: 100 × (max(H)/min(L)−1) |
| Range intrabar | Distribuzione di 100 × (H_i/L_i−1); candele osservate, anche su finestre parziali |
| Volume | count/min/max/mean e p25/p50/p75/p90/p95 della quantità base; sum osservato; quantili con interpolazione lineare esistente |
| Candele senza volume | 100 × count(V=0)/count(candele valide osservate); missing non equivale a V=0 |
| Inversioni close | Cambio fra direzioni positive/negative dei close; i passi flat non creano inversioni; gap resetta il percorso |
| Frequenza inversioni | Numero inversioni / ore delle transizioni adiacenti osservate; non diviso per l'intera finestra se manca dato |
| Ampiezza dei tratti | Percentuale assoluta dal close iniziale al close finale del tratto monotono osservato; distribuzione totale e distribuzione dei soli tratti fra due inversioni osservate |
| Censura | Primo tratto di ogni segmento left-censored, ultimo right-censored; non si presume un pivot prima/dopo la finestra o un gap |
| Grid coverage | Barre uniche accettate / barre complete attese nella griglia fissata prima delle risposte |
| Requested time coverage | Secondi delle barre osservate / secondi richiesti; per la finestra iniziale full grid: 1439/1440 (1m) e 287/288 (5m), a causa dei bordi parziali esclusi |

Nessun ritorno attraversa un gap. Le metriche di percorso completo sono null su
finestra parziale o con meno di due candele. RV può essere riportata su ritorni
adiacenti osservati in più segmenti, esplicitamente OBSERVED_ADJACENT_RETURNS_ONLY;
non viene scalata per stimare la volatilità delle ore mancanti. Se non ci sono
ritorni RV/sigma sono null; su prezzi flat con ritorni osservati sono zero.

La qualifica dell'ordine considera la risposta **originale** per gli open ammessi
alla finestra/pagina; non lo schema CCXT già ordinato. Cambiare i prezzi delle
barre future escluse non può cambiare le metriche passate. Open in millisecondi,
griglia UTC esatta, prezzi positivi/finiti, geometria low≤open/close≤high e volume
non negativo sono obbligatori. Se il close time originale è presente deve essere
open+interval o open+interval−1 ms. Nessun cambio implicito di unità o timezone.

Identità duplicata: open+cinque valori OHLCV exact Decimal. Identici: tenuti nel
raw, contati e analizzati una volta. Conflitti: nessun vincitore scelto, metriche
withheld per il gruppo. Anche con float normalizzati identici resta visibile un
conflitto di precisione nel raw. Original order non disponibile → RAW_ORDER_UNVERIFIED
e metriche null; dati invalidi → INVALID_DATA. Gap/risposte non tentate →
PARTIAL_COVERAGE o NO_DATA, senza fill o dati inventati.

Le condizioni ALL_OBSERVED_VOLUME_ZERO, NO_OBSERVED_CLOSE_VARIATION,
MONOTONE_COMPLETE_CLOSE_PATH e problemi strutturali sono descrizioni verificabili,
non esclusioni economiche, nuovi pesi o soglie scelte sugli esiti.

## Directory originali

| File | Contenuto |
|---|---|
| config.json / universe.json | Config effettiva; 20 coppie nell'ordine E1, benchmark, metadati input e provenienza/hash dei file espliciti |
| request_plan.json | Ogni pagina fissata: ID, coppia, TF, since/endTime/limit; nessuna paginazione automatica |
| intent.json | Versioni Python/CCXT, HEAD e source hash, clock di avvio; retrospective_download=true, point-in-time NOT_PROVEN |
| public_rest.ndjson | Tentativi effettivi, URL GET, clock brackettati, originale JSON e testo HTTP esposto da CCXT, errori e header di rate/content-type/date osservati |
| pages.ndjson | Binding alla pagina prevista, originale con colonne extra e risultato CCXT a sei colonne, clock prima/dopo fetch, outcome |
| market_metadata.json | Metadati runtime e loro fonte: saved screening oppure downloaded after screening; assenza non viene colmata da nomi/suffissi |
| SUMMARY.json | ACQUIRED / INCOMPLETE / INTERRUPTED, tentativi effettivi, pagine, errori, chiusura e limiti; acquisizione non è qualifica |
| manifest.json / manifest.sha256 | Dimensioni e SHA256 di ogni file del bundle; hash del manifest separato |

Il testo HTTP è dopo il trasporto/decompressione gestiti da CCXT, non un dump dei
pacchetti TLS. Header osservati dopo errore hanno attribution=false perché CCXT
può trattenere l'ultimo header condiviso. Non sono salvati cookie o auth header.
Un crash/secondo Ctrl+C/disk failure può lasciare un prefisso UNSEALED: nessuna
analisi automatica se gli hash non si verificano. Il collector è finito e non
riavvia acquisizioni o reimpiega un output già esistente.

## Directory derivate

METRICS.json conserva 42 righe, tutti gli audit/counter/gap/metriche, rank E1 e
benchmark distinti, origine dei metadati, source manifest hash e point-in-time
NOT_PROVEN. REPORT.md rende il confronto senza risortare i simboli. INPUTS.json
lega manifest originale e versioni dell'analizzatore/helper; il nuovo output ha
un proprio manifest. I raw rimangono immutati. Pagine duplicate/non legate al
piano vengono rifiutate prima di creare l'output derivato.

Hash verificati non sono firma della venue, prova di completezza globale o prova
di disponibilità al cutoff. Lo scaricamento successivo conserva la chiusura
temporale dei periodi, ma non prova quando i valori finali siano stati pubblicati.
Il primo campione resta esplorativo e non costituisce holdout economico.
