# D1.3.3 — Minimal Clock Integration

Baseline: `188c72d0ea944a307b6b58e4997de02f44818c21`, `master`. **Incremento non-frozen limitato a F1/F2; integrazione B/Recovery BLOCKED al primo confine frozen.** Autorizzata la consegna con un unico commit e push tramite l'hook esistente, subordinata all'assenza di nuove regressioni; acceptance architetturale successiva, non dichiarata da questo report. Il modello D1.3.2 resta feed/book sul loop e un worker seriale proprietario degli owner; nessuna campagna o benchmark ripetuto.

## File e minimo contratto

Tre aggiunte nel repository, nessun file esistente modificato da questa fase:

- [integration/integration_files/causal_clock.py](C:/Users/flavi/Documents/Python/Progetti/trading_bot/integration/integration_files/causal_clock.py): `ClockQualification` e `CycleClock`.
- [integration/integration_tests/test_causal_clock.py](C:/Users/flavi/Documents/Python/Progetti/trading_bot/integration/integration_tests/test_causal_clock.py): quindici test avversariali, parametrizzati con subtest e le fixture comuni esistenti; sei nuovi test mirati F1/F2.
- [docs/D1_3_3_MINIMAL_CLOCK_INTEGRATION.md](C:/Users/flavi/Documents/Python/Progetti/trading_bot/docs/D1_3_3_MINIMAL_CLOCK_INTEGRATION.md): questo report.

| Componente | Invariante e consumatore concreto previsto | Perché il codice precedente non basta |
|---|---|---|
| ClockQualification, immutabile | Bound condizionali outward e anchor locale fisso; usato da CycleClock nel worker | ClockSample conserva osservazioni e stime diagnostiche, senza skew di dominio/drift/scadenza accettati |
| CycleClock, contesto privato di un ciclo | Availability/cutoff/frontier, compensazione, gates routing/feedback; consumato dalle due funzioni Integration nella patch proposta e dal futuro owner Recovery | Le funzioni esistenti accettano il timestamp locale FEEDBACK prima di advance e non osservano i budget effettivi |

Riutilizzati `ClockSample`, `ReceiveClock`, `clock_anomalies`, `PaperLatencyConfig` e il LocalTimeGuard esistente. Nessun nuovo DTO temporale generico, thread, coordinatore, buffer di eventi o lifecycle di sessione. CycleClock resta nel worker; qualificazione/campioni sono immutabili. Non è implementato il consumer live.

La qualificazione richiede valori espliciti per quantizzazione, skew server/event clock, drift ppm, scadenza, tolleranza wall/monotonic e riferimento alle assunzioni accettate. Nessun default ricavato dai percentili. Il riferimento è **metadato, non prova di autorizzazione**: il futuro owner deve costruire il contesto da un profilo accettato; un DTO costruito dal chiamante non abilita i gate. Il modello assume server timestamp prodotto dentro la richiesta/risposta e validità delle assunzioni di skew/drift. Nessuna qualificazione MEXC acquisita o inventata in questa fase.

In ms, con arrotondamenti outward mediante soli integer:

```text
L(m) = T − q − skew + (1−rho)·(m−m_response)
U(m) = T + q + skew + (1+rho)·(m−m_request)
F_previous < F_target <= floor(L(D)) − P
Delta = max(0, ceil(U(D+B)) − F_previous)
effective_latency_i = configured_latency_i + Delta
```

P/completeness reference sono separati dalla qualificazione Clock. I quattro ritardi ricevono lo stesso Delta una sola volta; binding del ciclo rifiuta latenza base/non compensata o compensata due volte. Nessuna compensazione al routing dinamico o tuning di fill/P&L.

La deadline routing è monotonic D+B; la deadline FEEDBACK è distinta e coperta dalla scadenza Clock. Il provider misura PRE_ROUTE dopo il callback PREPARED, PRE_ADVANCE dopo routing, osservazione FEEDBACK e completion dopo carry/checkpoint. PRE_ROUTE/PRE_ADVANCE usano il budget routing; advance, FEEDBACK e checkpoint non gonfiano Delta. Nessun polling: campioni soltanto ai confini. Costi e memoria del contesto sono costanti nel numero degli eventi.

## Invarianti effettivamente dimostrati

| Verifica | Esito e perimetro |
|---|---|
| Bound outward, non RTT/2; mancanza/expiry/skew/drift invalidi | PASS nei nuovi test; modello condizionale esplicito, non garanzia exchange |
| Receive distinto da availability; niente input oltre D | PASS; ADMIT richiede fine del bracket availability <= inizio del cutoff, oltre alla coerenza wall/mono; altrimenti DEFER |
| Wall/monotonic regression, sampler failure | PASS; contesto invalidato senza reset/fallback; eccezione originale propagata |
| ADMIT / DEFER futuro o indisponibile / LATE terminale <=F_previous | PASS nei test F1; dedup/identità restano nel driver D1.2, non duplicati qui |
| Compensazione una volta e domini locale/Paper distinti | PASS: fixture con D locale 1.000.070 ms, frontier Paper 980→1.010, osservazione locale 1.000.100; nessuna uguaglianza implicita |
| Budget PRE_ADVANCE e deadline completion distinti | PASS dei gates isolati; il contesto non invoca Paper, journal o Accounting |
| Nessun fill prima di PLACE_ARRIVAL | PASS nel PaperExchange esistente, inclusi `test_advance_before_arrival_changes_only_clock` e `test_apply_fill_rejects_order_before_arrival` |
| FEEDBACK effettivamente dopo advance / prima journal sul nuovo percorso | BLOCKED: patch frozen non applicata; ordine dei metodi unit-test non è prova dell'integrazione reale |
| Fallimento del nuovo PRE_ADVANCE impedisce advance/fill reali | BLOCKED nel percorso integrato; refusal isolata PASS, test sulla funzione proposta ancora necessari |
| Restore/journal live con O osservato anziché deadline START | BLOCKED: schema e owner frozen attuali prelegano FEEDBACK in START |
| Restore/journal legacy, errori COMMIT e firme frozen attuali | PASS nelle suite pertinenti, preservate; non certificano il nuovo profilo live |
| Book mutabile as-of e prefisso end-to-end immutabile | BLOCKED al consumer futuro; questo modulo non trasferisce né proietta il book e non può attestarne uno storico |

Nella verifica iniziale era già stato corretto un difetto non-frozen: receive e availability potevano essere coerenti fra loro ma discordanti con l'anchor/cutoff. Controesempio conservato esternamente; confronto availability→D e subtest mantenuti. La chiusura F1/F2 seguente non cambia alcuna policy frozen.

## Chiusura mirata F1 e F2

`require_paper_event` opera soltanto su eventi nuovi, dopo il dedup del proprietario esistente. Restituisce il risultato semplice e tipizzato `Literal["ADMIT", "DEFER"]`; LATE rimane un'eccezione `ValueError` con motivo esplicito `LATE`, che invalida terminalmente il contesto e impedisce ogni gate successivo. Nessuna nuova classe o gerarchia.

| Esito | Condizione | Obbligo del consumer futuro |
|---|---|---|
| ADMIT | Clock coerenti, availability.after <= D.before, F_previous < t_e <= F_target | Utilizzabile esclusivamente nel ciclo di questo cutoff |
| DEFER | t_e > F_previous e availability non ancora dimostrata al cutoff, oppure t_e > F_target | Non usare nel ciclo corrente; conservare identità, ordine e ownership nel percorso bounded esistente e rivalutare sul cutoff/frontier effettivi successivi |
| LATE | Evento nuovo con t_e <= F_previous, anche se non disponibile al vecchio cutoff | Eccezione terminale; nessuna riapertura del prefisso, reset o retry del contesto |

Un evento futuro ricevuto normalmente prima o dopo D può essere DEFER senza invalidare il ciclo. Un bracket availability che oltrepassa anche di 1 ns il cutoff è DEFER, non un'ammissione approssimata. Il cutoff del contesto resta fisso anche quando il worker prosegue: non si ammette retroattivamente. Se la frontier pertinente è ancora aperta, lo stesso fatto temporale può essere ADMIT a un cutoff successivo; se è stata chiusa, il nuovo evento è LATE.

Le validazioni di tipo e receive→availability restano fail-closed anche per DEFER. Per availability successiva e non sovrapposta a D si verifica la coerenza D→availability; un bracket sovrapposto non viene confrontato come una sequenza regressiva. `require_available` resta il gate stretto degli input già selezionati per la decisione: la sua indisponibilità è ancora un errore del chiamante, non viene convertita in utilizzo futuro.

DEFER non trattiene né trasferisce eventi nel modulo Clock e non alloca una FIFO. D1.2 dispone già del budget bounded pending/output; `pop_event()` trasferisce ownership e richiede al consumer un retention bound. Questo incremento definisce solo il risultato per quel percorso: non implementa la conservazione nel consumer live, non garantisce l'assenza di overflow e non introduce un secondo owner della frontier. L'integrazione del consumer e la relativa verifica restano BLOCKED; nessun nuovo buffering è necessario per questa correzione di contratto.

Due test F1 coprono i confini ADMIT, il normale evento futuro DEFER durante routing/feedback/completion, l'ammissione soltanto su una frontier successiva, indisponibilità/bracket al cutoff, mancata retrodatazione e LATE dopo chiusura. Il test preesistente LATE è aggiornato alla policy richiesta; il futuro non è più incluso fra gli errori terminali. Conservati i rifiuti dei Clock incoerenti anche sul ramo DEFER.

Quattro test F2, con le fixture esistenti:

1. Wall osservato spostato di 2 ms entro una tolleranza esplicita non nulla, proiezione dell'anchor distinta e campione originale conservato; LocalTimeGuard riceve la proiezione.
2. Deadline feedback uguale o successiva alla deadline routing: PASS, anche al confine esatto; feedback deadline inferiore di 1 ns: rifiuto.
3. PRE_ADVANCE senza PRE_ROUTE: rifiuto terminale prima del sampler, nessun route-end prodotto.
4. Completion prima dell'osservazione FEEDBACK: rifiuto terminale prima del sampler, nessun feedback prodotto.

Nessuna modifica alle formule, compensazione, firme frozen, owner o policy Recovery/Health; nessuna nuova mutation campaign o benchmark.

## Patch frozen esatte, NON APPLICATE

Si applica il punto 7 della richiesta: «Se il funzionamento minimo non può essere realizzato senza una patch frozen, fermati a quel confine senza inventare workaround».

La proposta completa **del primo confine Integration B**, separata per file e combinata, è esterna al repository:

- [paper_closed_loop_UNAPPLIED.patch](C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/d1_3_3/paper_closed_loop_UNAPPLIED.patch).
- [paper_feedback_cycle_UNAPPLIED.patch](C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/d1_3_3/paper_feedback_cycle_UNAPPLIED.patch).
- [D1_3_3_FROZEN_INTEGRATION_B_UNAPPLIED.patch](C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/d1_3_3/D1_3_3_FROZEN_INTEGRATION_B_UNAPPLIED.patch).

`paper_closed_loop.py`: `feedback_processed_at_ms` resta obbligatorio nella stessa posizione, annotazione `int | None`; unico nuovo parametro keyword-only `feedback_clock: CycleClock | None = None`. Provider presente richiede None, binding di D/frontier/latency prima degli effetti; wrapper del callback esistente controlla PRE_ROUTE **dopo** PREPARED/COMMIT; inoltro al feedback.

`paper_feedback_cycle.py`: stesso cambiamento per `local_processed_at_ms`, più keyword-only `feedback_clock=None`. PRE_ADVANCE dopo routing e prima di advance; campione reale dopo advance, poi LocalTimeGuard, journal, remap/applicazione. Errore PRE_ADVANCE invalida Paper e impedisce advance; errore dopo advance conserva il confine fail-stop esistente, senza rollback/retry. Callback FEEDBACK originale riceve l'osservazione, non una deadline.

Integer senza provider mantiene la semantica legacy, incluso guard prima di advance. None senza provider è rifiutato prima degli effetti. Nessun parametro Health, nuovo owner o flag operativo. AST verifica prefisso posizionale, obbligatorietà/default legacy e keyword-only nuovo. `git apply --check --whitespace=error` PASS; patch non applicata né eseguita. Questo controllo **non** prova i test funzionali del ramo proposto.

Dopo autorizzazione, test minimi del diff: call binding legacy e guard delle firme; None senza provider/provider più integer prima degli effetti; spy sull'ordine PREPARED→PRE_ROUTE→routing→PRE_ADVANCE→advance→osservazione→guard→journal→remap; budget/regressione PRE_ADVANCE senza advance/fill; clock/guard/FEEDBACK COMMIT failure dopo advance senza applicazione successiva. Il guard di firma in `test_feedback_batch_journal.py` deve accettare il nuovo keyword-only preservando il prefisso, non essere eliminato. Nessun callback caller-supplied aggiunto al Coordinator.

**La patch a due file non è l'intera integrazione Recovery/live.** Al confine imposto si fermano anche le modifiche ai cinque moduli successivi: `recovery_coordinator.py`, `fresh_session.py`, `state_bridge.py`, `history_inspection.py`, `feedback_batch_journal.py`. Restano invariati e BLOCKED: costruzione privata del contesto da fonte/profilo posseduti, START con D/deadline senza O futuro, FEEDBACK versionato con O/route-end/campioni, restore dal fatto osservato, tail senza FEEDBACK con O=None, completion dopo checkpoint e quarantena. Nessuna patch parziale/stub o workaround applicato a questi moduli. Non vengono presentati come implementati o coperti dal diff Integration.

Health e lifecycle rimangono fuori scope. Il prossimo incremento dovrà fornire Health al gate esistente e preservare l'arresto/quarantena con esposizione; questa fase non apre né aggira quei canali.

## Test e stato conclusivo

Test specifici Clock: **15/15 PASS**. Suite pertinente finale: **199 PASS +234 subtest**, zero errori/failure/skip, 19,39 s. Comprende Clock nuovo, feedback Integration, SimulatedClock/PaperExchange/adapter, feedback journal, state bridge, history inspection e supervised session. Rispetto alla precedente D1.3.3 non-frozen: +6 test, due F1 e quattro F2, con le fixture esistenti.

**Runner completo finale unico: FAIL**, 3167 test in 218.716 s: **3159 PASS, 2 FAIL, 6 ERROR**. Baseline D1.2: 3152 test, 3144 PASS, 2 FAIL, 6 ERROR. Precedente D1.3.3 non-frozen: 3161 test, 3153 PASS, 2 FAIL, 6 ERROR. Identità, classificazione e cause degli otto negativi coincidono esattamente con entrambi i log salvati: `environment differs from frozen pin` nelle suite Research, con mismatch della regex attesa nei due FAIL. Tutti i 15 test Clock passano; nessuna regressione nuova rilevata. Nessun test indebolito o skippato. Confronto nominativo completo in `runner_comparison.json`.

| Problema Research preesistente, invariato | Esito |
|---|---|
| test_campaign_bookkeeping_frozen_stagger_fresh_instances_and_round_one_stop | ERROR |
| test_failed_trials_retained_without_replacement_exactly_two_rounds | ERROR |
| test_round_rule_rejects_insufficient_clean_and_empty_closure_denominator | ERROR |
| test_round_rule_does_not_hide_correctness_in_unaligned_clean_input_trial | ERROR |
| test_repeated_deep_error_has_precedence_over_coverage_evidence | ERROR |
| test_smoke_runs_exactly_two_fresh_instances_not_evidence | ERROR |
| test_source_pins_checked_before_exchange_factory | FAIL |
| test_config_rejects_changed_source_and_hidden_snapshot_retries | FAIL |

Audit precedente allo staging: **440 file preesistenti, HEAD, indice, Git hooks e le due modifiche utente invariati**; aggiunte non-frozen solo i tre file sopra. L'autorizzazione finale permette lo staging e un unico commit D1.3.3 di queste tre aggiunte, seguito dal push su master tramite l'hook esistente, senza bypass. Le due modifiche utente restano escluse. `paper_qualified=False`; nessuna cattura, patch frozen o log nel repository. `git diff --check`, controllo integrale del whitespace delle aggiunte e controllo della patch finale: PASS (solo warning LF→CRLF sul run_tests.py utente). Nessun ordine reale/Paper live-data o credenziale. L'audit dopo il push è salvato esternamente, con SHA e confronto master remoto, senza un secondo commit.

Report, diff non-frozen finale completo, diff incrementale F1/F2, log/XML, confronto nominativo del runner e audit sono esterni al repository, in `C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/d1_3_3_final/`. Le patch frozen precedenti rimangono nella directory esterna `d1_3_3/`, invariate e non applicate.

**Stato di consegna:** verifica tecnica F1/F2 separata dall'acceptance architetturale, che resta alla successiva review ChatGPT del commit autorizzato. Nessuna autorizzazione frozen, nessuna applicazione di Integration B e nessun avvio di D1.3.4. Il percorso Recovery live resta BLOCKED; D1.3.3 non dichiara Clock MEXC qualificato o Paper end-to-end operativo.
