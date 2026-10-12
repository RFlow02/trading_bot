# Economic Code Audit 01 — Execution Semantics, Quote Engine & Simulation Fidelity

**Risposta.** Nel percorso QuoteEngine → Risk → OMS → Accounting **non ho trovato bug implementativi** che distorcano la valutazione economica: capitale, riserve, inventario, fill parziali, deduplicazione dei fill e geometria delle quote sono coerenti e protetti.

Ho invece trovato e riprodotto **due discrepanze di fedeltà nel PaperExchange congelato**. Valgono sia per la Paper integrata sia per i controfattuali di ricerca, ed entrambe spostano i markout verso il negativo:

1. **F1 — ordini incrociati all'arrivo.** Il motore non ha una semantica di tipo d'ordine. Un ordine che arriva incrociato non viene rifiutato (`LIMIT_MAKER`) né eseguito subito come taker (`LIMIT`). Resta in book e viene eseguito più tardi al proprio prezzo, peggiore, solo quando il mercato lo attraversa. **Impatto quantificato:** il 9–21 % della perdita per decisione della politica C (ER02G).
2. **F2 — censura asimmetrica con coda sconosciuta.** Se la coda è ignota, un trade al nostro prezzo diventa «opportunità non modellata», senza fill; un trade che passa oltre il nostro prezzo produce invece un fill. I fill al prezzo hanno markout ≈ 0, quelli attraversati sono fortemente negativi, quindi il campione di fill è spostato verso i fill avversi.
   - **Politica A al touch,** cioè la configurazione della Paper integrata (k = 1): la coda è ignota nel 60–74 % delle decisioni e le opportunità al prezzo scartate sono 1,1–5,1 volte i fill al prezzo simulati (conteggi per ordine). La distorsione è **materiale ma non identificabile** senza un modello di coda.
   - **Politica C:** distorsione trascurabile, perché la coda è nota nel 77–98 % dei casi.

**Conclusione.**

- **Politica C (ER02E–ER02G):** il risultato negativo resta dopo le correzioni. La perdita viene dai fill in cui il mercato passa oltre il nostro prezzo migliorato, mentre i fill al prezzo sono ≈ 0: è prevalentemente un effetto della politica e del mercato.
- **Politica A,** la politica effettiva del Quote Engine configurato: le stime negative di ER01, Trial 5 ed ER02D **sono distorte verso il basso in misura non ancora stimata**. Prima di concludere su A serve la verifica controfattuale del §8.

Nessuna modifica al codice, nessuna acquisizione, nessun ordine, nessuna Paper. Report non committato.

## 1. Architettura effettiva del percorso di execution

**Paper integrata (Trial 5).**

| Passo | Componente | Comportamento verificato |
| --- | --- | --- |
| Market data | `MexcCausalDriver` → `MarketEventAdapter` | Eventi Paper solo da depth `APPLIED`/`ACTIVE` e trade deduplicati con ID. Il book ticker **non** è una sorgente Paper (`BOOK_TICKER_NOT_A_PAPER_SOURCE`). Tempi: `sendTime` della pubblicazione per la profondità, tempo del trade per i trade |
| Decisione | `paper_decision_cycle` | Freschezza e salute sono a carico del chiamante (health policy `max_feed_age_ms` 1000). Snapshot di capitale coerente da Accounting e OrderStore |
| Quotazione | `generate_quotes` | Riferimento = mid, distanza = semispread × k (+ step per livello). BID arrotondato per difetto, ASK per eccesso. `QuoteDecision` rifiuta quote incrociate o bloccate. Trial 5: k = 1, 1 livello, solo BID da 20 USDT, `min_spread_bps` 0, volatilità e sizing non attivi → **quota al touch (politica A)** |
| Validazione | Risk (`run_risk_oms_cycle`) | Kill switch, latch, timeout, burst di rifiuti, capitale. In Trial 5 spread e volatilità anomali sono **disattivati** |
| OMS | `diff_orders` → `plan_action` → `consume_place_budget` | KEEP / PLACE / CANCEL. REPLACE = **cancel e poi nuovo PLACE** in un ciclo successivo, quindi la posizione in coda si perde. Un PLACE è finanziato solo dal saldo disponibile (BID: nozionale + fee maker; ASK: base posseduta) |
| Instradamento | `route_prepared_command` | `submit_place(prezzo, quantità, latenze)`: **nessun tipo d'ordine né flag post-only** |
| Arrivo | `PaperExchange._process_place_arrival` | Conoscenza della coda LEVEL / EMPTY / UNKNOWN. **Nessun controllo d'incrocio, nessun rifiuto** |
| Fill / cancel | `process_aggressive_trade`, `_process_cancel_effective` | Fill solo da trade aggressivi: al prezzo con coda nota, oppure attraversati (trade oltre il nostro prezzo) con qualunque coda. La gara fra cancel e fill favorisce il fill |
| Inventario / accounting | `apply_maker_fill`, `calculate_available_balance` | Solo fill maker. Saldi e riserve mai negativi (errore). `fill_id` processati una volta sola |

**Controfattuali di ricerca (ER01–ER02G).** Stesso PaperExchange congelato (`micro02d.simulate`), ma:

- **un PaperExchange nuovo per ogni decisione**, ordini indipendenti e sovrapposti;
- niente QuoteEngine, OMS, Risk, Accounting né inventario;
- eventi ricostruiti da snapshot;
- politiche A e C imposte dallo script.

## 2. Differenze fra produzione, Paper e ricerca

| Aspetto | Codice produttivo congelato | Paper integrata | Controfattuali di ricerca | Vincoli MEXC verificati |
| --- | --- | --- | --- | --- |
| Tipo d'ordine | Nessuno nell'OMS; il preflight venue richiede `LIMIT` fra gli `orderTypes` | Come produzione | Implicito «maker» | `LIMIT_MAKER` dichiarato disponibile (ER02C), **non verificato con ordini** |
| Ordine incrociato all'arrivo | Non gestito | Resta in book, coda UNKNOWN | Idem; filtro maker-valid **esterno** da ER02G | `LIMIT_MAKER` lo rifiuterebbe; `LIMIT` sarebbe eseguito subito come taker |
| Politica di prezzo | k × semispread | k = 1, al touch (A) | A al touch; C = +1 tick, **solo nei controfattuali** | Tick dichiarato, griglia osservata |
| Capitale e inventario | Vincolati dall'OMS e dall'Accounting | Vincolati | **Assenti** per scelta: ~23 ordini sovrapposti per lato, inventario fino a 144–186 USDT | — |
| BID e ASK allo stesso prezzo | Il QuoteEngine lo impedisce alla decisione | Possibile solo fra un ordine vecchio e uno nuovo (ipotesi H-2) | Accadeva con C a 2 tick (corretto in ER02E) | Self-match o rifiuto |
| Fee | Fee maker in riserve e accounting | Maker 0 | Non contabilizzate | Dichiarate, non effettive |

## 3. Finding confermati

### F1 — MODEL_FIDELITY_GAP: ordini incrociati all'arrivo accettati, poi eseguiti come maker al proprio prezzo

- **Dove:** `paper_execution/paper_files/paper_exchange.py`, `_process_place_arrival` (righe 276–306) e `_level_knowledge` (righe 324–341: «a top our order crosses makes the level unknown»). L'esecuzione avviene poi da `_select_crossed_orders` / `_apply_crossing_trade_to_order` (righe 786–822).
- **Atteso:**
  - con `LIMIT_MAKER`: rifiuto (`ORDER_REJECTED`);
  - con `LIMIT`: esecuzione immediata come taker al miglior prezzo opposto, con fee taker.
- **Osservato:** l'ordine diventa `RESTING` con coda UNKNOWN, senza esecuzione immediata. Viene eseguito più tardi, **al proprio prezzo e come maker**, solo quando un trade passa oltre di esso, cioè quando il mercato si è già mosso contro.
- **Test:** `test_a1_crossed_bid_is_accepted_rests_and_is_filled_later_at_its_own_worse_price`. Un BID a 100,02 con ask a 100,01 viene accettato, resta in book, ed è eseguito a 100,02 sul trade di vendita a 99,99. ✔
- **Percorsi:** PaperExchange nativo, quindi **Paper integrata e controfattuali**. L'OMS (`ExecutionResponseType.ORDER_REJECTED`, gestito da `execution_response_handler`) sa già trattare un rifiuto, ma il PaperExchange non lo emette mai: non esiste nemmeno lo stato `REJECTED` in `PaperOrderStatus`.
- **Severità:** alta per la misura economica, nessuna per sicurezza o capitale.
- **Impatto (ER02G, politica C, maker-valid):** 0,3–0,9 % degli ordini, **14–21 % della perdita** e 9–21 % della perdita per decisione su INJ, ENA e BNB. Su A gli incroci sono meno frequenti (INJ 0,2 % in ER02E); l'impatto su A non è stimato.
- **Correzione minima proposta** (non applicata):
  - **prima** una decisione di prodotto sul tipo d'ordine reale (`LIMIT_MAKER` o `LIMIT`);
  - poi, in `_process_place_arrival`, se il top fresco mostra che l'ordine incrocia, non metterlo in book ed emettere `ORDER_REJECTED` («post_only_would_cross») al momento dell'ACK;
  - con top non fresco resta UNKNOWN, ed è un limite dichiarato.
- **Rischio di regressione: medio-alto.**
  - Il componente è congelato.
  - Serve un nuovo stato terminale Paper, coerente con codec, journal, riconciliazione e replay delle evidenze.
  - I rifiuti alimentano la regola Risk `REJECT_BURST`.
  - Le evidenze storiche restano con la semantica vecchia.
- **Test di regressione proposto:** `test_a1` invertito: incrocio con top fresco → `ORDER_REJECTED`, nessun fill, nessuna riserva residua nell'OMS. Più il caso con top non fresco → comportamento invariato.

### F2 — MODEL_FIDELITY_GAP: con coda sconosciuta restano solo i fill attraversati (censura asimmetrica)

- **Dove:** `process_aggressive_trade`:
  - un trade al nostro prezzo con coda non inizializzata produce solo un `UnmodeledFillOpportunity` (righe 767–768);
  - un trade oltre il nostro prezzo esegue l'ordine qualunque sia la coda (righe 755–763, 810–812).
- **Atteso:** una misura dei fill non condizionata dall'esito.
- **Osservato:** ciascuna regola è prudente e corretta da sola: il fill attraversato è certo, quello al prezzo è incerto. Insieme però selezionano il campione: con coda ignota si contano solo i fill avvenuti quando il prezzo ha superato l'ordine, che sono avversi per costruzione.
- **Test:** `test_d1_unknown_queue_keeps_only_trade_through_fills`. Un trade al prezzo diventa «non modellato», senza fill; un trade oltre il prezzo produce un fill. ✔
- **Quantificazione** su ER02E (`quantify01.py`, timing Q0, markout dedup 5 s, IC bootstrap per blocchi):

| | Righe con coda ignota all'arrivo | Opportunità non modellate / fill al prezzo (per ordine) | Fill al prezzo con coda nota (eventi dedup, 5 s) | Fill attraversati con coda nota | Fill attraversati con coda ignota |
| --- | --- | --- | --- | --- | --- |
| ENA A | 72 % | **1.054 / 851 (1,2×)** | 120 ev., −0,51 [−2,16; +0,68] | 215 ev., −2,16 [−3,30; −1,02] | 125 ev., **−4,24** [−6,05; −1,93] |
| BNB A | 74 % | **3.710 / 723 (5,1×)** | 116 ev., −0,01 [−0,28; +0,27] | 290 ev., −0,83 [−1,16; −0,50] | 133 ev., **−1,28** [−1,55; −0,99] |
| INJ A | 60 % | **1.095 / 1.040 (1,1×)** | 126 ev., +0,91 [−1,00; +2,62] | 168 ev., −2,15 [−4,39; +0,05] | 73 ev., **−5,37** [−8,97; −0,65] |
| ENA C | 23 % | 11 / 1.244 | 143 ev., +0,16 [−0,36; +0,69] | 300 ev., −1,91 [−2,80; −0,95] | 102 ev., −2,90 |
| BNB C | 2,5 % | 185 / 1.166 | 140 ev., +0,06 [−0,16; +0,29] | 379 ev., −0,67 [−0,93; −0,40] | 65 ev., −1,42 |
| INJ C | 7,9 % | 3 / 1.372 | 150 ev., +1,03 [−0,03; +2,10] | 297 ev., −2,69 [−4,82; −0,64] | 57 ev., −5,93 |

- **Lettura:**
  - in tutti i casi i fill al prezzo hanno markout ≈ 0 o positivo, mentre quelli attraversati sono negativi e **spiegano più del 100 % della perdita**;
  - con la politica A le opportunità al prezzo scartate sono 1,1–5,1 volte i fill al prezzo simulati (stessa unità, per ordine; `quantify01b.json`);
  - con la politica C sono poche: la stima di C è quasi immune.
- **Percorsi:** Paper integrata e controfattuali. **In particolare la politica A al touch, che è quella del Quote Engine configurato.**
- **Severità:** alta per la valutazione di A (ER01 su ETH al touch, Trial 5, ER02D), bassa per C.
- **Impatto:** distorsione negativa di entità **non identificabile**. Un'opportunità non modellata non è un fill garantito (la coda davanti è ignota), ma il segno della distorsione è certo.
- **Correzione minima proposta:** nessuna nel motore. Un modello di coda inventato sarebbe peggio della censura dichiarata. Nella ricerca:
  - riportare sempre separatamente i fill al prezzo, i fill attraversati e le opportunità non modellate;
  - calcolare per A un intervallo fra il valore attuale (limite inferiore) e lo scenario in cui ogni opportunità non modellata diventa un fill (limite superiore). Vedi §8.
- **Rischio di regressione:** nessuno, perché la correzione è solo nella ricerca.

## 4. Sospetti ancora da verificare (HYPOTHESIS)

| ID | Sospetto | Evidenza | Cosa serve |
| --- | --- | --- | --- |
| H-1 | **Trade duplicati** nelle catture senza ID | Gruppi di trade identici (stesso ms, prezzo, quantità e lato): INJ 9 (fino a ×6), BNB 1, ENA 0. Nella politica C di INJ 282 fill (6,7 %) cadono in quei millisecondi | Senza ID non si distingue un vero sweep di più ordini identici da una doppia registrazione. Servono gli ID dei trade (canale con ID o REST `trades`) in una cattura futura |
| H-2 | **Self-cross nella Paper integrata** fra un ordine vecchio e uno nuovo | `test_a2`: il PaperExchange accetta BID e ASK propri allo stesso prezzo senza alcun controllo. Il QuoteEngine non lo genera in una singola decisione (§5), ma un REPLACE è cancel-poi-place: un ASK vecchio ancora attivo può trovarsi sotto un BID nuovo dopo un salto di prezzo | Test d'integrazione a due lati con salto di prezzo; Trial 5 era solo BID |
| H-3 | **Fill multipli dallo stesso trade nei controfattuali** | By design: ogni decisione ha un exchange separato, quindi lo stesso trade riempie fino a 46 ordini ipotetici. Gestito dall'unità dedup | Nessun bug; resta un vincolo d'interpretazione (ER02E–G) |

## 5. Verifiche senza problemi (NO_ISSUE)

- **Geometria del QuoteEngine:**
  - BID per difetto e ASK per eccesso sulla griglia del tick; con k = 1 si quota esattamente al touch (`test_c1`);
  - una quota bloccata o incrociata viene rifiutata da `QuoteDecision`; anche con k infinitesimale che porta i due lati al mid viene sollevata un'eccezione, non generata una quota (`test_c2`). Nota minore: il guasto è un'eccezione, non un `NO_QUOTE` con motivo.
- **Capitale e inventario nella Paper integrata:**
  - un PLACE è finanziato solo dal saldo disponibile dopo le riserve: BID con nozionale + fee, ASK con base posseduta, quindi niente ASK scoperti;
  - Accounting rifiuta saldi negativi e riserve oltre il saldo;
  - fill parziali in Decimal esatto sulla griglia della quantità;
  - `fill_id` deduplicati;
  - REPLACE non finanzia due ordini in contemporanea (cancel prima, place dopo la conferma).
- **Causalità:**
  - ordine degli eventi allo stesso millisecondo: trade, poi book, poi arrivo, ack, cancel;
  - un arrivo non prende i trade dello stesso millisecondo, e la gara cancel/fill è pessimistica;
  - il volume scambiato dall'ultimo aggiornamento riduce la coda e si azzera a ogni nuovo livello;
  - violazioni di causalità fermano l'esecuzione (fail-stop).
- **Ricerca:**
  - informazione con ricezione ≤ D, nessun lookahead nelle feature (ER02F);
  - Q0 non contraddetto da nessun record (ER02E); assunzioni Q0 non modificate;
  - book ticker e profondità sincroni su INJ (ER02F).
- **Freschezza:** il PaperExchange considera un livello noto solo per 1.000 ms e non usa il book ticker. Nei book statici la coda è UNKNOWN per design (ER02E §4.1). È un limite noto e prudente, che amplifica F2.

## 6. Classificazione

| Tema | Classe |
| --- | --- |
| Ordini incrociati accettati ed eseguiti come maker (F1) | MODEL_FIDELITY_GAP; nell'OMS manca la semantica post-only (FUNZIONALITÀ ASSENTE) |
| Censura asimmetrica con coda ignota (F2) | MODEL_FIDELITY_GAP, in termini di misura |
| Politica C (+1 tick) | Solo controfattuale: il Quote Engine non la implementa, quindi non è un bug |
| Assenza di protezioni contro la selezione avversa: nessuna regola su imbalance o flusso per scelta di AGENTS.md; `min_spread_bps` = 0 e regole Risk di spread e volatilità disattivate in Trial 5 | ECONOMIC_DESIGN_LIMITATION + configurazione |
| REPLACE = cancel e poi place (perdita della coda a ogni movimento del touch) | ECONOMIC_DESIGN_LIMITATION |
| Ordini indipendenti, sovrapposti e senza inventario nei controfattuali | Limite di simulazione dichiarato, non un bug dell'OMS |
| Trade duplicati (H-1), self-cross integrato (H-2) | HYPOTHESIS |
| Capitale, accounting, geometria delle quote, causalità | NO_ISSUE |
| Bug implementativi confermati | **Nessuno** |

## 7. Test riproducibili

`stark_evidence/code_audit_01/test_audit01.py`, fuori dal repository, sul codice congelato: **5/5 verdi**.

| Test | Riproduce |
| --- | --- |
| `test_a1_crossed_bid_is_accepted_rests_and_is_filled_later_at_its_own_worse_price` | F1 |
| `test_a2_own_bid_and_ask_at_the_same_price_both_rest_no_self_cross_check` | Nessun controllo self-cross nel motore (H-2) |
| `test_d1_unknown_queue_keeps_only_trade_through_fills` | F2 |
| `test_c1_quote_engine_k1_quotes_at_touch_and_never_crosses_at_decision` | Politica effettiva = A; C non esiste |
| `test_c2_tiny_k_locked_quote_is_refused_by_the_quote_decision_guard` | Guardia contro le quote bloccate |

**Quantificazione:** `quantify01.py` → `quantify01.json` (eventi dedup) e `quantify01b.py` → `quantify01b.json` (conteggi per ordine), sulle righe ER02E verificate con hash. Hash in `outputs.sha256`; HEAD `a6cb508`.

## 8. Correzioni per rapporto impatto / rischio / costo

| # | Intervento | Impatto | Rischio | Costo |
| --- | --- | --- | --- | --- |
| 1 | **Valutazione della politica A a intervalli rispetto alla censura (solo ricerca)** | Alto: dice se il risultato negativo della politica configurata è reale | Nullo, codice congelato intatto | Basso: poche ore sui dati ER02E esistenti |
| 2 | Filtro maker-valid e separazione fill al prezzo / attraversati / non modellati come standard di ogni report | Medio, già in parte fatto in ER02G | Nullo | Molto basso |
| 3 | Decisione sul tipo d'ordine reale (`LIMIT_MAKER` o `LIMIT`) e poi patch F1 nel PaperExchange | Medio-alto per la Paper integrata | Medio-alto, componente congelato | Medio |
| 4 | Test d'integrazione per il self-cross con REPLACE (H-2) | Basso, oggi solo BID | Basso, solo test | Basso |
| 5 | Trade con ID nelle catture future (H-1) | Basso-medio | Basso | Basso, ma richiede un'acquisizione |

**Unico intervento prioritario consigliato: il n. 1.**

- **Cosa:** rieseguire offline la politica A su ENA, BNB e INJ con lo stesso motore congelato e le stesse decisioni di ER02E, registrando per ogni opportunità non modellata l'istante del trade e il prezzo.
- **Cosa riportare:** due valori dello stesso markout dedup a 5 s:
  - inferiore = attuale, cioè solo i fill modellati;
  - superiore = come se ogni opportunità al prezzo fosse stata eseguita, con la quantità disponibile.
- **Criteri da fissare prima:** pre-registrati come in ER02F e G, con il filtro maker-valid.
- **Esiti:**
  - **se anche il limite superiore resta negativo,** la conclusione negativa su A è robusta e il problema è la politica;
  - **se il limite superiore è ≥ 0,** le valutazioni di A in ER01, Trial 5 ed ER02D vanno considerate non conclusive per la fedeltà del motore, e la patch F1 più un modello di coda dichiarato diventano prioritari.

**Prima di qualsiasi modifica al PaperExchange** va presa la decisione di prodotto sul tipo d'ordine reale. Nessuna modifica è stata fatta.

---

Artefatti fuori dal repository: `stark_evidence/code_audit_01/` (`test_audit01.py`, `quantify01.py`, `quantify01.json`, `quantify01b.py`, `quantify01b.json`, `launch_head.txt`, `outputs.sha256`).
