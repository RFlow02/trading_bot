# ER05-C — Traccia cronologica del replay stateful ETH/USDT

Generata da `TRACE.json`. Tempi: `t+` = secondi dalla prima decisione possibile; orari UTC; decisione = tempo locale proiettato dalla qualification originale; eventi Paper in tempo exchange.

- Input verificati: True; seed REST legato alla catena depth: True (lastUpdateId 63514983816, primo APPLIED {'seq': 84, 'from_version': 63514983790, 'to_version': 63514983817})
- Eventi verificati da `captured_events`: 107397 (1345 trade accettati); esclusi {'trades_not_accepted_by_driver': 0, 'depth_frames_SUPERSEDED_BY_SNAPSHOT_VALIDATING': 39, 'book_ticker_frames_not_a_paper_source': 3525, 'depth_frames_APPLIED_VALIDATING': 1}
- Clock: D14B6_CONDITIONAL_EXPERIMENT_NO_EXECUTION, local_drift_ppm 100; frontiera iniziale 18:06:45.585; eventi pre-sessione 14
- Latenza base {'place_arrival_ms': 10, 'place_ack_ms': 20, 'cancel_arrival_ms': 30, 'cancel_effective_ms': 60}; cadenza 1000 ms; P 1000 ms

### t+00001.0s · ciclo 1 · decisione locale 18:06:47.859 UTC
- Frontiera Paper exchange 18:06:45.585 → 18:06:46.584; compensazione 2442 ms; ammessi 3 trade, 0 livelli, 0 top; differiti 484; non ancora disponibili 106896
- Mercato visto a D: bid 2541.03 (0.07478) / ask 2541.04 (4.10556), pubblicato 18:06:47.600, età 27 ms
- Quote Engine (quote_generated): BID 2541.02, 2541.01, 2541.0 | ASK nessuno
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 3
  - PLACE BID 2541.0 × 0.03935 `er05c-00000001`
  - PLACE BID 2541.01 × 0.03935 `er05c-00000002`
  - PLACE BID 2541.02 × 0.03935 `er05c-00000003`
- Saldi: USDT 1000 · ETH 0 · costo medio — · P&L realizzato 0 · fee 0 · equity@mid 1000; disponibile USDT 699.7338 / ETH 0; ordini attivi 3

### t+00003.0s · ciclo 3 · decisione locale 18:06:49.859 UTC
- Frontiera Paper exchange 18:06:47.584 → 18:06:48.584; compensazione 2443 ms; ammessi 9 trade, 629 livelli, 10 top; differiti 382; non ancora disponibili 105912
- Mercato visto a D: bid 2540.87 (0.07478) / ask 2540.89 (84.80483), pubblicato 18:06:49.600, età 17 ms
- Quote Engine (quote_generated): BID 2540.86, 2540.84, 2540.82 | ASK nessuno
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 3
  - Paper 18:06:48.037: PLACE_ARRIVAL `er05c-00000001` BID 2541.0 (top Paper 2540.84/2540.95) **ARRIVO INCROCIATO**
  - Paper 18:06:48.037: PLACE_ARRIVAL `er05c-00000002` BID 2541.01 (top Paper 2540.84/2540.95) **ARRIVO INCROCIATO**
  - Paper 18:06:48.037: PLACE_ARRIVAL `er05c-00000003` BID 2541.02 (top Paper 2540.84/2540.95) **ARRIVO INCROCIATO**
  - Paper 18:06:48.047: ORDER_ACK `er05c-00000001`
  - Paper 18:06:48.047: ORDER_ACK `er05c-00000002`
  - Paper 18:06:48.047: ORDER_ACK `er05c-00000003`
  - Risposta ORDER_REJECTED `er05c-00000001` (post_only_would_cross)
  - Risposta ORDER_REJECTED `er05c-00000002` (post_only_would_cross)
  - Risposta ORDER_REJECTED `er05c-00000003` (post_only_would_cross)
- Saldi: USDT 1000 · ETH 0 · costo medio — · P&L realizzato 0 · fee 0 · equity@mid 1000; disponibile USDT 1000 / ETH 0; ordini attivi 0

### t+00004.0s · ciclo 4 · decisione locale 18:06:50.859 UTC
- Frontiera Paper exchange 18:06:48.584 → 18:06:49.584; compensazione 2443 ms; ammessi 6 trade, 341 livelli, 10 top; differiti 330; non ancora disponibili 105607
- Mercato visto a D: bid 2540.87 (0.07478) / ask 2540.88 (81.91651), pubblicato 18:06:50.600, età 26 ms
- Risk: VETO_NEW_ORDERS (REJECT_BURST), latch NORMAL
- OMS: PLACE 3
- Saldi: USDT 1000 · ETH 0 · costo medio — · P&L realizzato 0 · fee 0 · equity@mid 1000; disponibile USDT 1000 / ETH 0; ordini attivi 0

### t+00009.0s · ciclo 9 · decisione locale 18:06:55.859 UTC
- Frontiera Paper exchange 18:06:53.584 → 18:06:54.584; compensazione 2444 ms; ammessi 4 trade, 238 livelli, 10 top; differiti 591; non ancora disponibili 103388
- Mercato visto a D: bid 2541.56 (2.45064) / ask 2541.63 (4.10556), pubblicato 18:06:55.600, età 28 ms
- Quote Engine (quote_generated): BID 2541.52, 2541.45, 2541.38 | ASK nessuno
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 3
  - PLACE BID 2541.38 × 0.03934 `er05c-00000004`
  - PLACE BID 2541.45 × 0.03934 `er05c-00000005`
  - PLACE BID 2541.52 × 0.03934 `er05c-00000006`
- Saldi: USDT 1000 · ETH 0 · costo medio — · P&L realizzato 0 · fee 0 · equity@mid 1000; disponibile USDT 699.7581 / ETH 0; ordini attivi 3

### t+00011.0s · ciclo 11 · decisione locale 18:06:57.859 UTC
- Frontiera Paper exchange 18:06:55.584 → 18:06:56.583; compensazione 2444 ms; ammessi 4 trade, 555 livelli, 10 top; differiti 355; non ancora disponibili 102678
- Mercato visto a D: bid 2541.5 (0.07478) / ask 2541.51 (4.10556), pubblicato 18:06:57.600, età 27 ms
- Quote Engine (quote_generated): BID 2541.49, 2541.48, 2541.47 | ASK nessuno
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 3
  - Paper 18:06:56.038: PLACE_ARRIVAL `er05c-00000004` BID 2541.38 (top Paper 2541.56/2541.57)
  - Paper 18:06:56.038: PLACE_ARRIVAL `er05c-00000005` BID 2541.45 (top Paper 2541.56/2541.57)
  - Paper 18:06:56.038: PLACE_ARRIVAL `er05c-00000006` BID 2541.52 (top Paper 2541.56/2541.57)
  - Paper 18:06:56.048: ORDER_ACK `er05c-00000004`
  - Paper 18:06:56.048: ORDER_ACK `er05c-00000005`
  - Paper 18:06:56.048: ORDER_ACK `er05c-00000006`
- Saldi: USDT 1000 · ETH 0 · costo medio — · P&L realizzato 0 · fee 0 · equity@mid 1000; disponibile USDT 699.7581 / ETH 0; ordini attivi 3

### t+00012.0s · ciclo 12 · decisione locale 18:06:58.859 UTC
- Frontiera Paper exchange 18:06:56.583 → 18:06:57.583; compensazione 2445 ms; ammessi 6 trade, 300 livelli, 10 top; differiti 708; non ancora disponibili 102009
- Mercato visto a D: bid 2541.37 (2.45064) / ask 2541.59 (7.50556), pubblicato 18:06:58.600, età 27 ms
- Quote Engine (quote_generated): BID 2541.26, 2541.04, 2540.82 | ASK nessuno
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 3
  - CANCEL BID 2541.38 × 0.03934 `er05c-00000004`
  - CANCEL BID 2541.45 × 0.03934 `er05c-00000005`
  - CANCEL BID 2541.52 × 0.03934 `er05c-00000006`
  - **FILL** BID 0.00791 @ 2541.52 `er05c-00000006` fill `paper:er05c:fill-00000001` causa THROUGH
  - **FILL** BID 0.03143 @ 2541.52 `er05c-00000006` fill `paper:er05c:fill-00000002` causa THROUGH
- Saldi: USDT 899.9166 · ETH 0.03934 · costo medio 2544.0615 · P&L realizzato 0 · fee 0.1 · equity@mid 999.8984; disponibile USDT 699.7581 / ETH 0.03934; ordini attivi 2

### t+00013.0s · ciclo 13 · decisione locale 18:06:59.859 UTC
- Frontiera Paper exchange 18:06:57.583 → 18:06:58.583; compensazione 2445 ms; ammessi 2 trade, 586 livelli, 10 top; differiti 554; non ancora disponibili 101565
- Mercato visto a D: bid 2541.46 (0.04978) / ask 2541.55 (4.10556), pubblicato 18:06:59.600, età 27 ms
- Quote Engine (quote_generated): BID 2541.41, 2541.32, 2541.23 | ASK 2541.6, 2541.69, 2541.78
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 4, REPLACE 2
  - PLACE ASK 2541.6 × 0.01311 `er05c-00000007`
  - PLACE ASK 2541.69 × 0.01311 `er05c-00000008`
  - PLACE ASK 2541.78 × 0.01311 `er05c-00000009`
  - PLACE BID 2541.41 × 0.03934 `er05c-00000010`
- Saldi: USDT 899.9166 · ETH 0.03934 · costo medio 2544.0615 · P&L realizzato 0 · fee 0.1 · equity@mid 999.8994; disponibile USDT 599.6791 / ETH 0.00001; ordini attivi 6

### t+00014.0s · ciclo 14 · decisione locale 18:07:00.859 UTC
- Frontiera Paper exchange 18:06:58.583 → 18:06:59.583; compensazione 2445 ms; ammessi 18 trade, 498 livelli, 10 top; differiti 408; non ancora disponibili 101185
- Mercato visto a D: bid 2541.46 (0.04978) / ask 2541.54 (0.04769), pubblicato 18:07:00.600, età 26 ms
- Quote Engine (quote_generated): BID 2541.42, 2541.34, 2541.26 | ASK 2541.58, 2541.66, 2541.74
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 6
  - Paper 18:06:59.058: CANCEL_ARRIVAL `er05c-00000004`
  - Paper 18:06:59.058: CANCEL_ARRIVAL `er05c-00000005`
  - Paper 18:06:59.058: CANCEL_ARRIVAL `er05c-00000006`
  - Paper 18:06:59.088: CANCEL_EFFECTIVE `er05c-00000004`
  - Paper 18:06:59.088: CANCEL_EFFECTIVE `er05c-00000005`
  - Paper 18:06:59.088: CANCEL_EFFECTIVE `er05c-00000006`
  - Risposta CANCEL_CONFIRMED `er05c-00000004`
  - Risposta CANCEL_CONFIRMED `er05c-00000005`
  - Risposta CANCEL_REJECTED `er05c-00000006` (order_already_filled)
- Saldi: USDT 899.9166 · ETH 0.03934 · costo medio 2544.0615 · P&L realizzato 0 · fee 0.1 · equity@mid 999.8992; disponibile USDT 799.8376 / ETH 0.00001; ordini attivi 4

### t+00015.0s · ciclo 15 · decisione locale 18:07:01.859 UTC
- Frontiera Paper exchange 18:06:59.583 → 18:07:00.583; compensazione 2446 ms; ammessi 2 trade, 340 livelli, 10 top; differiti 357; non ancora disponibili 100884
- Mercato visto a D: bid 2541.46 (0.04978) / ask 2541.51 (0.02802), pubblicato 18:07:01.600, età 27 ms
- Quote Engine (quote_generated): BID 2541.43, 2541.38, 2541.33 | ASK 2541.54, 2541.59, 2541.64
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 2, REPLACE 4
  - PLACE BID 2541.38 × 0.03934 `er05c-00000011`
  - PLACE BID 2541.43 × 0.03934 `er05c-00000012`
  - Paper 18:07:00.038: PLACE_ARRIVAL `er05c-00000007` ASK 2541.6 (top Paper 2541.46/2541.55)
  - Paper 18:07:00.038: PLACE_ARRIVAL `er05c-00000008` ASK 2541.69 (top Paper 2541.46/2541.55)
  - Paper 18:07:00.038: PLACE_ARRIVAL `er05c-00000009` ASK 2541.78 (top Paper 2541.46/2541.55)
  - Paper 18:07:00.038: PLACE_ARRIVAL `er05c-00000010` BID 2541.41 (top Paper 2541.46/2541.55)
  - Paper 18:07:00.048: ORDER_ACK `er05c-00000007`
  - Paper 18:07:00.048: ORDER_ACK `er05c-00000008`
  - Paper 18:07:00.048: ORDER_ACK `er05c-00000009`
  - Paper 18:07:00.048: ORDER_ACK `er05c-00000010`
- Saldi: USDT 899.9166 · ETH 0.03934 · costo medio 2544.0615 · P&L realizzato 0 · fee 0.1 · equity@mid 999.8986; disponibile USDT 599.6799 / ETH 0.00001; ordini attivi 6

### t+00016.0s · ciclo 16 · decisione locale 18:07:02.859 UTC
- Frontiera Paper exchange 18:07:00.583 → 18:07:01.583; compensazione 2446 ms; ammessi 3 trade, 308 livelli, 10 top; differiti 449; non ancora disponibili 100471
- Mercato visto a D: bid 2541.36 (7.94053) / ask 2541.42 (0.02802), pubblicato 18:07:02.600, età 26 ms
- Quote Engine (quote_generated): BID 2541.33, 2541.27, 2541.21 | ASK 2541.45, 2541.51, 2541.57
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 6
  - CANCEL ASK 2541.6 × 0.01311 `er05c-00000007`
  - CANCEL ASK 2541.69 × 0.01311 `er05c-00000008`
  - CANCEL ASK 2541.78 × 0.01311 `er05c-00000009`
  - CANCEL BID 2541.41 × 0.03934 `er05c-00000010`
- Saldi: USDT 899.9166 · ETH 0.03934 · costo medio 2544.0615 · P&L realizzato 0 · fee 0.1 · equity@mid 999.8949; disponibile USDT 599.6799 / ETH 0.00001; ordini attivi 6

### t+00017.0s · ciclo 17 · decisione locale 18:07:03.859 UTC
- Frontiera Paper exchange 18:07:01.583 → 18:07:02.583; compensazione 2446 ms; ammessi 7 trade, 409 livelli, 10 top; differiti 455; non ancora disponibili 100039
- Mercato visto a D: bid 2541.47 (6.5562) / ask 2541.48 (0.03586), pubblicato 18:07:03.600, età 27 ms
- Quote Engine (quote_generated): BID 2541.46, 2541.45, 2541.44 | ASK 2541.49, 2541.5, 2541.51
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 6
  - Paper 18:07:02.039: PLACE_ARRIVAL `er05c-00000011` BID 2541.38 (top Paper 2541.36/2541.44)
  - Paper 18:07:02.039: PLACE_ARRIVAL `er05c-00000012` BID 2541.43 (top Paper 2541.36/2541.44)
  - Paper 18:07:02.049: ORDER_ACK `er05c-00000011`
  - Paper 18:07:02.049: ORDER_ACK `er05c-00000012`
- Saldi: USDT 899.9166 · ETH 0.03934 · costo medio 2544.0615 · P&L realizzato 0 · fee 0.1 · equity@mid 999.8982; disponibile USDT 599.6799 / ETH 0.00001; ordini attivi 6

### t+00018.0s · ciclo 18 · decisione locale 18:07:04.859 UTC
- Frontiera Paper exchange 18:07:02.583 → 18:07:03.583; compensazione 2446 ms; ammessi 3 trade, 393 livelli, 10 top; differiti 297; non ancora disponibili 99791
- Mercato visto a D: bid 2541.47 (6.5562) / ask 2541.48 (54.20441), pubblicato 18:07:04.601, età 26 ms
- Quote Engine (quote_generated): BID 2541.46, 2541.45, 2541.44 | ASK 2541.49, 2541.5, 2541.51
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 6
  - CANCEL BID 2541.38 × 0.03934 `er05c-00000011`
  - CANCEL BID 2541.43 × 0.03934 `er05c-00000012`
  - Paper 18:07:03.059: CANCEL_ARRIVAL `er05c-00000007`
  - Paper 18:07:03.059: CANCEL_ARRIVAL `er05c-00000008`
  - Paper 18:07:03.059: CANCEL_ARRIVAL `er05c-00000009`
  - Paper 18:07:03.059: CANCEL_ARRIVAL `er05c-00000010`
  - Paper 18:07:03.089: CANCEL_EFFECTIVE `er05c-00000007`
  - Paper 18:07:03.089: CANCEL_EFFECTIVE `er05c-00000008`
  - Paper 18:07:03.089: CANCEL_EFFECTIVE `er05c-00000009`
  - Paper 18:07:03.089: CANCEL_EFFECTIVE `er05c-00000010`
  - **FILL** BID 0.03934 @ 2541.43 `er05c-00000012` fill `paper:er05c:fill-00000003` causa THROUGH
  - **FILL** BID 0.00304 @ 2541.41 `er05c-00000010` fill `paper:er05c:fill-00000004` causa THROUGH
  - **FILL** BID 0.01033 @ 2541.41 `er05c-00000010` fill `paper:er05c:fill-00000005` causa THROUGH
  - **FILL** BID 0.02597 @ 2541.41 `er05c-00000010` fill `paper:er05c:fill-00000006` causa THROUGH
  - Risposta CANCEL_CONFIRMED `er05c-00000007`
  - Risposta CANCEL_CONFIRMED `er05c-00000008`
  - Risposta CANCEL_CONFIRMED `er05c-00000009`
  - Risposta CANCEL_REJECTED `er05c-00000010` (order_already_filled)
- Saldi: USDT 699.7577 · ETH 0.11802 · costo medio 2543.9948 · P&L realizzato 0 · fee 0.2999 · equity@mid 999.7026; disponibile USDT 599.6799 / ETH 0.11802; ordini attivi 1

### t+00019.0s · ciclo 19 · decisione locale 18:07:05.859 UTC
- Frontiera Paper exchange 18:07:03.583 → 18:07:04.583; compensazione 2446 ms; ammessi 6 trade, 245 livelli, 10 top; differiti 309; non ancora disponibili 99518
- Mercato visto a D: bid 2541.47 (6.5562) / ask 2541.48 (54.20441), pubblicato 18:07:05.600, età 27 ms
- Quote Engine (quote_generated): BID 2541.46, 2541.45, 2541.44 | ASK 2541.49, 2541.5, 2541.51
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 5, REPLACE 1
  - PLACE ASK 2541.49 × 0.03933 `er05c-00000013`
  - PLACE ASK 2541.5 × 0.03933 `er05c-00000014`
  - PLACE ASK 2541.51 × 0.03933 `er05c-00000015`
  - PLACE BID 2541.45 × 0.03934 `er05c-00000016`
  - PLACE BID 2541.46 × 0.03934 `er05c-00000017`
- Saldi: USDT 699.7577 · ETH 0.11802 · costo medio 2543.9948 · P&L realizzato 0 · fee 0.2999 · equity@mid 999.7026; disponibile USDT 399.5182 / ETH 0.00003; ordini attivi 6

### t+00020.0s · ciclo 20 · decisione locale 18:07:06.859 UTC
- Frontiera Paper exchange 18:07:04.583 → 18:07:05.583; compensazione 2446 ms; ammessi 3 trade, 271 livelli, 10 top; differiti 263; non ancora disponibili 99280
- Mercato visto a D: bid 2541.47 (6.5562) / ask 2541.48 (54.20441), pubblicato 18:07:06.600, età 25 ms
- Quote Engine (quote_generated): BID 2541.46, 2541.45, 2541.44 | ASK 2541.49, 2541.5, 2541.51
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 5, REPLACE 1
  - Paper 18:07:05.059: CANCEL_ARRIVAL `er05c-00000011`
  - Paper 18:07:05.059: CANCEL_ARRIVAL `er05c-00000012`
  - Paper 18:07:05.089: CANCEL_EFFECTIVE `er05c-00000011`
  - Paper 18:07:05.089: CANCEL_EFFECTIVE `er05c-00000012`
  - Risposta CANCEL_CONFIRMED `er05c-00000011`
  - Risposta CANCEL_REJECTED `er05c-00000012` (order_already_filled)
- Saldi: USDT 699.7577 · ETH 0.11802 · costo medio 2543.9948 · P&L realizzato 0 · fee 0.2999 · equity@mid 999.7026; disponibile USDT 499.5961 / ETH 0.00003; ordini attivi 5

### t+00021.0s · ciclo 21 · decisione locale 18:07:07.859 UTC
- Frontiera Paper exchange 18:07:05.583 → 18:07:06.582; compensazione 2446 ms; ammessi 3 trade, 235 livelli, 10 top; differiti 405; non ancora disponibili 98890
- Mercato visto a D: bid 2541.46 (2.45064) / ask 2541.47 (64.5593), pubblicato 18:07:07.600, età 27 ms
- Quote Engine (quote_generated): BID 2541.45, 2541.44, 2541.43 | ASK 2541.48, 2541.49, 2541.5
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 3, PLACE 1, REPLACE 2
  - PLACE BID 2541.44 × 0.03934 `er05c-00000018`
  - Paper 18:07:06.039: PLACE_ARRIVAL `er05c-00000013` ASK 2541.49 (top Paper 2541.47/2541.48)
  - Paper 18:07:06.039: PLACE_ARRIVAL `er05c-00000014` ASK 2541.5 (top Paper 2541.47/2541.48)
  - Paper 18:07:06.039: PLACE_ARRIVAL `er05c-00000015` ASK 2541.51 (top Paper 2541.47/2541.48)
  - Paper 18:07:06.039: PLACE_ARRIVAL `er05c-00000016` BID 2541.45 (top Paper 2541.47/2541.48)
  - Paper 18:07:06.039: PLACE_ARRIVAL `er05c-00000017` BID 2541.46 (top Paper 2541.47/2541.48)
  - Paper 18:07:06.049: ORDER_ACK `er05c-00000013`
  - Paper 18:07:06.049: ORDER_ACK `er05c-00000014`
  - Paper 18:07:06.049: ORDER_ACK `er05c-00000015`
  - Paper 18:07:06.049: ORDER_ACK `er05c-00000016`
  - Paper 18:07:06.049: ORDER_ACK `er05c-00000017`
- Saldi: USDT 699.7577 · ETH 0.11802 · costo medio 2543.9948 · P&L realizzato 0 · fee 0.2999 · equity@mid 999.7014; disponibile USDT 399.5159 / ETH 0.00003; ordini attivi 6

### t+00022.0s · ciclo 22 · decisione locale 18:07:08.859 UTC
- Frontiera Paper exchange 18:07:06.582 → 18:07:07.582; compensazione 2447 ms; ammessi 4 trade, 364 livelli, 10 top; differiti 247; non ancora disponibili 98670
- Mercato visto a D: bid 2541.46 (2.45064) / ask 2541.47 (64.5593), pubblicato 18:07:08.600, età 27 ms
- Quote Engine (quote_generated): BID 2541.45, 2541.44, 2541.43 | ASK 2541.48, 2541.49, 2541.5
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, REPLACE 2
  - CANCEL ASK 2541.51 × 0.03933 `er05c-00000015`
  - CANCEL BID 2541.46 × 0.03934 `er05c-00000017`
- Saldi: USDT 699.7577 · ETH 0.11802 · costo medio 2543.9948 · P&L realizzato 0 · fee 0.2999 · equity@mid 999.7014; disponibile USDT 399.5159 / ETH 0.00003; ordini attivi 6

### t+00023.0s · ciclo 23 · decisione locale 18:07:09.859 UTC
- Frontiera Paper exchange 18:07:07.582 → 18:07:08.582; compensazione 2447 ms; ammessi 3 trade, 215 livelli, 10 top; differiti 281; non ancora disponibili 98408
- Mercato visto a D: bid 2541.46 (9.3562) / ask 2541.47 (6.7366), pubblicato 18:07:09.600, età 26 ms
- Quote Engine (quote_generated): BID 2541.45, 2541.44, 2541.43 | ASK 2541.48, 2541.49, 2541.5
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, REPLACE 2
  - Paper 18:07:08.039: PLACE_ARRIVAL `er05c-00000018` BID 2541.44 (top Paper 2541.46/2541.47)
  - Paper 18:07:08.049: ORDER_ACK `er05c-00000018`
  - **FILL** BID 0.02949 @ 2541.46 `er05c-00000017` fill `paper:er05c:fill-00000007` causa AT_PRICE
  - **FILL** BID 0.00985 @ 2541.46 `er05c-00000017` fill `paper:er05c:fill-00000008` causa AT_PRICE
- Saldi: USDT 599.6767 · ETH 0.15736 · costo medio 2543.9965 · P&L realizzato 0 · fee 0.3999 · equity@mid 999.6017; disponibile USDT 399.5159 / ETH 0.03937; ordini attivi 5

### t+00024.0s · ciclo 24 · decisione locale 18:07:10.859 UTC
- Frontiera Paper exchange 18:07:08.582 → 18:07:09.582; compensazione 2447 ms; ammessi 3 trade, 232 livelli, 10 top; differiti 352; non ancora disponibili 98092
- Mercato visto a D: bid 2541.46 (9.3562) / ask 2541.47 (1.15609), pubblicato 18:07:10.600, età 27 ms
- Quote Engine (quote_generated): BID 2541.45, 2541.44, 2541.43 | ASK 2541.48, 2541.49, 2541.5
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 2, PLACE 1, REPLACE 3
  - CANCEL ASK 2541.49 × 0.03933 `er05c-00000013`
  - CANCEL ASK 2541.5 × 0.03933 `er05c-00000014`
  - PLACE BID 2541.43 × 0.03934 `er05c-00000019`
  - Paper 18:07:09.059: CANCEL_ARRIVAL `er05c-00000015`
  - Paper 18:07:09.059: CANCEL_ARRIVAL `er05c-00000017`
  - Paper 18:07:09.089: CANCEL_EFFECTIVE `er05c-00000015`
  - Paper 18:07:09.089: CANCEL_EFFECTIVE `er05c-00000017`
  - Risposta CANCEL_CONFIRMED `er05c-00000015`
  - Risposta CANCEL_REJECTED `er05c-00000017` (order_already_filled)
- Saldi: USDT 599.6767 · ETH 0.15736 · costo medio 2543.9965 · P&L realizzato 0 · fee 0.3999 · equity@mid 999.6017; disponibile USDT 299.436 / ETH 0.0787; ordini attivi 5

### t+00025.0s · ciclo 25 · decisione locale 18:07:11.859 UTC
- Frontiera Paper exchange 18:07:09.582 → 18:07:10.582; compensazione 2448 ms; ammessi 3 trade, 300 livelli, 10 top; differiti 244; non ancora disponibili 97887
- Mercato visto a D: bid 2541.46 (9.3562) / ask 2541.47 (6.22596), pubblicato 18:07:11.600, età 27 ms
- Quote Engine (quote_generated): BID 2541.45, 2541.44, 2541.43 | ASK 2541.48, 2541.49, 2541.5
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 3, PLACE 1, REPLACE 2
  - PLACE ASK 2541.5 × 0.03934 `er05c-00000020`
- Saldi: USDT 599.6767 · ETH 0.15736 · costo medio 2543.9965 · P&L realizzato 0 · fee 0.3999 · equity@mid 999.6017; disponibile USDT 299.436 / ETH 0.03936; ordini attivi 6

### t+00026.0s · ciclo 26 · decisione locale 18:07:12.859 UTC
- Frontiera Paper exchange 18:07:10.582 → 18:07:11.582; compensazione 2448 ms; ammessi 4 trade, 212 livelli, 10 top; differiti 526; non ancora disponibili 97379
- Mercato visto a D: bid 2541.76 (2.45064) / ask 2541.77 (27.69481), pubblicato 18:07:12.600, età 27 ms
- Quote Engine (quote_generated): BID 2541.75, 2541.74, 2541.73 | ASK 2541.78, 2541.79, 2541.8
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 6
  - CANCEL BID 2541.44 × 0.03934 `er05c-00000018`
  - CANCEL BID 2541.45 × 0.03934 `er05c-00000016`
  - Paper 18:07:11.039: PLACE_ARRIVAL `er05c-00000019` BID 2541.43 (top Paper 2541.46/2541.47)
  - Paper 18:07:11.049: ORDER_ACK `er05c-00000019`
  - Paper 18:07:11.059: CANCEL_ARRIVAL `er05c-00000013`
  - Paper 18:07:11.059: CANCEL_ARRIVAL `er05c-00000014`
  - Paper 18:07:11.089: CANCEL_EFFECTIVE `er05c-00000013`
  - Paper 18:07:11.089: CANCEL_EFFECTIVE `er05c-00000014`
  - Risposta CANCEL_CONFIRMED `er05c-00000013`
  - Risposta CANCEL_CONFIRMED `er05c-00000014`
- Saldi: USDT 599.6767 · ETH 0.15736 · costo medio 2543.9965 · P&L realizzato 0 · fee 0.3999 · equity@mid 999.6489; disponibile USDT 299.436 / ETH 0.11802; ordini attivi 4

### t+00027.0s · ciclo 27 · decisione locale 18:07:13.859 UTC
- Frontiera Paper exchange 18:07:11.582 → 18:07:12.582; compensazione 2448 ms; ammessi 7 trade, 481 livelli, 10 top; differiti 267; non ancora disponibili 97140
- Mercato visto a D: bid 2541.76 (2.45064) / ask 2541.77 (27.69481), pubblicato 18:07:13.600, età 27 ms
- Quote Engine (quote_generated): BID 2541.75, 2541.74, 2541.73 | ASK 2541.78, 2541.79, 2541.8
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 2, REPLACE 4
  - CANCEL BID 2541.43 × 0.03934 `er05c-00000019`
  - PLACE ASK 2541.79 × 0.03934 `er05c-00000021`
  - PLACE ASK 2541.8 × 0.03934 `er05c-00000022`
  - Paper 18:07:12.040: PLACE_ARRIVAL `er05c-00000020` ASK 2541.5 (top Paper 2541.46/2541.47)
  - Paper 18:07:12.050: ORDER_ACK `er05c-00000020`
- Saldi: USDT 599.6767 · ETH 0.15736 · costo medio 2543.9965 · P&L realizzato 0 · fee 0.3999 · equity@mid 999.6489; disponibile USDT 299.436 / ETH 0.03934; ordini attivi 6

### t+00028.0s · ciclo 28 · decisione locale 18:07:14.859 UTC
- Frontiera Paper exchange 18:07:12.582 → 18:07:13.582; compensazione 2448 ms; ammessi 4 trade, 215 livelli, 10 top; differiti 360; non ancora disponibili 96818
- Mercato visto a D: bid 2541.76 (6.5562) / ask 2541.77 (1.3124), pubblicato 18:07:14.600, età 26 ms
- Quote Engine (quote_generated): BID 2541.75, 2541.74, 2541.73 | ASK 2541.78, 2541.79, 2541.8
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 2, REPLACE 4
  - CANCEL ASK 2541.5 × 0.03934 `er05c-00000020`
  - Paper 18:07:13.060: CANCEL_ARRIVAL `er05c-00000018`
  - Paper 18:07:13.060: CANCEL_ARRIVAL `er05c-00000016`
  - Paper 18:07:13.090: CANCEL_EFFECTIVE `er05c-00000018`
  - Paper 18:07:13.090: CANCEL_EFFECTIVE `er05c-00000016`
  - **FILL** ASK 0.0259 @ 2541.5 `er05c-00000020` fill `paper:er05c:fill-00000009` causa THROUGH
  - **FILL** ASK 0.01344 @ 2541.5 `er05c-00000020` fill `paper:er05c:fill-00000010` causa THROUGH
  - Risposta CANCEL_CONFIRMED `er05c-00000018`
  - Risposta CANCEL_CONFIRMED `er05c-00000016`
- Saldi: USDT 699.5593 · ETH 0.11802 · costo medio 2543.9965 · P&L realizzato -0.1982 · fee 0.4999 · equity@mid 999.5385; disponibile USDT 599.4795 / ETH 0.03934; ordini attivi 3

### t+00029.0s · ciclo 29 · decisione locale 18:07:15.859 UTC
- Frontiera Paper exchange 18:07:13.582 → 18:07:14.582; compensazione 2448 ms; ammessi 4 trade, 328 livelli, 10 top; differiti 290; non ancora disponibili 96546
- Mercato visto a D: bid 2541.76 (2.45064) / ask 2541.77 (24.21302), pubblicato 18:07:15.600, età 27 ms
- Quote Engine (quote_generated): BID 2541.75, 2541.74, 2541.73 | ASK 2541.78, 2541.79, 2541.8
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 3, REPLACE 3
  - PLACE ASK 2541.8 × 0.03933 `er05c-00000023`
  - PLACE BID 2541.74 × 0.03934 `er05c-00000024`
  - PLACE BID 2541.75 × 0.03934 `er05c-00000025`
  - Paper 18:07:14.040: PLACE_ARRIVAL `er05c-00000021` ASK 2541.79 (top Paper 2541.76/2541.77)
  - Paper 18:07:14.040: PLACE_ARRIVAL `er05c-00000022` ASK 2541.8 (top Paper 2541.76/2541.77)
  - Paper 18:07:14.050: ORDER_ACK `er05c-00000021`
  - Paper 18:07:14.050: ORDER_ACK `er05c-00000022`
  - Paper 18:07:14.060: CANCEL_ARRIVAL `er05c-00000019`
  - Paper 18:07:14.090: CANCEL_EFFECTIVE `er05c-00000019`
  - Risposta CANCEL_CONFIRMED `er05c-00000019`
- Saldi: USDT 699.5593 · ETH 0.11802 · costo medio 2543.9965 · P&L realizzato -0.1982 · fee 0.4999 · equity@mid 999.5385; disponibile USDT 499.3749 / ETH 0.00001; ordini attivi 5

### t+00030.0s · ciclo 30 · decisione locale 18:07:16.859 UTC
- Frontiera Paper exchange 18:07:14.582 → 18:07:15.582; compensazione 2448 ms; ammessi 3 trade, 274 livelli, 10 top; differiti 252; non ancora disponibili 96297
- Mercato visto a D: bid 2541.76 (2.45064) / ask 2541.77 (24.21302), pubblicato 18:07:16.600, età 23 ms
- Quote Engine (quote_generated): BID 2541.75, 2541.74, 2541.73 | ASK 2541.78, 2541.79, 2541.8
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 3, PLACE 1, REPLACE 2
  - CANCEL ASK 2541.79 × 0.03934 `er05c-00000021`
  - CANCEL ASK 2541.8 × 0.03934 `er05c-00000022`
  - PLACE BID 2541.73 × 0.03934 `er05c-00000026`
  - Paper 18:07:15.060: CANCEL_ARRIVAL `er05c-00000020`
  - Paper 18:07:15.090: CANCEL_EFFECTIVE `er05c-00000020`
  - Risposta CANCEL_REJECTED `er05c-00000020` (order_already_filled)
- Saldi: USDT 699.5593 · ETH 0.11802 · costo medio 2543.9965 · P&L realizzato -0.1982 · fee 0.4999 · equity@mid 999.5385; disponibile USDT 399.2832 / ETH 0.00001; ordini attivi 6

### t+00031.0s · ciclo 31 · decisione locale 18:07:17.859 UTC
- Frontiera Paper exchange 18:07:15.582 → 18:07:16.581; compensazione 2448 ms; ammessi 7 trade, 218 livelli, 10 top; differiti 300; non ancora disponibili 96014
- Mercato visto a D: bid 2541.76 (2.45064) / ask 2541.77 (24.21302), pubblicato 18:07:17.600, età 27 ms
- Quote Engine (quote_generated): BID 2541.75, 2541.74, 2541.73 | ASK 2541.78, 2541.79, 2541.8
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, REPLACE 2
  - Paper 18:07:16.040: PLACE_ARRIVAL `er05c-00000023` ASK 2541.8 (top Paper 2541.76/2541.77)
  - Paper 18:07:16.040: PLACE_ARRIVAL `er05c-00000024` BID 2541.74 (top Paper 2541.76/2541.77)
  - Paper 18:07:16.040: PLACE_ARRIVAL `er05c-00000025` BID 2541.75 (top Paper 2541.76/2541.77)
  - Paper 18:07:16.050: ORDER_ACK `er05c-00000023`
  - Paper 18:07:16.050: ORDER_ACK `er05c-00000024`
  - Paper 18:07:16.050: ORDER_ACK `er05c-00000025`
- Saldi: USDT 699.5593 · ETH 0.11802 · costo medio 2543.9965 · P&L realizzato -0.1982 · fee 0.4999 · equity@mid 999.5385; disponibile USDT 399.2832 / ETH 0.00001; ordini attivi 6

### t+00032.0s · ciclo 32 · decisione locale 18:07:18.859 UTC
- Frontiera Paper exchange 18:07:16.581 → 18:07:17.581; compensazione 2449 ms; ammessi 7 trade, 239 livelli, 10 top; differiti 375; non ancora disponibili 95683
- Mercato visto a D: bid 2541.63 (0.04978) / ask 2541.64 (49.23555), pubblicato 18:07:18.600, età 26 ms
- Quote Engine (quote_generated): BID 2541.62, 2541.61, 2541.6 | ASK 2541.65, 2541.66, 2541.67
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 6
  - CANCEL ASK 2541.8 × 0.03933 `er05c-00000023`
  - CANCEL BID 2541.74 × 0.03934 `er05c-00000024`
  - CANCEL BID 2541.75 × 0.03934 `er05c-00000025`
  - Paper 18:07:17.040: PLACE_ARRIVAL `er05c-00000026` BID 2541.73 (top Paper 2541.76/2541.77)
  - Paper 18:07:17.050: ORDER_ACK `er05c-00000026`
  - Paper 18:07:17.060: CANCEL_ARRIVAL `er05c-00000021`
  - Paper 18:07:17.060: CANCEL_ARRIVAL `er05c-00000022`
  - Paper 18:07:17.090: CANCEL_EFFECTIVE `er05c-00000021`
  - Paper 18:07:17.090: CANCEL_EFFECTIVE `er05c-00000022`
  - Risposta CANCEL_CONFIRMED `er05c-00000021`
  - Risposta CANCEL_CONFIRMED `er05c-00000022`
- Saldi: USDT 699.5593 · ETH 0.11802 · costo medio 2543.9965 · P&L realizzato -0.1982 · fee 0.4999 · equity@mid 999.5231; disponibile USDT 399.2832 / ETH 0.07869; ordini attivi 4

### t+00033.0s · ciclo 33 · decisione locale 18:07:19.859 UTC
- Frontiera Paper exchange 18:07:17.581 → 18:07:18.581; compensazione 2449 ms; ammessi 3 trade, 348 livelli, 10 top; differiti 290; non ancora disponibili 95407
- Mercato visto a D: bid 2541.57 (0.00078) / ask 2541.6 (0.0778), pubblicato 18:07:19.600, età 26 ms
- Quote Engine (quote_generated): BID 2541.55, 2541.52, 2541.49 | ASK 2541.62, 2541.65, 2541.68
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 2, REPLACE 4
  - CANCEL BID 2541.73 × 0.03934 `er05c-00000026`
  - PLACE ASK 2541.65 × 0.03933 `er05c-00000027`
  - PLACE ASK 2541.68 × 0.03933 `er05c-00000028`
  - **FILL** BID 0.00332 @ 2541.75 `er05c-00000025` fill `paper:er05c:fill-00000011` causa THROUGH
- Saldi: USDT 691.1123 · ETH 0.12134 · costo medio 2544.0045 · P&L realizzato -0.1982 · fee 0.5083 · equity@mid 999.5082; disponibile USDT 399.2832 / ETH 0.00335; ordini attivi 6

### t+00034.0s · ciclo 34 · decisione locale 18:07:20.859 UTC
- Frontiera Paper exchange 18:07:18.581 → 18:07:19.581; compensazione 2449 ms; ammessi 5 trade, 248 livelli, 10 top; differiti 301; non ancora disponibili 95133
- Mercato visto a D: bid 2541.57 (0.00078) / ask 2541.59 (0.0778), pubblicato 18:07:20.600, età 27 ms
- Quote Engine (quote_generated): BID 2541.56, 2541.54, 2541.52 | ASK 2541.6, 2541.62, 2541.64
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 6
  - Paper 18:07:19.060: CANCEL_ARRIVAL `er05c-00000023`
  - Paper 18:07:19.060: CANCEL_ARRIVAL `er05c-00000024`
  - Paper 18:07:19.060: CANCEL_ARRIVAL `er05c-00000025`
  - Paper 18:07:19.090: CANCEL_EFFECTIVE `er05c-00000023`
  - Paper 18:07:19.090: CANCEL_EFFECTIVE `er05c-00000024`
  - Paper 18:07:19.090: CANCEL_EFFECTIVE `er05c-00000025`
  - **FILL** BID 0.03602 @ 2541.75 `er05c-00000025` fill `paper:er05c:fill-00000012` causa THROUGH
  - **FILL** BID 0.01376 @ 2541.74 `er05c-00000024` fill `paper:er05c:fill-00000013` causa THROUGH
  - **FILL** BID 0.02558 @ 2541.74 `er05c-00000024` fill `paper:er05c:fill-00000014` causa THROUGH
  - **FILL** BID 0.03934 @ 2541.73 `er05c-00000026` fill `paper:er05c:fill-00000015` causa THROUGH
  - Risposta CANCEL_CONFIRMED `er05c-00000023`
  - Risposta CANCEL_REJECTED `er05c-00000024` (order_already_filled)
  - Risposta CANCEL_REJECTED `er05c-00000025` (order_already_filled)
- Saldi: USDT 399.2832 · ETH 0.23604 · costo medio 2544.1391 · P&L realizzato -0.1982 · fee 0.7999 · equity@mid 999.1978; disponibile USDT 399.2832 / ETH 0.15738; ordini attivi 2

### t+00035.0s · ciclo 35 · decisione locale 18:07:21.859 UTC
- Frontiera Paper exchange 18:07:19.581 → 18:07:20.581; compensazione 2450 ms; ammessi 4 trade, 265 livelli, 10 top; differiti 252; non ancora disponibili 94903
- Mercato visto a D: bid 2541.57 (0.00078) / ask 2541.59 (0.0778), pubblicato 18:07:21.600, età 26 ms
- Quote Engine (quote_generated): BID 2541.56, 2541.54, 2541.52 | ASK 2541.6, 2541.62, 2541.64
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 4, REPLACE 2
  - PLACE ASK 2541.64 × 0.03934 `er05c-00000029`
  - PLACE BID 2541.52 × 0.039 `er05c-00000030`
  - PLACE BID 2541.54 × 0.03934 `er05c-00000031`
  - PLACE BID 2541.56 × 0.03934 `er05c-00000032`
  - Paper 18:07:20.040: PLACE_ARRIVAL `er05c-00000027` ASK 2541.65 (top Paper 2541.57/2541.6)
  - Paper 18:07:20.040: PLACE_ARRIVAL `er05c-00000028` ASK 2541.68 (top Paper 2541.57/2541.6)
  - Paper 18:07:20.050: ORDER_ACK `er05c-00000027`
  - Paper 18:07:20.050: ORDER_ACK `er05c-00000028`
  - Paper 18:07:20.060: CANCEL_ARRIVAL `er05c-00000026`
  - Paper 18:07:20.090: CANCEL_EFFECTIVE `er05c-00000026`
  - Risposta CANCEL_REJECTED `er05c-00000026` (order_already_filled)
- Saldi: USDT 399.2832 · ETH 0.23604 · costo medio 2544.1391 · P&L realizzato -0.1982 · fee 0.7999 · equity@mid 999.1978; disponibile USDT 99.8957 / ETH 0.11804; ordini attivi 6

### t+00036.0s · ciclo 36 · decisione locale 18:07:22.859 UTC
- Frontiera Paper exchange 18:07:20.581 → 18:07:21.581; compensazione 2450 ms; ammessi 3 trade, 230 livelli, 10 top; differiti 267; non ancora disponibili 94645
- Mercato visto a D: bid 2541.57 (4.10634) / ask 2541.59 (62.76543), pubblicato 18:07:22.600, età 26 ms
- Quote Engine (quote_generated): BID 2541.56, 2541.54, 2541.52 | ASK 2541.6, 2541.62, 2541.64
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 3, REPLACE 3
  - CANCEL ASK 2541.65 × 0.03933 `er05c-00000027`
  - CANCEL ASK 2541.68 × 0.03933 `er05c-00000028`
- Saldi: USDT 399.2832 · ETH 0.23604 · costo medio 2544.1391 · P&L realizzato -0.1982 · fee 0.7999 · equity@mid 999.1978; disponibile USDT 99.8957 / ETH 0.11804; ordini attivi 6

### t+00037.0s · ciclo 37 · decisione locale 18:07:23.859 UTC
- Frontiera Paper exchange 18:07:21.581 → 18:07:22.581; compensazione 2450 ms; ammessi 0 trade, 230 livelli, 10 top; differiti 246; non ancora disponibili 94426
- Mercato visto a D: bid 2541.57 (4.10556) / ask 2541.59 (62.76543), pubblicato 18:07:23.600, età 27 ms
- Quote Engine (quote_generated): BID 2541.56, 2541.54, 2541.52 | ASK 2541.6, 2541.62, 2541.64
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 3, REPLACE 3
  - Paper 18:07:22.041: PLACE_ARRIVAL `er05c-00000029` ASK 2541.64 (top Paper 2541.57/2541.59)
  - Paper 18:07:22.041: PLACE_ARRIVAL `er05c-00000030` BID 2541.52 (top Paper 2541.57/2541.59)
  - Paper 18:07:22.041: PLACE_ARRIVAL `er05c-00000031` BID 2541.54 (top Paper 2541.57/2541.59)
  - Paper 18:07:22.041: PLACE_ARRIVAL `er05c-00000032` BID 2541.56 (top Paper 2541.57/2541.59)
  - Paper 18:07:22.051: ORDER_ACK `er05c-00000029`
  - Paper 18:07:22.051: ORDER_ACK `er05c-00000030`
  - Paper 18:07:22.051: ORDER_ACK `er05c-00000031`
  - Paper 18:07:22.051: ORDER_ACK `er05c-00000032`
- Saldi: USDT 399.2832 · ETH 0.23604 · costo medio 2544.1391 · P&L realizzato -0.1982 · fee 0.7999 · equity@mid 999.1978; disponibile USDT 99.8957 / ETH 0.11804; ordini attivi 6

### t+00038.0s · ciclo 38 · decisione locale 18:07:24.859 UTC
- Frontiera Paper exchange 18:07:22.581 → 18:07:23.581; compensazione 2450 ms; ammessi 0 trade, 218 livelli, 10 top; differiti 345; non ancora disponibili 94099
- Mercato visto a D: bid 2541.57 (0.00078) / ask 2541.58 (4.10556), pubblicato 18:07:24.600, età 27 ms
- Quote Engine (quote_generated): BID 2541.56, 2541.55, 2541.54 | ASK 2541.59, 2541.6, 2541.61
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 2, REPLACE 4
  - CANCEL ASK 2541.64 × 0.03934 `er05c-00000029`
  - CANCEL BID 2541.52 × 0.039 `er05c-00000030`
  - Paper 18:07:23.061: CANCEL_ARRIVAL `er05c-00000027`
  - Paper 18:07:23.061: CANCEL_ARRIVAL `er05c-00000028`
  - Paper 18:07:23.091: CANCEL_EFFECTIVE `er05c-00000027`
  - Paper 18:07:23.091: CANCEL_EFFECTIVE `er05c-00000028`
  - Risposta CANCEL_CONFIRMED `er05c-00000027`
  - Risposta CANCEL_CONFIRMED `er05c-00000028`
- Saldi: USDT 399.2832 · ETH 0.23604 · costo medio 2544.1391 · P&L realizzato -0.1982 · fee 0.7999 · equity@mid 999.1966; disponibile USDT 99.8957 / ETH 0.1967; ordini attivi 4

### t+00039.0s · ciclo 39 · decisione locale 18:07:25.859 UTC
- Frontiera Paper exchange 18:07:23.581 → 18:07:24.581; compensazione 2450 ms; ammessi 0 trade, 302 livelli, 10 top; differiti 227; non ancora disponibili 93905
- Mercato visto a D: bid 2541.57 (0.00078) / ask 2541.58 (65.51886), pubblicato 18:07:25.601, età 26 ms
- Quote Engine (quote_generated): BID 2541.56, 2541.55, 2541.54 | ASK 2541.59, 2541.6, 2541.61
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 2, PLACE 2, REPLACE 2
  - PLACE ASK 2541.6 × 0.03934 `er05c-00000033`
  - PLACE ASK 2541.61 × 0.03934 `er05c-00000034`
- Saldi: USDT 399.2832 · ETH 0.23604 · costo medio 2544.1391 · P&L realizzato -0.1982 · fee 0.7999 · equity@mid 999.1966; disponibile USDT 99.8957 / ETH 0.11802; ordini attivi 6

### t+00040.0s · ciclo 40 · decisione locale 18:07:26.859 UTC
- Frontiera Paper exchange 18:07:24.581 → 18:07:25.581; compensazione 2450 ms; ammessi 3 trade, 201 livelli, 10 top; differiti 234; non ancora disponibili 93684
- Mercato visto a D: bid 2541.56 (21.97273) / ask 2541.58 (61.4133), pubblicato 18:07:26.600, età 26 ms
- Quote Engine (quote_generated): BID 2541.55, 2541.53, 2541.51 | ASK 2541.59, 2541.61, 2541.63
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 1, REPLACE 5
  - CANCEL BID 2541.54 × 0.03934 `er05c-00000031`
  - CANCEL BID 2541.56 × 0.03934 `er05c-00000032`
  - Paper 18:07:25.061: CANCEL_ARRIVAL `er05c-00000029`
  - Paper 18:07:25.061: CANCEL_ARRIVAL `er05c-00000030`
  - Paper 18:07:25.091: CANCEL_EFFECTIVE `er05c-00000029`
  - Paper 18:07:25.091: CANCEL_EFFECTIVE `er05c-00000030`
  - Risposta CANCEL_CONFIRMED `er05c-00000029`
  - Risposta CANCEL_CONFIRMED `er05c-00000030`
- Saldi: USDT 399.2832 · ETH 0.23604 · costo medio 2544.1391 · P&L realizzato -0.1982 · fee 0.7999 · equity@mid 999.1954; disponibile USDT 199.1141 / ETH 0.15736; ordini attivi 4

### t+00041.0s · ciclo 41 · decisione locale 18:07:27.859 UTC
- Frontiera Paper exchange 18:07:25.581 → 18:07:26.580; compensazione 2450 ms; ammessi 5 trade, 204 livelli, 10 top; differiti 259; non ancora disponibili 93440
- Mercato visto a D: bid 2541.57 (0.00078) / ask 2541.58 (61.41383), pubblicato 18:07:27.600, età 26 ms
- Quote Engine (quote_generated): BID 2541.56, 2541.55, 2541.54 | ASK 2541.59, 2541.6, 2541.61
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, PLACE 2
  - PLACE ASK 2541.59 × 0.03934 `er05c-00000035`
  - PLACE BID 2541.55 × 0.039 `er05c-00000036`
  - Paper 18:07:26.041: PLACE_ARRIVAL `er05c-00000033` ASK 2541.6 (top Paper 2541.57/2541.58)
  - Paper 18:07:26.041: PLACE_ARRIVAL `er05c-00000034` ASK 2541.61 (top Paper 2541.57/2541.58)
  - Paper 18:07:26.051: ORDER_ACK `er05c-00000033`
  - Paper 18:07:26.051: ORDER_ACK `er05c-00000034`
- Saldi: USDT 399.2832 · ETH 0.23604 · costo medio 2544.1391 · P&L realizzato -0.1982 · fee 0.7999 · equity@mid 999.1966; disponibile USDT 99.8945 / ETH 0.11802; ordini attivi 6

### t+00042.0s · ciclo 42 · decisione locale 18:07:28.859 UTC
- Frontiera Paper exchange 18:07:26.580 → 18:07:27.580; compensazione 2451 ms; ammessi 0 trade, 232 livelli, 10 top; differiti 235; non ancora disponibili 93222
- Mercato visto a D: bid 2541.57 (0.00078) / ask 2541.58 (64.81383), pubblicato 18:07:28.600, età 26 ms
- Quote Engine (quote_generated): BID 2541.56, 2541.55, 2541.54 | ASK 2541.59, 2541.6, 2541.61
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 5, REPLACE 1
  - Paper 18:07:27.061: CANCEL_ARRIVAL `er05c-00000031`
  - Paper 18:07:27.061: CANCEL_ARRIVAL `er05c-00000032`
  - Paper 18:07:27.091: CANCEL_EFFECTIVE `er05c-00000031`
  - Paper 18:07:27.091: CANCEL_EFFECTIVE `er05c-00000032`
  - Risposta CANCEL_CONFIRMED `er05c-00000031`
  - Risposta CANCEL_CONFIRMED `er05c-00000032`
- Saldi: USDT 399.2832 · ETH 0.23604 · costo medio 2544.1391 · P&L realizzato -0.1982 · fee 0.7999 · equity@mid 999.1966; disponibile USDT 300.0636 / ETH 0.11802; ordini attivi 4

### t+00043.0s · ciclo 43 · decisione locale 18:07:29.859 UTC
- Frontiera Paper exchange 18:07:27.580 → 18:07:28.580; compensazione 2451 ms; ammessi 3 trade, 207 livelli, 10 top; differiti 324; non ancora disponibili 92913
- Mercato visto a D: bid 2541.57 (4.40633) / ask 2541.58 (29.18163), pubblicato 18:07:29.600, età 26 ms
- Quote Engine (quote_generated): BID 2541.56, 2541.55, 2541.54 | ASK 2541.59, 2541.6, 2541.61
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 3, PLACE 2, REPLACE 1
  - PLACE BID 2541.55 × 0.03934 `er05c-00000037`
  - PLACE BID 2541.56 × 0.03934 `er05c-00000038`
  - Paper 18:07:28.041: PLACE_ARRIVAL `er05c-00000035` ASK 2541.59 (top Paper 2541.57/2541.58)
  - Paper 18:07:28.041: PLACE_ARRIVAL `er05c-00000036` BID 2541.55 (top Paper 2541.57/2541.58)
  - Paper 18:07:28.051: ORDER_ACK `er05c-00000035`
  - Paper 18:07:28.051: ORDER_ACK `er05c-00000036`
- Saldi: USDT 399.2832 · ETH 0.23604 · costo medio 2544.1391 · P&L realizzato -0.1982 · fee 0.7999 · equity@mid 999.1966; disponibile USDT 99.8941 / ETH 0.11802; ordini attivi 6

### t+00044.0s · ciclo 44 · decisione locale 18:07:30.859 UTC
- Frontiera Paper exchange 18:07:28.580 → 18:07:29.580; compensazione 2451 ms; ammessi 6 trade, 291 livelli, 10 top; differiti 929; non ancora disponibili 92001
- Mercato visto a D: bid 2542.08 (126.08613) / ask 2542.09 (0.00118), pubblicato 18:07:30.600, età 25 ms
- Quote Engine (quote_generated): BID 2542.07, 2542.06, 2542.05 | ASK 2542.1, 2542.11, 2542.12
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 6
  - CANCEL ASK 2541.59 × 0.03934 `er05c-00000035`
  - CANCEL ASK 2541.6 × 0.03934 `er05c-00000033`
  - CANCEL ASK 2541.61 × 0.03934 `er05c-00000034`
  - CANCEL BID 2541.55 × 0.039 `er05c-00000036`
- Saldi: USDT 399.2832 · ETH 0.23604 · costo medio 2544.1391 · P&L realizzato -0.1982 · fee 0.7999 · equity@mid 999.317; disponibile USDT 99.8941 / ETH 0.11802; ordini attivi 6

### t+00045.0s · ciclo 45 · decisione locale 18:07:31.859 UTC
- Frontiera Paper exchange 18:07:29.580 → 18:07:30.580; compensazione 2452 ms; ammessi 10 trade, 816 livelli, 10 top; differiti 388; non ancora disponibili 91706
- Mercato visto a D: bid 2542.08 (126.08613) / ask 2542.09 (0.00118), pubblicato 18:07:31.600, età 26 ms
- Quote Engine (quote_generated): BID 2542.07, 2542.06, 2542.05 | ASK 2542.1, 2542.11, 2542.12
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 6
  - Paper 18:07:30.041: PLACE_ARRIVAL `er05c-00000037` BID 2541.55 (top Paper 2542.08/2542.09)
  - Paper 18:07:30.041: PLACE_ARRIVAL `er05c-00000038` BID 2541.56 (top Paper 2542.08/2542.09)
  - Paper 18:07:30.051: ORDER_ACK `er05c-00000037`
  - Paper 18:07:30.051: ORDER_ACK `er05c-00000038`
  - **FILL** ASK 0.03934 @ 2541.59 `er05c-00000035` fill `paper:er05c:fill-00000016` causa THROUGH
  - **FILL** ASK 0.03934 @ 2541.6 `er05c-00000033` fill `paper:er05c:fill-00000017` causa THROUGH
  - **FILL** ASK 0.03934 @ 2541.61 `er05c-00000034` fill `paper:er05c:fill-00000018` causa THROUGH
- Saldi: USDT 698.9429 · ETH 0.11802 · costo medio 2544.1391 · P&L realizzato -0.7978 · fee 1.0998 · equity@mid 998.9598; disponibile USDT 399.5538 / ETH 0.11802; ordini attivi 3

### t+00046.0s · ciclo 46 · decisione locale 18:07:32.859 UTC
- Frontiera Paper exchange 18:07:30.580 → 18:07:31.580; compensazione 2452 ms; ammessi 7 trade, 342 livelli, 10 top; differiti 527; non ancora disponibili 91208
- Mercato visto a D: bid 2542.44 (2.45064) / ask 2542.45 (0.00118), pubblicato 18:07:32.600, età 26 ms
- Quote Engine (quote_generated): BID 2542.43, 2542.42, 2542.41 | ASK 2542.46, 2542.47, 2542.48
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 3, REPLACE 3
  - CANCEL BID 2541.55 × 0.03934 `er05c-00000037`
  - CANCEL BID 2541.56 × 0.03934 `er05c-00000038`
  - PLACE ASK 2542.46 × 0.03933 `er05c-00000039`
  - PLACE ASK 2542.47 × 0.03933 `er05c-00000040`
  - PLACE ASK 2542.48 × 0.03933 `er05c-00000041`
  - Paper 18:07:31.061: CANCEL_ARRIVAL `er05c-00000035`
  - Paper 18:07:31.061: CANCEL_ARRIVAL `er05c-00000033`
  - Paper 18:07:31.061: CANCEL_ARRIVAL `er05c-00000034`
  - Paper 18:07:31.061: CANCEL_ARRIVAL `er05c-00000036`
  - Paper 18:07:31.091: CANCEL_EFFECTIVE `er05c-00000035`
  - Paper 18:07:31.091: CANCEL_EFFECTIVE `er05c-00000033`
  - Paper 18:07:31.091: CANCEL_EFFECTIVE `er05c-00000034`
  - Paper 18:07:31.091: CANCEL_EFFECTIVE `er05c-00000036`
  - Risposta CANCEL_REJECTED `er05c-00000035` (order_already_filled)
  - Risposta CANCEL_REJECTED `er05c-00000033` (order_already_filled)
  - Risposta CANCEL_REJECTED `er05c-00000034` (order_already_filled)
  - Risposta CANCEL_CONFIRMED `er05c-00000036`
- Saldi: USDT 698.9429 · ETH 0.11802 · costo medio 2544.1391 · P&L realizzato -0.7978 · fee 1.0998 · equity@mid 999.0022; disponibile USDT 498.7734 / ETH 0.00003; ordini attivi 5

### t+00047.0s · ciclo 47 · decisione locale 18:07:33.859 UTC
- Frontiera Paper exchange 18:07:31.580 → 18:07:32.580; compensazione 2452 ms; ammessi 8 trade, 474 livelli, 10 top; differiti 404; non ancora disponibili 90839
- Mercato visto a D: bid 2542.44 (2.45064) / ask 2542.45 (0.00118), pubblicato 18:07:33.600, età 26 ms
- Quote Engine (quote_generated): BID 2542.43, 2542.42, 2542.41 | ASK 2542.46, 2542.47, 2542.48
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 3, PLACE 1, REPLACE 2
  - PLACE BID 2542.43 × 0.03933 `er05c-00000042`
- Saldi: USDT 698.9429 · ETH 0.11802 · costo medio 2544.1391 · P&L realizzato -0.7978 · fee 1.0998 · equity@mid 999.0022; disponibile USDT 398.6796 / ETH 0.00003; ordini attivi 6

### t+00048.0s · ciclo 48 · decisione locale 18:07:34.859 UTC
- Frontiera Paper exchange 18:07:32.580 → 18:07:33.580; compensazione 2452 ms; ammessi 6 trade, 336 livelli, 10 top; differiti 466; non ancora disponibili 90425
- Mercato visto a D: bid 2542.38 (0.00078) / ask 2542.44 (4.18336), pubblicato 18:07:34.600, età 26 ms
- Quote Engine (quote_generated): BID 2542.35, 2542.29, 2542.23 | ASK 2542.47, 2542.53, 2542.59
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 1, REPLACE 5
  - Paper 18:07:33.042: PLACE_ARRIVAL `er05c-00000039` ASK 2542.46 (top Paper 2542.44/2542.45)
  - Paper 18:07:33.042: PLACE_ARRIVAL `er05c-00000040` ASK 2542.47 (top Paper 2542.44/2542.45)
  - Paper 18:07:33.042: PLACE_ARRIVAL `er05c-00000041` ASK 2542.48 (top Paper 2542.44/2542.45)
  - Paper 18:07:33.052: ORDER_ACK `er05c-00000039`
  - Paper 18:07:33.052: ORDER_ACK `er05c-00000040`
  - Paper 18:07:33.052: ORDER_ACK `er05c-00000041`
  - Paper 18:07:33.062: CANCEL_ARRIVAL `er05c-00000037`
  - Paper 18:07:33.062: CANCEL_ARRIVAL `er05c-00000038`
  - Paper 18:07:33.092: CANCEL_EFFECTIVE `er05c-00000037`
  - Paper 18:07:33.092: CANCEL_EFFECTIVE `er05c-00000038`
  - Risposta CANCEL_CONFIRMED `er05c-00000037`
  - Risposta CANCEL_CONFIRMED `er05c-00000038`
- Saldi: USDT 698.9429 · ETH 0.11802 · costo medio 2544.1391 · P&L realizzato -0.7978 · fee 1.0998 · equity@mid 998.9981; disponibile USDT 598.8491 / ETH 0.00003; ordini attivi 4

### t+00049.0s · ciclo 49 · decisione locale 18:07:35.859 UTC
- Frontiera Paper exchange 18:07:33.580 → 18:07:34.580; compensazione 2452 ms; ammessi 2 trade, 383 livelli, 10 top; differiti 553; non ancora disponibili 89943
- Mercato visto a D: bid 2542.38 (0.00078) / ask 2542.42 (46.0564), pubblicato 18:07:35.600, età 26 ms
- Quote Engine (quote_generated): BID 2542.36, 2542.32, 2542.28 | ASK 2542.44, 2542.48, 2542.52
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 1, PLACE 2, REPLACE 3
  - CANCEL ASK 2542.46 × 0.03933 `er05c-00000039`
  - CANCEL ASK 2542.47 × 0.03933 `er05c-00000040`
  - PLACE BID 2542.32 × 0.03933 `er05c-00000043`
  - PLACE BID 2542.36 × 0.03933 `er05c-00000044`
  - Paper 18:07:34.042: PLACE_ARRIVAL `er05c-00000042` BID 2542.43 (top Paper 2542.44/2542.45)
  - Paper 18:07:34.052: ORDER_ACK `er05c-00000042`
- Saldi: USDT 698.9429 · ETH 0.11802 · costo medio 2544.1391 · P&L realizzato -0.7978 · fee 1.0998 · equity@mid 998.9969; disponibile USDT 398.6687 / ETH 0.00003; ordini attivi 6

### t+00050.0s · ciclo 50 · decisione locale 18:07:36.859 UTC
- Frontiera Paper exchange 18:07:34.580 → 18:07:35.580; compensazione 2452 ms; ammessi 0 trade, 524 livelli, 10 top; differiti 552; non ancora disponibili 89410
- Mercato visto a D: bid 2542.38 (6.55698) / ask 2542.39 (0.00118), pubblicato 18:07:36.600, età 26 ms
- Quote Engine (quote_generated): BID 2542.37, 2542.36, 2542.35 | ASK 2542.4, 2542.41, 2542.42
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 1, REPLACE 5
  - CANCEL ASK 2542.48 × 0.03933 `er05c-00000041`
  - CANCEL BID 2542.43 × 0.03933 `er05c-00000042`
- Saldi: USDT 698.9429 · ETH 0.11802 · costo medio 2544.1391 · P&L realizzato -0.7978 · fee 1.0998 · equity@mid 998.9952; disponibile USDT 398.6687 / ETH 0.00003; ordini attivi 6

### t+00051.0s · ciclo 51 · decisione locale 18:07:37.859 UTC
- Frontiera Paper exchange 18:07:35.580 → 18:07:36.579; compensazione 2452 ms; ammessi 7 trade, 500 livelli, 10 top; differiti 285; non ancora disponibili 89160
- Mercato visto a D: bid 2542.38 (6.55698) / ask 2542.39 (0.00118), pubblicato 18:07:37.600, età 27 ms
- Quote Engine (quote_generated): BID 2542.37, 2542.36, 2542.35 | ASK 2542.4, 2542.41, 2542.42
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 1, REPLACE 5
  - Paper 18:07:36.042: PLACE_ARRIVAL `er05c-00000043` BID 2542.32 (top Paper 2542.38/2542.39)
  - Paper 18:07:36.042: PLACE_ARRIVAL `er05c-00000044` BID 2542.36 (top Paper 2542.38/2542.39)
  - Paper 18:07:36.052: ORDER_ACK `er05c-00000043`
  - Paper 18:07:36.052: ORDER_ACK `er05c-00000044`
  - Paper 18:07:36.062: CANCEL_ARRIVAL `er05c-00000039`
  - Paper 18:07:36.062: CANCEL_ARRIVAL `er05c-00000040`
  - Paper 18:07:36.092: CANCEL_EFFECTIVE `er05c-00000039`
  - Paper 18:07:36.092: CANCEL_EFFECTIVE `er05c-00000040`
  - Risposta CANCEL_CONFIRMED `er05c-00000039`
  - Risposta CANCEL_CONFIRMED `er05c-00000040`
  - **FILL** BID 0.01797 @ 2542.43 `er05c-00000042` fill `paper:er05c:fill-00000019` causa THROUGH
  - **FILL** BID 0.02136 @ 2542.43 `er05c-00000042` fill `paper:er05c:fill-00000020` causa THROUGH
- Saldi: USDT 598.8491 · ETH 0.15735 · costo medio 2544.3474 · P&L realizzato -0.7978 · fee 1.1998 · equity@mid 998.8934; disponibile USDT 398.6687 / ETH 0.11802; ordini attivi 3

### t+00052.0s · ciclo 52 · decisione locale 18:07:38.859 UTC
- Frontiera Paper exchange 18:07:36.579 → 18:07:37.579; compensazione 2453 ms; ammessi 3 trade, 250 livelli, 10 top; differiti 452; non ancora disponibili 88730
- Mercato visto a D: bid 2542.38 (0.00078) / ask 2542.39 (3.40118), pubblicato 18:07:38.601, età 27 ms
- Quote Engine (quote_generated): BID 2542.37, 2542.36, 2542.35 | ASK 2542.4, 2542.41, 2542.42
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 1, PLACE 3, REPLACE 2
  - CANCEL BID 2542.32 × 0.03933 `er05c-00000043`
  - PLACE ASK 2542.41 × 0.03933 `er05c-00000045`
  - PLACE ASK 2542.42 × 0.03933 `er05c-00000046`
  - PLACE BID 2542.37 × 0.03933 `er05c-00000047`
  - Paper 18:07:37.062: CANCEL_ARRIVAL `er05c-00000041`
  - Paper 18:07:37.062: CANCEL_ARRIVAL `er05c-00000042`
  - Paper 18:07:37.092: CANCEL_EFFECTIVE `er05c-00000041`
  - Paper 18:07:37.092: CANCEL_EFFECTIVE `er05c-00000042`
  - Risposta CANCEL_CONFIRMED `er05c-00000041`
  - Risposta CANCEL_REJECTED `er05c-00000042` (order_already_filled)
- Saldi: USDT 598.8491 · ETH 0.15735 · costo medio 2544.3474 · P&L realizzato -0.7978 · fee 1.1998 · equity@mid 998.8934; disponibile USDT 298.5773 / ETH 0.07869; ordini attivi 5

### t+00053.0s · ciclo 53 · decisione locale 18:07:39.859 UTC
- Frontiera Paper exchange 18:07:37.579 → 18:07:38.579; compensazione 2453 ms; ammessi 3 trade, 421 livelli, 10 top; differiti 291; non ancora disponibili 88457
- Mercato visto a D: bid 2542.38 (0.00078) / ask 2542.39 (3.40118), pubblicato 18:07:39.600, età 26 ms
- Quote Engine (quote_generated): BID 2542.37, 2542.36, 2542.35 | ASK 2542.4, 2542.41, 2542.42
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, PLACE 1, REPLACE 1
  - PLACE ASK 2542.4 × 0.03933 `er05c-00000048`
- Saldi: USDT 598.8491 · ETH 0.15735 · costo medio 2544.3474 · P&L realizzato -0.7978 · fee 1.1998 · equity@mid 998.8934; disponibile USDT 298.5773 / ETH 0.03936; ordini attivi 6

### t+00054.0s · ciclo 54 · decisione locale 18:07:40.859 UTC
- Frontiera Paper exchange 18:07:38.579 → 18:07:39.579; compensazione 2453 ms; ammessi 3 trade, 247 livelli, 10 top; differiti 300; non ancora disponibili 88188
- Mercato visto a D: bid 2542.38 (0.00078) / ask 2542.39 (60.40269), pubblicato 18:07:40.600, età 26 ms
- Quote Engine (quote_generated): BID 2542.37, 2542.36, 2542.35 | ASK 2542.4, 2542.41, 2542.42
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 5, REPLACE 1
  - Paper 18:07:39.042: PLACE_ARRIVAL `er05c-00000045` ASK 2542.41 (top Paper 2542.38/2542.39)
  - Paper 18:07:39.042: PLACE_ARRIVAL `er05c-00000046` ASK 2542.42 (top Paper 2542.38/2542.39)
  - Paper 18:07:39.042: PLACE_ARRIVAL `er05c-00000047` BID 2542.37 (top Paper 2542.38/2542.39)
  - Paper 18:07:39.052: ORDER_ACK `er05c-00000045`
  - Paper 18:07:39.052: ORDER_ACK `er05c-00000046`
  - Paper 18:07:39.052: ORDER_ACK `er05c-00000047`
  - Paper 18:07:39.062: CANCEL_ARRIVAL `er05c-00000043`
  - Paper 18:07:39.092: CANCEL_EFFECTIVE `er05c-00000043`
  - Risposta CANCEL_CONFIRMED `er05c-00000043`
- Saldi: USDT 598.8491 · ETH 0.15735 · costo medio 2544.3474 · P&L realizzato -0.7978 · fee 1.1998 · equity@mid 998.8934; disponibile USDT 398.6667 / ETH 0.03936; ordini attivi 5

### t+00055.0s · ciclo 55 · decisione locale 18:07:41.859 UTC
- Frontiera Paper exchange 18:07:39.579 → 18:07:40.579; compensazione 2454 ms; ammessi 6 trade, 255 livelli, 10 top; differiti 288; non ancora disponibili 87929
- Mercato visto a D: bid 2542.38 (2.45142) / ask 2542.39 (1.54701), pubblicato 18:07:41.600, età 17 ms
- Quote Engine (quote_generated): BID 2542.37, 2542.36, 2542.35 | ASK 2542.4, 2542.41, 2542.42
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 5, PLACE 1
  - PLACE BID 2542.35 × 0.03933 `er05c-00000049`
  - Paper 18:07:40.042: PLACE_ARRIVAL `er05c-00000048` ASK 2542.4 (top Paper 2542.38/2542.39)
  - Paper 18:07:40.052: ORDER_ACK `er05c-00000048`
- Saldi: USDT 598.8491 · ETH 0.15735 · costo medio 2544.3474 · P&L realizzato -0.7978 · fee 1.1998 · equity@mid 998.8934; disponibile USDT 298.5761 / ETH 0.03936; ordini attivi 6

### t+00057.0s · ciclo 57 · decisione locale 18:07:43.859 UTC
- Frontiera Paper exchange 18:07:41.579 → 18:07:42.579; compensazione 2454 ms; ammessi 4 trade, 339 livelli, 10 top; differiti 337; non ancora disponibili 87267
- Mercato visto a D: bid 2542.38 (2.45142) / ask 2542.39 (15.8409), pubblicato 18:07:43.600, età 27 ms
- Quote Engine (quote_generated): BID 2542.37, 2542.36, 2542.35 | ASK 2542.4, 2542.41, 2542.42
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 6
  - Paper 18:07:42.043: PLACE_ARRIVAL `er05c-00000049` BID 2542.35 (top Paper 2542.38/2542.39)
  - Paper 18:07:42.053: ORDER_ACK `er05c-00000049`
- Saldi: USDT 598.8491 · ETH 0.15735 · costo medio 2544.3474 · P&L realizzato -0.7978 · fee 1.1998 · equity@mid 998.8934; disponibile USDT 298.5761 / ETH 0.03936; ordini attivi 6

### t+00060.0s · ciclo 60 · decisione locale 18:07:46.859 UTC
- Frontiera Paper exchange 18:07:44.579 → 18:07:45.579; compensazione 2454 ms; ammessi 3 trade, 433 livelli, 10 top; differiti 1145; non ancora disponibili 85430
- Mercato visto a D: bid 2541.74 (1.1657) / ask 2541.85 (44.86007), pubblicato 18:07:46.601, età 25 ms
- Quote Engine (quote_generated): BID 2541.68, 2541.57, 2541.46 | ASK 2541.91, 2542.02, 2542.13
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 6
  - CANCEL ASK 2542.4 × 0.03933 `er05c-00000048`
  - CANCEL ASK 2542.41 × 0.03933 `er05c-00000045`
  - CANCEL ASK 2542.42 × 0.03933 `er05c-00000046`
  - CANCEL BID 2542.35 × 0.03933 `er05c-00000049`
  - CANCEL BID 2542.36 × 0.03933 `er05c-00000044`
  - CANCEL BID 2542.37 × 0.03933 `er05c-00000047`
- Saldi: USDT 598.8491 · ETH 0.15735 · costo medio 2544.3474 · P&L realizzato -0.7978 · fee 1.1998 · equity@mid 998.8006; disponibile USDT 298.5761 / ETH 0.03936; ordini attivi 6

### t+00062.0s · ciclo 62 · decisione locale 18:07:48.859 UTC
- Frontiera Paper exchange 18:07:46.578 → 18:07:47.578; compensazione 2455 ms; ammessi 6 trade, 435 livelli, 10 top; differiti 440; non ancora disponibili 84598
- Mercato visto a D: bid 2541.75 (2.45064) / ask 2541.8 (55.67393), pubblicato 18:07:48.600, età 24 ms
- Quote Engine (quote_generated): BID 2541.72, 2541.67, 2541.62 | ASK 2541.83, 2541.88, 2541.93
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 6
  - Paper 18:07:47.063: CANCEL_ARRIVAL `er05c-00000048`
  - Paper 18:07:47.063: CANCEL_ARRIVAL `er05c-00000045`
  - Paper 18:07:47.063: CANCEL_ARRIVAL `er05c-00000046`
  - Paper 18:07:47.063: CANCEL_ARRIVAL `er05c-00000049`
  - Paper 18:07:47.063: CANCEL_ARRIVAL `er05c-00000044`
  - Paper 18:07:47.063: CANCEL_ARRIVAL `er05c-00000047`
  - Paper 18:07:47.093: CANCEL_EFFECTIVE `er05c-00000048`
  - Paper 18:07:47.093: CANCEL_EFFECTIVE `er05c-00000045`
  - Paper 18:07:47.093: CANCEL_EFFECTIVE `er05c-00000046`
  - Paper 18:07:47.093: CANCEL_EFFECTIVE `er05c-00000049`
  - Paper 18:07:47.093: CANCEL_EFFECTIVE `er05c-00000044`
  - Paper 18:07:47.093: CANCEL_EFFECTIVE `er05c-00000047`
  - **FILL** BID 0.03933 @ 2542.37 `er05c-00000047` fill `paper:er05c:fill-00000021` causa THROUGH
  - **FILL** BID 0.03933 @ 2542.36 `er05c-00000044` fill `paper:er05c:fill-00000022` causa THROUGH
  - **FILL** BID 0.03933 @ 2542.35 `er05c-00000049` fill `paper:er05c:fill-00000023` causa THROUGH
  - Risposta CANCEL_CONFIRMED `er05c-00000048`
  - Risposta CANCEL_CONFIRMED `er05c-00000045`
  - Risposta CANCEL_CONFIRMED `er05c-00000046`
  - Risposta CANCEL_REJECTED `er05c-00000049` (order_already_filled)
  - Risposta CANCEL_REJECTED `er05c-00000044` (order_already_filled)
  - Risposta CANCEL_REJECTED `er05c-00000047` (order_already_filled)
- Saldi: USDT 298.5761 · ETH 0.27534 · costo medio 2544.5852 · P&L realizzato -0.7978 · fee 1.4998 · equity@mid 998.4284; disponibile USDT 298.5761 / ETH 0.27534; ordini attivi 0

### t+00063.0s · ciclo 63 · decisione locale 18:07:49.859 UTC
- Frontiera Paper exchange 18:07:47.578 → 18:07:48.578; compensazione 2455 ms; ammessi 3 trade, 395 livelli, 10 top; differiti 462; non ancora disponibili 84168
- Mercato visto a D: bid 2541.78 (1.1657) / ask 2541.79 (0.2808), pubblicato 18:07:49.600, età 11 ms
- Quote Engine (quote_generated): BID 2541.77, 2541.76, 2541.75 | ASK 2541.8, 2541.81, 2541.82
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 6
  - PLACE ASK 2541.8 × 0.03934 `er05c-00000050`
  - PLACE ASK 2541.81 × 0.03934 `er05c-00000051`
  - PLACE ASK 2541.82 × 0.03934 `er05c-00000052`
  - PLACE BID 2541.76 × 0.039 `er05c-00000053`
  - PLACE BID 2541.77 × 0.03911 `er05c-00000054`
- Saldi: USDT 298.5761 · ETH 0.27534 · costo medio 2544.5852 · P&L realizzato -0.7978 · fee 1.4998 · equity@mid 998.4312; disponibile USDT 99.8403 / ETH 0.15732; ordini attivi 5

### t+00065.0s · ciclo 65 · decisione locale 18:07:51.859 UTC
- Frontiera Paper exchange 18:07:49.578 → 18:07:50.578; compensazione 2456 ms; ammessi 3 trade, 346 livelli, 10 top; differiti 456; non ancora disponibili 83381
- Mercato visto a D: bid 2541.73 (1.1657) / ask 2541.75 (63.50552), pubblicato 18:07:51.600, età 26 ms
- Quote Engine (quote_generated): BID 2541.72, 2541.7, 2541.68 | ASK 2541.76, 2541.78, 2541.8
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 1, PLACE 1, REPLACE 4
  - Paper 18:07:50.043: PLACE_ARRIVAL `er05c-00000050` ASK 2541.8 (top Paper 2541.78/2541.79)
  - Paper 18:07:50.043: PLACE_ARRIVAL `er05c-00000051` ASK 2541.81 (top Paper 2541.78/2541.79)
  - Paper 18:07:50.043: PLACE_ARRIVAL `er05c-00000052` ASK 2541.82 (top Paper 2541.78/2541.79)
  - Paper 18:07:50.043: PLACE_ARRIVAL `er05c-00000053` BID 2541.76 (top Paper 2541.78/2541.79)
  - Paper 18:07:50.043: PLACE_ARRIVAL `er05c-00000054` BID 2541.77 (top Paper 2541.78/2541.79)
  - Paper 18:07:50.053: ORDER_ACK `er05c-00000050`
  - Paper 18:07:50.053: ORDER_ACK `er05c-00000051`
  - Paper 18:07:50.053: ORDER_ACK `er05c-00000052`
  - Paper 18:07:50.053: ORDER_ACK `er05c-00000053`
  - Paper 18:07:50.053: ORDER_ACK `er05c-00000054`
- Saldi: USDT 298.5761 · ETH 0.27534 · costo medio 2544.5852 · P&L realizzato -0.7978 · fee 1.4998 · equity@mid 998.4188; disponibile USDT 99.8403 / ETH 0.15732; ordini attivi 5

### t+00066.0s · ciclo 66 · decisione locale 18:07:52.859 UTC
- Frontiera Paper exchange 18:07:50.578 → 18:07:51.578; compensazione 2456 ms; ammessi 8 trade, 405 livelli, 10 top; differiti 382; non ancora disponibili 83032
- Mercato visto a D: bid 2541.73 (1.1657) / ask 2541.74 (52.64961), pubblicato 18:07:52.600, età 26 ms
- Quote Engine (quote_generated): BID 2541.72, 2541.71, 2541.7 | ASK 2541.75, 2541.76, 2541.77
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 1, REPLACE 5
  - CANCEL ASK 2541.8 × 0.03934 `er05c-00000050`
  - CANCEL ASK 2541.81 × 0.03934 `er05c-00000051`
  - CANCEL ASK 2541.82 × 0.03934 `er05c-00000052`
  - CANCEL BID 2541.76 × 0.039 `er05c-00000053`
  - CANCEL BID 2541.77 × 0.03911 `er05c-00000054`
  - **FILL** BID 0.00174 @ 2541.77 `er05c-00000054` fill `paper:er05c:fill-00000024` causa THROUGH
- Saldi: USDT 294.149 · ETH 0.27708 · costo medio 2544.5835 · P&L realizzato -0.7978 · fee 1.5042 · equity@mid 998.4129; disponibile USDT 99.8403 / ETH 0.15906; ordini attivi 5

### t+00068.0s · ciclo 68 · decisione locale 18:07:54.859 UTC
- Frontiera Paper exchange 18:07:52.578 → 18:07:53.578; compensazione 2456 ms; ammessi 4 trade, 309 livelli, 10 top; differiti 331; non ancora disponibili 82403
- Mercato visto a D: bid 2541.69 (1.1657) / ask 2541.73 (62.86163), pubblicato 18:07:54.599, età 21 ms
- Quote Engine (quote_generated): BID 2541.67, 2541.63, 2541.59 | ASK 2541.75, 2541.79, 2541.83
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 1, REPLACE 5
  - Paper 18:07:53.064: CANCEL_ARRIVAL `er05c-00000050`
  - Paper 18:07:53.064: CANCEL_ARRIVAL `er05c-00000051`
  - Paper 18:07:53.064: CANCEL_ARRIVAL `er05c-00000052`
  - Paper 18:07:53.064: CANCEL_ARRIVAL `er05c-00000053`
  - Paper 18:07:53.064: CANCEL_ARRIVAL `er05c-00000054`
  - Paper 18:07:53.094: CANCEL_EFFECTIVE `er05c-00000050`
  - Paper 18:07:53.094: CANCEL_EFFECTIVE `er05c-00000051`
  - Paper 18:07:53.094: CANCEL_EFFECTIVE `er05c-00000052`
  - Paper 18:07:53.094: CANCEL_EFFECTIVE `er05c-00000053`
  - Paper 18:07:53.094: CANCEL_EFFECTIVE `er05c-00000054`
  - **FILL** BID 0.03737 @ 2541.77 `er05c-00000054` fill `paper:er05c:fill-00000025` causa THROUGH
  - **FILL** BID 0.03879 @ 2541.76 `er05c-00000053` fill `paper:er05c:fill-00000026` causa THROUGH
  - **FILL** BID 0.00021 @ 2541.76 `er05c-00000053` fill `paper:er05c:fill-00000027` causa THROUGH
  - Risposta CANCEL_CONFIRMED `er05c-00000050`
  - Risposta CANCEL_CONFIRMED `er05c-00000051`
  - Risposta CANCEL_CONFIRMED `er05c-00000052`
  - Risposta CANCEL_REJECTED `er05c-00000053` (order_already_filled)
  - Risposta CANCEL_REJECTED `er05c-00000054` (order_already_filled)
- Saldi: USDT 99.8403 · ETH 0.35345 · costo medio 2544.5237 · P&L realizzato -0.7978 · fee 1.6983 · equity@mid 998.2077; disponibile USDT 99.8403 / ETH 0.35345; ordini attivi 0

### t+00069.0s · ciclo 69 · decisione locale 18:07:55.859 UTC
- Frontiera Paper exchange 18:07:53.578 → 18:07:54.578; compensazione 2456 ms; ammessi 3 trade, 293 livelli, 10 top; differiti 341; non ancora disponibili 82087
- Mercato visto a D: bid 2541.67 (2.45064) / ask 2541.72 (62.80053), pubblicato 18:07:55.600, età 26 ms
- Quote Engine (quote_generated): BID 2541.64, 2541.59, 2541.54 | ASK 2541.75, 2541.8, 2541.85
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 6
  - PLACE ASK 2541.75 × 0.03934 `er05c-00000055`
  - PLACE ASK 2541.8 × 0.03934 `er05c-00000056`
  - PLACE ASK 2541.85 × 0.03934 `er05c-00000057`
- Saldi: USDT 99.8403 · ETH 0.35345 · costo medio 2544.5237 · P&L realizzato -0.7978 · fee 1.6983 · equity@mid 998.2024; disponibile USDT 99.8403 / ETH 0.23543; ordini attivi 3

### t+00071.0s · ciclo 71 · decisione locale 18:07:57.859 UTC
- Frontiera Paper exchange 18:07:55.578 → 18:07:56.577; compensazione 2456 ms; ammessi 3 trade, 272 livelli, 10 top; differiti 404; non ancora disponibili 81416
- Mercato visto a D: bid 2541.56 (1.1657) / ask 2541.6 (0.0778), pubblicato 18:07:57.600, età 27 ms
- Quote Engine (quote_generated): BID 2541.54, 2541.5, 2541.46 | ASK 2541.62, 2541.66, 2541.7
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 3, REPLACE 3
  - Paper 18:07:56.044: PLACE_ARRIVAL `er05c-00000055` ASK 2541.75 (top Paper 2541.68/2541.72)
  - Paper 18:07:56.044: PLACE_ARRIVAL `er05c-00000056` ASK 2541.8 (top Paper 2541.68/2541.72)
  - Paper 18:07:56.044: PLACE_ARRIVAL `er05c-00000057` ASK 2541.85 (top Paper 2541.68/2541.72)
  - Paper 18:07:56.054: ORDER_ACK `er05c-00000055`
  - Paper 18:07:56.054: ORDER_ACK `er05c-00000056`
  - Paper 18:07:56.054: ORDER_ACK `er05c-00000057`
- Saldi: USDT 99.8403 · ETH 0.35345 · costo medio 2544.5237 · P&L realizzato -0.7978 · fee 1.6983 · equity@mid 998.1617; disponibile USDT 99.8403 / ETH 0.23543; ordini attivi 3

### t+00072.0s · ciclo 72 · decisione locale 18:07:58.859 UTC
- Frontiera Paper exchange 18:07:56.577 → 18:07:57.577; compensazione 2457 ms; ammessi 7 trade, 357 livelli, 10 top; differiti 505; non ancora disponibili 80941
- Mercato visto a D: bid 2541.48 (9.03119) / ask 2541.58 (0.0778), pubblicato 18:07:58.600, età 26 ms
- Quote Engine (quote_generated): BID 2541.43, 2541.33, 2541.23 | ASK 2541.63, 2541.73, 2541.83
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 3, REPLACE 3
  - CANCEL ASK 2541.75 × 0.03934 `er05c-00000055`
  - CANCEL ASK 2541.8 × 0.03934 `er05c-00000056`
  - CANCEL ASK 2541.85 × 0.03934 `er05c-00000057`
- Saldi: USDT 99.8403 · ETH 0.35345 · costo medio 2544.5237 · P&L realizzato -0.7978 · fee 1.6983 · equity@mid 998.1441; disponibile USDT 99.8403 / ETH 0.23543; ordini attivi 3

### t+00074.0s · ciclo 74 · decisione locale 18:08:00.859 UTC
- Frontiera Paper exchange 18:07:58.577 → 18:07:59.577; compensazione 2457 ms; ammessi 9 trade, 266 livelli, 10 top; differiti 271; non ancora disponibili 80429
- Mercato visto a D: bid 2541.5 (0.65221) / ask 2541.56 (0.0778), pubblicato 18:08:00.600, età 26 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.41, 2541.35 | ASK 2541.59, 2541.65, 2541.71
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 3, REPLACE 3
  - Paper 18:07:59.064: CANCEL_ARRIVAL `er05c-00000055`
  - Paper 18:07:59.064: CANCEL_ARRIVAL `er05c-00000056`
  - Paper 18:07:59.064: CANCEL_ARRIVAL `er05c-00000057`
  - Paper 18:07:59.094: CANCEL_EFFECTIVE `er05c-00000055`
  - Paper 18:07:59.094: CANCEL_EFFECTIVE `er05c-00000056`
  - Paper 18:07:59.094: CANCEL_EFFECTIVE `er05c-00000057`
  - Risposta CANCEL_CONFIRMED `er05c-00000055`
  - Risposta CANCEL_CONFIRMED `er05c-00000056`
  - Risposta CANCEL_CONFIRMED `er05c-00000057`
- Saldi: USDT 99.8403 · ETH 0.35345 · costo medio 2544.5237 · P&L realizzato -0.7978 · fee 1.6983 · equity@mid 998.1441; disponibile USDT 99.8403 / ETH 0.35345; ordini attivi 0

### t+00075.0s · ciclo 75 · decisione locale 18:08:01.859 UTC
- Frontiera Paper exchange 18:07:59.577 → 18:08:00.577; compensazione 2458 ms; ammessi 6 trade, 219 livelli, 10 top; differiti 287; non ancora disponibili 80178
- Mercato visto a D: bid 2541.52 (30.42273) / ask 2541.56 (0.0778), pubblicato 18:08:01.600, età 23 ms
- Quote Engine (quote_generated): BID 2541.5, 2541.46, 2541.42 | ASK 2541.58, 2541.62, 2541.66
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 6
  - PLACE ASK 2541.58 × 0.03934 `er05c-00000058`
  - PLACE ASK 2541.62 × 0.03934 `er05c-00000059`
  - PLACE ASK 2541.66 × 0.03934 `er05c-00000060`
- Saldi: USDT 99.8403 · ETH 0.35345 · costo medio 2544.5237 · P&L realizzato -0.7978 · fee 1.6983 · equity@mid 998.1476; disponibile USDT 99.8403 / ETH 0.23543; ordini attivi 3

### t+00077.0s · ciclo 77 · decisione locale 18:08:03.859 UTC
- Frontiera Paper exchange 18:08:01.577 → 18:08:02.577; compensazione 2458 ms; ammessi 5 trade, 578 livelli, 10 top; differiti 533; non ancora disponibili 79069
- Mercato visto a D: bid 2541.89 (3.61634) / ask 2541.9 (42.87907), pubblicato 18:08:03.600, età 26 ms
- Quote Engine (quote_generated): BID 2541.88, 2541.87, 2541.86 | ASK 2541.91, 2541.92, 2541.93
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 3, REPLACE 3
  - Paper 18:08:02.045: PLACE_ARRIVAL `er05c-00000058` ASK 2541.58 (top Paper 2541.52/2541.56)
  - Paper 18:08:02.045: PLACE_ARRIVAL `er05c-00000059` ASK 2541.62 (top Paper 2541.52/2541.56)
  - Paper 18:08:02.045: PLACE_ARRIVAL `er05c-00000060` ASK 2541.66 (top Paper 2541.52/2541.56)
  - Paper 18:08:02.055: ORDER_ACK `er05c-00000058`
  - Paper 18:08:02.055: ORDER_ACK `er05c-00000059`
  - Paper 18:08:02.055: ORDER_ACK `er05c-00000060`
- Saldi: USDT 99.8403 · ETH 0.35345 · costo medio 2544.5237 · P&L realizzato -0.7978 · fee 1.6983 · equity@mid 998.2731; disponibile USDT 99.8403 / ETH 0.23543; ordini attivi 3

### t+00078.0s · ciclo 78 · decisione locale 18:08:04.859 UTC
- Frontiera Paper exchange 18:08:02.577 → 18:08:03.577; compensazione 2458 ms; ammessi 5 trade, 472 livelli, 10 top; differiti 267; non ancora disponibili 78848
- Mercato visto a D: bid 2541.89 (3.61634) / ask 2541.9 (42.87907), pubblicato 18:08:04.600, età 26 ms
- Quote Engine (quote_generated): BID 2541.88, 2541.87, 2541.86 | ASK 2541.91, 2541.92, 2541.93
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 3, REPLACE 3
  - CANCEL ASK 2541.58 × 0.03934 `er05c-00000058`
  - CANCEL ASK 2541.62 × 0.03934 `er05c-00000059`
  - CANCEL ASK 2541.66 × 0.03934 `er05c-00000060`
  - **FILL** ASK 0.01143 @ 2541.58 `er05c-00000058` fill `paper:er05c:fill-00000028` causa THROUGH
  - **FILL** ASK 0.02239 @ 2541.58 `er05c-00000058` fill `paper:er05c:fill-00000029` causa THROUGH
  - **FILL** ASK 0.00552 @ 2541.58 `er05c-00000058` fill `paper:er05c:fill-00000030` causa THROUGH
  - **FILL** ASK 0.03934 @ 2541.62 `er05c-00000059` fill `paper:er05c:fill-00000031` causa THROUGH
  - **FILL** ASK 0.02796 @ 2541.66 `er05c-00000060` fill `paper:er05c:fill-00000032` causa THROUGH
- Saldi: USDT 370.6072 · ETH 0.24681 · costo medio 2544.5237 · P&L realizzato -1.379 · fee 1.9694 · equity@mid 997.9723; disponibile USDT 370.6072 / ETH 0.23543; ordini attivi 1

### t+00079.0s · ciclo 79 · decisione locale 18:08:05.859 UTC
- Frontiera Paper exchange 18:08:03.577 → 18:08:04.577; compensazione 2458 ms; ammessi 4 trade, 226 livelli, 10 top; differiti 298; non ancora disponibili 78577
- Mercato visto a D: bid 2541.89 (2.45064) / ask 2541.9 (42.87907), pubblicato 18:08:05.600, età 26 ms
- Quote Engine (quote_generated): BID 2541.88, 2541.87, 2541.86 | ASK 2541.91, 2541.92, 2541.93
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 5, REPLACE 1
  - PLACE ASK 2541.92 × 0.03934 `er05c-00000061`
  - PLACE ASK 2541.93 × 0.03934 `er05c-00000062`
  - PLACE BID 2541.86 × 0.02776 `er05c-00000063`
  - PLACE BID 2541.87 × 0.03934 `er05c-00000064`
  - PLACE BID 2541.88 × 0.03934 `er05c-00000065`
  - **FILL** ASK 0.01138 @ 2541.66 `er05c-00000060` fill `paper:er05c:fill-00000033` causa THROUGH
- Saldi: USDT 399.5023 · ETH 0.23543 · costo medio 2544.5237 · P&L realizzato -1.4405 · fee 1.9983 · equity@mid 997.9407; disponibile USDT 128.675 / ETH 0.15675; ordini attivi 5

### t+00080.0s · ciclo 80 · decisione locale 18:08:06.859 UTC
- Frontiera Paper exchange 18:08:04.577 → 18:08:05.577; compensazione 2458 ms; ammessi 6 trade, 261 livelli, 10 top; differiti 369; non ancora disponibili 78229
- Mercato visto a D: bid 2541.89 (6.5562) / ask 2541.9 (0.86554), pubblicato 18:08:06.600, età 25 ms
- Quote Engine (quote_generated): BID 2541.88, 2541.87, 2541.86 | ASK 2541.91, 2541.92, 2541.93
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, PLACE 1, REPLACE 1
  - PLACE ASK 2541.91 × 0.03934 `er05c-00000066`
  - Paper 18:08:05.065: CANCEL_ARRIVAL `er05c-00000058`
  - Paper 18:08:05.065: CANCEL_ARRIVAL `er05c-00000059`
  - Paper 18:08:05.065: CANCEL_ARRIVAL `er05c-00000060`
  - Paper 18:08:05.095: CANCEL_EFFECTIVE `er05c-00000058`
  - Paper 18:08:05.095: CANCEL_EFFECTIVE `er05c-00000059`
  - Paper 18:08:05.095: CANCEL_EFFECTIVE `er05c-00000060`
  - Risposta CANCEL_REJECTED `er05c-00000058` (order_already_filled)
  - Risposta CANCEL_REJECTED `er05c-00000059` (order_already_filled)
  - Risposta CANCEL_REJECTED `er05c-00000060` (order_already_filled)
- Saldi: USDT 399.5023 · ETH 0.23543 · costo medio 2544.5237 · P&L realizzato -1.4405 · fee 1.9983 · equity@mid 997.9407; disponibile USDT 128.675 / ETH 0.11741; ordini attivi 6

### t+00081.0s · ciclo 81 · decisione locale 18:08:07.859 UTC
- Frontiera Paper exchange 18:08:05.577 → 18:08:06.576; compensazione 2458 ms; ammessi 3 trade, 339 livelli, 10 top; differiti 699; non ancora disponibili 77547
- Mercato visto a D: bid 2541.96 (104.38378) / ask 2541.97 (0.00118), pubblicato 18:08:07.600, età 26 ms
- Quote Engine (quote_generated): BID 2541.95, 2541.94, 2541.93 | ASK 2541.98, 2541.99, 2542.0
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 6
  - Paper 18:08:06.045: PLACE_ARRIVAL `er05c-00000061` ASK 2541.92 (top Paper 2541.89/2541.9)
  - Paper 18:08:06.045: PLACE_ARRIVAL `er05c-00000062` ASK 2541.93 (top Paper 2541.89/2541.9)
  - Paper 18:08:06.045: PLACE_ARRIVAL `er05c-00000063` BID 2541.86 (top Paper 2541.89/2541.9)
  - Paper 18:08:06.045: PLACE_ARRIVAL `er05c-00000064` BID 2541.87 (top Paper 2541.89/2541.9)
  - Paper 18:08:06.045: PLACE_ARRIVAL `er05c-00000065` BID 2541.88 (top Paper 2541.89/2541.9)
  - Paper 18:08:06.055: ORDER_ACK `er05c-00000061`
  - Paper 18:08:06.055: ORDER_ACK `er05c-00000062`
  - Paper 18:08:06.055: ORDER_ACK `er05c-00000063`
  - Paper 18:08:06.055: ORDER_ACK `er05c-00000064`
  - Paper 18:08:06.055: ORDER_ACK `er05c-00000065`
- Saldi: USDT 399.5023 · ETH 0.23543 · costo medio 2544.5237 · P&L realizzato -1.4405 · fee 1.9983 · equity@mid 997.9571; disponibile USDT 128.675 / ETH 0.11741; ordini attivi 6

### t+00082.0s · ciclo 82 · decisione locale 18:08:08.859 UTC
- Frontiera Paper exchange 18:08:06.576 → 18:08:07.576; compensazione 2459 ms; ammessi 3 trade, 615 livelli, 10 top; differiti 362; non ancora disponibili 77256
- Mercato visto a D: bid 2541.96 (100.98378) / ask 2541.97 (0.00118), pubblicato 18:08:08.600, età 26 ms
- Quote Engine (quote_generated): BID 2541.95, 2541.94, 2541.93 | ASK 2541.98, 2541.99, 2542.0
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 6
  - CANCEL ASK 2541.92 × 0.03934 `er05c-00000061`
  - CANCEL ASK 2541.93 × 0.03934 `er05c-00000062`
  - CANCEL BID 2541.86 × 0.02776 `er05c-00000063`
  - CANCEL BID 2541.87 × 0.03934 `er05c-00000064`
  - CANCEL BID 2541.88 × 0.03934 `er05c-00000065`
  - Paper 18:08:07.045: PLACE_ARRIVAL `er05c-00000066` ASK 2541.91 (top Paper 2541.89/2541.9)
  - Paper 18:08:07.055: ORDER_ACK `er05c-00000066`
- Saldi: USDT 399.5023 · ETH 0.23543 · costo medio 2544.5237 · P&L realizzato -1.4405 · fee 1.9983 · equity@mid 997.9571; disponibile USDT 128.675 / ETH 0.11741; ordini attivi 6

### t+00083.0s · ciclo 83 · decisione locale 18:08:09.859 UTC
- Frontiera Paper exchange 18:08:07.576 → 18:08:08.576; compensazione 2459 ms; ammessi 9 trade, 318 livelli, 10 top; differiti 300; non ancora disponibili 76981
- Mercato visto a D: bid 2541.96 (100.98378) / ask 2541.97 (0.00118), pubblicato 18:08:09.600, età 25 ms
- Quote Engine (quote_generated): BID 2541.95, 2541.94, 2541.93 | ASK 2541.98, 2541.99, 2542.0
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 6
  - CANCEL ASK 2541.91 × 0.03934 `er05c-00000066`
  - **FILL** ASK 0.03934 @ 2541.91 `er05c-00000066` fill `paper:er05c:fill-00000034` causa THROUGH
  - **FILL** ASK 0.03934 @ 2541.92 `er05c-00000061` fill `paper:er05c:fill-00000035` causa THROUGH
  - **FILL** ASK 0.03934 @ 2541.93 `er05c-00000062` fill `paper:er05c:fill-00000036` causa THROUGH
- Saldi: USDT 699.1997 · ETH 0.11741 · costo medio 2544.5237 · P&L realizzato -2.0478 · fee 2.2983 · equity@mid 997.6518; disponibile USDT 428.3724 / ETH 0.11741; ordini attivi 3

### t+00084.0s · ciclo 84 · decisione locale 18:08:10.859 UTC
- Frontiera Paper exchange 18:08:08.576 → 18:08:09.576; compensazione 2459 ms; ammessi 3 trade, 269 livelli, 10 top; differiti 248; non ancora disponibili 76751
- Mercato visto a D: bid 2541.96 (100.98378) / ask 2541.97 (0.00118), pubblicato 18:08:10.600, età 30 ms
- Quote Engine (quote_generated): BID 2541.95, 2541.94, 2541.93 | ASK 2541.98, 2541.99, 2542.0
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 3, REPLACE 3
  - PLACE ASK 2541.98 × 0.03913 `er05c-00000067`
  - PLACE ASK 2541.99 × 0.03913 `er05c-00000068`
  - PLACE ASK 2542.0 × 0.03913 `er05c-00000069`
  - Paper 18:08:09.065: CANCEL_ARRIVAL `er05c-00000061`
  - Paper 18:08:09.065: CANCEL_ARRIVAL `er05c-00000062`
  - Paper 18:08:09.065: CANCEL_ARRIVAL `er05c-00000063`
  - Paper 18:08:09.065: CANCEL_ARRIVAL `er05c-00000064`
  - Paper 18:08:09.065: CANCEL_ARRIVAL `er05c-00000065`
  - Paper 18:08:09.095: CANCEL_EFFECTIVE `er05c-00000061`
  - Paper 18:08:09.095: CANCEL_EFFECTIVE `er05c-00000062`
  - Paper 18:08:09.095: CANCEL_EFFECTIVE `er05c-00000063`
  - Paper 18:08:09.095: CANCEL_EFFECTIVE `er05c-00000064`
  - Paper 18:08:09.095: CANCEL_EFFECTIVE `er05c-00000065`
  - Risposta CANCEL_REJECTED `er05c-00000061` (order_already_filled)
  - Risposta CANCEL_REJECTED `er05c-00000062` (order_already_filled)
  - Risposta CANCEL_CONFIRMED `er05c-00000063`
  - Risposta CANCEL_CONFIRMED `er05c-00000064`
  - Risposta CANCEL_CONFIRMED `er05c-00000065`
- Saldi: USDT 699.1997 · ETH 0.11741 · costo medio 2544.5237 · P&L realizzato -2.0478 · fee 2.2983 · equity@mid 997.6518; disponibile USDT 699.1997 / ETH 0.00002; ordini attivi 3

### t+00085.0s · ciclo 85 · decisione locale 18:08:11.859 UTC
- Frontiera Paper exchange 18:08:09.576 → 18:08:10.576; compensazione 2460 ms; ammessi 4 trade, 208 livelli, 10 top; differiti 558; non ancora disponibili 76219
- Mercato visto a D: bid 2542.37 (2.45064) / ask 2542.38 (4.10556), pubblicato 18:08:11.600, età 24 ms
- Quote Engine (quote_generated): BID 2542.36, 2542.35, 2542.34 | ASK 2542.39, 2542.4, 2542.41
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 3, REPLACE 3
  - PLACE BID 2542.34 × 0.03933 `er05c-00000070`
  - PLACE BID 2542.35 × 0.03933 `er05c-00000071`
  - PLACE BID 2542.36 × 0.03933 `er05c-00000072`
  - Paper 18:08:10.065: CANCEL_ARRIVAL `er05c-00000066`
  - Paper 18:08:10.095: CANCEL_EFFECTIVE `er05c-00000066`
  - Risposta CANCEL_REJECTED `er05c-00000066` (order_already_filled)
- Saldi: USDT 699.1997 · ETH 0.11741 · costo medio 2544.5237 · P&L realizzato -2.0478 · fee 2.2983 · equity@mid 997.7; disponibile USDT 398.9279 / ETH 0.00002; ordini attivi 6

### t+00086.0s · ciclo 86 · decisione locale 18:08:12.859 UTC
- Frontiera Paper exchange 18:08:10.576 → 18:08:11.576; compensazione 2460 ms; ammessi 4 trade, 518 livelli, 10 top; differiti 326; non ancora disponibili 75919
- Mercato visto a D: bid 2542.37 (2.45064) / ask 2542.38 (4.10556), pubblicato 18:08:12.600, età 25 ms
- Quote Engine (quote_generated): BID 2542.36, 2542.35, 2542.34 | ASK 2542.39, 2542.4, 2542.41
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 3, REPLACE 3
  - Paper 18:08:11.045: PLACE_ARRIVAL `er05c-00000067` ASK 2541.98 (top Paper 2541.96/2541.97)
  - Paper 18:08:11.045: PLACE_ARRIVAL `er05c-00000068` ASK 2541.99 (top Paper 2541.96/2541.97)
  - Paper 18:08:11.045: PLACE_ARRIVAL `er05c-00000069` ASK 2542.0 (top Paper 2541.96/2541.97)
  - Paper 18:08:11.055: ORDER_ACK `er05c-00000067`
  - Paper 18:08:11.055: ORDER_ACK `er05c-00000068`
  - Paper 18:08:11.055: ORDER_ACK `er05c-00000069`
- Saldi: USDT 699.1997 · ETH 0.11741 · costo medio 2544.5237 · P&L realizzato -2.0478 · fee 2.2983 · equity@mid 997.7; disponibile USDT 398.9279 / ETH 0.00002; ordini attivi 6

### t+00087.0s · ciclo 87 · decisione locale 18:08:13.859 UTC
- Frontiera Paper exchange 18:08:11.576 → 18:08:12.576; compensazione 2460 ms; ammessi 6 trade, 281 livelli, 10 top; differiti 326; non ancora disponibili 75622
- Mercato visto a D: bid 2542.37 (2.45064) / ask 2542.38 (46.22764), pubblicato 18:08:13.600, età 25 ms
- Quote Engine (quote_generated): BID 2542.36, 2542.35, 2542.34 | ASK 2542.39, 2542.4, 2542.41
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 3, REPLACE 3
  - CANCEL ASK 2541.98 × 0.03913 `er05c-00000067`
  - CANCEL ASK 2541.99 × 0.03913 `er05c-00000068`
  - CANCEL ASK 2542.0 × 0.03913 `er05c-00000069`
  - Paper 18:08:12.046: PLACE_ARRIVAL `er05c-00000070` BID 2542.34 (top Paper 2542.37/2542.38)
  - Paper 18:08:12.046: PLACE_ARRIVAL `er05c-00000071` BID 2542.35 (top Paper 2542.37/2542.38)
  - Paper 18:08:12.046: PLACE_ARRIVAL `er05c-00000072` BID 2542.36 (top Paper 2542.37/2542.38)
  - Paper 18:08:12.056: ORDER_ACK `er05c-00000070`
  - Paper 18:08:12.056: ORDER_ACK `er05c-00000071`
  - Paper 18:08:12.056: ORDER_ACK `er05c-00000072`
  - **FILL** ASK 0.03913 @ 2541.98 `er05c-00000067` fill `paper:er05c:fill-00000037` causa THROUGH
  - **FILL** ASK 0.03913 @ 2541.99 `er05c-00000068` fill `paper:er05c:fill-00000038` causa THROUGH
  - **FILL** ASK 0.03913 @ 2542.0 `er05c-00000069` fill `paper:er05c:fill-00000039` causa THROUGH
- Saldi: USDT 997.3055 · ETH 0.00002 · costo medio 2544.5237 · P&L realizzato -2.6436 · fee 2.5967 · equity@mid 997.3564; disponibile USDT 697.0337 / ETH 0.00002; ordini attivi 3

### t+00089.0s · ciclo 89 · decisione locale 18:08:15.859 UTC
- Frontiera Paper exchange 18:08:13.576 → 18:08:14.576; compensazione 2460 ms; ammessi 4 trade, 220 livelli, 10 top; differiti 270; non ancora disponibili 75139
- Mercato visto a D: bid 2542.37 (2.33164) / ask 2542.38 (46.22764), pubblicato 18:08:15.600, età 25 ms
- Quote Engine (quote_generated): BID 2542.36, 2542.35, 2542.34 | ASK nessuno
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 3
  - Paper 18:08:14.066: CANCEL_ARRIVAL `er05c-00000067`
  - Paper 18:08:14.066: CANCEL_ARRIVAL `er05c-00000068`
  - Paper 18:08:14.066: CANCEL_ARRIVAL `er05c-00000069`
  - Paper 18:08:14.096: CANCEL_EFFECTIVE `er05c-00000067`
  - Paper 18:08:14.096: CANCEL_EFFECTIVE `er05c-00000068`
  - Paper 18:08:14.096: CANCEL_EFFECTIVE `er05c-00000069`
  - Risposta CANCEL_REJECTED `er05c-00000067` (order_already_filled)
  - Risposta CANCEL_REJECTED `er05c-00000068` (order_already_filled)
  - Risposta CANCEL_REJECTED `er05c-00000069` (order_already_filled)
- Saldi: USDT 997.3055 · ETH 0.00002 · costo medio 2544.5237 · P&L realizzato -2.6436 · fee 2.5967 · equity@mid 997.3564; disponibile USDT 697.0337 / ETH 0.00002; ordini attivi 3

### t+00090.0s · ciclo 90 · decisione locale 18:08:16.859 UTC
- Frontiera Paper exchange 18:08:14.576 → 18:08:15.576; compensazione 2460 ms; ammessi 4 trade, 237 livelli, 10 top; differiti 271; non ancora disponibili 74887
- Mercato visto a D: bid 2542.37 (2.33164) / ask 2542.38 (42.12208), pubblicato 18:08:16.600, età 25 ms
- Quote Engine (quote_generated): BID 2542.36, 2542.35, 2542.34 | ASK nessuno
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 3
- Saldi: USDT 997.3055 · ETH 0.00002 · costo medio 2544.5237 · P&L realizzato -2.6436 · fee 2.5967 · equity@mid 997.3564; disponibile USDT 697.0337 / ETH 0.00002; ordini attivi 3

### t+00092.0s · ciclo 92 · decisione locale 18:08:18.859 UTC
- Frontiera Paper exchange 18:08:16.575 → 18:08:17.575; compensazione 2461 ms; ammessi 6 trade, 191 livelli, 10 top; differiti 648; non ancora disponibili 74060
- Mercato visto a D: bid 2542.02 (0.07358) / ask 2542.03 (7.50556), pubblicato 18:08:18.600, età 24 ms
- Quote Engine (quote_generated): BID 2542.01, 2542.0, 2541.99 | ASK nessuno
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 3
  - CANCEL BID 2542.34 × 0.03933 `er05c-00000070`
  - CANCEL BID 2542.35 × 0.03933 `er05c-00000071`
  - CANCEL BID 2542.36 × 0.03933 `er05c-00000072`
- Saldi: USDT 997.3055 · ETH 0.00002 · costo medio 2544.5237 · P&L realizzato -2.6436 · fee 2.5967 · equity@mid 997.3564; disponibile USDT 697.0337 / ETH 0.00002; ordini attivi 3

### t+00094.0s · ciclo 94 · decisione locale 18:08:20.859 UTC
- Frontiera Paper exchange 18:08:18.575 → 18:08:19.575; compensazione 2461 ms; ammessi 6 trade, 435 livelli, 10 top; differiti 391; non ancora disponibili 73251
- Mercato visto a D: bid 2541.93 (1.19985) / ask 2541.95 (0.0607), pubblicato 18:08:20.600, età 23 ms
- Quote Engine (quote_generated): BID 2541.92, 2541.9, 2541.88 | ASK nessuno
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 3
  - Paper 18:08:19.066: CANCEL_ARRIVAL `er05c-00000070`
  - Paper 18:08:19.066: CANCEL_ARRIVAL `er05c-00000071`
  - Paper 18:08:19.066: CANCEL_ARRIVAL `er05c-00000072`
  - Paper 18:08:19.096: CANCEL_EFFECTIVE `er05c-00000070`
  - Paper 18:08:19.096: CANCEL_EFFECTIVE `er05c-00000071`
  - Paper 18:08:19.096: CANCEL_EFFECTIVE `er05c-00000072`
  - **FILL** BID 0.03933 @ 2542.36 `er05c-00000072` fill `paper:er05c:fill-00000040` causa THROUGH
  - **FILL** BID 0.03933 @ 2542.35 `er05c-00000071` fill `paper:er05c:fill-00000041` causa THROUGH
  - **FILL** BID 0.0272 @ 2542.34 `er05c-00000070` fill `paper:er05c:fill-00000042` causa THROUGH
  - **FILL** BID 0.01213 @ 2542.34 `er05c-00000070` fill `paper:er05c:fill-00000043` causa THROUGH
  - Risposta CANCEL_REJECTED `er05c-00000070` (order_already_filled)
  - Risposta CANCEL_REJECTED `er05c-00000071` (order_already_filled)
  - Risposta CANCEL_REJECTED `er05c-00000072` (order_already_filled)
- Saldi: USDT 697.0337 · ETH 0.11801 · costo medio 2544.8923 · P&L realizzato -2.6436 · fee 2.8967 · equity@mid 997.008; disponibile USDT 697.0337 / ETH 0.11801; ordini attivi 0

### t+00095.0s · ciclo 95 · decisione locale 18:08:21.859 UTC
- Frontiera Paper exchange 18:08:19.575 → 18:08:20.575; compensazione 2462 ms; ammessi 6 trade, 350 livelli, 10 top; differiti 570; non ancora disponibili 72706
- Mercato visto a D: bid 2542.08 (7.50556) / ask 2542.09 (3.15692), pubblicato 18:08:21.600, età 24 ms
- Quote Engine (quote_generated): BID 2542.07, 2542.06, 2542.05 | ASK 2542.1, 2542.11, 2542.12
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 6
  - PLACE ASK 2542.1 × 0.03933 `er05c-00000073`
  - PLACE ASK 2542.11 × 0.03933 `er05c-00000074`
  - PLACE ASK 2542.12 × 0.03933 `er05c-00000075`
  - PLACE BID 2542.05 × 0.03933 `er05c-00000076`
  - PLACE BID 2542.06 × 0.03933 `er05c-00000077`
  - PLACE BID 2542.07 × 0.03933 `er05c-00000078`
- Saldi: USDT 697.0337 · ETH 0.11801 · costo medio 2544.8923 · P&L realizzato -2.6436 · fee 2.8967 · equity@mid 997.0251; disponibile USDT 396.7961 / ETH 0.00002; ordini attivi 6

### t+00097.0s · ciclo 97 · decisione locale 18:08:23.859 UTC
- Frontiera Paper exchange 18:08:21.575 → 18:08:22.575; compensazione 2462 ms; ammessi 6 trade, 463 livelli, 10 top; differiti 511; non ancora disponibili 71765
- Mercato visto a D: bid 2542.29 (0.0171) / ask 2542.35 (17.06393), pubblicato 18:08:23.600, età 22 ms
- Quote Engine (quote_generated): BID 2542.26, 2542.2, 2542.14 | ASK 2542.38, 2542.44, 2542.5
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 6
  - Paper 18:08:22.047: PLACE_ARRIVAL `er05c-00000073` ASK 2542.1 (top Paper 2542.08/2542.09)
  - Paper 18:08:22.047: PLACE_ARRIVAL `er05c-00000074` ASK 2542.11 (top Paper 2542.08/2542.09)
  - Paper 18:08:22.047: PLACE_ARRIVAL `er05c-00000075` ASK 2542.12 (top Paper 2542.08/2542.09)
  - Paper 18:08:22.047: PLACE_ARRIVAL `er05c-00000076` BID 2542.05 (top Paper 2542.08/2542.09)
  - Paper 18:08:22.047: PLACE_ARRIVAL `er05c-00000077` BID 2542.06 (top Paper 2542.08/2542.09)
  - Paper 18:08:22.047: PLACE_ARRIVAL `er05c-00000078` BID 2542.07 (top Paper 2542.08/2542.09)
  - Paper 18:08:22.057: ORDER_ACK `er05c-00000073`
  - Paper 18:08:22.057: ORDER_ACK `er05c-00000074`
  - Paper 18:08:22.057: ORDER_ACK `er05c-00000075`
  - Paper 18:08:22.057: ORDER_ACK `er05c-00000076`
  - Paper 18:08:22.057: ORDER_ACK `er05c-00000077`
  - Paper 18:08:22.057: ORDER_ACK `er05c-00000078`
- Saldi: USDT 697.0337 · ETH 0.11801 · costo medio 2544.8923 · P&L realizzato -2.6436 · fee 2.8967 · equity@mid 997.0529; disponibile USDT 396.7961 / ETH 0.00002; ordini attivi 6

### t+00098.0s · ciclo 98 · decisione locale 18:08:24.859 UTC
- Frontiera Paper exchange 18:08:22.575 → 18:08:23.575; compensazione 2462 ms; ammessi 5 trade, 422 livelli, 10 top; differiti 435; non ancora disponibili 71404
- Mercato visto a D: bid 2542.31 (4.12266) / ask 2542.32 (17.06874), pubblicato 18:08:24.600, età 26 ms
- Quote Engine (quote_generated): BID 2542.3, 2542.29, 2542.28 | ASK 2542.33, 2542.34, 2542.35
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 6
  - CANCEL ASK 2542.1 × 0.03933 `er05c-00000073`
  - CANCEL ASK 2542.11 × 0.03933 `er05c-00000074`
  - CANCEL ASK 2542.12 × 0.03933 `er05c-00000075`
  - CANCEL BID 2542.05 × 0.03933 `er05c-00000076`
  - CANCEL BID 2542.06 × 0.03933 `er05c-00000077`
  - CANCEL BID 2542.07 × 0.03933 `er05c-00000078`
  - **FILL** ASK 0.03933 @ 2542.1 `er05c-00000073` fill `paper:er05c:fill-00000044` causa THROUGH
  - **FILL** ASK 0.03933 @ 2542.11 `er05c-00000074` fill `paper:er05c:fill-00000045` causa THROUGH
  - **FILL** ASK 0.03331 @ 2542.12 `er05c-00000075` fill `paper:er05c:fill-00000046` causa THROUGH
- Saldi: USDT 981.389 · ETH 0.00604 · costo medio 2544.8923 · P&L realizzato -3.2398 · fee 3.1813 · equity@mid 996.7446; disponibile USDT 681.1514 / ETH 0.00002; ordini attivi 4

### t+00099.0s · ciclo 99 · decisione locale 18:08:25.859 UTC
- Frontiera Paper exchange 18:08:23.575 → 18:08:24.575; compensazione 2462 ms; ammessi 4 trade, 401 livelli, 10 top; differiti 388; non ancora disponibili 71036
- Mercato visto a D: bid 2542.31 (0.0171) / ask 2542.32 (11.57143), pubblicato 18:08:25.600, età 24 ms
- Quote Engine (quote_generated): BID 2542.3, 2542.29, 2542.28 | ASK 2542.33, 2542.34, 2542.35
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 2, REPLACE 4
  - **FILL** ASK 0.00602 @ 2542.12 `er05c-00000075` fill `paper:er05c:fill-00000047` causa THROUGH
- Saldi: USDT 996.6773 · ETH 0.00002 · costo medio 2544.8923 · P&L realizzato -3.2718 · fee 3.1966 · equity@mid 996.7281; disponibile USDT 696.4397 / ETH 0.00002; ordini attivi 3

### t+00100.0s · ciclo 100 · decisione locale 18:08:26.859 UTC
- Frontiera Paper exchange 18:08:24.575 → 18:08:25.575; compensazione 2462 ms; ammessi 5 trade, 345 livelli, 10 top; differiti 310; non ancora disponibili 70754
- Mercato visto a D: bid 2542.31 (0.0171) / ask 2542.32 (25.90926), pubblicato 18:08:26.600, età 25 ms
- Quote Engine (quote_generated): BID 2542.3, 2542.29, 2542.28 | ASK nessuno
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 3
  - Paper 18:08:25.067: CANCEL_ARRIVAL `er05c-00000073`
  - Paper 18:08:25.067: CANCEL_ARRIVAL `er05c-00000074`
  - Paper 18:08:25.067: CANCEL_ARRIVAL `er05c-00000075`
  - Paper 18:08:25.067: CANCEL_ARRIVAL `er05c-00000076`
  - Paper 18:08:25.067: CANCEL_ARRIVAL `er05c-00000077`
  - Paper 18:08:25.067: CANCEL_ARRIVAL `er05c-00000078`
  - Paper 18:08:25.097: CANCEL_EFFECTIVE `er05c-00000073`
  - Paper 18:08:25.097: CANCEL_EFFECTIVE `er05c-00000074`
  - Paper 18:08:25.097: CANCEL_EFFECTIVE `er05c-00000075`
  - Paper 18:08:25.097: CANCEL_EFFECTIVE `er05c-00000076`
  - Paper 18:08:25.097: CANCEL_EFFECTIVE `er05c-00000077`
  - Paper 18:08:25.097: CANCEL_EFFECTIVE `er05c-00000078`
  - Risposta CANCEL_REJECTED `er05c-00000073` (order_already_filled)
  - Risposta CANCEL_REJECTED `er05c-00000074` (order_already_filled)
  - Risposta CANCEL_REJECTED `er05c-00000075` (order_already_filled)
  - Risposta CANCEL_CONFIRMED `er05c-00000076`
  - Risposta CANCEL_CONFIRMED `er05c-00000077`
  - Risposta CANCEL_CONFIRMED `er05c-00000078`
- Saldi: USDT 996.6773 · ETH 0.00002 · costo medio 2544.8923 · P&L realizzato -3.2718 · fee 3.1966 · equity@mid 996.7281; disponibile USDT 996.6773 / ETH 0.00002; ordini attivi 0

### t+00101.0s · ciclo 101 · decisione locale 18:08:27.859 UTC
- Frontiera Paper exchange 18:08:25.575 → 18:08:26.574; compensazione 2462 ms; ammessi 4 trade, 276 livelli, 10 top; differiti 267; non ancora disponibili 70507
- Mercato visto a D: bid 2542.31 (0.0171) / ask 2542.32 (25.90926), pubblicato 18:08:27.600, età 24 ms
- Quote Engine (quote_generated): BID 2542.3, 2542.29, 2542.28 | ASK nessuno
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 3
  - PLACE BID 2542.28 × 0.03933 `er05c-00000079`
  - PLACE BID 2542.29 × 0.03933 `er05c-00000080`
  - PLACE BID 2542.3 × 0.03933 `er05c-00000081`
- Saldi: USDT 996.6773 · ETH 0.00002 · costo medio 2544.8923 · P&L realizzato -3.2718 · fee 3.1966 · equity@mid 996.7281; disponibile USDT 696.4125 / ETH 0.00002; ordini attivi 3

### t+00103.0s · ciclo 103 · decisione locale 18:08:29.859 UTC
- Frontiera Paper exchange 18:08:27.574 → 18:08:28.574; compensazione 2463 ms; ammessi 3 trade, 231 livelli, 10 top; differiti 370; non ancora disponibili 69921
- Mercato visto a D: bid 2542.31 (4.12266) / ask 2542.32 (56.45731), pubblicato 18:08:29.600, età 24 ms
- Quote Engine (quote_generated): BID 2542.3, 2542.29, 2542.28 | ASK nessuno
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 3
  - Paper 18:08:28.047: PLACE_ARRIVAL `er05c-00000079` BID 2542.28 (top Paper 2542.31/2542.32)
  - Paper 18:08:28.047: PLACE_ARRIVAL `er05c-00000080` BID 2542.29 (top Paper 2542.31/2542.32)
  - Paper 18:08:28.047: PLACE_ARRIVAL `er05c-00000081` BID 2542.3 (top Paper 2542.31/2542.32)
  - Paper 18:08:28.057: ORDER_ACK `er05c-00000079`
  - Paper 18:08:28.057: ORDER_ACK `er05c-00000080`
  - Paper 18:08:28.057: ORDER_ACK `er05c-00000081`
- Saldi: USDT 996.6773 · ETH 0.00002 · costo medio 2544.8923 · P&L realizzato -3.2718 · fee 3.1966 · equity@mid 996.7281; disponibile USDT 696.4125 / ETH 0.00002; ordini attivi 3

### t+00104.0s · ciclo 104 · decisione locale 18:08:30.859 UTC
- Frontiera Paper exchange 18:08:28.574 → 18:08:29.574; compensazione 2463 ms; ammessi 3 trade, 327 livelli, 10 top; differiti 685; non ancora disponibili 69266
- Mercato visto a D: bid 2542.51 (2.45064) / ask 2542.52 (0.02772), pubblicato 18:08:30.600, età 24 ms
- Quote Engine (quote_generated): BID 2542.5, 2542.49, 2542.48 | ASK nessuno
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 3
  - CANCEL BID 2542.28 × 0.03933 `er05c-00000079`
  - CANCEL BID 2542.29 × 0.03933 `er05c-00000080`
  - CANCEL BID 2542.3 × 0.03933 `er05c-00000081`
- Saldi: USDT 996.6773 · ETH 0.00002 · costo medio 2544.8923 · P&L realizzato -3.2718 · fee 3.1966 · equity@mid 996.7281; disponibile USDT 696.4125 / ETH 0.00002; ordini attivi 3

### t+00106.0s · ciclo 106 · decisione locale 18:08:32.859 UTC
- Frontiera Paper exchange 18:08:30.574 → 18:08:31.574; compensazione 2464 ms; ammessi 6 trade, 336 livelli, 10 top; differiti 305; non ancora disponibili 68660
- Mercato visto a D: bid 2542.51 (2.45064) / ask 2542.52 (0.02772), pubblicato 18:08:32.600, età 26 ms
- Quote Engine (quote_generated): BID 2542.5, 2542.49, 2542.48 | ASK nessuno
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 3
  - Paper 18:08:31.067: CANCEL_ARRIVAL `er05c-00000079`
  - Paper 18:08:31.067: CANCEL_ARRIVAL `er05c-00000080`
  - Paper 18:08:31.067: CANCEL_ARRIVAL `er05c-00000081`
  - Paper 18:08:31.097: CANCEL_EFFECTIVE `er05c-00000079`
  - Paper 18:08:31.097: CANCEL_EFFECTIVE `er05c-00000080`
  - Paper 18:08:31.097: CANCEL_EFFECTIVE `er05c-00000081`
  - Risposta CANCEL_CONFIRMED `er05c-00000079`
  - Risposta CANCEL_CONFIRMED `er05c-00000080`
  - Risposta CANCEL_CONFIRMED `er05c-00000081`
- Saldi: USDT 996.6773 · ETH 0.00002 · costo medio 2544.8923 · P&L realizzato -3.2718 · fee 3.1966 · equity@mid 996.7281; disponibile USDT 996.6773 / ETH 0.00002; ordini attivi 0

### t+00107.0s · ciclo 107 · decisione locale 18:08:33.859 UTC
- Frontiera Paper exchange 18:08:31.574 → 18:08:32.574; compensazione 2464 ms; ammessi 6 trade, 265 livelli, 9 top; differiti 338; non ancora disponibili 68347
- Mercato visto a D: bid 2542.51 (2.45064) / ask 2542.52 (0.02772), pubblicato 18:08:33.600, età 24 ms
- Quote Engine (quote_generated): BID 2542.5, 2542.49, 2542.48 | ASK nessuno
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 3
  - PLACE BID 2542.48 × 0.03933 `er05c-00000082`
  - PLACE BID 2542.49 × 0.03933 `er05c-00000083`
  - PLACE BID 2542.5 × 0.03933 `er05c-00000084`
- Saldi: USDT 996.6773 · ETH 0.00002 · costo medio 2544.8923 · P&L realizzato -3.2718 · fee 3.1966 · equity@mid 996.7281; disponibile USDT 696.3889 / ETH 0.00002; ordini attivi 3

### t+00109.0s · ciclo 109 · decisione locale 18:08:35.859 UTC
- Frontiera Paper exchange 18:08:33.574 → 18:08:34.574; compensazione 2464 ms; ammessi 4 trade, 246 livelli, 10 top; differiti 265; non ancora disponibili 67846
- Mercato visto a D: bid 2542.51 (2.45064) / ask 2542.52 (0.02772), pubblicato 18:08:35.600, età 24 ms
- Quote Engine (quote_generated): BID 2542.5, 2542.49, 2542.48 | ASK nessuno
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 3
  - Paper 18:08:34.048: PLACE_ARRIVAL `er05c-00000082` BID 2542.48 (top Paper 2542.51/2542.52)
  - Paper 18:08:34.048: PLACE_ARRIVAL `er05c-00000083` BID 2542.49 (top Paper 2542.51/2542.52)
  - Paper 18:08:34.048: PLACE_ARRIVAL `er05c-00000084` BID 2542.5 (top Paper 2542.51/2542.52)
  - Paper 18:08:34.058: ORDER_ACK `er05c-00000082`
  - Paper 18:08:34.058: ORDER_ACK `er05c-00000083`
  - Paper 18:08:34.058: ORDER_ACK `er05c-00000084`
- Saldi: USDT 996.6773 · ETH 0.00002 · costo medio 2544.8923 · P&L realizzato -3.2718 · fee 3.1966 · equity@mid 996.7281; disponibile USDT 696.3889 / ETH 0.00002; ordini attivi 3

### t+00118.0s · ciclo 118 · decisione locale 18:08:44.859 UTC
- Frontiera Paper exchange 18:08:42.573 → 18:08:43.573; compensazione 2466 ms; ammessi 3 trade, 296 livelli, 10 top; differiti 706; non ancora disponibili 65197
- Mercato visto a D: bid 2542.12 (1.26066) / ask 2542.21 (0.0607), pubblicato 18:08:44.600, età 23 ms
- Quote Engine (quote_generated): BID 2542.07, 2541.98, 2541.89 | ASK nessuno
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 3
  - CANCEL BID 2542.48 × 0.03933 `er05c-00000082`
  - CANCEL BID 2542.49 × 0.03933 `er05c-00000083`
  - CANCEL BID 2542.5 × 0.03933 `er05c-00000084`
- Saldi: USDT 996.6773 · ETH 0.00002 · costo medio 2544.8923 · P&L realizzato -3.2718 · fee 3.1966 · equity@mid 996.7281; disponibile USDT 696.3889 / ETH 0.00002; ordini attivi 3

### t+00119.0s · ciclo 119 · decisione locale 18:08:45.859 UTC
- Frontiera Paper exchange 18:08:43.573 → 18:08:44.573; compensazione 2466 ms; ammessi 4 trade, 642 livelli, 10 top; differiti 860; non ancora disponibili 64387
- Mercato visto a D: bid 2541.78 (1.26066) / ask 2541.84 (2.45064), pubblicato 18:08:45.600, età 23 ms
- Quote Engine (quote_generated): BID 2541.75, 2541.69, 2541.63 | ASK nessuno
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 3
  - **FILL** BID 0.03021 @ 2542.5 `er05c-00000084` fill `paper:er05c:fill-00000048` causa THROUGH
- Saldi: USDT 919.7916 · ETH 0.03023 · costo medio 2545.0424 · P&L realizzato -3.2718 · fee 3.2734 · equity@mid 996.6305; disponibile USDT 696.3889 / ETH 0.03023; ordini attivi 3

### t+00120.0s · ciclo 120 · decisione locale 18:08:46.859 UTC
- Frontiera Paper exchange 18:08:44.573 → 18:08:45.573; compensazione 2466 ms; ammessi 9 trade, 695 livelli, 10 top; differiti 794; non ancora disponibili 63739
- Mercato visto a D: bid 2541.68 (1.26066) / ask 2541.69 (3.4), pubblicato 18:08:46.600, età 25 ms
- Quote Engine (quote_generated): BID 2541.67, 2541.66, 2541.65 | ASK 2541.7, 2541.71, 2541.72
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 3, REPLACE 3
  - PLACE ASK 2541.7 × 0.01007 `er05c-00000085`
  - PLACE ASK 2541.71 × 0.01007 `er05c-00000086`
  - PLACE ASK 2541.72 × 0.01007 `er05c-00000087`
  - Paper 18:08:45.069: CANCEL_ARRIVAL `er05c-00000082`
  - Paper 18:08:45.069: CANCEL_ARRIVAL `er05c-00000083`
  - Paper 18:08:45.069: CANCEL_ARRIVAL `er05c-00000084`
  - Paper 18:08:45.099: CANCEL_EFFECTIVE `er05c-00000082`
  - Paper 18:08:45.099: CANCEL_EFFECTIVE `er05c-00000083`
  - Paper 18:08:45.099: CANCEL_EFFECTIVE `er05c-00000084`
  - **FILL** BID 0.00912 @ 2542.5 `er05c-00000084` fill `paper:er05c:fill-00000049` causa THROUGH
  - **FILL** BID 0.03933 @ 2542.49 `er05c-00000083` fill `paper:er05c:fill-00000050` causa THROUGH
  - **FILL** BID 0.03933 @ 2542.48 `er05c-00000082` fill `paper:er05c:fill-00000051` causa THROUGH
  - Risposta CANCEL_REJECTED `er05c-00000082` (order_already_filled)
  - Risposta CANCEL_REJECTED `er05c-00000083` (order_already_filled)
  - Risposta CANCEL_REJECTED `er05c-00000084` (order_already_filled)
- Saldi: USDT 696.3889 · ETH 0.11801 · costo medio 2545.0325 · P&L realizzato -3.2718 · fee 3.4966 · equity@mid 996.3332; disponibile USDT 696.3889 / ETH 0.0878; ordini attivi 3

### t+00121.0s · ciclo 121 · decisione locale 18:08:47.859 UTC
- Frontiera Paper exchange 18:08:45.573 → 18:08:46.572; compensazione 2466 ms; ammessi 4 trade, 753 livelli, 10 top; differiti 387; non ancora disponibili 63379
- Mercato visto a D: bid 2541.68 (1.26066) / ask 2541.69 (3.4), pubblicato 18:08:47.600, età 25 ms
- Quote Engine (quote_generated): BID 2541.67, 2541.66, 2541.65 | ASK 2541.7, 2541.71, 2541.72
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 3, REPLACE 3
  - PLACE BID 2541.65 × 0.03934 `er05c-00000088`
  - PLACE BID 2541.66 × 0.03934 `er05c-00000089`
  - PLACE BID 2541.67 × 0.03934 `er05c-00000090`
- Saldi: USDT 696.3889 · ETH 0.11801 · costo medio 2545.0325 · P&L realizzato -3.2718 · fee 3.4966 · equity@mid 996.3332; disponibile USDT 396.1222 / ETH 0.0878; ordini attivi 6

### t+00122.0s · ciclo 122 · decisione locale 18:08:48.859 UTC
- Frontiera Paper exchange 18:08:46.572 → 18:08:47.572; compensazione 2467 ms; ammessi 4 trade, 300 livelli, 10 top; differiti 415; non ancora disponibili 63037
- Mercato visto a D: bid 2541.74 (1.19472) / ask 2541.75 (3.4607), pubblicato 18:08:48.600, età 25 ms
- Quote Engine (quote_generated): BID 2541.73, 2541.72, 2541.71 | ASK 2541.76, 2541.77, 2541.78
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 6
  - Paper 18:08:47.049: PLACE_ARRIVAL `er05c-00000085` ASK 2541.7 (top Paper 2541.68/2541.69)
  - Paper 18:08:47.049: PLACE_ARRIVAL `er05c-00000086` ASK 2541.71 (top Paper 2541.68/2541.69)
  - Paper 18:08:47.049: PLACE_ARRIVAL `er05c-00000087` ASK 2541.72 (top Paper 2541.68/2541.69)
  - Paper 18:08:47.059: ORDER_ACK `er05c-00000085`
  - Paper 18:08:47.059: ORDER_ACK `er05c-00000086`
  - Paper 18:08:47.059: ORDER_ACK `er05c-00000087`
- Saldi: USDT 696.3889 · ETH 0.11801 · costo medio 2545.0325 · P&L realizzato -3.2718 · fee 3.4966 · equity@mid 996.3402; disponibile USDT 396.1222 / ETH 0.0878; ordini attivi 6

### t+00123.0s · ciclo 123 · decisione locale 18:08:49.859 UTC
- Frontiera Paper exchange 18:08:47.572 → 18:08:48.572; compensazione 2467 ms; ammessi 6 trade, 373 livelli, 10 top; differiti 417; non ancora disponibili 62646
- Mercato visto a D: bid 2541.63 (1.19472) / ask 2541.68 (0.0607), pubblicato 18:08:49.600, età 25 ms
- Quote Engine (quote_generated): BID 2541.6, 2541.55, 2541.5 | ASK 2541.71, 2541.76, 2541.81
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 6
  - CANCEL ASK 2541.7 × 0.01007 `er05c-00000085`
  - CANCEL ASK 2541.71 × 0.01007 `er05c-00000086`
  - CANCEL ASK 2541.72 × 0.01007 `er05c-00000087`
  - Paper 18:08:48.049: PLACE_ARRIVAL `er05c-00000088` BID 2541.65 (top Paper 2541.68/2541.69)
  - Paper 18:08:48.049: PLACE_ARRIVAL `er05c-00000089` BID 2541.66 (top Paper 2541.68/2541.69)
  - Paper 18:08:48.049: PLACE_ARRIVAL `er05c-00000090` BID 2541.67 (top Paper 2541.68/2541.69)
  - Paper 18:08:48.059: ORDER_ACK `er05c-00000088`
  - Paper 18:08:48.059: ORDER_ACK `er05c-00000089`
  - Paper 18:08:48.059: ORDER_ACK `er05c-00000090`
- Saldi: USDT 696.3889 · ETH 0.11801 · costo medio 2545.0325 · P&L realizzato -3.2718 · fee 3.4966 · equity@mid 996.3296; disponibile USDT 396.1222 / ETH 0.0878; ordini attivi 6

### t+00124.0s · ciclo 124 · decisione locale 18:08:50.859 UTC
- Frontiera Paper exchange 18:08:48.572 → 18:08:49.572; compensazione 2467 ms; ammessi 7 trade, 369 livelli, 10 top; differiti 290; non ancora disponibili 62387
- Mercato visto a D: bid 2541.63 (1.19472) / ask 2541.68 (0.0607), pubblicato 18:08:50.600, età 24 ms
- Quote Engine (quote_generated): BID 2541.6, 2541.55, 2541.5 | ASK 2541.71, 2541.76, 2541.81
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 6
  - CANCEL BID 2541.65 × 0.03934 `er05c-00000088`
  - CANCEL BID 2541.66 × 0.03934 `er05c-00000089`
  - CANCEL BID 2541.67 × 0.03934 `er05c-00000090`
  - **FILL** ASK 0.00494 @ 2541.7 `er05c-00000085` fill `paper:er05c:fill-00000052` causa THROUGH
  - **FILL** ASK 0.00513 @ 2541.7 `er05c-00000085` fill `paper:er05c:fill-00000053` causa THROUGH
  - **FILL** ASK 0.01007 @ 2541.71 `er05c-00000086` fill `paper:er05c:fill-00000054` causa THROUGH
  - **FILL** ASK 0.01007 @ 2541.72 `er05c-00000087` fill `paper:er05c:fill-00000055` causa THROUGH
- Saldi: USDT 773.0972 · ETH 0.0878 · costo medio 2545.0325 · P&L realizzato -3.449 · fee 3.5734 · equity@mid 996.2545; disponibile USDT 472.8305 / ETH 0.0878; ordini attivi 3

### t+00125.0s · ciclo 125 · decisione locale 18:08:51.859 UTC
- Frontiera Paper exchange 18:08:49.572 → 18:08:50.572; compensazione 2468 ms; ammessi 3 trade, 258 livelli, 10 top; differiti 560; non ancora disponibili 61846
- Mercato visto a D: bid 2541.49 (1.19472) / ask 2541.6 (6.5562), pubblicato 18:08:51.600, età 25 ms
- Quote Engine (quote_generated): BID 2541.43, 2541.32, 2541.21 | ASK 2541.66, 2541.77, 2541.88
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 3, REPLACE 3
  - PLACE ASK 2541.66 × 0.02926 `er05c-00000091`
  - PLACE ASK 2541.77 × 0.02926 `er05c-00000092`
  - PLACE ASK 2541.88 × 0.02926 `er05c-00000093`
  - Paper 18:08:50.069: CANCEL_ARRIVAL `er05c-00000085`
  - Paper 18:08:50.069: CANCEL_ARRIVAL `er05c-00000086`
  - Paper 18:08:50.069: CANCEL_ARRIVAL `er05c-00000087`
  - Paper 18:08:50.099: CANCEL_EFFECTIVE `er05c-00000085`
  - Paper 18:08:50.099: CANCEL_EFFECTIVE `er05c-00000086`
  - Paper 18:08:50.099: CANCEL_EFFECTIVE `er05c-00000087`
  - **FILL** BID 0.03934 @ 2541.67 `er05c-00000090` fill `paper:er05c:fill-00000056` causa THROUGH
  - **FILL** BID 0.03934 @ 2541.66 `er05c-00000089` fill `paper:er05c:fill-00000057` causa THROUGH
  - **FILL** BID 0.03934 @ 2541.65 `er05c-00000088` fill `paper:er05c:fill-00000058` causa AT_PRICE
  - Risposta CANCEL_REJECTED `er05c-00000085` (order_already_filled)
  - Risposta CANCEL_REJECTED `er05c-00000086` (order_already_filled)
  - Risposta CANCEL_REJECTED `er05c-00000087` (order_already_filled)
- Saldi: USDT 472.8305 · ETH 0.20582 · costo medio 2544.5561 · P&L realizzato -3.449 · fee 3.8734 · equity@mid 995.9313; disponibile USDT 472.8305 / ETH 0.11804; ordini attivi 3

### t+00126.0s · ciclo 126 · decisione locale 18:08:52.859 UTC
- Frontiera Paper exchange 18:08:50.572 → 18:08:51.572; compensazione 2468 ms; ammessi 3 trade, 519 livelli, 10 top; differiti 310; non ancora disponibili 61564
- Mercato visto a D: bid 2541.49 (1.19472) / ask 2541.6 (6.5562), pubblicato 18:08:52.600, età 24 ms
- Quote Engine (quote_generated): BID 2541.43, 2541.32, 2541.21 | ASK 2541.66, 2541.77, 2541.88
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 3, REPLACE 3
  - PLACE BID 2541.21 × 0.03935 `er05c-00000094`
  - PLACE BID 2541.32 × 0.03934 `er05c-00000095`
  - PLACE BID 2541.43 × 0.03934 `er05c-00000096`
  - Paper 18:08:51.069: CANCEL_ARRIVAL `er05c-00000088`
  - Paper 18:08:51.069: CANCEL_ARRIVAL `er05c-00000089`
  - Paper 18:08:51.069: CANCEL_ARRIVAL `er05c-00000090`
  - Paper 18:08:51.099: CANCEL_EFFECTIVE `er05c-00000088`
  - Paper 18:08:51.099: CANCEL_EFFECTIVE `er05c-00000089`
  - Paper 18:08:51.099: CANCEL_EFFECTIVE `er05c-00000090`
  - Risposta CANCEL_REJECTED `er05c-00000088` (order_already_filled)
  - Risposta CANCEL_REJECTED `er05c-00000089` (order_already_filled)
  - Risposta CANCEL_REJECTED `er05c-00000090` (order_already_filled)
- Saldi: USDT 472.8305 · ETH 0.20582 · costo medio 2544.5561 · P&L realizzato -3.449 · fee 3.8734 · equity@mid 995.9313; disponibile USDT 172.5785 / ETH 0.11804; ordini attivi 6

### t+00127.0s · ciclo 127 · decisione locale 18:08:53.859 UTC
- Frontiera Paper exchange 18:08:51.572 → 18:08:52.572; compensazione 2468 ms; ammessi 4 trade, 275 livelli, 10 top; differiti 285; non ancora disponibili 61300
- Mercato visto a D: bid 2541.49 (1.19472) / ask 2541.6 (6.5562), pubblicato 18:08:53.600, età 25 ms
- Quote Engine (quote_generated): BID 2541.43, 2541.32, 2541.21 | ASK 2541.66, 2541.77, 2541.88
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 3, REPLACE 3
  - Paper 18:08:52.050: PLACE_ARRIVAL `er05c-00000091` ASK 2541.66 (top Paper 2541.49/2541.6)
  - Paper 18:08:52.050: PLACE_ARRIVAL `er05c-00000092` ASK 2541.77 (top Paper 2541.49/2541.6)
  - Paper 18:08:52.050: PLACE_ARRIVAL `er05c-00000093` ASK 2541.88 (top Paper 2541.49/2541.6)
  - Paper 18:08:52.060: ORDER_ACK `er05c-00000091`
  - Paper 18:08:52.060: ORDER_ACK `er05c-00000092`
  - Paper 18:08:52.060: ORDER_ACK `er05c-00000093`
- Saldi: USDT 472.8305 · ETH 0.20582 · costo medio 2544.5561 · P&L realizzato -3.449 · fee 3.8734 · equity@mid 995.9313; disponibile USDT 172.5785 / ETH 0.11804; ordini attivi 6

### t+00128.0s · ciclo 128 · decisione locale 18:08:54.859 UTC
- Frontiera Paper exchange 18:08:52.572 → 18:08:53.572; compensazione 2468 ms; ammessi 4 trade, 254 livelli, 10 top; differiti 370; non ancora disponibili 60947
- Mercato visto a D: bid 2541.55 (1.19472) / ask 2541.59 (0.0778), pubblicato 18:08:54.600, età 26 ms
- Quote Engine (quote_generated): BID 2541.53, 2541.49, 2541.45 | ASK 2541.61, 2541.65, 2541.69
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 6
  - CANCEL ASK 2541.66 × 0.02926 `er05c-00000091`
  - CANCEL ASK 2541.77 × 0.02926 `er05c-00000092`
  - CANCEL ASK 2541.88 × 0.02926 `er05c-00000093`
  - Paper 18:08:53.050: PLACE_ARRIVAL `er05c-00000094` BID 2541.21 (top Paper 2541.49/2541.6)
  - Paper 18:08:53.050: PLACE_ARRIVAL `er05c-00000095` BID 2541.32 (top Paper 2541.49/2541.6)
  - Paper 18:08:53.050: PLACE_ARRIVAL `er05c-00000096` BID 2541.43 (top Paper 2541.49/2541.6)
  - Paper 18:08:53.060: ORDER_ACK `er05c-00000094`
  - Paper 18:08:53.060: ORDER_ACK `er05c-00000095`
  - Paper 18:08:53.060: ORDER_ACK `er05c-00000096`
- Saldi: USDT 472.8305 · ETH 0.20582 · costo medio 2544.5561 · P&L realizzato -3.449 · fee 3.8734 · equity@mid 995.9364; disponibile USDT 172.5785 / ETH 0.11804; ordini attivi 6

### t+00129.0s · ciclo 129 · decisione locale 18:08:55.859 UTC
- Frontiera Paper exchange 18:08:53.572 → 18:08:54.572; compensazione 2468 ms; ammessi 4 trade, 336 livelli, 10 top; differiti 350; non ancora disponibili 60617
- Mercato visto a D: bid 2541.59 (9.9562) / ask 2541.6 (44.63888), pubblicato 18:08:55.600, età 25 ms
- Quote Engine (quote_generated): BID 2541.58, 2541.57, 2541.56 | ASK 2541.61, 2541.62, 2541.63
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 6
  - CANCEL BID 2541.21 × 0.03935 `er05c-00000094`
  - CANCEL BID 2541.32 × 0.03934 `er05c-00000095`
  - CANCEL BID 2541.43 × 0.03934 `er05c-00000096`
- Saldi: USDT 472.8305 · ETH 0.20582 · costo medio 2544.5561 · P&L realizzato -3.449 · fee 3.8734 · equity@mid 995.9416; disponibile USDT 172.5785 / ETH 0.11804; ordini attivi 6

### t+00130.0s · ciclo 130 · decisione locale 18:08:56.859 UTC
- Frontiera Paper exchange 18:08:54.572 → 18:08:55.572; compensazione 2468 ms; ammessi 6 trade, 308 livelli, 10 top; differiti 312; non ancora disponibili 60331
- Mercato visto a D: bid 2541.59 (9.9562) / ask 2541.6 (44.63888), pubblicato 18:08:56.601, età 24 ms
- Quote Engine (quote_generated): BID 2541.58, 2541.57, 2541.56 | ASK 2541.61, 2541.62, 2541.63
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 6
  - Paper 18:08:55.070: CANCEL_ARRIVAL `er05c-00000091`
  - Paper 18:08:55.070: CANCEL_ARRIVAL `er05c-00000092`
  - Paper 18:08:55.070: CANCEL_ARRIVAL `er05c-00000093`
  - Paper 18:08:55.100: CANCEL_EFFECTIVE `er05c-00000091`
  - Paper 18:08:55.100: CANCEL_EFFECTIVE `er05c-00000092`
  - Paper 18:08:55.100: CANCEL_EFFECTIVE `er05c-00000093`
  - Risposta CANCEL_CONFIRMED `er05c-00000091`
  - Risposta CANCEL_CONFIRMED `er05c-00000092`
  - Risposta CANCEL_CONFIRMED `er05c-00000093`
- Saldi: USDT 472.8305 · ETH 0.20582 · costo medio 2544.5561 · P&L realizzato -3.449 · fee 3.8734 · equity@mid 995.9416; disponibile USDT 172.5785 / ETH 0.20582; ordini attivi 3

### t+00131.0s · ciclo 131 · decisione locale 18:08:57.859 UTC
- Frontiera Paper exchange 18:08:55.572 → 18:08:56.571; compensazione 2468 ms; ammessi 6 trade, 269 livelli, 10 top; differiti 261; non ancora disponibili 60097
- Mercato visto a D: bid 2541.6 (7.50556) / ask 2541.61 (30.30651), pubblicato 18:08:57.599, età 25 ms
- Quote Engine (quote_generated): BID 2541.59, 2541.58, 2541.57 | ASK 2541.62, 2541.63, 2541.64
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 3, REPLACE 3
  - PLACE ASK 2541.62 × 0.03934 `er05c-00000097`
  - PLACE ASK 2541.63 × 0.03934 `er05c-00000098`
  - PLACE ASK 2541.64 × 0.03934 `er05c-00000099`
  - Paper 18:08:56.070: CANCEL_ARRIVAL `er05c-00000094`
  - Paper 18:08:56.070: CANCEL_ARRIVAL `er05c-00000095`
  - Paper 18:08:56.070: CANCEL_ARRIVAL `er05c-00000096`
  - Paper 18:08:56.100: CANCEL_EFFECTIVE `er05c-00000094`
  - Paper 18:08:56.100: CANCEL_EFFECTIVE `er05c-00000095`
  - Paper 18:08:56.100: CANCEL_EFFECTIVE `er05c-00000096`
  - Risposta CANCEL_CONFIRMED `er05c-00000094`
  - Risposta CANCEL_CONFIRMED `er05c-00000095`
  - Risposta CANCEL_CONFIRMED `er05c-00000096`
- Saldi: USDT 472.8305 · ETH 0.20582 · costo medio 2544.5561 · P&L realizzato -3.449 · fee 3.8734 · equity@mid 995.9436; disponibile USDT 472.8305 / ETH 0.0878; ordini attivi 3

### t+00132.0s · ciclo 132 · decisione locale 18:08:58.859 UTC
- Frontiera Paper exchange 18:08:56.571 → 18:08:57.571; compensazione 2469 ms; ammessi 4 trade, 229 livelli, 10 top; differiti 321; non ancora disponibili 59794
- Mercato visto a D: bid 2541.6 (7.50556) / ask 2541.61 (31.44739), pubblicato 18:08:58.600, età 24 ms
- Quote Engine (quote_generated): BID 2541.59, 2541.58, 2541.57 | ASK 2541.62, 2541.63, 2541.64
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 3, PLACE 3
  - PLACE BID 2541.57 × 0.03934 `er05c-00000100`
  - PLACE BID 2541.58 × 0.03934 `er05c-00000101`
  - PLACE BID 2541.59 × 0.03934 `er05c-00000102`
- Saldi: USDT 472.8305 · ETH 0.20582 · costo medio 2544.5561 · P&L realizzato -3.449 · fee 3.8734 · equity@mid 995.9436; disponibile USDT 172.5733 / ETH 0.0878; ordini attivi 6

### t+00133.0s · ciclo 133 · decisione locale 18:08:59.859 UTC
- Frontiera Paper exchange 18:08:57.571 → 18:08:58.571; compensazione 2469 ms; ammessi 0 trade, 284 livelli, 10 top; differiti 378; non ancora disponibili 59443
- Mercato visto a D: bid 2541.55 (1.77268) / ask 2541.59 (0.0778), pubblicato 18:08:59.600, età 25 ms
- Quote Engine (quote_generated): BID 2541.53, 2541.49, 2541.45 | ASK 2541.61, 2541.65, 2541.69
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 6
  - Paper 18:08:58.050: PLACE_ARRIVAL `er05c-00000097` ASK 2541.62 (top Paper 2541.6/2541.61)
  - Paper 18:08:58.050: PLACE_ARRIVAL `er05c-00000098` ASK 2541.63 (top Paper 2541.6/2541.61)
  - Paper 18:08:58.050: PLACE_ARRIVAL `er05c-00000099` ASK 2541.64 (top Paper 2541.6/2541.61)
  - Paper 18:08:58.060: ORDER_ACK `er05c-00000097`
  - Paper 18:08:58.060: ORDER_ACK `er05c-00000098`
  - Paper 18:08:58.060: ORDER_ACK `er05c-00000099`
- Saldi: USDT 472.8305 · ETH 0.20582 · costo medio 2544.5561 · P&L realizzato -3.449 · fee 3.8734 · equity@mid 995.9364; disponibile USDT 172.5733 / ETH 0.0878; ordini attivi 6

### t+00134.0s · ciclo 134 · decisione locale 18:09:00.859 UTC
- Frontiera Paper exchange 18:08:58.571 → 18:08:59.571; compensazione 2469 ms; ammessi 0 trade, 340 livelli, 10 top; differiti 337; non ancora disponibili 59134
- Mercato visto a D: bid 2541.56 (18.44999) / ask 2541.59 (0.0778), pubblicato 18:09:00.600, età 23 ms
- Quote Engine (quote_generated): BID 2541.54, 2541.51, 2541.48 | ASK 2541.61, 2541.64, 2541.67
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 1, REPLACE 5
  - CANCEL ASK 2541.62 × 0.03934 `er05c-00000097`
  - CANCEL ASK 2541.63 × 0.03934 `er05c-00000098`
  - Paper 18:08:59.050: PLACE_ARRIVAL `er05c-00000100` BID 2541.57 (top Paper 2541.6/2541.61)
  - Paper 18:08:59.050: PLACE_ARRIVAL `er05c-00000101` BID 2541.58 (top Paper 2541.6/2541.61)
  - Paper 18:08:59.050: PLACE_ARRIVAL `er05c-00000102` BID 2541.59 (top Paper 2541.6/2541.61)
  - Paper 18:08:59.060: ORDER_ACK `er05c-00000100`
  - Paper 18:08:59.060: ORDER_ACK `er05c-00000101`
  - Paper 18:08:59.060: ORDER_ACK `er05c-00000102`
- Saldi: USDT 472.8305 · ETH 0.20582 · costo medio 2544.5561 · P&L realizzato -3.449 · fee 3.8734 · equity@mid 995.9375; disponibile USDT 172.5733 / ETH 0.0878; ordini attivi 6

### t+00135.0s · ciclo 135 · decisione locale 18:09:01.859 UTC
- Frontiera Paper exchange 18:08:59.571 → 18:09:00.571; compensazione 2470 ms; ammessi 0 trade, 301 livelli, 10 top; differiti 221; non ancora disponibili 58939
- Mercato visto a D: bid 2541.57 (34.10459) / ask 2541.59 (0.0778), pubblicato 18:09:01.600, età 24 ms
- Quote Engine (quote_generated): BID 2541.56, 2541.54, 2541.52 | ASK 2541.6, 2541.62, 2541.64
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 2, REPLACE 4
  - CANCEL BID 2541.57 × 0.03934 `er05c-00000100`
  - CANCEL BID 2541.58 × 0.03934 `er05c-00000101`
  - CANCEL BID 2541.59 × 0.03934 `er05c-00000102`
- Saldi: USDT 472.8305 · ETH 0.20582 · costo medio 2544.5561 · P&L realizzato -3.449 · fee 3.8734 · equity@mid 995.9385; disponibile USDT 172.5733 / ETH 0.0878; ordini attivi 6

### t+00136.0s · ciclo 136 · decisione locale 18:09:02.859 UTC
- Frontiera Paper exchange 18:09:00.571 → 18:09:01.571; compensazione 2470 ms; ammessi 0 trade, 171 livelli, 10 top; differiti 786; non ancora disponibili 58193
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (112.76148), pubblicato 18:09:02.600, età 25 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 6
  - CANCEL ASK 2541.64 × 0.03934 `er05c-00000099`
  - Paper 18:09:01.070: CANCEL_ARRIVAL `er05c-00000097`
  - Paper 18:09:01.070: CANCEL_ARRIVAL `er05c-00000098`
  - Paper 18:09:01.100: CANCEL_EFFECTIVE `er05c-00000097`
  - Paper 18:09:01.100: CANCEL_EFFECTIVE `er05c-00000098`
  - Risposta CANCEL_CONFIRMED `er05c-00000097`
  - Risposta CANCEL_CONFIRMED `er05c-00000098`
- Saldi: USDT 472.8305 · ETH 0.20582 · costo medio 2544.5561 · P&L realizzato -3.449 · fee 3.8734 · equity@mid 995.9189; disponibile USDT 172.5733 / ETH 0.16648; ordini attivi 4

### t+00137.0s · ciclo 137 · decisione locale 18:09:03.859 UTC
- Frontiera Paper exchange 18:09:01.571 → 18:09:02.571; compensazione 2470 ms; ammessi 0 trade, 755 livelli, 10 top; differiti 336; non ancora disponibili 57878
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (112.76148), pubblicato 18:09:03.600, età 24 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 2, REPLACE 4
  - PLACE ASK 2541.51 × 0.03934 `er05c-00000103`
  - PLACE ASK 2541.52 × 0.03934 `er05c-00000104`
  - Paper 18:09:02.071: CANCEL_ARRIVAL `er05c-00000100`
  - Paper 18:09:02.071: CANCEL_ARRIVAL `er05c-00000101`
  - Paper 18:09:02.071: CANCEL_ARRIVAL `er05c-00000102`
  - Paper 18:09:02.101: CANCEL_EFFECTIVE `er05c-00000100`
  - Paper 18:09:02.101: CANCEL_EFFECTIVE `er05c-00000101`
  - Paper 18:09:02.101: CANCEL_EFFECTIVE `er05c-00000102`
  - Risposta CANCEL_CONFIRMED `er05c-00000100`
  - Risposta CANCEL_CONFIRMED `er05c-00000101`
  - Risposta CANCEL_CONFIRMED `er05c-00000102`
- Saldi: USDT 472.8305 · ETH 0.20582 · costo medio 2544.5561 · P&L realizzato -3.449 · fee 3.8734 · equity@mid 995.9189; disponibile USDT 472.8305 / ETH 0.0878; ordini attivi 3

### t+00138.0s · ciclo 138 · decisione locale 18:09:04.859 UTC
- Frontiera Paper exchange 18:09:02.571 → 18:09:03.571; compensazione 2470 ms; ammessi 6 trade, 278 livelli, 10 top; differiti 284; non ancora disponibili 57636
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (116.86704), pubblicato 18:09:04.600, età 23 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 2, PLACE 3, REPLACE 1
  - PLACE BID 2541.45 × 0.03934 `er05c-00000105`
  - PLACE BID 2541.46 × 0.03934 `er05c-00000106`
  - PLACE BID 2541.47 × 0.03934 `er05c-00000107`
  - Paper 18:09:03.071: CANCEL_ARRIVAL `er05c-00000099`
  - Paper 18:09:03.101: CANCEL_EFFECTIVE `er05c-00000099`
  - Risposta CANCEL_CONFIRMED `er05c-00000099`
- Saldi: USDT 472.8305 · ETH 0.20582 · costo medio 2544.5561 · P&L realizzato -3.449 · fee 3.8734 · equity@mid 995.9189; disponibile USDT 172.5874 / ETH 0.12714; ordini attivi 5

### t+00139.0s · ciclo 139 · decisione locale 18:09:05.859 UTC
- Frontiera Paper exchange 18:09:03.571 → 18:09:04.571; compensazione 2470 ms; ammessi 6 trade, 246 livelli, 10 top; differiti 298; non ancora disponibili 57360
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (116.86704), pubblicato 18:09:05.600, età 24 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 5, PLACE 1
  - PLACE ASK 2541.5 × 0.03934 `er05c-00000108`
  - Paper 18:09:04.051: PLACE_ARRIVAL `er05c-00000103` ASK 2541.51 (top Paper 2541.48/2541.49)
  - Paper 18:09:04.051: PLACE_ARRIVAL `er05c-00000104` ASK 2541.52 (top Paper 2541.48/2541.49)
  - Paper 18:09:04.061: ORDER_ACK `er05c-00000103`
  - Paper 18:09:04.061: ORDER_ACK `er05c-00000104`
- Saldi: USDT 472.8305 · ETH 0.20582 · costo medio 2544.5561 · P&L realizzato -3.449 · fee 3.8734 · equity@mid 995.9189; disponibile USDT 172.5874 / ETH 0.0878; ordini attivi 6

### t+00140.0s · ciclo 140 · decisione locale 18:09:06.859 UTC
- Frontiera Paper exchange 18:09:04.571 → 18:09:05.571; compensazione 2470 ms; ammessi 3 trade, 260 livelli, 10 top; differiti 282; non ancora disponibili 57103
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (116.86704), pubblicato 18:09:06.500, età 124 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 6
  - Paper 18:09:05.051: PLACE_ARRIVAL `er05c-00000105` BID 2541.45 (top Paper 2541.48/2541.49)
  - Paper 18:09:05.051: PLACE_ARRIVAL `er05c-00000106` BID 2541.46 (top Paper 2541.48/2541.49)
  - Paper 18:09:05.051: PLACE_ARRIVAL `er05c-00000107` BID 2541.47 (top Paper 2541.48/2541.49)
  - Paper 18:09:05.061: ORDER_ACK `er05c-00000105`
  - Paper 18:09:05.061: ORDER_ACK `er05c-00000106`
  - Paper 18:09:05.061: ORDER_ACK `er05c-00000107`
- Saldi: USDT 472.8305 · ETH 0.20582 · costo medio 2544.5561 · P&L realizzato -3.449 · fee 3.8734 · equity@mid 995.9189; disponibile USDT 172.5874 / ETH 0.0878; ordini attivi 6

### t+00141.0s · ciclo 141 · decisione locale 18:09:07.859 UTC
- Frontiera Paper exchange 18:09:05.571 → 18:09:06.570; compensazione 2470 ms; ammessi 3 trade, 269 livelli, 10 top; differiti 360; non ancora disponibili 56743
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (116.86704), pubblicato 18:09:07.600, età 25 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 6
  - Paper 18:09:06.051: PLACE_ARRIVAL `er05c-00000108` ASK 2541.5 (top Paper 2541.48/2541.49)
  - Paper 18:09:06.061: ORDER_ACK `er05c-00000108`
- Saldi: USDT 472.8305 · ETH 0.20582 · costo medio 2544.5561 · P&L realizzato -3.449 · fee 3.8734 · equity@mid 995.9189; disponibile USDT 172.5874 / ETH 0.0878; ordini attivi 6

### t+00150.0s · ciclo 150 · decisione locale 18:09:16.859 UTC
- Frontiera Paper exchange 18:09:14.570 → 18:09:15.570; compensazione 2472 ms; ammessi 3 trade, 255 livelli, 10 top; differiti 245; non ancora disponibili 54480
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (117.28221), pubblicato 18:09:16.600, età 24 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 6
- Saldi: USDT 472.8305 · ETH 0.20582 · costo medio 2544.5561 · P&L realizzato -3.449 · fee 3.8734 · equity@mid 995.9189; disponibile USDT 172.5874 / ETH 0.0878; ordini attivi 6

### t+00162.0s · ciclo 162 · decisione locale 18:09:28.859 UTC
- Frontiera Paper exchange 18:09:26.568 → 18:09:27.568; compensazione 2475 ms; ammessi 3 trade, 238 livelli, 10 top; differiti 760; non ancora disponibili 51261
- Mercato visto a D: bid 2541.57 (2.45064) / ask 2541.62 (40.87122), pubblicato 18:09:28.600, età 24 ms
- Quote Engine (quote_generated): BID 2541.54, 2541.49, 2541.44 | ASK 2541.65, 2541.7, 2541.75
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 6
  - CANCEL ASK 2541.5 × 0.03934 `er05c-00000108`
  - CANCEL ASK 2541.51 × 0.03934 `er05c-00000103`
  - CANCEL ASK 2541.52 × 0.03934 `er05c-00000104`
  - CANCEL BID 2541.45 × 0.03934 `er05c-00000105`
  - CANCEL BID 2541.46 × 0.03934 `er05c-00000106`
  - CANCEL BID 2541.47 × 0.03934 `er05c-00000107`
- Saldi: USDT 472.8305 · ETH 0.20582 · costo medio 2544.5561 · P&L realizzato -3.449 · fee 3.8734 · equity@mid 995.9416; disponibile USDT 172.5874 / ETH 0.0878; ordini attivi 6

### t+00163.0s · ciclo 163 · decisione locale 18:09:29.859 UTC
- Frontiera Paper exchange 18:09:27.568 → 18:09:28.568; compensazione 2475 ms; ammessi 4 trade, 693 livelli, 10 top; differiti 375; non ancora disponibili 50939
- Mercato visto a D: bid 2541.57 (4.10556) / ask 2541.58 (0.0778), pubblicato 18:09:29.600, età 24 ms
- Quote Engine (quote_generated): BID 2541.56, 2541.55, 2541.54 | ASK 2541.59, 2541.6, 2541.61
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 6
  - **FILL** ASK 0.00424 @ 2541.5 `er05c-00000108` fill `paper:er05c:fill-00000059` causa THROUGH
- Saldi: USDT 483.5957 · ETH 0.20158 · costo medio 2544.5561 · P&L realizzato -3.4727 · fee 3.8841 · equity@mid 995.9264; disponibile USDT 183.3526 / ETH 0.0878; ordini attivi 6

### t+00164.0s · ciclo 164 · decisione locale 18:09:30.859 UTC
- Frontiera Paper exchange 18:09:28.568 → 18:09:29.568; compensazione 2475 ms; ammessi 7 trade, 336 livelli, 10 top; differiti 322; non ancora disponibili 50639
- Mercato visto a D: bid 2541.57 (4.10556) / ask 2541.58 (46.25413), pubblicato 18:09:30.600, età 24 ms
- Quote Engine (quote_generated): BID 2541.56, 2541.55, 2541.54 | ASK 2541.59, 2541.6, 2541.61
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 6
  - Paper 18:09:29.073: CANCEL_ARRIVAL `er05c-00000108`
  - Paper 18:09:29.073: CANCEL_ARRIVAL `er05c-00000103`
  - Paper 18:09:29.073: CANCEL_ARRIVAL `er05c-00000104`
  - Paper 18:09:29.073: CANCEL_ARRIVAL `er05c-00000105`
  - Paper 18:09:29.073: CANCEL_ARRIVAL `er05c-00000106`
  - Paper 18:09:29.073: CANCEL_ARRIVAL `er05c-00000107`
  - Paper 18:09:29.103: CANCEL_EFFECTIVE `er05c-00000108`
  - Paper 18:09:29.103: CANCEL_EFFECTIVE `er05c-00000103`
  - Paper 18:09:29.103: CANCEL_EFFECTIVE `er05c-00000104`
  - Paper 18:09:29.103: CANCEL_EFFECTIVE `er05c-00000105`
  - Paper 18:09:29.103: CANCEL_EFFECTIVE `er05c-00000106`
  - Paper 18:09:29.103: CANCEL_EFFECTIVE `er05c-00000107`
  - **FILL** ASK 0.0351 @ 2541.5 `er05c-00000108` fill `paper:er05c:fill-00000060` causa THROUGH
  - **FILL** ASK 0.03934 @ 2541.51 `er05c-00000103` fill `paper:er05c:fill-00000061` causa THROUGH
  - **FILL** ASK 0.03934 @ 2541.52 `er05c-00000104` fill `paper:er05c:fill-00000062` causa THROUGH
  - Risposta CANCEL_REJECTED `er05c-00000108` (order_already_filled)
  - Risposta CANCEL_REJECTED `er05c-00000103` (order_already_filled)
  - Risposta CANCEL_REJECTED `er05c-00000104` (order_already_filled)
  - Risposta CANCEL_CONFIRMED `er05c-00000105`
  - Risposta CANCEL_CONFIRMED `er05c-00000106`
  - Risposta CANCEL_CONFIRMED `er05c-00000107`
- Saldi: USDT 772.4796 · ETH 0.0878 · costo medio 2544.5561 · P&L realizzato -4.1084 · fee 4.1733 · equity@mid 995.6298; disponibile USDT 772.4796 / ETH 0.0878; ordini attivi 0

### t+00165.0s · ciclo 165 · decisione locale 18:09:31.859 UTC
- Frontiera Paper exchange 18:09:29.568 → 18:09:30.568; compensazione 2476 ms; ammessi 2 trade, 283 livelli, 10 top; differiti 178; non ancora disponibili 50488
- Mercato visto a D: bid 2541.57 (4.10556) / ask 2541.58 (46.25413), pubblicato 18:09:31.600, età 25 ms
- Quote Engine (quote_generated): BID 2541.56, 2541.55, 2541.54 | ASK 2541.59, 2541.6, 2541.61
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 6
  - PLACE ASK 2541.59 × 0.02926 `er05c-00000109`
  - PLACE ASK 2541.6 × 0.02926 `er05c-00000110`
  - PLACE ASK 2541.61 × 0.02926 `er05c-00000111`
  - PLACE BID 2541.54 × 0.03934 `er05c-00000112`
  - PLACE BID 2541.55 × 0.03934 `er05c-00000113`
  - PLACE BID 2541.56 × 0.03934 `er05c-00000114`
- Saldi: USDT 772.4796 · ETH 0.0878 · costo medio 2544.5561 · P&L realizzato -4.1084 · fee 4.1733 · equity@mid 995.6298; disponibile USDT 472.2259 / ETH 0.00002; ordini attivi 6

### t+00167.0s · ciclo 167 · decisione locale 18:09:33.859 UTC
- Frontiera Paper exchange 18:09:31.568 → 18:09:32.568; compensazione 2476 ms; ammessi 3 trade, 212 livelli, 10 top; differiti 209; non ancora disponibili 50069
- Mercato visto a D: bid 2541.57 (4.10556) / ask 2541.58 (46.25413), pubblicato 18:09:33.600, età 24 ms
- Quote Engine (quote_generated): BID 2541.56, 2541.55, 2541.54 | ASK 2541.59, 2541.6, 2541.61
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 6
  - Paper 18:09:32.054: PLACE_ARRIVAL `er05c-00000109` ASK 2541.59 (top Paper 2541.57/2541.58)
  - Paper 18:09:32.054: PLACE_ARRIVAL `er05c-00000110` ASK 2541.6 (top Paper 2541.57/2541.58)
  - Paper 18:09:32.054: PLACE_ARRIVAL `er05c-00000111` ASK 2541.61 (top Paper 2541.57/2541.58)
  - Paper 18:09:32.054: PLACE_ARRIVAL `er05c-00000112` BID 2541.54 (top Paper 2541.57/2541.58)
  - Paper 18:09:32.054: PLACE_ARRIVAL `er05c-00000113` BID 2541.55 (top Paper 2541.57/2541.58)
  - Paper 18:09:32.054: PLACE_ARRIVAL `er05c-00000114` BID 2541.56 (top Paper 2541.57/2541.58)
  - Paper 18:09:32.064: ORDER_ACK `er05c-00000109`
  - Paper 18:09:32.064: ORDER_ACK `er05c-00000110`
  - Paper 18:09:32.064: ORDER_ACK `er05c-00000111`
  - Paper 18:09:32.064: ORDER_ACK `er05c-00000112`
  - Paper 18:09:32.064: ORDER_ACK `er05c-00000113`
  - Paper 18:09:32.064: ORDER_ACK `er05c-00000114`
- Saldi: USDT 772.4796 · ETH 0.0878 · costo medio 2544.5561 · P&L realizzato -4.1084 · fee 4.1733 · equity@mid 995.6298; disponibile USDT 472.2259 / ETH 0.00002; ordini attivi 6

### t+00168.0s · ciclo 168 · decisione locale 18:09:34.859 UTC
- Frontiera Paper exchange 18:09:32.568 → 18:09:33.568; compensazione 2476 ms; ammessi 3 trade, 181 livelli, 10 top; differiti 361; non ancora disponibili 49723
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (68.39976), pubblicato 18:09:34.600, età 23 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 6
  - CANCEL ASK 2541.59 × 0.02926 `er05c-00000109`
  - CANCEL ASK 2541.6 × 0.02926 `er05c-00000110`
  - CANCEL ASK 2541.61 × 0.02926 `er05c-00000111`
  - CANCEL BID 2541.54 × 0.03934 `er05c-00000112`
  - CANCEL BID 2541.55 × 0.03934 `er05c-00000113`
  - CANCEL BID 2541.56 × 0.03934 `er05c-00000114`
- Saldi: USDT 772.4796 · ETH 0.0878 · costo medio 2544.5561 · P&L realizzato -4.1084 · fee 4.1733 · equity@mid 995.6219; disponibile USDT 472.2259 / ETH 0.00002; ordini attivi 6

### t+00170.0s · ciclo 170 · decisione locale 18:09:36.859 UTC
- Frontiera Paper exchange 18:09:34.568 → 18:09:35.568; compensazione 2476 ms; ammessi 9 trade, 425 livelli, 10 top; differiti 270; non ancora disponibili 49031
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (78.91065), pubblicato 18:09:36.600, età 24 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 6
  - Paper 18:09:35.074: CANCEL_ARRIVAL `er05c-00000109`
  - Paper 18:09:35.074: CANCEL_ARRIVAL `er05c-00000110`
  - Paper 18:09:35.074: CANCEL_ARRIVAL `er05c-00000111`
  - Paper 18:09:35.074: CANCEL_ARRIVAL `er05c-00000112`
  - Paper 18:09:35.074: CANCEL_ARRIVAL `er05c-00000113`
  - Paper 18:09:35.074: CANCEL_ARRIVAL `er05c-00000114`
  - Paper 18:09:35.104: CANCEL_EFFECTIVE `er05c-00000109`
  - Paper 18:09:35.104: CANCEL_EFFECTIVE `er05c-00000110`
  - Paper 18:09:35.104: CANCEL_EFFECTIVE `er05c-00000111`
  - Paper 18:09:35.104: CANCEL_EFFECTIVE `er05c-00000112`
  - Paper 18:09:35.104: CANCEL_EFFECTIVE `er05c-00000113`
  - Paper 18:09:35.104: CANCEL_EFFECTIVE `er05c-00000114`
  - **FILL** BID 0.02548 @ 2541.56 `er05c-00000114` fill `paper:er05c:fill-00000063` causa THROUGH
  - **FILL** BID 0.01386 @ 2541.56 `er05c-00000114` fill `paper:er05c:fill-00000064` causa THROUGH
  - **FILL** BID 0.03934 @ 2541.55 `er05c-00000113` fill `paper:er05c:fill-00000065` causa THROUGH
  - **FILL** BID 0.03934 @ 2541.54 `er05c-00000112` fill `paper:er05c:fill-00000066` causa THROUGH
  - Risposta CANCEL_CONFIRMED `er05c-00000109`
  - Risposta CANCEL_CONFIRMED `er05c-00000110`
  - Risposta CANCEL_CONFIRMED `er05c-00000111`
  - Risposta CANCEL_REJECTED `er05c-00000112` (order_already_filled)
  - Risposta CANCEL_REJECTED `er05c-00000113` (order_already_filled)
  - Risposta CANCEL_REJECTED `er05c-00000114` (order_already_filled)
- Saldi: USDT 472.2259 · ETH 0.20582 · costo medio 2544.2897 · P&L realizzato -4.1084 · fee 4.4733 · equity@mid 995.3143; disponibile USDT 472.2259 / ETH 0.20582; ordini attivi 0

### t+00171.0s · ciclo 171 · decisione locale 18:09:37.859 UTC
- Frontiera Paper exchange 18:09:35.568 → 18:09:36.567; compensazione 2476 ms; ammessi 2 trade, 207 livelli, 10 top; differiti 466; non ancora disponibili 48616
- Mercato visto a D: bid 2541.48 (11.97105) / ask 2541.49 (0.27222), pubblicato 18:09:37.600, età 22 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 6
  - PLACE ASK 2541.5 × 0.03934 `er05c-00000115`
  - PLACE ASK 2541.51 × 0.03934 `er05c-00000116`
  - PLACE ASK 2541.52 × 0.03934 `er05c-00000117`
  - PLACE BID 2541.45 × 0.03934 `er05c-00000118`
  - PLACE BID 2541.46 × 0.03934 `er05c-00000119`
  - PLACE BID 2541.47 × 0.03934 `er05c-00000120`
- Saldi: USDT 472.2259 · ETH 0.20582 · costo medio 2544.2897 · P&L realizzato -4.1084 · fee 4.4733 · equity@mid 995.3143; disponibile USDT 171.9828 / ETH 0.0878; ordini attivi 6

### t+00173.0s · ciclo 173 · decisione locale 18:09:39.859 UTC
- Frontiera Paper exchange 18:09:37.567 → 18:09:38.567; compensazione 2477 ms; ammessi 8 trade, 616 livelli, 10 top; differiti 312; non ancora disponibili 47759
- Mercato visto a D: bid 2541.67 (0.00078) / ask 2541.68 (7.50556), pubblicato 18:09:39.600, età 24 ms
- Quote Engine (quote_generated): BID 2541.66, 2541.65, 2541.64 | ASK 2541.69, 2541.7, 2541.71
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 6
  - Paper 18:09:38.054: PLACE_ARRIVAL `er05c-00000115` ASK 2541.5 (top Paper 2541.66/2541.8) **ARRIVO INCROCIATO**
  - Paper 18:09:38.054: PLACE_ARRIVAL `er05c-00000116` ASK 2541.51 (top Paper 2541.66/2541.8) **ARRIVO INCROCIATO**
  - Paper 18:09:38.054: PLACE_ARRIVAL `er05c-00000117` ASK 2541.52 (top Paper 2541.66/2541.8) **ARRIVO INCROCIATO**
  - Paper 18:09:38.054: PLACE_ARRIVAL `er05c-00000118` BID 2541.45 (top Paper 2541.66/2541.8)
  - Paper 18:09:38.054: PLACE_ARRIVAL `er05c-00000119` BID 2541.46 (top Paper 2541.66/2541.8)
  - Paper 18:09:38.054: PLACE_ARRIVAL `er05c-00000120` BID 2541.47 (top Paper 2541.66/2541.8)
  - Paper 18:09:38.064: ORDER_ACK `er05c-00000115`
  - Paper 18:09:38.064: ORDER_ACK `er05c-00000116`
  - Paper 18:09:38.064: ORDER_ACK `er05c-00000117`
  - Paper 18:09:38.064: ORDER_ACK `er05c-00000118`
  - Paper 18:09:38.064: ORDER_ACK `er05c-00000119`
  - Paper 18:09:38.064: ORDER_ACK `er05c-00000120`
  - Risposta ORDER_REJECTED `er05c-00000115` (post_only_would_cross)
  - Risposta ORDER_REJECTED `er05c-00000116` (post_only_would_cross)
  - Risposta ORDER_REJECTED `er05c-00000117` (post_only_would_cross)
- Saldi: USDT 472.2259 · ETH 0.20582 · costo medio 2544.2897 · P&L realizzato -4.1084 · fee 4.4733 · equity@mid 995.3534; disponibile USDT 171.9828 / ETH 0.20582; ordini attivi 3

### t+00174.0s · ciclo 174 · decisione locale 18:09:40.859 UTC
- Frontiera Paper exchange 18:09:38.567 → 18:09:39.567; compensazione 2477 ms; ammessi 3 trade, 288 livelli, 10 top; differiti 399; non ancora disponibili 47371
- Mercato visto a D: bid 2541.67 (0.00078) / ask 2541.68 (102.58119), pubblicato 18:09:40.600, età 24 ms
- Quote Engine (quote_generated): BID 2541.66, 2541.65, 2541.64 | ASK 2541.69, 2541.7, 2541.71
- Risk: VETO_NEW_ORDERS (REJECT_BURST), latch NORMAL
- OMS: PLACE 3, REPLACE 3
  - CANCEL BID 2541.45 × 0.03934 `er05c-00000118`
  - CANCEL BID 2541.46 × 0.03934 `er05c-00000119`
  - CANCEL BID 2541.47 × 0.03934 `er05c-00000120`
- Saldi: USDT 472.2259 · ETH 0.20582 · costo medio 2544.2897 · P&L realizzato -4.1084 · fee 4.4733 · equity@mid 995.3534; disponibile USDT 171.9828 / ETH 0.20582; ordini attivi 3

### t+00176.0s · ciclo 176 · decisione locale 18:09:42.859 UTC
- Frontiera Paper exchange 18:09:40.567 → 18:09:41.567; compensazione 2478 ms; ammessi 3 trade, 281 livelli, 10 top; differiti 356; non ancora disponibili 46748
- Mercato visto a D: bid 2541.67 (0.00078) / ask 2541.68 (99.18119), pubblicato 18:09:42.599, età 23 ms
- Quote Engine (quote_generated): BID 2541.66, 2541.65, 2541.64 | ASK 2541.69, 2541.7, 2541.71
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 3, REPLACE 3
  - Paper 18:09:41.074: CANCEL_ARRIVAL `er05c-00000118`
  - Paper 18:09:41.074: CANCEL_ARRIVAL `er05c-00000119`
  - Paper 18:09:41.074: CANCEL_ARRIVAL `er05c-00000120`
  - Paper 18:09:41.104: CANCEL_EFFECTIVE `er05c-00000118`
  - Paper 18:09:41.104: CANCEL_EFFECTIVE `er05c-00000119`
  - Paper 18:09:41.104: CANCEL_EFFECTIVE `er05c-00000120`
  - Risposta CANCEL_CONFIRMED `er05c-00000118`
  - Risposta CANCEL_CONFIRMED `er05c-00000119`
  - Risposta CANCEL_CONFIRMED `er05c-00000120`
- Saldi: USDT 472.2259 · ETH 0.20582 · costo medio 2544.2897 · P&L realizzato -4.1084 · fee 4.4733 · equity@mid 995.3534; disponibile USDT 472.2259 / ETH 0.20582; ordini attivi 0

### t+00177.0s · ciclo 177 · decisione locale 18:09:43.859 UTC
- Frontiera Paper exchange 18:09:41.567 → 18:09:42.567; compensazione 2478 ms; ammessi 6 trade, 320 livelli, 10 top; differiti 505; non ancora disponibili 46263
- Mercato visto a D: bid 2541.67 (0.00078) / ask 2541.68 (174.74849), pubblicato 18:09:43.601, età 23 ms
- Quote Engine (quote_generated): BID 2541.66, 2541.65, 2541.64 | ASK 2541.69, 2541.7, 2541.71
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 6
  - PLACE BID 2541.64 × 0.03934 `er05c-00000121`
  - PLACE BID 2541.65 × 0.03934 `er05c-00000122`
  - PLACE BID 2541.66 × 0.03934 `er05c-00000123`
- Saldi: USDT 472.2259 · ETH 0.20582 · costo medio 2544.2897 · P&L realizzato -4.1084 · fee 4.4733 · equity@mid 995.3534; disponibile USDT 171.9604 / ETH 0.20582; ordini attivi 3

### t+00179.0s · ciclo 179 · decisione locale 18:09:45.859 UTC
- Frontiera Paper exchange 18:09:43.567 → 18:09:44.567; compensazione 2478 ms; ammessi 4 trade, 287 livelli, 10 top; differiti 333; non ancora disponibili 45657
- Mercato visto a D: bid 2541.67 (0.00078) / ask 2541.68 (111.37479), pubblicato 18:09:45.600, età 24 ms
- Quote Engine (quote_generated): BID 2541.66, 2541.65, 2541.64 | ASK 2541.69, 2541.7, 2541.71
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 3, PLACE 3
  - PLACE ASK 2541.69 × 0.03934 `er05c-00000124`
  - PLACE ASK 2541.7 × 0.03934 `er05c-00000125`
  - PLACE ASK 2541.71 × 0.03934 `er05c-00000126`
  - Paper 18:09:44.055: PLACE_ARRIVAL `er05c-00000121` BID 2541.64 (top Paper 2541.67/2541.68)
  - Paper 18:09:44.055: PLACE_ARRIVAL `er05c-00000122` BID 2541.65 (top Paper 2541.67/2541.68)
  - Paper 18:09:44.055: PLACE_ARRIVAL `er05c-00000123` BID 2541.66 (top Paper 2541.67/2541.68)
  - Paper 18:09:44.065: ORDER_ACK `er05c-00000121`
  - Paper 18:09:44.065: ORDER_ACK `er05c-00000122`
  - Paper 18:09:44.065: ORDER_ACK `er05c-00000123`
- Saldi: USDT 472.2259 · ETH 0.20582 · costo medio 2544.2897 · P&L realizzato -4.1084 · fee 4.4733 · equity@mid 995.3534; disponibile USDT 171.9604 / ETH 0.0878; ordini attivi 6

### t+00180.0s · ciclo 180 · decisione locale 18:09:46.859 UTC
- Frontiera Paper exchange 18:09:44.567 → 18:09:45.567; compensazione 2478 ms; ammessi 4 trade, 295 livelli, 10 top; differiti 282; non ancora disponibili 45399
- Mercato visto a D: bid 2541.67 (0.00078) / ask 2541.68 (111.37479), pubblicato 18:09:46.599, età 24 ms
- Quote Engine (quote_generated): BID 2541.66, 2541.65, 2541.64 | ASK 2541.69, 2541.7, 2541.71
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 6
- Saldi: USDT 472.2259 · ETH 0.20582 · costo medio 2544.2897 · P&L realizzato -4.1084 · fee 4.4733 · equity@mid 995.3534; disponibile USDT 171.9604 / ETH 0.0878; ordini attivi 6

### t+00181.0s · ciclo 181 · decisione locale 18:09:47.859 UTC
- Frontiera Paper exchange 18:09:45.567 → 18:09:46.566; compensazione 2478 ms; ammessi 3 trade, 245 livelli, 10 top; differiti 577; non ancora disponibili 44846
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (182.67499), pubblicato 18:09:47.600, età 23 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 6
  - CANCEL BID 2541.64 × 0.03934 `er05c-00000121`
  - CANCEL BID 2541.65 × 0.03934 `er05c-00000122`
  - CANCEL BID 2541.66 × 0.03934 `er05c-00000123`
  - Paper 18:09:46.055: PLACE_ARRIVAL `er05c-00000124` ASK 2541.69 (top Paper 2541.67/2541.68)
  - Paper 18:09:46.055: PLACE_ARRIVAL `er05c-00000125` ASK 2541.7 (top Paper 2541.67/2541.68)
  - Paper 18:09:46.055: PLACE_ARRIVAL `er05c-00000126` ASK 2541.71 (top Paper 2541.67/2541.68)
  - Paper 18:09:46.065: ORDER_ACK `er05c-00000124`
  - Paper 18:09:46.065: ORDER_ACK `er05c-00000125`
  - Paper 18:09:46.065: ORDER_ACK `er05c-00000126`
- Saldi: USDT 472.2259 · ETH 0.20582 · costo medio 2544.2897 · P&L realizzato -4.1084 · fee 4.4733 · equity@mid 995.3143; disponibile USDT 171.9604 / ETH 0.0878; ordini attivi 6

### t+00182.0s · ciclo 182 · decisione locale 18:09:48.859 UTC
- Frontiera Paper exchange 18:09:46.566 → 18:09:47.566; compensazione 2479 ms; ammessi 9 trade, 540 livelli, 10 top; differiti 227; non ancora disponibili 44637
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (182.69466), pubblicato 18:09:48.600, età 24 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 6
  - CANCEL ASK 2541.69 × 0.03934 `er05c-00000124`
  - CANCEL ASK 2541.7 × 0.03934 `er05c-00000125`
  - CANCEL ASK 2541.71 × 0.03934 `er05c-00000126`
  - **FILL** BID 0.03934 @ 2541.66 `er05c-00000123` fill `paper:er05c:fill-00000067` causa THROUGH
  - **FILL** BID 0.03934 @ 2541.65 `er05c-00000122` fill `paper:er05c:fill-00000068` causa THROUGH
  - **FILL** BID 0.03934 @ 2541.64 `er05c-00000121` fill `paper:er05c:fill-00000069` causa THROUGH
- Saldi: USDT 171.9604 · ETH 0.32384 · costo medio 2544.254 · P&L realizzato -4.1084 · fee 4.7732 · equity@mid 994.9949; disponibile USDT 171.9604 / ETH 0.20582; ordini attivi 3

### t+00183.0s · ciclo 183 · decisione locale 18:09:49.859 UTC
- Frontiera Paper exchange 18:09:47.566 → 18:09:48.566; compensazione 2479 ms; ammessi 4 trade, 168 livelli, 10 top; differiti 314; non ancora disponibili 44368
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (182.69466), pubblicato 18:09:49.600, età 23 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 3, REPLACE 3
  - PLACE BID 2541.46 × 0.00595 `er05c-00000127`
  - PLACE BID 2541.47 × 0.02253 `er05c-00000128`
  - Paper 18:09:48.075: CANCEL_ARRIVAL `er05c-00000121`
  - Paper 18:09:48.075: CANCEL_ARRIVAL `er05c-00000122`
  - Paper 18:09:48.075: CANCEL_ARRIVAL `er05c-00000123`
  - Paper 18:09:48.105: CANCEL_EFFECTIVE `er05c-00000121`
  - Paper 18:09:48.105: CANCEL_EFFECTIVE `er05c-00000122`
  - Paper 18:09:48.105: CANCEL_EFFECTIVE `er05c-00000123`
  - Risposta CANCEL_REJECTED `er05c-00000121` (order_already_filled)
  - Risposta CANCEL_REJECTED `er05c-00000122` (order_already_filled)
  - Risposta CANCEL_REJECTED `er05c-00000123` (order_already_filled)
- Saldi: USDT 171.9604 · ETH 0.32384 · costo medio 2544.254 · P&L realizzato -4.1084 · fee 4.7732 · equity@mid 994.9949; disponibile USDT 99.507 / ETH 0.20582; ordini attivi 5

### t+00184.0s · ciclo 184 · decisione locale 18:09:50.859 UTC
- Frontiera Paper exchange 18:09:48.566 → 18:09:49.566; compensazione 2479 ms; ammessi 3 trade, 268 livelli, 10 top; differiti 369; non ancora disponibili 44032
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (182.69466), pubblicato 18:09:50.600, età 23 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 1, PLACE 1, REPLACE 4
  - Paper 18:09:49.075: CANCEL_ARRIVAL `er05c-00000124`
  - Paper 18:09:49.075: CANCEL_ARRIVAL `er05c-00000125`
  - Paper 18:09:49.075: CANCEL_ARRIVAL `er05c-00000126`
  - Paper 18:09:49.105: CANCEL_EFFECTIVE `er05c-00000124`
  - Paper 18:09:49.105: CANCEL_EFFECTIVE `er05c-00000125`
  - Paper 18:09:49.105: CANCEL_EFFECTIVE `er05c-00000126`
  - Risposta CANCEL_CONFIRMED `er05c-00000124`
  - Risposta CANCEL_CONFIRMED `er05c-00000125`
  - Risposta CANCEL_CONFIRMED `er05c-00000126`
- Saldi: USDT 171.9604 · ETH 0.32384 · costo medio 2544.254 · P&L realizzato -4.1084 · fee 4.7732 · equity@mid 994.9949; disponibile USDT 99.507 / ETH 0.32384; ordini attivi 2

### t+00185.0s · ciclo 185 · decisione locale 18:09:51.859 UTC
- Frontiera Paper exchange 18:09:49.566 → 18:09:50.566; compensazione 2480 ms; ammessi 3 trade, 316 livelli, 10 top; differiti 384; non ancora disponibili 43688
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (182.69466), pubblicato 18:09:51.600, età 24 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 1, PLACE 4, REPLACE 1
  - PLACE ASK 2541.5 × 0.03934 `er05c-00000129`
  - PLACE ASK 2541.51 × 0.03934 `er05c-00000130`
  - PLACE ASK 2541.52 × 0.03934 `er05c-00000131`
  - Paper 18:09:50.055: PLACE_ARRIVAL `er05c-00000127` BID 2541.46 (top Paper 2541.48/2541.49)
  - Paper 18:09:50.055: PLACE_ARRIVAL `er05c-00000128` BID 2541.47 (top Paper 2541.48/2541.49)
  - Paper 18:09:50.065: ORDER_ACK `er05c-00000127`
  - Paper 18:09:50.065: ORDER_ACK `er05c-00000128`
- Saldi: USDT 171.9604 · ETH 0.32384 · costo medio 2544.254 · P&L realizzato -4.1084 · fee 4.7732 · equity@mid 994.9949; disponibile USDT 99.507 / ETH 0.20582; ordini attivi 5

### t+00186.0s · ciclo 186 · decisione locale 18:09:52.859 UTC
- Frontiera Paper exchange 18:09:50.566 → 18:09:51.566; compensazione 2480 ms; ammessi 4 trade, 361 livelli, 10 top; differiti 281; non ancora disponibili 43416
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (182.69466), pubblicato 18:09:52.600, età 22 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, PLACE 1, REPLACE 1
  - CANCEL BID 2541.46 × 0.00595 `er05c-00000127`
- Saldi: USDT 171.9604 · ETH 0.32384 · costo medio 2544.254 · P&L realizzato -4.1084 · fee 4.7732 · equity@mid 994.9949; disponibile USDT 99.507 / ETH 0.20582; ordini attivi 5

### t+00187.0s · ciclo 187 · decisione locale 18:09:53.859 UTC
- Frontiera Paper exchange 18:09:51.566 → 18:09:52.566; compensazione 2480 ms; ammessi 2 trade, 249 livelli, 9 top; differiti 243; non ancora disponibili 43194
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (182.69466), pubblicato 18:09:53.600, età 23 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, PLACE 1, REPLACE 1
  - Paper 18:09:52.056: PLACE_ARRIVAL `er05c-00000129` ASK 2541.5 (top Paper 2541.48/2541.49)
  - Paper 18:09:52.056: PLACE_ARRIVAL `er05c-00000130` ASK 2541.51 (top Paper 2541.48/2541.49)
  - Paper 18:09:52.056: PLACE_ARRIVAL `er05c-00000131` ASK 2541.52 (top Paper 2541.48/2541.49)
  - Paper 18:09:52.066: ORDER_ACK `er05c-00000129`
  - Paper 18:09:52.066: ORDER_ACK `er05c-00000130`
  - Paper 18:09:52.066: ORDER_ACK `er05c-00000131`
- Saldi: USDT 171.9604 · ETH 0.32384 · costo medio 2544.254 · P&L realizzato -4.1084 · fee 4.7732 · equity@mid 994.9949; disponibile USDT 99.507 / ETH 0.20582; ordini attivi 5

### t+00188.0s · ciclo 188 · decisione locale 18:09:54.859 UTC
- Frontiera Paper exchange 18:09:52.566 → 18:09:53.566; compensazione 2480 ms; ammessi 3 trade, 214 livelli, 10 top; differiti 297; non ancora disponibili 42913
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (123.29926), pubblicato 18:09:54.600, età 22 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, PLACE 1, REPLACE 1
  - Paper 18:09:53.076: CANCEL_ARRIVAL `er05c-00000127`
  - Paper 18:09:53.106: CANCEL_EFFECTIVE `er05c-00000127`
  - Risposta CANCEL_CONFIRMED `er05c-00000127`
- Saldi: USDT 171.9604 · ETH 0.32384 · costo medio 2544.254 · P&L realizzato -4.1084 · fee 4.7732 · equity@mid 994.9949; disponibile USDT 114.6438 / ETH 0.20582; ordini attivi 4

### t+00189.0s · ciclo 189 · decisione locale 18:09:55.859 UTC
- Frontiera Paper exchange 18:09:53.566 → 18:09:54.566; compensazione 2480 ms; ammessi 2 trade, 263 livelli, 10 top; differiti 262; non ancora disponibili 42673
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (123.29926), pubblicato 18:09:55.600, età 23 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, PLACE 2
  - PLACE BID 2541.46 × 0.00595 `er05c-00000132`
- Saldi: USDT 171.9604 · ETH 0.32384 · costo medio 2544.254 · P&L realizzato -4.1084 · fee 4.7732 · equity@mid 994.9949; disponibile USDT 99.507 / ETH 0.20582; ordini attivi 5

### t+00191.0s · ciclo 191 · decisione locale 18:09:57.859 UTC
- Frontiera Paper exchange 18:09:55.566 → 18:09:56.565; compensazione 2480 ms; ammessi 2 trade, 210 livelli, 10 top; differiti 274; non ancora disponibili 42179
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (113.37246), pubblicato 18:09:57.600, età 24 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, PLACE 1, REPLACE 1
  - Paper 18:09:56.056: PLACE_ARRIVAL `er05c-00000132` BID 2541.46 (top Paper 2541.48/2541.49)
  - Paper 18:09:56.066: ORDER_ACK `er05c-00000132`
- Saldi: USDT 171.9604 · ETH 0.32384 · costo medio 2544.254 · P&L realizzato -4.1084 · fee 4.7732 · equity@mid 994.9949; disponibile USDT 99.507 / ETH 0.20582; ordini attivi 5

### t+00192.0s · ciclo 192 · decisione locale 18:09:58.859 UTC
- Frontiera Paper exchange 18:09:56.565 → 18:09:57.565; compensazione 2481 ms; ammessi 2 trade, 236 livelli, 10 top; differiti 328; non ancora disponibili 41877
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (113.37259), pubblicato 18:09:58.600, età 24 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, PLACE 1, REPLACE 1
  - CANCEL BID 2541.46 × 0.00595 `er05c-00000132`
- Saldi: USDT 171.9604 · ETH 0.32384 · costo medio 2544.254 · P&L realizzato -4.1084 · fee 4.7732 · equity@mid 994.9949; disponibile USDT 99.507 / ETH 0.20582; ordini attivi 5

### t+00194.0s · ciclo 194 · decisione locale 18:10:00.859 UTC
- Frontiera Paper exchange 18:09:58.565 → 18:09:59.565; compensazione 2481 ms; ammessi 5 trade, 294 livelli, 10 top; differiti 412; non ancora disponibili 41190
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (141.73142), pubblicato 18:10:00.600, età 19 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, PLACE 1, REPLACE 1
  - Paper 18:09:59.076: CANCEL_ARRIVAL `er05c-00000132`
  - Paper 18:09:59.106: CANCEL_EFFECTIVE `er05c-00000132`
  - Risposta CANCEL_CONFIRMED `er05c-00000132`
- Saldi: USDT 171.9604 · ETH 0.32384 · costo medio 2544.254 · P&L realizzato -4.1084 · fee 4.7732 · equity@mid 994.9949; disponibile USDT 114.6438 / ETH 0.20582; ordini attivi 4

### t+00195.0s · ciclo 195 · decisione locale 18:10:01.859 UTC
- Frontiera Paper exchange 18:09:59.565 → 18:10:00.565; compensazione 2482 ms; ammessi 3 trade, 352 livelli, 10 top; differiti 241; non ancora disponibili 40996
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (99.26965), pubblicato 18:10:01.600, età 24 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, PLACE 2
  - PLACE BID 2541.46 × 0.00595 `er05c-00000133`
- Saldi: USDT 171.9604 · ETH 0.32384 · costo medio 2544.254 · P&L realizzato -4.1084 · fee 4.7732 · equity@mid 994.9949; disponibile USDT 99.507 / ETH 0.20582; ordini attivi 5

### t+00197.0s · ciclo 197 · decisione locale 18:10:03.859 UTC
- Frontiera Paper exchange 18:10:01.565 → 18:10:02.565; compensazione 2482 ms; ammessi 0 trade, 223 livelli, 10 top; differiti 235; non ancora disponibili 40542
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (100.34359), pubblicato 18:10:03.600, età 23 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, PLACE 1, REPLACE 1
  - Paper 18:10:02.057: PLACE_ARRIVAL `er05c-00000133` BID 2541.46 (top Paper 2541.48/2541.49)
  - Paper 18:10:02.067: ORDER_ACK `er05c-00000133`
- Saldi: USDT 171.9604 · ETH 0.32384 · costo medio 2544.254 · P&L realizzato -4.1084 · fee 4.7732 · equity@mid 994.9949; disponibile USDT 99.507 / ETH 0.20582; ordini attivi 5

### t+00198.0s · ciclo 198 · decisione locale 18:10:04.859 UTC
- Frontiera Paper exchange 18:10:02.565 → 18:10:03.565; compensazione 2482 ms; ammessi 6 trade, 194 livelli, 10 top; differiti 282; non ancora disponibili 40285
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (123.33665), pubblicato 18:10:04.600, età 21 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, PLACE 1, REPLACE 1
  - CANCEL BID 2541.46 × 0.00595 `er05c-00000133`
- Saldi: USDT 171.9604 · ETH 0.32384 · costo medio 2544.254 · P&L realizzato -4.1084 · fee 4.7732 · equity@mid 994.9949; disponibile USDT 99.507 / ETH 0.20582; ordini attivi 5

### t+00200.0s · ciclo 200 · decisione locale 18:10:06.859 UTC
- Frontiera Paper exchange 18:10:04.565 → 18:10:05.565; compensazione 2482 ms; ammessi 2 trade, 265 livelli, 10 top; differiti 283; non ancora disponibili 39747
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (171.98265), pubblicato 18:10:06.601, età 23 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, PLACE 1, REPLACE 1
  - Paper 18:10:05.077: CANCEL_ARRIVAL `er05c-00000133`
  - Paper 18:10:05.107: CANCEL_EFFECTIVE `er05c-00000133`
  - Risposta CANCEL_CONFIRMED `er05c-00000133`
- Saldi: USDT 171.9604 · ETH 0.32384 · costo medio 2544.254 · P&L realizzato -4.1084 · fee 4.7732 · equity@mid 994.9949; disponibile USDT 114.6438 / ETH 0.20582; ordini attivi 4

### t+00201.0s · ciclo 201 · decisione locale 18:10:07.859 UTC
- Frontiera Paper exchange 18:10:05.565 → 18:10:06.564; compensazione 2482 ms; ammessi 3 trade, 241 livelli, 10 top; differiti 279; non ancora disponibili 39497
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (162.0968), pubblicato 18:10:07.600, età 23 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, PLACE 2
  - PLACE BID 2541.46 × 0.00595 `er05c-00000134`
- Saldi: USDT 171.9604 · ETH 0.32384 · costo medio 2544.254 · P&L realizzato -4.1084 · fee 4.7732 · equity@mid 994.9949; disponibile USDT 99.507 / ETH 0.20582; ordini attivi 5

### t+00203.0s · ciclo 203 · decisione locale 18:10:09.859 UTC
- Frontiera Paper exchange 18:10:07.564 → 18:10:08.564; compensazione 2483 ms; ammessi 3 trade, 348 livelli, 10 top; differiti 783; non ancora disponibili 38370
- Mercato visto a D: bid 2541.64 (4.10556) / ask 2541.65 (0.424), pubblicato 18:10:09.600, età 23 ms
- Quote Engine (quote_generated): BID 2541.63, 2541.62, 2541.61 | ASK 2541.66, 2541.67, 2541.68
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 1, REPLACE 5
  - CANCEL ASK 2541.5 × 0.03934 `er05c-00000129`
  - CANCEL ASK 2541.51 × 0.03934 `er05c-00000130`
  - CANCEL ASK 2541.52 × 0.03934 `er05c-00000131`
  - CANCEL BID 2541.47 × 0.02253 `er05c-00000128`
  - Paper 18:10:08.057: PLACE_ARRIVAL `er05c-00000134` BID 2541.46 (top Paper 2541.48/2541.49)
  - Paper 18:10:08.067: ORDER_ACK `er05c-00000134`
- Saldi: USDT 171.9604 · ETH 0.32384 · costo medio 2544.254 · P&L realizzato -4.1084 · fee 4.7732 · equity@mid 995.0467; disponibile USDT 99.507 / ETH 0.20582; ordini attivi 5

### t+00204.0s · ciclo 204 · decisione locale 18:10:10.859 UTC
- Frontiera Paper exchange 18:10:08.564 → 18:10:09.564; compensazione 2483 ms; ammessi 6 trade, 733 livelli, 10 top; differiti 371; non ancora disponibili 38033
- Mercato visto a D: bid 2541.64 (4.10556) / ask 2541.65 (41.79292), pubblicato 18:10:10.599, età 24 ms
- Quote Engine (quote_generated): BID 2541.63, 2541.62, 2541.61 | ASK 2541.66, 2541.67, 2541.68
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 1, REPLACE 5
  - CANCEL BID 2541.46 × 0.00595 `er05c-00000134`
  - **FILL** ASK 0.03934 @ 2541.5 `er05c-00000129` fill `paper:er05c:fill-00000070` causa THROUGH
  - **FILL** ASK 0.03934 @ 2541.51 `er05c-00000130` fill `paper:er05c:fill-00000071` causa THROUGH
  - **FILL** ASK 0.03934 @ 2541.52 `er05c-00000131` fill `paper:er05c:fill-00000072` causa THROUGH
- Saldi: USDT 471.6094 · ETH 0.20582 · costo medio 2544.254 · P&L realizzato -4.7322 · fee 5.0732 · equity@mid 994.7308; disponibile USDT 399.1561 / ETH 0.20582; ordini attivi 2

### t+00205.0s · ciclo 205 · decisione locale 18:10:11.859 UTC
- Frontiera Paper exchange 18:10:09.564 → 18:10:10.564; compensazione 2484 ms; ammessi 4 trade, 338 livelli, 10 top; differiti 321; non ancora disponibili 37731
- Mercato visto a D: bid 2541.64 (4.10556) / ask 2541.65 (41.79292), pubblicato 18:10:11.600, età 23 ms
- Quote Engine (quote_generated): BID 2541.63, 2541.62, 2541.61 | ASK 2541.66, 2541.67, 2541.68
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 4, REPLACE 2
  - PLACE ASK 2541.66 × 0.03934 `er05c-00000135`
  - PLACE ASK 2541.67 × 0.03934 `er05c-00000136`
  - PLACE ASK 2541.68 × 0.03934 `er05c-00000137`
  - PLACE BID 2541.63 × 0.03934 `er05c-00000138`
  - Paper 18:10:10.077: CANCEL_ARRIVAL `er05c-00000129`
  - Paper 18:10:10.077: CANCEL_ARRIVAL `er05c-00000130`
  - Paper 18:10:10.077: CANCEL_ARRIVAL `er05c-00000131`
  - Paper 18:10:10.077: CANCEL_ARRIVAL `er05c-00000128`
  - Paper 18:10:10.107: CANCEL_EFFECTIVE `er05c-00000129`
  - Paper 18:10:10.107: CANCEL_EFFECTIVE `er05c-00000130`
  - Paper 18:10:10.107: CANCEL_EFFECTIVE `er05c-00000131`
  - Paper 18:10:10.107: CANCEL_EFFECTIVE `er05c-00000128`
  - Risposta CANCEL_REJECTED `er05c-00000129` (order_already_filled)
  - Risposta CANCEL_REJECTED `er05c-00000130` (order_already_filled)
  - Risposta CANCEL_REJECTED `er05c-00000131` (order_already_filled)
  - Risposta CANCEL_CONFIRMED `er05c-00000128`
- Saldi: USDT 471.6094 · ETH 0.20582 · costo medio 2544.254 · P&L realizzato -4.7322 · fee 5.0732 · equity@mid 994.7308; disponibile USDT 356.3849 / ETH 0.0878; ordini attivi 5

### t+00206.0s · ciclo 206 · decisione locale 18:10:12.859 UTC
- Frontiera Paper exchange 18:10:10.564 → 18:10:11.564; compensazione 2484 ms; ammessi 3 trade, 291 livelli, 10 top; differiti 275; non ancora disponibili 37473
- Mercato visto a D: bid 2541.64 (4.10556) / ask 2541.65 (41.79292), pubblicato 18:10:12.600, età 23 ms
- Quote Engine (quote_generated): BID 2541.63, 2541.62, 2541.61 | ASK 2541.66, 2541.67, 2541.68
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, PLACE 1, REPLACE 1
  - PLACE BID 2541.62 × 0.03934 `er05c-00000139`
  - Paper 18:10:11.077: CANCEL_ARRIVAL `er05c-00000134`
  - Paper 18:10:11.107: CANCEL_EFFECTIVE `er05c-00000134`
  - Risposta CANCEL_CONFIRMED `er05c-00000134`
- Saldi: USDT 471.6094 · ETH 0.20582 · costo medio 2544.254 · P&L realizzato -4.7322 · fee 5.0732 · equity@mid 994.7308; disponibile USDT 271.4344 / ETH 0.0878; ordini attivi 5

### t+00207.0s · ciclo 207 · decisione locale 18:10:13.859 UTC
- Frontiera Paper exchange 18:10:11.564 → 18:10:12.564; compensazione 2484 ms; ammessi 7 trade, 221 livelli, 10 top; differiti 326; non ancora disponibili 37184
- Mercato visto a D: bid 2541.64 (4.10556) / ask 2541.65 (49.82159), pubblicato 18:10:13.600, età 24 ms
- Quote Engine (quote_generated): BID 2541.63, 2541.62, 2541.61 | ASK 2541.66, 2541.67, 2541.68
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 5, PLACE 1
  - PLACE BID 2541.61 × 0.03934 `er05c-00000140`
  - Paper 18:10:12.058: PLACE_ARRIVAL `er05c-00000135` ASK 2541.66 (top Paper 2541.64/2541.65)
  - Paper 18:10:12.058: PLACE_ARRIVAL `er05c-00000136` ASK 2541.67 (top Paper 2541.64/2541.65)
  - Paper 18:10:12.058: PLACE_ARRIVAL `er05c-00000137` ASK 2541.68 (top Paper 2541.64/2541.65)
  - Paper 18:10:12.058: PLACE_ARRIVAL `er05c-00000138` BID 2541.63 (top Paper 2541.64/2541.65)
  - Paper 18:10:12.068: ORDER_ACK `er05c-00000135`
  - Paper 18:10:12.068: ORDER_ACK `er05c-00000136`
  - Paper 18:10:12.068: ORDER_ACK `er05c-00000137`
  - Paper 18:10:12.068: ORDER_ACK `er05c-00000138`
- Saldi: USDT 471.6094 · ETH 0.20582 · costo medio 2544.254 · P&L realizzato -4.7322 · fee 5.0732 · equity@mid 994.7308; disponibile USDT 171.3475 / ETH 0.0878; ordini attivi 6

### t+00208.0s · ciclo 208 · decisione locale 18:10:14.859 UTC
- Frontiera Paper exchange 18:10:12.564 → 18:10:13.564; compensazione 2484 ms; ammessi 4 trade, 286 livelli, 10 top; differiti 294; non ancora disponibili 36916
- Mercato visto a D: bid 2541.64 (4.10556) / ask 2541.65 (53.1999), pubblicato 18:10:14.600, età 23 ms
- Quote Engine (quote_generated): BID 2541.63, 2541.62, 2541.61 | ASK 2541.66, 2541.67, 2541.68
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 6
  - Paper 18:10:13.058: PLACE_ARRIVAL `er05c-00000139` BID 2541.62 (top Paper 2541.64/2541.65)
  - Paper 18:10:13.068: ORDER_ACK `er05c-00000139`
- Saldi: USDT 471.6094 · ETH 0.20582 · costo medio 2544.254 · P&L realizzato -4.7322 · fee 5.0732 · equity@mid 994.7308; disponibile USDT 171.3475 / ETH 0.0878; ordini attivi 6

### t+00209.0s · ciclo 209 · decisione locale 18:10:15.859 UTC
- Frontiera Paper exchange 18:10:13.564 → 18:10:14.564; compensazione 2484 ms; ammessi 4 trade, 262 livelli, 10 top; differiti 228; non ancora disponibili 36706
- Mercato visto a D: bid 2541.64 (4.10556) / ask 2541.65 (49.5534), pubblicato 18:10:15.600, età 24 ms
- Quote Engine (quote_generated): BID 2541.63, 2541.62, 2541.61 | ASK 2541.66, 2541.67, 2541.68
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 6
  - Paper 18:10:14.058: PLACE_ARRIVAL `er05c-00000140` BID 2541.61 (top Paper 2541.64/2541.65)
  - Paper 18:10:14.068: ORDER_ACK `er05c-00000140`
- Saldi: USDT 471.6094 · ETH 0.20582 · costo medio 2544.254 · P&L realizzato -4.7322 · fee 5.0732 · equity@mid 994.7308; disponibile USDT 171.3475 / ETH 0.0878; ordini attivi 6

### t+00210.0s · ciclo 210 · decisione locale 18:10:16.859 UTC
- Frontiera Paper exchange 18:10:14.564 → 18:10:15.564; compensazione 2484 ms; ammessi 3 trade, 202 livelli, 10 top; differiti 609; non ancora disponibili 36110
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (81.98123), pubblicato 18:10:16.600, età 21 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 6
  - CANCEL ASK 2541.66 × 0.03934 `er05c-00000135`
  - CANCEL ASK 2541.67 × 0.03934 `er05c-00000136`
  - CANCEL ASK 2541.68 × 0.03934 `er05c-00000137`
  - CANCEL BID 2541.61 × 0.03934 `er05c-00000140`
  - CANCEL BID 2541.62 × 0.03934 `er05c-00000139`
  - CANCEL BID 2541.63 × 0.03934 `er05c-00000138`
- Saldi: USDT 471.6094 · ETH 0.20582 · costo medio 2544.254 · P&L realizzato -4.7322 · fee 5.0732 · equity@mid 994.6979; disponibile USDT 171.3475 / ETH 0.0878; ordini attivi 6

### t+00212.0s · ciclo 212 · decisione locale 18:10:18.859 UTC
- Frontiera Paper exchange 18:10:16.563 → 18:10:17.563; compensazione 2485 ms; ammessi 4 trade, 660 livelli, 10 top; differiti 387; non ancora disponibili 35127
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (110.29408), pubblicato 18:10:18.600, età 23 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 6
  - Paper 18:10:17.078: CANCEL_ARRIVAL `er05c-00000135`
  - Paper 18:10:17.078: CANCEL_ARRIVAL `er05c-00000136`
  - Paper 18:10:17.078: CANCEL_ARRIVAL `er05c-00000137`
  - Paper 18:10:17.078: CANCEL_ARRIVAL `er05c-00000140`
  - Paper 18:10:17.078: CANCEL_ARRIVAL `er05c-00000139`
  - Paper 18:10:17.078: CANCEL_ARRIVAL `er05c-00000138`
  - Paper 18:10:17.108: CANCEL_EFFECTIVE `er05c-00000135`
  - Paper 18:10:17.108: CANCEL_EFFECTIVE `er05c-00000136`
  - Paper 18:10:17.108: CANCEL_EFFECTIVE `er05c-00000137`
  - Paper 18:10:17.108: CANCEL_EFFECTIVE `er05c-00000140`
  - Paper 18:10:17.108: CANCEL_EFFECTIVE `er05c-00000139`
  - Paper 18:10:17.108: CANCEL_EFFECTIVE `er05c-00000138`
  - **FILL** BID 0.03385 @ 2541.63 `er05c-00000138` fill `paper:er05c:fill-00000073` causa THROUGH
  - **FILL** BID 0.00549 @ 2541.63 `er05c-00000138` fill `paper:er05c:fill-00000074` causa THROUGH
  - **FILL** BID 0.03934 @ 2541.62 `er05c-00000139` fill `paper:er05c:fill-00000075` causa THROUGH
  - **FILL** BID 0.03934 @ 2541.61 `er05c-00000140` fill `paper:er05c:fill-00000076` causa THROUGH
  - Risposta CANCEL_CONFIRMED `er05c-00000135`
  - Risposta CANCEL_CONFIRMED `er05c-00000136`
  - Risposta CANCEL_CONFIRMED `er05c-00000137`
  - Risposta CANCEL_REJECTED `er05c-00000140` (order_already_filled)
  - Risposta CANCEL_REJECTED `er05c-00000139` (order_already_filled)
  - Risposta CANCEL_REJECTED `er05c-00000138` (order_already_filled)
- Saldi: USDT 171.3475 · ETH 0.32384 · costo medio 2544.2203 · P&L realizzato -4.7322 · fee 5.3731 · equity@mid 994.382; disponibile USDT 171.3475 / ETH 0.32384; ordini attivi 0

### t+00213.0s · ciclo 213 · decisione locale 18:10:19.859 UTC
- Frontiera Paper exchange 18:10:17.563 → 18:10:18.563; compensazione 2485 ms; ammessi 5 trade, 348 livelli, 10 top; differiti 340; non ancora disponibili 34811
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (110.29408), pubblicato 18:10:19.600, età 23 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 6
  - PLACE ASK 2541.5 × 0.03934 `er05c-00000141`
  - PLACE ASK 2541.51 × 0.03934 `er05c-00000142`
  - PLACE ASK 2541.52 × 0.03934 `er05c-00000143`
  - PLACE BID 2541.46 × 0.00581 `er05c-00000144`
  - PLACE BID 2541.47 × 0.02245 `er05c-00000145`
- Saldi: USDT 171.3475 · ETH 0.32384 · costo medio 2544.2203 · P&L realizzato -4.7322 · fee 5.3731 · equity@mid 994.382; disponibile USDT 99.4538 / ETH 0.20582; ordini attivi 5

### t+00215.0s · ciclo 215 · decisione locale 18:10:21.859 UTC
- Frontiera Paper exchange 18:10:19.563 → 18:10:20.563; compensazione 2486 ms; ammessi 3 trade, 409 livelli, 10 top; differiti 313; non ancora disponibili 34114
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (122.99805), pubblicato 18:10:21.600, età 23 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, PLACE 1, REPLACE 1
  - Paper 18:10:20.058: PLACE_ARRIVAL `er05c-00000141` ASK 2541.5 (top Paper 2541.48/2541.49)
  - Paper 18:10:20.058: PLACE_ARRIVAL `er05c-00000142` ASK 2541.51 (top Paper 2541.48/2541.49)
  - Paper 18:10:20.058: PLACE_ARRIVAL `er05c-00000143` ASK 2541.52 (top Paper 2541.48/2541.49)
  - Paper 18:10:20.058: PLACE_ARRIVAL `er05c-00000144` BID 2541.46 (top Paper 2541.48/2541.49)
  - Paper 18:10:20.058: PLACE_ARRIVAL `er05c-00000145` BID 2541.47 (top Paper 2541.48/2541.49)
  - Paper 18:10:20.068: ORDER_ACK `er05c-00000141`
  - Paper 18:10:20.068: ORDER_ACK `er05c-00000142`
  - Paper 18:10:20.068: ORDER_ACK `er05c-00000143`
  - Paper 18:10:20.068: ORDER_ACK `er05c-00000144`
  - Paper 18:10:20.068: ORDER_ACK `er05c-00000145`
- Saldi: USDT 171.3475 · ETH 0.32384 · costo medio 2544.2203 · P&L realizzato -4.7322 · fee 5.3731 · equity@mid 994.382; disponibile USDT 99.4538 / ETH 0.20582; ordini attivi 5

### t+00216.0s · ciclo 216 · decisione locale 18:10:22.859 UTC
- Frontiera Paper exchange 18:10:20.563 → 18:10:21.563; compensazione 2486 ms; ammessi 3 trade, 262 livelli, 10 top; differiti 363; non ancora disponibili 33789
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (123.25376), pubblicato 18:10:22.600, età 23 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, PLACE 1, REPLACE 1
  - CANCEL BID 2541.46 × 0.00581 `er05c-00000144`
- Saldi: USDT 171.3475 · ETH 0.32384 · costo medio 2544.2203 · P&L realizzato -4.7322 · fee 5.3731 · equity@mid 994.382; disponibile USDT 99.4538 / ETH 0.20582; ordini attivi 5

### t+00218.0s · ciclo 218 · decisione locale 18:10:24.859 UTC
- Frontiera Paper exchange 18:10:22.563 → 18:10:23.563; compensazione 2486 ms; ammessi 4 trade, 271 livelli, 10 top; differiti 289; non ancora disponibili 33289
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (123.25219), pubblicato 18:10:24.600, età 23 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, PLACE 1, REPLACE 1
  - Paper 18:10:23.079: CANCEL_ARRIVAL `er05c-00000144`
  - Paper 18:10:23.109: CANCEL_EFFECTIVE `er05c-00000144`
  - Risposta CANCEL_CONFIRMED `er05c-00000144`
- Saldi: USDT 171.3475 · ETH 0.32384 · costo medio 2544.2203 · P&L realizzato -4.7322 · fee 5.3731 · equity@mid 994.382; disponibile USDT 114.2344 / ETH 0.20582; ordini attivi 4

### t+00219.0s · ciclo 219 · decisione locale 18:10:25.859 UTC
- Frontiera Paper exchange 18:10:23.563 → 18:10:24.563; compensazione 2486 ms; ammessi 4 trade, 272 livelli, 10 top; differiti 239; non ancora disponibili 33053
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (123.67519), pubblicato 18:10:25.600, età 24 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, PLACE 2
  - PLACE BID 2541.46 × 0.00581 `er05c-00000146`
- Saldi: USDT 171.3475 · ETH 0.32384 · costo medio 2544.2203 · P&L realizzato -4.7322 · fee 5.3731 · equity@mid 994.382; disponibile USDT 99.4538 / ETH 0.20582; ordini attivi 5

### t+00221.0s · ciclo 221 · decisione locale 18:10:27.859 UTC
- Frontiera Paper exchange 18:10:25.563 → 18:10:26.562; compensazione 2486 ms; ammessi 4 trade, 287 livelli, 10 top; differiti 281; non ancora disponibili 32505
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (60.1291), pubblicato 18:10:27.600, età 23 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, PLACE 1, REPLACE 1
  - Paper 18:10:26.059: PLACE_ARRIVAL `er05c-00000146` BID 2541.46 (top Paper 2541.48/2541.49)
  - Paper 18:10:26.069: ORDER_ACK `er05c-00000146`
- Saldi: USDT 171.3475 · ETH 0.32384 · costo medio 2544.2203 · P&L realizzato -4.7322 · fee 5.3731 · equity@mid 994.382; disponibile USDT 99.4538 / ETH 0.20582; ordini attivi 5

### t+00222.0s · ciclo 222 · decisione locale 18:10:28.859 UTC
- Frontiera Paper exchange 18:10:26.562 → 18:10:27.562; compensazione 2487 ms; ammessi 3 trade, 250 livelli, 10 top; differiti 242; non ancora disponibili 32281
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (124.59793), pubblicato 18:10:28.600, età 22 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, PLACE 1, REPLACE 1
  - CANCEL BID 2541.46 × 0.00581 `er05c-00000146`
- Saldi: USDT 171.3475 · ETH 0.32384 · costo medio 2544.2203 · P&L realizzato -4.7322 · fee 5.3731 · equity@mid 994.382; disponibile USDT 99.4538 / ETH 0.20582; ordini attivi 5

### t+00224.0s · ciclo 224 · decisione locale 18:10:30.859 UTC
- Frontiera Paper exchange 18:10:28.562 → 18:10:29.562; compensazione 2487 ms; ammessi 3 trade, 204 livelli, 10 top; differiti 235; non ancora disponibili 31854
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (124.59793), pubblicato 18:10:30.600, età 22 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, PLACE 1, REPLACE 1
  - Paper 18:10:29.079: CANCEL_ARRIVAL `er05c-00000146`
  - Paper 18:10:29.109: CANCEL_EFFECTIVE `er05c-00000146`
  - Risposta CANCEL_CONFIRMED `er05c-00000146`
- Saldi: USDT 171.3475 · ETH 0.32384 · costo medio 2544.2203 · P&L realizzato -4.7322 · fee 5.3731 · equity@mid 994.382; disponibile USDT 114.2344 / ETH 0.20582; ordini attivi 4

### t+00225.0s · ciclo 225 · decisione locale 18:10:31.859 UTC
- Frontiera Paper exchange 18:10:29.562 → 18:10:30.562; compensazione 2488 ms; ammessi 4 trade, 204 livelli, 10 top; differiti 218; non ancora disponibili 31653
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (124.59793), pubblicato 18:10:31.600, età 23 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, PLACE 2
  - PLACE BID 2541.46 × 0.00581 `er05c-00000147`
- Saldi: USDT 171.3475 · ETH 0.32384 · costo medio 2544.2203 · P&L realizzato -4.7322 · fee 5.3731 · equity@mid 994.382; disponibile USDT 99.4538 / ETH 0.20582; ordini attivi 5

### t+00227.0s · ciclo 227 · decisione locale 18:10:33.859 UTC
- Frontiera Paper exchange 18:10:31.562 → 18:10:32.562; compensazione 2488 ms; ammessi 3 trade, 218 livelli, 10 top; differiti 221; non ancora disponibili 31220
- Mercato visto a D: bid 2541.48 (7.86549) / ask 2541.49 (60.14525), pubblicato 18:10:33.600, età 23 ms
- Quote Engine (quote_generated): BID 2541.47, 2541.46, 2541.45 | ASK 2541.5, 2541.51, 2541.52
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, PLACE 1, REPLACE 1
  - Paper 18:10:32.060: PLACE_ARRIVAL `er05c-00000147` BID 2541.46 (top Paper 2541.48/2541.49)
  - Paper 18:10:32.070: ORDER_ACK `er05c-00000147`
- Saldi: USDT 171.3475 · ETH 0.32384 · costo medio 2544.2203 · P&L realizzato -4.7322 · fee 5.3731 · equity@mid 994.382; disponibile USDT 99.4538 / ETH 0.20582; ordini attivi 5

### t+00228.0s · ciclo 228 · decisione locale 18:10:34.859 UTC
- Frontiera Paper exchange 18:10:32.562 → 18:10:33.562; compensazione 2488 ms; ammessi 3 trade, 183 livelli, 10 top; differiti 425; non ancora disponibili 30820
- Mercato visto a D: bid 2541.01 (4.10556) / ask 2541.02 (141.02985), pubblicato 18:10:34.600, età 23 ms
- Quote Engine (quote_generated): BID 2541.0, 2540.99, 2540.98 | ASK 2541.03, 2541.04, 2541.05
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 1, REPLACE 5
  - CANCEL ASK 2541.5 × 0.03934 `er05c-00000141`
  - CANCEL ASK 2541.51 × 0.03934 `er05c-00000142`
  - CANCEL ASK 2541.52 × 0.03934 `er05c-00000143`
  - CANCEL BID 2541.46 × 0.00581 `er05c-00000147`
  - CANCEL BID 2541.47 × 0.02245 `er05c-00000145`
- Saldi: USDT 171.3475 · ETH 0.32384 · costo medio 2544.2203 · P&L realizzato -4.7322 · fee 5.3731 · equity@mid 994.2298; disponibile USDT 99.4538 / ETH 0.20582; ordini attivi 5

### t+00230.0s · ciclo 230 · decisione locale 18:10:36.859 UTC
- Frontiera Paper exchange 18:10:34.562 → 18:10:35.562; compensazione 2488 ms; ammessi 0 trade, 445 livelli, 10 top; differiti 355; non ancora disponibili 30051
- Mercato visto a D: bid 2541.01 (4.10556) / ask 2541.02 (143.48049), pubblicato 18:10:36.600, età 23 ms
- Quote Engine (quote_generated): BID 2541.0, 2540.99, 2540.98 | ASK 2541.03, 2541.04, 2541.05
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 1, REPLACE 5
  - Paper 18:10:35.080: CANCEL_ARRIVAL `er05c-00000141`
  - Paper 18:10:35.080: CANCEL_ARRIVAL `er05c-00000142`
  - Paper 18:10:35.080: CANCEL_ARRIVAL `er05c-00000143`
  - Paper 18:10:35.080: CANCEL_ARRIVAL `er05c-00000147`
  - Paper 18:10:35.080: CANCEL_ARRIVAL `er05c-00000145`
  - Paper 18:10:35.110: CANCEL_EFFECTIVE `er05c-00000141`
  - Paper 18:10:35.110: CANCEL_EFFECTIVE `er05c-00000142`
  - Paper 18:10:35.110: CANCEL_EFFECTIVE `er05c-00000143`
  - Paper 18:10:35.110: CANCEL_EFFECTIVE `er05c-00000147`
  - Paper 18:10:35.110: CANCEL_EFFECTIVE `er05c-00000145`
  - Risposta CANCEL_CONFIRMED `er05c-00000141`
  - Risposta CANCEL_CONFIRMED `er05c-00000142`
  - Risposta CANCEL_CONFIRMED `er05c-00000143`
  - Risposta CANCEL_CONFIRMED `er05c-00000147`
  - Risposta CANCEL_CONFIRMED `er05c-00000145`
- Saldi: USDT 171.3475 · ETH 0.32384 · costo medio 2544.2203 · P&L realizzato -4.7322 · fee 5.3731 · equity@mid 994.2298; disponibile USDT 171.3475 / ETH 0.32384; ordini attivi 0

### t+00231.0s · ciclo 231 · decisione locale 18:10:37.859 UTC
- Frontiera Paper exchange 18:10:35.562 → 18:10:36.561; compensazione 2488 ms; ammessi 0 trade, 304 livelli, 10 top; differiti 337; non ancora disponibili 29755
- Mercato visto a D: bid 2541.02 (4.10556) / ask 2541.03 (49.27767), pubblicato 18:10:37.600, età 22 ms
- Quote Engine (quote_generated): BID 2541.01, 2541.0, 2540.99 | ASK 2541.04, 2541.05, 2541.06
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 6
  - PLACE ASK 2541.04 × 0.03935 `er05c-00000148`
  - PLACE ASK 2541.05 × 0.03935 `er05c-00000149`
  - PLACE ASK 2541.06 × 0.03935 `er05c-00000150`
  - PLACE BID 2541.0 × 0.00582 `er05c-00000151`
  - PLACE BID 2541.01 × 0.02245 `er05c-00000152`
- Saldi: USDT 171.3475 · ETH 0.32384 · costo medio 2544.2203 · P&L realizzato -4.7322 · fee 5.3731 · equity@mid 994.233; disponibile USDT 99.4414 / ETH 0.20579; ordini attivi 5

### t+00233.0s · ciclo 233 · decisione locale 18:10:39.859 UTC
- Frontiera Paper exchange 18:10:37.561 → 18:10:38.561; compensazione 2489 ms; ammessi 0 trade, 247 livelli, 10 top; differiti 276; non ancora disponibili 29250
- Mercato visto a D: bid 2541.02 (4.10556) / ask 2541.03 (50.15803), pubblicato 18:10:39.600, età 23 ms
- Quote Engine (quote_generated): BID 2541.01, 2541.0, 2540.99 | ASK 2541.04, 2541.05, 2541.06
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, PLACE 1, REPLACE 1
  - Paper 18:10:38.060: PLACE_ARRIVAL `er05c-00000148` ASK 2541.04 (top Paper 2541.02/2541.03)
  - Paper 18:10:38.060: PLACE_ARRIVAL `er05c-00000149` ASK 2541.05 (top Paper 2541.02/2541.03)
  - Paper 18:10:38.060: PLACE_ARRIVAL `er05c-00000150` ASK 2541.06 (top Paper 2541.02/2541.03)
  - Paper 18:10:38.060: PLACE_ARRIVAL `er05c-00000151` BID 2541.0 (top Paper 2541.02/2541.03)
  - Paper 18:10:38.060: PLACE_ARRIVAL `er05c-00000152` BID 2541.01 (top Paper 2541.02/2541.03)
  - Paper 18:10:38.070: ORDER_ACK `er05c-00000148`
  - Paper 18:10:38.070: ORDER_ACK `er05c-00000149`
  - Paper 18:10:38.070: ORDER_ACK `er05c-00000150`
  - Paper 18:10:38.070: ORDER_ACK `er05c-00000151`
  - Paper 18:10:38.070: ORDER_ACK `er05c-00000152`
- Saldi: USDT 171.3475 · ETH 0.32384 · costo medio 2544.2203 · P&L realizzato -4.7322 · fee 5.3731 · equity@mid 994.233; disponibile USDT 99.4414 / ETH 0.20579; ordini attivi 5

### t+00234.0s · ciclo 234 · decisione locale 18:10:40.859 UTC
- Frontiera Paper exchange 18:10:38.561 → 18:10:39.561; compensazione 2489 ms; ammessi 0 trade, 232 livelli, 10 top; differiti 351; non ancora disponibili 28933
- Mercato visto a D: bid 2540.98 (0.00118) / ask 2540.99 (77.86193), pubblicato 18:10:40.600, età 23 ms
- Quote Engine (quote_generated): BID 2540.97, 2540.96, 2540.95 | ASK 2541.0, 2541.01, 2541.02
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 1, REPLACE 5
  - CANCEL ASK 2541.04 × 0.03935 `er05c-00000148`
  - CANCEL ASK 2541.05 × 0.03935 `er05c-00000149`
  - CANCEL ASK 2541.06 × 0.03935 `er05c-00000150`
  - CANCEL BID 2541.0 × 0.00582 `er05c-00000151`
  - CANCEL BID 2541.01 × 0.02245 `er05c-00000152`
- Saldi: USDT 171.3475 · ETH 0.32384 · costo medio 2544.2203 · P&L realizzato -4.7322 · fee 5.3731 · equity@mid 994.2201; disponibile USDT 99.4414 / ETH 0.20579; ordini attivi 5

### t+00236.0s · ciclo 236 · decisione locale 18:10:42.859 UTC
- Frontiera Paper exchange 18:10:40.561 → 18:10:41.561; compensazione 2490 ms; ammessi 4 trade, 530 livelli, 10 top; differiti 545; non ancora disponibili 27861
- Mercato visto a D: bid 2540.98 (0.00118) / ask 2540.99 (132.07625), pubblicato 18:10:42.600, età 22 ms
- Quote Engine (quote_generated): BID 2540.97, 2540.96, 2540.95 | ASK 2541.0, 2541.01, 2541.02
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 1, REPLACE 5
  - Paper 18:10:41.080: CANCEL_ARRIVAL `er05c-00000148`
  - Paper 18:10:41.080: CANCEL_ARRIVAL `er05c-00000149`
  - Paper 18:10:41.080: CANCEL_ARRIVAL `er05c-00000150`
  - Paper 18:10:41.080: CANCEL_ARRIVAL `er05c-00000151`
  - Paper 18:10:41.080: CANCEL_ARRIVAL `er05c-00000152`
  - Paper 18:10:41.110: CANCEL_EFFECTIVE `er05c-00000148`
  - Paper 18:10:41.110: CANCEL_EFFECTIVE `er05c-00000149`
  - Paper 18:10:41.110: CANCEL_EFFECTIVE `er05c-00000150`
  - Paper 18:10:41.110: CANCEL_EFFECTIVE `er05c-00000151`
  - Paper 18:10:41.110: CANCEL_EFFECTIVE `er05c-00000152`
  - Risposta CANCEL_CONFIRMED `er05c-00000148`
  - Risposta CANCEL_CONFIRMED `er05c-00000149`
  - Risposta CANCEL_CONFIRMED `er05c-00000150`
  - Risposta CANCEL_CONFIRMED `er05c-00000151`
  - Risposta CANCEL_CONFIRMED `er05c-00000152`
- Saldi: USDT 171.3475 · ETH 0.32384 · costo medio 2544.2203 · P&L realizzato -4.7322 · fee 5.3731 · equity@mid 994.2201; disponibile USDT 171.3475 / ETH 0.32384; ordini attivi 0

### t+00237.0s · ciclo 237 · decisione locale 18:10:43.859 UTC
- Frontiera Paper exchange 18:10:41.561 → 18:10:42.561; compensazione 2490 ms; ammessi 6 trade, 495 livelli, 10 top; differiti 261; non ancora disponibili 27634
- Mercato visto a D: bid 2540.98 (0.00118) / ask 2540.99 (132.07625), pubblicato 18:10:43.600, età 23 ms
- Quote Engine (quote_generated): BID 2540.97, 2540.96, 2540.95 | ASK 2541.0, 2541.01, 2541.02
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 6
  - PLACE ASK 2541.0 × 0.03935 `er05c-00000153`
  - PLACE ASK 2541.01 × 0.03935 `er05c-00000154`
  - PLACE ASK 2541.02 × 0.03935 `er05c-00000155`
  - PLACE BID 2540.96 × 0.00583 `er05c-00000156`
  - PLACE BID 2540.97 × 0.02245 `er05c-00000157`
- Saldi: USDT 171.3475 · ETH 0.32384 · costo medio 2544.2203 · P&L realizzato -4.7322 · fee 5.3731 · equity@mid 994.2201; disponibile USDT 99.4171 / ETH 0.20579; ordini attivi 5

### t+00239.0s · ciclo 239 · decisione locale 18:10:45.859 UTC
- Frontiera Paper exchange 18:10:43.561 → 18:10:44.561; compensazione 2490 ms; ammessi 3 trade, 313 livelli, 10 top; differiti 273; non ancora disponibili 27048
- Mercato visto a D: bid 2540.96 (0.00118) / ask 2540.97 (142.82172), pubblicato 18:10:45.600, età 23 ms
- Quote Engine (quote_generated): BID 2540.95, 2540.94, 2540.93 | ASK 2540.98, 2540.99, 2541.0
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 1, PLACE 1, REPLACE 4
  - Paper 18:10:44.061: PLACE_ARRIVAL `er05c-00000153` ASK 2541.0 (top Paper 2540.98/2540.99)
  - Paper 18:10:44.061: PLACE_ARRIVAL `er05c-00000154` ASK 2541.01 (top Paper 2540.98/2540.99)
  - Paper 18:10:44.061: PLACE_ARRIVAL `er05c-00000155` ASK 2541.02 (top Paper 2540.98/2540.99)
  - Paper 18:10:44.061: PLACE_ARRIVAL `er05c-00000156` BID 2540.96 (top Paper 2540.98/2540.99)
  - Paper 18:10:44.061: PLACE_ARRIVAL `er05c-00000157` BID 2540.97 (top Paper 2540.98/2540.99)
  - Paper 18:10:44.071: ORDER_ACK `er05c-00000153`
  - Paper 18:10:44.071: ORDER_ACK `er05c-00000154`
  - Paper 18:10:44.071: ORDER_ACK `er05c-00000155`
  - Paper 18:10:44.071: ORDER_ACK `er05c-00000156`
  - Paper 18:10:44.071: ORDER_ACK `er05c-00000157`
- Saldi: USDT 171.3475 · ETH 0.32384 · costo medio 2544.2203 · P&L realizzato -4.7322 · fee 5.3731 · equity@mid 994.2136; disponibile USDT 99.4171 / ETH 0.20579; ordini attivi 5

### t+00240.0s · ciclo 240 · decisione locale 18:10:46.859 UTC
- Frontiera Paper exchange 18:10:44.561 → 18:10:45.561; compensazione 2490 ms; ammessi 6 trade, 210 livelli, 10 top; differiti 709; non ancora disponibili 26386
- Mercato visto a D: bid 2540.96 (4.10674) / ask 2540.97 (28.94285), pubblicato 18:10:46.600, età 22 ms
- Quote Engine (quote_generated): BID 2540.95, 2540.94, 2540.93 | ASK 2540.98, 2540.99, 2541.0
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 1, PLACE 1, REPLACE 4
  - CANCEL ASK 2541.01 × 0.03935 `er05c-00000154`
  - CANCEL ASK 2541.02 × 0.03935 `er05c-00000155`
  - CANCEL BID 2540.96 × 0.00583 `er05c-00000156`
  - CANCEL BID 2540.97 × 0.02245 `er05c-00000157`
  - **FILL** BID 0.02245 @ 2540.97 `er05c-00000157` fill `paper:er05c:fill-00000077` causa AMBIGUOUS
  - Opportunità non modellata `er05c-00000157`: trade SELL 0.01869 @ 2540.97 (unknown_queue), nessun fill creato
  - Opportunità non modellata `er05c-00000156`: trade SELL 0.06204 @ 2540.96 (unknown_queue), nessun fill creato
  - Opportunità non modellata `er05c-00000156`: trade SELL 0.0564 @ 2540.96 (unknown_queue), nessun fill creato
- Saldi: USDT 114.2457 · ETH 0.34629 · costo medio 2544.1743 · P&L realizzato -4.7322 · fee 5.4302 · equity@mid 994.1564; disponibile USDT 99.4171 / ETH 0.22824; ordini attivi 4

### t+00242.0s · ciclo 242 · decisione locale 18:10:48.859 UTC
- Frontiera Paper exchange 18:10:46.560 → 18:10:47.560; compensazione 2491 ms; ammessi 0 trade, 364 livelli, 10 top; differiti 410; non ancora disponibili 25650
- Mercato visto a D: bid 2540.96 (7.50674) / ask 2540.97 (22.5995), pubblicato 18:10:48.599, età 23 ms
- Quote Engine (quote_generated): BID 2540.95, 2540.94, 2540.93 | ASK 2540.98, 2540.99, 2541.0
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 1, PLACE 2, REPLACE 3
  - Paper 18:10:47.081: CANCEL_ARRIVAL `er05c-00000154`
  - Paper 18:10:47.081: CANCEL_ARRIVAL `er05c-00000155`
  - Paper 18:10:47.081: CANCEL_ARRIVAL `er05c-00000156`
  - Paper 18:10:47.081: CANCEL_ARRIVAL `er05c-00000157`
  - Paper 18:10:47.111: CANCEL_EFFECTIVE `er05c-00000154`
  - Paper 18:10:47.111: CANCEL_EFFECTIVE `er05c-00000155`
  - Paper 18:10:47.111: CANCEL_EFFECTIVE `er05c-00000156`
  - Paper 18:10:47.111: CANCEL_EFFECTIVE `er05c-00000157`
  - Risposta CANCEL_CONFIRMED `er05c-00000154`
  - Risposta CANCEL_CONFIRMED `er05c-00000155`
  - Risposta CANCEL_CONFIRMED `er05c-00000156`
  - Risposta CANCEL_REJECTED `er05c-00000157` (order_already_filled)
- Saldi: USDT 114.2457 · ETH 0.34629 · costo medio 2544.1743 · P&L realizzato -4.7322 · fee 5.4302 · equity@mid 994.1564; disponibile USDT 114.2457 / ETH 0.30694; ordini attivi 1

### t+00243.0s · ciclo 243 · decisione locale 18:10:49.859 UTC
- Frontiera Paper exchange 18:10:47.560 → 18:10:48.560; compensazione 2491 ms; ammessi 0 trade, 370 livelli, 10 top; differiti 441; non ancora disponibili 25239
- Mercato visto a D: bid 2541.14 (7.50556) / ask 2541.15 (0.36492), pubblicato 18:10:49.600, età 21 ms
- Quote Engine (quote_generated): BID 2541.13, 2541.12, 2541.11 | ASK 2541.16, 2541.17, 2541.18
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 5, REPLACE 1
  - CANCEL ASK 2541.0 × 0.03935 `er05c-00000153`
  - PLACE ASK 2541.17 × 0.03935 `er05c-00000158`
  - PLACE ASK 2541.18 × 0.03935 `er05c-00000159`
  - PLACE BID 2541.13 × 0.00582 `er05c-00000160`
- Saldi: USDT 114.2457 · ETH 0.34629 · costo medio 2544.1743 · P&L realizzato -4.7322 · fee 5.4302 · equity@mid 994.2188; disponibile USDT 99.4415 / ETH 0.22824; ordini attivi 4

### t+00245.0s · ciclo 245 · decisione locale 18:10:51.859 UTC
- Frontiera Paper exchange 18:10:49.560 → 18:10:50.560; compensazione 2492 ms; ammessi 1 trade, 289 livelli, 10 top; differiti 320; non ancora disponibili 24644
- Mercato visto a D: bid 2541.14 (5.25172) / ask 2541.15 (21.32936), pubblicato 18:10:51.600, età 23 ms
- Quote Engine (quote_generated): BID 2541.13, 2541.12, 2541.11 | ASK 2541.16, 2541.17, 2541.18
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 2, PLACE 2, REPLACE 2
  - Paper 18:10:50.061: PLACE_ARRIVAL `er05c-00000158` ASK 2541.17 (top Paper 2541.14/2541.15)
  - Paper 18:10:50.061: PLACE_ARRIVAL `er05c-00000159` ASK 2541.18 (top Paper 2541.14/2541.15)
  - Paper 18:10:50.061: PLACE_ARRIVAL `er05c-00000160` BID 2541.13 (top Paper 2541.14/2541.15)
  - Paper 18:10:50.071: ORDER_ACK `er05c-00000158`
  - Paper 18:10:50.071: ORDER_ACK `er05c-00000159`
  - Paper 18:10:50.071: ORDER_ACK `er05c-00000160`
  - Paper 18:10:50.081: CANCEL_ARRIVAL `er05c-00000153`
  - Paper 18:10:50.111: CANCEL_EFFECTIVE `er05c-00000153`
  - Risposta CANCEL_CONFIRMED `er05c-00000153`
- Saldi: USDT 114.2457 · ETH 0.34629 · costo medio 2544.1743 · P&L realizzato -4.7322 · fee 5.4302 · equity@mid 994.2188; disponibile USDT 99.4415 / ETH 0.26759; ordini attivi 3

### t+00246.0s · ciclo 246 · decisione locale 18:10:52.859 UTC
- Frontiera Paper exchange 18:10:50.560 → 18:10:51.560; compensazione 2492 ms; ammessi 0 trade, 291 livelli, 10 top; differiti 273; non ancora disponibili 24390
- Mercato visto a D: bid 2541.14 (5.25172) / ask 2541.15 (24.713), pubblicato 18:10:52.600, età 23 ms
- Quote Engine (quote_generated): BID 2541.13, 2541.12, 2541.11 | ASK 2541.16, 2541.17, 2541.18
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 2, PLACE 3, REPLACE 1
  - CANCEL BID 2541.13 × 0.00582 `er05c-00000160`
  - PLACE ASK 2541.16 × 0.03935 `er05c-00000161`
- Saldi: USDT 114.2457 · ETH 0.34629 · costo medio 2544.1743 · P&L realizzato -4.7322 · fee 5.4302 · equity@mid 994.2188; disponibile USDT 99.4415 / ETH 0.22824; ordini attivi 4

### t+00248.0s · ciclo 248 · decisione locale 18:10:54.859 UTC
- Frontiera Paper exchange 18:10:52.560 → 18:10:53.560; compensazione 2492 ms; ammessi 0 trade, 213 livelli, 9 top; differiti 329; non ancora disponibili 23866
- Mercato visto a D: bid 2541.14 (5.25172) / ask 2541.15 (32.7067), pubblicato 18:10:54.600, età 22 ms
- Quote Engine (quote_generated): BID 2541.13, 2541.12, 2541.11 | ASK 2541.16, 2541.17, 2541.18
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 3, PLACE 2, REPLACE 1
  - Paper 18:10:53.062: PLACE_ARRIVAL `er05c-00000161` ASK 2541.16 (top Paper 2541.14/2541.15)
  - Paper 18:10:53.072: ORDER_ACK `er05c-00000161`
  - Paper 18:10:53.082: CANCEL_ARRIVAL `er05c-00000160`
  - Paper 18:10:53.112: CANCEL_EFFECTIVE `er05c-00000160`
  - Risposta CANCEL_CONFIRMED `er05c-00000160`
- Saldi: USDT 114.2457 · ETH 0.34629 · costo medio 2544.1743 · P&L realizzato -4.7322 · fee 5.4302 · equity@mid 994.2188; disponibile USDT 114.2457 / ETH 0.22824; ordini attivi 3

### t+00249.0s · ciclo 249 · decisione locale 18:10:55.859 UTC
- Frontiera Paper exchange 18:10:53.560 → 18:10:54.560; compensazione 2492 ms; ammessi 0 trade, 271 livelli, 10 top; differiti 472; non ancora disponibili 23442
- Mercato visto a D: bid 2541.14 (5.25172) / ask 2541.15 (0.03884), pubblicato 18:10:55.600, età 22 ms
- Quote Engine (quote_generated): BID 2541.13, 2541.12, 2541.11 | ASK 2541.16, 2541.17, 2541.18
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 3, PLACE 3
  - PLACE BID 2541.13 × 0.00582 `er05c-00000162`
- Saldi: USDT 114.2457 · ETH 0.34629 · costo medio 2544.1743 · P&L realizzato -4.7322 · fee 5.4302 · equity@mid 994.2188; disponibile USDT 99.4415 / ETH 0.22824; ordini attivi 4

### t+00251.0s · ciclo 251 · decisione locale 18:10:57.859 UTC
- Frontiera Paper exchange 18:10:55.560 → 18:10:56.559; compensazione 2492 ms; ammessi 3 trade, 277 livelli, 9 top; differiti 216; non ancora disponibili 22969
- Mercato visto a D: bid 2541.14 (8.65172) / ask 2541.15 (35.46192), pubblicato 18:10:57.599, età 22 ms
- Quote Engine (quote_generated): BID 2541.13, 2541.12, 2541.11 | ASK 2541.16, 2541.17, 2541.18
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 3, PLACE 2, REPLACE 1
  - Paper 18:10:56.062: PLACE_ARRIVAL `er05c-00000162` BID 2541.13 (top Paper 2541.14/2541.15)
  - Paper 18:10:56.072: ORDER_ACK `er05c-00000162`
- Saldi: USDT 114.2457 · ETH 0.34629 · costo medio 2544.1743 · P&L realizzato -4.7322 · fee 5.4302 · equity@mid 994.2188; disponibile USDT 99.4415 / ETH 0.22824; ordini attivi 4

### t+00252.0s · ciclo 252 · decisione locale 18:10:58.859 UTC
- Frontiera Paper exchange 18:10:56.559 → 18:10:57.559; compensazione 2493 ms; ammessi 3 trade, 183 livelli, 10 top; differiti 235; non ancora disponibili 22754
- Mercato visto a D: bid 2541.14 (5.25172) / ask 2541.15 (35.73011), pubblicato 18:10:58.600, età 22 ms
- Quote Engine (quote_generated): BID 2541.13, 2541.12, 2541.11 | ASK 2541.16, 2541.17, 2541.18
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 3, PLACE 2, REPLACE 1
  - CANCEL BID 2541.13 × 0.00582 `er05c-00000162`
- Saldi: USDT 114.2457 · ETH 0.34629 · costo medio 2544.1743 · P&L realizzato -4.7322 · fee 5.4302 · equity@mid 994.2188; disponibile USDT 99.4415 / ETH 0.22824; ordini attivi 4

### t+00254.0s · ciclo 254 · decisione locale 18:11:00.859 UTC
- Frontiera Paper exchange 18:10:58.559 → 18:10:59.559; compensazione 2493 ms; ammessi 6 trade, 212 livelli, 10 top; differiti 233; non ancora disponibili 22319
- Mercato visto a D: bid 2541.14 (5.25172) / ask 2541.15 (43.12594), pubblicato 18:11:00.600, età 23 ms
- Quote Engine (quote_generated): BID 2541.13, 2541.12, 2541.11 | ASK 2541.16, 2541.17, 2541.18
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 3, PLACE 2, REPLACE 1
  - Paper 18:10:59.082: CANCEL_ARRIVAL `er05c-00000162`
  - Paper 18:10:59.112: CANCEL_EFFECTIVE `er05c-00000162`
  - Risposta CANCEL_CONFIRMED `er05c-00000162`
- Saldi: USDT 114.2457 · ETH 0.34629 · costo medio 2544.1743 · P&L realizzato -4.7322 · fee 5.4302 · equity@mid 994.2188; disponibile USDT 114.2457 / ETH 0.22824; ordini attivi 3

### t+00255.0s · ciclo 255 · decisione locale 18:11:01.859 UTC
- Frontiera Paper exchange 18:10:59.559 → 18:11:00.559; compensazione 2494 ms; ammessi 3 trade, 203 livelli, 10 top; differiti 318; non ancora disponibili 22018
- Mercato visto a D: bid 2541.14 (5.25172) / ask 2541.15 (43.21083), pubblicato 18:11:01.600, età 22 ms
- Quote Engine (quote_generated): BID 2541.13, 2541.12, 2541.11 | ASK 2541.16, 2541.17, 2541.18
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 3, PLACE 3
  - PLACE BID 2541.13 × 0.00582 `er05c-00000163`
- Saldi: USDT 114.2457 · ETH 0.34629 · costo medio 2544.1743 · P&L realizzato -4.7322 · fee 5.4302 · equity@mid 994.2188; disponibile USDT 99.4415 / ETH 0.22824; ordini attivi 4

### t+00257.0s · ciclo 257 · decisione locale 18:11:03.859 UTC
- Frontiera Paper exchange 18:11:01.559 → 18:11:02.559; compensazione 2494 ms; ammessi 6 trade, 234 livelli, 10 top; differiti 296; non ancora disponibili 21490
- Mercato visto a D: bid 2541.14 (5.21255) / ask 2541.15 (25.3149), pubblicato 18:11:03.600, età 21 ms
- Quote Engine (quote_generated): BID 2541.13, 2541.12, 2541.11 | ASK 2541.16, 2541.17, 2541.18
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 3, PLACE 2, REPLACE 1
  - Paper 18:11:02.063: PLACE_ARRIVAL `er05c-00000163` BID 2541.13 (top Paper 2541.14/2541.15)
  - Paper 18:11:02.073: ORDER_ACK `er05c-00000163`
- Saldi: USDT 114.2457 · ETH 0.34629 · costo medio 2544.1743 · P&L realizzato -4.7322 · fee 5.4302 · equity@mid 994.2188; disponibile USDT 99.4415 / ETH 0.22824; ordini attivi 4

### t+00258.0s · ciclo 258 · decisione locale 18:11:04.859 UTC
- Frontiera Paper exchange 18:11:02.559 → 18:11:03.559; compensazione 2494 ms; ammessi 3 trade, 264 livelli, 10 top; differiti 259; non ancora disponibili 21250
- Mercato visto a D: bid 2541.14 (5.21255) / ask 2541.15 (33.3086), pubblicato 18:11:04.600, età 21 ms
- Quote Engine (quote_generated): BID 2541.13, 2541.12, 2541.11 | ASK 2541.16, 2541.17, 2541.18
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 3, PLACE 2, REPLACE 1
  - CANCEL BID 2541.13 × 0.00582 `er05c-00000163`
- Saldi: USDT 114.2457 · ETH 0.34629 · costo medio 2544.1743 · P&L realizzato -4.7322 · fee 5.4302 · equity@mid 994.2188; disponibile USDT 99.4415 / ETH 0.22824; ordini attivi 4

### t+00260.0s · ciclo 260 · decisione locale 18:11:06.859 UTC
- Frontiera Paper exchange 18:11:04.559 → 18:11:05.559; compensazione 2494 ms; ammessi 3 trade, 214 livelli, 9 top; differiti 260; non ancora disponibili 20789
- Mercato visto a D: bid 2541.14 (5.21255) / ask 2541.15 (33.3086), pubblicato 18:11:06.600, età 21 ms
- Quote Engine (quote_generated): BID 2541.13, 2541.12, 2541.11 | ASK 2541.16, 2541.17, 2541.18
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 3, PLACE 2, REPLACE 1
  - Paper 18:11:05.083: CANCEL_ARRIVAL `er05c-00000163`
  - Paper 18:11:05.113: CANCEL_EFFECTIVE `er05c-00000163`
  - Risposta CANCEL_CONFIRMED `er05c-00000163`
- Saldi: USDT 114.2457 · ETH 0.34629 · costo medio 2544.1743 · P&L realizzato -4.7322 · fee 5.4302 · equity@mid 994.2188; disponibile USDT 114.2457 / ETH 0.22824; ordini attivi 3

### t+00261.0s · ciclo 261 · decisione locale 18:11:07.859 UTC
- Frontiera Paper exchange 18:11:05.559 → 18:11:06.558; compensazione 2494 ms; ammessi 3 trade, 230 livelli, 10 top; differiti 298; non ancora disponibili 20508
- Mercato visto a D: bid 2541.14 (5.21255) / ask 2541.15 (33.32108), pubblicato 18:11:07.600, età 21 ms
- Quote Engine (quote_generated): BID 2541.13, 2541.12, 2541.11 | ASK 2541.16, 2541.17, 2541.18
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 3, PLACE 3
  - PLACE BID 2541.13 × 0.00582 `er05c-00000164`
- Saldi: USDT 114.2457 · ETH 0.34629 · costo medio 2544.1743 · P&L realizzato -4.7322 · fee 5.4302 · equity@mid 994.2188; disponibile USDT 99.4415 / ETH 0.22824; ordini attivi 4

### t+00263.0s · ciclo 263 · decisione locale 18:11:09.859 UTC
- Frontiera Paper exchange 18:11:07.558 → 18:11:08.558; compensazione 2495 ms; ammessi 3 trade, 207 livelli, 10 top; differiti 203; non ancora disponibili 20110
- Mercato visto a D: bid 2541.14 (5.21255) / ask 2541.15 (33.05276), pubblicato 18:11:09.600, età 22 ms
- Quote Engine (quote_generated): BID 2541.13, 2541.12, 2541.11 | ASK 2541.16, 2541.17, 2541.18
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 3, PLACE 2, REPLACE 1
  - Paper 18:11:08.063: PLACE_ARRIVAL `er05c-00000164` BID 2541.13 (top Paper 2541.14/2541.15)
  - Paper 18:11:08.073: ORDER_ACK `er05c-00000164`
- Saldi: USDT 114.2457 · ETH 0.34629 · costo medio 2544.1743 · P&L realizzato -4.7322 · fee 5.4302 · equity@mid 994.2188; disponibile USDT 99.4415 / ETH 0.22824; ordini attivi 4

### t+00264.0s · ciclo 264 · decisione locale 18:11:10.859 UTC
- Frontiera Paper exchange 18:11:08.558 → 18:11:09.558; compensazione 2495 ms; ammessi 2 trade, 174 livelli, 10 top; differiti 301; non ancora disponibili 19826
- Mercato visto a D: bid 2541.01 (1.14616) / ask 2541.02 (0.03687), pubblicato 18:11:10.601, età 22 ms
- Quote Engine (quote_generated): BID 2541.0, 2540.99, 2540.98 | ASK 2541.03, 2541.04, 2541.05
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 2, REPLACE 4
  - CANCEL ASK 2541.16 × 0.03935 `er05c-00000161`
  - CANCEL ASK 2541.17 × 0.03935 `er05c-00000158`
  - CANCEL ASK 2541.18 × 0.03935 `er05c-00000159`
  - CANCEL BID 2541.13 × 0.00582 `er05c-00000164`
- Saldi: USDT 114.2457 · ETH 0.34629 · costo medio 2544.1743 · P&L realizzato -4.7322 · fee 5.4302 · equity@mid 994.1737; disponibile USDT 99.4415 / ETH 0.22824; ordini attivi 4

### t+00266.0s · ciclo 266 · decisione locale 18:11:12.859 UTC
- Frontiera Paper exchange 18:11:10.558 → 18:11:11.558; compensazione 2496 ms; ammessi 3 trade, 209 livelli, 10 top; differiti 192; non ancora disponibili 19433
- Mercato visto a D: bid 2541.01 (5.25172) / ask 2541.02 (0.03687), pubblicato 18:11:12.600, età 22 ms
- Quote Engine (quote_generated): BID 2541.0, 2540.99, 2540.98 | ASK 2541.03, 2541.04, 2541.05
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 2, REPLACE 4
  - Paper 18:11:11.083: CANCEL_ARRIVAL `er05c-00000161`
  - Paper 18:11:11.083: CANCEL_ARRIVAL `er05c-00000158`
  - Paper 18:11:11.083: CANCEL_ARRIVAL `er05c-00000159`
  - Paper 18:11:11.083: CANCEL_ARRIVAL `er05c-00000164`
  - Paper 18:11:11.113: CANCEL_EFFECTIVE `er05c-00000161`
  - Paper 18:11:11.113: CANCEL_EFFECTIVE `er05c-00000158`
  - Paper 18:11:11.113: CANCEL_EFFECTIVE `er05c-00000159`
  - Paper 18:11:11.113: CANCEL_EFFECTIVE `er05c-00000164`
  - Risposta CANCEL_CONFIRMED `er05c-00000161`
  - Risposta CANCEL_CONFIRMED `er05c-00000158`
  - Risposta CANCEL_CONFIRMED `er05c-00000159`
  - Risposta CANCEL_CONFIRMED `er05c-00000164`
- Saldi: USDT 114.2457 · ETH 0.34629 · costo medio 2544.1743 · P&L realizzato -4.7322 · fee 5.4302 · equity@mid 994.1737; disponibile USDT 114.2457 / ETH 0.34629; ordini attivi 0

### t+00267.0s · ciclo 267 · decisione locale 18:11:13.859 UTC
- Frontiera Paper exchange 18:11:11.558 → 18:11:12.558; compensazione 2496 ms; ammessi 3 trade, 168 livelli, 10 top; differiti 197; non ancora disponibili 19247
- Mercato visto a D: bid 2541.01 (5.25172) / ask 2541.02 (0.03687), pubblicato 18:11:13.600, età 22 ms
- Quote Engine (quote_generated): BID 2541.0, 2540.99, 2540.98 | ASK 2541.03, 2541.04, 2541.05
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 6
  - PLACE ASK 2541.03 × 0.03935 `er05c-00000165`
  - PLACE ASK 2541.04 × 0.03935 `er05c-00000166`
  - PLACE ASK 2541.05 × 0.03935 `er05c-00000167`
  - PLACE BID 2541.0 × 0.00583 `er05c-00000168`
- Saldi: USDT 114.2457 · ETH 0.34629 · costo medio 2544.1743 · P&L realizzato -4.7322 · fee 5.4302 · equity@mid 994.1737; disponibile USDT 99.4168 / ETH 0.22824; ordini attivi 4

### t+00269.0s · ciclo 269 · decisione locale 18:11:15.859 UTC
- Frontiera Paper exchange 18:11:13.558 → 18:11:14.558; compensazione 2496 ms; ammessi 3 trade, 123 livelli, 10 top; differiti 159; non ancora disponibili 18972
- Mercato visto a D: bid 2541.01 (5.25172) / ask 2541.02 (0.03687), pubblicato 18:11:15.600, età 21 ms
- Quote Engine (quote_generated): BID 2541.0, 2540.99, 2540.98 | ASK 2541.03, 2541.04, 2541.05
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 3, PLACE 2, REPLACE 1
  - Paper 18:11:14.064: PLACE_ARRIVAL `er05c-00000165` ASK 2541.03 (top Paper 2541.01/2541.02)
  - Paper 18:11:14.064: PLACE_ARRIVAL `er05c-00000166` ASK 2541.04 (top Paper 2541.01/2541.02)
  - Paper 18:11:14.064: PLACE_ARRIVAL `er05c-00000167` ASK 2541.05 (top Paper 2541.01/2541.02)
  - Paper 18:11:14.064: PLACE_ARRIVAL `er05c-00000168` BID 2541.0 (top Paper 2541.01/2541.02)
  - Paper 18:11:14.074: ORDER_ACK `er05c-00000165`
  - Paper 18:11:14.074: ORDER_ACK `er05c-00000166`
  - Paper 18:11:14.074: ORDER_ACK `er05c-00000167`
  - Paper 18:11:14.074: ORDER_ACK `er05c-00000168`
- Saldi: USDT 114.2457 · ETH 0.34629 · costo medio 2544.1743 · P&L realizzato -4.7322 · fee 5.4302 · equity@mid 994.1737; disponibile USDT 99.4168 / ETH 0.22824; ordini attivi 4

### t+00270.0s · ciclo 270 · decisione locale 18:11:16.859 UTC
- Frontiera Paper exchange 18:11:14.558 → 18:11:15.558; compensazione 2496 ms; ammessi 3 trade, 132 livelli, 10 top; differiti 544; non ancora disponibili 18442
- Mercato visto a D: bid 2540.88 (0.00118) / ask 2540.89 (92.26982), pubblicato 18:11:16.600, età 21 ms
- Quote Engine (quote_generated): BID 2540.87, 2540.86, 2540.85 | ASK 2540.9, 2540.91, 2540.92
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 2, REPLACE 4
  - CANCEL ASK 2541.03 × 0.03935 `er05c-00000165`
  - CANCEL ASK 2541.04 × 0.03935 `er05c-00000166`
  - CANCEL ASK 2541.05 × 0.03935 `er05c-00000167`
  - CANCEL BID 2541.0 × 0.00583 `er05c-00000168`
- Saldi: USDT 114.2457 · ETH 0.34629 · costo medio 2544.1743 · P&L realizzato -4.7322 · fee 5.4302 · equity@mid 994.1287; disponibile USDT 99.4168 / ETH 0.22824; ordini attivi 4

### t+00272.0s · ciclo 272 · decisione locale 18:11:18.859 UTC
- Frontiera Paper exchange 18:11:16.557 → 18:11:17.557; compensazione 2497 ms; ammessi 6 trade, 273 livelli, 10 top; differiti 252; non ancora disponibili 17975
- Mercato visto a D: bid 2540.8 (1.14734) / ask 2540.81 (5.85064), pubblicato 18:11:18.600, età 22 ms
- Quote Engine (quote_generated): BID 2540.79, 2540.78, 2540.77 | ASK 2540.82, 2540.83, 2540.84
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 2, REPLACE 4
  - Paper 18:11:17.084: CANCEL_ARRIVAL `er05c-00000165`
  - Paper 18:11:17.084: CANCEL_ARRIVAL `er05c-00000166`
  - Paper 18:11:17.084: CANCEL_ARRIVAL `er05c-00000167`
  - Paper 18:11:17.084: CANCEL_ARRIVAL `er05c-00000168`
  - Paper 18:11:17.114: CANCEL_EFFECTIVE `er05c-00000165`
  - Paper 18:11:17.114: CANCEL_EFFECTIVE `er05c-00000166`
  - Paper 18:11:17.114: CANCEL_EFFECTIVE `er05c-00000167`
  - Paper 18:11:17.114: CANCEL_EFFECTIVE `er05c-00000168`
  - Risposta CANCEL_CONFIRMED `er05c-00000165`
  - Risposta CANCEL_CONFIRMED `er05c-00000166`
  - Risposta CANCEL_CONFIRMED `er05c-00000167`
  - Risposta CANCEL_CONFIRMED `er05c-00000168`
- Saldi: USDT 114.2457 · ETH 0.34629 · costo medio 2544.1743 · P&L realizzato -4.7322 · fee 5.4302 · equity@mid 994.101; disponibile USDT 114.2457 / ETH 0.34629; ordini attivi 0

### t+00273.0s · ciclo 273 · decisione locale 18:11:19.859 UTC
- Frontiera Paper exchange 18:11:17.557 → 18:11:18.557; compensazione 2497 ms; ammessi 6 trade, 218 livelli, 10 top; differiti 219; non ancora disponibili 17774
- Mercato visto a D: bid 2540.8 (10.5622) / ask 2540.81 (5.85064), pubblicato 18:11:19.600, età 22 ms
- Quote Engine (quote_generated): BID 2540.79, 2540.78, 2540.77 | ASK 2540.82, 2540.83, 2540.84
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 6
  - PLACE ASK 2540.82 × 0.03935 `er05c-00000169`
  - PLACE ASK 2540.83 × 0.03935 `er05c-00000170`
  - PLACE ASK 2540.84 × 0.03935 `er05c-00000171`
  - PLACE BID 2540.79 × 0.00583 `er05c-00000172`
- Saldi: USDT 114.2457 · ETH 0.34629 · costo medio 2544.1743 · P&L realizzato -4.7322 · fee 5.4302 · equity@mid 994.101; disponibile USDT 99.418 / ETH 0.22824; ordini attivi 4

### t+00275.0s · ciclo 275 · decisione locale 18:11:21.859 UTC
- Frontiera Paper exchange 18:11:19.557 → 18:11:20.557; compensazione 2498 ms; ammessi 3 trade, 279 livelli, 10 top; differiti 276; non ancora disponibili 17209
- Mercato visto a D: bid 2540.84 (1.14734) / ask 2540.85 (119.07272), pubblicato 18:11:21.599, età 21 ms
- Quote Engine (quote_generated): BID 2540.83, 2540.82, 2540.81 | ASK 2540.86, 2540.87, 2540.88
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 2, REPLACE 4
  - Paper 18:11:20.064: PLACE_ARRIVAL `er05c-00000169` ASK 2540.82 (top Paper 2540.8/2540.81)
  - Paper 18:11:20.064: PLACE_ARRIVAL `er05c-00000170` ASK 2540.83 (top Paper 2540.8/2540.81)
  - Paper 18:11:20.064: PLACE_ARRIVAL `er05c-00000171` ASK 2540.84 (top Paper 2540.8/2540.81)
  - Paper 18:11:20.064: PLACE_ARRIVAL `er05c-00000172` BID 2540.79 (top Paper 2540.8/2540.81)
  - Paper 18:11:20.074: ORDER_ACK `er05c-00000169`
  - Paper 18:11:20.074: ORDER_ACK `er05c-00000170`
  - Paper 18:11:20.074: ORDER_ACK `er05c-00000171`
  - Paper 18:11:20.074: ORDER_ACK `er05c-00000172`
- Saldi: USDT 114.2457 · ETH 0.34629 · costo medio 2544.1743 · P&L realizzato -4.7322 · fee 5.4302 · equity@mid 994.1149; disponibile USDT 99.418 / ETH 0.22824; ordini attivi 4

### t+00276.0s · ciclo 276 · decisione locale 18:11:22.859 UTC
- Frontiera Paper exchange 18:11:20.557 → 18:11:21.557; compensazione 2498 ms; ammessi 6 trade, 235 livelli, 10 top; differiti 228; non ancora disponibili 17006
- Mercato visto a D: bid 2540.84 (4.10674) / ask 2540.85 (119.07272), pubblicato 18:11:22.600, età 21 ms
- Quote Engine (quote_generated): BID 2540.83, 2540.82, 2540.81 | ASK 2540.86, 2540.87, 2540.88
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 2, REPLACE 4
  - CANCEL ASK 2540.82 × 0.03935 `er05c-00000169`
  - CANCEL ASK 2540.83 × 0.03935 `er05c-00000170`
  - CANCEL ASK 2540.84 × 0.03935 `er05c-00000171`
  - CANCEL BID 2540.79 × 0.00583 `er05c-00000172`
  - **FILL** ASK 0.03935 @ 2540.82 `er05c-00000169` fill `paper:er05c:fill-00000078` causa THROUGH
  - **FILL** ASK 0.02783 @ 2540.83 `er05c-00000170` fill `paper:er05c:fill-00000079` causa THROUGH
  - **FILL** ASK 0.01152 @ 2540.83 `er05c-00000170` fill `paper:er05c:fill-00000080` causa THROUGH
  - Opportunità non modellata `er05c-00000171`: trade BUY 0.07994 @ 2540.84 (unknown_queue), nessun fill creato
- Saldi: USDT 314.0086 · ETH 0.26759 · costo medio 2544.1743 · P&L realizzato -5.1958 · fee 5.6302 · equity@mid 993.9133; disponibile USDT 299.181 / ETH 0.22824; ordini attivi 2

### t+00277.0s · ciclo 277 · decisione locale 18:11:23.859 UTC
- Frontiera Paper exchange 18:11:21.557 → 18:11:22.557; compensazione 2498 ms; ammessi 3 trade, 196 livelli, 10 top; differiti 281; non ancora disponibili 16744
- Mercato visto a D: bid 2540.84 (4.10674) / ask 2540.85 (119.07272), pubblicato 18:11:23.600, età 21 ms
- Quote Engine (quote_generated): BID 2540.83, 2540.82, 2540.81 | ASK 2540.86, 2540.87, 2540.88
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 4, REPLACE 2
  - PLACE ASK 2540.87 × 0.03935 `er05c-00000173`
  - PLACE ASK 2540.88 × 0.03935 `er05c-00000174`
  - PLACE BID 2540.82 × 0.03921 `er05c-00000175`
  - PLACE BID 2540.83 × 0.03935 `er05c-00000176`
  - **FILL** ASK 0.00923 @ 2540.84 `er05c-00000171` fill `paper:er05c:fill-00000081` causa THROUGH
  - **FILL** ASK 0.03012 @ 2540.84 `er05c-00000171` fill `paper:er05c:fill-00000082` causa THROUGH
- Saldi: USDT 413.8907 · ETH 0.22824 · costo medio 2544.1743 · P&L realizzato -5.427 · fee 5.7301 · equity@mid 993.8132; disponibile USDT 199.2563 / ETH 0.14954; ordini attivi 5

### t+00278.0s · ciclo 278 · decisione locale 18:11:24.859 UTC
- Frontiera Paper exchange 18:11:22.557 → 18:11:23.557; compensazione 2498 ms; ammessi 2 trade, 252 livelli, 10 top; differiti 258; non ancora disponibili 16503
- Mercato visto a D: bid 2540.84 (4.10674) / ask 2540.85 (119.07272), pubblicato 18:11:24.600, età 21 ms
- Quote Engine (quote_generated): BID 2540.83, 2540.82, 2540.81 | ASK 2540.86, 2540.87, 2540.88
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 3, PLACE 1, REPLACE 2
  - PLACE ASK 2540.86 × 0.03935 `er05c-00000177`
  - Paper 18:11:23.085: CANCEL_ARRIVAL `er05c-00000169`
  - Paper 18:11:23.085: CANCEL_ARRIVAL `er05c-00000170`
  - Paper 18:11:23.085: CANCEL_ARRIVAL `er05c-00000171`
  - Paper 18:11:23.085: CANCEL_ARRIVAL `er05c-00000172`
  - Paper 18:11:23.115: CANCEL_EFFECTIVE `er05c-00000169`
  - Paper 18:11:23.115: CANCEL_EFFECTIVE `er05c-00000170`
  - Paper 18:11:23.115: CANCEL_EFFECTIVE `er05c-00000171`
  - Paper 18:11:23.115: CANCEL_EFFECTIVE `er05c-00000172`
  - Risposta CANCEL_REJECTED `er05c-00000169` (order_already_filled)
  - Risposta CANCEL_REJECTED `er05c-00000170` (order_already_filled)
  - Risposta CANCEL_REJECTED `er05c-00000171` (order_already_filled)
  - Risposta CANCEL_CONFIRMED `er05c-00000172`
- Saldi: USDT 413.8907 · ETH 0.22824 · costo medio 2544.1743 · P&L realizzato -5.427 · fee 5.7301 · equity@mid 993.8132; disponibile USDT 214.0839 / ETH 0.11019; ordini attivi 5

### t+00279.0s · ciclo 279 · decisione locale 18:11:25.859 UTC
- Frontiera Paper exchange 18:11:23.557 → 18:11:24.557; compensazione 2498 ms; ammessi 3 trade, 229 livelli, 10 top; differiti 343; non ancora disponibili 16176
- Mercato visto a D: bid 2540.84 (0.00118) / ask 2540.85 (108.74266), pubblicato 18:11:25.600, età 22 ms
- Quote Engine (quote_generated): BID 2540.83, 2540.82, 2540.81 | ASK 2540.86, 2540.87, 2540.88
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, PLACE 1, REPLACE 1
  - PLACE BID 2540.82 × 0.03935 `er05c-00000178`
  - Paper 18:11:24.065: PLACE_ARRIVAL `er05c-00000173` ASK 2540.87 (top Paper 2540.84/2540.85)
  - Paper 18:11:24.065: PLACE_ARRIVAL `er05c-00000174` ASK 2540.88 (top Paper 2540.84/2540.85)
  - Paper 18:11:24.065: PLACE_ARRIVAL `er05c-00000175` BID 2540.82 (top Paper 2540.84/2540.85)
  - Paper 18:11:24.065: PLACE_ARRIVAL `er05c-00000176` BID 2540.83 (top Paper 2540.84/2540.85)
  - Paper 18:11:24.075: ORDER_ACK `er05c-00000173`
  - Paper 18:11:24.075: ORDER_ACK `er05c-00000174`
  - Paper 18:11:24.075: ORDER_ACK `er05c-00000175`
  - Paper 18:11:24.075: ORDER_ACK `er05c-00000176`
- Saldi: USDT 413.8907 · ETH 0.22824 · costo medio 2544.1743 · P&L realizzato -5.427 · fee 5.7301 · equity@mid 993.8132; disponibile USDT 114.0026 / ETH 0.11019; ordini attivi 6

### t+00280.0s · ciclo 280 · decisione locale 18:11:26.859 UTC
- Frontiera Paper exchange 18:11:24.557 → 18:11:25.557; compensazione 2498 ms; ammessi 3 trade, 284 livelli, 10 top; differiti 250; non ancora disponibili 15972
- Mercato visto a D: bid 2540.84 (0.00118) / ask 2540.85 (116.24822), pubblicato 18:11:26.600, età 21 ms
- Quote Engine (quote_generated): BID 2540.83, 2540.82, 2540.81 | ASK 2540.86, 2540.87, 2540.88
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 5, REPLACE 1
  - CANCEL BID 2540.82 × 0.03921 `er05c-00000175`
  - Paper 18:11:25.065: PLACE_ARRIVAL `er05c-00000177` ASK 2540.86 (top Paper 2540.84/2540.85)
  - Paper 18:11:25.075: ORDER_ACK `er05c-00000177`
- Saldi: USDT 413.8907 · ETH 0.22824 · costo medio 2544.1743 · P&L realizzato -5.427 · fee 5.7301 · equity@mid 993.8132; disponibile USDT 114.0026 / ETH 0.11019; ordini attivi 6

### t+00281.0s · ciclo 281 · decisione locale 18:11:27.859 UTC
- Frontiera Paper exchange 18:11:25.557 → 18:11:26.556; compensazione 2498 ms; ammessi 3 trade, 221 livelli, 10 top; differiti 213; non ancora disponibili 15775
- Mercato visto a D: bid 2540.84 (0.00118) / ask 2540.85 (108.74266), pubblicato 18:11:27.599, età 22 ms
- Quote Engine (quote_generated): BID 2540.83, 2540.82, 2540.81 | ASK 2540.86, 2540.87, 2540.88
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 5, REPLACE 1
  - Paper 18:11:26.065: PLACE_ARRIVAL `er05c-00000178` BID 2540.82 (top Paper 2540.84/2540.85)
  - Paper 18:11:26.075: ORDER_ACK `er05c-00000178`
- Saldi: USDT 413.8907 · ETH 0.22824 · costo medio 2544.1743 · P&L realizzato -5.427 · fee 5.7301 · equity@mid 993.8132; disponibile USDT 114.0026 / ETH 0.11019; ordini attivi 6

### t+00282.0s · ciclo 282 · decisione locale 18:11:28.859 UTC
- Frontiera Paper exchange 18:11:26.556 → 18:11:27.556; compensazione 2499 ms; ammessi 4 trade, 177 livelli, 10 top; differiti 196; non ancora disponibili 15601
- Mercato visto a D: bid 2540.84 (0.00118) / ask 2540.85 (112.84822), pubblicato 18:11:28.600, età 21 ms
- Quote Engine (quote_generated): BID 2540.83, 2540.82, 2540.81 | ASK 2540.86, 2540.87, 2540.88
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 5, REPLACE 1
  - Paper 18:11:27.085: CANCEL_ARRIVAL `er05c-00000175`
  - Paper 18:11:27.115: CANCEL_EFFECTIVE `er05c-00000175`
  - Risposta CANCEL_CONFIRMED `er05c-00000175`
- Saldi: USDT 413.8907 · ETH 0.22824 · costo medio 2544.1743 · P&L realizzato -5.427 · fee 5.7301 · equity@mid 993.8132; disponibile USDT 213.7278 / ETH 0.11019; ordini attivi 5

### t+00283.0s · ciclo 283 · decisione locale 18:11:29.859 UTC
- Frontiera Paper exchange 18:11:27.556 → 18:11:28.556; compensazione 2499 ms; ammessi 6 trade, 169 livelli, 10 top; differiti 193; non ancora disponibili 15419
- Mercato visto a D: bid 2540.82 (0.00118) / ask 2540.83 (94.8238), pubblicato 18:11:29.600, età 21 ms
- Quote Engine (quote_generated): BID 2540.81, 2540.8, 2540.79 | ASK 2540.84, 2540.85, 2540.86
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 1, PLACE 1, REPLACE 4
  - CANCEL ASK 2540.87 × 0.03935 `er05c-00000173`
  - CANCEL ASK 2540.88 × 0.03935 `er05c-00000174`
  - CANCEL BID 2540.82 × 0.03935 `er05c-00000178`
  - CANCEL BID 2540.83 × 0.03935 `er05c-00000176`
  - PLACE BID 2540.81 × 0.03935 `er05c-00000179`
- Saldi: USDT 413.8907 · ETH 0.22824 · costo medio 2544.1743 · P&L realizzato -5.427 · fee 5.7301 · equity@mid 993.8086; disponibile USDT 113.647 / ETH 0.11019; ordini attivi 6

### t+00285.0s · ciclo 285 · decisione locale 18:11:31.859 UTC
- Frontiera Paper exchange 18:11:29.556 → 18:11:30.556; compensazione 2500 ms; ammessi 6 trade, 227 livelli, 9 top; differiti 216; non ancora disponibili 14979
- Mercato visto a D: bid 2540.82 (4.10674) / ask 2540.83 (91.4238), pubblicato 18:11:31.600, età 20 ms
- Quote Engine (quote_generated): BID 2540.81, 2540.8, 2540.79 | ASK 2540.84, 2540.85, 2540.86
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 2, REPLACE 4
  - Paper 18:11:30.065: PLACE_ARRIVAL `er05c-00000179` BID 2540.81 (top Paper 2540.82/2540.83)
  - Paper 18:11:30.075: ORDER_ACK `er05c-00000179`
  - Paper 18:11:30.085: CANCEL_ARRIVAL `er05c-00000173`
  - Paper 18:11:30.085: CANCEL_ARRIVAL `er05c-00000174`
  - Paper 18:11:30.085: CANCEL_ARRIVAL `er05c-00000178`
  - Paper 18:11:30.085: CANCEL_ARRIVAL `er05c-00000176`
  - Paper 18:11:30.115: CANCEL_EFFECTIVE `er05c-00000173`
  - Paper 18:11:30.115: CANCEL_EFFECTIVE `er05c-00000174`
  - Paper 18:11:30.115: CANCEL_EFFECTIVE `er05c-00000178`
  - Paper 18:11:30.115: CANCEL_EFFECTIVE `er05c-00000176`
  - Risposta CANCEL_CONFIRMED `er05c-00000173`
  - Risposta CANCEL_CONFIRMED `er05c-00000174`
  - Risposta CANCEL_CONFIRMED `er05c-00000178`
  - Risposta CANCEL_CONFIRMED `er05c-00000176`
  - Opportunità non modellata `er05c-00000176`: trade SELL 0.03761 @ 2540.83 (unknown_queue), nessun fill creato
- Saldi: USDT 413.8907 · ETH 0.22824 · costo medio 2544.1743 · P&L realizzato -5.427 · fee 5.7301 · equity@mid 993.8086; disponibile USDT 313.8098 / ETH 0.18889; ordini attivi 2

### t+00286.0s · ciclo 286 · decisione locale 18:11:32.859 UTC
- Frontiera Paper exchange 18:11:30.556 → 18:11:31.556; compensazione 2500 ms; ammessi 2 trade, 187 livelli, 10 top; differiti 203; non ancora disponibili 14793
- Mercato visto a D: bid 2540.82 (4.10674) / ask 2540.83 (91.4238), pubblicato 18:11:32.600, età 22 ms
- Quote Engine (quote_generated): BID 2540.81, 2540.8, 2540.79 | ASK 2540.84, 2540.85, 2540.86
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 2, PLACE 4
  - PLACE ASK 2540.84 × 0.03935 `er05c-00000180`
  - PLACE ASK 2540.85 × 0.03935 `er05c-00000181`
  - PLACE BID 2540.79 × 0.03935 `er05c-00000182`
  - PLACE BID 2540.8 × 0.03935 `er05c-00000183`
- Saldi: USDT 413.8907 · ETH 0.22824 · costo medio 2544.1743 · P&L realizzato -5.427 · fee 5.7301 · equity@mid 993.8086; disponibile USDT 113.6493 / ETH 0.11019; ordini attivi 6

### t+00288.0s · ciclo 288 · decisione locale 18:11:34.859 UTC
- Frontiera Paper exchange 18:11:32.556 → 18:11:33.556; compensazione 2500 ms; ammessi 3 trade, 257 livelli, 10 top; differiti 264; non ancora disponibili 14284
- Mercato visto a D: bid 2540.82 (4.10674) / ask 2540.83 (33.22488), pubblicato 18:11:34.600, età 22 ms
- Quote Engine (quote_generated): BID 2540.81, 2540.8, 2540.79 | ASK 2540.84, 2540.85, 2540.86
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 6
  - Paper 18:11:33.066: PLACE_ARRIVAL `er05c-00000180` ASK 2540.84 (top Paper 2540.82/2540.83)
  - Paper 18:11:33.066: PLACE_ARRIVAL `er05c-00000181` ASK 2540.85 (top Paper 2540.82/2540.83)
  - Paper 18:11:33.066: PLACE_ARRIVAL `er05c-00000182` BID 2540.79 (top Paper 2540.82/2540.83)
  - Paper 18:11:33.066: PLACE_ARRIVAL `er05c-00000183` BID 2540.8 (top Paper 2540.82/2540.83)
  - Paper 18:11:33.076: ORDER_ACK `er05c-00000180`
  - Paper 18:11:33.076: ORDER_ACK `er05c-00000181`
  - Paper 18:11:33.076: ORDER_ACK `er05c-00000182`
  - Paper 18:11:33.076: ORDER_ACK `er05c-00000183`
- Saldi: USDT 413.8907 · ETH 0.22824 · costo medio 2544.1743 · P&L realizzato -5.427 · fee 5.7301 · equity@mid 993.8086; disponibile USDT 113.6493 / ETH 0.11019; ordini attivi 6

### t+00296.0s · ciclo 296 · decisione locale 18:11:42.859 UTC
- Frontiera Paper exchange 18:11:40.555 → 18:11:41.555; compensazione 2502 ms; ammessi 3 trade, 149 livelli, 9 top; differiti 255; non ancora disponibili 12566
- Mercato visto a D: bid 2540.8 (0.00118) / ask 2540.81 (5.69205), pubblicato 18:11:42.600, età 21 ms
- Quote Engine (quote_generated): BID 2540.79, 2540.78, 2540.77 | ASK 2540.82, 2540.83, 2540.84
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 2, REPLACE 4
  - CANCEL ASK 2540.85 × 0.03935 `er05c-00000181`
  - CANCEL ASK 2540.86 × 0.03935 `er05c-00000177`
  - CANCEL BID 2540.8 × 0.03935 `er05c-00000183`
  - CANCEL BID 2540.81 × 0.03935 `er05c-00000179`
- Saldi: USDT 413.8907 · ETH 0.22824 · costo medio 2544.1743 · P&L realizzato -5.427 · fee 5.7301 · equity@mid 993.804; disponibile USDT 113.6493 / ETH 0.11019; ordini attivi 6

### t+00298.0s · ciclo 298 · decisione locale 18:11:44.859 UTC
- Frontiera Paper exchange 18:11:42.555 → 18:11:43.555; compensazione 2502 ms; ammessi 6 trade, 208 livelli, 10 top; differiti 190; non ancora disponibili 12176
- Mercato visto a D: bid 2540.79 (17.41402) / ask 2540.8 (49.79468), pubblicato 18:11:44.600, età 21 ms
- Quote Engine (quote_generated): BID 2540.78, 2540.77, 2540.76 | ASK 2540.81, 2540.82, 2540.83
- Risk: ALLOW, latch NORMAL
- OMS: REPLACE 6
  - CANCEL ASK 2540.84 × 0.03935 `er05c-00000180`
  - CANCEL BID 2540.79 × 0.03935 `er05c-00000182`
  - Paper 18:11:43.087: CANCEL_ARRIVAL `er05c-00000181`
  - Paper 18:11:43.087: CANCEL_ARRIVAL `er05c-00000177`
  - Paper 18:11:43.087: CANCEL_ARRIVAL `er05c-00000183`
  - Paper 18:11:43.087: CANCEL_ARRIVAL `er05c-00000179`
  - Paper 18:11:43.117: CANCEL_EFFECTIVE `er05c-00000181`
  - Paper 18:11:43.117: CANCEL_EFFECTIVE `er05c-00000177`
  - Paper 18:11:43.117: CANCEL_EFFECTIVE `er05c-00000183`
  - Paper 18:11:43.117: CANCEL_EFFECTIVE `er05c-00000179`
  - **FILL** BID 0.03935 @ 2540.81 `er05c-00000179` fill `paper:er05c:fill-00000083` causa AMBIGUOUS
  - Risposta CANCEL_CONFIRMED `er05c-00000181`
  - Risposta CANCEL_CONFIRMED `er05c-00000177`
  - Risposta CANCEL_CONFIRMED `er05c-00000183`
  - Risposta CANCEL_REJECTED `er05c-00000179` (order_already_filled)
  - Opportunità non modellata `er05c-00000179`: trade SELL 0.0025 @ 2540.81 (unknown_queue), nessun fill creato
  - Opportunità non modellata `er05c-00000183`: trade SELL 0.06849 @ 2540.8 (unknown_queue), nessun fill creato
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7012; disponibile USDT 213.7298 / ETH 0.22824; ordini attivi 2

### t+00299.0s · ciclo 299 · decisione locale 18:11:45.859 UTC
- Frontiera Paper exchange 18:11:43.555 → 18:11:44.555; compensazione 2502 ms; ammessi 3 trade, 166 livelli, 10 top; differiti 275; non ancora disponibili 11912
- Mercato visto a D: bid 2540.79 (7.92311) / ask 2540.8 (49.79468), pubblicato 18:11:45.600, età 21 ms
- Quote Engine (quote_generated): BID 2540.78, 2540.77, 2540.76 | ASK 2540.81, 2540.82, 2540.83
- Risk: ALLOW, latch NORMAL
- OMS: PLACE 4, REPLACE 2
  - PLACE ASK 2540.82 × 0.03935 `er05c-00000184`
  - PLACE ASK 2540.83 × 0.03935 `er05c-00000185`
  - PLACE BID 2540.77 × 0.00562 `er05c-00000186`
  - PLACE BID 2540.78 × 0.03935 `er05c-00000187`
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7012; disponibile USDT 99.3567 / ETH 0.14954; ordini attivi 6

### t+00300.0s · ciclo 300 · decisione locale 18:11:46.859 UTC
- Frontiera Paper exchange 18:11:44.555 → 18:11:45.555; compensazione 2502 ms; ammessi 3 trade, 245 livelli, 10 top; differiti 235; non ancora disponibili 11694
- Mercato visto a D: bid 2540.79 (7.92311) / ask 2540.8 (49.79468), pubblicato 18:11:46.600, età 19 ms
- Quote Engine (quote_generated): BID 2540.78, 2540.77, 2540.76 | ASK 2540.81, 2540.82, 2540.83
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 3, REPLACE 3
  - Paper 18:11:45.087: CANCEL_ARRIVAL `er05c-00000180`
  - Paper 18:11:45.087: CANCEL_ARRIVAL `er05c-00000182`
  - Paper 18:11:45.117: CANCEL_EFFECTIVE `er05c-00000180`
  - Paper 18:11:45.117: CANCEL_EFFECTIVE `er05c-00000182`
  - Risposta CANCEL_CONFIRMED `er05c-00000180`
  - Risposta CANCEL_CONFIRMED `er05c-00000182`
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7012; disponibile USDT 199.4368 / ETH 0.18889; ordini attivi 4

### t+00301.0s · ciclo 301 · decisione locale 18:11:47.859 UTC
- Frontiera Paper exchange 18:11:45.555 → 18:11:46.554; compensazione 2502 ms; ammessi 3 trade, 212 livelli, 10 top; differiti 214; non ancora disponibili 11490
- Mercato visto a D: bid 2540.79 (7.92311) / ask 2540.8 (49.79468), pubblicato 18:11:47.600, età 21 ms
- Quote Engine (quote_generated): BID 2540.78, 2540.77, 2540.76 | ASK 2540.81, 2540.82, 2540.83
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 3, PLACE 2, REPLACE 1
  - PLACE ASK 2540.81 × 0.03935 `er05c-00000188`
  - PLACE BID 2540.77 × 0.03935 `er05c-00000189`
  - Paper 18:11:46.067: PLACE_ARRIVAL `er05c-00000184` ASK 2540.82 (top Paper 2540.79/2540.8)
  - Paper 18:11:46.067: PLACE_ARRIVAL `er05c-00000185` ASK 2540.83 (top Paper 2540.79/2540.8)
  - Paper 18:11:46.067: PLACE_ARRIVAL `er05c-00000186` BID 2540.77 (top Paper 2540.79/2540.8)
  - Paper 18:11:46.067: PLACE_ARRIVAL `er05c-00000187` BID 2540.78 (top Paper 2540.79/2540.8)
  - Paper 18:11:46.077: ORDER_ACK `er05c-00000184`
  - Paper 18:11:46.077: ORDER_ACK `er05c-00000185`
  - Paper 18:11:46.077: ORDER_ACK `er05c-00000186`
  - Paper 18:11:46.077: ORDER_ACK `er05c-00000187`
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7012; disponibile USDT 99.3575 / ETH 0.14954; ordini attivi 6

### t+00302.0s · ciclo 302 · decisione locale 18:11:48.859 UTC
- Frontiera Paper exchange 18:11:46.554 → 18:11:47.554; compensazione 2503 ms; ammessi 3 trade, 174 livelli, 10 top; differiti 196; non ancora disponibili 11321
- Mercato visto a D: bid 2540.79 (21.50152) / ask 2540.8 (49.79468), pubblicato 18:11:48.600, età 22 ms
- Quote Engine (quote_generated): BID 2540.78, 2540.77, 2540.76 | ASK 2540.81, 2540.82, 2540.83
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 5, REPLACE 1
  - CANCEL BID 2540.77 × 0.00562 `er05c-00000186`
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7012; disponibile USDT 99.3575 / ETH 0.14954; ordini attivi 6

### t+00303.0s · ciclo 303 · decisione locale 18:11:49.859 UTC
- Frontiera Paper exchange 18:11:47.554 → 18:11:48.554; compensazione 2503 ms; ammessi 3 trade, 172 livelli, 9 top; differiti 223; non ancora disponibili 11110
- Mercato visto a D: bid 2540.79 (21.50152) / ask 2540.8 (49.79468), pubblicato 18:11:49.600, età 21 ms
- Quote Engine (quote_generated): BID 2540.78, 2540.77, 2540.76 | ASK 2540.81, 2540.82, 2540.83
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 5, REPLACE 1
  - Paper 18:11:48.067: PLACE_ARRIVAL `er05c-00000188` ASK 2540.81 (top Paper 2540.79/2540.8)
  - Paper 18:11:48.067: PLACE_ARRIVAL `er05c-00000189` BID 2540.77 (top Paper 2540.79/2540.8)
  - Paper 18:11:48.077: ORDER_ACK `er05c-00000188`
  - Paper 18:11:48.077: ORDER_ACK `er05c-00000189`
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7012; disponibile USDT 99.3575 / ETH 0.14954; ordini attivi 6

### t+00304.0s · ciclo 304 · decisione locale 18:11:50.859 UTC
- Frontiera Paper exchange 18:11:48.554 → 18:11:49.554; compensazione 2503 ms; ammessi 4 trade, 183 livelli, 10 top; differiti 270; non ancora disponibili 10866
- Mercato visto a D: bid 2540.79 (37.33785) / ask 2540.8 (49.77772), pubblicato 18:11:50.600, età 21 ms
- Quote Engine (quote_generated): BID 2540.78, 2540.77, 2540.76 | ASK 2540.81, 2540.82, 2540.83
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 5, REPLACE 1
  - Paper 18:11:49.087: CANCEL_ARRIVAL `er05c-00000186`
  - Paper 18:11:49.117: CANCEL_EFFECTIVE `er05c-00000186`
  - Risposta CANCEL_CONFIRMED `er05c-00000186`
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7012; disponibile USDT 113.6509 / ETH 0.14954; ordini attivi 5

### t+00305.0s · ciclo 305 · decisione locale 18:11:51.859 UTC
- Frontiera Paper exchange 18:11:49.554 → 18:11:50.554; compensazione 2504 ms; ammessi 4 trade, 239 livelli, 10 top; differiti 218; non ancora disponibili 10665
- Mercato visto a D: bid 2540.79 (7.14405) / ask 2540.8 (49.77772), pubblicato 18:11:51.600, età 22 ms
- Quote Engine (quote_generated): BID 2540.78, 2540.77, 2540.76 | ASK 2540.81, 2540.82, 2540.83
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 5, PLACE 1
  - PLACE BID 2540.76 × 0.00562 `er05c-00000190`
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7012; disponibile USDT 99.3575 / ETH 0.14954; ordini attivi 6

### t+00306.0s · ciclo 306 · decisione locale 18:11:52.859 UTC
- Frontiera Paper exchange 18:11:50.554 → 18:11:51.554; compensazione 2504 ms; ammessi 3 trade, 188 livelli, 10 top; differiti 231; non ancora disponibili 10451
- Mercato visto a D: bid 2540.78 (0.03686) / ask 2540.79 (5.92844), pubblicato 18:11:52.600, età 21 ms
- Quote Engine (quote_generated): BID 2540.77, 2540.76, 2540.75 | ASK 2540.8, 2540.81, 2540.82
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 3, REPLACE 3
  - CANCEL ASK 2540.83 × 0.03935 `er05c-00000185`
  - CANCEL BID 2540.78 × 0.03935 `er05c-00000187`
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.6985; disponibile USDT 99.3575 / ETH 0.14954; ordini attivi 6

### t+00307.0s · ciclo 307 · decisione locale 18:11:53.859 UTC
- Frontiera Paper exchange 18:11:51.554 → 18:11:52.554; compensazione 2504 ms; ammessi 3 trade, 209 livelli, 10 top; differiti 240; non ancora disponibili 10220
- Mercato visto a D: bid 2540.78 (0.03686) / ask 2540.79 (5.92844), pubblicato 18:11:53.600, età 21 ms
- Quote Engine (quote_generated): BID 2540.77, 2540.76, 2540.75 | ASK 2540.8, 2540.81, 2540.82
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 3, REPLACE 3
  - Paper 18:11:52.068: PLACE_ARRIVAL `er05c-00000190` BID 2540.76 (top Paper 2540.79/2540.8)
  - Paper 18:11:52.078: ORDER_ACK `er05c-00000190`
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.6985; disponibile USDT 99.3575 / ETH 0.14954; ordini attivi 6

### t+00308.0s · ciclo 308 · decisione locale 18:11:54.859 UTC
- Frontiera Paper exchange 18:11:52.554 → 18:11:53.554; compensazione 2504 ms; ammessi 9 trade, 200 livelli, 10 top; differiti 212; non ancora disponibili 10029
- Mercato visto a D: bid 2540.78 (0.03686) / ask 2540.79 (0.0778), pubblicato 18:11:54.600, età 21 ms
- Quote Engine (quote_generated): BID 2540.77, 2540.76, 2540.75 | ASK 2540.8, 2540.81, 2540.82
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 3, REPLACE 3
  - CANCEL BID 2540.76 × 0.00562 `er05c-00000190`
  - Paper 18:11:53.088: CANCEL_ARRIVAL `er05c-00000185`
  - Paper 18:11:53.088: CANCEL_ARRIVAL `er05c-00000187`
  - Paper 18:11:53.118: CANCEL_EFFECTIVE `er05c-00000185`
  - Paper 18:11:53.118: CANCEL_EFFECTIVE `er05c-00000187`
  - Risposta CANCEL_CONFIRMED `er05c-00000185`
  - Risposta CANCEL_CONFIRMED `er05c-00000187`
  - Opportunità non modellata `er05c-00000187`: trade SELL 0.07205 @ 2540.78 (unknown_queue), nessun fill creato
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.6985; disponibile USDT 199.4372 / ETH 0.18889; ordini attivi 4

### t+00309.0s · ciclo 309 · decisione locale 18:11:55.859 UTC
- Frontiera Paper exchange 18:11:53.554 → 18:11:54.554; compensazione 2504 ms; ammessi 3 trade, 186 livelli, 10 top; differiti 174; non ancora disponibili 9868
- Mercato visto a D: bid 2540.78 (0.03686) / ask 2540.79 (0.0778), pubblicato 18:11:55.600, età 20 ms
- Quote Engine (quote_generated): BID 2540.77, 2540.76, 2540.75 | ASK 2540.8, 2540.81, 2540.82
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 3, PLACE 2, REPLACE 1
  - PLACE ASK 2540.8 × 0.03935 `er05c-00000191`
  - PLACE BID 2540.76 × 0.03935 `er05c-00000192`
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.6985; disponibile USDT 99.3583 / ETH 0.14954; ordini attivi 6

### t+00310.0s · ciclo 310 · decisione locale 18:11:56.859 UTC
- Frontiera Paper exchange 18:11:54.554 → 18:11:55.554; compensazione 2504 ms; ammessi 3 trade, 143 livelli, 10 top; differiti 164; non ancora disponibili 9722
- Mercato visto a D: bid 2540.78 (0.03686) / ask 2540.79 (0.0778), pubblicato 18:11:56.600, età 22 ms
- Quote Engine (quote_generated): BID 2540.77, 2540.76, 2540.75 | ASK 2540.8, 2540.81, 2540.82
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 5, REPLACE 1
  - Paper 18:11:55.088: CANCEL_ARRIVAL `er05c-00000190`
  - Paper 18:11:55.118: CANCEL_EFFECTIVE `er05c-00000190`
  - Risposta CANCEL_CONFIRMED `er05c-00000190`
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.6985; disponibile USDT 113.6517 / ETH 0.14954; ordini attivi 5

### t+00311.0s · ciclo 311 · decisione locale 18:11:57.859 UTC
- Frontiera Paper exchange 18:11:55.554 → 18:11:56.553; compensazione 2504 ms; ammessi 3 trade, 132 livelli, 10 top; differiti 177; non ancora disponibili 9564
- Mercato visto a D: bid 2540.78 (4.14242) / ask 2540.79 (0.0778), pubblicato 18:11:57.600, età 21 ms
- Quote Engine (quote_generated): BID 2540.77, 2540.76, 2540.75 | ASK 2540.8, 2540.81, 2540.82
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 5, PLACE 1
  - PLACE BID 2540.75 × 0.00562 `er05c-00000193`
  - Paper 18:11:56.068: PLACE_ARRIVAL `er05c-00000191` ASK 2540.8 (top Paper 2540.78/2540.79)
  - Paper 18:11:56.068: PLACE_ARRIVAL `er05c-00000192` BID 2540.76 (top Paper 2540.78/2540.79)
  - Paper 18:11:56.078: ORDER_ACK `er05c-00000191`
  - Paper 18:11:56.078: ORDER_ACK `er05c-00000192`
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.6985; disponibile USDT 99.3584 / ETH 0.14954; ordini attivi 6

### t+00313.0s · ciclo 313 · decisione locale 18:11:59.859 UTC
- Frontiera Paper exchange 18:11:57.553 → 18:11:58.553; compensazione 2505 ms; ammessi 3 trade, 205 livelli, 9 top; differiti 185; non ancora disponibili 9180
- Mercato visto a D: bid 2540.78 (4.28626) / ask 2540.79 (0.0778), pubblicato 18:11:59.500, età 121 ms
- Quote Engine (quote_generated): BID 2540.77, 2540.76, 2540.75 | ASK 2540.8, 2540.81, 2540.82
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 5, REPLACE 1
  - Paper 18:11:58.068: PLACE_ARRIVAL `er05c-00000193` BID 2540.75 (top Paper 2540.78/2540.79)
  - Paper 18:11:58.078: ORDER_ACK `er05c-00000193`
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.6985; disponibile USDT 99.3584 / ETH 0.14954; ordini attivi 6

### t+00314.0s · ciclo 314 · decisione locale 18:12:00.859 UTC
- Frontiera Paper exchange 18:11:58.553 → 18:11:59.553; compensazione 2505 ms; ammessi 4 trade, 171 livelli, 10 top; differiti 304; non ancora disponibili 8876
- Mercato visto a D: bid 2540.78 (4.28626) / ask 2540.8 (49.77772), pubblicato 18:12:00.600, età 21 ms
- Quote Engine (quote_generated): BID 2540.77, 2540.75, 2540.73 | ASK 2540.81, 2540.83, 2540.85
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 2, REPLACE 4
  - CANCEL ASK 2540.8 × 0.03935 `er05c-00000191`
  - CANCEL ASK 2540.82 × 0.03935 `er05c-00000184`
  - CANCEL BID 2540.75 × 0.00562 `er05c-00000193`
  - CANCEL BID 2540.76 × 0.03935 `er05c-00000192`
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.6998; disponibile USDT 99.3584 / ETH 0.14954; ordini attivi 6

### t+00316.0s · ciclo 316 · decisione locale 18:12:02.859 UTC
- Frontiera Paper exchange 18:12:00.553 → 18:12:01.553; compensazione 2506 ms; ammessi 0 trade, 260 livelli, 10 top; differiti 268; non ancora disponibili 8393
- Mercato visto a D: bid 2540.79 (28.11994) / ask 2540.8 (49.77772), pubblicato 18:12:02.600, età 21 ms
- Quote Engine (quote_generated): BID 2540.78, 2540.77, 2540.76 | ASK 2540.81, 2540.82, 2540.83
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, REPLACE 2
  - Paper 18:12:01.088: CANCEL_ARRIVAL `er05c-00000191`
  - Paper 18:12:01.088: CANCEL_ARRIVAL `er05c-00000184`
  - Paper 18:12:01.088: CANCEL_ARRIVAL `er05c-00000193`
  - Paper 18:12:01.088: CANCEL_ARRIVAL `er05c-00000192`
  - Paper 18:12:01.118: CANCEL_EFFECTIVE `er05c-00000191`
  - Paper 18:12:01.118: CANCEL_EFFECTIVE `er05c-00000184`
  - Paper 18:12:01.118: CANCEL_EFFECTIVE `er05c-00000193`
  - Paper 18:12:01.118: CANCEL_EFFECTIVE `er05c-00000192`
  - Risposta CANCEL_CONFIRMED `er05c-00000191`
  - Risposta CANCEL_CONFIRMED `er05c-00000184`
  - Risposta CANCEL_CONFIRMED `er05c-00000193`
  - Risposta CANCEL_CONFIRMED `er05c-00000192`
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7012; disponibile USDT 213.7306 / ETH 0.22824; ordini attivi 2

### t+00317.0s · ciclo 317 · decisione locale 18:12:03.859 UTC
- Frontiera Paper exchange 18:12:01.553 → 18:12:02.553; compensazione 2506 ms; ammessi 6 trade, 228 livelli, 10 top; differiti 236; non ancora disponibili 8181
- Mercato visto a D: bid 2540.79 (28.11994) / ask 2540.8 (49.77772), pubblicato 18:12:03.600, età 19 ms
- Quote Engine (quote_generated): BID 2540.78, 2540.77, 2540.76 | ASK 2540.81, 2540.82, 2540.83
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 2, PLACE 4
  - PLACE ASK 2540.82 × 0.03935 `er05c-00000194`
  - PLACE ASK 2540.83 × 0.03935 `er05c-00000195`
  - PLACE BID 2540.76 × 0.00562 `er05c-00000196`
  - PLACE BID 2540.78 × 0.03935 `er05c-00000197`
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7012; disponibile USDT 99.3575 / ETH 0.14954; ordini attivi 6

### t+00319.0s · ciclo 319 · decisione locale 18:12:05.859 UTC
- Frontiera Paper exchange 18:12:03.553 → 18:12:04.553; compensazione 2506 ms; ammessi 3 trade, 174 livelli, 10 top; differiti 217; non ancora disponibili 7795
- Mercato visto a D: bid 2540.79 (28.11994) / ask 2540.8 (49.77772), pubblicato 18:12:05.600, età 21 ms
- Quote Engine (quote_generated): BID 2540.78, 2540.77, 2540.76 | ASK 2540.81, 2540.82, 2540.83
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 5, REPLACE 1
  - Paper 18:12:04.069: PLACE_ARRIVAL `er05c-00000194` ASK 2540.82 (top Paper 2540.79/2540.8)
  - Paper 18:12:04.069: PLACE_ARRIVAL `er05c-00000195` ASK 2540.83 (top Paper 2540.79/2540.8)
  - Paper 18:12:04.069: PLACE_ARRIVAL `er05c-00000196` BID 2540.76 (top Paper 2540.79/2540.8)
  - Paper 18:12:04.069: PLACE_ARRIVAL `er05c-00000197` BID 2540.78 (top Paper 2540.79/2540.8)
  - Paper 18:12:04.079: ORDER_ACK `er05c-00000194`
  - Paper 18:12:04.079: ORDER_ACK `er05c-00000195`
  - Paper 18:12:04.079: ORDER_ACK `er05c-00000196`
  - Paper 18:12:04.079: ORDER_ACK `er05c-00000197`
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7012; disponibile USDT 99.3575 / ETH 0.14954; ordini attivi 6

### t+00320.0s · ciclo 320 · decisione locale 18:12:06.859 UTC
- Frontiera Paper exchange 18:12:04.553 → 18:12:05.553; compensazione 2506 ms; ammessi 2 trade, 187 livelli, 10 top; differiti 227; non ancora disponibili 7586
- Mercato visto a D: bid 2540.79 (28.11994) / ask 2540.8 (49.77772), pubblicato 18:12:06.600, età 20 ms
- Quote Engine (quote_generated): BID 2540.78, 2540.77, 2540.76 | ASK 2540.81, 2540.82, 2540.83
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 5, REPLACE 1
  - CANCEL BID 2540.76 × 0.00562 `er05c-00000196`
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7012; disponibile USDT 99.3575 / ETH 0.14954; ordini attivi 6

### t+00322.0s · ciclo 322 · decisione locale 18:12:08.859 UTC
- Frontiera Paper exchange 18:12:06.552 → 18:12:07.552; compensazione 2507 ms; ammessi 7 trade, 204 livelli, 10 top; differiti 261; non ancora disponibili 7121
- Mercato visto a D: bid 2540.79 (16.06712) / ask 2540.8 (49.77772), pubblicato 18:12:08.600, età 21 ms
- Quote Engine (quote_generated): BID 2540.78, 2540.77, 2540.76 | ASK 2540.81, 2540.82, 2540.83
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 5, REPLACE 1
  - Paper 18:12:07.089: CANCEL_ARRIVAL `er05c-00000196`
  - Paper 18:12:07.119: CANCEL_EFFECTIVE `er05c-00000196`
  - Risposta CANCEL_CONFIRMED `er05c-00000196`
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7012; disponibile USDT 113.6509 / ETH 0.14954; ordini attivi 5

### t+00323.0s · ciclo 323 · decisione locale 18:12:09.859 UTC
- Frontiera Paper exchange 18:12:07.552 → 18:12:08.552; compensazione 2507 ms; ammessi 3 trade, 231 livelli, 10 top; differiti 192; non ancora disponibili 6946
- Mercato visto a D: bid 2540.79 (11.96156) / ask 2540.8 (49.77772), pubblicato 18:12:09.600, età 21 ms
- Quote Engine (quote_generated): BID 2540.78, 2540.77, 2540.76 | ASK 2540.81, 2540.82, 2540.83
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 5, PLACE 1
  - PLACE BID 2540.76 × 0.00562 `er05c-00000198`
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7012; disponibile USDT 99.3575 / ETH 0.14954; ordini attivi 6

### t+00325.0s · ciclo 325 · decisione locale 18:12:11.859 UTC
- Frontiera Paper exchange 18:12:09.552 → 18:12:10.552; compensazione 2508 ms; ammessi 3 trade, 137 livelli, 10 top; differiti 218; non ancora disponibili 6587
- Mercato visto a D: bid 2540.79 (41.88668) / ask 2540.8 (49.77772), pubblicato 18:12:11.599, età 20 ms
- Quote Engine (quote_generated): BID 2540.78, 2540.77, 2540.76 | ASK 2540.81, 2540.82, 2540.83
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 5, REPLACE 1
  - Paper 18:12:10.069: PLACE_ARRIVAL `er05c-00000198` BID 2540.76 (top Paper 2540.79/2540.8)
  - Paper 18:12:10.079: ORDER_ACK `er05c-00000198`
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7012; disponibile USDT 99.3575 / ETH 0.14954; ordini attivi 6

### t+00326.0s · ciclo 326 · decisione locale 18:12:12.859 UTC
- Frontiera Paper exchange 18:12:10.552 → 18:12:11.552; compensazione 2508 ms; ammessi 3 trade, 190 livelli, 10 top; differiti 175; non ancora disponibili 6427
- Mercato visto a D: bid 2540.79 (41.88668) / ask 2540.8 (49.77772), pubblicato 18:12:12.600, età 21 ms
- Quote Engine (quote_generated): BID 2540.78, 2540.77, 2540.76 | ASK 2540.81, 2540.82, 2540.83
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 5, REPLACE 1
  - CANCEL BID 2540.76 × 0.00562 `er05c-00000198`
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7012; disponibile USDT 99.3575 / ETH 0.14954; ordini attivi 6

### t+00328.0s · ciclo 328 · decisione locale 18:12:14.859 UTC
- Frontiera Paper exchange 18:12:12.552 → 18:12:13.552; compensazione 2508 ms; ammessi 4 trade, 172 livelli, 10 top; differiti 212; non ancora disponibili 6046
- Mercato visto a D: bid 2540.79 (41.88668) / ask 2540.8 (49.77772), pubblicato 18:12:14.600, età 21 ms
- Quote Engine (quote_generated): BID 2540.78, 2540.77, 2540.76 | ASK 2540.81, 2540.82, 2540.83
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 5, REPLACE 1
  - Paper 18:12:13.090: CANCEL_ARRIVAL `er05c-00000198`
  - Paper 18:12:13.120: CANCEL_EFFECTIVE `er05c-00000198`
  - Risposta CANCEL_CONFIRMED `er05c-00000198`
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7012; disponibile USDT 113.6509 / ETH 0.14954; ordini attivi 5

### t+00329.0s · ciclo 329 · decisione locale 18:12:15.859 UTC
- Frontiera Paper exchange 18:12:13.552 → 18:12:14.552; compensazione 2508 ms; ammessi 3 trade, 186 livelli, 10 top; differiti 199; non ancora disponibili 5860
- Mercato visto a D: bid 2540.79 (41.88668) / ask 2540.8 (49.63989), pubblicato 18:12:15.600, età 21 ms
- Quote Engine (quote_generated): BID 2540.78, 2540.77, 2540.76 | ASK 2540.81, 2540.82, 2540.83
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 5, PLACE 1
  - PLACE BID 2540.76 × 0.00562 `er05c-00000199`
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7012; disponibile USDT 99.3575 / ETH 0.14954; ordini attivi 6

### t+00330.0s · ciclo 330 · decisione locale 18:12:16.859 UTC
- Frontiera Paper exchange 18:12:14.552 → 18:12:15.552; compensazione 2508 ms; ammessi 3 trade, 169 livelli, 10 top; differiti 254; non ancora disponibili 5623
- Mercato visto a D: bid 2540.79 (41.88668) / ask 2540.8 (49.63989), pubblicato 18:12:16.600, età 20 ms
- Quote Engine (quote_generated): BID 2540.78, 2540.77, 2540.76 | ASK 2540.81, 2540.82, 2540.83
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 5, REPLACE 1
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7012; disponibile USDT 99.3575 / ETH 0.14954; ordini attivi 6

### t+00331.0s · ciclo 331 · decisione locale 18:12:17.859 UTC
- Frontiera Paper exchange 18:12:15.552 → 18:12:16.551; compensazione 2508 ms; ammessi 2 trade, 210 livelli, 10 top; differiti 239; non ancora disponibili 5416
- Mercato visto a D: bid 2540.8 (4.10556) / ask 2540.81 (40.63189), pubblicato 18:12:17.600, età 21 ms
- Quote Engine (quote_generated): BID 2540.79, 2540.78, 2540.77 | ASK 2540.82, 2540.83, 2540.84
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, REPLACE 2
  - CANCEL ASK 2540.81 × 0.03935 `er05c-00000188`
  - Paper 18:12:16.070: PLACE_ARRIVAL `er05c-00000199` BID 2540.76 (top Paper 2540.79/2540.8)
  - Paper 18:12:16.080: ORDER_ACK `er05c-00000199`
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7039; disponibile USDT 99.3575 / ETH 0.14954; ordini attivi 6

### t+00332.0s · ciclo 332 · decisione locale 18:12:18.859 UTC
- Frontiera Paper exchange 18:12:16.551 → 18:12:17.551; compensazione 2509 ms; ammessi 8 trade, 210 livelli, 10 top; differiti 207; non ancora disponibili 5220
- Mercato visto a D: bid 2540.8 (4.10556) / ask 2540.81 (40.63189), pubblicato 18:12:18.600, età 21 ms
- Quote Engine (quote_generated): BID 2540.79, 2540.78, 2540.77 | ASK 2540.82, 2540.83, 2540.84
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, REPLACE 2
  - CANCEL BID 2540.76 × 0.00562 `er05c-00000199`
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7039; disponibile USDT 99.3575 / ETH 0.14954; ordini attivi 6

### t+00333.0s · ciclo 333 · decisione locale 18:12:19.859 UTC
- Frontiera Paper exchange 18:12:17.551 → 18:12:18.551; compensazione 2509 ms; ammessi 4 trade, 176 livelli, 10 top; differiti 231; non ancora disponibili 5006
- Mercato visto a D: bid 2540.8 (5.27606) / ask 2540.81 (0.25623), pubblicato 18:12:19.600, età 21 ms
- Quote Engine (quote_generated): BID 2540.79, 2540.78, 2540.77 | ASK 2540.82, 2540.83, 2540.84
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, REPLACE 2
  - Paper 18:12:18.090: CANCEL_ARRIVAL `er05c-00000188`
  - Paper 18:12:18.120: CANCEL_EFFECTIVE `er05c-00000188`
  - Risposta CANCEL_CONFIRMED `er05c-00000188`
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7039; disponibile USDT 99.3575 / ETH 0.18889; ordini attivi 5

### t+00334.0s · ciclo 334 · decisione locale 18:12:20.859 UTC
- Frontiera Paper exchange 18:12:18.551 → 18:12:19.551; compensazione 2509 ms; ammessi 4 trade, 200 livelli, 10 top; differiti 245; non ancora disponibili 4778
- Mercato visto a D: bid 2540.8 (8.67606) / ask 2540.81 (0.25623), pubblicato 18:12:20.600, età 19 ms
- Quote Engine (quote_generated): BID 2540.79, 2540.78, 2540.77 | ASK 2540.82, 2540.83, 2540.84
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, PLACE 1, REPLACE 1
  - PLACE ASK 2540.84 × 0.03935 `er05c-00000200`
  - Paper 18:12:19.090: CANCEL_ARRIVAL `er05c-00000199`
  - Paper 18:12:19.120: CANCEL_EFFECTIVE `er05c-00000199`
  - Risposta CANCEL_CONFIRMED `er05c-00000199`
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7039; disponibile USDT 113.6509 / ETH 0.14954; ordini attivi 5

### t+00335.0s · ciclo 335 · decisione locale 18:12:21.859 UTC
- Frontiera Paper exchange 18:12:19.551 → 18:12:20.551; compensazione 2510 ms; ammessi 4 trade, 206 livelli, 10 top; differiti 313; non ancora disponibili 4490
- Mercato visto a D: bid 2540.79 (14.09856) / ask 2540.8 (46.87868), pubblicato 18:12:21.600, età 20 ms
- Quote Engine (quote_generated): BID 2540.78, 2540.77, 2540.76 | ASK 2540.81, 2540.82, 2540.83
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, PLACE 1, REPLACE 1
  - PLACE BID 2540.76 × 0.00562 `er05c-00000201`
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7012; disponibile USDT 99.3575 / ETH 0.14954; ordini attivi 6

### t+00336.0s · ciclo 336 · decisione locale 18:12:22.859 UTC
- Frontiera Paper exchange 18:12:20.551 → 18:12:21.551; compensazione 2510 ms; ammessi 7 trade, 256 livelli, 10 top; differiti 185; non ancora disponibili 4345
- Mercato visto a D: bid 2540.79 (14.09856) / ask 2540.8 (50.27868), pubblicato 18:12:22.600, età 21 ms
- Quote Engine (quote_generated): BID 2540.78, 2540.77, 2540.76 | ASK 2540.81, 2540.82, 2540.83
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, REPLACE 2
  - Paper 18:12:21.070: PLACE_ARRIVAL `er05c-00000200` ASK 2540.84 (top Paper 2540.79/2540.8)
  - Paper 18:12:21.080: ORDER_ACK `er05c-00000200`
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7012; disponibile USDT 99.3575 / ETH 0.14954; ordini attivi 6

### t+00337.0s · ciclo 337 · decisione locale 18:12:23.859 UTC
- Frontiera Paper exchange 18:12:21.551 → 18:12:22.551; compensazione 2510 ms; ammessi 6 trade, 155 livelli, 10 top; differiti 137; non ancora disponibili 4222
- Mercato visto a D: bid 2540.79 (14.09856) / ask 2540.8 (50.27868), pubblicato 18:12:23.599, età 20 ms
- Quote Engine (quote_generated): BID 2540.78, 2540.77, 2540.76 | ASK 2540.81, 2540.82, 2540.83
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, REPLACE 2
  - CANCEL ASK 2540.84 × 0.03935 `er05c-00000200`
  - Paper 18:12:22.071: PLACE_ARRIVAL `er05c-00000201` BID 2540.76 (top Paper 2540.79/2540.8)
  - Paper 18:12:22.081: ORDER_ACK `er05c-00000201`
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7012; disponibile USDT 99.3575 / ETH 0.14954; ordini attivi 6

### t+00338.0s · ciclo 338 · decisione locale 18:12:24.859 UTC
- Frontiera Paper exchange 18:12:22.551 → 18:12:23.551; compensazione 2510 ms; ammessi 3 trade, 105 livelli, 10 top; differiti 467; non ancora disponibili 3774
- Mercato visto a D: bid 2540.79 (1.5) / ask 2540.8 (90.39195), pubblicato 18:12:24.600, età 19 ms
- Quote Engine (quote_generated): BID 2540.78, 2540.77, 2540.76 | ASK 2540.81, 2540.82, 2540.83
- Risk: ALLOW, latch NORMAL
- OMS: KEEP 4, REPLACE 2
  - CANCEL BID 2540.76 × 0.00562 `er05c-00000201`
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7012; disponibile USDT 99.3575 / ETH 0.14954; ordini attivi 6

### t+00339.0s · ciclo 339 · decisione locale 18:12:25.859 UTC
- Frontiera Paper exchange 18:12:23.551 → 18:12:24.551; compensazione 2510 ms; ammessi 4 trade, 254 livelli, 10 top; differiti 617; non ancora disponibili 3356
- Mercato visto a D: bid 2540.79 (1.5) / ask 2540.8 (136.03248), pubblicato 18:12:25.599, età 20 ms · **MANUAL KILL (drain finale)**
- Risk: HARD_STOP (HARD_STOP_LATCHED, MANUAL_KILL_SWITCH, PROPOSED_ORDER_NOTIONAL_UNAVAILABLE), latch HARD_STOP_CANCELLING
- OMS: CANCEL 6
  - CANCEL ASK 2540.82 × 0.03935 `er05c-00000194`
  - CANCEL ASK 2540.83 × 0.03935 `er05c-00000195`
  - CANCEL BID 2540.77 × 0.03935 `er05c-00000189`
  - CANCEL BID 2540.78 × 0.03935 `er05c-00000197`
  - Paper 18:12:24.091: CANCEL_ARRIVAL `er05c-00000200`
  - Paper 18:12:24.121: CANCEL_EFFECTIVE `er05c-00000200`
  - Risposta CANCEL_CONFIRMED `er05c-00000200`
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7012; disponibile USDT 99.3575 / ETH 0.18889; ordini attivi 5

### t+00340.0s · ciclo 340 · decisione locale 18:12:26.859 UTC
- Frontiera Paper exchange 18:12:24.551 → 18:12:25.551; compensazione 2510 ms; ammessi 6 trade, 579 livelli, 10 top; differiti 315; non ancora disponibili 3063
- Mercato visto a D: bid 2540.79 (1.5) / ask 2540.8 (136.03248), pubblicato 18:12:26.599, età 20 ms · **MANUAL KILL (drain finale)**
- Risk: HARD_STOP (HARD_STOP_LATCHED, MANUAL_KILL_SWITCH, PROPOSED_ORDER_NOTIONAL_UNAVAILABLE), latch HARD_STOP_CANCELLING
- OMS: CANCEL 5
  - Paper 18:12:25.091: CANCEL_ARRIVAL `er05c-00000201`
  - Paper 18:12:25.121: CANCEL_EFFECTIVE `er05c-00000201`
  - Risposta CANCEL_CONFIRMED `er05c-00000201`
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7012; disponibile USDT 113.6509 / ETH 0.18889; ordini attivi 4

### t+00341.0s · ciclo 341 · decisione locale 18:12:27.859 UTC
- Frontiera Paper exchange 18:12:25.551 → 18:12:26.550; compensazione 2510 ms; ammessi 3 trade, 277 livelli, 10 top; differiti 297; non ancora disponibili 2791
- Mercato visto a D: bid 2540.79 (1.5) / ask 2540.8 (136.03248), pubblicato 18:12:27.600, età 20 ms · **MANUAL KILL (drain finale)**
- Risk: HARD_STOP (HARD_STOP_LATCHED, MANUAL_KILL_SWITCH, PROPOSED_ORDER_NOTIONAL_UNAVAILABLE), latch HARD_STOP_CANCELLING
- OMS: CANCEL 4
  - Paper 18:12:26.091: CANCEL_ARRIVAL `er05c-00000194`
  - Paper 18:12:26.091: CANCEL_ARRIVAL `er05c-00000195`
  - Paper 18:12:26.091: CANCEL_ARRIVAL `er05c-00000189`
  - Paper 18:12:26.091: CANCEL_ARRIVAL `er05c-00000197`
  - Paper 18:12:26.121: CANCEL_EFFECTIVE `er05c-00000194`
  - Paper 18:12:26.121: CANCEL_EFFECTIVE `er05c-00000195`
  - Paper 18:12:26.121: CANCEL_EFFECTIVE `er05c-00000189`
  - Paper 18:12:26.121: CANCEL_EFFECTIVE `er05c-00000197`
  - Risposta CANCEL_CONFIRMED `er05c-00000194`
  - Risposta CANCEL_CONFIRMED `er05c-00000195`
  - Risposta CANCEL_CONFIRMED `er05c-00000189`
  - Risposta CANCEL_CONFIRMED `er05c-00000197`
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7012; disponibile USDT 313.8098 / ETH 0.26759; ordini attivi 0

### t+00342.0s · ciclo 342 · decisione locale 18:12:28.859 UTC
- Frontiera Paper exchange 18:12:26.550 → 18:12:27.550; compensazione 2511 ms; ammessi 3 trade, 267 livelli, 10 top; differiti 315; non ancora disponibili 2493
- Mercato visto a D: bid 2540.79 (1.5) / ask 2540.8 (136.03248), pubblicato 18:12:28.600, età 20 ms · **MANUAL KILL (drain finale)**
- Risk: HARD_STOP (HARD_STOP_LATCHED, MANUAL_KILL_SWITCH, PROPOSED_ORDER_NOTIONAL_UNAVAILABLE), latch HARD_STOP_DRAINED
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7012; disponibile USDT 313.8098 / ETH 0.26759; ordini attivi 0

### t+00343.0s · ciclo 343 · decisione locale 18:12:29.859 UTC
- Frontiera Paper exchange 18:12:27.550 → 18:12:28.550; compensazione 2511 ms; ammessi 3 trade, 283 livelli, 10 top; differiti 289; non ancora disponibili 2223
- Mercato visto a D: bid 2540.79 (1.5) / ask 2540.8 (136.05215), pubblicato 18:12:29.600, età 20 ms · **MANUAL KILL (drain finale)**
- Risk: HARD_STOP (HARD_STOP_LATCHED, MANUAL_KILL_SWITCH, RECONCILIATION_UNAVAILABLE, PROPOSED_ORDER_NOTIONAL_UNAVAILABLE), latch HARD_STOP_DRAINED
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7012; disponibile USDT 313.8098 / ETH 0.26759; ordini attivi 0

### t+00344.0s · ciclo 344 · decisione locale 18:12:30.859 UTC
- Frontiera Paper exchange 18:12:28.550 → 18:12:29.550; compensazione 2511 ms; ammessi 2 trade, 260 livelli, 10 top; differiti 485; non ancora disponibili 1755
- Mercato visto a D: bid 2540.79 (5.60556) / ask 2540.8 (2.85097), pubblicato 18:12:30.600, età 21 ms · **MANUAL KILL (drain finale)**
- Risk: HARD_STOP (HARD_STOP_LATCHED, MANUAL_KILL_SWITCH, RECONCILIATION_UNAVAILABLE, PROPOSED_ORDER_NOTIONAL_UNAVAILABLE), latch HARD_STOP_DRAINED
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7012; disponibile USDT 313.8098 / ETH 0.26759; ordini attivi 0

### t+00345.0s · ciclo 345 · decisione locale 18:12:31.859 UTC
- Frontiera Paper exchange 18:12:29.550 → 18:12:30.550; compensazione 2512 ms; ammessi 4 trade, 464 livelli, 10 top; differiti 459; non ancora disponibili 1303
- Mercato visto a D: bid 2540.79 (5.60187) / ask 2540.8 (0.56407), pubblicato 18:12:31.600, età 18 ms · **MANUAL KILL (drain finale)**
- Risk: HARD_STOP (HARD_STOP_LATCHED, MANUAL_KILL_SWITCH, RECONCILIATION_UNAVAILABLE, PROPOSED_ORDER_NOTIONAL_UNAVAILABLE), latch HARD_STOP_DRAINED
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7012; disponibile USDT 313.8098 / ETH 0.26759; ordini attivi 0

### t+00346.0s · ciclo 346 · decisione locale 18:12:32.859 UTC
- Frontiera Paper exchange 18:12:30.550 → 18:12:31.550; compensazione 2512 ms; ammessi 4 trade, 286 livelli, 10 top; differiti 605; non ancora disponibili 857
- Mercato visto a D: bid 2540.8 (8.00931) / ask 2540.81 (0.34203), pubblicato 18:12:32.600, età 20 ms · **MANUAL KILL (drain finale)**
- Risk: HARD_STOP (HARD_STOP_LATCHED, MANUAL_KILL_SWITCH, RECONCILIATION_UNAVAILABLE, PROPOSED_ORDER_NOTIONAL_UNAVAILABLE), latch HARD_STOP_DRAINED
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7039; disponibile USDT 313.8098 / ETH 0.26759; ordini attivi 0

### t+00347.0s · ciclo 347 · decisione locale 18:12:33.859 UTC
- Frontiera Paper exchange 18:12:31.550 → 18:12:32.550; compensazione 2512 ms; ammessi 5 trade, 525 livelli, 10 top; differiti 483; non ancora disponibili 439
- Mercato visto a D: bid 2540.97 (6.5562) / ask 2540.98 (0.24713), pubblicato 18:12:33.600, età 20 ms · **MANUAL KILL (drain finale)**
- Risk: HARD_STOP (HARD_STOP_LATCHED, MANUAL_KILL_SWITCH, RECONCILIATION_UNAVAILABLE, PROPOSED_ORDER_NOTIONAL_UNAVAILABLE), latch HARD_STOP_DRAINED
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7493; disponibile USDT 313.8098 / ETH 0.26759; ordini attivi 0

### t+00348.0s · ciclo 348 · decisione locale 18:12:34.859 UTC
- Frontiera Paper exchange 18:12:32.550 → 18:12:33.550; compensazione 2512 ms; ammessi 3 trade, 458 livelli, 10 top; differiti 340; non ancora disponibili 111
- Mercato visto a D: bid 2540.97 (6.5562) / ask 2540.98 (28.95477), pubblicato 18:12:34.600, età 21 ms · **MANUAL KILL (drain finale)**
- Risk: HARD_STOP (HARD_STOP_LATCHED, MANUAL_KILL_SWITCH, RECONCILIATION_UNAVAILABLE, PROPOSED_ORDER_NOTIONAL_UNAVAILABLE), latch HARD_STOP_DRAINED
- Saldi: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301 · equity@mid 993.7493; disponibile USDT 313.8098 / ETH 0.26759; ordini attivi 0

_251 cicli mostrati su 348; gli altri sono solo KEEP senza eventi propri._

## Fine

- Stop: `None`
- Fill applicati: 83 (ID unici: True); opportunità non modellate: 8; arrivi incrociati: 6
- Saldi finali: USDT 313.8098 · ETH 0.26759 · costo medio 2544.0532 · P&L realizzato -5.427 · fee 5.8301
- Mark descrittivo all'ultimo mid causale 2540.975: non realizzato -0.8237, equity 993.7493 vs 1000 iniziali (non è liquidazione)
- Ordini attivi a fine replay: []
- Oracolo indipendente: cash True, base True, fee True, |Δ P&L realizzato| 2.32e-25
