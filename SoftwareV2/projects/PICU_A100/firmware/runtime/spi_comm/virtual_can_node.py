from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Mapping, Optional

from spi_comm.can_types import CanFrame


@dataclass
class PeriodicFrameDefinition:
    can_id: int
    extended: bool = False
    fd_format: bool = False
    brs: bool = False
    esi: bool = False
    period_ms: int = 1000
    payload: str = "counter_u8"


@dataclass
class ResponseDefinition:
    request_id: int
    response_id: int
    extended: bool = False
    fd_format: bool = False
    brs: bool = False
    esi: bool = False
    payload: str = "echo"


class VirtualCanNode:
    def __init__(
        self,
        *,
        name: str = "virtual_ecu_1",
        enabled: bool = True,
        random_seed: int = 1234,
        jitter_ms: int = 0,
        periodic_frames: Optional[list[PeriodicFrameDefinition]] = None,
        responses: Optional[list[ResponseDefinition]] = None,
    ) -> None:
        self.name = name
        self.enabled = enabled
        self.random_seed = random_seed
        self.jitter_ms = jitter_ms
        self.periodic_frames = periodic_frames or []
        self.responses = responses or []
        self._rng = random.Random(random_seed)
        self._counter = 0
        self._next_due: dict[int, float] = {}

    @classmethod
    def from_config(cls, config: Mapping[str, object]) -> "VirtualCanNode":
        periodic = []
        for entry in config.get("periodic_frames", []) or []:
            if not isinstance(entry, Mapping):
                continue
            periodic.append(
                PeriodicFrameDefinition(
                    can_id=_parse_int(entry.get("can_id", 0)),
                    extended=bool(entry.get("extended", False)),
                    fd_format=bool(entry.get("fd_format", False)),
                    brs=bool(entry.get("brs", False)),
                    esi=bool(entry.get("esi", False)),
                    period_ms=max(int(entry.get("period_ms", 1000)), 1),
                    payload=str(entry.get("payload", "counter_u8")),
                )
            )
        responses = []
        for entry in config.get("responses", []) or []:
            if not isinstance(entry, Mapping):
                continue
            responses.append(
                ResponseDefinition(
                    request_id=_parse_int(entry.get("request_id", 0)),
                    response_id=_parse_int(entry.get("response_id", 0)),
                    extended=bool(entry.get("extended", False)),
                    fd_format=bool(entry.get("fd_format", False)),
                    brs=bool(entry.get("brs", False)),
                    esi=bool(entry.get("esi", False)),
                    payload=str(entry.get("payload", "echo")),
                )
            )
        return cls(
            name=str(config.get("name", "virtual_ecu_1")),
            enabled=bool(config.get("enabled", True)),
            random_seed=int(config.get("random_seed", 1234)),
            jitter_ms=int(config.get("jitter_ms", 0)),
            periodic_frames=periodic,
            responses=responses,
        )

    def tick(self, bus, now_s: Optional[float] = None) -> None:
        if not self.enabled:
            return
        import time

        now = time.monotonic() if now_s is None else float(now_s)
        for index, definition in enumerate(self.periodic_frames):
            due = self._next_due.get(index)
            if due is None:
                due = now
            if now < due:
                continue
            frame = self._build_frame(definition.can_id, definition.extended, definition.fd_format, definition.brs, definition.esi, definition.payload)
            bus.inject_from_bus(frame, direction="simnode_to_bus")
            period_s = definition.period_ms / 1000.0
            self._next_due[index] = now + period_s

    def observe_stm_tx(self, bus, frame: CanFrame) -> None:
        if not self.enabled:
            return
        for response in self.responses:
            if int(frame.can_id) != int(response.request_id):
                continue
            response_frame = self._build_frame(
                response.response_id,
                response.extended,
                response.fd_format,
                response.brs,
                response.esi,
                response.payload,
                request=frame,
            )
            bus.inject_from_bus(response_frame, direction="simnode_to_bus")

    def _build_frame(
        self,
        can_id: int,
        extended: bool,
        fd_format: bool,
        brs: bool,
        esi: bool,
        payload_mode: str,
        *,
        request: Optional[CanFrame] = None,
    ) -> CanFrame:
        data = self._payload(payload_mode, request=request, fd_format=fd_format)
        self._counter = (self._counter + 1) & 0xFFFFFFFF
        return CanFrame(can_id=can_id, extended=extended, fd_format=fd_format, brs=brs, esi=esi, data=data)

    def _payload(self, mode: str, *, request: Optional[CanFrame], fd_format: bool) -> bytes:
        mode = mode.strip().lower()
        if mode == "echo" and request is not None:
            return request.data
        if mode == "counter_u8":
            return bytes([self._counter & 0xFF])
        if mode == "counter_u16":
            return int(self._counter & 0xFFFF).to_bytes(2, "big")
        if mode == "counter_u32":
            return int(self._counter & 0xFFFFFFFF).to_bytes(4, "big")
        if mode == "ramp":
            return bytes((self._counter + i) & 0xFF for i in range(8 if not fd_format else 16))
        if mode == "random_8":
            return bytes(self._rng.randrange(0, 256) for _ in range(8))
        if mode == "random_16":
            return bytes(self._rng.randrange(0, 256) for _ in range(16))
        if mode == "random_64":
            return bytes(self._rng.randrange(0, 256) for _ in range(64))
        if mode.startswith("constant_hex:"):
            return bytes.fromhex(mode.split(":", 1)[1].replace(" ", ""))
        return b"\x00" * (8 if not fd_format else 16)


def _parse_int(value) -> int:
    if isinstance(value, int):
        return value
    return int(str(value), 0)
