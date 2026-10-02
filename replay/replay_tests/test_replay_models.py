import json
import tempfile
from pathlib import Path
from dataclasses import replace

import pytest

from market_data.market_files.market_state import MarketState

from quote_engine.quote_files.inventory import (
    InventoryState,
    InventoryConfig,
)
from quote_engine.quote_files.quote_engine import (
    QuoteLevel,
    QuoteDecision,
    QuoteConfig,
    InstrumentConstraints,
    generate_quotes,
)
from quote_engine.quote_files.volatility import VolatilityConfig
from quote_engine.quote_files.sizing import SizingConfig

from replay.replay_files.replay_models import (
    ReplayFrame,
    ReplaySession,
    ReplayConfig,
    replay_frame_to_dict,
    replay_frame_from_dict,
    replay_session_to_dict,
    replay_session_from_dict,
    replay_config_to_dict,
    replay_config_from_dict,
    validate_replay_dataset,
)

from replay.replay_files.replay_recorder import (
    append_replay_frame,
    load_replay_frames,
    write_replay_session,
    load_replay_session,
)


from replay.replay_files.replay_capture import capture_quote_evaluation, ReplayCapture, build_replay_hook


def build_valid_market_state():
    return MarketState(
        symbol="BTC/USDT",
        local_timestamp_ms=1_000_000,
        ticker_timestamp_ms=999_900,
        ticker_received_ms=999_910,
        depth_timestamp_ms=999_920,
        depth_received_ms=999_930,
        trade_timestamp_ms=999_940,
        trade_received_ms=999_950,
        best_bid=100.0,
        best_ask=101.0,
        bid_quantity=10.0,
        ask_quantity=10.0,
        bid_depth=1000.0,
        ask_depth=1000.0,
        buy_volume_5s=50.0,
        sell_volume_5s=50.0,
        volatility_bps=2.0,
        volatility_updated_ms=999_800,
    )


def build_valid_quote_decision():
    return QuoteDecision(
        should_quote=False,
        symbol="BTC/USDT",
        reference_price=None,
        spread_bps=None,
        bids=(),
        asks=(),
        reason="invalid_market_data",
    )


def build_valid_replay_config():
    return ReplayConfig(
        quote_config=QuoteConfig(
            num_levels=3,
            bid_k=1.0,
            ask_k=1.1,
            bid_step=0.5,
            ask_step=0.6,
            bid_target_notional=100.0,
            ask_target_notional=120.0,
            bid_size_decay=0.8,
            ask_size_decay=0.9,
            min_spread_bps=2.0,
        ),
        inventory_config=InventoryConfig(
            target_base_ratio=0.5,
            k_skew_strength=0.2,
            min_base_ratio=0.2,
            max_base_ratio=0.8,
        ),
        volatility_config=VolatilityConfig(
            widening_strength=0.5,
            max_widening_factor=2.0,
        ),
        sizing_config=SizingConfig(
            max_depth_participation_ratio=0.1,
        ),
    )


def build_valid_replay_session():
    return ReplaySession(
        schema_version=1,
        session_id="session_001",
        created_at_ms=1_000_000,
        quote_engine_version="v1.0",
        symbols=("BTC/USDT", "ETH/USDT"),

        config_registry={
            "config_001": build_valid_replay_config(),
        },

        constraints_registry={
            "constraints_001": InstrumentConstraints(
                tick_size=0.01,
                minimum_order_notional=5.0,
            ),
        },
    )


def test_replay_frame_round_trip():
    market_state = MarketState(
        symbol="TEST/USDT",
        local_timestamp_ms=1_000_000,
        ticker_timestamp_ms=999_900,
        ticker_received_ms=999_910,
        depth_timestamp_ms=999_920,
        depth_received_ms=999_930,
        trade_timestamp_ms=999_940,
        trade_received_ms=999_950,
        best_bid=100.0,
        best_ask=102.0,
        bid_quantity=10.0,
        ask_quantity=12.0,
        bid_depth=1000.0,
        ask_depth=1200.0,
        buy_volume_5s=50.0,
        sell_volume_5s=40.0,
        volatility_bps=3.5,
        volatility_updated_ms=999_800,
    )

    inventory_state = InventoryState(
        symbol="TEST/USDT",
        base_quantity=5.0,
        quote_quantity=500.0,
    )

    bid = QuoteLevel(
        side="BID",
        level=1,
        price=100.0,
        notional=20.0,
        distance_bps=50.0,
    )

    ask = QuoteLevel(
        side="ASK",
        level=1,
        price=102.0,
        notional=20.0,
        distance_bps=50.0,
    )

    quote_decision = QuoteDecision(
        should_quote=True,
        symbol="TEST/USDT",
        reference_price=101.0,
        spread_bps=198.0198,
        bids=(bid,),
        asks=(ask,),
        reason="quote_generated",
    )

    original_frame = ReplayFrame(
        sequence=1,
        recorded_at_ms=1_000_100,
        config_id="config_001",
        constraints_id="TEST_USDT_constraints_001",
        market_state=market_state,
        inventory_state=inventory_state,
        available_inventory_state=InventoryState("TEST/USDT", 1.0, 100.0),
        observed_quote_decision=quote_decision,
    )

    serialized = replay_frame_to_dict(original_frame)
    restored_frame = replay_frame_from_dict(serialized)

    assert serialized["available_inventory_state"] == {
        "symbol": "TEST/USDT", "base_quantity": 1.0, "quote_quantity": 100.0,
    }
    assert restored_frame == original_frame
    assert restored_frame.inventory_state == inventory_state
    assert restored_frame.available_inventory_state == original_frame.available_inventory_state


def test_replay_frame_round_trip_no_inventory_no_quote():
    market_state = MarketState(
        symbol="TEST/USDT",
        local_timestamp_ms=2_000_000,
        ticker_timestamp_ms=1_999_900,
        ticker_received_ms=1_999_910,
        depth_timestamp_ms=1_999_920,
        depth_received_ms=1_999_930,
        trade_timestamp_ms=1_999_940,
        trade_received_ms=1_999_950,
        best_bid=100.0,
        best_ask=100.1,
        bid_quantity=10.0,
        ask_quantity=12.0,
        bid_depth=1000.0,
        ask_depth=1200.0,
        buy_volume_5s=50.0,
        sell_volume_5s=40.0,
        volatility_bps=None,
        volatility_updated_ms=None,
    )

    quote_decision = QuoteDecision(
        should_quote=False,
        symbol="TEST/USDT",
        reference_price=None,
        spread_bps=None,
        bids=(),
        asks=(),
        reason="invalid_market_data",
    )

    original_frame = ReplayFrame(
        sequence=2,
        recorded_at_ms=2_000_100,
        config_id="config_001",
        constraints_id="TEST_USDT_constraints_001",
        market_state=market_state,
        inventory_state=None,
        observed_quote_decision=quote_decision,
    )

    serialized = replay_frame_to_dict(original_frame)
    restored_frame = replay_frame_from_dict(serialized)

    assert serialized["available_inventory_state"] is None
    assert restored_frame == original_frame


def test_replay_frame_rejects_available_inventory_symbol_mismatch():
    with pytest.raises(ValueError, match="available_inventory_state symbol"):
        replace(
            build_valid_replay_frame(),
            available_inventory_state=InventoryState("ETH/USDT", 1.0, 100.0),
        )


def test_replay_frame_rejects_invalid_available_inventory_type():
    for value in (object(), {}, "inventory", 1):
        with pytest.raises(ValueError, match="available_inventory_state must be an InventoryState or None"):
            replace(build_valid_replay_frame(), available_inventory_state=value)


def test_replay_available_snapshot_requires_total_inventory():
    available = InventoryState("BTC/USDT", 0.0, 0.0)
    with pytest.raises(ValueError, match="requires inventory_state"):
        replace(build_valid_replay_frame(), available_inventory_state=available)

    data = replay_frame_to_dict(replace(
        build_valid_replay_frame(),
        inventory_state=available,
        available_inventory_state=available,
    ))
    data["inventory_state"] = None
    with pytest.raises(ValueError, match="requires inventory_state"):
        replay_frame_from_dict(data)


def test_replay_available_snapshot_cannot_exceed_total_balances():
    total = InventoryState("BTC/USDT", 1.0, 100.0)
    for base, quote, message in (
        (2.0, 100.0, "available base quantity"),
        (1.0, 101.0, "available quote quantity"),
    ):
        with pytest.raises(ValueError, match=message):
            replace(
                build_valid_replay_frame(),
                inventory_state=total,
                available_inventory_state=InventoryState("BTC/USDT", base, quote),
            )


def test_replay_accepts_available_snapshot_at_or_below_total_and_legacy_none():
    total = InventoryState("BTC/USDT", 1.0, 100.0)
    for available in (None, total, InventoryState("BTC/USDT", 0.0, 0.0)):
        frame = replace(
            build_valid_replay_frame(),
            inventory_state=total,
            available_inventory_state=available,
        )
        assert replay_frame_from_dict(replay_frame_to_dict(frame)) == frame


def test_legacy_replay_frame_without_available_key_loads_none_without_inference():
    original = replace(
        build_valid_replay_frame(),
        inventory_state=InventoryState("BTC/USDT", 1.0, 100.0),
    )
    data = replay_frame_to_dict(original)
    del data["available_inventory_state"]
    restored = replay_frame_from_dict(data)
    assert restored.inventory_state == original.inventory_state
    assert restored.available_inventory_state is None
    assert restored == original


def test_executable_capacity_replay_roundtrip_and_legacy_compatibility():
    from quote_engine.quote_files.inventory import ExecutableCapacity
    frame = replace(build_valid_replay_frame(),
        inventory_state=InventoryState("BTC/USDT", 10.0, 1000.0),
        executable_capacity=ExecutableCapacity("BTC/USDT", 999.0, 10.0),
    )
    data = replay_frame_to_dict(frame)
    assert data["executable_capacity"] == {"symbol": "BTC/USDT", "bid_notional": 999.0, "ask_base_quantity": 10.0}
    assert replay_frame_from_dict(json.loads(json.dumps(data))) == frame
    data.pop("executable_capacity")
    legacy = replay_frame_from_dict(data)
    assert legacy.executable_capacity is None
    assert replay_frame_to_dict(legacy)["executable_capacity"] is None


def test_replay_executable_capacity_rejects_impossible_snapshot():
    from quote_engine.quote_files.inventory import ExecutableCapacity
    frame = replace(build_valid_replay_frame(), inventory_state=InventoryState("BTC/USDT", 10.0, 1000.0))
    for capacity in (object(), ExecutableCapacity("ETH/USDT", 1.0, 1.0), ExecutableCapacity("BTC/USDT", 1001.0, 10.0), ExecutableCapacity("BTC/USDT", 1.0, 11.0)):
        with pytest.raises(ValueError):
            replace(frame, executable_capacity=capacity)
    with pytest.raises(ValueError):
        replace(frame, inventory_state=None, executable_capacity=ExecutableCapacity("BTC/USDT", 1.0, 1.0))
    for malformed in ([], "capacity", {"symbol": "BTC/USDT", "bid_notional": -1, "ask_base_quantity": 0}):
        data = replay_frame_to_dict(frame)
        data["executable_capacity"] = malformed
        with pytest.raises(ValueError):
            replay_frame_from_dict(data)


def test_capture_and_reproduce_fee_aware_capacity_excludes_available_from_decision():
    from integration.integration_files.quote_inventory_bridge import build_quote_executable_capacity
    from integration.integration_tests.test_quote_inventory_bridge import make_state, make_fee_schedule
    state = build_valid_market_state()
    config = replace(build_valid_replay_config(),
        quote_config=replace(build_valid_replay_config().quote_config, num_levels=1, bid_target_notional=2000.0, ask_target_notional=0.0),
        sizing_config=None, volatility_config=None,
    )
    total = InventoryState(state.symbol, 2.0, 1000.0)
    capacity = build_quote_executable_capacity(make_state(), make_fee_schedule())
    constraints = InstrumentConstraints(0.01, 0.0)
    expected = generate_quotes(state, config.quote_config, constraints, total, config.inventory_config, executable_capacity=capacity)
    assert expected.bids[0].notional == capacity.bid_notional
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "frames.jsonl"
        capture = ReplayCapture(path)
        for available in (total, InventoryState(state.symbol, 0.0, 0.0)):
            observed = capture.capture(
                config_id="config_001", constraints_id="constraints_001", market_state=state,
                quote_config=config.quote_config, constraints=constraints, inventory_state=total,
                available_inventory=available, executable_capacity=capacity,
                inventory_config=config.inventory_config, volatility_config=None, sizing_config=None,
            )
            assert observed == expected
        frames = load_replay_frames(path)
    assert frames[0].available_inventory_state != frames[1].available_inventory_state
    for frame in frames:
        assert frame.inventory_state == total and frame.executable_capacity == capacity
        for _ in range(2):
            reproduced = generate_quotes(frame.market_state, config.quote_config, constraints,
                inventory=frame.inventory_state, inventory_config=config.inventory_config,
                executable_capacity=frame.executable_capacity,
            )
            assert reproduced == frame.observed_quote_decision == expected
    legacy_data = replay_frame_to_dict(frames[0])
    legacy_data.pop("executable_capacity")
    legacy = replay_frame_from_dict(legacy_data)
    assert generate_quotes(legacy.market_state, config.quote_config, constraints,
        inventory=legacy.inventory_state, inventory_config=config.inventory_config,
        executable_capacity=legacy.executable_capacity,
    ) == generate_quotes(state, config.quote_config, constraints, total, config.inventory_config)


def test_replay_frame_rejects_quote_symbol_mismatch():
    market_state = MarketState(
        symbol="BTC/USDT",
        local_timestamp_ms=1_000_000,
        ticker_timestamp_ms=999_900,
        ticker_received_ms=999_910,
        depth_timestamp_ms=999_920,
        depth_received_ms=999_930,
        trade_timestamp_ms=999_940,
        trade_received_ms=999_950,
        best_bid=100.0,
        best_ask=101.0,
        bid_quantity=10.0,
        ask_quantity=10.0,
        bid_depth=1000.0,
        ask_depth=1000.0,
        buy_volume_5s=50.0,
        sell_volume_5s=50.0,
        volatility_bps=2.0,
        volatility_updated_ms=999_800,
    )

    quote_decision = QuoteDecision(
        should_quote=False,
        symbol="ETH/USDT",
        reference_price=None,
        spread_bps=None,
        bids=(),
        asks=(),
        reason="invalid_market_data",
    )

    try:
        ReplayFrame(
            sequence=1,
            recorded_at_ms=1_000_100,
            config_id="config_001",
            constraints_id="constraints_001",
            market_state=market_state,
            inventory_state=None,
            observed_quote_decision=quote_decision,
        )
    except ValueError:
        return

    raise AssertionError(
        "ReplayFrame should reject market_state / QuoteDecision symbol mismatch"
    )


def test_replay_frame_rejects_inventory_symbol_mismatch():
    market_state = MarketState(
        symbol="BTC/USDT",
        local_timestamp_ms=1_000_000,
        ticker_timestamp_ms=999_900,
        ticker_received_ms=999_910,
        depth_timestamp_ms=999_920,
        depth_received_ms=999_930,
        trade_timestamp_ms=999_940,
        trade_received_ms=999_950,
        best_bid=100.0,
        best_ask=101.0,
        bid_quantity=10.0,
        ask_quantity=10.0,
        bid_depth=1000.0,
        ask_depth=1000.0,
        buy_volume_5s=50.0,
        sell_volume_5s=50.0,
        volatility_bps=2.0,
        volatility_updated_ms=999_800,
    )

    inventory_state = InventoryState(
        symbol="ETH/USDT",
        base_quantity=5.0,
        quote_quantity=500.0,
    )

    quote_decision = QuoteDecision(
        should_quote=False,
        symbol="BTC/USDT",
        reference_price=None,
        spread_bps=None,
        bids=(),
        asks=(),
        reason="invalid_market_data",
    )

    try:
        ReplayFrame(
            sequence=1,
            recorded_at_ms=1_000_100,
            config_id="config_001",
            constraints_id="constraints_001",
            market_state=market_state,
            inventory_state=inventory_state,
            observed_quote_decision=quote_decision,
        )
    except ValueError:
        return

    raise AssertionError(
        "ReplayFrame should reject market_state / InventoryState symbol mismatch"
    )


def test_replay_frame_rejects_invalid_inventory_type():
    try:
        ReplayFrame(
            sequence=1,
            recorded_at_ms=1_000_100,
            config_id="config_001",
            constraints_id="constraints_001",
            market_state=build_valid_market_state(),
            inventory_state="not_an_inventory_state",
            observed_quote_decision=build_valid_quote_decision(),
        )
    except ValueError:
        return

    raise AssertionError(
        "ReplayFrame should reject invalid inventory_state type"
    )


def test_replay_frame_rejects_zero_sequence():
    try:
        ReplayFrame(
            sequence=0,
            recorded_at_ms=1_000_100,
            config_id="config_001",
            constraints_id="constraints_001",
            market_state=build_valid_market_state(),
            inventory_state=None,
            observed_quote_decision=build_valid_quote_decision(),
        )
    except ValueError:
        return

    raise AssertionError("ReplayFrame should reject sequence == 0")


def test_replay_frame_rejects_boolean_sequence():
    try:
        ReplayFrame(
            sequence=True,
            recorded_at_ms=1_000_100,
            config_id="config_001",
            constraints_id="constraints_001",
            market_state=build_valid_market_state(),
            inventory_state=None,
            observed_quote_decision=build_valid_quote_decision(),
        )
    except ValueError:
        return

    raise AssertionError("ReplayFrame should reject boolean sequence")


def test_replay_frame_rejects_zero_recorded_at_ms():
    try:
        ReplayFrame(
            sequence=1,
            recorded_at_ms=0,
            config_id="config_001",
            constraints_id="constraints_001",
            market_state=build_valid_market_state(),
            inventory_state=None,
            observed_quote_decision=build_valid_quote_decision(),
        )
    except ValueError:
        return

    raise AssertionError("ReplayFrame should reject recorded_at_ms == 0")


def test_replay_frame_rejects_boolean_recorded_at_ms():
    try:
        ReplayFrame(
            sequence=1,
            recorded_at_ms=True,
            config_id="config_001",
            constraints_id="constraints_001",
            market_state=build_valid_market_state(),
            inventory_state=None,
            observed_quote_decision=build_valid_quote_decision(),
        )
    except ValueError:
        return

    raise AssertionError("ReplayFrame should reject boolean recorded_at_ms")


def test_replay_frame_rejects_empty_config_id():
    try:
        ReplayFrame(
            sequence=1,
            recorded_at_ms=1_000_100,
            config_id="",
            constraints_id="constraints_001",
            market_state=build_valid_market_state(),
            inventory_state=None,
            observed_quote_decision=build_valid_quote_decision(),
        )
    except ValueError:
        return

    raise AssertionError("ReplayFrame should reject empty config_id")


def test_replay_frame_rejects_config_id_with_surrounding_whitespace():
    try:
        ReplayFrame(
            sequence=1,
            recorded_at_ms=1_000_100,
            config_id=" config_001 ",
            constraints_id="constraints_001",
            market_state=build_valid_market_state(),
            inventory_state=None,
            observed_quote_decision=build_valid_quote_decision(),
        )
    except ValueError:
        return

    raise AssertionError(
        "ReplayFrame should reject config_id with surrounding whitespace"
    )


def test_replay_frame_rejects_empty_constraints_id():
    try:
        ReplayFrame(
            sequence=1,
            recorded_at_ms=1_000_100,
            config_id="config_001",
            constraints_id="",
            market_state=build_valid_market_state(),
            inventory_state=None,
            observed_quote_decision=build_valid_quote_decision(),
        )
    except ValueError:
        return

    raise AssertionError("ReplayFrame should reject empty constraints_id")


def test_replay_frame_rejects_constraints_id_with_surrounding_whitespace():
    try:
        ReplayFrame(
            sequence=1,
            recorded_at_ms=1_000_100,
            config_id="config_001",
            constraints_id=" constraints_001 ",
            market_state=build_valid_market_state(),
            inventory_state=None,
            observed_quote_decision=build_valid_quote_decision(),
        )
    except ValueError:
        return

    raise AssertionError(
        "ReplayFrame should reject constraints_id with surrounding whitespace"
    )


def test_replay_frame_rejects_invalid_market_state_type():
    try:
        ReplayFrame(
            sequence=1,
            recorded_at_ms=1_000_100,
            config_id="config_001",
            constraints_id="constraints_001",
            market_state="not_a_market_state",
            inventory_state=None,
            observed_quote_decision=build_valid_quote_decision(),
        )
    except ValueError:
        return

    raise AssertionError(
        "ReplayFrame should reject invalid market_state type"
    )


def test_replay_frame_rejects_invalid_quote_decision_type():
    try:
        ReplayFrame(
            sequence=1,
            recorded_at_ms=1_000_100,
            config_id="config_001",
            constraints_id="constraints_001",
            market_state=build_valid_market_state(),
            inventory_state=None,
            observed_quote_decision="not_a_quote_decision",
        )
    except ValueError:
        return

    raise AssertionError(
        "ReplayFrame should reject invalid observed_quote_decision type"
    )


def test_load_replay_frames_restores_written_frames():
    frame_1 = ReplayFrame(
        sequence=1,
        recorded_at_ms=1_000_100,
        config_id="config_001",
        constraints_id="constraints_001",
        market_state=build_valid_market_state(),
        inventory_state=None,
        observed_quote_decision=build_valid_quote_decision(),
    )

    frame_2 = ReplayFrame(
        sequence=2,
        recorded_at_ms=1_000_200,
        config_id="config_001",
        constraints_id="constraints_001",
        market_state=build_valid_market_state(),
        inventory_state=None,
        observed_quote_decision=build_valid_quote_decision(),
    )

    with tempfile.TemporaryDirectory() as temp_dir:
        file_path = Path(temp_dir) / "replay_data" / "frames.jsonl"

        append_replay_frame(file_path, frame_1)
        append_replay_frame(file_path, frame_2)

        loaded_frames = load_replay_frames(file_path)

        assert loaded_frames == [frame_1, frame_2]


def test_replay_config_round_trip():
    original_config = build_valid_replay_config()

    serialized = replay_config_to_dict(original_config)
    restored_config = replay_config_from_dict(serialized)

    assert restored_config == original_config


def test_replay_session_round_trip():
    original_session = build_valid_replay_session()

    serialized = replay_session_to_dict(original_session)
    restored_session = replay_session_from_dict(serialized)

    assert restored_session == original_session


def test_write_replay_session_creates_json_file():
    session = build_valid_replay_session()

    with tempfile.TemporaryDirectory() as temp_dir:
        file_path = Path(temp_dir) / "replay_data" / "session.json"

        write_replay_session(file_path, session)

        assert file_path.exists()

        with file_path.open("r", encoding="utf-8") as file:
            data = json.load(file)

        assert data == replay_session_to_dict(session)


def test_write_replay_session_rejects_existing_file():
    session = build_valid_replay_session()

    with tempfile.TemporaryDirectory() as temp_dir:
        file_path = Path(temp_dir) / "replay_data" / "session.json"

        write_replay_session(file_path, session)

        try:
            write_replay_session(file_path, session)
        except FileExistsError:
            return

        raise AssertionError(
            "write_replay_session should reject an existing session file"
        )


def test_load_replay_session_restores_written_session():
    original_session = build_valid_replay_session()

    with tempfile.TemporaryDirectory() as temp_dir:
        file_path = Path(temp_dir) / "replay_data" / "session.json"

        write_replay_session(file_path, original_session)

        restored_session = load_replay_session(file_path)

        assert restored_session == original_session


def test_replay_session_config_registry_is_immutable():
    session = build_valid_replay_session()

    try:
        session.config_registry["config_002"] = build_valid_replay_config()
    except TypeError:
        return

    raise AssertionError(
        "ReplaySession config_registry should be immutable"
    )


def test_replay_session_constraints_registry_is_immutable():
    session = build_valid_replay_session()

    try:
        session.constraints_registry["constraints_002"] = InstrumentConstraints(
            tick_size=0.001,
            minimum_order_notional=1.0,
        )
    except TypeError:
        return

    raise AssertionError(
        "ReplaySession constraints_registry should be immutable"
    )

def build_valid_replay_frame(
    sequence=1,
    config_id="config_001",
    constraints_id="constraints_001",
    symbol="BTC/USDT",
):
    market_state = replace(
        build_valid_market_state(),
        symbol=symbol,
    )

    quote_decision = replace(
        build_valid_quote_decision(),
        symbol=symbol,
    )

    return ReplayFrame(
        sequence=sequence,
        recorded_at_ms=1_000_000 + sequence,
        config_id=config_id,
        constraints_id=constraints_id,
        market_state=market_state,
        inventory_state=None,
        observed_quote_decision=quote_decision,
    )


def test_validate_replay_dataset_accepts_valid_dataset():
    session = build_valid_replay_session()

    frames = [
        build_valid_replay_frame(sequence=1),
        build_valid_replay_frame(sequence=2),
        build_valid_replay_frame(sequence=3),
    ]

    validate_replay_dataset(session, frames)


def test_validate_replay_dataset_rejects_unknown_config_id():
    session = build_valid_replay_session()

    frames = [
        build_valid_replay_frame(
            sequence=1,
            config_id="config_999",
        )
    ]

    try:
        validate_replay_dataset(session, frames)
    except ValueError as error:
        assert "unknown config_id" in str(error)
        return

    raise AssertionError(
        "validate_replay_dataset should reject unknown config_id"
    )


def test_validate_replay_dataset_rejects_unknown_constraints_id():
    session = build_valid_replay_session()

    frames = [
        build_valid_replay_frame(
            sequence=1,
            constraints_id="constraints_999",
        )
    ]

    try:
        validate_replay_dataset(session, frames)
    except ValueError as error:
        assert "unknown constraints_id" in str(error)
        return

    raise AssertionError(
        "validate_replay_dataset should reject unknown constraints_id"
    )


def test_validate_replay_dataset_rejects_undeclared_symbol():
    session = build_valid_replay_session()

    frames = [
        build_valid_replay_frame(
            sequence=1,
            symbol="SOL/USDT",
        )
    ]

    try:
        validate_replay_dataset(session, frames)
    except ValueError as error:
        assert "frame symbol not declared in session" in str(error)
        return

    raise AssertionError(
        "validate_replay_dataset should reject undeclared symbol"
    )


def test_validate_replay_dataset_rejects_non_increasing_sequence():
    session = build_valid_replay_session()

    frames = [
        build_valid_replay_frame(sequence=1),
        build_valid_replay_frame(sequence=2),
        build_valid_replay_frame(sequence=2),
    ]

    try:
        validate_replay_dataset(session, frames)
    except ValueError as error:
        assert "frame sequences must be strictly increasing" in str(error)
        return

    raise AssertionError(
        "validate_replay_dataset should reject non-increasing sequences"
    )


def test_capture_quote_evaluation_records_and_returns_decision():
    market_state = build_valid_market_state()
    replay_config = build_valid_replay_config()

    constraints = InstrumentConstraints(
        tick_size=0.01,
        minimum_order_notional=5.0,
    )

    expected_decision = generate_quotes(
        market_state=market_state,
        config=replay_config.quote_config,
        constraints=constraints,
        inventory=None,
        inventory_config=None,
        volatility_config=replay_config.volatility_config,
        sizing_config=replay_config.sizing_config,
    )

    with tempfile.TemporaryDirectory() as temp_dir:
        frames_path = Path(temp_dir) / "frames.jsonl"

        returned_decision = capture_quote_evaluation(
            sequence=1,
            recorded_at_ms=1_000_100,
            config_id="config_001",
            constraints_id="constraints_001",
            market_state=market_state,
            quote_config=replay_config.quote_config,
            constraints=constraints,
            inventory_state=None,
            inventory_config=None,
            volatility_config=replay_config.volatility_config,
            sizing_config=replay_config.sizing_config,
            frames_path=frames_path,
        )

        frames = load_replay_frames(frames_path)

        assert returned_decision == expected_decision

        assert len(frames) == 1

        frame = frames[0]

        assert frame.sequence == 1
        assert frame.recorded_at_ms == 1_000_100
        assert frame.config_id == "config_001"
        assert frame.constraints_id == "constraints_001"

        assert frame.market_state == market_state
        assert frame.inventory_state is None
        assert frame.observed_quote_decision == returned_decision


def test_capture_quote_evaluation_records_no_quote():
    market_state = build_valid_market_state()
    replay_config = build_valid_replay_config()

    no_quote_config = replace(
        replay_config.quote_config,
        bid_target_notional=0.0,
        ask_target_notional=0.0,
    )

    constraints = InstrumentConstraints(
        tick_size=0.01,
        minimum_order_notional=5.0,
    )

    with tempfile.TemporaryDirectory() as temp_dir:
        frames_path = Path(temp_dir) / "frames.jsonl"

        decision = capture_quote_evaluation(
            sequence=1,
            recorded_at_ms=1_000_100,
            config_id="config_001",
            constraints_id="constraints_001",
            market_state=market_state,
            quote_config=no_quote_config,
            constraints=constraints,
            inventory_state=None,
            inventory_config=None,
            volatility_config=None,
            sizing_config=None,
            frames_path=frames_path,
        )

        frames = load_replay_frames(frames_path)

        assert decision.should_quote is False
        assert decision.reason == "no_active_side"
        assert decision.bids == ()
        assert decision.asks == ()

        assert len(frames) == 1
        assert frames[0].observed_quote_decision == decision



def test_replay_capture_uses_total_inventory_and_records_available_snapshot():
    from unittest.mock import patch
    from replay.replay_files import replay_capture as capture_module

    state = build_valid_market_state()
    config = build_valid_replay_config()
    constraints = InstrumentConstraints(0.01, 0.0)
    inventory = InventoryState(state.symbol, 10.0, 1000.0)
    capture = ReplayCapture("unused-frames.jsonl")
    expected = generate_quotes(
        state, config.quote_config, constraints,
        inventory=inventory, inventory_config=config.inventory_config,
    )
    for available in (
        InventoryState(state.symbol, 0.5, 0.0),
        InventoryState(state.symbol, 0.0, 0.0),
        inventory,
    ):
        with patch.object(capture_module, "append_replay_frame") as record, patch.object(
            capture_module, "generate_quotes", wraps=generate_quotes,
        ) as quote:
            decision = capture.capture(
                config_id="config_001",
                constraints_id="constraints_001",
                market_state=state,
                quote_config=config.quote_config,
                constraints=constraints,
                inventory_state=inventory,
                available_inventory=available,
                inventory_config=config.inventory_config,
                volatility_config=None,
                sizing_config=None,
            )
        assert quote.call_args.kwargs["inventory"] is inventory
        assert "available_inventory" not in quote.call_args.kwargs
        assert decision == expected
        assert decision.should_quote and decision.bids and decision.asks
        record.assert_called_once()
        frame = record.call_args.args[1]
        assert frame.inventory_state is inventory
        assert frame.available_inventory_state is available
        assert frame.observed_quote_decision is decision


def test_replay_capture_persists_available_inventory_and_reproduces_decision():
    state = build_valid_market_state()
    config = build_valid_replay_config()
    constraints = InstrumentConstraints(0.01, 0.0)
    inventory = InventoryState(state.symbol, 10.0, 1000.0)
    available = InventoryState(state.symbol, 0.5, 0.0)
    with tempfile.TemporaryDirectory() as temp_dir:
        path = Path(temp_dir) / "frames.jsonl"
        decision = ReplayCapture(path).capture(
            config_id="config_001",
            constraints_id="constraints_001",
            market_state=state,
            quote_config=config.quote_config,
            constraints=constraints,
            inventory_state=inventory,
            available_inventory=available,
            inventory_config=config.inventory_config,
            volatility_config=config.volatility_config,
            sizing_config=config.sizing_config,
        )
        frame, = load_replay_frames(path)
    assert frame.inventory_state == inventory
    assert frame.available_inventory_state == available
    assert frame.observed_quote_decision == decision
    reproduced = generate_quotes(
        frame.market_state, config.quote_config, constraints,
        inventory=frame.inventory_state,
        inventory_config=config.inventory_config,
        volatility_config=config.volatility_config,
        sizing_config=config.sizing_config,
    )
    assert reproduced == decision
    assert decision.should_quote and decision.bids and decision.asks


def test_replay_capture_increments_sequence_and_records_every_evaluation():
    market_state = build_valid_market_state()
    replay_config = build_valid_replay_config()

    constraints = InstrumentConstraints(
        tick_size=0.01,
        minimum_order_notional=5.0,
    )

    with tempfile.TemporaryDirectory() as temp_dir:
        frames_path = Path(temp_dir) / "frames.jsonl"

        capture = ReplayCapture(frames_path)

        decision_1 = capture.capture(
            config_id="config_001",
            constraints_id="constraints_001",
            market_state=market_state,
            quote_config=replay_config.quote_config,
            constraints=constraints,
            inventory_state=None,
            inventory_config=None,
            volatility_config=replay_config.volatility_config,
            sizing_config=replay_config.sizing_config,
        )

        decision_2 = capture.capture(
            config_id="config_001",
            constraints_id="constraints_001",
            market_state=market_state,
            quote_config=replay_config.quote_config,
            constraints=constraints,
            inventory_state=None,
            inventory_config=None,
            volatility_config=replay_config.volatility_config,
            sizing_config=replay_config.sizing_config,
        )

        frames = load_replay_frames(frames_path)

        assert len(frames) == 2

        assert frames[0].sequence == 1
        assert frames[1].sequence == 2

        assert frames[0].observed_quote_decision == decision_1
        assert frames[1].observed_quote_decision == decision_2

        assert decision_1 == decision_2


def test_build_replay_hook_routes_market_state_to_capture():
    market_state = build_valid_market_state()
    replay_config = build_valid_replay_config()

    constraints = InstrumentConstraints(
        tick_size=0.01,
        minimum_order_notional=5.0,
    )

    constraints_by_symbol = {
        "BTC/USDT": constraints,
    }

    constraints_ids_by_symbol = {
        "BTC/USDT": "constraints_001",
    }

    with tempfile.TemporaryDirectory() as temp_dir:
        frames_path = Path(temp_dir) / "frames.jsonl"

        capture = ReplayCapture(frames_path)

        replay_hook = build_replay_hook(
            capture=capture,
            config_id="config_001",
            replay_config=replay_config,
            constraints_by_symbol=constraints_by_symbol,
            constraints_ids_by_symbol=constraints_ids_by_symbol,
        )

        replay_hook(market_state)

        frames = load_replay_frames(frames_path)

        assert len(frames) == 1

        frame = frames[0]

        assert frame.sequence == 1
        assert frame.config_id == "config_001"
        assert frame.constraints_id == "constraints_001"
        assert frame.market_state == market_state
        assert frame.inventory_state is None
        assert frame.observed_quote_decision.symbol == "BTC/USDT"
