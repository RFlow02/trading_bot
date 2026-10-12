# ECONOMIC CODE AUDIT 04 — Snapshot Consistency, Queue Accounting & Economic Revalidation

**SOFTWARE: `ADAPTER_GAP_CORRECTED`, nel perimetro dichiarato dell'harness offline.** Seed autorevole e aggiornamenti completi delle quantità correggono F1/T9 senza modificare il motore frozen. Dieci regressioni richieste, equivalenza completa/proiettata e controlli su tutte le inizializzazioni ricostruibili sono superati.

**ECONOMICS: `NOT_IDENTIFIABLE` complessivo.** ENA e BNB restano `NEGATIVE_ROBUST_WITHIN_TESTED_MODELS`; INJ resta `NOT_IDENTIFIABLE`. La correzione della snapshot cambia molto poco il risultato rispetto a CONTINUITY_V1: non fa emergere un edge. Le piccole differenze e la loro non significatività non costituiscono prova di equivalenza dei modelli o della vera esecuzione.

Repository `RFlow02/trading_bot`, HEAD locale `44d794f30d6ff85e80b3d5eac81bee42151dc697`. Solo registrazioni ER02E già disponibili; nessun accesso MEXC, nuova acquisizione, ordine reale o Paper operativo. Nessuna modifica a Quote Engine, PaperExchange, OMS, Risk, Accounting, Recovery o strategie. Solo nuovi script/test/output isolati e questo nuovo report; nessun commit o push.

## 1. Integrità delle sorgenti e riproduzione delle baseline

Letti AGENTS.md, Audit 03, script/output di Audit 03/02 ed ER02E. Le modifiche locali iniziali restano separate: `market_universe_updated.py`, `run_tests.py`, cartella `Claude outputs/`, report Audit 03 non tracciato. Nessun reset o sovrascrittura.

Verificate 218 voci dei manifest, comprese tutte le 62 voci di `Audit03/outputs.sha256`; 848 file preesistenti registrati per il controllo di preservazione. Raw ER02E SHA256 `3904b10d3b2cd6692d33f45569b94e34f96d1f21f5670bcdf5ec3ca5bab30107`. Runtime Python 3.14.7, ccxt 4.5.78; verificati nuovamente i tre source-pin delle classi installate tramite `verify_installed_source`, senza istanziare exchange connessi. Il perimetro dei cinque file di capture/supervisione e dei moduli produttivi è coperto dai hash preservati.

BASELINE e CONTINUITY_V1 sono rieseguiti con il modulo Audit 03 in sola lettura. **Uguaglianza esatta di tutte le righe, diagnostiche, quantità, fill, opportunità, statistiche e IC**: 53.694 righe per scenario, 107.388 complessive. Zero tolleranza nel confronto. La successiva traccia passiva ripete e verifica nuovamente le stesse righe senza cambiarle.

Suite produttiva: 3.437 test, 2 FAIL e 6 ERROR storici Research, stessi nomi e traceback di Audit 03; zero nuovi fallimenti e nessun test saltato con avvio `-s`. La suite non è interamente verde. Le regressioni nuove sono tutte superate e nessun test esistente è stato modificato.

| Mercato | Decisioni totali | MAKER_VALID / CROSSED | Baseline bps/decisione [IC95] | CONTINUITY_V1 bps/decisione [IC95] |
| --- | --- | --- | --- | --- |
| ENA | 17874 | 17800 / 74 | -0.228 [-0.376; -0.100] | -0.184 [-0.308; -0.079] |
| BNB | 17922 | 17801 / 121 | -0.071 [-0.094; -0.048] | -0.078 [-0.104; -0.051] |
| INJ | 17898 | 17863 / 35 | -0.039 [-0.187; +0.114] | -0.036 [-0.185; +0.121] |

## 2. Root cause di T9 e priorità temporali

Sequenza deterministica: snapshot 10 a t=0; trade 6 a t=100; nuova snapshot 10 a t=2000; arrivo a t=2500. Il vecchio [micro02d.derive_events](C:/Users/flavi/Documents/Python/Progetti/stark_evidence/econ_research_02d/micro02d.py:161) emette soltanto quantità cambiate. La seconda fotografia non genera BookLevelUpdate e resta il consumo di 6 unità del vecchio livello, producendo ahead 4 nel modello continuo.

[PaperBookState.apply_update](C:/Users/flavi/Documents/Python/Progetti/trading_bot/paper_execution/paper_files/book_state.py:16) resetta correttamente traded_since_update quando riceve un update. [record_trade](C:/Users/flavi/Documents/Python/Progetti/trading_bot/paper_execution/paper_files/book_state.py:36) accumula il consumo successivo; [_process_place_arrival](C:/Users/flavi/Documents/Python/Progetti/trading_bot/paper_execution/paper_files/paper_exchange.py:276) inizializza max(0,displayed-consumed). **Il difetto è l'input omesso dall'adapter**, non una violazione del contratto del PaperExchange.

[micro02d.simulate](C:/Users/flavi/Documents/Python/Progetti/stark_evidence/econ_research_02d/micro02d.py:188) avvia inoltre un exchange senza seed completo, usando soltanto eventi in `(arrival-1500,end]`. Questo è F1. CONTINUITY_V1 importa già un seed e conserva quantità con continuità, ma usa ancora il diff e conserva T9.

La priorità effettiva frozen è MARKET_TRADE=0, BOOK/TOP=1, PLACE=2: **i trade dello stesso millisecondo precedono gli update del book**. L'ordine d'inserimento “books before trades” nel vecchio derive_events non cambia questa priorità. La diagnostica quantità di Audit 03 includeva anche ts==snapshot come consumo post-snapshot; in Audit 04 il controllo nativo usa ts>snapshot, e i tie vengono trattati separatamente. Nessun report storico è riscritto.

## 3. Correzione esatta e semantica della coda

`snapshot_adapter.py` introduce `SnapshotContext`, `compile_events`, `PrefixView`, `SnapshotExchange` e `simulate`, esclusivamente fuori dal codice produttivo.

1. Seleziona il seed completo validato più recente prima di arrival−1500 ms e già ricevuto entro D; in assenza di seed idoneo rifiuta la simulazione. La fonte conserva linea raw, nonce, lineage, timestamp exchange e ricezione monotonic.
2. Emette ogni quantità positiva osservata a ogni nuova snapshot, **anche quando invariata**. Applica quindi il normale BookLevelUpdate, facendo azzerare dal motore il consumo antecedente alla nuova fotografia.
3. Emette quantità zero soltanto per rimozioni osservabili nella banda corrente. Se il prezzo esce dalla copertura, mantiene UNKNOWN; nessuna assenza fuori banda viene trasformata in liquidità zero.
4. Mantiene il contratto interno storico di 90 bps all'interno dei 100 bps registrati. “Replay completo” significa completo in questo perimetro dichiarato; non rappresenta tutta la profondità del mercato.
5. Invalida conoscenza su gap, recovery non qualificata, assenza di heartbeat, top incoerente o perdita di copertura. Il loader storico accetta soltanto catture qualificate; i test verificano anche intervalli espliciti di invalidità e recupero qualificato.
6. Durante un trade non consulta la fotografia successiva dello stesso millisecondo come se fosse già pubblicata. Non sposta timestamp né altera priorità native.
7. Deduplica soltanto la riemissione della stessa identità di fonte; conflitti sulla stessa identità sono errori. Due print identici su linee distinte restano entrambi presenti. Non deduplica per euristica prezzo/quantità/timestamp.

Matching, formula ahead, griglia delle quantità, volume condiviso, fill parziali, residui, cancel e trade-through restano nativi. La sottoclasse esterna conserva la supervisione di conoscenza del modello continuo; non modifica il calcolo dei fill o forza ahead a un valore atteso.

Una nuova snapshot può aggiornare il totale visibile e il contatore di consumo, ma **non aumenta o reinizializza la FIFO degli ordini già arrivati**: rimangono le regole native di riduzione/UNKNOWN. La quantità L2 è osservata; ahead è stimata; FIFO reale, cancellazioni davanti e hidden liquidity non sono identificate. Le tre etichette KNOWN_BY_MODEL/ESTIMATED_FROM_L2/UNKNOWN restano diagnostiche esterne, senza modifica a enum/schema frozen.

| Mercato | Controlli ahead ricostruibile, primario | Mismatch | Arrivi T9 corretti vs V1 | Reset invariati: siti unici / occorrenze | Siti con consumo strettamente anteriore |
| --- | --- | --- | --- | --- | --- |
| ENA | 15731 | 0 | 188 | 33 / 648 | 33 |
| BNB | 15451 | 0 | 733 | 121 / 2934 | 120 |
| INJ | 15572 | 0 | 23 | 10 / 111 | 10 |

Sono corretti tutti i 944 arrivi precedentemente segnalati (188/733/23); 46.754 verifiche identificabili nel primario e altrettante nella sensibilità, zero mismatch. I controlli includono le traiettorie ricostruibili prima dell'eventuale filtro MAKER_VALID; non sono 46.754 FIFO reali osservate. “Sito” = linea snapshot+timestamp+lato+prezzo, deduplicato fra ordini controfattuali; “occorrenza” conta le diverse simulazioni sovrapposte, non opportunità monetizzabili aggiuntive.

## 4. Test deterministici, causalità ed equivalenza

| Test | Risultato verificato | Esito |
| --- | --- | --- |
| T1 | 10→trade 6→snapshot 10→arrivo: ahead10, consumo0 | PASS |
| T2 | Snapshot10→trade 6 senza nuova fotografia: ahead 4, consumo6 una volta | PASS |
| T3 | 10→trade 6→snapshot7→arrivo: ahead7, consumo0 | PASS |
| T4 | Prezzo fuori copertura: UNKNOWN, nessuno zero inventato | PASS |
| T5 | Gap/recupero non qualificato UNKNOWN; nuova snapshot qualificata abilita nuovi arrivi, non recupera FIFO vecchie | PASS |
| T6 | Trade-before-book nativo: ahead10; fotografia prima del trade in fixture distinta:4; tie prudente UNKNOWN | PASS |
| T7 | Mutazione di dati futuri non cambia seed/fonte D/ahead iniziale | PASS |
| T8 | CROSSED produce zero fill economici MAKER_VALID | PASS |
| T9 | Hash dei file/output legacy invariati | PASS |
| T10 | Stessa fonte una volta; print identici con fonti distinte entrambi; conflitti rifiutati | PASS |
| Oracle | 36 confronti sintetici completi/proiettati, incluse due modalità temporali | PASS |
| Regressione diagnostica aggiuntiva | Print al prezzo non causativo nello stesso ms non deve rinominare un trade-through | GAP legacy RIPRODOTTO; nuova classificazione corretta |

Undici metodi nel test dell'adapter (T1–T10 e oracle), più una regressione motivata dalla discrepanza di classe rilevata. Test esistenti integri. Il no-lookahead riguarda decisione, seed e stato iniziale; gli eventi successivi possono naturalmente cambiare esiti e markout futuri.

L'oracle emette tutte le quantità nel perimetro; la proiezione omette soltanto livelli incapaci di influenzare l'ordine o contraddire EMPTY. Confrontati esattamente known/ahead, quantità, fill, opportunità, fonti causative e intero ordine finale. Validazione aggiuntiva su casi reali scelti prima dei risultati economici:

| Mercato | Confronti reali | Mismatch | Tempo full mediano ms | Tempo proiettato mediano ms |
| --- | --- | --- | --- | --- |
| ENA | 22 | 0 | 243.34 | 4.08 |
| BNB | 28 | 0 | 2905.06 | 11.35 |
| INJ | 22 | 0 | 266.14 | 4.56 |

72 confronti reali complessivi, zero differenze. Campioni includono estremi/posizioni temporali, casi T9 e periodi di timestamp coincidenti; tempi empirici su questo PC, non garanzie di worst case. La proiezione rende sostenibile il replay senza cambiare il matcher.

## 5. Esperimento congelato, unità statistiche e denominatori

Protocollo e sette script congelati prima del primo calcolo economico nuovo, hash in frozen_hashes.json. Quattro modelli fissati: BASELINE, CONTINUITY_V1, SNAPSHOT_CONSISTENT primario, SNAPSHOT_NATIVE_PRIORITY sensibilità separata. Nessun TTL/parametro scelto in base al markout.

Stesse decisioni e prezzi A al touch, notional 20 USDT arrotondato alla griglia originale, Q0 upper, griglia 200 ms, route 65 ms, arrivo 40 ms, ack 70 ms, lifetime 4600 ms, cancel 30/60 ms, stride 5 s, stato MAKER_VALID originale. Nove campi immutabili sono verificati per ogni nuova riga. Ordini controfattuali in memoria, non ordini operativi. Quattro serie ×53.694 =214.776 righe; le tracce passive sono controlli aggiuntivi sugli stessi replay.

UNKNOWN e L2 initialization usano i soli MAKER_VALID (17.800/17.801/17.863); fill rate e risultato per decisione tutte le righe, con CROSSED=0 come le baseline. Dedup(side,exchange_ms,fill_price), evento assegnato a D più precoce. L2 initialized è etichetta modellistica e può includere zero osservabile; il sottoinsieme con livello positivo presente è riportato separatamente.

Markout 1/5 s dal mid ticker ultimo≤t+h e age≤1000 ms, segno BID+/ASK−; risultato per decisione=Σ(fill notional×markout5 s)/20. Rapporto pesato per notional riportato separatamente. Bootstrap temporale60 s, 2.000 ricampionamenti,seed 9; confronti per decisione/programma appaiati sulle stesse righe e blocchi, dedup come differenza nello stesso resampling. IC95 nominali/esplorative, non family-wise. Nessun missing markout nei fill e negli eventi degli scenari eseguiti.

La griglia 200 ms è un insieme di ordini indipendenti: non può essere sommata come programma con capitale disponibile e volume riusato. Il programma stride 5 s/lato non sovrappone ordini: vita effettiva all'arrivo4620–4621 ms. Non integra inventario né capitale reale.

## 6. Conteggi e frequenza dei quattro scenari

| Mercato | Scenario | Tutte / MAKER_VALID | UNKNOWN arrivo | ESTIMATED L2 | Livello positivo noto nel modello | Fill prezzo / through, causa nativa | Fill rate% [IC95] | Eventi fill dedup | Opp record / dedup |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ENA | BASELINE | 17874 / 17800 | 12754 | 0 | 2977 | 644 / 1935 | +10.81 [+8.30; +13.30] | 365 | 1054 / 72 |
| ENA | CONTINUITY_V1 | 17874 / 17800 | 2 | 16247 | 15731 | 1072 / 1922 | +12.17 [+9.00; +15.35] | 385 | 2 / 2 |
| ENA | SNAPSHOT_CONSISTENT | 17874 / 17800 | 2 | 16247 | 15731 | 1055 / 1922 | +12.16 [+9.00; +15.32] | 382 | 2 / 2 |
| ENA | SNAPSHOT_NATIVE_PRIORITY | 17874 / 17800 | 2 | 16247 | 15731 | 1055 / 1922 | +12.16 [+9.00; +15.32] | 382 | 2 / 2 |
| BNB | BASELINE | 17922 / 17801 | 13192 | 0 | 2260 | 523 / 2767 | +10.02 [+8.18; +11.75] | 435 | 3703 / 175 |
| BNB | CONTINUITY_V1 | 17922 / 17801 | 4 | 16445 | 15451 | 889 / 2678 | +11.32 [+9.26; +13.35] | 458 | 68 / 6 |
| BNB | SNAPSHOT_CONSISTENT | 17922 / 17801 | 4 | 16445 | 15451 | 831 / 2683 | +11.22 [+9.15; +13.27] | 453 | 91 / 7 |
| BNB | SNAPSHOT_NATIVE_PRIORITY | 17922 / 17801 | 4 | 16445 | 15451 | 831 / 2683 | +11.22 [+9.15; +13.27] | 453 | 68 / 6 |
| INJ | BASELINE | 17898 / 17863 | 10709 | 0 | 4863 | 889 / 1598 | +9.43 [+6.65; +12.65] | 302 | 1095 / 57 |
| INJ | CONTINUITY_V1 | 17898 / 17863 | 0 | 16296 | 15572 | 935 / 1576 | +9.63 [+6.80; +12.89] | 304 | 0 / 0 |
| INJ | SNAPSHOT_CONSISTENT | 17898 / 17863 | 0 | 16296 | 15572 | 933 / 1576 | +9.62 [+6.78; +12.88] | 303 | 0 / 0 |
| INJ | SNAPSHOT_NATIVE_PRIORITY | 17898 / 17863 | 0 | 16296 | 15572 | 933 / 1576 | +9.62 [+6.78; +12.88] | 303 | 0 / 0 |

I conteggi prezzo/through di questa tabella derivano dal **trade effettivamente causativo nel replay nativo**; non coincidono con il vecchio proxy al millisecondo. Totali, quantità, timestamp dei fill e metriche aggregate delle due baseline sono identici agli originali. Distinzione e riconciliazione in §9. AT_PRICE_KNOWN è il nome convenzionale della classe di esecuzione; nei nuovi scenari la FIFO resta ESTIMATED_FROM_L2, non osservata.

Rispetto a CONTINUITY_V1, il primario produce 17/53/2 fill in meno e 3/5/1 eventi distinti in meno ENA/BNB/INJ. L'inizializzazione complessiva non aumenta perché V1 aveva già il seed: cambia **quanto è stimato davanti**, non soltanto il flag known. Le frequenze cambiano di circa −0,017/−0,095/−0,011 punti percentuali; non vanno confuse con qualità condizionata o risultato per decisione.

## 7. Markout e risultato economico ENA / BNB / INJ

| Mercato | Scenario | Dedup1 s bps [IC95] | Dedup5 s bps [IC95] | bps/decisione [IC95] | Pesato notional5 s [IC95] | Per-fill5 s [IC95], sovrapposto |
| --- | --- | --- | --- | --- | --- | --- |
| ENA | BASELINE | -1.969 [-3.173; -0.836] | -1.878 [-2.990; -0.663] | -0.228 [-0.376; -0.100] | -2.274 [-3.449; -1.158] | -2.663 [-3.964; -1.290] |
| ENA | CONTINUITY_V1 | -1.878 [-3.032; -0.793] | -1.784 [-2.823; -0.646] | -0.184 [-0.308; -0.079] | -1.651 [-2.633; -0.836] | -2.331 [-3.797; -0.897] |
| ENA | SNAPSHOT_CONSISTENT | -1.850 [-3.016; -0.756] | -1.763 [-2.817; -0.604] | -0.184 [-0.308; -0.079] | -1.650 [-2.631; -0.837] | -2.263 [-3.675; -0.849] |
| ENA | SNAPSHOT_NATIVE_PRIORITY | -1.850 [-3.016; -0.756] | -1.763 [-2.817; -0.604] | -0.184 [-0.308; -0.079] | -1.650 [-2.631; -0.837] | -2.263 [-3.675; -0.849] |
| BNB | BASELINE | -0.553 [-0.748; -0.360] | -0.670 [-0.922; -0.407] | -0.071 [-0.094; -0.048] | -0.917 [-1.143; -0.694] | -0.991 [-1.237; -0.738] |
| BNB | CONTINUITY_V1 | -0.556 [-0.743; -0.373] | -0.700 [-0.952; -0.454] | -0.078 [-0.104; -0.051] | -0.886 [-1.111; -0.656] | -0.973 [-1.212; -0.724] |
| BNB | SNAPSHOT_CONSISTENT | -0.561 [-0.752; -0.365] | -0.707 [-0.953; -0.455] | -0.078 [-0.104; -0.051] | -0.891 [-1.121; -0.660] | -0.967 [-1.205; -0.723] |
| BNB | SNAPSHOT_NATIVE_PRIORITY | -0.561 [-0.752; -0.365] | -0.707 [-0.953; -0.455] | -0.078 [-0.104; -0.051] | -0.891 [-1.121; -0.660] | -0.967 [-1.205; -0.723] |
| INJ | BASELINE | -1.134 [-2.852; +0.535] | -0.990 [-3.014; +0.904] | -0.039 [-0.187; +0.114] | -0.483 [-2.410; +1.391] | -1.056 [-3.387; +1.025] |
| INJ | CONTINUITY_V1 | -1.131 [-2.829; +0.530] | -0.995 [-3.004; +0.904] | -0.036 [-0.185; +0.121] | -0.429 [-2.338; +1.433] | -0.994 [-3.293; +1.060] |
| INJ | SNAPSHOT_CONSISTENT | -1.133 [-2.829; +0.535] | -0.996 [-3.011; +0.904] | -0.036 [-0.185; +0.121] | -0.428 [-2.340; +1.437] | -0.995 [-3.295; +1.062] |
| INJ | SNAPSHOT_NATIVE_PRIORITY | -1.133 [-2.829; +0.535] | -0.996 [-3.011; +0.904] | -0.036 [-0.185; +0.121] | -0.428 [-2.340; +1.437] | -0.995 [-3.295; +1.062] |

Per-fill e per-notional sovrappesano trade presenti in molti ordini controfattuali; non sono unità indipendenti. I risultati per-notional1 s e per-fill1 s con IC sono nei JSON. Le unità primarie restano dedup e decisione.

ENA mantiene IC interamente negativo per entrambe le unità primarie. BNB idem. INJ mantiene punto negativo, ma IC ampi che includono zero in tutti i modelli. La correzione del T9 riduce alcune esecuzioni troppo facili, senza rendere positiva la politica A in questa cattura.

## 8. Confronti appaiati, quantità e composizione

| Mercato | Confronto | Δ bps/decisione [IC95] | Δ dedup 5 s [IC95] | Eventi comuni / aggiunti / rimossi | Quantità cambiate in coppie D/lato/evento comuni | Cambio markout eventi comuni |
| --- | --- | --- | --- | --- | --- | --- |
| ENA | SNAPSHOT_CONSISTENT − BASELINE | +0.043966 [-0.000643; +0.105878] | +0.114 [-0.010; +0.268] | 362 / 20 / 3 | 11 | 0.0 |
| ENA | SNAPSHOT_CONSISTENT − CONTINUITY_V1 | +0.000316 [-0.000465; +0.001440] | +0.021 [-0.015; +0.089] | 382 / 0 / 3 | 29 | 0.0 |
| BNB | SNAPSHOT_CONSISTENT − BASELINE | -0.006745 [-0.021486; +0.003358] | -0.038 [-0.098; +0.006] | 435 / 18 / 0 | 28 | 0.0 |
| BNB | SNAPSHOT_CONSISTENT − CONTINUITY_V1 | +0.000075 [-0.000103; +0.000329] | -0.007 [-0.023; +0.000] | 453 / 0 / 5 | 37 | 0.0 |
| INJ | SNAPSHOT_CONSISTENT − BASELINE | +0.003649 [-0.005929; +0.017460] | -0.005 [-0.009; +0.003] | 302 / 1 / 0 | 0 | 0.0 |
| INJ | SNAPSHOT_CONSISTENT − CONTINUITY_V1 | +0.000043 [+0.000000; +0.000133] | -0.001 [-0.011; +0.009] | 303 / 0 / 1 | 0 | 0.0 |

Nel passaggio V1→corretto, le Δ per decisione sono +0,000316/+0,000075/+0,000043 bps (ENA/BNB/INJ). Circa0,17%/0,10%/0,12% delle perdite V1: piccole stime puntuali, con intervalli riportati, non prova di equivalenza. Il limite inferiore della Δ INJ è0 esatto nel bootstrap, quindi non esclude zero. Nessun nuovo modello passa da negativo identificato a non negativo.

Il confronto con BASELINE incorpora anche il seed/continuità: ENA recupera circa 19,3% della perdita, BNB peggiora circa 9,5%, INJ recupera circa 9,3% senza essere identificato. Le ICΔ per decisione rispetto a BASELINE includono zero. Non viene soddisfatta la materialità preregistrata (>=50% con ICΔ esclude0, oppure cambio di segno/conclusione IC).

**Gli eventi comuni hanno cambio markout 0 esatto**, a 1 e 5 s: stesso prezzo/timestamp e identica osservazione futura. Cambiano quantità eseguite, frammentazione dei fill e inclusione/esclusione degli eventi. La media condizionata può migliorare quando vengono rimossi eventi sfavorevoli, anche con meno fill. Non significa che il mercato di uno stesso evento sia diventato migliore.

## 9. Diagnostica delle classi: finding aggiuntivo con fonte causativa

Il proxy storico di `unk02.realize` etichetta AT_PRICE_KNOWN se **qualunque** print nello stesso millisecondo ha il prezzo del fill. Può quindi attribuire a un fill causato da un trade-through la classe di un print successivo non causativo. Regressione minima: ordine a100; trade a99 che esegue l'ordine; altro print a100 nello stesso millisecondo dopo il completamento. La causa nativa è TRADE_THROUGH, il vecchio proxy dice AT_PRICE_KNOWN.

`native_trace.py` raccoglie passivamente la risposta generata dal singolo ScheduledEvent. Per le baseline usa lo stesso code object della funzione legacy in **un namespace nuovo**, con sottoclassi che registrano e restituiscono le risposte originali; nessun monkeypatch di namespace/moduli/metodi esistenti. Verifica identiche tutte le107.388 righe legacy. Per i nuovi scenari la fonte è già nella traccia del nuovo adapter. Riferimenti alla linea raw, non venue IDs inventati.

Riconciliazione (MAKER_VALID), mismatch costanti anche negli altri scenari:

| Mercato | SNAPSHOT_CONSISTENT proxy legacy: prezzo/through | Causa nativa: prezzo/through | Fill riclassificati | Totale invariato |
| --- | --- | --- | --- | --- |
| ENA | 1261 / 1716 | 1055 / 1922 | 206 | 2977 |
| BNB | 1023 / 2491 | 831 / 2683 | 192 | 3514 |
| INJ | 1083 / 1426 | 933 / 1576 | 150 | 2509 |

| Mercato | Causa nativa, primario | Fill | Eventi di classe | Dedup1 s [IC95] | Dedup5 s [IC95] |
| --- | --- | --- | --- | --- | --- |
| ENA | AT_PRICE_KNOWN | 1055 | 128 | +0.121 [-0.079; +0.332] | -0.229 [-1.716; +0.813] |
| ENA | TRADE_THROUGH | 1922 | 261 | -2.802 [-4.345; -1.259] | -2.501 [-3.895; -0.979] |
| BNB | AT_PRICE_KNOWN | 831 | 130 | -0.017 [-0.148; +0.112] | -0.276 [-0.587; +0.021] |
| BNB | TRADE_THROUGH | 2683 | 332 | -0.777 [-0.992; -0.555] | -0.879 [-1.157; -0.594] |
| INJ | AT_PRICE_KNOWN | 933 | 119 | +1.209 [+0.289; +2.231] | +0.757 [-0.703; +2.267] |
| INJ | TRADE_THROUGH | 1576 | 192 | -2.461 [-4.667; -0.268] | -2.040 [-4.344; +0.264] |

Questo corregge la diagnostica del nuovo report, non il matching frozen. Il risultato aggregato resta identico perché prezzo, timestamp e quantità dei fill non cambiano. Le letture storiche di classi specifiche devono distinguere il vecchio proxy dalla causa nativa; i report precedenti sono preservati.

Gli eventi di classe sono deduplicati separatamente: uno stesso(side,ms,prezzo) può comparire in entrambe le classi tramite print/ordini diversi, perciò non si sommano per ottenere il totale. “Causa nativa” significa causa nel modello sul record disponibile; non prova ordine wire/FIFO/fill reali. Tutti i confronti per-classe delle quattro serie sono in native_class_analysis.json.

## 10. Timestamp coincidenti e programma non sovrapposto

| Mercato | Print con stesso ms di una snapshot | Millisecondi distinti | Primario vs priorità nativa: differenza fill/markout | Opportunità primario / convenzione |
| --- | --- | --- | --- | --- |
| ENA | 0 | 0 | 0 nel campione | 2 / 2 |
| BNB | 9 | 5 | 0 nel campione | 91 / 68 |
| INJ | 0 | 0 | 0 nel campione | 0 / 0 |

Le due modalità producono identici fill, quantità, timestamp e metriche economiche osservate. Su BNB la gestione UNKNOWN segnala23 opportunità ulteriori durante la vita degli ordini; UNKNOWN all'arrivo resta4. Zero differenza economica qui non identifica l'ordine causale reale, né garantisce irrilevanza su altri dati. La sensibilità UNKNOWN non è un bound matematico dei possibili ordinamenti snapshot/trade; nessun timestamp raw viene spostato.

Programma stride 5 s/lato, medesime decisioni selezionate e non sovrapposte:

| Mercato | Scenario | Decisioni | Eventi | Dedup5 s [IC95] | bps/decisione [IC95] | Δ rispetto V1 [IC95] |
| --- | --- | --- | --- | --- | --- | --- |
| ENA | BASELINE | 716 | 85 | -2.352 [-3.582; -1.133] | -0.245 [-0.417; -0.099] | — |
| ENA | CONTINUITY_V1 | 716 | 102 | -2.066 [-3.580; -0.751] | -0.215 [-0.379; -0.079] | — |
| ENA | SNAPSHOT_CONSISTENT | 716 | 102 | -2.066 [-3.580; -0.751] | -0.215 [-0.379; -0.079] | -0.000000 [-0.000000; +0.000000] |
| BNB | BASELINE | 718 | 108 | -1.051 [-1.350; -0.738] | -0.070 [-0.096; -0.044] | — |
| BNB | CONTINUITY_V1 | 718 | 117 | -0.989 [-1.240; -0.705] | -0.075 [-0.105; -0.048] | — |
| BNB | SNAPSHOT_CONSISTENT | 718 | 117 | -0.989 [-1.240; -0.705] | -0.075 [-0.105; -0.048] | +0.000000 [+0.000000; +0.000000] |
| INJ | BASELINE | 716 | 86 | -0.508 [-2.411; +1.391] | -0.026 [-0.195; +0.144] | — |
| INJ | CONTINUITY_V1 | 716 | 89 | -0.476 [-2.357; +1.417] | -0.024 [-0.199; +0.152] | — |
| INJ | SNAPSHOT_CONSISTENT | 716 | 88 | -0.474 [-2.394; +1.440] | -0.023 [-0.199; +0.152] | +0.000541 [+0.000000; +0.001651] |

La sensibilità di priorità ha le stesse metriche del primario anche nel programma. La Δ ENA del programma rispetto a V1 è dell'ordine10^-19 bps per aritmetica float/suddivisione dei fill: zero a precisione economica, senza alterare i dati per azzerarla. ENA/BNB restano negativi; INJ resta inconclusivo. Queste metriche non costituiscono un programma con inventario/capitale/fee integrati.

## 11. Classificazione, limiti residui e risposta finale

| Dimensione | Esito | Perimetro |
| --- | --- | --- |
| SOFTWARE | ADAPTER_GAP_CORRECTED | Seed/T9, causalità, invalidazioni, duplicati, equivalenza, quantità e preservazione verificati |
| ENA | NEGATIVE_ROBUST_WITHIN_TESTED_MODELS | Quattro modelli preregistrati sulla stessa cattura ER02E |
| BNB | NEGATIVE_ROBUST_WITHIN_TESTED_MODELS | Quattro modelli preregistrati sulla stessa cattura ER02E |
| INJ | NOT_IDENTIFIABLE | Quattro modelli preregistrati sulla stessa cattura ER02E |
| ECONOMICS complessivo | NOT_IDENTIFIABLE | INJ non identificato; esecuzione reale non calibrata |

La correzione software non rimuove questi limiti: FIFO reale non osservata; cancel davanti non identificabili; hidden liquidity; possibile impatto del nostro ordine sul mercato e su print successivi; trade-through controfattuali; inventario/capitale non integrati; fee effettive e costi di liquidazione non verificati. Non è P&L realizzabile e non prova un edge.

La continuità è attestata dal produttore validato e dai source-pin: i raw hanno snapshot/tail nonce/lifecycle, non tutti i range fromVersion/toVersion, seed e byte wire originali. L'emissione completa copre la banda 90 bps dichiarata, non tutta la liquidità. Il replay mantiene la timeline exchange e Q0 delle ricerche storiche, non un Paper operativo con disponibilità causale certificata di ogni byte. Trade identici su linee diverse non sono distinguibili come eventuali duplicati upstream quando mancano venue IDs. I millisecondi aggregano più print, pur avendo traccia causativa nel matcher.

Una sola sessione 30 minuti, circa 29–30 blocchi, ipotesi di clock/latency congelate: nessuna generalizzazione fuori campione o calibrazione della vera probabilità di fill. L'assenza di significatività delle Δ non è equivalenza economica né assenza di model risk.

**Risposta alla domanda finale:** dopo la correzione del seed e della coerenza delle snapshot, la politica A resta negativa in ENA e BNB entro i modelli testati; INJ ha ancora incertezza sufficiente a includere zero. L'adapter aveva un errore reale e riproducibile sulle quantità, corretto qui, ma la sua correzione T9 cambia poco i risultati rispetto a V1 e non rivela una valutazione positiva nascosta. Il recupero del seed rispetto alla baseline è più rilevante su ENA, senza cambiare la conclusione. La distorsione dell'esecuzione reale resta non identificata dai dati L2.

## 12. Un solo prossimo esperimento consigliato

**Replica fuori campione preregistrata dello stesso confronto su una seconda sessione indipendente e qualificata ENA/BNB/INJ, quando disponibile.** Stessi prezzi/politica/parametri, adapter qualificato, cause native e bootstrap; criterio primario per decisione e dedup 5 s. Serve a distinguere risultato di questa finestra da un comportamento ripetibile e aumentare evidenza su INJ, senza cercare parametri favorevoli. Nessuna nuova acquisizione o esecuzione è avviata nell'audit presente.

## 13. File, funzioni, hash e percorsi degli output

Cartella isolata: `C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/outputs/economic_code_audit_04`. Report nuovo nella repository: `research/ECONOMIC_CODE_AUDIT_04_SNAPSHOT_CONSISTENCY.md`.

| File | SHA256 | Congelamento |
| --- | --- | --- |
| PROTOCOL.md | bfef31256da5dd4f105470955260297447b023087423fe54ce319b6e89340f58 | prima dei risultati nuovi |
| audit04_support.py | f75bde68169b24abb1cd446e9469538db771bc6aaa03995e280743934eeed67f | prima dei risultati nuovi |
| baseline.py | 9fca7dcf6ed07a59f823f603c94218983f7adf488ffbcaa3bdf3eb42035f97e1 | prima dei risultati nuovi |
| snapshot_adapter.py | c1dabb6358edc2468c3254b032ecaf62e416a7b8f0996e60e11cdd85c0f50b0d | prima dei risultati nuovi |
| test_snapshot_adapter.py | a8dd1a034af8a030c91f623cd36f01b73f32c3e8e84c1d35dc4a737877043930 | prima dei risultati nuovi |
| validate_projection.py | 056f5223da4fa4f55e39ae81dce704dd6175fe88c2bbf1e1246a5d00cf2f6176 | prima dei risultati nuovi |
| experiment.py | 076460fe19cd345c933180a8ff8f95cfe833cfed1c33462d93513a5908bcaf5a | prima dei risultati nuovi |
| native_trace.py | 0489b5877030c1bbc1e72a70a021a3685d4738cdb1ce79dae7d6af197fceb092 | diagnostica/regressione aggiuntiva, nessuna selezione modello |
| descriptive_intervals.py | f9887090a8c9738aef01a073a5f5d01827a7fee9495f57aa069f21eff6a82fe3 | diagnostica/regressione aggiuntiva, nessuna selezione modello |
| test_native_class_identity.py | ea4b0d5961da1495a0c2057354aef2bb7e73cfc04d0ebabc98a775673dfc3bf4 | diagnostica/regressione aggiuntiva, nessuna selezione modello |

Funzioni principali: [compile_events](C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/outputs/economic_code_audit_04/snapshot_adapter.py:77) (snapshot complete/proiezione/dedup), [SnapshotContext.proof_for](C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/outputs/economic_code_audit_04/snapshot_adapter.py:32) e seed_index (fonte/continuità), PrefixView e [SnapshotExchange._process_event](C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/outputs/economic_code_audit_04/snapshot_adapter.py:131) (confine di pubblicazione/trace), simulate (lifecycle nativo); [expected_initial_ahead](C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/outputs/economic_code_audit_04/experiment.py:21), simulate/describe/analyze (controllo source-backed e bootstrap); [PassiveTrace](C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/outputs/economic_code_audit_04/native_trace.py:18), run/analyze (causa nativa senza modifiche al namespace legacy).

Output: historical_hash_checks.json/integrity.json/preserved_hashes.json; *.baseline.json e serie BASELINE/CONTINUITY_V1; deterministic_tests.log/projection_validation.json; frozen_hashes.json; *.simulation.json/serie SNAPSHOT_CONSISTENT/SNAPSHOT_NATIVE_PRIORITY e corrected_initializations; results.json/descriptive_intervals.json/classification.json; *.native_trace.json/native_trace_validation.json/native_class_analysis.json/native_class_test.log; full_suite.log/suite_comparison.json/current_source_attestation.json; preservation_check.json e final_git_state.txt.

Riproduzione: nuova directory accanto a economic_code_audit_03, con copie dei soli script/protocollo; Python dedicato 3.14.7 con -s -X utf8 -B. baseline.py integrity, baseline.py ENA/BNB/INJ, test_snapshot_adapter.py, validate_projection.py, congelamento dei hash, experiment.py ENA/BNB/INJ, experiment.py analyze, native_trace.py ENA/BNB/INJ e analyze, descriptive_intervals.py, test_native_class_identity.py, generate_report.py. I risultati usano creazione esclusiva: non sovrascrivono vecchi output. I percorsi locali ER02E/02D/02 e del modulo Audit03 sono dichiarati in audit04_support.py e nelle dipendenze archiviate.

Preservazione finale:848 file preesistenti verificati, zero cambiati; solo il nuovo report aggiunto alla repository, HEAD immutato, nessun commit/push. Tutti i dati storici restano separati. L'audit è concluso e l'intervento si ferma qui.
