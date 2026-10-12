# STARK — Economic Research 02C: tick, commissioni e validazione del prescreen

**Decisione: PARTIAL.**

- **Disponibile:** tick dichiarato e coerente coi prezzi osservati, spread in tick, minimi d'ordine, compatibilità a 10 e 20 USDT, fee dichiarate per simbolo, età dichiarata del listing.
- **Non verificabile pubblicamente:** la fee **effettiva**, che dipende dall'account e dalle promozioni, e l'accettazione degli ordini al tick (serve un ordine, vietato).

Queste lacune non impediscono di progettare la prossima cattura.

| Voce | Valore |
| --- | --- |
| Baseline verificata | `9be5f721547d5b9e683b29112fb80287b4e70a57` (HEAD = origin all'avvio) |
| Commit di ER02B su richiesta dell'utente | `e3ffd84` (solo documento) |
| Acquisizione | **una sola**, REST pubblico, 2026-10-12 16:55:36–16:55:44 UTC: `load_markets` 3,1 s, `defaultSymbols` 5,0 s, `fetch_tickers` 0,2 s |
| Adapter | `ValidatedMexc` con ccxt 4.5.78 (source pin), `require_validated_public_exchange`; nessuna credenziale, nessuna WebSocket, nessun ordine |
| Output (fuori repository) | `C:/Users/flavi/Documents/Python/Progetti/stark_evidence/econ_research_02c/` |

Contenuto della cartella di output:

- `acquisition.json` (SHA-256 `aa0d1a65…13ce`, dati grezzi ccxt e `info` dell'exchange);
- `metadata_analysis.json` (`c581e058…`);
- `leads_cohort.csv` (`392fbc14…`);
- script `acquire_metadata.py` e `analyse_metadata.py`;
- `outputs.sha256`.

Lo script d'acquisizione crea l'output in modo esclusivo, quindi non può essere rieseguito sullo stesso file. Il producer `discovery_input_export.py` non è stato modificato.

## 1. Stato delle evidenze ER02B

- I tre snapshot originali hanno hash corrispondenti al manifest: S1 `c6579e49…`, S2 `4d1fa5e5…`, S3 `0e43e3b4…`.
- Test mirati offline: runner del prescreen (32 test) e shortlist, verdi.
- Repository, modifiche locali, hook, registry e artefatti storici sono invariati.

## 2. Diagnosi dei 150 mercati mancanti nello snapshot 2

**Correzione a ER02B e alla premessa del task.** I 150 mercati **non** sono stati esclusi dal filtro budget né dai controlli del ticker. I conteggi per stadio salvati negli snapshot lo mostrano.

| Stadio (`filter_gate0` / budget / prescreen) | S1 | S2 | S3 |
| --- | --- | --- | --- |
| Spot USDT attivi | 1.410 | 1.410 | 1.410 |
| **Abilitati API** (`id ∈ defaultSymbols`) | 1.410 | **1.260** | 1.410 |
| LIMIT_MAKER / idonei | 1.410 | 1.260 | 1.410 |
| Budget-compatibili | 1.410 | 1.260 | 1.410 |
| Righe del prescreen (volume > 0) | 1.408 | 1.258 | 1.408 |

- **Stadio identificato:** l'esclusione avviene al Gate 0, controllo `market.id ∈ defaultSymbols` (`fetch_mexc_api_symbols`, endpoint pubblico `defaultSymbols`). Il filtro budget non ha escluso nulla in nessuno snapshot.
- Le 2 righe in meno tra budget-compatibili e prescreen, in ogni snapshot, sono mercati con volume non valido o nullo.
- **Popolazione:** i 150 sono esattamente quelli presenti in S1 e S3 e assenti in S2 (nessun altro simbolo varia).
  - 149 hanno il suffisso «ON» (es. AAPLON, ABNBON, XOMON), più `OIL(USOON)`;
  - nei metadati attuali 148 sono classificati dall'exchange come **«Tokenized Stocks»**, e i 2 restanti (SOXLON, SOXSON) hanno nome «(Ondo)»;
  - mediana dello spread in S1 0,9 bps, volume 103k–372k.

  L'altra famiglia di azioni tokenizzate («…X»: AAPLX, NVDAX…) era presente in S2. Dei 164 simboli con suffisso «ON», i 15 non assenti sono nomi crypto ordinari (AEON, ELON, ION, RON…).
- **Causa lato exchange:** `HISTORICAL_CAUSE_NOT_IDENTIFIABLE`. Gli snapshot non conservano la risposta di `defaultSymbols`. Il dato è compatibile con una rimozione temporanea della famiglia Ondo dalla lista API (ipotesi, non dimostrata).
- **Oggi** (acquisizione 02C) tutti e 150 sono attivi e abilitati via API (1.410 su 1.410). Verifica il comportamento attuale, non la causa storica.

**Errata per ER02B §2 e §8:** «150 mercati non hanno superato i controlli del ticker» va letto come «150 mercati tokenizzati Ondo erano assenti dalla lista pubblica `defaultSymbols`». La conseguenza (mediane e stabilità NOT_EVALUABLE per quei simboli) resta valida. Il file di ER02B non è stato modificato.

## 3. Metadati raccolti e fonti

| Dato | Fonte pubblica | Note |
| --- | --- | --- |
| Simbolo, ID, spot, attivo, LIMIT_MAKER, `isSpotTradingAllowed`, `status` | `exchangeInfo` (via ccxt `load_markets`, campo `info`) | |
| Abilitazione API | `defaultSymbols` | |
| `quotePrecision` (decimali di prezzo), `baseSizePrecision`, `quoteAmountPrecision`, `maxQuoteAmount` | `exchangeInfo` | `precisionMode` ccxt = `TICK_SIZE`: il tick di ccxt è **derivato** dai decimali |
| Filtri | `exchangeInfo.filters` | Esiste solo `PERCENT_PRICE_BY_SIDE`; **nessun `PRICE_FILTER`/`tickSize` pubblicato** |
| `makerCommission` / `takerCommission` | `exchangeInfo` per simbolo | Valori dichiarati dall'exchange, non effettivi per account |
| `conceptPlates`, `fullName`, `firstOpenTime`, `st` | `exchangeInfo` | Età del listing **dichiarata**, non verificata sulle candele |
| Bid, ask, quantità, ultimo prezzo, volume 24 h, `closeTime` | `ticker/24hr` (un solo fetch) | Bid e ask dello stesso record: coerenti nel tempo per simbolo |

## 4. Tick e spread in tick

MEXC non pubblica un tick size esplicito. I livelli di evidenza sono quindi dichiarati:

- **TICK_DECLARED_GRANULARITY_OBSERVED:** tick = 10^−`quotePrecision`, uguale a quello di ccxt; tutti i prezzi del ticker stanno sulla griglia; almeno un prezzo usa l'ultimo decimale. È il caso di 1.409 mercati su 1.410.
- **TICK_DECLARED_ONLY:** nessun prezzo osservato esercita l'ultimo decimale, quindi un tick effettivo più grosso non è escluso (1 mercato).
- **TICK_UNVERIFIED:** nessun mercato.

Nessun livello equivale a una prova d'accettazione dell'ordine.

Spread attuale calcolato **solo dal bid/ask dello stesso record**: **243 mercati su 1.410 hanno uno spread di un solo tick**.

**I cinque lead**

| Lead | Tick dichiarato | Tick in bps (ora) | Bid / ask (ora) | Spread ora | Tick | Classe |
| --- | --- | --- | --- | --- | --- | --- |
| SHIB/USDT | 1e-9 | 1,88 | 0,00000531 / 0,000005315 | 9,41 bps | **5** | più tick |
| CT/USDT | 0,0001 | 2,86 | 0,3492 / 0,3497 | 14,31 bps | **5** | più tick |
| ETC/USDT | 0,01 | **12,11** | 8,25 / 8,26 | 12,11 bps | **1** | un tick |
| BRL/USDT | 0,0001 | **5,02** | 0,1991 / 0,1992 | 5,02 bps | **1** | un tick |
| MAP/USDT | 0,00001 | **29,11** | 0,00343 / 0,00344 | 29,11 bps | **1** | un tick |

**Riesame dell'ipotesi di ER02B («spread invariato = un tick»):**

- **Confermata** per ETC, BRL e MAP: oggi lo spread è un tick, pari allo spread invariato di ER02B.
- **Smentita** per SHIB: lo spread è di 5 tick, e l'ultimo prezzo 0,000005312 sta dentro lo spread. Lo spread costante di 9,3 bps non è un vincolo di tick.

Il confronto tra ER02B e l'osservazione di oggi è a 12–42 minuti di distanza e non costituisce un book osservato nello stesso istante.

**Dato economico decisivo.** Nei tre mercati a un tick, quel tick vale **5–29 bps**: da ~125 a ~730 volte ETH/USDT (0,04 bps).

- Il problema di ETH (spread catturabile irrisorio) non vale qui.
- Vale invece la logica della coda: con lo spread a un tick non si può migliorare il prezzo, e la posizione FIFO al touch decide se si viene eseguiti.

**Coorte storica (23 mercati 500k / 8–25 di ER02B).** Ora tutti abilitati via API e con tick osservato. Lo spread in tick va da **1** (UPC, tick di 7,0 bps) a **2.152** (BTW, tick di 0,006 bps). Tick ≥ 4 bps in 5 mercati: RSR 4,4, CTM 4,7, XDP 4,7, UPC 7,0, US 9,0. Dettaglio completo in `leads_cohort.csv`.

## 5. Minimi d'ordine

Per tutti i lead e per l'intera coorte:

- `cost.min` = 1 USDT (`quoteAmountPrecision` = 1), minimo nozionale calcolato dalla funzione nativa = 1 USDT;
- **compatibili con ordini da 10 e da 20 USDT**;
- nozionale massimo 2.000.000 USDT.

| Lead | Step di quantità (ccxt) | Quantità minima (`baseSizePrecision`) |
| --- | --- | --- |
| SHIB | 1 | 10.000 SHIB (~0,05 USDT) |
| CT | 0,01 | — |
| ETC | 0,001 | 0,1 ETC (~0,83 USDT) |
| BRL | 0,01 | — |
| MAP | 0,01 | — |

## 6. Commissioni

Fee **dichiarate** per simbolo in `exchangeInfo`:

- **maker 0 su tutti i 1.410 mercati attivi**;
- **taker:** 0,08 % (1.081 mercati), 0,05 % (181), 0,20 % (145, nessuno tokenizzato), 0 (3: USD1, XRP, USDC).

| Lead | Maker dichiarata | Taker dichiarata | Stato |
| --- | --- | --- | --- |
| SHIB | 0 | 0,05 % | `DECLARED_PUBLIC_SYMBOL_VALUE`; effettiva **FEE_NOT_VERIFIED** |
| CT | 0 | 0,08 % | idem |
| ETC | 0 | 0,05 % | idem |
| BRL | 0 | 0,08 % | idem; l'exchange espone anche l'etichetta **«0 Fees»**, in conflitto con la taker dichiarata: promozione non verificata |
| MAP | 0 | 0,08 % | idem |

- I valori `maker`/`taker` di ccxt coincidono con quelli dichiarati; non li tratto come fee garantite.
- Fee effettiva per account (VIP, sconti MX, promozioni e loro validità): **non verificabile senza endpoint autenticati**.
- Nessuna documentazione di promozione è stata consultata, per evitare acquisizioni non previste.

## 7. Tabella comparativa dei cinque lead

| | SHIB | CT | ETC | BRL | MAP |
| --- | --- | --- | --- | --- | --- |
| Spread mediano ER02B | 9,34 | 17,05 | 12,04 | 5,02 | 29,11 |
| Tick (bps) / evidenza | 1,88 / osservato | 2,86 / osservato | 12,11 / osservato | 5,02 / osservato | 29,11 / osservato |
| Spread ora in tick | 5 | 5 | 1 | 1 | 1 |
| Volume 24 h (ER02B → ora, USDT) | 1,04 M → 1,02 M | 3,2 M → 3,5 M | 148 k → 142 k | 754 k → 752 k | 165 k → 165 k |
| 10 / 20 USDT | sì / sì | sì / sì | sì / sì | sì / sì | sì / sì |
| Fee maker / taker (dichiarate) | 0 / 0,05 % | 0 / 0,08 % | 0 / 0,05 % | 0 / 0,08 % (etichetta «0 Fees») | 0 / 0,08 % |
| Listing dichiarato | 2021 (~5,5 anni) | **2026-09-30 (12 giorni)** | precedente al campo | 2025-03 (~19 mesi) | 2025-11 (~10 mesi) |
| Quantità al best (ora) | bid 683 M / ask 9,4 M SHIB | 42,25 / 42,25 | **bid 1,2** / ask 2.507 ETC | 2,14 M / 1,42 M BRL | 1,24 M / 0,63 M MAP |
| Selezione avversa storica | nessuna osservazione | ER02A W01: markout medio 1 s +0,42 bps [−0,72; +1,56], D fallito a 5 s | nessuna | nessuna | nessuna |
| Rischi ignoti | profondità, coda, frequenza dei trade | profondità, storia breve | coda al touch, bid sottile, inventario (volume basso) | flusso stablecoin/FX, coda al touch | mercato sottile, inventario, tick enorme |

- **CT ha 12 giorni di listing dichiarato:** non soddisfa lo storico ≥ 30 giorni di alcun profilo ER02A, e nemmeno della discovery (30 giorni). ER02B lo indicava come lead «che supera tutti i filtri osservabili» perché lo storico non era disponibile.
- Altri due mercati della coorte hanno meno di 30 giorni dichiarati: CTM (13) e XDP (11).
- Non ho calcolato alcun P&L atteso né probabilità di redditività.

## 8. Limiti dei dati

- **Tick:** dedotto dai decimali dichiarati e confermato dalla granularità dei prezzi del ticker. Non è un `tickSize` pubblicato né una prova di accettazione degli ordini.
- **Book:** il ticker 24 h dà solo il best bid/ask con le quantità a un istante, senza profondità, coda o trade.
- **Fee:** solo dichiarate; quelle effettive e le promozioni (es. «0 Fees» di BRL) non sono verificate.
- **Età del listing:** `firstOpenTime` dichiarato, non candele (ETC non ha il campo).
- **Una sola acquisizione:** nessuna misura di stabilità.
- **Anomalia S2:** lo stadio è identificato; la causa lato exchange no.

## 9. Proposta di massimo tre simboli per la prossima cattura

Criteri dichiarati qui, sui metadati e non sugli esiti, senza toccare il Discovery Gate congelato:

1. **Fattibilità tecnica:** attivo, abilitato API, LIMIT_MAKER, compatibile 10/20 USDT, tick con granularità osservata.
2. **Storico dichiarato ≥ 30 giorni** (regola già presente in ER02A e nella discovery).
3. **Un rappresentante per struttura di quotazione**, per confrontare meccanismi diversi invece di massimizzare lo spread:
   - (a) un tick con tick rilevante (≥ 5 bps) e volume ≥ 500k;
   - (b) un tick con tick rilevante e volume < 500k, preferendo il tick relativo più piccolo;
   - (c) più tick con tick piccolo e volume ≥ 500k, preferendo il volume più alto tra i lead.

| Struttura | Scelta | Motivazione | Esclusi |
| --- | --- | --- | --- |
| (a) un tick, volume ≥ 500k | **BRL/USDT** (tick 5,02 bps, 752k) | Unico lead con un tick rilevante e volume ≥ 500k | — |
| (b) un tick, volume < 500k | **ETC/USDT** (tick 12,1 bps, 142k) | Tick relativo più piccolo della sua struttura | MAP (29 bps): tick e sottigliezza estremi; **non** si sceglie lo spread maggiore |
| (c) più tick, tick piccolo | **SHIB/USDT** (5 tick da 1,88 bps, 1,02 M) | Unico lead di questa struttura con storico ≥ 30 giorni | CT, per storico dichiarato di 12 giorni |

## 10. Un solo prossimo esperimento consigliato

Da autorizzare separatamente: **una cattura pubblica validata di 30 minuti** (strumento di cattura esistente, schema 2, FAIL_STOP, read-only) su **BRL/USDT, ETC/USDT e SHIB/USDT**, con simboli e analisi congelati prima della cattura.

Analisi offline senza nuove richieste:

- per i mercati a un tick: dimensione della coda al touch e sua dinamica, frequenza con cui il livello si svuota, trade che attraversano il livello;
- per tutti: frequenza e lato dei trade, profondità a 50 bps nel tempo, post-fill move e markout con R2 come riferimento informativo, ed età del livello all'arrivo con il metodo di ER01.

Lo scopo è misurare se un tick di 5–12 bps, con code reali, offra una struttura economica diversa da ETH/USDT. Non è una campagna di Discovery, non applica né modifica il Discovery Gate V1 e non promuove candidati.

Nessuna modifica a codice produttivo, Pair Selector, Discovery Gate, registry o evidenze storiche; nessuna Paper, nessun ordine; una sola acquisizione read-only; nessun commit né push di questo report.
