# Economic Research 02E — Multi-Tick Candidate Selection

**Esito.** 14 mercati soddisfano tutti i criteri. Per ordinamento congelato sono raccomandati **ENA/USDT, BNB/USDT e INJ/USDT**. La selezione è solo offline e preparatoria: **nessuna cattura è stata avviata**.

L'audit metodologico trova quattro difetti del metodo ER02D. Vanno corretti nel protocollo prima di qualunque cattura. Non cambiano le classificazioni di ER02D.

1. Il ~80 % del tempo escluso da ER02D è **book statico verificato**, non dato mancante.
2. Un quarto delle decisioni della politica C su SHIB quota BID e ASK **allo stesso prezzo**.
3. I fill sovrapposti contano lo stesso trade **fino a 46 volte**.
4. Il recorder **non registra campioni Q0** senza modifiche.

Nessuna richiesta di rete, nessuna cattura, nessun ordine, nessuna Paper, nessuna modifica al codice. Nessun commit né push.

## 1. Evidenze e integrità

| Fonte | Uso | Integrità |
| --- | --- | --- |
| ER02B, 3 snapshot `campaign_20261012T161353Z` | Spread istantaneo e volume 24 h per snapshot | `campaign_files.sha256`: 7/7 OK |
| ER02C, `acquisition.json` | Metadati, ticker e tick dichiarato | `aa0d1a65…13ce`: OK; `outputs.sha256` ER02C: OK |
| ER02D, cattura e `analysis_v2/*.rows.json` | Audit metodologico, esclusione dei tre simboli | `outputs.sha256` ER02D: 19/19 OK; raw `8cb2ffc0…e1f9` |
| ER02A | Definizioni dei profili, solo come riferimento | — |

- **Git:** HEAD = master = origin/master = `e3ffd84`.
- **Modifiche locali preservate:**
  - `market_universe_updated.py`: solo spazi finali; le funzioni di budget usate sono identiche a HEAD;
  - `run_tests.py`;
  - `Claude outputs/`;
  - report 02C e 02D non tracciati.

**Protocollo di selezione congelato prima dell'esecuzione** (`SELECTION_PROTOCOL.md` `a54d8787…`, `select02e.py` `8bed0422…`). Artefatti in `stark_evidence/econ_research_02e/`, hash in `outputs.sha256`.

## 2. Criteri e prove di ammissibilità

| # | Criterio | Regola | Stato della prova |
| --- | --- | --- | --- |
| C1 | Presenza ER02B | In tutti e 3 gli snapshot (regola di mediana ER02B) | Dimostrato |
| C2 | Tick dimostrabile | `TICK_DECLARED_GRANULARITY_OBSERVED`: un prezzo dello stesso ticker usa l'ultimo decimale. Con `DECLARED_ONLY` il tick effettivo potrebbe essere 10 volte più grosso, quindi il conteggio è `NOT_EVALUABLE` | Dimostrato come granularità, **non** come accettazione d'ordine |
| C3 | Spread mediano ER02B ≥ 3 tick | n = spread_bps × mid_ER02C / (tick × 10⁴), arrotondato all'intero (lo spread vero è un multiplo del tick); residuo > 0,25 = `AMBIGUOUS`, non ammesso; mediana dei 3 ≥ 3 | Dimostrato, con deriva di prezzo di ~40 min |
| C4 | Tick relativo ≤ 2 bps | tick / mid_ER02C | Dimostrato |
| C5 | Volume ≥ 1 M USDT | Mediana dei 3 snapshot ER02B | Dimostrato |
| C6 | Spot, attivo, API, `LIMIT_MAKER`, spot trading | Metadati ER02C | Dimostrato al momento di ER02C; **da ricontrollare** al preflight |
| C7 | Budget 10 USDT | `is_budget_compatible(…, 10)` su ER02C e presenza nei 3 snapshot (filtro a budget 10) | Dimostrato |
| C8 | Storico ≥ 30 giorni | `firstOpenTime` ≤ ER02C − 30 g: `HISTORY_DECLARED` | **Solo dichiarato.** La prova (candela 1d prima del cutoff, come ER02D) richiede nuove richieste pubbliche |
| C9 | Esclusione | BRL, ETC, SHIB | — |

**Verifica del metodo C3.** Il residuo misura quanto il conteggio ricostruito si allontana da un intero:

- BRL 1·10⁻¹³, ETC 0,007, SHIB 0,04;
- tutti i 14 ammessi ≤ 0,21.

**Ordinamento** (deciso prima dei dati): volume mediano ER02B decrescente, poi alfabetico. ER02D chiedeva di preferire i trade misurati, ma nel ticker ER02C `count` è sempre `null`. Nessun esito economico o di microstruttura entra nell'ordinamento.

## 3. Universo valutato ed esclusioni

**1.408** simboli con ticker valido in almeno uno snapshot ER02B; 1.258 presenti in tutti e 3.

| Primo criterio fallito (ordine del protocollo) | Simboli |
| --- | --- |
| C1, assente in uno snapshot (i 150 asset tokenizzati Ondo dello snapshot 2) | 150 |
| C2, tick non dimostrabile | 1 |
| C3, conteggio ambiguo | 281 |
| C3, mediana < 3 tick | 208 |
| C4, tick > 2 bps | 360 |
| C5, volume < 1 M | 390 |
| C8, `firstOpenTime` assente / < 30 g | 2 / 1 |
| C9, già in ER02D (solo SHIB ci arriva) | 1 |
| **Ammessi** | **14** |

**Mancati per un solo criterio, fra i maggiori volumi:**

- **C3 < 3 tick:** BTC, USDC, SOL, PUMP, FIL, DOGE;
- **C3 ambiguo:** W, NEAR, LIT, ZRO;
- **C8 non valutabile:** LTC, MX;
- **C4:** UPC, MBG.

Non sono ripescati.

**I tre di ER02D, come controllo di coerenza:**

- BRL ed ETC falliscono C3, C4 e C5; ETC anche C8 (`firstOpenTime` assente, anche se lo storico era stato provato in ER02D);
- **SHIB passerebbe tutti i criteri tranne C9**: la regola seleziona davvero mercati «tipo SHIB».

### Ammessi

| # | Simbolo | Volume ER02B (M USDT) | Tick ER02B (3 snapshot) | Spread mediano ER02B (bps) | Tick (bps) | Tick in ER02C | Taker dichiarata | `firstOpenTime` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **1** | **ENA/USDT** | 50,5 | 7 / 3 / 15 | 3,15 | 0,456 | 4 | 0,05 % | 2024-04 |
| **2** | **BNB/USDT** | 14,7 | 12 / 1 / 10 | 1,34 | 0,134 | 8 | 0,05 % | 2019-03 |
| **3** | **INJ/USDT** | 4,6 | 5 / 6 / 6 | 7,70 | 1,318 | 11 | 0,05 % | 2023-01 |
| 4 | AERO/USDT | 4,0 | 5 / 3 / 15 | 5,56 | 1,123 | 10 | 0,05 % | 2024-12 |
| 5 | ZEC/USDT | 3,8 | 15 / 8 / 1 | 0,63 | 0,080 | 78 | 0,05 % | 2019-06 |
| 6 | TAO/USDT | 3,2 | 12 / 14 / 16 | 4,89 | 0,354 | 13 | 0,05 % | 2023-03 |
| 7 | DOT/USDT | 3,0 | 10 / 11 / 3 | 8,07 | 0,817 | 12 | 0,05 % | 2020-08 |
| 8 | WXT/USDT | 1,4 | 5 / 8 / 4 | 2,62 | 0,526 | 6 | 0,08 % | 2024-12 |
| 9 | KAS/USDT | 1,3 | 26 / 15 / 1 | 3,81 | 0,256 | 30 | 0,05 % | 2022-09 |
| 10 | MEY/USDT | 1,2 | 18 / 13 / 15 | 27,73 | 1,851 | 1 | 0,08 % | 2025-04 |
| 11 | S/USDT | 1,2 | 7 / 7 / 14 | 12,37 | 1,765 | 6 | 0,08 % | 2025-01 |
| 12 | HYPE/USDT | 1,2 | 3 / 2 / 3 | 3,55 | 1,192 | 2 | 0,05 % | 2025-03 |
| 13 | NES/USDT | 1,1 | 94 / 94 / 93 | 66,45 | 0,707 | 107 | 0,08 % | 2026-06 |
| 14 | FOXSY/USDT | 1,0 | 34 / 20 / 19 | 7,03 | 0,353 | 40 | 0,2 % | 2024-05 |

- **Tutti e 14:** maker dichiarata 0, compatibili a 10 e a 20 USDT (minimo ≤ 2,83 USDT), `st = false`.
- **Raccomandati: ENA/USDT, BNB/USDT, INJ/USDT.** La selezione dipende solo dai dati e dalle regole fissate prima.

## 4. Audit metodologico

L'audit usa solo le evidenze ER02D esistenti (`audit02e.py`, `audit.json`) e non riclassifica ER02D.

### 4.1 Tempo di book statico

**Il recorder registra le quotazioni migliori (`MARKET_TICKER`) ogni ~100 ms anche quando non cambiano:**

- 18.350 record per simbolo, intervallo mediano 100 ms, massimo 119 ms;
- il top è invariato nel 99,8 % dei casi su BRL.

È un **heartbeat** che dimostra la continuità. La regola ER02D (intervalli > 1 s senza peso) ha quindi scartato soprattutto tempo osservato:

| | Pesato da ER02D (≤ 1 s) | > 1 s, statico verificato (heartbeat ≤ 1 s, top uguale) | > 1 s, top del ticker ≠ top del book | > 1 s senza heartbeat |
| --- | --- | --- | --- | --- |
| BRL | 375 s (21 %) | 1.426 s (79 %) | 0 | 0 |
| ETC | 305 s (17 %) | 1.444 s (80 %) | 49 s (3 %) | 0 |
| SHIB | 267 s (15 %) | 1.020 s (57 %) | **514 s (29 %)** | 0 |

- **Spread in tick con la regola di continuità:** SHIB 91,7 % multi-tick (88,0 % con ER02D), mediana sempre 3 tick. BRL ed ETC restano a un tick. **Le conclusioni descrittive di ER02D non cambiano.**
- **Markout:** perdeva più della metà dei dati. Il mid era preso solo dai record di book entro 1 s. Hanno un markout a 5 s solo 154 fill SHIB A su 366 e 402 C su 1.214.
- **Rischio non risolto:** per SHIB, nel 29 % del tempo il top del book ticker differisce dal top dell'ultimo record di profondità senza un nuovo record. Può essere ritardo dello stream di profondità o una differenza di semantica fra i due canali. Va misurato, non assunto.
- **Rappresentazione corretta:**
  - **metriche di mercato:** si porta avanti l'ultimo book ACTIVE finché il ticker conferma continuità (heartbeat ≤ 1 s) e lo stesso top; altrimenti l'intervallo è escluso e contato;
  - **controfattuale:** resta nativo. La Paper V2 **non usa il book ticker** (`BOOK_TICKER_NOT_A_PAPER_SOURCE` in `market_event_adapter.py`) e il PaperExchange considera un livello noto solo per 1.000 ms (`max_book_age_ms`). Un book statico produce coda UNKNOWN per design, e la quota KNOWN misura la conoscenza di STARK, non la verità del mercato.

### 4.2 Campioni Q0

- **Senza modifiche, il recorder non li registra.** Lo schema e il recorder supportano `CLOCK_SAMPLE` (`record_clock_sample`), ma nessun chiamante del runner `run_mexc_validated_capture` lo usa e la CLI non ha opzioni di clock. ER02D ne ha infatti 0.
- **Alternativa senza toccare codice produttivo:** uno script di ricerca esterno al repository che usa `acquire_clock` di `public_clock.py`, come Trial 5:
  - 20 campioni `/api/v3/time` subito prima e una chiusura subito dopo la cattura;
  - in un file separato, sullo stesso orologio di macchina;
  - limita (D − L) con un intervallo invece di L_p1.

  Sono nuove richieste pubbliche: servono autorizzazione e una prova offline con `fetch_time` finto. Senza autorizzazione resta L_p1, dichiarato come in ER02D.

### 4.3 Griglia di prezzo della politica C

- **Tutti i 16.036 prezzi C di SHIB stanno sulla griglia dichiarata:** sono calcolati in `Decimal` come bid + tick e ask − tick.
- **Difetto: con spread di 2 tick, bid + 1 = ask − 1.** BID e ASK quotano lo **stesso prezzo**:
  - è il 24,9 % delle decisioni C;
  - vale il 30 % dei fill C (366 su 1.214);
  - in 53 decisioni entrambi i lati risultano eseguiti.

  Un ordine reale `LIMIT_MAKER` arrivato per secondo incrocerebbe il primo e verrebbe rifiutato; il controfattuale simula i due lati in modo indipendente.
- **Correzione:** C solo con spread ≥ 3 tick.
- **Resta comunque:** la griglia è dichiarata e non verificata con ordini.

### 4.4 Confronto A/C causale

**In ER02D A è valutata su tutte le decisioni, C solo dove lo spread è ≥ 2 tick.** Sulle stesse decisioni (SHIB) il confronto regge:

| | Decisioni | KNOWN | Con fill |
| --- | --- | --- | --- |
| A, tutte | 17.870 | 10,87 % | 1,96 % |
| A, sulle decisioni con C | 16.036 | 10,96 % | 2,07 % |
| C | 16.036 | 37,05 % | 6,46 % |

**Il confronto va comunque reso esplicitamente appaiato:** stesse D, stessa informazione, stesso arrivo; A riportata anche sul sottoinsieme.

### 4.5 Fill, decisione e capitale

Le tre unità danno numeri diversi. Ecco SHIB, markout a 5 s:

| | Per fill | Pesato per nozionale | Per decisione |
| --- | --- | --- | --- |
| A | −1,97 bps | −2,26 bps | −0,017 bps dei 20 USDT ipotetici |
| C | −1,00 bps | −1,49 bps | −0,026 bps dei 20 USDT ipotetici |

- **Per fill:** misura la selezione avversa condizionata all'esecuzione.
- **Per decisione:** include la probabilità di fill.
- **Per capitale:** richiede un programma di ordini realizzabile. Con la griglia di 200 ms e una vita di 4,6 s sono vivi ~23 ordini ipotetici per lato, cioè ~460 USDT per lato: **non compatibile** con un budget di 10 USDT.

**Da dichiarare separatamente,** con un programma non sovrapposto (un ordine per lato alla volta) per l'unità per capitale.

### 4.6 Decisioni sovrapposte

**Lo stesso trade riempie molti ordini ipotetici:**

| | Fill | Eventi di mercato distinti (lato, istante del trade) | Media fill per evento | Massimo |
| --- | --- | --- | --- | --- |
| SHIB A | 366 | 26 | 14,1 | 23 |
| SHIB C | 1.214 | 73 | 16,6 | 46 |
| ETC A | 47 | 2 | 23,5 | 40 |

- **Il campione effettivo di SHIB C sono 73 eventi, non 1.214 fill.** Il bootstrap per blocchi di 60 s ne tiene conto in parte; la numerosità dichiarata no.
- **Correzione:** unità primaria = osservazione deduplicata per (lato, istante del trade, prezzo di fill). Si riportano anche fill, eventi e blocchi.

### 4.7 Perché non è una strategia Paper integrata

- **Ordini indipendenti:** niente inventario, skew, Risk, OMS, requote, rearm o limiti di capitale, e i lati BID e ASK non interagiscono.
- **Vincoli d'ordine:** il PaperExchange non rifiuta un ordine che arriva incrociato. Lo rende UNKNOWN e può eseguirlo, mentre `LIMIT_MAKER` lo rifiuterebbe; non esiste self-trade prevention.
- **Fonte degli eventi:** derivati da differenze tra snapshot nella banda di 100 bps, senza ID di trade né L3; per SHIB la profondità diverge dal book ticker (§4.1).
- **Tempi:** approssimati senza Q0 (§4.2), e non è il frame causale della Paper V2.
- **Costi e P&L:** tick e fee solo dichiarati; nessun P&L certificato, nessuna contabilità, nessun costo d'uscita realizzato.
- **Campione:** una sola sessione per cattura.

## 5. Protocollo preregistrabile della cattura (proposta, non eseguita)

### Gate pre-cattura (richiedono autorizzazione)

1. **Gate 0, offline:**
   - HEAD = master = origin;
   - runtime, ccxt 4.5.78 e 3 source pin;
   - test mirati verdi (recorder schema 2, cattura validata, storico);
   - nessun processo Python, spazio disco;
   - integrità di ER02B, ER02C, ER02D ed ER02E.
2. **Script di analisi congelati con hash prima della cattura** (estensione di `micro02d.py` in un file nuovo) e collaudati sulla cattura ER02D. Il collaudo deve riprodurre i numeri ER02D con la regola ER02D e quelli di `audit.json` con le regole nuove.
3. **Gate 1, nuove richieste REST pubbliche:**
   - storico provato con `research.export_discovery_inputs` (universe/history) e `evaluate_market_history` per ENA, BNB e INJ: serve `PASS_HISTORY_PROVEN` per tutti e tre;
   - stato attivo, API e `LIMIT_MAKER` dall'universo esportato.

   **Se un simbolo fallisce: stop**, nessuna sostituzione e nessuna cattura parziale.
4. **Gate 2, opzionale:** campioni di clock prima e dopo la cattura (§4.2). Se non autorizzato o non valido: L_p1, dichiarato.

### Cattura (una sola)

```
python -B -m research.run_mexc_validated_capture --symbols ENA/USDT BNB/USDT INJ/USDT --duration-seconds 1800
  --recovery-policy FAIL_STOP --transport-recovery-policy FAIL_STOP --record-band-bps 100
  --record-max-levels-per-side 5000 --output <econ_research_02e/capture/capture.raw.jsonl>
```

- Nessun retry e nessuna recovery permissiva.
- Qualificazione identica a ER02D: `COMPLETE`, schema 2, zero scarti o rifiuti, stati ACTIVE, hash registrati. Una cattura non qualificata non può superare i criteri.

### Analisi (regole fissate ora)

- **Tempo:** si porta avanti l'ultimo book ACTIVE con continuità verificata dal book ticker (§4.1); gli intervalli non verificati sono esclusi e contati. La regola ER02D si riporta come secondaria.
- **Mid per i markout:** ultimo `MARKET_TICKER` con tempo exchange ≤ t + h ed età ≤ 1.000 ms; i mancanti si contano. Con la regola ER02D come secondaria.
- **Decisioni:** griglia di 200 ms in ricezione locale; ordine ipotetico da 20 USDT.
  - **A:** al touch.
  - **C:** + 1 tick dentro lo spread, **solo con spread ≥ 3 tick** (prezzi in `Decimal` sul tick dichiarato).
  - **Confronto appaiato** sulle decisioni in cui C è applicabile. Variante C ≥ 2 tick solo come confronto con ER02D.
- **Motore:** PaperExchange nativo congelato, eventi da snapshot come in ER02D (banda interna 90 bps).
  - Arrivo = tempo exchange di D + 105 ms, con D limitato da Q0 se il Gate 2 è valido, altrimenti `wall − L_p1`.
  - Vita 4,6 s più cancel.
- **Unità:**
  - **primaria:** osservazione deduplicata (lato, istante del trade, prezzo di fill);
  - **secondarie:** per fill (come ER02D), per nozionale, per decisione;
  - **diagnostico di capitale:** un programma non sovrapposto, un ordine per lato alla volta.
- **IC95:** bootstrap per blocchi di 60 s (tempo di decisione), 2.000 ricampionamenti, seme fisso, percentili 2,5 e 97,5.
- **Diagnostica obbligatoria:**
  - quota di tempo con top del ticker diverso dal top del book;
  - decisioni C con incrocio all'arrivo;
  - eventi distinti per simbolo.

### Criteri di prosecuzione esplorativa (per simbolo, invariati da ER02D)

1. FIFO KNOWN della politica C ≥ 50 % delle decisioni C. Valgono LEVEL o EMPTY all'arrivo, con la semantica nativa.
2. Almeno 10 blocchi di 60 s con almeno un fill C.
3. Estremo superiore dell'IC95 del markout a 5 s della politica C, unità primaria, > 0.
4. Almeno 10 trade/min (record `MARKET_TRADE` / minuti della finestra).

**Esiti:**

- un simbolo che soddisfa tutti e quattro i criteri, con cattura qualificata, è `CONTINUE_EXPLORATION`; altrimenti `STOP_FOR_SYMBOL`;
- con 0 simboli su 3, l'ipotesi «più tick, tick piccolo» si scarta per lo stack attuale, come previsto da ER02D;
- con 1–3 simboli, si approfondisce solo su quelli, con un nuovo protocollo e più sessioni.

**Questi criteri servono solo a decidere se approfondire. Non dimostrano un edge positivo.**

- Un estremo superiore dell'IC sopra zero dice soltanto che un markout non negativo **non è escluso**. Non è una stima di redditività positiva, e la media può restare negativa, come per SHIB C.
- Tre simboli danno tre occasioni di passare: un falso positivo è plausibile.
- Nessuna soglia cambia dopo i dati.

## 6. Rischi irrisolti

- **Spread in bps piccolo:** BNB 1,34 bps (tick 0,13) ed ENA 3,15 bps (tick 0,46). Un tick di miglioramento vale 0,1–0,5 bps, mentre la selezione avversa osservata su SHIB era 1–2 bps. I criteri non vincolano lo spread in bps, quindi un esito positivo potrebbe non lasciare margine economico. **È una caratteristica della regola congelata, non un motivo per sostituire i simboli.**
- **Spread istantaneo instabile:** ENA 3–15 tick, BNB 1–12 nei tre snapshot. Per SHIB gli snapshot dicevano 5 tick e la cattura ha misurato una mediana di 3.
- **Divergenza profondità / book ticker** (SHIB 29 % del tempo): non spiegata; può distorcere eventi e top derivati.
- **Mercati molto liquidi** (BNB, ENA): code al touch probabilmente grandi e concorrenza di market maker veloci.
- **Selezione non esaustiva:**
  - 281 mercati esclusi per conteggio ambiguo, una regola conservativa che penalizza i mercati con molti tick (W, NEAR, LIT, ZRO…);
  - 150 asset Ondo assenti dallo snapshot 2.
- **Storico solo dichiarato** fino al Gate 1; tick e fee solo dichiarati.
- **Una sessione di 30 minuti in un solo orario:** dipendenza dal regime.
- **Limiti del modello controfattuale:** §4.7.

## 7. Condizioni per autorizzare o bloccare il test

**Autorizzare solo se:**

- l'utente autorizza esplicitamente: Gate 1 (richieste di storico e universo per ENA, BNB e INJ), eventualmente Gate 2 (clock) e **una** cattura di 30 minuti;
- gli script di analisi sono congelati con hash e collaudati sulla cattura ER02D prima del lancio;
- Gate 0 e Gate 1 superati per tutti e tre i simboli.

**Bloccare se:**

- uno dei tre non è `PASS_HISTORY_PROVEN`, o non è attivo, API e `LIMIT_MAKER` al preflight (nessuna sostituzione);
- un test fallisce, cambia un componente congelato o le evidenze precedenti non sono integre;
- il collaudo degli script sulla cattura ER02D non riproduce i numeri attesi;
- serve modificare codice produttivo (recorder, runner, PaperExchange) per eseguire il protocollo.

**Dopo la cattura:** nessun retry. Se non è qualificata: affidabilità ridotta, nessun `CONTINUE_EXPLORATION`.

Mi fermo qui. Nessuna altra acquisizione senza autorizzazione.
