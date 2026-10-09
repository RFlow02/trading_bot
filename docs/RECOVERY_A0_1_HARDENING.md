# Recovery A.0.1 — SQLite Crash Hardening + Immutable Historical Candidate

Baseline `59507753348c3fdc6f76fc6c9c825ffb05517808`, `master`, 2026-10-09.
Recovery only; Paper offline, seriale, single-writer. Un incremento, due
checkpoint indipendenti prima dell'acceptance congiunta. La specifica A.0.1
autorizza la modifica intenzionale di RecoveryInspection.candidate; non
autorizza modifiche frozen, R1-D/E, record persistenti o apertura del Gate.

## Risultato

1. `preflight_sqlite_recovery()` permette il rollback nativo di SQLite su un
   database esistente, poi verifica schema, integrità e leggibilità dei record.
   Non esegue append né riparazioni applicative. Crash reali v1/v2 lasciano
   journal hot; dopo il preflight i 17 record confermati restano identici e
   tutti i record non confermati sono assenti. Inspection read-only riesce.
2. L'inspector esporta HistoricalCandidate: cinque valori primitivi frozen,
   senza owner mutabili. Lo stato canonico completo, il registro dei fill e
   RiskConfig sono JSON immutabile con digest. Le viste di consultazione sono
   copie indipendenti; la tail resta esclusa e integralmente disponibile.

Resta la separazione durable evidence / historical data / operational owners.
Nessun token di ownership, adozione, autorizzazione o protocollo operativo.
RUNNING rimane irraggiungibile. Non si dichiara safe restart, exactly-once,
crash-safety del bot, reconciliation Paper o prevenzione globale dei bypass.

## Parte 1: riproduzione del problema SQLite

`recovery/recovery_tests/test_sqlite_recovery.py:64` verifica entrambi i formati:

- Journal DELETE reale con genesis e quattro cicli/checkpoint, 17 righe.
- Writer in un processo Python distinto: transazione IMMEDIATE, UPDATE della
  genesis e 40 INSERT non confermati. Cache ridotta per provocare spill reali.
- `os._exit(73)` interrompe il processo senza COMMIT, ROLLBACK, close o normale
  cleanup dell'interprete. Il parent attende la terminazione, quindi non resta
  il RESERVED lock di quel writer.
- File rollback di **37.376 byte**, header `d9d505f920a163d7`, page-record count
  positivo; il database contiene pagine diverse dalla versione confermata.
  Nessun ATTACH/super-journal e nessuna modifica manuale del sidecar.
- Prima del recupero l'inspection mode=ro fallisce con causa SQLite
  **SQLITE_READONLY_ROLLBACK**. Database e sidecar restano identici dopo questo
  fallimento. È evidenza di un journal hot, non la sola esistenza di un file.
- Preflight in un ulteriore processo; SQLite risolve il journal. Connessione
  indipendente mode=ro: tutte le righe confermate sono identiche, zero righe
  pending; candidato storico identico allo stato atteso, tail vuota.

Il controllo negativo usa un sidecar prodotto da SQLite in modalità PERSIST,
con header azzerato dopo COMMIT: la lettura mode=ro riesce già prima del
preflight. Tenerne aperta la connessione idle permette di osservarlo prima
del cleanup SQLite alla chiusura. Il test distingue esplicitamente i due casi.

SQLite riconosce e recupera i journal hot mediante il proprio protocollo di
locking/rollback; la presenza di un file da sola non basta. Non viene duplicato
quel protocollo nel bot. [SQLite: rollback journal e recovery](https://www.sqlite.org/lockingv3.html#the_rollback_journal).

## API e protocollo del preflight

`recovery/recovery_files/sqlite_recovery.py:12`:

```python
preflight_sqlite_recovery(journal_path) -> None
```

Protocollo effettivo:

1. Risolve il percorso e apre URI SQLite **mode=rw**, isolation_level=None,
   timeout 1 secondo. Nessun mode=rwc: il database assente non viene creato.
2. Esegue **BEGIN EXCLUSIVE**. L'accesso al database permette il recupero
   nativo dell'eventuale transazione interrotta; il lock temporaneo esclude
   writer SQLite durante la verifica.
3. Riusa `DurableJournal._read_checked`: schema v1 esatto, integrity_check,
   lettura ordinata dei record e validazione dei payload canonici.
4. Esegue ROLLBACK senza DML applicativo e chiude la connessione. Su errore
   la connessione viene comunque chiusa, rilasciando la transazione/il lock.

Non chiama il costruttore DurableJournal, append, PRAGMA di modifica schema o
journal mode, file unlink, ricostruzione record o API Paper. Non restituisce
un flag di ownership. La lettura verificata riguarda il database nella finestra
del lock; non sostituisce genesis/configurazione/digest verificati dall'inspector.
BEGIN EXCLUSIVE ha la semantica temporanea del motore; non è una gestione di
processi del bot. [SQLite: transazioni EXCLUSIVE](https://www.sqlite.org/lang_transaction.html#deferred_immediate_and_exclusive_transactions).

| Fallimento | Contratto |
| --- | --- |
| File assente/storage/percorso non accessibile | JournalStorageError; nessuna inizializzazione. |
| Writer attivo/lock non ottenibile | JournalStorageError con causa sqlite3.OperationalError e codice SQLITE_BUSY; nessun retry automatico. |
| SQLite CORRUPT/NOTADB | JournalIntegrityError con causa e codice SQLite originali. |
| Schema sconosciuto | JournalCompatibilityError originale del checker. |
| Record non leggibile/canonico | JournalIntegrityError originale del checker. |

L'esito fallito non implica sempre che il disco sia rimasto immutato: un
rollback nativo può avere già recuperato la transazione prima di una successiva
verifica rifiutata. Nessuna prova di appartenenza della sessione deriva dal solo
preflight. La successiva inspection continua a usare **mode=ro** e una transazione
di lettura; non chiama implicitamente il preflight e non passa in scrittura.

## Ownership e finestre di crash

L'ownership seriale del bot resta una precondizione esterna. Il test con writer
in un altro processo prova il rifiuto BUSY; una connessione concorrente non può
iniziare IMMEDIATE durante `_read_checked`, ma può farlo dopo la chiusura.
Il lock non controlla OMS/Risk/Paper in altre istanze, né permane tra preflight,
inspection e futura adozione. Nessun booleano simula questa precondizione.

| Finestra | Evidenza / limite |
| --- | --- |
| Writer prima di COMMIT, dopo spill | Crash reale lascia hot journal; recupero nativo conserva le righe confermate ed esclude quelle pending. |
| Prima del preflight | Read-only può fallire con READONLY_ROLLBACK; nessun fallback automatico in scrittura. |
| Durante preflight/rollback | Delega a SQLite; non abbiamo iniettato un crash del recuperatore nel mezzo del rollback né certificato power loss/hardware. Nessuna riparazione alternativa. |
| Verifica fallita dopo recovery | Errore propagato, connessione chiusa; niente candidate/autorità ottenuta dal preflight. |
| Dopo rilascio lock, prima dell'inspection | La sola API non impedisce un altro writer; serve ownership esterna continua. |
| Durante proiezione/export in memoria | Owner nuovi e temporanei; nessun write SQLite, append o routing. Un'eccezione non restituisce un candidato parziale. |
| Tail e F02 Paper | Nessuna nuova garanzia; un fill non restituito dentro advance_to rimane materia di reconciliation. |

## Parte 2: HistoricalCandidate

`recovery/recovery_files/history_inspection.py:59`:

```python
@dataclass(frozen=True, slots=True)
class HistoricalCandidate:
    session_id: str
    checkpoint_id: str
    covered_sequence: int
    snapshot_json: str
    snapshot_sha256: str

    def read_snapshot(self) -> dict: ...  # copia JSON nuova e indipendente
```

Tutti i campi sono str/int built-in; nessun dict/list/owner condiviso e nessun
__dict__ del candidato. Il costruttore verifica identità non vuote/senza NUL,
coverage intera positiva (non bool), schema dello snapshot, JSON canonico e
digest corrispondente. Non contiene metodi append, next_id, accept o routing.

Schema dello snapshot **in memoria**, senza nuovo formato SQLite:

```text
{
  owners: { orders, exchange_index, audit, accounting, processed_fill_ids,
            risk_session, id_generator, last_local_ms },
  fill_responses: [ ... ExecutionResponse canoniche del registro confermato ... ],
  risk_config: { ... RiskConfig verificato ... }
}
```

owners riusa esattamente `_state` del bridge e i codec esistenti, incluso audit
completo ricostruito dai delta v2. fill_responses conserva i nove campi esatti
delle identità osservate e deduplicate nel prefisso; risk_config conserva la
configurazione effettiva della RiskSession. Decimal restano stringhe esatte,
float mantengono la rappresentazione canonica hex e gli interi non perdono
precisione, incluso il contatore >2^53. Latch, baseline non disponibili/cause,
cost basis, indici, dedup e clock sono confrontati con gli owner originali.

SHA-256 riguarda il contenuto canonico dello snapshot. È un controllo di
integrità, non autenticazione della sorgente o verifica di reconciliation.
Un oggetto costruito direttamente, anche con digest coerente, non prova una
storia validata o uno stato Paper autorevole. Non viene creato un sistema di token.

`inspect_recovery_history()` (`history_inspection.py:172`) mantiene la stessa
firma e lo stesso controllo della storia. `_restore_state` produce temporaneamente
owner mutabili nuovi per la proiezione frozen e i confronti; dopo la verifica
l'inspector li serializza ed esporta soltanto HistoricalCandidate. Nessun
owner ricostruito è raggiungibile tramite candidate. Il prefisso applicato
resta quello coperto dal checkpoint; comandi, fill e Accounting della tail
non vengono applicati. TailStatus T00–T05 ed evidenze A.0 rimangono invariati.

`read_snapshot()` decodifica ogni volta nuovi dict/list/scalari, con copie
indipendenti a ogni profondità. Modificare una vista non modifica candidate,
la seconda vista, il journal o una successiva inspection. Non esporta DTO
operativi e non fornisce conversioni/adoption verso RestoredOwners.

## Compatibilità dei chiamanti

| API / confine | A.0.1 |
| --- | --- |
| RecoveryInspection.candidate | Cambiamento intenzionale RestoredOwners -> HistoricalCandidate oppure None. |
| Consultazione dello stato | `candidate.read_snapshot()["owners"]`; non usare `.order_store`, `.audit_trail`, `.id_generator` o `.local_time_guard`. |
| restore_owners | Firma/contratto/comportamento invariati; RestoredOwners contiene owner mutabili per verifica/ricostruzione isolata e nessuna autorizzazione. |
| Tail incompleta o assenza checkpoint | restore_owners continua a rifiutare; inspector mantiene T01/T02/T03/T05 e candidate None quando necessario. |
| R1-F/F.1 | Codec, capture, delta audit, witness, projection e formati v1/v2 invariati. |
| R1-D/E | Callback, record e sequenze di persistenza invariati. |
| Gate/Coordinator/Integration diretta | Invariati; RUNNING irraggiungibile. Le API legacy dirette restano fuori da una garanzia globale di interlock. |

Gli assert dei 22 test A.0 consultano ora lo snapshot invece degli owner del
candidato: stessi confronti di stato/identità/tail e stesse fault injection.
Le prove originarie su restore e i test R1-F/F.1 non sono stati modificati.
Nel bridge cambiano soltanto docstring di RestoredOwners/restore_owners;
AST al netto delle docstring identico alla baseline, compreso `_history`.

## Checkpoint indipendenti e acceptance congiunta

| Esecuzione, nell'ordine | Risultato reale |
| --- | --- |
| Parte 1, SQLite/hot journal/locking | 9 OK, 2.956 s; crash/recovery distinti v1/v2. |
| Parte 1, regressioni A.0 + cross-process | 22 OK, 6.218 s; prima di cambiare candidate. |
| Parte 2, immutable + ripetizione SQLite | 19 OK, 4.664 s; include cross-process v1/v2. |
| Parte 2, regressioni A.0 + cross-process | 22 OK, 4.895 s. |
| Suite Recovery completa | 163 OK, 24.626 s. |
| Frozen OMS/Paper/Accounting/Risk/Integration | 1.139 test + 624 subtest OK, 1.80 s. |
| Runner standard `python -B run_tests.py` | 2.899 test, 158.886 s; solo 2 FAIL + 6 ERROR preesistenti. |
| Verifica finale crash/cross-process/A.0 | 41 OK, 9.733 s. |

19 test nuovi: nove SQLite e dieci HistoricalCandidate. TestCase/subTest,
SQLite e componenti reali; mock soltanto per osservare boundary o impedire
chiamate vietate. Le prove cross-process confrontano tutti i campi/digest dello
snapshot e la tail integrale, dopo distruzione degli owner originali, v1/v2.

Le prove di immutabilità controllano tutti i campi, assenza di riferimenti/
metodi degli owner, copie mutate di tutti i componenti, registry/config;
snapshot equivalente al restore native, tutte le tail v1/v2 non applicate,
identità/JSON/digest invalidi rifiutati. Mutazioni lecite agli owner temporanei
catturati dal rebuilder non cambiano lo snapshot esportato o la riapertura.
HistoricalCandidate non è OrderStore né RestoredOwners e viene rifiutato
dal contratto OrderStore.add(OrderState). I tipi separati non sono un firewall
universale per ogni chiamata Python o per entry point legacy.

Sono rimasti gli otto problemi Research Windows della baseline: pin 26200
contro host 26300. Le intestazioni ERROR/FAIL coincidono esattamente con A.0;
nessuna nuova regressione, pin modificato, esclusione o test saltato. Il runner
generale **non è verde**:

- `ERROR: unittest.case.FunctionTestCase (test_campaign_bookkeeping_frozen_stagger_fresh_instances_and_round_one_stop)`
- `ERROR: unittest.case.FunctionTestCase (test_failed_trials_retained_without_replacement_exactly_two_rounds)`
- `ERROR: unittest.case.FunctionTestCase (test_round_rule_rejects_insufficient_clean_and_empty_closure_denominator)`
- `ERROR: unittest.case.FunctionTestCase (test_round_rule_does_not_hide_correctness_in_unaligned_clean_input_trial)`
- `ERROR: unittest.case.FunctionTestCase (test_repeated_deep_error_has_precedence_over_coverage_evidence)`
- `ERROR: unittest.case.FunctionTestCase (test_smoke_runs_exactly_two_fresh_instances_not_evidence)`
- `FAIL: unittest.case.FunctionTestCase (test_source_pins_checked_before_exchange_factory)`
- `FAIL: unittest.case.FunctionTestCase (test_config_rejects_changed_source_and_hidden_snapshot_retries)`

I primi sette in research/research_tests/test_mexc_book_coverage_runner.py;
l'ultimo in research/research_tests/test_mexc_reconnect_lifecycle.py.

## Costo e dimensioni

Un solo nuovo helper SQLite di 35 linee; riuso del checker DurableJournal.
Una dataclass con cinque campi e una copia JSON per consultazione. Nessun
framework, capability registry, wrapper dei frozen o nuova dipendenza.
L'export costruisce un solo snapshot degli owner, verificandone la forma
canonica e il digest; non aggiunge replay/scansioni annidate del prefisso o checksum per
ogni checkpoint. I formati persistenti e l'ottimizzazione R1-F.1 restano identici.

Il probe A.0 già esistente, 40 cicli v2 e tre riaperture per API nello stesso
processo, verifica equivalenza e misura anche l'export immutabile. Cache OS
non forzata; nessuna soglia fragile nei test o benchmark esteso 320/1000.

| Operazione | Mediana ms | Rapporto / restore | Tre misure ms |
| --- | ---: | ---: | --- |
| Restore completo | 33.6620 | 1.000x | 34.1804, 33.662, 33.5817 |
| Inspection completa immutabile | 29.8396 | 0.886x | 29.9511, 29.8396, 29.5383 |
| Inspection con tail immutabile | 31.1994 | 0.927x | 31.1994, 30.127, 37.0974 |

Le misure descrivono queste esecuzioni, non un SLA o una complessità universale.
Il registry/frozen audit preserva le ricerche e le verifiche già esistenti.

## File e protezione del repository

| File | Modifica |
| --- | --- |
| recovery/recovery_files/sqlite_recovery.py | Nuovo preflight esplicito. |
| recovery/recovery_files/history_inspection.py | HistoricalCandidate/export/copie; read-only, validatori e tail invariati. |
| recovery/recovery_files/state_bridge.py | Solo documentazione del risultato mutabile/non autorizzato. |
| recovery/recovery_tests/test_sqlite_recovery.py | Nove test nuovi, crash e lock reali. |
| recovery/recovery_tests/test_historical_candidate.py | Dieci test nuovi, immutabilità e differenziali v1/v2. |
| recovery/recovery_tests/test_history_inspection.py | Adattamento intenzionale delle consultazioni, tutti i 22 test conservati. |
| docs/RECOVERY_A0_1_HARDENING.md | Questo report. |

Validazione su copie isolate degli stessi byte di lavoro. Hash di 403 tracked
e 135 runtime, 507 percorsi distinti protetti; nessun altro file trasferito.
market_universe_updated.py e run_tests.py preesistenti preservati byte per byte;
hook Git e dati runtime invariati. Nessuna modifica a OMS, Paper, Accounting,
Risk, R1-D/E, DurableJournal, codec, strategie o quote logic. Nessuna modifica
al mirror sources. Stato registrato prima di eventuale commit: HEAD 5950775,
index vuoto; nessun commit/push nell'implementazione A.0.1.

## Gap residui e Recovery A.1

- Ownership esterna continua, fonte Paper autorevole, reconciliation dei
  PLACE/CANCEL/fill/eventi; il lock SQLite non copre i runtime indipendenti.
- F02 dentro advance_to: possibili effetti non restituiti e non registrati,
  non risolti dal rollback del solo storage SQLite.
- Commit ambiguo: fatti visibili alla riapertura, nessun retry dedotto da T04;
  conferma feedback non equivale ad applicazione/accounting completati.
- La tail R1-D/E non ha checksum autonomo: una modifica semanticamente valida
  non contraddetta da evidenze disponibili rimane indistinguibile. Il nuovo
  digest del candidato non estende la copertura del checkpoint alla tail.
- Autenticità/provenienza fidata di genesis e journal, incompatibilità dei fill
  e orfani richiedono policy/fonte autorevole. Nessuna adozione automatica.
- A.1 dovrà distinguere strutturalmente HistoricalCandidate dallo stato
  riconciliato e definire il protocollo di adozione e i controlli del Coordinator.
  Lo snapshot immutabile, anche completo, non apre il Restart Gate.

Acceptance A.0.1 verificata nel perimetro delle prove: hot journal reale
recuperato senza perdita dei record confermati, inspection successiva read-only,
candidate senza owner mutabili, equivalenza v1/v2, tail integre/non applicate,
restore compatibile e nessuna autorizzazione operativa. Nessuna modifica frozen
necessaria; le garanzie strutturali escluse sopra restano esplicitamente aperte.
