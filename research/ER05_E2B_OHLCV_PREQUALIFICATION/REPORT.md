# ER05-E2B — Preparazione prequalificazione OHLCV

**READY_FOR_MANUAL_OHLCV_ACQUISITION.** Baseline effettiva master:
`34c6f5a52f1e018a097eb8fc2ca406fb026d4ef2`. Implementazione sperimentale isolata
in questo package. Nessun dato OHLCV live acquisito durante lo sviluppo, nessuna
VPS esterna, raccolta continua, ordine o replay economico.

## Ricognizione e responsabilità riusate

Ispezionati AGENTS.md, Market Data client/adapter/tap/recorder, Pair Selector e
metriche, gate `market_history`, gate/exporter research, relativi test e dossier
ER05-E1/ER05-E2A. Il gate esistente prova la presenza di storia **daily** prima di
un limite di età: non identifica l'età esatta di listing e non qualifica ritorni
intraday, gap o disponibilità point-in-time. Non lo si cambia né si etichettano le
nuove metriche come `PASS_HISTORY_PROVEN`.

| Funzione esistente | Riuso / limite |
|---|---|
| `fetch_market_history_candles` | Invoca il fetch OHLCV pubblico con timeframe/since/limit/endTime espliciti e paginate=False; usata per ogni pagina intraday senza cambiare il request daily frozen |
| `canonical_candles` | Verifica sei colonne canoniche, numeri finiti e timestamp in ms; la qualifica intraday aggiunge geometria OHLC, volumi non negativi, griglia, closure, raw order e gap |
| `ValidatedMexc` | Client CCXT pubblico qualificato, credenziali rifiutate e pin verificati; usato soltanto in REST, nessun metodo watch avviato |
| `set_markets` CCXT | Identità/metadati dello snapshot ER05-E1 seedano gli indici nativi; niente nuovo snapshot di quotazioni |
| parser Spot/fetch_ohlcv CCXT 4.5.78 | Si conservano risposta originale e risultato normalizzato; il source async MEXC è ulteriormente fingerprintato e vincolato |
| `log_return_bps`, `standard_deviation`, `percentile` | Ritorni close, deviazione di popolazione e quantili con interpolazione lineare esistenti; nessun nuovo score Selector |
| `sample_receive_clock`, `git_head` | Clock brackettato e provenienza della versione corrente |

Quote Engine, OMS, Risk, Accounting, Recovery, PaperExchange, Pair Selector,
Market Data, gate OHLCV e test/contratti preesistenti non sono modificati.
ER05-E2A è conservato byte per byte ed è incluso nelle regressioni offline;
il suo collector di due ore non viene avviato né importato come entry point.

## Universo congelato da dati reali già disponibili

Il file completo locale `ER05_E1_live_01/screening.json` è presente: schema
ER05_E1_SCREENING_V1, COMPLETE, manual_public_once, osservazione
`2026-10-13T19:45:14.877770+00:00`. Il suo SHA256 è
`1967ba6bc4d0e173af679df1845bfd9e24287523fc1cfe3673d037f72913d9fa`.
`shortlist.csv` e `snapshot.json` sono stati confrontati/registrati come fonti,
senza acquisire nuove quotazioni. Hash completi in INPUT_FREEZE.json.

Ordine preservato:

| Rank ER05-E1 | Coppia | Rank ER05-E1 | Coppia |
|---|---|---|---|
| 1 | MUON/USDT | 11 | SNDKON/USDT |
| 2 | INTUON/USDT | 12 | MOVR/USDT |
| 3 | PLUGON/USDT | 13 | ARMON/USDT |
| 4 | BATON/USDT | 14 | APTM/USDT |
| 5 | KAG/USDT | 15 | PAID/USDT |
| 6 | SOXSON/USDT | 16 | AIN/USDT |
| 7 | MAGIC/USDT | 17 | 4STOCK/USDT |
| 8 | UMX/USDT | 18 | FONE/USDT |
| 9 | OTK/USDT | 19 | SMART/USDT |
| 10 | APR/USDT | 20 | HANDL/USDT |

ETH/USDT è aggiunto in coda con rank ER05-E1 null. La shortlist viene letta dal
file esplicito, non da ticker nuovi. Il digest canonico della sequenza dei 20
simboli è `a9862ff0e6900082b8f627140d92a0dadde279ab88e17498da1826c672510356`.
Cambio di ordine, sostituzione di coppie o rimozione del benchmark sono rifiutati
prima della rete, anche attraverso l'interfaccia collector.

Se il file completo non è più disponibile, `--universe frozen_universe.json`
fornisce un input esplicito: esatta estrazione dei 20 simboli e metadati selezionati
dello snapshot salvato, con dichiarazione di provenienza e hash delle fonti.
Non è un universo ricostruito da nuovi prezzi. L'estratto contiene solo le 21
identità/metadati pubblici necessari, senza ticker o dataset OHLCV voluminosi.

## Acquisizione finita e budget

Config iniziale: lookback 24 ore, 1m/5m, pagina massima 500, max_requests 100,
request timeout 15 s, timeout di campagna 300 s, almeno 1000 ms fra richieste,
rate limiter CCXT attivo, retry zero. Questi sono limiti operativi dichiarati,
non parametri economici ottimali. I 500 sono coerenti sia col client installato
sia col massimo della documentazione MEXC corrente; la pagina legacy diceva 1000.

Piano deterministico nell'ordine coppia → 1m → 5m → finestre consecutive. I confini
sono calcolati prima della rete, non spostati all'ultima candela osservata: una
risposta corta/vuota non riduce il denominatore o attiva retry fino al successo.
La griglia comprende solo candele interamente contenute nel lookback e chiuse
entro il cutoff preciso, mantenuto a microsecondi.

| TF | Primo open incluso | Ultimo open incluso | Chiusura finale | Attese | Pagine/coppia |
|---|---|---|---|---:|---:|
| 1m | 2026-10-12 19:46 UTC | 2026-10-13 19:44 UTC | 19:45 UTC | 1439 | 500 + 500 + 439 |
| 5m | 2026-10-12 19:50 UTC | 2026-10-13 19:40 UTC | 19:45 UTC | 287 | 287 |

84 richieste OHLCV totali. Se le 21 identità sono nello snapshot salvato, non
serve load_markets e non si acquisiscono altri endpoint. Se i metadati mancano,
si permette **una sola** lettura Spot exchangeInfo, mantenendo i medesimi simboli:
85 richieste massime pianificate. Il parser generico CCXT richiederebbe anche
swap: il subclass usa il parser Spot esistente. Nessun defaultSymbols/ticker/depth,
endpoint privato, user stream o WebSocket.

Il budget insufficiente rispetto al piano è rifiutato prima del factory. La
barriera HTTP accetta solo GET a api.mexc.com sui parametri klines del piano ed
eventuale exchangeInfo; richieste ripetute o fuori piano sono rifiutate. Errori
HTTP/timeout/429/418 fermano la raccolta e conservano il prefisso; zero tentativi
di sostituzione del simbolo. Prima di un eventuale nuovo avvio manuale rispettare
Retry-After. Il budget IP è condiviso con altri processi. Fonti ufficiali:
[Kline/Candlestick](https://www.mexc.com/api-docs/spot-v3/market-data-endpoints/klinecandlestick-data)
e [Rate Limits](https://www.mexc.io/api-docs/spot-v3/introduction), consultate durante
questa preparazione senza richieste a endpoint di mercato.

## Qualificazione e limiti temporali

Conservare originali e normalizzati è necessario: CCXT ordina/filtra il risultato
normalizzato, quindi non basta controllare quel risultato per affermare che la
risposta della venue fosse ordinata. L'analizzatore controlla i primi sei campi
della risposta originale, mantenendo anche le colonne extra nel journal. La
identità esatta Decimal distingue conflitti che il float potrebbe nascondere.

Future/incomplete/outside-window/outside-page sono esclusioni conteggiate, senza
correzione o imputation. Duplicati identici rimangono nel raw e sono rimossi dalla
vista analitica con contatore esplicito; conflitti, prezzi/volumi invalidi e
regressioni d'ordine rendono le metriche indisponibili. Gap leading/interior/trailing
sono elencati; RV e oscillazioni usano soltanto transizioni adiacenti osservate.
ER/net/DD/escursione di percorso completo non vengono calcolati su finestre con gap.

**Temporally closed non significa originally available.** Ogni download manuale
avverrà dopo il cutoff: le barre possono essere state pubblicate, corrette o
ricostruite successivamente. Receive UTC/monotonic documentano il download
effettivo; nessun programma afferma disponibilità point-in-time al cutoff.
Non si usa questo primo campione per decisioni causali al 19:45:14 del 13 ottobre.

## Metadati, confronto e overfitting

La segnalazione POTENTIALLY_TOKENIZED richiede il tag esplicito `conceptPlates`
Tokenized Stocks/Assets con provenienza di exchangeInfo pubblico MEXC. Il file
reale salvato contiene Tokenized Stocks, per esempio per MUON. Suffisso ON, nome,
prezzo o comportamento delle barre non bastano: in assenza di evidenza UNKNOWN.
Si registra se il metadato proviene dallo screening o da una lettura successiva;
quest'ultima non viene retrodatata. Il tag non certifica struttura legale,
collateral, diritti sul sottostante o possibilità di trasferimento dell'inventario.

Il report quantitativo futuro manterrà 42 righe nell'ordine E1, senza score,
pesi o vincitore; benchmark separato e problemi di dati espliciti. Volume è in
quantità base, non quote: non si ordinano token differenti per quei totali.
Condizioni osservabili come assenza di volume, prezzi close costanti, percorso
monotono, gap e conflitti sono fatti descrittivi, non nuovi gate economici.

OHLCV non prova spread/depth simultanei, crossing di bande Stark, trade aggressivi,
ordini residenti, fill, FIFO, fee del conto o P&L. Realized volatility non è edge;
le inversioni close senza soglia possono riflettere micro-movimenti. Il primo
campione è esplorativo e selezionato da uno screening già osservato: future prove
economiche richiederanno finestre indipendenti e definizioni preregistrate. Nessun
tuning di quote, frequenza, bandwidth, inventario, Pair Selector o ranking E1.

## Deliverable e verifica

Collector, analizzatore, CLI, configurazione e test sono pronti. Originali e
derived hanno directory e manifest separati; acquisizioni voluminose fuori Git.
Disponibilità attuale OHLCV delle 21 coppie e comportamento live sono NOT_TESTED:
non è stato concesso né eseguito un download durante lo sviluppo. La dimostrazione
usa soltanto HTTP simulato e barre inventate, marcate SYNTHETIC_FIXTURE.

Comandi: REPRODUCE.md. Definizioni e formati: METRICS_CONTRACT.md. Test e confronto
della suite: TEST_RESULTS.md. L'utente autorizza commit/push finale dopo il resoconto
di modifiche e risultati; quel resoconto precede la pubblicazione.
