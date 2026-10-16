# RISKS_AND_ROLLBACK

Baseline: `595f1200bda1d2e3d2f6463c1dc7503d87e3a0d9`. Rischi del design (`BOUNDED_STATE_DESIGN.md`) e piano di rollback. Scritto prima dell'implementazione; aggiornato con D-LR-6 e D-LR-8 (implementate). Il journal indicizzato è ora lo schema 3: lo schema 2, mai rilasciato, viene rifiutato.

## Rollback generale

- Ogni intervento è **opt-in e versionato**: diagnostica V3, checkpoint v4 e journal schema 2.
- **Il default resta v2/v3 con diagnostica V2.** Per tornare indietro basta non dichiarare la nuova versione nel piano: nessun file storico va migrato o riscritto.
- **I reader v1/v2/v3 e lo schema journal 1 restano invariati e coperti dai test esistenti.** Una sessione v4 non viene mai riaperta come v3: il GENESIS dichiara la versione e il mix è rifiutato (`JournalCompatibilityError`), come oggi fra v2 e v3.
- **Nessuna migrazione silenziosa.** Una sessione v3 in corso resta v3 fino all'halt.
- **I commit della Fase C sono incrementali.** Ogni passo ha la sua qualificazione e può essere revertito da solo; B2 non dipende da B1.

## Rischi per intervento

| Intervento | Rischio di regressione | Mitigazione / rilevazione | Rischio residuo |
|---|---|---|---|
| B2 evidenza incrementale | Insieme dei candidati incompleto: un ordine cambiato fuori dai candidati non entra nella delta. | Il replay offline calcola la delta **esatta per valore** e confronta la catena. In qualificazione registra anche il digest V2 completo. Test di mutazione: ordine Paper alterato fuori candidati. | Rilevazione solo offline. Il controllo online fa affidamento sull'immutabilità dei terminali Paper (caratterizzata). |
| B2 | Confusione fra campi V2 e V3. | Nomi e schema distinti; il verificatore rifiuta il mix nel trial; nessun alias. | — |
| B1 eviction | Oggetto ritirato ancora referenziato: nessun guadagno di memoria, oppure uso di dati vecchi. | Test con `gc.get_referrers` sui campioni ritirati; inventario ai mark nel soak. | Riferimenti C-level non visibili a `get_referrers` (estensioni): nessuna presente oggi. |
| B1 | Retire anticipato, ad esempio con un evento Paper pendente. | Regola v3 invariata (settled + nessun evento pendente + non toccato); mutazioni dedicate. | — |
| B1 | Evento tardivo su ordine ritirato non reidratato o reidratato male. | Lookup indicizzato con verifica dell'hash del payload; test per fill, duplicato, ACK e cancel tardivi; `CANCELLED → FILLED`. | Percorso raro con Paper: dipende dai test per la copertura. |
| B1 | Indice incoerente col journal: bug di scrittura o manomissione. | Stessa transazione del record; confronto completo nel replay streaming; fail-closed. | Fra un restart e l'altro l'indice è verificato solo dalle invarianti online (lookup) e dai vincoli SQLite PK/UNIQUE. |
| B1 | Journal schema 2: strumenti esterni che assumono lo schema 1. | Schema 2 solo per v4; gli strumenti esistenti rifiutano esplicitamente lo schema sconosciuto (oggi `unrecognized journal schema`). | Gli strumenti di ricerca vanno estesi per leggere v4. |
| B1 | Bypass C-level dei contenitori osservati. | Come in v3: rilevato al replay dell'halt. Con l'eviction la superficie si riduce al solo working set. | Invariato rispetto a v3. |
| B6 fill | Il frozenset ridotto cambia la validazione O(F) in O(working set). Un fill ID globale non cercato nell'indice sarebbe accettato come nuovo. | Lookup obbligatorio di **ogni** fill ID del batch non presente in RAM, prima dell'OMS; test di riuso cross-ordine (caratterizzato) e di duplicato su ordine ritirato. | Costo: un lookup per fill nuovo. |
| B6 reject | `RiskInputs` diversi: un consumatore futuro potrebbe leggere i timestamp storici. | Deviazione E2 dichiarata; elenco dei consumatori verificato nel codice; property test sulla `RiskDecision`. | Un'eventuale regola Risk futura su reject storici richiederebbe di rivedere la finestra. |
| B3 streaming | Divergenza fra `HistoryScanner` incrementale e `_history`. | Stessa macchina a stati estratta, non riscritta; differenziale su tutti i journal di test, sui tail incompleti e sulle corruzioni; in qualificazione anche il replay completo v3. | — |
| B3 | Halt che riconcilia solo il working set. | Gli ordini ritirati hanno avuto un MATCH completo al settle e sono vincolati dalla catena CLOSED; il replay streaming ricontrolla ogni RETIRE. | Diverso dal confronto completo di oggi: va dichiarato. |
| B4 segmenti (D-LR-8, implementata come seal all'halt) | Restart online senza replay delle transizioni. | Il seal copre ogni riga di record e indice verificata dal replay dell'halt; il witness finale è legato all'ultimo checkpoint; manomissioni del journal, del seal, del witness o dei campi del certificato vengono rifiutate online (test dedicati). La verifica offline completa (`verify_halted_session_offline`) resta obbligatoria per la validità economica. | Un journal manomesso insieme a un certificato con il seal ricalcolato passa online e viene rilevato solo offline (dichiarato e testato). |
| D-LR-6 trade ID | Un trade ID durevole non trovato nell'indice farebbe accettare un duplicato. | Le righe `TRADE` sono nella stessa transazione del feedback e vengono ricontrollate dal replay streaming; Paper dimentica un ID solo dopo aver verificato che sia nell'indice; controllo negativo: con la sola RAM il duplicato tardivo passa, con l'indice viene rifiutato. | Un lookup SQLite in più per trade sul percorso ordinario (misurato). |
| B5 GC | `gc.freeze` periodico trattiene garbage ciclico creato prima del freeze. | Report degli oggetti liberati all'`unfreeze` finale; soglie automatiche attive; nessun `gc.disable`. | Dipende dal workload: va rimisurato dopo B1. |

## Costi spostati (da dichiarare a ogni intervento)

| Intervento | Costo spostato | Dove |
|---|---|---|
| B2 | Digest completo | Dal ciclo al verificatore offline, che oggi lo calcola già: O(n²) diventa O(n) totale con il fold delle delta. |
| B1 | Lookup a freddo | Dalla RAM al disco (B-tree SQLite), solo per eventi tardivi. Misurato nel soak: numero e latenza. |
| B1 | Indice | Spazio disco aggiuntivo e scritture per record. Misurato: byte per ciclo e tempo di COMMIT. |
| B3 | Restart | Tempo O(storia) invariato (I/O + parse + transizioni), memoria O(working set). |
| D-LR-8 | Restart | Il successore di un halt sigillato fa solo I/O e SHA256 (sempre O(byte), ma senza transizioni); l'halt resta O(storia); la riesecuzione delle transizioni diventa una verifica offline. |
| D-LR-6 | Deduplica dei trade | Dalla RAM all'indice del journal: un lookup per trade (due per un trade in coda), righe `TRADE` su disco. |
| B6 | Lookup dei fill | Un lookup per fill nuovo sul percorso ordinario. |

## Criteri di stop

Durante la Fase C ci si ferma e si riporta se si verifica uno di questi casi:

- una divergenza non spiegata contro v3 (E1);
- un test esistente che richiederebbe modifiche non dovute a una deviazione approvata;
- un costo spostato non misurabile;
- l'impossibilità di liberare la memoria (riferimenti residui).
