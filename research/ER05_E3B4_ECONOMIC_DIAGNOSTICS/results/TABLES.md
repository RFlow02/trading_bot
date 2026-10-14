# ER05-E3B-4 — Tabelle dei risultati

Generato da `analyze.py`. Valori in USDT salvo indicazione; bps = punti base del prezzo di esecuzione. Ogni risultato è condizionale a clock, latenze, coda e matching dichiarati nel protocollo.

## 1. Esito economico per scenario e mercato

| Scenario | Mercato | Run/Audit | Fill (B/A) | Trade nativi | Turnover | Realizzato | Non realizzato | P&L totale | Rendimento % | Fee | Lordo pre-fee | Max DD | Esposizione residua | P&L se liquidato |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| FEE_STRESS | APR | PASS/PASS | 55 (46/9) | 55 | 1212.18 | -4.02 | -22.63 | -26.66 | -2.666 | 1.21 | -25.44 | 59.85 | 776.07 | -25.88 |
| FEE_STRESS | ETH | PASS/PASS | 800 (362/438) | 548 | 40841.50 | -50.39 | -0.00 | -50.39 | -5.039 | 40.84 | -9.55 | 50.39 | 0.05 | -50.39 |
| FEE_STRESS | PAID | PASS/PASS | 42 (25/17) | 40 | 923.94 | -14.58 | -5.41 | -19.99 | -1.999 | 0.92 | -19.07 | 22.64 | 263.30 | -23.83 |
| FEE_STRESS | SMART | PASS/PASS | 169 (102/67) | 159 | 933.77 | -0.46 | -4.42 | -4.89 | -0.489 | 0.93 | -3.95 | 7.32 | 352.28 | -8.84 |
| PRIMARY | APR | PASS/PASS | 55 (46/9) | 55 | 1213.18 | -3.60 | -21.84 | -25.44 | -2.544 | 0.00 | -25.44 | 59.09 | 777.08 | -24.66 |
| PRIMARY | ETH | PASS/PASS | 1686 (805/881) | 1112 | 90979.02 | -16.04 | -0.37 | -16.41 | -1.641 | 0.00 | -16.41 | 16.82 | 885.21 | -18.18 |
| PRIMARY | PAID | PASS/PASS | 42 (25/17) | 40 | 923.94 | -13.93 | -5.14 | -19.07 | -1.907 | 0.00 | -19.07 | 21.86 | 263.30 | -22.91 |
| PRIMARY | SMART | PASS/PASS | 169 (102/67) | 159 | 933.77 | 0.11 | -4.06 | -3.95 | -0.395 | 0.00 | -3.95 | 6.64 | 352.28 | -7.90 |
| TIMING_FAST | APR | PASS/PASS | 71 (62/9) | 70 | 1535.99 | -6.10 | -32.29 | -38.38 | -3.838 | 0.00 | -38.38 | 69.13 | 764.89 | -42.27 |
| TIMING_FAST | ETH | MISSING | — | — | — | — | — | — | — | — | — | — | — | — |
| TIMING_FAST | PAID | PASS/PASS | 36 (20/16) | 34 | 677.67 | -7.11 | -6.64 | -13.76 | -1.376 | 0.00 | -13.76 | 15.90 | 303.32 | -18.21 |
| TIMING_FAST | SMART | PASS/PASS | 207 (105/102) | 198 | 789.67 | 0.22 | -3.84 | -3.63 | -0.363 | 0.00 | -3.63 | 5.45 | 335.19 | -7.38 |
| TIMING_SLOW | APR | PASS/PASS | 58 (50/8) | 54 | 1349.17 | -4.60 | -60.44 | -65.04 | -6.504 | 0.00 | -65.04 | 95.33 | 840.83 | -83.11 |
| TIMING_SLOW | ETH | MISSING | — | — | — | — | — | — | — | — | — | — | — | — |
| TIMING_SLOW | PAID | PASS/PASS | 28 (23/5) | 27 | 429.19 | -0.75 | -6.49 | -7.24 | -0.724 | 0.00 | -7.24 | 15.05 | 317.09 | -11.93 |
| TIMING_SLOW | SMART | PASS/PASS | 252 (129/123) | 243 | 1718.41 | 0.65 | -8.18 | -7.53 | -0.753 | 0.00 | -7.53 | 14.20 | 840.46 | -17.44 |

## 2. Decomposizione del P&L (identità esatta)

| Scenario | Mercato | Variazione equity | Spread catturato | Movimento inventario | Fee | Residuo | Ledger = Accounting |
|---|---|---:|---:|---:|---:|---:|---|
| FEE_STRESS | APR | -26.6570 | 6.1323 | -31.5771 | 1.2122 | 0.0 | True |
| FEE_STRESS | ETH | -50.3868 | -3.7456 | -5.7997 | 40.8415 | 0.0 | True |
| FEE_STRESS | PAID | -19.9909 | 6.5285 | -25.5955 | 0.9239 | 0.0 | True |
| FEE_STRESS | SMART | -4.8852 | 0.3578 | -4.3092 | 0.9338 | 0.0 | True |
| PRIMARY | APR | -25.4385 | 6.1454 | -31.5840 | 0.0000 | 0.0 | True |
| PRIMARY | ETH | -16.4072 | -8.0932 | -8.3139 | 0.0000 | 0.0 | True |
| PRIMARY | PAID | -19.0670 | 6.5285 | -25.5955 | 0.0000 | 0.0 | True |
| PRIMARY | SMART | -3.9514 | 0.3578 | -4.3092 | 0.0000 | 0.0 | True |
| TIMING_FAST | APR | -38.3805 | 7.9774 | -46.3580 | 0.0000 | 0.0 | True |
| TIMING_FAST | PAID | -13.7588 | 4.8168 | -18.5756 | 0.0000 | 0.0 | True |
| TIMING_FAST | SMART | -3.6259 | 0.3856 | -4.0115 | 0.0000 | 0.0 | True |
| TIMING_SLOW | APR | -65.0363 | 1.4491 | -66.4854 | 0.0000 | 0.0 | True |
| TIMING_SLOW | PAID | -7.2368 | 3.7472 | -10.9840 | 0.0000 | 0.0 | True |
| TIMING_SLOW | SMART | -7.5284 | -0.0239 | -7.5046 | 0.0000 | 0.0 | True |

## 3. Markout e selezione avversa (pesati per notional)

| Scenario | Mercato | Fill | Spread catturato bps (media / mediana) | Esecuzione 1 s | Esecuzione 5 s (media / mediana / quota sfav.) | Esecuzione 30 s | Movimento 5 s | Netto 5 s | Cluster per trade 5 s | Bootstrap 5 s (2,5–97,5%) | Non disponibili 30 s |
|---|---|---:|---|---:|---|---:|---:|---:|---:|---|---:|
| FEE_STRESS | APR | 55 | 50.59 / 37.05 | -39.62 | -37.84 / -16.00 / 0.75 | 13.93 | -88.43 | -47.84 | 55 | -49.47 – -16.00 (3 blocchi) | 2 |
| FEE_STRESS | ETH | 800 | -0.92 / -0.82 | -1.08 | -1.24 / -1.06 / 0.86 | -1.50 | -0.32 | -11.24 | 548 | -1.40 – -1.10 (13 blocchi) | 0 |
| FEE_STRESS | PAID | 42 | 70.66 / 69.98 | -47.77 | -70.21 / -28.21 / 0.64 | -99.77 | -140.87 | -80.21 | 40 | -169.90 – 25.58 (12 blocchi) | 1 |
| FEE_STRESS | SMART | 169 | 3.83 / 5.66 | -17.51 | -16.30 / -3.41 / 0.54 | -6.27 | -20.13 | -26.30 | 159 | -34.33 – 4.04 (13 blocchi) | 0 |
| PRIMARY | APR | 55 | 50.66 / 37.05 | -39.61 | -37.83 / -16.00 / 0.75 | 14.04 | -88.49 | -37.83 | 55 | -49.42 – -16.00 (3 blocchi) | 2 |
| PRIMARY | ETH | 1686 | -0.89 / -0.72 | -1.25 | -1.38 / -1.10 / 0.84 | -1.46 | -0.49 | -1.38 | 1112 | -1.67 – -1.14 (25 blocchi) | 6 |
| PRIMARY | PAID | 42 | 70.66 / 69.98 | -47.77 | -70.21 / -28.21 / 0.64 | -99.77 | -140.87 | -70.21 | 40 | -169.90 – 25.58 (12 blocchi) | 1 |
| PRIMARY | SMART | 169 | 3.83 / 5.66 | -17.51 | -16.30 / -3.41 / 0.54 | -6.27 | -20.13 | -16.30 | 159 | -34.33 – 4.04 (13 blocchi) | 0 |
| TIMING_FAST | APR | 71 | 51.94 / 40.05 | -31.13 | -54.27 / -36.80 / 0.74 | -26.45 | -104.88 | -54.27 | 68 | -74.03 – 45.88 (3 blocchi) | 2 |
| TIMING_FAST | PAID | 36 | 71.08 / 45.34 | -79.05 | -103.33 / -59.28 / 0.76 | -130.27 | -174.41 | -103.33 | 34 | -194.87 – 21.79 (10 blocchi) | 1 |
| TIMING_FAST | SMART | 207 | 4.88 / 7.80 | -24.95 | -23.72 / -32.37 / 0.69 | -18.65 | -28.61 | -23.72 | 198 | -34.34 – 2.08 (14 blocchi) | 0 |
| TIMING_SLOW | APR | 58 | 10.74 / 18.62 | -68.56 | -50.11 / -32.73 / 0.71 | -119.97 | -60.85 | -50.11 | 54 | -77.42 – -1.07 (3 blocchi) | 0 |
| TIMING_SLOW | PAID | 28 | 87.31 / 98.81 | -123.04 | -159.36 / -123.70 / 0.83 | -159.29 | -246.67 | -159.36 | 27 | -209.59 – 14.90 (11 blocchi) | 0 |
| TIMING_SLOW | SMART | 252 | -0.14 / 1.14 | -17.31 | -19.50 / -10.19 / 0.66 | -22.68 | -19.36 | -19.50 | 243 | -33.83 – 6.09 (14 blocchi) | 0 |

## 4. Esecuzione e cause di mancata esecuzione

| Scenario | Mercato | Ordini piazzati | Rifiuti maker | Opportunità UNKNOWN | Trade nella sessione | Raggiunti THROUGH/AT_PRICE | Non raggiunti | Nessun ordine attivo sul lato | Distanza mediana non raggiunti bps | Distanza mediana BID dal touch bps | Veti STALE_DEPTH | CANCEL | Parziali / ordini con fill |
|---|---|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---|
| FEE_STRESS | APR | 5598 | 5 | 2 | 847 | 75/2 | 408 | 362 | -104.5 | 46.31 | 177 | 5589 | 11/23 |
| FEE_STRESS | ETH | 4161 | 565 | 44 | 18294 | 635/63 | 3129 | 14467 | -0.2 | 0.04 | 0 | 3333 | 91/515 |
| FEE_STRESS | PAID | 13657 | 6 | 2 | 718 | 55/1 | 374 | 288 | -48.0 | 33.68 | 0 | 13646 | 15/23 |
| FEE_STRESS | SMART | 12015 | 222 | 48 | 3625 | 152/81 | 1399 | 1993 | -8.9 | 20.22 | 473 | 11780 | 78/93 |
| PRIMARY | APR | 5604 | 5 | 2 | 847 | 75/2 | 408 | 362 | -104.5 | 46.31 | 177 | 5595 | 11/23 |
| PRIMARY | ETH | 7958 | 1140 | 94 | 18294 | 1317/156 | 7207 | 9614 | -0.1 | 0.04 | 0 | 6219 | 172/1132 |
| PRIMARY | PAID | 13657 | 6 | 2 | 718 | 55/1 | 374 | 288 | -48.0 | 33.68 | 0 | 13646 | 15/23 |
| PRIMARY | SMART | 12015 | 222 | 48 | 3625 | 152/81 | 1399 | 1993 | -8.9 | 20.22 | 473 | 11780 | 78/93 |
| TIMING_FAST | APR | 5510 | 4 | 1 | 847 | 77/2 | 405 | 363 | -102.5 | 46.31 | 177 | 5498 | 13/26 |
| TIMING_FAST | PAID | 13204 | 1 | 2 | 718 | 47/1 | 378 | 292 | -48.2 | 33.68 | 0 | 13196 | 11/18 |
| TIMING_FAST | SMART | 12762 | 198 | 48 | 3625 | 191/81 | 1887 | 1466 | -8.9 | 20.22 | 473 | 12555 | 85/102 |
| TIMING_SLOW | APR | 5465 | 3 | 0 | 848 | 60/2 | 388 | 398 | -109.1 | 46.31 | 177 | 5458 | 12/27 |
| TIMING_SLOW | PAID | 13784 | 17 | 1 | 718 | 39/3 | 427 | 249 | -49.0 | 33.68 | 0 | 13761 | 10/16 |
| TIMING_SLOW | SMART | 12197 | 271 | 53 | 3625 | 233/84 | 1782 | 1526 | -9.1 | 20.22 | 473 | 11915 | 89/107 |

## 5. Inventario e capitale

| Scenario | Mercato | Cicli BUY→SELL→BUY | Round trip FIFO | P&L FIFO | Quantità non chiusa | Decisioni con base | Rapporto base max / medio | Riserva media / max | Disponibile minimo | Decisioni senza ASK (causa) | Guardia proiettata |
|---|---|---:|---:|---:|---:|---:|---|---|---:|---|---|
| FEE_STRESS | APR | 2 | 14 | -8.95 | 16950.38000 | 503/7197 | 0.900 / 0.036 | 226.50 / 300.30 | 95.45 | {'NO_BASE_INVENTORY': 6694, 'RISK_HARD_STOP_LATCHED': 1} | {'NO_INTERVENTION': 6963, 'OK': 209, 'NON_PREVENTABLE_RESTING_EXPOSURE': 25} |
| FEE_STRESS | ETH | 74 | 793 | -50.39 | 0.00002 | 7178/7196 | 0.900 / 0.236 | 58.88 / 300.30 | 95.01 | {'NO_BASE_INVENTORY': 18, 'BASE_BELOW_MIN_ORDER_NOTIONAL': 3958, 'BASE_BELOW_THREE_LEVEL_MINIMUM_INFERRED': 86, 'RISK_REJECT_BURST': 1} | {'NO_INTERVENTION': 6146, 'OK': 1041, 'NON_PREVENTABLE_RESTING_EXPOSURE': 9} |
| FEE_STRESS | PAID | 3 | 34 | -15.08 | 57602.12000 | 6518/7197 | 0.304 / 0.192 | 194.76 / 300.30 | 382.32 | {'NO_BASE_INVENTORY': 679, 'BASE_BELOW_THREE_LEVEL_MINIMUM_INFERRED': 678, 'RISK_HARD_STOP_LATCHED': 1} | {'NO_INTERVENTION': 7197} |
| FEE_STRESS | SMART | 11 | 132 | -0.46 | 79558.32000 | 6550/7195 | 0.377 / 0.182 | 187.76 / 300.30 | 322.01 | {'NO_BASE_INVENTORY': 645, 'BASE_BELOW_THREE_LEVEL_MINIMUM_INFERRED': 886, 'RISK_STALE_DEPTH': 1, 'RISK_REJECT_BURST': 21, 'RISK_HARD_STOP_LATCHED': 1} | {'NO_INTERVENTION': 7195} |
| PRIMARY | APR | 2 | 14 | -8.53 | 16972.37000 | 503/7197 | 0.900 / 0.036 | 226.28 / 300.00 | 95.56 | {'NO_BASE_INVENTORY': 6694, 'RISK_HARD_STOP_LATCHED': 1} | {'NO_INTERVENTION': 6967, 'OK': 205, 'NON_PREVENTABLE_RESTING_EXPOSURE': 25} |
| PRIMARY | ETH | 156 | 1660 | -16.12 | 0.35406 | 7178/7196 | 0.900 / 0.418 | 139.72 / 300.00 | 98.38 | {'NO_BASE_INVENTORY': 18, 'BASE_BELOW_MIN_ORDER_NOTIONAL': 1200, 'BASE_BELOW_THREE_LEVEL_MINIMUM_INFERRED': 104, 'RISK_REJECT_BURST': 1, 'RISK_HARD_STOP_LATCHED': 1} | {'NO_INTERVENTION': 5527, 'OK': 1643, 'NON_PREVENTABLE_RESTING_EXPOSURE': 26} |
| PRIMARY | PAID | 3 | 34 | -14.42 | 57602.12000 | 6518/7197 | 0.304 / 0.192 | 194.56 / 300.00 | 383.51 | {'NO_BASE_INVENTORY': 679, 'BASE_BELOW_THREE_LEVEL_MINIMUM_INFERRED': 678, 'RISK_HARD_STOP_LATCHED': 1} | {'NO_INTERVENTION': 7197} |
| PRIMARY | SMART | 11 | 132 | 0.12 | 79558.32000 | 6550/7195 | 0.376 / 0.182 | 187.58 / 300.00 | 323.23 | {'NO_BASE_INVENTORY': 645, 'BASE_BELOW_THREE_LEVEL_MINIMUM_INFERRED': 886, 'RISK_STALE_DEPTH': 1, 'RISK_REJECT_BURST': 21, 'RISK_HARD_STOP_LATCHED': 1} | {'NO_INTERVENTION': 7195} |
| TIMING_FAST | APR | 2 | 25 | -11.24 | 16706.22000 | 513/7197 | 0.900 / 0.042 | 225.14 / 300.00 | 94.30 | {'NO_BASE_INVENTORY': 6684, 'RISK_HARD_STOP_LATCHED': 1} | {'NO_INTERVENTION': 6962, 'OK': 196, 'NON_PREVENTABLE_RESTING_EXPOSURE': 39} |
| TIMING_FAST | PAID | 2 | 23 | -7.97 | 66358.38000 | 5674/7197 | 0.317 / 0.124 | 194.65 / 300.00 | 375.25 | {'NO_BASE_INVENTORY': 1523, 'RISK_HARD_STOP_LATCHED': 1} | {'NO_INTERVENTION': 7197} |
| TIMING_FAST | SMART | 14 | 182 | 0.29 | 75697.55000 | 6566/7195 | 0.359 / 0.175 | 189.50 / 300.00 | 340.65 | {'NO_BASE_INVENTORY': 629, 'BASE_BELOW_MIN_ORDER_NOTIONAL': 556, 'RISK_HARD_STOP_LATCHED': 1} | {'NO_INTERVENTION': 7195} |
| TIMING_SLOW | APR | 3 | 20 | -9.09 | 18364.82000 | 514/7197 | 0.901 / 0.053 | 223.36 / 300.00 | 91.69 | {'NO_BASE_INVENTORY': 6683, 'RISK_HARD_STOP_LATCHED': 1} | {'NO_INTERVENTION': 6748, 'OK': 383, 'NON_PREVENTABLE_RESTING_EXPOSURE': 66} |
| TIMING_SLOW | PAID | 2 | 14 | -1.12 | 69370.45000 | 6519/7197 | 0.328 / 0.040 | 193.98 / 300.00 | 375.67 | {'NO_BASE_INVENTORY': 678, 'BASE_BELOW_MIN_ORDER_NOTIONAL': 389, 'RISK_HARD_STOP_LATCHED': 1} | {'NO_INTERVENTION': 7197} |
| TIMING_SLOW | SMART | 14 | 182 | 0.71 | 189805.11000 | 6568/7195 | 0.875 / 0.477 | 109.60 / 300.00 | 98.93 | {'NO_BASE_INVENTORY': 627, 'BASE_BELOW_THREE_LEVEL_MINIMUM_INFERRED': 25, 'RISK_REJECT_BURST': 1, 'BASE_BELOW_MIN_ORDER_NOTIONAL': 129, 'RISK_HARD_STOP_LATCHED': 1} | {'NO_INTERVENTION': 4209, 'OK': 2875, 'NON_PREVENTABLE_RESTING_EXPOSURE': 111} |

## 6. Confronti appaiati (B − A)

| Confronto | Mercato | Fill A/B | Fill comuni | Primo comando divergente (s) | Prima contabilità divergente (s) | Δ variazione equity | Δ spread | Δ movimento | Δ fee |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| fees | APR | 55/55 | 50 | 6965 | 6699 | -1.2185 | -0.0131 | 0.0068 | 1.2122 |
| fees | ETH | 1686/800 | 714 | 205 | 24 | -33.9796 | 4.3477 | 2.5142 | 40.8415 |
| fees | PAID | 42/42 | 42 | mai | 684 | -0.9239 | 0.0000 | 0.0000 | 0.9239 |
| fees | SMART | 169/169 | 169 | mai | 652 | -0.9338 | 0.0000 | 0.0000 | 0.9338 |
| timing_fast | APR | 55/71 | 22 | 6689 | 6689 | -12.9420 | 1.8320 | -14.7740 | 0.0000 |
| timing_fast | PAID | 42/36 | 27 | 1076 | 684 | 5.3082 | -1.7117 | 7.0199 | 0.0000 |
| timing_fast | SMART | 169/207 | 80 | 635 | 636 | 0.3255 | 0.0278 | 0.2977 | 0.0000 |
| timing_slow | APR | 55/58 | 2 | 6688 | 6688 | -39.5978 | -4.6963 | -34.9015 | 0.0000 |
| timing_slow | PAID | 42/28 | 16 | 1072 | 683 | 11.8302 | -2.7813 | 14.6115 | 0.0000 |
| timing_slow | SMART | 169/252 | 70 | 651 | 634 | -3.5770 | -0.3817 | -3.1954 | 0.0000 |
