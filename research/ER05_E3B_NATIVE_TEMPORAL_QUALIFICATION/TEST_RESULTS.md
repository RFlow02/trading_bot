# Verifiche ER05-E3B fasi 1–2

Runtime Python 3.14.7 / SQLite 3.54.0 già pinned; CCXT 4.5.78 invariato.
Comandi con `-X utf8 -B -s`, pytest `-p no:cacheprovider`, nessun test live.
Le invocazioni complete e gli esiti sono in `results/VALIDATION.json`.

| Verifica | Esito |
|---|---|
| Nuovi test, hash seed 0 | PASS: 101 test |
| Nuovi test, hash seed 12345 | PASS: 101 test |
| Regressioni selezionate, ciascun seed | PASS: 152 test + 99 subtest |
| Native qualification completa, ciascun seed | PASS E3B-1: 533.055 frame, 23.511 trade, 288.071 top uguali |
| Determinismo JSON intero archivio | PASS: SHA256/byte identici cross-process |
| Suite generale `run_tests.py` | 3.467 test: 2 FAIL, 6 ERROR; non verde |
| Confronto con baseline E2B | PASS: tutti gli 8 nomi e traceback completi identici |

Le regressioni comprendono il decoder ETH frozen, book adoption, CycleClock,
clock discipline, acquisizione E2A e qualificazione E3A. La suite generale
esegue gli unit test storici dei rispettivi owner, inclusi quelli Paper; il
package nuovo non importa/istanzia PaperExchange né esegue un replay economico.
I test nuovi sono invocati separatamente: non si modifica il discovery del
`run_tests.py` utente per farli entrare nel conteggio storico.

## Falsificazione coperta

- Scope dei 4 simboli e confronto differenziale esatto ETH contro il decoder frozen.
- Tampering di manifest/payload/descriptor/source pin e versione CCXT; source,
  sequence, generation e receipt regressivi; limiti risorse senza eviction silenziosa.
  Anche errore JSON/receive metadata e successivo tentativo di riprendere restano
  terminali, senza trasformare l'esaurimento del parser in EOF valido.
- Trade ID ripetuti, conflittuali e distinti con medesimo fingerprint; formattazioni
  decimal equivalenti senza perdita dei testi originali.
- Seed non ancora ricevuto, assenza del seed futuro, bootstrap con cap, gap,
  overlap/backwards, INVALID/FAIL_STOP, transport chiuso e reader con nuovo lineage.
- Top uguale, top discordante e ticker anticipato rispetto alla depth, senza
  inventare uno stato quando la versione non è ricostruita.
- Offset positivi/negativi, deriva progressiva, silenzi lunghi, latenza variabile,
  pubblicazione fuori ordine, uguali timestamp e trade precedenti alla pubblicazione.
- Timestamp mancanti, input futuri, scenari futuri/scaduti, bound violati, censura,
  esecuzione precedente all'arrivo e feedback precedente alla disponibilità.
- Tre controesempi della proiezione originale; prefix independence anche con
  payload futuro malformato; traslazioni coerenti degli assi e causalità per
  gli estremi di ogni scenario ammesso, con dimostrazione generale nel contratto.
- Processi indipendenti/hash seed diversi, sia nelle fixture temporali sia nella
  qualificazione canonica completa dell'archivio.
- Socket e DNS vietati nella CLI diagnostica.

Il PASS di un test di falsificazione significa che il difetto della proposta
originaria è stato dimostrato; non cambia in PASS il gate della proposta stessa.

## Gli otto negativi storici

Baseline completa: `research/ER05_E2B_OHLCV_PREQUALIFICATION/results/full_seed0.log`.
Confronto: `results/SUITE_COMPARISON.json`. Tutti i traceback, non soltanto il
conteggio o l'ultima eccezione, sono conservati nel log generale.

| Tipo | Test |
|---|---|
| FAIL | `test_config_rejects_changed_source_and_hidden_snapshot_retries` |
| FAIL | `test_source_pins_checked_before_exchange_factory` |
| ERROR | `test_campaign_bookkeeping_frozen_stagger_fresh_instances_and_round_one_stop` |
| ERROR | `test_failed_trials_retained_without_replacement_exactly_two_rounds` |
| ERROR | `test_repeated_deep_error_has_precedence_over_coverage_evidence` |
| ERROR | `test_round_rule_does_not_hide_correctness_in_unaligned_clean_input_trial` |
| ERROR | `test_round_rule_rejects_insufficient_clean_and_empty_closure_denominator` |
| ERROR | `test_smoke_runs_exactly_two_fresh_instances_not_evidence` |

I negativi rimangono quelli relativi all'ambiente rispetto al frozen pin;
nessun pin/reason/test viene cambiato per renderli verdi. Zero negativi nuovi
e zero negativi storici rimossi. Log completi e hash rendono il confronto
riproducibile; si normalizzano soltanto le newline nella comparazione testuale.

La preservazione dei file preesistenti nei quattro repository, compreso E2A,
è verificata separatamente da `results/PRESERVATION.json`.
