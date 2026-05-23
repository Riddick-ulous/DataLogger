from __future__ import annotations

from dataclasses import dataclass, field

from spi_comm.can_types import GpioState


@dataclass
class GpioSimulator:
    state: GpioState = field(default_factory=GpioState)

    def reset(self) -> None:
        boot_req = self.state.boot_or_service_req
        self.state = GpioState(boot_or_service_req=boot_req)

    def write_from_raspberry(self, *, ready: bool = None, service_req: bool = None) -> None:
        if ready is not None:
            self.state.rpi_ready_to_stm = bool(ready)
        if service_req is not None:
            self.state.boot_or_service_req = bool(service_req)

    def set_irq(self, value: bool) -> None:
        self.state.irq_to_rpi = bool(value)

    def assert_reset(self) -> None:
        self.state.reset_asserted = True

    def clear_reset(self) -> None:
        self.state.reset_asserted = False
