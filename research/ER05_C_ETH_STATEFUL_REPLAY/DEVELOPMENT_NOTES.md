# ER05-C — Note di sviluppo

Le note riguardano esclusivamente file nuovi di questo package. Nessun modulo produttivo, test esistente, default,
formula o reason code è stato modificato.

- **Scelta del percorso del ciclo.**
  - Il percorso timed completo (`FreshSession`/`RecoveryCoordinator.run_timed_cycle`) richiede il driver live per la
    Health nativa e un journal durevole.
  - Offline non si può fornire una Health OK senza inventarla. Si usa quindi `run_paper_closed_loop_step` senza
    `feedback_clock`, con Health NOT_WIRED/RECORD_ONLY, come nel protocollo B3.
  - La `CycleClock` reale resta l'autorità di frontiera, ammissione (ADMIT/DEFER/LATE) e compensazione di latenza.
  - La regola di completezza di FreshSession (evento offerto ma non disponibile dentro la frontiera → stop) è
    replicata 1:1.
- **Addendum 1, scritto prima di qualsiasi ciclo.**
  - Il protocollo citava `clock_selection.qualification`. Il codice originale installa invece la
    `local_discipline_declaration` (drift locale 100 ppm).
  - Un controllo dei soli timing ha mostrato un drift wall/monotonic fino a −5.8 ms. Con la selection grezza la
    tolleranza fissa di 5 ms sarebbe stata superata a fine sessione.
  - L'istante virtuale di decisione usa la relazione wall/monotonic reale dell'ultima osservazione.
- **Primo run conservato.** Il primo run completo (`stark_evidence/er05c/run_initial_before_check_fields`) precede
  l'aggiunta dei campi diagnostici `admission_check`, `order_arrival_ms` e `order_submitted_ms`. Policy, parametri ed
  esiti (348 cicli, 93 fill, saldi) sono identici; è conservato e non pubblicato come run finale.
- **Correzione di un test nuovo.** `test_unknown_queue_opportunities_never_become_fills` usava come chiave
  (ordine, ms) e falliva sull'ordine `er05c-00000169`. Allo stesso ms esistono due trade distinti:
  - SELL 0.01869 @ 2540.97, al nostro prezzo con coda ignota, quindi solo opportunità;
  - SELL 0.06204 @ 2540.96, che attraversa il prezzo, quindi fill nativo per trade-through.

  Il test ora verifica l'invariante corretto: un trade `unknown_queue` non causa fill, e un fill allo stesso ms deve
  avere un trade *through* distinto. Non è un difetto produttivo. Il log del fallimento è conservato in
  `stark_evidence/er05c/logs/er05c_tests_seed0.log`.
- **Campi non ricostruiti.** Depth notional, volumi 5 s e volatilità del MarketState sono `None`, non zero. Ricostruirli
  richiederebbe un secondo reducer del book. La policy (volatility/sizing config `None`) non li usa; Risk legge solo le
  loro età (volatilità disabilitata da protocollo).
- **Sensibilità di latenza 40/70/30/60.** È post-hoc, non preregistrata, ed è dichiarata come tale nel report.
- **Aggiunta successiva (ER05-D1).** `replay.run()` accetta un override opzionale delle fee (`fees=` / `--fees`), usato
  per il replay a maker fee zero di ER05-D1. Con il default la traccia ER05-C pubblicata si riproduce byte per byte
  (`461cee69…` / `1a38781e…`, verificato in `ER05_D1_ZERO_FEE_PROJECTED_RISK/results/DETERMINISM.json`).
- **Aggiunte successive (ER05-D3).**
  - Con `projected_inventory_guard=False` il replay usa l'entry point research-only
    `run_historical_unguarded_paper_closed_loop_step`, perché la guardia non ha più un opt-out pubblico.
  - `run()` accetta un `place_arrival_policy` opzionale. Quando è passato, l'header lo registra e ogni PLACE_ARRIVAL
    riporta la valutazione Paper.
  - `summarize()` conta l'esito `REJECTED`.
  - Senza argomenti le tracce C, D1 e D2 si riproducono byte per byte
    (`ER05_D3_MAKER_ARRIVAL_QUALIFICATION/results/DETERMINISM.json`).
