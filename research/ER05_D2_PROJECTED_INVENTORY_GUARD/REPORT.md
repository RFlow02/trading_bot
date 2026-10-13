# ER05-D2 — Projected Inventory Guard

## Decisione e perimetro

**Il controllo proiettato è implementato e qualificato nel modello spot mono-simbolo, seriale e Paper. Il gate di compatibilità frozen resta aperto:** quattro test esistenti non accettano l'estensione esplicita dell'interfaccia Paper e il passaggio della tupla attiva al builder dello snapshot. Non sono stati modificati. La suite globale non è verde e non si dichiara assenza di regressioni.

Entrambi i replay stateful nativi ETHUSDT D1.4B-6 terminano con 348 cicli, 91 fill unici, nessun saldo negativo e nessun batch prevenibile oltre i limiti. Le baseline senza controllo sono riprodotte integralmente. Sei arrivi incrociati e nove fill su ordini arrivati incrociati restano visibili in ciascun regime: il risultato economico non è certificabile maker reale.

Autorizzazione: richiesta ER05-D2 allegata, con modifiche minime produttive/frozen espressamente autorizzate; la successiva istruzione diretta «committa e pusha alla fine» autorizza la pubblicazione dopo le verifiche. I documenti precedenti sono riferimenti, senza autorizzare acquisizioni o trading. HEAD iniziale `6414aa90d047b30e6f6853dec41e2d3fc5032d5a`, branch master. I quattro repository abituali sono stati controllati; le modifiche della fase riguardano soltanto trading_bot. Le tre modifiche locali preesistenti restano escluse.

Fonti: AGENTS, assessment/test plan ER05-A, contratto/report/test ER05-B, protocollo/clock/replay/limiti ER05-C, REPORT/PROPOSAL/candidato/test ER05-D1, contratti OMS/Paper, Risk, Capital, Accounting e Integration. ER05-A mantiene KAMA come benchmark storico. Quote Engine, geometria mid/spread, Pair Selector, Accounting, matcher Paper, Risk v1 e Recovery sono invariati.

## Revisione indipendente della proposta

Indichiamo con B e Q i saldi **totali** Accounting, m il mark mid della decisione, f la maker fee in quote. Per ogni BID residente si usa esclusivamente la quantità residua q, non l'originale:

`B1 = B + Σ q; Q1 = Q − Σ q·p·(1+f); V1 = B1·m; T1 = V1+Q1`.

Per un nuovo BUY q a limite p, il vincolo `R2 ≤ L` equivale a:

`q·[m·(1−L)+L·p·(1+f)] ≤ L·T1−V1`.

Con m,p>0, f≥0, L∈[0,1] e Q1≥0, il coefficiente è positivo, anche per L=0 o L=1. Il limite notional N aggiunge `q ≤ N/m−B1`. La derivazione coincide algebricamente con ER05-D1, senza assumere validi i suoi test. Il rapporto è lo stesso di Quote Engine/Risk: valore base al mark diviso valore base più quote totale.

Prova del caso prudenziale: aggiungere un BUY aumenta il rapporto perché la derivata ha numeratore `m·Q1+V1·p·(1+f) ≥ 0`. A mark fisso, con cash non negativo e vendite a prezzo positivo con f≤1, le SELL non aumentano il rapporto. Tutti i BUY/no SELL è quindi un bound per i sottoinsiemi e partial BUY del modello; un prezzo BUY migliorato rispetto al limite conserva più quote e riduce il rapporto. Il notional base massimo si ottiene analogamente con tutti i BUY. Non è un bound per mark futuri, fee diverse, slippage oltre il limite, posizione scoperta o esecuzione reale. I test enumerano direttamente quantità su griglia e sottoinsiemi/partial, senza riusare la formula chiusa come expected.

| Elemento candidato ER05-D1 | Esito indipendente | Integrazione |
|---|---|---|
| Formula ratio/notional, fee e limite BUY | Corretta con input validi | Riutilizzata come algebra, con aritmetica Fraction esatta |
| Resting/partial/pending/cancel nello scenario | Corretta nella rappresentazione di analisi | Snapshot reale OrderStore; residui e CANCEL correnti restano eseguibili |
| Quantità proposta fuori griglia ma sotto room | Difetto dimostrato: `.015` può restare `.015` con step `.01` | Floor sempre applicato anche alla quantità proposta; minimi ricontrollati |
| Equality `>=` come breach residente | Divergenza semantica: equality non supera un massimo | Breach soltanto `>`; equality può avere zero nuova capacità |
| Validazione di prezzi/mark/limiti/griglia | Candidato research privo di preflight produttivo | DTO validati, mark mancante esplicito, vincoli [0,1], cash e snapshot verificati |
| Limite ratio hard di Risk | Non compreso nella guardia candidata | Minimo fra max strategico e hard ratio **se la regola è enabled** |
| Float dell'output di riferimento | Conversione non qualificata per tutti i grid | Decimal costruito esattamente; roundtrip quantità e contratto Paper a 15 cifre |
| Applicazione a posteriori alla vecchia traccia | Non dimostra un programma protetto | Guard reale nel planner; nuovi ordini, fill e saldi evolvono nel replay |

Il controesempio di cash negativo della candidata usa deliberatamente **L=1.1, input invalido non rifiutato**. Con input validi e L≤1 il bound ratio implica anche cash non negativo; non attribuiamo alla formula valida una violazione di funding inesistente. Il codice produttivo mantiene comunque l'autorità del budget disponibile e il rifiuto integrale delle proposte originariamente non finanziabili. I tre controesempi sono conservati in test_adapters.py; i 13 test ER05-D1 rimangono invariati.

## Punto d'integrazione e coerenza

Il punto utile è **build_oms_plan**, dopo diff, SideGate Risk e reject cooldown, prima di ID, Audit/OrderStore, riserve e route. Un REPLACE produce soltanto il suo CANCEL; il nuovo PLACE nasce in un ciclo successivo dopo terminale. Il controllo opera solo sui READY PLACE BID già finanziabili, in ordine nearest-to-touch, e aggiorna una proiezione locale per i BUY ammessi del batch. Non considera finanziato un ordine soltanto perché compare nel desired book.

`ProjectedInventoryContext` è una tupla immutabile di input al calcolo, non un owner o ledger. `ProjectedCapitalBudget` estende il DTO funding esistente per trasportarla attraverso le firme OMS/Risk rimaste identiche. È un vincolo transitorio: non modifica i saldi della base class e non viene persistito nel journal. Il builder usa Accounting originale Decimal, fee e mark del medesimo MarketState. Un'unica lettura attiva alimenta snapshot capitale, quote/Risk, diff e guard. Il controllo verifica che budget disponibile = totale meno riserve residenti e che Risk condivida proprio la stessa tupla, saldi e mark.

Sono inclusi tutti i PENDING_NEW, OPEN, PARTIAL e cancel-pending; il CANCEL richiesto nel batch non toglie il BID dalla proiezione. ASK non forniscono ricavi ipotetici né capacità di nuovi BUY. Nessun ordine accettato è ridimensionato. Il desired originale resta nell'OrderAction di audit; soltanto il comando PLACE ammesso contiene la quantità ridotta. Drop/trim precedono qualsiasi consumo di ID o mutazione. Il budget residuo conserva la stessa sorgente immutabile; una partial contabilizzata cambia soltanto il successivo snapshot.

Il rapporto proiettato usa totali, non saldi disponibili. I saldi disponibili autorizzano soltanto nuovi PLACE. Una violazione residente viene registrata come `NON_PREVENTABLE_RESTING_EXPOSURE` e impedisce nuovi BUY; KEEP/ASK/CANCEL restano soggetti ai gate/lifecycle originari. Un mark mancante blocca nuovi BUY con `PROJECTED_MARK_UNAVAILABLE`; equity nulla con `PROJECTED_NO_EQUITY`. Quote errors/kill continuano a seguire il protocollo Risk preesistente. I reason nuovi sono del piano OMS, senza nuove ragioni o letture Risk v1.

La diagnosi opzionale `OmsCycleResult.projected_inventory` è assente quando il piano non cambia e lo stato residente è entro limite. Negli interventi contiene proposte/ammessi/scartati e le proiezioni razionali esatte. Ogni nuovo batch ammesso viene comunque ricontrollato prima della preparazione.

## Chiamanti e compatibilità

`run_paper_decision_cycle` e `run_paper_closed_loop_step` hanno controllo **True di default**, con parametro keyword-only strettamente bool. Simulation runner e Recovery fresh_session non passano opt-out: ricevono il default. Le relative regressioni sono eseguite. Gli adapter di basso livello OMS/Risk senza dati venue/mark mantengono il precedente contratto: per richiedere il controllo devono ricevere ProjectedCapitalBudget. Non sono presentati come gateway trading autonomi protetti.

Solo il runner research storico ER05-C passa esplicitamente False per conservare le baseline: `run(..., projected_inventory_guard=False)` mantiene default e formato storico. ER05-D2 chiama esplicitamente True. Nel replay disabilitato non compaiono campi nuovi; confronti canonici di entrambi i regimi sono identici agli archivi. Non è un opt-out implicito nel percorso Paper operativo. Non si cambia il pin sorgente di un contratto/supervised trial storico per autorizzarne una nuova esecuzione.

Quattro assert frozen restano FAIL e sono riportati distintamente dagli otto problemi storici: tre controllano la firma Paper/delegate Recovery, richiedendo health_inputs come ultimo parametro o l'uguaglianza fra il set degli argomenti del delegate e del wrapper supervisionato; uno richiede esattamente tre argomenti al builder snapshot, mentre ora anche il percorso senza Risk passa esplicitamente la tupla attiva. Il wrapper supervisionato resta senza opt-out e riceve il default protetto. L'esecuzione conserva l'unica lettura e la compatibilità degli argomenti preesistenti; la compatibilità con **quelle aspettative frozen** è fallita. Non abbiamo riscritto gli assert, mascherato la firma o ritirato il default protetto per ottenere verde. Serve una revisione esplicita delle nuove superfici accettate.

## Replay completo e confronto

Stessi dati locali, seed L2, frontiere causali, clocks, latenze, capitale, quote/config e constraints ER05-C. Nessuna acquisizione nuova e nessuna scelta dei parametri in funzione del P&L. Tutti i feedback sono applicati al runtime carried; gli oracoli esterni sono soltanto misure.

Risultati numerici e confronti completi: [REPLAY_COMPARISON.md](results/REPLAY_COMPARISON.md), `results/fee_0_001/` e `results/fee_0/`. Tracce PROJECTED_TRACE.json conservano prima/dopo capitale, riserve, residenti, CANCEL in flight, batch **realmente ammessi**, fill e interventi. COMPARISON.json include anche quantità/notional dei fill, P&L, drawdown, cash, ordini/KEEP/REPLACE/CANCEL, Risk e riciclo.

In entrambi i regimi il primo cambiamento dei comandi è **69**, dei fill/saldi Accounting **73**, di Risk **74**. Non ci limitiamo a quei cicli: gli interventi includono anche la sequenza 241–271 e, durante il fill/cancel di 70–79, richieste nuove con room insufficiente. La traiettoria protetta ha 91 fill (45 BUY, 46 SELL) e dieci ricicli BUY→SELL→BUY misurati dallo stesso automa ER05-C. Nessun batch prevenibile viola ratio .9 o notional 900; nessuna violazione residente nel replay protetto osservato. I test sintetici qualificano separatamente la violazione residente non prevenibile.

A fee zero l'equity protetta finale è **999.60416430** contro **999.64582205** originale; il P&L resta negativo e peggiora di 0.04165775 USDT. Questo non modifica né invalida il criterio di safety, e non ha guidato tuning. A fee .001 equity protetta 993.1044887438 contro 992.8222394436. Entrambi mantengono stock finale .16646 ETH: drain degli ordini non liquida inventario.

## Maker arrival e limiti residui

Matcher, coda, trade-through/at-price, eventi UNKNOWN e regole di latenze sono invariati e coperti dalle regressioni. In ognuna delle quattro traiettorie originale/protetta: **6 crossed arrivals, 9 fill su quegli ordini, 9 opportunità unknown_queue**. Le identità e i prezzi sono conservati nelle tracce native, anche se gli ID successivi possono differire dopo il drop. Non filtriamo né riclassifichiamo i fill per migliorare l'economia.

L2 e millisecondi non osservano FIFO L3, hidden/replenishment, cancellazioni davanti/dietro o maker fee realmente applicata. Through può azzerare ahead ignota nel modello. La passività al momento D non garantisce post-only all'arrivo. Questa integrazione non corregge il gap maker, non promette edge/live readiness, non protegge mark futuri o fee in asset diversi, non aggiunge budget globale multi-mercato né sizing/isteresi. Il prossimo intervento distinto giustificato è il contratto maker all'arrivo; prima va chiuso il gate frozen esplicitamente segnalato.

## Validazione e decisione finale

[TEST_RESULTS.md](TEST_RESULTS.md) conserva conteggi/comandi/log integrali e confronto nominativo dei traceback storici. [INVARIANT_MATRIX.md](INVARIANT_MATRIX.md) distingue PASS/FAIL/NOT_EVALUABLE. I 15 test ER05-D2 più i 13 ER05-D1 passano; 12 dei test nuovi entrano anche nel runner esistente tramite un import, senza modificarlo. I tre test aggiuntivi dell'adapter/candidato vengono eseguiti separatamente. Determinismo cross-process dei replay dimostrato da uguaglianza byte delle tracce canoniche con hash seed 0/12345, non dai soli conteggi.

**Decisione: `QUALIFIED_PROJECTED_GUARD_IN_MODEL / REQUIRES_FROZEN_CONTRACT_REVIEW`.** Audit, integrazione e replay richiesti sono completati; non è superato il gate globale frozen. Nessuna modifica automatica agli assert/pin storici, nessuna dichiarazione di suite verde. Pubblicazione della fase accompagnata da questa evidenza, senza autorizzare trading o riavvio di trial frozen.
