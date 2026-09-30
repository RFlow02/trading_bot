import pytest

from paper_execution.paper_files.clock import SimulatedClock


def test_default_clock_starts_at_zero():
    clock = SimulatedClock()

    assert clock.now_ms() == 0


def test_clock_accepts_custom_start_time():
    clock = SimulatedClock(start_time_ms=1000)

    assert clock.now_ms() == 1000


def test_clock_rejects_negative_start_time():
    with pytest.raises(ValueError):
        SimulatedClock(start_time_ms=-1)


def test_clock_rejects_boolean_start_time():
    with pytest.raises(ValueError):
        SimulatedClock(start_time_ms=True)


def test_advance_to_moves_clock_forward():
    clock = SimulatedClock(start_time_ms=1000)

    clock.advance_to(1500)

    assert clock.now_ms() == 1500


def test_advance_to_accepts_same_time():
    clock = SimulatedClock(start_time_ms=1000)

    clock.advance_to(1000)

    assert clock.now_ms() == 1000


def test_advance_to_rejects_time_going_backward():
    clock = SimulatedClock(start_time_ms=1000)

    with pytest.raises(ValueError):
        clock.advance_to(999)

    assert clock.now_ms() == 1000


def test_failed_advance_does_not_mutate_clock():
    clock = SimulatedClock(start_time_ms=2000)

    with pytest.raises(ValueError):
        clock.advance_to(1500)

    assert clock.now_ms() == 2000


def test_advance_to_rejects_boolean():
    clock = SimulatedClock(start_time_ms=1000)

    with pytest.raises(ValueError):
        clock.advance_to(True)

    assert clock.now_ms() == 1000