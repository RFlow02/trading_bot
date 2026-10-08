# Recovery v1 — R1-C.1 e R1-D

Data: **8 ottobre 2026**. Repository `RFlow02/trading_bot`, branch `master`.
Baseline: **`bf0230aa2b71ef9ffb14af3ab3f133fa8188c7f9`**.
Perimetro: **Paper offline, seriale, single-writer**.

La richiesta allegata è l'istruzione corrente; [AGENTS.md](../AGENTS.md), [acceptance OMS/Paper](OMS_PAPER_V1_ACCEPTANCE.md), [acceptance Risk](RISK_V1_ACCEPTANCE.md), [R0-B](RECOVERY_V1_R0_B_CONTRACT_AUDIT.md), [R1-A](RECOVERY_V1_R1_A_IMPLEMENTATION.md), [R1-A.1/R1-B](RECOVERY_V1_R1_A1_R1_B_IMPLEMENTATION.md) e [R1-C](RECOVERY_V1_R1_C_IMPLEMENTATION.md) sono riferimenti tecnici/storici. L'utente ha autorizzato due commit separati, uno dopo i test pertinenti di ciascuna fase, mantenendo l'hook di pubblicazione attivo.

## Checkpoint fase 1: R1-C.1

**Append non esegue più scansioni dei record. Schema, durabilità, identità e transazioni restano quelli R1-C.** R1-D non è incluso in questo checkpoint: nessun boundary frozen è stato modificato.

File modificati: [durable_journal.py](../recovery/recovery_files/durable_journal.py), [test_durable_journal.py](../recovery/recovery_tests/test_durable_journal.py). File aggiunto: questo report.

### Granularità dei controlli

- Apertura e `read_records()` conservano [validazione completa:161](../recovery/recovery_files/durable_journal.py#L161): schema esatto, versione, integrity_check SQLite, sequenza e canonizzazione di ogni payload.
- [append():190](../recovery/recovery_files/durable_journal.py#L190) valida il nuovo input, acquisisce `BEGIN IMMEDIATE`, controlla soltanto [versione e schema applicativo:150](../recovery/recovery_files/durable_journal.py#L150), esegue INSERT e COMMIT. Non chiama `_read_checked()`, non legge i payload preesistenti e non ricerca duplicati in Python.
- SQLite `UNIQUE(record_id)` rifiuta duplicati identici o incompatibili. Solo `SQLITE_CONSTRAINT_UNIQUE` accompagnato dalla presenza dell'ID, verificata con lookup indicizzato, diventa `JournalConflictError`. CHECK/NOT NULL e altre violazioni rimangono `JournalIntegrityError`, con rollback e chiusura.
- Schema modificato dopo l'apertura è ancora rifiutato prima dell'INSERT. Una modifica esterna a un vecchio payload, mantenendo lo schema, viene rilevata in lettura o riapertura: append non certifica di nuovo tutti i record precedenti. Il test preesistente di corruzione durante l'istanza è aggiornato esplicitamente a questa granularità, conservando la prova di rifiuto su read/reopen.
- Rollback, successo soltanto dopo COMMIT, `DELETE`/`EXTRA`, assenza di retry e ambiguità di un errore COMMIT restano invariati. Nessuna modifica dello schema, delle API pubbliche o del Gate.

Il costo dell'append include serializzazione del nuovo payload, metadata dello schema, indice SQLite e I/O durevole; non si dichiara tempo totale O(1). È eliminato il lavoro O(n) sui record preesistenti. Il lookup di conflitto viene eseguito soltanto dopo una vera violazione UNIQUE.

### Benchmark informativo

Python **3.14.7**, SQLite **3.50.4**, stesso host e impostazioni DELETE/EXTRA. Database temporanei separati: 30 append per campione, tre campioni per dimensione; tabella con mediana dei millisecondi per append. Seed SQL valido in una transazione separata, apertura/validazione iniziale e seed esclusi dal tempo misurato. Benchmark prima della modifica e dopo, senza suite concorrenti; script e database non fanno parte del repository.

| Record iniziali | R1-C prima, ms | R1-C.1 dopo, ms |
| --- | --- | --- |
| 0 | 6.373 | 5.929 |
| 100 | 6.808 | 6.010 |
| 1000 | 11.689 | 6.234 |
| 5000 | 33.306 | 6.179 |

Questi tempi descrivono la misura locale, non soglie di acceptance. Il test di scaling usa journal reali di 0/10/100/1000 record, verifica cinque statement per append, nessuna lettura della tabella dei record o integrity_check durante l'append, e sequenza/contenuto corretti in lettura. Le strutture interne B-tree e il costo di sincronizzazione non vengono stimati con una soglia temporale.

### Test fase 1

| Validazione | Esito reale |
| --- | --- |
| `python -B -m unittest discover -s recovery/recovery_tests -t . -v` | **42 metodi, OK**, 9.331 s; 24 journal e 18 Gate/Coordinator/autorizzazione. |
| `python -B -m pytest -p no:cacheprovider oms/oms_tests paper_execution/paper_tests accounting/accounting_tests integration/integration_tests risk/risk_tests -q` | **1139 passed, 624 subtests passed**, 1.80 s. |
| `python -B run_tests.py` | **2778 test**, 151.730 s; **42 Recovery OK, eseguiti una volta**. Soltanto **2 failure + 6 error Research già noti**, stessi otto ID della baseline R1-C. |

I nuovi [test dei constraint:282](../recovery/recovery_tests/test_durable_journal.py#L282) verificano CHECK e NOT NULL SQLite reali, incluso NOT NULL con ID già esistente: non vengono classificati come duplicati; rollback conserva il record confermato e la sequenza alla riapertura. L'iniezione limitata avviene nel valore passato all'INSERT dopo validazione, senza sostituire connessione o transazione. [Scaling:317](../recovery/recovery_tests/test_durable_journal.py#L317) e [granularità read/append:263](../recovery/recovery_tests/test_durable_journal.py#L263) verificano il nuovo costo e il confine di validazione. Restano eseguiti i test reali di morte del processo prima COMMIT e uscita immediata dopo COMMIT.

Diff checkpoint: **3 file**, **144 righe aggiunte / 12 rimosse**. Produzione: **+20 / −8**, modulo di 271 righe; test: **+66 / −4**; report: 58 righe. Schema SQL identico alla baseline. Verifica della copia testata: tutti i 384 tracked fuori dai due file Recovery modificati invariati. Nessuna modifica frozen al checkpoint.

## Stato fase 2: R1-D

**Non ancora iniziata nel checkpoint R1-C.1.** Il write-ahead hook e la relativa integrazione vengono sviluppati soltanto dopo il superamento dei test pertinenti e il primo commit. Non è introdotta alcuna autorizzazione RUNNING.

## Protezione e limiti del checkpoint

Baseline: **386 tracked**, **135 runtime**, **490 percorsi distinti** protetti mediante hash. Codice e test eseguiti nella copia isolata dei tracked correnti, incluse le modifiche utente. Database dei nuovi test e del benchmark esclusivamente temporanei. Il runner, i pin/test Research, la modifica selector, tutti i frozen, output/runtime, configurazioni e hook rimangono invariati.

Gli otto problemi Research noti riguardano il pin OS `Windows-11-10.0.26200-SP0` rispetto all'host `Windows-11-10.0.26300-SP0`; non vengono occultati. Un errore di I/O/COMMIT può avere esito ambiguo e richiede ispezione alla riapertura; nessuna exactly-once execution, state restoration, reconciliation, ownership fra processi o safe restart è implementata. Il journal non apre il Gate.
