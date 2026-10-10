# D1.3.4 — Health Integration

Baseline: `09ab6b4a8e964aac0a15120ba30c595e8ca382bf`, `RFlow02/trading_bot`, `master`.

Incremento implementato nell'autorizzazione D1.3.4, inclusi i confini Integration e Recovery precedentemente frozen. La revisione architetturale indipendente resta successiva alla pubblicazione; questo report non dichiara acceptance né qualificazione live.

## Percorso effettivo

`RecoveryCoordinator.initialize_fresh_session(..., timed_profile=..., market_data_source=..., health_policy=...)` lega alla sessione il driver concreto `MexcCausalDriver` e un `TimedHealthPolicy` esplicito. Non accetta callback Health o DTO caller-supplied per autorizzare il ciclo timed.

Il driver conserva un solo `BookHealthEvidence`: frame causale originale, top del book copiato, token di identità del client/connessione e stato aperto effettivamente osservato. La copia e l'osservazione della connessione precedono il Clock di disponibilità. Il consumer legge il solo slot immutabile e i flag terminali; nessuna seconda FIFO, riduzione del book o nuova sorgente di mercato. L'eventuale worker non accede a book, supervisor o WebSocket mutabili. Sul thread del publisher vengono mantenuti anche i controlli nativi correnti. I fault osservati supersedono l'ultima evidenza sana.

Recovery ricalcola la riconciliazione sul proprio journal e sui propri owner, acquisisce il campione originale `reconciled_at` dopo il confronto, poi campiona D. Soltanto evidenze disponibili al cutoff coerente possono diventare Health. Nessun MATCH memorizzato viene ritimbrato per un nuovo ciclo.

| Fonte nativa | Evidenza usata | Risultato |
|---|---|---|
| `stream_health` | Prefix pubblicato dal driver pinned, APPLIED/ACTIVE, source/client/connection/generation, connessione osservata aperta, receive/available Clock, top coerente con MarketState e limite di età dichiarato | OK soltanto con prova disponibile e fresca; interruzione, drift/binding o stale osservato BAD; assenza, futuro o prova superseduta UNAVAILABLE |
| `exchange_clock_skew` | ClockQualification esplicita e sample/anchor originali, expiry/coerenza, intero intervallo exchange confrontato con il wall **osservato**, limite di skew dichiarato | Nessun OK per la sola presenza di CycleClock; limite assente UNAVAILABLE, incoerenza/skew eccessivo BAD; expiry impedisce il nuovo ciclo nei gate Clock esistenti |
| `reconciliation` | Lease e session binding, journal corrente, genesis oppure ultimo checkpoint, uguaglianza owner attuali, nuovo report nativo rispetto al Paper posseduto | MATCH corrente OK; MISMATCH BAD; UNRESOLVED/tail UNAVAILABLE; owner/session diversi BAD |

Il bootstrap timed crea soltanto gli owner e conferma genesis: `initial_risk_decision=None` significa che non esiste ancora un'autorizzazione Risk. La prima decisione richiede il preflight Health. Nel caso genesis-only, l'attestazione `FRESH_OWNERS_VERIFIED` verifica l'effettivo grafo vuoto posseduto; il report storico resta UNRESOLVED, come dimostrato nel test. Non viene convertito in MATCH.

`HealthInputs` passa invariato attraverso closed loop → decision cycle → Risk gate → builder → `RiskInputs.health`. I nuovi parametri sono opzionali keyword-only; tutto il prefisso pubblico precedente è conservato. I chiamanti offline omessi mantengono NOT_WIRED e le rispettive policy legacy.

Timed richiede tutte e tre le regole abilitate e UNAVAILABLE con VETO/HARD_STOP. Configurazioni disabilitate o RECORD_ONLY sono rifiutate prima della creazione degli owner. Nessuna soglia o regola Risk è cambiata.

Se Health non è interamente OK, il preflight invoca **la valutazione Risk nativa**, con proposte vuote e gli owner correnti, e conserva la decisione e gli input nell'eccezione. VETO/HARD_STOP interrompono prima di START, scheduling, OMS, ID, routing o advance Paper. Il latch risultante viene conservato e il Coordinator esistente quarantena il runtime. Non si inventa un clean halt né un'emergency cancellation: esposizione precedente e risoluzione dello stop restano esplicite. Nei cicli sani avviene soltanto la normale valutazione Risk del ciclo; le altre regole possono comunque negare le quote.

Il solo timestamp di **valutazione** di MarketState viene copiato al D locale posseduto. I timestamp ricevuti/ticker/depth/trades/volatility originali restano invariati, così le regole native di staleness includono il tempo trascorso dopo lo snapshot. Il MarketState del chiamante non viene mutato.

## Verifica

- 16 nuovi test Health deterministici, parametrizzati con subtest: evidenze sane/degradate/mancanti, feed interrotto/stale, Clock scaduto/incoerente e skew, futuro/binding, genesis-only, MATCH corrente e owner cambiati, UNRESOLVED, policy timed, compatibilità legacy, mapping Risk reale e assenza di effetti dopo il preflight negato.
- Passata pertinente: 1.068 PASS e due guard di firma da adeguare al solo nuovo parametro opzionale; correzione mirata: 17 PASS e 20 subtest PASS, mantenendo tutti i controlli sul prefisso legacy.
- Correzione del confine off-loop: 93 PASS e 53 subtest PASS su Health, timed e driver; due cicli reali Recovery/SQLite nel medesimo worker seriale, con prova feed immutabile e book mutabile non leggibile dal worker. Nessun executor aggiunto al codice di produzione.
- La prima esecuzione completa è terminata prima della correzione handoff: 3.204 test, 3.196 PASS, i soli otto problemi Research storici. È stata necessaria una seconda esecuzione completa sul codice finale, indicata sotto; non è stata eseguita una nuova campagna di benchmark.
- **Runner finale:** 3.205 test in 226,315 s; 3.197 PASS, 2 FAIL e 6 ERROR storici. Identità, classificazioni e cause identiche alla baseline salvata; nessuna nuova regressione..
- `git diff --check`, perimetro, firme originali, hook e hash delle modifiche utente: PASS; soltanto i 17 file elencati inclusi nel singolo commit, con esclusioni esplicite delle modifiche utente..

Gli otto problemi Research rimangono fuori scope: sei ERROR `environment differs from frozen pin` in `test_mexc_book_coverage_runner.py`; due FAIL per mismatch delle regex attese `implementation hash` e `single-attempt` contro lo stesso errore di environment. Il confronto verifica identità, classificazione e cause, non soltanto i conteggi.

## File dell'incremento

1. `integration/integration_files/risk_inputs_builder.py`
2. `integration/integration_files/risk_gate.py`
3. `integration/integration_files/paper_decision_cycle.py`
4. `integration/integration_files/paper_closed_loop.py`
5. `market_data/market_files/mexc_causal_driver.py`
6. `recovery/recovery_files/health_evidence.py`
7. `recovery/recovery_files/fresh_session.py`
8. `recovery/recovery_files/recovery_coordinator.py`
9. `integration/integration_tests/test_risk_inputs_builder.py`
10. `integration/integration_tests/test_risk_gate.py`
11. `integration/integration_tests/test_risk_session_state.py`
12. `recovery/recovery_tests/test_feedback_batch_journal.py`
13. `recovery/recovery_tests/test_recovery_coordinator.py`
14. `recovery/recovery_tests/test_timed_session.py`
15. `recovery/recovery_tests/health_fixture.py`
16. `recovery/recovery_tests/test_health_integration.py`
17. `docs/D1_3_4_HEALTH_INTEGRATION_REPORT.md`

Esclusi e preservati: `market_universe_updated.py`, `run_tests.py`, patch utente in `Claude outputs/`. Nessuna cattura, log runtime, patch non applicata, script temporaneo o API key nel commit. Risk, OMS, Accounting, QuoteEngine, PaperExchange, Clock, journal codec/versioni, source pin CCXT 4.5.78 e Git hooks invariati.

## Limiti e readiness

**Health collegata e verificabile; prima sessione Paper MEXC live non qualificata.** `paper_qualified=False` resta invariato. Le etichette blocker statiche del driver D1.2 non sono un nuovo attestato di readiness dell'integrazione.

I valori `TimedHealthPolicy` sono limiti **espliciti**, senza default operativo. Le fixture usano 1.000 ms di freshness e 1.000.000 ms di skew soltanto per esercitare i domini Clock artificialmente separati già presenti nei test; non sono valori proposti per MEXC e non modificano Risk. Le assunzioni e la provenance del ClockQualification devono essere sostenute da una qualificazione esterna reale: un reference identificativo non è una misura o una garanzia.

La salute del feed riguarda il prefix effettivamente pubblicato e disponibile, con i fault osservati. L'apertura della connessione è osservata al publisher, non una garanzia di connettività istantanea o futura nel worker. Il book CCXT corrente mutabile non è uno snapshot storico as-of; la prova contiene soltanto il top copiato. La provenienza/disponibilità delle altre feature MarketState rimane responsabilità del consumer concreto.

La retention aggiuntiva è un solo frame già bounded dai limiti del decoder/tap, quattro scalari, due token di identità e un booleano; non rientra nel contatore `held_bytes` della sola pending/output FIFO. Il ledger da 10.000 ID resta intenzionale, senza eviction e senza nuovo lifecycle. Owner/journal inspection va limitata dalle sessioni/trial preregistrati già previsti, senza dichiarare ora una durata garantita.

Non è stata eseguita una nuova sessione MEXC, né certificato un P/B o uno skew operativo. Resta da qualificare la composizione live con receive/dequeue/event-loop lag, availability delle feature e carico Recovery; gestione di stop/esposizione e Lifecycle restano separati. Offset Clock, publication delay e latenza one-way non sono confusi. Nessun ordine reale, nessuna strategia nuova e nessuna dichiarazione di edge economico.
