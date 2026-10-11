# STARK — D1.4A / Consumer Integration & Shadow Validation

Baseline: `b57e3062d7506615b45635e757ad8430498e1c7f`, verificata su HEAD, origin/master e GitHub prima delle modifiche. Repository: RFlow02/trading_bot. Prova pubblica locale del 2026-10-11, Python 3.14, Windows, ETH/USDT. Nessuna credenziale privata, ordine reale, PLACE/CANCEL Paper, deploy o avvio D1.4B.

**Esito: composizione Shadow implementata e verificata; D1.4B UNQUALIFIED.** È accettabile il collegamento osservativo nel perimetro breve e senza execution misurato. Le misure non qualificano un contratto temporale operativo per Paper: Clock, publication delay P, budget B, Health, feature ed execution restano esplicitamente UNQUALIFIED.

## Architettura e scelta causale

La review è stata completata prima delle modifiche produttive. MexcCausalDriver verifica i pin originali CCXT, osserva il medesimo client e mantiene l'unico book reducer. Espone CausalFrame originali FIFO bounded e uno slot corrente immutabile BookHealthEvidence, senza storico as-of. MarketState è una copia di valori; il builder normalizzato precedente può prendere il top dal ticker indipendente dal depth che fonda Health. Recovery possiede già gate, lease, genesis, journal, Paper e ciclo Clock: riconciliazione corrente, osservazione reconciled_at, cutoff D, Health, eventuale execution. MexcStreamSupervisor possiede task, client e shutdown. Non occorre un secondo orchestratore.

Quattro test deterministici sulla baseline intatta precedono la scelta (1,385 s; feed/Clock sintetici dichiarati, owner Recovery/Paper/SQLite reali):

| Interleaving | Esito nativo |
| --- | --- |
| Worker: MarketState precedente, nuova proof disponibile prima di D | MARKET_BOOK_OBSERVATION_DIFFERS, terminale |
| Worker: nuova proof pubblicata dopo D | FEED_NOT_AVAILABLE_AT_CUTOFF, HEALTH_VETO recoverable solo nelle condizioni native flat |
| Feed loop: copia e Recovery senza yield | Proof stabile, Health corrente verificato, zero comandi |
| Stesso thread, top da un canale diverso | Mismatch terminale: il solo thread non rende coerenti i canali |

| Alternativa | Latenza, integrità e disponibilità | Decisione |
| --- | --- | --- |
| A: owner sincrono sul feed loop, nessun yield da copia a ritorno | Elimina il superseding concorrente in quel tratto; usa book corrente realmente disponibile. Blocca il loop per la durata del lavoro. Costo genesis basso misurato, crescita checkpoint significativa. Non fornisce snapshot storici. | Scelta minima per questa Shadow senza checkpoint né execution. Nessuna promessa per Paper lunga. |
| B: worker seriale con handoff bounded | Evita di eseguire la riconciliazione sul loop ma la sola coda bounded non preserva la relazione MarketState/proof/D. I due test provocano cause distinte prima/dopo D. Per correggerla servirebbe un ulteriore protocollo autorevole di snapshot, locking o storia autorizzata; i contratti attuali non lo forniscono. | Non implementata. Non sono state misurate latenze produttive di un protocollo B inesistente. |

Riconciliazione originale su checkpoint realmente journalled di cicli flat senza comandi: sette misure per dimensione, perf_counter locale. Feed e Clock sintetici; costi CPU/SQLite effettivamente misurati. Percentili nearest rank; con n=7 p95/p99 coincidono col massimo e non sono stime robuste di una coda.

| Checkpoint / record | p50 ms | p95=p99=max ms |
| --- | ---: | ---: |
| 0 / 1 | 0,6840 | 0,9542 |
| 10 / 41 | 8,1127 | 9,0384 |
| 50 / 201 | 38,5497 | 49,2875 |
| 100 / 401 | 65,5573 | 105,7857 |

Il ciclo completo flat della baseline nel test sincrono costava 29,9719 ms, includendo persistenza e ciclo; non è il costo del nuovo preflight Shadow. A 100 checkpoint anche la sola riconciliazione supera il routing budget ipotizzato di 20 ms. Non si deduce da questo un requisito universale né una garanzia sul budget: manca la misura del percorso Paper finale sotto carico.

## Composizione minima implementata

`MexcStreamSupervisor -> MexcCausalDriver/book nativo -> build_shadow_market -> RecoveryCoordinator.observe_timed_shadow -> preflight nativo condiviso -> ShadowObservation`.

Il metodo osservativo appartiene al Coordinator e alla sessione esistenti. Condivide il preflight di execute_timed e ritorna prima di generare ID, QuoteEngine, OMS, START, scheduling, route, feedback o advance. Impone owner genesis senza effetti, thread del publisher nativo e graph operativo. Anche quote budget nonzero non possono entrare nel ramo execution (test strutturale). Un OBSERVED significa Health nativo verificato; non costituisce un ALLOW Risk per ordini. I dinieghi usano il Risk originale; kill manuale e fault seguono stop/quarantine degli owner originali.

Il builder copia top e profondità dal medesimo book autorevole corrente, con nonce e identità della proof verificati. Non riscrive il raw ticker per farlo coincidere. Top/depth usano l'originale send_time della pubblicazione depth: è un timestamp di pubblicazione, non un event time Paper dimostrato. Non inventa timestamp per il seed REST che può esserne privo. Flow/trades/volatilità provengono dai loop normalizzati già pubblicati; i missing restano None. Una ReceiveClock originale dopo la copia ne copre la disponibilità conservativamente. Non introduce yield fino al ritorno Recovery e non ammette valori temporali oltre la copia/D o l'intervallo exchange condizionale. La normale sostituzione nativa di local_timestamp con il cutoff di valutazione aggiorna solo l'età di valutazione, non i timestamp di origine.

Le CausalFrame sono serializzate con bytes e Decimal esatti e flush prima di pop_event. Sequenza contigua e capacità sono controllate prima di cedere ownership; su storage fault/overflow il driver conserva il suffisso. Nessuna reordering, evizione o dedup alternativa. Alla chiusura il suffisso eventualmente irrisolto viene archiviato come diagnostica raw con il suo stadio nativo, mai promosso a disponibilità causale o prefix Paper. L'audit della prova finale ricalcola raw SHA e prefix con l'algoritmo nativo immutato, verifica le 361 identità trade accettate uniche e la relazione snapshot <= reconciled_at <= D e proof disponibile <= D nelle 817 osservazioni.

Il limite opzionale trade_retention_limit nel loop preesistente controlla entrambe le append prima dell'overflow. Senza opzione il comportamento precedente resta invariato. Nell'entry point è impostato prima del primo yield dei task e trade_events è drenato dopo la conservazione dei frame originali. Il driver conserva la sua dedup; trade_window usa la finestra originale e un cap esplicito. Nessun nuovo thread, storico Health, cache autorevole, state machine o coda illimitata.

Startup usa il supervisor originale; inizializzazione Recovery reale solo quando MarketState è completo. Shutdown usa halt/clean proof originali o manual stop/quarantine su fault, poi cancellazione/await/close nativi. Schema e metodi di riconciliazione, ciclo esecutivo, clean halt e skip Health preesistenti restano identici alla baseline; nessun falso MATCH.

## Perimetro delle prove pubbliche

Entrambe le prove sono acquisizioni distinte e limitate, senza retry o reseed. La prima non viene rimossa o sostituita nelle evidenze. Nessuna suite pesante è stata eseguita contemporaneamente alla prova finale.

Limiti finali: 90 s, ETH/USDT pubblico, polling 25 ms, startup timeout 15 s, HTTP timeout 15 s, un solo snapshot bootstrap, 10.000 frame / 32 MiB di evidenza frame, driver 512 frame / 8 MiB, 10.000 identità/trade normalizzati, righe telemetriche bounded a 3.602, guard loop block 100 ms. Il guard osserva il blocco dopo l'esecuzione e non è un limite preemptive. Nessun capitale effettivo impiegato; 1.000 quote / 0 base sono metadata della genesis locale. Quote budget zero, fee/griglie/latenze owner derivati dalla fixture esplicita: non sono qualificati per trading live. Il file plan contiene tutti gli input, non default economici impliciti.

Parametri condizionali dichiarati prima della prova: quantizzazione 1 ms, server/event skew 50 ms, drift 100 ppm, wall/monotonic tolerance 5 ms, P=1.000 ms, B routing=20 ms / feedback=100 ms, max step=200 ms, expiry margin=10 ms, Health feed age/skew massimo 1.000 ms. ClockQualification scade entro l'orizzonte di 90 s. Il completeness_ref dichiara UNQUALIFIED e non certifica un prefix eseguibile.

1. **Prima prova:** stop FAULT dopo 12.184,3531 ms, TimeoutError nativo durante bootstrap, timeout HTTP 5 s allora esplicito nel runner. Pin e acquisizione Clock verificati, ma nessun book ACTIVE/owner Recovery inizializzato: 158 frame decodificati, uno finalizzato/trasferito e 157 irrisolti alla chiusura. BOOT_SAFE, zero ordini. Questa prima versione non archiviava il suffisso raw a stop: l'integrità completa di quell'acquisizione non è dimostrata. Il log conserva anche l'errore callback upstream successivo all'interruzione. Non è una sessione riuscita né una prova di P.
2. **Prova finale:** stop DURATION_LIMIT dopo 90.025,1918 ms, un solo snapshot ricevuto, ACTIVE, generazione e book lineage 1, zero recovery/reseed, fault e overflow. Snapshot: 5.526,2300 ms, di cui 4.991,5123 ms nel throttler originale. I restanti 534,7177 ms includono HTTP, parsing e scheduling; non sono una misura isolata della latenza HTTP. Questa osservazione spiega perché un timeout totale di 5 s può troncare il bootstrap senza implicare necessariamente rete guasta. Modificato il solo limite dichiarato della nuova prova, non la Health, il throttler o i pin. Nessun retry nascosto.

Il Clock finale ha un solo round trip pubblico misurato di 280,8700 ms. Offset al midpoint circa -200,5 ms è una stima, non una bound operativa né una correzione applicata ai timestamp. Il server endpoint restituisce serverTime; da ciò non deriva una garanzia di skew/event-time/drift: [documentazione MEXC Check Server Time](https://mexcdevelop.github.io/apidocs/spot_v3_en/#check-server-time).

## Risultati Shadow finali

1.818 frame binari ricevuti, decodificati, finalizzati e trasferiti; 648.656 byte raw e 6.293.945 byte di evidenza serializzata. Prefix e raw SHA verificati, sequenza 1..1.818, nessun suffisso pendente alla chiusura. 2.802 righe osservate: 302 BOOTSTRAP, 1.683 FEATURES_INCOMPLETE, 813 OBSERVED e 4 QUALIFICATION_EXPIRING. Quest'ultimo è uno skip Clock nativo, senza chiamata Health, ciclo o effetti.

Tutti i valori seguenti sono misure osservate in ms, nearest rank; non sono bound temporali. Receipt->consumer include bootstrap e acquisizione originale, non exchange->consumer one-way. Receipt->Shadow è l'età della proof corrente: la stessa proof può essere offerta più volte, non sono 817 nuovi frame.

| Misura | n | p50 | p95 | p99 | massimo |
| --- | ---: | ---: | ---: | ---: | ---: |
| Receipt -> consumer, tutto il periodo | 1818 | 23,3723 | 3954,1304 | 7347,5612 | 8245,8223 |
| Receipt -> disponibilità nativa, tutto il periodo | 1818 | 2,3219 | 3930,1498 | 7329,1297 | 8228,6588 |
| Receipt -> disponibilità, receipt dopo ACTIVE osservato | 1643 | 0,2029 | 2,8378 | 3,3782 | 5,1176 |
| Snapshot copiato -> ritorno Shadow | 817 | 0,6820 | 0,9230 | 1,0090 | 21,8943 |
| Receipt della proof -> ritorno Shadow | 817 | 58,5607 | 100,8536 | 156,4444 | 200,1527 |
| Recovery observe complessivo | 817 | 0,6433 | 0,8782 | 0,9631 | 1,1615 |
| Riconciliazione effettiva genesis | 817 | 0,4430 | 0,6227 | 0,7040 | 0,8072 |
| Health effettivamente chiamata | 813 | 0,0240 | 0,0342 | 0,0380 | 0,0922 |
| Event-loop lag rispetto al polling previsto | 2802 | 5,8290 | 9,4606 | 11,7580 | 23,7524 |
| Intervallo reale fra osservazioni consumer | 2801 | 30,8027 | 34,6377 | 36,8519 | 63,8351 |

Il campo aggregato health_ms del summary include anche quattro zeri diagnostici per gli skip senza chiamata; la tabella usa solo le 813 chiamate reali. Primo snapshot->ritorno include anche l'inizializzazione owner e la genesis: il suo massimo 21,8943 ms non è il massimo del solo Recovery observe. Blocco massimo del tratto consumer: 25,520 ms.

Frequenze e contatori, con denominatore dichiarato:

- Nuovi frame: 1.818; intervallo prima/ultima receipt 85,5056364 s; frequenza interarrival osservata (n-1)/intervallo = 21,2501 Hz.
- Pubblicazioni Health book: 766; cambi effettivi del top prezzo/quantità: 109, il 14,2298% delle pubblicazioni. Finestra ACTIVE osservata dal consumer: 77,1792021 s. Rapporti di frequenza indicativi su questa finestra: circa 9,9250 Hz e 1,4123 Hz; i confini del primo polling ACTIVE non coincidono esattamente con quelli del publisher. I conteggi sono misurati; questi rapporti sono stime di frequenza sull'orizzonte osservato, non frequenze garantite.
- Top raw ticker diverso dal book depth: 13/2.500 confronti = 0,52%. È una divergenza tra canali effettiva, non un motivo per allentare Health. Il builder usa il book autorevole dichiarato.
- MARKET_BOOK_OBSERVATION_DIFFERS: 0/813 chiamate Health; FEED_NOT_AVAILABLE_AT_CUTOFF: 0/813. Nei test deterministici entrambe le cause sono prodotte e conservate. Zero occorrenze live non dimostra impossibilità futura né validità di B.
- Completi: 817/2.500 snapshot ACTIVE = 32,68%; incompleti: 1.683, tutti senza volatility_bps e volatility_updated_ms. Atteso warmup del loop originale a 60 campioni, nessun backfill zero. Nessun owner Recovery prima della disponibilità effettiva.
- Backlog peak 174 frame / 57.869 byte; trade_window peak 39; trade_events drenati 361; duplicate trades 0; publication regressions / out-of-order trade timestamps non osservati dai contatori nativi; overflow 0 e suffisso finale 0. Non sono garanzie di assenza su orizzonti diversi.
- Lateness del polling è misurata come event-loop lag e intervallo reale. Lateness dei Paper event rispetto al frontier non misurata: non ci sono admission o advance in questa fase. Non si etichettano i frame raw come eventi Paper validi o LATE.
- Feed ACTIVE fino alla fine, pin nativi verificati, client/task chiusi dal supervisor, owner HALTED con certificato clean originale verificato, journal con la sola SESSION_GENESIS, stato identico alla genesis, zero checkpoint, ordini e risposte. Il ramo Shadow/test impedisce advance, generazione di ID e PLACE/CANCEL; l'audit non inventa un timestamp frontier nella genesis.

Publication-send minus local-receive ha p50=-354 ms, p95=-352 ms, p99=-351 ms e max=-343 ms: è una differenza fra clock diversi, non una latenza one-way negativa. Non viene usata per correggere o retrodatare ricevimenti. Le code bootstrap receipt->disponibilità fino a 8,229 s superano P candidato di 1 s per questo perimetro; i soli 1.643 frame successivi ad ACTIVE non qualificano la bound di completezza exchange->receipt->availability.

## Qualificazione e problemi aperti

| Contratto | Stato per questa prova / D1.4B | Evidenza e limite |
| --- | --- | --- |
| Acquisizione pubblica | Qualificata operativamente solo per la prova finale di 90 s | Pin originali e provenance shared-client, raw/prefix completo, una seed, nessun fault; non vale come qualifica Paper o continuità futura. Prima prova bootstrap non qualificata. |
| Clock | UNQUALIFIED | Originali before/after, controllo di coerenza, scadenza e cutoff rispettati sotto assunzioni. Un campione RTT non prova server/event skew 50 ms, drift 100 ppm o bound clock sull'orizzonte. Nessuna RTT/2 trasformata in autorità. |
| Publication delay P | UNQUALIFIED | Bootstrap supera il candidato. Mancano bound di pubblicazione, trasporto e disponibilità dell'intero prefix, criteri distinti per bootstrap/ACTIVE e l'orizzonte operativo Paper. Code e percentili non provano completezza. |
| Budget B | UNQUALIFIED | Misurato il solo preflight genesis, nessun route/commit/feedback esecutivo. Crescita checkpoint reale significativa. Occorre budget finale sul carico e numero di checkpoint previsti, con margine e comportamento fail-closed. |
| Health | UNQUALIFIED per execution | 813 OK condizionali originali e cause conservate; stessa Health nativa. Dipende dalla Clock non qualificata e da top/timestamp dichiarati. Non rappresenta una valutazione completa Risk/Quote/OMS né un permesso ordini. |
| Feature availability | UNQUALIFIED per Paper | Copia corrente causalmente disponibile prima di D, missing espliciti e warmup effettivo misurato. Non dimostrati cadence, bracket originali dei produttori normalizzati, semantica source/event-time di tutte le feature e disponibilità entro P sotto carico. |
| Execution/economia | UNQUALIFIED | Nessun evento Paper ammesso, fill/queue/fee/griglie e budget di execution non validati. Metadata owner della fixture dichiarati; nessuna assunzione live resa vera da una Shadow senza ordini. |

Passo successivo minimo prima di decidere D1.4B: dichiarare perimetro/horizon e fonti che sostengano le assunzioni Clock e P, inclusa la gestione bootstrap; qualificare feature e timestamp per il consumer Paper; misurare il percorso Paper finale con crescita journal/carico e budget B adeguato, in prove deterministiche senza ordini reali; verificare parametri economici/modello per la sessione supervisionata prevista. Solo allora riesaminare A per quel carico o motivare un protocollo B compatibile. Questo task non avvia tali sessioni e non autorizza la Paper.

## Test, acceptance e integrità del diff

- Prima scelta: quattro race test deterministici su baseline intatta, tutti passati; benchmark checkpoint separato, zero comandi.
- Test permanenti nuovi: 23 passati (9,56 s), incluse race, snapshot corrente/missing/future, no execution con budget nonzero, ordine reconciliation/D, manual stop Health OK, worker rifiutato, prefix bounded, storage write/flush failure, trade retention, plan canonico, lifecycle entrypoint con trasporto controllato e pin fault. I test usano owner e driver reali con Clock/feed fixture esplicitamente sintetici.
- Regressione: 739 passati e 1.003 sottocasi passati (99,93 s): recovery, market_data, causal_clock, risk_gate, closed_loop e failure integration.
- Suite completa sul codice congelato: 3.249 test in 250,025 s, 3.241 passati, 2 FAIL + 6 ERROR Research preesistenti. Identità, cause e traceback confrontati esattamente con D1.3.5; nessuna nuova regressione. Il runner conserva exit 1 per questi problemi; non è dichiarato verde.

I sei ERROR sono `test_campaign_bookkeeping_frozen_stagger_fresh_instances_and_round_one_stop`, `test_failed_trials_retained_without_replacement_exactly_two_rounds`, `test_round_rule_rejects_insufficient_clean_and_empty_closure_denominator`, `test_round_rule_does_not_hide_correctness_in_unaligned_clean_input_trial`, `test_repeated_deep_error_has_precedence_over_coverage_evidence`, `test_smoke_runs_exactly_two_fresh_instances_not_evidence`: tutti `environment differs from frozen pin`. I due FAIL sono `test_source_pins_checked_before_exchange_factory` (atteso implementation hash) e `test_config_rejects_changed_source_and_hidden_snapshot_retries` (atteso single-attempt): medesimo environment differs. Non modificati per mascherare il risultato.

Perimetro finale: fresh_session.py, recovery_coordinator.py, guard opzionale mexc_client.py, nuovo shadow_consumer.py, nuovo entrypoint run_mexc_recovery_shadow.py, nuovi test_shadow_consumer.py e questo report. Hash delle cinque sorgenti produttive verificati identici a quelli della prova finale e della suite. Dopo la suite il diff staged ha rilevato una riga vuota superflua a EOF nel solo nuovo test: rimossa con AST verificato identico, hash prima/dopo registrati e test mirati riconfermati. Nessun codice produttivo è cambiato. Risk, OMS, Accounting, QuoteEngine, fill model, Health/Clock, decoder/driver, source pin, journal/schema e tutti i test preesistenti preservati. I 15 hook e le tre modifiche/file utente originali sono verificati ed esclusi dal commit. Un solo commit dopo acceptance e verifica diff; nessun hook bypassato.

Evidenze complete, fuori dal repository: directory locale `d1_4a` del workspace Stark, con architecture_review.md, baseline_experiment.json/log, targeted/regression XML e log, public_shadow e public_shadow_final (plan/summary/raw/observazioni/journal/certificato), live_analysis.json con hash e verifiche, code_before_full.json, full_runner.log/full_exit.txt, final_audit.json, patch finale e publication_verified.json. Nessuna evidenza raw o journal locale è inserita nel repository.

Entrypoint ripetibile opt-in: `python -B -m research.run_mexc_recovery_shadow --live --plan <piano JSON completo esplicito> --output <nuova directory esterna al repository>`. L'output deve essere nuovo; durata e capacità vengono validate prima dell'I/O pubblico. Perimetro fisso ETH/USDT, nessuna chiave privata e nessuna modalità Paper esecutiva. Non esiste un'opzione che trasformi UNQUALIFIED in READY.
