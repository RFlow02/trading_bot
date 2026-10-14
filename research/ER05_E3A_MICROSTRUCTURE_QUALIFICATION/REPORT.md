# ER05-E3A — esito della qualificazione microstrutturale

**Gate: BLOCKED. Finestre di replay stateful qualificate: zero.**

L'audit dimostra integrità del bundle, provenienza dei componenti, contiguità L2
rispetto ai seed e coerenza delle osservazioni normalizzate con i raw acquisiti.
Permette analisi descrittiva locale sui segmenti ammessi. Non dimostra completezza
della venue, proiezione clock o disponibilità causale nel formato richiesto dal
replay. Non è stato eseguito alcun replay, ordine, P&L, ranking economico o tuning.

Data: 14 ottobre 2026. Input read-only:
`C:/Users/flavi/Documents/Python/Progetti/stark_evidence/er05_e2a/run_20261014_102759`.
Sessione: `a3a186751a394534852ab903a8ea929f`.
HEAD di acquisizione: `545678713eb6e0c3c55358cd74886eaa513bb707`.

Evidenza finale esterna al repository:
`stark_evidence/er05_e3a/run_20261014_102759_audit_03/AUDIT.json`.
Ripetizione indipendente: `...audit_04`, seed 12345. **14 file di evidenza JSON/JSONL
byte-identici**, compresi report e tutti gli intervalli.
SHA256 AUDIT.json:
`1b181aba7f28b58b02b943b2132b7d9f24fffc739b5d9be1b82707e3d5f6e9be`.

## Integrità, provenienza e conteggi

- Manifest originale verificato prima/dopo: SHA256
  `f8f7b16a8a0c16132c483b9b9d7dc1e806d1a0334b74c809f73793653c5ce327`.
- 533055 frame raw, prefix receive contiguo, payload digest validi e source/transport
  stabili. Nessun frame identico nella finestra recente di 1024; nessun errore clock
  del contratto di receive; nessuna riga troncata.
- 544777 record normalizzati: 234858 book, 286390 ticker, 23511 trade, 16 stream
  event, un SESSION_START e un SESSION_END. Zero CLOCK_SAMPLE. Contatori e intervalli
  ricomputati coincidono con SUMMARY/session end; recorder senza loss/reject dichiarati.
- Zero duplicati **esatti dell'envelope completo**. I 103 fingerprint trade ripetuti
  restano osservazioni con molteplicità, non duplicati economici eliminabili.
- Nessun book normalizzato con nonce/top non associabili a un prefisso native già
  ricevuto. Tutti i 23511 trade normalizzati consumano una corrispondente osservazione
  raw già ricevuta; zero surplus raw e zero trade normalizzati non associabili.
- Python 3.14.7, SQLite 3.54.0, CCXT 4.5.78, protobuf 7.36.1, aiohttp 3.14.3.
  Versioni, class source pin e hash di acquisizione coincidono con l'intent.
  Owner Quote/OMS/Risk/Accounting/Paper e integrazione invariati a fine audit.

Raw e record normalizzati non sono formati uno-a-uno: watch restituisce copie di
stato e può coalescere push. I trade raw sono 8497 batch con 23511 elementi.
L'audit non trasforma la differenza tra numero di push e numero di snapshot registrati
in una perdita del feed. Il binding book riguarda nonce/top, non uguaglianza di ogni
livello della copia L2: questo limite resta esplicito.

## Continuità L2 tramite il solo owner originale

Quattro risposte REST depth `limit=2000`, una per simbolo. Seed validati con
`structure_reason`/`BookSupervisor`; cache selection e delta applicati con
`ValidatedMexc.handle_delta`, `apply_tail_delta` e bookside CCXT. Nessun reducer
alternativo. I frame precedenti al seed sono superati dal seed secondo il contratto
originale, non dichiarati perduti. Ogni book raggiunge ACTIVE dopo due push.

| Coppia | Frame depth | Superati dal seed | Applicati owned | Contigui dopo il primo | Nonce finale |
| --- | ---: | ---: | ---: | ---: | ---: |
| APR/USDT | 48961 | 31 | 48930 | 48929 | 2111141906 |
| PAID/USDT | 68907 | 28 | 68879 | 68878 | 334349249 |
| SMART/USDT | 47152 | 26 | 47126 | 47125 | 1018990374 |
| ETH/USDT | 71295 | 45 | 71250 | 71249 | 63640413814 |

Zero rifiuti owned per GAP, OVERLAP, BACKWARDS, struttura, crossed/locked.
Lineage e transport restano 1. Non risultano periodi INVALID del book.
Le finestre stale sotto sono censura di freschezza, non gap di versioni.

## Temporalità e causalità

Nessuna regressione per famiglia dei timestamp exchange, receive wall o receive
monotonic normalizzati. Receive ≤ enqueue ≤ writer dequeue verificato dal reader.
Il timestamp di disponibilità conservativo per l'analisi è writer dequeue: una
copia immutabile già costruita, senza assumere che l'exchange time sia tempo locale.

Lo scarto medio book `local_received_wall_clock_ms - exchange_timestamp_ms` è
circa −522 ms APR, −526 PAID, −525 SMART e −517 ETH. Non è latenza negativa:
è uno scarto fra domini clock non qualificati. Non viene corretto o usato per
decisioni exchange. L'assenza di regressioni locali non promuove clock_projection.

E2A non registra `decoded_at`, `applied_at`, `available_at`, disposition, admission
degli ID o prefix digest del driver causale. La decodifica rigorosa ETH esistente
accetta 149317 frame ETH e identifica 18314 trade nativi, conservando 2365 campi
opachi. Questo risultato non produce la prova causale mancante e non qualifica
gli altri tre simboli con un decoder frozen ETH-only.

## Metriche descrittive per coppia

Solo osservazioni locali ACTIVE, associate al prefisso raw, con book e ticker
entro la freschezza reference di 1000 ms. Profondità/imbalance sono medie sui book
osservati entro la banda registrata, non total depth o segnali predittivi.
Spread ponderato per tempo e intensità trade sono proxy locali. I trade/minuto
conservano ogni osservazione associabile, compresi fingerprint indistinguibili.

| Coppia | Spread ponderato, bps | Spread min–max, bps | Depth BID media, USDT | Depth ASK media, USDT | Imbalance notional medio | Trade osservati/min nei segmenti |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| APR/USDT | 90,7658 | 2,1104–347,4050 | 1931,58 | 2290,75 | −0,2671 | 7,2391 |
| PAID/USDT | 72,0423 | 2,0010–297,4445 | 1416,98 | 1718,08 | −0,1127 | 5,9806 |
| SMART/USDT | 43,9210 | 2,2274–204,7474 | 608,64 | 792,03 | −0,0039 | 32,2572 |
| ETH/USDT | 0,1152 | 0,0397–14,4508 | 2377581,19 | 2388038,63 | +0,0021 | 152,4845 |

Distribuzioni: istogrammi di spread con classi fissate ex ante in AUDIT.json,
conteggio snapshot e secondi di tenuta per classe. Sono presenti anche min/mean/max
di depth base/notional, level count e imbalance visibile; nessuna inferenza FIFO.

Persistenza di spread invariato, media/massimo in secondi: APR 0,5925/86,8660;
PAID 0,3583/163,6997; SMART 0,3005/34,9032; ETH 0,6284/35,3976.
Persistenza di depth notional BID/ASK invariata, media/massimo: APR 0,1609/6,4942;
PAID 0,1166/5,0991; SMART 0,1896/25,9943; ETH 0,1014/0,5549.
Sono misure dello stato visibile tenuto localmente, non durate certificate della venue.

## Finestre realmente ammesse e censura

| Coppia | Secondi locali ammessi | Secondi con 3 BID + 3 ASK dentro banda | Secondi censurati | Principali motivi |
| --- | ---: | ---: | ---: | --- |
| APR/USDT | 7028,488701 | 23,909025 | 177,844216 | Bootstrap/unobserved; book stale 173,609901 s |
| PAID/USDT | 7203,295337 | 1028,505197 | 2,900061 | Bootstrap/unobserved |
| SMART/USDT | 6742,690060 | 3502,709544 | 463,320946 | Bootstrap/unobserved; book stale 457,312774 s |
| ETH/USDT | 7201,127706 | 7201,127706 | 4,790458 | Bootstrap/unobserved |

Le durate usano l'intero prefisso normalizzato osservabile, includendo startup e
cleanup; non sono forzate alla finestra receive dichiarata di 7200,001535 s.
Il timestamp preciso del gate del collector non è un record nel bundle e non viene
inventato. Gli intervalli sono `[start_ns,end_ns)` monotonic, con reason di esclusione,
nei quattro file `intervals_SYMBOL_USDT.jsonl`.

Intersezione locale delle quattro coppie: **6573,4198096 s**, rappresentata in 3912
segmenti. La segmentazione cambia anche quando cambia la copertura reference:
segmenti contigui senza censura possono essere uniti per uso descrittivo.
Intersezione con tutte le sei distanze reference dentro banda: **1,7049313 s**:

1. `[11309685699500, 11310287725600)` — 0,6020261 s.
2. `[11310679615200, 11311782520400)` — 1,1029052 s.

Questi due intervalli qualificano soltanto copertura locale/di banda, **non replay**.
L'intersezione primo/ultimo evento delle tre famiglie è separatamente riportata come
envelope descrittivo: non prova trade continuity. I campioni health a 5000 ms mostrano
trade STALE 5565 volte APR, 5724 PAID, 4079 SMART e 151 ETH. Sono recency/silence;
non vengono interpretati come missing trade o usati per censurare book validi.

## Gate formale

Ogni controllo ha definizione, evidenza, accettazione e motivo di non valutabilità
nel campo `checks` del report JSON.

| Controllo | Stato | Cosa dimostra / limite |
| --- | --- | --- |
| Manifest, source pin e versioni | PASS | Identità dei file/componenti locali |
| Sessione, contatori, EOF | PASS | Quanto ricevuto/persistito, non tutti gli eventi venue |
| Wire receive prefix e clock locale | PASS | Sequenza locale e contratto receive, non exchange projection |
| Seed e catena L2 owned | PASS | Contiguità dei delta acquisiti rispetto al seed |
| Binding book nonce/top e multiset trade | PASS | Prefisso raw già ricevuto; zero non associati |
| Timing normalizzato e duplicati esatti | PASS | Envelope/tempi coerenti; zero cloni esatti |
| Copertura reference per l'intera finestra simultanea | FAIL | Solo 1,705 s con tutti i livelli dentro banda |
| Completezza feed/trade | NOT_EVALUABLE | Stati di acquisizione restano NOT_QUALIFIED |
| Clock projection | NOT_EVALUABLE | Zero ClockSample, nessuna qualification operativa approvata |
| Reader causale / identità trade normalizzata | NOT_EVALUABLE | Formato E2A incompatibile e ID non conservati |
| FIFO reale | NOT_EVALUABLE | Stato originale NOT_VALIDATED |

Non basta scegliere una finestra più corta: i blocker causali persistono anche nei
1,705 s con banda coperta. `qualified_stateful_replay_windows=[]` in entrambe le run.

## Compatibilità con ER05-C / ER05-D3 e prossimo passo

Reference invariata: 3 BID/3 ASK, k=2, step=2, 300 USDT/lato, capitale 1000 USDT
e base zero, inventory pooled. L'audit non autorizza ASK non finanziate. Quote,
OMS, Risk, Accounting e PaperExchange non vengono modificati o eseguiti sull'input.
Projected inventory guard rimane obbligatoria. Il futuro adapter deve scegliere
MAKER_ONLY_REJECT_CROSSED, latenze storiche esplicitamente ipotetiche 10/20/30/60 ms
e scenari maker fee 0/.001 separati, con taker .002 del protocollo storico.

`captured_events` richiede formato D1 causale ETH-only, massimo 256 MiB/200000 frame;
E2A ha circa 384 MiB/533055 frame e nessuno dei campi causali richiesti. Snapshot
normalizzati positivi entro banda non sono una sequenza completa di update/delete
da consegnare al matching degli ordini resting. Non si sintetizza un delta reducer
da differenze di snapshot e non si forza l'input nel reader frozen.

**ER05-E3B minimo:** preparare un adapter streaming source-backed ETH-only e fixture
di integrazione con gli owner esistenti, senza eseguire replay reale finché Clock/P/B
e disponibilità/identità causale non siano esplicitamente risolti. Se E2A non consente
di identificarli, preparare una nuova acquisizione con driver causale e clock già
owned, da autorizzare e avviare separatamente. Gli altri mercati richiedono anche
owner multisymbol esplicito e scelta delle finestre con banda sufficiente. Nessuna
promessa di fill reali o edge economico.

## Test e preservazione

29 fixture E3A superate con seed 0 e 12345. Regressioni pertinenti: 159 test + 75
subtest superati nella prima campagna (includeva le 28 fixture allora presenti).
Suite generale prima/dopo: 3467 test, gli stessi 2 FAIL e 6 ERROR storici; nomi e
traceback completi identici. Nessun negativo nuovo e nessun test frozen modificato.

Il modulo è tutto nuovo; nessun file esistente è stato modificato. Dataset e owner
sotto hash invariati. Le modifiche utente iniziali a market_universe_updated.py e
run_tests.py e le directory estranee sono preservate. Nessun commit, push, rete live,
autenticazione o aggiornamento di CCXT. Dettagli e tentativi non conclusivi in
TEST_RESULTS.md e IDENTITY_CONTRACT_ADDENDUM.md.
