# Recovery v1 — R1-D.1 + R1-E

Baseline: `ad44236c7703bae24520ee25c952c88febf0927d`, branch `master`,
repository `RFlow02/trading_bot`. Perimetro Paper offline, seriale, single-writer.
I due incrementi hanno test e commit separati. Non viene implementato safe restart.

## Checkpoint R1-D.1 — Coordinator hardening

`RecoveryCoordinator.run_paper_step()` non accetta più `before_route` e non
lo propaga al delegate. La sua assenza è intenzionale: quando esisterà una vera
autorizzazione RUNNING, il Coordinator dovrà possedere il journal e costruire
internamente i callback. Tale capacità rimane assente in questo incremento.
Nessun sostituto, nuovo sistema di ownership o percorso operativo è introdotto.

File modificati: `recovery/recovery_files/recovery_coordinator.py`,
`recovery/recovery_tests/test_recovery_coordinator.py`,
`recovery/recovery_tests/test_prepared_batch_journal.py`. File aggiunto: questo report.
Tutti i frozen, incluse le firme legacy Integration, restano identici alla baseline.

Il test di firma conserva il confronto di tutti i parametri precedenti, tipi,
default e risultato, escludendo esplicitamente il solo hook Integration.
I test con journal reale rifiutano `None`, callback journal, lambda e booleano
con `TypeError` in tutte le fasi chiuse, senza mutare owner o journal.
I test delle normali chiamate supervisionate continuano a verificare il rifiuto
del Gate prima di qualunque ingresso downstream. RUNNING resta irraggiungibile;
HALTED resta terminale. I percorsi diretti legacy possono ancora aggirare il Coordinator.

## Validazione R1-D.1

Eseguiti nell'ordine, nella copia isolata dei tracked correnti (incluse le due
modifiche utente), Python 3.14.7, bytecode e cache pytest disattivati:

| Suite | Risultato reale |
| --- | --- |
| `python -B -m unittest discover -s recovery/recovery_tests -t . -v` | 58 metodi, OK, 8.901 s |
| `python -B -m pytest -p no:cacheprovider oms/oms_tests paper_execution/paper_tests accounting/accounting_tests risk/risk_tests integration/integration_tests -q` | 1139 passed, 624 subtests passed, 1.85 s |
| `python -B run_tests.py` | 2794 test; 58 Recovery OK, ciascuno una volta; solo 2 failure + 6 error Research già noti |

Gli otto ID coincidono con il log finale della baseline R1-D: pin Windows 26200
contro host 26300. La suite globale non è verde; nessun pin o test è escluso,
modificato o occultato. Checkpoint R1-D.1 superato, prima di iniziare R1-E.
Verifica hash: 386 tracked fuori dai tre file Recovery modificati invariati
nella copia testata; tutti i frozen invariati. Diff di produzione: +2 / -2 righe,
nessuna nuova API. Journal e Gate non cambiano.

## Limiti

Nessuna garanzia di ownership fra processi, restore, reconciliation, CANCEL-only,
Accounting exactly-once, atomicità fra SQLite e owner volatili o crash-safety.
Runner, modifiche utente, dati runtime e hook Git sono preservati.
