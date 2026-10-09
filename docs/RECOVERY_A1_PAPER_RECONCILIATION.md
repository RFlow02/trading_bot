# Recovery A.1 — Paper State Reconciliation & Evidence Verification

Baseline `59f2b955cb68a29c659b4ac1bab8e8a703191134`, master, 2026-10-09.
Paper offline, seriale, single-writer. Un incremento, tre soli file aggiunti.

## Risultato e perimetro delle prove

`reconcile_paper_state(inspection, paper_exchange)` confronta il candidato
storico verificato e la tail con una istanza Paper sopravvissuta, mediante
sole letture pubbliche. Distingue MATCH locali, contraddizioni MISMATCH e
informazioni UNRESOLVED. Il report è profondamente immutabile e non contiene
owner operativi o autorità. OMS, Paper, Accounting, Risk, Integration e i
precedenti incrementi Recovery rimangono invariati.

Il contratto pubblico attuale consente confronti per ID noto, ma non una
riconciliazione globalmente completa. In presenza di una contraddizione il
risultato globale è MISMATCH; negli altri casi resta UNRESOLVED per le
coperture mancanti. MATCH di un ordine non implica completezza dei suoi
singoli fill. Il reconciler non autorizza, non adotta, non corregge e non
ripristina gli owner. RUNNING rimane irraggiungibile. Nessuna dichiarazione
di exactly-once, safe restart o crash-safety del bot.

## Architecture preflight: contratti reali

| Fonte e riferimento | Evidenza disponibile | Limite verificato |
| --- | --- | --- |
| paper_exchange.py:502, get_order(client_order_id) | PaperOrder frozen o None, anche per FILLED/REMOVED e su istanza failed. | Query di un ID noto; nessuna enumerazione pubblica degli ordini. |
| paper_exchange.py:124/:133, failed/current_time_ms | Flag fail-stop e clock exchange corrente. | Nessun reset/recovery consentito; il clock non è quello locale OMS. |
| paper_models.py:32, PaperOrder | Termini, ID exchange, quantità cumulativa, lifecycle, timestamp di submission/arrival/ACK/cancel, queue state per ordine. | Nessun elenco dei singoli fill ID/payload. |
| event_queue.py:44, peek_next() | Solo primo ScheduledEvent pendente. | Non l'intera queue né la storia degli eventi già processati. |
| paper_exchange.py:575, _apply_fill() — sola ispezione del codice | Cambia quantità/status e produce ExecutionResponse con fill ID. | Non conserva un registro pubblico delle risposte/fill; il reconciler non chiama né legge questa API privata. |
| paper_exchange.py:86, costruttore | Riceve execution_session_id. | Nessuna property pubblica di consultazione: il reconciler non legge _execution_session_id e non interpreta i prefissi dei fill ID come attestazione di sessione. |
| history_inspection.py:59/:98 | HistoricalCandidate con JSON canonico/digest e RecoveryInspection con copertura e tail. | Il digest controlla il contenuto, non provenienza fidata/ownership; manca final_time_ms dell'ultimo feedback coperto dal checkpoint. |
| history_inspection.py:38, UnresolvedCycleEvidence | ID del ciclo, comandi preparati, risposte raw, final_time_ms della tail. | Preparazione non è prova di routing; feedback durevole non è prova di applicazione. |
| OMS_PREPARED_BATCH, prepared_batch_journal.py | DTO esatti dei comandi, RiskDecision e identità del decision cycle. | Nessuna ricevuta di routing né esito CANCEL. |
| PAPER_FEEDBACK_OBSERVED, feedback_batch_journal.py | Risposte originali ordinate, clock finale, metadati causali degli eventi. | Metadati non equivalgono allo stato completo di Paper né a tutti i payload di mercato. |

I riferimenti Paper sono in `paper_execution/paper_files/`; quelli Recovery
in `recovery/recovery_files/`. Nessun attributo privato Paper viene usato
dal nuovo codice operativo. Le API private nei test sono esclusivamente
fault injection e fingerprint degli owner, senza estrazione per il report.

## API e strutture

API principale in `recovery/recovery_files/paper_reconciliation.py:194`:

```python
reconcile_paper_state(inspection: RecoveryInspection,
                      paper_exchange: PaperExchange) -> ReconciliationReport
```

Richiede l'output verificato di `inspect_recovery_history()` A.0.1 e il
Paper sopravvissuto, consultato sotto accesso seriale del chiamante. Controlla
tipi, coerenza candidato/copertura, sessioni della tail e riusa il registry
dei fill. Non rende fidato un candidato costruito arbitrariamente dal caller;
non sostituisce le verifiche A.0.1. Errori di input/identità incompatibili
sollevano il preesistente RecoveryStateError, senza modifiche al runtime.

Le tre dataclass sono frozen con slots:

- `EvidenceCheck` (:27): aspect, status, code, expected/observed come testo.
- `OrderComparison` (:36): ID, OrderState storico, comandi della tail, DTO
  pubblico PaperOrder, risposte fill confermate, tutte le risposte della tail
  relative all'ordine, quantità durevole unica, differenza non spiegata,
  singoli controlli e classificazione locale.
- `ReconciliationReport` (:50): sessione **storica**, checkpoint, sequenza
  coperta e digest candidato, tail status/record originali, clock locale
  storico separato dal clock exchange, failed Paper, limite exchange noto,
  metadati del solo prossimo evento, ordini, controlli di copertura e risultato
  globale. Nessun campo safe_to_run/authorized/can_resume/recovery_success.

Il report conserva DTO frozen con soli valori immutabili e tuple; nessun
OrderStore, AuditTrail, generator, Accounting owner, Risk owner, EventQueue
o PaperExchange. I metadati di peek_next sono JSON canonico immutabile:
riuso di `_event_metadata()` R1-E e `_canonical_payload()`, nessun serializer
parallelo. Candidate.read_snapshot() produce una sola copia indipendente.
La tail integrale mantiene correlazioni, record ID e ordine originali: non
si attribuiscono gli ACK/fill al ciclo che ha preparato l'ordine corrente.

## Classificazioni e confronto dei lifecycle

I controlli usano precedenza MISMATCH > UNRESOLVED > MATCH. Le mancanze di
copertura globale sono indipendenti dai confronti locali.

| Evidenza | Classificazione locale |
| --- | --- |
| OMS PENDING_NEW, Paper PENDING_ARRIVAL oppure RESTING senza ACK | MATCH della relazione asincrona; quantità e altri campi sono controllati separatamente. |
| OMS PENDING_NEW, Paper ACK già presente senza feedback durevole disponibile | UNRESOLVED: ACK osservabile, consegna/applicazione non dimostrate. |
| PLACE preparato, get_order=None | UNRESOLVED, mai prova di mancato routing. |
| Ordine storico OPEN/PARTIAL/FILLED/CANCELLED o risposta tail di accettazione/fill/cancel confermato, get_order=None | MISMATCH: il Paper presunto sopravvissuto conserva gli ordini e contraddice la presenza già attestata. Il binding di sessione rimane separatamente non verificato. |
| OMS OPEN/PARTIAL, Paper RESTING; oppure cancel_pending e Paper CANCEL_PENDING | Lifecycle coerente; CANCEL preparato/pending mantiene l'esito UNRESOLVED. |
| OMS FILLED/Paper FILLED, OMS CANCELLED/Paper REMOVED | MATCH terminale; termini, quantità e risposte sono comunque controllati. |
| CANCEL_CONFIRMED durevole con Paper non REMOVED | MISMATCH. |
| Fill vince CANCEL, Paper FILLED e CANCEL_REJECTED | MATCH della race prevista dal contratto frozen. |
| Termini o exchange order ID incompatibili | MISMATCH esplicito per campo. |
| Paper cumulative minore dello storico o della somma unica dei fill durevoli | MISMATCH: regressione/contraddizione. |
| Paper cumulative maggiore dello storico | UNRESOLVED: effetto post-checkpoint realmente osservato. |
| Paper cumulative maggiore dei fill durevoli unici | UNRESOLVED FILL_PAYLOAD_MISSING, differenza numerica esatta, nessun fill inventato. |
| Quantità cumulative uguali | MATCH di quantità, global fill history comunque UNRESOLVED. |

Ordini identificati dai soli metadati degli eventi della tail sono consultati
per ID: in assenza dei termini storici/preparati ORDER_CONTEXT_MISSING resta
UNRESOLVED. Non si aggiungono al live OrderStore. Un orphan visibile soltanto
nel prossimo evento viene conservato in quel metadato, senza inferire una
enumerazione completa della queue o del venue.

## Fill identity e numeri

Riuso diretto di `state_bridge.py:281, _fill_registry()` sul registro confermato
del candidato e sulle risposte della tail. Identità comprende sessione
storica, order ownership, exchange ID, timestamp exchange, quantità/prezzo,
reason e gli altri campi del DTO; processed_at_ms è escluso dall'identità
come nel contratto R1-F. Duplicati compatibili contano una volta; tutte le
osservazioni tail originali restano nel report. Payload/ownership incompatibili
producono RecoveryStateError, senza un secondo dedup OMS.

`state_codec` e `_response` preservano numeri int/float esatti del formato
esistente. Confronto numerico con `to_decimal()` e somma/sottrazione con
`add_quantities()` (`common/quantities.py:8/:13`), nessun epsilon. Il test
con prezzo float adiacente distingue la modifica minima: non si usa la
tolleranza di market-level matching come identità di un ordine.

Prezzo dei fill confrontato con l'ordine Paper; somma delle quantità uniche
confrontata con entrambe le fonti disponibili. Verificate anche la quantità
originale, impossibilità di somma maggiore dell'ordine, fill antecedente
all'arrival o successivo al cancel effettivo. La sola quantità cumulativa
Paper non permette di verificare i singoli fill ID/quantità/prezzi uno per
uno contro una storia Paper completa. Un registry durevole coerente non
prova che manchino zero fill non osservati né che siano già contabilizzati.

## F02: effetto reale senza feedback restituito

`test_paper_reconciliation.py:287` esegue un ciclo/checkpoint a 1040 con
ordine già arrivato e market trade a 1050 nella queue. Nel ciclo successivo
Paper esegue il vero `_process_event()` e applica il fill .4; subito dopo
la fault injection solleva la stessa KeyboardInterrupt prima di AdvanceResult.
È interruzione reale del processo logico dentro advance_to, non terminazione
OS con successiva resurrezione di un oggetto in memoria.

Effetti verificati: Paper clock 1050, cumulative .4, failed=True; nel journal
restano START/PREPARED del ciclo 1 e **nessun feedback-1**. A.0.1 produce
checkpoint-0 con cumulative/accounting 0 e tail T02 senza risposte. A.1
osserva .4 non spiegata, POST_CHECKPOINT_EXECUTION, FILL_PAYLOAD_MISSING e
PAPER_INVALIDATED. Non esporta nessun nuovo fill ID/payload e non applica
risposte. Il fingerprint completo degli owner resta uguale dopo il confronto;
advance_to e invalidate_run sono protetti da trap durante la reconciliation.

**Blocker F02:** Paper pubblico non conserva il payload di quel fill non
restituito. A.1 rileva l'effetto cumulativo ma non lo ricostruisce. L'istanza
failed rimane failed; non viene riparata, rigiocata o usata per nuove operazioni.

## Clock e causalità

L'AuditTrail coperto dal checkpoint contiene processed_at_ms rimappato al
tempo locale: non è usato come exchange clock. Il report separa ad esempio
locale 5001 ed exchange 1070, senza falsa regressione.

Il lower bound exchange è il massimo delle prove disponibili: last_exchange_event_ms
storici, timestamp/processed_at raw dei fill confermati, tempi raw e final_time_ms
dei feedback tail, scheduled_at_ms dei loro eventi. Clock Paper inferiore
produce EXCHANGE_CLOCK_LOWER_BOUND/MISMATCH. ACK/CANCEL tail confrontano
anche il proprio processing time exchange con acknowledged/cancel_effective;
fill raw con timestamp successivo al proprio processing genera MISMATCH.
Timestamp lifecycle Paper successivi al suo clock o evento head pendente
nel passato sono discrepanze esplicite.

Clock Paper maggiore dell'ultimo feedback tail disponibile produce UNRESOLVED
EXCHANGE_ADVANCED_AFTER_FEEDBACK, anche per batch vuoti. Il candidato A.0.1
non esporta l'ultimo final_time_ms confermato, particolarmente importante
per batch vuoti/ACK senza exchange_timestamp. Questa lacuna resta esplicita:
non si deduce quel limite dal tempo locale, dall'assenza di tail o dall'assenza
di nuovi fill. Il lower bound disponibile non sostituisce un completo cutoff.

## Ownership e Gate

Il chiamante mantiene lo stesso Paper sopravvissuto, impedisce scritture
concorrenti per tutta la lettura e garantisce provenienza dell'inspection.
Non c'è lock di processo, di thread o distribuito nel reconciler. Il lock
SQLite A.0.1 non dimostra ownership del simulatore. Lo stato letto è coerente
solo nel perimetro dichiarato seriale/single-writer.

Il report non viene passato automaticamente al Coordinator. Il test prova
che né il report, né True, né RUNNING aprono il Gate; run_paper_step resta
rifiutato prima di modificare gli owner. Anche i bypass legacy esistenti
restano fuori dalla supervisione e invariati. Nessuna integrazione HealthInputs,
adozione di owner, routing, CANCEL d'emergenza, retry o apertura operativa.

## Test reali e validation

SQLite temporaneo e Paper reale in tutti gli scenari riproducibili. Fault
injection soltanto per F02, interruzione dopo COMMIT PREPARED, duplicazione
di consegna che Paper non offre nativamente, e evidenze incompatibili.
Mutation traps integrano i fingerprint effettivi; non sostituiscono il venue.

Il TestCase contiene 30 test scoperti dal runner standard e subTest per
termini, identità fill, tail v1/v2, input/Gate. Coperti tutti i 22 punti della
specifica: history completa, PLACE prepared/pre-ACK, ACK undurable, partial/full
fill, cumulative extra, duplicate/conflict fill, pending/confirmed CANCEL/race,
termini/ID incompatibili e ordini mancanti, F02/failed, clock regressivo e
causalità raw, tail START/PREPARED/FEEDBACK, v1/v2, immutabilità, zero effetti,
Gate e insufficienze. Caso multi-order: due ordini, due fill su cicli diversi;
caso event-only: ordine realmente arrivato e presente nei soli metadati tail.

| Validazione, nell'ordine richiesto | Risultato reale |
| --- | --- |
| Test specifici A.1, unittest module | 30 OK, 2.336s. |
| Suite Recovery completa, unittest discovery | 193 OK, 29.952s. |
| Frozen OMS/Paper/Accounting/Risk/Integration, pytest senza cache | 1.139 OK + 624 subtest, 1.81s. |
| python -B run_tests.py, runner invariato con modifica utente preservata | 2.929 test, 162.079s: gli stessi 2 FAIL e 6 ERROR Research preesistenti. |
| F02 reale, nuovamente dopo la suite standard | 1 OK, 0.055s. |
| Hash/diff/file protetti | 407 tracked esistenti invariati; 511 percorsi protetti originali invariati. |

Nessuna nuova regressione. Intestazioni dei fallimenti della suite standard
confrontate esattamente con A.0.1 (2.899 test). Gli otto problemi Windows
restano separati: pin build 26200 contro host 26300; nessun pin/test alterato,
escluso o indebolito:

- `ERROR: unittest.case.FunctionTestCase (test_campaign_bookkeeping_frozen_stagger_fresh_instances_and_round_one_stop)`
- `ERROR: unittest.case.FunctionTestCase (test_failed_trials_retained_without_replacement_exactly_two_rounds)`
- `ERROR: unittest.case.FunctionTestCase (test_round_rule_rejects_insufficient_clean_and_empty_closure_denominator)`
- `ERROR: unittest.case.FunctionTestCase (test_round_rule_does_not_hide_correctness_in_unaligned_clean_input_trial)`
- `ERROR: unittest.case.FunctionTestCase (test_repeated_deep_error_has_precedence_over_coverage_evidence)`
- `ERROR: unittest.case.FunctionTestCase (test_smoke_runs_exactly_two_fresh_instances_not_evidence)`
- `FAIL: unittest.case.FunctionTestCase (test_source_pins_checked_before_exchange_factory)`
- `FAIL: unittest.case.FunctionTestCase (test_config_rejects_changed_source_and_hidden_snapshot_retries)`

I primi sette in research/research_tests/test_mexc_book_coverage_runner.py;
l'ultimo in research/research_tests/test_mexc_reconnect_lifecycle.py.

## Costo e semplicità

Una funzione principale, tre DTO frozen, un enum, quattro helper interni.
Nessun framework, database, lock, cache o nuovo record persistente. Una copia
JSON del candidato; raggruppamenti lineari in memoria di audit/evidenze;
riuso del fill registry che ordina i fill unici. Una get_order per ID noto,
ordinamento degli ID per output deterministico. Nessuna scansione del journal
o ricostruzione degli owner durante A.1, nessun replay di mercato. Le
ottimizzazioni e i formati R1-F.1 rimangono identici byte per byte.

Costo in funzione di snapshot/audit/risposte/eventi e numero di ordini/fill:
passate lineari sui dati disponibili, più ordinamento ID e fill unici;
non in funzione di nuove scansioni annidate dei checkpoint. Memoria per copia
JSON, indici locali e report, senza cache persistente parallela.

Probe separato: 16 cicli confermati v2, 1 tail FEEDBACK, due fill su ordini/cicli
diversi, cinque chiamate per input. Paper e inspection già disponibili prima
della misura. Tempo della sola reconcile_paper_state; niente I/O journal nel
tratto misurato, niente 320/1000 cicli né soglia temporale fragile nei test.

| Input | Mediana ms | Cinque misure ms | Ordini | Check | Snapshot UTF-8 byte | Tail record / UTF-8 byte |
| --- | ---: | --- | ---: | ---: | ---: | --- |
| complete_prefix | 0.3186 | 0.3719, 0.3186, 0.3192, 0.3052, 0.2953 | 2 | 32 | 40271 | 0 / 0 |
| feedback_tail | 0.2955 | 0.3025, 0.2955, 0.2923, 0.2915, 0.5061 | 2 | 33 | 40271 | 3 / 5095 |

Python 3.14.7, Windows 10.0.26300, 68 record SQLite complessivi.
Misure di questo host/esecuzione, non SLA. Il prefisso completo è consultato
anche con Paper già avanzato al ciclo tail: i dati mancanti rimangono UNRESOLVED.
Generation/inspection non sono incluse e non si confrontano con i tempi
di restore degli incrementi precedenti.

## File aggiunti e protezione

| File | Contenuto |
| --- | --- |
| recovery/recovery_files/paper_reconciliation.py | API read-only e report immutabile. |
| recovery/recovery_tests/test_paper_reconciliation.py | 30 test acceptance, con SQLite/Paper reali e F02. |
| docs/RECOVERY_A1_PAPER_RECONCILIATION.md | Questo report. |

Zero modifiche a file esistenti. Verifica SHA-256 di tutti i 407 tracked nella
copia isolata e dei 511 percorsi protetti nel repository originale (incluse
135 voci runtime con sovrapposizioni). market_universe_updated.py/run_tests.py
utente preservati byte per byte e fuori dal commit. Hook post-commit invariato,
nessun --no-verify; fonti Project sources/ mai modificate. Nessuna modifica
frozen necessaria o autorizzazione nuova a frozen richiesta per questo incremento.

## Blocker e proposta minima per il successivo incremento

| Dato/garanzia mancante | Conseguenza | Minimo requisito futuro; non implementato |
| --- | --- | --- |
| Sessione Paper pubblicamente verificabile | Binding storico/Paper non attestato. | Property pubblica read-only dell'identità effettiva; richiede autorizzazione frozen. |
| Enumerazione completa degli ordini Paper trattenuti | Impossibile provare assenza/origine di tutti gli orfani. | Vista pubblica completa di DTO immutabili, sotto ownership seriale; autorizzazione frozen. |
| Registro autorevole dei fill con ID/ownership/payload, compresi effetti F02 | Cumulative extra osservabili, identità/payload mancanti non ricostruibili. | Fonte autorevole che conservi queste prove durante l'effetto. Un getter dei cumulativi attuali non basta; nuova capacità frozen da autorizzare e verificare separatamente. |
| Ultimo final_time_ms exchange coperto dal candidato | Impossibile attestare completo cutoff dei batch vuoti confermati. | Esportare il valore confermato dall'inspection in dati immutabili Recovery, con modifica del contratto approvata separatamente. |
| Ownership e sopravvivenza/provenienza delle fonti | Nessuna garanzia contro processi indipendenti o Paper ricreato. | Protocollo verificabile del futuro incremento operativo; il report non lo sostituisce. |
| Applicazione coerente della tail e conservazione dell'identità globale | Feedback osservato non equivale ad accounting applicato. | Restore/replay verificato e policy fail-closed per incompatibilità; nessuna applicazione/adoption in A.1. |

Resta anche la limitazione A.0.1 di integrità/autenticità della tail non
sigillata autonomamente: A.1 trova contraddizioni disponibili, non dimostra
assenza di alterazioni semanticamente indistinguibili. Nessuna nuova checksum
o mutazione R1-D/E è introdotta. F02 rimane aperto quanto alla ricostruzione
esatta dei fill: l'acceptance A.1 è rilevare correttamente l'effetto osservabile
e le prove mancanti, mantenendo l'istanza invalidata e il Gate chiuso.

**Reconciliation evidence ≠ authorization to resume.**
