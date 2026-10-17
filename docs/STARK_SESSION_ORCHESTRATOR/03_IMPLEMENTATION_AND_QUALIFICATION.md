# STARK — Implementation & Qualification Blueprint

Proposta del 17 ottobre 2026; baseline `e2b0702f0728517e54c13e960f19e30801b1cc99`.

Questo documento pianifica l'implementazione; **questa attività consegna soltanto documentazione**. Contratti e nomi proposti sono definiti nel [design](02_COMPLETE_SYSTEM_DESIGN.md); prove del codice attuale nell'[audit](01_ARCHITECTURE_AUDIT.md).

## 1. Esito e confine V1

**GO alla revisione della specifica. NO-GO all'avvio autonomo Paper sulla baseline attuale.** Il codice contiene i proprietari necessari ma mancano integrazione del dominio persistente, lifecycle durevole, registry strumenti, contratto multi-symbol e qualificazione pubblica della composizione.

La V1 completa implementa Research/Shadow/Paper simulato, una sessione alla volta, selezione motivata oppure NO_SESSION, stop e quarantena, risultati verificati e rivalutazione bounded. L'automazione Paper si ferma prima di ogni nuovo avvio in attesa di un consenso umano distinto per il piano esatto: non è una capacità unattended indefinita.

Capacità di release dichiarate separatamente:

| Capacità | Ambito |
|---|---|
| `RESEARCH_ONLY` | discovery/selector, registrazione e NO_SESSION; nessun owner operativo |
| `SHADOW_QUALIFIED` | lifecycle e feed causale pubblico execution-disabled, per strumenti/profili/envelope qualificati |
| `PAPER_STRICT_SAME_SYMBOL` | sessioni simulate consentite, dominio e continuità nativa attuale, nessun cambio coppia |
| `PAPER_FLAT_USDT_SUCCESSION` | piena rotazione fra strumenti **solo** dopo approvazione e qualifica dell'estensione nativa §6.3 del design |

Una release Research o STRICT è utile ma non soddisfa la richiesta completa di rotazione autonoma. Non dichiarare «progetto completo qualificato multi-symbol» se il gate dell'estensione è assente. Il comportamento corretto resta NO_SESSION. L'approvazione di questo progetto non è consenso a un trial pubblico.

## 2. Tre macro-blocchi, un unico gate finale di integrazione

Q1..Q10 sotto sono pacchetti di evidenza tecnici, **non** dieci micro-fasi di implementazione o richieste di approvazione. I blocchi si possono sviluppare con fixture, senza rete e senza continue decisioni di design. Le sole decisioni sostanziali prima del coding sono elencate alla fine; le autorizzazioni Paper restano quelle imposte dal contratto nativo.

### Blocco 1 — Contratti, riuso discovery e decisioni deterministiche

**Componenti**:

- Creare `common/instrument_context.py`, `orchestration/contracts.py`, `instrument_registry.py`, `discovery.py`, `evaluation.py`, `decision.py`, `planner.py` e configurazioni versionate.
- Riutilizzare `research/discovery_manager.py`, `research/research_files/discovery_state.py`, `research/research_files/discovery_input_export.py`, gate e cache già presenti. Non aggiungere uno schema concorrente per lo stato Discovery e non mutare DISCOVERY_GATE_V1.
- Esporre eventualmente piccole funzioni pure condivise dai runner selector/exporter, preservando output e comportamento legacy. Il nuovo adapter osserva **esattamente** l'EvaluationPlan, senza secondo top-N implicito.
- Nuovo registry strumenti inizialmente deny-by-default per orchestrated Paper, entry ETH legacy con prove delimitate; fixture con due strumenti sintetici e uno unsupported.
- Definire e validare runner plan orchestrato e derivazione di policy, senza avviarlo. Legacy ETH builder/validator rimangono intatti nei risultati e nei rifiuti.

**Interfacce e responsabilità**: gli input immutabili entrano nelle API del design §2.1; Discovery produce fatti, evaluation profili/ranking, decision gate per candidato, planner piano completo. Tutti gli artefatti comuni hanno ref hashati e strict key sets. Il consenso non viene generato, e Q0/GENESIS non sono simulati come dati pubblici reali.

**Dipendenze**: codice selector/observer/exporter e state parser esistenti, manifesto config/policy; nessuna dipendenza dall'owner esecutivo mutabile. Il planner riceve solo un predecessore verificato o null per dominio vuoto.

**Invarianti**: I01, I03, I06, I07, I12, I14..I16. Coorte e config preregistrate; score relativo invariato; REPORT_PARTIAL nega l'ammissione; reject reason conservati anche per rank 1; confronto dati a clock basis definita.

**Test richiesti**: Q1, parti pure di Q2/Q3/Q10, diff del legacy runner/Discovery e fixture manifest. Le fixture dimostrano lo schema, non acquisizione o edge.

**Completato quando**: gli stessi input/clock iniettato producono identici decision/plan canonical hashes; nessun entry/capability mancante si trasforma in PASS; tutti i manifest campione diventano fixture validate; configurazione incompleta produce POLICY_INCOMPLETE. Nessun modulo di questo blocco può chiamare route/advance/ordine o rete al momento dell'import.

### Blocco 2 — Composizione causale, dominio persistente e lifecycle durevole

**Componenti**:

- Modificare opt-in decoder/driver, shadow snapshot, market event adapter, native Health/venue, lettori capture e replay per ricevere lo stesso InstrumentContext. Preserve legacy ETH constructor/default/reject contract; nessun supporto wildcard.
- Refactor di solo cablaggio del runner attuale in composizione condivisa, con nuova facade `run_orchestrated_session`; mantenere `run_supervised_paper` legacy e il suo schema V1. Non duplicare SupervisedTrial, EpochSupervisedTrial, OMS, Risk, PaperExchange o Accounting.
- Rendere il root Recovery esplicito, stabile e bound al dominio nuovo; l'output per trial rimane esclusivo e fuori repo. Configurare registry consenso unico, non sibling implicito dipendente dal clone.
- Solo dopo approvazione del contratto distinto, aggiungere verify/authorize del consenso orchestrato §5.2 del design, mantenendo statement e verifier ETH legacy invariati e riusando il registry one-shot nativo. Non riscrivere un vecchio consenso perché nomina la coppia sbagliata.
- Creare `state.py`, `controller.py`, `preflight.py`, `supervisor.py`, `results.py` e CLI finita. Log e start intents create-exclusive/fsync, lease control e nativa, typed progress/stop, restart policy e finite counters.
- Collegare admission e archivio D-LR-10 dopo halt, aggiungere i nuovi manifest ai permanent files, bounded diagnostic collectors del nuovo profilo. Provisional esistente opzionale secondo profilo qualificato, nessun altro worker concorrente.
- Se approvato separatamente, implementare **nel proprietario Recovery** `FLAT_USDT_SUCCESSION_V1`: witness, GENESIS opt-in, lineage v2 e clean certificate v5, con reader/writer/verifier aggiornati insieme. STRICT e legacy certificate 1..4 restano esatti. Senza approvazione, implementare rifiuto esplicito del capability flag e release limitata, senza improvvisare un altro percorso.

**Interfacce**: runner riceve piano completo, output, consenso/registry, canale stop e progress sink. Non riceve owner precreati, permit bool, Q0 simulata o callback che possa autorizzare RUNNING. Result Analyzer consuma native refs verificati; l'archivio non muta il journal di successione.

**Dipendenze**: blocco 1; Recovery fresh/domain lease/lineage; nativi SupervisedTrial e Clock; evidence streaming/A4/archive. L'eventuale nuova successione dipende dalla stessa evidence chain, non da un ledger del control plane.

**Invarianti**: I01..I16. Nessun bypass symbol test, mutate frozen, reset balances, resume owner, cancel dopo HALTED o riavvio da un intent ambiguo. Metadata refresher controlla tutti i campi supportati; native preflight resta singolo e causalmente sul feed thread.

**Test richiesti**: Q2..Q6 e primi benchmark Q7. Crash reali di processo attorno a write-ahead/spawn/receipt/GENESIS/lineage; fault injection native; sequenza completa con almeno due decisioni e alternanza qualificato/unqualified. Mutazioni obbligatorie M01..M24 sotto.

**Completato quando**: una fixture percorre selector→manifest→consenso fixture→runner nativo→drain→CLEAN→verifica→archivio→nuovo ranking, senza duplicare start. Una fixture con fill residuo si ferma e impedisce la seconda sessione. Crash ambiguo resta chiuso dopo restart. Successione cross-symbol funziona soltanto nella modalità esplicitamente estesa/qualificata.

### Blocco 3 — Qualificazione integrata, risorse e dossier di release

**Componenti**:

- Fixture end-to-end, crash/mutation harness e benchmark nei test/research esistenti più `orchestration/orchestration_tests/`.
- Report di qualificazione per strumento/profilo/runtime/envelope e release manifest, runbook di avvio/stop/ispezione. Nessun servizio scheduler.
- Aggiornamento registry soltanto con prove Q1..Q10 e decisione di review tracciata. Public Shadow e Paper sono campagne nuove, esplicitamente autorizzate quando eseguite; non fanno parte dell'attività documentale attuale.
- Runbook distingue output/evidence/root Recovery/consent registry; singolo dominio; verifica host quieto; budget retention; operatore presente nel Paper supervisionato; nessuna sessione successiva senza nuovo consenso.

**Dipendenze**: blocchi 1 e 2; runtime dedicato attestato e manifest immutabile; possibilità di acquisizione pubblica autorizzata; protocolli di prova preregistrati senza soglie economiche inventate.

**Invarianti**: tutti, incluse preservazione del parent economico e distinzione scope delle prove. Fixture accelerate non equivalgono a live; un successo ETH non qualifica ogni symbol o 24h.

**Test richiesti**: chiusura di Q1..Q10, regressione completa deterministica, mutation 100% sui mutanti richiesti e release review; nessun soak pesante prima di un piano approvato con risorse/durata.

**Completato quando**: **l'unico gate finale G-INTEGRATION** sotto produce un manifest GO per capability esatta, oppure NO-GO con blockers nominati. Non si rilasciano flag PUBLIC_PAPER in attesa di «sistemare dopo» serializzazione, consenso, replay o inventory.

## 3. Qualification protocol end-to-end

Ogni prova salva code SHA, config/hash, runtime facts, seed/clock fixture, argv, input hashes, output hashes, log, expected/actual, scope e reviewer. Gli expected sono preregistrati prima dell'esecuzione. Ogni risultato deve essere PASS/FAIL/NOT_RUN/NOT_EVALUABLE; non usare «passed by inspection» per codice non eseguito.

### Q1 — Decisione e contratti deterministici

**Scenari**: universo vuoto; tutti respinti; rank1 unqualified e rank2 admissible; ties; singleton score=1; reverse input order; duplicati; float nonfinite; JSON duplicate keys; score che cambia al mutare coorte; stessi input in due processi/seed; artifacts mutati dopo plan; TTL esattamente prima/al/dopo limite; clock futuro/regressivo; consenso atteso fino a expiry; PARTIAL, cleanup failure e contradictory metadata.

**PASS**: stesso payload semantico→identico hash in tutti i replay; tie/rank/score identici al selector nativo; NO_SESSION senza SessionPlan/START quando tutti respinti; zero Unknown→PASS; 100% expected rejections osservati; ogni scelta collega tutti gli input per digest. Nessun cross-cohort score trend usato per l'ammissione.

**Evidenze**: fixture input + output, digest table e confronto nativo. **FAIL blocca** tutte le capacità tranne eventuale analisi manuale; non tollerare selezioni non riproducibili.

### Q2 — Compatibilità dello strumento

Per ogni entry candidata: ETH regression e almeno un secondo strumento con caratteristiche di precisione/rate diverse **scelto da dati reali in fase di qualificazione**, senza presumerne ora il nome o supporto.

**Scenari**: channel/body/symbol congruenti e cross-symbol; alias/market ID mutato; private protobuf body; unknown/oversized fields; exact_float non preservabile; tiny/large values; tick/lot e rounding vicino al minimo; cost min/max, amount/price max dichiarati; percent-price e lastTrade stale; metadata missing/unknown filter/precisionMode; permission/delisting; fee hypothesis mismatch; capability assente/scaduta/revocata; entry con code/runtime incompatibile.

**PASS**: 100% riferimenti coerenti lungo decoder→Health→adapter→GENESIS→replay; zero eventi di altro simbolo ammessi; quantità e prezzi grid-aligned, rounding non aumenta capacità; ogni constraint richiesto viene verificato o rifiuta; legacy rifiuta ancora non-ETH; replay online/offline concordi per tutti gli eventi della fixture.

**Evidenze**: metadata raw e normalized digest, frame originali per scope pubblico, set negative, mapping matrix e report per entry. **FAIL blocca quella capability/strumento**; non estendere supporto per family inference. Non usare second symbol sintetico come prova live.

### Q3 — Autorità, start e restart

**Scenari**: consenso assente/malformed/expired/wrong plan/wrong runtime; copia della receipt; due processi che offrono lo stesso consenso; due processi con due consensi diversi ma stesso dominio; root alias/reparse non ammesso; registry mancante o diverso; receipt parziale; attestation invalida; output esistente; mutation del plan dopo preflight; parent crash/child vivo; child crash/parent vivo; PID riutilizzato; progress mancante o contraffatto; stato corrotto/troncato/snapshot ahead.

**PASS**: nei casi negati zero effetti vietati; runtime refuse prima di feed/directory del trial; reservation prima degli effetti Paper/acquisizione; al massimo un child e un native session start per launch key; zero overlap nel dominio anche con consensi diversi; ogni stato ambiguo al restart QUARANTINED; receipt mai resettata; nessun consenso emesso dal sistema. Il controllo deve contare invocazioni/effetti, non limitarsi all'exit code.

**Crash cuts obbligatori**: C01 prima/dopo append/fsync intent; C02 fra intent e spawn; C03 spawn prima del progress; C04 receipt O_EXCL prima/dopo scrittura/fsync; C05 directory prima GENESIS; C06 GENESIS prima lineage; C07 lineage write prima conferma; C08 arming prima/primo START; C09 route intent/COMMIT e feedback/CP (riusare harness native); C10 epoch prepare/commit/completion; C11 segment prepare/seal/manifest; C12 halt certificate prima terminal record; C13 verifica/archivio prima marker; C14 cooldown event prima snapshot. Eseguire cut prima e dopo ogni write boundary rilevante, non soltanto una eccezione all'inizio della funzione.

**Evidenze**: registro effetti, transcript di due processi, kill/cut locations, stato al reboot e native journal/receipt. **FAIL blocca Paper e Shadow gestita**. Il crash test non qualifica power-loss NTFS; quel limite resta dichiarato.

### Q4 — Controlli nativi e continuità

**Scenari**: Health unavailable/bad, stale book/lastTrade, feed invalid/generation replacement, Risk veto/hard stop/manual kill, pending_new timeout, pending_cancel valido poi scaduto, Clock insufficiente/expiry/renewal fail/barrier cut; aperture chiuse sticky; base residua anche piccolissima; ordine active o pending; tail dopo checkpoint; no clean cert; P&L e fees nonzero con base zero; quote negativa/nonfinite; nuovo simbolo o fee/Risk diverso.

**PASS**: ogni gate nativo mantiene action/reason e latch del reference path; zero PLACE dopo cutoff o quando veto lo vieta; zero azioni dopo HALTED; nessuna pulizia artificiale; successione rifiutata se esposizione/storia ambigua. STRICT accetta soltanto Accounting identico e stesso simbolo; estesa accetta solo la trasformazione esatta §6.3, con config Risk/fee del dominio invariati. Flat ma fees/P&L azzerati deve fallire.

**Evidenze**: expected native decisions, replay/final witness e continuity witness/lineage. **FAIL blocca Paper e l'eventuale cross-symbol capability**; non cambiare frozen tests per passare.

### Q5 — Workflow integrato in fixture

Eseguire le seguenti campagne complete con feed fixture e composizione nativa:

| Caso | Traccia richiesta | Expected |
|---|---|---|
| E01 | universe→planned cohort→selector→rank1 technical reject→rank2 plan→Paper fixture→drain→halt→verify→archive→cooldown→nuovo selector | primo run CLEAN e verificato; seconda decisione nuova, nessun riuso del consenso |
| E02 | tutti ineligible / UNKNOWN / stale | NO_SESSION, nessun child operativo; cooldown e stop al limite |
| E03 | prima run fill residuo o pending non risolto | HALT_NOT_CLEAN/quarantena, secondo avvio impossibile |
| E04 | prima run CLEAN ma replay alterato o closure mancante | quarantena/insufficient evidence, nessuna nuova sessione |
| E05 | Shadow execution-disabled per stesso piano di lifecycle | zero START/route/advance/fill e nessuna receipt; GENESIS/osservazioni ammessi |
| E06 | strict domain ETH→altro simbolo | NO_SESSION con contratto successione non supportato |
| E07 | estesa approvata, ETH→secondo qualificato, entrambi flat e quote/P&L/fee coerenti | witness nativo verificato, una sessione alla volta; nessuna redistribuzione di capitale |
| E08 | stop manuale in ogni stato, wait auth scaduto, limiti tentativi/durata | drain/halt quando possibile, STOPPED o quarantena; mai auto-resume |

**PASS**: tutti gli expected, 0 overlap/duplicate, 100% transizioni legali con refs verificabili, budget rispettati; almeno due iterazioni reali della macchina a stati nella fixture, non chiamate isolate ai moduli. **Evidenze**: dossier completo degli artefatti §8, eventi e contatori effetti. E07 è necessario a dichiarare piena V1 rotante; E01 da solo non basta.

### Q6 — Evidenza, replay, archivio e retention

**Scenari**: replay decisione da soli input disponibili a quel cutoff; replay nativo dai frame; container 4 e 7, dictionary errata; checkpoint v4; segmenti mancanti/extra/reordered/truncated; sigillo/manifest alterato; provisional REFUSED; zip/xz corrotto; working set/verifier temp full; early archive byte-preserving negli strumenti che già lo supportano; final archive; hold, retention a 14d e dry-run stale; journal retained; scadenza raw ma permanent decision refs presenti.

**PASS**: decision hash identico; replay nativo EXACT/final witness coerente; evidence QUALIFIED_EVIDENCE senza problemi nel caso sano; ogni manomissione rifiutata; provisional mai trattato come final. Archivio decompresso ha stessi byte/digest/verdetti dell'originale; zero cancellazioni held/unverified/open/journal; retention plan/apply coincidono solo se recheck valido. Dopo expiry raw il report non promette full feed replay.

**Evidenze**: confronti one-shot/streaming su fixture bounded, confronto archivio/originale, audit retention, hash dei permanent manifest. **FAIL blocca nuove sessioni** se tocca storia corrente o predecessors. Non richiedere one-shot sui soak dove la sua memoria non è bounded.

### Q7 — Prestazioni e risorse

Protocollo preregistra host/runtime, carico concorrente ammesso, durata/cadenza/profilo, numero simboli, campioni, max feed rate, cap A4/book/frames, resource envelope e confidence/quantile method. Nessun limite in MB o «soglia profittevole» è inventato da questa specifica.

Confronti sullo stesso host e dataset: runner nativo reference vs orchestrated; con/senza provisional se capability prevista; observer batch ai limiti; archivio dopo halt; cicli brevi con crash e campagna finita di lunghezza massima qualificata. Le prove lunghe richiedono un piano separato; non sono eseguite ora.

**Misure**: CPU core/processo; RSS/heap e slope dopo warm-up; peak working set; file/temporary bytes, growth/s, peak durante compressione; rete/requests/subscriptions; receive→available, D→route, D→feedback/completion, lateness/max/p99, loop block, epoch barrier/commit, segment seal, native halt/final verify/shutdown. Quantili approssimati non sostituiscono max esatto o deadline checks.

**PASS**:

- zero superamenti delle deadline native nel percorso sano entro envelope (FWD parent route=65ms, feedback=120ms; per altro piano usare valori dichiarati, mai allargarli per far passare il benchmark);
- tutti i fault indotti oltre limite producono expected fail-closed, separati dai casi sani;
- peak di ogni risorsa ≤ cap dichiarato; slope residua del working set non eccede il bound preregistrato e le strutture per ciclo hanno cap verificabile; nessun collector cresce senza bound;
- preflight/stop/halt/verify entro budget del profilo, riserva sufficiente anche a watermark disco; proiezioni comprendono A4/journal/tmp/archive e non doppiano bytes;
- zero acquisizioni selector/R2/archiviazione pesante durante ACTIVE; nessuna latenza attribuita a «background» senza misurarne la contesa.

**FAIL** se envelope assente/non misurato, cap superato o deadline sana mancata. Ridurre l'envelope/capability e riqualificare, non indebolire native timing. **Evidenze**: campioni host, replay twins, max/p99/count, bound per container, disk model confrontato con picco reale.

### Q8 — Shadow su feed pubblico reale

Solo dopo prove offline e autorizzazione di acquisizione pubblica, per ogni tuple strumento/profilo/envelope candidata. Per la prima qualifica usare il `qualification_trial` one-shot del design §4.2, senza pretendere una PUBLIC_SHADOW già qualificata; nessuna selezionabilità in campagne ordinarie. Eseguire la pipeline effettiva di selezione e la nuova facade execution-disabled; runtime attestato, metadata e Q0 nuovi. Piano/cap di osservazione preregistrati.

**PASS**: originale feed con scope PUBLIC_SHADOW; nessun credential/private endpoint; **zero RECOVERY_CYCLE_STARTED, zero PLACE/CANCEL/route/advance/fill**; native preflight rilevato senza arming; journal GENESIS-only; native halt CLEAN, closure CONSISTENT_OBSERVATION, evidence qualified; mapping/precision/book integrity/Health e risorse nel bound; ogni rejection spiega missing/stale senza scavalcarlo. Un run in cui readiness non è mai ottenuta dimostra fail-closed ma non qualifica il percorso positivo.

La Shadow multi-epoch disabled non compie cicli e quindi **non rinnova epoche o sigilla segmenti al checkpoint**: si chiude con `DISABLED_Q0_WINDOW_COMPLETE` entro il Q0 floor. Non attribuire a questa prova la qualificazione pubblica dei rinnovi; quella viene da Q9. Se un requisito Q8 non è osservabile, report NOT_EVALUABLE e capability limitata.

**Evidenze**: report selector originale, manifest/plan, runtime, public REST/frame, GENESIS, preflight e summary/verifier. Nessuna qualifica Paper o economica derivata automaticamente. **FAIL blocca Paper per quella entry**.

### Q9 — Paper supervisionata successiva alla Shadow

Operatore presente, host entro carico qualificato, **consenso one-shot per ogni nuovo runner plan e runtime**; acquisizione pubblica e PaperExchange simulato. Per ottenere la prima PUBLIC_PAPER usare il `qualification_trial` supervisionato con Q1..Q8 applicabili e PAPER_FIXTURE già qualificata, non una falsa entry PUBLIC_PAPER preventiva. Prima sessione bounded nel profilo preregistrato, poi estensione durata solo entro nuovo piano autorizzato; mai usare 24h come primo test implicito.

**PASS tecnico positivo per la capability dichiarata**: arming singolo con nuovo Q0/preflight; almeno un ciclo nativo eseguito; deadline/Health/Risk/venue intatti; zero overlap; stop/drain conforme; native CLEAN + replay EXACT + evidence qualified + closure coerente; archiviazione verificata. Per capability multi-epoch: piano che consenta e prova che osservi **almeno due transizioni di epoch complete** e **almeno un seal**; tutti i carry, barrier e marker provisional coerenti con verifica finale. Questi conteggi sono coverage del test, non soglie di trading.

Per la rotazione pubblica completa: due sessioni sequenziali su due strumenti qualificati, ciascuna con consenso distinto, native witness di passaggio, nuovi metadata/Q0 e nessun reset quote/P&L/fee. Se il primo run lascia inventario, il risultato corretto è quarantena: è PASS del **test negativo di sicurezza**, ma **non** PASS del gate positivo di rotazione. Non eseguire liquidazione o ripetere fino a fortuna per completare il gate; nuovo esperimento richiede review del motivo e nuovo piano.

Un run senza fill può qualificare soltanto il percorso tecnico effettivamente osservato; non qualifica riciclo inventario o comportamento economico. Fixture Q4/Q5 coprono i fault che non è opportuno indurre sul feed pubblico; non chiamarle fault live. Nessuna sessione reale o ordine privato è parte del protocollo.

**FAIL/NOT_EVALUABLE blocca o riduce la capability**, anche se exit=0. Evidenze: tutte quelle Q8 più journal, ordini/fill simulati, complete evidence/replay, native certificates/witnesses, archive e report supervisione.

### Q10 — Verifica economica e apprendimento senza auto-tuning

Pre-registrare ipotesi, finestra, campione, metriche/censura, fee scenario e analisi; non fissare dopo i risultati un win-rate o minimo profitto per promuovere. Separare ranking relativo, liquidity sanity, evidence economica esplorativa e prove tecniche.

**PASS del contratto di misurazione**: Accounting e ledger concordano esattamente; `realized + unrealized = equity_delta` secondo il mark dichiarato; fee contabilizzate una sola volta; quote/capitale e risk exposure coerenti; campioni mancanti/censurati espliciti; confronto fee/timing riferito solo a scenari eseguiti; zero auto-update delle policy. Se non ci sono fill o mark affidabile, economia NOT_EVALUABLE, non profitto zero.

Per `CONTROLLED_RESEARCH_ONLY` il rilascio può restare ECONOMIC_UNVALIDATED, dichiarandolo in ogni report/consenso. Per `REQUIRE_VALIDATED_EDGE`, senza un protocollo empirico applicabile qualificato l'esito è **NO-GO economico** anche se Q1..Q9 tecnici passano. E3B-4/FWD preservati non sono un certificato di redditività trasferibile.

**Evidenze**: protocollo hashato, input/output economici, ledger riconciliato, limiti modello e feedback. Il sistema segnala gap all'operatore e non cambia direzione/parametri autonomamente per inseguire una singola sessione.

## 4. Matrice di mutazioni e test negativi obbligatori

Ogni mutante deve essere ucciso da un'asserzione sull'invariante o su un effetto proibito, non da import/syntax error. Eseguire il control test sano; mutanti equivalenti vanno motivati e sostituiti, non contati come kill. I 24 mutanti qui sono minimi di coverage del contratto.

| ID | Mutazione intenzionale | Test che deve fallire |
|---|---|---|
| M01 | selezionare rank1 ignorando technical registry | Q1/Q2: rank1 unqualified, selected diverso o NO_SESSION |
| M02 | convertire UNKNOWN/missing in PASS o null in zero | Q1: nessun launch per dati mancanti |
| M03 | riusare selezione scaduta o confrontare score fra coorti | Q1: boundary TTL e cohort identity |
| M04 | ricostruire market ID togliendo slash | Q2: alias con mapping differente rifiutato |
| M05 | decoder accetta simbolo/channel/body estraneo | Q2: zero eventi cross-symbol |
| M06 | Health salta source/generation/context equality | Q2/Q4: fonte sostituita negata |
| M07 | exact_float arrotonda valore non preservabile | Q2: rifiuto obbligatorio |
| M08 | venue ignora filtro sconosciuto o massimi | Q2: candidate allowed=false |
| M09 | riusare consenso copiato o binding hash sbagliato | Q3: zero effetti e receipt non riutilizzabile |
| M10 | spostare reservation dopo feed/GENESIS | Q3: effect recorder scopre ordine invalido |
| M11 | spawn prima dell'intent fsync o secondo spawn sulla stessa key | Q3: crash cut e count start≤1 |
| M12 | rendere launch root nuova per aggirare predecessor | Q3/Q4: dominio immutabile, unresolved blocca |
| M13 | sbloccare da PID morto o checkpoint senza CLEAN | Q3/Q4: restart quarantinato |
| M14 | azzerare quote/P&L/fee su nuovo piano | Q4: accounting continuity negata |
| M15 | cambiare base nonzero/dust nel witness | Q4: transform rifiutata |
| M16 | usare config Risk corrente arbitraria per validare predecessore | Q4: fingerprint/domain mismatch |
| M17 | eseguire START/advance in Shadow | Q5/Q8: effect count deve essere zero |
| M18 | consentire PLACE dopo sticky drain/cutoff | Q4/Q5: comandi oltre limite assenti |
| M19 | rinnovare Clock dal control plane o dopo expiry | Q4: solo barrier owner e forecast valido |
| M20 | trattare marker PROVISIONAL o exit=0 come FINAL/CLEAN | Q5/Q6: nuova sessione vietata |
| M21 | evict trade IDs su A4 full / condividere store fra simboli | Q2/Q4: capacity/binding fail-stop |
| M22 | cancellare dettaglio held/open/non-final o journal retained | Q6: nessuna cancellazione ammissibile |
| M23 | avviare ricerca pesante in ACTIVE o collector per ciclo senza cap | Q7: trace acquisizioni e bound risorse |
| M24 | aggiornare soglie o fee dal P&L precedente | Q10: policy hash immutabile e policy_updates vuoto |

Target: **24/24 mutanti non equivalenti rilevati**, più tutte le varianti degli stati/crash critici. Una sopravvivenza safety-critical è release blocker; non compensarla con coverage percentuale alta altrove.

## 5. Gate finale unico: G-INTEGRATION

Il release manifest contiene capability richiesta, code/source/runtime/config/registry hashes, instrument entries, parent policy e diff, domini ammessi, envelope qualificato, Q1..Q10 refs, mutation report e limiti empirici. È un artefatto di review, non consenso Paper.

Formula:

```text
GO(capability, instruments, envelope) =
  all_required_Q_results_are_PASS_in_their_required_scope
  AND zero_unresolved_safety_findings
  AND zero_undeclared_frozen_contract_differences
  AND all_required_mutants_killed
  AND registry_and_runtime_match_tested_artifacts
  AND domain_and_consent_controls_are_enforced
```

Un Q non richiesto a una capability minore deve essere `NOT_APPLICABLE` con motivazione, non PASS. Ad esempio Q9 non serve a RESEARCH_ONLY; serve invece a ogni PUBLIC_PAPER entry. Un secondo simbolo non provato limita la release a quello provato. Non esiste «GO generico MEXC».

Blocker assoluti: overlap/doppio avvio; cross-symbol contamination; unknown metadata accettata; reset Accounting; crash resume ambiguo; consenso generato/riusato; Clock/Risk/Health weaken; HALT non CLEAN trattato come successore; replay mismatch; evidence hold cancellata; deadline sana fuori bound; legacy/frozen regression non spiegata; report offline spacciato come live. Il rilascio della piena rotazione richiede anche il witness nativo e Q5 E07 + Q9 cross-symbol; altrimenti capability ridotta e piena V1 NO-GO.

## 6. Verifiche eseguite in questa attività documentale

Questa sezione è un verbale dell'audit, non risultati dei gate futuri. Il codice del sistema proposto non esiste ancora e nessun Q1..Q10 nuovo viene dichiarato superato.

| Verifica | Esito effettivo |
|---|---|
| Clone dal master remoto e SHA/stato | PASS: baseline esatta nel documento 01, checkout dedicato pulito prima delle scritture |
| Lettura diretta componenti/contratti e report | eseguita; riferimenti e distinzioni storico/corrente nel documento 01 |
| Primo gruppo ampio di test offline selezionati nella sandbox | interrotto dopo errore e mancato completamento; nessun totale PASS rivendicato, nessun dato pubblico acquisito |
| Gruppo ristretto sandbox, profiles + multi-epoch runner + consent registry | **33 test, 28 ERROR** per accesso negato ai temporanei della sandbox; non è un pass |
| Stessi tre moduli sul runtime dedicato, fuori sandbox | **33 test in 9.268 s, OK**; nessuna rete MEXC, fixture/mock offline |
| Suite completa / soak / prove pubbliche Shadow o Paper | **NON ESEGUITI**; documentazione soltanto, nessuna qualifica live aggiunta |
| Controllo documentale automatico | PASS: 3 esempi JSON sintatticamente validi, 117 link a sorgenti/riga esistenti alla baseline, 6 link fra documenti, 229 righe di tabelle strutturalmente coerenti; 16 invarianti, 3 macro-blocchi, Q1..Q10 e M01..M24 presenti |
| Revisione incrociata semantica | eseguita: eliminati riferimenti circolari decisione/piano, distinto trial di prima qualificazione da capability già qualificata, consenso legacy ETH separato dal nuovo contratto, dominio stabile e witness per saldi |
| Diff finale | soltanto i tre Markdown richiesti; nessun codice produttivo, profilo frozen o file sincronizzato modificato |

Comando offline effettivo (runtime già presente, nessuna installazione):

```powershell
& 'C:\Users\flavi\Documents\Python\Progetti\stark_runtime\py3.14.7-sqlite3.54.0\python.exe' -E -s -B -m unittest -v pair_selection.selector_tests.test_profiles research.research_tests.test_multi_epoch_runner recovery.recovery_tests.test_consent_registry
```

Log locali del gruppo ristretto: nel workspace del Project, `outputs/stark_orchestrator_focused_tests.log` e `outputs/stark_orchestrator_focused_tests_unsandboxed.log`. Sono log di lavoro esterni al repository, non qualificazione di release. Il gruppo ampio interrotto non aveva log persistito: non ricostruirne risultati per supposizione.

Il controllo documentale valida sintassi e riferimenti locali, non implementa i validatori dei nuovi schemi né esegue la state machine proposta. I diagrammi Mermaid sono sorgenti descrittive; non si rivendica una loro compilazione o un test operativo. Il verbale locale è `outputs/stark_orchestrator_docs_validation.json`, esterno al repository.

Il master merge message riporta 4038 test e problemi storici identici alla sua baseline; report precedenti hanno numeri diversi. Sono risultati storici non ripetuti qui. Al coding agent spetta eseguire suite completa prima/dopo sullo stesso runtime e classificare ogni differenza; i problemi storici vanno confrontati per identità/traceback, non ignorati con skip generici.

## 7. V1 indispensabile e futuro

| V1 obbligatoria | Futuro, escluso dalla V1 |
|---|---|
| artefatti e regole strict, registry con capability scope, NO_SESSION | policy auto-apprese, score predittivi o auto-tuning di soglie |
| contesto unico strumento e replay/Health/venue coerenti | tutte le coppie MEXC abilitate in massa o supporto filtri sconosciuti |
| dominio persistente, lock seriali e write-ahead start intent | multi-host, esecuzioni contemporanee, database distribuito |
| consenso per singolo piano/runtime, nessun ordine reale | capitale reale o autorizzazione ricorrente wildcard |
| crash→quarantena, stop cooperativo/native HALT | resume/adoption di owner dopo crash o liquidazione autonoma di base residua |
| continuità completa Accounting; estensione flat USDT separata per rotazione | cambio quote currency, fee/Risk eterogenei fra sessioni, portfolio multiasset |
| Q1..Q10 applicabili e gate finale per capability | durate/capacità oltre quelle provate, 24h implicite da test breve |
| archive/retention D-LR-10, journal retained e budget finito | pruning dei journal di lineage o promesse di replay dopo expiry del dettaglio |
| benchmark del provisional esistente e diagnostica bounded | servizi permanenti, R2/capture pesante durante ACTIVE, archive concorrente senza prova |

## 8. Decisione architetturale e sole decisioni dell'operatore

**Decisione proposta:** control plane locale finito, un dominio persistente, una sessione per volta, admission separata dal ranking, InstrumentContext qualificato end-to-end e nuovo thin adapter verso proprietari esistenti. Crash ambiguo e inventario non piatto fermano il ciclo. Si sceglie consapevolmente la riduzione di capacità rispetto a un'automazione che cancelli le garanzie già costruite.

Non serve scegliere un framework, DB o nuove formule. Restano tre decisioni sostanziali:

1. **Contratti multi-symbol separati:** revisionare il nuovo consenso orchestrato §5.2 (lo statement attuale autorizza letteralmente ETH), e approvare o rifiutare il contratto `FLAT_USDT_SUCCESSION_V1` §6.3 con lineage/certificate version e continuità Accounting senza reset. Sono due estensioni esplicite: senza la prima il nuovo runner Paper resta disabilitato; senza la seconda è consentita solo la futura capability STRICT_SAME_SYMBOL e la rotazione resta NO-GO. Nessun consenso creato e nessuna modifica a Recovery avvengono con questa consegna.
2. **Finalità economica:** adottare inizialmente `CONTROLLED_RESEARCH_ONLY` con ipotesi fee/simulazione dichiarate e consenso per piano, oppure richiedere `REQUIRE_VALIDATED_EDGE`, che oggi produce NO_SESSION finché non esiste evidenza applicabile. Non approvare presunte soglie redditizie da un rank relativo.
3. **Envelope della prima qualificazione pubblica:** indicare dominio/registry canonici, strumento aggiuntivo da qualificare e limiti di durata/risorse/TTL in un protocollo preregistrato dopo i benchmark offline. I valori diventano configurazione verificabile, non richieste ad ogni micro-passaggio. Ogni trial Paper mantiene comunque il proprio consenso nativo distinto.

Nessun merge senza approvazione, nessuna implementazione avviata, nessun trial pubblico autorizzato da questi documenti.
