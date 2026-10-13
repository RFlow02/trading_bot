# ER05-B — Traccia contabile osservata

Risultati restituiti dal closed loop pubblico. I saldi intermedi di batch con più fill non sono inventati: la riga mostra prima/dopo l’intero feedback. T02 ha un solo fill per batch e identifica ogni evento economico.

## T02

| Step / exchange finale | Fill applicati: lato quantità @ prezzo | Base prima → dopo | USDT prima → dopo | Costo medio dopo | Fee cumulative | P&L realizzato | USDT disponibile dopo |
|---|---|---|---|---|---|---|---|
| initial / 1020 | — | 0 → 0 | 1000 → 1000 | None | 0 | 0 | 705.70600 |
| buy_partial / 1030 | BID 0.9 @ 99.0 (paper:er05b:fill-00000001) | 0 → 0.9 | 1000 → 910.81090 | 99.0990 | 0.08910 | 0 | 705.70600 |
| ask_capacity / 1050 | — | 0.9 → 0.9 | 910.81090 → 910.81090 | 99.0990 | 0.08910 | 0 | 705.70600 |
| sell_partial / 1060 | ASK 0.1 @ 101.0 (paper:er05b:fill-00000002) | 0.9 → 0.8 | 910.81090 → 920.90080 | 99.0990 | 0.09920 | 0.18000 | 715.79590 |
| sell_carried / 1080 | — | 0.8 → 0.8 | 920.90080 → 920.90080 | 99.0990 | 0.09920 | 0.18000 | 715.79590 |
| first_bid_complete / 1090 | BID 0.1 @ 99.0 (paper:er05b:fill-00000003) | 0.8 → 0.9 | 920.90080 → 910.99090 | 99.0990 | 0.10910 | 0.18000 | 715.79590 |
| new_bid / 1110 | — | 0.9 → 0.9 | 910.99090 → 910.99090 | 99.0990 | 0.10910 | 0.18000 | 616.69690 |
| recycled_buy / 1120 | BID 0.2 @ 99.0 (paper:er05b:fill-00000004) | 0.9 → 1.1 | 910.99090 → 891.17110 | 99.0990 | 0.12890 | 0.18000 | 616.69690 |

Eventi, desired orders, piani, PreparedCommand, risposte, snapshot prima del feedback, riserve e audit sono in NATIVE_TRACES.json.

## T03_zero_ahead

| Step / exchange finale | Fill applicati: lato quantità @ prezzo | Base prima → dopo | USDT prima → dopo | Costo medio dopo | Fee cumulative | P&L realizzato | USDT disponibile dopo |
|---|---|---|---|---|---|---|---|
| initial / 1020 | — | 0 → 0 | 1000 → 1000 | None | 0 | 0 | 705.70600 |
| multi_level_fill / 1030 | BID 1.0 @ 99.0 (paper:er05b:fill-00000001); BID 1.0 @ 98.0 (paper:er05b:fill-00000002); BID 0.5 @ 97.0 (paper:er05b:fill-00000003) | 0 → 2.5 | 1000 → 754.25450 | 98.2982 | 0.24550 | 0 | 705.70600 |

Eventi, desired orders, piani, PreparedCommand, risposte, snapshot prima del feedback, riserve e audit sono in NATIVE_TRACES.json.

## T03_ahead_02

| Step / exchange finale | Fill applicati: lato quantità @ prezzo | Base prima → dopo | USDT prima → dopo | Costo medio dopo | Fee cumulative | P&L realizzato | USDT disponibile dopo |
|---|---|---|---|---|---|---|---|
| initial / 1020 | — | 0 → 0 | 1000 → 1000 | None | 0 | 0 | 705.70600 |
| multi_level_fill / 1030 | BID 1.0 @ 99.0 (paper:er05b:fill-00000001); BID 1.0 @ 98.0 (paper:er05b:fill-00000002); BID 0.3 @ 97.0 (paper:er05b:fill-00000003) | 0 → 2.3 | 1000 → 773.67390 | 98.40265217391304347826086957 | 0.22610 | 0 | 705.70600 |

Eventi, desired orders, piani, PreparedCommand, risposte, snapshot prima del feedback, riserve e audit sono in NATIVE_TRACES.json.

## T06_T08

| Step / exchange finale | Fill applicati: lato quantità @ prezzo | Base prima → dopo | USDT prima → dopo | Costo medio dopo | Fee cumulative | P&L realizzato | USDT disponibile dopo |
|---|---|---|---|---|---|---|---|
| initial / 1020 | — | 0 → 0 | 1000 → 1000 | None | 0 | 0 | 705.70600 |
| buy_partial / 1030 | BID 0.4 @ 99.0 (paper:er05b:fill-00000001) | 0 → 0.4 | 1000 → 960.36040 | 99.0990 | 0.03960 | 0 | 705.70600 |
| keep_and_asks / 1050 | — | 0.4 → 0.4 | 960.36040 → 960.36040 | 99.0990 | 0.03960 | 0 | 705.70600 |
| new_market_observed / 1052 | — | 0.4 → 0.4 | 960.36040 → 960.36040 | 99.0990 | 0.03960 | 0 | 705.70600 |
| replace_requested / 1065 | — | 0.4 → 0.4 | 960.36040 → 960.36040 | 99.0990 | 0.03960 | 0 | 705.70600 |
| cancel_in_flight_fill / 1085 | BID 0.6 @ 99.0 (paper:er05b:fill-00000002); BID 1.0 @ 98.0 (paper:er05b:fill-00000003); BID 0.2 @ 97.0 (paper:er05b:fill-00000004) | 0.4 → 2.2 | 960.36040 → 783.38360 | 98.4620 | 0.21640 | 0 | 705.70600 |
| cancel_still_reserved / 1100 | — | 2.2 → 2.2 | 783.38360 → 783.38360 | 98.4620 | 0.21640 | 0 | 506.50700 |
| cancel_confirmed / 1112 | — | 2.2 → 2.2 | 783.38360 → 783.38360 | 98.4620 | 0.21640 | 0 | 584.18460 |
| replacement_placed / 1132 | — | 2.2 → 2.2 | 783.38360 → 783.38360 | 98.4620 | 0.21640 | 0 | 486.08660 |

Eventi, desired orders, piani, PreparedCommand, risposte, snapshot prima del feedback, riserve e audit sono in NATIVE_TRACES.json.
