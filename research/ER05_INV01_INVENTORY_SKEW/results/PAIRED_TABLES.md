# ER05-INV-01 — Tabelle appaiate

Baseline = E3B-4 PRIMARY (skew 0); Skew = SKEW_030. Stessi dati, timing T1000, fee maker 0. Valori in USDT salvo indicazione; esplorativo, in-sample, una sola acquisizione.

## APR/USDT (primario)

| Misura | Baseline (skew 0) | Skew 0,30 |
|---|---|---|
| P&L totale | -25.44 | -46.19 |
| Realizzato / non realizzato | -3.60 / -21.84 | -13.79 / -32.40 |
| Max drawdown | 59.09 | 75.14 |
| Equity finale a mid | 974.56 | 953.81 |
| Esposizione residua a mid | 777.08 | 758.04 |
| Esposizione media a mid | 35.02 | 44.63 |
| Rapporto base medio / max | 0.036 / 0.900 | 0.046 / 0.900 |
| Decisioni con rapporto ≥ 0,85 | 89 | 144 |
| Decisioni per fascia (ENTRY/BALANCED/EXCESS) | 6747/287/163 | 6713/257/227 |
| Fill BUY / SELL | 46 / 9 | 62 / 19 |
| Primo fill dopo (s) | 6693 | 6615 |
| Notional scambiato | 1213.18 | 1621.30 |
| P&L per notional (bps) | -209.69 | -284.90 |
| Spread catturato (bps, media) | 50.66 | 46.69 |
| Markout 1 / 5 / 30 s (bps, media) | -39.61 / -37.83 / 14.04 | -34.58 / -40.09 / -11.48 |
| Movimento mid 5 s (bps) | -88.49 | -86.78 |
| Distanza mediana BID dal touch (bps) | 46.31 | 19.17 |
| Distanza mediana ASK dal touch (bps) | 53.98 | 46.65 |
| Copertura BID / ASK attiva | 0.820 / 0.049 | 0.862 / 0.052 |
| Cicli BUY→SELL→BUY / round trip FIFO | 2 / 14 | 5 / 40 |
| Permanenza mediana lotto (s) | 293 | 293 |
| PLACE / CANCEL inviati | 5604 / 5595 | 5239 / 5232 |
| Rifiuti maker | 5 | 5 |
| Risk (azioni) | {'ALLOW': 7019, 'HARD_STOP': 1, 'VETO_NEW_ORDERS': 177} | {'ALLOW': 7019, 'HARD_STOP': 1, 'VETO_NEW_ORDERS': 177} |
| Riserva media / disponibile minimo | 226.28 / 95.56 | 229.71 / 93.54 |
| Classificazione fill | {'AT_PRICE': 1, 'THROUGH': 54} | {'AT_PRICE': 1, 'THROUGH': 80} |
| Audit indipendente | PASS | PASS |

Prima divergenza: comandi a 5 s, contabilità a 6621 s; fill comuni (stesso trade, prezzo, quantità) 3 su 55 / 81.

| Fascia di inventario prima del fill | Fill baseline | Fill skew | Markout 5 s baseline (bps) | Markout 5 s skew (bps) |
|---|---:|---:|---:|---:|
| ENTRY | 9 | 17 | -6.19 | -61.37 |
| BALANCED | 34 | 34 | -58.12 | -61.45 |
| EXCESS | 12 | 30 | -27.17 | 2.00 |

| Fascia di inventario alla decisione | Distanza mediana BID dal touch, baseline / skew (bps) | Distanza mediana ASK, baseline / skew (bps) |
|---|---|---|
| ENTRY | 46.09 / 19.04 | 46.68 / 73.86 |
| BALANCED | 51.63 / 51.21 | 51.63 / 52.49 |
| EXCESS | 63.58 / 86.94 | 63.58 / 34.83 |

| Quarto di sessione | Δ equity baseline | Δ equity skew |
|---|---:|---:|
| Q1 | 0.00 | 0.00 |
| Q2 | 0.00 | 0.00 |
| Q3 | 0.00 | 0.00 |
| Q4 | -25.44 | -46.19 |

Criteri preregistrati: accumulo migliorato False, drawdown migliorato False, P&L non peggiore False, nessun nuovo fallimento True.

## PAID/USDT (primario)

| Misura | Baseline (skew 0) | Skew 0,30 |
|---|---|---|
| P&L totale | -19.07 | -25.77 |
| Realizzato / non realizzato | -13.93 / -5.14 | -12.73 / -13.04 |
| Max drawdown | 21.86 | 29.58 |
| Equity finale a mid | 980.93 | 974.23 |
| Esposizione residua a mid | 263.30 | 372.54 |
| Esposizione media a mid | 189.77 | 240.90 |
| Rapporto base medio / max | 0.192 / 0.304 | 0.244 / 0.392 |
| Decisioni con rapporto ≥ 0,85 | 0 | 0 |
| Decisioni per fascia (ENTRY/BALANCED/EXCESS) | 3169/4028/0 | 1987/5210/0 |
| Fill BUY / SELL | 25 / 17 | 34 / 15 |
| Primo fill dopo (s) | 678 | 678 |
| Notional scambiato | 923.94 | 911.44 |
| P&L per notional (bps) | -206.37 | -282.76 |
| Spread catturato (bps, media) | 70.66 | 58.92 |
| Markout 1 / 5 / 30 s (bps, media) | -47.77 / -70.21 / -99.77 | -58.31 / -81.90 / -112.91 |
| Movimento mid 5 s (bps) | -140.87 | -140.82 |
| Distanza mediana BID dal touch (bps) | 33.68 | 23.45 |
| Distanza mediana ASK dal touch (bps) | 30.87 | 39.63 |
| Copertura BID / ASK attiva | 0.752 / 0.541 | 0.778 / 0.646 |
| Cicli BUY→SELL→BUY / round trip FIFO | 3 / 34 | 2 / 34 |
| Permanenza mediana lotto (s) | 2865 | 4938 |
| PLACE / CANCEL inviati | 13657 / 13646 | 14177 / 14167 |
| Rifiuti maker | 6 | 6 |
| Risk (azioni) | {'ALLOW': 7196, 'HARD_STOP': 1} | {'ALLOW': 7196, 'HARD_STOP': 1} |
| Riserva media / disponibile minimo | 194.56 / 383.51 | 195.63 / 294.02 |
| Classificazione fill | {'THROUGH': 42} | {'THROUGH': 49} |
| Audit indipendente | PASS | PASS |

Prima divergenza: comandi a 5 s, contabilità a 684 s; fill comuni (stesso trade, prezzo, quantità) 4 su 42 / 49.

| Fascia di inventario prima del fill | Fill baseline | Fill skew | Markout 5 s baseline (bps) | Markout 5 s skew (bps) |
|---|---:|---:|---:|---:|
| ENTRY | 31 | 28 | -82.47 | -91.16 |
| BALANCED | 11 | 21 | 20.47 | -67.36 |
| EXCESS | 0 | 0 | n/d | n/d |

| Fascia di inventario alla decisione | Distanza mediana BID dal touch, baseline / skew (bps) | Distanza mediana ASK, baseline / skew (bps) |
|---|---|---|
| ENTRY | 40.03 / 21.70 | 24.69 / 71.61 |
| BALANCED | 32.08 / 24.78 | 32.08 / 38.37 |
| EXCESS | n/d / n/d | n/d / n/d |

| Quarto di sessione | Δ equity baseline | Δ equity skew |
|---|---:|---:|
| Q1 | -1.00 | -1.44 |
| Q2 | -6.21 | -7.68 |
| Q3 | -6.05 | -7.48 |
| Q4 | -5.81 | -9.17 |

Criteri preregistrati: accumulo migliorato False, drawdown migliorato False, P&L non peggiore False, nessun nuovo fallimento True.

## SMART/USDT (secondario)

| Misura | Baseline (skew 0) | Skew 0,30 |
|---|---|---|
| P&L totale | -3.95 | -4.17 |
| Realizzato / non realizzato | 0.11 / -4.06 | 0.16 / -4.33 |
| Max drawdown | 6.64 | 7.11 |
| Equity finale a mid | 996.05 | 995.83 |
| Esposizione residua a mid | 352.28 | 373.12 |
| Esposizione media a mid | 181.30 | 192.31 |
| Rapporto base medio / max | 0.182 / 0.376 | 0.193 / 0.397 |
| Decisioni con rapporto ≥ 0,85 | 0 | 0 |
| Decisioni per fascia (ENTRY/BALANCED/EXCESS) | 3786/3409/0 | 3786/3409/0 |
| Fill BUY / SELL | 102 / 67 | 116 / 72 |
| Primo fill dopo (s) | 646 | 629 |
| Notional scambiato | 933.77 | 978.68 |
| P&L per notional (bps) | -42.32 | -42.57 |
| Spread catturato (bps, media) | 3.83 | 3.89 |
| Markout 1 / 5 / 30 s (bps, media) | -17.51 / -16.30 / -6.27 | -18.84 / -15.99 / -7.23 |
| Movimento mid 5 s (bps) | -20.13 | -19.88 |
| Distanza mediana BID dal touch (bps) | 20.22 | 15.70 |
| Distanza mediana ASK dal touch (bps) | 18.11 | 22.56 |
| Copertura BID / ASK attiva | 0.745 / 0.572 | 0.748 / 0.576 |
| Cicli BUY→SELL→BUY / round trip FIFO | 11 / 132 | 12 / 137 |
| Permanenza mediana lotto (s) | 298 | 158 |
| PLACE / CANCEL inviati | 12015 / 11780 | 12049 / 11805 |
| Rifiuti maker | 222 | 231 |
| Risk (azioni) | {'ALLOW': 6685, 'HARD_STOP': 1, 'VETO_NEW_ORDERS': 509} | {'ALLOW': 6686, 'HARD_STOP': 1, 'VETO_NEW_ORDERS': 508} |
| Riserva media / disponibile minimo | 187.58 / 323.23 | 186.82 / 302.17 |
| Classificazione fill | {'AT_PRICE': 11, 'THROUGH': 158} | {'AT_PRICE': 16, 'THROUGH': 172} |
| Audit indipendente | PASS | PASS |

Prima divergenza: comandi a 7 s, contabilità a 635 s; fill comuni (stesso trade, prezzo, quantità) 90 su 169 / 188.

| Fascia di inventario prima del fill | Fill baseline | Fill skew | Markout 5 s baseline (bps) | Markout 5 s skew (bps) |
|---|---:|---:|---:|---:|
| ENTRY | 163 | 182 | -16.53 | -15.20 |
| BALANCED | 6 | 6 | -15.25 | -20.11 |
| EXCESS | 0 | 0 | n/d | n/d |

| Fascia di inventario alla decisione | Distanza mediana BID dal touch, baseline / skew (bps) | Distanza mediana ASK, baseline / skew (bps) |
|---|---|---|
| ENTRY | 9.08 / 4.53 | 6.69 / 8.96 |
| BALANCED | 27.11 / 24.74 | 27.11 / 31.62 |
| EXCESS | n/d / n/d | n/d / n/d |

| Quarto di sessione | Δ equity baseline | Δ equity skew |
|---|---:|---:|
| Q1 | 0.33 | 0.32 |
| Q2 | 0.02 | 0.04 |
| Q3 | -4.02 | -4.22 |
| Q4 | -0.28 | -0.29 |

Criteri preregistrati: accumulo migliorato False, drawdown migliorato False, P&L non peggiore False, nessun nuovo fallimento True.

**Esito preregistrato: NOT_PROMISING.**
