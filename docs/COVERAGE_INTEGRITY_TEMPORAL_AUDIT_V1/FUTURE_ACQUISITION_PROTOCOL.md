# Protocollo proposto: osservabilità e confronto A/B/C

Questo documento è un progetto per una futura acquisizione, da implementare e qualificare separatamente. Non abilita chiamate live, ordini o modifiche all'observer. Nessun record a 200 ms viene sintetizzato dal file attuale.

## Diagnostica opt-in a costo limitato

Proporre un flag esplicito `--attempt-telemetry` con default spento e un writer locale. Nessun nuovo endpoint o task di acquisizione. Una riga per tentativo e strumento, compresi warm-up e rifiuti. Il percorso spento deve mantenere identici comportamento, scheduling e risultati; anche l'overhead acceso va misurato e confrontato.

Schema versionato, timestamp interi e offset relativi all'origine di sessione per contenere lo spazio. I campi mancanti restano nulli, mai zero:

| Gruppo | Campi proposti |
|---|---|
| Identità | schema, session_id, attempt_index, phase WARMUP/OBSERVATION, symbol/instrument id, shared-loop index |
| Loop | monotonic ns prima/dopo sleep, sleep richiesto, deadline teorica, wake monotonic, inizio/fine controllo stream, inizio/fine valutazione per simbolo, fine callback/record, fine giro |
| Clock | wall ms realmente passato al controllo nativo, wall ms al momento della fotografia diagnostica, monotonic corrispondenti; flag di salto wall/monotonic |
| Canali | copie dei receive clock ticker/depth, flow_updated, trade_received; età rispetto all'esatto now nativo; anche exchange timestamp quando già disponibile |
| Ready/validità | booleani native ready/fresh, missing-ready-field bitmask, book state/lineage/nonce e invalidation generation; nessuna chiamata ricostruttiva che muti lo stato |
| Motivi | bitmask multicausa: CLOCK_MISSING/FUTURE per canale, TICKER_STALE, DEPTH_STALE, FLOW_STALE, BOOK_NONCONSUMABLE, NOT_READY, RECORD_REJECTED; quote invalid/nonfinite e rollback distinti quando determinabili senza cambiare il controllo |
| Registrazione | indice buffer prima/dopo, timestamp e digest dei quattro valori, eventuale errore originale; non cambiare eccezioni o flusso dei rifiuti |
| Aggiornamenti | contatori locali di arrivi ticker/depth/trade e ultimo update monotonic; flow-recompute counter distinto da nuovi trade; book seq/nonce solo se già presente |
| Costi | tempo CPU processo ai bordi fase, high-water RSS, numero righe, byte emessi, dropped/truncated counters, tempo writer/flush; costo profili/markout/serializzazione separato |

Fotografare insieme valori e clock senza await intermedio. Conservare sia il `now_ms` usato realmente dalla policy sia il tempo della fotografia: il secondo non deve correggere silenziosamente l'età usata dal primo. Registrare tutte le cause applicabili, perché ready/fresh possono fallire contemporaneamente. Una label principale facoltativa non sostituisce le bitmask. `FLOW_STALE` riguarda il ricalcolo locale, non l'età dell'ultimo trade.

Limiti iniziali da qualificare: righe UTF-8 NDJSON <=1.024 byte con chiavi compatte/dizionario di campi nel manifest, buffer writer <=64 KiB, coda <=128 righe e tetto file 16 MiB per sessione di due coppie/600 s. I contatori di aggiornamento sono scalari per canale, non uno storico illimitato. Non memorizzare interi book o trade aggiuntivi; riusare le evidenze già previste. Rotazione solo su chunk all'interno del tetto totale, ciascuno con SHA-256; niente overwrite di evidenze precedenti.

Con C, 3.000 × 2 righe observation più al massimo 150 × 2 warm-up = 6.300 righe: <=6.451.200 byte più manifest, entro il budget. È un limite progettuale se il vincolo 1.024 byte viene rispettato, non la misura di un'acquisizione eseguita. Verificare schema, lunghezza massima e troncamento nei test prima dell'integrazione. Se writer lento/coda piena/tetto raggiunto, registrare l'incompletezza nei contatori finali senza bloccare il loop; il risultato diagnostico temporale è UNAVAILABLE e non qualificabile. Nessuna perdita silenziosa.

Per qualificare l'overhead: due replay locali identici con flag spento/acceso; verificare byte/outcome operativi uguali dove deterministici e misurare CPU, allocazioni e jitter separatamente. Nella successiva acquisizione salvare un controllo del costo del writer, così da non attribuire al feed ritardi introdotti dalla diagnostica. Un telemetry FAIL non deve trasformare un precedente FAIL operativo in PASS.

## Disegno del confronto

| Scenario | Passo nominale | Tolleranza markout | Tentativi/coppia 600 s | Due coppie | Geometria ideale del ritardo |
|---|---:|---:|---:|---:|---|
| A, baseline | 500 ms | 250 ms | 1.200 | 2.400 | max <500 ms; 50% delle fasi uniformi entro 250 ms |
| B, replay di A | 500 ms | 400 ms | 1.200 | 2.400 | stessa acquisizione; 80% delle fasi ideali entro 400 ms |
| C, candidato | 200 ms | 250 ms | 3.000 | 6.000 | max <200 ms, margine nominale 50 ms; 100% delle fasi ideali |

Le percentuali sono geometria di una griglia ideale con fase uniforme, nessun buco e nessun jitter: non previsioni del match rate o del P&L. A 1 s il tetto temporale di 400 ms significa fino a 40% di slittamento dell'orizzonte; 250 ms fino a 25%. A 5 s valgono rispettivamente 8% e 5%. C non produce per definizione osservazioni nuove o più fresche; i tre limiti freshness restano 2.000 ms. Non riempire i vuoti né scegliere un mid precedente al target.

B va calcolato sullo stesso buffer di A, cambiando solo il limite del diagnostico offline: è un confronto appaiato che evita differenze di mercato fra acquisizioni. C richiede nuovi dati reali in un lavoro futuro autorizzato. Preferire un solo stream pubblico condiviso per strumento e un confronto offline di A su un sottoinsieme di tentativi C realmente registrati, se una futura architettura lo consente senza alterare il comportamento nativo. Con passi 200/500 ms non basta prendere ogni n-esimo punto: le griglie si riallineano solo ogni 1 s. Un tale sottoinsieme non è una replica dello scheduling nativo di A; va dichiarato come confronto appaiato di osservazioni disponibili e affiancato da run A/C separati. Non creare timestamp o prezzi intermedi.

In assenza di replay di eventi completo, fare finestre A/C alternate, una sola modalità di osservazione operativa alla volta, stessi strumenti, durata e host; ordine bilanciato, per esempio A-C-C-A, ripetuto almeno tre blocchi. Non eseguire due nuovi observer simultanei che si contendono risorse e falsino il jitter. La variazione del mercato tra finestre resta un confondente: riportare dispersione per finestra, conteggi e dati mancanti, senza inferire causalità da medie aggregate. B resta il replay appaiato di ogni A.

## Warm-up e durata

Con il limite nativo di 60 tentativi, il budget sleep è 30 s a 500 ms ma 12 s a 200 ms, prima dell'overhead. Nel dato originale IOTX diventa READY al tentativo 23 e ZK al 57: 11,5/28,5 s di sleep nominali dalla partenza, non latenze misurate. Il codice smette di controllare nel warm-up una coppia già pronta; l'osservazione successiva ricontrolla sempre ready/fresh.

Nel confronto futuro, pre-dichiarare un budget wall/monotonic equivalente di almeno 30 s per il warm-up di entrambi: 60 tentativi A e 150 C se si mantiene questa struttura. È una modifica esplicita da qualificare, non presente in questo branch. Non iniziare da stati diversi e poi attribuire al passo un diverso tasso di ammissione. Conservare i FAIL di warm-up, senza ripetere la finestra fino a ottenere un PASS.

Il runner attuale limita i tentativi, non una deadline di 600 s. Registrare quindi richiesto, numero tentativi, durata monotonic completa dei tentativi e span del profilo separati. Per un futuro confronto a durata wall fissa usare una deadline dichiarata e qualificata; non presentare la modifica di scheduler come parte silenziosa dell'effetto 200 ms. Prima confrontare A/C con la stessa logica di sleep relativo, poi eventualmente qualificare scadenze assolute in un esperimento distinto.

## Misure e costi da rendere riproducibili

Congelare commit, hash config, id strumenti verificati, host, runtime Python, carico concorrente e budget delle evidenze. Conservare SHA-256 di input/output e manifest. Soglie economiche, max_gap, filtri, formule native e gate restano uguali. Separare eventuali modifiche di instrumentazione da modifiche di policy.

- Per ogni canale: età p50/p95/p99/max, clock mancanti/futuri, intersezioni dei motivi di rifiuto; per loop: tempo sleep effettivo, oversleep, elaborazione, await stream check, callback, writer, ritardo rispetto alla griglia teorica e deriva. Differenze wall/monotonic segnalate, senza correggere i dati storici.
- Per coppia: tentativi, record, frazione utilizzabile, profilo nativo e intersezione esatta, gap e perdite per regola, intervalli di aggiornamento reali, snapshot identici e contatori di eventi distinti. Non assumere indipendenza statistica dei record o proxy.
- Markout 1/5 s: conteggi grezzi/match/scarti per lato, distribuzione dei ritardi e orizzonti effettivi, mediane/negativi, feature disponibili; no selezione della finestra più favorevole. Ricalcolare B da A senza cambiare campioni/proxy.
- CPU: process CPU seconds / wall seconds (core equivalenti), picco RSS e delta, misure a basso costo con stessa frequenza nei run, bytes/s e totale evidenze. Separare fase di osservazione e costruzione profili/markout/JSON. Registrare latenza di GC o pause solo se lo strumento non introduce overhead significativo.
- Con C, letture e potenziale dimensione dei buffer crescono nominalmente 2,5×. Non è una stima della CPU totale: i task WS sono gli stessi, la quota fissa del feed può dominare, i nuovi record possono duplicare stato. RAM e JSON crescono con record effettivi e proxy, non con una garanzia di informazione 2,5×.
- I profili richiedono almeno scansioni dei campioni e ordinamenti per percentili; i markout nativi cercano candidati scandendo i mid, fino a O(P × H × N), dove P sono proxy e H orizzonti. Returns/volatilità hanno altri costi dipendenti da N. Profilare i percorsi reali; nessun refactor algoritmico è incluso nel confronto.

Pre-dichiarare il criterio tecnico prima dei nuovi run: per esempio p95 jitter aggiuntivo C <50 ms, nessun overflow di telemetria, nessun peggioramento di skip/freshness a carico comparabile, risorse entro un budget host esplicito, e miglioramento dei lag misurato per dati/proxy realmente disponibili. Il margine di 50 ms è geometrico, non una garanzia; p95 non copre la coda e i FAIL vanno mantenuti. Non scegliere il risultato in base a PASS del gate o mediana economica più favorevole.

Decisione proposta: mantenere A operativo, usare B solo come diagnostico, provare C dopo la qualifica della telemetria. Se i buchi sono causati dai clock del feed, 200 ms può soltanto moltiplicare i tentativi rifiutati. Se il limite è la discretizzazione con canali freschi e costi sostenibili, C può ridurre lo slittamento mantenendo 250 ms. Prima di misurare queste due condizioni non è possibile promuovere C.
