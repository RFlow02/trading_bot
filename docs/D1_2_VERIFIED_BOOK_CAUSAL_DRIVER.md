# D1.2 — Verified Book Bootstrap & Minimal Causal Driver

10 ottobre 2026. Repository RFlow02/trading_bot, master.
Baseline D1.1: `92b353ee31053b2c43aef7fab02853e7772aa3a6`.

**Risultato non-frozen pronto per revisione tecnica. Nessun commit D1.2.
D1 end-to-end non è completa. Health/Integration e Clock/Recovery restano
blocker; il driver dichiara `paper_qualified = False`. Nessun ordine, credenziale
privata, strategia nuova o collegamento operativo a Paper.**

## Baseline e perimetro

HEAD e master sono quelli attesi. Le modifiche utente a
`pair_selection/selector_files/market_universe_updated.py` e `run_tests.py`
sono preservate e non appartengono alla consegna. Il controllo finale confronta
178 file protetti, inclusi i due file utente, e tutti i 15 file Git hooks.
OMS, PaperExchange, Accounting, Risk, Integration, Recovery, common, QuoteEngine
e replay non vengono modificati. CCXT 4.5.78 e i tre pin baseline rimangono invariati; due pin di metodo sono aggiunti nel solo driver D1.2.
Il decoder D1.0/D1.1 e le sue regole Protobuf non sono cambiati.

Nuovi file previsti, tutti non-frozen:

| File | Consumatore e responsabilità |
| --- | --- |
| `market_data/market_files/mexc_causal_driver.py` | Driver ETH singolo; receipt → validazione → dispatch nativo → output FIFO. |
| `market_data/market_tests/test_mexc_causal_driver.py` | 55 test: 47 sul book CCXT effettivo e 8 sui due pin upstream. |
| `research/run_mexc_causal_probe.py` | Probe pubblico opt-in A/B o driver, bounded e senza Paper. |
| `research/mexc_causal_replay.py` | Replay delle evidenze del probe attraverso lo stesso driver e reducer nativo. |
| `research/research_tests/test_mexc_causal_replay.py` | 8 test di replay, integrità, limiti e percorsi di output. |
| `research/run_mexc_causal_stress.py` | Esperimento offline fisso con fixture wire sintetiche già testate. |
| `docs/D1_2_VERIFIED_BOOK_CAUSAL_DRIVER.md` | Questo report e criteri per il successivo collegamento. |

Non si includono catture, JSON runtime, log, nuove fixture binarie o patch
frozen. Le fixture dei test sono generate in memoria; quelle di replay vivono
solo in directory temporanee.

## A/B: bootstrap dimostrato

A usa ValidatedMexc originale; B usa FrameTapMexc. Entrambi:
`newUpdates=True`, `enableRateLimit=True`, `timeout=10000`, ETH/USDT spot,
100ms, watch book/trades, sessione e Client nuovi, caricamento mercati <=15s,
finestra acquisizione <=30s, ACTIVE richiesto per 8s, close <=5s.
La telemetria non cambia file o classi CCXT: wrapper equivalenti di istanza
registrano HTTP, snapshot, callback, delta e transizioni.

Campagna alternata eseguita con il probe consegnabile:

| Prova | ACTIVE, s | Snapshot totale, ms | HTTP depth, ms | Prima di HTTP, ms | Binary | Delta applicati |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A0 | 8,0065 | 5254,7691 | 250,0159 | 5000,0054 | 167 | 82 |
| B1 | 8,0040 | 5253,1051 | 246,3944 | 5001,8597 | 167 | 85 |
| A2 | 8,0134 | 5528,5986 | 530,1449 | 4992,6112 | 170 | 87 |
| B3 | 8,0028 | 5957,0050 | 953,6547 | 4997,8260 | 170 | 86 |

Tutte: snapshot ricevuto di 2000 bid/2000 ask, seed lineage=1 e generation=1,
BOOTSTRAPPING → VALIDATING → ACTIVE, un bootstrap e nessun reseed,
FIRST_OBSERVATION seguito soltanto da CONTIGUOUS, zero snapshot error,
transport sano prima della chiusura, watch task cancellati/terminati,
bootstrap task=0 e nessun task orfano.

Nonce seed A0/B1/A2/B3: 63467738715 / 63467743218 / 63467748093 /
63467756415. Indice iniziale selezionato nella cache: 77 / 73 / 74 / 78.
Gli intervalli completi head/tail, nonce prima/dopo, clock seed/applicazione e
snapshot normalizzati sono nelle evidenze esterne, non nei dati versionati.

Una prima campagna A/B precedente, anch'essa con quattro sessioni nuove, ha
confermato ACTIVE 8,0079–8,0173s e snapshot 5268,3402–5685,6441ms.
Un tentativo preliminare è escluso dal campione: il writer diagnostico aveva
chiavi tuple non serializzabili. Non è classificato come failure del feed;
il writer ora serializza prima di creare il file. Nessuna cattura è entrata in Git.

### Causa dell'attesa e limiti dell'attribuzione

Il codice installato carica di default anche i mercati swap: exchangeInfo
costo=25, contract/detail costo=100, rateLimit=50ms, refill=0,02 token/ms.
Il leaky bucket conserva circa -100 token dopo load_markets e ricarica durante
l'attesa del successivo throttle. Il probe registra la richiesta depth costo=3
che attende circa 5s prima che HTTP inizi. Nelle prime due sessioni driver:
5001,2956ms e 4995,5002ms **misurati nel throttle**, HTTP escluso.

Questo spiega la scarsa compatibilità del timeout totale D1.1 di 5s con il
client baseline corrente. Non prova retroattivamente che ogni vecchio timeout
avesse la stessa causa: quelle prove non misuravano il throttle. Non è emersa
una necessità di cambiare default, rate limit, maxRetries o validazione.
La differenza di 700ms nel secondo B è principalmente HTTP, non evidenza
di overhead del tap.

### Costo osservato del tap

La durata media del callback completo A0/B1/A2/B3 è
1,1270 / 1,0173 / 1,0496 / 1,0220ms: comprende il lavoro del book e messaggi
di controllo, in mercati diversi nel tempo. Non è una stima causale precisa
dell'overhead e non significa che il tap acceleri o sia a costo zero.

La sola capture nella FIFO, misurata separatamente in B, ha mediana
8,70 / 8,65µs, p95 12,70 / 12,30µs e massimo 18,60 / 13,80µs. Questo esclude
il campionamento iniziale del clock e altre verifiche del callback.
Le finestre ACTIVE reali, continuità e shutdown sostengono compatibilità nel
perimetro provato; non una garanzia di innocuità su qualunque carico.

## Contratto minimo del driver

`MexcCausalDriver` estende FrameTapMexc. `CausalFrame` è l'unico nuovo DTO di
produzione, frozen. Il probe e il replay sono i consumatori concreti; nessuna
interfaccia generica di streaming, nessun background owner aggiuntivo.

Un solo Client/connection condiviso riceve book e trade. FrameTap acquisisce
clock mono/wall/mono prima del decoder CCXT. Il driver drena la receipt
immediatamente nel punto `decode_proto_msg`; source/generation/sequence/raw
devono corrispondere. Non riceve batch watch_trades come originale wire.
L'esclusiva ownership della FIFO è una precondizione: una cattura già iniziata
non è adottabile, neanche se drenata.

Il decoder isolato e ogni exact_float richiesto precedono la mutazione nativa.
Una batch di trade valida viene deduplicata atomicamente per ID e confrontata
per prezzo/quantità Decimal, side, event time e campi opachi del singolo deal.
Identità duplicate restano nelle osservazioni raw; gli indici accettati le
escludono dagli effetti futuri. Una diversa forma decimale numericamente
equivalente non crea un conflitto, ma il raw hash resta diverso.
Tag 6 opaco non è mai una versione o watermark.
La policy conservativa include i campi opachi del deal nella sua identità:
lo stesso trade ID con tag 6 diverso produce `TRADE_ID_CONFLICT`, prima della
mutazione della cache trade CCXT. Il feed rimane terminale, senza output
utilizzabile per quel frame o per input successivi; il prefisso finalizzato
rimane invariato. Il test `test_conflicting_opaque_trade_field_is_not_deduped`
e il checkpoint offline lo confermano. Il significato del tag resta ignoto:
non si allenta questa policy senza evidenze aggiuntive. Nessuna regola del
decoder Protobuf o della deduplicazione viene modificata nel checkpoint.

Per depth, i campi normalizzati CCXT vengono confrontati con il wire prima del
dispatch. Le versioni sono confrontate come interi nativi, senza rifiutare
numeri con zeri iniziali già ammessi dal decoder. La stessa identità del dict
nativo lega receipt, cache e handle_delta; al seed ogni range non superseded
deve essere presente nella cache selezionata, senza perdite interne nascoste.
Il loader esistente possiede REST/seed; il driver osserva il punto dopo
`stored.reset(snapshot)`, senza fare un'altra richiesta o costruire un book.

Output, rigorosamente per sequence locale:

- `APPLIED`: range raw applicato al solo book CCXT; nonce e livelli toccati
  verificati contro lo stato effettivo, compreso zero esplicito.
- `SUPERSEDED_BY_SNAPSHOT`: range con tail <= seed nonce, mantenuto come raw,
  ma non applicato di nuovo né trasformato in cancellazioni.
- `OBSERVED`: trade/BBO validati, con accepted_trade_indices e timestamp propri.

Una depth in attesa di seed trattiene anche gli output successivi: nessun
riordinamento retroattivo per event time. La pubblicazione FIFO conserva tutti
i frame validi, anche quelli superseded o trade duplicati, senza eviction.

`CausalFrame` contiene receipt originale, envelope immutabile, decoded_at,
applied_at opzionale, available_at, disposition, indici trade accettati,
nonce/state alla rispettiva osservazione/applicazione e digest del prefisso.
available_at è la finalizzazione nella FIFO, non il momento di una decisione.
Il probe registra separatamente consumer_observed_at al dequeue. Un output
BOOTSTRAPPING/VALIDATING non certifica un mercato quotabile.

Il book esportato da watch_order_book resta quello corrente e mutabile del
client. **Non è un book storico as-of di una receipt vecchia.** Il futuro owner
dovrà fissare il cutoff e leggere coerentemente quello stato prima di nuove
mutazioni. Nessuno snapshot ritagliato suggerisce cancellazioni fuori banda.
Il contratto vieta al futuro consumer di attribuire quel riferimento a un
istante storico. Il checkpoint mostra lo stesso oggetto book passare da nonce
105 a 107 mentre la precedente evidenza `CausalFrame` mantiene nonce 105:
l'immutabilità dell'evidenza non rende immutabile il book e non ne conserva
i livelli storici. D1.2 non implementa una barriera che impedisca a un caller
di usare impropriamente il riferimento; cutoff/lettura coerente dovranno essere
verificati nell'integrazione del consumer.

### Limiti e invalidazione

Default: FIFO tap e budget totale pending+output 512 frame/8MiB raw,
1MiB/frame; decoder 4096 item/frame; ledger 10.000 ID e 8MiB di contenuto
contabilizzato con allowance fissa; book 8192 livelli/lato. Nessuna eviction
dei trade ID: a esaurimento occorre terminare la sessione. I consumer che
ricevono pop_event devono imporre il proprio limite di retention.
Il limite di 10.000 ID distinti è intenzionale per le attuali sessioni brevi
e supervisionate: un batch che aggiungerebbe ID oltre il limite viene
rifiutato atomicamente con `TRADE_ID_CAPACITY_EXCEEDED`, senza eviction.
I duplicati identici non consumano nuovi ID; il budget byte può saturarsi
prima del limite count. Non esistono TTL, rollover o reset automatico del
ledger. La durata realizzabile dipende dal tasso di nuovi ID, non è garantita.
Un nuovo lifecycle di sessione non viene implementato in questo checkpoint.
Lifecycle operativo e clock qualificato restano blocker per l'integrazione
Paper, ma non sono prerequisiti per accettare il perimetro non-frozen D1.2.

La memoria Python reale non coincide con i byte raw/contabilizzati. I limiti
di count, dimensione e campi del decoder pongono un limite anche agli oggetti
decodificati. Le collezioni baseline restano bounded come nel client pinned;
le entry temporali delle depth superseded sono rimosse dal driver. Il controllo
book può rilevare l'eccesso dopo una singola mutazione nativa bounded dal batch:
il book viene invalidato prima di pubblicare quel delta, senza cropping.

Il client WS conserva il limite baseline 10MiB a monte del tap; 1MiB opera
dopo reassembly/allocazione del messaggio. Il driver non dichiara un tetto
all'RSS dell'intero processo né una garanzia di assenza di perdite di rete.

Raw loss/binding mismatch, legacy JSON market data non acquisita, overflow,
decode/float failure, conflitto o saturazione ID, gap/overlap/backwards,
divergenza native/raw/book, regressione wall/mono o incoerenza oltre la
tolleranza diagnostica, transport replacement/reconnect e reseed invalidano
esplicitamente il feed. Si preserva il prefisso finalizzato drenabile, non si
riabilita la sessione. Il controllo della physical connection avviene anche
quando termina l'attesa REST, prima di finalizzare la cache.

Close cancella/attende i bootstrap e chiude il client; late callback non
mutano il book. Una suffix ancora non finalizzata produce failure
UNRESOLVED_RECEIPTS_ON_CLOSE e un contatore esplicito, poi viene liberata.
L'output valido resta drenabile. Il probe cancella anche i propri watch task;
su consumer/writer capacity failure marca errore e conserva la chiusura.

## Prove live del driver e clock

Due sessioni della versione finale prima della strumentazione di dequeue:
178/171 binary originali, 161/160 depth, 68/37 deal, tutti decoded e finalizzati,
zero conflitti/rifiuti. ACTIVE 8,0159/8,0132s; un seed, 85 delta applicati
ciascuna, backlog massimo 91/85 frame e 58.910/38.875 byte raw. Close pulito,
buffer/backlog/byte finali=0, nessun task orfano. Ogni depth applicata supera
il confronto con il book effettivo, non un reducer sintetico parallelo.

Receive→decode mediana 0,3594/0,3140ms, p95 0,8799/0,5343ms, massimo
14,8587/0,7414ms. Include il decoder indipendente e la normalizzazione CCXT.
Receive→available massimo 8052,9584/7956,7598ms: attesa iniziale di 25 push,
bootstrap/throttle, lavoro sul seed e attesa del prefisso incidono assai più
del solo decoding. Confrontare soltanto sendTime e receive nasconderebbe
questa indisponibilità locale durante il bootstrap.

Il clock receipt conserva nanosecondi wall e bracket monotonic; l'envelope
conserva event time del deal, sendTime publication, createTime wrapper e
lastOrderCreateTime depth quando presente. Questi timestamp non sono fusi.
Tolleranza wall/mono di 5ms: monitor diagnostico, **non bound certificato**.
Publication/event time regressivi restano in ordine di receive e contati;
non esiste una frontier Paper da riaprire o un limite di lateness garantito.

Nell'ultima coppia, sendTime − trade event time è 4–91ms su 23 deal e
87–91ms su 33 deal, mediana 90ms in entrambe. È una differenza tra timestamp
exchange osservati, coerente con batching, non un bound futuro né latenza
one-way. Rimane distinta dal receive wall − publication descritto sotto.

Receive wall − publication è 176,0891–192,8552ms in queste due prove. È una
differenza osservata che mescola clock offset e trasporto/scheduling, non
latenza one-way e non publication delay. Il lastOrderCreateTime non prova
la completezza temporale dei trade. I percentili non qualificano limiti futuri.

Le due prove della versione di consegna con dequeue strumentato confermano
169/171 frame finalizzati e consumati, 87/85 delta applicati, ACTIVE
8,0184/8,0006s e close senza task orfani o suffix irrisolta. Backlog massimo
86/86 frame, 44.876/57.119 byte raw. Ricezione→available massimo
8289,8486/7962,8868ms; la successiva lettura del consumer ha mediana
13,8715/11,3404ms, p95 17,2073/16,4451ms e massimo 21,9557/21,1640ms.
Quest'ultimo intervallo comprende il polling 10ms del probe e scheduling,
non trasporto di rete. Un futuro cutoff deve essere fissato dal consumer
effettivo, non dalla sola receipt o dal sendTime.

Entrambe riprodotte offline con digest identico:
`390e85b3a0b5a7ecbd17ef8fc658a86c948f713dfefc5729ae50f33b0ad6c281`
e `82f691e05469dd64c708929b1e7ae8fbe8ca0cf91b1e357336f6a24e24898008`.

L'ultima coppia è stata eseguita sulla versione di review precedente ai due pin, dopo il
controllo di perdita interna della cache: 171/170 frame e 23/33 deal,
161 depth per sessione, 83/87 applicati, ACTIVE 8,0054/8,0005s,
snapshot 5515,6400/5549,8628ms. Backlog massimo 88/86, 41.378/62.540 byte;
zero suffix irrisolta e task orfani. Receive→available massimo
8019,2273/8053,5845ms; finalizzazione→consumer mediana 6,8349/14,8564ms
e massimo 18,7622/18,5748ms. Il polling resta una parte di quest'ultima misura.
Digest replay della versione esatta, entrambi identici al live:
`f9b7c4726026c8fd7b79e9293fb79ce6292698b255c5b141a6bb5b31040c1029`
e `8be4c55a9181f7deaf9d62a2911fe539315edcb0001d21ecdf5360da7c490e9f`.

### Proposta quantitativa per una futura frontier — NON OPERATIVA

Solo con un clock qualificato [L(t),U(t)], scadenza/drift/jump controllati,
un cutoff locale D e budget B verificato, valutare F <= floor(L(D)) − P.
P deve essere una policy di ritardo/completeness qualificata; oggi manca.
La compensazione futura ai ritardi deve essere
delta=max(0,ceil(U(D+B))−F), aggiunta **una sola volta**. Nessuna implementazione
Paper di queste formule viene introdotta in D1.2.

Esempio esclusivamente ipotetico: L(D)=99.900ms, U(D)=100.200ms,
B=20ms, P=1000ms e crescita coerente del bound porterebbero a F=98.900ms
e delta=1320ms. Né l'intervallo 300ms, né B=20ms, né P=1000ms sono garanzie
empiriche di questa consegna. Gli ~8s di bootstrap impediscono di usare gli
eventi in attesa come dati tempestivi: il futuro profilo deve tenere staging
e ammissione Paper chiusi durante bootstrap/drain e qualificare il cutoff
prima di aprire una nuova sessione.

Una misura endpoint server-time può costruire un intervallo assumendo che il
timestamp server sia generato entro la finestra richiesta/risposta, con
quantizzazione nota. Non identifica separatamente offset e one-way delay;
non certifica il drift futuro o una lateness massima del mercato.
Eventi nuovi <= frontier chiusa richiederanno quarantena, non rewind.
Senza tali qualifiche non si calcola una frontier permissiva di fallback.

## Test, replay e memoria

134/134 test specifici: 71 invariati D1.0/D1.1 + 63 D1.2, 18,890s.
Otto dei 63 test D1.2 coprono i due nuovi source pin; tutti PASS.
I 25 test specifici decoder D1.0 rimangono inclusi e PASS.

I 47 test funzionali driver, più 8 test di source pin, coprono bootstrap successo/failure/snapshot dietro cache/
cache tutta coperta; gap/duplicati/out-of-order depth; reconnect durante
bootstrap, attesa REST e streaming; trade duplicati intra/interbatch,
conflitti noti/opachi, ID mancanti, saturazione count/byte; consumer lento,
raw loss/binding/sequence, JSON legacy; clock regressivo nel receive e nel
processing, dati exchange tardivi; decoding dopo un prefisso valido;
fidelity raw vs normalizzazione e book effettivo, zero e assenza senza
deletion; book capacity, receipt non owned, close/cancel task/late callback;
immutabilità del prefisso, digest stabile e nessun fallback Paper.

Il replay usa il seed normalizzato registrato e il preciso punto di seed
osservato, sostituendo solo I/O e clock CPU. Le receipt originali mantengono
source/generation/sequence/frame/receive clock; la cache, validazione e il
reducer sono quelli reali pinned. Il timer bootstrap viene disabilitato in
offline per eseguire il seed registrato, non un secondo seed automatico.
Tutte le otto sessioni driver iniziali/finali/consegnabili/review sono state riprodotte
offline con digest semantico identico, stato ACTIVE e stesso nonce finale.

Il digest include source, generation, sequence, raw hash, disposition,
accepted trade indices, nonce e state. Esclude i clock CPU: dimostra replay
semantico, **non** identità delle latenze, seal anti-tampering o replay degli
owner Paper. Path escape, size/count cap, raw hash, sequence/provenance e
digest mismatch sono testati fail-closed. Non è una journal authority.

Stress consegnabile: 2048 frame trade sintetici, burst da 32 prima del
consumer, cap 64, book già ACTIVE. 0,7546s, circa 2714,2 frame/s;
callback mediana 0,3130ms, p95 0,3777ms, max 1,3842ms con tracemalloc attivo.
Backlog massimo 32, 3350 byte raw; dopo drain 0/0. Memoria tracciata
incrementale picco 2.720.707 byte e ledger contabilizzato 1.098.816 byte.
La traccia parte dopo import/seed: non misura tutta la memoria del processo.
Consumer fermo: prefisso 1..64 preservato, frame 65 rifiutato con
CAUSAL_BACKLOG_CAPACITY_EXCEEDED, nessuna eviction o prosecuzione.

RSS dei primi due probe driver: 174,54/192,28MB decimali circa; delle due
prove finali prima del dequeue: 176,2/191,0MB circa. Include import, protobuf,
mercati e librerie native; campioni sequenziali nello stesso processo non
isolano causalmente la memoria del tap. Il test di burst è locale, trade
singoli: non garantisce throughput su batch da 4096 item, lunga durata,
rete congestionata o tutti i lati del book a capacità massima.

Runner completo dopo i due pin: **3152 test in 268,370s,
3144 PASS, 2 FAIL e 6 ERROR**. Il runner nel complesso rimane FAIL.
Confronto D1.1: 3089 test, 3081 PASS, gli stessi 2 FAIL e 6 ERROR;
63 test nuovi rispetto a D1.1, tutti PASS, nessun negativo nuovo.
Rispetto alla precedente review D1.2: otto nuovi test, tutti PASS. Confrontate le identità
di ciascun test negativo, non soltanto i totali.

Sei ERROR Research invariati:

- test_campaign_bookkeeping_frozen_stagger_fresh_instances_and_round_one_stop
- test_failed_trials_retained_without_replacement_exactly_two_rounds
- test_round_rule_rejects_insufficient_clean_and_empty_closure_denominator
- test_round_rule_does_not_hide_correctness_in_unaligned_clean_input_trial
- test_repeated_deep_error_has_precedence_over_coverage_evidence
- test_smoke_runs_exactly_two_fresh_instances_not_evidence

Due FAIL Research invariati:

- test_source_pins_checked_before_exchange_factory
- test_config_rejects_changed_source_and_hidden_snapshot_retries

La causa resta `environment differs from frozen pin` nell'ambiente Windows;
nei due FAIL questa guardia precede il rifiuto successivo atteso. I tre source
pin dell'adapter CCXT passano: sono controlli distinti dal pin ambientale di
quelle suite Research. Nessun test è eliminato, indebolito, skippato o corretto
per rendere verde il runner. Insiemi dei negativi, log e hash nel manifest
esterno rendono riproducibile il confronto.

## Boundary frozen e criteri Paper

Due proposte esatte rimangono esterne al repository e **non applicate**:

- Health/Integration: quattro file, forwarding validato di HealthInputs,
  None mantiene NOT_WIRED; SHA256
  `d3dbde0abc4f9e1d61d0430470957c1e06961e382e243c51868b7231454c1010`.
- RecoveryCoordinator: sola negazione della nuova sorgente pubblica alle
  entry point owned, prima di INITIALIZING/RUNNING. None mantiene il percorso
  offline; qualunque public_feed viene rifiutato, anche con un flag alterato.
  SHA256 `3f8e0a0e2d91a9aac366b2cf00eddd38586b8e3e7607ff5a422ecca3144dbd69`.
  È una proposta di confine da rivedere, non un profilo live abilitante.

Parsing e git apply --check di entrambi: PASS; test comportamentali patch:
NOT TESTED, perché non applicate. Invarianti e test richiesti sono nella
proposta separata D1_2_FROZEN_BOUNDARY_AND_TESTS.md.

Il vero diff Clock/Recovery abilitante rimane **BLOCKED**: non si allentano
le uguaglianze offline fresh_session.py senza bound qualificato e owner/seal.
Richiederà almeno fresh_session.py, recovery_coordinator.py e state_bridge.py
con binding del cutoff/batch, START versionato, budget e journal dei quattro
COMMIT, preservando START v1, CPv2, HALTED e ownership. La patch di sola
negazione proposta non sostituisce quel lavoro e può essere respinta in review
senza impedire l'uso non-frozen del probe.

Prima di autorizzare il successivo collegamento Paper servono: acceptance
architetturale ChatGPT e review indipendente Claude; bound clock qualificato
e freshness reale di tutte le fonti Health; policy lateness/completeness e
cutoff di availability; ammissione/coverage book as-of verificata; source e
range/hash legati a seal durabile; diff frozen abilitanti esatti approvati;
test con QuoteEngine/Risk/OMS/Paper/Accounting e SQLite reali ai quattro
COMMIT/crash window, owner digest replay, pending cancel e stop/quarantena.
Nessuno di questi requisiti è sostituito dal solo ACTIVE osservato.

## Checkpoint 6: due pin upstream autorizzati

Il finding MRO è stato accettato dall'utente. La correzione è limitata a due
pin di metodo nel solo `mexc_causal_driver.py`; `ValidatedMexc`, CCXT installato,
i tre pin baseline e CCXT 4.5.78 restano invariati.

| Target upstream risolto da super() | Proprietario effettivo | SHA256 del corpo sorgente |
| --- | --- | --- |
| decode_proto_msg | ccxt.async_support.base.exchange.BaseExchange | bcbb56c917d965d9d50a63e7e4df85ed9476d36a2e8280602bd9cf22e9618486 |
| handle_deltas | ccxt.base.exchange.BaseExchange | 5350eeaa370f28f3a8bf9a65051a3bb5619b7308bfa2e65af8cb8f9e975bbb1b |

Il driver mantiene i propri override e i richiami `super()` originali.
FrameTapMexc e ValidatedMexc non introducono override per i due metodi.
Il pin `exchange` baseline è quello della classe asincrona Exchange, non
della sua BaseExchange; i due pin aggiuntivi colmano esattamente il gap
autorizzato, senza aggiungere il pin dell'intera classe sincrona.

`_verify_upstream_methods()` è la prima istruzione del costruttore, prima
della costruzione del parent client e di qualsiasi ricezione o mutazione del
mercato. Per ogni metodo verifica il primo proprietario nella MRO dopo
MexcCausalDriver: identità della classe e nome qualificato atteso. Verifica
quindi che l'entry nel dizionario del proprietario sia la funzione originale
acquisita all'import, e che il metodo effettivamente risolto da super() abbia
quella funzione e sia legato alla stessa istanza. Controlla l'identità prima
di fare binding di un possibile descriptor sostituito. Infine ispeziona e
confronta l'hash del corpo sorgente con il pin statico.

Owner/MRO differente, metodo sostituito, risoluzione differente, sorgente
non disponibile e hash diverso interrompono la costruzione con FeedEvidenceError.
Nessun fallback a versione, qualname, sorgente cached, bytecode o hash
rigenerato. Una funzione clonata con sorgente identico viene comunque rifiutata.
I pin baseline vengono poi verificati dal costruttore ValidatedMexc originale.

Otto nuovi test nel file test del driver: percorso positivo; drift dell'hash;
sostituzione del metodo; clone con identico sorgente; classe interposta nella
MRO con identico nome e identica funzione; metadata owner modificato;
sorgente indisponibile per OSError/TypeError/RuntimeError; risultato di
ispezione invalido. I casi negativi esercitano entrambi i metodi e dimostrano
che il costruttore padre non viene chiamato, il clock receive non viene
campionato e il buffer resta vuoto e non modificato. La fault injection è
temporanea in memoria e viene ripristinata; nessun file SDK viene modificato.

Il perimetro è la verifica di avvio dei due metodi autorizzati. Non si
aggiunge un controllo continuo del sorgente a ogni frame né una garanzia
contro codice arbitrario che modifichi classi Python dopo l'inizializzazione.
I helper client/on_error/on_close/on_connected preesistenti restano fuori
dai tre class pin baseline: non si dichiara chiusura transitiva dell'intero
SDK e non si estende questo intervento a quelle dipendenze.

La correzione non cambia DTO, policy Protobuf/exact_float/tag 6, dedup,
ordine causale, dimensioni dei buffer, lifecycle, Paper o componenti frozen.
I quattro altri file codice/test D1.2 restano byte per byte uguali alla review.
Le prove live e di stress riportate sopra precedono questi due pin aggiuntivi;
questo intervento esegue test deterministici, senza nuove catture di mercato.
Nessun commit, push o staging. Acceptance del diff finale ancora richiesta.

Evidenze esterne al repository: `source_pin_closure_evidence.json`,
`source_pin_tests_final.log`, `specific_pins_final.log`,
`full_tests_pins_final.log`, `acceptance_manifest.json` e patch finale.

## Acceptance tecnica della consegna

| Verifica | Esito | Perimetro |
| --- | --- | --- |
| Baseline, hash dei tre pin esistenti, frozen, Git hook e file utente | PASS | Hash e stato verificati; HEAD invariato. |
| Pin dei due upstream autorizzati | PASS | Owner, identità del metodo risolto e hash verificati prima del parent client; nessun fallback. |
| A/B ACTIVE con continuità e shutdown | PASS | Quattro prove consegnabili, più quattro di conferma preliminare. |
| Un Client, una physical connection e un book | PASS | Binding e test reconnect, inclusa attesa REST. |
| FIFO, dedup, limiti, fail-closed e prefix invariance | PASS | 63 nuovi test; stress precedente alla correzione dei pin. |
| Raw depth vs book CCXT mantenuto | PASS | Native dispatch e confronto dei livelli toccati, synthetic + live. |
| Replay semantico originale | PASS | Digest e nonce attraverso il reducer reale; non replay Paper. |
| Test specifici D1.0/D1.1/D1.2 | PASS | 134/134, inclusi otto nuovi test dei pin. |
| Runner completo | FAIL | 3144/3152 PASS; gli stessi otto negativi Research noti. |
| Confronto regressioni D1.1 | PASS | 63 nuovi PASS; identità degli otto negativi invariate. |
| Proposte frozen applicabili staticamente | PASS | Nessuna applicazione, nessuna abilitazione live. |
| Test comportamentali delle patch frozen | NOT TESTED | Richiedono autorizzazione separata. |
| Clock operativo e frontier Paper qualificati | BLOCKED | Offset/lateness/drift non garantiti; paper_qualified=False. |
| Lifecycle operativo delle sessioni | BLOCKED PER PAPER | Cap 10.000 ID senza eviction intenzionale; lifecycle rinviato, non richiesto per acceptance D1.2. |
| Completezza globale book/trade e perdite upstream | NOT TESTED | Seed 2000/lato e osservazioni bounded, non garanzia exchange-wide. |
| Lunga durata/reconnect live/maximal-depth burst | NOT TESTED | Reconnect in fault injection; sessioni brevi. |
| Integrazione Paper/Risk/Health/Recovery end-to-end | BLOCKED | Nessuna esecuzione o bypass. |
| Checkpoint finale e review indipendente | PENDING | Checkpoint 6 tecnico PASS nel perimetro autorizzato; approvazione finale utente pendente. Claude review non attestata. |

## Riproduzione

Dalla radice del repository, senza chiavi:

```text
python -B -m unittest market_data.market_tests.test_mexc_d1_decoder market_data.market_tests.test_mexc_feed_evidence research.research_tests.test_mexc_feed_evidence_analysis market_data.market_tests.test_mexc_causal_driver research.research_tests.test_mexc_causal_replay -v
python -B run_tests.py
python -B -m research.run_mexc_causal_probe --live --mode ab --output <directory-nuova-fuori-repository>
python -B -m research.run_mexc_causal_probe --live --mode driver --output <altra-directory-nuova-fuori-repository>
python -B -m research.mexc_causal_replay <directory-di-una-sessione-DRIVER>
python -B -m research.run_mexc_causal_stress --output <directory-stress-nuova-fuori-repository>
```

Evidenze locali della review: workspace Stark Project `d1_2/`, sottocartelle
ab_controlled, ab_reproducible, driver_live, driver_final, driver_delivery,
driver_review, stress_review e proposals. `analysis.json`, log test e manifest consentono
ispezione; non sono fixture ammissibili o materiale da aggiungere al commit.
Il commit/push D1.2 resta subordinato alla revisione richiesta dall'utente.
