# STARK — Complete System Design

Versione proposta: `STARK_SESSION_ORCHESTRATOR_V1`, 17 ottobre 2026.

**Stato: DESIGN_ONLY. Nessuna API proposta qui è un'autorità operativa già presente.** Baseline e riscontri: [01](01_ARCHITECTURE_AUDIT.md). Gate e piano in tre blocchi: [03](03_IMPLEMENTATION_AND_QUALIFICATION.md).

## 1. Decisione, scopo e invarianti

Un unico coordinatore locale esegue iterazioni finite di discovery, osservazione, decisione, eventuale sessione e verifica. Il runner di sessione mantiene il percorso causale e i proprietari già esistenti. Non servono database nuovi, broker, framework, cluster o servizi permanenti.

V1 deve supportare l'intero workflow, inclusi NO_SESSION e quarantena. L'insieme delle coppie ammesse può essere vuoto. L'abilitazione di un nuovo simbolo richiede una entry qualificata; la compatibilità di codice non la sostituisce.

| ID | Invariante normativa |
|---|---|
| I01 | zero esecuzione reale; solo endpoint pubblici e PaperExchange; nessuna credenziale accettata |
| I02 | al massimo una sessione gestita attiva per dominio canonico, nessun cambio simbolo durante la sessione |
| I03 | selector/Discovery non sono fonti di autorità di esecuzione, capitale o Clock |
| I04 | Risk, Health, Clock, venue, OMS, Paper, Accounting e Recovery conservano ownership e veto; il control plane può soltanto restringere |
| I05 | nessuno START/route/advance Paper in Research o Shadow; il ramo disabled non può armarsi |
| I06 | ogni avvio Paper richiede consenso umano one-shot verificato dal runner, piano esatto, runtime attestato e receipt prima degli effetti del runner |
| I07 | piano, strumento, capitale iniziale, fee hypothesis, durata e configurazioni sono immutabili dopo pubblicazione; variazione→nuovo piano e nuovo consenso |
| I08 | gli effetti di avvio sono at-most-once; esito ambiguo→quarantena, mai exactly-once presunto o retry a effetto ignoto |
| I09 | crash con possibile avvio non consente ripartenza automatica; checkpoint o scomparsa PID non equivalgono a CLEAN |
| I10 | successione solo dopo CLEAN nativo, verifica finale, ordini terminali, pending risolti, base zero esatta e latch NORMAL; nessun dust tolerance |
| I11 | saldi, P&L e fee cumulativi non si resettano; niente liquidazione sintetica o nuova root per cancellare storia |
| I12 | dati incompleti/non finiti/scaduti, registry mancante e capability sconosciuta negano l'ammissione pertinente |
| I13 | memoria e durata bounded; niente eviction A4, cancellazione di journal retained o retention di sessioni held per proseguire |
| I14 | configurazioni economiche congelate restano byte-identiche; nuovi derivati hanno nome, diff consentito e qualificazione propri |
| I15 | una nuova sessione passa sempre per una nuova decisione con dati freschi; nessun riuso del vincitore perché il precedente ha perso/guadagnato |
| I16 | replay dimostra decisioni date le informazioni disponibili al tempo, non aggiunge dati futuri; esito tecnico ed economico restano separati |

## 2. Architettura e ownership

```mermaid
flowchart TD
  OP[Operatore: configurazione, stop, consenso per piano] --> CTRL[Orchestrator seriale e stato durevole]
  CTRL --> MD[Market Discovery: exporter + cache + registry esistenti]
  MD --> PE[Pair Evaluation: osservazione bounded + Pair Selector]
  PE --> DE[Decision Engine: ranking + gate separati]
  DE -->|nessuna coppia ammessa| NO[NO_SESSION motivato]
  DE -->|candidato| PLAN[Session Planner: piano immutabile]
  PLAN --> AUTH[Attesa consenso umano Paper]
  AUTH --> PF[Preflight Controller]
  PLAN -->|Shadow| PF
  PF --> RUN[Session Supervisor / runner causale]
  RUN --> OWN[Recovery, Clock, Health, Risk, Quote, OMS, Paper, Accounting]
  OWN --> END[Drain nativo / HALT]
  END --> VERIFY[Result Analyzer: replay e verifica finale]
  VERIFY --> ARCH[Archivio D-LR-10 e riepiloghi]
  ARCH --> RE[Cooldown + Reevaluation Controller]
  NO --> RE
  RE -->|limiti finiti e storia risolta| MD
  RUN -->|ambiguita o fault terminale| QUAR[Quarantena e hold]
  VERIFY -->|non verificabile / non CLEAN| QUAR
```

### 2.1 Componenti proposti e dipendenze

Nomi proposti sotto `orchestration/`, con facade CLI `research/run_session_orchestrator.py`. Moduli piccoli, senza layer classici aggiuntivi o event bus.

| Modulo | Responsabilità e API proposta | Dipendenze esistenti / divieti |
|---|---|---|
| `contracts.py` | dataclass frozen e validatori stretti degli schemi §8; codifica canonica e digest | riusare `canonical_sha256` e strict JSON; niente rete |
| `instrument_registry.py` | `resolve(instrument_key, mode, policy_ref, now, runtime_ref)` restituisce QualificationEntry oppure Refusal | file registry versionato, prove per digest; non scrive promozioni da solo |
| `discovery.py` | `discover(request, clock) -> UniverseRef`; import/cache tramite manager | exporter `export_universe`, history, filter_gate0, registry esistenti; nessun nuovo gate Discovery |
| `evaluation.py` | `evaluate(evaluation_plan, artifacts, clock) -> PairSelectionReport` | `observe_pair_profiles`, `select_pairs`; legacy report preservato; chiude ogni exchange in finally |
| `decision.py` | funzione pura `decide(inputs, policy, now) -> DecisionManifest` con decisioni per ogni candidato | nessun I/O, Clock operativo o owner; non modifica gli score |
| `planner.py` | `prepare(decision, context, predecessor, policy) -> SessionPlan` | builders esistenti per ETH strict; derivazione dichiarata per nuovo profilo; nessun consenso o Q0 sintetico |
| `preflight.py` | `check_outer(plan, domain, facts) -> PreflightReport` e binding per runner | controlli del control plane; preflight nativo non spostato all'esterno |
| `supervisor.py` | `launch_once(plan_ref, authorization_ref, intent_ref) -> RunnerHandle`; `request_stop(kind)`; `collect()` | child finito attestato, nuova facade del runner, Recovery nativo |
| `results.py` | `classify(plan_ref, runner_result, evidence_refs) -> SessionQualificationReport`; `feedback(...)` | streaming evidence/native replay/Accounting, archive API; nessun execution effect |
| `controller.py` | unica macchina a stati, budgets/cooldown; `step(event) -> durable transition` | funzioni precedenti, clock iniettato per test |
| `state.py` | append-only lifecycle, esclusione, snapshot ricostruibile, start intents | primitive JSON/fsync/lease già adottate; nessun DB nuovo |

API vietate al control plane: `OMS.submit/cancel`, mutazione di owner privati, `_fresh_transition`, reset latch, aggiornamento diretto della Clock, cancellazione receipt, reinserimento di frame già consumati. Gli strumenti di ricerca offline restano richiamabili separatamente senza promozione operativa.

### 2.2 Due percorsi di valutazione, una sola autorità finale

1. **Discovery di ricerca esistente**: invariata; `run_discovery_batch` gestisce un batch preregistrato e registra R2. CONFIRMATION resta esplicita. Il coordinatore può leggere questi risultati e serializzare un batch già autorizzato, non crearne una conferma automatica.
2. **Session selection**: l'EvaluationPlan dichiara prima dell'osservazione coorte, intervalli, config selector, budget notional, risorse, policy missing e simboli esattamente osservabili. Riusa prescreen/cache/history/registry-aware planning per formare la membership; poi chiama observer e selector esistenti con quella membership. Non chiama il full runner legacy per farsi scegliere un secondo top-N indipendente. Conserva schema/semantica del report del selector più un wrapper di provenance.

La V1 non filtra la coorte osservativa usando il futuro esito economico della stessa finestra. Può escludere prima dell'osservazione strumenti senza capability di osservazione, e dopo il ranking strumenti non session-qualified, rendendo visibili entrambi gli insiemi. Un simbolo CONFIRMED_CANDIDATE non salta nessun gate.

## 3. Ranking, ammissione ed economic eligibility

### 3.1 Ordine deterministico della decisione

La Decision Engine calcola per ogni simbolo, senza early return che nasconda i motivi:

1. `ranking`: eligible/rankable del selector, rank, score e feature assolute, coorte e finestra.
2. `data_quality`: report coerente, identità/digest, copertura, source lifecycle, freshness e completezza della coorte secondo policy.
3. `technical`: qualificazione dell'InstrumentContext per modalità/profilo/runtime/codice/envelope, metadata e numeric representation supportati.
4. `market_risk`: liquidità, spread, volatilità e inventory limits **già dichiarati nel profilo autorizzato**, coerenti con capitale/notional e vincoli venue; nessun «parametro ottimale» stimato on the fly.
5. `economic`: provenienza e scope delle prove, fee hypothesis, modello fill/timing e policy sperimentale.
6. `operational`: dominio risolto, capitale coerente, stop non attivo, budget/limiti e autorizzabilità.

Ogni gruppo restituisce `PASS | FAIL | UNKNOWN | NOT_APPLICABLE` più lista ordinata di codici ed evidence refs. UNKNOWN nega un gate richiesto. NOT_APPLICABLE è ammesso solo se lo schema di modalità lo consente; non sostituisce un missing. `admitted_candidate = AND(required_gates == PASS)`.

Ordina i candidati con la stessa chiave del selector `(rank, symbol)`, mantenendo tie e score originali. Seleziona il primo admitted. Registra perché ogni candidato superiore è stato respinto. Non ricalcolare i rank solo sul subset qualificato dopo aver visto i risultati. Se nessuno passa: `NO_SESSION`, `selected_instrument=null`, `session_plan_ref=null`. «Migliore» significa migliore fra le opportunità ammissibili in **quella** coorte, non migliore coppia del mercato intero.

### 3.2 Policy economiche finite

| Policy | Research | Shadow | Paper |
|---|---|---|---|
| `CONTROLLED_RESEARCH_ONLY` | osservazione/ranking, priors marcati | osservazione causale e simulazione stati senza Paper effects | possibile solo con qualificazione tecnica completa e consenso umano per l'esperimento esatto; esito `ECONOMIC_UNVALIDATED`, nessuna promessa di edge |
| `REQUIRE_VALIDATED_EDGE` | può indicare evidence gap | può restare in NO_SESSION | richiede prova economica qualificata e scope applicabile; il repository auditato non fornisce un'ammissione generalizzata: default NO_SESSION |

`CONTROLLED_RESEARCH_ONLY` non è un bypass di Risk, liquidità, metadata o autorizzazioni. Richiede un protocollo economico preregistrato che nomina simbolo, notional/capitale, fee scenario, durata, stop e metriche: il consenso Paper autorizza raccolta di evidenza, non qualifica la strategia. Un gap sulla fee reale non può passare come «fee reale zero»: si usa soltanto un'ipotesi di simulazione nominata e hashata, esplicitamente accettata nel piano. Policy che richieda fee effettiva nota → UNKNOWN/NO_SESSION se assente.

I contratti E3B-4 e FWD_L_SAFETY_V2 restano congelati. Il nuovo profilo `STARK_ORCHESTRATED_RESEARCH_POLICY_V1` deve dichiarare un parent hash e un diff allowlisted (§6), senza ricopiare l'etichetta FWD sul derivato. Nessun feedback modifica soglie, fee, QuoteConfig, inventario skew o modello Paper automaticamente.

### 3.3 Freschezza, stabilità e churn

Tutte le durate sono configurazioni esplicite senza default operativo nascosto: `universe_max_age_ms`, `metadata_max_age_ms`, `selection_max_age_ms`, `qualification_valid_until`, `decision_max_age_ms`, `max_cross_symbol_window_skew_ms`, `max_authorization_wait_ms`, `cooldown_ms`, `min_repeat_interval_ms`, `max_evaluations`, `max_launches`, `max_no_session_iterations`, `campaign_deadline_utc`.

La campagna dichiara anche un `max_campaign_loss_quote` finito, capitale iniziale di dominio e metodo di equity/mark verificabile. Il control plane aggiunge un veto a nuovi avvii quando la perdita cumulativa raggiunge il limite o il mark non è disponibile; non modifica i limiti nativi di sessione. Riavviare una sessione non deve resettare il loss budget di campagna. Il valore è un limite sperimentale dell'operatore, non una soglia di redditività.

- Validità temporale semiaperta: `observed_at <= decision_at < expires_at`; istante futuro, clock regression o informazioni senza clock basis → UNKNOWN. Le finestre `PairProfile` non sono UTC operative: wrapper conserva base dei tempi e un bracket UTC/monotonic del processo osservatore. Mai sottrarre monotonic di due boot diversi.
- TTL del manager Discovery (es. 24h universe, 72h recent) resta prior di ricerca, non freshness per avviare Paper. Il runner rilegge metadata e acquisisce nuova Q0 comunque.
- Default normativo di qualità V1: `REQUIRE_COMPLETE_COHORT`. PARTIAL, cleanup failure o profili duplicati impediscono sessione; Research conserva e può mostrare il ranking parziale. Una futura policy parziale richiede nuova versione e qualificazione.
- V1 usa una finestra completa preregistrata e un solo tie-break, senza score-delta fra coorti. Il cooldown e il divieto di switch durante ACTIVE evitano churn. Config `stability_policy=ONE_COMPLETE_WINDOW_WITH_COOLDOWN` è esplicitamente un controllo operativo, non prova empirica di persistenza dell'edge.
- Dopo attesa di consenso, se scade una dipendenza il piano è `SUPERSEDED`, il consenso non viene consumato; si riparte da valutazione secondo budget. Non aggiornare l'hash sotto un consenso già approvato.
- Se al refresh preflight il candidato fallisce, non sostituirlo con il secondo sotto lo stesso piano. Nuova valutazione/decisione; un nuovo avvio richiede nuovo consenso.

## 4. InstrumentContext e Qualification Registry

### 4.1 Contratto per strumento

`InstrumentContext` è frozen, definito in un modulo neutro proposto `common/instrument_context.py`, iniettato una volta; nessuno dipende da orchestration per poter decodificare un frame.

| Campo obbligatorio | Tipo e vincolo |
|---|---|
| `schema` | `STARK_INSTRUMENT_CONTEXT_V1` |
| `venue`, `market_type`, `symbol`, `market_id`, `base`, `quote` | stringhe esatte da metadata; V1 MEXC/SPOT/USDT, nessun mapping derivato dallo spelling |
| `channels` | mapping esatto `deals/depth/book_ticker` a channel string + body protobuf; 100ms solo se qualificato |
| `decoder_contract_ref` | path/hash/version del descriptor e allowlist; mantenere controllo unknown fields e private-body reject |
| `precision_mode` | valore esplicito del parser sorgente, normalizzato a `PRICE_STEP_AMOUNT_STEP`; altri modi non normalizzati→refuse |
| `tick_size`, `amount_step`, `amount_min`, `cost_min`, `cost_max` | decimal string finite, valori >0; eventuali massimi amount/price con provenance o esplicita assenza verificata |
| `supported_filters`, `permissions`, `order_types` | schema strict di vincoli venue supportati; unknown→refuse, non ignore |
| `metadata_ref`, `metadata_compatibility_sha256` | raw bytes hash più digest canonico dei campi usati; refresh aggiornando prova, non capacità |
| `numeric_contract` | `EXACT_DECIMAL_VIA_EXISTING_FLOAT_V1`, limiti/test di rappresentazione; no rounding riparativo |
| `fee_hypothesis_ref`, `policy_ref` | identità di scenario, provenienza ed expiry; separati da metadata di prezzo |

Il contesto entra in decoder→driver→supervisor/health→snapshot→adapter→venue→GENESIS/evidenza→replay. Ogni passaggio confronta symbol/market ID/context digest e source identity. Un cross-symbol frame, un alias o cambio market ID è terminale, anche se il prezzo è plausibile. Il decoder riceve soltanto questa allowlist: nessun canale generico costruito da una stringa non qualificata.

A4 resta uno store nuovo per sessione/driver single-symbol, con binding source/provenance/generation esistente; il context digest è registrato nel manifesto di sessione e nell'evidenza, non inserito di nascosto nello schema A4 congelato. Vietato riusare store o mescolare simboli. Non servono deduplicatori aggiuntivi.

### 4.2 Registry

File proposto `config/instrument_qualifications_v1.json`, strict JSON versionato, hash intero e hash entry; eventuali revoche append-only nel controllo locale con riferimento a decisione operatore. Una entry non è un bool `supported`.

Campi: `instrument_key`, context template ref, `capabilities` (`RESEARCH_OBSERVATION`, `CAUSAL_SHADOW`, `PAPER_FIXTURE`, `PUBLIC_PAPER`), policy/runtime/code compatibility refs, `duration_max_ms`, limiti frame/trade/book/rate/resource, venue filter contract, evidence list con scope, data qualificazione, expiry/revocation, reviewer. `PUBLIC_PAPER` richiede Q0 nuova e preflight a ogni run: non certifica il futuro.

Bootstrap della V1: elenco legacy ETH documentato con scope delle prove storiche e `orchestrator_release_admitted=false`; nessun PUBLIC_PAPER automatico. Gli altri simboli possono essere osservabili via ValidatedMexc ma privi di capability causale/Paper. Il candidato non qualificato viene respinto con `INSTRUMENT_NOT_QUALIFIED`; la classe `UNSUPPORTED_FILTER`, `NUMERIC_CONTRACT_UNQUALIFIED` ecc. precisa il motivo. Le prove non applicabili non sono ereditate per somiglianza di prezzo/volume.

Per evitare un gate circolare, il registry distingue capability qualificata da **permesso di svolgere una singola prova di qualificazione**. Un `qualification_trial` nominato dall'operatore contiene target capability, piano/hash, prerequisite report refs, durata e `max_launches=1`, `automatic_reevaluation=false`. Per PUBLIC_SHADOW richiede Q1..Q7 offline applicabili; per la prima Paper supervisionata richiede anche Q8 PASS e capability PAPER_FIXTURE. Non dichiara già PASS il gate pubblico che deve misurare. Paper richiede comunque il consenso nativo distinto. Il trial non è selezionabile nelle campagne operative ordinarie; non può approvarsi o ripetersi da solo, e il risultato non promuove automaticamente il registry. Fallimento/insufficienza lascia la capability assente. Questo bootstrap fa parte del protocollo di release, non di un percorso di bypass dei controlli.

Compatibilità di codice: entry legata a code SHA esatto di release oppure a un manifest di hash delle sorgenti/dependency rilevanti qualificato. Un commit docs-only può essere compatibile solo se quel manifest è identico; una modifica driver/decoder/replay invalida la capability. Il codice non auto-approva il proprio nuovo hash.

## 5. Piano, autorizzazione e avvio

### 5.1 Piano immutabile e due livelli di preflight

Il planner pubblica atomicamente `SESSION_PLAN.json` e un runner plan completo separato, entrambi create-exclusive. Il piano esterno contiene solo riferimenti per hash a contenuti già pubblicati; il piano runner contiene tutti i valori effettivi, mai merge dinamici in esecuzione. Il consenso è legato al **digest canonico del runner plan effettivamente eseguito**, non al solo wrapper esterno.

Il runner legacy conserva il piano attuale `STARK_SUPERVISED_PAPER_PLAN_V1`, validato come oggi, per i suoi avvii separati. Tutti gli avvii **gestiti dall'orchestratore**, anche ETH in STRICT, usano il nuovo `STARK_ORCHESTRATED_PAPER_PLAN_V1`: stessi gruppi espliciti trial/clock/readiness/health/owner/risk/resource del piano legacy, più `instrument_context`, `domain_binding`, `predecessor_ref`, `initial_accounting`, `derivation_ref`, `orchestrator_binding`. Il domain binding deve essere coperto dal consenso anche in STRICT. Validatore strict separato; il controllo ETH del legacy **rimane**. Estrarre validatori condivisi solo con equivalenza negativa del legacy, mai «sostituire symbol con ETH per far passare validate».

`domain_binding` comprende path canonico e domain ID, identità registry consenso e policy di successione. Il plan hash copre anche questi campi nel nuovo piano. Il result relega le misure runtime non preconoscibili (Q0, source ID, GENESIS, native session ID) nel lifecycle con collegamento al plan hash; mai usarle come fake fixture per autorizzare.

Key set del runner plan proposto: tutti i `PLAN_KEYS` legacy salvo il valore di `schema`, più `mode`, `instrument_context`, `domain_binding`, `predecessor_ref`, `initial_accounting`, `derivation_ref`, `orchestrator_binding`, `qualification_trial_ref`. Opzionali solo le due chiavi legacy `trade_id_store` e `multi_epoch`. `qualification_trial_ref` è null nelle campagne ordinarie. `orchestrator_binding` ha esattamente domain/campaign/decision IDs, config SHA e launch generation; nessun start permit. `initial_accounting` contiene tutti e sei i campi Accounting; base/quote dei legacy owner_inputs devono concordare esattamente, non prevalere per merge. Schema e contesti sono stretti, ogni inconsistenza rifiuta.

Preflight esterno, sotto lease globale: hash e schema, admission tecnica/economica, TTL, output non esistente e fuori repo, dominio canonico, predecessore verificato, input/config invariati, runtime facts verificabili, no stop, budget disco/RAM/tempo e nessun processo precedente unresolved. Non consuma consenso.

Preflight nativo del runner: runtime attestation **prima** di directory/network/journal del trial; verifica e reservation del consenso; nuovo feed pubblico e Q0; metadata refresh e confronto di **tutti** i campi economicamente/tecnicamente usati, non solo tick/amount step; bootstrap bounded; MarketReadiness; inizializzazione Recovery e verifica predecessori sotto la sua lease; conversione backlog bounded; singolo preflight Health/venue/Risk/Clock/forecast sul frontier posseduto; arming barrier; ciclo. Il report esterno non autorizza l'arming né sostituisce il controllo senza yield sul feed thread.

Se cambia un vincolo metadata o un campo di permesso/filter, non si «ripara» il piano: `REFRESHED_VENUE_DIFFERS_FROM_PLAN`. Campi raw irrilevanti possono variare soltanto se esclusi esplicitamente dal compatibility digest e conservati comunque nell'evidenza. Fixture attestation/clock non vengono mai accettate in public mode.

### 5.2 Consenso: limite intenzionale dell'autonomia

Il sistema sceglie e propone autonomamente la coppia. Può avviare automaticamente **solo quel piano** dopo che l'operatore ha depositato un consenso valido; non genera, firma, modifica o rinnova consensi. Nessuna autorizzazione di campagna, wildcard simbolo o «fino a revoca» è compatibile col contratto attuale.

Il consenso legacy contiene uno statement esatto che nomina ETH/USDT: `verify_consent` e `authorize_execution` **non** possono essere riutilizzati come permesso di un'altra coppia. Restano invariati sul percorso legacy. Per il nuovo schema si propone separatamente `STARK_ORCHESTRATED_CONSENT_V1`, con key set esatto: `schema`, `statement`, `execution`, `symbol`, `instrument_context_sha256`, `domain_id`, `plan_sha256`, `runtime_manifest_sha256`, `not_after_wall_ms`, `operator`. `execution` resta PAPER_SIMULATED_ONLY; statement fisso revisionato dichiara una sola sessione simulata sullo strumento/dominio/piano/runtime legati dai campi, senza endpoint privati o capitale reale. Il testo fisso va approvato insieme al nuovo contratto; non viene creato alcun file di consenso da questa specifica o dal planner.

Testo fisso **proposto per revisione**, non valido come consenso nel codice attuale:

> I explicitly authorize exactly one supervised STARK trial with SIMULATED Paper execution on the public MEXC SPOT instrument, domain, plan and runtime bound in this consent. No real order, no private endpoint, no credentials.

API proposta `verify_orchestrated_consent(consent, plan, runtime_ref, now)` confronta tutti i campi con i fatti attestati, usa lo stesso controllo di scadenza/operatore e restituisce il digest canonico dell'intero consenso. Non accetta consensi legacy, wildcard, più simboli o piani. La facade `authorize_orchestrated_execution` riusa **senza modificarla** `reserve_consent` sul risultato verificato e la stessa runtime attestation; nessuna auto-conversione di un consenso ETH. Finché questo contratto separato non è approvato e qualificato il nuovo runner Paper, anche se pianificato, resta disabilitato; Research/Shadow non ne hanno bisogno.

Il cambiamento di root del codice cambia anche il default sibling registry: il nuovo contratto deve usare l'unico registry configurato esplicitamente, risolto e bound al dominio. Registry nuovo/mancante non viene inizializzato dal coordinatore. Il parent non riserva il consenso: altrimenti il child lo troverebbe consumato.

Ordine: preflight esterno → persist `LAUNCH_INTENT` → spawn child → attestation → native consent reservation → directory/feed/owner → native arming. Il parent può aver scritto artefatti di pianificazione prima del consenso; il divieto «prima di effetti» si riferisce agli effetti di acquisizione/esecuzione del runner, come oggi. Ogni errore successivo alla reservation lascia il consenso consumato e non ne autorizza retry.

### 5.3 Idempotenza e protocollo del runner proposto

`launch_key = sha256(canonical({domain_id, decision_id, runner_plan_sha256, output_path, generation}))`. ID deterministico dagli input, non dall'ora di retry. Sotto lock:

1. Se esiste già intent con key: restituisci stato noto, **non spawnare**.
2. Scrivi/fsync intent con expected predecessor, output, config/code/runtime/consent refs e `PENDING_EFFECT`.
3. Avvia un solo processo figlio con argv lista, `shell=False`, runtime qualificato, `-E -s -B`; nessuna venv alternativa.
4. Child pubblica `RUNNER_ACCEPTED`, poi progress snapshots bounded per sequence, `GENESIS_BOUND`, `ARMED`, stop/halt e final refs. Sono osservazioni; i marker del parent non possono creare un certificato CLEAN.
5. Terminal record contiene exit, stop, native halt ref, journal/genesis, evidence hashes e risultato di verifica. Il solo PID/exit code non basta.

API proposta del thin adapter: `run_orchestrated_session(plan, output, consent, consent_registry, control_channel, progress_sink)`. Scompone il cablaggio di `run_supervised_paper`, non duplica il ciclo `SupervisedTrial`/`EpochSupervisedTrial`. Solo stop command versionato e osservazioni immutable attraversano IPC; nessun MarketState, owner o ordine. Messaggi malformati, channel closure/liveness parent perduta e sequence regressiva chiudono aperture e richiedono arresto nativo; se ciò non è eseguibile in sicurezza → quarantena. Nessuna ripartenza child.

Stop cooperativo `STOP_AFTER_CYCLE`: sticky e osservato fra cicli, usa il drain già posseduto (`request_clock_drain` per multi-epoch; facade nativa equivalente della OpeningWindow per single-epoch). Stop urgente usa ControlInputs/manual kill nativo e accetta esito HARD_STOP/quarantena; non promette CLEAN. Un watchdog terminale non tenta cancel/flatten fuori owner. Limiti di shutdown espliciti; processo non responsivo→operator intervention, mai liberazione logica del dominio per lanciare altro.

## 6. Dominio Recovery e successione

### 6.1 Layout e lock

```text
<DOMAIN_ROOT>/DOMAIN.json                    identita e policy immutabili
<DOMAIN_ROOT>/control/                      lease globale, lifecycle e intents
<DOMAIN_ROOT>/recovery/                     root STABILE del RecoveryCoordinator
  .ownership.lock                          lease nativa esistente
  .session_lineage.jsonl                    lineage nativo esistente
  session-<native-id>/journal.sqlite3       retained, non potato
<EVIDENCE_ROOT>/<launch-key>/               directory nuova per runner, fuori repo
<ARCHIVE_ROOT>/session-<native-id>/          D-LR-10
<CONSENT_REGISTRY>/                         registry unico fuori repo e trial
```

Il control plane può riusare `SessionLease` come primitive su `control/ownership/`, separata dalla root `recovery/`: non collocare file control dentro recovery, che rifiuta entry non riconosciute. Il parent mantiene la lease control per tutta l'iterazione e il child acquisisce quella nativa Recovery. Ordine lock sempre control→recovery; nessun codice acquista control da dentro Recovery. Una nuova istanza che vede un intent non terminale non prova a rubare o ricreare root/lock.

Tutti gli avvii **gestiti** usano questa root. La V1 locale non controlla runner legacy indipendenti lanciati manualmente in altre root; migrazione/configurazione operativa deve designare un solo dominio e sospendere avvii paralleli esterni. Nessuna promessa di esclusione globale cross-host.

Facade Recovery proposta `inspect_successor(domain_root, policy_ref, expected_predecessor)` produce una vista read-only verificata per il planner, **senza** autorizzare o adottare owner. `initialize_fresh_session` nel percorso opt-in riceve la stessa expectation (native session ID, final record/seal/certificate hashes oppure EMPTY_DOMAIN) e la ricontrolla sotto lease prima di creare GENESIS. Se il dominio è avanzato fra ispezione e start, rifiuta `PREDECESSOR_CHANGED`; non ricalcola il saldo nel piano già consentito. L'autorità fresh resta privata al Coordinator.

### 6.2 Capacità senza cambiare il contratto: STRICT_SAME_SYMBOL

Dominio inizializzato per un simbolo, stesso Risk fingerprint e fee hypothesis. Recovery richiede lo stesso Accounting finale come iniziale successivo. Il planner legge tale snapshot verificato e non azzera i campi. Se builder frozen richiede capitale/P&L iniziali diversi: `CAPITAL_CONTINUITY_PROFILE_CONFLICT`, NO_SESSION/operator review; non scegliere root nuova.

Questa capacità è utile per Research/Shadow e Paper controllato, ma **non soddisfa la rotazione fra coppie**. Non viene presentata come piena qualificazione multi-symbol. Una run con fill residuo resta terminale/quarantinata anche se il sistema vorrebbe rivalutare.

### 6.3 Estensione separata proposta: FLAT_USDT_SUCCESSION_V1

Questa è una **proposta di nuovo contratto nativo**, non un'eccezione all'attuale `_verify_previous`. È indispensabile alla piena rotazione automatica richiesta e fa parte della specifica da revisionare. Deve essere approvata esplicitamente prima del relativo coding; finché non lo è la release capability resta STRICT e ogni cambio simbolo è rifiutato.

Ownership: Recovery implementa e verifica la transizione; orchestration si limita a richiederla. Solo domini nuovi dichiarati con questa policy; nessuna migrazione automatica di legacy history. Quote/Risk/OMS/Paper economics, checkpoint v4 e container 4/7 restano invariati nel significato.

Precondizioni atomiche sotto lease nativa:

1. Tutta la lineage valida, nessuna cartella orfana/quarantena/tail ambiguo; CLEAN nativo del predecessore; final witness e replay verificati usando il suo **identico** config fingerprint. Non prendere un RiskConfig arbitrario dall'input per «far passare» la storia.
2. Hash della configurazione Risk e fee hypothesis del predecessore = quelli fissati nel domain policy; next config uguali. V1 rifiuta cambio Risk/fee fra sessioni, anche se consentito da un ipotetico metadata diverso. Estensioni a configurazioni eterogenee sono future.
3. Nessun ordine active/pending, nessun evento operativo irrisolto; Accounting base=0, average_cost=null, quote finita nonnegativa, latch NORMAL. Nessuna tolleranza dust o cambio di mark.
4. Predecessore e successore spot USDT con market ID/quote verificati nel registry; nuovo simbolo PUBLIC_PAPER qualificato per il piano/profile, oppure CAUSAL_SHADOW in modalità senza effetti. Durante Q8/Q9 soltanto, è ammesso il trial di qualificazione nominato e one-shot del §4.2 con prerequisiti verificati e scopo bound nel piano; mai in campagna ordinaria. Questa ammissione non promuove il registry né sostituisce il consenso.
5. `new_accounting = old_final_accounting` salvo `symbol=next_symbol`; **quote_quantity, realized_pnl e fees_paid_quote devono rimanere identici Decimal**, base=0 e average_cost=null. Nessuna conversione valuta/valore. Stesso simbolo produce identità completa. Risk di sessione riparte soltanto secondo `start_risk_session` già previsto, mentre le metriche economiche di campagna conservano la continuità.
6. Il nuovo profilo derivato ammette esplicitamente tale Accounting iniziale; capitale strategico e notional sono limitati dalle stesse regole, non riottimizzati dopo P&L.

Witness proposto `STARK_FLAT_USDT_SUCCESSION_WITNESS_V1`: domain ID/policy hash, predecessor native ID/genesis/final record/seal/certificate/config refs, old/new instrument context hash, old/new accounting completi, transform ID `ZERO_BASE_SYMBOL_REBIND`, decision/runner plan hash, native successor ID. Non contiene nuovi saldi computati dal control plane.

Persistenza: Recovery estende opt-in la configurazione GENESIS con `succession_contract` e `predecessor_witness`. La nuova lineage row versione 2 ha esattamente `version`, `session_id`, `predecessor_id`, `genesis_sha256`, `succession_contract_sha256`, `predecessor_witness_sha256`; contract hash è sempre richiesto, predecessor ID/witness hash sono null solo per il primo GENESIS del dominio. Il certificato CLEAN opt-in versione 5 ha esattamente `version`, `session_id`, `genesis`, `last_record`, `lineage_sha256`, `seal`, `final_witness`, `last_checkpoint`, `clock_mode`, `clock`, `barrier_complete`, `succession_contract_sha256`, `predecessor_witness_sha256`. `clock_mode` discrimina SINGLE/MULTI; SINGLE richiede clock e barrier_complete null, MULTI richiede lo stesso contratto di Clock/carry del certificato 4. Se ci sono cicli: checkpoint v4, last_checkpoint e seal/witness verificati; se GENESIS-only Shadow: last_record=genesis, seal/last_checkpoint null, final_witness uguale agli owner iniziali verificati e nessuna barriera inventata. Validators legacy restano esatti per versioni 1..4. `verify_lineage`, `_verify_previous`, streaming replay/history inspection e offline halt verification devono riconoscere **insieme** queste versioni prima di accettarne una.

Ordine native: verifica predecessore → prepara witness puro → directory successor + GENESIS durable che lo contiene → append/fsync lineage v2 → conferma bytes e ownership → autorizzazione fresh. Crash in qualunque punto lascia directory/unacknowledged lineage senza CLEAN e impedisce nuove sessioni. Nessuna adoption o completamento automatico del successore. Certificato 5 attesta soltanto un successor arrivato al suo halt verificato; non può essere scritto dal planner.

Non serve nuovo database/ledger capitale: la chain Accounting e i witness sono il ledger; il control plane conserva refs, mai una copia autorevole sostitutiva. La copia in un report non permette a Recovery di saltare journal/seal. Va qualificato anche il caso di stessa coppia con P&L/fee nonzero e base zero.

Il derivato `STARK_ORCHESTRATED_RESEARCH_POLICY_V1` conserva formule, QuoteConfig, InventoryConfig, RiskConfig, timing/latency, maker policy, Health e fee scenario del parent. Allowlist dei soli cambi: identificatore profilo/schema; instrument context/constraints verificati; binding dominio/piano; Accounting iniziale da witness; declaration della durata entro envelope qualificato e long-run keys già dichiarate. Un cambio di soglia economica o Risk richiede un'altra proposta e non è parte di questa V1. Il derivato non porta il marker frozen FWD_L_SAFETY_V2.

## 7. Macchina a stati, restart e failure policy

```mermaid
stateDiagram-v2
  [*] --> BOOT_SAFE
  BOOT_SAFE --> IDLE: dominio e stato coerenti
  BOOT_SAFE --> QUARANTINED: avvio possibile o storia ambigua
  IDLE --> DISCOVERING
  DISCOVERING --> OBSERVING
  OBSERVING --> EVALUATING
  EVALUATING --> NO_SESSION: nessun candidato
  EVALUATING --> PLANNING: candidato ammesso
  PLANNING --> WAIT_AUTHORIZATION: Paper
  PLANNING --> PREFLIGHT: Shadow
  WAIT_AUTHORIZATION --> PREFLIGHT: consenso disponibile e dati validi
  WAIT_AUTHORIZATION --> NO_SESSION: scadenza o revoca
  PREFLIGHT --> LAUNCH_PENDING: controlli esterni superati
  PREFLIGHT --> NO_SESSION: rifiuto senza effetti
  LAUNCH_PENDING --> ACTIVE: native arming Paper o osservazione disabled
  LAUNCH_PENDING --> VERIFYING: rifiuto child certo senza sessione attiva
  LAUNCH_PENDING --> QUARANTINED: ambiguita
  ACTIVE --> DRAINING: cutoff, stop cooperativo, budget
  ACTIVE --> HALTING: fault terminale
  DRAINING --> HALTING
  HALTING --> VERIFYING
  VERIFYING --> ARCHIVING
  ARCHIVING --> COOLDOWN: risultato CLEAN e verificato
  ARCHIVING --> QUARANTINED: non CLEAN o evidenza insufficiente
  NO_SESSION --> COOLDOWN
  COOLDOWN --> REEVALUATING: tempo minimo trascorso
  REEVALUATING --> DISCOVERING: budget e storia consentono
  REEVALUATING --> STOPPED: limite o stop manuale
  QUARANTINED --> STOPPED: operatore chiude senza riavvio
```

Research finisce dopo EVALUATING con `RESEARCH_COMPLETE` registrato come NO_SESSION operativo, poi cooldown/stop. Shadow ha `ACTIVE(activity=OBSERVING_DISABLED)` con GENESIS e osservazioni, ma nessun arming Paper/START/route/advance. Il passaggio LAUNCH_PENDING→ACTIVE non è ottenuto dal solo stato del parent: richiede il marker nativo coerente.

### 7.1 Transizioni e autorità

| Stati | Nuova sessione possibile? | Comportamento |
|---|---|---|
| IDLE / REEVALUATING | solo attraverso nuovo ciclo completo | nessun launch diretto, controlli di dominio e budgets prima di discovery |
| DISCOVERING / OBSERVING / EVALUATING / PLANNING | no | solo pipeline; stop senza owner consente chiusura pulita del control plane |
| WAIT_AUTHORIZATION | no | persist attesa, nessuna poll loop aggressiva; scadenza finita e piano invalidato se dati scadono |
| PREFLIGHT | no | un controllo esterno; nessun loop fino a ottenere PASS |
| LAUNCH_PENDING / ACTIVE / DRAINING / HALTING | no | un solo start intent; nessun ranking concorrente, simbolo fissato |
| VERIFYING / ARCHIVING | no | l'halt del runner non è fine dell'iterazione; preservare lock e hold fino all'esito |
| NO_SESSION / COOLDOWN | no | report motivato; attesa fino alla deadline, poi reevaluation |
| QUARANTINED | mai automaticamente | evidenza preservata, hold; la sola rimozione di un file o scadenza TTL non sblocca |
| STOPPED | no | comando esplicito operatore per nuova campagna/controllo; non resume automatico |

Risoluzione operatore non scrive CLEAN o consensi retroattivi. Per una quarantena nativa l'attuale contratto non prevede recovery/adoption della sessione: la risoluzione è una revisione separata con prove, non un bottone `force_resume`. Non cancellare il predecessore. Una nuova campagna non annulla i vincoli del dominio.

### 7.2 Matrice dei fault

| Evento | Azione nativa/control plane | Classificazione e successione |
|---|---|---|
| nessun candidato, unqualified, fee/economic scope insufficiente | NO_SESSION, reasons per simbolo | cooldown bounded; nuova valutazione possibile |
| dati selector mancanti/vecchi/contraddittori | decisione negata; nessuna imputazione | refresh una volta nella successiva iterazione, budgets rispettati |
| bootstrap/readiness/metadata fail prima di GENESIS | child termina, consenso eventualmente già speso | verifica no effetti/nessun owner e chiusura feed; nuova decisione solo se terminale dimostrato; nuovo consenso |
| failure fra reservation, output e GENESIS | nessuna retry | se fatti non dimostrano chiusura completa→quarantena; receipt resta consumata |
| native feed fault/Clock incoerente/expiry/HARD_STOP | owner mantiene fail-closed, stop/halt secondo contratto | stato effettivo e certificato decidono; quarantena se non CLEAN, niente fallback |
| margine Clock/drain reserve o disk projection insufficiente mentre ancora operativo | sticky close openings, drain nativo entro reserve | nessuna estensione di durata/deadline; CLEAN solo se nativo e verificato |
| A4 full/conflict/corruption, evidence cap o disk full effettivo | fail-stop, preservare artefatti | nessuna eviction o cleanup; quarantena/evidence insufficient |
| ordini pending o base residua alla fine | halt rifiuta CLEAN | QUARANTINED, nessun cambio simbolo/nuovo capitale |
| provisional lento | marker non ancora final, contatore bounded/backlog monitor | nessuna cancellazione basata sul marker; budget può richiedere drain; child closure finita |
| provisional REFUSED, archivio corrotto, replay mismatch | stop se ancora attivo al safe boundary; preserva hold | UNQUALIFIED/QUARANTINED anche se exit 0 |
| stop manuale cooperativo | drain, halt e verifica | dopo archiviazione STOPPED, mai reevaluation automatica |
| kill urgente o processo non responsivo | manual kill nativo se accessibile, nessun cancel esterno | quarantena, eventuale intervento sul processo, nessun secondo avvio |
| esauriti tentativi/durata/no-session consecutivi | STOPPED con reason | nessun cooldown infinito o campagna autorinnovata |

### 7.3 Stato durevole e restart

`control/events-<generation>.ndjson` è la fonte dello stato del control plane; righe canoniche con sequence, previous digest, event kind, from/to, references e timestamp UTC più boot-local monotonic. Append singolo writer, write completo + flush + fsync; snapshot atomico è cache derivata e contiene ultimo sequence/hash. Snapshot ahead/behind non si considera autorità; si verifica contro log. Troncamento/corruzione/gap/fork→quarantena, nessuna riparazione automatica.

`control/start-intents/<launch-key>.json` create-exclusive/fsync è il write-ahead anti-doppio-avvio, riconciliato con log, receipt, output, native lineage e risultati. Un intent esistente senza terminal record valido è sospetto anche se PID non esiste. Root con symlink/reparse alias non autorizzato, domain ID/path mutato o registry diversa→rifiuto. DOMAIN.json viene inizializzato solo da operatore prima della campagna.

Restart con lease libera:

- Nessun intent unresolved e ultimo stato prima di LAUNCH_PENDING: invalida snapshot temporali/piani non ancora avviati; riparti da IDLE dopo verifiche, contando i tentativi già spesi. WAIT_AUTHORIZATION non consuma consenso ma non resuscita un piano stale.
- Qualsiasi intent che potrebbe aver prodotto effetti, ACTIVE/DRAINING/HALTING o risultato terminale mancante: QUARANTINED. Non assumere che OS lock liberata significhi inventario risolto.
- VERIFYING/ARCHIVING con child certamente terminato, native CLEAN e tutti i refs presenti: si può ripetere **soltanto** verifica/archivio idempotente per gli stessi byte, senza acquisizione/esecuzione; divergenza→quarantena.
- COOLDOWN: ricalcola attesa da UTC persistito con verifica di clock e tempo minimo; clock regression→safe stop. Monotonic persistito non sopravvive al boot.

Windows non fornisce directory fsync tramite le primitive attuali: crash del processo e tagli logici sono qualificabili; power-loss fisico rimane non qualificato. V1 non promette ripartenza unattended dopo power loss; boot in dubbio è chiuso. Il log hashato rileva corruzione accidentale, non sostituisce un'autorità contro amministratore ostile.

Rotazione control log per campagna finita: terminal segment + manifest fsync, segmento successivo con previous hash e witness campagne precedenti. Non cancellare log necessario a ricostruire start intents e contatori. Lo stato corrente mantiene solo riferimenti/counts bounded; replay streaming, niente lista di tutti gli eventi in RAM.

## 8. Contratti degli artefatti

### 8.1 Regole comuni normative

Ogni nuovo artefatto usa envelope `schema`, `artifact_id`, `scope`, `created_at_utc`, `producer`, `inputs`, `payload`. Scope: `EXAMPLE_ONLY | OFFLINE_FIXTURE | PHYSICAL_FIXTURE | PUBLIC_RESEARCH | PUBLIC_SHADOW | PUBLIC_PAPER`. `producer={code_sha, source_manifest_ref, config_ref, runtime_ref}`; runtime può essere null solo se il tipo non richiede runtime operativo. Ref è esattamente `{path, sha256}` con path canonico o repository-relative per sorgenti, digest lower-hex64 dei byte. L'input di un artefatto non può riferirsi a contenuti futuri o a se stesso.

Hash dell'artefatto fuori dall'envelope in Ref per evitare self-hash; plan/decision IDs derivano dal payload semantico canonico senza timestamp diagnostici. Byte hash per conservazione; canonical digest separato per consenso e identità semantica. Riusare `canonical_sha256` (JSON sorted, separators comma/colon, allow_nan=False); i float del selector rimangono numeri finiti con round-trip JSON e versione Python pinned. Le nuove quantità monetarie sono stringhe Decimal canoniche; l'oggetto nativo riceve tipi esatti, non bool-as-int.

Unknown schema/field, duplicate key, NaN/Inf, ID duplicati, input hash mismatch e ref assente richiesto→rifiuto. Validatori in contracts.py devono avere key sets esatti per versione e discriminated unions per mode/outcome. Niente default che promuova null/UNKNOWN. Gli artefatti legacy mantengono formato originale: wrapper punta ai byte, non ne riscrive status o score.

| Artefatto / schema proposto | Payload obbligatorio e significato |
|---|---|
| **Market Universe Snapshot** `STARK_UNIVERSE_SNAPSHOT_V1` | `raw_universe_ref` dell'exporter esistente, `source_version`, `generated_at_utc`, `expires_at_utc`, `markets` con identity/capabilities, `gate0_counts`, `history_refs`, `metadata_completeness`, `acquisition_status`. Lo snapshot strutturale non contiene spread/volume come fatti cached |
| **Pair Selection Report** `STARK_SESSION_SELECTION_V1` | `evaluation_plan_ref`, `legacy_report_ref`, `universe_ref`, `prescreen_ref`, `membership`, `excluded_members` con reason, `window_clock_basis`, `window_brackets`, `profiles`, `results`, `cohort_hash`, `quality_status`, `expires_at_utc`, `score_semantics=RELATIVE_COHORT_NOT_EXPECTED_PROFIT`; R2 refs opzionali dichiarati, non inventati |
| **Eligibility Decision** `STARK_ELIGIBILITY_V1` | `instrument_key`, `selection_ref`, `qualification_entry_ref`, `context_ref`, `gates` §3, `required_gates`, `eligible`, `reason_codes`, `evidence_scope`, `economic_status`, `expires_at_utc`. Una decisione per ciascun risultato, anche se rank assente |
| **Session Decision Manifest** `STARK_SESSION_DECISION_V1` | `decision_id`, `mode`, `outcome=CANDIDATE_SELECTED/NO_SESSION`, `ordered_candidates`, refs eligibility e rank, `selected_instrument`, `reason_codes`, `policy_ref`, `domain_ref`, `predecessor_ref`, `evaluation_at_utc`, `expires_at_utc`. Se NO_SESSION selected=null e nessun SessionPlan è prodotto; candidate non è START. Il piano futuro riferisce la decisione, mai un riferimento circolare |
| **Session Plan** `STARK_SESSION_PLAN_V1` | `decision_ref`, `runner_plan_ref`, `runner_plan_canonical_sha256`, `instrument_context_ref`, `policy_derivation_ref`, `mode`, `domain_ref`, `predecessor_ref`, `initial_accounting_ref`, `authorization_requirement`, `resource_envelope_ref`, `planned_limits`, `expires_at_utc`, `qualification_refs`; nessun Q0 live precalcolato |
| **Session Lifecycle Record** `STARK_SESSION_LIFECYCLE_V1` | `sequence`, `previous_sha256`, `domain_id`, `campaign_id`, `generation`, `event_id`, `kind`, `from_state`, `to_state`, `launch_key` nullable, `native_session_id` nullable, `boot_id`, `monotonic_ns`, `utc`, `reason_codes`, `facts_refs`; kind ammesso per ogni arco, non arbitrary state set |
| **Session Qualification Report** `STARK_SESSION_QUALIFICATION_V1` | `plan_ref`, `launch_ref`, `native_session_ref`, `halt`, `recovery_state`, `closure`, `evidence_verification_ref`, `native_replay_ref`, `resource_verdict`, `technical_verdict`, `economic_verdict`, `successor_eligible`, `release_scope`, `problems`, `archive_ref` nullable prima di archiviazione; distinto dai gate di release globali |
| **Performance & Economic Feedback** `STARK_SESSION_FEEDBACK_V1` | `plan_ref`, `qualification_ref`, `instrument`, `window`, `technical_metrics`, `economic_metrics`, `initial_final_accounting_refs`, `fee_hypothesis_ref`, `capital_and_risk_usage`, `model_limitations`, `sample_counts`, `censoring`, `missing_reasons`, `economic_status`, `policy_updates=[]` in V1 |
| **Orchestrator State / Recovery Manifest** `STARK_ORCHESTRATOR_STATE_V1` | `domain_ref`, `campaign_ref`, `state`, `generation`, `event_tail_ref`, `active_launch_ref`, `predecessor_ref`, `budget_counters`, `stop_latch`, `cooldown_until_utc`, `pending_work_refs`, `unresolved_refs`, `snapshot_sequence`; è cache, non sostituto di lease/lineage/native CLEAN |

Contratti supplementari indispensabili: `EvaluationPlan` (membership/config/window/limits before observation), `PreflightReport` (stage e facts per gate), `InstrumentContext`, `QualificationEntry`, `DomainPolicy`, `SuccessionWitness`, `RunnerResult` (typed stop, native refs e closure) e `PolicyDerivation` (parent bytes hash, allowed diff, scope). Tutti hanno gli stessi principi envelope e validazione; non si introducono tabelle di un DB nuovo.

### 8.2 Configurazione di campagna

`OrchestratorConfig` strict/versionata contiene: mode; domain/evidence/archive/registry paths e ID; policy e qualification registry refs; evaluation membership policy; selector config ref a otto campi; tutte le TTL §3.3; resource admission; `succession_mode`; finite limits; `economic_policy`; stop channel; archive/retention policy ref. Nessuna chiave real execution. Mancanza o zero di un limite richiesto→rifiuto (cooldown può essere zero solo in fixture, mai public mode).

Configurazione per simbolo è un'entry nominata che riferisce context/constraints/qualification/fee scenario. Niente fallback silenzioso ai parametri ETH; capitale iniziale deriva dal dominio, non dalla entry. Config cambia solo fra campagne con nuova decisione e manifest; un reload durante ACTIVE può soltanto richiedere stop, non cambiare la sessione.

La configurazione operativa deve fornire valori qualificati; i tre documenti **non** inventano soglie profittevoli né TTL «ottimali». Assenza di tali valori è un errore esplicito `POLICY_INCOMPLETE`, non un TODO da completare dal coding agent.

### 8.3 Esempi concreti, esclusivamente illustrativi

Gli zeri nei digest sotto indicano fixture senza artefatti esistenti. `EXAMPLE_ONLY` è un rifiuto obbligatorio per qualsiasi runner pubblico. Non sono consensi o piani eseguibili.

Decision Manifest con vincitore del ranking non qualificato e nessun fallback:

```json
{
  "schema": "STARK_SESSION_DECISION_V1",
  "artifact_id": "example-decision-0001",
  "scope": "EXAMPLE_ONLY",
  "created_at_utc": "2026-10-17T16:00:00Z",
  "producer": {
    "code_sha": "e2b0702f0728517e54c13e960f19e30801b1cc99",
    "source_manifest_ref": {"path": "fixture/sources.json", "sha256": "0000000000000000000000000000000000000000000000000000000000000000"},
    "config_ref": {"path": "fixture/config.json", "sha256": "0000000000000000000000000000000000000000000000000000000000000000"},
    "runtime_ref": null
  },
  "inputs": [
    {"path": "fixture/selection.json", "sha256": "0000000000000000000000000000000000000000000000000000000000000000"}
  ],
  "payload": {
    "decision_id": "example-decision-0001",
    "mode": "PAPER",
    "outcome": "NO_SESSION",
    "ordered_candidates": [
      {"instrument": "MEXC:SPOT:AAAUSDT", "rank": 1, "score": 1.0, "eligibility_ref": {"path": "fixture/aaa-eligibility.json", "sha256": "0000000000000000000000000000000000000000000000000000000000000000"}},
      {"instrument": "MEXC:SPOT:ETHUSDT", "rank": 2, "score": 0.5, "eligibility_ref": {"path": "fixture/eth-eligibility.json", "sha256": "0000000000000000000000000000000000000000000000000000000000000000"}}
    ],
    "selected_instrument": null,
    "reason_codes": ["AAA:INSTRUMENT_NOT_QUALIFIED", "ETH:PUBLIC_PAPER_SCOPE_NOT_QUALIFIED"],
    "policy_ref": {"path": "fixture/policy.json", "sha256": "0000000000000000000000000000000000000000000000000000000000000000"},
    "domain_ref": {"path": "fixture/DOMAIN.json", "sha256": "0000000000000000000000000000000000000000000000000000000000000000"},
    "predecessor_ref": null,
    "evaluation_at_utc": "2026-10-17T16:00:00Z",
    "expires_at_utc": "2026-10-17T16:01:00Z"
  }
}
```

Session Plan Shadow (riferimenti a fixture complete, consenso assente):

```json
{
  "schema": "STARK_SESSION_PLAN_V1",
  "artifact_id": "example-shadow-plan-0002",
  "scope": "EXAMPLE_ONLY",
  "created_at_utc": "2026-10-17T16:02:00Z",
  "producer": {
    "code_sha": "e2b0702f0728517e54c13e960f19e30801b1cc99",
    "source_manifest_ref": {"path": "fixture/sources.json", "sha256": "0000000000000000000000000000000000000000000000000000000000000000"},
    "config_ref": {"path": "fixture/config.json", "sha256": "0000000000000000000000000000000000000000000000000000000000000000"},
    "runtime_ref": {"path": "fixture/runtime.json", "sha256": "0000000000000000000000000000000000000000000000000000000000000000"}
  },
  "inputs": [{"path": "fixture/selected-decision.json", "sha256": "0000000000000000000000000000000000000000000000000000000000000000"}],
  "payload": {
    "decision_ref": {"path": "fixture/selected-decision.json", "sha256": "0000000000000000000000000000000000000000000000000000000000000000"},
    "runner_plan_ref": {"path": "fixture/runner-shadow-plan.json", "sha256": "0000000000000000000000000000000000000000000000000000000000000000"},
    "runner_plan_canonical_sha256": "0000000000000000000000000000000000000000000000000000000000000000",
    "instrument_context_ref": {"path": "fixture/eth-context.json", "sha256": "0000000000000000000000000000000000000000000000000000000000000000"},
    "policy_derivation_ref": {"path": "fixture/derivation.json", "sha256": "0000000000000000000000000000000000000000000000000000000000000000"},
    "mode": "SHADOW",
    "domain_ref": {"path": "fixture/DOMAIN.json", "sha256": "0000000000000000000000000000000000000000000000000000000000000000"},
    "predecessor_ref": null,
    "initial_accounting_ref": {"path": "fixture/accounting.json", "sha256": "0000000000000000000000000000000000000000000000000000000000000000"},
    "authorization_requirement": "EXECUTION_DISABLED_NO_CONSENT",
    "resource_envelope_ref": {"path": "fixture/resources.json", "sha256": "0000000000000000000000000000000000000000000000000000000000000000"},
    "planned_limits": {"max_launches": 1, "max_session_duration_ms": 60000, "max_evaluations": 1},
    "expires_at_utc": "2026-10-17T16:03:00Z",
    "qualification_refs": [{"path": "fixture/eth-shadow-qualification.json", "sha256": "0000000000000000000000000000000000000000000000000000000000000000"}]
  }
}
```

Esempio di witness della trasformazione nativa, payload illustrativo (non certificato):

```json
{
  "transform_id": "ZERO_BASE_SYMBOL_REBIND",
  "old_accounting": {"symbol": "ETH/USDT", "base_quantity": "0", "quote_quantity": "998.75", "average_cost": null, "realized_pnl": "-1.25", "fees_paid_quote": "0.10"},
  "new_accounting": {"symbol": "AAA/USDT", "base_quantity": "0", "quote_quantity": "998.75", "average_cost": null, "realized_pnl": "-1.25", "fees_paid_quote": "0.10"}
}
```

Questi numeri mostrano continuità anche in perdita; non derivano da una sessione eseguita. Con base `0.00001`, pending cancel, fee config diversa o lack di nuova qualificazione, la trasformazione deve fallire. Nel modo STRICT anche la sola sostituzione del simbolo è vietata.

## 9. Monitoraggio, risultati, archivio e reevaluation

Il runner mantiene i controlli per ciclo nativi. Il supervisor legge progress bounded fuori dal percorso di decisione: identity, last checkpoint/epoch, sequence, stop reason, resource high-water e child liveness. Non calcola Health parallela né decide «feed healthy» dal solo heartbeat.

Risultato tecnico separato: `VERIFIED_CLEAN`, `VERIFIED_NOT_CLEAN`, `INSUFFICIENT_EVIDENCE`, `REPLAY_MISMATCH`, `RUNNER_UNRESOLVED`. Risultato economico: `NOT_MEASURED`, `CONDITIONAL_PAPER_MEASUREMENT`, `UNVALIDATED`, mai `PROFITABLE` automatico. `successor_eligible` richiede VERIFIED_CLEAN, closure coerente, evidence qualified, replay exact, risorse entro envelope, nessun hold bloccante e continuità supportata.

Feedback registra coverage/gaps, quote/no-quote/veto counts, START/route/feedback deadlines e lateness/max, rinnovi/barriere, peak memory, bytes/s e disco, fill/turnover, P&L realizzato/non realizzato/equity, fee, inventario residuo/peak e markout per orizzonte con counts/censura. Somme Accounting esatte; fee già nei cash flow non sottratte due volte. No fill o dati censurati→metriche null con motivi, non zero edge. Il P&L di una run Paper non addestra una nuova policy durante la campagna.

Dopo chiusura certa: `verify_halted_session_offline` + streaming evidence/native replay, poi `archive_closed_session` e `write_permanent_summary`. Aggiungere i manifest orchestrator come permanent refs/files con API `add_permanent`, perché PERMANENT_FILES attuale non li conosce. Verificare reread prima di segnare ARCHIVED. Sessioni non finali ricevono HOLD_INVESTIGATION; rilasci hold solo per decisione operatore tracciata. Retention usa plan/apply esistenti con recheck, non un nuovo cleaner.

Dettaglio D-LR-10 conservato 14 giorni dalla chiusura, permanent summary e journal di successione retained. Quando il dettaglio scade, dichiarare `DECISION_AUDIT_RETAINED; FULL_FEED_REPLAY_EXPIRED`: non promettere replay completo senza frame. Gli input campionati di selezione/report sufficienti a ripetere la decisione sono conservati come permanent (bounded per campagna); raw osservativo pesante segue policy dettaglio e scope di riproducibilità esplicito.

V1 non comprime automaticamente segmenti mentre ACTIVE: usa segment cap e drain budget esistenti; archivia/comprime dopo halt, riducendo contesa. La capacità di early archive esistente resta disponibile a strumenti separati ma il suo uso concorrente richiede benchmark dedicato. Provisional, se richiesto dal profilo, resta l'unico worker durante ACTIVE ed è quello già implementato.

Reevaluation parte solo da sessione verificata/archiviata e cooldown concluso o da NO_SESSION terminale senza effetti. Ricontrolla stop, deadline campagna, attempts, launches, quota disco retained e stato dominio. Invoca un ranking nuovo, non ricicla il precedente e non sceglie il secondo perché il primo era indisponibile. In Paper il nuovo piano si ferma nuovamente in WAIT_AUTHORIZATION: autonomia di analisi non implica autorità ricorrente.

## 10. Envelope di risorse e diagnostica

Il costo osservativo è circa O(N × campioni per finestra) per i buffer effettivi, non O(universo intero × durata campagna). Universe/history sono acquisizioni finite e sequenziali dove già previsto; numero di simboli e richieste è limitato dal piano e dalle prove. La capacità «tre simboli già esercitati» della Discovery non diventa un limite exchange universale; aumenti richiedono prove di connessione/rate limit.

Admission disco = retained journal totale + dettaglio held/unexpired + proiezione nuova evidenza + A4 file/rollback + journal/WAL growth + verifier work SQLite + copie archivio/compressione + stop/halt reserve. Riusare `admit_session` per la sua quota dettaglio e aggiungere le altre quote senza doppio conteggio. Mancanza stima qualificata→NO_SESSION. Nessuna cancellazione d'urgenza.

Nuovo profilo diagnostico: histogram/reservoir deterministic bounded per quantili diagnostici oppure campioni su file segmentato; count/max/sum esatti online; lista rinnovi bounded da max_epochs o output streaming. I report dichiarano se p99 è esatto o stimato. Non cambiare campionamento dei percorsi frozen. Memoria dello stato control O(current plan + bounded refs), replay del log streaming; storia retained su disco con cap di campagna.

Log strutturato per transizione e reason codes, con domain/campaign/decision/plan/launch/native-session IDs e hashes. Nessun dump credenziali, nessun log per tick aggiunto al critical path. Metriche di host misurate esternamente; fonte e costo del campionatore dichiarati. Release rifiutata se lavoro orchestrator causa deadline native mancate, anche quando p99 sembra buono.
