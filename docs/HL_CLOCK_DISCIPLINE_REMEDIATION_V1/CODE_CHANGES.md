# Implemented changes

| File | Result |
|---|---|
| research/research_files/hyperliquid_clock.py | Shared bounded sampling, UTC barriers, terminal guards, descriptor/seal verification and campaign bridge chain. Reuses the existing ReceiveClock evidence primitive; never sets a system clock. |
| research/run_hyperliquid_v2.py | New plans use V2; acquisition requires that contract, monitors REST and waits, records original clock observations, checks live completeness and refuses invalid captures. |
| research/research_files/hyperliquid_v2_plan.py | Explicit V1/V2 distinction and conservative new clock evidence resource preflight. Existing economic, channel and statistical limits are preserved. |
| research/research_files/hyperliquid_v2_evidence.py | Same clock guard during replay, V2 clock evidence and seals, verified per-window chain; legacy rules retained. |
| research/research_files/hyperliquid_temporal_shadow.py | Preserved analyses accept independent V2 anchors only with the verified chain; V1 still requires identical anchors. |
| research/research_files/hyperliquid_causal_analysis.py | Same consistent campaign clock behavior for causal historical diagnostics, without admission authority. |
| research/research_tests/test_hyperliquid_clock.py | 38 deterministic regressions and adversaries, including real SQLite journals and a fake-feed execution of the actual acquisition runner. |

The journal's outer schema and frame/checkpoint/seal record kinds remain unchanged. Header and payload semantics are explicitly versioned. No legacy frame, checkpoint, anchor or seal is rewritten. The existing private legacy warm-up probe retains its tested staging behavior, then refuses before feed creation; the public acquisition entry point rejects legacy plans immediately.

No changes were made to strategy code, native markout code, ResearchChannels, Risk, Portfolio, Registry, OMS, public endpoint capability, wallet access or order placement. The three receipt files are generated release artifacts, not manual hash edits.
