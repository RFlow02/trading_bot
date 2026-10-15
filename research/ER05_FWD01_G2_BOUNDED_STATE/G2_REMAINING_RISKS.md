# G2 — Rischi residui e blocchi

In ordine di rilevanza per una sessione Paper prolungata. Nessuno autorizza una sessione live.

## 1. Pause del garbage collector che crescono con la storia trattenuta

- **Osservato.** Sono gli unici picchi del benchmark v3 a 9 000 cicli: 6 cicli su 9 000 sopra 30 ms, CPU-bound dentro il
  checkpoint, alle soglie 48 → 75 → 111 → 148 → 191 ms (cicli 1 080, 2 696, 4 309, 6 069, 8 263). Gli intervalli si allungano.
- **Diagnosi.** Il profilo è quello della raccolta completa della generazione più vecchia del GC di CPython, il cui costo è
  proporzionale agli oggetti vivi. La conferma diretta con `gc.callbacks` è in
  [G2_PERFORMANCE_RESULTS.md](G2_PERFORMANCE_RESULTS.md).
- **Causa.** La storia autorevole resta in memoria per contratto: tutti gli ordini e l'audit negli owner live, nella proiezione v3
  e nel PaperExchange, che conserva ordini e risposte.
- **Effetto.** Entro 9 000 cicli il massimo (191 ms) resta sotto i 250 ms. Estrapolando (circa 22 ms ogni 1 000 cicli) la soglia
  sarebbe superata tra circa 11 000 e 12 000 cicli.
- **Mitigazioni possibili, non implementate** (richiedono una decisione):
  - `gc.freeze()` nel runner dopo ogni checkpoint, per togliere dalla scansione gli oggetti della storia ormai immutabile: non
    cambia la semantica, ma è un'impostazione di processo;
  - archiviare su disco gli ordini ritirati invece di tenerli in RAM: cambierebbe il contratto "la storia autorevole resta
    nell'OrderStore".

## 2. Memoria lineare nella storia

- **Osservato.** RSS da 152 MiB (ciclo 100) a 299 MiB (ciclo 9 000), circa 16,5 MiB ogni 1 000 cicli.
- **Natura.** È storia trattenuta, non working set: il working set è rimasto a 2 ordini per tutta la sessione.
- **Picco.** Il picco di 952 MiB arriva dopo il loop, durante l'halt, che esegue il replay completo indipendente: un costo O(n)
  una tantum e voluto.

## 3. Bypass dei contenitori a livello C

- **Comportamento.** `dict.__setitem__(store.orders_by_client_id, …)` su un ordine ritirato non è visto dal controllo per ciclo. Lo
  rileva il replay completo all'halt, che finisce in `HALT_NOT_CLEAN` (lo prova un test).
- **Confronto con l'originale.** Il percorso originale lo vedeva al ciclo successivo.
- **Portata.** Riguarda solo codice in-process che aggira deliberatamente i metodi dei contenitori. Quello stesso codice potrebbe
  aggirare anche le funzioni di verifica.
- **Mitigazione possibile.** Un controllo completo periodico. Non è stato introdotto perché il brief vieta di diradare o
  campionare le verifiche e un controllo periodico equivarrebbe a introdurre un campionamento.

## 4. Reject: crescita O(#reject) e cooldown

- `RiskInputs.recent_reject_timestamps_ms` contiene per contratto **tutti** i reject (`rejected_since(symbol, 0)`). L'indice
  elimina la scansione degli ordini, ma la sequenza e la regola Risk restano O(#reject).
- Nel workload di riferimento i reject sono 0. Nel profilo maker-only E3B-4 il 9–20% degli ordini è rifiutato, quindi la sequenza
  crescerebbe.
- Troncarla alla finestra della regola "reject burst" non cambierebbe le decisioni, ma cambierebbe i byte dell'input. Il
  journal recovery registra solo la `RiskDecision`, non il `RiskInputs`, quindi l'equivalenza andrebbe provata sulla
  decisione. Altri consumatori del `RiskInputs`, come l'evidenza del trial, vanno verificati prima.
- Serve una decisione esplicita. Prima va misurato su un profilo maker-only lungo, oggi non disponibile come fixture offline.

## 5. Percorso live (`supervised_trial`): diagnostica O(n)

- Le tre serializzazioni complete per ciclo sono state rimosse (`session_progress`, `paper_observation()`, valori identici).
- Restano per contratto dello schema d'evidenza:
  - `paper_orders_sha256` = digest di **tutti** gli ordini Paper a ogni ciclo;
  - la scansione degli ordini cambiati;
  - la mappa degli stati.
- Renderli incrementali cambia il contenuto dell'evidenza del trial (schema diagnostico v2): serve una decisione. Questo percorso
  non fa parte del benchmark long_2000.

## 6. Fill: `frozenset` copy-on-write

- `apply_execution_response` valida **ogni** ID del set di deduplica a ogni risposta, e ogni nuovo fill copia il `frozenset`.
  Sono O(#fill) nel nucleo OMS congelato. Nel benchmark senza fill il costo è 0; nel run con fill la sessione si ferma a 1 113
  cicli per `SESSION_DRAWDOWN_LIMIT`, come in FWD-01.
- Il watermark non è stato introdotto: non serviva ai target e non sarebbe dimostrabilmente equivalente per ID arbitrari.

## 7. Altri limiti

- **Fixture temporizzato.** La sua qualifica del clock scade dopo circa 499 cicli (skip `QUALIFICATION_EXPIRING`), per costruzione.
  Le prove temporizzate lunghe sono quindi limitate a 400–495 cicli.
- **Arresto HARD_STOP.** Il marker di quarantena serializza l'intero stato (291 ms al ciclo 1 113 del run con fill). È un percorso
  terminale, invariato dall'originale.
- **Strumenti offline FWD-01.** Gli strumenti che leggono i checkpoint (`journal_report.py`, `evidence.py`) conoscono v1 e v2. Un
  journal v3 va ispezionato con `inspect_recovery_history` e `restore_owners`, che supportano v3.
- **Health congelato e timing.** I blocchi FWD-01 non toccati da G2 restano: policy Health `RECORD_ONLY` contro Health temporizzato
  fail-closed, Q0 fresca e preflight pubblico. Restano anche G3, G4 e G8.
