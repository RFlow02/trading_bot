# STARK — Coverage Integrity & Temporal Sampling Audit V1

Stato: **OFFLINE_DIAGNOSTIC_ONLY**. Diagnostico offline; nessuna policy qualificata o modificata.

Baseline nativa integrale: **PASS**.

I confronti interni usano float originali senza arrotondamento; qui si arrotonda solo per lettura.

| Coppia | Max gap s | Coverage min % | Intersezione % | Inclusi s | Esclusi s | Gap esclusi spread/bid/ask | Delta pp | Min meno intersezione s |
|---|---:|---:|---:|---:|---:|---|---:|---:|
| IOTX/USDT | 0.5 | 3.277265 | 3.277265 | 20.000000 | 590.265000 | 928/928/928 | -74.713936 | 0.000000000 |
| IOTX/USDT | 0.75 | 77.991200 | 77.991200 | 475.952999 | 134.312001 | 33/33/33 | +0.000000 | 0.000000000 |
| IOTX/USDT | 1 | 77.991200 | 77.991200 | 475.952999 | 134.312001 | 33/33/33 | +0.000000 | 0.000000000 |
| IOTX/USDT | 1.5 | 78.992405 | 78.992405 | 482.062999 | 128.202001 | 27/27/27 | +1.001204 | 0.000000000 |
| IOTX/USDT | 2 | 80.496014 | 80.496014 | 491.238999 | 119.026001 | 21/21/21 | +2.504813 | 0.000000000 |
| ZK/USDT | 0.5 | 2.785675 | 2.785675 | 17.000000 | 593.265000 | 923/923/923 | -72.631562 | 0.000000000 |
| ZK/USDT | 0.75 | 75.417237 | 75.417237 | 460.244999 | 150.020001 | 53/53/53 | +0.000000 | 0.000000000 |
| ZK/USDT | 1 | 75.417237 | 75.417237 | 460.244999 | 150.020001 | 53/53/53 | +0.000000 | 0.000000000 |
| ZK/USDT | 1.5 | 77.244640 | 77.244640 | 471.397000 | 138.868000 | 42/42/42 | +1.827403 | 0.000000000 |
| ZK/USDT | 2 | 79.742243 | 79.742243 | 486.639000 | 123.626000 | 32/32/32 | +4.325006 | 0.000000000 |

| Coppia | Campioni % | Coverage su finestra % | Solo denominatore 600 s % | Intersezione ritagliata a 600 s % | Completezza condizionata % | Snapshot consecutivi identici |
|---|---:|---:|---:|---:|---:|---:|
| IOTX/USDT | 80.750000 | 77.991200 | 79.325500 | 77.887333 | 100.000000 | 485 / 968 |
| ZK/USDT | 79.833333 | 75.417237 | 76.707500 | 74.996667 | 100.000000 | 568 / 957 |

## Lettura e limiti

La baseline coincide esattamente con profili integrali, campioni markout/post-fill e Selector acquisiti. Il JSON indica se le quattro serie hanno gli stessi timestamp; la tabella quantifica min meno intersezione. In generale min è solo un limite superiore, come dimostrano i test con supporti disgiunti.

La durata esclusa dai gap è una perdita della regola di misura, non una misura indipendente di secondi stale. Allargare max_gap non dimostra freshness dentro l'intervallo. Il 100% condizionato esclude i buchi dal denominatore: non è disponibilità. La finestra richiesta è ancorata per diagnosi al primo record, poiché l'inizio effettivo dei tentativi non è salvato.

Le età ticker/book/flow e i tempi monotonic di ogni tentativo non sono presenti. I contatori di rifiuto freshness sono conservati nel JSON; la ripartizione per canale e fra scheduling, attesa ed elaborazione è UNAVAILABLE. Snapshot uguali non provano assenza di nuovi aggiornamenti né inattività economica.

Priorità: raccogliere telemetria opt-in con costi limitati; qualificare separatamente l'intersezione esatta come misura di supporto simultaneo. Confrontare 200 ms con un protocollo controllato, senza inventare campioni mancanti. Vedere ANALYSIS.md e FUTURE_ACQUISITION_PROTOCOL.md per conclusioni, cause non identificabili e protocollo riproducibile.

## Definizioni

- **interval**: [t_i,t_(i+1)); finite current value, 0 < delta <= max_gap; native weighted_intervals; no final hold
- **native**: min(sum(spread durations),sum(bid durations),sum(ask durations)) / (window_end-window_start)
- **intersection**: measure(S_spread intersect S_bid intersect S_ask) / (window_end-window_start)
- **recorded_fraction**: recorded_samples / sample_attempts; count fraction, not a duration
- **requested_denominator_only**: native included time / requested seconds; denominator sensitivity, not bounded coverage
- **requested_anchored_intersection**: measure(joint intervals clipped to [first recorded window_start, window_start+requested]) / requested; diagnostic anchor, actual attempt-window origin unavailable
- **conditional**: joint valid time / union of positive <=max_gap clock intervals ignoring values; value completeness conditional on admissible geometry, not availability; None if denominator=0
- **excluded_gap**: entire positive interval if delta > max_gap, including its first max_gap seconds; not only the excess
- **loss_partition**: per series: included + finite-value long gaps + invalid-current-value spans + unobserved window boundaries = window duration; invalid value takes precedence over gap for this partition
- **min_overstatement**: min(separate durations) - exact joint duration; upper bound on simultaneous support
- **counterfactual**: gap sensitivity only; no evidence of channel freshness inside a held interval; no qualified policy
- **quantiles**: nearest rank p25/p75/p95; arithmetic median; no rounding before comparisons
- **identical_snapshot**: consecutive equal (spread,bid_depth,ask_depth,mid) values; does not prove equal feed update identity

SHA-256 input verificato: `7cfe7181f7301f94f786ae22599cfad5e17c931e623abcbabb95553cb4688489`.
