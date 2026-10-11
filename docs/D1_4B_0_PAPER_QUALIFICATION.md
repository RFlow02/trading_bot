# STARK — D1.4B-0 / Paper Qualification & Performance Gate

**Decisione: UNQUALIFIED. Massimo autorizzabile per il primo trial: 0 cicli live Paper.** Le campagne candidate da 30 e 50 cicli non superano il gate. Una futura campagna di al massimo 10 cicli è soltanto un candidato da riqualificare, non un limite dimostrato o un'autorizzazione. D1.4B non è stato avviato.

Baseline verificata: `b45815a305e27238d49d2a7c3de094b73b44fda2`, master, RFlow02/trading_bot. Prove locali del 2026-10-11. I valori osservati, i parametri sintetici e le assunzioni candidate sono distinti in questo documento e nei due JSON allegati. Nessun ordine reale, credenziale privata o deploy.

## Architettura verificata

Si conserva A: feed sul suo event loop, copia corrente di MarketState, preflight e ciclo dell'unico RecoveryCoordinator senza yield. Il driver pinned resta l'unico reducer del book e l'owner della provenance e del prefix causale. ShadowConsumer continua a trasferire bounded le CausalFrame originali e a fermarsi prima dell'execution. Non viene trasformato in un runner Paper.

`fresh_session._timed_preflight` riconcilia i veri owner prima di acquisire reconciled_at e D; costruisce CycleClock, controlla feature/event availability, compone Health e consulta Risk nativi. La riconciliazione prima di D blocca il feed ma non consuma il budget D→routing: START, decisione e preparazione durabile successivi a D invece lo consumano. Il target è `min(L(D)-P, F_previous+max_step)`; admission, routing, feedback e completion rimangono sotto il Clock originale. Non si riscrive alcun timestamp o MATCH.

START precede scheduling ed effetti; OMS_PREPARED_BATCH precede route; PAPER_FEEDBACK_OBSERVED precede applicazione; il checkpoint persiste gli owner effettivi e precede check_completion e pubblicazione del risultato. SQLite mantiene schema 1, DELETE e synchronous EXTRA. SessionLease conserva l'esclusività del dominio; nuovi domini indipendenti sono usati solo per le traiettorie sintetiche dichiarate, senza sostituire prove fallite.

OMS, QuoteEngine, Risk, Accounting, PaperExchange, Clock/Health, source pin, journal e tutti i file preesistenti sono immutati. Non sono aggiunti worker, cache, stato storico o nuove code. B non risolve il blocco dei CANCEL e richiederebbe ancora un protocollo di snapshot coerente con la slot Health corrente: non è giustificato introdurlo per aggirare questi gate.

## Blocker decisivo: CANCEL pending e avanzamento

È stato eseguito un test con veri owner Paper, driver sintetico pinned, Clock di fixture e journal SQLite. Dopo due cicli di book stabile, una variazione di top di 0,02 provoca due CANCEL al terzo ciclo. Entrambi sono richieste reali del normale percorso OMS; nessuna conferma viene inventata.

CycleClock calcola `C=max(0,U(D+Broute)-F_previous)` e applica **base+C una sola volta** alle quattro latenze. Con frontier valido crescente e latenza cancel_effective=60 ms, la conferma è prevista a `F_previous+C+60=U(D+Broute)+60`, oltre `F_target<=L(D)-P`. Il confronto è un ragionamento sui contratti; i numeri seguenti sono il caso deterministico misurato.

Al terzo ciclo F_previous=1213, C=304, F_target=1413; CANCEL_ARRIVAL è schedulato a 1547 e CANCEL_EFFECTIVE a 1577. Alla successiva riconciliazione, Paper è ancora a 1413 e conserva entrambi gli ordini CANCEL_PENDING. `paper_reconciliation._compare_order` produce due `PREPARED_CANCEL_OUTCOME_UNKNOWN`, status UNRESOLVED, anche con expected=True e observed=True. La Health originale diventa UNAVAILABLE / RECONCILIATION_UNRESOLVED. L'owner arresta il quarto tentativo prima di START, quindi prima di poter avanzare e confermare.

Evidenza: 3 cicli completati, 13 record (genesis + 3×4), 2 CANCEL, 0 CANCEL_CONFIRMED, nessun quarto START, stop CYCLE_FAILED, quarantena e coda originale conservate, clean_halt assente. Risk conserva RECONCILIATION_UNAVAILABLE e CANCEL_PENDING_TIMEOUT; anche il timeout nativo sulla cadenza sintetica da 200 ms resta visibile. Il blocco della riconciliazione sussiste indipendentemente dal risparmio di CPU. La prova non riguarda il trasporto MEXC.

Prima di qualsiasi trial occorre verificare un percorso nativo per far progredire un cancel pending con evidenza corrente coerente, senza considerarlo confermato, indebolire Health o usare dati futuri. Le eventuali modifiche semantiche ai contratti frozen richiedono un task mirato: non sono introdotte qui. Aumentare P/B o sopprimere i CANCEL non risolve correttamente il problema.

## Benchmark persistito e metodo

21 traiettorie indipendenti, 7 per profilo, ordine ruotato per ripetizione; ciascuna completa 101 cicli. Verificati 8.505 record reali SQLite: per sessione 1 genesis + 101 START + 101 PREPARED + 101 FEEDBACK + 101 checkpoint. Sono misurati 0, 10, 25, 50, 100 **checkpoint prima del ciclo**: N=25 significa ciclo 26; N=50 significa ciclo 51.

Profili:

- `timed_flat`: Clock/Health nativi con fixture, 0 base / 1000 quote, target notional zero, nessun PLACE; verifica il costo senza ordini.
- `timed_fills`: stesso percorso timed e Health strict della fixture esistente, 4 base / 600 quote, costo medio iniziale 100, un livello e 100 notional per lato. Book stabile ed eventi aggressivi sintetici esercitano fill/partial fill senza CANCEL. Per traiettoria: 20 PLACE, 19 ACK, 180 fill, 161 partial responses, 83 ALLOW e 18 VETO_NEW_ORDERS per PENDING_NEW_TIMEOUT. Il book costante è un carico dichiarato; non viene filtrato alcun comando generato.
- `offline_churn`: owner nativo legacy, stesso capitale e quote, top mobile; per traiettoria 100 PLACE, 100 ACK, 100 CANCEL, 100 CANCEL_CONFIRMED, 100 fill/partial response. Usa il Risk legacy e manca la qualificazione Clock/Health live. Il suo tempo owner **esclude la riconciliazione**, misurata separatamente: non è un ciclo live completo comparabile.

Il caso negativo timed con churn è separato e conservato, non rimpiazzato dal profilo stabile. I fill sintetici servono a misurare il codice, non a valutare redditività.

Fixture economica comune ai profili caricati: tick 0,01, amount_step/minimum_amount 0,1, minimo notional 0, fee maker 0,001 / taker 0,002; questi valori non descrivono il mercato ETH attuale. Timing di fixture: P=50 ms, Broute=20 ms, Bfeedback=100 ms, step=200 ms, base place 40/70 e cancel 30/60 ms; Health fixture skew=1.000.000 ms per domini sintetici, mai adottato come parametro live. Clock observations hanno tempi prescritti, **non seguono il tempo CPU**: la riuscita del test timed non dimostra rispetto dei budget reali. Latenze CPU sono misurate separatamente con perf_counter_ns, anche fra D originale di fixture e gli endpoint effettivi.

Misure stage per livello: 7 cicli, n=7; riconciliazione: 7 scansioni reali ripetute sullo stesso checkpoint per ciascuna delle 7 sessioni, n=49. Questi 49 campioni non sono 49 sessioni indipendenti. Nessuna cache applicativa o storico autorevole; il normale caching del filesystem può influenzare il costo. Nearest rank: con n=7, p95 e p99 coincidono con il massimo; non sono stime robuste delle code né upper bound. Nessuna estrapolazione temporale.

Le wrapper richiamano le funzioni native senza modificarne output, input, COMMIT o schema. Il confronto con esecuzione non strumentata verifica stessi hash di stato normalizzati solo rispetto all'UUID, conteggi e Accounting, oltre al ripristino delle patch. La misura SQL è l'effettivo execute(COMMIT) su connessione SQLite reale; l'append e il checkpoint sono misurati separatamente. I costi sono inclusivi dove dichiarato e contengono un overhead osservativo non isolato: non si deduce una latenza nativa universale sottraendolo.

End-to-end = chiamata owner fino al ritorno dopo checkpoint, esclusi produzione dei dati, update/copia MarketState e bootstrap. Event-loop blocking = callback call_soon accodata subito prima della chiamata sincrona e osservata subito dopo; include piccola glue di scheduling, senza un feed concorrente in questo benchmark. Non è una misura di lateness del feed live sotto carico. Per quel costo manca una prova qualificata, non una percentuale favorevole.

Riconciliazione reale in ms:

| Profilo | Checkpoint prima | n | p50 | p95 | p99 | massimo |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| timed_flat | 0 | 49 | 0.3594 | 0.5244 | 0.5823 | 0.5823 |
| timed_flat | 10 | 49 | 6.8787 | 7.5995 | 8.0417 | 8.0417 |
| timed_flat | 25 | 49 | 14.5537 | 15.5043 | 36.8818 | 36.8818 |
| timed_flat | 50 | 49 | 27.4111 | 28.0964 | 29.1125 | 29.1125 |
| timed_flat | 100 | 49 | 52.5299 | 53.4912 | 54.6843 | 54.6843 |
| timed_fills | 0 | 49 | 0.3809 | 0.5303 | 0.5338 | 0.5338 |
| timed_fills | 10 | 49 | 18.1599 | 20.5036 | 25.5754 | 25.5754 |
| timed_fills | 25 | 49 | 42.5836 | 45.0394 | 66.2115 | 66.2115 |
| timed_fills | 50 | 49 | 83.0185 | 107.6375 | 108.5563 | 108.5563 |
| timed_fills | 100 | 49 | 165.4230 | 191.3181 | 196.7056 | 196.7056 |
| offline_churn | 0 | 49 | 0.3622 | 0.5062 | 0.5167 | 0.5167 |
| offline_churn | 10 | 49 | 25.5592 | 36.1939 | 49.5969 | 49.5969 |
| offline_churn | 25 | 49 | 62.3806 | 86.3133 | 88.4309 | 88.4309 |
| offline_churn | 50 | 49 | 124.9159 | 150.8299 | 156.9021 | 156.9021 |
| offline_churn | 100 | 49 | 251.9180 | 283.5454 | 298.8132 | 298.8132 |

Stage del profilo `timed_fills`, p50 / massimo in ms; per ogni cella n=7 e p95=p99=massimo. Decision exclusive rimuove journal PREPARED e routing dalla durata inclusiva; Feedback exclusive rimuove journal FEEDBACK. I componenti annidati non si sommano di nuovo.

| Stage | N=0 | N=10 | N=25 | N=50 | N=100 |
| --- | ---: | ---: | ---: | ---: | ---: |
| START inclusivo | 3.9729 / 6.9943 | 9.2450 / 12.0907 | 18.7074 / 22.0611 | 30.7672 / 36.5905 | 56.5941 / 59.5234 |
| SQL COMMIT START | 2.8707 / 5.7214 | 2.8735 / 5.8175 | 2.9363 / 5.9678 | 3.0264 / 8.3861 | 2.8094 / 5.9015 |
| Decision Quote/Risk/OMS exclusive | 0.5070 / 0.5868 | 0.4736 / 0.5805 | 0.5251 / 0.7551 | 0.5572 / 0.6570 | 0.6005 / 0.6922 |
| QuoteEngine | 0.0663 / 0.0975 | 0.0562 / 0.0702 | 0.0629 / 0.0916 | 0.0662 / 0.0918 | 0.0672 / 0.0826 |
| Risk | 0.1390 / 0.1633 | 0.1293 / 0.1590 | 0.1398 / 0.2043 | 0.1381 / 0.1435 | 0.1425 / 0.1459 |
| OMS prepare | 0.0788 / 0.1130 | 0.0637 / 0.0747 | 0.0594 / 0.0830 | 0.0646 / 0.0726 | 0.0708 / 0.0813 |
| Journal PREPARED hook | 3.3520 / 6.2399 | 3.3442 / 6.2558 | 3.3624 / 6.6234 | 3.4930 / 7.0544 | 3.4597 / 7.5273 |
| SQL COMMIT PREPARED | 2.8575 / 5.7278 | 2.8650 / 5.7532 | 2.8803 / 6.0692 | 2.9427 / 6.5331 | 2.7728 / 6.9973 |
| Routing Paper | 0.0571 / 0.0786 | 0.0302 / 0.0421 | 0.0000 / 0.0000 | 0.0344 / 0.0357 | 0.0359 / 0.0473 |
| Feedback + Accounting exclusive | 0.0212 / 0.0240 | 0.2114 / 0.2450 | 0.3453 / 0.4331 | 0.2242 / 0.2520 | 0.2324 / 0.2993 |
| Paper.advance | 0.0039 / 0.0045 | 0.0995 / 0.1188 | 0.1510 / 0.2349 | 0.0992 / 0.1178 | 0.1050 / 0.1277 |
| OMS feedback | 0.0000 / 0.0000 | 0.0407 / 0.0560 | 0.0814 / 0.1048 | 0.0519 / 0.0678 | 0.0660 / 0.0858 |
| Accounting apply | 0.0000 / 0.0000 | 0.0285 / 0.0504 | 0.0523 / 0.0759 | 0.0285 / 0.0416 | 0.0280 / 0.0444 |
| Journal FEEDBACK hook | 3.4023 / 6.1908 | 3.3309 / 6.3902 | 3.4185 / 6.3733 | 3.2670 / 6.9644 | 3.1993 / 6.3782 |
| SQL COMMIT FEEDBACK | 3.0058 / 5.8057 | 2.9128 / 5.9694 | 2.9386 / 5.9286 | 2.8607 / 6.5521 | 2.7714 / 5.9051 |
| Checkpoint inclusivo | 5.0024 / 7.8913 | 13.4030 / 16.4335 | 25.6461 / 28.8683 | 49.7663 / 73.4997 | 90.8694 / 100.1248 |
| SQL COMMIT checkpoint | 2.9030 / 5.6968 | 2.9204 / 5.7543 | 2.7964 / 5.9656 | 2.9008 / 6.5145 | 2.9343 / 5.9740 |
| Health compose | 0.0063 / 0.0070 | 0.0053 / 0.0077 | 0.0066 / 0.0092 | 0.0073 / 0.0075 | 0.0074 / 0.0081 |
| End-to-end owner | 17.2788 / 28.6641 | 48.8905 / 60.8610 | 95.5719 / 108.5693 | 185.3165 / 202.4331 | 330.0075 / 351.5594 |
| Event-loop blocking | 17.3143 / 28.6901 | 48.9031 / 60.8787 | 95.5907 / 108.5909 | 185.3374 / 202.4534 | 330.0306 / 351.5876 |
| D → route end | 8.0696 / 14.0770 | 13.2973 / 19.0547 | 22.7875 / 29.0981 | 35.2307 / 44.4355 | 60.5573 / 66.7841 |
| D → completion | 16.7956 / 28.2151 | 30.1550 / 42.0460 | 52.3413 / 64.7498 | 101.4696 / 120.5525 | 163.4554 / 172.2748 |

Il [benchmark completo](D1_4B_0_BENCHMARK.json) include n/p50/p95/p99/max per tutti i livelli e profili: quote, Risk, OMS, routing, feedback/Paper.advance/Accounting, ogni COMMIT/append/hook, START, checkpoint, Health, end-to-end, blocking e confini D. Uno stage assente è un totale di ciclo pari a zero, non una chiamata di durata zero. Campioni per singola traiettoria e tutti i journal restano nelle evidenze esterne.

## Orizzonte e margini

Entrambe le campagne da 30 e 50 cicli includono il ciclo 26: al livello N=25 D→route supera 20 ms in 7/7 campioni, p50 22,7875 ms, massimo 29,0981 ms. A quel ciclo la batch è vuota, ma il guard originale pre_advance controlla comunque il routing deadline dopo START/preparazione durabile: l'assenza di comandi non elimina il costo o il vincolo. N=50, che è il ciclo 51 e non il cinquantesimo, evidenzia inoltre D→completion p50 101,4696 ms, massimo 120,5525 ms: 4/7 superano 100 ms. A N=100 end-to-end p50 330,0075 ms e massimo 351,5594 ms.

A N=10 D→route massimo osservato 19,0547 ms: appena 0,9453 ms di margine osservato rispetto a 20. Il livello N=10 è il ciclo 11, quindi offre un punto di confronto oltre il futuro candidato di 10 cicli; **non** ne prova tutti i massimi o una garanzia. Non include ingress/copia, jitter del feed concorrente o peggiori condizioni storage. Le distribuzioni di tutti i primi 10/30/50 cicli, n=70/210/350 per profilo, sono nel JSON e sono ancora osservazionali.

Loop blocking cresce con riconciliazione, START e checkpoint; a N=25 2/7 campioni superano 100 ms, a N=50 7/7. Il guard da 100 ms opera dopo il blocco: non è preemptive. Con cadenza nominale di 200 ms, 30/50 cicli suggeriscono 6/10 s ACTIVE, ma questa è una stima che esclude bootstrap, warmup, stop e drain. Non è la durata garantita di una campagna. Clock deve coprire l'intero percorso, incluso Bfeedback+expiry margin e chiusura; nessuna qualification precedente viene riutilizzata.

Buffer candidati restano quelli dichiarati in D1.4A: driver 512 frame / 8 MiB, evidence 10.000 / 32 MiB, trade retention 10.000. Il picco storico 174 frame / 57.869 byte non prova capacità sufficiente sotto execution. La frequenza media osservata non delimita una burst. Occorrono admission bounded anche verso la coda Paper esistente e una prova di lateness/completeness; non viene introdotta una nuova coda né dichiarato implementato un cap Paper che non esiste.

Nessuna ottimizzazione produttiva è necessaria per questa diagnosi. Ridurre il candidato futuro è la prima misura concreta; prima occorre risolvere il contratto CANCEL e qualificare gli input. START/checkpoint crescono molto oltre il COMMIT SQL: diminuire durabilità, controlli di storia o soglie Health sarebbe un miglioramento artificiale. Non si introduce una cache. Un intervento prestazionale va motivato solo dopo quei gate, con la misura completa sul candidato ridotto. Il worker separato non risolve i gate mancanti.

## Clock, P, feature e dati pubblici

Sono state riusate le evidenze originali D1.4A; nessuna seconda sessione feed. La nuova acquisizione è una sola GET pubblica `exchangeInfo?symbol=ETHUSDT` attraverso il driver pinned/parser CCXT nativo, timeout HTTP 5 s e outer 15 s, limite risposta 1 MiB, ricevuti 872 byte. Hash, before/after originali e chiusura client sono conservati. Una inizializzazione locale iniziale priva di frame_buffer si è fermata prima di ogni HTTP; non è stato effettuato un retry della richiesta.

Metadata osservati: spot attivo, tick 0,01, amount_step 0,00001, minimo quantità 0,0001, minimo notional 1 USDT, massimo notional 4.000.000; makerCommission=0 e takerCommission=0,0005 sono parametri pubblici. Il parser distingue precisione quantità da baseSizePrecision minima. Il filtro PERCENT_PRICE_BY_SIDE dichiara 0,005 per i due lati rispetto all'ultimo prezzo. Questo conferma parametri osservati, non tutte le regole di execution o le commissioni di un conto privato. [Documentazione MEXC Exchange Information](https://www.mexc.com/api-docs/spot-v3/market-data-endpoints/exchange-information).

Le attuali pagine ufficiali descrivono `sendtime` come Event time per diff-depth e, separatamente, `lastOrderCreateTime`; descrivono versioni from/to e rimozione a quantità zero. È evidenza semantica ulteriore rispetto al report D1.4A, che descriveva quel valore soltanto come publication send_time. Non dimostra un bound di skew comune a serverTime, timestamp per ogni cambiamento individuale o ordinamento completo fra canali; questa è un'inferenza limitata dal contenuto della fonte. Non si sostituiscono timestamp storici con lastOrderCreateTime. [MEXC Diff.Depth Stream](https://www.mexc.com/api-docs/spot-v3/websocket-market-streams/diffdepth-stream).

Per i trade la fonte distingue `time` del trade e `sendtime` dell'envelope e fornisce tradeId: restano separati; il trade non assume il timestamp della pubblicazione. [MEXC Trade Streams](https://www.mexc.com/api-docs/spot-v3/websocket-market-streams/trade-streams). L'endpoint server-time restituisce serverTime; la pagina non certifica skew, drift o ritardo di pubblicazione. [MEXC Check Server Time](https://www.mexc.com/api-docs/spot-v3/market-data-endpoints/check-server-time).

D1.4A finale: 90,0252 s, 1.818 frame conservati con prefix e raw SHA verificati, 361 trade unici, 766 pubblicazioni book / 109 cambi effettivi di top. 302 bootstrap, 1.683 feature incomplete, 813 Health OK condizionali e 4 QUALIFICATION_EXPIRING. Il warmup della volatilità è quello nativo da 60 campioni: non viene sostituito con zero. 817/2500 snapshot ACTIVE completi non prova disponibilità per ogni decisione.

Bootstrap REST 5.526,2300 ms, di cui 4.991,5123 ms throttler. Receipt→availability sull'intero periodo p50/p95/p99/max 2,3219/3930,1498/7329,1297/8228,6588 ms; sui 1.643 frame con receipt successiva ad ACTIVE osservato 0,2029/2,8378/3,3782/5,1176 ms. Bootstrap e ACTIVE sono distinti, senza rietichettare i frame in attesa come già disponibili. Serve un boundary qualificato, un frontier iniziale vero e Clock fresco dopo il warmup, non un seed temporale arbitrario.

RTT Clock originale 280,8700 ms; midpoint offset circa -200,5 ms è una stima, non una correzione applicata. Exchange sendtime meno wall locale produceva valori negativi: non è one-way latency. Event time, receive e availability restano domini distinti fino a qualificazione. Lag D1.4A p50/p95/p99/max 5,8290/9,4606/11,7580/23,7524 ms; consumer block massimo 25,520 ms. Nessuna lateness/admission Paper live è stata misurata. I benchmark di questo task aggiungono costi reali di execution, ma con tempi/eventi prescritti, senza prova di feed completeness.

## Sei gate per il perimetro candidato

| Gate | Stato | Evidenza / prova mancante |
| --- | --- | --- |
| Clock | UNQUALIFIED | Un solo RTT originale e expiry rispettata sotto assunzioni; qualification originale scaduta. Mancano prova di skew/event-time, drift, quantizzazione/tolerance e sample/anchor freschi sull'intero orizzonte. |
| P | UNQUALIFIED | P candidato 1000 ms, bootstrap supera 8228 ms receipt→availability. ACTIVE osservato non dimostra un upper bound per prefix multi-canale exchange→receive→available; mancano completezza e separazione bootstrap qualificata. |
| B | UNQUALIFIED | Broute 20 / Bfeedback 100 ms invariati; sette superamenti D→route a N=25, quattro completion a N=50. Mancano bound+margine includendo ingestion, snapshot, scheduling, persistenza e shutdown al candidato ridotto. |
| Health | UNQUALIFIED per execution | 813 OK Shadow condizionali non sono ALLOW execution. Dipende da Clock/input non qualificati; pending CANCEL produce UNRESOLVED nativo e arresto con esposizione. Nessuna soglia allentata. |
| feature | UNQUALIFIED | Copia corrente no-yield e missing preservati. Mancano bracket/cadence dei produttori, semantica e conversione completa in TimedMarketEvent per depth/trade e disponibilità entro cutoff sotto carico. |
| execution | UNQUALIFIED | Normal path verificato in simulazione; metadata/griglia osservati. Mancano progresso CANCEL, admission bounded/live integrata, eventuali filtri venue non modellati e tutte le precondizioni causali/temporali. |

Assunzioni candidate, **non limiti qualificati**: P=1000, Broute=20, Bfeedback=100, max_step=200, expiry_margin=10 ms; quantizzazione 1 ms, server/event skew 50 ms, drift 100 ppm, wall/monotonic tolerance 5 ms; Health age/skew 1000/1000 ms. Nessuna viene aumentata per promuovere il risultato.

Priorità dei blocker: (1) compatibilità CANCEL pending/Recovery, (2) Clock/P e prefix Paper completo, (3) Broute/persistenza/loop blocking sull'orizzonte, (4) disponibilità feature e adapter pubblico bounded, (5) filtri venue, parametri execution e interpretazione economica. Sono necessari prima dell'autorizzazione; la sola stabilità acquisitiva non li risolve.

## Modello Paper e report economico

La futura ipotesi esplicita usa 0 ETH / 1000 USDT Paper, costo medio assente e PnL/fee iniziali zero; nessun capitale reale. Mantiene un livello, i coefficienti/adattamenti/inventory nativi e 100 notional per lato della fixture originale esecutiva. RiskConfig è il payload canonico strict Health già dichiarato in D1.4A, copiato identico nel piano; nessuna soglia/default/strategia produttiva cambia. Griglie/minimi candidati sono quelli pubblici osservati, con recheck prima della run. Fee scenario pubblico maker=0 / taker=0,0005 dichiarato come simulazione, non come costo privato effettivo.

Accounting usa maker_rate per i fill del percorso frozen; taker_rate è un parametro esplicito ma non applicato da questo percorso. Le buy fees sono nel costo medio e le sell fees nei proventi netti: calculate_total_pnl è già netto delle fee modellate, che vanno riportate separatamente senza sottrarle due volte. I prezzi/quantità devono passare le griglie native senza ritoccare trade raw o generare rounding retroattivo. Limiti/band venue non rappresentati dall'ExecutionConstraints attuale restano una limitazione dichiarata, da verificare prima di sostenere equivalenza con execution MEXC.

Paper mantiene latenza base + compensazione una volta, queue position con liquidità visibile e UNKNOWN quando il livello non è noto. Event priority originale: trade prima di book/top, prima di PLACE arrival/ACK e CANCEL arrival/effective nello stesso millisecondo. Quindi un ordine arrivato a t non prende un trade a t; trade può vincere il cancel allo stesso t. FIFO/price priority e trade quantity condivisa sono quelle native. Hidden liquidity e posizione L3 non sono osservabili; una stampa pubblica controfattuale non prova che la stessa liquidità sarebbe disponibile al nostro ordine. I crossed trade possono riempire ordini migliori assumendo livelli precedenti consumati: non è una stima calibrata della nostra queue. Opportunità unmodeled/unknown vanno contate, non convertite in fill favorevoli. Il modello non è modificato per aumentare i fill.

Il [piano e contratto economico](D1_4B_0_PAPER_PLAN.json) definisce denominatori e causal reference per ogni metrica. Conteggia cicli tentati/committati, quote decisions/levels, PLACE preparati/routed/ACK, CANCEL richiesti/confirmed, fill ID unici e partial per risposta, fill rate per ordini e quantità con cohort/denominatore e censura. Realized/unrealized/net/fee provengono dall'Accounting nativo e da mark identificati; spread capture usa il mid qualificato precedente al fill, non un book successivo del decision cutoff. Markout a 1 s e 5 s usa il primo book qualificato successivo all'orizzonte, riporta lateness e censura oltre 200 ms: è una regola di reporting, non un budget di execution. Nessuna interpolazione o forward fill.

Inventario massimo viene osservato per fill oltre che per checkpoint; con soli checkpoint è un lower bound dichiarato. Report finale conserva residuo, ordini/pending, Risk/Health cause, stop e stato closure. Sensibilità alle ipotesi latency/fees/Clock/P usa eventuali replay ammessi separatamente, strategia frozen e tutti i risultati, senza ottimizzare il fill model o selezionare solo lo scenario migliore. Senza dati qualificati: N/A e motivo. Oggi **tutti i KPI live Paper sono N/A: D1.4B non iniziata e gate mancanti**. I conteggi sintetici del benchmark restano separati e non producono un risultato economico live.

## Piano operativo e acceptance

Il JSON è un **piano bloccato**, con sei gate UNQUALIFIED, execution.enabled=false, qualified_max_cycles=0, Clock sample/anchor/completeness certificate null, command null. Non è un input valido per aggirare la Shadow CLI né una ClockQualification. Si può eseguire subito la sola preflight deterministica seguente dalla repository; l'output è una nuova directory esterna e la rete è vietata nel benchmark:

```powershell
python -B -m unittest recovery.recovery_tests.test_paper_qualification -v
$benchmarkDirectory = Join-Path ([System.IO.Path]::GetTempPath()) ('stark-d14b0-' + [guid]::NewGuid().ToString('N'))
python -B -m recovery.recovery_benchmarks.benchmark_paper_qualification --output $benchmarkDirectory --repeats 7 --max-checkpoint 100 --reconciliation-repeats 7
```

Non esiste oggi un comando live Paper causalmente qualificato: renderlo eseguibile richiede risolvere i blocker, verificare l'admission bounded tramite owner esistenti e poi un'autorizzazione esplicita D1.4B. Pubblicare una CLI che istanziasse questi input UNQUALIFIED contraddirebbe il gate. Le sole aggiunte di codice sono benchmark opt-in e quattro test di composizione.

Il futuro piano mantiene startup 15 s / HTTP 15 s, warmup bounded 90 s, candidato ACTIVE massimo 10 s e cadenza 200 ms; sono limiti di arresto candidati, non prove di progresso o durata. Perimetro pubblico ETH/USDT, no chiavi; solo PaperExchange se e quando tutti i gate saranno dimostrati. Nessun retry/reseed automatico. Ingress/storage/overflow, eventi LATE/future, Clock expiry/anomaly, Health/Risk e limiti ciclo/checkpoint/loop fermano nuove operazioni seguendo gli owner nativi. Guard loop misura dopo l'esecuzione; non può annullare un blocco già avvenuto.

Startup esecutivo resta proibito al primo gate mancante. Dopo una sessione futura, il solo stato flat/NORMAL, senza active order/pending event e con coverage durabile/MATCH originale può produrre clean halt. Nonflat/unresolved produce diniego e quarantena nativi; un CANCEL richiesto non vale come conferma. Nessuna liquidation/retiming per fabbricare clean. Domain, journal e quarantene vanno conservati; non si cambia root per eludere una sessione irrisolta. Supervisor ferma/cancella/attende task e chiude client; gli owner chiudono journal/lease.

Le prove mostrano 7 clean halt effettivamente flat e 14 quarantene HALT_NOT_CLEAN per le traiettorie caricate, con journal e marker conservati. Il caso negativo CANCEL ha CYCLE_FAILED. Il test di lease dopo halt nonflat prova rilascio dell'ownership; l'architettura/lifecycle pubblico della Shadow resta coperta dai test originali. Non si dichiara implementato o validato lo shutdown di un nuovo runner Paper live che non esiste.

## Verifica, diff e consegna

- Quattro nuovi test di composizione passati; ripetuti nella regressione e nella suite completa dopo il rafforzamento dell'assert Decimal nonflat.
- Regressione degli otto moduli coinvolti: 1932 test + 1577 sottocasi passati, nessun FAIL/ERROR/skip; 116,728 s.
- Suite completa sul codice congelato: 3253 test in 242.421 s, 3245 passati, 2 FAIL + 6 ERROR storici identici.
- 21 traiettorie benchmark / 2121 cicli / 8505 record persistiti verificati; un caso negativo CANCEL separato, journal/quarantena conservati.

Gli otto problemi Research sono preservati per tipo, identità, causa e traceback esatto rispetto a D1.4A: sei ERROR `environment differs from frozen pin` nei test frozen campaign/round/smoke e due FAIL `test_source_pins_checked_before_exchange_factory` e `test_config_rejects_changed_source_and_hidden_snapshot_retries`, con lo stesso environment differs invece degli attesi implementation hash/single-attempt. Il runner mantiene exit 1. Nessuna modifica per nasconderli.

Diff ammesso: nuovo benchmark, nuovo test, questo report, piano JSON e benchmark JSON. Hash di tutti i tracked file originali, tutte le modifiche utente e i 15 hook confrontati con lo snapshot baseline. Nessun journal/raw entra nella repository; restano fuori da Git. Dopo acceptance e diff audit è previsto un solo commit, con normale post-commit e verifica SHA locale/origin/master/remoto; SHA finale e verifica pubblicazione sono riportati nella consegna, senza self-reference dentro il commit.

Evidenze integrali: `d1_4b0` nel workspace locale Stark (`repository_before.json`, `benchmark_final/` con 21 journal e marker originali, summary/raw samples, `cancel_reproducer.json` e sessione, metadata pubblici, targeted/regression/full log, code freeze, audit, patch e verifica pubblicazione). Il JSON del benchmark contiene hash dei 21 journal, dei risultati, dell'acquisizione pubblica e dei riferimenti originali D1.4A. Esperimenti preliminari sono conservati, incluse prove sintetiche fallite; non sostituiscono la campagna finale.

**UNQUALIFIED:** nessun ciclo live Paper autorizzabile. Il prossimo passo necessario è il contratto pending CANCEL/Recovery, seguito da prove concrete di Clock/P/prefix, availability e budget sull'orizzonte ridotto. Questo task consegna benchmark riproducibili, test permanenti e un piano esplicitamente bloccato; non avvia D1.4B.
