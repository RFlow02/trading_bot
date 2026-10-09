# Recovery A.3.1 — Checkpoint v2 & Verified Multi-Session Continuity

Baseline locale/remota verificata prima del lavoro:
`0b49686cbd32388d94721a5e85a90b6235082b19`, branch `master`, repository
`RFlow02/trading_bot`. Validation del 2026-10-09. Perimetro Paper offline,
seriale, single-writer cooperativo sul dominio persistente locale.
La richiesta A.3.1 governa questo incremento; i report storici sono riferimenti.

## Risultato e root cause

Le nuove sessioni supervisionate scelgono esplicitamente CP v2. La successione
verifica tutti gli storici, usa un ordine durevole esplicito e confronta
Accounting iniziale con quello finale dell'immediato predecessore verificato.
RUNNING resta disponibile soltanto al percorso fresh A.3 dopo le verifiche,
la GENESIS confermata e, ora, la registrazione confermata della successione.
Nessuna apertura per ripresa di una sessione, override o evidenza incerta.

Difetto A: `execute()` ometteva `payload_version`, adottando il default pubblico
v1 del bridge. Correzione nella sola chiamata del supervisore:
`recovery/recovery_files/fresh_session.py:247` (`execute`). Il default
`recovery/recovery_files/state_bridge.py:375` (`record_state_checkpoint`) resta **1**, con formati e reader
precedenti invariati. La nuova chiamata usa **2** fin dal primo checkpoint.

Difetto B: `_verify_previous()` confrontava l'Accounting del nuovo avvio con
quello finale di **ogni** storico. A(X) → B(X→Y) → C(Y) veniva rifiutata.
Il test `recovery/recovery_tests/test_session_continuity.py:132` (`test_regression_three_sessions_compare_only_immediate_predecessor_complete_accounting`)
è stato scritto ed eseguito prima della patch: un errore atteso in A.3 sul
confronto di C con A; poi supera la correzione. Log di lavoro
`recovery_a31_regression_before.log` conservato fuori dal repository.

## Diff e API

Cinque file delimitati all'incremento:

- `recovery/recovery_files/fresh_session.py`: CP v2 esplicito; verifica della
  continuità; registrazione dopo GENESIS e prima dell'autorizzazione; clean-halt
  certificate v2 con witness della riga lineage. Reader certificate v1 mantenuto.
- `recovery/recovery_files/session_lineage.py`: un piccolo protocollo interno
  di lettura/append, senza classe owner, DB nuovo, registry o dipendenza nuova.
- `recovery/recovery_tests/test_session_continuity.py`: 25 nuovi TestCase con
  subTest, componenti reali, SQLite reale, fault injection e processi reali.
- `recovery/recovery_tests/benchmark_supervised_checkpoints.py`: confronto
  piccolo e riproducibile, opt-in, senza partecipare alla discovery dei test.
- Questo report.

Le firme pubbliche di Coordinator e dei frozen non cambiano. Il chiamante
non può scegliere session ID, predecessore, ordine, callback o flag autoritativi.
Gli helper `recovery/recovery_files/session_lineage.py:36` (`verify_lineage`) e
`recovery/recovery_files/session_lineage.py:80` (`register_session`) sono usati dal proprietario privato
sotto il SessionLease già esistente; non sono un secondo punto operativo.
Errori del formato: `SessionLineageError`, tradotto dal preflight in
`FreshSessionError`; gli errori originali I/O/interruzione sono propagati.

## Protocollo minimo di successione

File di controllo del dominio: **`.session_lineage.jsonl`**, JSON canonico UTF-8,
una riga terminata LF per registrazione. Quattro campi esatti:

| Campo | Significato |
| --- | --- |
| `version` | Intero 1 del protocollo lineage, distinto dalla versione CP |
| `session_id` | Identità della GENESIS confermata della nuova sessione |
| `predecessor_id` | Identità dell'ultima riga verificata; null per la radice |
| `genesis_sha256` | Digest canonico di **tutto** il JournalRecord GENESIS |

Sotto il lease mantenuto per l'intera vita del supervisore:

1. Enumerare tutti i domini `session-*` e validare certificate, identità,
   integrità/schema del journal, GENESIS/ultimo record immutati, inspection,
   assenza di tail, ordini terminali, base zero, latch NORMAL, config Risk e fee.
2. Validare schema/canonicalità del lineage, tutte le righe e i digest, ordine
   predecessore→successore, identità uniche e copertura esatta dei domini.
   Nessun ordine da UUID, timestamp, mtime o enumerazione del filesystem.
3. Validare l'intera catena Accounting iniziale→finale con i codec nativi;
   confrontare **l'intero** nuovo Accounting solo con il finale dell'ultima riga.
   Conservata la comparazione esatta dei payload Decimal, non solo saldo quote.
4. Creare una directory UUID esclusiva e una GENESIS reale; confermare il COMMIT
   tramite connessione SQLite indipendente. Registrare la nuova riga: prima
   creazione con `xb`, oppure `r+b` con confronto dei byte precedentemente
   verificati e append in fondo. Nessun truncate, ricreazione o retry.
5. Flush + fsync; rilettura indipendente dei byte completi attesi. Solo dopo
   il ritorno confermato e le verifiche operative, autorizzare il percorso fresh.

Riferimenti: `recovery/recovery_files/fresh_session.py:98` (`_verify_previous`),
`recovery/recovery_files/fresh_session.py:159` (`__init__`), `recovery/recovery_files/session_lineage.py:80` (`register_session`).
Ogni clean halt nuovo conserva la struttura precedente con `version=2` e
`lineage_sha256=digest(riga)` (`recovery/recovery_files/fresh_session.py:304` (`halt`)). Questo witness impedisce
di trattare una sessione moderna come legacy se il suo indice sparisce.
Non è una firma autenticata contro chi può riscrivere tutti i file del dominio.

## Compatibilità legacy e invarianti

| Storico | Policy |
| --- | --- |
| Dominio vuoto, nessun indice | Prima sessione fresh con riga radice |
| Una sola sessione legacy, certificate v1 valido, clean/flat/NORMAL | Unico anchor verificabile; prima creazione dell'indice include anchor e successore |
| Più sessioni legacy senza ordine autorevole | Rifiuto; nessuna cronologia inferita |
| Secondo certificate legacy v1 in una catena inventata | Rifiuto; nessuna certificazione retroattiva |
| Catena moderna integra, CP v1 storici e v2 nuovi | Reader precedenti invariati; nuova sessione solo v2 |
| Indice richiesto assente, parziale, non canonico o incoerente | Rifiuto; nessuna ricostruzione automatica |
| Quarantena, tail, esposizione, HARD_STOP, fork, salto, collisione | Rifiuto; nessun fallback |

L'anchor riconosce la sola identità legacy già verificata, non un ordine passato
inesistente. Nessun journal, checkpoint o certificate precedente viene scritto.
I test confrontano tutti i byte delle directory precedenti e il prefisso
append-only del lineage; non confondono append del dominio con mutazione storica.
Il caso compatibile usa vere produzioni v1 ricreando le sole tre differenze A.3
(versione CP, certificate v1, assenza indice), senza bypass dei validator nativi.

CP v2 conserva la sequenza START → PREPARED → FEEDBACK → CHECKPOINT. Accounting,
fill dedup e RiskSession sono carried prima della cattura; il bridge verifica
identità del risultato e proiezioni OMS/Accounting/Risk. Tre CP consecutivi
ricompongono l'AuditTrail completo senza buchi/duplicazioni, restituiscono owner
isolati equivalenti e producono reconciliation A.2 **MATCH** sul Paper reale.
Le versioni non possono mescolarsi nella stessa sessione; errore CP ⇒ HALTED e
quarantena, anche se il COMMIT è avvenuto ma il ritorno è perso.

## Crash windows e prove

| Finestra | Evidenza e comportamento |
| --- | --- |
| Prima della registrazione, dopo GENESIS | Nuova directory non clean; RUNNING non raggiunto; avvio successivo negato |
| Prima creazione indice interrotta | Prefisso parziale preservato, GENESIS preservata, quarantena/default-deny |
| Append interrotto durante write | Byte precedenti intatti, coda parziale preservata; nessun rollback/riparazione |
| Indice cambiato o perso prima dell'append | Confronto byte o apertura non creativa fallisce; nessuna sovrascrittura/ricreazione |
| Write+fsync+rilettura confermati, ritorno perso | Righe e GENESIS preservate; nuova directory non clean; nessun retry |
| Processo terminato prima/durante/dopo registrazione | `os._exit(73)` reale, anche dopo fsync; lease OS liberato ma avvio successivo negato |
| Dopo RUNNING o CP, prima del clean halt | Regole A.3: assenza certificate ⇒ niente successione |
| Crash F02 interno Paper o applicazione owner parziale | Garanzie A.3/R1-E invariate: quarantena, nessuna ripresa automatica |

La sincronizzazione dei file è verificata nei limiti del filesystem locale
fidato. Non esiste una transazione atomica directory+SQLite+lineage+certificate,
né una dimostrazione contro perdita hardware/power-loss di ogni metadato.
Il protocollo conserva l'incertezza e la rifiuta; non dichiara crash-safe o safe
restart. Fault originali preservati, nessun retry e nessuna evidenza eliminata.

## Validation reale, nell'ordine richiesto

| Fase | Risultato |
| --- | --- |
| Specifici A.3.1 | **25/25** |
| Recovery completa, inclusi i 29 A.3 invariati e storici v1 | **271/271** |
| Frozen OMS/Paper/Accounting/Integration/Risk/Quote | **1.289 passed + 631 subtests passed** |
| `python -B run_tests.py`, runner utente invariato | **3.018 test, 2 FAIL + 6 ERROR** identici alla baseline |
| Fault injection finale | **8/8**, inclusi 3 arresti reali e finestre journal preesistenti |
| Successione reale e compatibilità legacy | **3/3** |
| Benchmark seriale v1/v2 | **6 misure**, 24 cicli ciascuna, 3 coppie |
| Diff audit / byte protetti | Frozen, bridge, journal, Market Data, user edit, runtime e hook invariati |

Per A→B→C, B acquista e vende con OMS, Risk, Paper e Accounting reali; commissioni
e P&L cambiano legittimamente e base torna zero. Una sola QuoteDecision validata
è fixture della vendita esatta: il generatore strategico nativo limita ASK a
notional mid e lascia dust. Nessun algoritmo frozen o Accounting viene alterato;
la coerenza della fixture è dimostrata dal checkpoint nativo e dalla
reconciliation. La prova con UUID fuori ordine ripete il round-trip economico
due volte e verifica ogni link, Accounting completo e vecchi byte.

Gli otto problemi Research Windows `26200` pin vs host `26300` sono confrontati
per **nome e tipo esatti** con il log A.3, non soltanto per conteggio:

- `test_campaign_bookkeeping_frozen_stagger_fresh_instances_and_round_one_stop`.
- `test_failed_trials_retained_without_replacement_exactly_two_rounds`.
- `test_round_rule_rejects_insufficient_clean_and_empty_closure_denominator`.
- `test_round_rule_does_not_hide_correctness_in_unaligned_clean_input_trial`.
- `test_repeated_deep_error_has_precedence_over_coverage_evidence`.
- `test_smoke_runs_exactly_two_fresh_instances_not_evidence`.
- `test_source_pins_checked_before_exchange_factory`.
- `test_config_rejects_changed_source_and_hidden_snapshot_retries`.

Nessun pin cambiato, nessun test indebolito/skippato, nessuna nuova regressione.
Log completi di lavoro `recovery_a31_*.log` fuori dal repository e dati di test
soltanto in directory temporanee. Copia isolata con gli stessi byte dei file
tracked originali, inclusi i due user edit, prima della consegna delimitata.

## Benchmark comparativo piccolo

Riproduzione dalla radice repository:

```text
python -B -m recovery.recovery_tests.benchmark_supervised_checkpoints --cycles 24 --repeats 3
```

Stesso UUID in domini temporanei distinti, mercato/clock/eventi/config invariati;
un fill parziale reale nel primo ciclo, poi crescita dell'audit con cicli normali.
Si cambia soltanto il parametro del checkpoint; producer, validazione completa
e SQLite restano reali in entrambi i casi. Ordine v1/v2 alternato tra ripetizioni,
esecuzioni seriali nello stesso processo, senza parallelismo o nuovo tuning.
Per misura: **24 CP, 97 record**, 38 voci audit;
digest uguali di tutti gli owner e di tutti i record non CP fra v1/v2.
Restore/inspection verificano uguaglianza dello stato; reconciliation reale MATCH.
I domini temporanei sono chiusi e distrutti, non certificati come clean restart.

Tempi ciclo includono il percorso supervisionato e CP, escludono inizializzazione
e verifiche finali; tempo CP misura l'intero producer nativo. Dimensione SQLite
dopo chiusura, senza VACUUM. Restore e inspection misurati separatamente.

| Rip. | CP | SQLite byte | Cicli totale s | Medio ms/ciclo | CP totale s | CP medio ms | Restore ms | Inspection ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | v1 | 745,472 | 1.054547 | 43.939 | 0.470895 | 19.621 | 58.592 | 37.032 |
| 1 | v2 | 241,664 | 0.672832 | 28.035 | 0.269460 | 11.228 | 19.250 | 17.610 |
| 2 | v1 | 745,472 | 1.119015 | 46.626 | 0.514306 | 21.429 | 73.537 | 38.243 |
| 2 | v2 | 241,664 | 0.685968 | 28.582 | 0.288453 | 12.019 | 18.769 | 16.888 |
| 3 | v1 | 745,472 | 1.254716 | 52.280 | 0.577646 | 24.069 | 77.495 | 59.910 |
| 3 | v2 | 241,664 | 0.820835 | 34.201 | 0.349557 | 14.565 | 27.215 | 22.972 |

Media: SQLite **745,472 → 241,664 byte**
(**−67.58%**); ciclo totale **1.142759 → 0.726545 s**
(36.42% di riduzione osservata). CP medio
**21.706 → 12.604 ms**;
restore **69.874 → 21.745 ms**;
inspection **45.062 → 19.157 ms**.
Misure piccole su un host Windows: variabilità filesystem/cache attesa, nessuna
promessa universale di throughput o scalabilità. Nessun ulteriore benchmark
oneroso e nessuna ottimizzazione aggiunta al bridge R1-F.1.

## Complessità, immutabilità e limiti aperti

Lineage: lettura/verifica e spazio O(numero sessioni), una sola riga append
per sessione, più il singolo anchor nella prima creazione legacy. La lettura
storica conserva il costo di inspection/restore e validazione di tutti i journal;
non introduce cache o una seconda implementazione di replay. CP v2 usa audit
incrementale esistente, con costi di validazione e owner volatili invariati.
Riferimenti: [A.3](RECOVERY_A3_SUPERVISED_SESSION_LIFECYCLE.md),
[R1-F.1](RECOVERY_V1_R1_F1_PERFORMANCE.md).

Controllo hash su **521 percorsi protetti**, 417 tracked all'avvio e 135 runtime
con sovrapposizioni incluse. Preservati ed esclusi `run_tests.py` e
`pair_selection/selector_files/market_universe_updated.py`, già modificati
dall'utente. Nessuna modifica OMS, Paper, Accounting, Risk, Integration,
QuoteEngine, Discovery Gate, Market Data, state bridge v1/v2, journal/schema.
Hook post-commit SHA256
`633278B81BF0B3F6B088BCA53333CD82656D58F85ED6A00D8B5B1004AF40D5B7`
invariato/attivo; staging esclusivo, diff --check e byte staged verificati
prima dell'unico commit e push autorizzati. Nessuna riscrittura Git.

Acceptance delimitata alle due correzioni: non comprende same-session resume,
adozione operativa di owner restaurati, restoration completa Paper, risoluzione
F02/tail/quarantena/HARD_STOP/esposizione, exactly-once, atomicità degli owner,
health/clock/provenienza live MEXC, multi-writer o protezione globale API legacy.
Richiede lease cooperativo sullo stesso dominio stabile e filesystem fidato;
non resiste a manipolazione deliberata o cancellazione completa delle evidenze.
Più legacy non ordinati restano un rifiuto, senza procedura automatica di upgrade.
Nessuna necessità dimostrata di cambiare frozen e nessun blocker di acceptance.
