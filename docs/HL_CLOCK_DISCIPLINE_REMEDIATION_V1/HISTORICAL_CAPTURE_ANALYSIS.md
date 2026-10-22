# Historical capture preservation

Source: `C:/Users/flavi/stark_experiments/hl_temporal_01_20261021_205646`. Original design and capture plan bytes agree. Plan file/canonical SHA256: `920d7dc04c26593bd4a0765c3a76a583401f89b4df427f90426bfed2bcca6637`. Original runtime manifest: `e039aa0df92d510dd3493b167587f9536b36af419d3de401104dd68fd74942d2`.

| Window | First/last residual | Observations outside ±250 ms | Original replay |
|---|---:|---:|---|
| window_01 | -39 / -60 ms | 0 / 9,354 | PASS |
| window_02 | -85 / -99 ms | 0 / 8,956 | PASS |
| window_03 | -398 / -410 ms | 9,284 / 9,284 | REFUSED at first checkpoint |

All original acquisition manifests say COMPLETE; the raw journal/header hashes and counts are intact. This is transport completion, not clock qualification. The exact original evaluation was reproduced, including frozen=3, reconstructed=0, Research candidates=0, economic scenarios=0, excluded=3.

After remediation, low-level reconstruction explicitly bound to the original manifest still passes 01/02 with exactly identical complete native window outputs. Window 03 still raises `HL_CHECKPOINT_CLOCK_DOMAINS_DIVERGED`. The current native source boundary rejects all three historical captures as stale; successful historical reconstruction does not qualify a current Paper session. No separately reanchored analysis of 03 is produced.

`HISTORICAL_CAPTURE.zip` contains byte-identical originals, including raw journals, manifests, plan, preregistration, original acquisition output and funnel. `ORIGINAL_CAPTURE_SHA256.json` lists every original file hash. `INCIDENT_REPRODUCTION.zip` contains the exact reconstructed output and every inspected frame/checkpoint clock residual. `BASELINE_SOURCES.zip` preserves runtime files that match the original source manifest after the repository's normal LF normalization. `HISTORICAL_AFTER.json` records post-fix outcomes and original checkout/capture invariance.
