# EQUIVALENCE_REQUIREMENTS — cosa deve restare identico e come si prova

Baseline: `595f1200bda1d2e3d2f6463c1dc7503d87e3a0d9`, con checkpoint v3 come riferimento qualificato. Ogni intervento della Fase C è qualificato solo se soddisfa i requisiti della sua riga. Un test non eseguito non conta come superato.

## Livelli di equivalenza

| Livello | Significato | Dove si applica |
|---|---|---|
| **E0 byte-identico** | Stessi byte canonici. | Journal v1/v2/v3 legacy; output storici; `RiskDecision`, comandi, risposte, Accounting, latch, verdetti Health per ciclo. |
| **E1 economico-logico** | Stessa sequenza di `RiskDecision`, quote, desired order, comandi preparati e instradati, risposte Paper, fill applicati, Accounting, latch e Health; stessi stop nativi e stessi motivi. I byte dei checkpoint possono differire per versione dichiarata. | Nuova modalità bounded (v4 proposta) contro v3. |
| **E2 decisione** | `RiskDecision` identica con `RiskInputs` diversi in modo dichiarato. | Solo la deviazione B6 sui reject, se approvata. |
| **E3 ricostruibile** | Il nuovo commitment non è byte-uguale al vecchio campo, ma un replay indipendente ricostruisce lo stato completo e riproduce lo SHA256 completo originale a ogni ciclo. | Evidenza incrementale B2. |

Divieto esplicito: un commitment incrementale non deve mai essere presentato come uguale a `paper_orders_sha256` né a `owners_sha256` v1/v2. I campi hanno nomi e versioni distinti.

## Requisiti per intervento

### B2 — evidenza incrementale (schema diagnostico V3 proposto)

- **E1 sugli owner.** La diagnostica è solo osservazione: journal, owner e decisioni restano byte-identici con V2 o con V3 attiva. Si verifica sulle 28 traiettorie e sui workload `audit_bench`.
- **E3 sull'evidenza.**
  - Il replay (`execution_evidence.native_replay`, esteso a V3) ricostruisce a ogni ciclo la mappa completa degli ordini Paper dalle delta.
  - Ne ricalcola `orders_digest` e lo confronta con quello di un run di qualificazione che registra **entrambi** i campi (V2 completo e catena V3) nella stessa sessione.
- **Negativi.** Devono essere rilevati:
  - delta omessa o riordinata;
  - ordine mancante;
  - catena alterata;
  - binding di sessione diverso;
  - una riga V3 mescolata in un trial dichiarato V2.

### B1 — retirement fisico (checkpoint v4 proposto)

- **E1 contro v3** a ogni ciclo, con confronto differenziale per ciclo dei witness nativi.
- **Verdetto di riconciliazione** identico al verdetto v3 e al verdetto completo originale, calcolato offline dal journal, su:
  - le 28 traiettorie differenziali;
  - i 42 scenari legacy;
  - le traiettorie casuali con seed fissi (`random.Random(seed)`, solo stdlib).
- **Restart equivalente.** Il replay streaming dal journal ricostruisce owner che coincidono con quelli live sul working set e su tutte le catene (audit, closed, fill, indice). In qualificazione si confronta inoltre con il replay completo v3, che materializza l'intera storia.
- **Mutazioni e negativi obbligatori:**
  - retire anticipato (ordine non settled, cancel pendente, evento Paper pendente);
  - evento tardivo su ordine ritirato: risposta, fill, duplicato, ACK;
  - ID sconosciuto anche nel journal, che deve essere fail-closed;
  - indice del journal incoerente: riga mancante, riga extra, sequence sbagliata, identità del fill diversa;
  - catena di retirement alterata;
  - oggetto ritirato ancora referenziato in RAM, controllato con `gc.get_referrers` nei test;
  - crash tra il COMMIT del record e la scrittura dell'indice. Nel design proposto sono nella stessa transazione: il test verifica proprio questo.
- **Percorsi.**
  - `CANCELLED → FILLED` tardivo su ordine ritirato: REOPEN e Accounting identici a v3.
  - Riuso di un fill ID fra ordini: stesso verdetto della baseline, cioè dedup OMS e poi failure di identità globale al checkpoint (`test_long_run_characterization`).

### B3/B4 — replay streaming e segmenti

- **Streaming.** Stesso esito, `RestoredOwners` o lo stesso errore, del replay attuale. Copertura:
  - journal completo;
  - tail incompleto (START/PREPARED/FEEDBACK);
  - checkpoint parziale;
  - record corrotto;
  - sequence gap;
  - sessione estranea;
  - WAL non checkpointato.
- **Segmenti (D-LR-8, implementata come seal all'halt).** Il restart da un segmento sigillato deve dichiarare cosa è verificato online e cosa solo offline. Una sessione non è economicamente valida finché la verifica completa offline non è passata.

### B6 — reject e fill

- **Fill.** E0 sull'esito di ogni risposta (applicata, duplicata o errore). L'insieme passato all'OMS può cambiare rappresentazione o perimetro solo con la deviazione dichiarata. Accounting e `RiskDecision` restano E0.
- **Reject.** E2 se si adotta la finestra. Si verifica sui burst avversariali e sul test di proprietà `RejectWindowCharacterization`, oltre ai consumatori di `RiskInputs`:
  - Risk Engine;
  - `RiskOmsCycleResult.risk_inputs` (solo memoria e differenziale di ricerca);
  - `error.risk_inputs` su HARD_STOP (`benchmark_paper_qualification` legge solo `health`).

### B5 — GC

- La policy GC non deve cambiare nessun output: E0 sugli owner e sul journal.
- Si misurano pause, lateness, RSS, oggetti congelati e oggetti liberati all'`unfreeze` finale (limite della perdita).

## Suite e scenari obbligatori (Fase D)

- Suite completa `python -B run_tests.py`. Gli 8 fallimenti noti di pin OS devono restare gli stessi, identificati per ID, e il conteggio non deve diminuire.
- 28 traiettorie differenziali e 42 scenari legacy.
- Crash test con morte reale del processo dopo ogni COMMIT.
- Restart da tail incompleto.
- Workload avversariali:
  - churn alto;
  - molti fill, parziali, completi e tardivi;
  - burst di reject;
  - race cancel/fill;
  - duplicati e riordinamenti;
  - hard stop con ordini pendenti;
  - recovery dopo retirement;
  - journal alterato.
- Test property-based con generatori `random` e seed fissi: a ogni passo il verdetto della nuova modalità deve coincidere con quello della baseline v3.

## Test di caratterizzazione già aggiunti (Fase A, sola lettura)

`recovery/recovery_tests/test_long_run_characterization.py` fissa sul codice di baseline:

1. Il REJECT_BURST dipende solo dai timestamp dentro la finestra (400 casi con seed). Un controllo negativo prova che il test è sensibile al bordo della finestra.
2. La deduplica dei fill è globale fra ordini, e un ID cliente sconosciuto è rifiutato.
3. Solo un fill tardivo su CANCELLED può modificare un ordine OMS terminale. Ogni altra risposta tardiva è no-op o errore, ma richiede comunque l'ordine presente.
4. Un ordine Paper terminale non partecipa più al matching ma resta trattenuto.
