# ER05-EXE-01 — Tabelle

Generato da `present.py` da `DIAGNOSIS.json` ed `EVALUATION.json`. PRIMARY = T1000, fee maker 0. bps = punti base del notional dei fill salvo indicazione. Tutto è condizionale al modello di matching e di timing dichiarato; un mercato, una sessione di due ore.

## 1. Invarianti e strumento open-loop

| Run | APR | PAID | SMART | ETH |
|---|---|---|---|---|
| PRIMARY | PASS | PASS | PASS | PASS |
| TIMING_FAST | PASS | PASS | PASS | PASS |
| TIMING_SLOW | PASS | PASS | PASS | PASS |
| FEE_STRESS | PASS | PASS | PASS | PASS |

| Mercato | Strumento | Ordini con coda nota / sconosciuta all'arrivo | di cui coda nota vuota | Print al nostro prezzo: fill / coda davanti / coda sconosciuta | Coda davanti ÷ print (mediana) |
|---|---|---|---:|---|---:|
| APR | PASS | 515 / 5084 | 294 | 1 / 1 / 2 | 1.00 |
| PAID | PASS | 1993 / 11658 | 1170 | 0 / 0 / 2 | n/d |
| SMART | PASS | 1165 / 10628 | 865 | 11 / 45 / 81 | 1.00 |
| ETH | PASS | 2411 / 4407 | 1124 | 52 / 48 / 124 | 38.84 |

## 2. Fill per meccanismo e decomposizione esatta (PRIMARY)

A = vantaggio della quota all'arrivo; B = movimento arrivo→fill (selezione); C = movimento 5 s dopo il fill; D = rivalutazione successiva fino al mark finale. A+B+C+D−fee = P&L (identità esatta).

| Mercato | Classe | Fill | Notional | A | B | C | D | Totale (USDT) | Totale bps | Markout 5 s al nostro prezzo (bps) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| APR | tutti | 55 | 1213.18 | 11.60 | -5.45 | -10.73 | -20.85 | -25.44 | -209.69 | -37.83 (n=55, blocchi=3) [-49.42; -16.00] |
| APR | AT_PRICE | 1 | 22.35 | 0.58 | -0.21 | -0.18 | 0.30 | 0.49 | 219.87 | 84.82 (n=1, blocchi=1) non inferenziale |
| APR | THROUGH | 54 | 1190.83 | 11.01 | -5.24 | -10.56 | -21.15 | -25.93 | -217.75 | -40.13 (n=54, blocchi=3) [-49.42; -16.00] |
| PAID | tutti | 42 | 923.94 | 10.18 | -3.66 | -13.02 | -12.58 | -19.07 | -206.37 | -70.21 (n=42, blocchi=12) [-169.90; 25.58] |
| PAID | THROUGH | 42 | 923.94 | 10.18 | -3.66 | -13.02 | -12.58 | -19.07 | -206.37 | -70.21 (n=42, blocchi=12) [-169.90; 25.58] |
| SMART | tutti | 169 | 933.77 | 0.65 | -0.29 | -1.88 | -2.43 | -3.95 | -42.32 | -16.30 (n=169, blocchi=13) [-34.33; 4.04] |
| SMART | AT_PRICE | 11 | 28.06 | 0.03 | 0.03 | -0.02 | 0.05 | 0.09 | 33.16 | 15.63 (n=11, blocchi=6) non inferenziale |
| SMART | THROUGH | 158 | 905.71 | 0.62 | -0.32 | -1.86 | -2.48 | -4.04 | -44.66 | -17.29 (n=158, blocchi=12) [-35.97; 2.14] |
| ETH | tutti | 1686 | 90979.02 | 1.28 | -9.37 | -4.48 | -3.83 | -16.41 | -1.80 | -1.38 (n=1686, blocchi=25) [-1.67; -1.14] |
| ETH | AT_PRICE | 52 | 3307.94 | 0.03 | -0.03 | -0.08 | -3.29 | -3.37 | -10.19 | -0.24 (n=52, blocchi=18) [-0.73; 0.20] |
| ETH | THROUGH | 1634 | 87671.08 | 1.25 | -9.35 | -4.40 | -0.54 | -13.04 | -1.49 | -1.43 (n=1634, blocchi=25) [-1.71; -1.19] |

## 3. Sensibilità descrittive dei fill (PRIMARY, bps del notional del gruppo)

### Lato

| Mercato | Gruppo | Fill | Notional | Totale | A | B | C | D |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| APR | ASK | 9 | 205.33 | 184.79 | 69.78 | -18.05 | -86.48 | 219.55 |
| APR | BID | 46 | 1007.85 | -290.05 | 100.83 | -50.40 | -88.89 | -251.59 |
| PAID | ASK | 17 | 320.79 | 270.84 | 73.36 | -11.87 | -48.87 | 258.23 |
| PAID | BID | 25 | 603.15 | -460.17 | 129.83 | -54.29 | -189.80 | -345.91 |
| SMART | ASK | 67 | 288.77 | -7.14 | 7.73 | -2.93 | -1.09 | -10.85 |
| SMART | BID | 102 | 645.00 | -58.06 | 6.65 | -3.25 | -28.66 | -32.81 |
| ETH | ASK | 881 | 45038.70 | 6.83 | 0.14 | -0.98 | -0.42 | 8.10 |
| ETH | BID | 805 | 45940.32 | -10.27 | 0.15 | -1.08 | -0.56 | -8.77 |

### Livello della scala

| Mercato | Gruppo | Fill | Notional | Totale | A | B | C | D |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| APR | 1 | 50 | 1001.74 | -178.09 | 70.49 | -35.57 | -88.56 | -124.45 |
| APR | 2 | 3 | 128.86 | -318.27 | 182.32 | -87.44 | -90.36 | -322.79 |
| APR | 3 | 2 | 82.57 | -423.55 | 264.59 | -92.03 | -84.71 | -511.40 |
| PAID | 1 | 33 | 607.88 | -331.59 | 56.60 | -4.57 | -108.02 | -275.60 |
| PAID | 2 | 5 | 194.28 | 52.22 | 164.61 | -7.42 | -263.21 | 158.25 |
| PAID | 3 | 4 | 121.78 | 6.15 | 291.15 | -265.51 | -109.68 | 90.19 |
| SMART | 1 | 149 | 626.88 | -46.94 | 7.86 | -0.67 | -19.68 | -34.45 |
| SMART | 2 | 18 | 301.11 | -31.88 | 5.09 | -8.39 | -21.41 | -7.18 |
| SMART | 3 | 2 | 5.78 | -84.35 | 10.55 | 0.00 | -2.67 | -92.23 |
| ETH | 1 | 928 | 43535.05 | -0.90 | 0.11 | -0.97 | -0.45 | 0.41 |
| ETH | 2 | 464 | 28334.62 | -2.34 | 0.15 | -1.07 | -0.54 | -0.88 |
| ETH | 3 | 294 | 19109.36 | -3.07 | 0.20 | -1.11 | -0.53 | -1.64 |

### Età all'esecuzione (ms)

| Mercato | Gruppo | Fill | Notional | Totale | A | B | C | D |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| APR | 0-500 | 25 | 513.75 | -367.62 | 91.92 | -52.54 | -83.56 | -323.45 |
| APR | 500-2000 | 30 | 699.43 | -93.68 | 98.26 | -39.33 | -92.10 | -60.51 |
| PAID | 0-500 | 8 | 243.46 | -461.58 | 25.39 | -0.16 | -47.34 | -439.47 |
| PAID | 2000+ | 14 | 324.44 | -197.28 | 202.19 | -100.52 | -311.89 | 12.93 |
| PAID | 500-2000 | 20 | 356.04 | -40.13 | 84.43 | -10.97 | -48.97 | -64.62 |
| SMART | 0-500 | 24 | 85.87 | 6.20 | 5.79 | 5.56 | 0.22 | -5.37 |
| SMART | 2000+ | 71 | 506.72 | -63.27 | 10.44 | -3.54 | -31.00 | -39.17 |
| SMART | 500-2000 | 74 | 341.18 | -23.41 | 2.15 | -4.77 | -9.12 | -11.67 |
| ETH | 0-500 | 177 | 9158.13 | -3.05 | 0.14 | -0.49 | -0.81 | -1.88 |
| ETH | 2000+ | 862 | 47434.67 | -0.10 | 0.10 | -1.12 | -0.52 | 1.45 |
| ETH | 500-2000 | 647 | 34386.22 | -3.83 | 0.20 | -1.06 | -0.37 | -2.61 |

### Distanza dal touch all'arrivo

| Mercato | Gruppo | Fill | Notional | Totale | A | B | C | D |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| APR | AT_TOUCH | 1 | 6.52 | 731.78 | 21.26 | 0.00 | -222.67 | 933.20 |
| APR | DEEP | 30 | 692.03 | -193.39 | 129.31 | -48.78 | -88.26 | -185.67 |
| APR | INSIDE | 24 | 514.64 | -243.51 | 51.16 | -40.31 | -87.10 | -167.27 |
| PAID | DEEP | 36 | 806.18 | -192.41 | 126.99 | -45.51 | -156.34 | -117.54 |
| PAID | INSIDE | 5 | 114.18 | -293.13 | -4.92 | 1.15 | -36.17 | -253.19 |
| PAID | NEAR | 1 | 3.58 | -583.02 | 8.24 | 0.00 | 5.15 | -596.42 |
| SMART | AT_TOUCH | 19 | 38.63 | -55.55 | 2.86 | 7.28 | -10.35 | -55.33 |
| SMART | DEEP | 9 | 231.76 | -97.25 | 20.12 | -3.10 | -47.61 | -66.66 |
| SMART | INSIDE | 24 | 125.42 | -6.90 | -9.27 | -3.08 | -18.97 | 24.42 |
| SMART | NEAR | 117 | 537.96 | -25.96 | 5.41 | -3.94 | -9.27 | -18.16 |
| ETH | AT_TOUCH | 34 | 1902.81 | -12.25 | 0.02 | -0.60 | -0.50 | -11.17 |
| ETH | INSIDE | 89 | 5288.97 | -9.30 | -0.03 | -0.29 | -0.67 | -8.31 |
| ETH | NEAR | 1563 | 83787.24 | -1.09 | 0.15 | -1.09 | -0.48 | 0.32 |

### Trend 300 s rispetto al lato

| Mercato | Gruppo | Fill | Notional | Totale | A | B | C | D |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| APR | ADVERSE | 46 | 1007.85 | -290.05 | 100.83 | -50.40 | -88.89 | -251.59 |
| APR | FAVOURABLE | 9 | 205.33 | 184.79 | 69.78 | -18.05 | -86.48 | 219.55 |
| PAID | ADVERSE | 20 | 477.78 | -40.16 | 123.39 | -76.06 | -55.79 | -31.70 |
| PAID | FAVOURABLE | 22 | 446.16 | -384.36 | 96.13 | -0.49 | -231.98 | -248.02 |
| SMART | ADVERSE | 69 | 334.44 | 35.01 | 7.05 | -6.05 | 0.21 | 33.80 |
| SMART | FAVOURABLE | 99 | 597.96 | -85.77 | 6.86 | -1.53 | -31.56 | -59.55 |
| SMART | NEUTRAL | 1 | 1.38 | 47.65 | 44.25 | -3.40 | 0.00 | 6.81 |
| ETH | ADVERSE | 748 | 39064.02 | -1.75 | 0.15 | -1.08 | -0.58 | -0.24 |
| ETH | FAVOURABLE | 857 | 46390.77 | -1.71 | 0.13 | -0.97 | -0.47 | -0.40 |
| ETH | None | 81 | 5524.23 | -2.96 | 0.13 | -1.13 | -0.08 | -1.88 |

### Terzile di volatilità 300 s

| Mercato | Gruppo | Fill | Notional | Totale | A | B | C | D |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| APR | HIGH | 32 | 633.70 | -151.84 | 79.90 | -33.31 | -121.35 | -77.07 |
| APR | MID | 23 | 579.48 | -272.95 | 112.72 | -57.62 | -52.54 | -275.50 |
| PAID | HIGH | 17 | 407.67 | -76.90 | 180.00 | -79.37 | -254.13 | 76.59 |
| PAID | LOW | 14 | 414.75 | -287.40 | 66.52 | -7.41 | -59.13 | -287.38 |
| PAID | MID | 11 | 101.51 | -395.21 | 8.55 | -11.10 | -19.93 | -372.72 |
| SMART | HIGH | 76 | 294.51 | 1.30 | -0.76 | -8.84 | -7.55 | 18.45 |
| SMART | LOW | 40 | 233.52 | -22.45 | 5.63 | -1.62 | 2.20 | -28.65 |
| SMART | MID | 53 | 405.74 | -85.41 | 13.39 | 0.09 | -42.12 | -56.77 |
| ETH | HIGH | 366 | 20657.14 | -0.58 | 0.18 | -1.02 | -0.83 | 1.09 |
| ETH | LOW | 606 | 32539.66 | -0.55 | 0.13 | -1.13 | -0.29 | 0.74 |
| ETH | MID | 633 | 32257.99 | -3.65 | 0.14 | -0.92 | -0.56 | -2.30 |
| ETH | None | 81 | 5524.23 | -2.96 | 0.13 | -1.13 | -0.08 | -1.88 |

### Classe × lato

| Mercato | Gruppo | Fill | Notional | Totale | A | B | C | D |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| APR | AT_PRICE:BID | 1 | 22.35 | 219.87 | 261.16 | -95.98 | -80.36 | 135.04 |
| APR | THROUGH:ASK | 9 | 205.33 | 184.79 | 69.78 | -18.05 | -86.48 | 219.55 |
| APR | THROUGH:BID | 45 | 985.50 | -301.62 | 97.20 | -49.36 | -89.09 | -260.36 |
| PAID | THROUGH:ASK | 17 | 320.79 | 270.84 | 73.36 | -11.87 | -48.87 | 258.23 |
| PAID | THROUGH:BID | 25 | 603.15 | -460.17 | 129.83 | -54.29 | -189.80 | -345.91 |
| SMART | AT_PRICE:ASK | 4 | 17.05 | 74.91 | 18.51 | 4.08 | 2.76 | 49.56 |
| SMART | AT_PRICE:BID | 7 | 11.01 | -31.50 | 2.97 | 16.43 | -18.83 | -32.08 |
| SMART | THROUGH:ASK | 63 | 271.72 | -12.29 | 7.05 | -3.37 | -1.33 | -14.64 |
| SMART | THROUGH:BID | 95 | 633.99 | -58.52 | 6.72 | -3.59 | -28.83 | -32.82 |
| ETH | AT_PRICE:ASK | 26 | 1479.42 | -3.20 | 0.09 | -0.08 | -0.37 | -2.84 |
| ETH | AT_PRICE:BID | 26 | 1828.52 | -15.84 | 0.09 | -0.08 | -0.15 | -15.71 |
| ETH | THROUGH:ASK | 855 | 43559.28 | 7.18 | 0.14 | -1.01 | -0.43 | 8.47 |
| ETH | THROUGH:BID | 779 | 44111.80 | -10.04 | 0.15 | -1.13 | -0.58 | -8.49 |

## 4. Ogni trade nativo della sessione (PRIMARY)

| Mercato | Trade | Fill THROUGH | Fill AT_PRICE | AT_PRICE coda sconosciuta | AT_PRICE coda davanti | Non raggiunti | Nessun ordine attivo | Quota buchi di ciclo di vita |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| APR | 847 | 54 | 1 | 2 | 1 | 415 | 374 | 0.058 |
| PAID | 718 | 40 | 0 | 2 | 0 | 388 | 288 | 0.056 |
| SMART | 3625 | 148 | 11 | 48 | 22 | 1403 | 1993 | 0.077 |
| ETH | 18294 | 1070 | 42 | 85 | 25 | 7226 | 9846 | 0.313 |

| Mercato | Causa dell'assenza di ordini sul lato colpito | Trade |
|---|---|---:|
| APR | ASK:NO_DESIRED:NO_BASE_INVENTORY | 159 |
| APR | BID:NOT_PLACED:replace_cancel_required | 107 |
| APR | ASK:NOT_PLACED:replace_cancel_required | 41 |
| APR | BID:IN_FLIGHT | 40 |
| APR | ASK:IN_FLIGHT | 6 |
| APR | ASK:NO_DESIRED:RISK_HARD_STOP_LATCHED | 4 |
| APR | BID:NOT_PLACED:projected_inventory_limit | 4 |
| APR | ASK:NOT_PLACED:recent_reject_cooldown | 3 |
| APR | BID:NO_DESIRED:RISK_HARD_STOP_LATCHED | 3 |
| APR | ASK:OTHER | 2 |
| APR | BID:NOT_PLACED:NON_PREVENTABLE_RESTING_EXPOSURE | 2 |
| APR | BID:NOT_PLACED:projected_inventory_below_minimum | 2 |
| APR | BID:OTHER | 1 |
| PAID | BID:NOT_PLACED:replace_cancel_required | 94 |
| PAID | ASK:NO_DESIRED:BASE_BELOW_THREE_LEVEL_MINIMUM_INFERRED | 62 |
| PAID | ASK:NOT_PLACED:replace_cancel_required | 59 |
| PAID | ASK:NO_DESIRED:NO_BASE_INVENTORY | 23 |
| PAID | BID:IN_FLIGHT | 22 |
| PAID | ASK:IN_FLIGHT | 17 |
| PAID | BID:FILLED_NOT_REPLACED | 10 |
| PAID | ASK:NOT_PLACED:recent_reject_cooldown | 1 |
| SMART | ASK:NO_DESIRED:BASE_BELOW_THREE_LEVEL_MINIMUM_INFERRED | 1268 |
| SMART | ASK:NOT_PLACED:replace_cancel_required | 224 |
| SMART | BID:NOT_PLACED:replace_cancel_required | 171 |
| SMART | BID:NOT_PLACED:recent_reject_cooldown | 131 |
| SMART | ASK:NOT_PLACED:recent_reject_cooldown | 55 |
| SMART | ASK:IN_FLIGHT | 43 |
| SMART | BID:IN_FLIGHT | 35 |
| SMART | ASK:NO_DESIRED:RISK_REJECT_BURST | 31 |
| SMART | ASK:NO_DESIRED:NO_BASE_INVENTORY | 15 |
| SMART | BID:MAKER_REJECTED | 9 |
| SMART | ASK:NOT_PLACED:risk_veto:REJECT_BURST | 3 |
| SMART | ASK:MAKER_REJECTED | 2 |
| SMART | ASK:OTHER | 2 |
| SMART | BID:NOT_PLACED:risk_veto:REJECT_BURST | 2 |
| SMART | BID:NOT_PLACED:risk_veto:STALE_DEPTH | 2 |
| ETH | BID:NOT_PLACED:recent_reject_cooldown | 1810 |
| ETH | ASK:NO_DESIRED:BASE_BELOW_MIN_ORDER_NOTIONAL | 1406 |
| ETH | ASK:NOT_PLACED:recent_reject_cooldown | 1395 |
| ETH | ASK:NOT_PLACED:replace_cancel_required | 676 |
| ETH | BID:NOT_PLACED:replace_cancel_required | 579 |
| ETH | ASK:IN_FLIGHT | 571 |
| ETH | BID:IN_FLIGHT | 569 |
| ETH | BID:MAKER_REJECTED | 424 |
| ETH | BID:FILLED_NOT_REPLACED | 401 |
| ETH | BID:NOT_PLACED:projected_inventory_below_minimum | 364 |
| ETH | ASK:MAKER_REJECTED | 355 |
| ETH | ASK:NOT_PLACED:risk_veto:REJECT_BURST | 315 |
| ETH | BID:NOT_PLACED:projected_inventory_limit | 310 |
| ETH | BID:NOT_PLACED:risk_veto:REJECT_BURST | 289 |
| ETH | ASK:FILLED_NOT_REPLACED | 215 |
| ETH | ASK:NO_DESIRED:BASE_BELOW_THREE_LEVEL_MINIMUM_INFERRED | 114 |
| ETH | ASK:NO_DESIRED:NO_BASE_INVENTORY | 22 |
| ETH | BID:NO_DESIRED:INVENTORY_MAX_RATIO | 11 |
| ETH | ASK:NOT_PLACED:insufficient_available_balance | 8 |
| ETH | BID:NOT_PLACED:NON_PREVENTABLE_RESTING_EXPOSURE | 7 |
| ETH | ASK:NO_DESIRED:RISK_HARD_STOP_LATCHED | 3 |
| ETH | BID:BEFORE_FIRST_ORDER | 1 |
| ETH | BID:NO_DESIRED:RISK_HARD_STOP_LATCHED | 1 |

## 5. Evidenza di selezione: markout a 5 s (bps, pesati per notional)

Al nostro prezzo per gli eventi raggiunti; al prezzo del print per tutti i trade. Non è P&L: nessun fill viene inventato.

| Mercato | Fill THROUGH | Fill AT_PRICE | AT_PRICE coda sconosciuta | AT_PRICE coda davanti | Tutti gli eventi raggiunti | Solo eventi AT_PRICE |
|---|---|---|---|---|---|---|
| APR | -45.18 (n=54, blocchi=3) [-52.93; -16.00] | 84.82 (n=1, blocchi=1) non inferenziale | -15.91 (n=2, blocchi=2) non inferenziale | -201.42 (n=1, blocchi=1) non inferenziale | -42.78 (n=58, blocchi=3) [-53.33; -16.00] | -3.97 (n=4, blocchi=2) non inferenziale |
| PAID | -68.93 (n=40, blocchi=12) [-169.87; 29.39] | n/d | -179.40 (n=2, blocchi=2) non inferenziale | n/d | -69.54 (n=42, blocchi=12) [-170.46; 29.36] | -179.40 (n=2, blocchi=2) non inferenziale |
| SMART | -18.91 (n=148, blocchi=12) [-38.50; 1.59] | 15.63 (n=11, blocchi=6) non inferenziale | -10.38 (n=48, blocchi=10) [-32.76; 2.16] | -3.28 (n=22, blocchi=7) non inferenziale | -16.24 (n=229, blocchi=13) [-33.13; 0.84] | -3.73 (n=81, blocchi=11) [-18.39; 7.98] |
| ETH | -1.51 (n=1070, blocchi=25) [-1.98; -1.18] | -0.22 (n=42, blocchi=16) [-0.74; 0.22] | -0.71 (n=85, blocchi=21) [-1.14; -0.21] | -0.39 (n=25, blocchi=11) non inferenziale | -1.39 (n=1222, blocchi=25) [-1.80; -1.09] | -0.50 (n=152, blocchi=23) [-0.74; -0.24] |

| Mercato | AT_PRICE omessi − THROUGH (bps) | IC 95% | Appaiato lato×blocco (celle) | Limite statico omessi (USDT) | P&L (USDT) |
|---|---:|---|---|---:|---:|
| APR | 10.65 | n/d | 40.98 (3) | 0.069 | -25.44 |
| PAID | -110.47 | n/d | -0.50 (2) | -0.060 | -19.07 |
| SMART | 10.91 | -15.50; 36.07 | -0.02 (12) | 0.139 | -3.95 |
| ETH | 0.86 | 0.34; 1.44 | 1.17 (36) | 0.429 | -16.41 |

| Mercato | Ordini incrociati dal top, mai riempiti dopo | poi riempiti | Mai riempiti ÷ ordini con fill | Markout 5 s mai riempiti | Limite statico mai riempiti (USDT) |
|---|---:|---:|---:|---|---:|
| APR | 3 | 0 | 0.13 | -12.29 (n=3, blocchi=1) non inferenziale | -0.282 |
| PAID | 20 | 0 | 0.87 | -16.96 (n=20, blocchi=9) non inferenziale | -3.027 |
| SMART | 275 | 12 | 2.96 | -10.26 (n=275, blocchi=12) [-16.94; -1.59] | -16.971 |
| ETH | 649 | 1000 | 0.57 | -0.54 (n=649, blocchi=25) [-0.72; -0.28] | -3.150 |

| Mercato | Tutti i trade, al print | Tutti i trade, al touch | Buchi di ciclo di vita, al print | Buchi di ciclo di vita, al touch | Altre assenze, al print |
|---|---|---|---|---|---|
| APR | -15.04 (n=840, blocchi=25) [-18.09; -0.18] | -5.30 (n=840, blocchi=25) [-15.53; 24.73] | -11.69 (n=49, blocchi=14) [-31.56; -2.81] | -9.50 (n=49, blocchi=14) [-23.54; 43.33] | -15.66 (n=318, blocchi=24) [-36.54; 17.01] |
| PAID | -14.58 (n=718, blocchi=25) [-48.02; 25.33] | -26.81 (n=718, blocchi=25) [-77.46; 27.14] | 4.63 (n=40, blocchi=16) [-2.41; 13.97] | 23.14 (n=40, blocchi=16) [10.61; 45.29] | 10.36 (n=248, blocchi=23) [-21.45; 50.11] |
| SMART | 4.31 (n=3625, blocchi=24) [-2.33; 13.63] | -3.30 (n=3625, blocchi=24) [-8.89; 2.37] | -17.25 (n=280, blocchi=12) [-34.45; 1.54] | -17.76 (n=280, blocchi=12) [-34.88; 0.75] | 23.98 (n=1713, blocchi=20) [7.13; 48.30] |
| ETH | -0.03 (n=18281, blocchi=25) [-0.12; 0.09] | -0.03 (n=18281, blocchi=25) [-0.16; 0.13] | 0.90 (n=5724, blocchi=25) [0.03; 1.71] | 0.96 (n=5724, blocchi=25) [0.11; 1.78] | -0.64 (n=4112, blocchi=25) [-1.63; 0.28] |

## 6. Break-even (PRIMARY, aritmetica statica sulla traccia fissa)

| Mercato | Turnover | P&L | Gap (bps) | A | B | C | D | Fee | Mezzo spread mediano (bps) | Gap ÷ mezzo spread |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| APR | 1213.18 | -25.44 | 209.69 | 95.58 | -44.92 | -88.49 | -171.85 | 0.00 | 45.706 | 4.6 |
| PAID | 923.94 | -19.07 | 206.37 | 110.22 | -39.57 | -140.87 | -136.16 | 0.00 | 33.905 | 6.1 |
| SMART | 933.77 | -3.95 | 42.32 | 6.98 | -3.15 | -20.13 | -26.02 | 0.00 | 17.953 | 2.4 |
| ETH | 90979.02 | -16.41 | 1.80 | 0.14 | -1.03 | -0.49 | -0.42 | 0.00 | 0.020 | 90.2 |

| Mercato | FEE_STRESS: fill | Turnover | P&L | Fee (bps) | Gap (bps) |
|---|---:|---:|---:|---:|---:|
| APR | 55 | 1212.18 | -26.66 | -10.00 | 219.91 |
| PAID | 42 | 923.94 | -19.99 | -10.00 | 216.37 |
| SMART | 169 | 933.77 | -4.89 | -10.00 | 52.32 |
| ETH | 800 | 40841.50 | -50.39 | -10.00 | 12.34 |

## 7. Dipendenza dallo scenario di timing

| Mercato | Scenario | Fill | Quota THROUGH | P&L | Totale bps | A | B | C | D | Quota buchi ciclo di vita | AT_PRICE omessi − THROUGH | Tutti raggiunti, 5 s |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| APR | TIMING_FAST | 71 | 0.972 | -38.38 | -249.87 | 79.54 | -27.60 | -109.57 | -192.25 | 0.066 | 113.07 | -54.76 (n=69, blocchi=3) [-71.88; 47.33] |
| APR | PRIMARY | 55 | 0.982 | -25.44 | -209.69 | 95.58 | -44.92 | -88.49 | -171.85 | 0.058 | 10.65 | -42.78 (n=58, blocchi=3) [-53.33; -16.00] |
| APR | TIMING_SLOW | 58 | 1.000 | -65.04 | -482.05 | 55.53 | -44.79 | -60.85 | -431.94 | 0.024 | -164.46 | -71.91 (n=56, blocchi=3) [-110.49; -3.08] |
| PAID | TIMING_FAST | 36 | 1.000 | -13.76 | -203.03 | 122.38 | -51.30 | -174.41 | -99.70 | 0.064 | -72.04 | -107.93 (n=36, blocchi=10) [-196.39; 19.33] |
| PAID | PRIMARY | 42 | 1.000 | -19.07 | -206.37 | 110.22 | -39.57 | -140.87 | -136.16 | 0.056 | -110.47 | -69.54 (n=42, blocchi=12) [-170.46; 29.36] |
| PAID | TIMING_SLOW | 28 | 0.893 | -7.24 | -168.61 | 163.35 | -76.04 | -246.67 | -9.25 | 0.053 | -56.30 | -171.91 (n=28, blocchi=11) non inferenziale |
| SMART | TIMING_FAST | 207 | 0.947 | -3.63 | -45.92 | 10.83 | -5.95 | -28.61 | -22.19 | 0.150 | 19.57 | -18.12 (n=269, blocchi=14) [-27.39; -2.10] |
| SMART | PRIMARY | 169 | 0.935 | -3.95 | -42.32 | 6.98 | -3.15 | -20.13 | -26.02 | 0.077 | 10.91 | -16.24 (n=229, blocchi=13) [-33.13; 0.84] |
| SMART | TIMING_SLOW | 252 | 0.929 | -7.53 | -43.81 | -0.70 | 0.56 | -19.36 | -24.31 | 0.156 | 21.26 | -12.88 (n=309, blocchi=14) [-20.65; 4.09] |
| ETH | TIMING_FAST | 1880 | 0.971 | -17.44 | -1.63 | 0.14 | -1.03 | -0.37 | -0.37 | 0.254 | 0.77 | -1.28 (n=1321, blocchi=25) [-1.65; -0.97] |
| ETH | PRIMARY | 1686 | 0.969 | -16.41 | -1.80 | 0.14 | -1.03 | -0.49 | -0.42 | 0.313 | 0.86 | -1.39 (n=1222, blocchi=25) [-1.80; -1.09] |
| ETH | TIMING_SLOW | 1574 | 0.978 | -12.39 | -1.44 | 0.16 | -1.15 | -0.40 | -0.05 | 0.371 | 1.40 | -1.36 (n=1151, blocchi=25) [-1.82; -0.99] |

## 8. Ipotesi H1–H6 e decisione preregistrata

| Ipotesi | Esito |
|---|---|
| H1 accumulo di inventario | **SUPPORTED** |
| H2 asimmetria del portafoglio iniziale | **SUPPORTED** |
| H3 posizionamento delle quote | **NOT_EVALUABLE** — markets disagree; the protocol defines no verdict for a mixed outcome (reported per market) |
| H4 ciclo di vita degli ordini | **SUPPORTED** |
| H5 selezione del modello di esecuzione | **SUPPORTED** (MODEL_PESSIMISTIC_AT_PRICE, MODEL_OPTIMISTIC_PASSIVE_CROSS) |
| H6 nessun edge sufficiente | **NOT_EVALUABLE** |

**Decisione preregistrata: `PRIORITIZE_ORDER_LIFECYCLE_EXPERIMENT`.**

- row 1: all invariants PASS
- row 2: not met (H5 SUPPORTED, condition_ii True, static bound / |P&L| = {'APR': 0.0027, 'PAID': -0.0032, 'SMART': 0.0351, 'ETH': 0.0262})
- row 3: not met (H6 NOT_EVALUABLE)
- row 4: H4 SUPPORTED and favourable lifecycle-gap markout in ['ETH']
