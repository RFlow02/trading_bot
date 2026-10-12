# STARK — Economic Research 02D: confronto della microstruttura di tre coppie

**Esiti (regole congelate nel protocollo prima della cattura):**

| Simbolo | Esito | Motivo determinante |
| --- | --- | --- |
| BRL/USDT | **UNFAVORABLE** | 2,6 trade/min (< 3); coda al touch ~0,9 M USDT; 0 fill nel controfattuale |
| ETC/USDT | **UNFAVORABLE** | 1,4 trade/min (< 3); coda nota solo nell'8,7 % dei casi; fill rarissimi |
| SHIB/USDT | **UNFAVORABLE** (politica A); politica C INCONCLUSIVE | Markout medio a 5 s dei fill, politica A: −1,97 bps, IC95 [−3,67; −0,18]; con +1 tick (C) −1,00 [−2,57; +0,26] ma coda nota solo nel 37 % dei casi |

**Migliore ipotesi ancora falsificabile.** Nei mercati **a più tick con tick relativo piccolo** (tipo SHIB), migliorare il prezzo di un tick produce fill a coda nota-vuota con markout **non distinguibile da zero**. Questa sessione non la dimostra e non la smentisce.

I mercati **a un tick con tick grande** (BRL, ETC) offrono spread nominali alti (5–12 bps). Hanno però code enormi o statiche e troppo pochi scambi perché un market maker da 20 USDT venga eseguito: lì lo spread è visibile ma, in pratica, non catturabile.

Nessuna classificazione modifica il Discovery Manager. Nessuna redditività dichiarata.

## 1. Preflight e storico verificato

- **Repository:** HEAD = master = origin/master = GitHub `e3ffd84b…`. Modifiche locali, hook ed evidenze preservati; ER02B ed ER02C integri (hash).
- **Runtime:** CPython 3.14 con ccxt 4.5.78, uguale al pin; 3 source pin; `ValidatedMexc` senza credenziali. 34 moduli del runner di cattura e dell'exporter, nessun percorso privato. Nessun processo Python attivo; 362 GB liberi.
- **Test mirati:** 86 verdi (recorder schema-2, cattura validata, export dei discovery input, storico).
- **Storico ≥ 30 giorni** (`research.export_discovery_inputs universe/history` e poi `evaluate_market_history`): **BRL, ETC e SHIB `PASS_HISTORY_PROVEN`**. Prova: candela 1d del 2026-09-11 prima del cutoff del 2026-09-12.
  - Per ETC la prova sulle candele sostituisce il `firstOpenTime` mancante, non l'età dichiarata.
  - Hash: `history.json` `23c4f378…`, `universe.json` `6fd54a46…`, `history_evaluation.json` `8bb4333d…`.

## 2. Protocollo preregistrato

`stark_evidence/econ_research_02d/PROTOCOL.md` (sha in `protocol.sha256`), salvato alle 19:08, prima della cattura. Gli script di analisi `micro02d.py` e `r2_reference.py` sono stati congelati con hash prima di vedere i dati e collaudati su una cattura storica (MBG/SAND/USELESS).

**Correzione dopo l'esecuzione, documentata.** In `micro02d.py` la quantità dell'ordine ipotetico era arrotondata con `quantize(step)`, che per SHIB (step 1,0) lasciava un decimale. Il PaperExchange l'ha rifiutata in 30.840 simulazioni.

- **Fix:** arrotondamento per difetto a un multiplo intero dello step. Diff di una riga, hash in `analysis_script_fix.sha256`; script originale conservato come `micro02d_v1_pre_fix.py`, primi output in `analysis/`.
- **Risultati corretti:** in `analysis_v2/`; le osservazioni sono identiche bit per bit.
- **Impatto:** il fix cambia solo la fattibilità numerica dell'ordine, non ipotesi, soglie o regole.

## 3. Identità e integrità della cattura

| Voce | Valore |
| --- | --- |
| Comando | `research.run_mexc_validated_capture --symbols BRL/USDT ETC/USDT SHIB/USDT --duration-seconds 1800 --recovery-policy FAIL_STOP --transport-recovery-policy FAIL_STOP --record-band-bps 100 --record-max-levels-per-side 5000` |
| Session | `8dbd8ffce7d54b6f9fc0e1554b74fcdc`, schema 2, `MEXC_VALIDATED_CAPTURE_V1` |
| Esito | **COMPLETE**, `DURATION_REACHED`; finestra ACTIVE 1.800,007 s (processo 1.838,5 s) |
| Integrità | 0 eventi scartati o rifiutati, recorder sano, nessun `record_truncated`, 0 record bloccati, backlog massimo 8, nessuna recovery né breaker; stati finali ACTIVE (lineage 1, generation 1) |
| Record | 4.062 book, 347 trade, 55.055 ticker, 12 stream event, **0 clock sample** |
| Provenienza | ccxt 4.5.78, source pin `mexc f49a33f4…`, `exchange a65c5c2f…`, `client 338bba38…` |
| SHA-256 | raw `8cb2ffc0…e1f9`, summary `2bedf9d3…57e1` |

**Cattura qualificata.** Il keep-awake del PC è stato richiesto per tutta la durata.

## 4. Metriche di microstruttura

Tempo exchange. Le medie time-weighted escludono gli intervalli > 1 s tra record di book, per definizione del protocollo. Su questi book molto statici il peso copre solo **375 s (BRL), 305 s (ETC) e 267 s (SHIB)** su 1.800: limite da tenere presente (§10).

**Spread**

| | BRL | ETC | SHIB |
| --- | --- | --- | --- |
| Mediana / media (bps) | 5,02 / 5,02 | 12,10 / 12,12 | 5,63 / 5,67 |
| p10–p90 (bps) | 5,02–5,02 | 12,09–12,13 | 1,88–9,39 |
| Tick dichiarato (ER02C, non autorevole) | 0,0001 | 0,01 | 1e-9 |
| Tempo a 1 tick / a più tick | 100 % / 0 % | 99,9 % / 0,1 % | 12 % / 88 % (mediana 3 tick) |
| Tempo con spread ≥ 6 bps | 0 % | 100 % | 29 % |
| Durata del top invariato p50 / p90 | **18,3 s / 82,7 s** | 2,1 s / 14,6 s | 1,0 s / 9,2 s |
| Record di book al minuto | 46,7 | 46,2 | 42,5 |

**Liquidità** (USDT, mediane time-weighted)

| | BRL | ETC | SHIB |
| --- | --- | --- | --- |
| Quantità al best bid / best ask | **922 k / 287 k** | 9,5 k / 11,4 k (p10: 2,5 USDT) | 50 / 1.000 |
| Profondità a 10 bps, bid / ask | 936 k / 303 k | 9,5 k / 11,4 k | 17,0 k / 2,1 k |
| Profondità a 25 bps, bid / ask | 944 k / 592 k | 32,6 k / 39,2 k | 50,0 k / 45,0 k |
| Profondità a 50 bps, bid / ask | 1,06 M / 0,84 M | 96,7 k / 87,4 k | 147,5 k / 118,4 k |
| Lato debole a 25 bps (p10) | 322 k | 8,3 k | 18,4 k |
| Tempo con lato debole ≥ 150 USDT | 100 % | 100 % | 100 % |
| Imbalance al top / a 25 bps | +0,53 / +0,04 | −0,03 / −0,06 | −0,79 / +0,09 |

**Flusso** (30 minuti)

| | BRL | ETC | SHIB |
| --- | --- | --- | --- |
| Trade / min | **2,6** | **1,4** | **7,6** |
| Volume aggressivo BUY / SELL (USDT) | 1.474 / 4.370 | 414 / 2.716 | 18.231 / 13.496 |
| Dimensione dei trade p50 / p90 / max | 20 / 173 / 796 | 17 / 36 / 2.413 | 25 / 387 / 3.741 |
| Trade oltre il best / best cambiato dopo un trade | 0 / 0 | 0 / 2 | 7 / 24 |
| Attività (volume catturato × 48) / volume 24 h di ER02C (orari diversi) | ~0,37 | ~1,06 | ~1,49 |

## 5. Coda e tempi (ipotesi ER01, approssimate)

- **Decisioni:** griglia di 200 ms in ricezione locale; ordine ipotetico da 20 USDT, BID e ASK.
- **Arrivo:** tempo exchange di D + 105 ms, dove il tempo di D è `wall − L_p1` (233–243 ms). È una stima per eccesso, **senza Q0**: la cattura non ha campioni di clock.
- **Durata:** 4,6 s più il cancel, come ER01.
- **Motore:** PaperExchange nativo congelato, con eventi derivati dalle differenze tra snapshot entro 90 bps dal touch. Zero errori dopo il fix.

| Politica | Decisioni | Livello fresco (previsto a D / esito) | FIFO KNOWN | Coda davanti se nota (mediana) | Decisioni con fill | Con opportunità non modellate |
| --- | --- | --- | --- | --- | --- | --- |
| BRL A | 17.894 | 1,3 % / 1,6 % | **1,6 %** | 4,63 M BRL (~0,92 M USDT) | **0 %** | 9,5 % |
| ETC A | 17.856 | 7,2 % / 8,7 % | **8,7 %** | 570 ETC (~4,7 k USDT) | 0,15 % | 4,0 % |
| ETC C (+1 tick) | 6 | — | 50 % | — | 0 % | 0 % |
| SHIB A | 17.870 | 9,0 % / 10,9 % | **10,9 %** | 15,6 M SHIB (~83 USDT) | 2,0 % | 3,0 % |
| SHIB C (+1 tick) | 16.036 | 2,9 % / 3,5 % | **37,1 %** (EMPTY) | 0 | 6,5 % | 1,7 % |

- **Coda EMPTY:** dimostrabile solo dove esiste un prezzo dentro lo spread, cioè SHIB C. Per BRL ed ETC lo spread è un tick: C è quasi mai applicabile (6 decisioni per ETC, 0 per BRL).
- **Livello fresco:** la previsione causale a D è sempre un po' più bassa dell'esito, perché aggiornamenti successivi a D possono rinfrescare il livello. Si conferma lo schema di ER01.
- **Posizione reale degli ordini:** non viene ricostruita dal book L2 aggregato.

## 6. Proxy R2 (queue-free, latenza d'esecuzione zero)

Analizzatore esistente, offline, capitale 30 USDT per simbolo e scenario, journal limitato ai fill, griglia congelata, **senza** tick passati (modalità CONTINUOUS). Cella di riferimento (3 bps, rearm 500 ms, requote 250 ms):

| | Fill | Quota al touch | Entry edge | Markout lordo a 1 s [IC95] | Markout a 5 s [IC95] | Post-fill a 1 s | Inventario massimo / rilascio |
| --- | --- | --- | --- | --- | --- | --- | --- |
| BRL | **0** | — | — | — | — | — | 0 / — |
| ETC | 33 (22 ordini) | 0,93 | 2,86 | +2,54 [+1,19; +3,00] | +2,19 [−1,02; +3,00] | −0,23 | 20 / 0,95 |
| SHIB | 2 | 0,50 | −0,28 | non valutabile | — | — | 20 / 0 |

**Il proxy R2 non è realistico per i mercati a un tick.** In modalità CONTINUOUS quota a ±3 bps dal mid:

- per ETC lo spread è un tick da 12 bps, quindi un prezzo a 3 bps dal mid **non esiste sulla griglia**. Il +2,54 bps premia un prezzo impossibile ed è un artefatto del proxy, non un margine;
- per BRL il semispread è 2,5 bps, quindi la quota a 3 bps sta dietro il best e non viene mai eseguita.

Passare i tick come `--tick-size` avrebbe richiesto di trattare come autorevoli i tick solo dichiarati in ER02C, cosa vietata. Le altre celle della griglia sono in `r2_reference.json` (`other_cells`) e non sono usate per conclusioni.

## 7. Markout e selezione avversa

**Osservazioni**, spostamento del mid dopo ogni trade con il segno dell'aggressore (positivo = continua nella sua direzione, cioè sfavorevole al maker):

| | 1 s: media / quota zero / n | 5 s: media / quota zero / n |
| --- | --- | --- |
| BRL | 0,00 / 100 % / 22 | 0,00 / 100 % / 15 |
| ETC | +1,73 / 86 % / 14 | 0,00 / 100 % / 7 |
| SHIB | +0,80 / 57 % / 89 | +0,55 / 28 % / 43 |

Il campione è ridotto perché il protocollo esclude i trade senza un record di book nel secondo precedente: 52 su 79, 24 su 41 e 113 su 227.

**Controfattuale PaperExchange**: markout dei fill del modello rispetto al prezzo di fill. Include lo spread catturato; IC95 bootstrap per blocchi di 60 s.

| | Fill (blocchi) | 1 s | 5 s |
| --- | --- | --- | --- |
| ETC A | 47 (2) / 7 (1) | −4,24 [−6,05; +6,07] | +6,07 (1 blocco) |
| SHIB A | 308 (15) / 154 (10) | **−1,08 [−1,76; −0,26]** | **−1,97 [−3,67; −0,18]** |
| SHIB C | 745 (20) / 402 (15) | −0,79 [−1,71; +0,15] | −1,00 [−2,57; +0,26] |
| BRL | nessun fill | — | — |

- **SHIB A:** i fill al touch sono selezionati avversamente in modo significativo. Il markout include già lo spread catturato, quindi la media negativa è una perdita netta per fill nel modello.
- **SHIB C:** il miglioramento di un tick produce più fill a coda nota e un markout non significativamente diverso da zero, ma con media negativa.
- **ETC:** il campione di fill è troppo piccolo e concentrato (2 blocchi) per qualsiasi conclusione.

**Costi** (fee dichiarate, non verificate per account):

| | Maker | Uscita taker | Costo d'uscita taker indicativo (fee + semispread) |
| --- | --- | --- | --- |
| BRL | 0 | 0,08 % | ~10,5 bps |
| ETC | 0 | 0,05 % | ~11 bps |
| SHIB | 0 | 0,05 % | ~7,8 bps |

Un'uscita taker cancella da sola qualsiasi margine osservato.

## 8. Inventario e costi

- **BRL:** profondità enorme e lato debole sempre ampio, quindi l'inventario sarebbe smaltibile. Ma un maker non viene eseguito: zero fill nel controfattuale, zero nel proxy.
- **ETC:**
  - il lato debole a 25 bps (p50 21,5 k USDT) è adeguato a 20 USDT;
  - ma la quantità al best scende a 2,5 USDT (p10) e i trade sono 1,4 al minuto;
  - nel proxy R2 il rilascio è 0,95, ma su un prezzo irrealizzabile.
- **SHIB:**
  - profondità adeguata;
  - nel proxy l'inventario resta acquistato (rilascio 0): 2 fill BID e nessun ASK;
  - nel controfattuale BID e ASK sono eseguiti in modo simile, ma come ordini indipendenti, non come strategia con inventario.

## 9. Confronto con ETH/USDT (ER01), con modelli distinti

| | ETH/USDT (ER01) | BRL | ETC | SHIB |
| --- | --- | --- | --- | --- |
| Modello del controfattuale | PaperExchange nativo, Q0, frame del trial | PaperExchange nativo, latenza **approssimata** (L_p1, niente Q0), eventi da snapshot | idem | idem |
| Spread | 1 tick = 0,04 bps | 1 tick = 5,02 bps | 1 tick = 12,1 bps | 3 tick ≈ 5,6 bps |
| Trade / min | ~167 | 2,6 | 1,4 | 7,6 |
| FIFO KNOWN (politica A) | 39,5 % | 1,6 % | 8,7 % | 10,9 % |
| Decisioni con fill (A) | 28,9 % | 0 % | 0,15 % | 2,0 % |
| Markout medio dei fill a 1 s (A) | −0,73 [−0,93; −0,58] | — | −4,24 (n. s.) | −1,08 [−1,76; −0,26] |

Su ETH lo spread era 20–45 volte troppo piccolo rispetto alla selezione avversa. Su BRL ed ETC lo spread è grande ma l'esecuzione quasi assente; su SHIB il quadro è intermedio e resta negativo nella politica attuale.

**I due controfattuali non sono equivalenti**, per tempi (Q0 contro L_p1) e fonte degli eventi (frame del trial contro differenze tra snapshot). Il confronto vale come ordine di grandezza. Nessuno dei due è una Paper V2.

## 10. Limiti statistici e dati mancanti

- **Una sola sessione** di 30 minuti (19:08–19:39 locali): dipendenza dal regime e dall'orario. Attività di BRL ~0,4 volte la media giornaliera, di SHIB ~1,5 volte.
- **Time-weighting:** le regole congelate (intervalli > 1 s non pesati; trade senza book nel secondo precedente esclusi) **sottopesano i periodi statici**, che sono la maggioranza in BRL ed ETC. Lo spread a un tick è però confermato dalla distribuzione in tick.
- **Nessun campione di clock:** la latenza è approssimata, non qualificata come in ER01.
- **Eventi derivati da snapshot** limitati alla banda di 100 bps: niente ID di trade, niente L3.
- **Dipendenza:** fill e decisioni sovrapposti; IC per blocchi di 60 s, con pochi blocchi (ETC 2).
- **Tick:** solo dichiarati (ER02C). **Fee:** dichiarate, non effettive.
- **P&L certificato:** non disponibile; nessuna strategia integrata con inventario.

## 11. Prossimo esperimento raccomandato

Un solo esperimento, da autorizzare: **mettere alla prova l'ipotesi della struttura «più tick, tick piccolo», non SHIB in sé.**

1. Scegliere con regola congelata, dai dati già acquisiti (ER02B/ER02C, senza nuove scansioni), **3 mercati** con:
   - spread mediano ≥ 3 tick;
   - tick ≤ 2 bps;
   - storico provato ≥ 30 giorni;
   - volume 24 h ≥ 1 M.

   Preferire chi ha più trade, misurati solo se già disponibili; altrimenti il volume.
2. Una cattura pubblica validata di 30 minuti con lo stesso protocollo, correggendo prima del lancio solo i limiti noti:
   - pesare il tempo statico del book in un'analisi aggiuntiva dichiarata;
   - registrare campioni di clock se il recorder lo permette, senza modificarlo.
3. **Criterio pre-registrato per la politica C:** quota KNOWN ≥ 50 %, ≥ 10 blocchi con fill, estremo superiore dell'IC95 del markout a 5 s > 0, ≥ 10 trade/min.

Se fallisce, la struttura «più tick» va scartata per lo stack attuale. A quel punto la conclusione sarebbe che STARK, con informazione vecchia di almeno ~250 ms alla decisione, arrivo ~100 ms dopo e ordini da 20 USDT, non trova uno spread catturabile su MEXC spot in queste condizioni. La ricerca dovrebbe allora riguardare latenza e modello di quotazione, non le coppie.

Non è stato avviato nessun altro batch. Nessuna Paper, nessun ordine, nessuna credenziale, nessuna modifica a Pair Selector, QuoteEngine, Risk, OMS, PaperExchange, Accounting, Recovery o Discovery Gate. Nessun commit né push.

Artefatti: `C:/Users/flavi/Documents/Python/Progetti/stark_evidence/econ_research_02d/` (`capture/`, `history/`, `analysis/`, `analysis_v2/`, `r2/`; hash in `capture/capture_files.sha256` e `outputs.sha256`).
