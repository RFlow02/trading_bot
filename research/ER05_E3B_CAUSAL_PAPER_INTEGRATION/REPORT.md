# STARK — ER05-E3B-3: integrazione Paper causale completa

**Stage A PASS. Stage B PASS sotto il protocollo dichiarato. Decisione:
READY_FOR_E3B4_CONDITIONAL_DIAGNOSTIC.** La pipeline offline è implementata e
qualificata tecnicamente; clock fisico, completezza dei trade, FIFO, probabilità
di fill e redditività reale restano NOT_EVALUABLE. Nessun esperimento E3B-4,
acquisizione live, credenziale, ordine reale o tuning viene eseguito.

Baseline master `d22eb2ca1e056821c5417a6658509ba2066281c8`. La KAMA non viene
reintrodotta: la policy mid-price/spread, la ladder, i default e i reason code
rimangono quelli degli owner. L'autorizzazione dell'utente comprende commit/push.

## Implementazione e incompatibilità risolta

`driver.py` compone la decisione pubblica guardata del closed loop, il matcher
esistente e le API pubbliche di feedback/Accounting. `native.py` riusa la sorgente
market-agnostic e il reducer owned, con indice venue su disco e reader separato
per l'agente. `cli.py` esegue obbligatoriamente il gate sintetico, verifica il
bundle, congela il protocollo e completa tutte le finestre brevi prima delle estese.
Non esiste un secondo OMS, matcher, Risk, ledger per banda o strategia.

Il wrapper sincrono applica immediatamente il batch di feedback; il percorso
offline compone le sue API pubbliche inferiori per rispettare disponibilità
individuali. La projected inventory guard resta sempre attiva attraverso
`run_paper_decision_cycle`. Inventario pooled, capital snapshot comune, fee e
riserve rimangono degli owner; non si usa l'entrata storica unguarded.

L'unica modifica produttiva è il callback keyword opzionale
`PaperExchange.advance_to(..., on_event=None)`. AdvanceResult contieneva eventi
e risposte in due tuple piatte: mancava l'associazione univoca fill → print nei
batch con timestamp uguale. Il callback osserva l'evento e le sue risposte dopo
la mutazione owned, senza aggiungere DTO o modificare il risultato/default.
Non si deduce l'identità duplicando il matching. Quattro regressioni specifiche
verificano equivalenza del percorso default, due print nello stesso ms,
errore osservativo fail-stop e rifiuto puro di callback non callable.

Quote Engine, OMS, Risk, Accounting, Recovery, Pair Selector, decoder ETH frozen,
collector E2A e dossier precedenti sono byte-identici alla preflight. Il matching,
maker-only e il lifecycle di Paper non cambiano. La funzione opzionale aggiunge
solo osservazione; le modifiche utente preesistenti rimangono fuori dal commit.

Interfacce, formule, rounding, tie order, cap e semantica di fail-stop sono
descritti integralmente in [CONTRACT.md](CONTRACT.md). Il package ammette simboli
dinamici nel MarketUniverse verificato e un account per mercato; SYNTHX/BTC e
RENAMED/DAI con ID nativo opaque sono prove sintetiche. Non si dichiarano validati
tutti i mercati reali MEXC né si cambiano i filtri operativi del Pair Selector.

## Protocollo preregistrato

Il SHA256 del JSON originale è
`90aade2acea825d93cd8d8a80d3116cec8bd8d0926df428d2b23d616c1c93996`;
`results/PREREGISTRATION.json` ne registra il congelamento dopo il gate A e prima
del primo esito nativo. Non è cambiato dopo aver visto i risultati.

- Clock puntuale a frequenza unitaria; all'ancora locale originale del primo
  frame si assume exchange = pubblicazione iniziale + 1000 ms. **Finzione esplicita
  di scenario**, non offset misurato o identificato dai dati.
- Outbound 150 ms, feedback totale 500 ms, processing pubblico 5 ms, processing
  feedback 0, efficacia cancel 50 ms dopo l'arrivo. Nessun RTT/2, percentile o
  massimo empirico costruisce questi valori. Un conflitto con publication
  falsifica lo scenario senza aumentarne il ritardo.
- Finestre 15 s e 300 s, primo cutoff a +5 s, cadenza 1 s, kill finale e drain 2 s.
  Orizzonte clock 360 s. Cap espliciti: 500.000 eventi, 30.000 pending,
  20.000 risposte, 400 decisioni e 1.000.000 righe nel catalogo.
- Parametri della policy di controllo ER05-C: tre livelli, k/step 2 simmetrici,
  target 300 per lato, decay 1, skew strength 0, max base ratio .9; capitale
  iniziale solo quote 1000, base 0. Fee stress maker .001/taker .002 dichiarate,
  non commissioni private MEXC. Il Risk riusa la configurazione ER05-C/B3.

Sono parametri sintetici di controllo, senza pretesa di ottimalità. Il cohort
proviene soltanto dal bundle sigillato; nessun nome di quelle quattro coppie
limita il codice. Prezzo/lot/minimi derivano dai metadata archiviati.

## Stage A: riciclo e falsificazioni

La versione finale passa **51 test** con PYTHONHASHSEED 0 e 12345; 49 test
costituivano già il gate interno prima delle run native. Gli ultimi due aggiungono
fill completo che vince il cancel e barriera feedback sub-ms. Dopo le run è stata
anche completata l'esportazione forense di risposte pendenti/ledger owner in caso
di fallimento, verificata nel test duplicato; il percorso PASS non è cambiato.

Il test sigillato sintetico attraversa NativeSource → OwnedL2 → disponibilità →
Quote/Risk/OMS → Paper → feedback → Accounting, su due mercati non E2A. La collisione
SHARED_ID fra simboli non duplica o trasferisce inventario tra account.

La fixture di riciclo usa mid 100, top 98/102, BID 96/92/88 e ASK 104/108/112.
La quantità esterna ahead del BID 96 è .05: il print .07 produce soltanto .02
di fill; il successivo .10 produce .10. Il SELL 104 consuma prima .01 di coda
esterna e poi .01 dell'ASK pooled. Il print finale a 92 incontra prima il BID
migliore residente a 96: produce .10 a 96, rispettando la priorità frozen.

| Evento | Disponibile locale | Base prima → dopo | Quote prima → dopo | Costo medio dopo | Fee cumulative | P&L realizzato |
|---|---:|---|---|---|---|---|
| buy-partial-1 | 70 ms | 0 → 0.02 | 1000 → 998.078080 | 96.0960 | 0.001920 | 0 |
| buy-partial-2 | 75 ms | 0.02 → 0.12 | 998.078080 → 988.468480 | 96.0960 | 0.011520 | 0 |
| sell-partial | 140 ms | 0.12 → 0.11 | 988.468480 → 989.507440 | 96.0960 | 0.012560 | 0.078000 |
| buy-again | 210 ms | 0.11 → 0.21 | 989.507440 → 979.897840 | 96.0960 | 0.022160 | 0.078000 |

Il primo BUY esegue a 30 ms ed è disponibile a 70 ms; il secondo a 35/75 ms.
Alla decisione 40 ms il saldo base è ancora zero e non esistono ASK finanziabili.
Alla decisione 80 ms si finanziano le ASK con .12 base già contabilizzate. Il SELL
esegue a 100 ms, viene contabilizzato a 140 ms e la decisione 150 ms usa il nuovo
cash. Il successivo BUY esegue a 170 ms e aggiorna Accounting a 210 ms. Non c'è
vincolo BUY n → SELL n né un ledger per banda. Fill IDs unici, senza doppio addebito.

Sono coperti PLACE/KEEP/CANCEL/REPLACE, pending ACK e cancel, partial fill e
volume condiviso su più livelli, queue UNKNOWN senza at-price fill, arrivi
maker incrociati, cancel prima/allo/dopo effective e fill completo vincente,
Risk stale/kill/latch, projected cap, riserve con fee e capitale insufficiente.
Le falsificazioni includono prefix/futuro, clock expiry, lineage/scenario diversi,
fill anticipati, cancel prima della richiesta, feedback prima di publication,
ID duplicati, doppia Accounting e cap senza eviction silenziosa.

Il feedback non aspetta il prossimo tick decisionale: la barriera 71 ms viene
verificata direttamente e con una successiva decisione a 1000 ms; un altro test
controlla esattamente 70 ms + 123 ns. Non si assume che una latenza inferiore
debba migliorare P&L; non si produce alcuna comparazione economica di latenze.

## Stage B: evidenza E2A e risultati

Input read-only `stark_evidence/er05_e2a/run_20261014_102759`; manifest
`f8f7b16a8a0c16132c483b9b9d7dc1e806d1a0334b74c809f73793653c5ce327`.
Verifica dell'intero bundle e delle fonti pinned, scan di **533.055 frame e 23.511
trade IDs**, senza duplicati/conflitti. Il catalogo per l'orizzonte contiene
187.782 eventi e 761 trade catturati; quattro inizializzazioni ACTIVE.
139 depth frame precedono l'emissione ACTIVE e non diventano eventi del matcher.
Il bootstrap non viene anticipato o reinterpretato come una ricostruzione L3.

| Mercato | Finestra | Decisioni | Fill Paper | Oracle | Lag aggiunto | Cutoff censurati |
|---|---:|---:|---:|---|---:|---:|
| APR/USDT | 15 s | 11 | 0 | PASS | 0 ns | 0 |
| PAID/USDT | 15 s | 11 | 0 | PASS | 0 ns | 0 |
| SMART/USDT | 15 s | 9 | 0 | PASS | 0 ns | 2 |
| ETH/USDT | 15 s | 10 | 0 | PASS | 0 ns | 1 |
| APR/USDT | 300 s | 296 | 0 | PASS | 0 ns | 0 |
| PAID/USDT | 300 s | 296 | 0 | PASS | 0 ns | 0 |
| SMART/USDT | 300 s | 294 | 0 | PASS | 0 ns | 2 |
| ETH/USDT | 300 s | 295 | 81 | PASS | 0 ns | 1 |

La finestra ETH estesa esercita **41 BUY e 40 SELL**, 81 fill collegati a **47
trade IDs originali**. Tutti gli ordini riempiti hanno assessment PASSIVE nel
modello; le quantità aggregate per print non superano il suo volume. Coda/FIFO
reale restano ignote. All'ultimo drain restano .08101 ETH e 790.3018213371 quote:
inventario residuo, non liquidato o trasferito fittiziamente. Costo e fee sono
gli output del modello stress, non una valutazione di redditività.

APR, PAID e SMART non producono fill in queste finestre: il riciclo su trade
nativi di questi tre mercati è **NOT_EVALUABLE**, pur essendo completo il routing
e la gestione delle notifiche. Non si cambiano matching o parametri per crearli.
ETH è BOOTSTRAPPING al primo cutoff di +5 s, censurato in entrambe le finestre.
Nell'estesa il Risk applica STALE_DEPTH in 6 decisioni APR e 17 SMART; il ticker
non cambia quella semantica. ETH registra 11 REJECT_BURST; i rifiuti maker e il
cooldown restano attivi, senza aggirarli per ottenere esecuzioni.

Tutte le finestre mantengono zero feedback pendente e zero eventi ordine al
termine del drain. La fine dell'archivio, il range finito del seed, il proxy depth
e l'assenza di prove di completezza rimangono limiti espliciti; fuori dalle finestre
non viene eseguito il replay economico delle due ore. Non si sceglie un vincitore.

Le otto tracce gzip e i JSON di qualificazione sono **byte-identici fra processi
con hash seed 0 e 12345**. Gli hash canonici, l'audit indipendente del volume,
causalità, passività e feedback sono in results; SQLite e dataset voluminosi non
sono committati. Le durate host e i log pytest non appartengono al determinismo.

## Matrice di qualificazione

| Proprietà | Stato | Evidenza/limite |
|---|---|---|
| Pipeline completa, public owner API e projected guard | PASS | Sintetici sigillati + 8 run native per processo |
| Prefix independence e nessun input futuro | PASS | Metamorfismi, gate ns e audit dei cutoff |
| Arrivi/cancel/feedback condizionali causali | PASS | Binding, rounding, publication gate, tie tests |
| Maker-only crossing reject | PASS | Test + assessment di tutti gli 81 fill nativi |
| Volume condiviso, partial/cancel race e riserve | PASS | Owner invariati, sintetici e audit dei print |
| Accounting/cash/base/fee e idempotenza | PASS | Oracle indipendente; divisione Decimal documentata |
| Riciclo nativo ETH | PASS | 41 BUY/40 SELL nel modello dichiarato |
| Riciclo nativo APR/PAID/SMART nella finestra | NOT_EVALUABLE | Nessun fill osservato dal modello |
| Disponibilità ETH al primo cutoff | NOT_EVALUABLE | BOOTSTRAPPING, nessuna quotazione |
| Lag feedback aggiunto dallo scheduler | PASS | Zero ns; test a cadenza lunga e sub-ms |
| Determinismo cross-process/native | PASS | Tutte le tracce e i JSON byte-identici |
| Nuove regressioni | PASS | 428 regressioni + suite generale confrontata |
| Suite generale interamente verde | FAIL | Restano 2 FAIL e 6 ERROR storici |
| Modello m/P originario come garanzia | FAIL | Falsificato nella fase precedente, non utilizzato |
| Clock/latenze/availability fisici MEXC | NOT_EVALUABLE | Ipotesi esplicite, nessuna ancora bilaterale osservata |
| Completezza trade, depth execution e FIFO | NOT_EVALUABLE | Nessuna sequenza trade/L3 o feedback privato |
| Tutti gli altri mercati MEXC empiricamente validati | NOT_EVALUABLE | Solo architettura generale e fixture sintetiche |
| Probabilità reali di fill/redditività | NOT_EVALUABLE | Fuori perimetro, singola cattura e matcher condizionale |

## Regressioni, preservazione e decisione

**51/51 test finali per entrambi i seed; 428 test e 28 subtest pertinenti PASS.**
La suite generale esegue **3.467 test**, con **2 FAIL e 6 ERROR**. Nomi e traceback
completi degli otto negativi sono identici alla baseline di generalizzazione:
zero negativi aggiunti, rimossi o cambiati. Non si indebolisce alcun test esistente.
Le invocazioni, output completi e confronto sono in `results/VALIDATION.json`,
`SUITE_COMPARISON.json` e `full_seed0.log`.

La preflight confronta 26.742 file preesistenti nei quattro repository:
solo `paper_execution/paper_files/paper_exchange.py` è modificato; archivio E2A,
frozen decoder e risultati storici sono preservati. Le modifiche utente a
`run_tests.py`, al market universe e le directory non tracciate non sono incluse.

Il solo gap di interfaccia dimostrato era l'attribuzione risposte/evento nei batch;
è risolto dal callback minimo. Non è stato dimostrato un gap economico da riparare
negli owner. Mancanza di clock fisico bilaterale, completezza trade e FIFO sono
limiti di evidenza; il proxy temporale depth e il trade-through sono assunzioni,
non difetti corretti silenziosamente.

**READY_FOR_E3B4_CONDITIONAL_DIAGNOSTIC:** si può procedere separatamente con un
protocollo preregistrato di diagnostica economica condizionale, mantenendo censura
e unknowns. Questa fase non autorizza o dimostra esecuzioni reali, non ottimizza
la strategia e non esegue lo studio comparativo E3B-4. Comandi manuali e arresto
sono in [REPRODUCE.md](REPRODUCE.md).
