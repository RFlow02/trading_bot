# D1.1 — Feed Validation & Causal Evidence

Stato: **checkpoint D1.1 approvato per un unico commit e push su master**.
Revisione tecnica accettata dall'utente il 2026-10-10 (Europe/Rome).
Baseline `master`: `b8b31ac2dc736d741bfaffe77dfe28e581ec5cc5` (D1.0), HEAD verificato.
**D1 end-to-end non è completa. Health e Clock rimangono blocker.**
La validazione qui riguarda acquisizione, decoder ed evidenze temporali pubbliche;
non certifica un feed consumabile da Paper.

## A. Provenienza e punto minimo di acquisizione

`FrameTapMexc` estende il solo adapter `ValidatedMexc`, senza modificarlo.
Il suo `handle_message(Client, message)` campiona monotonic/wall/monotonic come
prima operazione, trattiene i byte binari e delega gli stessi byte allo stesso
handler MEXC. Il consumer concreto attuale è il probe opt-in; il consumer
successivo previsto è il driver seriale D1.2, ancora assente.

Confine verificato nel Client CCXT 4.5.78 installato e nei tre source pin
esistenti: dispatch dopo ricomposizione del messaggio WebSocket e controllo
JSON, prima della decodifica Protobuf MEXC e dell'elaborazione del book.
Sono **payload originali di messaggi Protobuf WebSocket**, non segmenti TCP,
frame fisici RFC6455 o timestamp di ricezione nel kernel. I flag applicativi
`gunzip`, `inflate`, `decompressBinary` devono essere disabilitati. Compressione
e framing del trasporto restano sotto questo confine.

Il tap richiede il Client corrente del BookSupervisor e la medesima istanza di
connessione fisica (`client.connection`). Un reconnect sullo stesso Client non
può mescolare due catture. L'identità degli oggetti verifica il legame nel
processo; non è un'identità durable da usare nel journal. Nessun secondo book,
collector, MarketState o driver viene avviato. `watch_order_book` e
`watch_trades` condividono questo Client. Una connessione `DIAGNOSTIC_WS`
separata è esplicitamente etichettata e non prova sincronizzazione con il book.
Nessuna API key, chiamata privata o ordine.

### Limiti dichiarati

- FIFO: al massimo 512 messaggi trattenuti, 8 MiB di payload complessivo,
  1 MiB per messaggio; nessuna eviction silenziosa. Overflow terminale,
  invalidazione del trasporto condiviso prima di delegare al decoder baseline.
  Anche il gate ereditato per ticker/trade vede il contesto transport unhealthy.
- Il buffer permette il drain FIFO; i contatori cumulativi non si azzerano.
  Il probe non drena durante la finestra e impone anche il limite di 512
  acquisizioni totali. D1.2 dovrà imporre i propri budget di sessione e ledger.
- Finestra richiesta 1–60 secondi; apertura diagnostica massimo 12 s,
  caricamento mercati 10 s, singola misura clock 5 s, close 2/5 s. Il tempo
  complessivo comprende setup e chiusura. Nel probe condiviso la misura clock
  finale può aggiungere fino a 5 s di ricezioni: tutti i budget di byte/frame
  restano attivi. Non si promette un limite hard real-time sull'event loop.
- Diagnostico: `max_size=1 MiB`, `max_queue=16`; controlli al massimo 32,
  ciascuno 4 KiB. CCXT ha invece un limite di trasporto preesistente di 10 MiB:
  il limite del tap di 1 MiB interviene **dopo** l'allocazione nel trasporto.
  Non viene dichiarato un bound di 1 MiB per tutta la memoria del processo.
- Output esclusivo fuori dal repository: raw ≤8 MiB, metadati e analisi
  bounded. Replay legge quantità limitate, verifica hash, pin e percorsi.
  Ledger dell'audit ≤50.000 ID, senza eviction; esaurimento blocca l'audit.
  Sono limiti di risorse, non garanzie di assenza di perdita a monte.

## B. Esperimenti su ETH/USDT

Misure locali del 2026-10-09 UTC, quattro finestre distinte. I numeri non sono
una stima globale dell'exchange. `deal` è un elemento del payload originale;
non è una restituzione batch di `watch_trades`, né una barra/aggregazione
statistica. Nessun batch normalizzato CCXT viene usato come fixture originale.

| Cattura fuori Git | Provenienza | Messaggi / byte | Deal / ID distinti osservati | Esito |
|---|---|---:|---:|---|
| `capture_20261009T211041Z_36687781` | diagnostica preliminare separata | 16 / 4.715 | 41 / 41 | finestra 30 s conclusa, ACK |
| `shared_client_trial` | tap sul Client condiviso | 82 / 40.879 (76 depth, 6 deals) | 12 / 12 | interrotta; timeout, ACTIVE non provato |
| `shared_client_trial_2` | tap sul Client condiviso | 79 / 33.648 (76 depth, 3 deals) | 5 / 5 | binding verificato; snapshot timeout, book FAIL_STOP |
| `diagnostic_reproducible` | nuovo probe diagnostico separato | 10 / 2.963 | 26 / 26 | finestra 30 s conclusa, ACK |

La seconda prova condivisa ha `snapshot_request_count=1`, lineage 0, nonce
assente, `book_active_observed=false`, `book_bound=true`, trasporto sano e
`snapshot_errors=["TimeoutError: "]`. Timeout configurato del probe 5 s;
il default dell'adapter rimane 10 s. **Il binding prova il percorso comune,
non il bootstrap riuscito o la continuità del book.** La prima prova non
registrava lo stato finale nel ramo di errore: quella evidenza resta limitata.
Il probe finale conserva anche stato, motivo e contatori nel ramo di errore.
Non sono stati allentati i controlli del book per ottenere ACTIVE.

Distribuzioni `deal per messaggio → numero messaggi`:

- Preliminare: `1→6, 2→1, 3→6, 4→1, 5→1, 6→1`.
- Condivisa 1: `1→2, 2→2, 3→2`; condivisa 2: `1→2, 3→1`.
- Diagnostica riproducibile: `1→4, 3→4, 4→1, 6→1`.

Dimensioni originali: preliminare 180–542 byte, condivisa 1 159–1.371,
condivisa 2 156–591, diagnostica finale 181–542. Distribuzione finale completa:
`181→4, 324→2, 325→1, 326→1, 398→1, 542→1`; le distribuzioni complete delle
altre finestre sono nei rispettivi JSON di analisi locali.

Tag 6 del **deal**, opaco nello schema pinned: preliminare assente in 39 deal
e una volta in 2; condivisa 1 assente in 11 e una volta in 1; nelle altre due
catture sempre assente. Tutte le tre occorrenze hanno wire type 0 (varint).
Nessuna ripetizione intra-deal osservata. Non viene chiamato `version` o
watermark; è distinto dal tag 6 del wrapper (`sendTime`) e del depth
(`lastOrderCreateTime`). La documentazione pubblica descrive trade ID e
timestamp; non identifica il tag opaco dello schema pinned:
[MEXC trade streams](https://www.mexc.io/api-docs/spot-v3/websocket-market-streams/trade-streams).

In ogni finestra: nessun ID mancante, duplicato identico, duplicato conflittuale
o ripetuto intra-frame osservato. Non si deduce unicità globale, completezza,
watermark o una politica garantita di dedup. `exact_float`: rifiuti
`0/82`, `0/24`, `0/10`, `0/52` conversioni tentate rispettivamente; decoder:
`0/16`, `0/82`, `0/79`, `0/10` messaggi rifiutati. Questi denominatori sono
diversi e non devono essere mescolati. Audit degli stessi 171 payload originali
delle tre catture finali con il file D1.0 esatto e D1.1: tutti i campi decodificati
e opachi coincidono. Il corpus preliminare è già stato decodificato con D1.0.

### Correzione Protobuf da revisionare

Difetto **dimostrato con wire sintetico strutturalmente valido**, non osservato
come rifiuto live: 65 deal distinti, un tag 6 varint ciascuno, 2.268 byte,
tutti i campi noti validi. Il decoder D1.0 esatto rifiuta con
`opaque wire field limit exceeded`, benché `max_items=4096` e il payload
rientri nel limite di frame.

Diff minimo: default del limite globale opaco `64 → 4160` (4096+64), nuovo
limite per messaggio `64`, conteggio degli item prima della visita dei campi
opachi. Un limite globale esplicito più piccolo conserva la propria semantica;
il nuovo limite per messaggio si applica anche se il chiamante aumenta quello
globale. Il default non cresce automaticamente con `max_items` personalizzato.
Test: 65 deal accettati; 4096 deal con un campo opaco ciascuno accettati;
4097 item rifiutati; 64 campi opachi in un deal accettati, 65 rifiutati;
4224 campi totali rifiutati anche se ciascun messaggio rispetta 64.
Frame 1 MiB, numeric text 128 caratteri e tutti gli altri controlli D1.0
restano attivi. Wrong wire type di un campo noto e gruppi Protobuf restano
rifiutati. Nessun cambiamento di schema, source pin o package installato.

## C. Contratto temporale e misure

Due nuovi record frozen Python (non modifiche ai componenti frozen):

- `ReceiveClock(wall_ns, monotonic_before_ns, monotonic_after_ns)` campiona
  `monotonic → wall → monotonic`. Interi nativi non negativi, bracket ordinato.
- `MexcFrameReceipt(source_id, provenance, transport_generation, sequence,
  clock, frame)` lega questi campioni a byte immutabili e ordine locale binario.
  `sequence` non è una sequenza exchange o una prova di assenza di gap.

Exchange time resta nell'envelope D1.0: event time del singolo trade,
`sendTime`, `createTime` opzionale; depth/BBO hanno i propri campi temporali.
Il tap non riscrive alcuno di questi timestamp. Il decoder riceve wall ms per
divisione intera e monotonic-after; l'intero bracket rimane nella receipt.

Si confrontano intervalli di avanzamento wall/monotonic tra ricezioni.
Regressione wall, regressione/overlap monotonic o disaccordo oltre la soglia
esplicita di 5 ms rendono terminale il buffer; 5 ms è una soglia diagnostica
configurata, **non un errore clock garantito**. L'audit di un corpus esterno
registra le anomalie senza certificarlo come consumabile. Regressioni event
time/pubblicazione vengono contate senza ordinare nuovamente i messaggi.

In tutte le finestre non sono state osservate regressioni. Ranges finali:

| Misura osservata | Condivisa 1 | Condivisa 2 | Diagnostica riproducibile |
|---|---:|---:|---:|
| bracket monotonic (ns) | 100–400 | 100–500 | 800–1300 |
| publication − trade (ms) | 85–91 | 87–90 | 71–90 |
| receive wall − publication (ms) | 177,0624–185,9549 | 175,5193–178,5929 | 174,2614–175,5399 |

Publication−trade misura la differenza di timestamp exchange, non garantisce
quando il server abbia effettivamente inviato i byte. Receive wall−publication
mescola offset, transito e attesa locale; **non è latenza one-way**.
Le richieste pubbliche `/api/v3/time` conservano server ms e due bracket
locali, riutilizzando `ClockSample` esistente. RTT osservati finali 281,6393 ms,
788,5355 ms, 285,5029 e 735,397 ms; stime midpoint di offset −24, +228, −29
e +204,5 ms. Includono eventuali setup rete e scheduling/throttling client.
Asimmetria e temporizzazione server non sono qualificate: midpoint e metà RTT
non diventano limiti conservativi autorizzati. Nessun percentile osservato
fornisce un bound futuro. `operational_clock_bound=false` in ogni campione.
Non si ricava una soglia Health clock-skew utilizzabile da questi numeri.

Memoria del processo Windows alla fine/peak, inclusi import e librerie native:
condivisa 1 179.937.280 byte, condivisa 2 180.043.776,
diagnostica finale 138.051.584; private bytes rispettivamente 159.543.296,
158.584.832, 116.281.344. Payload catturato molto inferiore ai cap. Non sono
misure della RAM del driver futuro, né limiti di RSS garantiti. CPU/elapsed:
0,234375/12,2553 s; 0,234375/12,9636 s; 0,0625/32,2619 s.

## D. Test riproducibili e confini della prova

`python -B -m unittest market_data.market_tests.test_mexc_d1_decoder
market_data.market_tests.test_mexc_feed_evidence
research.research_tests.test_mexc_feed_evidence_analysis -v`:
**71/71 PASS, 0,668 s**, di cui 25 D1.0 invariati e 46 nuovi.

Coprono batch/budget, wire type e gruppi, testo/float, originali malformati,
ID mancanti/duplicati/conflitti, regressioni clock/event/publication, trade oltre
publication, ordine FIFO, failure terminale senza eviction, connessione fisica
sostituita, campionamento prima della delega, ricezioni dopo close, hash/pin/
path tampering, letture e ledger bounded, errori di cattura con prefisso salvo,
assenza di rete automatica, campioni clock server invalidi e regressivi,
assenza di clock authority artificiale.
Fixture piccole generate nei test; nessuna cattura live nel repository.

Un suffisso futuro non può mutare un envelope immutabile già decodificato o
l'output restituito da un audit del prefisso: proprietà testata. **Non** è la
prova di assenza di fill retroattivi o di immutabilità di una frontier Paper.
L'audit accetta osservazioni di out-of-order; non certifica chiusura di event time.
Il decoder non possiede ledger dedup o la decisione di quarantena futura.

Runner completo finale `python -B run_tests.py`: **3089 test in 254,413 s,
3081 PASS, 2 FAIL e 6 ERROR**. Confronto baseline D1.0: 3043 test,
3035 PASS, 2 FAIL e 6 ERROR (log conclusivo 192,704 s).
I 46 test aggiunti passano; identità e cause degli otto esiti negativi
coincidono con la baseline. **Nessuna nuova regressione rilevata nei test;
la suite generale non è verde.** Il tempo del runner varia con l'ambiente
e non è un benchmark incrementale del tap.
Gli otto problemi baseline sono Research Windows `environment differs from
frozen pin`; pin e test non vengono indeboliti per eliminarli.
Questo pin dell'ambiente Research è distinto dai tre source pin del lifecycle
CCXT: questi ultimi sono verificati dal costruttore del tap e risultano PASS.

I sei ERROR sono `test_campaign_bookkeeping_frozen_stagger_fresh_instances_and_round_one_stop`,
`test_failed_trials_retained_without_replacement_exactly_two_rounds`,
`test_round_rule_rejects_insufficient_clean_and_empty_closure_denominator`,
`test_round_rule_does_not_hide_correctness_in_unaligned_clean_input_trial`,
`test_repeated_deep_error_has_precedence_over_coverage_evidence` e
`test_smoke_runs_exactly_two_fresh_instances_not_evidence`.
I due FAIL sono `test_source_pins_checked_before_exchange_factory` e
`test_config_rejects_changed_source_and_hidden_snapshot_retries`:
il controllo dell'ambiente precede la ragione di rifiuto attesa dal test.

## E. Specifica minima verificabile per D1.2

1. **Ingress validi.** Solo receipt dalla connessione owned del book, identità
   sorgente/generazione immutabili, sequenze locali contigue, nessuna failure
   pendente, decoder pinned accettato e `exact_float` riuscito dove la conversione
   è necessaria. Il decoder può rifiutare l'intero frame; non ignorare deal
   invalidi in un batch. Per depth, usare il book unico con bootstrap e
   continuità native verificati e stato ACTIVE. La decodifica valida da sola
   non basta a rendere il book valido. Il tap attuale lascia il decoding e i
   float del book a CCXT: fidelity raw→book resta da verificare in D1.2.
2. **Identità e disponibilità.** Conservare source/provenance/generation,
   sequence, hash raw, posizione del deal nel messaggio e ID `(symbol, tradeId)`;
   ledger bounded senza eviction silenziosa. Confrontare payload semantico
   originale (Decimal prezzo/quantità, side, event time); un duplicato identico
   non rinnova freshness. Differenze opache vanno preservate e riesaminate,
   senza inventarne la semantica. Non ordinare per timestamp exchange:
   disponibilità locale è ordine receipt e completamento del lavoro necessario.
   Il seed diventa disponibile al completamento del bootstrap REST/book,
   non al push che lo ha innescato. D1.1 non produce quel timestamp di completion.
3. **Invalidazione/quarantena.** Reconnect/connessione diversa, perdita o
   overflow, errore decode/conversione, ID mancante/conflittuale, clock regression
   o disaccordo fuori policy, book gap/cross/struttura/bootstrap fallito:
   bloccare il feed del driver. Un out-of-order event osservato non dimostra da
   solo violazione causale; in D1.2 un evento nuovo non duplicato ≤frontier già
   chiusa impone invalidazione/quarantena. Non farlo entrare retroattivamente.
   Nessun timeout osservato autorizza bypass di Risk, Health o Recovery.
4. **Tempo misurabile.** Conservare separatamente event/publication/receipt,
   bracket e future completion del book/decoder. D1.2 deve qualificare una
   policy clock conservativa (intervallo, età massima del campione, assunzioni,
   allarmi), misurare budget monotonic di seal/START/PREPARED/routing e decidere
   prima della mutazione. I percentili D1.1 non forniscono questi bound.
   `receive` non è `available`, publication non è watermark trade.
5. **Prove causali mancanti.** Un driver seriale e owner Recovery unico;
   input exchange≤F e availability≤D; target G supportato da clock/progresso dei
   canali senza assumere completezza trade; budget B verificato prima/dopo
   routing; compensazione delle quattro latenze base una volta sola; nessun
   nuovo arrival/effect≤G. Test su suffissi futuri dopo finalizzazione, evento
   tardivo dopo chiusura, dedup/freshness e cap ledger, reset/generazioni,
   raw-depth/book fidelity, bootstrap riuscito, replay/digest deterministico,
   ordini/ACK/partial-fill/cancel race, journal e crash ai quattro COMMIT SQLite.
   Le formule temporali di D1.0 restano una specifica da implementare e provare,
   non un risultato di queste catture.
6. **Modifiche frozen future, non applicate.** Integration dovrà propagare
   input Health reali attraverso `integration/integration_files/risk_inputs_builder.py`
   e `risk_gate.py`, conservando default offline e gate Risk e aggiungendo test
   di forwarding/rifiuto prima di mutazioni; Recovery
   `recovery/recovery_files/fresh_session.py` (`_health_config`,
   `_market_preflight`, `_FreshPaperSession.execute` e costruzione START) dovrà
   ammettere un profilo owned con clock/budget e binding alle evidenze sealed,
   conservando la compatibilità offline e la grammatica di checkpoint.
   Questi diff richiedono proposta esatta, test e autorizzazione separata.
   Nessuna modifica frozen viene inclusa in D1.1. Il vecchio diff Health
   non applicato resta fuori dal repository e non è approvato implicitamente.

## File e acceptance del checkpoint

Checkpoint limitato ai seguenti otto file D1.1:

- `market_data/market_files/mexc_d1_decoder.py` — budget opaco e visita bounded.
- `market_data/market_files/mexc_feed_evidence.py` — due receipt record, clock
  sampling e FIFO volatile utilizzato dal probe e dal tap.
- `market_data/market_files/mexc_frame_tap.py` — confine shared Client opt-in.
- `market_data/market_tests/test_mexc_feed_evidence.py` — 23 test deterministici.
- `research/mexc_feed_evidence_analysis.py` — audit offline degli originali.
- `research/run_mexc_feed_validation.py` — misura pubblica bounded e replay.
- `research/research_tests/test_mexc_feed_evidence_analysis.py` — 23 test offline.
- Questo report/contratto.

Acceptance D1.1: evidenze pubbliche ottenute, difetto strutturale D1.0
dimostrato, correzione bounded verificata, contratto con consumatori concreti,
test specifici verdi e confronto completo senza regressioni nuove nei test.
**Acceptance D1.1 approvata dall'utente**, compresi i due record e il nuovo
budget Protobuf. Non è acceptance
D1.2: bootstrap ACTIVE, clock operativo e integrazione causale rimangono aperti.

I due file già modificati dall'utente (`run_tests.py` e
`pair_selection/selector_files/market_universe_updated.py`) sono esclusi.
Componenti frozen, hook Git e source pin restano invariati. Nessun commit
intermedio; autorizzato un unico commit e push tramite l'hook esistente,
senza bypass delle verifiche. Catture, temporanei e modifiche estranee sono esclusi.
Controllati gli hash di 161 file protetti e di tutti i 15 file degli hook,
compresi i sample; nessuna aggiunta o rimozione di hook.

Evidenze locali: workspace `d1_1/`, con quattro directory di cattura,
`baseline_decoder_comparison.json`, `final_verification.json`, log specifici/completi e controllo hash
dei file protetti. Raw, log, temporanei, backup D1.0 e patch frozen non applicate
restano fuori Git. Ripetizione pubblica opt-in dalla root del repo:

```text
python -B -m research.run_mexc_feed_validation --mode diagnostic --seconds 30 --output <nuova_directory_fuori_repo>
python -B -m research.run_mexc_feed_validation --mode shared --seconds 20 --output <altra_directory_fuori_repo>
python -B -m research.run_mexc_feed_validation --analyse <directory_cattura>
python -B run_tests.py
```

Il replay è riproducibile sul corpus salvato e verificato; una nuova cattura
live produrrà inevitabilmente dati ed esiti diversi.
