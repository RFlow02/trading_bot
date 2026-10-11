# D1.3.5 — Lifecycle & Supervised Paper

Repository: `RFlow02/trading_bot`, branch `master`. Baseline verificata locale/remota: `4759fbb9ed68836b1a9495cefe524c33265499fc`.

## Architecture preflight e gap

La review dei contratti effettivi è stata completata prima di modificare il codice. RecoveryCoordinator/Gate hanno già un'autorità fresh privata e uno stato HALTED terminale. `_FreshPaperSession` possiede Paper, OMS, Accounting, dedup, RiskLatch, IDs, guard, lease e journal SQLite. START precede gli effetti; PREPARED precede il route; FEEDBACK precede l'applicazione; il carry degli owner precede il checkpoint. L'avvio rifiuta una precedente quarantena o una sessione priva di certificato clean valido.

Risk valuta il manual kill come trigger nativo incondizionato; HARD_STOP è latched e monotono. OMS gestisce PENDING_NEW, CANCEL e cancel_pending: prima dell'ACK può solo attendere, e un CANCEL inviato non certifica la chiusura. Paper determina realmente fill, partial fill, cancel effective e reject; Accounting applica il feedback con dedup dei fill ID. Clock, Health e MexcCausalDriver verificano disponibilità causale e binding. Nessuno di questi owner deve essere sostituito da una seconda execution.

`halt()` già richiede latch NORMAL, sessione flat, nessun ordine/evento pendente e prove native genesis oppure checkpoint corrente più riconciliazione Paper MATCH. MexcStreamSupervisor già cancella e attende i task, chiude i client e rimuove il listener; MexcCausalDriver segnala gli unresolved receipts alla chiusura. Questi contratti sono riutilizzati, senza modificarli.

Tre gap concreti:

1. I ritorni Clock NO_ADVANCE e QUALIFICATION_EXPIRING precedevano la valutazione del manual kill.
2. Una decisione HARD_STOP già prodotta poteva andare perduta se PREPARED, feedback o checkpoint fallivano prima del ritorno del ciclo.
3. Il marker di quarantena conservava il diniego ma non lo snapshot diagnostico dell'esposizione trattenuta dagli owner.

Non è emerso un blocco che imponga un nuovo modello di execution: l'esito terminale con incertezza esplicita è consentito dal requisito. D1.3.5 non promette il completamento di ogni cancellazione.

## Correzioni minime e contratti

### Manual kill durante gli skip Clock

Senza manual kill, i due skip mantengono comportamento, eventi restituiti e owner invariati. Con manual kill, il nuovo helper privato esegue soltanto una valutazione Risk di diniego: proposte vuote, Health UNAVAILABLE per tutti i segnali, nessun MATCH sostitutivo, latch e baselines reali degli owner. La decisione deve essere HARD_STOP con MANUAL_KILL_SWITCH nel next latch. Il latch nativo è conservato e il Coordinator entra in HALTED/quarantena, senza START, `_cycle`, routing, scheduling o advance Paper.

La qualificazione dell'intervallo exchange può scadere mentre l'osservazione locale originale resta coerente. `qualification.local_ms()` proietta quella stessa osservazione nel dominio locale, indipendentemente dall'expiry exchange. L'helper richiede il ReceiveClock originale validato, coerenza wall/monotonic con l'anchor, assenza di regressione rispetto a latch/guard e snapshot non futuro rispetto al tempo locale. Questo tempo serve esclusivamente a registrare un diniego; non qualifica un ciclo ordinario né permette una cancellazione.

Se l'osservazione locale manca, è incoerente o non soddisfa gli invarianti, l'errore originale arriva al percorso terminale. Il marker registra `manual_stop_requested=True`; il precedente latch resta intatto. Non vengono costruiti timestamp, RiskDecision o latch fittizi. La richiesta non è ignorata: Recovery nega definitivamente ulteriori operazioni anche quando non può produrre una nuova valutazione Risk temporalmente valida.

Gli altri dinieghi preflight e Health restano fail-closed. La rimozione successiva del flag non riapre il Gate e non resetta il latch.

### HARD_STOP e confini di persistenza

Il callback PREPARED trattiene la decisione Risk originale solo se appartiene al risultato tipizzato del ciclo corrente: stesso decision ID, simbolo, tempo e stessa tuple dei comandi preparati. Richiama poi il callback journal esistente. Se closed loop, feedback, carry/checkpoint o verifica finale falliscono, la decisione catturata conserva il next latch HARD_STOP ed è allegata alla stessa eccezione, che viene rilanciata.

Nessun retry, rollback, applicazione alternativa del feedback o checkpoint inventato. Dopo un errore prima dell'applicazione, un fill osservato può essere ancora nel ledger Paper senza essere entrato in Accounting: questa divergenza è incertezza dichiarata in quarantena, non una riconciliazione riuscita. Se il carry è avvenuto prima del fault checkpoint, Accounting e dedup conservano quel carry. Il riavvio dello stesso dominio resta negato.

### Diagnostica persistente dell'esposizione

`quarantine.json` mantiene version, reason, stage e il serializer Risk esistenti; aggiunge dati opzionali: richiesta manuale, SessionSnapshot e presenza di eventi Paper pendenti. Lo snapshot conserva stato serializzato degli owner, ordini Paper e intero ledger delle execution responses, incluse quelle non ancora consegnate. Il marker è diagnostico e non concede autorità di restore, CANCEL o clean halt.

Se lo snapshot fallisce, viene tentato comunque il marker essenziale con `snapshot_unavailable`. Se lo storage del marker fallisce, rimangono HALTED e nessun certificato clean; una directory incompleta è default-deny al successivo avvio. Un crash di processo può lasciare soltanto il journal e una sessione incompleta. Non si garantisce la scrittura della diagnostica quando il disco/processo non la consente.

## Protocollo di shutdown supervisionato

| Condizione | Percorso ed esito |
|---|---|
| A. Sessione flat, coerente, latch NORMAL, nessun effetto pendente | `RecoveryCoordinator.halt()` verifica genesis/checkpoint e riconciliazione nativi, salva il certificato clean e rilascia journal/lease. Un nuovo owner può avviare una nuova sessione distinta verificata. |
| B. OPEN, PENDING_NEW, cancel_pending, feedback irrisolto o inventario residuo | Non dichiarare clean. Finché il Gate è RUNNING e Clock/Health permettono il ciclo ordinario, solo Risk/OMS possono preparare CANCEL. PENDING_NEW attende ACK; cancel_pending attende conferma. Se lo stop non può completare quegli effetti, conservarli in quarantena terminale. `halt()` con residui rifiuta clean con HALT_NOT_CLEAN. |
| C. HARD_STOP, Clock/Health/causal fault, storage fault | Gate HALTED, Paper invalidato, decisione/latch già prodotti e reason conservati, marker tentato, journal/lease chiusi. Nessuna operazione successiva, drain post-HALTED, liquidazione o cancellazione implicita. |

Sequenza per il futuro consumer supervisionato:

1. Serializzare l'accesso all'owner esistente e fermare la richiesta di nuovi cicli quando si decide lo shutdown.
2. Per una sessione già flat e coerente chiamare `halt()`. Se occorre uno stop con ordini, inviare il controllo manuale attraverso il normale ciclo disponibile, con gli input reali e qualificati. Non anticipare conferme.
3. Conservare l'esito effettivo: clean certificate solo se prodotto da Recovery; altrimenti snapshot, latch, reason, pending e quarantena. Non richiamare un ciclo sul Gate HALTED e non creare un nuovo owner per aggirarlo.
4. Sullo stesso event loop del feed, attendere `MexcStreamSupervisor.close()`: cancel/await maintenance e stream task, chiusura dei contesti/client, rimozione del listener. Conservare gli errori di cleanup e gli unresolved receipts del driver; un cleanup riuscito non risolve gli ordini.
5. Conservare directory e prove della sessione. Con pending o inventario, la risoluzione richiede un intervento separato autorizzato; D1.3.5 non lo automatizza.

Nel ciclo timed, la latenza causale può collocare CANCEL_EFFECTIVE oltre il frontier corrente. Il risultato corretto può quindi essere HARD_STOP con cancel_pending e conferma ancora futura: la quarantena preserva tale stato senza far avanzare Paper fuori Clock. Anche ordini tutti chiusi non implicano inventario zero. Un HARD_STOP resta quarantinato anche se il suo ciclo ha confermato tutte le cancellazioni.

## Test e verification gate

I nuovi test usano PaperExchange, OMS, Risk, Accounting e SQLite reali con eventi deterministici. Le fixture feed/supervisor simulano il solo trasporto pubblico; nessun collegamento MEXC live.

| Copertura | Verifica |
|---|---|
| NO_ADVANCE e QUALIFICATION_EXPIRING, flat/ordini OPEN, kill on/off | Otto sottocasi: skip precedente invariato senza kill; con kill HARD_STOP nativo e terminale, nessun effetto ordinario, stato esposizione preservato, restart negato. NO_ADVANCE usa un bound di completezza più restrittivo come fault fixture, senza timestamp sintetici. |
| Exchange qualification scaduta | Solo osservazione locale originale coerente per il diniego; nessun uso dell'intervallo exchange scaduto per execution. |
| Sampler mancante o tempo incoerente | Due sottocasi: richiesta registrata, eccezione/stop terminale, nessun latch nuovo inventato. |
| Feed failure con ordini resting | VETO nativo, nessun emergency cancel/advance, ordini espliciti e quarantena. |
| HARD_STOP timed con CANCEL non confermato | Comandi solo CANCEL dal planner ordinario; cancel_pending e eventi futuri conservati. |
| PENDING_NEW | Nessun falso CANCEL; ACK ancora pendente e stop terminale. |
| Partial fill prima del CANCEL e fill/cancel race | Due sottocasi: un solo fill contabilizzato/deduplicato; CANCEL_CONFIRMED nel partial, CANCEL_REJECTED quando il fill ha già completato; residuo esplicito. |
| Inventario dopo chiusura ordini | Nessun active order, base residua reale; halt rifiuta clean. |
| Fault prima/dopo PREPARED, FEEDBACK e CHECKPOINT | Sei sottocasi: stessa eccezione originale, HARD_STOP conservato, fill ledger non duplicato, carry Accounting/dedup conforme al confine raggiunto, restart negato. |
| Snapshot e scrittura marker falliti | Marker essenziale se possibile; altrimenti terminale e default-deny, mai clean. |
| Shutdown flat | Certificato reale, lease rilasciata, successore distinto verificato. |
| Shutdown supervisor | Task terminati e attesi, client chiuso, stream/listener rimossi, nessun reseed; close idempotente. |

Una prima fixture PENDING_NEW proponeva un cutoff prima del feedback già confermato; il guard l'ha correttamente respinta. La sequenza del nuovo test è stata corretta, senza cambiare il controllo causale di produzione.

1. Preflight e identificazione gap prima dell'implementazione.
2. Mirati: **13 PASS, 18 subtest PASS**, 8,29 s.
3. Regressione Recovery, Risk, OMS, Paper, Accounting, integration Clock/Risk/Paper e driver/supervisor: **1.240 PASS, 985 subtest PASS**, 111,72 s.

La regressione include anche il test preesistente con morte reale di un processo tramite `os._exit` dopo ciascun COMMIT: tail persistente e ripartenza dello stesso dominio negate. Nessun test preesistente è stato adattato al nuovo comportamento.

4. Unica suite completa finale, `python -B run_tests.py`: **3.226 test, 3.218 PASS, 2 FAIL e 6 ERROR Research preesistenti**, 349,619 s. Exit 1 dovuto esclusivamente agli otto problemi storici.
5. Audit del diff e `git diff --check`: **PASS**. Hash del codice identici a quelli acquisiti prima della suite; hook, file utente, test preesistenti e file estranei preservati. Identità, classificazioni, cause e traceback completi degli otto problemi Research coincidono esattamente con il log baseline D1.3.4.2. Nessuna nuova regressione.

### Otto problemi Research storici

Il confronto utilizza il log completo D1.3.4.2 della baseline, confrontando identità, classificazione, causa e traceback completi, non solo il conteggio.

| Test | Esito | Causa |
|---|---|---|
| `test_campaign_bookkeeping_frozen_stagger_fresh_instances_and_round_one_stop` | ERROR | `ValueError: environment differs from frozen pin` |
| `test_failed_trials_retained_without_replacement_exactly_two_rounds` | ERROR | `ValueError: environment differs from frozen pin` |
| `test_round_rule_rejects_insufficient_clean_and_empty_closure_denominator` | ERROR | `ValueError: environment differs from frozen pin` |
| `test_round_rule_does_not_hide_correctness_in_unaligned_clean_input_trial` | ERROR | `ValueError: environment differs from frozen pin` |
| `test_repeated_deep_error_has_precedence_over_coverage_evidence` | ERROR | `ValueError: environment differs from frozen pin` |
| `test_smoke_runs_exactly_two_fresh_instances_not_evidence` | ERROR | `ValueError: environment differs from frozen pin` |
| `test_source_pins_checked_before_exchange_factory` | FAIL | `AssertionError: Regex pattern did not match.`; atteso `implementation hash`, effettivo `environment differs from frozen pin` |
| `test_config_rejects_changed_source_and_hidden_snapshot_retries` | FAIL | `AssertionError: Regex pattern did not match.`; atteso `single-attempt`, effettivo `environment differs from frozen pin` |

I primi sette appartengono a `research/research_tests/test_mexc_book_coverage_runner.py`; l'ultimo a `research/research_tests/test_mexc_reconnect_lifecycle.py`. Source pin e test Research invariati.

## Perimetro e limiti

Quattro file nell'incremento: `recovery/recovery_files/fresh_session.py`, `recovery/recovery_files/recovery_coordinator.py`, nuovo `recovery/recovery_tests/test_lifecycle_supervision.py`, questo documento. Le modifiche ai due owner Recovery sono motivate dai tre gap sopra; firme pubbliche del Coordinator invariate. La sola firma privata quarantine aggiunge diagnostica opzionale.

Nessuna modifica a Risk/soglie, QuoteEngine/strategia, OMS, Accounting, Paper/fill model, Clock, Health, driver/supervisor, source pin CCXT, journal/schema/codec o riconciliazione. Nessun retry, recovery automatico, nuova coda/processo o ottimizzazione. `halt()` e la verifica integrale di riconciliazione restano identici alla baseline. Tutti i test preesistenti restano identici.

I 15 Git hook e i file utente `pair_selection/selector_files/market_universe_updated.py`, `run_tests.py`, `Claude outputs/D1_3_3C_RECOVERY_CLOCK_UNAPPLIED.patch` sono esclusi dall'incremento e verificati per hash. Log, audit e diff sono conservati fuori dal repository. Un solo commit dopo acceptance, con hook ordinari e push su master.

Restano: quarantena conservativa senza drain, nessun restore automatico di una sessione incerta, diagnostica best effort, costo crescente dell'ispezione integrale del journal, un solo slot feed immutabile senza storico as-of e limiti del modello Paper. L'accettazione software non misura latenze operative, qualità di esecuzione reale o risultati economici.

## Readiness checklist D1.4 — gate ancora aperti

Tutte le caselle seguenti richiedono evidenza del prossimo task; i test offline non le chiudono. **D1.4 non avviato; `paper_qualified=False`.** Nessun ordine reale o chiave API privata utilizzati.

- [ ] **Ambiente e perimetro pubblico:** verificare sul runtime effettivo i pin CCXT 4.5.78 e hash/metodi/schema del driver; ETH/USDT nel perimetro causale corrente; solo market data pubblici ed execution Paper. Le incompatibilità di pin vanno riportate, non aggirate.
- [ ] **Piano di sessione:** fissare prima della run durata, budget, capitale Paper, griglie/fee, quote/config immutabili e criteri di stop. Verificare lease esclusiva, percorso sessione persistente, spazio/storage e prove baseline. Non usare i valori delle fixture come qualificazione.
- [ ] **Clock:** acquisire osservazioni originali wall/monotonic e intervallo exchange con anchor verificabile; giustificare quantizzazione, skew server/evento, drift, expiry e tolleranza wall/monotonic. Rifiutare campioni incoerenti o scaduti; nessun timestamp sostitutivo per autorizzare execution.
- [ ] **Health:** motivare `max_feed_age_ms` e `max_exchange_clock_skew_ms` su misure reali; verificare provenienza, top/binding, trasporto, availability a D e riconciliazione nativa. Una prova futura resta indisponibile; nessun MATCH sintetico o fallback a evidenza superseduta.
- [ ] **P — completezza/publication delay:** dimostrare un bound operativo per la pubblicazione delle classi di eventi ammesse al frontier, includendo receive, decode, cache/applicazione e feature publication. Misurare lag, lateness e coverage dei canali; il silenzio del feed non prova completezza. Se P non è giustificabile, non autorizzare advance ordinario.
- [ ] **B — budget e lag del ciclo:** misurare route, COMMIT PREPARED/FEEDBACK, carry/checkpoint, ispezione Recovery e completamento sul worker reale sotto carico. Qualificare routing/feedback budget, expiry margin e max step insieme a P/skew; registrare overruns, lag e skip. La latenza delle fixture non prova questo bound.
- [ ] **Disponibilità feature:** registrare quando ticker, depth, volatilità e trade-derived features diventano realmente disponibili, includendo trasformazioni e pubblicazione. Offrire MarketState immutabile coerente con la prova condivisa a D; nessuna lettura futura da worker mutabili. Lo slot unico può imporre skip se l'evidenza è stata superseduta.
- [ ] **Consumer e sequenza operativa:** collegare il consumer pubblico all'owner Recovery esistente, con accesso seriale e handoff bounded; usare gli eventi ADMIT/DEFER originali e il prefix/binding comune. Verificare late events, duplicate IDs, limiti buffer/overflow e ledger; nessun retiming delle prove o buffer illimitato. Il consumer della prima run non è implementato da questo incremento.
- [ ] **Execution Paper:** dichiarare e verificare latency base più compensazione causale, griglie/fee, saldo e prenotazioni; qualificare cosa è rappresentato da top/trades e cosa manca su profondità, queue position, priorità/intrams ordering e comportamento privato reale. CANCEL_EFFECTIVE oltre frontier può restare pendente. Una simulazione non certifica execution reale.
- [ ] **Shutdown e fault operativi:** predisporre operatore, trigger, raccolta di journal/marker/snapshot/metriche e attesa di supervisor.close. Provare la distinzione clean/pending/hard, errori storage e cleanup, inventario residuo e restart default-deny. Nessun liquidatore o drain post-stop implicito.
- [ ] **Decisione di qualificazione:** valutare evidenze e violazioni contro il piano dichiarato. Un trial di acquisizione può finire UNQUALIFIED; cambiare `paper_qualified` richiede prove sufficienti per tutti i gate, non soltanto una run senza eccezioni. Avviare D1.4 solo nel task dedicato richiesto dall'utente.

**D1.3.5 accettato nel perimetro software verificato:** il manual kill non è ignorato, lo stop resta terminale, CANCEL segue Risk/OMS ordinari, esposizione e incertezza restano esplicite, clean halt richiede prove native, fault restano fail-closed e i contratti precedenti non presentano nuove regressioni. È possibile preparare il prossimo task D1.4, mantenendo aperti i gate operativi sopra e `paper_qualified=False`.
