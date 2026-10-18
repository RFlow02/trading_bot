# Tolleranza markout: risultato e raccomandazione tecnica

**Il problema contiene due fenomeni distinti.** Con campionamento nominale di 500 ms, il limite di 250 ms scarta diversi primi mid utili vicini al target. Esistono anche intervalli di più secondi senza un mid registrato utilizzabile: allargare a 750 ms non li risolve. Per questa acquisizione, **400 ms è un candidato ragionevole da studiare a 1 s**, con 350 ms come alternativa più conservativa. A 5 s, **500 ms** recupera più evidenza con un errore relativo di orizzonte molto minore. Sono raccomandazioni per una successiva decisione di Research, non modifiche applicate né tolleranze qualificate come universalmente sicure.

Per mantenere precisione a 1 s, preferirei come prossimo esperimento autorizzato un campionamento di **200 ms mantenendo la tolleranza di 250 ms**, misurandone costo e freshness. Il file attuale non contiene i mid mancanti tra le letture: non permette di simulare quell'esperimento senza inventare dati. Non è stata eseguita una nuova acquisizione.

## Dato e controllo della baseline

Input: `IOTX_ZK_600s_20261018_103856.json`, acquisito dal commit `913cd933764bfe1f2b0588d4166d595bd190e92d`, lo stesso `origin/master` da cui parte il branch. SHA-256: `7cfe7181f7301f94f786ae22599cfad5e17c931e623abcbabb95553cb4688489`.

La baseline a 250 ms riproduce **esattamente**, in JSON canonico, gli array gross e post-fill, tutti i campi dei due profili e tutti gli esiti del Selector. I sette confronti, con digest di acquisito e ricalcolato, sono nel diagnostico. Non è un confronto limitato ai quattro conteggi citati nella richiesta. Il file originale resta immutato e ne è inclusa una copia identica.

Le formule sono quelle native: gross markout favorevole positivo per entrambi i lati; entry edge anch'esso con il segno nativo; post-fill = gross markout − entry edge, in bps rispetto al prezzo del proxy. La percentuale negativa usa strettamente `< 0` e il denominatore dei campioni post-fill utilizzabili. I valori zero non sono negativi. Un lato senza campioni ha statistiche indisponibili.

Il target resta `fill_time locale + orizzonte`. Si usa il primo mid **registrato** al target o dopo; non il più vicino, un mid precedente o un prezzo interpolato. Il suo ritardo viene confrontato senza arrotondamenti, con limite inclusivo. La misura diventa disponibile solo all'istante di quel campione: non viene retrodatata al target. Questi sono proxy di fill da trade pubblici, non eseguiti di ordini.

## Match temporali recuperati

In questo file tutti i match temporali accettati hanno anche i dati necessari al post-fill. Il diagnostico mantiene comunque distinti i due conteggi.

| Coppia | Orizzonte | Lato | Proxy grezzi | 250 ms | 350 ms | 400 ms | 500 ms | 750 ms |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| IOTX | 1 s | BID | 8 | 0 | 4 | 5 | 5 | 5 |
| IOTX | 1 s | ASK | 14 | 4 | 9 | 10 | 11 | 11 |
| IOTX | 5 s | BID | 8 | 0 | 0 | 3 | 6 | 6 |
| IOTX | 5 s | ASK | 14 | 2 | 5 | 8 | 9 | 9 |
| ZK | 1 s | BID | 13 | 10 | 10 | 10 | 10 | 12 |
| ZK | 1 s | ASK | 9 | 6 | 6 | 6 | 6 | 7 |
| ZK | 5 s | BID | 13 | 10 | 10 | 10 | 10 | 10 |
| ZK | 5 s | ASK | 9 | 4 | 5 | 5 | 5 | 5 |

Gli scarti sono il complemento al numero di proxy, riportati esplicitamente nelle [40 righe complete](evidence/diagnostic.md). IOTX ASK a 5 s include **un proxy senza alcun mid dopo il target**, vicino al limite della finestra: questo caso è distinto da un campione presente ma troppo tardivo. Il JSON conserva il motivo e il trace di ogni proxy in ciascuno scenario.

### Ritardi del primo candidato, prima del filtro

Millisecondi, arrotondati qui solo per leggibilità. La colonna N esclude i casi senza candidato.

| Coppia | Orizzonte | Lato | N | Min | Mediana | Max |
|---|---:|---|---:|---:|---:|---:|
| IOTX | 1 s | BID | 8 | 254 | 368 | 4.859 |
| IOTX | 1 s | ASK | 14 | 2 | 299 | 9.445 |
| IOTX | 5 s | BID | 8 | 382 | 407,5 | 1.845 |
| IOTX | 5 s | ASK | 13 | 81 | 376 | 8.444 |
| ZK | 1 s | BID | 13 | 2 | 101 | 3.159 |
| ZK | 1 s | ASK | 9 | 5 | 151 | 6.188 |
| ZK | 5 s | BID | 13 | 147 | 192 | 2.102 |
| ZK | 5 s | ASK | 9 | 71 | 283 | 2.635 |

Per IOTX BID a 1 s i ritardi indicati nella richiesta sono riprodotti: **336, 392, 344, 4.859, 3.361, 2.353, 310, 254 ms**. Dei cinque casi vicini al target, quattro entrano a 350 ms, il quinto a 400 ms. I tre oltre due secondi restano esclusi in ogni scenario. Il caso di circa 254 ms è realmente oltre 250 ms: non viene arrotondato per farlo rientrare.

### Statistiche post-fill e sensibilità del campione

Tutte le mediane e percentuali, per ogni lato e scenario, sono nella tabella completa; le seguenti mostrano perché più campioni non equivalgono a risultati migliori:

- IOTX ASK, 1 s: a 250 ms, mediana **+0,655136 bps**, negativi **0/4**. A 400 ms, mediana **0 bps**, negativi **2/10 (20%)**.
- IOTX BID, 1 s: a 400 ms, mediana **0 bps**, negativi **0/5**. Cinque proxy sono troppo pochi per trarre una conclusione economica, e i proxy non costituiscono necessariamente osservazioni indipendenti.
- IOTX BID, 5 s: a 400 ms la mediana è **0 bps**, negativi **1/3**; a 500 ms è **+1,299714 bps**, negativi **2/6**. Cambiano numero e composizione del campione, oltre all'orizzonte effettivo.
- ZK BID, 1 s: la mediana resta **0 bps**, ma i negativi passano da **1/10 (10%)** a 250 ms a **3/12 (25%)** a 750 ms.
- ZK ASK, 5 s: da quattro a cinque campioni già con 350 ms; negativi **4/4** e **5/5**, mediana da **−1,181327** a **−1,350713 bps**. È una descrizione di pochi proxy di questa finestra, non una stima di redditività.

Non scelgo una tolleranza per massimizzare la mediana o far superare un gate. Il controfattuale è fatto sullo stesso dataset, quindi una scelta ottimizzata su questi numeri sarebbe soggetta a selezione a posteriori. Un successivo criterio deve essere dichiarato prima di raccogliere altre finestre.

## Precisione temporale: quale compromesso

A **1 s**, 400 ms recupera per IOTX gli stessi cinque BID ottenuti con 500/750 ms e dieci ASK; passare a 500 aggiunge solo un ASK a circa 499 ms. **350 ms** ammette un BID e un ASK in meno, ma limita ulteriormente lo slittamento: è un'alternativa ragionevole se la specifica di misura privilegia la precisione. Per i casi recuperati a 400 ms il massimo effettivamente ammesso è circa 395 ms: si stanno comunque mescolando orizzonti fino a circa **1,395 s**, non misure esatte a 1 s.

**750 ms non è il default raccomandato a 1 s**: aggiunge tre campioni di ZK rispetto a 500 ms, con ritardi di circa 525/554/678 ms. Il più tardivo misura circa **1,678 s**. Nessuna feature mancante di ZK viene recuperata, perché quelle feature erano già disponibili. La crescita del conteggio, da sola, non compensa questa perdita di precisione per una feature dichiarata a 1 s.

A **5 s**, 500 ms recupera per IOTX sei BID/nove ASK, contro tre/otto a 400 ms. Un limite di 500 ms vale il **10%** dell'orizzonte, rispetto al 50% a 1 s; nel file il massimo accettato resta circa 467 ms. Qui è più difendibile come candidato per successive prove. 750 ms non aggiunge alcun match a 5 s per queste coppie. Un'eventuale tolleranza per orizzonte sarebbe una modifica separata, non applicata da questo diagnostico.

Non esiste una prova che 400 o 500 ms preservino una precisione “sufficiente” per qualsiasi uso economico: manca una specifica di errore temporale ammissibile e manca una replica su finestre indipendenti. Il diagnostico espone lo slittamento effettivo proprio per consentire questa decisione.

## Selector e buchi di freshness

Il Selector resta configurato a **1 s**, minimo tre campioni per lato e coverage minima **80%**, con tutte le altre soglie originali. IOTX recupera a 350 ms le due feature mancanti (`post_fill_move_weaker_median_bps`, `post_fill_move_worst_negative_ratio`) e il gate campioni passa da UNAVAILABLE a PASS. A 5 s, il readout diagnostico IOTX diventa disponibile a 400 ms; questo non cambia l'orizzonte effettivo del Selector.

**Entrambe le coppie restano `eligible=False`, `rankable=False`, senza rank e senza score, in tutti gli scenari**, per il gate coverage: IOTX **77,9912%**, ZK **75,4172%**. La tolleranza non modifica coverage, spread, depth, volatilità, intervalli dei returns, freshness o gate economici. Lo spread mediano IOTX rimane **15,645372 bps**.

| Osservazione | IOTX | ZK |
|---|---:|---:|
| Tentativi | 1.200 | 1.200 |
| Mid registrati | 969 | 958 |
| Tentativi saltati per freshness | 231 | 242 |
| Gap tra mid registrati > 1 s | 33 | 53 |
| Gap mediano tra mid | circa 511 ms | circa 511 ms |
| Gap massimo | 18,302 s | 8,633 s |

La durata effettiva dei profili è circa **610,265 s**, coerente con la semantica del runner: 1.200 sleep nominali da 500 ms più elaborazione. È distinta dalla durata richiesta di 600 s e dal tempo totale, che include warm-up e acquisizioni iniziali.

Esiste dunque una perdita geometrica dovuta alla discretizzazione temporale, ma anche una perdita di dati utilizzabili secondo i controlli di freshness. I contatori attestano le esclusioni; non spiegano da soli se la causa sia mercato poco attivo, canale tardivo, trasporto o scheduling. Il buffer non contiene l'età dei singoli canali per ogni mid: non posso qualificare retroattivamente una freshness più stretta o una nuova frequenza. Allargare la tolleranza non rende fresco un punto e non ricrea i mid assenti.

## Campionamento più frequente: valutazione separata

Con passo periodico ideale di 500 ms e fase del proxy uniforme, senza jitter né buchi, un limite di 250 ms copre il **50%** delle fasi. È un calcolo geometrico, non una stima del tasso reale di questo file. A 250 ms il ritardo ideale massimo è già 250 ms, con poco margine per jitter; a **200 ms** restano nominalmente 50 ms di margine. I gap reali multi-secondo non vengono eliminati da nessuno di questi ragionamenti.

| Passo nominale | Tentativi/coppia in 600 s | Totale due coppie | Moltiplicatore letture/buffer |
|---:|---:|---:|---:|
| 500 ms attuale | 1.200 | 2.400 | 1× |
| 250 ms | 2.400 | 4.800 | 2× |
| 200 ms | 3.000 | 6.000 | 2,5× |
| 100 ms | 6.000 | 12.000 | 5× |

Questi sono conteggi nominali, non CPU misurate né una promessa di scalabilità lineare. A parità di proxy, la ricerca nativa dei mid per i markout scansiona fino a O(proxy × orizzonti × campioni); profili e serializzazione devono elaborare più dati. Le stesse sottoscrizioni WebSocket non implicano il doppio del traffico solo perché si legge più spesso, ma crescono letture, allocazioni, memoria e dimensione delle evidenze.

Un loop più frequente può leggere più volte lo stesso stato: quei punti non sono automaticamente nuova informazione indipendente. I limiti di freshness devono restare congelati. In un futuro esperimento andrebbero misurati ritardo effettivo del loop, CPU/RAM, età dei canali, coverage e match per proxy, oltre al conteggio di punti. Va anche progettata esplicitamente la durata del warm-up: i 60 tentativi nativi cambierebbero durata nominale da 30 a 12 secondi passando semplicemente da 500 a 200 ms. Non basta quindi cambiare un flag e dichiarare equivalente l'acquisizione.

**Raccomandazione:** usare questo replay per separare i due fenomeni, mantenere la policy attuale in produzione e considerare 400 ms a 1 s / 500 ms a 5 s soltanto come candidati documentati. Per una feature temporale più precisa, progettare prima una prova controllata a 200 ms con tolleranza 250 ms e gate invariati. Non interpolare il file attuale per predirne l'esito. Nessuna modifica economica, nuovo consenso o qualifica strumenti discende da questa analisi.
