# Receipt regeneration and verification

Three applicable receipts were regenerated after final source freeze and passing FULL by `python -B -s -m tools.run_hyperliquid_qualification`, using the previous 4,787-test qualified release as baseline, the existing operational config and the same three tested semantic-profile templates. No receipt/source hash was patched manually.

Runtime manifest: `f4b1c7aeabd0421edea58db97600156f6e513430a1962acae20672cbed4f5657`. Official bundle: `QUALIFICATION_EVIDENCE.zip`. Receipts: exact/legacy V2, slow observation, and FAST_5 observation (`hyperliquid_v2_paper_qualification_v1.json`, `hyperliquid_slow_observation_paper_qualification_v1.json`, `hyperliquid_observation_paper_qualification_v1.json`).

All three current receipts verify PASS against this runtime, operational config and official bundle. All three old receipts verify REFUSED. Every one of the 15 operational fields was changed individually for each current receipt: 45/45 refused, with exactly the changed field identified. Profiles, risk/capital/timing constraints and economic assumptions are unchanged. Previous receipt bytes are retained in `evidence/PREVIOUS_RECEIPTS`.

Machine checks are in `RECEIPT_VERIFICATION.json` and `RELEASE_INTEGRITY.json`. Source and test bytes still match the tested frozen artifacts. This is offline software qualification, with no new trial grant, public statistical validation, economic edge or live trading authority. No public acquisition, Paper session, wallet or order was run. No push or merge was authorized or performed for this task.
