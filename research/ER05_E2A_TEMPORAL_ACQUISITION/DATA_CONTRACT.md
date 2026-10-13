# ER05-E2A — Bundle di osservazioni

Ogni run usa una directory nuova esterna a trading_bot. I file sono locali: non
vengono automaticamente committati, caricati su GitHub o inviati ad altri sistemi.
Il manifest è prodotto anche per una run fallita/interrotta se il filesystem
permette la chiusura. Mancanza di manifest o verifica fallita = UNSEALED.

| File | Contenuto / confine |
|---|---|
| `config.json` | Configurazione effettiva, canonical JSON, prima della rete; SHA in manifest |
| `intent.json` | Avvio UTC, HEAD reale, hash dei sorgenti coinvolti, versioni runtime/librerie, pin richiesti; nessuna certificazione del feed |
| `reference_descriptor.pb`, `reference_schema_manifest.json` | Copie byte-identiche del riferimento Protobuf D1 del repository; non una promozione del decoder a multisymbol |
| `frames.ndjson` | Tutti i payload Protobuf acquisiti dal FrameTap, base64, SHA256, source/provenance/generation/sequence/ReceiveClock e flag di payload identico bounded; stesso ordine di ricezione |
| `public_rest.ndjson` | Singoli tentativi GET, URL, clock brackettati di inizio/fine, outcome, risposta JSON e testo ricevuto quando riusciti, errore quando falliti, header di rate/date/content-type osservati |
| `market.raw.jsonl` | Recorder qualificato schema 2: SESSION_START, ticker/book/trade, validità/gap/start/failure/stop, SESSION_END |
| `market.summary.json` | Summary invariata del collector qualified: durata, salute recorder, perdite, final state, lineage, seed, policy e sorgenti |
| `health.ndjson` | Campioni reali di età dall'attuale raw_state degli stream; non snapshot ripetuti del mercato, heartbeat venue o prova di completezza |
| `market_metadata.json` | Mercati richiesti normalizzati con `info` originale, precision mode, commissioni, minimi, tipi ordine e flag API; null se caricamento non disponibile |
| `SUMMARY.json` | Esito wrapper, errori, summary qualified, conteggi ricevuti/drained/persistiti, intervalli osservati per simbolo/famiglia, limiti espliciti |
| `manifest.json` | Dimensione reale e SHA256 di ogni altro file del bundle salvo manifest stesso e il suo hash |
| `manifest.sha256` | SHA256 dei byte di manifest.json; verifica offline disponibile |

Schema 2 conserva il suo contratto congelato. `timing.exchange_timestamp_ms`
è quello fornito da CCXT, nullable; `local_received_wall_clock_ms` e
`local_received_monotonic_ns` sono campionati subito dopo il ritorno di watch.
Enqueue e dequeue hanno tempi separati. I clock del sidecar sono campionati
prima del decode nel callback del Client, quindi non sono lo stesso confine.
Non si ordina il feed per timestamp exchange.

Native raw = payload Protobuf dopo il framing/trasporto WebSocket e prima del
decode MEXC; non pacchetto TCP e non frame RFC6455. `receipt.frame` nel sidecar è
null perché i byte sono in `frame_base64`, senza un secondo formato ambiguo.
Prezzi/quantità e publication/trade time originali rimangono nei byte. SHA del
payload verifica quei byte, non i campi float normalizzati. Il seed REST originale
resta nel journal; non viene sintetizzato alcun timestamp exchange del seed.
Il testo REST è il testo della risposta esposto da CCXT dopo il trasporto HTTP;
non è un'immagine byte-per-byte dei pacchetti HTTP compressi.

Header dopo un errore sono esplicitamente `headers_attributable_to_response=false`:
CCXT può trattenere l'ultima osservazione condivisa. Non si presenta quella come
risposta certa al tentativo fallito. I tentativi sono serializzati e distanziati;
nessun header di autenticazione, cookie o variabile ambiente viene archiviato.

`observed_intervals` riporta min/max dei timestamp realmente presenti e conteggi,
non una dichiarazione che ogni evento fra gli estremi sia osservato. La durata
nativa è misurata dal gate ACTIVE; gli intervalli comprendono anche quanto
ricevuto in startup/cleanup. Per una coppia/famiglia senza record il campo manca:
significa UNOBSERVED, non volume economico pari a zero. I conteggi missing exchange
timestamp non vengono colmati. `health.ndjson` mantiene separati qualità book e
recency dei singoli canali; STALE non viene convertito in gap di versioni.

Il cap 8 GiB è sui byte serializzati di `frames.ndjson`, non sul totale disco o
sulla memoria del processo. Il recorder ha la propria coda e guardia dei livelli.
Il buffer del tap è bounded; i frame drenati ma non scritti per errore sono perdita
locale esplicita, conteggiata contro le righe terminate effettivamente su disco.
Un'interruzione nel mezzo di una riga o un filesystem pieno può impedire il seal.
Controllare lo spazio disponibile prima della run; non c'è una promessa di un
massimo assoluto per tutti i file o di prestazioni a quattro simboli per due ore.

Verifica = identità dei file/dimensioni/hash, rifiuto di file mancanti/aggiunti e
percorsi estranei; non è firma, autenticazione della venue o qualificazione
causale. Non modificare i file di una run per correggere osservazioni; un'analisi
successiva deve produrre un proprio output con riferimenti al manifest originale.
