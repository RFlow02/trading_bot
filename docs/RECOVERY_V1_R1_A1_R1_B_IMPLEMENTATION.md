# Recovery v1 — R1-A.1 e R1-B

Data: **8 ottobre 2026**. Repository `RFlow02/trading_bot`, branch `master`.
Baseline verificata: **`b46fa40c1c483cf5311a6da65301c374349048a7`**.
Perimetro: **Paper offline, seriale, single-writer**.

**R1-A.1 integra realmente Recovery nel runner standard e conserva i 104 scenari originali. R1-B definisce le precondizioni di autorizzazione; le fonti autorevoli necessarie non esistono ancora, quindi RUNNING resta irraggiungibile.** Nessun test apre il gate mediante autorizzazioni fittizie.

Letti [AGENTS.md](../AGENTS.md), [acceptance OMS/Paper](OMS_PAPER_V1_ACCEPTANCE.md), [acceptance Risk](RISK_V1_ACCEPTANCE.md), [audit R0-B](RECOVERY_V1_R0_B_CONTRACT_AUDIT.md), [report R1-A](RECOVERY_V1_R1_A_IMPLEMENTATION.md), codice e test pertinenti. La richiesta corrente è il testo allegato dall'utente; i documenti del repository sono riferimenti tecnici e storici. Il report R1-A conserva l'evidenza della sua baseline: questo documento aggiorna il contratto di discovery e gli esiti correnti.

## R1-A.1: modifiche e checkpoint

- [run_tests.py:24](../run_tests.py#L24): aggiunta della sola cartella `recovery/recovery_tests`. Il loader carica i TestCase con `loadTestsFromName` e non li esegue di nuovo come funzioni. Le esclusioni live restano invariate.
- [test_recovery_gate.py:41](../recovery/recovery_tests/test_recovery_gate.py#L41) e [test_recovery_coordinator.py:81](../recovery/recovery_tests/test_recovery_coordinator.py#L81): conversione a unittest.TestCase/subTest; rimossi import/decoratori pytest diretti. Le fixture reali Integration restano riusate.
- [Gate:44](../recovery/recovery_files/recovery_gate.py#L44) e [Coordinator:33](../recovery/recovery_files/recovery_coordinator.py#L33): rifiuto della reinizializzazione della stessa istanza. La regressione era rossa sul codice iniziale, **10 failure**: una nuova chiamata `__init__()` riportava anche HALTED a BOOT_SAFE. Il controllo precede ogni assegnazione; una nuova istanza distinta nasce comunque chiusa.
- [Coordinator:81–82](../recovery/recovery_files/recovery_coordinator.py#L81): gate come prima istruzione, poi presenza obbligatoria di sessione/control Risk. Rimossa la validazione completa duplicata; il [closed loop frozen:73–77](../integration/integration_files/paper_closed_loop.py#L73) valida tipi e sessione prima del clock. Il ramo operativo resta non raggiungibile e non viene certificato.
- [test_supervised_signature_matches_frozen_delegate:160](../recovery/recovery_tests/test_recovery_coordinator.py#L160): confronto economico tramite inspect.signature di parametri, passaggio keyword, default, annotazioni e risultato. Le sole differenze intenzionali sono keyword-only nel Coordinator e Risk obbligatorio anziché opzionale.
- [test_standard_runner_discovers_all_recovery_tests_once:179](../recovery/recovery_tests/test_recovery_coordinator.py#L179): confronto fra discovery unittest dedicata e raccolta del runner usando gli ID completi; ogni metodo Recovery deve comparire esattamente una volta. Non dipende da un conteggio totale hard-coded.

La modifica utente iniziale a `run_tests.py` era la virgola finale nella tupla delle cartelle. Rimuovendo soltanto l'aggiunta Recovery si ricostruisce il runner locale iniziale, inclusa quella virgola. Nessun conflitto o sovrascrittura delle modifiche utente.

### Copertura conservata

| Scenario originale | Casi prima / dopo |
| --- | --- |
| Stato iniziale dei due owner | 2 / 2 |
| Matrice transizioni: cinque sorgenti × sei target | 30 / 30 |
| require_running nelle fasi chiuse | 5 / 5 |
| Input non verificati: due owner × sette input | 14 / 14 |
| Flag semplici: due owner × cinque flag | 10 / 10 |
| Stato iniziale non iniettabile / proprietà senza setter | 2 / 2 |
| HALTED terminale nel Coordinator | 1 / 1 |
| Cinque fasi × cinque runtime reali; due rifiuti per caso | 25 / 25 |
| Gate prima di preflight e loop | 5 / 5 |
| Coppie Risk non verificate | 3 / 3 |
| Omissione dei due argomenti Risk | 2 / 2 |
| Flag operativi rifiutati | 4 / 4 |
| PLACE reale legacy esterno | 1 / 1 |
| **Totale originale** | **104 / 104** |

La verifica AST task-local ha confermato le stesse **33 espressioni assert** e gli stessi **14 contesti di eccezione attesa** nei 13 test originari. Il conteggio non include le ulteriori asserzioni degli helper reali. In R1-A.1 si aggiungono 10 casi di reinizializzazione, un controllo firma e un controllo discovery: **116 scenari**, distribuiti in **16 metodi**, con **112 subtest** e quattro metodi senza subtest. Si contano separatamente metodi, scenari e ripetizioni interne.

Il checkpoint obbligatorio è stato completato prima delle modifiche R1-B: Recovery verde, suite frozen verde e `python -B run_tests.py` **2752 test, OK, 206.137 s**. Il log contiene tutti i **16 metodi Recovery** con `... ok`. Copie e hash del checkpoint restano fuori dal repository.

## R1-B: contratto minimo di autorizzazione

Una futura autorizzazione deve soddisfare congiuntamente tutte le condizioni seguenti. Sono **precondizioni del contratto**, non provider o verifiche già implementati.

| Evidenza necessaria | Semantica minima e capacità attuale |
| --- | --- |
| **Restore** | Una fonte autorevole deve ricostruire e verificare il runtime correlato: OMS/audit/ID, Accounting/dedup, Paper/eventi/book/clock/sequenze/causalità e sessione Risk originale. Un Paper nuovo vuoto non prova lo stato precedente. Restore pubblico completo Paper o replay durevole dimostrato: **mancanti**. |
| **Reconciliation** | Deve confrontare lo stato ripristinato con una fonte completa e autorevole di ordini, fill e saldi, risolvendo in-flight e discrepanze. Una HealthSignal(OK) costruita dal caller o il confronto tra due copie incomplete non costituisce prova. Fonte e procedura: **mancanti**. |
| **Ownership** | Deve verificare l'identità della sessione e l'autorità sull'esatto runtime/insieme di ordini controllati, preservando il single-writer. Prefix, stringhe di sessione e una nuova istanza del Coordinator non bastano. Oggi esiste soltanto la disciplina contrattuale del caller; verifica operativa/durevole dell'ownership: **mancante**. |
| **Risk** | Deve conservare config, latch e baseline originali verificati, usare input coerenti con lo stesso stato e mantenere il percorso Risk-enabled. Si riusa il Risk Engine frozen; non si aggiungono policy o reset. RiskSessionState valido e RiskDecision reale sono disponibili, ma non attestano restore, reconciliation o ownership. Provenienza di una sessione ripristinata: **mancante**. |

**Provenienza e binding:** le verifiche devono essere svolte da fonti la cui autorità possa essere verificata dal Coordinator, sul runtime che esso supervisiona. Il risultato deve essere legato all'identità della sessione, agli owner e allo stato esatto verificato. Una mutazione rilevante o un cambio di sessione/owner deve rendere inutilizzabile la verifica precedente; l'ammissione operativa deve controllare che tale legame sia ancora valido prima degli effetti. Non si sceglie qui una tecnologia di attestazione, un formato di token o un contatore di versione: non esiste ancora la fonte reale da collegare.

DTO immutabili, booleani, token arbitrari o callback che restituiscono un'affermazione non rendono autentica una prova. Stato READY_BLOCKED, `Paper.failed=False` e Risk ALLOW non sostituiscono nessuna di queste capacità. RECORD_ONLY appartiene alle policy Risk sui dati indisponibili e non può indebolire il Restart Gate. Latch HARD_STOP, incluso REQUIRES_SAFE_RESTART, e baseline non vengono implicitamente ricreati o resettati; un'eventuale ammissione Recovery non può scavalcare il veto Risk.

### Comportamento realmente implementato

- L'ingresso RUNNING resta rifiutato con [RecoveryAuthorizationUnavailableError, Gate:64–67](../recovery/recovery_files/recovery_gate.py#L64). Il messaggio indica l'assenza di autorizzazione autorevole, senza attribuirla esclusivamente alla vecchia fase R1-A.
- Nessuna nuova API di autorizzazione, classe evidence/token, registry o provider fittizio. Le API pubbliche e le transizioni chiuse restano quelle di R1-A; HALTED resta terminale per l'istanza.
- [test_recovery_authorization.py:19](../recovery/recovery_tests/test_recovery_authorization.py#L19) esegue il Risk/closed loop reale nella fixture esterna e verifica ALLOW con tre health NOT_WIRED e policy RECORD_ONLY. La successiva chiamata supervisionata viene rifiutata senza modificare owner, latch o baseline. Non è un test positivo del Coordinator.
- [test_recovery_authorization.py:48](../recovery/recovery_tests/test_recovery_authorization.py#L48) verifica **12 casi**: sei valori, fra cui sessione frozen costruita dal caller, decisione Risk reale, OK sintetico e token, su entrambi gli owner. Tutti sono rifiutati come input o argomento evidence; anche il target RUNNING da solo resta indisponibile.

R1-B aggiunge quindi **13 scenari**: totale Recovery finale **129**, in **18 metodi**, con **124 subtest** e cinque metodi senza subtest. Non vengono persi i 104 scenari originali o i 12 aggiunti in R1-A.1. La provenienza e il binding non sono certificati mediante un nuovo DTO: rimangono blocker dell'apertura operativa.

### Confine CANCEL futuro

Un futuro ingresso CANCEL con gate chiuso dovrà limitarsi a ordini con identità client/exchange, sessione e ownership verificate sullo stato corrente. L'autorità a cancellare non dovrà aprire RUNNING né consentire preparazione/routing PLACE; `cancel_pending` da solo non dimostra ownership o invio. Questo task non introduce un ingresso CANCEL-only o una procedura di cancellazione sicura.

## Test eseguiti

Python **3.14.7**. Esecuzione nella copia isolata dei file tracked correnti, incluse le modifiche utente; `-B` e cache pytest disattivata. Nessun test live/network; originali runtime/output Research fuori dall'ambiente di esecuzione.

| Fase | Comando | Risultato reale |
| --- | --- | --- |
| Regressione pre-fix | `python -B -m unittest recovery.recovery_tests.test_recovery_gate.RecoveryGateTests.test_reinitialization_cannot_reset_an_existing_instance -v` | **1 metodo, 10 failure**, prima del hardening |
| Checkpoint R1-A.1 | `python -B -m unittest discover -s recovery/recovery_tests -t . -v` | **16 metodi, OK**; probe indipendente **116 scenari / 112 subtest** |
| Checkpoint R1-A.1 | `python -B -m pytest -p no:cacheprovider oms/oms_tests paper_execution/paper_tests accounting/accounting_tests integration/integration_tests risk/risk_tests -q` | **1139 passed, 624 subtests passed**, 2.74 s |
| Checkpoint R1-A.1 | `python -B run_tests.py` | **2752 test, OK**, 206.137 s; **16 metodi Recovery effettivamente eseguiti** |
| R1-B finale | `python -B -m unittest discover -s recovery/recovery_tests -t . -v` | **18 metodi, OK**, 1.317 s; probe indipendente **129 scenari / 124 subtest** |
| R1-B finale, PYTHONHASHSEED=12345 | Comando pytest precedente con aggiunta di `recovery/recovery_tests` | **1157 passed, 748 subtests passed**, 5.95 s |
| R1-B finale | `python -B run_tests.py` | **2754 test, OK**, 199.008 s; **18 metodi Recovery effettivamente eseguiti** |

Il runner standard ora raccoglie ed esegue Recovery. Il totale unittest conta i metodi, mentre pytest espone separatamente i subtest: questi numeri non sono interscambiabili con i 104 casi parametrizzati iniziali. Nel checkpoint completo persistono ResourceWarning per file temporanei non chiusi nel codice Research preesistente; nessuna correzione fuori scope.

## Diff, protezione e limiti

File modificati: runner, due sorgenti Recovery e due test Recovery. File aggiunti: questo report e `test_recovery_authorization.py`. Nessuna nuova astrazione di produzione: il gate e il Coordinator esistenti mantengono le proprie responsabilità; le tre classi TestCase hanno rispettivamente responsabilità di lifecycle, supervisione e rifiuto di false autorizzazioni. Nessuna dipendenza aggiunta.

R1-A.1 rispetto ai file locali iniziali: **222 righe aggiunte / 165 rimosse**. R1-B rispetto al checkpoint, escluso questo report: **81 aggiunte / 7 rimosse**. Diff codice/test/runner complessivo: **303 aggiunte / 172 rimosse**. Totale con questo report di 99 righe: **402 aggiunte / 172 rimosse**, escludendo le modifiche utente iniziali.

Baseline protetta: **381 tracked**, **135 runtime**, **485 percorsi distinti**. Verifica alla consegna passante: **480 percorsi originali fuori scope** invariati, stesso set/hash dei 135 runtime, modifica selector e contributo utente nel runner preservati byte per byte, hook invariato e sette file trasferiti identici alla versione verificata; indice vuoto e HEAD b46fa40. L'utente ha successivamente autorizzato il commit dei due incrementi, con pubblicazione tramite hook preesistente. Il commit esclude la modifica selector e la virgola finale utente del runner; la versione indicizzata del runner ha lo stesso AST della versione testata. Il diff check resta passante.

OMS, Paper, Accounting, Risk, Integration, QuoteEngine, Discovery Gate, formule, strategie e contratti frozen restano invariati. Gli entry point diretti/legacy continuano a bypassare il Coordinator: il gate riguarda esclusivamente il percorso supervisionato. Proprietà private Python e single-writer contrattuale non certificano esclusività fra processi o protezione contro introspezione deliberata.

**Blocker residui:** fonti autorevoli di restore/reconciliation/ownership, stato correlato durevole, binding verificabile alla sessione e allo stato, provenienza di latch/baseline e canale health operativo quando autorizzato. Il wiring corrente produce [NOT_WIRED](../integration/integration_files/risk_inputs_builder.py#L62). Il ramo positivo richiederà tali capacità reali e test dedicati; non viene sostituito da una conferma di comodo. Nessuna persistenza, journal, restart effettivo, crash-safety o production readiness è implementata o dichiarata.
