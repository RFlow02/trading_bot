# ER05-D2 — Matrice degli invarianti

| Invariante | Esito | Evidenza / perimetro |
|---|---|---|
| Tre BID, batch oltre cap, trim/drop prima degli ID | PASS | Test grid/maximal; ciclo reale 69; proposte originali nell'audit |
| Ratio strategico, hard ratio Risk enabled, notional | PASS | Algebra, enumerazione su griglia, adapter con hard ratio .15 e N=100; replay .9/N=900 |
| Fee, prezzo limite, totale distinto da disponibile | PASS | Oracoli Fraction, coerenza funding, entrambi i regimi nativi |
| Floor, tick, minimum amount e actual notional | PASS | Off-grid rifiutato, floor sempre, ordine sotto minimo scartato; roundtrip/precisione Paper |
| Cash iniziale insufficiente, nessun saldo negativo | PASS | Gate funding integrale originario; controlli per ogni ciclo e oracle finale |
| Nessuna ASK scoperta | PASS | Funding ASK invariato; regressioni e snapshot per ogni ciclo |
| Partial/pending arrival/cancel-pending/current CANCEL | PASS | Residui esatti, snapshot, REPLACE due fasi; fixture B cancel race e replay carried |
| Nessun doppio conteggio residente / replacement | PASS | REPLACE prepara solo CANCEL; nuova quantità soltanto dopo terminale; verifica indipendente delle proiezioni native |
| Nessuna release prima di feedback, fill unici | PASS | B riciclo/race riusati col default protetto; capital_check; tutti gli ID fill unici; oracle cash/base/fee |
| KEEP/ASK/CANCEL non alterati dal guard | PASS | Test resident breach e nonbinding; budget legacy/SideGate regressioni |
| Resident breach: niente nuovi BUY, nessun fake cancel | PASS | Caso sintetico; diagnosi esplicita. Non osservato nei due replay protetti |
| Mark mancante, equity nulla, equality, input invalidi | PASS | DTO/guard edge tests; equality entro limite senza capacità BUY |
| Unica tupla attiva / stesso mark/capitale Risk | PASS | Sonda una lettura nei veri closed loop con/senza Risk; validazione mismatch prima degli effetti |
| Causalità/frontiera/volume/lifecycle | PASS | Percorso C nativo invariato, 348 cicli per regime; regressioni esistenti e fixture B |
| Default protetto Simulation/Recovery e baseline esplicita | PASS | Chiamanti ispezionati, regressioni eseguite, D2 True e C False; nessun opt-out implicito nei runner produttivi |
| Riproduzione baseline C/D1 e determinismo cross-process | PASS | Canonical byte equality, entrambe fee e seed 0/12345; DETERMINISM.json |
| Diagnostiche crossed/UNKNOWN conservate | PASS | 6 crossed, 9 relativi fill, 9 unknown_queue per ciascuna traiettoria; matcher sorgente immutato |
| Compatibilità degli assert frozen firma Paper/delegate Recovery / argomenti snapshot | FAIL | Quattro test esistenti falliscono; nessuna modifica/skip. Revisione frozen necessaria |
| Suite globale verde | FAIL | Otto problemi storici più quattro nuovi FAIL frozen; dettagli e traceback in TEST_RESULTS |
| Garanzia maker all'arrivo / FIFO reale / fill venue | NOT_EVALUABLE | Il modello conserva casi non certificabili; nessun private execution feed, post-only o L3 |
| Bound su mark/fee futuri, multi-simbolo, edge economico | NOT_EVALUABLE | Fuori dalle ipotesi/compito; nessun tuning o nuova architettura |
| Migrazione/resume di vecchi trial source-pinned | NOT_EVALUABLE | Pin e Recovery invariati; non si autorizza automaticamente il resume con codice modificato |
