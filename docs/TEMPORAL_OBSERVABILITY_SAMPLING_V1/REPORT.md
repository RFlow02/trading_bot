# Risultato tecnico e overhead locale

La telemetria temporale opt-in è integrata nel runner Targeted e nel Market Observer, con writer separato, limiti di memoria/disco e lettore offline che riconcilia le misure con i dati nativi. Il default resta OFF. La frequenza 200 ms usa il parametro già esistente; un budget warm-up sperimentale esplicito permette 30 s nominali sia con 60 sia con 150 tentativi. Gli sleep relativi, i gate, il Selector e la tolleranza predefinita restano invariati.

Il risultato qualifica la strumentazione e prepara l'esperimento. **Non è stata eseguita alcuna acquisizione MEXC live.** I risultati seguenti provengono da un generatore sintetico autonomo e da risorse misurate localmente; non provengono da un ricampionamento dei dati storici IOTX/ZK e non dimostrano l'utilità economica dei 200 ms.

## Differenziale e correttezza

Il benchmark esegue ciascun caso in un processo nuovo. Confronta tre modalità:

- SOURCE_OFF: observer originale estratto esattamente dal commit `ce13cd5fac57f03e99d85dbdde33863203dab874`.
- OFF: codice attuale, telemetria disattivata.
- ON: stessi eventi, clock e parametri con telemetria attiva.

Tre repliche per frequenza, ordine dei modi alternato: 18 processi. Tutti gli output nativi canonici coincidono all'interno di ciascuna frequenza, compresi buffer, profili e risultati Selector. Tutti i sei casi ON hanno evidenza completa e zero righe perse. Le prove unitarie confrontano anche ordine/contenuto dei callback ed eccezioni native, fault del writer, hash e casi temporali avversariali.

L'analisi offline non accetta un semplice stato COMPLETE: verifica catena SHA, dimensioni/righe, identità, clock monotonic, età, cause coerenti con i controlli nativi, indici dei record, uguaglianza snapshot, contatori aggregati e replay integrale di profili e Selector. Una divergenza dà UNAVAILABLE, senza metriche presentate come qualificate.

## Metodo del benchmark

Eventi e wall/monotonic sono simulati per 1.200/3.000 tentativi per strumento, due coppie, 600 s nominali. Il generatore introduce gli stessi tre rifiuti ticker, uno sovrapposto depth e un veto record per coppia in tutti i modi. Le età e i tempi di loop della fixture sono input di simulazione, non misure di rete o del jitter live.

Per permettere al writer di lavorare senza attendere 600 s reali, l'harness fa una pausa reale richiesta di 1 ms ogni 16 giri; il timer Windows può attenderne di più. È pacing artificiale uguale nei modi, non una modifica dello scheduler operativo. Tempo fisico, CPU, RSS, serializzazione e dispatch sono misurati localmente. Il tempo fisico include creazione del loop, fixture, profili e chiusura writer; la scrittura del JSON finale del benchmark avviene dopo quella regione temporale ed è conteggiata in byte separatamente.

Processi isolati evitano di ereditare un picco RSS da un caso precedente. Il picco include import, fixture e buffer nativi: non è memoria esclusiva della telemetria. Le misure CPU del sistema mostrano quantizzazione e variabilità; un valore zero del thread writer in alcune repliche non dimostra assenza di costo, mentre la serializzazione ha tempo wall misurabile.

## Misure locali: tre repliche per riga

CPU in secondi; RSS è il massimo picco di processo fra le repliche, in byte.

| Passo | Modo | CPU mediana | CPU min–max | Wall mediana s | Max peak RSS B | Max sidecar B |
|---|---|---:|---:|---:|---:|---:|
| 500 ms | SOURCE_OFF | 0,265625 | 0,234375–0,468750 | 1,331520 | 145.547.264 | 0 |
| 500 ms | OFF | 0,187500 | 0,171875–0,296875 | 1,331780 | 148.967.424 | 0 |
| 500 ms | ON | 0,296875 | 0,171875–0,843750 | 1,342929 | 150.085.632 | 1.733.821 |
| 200 ms | SOURCE_OFF | 1,171875 | 1,140625–1,187500 | 3,836251 | 154.550.272 | 0 |
| 200 ms | OFF | 1,140625 | 0,984375–1,296875 | 3,839336 | 158.838.784 | 0 |
| 200 ms | ON | 1,250000 | 1,078125–1,687500 | 3,846790 | 159.703.040 | 4.356.968 |

La differenza fra mediane ON e OFF è circa **0,109375 CPU s** a entrambe le frequenze in questa matrice. La dispersione, soprattutto a 500 ms, non sostiene una stima percentuale precisa o una promessa di overhead costante. Il valore OFF inferiore a SOURCE_OFF non è prova di un'ottimizzazione: non è stato cambiato alcun algoritmo per accelerare la baseline.

La mediana della sola serializzazione è circa 17,9175 ms a 500 ms e 44,0443 ms a 200 ms; il solo dispatch produttore circa 5,9760 e 14,9148 ms complessivi. Questi non sono il costo completo dell'instrumentazione: fotografia, classificazione, clock e risorse appartengono anche al costo del processo. Non sommare writer CPU a process CPU, che già lo include.

Le repliche rappresentative salvate producono 2.402/6.002 righe, perché in questa fixture entrambe le coppie superano il warm-up al primo giro. I massimi teorici con warm-up esaurito sono 2.520/6.300 righe, non la misura di questo test. I sidecar osservati stanno sotto il limite 16 MiB; JSON nativo più sidecar valgono circa 3,36/8,40 MB decimali nei due casi rappresentativi. Il limite rigido riguarda i nuovi file della telemetria, non il report nativo preesistente, il cui volume dipende anche dai trade/proxy reali.

## Evidenze conservate

- [Matrice integrale overhead](evidence/overhead.json) con tutte le 18 misure, digest degli output nativi e confronti SOURCE_OFF/OFF/ON.
- [Fixture A integrale](evidence/fixture_A.json), [manifest A](evidence/fixture_A.attempts/manifest.json) e [readout A](evidence/fixture_A_readout/temporal.md).
- [Fixture C integrale](evidence/fixture_C.json), [manifest C](evidence/fixture_C.attempts/manifest.json) e [readout C](evidence/fixture_C_readout/temporal.md).
- I readout JSON includono per coppia cause e sovrapposizioni, età, geometria coverage/ledger, tentativi dentro i gap, lag markout a 250/400 ms, snapshot ripetuti e watch returns distinti. Sono fixture e restano etichettate come tali.
- I report FULL integrali, log e manifest della consegna documentano identità ed esiti. Le restanti acquisizioni sintetiche della matrice rimangono conservate localmente in `temporal_overhead_qualified/` accanto al checkout; non sono sovrascritte.

## Che cosa manca prima di decidere sui 200 ms

Il codice rende osservabili i predicati di freshness e i tempi software; non può inventare la serie dei prezzi non acquisiti. I due audit storici restano validi come replay dei propri input, ma le età storiche mancanti non diventano ricostruibili grazie alla nuova telemetria.

200 ms è un candidato tecnicamente supportato, non promosso. Il benchmark dimostra integrità e un costo locale finito sotto questo carico sintetico. Una nuova sessione può avere un volume WS/trade molto diverso, contesa dell'event loop e più proxy, quindi costi profili/markout diversi. Prima di stabilire accettabilità servono budget host dichiarati e finestre pubbliche autorizzate con dati realmente freschi.

La nuova evidenza misura i ritorni osservati dall'adapter; non registra tutti i frame di rete né una storia completa degli eventi del venue. Può misurare record freschi, lag e nuovi ritorni fra snapshot, ma non dimostrare indipendenza economica o causalità fra finestre A/C non equivalenti. Per una separazione completa rete/venue/software o un confronto causale appaiato servirebbe un replay di eventi più completo, qualificato separatamente.

La raccomandazione è usare il [protocollo](PROTOCOL.md) per il prossimo pilot autorizzato, conservando anche i FAIL. Nessuna soglia viene allargata per ottenere un PASS e nessun percorso di ordini, Paper, E3B-4 o release viene promosso da questa qualifica.
