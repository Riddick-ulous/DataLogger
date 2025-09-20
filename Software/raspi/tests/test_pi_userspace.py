from datalogger.pi import LoopManager, clear_registry_for_tests
from datalogger.pi.userspace import UserSpace


def test_userspace_counter_increments():
    clear_registry_for_tests()

    class TimeStub:
        def __init__(self) -> None:
            self.now_ns = 0

        def advance_ms(self, ms: int) -> None:
            self.now_ns += ms * 1_000_000

        def __call__(self) -> int:
            return self.now_ns

    time_stub = TimeStub()
    loop_manager = LoopManager(time_provider=time_stub)
    userspace = UserSpace(loop_manager=loop_manager)

    for _ in range(5):
        userspace.tick()
        time_stub.advance_ms(10)

    assert userspace.loop_counter >= 5



