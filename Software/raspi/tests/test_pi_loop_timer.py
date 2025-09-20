from __future__ import annotations

from dataclasses import dataclass

from datalogger.pi.loop_timer import LoopManager


def test_loop_manager_parent_child_execution():
    class TimeStub:
        def __init__(self) -> None:
            self.now_ns = 0

        def advance_ms(self, ms: int) -> None:
            self.now_ns += ms * 1_000_000

        def __call__(self) -> int:
            return self.now_ns

    time_stub = TimeStub()
    manager = LoopManager(time_provider=time_stub)

    calls: list[str] = []

    def fast_loop() -> None:
        calls.append("fast")
        time_stub.advance_ms(0)  # negligible work

    def slow_loop() -> None:
        calls.append("slow")
        time_stub.advance_ms(1)  # simulate 1 ms work

    manager.register("fast", 1, fast_loop)
    manager.register("slow", 10, slow_loop, parent="fast")

    for _ in range(20):
        manager.run_pending()
        time_stub.advance_ms(1)

    # slow loop should have been executed twice
    assert calls.count("slow") >= 2
    assert calls.count("fast") >= 19

    metrics_fast = manager.get_metrics("fast")
    metrics_slow = manager.get_metrics("slow")

    assert metrics_fast.period_ms == 1
    assert metrics_slow.period_ms == 10
    assert 0 <= metrics_fast.usage_permille <= 1000
    assert metrics_slow.max_current_permille >= metrics_slow.usage_permille


