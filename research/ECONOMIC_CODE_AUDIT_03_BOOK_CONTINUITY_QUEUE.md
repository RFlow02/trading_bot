# ECONOMIC CODE AUDIT 03 — Book Continuity, Queue Initialization & Execution Model Fidelity

Repository `RFlow02/trading_bot`; HEAD `44d794f30d6ff85e80b3d5eac81bee42151dc697`. Audit eseguito offline il 12 ottobre 2026, sulle catture ER02E già esistenti. Politica A, Q0, MAKER_VALID, probabilità ipotetica UNKNOWN=0.

**Conclusione: esiste perdita artificiale di informazioni L2, ma non è dimostrata una distorsione economica materiale imputabile al solo TTL di 1000 ms.** La perdita nasce soprattutto dall'assenza di un seed completo nella finestra differenziale di 1500 ms. Il solo TTL più lungo cambia pochissimo il risultato; la sola storia più lunga non lo cambia. Il seed con continuità attestata recupera quasi tutte le inizializzazioni, ma conserva assunzioni FIFO e un ulteriore difetto metodologico nel trattamento delle snapshot invariate dopo i trade.

**ENA e BNB sono `NEGATIVE_ROBUST` nella famiglia di sensitività preregistrata eseguita; INJ è `NOT_IDENTIFIABLE`.** Complessivamente `NOT_IDENTIFIABLE` per l'esecuzione reale: non sono identificati FIFO, liquidità nascosta, cancellazioni davanti, né l'entità della distorsione nella realtà. Queste classificazioni riguardano questa sessione e questi scenari, non la redditività del bot. Nessun output è P&L realizzabile.

Nessuna modifica al motore congelato, Quote Engine, OMS, Risk, Accounting o Recovery; nessuna rete, acquisizione, esecuzione Paper operativa, ordine esterno, commit o push. Gli ordini del controfattuale sono soltanto oggetti in memoria nel matching nativo offline.

## 1. Integrità, stato iniziale e riproduzione

Letti `AGENTS.md`, report ER02E, ER02F, ER02G e Audit 01/02, relativi protocolli, script e output. Working tree iniziale: due modifiche locali (`market_universe_updated.py`, `run_tests.py`) e cartella non tracciata `Claude outputs/`; preservati. Nessun accesso a GitHub durante l'audit offline: il riferimento Git è il HEAD locale, non una verifica remota.

156 voci dei manifest storici verificate, zero mismatch. Il manifest ER02E `analysis_files.sha256` usa percorsi relativi alla radice ER02E, non alla directory del manifest: risoluzione documentata in `baseline.py`. Raw `3904b10d3b2cd6692d33f45569b94e34f96d1f21f5670bcdf5ec3ca5bab30107`; summary `108d527a3ac2a186b67e4caaa31c094f68f202c731cf0d17f0c7e45faa8cc5fe`. Q0 pre/post e script originali verificati dai rispettivi manifest.

Runtime Python 3.14.7; ccxt 4.5.78. Attestazione sorgenti: 3 classi installate + 5 file di capture/supervisione corrispondono 8/8 ai pin della cattura. Per le classi ccxt il contratto hash è `inspect.getsource(class).encode()`, non l'intero file. Nessuna istanza connessa all'exchange è stata creata.

Suite iniziale: 3437 test, 2 FAIL e 6 ERROR storici Research; stessi nomi **e stessi traceback** della suite archiviata D1.4B-10.1. Un controllo runtime saltato per avvio senza `-s` è stato eseguito separatamente con `-s`: OK. Non è corretto descrivere la suite come interamente verde. T1–T8 diagnostici 8/8; T9 aggiuntivo riproduce il finding sulle quantità.

Baseline: rieseguito lo script originale `unk02.simulate`, confrontate con uguaglianza esatta tutte le righe di Audit 02 e statistiche p=0, incluse le IC. Anche il nuovo harness, prima di ogni variante, riproduce esattamente le stesse 53694 righe. Nessuna tolleranza usata per il confronto baseline.

| Simbolo | Decisioni | KNOWN / UNKNOWN tutte | CROSSED filtrati | Fill prezzo / through | Eventi dedup | Risultato/decisione bps [IC95] |
| --- | --- | --- | --- | --- | --- | --- |
| ENA | 17874 | 5046 / 12828 | 74 | 850 / 1729 | 365 | -0.228 [-0.376; -0.100] |
| BNB | 17922 | 4609 / 13313 | 121 | 715 / 2575 | 435 | -0.071 [-0.094; -0.048] |
| INJ | 17898 | 7154 / 10744 | 35 | 1039 / 1448 | 302 | -0.039 [-0.187; +0.114] |

## 2. Architettura L2 e semantica nativa

Il contratto del motore usa tempo exchange. Un `BookLevelUpdate` viene registrato con l'istante di applicazione sul clock Paper; la freschezza è `0 <= now-received_at <= TTL`. Nel controfattuale l'applicazione avviene al timestamp exchange. Quel campo non coincide con il receive-monotonic del feed. Q0 e ricezione monotonic scelgono D/prezzi; il matching futuro è ricostruito sulla timeline exchange originale.

- [Costruttore](C:/Users/flavi/Documents/Python/Progetti/trading_bot/paper_execution/paper_files/paper_exchange.py:86): TTL configurabile, intero>=0; tutti i valori richiesti supportati.
- [_fresh_level](C:/Users/flavi/Documents/Python/Progetti/trading_bot/paper_execution/paper_files/paper_exchange.py:316), [_level_knowledge](C:/Users/flavi/Documents/Python/Progetti/trading_bot/paper_execution/paper_files/paper_exchange.py:325), [_fresh_top_of_book](C:/Users/flavi/Documents/Python/Progetti/trading_bot/paper_execution/paper_files/paper_exchange.py:343): LEVEL da livello fresco; EMPTY da spread fresco e non contraddetto; UNKNOWN da informazione assente/scaduta/incrociata/ambigua.
- [_process_place_arrival](C:/Users/flavi/Documents/Python/Progetti/trading_bot/paper_execution/paper_files/paper_exchange.py:276): ahead=max(0,displayed-traded_since_update); EMPTY inizializza 0. Questo è un modello FIFO, non una coda realmente osservata.
- [_sync_queues_with_top](C:/Users/flavi/Documents/Python/Progetti/trading_bot/paper_execution/paper_files/paper_exchange.py:393) e [_sync_queues_with_book](C:/Users/flavi/Documents/Python/Progetti/trading_bot/paper_execution/paper_files/paper_exchange.py:411): una coda già inizializzata non scade soltanto per il TTL. Gli update possono ridurla fino alla quantità mostrata; una coda ignota non viene ricostruita da una nuova quantità positiva, ma soltanto da emptiness/zero.
- [_process_aggressive_trade](C:/Users/flavi/Documents/Python/Progetti/trading_bot/paper_execution/paper_files/paper_exchange.py:734): esegue prima gli ordini migliori del prezzo del trade, poi al prezzo consuma ahead e residuo; con coda ignota registra opportunità, non fill. Il volume è condiviso, non duplicato; i fill through avvengono al prezzo dell'ordine.
- [PaperBookState.apply_update/record_trade](C:/Users/flavi/Documents/Python/Progetti/trading_bot/paper_execution/paper_files/book_state.py:16): un aggiornamento di quantità resetta traded_since_update; un trade consuma il livello colpito e svuota i livelli migliori nel modello.
- [Adapter frame Paper V2](C:/Users/flavi/Documents/Python/Progetti/trading_bot/recovery/recovery_files/execution_evidence.py:103): depth APPLIED/ACTIVE, livelli originali e top alla versione della depth; nessuna quantità dedotta dal book ticker. Non è l'adapter snapshot-diff ER02E.

Nei controfattuali [micro02d.derive_events](C:/Users/flavi/Documents/Python/Progetti/stark_evidence/econ_research_02d/micro02d.py:161) emette soltanto quantità **cambiate** fra snapshot, nella banda comune 90 bps, oltre a top e trade. [micro02d.simulate](C:/Users/flavi/Documents/Python/Progetti/stark_evidence/econ_research_02d/micro02d.py:188) avvia un nuovo PaperExchange con TTL 1000 e **soli eventi in `(arrival-1500,end]`**, senza snapshot iniziale completo. `micro02e` e `unk02` riusano questa logica. Un livello statico può quindi essere presente nel raw e assente dall'exchange simulato.

Il filtro diagnostico elimina soltanto BookLevelUpdate incapaci di influenzare l'ordine o contraddire EMPTY. Top, trade e livelli contraddittori restano tutti presenti; il confronto esatto T8 su tutte le decisioni valida questa riduzione di costo. Nessuna implementazione alternativa del matching.

## 3. Cause effettive di UNKNOWN: conferma descrittiva, correzione causale di Audit 02

La diagnostica globale `diag_age02` è riprodotta esattamente: il 100% degli UNKNOWN MAKER_VALID ha un ultimo aggiornamento differenziale precedente all'arrivo da più di 1000 ms. Verifica aggiuntiva: il 100% di questi prezzi è **anche presente nell'ultima snapshot effettiva** e ha evidenza di continuità utilizzabile all'arrivo. Quindi la presenza nel raw è confermata, non semplicemente dedotta dall'ultimo update storico.

L'affermazione «il 100% è UNKNOWN per STALE_LEVEL nel PaperExchange» è però falsa per il preload reale. Il motore non ha caricato il livello nella maggior parte dei casi:

| Simbolo | UNKNOWN maker | INSUFFICIENT_HISTORY | STALE_LEVEL | MISSING / BROKEN / ambigui primari | Ultimo update >5 s nella cattura |
| --- | --- | --- | --- | --- | --- |
| ENA | 12754 | 11154 (87.45%) | 1600 | 0 / 0 / 0 | 41.97% |
| BNB | 13192 | 12196 (92.45%) | 996 | 0 / 0 / 0 | 61.01% |
| INJ | 10709 | 9403 (87.80%) | 1306 | 0 / 0 / 0 | 41.55% |

CROSSED è separato:74/121/35 righe ENA/BNB/INJ, mai fill maker nel filtro; non entra nei denominatori UNKNOWN sopra. `STALE_LEVEL` significa che il livello **è nell'exchange simulato** ma la sua età supera il TTL; `INSUFFICIENT_HISTORY` significa che la quantità osservata non è stata importata nel preload. `MISSING_LEVEL` è prezzo non osservabile nella banda; `BROKEN_CONTINUITY` è impossibilità di garantire stato corrente, incluso top diventato ambiguo. Sono cause diverse.

Ogni riga scenario conserva causa primaria, timestamp/quantità/consumo del livello Paper, finestra e disponibilità reale, fonte ricevuta entro D, linea raw, nonce/lineage, seed, intervallo osservazione e prova all'arrivo. I file `*.global_unknown_sources.json` conservano separatamente il confronto con l'intera cattura. I tempi di D sono monotonic locali; arrival/markout sono exchange e non si confrontano direttamente.

## 4. Continuità dimostrata e limite della prova

| Simbolo | Snapshot ACTIVE | Gap heartbeat>1 s | Max gap ticker ms | Nonce regressi/duplicati | Recovery/gap dichiarati | Timestamp/receive regressi |
| --- | --- | --- | --- | --- | --- | --- |
| ENA | 6549 | 0 | 300 | 0 | 0 | 0/0 |
| BNB | 9910 | 0 | 300 | 0 | 0 | 0/0 |
| INJ | 8395 | 0 | 300 | 0 | 0 | 0/0 |

Cattura COMPLETE:24854 book,54362 ticker,5279 trade,12 eventi lifecycle; zero dropped/rejected/blocked/troncamenti, una lineage attiva per simbolo,3 seed dichiarati di 2000 livelli, policy FAIL_STOP. La banda registrata è 100 bps; il controfattuale usa 90 bps. Non sono ricostruite quantità fuori banda e nessuna assenza fuori banda prova che il mercato sia vuoto.

[BookIntegritySupervisor.before_delta](C:/Users/flavi/Documents/Python/Progetti/trading_bot/market_data/market_files/book_integrity.py:190) impone FIRST_OBSERVATION sul seed e head=previous+1 successivamente; gap/overlap/backwards invalidano. Il recorder verifica ACTIVE e nonce del supervisor. Nei raw, però, ci sono tail nonce e snapshot validati, **non tutti i fromVersion/toVersion né i byte originali delle delta/seed**. I salti di tail nonce non sono automaticamente gap, perché le versioni coprono intervalli.

È dimostrata la coerenza della **lineage attestata dal produttore validato**, supportata da hash della sorgente e lifecycle. Non è possibile ridimostrare indipendentemente ogni collegamento wire. Un heartbeat ticker conferma disponibilità/top, non la quantità di ogni livello. Il mantenimento delle quantità richiede anche l'attestazione L2; non viene inferito dal solo ticker.

La variante interroga soltanto prefissi exchange <= istante simulato. Il seed precede il bordo sinistro ed è già ricevuto entro D; la fonte diagnostica di D è filtrata per receive<=D. Nessuna endpoint futura viene usata per colmare un gap. Gli eventi successivi a D entrano soltanto come esiti del controfattuale a partire dalla decisione fissa, non come nuove informazioni per scegliere prezzo o quantità.

## 5. Quantità L2, FIFO e prudenza del modello

`KNOWN_BY_MODEL`: inizializzazione permessa dalle regole native, comprese EMPTY e LEVEL freschi. `ESTIMATED_FROM_L2`: quantità conservata con seed/continuità nella variante, posizione FIFO assunta dal modello. `UNKNOWN`: evidenza insufficiente/ambigua. Etichette esclusivamente esterne, nessuna enum/schema frozen modificata. Anche LEVEL fresco nativo non identifica la vera FIFO.

All'arrivo il modello assume l'intera quantità visibile residua davanti a un nuovo ordine. I trade successivi consumano prima ahead; i fill al prezzo possono essere parziali; through azzera ahead e usa il volume residuo; cancel ha efficacia dopo 60 ms dal submit previsto. Ordini della griglia 200 ms sono controfattuali indipendenti, **non un programma che può usare più volte lo stesso trade**. Il programma 5 s per lato non sovrappone ordini (lifetime/cancel effettivo 4620–4621 ms).

Le cancellazioni davanti possono rendere il modello troppo prudente: la sola riduzione del totale non identifica quali ordini sono stati cancellati, e `min(ahead,displayed)` non scala tutte le cancellazioni davanti. La prudenza non è garantita con iceberg/liquidità nascosta, priorità non FIFO, missing data, replenishment o consumo già riflesso in una snapshot successiva. Non esiste un bound rigoroso né una probabilità calibrata; i risultati restano condizionati alle assunzioni native.

**Finding aggiuntivo, T9: consumo riusato dopo snapshot invariata.** Quantità 10 a t 0; trade 6 a t 100; snapshot completa a t 2000 mostra nuovamente 10; arrivo a t 2500. Il diff non emette update di quantità, così native/variante possono inizializzare ahead 4, benché l'ultima quantità osservata sia 10 e non vi siano trade successivi. Il trade vecchio viene scontato da uno stato più vecchio: il nuovo totale aggregato implica replenishment/composizione non identificata. Questo è un `MODEL_FIDELITY_GAP` nell'adapter/harness snapshot-diff; il PaperExchange applica coerentemente gli update che riceve.

Nella variante congelata, confronto con ultimo snapshot e **soli trade successivi** (stessa priorità temporale Paper):

| Simbolo | Arrivi ESTIMATED con quantità visibile | Ahead inferiore alla stima da ultima snapshot | Ahead superiore |
| --- | --- | --- | --- |
| ENA | 15731 | 188 | 0 |
| BNB | 15451 | 733 | 0 |
| INJ | 15572 | 23 | 0 |

Tutti i 188/733/23 casi hanno la stessa quantità mostrata nell'ultimo livello nativo e nella snapshot più recente, ma conservano un consumo precedente. Le righe con fonti sono in `*.quantity_gap.rows.json`. È una sottostima della quantità iniziale sotto la stessa ipotesi FIFO visibile, **non una misura della vera ahead reale**. Non è stata applicata una correzione né scelta una variante economicamente migliore dopo il finding. La variante C elimina la censura da freschezza, ma eredita questo limite; pertanto il suo risultato non certifica il modello di esecuzione completo.

## 6. Protocollo e risultati separati TTL / history

Sette scenari congelati prima del calcolo: baseline 1000/1500; TTL 5000,15000,60000 con storia 1500; storia 6000 e 30000 con TTL 1000; continuità con seed realmente registrato. Stesse decisioni 53694, prezzi/lati/notional 20 USDT arrotondato alla griglia, quote A al touch, route 65 ms, place-arrival 40 ms, ack 70 ms, vita 4600 ms, cancel-arrival 30 ms/effective 60 ms, Q0 upper originale, stride e MAKER_VALID.375.858 replay nel nuovo harness.

Fill rate mantiene il denominatore originale **tutte le decisioni**, CROSSED come zero. Percentuali di stato coda usano il denominatore **MAKER_VALID**, rispettivamente 17800/17801/17863. Il risultato per decisione include tutte le righe come la baseline Audit 02. AT_PRICE_KNOWN nei conteggi è il nome nativo della classe di fill; nella variante la FIFO resta ESTIMATED.

Bootstrap temporale Audit 02/ER02E: blocchi 60 s,2000 ricampionamenti,seme 9; eventi dedup(side,exchange_ms,prezzo) attribuiti alla prima decisione. IC marginali e Δ appaiate per decisione; Δ dedup e programma in `additional_analysis.json`. Nessun p UNKNOWN diverso da 0. Nessun TTL selezionato dai risultati.

| Simbolo | TTL ms; history 1500 | UNKNOWN maker | Fill | Fill rate | bps/decisione [IC95] | Δ appaiato vs baseline [IC95] |
| --- | --- | --- | --- | --- | --- | --- |
| ENA | 1000 | 71.652% | 2579 | 10.81% | -0.228 [-0.376; -0.100] | +0.000000 [+0.000000; +0.000000] |
| ENA | 5000 | 62.663% | 2598 | 10.88% | -0.230 [-0.380; -0.102] | -0.002322 [-0.010293; +0.004242] |
| ENA | 15000 | 62.663% | 2598 | 10.88% | -0.230 [-0.380; -0.102] | -0.002322 [-0.010293; +0.004242] |
| ENA | 60000 | 62.663% | 2598 | 10.88% | -0.230 [-0.380; -0.102] | -0.002322 [-0.010293; +0.004242] |
| BNB | 1000 | 74.108% | 3290 | 10.02% | -0.071 [-0.094; -0.048] | +0.000000 [+0.000000; +0.000000] |
| BNB | 5000 | 68.513% | 3307 | 10.09% | -0.071 [-0.094; -0.048] | +0.000042 [-0.000148; +0.000303] |
| BNB | 15000 | 68.513% | 3307 | 10.09% | -0.071 [-0.094; -0.048] | +0.000042 [-0.000148; +0.000303] |
| BNB | 60000 | 68.513% | 3307 | 10.09% | -0.071 [-0.094; -0.048] | +0.000042 [-0.000148; +0.000303] |
| INJ | 1000 | 59.951% | 2487 | 9.43% | -0.039 [-0.187; +0.114] | +0.000000 [+0.000000; +0.000000] |
| INJ | 5000 | 52.640% | 2495 | 9.48% | -0.040 [-0.187; +0.115] | -0.000143 [-0.002694; +0.002830] |
| INJ | 15000 | 52.640% | 2495 | 9.48% | -0.040 [-0.187; +0.115] | -0.000143 [-0.002694; +0.002830] |
| INJ | 60000 | 52.640% | 2495 | 9.48% | -0.040 [-0.187; +0.115] | -0.000143 [-0.002694; +0.002830] |

TTL 5000/15000/60000 producono righe identiche fra loro per ciascun simbolo. Con soli 1500 ms di preload non aggiungono livelli vecchi; cambiano le inizializzazioni 1600/996/1306 volte. Gli effetti economici del solo TTL sono circa−0,002322/+0,000042/−0,000143 bps per decisione; tutte le ICΔ includono 0.

| Simbolo | History ms; TTL 1000 | Righe senza storia completa | INSUFFICIENT_HISTORY | STALE_LEVEL | Righe outcome diverse | bps/decisione [IC95] |
| --- | --- | --- | --- | --- | --- | --- |
| ENA | 1500 | 0 | 11154 | 1600 | 0 | -0.228 [-0.376; -0.100] |
| ENA | 6000 | 0 | 4467 | 8287 | 0 | -0.228 [-0.376; -0.100] |
| ENA | 30000 | 224 | 807 | 11947 | 0 | -0.228 [-0.376; -0.100] |
| BNB | 1500 | 0 | 12196 | 996 | 0 | -0.071 [-0.094; -0.048] |
| BNB | 6000 | 0 | 7286 | 5906 | 0 | -0.071 [-0.094; -0.048] |
| BNB | 30000 | 238 | 2326 | 10866 | 0 | -0.071 [-0.094; -0.048] |
| INJ | 1500 | 0 | 9403 | 1306 | 0 | -0.039 [-0.187; +0.114] |
| INJ | 6000 | 6 | 3685 | 7024 | 0 | -0.039 [-0.187; +0.114] |
| INJ | 30000 | 246 | 257 | 10452 | 0 | -0.039 [-0.187; +0.114] |

Aumentare soltanto la storia trasforma la causa da assenza del livello a livello scaduto; KNOWN, ahead inizializzato, fill e opportunità restano esattamente identici. Una finestra 30000 ms non è disponibile nelle prime 224/238/246 righe;6000 ms è parziale in 6 righe INJ. Non sono inventati eventi precedenti al raw. Il confronto comune con storia 30 s completa usa 17650/17684/17652 righe e conferma identità degli outcome fra baseline/history. Finestre parziali non sono presentate come supporto completo.

### Metriche complete dei 21 scenari

| Simbolo | Scenario | ESTIMATED L2 % | Fill prezzo/through | Opp record/eventi | Eventi fill | Per-fill 1 s/5 s descrittivo | Dedup 1 s [IC95] | Dedup 5 s [IC95] |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ENA | baseline | 0.00% | 850/1729 | 1054/72 | 365 | -2.697/-2.663 | -1.969 [-3.173; -0.836] | -1.878 [-2.990; -0.663] |
| ENA | ttl 5000 | 0.00% | 869/1729 | 981/67 | 367 | -2.681/-2.691 | -1.955 [-3.169; -0.817] | -1.866 [-2.973; -0.658] |
| ENA | ttl 15000 | 0.00% | 869/1729 | 981/67 | 367 | -2.681/-2.691 | -1.955 [-3.169; -0.817] | -1.866 [-2.973; -0.658] |
| ENA | ttl 60000 | 0.00% | 869/1729 | 981/67 | 367 | -2.681/-2.691 | -1.955 [-3.169; -0.817] | -1.866 [-2.973; -0.658] |
| ENA | history 6000 | 0.00% | 850/1729 | 1054/72 | 365 | -2.697/-2.663 | -1.969 [-3.173; -0.836] | -1.878 [-2.990; -0.663] |
| ENA | history 30000 | 0.00% | 850/1729 | 1054/72 | 365 | -2.697/-2.663 | -1.969 [-3.173; -0.836] | -1.878 [-2.990; -0.663] |
| ENA | continuity | 91.28% | 1278/1716 | 2/2 | 385 | -2.295/-2.331 | -1.878 [-3.032; -0.793] | -1.784 [-2.823; -0.646] |
| BNB | baseline | 0.00% | 715/2575 | 3703/175 | 435 | -0.838/-0.991 | -0.553 [-0.748; -0.360] | -0.670 [-0.922; -0.407] |
| BNB | ttl 5000 | 0.00% | 732/2575 | 3553/170 | 436 | -0.833/-0.986 | -0.552 [-0.745; -0.359] | -0.668 [-0.920; -0.407] |
| BNB | ttl 15000 | 0.00% | 732/2575 | 3553/170 | 436 | -0.833/-0.986 | -0.552 [-0.745; -0.359] | -0.668 [-0.920; -0.407] |
| BNB | ttl 60000 | 0.00% | 732/2575 | 3553/170 | 436 | -0.833/-0.986 | -0.552 [-0.745; -0.359] | -0.668 [-0.920; -0.407] |
| BNB | history 6000 | 0.00% | 715/2575 | 3703/175 | 435 | -0.838/-0.991 | -0.553 [-0.748; -0.360] | -0.670 [-0.922; -0.407] |
| BNB | history 30000 | 0.00% | 715/2575 | 3703/175 | 435 | -0.838/-0.991 | -0.553 [-0.748; -0.360] | -0.670 [-0.922; -0.407] |
| BNB | continuity | 92.38% | 1081/2486 | 68/6 | 458 | -0.763/-0.973 | -0.556 [-0.743; -0.373] | -0.700 [-0.952; -0.454] |
| INJ | baseline | 0.00% | 1039/1448 | 1095/57 | 302 | -1.318/-1.056 | -1.134 [-2.852; +0.535] | -0.990 [-3.014; +0.904] |
| INJ | ttl 5000 | 0.00% | 1047/1448 | 979/49 | 302 | -1.314/-1.054 | -1.134 [-2.852; +0.535] | -0.990 [-3.014; +0.904] |
| INJ | ttl 15000 | 0.00% | 1047/1448 | 979/49 | 302 | -1.314/-1.054 | -1.134 [-2.852; +0.535] | -0.990 [-3.014; +0.904] |
| INJ | ttl 60000 | 0.00% | 1047/1448 | 979/49 | 302 | -1.314/-1.054 | -1.134 [-2.852; +0.535] | -0.990 [-3.014; +0.904] |
| INJ | history 6000 | 0.00% | 1039/1448 | 1095/57 | 302 | -1.318/-1.056 | -1.134 [-2.852; +0.535] | -0.990 [-3.014; +0.904] |
| INJ | history 30000 | 0.00% | 1039/1448 | 1095/57 | 302 | -1.318/-1.056 | -1.134 [-2.852; +0.535] | -0.990 [-3.014; +0.904] |
| INJ | continuity | 91.23% | 1085/1426 | 0/0 | 304 | -1.260/-0.994 | -1.131 [-2.829; +0.530] | -0.995 [-3.004; +0.904] |

Il per-fill è una media descrittiva sovrapposta, non una stima indipendente; IC primarie sulle unità dedup e decisione. Stati UNKNOWN/fill rate e quantità sono riportati nelle tabelle sopra e nei risultati JSON.

## 7. Variante con continuità attestata: recupero L2 e sensibilità economica

`ContinuityExchange`, isolato nella cartella diagnostica, conserva il matching nativo. Il seed completo precedente al bordo sinistro recupera i livelli statici; `_fresh_level` può mantenere il livello se lo snapshot attuale copre il prezzo e la continuità è verificata nel perimetro registrato. Gap, perdita di copertura, top incoerente e stato ambiguo degradano le code a UNKNOWN. Non vengono creati prezzi assenti né conoscenze di quantità fuori banda. Non è semplicemente un TTL infinito: usa anche un seed autorevole e invalidazione. Mantiene gli update differenziali originali, quindi il finding T9 resta aperto.

Residui UNKNOWN all'arrivo 2 ENA e 4 BNB: disaccordo del top ticker rispetto all'ultima snapshot nell'intervallo successivo a essa, non gap di sequenza wire dimostrati; sono etichettati BROKEN_CONTINUITY perché quel tratto non può essere mantenuto come stato valido. Opportunità BNB68 anche con soli 4 UNKNOWN all'arrivo: altre code diventano ignote durante la vita dell'ordine. Non confondere stato iniziale e stato al trade.

| Simbolo | UNKNOWN n / % maker | ESTIMATED_FROM_L2 n / % | KNOWN_BY_MODEL n | Fill prezzo / through | Opportunità record / eventi | Fill rate |
| --- | --- | --- | --- | --- | --- | --- |
| ENA | 2 / 0.011% | 16247 / 91.28% | 1551 | 1278 / 1716 | 2 / 2 | 12.17% |
| BNB | 4 / 0.022% | 16445 / 92.38% | 1352 | 1081 / 2486 | 68 / 6 | 11.32% |
| INJ | 0 / 0.000% | 16296 / 91.23% | 1567 | 1085 / 1426 | 0 / 0 | 9.63% |

| Simbolo | Markout dedup 1 s [IC95] | Markout dedup 5 s [IC95] | bps/decisione [IC95] | Δ decisione appaiato [IC95] |
| --- | --- | --- | --- | --- |
| ENA | -1.878 [-3.032; -0.793] | -1.784 [-2.823; -0.646] | -0.184 [-0.308; -0.079] | +0.044 [-0.001; +0.106] |
| BNB | -0.556 [-0.743; -0.373] | -0.700 [-0.952; -0.454] | -0.078 [-0.104; -0.051] | -0.007 [-0.022; +0.003] |
| INJ | -1.131 [-2.829; +0.530] | -0.995 [-3.004; +0.904] | -0.036 [-0.185; +0.121] | +0.004 [-0.006; +0.017] |

| Simbolo | Eventi baseline→C | Comuni / aggiunti / rimossi | Δ dedup 5 s appaiato [IC95] | Δ decisione con storia 30 s completa [IC95] |
| --- | --- | --- | --- | --- |
| ENA | 365→385 | 363 / 22 / 2 | +0.094 [-0.042; +0.255] | +0.044 [-0.001; +0.105] |
| BNB | 435→458 | 435 / 23 / 0 | -0.030 [-0.091; +0.015] | -0.007 [-0.022; +0.003] |
| INJ | 302→304 | 302 / 2 / 0 | -0.004 [-0.012; +0.012] | +0.004 [-0.006; +0.018] |

Frequenza: fill rate cresce di 1,36/1,30/0,20 punti percentuali ENA/BNB/INJ; fill al prezzo+428/+366/+46, through−13/−89/−22. Più fill al prezzo anticipano/esauriscono residui che altrimenti ricevevano trade-through. Non si devono sommare opportunità nuove ai fill vecchi senza rifare il matching.

Composizione: pochi eventi distinti aggiunti rispetto alle molte righe controfattuali. Sui common events il markout cambia di 0 esatto: stesso timestamp/prezzo, stesso ticker futuro. Cambiano composizione, molteplicità e quantità, non il mercato di un identico evento. Il per-decisione migliora 19,15% suENA, peggiora 9,58% suBNB, migliora 9,15% suINJ; **tutte le ICΔ includono 0**, come quelle dedup. Il recupero quasi completo degli stati non implica un recupero corrispondente del markout.

La soglia di materialità preregistrata è recupero>=50% con ICΔ che esclude 0, oppure cambio segno/conclusione IC dedup 5 s o decisione. Nessuno dei tre la soddisfa nella famiglia eseguita. Il finding T9 impedisce di interpretare la variante come quantificazione calibrata della distorsione reale.

| Simbolo | Scenario | Classe condizionata | Eventi | Dedup 1 s [IC95] | Dedup 5 s [IC95] |
| --- | --- | --- | --- | --- | --- |
| ENA | baseline | AT_PRICE_KNOWN | 133 | -0.494 [-1.242; +0.119] | -0.755 [-2.268; +0.406] |
| ENA | baseline | TRADE_THROUGH | 232 | -2.815 [-4.413; -1.398] | -2.521 [-3.880; -1.069] |
| ENA | continuity | AT_PRICE_KNOWN | 153 | -0.456 [-1.083; +0.070] | -0.666 [-1.984; +0.305] |
| ENA | continuity | TRADE_THROUGH | 232 | -2.815 [-4.413; -1.398] | -2.521 [-3.880; -1.069] |
| BNB | baseline | AT_PRICE_KNOWN | 119 | +0.107 [-0.006; +0.223] | -0.042 [-0.312; +0.237] |
| BNB | baseline | TRADE_THROUGH | 316 | -0.802 [-1.034; -0.575] | -0.906 [-1.200; -0.612] |
| BNB | continuity | AT_PRICE_KNOWN | 142 | -0.007 [-0.125; +0.123] | -0.242 [-0.486; +0.027] |
| BNB | continuity | TRADE_THROUGH | 316 | -0.802 [-1.034; -0.575] | -0.906 [-1.200; -0.612] |
| INJ | baseline | AT_PRICE_KNOWN | 128 | +1.402 [+0.451; +2.453] | +0.847 [-0.924; +2.579] |
| INJ | baseline | TRADE_THROUGH | 174 | -3.000 [-5.397; -0.677] | -2.342 [-4.591; -0.089] |
| INJ | continuity | AT_PRICE_KNOWN | 130 | +1.371 [+0.407; +2.410] | +0.809 [-0.960; +2.545] |
| INJ | continuity | TRADE_THROUGH | 174 | -3.000 [-5.397; -0.677] | -2.342 [-4.591; -0.089] |

Anche il markout condizionato cambia per composizione della classe; nessun markout degli stessi common events cambia. La classificazione prezzo/through e la dedup conservano il contratto Audit 02: lato/prezzo/timestamp exchange al millisecondo; trade diversi nello stesso millisecondo non sono unità wire identificate separatamente.

## 8. Programma non sovrapposto e unità economiche

| Simbolo | Scenario | Decisioni stride 5 s | Eventi | Dedup 5 s [IC95] | bps/decisione [IC95] | Δ decisione appaiato [IC95] |
| --- | --- | --- | --- | --- | --- | --- |
| ENA | baseline = history 6/30 s | 716 | 85 | -2.352 [-3.582; -1.133] | -0.245 [-0.417; -0.099] | +0.000 [+0.000; +0.000] |
| ENA | TTL 5/15/60 s | 716 | 86 | -2.343 [-3.566; -1.139] | -0.247 [-0.418; -0.102] | -0.002 [-0.007; +0.000] |
| ENA | continuità | 716 | 102 | -2.066 [-3.580; -0.751] | -0.215 [-0.379; -0.079] | +0.029 [+0.001; +0.084] |
| BNB | baseline = history 6/30 s | 718 | 108 | -1.051 [-1.350; -0.738] | -0.070 [-0.096; -0.044] | +0.000 [+0.000; +0.000] |
| BNB | TTL 5/15/60 s | 718 | 110 | -1.031 [-1.305; -0.733] | -0.070 [-0.096; -0.044] | +0.000 [+0.000; +0.000] |
| BNB | continuità | 718 | 117 | -0.989 [-1.240; -0.705] | -0.075 [-0.105; -0.048] | -0.006 [-0.026; +0.008] |
| INJ | baseline = history 6/30 s | 716 | 86 | -0.508 [-2.411; +1.391] | -0.026 [-0.195; +0.144] | +0.000 [+0.000; +0.000] |
| INJ | TTL 5/15/60 s | 716 | 88 | -0.474 [-2.394; +1.440] | -0.023 [-0.199; +0.152] | +0.003 [-0.030; +0.039] |
| INJ | continuità | 716 | 89 | -0.476 [-2.357; +1.417] | -0.024 [-0.199; +0.152] | +0.002 [-0.031; +0.039] |

Il programma conserva il segno negativo perENA/BNB;INJ include 0. ENA ha una piccola Δ positiva appaiata nel programma [+0,000659;+0,083632], senza cambiare conclusione: non è il risultato primario e non prova profitto. L'unità per fill sovrappesa trade condivisi fra decisioni; la dedup misura eventi, la decisione combina frequenza/quantità e markout. Nessuna delle unità integra inventario, capitale impegnato, fee, uscita o liquidazione; non costituisce P&L.

I file risultati riportano anche per-fill, pesato per notional, notional per decisione, conteggi di blocchi e missing-markout. Tutti i markout dedup 1 s/5 s osservati negli scenari completi hanno missing=0. Blocchi con fill 29 nelle baseline; la variante BNB porta 30 blocchi dedup, senza modificare la sessione.

## 9. Test di falsificazione e risultati

| Test | Verifica | Esito |
| --- | --- | --- |
| T1 | Livello statico continuo >1 s: baseline UNKNOWN; variante ahead 10 estimata | PASS |
| T2 | Gap ticker: coda precedente degradata UNKNOWN; trade registrato come opportunità | PASS |
| T3 | Prezzo esce dalla copertura: coda non conservata artificialmente | PASS |
| T4 | Trade pre-arrivo 10−3=7; trade 8→fill parziale 1; cancel impedisce fill successivo | PASS |
| T5 | CROSSED produce zero realizzazioni MAKER_VALID per ogni TTL | PASS |
| T6 | TTL 60000 senza update nel preload resta UNKNOWN, non recupera eventi assenti | PASS |
| T7 | Mutazione snapshot futura non cambia proof/source al presente D | PASS |
| T8 | Native baseline sintetica +53694 righe reali, uguaglianza esatta | PASS |
| T9 aggiuntivo | Snapshot invariata dopo trade: quantità 10 osservata, ahead 4 inizializzato | GAP RIPRODOTTO; test della riproduzione PASS |

T9 è stato aggiunto soltanto dopo il finding quantitativo L2/ahead; non cambia protocollo economico, scenari o codice del matching. Esiti in `falsification.log`, `snapshot_quantity_test.log`; suite e confronto storico in `full_suite.log`, `suite_comparison.json`, `runtime_attestation.log`. Nessuna asserzione o suite esistente indebolita.

## 10. Finding classificati

| ID | Classe | Finding / evidenza | Implicazione |
| --- | --- | --- | --- |
| F1 | MODEL_FIDELITY_GAP | Seed mancante nel preload snapshot-diff;T6 e 87–92% UNKNOWN con livello assente dal Paper | La causa non è il solo TTL; possibile recuperare osservabilità L2, non vera FIFO |
| F2 | PARAMETER_SENSITIVITY | TTL non calibrato;TTL 1→5/15/60 s cambia initialized 1600/996/1306 ma quasi nessuna economia | Non giustifica patch TTL produttiva sulla base del markout |
| F3 | MODEL_FIDELITY_GAP | T9: consumo antecedente a snapshot invariata conservato;188/733/23 casi nella variante | La continuità non basta; ahead può essere troppo bassa, fill troppo ottimista |
| F4 | OBSERVABILITY_LIMIT | Tail nonce senza tutti i range wire; quantità L2 senza posizione FIFO/cancellazioni/hidden | Continuità attestata e queue estimata sono evidenze differenti |
| F5 | NO_ISSUE | Contratto nativo:TTL configurabile,griglia/volume,residui/cancel;baseline eT1–T8 coerenti | Nessun nuovo CONFIRMED_LOGIC_BUG del PaperExchange frozen dimostrato |
| F6 | MODEL_FIDELITY_GAP | Audit 02 confonde ultimo update globale con causa del motore;100% presenza vero,100% STALE nativo falso | Correggere interpretazione nel nuovo report;storico non modificato |

Nessun finding è promosso a `CONFIRMED_LOGIC_BUG` del motore soltanto perché la sua prudenza riduce fill. T9 è confermato come errore metodologico dell'input differenziale rispetto alla snapshot disponibile, non violazione del contratto Paper quando riceve soltanto i vecchi update. I known native non sono garanzie di quantità o posizione FIFO reali.

## 11. Limiti residui e classificazione conclusiva

La continuità della depth è attestata e coerente con le sorgenti frozen, non interamente ridimostrata da wire originali. Le snapshot 100 bps non osservano il mercato fuori copertura. Snapshot/trade condividono risoluzione millisecondo, con priorità Paper convenzionale. Il replay ER02E usa timing exchange dei market events, non è una run causale Paper V2 con disponibilità di ogni byte. Decisioni e seed rispettano la ricezione entro D, ma quantità/esecuzioni all'arrivo sono esiti successivi offline.

La coda reale non è identificabile da L2; la variante eredita assunzioni sui cancel e il finding T9. Non sono stati calibrati parametri, probabilità o intervalli FIFO. Nessun risultato dimostra che correggere l'adapter renderebbe positiva A, né che il bias individuato sia un bound superiore/inferiore. Una sola sessione 30 min, pochi blocchi, nessuna integrazione inventario/capitale/costi;INJ resta scarsamente identificato.

**Risposta finale:** il TTL per livello può scartare un'informazione L2 ancora osservabile, ma nella baseline la perdita dominante è l'importazione incompleta dello stato. Le sensitività univariate non dimostrano impatto materiale sulla conclusione economica; il recupero con seed/continuità modifica i fill ma non rende positiva A. La vera entità della distorsione di esecuzione rimane `NOT_IDENTIFIABLE`, anche per il gap T9. ENA/BNB sono negativi robusti **entro gli scenari eseguiti**;INJ è inconclusivo. Non si estende questa robustezza a ogni modello possibile o al mercato reale.

## 12. Un solo intervento successivo prioritario

**Qualificare offline l'adapter research snapshot→Paper per l'inizializzazione da quantità L2 corrente, prima di modificare il TTL produttivo.** Il prossimo test deve legare seed e snapshot ricevute al consumo dei trade, anche quando una nuova snapshot osserva la stessa quantità, evitando di scontare nuovamente trade precedenti alla snapshot. Conservare invalidazione su gap/copertura e la distinzione ESTIMATED_FROM_L2/FIFO reale; poi ripetere la famiglia preregistrata appaiata sulle stesse decisioni. È un unico intervento circoscritto al harness, motivato da T6/T9, non una nuova strategia. Nessuna patch applicata in questo audit.

## 13. Artefatti, hash e riproduzione

Cartella diagnostica: `C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/outputs/economic_code_audit_03`. Il report è consegnato anche come nuovo file non committato in `research/ECONOMIC_CODE_AUDIT_03_BOOK_CONTINUITY_QUEUE.md`.

| File | SHA256 | Congelamento |
| --- | --- | --- |
| PROTOCOL.md | eb58ef2948fde956a3c7d1780663c388bb395924c140ec9a920d3f3a38a40c5c | prima degli scenari |
| harness.py | 94eeb4d65b2f754c577eb0246a0b59e226671c5b9ceb63d455ab7853569cd76d | prima degli scenari |
| test_audit03.py | b9deed680f8e9a614f4aa3437f3a8a4016b505af33dca9021f58d319bd3ee4ae | prima degli scenari |
| baseline.py | 0c9aade5ed6ebd46acaf265e83157901ed04b8414adb81abe97336da9f5d0b81 | Gate0 |
| postprocess.py | 4c998b3655a805eef167bfaeddad4b1ab743ee0a633d3b7308f7f84b4c26db0f | diagnostica successiva, nessuna selezione scenario |
| quantity_gap.py | e4ba24a6187a5a8da6d67f5742f7dfa56d75421a99885327ee55d5160a2383fc | diagnostica successiva, nessuna selezione scenario |
| test_snapshot_quantity_gap.py | e4db4245bec1d65af0bd7a5c7dee645e5cb3ea00bd51ff403fa6dfa2873d57ce | diagnostica successiva, nessuna selezione scenario |
| conditional_metrics.py | 5b26df207ab5c16d139a2fbaf6e0e8a03b8e79b80da46443ebcc9f1a6b9ec4ae | diagnostica successiva, nessuna selezione scenario |

Manifest input `historical_hash_checks.json`; integrità corrente `source_attestation.json`; protocollo `frozen_protocol_hashes.json`; baseline `baseline.json`, `*.baseline.rows.json`; tutte le 21 serie `*.{scenario}.rows.json` e `*.results.json`; fonti UNKNOWN `*.global_unknown_sources.json`; confronti appaiati/supporto comune `additional_analysis.json`; gap quantità `quantity_gap.json`, `*.quantity_gap.rows.json`.

`preserved_hashes.json` + `preservation_check.json`:784 file preesistenti controllati,0 cambiati, comprese produzione, modifiche locali e artefatti storici. Output nuovi separati. HEAD e working tree finali riportati in `final_git_state.txt`; soltanto il nuovo report è aggiunto alla repository, nessun commit/push.

Per riprodurre senza sovrascrivere gli output usare una nuova directory con copie dei soli script e protocollo, senza gli output già prodotti. Runtime `stark_runtime/py3.14.7-sqlite3.54.0/python.exe`, opzioni `-X utf8 -B` (e `-s` per l'attestazione runtime). Ordine: `baseline.py`, `test_audit03.py`, congelamento hash, `harness.py ENA/BNB/INJ`, `postprocess.py`, `test_snapshot_quantity_gap.py`, `quantity_gap.py`, `conditional_metrics.py`, `generate_report.py`. Gli script dipendono esclusivamente dai percorsi locali storici riportati nel sorgente; nessuna modalità live.

Audit concluso. Nessuna modifica automatica proposta è stata applicata.
