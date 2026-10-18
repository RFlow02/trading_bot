# Coverage: risultati, limiti e raccomandazione

La formula attuale viene riprodotta esattamente. Nell'acquisizione IOTX/ZK, sostituire il minimo con l'intersezione non recupera né elimina un solo intervallo: spread, bid, ask e mid hanno gli stessi timestamp e valori validi. La perdita temporale misurata è interamente dovuta alla regola che elimina i gap oltre 1 secondo. Questo non significa che quei secondi fossero tutti stale: il dato non contiene la cronologia necessaria per verificarlo.

La priorità è raccogliere telemetria per tentativo, con un esperimento separatamente autorizzato e qualificato. L'intersezione è la definizione più fedele del supporto simultaneo, ma cambiarla oggi non risolve i buchi osservati. Non propongo di allargare max_gap per ottenere PASS, né di equiparare 200 ms a un miglioramento già dimostrato.

## Provenienza e riproduzione

Base del nuovo branch: `e1ec1f8991f1394af8870ff3cb825b2ef8052520`, come richiesto. Il dataset originale resta in `docs/MARKOUT_TOLERANCE_COUNTERFACTUAL_V1/evidence/source_targeted.json`, senza modificarlo o duplicarlo.

- SHA-256 verificato prima del parsing: `7cfe7181f7301f94f786ae22599cfad5e17c931e623abcbabb95553cb4688489`.
- Acquisizione originale: `2026-10-18T08:38:59.964839+00:00` – `2026-10-18T08:49:47.835080+00:00`; elapsed globale circa 647,870 s, comprendente operazioni preliminari, warm-up e costruzione del report.
- Commit di acquisizione: `913cd933764bfe1f2b0588d4166d595bd190e92d`.
- Requested 600 s; 1.200 tentativi per coppia; passo nominale 500 ms; max_gap 1 s; freshness ticker/depth/flow 2.000 ms; markout 250 ms a 1/5 s. Il gate coverage resta 80%.
- Nove confronti canonici esatti: due profili integrali, due array gross, due array post-fill, due coverage della diagnostica e risultati integrali del Selector. Non si verifica solo il campo coverage dichiarato.
- La CLI verifica un digest atteso indipendente, rifiuta JSON ambiguo/non finito, non sovrascrive directory e interrompe ogni scenario qualificato se il replay diverge. I test bloccano socket e DNS.

## Che cosa misura la formula

Per ciascuna serie k, `S_k` è l'unione degli intervalli `[t_i,t_(i+1))` con valore corrente finito e `0 < t_(i+1)-t_i <= max_gap`. Il valore successivo non viene usato per validare il valore corrente. Timestamp duplicati producono durata zero; non si aggiunge tempo prima del primo campione o dopo l'ultimo. Il confronto della soglia usa i float originali, senza arrotondamenti.

La misura attuale è `min(|S_spread|, |S_bid|, |S_ask|) / T`. L'intersezione esatta è `|S_spread ∩ S_bid ∩ S_ask| / T`, con `T = window_end-window_start`. Il minimo è un limite superiore dell'intersezione, non una sua identità matematica. Entrambe misurano un supporto costruito dalla regola degli intervalli: nessuna delle due dimostra da sola freshness continua tra due letture.

Controesempio deterministico: finestra [0,3], spread valido solo [0,1), bid solo [1,2), ask solo [2,3). Le durate individuali sono tutte 1 s; min dà 33,3333%, intersezione 0%. I test costruiscono questi supporti con valori nulli fuori dall'intervallo valido, senza ordinare o riparare l'input. Nel dato concreto, invece, l'eccesso del minimo è **0 secondi** in tutti e cinque gli scenari.

## Campioni, tempo e denominatori

| Metrica | IOTX/USDT | ZK/USDT |
|---|---:|---:|
| Campioni / tentativi | 969 / 1.200 | 958 / 1.200 |
| Frazione di campioni registrati | 80,750000% | 79,833333% |
| Durata effettiva del profilo | 610,265000 s | 610,265000 s |
| Tempo valido spread / bid / ask | 475,952999 s ciascuno | 460,244999 s ciascuno |
| Coverage attuale e intersezione | 77,991200% | 75,417237% |
| Tempo escluso per gap > 1 s | 134,312001 s | 150,020001 s |
| Tempo perso per valori nulli/non finiti | 0 s | 0 s |
| Bordi scoperti nella finestra del profilo | 0 s | 0 s |
| Stesso numeratore / 600 s | 79,325500% | 76,707500% |
| Intersezione ritagliata a 600 s dal primo record | 77,887333% | 74,996667% |
| Tempo incluso nei 600 s così ancorati | 467,323999 s | 449,979999 s |
| Completezza dei valori condizionata alla geometria utilizzabile | 100% | 100% |

La frazione di campioni non pesa la durata dei buchi. IOTX supera 80% come conteggio ma fallisce correttamente il gate temporale attuale. Dividere il tempo di una finestra di 610,265 s per 600 s è una sola sensibilità al denominatore: mescola periodi diversi e può persino superare 100% su altri dati. Il diagnostico espone anche l'intersezione ritagliata a una finestra di 600 s, ma l'ancora è dichiaratamente il primo record: l'inizio effettivo dei tentativi, prima del primo campione accettato, non è salvato. Non si può ricostruire una coverage esatta sulla finestra di scheduling originaria.

La metrica condizionata divide l'intersezione valida per l'unione degli intervalli con geometria positiva e sotto soglia, ignorando i valori. Nel dato sincronizzato e finito è 100% perché il denominatore esclude già tutti i buchi; descrive completezza condizionata dei valori, non disponibilità del feed. Non è un sostituto del gate.

## Sensibilità offline, senza qualifica di policy

| Coppia | Max gap s | Coverage min = intersezione | Inclusi s | Esclusi s | N gap esclusi per ciascuna serie | Delta baseline pp |
|---|---:|---:|---:|---:|---:|---:|
| IOTX | 0,5 | 3,277265% | 20,000000 | 590,265000 | 928 | -74,713936 |
| IOTX | 0,75 | 77,991200% | 475,952999 | 134,312001 | 33 | 0 |
| IOTX | 1,0 | 77,991200% | 475,952999 | 134,312001 | 33 | 0 |
| IOTX | 1,5 | 78,992405% | 482,062999 | 128,202001 | 27 | +1,001204 |
| IOTX | 2,0 | 80,496014% | 491,238999 | 119,026001 | 21 | +2,504813 |
| ZK | 0,5 | 2,785675% | 17,000000 | 593,265000 | 923 | -72,631562 |
| ZK | 0,75 | 75,417237% | 460,244999 | 150,020001 | 53 | 0 |
| ZK | 1,0 | 75,417237% | 460,244999 | 150,020001 | 53 | 0 |
| ZK | 1,5 | 77,244640% | 471,397000 | 138,868000 | 42 | +1,827403 |
| ZK | 2,0 | 79,742243% | 486,639000 | 123,626000 | 32 | +4,325006 |

L'apparente superamento di 80% di IOTX a 2 s è un risultato della formula modificata offline. Non è un PASS del Selector, non autorizza un rilascio e non prova che gli intervalli recuperati siano rimasti freschi. Il Selector viene rigiocato solo alla baseline, integralmente identica all'acquisizione.

| Distribuzione gap, secondi | N | Min | p25 | Mediana | p75 | p95 | Max |
|---|---:|---:|---:|---:|---:|---:|---:|
| IOTX, tutti | 968 | 0,500 | 0,506 | 0,511 | 0,513 | 0,515 | 18,302 |
| IOTX, > 1 s | 33 | 1,001 | 1,534 | 2,531 | 5,589 | 11,694 | 18,302 |
| ZK, tutti | 957 | 0,500 | 0,507 | 0,511 | 0,513 | 1,014 | 8,633 |
| ZK, > 1 s | 53 | 1,001 | 1,517 | 2,039 | 4,084 | 6,611 | 8,633 |

Quantili nearest rank, mediana aritmetica. Nel JSON ci sono distribuzioni e lista completa dei gap esclusi per serie e scenario, con estremi temporali originali.

La regola ha una discontinuità importante: un intervallo di 1,000 s vale tutto; uno di 1,001 s vale zero, non 1,000 s. L'intervallo 1,001 s compare in entrambi gli strumenti. Nei 33/53 gap esclusi il primo secondo ammonta aritmeticamente a 33/53 s, mentre l'eccesso oltre 1 s è 101,312001/97,020001 s. Recuperare quei primi secondi richiederebbe però una nuova assunzione sul mantenimento del dato, non dimostrata dal file. Nessuna versione capped-hold viene usata per qualificare la coverage.

I campioni grezzi non vengono cancellati: l'esclusione riguarda il peso temporale dell'intervallo in questa metrica. I relativi endpoint restano nel buffer e nelle evidenze. Non va quindi confusa una perdita di supporto attribuita dalla formula con la distruzione di osservazioni esistenti.

Il crollo con max_gap=0,5 s è un secondo esempio: sopravvivono solo 40/34 intervalli esattamente da 500 ms. Il passo nominale non è un upper bound dei timestamp osservati. La mediana di 511 ms basta per far scartare quasi tutte le normali letture con un cutoff di 500 ms; 0,75 e 1 s invece danno lo stesso supporto nel file.

## Freshness e registrazione: audit del percorso nativo

| Fase | Semantica effettiva | Cosa dimostra questo file |
|---|---|---|
| `is_state_ready` | Book consumabile e tutti i campi richiesti non nulli, compresi clock trade. Non è un test completo di validità numerica | Nessun rifiuto not-ready durante osservazione |
| `is_state_fresh` | Book consumabile; clock locali ticker/depth/flow presenti; ogni età inclusa in [0,2.000] ms. Età negativa rifiutata | 231 / 242 tentativi falliscono il controllo aggregato |
| Ticker stale | `now_ms - ticker_received_ms > 2.000`, oppure clock mancante/futuro | Conteggio per causa UNAVAILABLE |
| Book stale | `now_ms - depth_received_ms > 2.000`, oppure clock mancante/futuro | Conteggio per causa UNAVAILABLE |
| Flow stale | `now_ms - flow_updated_ms > 2.000`, oppure clock mancante/futuro | Conteggio per causa UNAVAILABLE |
| Book non consumabile | Veto sia ready sia fresh; contatori potenzialmente sovrapposti | In questo run nessun not-ready, quindi nessun veto book osservato al punto di controllo ready; nessuna cronologia intra-tentativo |
| `record_market_state` | Rifiuto atomico per quote mancanti/non finite/non positive/incrociate o timestamp precedente all'ultimo; duplicato temporale ammesso. Costruzione del segnale prima di mutare il buffer | 0 rifiuti record, nessun runtime failure dichiarato, profili costruiti |
| `build_pair_profile` | Timestamp non decrescenti nella finestra, valori non negativi finiti o nulli; durata positiva; intervalli lunghi eliminati successivamente | Tutta la perdita misurata viene dai gap, non da rifiuti numerici di questo dataset |

Il flow clock è un heartbeat di ricalcolo locale della finestra trade di 5 s, aggiornato da `flow_loop` circa ogni 100 ms anche quando non arriva un nuovo trade. `trade_received_ms` è richiesto da ready ma la sua età non è controllata da fresh. Freshness del flow non equivale a recente attività di trading: sono semantiche diverse, documentate e testate senza cambiarle. Un ticker/book aggiornato con prezzi uguali può essere valido; un book statico non dimostra assenza di opportunità economica.

Nel loop i controlli ready e fresh sono eseguiti entrambi; i relativi contatori possono sovrapporsi e non vanno sommati in generale. In questo file not-ready e record-rejected sono zero: 231/1.200 = 19,25% e 242/1.200 = 20,1667% sono perdite di tentativi attribuibili al controllo freshness aggregato. Non sono secondi e non si possono sottrarre dai 134/150 s per ricavare un residuo di scheduling. Le età eventualmente registrate per fallimenti finali di warm-up non sostituiscono una cronologia per tentativo; entrambe le coppie qui completano il warm-up.

I trade proxy vengono consumati prima del filtro ready/fresh; la presenza di un proxy non prova l'esistenza di mid freschi attorno al target. Il callback `on_market_state` precede la registrazione: nessun costo separato del callback è misurato. Il JSON non permette di ripartire i buchi fra ticker, depth, flow, ricezione lenta, rete, CPU o scheduler.

## Scheduling e informazione duplicata

Il codice esegue sleep relativo, poi elaborazione, poi un nuovo sleep. Il lavoro si aggiunge quindi al periodo; non esiste compensazione su scadenze assolute. La finestra registrata è 610,265000 s, cioè **10,265000 s (+1,710833%) oltre i 600 s richiesti**. Questa differenza è misurata fra primo e ultimo record, non una misura isolata del tempo CPU.

Il confronto con `(1.200-1) × 0,5 = 599,5 s` darebbe 10,765000 s di eccesso solo assumendo che i record agli estremi coincidano con il primo e ultimo tentativo. Il file non salva gli indici di tentativo dei record: non qualifico quell'assunzione come drift misurato. La mediana di 511 ms è una statistica dei gap tra record accettati, non della sequenza completa dei risvegli. Mancano clock monotonic per separare attesa richiesta, oversleep, elaborazione, pause del feed e possibili variazioni dell'orologio civile.

Inoltre `now_ms` viene letto prima dell'await che controlla i task falliti e riusato per tutti gli strumenti del giro. Il clock di ricezione può avanzare mentre quel controllo attende: teoricamente può risultare un'età negativa rispetto a un `now_ms` ormai precedente, oppure uno stamp non coincidente col vero istante di valutazione. Il test verifica il rifiuto nativo dell'età negativa; il dataset non dimostra che questo caso sia accaduto. È un punto da misurare prima di proporre una correzione operativa separata.

IOTX ha **485/968 (50,1033%)** coppie di snapshot consecutivi identiche sui quattro valori salvati; ZK **568/957 (59,3521%)**. Sono uguaglianze dei valori di ricerca, non identità degli aggiornamenti WS: possono esserci eventi nuovi con gli stessi valori. Non si può ricostruire la frequenza reale del feed o il numero di osservazioni indipendenti dai soli record. A 200 ms i tentativi crescono, ma l'evidenza informativa va misurata con contatori/identità di aggiornamento separati.

## Decisione tecnica e quattro risposte

1. **Matematicamente corretta rispetto alla definizione attuale? Sì.** Replay esatto della funzione nativa e di tutti i campi dei profili; baseline e diagnostica coincidono. In generale il minimo non è corretto se lo si interpreta come intersezione simultanea.
2. **Continuità reale dei dati utilizzabili? Solo parzialmente.** Nel caso concreto coincide col supporto simultaneo sotto la regola hard-gap. Non dimostra validità continua dentro gli intervalli, omette il periodo prima del primo/oltre l'ultimo record e ha discontinuità al cutoff. Il file non consente di qualificare la continuità della freshness fra le letture.
3. **Quanto dipende da gap, freshness, scheduling?** Il 100% della perdita della formula in questo profilo è 134,312001/150,020001 s in 33/53 gap. Osserviamo separatamente 231/242 rifiuti freshness, zero not-ready/record-rejected. La conversione di quei rifiuti in secondi e la ripartizione per canale o scheduler sono non identificabili; non sono quantità additive. L'eccesso della finestra rispetto al richiesto è 10,265000 s, con cause non separabili retroattivamente.
4. **Prima formula, campionamento o raccolta? Prima osservabilità.** Aggiungere in un lavoro separato telemetria opt-in e poi confrontare A/B/C col protocollo allegato. Proporre l'intersezione esatta come futura metrica di supporto simultaneo, conservando per confronto la baseline storica. Per errori temporali più piccoli, 200 ms/250 ms è un candidato ingegneristico più coerente di allargare semplicemente la tolleranza, ma va misurato: non risolve dati stale né garantisce più informazione. Nessuna modifica al gate 80%, max_gap, markout, cadenza, Selector o percorso operativo è applicata.

Un'eventuale futura coverage causale dovrebbe distinguere finestra di tentativi, percentuale di tentativi utilizzabili, geometria dei record e durata in cui ciascun canale soddisfa i propri limiti, con una politica esplicita tra osservazioni. Le età per tentativo permettono di verificare i punti campionati; per ricostruire lo stato continuo servono anche timestamp degli aggiornamenti/invalidazioni e una definizione di hold. Non basta rinominare il minimo o adottare il 100% condizionato.
