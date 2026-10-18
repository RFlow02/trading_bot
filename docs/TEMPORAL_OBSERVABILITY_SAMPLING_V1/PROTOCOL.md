# Protocollo operativo A/B/C

Questo incarico implementa e qualifica strumentazione con fixture. Le acquisizioni pubbliche descritte qui richiedono una successiva autorizzazione: non sono state eseguite. I due JSON IOTX/ZK storici non vengono ricampionati per inventare prezzi a 200 ms.

## Variabili congelate

| Scenario | Campionamento | Markout | Tentativi nominali/coppia | Warm-up esplicito |
|---|---:|---:|---:|---:|
| A | 500 ms | 250 ms | 1.200 / 600 s | ceil(30/0,5) = 60 |
| B | Identico buffer A | 400 ms, solo replay | Identici ad A | Nessuno nuovo |
| C | 200 ms | 250 ms | 3.000 / 600 s | ceil(30/0,2) = 150 |

Stessi simboli richiesti, metadata/identità/gate, configurazione Selector, freshness ticker/depth/flow 2.000 ms, max_gap 1 s e formule native. La cadenza è il parametro già esistente. Il nuovo budget warm-up è esplicito e nominale: non cambia il default di 60 tentativi e non introduce una deadline assoluta. Durata richiesta, tentativi, span wall dei record e durata monotonic delle fasi restano quantità distinte.

Lo scheduler continua a fare sleep relativa seguita da lavoro. La deadline ideale della telemetria serve soltanto a misurare la deriva. Un eventuale scheduler a scadenze assolute richiede un altro esperimento; non va introdotto contemporaneamente al cambio di passo.

## Prima dell'acquisizione

1. Congelare commit, runtime, hash config, strumenti esatti e identità host. Dichiarare budget CPU/RSS/disco accettabili per quell'host e precisione temporale richiesta prima di vedere gli esiti. Non dedurre un budget di produzione da un benchmark sintetico.
2. Verificare spazio per JSON nativo e sidecar. Il writer limita i propri file a 16 MiB; il report Research preesistente non viene troncato e va conteggiato separatamente. Una directory esistente non viene riusata.
3. Verificare la catena di lettura offline su una fixture e l'assenza di altri carichi deliberati di benchmark. Nessuna configurazione o gate va rilassato per far ammettere una coppia.
4. Usare una sola finestra pubblica simultanea per le due coppie; niente observer paralleli che si contendano risorse. Conservare warm-up FAIL, non ammissioni e sessioni incomplete, senza sostituire strumenti o ripetere finché risultano PASS.

I comandi sono nel README. Il JSON viene creato in modo esclusivo con telemetria ON; al termine conservarne il digest SHA-256 e spostare JSON e sidecar insieme. Il readout richiede il digest atteso e può ricevere un nuovo percorso sidecar senza riscrivere l'acquisizione.

## Sequenza e confronti

B è sempre appaiato ad A: lo stesso file, con la sola tolleranza 400 ms durante il replay. Non cambiano campioni, proxy, entry edge, formula, freshness, coverage o soglie. Il replay usa il primo mid registrato al target o dopo; nessuna interpolazione, mid precedente o dato futuro retrodatato.

Per A/C proporre almeno tre blocchi A-C-C-A, con ordine e orari dichiarati prima, stessi strumenti e host. Analizzare ciascuna finestra e la dispersione tra finestre. L'alternanza attenua alcuni confondenti ma non rende equivalenti due mercati osservati in momenti diversi: una differenza non dimostra da sola l'effetto causale della cadenza.

Una prova più forte richiederebbe un replay completo degli eventi comuni con clock di ricezione e update identity, separatamente qualificato. Sottocampionare i record C non replica lo scheduling reale di A; 200/500 ms non consentono di scegliere semplicemente ogni n-esimo record. Non usare tale scorciatoia per dichiarare una prova controllata già ottenuta.

## Analisi per finestra

- Stato diagnostico COMPLETE, nessuna riga persa/troncata, manifest/digest coerenti, replay integrale nativo e riconciliazione dei contatori. Altrimenti UNAVAILABLE: i record parziali possono essere ispezionati ma non diventano una prova completa.
- Ready/fresh e cause applicabili anche sovrapposte; età ticker/depth/flow/ultimo trade p50/p95/p99/max; clock mancanti/futuri e riferimento nativo rispetto al tempo della fotografia. Il flow heartbeat resta distinto dall'arrivo di trade.
- Oversleep per giro, ritardo cumulativo rispetto alla griglia ideale, tempi del corpo del loop/stream/callback/record, costi di enqueue e writer. Controllare rollback wall e differenze wall/monotonic. Non attribuire il wall time di un await al solo calcolo CPU.
- Frazione di tentativi accettati, intervalli wall e monotonic tra record, gap >1 s e ledger escluso dalla formula, coverage nativa e intersezione. Il readout associa gli indici dei tentativi alle estremità wall dei gap: le cause per tentativo non sono una partizione dei secondi stale. In presenza di rollback wall il join agli intervalli ha limiti espliciti.
- Snapshot identici sui quattro valori di ricerca e contatori API return/processed trade, compresi record accettati senza un nuovo watch return. Più ritorni con prezzi uguali non provano nuova informazione indipendente. Un book statico valido non prova inattività economica.
- Proxy grezzi e disponibilità markout BID/ASK a 1 e 5 s, lag ed effettivi orizzonti, scarti per causa. Per A/B confrontare conteggio e composizione sugli stessi proxy; per C usare solo i prezzi realmente acquisiti.
- CPU processo e thread writer, RSS iniziale/finale e picco, byte del JSON nativo e sidecar, serializzazione, fase profili e markout. CPU e wall hanno ambiti diversi e non si sommano; il benchmark offline include già il writer nella CPU processo.

Il report offline contiene 250/400 anche per un file C, ma il confronto B definito dall'esperimento è il replay di A. Non qualificare una nuova tolleranza scegliendo il file con la mediana post-fill migliore.

## Criterio di decisione

Prima valutare la completezza e correttezza delle misure, poi la precisione temporale e le risorse, infine l'utilità aggiuntiva. Per C verificare una riduzione dei lag con canali freschi, senza crescita incontrollata dei duplicati o dei rifiuti; confrontare CPU/RSS con il budget host dichiarato. Il margine geometrico ideale è 50 ms fra passo 200 ms e tolleranza 250 ms, ma p95 non copre gli outlier e i buchi stale non spariscono accelerando i tentativi.

La copertura ideale delle fasi uniformi senza jitter/buchi è 50% per A, 80% per B e 100% per C. È una derivazione geometrica, non una previsione dei risultati delle sessioni. Non usare PASS del gate 80% come obiettivo di tuning.

| Domanda finale | Identificabile con questa telemetria | Limite |
|---|---|---|
| A: quale canale perde freshness? | Sì, i predicati applicabili alla fotografia nativa e le loro sovrapposizioni | Non distingue da sola venue silenzioso, trasporto, buffer dell'adapter e ritardo della task |
| B: quanto jitter/software delay? | Bracket di sleep/lavoro/await/record, deriva cumulativa e costi del writer | Oversleep non separa univocamente OS, contesa dell'event loop e altri carichi; i bracket perturbano leggermente la misura |
| C: quanta coverage perdiamo e dove? | Formula nativa, intersezione, ledger e tentativi associati ai gap | Freshness continua tra tentativi non è osservata; i secondi non sono ripartibili per semplice somma delle cause |
| D: 200 ms aggiunge informazione utile? | Più record realmente freschi, nuovi API return osservati e match/lag possono essere misurati | Indipendenza/valore economico e causalità fra finestre diverse restano non identificati; serve la futura acquisizione |
| E: costo accettabile? | CPU/RAM/disco effettivi sullo stesso host e confronto con budget pre-dichiarati | Il benchmark sintetico non promuove la cadenza live; senza budget host l'accettabilità resta UNAVAILABLE |

La raccomandazione attuale è mantenere le policy operative preesistenti e usare la telemetria per un futuro pilot autorizzato. Nessuna qualifica economica E3B-4, modifica di Risk/Health/OMS/Recovery/Accounting o nuova autorizzazione di esecuzione discende da questo lavoro.
