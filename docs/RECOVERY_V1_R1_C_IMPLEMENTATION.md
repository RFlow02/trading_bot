# Recovery v1 — R1-C: Durable Journal Foundation

Data: **8 ottobre 2026**. Repository `RFlow02/trading_bot`, branch `master`.
Baseline: **`006c8073f83dd32a604076e02e5738c867ae10fa`**.
Perimetro: **Paper offline, seriale, single-writer**.

**R1-C introduce un journal SQLite indipendente dal percorso esecutivo. Un intento registrato prova soltanto la sua persistenza. Outbox collegato, restore, reconciliation e autorizzazione RUNNING restano assenti.**

La richiesta corrente è il testo R1-C allegato dall'utente. [AGENTS.md](../AGENTS.md), [audit R0-B](RECOVERY_V1_R0_B_CONTRACT_AUDIT.md), [acceptance OMS/Paper](OMS_PAPER_V1_ACCEPTANCE.md), [acceptance Risk](RISK_V1_ACCEPTANCE.md) e [R1-A.1/R1-B](RECOVERY_V1_R1_A1_R1_B_IMPLEMENTATION.md) sono riferimenti tecnici e storici. L'utente ha autorizzato il commit con «ricorda sempre il commit»; pubblicazione tramite hook preesistente, senza disabilitarlo.

## File e responsabilità

| File aggiunto | Responsabilità |
| --- | --- |
| [durable_journal.py](../recovery/recovery_files/durable_journal.py) | Formato v1, validazione, transazioni SQLite e lifecycle della connessione. |
| [test_durable_journal.py](../recovery/recovery_tests/test_durable_journal.py) | 21 nuovi metodi unittest, subtest, errori SQLite reali e terminazione di processi. |
| Questo report | Contratto, evidenze, limiti e stato dell'incremento. |

Nessun import di OMS, Paper, Accounting, Risk, Integration o Gate nel modulo di produzione. Nessuna modifica ai package initializer, al runner, a dipendenze o configurazioni. Gate e Coordinator R1-B conservano gli stessi contratti e RUNNING resta irraggiungibile.

## API pubbliche

| API | Contratto |
| --- | --- |
| [DurableJournal(path):103](../recovery/recovery_files/durable_journal.py#L103) | Percorso file esplicito, assoluto o relativo. Inizializza solo un file assente; apre un file esistente senza ricrearlo se scompare (`mode=rw`). La directory deve esistere. Rifiuta memoria, percorso vuoto, database estranei/vuoti preesistenti, schema incompatibile e dati invalidi. Nessuna migrazione automatica. |
| [append(...):186](../recovery/recovery_files/durable_journal.py#L186) | Keyword obbligatorie: `session_id`, `record_id`, `event_type`, `correlation_id`, `payload`. Valida l'input prima della transazione, verifica il journal sotto `BEGIN IMMEDIATE`, inserisce una sola riga, esegue `COMMIT`, poi restituisce un `JournalRecord`. |
| [read_records():232](../recovery/recovery_files/durable_journal.py#L232) | Restituisce una tuple di record immutabili ordinata per `sequence`, dopo controllo di schema, integrità e contenuto. Nessuna operazione di replay esecutivo. |
| [close():244](../recovery/recovery_files/durable_journal.py#L244) | Rilascia la connessione, è idempotente. Operazioni su un'istanza chiusa vengono rifiutate. Supportati `with`/context manager; riapertura mediante nuova istanza. |
| [JournalRecord:52](../recovery/recovery_files/durable_journal.py#L52) | Dataclass frozen con i sette campi persistiti, incluso il payload JSON immutabile come stringa. |

Gli identificativi e il tipo sono stringhe Unicode non vuote/non blank, senza NUL. Non vengono generati ID, timestamp o sessioni implicitamente. `record_id` è unico nell'intero database, anche fra sessioni diverse. Ogni duplicato è rifiutato, incluso il contenuto identico: non esiste retry idempotente implicito né overwrite. Sessione, tipo e correlation ID sono metadati del caller; non attestano ownership, invio o acknowledgment.

Il payload è un oggetto JSON composto da dict con chiavi stringa, list, stringhe Unicode valide, int, float finiti, bool e null. Tuple, Decimal, DTO, chiavi numeriche, cicli e NaN/Infinity sono rifiutati. Le quantità economiche esatte possono essere passate come stringhe; il journal non effettua conversioni dei contratti frozen. Serializzazione con `sort_keys=True`, separatori compatti, `ensure_ascii=True`, `allow_nan=False`; nessuna conversione generica di oggetti. La canonizzazione è quella Python dichiarata dal formato v1, senza promessa di equivalenza numerica fra linguaggi.

## Schema SQLite v1

[DDL:14](../recovery/recovery_files/durable_journal.py#L14); `PRAGMA user_version=1`.

| Campo | Tipo e vincolo | Significato |
| --- | --- | --- |
| `sequence` | INTEGER PRIMARY KEY AUTOINCREMENT, > 0 | Ordine globale persistente dei record confermati, assegnato da SQLite. |
| `session_id` | TEXT NOT NULL, non blank | Identità della sessione dichiarata dal caller. |
| `record_id` | TEXT NOT NULL UNIQUE, non blank | Identità stabile del record nel database. |
| `event_type` | TEXT NOT NULL, non blank | Tipo opaco di evento/intento, senza policy di esecuzione. |
| `correlation_id` | TEXT NOT NULL, non blank | Legame dichiarato dal caller alla decisione/operazione. |
| `payload_json` | TEXT NOT NULL | JSON canonico validato anche in lettura. |
| `schema_version` | INTEGER NOT NULL, = 1 | Versione del record, coerente col formato del database. |

Una sola tabella applicativa `journal_records`, un indice UNIQUE generato da SQLite e la tabella interna `sqlite_sequence` di AUTOINCREMENT. Creazione della tabella e della versione nella stessa transazione. Nessun UPDATE, DELETE, stato sent/acked, snapshot, routing o tabella outbox nell'API.

[Validazione:150](../recovery/recovery_files/durable_journal.py#L150) verifica versione, DDL applicativo esatto, assenza di oggetti applicativi aggiuntivi, `PRAGMA integrity_check`, sequenza positiva crescente e struttura/canonizzazione dei record. Uno schema equivalente scritto diversamente è intenzionalmente non riconosciuto; modifiche future richiederanno una decisione esplicita sul formato. La sequenza riguarda record confermati: non è un numero di tentativo e non si promette assenza universale di gap.

## Transazioni, durabilità e failure semantics

La connessione usa `isolation_level=None` e SQL esplicito `BEGIN IMMEDIATE`/`COMMIT`/`ROLLBACK`, evitando transazioni Python implicite. Questo comportamento è descritto nella [documentazione sqlite3](https://docs.python.org/3/library/sqlite3.html#transaction-control-via-the-isolation-level-attribute).

All'apertura vengono impostati e riletti `journal_mode=DELETE` e `synchronous=EXTRA` (3). EXTRA aggiunge a FULL la sincronizzazione della directory dopo la rimozione del rollback journal in modalità DELETE. Le transazioni forniscono atomicità nel file SQLite sotto le assunzioni del motore e del filesystem. [SQLite synchronous](https://www.sqlite.org/pragma.html#synchronous), [atomic commit e assunzioni hardware](https://www.sqlite.org/atomiccommit.html#hardware_assumptions).

Le prove qui eseguite riguardano riapertura e morte del processo. Non sono test di power loss, guasti del disco, cache/driver che ignorano le sincronizzazioni, filesystem di rete o corruzione hardware. Non certificano il trading system come crash-safe, restart-safe o production-ready.

| Errore | Comportamento |
| --- | --- |
| `JournalValidationError` | Input rifiutato prima di BEGIN; journal utilizzabile, nessun record o consumo di sequenza. |
| `JournalConflictError` | ID già presente; ROLLBACK, dati confermati invariati, istanza utilizzabile. |
| `JournalCompatibilityError` | Versione o DDL non riconosciuti; istanza chiusa, nessuna migrazione o inizializzazione del file preesistente. |
| `JournalIntegrityError` | Dati/constraint/canonizzazione invalidi; transazione annullata quando presente, istanza chiusa. |
| `JournalStorageError` | Apertura, I/O, SQL, commit o rollback falliti, oppure istanza chiusa; nessun falso risultato positivo e nessun retry automatico. |

Un COMMIT che produce errore può avere esito durevole ambiguo. Dopo il rollback tentato e la chiusura bisogna ispezionare il journal riaperto usando l'ID stabile; l'errore da solo non prova assenza del record. Anche la morte del processo dopo COMMIT e prima della ricezione del risultato lascia un record confermato senza acknowledgment al caller. R1-C conserva il fatto nel database, senza risolvere automaticamente questa ambiguità o instradare l'intento.

Fail-closed del journal significa eccezione e, per errori di storage/integrità/compatibilità, chiusura dell'istanza. Non significa mutazione del Gate: il journal non lo possiede. Un'inizializzazione interrotta che lasci un file vuoto/incompatibile viene rifiutata alla successiva apertura; nessuna ricostruzione silenziosa.

## Invarianti ed evidenza dei test

| Invariante | Evidenza deterministica |
| --- | --- |
| J-01: successo dopo COMMIT | [test_success_is_returned_only_after_commit_is_visible:160](../recovery/recovery_tests/test_durable_journal.py#L160): reader SQLite indipendente vede zero righe prima del COMMIT, poi il record dopo il ritorno. |
| J-02: nessun record confermato da transazione incompleta | [failed_commit:176](../recovery/recovery_tests/test_durable_journal.py#L176): authorizer SQLite reale nega COMMIT dopo INSERT; osservati ROLLBACK, record precedente preservato, sequenza non consumata. [process_killed:338](../recovery/recovery_tests/test_durable_journal.py#L338): morte reale prima del COMMIT. |
| J-03: identità/contenuto/ordine preservati | [order:97](../recovery/recovery_tests/test_durable_journal.py#L97), [reopen:113](../recovery/recovery_tests/test_durable_journal.py#L113), [separate_process:314](../recovery/recovery_tests/test_durable_journal.py#L314). Nuova sessione nello stesso database continua la sequenza. |
| J-04: identità non associata a contenuti diversi | [duplicate_identities:122](../recovery/recovery_tests/test_durable_journal.py#L122): payload, sessione, tipo, correlation ID differenti e duplicato identico rifiutati dopo riapertura. |
| J-05: nessun overwrite tramite API | Stesso test, record originale immutato; API esclusivamente append/read/close, INSERT ordinario e UNIQUE. |
| J-06: errori espliciti e fail-closed | [storage:196](../recovery/recovery_tests/test_durable_journal.py#L196), [versioni:205](../recovery/recovery_tests/test_durable_journal.py#L205), [schema:218](../recovery/recovery_tests/test_durable_journal.py#L218), [dati:243](../recovery/recovery_tests/test_durable_journal.py#L243), [corruzione successiva:261](../recovery/recovery_tests/test_durable_journal.py#L261), [file/percorso:275](../recovery/recovery_tests/test_durable_journal.py#L275). Hash del file invariato nei rifiuti di schema/dati preesistenti. |
| J-07: Gate indipendente | [tearDown:68](../recovery/recovery_tests/test_durable_journal.py#L68) verifica Gate e Coordinator reali chiusi in tutti i test; [real_execution_owners:386](../recovery/recovery_tests/test_durable_journal.py#L386) verifica tutte le fasi chiuse, inclusa HALTED, e snapshot reali di OMS, audit, ID generator, Paper, queue/clock, Accounting, fill dedup e Risk. |
| J-08: isolamento dei dati | [setUp:60](../recovery/recovery_tests/test_durable_journal.py#L60): TemporaryDirectory esclusiva per ogni metodo, connessioni chiuse, processi figli ricevono solo quel percorso. Suite complete eseguite nella copia isolata. Originali Research/runtime protetti tramite hash. |

Il test di interruzione usa la trace callback privata SQLite prima dell'esecuzione di COMMIT: il figlio osserva due righe nella transazione (una confermata e una nuova), segnala `INSERTED_NOT_COMMITTED` e si blocca su stdin. Il padre attende il segnale, verifica processo vivo e rollback journal presente, poi esegue `process.kill()` e attende la terminazione. Nessun close/rollback Python del figlio. Alla riapertura rimane soltanto il record confermato; il successivo append ha sequenza 2. Cache di otto pagine e payload da 200000 caratteri sollecitano il cache spill. Handshake e timeout limitano l'attesa; nessun ritardo arbitrario governa il punto di interruzione.

Il test separato post-commit esegue `os._exit(0)` dopo append senza chiudere la connessione; un nuovo processo legge il primo record e ne aggiunge un secondo. Queste due prove osservano confini distinti, prima e dopo il commit, senza dichiarare copertura di tutti i guasti possibili.

## Validation e raccolta

Python **3.14.7**, SQLite **3.50.4**. Ordine richiesto rispettato nella copia dei file tracked correnti, incluse le due modifiche utente. Nessuna esecuzione live/network; bytecode e cache pytest disattivati.

| Fase | Comando | Risultato reale |
| --- | --- | --- |
| Recovery | `python -B -m unittest discover -s recovery/recovery_tests -t . -v` | **39 metodi, OK**, 2.018 s: 18 preesistenti + 21 R1-C. |
| Frozen pertinenti | `python -B -m pytest -p no:cacheprovider oms/oms_tests paper_execution/paper_tests accounting/accounting_tests integration/integration_tests risk/risk_tests -q` | **1139 passed, 624 subtests passed**, 1.86 s. |
| Runner completo | `python -B run_tests.py` | **2775 test, FAILED: 2 failure e 6 error**, 142.204 s. **Tutti i 39 metodi Recovery OK**. |
| Diagnosi sulla baseline senza R1-C | `python -B -m pytest -p no:cacheprovider research/research_tests/test_mexc_book_coverage_runner.py research/research_tests/test_mexc_reconnect_lifecycle.py -q` | **8 failed, 44 passed**, 2.48 s; riprodotti gli stessi otto problemi nella copia R1-B priva del journal. |

**Impedimento ambientale alla validation completa:** i config Research coverage/reconnect fissano `Windows-11-10.0.26200-SP0`, mentre il sistema corrente restituisce `Windows-11-10.0.26300-SP0`; Python resta 3.14.7. [validate_config coverage:53](../research/run_mexc_book_coverage_ab.py#L53) e [reconnect:40](../research/run_mexc_reconnect_integrity.py#L40) rifiutano correttamente questo cambio di ambiente. Sei test generano l'errore e due si aspettano un diverso errore successivo al controllo ambiente. Test, runner e due config coinvolti sono identici byte per byte nella copia della baseline usata per la riproduzione. Non è stata simulata la vecchia piattaforma, aggiornata una pin, escluso un test o modificato codice Research. Per un runner interamente verde occorre l'ambiente fissato o una revisione autorizzata dei pin Research, fuori scope R1-C. Restano ResourceWarning di file temporanei Research preesistenti non chiusi.

[test_standard_runner_discovers_all_recovery_tests_once](../recovery/recovery_tests/test_recovery_coordinator.py#L179), preesistente e invariato, confronta i Counter di tutti gli ID Recovery nella discovery dedicata e nel runner standard, imponendo una sola raccolta per ID. Il log del runner completo viene inoltre verificato per una sola esecuzione di ognuno dei 21 nuovi metodi. I conteggi unittest sono metodi, non conteggi dei subtest.

## Diff, complessità e protezione

Un modulo di produzione di **259 righe**, un modulo di test di **413 righe**, questo report. Produzione: una classe journal, una dataclass immutabile, una famiglia di sei eccezioni, tre helper privati di validazione; otto metodi del journal inclusi lifecycle e due helper privati. Nessuna dipendenza esterna, interfaccia provider, ORM, event bus, repository layer, callback pubblica di fault injection o infrastruttura esecutiva.

Il controllo completo del formato e dei record è intenzionalmente O(n) a ogni apertura/read/append, oltre al costo di integrity_check. Nessuna ottimizzazione, streaming, compattazione, batching o gestione della retention introdotta. Il formato esatto e l'API piccola costituiscono il limite deliberato di questa foundation.

Baseline protetta: **383 tracked**, **135 runtime**, **487 percorsi distinti**. Impronte SHA-256, insieme dei runtime, hook e configurazione hook confrontati prima della consegna. Le modifiche utente in `run_tests.py` e `pair_selection/selector_files/market_universe_updated.py` restano byte per byte e fuori dal commit. Il commit aggiunge soltanto i tre file R1-C. Nessun database, log di test o scratch viene trasferito nel repository.

Diff finale: **3 file aggiunti, 795 righe aggiunte / 0 rimosse** (259 produzione, 413 test, 123 report). Verifica passante di tutti i **487 percorsi originali**, dei **383 tracked nella copia testata**, del set/hash dei **135 runtime** e dell'hook. Frozen e contratti preesistenti invariati; i tre nuovi file trasferiti sono identici alla versione verificata. Il runner completo conferma una sola esecuzione di ciascuno dei **21 metodi R1-C** e nessuna duplicazione dei 39 Recovery.

## Limiti e dipendenze successive

- Append-only è il contratto dell'API sotto ownership seriale del caller. Non è protezione contro writer esterni che modifichino direttamente il database; validazione strutturale non è attestazione crittografica né prova di provenienza. SQLite serializza le transazioni ma non certifica ownership della sessione fra processi indipendenti.
- Nessun intent-to-routing collegato, atomicità con OrderStore/AuditTrail/Accounting/dedup/Risk, gestione sent/acked, retry operativo o procedura CANCEL sicura. I nomi PLACE_INTENT/CANCEL_INTENT nei payload non causano effetti.
- Nessuna state restoration di counter/clock, Paper/EventQueue, OMS, fill dedup, Accounting, RiskLatch o baseline. I limiti frozen di R0-B restano applicabili.
- Per il futuro outbox serve dimostrare commit dell'intento prima del routing, identità stabili e trattamento degli esiti ambigui; per Recovery A servono restore completo, fonte autorevole di reconciliation, ownership/binding sul runtime corrente e provenienza Risk. R1-B continua a bloccare RUNNING in assenza di queste capacità.
- La foundation e i test Recovery/frozen pertinenti sono verificati. La validation globale resta bloccata dagli otto problemi di pin OS Research riprodotti sulla baseline: non si dichiara una suite completa verde. I blocker per l'apertura operativa rimangono quelli appena elencati; non sono risolti dalla presenza del journal.

**Durable Journal implementato ≠ Outbox collegato ≠ Recovery completo.**
