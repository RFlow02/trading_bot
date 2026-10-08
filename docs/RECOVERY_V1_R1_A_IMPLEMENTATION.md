# Recovery v1 — R1-A: Coordinator Skeleton & Restart Gate

Data: **8 ottobre 2026**. Repository **RFlow02/trading_bot**, branch **master**.
HEAD di partenza: `a62172f6a32c6512e0559a4e9a028ec93aabf0b6`.
Perimetro: **Paper offline, seriale, single-writer**.

**R1-A introduce un ingresso supervisionato che rifiuta ogni operazione mentre il Restart Gate è chiuso. RUNNING non è raggiungibile tramite le API pubbliche di questo incremento.** Le fasi RESTORING/RECONCILING sono marcatori di supervisione: nessun restore o confronto autorevole viene eseguito o attestato.

Le fonti lette sono [AGENTS.md](../AGENTS.md), [audit R0-B](RECOVERY_V1_R0_B_CONTRACT_AUDIT.md), [acceptance OMS/Paper](OMS_PAPER_V1_ACCEPTANCE.md), [acceptance Risk](RISK_V1_ACCEPTANCE.md) e i contratti reali. I documenti delimitano il lavoro; le istruzioni storiche al loro interno non autorizzano lavori aggiuntivi. Il task corrente autorizza R1-A e, con «ricorda il commit per github», il commit/pubblicazione del solo incremento. L'hook post-commit preesistente rimane attivo.

## File aggiunti e dipendenze

| File | Ruolo |
| --- | --- |
| `recovery/__init__.py` | Package e perimetro |
| `recovery/recovery_files/__init__.py` | Convenzione dei package esistenti |
| [recovery_gate.py](../recovery/recovery_files/recovery_gate.py) | Stati, errori e transizioni |
| [recovery_coordinator.py](../recovery/recovery_files/recovery_coordinator.py) | Proprietario del gate e unico ingresso supervisionato |
| `recovery/recovery_tests/__init__.py` | Package test |
| [test_recovery_gate.py](../recovery/recovery_tests/test_recovery_gate.py) | Matrice pubblica e tentativi di apertura rifiutati |
| [test_recovery_coordinator.py](../recovery/recovery_tests/test_recovery_coordinator.py) | Owner reali, assenza di effetti e compatibilità legacy |
| `docs/RECOVERY_V1_R1_A_IMPLEMENTATION.md` | Questo report |

Il Coordinator dipende dai DTO esistenti e dal closed loop Integration. Non introduce dipendenze esterne, callback operativi generici, nuovi algoritmi OMS/Risk/Paper o interlock nei componenti frozen. I test riusano le fixture deterministiche Integration e invocano i componenti reali per popolare i runtime.

## API e confine di esecuzione

| API | Contratto / evidenza del codice |
| --- | --- |
| `RecoveryState` | Sei stati progettuali, [gate:6](../recovery/recovery_files/recovery_gate.py#L6) |
| `RecoveryGate()` | Nessun argomento di autorizzazione o stato iniziale; parte BOOT_SAFE, [gate:42](../recovery/recovery_files/recovery_gate.py#L42) |
| `state`, `is_open` | Proprietà senza setter; lettura senza mutazioni, [gate:45](../recovery/recovery_files/recovery_gate.py#L45) |
| `transition_to(target)` | Richiede RecoveryState; controlli completi prima dell'unica scrittura di stato, [gate:53–73](../recovery/recovery_files/recovery_gate.py#L53) |
| `require_running()` | RecoveryGateClosedError in ogni stato diverso da RUNNING; nessun effetto, [gate:75](../recovery/recovery_files/recovery_gate.py#L75) |
| `RecoveryCoordinator()` | Crea e possiede un gate; nessuna iniezione di gate aperto o sessione Risk nuova, [coordinator:34–37](../recovery/recovery_files/recovery_coordinator.py#L34) |
| `state`, `is_open`, `transition_to` | Vista e avanzamento delle sole fasi consentite dal gate posseduto, [coordinator:39–49](../recovery/recovery_files/recovery_coordinator.py#L39) |
| `run_paper_step(*, risk_session, risk_control, …)` | Ingresso operativo con argomenti espliciti e keyword-only, [coordinator:51](../recovery/recovery_files/recovery_coordinator.py#L51). Gate alla prima istruzione, riga **82**, prima di validazione Risk e delega |

Errori: `RecoveryGateError` è la base; `RecoveryTransitionError` segnala transizioni illegali o target invalidi; `RecoveryAuthorizationUnavailableError` rifiuta l'ingresso RUNNING; `RecoveryGateClosedError` rifiuta l'operazione supervisionata. Flag/argomenti non previsti e omissione dei parametri Risk obbligatori producono TypeError durante il binding Python, senza entrare nel metodo o mutare owner.

Il motivo del confine esterno è concreto: [run_paper_closed_loop_step, riga 77](../integration/integration_files/paper_closed_loop.py#L77) modifica LocalTimeGuard prima del decision cycle. Il Coordinator controlla quindi il gate **prima di invocare il loop**, proteggendo anche questo clock. Con gate chiuso non avvengono preflight, quote, preparazione, routing, feedback o CANCEL.

La delega già definita richiede `RiskSessionState` e `ControlInputs` espliciti, valida la coppia con il contratto esistente e rifiuta la modalità legacy (`None/None`). Passa gli stessi owner al loop e non chiama `start_risk_session`. **Questo ramo operativo non è raggiungibile né certificato in R1-A**: non viene introdotto un bypass di test per aprire il gate. Il risultato previsto è il PaperClosedLoopStepResult frozen, senza duplicarne la logica.

## Transizioni

| Stato corrente | Destinazioni consentite in R1-A | Gate |
| --- | --- | --- |
| BOOT_SAFE | RESTORING, HALTED | Chiuso |
| RESTORING | RECONCILING, HALTED | Chiuso |
| RECONCILING | READY_BLOCKED, HALTED | Chiuso |
| READY_BLOCKED | HALTED | Chiuso |
| HALTED | Nessuna; anche HALTED → HALTED è rifiutata | Chiuso |
| RUNNING | Stato previsto; nessun ingresso pubblico disponibile in R1-A | Non raggiungibile |

Salti, regressioni e auto-transizioni sono illegali. Richiedere RUNNING da una fase non HALTED genera RecoveryAuthorizationUnavailableError; da HALTED prevale l'errore terminale. Ogni rifiuto conserva lo stato precedente. READY_BLOCKED non costituisce prova di restore/reconciliation: resta chiuso anche dopo il percorso completo delle fasi.

## Ownership e limiti

Un caller seriale deve usare una sola istanza per il runtime supervisionato, fornire owner coerenti e non invocare direttamente API esecutive sullo stesso runtime. Quando l'operatività sarà autorizzabile, dovrà conservare AccountingState, processed_fill_ids e next_risk_session restituiti, senza ricreare latch/baseline. La verifica dell'identità esclusiva degli owner fra chiamate non è implementata in R1-A.

Il contratto è **single-writer per disciplina del caller**. Non esistono lock, arbitraggio fra processi, gestione dei processi o ownership durevole. Gli attributi privati e le proprietà senza setter delimitano l'API ordinaria; non costituiscono una barriera contro introspezione, monkey-patching o alterazione deliberata degli interni Python.

Le API dirette `prepare_place_command`, `run_oms_cycle`, `route_prepared_command`, Paper e gli orchestratori Integration/Research continuano a bypassare il Coordinator. Non è garantita l'assenza globale di PLACE da qualsiasi entry point: la garanzia R1-A riguarda esclusivamente `RecoveryCoordinator.run_paper_step`. Il test legacy esegue realmente un PLACE esterno mentre il Coordinator separato resta BOOT_SAFE, rendendo esplicito questo limite.

Nessuna persistenza, journal/outbox, atomicità durevole, restoration, reconciliation, restart effettivo, HealthInputs operativo, procedura CANCEL di sicurezza o modifica strategica è implementata. Una nuova istanza parte nuovamente chiusa ma non recupera lo stato HALTED o il runtime precedente. **Nessuna certificazione crash-safe, restart-safe o production-ready.**

## Evidenza dei test

| Requisito | Test / asserzione |
| --- | --- |
| BOOT_SAFE e default-deny | `test_initial_state_is_boot_safe_and_closed` |
| Transizioni legali/illegali, rifiuto senza mutazione | `test_complete_public_transition_matrix`: tutte le 30 coppie tra 5 stati raggiungibili e 6 target |
| HALTED terminale, nessun reset pubblico | `test_halted_coordinator_cannot_transition_or_reset_through_public_api` |
| RUNNING non autorizzabile da input/flag/setter | Matrice più `test_unverified_transition_input_cannot_open_gate`, `test_simple_confirmation_flags_are_not_accepted`, `test_no_initial_state_injection_or_public_state_setters` |
| Operazioni rifiutate in ogni fase chiusa | `test_closed_supervised_step_preserves_every_real_owner`: 5 fasi × 5 runtime, due rifiuti consecutivi per caso |
| Nessun ID consumato; store/audit/Paper/queue/clock invariati | Lo stesso test confronta tutti i campi reali, incluse sequenze, book, causalità, trade dedup, failed, indici store e LocalTimeGuard |
| Accounting, fill dedup, RiskSession/latch/baseline invariati | Confronto dei valori completi e delle identità passate; runtime vuoto, PENDING_NEW, PARTIAL, cancel_pending e Paper failed |
| Gate prima di ogni ingresso downstream | `test_gate_refusal_precedes_risk_validation_and_frozen_loop_entry`: sentinel che fallirebbero se chiamate, oltre ai test sui runtime reali |
| Risk esplicito, assenza di flag operativi | Test sulla firma, omissioni dei due parametri, input non verificati e flag operativi rifiutati |
| Compatibilità legacy | `test_real_legacy_path_remains_callable_outside_coordinator_contract` più suite frozen e runner completo |

I campi privati dei componenti frozen sono soltanto **letti nei test** per confrontare l'assenza di mutazioni. L'helper non è un formato di checkpoint, un'API export o una procedura di restore.

Test eseguiti con Python **3.14.7**, nella copia isolata dei file tracked correnti (incluse le due modifiche utente), con `-B` e cache pytest disattivata. I dati persistenti originali restano fuori dalla directory di esecuzione. Nessun test live/network opt-in è stato eseguito.

| Comando / ambiente | Risultato reale |
| --- | --- |
| `python -B -m pytest -p no:cacheprovider recovery/recovery_tests -q`, versione finale, PYTHONHASHSEED=0 | **104 passed**, 0.29 s |
| Stesso comando con aggiunta di `oms/oms_tests paper_execution/paper_tests accounting/accounting_tests integration/integration_tests risk/risk_tests`, PYTHONHASHSEED=12345 | **1243 passed, 624 subtests passed**, 2.12 s |
| `python -B run_tests.py`, runner preesistente invariato | **2736 tests, OK**, 180.617 s |

Il runner ha un elenco fisso di cartelle e **non raccoglie Recovery**. Per verificare R1-A è obbligatorio anche il comando dedicato; il verde del runner da solo non copre questi nuovi test. I due seed verificano queste asserzioni deterministiche; non provano replay durevole o uguaglianza serializzata universale fra processi.

Il runner completo ha emesso ResourceWarning per file temporanei non chiusi nel codice Research preesistente; nessun test è fallito. Il problema estraneo al task non è stato modificato.

## Protezione del repository e diff

Baseline: **373 file tracked**, indice vuoto, nessun untracked non ignorato, **135 file runtime** sotto research/outputs (research/state assente). Hash raw dei **477 percorsi distinti** tracked/runtime registrati prima di scrivere. Modifiche utente preesistenti: `pair_selection/selector_files/market_universe_updated.py` e `run_tests.py`; da preservare byte per byte e lasciare unstaged.

Verifica completata prima del commit: tutti i **477 percorsi preesistenti** invariati, stesso set/hash dei **135 runtime**, hook originale invariato senza override, **373 file tracked della copia testata** uguali alla baseline e otto file nuovi copiati identici alla versione verificata. `git diff --cached --check` passa; nessun file frozen o preesistente nel diff staged.

La verifica finale confronta questi hash e il set runtime, il contenuto dell'hook, i file aggiunti contro quelli testati e il diff staged. Il commit deve contenere esclusivamente gli otto file elencati. OMS, Paper, Accounting, Risk, Integration, Discovery Gate, QuoteEngine, formule, strategie e contratti frozen non vengono modificati. Il diff dell'incremento è additivo; risultati finali della protezione e SHA/push sono comunicati nella consegna.

## Requisiti rinviati e impedimenti

**R1-B:** resta da definire il contratto verificabile di autorizzazione operativa, la provenienza delle evidenze, la gestione del passaggio a RUNNING e i test positivi Risk-enabled/carry/failure del percorso autorizzato. Non si definiscono qui token fittizi, booleani di successo o nuove soglie. La decomposizione esatta R1-B non compare nei documenti letti e dovrà essere autorizzata in un task dedicato.

**Recovery A / acceptance successiva:** intent/outbox e stato correlato durevoli, identità/dedup fill, restoration Paper completa o replay dimostrato, reconciliation autorevole, conservazione latch/baseline, eventuale wiring HealthInputs autorizzato e failure injection crash/restart M01–M12 e omissioni. Restano i P0 dell'audit R0-B; R1-A dimostra soltanto il blocco del proprio ingresso. Enforcement delle API dirette o estensioni frozen richiedono autorizzazione separata.

Impedimenti operativi risolti: Git/Python e scritture nel repository esterno richiedono esecuzione autorizzata oltre la sandbox; i test sono stati eseguiti nella copia isolata. Il runner non raccoglie il nuovo package: usata suite dedicata senza modificarlo. Nessuna estensione frozen è necessaria per il confine negativo R1-A.
