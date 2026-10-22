# Implemented changes

| Component | Change |
|---|---|
| research/run_hyperliquid_v2.py | Resource preparation before UTC barrier; immediate real checkpoint enqueue; header activation on the owner thread; concurrent FIFO producers; staged startup measurements and bounded failure context in acquisition results. |
| replay/replay_files/hyperliquid_recording.py | Explicit prepare/activate lifecycle, with real empty SQLite allocation and no provisional header. Activation writes the final header once. Prepared captures cannot append or complete. Failed preparation is UNAVAILABLE. |
| market_data/market_files/hyperliquid_public.py | Optional local `public_frames.prepare` hook moves dependency loading before the barrier without creating a connection, session or subscription. |
| research/research_files/hyperliquid_clock.py | Existing schedule checks now raise structured CheckpointTimingError facts while preserving reason strings; generic checked_await monitors arbitrary asynchronous resource preparation. |
| research/research_files/hyperliquid_v2_evidence.py | Uses the same named, unchanged first/last checkpoint limit as live validation. |
| common/checkpoint_timing.py | Venue-neutral numeric diagnostics and bounded extraction from grouped failures. |
| research/research_tests/test_hyperliquid_checkpoint_startup.py | 28 new deterministic/adversarial tests through the actual runner, real SQLite and a real owner thread. |

Preparation is `STARK_HL_CAPTURE_PREPARATION_V1`, never admissible evidence, including when inspection allows incomplete inputs. Successful activation returns to the existing OPEN `STARK_HL_PUBLIC_CAPTURE_V1` container with the original immutable V2 clock header. No clock header, checkpoint payload, seal or recorded timestamp is migrated or rewritten. Existing complete recordings and constructor users retain their prior contract.

The preparation hook belongs to the trusted adapter, not to received market messages. It can be synchronous on the owner worker or explicitly asynchronous on the event loop. A ready stream may omit it. No extra endpoint, wallet, private request or trading capability is introduced. Strategy, economic assumptions, Research gates, selector thresholds and semantic qualification profiles are unchanged.
