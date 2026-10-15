# ER05 — Long-run scalability / bounded memory

**Verdetto: `ARCHITECTURE_DESIGNED`.** Fase A (audit e profiling) e Fase B (progetto) sono complete. La Fase C si apre solo dopo l'approvazione delle decisioni in `CONTRACT_CHANGE_PROPOSAL.md`.

Baseline obbligatoria: `595f1200bda1d2e3d2f6463c1dc7503d87e3a0d9` (nessun fix G3 committato al momento del lavoro). Il codice di produzione è **invariato**. Il task aggiunge soltanto:
- strumenti di misura stdlib in sola osservazione;
- test di caratterizzazione sul codice di baseline;
- documenti.

Nessuna operazione live, nessuna chiamata privata MEXC, nessuna dipendenza installata.

## Documenti

1. `ARCHITECTURE_AUDIT.md`: ripartizione misurata del costo per ciclo a 1000/5000/9000 cicli e ordine degli interventi.
2. `MEMORY_OWNERSHIP_MAP.md`: dove vive ogni struttura, come cresce, chi la trattiene (`gc.get_referrers`), chi ha bisogno della storia.
3. `BOUNDED_STATE_DESIGN.md`: progetto integrato B1–B6. Checkpoint v4 opt-in, indice persistente nel journal, evidenza incrementale, replay streaming, GC, reject e fill.
4. `CONTRACT_CHANGE_PROPOSAL.md`: decisioni D-LR-1…8 da approvare, con alternative meno invasive.
5. `IMPLEMENTATION_PLAN.md`: passi incrementali della Fase C.
6. `EQUIVALENCE_REQUIREMENTS.md`: livelli E0–E3 e test obbligatori.
7. `BENCHMARK_PROTOCOL.md`: misure comparabili e comandi esatti.
8. `RISKS_AND_ROLLBACK.md`.
9. `CLOCK_RENEWAL_DEPENDENCY.md`: prerequisito separato e **aperto** per sessioni live lunghe.

`results/PHASE_A_SUMMARY.json` contiene la sintesi con gli SHA256 dei file grezzi. I dati grezzi (~GB: journal, profili, log) sono in `stark_evidence/long_run_bounded_memory_20261015/`, fuori dal repository.

## Strumenti

| Strumento | Uso |
|---|---|
| `lr_profile.py` | stadi esclusivi, GC per stadio, finestre cProfile, inventario ai mark, `gc.get_referrers`, restart misurato in un processo nuovo su copia del journal; `--tracemalloc` per la crescita per sito di allocazione |
| `lr_gc_experiment.py` | policy GC solo nell'harness (standard, freeze dopo bootstrap, freeze periodico, gen2 nello slack) |
| `lr_summarize.py` | sintesi committata dai dati grezzi |
| `recovery/recovery_tests/test_long_run_characterization.py` | fissa sul codice di baseline le proprietà su cui il design si appoggia |

## In sintesi

- A 9000 cicli il costo ordinario **cresce ancora con la storia**, nonostante G2. La causa principale è la diagnostica V2 (digest completo degli ordini Paper), seguita dal GC gen2, proporzionale agli oggetti vivi, e, con i fill, dalla deduplica tramite frozenset.
- La riconciliazione e il checkpoint v3 restano piatti.
- RAM operativa, halt e restart sono **lineari o superlineari** nella storia. Esistono più copie della storia in RAM: live, proiezione v3, riconciliazione, Paper.

Il design propone un working set in RAM, la storia nel journal con un indice verificabile, e lookup "a freddo" solo per eventi tardivi. Una sessione di molte ore in tempo reale resta comunque bloccata dal rinnovo Clock (`CLOCK_RENEWAL_DEPENDENCY.md`).
