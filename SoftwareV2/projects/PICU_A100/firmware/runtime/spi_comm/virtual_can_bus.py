from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Deque, Iterable, List, Optional

from spi_comm.can_monitoring import CanTrafficRecorder
from spi_comm.can_types import CanBusStatus, CanFrame, CanValidationError


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class VirtualCanBusConfig:
    enabled: bool = True
    mode: str = "virtual"
    channel: str = "vcan0"
    routing_network: str = "can0"
    frame_format: str = "can_fd"
    allow_classic_can: bool = True
    allow_can_fd: bool = True
    rx_queue_size: int = 256
    tx_queue_size: int = 256
    overflow_policy_rx: str = "drop_oldest"
    overflow_policy_tx: str = "drop_newest"
    loopback_enabled: bool = False
    config_id: str = ""


class VirtualCanBus:
    """STM-edge virtual CAN/CAN-FD bus.

    RX queue means frames visible to the STM. TX queue means frames the STM put
    on the bus for observation/debugging.
    """

    def __init__(
        self,
        config: Optional[VirtualCanBusConfig] = None,
        *,
        traffic_recorder: Optional[CanTrafficRecorder] = None,
    ) -> None:
        self.config = config or VirtualCanBusConfig()
        self.traffic_recorder = traffic_recorder
        self._rx_to_stm: Deque[CanFrame] = deque()
        self._tx_from_stm: Deque[CanFrame] = deque()
        self._nodes: list[object] = []
        self._routing = None
        self._status = CanBusStatus(
            enabled=self.config.enabled,
            mode=self.config.mode,
            channel=self.config.channel,
            routing_network=self.config.routing_network,
            frame_format=self.config.frame_format,
            allow_classic_can=self.config.allow_classic_can,
            allow_can_fd=self.config.allow_can_fd,
            rx_queue_size=self.config.rx_queue_size,
            tx_queue_size=self.config.tx_queue_size,
            overflow_policy_rx=self.config.overflow_policy_rx,
            overflow_policy_tx=self.config.overflow_policy_tx,
            loopback_enabled=self.config.loopback_enabled,
            config_id=self.config.config_id,
        )

    def apply_routing(self, routing_config) -> dict:
        self._routing = routing_config
        self._status.active_routing_config_hash = getattr(routing_config, "config_hash", "")
        self._status.active_routing_rx_count = len(getattr(routing_config, "rx_routes", ()) or ())
        self._status.active_routing_tx_count = len(getattr(routing_config, "tx_allow", ()) or ())
        return self.routing_status()

    def routing_status(self) -> dict:
        routing = self._routing
        tx_allow = list(getattr(routing, "tx_allow", ()) or ()) if routing is not None else []
        rx_routes = list(getattr(routing, "rx_routes", ()) or ()) if routing is not None else []
        active_tx = [rule for rule in tx_allow if getattr(rule, "enabled", False)]
        active_rx = [route for route in rx_routes if getattr(route, "enabled", False)]
        return {
            "active_routing_config_hash": self._status.active_routing_config_hash,
            "active_routing_rx_count": self._status.active_routing_rx_count,
            "active_routing_tx_count": self._status.active_routing_tx_count,
            "rx_routes_active": len(active_rx),
            "tx_allow_active": len(active_tx),
            "routing_network": self.config.routing_network,
            "routing_last_error": self._status.last_error if self._status.last_error == "tx blocked by routing" else "",
            "tx_allow_debug": [
                {
                    "network": rule.network,
                    "can_id": f"0x{int(rule.can_id):X}",
                    "extended": bool(rule.extended),
                    "fd_format": bool(rule.fd_format),
                    "enabled": bool(rule.enabled),
                }
                for rule in tx_allow[:32]
            ],
            "routing_active": bool(self._routing is not None),
        }

    def attach_node(self, node: object) -> None:
        self._nodes.append(node)

    def tick(self, now_s: Optional[float] = None) -> None:
        for node in list(self._nodes):
            tick = getattr(node, "tick", None)
            if callable(tick):
                tick(self, now_s)

    def inject_from_bus(self, frame: CanFrame, *, direction: str = "bus_to_stm") -> None:
        self._require_enabled()
        frame.validate(allow_classic_can=self.config.allow_classic_can, allow_can_fd=self.config.allow_can_fd)
        if self._routing is not None and not self._routing.matches_rx(
            self.config.routing_network,
            int(frame.can_id),
            bool(frame.extended),
            bool(frame.fd_format),
        ):
            return
        self._push_rx(frame, direction=direction)

    def send_from_stm(self, frame: CanFrame) -> None:
        self._require_enabled()
        frame.validate(allow_classic_can=self.config.allow_classic_can, allow_can_fd=self.config.allow_can_fd)
        if self._routing is not None and not self._routing.matches_tx(
            self.config.routing_network,
            int(frame.can_id),
            bool(frame.extended),
            bool(frame.fd_format),
        ):
            self._status.errors += 1
            self._status.last_error = "tx blocked by routing"
            if self.traffic_recorder:
                self.traffic_recorder.record_error(
                    "stm_to_bus",
                    "tx blocked by routing",
                    frame=frame,
                    queue_depth=len(self._tx_from_stm),
                    status="tx_rejected",
                )
            raise CanValidationError("CAN TX blocked by active routing")
        self._push_tx(frame)
        for node in list(self._nodes):
            observe = getattr(node, "observe_stm_tx", None)
            if callable(observe):
                observe(self, frame)
        if self.config.loopback_enabled:
            self._push_rx(frame, direction="stm_loopback")

    def read_for_stm(self, limit: int = 32, *, tick: bool = True) -> List[CanFrame]:
        if tick:
            self.tick()
        frames: List[CanFrame] = []
        for _ in range(max(0, int(limit))):
            if not self._rx_to_stm:
                break
            frames.append(self._rx_to_stm.popleft())
        self._sync_depths()
        return frames

    def observe_tx(self, limit: int = 100) -> List[CanFrame]:
        return list(self._tx_from_stm)[-max(1, int(limit)) :]

    def clear(self) -> None:
        self._rx_to_stm.clear()
        self._tx_from_stm.clear()
        self._sync_depths()

    def status(self) -> dict:
        self.tick()
        self._sync_depths()
        return self._status.to_dict()

    def _push_rx(self, frame: CanFrame, *, direction: str) -> None:
        frame.timestamp = frame.timestamp or 0.0
        if len(self._rx_to_stm) >= self.config.rx_queue_size:
            self._status.rx_overflows += 1
            self._status.last_error = "rx overflow"
            if self.traffic_recorder:
                self.traffic_recorder.record_error(direction, "rx overflow", frame=frame, queue_depth=len(self._rx_to_stm))
            if self.config.overflow_policy_rx == "drop_oldest":
                self._rx_to_stm.popleft()
            else:
                self._sync_depths()
                return
        self._rx_to_stm.append(frame)
        self._status.rx_frames += 1
        self._status.last_activity = _utc_now()
        self._sync_depths()
        if self.traffic_recorder:
            self.traffic_recorder.record_frame(direction, frame, queue_depth=len(self._rx_to_stm))

    def _push_tx(self, frame: CanFrame) -> None:
        if len(self._tx_from_stm) >= self.config.tx_queue_size:
            self._status.tx_overflows += 1
            self._status.last_error = "tx overflow"
            if self.traffic_recorder:
                self.traffic_recorder.record_error("stm_to_bus", "tx overflow", frame=frame, queue_depth=len(self._tx_from_stm))
            if self.config.overflow_policy_tx == "drop_oldest":
                self._tx_from_stm.popleft()
            else:
                self._sync_depths()
                return
        self._tx_from_stm.append(frame)
        self._status.tx_frames += 1
        self._status.last_activity = _utc_now()
        self._sync_depths()
        if self.traffic_recorder:
            self.traffic_recorder.record_frame("stm_to_bus", frame, queue_depth=len(self._tx_from_stm))

    def _require_enabled(self) -> None:
        if not self.config.enabled:
            self._status.errors += 1
            self._status.last_error = "CAN disabled"
            raise CanValidationError("CAN disabled")

    def _sync_depths(self) -> None:
        self._status.rx_queue_depth = len(self._rx_to_stm)
        self._status.tx_queue_depth = len(self._tx_from_stm)
