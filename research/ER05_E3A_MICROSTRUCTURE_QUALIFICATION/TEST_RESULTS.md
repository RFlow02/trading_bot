# Test ER05-E3A

## Fixture nuove

- Seed 0: 29/29 PASS, 3,37 s.
- Seed 12345: 29/29 PASS, 3,68 s.
- Copertura: delta mancanti/backwards/overlap, bootstrap e seed, ACTIVE dopo due push,
  lineage change, crossed/locked, receive/enqueue/dequeue incoerenti, clock regression,
  stale/censura, intersezione simultanea insufficiente, zero trade senza perdita
  inventata, duplicati esatti e molteplicità, eventi dopo cutoff, NOT_QUALIFIED non
  promosso, determinismo, parser WS owned, guardia di rete, torn NDJSON senza recovery.

I test usano fixture sintetiche e gli owner reali, senza live o ordini. La guardia
E3A impedisce anche loopback. Il test ETH-only non modifica il decoder frozen.

## Regressioni pertinenti

Seed 12345: **159 test PASS, 75 subtest PASS**, 28,67 s. Includeva le 28 fixture E3A
iniziali, E2A acquisition, D1 decoder/causal driver e crash-tail reader. La fixture
aggiuntiva sull'identità del batch è stata verificata separatamente nelle due suite
finali da 29 test. Nessun test/pin/owner preesistente modificato per ottenere PASS.

## Suite generale: negativi storici separati

| Esecuzione | Totale | FAIL | ERROR | Durata |
| --- | ---: | ---: | ---: | ---: |
| Baseline prima di E3A | 3467 | 2 | 6 | 390,490 s |
| Dopo il modulo E3A | 3467 | 2 | 6 | 393,021 s |

I nomi **e gli hash dei traceback completi coincidono**; non ci sono nuovi negativi.
La suite generale resta non verde. E3A non è scoperto dal runner e viene testato
separatamente, come i package ER05 esistenti.

FAIL storici:

- `test_source_pins_checked_before_exchange_factory`
- `test_config_rejects_changed_source_and_hidden_snapshot_retries`

ERROR storici nella campagna book fidelity:

- `test_campaign_bookkeeping_frozen_stagger_fresh_instances_and_round_one_stop`
- `test_failed_trials_retained_without_replacement_exactly_two_rounds`
- `test_round_rule_rejects_insufficient_clean_and_empty_closure_denominator`
- `test_round_rule_does_not_hide_correctness_in_unaligned_clean_input_trial`
- `test_repeated_deep_error_has_precedence_over_coverage_evidence`
- `test_smoke_runs_exactly_two_fresh_instances_not_evidence`

Le cause restano `environment differs from frozen pin`; i due FAIL si aspettavano
un altro messaggio in quella sequenza di controllo. Non sono stati corretti in E3A.
Log completi e confronto machine-readable sono nella directory esterna `verification/`.

## Audit del dataset e determinismo

Run finali `audit_03` / `audit_04`, processi indipendenti e seed 0/12345:

- 533055 frame raw e 544777 record normalizzati esaminati.
- Manifest, counter, source version/pin, L2 owned, binding e timing: PASS.
- Duplicati esatti: 0. Fingerprint trade ripetuti: 103, molteplicità mantenuta.
- Zero normalized trade non associati e zero raw trade rimasti non consumati.
- 14 file JSON/JSONL identici byte-per-byte. SQLite escluso dal confronto fisico;
  è un indice operativo, non il report analitico canonico.
- AUDIT.json SHA256 in entrambe le run:
  `1b181aba7f28b58b02b943b2132b7d9f24fffc739b5d9be1b82707e3d5f6e9be`.
- Dataset verificato con lo stesso manifest prima/dopo; owner e auditor Python
  verificati invariati durante entrambe le run.
- Gate: BLOCKED, completezza/clock/FIFO non promossi, zero finestre stateful qualificate.

## Tentativi intermedi, non conclusivi

`audit_01` si è interrotto all'inizio del percorso trade: il glue chiamava il parser
REST invece dell'owner `parse_ws_trade`. Corretto solo il modulo E3A e aggiunta una
fixture del parser pubblico WebSocket; nessun input o owner originale modificato.

`audit_02` ha completato un passaggio diagnostico, ma la chiave duplicato non includeva
enqueue/dequeue. Poteva confondere elementi di uno stesso batch senza ID normalizzato.
Il contratto corretto è motivato dagli owner nell'addendum: confronto dell'envelope
completo e molteplicità trade conservata, identità economica ancora NOT_EVALUABLE.
Il gate non è stato promosso. Quei output non sono l'evidenza finale e restano conservati.

Non sono stati cambiati soglie economiche o parametri reference sulla base dei risultati.
Le due esecuzioni finali riproducono il contratto corretto con i medesimi sorgenti.
