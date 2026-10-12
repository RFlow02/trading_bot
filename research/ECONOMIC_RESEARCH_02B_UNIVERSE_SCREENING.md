# STARK — Economic Research 02B: Universe Screening Express

**Esito della campagna: COMPLETE.** Tre snapshot read-only dell'intero universo spot MEXC (REST pubblico, nessuna credenziale, nessuna WebSocket, nessun ordine), con prescreen esistente a soglie neutre e analisi offline pre-registrata.

| Voce | Valore |
| --- | --- |
| Baseline del codice | `cb8d120225d2633255f38417134b724e8d84fa18`; HEAD alla raccolta `9be5f72…` (aggiunge solo i report ER01/ER02A) |
| Entrypoint | `python -B -m research.run_pair_selection --prescreen-only --budget 10 --min-quote-volume 0 --min-spread-bps 0 --max-spread-bps 100000 --selector-config research/pair_selector_EXPLORATORY_UNVALIDATED_v1.json` (config sha `bfc54d96…`, in prescreen-only non è un gate) |
| Interprete | CPython 3.14 di sistema, ccxt 4.5.78 (pin di `ValidatedMexc`) |
| Evidenze (fuori repository) | `C:/Users/flavi/Documents/Python/Progetti/stark_evidence/econ_research_02b/` |

Contenuto della cartella delle evidenze:

- `PROTOCOL.md` (sha `6c62c563…`), congelato prima della raccolta;
- `orchestrate.py` (sha `2089b98e…`) e `analyse.py`;
- `campaign_20261012T161353Z/`: snapshot, log, `manifest.ndjson`, `campaign_files.sha256`, `analysis.json`, `universe_summary.csv`.

**Verifiche prima del lancio:**

- 59 test del runner superati;
- configurazione validata offline;
- dry-run senza rete superato su 7 controlli su 7: calendario, ritardo senza sovrapposizione né deriva, errore transitorio che prosegue, errore strutturale e output mancante che si fermano, cartella e output esistenti rifiutati.

Il caricatore della `SelectorConfig` è quello della CLI; nessun file produttivo è stato modificato.

## 1. Risposte alle tre domande

1. **Quanto escludono i filtri storici.** La configurazione 500k / 8–25 bps ammette **23 mercati su 1.410 (1,6 %)**, calcolati sulle mediane dei 3 snapshot.

   Allargando a 100k / 3–100 bps i mercati diventano **261**. I 238 in più restano fuori per:
   - volume tra 100k e 500k: 91;
   - spread sotto 8 bps: 32;
   - spread sopra 25 bps: 9;
   - entrambe le cause: 106.

   Contarli non dice quanti siano economicamente interessanti: questo resta ignoto.
2. **Quali soglie verificare in modo prospettico.**
   - La **banda di spread stretta** (8–25 e 8–20) è la principale fonte di instabilità. Un candidato storico su due cambia tra snapshot a 15 minuti (Jaccard 0,40–0,56).
   - Le **soglie di volume** sono molto più stabili, perché il volume a 24 h è quasi identico tra snapshot.
   - Da verificare in modo prospettico: volume ≥ 250k contro ≥ 500k, e spread calcolato come **mediana di più snapshot** invece che da un singolo ticker.
3. **Quali mercati approfondire.** Cinque lead da celle diverse (§7), scelti con una regola dichiarata prima dei dati. Il risultato più importante però è un limite della regola stessa: in 4 lead su 5 la «stabilità» dello spread è con buona probabilità un **vincolo di tick**, cioè uno spread bloccato a un tick, la stessa condizione che su ETH/USDT ha reso la coda sconosciuta e l'economia negativa. Senza tick size non è certificabile.

## 2. Integrità dei tre snapshot

| # | Avvio UTC (orchestratore) | Ritardo | Durata | Stato | SHA-256 dell'output | Righe |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 16:13:53 (T+0) | 0,001 s | 8,3 s | PRESCREEN_COMPLETE, 0 errori | `c6579e49…332a` | 1.408 |
| 2 | 16:28:53 (T+15) | 0,000 s | 9,3 s | PRESCREEN_COMPLETE, 0 errori | `4d1fa5e5…0d96` | 1.258 |
| 3 | 16:43:53 (T+30) | 0,000 s | 9,5 s | PRESCREEN_COMPLETE, 0 errori | `0e43e3b4…e0e8` | 1.408 |

- Gli hash coincidono col manifest; `git_head` è `9be5f72` in tutti; la campagna è durata 1.809,5 s; nessun retry.
- Nello **snapshot 2, 150 mercati** (tutti a basso volume, 100k–372k USDT) non hanno superato i controlli del ticker. La causa non è registrata e non viene ricostruita.
- Per quei simboli mediane e stabilità sono `NOT_EVALUABLE`: i conteggi della fascia 100k–500k nello snapshot 2 sono sottostimati.

## 3. Universo ammissibile e ticker validi

- **Universo:** 3.081 mercati in totale, di cui 1.485 spot USDT; 1.410 attivi, con API e LIMIT_MAKER; 1.410 budget-compatibili (1.260 nello snapshot 2); 1.408 / 1.258 / 1.408 righe con ticker valido e volume > 0.
- **Volume quote 24 h (snapshot 1):**
  - p10 15,8k, p25 55,5k, p50 **68k**, p75 149k, p90 312k, p99 6,9M;
  - **927 mercati sotto 100k**, 310 tra 100k e 250k, 69 tra 250k e 500k, 33 tra 500k e 1M, 27 tra 1M e 2M, 42 da 2M in su.
- **Spread istantaneo (snapshot 1):** p10 1,8, p25 7,2, p50 **22,1**, p75 55,7, p90 124,5 bps; 187 sotto 3, 84 tra 3 e 5, 97 tra 5 e 8, **393 tra 8 e 25**, 181 tra 25 e 40, 274 tra 40 e 100, 192 sopra 100.
- **Tick size, fee maker/taker per simbolo, storico:** **NOT_AVAILABLE**. L'output prescreen-only non li contiene e l'acquisizione non è stata ampliata.

## 4. Sensitività volume × spread

Mercati ammessi per snapshot (S1 / S2 / S3) e percentuale dei 1.410 attivi (S1):

| Volume ≥ | 3–100 bps | 5–40 bps | 8–25 bps | 8–20 bps |
| --- | --- | --- | --- | --- |
| 100k | 306 / 262 / 303 (21,7 %) | 211 / 191 / 221 (15,0 %) | 119 / 113 / 115 (8,4 %) | 101 / 91 / 93 (7,2 %) |
| 250k | 119 / 116 / 114 (8,4 %) | 80 / 83 / 86 (5,7 %) | 50 / 45 / 44 (3,5 %) | 41 / 37 / 35 (2,9 %) |
| **500k** | 66 / 65 / 64 (4,7 %) | 39 / 41 / 45 (2,8 %) | **23 / 23 / 19 (1,6 %)** | 22 / 19 / 17 (1,6 %) |
| 1M | 42 / 39 / 39 (3,0 %) | 27 / 27 / 30 (1,9 %) | 15 / 17 / 13 (1,1 %) | 15 / 14 / 11 (1,1 %) |
| 2M | 24 / 22 / 23 (1,7 %) | 15 / 17 / 19 (1,1 %) | 8 / 11 / 7 (0,6 %) | 8 / 9 / 7 (0,6 %) |

- **Volume:** passare da 500k a 250k raddoppia circa l'universo (23 → ~46 in 8–25); a 100k lo quintuplica (→ ~115). Qui la frequenza dei trade non è misurata. Nelle finestre ER02A anche mercati con 0,6–3 M di volume avevano solo 2–11 trade al minuto: sotto 500k fill rari e inventario lento da smaltire sono un rischio probabile, non ancora misurato.
- **Spread:** il tetto di 25 bps esclude relativamente pochi mercati liquidi (≥ 500k: 66 in 3–100 contro 39 in 5–40 e 23 in 8–25). La fascia 5–8 bps contiene 14 mercati con volume ≥ 500k sulle mediane (8 tra 500k e 2M, 6 sopra 2M).

## 5. Stabilità e turnover (15 minuti tra snapshot)

| Combinazione | Jaccard S1–S2 / S2–S3 / S1–S3 | In tutti e 3 / In almeno uno |
| --- | --- | --- |
| 500k / 8–25 (storica) | 0,48 / 0,40 / 0,56 | **11 / 34** |
| 500k / 3–100 | 0,79 / 0,77 / 0,76 | 53 / 78 |
| 1M / 8–25 | 0,52 / 0,43 / 0,47 | 8 / 24 |
| 250k / 5–40 | 0,66 / 0,69 / 0,69 | 61 / 108 |
| 100k / 3–100 | 0,73 / 0,70 / 0,79 | 224 / 355 |

- Più la banda è stretta, più il turnover è alto: molti mercati hanno lo spread vicino al bordo della banda e il singolo ticker li fa entrare e uscire.
- Ranking storico (top 5 per spread istantaneo, come `live_candidate_count = 5`): **13 simboli diversi in 15 posizioni**, quasi nessuna ripetizione. La dispersione relativa dello spread sui 3 snapshot arriva fino a 1,63 (USELESS).
- Ranking bilanciato ER02A (mediana in banda, ordinata per dispersione crescente): SHIB, RSR, CT, IO, LIT. Si sovrappone a quello storico solo per **CT**.
- **I due ranking misurano cose diverse:**
  - quello storico premia gli spread momentaneamente larghi;
  - quello bilanciato premia gli spread fermi, che in parte coincidono con spread bloccati a un tick (§7).

## 6. Confronto dei profili ER02A (definizioni invariate)

Solo criteri osservabili: mediana dello spread e volume sui 3 snapshot, più la dispersione. Tick, fee e storico sono NOT_AVAILABLE, quindi il **profilo completo è NOT_EVALUABLE** per tutti e tre.

| Profilo | Membri (criteri osservabili) | Con spread invariato (< 0,05 bps) | Note |
| --- | --- | --- | --- |
| Conservative (8–20, ≤ 0,5 × mediana, ≥ 2M) | **3** | 0 | Universo minimo |
| Balanced (8–25, ≤ 1,0 × mediana, ≥ 1M) | **12** | 1 (SHIB) | Ordine di grandezza dei candidati storici, ma più stabile |
| Exploratory (5–40, ≥ 250k) | **81** | 8 (ATOM, BRL, GRAM, MBG, SHIB, TRUMP, VR, XLM) | Universo 3,5 volte quello storico |

Su tutto l'universo, **210 dei 1.258 simboli presenti nei 3 snapshot hanno lo spread invariato**. Senza tick size non si distingue uno spread stabile per liquidità da uno bloccato a un tick.

## 7. Research lead preliminari

Regola pre-dichiarata (PROTOCOL §5): celle volume × mediana dello spread, minima dispersione relativa nella cella, ordine delle celle fissato prima dei dati. Sono **ipotesi di osservazione**, non candidati: nessun `DISCOVERY_CANDIDATE` o `CONFIRMED_CANDIDATE`, nessun edge, nessuna redditività.

Popolazione delle celle:

- 100k–500k: 8–25 → 91, 5–8 → 26, 25–40 → 30;
- 500k–2M: 8–25 → 13, 5–8 → 8, 25–40 → 2;
- ≥ 2M: 8–25 → 10, 5–8 → 6, 25–40 → 1.

| Lead | Cella | Spread S1 / S2 / S3 (bps) | Volume 24 h | Storica 500k / 8–25 | Profili osservabili |
| --- | --- | --- | --- | --- | --- |
| **SHIB/USDT** | 500k–2M · 8–25 | 9,34 / 9,34 / 9,36 | ~1,04 M | supera in tutti e 3 | Balanced, Exploratory |
| **CT/USDT** | ≥ 2M · 8–25 | 14,33 / 17,34 / 17,05 | ~3,2 M | supera in tutti e 3 | Conservative, Balanced, Exploratory |
| **ETC/USDT** | 100k–500k · 8–25 | 12,03 / 12,04 / 12,04 | ~148 k | fallisce (volume) | nessuno (sotto 250k) |
| **BRL/USDT** | 500k–2M · 5–8 | 5,02 / 5,02 / 5,02 | ~754 k | fallisce (spread) | Exploratory |
| **MAP/USDT** | 100k–500k · 25–40 | 29,11 / 29,11 / 29,11 | ~165 k | fallisce (volume e spread) | nessuno (sotto 250k) |

Per ciascun lead:

- **SHIB/USDT.**
  - Perché osservarlo: liquidità media, spread di ~9 bps fermo nei 3 snapshot.
  - Filtri storici: li supera.
  - Rischio principale: lo spread invariato fa sospettare un vincolo di tick. Un prezzo molto piccolo rende probabile uno spread di un tick, con una coda lunga al touch e nessun miglioramento di prezzo possibile.
- **CT/USDT.** È l'unico lead con spread variabile (dispersione 0,18) e volume ≥ 2M.
  - Supera tutti i filtri osservabili ed è nei due ranking.
  - È già stato osservato in calibrazione (ER02A, W01), con markout medio a 1 s di +0,42 bps, IC [−0,72; +1,56]: non significativo.
  - È il più vicino a un mercato con spread reale e catturabile; non per questo è profittevole.
- **ETC/USDT.**
  - Perché osservarlo: spread di 12 bps fermo, con volume basso.
  - Filtri storici: li fallisce per volume.
  - Rischi: vincolo di tick sospetto, frequenza di trade e smaltimento dell'inventario ignoti.
- **BRL/USDT.**
  - Perché osservarlo: probabile coppia su valuta fiat tokenizzata (non verificato), spread di 5 bps fermo.
  - Filtri storici: li fallisce per spread.
  - Rischi: vincolo di tick sospetto; flusso e selezione avversa probabilmente diversi da un token speculativo, ma non misurati.
- **MAP/USDT.**
  - Perché osservarlo: spread di 29 bps fermo con volume basso.
  - Filtri storici: li fallisce per volume e spread.
  - Rischi: vincolo di tick sospetto, mercato sottile, inventario potenzialmente non smaltibile.

**Dati necessari per tutti i lead:**

- tick size e fee maker/taker da metadati pubblici;
- profondità a 50 bps nel tempo;
- frequenza e lato dei trade;
- per la FIFO, aggiornamenti L2 del livello migliore (metrica ER01);
- post-fill move e markout (R2 e metodo ER01).

**Limite della regola.** Minimizzare la dispersione favorisce gli spread bloccati a un tick: 4 lead su 5 hanno spread invariato. Non cambio la regola a posteriori. Indico però che il criterio di stabilità di ER02A è **confuso dal tick**: va riformulato includendo il tick prima di qualsiasi uso prospettico.

## 8. Limiti dei dati

- Tre snapshot in 30 minuti, alle 16–17 UTC di un solo giorno: nessuna prova di stabilità giornaliera, forte dipendenza dall'orario.
- Il volume a 24 h si sovrappone al ~98 % tra snapshot: non è una misura indipendente.
- Lo spread è un solo campione del top of book per snapshot.
- 150 ticker assenti nello snapshot 2, per causa non registrata.
- Tick, fee e storico assenti: i profili completi e la diagnosi del vincolo di tick non sono valutabili.
- Il volume non misura frequenza dei trade, profondità sul lato debole né qualità del flusso (ER02A §6: nessuna correlazione con il markout su 15 finestre).
- Nessun test statistico; tutti i conteggi sono descrittivi.

## 9. Raccomandazione per la prossima campagna su pochi simboli

Da autorizzare separatamente. **Un solo esperimento, in due passi, read-only:**

1. **Metadati pubblici.** Una lettura dei metadati dei mercati per i 5 lead e i 23 storici, registrando tick, precisione e limiti, ed eventuali fee dichiarate pubblicamente (`NOT_AVAILABLE` se assenti). Serve a separare gli spread bloccati a un tick da quelli liquidi e a sostituire la regola di stabilità con una che includa il tick.
2. **Cattura validata di 30 minuti** con lo strumento di discovery esistente, su **3 simboli** scelti con regola congelata prima della cattura:
   - CT/USDT (spread variabile, liquido);
   - un lead con spread probabilmente bloccato a un tick, per controllo;
   - un lead sotto 500k.

   Poi analisi offline con R2 e con il metodo ER01: età del livello all'arrivo, quota di code note, markout con PaperExchange nativo.

L'obiettivo è misurare se tra i mercati esclusi dai filtri storici esista una struttura economica diversa da ETH/USDT, non promuovere candidati.

Nessuna ulteriore acquisizione è stata eseguita oltre ai tre snapshot. Nessuna modifica a codice produttivo, Pair Selector, Discovery Gate V1, registry o evidenze storiche.
