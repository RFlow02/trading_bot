# G2 — Architettura: stato live limitato e checkpoint v3

Questo documento descrive il progetto. Il codice è in `recovery/recovery_files/{checkpoint_v3,bounded_state,journal_prefix}.py`, più
modifiche puntuali agli owner elencate in [G2_IMPLEMENTATION_REPORT.md](G2_IMPLEMENTATION_REPORT.md).

## Principio

Il comportamento economico non cambia. Cambia solo come lo stato viene mantenuto, indicizzato, verificato e ricostruito. Il guadagno
viene dall'eliminare lavoro storico ridondante, non dal saltare verifiche.

- Il journal SQLite (WAL, `synchronous=FULL`, un COMMIT per record) resta l'unica autorità.
- Halt, restart e ispezione rileggono il journal per intero, in modo indipendente dagli acceleratori.
- Il v3 è opt-in: `checkpoint_version=3` insieme a `incremental_recovery=True`. Il default resta v2, quindi le sessioni esistenti e i
  loro journal sono byte-identici, nessun reader v1/v2 cambia e non c'è alcuna migrazione.

## 1. Indici operativi (Fase 1)

| Owner | Indice | Mantenuto da | Fallback |
|---|---|---|---|
| `OrderStore` | ordini attivi per simbolo; ordini REJECTED per simbolo | ogni mutazione della mappa (`ObservedDict`), compresa l'assegnazione diretta | mappa sostituita o voce non classificabile (chiave diversa dal `client_order_id`, tipo inatteso): scansione originale |
| `AuditTrail` | ultimo `COMMAND_PREPARED` per (`client_order_id`, tipo); ultimo CANCEL per (simbolo, `client_order_id`) | `append()` | qualunque mutazione diversa da `append` (`ObservedList`) o lista sostituita: scansione originale |
| `AuditTrail` → Risk | sottoinsieme "ultimo CANCEL degli ordini con cancel pendente" (**cambio di contratto autorizzato**) | idem, più il predicato strutturale del builder Risk applicato a ogni voce all'append | voce malformata o indice disabilitato: audit completo |
| `PaperExchange` | ID degli ordini cambiati; ledger di risposte e assessment solo in append | `_retain_order` e liste osservate | ledger mutato o contenitori sostituiti: riconciliazione completa originale |

Lo stato degli indici sta in `__slots__`, quindi fuori da `vars()`. È osservazione derivata, non stato dell'owner: i test che
confrontano `vars(owner)` prima e dopo un'operazione vedono ancora solo lo stato autorevole.

L'ordinamento resta per `client_order_id`, così come l'unicità degli ID, gli stati attivi, `cancel_pending` e i contratti di
`active_orders()` e `rejected_since()`.

**Reject.** `RiskInputs.recent_reject_timestamps_ms` contiene ancora **tutti** i reject in ordine di `client_order_id`, letti
dall'indice: il costo è O(#reject), non O(#ordini). La sequenza **non** è troncata alla finestra della regola: cambierebbe i byte
dell'input senza autorizzazione.

## 2. Checkpoint v3 (Fase 2)

### Rappresentazione

```
state = {
  "audit":  {"from_entry", "to_entry", "entries": [...]},       # delta, come v2
  "closed": {"from_record", "to_record", "records": [...]},     # delta di RETIRE/REOPEN
  "chains": {"audit": A_k, "closed": H_k},
  "owners_sha256": SHA256(canonical(witness_v3))
}
witness_v3 = {
  "schema": "STARK_RECOVERY_OWNERS_V3",
  "working_set": {orders (non ritirati, per client ID), exchange_index (solo del working set),
                  accounting, risk_session, id_generator, last_local_ms},
  "audit":  {"count", "chain"}, "closed": {"count", "chain"}, "fills": {"count", "chain"}
}
```

### Accumulatori

La catena è

`H_k = SHA256(domain ‖ 0x00 ‖ H_(k−1) ‖ len_u64_be(c_k) ‖ c_k)`

dove:
- `c_k` è il JSON canonico del record, cioè il serializer del journal (invariato);
- il prefisso di lunghezza delimita i record;
- `H_0` vale 64 zeri esadecimali;
- l'ordine è quello del journal.

Domini separati: `STARK/G2/AUDIT/V3`, `STARK/G2/CLOSED/V3`, `STARK/G2/FILLS/V3`. La catena dei fill segue l'ordine del **primo**
processamento, cioè l'ordine dell'audit. Il set di deduplica resta il `frozenset` storico: nessun watermark, perché non era necessario
per i target e non sarebbe dimostrabilmente equivalente con ID di fill arbitrari.

### Ritiro ("retirement")

Un ordine passa dal working set del checkpoint alla storia chiusa (record `RETIRE` con il payload canonico esatto) solo quando
valgono **tutte** queste condizioni:

1. **Lifecycle OMS chiuso**: FILLED, CANCELLED o REJECTED, senza `cancel_pending`.
2. **Lifecycle Paper chiuso**: FILLED, REMOVED o REJECTED. In assenza dell'ordine in Paper è ammesso solo il caso REJECTED, come nel
   riconciliatore originale.
3. **Riconciliazione qualificata**: nell'ultima riconciliazione l'ordine aveva tutti i check MATCH, comprese le risposte generate da
   Paper e osservate in modo durevole, e nessun evento Paper pendente lo riguardava ("settled").
4. **Nessuna modifica nel ciclo corrente**: l'ordine non è stato toccato.

Ritirare un ordine **non lo rimuove dagli owner**: la storia autorevole resta intera. Cambia solo la rappresentazione nel
checkpoint e quindi il lavoro di verifica per ciclo.

`OrderStore.update()` ammette CANCELLED → FILLED (fill tardivo). Per questo CANCELLED da solo non basta, e non si usa nessuna
euristica basata sul tempo. Se un ordine ritirato cambia per qualunque via osservata:
- viene toccato;
- il writer emette `REOPEN` con il nuovo payload e lo riporta nel working set;
- `apply_closed_records` rifiuta un ordine ritirato che risulti cambiato senza `REOPEN`.

### Verifica online per ciclo

Il costo dipende dal working set e dagli eventi nuovi. Le chiavi verificate sono `K = working ∪ toccati ∪ chiavi mutate (live) ∪
chiavi mutate (proiezione)`.

1. **Proiezione intatta**: la proiezione isolata non deve essere cambiata dall'ultimo checkpoint. Lo si verifica con il set delle
   chiavi mutate vuoto, l'audit solo in append e il witness ricalcolato sul working set uguale a quello memorizzato. Altrimenti si
   solleva `verified acceleration owners changed`, come in v2.
2. **Applicazione delle nuove voci**: le nuove voci dell'audit live sono applicate alla proiezione con le **stesse** transizioni
   congelate (`_project_audit`, estratto da `_restore_state` e condiviso con il replay completo) e confrontate con comandi e
   risposte giornalizzati.
3. **Confronto live/proiezione** su `K`, sugli exchange ID coinvolti, sugli scalari (Accounting, latch Risk, generatore di ID,
   clock locale), su fill e conteggi. Gli invarianti sollevati da `_state(live)` sono gli stessi. Se il tracking non è dimostrabile
   si fa il confronto completo originale.
4. **Delta**: si calcolano RETIRE/REOPEN, poi catene, witness, record.

### Riconciliazione per ciclo

Il preflight di health dei cicli temporizzati esegue:

1. stessa verifica del punto 1 e confronto live/proiezione → `CURRENT_OWNERS_DIFFER`;
2. confronto con Paper usando le **funzioni originali** (`_compare_order`, `_compare_responses`, `_check`, `_status`,
   `verified_pending_cancels`) su ogni ID non "settled" o cambiato (lato journal o Paper), più i check globali calcolati da
   aggregati monotoni:
   - limite inferiore del clock = massimo dei contributi;
   - identità globale dei fill;
   - sessione, policy, cutoff, `failed`, eventi pendenti.

Un ID settled resta MATCH finché i suoi input non cambiano: ordine OMS e Paper invariati, nessuna risposta o osservazione nuova,
nessun evento pendente. Inoltre vale:
- il clock Paper è monotono: se regredisce, si fa la riconciliazione completa;
- i flag che non influiscono su un ID settled: `complete` incide solo se `actual > generated`, e al settlement `actual ==
  generated`.

Qualunque cambiamento riapre l'ID. Ledger Paper mutato, contenitori sostituiti o clock regredito portano alla riconciliazione
completa originale e alla ricostruzione dello stato incrementale. Nessun MATCH viene memorizzato: ogni chiamata ricalcola il verdetto
globale.

### Journal

`BoundedJournalPrefix` mantiene GENESIS, l'ultimo record, i record non ancora scansionati e il set degli ID. Il budget di 64 MiB
si applica alla finestra trattenuta. Il prefisso v2 (`VerifiedJournalPrefix`) tratteneva invece tutti i payload e falliva in modo
chiuso intorno ai 3 980 cicli di questo workload (16,8 KB per ciclo).

Restano invariati:
- check di `data_version`, `total_changes` e stat dei file a ogni operazione;
- lettura di conferma di ogni COMMIT;
- `verified_records()` rifiutato in modalità bounded, per non leggere un journal parziale come se fosse completo.

### Restart e ispezione

`_history` valida ogni checkpoint v3: copertura dei delta, catene ricalcolate e uguali, record ben formati. `_restore_state_v3` poi:
- riapplica **da GENESIS** ogni segmento di audit del ciclo con le transizioni congelate;
- verifica ogni RETIRE/REOPEN sugli owner proiettati **al confine di quel checkpoint**;
- ricalcola catene e witness, che devono coincidere con quelli memorizzati.

È la stessa logica di `apply_closed_records` usata online, ma alimentata da un replay completo. Ogni mismatch è un
`RecoveryStateError`: non c'è riconciliazione ottimistica.

## 3. Limite dichiarato

Una mutazione a livello C che aggira i metodi del contenitore (per esempio `dict.__setitem__(store.orders_by_client_id, ...)`) su un
ordine ritirato non è vista dal controllo per ciclo. È rilevata dal replay indipendente all'halt, come provato da un test.

Il codice in-process che vuole aggirare i controlli può farlo anche nel percorso originale, per esempio sostituendo le funzioni di
verifica. Il limite è comunque riportato in [G2_REMAINING_RISKS.md](G2_REMAINING_RISKS.md).
