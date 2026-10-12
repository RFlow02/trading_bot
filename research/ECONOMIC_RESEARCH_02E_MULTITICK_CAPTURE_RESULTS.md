# Economic Research 02E — Cattura multi-tick: risultati

**Esito per criteri pre-registrati:**

| Simbolo | Esito |
| --- | --- |
| ENA/USDT | `STOP_FOR_SYMBOL` |
| BNB/USDT | `STOP_FOR_SYMBOL` |
| INJ/USDT | `CONTINUE_EXPLORATION` |

Secondo la regola congelata, l'ipotesi «più tick, tick piccolo» si approfondisce **solo su INJ**, con un nuovo protocollo.

**Lettura economica: nessuno dei tre mostra un markout non negativo.** INJ passa perché il suo intervallo di confidenza è largo, non perché la stima sia buona: il markout medio a 5 s della politica C è **−1,71 bps**, IC95 [−3,84; +0,23]. Su ENA e BNB lo stesso markout è negativo e significativo.

Il quadro rispetto a ER02D è cambiato:

- **La coda è osservabile:** quota KNOWN della politica C del 77–98 %.
- **I trade bastano:** 47–67 al minuto.
- **Resta la selezione avversa:** anche con un tick di miglioramento dentro uno spread di più tick, i fill del modello perdono in media 0,5–1,7 bps a 5 s, spread catturato incluso.

Nessuna redditività è dichiarabile. Nessun ordine, nessuna Paper, nessuna credenziale, nessuna modifica al codice. Report non committato.

## 1. Esecuzione e integrità

**Autorizzazione dell'utente:** «committa i report 02C, 02D e 02E, hai il permesso per proseguire con la run».

- **Report:** commit `aeea01c` (02C, 02D, 02E), spinto dall'hook. HEAD = master = origin = GitHub.
- **Gate 0:**
  - 103 test mirati verdi;
  - ccxt 4.5.78 = pin, 3 source pin;
  - `ValidatedMexc` senza credenziali;
  - nessun processo Python attivo.
- **Script congelati prima di ogni richiesta** (`PROTOCOL.md`, `micro02e.py`, `clock02e.py`):
  - il collaudo sulla cattura ER02D riproduce **identici** osservazioni, KNOWN, fill, opportunità, coda e markout per fill con IC di A e C per BRL, ETC e SHIB;
  - riproduce anche la ripartizione del tempo dell'audit;
  - il percorso Q0 è verificato con una qualificazione sintetica, `clock02e.py` con un clock finto.
- **Gate 1** (REST pubblico): ENA, BNB e INJ sono tutti `PASS_HISTORY_PROVEN` (candela 1d del 2026-09-11), attivi, simboli API, con `LIMIT_MAKER`.
- **Deviazione dichiarata prima della cattura** (`PROTOCOL_ADDENDUM_1.md`):
  - l'universo esportato non contiene la precisione di prezzo e quantità, quindi il confronto del tick con ER02C non era eseguibile;
  - l'ho sostituito con un controllo sulla cattura (`gridcheck02e.py`), congelato e collaudato;
  - esito per tutti e tre: `GRID_DEMONSTRATED`. Nessun prezzo fuori griglia su 0,8–2,7 M prezzi, l'ultimo decimale è usato e tutte le quantità rispettano il passo.
- **Gate 2, clock:**
  - prima della cattura: 20/20 campioni validi, intervallo di 377 ms;
  - dopo: chiusura `CONSISTENT_OBSERVATION`;
  - 84.495 record verificati, **nessuno** con tempo exchange oltre il limite superiore Q0;
  - l'ampiezza dell'intervallo cresce da 379 a 742 ms per l'ipotesi di drift di 100 ppm.

  **Q0 è VALIDO** ed è il timing primario.
- **Cattura** (una sola, 18:10:43–18:41 UTC):
  - `COMPLETE`, schema 2, finestra di 1.800,0 s;
  - 0 eventi scartati o rifiutati, 0 bloccati, nessun troncamento;
  - stati finali ACTIVE, 0 recovery;
  - 24.854 record di book, 54.362 ticker, 5.279 trade. **Qualificata.**
- **Hash:**
  - `capture.raw.jsonl` `3904b10d…0107`;
  - `capture.summary.json` `108d527a…c5fe`;
  - `clock_pre.ndjson` `4cfaf1d7…b636`;
  - `clock_post.json` `34b3af4d…7758`;
  - output in `analysis/analysis_files.sha256`.

## 2. Microstruttura (regola di continuità, primaria)

| | ENA | BNB | INJ | SHIB (ER02D) |
| --- | --- | --- | --- | --- |
| Tick dichiarato (bps) | ~0,46 | ~0,13 | ~1,3 | ~1,9 |
| Spread mediano in bps (media) | 5,51 (5,14) | 1,07 (1,05) | 10,55 (10,46) | 5,63 |
| Spread in tick p10 / p50 / p90 | 4 / 12 / 16 | 1 / 8 / 14 | 5 / 8 / 11 | mediana 3 |
| Tempo con spread ≥ 3 tick | 94,5 % | 75,7 % | 98,8 % | — |
| Trade / min | **67,2** | **61,4** | **47,1** | 7,6 |
| Quantità al best, p50 (bid / ask, USDT) | 126 / 276 | 151 / 483 | 51 / 216 | — |
| Lato debole entro 25 bps ≥ 150 USDT | 100 % | 100 % | 100 % | — |
| Tempo: ≤ 1 s / statico verificato / ticker ≠ book | 1.223 / 402 / 177 s | 1.748 / 55 / 2 s | 1.504 / 259 / 40 s | 267 / 1.020 / 514 s |

- **Rispetto agli snapshot ER02B:**
  - ENA ha uno spread più largo (mediana 12 tick contro 7);
  - BNB e INJ sono vicini (8 tick contro 10, 8 contro 6).
- **Divergenza fra ticker e book** (il rischio aperto da ER02D): presente ma minore, 9,8 % del tempo per ENA, 0,1 % per BNB, 2,2 % per INJ. Quegli intervalli sono esclusi dalle metriche di tempo.
- **Spostamento del mid dopo un trade** (con il segno dell'aggressore, regola ER02D), media a 1 s:
  - ENA +0,56 bps;
  - BNB +0,01 bps;
  - INJ +0,46 bps.

## 3. Controfattuale PaperExchange (timing Q0, primario)

Griglia di 200 ms, ordini ipotetici da 20 USDT, vita 4,6 s.

- **Politiche:** C = +1 tick dentro lo spread, solo con spread ≥ 3 tick; A appaiata sulle stesse decisioni.
- **Markout:** a 5 s con il mid del book ticker, relativo al prezzo di fill, quindi lo spread catturato è incluso.
- **Unità primaria:** osservazione deduplicata (lato, istante del trade, prezzo).
- **IC:** bootstrap per blocchi di 60 s.

| | KNOWN | Decisioni con fill | Fill / eventi distinti / blocchi | Markout 5 s dedup [IC95] | Per fill | Pesato per nozionale |
| --- | --- | --- | --- | --- | --- | --- |
| **ENA C** | **77,3 %** | 15,3 % | 3.569 / 473 / 29 | **−1,49 [−2,43; −0,52]** | −1,56 | −1,35 |
| ENA A (appaiata) | 28,7 % | 9,8 % | 2.183 / 338 / 29 | −1,69 [−2,94; −0,32] | −1,83 | −1,62 |
| **BNB C** | **97,5 %** | 18,3 % | 4.095 / 536 / 29 | **−0,52 [−0,75; −0,30]** | −0,50 | −0,40 |
| BNB A (appaiata) | 31,4 % | 9,8 % | 2.521 / 386 / 29 | −0,62 [−0,89; −0,35] | −0,79 | −0,70 |
| **INJ C** | **92,1 %** | 15,6 % | 4.210 / 461 / 29 | **−1,71 [−3,84; +0,23]** | −0,88 | −0,63 |
| INJ A (appaiata) | 40,0 % | 9,1 % | 2.409 / 297 / 29 | −1,41 [−3,86; +0,85] | −1,20 | −0,63 |

- **C contro A, sulle stesse decisioni:** C rende la coda quasi sempre nota, porta EMPTY e coda davanti a zero, e aumenta i fill di 1,6–1,9 volte. Il markout migliora di poco su ENA e BNB, ma resta negativo; su INJ la stima dedup di C è peggiore di A.
- **INJ, unità diverse:** l'osservazione deduplicata dà −1,71, il singolo fill −0,88 e il nozionale −0,63. Alcuni eventi molto avversi pesano di più quando ogni evento conta una volta sola. Il segno è negativo in tutte le unità.
- **Altro:**
  - ordini C incrociati all'arrivo: 0,3–0,9 %;
  - opportunità non modellate di C: ≈ 0–1 %;
  - nessun errore di simulazione.

**Programma non sovrapposto** (diagnostica di capitale, un ordine per lato ogni 5 s), C:

- ENA −1,58 [−2,34; −0,83];
- BNB −0,50 [−0,78; −0,23];
- INJ −1,07 [−2,79; +0,54].

Coerente con la griglia completa.

## 4. Robustezza

| Variante | ENA C | BNB C | INJ C |
| --- | --- | --- | --- |
| Primaria (Q0, mid del ticker, dedup) | −1,49 [−2,43; −0,52] | −0,52 [−0,75; −0,30] | −1,71 [−3,84; +0,23] |
| Timing L_p1 (come ER02D) | −1,36 [−2,43; −0,36] | −0,42 [−0,62; −0,21] | −1,25 [−3,31; +0,63] |
| Mid ER02D (record di book ≤ 1 s) | −1,63 [−2,62; −0,57] | −0,52 [−0,75; −0,30] | −1,80 [−4,05; +0,21] |
| C ≥ 2 tick (come ER02D) | −1,60 [−2,54; −0,59] | −0,51 [−0,73; −0,29] | −1,67 [−3,73; +0,21] |

- **Nessuna variante cambia l'esito di un simbolo.**
- **Timing:** L_p1 è più ottimista di Q0 (arrivo stimato prima), ma resta negativo.
- **Markout a 1 s di C (dedup):** ENA −1,74, BNB −0,39 e INJ −1,66, con IC [−3,51; −0,01], quindi significativo anche per INJ.

## 5. Criteri pre-registrati

| Criterio | ENA | BNB | INJ |
| --- | --- | --- | --- |
| Cattura qualificata | ✔ | ✔ | ✔ |
| KNOWN C ≥ 50 % | ✔ 77,3 % | ✔ 97,5 % | ✔ 92,1 % |
| ≥ 10 blocchi con fill C | ✔ 29 | ✔ 29 | ✔ 29 |
| Estremo superiore IC95 markout 5 s > 0 | ✘ −0,52 | ✘ −0,30 | ✔ +0,23 |
| Trade / min ≥ 10 | ✔ 67 | ✔ 61 | ✔ 47 |
| **Esito** | `STOP_FOR_SYMBOL` | `STOP_FOR_SYMBOL` | `CONTINUE_EXPLORATION` |

**Come leggere INJ:**

- l'estremo superiore di +0,23 dice soltanto che un markout ≥ 0 **non è escluso**, mentre la stima puntuale è −1,71 bps;
- a 1 s l'IC è interamente negativo;
- con tre simboli su cui tentare, un passaggio così è compatibile con il caso;
- un'eventuale prosecuzione deve partire dall'ipotesi che INJ sia sfavorevole e cercare di smentirla, non di confermarla.

## 6. Cosa cambia rispetto a ER02D

| Problema in ER02D | Qui |
| --- | --- |
| Pochi trade (BRL 2,6, ETC 1,4, SHIB 7,6 al minuto) | Risolto: 47–67 al minuto |
| Coda ignota (KNOWN A 1,6–10,9 %) | Risolto con C: 77–98 % |
| Fill rari | 15–18 % delle decisioni C |
| Selezione avversa | **Non risolta**: C perde 0,5–1,7 bps a 5 s; BNB è il caso meno sfavorevole ma ha uno spread di ~1 bps |
| Timing approssimato (niente Q0) | Q0 valido, falsificazione superata |

**Conclusione esplorativa.** Nei mercati MEXC spot «più tick, tick piccolo» e liquidi, il limite principale per lo stack attuale non è più osservare la coda né avere abbastanza flusso. Il limite è che gli ordini passivi vengono eseguiti soprattutto quando il prezzo sta per muoversi contro. Il problema riguarda latenza e scelta dei momenti in cui quotare (informazione vecchia di ≥ 250 ms alla decisione, arrivo ~100 ms dopo, vita di 4,6 s), più che le coppie.

Anche con un markout nullo, un'uscita taker costerebbe 5 bps di fee più metà spread.

## 7. Limiti

- **Una sessione di 30 minuti** (20:10–20:41 locali), in un solo regime.
- **Modello:**
  - ordini indipendenti, senza inventario, Risk né OMS;
  - nessun rifiuto `LIMIT_MAKER` sugli incroci (0,3–0,9 % delle decisioni C);
  - eventi derivati da snapshot entro 90 bps, senza ID di trade né L3.
- **Q0** si basa sulle ipotesi del Trial 5 (skew 50 ms, drift 100 ppm). Il limite superiore è prudente, quindi l'arrivo stimato è tardivo, e L_p1 si riporta come controllo.
- **Tick** dimostrato come griglia osservata, non con ordini; **fee** dichiarate (maker 0, taker 0,05 %), non verificate per l'account.
- **Dipendenza:** decisioni sovrapposte; da qui l'unità deduplicata e il bootstrap per blocchi. I blocchi sono solo 29.
- **Nessun P&L certificato.**

## 8. Prossimo passo (da autorizzare, non avviato)

La regola ammette un approfondimento solo su INJ. **Raccomando di non spendere una nuova cattura per confermare INJ** finché la domanda non cambia.

I risultati di ER01, ER02D ed ER02E puntano nella stessa direzione: con le latenze e la politica attuali, i fill passivi sono selezionati avversamente su tutti i mercati provati (ETH, SHIB, ENA, BNB, INJ). Il passo informativo è un'analisi **offline** sui dati già catturati, senza nuove richieste.

- **Domanda:** quanto del markout negativo dipende dal ritardo dell'informazione?
- **Metodo:** variare le latenze nel controfattuale (decisione e arrivo), come test di sensibilità esplicitamente non realizzabile, e confrontare i markout dei fill.
- **Esiti possibili:**
  - se il markout resta negativo anche a latenza quasi nulla, il problema è la politica di quotazione;
  - se diventa non negativo, il problema è la latenza dello stack.

Solo dopo avrebbe senso decidere se raccogliere nuovi dati su INJ.

Artefatti: `stark_evidence/econ_research_02e/` (`PROTOCOL.md`, `PROTOCOL_ADDENDUM_1.md`, `history/`, `capture/`, `analysis/`, `collaudo/`; hash in `pre_capture.sha256`, `capture/capture_files.sha256`, `analysis/analysis_files.sha256`). Nessuna altra cattura avviata.
