# Release qualification

Runtime sources were frozen at `935f53780679b12963db02222f8506816de3bd68` before the final FULL. Runtime manifest: `7eff359e8ab479b51bef644fbe3cbe2f30041ee734ef114299b871d205398555`. Test and source bytes did not change during execution. The official qualification producer verified the real passing suite, exact existing test identities/outcomes and the three already-tested semantic profiles before issuing `QUALIFICATION_EVIDENCE.zip` and the three receipts.

Producer: `python -B -s -m tools.run_hyperliquid_qualification --suite <final-wrapper-directory> --baseline <previous-qualified-wrapper-directory> --bundle docs/HL_CLOCK_DISCIPLINE_REMEDIATION_V1/QUALIFICATION_EVIDENCE.zip --config config/hyperliquid_u1_paper_pilot_v1.json --templates <three-supported-receipts> --output <new-issued-receipts-directory>`.

Supported receipts are exact/legacy V2, slow observation and FAST_5 observation: `hyperliquid_v2_paper_qualification_v1.json`, `hyperliquid_slow_observation_paper_qualification_v1.json`, `hyperliquid_observation_paper_qualification_v1.json`. All three verify PASS against the final runtime source, bundle and operational config. Their previous versions verify REFUSED. The historical multipolicy receipt remains unsupported/stale.

All 15 operational fields were changed individually for each receipt: 45/45 were refused, and the config-difference function identified exactly the changed field. Another 27 adversarial receipt cases (stale/substituted sources, timestamps, missing bundle, invalid digest, substituted profiles/config, live authority and extra policy) were refused. Previous receipt bytes are retained in `evidence/PRE_REMEDIATION_RECEIPTS`. Profiles and operational constraints are unchanged.

After FULL, only the three generated receipt files replace previously snapshotted files; documentation and evidence are new artifacts. Frozen runtime/test bytes still agree with the official bundle. `RELEASE_INTEGRITY.json` and `RECEIPT_VERIFICATION.json` provide machine-readable checks. `ARTIFACT_SHA256.json` covers all delivered documents, evidence and harnesses (text normalized to LF).

This is offline code qualification. No public statistical validation, economic edge, new trial grant or live trading authority follows from these receipts. No network acquisition, wallet, Paper session or order was performed. The user's original working tree and historical captures remain unchanged. Delivery uses the explicitly requested isolated GitHub branch.
