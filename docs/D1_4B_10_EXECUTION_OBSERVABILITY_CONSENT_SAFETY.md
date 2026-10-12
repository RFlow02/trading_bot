# STARK — D1.4B-10: osservabilità dell'esecuzione Paper e consensi monouso

Baseline `0fd1d81eb6d633c07da97073d6508b1eddba8771`. Nessuna Paper execution-enabled, nessun ordine reale, nessuna credenziale, nessuna modifica di strategia, piano, capitale, durate o modello FIFO. Evidenze esterne: `C:/Users/flavi/Documents/Python/Progetti/stark_evidence/d1_4b10/`.

## Esito

| Asse | Verdetto |
| --- | --- |
| **SOFTWARE** | **ACCEPTED** |
| **PAPER READINESS** | **GO** tecnico per un nuovo trial dello stesso piano, subordinato come sempre a un nuovo consenso e a un'autorizzazione esplicita dell'utente |
| **ECONOMIC EVIDENCE** | **INSUFFICIENT** |

Ora STARK distingue con evidenze verificabili:

- **«il nostro ordine non è stato eseguito»**: fill certificati dal journal, pari a zero;
- **«i dati non permettono di determinare se avrebbe potuto esserlo»**: opportunità non modellate riportate dal PaperExchange, legate al journal, con coda UNKNOWN.

Ogni consenso Paper ora è monouso, garantito dal codice entro il perimetro dichiarato più sotto.

## Gate 0 — baseline e contratti

- HEAD, master e origin/master coincidono su `0fd1d81`.
- Modifiche locali dell'utente preservate: `pair_selection/selector_files/market_universe_updated.py`, `run_tests.py` e `Claude outputs/` non tracciata. Hook `post-commit` presente.
- `UnmodeledFillOpportunity` è prodotta da `PaperExchange.process_aggressive_trade` (`paper_execution/paper_files/paper_exchange.py`). Nasce quando un trade colpisce al nostro prezzo un ordine con `queue_initialized=False`. È esposta in sola lettura da `unmodeled_fill_opportunities()`, metodo pubblico già esistente.
- Contiene `client_order_id`, il trade originale, il volume residuo e la ragione (`unknown_queue`). **Non** contiene il motivo dell'UNKNOWN all'arrivo né l'età del livello.
- `RecoveryCoordinator` non espone owner mutabili. `SessionSnapshot` è il canale di osservazioni immutabili.
- Il journal (`PAPER_FEEDBACK_OBSERVED.processed_event_metadata`) registra già ogni evento processato dal Paper, con tipo, tempo, `trade_id` e ordine.

**Contratti frozen** (non modificati):

- PaperExchange e il suo modello di coda/fill;
- Risk v1;
- RecoveryCoordinator e il lifecycle;
- DurableJournal: codec e durabilità WAL+FULL;
- riconciliazione A1;
- formato del consenso (`CONSENT_KEYS`, `CONSENT_STATEMENT`);
- piano `8dac4b08…040d`.

## Architettura implementata

### Gate A — opportunità non modellate come evidenza diagnostica

1. **`SessionSnapshot`** riceve un campo finale con default `unmodeled_fill_opportunities: tuple = ()`, popolato da `paper.unmodeled_fill_opportunities()`.
   - È l'unico tocco all'owner Recovery: additivo e in sola lettura.
   - Lo stato journalato, il codec, il comportamento e l'uguaglianza tra snapshot con lo stesso stato non cambiano.
   - Nessuna nuova autorità, nessun nuovo motore di matching, nessuna deduplicazione.
2. **`SupervisedTrial._execution_diagnostics`** viene eseguita dopo il ritorno della chiamata owner, fuori da D→route_end e D→feedback. Copia nella riga `CYCLE` esistente, senza fsync aggiuntive, un blocco `execution_diagnostics` (schema `STARK_EXECUTION_DIAGNOSTICS_V1`):
   - le nuove opportunità del ciclo: indice progressivo, ordine con lato, prezzo e quantità, trade aggressivo, volume, `queue_at_trade=UNKNOWN`, `certified_fill=false`;
   - ricezione e availability originali, più la provenance del frame (sequenza, `raw_sha256`, `prefix_sha256`, elemento). Il join è per **identità** dell'oggetto trade che il Paper ha processato in quel ciclo, mai per uguaglianza;
   - la vista di fine ciclo degli ordini attivi o appena cambiati: stato, arrivo, cancel effettivo, coda KNOWN/UNKNOWN e quantità davanti solo se KNOWN;
   - limiti: 64 opportunità e 16 ordini per ciclo; oltre, solo conteggio e volume (`truncated`).
   - Età del livello all'arrivo: `null` con `level_age_status=NOT_EXPOSED_BY_PAPER_EXCHANGE` (vedi Blocker 1). Nessun campo viene inventato.
3. **Fault della diagnostica**: la riga dice `DIAGNOSTIC_FAULT` e tutte le successive `DIAGNOSTIC_FAULT_LATCHED`. Nessun recupero e nessuna attribuzione ad altri cicli. Il trial, il journal e gli ordini non vengono toccati; l'evidenza diventa **UNQUALIFIED**.
4. **`verify_trial_evidence`**: se `TRIAL_HEADER` dichiara lo schema, ogni ciclo deve avere la diagnostica `RECORDED`. Verifica inoltre:
   - sequenza contigua senza duplicati;
   - per ogni opportunità:
     - trade presente fra gli eventi `MARKET_TRADE` del FEEDBACK **di quel ciclo** nel journal;
     - tempo nella frontier (`previous < t ≤ target`);
     - availability ≤ D;
     - trade dopo l'arrivo dell'ordine;
     - ordine piazzato in un ciclo precedente o uguale;
     - volume positivo e non superiore al trade;
     - mai un fill.

   Evidenza storica senza dichiarazione: verdetto invariato e `diagnostics=NOT_RECORDED`.

**Invarianti verificate:** un'opportunità non è un fill e non modifica inventario, Accounting, P&L, OMS, Risk, posizione FIFO, ACK/CANCEL né il journal (test di equivalenza sotto).

### Gate B — report di execution quality

`research/execution_quality_report.py` (`--trial <dir> [--replay]`) separa rigorosamente quattro categorie:

| Categoria | Fonte |
| --- | --- |
| CERTIFIED | journal: ordini creati, accettati, rifiutati e cancellati; fill; tempi PLACE_ARRIVAL/ACK/CANCEL; tempo a riposo; quote exposure (notional × secondi) |
| MODEL_DIAGNOSTIC | diagnostica verificata del trial, oppure, per trial precedenti, **replay nativo** del PaperExchange accettato solo se riproduce esattamente il journal (ogni evento processato e ogni risposta), altrimenti `NOT_FAITHFUL` senza alcuna affermazione |
| OBSERVED | frame pubblici registrati: trade al prezzo per lato, trade oltre il limite, livello al nostro prezzo (età, quantità mostrata, pre-sessione o meno), posizione rispetto al top, eventi esclusi per carenza di dati |
| ESTIMATE | FIFO ingenua (volume impattante − quantità mostrata) con le quattro ipotesi esplicite; mai un fill |

### Gate C — consensi tecnicamente monouso

`recovery/recovery_files/consent_registry.py`:

- **Identità**: SHA-256 canonico del consenso verificato (`canonical_sha256`), mai il nome o il percorso del file. Una copia è lo stesso consenso; qualsiasi campo diverso, ad esempio una nuova `not_after_wall_ms`, è un consenso distinto.
- **Transizione atomica fail-closed**: creazione esclusiva di `<digest>.receipt.json` (`O_CREAT|O_EXCL`, atomica su NTFS), poi write, flush e `fsync`. **L'esistenza del receipt è il consumo.** Un receipt vuoto, parziale o corrotto vale come consumato (`CONSUMED_RECEIPT_CORRUPT`). Un errore di scrittura dopo la creazione rifiuta e lascia il consenso consumato. Il file è creato in sola lettura.
- **Registro**: va inizializzato esplicitamente (`python -m recovery.recovery_files.consent_registry init --registry <dir>`). Se manca o è corrotto, il trial viene rifiutato (`CONSENT_REGISTRY_UNAVAILABLE`); non viene mai creato implicitamente. Deve stare fuori dal repository e fuori dalla cartella del trial.
- **Runner**: `authorize_execution` verifica il consenso e lo **spende prima** di creare la cartella, aprire la rete o toccare il Paper. Ordine: piano → attestazione → controllo della cartella di output → consenso → receipt → `mkdir` → Q0.
  - Execution-disabled: nessun consenso richiesto e registro mai aperto.
  - Nessun retry, nessun reset, nessuna cancellazione.
  - Il receipt registra il consumo dell'autorizzazione, non ciò che il trial ha fatto: non è un journal degli ordini.
- **Posizione predefinita**: `C:/Users/flavi/Documents/Python/Progetti/stark_consent_registry` (`DEFAULT_CONSENT_REGISTRY`), senza flag CLI per cambiarla.

**Registro attivato e consensi storici registrati.** Durante il lavoro è emerso che i consensi dei Trial 2, 3 e 4 erano ancora **entro la scadenza** (87–126 minuti residui). Quelli dei Trial 3 e 4 sono legati al piano corrente, quindi un registro vuoto li avrebbe riaccettati.

- Ho inizializzato il registro (`registry_id 69fff529…`) e registrato i tre digest con `register-prior`.
- `register-prior` crea un receipt `CONSUMED_BEFORE_REGISTRY` solo se il `TRIAL_HEADER` dell'evidenza del trial nomina esattamente quel digest.
- Digest registrati: `889bed61…` (Trial 2), `e2ec7d66…` (Trial 3), `213df692…` (Trial 4).
- I file di consenso e le evidenze sono stati solo letti; gli hash sono verificati prima e dopo.
- Verifica diretta: i consensi dei Trial 3 e 4 vengono rifiutati con `CONSENT_ALREADY_CONSUMED`, quello del Trial 2 con `CONSENT_PLAN_DIFFERS`.

**Garanzie e limiti**

| Scenario | Garanzia |
| --- | --- |
| Secondo uso, copia, rinomina | rifiutati (stesso digest) |
| Processi concorrenti | uno solo crea il receipt (`O_EXCL`); verificato con 6 processi |
| Crash dopo la riserva | consenso consumato (verificato con `os._exit`) |
| Receipt parziale o corrotto | consumato; mai riscritto |
| Registro mancante, non leggibile o non scrivibile | rifiuto, nessun receipt |
| Riavvio del sistema | il receipt è un file NTFS normale: persiste |
| Power loss subito dopo la creazione | **non dimostrato**: Windows non offre fsync della directory; la persistenza della voce dipende dal journal dei metadati NTFS. Il contenuto è fsincato, la voce di directory no |
| Accesso amministrativo al filesystem | può cancellare receipt o registro: fuori dal perimetro |
| Un altro percorso di registro | è un altro registro: per questo il runner usa una posizione fissa senza flag CLI; per i test resta l'argomento programmatico `consent_registry` |
| Codice al lancio | il consenso lega piano e runtime, non il commit: il commit di lancio resta registrato operativamente (`launch_head.txt`) |

### Gate D — replay e validazione

I replay usano gli owner nativi sul fixture offline: driver pinned, adapter, Recovery con Clock, QuoteEngine, Risk, OMS, PaperExchange, Accounting, journal WAL. Il bid del fixture è 99,96 e arriva a 2.937 ms.

| Caso | Risultato |
| --- | --- |
| Coda FIFO UNKNOWN, livello stale (età ~1,5 s) | 3 trade SELL al prezzo → 3 opportunità (indici 0, 1, 2), 0 fill, DRAINED/CLEAN, evidenza QUALIFIED |
| CANCEL_PENDING | i trade durante il cancel pending sono registrati con stato CANCEL_PENDING |
| Trade prima dell'arrivo o a un altro prezzo | nessuna opportunità |
| Coda FIFO KNOWN (livello rinfrescato) | coda 0,5; trade 0,3 insufficiente → coda 0,2 senza fill; trade 0,8 superiore → **fill parziale 0,6**; nessuna opportunità |
| Inventario residuo | HALT_NOT_CLEAN, quarantena |
| Trade oltre il prezzo limite | fill certificato anche con coda UNKNOWN; nessuna opportunità |
| Availability dopo la decisione | trade differito, registrato solo nel ciclo che lo ammette (10, non 9), con availability ≤ D |
| Trade fuori ordine (LATE) | fail-closed nativo (CYCLE_FAILED); nessuna diagnostica, nessun fill; evidenza coerente |
| Fault della diagnostica | `DIAGNOSTIC_FAULT` poi `LATCHED`; trading invariato (DRAINED/CLEAN); evidenza UNQUALIFIED |
| Registro consensi: crash e recovery | vedi Gate C |
| **Equivalenza** | stessa traiettoria con diagnostica attiva e disattivata: record del journal, ordini Paper, risposte, `state_json`, frontier, marker e opportunità **identici**. Mascherati solo tre digest su contenuto che include l'id di sessione casuale (`covered_prefix_sha256`, `owners_sha256`, `state_sha256`); quel contenuto è confrontato per intero |
| Evidenza falsificata | fill dichiarato, `trade_id` non processato, volume eccessivo, availability dopo D, ordine fantasma, trade prima dell'arrivo, duplicato, campo mancante → tutti UNQUALIFIED col motivo atteso; evidenza legacy → QUALIFIED con `NOT_RECORDED` |
| Report su fixture | diagnostica live = replay nativo (stessi `trade_id` e volumi), replay FAITHFUL; un replay alterato diventa `NOT_FAITHFUL` e non afferma nulla |

### Verifica storica (Trial 3 e 4, solo copie)

Ho eseguito il report con `--replay` sulle copie in `analysis/copy` (file in `d1_4b10/execution_quality_trial{3,4}.json`). Il replay nativo è **FAITHFUL per entrambi**: ogni evento processato e ogni risposta coincidono col journal. Gli originali sono invariati (hash verificati).

| | Trial 3 | Trial 4 |
| --- | --- | --- |
| CERTIFIED | 1 PLACE, 1 ACK, 1 CANCEL_CONFIRMED, 0 fill, a riposo 4.635 ms, ~92,6 USDT·s | identico, 4.626 ms, ~92,5 USDT·s |
| Coda all'arrivo (replay) | UNKNOWN | UNKNOWN |
| Opportunità non modellate | 9, 2,36730 ETH | 3, 3,99721 ETH |
| Trade oltre il limite | 0 | 0 |
| Livello al nostro prezzo (osservato) | 1.117 ms prima dell'arrivo, 72,50 ETH, ammesso in sessione ma stale | 7.475 ms prima, 3,909 ETH, **solo pre-sessione**: il Paper non ha mai ricevuto quel livello |
| Indeterminatezza | `UNKNOWN_QUEUE_LEVEL_STALE_AT_ARRIVAL` | `UNKNOWN_QUEUE_NO_LEVEL_SINCE_SESSION_START` |
| ESTIMATE (FIFO ingenua) | non raggiunge l'ordine (−70,1 ETH) | lo raggiungerebbe (+0,088 ETH, limite superiore 0,00781): **non certificato** |
| Eventi esclusi | 37 frame depth superseded, 677 book ticker | 38 superseded, 682 book ticker |

Le conclusioni forensi sono confermate: età 1.117 e 7.475 ms, quantità mostrate 72,5 e 3,909 ETH, taker SELL 2,367 e 3,997 ETH.

Due precisazioni rispetto ai report storici, lasciati invariati:

- **Trial 3:** il volume complessivo al prezzo, nei due versi, è 3,961 ETH (2,367 SELL + 1,594 BUY), non "~3,5".
- **Trial 4:** il livello non era soltanto vecchio. Era noto solo dalla storia pre-sessione, quindi per il Paper non esisteva affatto.

## Esempio di evento verificabile (fixture nativo)

```json
{"index": 0, "client_order_id": "<session>-00000001", "reason": "unknown_queue", "queue_at_trade": "UNKNOWN",
 "certified_fill": false, "available_quantity": "0.4",
 "order": {"side": "BID", "price": "99.96", "quantity": "1.0", "status": "CANCEL_PENDING", "submitted_at_ms": 1038,
           "arrival_at_ms": 2937, "queue": "UNKNOWN", "queue_ahead_quantity": null, "filled_quantity": "0.0"},
 "trade": {"trade_id": "u9", "taker_side": "SELL", "price": "99.96", "quantity": "0.4", "exchange_timestamp_ms": 3088},
 "received": {"wall_ns": 1002560000000, "monotonic_before_ns": 2590000000, "monotonic_after_ns": 2590000000},
 "available": {"wall_ns": 1002560000000, "monotonic_before_ns": 2590000000, "monotonic_after_ns": 2590000000},
 "provenance": {"source_id": "offline", "transport_generation": 1, "receipt_sequence": 24, "item": "deals[1]",
                "time_semantics": "TRADE_TIME", "raw_sha256": "fac7511a3f83…", "prefix_sha256": "c33b6bd5a494…"},
 "provenance_status": "ADMITTED_THIS_CYCLE",
 "level_age_at_arrival_ms": null, "level_age_status": "NOT_EXPOSED_BY_PAPER_EXCHANGE"}
```

## File

| File | Modifica |
| --- | --- |
| `recovery/recovery_files/fresh_session.py` | campo finale additivo di `SessionSnapshot` (sola lettura) |
| `recovery/recovery_files/supervised_trial.py` | diagnostica di esecuzione per ciclo, latch dei fault, dichiarazione nell'header |
| `recovery/recovery_files/trial_evidence.py` | verifica di completezza, contiguità e binding causale al journal; compatibilità legacy |
| `recovery/recovery_files/consent_registry.py` | nuovo: registro monouso, `register-prior`, CLI `init`/`status` |
| `research/run_mexc_supervised_paper.py` | `authorize_execution`, consenso speso prima di cartella e rete, registro predefinito |
| `research/execution_quality_report.py` | nuovo: report CERTIFIED/MODEL/OBSERVED/ESTIMATE e replay nativo validato |
| `recovery/recovery_tests/test_execution_observability.py` | nuovo: 13 test (Gate A, B, D) |
| `recovery/recovery_tests/test_consent_registry.py` | nuovo: 14 test (Gate C) |
| `recovery/recovery_benchmarks/benchmark_execution_diagnostics.py` | nuovo: costo della diagnostica |

Nessuna modifica a PaperExchange, Risk, OMS, Accounting, QuoteEngine, journal, piano o consensi.

## Test e mutation test

- 27 nuovi test mirati, tutti verdi; 36 test esistenti del trial, del timing e della frontier verdi.
- **Mutation test: 20 su 20 rilevate.** Le mutazioni coprono:
  - cursore delle opportunità non avanzato;
  - fault non latchato;
  - fault riportato come RECORDED;
  - join della provenance sull'identità sbagliata;
  - snapshot che nasconde le opportunità;
  - verificatore senza binding al journal, senza controllo di availability, che ignora la diagnostica mancante, che la pretende dall'evidenza legacy, senza contiguità;
  - receipt non esclusivo;
  - receipt corrotto trattato come libero;
  - errore di scrittura che rimuove il receipt;
  - registro creato implicitamente;
  - consenso speso dopo la cartella;
  - percorso execution-disabled che apre il registro;
  - registrazione pregressa senza prova;
  - replay sempre fedele;
  - replay che ignora le differenze di eventi;
  - stime contate come fill.

  Ogni sorgente è stato ripristinato e verificato via hash (`d1_4b10/mutations.log`).
- **Suite completa** sul runtime dedicato: **3.417 test** (3.390 + 27). Gli unici fallimenti sono gli **8 storici di Research**, identici per identità e traceback (`d1_4b10/full_suite.log`).

## Prestazioni e persistenza

Benchmark: 10 run, 180 cicli (`d1_4b10/benchmark_execution_diagnostics.json`).

| Misura | p50 | p99 | max |
| --- | --- | --- | --- |
| Raccolta della diagnostica per ciclo | 0,27 ms | 0,45 ms | 0,50 ms |
| Riga CYCLE con / senza diagnostica | 2.445 / 1.942 B | 3.725 / 2.265 B | |
| Append+fsync con / senza | 0,955 / 0,946 ms | 1,06 / 1,04 ms | 11,8* / 1,18 ms |

\* un solo campione isolato del disco.

- La diagnostica viaggia nella riga e nella fsync già esistenti: **nessuna fsync aggiuntiva per ciclo**.
- Avviene dopo il ritorno della chiamata owner, quindi fuori da D→route_end e D→feedback e senza effetto sul timing envelope.
- Con 32 cicli la crescita dell'evidenza è di ~20 KB, contro un limite di 64 MB.
- Durabilità esistente invariata.

**Shadow pubblica execution-disabled** con il nuovo codice e lo stesso piano (`d1_4b10/shadow_disabled/`):

- readiness immediata, conversione 158 ms, preflight superato (età 899 ms, ritardo posseduto 196 ms);
- 50 osservazioni, halt CLEAN, closure CONSISTENT (Q0 residua 95,7 s);
- evidenza QUALIFIED con schema dichiarato;
- registro consensi non toccato (hash invariati);
- un LOOP_GUARD sulla conversione sincrona, come in tutte le Shadow precedenti.

## Impatto sui trial futuri

- Ogni trial execution-enabled spende il consenso prima di qualsiasi acquisizione.
  - Per un nuovo tentativo serve un nuovo consenso, distinto almeno in un campo (es. `not_after_wall_ms`).
  - Un tentativo fallito, anche al preflight, consuma il consenso.
- Ogni ciclo registra le opportunità non modellate e la conoscenza della coda. Il report di execution quality si esegue sulla cartella del trial; `--replay` vale anche per trial precedenti.
- **Conseguenza misurata:** con la politica attuale (un livello al best bid), il Paper conosce la coda solo se il livello al nostro prezzo è cambiato meno di 1.000 ms prima dell'arrivo e dopo l'avvio della sessione. Su livelli profondi e stabili questo è raro; nel Trial 4 il livello non era mai stato visto in sessione. Allungare i trial produrrebbe soprattutto più opportunità UNKNOWN, non più fill certificati.

## Blocker e proposte (da autorizzare separatamente)

1. **Età del livello e motivo dell'UNKNOWN all'arrivo non esposti dal PaperExchange.** La diagnostica live li marca `NOT_EXPOSED_BY_PAPER_EXCHANGE`; oggi si ricavano solo offline (frame più replay nativo).
   - **Interfaccia additiva minima proposta:** al `PLACE_ARRIVAL`, il PaperExchange registra in una lista in sola lettura un `QueueKnowledgeAtArrival(client_order_id, knowledge, level_exchange_timestamp_ms, level_received_at_ms, displayed_quantity, top_received_at_ms)`, esposto da `queue_knowledge_at_arrival()`.
   - Non cambia il comportamento, ma tocca una classe frozen: **non introdotta senza autorizzazione**.
2. **Scelta successiva, basata sui dati:**
   - **(a)** allungare le run, con nuove campagne di timing, nuovo piano e nuovo consenso: utile per la robustezza tecnica, poco per l'economia;
   - **(b)** confrontare politiche di quotazione: decisione di strategia, con task esplicito.

   Il report di execution quality è lo strumento per misurare entrambe.
3. **Margine della barriera nullo** (candidato 1.920 = limite, invariato dai trial precedenti).
