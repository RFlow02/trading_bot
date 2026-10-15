# G2 — Verifica di equivalenza

Tutti i test e le esecuzioni elencati sono stati eseguiti. I log sono in `stark_evidence/g2_bounded_state_20261015/`, i riassunti in
[results/EQUIVALENCE.json](results/EQUIVALENCE.json).

## Tipi di equivalenza distinti

| Tipo | Dove vale |
|---|---|
| **Byte-identica**: journal, digest per ciclo, stato finale, marker | Percorso v2 di default del candidato contro la baseline (28 traiettorie, journal compresi); v3 contro sé stesso con `PYTHONHASHSEED` diverso |
| **Delle decisioni e degli output economici** | v3 contro baseline. Per ogni ciclo coincide il digest di RiskInputs, RiskDecision, QuoteDecision, DesiredOrderSet, comandi OMS, ordini instradati, risposte, Accounting, deduplica e latch. Coincidono anche verdetti di health, riconciliazione all'halt, Accounting finale, stato finale normalizzato, conteggi e motivi Risk, quarantena e halt |
| **Degli input** | `RiskInputs` byte-identici tra audit completo e sottoinsieme indicizzato (D1) |
| **Delle API** | Firme pubbliche invariate; aggiunte solo funzioni e parametri opzionali (`checkpoint_version=2` di default) |
| **Cambio di rappresentazione** | Payload del checkpoint v3: diverso per definizione, quindi i byte del journal v3 non sono confrontabili con v2; equivalenza semantica verificata come sopra |

## Test differenziali (`g2_differential.py` → `g2_equivalence.py`)

| Confronto | Casi | Esito | Discrepanze del verdetto v3 contro il verdetto completo originale |
|---|---:|---|---:|
| Candidato v2 contro baseline v2, journal compresi | 28 | EQUIVALENT | — |
| Candidato v3 contro baseline v2 | 28 | EQUIVALENT | 0 |
| v3 seed 0 contro v3 seed 12345, journal compresi | 28 | EQUIVALENT | 0 |
| v3 contro baseline, `offline_churn` 400 cicli **con fill** | 1 | EQUIVALENT | 0 |
| v3 contro baseline, `timed_churn` 400 cicli | 1 | EQUIVALENT | 0 |
| v3 contro baseline, `timed_fills` 400 cicli | 1 | Entrambi si fermano allo **stesso** record (769, ciclo 192) sull'asserzione dell'harness che ammette CANCEL_PENDING solo nel profilo churn; START/PREPARED/FEEDBACK identici byte per byte | 0 fino all'arresto |

- **28 traiettorie**: 4 profili (`timed_flat`, `timed_fills`, `offline_churn`, `timed_churn`) × orizzonti 0, 1, 2, 10, 25, 50,
  100.
- **Verdetto completo a ogni ciclo**: in v3 ogni chiamata di health calcola **anche** il verdetto originale completo (ispezione
  intera del journal, confronto completo degli owner, `reconcile_paper_state` su tutto) e lo confronta.
- **Restore all'halt**: `restore_owners` (replay completo da GENESIS) è uguale agli owner live in tutti i casi.
- **Normalizzazione dei marker di quarantena**: si sostituisce la directory di output della singola esecuzione e, solo tra
  versioni diverse, si esclude il record di checkpoint incorporato.

## Suite di test

| Suite | Risultato |
|---|---|
| Unit OMS, Paper, integrazione, Accounting, Risk, Quote | verdi |
| Recovery (`pytest recovery/recovery_tests`, prima delle aggiunte G2 di sessione) | 547 passati, 3 983 subtest |
| `test_g2_operational_indexes.py`: 12 sequenze casuali × 400 passi più 8 × 300 | verdi |
| `test_g2_risk_audit_subset.py`: 25 audit casuali × 3 istanti, configurazione Risk B3 | verdi |
| `test_g2_bounded_checkpoint.py` | 104 test verdi, 1 skip motivato (API v2 sostituita dal test v3 equivalente), vedi sotto |
| `run_tests.py` completo, candidato finale | 3 641 test: **solo gli 8 fallimenti preesistenti** del pin OS, identici alla baseline (3 529 test, stessi 8) |

Contenuto di `test_g2_bounded_checkpoint.py`:
- suite **ereditate eseguite in modalità v3**: SupervisedSession, TimedSession, PendingCancelContinuity, IncrementalSession;
- mutazioni;
- crash con morte reale del processo dopo ogni tipo di COMMIT;
- 6 traiettorie casuali da 40 cicli con fill casuali, confrontate con il verdetto originale a ogni ciclo.

### Mutazioni (ciascuna rilevata)

| Mutazione | Rilevazione |
|---|---|
| Ritiro prematuro (ordine attivo, cancel pendente, ordine toccato) | `apply_closed_records` → `CheckpointV3Error` |
| Ordine ritirato cambiato senza REOPEN (fill tardivo CANCELLED → FILLED) | Errore; con REOPEN viene accettato e l'ordine torna nel working set |
| Ordine live alterato, ritirato o nel working set | `CURRENT_OWNERS_DIFFER`, uguale al percorso originale |
| Evento dimenticato o riscritto nell'audit live | Fallback al confronto completo → `CURRENT_OWNERS_DIFFER`; il ciclo successivo fallisce e va in quarantena |
| Proiezione OMS/Paper divergente (fill Paper mai osservato) | Stesso verdetto non-OK dell'originale |
| Ledger Paper mutato | Fallback alla riconciliazione completa originale |
| Catena audit o closed alterata, witness alterato, voce di audit eliminata nel journal | Il replay offline rifiuta (`RecoveryStateError`) |
| Proiezione di accelerazione alterata (generatore di ID, witness memorizzato) | `verified acceleration owners changed` → quarantena |
| Indice degli ordini incoerente (chiave diversa o mappa sostituita) | Indice disabilitato → scansione originale; test differenziali sugli indici |
| Provenance CANCEL mancante o malformata | Sottoinsieme disabilitato → audit completo; stesso `NO_CANCEL_PROVENANCE` |
| Modifica esterna del journal o bypass SQL | `JournalIntegrityError` → quarantena |
| Bypass a livello C di un contenitore su un ordine ritirato | **Non** rilevato per ciclo; rilevato dal replay all'halt (`HALT_NOT_CLEAN`). Limite dichiarato, vedi [G2_REMAINING_RISKS.md](G2_REMAINING_RISKS.md) |

Watermark per i fill: **non introdotto**. La deduplica resta il `frozenset` storico, quindi la mutazione "watermark errato" non è
applicabile.

### Crash

Un processo figlio muore con `os._exit` subito dopo il COMMIT di START, PREPARED, FEEDBACK o CHECKPOINT del quinto ciclo di una
sessione v3. L'ispezione completa riporta T01, T02, T03 o T00, con candidato dal checkpoint precedente:
- con coda aperta, `restore_owners` rifiuta (incompleto);
- con T00, il replay è uguale al candidato;
- una nuova sessione viene rifiutata.

Le suite ereditate aggiungono, in modalità v3, i casi di COMMIT negato o ambiguo e di riavvio durante un CANCEL pendente.

### Hypothesis

Non installato (non autorizzato): tutte le prove property-based usano `random.Random(seed)` deterministico.

## Fallimenti preesistenti

La suite completa della baseline pulita (3 529 test) ha **8** fallimenti, tutti `environment differs from frozen pin` (pin OS
26200 contro host 26300). Il candidato ha gli **stessi 8**: nessun fallimento nuovo.

Una prima esecuzione aveva 3 errori di raccolta dei nuovi test, che usavano `pytest.mark.parametrize`, non supportato da
`run_tests.py`. Sono stati convertiti in cicli seedati prima della suite finale.
