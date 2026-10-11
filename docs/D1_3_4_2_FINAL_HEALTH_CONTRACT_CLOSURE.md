# D1.3.4.2 — Final Health Contract Closure

Repository: `RFlow02/trading_bot`, branch `master`. Baseline: `d7c96c60f6f4cfe2743325f0c8153c56da156ef3`.

## Contratto verificato e motivazione

D1.3.4 richiede un top immutabile coerente con il MarketState; D1.3.4.1 consente uno skip esclusivamente in assenza di violazioni di binding/provenienza o coerenza temporale. La motivazione è stata documentata prima della correzione e verificata sul percorso effettivo degli adapter, del preflight e del Coordinator.

`stream_health()` verifica provenienza, stato qualificato, coerenza receive/availability, disponibilità a D e freshness prima di confrontare il top. `MARKET_BOOK_OBSERVATION_DIFFERS` identifica quindi una prova disponibile al cutoff che non coincide con lo snapshot offerto. È una violazione del binding, non una prova futura semplicemente indisponibile.

Sulla baseline, `_can_skip_health_veto()` ometteva questa causa dalle esclusioni. Con sessione vuota, latch NORMAL e riconciliazione corrente OK, il VETO nativo poteva diventare `HEALTH_VETO` recuperabile. Il difetto riguardava il downgrade del fault; Risk non produceva un ALLOW indebito.

## Correzione minima ed esiti

Il guard esistente esclude ora anche `MARKET_BOOK_OBSERVATION_DIFFERS`. Nessuna modifica ad adapter, precedenza dei controlli temporali, policy/soglie Risk o state machine del latch.

| Condizione | Esito verificato |
|---|---|
| Top diverso, prova disponibile prima di D o esattamente a D | Health BAD; Risk nativo VETO_NEW_ORDERS / STREAM_FAILURE; errore terminale, Coordinator HALTED e quarantena |
| Nuovo snapshot pubblicato dopo D | FEED_NOT_AVAILABLE_AT_CUTOFF, nessun uso futuro; skip ancora possibile soltanto con tutti gli invarianti D1.3.4.1 |
| Snapshot coerente e temporalmente disponibile | Normale Health OK e valutazione/autorizzazione Risk |
| HARD_STOP nel percorso Health | Nessun downgrade; decisione e next latch nativi preservati |
| Binding/Clock/eventi causali invalidi, sorgente terminale, owner diversi, Recovery UNRESOLVED o errore storage | Percorsi terminali esistenti conservati |

Il nuovo test parametrizzato copre bid/ask price e bid/ask quantity, ciascuno con disponibilità prima di D e sul confine inclusivo: otto casi. Prima della correzione tutti e otto fallivano perché non veniva sollevato l'errore terminale; dopo la correzione passano.

Il test verifica la decisione Risk effettiva e gli input Health, nessuno skip o ingresso in `_cycle`, journal invariato, nessun START, scheduling, routing o advance. MarketState ed evidenza feed restano invariati. Tutto lo stato serializzato degli owner resta invariato salvo il carry del next latch nativo già previsto dal percorso terminale. Quarantena invalida Paper, senza cancellazioni sintetiche; non viene prodotto un clean-halt certificate.

`quarantine.json` conserva reason `CYCLE_FAILED`, stage `PREFLIGHT` e l'intera diagnostica Risk prodotta dal serializer esistente `_risk()`, verificata contro la decisione originale. La causa Health resta negli input dell'eccezione. Nessuna estensione al marker, journal SQLite, codec o schema.

Il test concorrente deterministico preesistente resta identico: barrier fissano D=100 prima della pubblicazione a 101; lo skip conserva l'intera stessa tuple degli eventi ADMIT/DEFER, senza mutazioni degli owner, START o advance. A D=300 la nuova evidenza coerente è disponibile e il ciclo normale gestisce gli eventi riproposti. Nessun fallback alla prova superseduta, nessuna autorizzazione retroattiva.

## Verification gate

1. Review statica e decisione contrattuale prima dell'intervento.
2. Riproduzione sulla baseline: un nuovo metodo, otto subtest FAIL attesi; nessuna eccezione terminale.
3. Correzione minima; lo stesso metodo e gli otto casi passano.
4. Regressione Health, Risk Integration, Clock, Recovery/continuità/riconciliazione/autorizzazione e Risk engine: **289 PASS, 367 subtest PASS**, 35,56 s.
5. Unica suite completa finale, `python -B run_tests.py`: **3.213 test, 3.205 PASS, 2 FAIL e 6 ERROR Research preesistenti**, 240,835 s; exit 1 dovuto esclusivamente agli otto problemi noti.
6. `git diff --check` e audit del perimetro: **PASS**. Codice finale identico agli hash acquisiti prima della suite; nessuna nuova regressione. Identità, classificazioni, cause e traceback completi degli otto problemi coincidono esattamente con entrambe le evidenze baseline.

Il runner locale `run_tests.py` è preservato; la sua modifica utente è soltanto una trailing comma, con AST identico al runner committed. I test live restano opt-in.

### Problemi Research preesistenti

I due moduli coinvolti sono stati rieseguiti sulla baseline ancora invariata: 52 test, 44 PASS, 2 FAIL e 6 ERROR. Il confronto finale verifica identità, classificazione, cause esatte e traceback completi contro questa esecuzione e il log completo D1.3.4.1 conservato.

| Test | Classificazione | Causa esatta |
|---|---|---|
| `test_campaign_bookkeeping_frozen_stagger_fresh_instances_and_round_one_stop` | ERROR | `ValueError: environment differs from frozen pin` |
| `test_failed_trials_retained_without_replacement_exactly_two_rounds` | ERROR | `ValueError: environment differs from frozen pin` |
| `test_round_rule_rejects_insufficient_clean_and_empty_closure_denominator` | ERROR | `ValueError: environment differs from frozen pin` |
| `test_round_rule_does_not_hide_correctness_in_unaligned_clean_input_trial` | ERROR | `ValueError: environment differs from frozen pin` |
| `test_repeated_deep_error_has_precedence_over_coverage_evidence` | ERROR | `ValueError: environment differs from frozen pin` |
| `test_smoke_runs_exactly_two_fresh_instances_not_evidence` | ERROR | `ValueError: environment differs from frozen pin` |
| `test_source_pins_checked_before_exchange_factory` | FAIL | `AssertionError: Regex pattern did not match.`; expected `implementation hash`, actual `environment differs from frozen pin` |
| `test_config_rejects_changed_source_and_hidden_snapshot_retries` | FAIL | `AssertionError: Regex pattern did not match.`; expected `single-attempt`, actual `environment differs from frozen pin` |

I primi sette appartengono a `research/research_tests/test_mexc_book_coverage_runner.py`; l'ultimo a `research/research_tests/test_mexc_reconnect_lifecycle.py`. Nessun test o source pin modificato per correggerli.

## Perimetro

Tre file nell'incremento:

1. `recovery/recovery_files/fresh_session.py`: esclusione nel guard e chiarimento della docstring.
2. `recovery/recovery_tests/test_health_integration.py`: un metodo nuovo, nessun metodo preesistente alterato.
3. `docs/D1_3_4_2_FINAL_HEALTH_CONTRACT_CLOSURE.md`: questo report, inclusi i requisiti D1.3.5.

Hash di tutti i file tracked estranei, dei tre file utente modificati/untracked e dei 15 hook confrontati prima e dopo. Esclusi dal commit: `market_universe_updated.py`, `run_tests.py`, patch non applicata in `Claude outputs/`. Log, audit e diff sono salvati fuori dal repository. Riconciliazione nativa invariata, senza cache, ottimizzazioni o MATCH inventati. Risk, OMS, Accounting, QuoteEngine, PaperExchange, Clock, journal/schema/codec e source pin CCXT invariati.

## Requisito obbligatorio trasferito a D1.3.5

Criticità Clock/manual kill switch **confermata staticamente, non corretta in D1.3.4.2**. In `execute_timed()` i ritorni `QUALIFICATION_EXPIRING` e `NO_ADVANCE` precedono ogni valutazione Risk. `validate_risk_mode()` e `ControlInputs.__post_init__()` validano gli input ma non valutano la richiesta `manual_kill_switch=True`. Il Coordinator restituisce uno skip senza applicare una decisione HARD_STOP. La criticità può quindi lasciare il controllo manuale non valutato durante gli skip Clock.

Acceptance criteria obbligatori per D1.3.5 — Lifecycle & Supervised Paper:

- Il manual kill switch non deve essere ignorato da `NO_ADVANCE`, `QUALIFICATION_EXPIRING` o altri skip Clock.
- HARD_STOP deve conservare la semantica latched; uno skip o la successiva rimozione del flag non può azzerarlo.
- Eventuali ordini attivi e cancellazioni pendenti devono essere gestiti soltanto tramite percorsi già autorizzati.
- Nessun bypass di Recovery.
- Nessuna cancellazione, falsa riconciliazione MATCH o clean halt impliciti.
- La correzione successiva deve avere test deterministici di entrambi gli skip con kill switch, persistenza del latch e presenza di ordini/cancel pending, verificando i confini sopra.

Questo requisito è un gate del prossimo incremento prima di qualificare Supervised Paper; non anticipa la progettazione completa del Lifecycle.

## Limiti noti e readiness

Restano i limiti dichiarati: un solo slot immutabile senza storico as-of, stop conservativo con owner/effetti trattenuti, assenza di retry automatico, costo crescente della verifica integrale del journal, necessità di qualificare limiti Health, P/B/skew, feature availability e lag sotto carico su evidenze reali. Gli otto problemi Research sono preesistenti e fuori dal perimetro Health.

**D1.3.4 chiuso sul piano del contratto software Health: la violazione confermata è corretta e non risultano violazioni irrisolte nel perimetro verificato.** La readiness consente di procedere all'implementazione D1.3.5 con il requisito Clock/kill switch esplicitamente obbligatorio; non qualifica sessioni Paper live o production readiness. `paper_qualified=False` resta invariato. Nessun Lifecycle, sessione Paper live, ordine reale, D1.4 o nuova direzione di progetto avviati.
