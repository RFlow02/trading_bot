# ER05-RCA-01 — Tabelle

Generato da `present.py`. bps sul prezzo dell'ordine; segni come in PROTOCOL.json (deterioramento > 0 = la quota è diventata meno conveniente per Stark). IC 95% da bootstrap a blocchi di 300 s; "n.i." = gruppo non inferenziale; b = blocchi. Una sola acquisizione: descrittivo, retrospettivo, non fuori campione.

## 1. Invarianti

| Run | APR | PAID | SMART | ETH |
|---|---|---|---|---|
| TIMING_FAST | PASS | PASS | PASS | PASS |
| PRIMARY | PASS | PASS | PASS | PASS |
| TIMING_SLOW | PASS | PASS | PASS | PASS |

## 2. Tempi (PRIMARY, ms)

| Mercato | Età informazione locale (mediana / p90) | Età ticker (mediana) | Variazione R−S (p10 / p90) | Età venue all'arrivo (mediana) | Decisione→arrivo | Età in book (mediana) | Ritardo feedback | Feedback→decisione successiva (mediana) |
|---|---|---:|---|---:|---:|---:|---:|---:|
| APR | 71 / 207 | 59 | -55 / 44 | 1250 | [150] | 1050 | 500 | 513 |
| PAID | 56 / 97 | 55 | -48 / 42 | 1233 | [150] | 1050 | 500 | 707 |
| SMART | 57 / 248 | 43 | -48 / 35 | 1242 | [150] | 1050 | 500 | 601 |
| ETH | 52 / 100 | 54 | -54 / 39 | 1256 | [150] | 1050 | 500 | 471 |

Identificato (solo clock locale): età dell'informazione. Variazione R−S: identificata solo come variazione, non separabile in ritardo, offset e deriva. Dipendente dallo scenario: tutto ciò che mescola clock locale e venue.

## 3. Ordini per esito (PRIMARY, medie)

| Mercato | Esito | Ordini | Edge alla decisione | Edge all'arrivo | Deterioramento | |Spostamento| | Variazione competitività | Distanza dal touch alla decisione | Deterioramento in book | Età in book (ms) | Età informazione (ms) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| APR | REJECTED | 5 | 70.16 | -88.60 | 158.759 | 158.759 | 195.132 | -44.59 | n/d | n/d | 47 |
| APR | UNFILLED_CANCELLED | 5576 | 196.54 | 196.71 | -0.177 | 7.149 | -0.438 | -147.43 | -0.033 | 3120 | 99 |
| APR | PARTIAL_CANCELLED | 11 | 139.92 | 95.57 | 44.352 | 44.542 | 53.990 | -84.22 | 37.022 | 1050 | 50 |
| APR | FILLED | 12 | 108.04 | 83.62 | 24.421 | 31.081 | 27.037 | -59.06 | 29.669 | 496 | 61 |
| PAID | REJECTED | 6 | 39.14 | -44.76 | 83.905 | 83.905 | 95.911 | -19.83 | n/d | n/d | 120 |
| PAID | UNFILLED_CANCELLED | 13628 | 135.41 | 135.54 | -0.127 | 6.271 | 0.138 | -100.53 | -0.048 | 1903 | 59 |
| PAID | PARTIAL_CANCELLED | 15 | 56.75 | 54.01 | 2.731 | 5.294 | 5.295 | -31.62 | 10.985 | 6383 | 87 |
| PAID | FILLED | 8 | 131.04 | 130.46 | 0.579 | 2.086 | 0.251 | -92.74 | 5.327 | 2579 | 92 |
| SMART | REJECTED | 222 | 6.16 | -21.22 | 27.380 | 27.380 | 40.131 | -4.57 | n/d | n/d | 97 |
| SMART | UNFILLED_CANCELLED | 11700 | 89.70 | 90.01 | -0.312 | 8.330 | -0.187 | -67.30 | 0.019 | 2096 | 103 |
| SMART | PARTIAL_CANCELLED | 78 | 7.13 | 4.11 | 3.012 | 3.760 | 4.282 | -4.22 | -0.352 | 3255 | 107 |
| SMART | FILLED | 15 | 9.84 | 8.18 | 1.663 | 1.663 | 1.509 | -6.92 | 0.605 | 3169 | 131 |
| ETH | REJECTED | 1140 | 0.18 | -1.07 | 1.250 | 1.250 | 1.304 | -0.14 | n/d | n/d | 54 |
| ETH | UNFILLED_CANCELLED | 5686 | 0.35 | 0.58 | -0.230 | 0.300 | -0.246 | -0.27 | -0.318 | 2834 | 58 |
| ETH | PARTIAL_CANCELLED | 172 | 0.11 | 0.09 | 0.017 | 0.026 | 0.015 | -0.08 | 0.706 | 4783 | 57 |
| ETH | FILLED | 960 | 0.15 | 0.14 | 0.007 | 0.068 | 0.011 | -0.11 | 1.018 | 4127 | 51 |

## 4. Sensibilità allo scenario temporale (sensibilità, non campioni indipendenti)

| Mercato | Scenario | Età venue all'arrivo (mediana ms) | Età informazione locale (mediana ms) | Ordini | Tasso di reject | |Spostamento| medio | Deterioramento medio | Quota buchi ciclo di vita | Quota buchi replace | Fill | B (bps turnover) | P&L |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| APR | T500 | 750 | 68 | 5510 | 0.001 | 5.424 | 0.199 | 0.066 | 0.097 | 71 | -27.60 | -38.38 |
| APR | T1000 | 1250 | 71 | 5604 | 0.001 | 7.409 | 0.105 | 0.058 | 0.175 | 55 | -44.92 | -25.44 |
| APR | T2000 | 2250 | 68 | 5465 | 0.001 | 9.632 | -0.420 | 0.024 | 0.093 | 58 | -44.79 | -65.04 |
| PAID | T500 | 733 | 55 | 13204 | 0.000 | 5.702 | -0.104 | 0.064 | 0.226 | 36 | -51.30 | -13.76 |
| PAID | T1000 | 1233 | 56 | 13657 | 0.000 | 6.301 | -0.087 | 0.056 | 0.213 | 42 | -39.57 | -19.07 |
| PAID | T2000 | 2233 | 57 | 13784 | 0.001 | 7.797 | -0.017 | 0.053 | 0.216 | 28 | -76.04 | -7.24 |
| SMART | T500 | 742 | 58 | 12762 | 0.016 | 8.032 | 0.024 | 0.150 | 0.207 | 207 | -5.95 | -3.63 |
| SMART | T1000 | 1242 | 57 | 12015 | 0.018 | 8.644 | 0.224 | 0.077 | 0.109 | 169 | -3.15 | -3.95 |
| SMART | T2000 | 2242 | 63 | 12197 | 0.022 | 10.378 | 0.311 | 0.156 | 0.183 | 252 | 0.56 | -7.53 |
| ETH | T500 | 756 | 53 | 8500 | 0.090 | 0.266 | 0.002 | 0.254 | 0.076 | 1880 | -1.03 | -17.44 |
| ETH | T1000 | 1256 | 52 | 7958 | 0.143 | 0.402 | 0.016 | 0.313 | 0.069 | 1686 | -1.03 | -16.41 |
| ETH | T2000 | 2256 | 50 | 7724 | 0.207 | 0.626 | -0.033 | 0.371 | 0.056 | 1574 | -1.15 | -12.39 |

## 5. Ipotesi: test per mercato (PRIMARY)

### H1 freschezza — terzile alto meno basso dell'età dell'informazione

| Mercato | Bordi terzili (ms) | Δ tasso di reject | Δ deterioramento (bps) |
|---|---|---|---|
| APR | [44, 100] | -0.0011 [-0.0025; 0.0000] | -0.108 [-1.196; 0.830] |
| PAID | [39, 72] | 0.0011 [0.0004; 0.0019] | -0.060 [-0.351; 0.236] |
| SMART | [34, 89] | 0.0101 [0.0029; 0.0165] | -0.426 [-0.941; 0.170] |
| ETH | [34, 76] | -0.0202 [-0.0741; 0.0284] | -0.087 [-0.174; -0.010] |

### H2 esposizione — fill con informazione fresca (terzile basso)

| Mercato | Fill freschi | Deterioramento in book (= −B per unità) | Markout 5 s | Tutti i fill, deterioramento in book |
|---|---:|---|---|---|
| APR | 11 | 65.31 (n=11, b=2) n.i. | 0.82 (n=11, b=2) n.i. | 42.70 (n=23, b=3) n.i. |
| PAID | 4 | 2.85 (n=4, b=4) n.i. | -26.75 (n=4, b=4) n.i. | 6.39 (n=23, b=12) n.i. |
| SMART | 5 | 16.80 (n=5, b=5) n.i. | 6.92 (n=5, b=5) n.i. | 3.50 (n=93, b=13) [-0.84; 12.87] |
| ETH | 387 | 1.16 (n=387, b=19) [1.01; 1.28] | -1.38 (n=387, b=19) [-1.84; -0.92] | 1.06 (n=1132, b=25) [0.97; 1.17] |

### H3 ciclo di vita

| Mercato | Quota buchi | Buchi − coperti, markout maker 5 s al print | Appaiato lato×blocco (celle) | T500 / T2000 punto | Rifiutati − accettati, deterioramento | Primo-dopo-buco − continui, deterioramento in book dei fill |
|---|---:|---|---|---|---|---|
| APR | 0.058 | 3.41 [-10.28; 5.72] | 1.03 (16) | 13.91 / -60.57 | 158.80 n.i. | n/d |
| PAID | 0.056 | 31.02 [-19.30; 75.88] | -0.02 (19) | 39.03 / 47.74 | 84.03 n.i. | n/d |
| SMART | 0.077 | -15.06 [-32.08; 1.69] | -11.20 (21) | 2.92 / 5.21 | 27.67 [20.62; 33.23] | 0.93 n.i. |
| ETH | 0.313 | 1.25 [-0.02; 2.58] | 0.55 (49) | 0.84 / 0.69 | 1.44 [1.18; 1.76] | 0.02 [-0.16; 0.18] |

### H4 feedback d'inventario (APR, PAID)

| Mercato | Quota D dei termini negativi | Edge BID esposto − piatto (bps, mediane) | Ordini BID esposti / piatti | Quota notional BID "cieca" | Canale |
|---|---:|---:|---|---:|---|
| APR | 0.56 | -24.09 | 551 / 4329 | 0.61 | DELAY |
| PAID | 0.43 | -55.22 | 3686 / 1616 | 0.68 | DELAY |

### H5 regime e H6 condizioni migliori — markout 5 s dei fill

| Mercato | Volatilità LOW | MID | HIGH | ρ deriva–Δ esposizione per blocco | Condizioni migliori (fresco, continuo, vol LOW/MID) |
|---|---|---|---|---|---|
| APR | n/d | 0.18 (n=13, b=3) n.i. | -67.48 (n=10, b=2) n.i. | -0.48 (n=24) | 1.15 (n=9, b=2) n.i. |
| PAID | -14.01 (n=8, b=6) n.i. | 42.45 (n=6, b=4) n.i. | -50.65 (n=9, b=4) n.i. | -0.04 (n=24) | -26.75 (n=4, b=4) n.i. |
| SMART | 5.23 (n=30, b=9) [2.16; 16.19] | -20.49 (n=21, b=9) n.i. | -30.86 (n=42, b=7) [-60.28; 0.74] | 0.10 (n=24) | 7.94 (n=3, b=3) n.i. |
| ETH | -1.31 (n=414, b=19) [-1.67; -1.01] | -1.30 (n=402, b=21) [-1.70; -0.90] | -1.42 (n=256, b=14) [-1.96; -0.73] | -0.22 (n=24) | -1.46 (n=123, b=16) [-1.91; -1.18] |

### H7 componente dominante (EXE-01, PRIMARY)

| Mercato | B | C | D | Dominante |
|---|---:|---:|---:|---|
| APR | -5.45 | -10.73 | -20.85 | D |
| PAID | -3.66 | -13.02 | -12.58 | C |
| SMART | -0.29 | -1.88 | -2.43 | D |
| ETH | -9.37 | -4.48 | -3.83 | B |

## 6. Relazioni tra meccanismi (Stage D, descrittive; ρ di Spearman, blocchi da 300 s salvo indicazione)

| Relazione | APR | PAID | SMART | ETH |
|---|---|---|---|---|
| Età informazione ↔ reject (ordini) | n/d | n/d | n/d | n/d |
| Età informazione ↔ deterioramento (ordini) | -0.01 (n=5604) | -0.01 (n=13657) | -0.03 (n=12015) | -0.01 (n=7958) |
| Variazione realizzata ↔ tasso di reject | 0.48 (n=24) | -0.10 (n=24) | 0.14 (n=24) | 0.80 (n=24) |
| Variazione realizzata ↔ cancellazioni | 0.83 (n=24) | 0.34 (n=24) | 0.60 (n=24) | 0.71 (n=24) |
| Tasso di reject ↔ quota buchi ciclo di vita | 0.26 (n=24) | -0.05 (n=24) | 0.70 (n=24) | 0.81 (n=24) |
| ASK assente per base ↔ Δ esposizione | -1.00 (n=24) | 0.10 (n=24) | 0.12 (n=24) | -0.00 (n=24) |
| Rapporto d'inventario → quota BID dei fill nei 60 s successivi | -0.36 (n=52) | -0.73 (n=90) | -0.15 (n=197) | -0.28 (n=705) |
| Variazione realizzata ↔ B (blocchi con fill) | n/d | 0.51 (n=10) | 0.04 (n=13) | -0.18 (n=24) |
| Deriva ↔ B (blocchi con fill) | n/d | 0.29 (n=10) | -0.24 (n=13) | 0.06 (n=24) |

| Mercato | Terzile di deterioramento all'arrivo | Ordini accettati | Tasso di fill | Quota THROUGH dei fill |
|---|---|---:|---:|---:|
| APR | HIGH | 1868 | 0.0096 | 0.944 |
| APR | LOW | 1588 | 0.0031 | 1.000 |
| APR | MID | 2143 | 0.0000 | n/d |
| PAID | HIGH | 4551 | 0.0020 | 1.000 |
| PAID | LOW | 4550 | 0.0009 | 1.000 |
| PAID | MID | 4550 | 0.0022 | 1.000 |
| SMART | HIGH | 3932 | 0.0076 | 0.800 |
| SMART | LOW | 3931 | 0.0010 | 1.000 |
| SMART | MID | 3930 | 0.0150 | 0.932 |
| ETH | HIGH | 4570 | 0.2287 | 0.967 |
| ETH | LOW | 2248 | 0.0387 | 0.966 |
| ETH | MID | 0 | n/d | n/d |

| Mercato | Età della quota al fill: LOW | MID | HIGH (markout 5 s) |
|---|---|---|---|
| APR | -36.16 (n=7, b=1) n.i. | -6.22 (n=8, b=3) n.i. | -53.73 (n=8, b=2) n.i. |
| PAID | -5.31 (n=7, b=7) n.i. | 48.91 (n=7, b=5) n.i. | -96.76 (n=9, b=5) n.i. |
| SMART | 6.01 (n=31, b=11) [-1.58; 14.69] | -20.46 (n=31, b=8) [-68.84; 2.01] | -18.48 (n=31, b=10) [-29.81; 6.69] |
| ETH | -1.22 (n=363, b=25) [-1.59; -0.82] | -1.28 (n=385, b=25) [-1.58; -0.98] | -1.42 (n=384, b=25) [-1.82; -1.12] |

## 7. Verdetti, classificazione e prossimo esperimento

| Ipotesi | Verdetto |
|---|---|
| H1 | **NOT_EVALUABLE** |
| H2 | **SUPPORTED** |
| H3 | **NOT_SUPPORTED** |
| H4 | **NOT_SUPPORTED** |
| H5 | **NOT_SUPPORTED** |
| H6 | **SUPPORTED** |
| H7 | **SUPPORTED** |

Classificazione: **`INDEPENDENT_CAUSES_SUPPORTED`** (row 4: H7 SUPPORTED; H3 NOT_SUPPORTED, H4 NOT_SUPPORTED: no temporally ordered link between mechanisms supported).
Prossimo esperimento: **`NEW-INDEPENDENT-CAPTURE`** (row 5: H5 NOT_SUPPORTED, H6 SUPPORTED).

## 8. Mappa dei meccanismi

| Collegamento | Etichette | Evidenza |
|---|---|---|
| declared anchor offset -> decision-to-arrival displacement | SOFTWARE_CAUSAL_MECHANISM, SCENARIO_DEPENDENT | ETH mean |displacement| 0.266 / 0.402 / 0.626 bps at T500/T1000/T2000; monotone=True |
| displacement toward the quote -> maker reject | TEMPORALLY_ORDERED_ASSOCIATION, SOFTWARE_CAUSAL_MECHANISM, SCENARIO_DEPENDENT | reject rate ETH 0.090 / 0.143 / 0.207; rejected orders deteriorated more than accepted (H3 ii) |
| maker reject -> cooldown -> lifecycle gap | SOFTWARE_CAUSAL_MECHANISM, SCENARIO_DEPENDENT | ETH lifecycle share 0.254 / 0.313 / 0.371 |
| lifecycle gap -> loss of favourable flow (amplification) | CONTRADICTED | gap trades vs matched covered trades: no CI above zero in any market; fills placed first after a gap are not worse than continuous ones |
| local information age -> deterioration / reject | NOT_EVALUABLE | within-run terciles: differences small and of mixed sign (one market higher reject rate, ETH lower deterioration) |
| resting exposure -> adverse selection before fill (B) -> post-fill markout | TEMPORALLY_ORDERED_ASSOCIATION, REAL_WORLD_EVIDENCE_REQUIRED | ETH B per turnover -1.03 / -1.03 / -1.15 bps: not scenario-driven; persists with fresh information, continuous quoting and low volatility (H2, H5, H6) |
| zero initial base + minimum notional -> ASK unavailable -> no recycling | SOFTWARE_CAUSAL_MECHANISM | EXE-01 gap causes NO_DESIRED:NO_BASE_INVENTORY / BASE_BELOW_* (APR 47%, PAID 26%, SMART 61% of ASK-side trades) |
| BID fills in declining markets -> persistent exposure -> D losses (APR, PAID) | TEMPORALLY_ORDERED_ASSOCIATION, COUNTERFACTUAL_REPLAY_REQUIRED | D share of negative terms APR 0.56, PAID 0.43; inventory ratio precedes a lower BID share of later fills (capital limits act); H4 NOT_SUPPORTED |
| market regime -> all of the above | CONTRADICTED | ETH adverse selection persists in the LOW volatility tercile; block drift vs exposure change rho APR -0.48 (n=24 blocks), PAID -0.04 (n=24 blocks) |
