class SimulatedClock:
    def __init__(self, start_time_ms: int = 0) -> None:
        if type(start_time_ms) is not int or start_time_ms < 0:
            raise ValueError("start_time_ms must be a non-negative integer")

        self._current_time_ms = start_time_ms

    def now_ms(self) -> int:
        return self._current_time_ms

    def advance_to(self, target_ms: int) -> None:
        if type(target_ms) is not int or target_ms < self._current_time_ms:
            raise ValueError("target_ms must be an integer greater than or equal to _current_time_ms")

        self._current_time_ms = target_ms