# STARK — Economic Research 02A: sensitività dei parametri del Pair Selector

Baseline `cb8d120225d2633255f38417134b724e8d84fa18`. Analisi esclusivamente offline su evidenze già salvate: nessuna acquisizione MEXC, nessuna Paper, nessun ordine, nessuna modifica al codice produttivo, alle campagne congelate o alle evidenze.

Script e risultati sono in `C:/Users/flavi/Documents/Python/Progetti/stark_evidence/econ_research_02a/`:

- `extract_windows.py` → `windows.json`;
- `fill_economics.py` → `fill_economics.json`;
- `prescreen_sensitivity.py` → `prescreen_sensitivity.json`.

Ogni file sorgente letto è registrato con SHA-256 negli output; gli script leggono soltanto.

## Esito

**NEEDS_UNIVERSE_DATA.**

Le soglie principali del prescreen non sono valutabili sui dati esistenti in modo identificabile:

- volume minimo verso il basso;
- banda di spread oltre 8–25 (o 5–50);
- ordinamento;
- fee e tick per simbolo.

Ogni snapshot salvato conserva solo le righe che hanno già passato i propri filtri (18–40 su ~1.425 mercati), senza tick size né fee. A valle, le evidenze economiche osservabili sono 15 finestre di un fill proxy queue-free a latenza d'esecuzione zero, su simboli scelti non a caso. Non permettono di validare nessuna soglia.

**Unico prossimo esperimento raccomandato:** una campagna read-only di snapshot dell'universo, a costo minimo (§10), da congelare prima dell'acquisizione.

## 1. Architettura attuale: tre livelli distinti

| Livello | Dove | Cosa decide | Dati |
| --- | --- | --- | --- |
| **Prescreen** | `market_universe_updated.py` (`filter_gate0`, `filter_budget_compatible`, `prescreen_market_making_candidates`, ordinamento) e `market_history.py`; CLI `research/run_pair_selection.py` | Universo strutturale (spot, USDT, attivo, API, LIMIT_MAKER); minimo d'ordine ≤ budget; volume quote 24 h ≥ soglia; spread **istantaneo del ticker** in banda; storico ≥ N giorni. Ordine: spread DESC, volume DESC, simbolo | Un solo snapshot REST dei ticker |
| **Pair Selector** | `pair_selector.py` (`SelectorConfig`, `evaluate_hard_gates`, `RANKING_CATEGORIES`), `pair_metrics_updated.py` | 7 gate rigidi su un profilo live di ~15 minuti, poi un ranking relativo a 5 categorie | Osservatore live (book, ticker, trade) |
| **Discovery Gate V1** | `research/research_files/discovery_gate.py` (`GATE_CONFIG`, congelato), `discovery_manager.py`, `run_discovery_batch.py` | Criteri A–G sul report R2 (cella CONTINUOUS, 3 bps, rearm 500 ms, requote 250 ms, capitale 30 USDT) | Cattura validata di 25–30 minuti, proxy queue-free |

Nel flusso controllato di Discovery v1 (revisione 2) il profilo live del Selector è stato **rimosso**:

`universo → prescreen-only → storico → piano → cattura → R2 → gate`.

I gate di `SelectorConfig` quindi non entrano nel processo di discovery: valgono solo per `run_pair_selection` senza `--prescreen-only` (Run 1–3).

**Nota di codice, da trattare separatamente.** In `SelectorConfig.__post_init__` i controlli su `markout_horizon_seconds` e `min_markout_samples_per_side` sono indentati dentro il ciclo sui campi `min_spread_mean_bps`/`max_volatility_to_spread_ratio`. Vengono quindi eseguiti due volte, ma sempre: non c'è effetto funzionale, solo leggibilità. Non è stato modificato.

## 2. Parametri e dipendenze

Tipi: S = strutturale, Sic = sicurezza, Ev = evidenza, Ec = economico.

**Prescreen**

| Parametro (posizione) | Valore nelle campagne | Formula / unità | Motivazione economica dichiarata | Dipendenze | Tipo | Validazione | Troppo restrittivo / troppo permissivo |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `min_quote_volume` (CLI, default 20.000) | 500.000 USDT | `ticker.quoteVolume` 24 h ≥ soglia | Escludere mercati illiquidi | Nessuna con spread; indipendente da frequenza e profondità | Ec | **Non validato**; volume sotto 500k non identificabile | Esclude coppie sottili ma attive / ammette volumi gonfiati o concentrati |
| `min_spread_bps` / `max_spread_bps` (CLI, default 3/100) | 5–50 (Run 0–1); 8–25 (Run 2–3, discovery) | `(ask−bid)·10⁴/mid` da **un solo** ticker | Spread sufficiente a coprire la selezione avversa; il tetto evita mercati rotti | Ordinamento spread DESC: preferisce il bordo superiore | Ec | **Non validato**; snapshot istantaneo instabile (§3) | Perde spread temporaneamente stretti / sceglie spread momentaneamente larghi o book sottili |
| Ordinamento (`prescreen_market_making_candidates`) | spread DESC, volume DESC | Rango | Nessuna; documentato come possibile bias verso la selezione avversa | Con `live_count=5` la scelta = i 5 spread più larghi | Ec | Non validato | Seleziona sistematicamente il bordo largo |
| `--budget` (order notional di ricerca) | 10 USDT | `budget ≥ max(cost.min, amount.min·mid)` | Ordine minimo fattibile | Diventa `order_notional` anche nel profilo della profondità | S | Verificato solo il minimo | — |
| `--min-market-history-days` | 30 (Run 3, discovery) | Candele giornaliere ≥ N | Evitare listing recenti | Cache PASS per limite inferiore | Sic | Non validato economicamente | Esclude listing recenti sani / ammette pump post-listing |
| `prescreen_count` / `live_candidate_count` | 10–20 / 5 | `candidates[:p][:l]` | Limite operativo | Con l=5 il valore di p è irrilevante | S | — | — |
| Gate 0 (spot, USDT, attivo, API, LIMIT_MAKER) | fisso | Metadati del mercato | Requisiti tecnici | — | S/Sic | Verificato sull'infrastruttura | — |

**Pair Selector: le otto soglie di `SelectorConfig`** (sha `33404eec…` in Run 0–3)

| Soglia | Valore | Formula / unità | Motivazione | Dipendenze | Tipo | Effetto osservato su 11 profili (Run 1–3) |
| --- | --- | --- | --- | --- | --- | --- |
| `min_window_duration` | 600 s | Finestra valida | Profilo minimo | Durata 900 s | Ev | Tutti ~910 s: mai vincolante |
| `min_coverage_ratio` | 0,6 | Tempo valido / finestra | Qualità del feed | Età massima di ticker/depth/flow 2.000 ms | Ev | Minimo 0,868: mai vincolante |
| `min_spread_mean_bps` | 5 bps | Media time-weighted | Spread minimo | **Ridondante** col prescreen 8 bps | Ec | Minimo 10,8: mai vincolante |
| `min_spread_persistence_ratio` | 0,8 | Quota di tempo con spread ≥ `spread_threshold_bps` | Persistenza | `spread_threshold_bps = 1 bps` **cablato** nel runner | Ec | Minimo 0,987: **non discriminante** (1 bps contro spread di 10–40 bps) |
| `min_two_sided_depth_persistence` | 0,8 | Min(BID, ASK) della quota di tempo con profondità entro 50 bps ≥ `required_depth` | Liquidità per smaltire l'inventario | `required_depth = budget / participation` | Sic | Run 1 (1.000 USDT): **0/4**; Run 2–3 (150 USDT): **7/7 a 1,0**. Decide il parametro, non il mercato |
| `max_volatility_to_spread_ratio` | 10⁶ | σ(1 s) / spread | Volatilità rispetto allo spread | Orizzonte 1 s, finestra 5 | Ec | Osservato 0–0,62: **mai vincolante** |
| `markout_horizon_seconds` | 1 s | Orizzonte del gate campioni | — | Ritardo massimo 0,25 s | Ev | — |
| `min_markout_samples_per_side` | 5 | Numero di post-fill per lato (proxy) | Evidenza minima | Durata e frequenza dei trade | Ev | **Unico gate vincolante**: AIN 4, RUNE 2 |

Il ranking premia lo spread più alto (p25–p90), la profondità più alta, il replenishment più alto, il rapporto volatilità/spread più basso e il post-fill migliore. Le direzioni non sono validate: lo spread più alto **non** è associato a esiti migliori (§6).

**Discovery Gate V1** (congelato, non modificato)

- **A:** cattura completa e provenance verificata.
- **B:** ≥ 10 post-fill per lato e orizzonte, ≥ 25 min.
- **C:** mediana ≥ −min(spread_p50/4, 3).
- **D:** rapporto negativo ≤ 0,50.
- **E:** quota di fill al touch ≥ 0,25.
- **F:** rilascio/acquisto ≥ 0,25.
- **G:** frazione di blocco del BID ≤ 0,75.

Lo studio di potenza (DISCOVERY_GATE_POWER_RESULTS_V1) mostra che una singola cella con n = 10 passa D nel 62,3 % dei casi anche sotto la nulla q = 0,5, perché la parità è ammessa: è un gate a bassa potenza.

**Capitale e profondità**

| Quantità | Valore | Fonte |
| --- | --- | --- |
| Order notional di ricerca | 10 USDT | CLI `--budget` |
| Partecipazione | 0,0666667 (Run 2+) / 0,01 (Run 0–1) | CLI |
| Profondità richiesta | 10 / 0,0667 = **150 USDT** (1.000 in Run 1) entro 50 bps dal proprio best | `pair_selector.build_pair_profile` |
| Inventario massimo ipotizzato | 30 USDT = 150 × 0,20 | Documento della Run 2; **non applicato dal codice d'esecuzione** |
| Capitale R2 per simbolo e scenario | 30 USDT | Configurazione della campagna |
| Ordine Paper | 20 USDT (bid), 1.000 USDT di capitale | Piano D1.4B |
| Limiti Paper effettivi | `min/max_base_ratio` 0,2/0,8 sul capitale totale, cioè fino a ~800 USDT di base | `InventoryConfig` del piano |

**Incoerenza.** La ricerca assume ordini da 10 USDT e un inventario massimo di 30 USDT. La Paper usa ordini da 20 USDT e un limite d'inventario proporzionale al capitale, di decine di volte maggiore.

Nelle 15 finestre R2 l'inventario massimo osservato è **20–30 USDT**, cioè il tetto di 30 è quasi sempre raggiunto. F e G misurano quindi in parte il tetto stesso. Prima di qualsiasi Paper su un'altra coppia bisogna riconciliare un unico notional e un unico limite d'inventario. Qui non si modifica nulla.

## 3. Criticità delle configurazioni storiche

1. **Spread di prescreen da un solo ticker.** Sui 6 snapshot 8–25 bps del 06–07/10, ripetuti a distanza di ore con la stessa regola:
   - l'insieme dei candidati ha Jaccard mediano **0,28** (min 0,18, max 0,43);
   - per i 22 simboli visti ≥ 3 volte, lo spread varia mediamente di **6,1 bps** tra snapshot;
   - ASTER aveva 12 bps al prescreen e **1,35 bps** nella finestra osservata; MOVR 16 contro 7,4.

   Il prescreen seleziona episodi, non mercati.
2. **Ordinamento spread DESC con `live_count = 5`.** Sceglie il bordo superiore della banda, dove compaiono anche i casi peggiori: 龙虾 21,6 bps, markout −12 bps.
3. **Gate del Selector quasi tutti non vincolanti:** persistenza a 1 bps, volatilità a 10⁶, spread medio 5 sotto il prescreen 8. La profondità dipende dal parametro di partecipazione, quindi l'idoneità si riduce al numero minimo di campioni.
4. **Durata.** Il task cita «1.800 s». Il Selector osserva 900 s (minimo 600); la discovery cattura 25–30 minuti (minimo 25). Sono due livelli distinti, non da confondere.
5. **Notional incoerenti tra livelli:** 10, 20 e 30 USDT (§2).
6. **Fee non verificate:** il piano assume maker 0 e taker 0,05 %, senza verifica per simbolo. Con fee maker non nulla l'economia cambia di ordini di grandezza rispetto ai margini misurati.
7. **Tick relativo non registrato** negli snapshot. L'esperienza su ETH/USDT (ER01: tick 0,04 bps contro selezione avversa ~0,7 bps) mostra che è una variabile economica primaria.

## 4. Sensitività riproducibile (solo dove identificabile)

**A. Volume.** Candidati per snapshot al variare della soglia, banda 8–25.

| Snapshot (UTC) | ≥ 500k | ≥ 1M | ≥ 2M | ≥ 5M |
| --- | --- | --- | --- | --- |
| 06/10 08:36 (Run 2) | 21 | 11 | 8 | 3 |
| 06/10 16:10 (Run 3) | 19 | 7 | 5 | 0 |
| 07/10 05:56 | 22 | 10 | 8 | 2 |
| 07/10 06:51 | 18 | 8 | 4 | 0 |
| 07/10 09:44 | 29 | 20 | 10 | 5 |
| 07/10 10:41 | 21 | 12 | 8 | 1 |

Alzare la soglia a 1M dimezza i candidati, a 2M li riduce a un terzo. **Non è identificabile** se 500.000 escluda coppie quotabili sotto soglia: le righe sotto 500k non sono mai state salvate.

Il volume non predice l'esito. Spearman tra volume al prescreen e markout medio a 1 s sulle 15 finestre: **+0,08**. CT ha 14,6 M e markout +0,42 [−0,72; +1,56]; 龙虾 3,2 M e −12,1.

**B. Spread.** Dentro la banda salvata:

- passare a 10–25 o 12–25 riduce i candidati del 20–45 %;
- 8–20 o 8–15 li riduce del 10–50 %;
- negli snapshot 5–50 di Run 0–1, la fascia 25–50 contiene solo 0–4 candidati.

Il limite superiore di 25 bps esclude pochissimi mercati con volume ≥ 500k, ma l'insieme oltre 50 bps non è identificabile. Spearman spread al prescreen / markout: **−0,20**; spread di finestra / markout: **−0,04**.

**C. Profondità e capitale.** Vedi §2: il gate è binario rispetto al parametro (1.000 USDT tutti respinti, 150 tutti ammessi a persistenza 1,0). Una soglia intermedia (300–500 USDT) non è valutabile sui profili salvati: le serie temporali grezze non sono registrate e il valore 1,0 è saturo.

**D. `SelectorConfig`, sensitività univariata sugli 11 profili.**

| Soglia | Valore attuale → variazione | Profili esclusi in più |
| --- | --- | --- |
| Copertura | 0,6 → 0,9 | RUNE, CRV |
| Spread medio | 5 → 10 bps | Nessuno |
| Persistenza dello spread | 0,8 → 0,99 (soglia ancora 1 bps) | FOXSY |
| Volatilità/spread | 10⁶ → 0,5 | ORCA (0,62), FOXSY (0,58) |
| Campioni post-fill | 5 → 10 | ORCA (7), AIN, RUNE |

Interazione motivata: profondità con persistenza dello spread. Entrambe sono sature, quindi non c'è interazione osservabile. Con 11 profili, di cui 7 da una sola sessione, nessuna di queste variazioni può essere validata.

## 5. Mercati esclusi, con provenienza

- **Run 1** (SelectorConfig `33404eec`, profondità 1.000 USDT): AIN, ZANO, RUNE e FOXSY respinti. L'exclusion audit V1 verifica 28/28 gate e 357 confronti MATCH. UPC è NOT_OBSERVABLE.
- **Run 2:** CRV, ZRO e CT ammessi; **Run 3:** ORCA, LYN, CASHCAT e ZRO ammessi.
- **Discovery:** W10 龙虾 FAIL; W12 LYN FAIL; W11 MOVR, W13 USELESS, W14 MBG e W15 SAND NOT_EVALUABLE.
- **Calibrazione:** W01–W09, escluse dai test.

Nessun esito viene riclassificato.

I mercati esclusi dal prescreen (volume < 500k, spread fuori banda) **non hanno provenienza salvata**. Non sono ricostruibili e non vengono ricostruiti.

## 6. Risultati economici osservabili e limiti

Sono le 15 finestre R2 alla cella di riferimento congelata. Le medie sono ponderate per nozionale dai ledger dei fill; gli IC95 sono bootstrap per ordine logico (`fill_economics.py`).

| Finestra (tipo) | Spread di finestra p50 | Trade/min | Fill | Entry edge | **Markout lordo 1 s** [IC95] | Post-fill 1 s | Markout 5 s |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 龙虾 (clean) | 21,6 | 11,3 | 55 | −8,72 | **−12,12** [−16,7; −7,8] | −3,40 | −15,75 |
| LYN (clean) | 19,9 | 11,0 | 95 | −1,19 | **−2,74** [−5,3; −0,5] | −0,87 | −2,60 |
| MOVR (clean) | 7,4 | 3,2 | 13 | 2,03 | 1,68 [−1,6; 5,4] | −0,25 | −5,66 |
| USELESS (clean) | 21,0 | 3,5 | 15 | 0,78 | 0,16 [−2,2; 2,0] | −0,62 | 1,01 |
| MBG (clean) | 19,4 | 2,3 | 26 | 3,00 | 3,00 (degenere) | 0,00 | 4,89 |
| SAND (clean) | 18,0 | 2,7 | 14 | 0,80 | −0,47 [−4,7; 2,8] | −1,10 | 0,26 |
| ZRO (calibrazione) | 10,1 | 122,7 | 261 | −0,29 | −1,02 [−2,7; 0,5] | −0,40 | 0,09 |
| ZRO (calibrazione) | 13,8 | 64,2 | 102 | 1,90 | **1,84** [0,9; 2,8] | 0,08 | 1,51 |
| DOT (calibrazione) | 10,6 | 26,7 | 26 | 2,20 | **2,45** [2,1; 2,8] | −0,04 | 1,94 |
| DOT (calibrazione) | 10,0 | 22,4 | 33 | 0,93 | 1,10 [−0,4; 2,5] | 0,65 | 1,77 |
| INJ (calibrazione) | 6,4 | 80,1 | 153 | 0,16 | 0,45 [−0,4; 1,3] | 0,42 | 0,42 |
| CT (calibrazione) | 23,3 | 86,9 | 126 | 1,59 | 0,42 [−0,7; 1,6] | −1,15 | −0,11 |
| CRV (calibrazione) | 13,7 | 5,1 | 12 | 2,03 | **2,23** [0,5; 3,0] | −0,06 | 2,91 |
| NMR (calibrazione) | 9,8 | 11,3 | 60 | −5,23 | **−11,43** [−16,8; −6,6] | −6,19 | −12,55 |
| ASTER (calibrazione) | 1,4 | 34,4 | 16 | −3,27 | −2,90 [−8,0; 2,2] | 0,69 | −3,44 |

Classificazione:

- **Observed:** feed, spread, trade/min, prezzi e mid dopo 1 s e 5 s.
- **Model estimate:** i fill, che sono un proxy queue-free a latenza d'esecuzione zero con holdoff di requote di 250 ms. Ogni trade che tocca il nostro prezzo è un fill, senza coda né concorrenza.
- **Hypothesis:** che questi margini sopravvivano con code reali, latenze reali e fee verificate.

Cosa si può dire:

- Su coppie con spread di 6–23 bps, quotare a 3 bps dal mid dà markout lordi medi da −12 a +3 bps: **3 finestre positive con IC > 0, 3 negative con IC < 0, 9 indeterminate**.
- La selezione avversa media a 1 s è tra −6,2 e +0,7 bps. Contro il semispread di finestra (3–12 bps) è dello stesso ordine o inferiore. Su ETH/USDT (ER01) era 30–45 volte lo spread catturabile. **La struttura economica delle coppie alternative è quindi diversa da ETH e merita ricerca**, ma questi numeri non la dimostrano.
- Nessuna variabile disponibile alla selezione ordina gli esiti. Spearman con il markout medio: spread di finestra −0,04, spread al prescreen −0,20, trade/min −0,18, volume +0,08; n = 15 finestre dipendenti (ZRO e DOT due volte).
- Gli esiti peggiori (龙虾, NMR) hanno **entry edge negativo**: la quotazione è superata da movimenti rapidi del prezzo. È un fenomeno di flusso e volatilità che lo spread istantaneo non cattura.

Limiti:

- **Selection bias:** le finestre clean sono i primi 3 per spread di uno snapshot; le calibrazioni sono state scelte informalmente.
- Il proxy queue-free è ottimista sui fill.
- Fee non verificate.
- 15 finestre, nessuna replicazione indipendente per simbolo.

Il proxy R2 e il PaperExchange nativo di ER01 **non sono confrontabili** come modelli. Il confronto con ETH è qualitativo, sull'ordine di grandezza.

## 7. Profili Conservative / Balanced / Exploratory (UNVALIDATED)

Tutte le soglie sono **UNVALIDATED**, motivate a priori e non scelte per far passare simboli già osservati. Discovery Gate V1 resta invariato.

| Parametro | Conservative | Balanced | Exploratory |
| --- | --- | --- | --- |
| Spread del prescreen | **mediana di ≥ 3 snapshot** in 24 h, 8–20 bps | mediana di ≥ 3 snapshot, 8–25 bps | mediana di ≥ 3 snapshot, 5–40 bps |
| Stabilità dello spread tra snapshot | (max − min) ≤ 0,5 × mediana | ≤ 1,0 × mediana | registrata, non filtrata |
| Volume quote 24 h | ≥ 2 M USDT | ≥ 1 M USDT | ≥ 250 k USDT (**non identificabile oggi**) |
| Tick relativo | ≤ 25 % dello spread mediano | ≤ 50 % | registrato |
| Fee maker verificata | obbligatoria | obbligatoria | registrata, esclusa dal ranking se ignota |
| Storico | ≥ 90 giorni | ≥ 30 giorni | ≥ 30 giorni |
| Ordinamento | spread mediano più stabile, poi volume | come Conservative | casuale stratificato per fascia di spread (riduce il bias del bordo) |
| `SelectorConfig` (solo per i run con profilo) | copertura 0,8; persistenza con soglia = 2 × distanza di quotazione (6 bps), quota ≥ 0,8; volatilità/spread ≤ 0,5; campioni ≥ 10 | copertura 0,7; persistenza a 6 bps ≥ 0,7; volatilità/spread ≤ 1,0; campioni ≥ 10 | invariati, solo registrati |
| Profondità | 150 USDT (sanity), persistenza ≥ 0,9 | 150 USDT, ≥ 0,8 | 150 USDT, ≥ 0,8 |
| Copertura stimabile oggi | 4–10 candidati per snapshot (volume ≥ 2M, 8–25) | 7–20 (≥ 1M) | **non stimabile** |
| Rischi aggiuntivi | Universo piccolo; può escludere le coppie con edge | Rumore residuo | Mercati sottili, inventario difficile da smaltire, manipolazione, fee ignote |

Per ogni profilo restano limiti di dati comuni: snapshot troncati, nessuna fee né tick, nessuna serie dello spread.

Per validarlo servono:

- la campagna di universo del §10 (distribuzioni e stabilità);
- per l'economia, catture prospettiche di discovery con piano congelato **prima** dei dati, su candidati estratti per stratificazione;
- un replay con il PaperExchange nativo e le latenze reali (metodo ER01), non solo il proxy queue-free.

## 8. Configurazione consigliata per il prossimo esperimento

**Balanced**, ma **soltanto per definire che cosa misurare**, non per selezionare coppie. Il prossimo esperimento non deve selezionare nulla: deve produrre la distribuzione completa dell'universo che manca.

Le soglie Balanced andrebbero congelate come analisi pre-registrata su quei dati:

- quanti mercati le passano;
- quanto sono stabili nel tempo;
- quanto spesso il tick è una frazione rilevante dello spread.

## 9. Rischi e ipotesi non verificate

- Che uno spread di 8–25 bps sia **catturabile**: il proxy ignora code e latenze.
- Che il volume a 24 h misuri la liquidità utile: non lo misura e non predice gli esiti.
- Che 30 USDT di inventario siano smaltibili entro 50 bps: è un'ipotesi del documento, non misurata con serie di profondità.
- Che le fee maker siano zero per i simboli candidati.
- Che le finestre di 25–30 minuti siano rappresentative: c'è dipendenza dal regime e dall'ora.
- Che i gate a bassa potenza (D con n ≈ 10 per cella) discriminino: lo studio di potenza indica di no.
- Che il bias del bordo superiore della banda, la selezione avversa e la manipolazione su coppie sottili siano controllati.

## 10. Protocollo proposto per la prossima campagna pubblica

Da autorizzare separatamente; read-only, nessuno stream, nessun ordine.

**Universe Snapshot Campaign v1.**

1. **Frequenza:** uno snapshot ogni 2 ore per 24 ore, cioè 12 snapshot. Ognuno usa l'entrypoint esistente, **senza modifiche di codice**:

   ```
   python -B -m research.run_pair_selection --prescreen-only --budget 10 \
     --min-quote-volume 0 --min-spread-bps 0 --max-spread-bps 100000 \
     --selector-config <config congelata> --output <nuova cartella>
   ```

   Con soglie neutre esporta tutte le righe budget-compatibili con ticker valido: spread, volume, rango. Ogni snapshot richiede pochi secondi e poche chiamate REST pubbliche.
2. **Metadati strutturali:** in aggiunta, l'export dell'universo strutturale già esistente (`DISCOVERY_INPUT_EXPORTER_V1`). Va verificato prima se i metadati pubblici includono tick, precisione e fee: se mancano, vanno dichiarati assenti, non stimati.
3. **Analisi pre-registrata, congelata prima del primo snapshot:**
   - distribuzioni complete di volume e spread;
   - per ogni simbolo, mediana e variabilità dello spread sui 12 snapshot;
   - conteggi dei profili Conservative, Balanced ed Exploratory;
   - turnover dei candidati;
   - quota di mercati con tick ≥ 25 % e ≥ 50 % dello spread.
4. **Costi:** ~12 processi brevi, nessuna cattura WebSocket. Nessuna soglia cambia dopo aver visto i dati; nessun simbolo viene promosso.
5. **Esito atteso:** la stima della copertura di ciascun profilo e la scelta, da congelare, di una regola di campionamento stratificato per una futura campagna di discovery. Quella campagna sarà separata e richiederà un nuovo protocollo.

Nessuna modifica a QuoteEngine, PaperExchange, Risk, OMS, Accounting, Recovery, Pair Selector produttivo, Discovery Gate V1 o campagne congelate.
