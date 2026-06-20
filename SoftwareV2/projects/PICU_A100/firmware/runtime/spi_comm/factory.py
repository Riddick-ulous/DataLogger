from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from spi_comm.can_monitoring import CanTrafficRecorder
from spi_comm.multi_spi_transport import MultiSpiTransport
from spi_comm.real_multi_spi_transport import RealMultiSpiTransport
from spi_comm.stm_control_client import StmControlClient
from spi_comm.stm_data_client import StmDataClient
from spi_comm.stm_multi_spi_simulator import STM32MultiSpiSimulator
from spi_comm.stm_service_client import StmServiceClient
from spi_comm.traffic_monitor import SpiTrafficRecorder


@dataclass
class SpiCommContext:
    layer: StmControlClient
    control: StmControlClient
    data: StmDataClient
    service: StmServiceClient
    transport: object
    simulator: Optional[STM32MultiSpiSimulator] = None
    traffic_recorder: Optional[SpiTrafficRecorder] = None
    can_traffic_recorder: Optional[CanTrafficRecorder] = None

    def close(self) -> None:
        try:
            if hasattr(self.transport, "close"):
                self.transport.close()  # type: ignore[call-arg]
        finally:
            if self.simulator:
                self.simulator.stop()

    def reset_stm(self) -> None:
        if self.simulator:
            self.simulator.assert_reset()


def create_spi_comm_context(
    *,
    simulation_mode: bool = False,
    can_channel: str = "vcan0",
    timeout_s: float = 1.0,
    traffic_recorder: Optional[SpiTrafficRecorder] = None,
    can_config: Optional[dict] = None,
    can_traffic_recorder: Optional[CanTrafficRecorder] = None,
) -> SpiCommContext:
    if simulation_mode:
        simulator = STM32MultiSpiSimulator(can_config=can_config, can_traffic_recorder=can_traffic_recorder)
        simulator.start()
        transport = MultiSpiTransport(simulator=simulator, timeout_s=timeout_s, traffic_recorder=traffic_recorder)
        control = StmControlClient(transport)
        data = StmDataClient(transport)
        service = StmServiceClient(transport)
        return SpiCommContext(
            layer=control,
            control=control,
            data=data,
            service=service,
            transport=transport,
            simulator=simulator,
            traffic_recorder=traffic_recorder,
            can_traffic_recorder=can_traffic_recorder,
        )
    transport = RealMultiSpiTransport(timeout_s=timeout_s, traffic_recorder=traffic_recorder)
    control = StmControlClient(transport)
    data = StmDataClient(transport)
    service = StmServiceClient(transport)
    return SpiCommContext(
        layer=control,
        control=control,
        data=data,
        service=service,
        transport=transport,
        traffic_recorder=traffic_recorder,
        can_traffic_recorder=can_traffic_recorder,
    )
