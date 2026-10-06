# Pair Selector Run 1 exclusion audit v1

Gate application: **PASS**.
Economic assumptions: **NOT_FULLY_VALIDATED**. No selector-rejected pair is promoted.

## Evidence

| Artifact | SHA-256 | Path |
| --- | --- | --- |
| pair_selection.json | 85b6029f62ca0bd29de44de5be8fcdf03679f7234e8da4e007238996e4164649 | C:\Users\flavi\Documents\Python\Progetti\trading_bot\research\outputs\pair_selection_v1\run1_utf8_20261006_083823\pair_selection.json |
| selector_config.json | 33404eecbb6a734f4c4f74865f5e2fccab8aa89af25781be899dfb97f14f6305 | C:\Users\flavi\Documents\Python\Progetti\trading_bot\research\outputs\pair_selection_v1\run1_utf8_20261006_083823\selector_config.json |
| selection_criteria.txt | 1fac69b57cba59ca65b57b2868449566cfdee2ec5d63202f26e0005bd0fa7772 | C:\Users\flavi\Documents\Python\Progetti\trading_bot\research\outputs\pair_selection_v1\run1_utf8_20261006_083823\selection_criteria.txt |
| exit_code.txt | 13bf7b3039c63bf5a50491fa3cfd8eb4e699d1ba1436315aef9cbe5711530354 | C:\Users\flavi\Documents\Python\Progetti\trading_bot\research\outputs\pair_selection_v1\run1_utf8_20261006_083823\exit_code.txt |
| terminal.log | 53952c123aea362cdd93a43fc6551e6927eab6cfc0b885682dcadbde38a8d920 | C:\Users\flavi\Documents\Python\Progetti\trading_bot\research\outputs\pair_selection_v1\run1_utf8_20261006_083823\terminal.log |

Recorded Run HEAD: `768f9cc8d19cfc6510d934d295111833a8d69f02`. Evidence preserved: True.

## Independent hard gates

| Symbol | Gate | Observed | Threshold | Rule | Expected | Actual | Match |
| --- | --- | --- | --- | --- | --- | --- | --- |
| AIN/USDT | window_duration | 911.3340001106262 | 600.0 | min | PASS | PASS | MATCH |
| AIN/USDT | coverage_ratio | 1.0 | 0.6 | min | PASS | PASS | MATCH |
| AIN/USDT | spread_mean_bps | 40.37248414261999 | 5.0 | min | PASS | PASS | MATCH |
| AIN/USDT | spread_persistence_ratio | 1.0 | 0.8 | min | PASS | PASS | MATCH |
| AIN/USDT | two_sided_depth_persistence | 0.7177127160543157 | 0.8 | min | FAIL | FAIL | MATCH |
| AIN/USDT | volatility_to_spread_ratio | 0.1573987371897865 | 1000000.0 | max | PASS | PASS | MATCH |
| AIN/USDT | post_fill_move_sample_count | 4 | 5 | min | FAIL | FAIL | MATCH |
| ZANO/USDT | window_duration | 911.3340001106262 | 600.0 | min | PASS | PASS | MATCH |
| ZANO/USDT | coverage_ratio | 1.0 | 0.6 | min | PASS | PASS | MATCH |
| ZANO/USDT | spread_mean_bps | 28.416579470619027 | 5.0 | min | PASS | PASS | MATCH |
| ZANO/USDT | spread_persistence_ratio | 1.0 | 0.8 | min | PASS | PASS | MATCH |
| ZANO/USDT | two_sided_depth_persistence | 0.0 | 0.8 | min | FAIL | FAIL | MATCH |
| ZANO/USDT | volatility_to_spread_ratio | 0.0 | 1000000.0 | max | PASS | PASS | MATCH |
| ZANO/USDT | post_fill_move_sample_count | 23 | 5 | min | PASS | PASS | MATCH |
| RUNE/USDT | window_duration | 911.3340001106262 | 600.0 | min | PASS | PASS | MATCH |
| RUNE/USDT | coverage_ratio | 0.868197608780849 | 0.6 | min | PASS | PASS | MATCH |
| RUNE/USDT | spread_mean_bps | 23.449426152318303 | 5.0 | min | PASS | PASS | MATCH |
| RUNE/USDT | spread_persistence_ratio | 1.0 | 0.8 | min | PASS | PASS | MATCH |
| RUNE/USDT | two_sided_depth_persistence | 0.02749305444578037 | 0.8 | min | FAIL | FAIL | MATCH |
| RUNE/USDT | volatility_to_spread_ratio | 0.062347588232013564 | 1000000.0 | max | PASS | PASS | MATCH |
| RUNE/USDT | post_fill_move_sample_count | 2 | 5 | min | FAIL | FAIL | MATCH |
| FOXSY/USDT | window_duration | 911.3340001106262 | 600.0 | min | PASS | PASS | MATCH |
| FOXSY/USDT | coverage_ratio | 1.0 | 0.6 | min | PASS | PASS | MATCH |
| FOXSY/USDT | spread_mean_bps | 20.65244463809073 | 5.0 | min | PASS | PASS | MATCH |
| FOXSY/USDT | spread_persistence_ratio | 0.9866799667056912 | 0.8 | min | PASS | PASS | MATCH |
| FOXSY/USDT | two_sided_depth_persistence | 0.0 | 0.8 | min | FAIL | FAIL | MATCH |
| FOXSY/USDT | volatility_to_spread_ratio | 0.575948813119126 | 1000000.0 | max | PASS | PASS | MATCH |
| FOXSY/USDT | post_fill_move_sample_count | 328 | 5 | min | PASS | PASS | MATCH |

## Depth causal chain

Budget -> observed notional -> participation -> required depth -> side persistence -> minimum side -> configured hard gate.

| Symbol | Required USDT | Bid p25 | Bid p50 | Ask p25 | Ask p50 | Bid persistence | Ask persistence | Minimum |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AIN/USDT | 1000.0 | 986.5097150999999 | 2999.8891666 | 915.7779598000001 | 1284.3351198 | 0.7486442945673566 | 0.7177127160543157 | 0.7177127160543157 |
| ZANO/USDT | 1000.0 | 239.21316000000002 | 247.0707 | 429.38327000000004 | 429.39419 | 0.0 | 0.0 | 0.0 |
| RUNE/USDT | 1000.0 | 530.978627 | 618.7044209999999 | 1245.716002 | 1417.8432329999998 | 0.02749305444578037 | 0.9750346936114529 | 0.02749305444578037 |
| FOXSY/USDT | 1000.0 | 287.08360125700005 | 437.313765338 | 40.167119232999994 | 684.2490339320001 | 0.0 | 0.34460472378371204 | 0.0 |

## Post-fill count at configured horizon

| Symbol | Horizon | BID | ASK | Minimum | Threshold |
| --- | --- | --- | --- | --- | --- |
| AIN/USDT | 1.0 | 40 | 4 | 4 | 5 |
| ZANO/USDT | 1.0 | 23 | 25 | 23 | 5 |
| RUNE/USDT | 1.0 | 18 | 2 | 2 | 5 |
| FOXSY/USDT | 1.0 | 328 | 371 | 328 | 5 |

## Manual frozen protocol (separate from selector)

| Symbol | Manual classification | Reasons; known failures remain visible |
| --- | --- | --- |
| AIN/USDT | NOT_EVALUABLE | [{"name": "sample_sufficiency_1s", "observed": {"markout_profile": {"ASK": 4, "BID": 40}, "post_fill_move_profile": {"ASK": 4, "BID": 40}}, "rule": "min_both_sides", "status": "NOT_EVALUABLE", "threshold": 10}, {"name": "post_fill_median_5s", "observed": -44.80441151128663, "rule": "min", "status": "FAIL", "threshold": -10.337698139214512}, {"name": "negative_ratio_5s", "observed": 0.8, "rule": "max", "status": "FAIL", "threshold": 0.5}] |
| ZANO/USDT | PASS | [] |
| RUNE/USDT | NOT_EVALUABLE | [{"name": "negative_ratio_1s", "observed": 1.0, "rule": "max", "status": "FAIL", "threshold": 0.5}, {"name": "sample_sufficiency_1s", "observed": {"markout_profile": {"ASK": 2, "BID": 18}, "post_fill_move_profile": {"ASK": 2, "BID": 18}}, "rule": "min_both_sides", "status": "NOT_EVALUABLE", "threshold": 10}, {"name": "negative_ratio_5s", "observed": 1.0, "rule": "max", "status": "FAIL", "threshold": 0.5}, {"name": "sample_sufficiency_5s", "observed": {"markout_profile": {"ASK": 5, "BID": 17}, "post_fill_move_profile": {"ASK": 5, "BID": 17}}, "rule": "min_both_sides", "status": "NOT_EVALUABLE", "threshold": 10}] |
| FOXSY/USDT | FAIL | [{"name": "negative_ratio_1s", "observed": 0.6036585365853658, "rule": "max", "status": "FAIL", "threshold": 0.5}, {"name": "negative_ratio_5s", "observed": 0.6595744680851063, "rule": "max", "status": "FAIL", "threshold": 0.5}] |

### AIN/USDT

1s: weaker median=0.0, floor=-10.337698139214512; worst negative ratio=0.475 <=0.5; counts={"markout_profile": {"ASK": 4, "BID": 40}, "post_fill_move_profile": {"ASK": 4, "BID": 40}} (>=10 each).

5s: weaker median=-44.80441151128663, floor=-10.337698139214512; worst negative ratio=0.8 <=0.5; counts={"markout_profile": {"ASK": 10, "BID": 46}, "post_fill_move_profile": {"ASK": 10, "BID": 46}} (>=10 each).

### ZANO/USDT

1s: weaker median=0.0, floor=-7.537214999057855; worst negative ratio=0.043478260869565216 <=0.5; counts={"markout_profile": {"ASK": 25, "BID": 23}, "post_fill_move_profile": {"ASK": 25, "BID": 23}} (>=10 each).

5s: weaker median=0.0, floor=-7.537214999057855; worst negative ratio=0.09090909090909091 <=0.5; counts={"markout_profile": {"ASK": 22, "BID": 19}, "post_fill_move_profile": {"ASK": 22, "BID": 19}} (>=10 each).

### RUNE/USDT

1s: weaker median=-1.3029315960910617, floor=-5.864720448325374; worst negative ratio=1.0 <=0.5; counts={"markout_profile": {"ASK": 2, "BID": 18}, "post_fill_move_profile": {"ASK": 2, "BID": 18}} (>=10 each).

5s: weaker median=-1.9541427826991078, floor=-5.864720448325374; worst negative ratio=1.0 <=0.5; counts={"markout_profile": {"ASK": 5, "BID": 17}, "post_fill_move_profile": {"ASK": 5, "BID": 17}} (>=10 each).

### FOXSY/USDT

1s: weaker median=-1.2376018815404974, floor=-4.866481445433349; worst negative ratio=0.6036585365853658 <=0.5; counts={"markout_profile": {"ASK": 371, "BID": 328}, "post_fill_move_profile": {"ASK": 371, "BID": 328}} (>=10 each).

5s: weaker median=-2.121490700798763, floor=-4.866481445433349; worst negative ratio=0.6595744680851063 <=0.5; counts={"markout_profile": {"ASK": 355, "BID": 329}, "post_fill_move_profile": {"ASK": 355, "BID": 329}} (>=10 each).

## Observation and freshness

| Symbol | Status | Attempts | Recorded | Not ready | Not fresh | Coverage | Count fraction |
| --- | --- | --- | --- | --- | --- | --- | --- |
| AIN/USDT | SELECTOR_REJECTED | 1800 | 1800 | 0 | 0 | 1.0 | 1.0 |
| ZANO/USDT | SELECTOR_REJECTED | 1800 | 1800 | 0 | 0 | 1.0 | 1.0 |
| RUNE/USDT | SELECTOR_REJECTED | 1800 | 1608 | 0 | 192 | 0.868197608780849 | 0.8933333333333333 |
| FOXSY/USDT | SELECTOR_REJECTED | 1800 | 1800 | 0 | 0 | 1.0 | 1.0 |

UPC/USDT: **NOT_OBSERVABLE_UNDER_CURRENT_OBSERVER_CONTRACT**, not rejected by selector; lifecycle={"coverage_ratio": null, "profile_construction_failure_reason": "warm-up failed", "profile_construction_status": "NOT_ATTEMPTED", "profile_returned": false, "recorded_samples": 0, "runtime_stream_failure_reason": null, "sample_attempts": 0, "skipped_not_fresh": 0, "skipped_not_ready": 0, "skipped_record_rejected": 0, "status": "WARMUP_FAILED", "warmup_attempts": 60, "warmup_failure_reason": "not ready and fresh within warm-up attempts", "warmup_last_fresh": false, "warmup_last_ready": false, "warmup_status": "FAILED"}.

{"flow": "flow_updated refreshed every 0.1s even without trades; last trade receive time is a readiness requirement, not the flow freshness clock", "formula": "consumable validated book AND 0<=now-ticker_received<=max_ticker_age AND 0<=now-depth_received<=max_depth_age AND 0<=now-flow_updated<=max_flow_age; all clocks present", "quiet_market": "ticker/book silence can exceed 2000ms without proving corrupt data; exact failing channel in RUNE/UPC unavailable", "readiness": "consumable book plus non-None quote, depth, flow volumes and ticker/depth/trade timestamps/receive clocks; a trade is needed for initial readiness"}

## Parameter provenance

| Parameter | Value | Class | Source | Changes selection semantics | Effect |
| --- | --- | --- | --- | --- | --- |
| min_window_duration | 600.0 | USER_FROZEN_RUN1 | selector_config.json; recorded configuration.selector_config.contents | True | explicit user-frozen hard-gate threshold/horizon; not economic validation |
| min_coverage_ratio | 0.6 | USER_FROZEN_RUN1 | selector_config.json; recorded configuration.selector_config.contents | True | explicit user-frozen hard-gate threshold/horizon; not economic validation |
| min_spread_mean_bps | 5.0 | USER_FROZEN_RUN1 | selector_config.json; recorded configuration.selector_config.contents | True | explicit user-frozen hard-gate threshold/horizon; not economic validation |
| min_spread_persistence_ratio | 0.8 | USER_FROZEN_RUN1 | selector_config.json; recorded configuration.selector_config.contents | True | explicit user-frozen hard-gate threshold/horizon; not economic validation |
| min_two_sided_depth_persistence | 0.8 | USER_FROZEN_RUN1 | selector_config.json; recorded configuration.selector_config.contents | True | explicit user-frozen hard-gate threshold/horizon; not economic validation |
| max_volatility_to_spread_ratio | 1000000.0 | USER_FROZEN_RUN1 | selector_config.json; recorded configuration.selector_config.contents | True | explicit user-frozen hard-gate threshold/horizon; not economic validation |
| markout_horizon_seconds | 1.0 | USER_FROZEN_RUN1 | selector_config.json; recorded configuration.selector_config.contents | True | explicit user-frozen hard-gate threshold/horizon; not economic validation |
| min_markout_samples_per_side | 5 | USER_FROZEN_RUN1 | selector_config.json; recorded configuration.selector_config.contents | True | explicit user-frozen hard-gate threshold/horizon; not economic validation |
| prescreen_count | 10 | USER_FROZEN_RUN1 | CLI --prescreen-count; configuration.prescreen | True | frozen screening input/cohort/budget |
| live_candidate_count | 5 | USER_FROZEN_RUN1 | CLI --live-candidate-count; configuration.prescreen | True | frozen screening input/cohort/budget |
| budget | 10.0 | USER_FROZEN_RUN1 | CLI --budget; configuration.prescreen | True | frozen screening input/cohort/budget |
| min_quote_volume | 500000.0 | USER_FROZEN_RUN1 | CLI --min-quote-volume; configuration.prescreen | True | frozen screening input/cohort/budget |
| min_spread_bps | 5.0 | USER_FROZEN_RUN1 | CLI --min-spread-bps; configuration.prescreen | True | frozen screening input/cohort/budget |
| max_spread_bps | 50.0 | USER_FROZEN_RUN1 | CLI --max-spread-bps; configuration.prescreen | True | frozen screening input/cohort/budget |
| requested_duration_seconds | 900.0 | USER_FROZEN_RUN1 | Run 1 CLI; configuration | True | frozen observation sampling/window input |
| sample_interval_seconds | 0.5 | USER_FROZEN_RUN1 | Run 1 CLI; configuration | True | frozen observation sampling/window input |
| max_warmup_attempts | 60 | INHERITED_EXPLORATORY | research/run_pair_selection.py: observation_parameters; earlier test_live_multi_profile.py | True | inherited profile availability/metric construction; no economic validation established |
| max_ticker_age_ms | 2000 | INHERITED_EXPLORATORY | research/run_pair_selection.py: observation_parameters; earlier test_live_multi_profile.py | True | inherited profile availability/metric construction; no economic validation established |
| max_depth_age_ms | 2000 | INHERITED_EXPLORATORY | research/run_pair_selection.py: observation_parameters; earlier test_live_multi_profile.py | True | inherited profile availability/metric construction; no economic validation established |
| max_flow_age_ms | 2000 | INHERITED_EXPLORATORY | research/run_pair_selection.py: observation_parameters; earlier test_live_multi_profile.py | True | inherited profile availability/metric construction; no economic validation established |
| volatility_horizon_seconds | 1.0 | INHERITED_EXPLORATORY | research/run_pair_selection.py: observation_parameters; earlier test_live_multi_profile.py | True | inherited profile availability/metric construction; no economic validation established |
| volatility_window_size | 5 | INHERITED_EXPLORATORY | research/run_pair_selection.py: observation_parameters; earlier test_live_multi_profile.py | True | inherited profile availability/metric construction; no economic validation established |
| max_return_lag_seconds | 0.25 | INHERITED_EXPLORATORY | research/run_pair_selection.py: observation_parameters; earlier test_live_multi_profile.py | True | inherited profile availability/metric construction; no economic validation established |
| spread_threshold_bps | 1.0 | INHERITED_EXPLORATORY | research/run_pair_selection.py: observation_parameters; earlier test_live_multi_profile.py | True | spread persistence measures time >=1 bps, independently of mean >=5 and manual p25 >=5 |
| max_depth_participation_ratio | 0.01 | INHERITED_EXPLORATORY | research/run_pair_selection.py: observation_parameters; earlier test_live_multi_profile.py | True | inherited profile availability/metric construction; no economic validation established |
| volatility_thresholds_bps | [0.5, 1.0, 2.0] | INHERITED_EXPLORATORY | research/run_pair_selection.py: observation_parameters; earlier test_live_multi_profile.py | True | inherited profile availability/metric construction; no economic validation established |
| max_gap_seconds | 1.0 | INHERITED_EXPLORATORY | research/run_pair_selection.py: observation_parameters; earlier test_live_multi_profile.py | True | inherited profile availability/metric construction; no economic validation established |
| markout_horizons | [1.0, 5.0] | INHERITED_EXPLORATORY | research/run_pair_selection.py: observation_parameters; earlier test_live_multi_profile.py | True | inherited profile availability/metric construction; no economic validation established |
| markout_max_lag_seconds | 0.25 | INHERITED_EXPLORATORY | research/run_pair_selection.py: observation_parameters; earlier test_live_multi_profile.py | True | inherited profile availability/metric construction; no economic validation established |
| depth_distance_percentage | 0.5 | INHERITED_EXPLORATORY | mexc_client.py: calculate_depth default | True | depth is within 0.5% (50 bps) of each side's best price, not whole deep snapshot |
| entry_mid_max_age_ms | 250 | INHERITED_EXPLORATORY | mexc_client.py: ENTRY_MID_MAX_AGE_MS, find_pre_trade_mid | True | unavailable pre-trade entry mid removes post-fill samples |
| entry_mid_ticker_history_size | 1000 | INHERITED_EXPLORATORY | mexc_client.py: ENTRY_MID_TICKER_HISTORY_SIZE | True | bounded history can affect anchor availability |
| trade_window_ms | 5000 | INHERITED_EXPLORATORY | mexc_client.py: TRADE_WINDOW_MS | True | flow readiness/diagnostic construction |
| flow_update_interval_seconds | 0.1 | INHERITED_EXPLORATORY | mexc_client.py: flow_loop | True | local flow freshness is refreshed even without new trades |
| prescreen_order | spread DESC, volume DESC, symbol ASC | USER_FROZEN_RUN1 | market_universe_updated.py: prescreen_market_making_candidates | True | cohort selection mechanism kept unchanged; explicitly frozen in user task |
| ranking_categories_and_directions | {"depth": {"ask_depth_p25": "higher", "ask_depth_p50": "higher", "bid_depth_p25": "higher", "bid_depth_p50": "higher"}, "post_fill_move": {"post_fill_move_weaker_median_bps": "higher", "post_fill_move_worst_negative_ratio": "lower"}, "replenishment": {"two_sided_replenishment_ratio": "higher"}, "spread": {"spread_p25_bps": "higher", "spread_p50_bps": "higher", "spread_p75_bps": "higher", "spread_p90_bps": "higher"}, "volatility": {"volatility_to_spread_ratio": "lower"}} | INHERITED_EXPLORATORY | pair_selector.py: RANKING_CATEGORIES | True | feature membership determines rankability; directions affect relative ranking |
| ranking_category_weights | equal category means; equal feature means within each category | INHERITED_EXPLORATORY | pair_selector.py: category_scores, build_final_scores | True | relative score construction; no economic calibration established |
| fill_proxy_source | observed taker trades, opposite maker side; local receive-time anchor | INHERITED_EXPLORATORY | market_observer.py: consume_trade_events | True | research proxies, not executed maker fills or queue/fill probabilities; supplies post-fill sample counts and metrics |
| adapter | ValidatedMexc | VALIDATED_INFRASTRUCTURE | validated_mexc.py/book_integrity.py; docs/MEXC_BOOK_DATA_ADOPTION_V1_ACCEPTANCE.md | False | market-data correctness mechanism; changing it may affect availability, not validate economic thresholds; adoption scope remains bounded |
| book_policy | FAIL_STOP | VALIDATED_INFRASTRUCTURE | validated_mexc.py/book_integrity.py; docs/MEXC_BOOK_DATA_ADOPTION_V1_ACCEPTANCE.md | False | market-data correctness mechanism; changing it may affect availability, not validate economic thresholds; adoption scope remains bounded |
| transport_policy | FAIL_STOP | VALIDATED_INFRASTRUCTURE | validated_mexc.py/book_integrity.py; docs/MEXC_BOOK_DATA_ADOPTION_V1_ACCEPTANCE.md | False | market-data correctness mechanism; changing it may affect availability, not validate economic thresholds; adoption scope remains bounded |
| public_spot_scope | PUBLIC MEXC SPOT ONLY | VALIDATED_INFRASTRUCTURE | validated_mexc.py/book_integrity.py; docs/MEXC_BOOK_DATA_ADOPTION_V1_ACCEPTANCE.md | False | market-data correctness mechanism; changing it may affect availability, not validate economic thresholds; adoption scope remains bounded |
| source_pins | {"client": "338bba38c5f506be26dc68b056408147f7aa40e72c0cd800038e7edb020c9e5c", "exchange": "a65c5c2fd4091a28317da3c7608af6731f6d60c8901a90f68405f6582875e49a", "mexc": "f49a33f43b7e1eeb18f9ae21af30460aa8870cb0a9715759e6fbd1349edb27a4"} | VALIDATED_INFRASTRUCTURE | validated_mexc.py/book_integrity.py; docs/MEXC_BOOK_DATA_ADOPTION_V1_ACCEPTANCE.md | False | market-data correctness mechanism; changing it may affect availability, not validate economic thresholds; adoption scope remains bounded |
| bootstrap_depth | 2000 | VALIDATED_INFRASTRUCTURE | validated_mexc.py/book_integrity.py; docs/MEXC_BOOK_DATA_ADOPTION_V1_ACCEPTANCE.md | False | market-data correctness mechanism; changing it may affect availability, not validate economic thresholds; adoption scope remains bounded |
| book_consumability | ACTIVE validated book required | VALIDATED_INFRASTRUCTURE | validated_mexc.py/book_integrity.py; docs/MEXC_BOOK_DATA_ADOPTION_V1_ACCEPTANCE.md | False | market-data correctness mechanism; changing it may affect availability, not validate economic thresholds; adoption scope remains bounded |
| derived_sample_attempts | 1800 | DERIVED | ceil(duration / interval) | True | derived nominal attempts, not measured wall-time deadline |
| order_notional | 10.0 | DERIVED | observation_parameters: CLI budget | True | research notional equals frozen budget; no executed order |
| required_depth | {"AIN/USDT": 1000.0, "FOXSY/USDT": 1000.0, "RUNE/USDT": 1000.0, "ZANO/USDT": 1000.0} | DERIVED | pair_selector.py: order_notional / max_depth_participation_ratio | True | computed data; recomputation checked where aggregates suffice |
| window_duration | {"AIN/USDT": 911.3340001106262, "FOXSY/USDT": 911.3340001106262, "RUNE/USDT": 911.3340001106262, "ZANO/USDT": 911.3340001106262} | DERIVED | pair_selector.py: window_end - window_start | True | computed data; recomputation checked where aggregates suffice |
| coverage_ratio | {"AIN/USDT": 1.0, "FOXSY/USDT": 1.0, "RUNE/USDT": 0.868197608780849, "ZANO/USDT": 1.0} | DERIVED | pair_selector.py: valid_observation_time / window_duration; duration-weighted, not sample-count fraction | True | computed data; recomputation checked where aggregates suffice |
| two_sided_depth_persistence | {"AIN/USDT": 0.7177127160543157, "FOXSY/USDT": 0.0, "RUNE/USDT": 0.02749305444578037, "ZANO/USDT": 0.0} | DERIVED | pair_selector.py: min(BID persistence, ASK persistence); both finite | True | computed data; recomputation checked where aggregates suffice |
| volatility_to_spread_ratio | {"AIN/USDT": 0.1573987371897865, "FOXSY/USDT": 0.575948813119126, "RUNE/USDT": 0.062347588232013564, "ZANO/USDT": 0.0} | DERIVED | pair_selector.py: sigma_q90_bps / spread_p50_bps; safe_ratio | True | computed data; recomputation checked where aggregates suffice |
| post_fill_move_min_sample_count | {"AIN/USDT": 4, "FOXSY/USDT": 328, "RUNE/USDT": 2, "ZANO/USDT": 23} | DERIVED | pair_selector.py: min(BID count, ASK count) at configured post-fill horizon | True | uses post_fill_move_profile, not gross markout medians/counts from another horizon |

## Code findings

- All hard gates evaluated before ranking; ineligible pairs remain visible and unranked.
- Two-sided depth and post-fill count use the weaker/minimum side; worst negative ratio uses maximum.
- Mean spread selector gate and percentile manual floor are separate intentional recorded contracts.
- Persistence threshold is observer 1 bps, not frozen mean/p25 5 bps.
- Missing/nonfinite metrics remain unavailable, never implicitly zero; actual Run 1 nonfinite export list is empty.
- Depth is quote-notional within 50 bps per side; required 1000 USDT is derived from budget10 / participation0.01.
- Post-fill uses maker BID for taker sell and maker ASK for taker buy; unavailable pre-trade entry mid skips post-fill samples.
- Trade proxies are drained before market-sample freshness filtering; they are separate from recorded market states. Post-fill statistics require entry-mid availability and a valid future-mid horizon match.
- Each horizon is matched independently; 5s count exceeding 1s count is not evidence of an error.
- Existing observer can skip no-sample/return/volatility profiles or propagate build exceptions; lifecycle diagnostics keep requested symbols visible.

## Scope limits

- No raw market/ticker snapshots, time-series depth/spread samples, trades or per-channel age traces were saved in this artifact. Cannot independently recalculate upstream universe gates, raw percentiles/persistences/fill-side assignment or individual freshness decisions.
- Coverage/depth aggregation/volatility ratio and gate application can be recomputed from saved aggregates; full raw-data correctness is not established by this audit.
- UPC last ready=false/fresh=false proves failure under the contract, not its underlying cause; RUNE's 192 skips cannot be assigned to a specific clock.
- Infrastructure adoption validation is bounded and separate from economic threshold validation; no live session or strategy tuning.
