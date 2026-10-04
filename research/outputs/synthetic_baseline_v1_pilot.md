# Synthetic Baseline v1 pilot

**SYNTHETIC BASELINE v1 PILOT: PASS**

Evidence: **SYNTHETIC_STRESS**. This is not live or historical-replay economic evidence and does not establish MEXC edge.

Baseline: `SYNTHETIC_BASELINE_V1`. Source parent commit: `6d453f110604e5d40ba6ca39ed2f77e34904d224`.
The exact implementation SHA256 snapshot (LF-normalized) is in the companion JSON; baseline settings were frozen before pilot results were inspected.
Python 3.14.7; elapsed 156.390 seconds.

Episodes: 18; successful: 18; failed: 0; interpretable: 18; successful but uninterpretable: 0.
Matrix: regimes CALM, CHOPPY, TREND_UP, TREND_DOWN, HIGH_VOL, TOXIC_FLOW; seeds (41, 42, 43); 2000 cycles each; 36000 requested cycles.

## Fixed configuration

Maker fee zero is a research hypothesis. The 5/10 ms latency reference is synthetic and unmeasured. No economic parameters were tuned from this pilot.

```json
{
  "baseline_id": "SYNTHETIC_BASELINE_V1",
  "evidence_kind": "SYNTHETIC_STRESS",
  "runtime_config": {
    "initial_accounting_state": {
      "symbol": "SYNTH/USDT",
      "base_quantity": "5",
      "quote_quantity": "500",
      "average_cost": "100",
      "realized_pnl": "0",
      "fees_paid_quote": "0"
    },
    "fee_schedule": {
      "maker_rate": "0",
      "taker_rate": "0.001"
    },
    "quote_config": {
      "num_levels": 1,
      "bid_k": 1.0,
      "ask_k": 1.0,
      "bid_step": 0.5,
      "ask_step": 0.5,
      "bid_target_notional": 20.0,
      "ask_target_notional": 20.0,
      "bid_size_decay": 1.0,
      "ask_size_decay": 1.0,
      "min_spread_bps": 2.0
    },
    "instrument_constraints": {
      "tick_size": 0.01,
      "minimum_order_notional": 0.0
    },
    "execution_constraints": {
      "quote_constraints": {
        "tick_size": 0.01,
        "minimum_order_notional": 0.0
      },
      "amount_step": 0.1,
      "minimum_amount": 0.1
    },
    "inventory_config": {
      "target_base_ratio": 0.5,
      "k_skew_strength": 0.2,
      "min_base_ratio": 0.2,
      "max_base_ratio": 0.8
    },
    "latency_config": {
      "place_arrival_ms": 5,
      "place_ack_ms": 10,
      "cancel_arrival_ms": 5,
      "cancel_effective_ms": 10
    },
    "max_book_age_ms": 1000,
    "volatility_config": null,
    "sizing_config": null
  },
  "quality_policy": {
    "max_snapshot_age_ms": 0,
    "minimum_markout_coverage": 0.8
  },
  "analytics_config": {
    "horizons_ms": [
      100,
      500,
      1000,
      5000
    ],
    "max_lag_ms": 250,
    "max_entry_age_ms": 250
  },
  "scenario_template": {
    "symbol": "SYNTH/USDT",
    "regime": "CALM",
    "seed": 41,
    "step_count": 2000,
    "initial_exchange_ms": 1000000,
    "decision_interval_ms": 100,
    "reference_price": 100.0,
    "tick_size": 0.01,
    "baseline_spread_ticks": 6,
    "book_levels": 8,
    "displayed_quantity": 0.2,
    "trade_intensity": 2.0,
    "trade_quantity": 1.0
  },
  "pilot_seeds": [
    41,
    42,
    43
  ],
  "pilot_regimes": [
    "CALM",
    "CHOPPY",
    "TREND_UP",
    "TREND_DOWN",
    "HIGH_VOL",
    "TOXIC_FLOW"
  ]
}
```

## Raw run evidence

Monetary values are exact Decimal strings; displayed ratios are rounded to six places here, with the full values in JSON. Realized P&L excludes a fresh market mark of unsold inventory and must be read with inventory exposure.

| Regime | Seed | Success | Interpretable | Steps | Orders | Fills | Order ratio | Quantity ratio | Realized P&L | Fees | Max inventory fraction | Reconciled | Seconds |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CALM | 41 | True | True | 2000 | 2058 | 980 | 0.476190 | 0.474653 | 5.354104106949956092798417007 | 0.000 | 0.5792573772015660467315221379 | True | 18.689316 |
| CALM | 42 | True | True | 2000 | 2047 | 988 | 0.482658 | 0.482034 | 5.390045637185802726211274710 | 0.000 | 0.5574929015876308606158041028 | True | 7.017516 |
| CALM | 43 | True | True | 2000 | 2035 | 992 | 0.487469 | 0.483660 | 3.946061513161658722850580496 | 0.000 | 0.5587853221773686636588397983 | True | 6.912923 |
| CHOPPY | 41 | True | True | 2000 | 1689 | 951 | 0.563055 | 0.528286 | 3.737590791730976538041822266 | 0.000 | 0.5481274095100646257011749040 | True | 5.808544 |
| CHOPPY | 42 | True | True | 2000 | 1680 | 937 | 0.557738 | 0.523889 | 3.678917448166939556796506747 | 0.000 | 0.5486623611634834274039890746 | True | 5.820269 |
| CHOPPY | 43 | True | True | 2000 | 1715 | 934 | 0.544606 | 0.510238 | 3.665387193571663133057916565 | 0.000 | 0.5582905144447701139112038937 | True | 6.005201 |
| TREND_UP | 41 | True | True | 2000 | 2055 | 1027 | 0.499757 | 0.499271 | 90.73363755638905941847620623 | 0.000 | 0.5108170606372045220966084275 | True | 8.973385 |
| TREND_UP | 42 | True | True | 2000 | 2071 | 1037 | 0.500724 | 0.500241 | 89.51245632982457543371255204 | 0.000 | 0.5199968800187198876806739160 | True | 8.648482 |
| TREND_UP | 43 | True | True | 2000 | 2058 | 1009 | 0.490282 | 0.490053 | 89.17355387886083512663920283 | 0.000 | 0.5105674542976885300696783483 | True | 8.708948 |
| TREND_DOWN | 41 | True | True | 2000 | 2063 | 1034 | 0.501212 | 0.501212 | -93.91557650328046791625409867 | 0.000 | 0.5905939614333246750034014868 | True | 8.732179 |
| TREND_DOWN | 42 | True | True | 2000 | 2075 | 1038 | 0.500241 | 0.500482 | -95.66964626599774933066075893 | 0.000 | 0.5853616589137129004782808098 | True | 8.734495 |
| TREND_DOWN | 43 | True | True | 2000 | 2051 | 1034 | 0.504144 | 0.504025 | -94.63614396568201782660909529 | 0.000 | 0.6266110910845225169608416636 | True | 8.825699 |
| HIGH_VOL | 41 | True | True | 2000 | 2278 | 938 | 0.411765 | 0.409496 | 13.86314480837844309717577842 | 0.000 | 0.5561363572492482365174381025 | True | 8.370025 |
| HIGH_VOL | 42 | True | True | 2000 | 2278 | 937 | 0.411326 | 0.412788 | -0.191096640704999690917923285 | 0.000 | 0.5578701436785629345681948544 | True | 8.326663 |
| HIGH_VOL | 43 | True | True | 2000 | 2285 | 968 | 0.423632 | 0.423289 | 13.83733343535405255384970182 | 0.000 | 0.5493592916460430072045317054 | True | 9.512868 |
| TOXIC_FLOW | 41 | True | True | 2000 | 2289 | 868 | 0.379205 | 0.379348 | -5.89797092739698545887177373 | 0.000 | 0.6536058558626767494753164001 | True | 9.075305 |
| TOXIC_FLOW | 42 | True | True | 2000 | 2319 | 910 | 0.392411 | 0.392783 | 3.395266695128777496526954597 | 0.000 | 0.5697525046671749035050333455 | True | 8.981845 |
| TOXIC_FLOW | 43 | True | True | 2000 | 2306 | 883 | 0.382914 | 0.384837 | 6.501554282928121361590733852 | 0.000 | 0.5894436313619809758724730765 | True | 9.195303 |

Quality/integrity issues (every seed retained):

- CALM seed 41: none; failure=none
- CALM seed 42: none; failure=none
- CALM seed 43: none; failure=none
- CHOPPY seed 41: none; failure=none
- CHOPPY seed 42: none; failure=none
- CHOPPY seed 43: none; failure=none
- TREND_UP seed 41: none; failure=none
- TREND_UP seed 42: none; failure=none
- TREND_UP seed 43: none; failure=none
- TREND_DOWN seed 41: none; failure=none
- TREND_DOWN seed 42: none; failure=none
- TREND_DOWN seed 43: none; failure=none
- HIGH_VOL seed 41: none; failure=none
- HIGH_VOL seed 42: none; failure=none
- HIGH_VOL seed 43: none; failure=none
- TOXIC_FLOW seed 41: none; failure=none
- TOXIC_FLOW seed 42: none; failure=none
- TOXIC_FLOW seed 43: none; failure=none

## Across-seed scalar summaries

Each cell is minimum / median / maximum of run-level values; these are descriptive comparisons, not statistical significance.

| Regime | Fills | Order ratio | Quantity ratio | Realized P&L | Max inventory fraction | Final inventory fraction |
| --- | --- | --- | --- | --- | --- | --- |
| CALM | 980 / 988 / 992 | 0.476190 / 0.482658 / 0.487469 | 0.474653 / 0.482034 / 0.483660 | 3.946061513161658722850580496 / 5.354104106949956092798417007 / 5.390045637185802726211274710 | 0.5574929015876308606158041028 / 0.5587853221773686636588397983 / 0.5792573772015660467315221379 | 0.4990449329660458232996520329 / 0.4992349670275262740856140993 / 0.5074276343578403359256590553 |
| CHOPPY | 934 / 937 / 951 | 0.544606 / 0.557738 / 0.563055 | 0.510238 / 0.523889 / 0.528286 | 3.665387193571663133057916565 / 3.678917448166939556796506747 / 3.737590791730976538041822266 | 0.5481274095100646257011749040 / 0.5486623611634834274039890746 / 0.5582905144447701139112038937 | 0.5179819423525942926358905703 / 0.5180087742716995867883854463 / 0.5180180628913775893431730200 |
| TREND_UP | 1009 / 1027 / 1037 | 0.490282 / 0.499757 / 0.500724 | 0.490053 / 0.499271 / 0.500241 | 89.17355387886083512663920283 / 89.51245632982457543371255204 / 90.73363755638905941847620623 | 0.5105674542976885300696783483 / 0.5108170606372045220966084275 / 0.5199968800187198876806739160 | 0.4821152185563877209153353891 / 0.5032987816099074592002390501 / 0.5036606448345650855182740775 |
| TREND_DOWN | 1034 / 1034 / 1038 | 0.500241 / 0.501212 / 0.504144 | 0.500482 / 0.501212 / 0.504025 | -95.66964626599774933066075893 / -94.63614396568201782660909529 / -93.91557650328046791625409867 | 0.5853616589137129004782808098 / 0.5905939614333246750034014868 / 0.6266110910845225169608416636 | 0.4912453684118191135109686890 / 0.5170907359064577366208435985 / 0.5353460988396274886175841921 |
| HIGH_VOL | 937 / 938 / 968 | 0.411326 / 0.411765 / 0.423632 | 0.409496 / 0.412788 / 0.423289 | -0.191096640704999690917923285 / 13.83733343535405255384970182 / 13.86314480837844309717577842 | 0.5493592916460430072045317054 / 0.5561363572492482365174381025 / 0.5578701436785629345681948544 | 0.4867650741969820299292467598 / 0.5036461911417493821018801475 / 0.5157829102907173105401262633 |
| TOXIC_FLOW | 868 / 883 / 910 | 0.379205 / 0.382914 / 0.392411 | 0.379348 / 0.384837 / 0.392783 | -5.89797092739698545887177373 / 3.395266695128777496526954597 / 6.501554282928121361590733852 | 0.5697525046671749035050333455 / 0.5894436313619809758724730765 / 0.6536058558626767494753164001 | 0.4905268911804429229483243260 / 0.4927412383119528602800162962 / 0.4967977223781571804279686013 |

## Every run and horizon

Markout and post-fill movement in bps; adverse-selection ratio uses the existing negative post-fill movement statistic. Coverage is sampled / eligible fills, preserving None.

| Regime | Seed | Horizon ms | BID markout P50 | ASK markout P50 | BID post-fill P50 | ASK post-fill P50 | BID adverse ratio | ASK adverse ratio | BID markout coverage | ASK markout coverage | BID post-fill coverage | ASK post-fill coverage |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CALM | 41 | 100 | 2.997602 | 2.993414 | 0.000000 | 0.000000 | 0.304721 | 0.336576 | 1.000000 | 1.000000 | 1.000000 | 1.000000 |
| CALM | 41 | 500 | 2.997901 | 2.993863 | 0.000000 | 0.000000 | 0.395699 | 0.419922 | 0.997854 | 0.996109 | 0.997854 | 0.996109 |
| CALM | 41 | 1000 | 3.001801 | 2.989835 | 0.000000 | 0.000000 | 0.386609 | 0.465753 | 0.993562 | 0.994163 | 0.993562 | 0.994163 |
| CALM | 41 | 5000 | 3.987440 | 2.001201 | 0.996959 | -0.996115 | 0.389868 | 0.502994 | 0.974249 | 0.974708 | 0.974249 | 0.974708 |
| CALM | 42 | 100 | 3.005410 | 3.002702 | 0.000000 | 0.000000 | 0.295688 | 0.322000 | 0.997951 | 1.000000 | 0.997951 | 1.000000 |
| CALM | 42 | 500 | 3.004958 | 3.003003 | 0.000000 | 0.000000 | 0.401235 | 0.418838 | 0.995902 | 0.998000 | 0.995902 | 0.998000 |
| CALM | 42 | 1000 | 3.005109 | 3.002702 | 0.000000 | 0.000000 | 0.413580 | 0.434608 | 0.995902 | 0.994000 | 0.995902 | 0.994000 |
| CALM | 42 | 5000 | 3.006012 | 3.001351 | 0.000000 | 0.000000 | 0.454737 | 0.487705 | 0.973361 | 0.976000 | 0.973361 | 0.976000 |
| CALM | 43 | 100 | 2.993414 | 2.990729 | 0.000000 | 0.000000 | 0.340249 | 0.358268 | 0.997930 | 0.998035 | 0.997930 | 0.998035 |
| CALM | 43 | 500 | 2.996105 | 2.991176 | 0.000000 | 0.000000 | 0.390041 | 0.405512 | 0.997930 | 0.998035 | 0.997930 | 0.998035 |
| CALM | 43 | 1000 | 2.996105 | 2.988643 | 0.000000 | 0.000000 | 0.405405 | 0.477318 | 0.995859 | 0.996071 | 0.995859 | 0.996071 |
| CALM | 43 | 5000 | 2.997901 | 2.988643 | 0.000000 | 0.000000 | 0.452229 | 0.494970 | 0.975155 | 0.976424 | 0.975155 | 0.976424 |
| CHOPPY | 41 | 100 | 3.000900 | 2.999100 | 0.000000 | 0.000000 | 0.113565 | 0.126382 | 0.996855 | 1.000000 | 0.996855 | 1.000000 |
| CHOPPY | 41 | 500 | 3.000900 | 2.999100 | 0.000000 | 0.000000 | 0.110410 | 0.115689 | 0.996855 | 0.996840 | 0.996855 | 0.996840 |
| CHOPPY | 41 | 1000 | 3.000900 | 2.999100 | 0.000000 | 0.000000 | 0.091772 | 0.127186 | 0.993711 | 0.993681 | 0.993711 | 0.993681 |
| CHOPPY | 41 | 5000 | 3.000900 | 2.999100 | 0.000000 | 0.000000 | 0.119741 | 0.146341 | 0.971698 | 0.971564 | 0.971698 | 0.971564 |
| CHOPPY | 42 | 100 | 3.000900 | 2.999100 | 0.000000 | 0.000000 | 0.112179 | 0.120192 | 0.996805 | 1.000000 | 0.996805 | 1.000000 |
| CHOPPY | 42 | 500 | 3.000900 | 2.999100 | 0.000000 | 0.000000 | 0.134615 | 0.142857 | 0.996805 | 0.998397 | 0.996805 | 0.998397 |
| CHOPPY | 42 | 1000 | 3.000900 | 2.999100 | 0.000000 | 0.000000 | 0.125402 | 0.115756 | 0.993610 | 0.996795 | 0.993610 | 0.996795 |
| CHOPPY | 42 | 5000 | 3.000900 | 2.999100 | 0.000000 | 0.000000 | 0.114379 | 0.135621 | 0.977636 | 0.980769 | 0.977636 | 0.980769 |
| CHOPPY | 43 | 100 | 3.000900 | 2.999100 | 0.000000 | 0.000000 | 0.096463 | 0.122186 | 0.996795 | 1.000000 | 0.996795 | 1.000000 |
| CHOPPY | 43 | 500 | 3.000900 | 2.999100 | 0.000000 | 0.000000 | 0.125402 | 0.120968 | 0.996795 | 0.996785 | 0.996795 | 0.996785 |
| CHOPPY | 43 | 1000 | 3.000900 | 2.999100 | 0.000000 | 0.000000 | 0.129032 | 0.137097 | 0.993590 | 0.996785 | 0.993590 | 0.996785 |
| CHOPPY | 43 | 5000 | 3.000900 | 2.999100 | 0.000000 | 0.000000 | 0.111475 | 0.115512 | 0.977564 | 0.974277 | 0.977564 | 0.974277 |
| TREND_UP | 41 | 100 | 4.580852 | 0.000000 | 1.832341 | -1.823821 | 0.000000 | 0.895349 | 1.000000 | 0.998066 | 1.000000 | 0.998066 |
| TREND_UP | 41 | 500 | 8.328475 | -3.360497 | 5.563282 | -5.596493 | 0.000000 | 1.000000 | 0.998039 | 0.996132 | 0.998039 | 0.996132 |
| TREND_UP | 41 | 1000 | 12.915680 | -7.834944 | 10.211239 | -10.188487 | 0.000000 | 1.000000 | 0.996078 | 0.992263 | 0.996078 | 0.992263 |
| TREND_UP | 41 | 5000 | 49.914887 | -44.959364 | 47.259052 | -47.147572 | 0.000000 | 1.000000 | 0.976471 | 0.972921 | 0.976471 | 0.972921 |
| TREND_UP | 42 | 100 | 4.598550 | 0.846597 | 1.839420 | -1.839250 | 0.000000 | 0.907869 | 0.996124 | 1.000000 | 0.996124 | 1.000000 |
| TREND_UP | 42 | 500 | 8.319502 | -3.333056 | 5.546335 | -5.520795 | 0.000000 | 0.998073 | 0.992248 | 0.996161 | 0.992248 | 0.996161 |
| TREND_UP | 42 | 1000 | 12.782470 | -7.793557 | 10.058544 | -10.107507 | 0.000000 | 1.000000 | 0.992248 | 0.992322 | 0.992248 | 0.992322 |
| TREND_UP | 42 | 5000 | 49.252419 | -44.356516 | 46.563606 | -46.513708 | 0.000000 | 1.000000 | 0.970930 | 0.971209 | 0.970930 | 0.971209 |
| TREND_UP | 43 | 100 | 4.603204 | 0.842247 | 1.841282 | -1.821660 | 0.000000 | 0.887574 | 0.998008 | 1.000000 | 0.998008 | 1.000000 |
| TREND_UP | 43 | 500 | 8.365090 | -2.963841 | 5.602241 | -5.442921 | 0.000000 | 0.996047 | 0.998008 | 0.998028 | 0.998008 | 0.998028 |
| TREND_UP | 43 | 1000 | 12.804728 | -7.652442 | 10.127437 | -10.033293 | 0.000000 | 1.000000 | 0.996016 | 0.998028 | 0.996016 | 0.998028 |
| TREND_UP | 43 | 5000 | 49.165042 | -44.432596 | 46.561605 | -46.724516 | 0.000000 | 1.000000 | 0.978088 | 0.980276 | 0.978088 | 0.980276 |
| TREND_DOWN | 41 | 100 | 1.047779 | 5.425358 | -2.185678 | 2.170143 | 0.872587 | 0.000000 | 1.000000 | 1.000000 | 1.000000 | 1.000000 |
| TREND_DOWN | 41 | 500 | -3.561254 | 9.821176 | -6.597757 | 6.480534 | 1.000000 | 0.000000 | 0.998069 | 0.996124 | 0.998069 | 0.996124 |
| TREND_DOWN | 41 | 1000 | -9.073957 | 15.409299 | -12.054134 | 12.110570 | 1.000000 | 0.000000 | 0.992278 | 0.992248 | 0.992278 | 0.992248 |
| TREND_DOWN | 41 | 5000 | -52.698255 | 58.622895 | -55.468468 | 55.377800 | 1.000000 | 0.000000 | 0.969112 | 0.967054 | 0.969112 | 0.967054 |
| TREND_DOWN | 42 | 100 | 1.031247 | 5.545082 | -2.226676 | 2.218033 | 0.880998 | 0.000000 | 1.000000 | 1.000000 | 1.000000 | 1.000000 |
| TREND_DOWN | 42 | 500 | -3.670174 | 10.099990 | -6.700916 | 6.768953 | 1.000000 | 0.000000 | 0.996161 | 0.996132 | 0.996161 | 0.996132 |
| TREND_DOWN | 42 | 1000 | -9.413980 | 15.731837 | -12.169892 | 12.292444 | 1.000000 | 0.000000 | 0.996161 | 0.994197 | 0.996161 | 0.994197 |
| TREND_DOWN | 42 | 5000 | -53.698075 | 59.633384 | -56.735876 | 56.120148 | 1.000000 | 0.000000 | 0.973129 | 0.974855 | 0.973129 | 0.974855 |
| TREND_DOWN | 43 | 100 | 1.022809 | 5.550006 | -2.155172 | 2.220002 | 0.892100 | 0.000000 | 1.000000 | 0.998058 | 1.000000 | 0.998058 |
| TREND_DOWN | 43 | 500 | -3.559775 | 9.946416 | -6.617775 | 6.630944 | 0.998069 | 0.000000 | 0.998073 | 0.998058 | 0.998073 | 0.998058 |
| TREND_DOWN | 43 | 1000 | -9.000691 | 15.313936 | -11.957263 | 12.032378 | 1.000000 | 0.000000 | 0.994220 | 0.996117 | 0.994220 | 0.996117 |
| TREND_DOWN | 43 | 5000 | -53.405995 | 59.207354 | -56.248722 | 55.670374 | 1.000000 | 0.000000 | 0.973025 | 0.974757 | 0.973025 | 0.974757 |
| HIGH_VOL | 41 | 100 | 3.031838 | 1.996805 | 0.000000 | -0.502462 | 0.482684 | 0.528421 | 1.000000 | 0.997899 | 1.000000 | 0.997899 |
| HIGH_VOL | 41 | 500 | 3.030928 | 1.485312 | 0.499153 | -1.004118 | 0.478355 | 0.523207 | 1.000000 | 0.995798 | 1.000000 | 0.995798 |
| HIGH_VOL | 41 | 1000 | 5.563149 | 0.498554 | 2.262239 | -3.004206 | 0.452174 | 0.541226 | 0.995671 | 0.993697 | 0.995671 | 0.993697 |
| HIGH_VOL | 41 | 5000 | 8.862629 | -2.000000 | 5.513784 | -4.993010 | 0.414634 | 0.565875 | 0.976190 | 0.972689 | 0.976190 | 0.972689 |
| HIGH_VOL | 42 | 100 | 3.008744 | 3.012804 | 0.000000 | -0.249203 | 0.480435 | 0.502101 | 0.997831 | 1.000000 | 0.997831 | 1.000000 |
| HIGH_VOL | 42 | 500 | 1.998801 | 3.020543 | -1.004520 | 0.499750 | 0.511983 | 0.470464 | 0.995662 | 0.995798 | 0.995662 | 0.995798 |
| HIGH_VOL | 42 | 1000 | 3.013864 | 3.515292 | 0.000000 | 0.503558 | 0.489083 | 0.474684 | 0.993492 | 0.995798 | 0.993492 | 0.995798 |
| HIGH_VOL | 42 | 5000 | 0.000000 | 5.991612 | -3.759718 | 2.995806 | 0.528889 | 0.470968 | 0.976139 | 0.976891 | 0.976139 | 0.976891 |
| HIGH_VOL | 43 | 100 | 3.013561 | 2.925117 | 0.000000 | 0.000000 | 0.486430 | 0.493852 | 0.997917 | 1.000000 | 0.997917 | 1.000000 |
| HIGH_VOL | 43 | 500 | 2.926258 | 2.477210 | 0.488998 | -0.492223 | 0.478079 | 0.515400 | 0.997917 | 0.997951 | 0.997917 | 0.997951 |
| HIGH_VOL | 43 | 1000 | 1.969473 | 3.902449 | -0.982756 | 0.497888 | 0.516736 | 0.479424 | 0.995833 | 0.995902 | 0.995833 | 0.995902 |
| HIGH_VOL | 43 | 5000 | 8.299971 | -4.406149 | 5.950610 | -6.829268 | 0.445629 | 0.563941 | 0.977083 | 0.977459 | 0.977083 | 0.977459 |
| TOXIC_FLOW | 41 | 100 | 0.000000 | 0.000000 | -3.010537 | -2.030972 | 0.725173 | 0.702765 | 0.997696 | 1.000000 | 0.997696 | 1.000000 |
| TOXIC_FLOW | 41 | 500 | 0.000000 | 1.007861 | -3.026024 | -2.015723 | 0.630485 | 0.603687 | 0.997696 | 1.000000 | 0.997696 | 1.000000 |
| TOXIC_FLOW | 41 | 1000 | 0.000000 | 0.000000 | -2.041233 | -2.018571 | 0.601852 | 0.572748 | 0.995392 | 0.997696 | 0.995392 | 0.997696 |
| TOXIC_FLOW | 41 | 5000 | -4.022526 | 4.049819 | -6.087045 | 1.014663 | 0.600000 | 0.474178 | 0.979263 | 0.981567 | 0.979263 | 0.981567 |
| TOXIC_FLOW | 42 | 100 | 0.993739 | 0.994036 | -1.989357 | -1.990446 | 0.678414 | 0.674725 | 1.000000 | 0.997807 | 1.000000 | 0.997807 |
| TOXIC_FLOW | 42 | 500 | 0.994332 | 0.000000 | -1.989852 | -1.993223 | 0.609272 | 0.640969 | 0.997797 | 0.995614 | 0.997797 | 0.995614 |
| TOXIC_FLOW | 42 | 1000 | 0.993739 | 0.000000 | -1.991040 | -1.993819 | 0.572062 | 0.632159 | 0.993392 | 0.995614 | 0.993392 | 0.995614 |
| TOXIC_FLOW | 42 | 5000 | 1.993620 | -1.987183 | 0.000000 | -4.002602 | 0.494357 | 0.604072 | 0.975771 | 0.969298 | 0.975771 | 0.969298 |
| TOXIC_FLOW | 43 | 100 | 0.990001 | 0.000000 | -1.973165 | -2.000200 | 0.619048 | 0.698413 | 1.000000 | 0.997738 | 1.000000 | 0.997738 |
| TOXIC_FLOW | 43 | 500 | 0.993049 | 0.978761 | -1.957906 | -1.979414 | 0.579545 | 0.614512 | 0.997732 | 0.997738 | 0.997732 | 0.997738 |
| TOXIC_FLOW | 43 | 1000 | 1.002104 | 0.000000 | -0.999700 | -1.990545 | 0.537585 | 0.595455 | 0.995465 | 0.995475 | 0.995465 | 0.995475 |
| TOXIC_FLOW | 43 | 5000 | 0.984350 | -0.986302 | -1.968408 | -3.465151 | 0.534884 | 0.550926 | 0.975057 | 0.977376 | 0.975057 | 0.977376 |

## Performance and limits

- CALM seed 41: peak traced allocations 63.607 MiB. This episode includes tracemalloc overhead; memory is not process RSS.
- Other episode durations are untraced; do not treat these timing differences as strict scaling measurements.
- Cumulative fill-ID snapshots retained inside long episodes still have approximately quadratic memory growth; Paper order scanning also grows with history. Neither contract was modified.
- TOXIC_FLOW depends on sufficient aggressive prints; intensity 2.0 is frozen here. Low-intensity episodes can dilute the conditional adverse mechanism.
- Larger campaigns should continue to use independent shorter episodes and measured memory budgets. No giant episode or parameter search was run.

## Post-pilot diagnostic review

Review recorded after the fixed 18-episode pilot; no strategy, fee, latency,
market or regime parameter was changed after inspecting outcomes. Source and
baseline freeze checks passed. All 36,000 requested decision cycles completed.

Headline values below are medians across the three run-level values. Rounded
Decimal presentation is used for money/fractions; exact values and every seed
remain above and in JSON. These are descriptive synthetic outcomes, not fitted
parameters or statistically significant estimates.

| Regime | Median fills | Order fill ratio | Quantity fill ratio | Realized P&L, median [min, max] | Max inventory fraction, median |
| --- | --- | --- | --- | --- | --- |
| CALM | 988 | 0.482658 | 0.482034 | 5.354104 [3.946062, 5.390046] | 0.558785 |
| CHOPPY | 937 | 0.557738 | 0.523889 | 3.678917 [3.665387, 3.737591] | 0.548662 |
| TREND_UP | 1027 | 0.499757 | 0.499271 | 89.512456 [89.173554, 90.733638] | 0.510817 |
| TREND_DOWN | 1034 | 0.501212 | 0.501212 | -94.636144 [-95.669646, -93.915577] | 0.590594 |
| HIGH_VOL | 938 | 0.411765 | 0.412788 | 13.837333 [-0.191097, 13.863145] | 0.556136 |
| TOXIC_FLOW | 883 | 0.382914 | 0.384837 | 3.395267 [-5.897971, 6.501554] | 0.589444 |

### CALM versus TOXIC_FLOW

At 100 ms, median-of-seed BID/ASK markout P50 is about 2.998/2.993 bps in CALM
and 0.990/0.000 bps in TOXIC_FLOW. Median adverse-selection ratio rises from
0.305/0.337 to 0.678/0.698. Median post-fill movement P50 is 0/0 bps in CALM
and about -1.989/-2.000 bps in TOXIC_FLOW. This supports the intended synthetic
conditional toxic-flow mechanism at the short horizon.

The ordering is not uniform realized P&L superiority across seeds: TOXIC_FLOW
seed 43 realized 6.501554 quote units versus CALM seed 43's 3.946062. TOXIC_FLOW
seed 41 realized -5.897971 while seeds 42/43 were positive. At 5000 ms the
per-seed conditional statistics are more dispersed. None of these observations
proves live edge or justifies tuning the fixed baseline.

### Directional inventory comparison

TREND_UP finishes with base 4.4/4.6/4.6 for seeds 41/42/43, versus
5.5/5.8/6.0 under TREND_DOWN. The largest observed inventory fractions by seed
are approximately 0.511/0.520/0.511 up and 0.591/0.585/0.627 down. Final
inventory fraction ranges are 0.482..0.504 up and 0.491..0.535 down.
Inventory behavior is asymmetric in this synthetic pilot, with more base and
larger peak base exposure in the downward regime.

Both directions start with long base inventory and average cost 100. The sign
and large magnitude of their realized P&L include this exposure and cost-basis
history; they are not a pure spread-capture score. Independent reconciliation
checks cash/base/fees, not average-cost or realized-P&L formulas. At 1000/5000
ms the adverse ratio on the directionally vulnerable side reaches 1: ASK in
TREND_UP, BID in TREND_DOWN. This is consistent with the directional mechanism.

### HIGH_VOL and CHOPPY

HIGH_VOL has median 100 ms adverse ratios about 0.483 BID / 0.502 ASK versus
CALM's 0.305/0.337, and lower median order/quantity fill ratios. Its realized P&L
has wide seed dispersion (-0.191097 to 13.863145). This shows more conditional
fill stress, but maximum inventory fraction is not higher than CALM's in this
sample (HIGH_VOL maximum 0.558 versus CALM maximum 0.579). An expectation of
uniformly larger inventory stress is therefore not supported by this pilot.

CHOPPY supplies the mean-reverting comparison: median 100 ms adverse ratios
about 0.112 BID / 0.122 ASK, higher order fill ratio and a narrow realized-P&L
range 3.665387..3.737591. These are model diagnostics across three seeds only.

### Quality, integrity and scale

All 18 runs were technically successful and analytically interpretable; zero
technical failures, zero quality failures and zero reconciliation mismatches.
Every base/cash/maker-fee balance reconciled exactly. Cumulative fees are exactly
zero in every episode under the frozen maker=0 research hypothesis. Minimum
total-markout coverage over all runs/sides/horizons is 0.967054 (TREND_DOWN,
ASK, 5000 ms), comfortably above the fixed 0.80 threshold. Post-fill coverage
shares the same minimum in this pilot. No threshold or None semantics changed.

Total duration was 156.390 seconds. Untraced episodes took about 5.809..9.513
seconds; the traced representative CALM seed 41 took 18.689 seconds and peaked
at 63.607 MiB of Python allocations. This is not total process RSS. Differences
from prior 1000/5000-step timings involve different baselines/seeds/instrumentation
and must not be used to fit a new scaling law. The measured 2000-step pilot is
consistent with using bounded episodes; previously observed cumulative fill-ID
memory growth and Paper history scans remain intact and unresolved.

No correctness, integrity or quality blocker was found for a larger campaign
of independent episodes at this same bounded length. A substantially longer
single episode still needs a separate memory/retention review; more seeds require
a planned runtime/memory budget. No 300,000-step campaign, giant trajectory,
grid search or Baseline v2 was run or selected.

## Implementation completion evidence

- Added source: `simulation_baselines.py`, `simulation_reconciliation.py`,
  `research/run_synthetic_baseline.py`.
- Changed source: public wrapper in `paper_simulation_runner.py`; campaign uses
  that public API and passes reconciliation context; report exposes independent
  reconciliation and adds an integrity issue on mismatch.
- Tests added: `test_simulation_baselines.py`, `test_simulation_reconciliation.py`,
  `test_synthetic_baseline_runner.py` (21 deterministic tests). Existing
  `test_simulation_report.py` only receives required initial-state/fee context;
  all original assertions are retained.
- Documentation: `docs/SYNTHETIC_BASELINE_V1.md`; compact pilot Markdown/JSON in
  `research/outputs/`, following the repository convention.
- Gate before the pilot: 17 files compiled; 91 focused tests passed; full
  repository suite 1016/1016 passed, zero failures/errors.
- Optional executable is research-only, with frozen v1 strategy defaults and
  configurable episode length/seeds/regime selection. No production startup,
  connectivity or domain execution/accounting/formula semantics were changed.
- Existing `run_tests.py` and `market_universe_updated.py` local modifications
  are preserved and excluded from the scoped commit. The repository's configured
  post-commit hook handles synchronization; no manual push is performed.

**SYNTHETIC BASELINE v1 PILOT: PASS**
