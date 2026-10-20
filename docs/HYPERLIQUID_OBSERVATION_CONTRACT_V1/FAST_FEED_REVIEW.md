# Revisione del feed fast e del passaggio fino al Paper

La prova simultanea è stata eseguita dopo la prima FULL: 30 s fissi, due coin, due connessioni, zero riconnessioni; otto acknowledgement pubblici e raw con hash conservati. La prima analisi si ferma correttamente sul campo fast:true non previsto dal parser. È conservata in FAST_FEED_PROBE_REJECTED.log. L'analisi offline successiva accetta soltanto coin/time/levels/fast, con flag booleano true e al massimo cinque livelli; non è un builder nativo qualificato né una promozione del capture.

I 118 messaggi fast e 14 slow includono warm-up; nel solo intervallo fisso ci sono 55 fast per coin. Interarrivo mediano 536 ms, massimo 891 ms. HYPE passa da 4 a 12 markout validi su 28 sul medesimo insieme di trade; UBTC resta 0 su 12. La modifica aggiunge osservazioni reali, non deduzioni sul prezzo fra due messaggi. Nessuna tolleranza di 250 ms viene estesa. La frequenza osservata non è uno SLA.

## Cambiamento verificato

- Trasporto: fast:true viene richiesto soltanto per l2Book del piano fast; BBO e trade restano i messaggi originali.
- Parser: wrapper esplicito snapshot_core, che riconosce solo il metadata fast:true e delega tutti i controlli del core al parser originario. Envelope con campi extra, aggregazione, flag false/non booleano, più di cinque livelli, coin diverso, book crossed o quantità non finite sono rifiutati.
- Evidence: il raw originale e il wire hash restano invariati; il wrapper non altera prezzi o quantità. Il floor conserva la propria semantica e non diventa profondità esatta.
- Piano/receipt: l2_fast è preregistrato e fa parte del qualification profile. Fast richiede il nuovo data_profile; legacy non può attivarlo. I default delle API precedenti e dei piani storici restano slow.
- Paper: header feed verificato contro il piano V2 ricostruito, selezione della receipt corrispondente, stesso parametro al trasporto e normalizzazione stretta prima di usare il core. Un header fast inserito in una campagna legacy viene rifiutato. Il capture conserva il raw fast per il replay; OMS, Risk, Accounting e formule U1 non cambiano.

## Nuovo smoke nativo dopo la correzione

Piano pubblico esplorativo nuovo, una finestra di 20 s, @107 e @142, una connessione, zero riconnessioni: 260 frame, 263 eventi, zero errori. Source `a7b375283768f07eb820fd729f976a82b7c7ba8a65b2031fcd964bda836349b4`. Replay esatto `f21ed2551828cc11e08798651a8f2dd0b96a5c1c4987c22f40c48ad613bb516c`. RSS massima osservata 61.112.320 byte, queue massima 5, CPU 0,703125 s. Cinque frame fuori finestra sono contati e non spostano la finestra.

| Coin | Depth gate | Coverage osservativa | Outcome | Validi | Censurati |
|---|---|---:|---:|---:|---:|
| @107 | PASS | 91,455% | 28 | 16 | 5 |
| @142 | PASS | 91,455% | 8 | 3 | 0 |

I 12 missing residui, gli altri gate negativi e il disegno di una sola finestra impediscono qualsiasi shortlist o Paper pubblico. La coverage della finestra breve include il costo di avvio: non confrontarla con finestre slow più lunghe come stima dell'effetto del feed. Quantili esatti/replenishment rimangono null. Lo smoke valida parser e catena osservativa; non valida ipotesi statistiche, costi o edge.

I missing residui sono classificati individualmente dall'oracle: 6 con primo future quote oltre i 250 ms e 6 senza un pre-trade mid abbastanza recente; i 5 censurati sono separati. Le 36 classificazioni concordano con il risultato nativo. Nei reason code storici il nome BBO indica la quote della proiezione; il campo origin delle tracce distingue precisamente ACTUAL_BBO e ACTUAL_FULL_PRECISION_L2_TOUCH. La utility matematica visible_depth rimane un profilo diagnostico non operativo: il nuovo contratto riusa soltanto i suoi limiti esatti, con prova temporale, receipt e gate propri. Non promuove il vecchio profilo diagnostico né i bucket aggregati.

Il test offline fast attraversa Research→sette gate V2→Registry→Portfolio→U1→Risk→OMS→Paper→Accounting→Journal→replay esatto con V1 vietato come fallback. Le sue quote a 200 ms sono una fixture deliberatamente osservabile, non una promessa sulla cadenza pubblica.

Una sonda aggiuntiva, dopo il congelamento dei sorgenti e senza modificarli, verifica esplicitamente i fill: entrambe le coppie sintetiche creano 9 ordini locali e hanno un ordine con fill ciascuna; l'Accounting è RECONCILED sia nell'originale sia nel replay. I due report completi sono conservati in FAST_PAPER_FILL_PROBE.json. I socket esterni sono vietati dalla sonda; non sono ordini venue o dati di rendimento reali.

La [documentazione ufficiale](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/websocket/subscriptions) supporta il parametro fast e distingue cinque/venti livelli. Il campo aggiuntivo nel payload è un comportamento osservato nei raw e non compare nella definizione WsBook della pagina consultata: per questo il wrapper è esplicito e ristretto, non un parser permissivo. Il profilo rimane privo di garanzie di completezza L2, sequenza wire o heartbeat per ogni deadline.
